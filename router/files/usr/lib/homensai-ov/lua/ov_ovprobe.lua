-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module, a12-111 ovprobe (owner 01.12 ~08:45): the liveness probe of an OpenVPN host WITHOUT a login - the SCHEDULER only
-- (pure). Python twin: py/ov_ovprobe.py (the reference: read its header; it is also the helper process python3 runs - the Lua daemon
-- never does crypto, it only plans the batch, writes the spec, starts the helper and reads its lines). Cases: tests/test_ov_ovprobe111.py.
--   M.settings_ok M.cfg_of M.entries M.targets M.plan M.absorb M.facts_of M.cal_ask M.failed M.view M.spec_of
--   constants SETTINGS BOUNDS KEYS EVERY HOST_GAP BATCH CONC PPS TIMEOUT TCP_TIMEOUT RUN_MAX FAIL_PAUSE
local M={}

M.SETTINGS={ovpn_probe=1,ovpn_probe_fresh=600,ovpn_probe_every=60}  -- owner 01.12 ~12:25: + ovpn_probe_every (see py)
M.BOUNDS={ovpn_probe={0,1},ovpn_probe_fresh={120,1800},ovpn_probe_every={60,1800}}
M.KEYS={'ovpn_probe','ovpn_probe_fresh','ovpn_probe_every'}
-- EVERY = the default of ovpn_probe_every (owner 01.12 ~12:25: was 600)
M.EVERY=60
M.HOST_GAP=60
M.BATCH=16
M.CONC=4
M.PPS=5
M.TIMEOUT=3
M.TCP_TIMEOUT=4
M.RUN_MAX=60
M.FAIL_PAUSE=600
local ALIVE_ST={alive=true,unverified=true}
local DEAD_ST={dead=true,refused=true}
M.DEAD_N=2  -- R2 critic M-2: «dead» for the walk only after this many silent probes in a row (see py)
local STATES={alive=true,unverified=true,dead=true,refused=true,closed=true,error=true}

local function num(v) return type(v)=='number' end
local function isint(v) return type(v)=='number' and v==math.floor(v) end
local function copy1(t) local o={};if type(t)=='table' then for k,v in pairs(t) do o[k]=v end end;return o end
local function sorted_keys(t) local o={};for k in pairs(t) do o[#o+1]=k end;table.sort(o);return o end

local function ipv4(v)  -- = py IPV4 (dotted, 0..255, no leading zero)
  if type(v)~='string' then return false end
  local a,b,c,d=string.match(v,'^(%d+)%.(%d+)%.(%d+)%.(%d+)$')
  if not a then return false end
  for _,p in ipairs({a,b,c,d}) do
    if #p>3 or (#p>1 and string.sub(p,1,1)=='0') or tonumber(p)>255 then return false end
  end
  return true
end
M.ipv4=ipv4

function M.settings_ok(key,v)
  local b=M.BOUNDS[key]
  return b~=nil and isint(v) and b[1]<=v and v<=b[2]
end

function M.cfg_of(settings)
  local s=type(settings)=='table' and settings or {}
  local out={}
  for _,k in ipairs(M.KEYS) do
    if M.settings_ok(k,s[k]) then out[k]=math.floor(s[k]) else out[k]=M.SETTINGS[k] end
  end
  return out
end

local function on(rec)
  return type(rec)=='table' and rec.enabled~=false and rec.del~=true
end

function M.entries(model)  -- the section 'openvpn', then kind 'ovpn' items of 'tunnels'; each id once (see py)
  local out,seen={},{}
  if type(model)~='table' then return out end
  for _,sec in ipairs({'openvpn','tunnels'}) do
    for _,t in ipairs(type(model[sec])=='table' and model[sec] or {}) do
      if type(t)=='table' and t.kind=='ovpn' and type(t.id)=='string' and not seen[t.id] then
        seen[t.id]=true
        out[#out+1]=t
      end
    end
  end
  return out
end

function M.targets(model)
  local out,seen={},{}
  for _,t in ipairs(M.entries(model)) do
    if t.tls=='auth' or t.tls=='crypt' then
      for _,s in ipairs(type(t.servers)=='table' and t.servers or {}) do
        if on(s) and ipv4(s.host) and not seen[s.host] then
          local port=(isint(s.port) and s.port>0 and s.port<65536) and s.port or 1194
          seen[s.host]=true
          local pr=tostring(s.proto or 'udp')
          out[#out+1]={ip=s.host,port=port,proto=(string.sub(pr,1,3)=='tcp') and 'tcp' or 'udp',tunnel=t.id}
        end
      end
    end
  end
  return out
end

local function pstate(ps)
  ps=type(ps)=='table' and ps or {}
  local out={}
  for _,k in ipairs({'hosts','sent','cal','calq','fail'}) do out[k]=copy1(ps[k]) end
  return out
end

function M.plan(ps,tg,req,busy,now,cfg,bg)
  ps=pstate(ps)
  if bg==nil then bg=true end
  local c=M.cfg_of(cfg)
  if c.ovpn_probe~=1 then return {},ps end
  local untl=ps.fail['until']
  if num(untl) and now<untl then return {},ps end
  local by_ip={}
  for _,t in ipairs(tg or {}) do by_ip[t.ip]=t end
  local jobs,seen={},{}
  local function add(t,why)
    if #jobs<M.BATCH and not seen[t.ip] then
      seen[t.ip]=true
      jobs[#jobs+1]={ip=t.ip,port=t.port,proto=t.proto,tunnel=t.tunnel,why=why}
    end
  end
  for _,tid in ipairs(sorted_keys(ps.calq)) do
    local q=ps.calq[tid]
    if type(q)=='table' and ipv4(q.ip) then
      add({ip=q.ip,port=isint(q.port) and q.port or 1194,proto=q.proto or 'udp',tunnel=tid},'cal')
    end
  end
  local function last(ip) local v=ps.sent[ip];if num(v) then return v end;return nil end
  for _,ip in ipairs(type(req)=='table' and req or {}) do
    local t=type(ip)=='string' and by_ip[ip] or nil
    if t~=nil and ps.cal[t.tunnel]~='bad' then
      local lt=last(ip)
      if lt==nil or now-lt>=M.HOST_GAP then add(t,'req') end
    end
  end
  if bg then
    local isbusy={}
    for _,ip in ipairs(busy or {}) do isbusy[ip]=true end
    local due={}
    for _,t in ipairs(tg or {}) do
      local lt=last(t.ip)
      if not isbusy[t.ip] and ps.cal[t.tunnel]~='bad' and (lt==nil or now-lt>=c.ovpn_probe_every) then due[#due+1]=t end
    end
    table.sort(due,function(a,b)
      local x,y=last(a.ip) or -1,last(b.ip) or -1
      if x~=y then return x<y end
      return a.ip<b.ip
    end)
    for _,t in ipairs(due) do add(t,'bg') end
  end
  for _,j in ipairs(jobs) do ps.sent[j.ip]=now end
  return jobs,ps
end

local function ms(v)
  if num(v) and v>=0 then return math.floor(v+0.5) end
  return nil
end

function M.absorb(ps,res,t0,now)
  ps=pstate(ps)
  local sm={n=0,alive=0,dead=0,refused=0,other=0,cal_ok={},cal_bad={}}
  for _,r in ipairs(type(res)=='table' and res or {}) do
    if type(r)=='table' and type(r.ip)=='string' and STATES[r.state] then
      local st=r.state
      local dt=r.dt
      local at=now
      if num(dt) and dt>=0 and num(t0) then at=math.min(now,t0+dt) end
      sm.n=sm.n+1
      local k='other'
      if ALIVE_ST[st] then k='alive' elseif DEAD_ST[st] then k=st end
      sm[k]=sm[k]+1
      local h={state=st,at=at,proto=(r.proto=='udp' or r.proto=='tcp') and r.proto or 'udp',
        port=isint(r.port) and r.port or 1194,tunnel=r.tunnel}
      h.rtt_ms=ms(r.rtt_ms)
      if st=='dead' then  -- R2 critic M-2: silent probes in a row (see py)
        local old=ps.hosts[r.ip]
        h.dead_n=((type(old)=='table' and old.state=='dead' and isint(old.dead_n)) and old.dead_n or 0)+1
      end
      ps.hosts[r.ip]=h
      local tid=r.tunnel
      if r.why=='cal' and type(tid)=='string' and st~='error' then
        local q=ps.calq[tid]
        if type(q)=='table' and q.ip==r.ip then ps.calq[tid]=nil end
        if ALIVE_ST[st] then ps.cal[tid]='ok';sm.cal_ok[#sm.cal_ok+1]=tid
        else ps.cal[tid]='bad';sm.cal_bad[#sm.cal_bad+1]=tid end
      end
    end
  end
  return ps,sm
end

function M.facts_of(ps,tg,cfg)
  ps=pstate(ps)
  local c=M.cfg_of(cfg)
  local cal={}
  for k,v in pairs(ps.cal) do if v=='ok' or v=='bad' then cal[k]=v end end
  if c.ovpn_probe~=1 then return {},false,cal end
  local owner={}
  for _,t in ipairs(tg or {}) do owner[t.ip]=t.tunnel end
  local out={}
  for _,ip in ipairs(sorted_keys(ps.hosts)) do
    local h=ps.hosts[ip]
    if owner[ip]~=nil and cal[owner[ip]]~='bad' and type(h)=='table' and (ALIVE_ST[h.state] or DEAD_ST[h.state])
        and not (h.state=='dead' and not (isint(h.dead_n) and h.dead_n>=M.DEAD_N)) then  -- R2 M-2: one silent probe = unknown
      out[ip]={alive=ALIVE_ST[h.state]==true,at=h.at,rtt_ms=h.rtt_ms,proto=h.proto,port=h.port}
    end
  end
  local any=false
  for _,t in ipairs(tg or {}) do if cal[t.tunnel]~='bad' then any=true;break end end
  return out,any,cal
end

function M.cal_ask(ps,tid,addr)
  ps=pstate(ps)
  if type(tid)~='string' or type(addr)~='string' then return ps end
  local ip,port,proto=string.match(addr,'^([0-9.]+):(%d+)/([%w%-]+)$')
  if not ip or #port>5 or not ipv4(ip) then return ps end
  ps.calq[tid]={ip=ip,port=tonumber(port),proto=(string.sub(proto,1,3)=='tcp') and 'tcp' or 'udp'}
  return ps
end

function M.failed(ps,now)
  ps=pstate(ps)
  local n=isint(ps.fail.n) and ps.fail.n or 0
  ps.fail={n=n+1,['until']=now+M.FAIL_PAUSE}
  return ps,n==0
end

function M.view(ps,tg,now,cfg)
  ps=pstate(ps)
  local _m,on_,cal=M.facts_of(ps,tg,cfg)
  local rows={}
  for _,t in ipairs(tg or {}) do
    local h=ps.hosts[t.ip]
    local r={ip=t.ip,tunnel=t.tunnel}
    if type(h)=='table' and STATES[h.state] then
      r.state=h.state
      if num(h.at) then r.ago=math.max(0,math.floor(now-h.at+0.5)) end
      r.rtt_ms=h.rtt_ms
    end
    rows[#rows+1]=r
  end
  return {on=on_,enabled=M.cfg_of(cfg).ovpn_probe==1,cal=cal,hosts=rows}
end

function M.spec_of(jobs,model,secrets,settings)
  local tun={}
  for _,t in ipairs(M.entries(model)) do tun[t.id]=t end
  local keys,out,missing,miss={},{},{},{}
  for _,j in ipairs(jobs or {}) do
    local tid=j.tunnel
    local t=tun[tid]
    if keys[tid]==nil and not miss[tid] then
      local sec=(type(secrets)=='table' and type(tid)=='string') and secrets['ovpn:'..tid] or nil
      local blob=type(sec)=='table' and sec.tls or nil
      if t==nil or (t.tls~='auth' and t.tls~='crypt') or type(blob)~='string' or not string.find(blob,'OpenVPN Static key V1',1,true) then
        miss[tid]=true;missing[#missing+1]=tid
      else
        local kd=t.key_direction
        if kd==nil then kd=1 end
        keys[tid]={tls=t.tls,auth=t.auth or 'SHA1',kd=kd,key=blob}
      end
    end
    if keys[tid]~=nil then out[#out+1]=j end
  end
  return {v=1,timeout=M.TIMEOUT,tcp_timeout=M.TCP_TIMEOUT,workers=M.CONC,pps=M.PPS,keys=keys,jobs=out},missing
end

return M
