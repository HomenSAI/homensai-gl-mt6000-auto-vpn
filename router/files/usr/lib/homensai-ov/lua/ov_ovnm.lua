-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module, a12-73: OpenVPN WITHOUT the management interface (pure, no I/O). Python twin: py/ov_ovnm.py (the
-- reference; read its header: GL 4.11 openvpn 2.6.12 has no management; caps probe `--management <p> unix --version`, the run
-- check `<launch argv> --version`, launch like GL with a 0600 auth file in the 0700 RAM run dir, control by pid signals,
-- state from the process log, liveness from the ovoN counters + our probe).
--   M.caps_probe_argv()  M.caps_of(rc,out)  M.run_check(rc,out)  M.option_of(text)  M.argv(spec,run_dir)
--   M.probe_argv(launch,run_dir)  M.auth_text(user,password)  M.session(host,port)  M.line(sess,text) -> sess,verdict
--   M.gone(sess) -> sess,verdict  M.stopping(sess)  M.backoff_wait(n)
local codes=require('ov_codes')
local O=require('ov_ovpn')
local M={}
local function C(key) return codes.code(key) end
local find=string.find

M.PROBE_SOCK='/var/run/homensai-ov/no-such-dir/probe.sock'
local MGMT_ONLY={['--management-hold']=true,['--management-query-passwords']=true}
M.LOG_MAX=65536
M.LINE_MAX=400
M.BACKOFF={5,10,20,40,80,120}
-- the same tables as py ov_ovpn.DETAIL / KIND_CODE (local in lua/ov_ovpn.lua)
local DETAIL={['auth-failure']='auth',['tls-error']='tls',server_poll='silent',['connection-timeout']='silent',
  ['ping-restart']='ping',['remote-exit']='remote-exit',['no-push-reply']='push',SIGTERM='stopped',
  ['exit-with-notification']='stopped',SIGINT='stopped'}
local KIND_CODE={auth='OWN-OVPN-AUTH-FAILED',tls='OWN-OVPN-TLS-ERROR',silent='OWN-OVPN-TLS-ERROR',
  push='OWN-OVPN-TLS-ERROR',ping='OWN-OVPN-PING-RESTART',['remote-exit']='OWN-OVPN-REMOTE-EXIT',
  pushlan='OWN-OVPN-PUSH-LAN'}  -- a12-97 SEC-02

local function has(t,p) return find(t,p,1,true)~=nil end

function M.caps_probe_argv() return {'openvpn','--management',M.PROBE_SOCK,'unix','--version'} end

local function version(text)
  local i=find(text,'OpenVPN ',1,true)
  while i do
    local v=text:match('^[%d%.]*',i+8)
    if v~='' and v:find('^%d') and v:find('.',1,true) then return v end
    i=find(text,'OpenVPN ',i+1,true)
  end
  return nil
end

function M.option_of(text)
  local i=find(text,'[CMD-LINE]:',1,true)
  if not i then return '' end
  local j=i+11
  local dg=text:match('^%d*',j)
  j=j+#dg
  if text:sub(j,j+1)~=': ' then return '' end
  local w=text:match('^[%-%w]*',j+2)
  return w:sub(1,40)
end

local function blank(t) return t:find('^%s*$')~=nil end

M.version_of=version

function M.caps_of(rc,out)
  local text=type(out)=='string' and out or ''
  local ver=version(text)
  if has(text,'Options error') then return {mgmt=false,run=true,why='no-management',version=ver} end
  if ver~=nil and rc==0 then return {mgmt=true,run=true,why='management',version=ver} end
  return {mgmt=false,run=false,why=(rc==127 or blank(text)) and 'missing' or 'no-answer',version=ver}
end

function M.run_check(rc,out)
  local text=type(out)=='string' and out or ''
  if has(text,'Options error') then
    local o=M.option_of(text)
    return false,o~='' and 'options:'..o or 'options'
  end
  if version(text)~=nil and rc==0 then return true,nil end
  return false,(rc==127 or blank(text)) and 'missing' or 'no-answer'
end

function M.probe_spec()
  return {dev='ovo99',host='192.0.2.1',port=1194,proto='udp',ca='/dev/null',tls_auth='/dev/null',key_direction=1,
    cipher='AES-256-CBC',auth='SHA512',comp_lzo='no',mtu=1420,x509='CN=probe',x509_type='name'}
end

function M.argv(spec,run_dir)
  local a,err=O.argv(spec,run_dir)
  if err~=nil then return nil,err end
  local d=run_dir:gsub('/+$','')
  local out,i={},1
  while i<=#a do
    local x=a[i]
    if x=='--management' then i=i+3
    elseif MGMT_ONLY[x] then i=i+1
    else
      out[#out+1]=x
      if x=='--auth-user-pass' then out[#out+1]=d..'/auth' end
      i=i+1
    end
  end
  out[#out+1]='--remap-usr1';out[#out+1]='SIGTERM'  -- a12-80: a soft restart never logs in by itself, it is an exit (see py)
  return out,nil
end

function M.probe_argv(launch,run_dir)
  local a,err
  if launch=='nomgmt' then a,err=M.argv(M.probe_spec(),run_dir) else a,err=O.argv(M.probe_spec(),run_dir) end
  if err~=nil then return nil end
  a[#a+1]='--version'
  return a
end

function M.auth_text(user,password)
  for _,v in ipairs({user or false,password or false}) do
    if type(v)~='string' or v=='' or #v>256 or v:find('%c') then return nil,C('OWN-OVPN-SECRET-BAD') end
  end
  return user..'\n'..password..'\n',nil
end

function M.session(host,port)
  return {host=host,port=port,phase='start',auth_failed=false,stopping=false}
end

local function copy(s)
  local o={}
  for k,v in pairs(type(s)=='table' and s or M.session(nil,nil)) do o[k]=v end
  return o
end

local function detail(text)
  for _,sig in ipairs({'SIGUSR1[','SIGTERM[','SIGINT[','SIGHUP['}) do
    local i=find(text,sig,1,true)
    if i then
      local j=find(text,']',i,true)
      local body=j and text:sub(i+#sig,j-1) or ''
      local c=find(body,',',1,true)
      if c then return body:sub(c+1) end
      return body
    end
  end
  return ''
end

local function remote(text)
  local i=find(text,'[AF_INET]',1,true)
  if not i then return nil,nil end
  local s=text:sub(i+9)
  local c=find(s,':',1,true)
  if not c or c<=1 then return nil,nil end
  local ip=s:sub(1,c-1)
  local p=s:match('^%d+',c+1)
  if not O.ipv4(ip) then return nil,nil end
  return ip,p and tonumber(p) or nil
end

local function finish(s,kind)
  if s.phase=='down' or s.phase=='exited' or s.stopping then return nil end
  if s.auth_failed then return {code=C('OWN-OVPN-AUTH-FAILED'),decide=true} end
  local k=(kind~=nil and kind~='') and DETAIL[kind] or nil
  if k=='auth' then  -- `SIGTERM[soft,auth-failure]` without the AUTH_FAILED line before it
    s.auth_failed=true
    return {code=C('OWN-OVPN-AUTH-FAILED'),decide=true,auth=true}
  end
  if k==nil or k=='stopped' or k=='other' then k=s.kind end
  local code=k and KIND_CODE[k] or nil
  return {code=code and C(code) or C('OWN-OVPN-FATAL'),decide=true}
end

function M.line(sess,text)
  local s=copy(sess)
  local t=type(text)=='string' and text:sub(1,M.LINE_MAX) or ''
  if has(t,'Options error') then
    local prev=s.phase
    s.phase='exited'
    if prev=='down' or prev=='exited' then return s,nil end
    local o=M.option_of(t)
    return s,{code=C('OWN-OVPN-UNRUNNABLE'),decide=true,why=o~='' and 'options:'..o or 'options'}
  end
  if has(t,'openvpn: not found') or has(t,'openvpn: No such file') then  -- the shell that started it found no binary
    local prev=s.phase
    s.phase='exited'
    if prev=='down' or prev=='exited' then return s,nil end
    return s,{code=C('OWN-OVPN-UNRUNNABLE'),decide=true,why='missing'}
  end
  if has(t,'AUTH_FAILED') then
    if not s.auth_failed then
      s.auth_failed=true
      return s,{code=C('OWN-OVPN-AUTH-FAILED'),auth=true}
    end
    return s,nil
  end
  if has(t,'Peer Connection Initiated with') then
    s.remote,s.rport=remote(t)
    return s,nil
  end
  if has(t,'Initialization Sequence Completed') then
    if s.phase=='down' or s.phase=='exited' then return s,nil end
    s.phase='up'
    local mm=s.remote~=nil and (s.remote~=s.host or s.rport~=s.port)
    return s,{code=C('OWN-OVPN-CONNECTED'),remote=s.remote,rport=s.rport,mismatch=mm}
  end
  if has(t,O.PUSH_REJECTED) then  -- a12-97 SEC-02: a pushed tunnel address inside a router network was rejected (see py)
    s.kind='pushlan'
    return s,nil
  end
  if has(t,'TLS Error') or has(t,'TLS key negotiation failed') or has(t,'TLS handshake failed') or has(t,'VERIFY ERROR')
      or has(t,'VERIFY X509NAME ERROR') then
    s.kind='tls'
    return s,nil
  end
  if has(t,'Server poll timeout') then s.kind='silent';return s,nil end
  if has(t,'Inactivity timeout') then s.kind='ping';return s,nil end
  if has(t,'SIGTERM received, sending exit notification') then  -- a12-80: the attempt is over now (see py)
    local v=finish(s,nil)
    if s.phase~='exited' then s.phase='down' end
    return s,v
  end
  if has(t,'process restarting') or has(t,'Restart pause') then
    local v=finish(s,detail(t))
    if s.phase~='exited' then s.phase='down' end
    return s,v
  end
  if has(t,'process exiting') or has(t,'Exiting due to fatal error') or has(t,'unsuccessful, exiting') then
    local v=finish(s,detail(t))
    s.phase='exited'
    return s,v
  end
  return s,nil
end

-- a12-82 (Fable -81 L9): a log line that proves the HOST answered (see py reached)
local REACHED_LINES={'TLS: Initial packet from','Peer Connection Initiated with','AUTH_FAILED','Initialization Sequence Completed'}
function M.reached(text)
  local t=type(text)=='string' and text:sub(1,M.LINE_MAX) or ''
  for _,x in ipairs(REACHED_LINES) do if has(t,x) then return true end end
  return false
end

function M.gone(sess)
  local s=copy(sess)
  local v=finish(s,nil)
  s.phase='exited'
  return s,v
end

function M.stopping(sess)
  local s=copy(sess)
  s.stopping=true
  return s
end

function M.backoff_wait(n)
  if type(n)~='number' or n~=math.floor(n) or n<1 then return 0 end
  return M.BACKOFF[math.min(n,#M.BACKOFF)]
end

return M
