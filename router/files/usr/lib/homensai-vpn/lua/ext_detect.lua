-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- ext_detect.lua: «Внешние причины» framework, twin of ext_detect.py (the Python header describes the slider steps, the one-shot
-- check, the resident watch and the texts; contract the internal design notes; shared cases
-- router/tests/ext_provider_cases.json 'framework'). The one-shot check runs as a CHILD process
-- (`lua ext_detect.lua check <runtime>/ext-check-job.json`, at most CHECK_TIMEOUT s): the monitor loop never blocks on it.
-- Memory: the monitor keeps ONE state (fixed-size rings: history HISTORY_MAX, checks CHECK_KEEP, group states only on «∞»).
if arg and arg[0] and string.find(arg[0],'ext_detect%.lua$') then package.path='/usr/lib/homensai-vpn/lua/?.lua;'..package.path end
pcall(require,'fmt_safe')  -- a13-162: string.format safe beyond int32 (before any module keeps a copy of it)
local canon=require('canon')
local NULL=canon.null
local M={}
M.FILE='ext-causes.json';M.PERSIST_FILE='ext-mode.json';M.DELTA='ext-uci-delta';M.REVERT_RETRY=300
M.REQUEST='ext-check.request';M.JOB='ext-check-job.json';M.REPORT='ext-check-report.json'
-- Codex 22.11 M2 (ext_detect.py START_FAILED / CHILD_FAILED: the contract): runner.spawn reports a failure through its callback
-- cb(exit_code|nil, kind): 'unavailable' (synchronously: never started), 'timeout' (killed), a non-zero exit code
M.REQUEST_STAMP='ext-check.last';M.START_FAILED='EXT-CHECK-START-FAILED';M.CHILD_FAILED='EXT-CHECK-CHILD-FAILED';M.START_RETRY=60
M.REGISTRY={'ext_provider','ext_isp','ext_devices','ext_sites','ext_gl','ext_router','ext_uplink','ext_provider2'}
-- step -> {interval s or nil = only the button, passive resident watch}
M.STEPS={manual={nil,false},week={7*86400,false},day={86400,false},['6h']={6*3600,false},['1h']={3600,false},inf={86400,true}}
M.STEP_ORDER={'manual','week','day','6h','1h','inf'}
M.QUIET_DEFAULT=4;M.REVERT_1H=48*3600
M.CHECK_MAX=6;M.CHECK_PER_PROTOCOL=3;M.CHECK_GAP=30;M.CHECK_WG_GAP=5;M.CHECK_TIMEOUT=300
M.CHECK_KEEP=3;M.HISTORY_MAX=8;M.NOTICE_EVERY=86400;M.HOSTS_DEFAULT=2
M.STARTED='EXT-CHECK-STARTED';M.FINISHED='EXT-CHECK-FINISHED';M.REVERTED='EXT-CHECK-HOURLY-REVERTED'
M.WAN_LOST='EXT-CHECK-WAN-LOST'  -- Nano a17bf2d4 #3: the WAN fell during the check (per step or at the end): never A5
M.IFACE={openvpn='^ovpnclient[0-9]+$',wireguard='^wgclient[0-9]+$'}
local CONF={low={'низкая','low'},medium={'средняя','medium'},high={'высокая','high'}}

local function int(v) if type(v)=='number' and v%1==0 and v>=0 and v<2^53 then return v end;return nil end
local function isd(v) return type(v)=='table' and v~=NULL and not canon.is_float(v) and not canon.is_array(v) end
local function isl(v) return type(v)=='table' and v~=NULL and not canon.is_float(v) and not canon.is_object(v) end
local function list(v) return isl(v) and v or {} end
local function host_ok(v) return type(v)=='string' and #v<=253 and string.find(v,'^[%w][%w%.:_%-]*$')~=nil end
local function nn(v) if v==nil then return NULL end;return v end
local function name_of(v) if type(v)=='string' and #v<=40 and string.find(v,'^[%w][%w ._:+%-]*$') then return v end;return nil end
local function sorted_keys(t) local k={};for key in pairs(t) do if type(key)=='string' then k[#k+1]=key end end;table.sort(k);return k end
-- a GL interface name of that protocol, at most 4 digits (ext_detect.py IFACE)
local function iface_ok(protocol,v) return M.IFACE[protocol]~=nil and type(v)=='string' and #v<=14 and string.find(v,M.IFACE[protocol])~=nil and #string.match(v,'[0-9]+$')<=4 end
M.name_of=name_of

function M.mode_of(v) if type(v)=='string' and M.STEPS[v] then return v end;return 'manual' end

local MODULES=nil
-- the installed group modules of REGISTRY in order (a missing one is skipped), looked up once per process
function M.modules()
  if MODULES==nil then
    MODULES={}
    for _,name in ipairs(M.REGISTRY) do local ok,m=pcall(require,name);if ok and type(m)=='table' then MODULES[#MODULES+1]=m end end
  end
  return MODULES
end

function M.new_state()
  return {groups={},since={},subject={},notified={},history={},checks={},last_check=nil,mode='manual',mode_since=nil,running=false}
end

function M.load(text)
  local st=M.new_state()
  local ok,raw=pcall(canon.decode,type(text)=='string' and text or 'null')
  if not ok or not isd(raw) then return st end
  if isd(raw.notified) then for k,v in pairs(raw.notified) do if type(k)=='string' and int(v) then st.notified[k]=v end end end
  local h={};for _,x in ipairs(list(raw.history)) do if isd(x) and type(x.pattern)=='string' and int(x.since) then h[#h+1]=x end end
  for i=math.max(1,#h-M.HISTORY_MAX+1),#h do st.history[#st.history+1]=h[i] end
  local c={};for _,x in ipairs(list(raw.checks)) do if isd(x) and int(x.started) then c[#c+1]=x end end
  for i=math.max(1,#c-M.CHECK_KEEP+1),#c do st.checks[#st.checks+1]=c[i] end
  st.last_check=int(raw.last_check);st.mode=M.mode_of(raw.mode);st.mode_since=int(raw.mode_since)
  return st
end

function M.load_persist(state,text)
  local ok,raw=pcall(canon.decode,type(text)=='string' and text or 'null')
  if ok and isd(raw) and type(raw.mode)=='string' and M.STEPS[raw.mode] and int(raw.mode_since) then state.mode=raw.mode;state.mode_since=raw.mode_since end
  return state
end
function M.encode_persist(state) return canon.encode(canon.object({mode=state.mode,mode_since=nn(state.mode_since)})) end

function M.encode(state)
  local notified=canon.object({});for k,v in pairs(state.notified) do notified[k]=v end
  return canon.encode(canon.object({notified=notified,history=canon.array({unpack(state.history)}),checks=canon.array({unpack(state.checks)}),
    last_check=nn(state.last_check),mode=state.mode,mode_since=nn(state.mode_since)}))
end

function M.revert_steps(delta)
  return {{'uci','-q','-t',delta,'set','homensai_vpn.main.provider_check=day'},{'uci','-q','-t',delta,'commit','homensai_vpn'}}
end

-- the GL interface of a tunnel when server_pick published none (ext_detect.device_of: the order of the sources)
function M.device_of(uci,tunnel_id,protocol)
  if M.IFACE[protocol]==nil or int(tunnel_id)==nil or type(uci)~='table' then return nil end
  local want=nil
  local rules=type(uci.route_policy)=='table' and uci.route_policy or {}
  for _,name in ipairs(sorted_keys(rules)) do
    local s=rules[name]
    if type(s)=='table' and s.tunnel_id==string.format('%d',tunnel_id) and s.via_type==protocol then
      if iface_ok(protocol,s.via) then return s.via end
      local cur=protocol=='openvpn' and s.client_id or s.peer_id
      if type(cur)=='string' and string.find(cur,'^[0-9]+$') then
        if protocol=='openvpn' then want=tostring(s.group_id)..'_'..cur;if s.group_id==nil then want='None_'..cur end else want='peer_'..cur end
      end
      break
    end
  end
  local net=type(uci.network)=='table' and uci.network or {}
  local kind={}
  for _,n in ipairs(sorted_keys(net)) do if type(net[n])=='table' and iface_ok(protocol,n) then kind[#kind+1]=n end end
  for _,n in ipairs(kind) do if want~=nil and net[n].config==want then return n end end
  if #kind==1 then return kind[1] end
  return nil
end

function M.quiet_hour(hourly)
  if not isl(hourly) or #hourly~=24 then return M.QUIET_DEFAULT end
  local any=false
  for i=1,24 do if int(hourly[i])==nil then return M.QUIET_DEFAULT end;if hourly[i]~=0 then any=true end end
  if not any then return M.QUIET_DEFAULT end
  local best,bk=nil,nil
  for h=0,23 do
    local k1,k2=hourly[h+1],(h-M.QUIET_DEFAULT)%24
    if best==nil or k1<bk[1] or (k1==bk[1] and k2<bk[2]) then best,bk=h,{k1,k2} end
  end
  return best
end

function M.effective_mode(state,mode,now)
  mode=M.mode_of(mode)
  if mode~='1h' then return mode,nil,false end
  local since=(state.mode=='1h' and state.mode_since~=nil) and state.mode_since or now
  if now-since>=M.REVERT_1H then return 'day',nil,true end
  return mode,since+M.REVERT_1H,false
end

function M.note_mode(state,mode,now)
  mode=M.mode_of(mode)
  if state.mode~=mode or state.mode_since==nil then state.mode=mode;state.mode_since=math.floor(now);return true end
  return false
end

function M.due(state,mode,now,local_hour,quiet)
  local interval=M.STEPS[M.mode_of(mode)][1]
  if interval==nil or state.running then return false end
  local last=state.last_check
  if interval>=86400 then return local_hour==quiet and (last==nil or now-last>=interval-3600) end
  return last==nil or now-last>=interval
end

function M.next_check(state,mode,now,local_hour,quiet)
  local interval=M.STEPS[M.mode_of(mode)][1]
  if interval==nil then return nil end
  local last=state.last_check
  if interval<86400 then if last==nil then return now end;return math.max(now,last+interval) end
  -- Codex 22.11 L1 (ext_detect.py next_check): the FIRST moment >= now at which due() holds, across the day boundary
  local earliest=last==nil and now or math.max(now,last+interval-3600)
  if local_hour==nil then return earliest end
  local start=now-now%3600+((quiet-local_hour)%24)*3600
  while start+3600<=earliest do start=start+86400 end
  return math.max(start,earliest)
end

local function budget_full(b) return isd(b) and int(b.used)~=nil and int(b.limit)~=nil and b.used+1>b.limit end

function M.skip_reason(picked,wan_ok,budget)
  if wan_ok~=true then return 'NO-WAN' end
  if isd(picked) and isd(picked.account_limit) then return 'ACCOUNT-SESSION-LIMIT-SUSPECTED' end
  if budget_full(budget) then return 'ACCOUNT-SESSION-BUDGET-FULL' end
  return nil
end

function M.account_of(picked)
  for _,a in ipairs(list(isd(picked) and picked.accounts or nil)) do if isd(a) and int(a.openvpn) and a.openvpn>0 then return a end end
  return nil
end

local function tuple_less(a,b) for i=1,#a do if a[i]~=b[i] then return a[i]<b[i] end end;return false end

-- the bounded plan (ext_detect.check_plan; shared cases 'check_plan')
function M.check_plan(health,picked,now,budget)
  local plan=canon.object({code=M.STARTED,started=now,steps=canon.array({}),skipped=NULL})
  if budget_full(budget) then plan.skipped='ACCOUNT-SESSION-BUDGET-FULL';return plan end
  local servers=(isd(health) and isd(health.servers)) and health.servers or {}
  local pools={wireguard={},openvpn={}}
  for _,row in ipairs(list(isd(picked) and picked.tunnels or nil)) do
    if isd(row) and pools[row.protocol] and int(row.tunnel_id) then
      for _,c in ipairs(list(row.candidates)) do
        if isd(c) and host_ok(c.profile) then
          local host=host_ok(c.endpoint) and c.endpoint or nil
          local e=servers[string.format('%d:%s',row.tunnel_id,c.profile)]
          local marked=(isd(e) and isd(e.evidence) and next(e.evidence)~=nil) and 1 or 0
          local p=pools[row.protocol];p[#p+1]={1-marked,c.profile,row.tunnel_id,host or '',name_of(row.provider) or ''}
        end
      end
    end
  end
  local at,n=0,0
  for _,kg in ipairs({{'wireguard',M.CHECK_WG_GAP},{'openvpn',M.CHECK_GAP}}) do
    local kind,gap=kg[1],kg[2]
    local pool=pools[kind];table.sort(pool,tuple_less)
    local seen,count={},0
    for _,x in ipairs(pool) do
      if count>=M.CHECK_PER_PROTOCOL or n>=M.CHECK_MAX then break end
      local key=x[4]~='' and x[4] or x[2]
      if not seen[key] then
        seen[key]=true;count=count+1
        if n>0 then at=at+gap end
        n=n+1
        plan.steps[#plan.steps+1]=canon.object({n=n,kind=kind,tunnel_id=x[3],profile=x[2],host=x[4]~='' and x[4] or NULL,provider=x[5]~='' and x[5] or NULL,at=at})
      end
    end
  end
  return plan
end

function M.merge(state,findings,now)
  local active={};for _,f in ipairs(findings) do active[f.pattern]=f end
  for _,p in ipairs(sorted_keys(state.since)) do
    if active[p]==nil then
      state.history[#state.history+1]=canon.object({pattern=p,subject=nn(state.subject[p]),since=state.since[p],["until"]=now})
      while #state.history>M.HISTORY_MAX do table.remove(state.history,1) end
      state.since[p]=nil;state.subject[p]=nil
    end
  end
  local new,out={},canon.array({})
  for _,f in ipairs(findings) do
    local p=f.pattern
    if state.since[p]==nil then state.since[p]=f.since;new[#new+1]=p end
    state.subject[p]=f.subject~=NULL and f.subject or nil
    local g=canon.object({});for k,v in pairs(f) do g[k]=v end;g.since=state.since[p]
    out[#out+1]=g
  end
  return out,new
end

function M.watch_pass(state,event)
  local found={}
  for _,m in ipairs(M.modules()) do
    local st=state.groups[m.NAME]
    if st==nil then st=m.new_state();state.groups[m.NAME]=st end
    local ok,got=pcall(function() m.observe(st,event);return m.detect(st,event.t) end)
    if ok then for _,f in ipairs(got) do found[#found+1]=f end end
  end
  return found
end

function M.code_line(code,lang,db,numeric,title)
  local c=M.CODES[code]
  if c then db,numeric,title=c[1],c[2],lang=='ru' and c[3] or c[4] end
  return string.format('%s (%s) %s — %s',db,numeric,code,title)
end

local function title(f,lang)
  for _,m in ipairs(M.modules()) do
    local c=type(m.CODES)=='table' and m.CODES[f.pattern] or nil
    if c then return lang=='ru' and c[3] or c[4] end
  end
  return f.pattern
end

local function vtext(v) if type(v)=='number' then return string.format('%d',v) end;return tostring(v) end
function M.evidence_text(f,lang)
  local ev=isd(f.evidence) and f.evidence or {}
  local parts={}
  for _,k in ipairs(sorted_keys(ev)) do if ev[k]~=nil and ev[k]~=NULL then parts[#parts+1]=k..' '..vtext(ev[k]) end end
  local c=CONF[f.confidence] or {'?','?'}
  return (lang=='ru' and 'Улики: ' or 'Evidence: ')..table.concat(parts,', ')..(lang=='ru' and '; уверенность ' or '; confidence ')..(lang=='ru' and c[1] or c[2])
end

local function str(v) if type(v)=='string' then return v end;return nil end
function M.telegram_text(f,lang)
  local function block(l)
    local ru=l=='ru'
    local subject=str(f.subject) or (ru and 'VPN-провайдер' or 'VPN provider')
    local lines={M.code_line(f.pattern,l,f.db,f.numeric,title(f,l)),
      f.group=='A' and string.format(ru and 'У вашего VPN-провайдера (%s), вероятно, проблема:' or 'Your VPN provider (%s) likely has a problem:',subject)
        or (ru and 'Вероятно, внешняя причина:' or 'Likely an external cause:'),
      isd(f.explain) and str(f.explain[l]) or '',M.evidence_text(f,l)}
    if isl(f.servers) and #f.servers>0 then lines[#lines+1]=(ru and 'Серверы: ' or 'Servers: ')..table.concat(f.servers,', ') end
    lines[#lines+1]=isd(f.advice) and str(f.advice[l]) or ''
    local keep={};for _,x in ipairs(lines) do if x~='' then keep[#keep+1]=x end end
    return table.concat(keep,'\n')
  end
  if lang=='ru' or lang=='en' then return block(lang) end
  return block('en')..'\n\n'..block('ru')
end

function M.notice_due(state,f,now)
  local t=state.notified[f.pattern]
  return t==nil or not (now-t>=0 and now-t<M.NOTICE_EVERY)
end

function M.log_line(f)
  return string.format('ext-causes: %s; subject %s; since %d; %s',M.code_line(f.pattern,'en',f.db,f.numeric,title(f,'en')),str(f.subject) or '?',f.since,M.evidence_text(f,'en'))
end

-- results [{n, verdict, t}] of a plan -> check_result events into FRESH states of every group module, then detect
function M.check_report(plan,results,now,wan_ok)
  local steps={};for _,s in ipairs(list(plan.steps)) do if isd(s) and int(s.n) then steps[s.n]=s end end
  local rows,found=canon.array({}),{}
  local mods=M.modules();local states={}
  for i,m in ipairs(mods) do states[i]=m.new_state() end
  for _,r in ipairs(list(results)) do
    local s=isd(r) and steps[r.n] or nil
    if s and int(r.t) and type(r.verdict)=='string' then
      rows[#rows+1]=canon.object({n=s.n,kind=s.kind,profile=s.profile,host=nn(s.host),verdict=r.verdict})
      for i,m in ipairs(mods) do pcall(m.observe,states[i],{kind='check_result',t=r.t,step=s,verdict=r.verdict,budget=plan.budget,wan_ok=wan_ok~=false}) end
    end
  end
  for i,m in ipairs(mods) do local ok,got=pcall(m.detect,states[i],now);if ok then for _,f in ipairs(got) do found[#found+1]=f end end end
  local active=canon.array({})
  for _,f in ipairs(found) do
    active[#active+1]=canon.object({pattern=f.pattern,db=f.db,numeric=f.numeric,provider=nn(f.subject),confidence=f.confidence,
      evidence=f.evidence,servers=isl(f.servers) and f.servers or canon.array({})})
  end
  local report=canon.object({code=M.FINISHED,started=nn(plan.started),finished=now,attempts=#rows,results=rows,active=active,skipped=nn(plan.skipped)})
  if wan_ok==false then  -- Nano a17bf2d4 #3: the report says so with its code (no A5: the modules got wan_ok false)
    local c=M.CODES[M.WAN_LOST];report.wan_lost=canon.object({code=M.WAN_LOST,db=c[1],numeric=c[2],ru=c[3],en=c[4]})
  end
  return report
end

-- runs a plan step by step (io.now, io.sleep), bounded by CHECK_TIMEOUT s; probe(step) -> verdict | nil
function M.check_run(plan,io_,probe)
  local results={};local start=io_.now();local lost=false
  -- false only when the io can tell (server_pick.wan_ok: unknown -> up); an error is no evidence
  local function wan_down() if not io_.wan_ok then return false end;local ok,w=pcall(io_.wan_ok);return ok and w==false end
  local steps=list(plan.steps)
  for _,s in ipairs(steps) do
    if io_.now()-start>M.CHECK_TIMEOUT then break end
    local wait=start+s.at-io_.now()
    if wait>0 then io_.sleep(wait) end
    local ok,v=pcall(probe,s)
    if ok and type(v)=='string' then results[#results+1]={n=s.n,verdict=v,t=math.floor(io_.now())} end
    if wan_down() then lost=true;break end  -- Nano a17bf2d4 #3: after every step (one `ip route`): no more logins without a WAN
  end
  if not lost and #steps>0 and wan_down() then lost=true end  -- Nano 06bfd8c3 X2: and at the end of the check
  return M.check_report(plan,results,math.floor(io_.now()),not lost)
end

-- Codex 22.11 M1 (ext_detect.py PRECHECK_OK): the OpenVPN step is server_pick's local pre-switch check (no session, no login)
M.PRECHECK_OK='precheck_ok'
local VERDICT={ok='ok',silent='silent',loaded='loaded',['auth-failed']='auth_failed',['tls-error']='no_connect'}
function M.probe_with(sp,io_,tunnels,uci_of)
  return function(step)
    local t=tunnels[step.tunnel_id]
    if not isd(t) then return nil end
    local iface=iface_ok(step.kind,t.interface) and t.interface or nil
    if iface==nil then
      local ok,dev=pcall(function() return M.device_of(uci_of and uci_of() or nil,step.tunnel_id,step.kind) end)
      iface=ok and dev or nil
      if iface==nil then return nil end
    end
    local group,profile=string.match(tostring(step.profile),'^(.*)_([^_]*)$')
    if group==nil then group,profile='',tostring(step.profile) end
    group=string.match(group,'([^:]*)$')
    local v=sp.probe(io_,{tunnel_id=step.tunnel_id,protocol=step.kind,interface=iface},{group_id=group,profile_id=profile},{lock_wait=0})
    if v=='ok' and step.kind=='openvpn' then return M.PRECHECK_OK end  -- Codex 22.11 M1: the local pre-check, never a network login
    return VERDICT[v or '']
  end
end

function M.failure_record(code,started,now,kind)
  local c=M.CODES[code]
  return canon.object({code=code,started=nn(started),finished=math.floor(now),attempts=0,results=canon.array({}),active=canon.array({}),
    skipped=NULL,failed=canon.object({code=code,db=c[1],numeric=c[2],ru=c[3],en=c[4],kind=string.sub(tostring(kind),1,40)})})
end

function M.view(state,mode,findings,watch,revert_at,next_at)
  return canon.object({mode=mode,watch=watch==true,running=state.running==true,next_check=nn(next_at),revert_at=nn(revert_at),
    active=findings,history=canon.array({unpack(state.history)}),checks=canon.array({unpack(state.checks)})})
end

function M.provider_diagnosis(findings)
  local out=canon.array({})
  for _,f in ipairs(findings) do
    if f.group=='A' then out[#out+1]=canon.object({provider=nn(f.subject),pattern=f.pattern,db=f.db,numeric=f.numeric,since=f.since,evidence=f.evidence,confidence=f.confidence}) end
  end
  return out
end

-- 1h -> day in uci (private change directory, only while the stored step is still 1h)
function M.uci_revert(runner,runtime)
  local delta=runtime..'/'..M.DELTA
  local function write()
    if runner.exec({'mkdir','-p',delta},{timeout=5})~=0 then return false end
    os.remove(delta..'/homensai_vpn')
    local rc,out=runner.exec({'uci','-q','-t',delta,'get','homensai_vpn.main.provider_check'},{timeout=5})
    if rc~=0 or type(out)~='string' or string.match(out,'^%s*(.-)%s*$')~='1h' then return false end
    for _,argv in ipairs(M.revert_steps(delta)) do if runner.exec(argv,{timeout=10})~=0 then return false end end
    return true
  end
  if runner.try_lock then local ok,got,res=pcall(runner.try_lock,runtime,write);return ok and got~=false and res==true end
  return write()
end

-- ---- the monitor pass (monitor.lua calls this once per pass; agent.py: ext_detect.agent_pass) -----------------------------
-- a12-71 (Python twin ext_detect.inputs_pass): status.ext_inputs while the watch is active - ext_inputs.sample(io) at most once
-- per ext_inputs.EVERY s; the last sample is kept in st.inputs (one table of constant size, replaced, never grown). Never raises.
function M.inputs_pass(st,status,io_,now)
  local E=require('ext_inputs')
  now=math.floor(now)
  local last=st.inputs_t
  if type(st.inputs)~='table' or type(last)~='number' or now-last<0 or now-last>=E.EVERY then
    local ok,got=pcall(E.sample,io_)
    st.inputs=(ok and type(got)=='table') and canon.object(got) or canon.object({});st.inputs_t=now
  end
  status.ext_inputs=st.inputs
  return st.inputs
end

-- the io of ext_inputs.sample over the monitor runner: read, a two-pattern glob through list_dir (nixio.fs, no child process;
-- without it no list = the per-process and thermal keys stay absent), run = two fixed bounded commands (monitor_io.COMMANDS)
function M.inputs_io(runner,runtime)
  local function read(path) local ok,t=pcall(runner.read_file,path);return ok and t or nil end
  local function glob(pattern)
    local out={}
    if not runner.list_dir then return out end
    if pattern=='/proc/[0-9]*/status' then
      for _,n in ipairs(runner.list_dir('/proc')) do if string.find(n,'^%d+$') then out[#out+1]='/proc/'..n..'/status' end end
    elseif pattern=='/sys/class/thermal/thermal_zone*/temp' then
      for _,n in ipairs(runner.list_dir('/sys/class/thermal')) do
        if string.find(n,'^thermal_zone%d+$') then out[#out+1]='/sys/class/thermal/'..n..'/temp' end
      end
    end
    table.sort(out);return out
  end
  local function run(name)
    if (name~='iwinfo_apcli' and name~='df_overlay') or not runner.command then return nil end
    local ok,text=pcall(runner.command,name);return ok and text or nil
  end
  return {read=read,glob=glob,run=run,runtime=runtime,now=runner.wall}
end

function M.monitor_pass(mon,settings,status,now)
  local runner,runtime=mon.runner,mon.runtime
  local function read(path) local ok,t=pcall(runner.read_file,path);return ok and t or nil end
  local function log(line) if runner.log then pcall(runner.log,line) end end
  local function rm(path) if runner.remove then pcall(runner.remove,path) else os.remove(path) end end
  now=math.floor(now)
  local st=mon.ext_state
  if st==nil then
    st=M.load(read(runtime..'/'..M.FILE));M.load_persist(st,read(mon.persist..'/'..M.PERSIST_FILE));mon.ext_state=st
  end
  settings=isd(settings) and settings or {}
  local stored=M.mode_of(settings.provider_check)
  if M.note_mode(st,stored,now) then pcall(runner.write_atomic,mon.persist..'/'..M.PERSIST_FILE,M.encode_persist(st)) end
  local mode,revert_at,reverted=M.effective_mode(st,stored,now)
  if reverted then
    if st.reverted_logged~=st.mode_since then st.reverted_logged=st.mode_since;log('ext-causes: '..M.code_line(M.REVERTED,'en')) end
    if runner.exec and now-(st.revert_try or 0)>=M.REVERT_RETRY then st.revert_try=now;pcall(M.uci_revert,runner,runtime) end
  end
  local picked=isd(status.server_pick) and status.server_pick or nil
  local wan_ok=nil
  if isd(status.uplink_observation) then wan_ok=status.uplink_observation.state=='LINK-UP' end
  local health=nil
  do
    local H=require('server_health')
    local ok,h=pcall(H.read,{runtime=runtime,persist=mon.persist,read=read,write=function() return false end})
    health=ok and isd(h) and h or nil
  end
  -- a finished child check: its report into the ring
  if not st.running and st.pending~=nil then
    local ok,rep=pcall(canon.decode,read(runtime..'/'..M.REPORT) or 'null')
    if not (ok and isd(rep) and rep.started==st.pending) then
      -- Codex 22.11 M2: the child ended without its report (timeout, exit code, no write): the code in the ring, last_check stays
      -- at the start (no automatic repeat of possible logins), the rpc limit stamp removed (the button may retry at once)
      local kind=st.child_end or 'no report'
      st.checks[#st.checks+1]=M.failure_record(M.CHILD_FAILED,st.pending,now,kind);while #st.checks>M.CHECK_KEEP do table.remove(st.checks,1) end
      log('ext-causes: '..M.code_line(M.CHILD_FAILED,'en')..'; '..kind)
      rm(runtime..'/'..M.REQUEST_STAMP)
    elseif ok and isd(rep) and rep.started==st.pending then
      st.checks[#st.checks+1]=rep;while #st.checks>M.CHECK_KEEP do table.remove(st.checks,1) end
      st.last_check=int(rep.finished) or st.last_check
      local names={};for _,a in ipairs(list(rep.active)) do names[#names+1]=tostring(a.pattern) end
      log(string.format('ext-causes: %s; attempts %d; found %s',M.code_line(M.FINISHED,'en'),int(rep.attempts) or 0,#names>0 and table.concat(names,', ') or 'none'))
      if isd(rep.wan_lost) then log(string.format('ext-causes: %s; after %d attempts',M.code_line(M.WAN_LOST,'en'),int(rep.attempts) or 0)) end
    end
    rm(runtime..'/'..M.REPORT);st.pending=nil;st.child_end=nil
  end
  local hour=tonumber(os.date('%H',now)) or 0
  local quiet=M.quiet_hour(nil)
  local request=read(runtime..'/'..M.REQUEST)
  local requested=type(request)=='string' and request~=''
  local retry_ok=type(st.start_retry_at)~='number' or now>=st.start_retry_at
  if (requested or M.due(st,mode,now,hour,quiet)) and not st.running and retry_ok and runner.spawn then
    if requested then rm(runtime..'/'..M.REQUEST) end
    local budget=M.account_of(picked)
    local plan=M.check_plan(health,picked,now,budget)
    plan.budget=nn(budget)
    local why=M.skip_reason(picked,wan_ok,budget)
    if why then plan.steps=canon.array({});plan.skipped=why end
    local tunnels=canon.array({})
    for _,r in ipairs(list(picked and picked.tunnels or nil)) do
      if isd(r) and int(r.tunnel_id) then tunnels[#tunnels+1]=canon.object({tunnel_id=r.tunnel_id,protocol=nn(r.protocol),interface=nn(r.interface)}) end
    end
    local job=runtime..'/'..M.JOB
    local okw=pcall(runner.write_ram or runner.write_atomic,job,canon.encode(canon.object({plan=plan,tunnels=tunnels})))
    if okw then
      local last=st.last_check  -- Nano b018a509 X1: kept BEFORE the stamp, so a failed spawn really restores it
      st.running=true;st.pending=now;st.last_check=now  -- a child that dies without a report is not restarted every pass
      log(string.format('ext-causes: %s; steps %d; skipped %s',M.code_line(M.STARTED,'en'),#plan.steps,str(plan.skipped) or '-'))
      local spawning,never=true,nil
      local oks,err=pcall(runner.spawn,{'/usr/bin/lua','/usr/lib/homensai-vpn/lua/ext_detect.lua','check',job},M.CHECK_TIMEOUT+60,function(code,kind)
        st.running=false
        if spawning and code==nil and kind=='unavailable' then never='unavailable';return end  -- Codex 22.11 M2: never started
        if code==nil then st.child_end=tostring(kind or 'failed') elseif code~=0 then st.child_end='exit '..tostring(code) end
      end)
      spawning=false
      if not oks and never==nil then never=string.sub(tostring(err),1,40) end
      if never~=nil then  -- Nano 5166cb6c X2 + Codex 22.11 M2: no child -> 'running' cleared, the request kept, retried after START_RETRY s
        st.running=false;st.pending=nil;st.last_check=last;st.start_retry_at=now+M.START_RETRY
        if not st.start_failed then
          st.start_failed=true
          st.checks[#st.checks+1]=M.failure_record(M.START_FAILED,now,now,never);while #st.checks>M.CHECK_KEEP do table.remove(st.checks,1) end
          log('ext-causes: '..M.code_line(M.START_FAILED,'en')..'; '..never)
        end
        if requested then pcall(runner.write_ram or runner.write_atomic,runtime..'/'..M.REQUEST,'1') end
      else
        st.start_retry_at=nil;st.start_failed=nil
      end
    end
  end
  local findings,watch=canon.array({}),M.STEPS[mode][2]
  if watch then
    pcall(M.inputs_pass,st,status,M.inputs_io(runner,runtime),now)
    local ok,sp=pcall(canon.decode,read(runtime..'/server-pick-state.json') or '{}')
    local found=M.watch_pass(st,{kind='pass',t=now,status=status,health=health,picked=picked,wan_ok=wan_ok,
      auth_recent=(ok and isd(sp)) and sp.auth_recent or nil,settings=settings})
    local new
    findings,new=M.merge(st,found,now)
    local fresh={};for _,p in ipairs(new) do fresh[p]=true end
    for _,f in ipairs(findings) do if fresh[f.pattern] then log(M.log_line(f)) end end
  else
    st.groups={};st.inputs=nil;st.inputs_t=nil;findings=M.merge(st,{},now)
  end
  local text=M.encode(st)
  if text~=st.written then local ok=pcall(runner.write_ram or runner.write_atomic,runtime..'/'..M.FILE,text);if ok then st.written=text end end
  local view=M.view(st,mode,findings,watch,revert_at,M.next_check(st,mode,now,hour,quiet))
  return view,M.provider_diagnosis(findings)
end

-- `lua ext_detect.lua check <runtime>/ext-check-job.json`: the one-shot check in a child process
function M.main(argv)
  local sys=require('sys')
  if argv[1]~='check' or argv[2]~=sys.RUNTIME..'/'..M.JOB then return 2 end
  local sp=require('server_pick')
  local io_=sp.router_io(sys.RUNTIME)
  local ok,job=pcall(function() return canon.decode(io_.read(argv[2]) or 'null') end)
  if not ok or not isd(job) or not isd(job.plan) then return 2 end
  local uci=nil
  local function uci_of()
    if uci==nil then
      local _,a=sys.exec({'uci','show','route_policy'},{timeout=5});local _,b=sys.exec({'uci','show','network'},{timeout=5})
      uci=sp.parse_uci((type(a)=='string' and a or '')..'\n'..(type(b)=='string' and b or ''))
    end
    return uci
  end
  local tunnels={};for _,t in ipairs(list(job.tunnels)) do if isd(t) and int(t.tunnel_id) then tunnels[t.tunnel_id]=t end end
  local report=M.check_run(job.plan,{now=sys.wall,sleep=sys.sleep,wan_ok=function() return sp.wan_ok(io_) end},M.probe_with(sp,io_,tunnels,uci_of))
  pcall(sys.write_atomic,sys.RUNTIME..'/'..M.REPORT,canon.encode(report))
  return 0
end

-- ---- codes: generated from ext_detect.py (an internal generator) ------------------------------------
-- @@GENERATED@@
M.CODES={
  ["EXT-CHECK-STARTED"]={"VPN-EXT-006","005-016-006","Проверка внешних причин запущена","The external causes check started"},
  ["EXT-CHECK-FINISHED"]={"VPN-EXT-007","005-016-007","Проверка внешних причин завершена","The external causes check finished"},
  ["EXT-CHECK-HOURLY-REVERTED"]={"VPN-EXT-008","005-016-008","Проверка «каждый час» вернулась к «раз в день»","The hourly check returned to daily"},
  ["EXT-CHECK-TOO-SOON"]={"VPN-EXT-009","005-016-009","Проверка провайдера уже запрашивалась недавно","The provider check was requested recently"},
  ["EXT-CHECK-REQUEST-FAILED"]={"VPN-EXT-010","005-016-010","Запрос проверки провайдера не записан","The provider check request was not saved"},
  ["NO-WAN"]={"VPN-EXT-011","005-016-011","Проверка провайдера пропущена: нет интернета (WAN)","The provider check was skipped: no Internet (WAN)"},
  ["EXT-CHECK-WAN-LOST"]={"VPN-EXT-012","005-016-012","WAN пропал во время проверки","The WAN was lost during the check"},
  ["EXT-CHECK-START-FAILED"]={"VPN-EXT-013","005-016-013","Проверка провайдера не запустилась, повтор через минуту","The provider check did not start, retried in a minute"},
  ["EXT-CHECK-CHILD-FAILED"]={"VPN-EXT-014","005-016-014","Проверка провайдера оборвалась без отчёта, её можно запустить снова","The provider check ended without a report, it can be started again"},
}
-- @@END-GENERATED@@
if arg and arg[0] and string.find(arg[0],'ext_detect%.lua$') and arg[1] then os.exit(M.main(arg)) end
return M
