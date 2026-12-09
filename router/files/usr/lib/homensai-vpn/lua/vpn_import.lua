-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- vpn_import.lua: «Добавить VPN-канал» / "Add a VPN channel" (owner decision 08.11.2026). A provider's WireGuard .conf or
-- OpenVPN .ovpn file becomes a channel of the router. Python twin: vpn_import.py (the same rules, shared cases
-- router/tests/vpn_import_cases.json and a parity fuzz). Pure; channel_import.lua owns the I/O.
-- Strict: a file is accepted only when every line is understood. Refused with a reason (line number + directive, never a
-- value): WireGuard PreUp/PostUp/PreDown/PostDown, SaveConfig, Table, FwMark; OpenVPN up/down/route-up/plugin/
-- script-security and every script hook, management/config/log/status/cd/chroot..., file references (ca/cert/key/tls-auth/
-- auth-user-pass with a path), server directives, every unknown directive or inline block, an unclosed inline block.
--   parse_wireguard(text) / parse_openvpn(text, username, password) -> config | nil, refusal {code, line, detail}
--   summary(config)  the masked view for the page (no key, certificate, user name or password)
--   plan(kind, name, config, existing) -> writes {uci, commit, files, after} | nil, code
--   request(body, platform, existing) -> {summary, plan|false} | nil, refusal
local M={}

M.MAX_BYTES=49152
-- the whole rpcd request of channel_import (JSON): a legal 48 KiB file grows up to 6x when JSON-escaped, plus the name and
-- the credentials -> 6 * 48 KiB + 16 KiB; vpn_import.py MAX_REQUEST says why (fuzz finding 08.11.2026)
M.MAX_REQUEST=6*M.MAX_BYTES+16384
M.MAX_LINE=4096
M.MAX_PEERS=16
M.MAX_LIST=64
M.OPENVPN_DIR='/etc/openvpn'

local function set(list) local t={};for _,v in ipairs(list) do t[v]=true end;return t end
local WG_HOOKS=set({'preup','postup','predown','postdown'})
local WG_FORBIDDEN=set({'saveconfig','table','fwmark'})
local WG_INTERFACE_KEYS=set({'privatekey','address','dns','mtu','listenport'})
local WG_PEER_KEYS=set({'publickey','presharedkey','allowedips','endpoint','persistentkeepalive'})
local WG_REPEATABLE=set({'address','allowedips','dns'})
local OVPN_SCRIPT=set({'up','down','route-up','route-pre-down','ipchange','client-connect','client-disconnect','learn-address',
  'auth-user-pass-verify','tls-verify','plugin','script-security','iproute','up-delay','up-restart','down-pre','setenv-safe',
  'tls-export-cert','route-noexec','ifconfig-noexec'})
local OVPN_FORBIDDEN=set({'management','management-client','management-hold','management-query-passwords','management-signal',
  'management-forget-disconnect','management-up-down','management-client-auth','management-external-key',
  'management-external-cert','management-log-cache','config','cd','chroot','daemon','log','log-append','status',
  'status-version','writepid','tmp-dir','askpass','user','group','syslog','echo','mlock','machine-readable-output',
  'suppress-timestamps','errors-to-stderr','http-proxy-user-pass','auth-gen-token','replay-persist','crl-verify','capath','dh',
  'ca-path'})
local OVPN_SERVER=set({'server','server-bridge','server-ipv6','mode','client-to-client','push','push-reset','ifconfig-pool',
  'ifconfig-pool-persist','client-config-dir','duplicate-cn','ccd-exclusive','max-clients','tls-server'})
local OVPN_ALLOWED=set({'client','tls-client','pull','dev','dev-type','proto','remote','remote-random','resolv-retry','nobind',
  'persist-key','persist-tun','persist-remote-ip','remote-cert-tls','verify-x509-name','cipher','data-ciphers',
  'data-ciphers-fallback','ncp-ciphers','ncp-disable','auth','comp-lzo','compress','allow-compression','verb','mute',
  'tls-version-min','tls-version-max','tls-cipher','tls-ciphersuites','tls-groups','key-direction','auth-user-pass',
  'auth-nocache','auth-retry','reneg-sec','mssfix','tun-mtu','fragment','keepalive','ping','ping-restart','ping-exit',
  'explicit-exit-notify','float','pull-filter','route-nopull','redirect-gateway','route','route-ipv6','route-metric',
  'route-delay','sndbuf','rcvbuf','fast-io','server-poll-timeout','connect-retry','connect-retry-max','connect-timeout',
  'hand-window','tran-window','mute-replay-warnings','replay-window','push-peer-info','tun-ipv6','topology','ns-cert-type',
  'remote-cert-ku','remote-cert-eku','ca','cert','key','tls-auth','tls-crypt','tls-crypt-v2','pkcs12','extra-certs','secret',
  'block-outside-dns','setenv','remote-random-hostname','inactive','single-session','tls-exit','dhcp-option','block-ipv6',
  'disable-dco','link-mtu','tun-mtu-extra','auth-token','auth-token-user','peer-fingerprint','tls-timeout','route-gateway',
  'max-routes'})
local OVPN_DROPPED=set({'block-outside-dns'})
M.OVPN_BLOCKS={'ca','cert','key','tls-auth','tls-crypt','tls-crypt-v2','pkcs12','extra-certs','secret','auth-user-pass'}
local OVPN_BLOCK_SET=set(M.OVPN_BLOCKS)
local OVPN_FILE_ARGUMENT=set({'ca','cert','key','tls-auth','tls-crypt','tls-crypt-v2','pkcs12','extra-certs','secret'})
local OVPN_PROTO=set({'udp','tcp','udp4','udp6','tcp4','tcp6','tcp-client','tcp4-client','tcp6-client'})
local OVPN_SETENV=set({'opt','CLIENT_CERT','FORWARD_COMPATIBLE','UV_PLAT','PUSH_PEER_INFO'})

local function refusal(code,line,detail) return nil,{code=code,line=line or 0,detail=detail or ''} end
local function strip(s) return (s:gsub('^%s+',''):gsub('%s+$','')) end

-- exactly 32 bytes of base64: 42 characters, one of AEIMQUYcgkosw480, '='
function M.key(s)
  return type(s)=='string' and #s==44 and s:sub(1,42):match('^[A-Za-z0-9+/]+$')~=nil
    and s:sub(43,43):match('^[AEIMQUYcgkosw480]$')~=nil and s:sub(44,44)=='='
end

function M.lines_of(text)
  if type(text)~='string' then return refusal('VPN-IMPORT-NOT-TEXT') end
  if #text>M.MAX_BYTES then return refusal('VPN-IMPORT-TOO-LARGE') end
  if text:sub(1,3)=='\239\187\191' then text=text:sub(4) end
  if text:find('\0',1,true) then return refusal('VPN-IMPORT-NOT-TEXT') end
  text=text:gsub('\r\n','\n'):gsub('\r','\n')
  if not text:find('%S') then return refusal('VPN-IMPORT-EMPTY') end
  local out={}
  for line in (text..'\n'):gmatch('([^\n]*)\n') do
    out[#out+1]=line
    if #line>M.MAX_LINE then return refusal('VPN-IMPORT-NOT-TEXT',#out,'line too long') end
  end
  return out
end

local function digits(s,maxlen) return type(s)=='string' and #s>=1 and #s<=maxlen and s:match('^%d+$')~=nil end

function M.ipv4(text)
  local parts={}
  for p in (text..'.'):gmatch('([^.]*)%.') do parts[#parts+1]=p end
  if #parts~=4 or select(2,text:gsub('%.',''))~=3 then return false end
  for _,p in ipairs(parts) do
    if not digits(p,3) or tonumber(p)>255 or (#p>1 and p:sub(1,1)=='0') then return false end
  end
  return true
end

function M.ipv6(text)
  if type(text)~='string' or #text==0 or #text>39 or not text:match('^[0-9A-Fa-f:]+$') then return false end
  local first=text:find('::',1,true)
  local groups={}
  local function split(part) if part=='' then return {} end;local t={};for g in (part..':'):gmatch('([^:]*):') do t[#t+1]=g end;return t end
  if first then
    if text:find('::',first+1,true) then return false end
    local head,tail=text:sub(1,first-1),text:sub(first+2)
    for _,g in ipairs(split(head)) do groups[#groups+1]=g end
    for _,g in ipairs(split(tail)) do groups[#groups+1]=g end
    if #groups>7 then return false end
  else
    groups=split(text)
    if #groups~=8 then return false end
  end
  for _,g in ipairs(groups) do if #g<1 or #g>4 then return false end end
  return true
end

function M.cidr(text)
  local _,slashes=text:gsub('/','')
  if slashes~=1 then return false end
  local address,bits=text:match('^(.*)/(.*)$')
  if not digits(bits,3) then return false end
  if M.ipv4(address) then return tonumber(bits)<=32 end
  return M.ipv6(address) and tonumber(bits)<=128
end

function M.hostname(text)
  if type(text)~='string' or #text==0 or #text>253 then return false end
  for label in (text..'.'):gmatch('([^.]*)%.') do
    if #label<1 or #label>63 or not label:match('^[A-Za-z0-9-]+$') or label:sub(1,1)=='-' or label:sub(-1)=='-' then return false end
  end
  return true
end

local function number(text,low,high)
  if not digits(text,6) then return false end
  local v=tonumber(text);return v>=low and v<=high
end

local function items(value)
  local out={}
  for v in (value..','):gmatch('([^,]*),') do v=strip(v);if v~='' then out[#out+1]=v end end
  return out
end

function M.endpoint(value)
  local host,port=value:match('^%[([0-9A-Fa-f:]+)%]:(%d+)$')
  local ok
  if host then
    if #port>5 then return nil end
    ok=M.ipv6(host)
  else
    local _,colons=value:gsub(':','')
    if colons~=1 then return nil end
    host,port=value:match('^(.*):(.*)$')
    ok=M.ipv4(host) or (M.hostname(host) and not host:match('^[0-9.]+$'))
  end
  if not ok or not number(port,1,65535) then return nil end
  return host,tonumber(port)
end

function M.parse_wireguard(text)
  local lines,bad=M.lines_of(text)
  if not lines then return nil,bad end
  local interface,peers,section,keys=nil,{},nil,{}
  for n,raw in ipairs(lines) do
    local line=strip(raw)
    local c=line:sub(1,1)
    if line=='' or c=='#' or c==';' then
    elseif c=='[' then
      local name=line:lower()
      if name=='[interface]' then
        if interface then return refusal('WG-IMPORT-DUPLICATE-INTERFACE',n,'Interface') end
        interface={addresses={},dns={}};section,keys=interface,{}
      elseif name=='[peer]' then
        if #peers>=M.MAX_PEERS then return refusal('WG-IMPORT-BAD-VALUE',n,'Peer') end
        section,keys={allowed_ips={}},{}
        peers[#peers+1]=section
      else return refusal('WG-IMPORT-SYNTAX',n,'section') end
    else
      local eq=line:find('=',1,true)
      if not eq then return refusal('WG-IMPORT-SYNTAX',n,'line') end
      local key,value=strip(line:sub(1,eq-1)),strip(line:sub(eq+1))
      local lower=key:lower()
      if #key<1 or #key>32 or not key:match('^[A-Za-z]+$') then return refusal('WG-IMPORT-SYNTAX',n,'line') end
      if WG_HOOKS[lower] then return refusal('WG-IMPORT-SCRIPT-HOOK',n,key) end
      if WG_FORBIDDEN[lower] then return refusal('WG-IMPORT-UNSUPPORTED-KEY',n,key) end
      if not section then return refusal('WG-IMPORT-SYNTAX',n,key) end
      local allowed=(section==interface) and WG_INTERFACE_KEYS or WG_PEER_KEYS
      if not allowed[lower] then return refusal('WG-IMPORT-UNKNOWN-KEY',n,key) end
      if keys[lower] and not WG_REPEATABLE[lower] then return refusal('WG-IMPORT-SYNTAX',n,key) end
      keys[lower]=true
      if lower=='privatekey' or lower=='publickey' or lower=='presharedkey' then
        if not M.key(value) then return refusal('WG-IMPORT-BAD-VALUE',n,key) end
        section[({privatekey='private_key',publickey='public_key',presharedkey='preshared_key'})[lower]]=value
      elseif lower=='address' or lower=='allowedips' then
        local target=section[lower=='address' and 'addresses' or 'allowed_ips']
        for _,item in ipairs(items(value)) do
          if not M.cidr(item) or #target>=M.MAX_LIST then return refusal('WG-IMPORT-BAD-VALUE',n,key) end
          target[#target+1]=item
        end
      elseif lower=='dns' then
        for _,item in ipairs(items(value)) do
          if not (M.ipv4(item) or M.ipv6(item) or M.hostname(item)) or #section.dns>=M.MAX_LIST then return refusal('WG-IMPORT-BAD-VALUE',n,key) end
          section.dns[#section.dns+1]=item
        end
      elseif lower=='mtu' then
        if not number(value,576,9200) then return refusal('WG-IMPORT-BAD-VALUE',n,key) end
        section.mtu=tonumber(value)
      elseif lower=='listenport' then
        if not number(value,1,65535) then return refusal('WG-IMPORT-BAD-VALUE',n,key) end
        section.listen_port=tonumber(value)
      elseif lower=='endpoint' then
        local host,port=M.endpoint(value)
        if not host then return refusal('WG-IMPORT-BAD-VALUE',n,key) end
        section.endpoint_host,section.endpoint_port=host,port
      elseif lower=='persistentkeepalive' then
        if value:lower()=='off' then value='0' end
        if not number(value,0,65535) then return refusal('WG-IMPORT-BAD-VALUE',n,key) end
        section.keepalive=tonumber(value)
      end
    end
  end
  if not interface then return refusal('WG-IMPORT-MISSING',0,'Interface') end
  if not interface.private_key then return refusal('WG-IMPORT-MISSING',0,'PrivateKey') end
  if #interface.addresses==0 then return refusal('WG-IMPORT-MISSING',0,'Address') end
  if #peers==0 then return refusal('WG-IMPORT-MISSING',0,'Peer') end
  for _,p in ipairs(peers) do
    if not p.public_key then return refusal('WG-IMPORT-MISSING',0,'PublicKey') end
    if #p.allowed_ips==0 then return refusal('WG-IMPORT-MISSING',0,'AllowedIPs') end
    if not p.endpoint_host then return refusal('WG-IMPORT-MISSING',0,'Endpoint') end
  end
  return {kind='wireguard',interface=interface,peers=peers}
end

-- OpenVPN argument split: blanks separate, "double" and 'single' quotes group; nil when a quote is left open
function M.tokens(line)
  local out,buf,quote,have={},{},nil,false
  local i=1
  while i<=#line do
    local c=line:sub(i,i)
    if quote then
      if c==quote then quote=nil
      elseif c=='\\' and quote=='"' and i<#line then i=i+1;buf[#buf+1]=line:sub(i,i)
      else buf[#buf+1]=c end
    elseif c=='"' or c=="'" then quote,have=c,true
    elseif c==' ' or c=='\t' then
      if #buf>0 or have then out[#out+1]=table.concat(buf);buf,have={},false end
    else buf[#buf+1]=c end
    i=i+1
  end
  if quote then return nil end
  if #buf>0 or have then out[#out+1]=table.concat(buf) end
  return out
end

local function printable(text) return text:find('[^\32-\126\t]')==nil end
local function credential(v) return type(v)=='string' and #v>=1 and #v<=256 and v:find('[%z\1-\31\127]')==nil end
M.credential=credential

local function same(list,want)
  if #list~=#want then return false end
  for i=1,#want do if list[i]~=want[i] then return false end end
  return true
end

function M.parse_openvpn(text,username,password)
  local lines,bad=M.lines_of(text)
  if not lines then return nil,bad end
  local directives,blocks,remotes,dropped,seen={},{},{},{},{}
  local block,block_lines,block_start,block_tag=nil,{},0,nil
  local auth_user_pass,tls_mode,dev_type=false,false,'tun'
  for n,raw in ipairs(lines) do
    local line=strip(raw)
    if block then
      -- OpenVPN closes an inline block only with the tag exactly as opened (case-sensitive): <ca>...</CA> is unclosed (F1)
      if line=='</'..block_tag..'>' then blocks[block]=table.concat(block_lines,'\n')..'\n';block=nil
      elseif not printable(raw) or line:sub(1,1)=='<' then
        return refusal(line:sub(1,1)=='<' and 'OVPN-IMPORT-INLINE-UNCLOSED' or 'OVPN-IMPORT-BAD-VALUE',n,block)
      else block_lines[#block_lines+1]=line end
    elseif line=='' or line:sub(1,1)=='#' or line:sub(1,1)==';' then
    elseif not printable(raw) then return refusal('OVPN-IMPORT-BAD-VALUE',n,'line')
    else
      local tag=line:match('^<([A-Za-z0-9-]+)>$')
      if tag and #tag<=32 then
        local name=tag:lower()
        if not OVPN_BLOCK_SET[name] then return refusal('OVPN-IMPORT-UNKNOWN-BLOCK',n,name) end
        if blocks[name] then return refusal('OVPN-IMPORT-BAD-VALUE',n,name) end
        block,block_lines,block_start,block_tag=name,{},n,tag
      elseif line:sub(1,1)=='<' then return refusal('OVPN-IMPORT-SYNTAX',n,'line')
      else
        local args=M.tokens(line)
        if not args or #args==0 then return refusal('OVPN-IMPORT-SYNTAX',n,'line') end
        local word=args[1]:lower()
        if word:sub(1,2)=='--' then word=word:sub(3) end
        local rest={}
        for i=2,#args do rest[#rest+1]=args[i] end
        if #word<1 or #word>41 or not word:match('^[a-z0-9][a-z0-9-]*$') then return refusal('OVPN-IMPORT-SYNTAX',n,'line') end
        -- a12-70 (Nano 3c49b759): OpenVPN option names are case-sensitive; the line is stored as written
        if args[1]~=args[1]:lower() then return refusal('OVPN-IMPORT-UNKNOWN-DIRECTIVE',n,args[1]) end
        if OVPN_SCRIPT[word] then return refusal('OVPN-IMPORT-SCRIPT',n,word) end
        if OVPN_FORBIDDEN[word] then return refusal('OVPN-IMPORT-FORBIDDEN',n,word) end
        if OVPN_SERVER[word] then return refusal('OVPN-IMPORT-SERVER',n,word) end
        if not OVPN_ALLOWED[word] then return refusal('OVPN-IMPORT-UNKNOWN-DIRECTIVE',n,word) end
        local keep=true
        if OVPN_DROPPED[word] then dropped[#dropped+1]=word;keep=false
        elseif OVPN_FILE_ARGUMENT[word] then
          if #rest==0 or rest[1]~='[inline]' then return refusal('OVPN-IMPORT-FILE-REFERENCE',n,word) end
          if word=='tls-auth' and #rest==2 then
            if rest[2]~='0' and rest[2]~='1' then return refusal('OVPN-IMPORT-BAD-VALUE',n,word) end
            directives[#directives+1]='key-direction '..rest[2]
          elseif #rest~=1 then return refusal('OVPN-IMPORT-BAD-VALUE',n,word) end
          keep=false
        elseif word=='auth-user-pass' then
          if #rest>0 then return refusal('OVPN-IMPORT-FILE-REFERENCE',n,word) end
          auth_user_pass=true;keep=false
        elseif word=='setenv' then
          if #rest==0 or not OVPN_SETENV[rest[1]] then return refusal('OVPN-IMPORT-UNKNOWN-DIRECTIVE',n,word) end
          if rest[1]=='opt' then
            -- security audit 10.11.2026 (root command execution): OpenVPN re-parses `setenv opt <directive>` as that directive;
            -- the nested directive gets the script/forbidden/server rules and every setenv opt line is dropped. Python: vpn_import.
            local inner=#rest>=2 and rest[2]:lower() or ''
            if inner=='' or OVPN_SCRIPT[inner] then return refusal('OVPN-IMPORT-SCRIPT',n,'setenv opt '..inner) end
            if OVPN_FORBIDDEN[inner] then return refusal('OVPN-IMPORT-FORBIDDEN',n,'setenv opt '..inner) end
            if OVPN_SERVER[inner] then return refusal('OVPN-IMPORT-SERVER',n,'setenv opt '..inner) end
            dropped[#dropped+1]=OVPN_DROPPED[inner] and inner or ('setenv opt '..inner);keep=false
          end
        elseif word=='dev' then
          if #rest~=1 or not (rest[1]:match('^tun%d?%d?%d?$') or rest[1]:match('^tap%d?%d?%d?$')) then return refusal('OVPN-IMPORT-BAD-VALUE',n,word) end
          dev_type=rest[1]:sub(1,3);keep=false
        elseif word=='dev-type' then
          if not (same(rest,{'tun'}) or same(rest,{'tap'})) then return refusal('OVPN-IMPORT-BAD-VALUE',n,word) end
          dev_type=rest[1];keep=false
        end
        if keep then
          if word=='proto' and (#rest~=1 or not OVPN_PROTO[rest[1]]) then return refusal('OVPN-IMPORT-BAD-VALUE',n,word) end
          if word=='remote' then
            if #rest<1 or #rest>3 or not (M.ipv4(rest[1]) or M.ipv6(rest[1]) or M.hostname(rest[1]))
               or (#rest>=2 and not number(rest[2],1,65535)) or (#rest==3 and not OVPN_PROTO[rest[3]]) then
              return refusal('OVPN-IMPORT-BAD-VALUE',n,word)
            end
            remotes[#remotes+1]={host=rest[1],port=#rest>=2 and tonumber(rest[2]) or 1194,proto=#rest==3 and rest[3] or false}
          end
          if word=='key-direction' and not (same(rest,{'0'}) or same(rest,{'1'})) then return refusal('OVPN-IMPORT-BAD-VALUE',n,word) end
          if word=='auth-retry' and not same(rest,{'nointeract'}) then return refusal('OVPN-IMPORT-BAD-VALUE',n,word) end
          if word=='client' or word=='tls-client' then tls_mode=true end
          seen[word]=true
          directives[#directives+1]=line:sub(1,2)=='--' and line:sub(3) or line
        end
      end
    end
  end
  if block then return refusal('OVPN-IMPORT-INLINE-UNCLOSED',block_start,block) end
  if not seen.client and not (seen['tls-client'] and seen.pull) then return refusal('OVPN-IMPORT-MISSING',0,'client') end
  if #remotes==0 then return refusal('OVPN-IMPORT-MISSING',0,'remote') end
  if not blocks.ca and not blocks.pkcs12 then return refusal('OVPN-IMPORT-MISSING',0,'ca') end
  local inline_auth=blocks['auth-user-pass']
  blocks['auth-user-pass']=nil
  if inline_auth then
    local pair={}
    for x in inline_auth:gmatch('([^\n]*)\n') do if x~='' then pair[#pair+1]=x end end
    if #pair~=2 or not credential(pair[1]) or not credential(pair[2]) then return refusal('VPN-IMPORT-BAD-CREDENTIALS',0,'auth-user-pass') end
    auth_user_pass=true
    if username==nil and password==nil then username,password=pair[1],pair[2] end
  end
  if auth_user_pass then
    if username==nil and password==nil then return refusal('OVPN-IMPORT-CREDENTIALS-NEEDED',0,'auth-user-pass') end
    if not credential(username) or not credential(password) then return refusal('VPN-IMPORT-BAD-CREDENTIALS',0,'auth-user-pass') end
  elseif not (blocks.cert and blocks.key) and not blocks.pkcs12 then
    return refusal('OVPN-IMPORT-MISSING',0,'cert')
  end
  if not tls_mode then return refusal('OVPN-IMPORT-MISSING',0,'client') end
  local config={kind='openvpn',directives=directives,blocks=blocks,remotes=remotes,dev_type=dev_type,dropped=dropped}
  if auth_user_pass then config.username,config.password=username,password end
  return config
end

function M.summary(config,null)
  if null==nil then null=false end
  if config.kind=='wireguard' then
    local peers={}
    for i,p in ipairs(config.peers) do
      peers[i]={endpoint_host=p.endpoint_host,endpoint_port=p.endpoint_port,allowed_ips=#p.allowed_ips,preshared_key=p.preshared_key~=nil}
    end
    local addresses,dns={},{}
    for i,v in ipairs(config.interface.addresses) do addresses[i]=v end
    for i,v in ipairs(config.interface.dns) do dns[i]=v end
    return {kind='wireguard',addresses=addresses,dns=dns,peers=peers}
  end
  local remotes,blocks,dropped={},{},{}
  for i,r in ipairs(config.remotes) do remotes[i]={host=r.host,port=r.port,proto=r.proto or null} end
  for name in pairs(config.blocks) do blocks[#blocks+1]=name end
  table.sort(blocks)
  for i,v in ipairs(config.dropped) do dropped[i]=v end
  return {kind='openvpn',remotes=remotes,blocks=blocks,credentials=config.username~=nil,dropped=dropped}
end

-- a12-70 (vpn_import.wants_exit_notify: the meaning): a UDP client we start ourselves tells the server it leaves on SIGTERM
function M.wants_exit_notify(config)
  for _,d in ipairs(config.directives) do
    local w1,w2=d:match('^(%S+)%s*(%S*)')
    if w1=='explicit-exit-notify' then return false end
    if w1=='proto' and w2:sub(1,3)=='tcp' then return false end
  end
  for _,r in ipairs(config.remotes) do if type(r.proto)=='string' and r.proto:sub(1,3)=='tcp' then return false end end
  return true
end

function M.render_openvpn(config,device,auth_path)
  local out={'# written by HomenS.AI Auto VPN «Добавить VPN-канал» from a checked provider file; do not add script hooks',
    'dev '..device,'dev-type '..config.dev_type}
  for _,d in ipairs(config.directives) do out[#out+1]=d end
  if M.wants_exit_notify(config) then out[#out+1]='explicit-exit-notify 1' end  -- a12-70 (vpn_import.wants_exit_notify)
  if config.username then out[#out+1]='auth-user-pass '..auth_path;out[#out+1]='auth-nocache' end
  for _,name in ipairs(M.OVPN_BLOCKS) do
    local b=config.blocks[name]
    if b then out[#out+1]='<'..name..'>';out[#out+1]=(b:gsub('\n+$',''));out[#out+1]='</'..name..'>' end
  end
  return table.concat(out,'\n')..'\n'
end

local function valid_name(name)
  return type(name)=='string' and #name>=1 and #name<=11 and name:match('^[A-Za-z][A-Za-z0-9_]*$')~=nil
end

function M.plan(kind,name,config,existing)
  if not valid_name(name) then return nil,'VPN-IMPORT-NAME' end
  for _,e in ipairs(existing or {}) do if type(e)=='string' and e:lower()==name:lower() then return nil,'VPN-IMPORT-NAME-EXISTS' end end
  if kind=='wireguard' then
    local i=config.interface
    local uci={{'set','network.'..name..'=interface'},{'set','network.'..name..'.proto=wireguard'},
      {'set','network.'..name..'.private_key='..i.private_key}}
    for _,a in ipairs(i.addresses) do uci[#uci+1]={'add_list','network.'..name..'.addresses='..a} end
    for _,d in ipairs(i.dns) do uci[#uci+1]={'add_list','network.'..name..'.dns='..d} end
    if i.mtu then uci[#uci+1]={'set',string.format('network.%s.mtu=%d',name,i.mtu)} end
    if i.listen_port then uci[#uci+1]={'set',string.format('network.%s.listen_port=%d',name,i.listen_port)} end
    for k,p in ipairs(config.peers) do
      local s=string.format('network.%s_peer%d',name,k)
      uci[#uci+1]={'set',s..'=wireguard_'..name}
      -- item 159 F-08: the channel is shown by its first peer's description: the bare name for one peer ('wgtest',
      -- not 'wgtest 1'); numbered only when the file has several peers
      uci[#uci+1]={'set',#config.peers>1 and string.format('%s.description=%s %d',s,name,k) or string.format('%s.description=%s',s,name)}
      uci[#uci+1]={'set',s..'.public_key='..p.public_key}
      if p.preshared_key then uci[#uci+1]={'set',s..'.preshared_key='..p.preshared_key} end
      uci[#uci+1]={'set',s..'.endpoint_host='..p.endpoint_host}
      uci[#uci+1]={'set',string.format('%s.endpoint_port=%d',s,p.endpoint_port)}
      if p.keepalive then uci[#uci+1]={'set',string.format('%s.persistent_keepalive=%d',s,p.keepalive)} end
      for _,a in ipairs(p.allowed_ips) do uci[#uci+1]={'add_list',s..'.allowed_ips='..a} end
      -- no routes from AllowedIPs (0.0.0.0/0 would take the router's own traffic); vpn_import.py says why
      uci[#uci+1]={'set',s..'.route_allowed_ips=0'}
    end
    return {uci=uci,commit={'network'},files={},after={{'ubus','call','network','reload'}}}
  elseif kind=='openvpn' then
    local device=(config.dev_type=='tap' and 'tap_' or 'tun_')..name
    local path=M.OPENVPN_DIR..'/homensai_'..name..'.ovpn'
    local auth=M.OPENVPN_DIR..'/homensai_'..name..'.auth'
    local files={{path=path,mode=384,content=M.render_openvpn(config,device,auth)}}
    if config.username then files[#files+1]={path=auth,mode=384,content=config.username..'\n'..config.password..'\n'} end
    local uci={{'set','openvpn.'..name..'=openvpn'},{'set','openvpn.'..name..'.enabled=1'},{'set','openvpn.'..name..'.config='..path},
      {'set','network.'..name..'=interface'},{'set','network.'..name..'.proto=none'},{'set','network.'..name..'.device='..device}}
    -- the inert netifd interface is committed first, the live openvpn section last (fuzz finding F2; vpn_import.py)
    return {uci=uci,commit={'network','openvpn'},files=files,after={{'ubus','call','network','reload'},{'/etc/init.d/openvpn','start',name}}}
  end
  return nil,'VPN-IMPORT-KIND'
end

function M.request(body,platform,existing,null)
  if type(body)~='table' or (body.kind~='wireguard' and body.kind~='openvpn') or type(body.file)~='string' then
    return refusal('VPN-IMPORT-REQUEST')
  end
  local username,password=body.username,body.password
  if type(username)~='string' then username=nil end
  if type(password)~='string' then password=nil end
  if (username==nil or username=='') and (password==nil or password=='') then username,password=nil,nil end
  local config,bad
  if body.kind=='wireguard' then config,bad=M.parse_wireguard(body.file) else config,bad=M.parse_openvpn(body.file,username,password) end
  if not config then return nil,bad end
  local result={summary=M.summary(config,null),plan=false}
  if body.check_only==true then return result end
  if platform=='gl' then return refusal('VPN-IMPORT-GL-USE-PANEL') end
  if platform~='plain-openwrt' then return refusal('VPN-IMPORT-PLATFORM-UNKNOWN') end
  local writes,code=M.plan(body.kind,body.name,config,existing)
  if not writes then return refusal(code) end
  result.plan=writes
  return result
end

-- created_sections(writes, config): the sections the plan creates in one UCI config ('set config.section=type').
function M.created_sections(writes,config)
  local out,seen={},{}
  for _,op in ipairs(writes.uci) do
    if op[1]=='set' and #op==2 then
      local c,name=tostring(op[2]):match('^([%w_]+)%.([%w_]+)=[%w_]+$')
      if c==config and not seen[name] then seen[name]=true;out[#out+1]=name end
    end
  end
  return out
end

-- apply(writes, io): the Python apply() rules. io: exists(path), write(path, mode, content) -> true|nil, remove(path),
-- execute(argv) -> exit code. Files first (an existing file is never overwritten), then UCI, commit config by config; any
-- failure reverts the staged changes of every config, compensates a config committed before the failure (its new
-- sections deleted and committed again: fuzz finding F2) and removes the files written here (VPN-IMPORT-WRITE-FAILED).
-- When a revert or a compensation step fails too, the files stay (a committed or staged section may point to them):
-- VPN-IMPORT-ROLLBACK-INCOMPLETE.
-- Then the reload/start steps (their result ignored).
function M.apply(writes,io_)
  local written,committed={},{}
  local function step(argv) local ok,rc=pcall(io_.execute,argv);return ok and rc==0 end
  local ok=pcall(function()
    for _,f in ipairs(writes.files) do
      if io_.exists(f.path) then error('exists') end
      if not io_.write(f.path,f.mode,f.content) then error('write') end
      written[#written+1]=f.path
    end
    for _,op in ipairs(writes.uci) do
      local argv={'uci','-q'};for _,a in ipairs(op) do argv[#argv+1]=a end
      if io_.execute(argv)~=0 then error('uci') end
    end
    for _,config in ipairs(writes.commit) do
      if io_.execute({'uci','-q','commit',config})~=0 then error('commit') end
      committed[#committed+1]=config
    end
  end)
  if not ok then
    -- a failed revert leaves staged changes the next `uci commit` of anyone would make live: incomplete too
    local left=false
    for _,config in ipairs(writes.commit) do if not step({'uci','-q','revert',config}) then left=true end end
    for i=#committed,1,-1 do
      local config,all=committed[i],true
      for _,name in ipairs(M.created_sections(writes,config)) do
        if not step({'uci','-q','delete',config..'.'..name}) then all=false end
      end
      if not (all and step({'uci','-q','commit',config})) then step({'uci','-q','revert',config});left=true end
    end
    if left then return 'VPN-IMPORT-ROLLBACK-INCOMPLETE' end
    for _,path in ipairs(written) do pcall(io_.remove,path) end
    return 'VPN-IMPORT-WRITE-FAILED'
  end
  for _,argv in ipairs(writes.after) do pcall(io_.execute,argv) end
  return nil
end

-- proto_notice(kind, handlers): after a WireGuard channel is written, the answer of `ubus call network get_proto_handlers`
-- (decoded) must name 'wireguard'. netifd learns its protocol handlers only when it starts, so right after wireguard-tools
-- was installed (VPN-PACKAGES-MISSING fix) it does not know the new interface (emulator run 08.11.2026: NO_DEVICE).
-- -> 'WIREGUARD-NETIFD-RESTART-NEEDED' (reboot once, or /etc/init.d/network restart) | nil. Unknown answer: nil.
function M.proto_notice(kind,handlers)
  if kind~='wireguard' or type(handlers)~='table' then return nil end
  if handlers.wireguard~=nil then return nil end
  return 'WIREGUARD-NETIFD-RESTART-NEEDED'
end

return M
