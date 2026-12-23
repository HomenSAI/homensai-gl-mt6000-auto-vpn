-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module, stage G (phase F6): OpenVPN driven by the module itself (pure, no I/O). Python twin: py/ov_ovpn.py
-- (the reference; read its header: one process per host, unix management socket in a 0700 directory, management-hold,
-- management-query-passwords + auth-nocache, auth-retry none, AUTH_FAILED policy, SIGTERM -> EXITING -> SIGKILL after
-- 3 s, nobind, one remote, short timeouts, persist-tun, route-nopull + pull-filter, GCM data-ciphers, bytecount life).
--   M.check(spec,run_dir)  M.argv(spec,run_dir)  M.boot_lines()  M.auth_reply(user,password)  M.parse(line)
--   M.event_code(ev)  M.may_try(st,host,now,cfg,facts)  M.started(st,now)  M.auth_failed(st,host,now,cfg,facts)
--   M.connected(st,host)  M.clear_excluded(st)  M.stop_steps(pid,cfg)  M.stop_result(...)  M.bytes_track(h,now,ev,tick)
--   M.session(host,port)  M.session_step(sess,ev,now) -> sess,actions,verdict  M.stopping(sess)
local codes=require('ov_codes')
local S=require('ov_stops')
local M={}
local function C(key) return codes.code(key) end

-- lesson 11 (stand X2): a login refusal pauses NEW logins of the whole account 300 -> 600 -> 1200 -> 1800 s after the
-- last refusal (auth_backoff, a user setting); no host is ever paused, counted against or excluded for it
-- a12-73: every stop / limit value comes from ov_stops (see py/ov_ovpn.CFG)
M.CFG={auth_backoff=S.val('ovpn_auth_pause'),auth_account_hosts=2,auth_window=3600,
  login_pace=S.val('ovpn_login_pace'),login_window=600,  -- owner 25.11 (see py)
  stop_wait=S.val('ovpn_stop_wait'),kill_pause=S.val('ovpn_kill_pause'),account_sessions=S.val('session_budget'),sessions_others=S.knob('sessions_others'),
  attempts_per_min=S.val('storm'),
  -- stage G part 3: a NON-password failure holds the host 60 -> 120 -> 300 s (VPN-OWN-127), never while the WAN is down
  soft_backoff=S.val('ovpn_soft_backoff'),soft_window=S.val('ovpn_soft_window'),
  -- a12-82: the login gap, the unclean pause, the calm retry of the only host (see py/ov_ovpn.CFG)
  login_gap=S.val('ovpn_login_gap'),unclean_pause=S.val('ovpn_unclean_pause'),self_retry=S.val('ovpn_self_retry'),
  linger=S.val('ovpn_session_linger'),  -- a12-103: the window after a boot that interrupted our own session (see py)
  later_gap=S.val('ovpn_later_round'),  -- a12-111 lateround (owner 01.12): a later round's login spacing, 0 = off (see py)
  session_gap=S.val('ovpn_session_gap'),  -- a12-111 sessgap (owner 01.12): the pause after the last session's exit (see py)
  sessions_default=2,  -- a12-111 onesession (owner 01.12 ~12:40): the OpenVPN sessions of an unknown account; rc4 (owner 02.12): 2 (see py)
  stops={}}  -- owner 30.11: a failed host is held 180 s (ovpn_soft_backoff = ovpn_fail_hold; was 30 min, see py/ov_ovpn.CFG)
local LISTS={auth_backoff=true,soft_backoff=true,self_retry=true}
local ZERO_OK={login_gap=true,unclean_pause=true,linger=true,later_gap=true,session_gap=true}  -- a12-82: 0 = the rule never waits
M.LATE=S.val('late_tick');M.TXNORX=S.val('ovpn_txnorx')
M.CIPHERS='AES-256-GCM:AES-128-GCM:CHACHA20-POLY1305'
M.FALLBACK='AES-256-CBC'
local COMP={yes=true,no=true,adaptive=true}
local CBC_OK={['AES-256-CBC']=true,['AES-128-CBC']=true,['AES-256-GCM']=true,['AES-128-GCM']=true,
  ['CHACHA20-POLY1305']=true}
local AUTH_OK={SHA1=true,SHA256=true,SHA384=true,SHA512=true}
M.PULL_IGNORE={'redirect-gateway','route','route-ipv6','ifconfig-ipv6','dhcp-option','dns','ping-restart','ping',
  'block-outside-dns','register-dns','inactive','echo','tun-mtu','redirect-private'}  -- a12-96: + 'ping'; a12-97 SEC-02: + the last 4 (see py)
-- a12-97 SEC-02: the compression framing and --allow-compression; the pushed tunnel address inside a router network (see py)
M.PULL_IGNORE_COMP={'comp-lzo','compress'}
M.NETS_MAX=32;M.REJECT_MAX=64;M.REJECT_SPLIT=16
M.PUSH_REJECTED='Pushed option rejected by filter'
M.SESSION_LIMIT='Maximum connection limit reached'  -- a12-111 (c): = ov_prov.SESSION_LIMIT (Proton, VPN-OWN-569)
-- lab L8 (2.5.1): AUTH_FAILED + EEN gives EXITING 'exit-with-notification', not 'auth-failure': the refusal is known
-- only from >PASSWORD:Verification Failed; 'stopped' is our stop only when the module sent SIGTERM itself
local DETAIL={['auth-failure']='auth',['tls-error']='tls',server_poll='silent',['connection-timeout']='silent',
  ['ping-restart']='ping',['remote-exit']='remote-exit',['no-push-reply']='push',SIGTERM='stopped',
  ['exit-with-notification']='stopped',SIGINT='stopped'}
local KIND_CODE={auth='OWN-OVPN-AUTH-FAILED',tls='OWN-OVPN-TLS-ERROR',silent='OWN-OVPN-TLS-ERROR',
  push='OWN-OVPN-TLS-ERROR',ping='OWN-OVPN-PING-RESTART',['remote-exit']='OWN-OVPN-REMOTE-EXIT',
  pushlan='OWN-OVPN-PUSH-LAN'}  -- a12-97 SEC-02

local function num(v) return type(v)=='number' end
local function int(v) return type(v)=='number' and v==math.floor(v) end
local function digits(s) return type(s)=='string' and s:find('^%d+$')~=nil end
local function keys(t) local o={};for k in pairs(t) do o[#o+1]=k end;table.sort(o);return o end
local function split(s,sep,max)
  local out,i={},1
  while true do
    if max and #out==max then out[#out+1]=s:sub(i);break end
    local j=s:find(sep,i,true)
    if not j then out[#out+1]=s:sub(i);break end
    out[#out+1]=s:sub(i,j-1);i=j+1
  end
  return out
end
local function starts(s,p) return s:sub(1,#p)==p end

local function ipv4(s)
  if type(s)~='string' then return false end
  local f=split(s,'.')
  if #f~=4 then return false end
  for _,o in ipairs(f) do
    if not digits(o) or #o>3 or (#o>1 and o:sub(1,1)=='0') or tonumber(o)>255 then return false end
  end
  return true
end
local function path(p)
  if type(p)~='string' or #p<2 or #p>201 or not p:find('^/[%w%._/%-]+$') then return false end
  for _,seg in ipairs(split(p,'/')) do if seg=='..' then return false end end
  return true
end

-- shared with ov_ovprof (stage G part 2)
M.ipv4=ipv4;M.digits=digits;M.COMP=COMP;M.CBC_OK=CBC_OK;M.AUTH_OK=AUTH_OK

M.X509_TYPES={subject=true,name=true,['name-prefix']=true}
-- Nano p2 X1: any printable name of an X.509 subject, spaces too; no quote, backslash or leading '-' (see py x509_ok)
function M.x509_ok(v)
  return type(v)=='string' and #v>=1 and #v<=256 and v:find('^[ !#-&(-Z%[%]^-~]+$')~=nil and v:sub(1,1)~='-'
    and v:sub(1,1)~=' ' and v:sub(-1)~=' '
end

-- a12-97 SEC-02: 'a.b.c.d/p' -> address number, prefix | nil (see py _net_ok)
local function net_ok(v)
  if type(v)~='string' then return nil end
  local ip,p=v:match('^([^/]*)/([^/]*)$')
  if ip==nil or not ipv4(ip) or not digits(p) or #p>2 or tonumber(p)>32 then return nil end
  local f=split(ip,'.')
  return ((tonumber(f[1])*256+tonumber(f[2]))*256+tonumber(f[3]))*256+tonumber(f[4]),tonumber(p)
end
local function quad(a) return math.floor(a/16777216),math.floor(a/65536)%256,math.floor(a/256)%256,a%256 end

-- a12-97 SEC-02: `ip -j -4 addr show` -> the router's IPv4 networks but lo and our ov* devices (see py local_nets)
function M.local_nets(text)
  local okj,json=pcall(require,'cjson')
  if not okj or type(text)~='string' or text=='' then return {} end
  local ok,v=pcall(json.decode,text)
  if not ok or type(v)~='table' then return {} end
  local out,seen={},{}
  for _,x in ipairs(v) do
    local name=type(x)=='table' and x.ifname or nil
    if type(name)=='string' and name~='lo' and name:sub(1,2)~='ov' and type(x.addr_info)=='table' then
      for _,a in ipairs(x.addr_info) do
        local pl=type(a)=='table' and a.prefixlen or nil
        if type(a)=='table' and a.family=='inet' and type(a['local'])=='string' and int(pl) and pl>=0 and pl<=32 then
          local n=net_ok(a['local']..'/'..string.format('%d',pl))
          if n~=nil then
            local base=n-n%(2^(32-pl))
            local a1,a2,a3,a4=quad(base)
            local t=string.format('%d.%d.%d.%d/%d',a1,a2,a3,a4,pl)
            if not seen[t] and #out<M.NETS_MAX then seen[t]=true;out[#out+1]=t end
          end
        end
      end
    end
  end
  return out
end

-- a12-97 SEC-02: networks -> the starts of a pushed `ifconfig <address>` line inside them for --pull-filter reject (see py)
function M.ifconfig_rejects(nets)
  local out,seen={},{}
  for _,v in ipairs(type(nets)=='table' and nets or {}) do
    local n,p=net_ok(v)
    if n~=nil then
      local base=n-n%(2^(32-p))
      local k=p
      if p%8~=0 then
        k=(math.floor(p/8)+1)*8
        if 2^(k-p)>M.REJECT_SPLIT then k=math.floor(p/8)*8 end
      end
      if k~=0 then
        local cnt=k>p and 2^(k-p) or 1
        for j=0,cnt-1 do
          local o={quad(base+j*2^(32-k))}
          local parts={}
          for i=1,k/8 do parts[i]=string.format('%d',o[i]) end
          local t='ifconfig '..table.concat(parts,'.')..(k<32 and '.' or ' ')
          if not seen[t] and #out<M.REJECT_MAX then seen[t]=true;out[#out+1]=t end
        end
      end
    end
  end
  return out
end

function M.check(spec,run_dir)
  if type(spec)~='table' then return 'spec' end
  if type(spec.dev)~='string' or not spec.dev:find('^ovo%d%d?$') then return 'dev' end
  if not ipv4(spec.host) then return 'host' end
  if not int(spec.port) or spec.port<1 or spec.port>65535 then return 'port' end
  if spec.proto~='udp' and spec.proto~='tcp' then return 'proto' end
  if not path(run_dir) then return 'run_dir' end
  if not path(spec.ca) then return 'ca' end
  for _,k in ipairs({'tls_auth','tls_crypt'}) do
    if spec[k]~=nil and not path(spec[k]) then return k end
  end
  if spec.tls_auth~=nil and spec.tls_crypt~=nil then return 'tls_both' end
  if spec.key_direction~=nil and spec.key_direction~=0 and spec.key_direction~=1 then return 'key_direction' end
  if spec.comp_lzo~=nil and not COMP[spec.comp_lzo] then return 'comp_lzo' end
  if spec.cipher~=nil and not CBC_OK[spec.cipher] then return 'cipher' end
  if spec.auth~=nil and not AUTH_OK[spec.auth] then return 'auth' end
  if spec.mark~=nil and (not int(spec.mark) or spec.mark<=0 or spec.mark>=2^32) then return 'mark' end
  if spec.mtu~=nil and (not int(spec.mtu) or spec.mtu<1280 or spec.mtu>1500) then return 'mtu' end
  -- a12-72e Ф6: verify-x509-name of the profile (see py)
  if spec.x509~=nil and not M.x509_ok(spec.x509) then return 'x509' end
  if spec.x509_type~=nil and (spec.x509==nil or not M.X509_TYPES[spec.x509_type]) then return 'x509' end
  local ln=spec.lan_nets  -- a12-97 SEC-02: the router's networks (M.local_nets), optional
  if ln~=nil then
    if type(ln)~='table' or #ln>M.NETS_MAX or (next(ln)~=nil and ln[1]==nil) then return 'lan_nets' end
    for k,x in pairs(ln) do if type(k)~='number' or net_ok(x)==nil then return 'lan_nets' end end
  end
  return nil
end


local function add(a,...) for _,v in ipairs({...}) do a[#a+1]=v end end
local function istr(v) return string.format('%d',v) end

function M.argv(spec,run_dir)
  local why=M.check(spec,run_dir)
  if why~=nil then return nil,{code=C('OWN-OVPN-SPEC-BAD'),reason=why} end
  local d=run_dir:gsub('/+$','')
  local a={'openvpn','--client','--dev',spec.dev,'--dev-type','tun','--nobind',
    '--remote',spec.host,istr(spec.port),spec.proto,'--proto',spec.proto,
    '--resolv-retry','0','--connect-retry','1','5','--connect-retry-max','1',
    '--server-poll-timeout','10','--hand-window','20',
    '--management',d..'/mgmt.sock','unix','--management-hold','--management-query-passwords',
    '--auth-user-pass','--auth-nocache','--auth-retry','none',
    '--persist-tun','--persist-key','--route-nopull','--route-noexec'}
  for _,opt in ipairs(M.ifconfig_rejects(spec.lan_nets or {})) do add(a,'--pull-filter','reject',opt) end  -- a12-97 SEC-02
  for _,opt in ipairs(M.PULL_IGNORE) do add(a,'--pull-filter','ignore',opt) end
  if spec.comp_lzo~=nil then for _,opt in ipairs(M.PULL_IGNORE_COMP) do add(a,'--pull-filter','ignore',opt) end end
  add(a,'--allow-compression',(spec.comp_lzo=='yes' or spec.comp_lzo=='adaptive') and 'asym' or 'no')  -- a12-97 SEC-02 (VORACLE)
  add(a,'--ping','10','--ping-restart','180','--reneg-sec','0','--script-security','1',  -- a12-96: 180 (see py PULL_IGNORE)
    '--remote-cert-tls','server','--ca',spec.ca,
    '--data-ciphers',M.CIPHERS,'--data-ciphers-fallback',spec.cipher or M.FALLBACK)
  if spec.proto=='udp' then add(a,'--explicit-exit-notify','2') end
  if spec.tls_auth~=nil then add(a,'--tls-auth',spec.tls_auth,istr(spec.key_direction or 1)) end
  if spec.tls_crypt~=nil then add(a,'--tls-crypt',spec.tls_crypt) end
  if spec.auth~=nil then add(a,'--auth',spec.auth) end
  if spec.comp_lzo~=nil then add(a,'--comp-lzo',spec.comp_lzo) end
  if spec.mark~=nil then add(a,'--mark',istr(spec.mark)) end
  if spec.mtu~=nil then add(a,'--tun-mtu',istr(spec.mtu)) end
  if spec.x509~=nil then  -- a12-72e Ф6: the server certificate must carry the name of the chosen server
    add(a,'--verify-x509-name',spec.x509)
    if spec.x509_type~=nil then add(a,spec.x509_type) end
  end
  add(a,'--writepid',d..'/pid','--verb','3')
  return a,nil
end

-- a12-98 (stand -97: adopted -96 processes without the new flags): a command line -> the sorted set of its option tokens (see py)
function M.argv_tokens(a)
  local x={}
  for _,v in ipairs(type(a)=='table' and a or {}) do if type(v)=='string' then x[#x+1]=v end end
  local set,out,i={},{},2
  while i<=#x do
    if string.sub(x[i],1,2)~='--' then i=i+1
    else
      local j=i+1
      while j<=#x and string.sub(x[j],1,2)~='--' do j=j+1 end
      local vals={}
      for k=i+1,j-1 do vals[#vals+1]=string.sub(x[k],1,1)=='/' and '<path>' or x[k] end
      if x[i]=='--pull-filter' and #vals>=2 and vals[1]=='reject' and string.sub(vals[2],1,9)=='ifconfig ' then vals={'reject','ifconfig'} end
      local tok=x[i]
      if #vals>0 then tok=tok..' '..table.concat(vals,' ') end
      if not set[tok] then set[tok]=true;out[#out+1]=tok end
      i=j
    end
  end
  table.sort(out)
  return out
end
function M.argv_drift(want,have)  -- a12-98: ['+token' missing in the process, '-token' only the process has it] (see py)
  local w,h={},{}
  for _,t in ipairs(M.argv_tokens(want)) do w[t]=true end
  for _,t in ipairs(M.argv_tokens(have)) do h[t]=true end
  local out={}
  for t in pairs(w) do if not h[t] then out[#out+1]='+'..t end end
  for t in pairs(h) do if not w[t] then out[#out+1]='-'..t end end
  table.sort(out)
  return out
end

function M.boot_lines() return {'state on all','bytecount 1','log on all','hold release'} end

local function quote(s) return '"'..s:gsub('\\','\\\\'):gsub('"','\\"')..'"' end

function M.auth_reply(user,password)
  for _,v in ipairs({user or false,password or false}) do
    if type(v)~='string' or v=='' or #v>256 or v:find('%c') then return nil,C('OWN-OVPN-SECRET-BAD') end
  end
  return {'username "Auth" '..quote(user),'password "Auth" '..quote(password)},nil
end

function M.parse(line)
  if type(line)~='string' then return {ev='other'} end
  local s=line:gsub('[\r\n]+$','')
  if starts(s,'>STATE:') then
    local f=split(s:sub(8),',')
    for i=#f+1,6 do f[i]='' end
    local ev={ev='state',t=digits(f[1]) and tonumber(f[1]) or nil,state=f[2],detail=f[3],
      ['local']=f[4]~='' and f[4] or nil,remote=f[5]~='' and f[5] or nil,rport=digits(f[6]) and tonumber(f[6]) or nil}
    if f[2]=='EXITING' or f[2]=='RECONNECTING' then ev.kind=DETAIL[f[3]] or 'other' end
    return ev
  end
  if starts(s,'>BYTECOUNT:') then
    local f=split(s:sub(12),',')
    if #f==2 and digits(f[1]) and digits(f[2]) then return {ev='bytes',rx=tonumber(f[1]),tx=tonumber(f[2])} end
    return {ev='other'}
  end
  if starts(s,'>PASSWORD:') then
    local body=s:sub(11)
    if starts(body,"Need 'Auth'") then return {ev='need_auth'} end
    if starts(body,"Verification Failed: 'Auth'") then  -- a12-111 (Nano X2): the reason in the notification itself (see py)
      if string.find(string.lower(body),string.lower(M.SESSION_LIMIT),1,true) then return {ev='auth_failed',session_limit=true} end
      return {ev='auth_failed'}
    end
    if starts(body,'Auth-Token:') then return {ev='auth_token'} end
    return {ev='password_other'}
  end
  if starts(s,'>HOLD:') then return {ev='hold'} end
  if starts(s,'>FATAL:') then return {ev='fatal',text=s:sub(8,207)} end
  if starts(s,'>LOG:') then
    local f=split(s:sub(6),',',2)
    local text=#f==3 and f[3] or ''
    local out={ev='log',text=text:sub(1,200),auth_failed=text:find('AUTH_FAILED',1,true)~=nil}
    if text:find('AUTH_FAILED',1,true)~=nil and text:lower():find(M.SESSION_LIMIT:lower(),1,true)~=nil then
      out.session_limit=true  -- a12-111 (c): the account's connection limit (VPN-OWN-569), not the password / the rate
    end
    return out
  end
  if starts(s,'>INFO:') then return {ev='info'} end
  if starts(s,'SUCCESS:') then return {ev='reply',ok=true} end
  if starts(s,'ERROR:') then return {ev='reply',ok=false} end
  return {ev='other'}
end

function M.event_code(ev)
  if type(ev)~='table' then return nil end
  if ev.ev=='auth_failed' or (ev.ev=='log' and ev.auth_failed==true) then return C('OWN-OVPN-AUTH-FAILED') end
  if ev.ev=='fatal' then return C('OWN-OVPN-FATAL') end
  if ev.ev~='state' then return nil end
  if ev.state=='CONNECTED' then
    return ev.detail=='SUCCESS' and C('OWN-OVPN-CONNECTED') or C('OWN-OVPN-TLS-ERROR')
  end
  local k=KIND_CODE[ev.kind]
  return k and C(k) or nil
end

local NORM=setmetatable({},{__mode='k'})  -- a13-150: the tables M.norm / M.norm_cfg checked already
local function cfg_of(cfg)
  if type(cfg)=='table' and NORM[cfg] then return cfg end
  local out={}
  for k,v in pairs(M.CFG) do out[k]=v end
  if type(cfg)=='table' then
    for k,v in pairs(cfg) do
      if k=='stops' then
        if type(v)=='table' then out[k]=S.conf(v) end
      elseif M.CFG[k]~=nil then
        if LISTS[k] then
          if type(v)=='table' and #v>0 then
            local ok=true
            for _,x in ipairs(v) do if not int(x) or x<=0 then ok=false end end
            if ok then out[k]=v end
          end
        elseif int(v) and (v>=1 or (ZERO_OK[k] and v==0)) then out[k]=v end
      end
    end
  end
  local ab={}  -- a login pause never below 60 s (R13 / X2)
  for i,x in ipairs(out.auth_backoff) do ab[i]=math.max(x,60) end
  out.auth_backoff=ab
  return out
end

-- a12-97 (C1/C2, see py ov_ovpn GL_COOL): st.glcool = {at = the uptime of the GL client stop, hosts, any}
M.GL_COOL=180
M.GL_COOL_AUTH=2*M.GL_COOL
function M.glcool_norm(g)  -- -> {at, hosts (sorted, each once), any} or nil
  if type(g)~='table' or not num(g.at) then return nil end
  local seen,hosts={},{}
  for _,h in ipairs(type(g.hosts)=='table' and g.hosts or {}) do
    if type(h)=='string' and h~='' and not seen[h] then seen[h]=true;hosts[#hosts+1]=h end
  end
  table.sort(hosts)
  return {at=g.at,hosts=hosts,any=g.any==true}
end
local function glcool_host(s,host)
  local g=s.glcool
  if g==nil then return nil end
  if g.any then return g end
  for _,h in ipairs(g.hosts) do if h==host then return g end end
  return nil
end
-- a12-103: st.linger = {at = the uptime of the boot that found our session interrupted, used} (see py linger_norm)
function M.linger_norm(g)
  if type(g)~='table' or not num(g.at) then return nil end
  return {at=g.at,used=g.used==true}
end
local function st_of(st)
  st=type(st)=='table' and st or {}
  local fails,paused,recent,att={},{},{},{}
  for h,n in pairs(type(st.fails)=='table' and st.fails or {}) do if int(n) and n>0 then fails[h]=n end end
  for h,t in pairs(type(st.paused)=='table' and st.paused or {}) do if num(t) then paused[h]=t end end
  for _,r in ipairs(type(st.recent)=='table' and st.recent or {}) do
    if type(r)=='table' and #r==2 and type(r[1])=='string' and num(r[2]) then recent[#recent+1]={r[1],r[2]} end
  end
  local acc=type(st.account)=='table' and st.account or {}
  local hs,hl={},{}
  for _,h in ipairs(type(acc.hosts)=='table' and acc.hosts or {}) do if type(h)=='string' then hs[h]=true end end
  for h in pairs(hs) do hl[#hl+1]=h end
  table.sort(hl)
  acc={n=(int(acc.n) and acc.n>=0) and acc.n or 0,['until']=num(acc['until']) and acc['until'] or nil,
    last=num(acc.last) and acc.last or nil,hosts=hl,acct=acc.acct==true}
  for _,t in ipairs(type(st.att)=='table' and st.att or {}) do if num(t) then att[#att+1]=t end end
  local logins={}  -- owner 25.11 (see py)
  for _,t in ipairs(type(st.logins)=='table' and st.logins or {}) do if num(t) then logins[#logins+1]=t end end
  local held,soft={},{}
  for h,t in pairs(type(st.held)=='table' and st.held or {}) do if num(t) then held[h]=t end end
  for h,r in pairs(type(st.soft)=='table' and st.soft or {}) do
    if type(r)=='table' and #r==2 and int(r[1]) and r[1]>0 and num(r[2]) then soft[h]={r[1],r[2]} end
  end
  -- lesson 11: an old state's 'excluded' list is dropped (a refusal is the account's rate limit, never the host's fault)
  -- a12-82: the account's anchors of the login gap ('last') and of the unclean pause ('unclean'), present only when known (see py)
  local lt=nil  -- a12-97 (critic A-07): a local start error per host, RAM only, present only when known (see py)
  for h,t in pairs(type(st.ltry)=='table' and st.ltry or {}) do if type(h)=='string' and num(t) then lt=lt or {};lt[h]=t end end
  return {fails=fails,paused=paused,excluded={},recent=recent,account=acc,att=att,held=held,soft=soft,logins=logins,
    last=num(st.last) and st.last or nil,unclean=num(st.unclean) and st.unclean or nil,ltry=lt,
    closed=num(st.closed) and st.closed or nil,  -- a12-111 sessgap: the exit of the account's last process, RAM only (see py)
    glcool=M.glcool_norm(st.glcool),  -- a12-97 (C1/C2): the hosts GL's OpenVPN client just left, RAM only (see py)
    linger=M.linger_norm(st.linger)}  -- a12-103: a boot interrupted our own session, RAM only (see py)
end
-- a13-150 (MT3000: 23 % of the daemon's processor time went into st_of, three times per host and call): a caller that only READS the memory many times
-- (ov_ovprof.candidates / pick) checks it once; the readers below take such a memory as it is. Lua only: the reference has no such cost
function M.norm(st)
  if type(st)=='table' and NORM[st] then return st end
  local s=st_of(st)
  NORM[s]=true
  return s
end
function M.norm_cfg(cfg) local c=cfg_of(cfg);NORM[c]=true;return c end
local function ro(st) if type(st)=='table' and NORM[st] then return st end return st_of(st) end
local function has(l,v) for _,x in ipairs(l) do if x==v then return true end end;return false end

-- a12-73: a host the walk already tried (a soft record younger than failed_memory, or a refused login; see py tried)
-- a12-83 R82-06: the soft record r is older than the member's current failure episode ep (see py _before)
local function before(r,ep) return num(ep) and r~=nil and r[2]<ep end
function M.tried(st,host,now,ep)  -- a12-83 R82-06: ep = a failure of an EARLIER episode never makes a host tried in this one (see py)
  local s=ro(st)
  local r=s.soft[host]
  -- a12-95 F95G-02: a host failed inside the episode stays tried for the whole episode (see py)
  if r~=nil and not before(r,ep) and (now==nil or (now-r[2]>=0 and now-r[2]<S.val('failed_memory'))
    or (type(ep)=='number' and now>=r[2] and r[2]>=ep)) then return true end
  local lt=(s.ltry or {})[host]  -- a12-97 A-07: a local start error - tried in this episode alike, no hold (see py)
  if lt~=nil and not (type(ep)=='number' and lt<ep) and (now==nil or (now-lt>=0 and now-lt<S.val('failed_memory'))
    or (type(ep)=='number' and now>=lt and lt>=ep)) then return true end
  return has(s.account.hosts,host)
end
function M.start_failed(st,host,now)  -- a12-97 (critic A-07): a LOCAL start error - tried, no soft hold, nothing for flash (see py)
  local s=st_of(st)
  s.ltry=s.ltry or {}
  s.ltry[host]=now
  return s
end
-- a12-73: when the host last failed not on the password, 0 = never (see py failed_at)
function M.has_failed(st,host) return ro(st).soft[host]~=nil end  -- a12-95: a record, whatever the sign of its time (see py)
function M.failed_at(st,host)
  local r=ro(st).soft[host]
  return r and r[2] or 0
end
-- a12-73: every refusal is a rule of ov_stops; an UNTRIED host is never refused by a rule that could hold the walk (see py may_try)
function M.may_try(st,host,now,cfg,facts)
  cfg=cfg_of(cfg)
  local s=ro(st)
  local f=type(facts)=='table' and facts or {}
  local ep=num(f.ep) and f.ep or nil  -- a12-83 R82-06: the member's failure episode (see py)
  local untried=not M.tried(s,host,now,ep)
  local prev=before(s.soft[host],ep)
  local ev=type(f.ev)=='table' and f.ev or nil
  local a=s.account
  local function held(rid,wait,fresh)
    if fresh==nil then fresh=untried end
    return not (S.decide(rid,{untried=fresh,wait=wait,ev=ev,extra={host=host}},cfg))
  end
  -- a12-111: the provider's limit of simultaneous sessions of the ACCOUNT - a NEW session never makes more (see py)
  local mx=f.acct_max
  if f.acct_new==true and (f.acct_slot==false or (int(mx) and mx>0 and int(f.acct_open) and f.acct_open+1>mx)) then  -- onesession: acct_slot
    return false,C('OWN-OVPN-ACCT-SESSIONS'),(math.floor(now/M.SESSIONS_RETRY)+1)*M.SESSIONS_RETRY
  end
  if a['until']~=nil and now<a['until'] and held('ovpn_auth_pause',a['until']) then
    local one=#a.hosts==1 and not a.acct
    return false,C(one and 'OWN-OVPN-AUTH-PAUSE' or 'OWN-OVPN-AUTH-ACCOUNT'),a['until']
  end
  local g=glcool_host(s,host)
  if g~=nil then  -- a12-97 C1: the provider still holds GL's session at this host (see py)
    local gw=M.gl_cool_wait(cfg)
    if gw>0 and now-g.at>=0 and now-g.at<gw and held('ovpn_unclean_pause',g.at+gw,false) then
      return false,C('OWN-OVPN-GL-SESSION'),g.at+gw
    end
  end
  if s.paused[host]~=nil and now<s.paused[host] and held('ovpn_kill_pause',s.paused[host]) then
    return false,C('OWN-OVPN-AUTH-PAUSE'),s.paused[host]
  end
  if f.testing==true then  -- a12-110 (see py)
    -- a12-110: the continuous test while every member is dead - no soft hold / self-retry wait; the account's rules hold (see py)
  elseif f.single==true then  -- a12-82: the ONLY host of a member is retried after ovpn_self_retry, never held for good (see py)
    local r=s.soft[host]
    if r~=nil then
      local at=r[2]+math.min(S.next_wait('ovpn_self_retry',r[1],cfg,cfg.self_retry),M.fail_hold(cfg))  -- a12-112: never longer than the hold (see py)
      if now<at and not prev and held('ovpn_self_retry',at,false) then return false,C('OWN-OVPN-HOST-PAUSE'),at end
    end
  elseif s.held[host]~=nil and now<s.held[host] and not prev and held('ovpn_soft_backoff',s.held[host],false) then
    return false,C('OWN-OVPN-HOST-PAUSE'),s.held[host]
  end
  -- owner 25.11: the login pace of the account (see py)
  local lg={}
  for _,t in ipairs(s.logins) do if now-t>=0 and now-t<cfg.login_window then lg[#lg+1]=t end end
  table.sort(lg)
  if cfg.login_pace>0 and #lg>=cfg.login_pace then
    local at=lg[#lg-cfg.login_pace+1]+cfg.login_window
    if held('ovpn_login_pace',at) then return false,C('OWN-OVPN-LOGIN-PACE'),at end
  end
  if f.testing==true and not untried and cfg.login_pace>0 and #lg>0 then  -- a12-110: the test's later rounds spread evenly (see py)
    local at=lg[#lg]+cfg.login_window/cfg.login_pace
    if now<at and held('ovpn_login_pace',at,false) then return false,C('OWN-OVPN-LOGIN-PACE'),at end
  end
  local xh=nil
  if f.ext_host==host then xh=f.ext_unclean end  -- a12-98 X2: the external-death retry of THIS host (see py)
  local lok,lcode,lat=M.may_login(s,now,cfg,{ev=ev,ext_unclean=xh})  -- a12-82: the gap / the unclean pause of the account
  if not lok then return false,lcode,lat end
  if not untried and f.testing~=true and cfg.later_gap>0 and num(s.last) then  -- a12-111 lateround: a later round's spacing (see py)
    local at=s.last+cfg.later_gap
    if now<at and not (S.decide('ovpn_later_round',{untried=false,wait=at,ev=ev,extra={host=host}},cfg)) then
      return false,C('OWN-OVPN-HOST-PAUSE'),at
    end
  end
  local att,lo={},nil
  for _,t in ipairs(s.att) do if now-t<60 then att[#att+1]=t;if lo==nil or t<lo then lo=t end end end
  local ok,rid,wait=S.may_try({untried=untried,now=now,ev=ev,extra={host=host},
    storm_until=#att>=cfg.attempts_per_min and lo+60 or nil,
    session_over=num(f.sessions) and f.sessions+1>cfg.account_sessions-cfg.sessions_others},cfg)
  if not ok then return false,C(S.rule(rid).code),wait end
  return true,nil,nil
end

-- a12-82: the pause after an unclean end, never shorter than the active login gap; 0 = none (see py)
function M.unclean_wait(cfg)
  cfg=cfg_of(cfg)
  if cfg.unclean_pause<=0 or not S.active('ovpn_unclean_pause',cfg) then return 0 end
  return math.max(cfg.unclean_pause,S.active('ovpn_login_gap',cfg) and cfg.login_gap or 0)
end
function M.gl_cool_wait(cfg)  -- a12-97 C1: GL_COOL, never less than unclean_wait(); 0 when that rule is off or 0 (see py)
  local up=M.unclean_wait(cfg)
  if up>0 then return math.max(M.GL_COOL,up) end
  return 0
end
-- a12-82: the timing rules of the ACCOUNT before any process start (VPN-OWN-243 / 244; see py may_login)
function M.may_login(st,now,cfg,facts)
  cfg=cfg_of(cfg)
  local s=ro(st)
  local f=type(facts)=='table' and facts or {}
  local ev=type(f.ev)=='table' and f.ev or nil
  local function held(rid,wait) return not (S.decide(rid,{untried=false,wait=wait,ev=ev},cfg)) end
  local gap=cfg.login_gap
  if gap>0 and s.last~=nil and now-s.last>=0 and now-s.last<gap and held('ovpn_login_gap',s.last+gap) then
    return false,C('OWN-OVPN-LOGIN-GAP'),s.last+gap
  end
  local up=M.unclean_wait(cfg)
  local xu=type(f.ext_unclean)=='number' and f.ext_unclean or nil  -- a12-98 X2 (see py)
  if up>0 and s.unclean~=nil and now-s.unclean>=0 and now-s.unclean<up and not (xu~=nil and s.unclean==xu)
    and held('ovpn_unclean_pause',s.unclean+up) then
    return false,C('OWN-OVPN-UNCLEAN'),s.unclean+up
  end
  local sg=M.session_wait(cfg)  -- a12-111 sessgap (VPN-OWN-586): the exit may lie a moment ahead of now (see py)
  if sg>0 and s.closed~=nil and now-s.closed<sg and s.closed-now<sg and held('ovpn_session_gap',s.closed+sg) then
    return false,C('OWN-OVPN-SESSION-GAP'),s.closed+sg
  end
  return true,nil,nil
end
function M.session_wait(cfg)  -- a12-111 sessgap (owner 01.12, see py)
  cfg=cfg_of(cfg)
  if cfg.session_gap>0 and S.active('ovpn_session_gap',cfg) then return cfg.session_gap end
  return 0
end
function M.session_end(st,t)  -- a12-111 sessgap: an OpenVPN process of the account exited at t, the latest wins (see py)
  local s=st_of(st)
  if num(t) and (s.closed==nil or t>s.closed) then s.closed=t end
  return s
end
function M.unclean_end(st,t)  -- a12-82 (see py)
  local s=st_of(st)
  if num(t) and (s.unclean==nil or t>s.unclean) then s.unclean=t end
  return s
end
function M.unreached(st,t0)  -- a12-82 (Fable -81 L9 / L5, see py): out of the pace, still the anchor of the gap
  local s=st_of(st)
  for i,t in ipairs(s.logins) do if t==t0 then table.remove(s.logins,i);break end end
  return s
end
-- a12-82 (Fable -81 L9): a management event that proves the HOST answered (see py reached)
local REACHED_STATES={AUTH=true,GET_CONFIG=true,ASSIGN_IP=true,ADD_ROUTES=true,CONNECTED=true}
function M.reached(ev)
  if type(ev)~='table' then return false end
  if ev.ev=='state' then return REACHED_STATES[ev.state]==true end
  return M.event_code(ev)==C('OWN-OVPN-AUTH-FAILED')
end
-- a12-82 (A81-13): the owner client lines to an ADOPTED process: real-time only, no history, no hold release (see py)
function M.adopt_lines() return {'state on','bytecount 1','log on'} end
function M.login_keep(cfg) return math.max(600,cfg_of(cfg).login_window) end  -- Fable a1279 L5 (see py)
-- a12-82: the page «Настройки», section OpenVPN (see py PAGE / page_view / page_set)
M.PAGE={ovpn_login_gap={'login_gap',0,900},ovpn_login_pace={'login_pace',1,20},ovpn_auth_pause={'auth_backoff',60,1800},
  ovpn_unclean_pause={'unclean_pause',0,900},
  ovpn_fail_hold={'soft_backoff',60,1800},
  ovpn_later_round={'later_gap',0,1800},  -- a12-111 lateround (see py)
  ovpn_session_gap={'session_gap',0,120},  -- a12-111 sessgap (owner 01.12, see py)
  ovpn_sessions_default={'sessions_default',1,20}}  -- a12-111 onesession (see py)
function M.cfg_now(cfg) return cfg_of(cfg) end  -- a94 B5 (see py)
function M.fail_hold(cfg)  -- a12-112 outage (owner 30.11 ~18:50): the longest hold of a failed host, the cap of self_retry (see py)
  local m=0
  for _,x in ipairs(cfg_of(cfg).soft_backoff) do if x>m then m=x end end
  return m
end
-- a12-111 lanespare: the last words of an OpenVPN process that ended by itself, secret-like lines dropped (see py exit_tail)
M.EXIT_TAIL_LINES=20
M.EXIT_TAIL_BYTES=8192
M.EXIT_SECRET={'auth','pass','token','secret','user','cookie','crv1','challenge','push','sess','private','credential'}
function M.exit_tail(text,n)
  n=n or M.EXIT_TAIL_LINES
  local rows={}
  for ln in ((type(text)=='string' and text or '')..'\n'):gmatch('([^\n]*)\n') do
    ln=ln:gsub('\r',''):match('^%s*(.-)%s*$')
    local e=ln:match('^%d%d%d%d%-%d%d%-%d%d %d%d:%d%d:%d%d ()') or ln:match('^%u%l%l %u%l%l [ %d]%d %d%d:%d%d:%d%d %d%d%d%d ()')
    if e then ln=ln:sub(e):match('^%s*(.-)%s*$') end
    if ln~='' then rows[#rows+1]=ln end
  end
  local first=math.max(1,#rows-n+1)
  if n<=0 then first=#rows+1 end
  local out,k={},0
  for i=first,#rows do
    k=k+1
    local low,bad=rows[i]:lower(),false
    for _,w in ipairs(M.EXIT_SECRET) do if low:find(w,1,true) then bad=true;break end end
    if not bad then out[#out+1]=rows[i] end
  end
  return {lines=out,cut=k-#out}
end
function M.page_view(cfg)
  local c=cfg_of(cfg)
  return {ovpn_login_gap=c.login_gap,ovpn_login_pace=c.login_pace,ovpn_auth_pause=c.auth_backoff[1],ovpn_unclean_pause=c.unclean_pause,
    ovpn_fail_hold=M.fail_hold(c),ovpn_later_round=c.later_gap,ovpn_session_gap=c.session_gap,ovpn_sessions_default=math.min(M.SESSIONS_MAX,c.sessions_default)}
end
function M.page_set(ovpn,name,val)
  local p=M.PAGE[name]
  if p==nil or not int(val) or val<p[2] or val>p[3] then return nil end
  local out={}
  for k,v in pairs(type(ovpn)=='table' and ovpn or {}) do out[k]=v end
  if p[1]=='auth_backoff' then
    local l={val}
    for _,x in ipairs(M.CFG.auth_backoff) do if x>val then l[#l+1]=x end end
    out[p[1]]=l
  elseif p[1]=='soft_backoff' then out[p[1]]={val}  -- a12-112 outage (see py)
  else out[p[1]]=val end
  return out
end

-- a12-111 (owner 30.11, BACKLOG-110 item 28): the PROVIDER PROFILE of an OpenVPN account (see py PROVIDERS ... provider_view)
-- THE ONE TABLE of the per-provider numbers: pace / window / gap nil = the module's settings until the owner decides (see py PROVIDERS)
M.PROVIDERS={
  nordvpn={pace_mark='measured',info_pace=5,info_window=600,info_gap=60,info_src='NordVPN OpenVPN, 30.11.2026, -109, MT3000',
    sessions=2,sessions_mark='owner',ovpn=true},  -- a12-111 onesession; rc4 (owner 02.12 ~09:15): TWO OpenVPN sessions per account (see py)
  proton={pace_mark='none',info_pace=3,info_window=600,plans={free=1,plus=10},sessions_mark='official',ovpn=true},
  mullvad={pace_mark='none',info_pace=3,info_window=600,sessions=5,sessions_mark='official',ovpn=false,ovpn_end='15.01.2026'},
  other={pace_mark='none',info_pace=3,info_window=600,sessions=2,sessions_mark='none',ovpn=true}}  -- onesession: unknown = 2 (rc4, owner 02.12)
M.PROVIDER_IDS={'nordvpn','proton','mullvad','other'}
M.PLANS={'free','plus'}
local PROVIDER_MARKS={{'nordvpn',{'nordvpn','nordhold'}},{'proton',{'protonvpn','proton'}},{'mullvad',{'mullvad'}}}
M.SESSIONS_MAX=20  -- a12-111 onesession (see py)
M.SESSIONS_RETRY=60
local B64='ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/'
local B64V={}
for i=1,64 do B64V[B64:sub(i,i)]=i-1 end
function M.b64_text(text)
  if type(text)~='string' then return '' end
  local out,acc,bits={},0,0
  for line in string.gmatch(text,'[^\n]+') do
    if not string.find(line,'^[ \t\r]*%-') then  -- the PEM armour (see py)
      for i=1,#line do
        local v=B64V[line:sub(i,i)]
        if v~=nil then
          acc,bits=(acc*64+v)%16777216,bits+6
          if bits>=8 then
            bits=bits-8
            out[#out+1]=string.char(math.floor(acc/(2^bits))%256)
          end
        end
      end
    end
  end
  return table.concat(out)
end
local function lower(v) return (string.gsub(v,'%u',string.lower)) end
local function inlist(l,v) for _,x in ipairs(l) do if x==v then return true end end;return false end
function M.provider_detect(names,ca)
  local low={}
  for _,n in ipairs(type(names)=='table' and names or {}) do if type(n)=='string' then low[#low+1]=lower(n) end end
  local der=type(ca)=='string' and lower(M.b64_text(ca)) or ''
  local function find_in(texts)
    for _,pm in ipairs(PROVIDER_MARKS) do
      for _,w in ipairs(pm[2]) do for _,n in ipairs(texts) do if string.find(n,w,1,true) then return pm[1] end end end
    end
    return nil
  end
  local pid=find_in(low)
  if pid==nil and der~='' then pid=find_in({der}) end
  pid=pid or 'other'
  local plan=nil
  if pid=='proton' then for _,n in ipairs(low) do if string.find(n,'free',1,true) then plan='free' end end end
  return pid,plan
end
function M.provider_of_entry(e,ca)  -- (see py)
  e=type(e)=='table' and e or {}
  for _,kb in ipairs({{'provider','user'},{'provider_auto','file'}}) do
    local p=e[kb[1]]
    if type(p)=='table' and inlist(M.PROVIDER_IDS,p.id) then
      return {id=p.id,plan=inlist(M.PLANS,p.plan) and p.plan or nil,by=kb[2]}
    end
  end
  local names={}
  for _,k in ipairs({'servers','out'}) do
    for _,s in ipairs(type(e[k])=='table' and e[k] or {}) do
      if type(s)=='table' then
        for _,f in ipairs({'host_name','x509','name','label'}) do if type(s[f])=='string' then names[#names+1]=s[f] end end
      end
    end
  end
  local pid,plan=M.provider_detect(names,ca)
  return {id=pid,plan=plan,by='auto'}
end
function M.limits(prov)
  prov=type(prov)=='table' and prov or {}
  local pid=inlist(M.PROVIDER_IDS,prov.id) and prov.id or 'other'
  local p=M.PROVIDERS[pid]
  local plan=(inlist(M.PLANS,prov.plan) and p.plans~=nil) and prov.plan or nil
  local sess=p.sessions
  if p.plans~=nil then sess=p.plans[plan or 'free'] end
  local by=prov.by
  if by~='user' and by~='file' and by~='auto' then by='auto' end
  return {provider=pid,plan=plan,by=by,pace=p.pace,window=p.window,gap=p.gap,pace_mark=p.pace_mark,info_pace=p.info_pace,
    info_window=p.info_window,info_gap=p.info_gap,info_src=p.info_src,decided=p.pace~=nil,sessions=sess,sessions_mark=p.sessions_mark,plan_known=plan~=nil or p.plans==nil,ovpn=p.ovpn,ovpn_end=p.ovpn_end}
end
function M.account_cfg(cfg,lim)
  local out={}
  for k,v in pairs(type(cfg)=='table' and cfg or {}) do out[k]=v end
  lim=type(lim)=='table' and lim or M.limits(nil)
  if out.login_pace==nil and int(lim.pace) then out.login_pace=lim.pace end
  if out.login_window==nil and int(lim.window) then out.login_window=lim.window end
  if out.login_gap==nil and int(lim.gap) and lim.gap>M.CFG.login_gap then out.login_gap=lim.gap end
  return out
end
-- a12-111 onesession: who may hold / open an OpenVPN session of its account (see py session_plan)
M.RANK_PAIR,M.RANK_LANE,M.RANK_PAIR_SPARE,M.RANK_LANE_SPARE=0,1,2,3
function M.session_plan(rows)
  local rs={}
  for _,r in ipairs(type(rows)=='table' and rows or {}) do if type(r)=='table' and type(r.tid)=='string' then rs[#rs+1]=r end end
  local function rk(r) return int(r.rank) and r.rank or 9 end
  table.sort(rs,function(a,b)
    if rk(a)~=rk(b) then return rk(a)<rk(b) end
    local ha,hb=a.holds==true and 0 or 1,b.holds==true and 0 or 1
    if ha~=hb then return ha<hb end
    return a.tid<b.tid
  end)
  local out,used={},{}
  for _,r in ipairs(rs) do
    local k,mx=type(r.key)=='string' and r.key or '',r.max
    if int(mx) and mx>0 and (used[k] or 0)>=mx then out[r.tid]=false
    else out[r.tid]=true;used[k]=(used[k] or 0)+1 end
  end
  return out
end
function M.account_sessions(e,ca,cfg)  -- a12-111 onesession: (n, by) (see py)
  local v=type(e)=='table' and e.sessions_max or nil
  if int(v) and v>=1 and v<=M.SESSIONS_MAX then return v,'account' end
  local prov=M.provider_of_entry(e,ca)
  if prov.id=='other' then return math.max(1,math.min(M.SESSIONS_MAX,cfg_of(cfg).sessions_default)),'settings' end
  local n=M.limits(prov).sessions
  if int(n) then return math.max(1,math.min(M.SESSIONS_MAX,n)),'provider' end
  return 1,'provider'
end
function M.provider_view(e,cfg,ca)
  local lim=M.limits(M.provider_of_entry(e,ca))
  local c=cfg_of(M.account_cfg(cfg,lim))
  local own=type(cfg)=='table' and (cfg.login_pace~=nil or cfg.login_window~=nil)
  local out={}
  for k,v in pairs(lim) do out[k]=v end
  out.pace_now,out.window_now,out.gap_now=c.login_pace,c.login_window,c.login_gap
  out.pace_by=(lim.decided and not own) and 'provider' or 'settings'
  local n,by=M.account_sessions(e,ca,cfg)
  out.sessions,out.sessions_by,out.sessions_max=n,by,M.SESSIONS_MAX
  if by=='account' then out.sessions_own=n end
  return out
end
function M.started(st,now,cfg)
  local s=st_of(st)
  local att={}
  for _,t in ipairs(s.att) do if now-t<60 then att[#att+1]=t end end
  att[#att+1]=now
  s.att=att
  local lg={}  -- owner 25.11: the login pace window (see py)
  local keep=M.login_keep(cfg)
  for _,t in ipairs(s.logins) do if now-t>=0 and now-t<keep then lg[#lg+1]=t end end
  lg[#lg+1]=now
  s.logins=lg
  s.last=now  -- a12-82: the anchor of the login gap
  return s
end

function M.unstarted(st,now)  -- Nano X2: the process was never spawned - no login of the account (see py)
  local s=st_of(st)
  for i,t in ipairs(s.logins) do if t==now then table.remove(s.logins,i);break end end
  if s.last==now then  -- a12-82: nor the anchor of the gap
    local m=nil
    for _,t in ipairs(s.logins) do if m==nil or t>m then m=t end end
    s.last=m
  end
  return s
end

-- F79-6: the flash copies of the account's logins and login pauses, on the module clock (uptime) + the boot they belong to (see py)
M.SAVE_EVERY=60
local function saved_base(saved,boot,now)
  local t=saved.t
  if saved.boot==boot and t>=0 and t<=now then return 0 end
  return t
end
function M.logins_file(logins,boot,now,marks)
  local l={}
  for i,x in ipairs(logins) do l[i]=x end
  local out={boot=boot,t=now,logins=l}
  if type(marks)=='table' then  -- a12-82: the account's anchors in the same file (see py)
    if num(marks.last) then out.last=marks.last end
    if num(marks.unclean) then out.unclean=marks.unclean end
  end
  return out
end
function M.marks_load(saved,boot,now,keep)  -- a12-82 (see py)
  local out={}
  if type(saved)=='table' and num(saved.t) then
    local base=saved_base(saved,boot,now)
    for _,k in ipairs({'last','unclean'}) do
      local x=saved[k]
      if num(x) then
        x=math.min(x,saved.t)-base
        if now-x>=0 and now-x<(keep or 1800) then out[k]=x end
      end
    end
  end
  return out
end
function M.logins_load(saved,boot,now,keep)
  local xs,same={},false
  if type(saved)=='table' and num(saved.t) then
    local base=saved_base(saved,boot,now)
    for _,x in ipairs(type(saved.logins)=='table' and saved.logins or {}) do if num(x) then xs[#xs+1]=math.min(x,saved.t)-base end end
    same=base==0
  else  -- the list of -79
    for _,x in ipairs(type(saved)=='table' and saved or {}) do if num(x) then xs[#xs+1]=x<=now and x or 0 end end
  end
  local out={}
  for _,x in ipairs(xs) do if now-x>=0 and now-x<(keep or 600) then out[#out+1]=x end end
  table.sort(out)
  return out,same
end
function M.account_row(st) return st_of(st).account end
function M.accounts_file(rows,boot,now) return {boot=boot,t=now,accounts=rows} end
function M.accounts_load(saved,boot,now,cfg)
  if type(saved)~='table' then return {},false end
  local new=num(saved.t) and type(saved.accounts)=='table'
  local base=new and saved_base(saved,boot,now) or 0
  local cap=0
  for _,x in ipairs(cfg_of(cfg).auth_backoff) do cap=math.max(cap,x) end
  local out={}
  for name,row in pairs(new and saved.accounts or saved) do
    local a=M.account_row({account=row})
    if type(name)=='string' and a['until']~=nil then
      local length=cap
      if a.last~=nil and a['until']>a.last then length=math.min(cap,a['until']-a.last) end
      a['until']=math.min(a['until']-base,now+length)  -- never longer than the pause itself, whatever the file says
      if a.last~=nil then a.last=math.min(a.last-base,now) end
      if a['until']>now then out[name]=a end
    end
  end
  return out,(new and base==0) and true or false
end

function M.auth_failed(st,host,now,cfg,facts)
  cfg=cfg_of(cfg)
  local s=st_of(st)
  local g=glcool_host(s,host)
  if g~=nil and now-g.at>=0 and now-g.at<M.GL_COOL_AUTH then
    -- a12-97 C2: GL's own session at this host - no account pause, the host held until the window ends (see py)
    local prev=s.soft[host]
    local n=(prev and now-prev[2]<cfg.soft_window) and prev[1]+1 or 1
    s.soft[host]={n,now}
    s.held[host]=math.max(s.held[host] or 0,g.at+M.GL_COOL_AUTH)
    return s,{code=C('OWN-OVPN-GL-SESSION-AUTH'),retry_at=s.held[host],host=host,penalised=false,n=n,gl_session=true}
  end
  local lg=s.linger
  if lg~=nil and not lg.used and cfg.linger>0 and now-lg.at>=0 and now-lg.at<cfg.linger then
    -- a12-103: the old session of our own process killed by the power cut - one retry of the same host after the gap (see py)
    s.linger={at=lg.at,used=true}
    local back=((s.last~=nil and s.last<=now) and s.last or now)+cfg.login_gap
    return s,{code=C('OWN-OVPN-SESSION-LINGER'),retry_at=back,host=host,penalised=false,n=0,linger=true}
  end
  local a=s.account
  if a.last==nil or now-a.last>=cfg.auth_window then a={n=0,hosts={},acct=false} end
  local f=type(facts)=='table' and facts or {}
  -- a12-80: a login already under way when the last refusal came is no new try (no longer step), see py
  local n=(a.n>0 and num(f.t0) and f.t0<a.last) and a.n or a.n+1
  local hosts={}
  for _,h in ipairs(a.hosts) do hosts[#hosts+1]=h end
  if not has(hosts,host) then hosts[#hosts+1]=host;table.sort(hosts) end
  local untl=now+S.next_wait('ovpn_auth_pause',n,cfg,cfg.auth_backoff)  -- a12-73: the rule ovpn_auth_pause
  local at_limit=num(f.sessions) and f.sessions>=cfg.account_sessions-cfg.sessions_others
  local acct=(a.acct or #hosts>=cfg.auth_account_hosts or at_limit) and true or false
  s.account={n=n,['until']=untl,last=now,hosts=hosts,acct=acct}
  s.fails={};s.recent={}
  return s,{code=C(acct and 'OWN-OVPN-AUTH-ACCOUNT' or 'OWN-OVPN-AUTH-PAUSE'),retry_at=untl,host=host,penalised=false,n=n}
end

function M.soft_failed(st,host,now,cfg,facts)
  cfg=cfg_of(cfg)
  local s=st_of(st)
  local f=type(facts)=='table' and facts or {}
  if f.wan_up==false then return s,{host=host,n=0,wan_down=true} end
  local prev=s.soft[host]
  local n=(prev and now-prev[2]<cfg.soft_window) and prev[1]+1 or 1
  local untl=now+S.next_wait('ovpn_soft_backoff',n,cfg,cfg.soft_backoff)  -- a12-73: the rule ovpn_soft_backoff
  s.soft[host]={n,now}
  s.held[host]=math.max(s.held[host] or 0,untl)
  return s,{code=C('OWN-OVPN-HOST-PAUSE'),retry_at=s.held[host],host=host,n=n}
end

function M.wan_restored(st,since)  -- a12-96 (review O1-01): only the records made since `since` are forgiven (see py)
  local s=st_of(st)
  if type(since)~='number' then s.held={};s.soft={};return s end
  for h,r in pairs(s.soft) do
    if r[2]>=since then s.soft[h]=nil;s.held[h]=nil end
  end
  return s
end

function M.connected(st,host)
  local s=st_of(st)
  s.fails[host]=nil;s.paused[host]=nil;s.held[host]=nil;s.soft[host]=nil;s.recent={};s.account={n=0}
  return s
end

function M.clear_excluded(st)
  local s=st_of(st)
  s.excluded={};s.fails={};s.paused={};s.recent={};s.account={n=0}
  return s
end

function M.stop_steps(pid,cfg)
  cfg=cfg_of(cfg)
  local p=(int(pid) and pid>1) and istr(pid) or nil
  local steps={{kind='mgmt',line='signal SIGTERM',fallback=p and {'kill','-TERM',p} or nil},
    {kind='wait',['for']='exit',seconds=cfg.stop_wait}}
  if p then steps[#steps+1]={kind='kill',argv={'kill','-KILL',p},only_if='alive'} end
  return steps
end

function M.stop_result(host,saw_exiting,exited,waited,st,now,cfg)
  cfg=cfg_of(cfg)
  local s=st_of(st)
  if exited and num(waited) and waited<=cfg.stop_wait then return s,nil end
  if num(now) and S.active('ovpn_kill_pause',cfg) then s.paused[host]=math.max(s.paused[host] or 0,now+cfg.kill_pause) end
  return s,C('OWN-OVPN-STOP-KILL')
end

function M.bytes_track(h,now,ev,tick)
  tick=tick or 1
  h=type(h)=='table' and h or {}
  local old={}
  for _,k in ipairs({'rx','tx','t','txt'}) do if num(h[k]) then old[k]=h[k] end end
  local rx=(type(ev)=='table' and int(ev.rx)) and ev.rx or nil
  local tx=(type(ev)=='table' and int(ev.tx)) and ev.tx or nil
  local late=old.t~=nil and (now-old.t>=M.LATE or now<old.t)
  local reset=late or rx==nil or tx==nil or old.rx==nil or old.tx==nil or rx<old.rx or tx<old.tx
  local alive=(not reset) and rx>old.rx
  local txt=nil
  if not (reset or alive) then txt=old.txt end
  if not reset and not alive and tx>old.tx and txt==nil then txt=now-tick end
  local txnorx=txt~=nil and (now-txt) or nil
  local code=nil
  if late then code=C('OWN-TICK-LATE')
  elseif txnorx~=nil and txnorx>=M.TXNORX then code=C('OWN-OVPN-TX-NO-RX') end
  return {rx=rx,tx=tx,t=now,txt=txt},{alive=alive,txnorx=txnorx,reset=reset,code=code}
end

function M.session(host,port)
  return {host=host,port=port,phase='boot',holds=0,asked=0,answered_since_up=false,auth_failed=false,stopping=false}
end

local function copy(t) local o={};for k,v in pairs(t) do o[k]=v end;return o end

function M.session_step(sess,ev,now)
  local s=type(sess)=='table' and copy(sess) or M.session(nil,nil)
  local acts,verdict={},nil
  local e=type(ev)=='table' and ev or {}
  local kind=e.ev
  if kind=='hold' then
    s.holds=s.holds+1
    if s.holds>1 and not s.stopping and s.phase~='down' and s.phase~='exited' then
      s.phase='down'
      verdict={code=s.auth_failed and C('OWN-OVPN-AUTH-FAILED') or C('OWN-OVPN-TLS-ERROR'),decide=true}
    end
  elseif kind=='need_auth' then
    s.asked=s.asked+1
    if s.stopping then
      -- a stop is already running: never answer, nothing new to decide
    elseif s.answered_since_up then
      acts[#acts+1]={['do']='stop'}
      s.stopping=true
      verdict={code=C('OWN-ATTEMPT-STORM'),decide=true}
    else
      acts[#acts+1]={['do']='auth'}
      s.answered_since_up=true
      s.phase='auth'
    end
  elseif kind=='state' and e.state=='CONNECTED' then
    local code=M.event_code(e)
    if code==C('OWN-OVPN-CONNECTED') then
      s.phase='up'
      s.answered_since_up=false
      local mismatch=e.remote~=s.host or e.rport~=s.port
      verdict={code=code,remote=e.remote,rport=e.rport,mismatch=mismatch}
      if mismatch then acts[#acts+1]={['do']='stop'};s.stopping=true end
    else
      s.phase='down'
      verdict={code=code,decide=true}
    end
  elseif kind=='state' and (e.state=='RECONNECTING' or e.state=='EXITING') then
    local ended=s.phase=='down' or s.phase=='exited'
    s.phase=e.state=='EXITING' and 'exited' or 'down'
    if ended then
    elseif s.auth_failed then
      verdict={code=C('OWN-OVPN-AUTH-FAILED'),decide=true}
    elseif not s.stopping then
      local code=s.kind=='pushlan' and C('OWN-OVPN-PUSH-LAN') or M.event_code(e)  -- a12-97 SEC-02
      verdict={code=code or C('OWN-OVPN-FATAL'),decide=true}
    end
  elseif (kind=='auth_failed' or kind=='log') and M.event_code(e)==C('OWN-OVPN-AUTH-FAILED') then
    local first=not s.auth_failed
    s.auth_failed=true
    local late=e.session_limit==true and not first and s.session_limit~=true
    if e.session_limit==true then s.session_limit=true end  -- a12-111 (c)
    if first then
      verdict={code=C('OWN-OVPN-AUTH-FAILED'),auth=true}
      if s.session_limit==true then verdict.session_limit=true end
    elseif late then  -- Nano X2 (see py)
      verdict={code=C('OWN-OVPN-AUTH-FAILED'),session_limit=true}
    end
  elseif kind=='log' and type(e.text)=='string' and e.text:find(M.PUSH_REJECTED,1,true) then
    s.kind='pushlan'  -- a12-97 SEC-02: openvpn rejected a pushed tunnel address inside a router network (see py)
  elseif kind=='fatal' then
    s.phase='exited'
    verdict={code=C('OWN-OVPN-FATAL'),decide=true}
  end
  return s,acts,verdict
end

function M.stopping(sess)
  local s=type(sess)=='table' and copy(sess) or M.session(nil,nil)
  s.stopping=true
  return s
end

return M
