-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module, stage G part 3 (phase F6): the OpenVPN EXECUTOR, Lua twin of py/ov_ovrun.py (the reference; read its
-- header). The Tunnel logic is the same over an injected I/O object: M.FakeIO replays the scripted answers of
-- tests/ov_cases_g3.json on both twins; M.RealIO is the router's I/O.
-- Lua specifics:
--   * the management socket: nixio (GL firmware, luci-lib-nixio) or luasocket `socket.unix`; neither = VPN-OWN-128
--     (no process is started, the channel stays with GL). [проверить на стенде] the nixio path (the lab image has only
--     luasocket);
--   * the process: `openvpn <argv>` started by sh in the background (every argument single-quoted, an argument with a quote,
--     NUL or newline is refused), its pid from `--writepid`; alive = `kill -0`; no fork without nixio;
--   * the secret files: created under `umask 077` in the 0700 run dir, then written (never in an argv or a log);
--   * monotonic clock = /proc/uptime (CLOCK_BOOTTIME, like ov_exec.lua).
local O=require('ov_ovpn')
local P=require('ov_ovprof')
local S=require('ov_stops')
local N=require('ov_ovnm')
local codes=require('ov_codes')
local M={}
local function C(key) return codes.code(key) end
M.CONNECT_WAIT=S.val('ovpn_connect_wait')
M.PROBE_TRIES=S.val('ovpn_probe_tries')
-- lesson 9 (Codex M8): a failed plan command is tried once more (it changed nothing); bounded, never a loop
M.CMD_TRIES=S.val('cmd_tries')
M.POLL_WAIT=0.3  -- stage B part 2: one look at a connecting process in a tick
M.EXT_FRESH=30  -- a12-98 O-1 (owner 28.11): an external death of a carrier that answered within EXT_FRESH s - one immediate retry (see py)
M.EXT_RETRY_WINDOW=600
M.TICK_LOOK=0.3  -- a12-73: one liveness look of a management process per tick (the tick holds the module lock; see py)
-- a12-82: the waits of the ACCOUNT's login timing -> their ov_stops rule (see py WAIT_CODES)
M.WAIT_CODES={[codes.code('OWN-OVPN-LOGIN-GAP')]='ovpn_login_gap',[codes.code('OWN-OVPN-UNCLEAN')]='ovpn_unclean_pause',
  [codes.code('OWN-OVPN-GL-SESSION')]='ovpn_unclean_pause',  -- a12-97 C1: a host GL's OpenVPN client just left (see py)
  [codes.code('OWN-OVPN-ACCT-SESSIONS')]='session_budget',  -- a12-111: the account's provider session limit (see py)
  [codes.code('OWN-OVPN-SESSION-GAP')]='ovpn_session_gap'}  -- a12-111 sessgap (owner 01.12, see py)
M.STOP_MAX=60  -- a12-111 sessgap: a stop's own wait counted into the exit time (see py)
local find,format=string.find,string.format

local okls,lsock=pcall(require,'socket')
local okun,lunix=pcall(require,'socket.unix')
local oknx,nixio=pcall(require,'nixio')
if not (oknx and type(nixio)=='table') then nixio=nil end
if not (okun and (type(lunix)=='table' or type(lunix)=='function')) then lunix=nil end
M.SOCKET=(nixio and 'nixio') or (lunix and 'luasocket') or nil

local function shq(a)
  if type(a)~='string' or find(a,"[%z\n']") then error('ov_ovrun: unsafe command argument',0) end
  return "'"..a.."'"
end
local function line_of(argv)
  local parts={}
  for i,a in ipairs(argv) do parts[i]=shq(a) end
  return table.concat(parts,' ')
end
local function sh(cmd)
  local r=os.execute(cmd)
  return r==0 or r==true
end
function M.run(argv)
  local ok,line=pcall(line_of,argv)
  if not ok then return false end
  return sh(line..' >/dev/null 2>&1')
end
local function read_file(path)
  local f=io.open(path,'rb')
  if not f then return nil end
  local s=f:read('*a');f:close()
  return s
end
function M.now()
  local s=read_file('/proc/uptime') or '0'
  return tonumber(s:match('^(%S+)')) or 0
end
local function sleep(s)
  if nixio and nixio.nanosleep then nixio.nanosleep(math.floor(s),math.floor((s%1)*1e9))
  elseif okls and type(lsock)=='table' and lsock.sleep then lsock.sleep(s)
  else os.execute(format('sleep %.2f',s)) end
end
M.sleep=sleep

-- secrets: one JSON file 0600 (tmp under umask 077 + rename), like save_secrets in py
function M.write600(path,text)
  if not sh('umask 077 && : > '..shq(path)..' && chmod 600 '..shq(path)) then return false end
  local f=io.open(path,'wb')
  if not f then return false end
  -- nanohigh (Nano B-twin H38): a failed write / close (a full RAM) is false like the py twin's OSError - never a cut login or key file
  -- that openvpn then reads as an AUTH_FAILED / TLS error of the server
  local okw=f:write(text)
  local okc=f:close()
  return okw~=nil and okc~=nil
end
function M.save_secrets(path,secrets)
  local json=require('cjson')
  local tmp=path..'.tmp'
  if not M.write600(tmp,json.encode(secrets)) then return false end
  return os.rename(tmp,path)~=nil
end
function M.load_secrets(path)
  local json=require('cjson')
  local s=read_file(path)
  return s and json.decode(s) or nil
end

-- a12-73: start `cmd` in the background with its output in logpath -> its pid at once (`$!`: the shell forks and the child
-- execs the command) or nil. Never waits: a process that dies at once is seen by the next look (stand -72e: the old start
-- waited 5 s for a pid file that a process refused by `Options error` never wrote, x3 members = the tick blocked 15 s)
-- a12-97 SEC-02: the router's IPv4 networks right now (ov_ovpn.local_nets of `ip -j -4 addr show`; {} when unreadable; see py lan_nets)
function M.lan_nets()
  local f=io.popen('ip -j -4 addr show 2>/dev/null')
  if not f then return {} end
  local text=f:read('*a') or ''
  f:close()
  return O.local_nets(text)
end

function M.spawn(cmd,logpath)
  local f=io.popen(cmd..' >'..shq(logpath)..' 2>&1 </dev/null & echo $!')
  if not f then return nil end
  local s=f:read('*a') or ''
  f:close()
  local pid=tonumber(s:match('(%d+)'))
  if pid and pid>1 then return pid end
  return nil
end

-- a12-73: a process that died before its management socket: `Options error` (or no binary) in its log = VPN-OWN-167
function M.start_code(run_dir)
  local text=read_file(run_dir..'/out.log') or ''
  if text:find('Options error',1,true) or text:find('openvpn: not found',1,true) then return C('OWN-OVPN-UNRUNNABLE') end
  return C('OWN-OVPN-FATAL')
end

-- unix socket adapter: {send(line)->bool, recv(timeout)->chunk|''(closed)|nil(timeout), close()}
local function connect(path)
  if nixio then
    local s=nixio.socket('unix','stream')
    if not s or not s:connect(path) then if s then s:close() end;return nil end
    s:setblocking(false)
    return {send=function(_,d) return s:send(d)~=nil end,
      recv=function(_,t)
        local n=nixio.poll({{fd=s,events=nixio.poll_flags('in')}},math.floor(t*1000))
        if not n or n<1 then return nil end
        local d=s:recv(4096)
        if d==nil or d==false then return nil end
        return d
      end,
      close=function() s:close() end}
  elseif lunix then
    local mk=type(lunix)=='table' and (lunix.stream or lunix) or lunix
    local s=type(mk)=='function' and mk() or (type(mk)=='table' and mk.stream and mk.stream()) or nil
    if not s or not s:connect(path) then if s then s:close() end;return nil end
    return {send=function(_,d) return s:send(d)~=nil end,
      recv=function(_,t)
        s:settimeout(t)
        local d,err,part=s:receive('*l')
        if d then return d..'\n' end
        if part and part~='' then return part end
        if err=='closed' then return '' end
        return nil
      end,
      close=function() s:close() end}
  end
  return nil
end

-- one openvpn process = one host (O7), owner of its management socket ----------------------------------------------------
-- a12-98: the launch the module would build NOW vs the command line of an adopted process -> ov_ovpn.argv_drift (see py launch_drift)
function M.launch_drift(entry,idx,dev,run_dir,argv,mgmt,nets)
  local sp=P.spec(entry,idx,dev,run_dir)
  if not sp then return {'?spec'} end
  if nets==nil then sp.lan_nets=M.lan_nets() else sp.lan_nets=nets end
  local want,err
  if mgmt then want,err=O.argv(sp,run_dir) else want,err=N.argv(sp,run_dir) end
  if err then return {'?spec'} end
  return O.argv_drift(want,argv)
end

local Proc={}
Proc.__index=Proc

function M.Proc(entry,idx,dev,run_dir,secret,log)
  local self=setmetatable({entry=entry,idx=idx,dev=dev,run_dir=(run_dir:gsub('/+$','')),secret=secret,buf='',
    bytes={},verdicts={},events={},log=log or function() end},Proc)
  self.server=entry.servers[idx+1]
  self.sess=O.session(self.server.host,self.server.port)
  return self
end

function Proc:start()
  if M.SOCKET==nil then return C('OWN-OVPN-RUN-NO-SOCKET') end
  local sp=P.spec(self.entry,self.idx,self.dev,self.run_dir)
  if sp then sp.lan_nets=M.lan_nets() end  -- a12-97 SEC-02
  local argv,err
  if sp then argv,err=O.argv(sp,self.run_dir) else err={code=C('OWN-OVPN-SPEC-BAD')} end
  if err then return err.code end
  local ok,cmd=pcall(line_of,argv)
  if not ok then return C('OWN-OVPN-SPEC-BAD') end
  local d=self.run_dir
  if not sh('umask 077 && mkdir -p '..shq(d)..' && chmod 700 '..shq(d)) then return C('OWN-OVPN-FATAL') end
  for _,f in ipairs(P.files(self.entry,d)) do
    if type(self.secret[f.blob])~='string' then return C('OWN-OVPN-SECRET-BAD') end
    if not M.write600(f.path,self.secret[f.blob]) then return C('OWN-OVPN-FATAL') end
  end
  local spid=M.spawn(cmd,d..'/out.log');self.spid=spid  -- a12-73: the pid at once; a process that died is seen at once (never 5 s)
  local t0=M.now()
  while true do
    local pid=tonumber((read_file(d..'/pid') or ''):match('^(%d+)'))
    if pid and pid>1 then self.pid=pid end
    if self.pid then
      self.s=connect(d..'/mgmt.sock')
      if self.s then break end
    end
    if spid and not Proc.alive({pid=spid}) then self.pid=self.pid or spid;return M.start_code(d) end
    if M.now()-t0>5 then return C('OWN-OVPN-FATAL') end
    sleep(0.05)
  end
  for _,ln in ipairs(O.boot_lines()) do self:send(ln) end
  return nil
end

-- alive = /proc/<pid>/stat exists and the state is not Z (a zombie that nobody reaped yet is dead: lab L14, where the
-- container's PID 1 does not reap; on the router procd does)
function Proc:alive()
  if self.pid==nil then return false end
  local st=read_file('/proc/'..self.pid..'/stat')
  if not st then return false end
  local state=st:match('^%d+ %b() (%a)')
  return state~=nil and state~='Z'
end

function Proc:send(line)
  if not self.s then return false end
  return self.s:send(line..'\n')
end

function Proc:line(timeout)
  local stop=M.now()+timeout
  while not find(self.buf,'\n',1,true) do
    local left=stop-M.now()
    if left<=0 or self.s==nil then return nil end
    local chunk=self.s:recv(math.min(left,0.5))
    if chunk=='' then self.s:close();self.s=nil;return nil end
    if chunk then self.buf=self.buf..chunk end
  end
  local i=find(self.buf,'\n',1,true)
  local ln=self.buf:sub(1,i-1)
  self.buf=self.buf:sub(i+1)
  return ln
end

-- read events up to `timeout` s; answer the password, stop on a process retry -> the last verdict
function Proc:pump(timeout,until_)
  local stop,last=M.now()+timeout,nil
  while M.now()<stop do
    local ln=self:line(math.min(0.5,math.max(0.01,stop-M.now())))
    if ln==nil then
      if self.s==nil then break end
    else
      local ev=O.parse(ln)
      if ev.ev=='bytes' then
        local info
        self.bytes,info=O.bytes_track(self.bytes,math.floor(M.now()),ev)
        self.last_info=info
      end
      if O.reached(ev) then self.reached=true end  -- a12-82 (L9): the host answered
      self.events[#self.events+1]=ev.state or ev.ev
      local acts,verdict
      self.sess,acts,verdict=O.session_step(self.sess,ev,M.now())
      for _,a in ipairs(acts or {}) do
        if a['do']=='auth' then
          local lines,bad=O.auth_reply(self.secret.user,self.secret.password)
          for _,x in ipairs(lines or {}) do self:send(x) end
          if bad then self.verdicts[#self.verdicts+1]={code=bad,decide=true} end
        elseif a['do']=='stop' then
          self.sess=O.stopping(self.sess)
          self:send('signal SIGTERM')
        end
      end
      if verdict then
        self.verdicts[#self.verdicts+1]=verdict
        last=verdict
        if until_ and until_(verdict) then break end
      end
    end
  end
  return last
end

-- -> 'up'|'auth'|'down', verdict
function Proc:wait_connected(seconds)
  local v=self:pump(seconds or M.CONNECT_WAIT,function(x) return x.decide or x.code==C('OWN-OVPN-CONNECTED') end)
  if v and v.code==C('OWN-OVPN-CONNECTED') and not v.mismatch then return 'up',v end
  for _,x in ipairs(self.verdicts) do if x.auth then return 'auth',x end end
  return 'down',v
end

-- stage B part 2: a short look -> 'up'|'auth'|'down', verdict once decided; 'pending' while the process lives
function Proc:poll_connected(seconds)
  local v=self:pump(seconds or M.POLL_WAIT,function(x) return x.decide or x.code==C('OWN-OVPN-CONNECTED') end)
  if v and v.code==C('OWN-OVPN-CONNECTED') and not v.mismatch then return 'up',v end
  for _,x in ipairs(self.verdicts) do if x.auth then return 'auth',x end end
  if (v and v.decide) or self.s==nil or not self:alive() then return 'down',v end
  return 'pending',nil
end

-- Nano a72b-4: a start that gave up (no pid file in 5 s) may still have a slow openvpn behind it: find OUR process by its own
-- `--writepid <run dir>/pid` argument (cmdline, NUL-separated; also the pid file when it is there now) and stop it, so no
-- orphan keeps holding its ovoN device after the run dir is gone. Ours only: the cmdline must name openvpn and this run dir.
function M.orphans(run_dir)
  local want='\0'..run_dir..'/pid\0'
  local seen,out={},{}
  local function consider(pid)
    if not pid or pid<=1 or seen[pid] then return end
    local cmd=read_file('/proc/'..pid..'/cmdline') or ''
    if find(cmd,'openvpn',1,true) and find('\0'..cmd..'\0',want,1,true) then seen[pid]=true;out[#out+1]=pid end
  end
  consider(tonumber((read_file(run_dir..'/pid') or ''):match('^(%d+)')))
  local f=io.popen('ls -1 /proc 2>/dev/null')
  if f then
    for name in f:lines() do if find(name,'^%d+$') then consider(tonumber(name)) end end
    f:close()
  end
  return out
end

-- stop_steps: signal SIGTERM via the socket (kill -TERM fallback), wait <= 3 s, SIGKILL after -> exited, waited
function Proc:stop()
  if not self.pid then  -- Nano 0b66bba1 X2: a failed start leaves no socket and no key files
    if self.s then self.s:close();self.s=nil end
    local orphans=M.orphans(self.run_dir)
    for _,pid in ipairs(orphans) do M.run({'kill','-TERM',tostring(pid)}) end
    local t0=M.now()
    local function any() for _,pid in ipairs(orphans) do if Proc.alive({pid=pid}) then return true end end return false end
    while #orphans>0 and M.now()-t0<3 and any() do sleep(0.05) end
    for _,pid in ipairs(orphans) do if Proc.alive({pid=pid}) then M.run({'kill','-KILL',tostring(pid)}) end end
    os.execute('rm -rf '..shq(self.run_dir))
    return true,0
  end
  self.sess=O.stopping(self.sess)
  local t0=M.now()
  local steps=O.stop_steps(self.pid)
  if self:alive() and not self:send(steps[1].line) then M.run(steps[1].fallback) end
  while M.now()-t0<steps[2].seconds and self:alive() do self:pump(0.1) end
  local waited=math.floor((M.now()-t0)*100+0.5)/100
  local exited=not self:alive()
  if not exited then M.run({'kill','-KILL',tostring(self.pid)}) end
  if self.s then self.s:close();self.s=nil end
  os.execute('rm -rf '..shq(self.run_dir))
  return exited,waited
end

-- a12-73: one openvpn process WITHOUT the management interface (GL 4.11 openvpn 2.6.12; see py ProcNM) ------------------
local function counters(dev)
  local out={ev='bytes'}
  for _,k in ipairs({'rx','tx'}) do
    local v=tonumber(((read_file('/sys/class/net/'..dev..'/statistics/'..k..'_bytes') or ''):match('^(%d+)')))
    if v==nil then return nil end
    out[k]=v
  end
  return out
end

local ProcNM={}
ProcNM.__index=ProcNM
M.ProcNM_mt=ProcNM

function M.ProcNM(entry,idx,dev,run_dir,secret,log)
  local self=setmetatable({entry=entry,idx=idx,dev=dev,run_dir=(run_dir:gsub('/+$','')),secret=secret,off=0,part='',
    bytes={},verdicts={},events={},log=log or function() end},ProcNM)
  self.server=entry.servers[idx+1]
  self.sess=N.session(self.server.host,self.server.port)
  return self
end

function ProcNM:start()
  local sp=P.spec(self.entry,self.idx,self.dev,self.run_dir)
  if sp then sp.lan_nets=M.lan_nets() end  -- a12-97 SEC-02
  local argv,err
  if sp then argv,err=N.argv(sp,self.run_dir) else err={code=C('OWN-OVPN-SPEC-BAD')} end
  if err then return err.code end
  local text,bad=N.auth_text(self.secret.user,self.secret.password)
  if bad then return bad end
  local ok,cmd=pcall(line_of,argv)
  if not ok then return C('OWN-OVPN-SPEC-BAD') end
  local d=self.run_dir
  if not sh('umask 077 && mkdir -p '..shq(d)..' && chmod 700 '..shq(d)) then return C('OWN-OVPN-FATAL') end
  for _,f in ipairs(P.files(self.entry,d)) do
    if type(self.secret[f.blob])~='string' then return C('OWN-OVPN-SECRET-BAD') end
    if not M.write600(f.path,self.secret[f.blob]) then return C('OWN-OVPN-FATAL') end
  end
  if not M.write600(d..'/auth',text) then return C('OWN-OVPN-FATAL') end  -- the login: 0600 file in the 0700 RAM dir only
  self.pid=M.spawn(cmd,d..'/out.log')
  if not self.pid then return C('OWN-OVPN-FATAL') end
  return nil
end

-- Nano a73 p1 D1: a pid is ours only while its cmdline names openvpn and `--writepid <this run dir>/pid` (as M.sweep / M.orphans): a
-- pid the kernel gave to another process after ours died is never signalled (py ProcNM holds the Popen object, no pid reuse)
function ProcNM:alive()
  if not Proc.alive(self) then return false end
  local cmd=read_file('/proc/'..self.pid..'/cmdline') or ''
  return find(cmd,'openvpn',1,true)~=nil and find('\0'..cmd..'\0','\0'..self.run_dir..'/pid\0',1,true)~=nil
end
function ProcNM:dead() return not self:alive() end

function ProcNM:lines()
  local f=io.open(self.run_dir..'/out.log','rb')
  if not f then return {} end
  f:seek('set',self.off)
  local data=f:read(N.LOG_MAX) or ''
  f:close()
  self.off=self.off+#data
  data=self.part..data
  local out,i={},1
  while true do
    local j=find(data,'\n',i,true)
    if not j then break end
    out[#out+1]=data:sub(i,j-1)
    i=j+1
  end
  self.part=data:sub(i)
  if #self.part>N.LINE_MAX then self.part=self.part:sub(-N.LINE_MAX) end
  return out
end

-- one look, never waits (see py ProcNM.pump) -> the first deciding verdict of this look, else the last one
function ProcNM:pump()
  local first,last
  local dead=self:dead()  -- before the read: every line of a process that exited is in the file now
  local lines=self:lines()
  if dead then
    for _,l in ipairs(self:lines()) do lines[#lines+1]=l end
    if self.part~='' then lines[#lines+1]=self.part;self.part='' end
  end
  for _,ln in ipairs(lines) do
    local v
    if N.reached(ln) then self.reached=true end  -- a12-82 (L9): the host answered
    self.sess,v=N.line(self.sess,ln)
    if v then
      self.verdicts[#self.verdicts+1]=v;last=v
      if first==nil and (v.decide or v.code==C('OWN-OVPN-CONNECTED')) then first=v end
    end
  end
  if dead and self.sess.phase~='exited' then
    local v
    self.sess,v=N.gone(self.sess)
    if v then self.verdicts[#self.verdicts+1]=v;last=v;first=first or v end
  end
  local ev=counters(self.dev)
  if ev then
    local info
    self.bytes,info=O.bytes_track(self.bytes,math.floor(M.now()),ev)
    self.last_info=info
  end
  return first or last
end

function ProcNM:stop_signal()
  self.sess=N.stopping(self.sess)
  if self:alive() then M.run({'kill','-TERM',tostring(self.pid)}) end
end

function ProcNM:poll_connected()
  local v=self:pump()
  if v and v.code==C('OWN-OVPN-CONNECTED') then
    if not v.mismatch then return 'up',v end
    self:stop_signal()  -- R25: the process reached another server than the module asked for
    local d={}
    for k,x in pairs(v) do d[k]=x end
    d.decide=true;d.code=C('OWN-OVPN-TLS-ERROR')
    return 'down',d
  end
  for _,x in ipairs(self.verdicts) do if x.auth then return 'auth',x end end
  if (v and v.decide) or self:dead() then return 'down',v end
  return 'pending',nil
end

function ProcNM:wait_connected(seconds)  -- lab / tools only (the controller uses poll_connected)
  local stop=M.now()+(seconds or M.CONNECT_WAIT)
  while true do
    local st,v=self:poll_connected()
    if st~='pending' then return st,v end
    if M.now()>=stop then return 'down',v end
    sleep(0.2)
  end
end

function ProcNM:stop()
  if not self.pid then os.execute('rm -rf '..shq(self.run_dir));return true,0 end
  local t0=M.now()
  self:stop_signal()
  local steps=O.stop_steps(self.pid)
  while M.now()-t0<steps[2].seconds and self:alive() do sleep(0.05) end
  local waited=math.floor((M.now()-t0)*100+0.5)/100
  local exited=not self:alive()
  if not exited then M.run({'kill','-KILL',tostring(self.pid)}) end
  os.execute('rm -rf '..shq(self.run_dir))  -- the auth file and the keys go with the run dir
  return exited,waited
end

-- a12-73: the launch of this openvpn binary (see py caps); run(argv) -> rc,out
function M.caps(run,run_dir)
  local rc,out=run(N.caps_probe_argv())
  local c=N.caps_of(rc,out)
  local launch,why=nil,c.why
  if c.run then
    local modes=c.mgmt and {'mgmt','nomgmt'} or {'nomgmt'}
    for _,mode in ipairs(modes) do
      local a=N.probe_argv(mode,run_dir)
      local rc2,out2=1,''
      if a then rc2,out2=run(a) end
      local ok,why2=N.run_check(rc2,out2)
      if ok then launch=mode;c.version=c.version or N.version_of(out2);break end
      why=why2
    end
    if launch==nil then c.run=false;c.why=why end
  end
  c.launch=launch
  return c
end

-- Nano 5199b7f6 X1: stop every openvpn process left in run_base by an earlier run (see py sweep) -> {pid...}
-- a12-82 (A81-13): {run dir name: pid} of the live openvpn processes of an earlier run that are ours (see py live_runs)
local function ours(pid,d)
  if not pid or pid<=1 or not Proc.alive({pid=pid}) then return false end
  local cmd=read_file('/proc/'..pid..'/cmdline') or ''
  return find(cmd,'openvpn',1,true)~=nil and find('\0'..cmd..'\0','\0'..d..'/pid\0',1,true)~=nil
end
function M.live_runs(run_base)
  local out={}
  local f=io.popen('ls -1 '..shq(run_base)..' 2>/dev/null')
  if not f then return out end
  for name in f:lines() do
    local d=run_base..'/'..name
    local pid=tonumber((read_file(d..'/pid') or ''):match('^(%d+)'))
    if name~='' and name~='.' and name~='..' and ours(pid,d) then out[name]=pid end
  end
  f:close()
  return out
end

-- a12-82: keep = {name=true} kept for adoption; only = {name=true} stop just these run dirs
function M.sweep(run_base,wait,keep,only)
  local out={}
  local f=io.popen('ls -1 '..shq(run_base)..' 2>/dev/null')
  if not f then return out end
  local names={}
  for ln in f:lines() do names[#names+1]=ln end
  f:close()
  table.sort(names)
  for _,name in ipairs(names) do
    local d=run_base..'/'..name
    local skip=(keep and keep[name]) or (only~=nil and not only[name])
    local pid=not skip and tonumber((read_file(d..'/pid') or ''):match('^(%d+)')) or nil
    local cmd=pid and read_file('/proc/'..pid..'/cmdline') or ''
    -- Nano 404c3e26 X2: ours only - the cmdline carries `--writepid <this run dir>/pid` (NUL-separated argv)
    if pid and pid>1 and find(cmd,'openvpn',1,true) and find('\0'..cmd..'\0','\0'..d..'/pid\0',1,true) then
      local p={pid=pid,alive=Proc.alive}
      M.run({'kill','-TERM',tostring(pid)})
      local t0=M.now()
      while M.now()-t0<(wait or 3) and p:alive() do sleep(0.05) end
      if p:alive() then M.run({'kill','-KILL',tostring(pid)}) end
      out[#out+1]=pid
    end
    if not skip and find(name,'/',1,true)==nil and name~='' and name~='.' and name~='..' then os.execute('rm -rf '..shq(d)) end
  end
  return out
end

function M.loose_rp(dev)
  local f=io.open('/proc/sys/net/ipv4/conf/'..dev..'/rp_filter','w')
  if not f then return false end
  f:write('2');f:close()
  return true
end

-- a12-94: the first deciding verdict after the last CONNECTED of a process's verdicts -> its code | nil (see py ended_code)
function M.ended_code(verdicts)
  local ex=nil
  for _,v in ipairs(type(verdicts)=='table' and verdicts or {}) do
    if type(v)=='table' then
      if v.code==C('OWN-OVPN-CONNECTED') then ex=nil
      elseif v.decide and ex==nil and type(v.code)=='string' then ex=v.code end
    end
  end
  return ex
end

-- the real I/O of the Tunnel ------------------------------------------------------------------------------------------
function M.RealIO(secret,log,wan_up,launch)
  local io_={launch=launch or 'mgmt'}  -- a12-73: 'mgmt' | 'nomgmt' (ProcNM, like GL)
  function io_.start(_,entry,idx,dev,run_dir)
    -- a12-104 (stand -103 restart82 r2): the leftover probe rule / table of this free device (a process that ended without the module)
    -- go first, blind - else `ip rule add` fails «File exists» after CONNECTED (VPN-OWN-120 why=cmd, 244 why=dead). See py RealIO.start
    local pr=P.probe_steps(dev)
    for _,a in ipairs(pr and pr.del or {}) do M.run(a) end
    local p=(io_.launch=='nomgmt' and M.ProcNM or M.Proc)(entry,idx,dev,run_dir,secret,log)
    local ok,err=pcall(p.start,p)  -- Nano 0b66bba1 X2: an error never skips on_fail
    if not ok then return p,C('OWN-OVPN-FATAL') end
    return p,err
  end
  function io_.dead(_,p)  -- Nano 0b66bba1 X1
    if getmetatable(p)==ProcNM then return p:dead() end
    return p.s==nil or not p:alive()
  end
  function io_.wait(_,p,seconds) return p:wait_connected(seconds) end
  function io_.poll(_,p,seconds) return p:poll_connected(seconds) end
  function io_.rp(_,dev) return M.loose_rp(dev) end
  function io_.cmd(_,argv) return M.run(argv) end
  function io_.probe(_,dev,target,tries)
    local argv=P.probe_argv(dev,target)
    if argv==nil then return false end
    for _=1,tries do if M.run(argv) then return true end end
    return false
  end
  function io_.spawned(_,p) return p~=nil and (p.pid or p.spid)~=nil end  -- Nano X2 (see py)
  function io_.refused(_,p)  -- a12-80: AUTH_FAILED after CONNECTED, once per process (see py)
    if p.judged then return false end
    for _,v in ipairs(p.verdicts) do if v.auth then p.judged=true;return true end end
    return false
  end
  -- a12-94 (stand -93 27.11): the code that ended the process's session by its own log, or nil (see py RealIO.ended)
  function io_.ended(_,p)
    if getmetatable(p)==ProcNM then pcall(p.pump,p) end  -- one last look, never waits; a diagnostic look never breaks the reap
    return M.ended_code(p.verdicts)
  end
  function io_.stop(_,p) return p:stop() end
  -- a12-111 lanespare: {rc|nil, the end of its log} of a process that ended by itself (no exit code here: spawned in the background) - see py
  function io_.last_words(_,p)
    local fh=type(p)=='table' and type(p.run_dir)=='string' and io.open(p.run_dir..'/out.log','rb') or nil
    if not fh then return nil end
    local size=fh:seek('end') or 0
    fh:seek('set',math.max(0,size-O.EXIT_TAIL_BYTES))
    local data=fh:read(O.EXIT_TAIL_BYTES) or ''
    fh:close()
    if size>O.EXIT_TAIL_BYTES then
      local j=data:find('\n',1,true)
      data=j and data:sub(j+1) or ''
    end
    return {nil,data}
  end
  function io_.tick(_,p,seconds)  -- a12-73: one look for a process without management (the tick never waits)
    if getmetatable(p)==ProcNM then p:pump() else p:pump(seconds) end
    return p.last_info
  end
  function io_.wan_up() if wan_up==nil then return nil end;return wan_up() and true or false end
  function io_.reached(_,p) return p~=nil and p.reached==true end  -- a12-82 (L9, see py)
  -- a12-82 (owner rule 3, A81-13): take over the live process of an earlier daemon (see py RealIO.adopt)
  function io_.adopt(_,entry,dev,run_dir)
    local d=run_dir:gsub('/+$','')
    local pid=tonumber((read_file(d..'/pid') or ''):match('^(%d+)'))
    if not ours(pid,d) then return nil,nil,'foreign' end
    local argv={}
    for x in ((read_file('/proc/'..pid..'/cmdline') or '')..'\0'):gmatch('([^%z]*)%z') do if x~='' then argv[#argv+1]=x end end
    local idx,why=P.adopt_match(entry,dev,d,argv)
    if why=='host' then  -- a12-108: a host the walk may no longer take - adopted, the normal change moves it (see py)
      local run,i=P.adopt_keep(entry,argv)
      if run~=nil then entry,idx,why=run,i,nil end
    end
    if why~=nil then return nil,nil,why end
    if not read_file('/sys/class/net/'..dev..'/ifindex') then return nil,nil,'dev' end
    local mgmt=false
    for _,x in ipairs(argv) do if x=='--management' then mgmt=true end end
    local p=(mgmt and M.Proc or M.ProcNM)(entry,idx,dev,d,secret,log)
    p.pid,p.reached=pid,true
    p.drift=M.launch_drift(entry,idx,dev,d,argv,mgmt)  -- a12-98: the flags an older version started it without (see py)
    p.sess.phase='up'
    if mgmt then
      p.sess.holds=1  -- the start hold is behind it: a later HOLD = the attempt is over
      if M.SOCKET==nil then return nil,nil,'mgmt' end
      p.s=connect(d..'/mgmt.sock')
      if not p.s then return nil,nil,'mgmt' end
      for _,ln in ipairs(O.adopt_lines()) do p:send(ln) end
    else
      local fh=io.open(d..'/out.log','rb')
      p.off=fh and fh:seek('end') or 0  -- only what it writes from now on
      if fh then fh:close() end
    end
    return p,idx,nil
  end
  function io_.sweep_one(_,run_dir)
    local base,name=run_dir:gsub('/+$',''):match('^(.*)/([^/]+)$')
    if not base then return {} end
    return M.sweep(base,nil,nil,{[name]=true})
  end
  return io_
end

-- scripted I/O of the shared cases (= FakeIO in py) ---------------------------------------------------------------------
function M.FakeIO(script)
  local f={s=script or {},trace={},n={wait=0,probe=0,stop=0,tick=0,dead=0,poll=0,refused=0}}
  local function nxt(k,default)
    local lst=f.s[k] or {}
    f.n[k]=f.n[k]+1
    local v=lst[f.n[k]]
    if v==nil then return default end
    return v
  end
  function f.start(_,entry,idx,dev,run_dir)
    f.trace[#f.trace+1]={'start',dev,idx}
    return {dev=dev,idx=idx},(f.s.start or {})[dev]
  end
  function f.wait(_,p,seconds)
    f.trace[#f.trace+1]={'wait',p.dev,seconds}
    local r=nxt('wait',{'down'})
    return r[1],r[2]
  end
  function f.poll(_,p)  -- past the script's end = still connecting
    f.trace[#f.trace+1]={'poll',p.dev}
    local r=nxt('poll',{'pending'})
    return r[1],r[2]
  end
  function f.rp(_,dev) f.trace[#f.trace+1]={'rp',dev};return true end
  function f.cmd(_,argv)
    local line=table.concat(argv,' ')
    f.trace[#f.trace+1]={'cmd',line}
    for _,x in ipairs(f.s.cmd_fail or {}) do if x==line then return false end end
    return true
  end
  function f.probe(_,dev,target,tries) f.trace[#f.trace+1]={'probe',dev,tries};return nxt('probe',false) end
  function f.stop(_,p)
    f.trace[#f.trace+1]={'stop',p.dev}
    local r=nxt('stop',{true,1.0})
    return r[1],r[2]
  end
  function f.tick(_,p) f.trace[#f.trace+1]={'tick',p.dev};return nxt('tick',nil) end
  function f.dead(_,p) f.trace[#f.trace+1]={'dead',p.dev};return nxt('dead',false) end
  function f.spawned(_,p) return not (f.s.nospawn or {})[p.dev] end
  function f.refused() return nxt('refused',false) end
  function f.ended(_,p) return (f.s.ended or {})[p.dev] end
  function f.last_words(_,p)  -- a12-111 lanespare: script words {dev: {rc|nil, text}} (see py)
    local w=(f.s.words or {})[p.dev]
    if type(w)=='table' and type(w[2])=='string' then return {w[1],w[2]} end
    return nil
  end  -- a12-94: script ended {dev: code} (see py)
  function f.wan_up() return f.s.wan_up end
  function f.reached(_,p) return not (f.s.unreached or {})[p.dev] end  -- a12-82 (see py)
  function f.adopt(_,entry,dev,run_dir)  -- a12-82: script adopt {dev: idx | why} (see py)
    f.trace[#f.trace+1]={'adopt',dev}
    local a=(f.s.adopt or {})[dev]
    if type(a)=='number' then return {dev=dev,idx=a,drift=(f.s.drift or {})[dev] or {}},a,nil end  -- a12-98: script drift (see py)
    if type(a)=='table' and type(a.argv)=='table' then  -- a12-108: {argv} - the match of RealIO.adopt (see py)
      local argv={}
      for i,x in ipairs(a.argv) do argv[i]=(x=='{run}/pid') and (run_dir:gsub('/+$','')..'/pid') or x end  -- the pid file of run_dir (see py)
      local idx,why=P.adopt_match(entry,dev,run_dir,argv)
      local run=entry
      if why=='host' then
        local r,i=P.adopt_keep(entry,argv)
        if r~=nil then run,idx,why=r,i,nil end
      end
      if why~=nil then return nil,nil,why end
      return {dev=dev,idx=idx,drift={},entry=run},idx,nil
    end
    return nil,nil,type(a)=='string' and a or 'foreign'
  end
  function f.sweep_one(_,run_dir)
    f.trace[#f.trace+1]={'sweep',(run_dir:gsub('/+$','')):match('([^/]+)$')}
    return {}
  end
  return f
end

-- one OpenVPN tunnel of the model (kind 'ovpn') -------------------------------------------------------------------------
local Tunnel={}
Tunnel.__index=Tunnel

-- a12-73: launch 'mgmt' | 'nomgmt'; bad = {code=VPN-OWN-167, why} once the binary refused the launch (never started again);
-- errs = {n, until} the backoff of start failures in a row (ov_ovnm.BACKOFF); see py Tunnel
function M.Tunnel(entry,table_,secret,run_base,probe_target,log,io_,cfg,wan_up,launch)
  return setmetatable({entry=entry,table=table_,run_base=(run_base:gsub('/+$','')),target=probe_target,cfg=cfg,
    io=io_ or M.RealIO(secret,log,wan_up,launch),st={},procs={},hosts={},fails=0,gen=0,log=log or function() end,
    errs={0,nil},ext={}},Tunnel)  -- a12-98 O-1: ext = {host: time of its last external-death retry}, ok_at = the last alive verdict
end

function Tunnel:failed(code,now,res,verdict)
  if code==C('OWN-OVPN-UNRUNNABLE') then
    self.bad={code=code,why=(verdict and verdict.why) or 'options'}
    res.unrunnable=true
    return
  end
  local n=self.errs[1]+1
  self.errs={n,now+N.backoff_wait(n)}
  res.retry_at=self.errs[2];res.backoff=n
end

function Tunnel:soft(host,now,res,wan,given)
  local pol
  if not given then wan=self.io:wan_up() end
  self.st,pol=O.soft_failed(self.st,host,now,self.cfg,{wan_up=wan})
  res.hold=pol
end

-- a12-111 probewalk: VPN-OWN-665 once per host and failure episode - the walk skips that UNTRIED host without a login (see py _say_pskip)
function Tunnel:say_pskip(now)
  local code=codes.BY_KEY['OWN-OVPN-PROBE-SKIP']
  local srv=self.entry.servers or {}
  local pd={}
  for _,i in ipairs(type(self.probe)=='table' and type(self.probe.dead)=='table' and self.probe.dead or {}) do
    if type(i)=='number' and i>=0 and i<#srv then pd[#pd+1]=i end
  end
  table.sort(pd)
  local hs,ins,mem={},{},O.norm(self.st)
  for _,i in ipairs(pd) do
    local h=srv[i+1].host
    if not ins[h] and not O.tried(mem,h,now,self.ep) then ins[h]=true;hs[#hs+1]=h end
  end
  local ek=self.ep or 0
  local old=self.pskip or {}
  local said={}
  for h,v in pairs(old) do if ins[h] then said[h]=v end end
  for _,i in ipairs(pd) do
    local h=srv[i+1].host
    if ins[h] and said[h]~=ek then
      said[h]=ek
      if code~=nil then self.log(code,{tunnel=self.entry.id,server=srv[i+1].id or ('h'..(i+1)),state='dead',n=#hs}) end
    end
  end
  self.pskip=said
end

-- a12-82: a login that waits for the account's gap / unclean pause says so ONCE per wait (see py _say_wait)
function Tunnel:say_wait(code,at,now,idx)
  if M.WAIT_CODES[code]==nil or type(at)~='number' then return end
  if self.said and self.said[1]==code and self.said[2]==at then return end
  self.said={code,at}
  self.log(code,{retry_in=math.floor(at-now),rule=M.WAIT_CODES[code],idx=idx})
end

-- a12-111 sessgap (owner 01.12): an OpenVPN process of this tunnel exited at now + waited - the account's session_gap anchor (see py _closed)
function Tunnel:closed(now,waited)
  if type(now)~='number' then return end
  local w=(type(waited)=='number' and waited>=0 and waited<=M.STOP_MAX) and waited or 0
  self.st=O.session_end(self.st,now+w)
end

-- a12-82 (owner rule 2): an unclean end at t - every new login of the ACCOUNT waits ov_ovpn.unclean_wait() (see py _unclean)
function Tunnel:unclean(t,why,now,dev,ex,more)  -- a12-94: ex = the code that ended a dead carrier by its log (`exit`, see py)
  self.st=O.unclean_end(self.st,t)
  local up=O.unclean_wait(self.cfg)
  if up>0 then
    local f={why=why,retry_in=math.max(0,math.floor(t+up-now)),dev=dev,exit=ex}
    for k,v in pairs(more or {}) do f[k]=v end  -- a12-108: by, adopted_s (see py)
    self.log(C('OWN-OVPN-UNCLEAN'),f)
  end
end

-- the make-before-break plan to server idx (0-based like py; first start when no process), waiting for CONNECTED in
-- this call (lab / tools; the controller uses begin + poll) -> result table
function Tunnel:connect(idx,now,probed) return self:open(idx,now,'sync',probed) end  -- probed: Fable stage 6 M-1 (see py)

-- stage B part 2: the same plan WITHOUT waiting for CONNECTED -> {ok=nil, pending=true, gen}; poll() of the next ticks
-- finishes it (lesson A-5, like WG). A plan that fails before the wait answers at once. Busy -> the running job.
function Tunnel:begin(idx,now,probed)
  if self.job~=nil then
    return {pending=true,busy=true,gen=self.job.gen,idx=self.job.idx,dev=self.job.dev}
  end
  return self:open(idx,now,'begin',probed)
end

-- one non-blocking look at the running job: nil = no job, {pending=true} = still connecting, else the final result
function Tunnel:poll(now)
  if self.job==nil then return nil end
  return self:run(self.job,now or os.time(),'poll')
end

function Tunnel:open(idx,now,mode,probed)
  now=now or os.time()
  if self.bad~=nil then return {ok=false,code=self.bad.code,idx=idx,unrunnable=true} end
  if self.errs[2]~=nil and now<self.errs[2] then
    return {ok=false,code=C('OWN-OVPN-FATAL'),retry_at=self.errs[2],idx=idx,backoff=self.errs[1]}
  end
  self:reap(now)  -- a12-82: a carrier judged dead ends first (unclean, see py)
  local host=self.entry.servers[idx+1].host
  local evs={}
  -- a12-88 (stand -86): the member's failure episode too, like the pick (see py)
  local xu=nil
  if type(self.ext_free)=='number' and idx==self.again then xu=self.ext_free end  -- a12-98 X2 (see py)
  local facts={ev=evs,single=P.single_host(self.entry),ep=self.ep,ext_unclean=xu,ext_host=xu~=nil and host or nil}
  if probed or self.testing==true then facts.testing=true end  -- Fable stage 6 M-1: like may_host / the pick (see py)
  if type(self.acct)=='table' then  -- a12-111: the account's session limit (see py)
    facts.acct_max,facts.acct_open,facts.acct_new,facts.acct_slot=self.acct.max,self.acct.open,self.dev==nil,self.acct.slot  -- onesession
  end
  local ok,code,at=O.may_try(self.st,host,now,self.cfg,facts)
  for _,e in ipairs(evs) do  -- a12-73: an override / a switched-off rule of ov_stops, logged once with its rule
    local fl={}
    for k,v in pairs(e) do if k~='code' then fl[k]=v end end
    self.log(e.code,fl)
  end
  if not ok then
    self:say_wait(code,at,now,idx)
    return {ok=false,code=code,retry_at=at,idx=idx,wait=M.WAIT_CODES[code]~=nil}
  end
  if self.io:wan_up()==false then  -- a12-82 (owner rule 4, L5): no start without the WAN (see py)
    return {ok=false,code=C('OWN-WAN-DOWN'),idx=idx,wan_down=true}
  end
  local new_dev=P.mbb_dev(self.entry,self.procs)
  local plan=P.switch_plan(self.entry,self.dev,idx,new_dev,self.table,self.run_base)
  if plan==nil then return {ok=false,code=C('OWN-OVPN-SPEC-BAD'),idx=idx} end
  self.gen=self.gen+1
  local job={plan=plan,i=1,host=host,idx=idx,dev=new_dev,gen=self.gen,t0=now,res={ok=false,idx=idx,dev=new_dev},ext_u=xu}
  return self:run(job,now,mode)
end

function Tunnel:run(job,now,mode)
  local plan,idx,host,new_dev,res=job.plan,job.idx,job.host,job.dev,job.res
  local steps=plan.steps
  while job.i<=#steps do
    local step=steps[job.i]
    local d=step['do']
    local stop_=false
    if d=='start' then
      local lok,lcode,lat=O.may_login(self.st,now,self.cfg,{ext_unclean=job.ext_u})  -- a12-82 / a12-98 X2 (see py)
      if not lok then
        res.code=lcode;res.retry_at=lat;res.wait=true
        self:say_wait(lcode,lat,now,idx)
        if lcode==C('OWN-OVPN-SESSION-GAP') and self.dev==nil then res.sgap=true end  -- a12-111 sessgap: the same target after the wait (see py)
        break
      end
      self.st=O.started(self.st,now,self.cfg)
      self.ext_free=nil  -- a12-98 X2: the exemption is spent (see py)
      job.try=true  -- a12-84: from here on the plan is an attempt of this host (VPN-OWN-290)
      local err
      job.proc,err=self.io:start(self.entry,idx,new_dev,step.run_dir)
      if job.proc~=nil then self.procs[new_dev]=job.proc;self.hosts[new_dev]=host end  -- lesson 9: only a real process
      if err then
        if not self.io:spawned(job.proc) then self.st=O.unstarted(self.st,now) end
        job.start_err=true
        res.code=err;self:failed(err,now,res);stop_=true
        self.st=O.start_failed(self.st,host,now)  -- a12-96 O1-02 + a12-97 (critic A-07): tried, no soft hold (see py)
      end
    elseif d=='wait' then
      if mode=='begin' then
        job['until']=now+step.seconds
        self.job=job
        return {pending=true,gen=job.gen,idx=idx,dev=new_dev}
      end
      local state,v
      if mode=='poll' then
        state,v=self.io:poll(job.proc,M.POLL_WAIT)
        if state=='pending' then
          if now<job['until'] then return {pending=true,gen=job.gen,idx=idx,dev=new_dev} end
          state='down'  -- no CONNECTED within the plan's wait: like the silence of a blocking wait
        end
      else
        state,v=self.io:wait(job.proc,step.seconds)
      end
      res.verdict=v
      if state=='auth' then
        local pol
        self.st,pol=O.auth_failed(self.st,host,now,self.cfg,{t0=job.t0})
        res.code=pol.code;res.policy=pol;res.auth=true
        if type(v)=='table' and v.session_limit==true then res.session_limit=true end  -- a12-111 (c): the account's connection limit (VPN-OWN-569)
        local pv=type(job.proc)=='table' and job.proc.verdicts or nil  -- Nano X2: a later note verdict of the same attempt (see py)
        for _,x in ipairs(type(pv)=='table' and pv or {}) do if type(x)=='table' and x.session_limit==true then res.session_limit=true end end
        if pol.linger then res.linger=true end  -- a12-103 (see py)
        stop_=true
      elseif state~='up' then
        res.code=(v or {}).code or C('OWN-OVPN-TLS-ERROR')
        local wan=self.io:wan_up()
        if res.code==C('OWN-OVPN-UNRUNNABLE') then self:failed(res.code,now,res,v)  -- not the host's fault: no host hold
        else self:soft(host,now,res,wan,true) end
        if wan==false or not self.io:reached(job.proc) then  -- a12-82 (L9 / L5): out of the pace (see py)
          self.st=O.unreached(self.st,job.t0)
          res.unreached=true
        end
        stop_=true
      else
        job.up=true  -- a12-82: a session exists at the provider from here on
        self.io:rp(new_dev)
      end
    elseif d=='cmds' then
      local failed
      for _,a in ipairs(step.argv) do
        local ok=false
        for _=1,M.CMD_TRIES do if self.io:cmd(a) then ok=true;break end end
        if not ok then failed=a;break end
      end
      if failed then res.code=C('OWN-OVPN-FATAL');res.cmd_failed=failed;self:soft(host,now,res);stop_=true end  -- a12-95 A95-01 (see py)
    elseif d=='probe' then
      if not self.io:probe(new_dev,self.target,M.PROBE_TRIES) then
        res.code=C('OWN-OVPN-PROBE-FAIL')
        self:soft(host,now,res)
        stop_=true
      else
        self.st=O.connected(self.st,host)
      end
    elseif d=='active' then
      self.dev,self.idx,res.ok=new_dev,idx,true
      self.errs={0,nil}
      self.fails=0  -- a13-153 (see py)
      self.ok_at=now  -- a12-98 O-1
      self.dead_at,self.again,self.said,self.ext_free=nil,nil,nil,nil  -- a12-82: a new live carrier; a12-98 X2
      self.dead_by,self.adopted=nil,nil  -- a12-108
      self.gone=false
      res.code=plan.code
    elseif d=='stop' then
      local old=self.procs[step.dev]
      self.procs[step.dev]=nil
      if old~=nil then
        local exited,waited=self.io:stop(old)
        local kc
        self.st,kc=O.stop_result(self.hosts[step.dev] or '',true,exited,waited,self.st,now,self.cfg)
        self:closed(now,waited)  -- a12-111 sessgap: the old session's exit (see py)
        self.hosts[step.dev]=nil
        res.old_stop={exited=exited,waited=waited,code=kc}
        if kc then self:unclean(now,'kill',now,step.dev) end  -- a12-82 (owner rule 2): SIGKILL = an unclean end
      end
      if step.dev==self.dev then self.dev=nil end  -- a12-73 break-before-make: the carrying process is gone from here on
    end
    if stop_ then break end
    job.i=job.i+1
  end
  self.job=nil
  if not res.ok and not res.wait and job.proc~=nil then self.again=nil end  -- a12-82: the restart after the WAN was tried (see py)
  if res.linger or res.sgap then self.again=idx end  -- a12-103: the one retry of the same host (see py); a12-111 sessgap
  if not res.ok and self.dev==nil then self.idx=nil end  -- Fable FR73 #2: no carrying process left - never a stale index
  if not res.ok then
    for _,step in ipairs(plan.on_fail) do
      if step['do']=='stop' and self.procs[step.dev]~=nil then
        local p=self.procs[step.dev]
        self.procs[step.dev]=nil;self.hosts[step.dev]=nil
        local exited,waited=self.io:stop(p)
        self:closed(now,waited)  -- a12-111 sessgap (see py)
        local _,kk=O.stop_result('',true,exited,waited,{},nil,self.cfg)
        local killed=kk~=nil
        if killed or job.up then self:unclean(now,killed and 'kill' or 'dead',now,step.dev) end  -- a12-82 (see py)
      elseif step['do']=='cmds' then
        for _,a in ipairs(step.argv) do self.io:cmd(a) end
      end
    end
  end
  local fields={idx=idx,dev=new_dev,ok=res.ok}
  if res.unrunnable then fields.why=self.bad.why
  elseif res.backoff then fields.retry_in=math.floor(res.retry_at-now) end
  if not res.wait then self.log(res.code,fields) end  -- a12-82: a login that waits was said once by say_wait
  if job.try then self:attempt(job,res) end
  if mode~='sync' then res.gen=job.gen end
  return res
end

-- a12-84: ONE journal line per OpenVPN host attempt (VPN-OWN-290): tunnel, host id, ip:port/proto, the attempt number in the member's
-- current failure episode (self.ep), the result and why it failed (see py _attempt)
local function itext(v) return type(v)=='number' and string.format('%.0f',v) or tostring(v) end
function Tunnel:attempt(job,res)
  if self.att==nil or self.att[1]~=self.ep then self.att={self.ep,0} end
  self.att[2]=self.att[2]+1
  local srv=type(self.entry.servers)=='table' and self.entry.servers or {}
  local s=type(job.idx)=='number' and type(srv[job.idx+1])=='table' and srv[job.idx+1] or {}
  local f={tunnel=self.entry.id,server=s.id,addr=tostring(job.host)..':'..itext(s.port)..'/'..tostring(s.proto),n=self.att[2],
    ok=res.ok==true,code=res.code}
  if not f.ok then
    if res.auth then f.why='auth'
    elseif job.start_err then f.why='start'
    elseif res.cmd_failed then f.why='cmd'
    elseif res.code==C('OWN-OVPN-PROBE-FAIL') then f.why='probe'
    elseif res.unreached then f.why='silent'
    else f.why='down' end
  end
  self.log(C('OWN-OVPN-HOST-TRY'),f)
  if not f.ok and (f.why=='silent' or f.why=='down' or f.why=='probe') and type(job.host)=='string'
    and res.code~=C('OWN-OVPN-UNRUNNABLE') then  -- a13-148 (see py _attempt)
    if self.sil==nil or self.sil[1]~=self.ep then self.sil={self.ep,{}} end
    self.sil[2][job.host]=true
  end
  if res.session_limit==true then  -- a12-111 (c): Proton refused - the account is connected elsewhere (one connection)
    self.log(C('OWN-PROVIDER-SESSION-LIMIT'),{tunnel=self.entry.id,server=s.id,provider=self.entry.provider})
  end
end

-- wait==false (stage B part 2): begin() - the controller's tick never waits for CONNECTED
-- blame=false (a12-81): the owner took the current host away - it did not fail, no hold (see py)
-- a12-111 probeguard: the server row of the probed host want {host,port,proto} - port + protocol first, then the protocol, then any (see py)
function M.want_idx(entry,want)
  local srv=type(entry)=='table' and entry.servers or {}
  local rows={}
  for i,s in ipairs(srv) do
    if type(s)=='table' and s.host==want.host and not s.away and P.host_ok(entry,s) then rows[#rows+1]=i-1 end
  end
  for _,i in ipairs(rows) do if srv[i+1].port==want.port and srv[i+1].proto==want.proto then return i end end
  for _,i in ipairs(rows) do if srv[i+1].proto==want.proto then return i end end
  return rows[1]
end

-- a12-111 probeguard: may a login to host start now - the check of open() without logging or changes (see py may_host; probed: the
-- login is asked on a probe answer after the host's last failure - its own soft hold is skipped like the continuous test, account rules hold)
function Tunnel:may_host(host,now,probed,sessions)
  if self.bad~=nil or (self.errs[2]~=nil and now<self.errs[2]) then return false,nil,nil end
  local idx=nil
  for i,s in ipairs(self.entry.servers or {}) do
    if type(s)=='table' and s.host==host then idx=i-1;break end
  end
  local xu=nil
  if type(self.ext_free)=='number' and idx~=nil and idx==self.again then xu=self.ext_free end
  local facts={single=P.single_host(self.entry),ep=self.ep,ext_unclean=xu,ext_host=xu~=nil and host or nil}
  if probed or self.testing==true then facts.testing=true end
  if type(self.acct)=='table' and sessions~=false then  -- walkfix R1: sessions=false - the claim frees the session first (see py)
    facts.acct_max,facts.acct_open,facts.acct_new=self.acct.max,self.acct.open,self.dev==nil
  end
  return O.may_try(self.st,host,now,self.cfg,facts)
end

-- want (a12-111 probeguard): the probed host is the attempt, under every hold of open() (see py switch)
function Tunnel:switch_owner(sid,want,now)
  -- Owner-selected row only; never substitute an automatic recovery or a busy job (see Python).
  if self.job~=nil then return {ok=false,code=C('OWN-GATE-BUSY'),wait=true,retry_at=now} end
  local srv=self.entry.servers or {}
  local idx=nil
  for i,h in ipairs(srv) do
    if type(h)=='table' and h.id==sid and P.host_ok(self.entry,h) and h.host==want.host and h.port==want.port and h.proto==want.proto then idx=i-1;break end
  end
  if idx==nil then return {ok=false,code=C('OWN-OVPN-NO-CANDIDATE'),wait=true,retry_at=now} end
  local held=type(self.st)=='table' and type(self.st.held)=='table' and self.st.held or {}
  local until_at=held[srv[idx+1].host]
  if type(until_at)=='number' and until_at>now then return {ok=false,code=C('OWN-OVPN-HOST-PAUSE'),wait=true,retry_at=until_at} end
  return self:begin(idx,now,false)  -- open() still enforces account/session guards
end

function Tunnel:switch(now,wait,blame,want)
  now=now or os.time()
  if wait==false and self.job~=nil then return self:begin(self.job.idx,now) end  -- busy: the running job answers
  local proc=self.dev and self.procs[self.dev]
  local valid=self.idx~=nil and self.idx>=0 and self.idx<#(self.entry.servers or {})
  if blame~=false and proc~=nil and valid and self.blamed~=proc then  -- Fable FR73 #2; a12-82: once per process (see py)
    self:soft(self.entry.servers[self.idx+1].host,now,{})  -- a12-73: the host it died on is a failed one (see py switch)
    self.blamed=proc
  end
  self:reap(now)  -- a12-82: the dead carrier ends here (unclean, see py)
  local ag=self.again
  if ag~=nil and ag>=0 and ag<#(self.entry.servers or {}) and P.host_ok(self.entry,self.entry.servers[ag+1]) then
    -- a12-82 (L1, R5): it died while the WAN was down - the same host again, no hold (see py)
    if wait==false then return self:begin(ag,now) end
    return self:connect(ag,now)
  end
  if type(want)=='table' and type(want.host)=='string' then
    local i=M.want_idx(self.entry,want)
    if i==nil then return {ok=false,code=C('OWN-OVPN-NO-CANDIDATE'),why={},wait=true,retry_at=now} end
    local ok,code,at=self:may_host(want.host,now,true)
    if not ok then return {ok=false,code=code or C('OWN-OVPN-NO-CANDIDATE'),why={},wait=true,retry_at=at or now} end  -- held: no attempt (see py)
    if wait==false then return self:begin(i,now,true) end  -- Fable stage 6 M-1: probed into open too
    return self:connect(i,now,true)
  end
  local pf=nil
  if self.ep~=nil or self.testing==true or self.probe~=nil then pf={ep=self.ep,testing=self.testing==true or nil,probe=self.probe} end  -- a12-83 R82-06, a12-110, a12-111 probewalk (see py)
  if self.probe~=nil then self:say_pskip(now) end
  local idx,code,why=P.pick(self.entry,self.idx,self.st,now,self.cfg,pf)
  if idx==nil then
    local best=nil
    for _,x in ipairs(why) do
      if M.WAIT_CODES[x.code]~=nil and type(x.at)=='number' and (best==nil or x.at<best.at) then best=x end
    end
    if best then  -- a12-82: every host waits only for the account's gap / pause
      self:say_wait(best.code,best.at,now)
      return {ok=false,code=code,why=why,wait=true,retry_at=best.at}  -- a12-91: nothing attempted, no failed attempt (see py)
    end
    return {ok=false,code=code,why=why}
  end
  if wait==false then return self:begin(idx,now) end
  return self:connect(idx,now)
end

-- a12-82 (owner rule 2, L1): the carrying process check() judged dead is stopped first - an UNCLEAN end measured from its death; the
-- index stays (see py _reap)
function Tunnel:reap(now)
  local proc=self.dev and self.procs[self.dev]
  if proc==nil or self.dead_at==nil or self.job~=nil then return end
  local dev,t=self.dev,self.dead_at
  local ex=self.io.ended and self.io:ended(proc) or nil  -- a12-94: why it ended, read before the stop removes its run dir and log
  self.procs[dev]=nil
  local host=self.hosts[dev] or ''
  self.hosts[dev]=nil
  local exited,waited=self.io:stop(proc)
  local kc
  self.st,kc=O.stop_result(host,true,exited,waited,self.st,now,self.cfg)
  self:closed(now,waited)  -- a12-111 sessgap (see py)
  local pr=P.probe_steps(dev)
  for _,a in ipairs(pr and pr.del or {}) do self.io:cmd(a) end
  local by,ad=self.dead_by,self.adopted
  self.dev,self.dead_at,self.dead_by,self.gone=nil,nil,nil,false
  local more={by=by}  -- a12-108: the verdict that judged it dead; seconds since its adoption (see py _reap)
  if type(ad)=='table' and ad[1]==dev and type(ad[2])=='number' then
    more.adopted_s=math.floor(math.max(0,now-ad[2]))
    self.adopted=nil
  end
  self:unclean(kc and now or math.min(t,now),kc and 'kill' or 'dead',now,dev,ex,more)
  if self.ext_free=='pending' then self.ext_free=self.st.unclean end  -- a12-98 X2 (see py)
end

-- a restart of the CURRENT server (see py Tunnel.restart)
function Tunnel:again_ok(now)  -- a12-98 X2: the same-host restart may start now (see py again_ok)
  local a,srv=self.again,self.entry.servers or {}
  if type(a)~='number' or a<0 or a>=#srv or not P.host_ok(self.entry,srv[a+1]) then return false end
  local f={single=P.single_host(self.entry)}
  if self.ep~=nil then f.ep=self.ep end
  if type(self.ext_free)=='number' then f.ext_unclean=self.ext_free;f.ext_host=srv[a+1].host end
  return (O.may_try(self.st,srv[a+1].host,now,self.cfg,f))
end

function Tunnel:restart(now,wait)
  now=now or os.time()
  if wait==false and self.job~=nil then return self:begin(self.job.idx,now) end
  if self.idx==nil or not P.host_ok(self.entry,self.entry.servers[self.idx+1]) then return self:switch(now,wait) end  -- a12-81 (see py)
  if wait==false then return self:begin(self.idx,now) end
  return self:connect(self.idx,now)
end

function Tunnel:check(now)
  local proc=self.dev and self.procs[self.dev]
  if proc==nil then
    if self.job~=nil then return 'wait',nil end  -- a12-73 break-before-make: the next host is connecting
    return 'dead',C('OWN-OVPN-FATAL')
  end
  local info=self.io:tick(proc,M.TICK_LOOK)
  local refused=false
  if now~=nil and self.io:refused(proc) then  -- a12-80: a session refused after CONNECTED pauses the account (see py)
    refused=true
    local pol
    self.st,pol=O.auth_failed(self.st,self.hosts[self.dev] or '',now,self.cfg)
    self.log(pol.code,{dev=self.dev,late=true,retry_in=math.floor(pol.retry_at-now)})
  end
  if self.io:dead(proc) then  -- Nano 0b66bba1 X1
    local first=self.dead_at==nil
    if self.words~=proc then self.words=proc;self:last_words(proc) end  -- a12-111 lanespare (see py)
    self:mark_dead(now,C('OWN-OVPN-FATAL'))
    self.gone=true  -- a13-157: the process ended by itself (see py)
    if first and not refused then self:ext_death(proc,now) end  -- a12-98 O-1 (see py)
    return 'dead',C('OWN-OVPN-FATAL')
  end
  self.gone=false
  local verdict,code
  self.fails,verdict,code=P.live(self.fails,info,self.io:probe(self.dev,self.target,1))
  if verdict=='dead' then self:mark_dead(now,code) elseif verdict=='alive' then self.dead_at=nil;self.dead_by=nil;self.ok_at=now end
  return verdict,code
end

-- a12-111 lanespare: the last words of a carrier that ended by itself into the journal, VPN-OWN-585 (see py _last_words)
function Tunnel:last_words(proc)
  local r=self.io.last_words and self.io:last_words(proc) or nil
  if type(r)~='table' or type(r[2])~='string' or r[1]==0 then return end
  local x=O.exit_tail(r[2])
  local function base()
    local b={tunnel=self.entry.id,dev=self.dev,host=self.hosts[self.dev] or ''}
    if type(r[1])=='number' then b.rc=r[1] end
    return b
  end
  local n=#x.lines
  if n==0 then
    local b=base();b.i=0;b.of=0;b.cut=x.cut
    self.log(C('OWN-OVPN-EXIT-TAIL'),b)
    return
  end
  for i,ln in ipairs(x.lines) do
    local b=base();b.i=i;b.of=n;b.text=ln
    if i==1 then b.cut=x.cut end
    self.log(C('OWN-OVPN-EXIT-TAIL'),b)
  end
end

function Tunnel:ext_death(proc,now)  -- a12-98 O-1 (owner 28.11): an external death - the same host once more at once, no soft hold (see py)
  if now==nil or self.idx==nil or self.blamed==proc or type(self.ok_at)~='number' or now-self.ok_at<0 or now-self.ok_at>M.EXT_FRESH then
    return
  end
  local ex=self.io.ended and self.io:ended(proc) or nil
  if ex~=nil and ex~=C('OWN-OVPN-FATAL') then return end  -- the server's side: the normal walk (see py)
  local host=self.hosts[self.dev] or ''
  self.ext=self.ext or {}
  local last=self.ext[host]
  local retry=not (type(last)=='number' and now-last>=0 and now-last<M.EXT_RETRY_WINDOW)
  local f={tunnel=self.entry.id,dev=self.dev,host=host,retry=retry}
  if not retry then f.last_s=math.floor(now-last) end
  self.log(C('OWN-OVPN-EXT-DEATH'),f)
  if retry then
    self.ext[host]=now
    self.blamed,self.again=proc,self.idx
    self.ext_free='pending'  -- a12-98 X2: the unclean mark of this death will not hold the retry (see py)
  end
end

function Tunnel:mark_dead(now,code)  -- a12-82: the first time the carrier was seen dead (see py _dead)
  if self.dead_at==nil then self.dead_at=now or os.time();self.dead_by=code end  -- a12-108: why it was judged dead (see py)
end

-- a12-82 (L1, R5): the WAN is back - the outage holds end; a carrier that died in it restarts its own host without a hold (see py)
function Tunnel:wan_restored(since)  -- a12-96 O1-01: only the records of the outage (see py)
  self.st=O.wan_restored(self.st,since)
  local proc=self.dev and self.procs[self.dev]
  if proc~=nil and self.dead_at~=nil and self.idx~=nil then self.blamed,self.again=proc,self.idx end
end

-- a12-82 (owner rule 3, A81-13): adopt the live process of the earlier run on dev - zero logins (see py Tunnel.adopt)
function Tunnel:adopt(dev,now)
  local tid=self.entry.id
  local run_dir=self.run_base..'/'..dev
  local mine=false
  for _,d in ipairs(P.devs(self.entry)) do if d==dev then mine=true end end
  local proc,idx,why
  if next(self.procs)~=nil or self.job~=nil or not mine then why='tunnel'
  else proc,idx,why=self.io:adopt(self.entry,dev,run_dir) end
  local pr=P.probe_steps(dev)
  local old=self.entry
  if proc~=nil then
    if type(proc.entry)=='table' and proc.entry.id==tid then self.entry=proc.entry end  -- a12-108: the entry to run with (see py)
    self.procs[dev],self.hosts[dev]=proc,self.entry.servers[idx+1].host
    for _,a in ipairs(pr.del) do self.io:cmd(a) end
    local ok=true
    for _,a in ipairs(pr.add) do
      local one=false
      for _=1,M.CMD_TRIES do if self.io:cmd(a) then one=true;break end end
      if not one then ok=false;break end
    end
    self.io:rp(dev)
    if ok and self.io:probe(dev,self.target,M.PROBE_TRIES) then
      if self.table~=nil then for _,a in ipairs(P.route_steps(dev,self.table) or {}) do self.io:cmd(a) end end
      self.dev,self.idx,self.ok_at,self.gone=dev,idx,now,false  -- a12-98 O-1 (see py)
      self.adopted={dev,now}  -- a12-108 (see py)
      local f={tunnel=tid,dev=dev,host=self.hosts[dev],idx=idx}
      if not P.host_ok(self.entry,self.entry.servers[idx+1]) then f.leave=true end  -- a12-108: kept until the normal change (see py)
      self.log(C('OWN-OVPN-ADOPTED'),f)
      local drift=proc.drift
      if type(drift)=='table' and #drift>0 then  -- a12-98: an older launch - restarted once by the daemon (see py)
        local d={}
        for i,x in ipairs(drift) do d[i]=x end
        self.stale=d
        local head={}
        for i=1,math.min(12,#d) do head[i]=d[i] end
        self.log(C('OWN-OVPN-ARGV-STALE'),{tunnel=tid,dev=dev,step='found',flags=table.concat(head,' '),n=#d})
      end
      return true,nil
    end
    why='probe'
    self.procs[dev]=nil;self.hosts[dev]=nil
    self.entry=old
    local _,w=self.io:stop(proc)
    self:closed(now,w)  -- a12-111 sessgap (see py)
  else
    local pids=self.io:sweep_one(run_dir)
    if type(pids)=='table' and #pids>0 then self:closed(now) end  -- a12-111 sessgap (see py)
  end
  for _,a in ipairs(pr and pr.del or {}) do self.io:cmd(a) end
  self.log(C('OWN-OVPN-ADOPT-REFUSED'),{tunnel=tid,dev=dev,why=why})
  self:unclean(now,'adopt',now,dev)
  return false,why
end

function Tunnel:down(now)  -- a12-111 sessgap: now = the daemon's clock (see py)
  if self.table~=nil then  -- stage Б: a hot reserve owns no channel route
    for _,argv in ipairs(P.killswitch_steps(self.table,self.dev)) do self.io:cmd(argv) end
  end
  local devs={}
  for d in pairs(self.procs) do devs[#devs+1]=d end
  table.sort(devs)
  for _,d in ipairs(devs) do
    local p=self.procs[d]
    self.procs[d]=nil;self.hosts[d]=nil
    local _,w=self.io:stop(p)
    self:closed(now,w)  -- a12-111 sessgap (see py)
    local pr=P.probe_steps(d)
    for _,a in ipairs(pr and pr.del or {}) do self.io:cmd(a) end
  end
  self.dev=nil;self.idx=nil;self.gone=false
  self.dead_at,self.again,self.blamed,self.ext_free=nil,nil,nil,nil  -- a12-82 (see py); a12-98 X2
  self.dead_by,self.adopted=nil,nil  -- a12-108
  if self.job~=nil then self.job=nil;self.gen=self.gen+1 end  -- stage B part 2: a pending start is cancelled
end
return M
