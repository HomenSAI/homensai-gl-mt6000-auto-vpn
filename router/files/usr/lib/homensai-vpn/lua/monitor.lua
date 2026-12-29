-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- monitor.lua: hv-monitor, the Lua port of agent.monitor_loop (owner plan items 2 and 3, 2.0.0-lua-alpha4).
-- One pass = inventory -> route-bound probes (asynchronous: curl children, device-bound UDP/ICMP sockets, never
-- blocking uloop) -> counters/activity -> events -> probe policy -> status.json -> checkpoint when due.
-- The published status stays in memory and is answered by rpc.lua without re-reading the file.
-- Runner (monitor_io.lua or a test fake) is the only way out of the process.
-- Not ported yet (fields absent or reduced, see docs/architecture/LUA-MONITOR-ITEM2-2026-10-31.ru.md):
-- failure_diagnosis/failover_plan/candidate_hierarchy, suspicion watcher, website/latency/
-- compare histories, reliability, scan_control. server_endpoint: server_endpoint.lua (cached per tunnel epoch). system_readiness: readiness.lua (refreshed every READINESS_REFRESH s).
-- Speed test and Telegram reports (plan item 7): speed.lua, speed_pause.lua, telegram.lua (see their headers).
if arg and arg[0] and string.find(arg[0],'monitor%.lua$') then package.path='/usr/lib/homensai-vpn/lua/?.lua;'..package.path end
pcall(require,'fmt_safe')  -- a13-162: string.format safe beyond int32 (before any module keeps a copy of it)
local canon=require('canon')
local probe=require('probe')
local accounting=require('accounting')
local reliability=require('reliability')
local rpc=require('rpc')
local policy=require('probe_policy')
local responses=require('response_history')
local latency=require('latency_history')
local retention=require('retention')
local resets=require('stats_reset')
local page=require('monitor_status')
local vendor=require('vendor')
local fast=require('fast_detect')
local gl_sensors=require('gl_sensors')
local stall=require('stall')
local quorum=require('quorum')
local cusum=require('cusum')
local rtt_log=require('heartbeat_rtt_log')
local endpoints=require('server_endpoint')
local mtu_check=require('mtu_check')
local sqm=require('sqm')
local target_log=require('probe_target_log')
local trace_ring=require('trace_ring')  -- a12-33: the per-second RAM trace, to flash only on an event
local probe_plan=require('probe_plan')

local M={}
-- shell-quote one argument (CWE-78 defence in depth): a name with ' or a newline/NUL is refused, never passed on
local function shq(arg)
  if type(arg)~='string' or string.find(arg,"[%z\n']") then error('monitor: unsafe command argument',0) end
  return "'"..arg.."'"
end
M.VERSION=require('version')
M.PROFILE_PATTERN=function(s) return type(s)=='string' and (string.find(s,'^openvpn:%d+_%d+$') or string.find(s,'^wireguard:peer_%d+$'))~=nil end
M.CLOCK_FLOOR=1704067200
M.LEVELS=policy.LEVELS
M.CRITICAL_SAVE_SPACING=60
M.PROBE_WORKERS=2          -- agent.monitor_loop: ThreadPoolExecutor(max_workers=2) over the profiles
M.PASS_WATCHDOG=60         -- seconds: a probe that never called back is reported SYSTEM-001 and the pass ends
-- Nothing outside watches the separate monitor process, and a guarded callback no longer ends it (loop_guard.lua), so
-- the 1 s watcher checks what an error could silently have lost (Monitor:loop_check). A running pass ends at
-- PASS_WATCHDOG; PASS_OVERDUE means even that did not happen. A tick is due when the timer was armed for.
M.PASS_OVERDUE=M.PASS_WATCHDOG+15
M.TICK_OVERDUE=15          -- seconds a tick may be late before it is armed again
M.TICK_REARMS=3            -- armed this many times without one firing: the loop is dead
M.OVERDUE_BEATS=5          -- watcher beats in a row: one long blocking callback is late, not dead
M.TICK_RETRY=10            -- seconds to the next pass when the next delay could not be computed
local NULL=canon.null

local function is_dict(v) return type(v)=='table' and v~=NULL and not canon.is_array(v) and not canon.is_float(v) end
-- owner 23.11 (stage V part A): while the own VPN module runs the tunnels the product must not rewrite GL's /etc/vpn_profiles.d (agent.py: the same)
-- A81-10 + the open item: a damaged mode file or a missing one next to a takeover mark is the module's side too (never «not ours»):
-- the one truth table control_request.own_vpn_state (agent.py: auto_control.own_vpn_state)
local function own_vpn_owns_tunnels(path)
  local function rd(p) local f=io.open(p,'rb');if not f then return nil end;local t=f:read('*a') or '';f:close();return t end
  local function ex(p) local f=io.open(p,'rb');if f then f:close();return true end;return false end
  return require('control_request').own_vpn_state({read=rd,exists=ex},path or '/etc/homensai-ov/mode.json')~='off'
end
M.own_vpn_owns_tunnels=own_vpn_owns_tunnels
local function array_of(v) if type(v)~='table' or v==NULL or (not canon.is_array(v) and next(v)~=nil and #v==0) then return nil end;return v end
local function clamp_int(v,low,high) v=canon.number(v) or tonumber(v);if v and v%1==0 and v>=low and v<=high then return v end;return nil end
local function shallow(t) local out={};for k,v in pairs(t) do out[k]=v end;return setmetatable(out,getmetatable(t)) end
local function tail(list,n) local out=canon.array();for i=math.max(1,#list-n+1),#list do out[#out+1]=list[i] end;return out end

------------------------------------------------------------------------------------------------------
-- inventory (agent.inventory post-processing of inventory.lua's JSON)
------------------------------------------------------------------------------------------------------
function M.normalise_inventory(data)
  if not is_dict(data) then error('invalid inventory') end
  for _,key in ipairs({'profiles','servers','native_candidates','wan_interfaces'}) do
    local value=data[key]
    if value==nil or value==NULL or (type(value)=='table' and next(value)==nil) then value=canon.array() end
    if not array_of(value) then error('invalid inventory array') end
    data[key]=canon.array(value)
  end
  local profiles=canon.array()
  for _,p in ipairs(data.profiles) do
    if not is_dict(p) then error('invalid profile row') end
    if probe.safe(p.id) and probe.safe(p.section) then
      local name=p.name;if name==nil or name==NULL then name=p.id end
      p.name=string.sub(tostring(name),1,64)
      if p.interface~=nil and p.interface~=NULL and not probe.safe(p.interface) then p.interface=NULL end
      if #profiles<400 then profiles[#profiles+1]=p end
    end
  end
  data.profiles=profiles
  if not is_dict(data.settings) then data.settings=canon.object() end
  return data
end

-- monitoring_profiles: enabled catalogue rows plus the two anchored tunnels the plan follows.
function M.monitoring_profiles(data)
  local selected,disabled={},{}
  for _,s in ipairs(data.servers) do
    if s.enabled==true then selected[s.profile]=s elseif s.enabled==false then disabled[s.profile]=true end
  end
  local settings=data.settings
  local anchors={}
  for _,side in ipairs({'source','target'}) do
    local a=settings['plan_'..side..'_tunnel'];if type(a)=='string' then anchors[a]=true end
  end
  local observed=canon.array()
  if #data.servers==0 then
    for _,p in ipairs(data.profiles) do observed[#observed+1]=p end
  else
    for _,p in ipairs(data.profiles) do
      local follow=type(p.vendor_tunnel_id)=='string' and anchors[p.vendor_tunnel_id] and not disabled[p.id]
      if selected[p.id] or follow then observed[#observed+1]=p end
    end
  end
  return observed,selected
end

-- reliability.failure_pair_context on one snapshot: roles from the configured anchors, never route health.
function M.failure_pair(data)
  local settings,rows=data.settings,data.profiles
  local bindings={}
  for _,p in ipairs(rows) do if type(p.vendor_tunnel_id)=='string' and p.interface and p.interface~=NULL then bindings[p.vendor_tunnel_id]=p end end
  local result,anchors={},{}
  for _,role in ipairs({'source','target'}) do
    local anchor=settings['plan_'..role..'_tunnel']
    if not anchor or anchor==NULL or anchor=='' then
      anchor=nil
      local matches={}
      for _,r in ipairs(rows) do if r.id==settings['plan_'..role] then matches[#matches+1]=r end end
      if #matches==1 and type(matches[1].vendor_tunnel_id)=='string' then anchor=matches[1].vendor_tunnel_id end
    end
    local row=anchor and bindings[anchor]
    if not row or not M.PROFILE_PATTERN(row.id) then return canon.object() end
    result[role]=row.id;anchors[#anchors+1]=anchor
  end
  if anchors[1]==anchors[2] or result.source==result.target then return canon.object() end
  return canon.object(result)
end

-- The fields of one probe result that accounting/reliability read, with Python's types: the probe time is
-- time.time() and rtt_ms is round(x, 1), both floats in Python, plain numbers in probe.lua.
function M.typed_result(row)
  local view={}
  for _,k in ipairs({'id','code','dns_ok','https_success','administrative_state'}) do view[k]=row[k] end
  view.time=reliability.pyf(row.time);view.rtt_ms=reliability.pyf(row.rtt_ms)
  return view
end

-- retention_settings.days(settings): the owner's period, by time or by size (retention.lua), 1..30 days
function M.retention_days(settings) return retention.days(settings) end
function M.observation_valid_for(settings)
  local v=clamp_int(settings.interval,10,300)
  if not v then return 90 end
  return math.max(30,math.min(900,v*3))
end
function M.probe_level(settings) return policy.level(settings) end

------------------------------------------------------------------------------------------------------
-- the daemon state
------------------------------------------------------------------------------------------------------
local Monitor={};Monitor.__index=Monitor
M.Monitor=Monitor  -- the methods, for unit tests of one pass part (tests/lua/test_sqm.lua)

function M.new(runner,options)
  options=options or {}
  local self=setmetatable({},Monitor)
  self.runner=runner
  self.runtime=options.runtime or runner.RUNTIME or '/var/run/homensai-vpn'
  self.persist=options.persist or runner.PERSIST or '/etc/homensai-vpn'
  self.version=options.version or M.VERSION
  self.events=canon.array();self.samples=canon.array()
  self.status=nil
  self.published_at=nil
  self.previous_codes=nil
  self.last_save=runner.clock()
  self.settings={interval=30}
  self.critical=false
  self.readiness_sys=options.readiness_sys
  self.readiness_memo={}
  local acc,storage_error=accounting.restore(runner,self.persist)
  self.accounting=acc;self.storage_error=storage_error
  self.env=page.env(runner,self.runtime,self.persist)
  local function read_json(path,default)
    local text=runner.read_file(path)
    if text==nil then return default end
    return canon.decode(text)
  end
  self.io={read_json=read_json,write_json=function(path,value) runner.write_atomic(path,canon.encode(value)) end,
    write_ram=function(path,value) (runner.write_ram or runner.write_atomic)(path,canon.encode(value)) end,
    unsafe=function(path,limit) local size=runner.file_size(path);return size~=nil and size>limit end}
  self.booster=policy.Booster(self.runtime,self.persist,{read_json=read_json,
    write_json=function(path,value)
      if string.sub(path,1,#self.runtime)==self.runtime then self.io.write_ram(path,value) else self.io.write_json(path,value) end
    end})
  self.diagnosing=accounting.stats.diagnostic(runner,runner.wall())
  self.ping_history=self:load_ping_history(self.diagnosing)
  self.ping=probe.PingSampler(runner,function(logical) return probe.route_binding(runner,logical) end,
    function() return runner.exists(self.runtime..'/speed-pause.json') end)
  self.bridge=page.Bridge(runner,self.runtime)
  -- server_endpoint.lua: the peer address of every probed channel (agent.probe), cached per tunnel epoch
  self.endpoint_fs=options.endpoint_fs or (runner.endpoint_fs and runner.endpoint_fs()) or nil
  self.endpoints=endpoints.Observer(self.endpoint_fs)
  -- mtu_check.lua: the large-packet check of each probed channel (low rate; every probe while a black hole is suspected)
  self.mtu=mtu_check.Schedule()
  -- Lua plan item 5: the 1 s pulse of the two Auto channels (off unless option lua_fast_detect '1')
  self.fast=fast.Pulse(runner,function() return runner.exists(self.runtime..'/speed-pause.json') end)
  self.fast_on=false;self.fast_key=nil
  -- GL sensors (GL-SENSORS-2026-11-04.ru.md): WAN underlay echo + diagnosis, WireGuard hotplug events, crash-log refresh
  self.gl=gl_sensors.new(runner,self.runtime,self.persist)
  self.gl_pair=canon.object();self.gl_pass_now=false
  self.plan_memo={measured={}}
  -- plan item 7: speed test (speed.lua, the quiet window speed_pause.lua) and Telegram reports (telegram.lua)
  self.speed_deps=options.speed_deps or require('speed').router({runtime=self.runtime,persist=self.persist,io=runner,nonblocking=true,
    inventory=function() return self:inventory() end,retention_days=function() return M.retention_days(self.settings) end,
    overrides=options.speed_overrides})
  self.telegram_deps=options.telegram_deps or require('telegram').router({runtime=self.runtime,persist=self.persist,io=runner,
    lock=function(fn,directory) return runner.try_lock(directory,fn) end,overrides=options.telegram_overrides})
  self.telegram_run=options.telegram_run
  do
    local ok,saved,notice=pcall(require('telegram').load_state,self.telegram_deps)
    if ok then self.telegram_saved,self.telegram_notice=saved,notice else self.telegram_saved,self.telegram_notice=canon.object(),'TELEGRAM-STATE-CORRUPT' end
  end
  self.vendor=vendor.Observer(options.uuid)
  self.setup_deps={runner=runner,runtime=self.runtime,persist=self.persist,now=runner.wall,
    cursor=options.cursor or function() return require('uci').cursor() end,sync_config=options.sync_config}
  self.rpc=rpc.new({version=self.version,now=function() return runner.wall() end,
    status=function() return self.status end,
    native_status=function() return self:read_json(self.runtime..'/native-status.json',canon.object({state='SERVICE-STOPPED'})) end,
    native_history=function() return page.native_history(self.env,M.retention_days(self.settings),runner.wall()) end,
    inventory=function() return self:inventory() end,
    extras=function(status) self:page_fields(status) end,
    live_extras=function(result,native,clean) self:live_fields(result,native,clean) end,
    live_manual=function(native) local _,value=page.manual_switch(self.env,native,false);return value end,
    speed_pause=function() return self:speed_pause() end,
    speed=function(method,arguments)
      -- plan item 54: during a package operation agent.py answers the speed test with MAINTENANCE-IN-PROGRESS
      if method=='speed_start' and require('maintenance').blocker(runner.read_file,self.persist,runner.wall()) then return rpc.FALLBACK end
      if method=='speed_start' and not self:restore_settled() then return rpc.FALLBACK end  -- N1 (alpha12-25): agent.py decides
      return self:speed_rpc(method,arguments)
    end,
    setup=function(method,arguments)
      local reply=require('setup').save(self.setup_deps,method,arguments)
      if reply==require('setup').FALLBACK then return rpc.FALLBACK end
      return reply
    end,
    probe_targets=function(arguments) return target_log.read(runner.read_file,self.runtime,arguments) end,
    pair_manual=function(arguments)
      -- plan item 54: during a package operation agent.py answers the manual click with MAINTENANCE-IN-PROGRESS
      if require('maintenance').blocker(runner.read_file,self.persist,runner.wall()) then return rpc.FALLBACK end
      if not self:restore_settled() then return rpc.FALLBACK end  -- N1 (alpha12-25): a living restore: agent.py decides
      local manual=require('manual_request')
      local reply=manual.request(self:manual_deps(),arguments)
      if reply==manual.FALLBACK then return rpc.FALLBACK end
      return reply
    end,
    control=function(method,arguments)
      local control=require('control_request')
      local deps=self:control_deps()
      local reply
      if method=='native_start' then reply=control.start(deps,arguments)
      elseif method=='native_stop' then reply=control.stop(deps,arguments)
      elseif method=='fault_cancel' then reply=control.fault_cancel(deps,arguments)
      elseif method=='fault_start' then reply=control.fault_start(deps,arguments)
      else return rpc.FALLBACK end
      if reply==control.FALLBACK then return rpc.FALLBACK end
      return reply
    end},runner)
  return self
end

-- control_request.lua's view of the router (Start/Stop/failure-test buttons, plan item 4)
function Monitor:control_deps()
  local runner,env=self.runner,self.env
  local platform_sys=nil
  local function psys()
    platform_sys=platform_sys or (runner.platform_sys and runner.platform_sys()) or error('platform view unavailable',0)
    return platform_sys
  end
  return {read=runner.read_file,write=runner.write_atomic,remove=runner.remove,now=runner.wall,clock=runner.clock,runtime=self.runtime,persist=self.persist,
    exists=function(path) return (runner.present or runner.exists)(path) end,
    try_lock=function(fn) return runner.try_lock(self.runtime,fn) end,
    native_policy=function() return (runner.command('native_policy')) end,
    journal=function() return self:journal() end,
    auto_blocker=function() return require('platform').auto_blocker(psys(),self.persist) end,
    preparation=function(settings) return require('platform').preparation_snapshot(psys(),settings) end,
    -- a12-63 (F3): true while a selected pair tunnel exists and netifd reports it STOPPED (pair_raise.py brings it up; Start falls back to agent.py)
    pair_tunnels_down=function(settings)
      local ok,roles=pcall(function() return require('identity').roles(settings) end)
      if not ok or type(roles)~='table' then return false end
      for _,name in pairs(roles) do
        local text=runner.command('iface_status',name)
        if text then
          local dok,d=pcall(require('canon').decode,text)
          if dok and type(d)=='table' and d.up==false and not d.pending then return true end
        end
      end
      return false
    end,
    read_state=function() return page.read_state(env) end,
    intent=function() return require('pair').intent(env) end,
    terminalize=function() return require('manual').terminalize_pending_locked(env,'CANCELLED','CONTROL-REVISION-STALE') end,
    nft=function(action)
      if not runner.command_rc then return 255,'' end
      return runner.command_rc(action=='list' and 'nft_fault_list' or 'nft_fault_delete')
    end}
end

-- native_switch.journal_read(): the checked journal (journal.lua), parsed again only when the file changed.
function Monitor:journal()
  local runner=self.runner
  local path=self.persist..'/native-transaction.json'
  local key=runner.file_key and runner.file_key(path) or nil
  local memo=self.journal_memo
  if key and memo and memo.key==key then
    if memo.err~=nil then error(memo.err,0) end
    return memo.value
  end
  local ok,value=pcall(require('journal').read,{fs={read=runner.read_file,unsafe=runner.unsafe},path=path})
  self.journal_memo={key=key,value=ok and value or nil,err=(not ok) and value or nil}
  if not ok then error(value,0) end
  return value
end

-- backend.order() for the display: the router policy (native_policy.lua) re-read only when one of its UCI
-- packages (or an uncommitted change of one) changed; order and hash cached per process bindings.
Monitor.POLICY_PACKAGES={'route_policy','firewall','homensai_vpn','mtkhnat','glipv6','network'}
function Monitor:policy_data()
  local runner=self.runner
  local parts={}
  for _,p in ipairs(Monitor.POLICY_PACKAGES) do
    parts[#parts+1]=tostring(runner.file_key and runner.file_key('/etc/config/'..p))
    parts[#parts+1]=tostring(runner.file_key and runner.file_key('/tmp/.uci/'..p))
  end
  local key=table.concat(parts,'|')
  local memo=self.policy_memo
  if not (runner.file_key and memo and memo.key==key) then
    local text,err=runner.command('native_policy')
    if not text then error(err or 'POLICY-READ-FAILED',0) end
    local value=canon.decode(text)
    local sections=is_dict(value) and value.sections or nil
    if type(sections)=='table' and not canon.is_array(sections) and next(sections)==nil then sections=canon.array() end
    if not canon.is_array(sections) then error('POLICY-READ-FAILED',0) end
    memo={key=key,sections=sections,settings=is_dict(value) and value.settings or nil,orders={}};self.policy_memo=memo
  end
  return memo
end
function Monitor:policy_order(bindings)
  local memo=self:policy_data()
  local bkey=bindings and canon.encode(bindings) or '-'
  local row=memo.orders[bkey]
  if not row then
    local identity=require('identity')
    row={identity.policy_order(memo.sections,bindings),identity.policy_hash(memo.sections,bindings)}
    memo.orders[bkey]=row
  end
  return row[1],row[2]
end

-- channel_path.public_status (channel_path.lua): no Python process, no kernel attestation of our own
function Monitor:channel_path(status,now)
  local env=self.env
  return require('channel_path').public_status({journal=function() return self:journal() end,
    state=function() return page.read_state(env) end,
    order=function(bindings) return self:policy_order(bindings) end},status,now)
end

-- A RAM/flash JSON file parsed again only when its file key changed (agent.read_json: default when missing,
-- raises on a damaged file). Callers never modify the value.
function Monitor:cached_json(path,default)
  local runner=self.runner
  local key=runner.file_key and runner.file_key(path) or nil
  self.json_memo=self.json_memo or {}
  if key==nil then
    self.json_memo[path]=nil
    local text=runner.read_file(path)
    if text==nil then return default end
    return canon.decode(text)
  end
  local memo=self.json_memo[path]
  if memo and memo.key==key then
    if memo.err~=nil then error(memo.err,0) end
    if memo.value==nil then return default end
    return memo.value
  end
  local ok,value=pcall(function()
    local text=runner.read_file(path)
    if text==nil then return nil end
    return canon.decode(text)
  end)
  self.json_memo[path]={key=key,value=ok and value or nil,err=(not ok) and value or nil}
  if not ok then error(value,0) end
  if value==nil then return default end
  return value
end

-- scan_control.public (page_controls.lua): scan.state parsed once per file version; a damaged file leaves the
-- field out, as the bridge did.
function Monitor:scan_status(now)
  return require('page_controls').scan_public(self:cached_json(self.runtime..'/scan.state',canon.object()),now)
end

-- manual_control.display_diagnostic: display-diagnostic.json younger than 15 s (shared with Python), else one
-- diagnostic of the Lua backend in this process (only the legacy non-pair path needs it), written back for 15 s.
Monitor.DISPLAY_DIAGNOSTIC_SECONDS=15
Monitor.CONTROLS_LOG_EVERY=600  -- E-9: a repeated PAGE-CONTROLS-UNAVAILABLE fallback is logged once per 10 min
function Monitor:display_diagnostic(now)
  local path=self.runtime..'/display-diagnostic.json'
  local ok,row=pcall(function() return self:cached_json(path,canon.object()) end)
  if ok and is_dict(row) then
    local t=canon.number(row.time)
    if t and 0<=now-t and now-t<Monitor.DISPLAY_DIAGNOSTIC_SECONDS and canon.is_array(row.blockers)
       and (row.selection==nil or row.selection==NULL or is_dict(row.selection)) then
      local selection=row.selection;if selection==NULL then selection=nil end
      return row.blockers,selection
    end
  end
  local diagnose=self.diagnostic_override or function()
    local backend=self:legacy_backend()
    -- display only: the idle view may answer (owner decision 08.11.2026, platform.view); nothing writes from it
    local found,selection=(backend.diagnostic_idle or backend.diagnostic)()
    return backend.key_blockers(found,selection),selection
  end
  local dok,blockers,selection=pcall(diagnose)
  if not dok or not canon.is_array(blockers) then error(require('page_controls').UNAVAILABLE,0) end
  pcall(function()
    self.io.write_ram(path,canon.object({time=canon.float(now),blockers=blockers,selection=selection==nil and NULL or selection}))
  end)
  return blockers,selection
end

-- The Lua backend for the legacy display diagnostic, built on first use. Its commands run through the monitor's
-- file-captured exec (a pipe read would be cut short by the SIGCHLD of the monitor's own probe children).
function Monitor:legacy_backend()
  if self.backend_view then return self.backend_view end
  local runner=self.runner
  if not runner.exec then error('no command runner',0) end
  local sys=require('sys')
  local Refused=require('auto_control').Refused
  local view=setmetatable({},{__index=sys})
  function view.exec(argv,opts)
    if opts and opts.input then return sys.exec(argv,opts) end
    local rc,out=runner.exec(argv,opts and opts.timeout and {timeout=opts.timeout} or nil)
    out=out or ''
    if #out>((opts and opts.max) or 2*1024*1024) then error(setmetatable({code='NATIVE-SYSTEM-001',value_error=true},Refused),0) end
    return rc,out
  end
  function view.command(argv,opts)
    local rc,out=view.exec(argv,opts)
    if rc~=0 then error(setmetatable({code=opts and opts.code or 'COMMAND-FAILED',value_error=true},Refused),0) end
    return out
  end
  self.backend_view=require('backend').new(view)
  return self.backend_view
end

-- manual_switch_control (page_controls.lua): pair_manual.controls() or manual_control.control_status(), chosen
-- like agent.status_reply; returns control, manual_switch. A nil control: the Lua side could not answer.
function Monitor:manual_controls(status,now)
  local env=self.env
  local controls=require('page_controls')
  local native=status.native_failover
  local function native_file() return self:cached_json(self.runtime..'/native-status.json',canon.object()) end
  local function settings()
    local value=self:policy_data().settings
    if value==nil then error('KeyError',0) end
    return value
  end
  local common={now=now,runtime=self.runtime,persist=self.persist,native=native_file,settings=settings,
    current_revision=function() return page.current_revision(env) end,
    journal=function() return self:journal() end,
    read_json=function(path,default) return self:cached_json(path,default) end}
  local pair_deps=setmetatable({
    read_state=function() return page.read_state(env) end,
    intent=function() return require('pair').intent(env) end,
    validate_bindings=function(bindings) return require('identity').validate(bindings) end,
    order=function(bindings) return self:policy_order(bindings) end,
    status=function() return status end,
    queued=function() return require('manual').read(env) end,
    ledger=function() return self:cached_json(self.persist..'/pair-auto-budget.json',canon.object({events=canon.array()})) end,
    effective=function(ledger,at) return require('pair').effective_events(env,ledger,at) end,
    kernel=function(state,_,live) return require('channel_path').page_kernel(native_file(),state,live,now) end,
    fast=function() return require('manual_request').fast_switch_enabled(self.runner.config_text and self.runner.config_text() or nil) end,
    key_unaccepted=function(identifier)
      if type(identifier)~='string' then return nil end
      local function read(path)
        local f=io.open(path,'rb');if not f then return nil end
        local text=f:read(2*1024*1024);f:close();return text
      end
      local ok,pinned=pcall(require('server_pin').gate,read,self.runtime,self.persist,{identifier})
      return ok and pinned or nil
    end,
  },{__index=common})
  local legacy_deps=setmetatable({diagnostic=function() return self:display_diagnostic(now) end},{__index=common})
  local manual=nil
  local function choose(available)
    local use_pair,public=page.manual_switch(env,native,available)
    manual=public
    return use_pair
  end
  local ok,control=pcall(controls.manual_switch_control,pair_deps,legacy_deps,choose)
  if not ok then
    -- E-9 (emulator install run 2): PAGE-CONTROLS-UNAVAILABLE is the planned hand-over to status_bridge.py, but it was
    -- logged (stderr = daemon.err) at every page poll. The same text is logged at most once per CONTROLS_LOG_EVERY s.
    local text=tostring(control)
    if self.runner.log and (self.controls_logged~=text or not (now-(self.controls_logged_at or 0)<Monitor.CONTROLS_LOG_EVERY)) then
      self.controls_logged,self.controls_logged_at=text,now
      self.runner.log('manual_switch_control in Lua: '..text..' (the Python bridge answers instead; repeated at most every '..Monitor.CONTROLS_LOG_EVERY..' s)')
    end
    return nil,nil
  end
  return control,manual
end

-- manual_request.lua's view of the router (plan item 4): RAM/flash files, the config file, the control lock
function Monitor:manual_deps()
  local runner,env=self.runner,self.env
  local cursor_fn=self.setup_deps.cursor
  return {read=runner.read_file,write=runner.write_atomic,now=runner.wall,runtime=self.runtime,persist=self.persist,
    config_text=function() return runner.config_text and runner.config_text() or nil end,
    uci_get=function(option) local c=cursor_fn();return c:get('homensai_vpn','main',option) end,
    status=function() return self.status end,
    read_state=function() return page.read_state(env) end,
    current_revision=function() return page.current_revision(env) end,
    try_lock=function(fn) return runner.try_lock(self.runtime,fn) end}
end

function Monitor:read_json(path,default)
  local ok,value=pcall(function()
    local text=self.runner.read_file(path)
    if text==nil then return nil end
    return canon.decode(text)
  end)
  if ok and value~=nil then return value end
  return default
end

function Monitor:inventory()
  local text,err=self.runner.command('inventory')
  if not text then error(err or 'inventory unavailable') end
  return M.normalise_inventory(canon.plain(canon.decode(text)))
end

-- Work mode: an empty in-memory history, never filled nor saved (the flash copy stays intact).
-- The HTTPS-latency history (latency_history.lua) follows the same rule and is (re)loaded with it.
function Monitor:load_ping_history(diagnosing)
  if not diagnosing then self.latency=latency.new();return responses.new() end
  self.latency=latency.load(self.io,self.persist..'/'..latency.NAME)
  return responses.load(self.io,self.persist..'/'..responses.NAME)
end

-- agent.checkpoint(accounting, latency, ..., ping_response): the accounting always, the histories in Diagnostics.
function Monitor:checkpoint()
  accounting.checkpoint(self.runner,self.persist,self.accounting)
  if self.diagnosing and self.latency then
    local ok=pcall(function() self.latency:save(self.io,self.persist..'/'..latency.NAME,self.runner.wall()) end)
    if not ok and self.latency.notice~='LATENCY-HISTORY-UNAVAILABLE' then self.latency.notice='LATENCY-HISTORY-WRITE-FAILED' end
  end
  if self.diagnosing and self.ping_history then
    local ok=pcall(function() self.ping_history:save(self.io,self.persist..'/'..responses.NAME,self.runner.wall()) end)
    if not ok and self.ping_history.notice~=responses.PREFIX..'-UNAVAILABLE' then self.ping_history.notice=responses.PREFIX..'-WRITE-FAILED' end
  end
end

-- sample_wan_counters: WAN firewall-zone interfaces are explicit sources, not guessed default routes.
function Monitor:sample_wan(data,now,max_gap)
  local runner=self.runner
  local links,seen,devices={},{},canon.array()
  for _,logical in ipairs(data.wan_interfaces) do
    if type(logical)=='string' and probe.safe(logical) then
      local ok=pcall(function()
        local text,err=runner.command('iface_status',logical)
        if not text then error(err) end
        local interface=canon.plain(canon.decode(text))
        -- CR-01: explicit if/else; `boolean and up or 'unknown'` turned up=false into 'unknown', so DOWN was never set.
        if type(interface.up)=='boolean' then links[#links+1]=interface.up else links[#links+1]='unknown' end
        local proto=interface.proto
        if not interface.up or proto=='ovpnclient' or proto=='wgclient' or proto=='openvpn' or proto=='wireguard' then return end
        local device=interface.l3_device or ''
        if not probe.safe(device,15) or seen[device] then return end
        seen[device]=true
        if self.accounting.wan==nil then self.accounting.wan=accounting.new() end
        local ifindex=tonumber(runner.sysfs(device,'ifindex'));local rx=tonumber(runner.sysfs(device,'statistics/rx_bytes'));local tx=tonumber(runner.sysfs(device,'statistics/tx_bytes'))
        if not ifindex or not rx or not tx then error('unreadable counters') end
        self.accounting.wan:sample(device,ifindex,rx,tx,now,max_gap)
        devices[#devices+1]=canon.object({device=device})
      end)
      if not ok then
        links[#links+1]='unknown'
        if self.accounting.wan then self.accounting.wan.gaps=self.accounting.wan.gaps+1;self.accounting.wan:note_gap(now,now) end
      end
    end
  end
  local any_up,all_down=false,#links>0
  for _,v in ipairs(links) do if v==true then any_up=true end;if v~=false then all_down=false end end
  data.uplink_observation=canon.object({time=now,state=all_down and 'DOWN' or (any_up and 'LINK-UP' or 'UNKNOWN'),
    scope='configured WAN-zone interface link state; not Internet proof'})
  return devices
end

------------------------------------------------------------------------------------------------------
-- the owner's statistics reset (stats_reset.lua; agent.monitor_loop applies it at the top of a pass)
------------------------------------------------------------------------------------------------------
-- Returns true when a request was applied (or refused with a coded result), false when none is queued or a lock
-- it needs is busy (the request stays queued for the next pass; the loop never waits for a lock).
function Monitor:stats_reset()
  local runner=self.runner
  local parts=resets.peek(runner,self.runtime)
  if not parts then
    if runner.exists(self.runtime..'/'..resets.REQUEST) then resets.pending(runner,self.runtime) end  -- malformed: drop it
    return false
  end
  local function work()
    local request=resets.pending(runner,self.runtime)
    if not request then return end
    -- Work mode holds empty histories: a reset works on the real flash copies and saves exactly those.
    local state=resets.histories(runner,self.persist,self.diagnosing and {latency=self.latency,ping=self.ping_history} or nil)
    state.samples=self.samples
    local ctx={runner=runner,persist=self.persist,env=self.env,days=M.retention_days(self.settings)}
    local ok,result=pcall(resets.apply,ctx,request,self.accounting,state,runner.wall())
    if not ok then result=canon.object({nonce=request.nonce,scope=request.scope,time=canon.float(runner.wall()),done=false,code='STATS-RESET-FAILED'}) end
    if result.done then
      local saved=pcall(resets.save,ctx,self.accounting,state)
      if saved then self.last_save=runner.clock();self.accounting.reliability.critical=false
      else result.done=false;result.code='STORAGE-001' end
      if result.done and request.scope=='samples' then self.samples=state.samples end
      if self.diagnosing then self.latency=state.latency;self.ping_history=state.ping
      elseif result.done then pcall(responses.work_reset,self.ping_history,request.scope,runner.wall()) end
    end
    pcall(function() (runner.write_ram or runner.write_atomic)(self.runtime..'/'..resets.RESULT,canon.encode(result)) end)
  end
  local function with_speed_lock()
    if not (parts.speed or parts.faults) or not runner.try_lock then return work() end
    local taken=runner.try_lock(self.runtime,work)
    if not taken then error('busy',0) end
  end
  local ok,err
  if parts.auto and runner.try_lock then
    ok,err=pcall(function()
      local taken=runner.try_lock(self.persist,with_speed_lock,'native-history.lock')
      if not taken then error('busy',0) end
    end)
  else ok,err=pcall(with_speed_lock) end
  if not ok then
    if err=='busy' then return false end
    error(err,0)
  end
  return true
end

-- Per-target probe log (probe_target_log.lua, option probe_target_log, default on): one RAM line per Auto channel per
-- pass with the result and latency of each target of that very pass and the heartbeat misses since the previous line.
-- It reads what the pass measured; it never fails the pass (a full or unwritable RAM disk is logged once).
function Monitor:target_log(measured,pair,settings,dense)
  if not target_log.enabled(settings) then return end
  local runner=self.runner
  local ok,err=pcall(function()
    if not self.target_writer then self.target_writer=target_log.Writer(runner,self.runtime) end
    local results,hb={},{}
    for _,row in ipairs(measured) do
      if pair.source~=nil and (row.id==pair.source or row.id==pair.target) then
        results[#results+1]=row
        hb[row.id]=self.fast:take_heartbeat(row.id)
      end
    end
    self.target_writer:record(results,hb,dense,runner.wall())
  end)
  pcall(self.trace_pass,self,measured)  -- a12-33
  if ok then self.target_log_error=nil
  elseif self.target_log_error~=tostring(err) then
    self.target_log_error=tostring(err)
    if runner.log then runner.log('probe target log: '..tostring(err)) end
  end
end

-- a12-33 trace ring (owner decision 15.11.2026 ~15:50; trace_ring.lua): set only by M.start (the daemon), so a test monitor writes
-- nothing. trace_tick once a second (the pulse: round trip, lost beats, congestion of every channel), trace_pass once per pass (the
-- result of each channel) and the events of the pass: the active channel changed (switch), a channel's check got a code (failure),
-- the owner's Auto went from on to off (stop). CHANNEL-CONGESTED-ON comes from the pulse (fast.on_event). Python: agent.monitor_loop
function Monitor:trace_tick()
  if not self.trace or not self.fast.active then return end
  local rows=canon.array()
  for _,id in ipairs(self.fast.order) do
    local ch=self.fast.channels[id]
    if ch then rows[#rows+1]=canon.object({id=id,rtt=type(ch.rtt_ms)=='number' and canon.float(ch.rtt_ms) or NULL,lost=ch.lost or 0,cong=ch.congested==true}) end
  end
  self.trace:record('beat',rows)
end
function Monitor:trace_pass(measured)
  if not self.trace then return end
  local rows,codes=canon.array(),{}
  for _,row in ipairs(measured or {}) do
    if type(row)=='table' and type(row.id)=='string' then
      local code=type(row.code)=='string' and row.code or nil
      rows[#rows+1]=canon.object({id=row.id,code=code or NULL,rtt=type(row.rtt_ms)=='number' and canon.float(row.rtt_ms) or NULL,
        https=type(row.https_success)=='number' and row.https_success or NULL})
      codes[row.id]=code or false
    end
  end
  self.trace:record('pass',rows)
  local native=self:read_json(self.runtime..'/native-status.json',canon.object())
  local intent=self:read_json(self.runtime..'/pair-auto-control.json',canon.object())
  local active=is_dict(native) and type(native.active)=='string' and native.active or nil
  local requested=is_dict(intent) and intent.mode or nil
  for _,reason in ipairs(self.trace_watch:observe(active,codes,requested)) do
    self.trace:event(reason,nil,reason=='failure' and self.trace_watch.detail or nil)  -- a12-34: the failed channels in the line
  end
end

------------------------------------------------------------------------------------------------------
-- one pass, asynchronous
------------------------------------------------------------------------------------------------------
-- start_pass(done): begins a pass; done(status) runs once when it is published (at once with synchronous fakes).
function Monitor:start_pass(done)
  done=done or function() end
  if self.passing then return false end
  self.passing=true  -- from here on only finish() clears it, and every path reaches finish(): passes never stop for good
  local runner=self.runner
  self.pass_started=nil
  local finished=false
  local watchdog
  local function finish(ctx,err)
    if finished then return end;finished=true
    if watchdog then watchdog.cancel() end
    if ctx and not err then
      local ok,ferr=pcall(function() self:finish_pass(ctx) end)
      if not ok then err=ferr end
    end
    if err then pcall(function() self:publish_failure(err) end) end
    pcall(function() self.pass_seconds=runner.clock()-self.pass_started end)
    self.passing=false
    self.spread_release=nil
    done(self.status)
  end
  local ok,err=pcall(function()
    self.pass_started=runner.clock()
    pcall(function() self:stats_reset() end)
    local now_diagnosing=accounting.stats.diagnostic(runner,runner.wall())
    if now_diagnosing~=self.diagnosing then
      if self.diagnosing then pcall(function() self:checkpoint();self.last_save=runner.clock() end) end
      self.diagnosing=now_diagnosing
      self.ping_history=self:load_ping_history(now_diagnosing)
    end
    self.pass_started=runner.clock()
    local data=self:inventory()
    local settings=data.settings
    self.settings=settings
    local now=runner.wall()
    self.accounting:apply_detail_retention(M.retention_days(settings),now)
    local observed,selected=M.monitoring_profiles(data)
    local bound=probe.probe_profiles(observed,settings)
    local pass_dense=false  -- published with each sample: the failure model's cadence (channel_model.lua)
    do
      local okd,dense=pcall(function() return self.booster:dense(now) end);pass_dense=okd and dense~=nil
      -- a12-70 §10: the short wait only in an episode the data-plane pulse started (reason echo-silent) with the owner's option
      local short,device=nil,nil
      if pass_dense and type(dense)=='table' and dense.reason==fast.PLANE_REASON then
        short=require('channel_model').plane_timeout(settings)
        local ch=self.fast and self.fast.channels and self.fast.channels[dense.profile] or nil  -- only the silent source's device
        device=type(ch)=='table' and ch.device or nil
        if device==nil then short=nil end
      end
      probe.set_dense(pass_dense,short,device);self.pass_short=short
    end
    do local ids={};for _,p in ipairs(bound) do ids[p.id]=true end;self.endpoints:retain(ids) end
    self.pass_slot=probe_plan.begin_slot(self.grid_slot,runner.clock())
    local planned
    bound,planned=self:pass_plan(bound,settings)  -- after retain: a skipped reserve keeps its endpoint reading
    local function endpoint(profile,now) return self.endpoints:observe(profile,now) end
    local function mtu(profile_id,binding,cb) mtu_check.run(runner,self.mtu,profile_id,binding,cb) end
    local ctx={data=data,settings=settings,observed=observed,selected=selected,bound=bound,results={},dense=pass_dense,planned=planned}
    local next_index,running,completed=1,0,0
    local launch
    -- the i-th measurement starts at its phase (probe_plan: the carrying primary last); a suspicion releases the wait
    local function spread_wait(index)
      local offset=planned.offsets[index] or 0
      if ctx.released or offset<=0 or not runner.after then return false end
      local wait=offset-(runner.clock()-self.pass_started)
      if wait<=0.01 then return false end
      if not ctx.spread_timer then
        ctx.spread_timer=runner.after(math.ceil(wait*1000),function() ctx.spread_timer=nil;if not finished then launch() end end)
      end
      return true
    end
    self.spread_release=function()
      ctx.released=true
      if ctx.spread_timer then ctx.spread_timer.cancel();ctx.spread_timer=nil end
      if not finished then launch() end
    end
    launch=function()
      while running<M.PROBE_WORKERS and next_index<=#bound do
        if spread_wait(next_index) then return end
        local index=next_index;next_index=next_index+1;running=running+1
        local okp=pcall(probe.probe,runner,bound[index],function(result)
          if ctx.results[index] then return end
          ctx.results[index]=result;running=running-1;completed=completed+1
          if completed==#bound then finish(ctx) else launch() end
        end,endpoint,mtu)
        if not okp and not ctx.results[index] then
          ctx.results[index]={id=bound[index].id,time=runner.wall(),code='SYSTEM-001'};running=running-1;completed=completed+1
        end
      end
      if completed==#bound then finish(ctx) end
    end
    if runner.after then
      watchdog=runner.after(M.PASS_WATCHDOG*1000,function()
        local okw,werr=pcall(function()
          local pending={}
          for index,p in ipairs(bound) do
            if not ctx.results[index] then pending[#pending+1]=tostring(p.id);ctx.results[index]={id=p.id,time=runner.wall(),code='SYSTEM-001'} end
          end
          local live=runner.live_count and runner.live_count() or -1
          if runner.log then runner.log('pass watchdog: probes did not finish in '..M.PASS_WATCHDOG..' s: '..table.concat(pending,',')..'; armed loop objects '..live) end
        end)
        if okw then finish(ctx) else finish(nil,werr) end  -- the pass ends whatever failed here
      end)
    end
    launch()
  end)
  if not ok then finish(nil,err) end
  return true
end

-- a12-57 (W2; Python twin: agent.lane_check_rows): the monitor's own check of every enabled lane protocol that has no pair
-- row (lanes.check_targets): the same probe as the pair rows, once per pass, only with option lanes on. The probes run
-- asynchronously after the pass; the rows of the previous round are published (channel_state ignores a row older than
-- FRESH). Option off: nothing is measured, nothing is kept.
function Monitor:lane_checks(settings,rows)
  local out=canon.array({})
  if settings.lanes~=true then self.lane_check_rows=nil;self.lane_probing=nil;return out end
  local runner=self.runner
  local lanes=require('lanes')
  local picked=require('server_pick').project(self:read_json(self.runtime..'/'..require('server_pick').RESULT,NULL))
  local targets=lanes.check_targets(picked,settings,rows)
  local stored,keep=self.lane_check_rows or {},{}
  for _,iface in ipairs(targets) do
    if stored[iface] then out[#out+1]=stored[iface];keep[iface]=stored[iface] end
  end
  self.lane_check_rows=keep
  if self.lane_probing and runner.clock()-self.lane_probing<M.PASS_WATCHDOG then return out end
  if #targets==0 then self.lane_probing=nil;return out end
  self.lane_probing=runner.clock()
  local token=self.lane_probing
  local function mtu(profile_id,binding,cb) mtu_check.run(runner,self.mtu,profile_id,binding,cb) end
  local index=0
  local function step()
    if self.lane_probing~=token then return end
    index=index+1
    local iface=targets[index]
    if iface==nil then self.lane_probing=nil;return end
    local called=false
    local function cb(result)
      if called then return end;called=true
      if self.lane_probing==token and self.settings and self.settings.lanes==true then
        local okr,row=pcall(lanes.check_row,iface,result)
        if okr then self.lane_check_rows=self.lane_check_rows or {};self.lane_check_rows[iface]=row end
      end
      step()
    end
    local okp=pcall(probe.probe,runner,{id='lane:'..iface,interface=iface,administrative_state='enabled'},cb,nil,mtu)
    if not okp then cb({time=runner.wall(),code='SYSTEM-001'}) end
  end
  step()
  return out
end

-- agent.pass_plan: probe_plan.plan over the previous pass; a failure measures everything. -> bound in start order, plan
function Monitor:pass_plan(bound,settings)
  local runner=self.runner
  local ids={};for index,p in ipairs(bound) do ids[index]=p.id end
  local ok,planned=pcall(function()
    local memo=self.plan_memo
    local pair=memo.pair or {};local rows=memo.rows or {}
    local source,target=pair.source,pair.target
    if source==NULL then source=nil end
    if target==NULL then target=nil end
    local now=runner.wall()
    local row=target~=nil and rows[target] or nil
    return probe_plan.plan(ids,{interval=self.booster:interval(settings,now),valid_for=M.observation_valid_for(settings),now=now,
      source=source,target=target,native=memo.native,dense=self.booster:dense(now)~=nil,boost=self.booster:active(),
      waiting=self.booster:waiting(now),source_clean=source~=nil and probe_plan.clean(rows[source]),
      target_clean=target~=nil and probe_plan.clean(rows[target]),reserve_time=row and canon.number(row.time) or nil},settings)
  end)
  if not ok then
    local offsets={};for index=1,#ids do offsets[index]=0.0 end
    planned={skip={},order=ids,offsets=offsets}
  end
  local by_id={};for _,p in ipairs(bound) do by_id[p.id]=p end
  local ordered={};for index,id in ipairs(planned.order) do ordered[index]=by_id[id] end
  return ordered,planned
end

-- A suspicion during the phase wait of a running pass: the rest of the pass starts now.
function Monitor:spread_now()
  if self.spread_release then self.spread_release() end
end
-- A suspicion wants a full check now: the rest of a running pass, or the next pass in a tick.
function Monitor:suspected_now(timer)
  if self.passing then self:spread_now() else timer:set(1) end
end

-- loop_check(now): called every second by the watcher. nil, 'tick' (the armed next pass did not come) or 'pass' (a
-- running pass outlived its own watchdog). OVERDUE_BEATS beats in a row: a callback that blocked the loop for a while
-- makes everything late at once, and the pass watchdog must get its chance to fire first.
function Monitor:loop_check(now)
  local late=nil
  if self.passing then
    if self.pass_started and now-self.pass_started>M.PASS_OVERDUE then late='pass' end
  elseif self.tick_due and now-self.tick_due>M.TICK_OVERDUE then late='tick' end
  if not late then self.overdue_beats=0;return nil end
  self.overdue_beats=(self.overdue_beats or 0)+1
  if self.overdue_beats<M.OVERDUE_BEATS then return nil end
  self.overdue_beats=0
  return late
end

function Monitor:publish_failure(err)
  local runner=self.runner
  if runner.log then runner.log('pass failed: '..tostring(err)) end
  local stub=canon.object({version=self.version,mode='monitor',error='SYSTEM-001',time=runner.wall()})
  pcall(function() runner.write_atomic(self.runtime..'/status.json',canon.encode(stub)) end)
  self.status=stub
  self.settings={interval=30}
end

function Monitor:finish_pass(ctx)
  local runner=self.runner
  local data,settings,observed,selected=ctx.data,ctx.settings,ctx.observed,ctx.selected
  local raw={}
  for index in ipairs(ctx.bound) do raw[#raw+1]=ctx.results[index] end
  -- Read metadata again after the network observations (agent.monitor_loop): never attach a former configured
  -- profile's success to its replacement on a tunnel.
  local after=self:inventory()
  local observation,measured=self.vendor:observe(data,after,raw,runner.wall())
  local mapped={}
  for _,p in ipairs(measured) do mapped[p.id]=p end
  local planned=ctx.planned or {skip={},order={},offsets={}}
  for _,id in ipairs(planned.skip) do
    local kept=probe_plan.carried(self.plan_memo.measured[id],observation)
    if kept~=nil then mapped[id]=kept end
  end
  local rows=canon.array()
  for _,p in ipairs(observed) do
    local row=shallow(p)
    local result=mapped[p.id]
    if result then for k,v in pairs(result) do row[k]=v end
    else
      local inactive=not p.interface or p.interface==NULL or p.administrative_state=='disabled'
      row.code=inactive and 'PROFILE-INACTIVE' or 'CHECK-LIMIT'
    end
    if row.code==nil then row.code=NULL end  -- Python writes "code": null for a healthy channel
    local custom=selected[p.id] or {}
    row.router_name=p.name
    row.name=(custom.name and custom.name~=NULL and custom.name~='') and custom.name or p.name
    row.channel=(custom.channel and custom.channel~=NULL and custom.channel~='') and custom.channel or 'default'
    row.priority=custom.priority==nil and 100 or custom.priority
    rows[#rows+1]=row
  end
  local interval=clamp_int(settings.interval,1,3600) or 10
  local now=runner.wall()
  local wan_devices=canon.array()
  if now>=M.CLOCK_FLOOR then
    wan_devices=self:sample_wan(data,now,interval*3)
    accounting.sample_counters(runner,measured,self.accounting,now,interval*3)
    self.accounting:track_activity(rows,now,interval*3)
  else self.storage_error='CLOCK-001' end
  local pair=M.failure_pair(data)
  local metric=policy.response_metric(settings)
  local target=policy.RESPONSE_METRICS[metric]
  -- Ping cadence is the owner's own setting (ping_interval, default 1 min), not the probe level (agent.py).
  self.ping:configure(policy.ping_interval(settings),target or nil,policy.ping_valid_for(settings))
  local okp=pcall(function() self.ping:apply(rows,pair,runner.wall()) end)
  if not okp then for _,row in ipairs(rows) do row.ping=probe.ping_public(row,'unavailable','PING-UNAVAILABLE') end end
  for _,row in ipairs(rows) do
    row.role=row.id==pair.source and 'source' or (row.id==pair.target and 'target' or 'unknown')
  end
  local native=self:read_json(self.runtime..'/native-status.json',canon.object())
  now=runner.wall()
  local pass_samples={}
  for _,row in ipairs(measured) do
    self.accounting:observe(M.typed_result(row),interval*3,native,pair)
    local sample=canon.object()
    for _,k in ipairs({'id','time','code','rtt_ms','https_success','dns_ok','interface','vendor_tunnel_id','vendor_generation'}) do
      sample[k]=row[k]==nil and NULL or row[k]
    end
    sample.dense=ctx.dense==true
    self.samples[#self.samples+1]=sample
    pass_samples[#pass_samples+1]=sample
  end
  self:target_log(measured,pair,settings,ctx.dense==true)
  local kept=self.diagnosing and 86400*M.retention_days(settings) or accounting.WORK_SAMPLE_SECONDS
  local samples=canon.array()
  for _,s in ipairs(self.samples) do
    local t=canon.number(s.time) or 0
    if t>=now-kept then samples[#samples+1]=s end
  end
  self.samples=tail(samples,10000)
  -- The failure model's view of the pair channels (channel_model.lua; one source for the page, the history and the
  -- dense confirmation). Auto decides with the same function over the same samples.
  local failure_models=nil
  pcall(function()
    local CM=require('channel_model')
    for _,row in ipairs(rows) do
      if row.id~=nil and (row.id==pair.source or row.id==pair.target) then
        local view=CM.row_view(self.samples,row,runner.wall(),M.observation_valid_for(settings),settings)
        if view~=nil then row.failure_model=view;failure_models=failure_models or {};failure_models[row.id]=view end
      end
    end
  end)
  -- agent.monitor_loop's speed part: traffic sample, cancel on a failed channel, automatic tests, history age
  local okspeed=pcall(function() self:speed_pass(data,rows,measured,wan_devices) end)
  if not okspeed then self.events[#self.events+1]=canon.object({time=runner.wall(),code='SPEED-MONITOR-UNAVAILABLE'}) end
  -- item 159 F-09: on plain OpenWrt a WireGuard server without a handshake for 3 minutes is VPN-001 (does not answer)
  if type(settings)=='table' and settings.platform=='plain-openwrt' and runner.wg_handshakes then
    pcall(function()
      local po=require('plain_openwrt')
      po.mark_dead_peers(rows,runner.wall(),function(device) return po.wg_latest(runner.wg_handshakes(device)) end,NULL)
    end)
  end
  -- R31 (owner 12.11.2026): Auto of the plain OpenWrt lanes runs here, like the GL lanes, in both monitors (Python twin:
  -- agent.py). Nothing unless the owner turned the mode on; resume + boot once per boot; the owner's Start/Stop decides
  -- (never a silent Start). Developed and verified in emulation and a docker OpenWrt 23.05 container, not on a real router.
  self.plain_lanes=nil
  if type(settings)=='table' and settings.platform=='plain-openwrt' then
    local okp,plain=pcall(function() local PA=require('plain_lane_apply');return PA.monitor_pass(PA.router_io(),rows) end)
    if okp and type(plain)=='table' then self.plain_lanes=plain
    else self.events[#self.events+1]=canon.object({time=runner.wall(),code='PLAIN-APPLY-FAILED'}) end
  end
  -- events: a changed verdict per profile against the previous published pass (status.json after a restart)
  if self.previous_codes==nil then
    self.previous_codes={}
    local previous=self:read_json(self.runtime..'/status.json',canon.object())
    for _,p in ipairs(type(previous.profiles)=='table' and previous.profiles or {}) do
      if is_dict(p) and p.id then
        local code=p.code;if code==NULL then code=nil end
        self.previous_codes[p.id]=code or false
      end
    end
  end
  local current={}
  for _,row in ipairs(rows) do
    local code=row.code;if code==NULL then code=nil end
    current[row.id]=code or false
    if self.previous_codes[row.id]==nil or self.previous_codes[row.id]~=(code or false) then
      local event=canon.object({time=now,profile=row.id,role=row.role,code=code or 'OK',
        measurement_time=row.time==nil and NULL or row.time})
      for _,k in ipairs({'https_success','dns_ok','probe_checks'}) do if row[k]~=nil then event[k]=row[k] end end
      self.events[#self.events+1]=event
    end
  end
  self.previous_codes=current
  if self.storage_error then self.events[#self.events+1]=canon.object({time=now,code=self.storage_error}) end
  local lane_checks=canon.array({})
  do local okc,value=pcall(self.lane_checks,self,settings,rows);if okc then lane_checks=value elseif runner.log then runner.log('lane checks: '..tostring(value)) end end
  local status=canon.object({version=self.version,mode='monitor',time=now,profiles=rows,
    accounting=self.accounting:public_export(now),samples=tail(self.samples,1000),events=tail(self.events,300),
    capabilities=canon.object({native_apply=false,reason='GL.iNet worker/firewall transaction is not device-validated'}),
    scope='IPv4 router-originated HTTPS/DNS, not LAN/IPv6 validation',
    storage_error=self.storage_error==nil and NULL or self.storage_error})
  local valid_for=M.observation_valid_for(settings)
  status.observation_valid_for=valid_for
  if #lane_checks>0 then status.lane_checks=lane_checks end  -- a12-57 (W2), only with option lanes
  for _,row in ipairs(rows) do row.observation_valid_for=valid_for end
  status.uplink_observation=data.uplink_observation or canon.object({state='UNKNOWN'})
  -- WAN down versus tunnel down (wan_diag.lua): Auto reads its hold through diagnosis.diagnose
  do
    local okw,diagnosis=pcall(function()
      self.gl:configure(settings,wan_devices,rows,pair)
      return self.gl:pass(rows,pair,now,valid_for,settings,status.uplink_observation)
    end)
    if okw then status.wan_diagnosis=diagnosis;self.gl_pair=pair
    elseif runner.log then runner.log('wan diagnosis: '..tostring(diagnosis)) end
  end
  status.vendor_observation=observation
  status.package=runner.package_version and runner.package_version() or NULL
  if status.package==nil then status.package=NULL end
  self:sqm_pass(settings,measured,status)
  status.native_failover=page.native_public(native,type(settings)=='table' and settings.monitor_only==true,
    page.monitor_only_code(settings),now)
  -- a12-54 (U1): remember how long Auto took to come back after this boot (once per boot; Python: monitor_loop)
  pcall(function() return require('boot_return').note(self.io,self.runtime,self.persist,status.native_failover.state,self:uptime(),page.auto_control(self.env,runner.wall())) end)
  pcall(function() return self.booster:note_wait(settings,status.vendor_observation,pair,status.native_failover,runner.wall()) end)
  self.failure_models=failure_models
  local okb=pcall(function() return self.booster:observe(settings,measured,pair,status.native_failover.state,runner.wall(),failure_models) end)
  if okb then
    local memo=self.plan_memo
    memo.pair=pair;memo.native=status.native_failover.state;memo.rows={}
    for _,row in ipairs(rows) do memo.rows[row.id]=row end
    for _,row in ipairs(measured) do memo.measured[row.id]=row end
    local function list(values) local out=canon.array();for i,v in ipairs(values) do out[i]=v end;return out end
    status.probe_plan=canon.object({order=list(planned.order),skip=list(planned.skip),offsets=list(planned.offsets)})
  end
  -- the WAN is proven up and only the primary fails: its dense confirmation starts now (never a switch by itself)
  if okb and self.gl.hasten and is_dict(pair) and pair.source then
    pcall(function() return self.booster:suspect(settings,{canon.object({profile=pair.source,reason='wan-ok-tunnel-down',evidence=canon.object()})},
      pair,status.native_failover.state,runner.wall()) end)
  end
  if self.gl.restored then self.gl_pass_now=true end  -- the WAN came back: check both channels at once
  local okf=pcall(function() self.fast:configure(self:fast_option(),rows,pair,status.native_failover.state,
    {stall=stall.enabled(settings),veto=stall.enabled(settings,stall.VETO_OPTION),quorum=quorum.enabled(settings),
     cusum=cusum.enabled(settings),rtt=cusum.rtt_enabled(settings),plane=require('channel_model').plane_on(settings)}) end)
  if not okf then pcall(function() self.fast:close() end) end
  if self.fast_on then status.fast_detect=self.fast:public(runner.clock(),true) end
  -- The response metric is the owner's setting, published even when the booster failed: without it the page
  -- would read the three-site model and show a dash next to a measured ping.
  status.response_metric=metric
  if okb then status.probe_policy=self.booster:public(settings,runner.wall())
  else status.probe_policy=canon.object({code='PROBE-POLICY-UNAVAILABLE'}) end
  local stats=accounting.stats.public(runner,now)
  stats.storage=accounting.stats.storage(runner,self.runtime,self.persist)
  -- the owner's retention (time or size) with its size model, and the room the page warns about
  stats.retention=retention.public(settings)
  stats.capacity=retention.capacity(self.persist,runner.read_file)
  status.stats_mode=stats
  -- size mode: the two minute-row files keep to their share of the owner's budget when saved
  local budgets=retention.resolve(settings)
  self.latency.byte_budget=budgets.latency_bytes;self.ping_history.byte_budget=budgets.response_bytes
  -- HTTPS latency minute means of the Auto pair (Diagnostics only; Work mode publishes the empty view)
  if self.diagnosing then pcall(function() self.latency:observe(status,settings,canon.float(runner.wall())) end) end
  local okl,lpublic=pcall(function() return latency.technical_history_tail(self.latency:public(),runner.wall()) end)
  if okl then status.latency_history=lpublic end
  -- Diagnostics fills and saves the ping history; Work mode fills a RAM-only copy of the last day (never saved).
  if metric=='websites' then status.website_response_history=responses.website_unavailable()
  else
    if self.diagnosing then pcall(function() self.ping_history:observe(status,settings,runner.wall(),M.retention_days(settings)) end)
    else pcall(responses.work_observe,self.ping_history,status,settings,runner.wall()) end  -- RAM only, never saved
    local okh,public=pcall(function() return self.ping_history:public(runner.wall()) end)
    status.website_response_history=okh and public or responses.website_unavailable()
  end
  -- reliability.controller and the route history (agent.monitor_loop): a route change asks for an early save
  local rel=self.accounting.reliability
  local okc,active=pcall(function()
    local pair_mod=require('pair')
    return reliability.active_controller(status.native_failover,page.read_state(self.env),pair_mod.intent(self.env),runner.wall())
  end)
  rel:controller(okc and active or false,canon.float(runner.wall()),interval*3)
  local route_now=runner.wall()
  local okr,kind=pcall(reliability.observed_route,status,route_now)
  if rel.routes:observe(okr and kind or 'unknown',canon.float(route_now),interval*3) then rel.critical=true end
  -- the network journal (this monitor is its single writer) and the advisor's status field (advisor.monitor_part)
  -- R7: the history is read first, so the journal can tell the owner's switches from Auto's (netjournal.owner_time)
  local native_history=page.native_history(self.env,M.retention_days(settings),runner.wall())
  local okw,owner=pcall(function() return require('netjournal').owner_time(type(native_history)=='table' and native_history~=NULL and native_history.events or nil) end)
  local oka,advice=pcall(self.network_advisor,self,pass_samples,pair,okr and kind or 'unknown',status.native_failover.state,settings,route_now,okw and owner or nil)
  status.network_advisor=oka and advice or canon.object({code='ADVISOR-UNAVAILABLE'})
  status.accounting.reliability=rel:public()
  status.native_history=native_history
  status.stats_reset=self:read_json(self.runtime..'/stats-reset-result.json',NULL)
  status.writer_alarm=self:writer_alarm()  -- R3 (agent.py the same)
  status.auto_control=page.auto_control(self.env,runner.wall())
  local readiness=self:system_readiness(settings)
  if readiness then status.system_readiness=readiness end
  status.lua_backend=self:backend_record()
  do local okf,nf=pcall(self.net_freeze_step,self,settings);if okf and nf then status.net_freeze=nf end end  -- a12-65 F7 (default off)
  do local okc,nc=pcall(self.net_canary_step,self,settings,status.net_freeze);if okc and nc then status.net_canary=nc end end  -- a12-70 A70-HANG A
  status.wan_devices=wan_devices
  status.speed_tests=self:speed_tests()
  status.telegram=self:telegram_field(settings,status)
  local okpick,picked=pcall(self.server_pick_field,self,settings,rows,status)
  status.server_pick=okpick and picked or NULL
  -- a12-66 (owner 21.11.2026, server_health.lua; agent.py: the same): dead servers of every channel with the evidence and the
  -- replacement advice; the current server of a channel whose check passed is stamped «works» (at most every 6 h per server)
  pcall(function()
    local H=require('server_health')
    local io_={runtime=self.runtime,persist=self.persist,read=function(path) return runner.read_file(path) end,
      write=function(path,text) runner.write_atomic(path,text);return true end}
    local now=runner.wall()
    H.remember_k(io_,settings.dead_server_after,settings.server_auth_fails)  -- Nano d2 D4: written only when the setting changes; a12-70: + AUTH_FAILED threshold
    if status.server_pick~=NULL then H.monitor_ok(io_,status.server_pick,rows,now) end
    status.server_health=H.view(H.read(io_),status.server_pick~=NULL and status.server_pick or nil,now,settings.dead_server_after,H.allow_other_of(settings.lanes_config))
  end)
  -- a12-70/-71 «Внешние причины» (ext_detect.lua; agent.py: ext_detect.agent_pass): the slider provider_check, the button request,
  -- the scheduled one-shot check in a child process, the passive watch on «∞»; only reports. One fixed-size state (self.ext_state).
  do
    local okx,view,diag=pcall(function() return require('ext_detect').monitor_pass(self,settings,status,runner.wall()) end)
    status.external_causes=okx and view or NULL;status.provider_diagnosis=okx and diag or NULL
  end
  -- Lanes, mode 1 step 1 (lanes.lua; Python: agent.py): only watch, from the readings this pass already has
  local oklanes,lanes=pcall(function() return require('lanes').view(status.server_pick,settings,status,runner.wall()) end)
  status.lanes=(oklanes and lanes) or NULL
  if self.plain_lanes~=nil then status.plain_lanes=self.plain_lanes end  -- R31, plain OpenWrt only
  -- a12-65 F1 (lane_identity.lua; Python: agent.py): a chosen lane that GL renumbered is re-bound by its rule (owner setting
  -- lanes_rebind, on by default; uci lanes_auto / lanes_character / lane_<id> rewritten through a private change directory), else
  -- LANE-AUTO-NOT-FOUND; both reach the log, the page journal and Telegram as lane audit findings below. Never silent.
  local identity_findings=nil
  if oklanes and type(lanes)=='table' and lanes~=NULL and settings.lanes==true then
    pcall(function() identity_findings=self:lane_identity_pass(lanes,settings) end)
  end
  -- a12-19 (owner 12.11.2026): the wizard's lane name everywhere a lane is named (lane_free.name_purposes)
  if oklanes and type(lanes)=='table' and lanes~=NULL then pcall(function() require('lane_free').name_purposes(lanes,settings) end) end
  -- a12-18 part A (lane_audit.lua; Python: agent.py): completeness findings (red / yellow) with the countries of
  -- server_place; a new finding goes ONCE to the system log and the page journal (status.events); the wizard invitation
  if oklanes and type(lanes)=='table' and lanes~=NULL then
    pcall(function()
      local la=require('lane_audit')
      lanes.audit=la.audit(lanes,la.places_of(lanes))
      for _,f in ipairs(identity_findings or {}) do lanes.audit[#lanes.audit+1]=f end  -- a12-65 F1
      lanes.invite=la.invite(lanes)
      local path=self.runtime..'/'..la.SEEN
      local seen=self:read_json(path,NULL)
      local new,keys=la.news(lanes.audit,seen~=NULL and seen or nil)
      if canon.encode(keys)~=(seen~=NULL and select(2,pcall(canon.encode,seen)) or '') then pcall(runner.write_ram or runner.write_atomic,path,canon.encode(keys)) end
      for _,f in ipairs(new) do if runner.log then pcall(runner.log,la.log_line(f)) end end
      for _,e in ipairs(la.events(new,runner.wall())) do self.events[#self.events+1]=e;status.events[#status.events+1]=e end
    end)
  end
  -- step 3 (lane_dispatch.lua; Python: agent.py): the shared dispatcher for the ONE chosen extra lane; with option lanes
  -- off it only answers 'off' and touches nothing. Step 3b: the lane journal (flash) gives the mutex, the lane applies of
  -- the shared budget and the carrying protocol; an executable decision is handed to the Auto supervisor (lane_apply.
  -- REQUEST, RAM), which applies it inside its lock with the pair session re-bound (pair.lane_start)
  if oklanes and type(lanes)=='table' and lanes~=NULL then
    pcall(function()
      local ld=require('lane_dispatch')
      local busy=false
      -- a12-65: the dead-server repair needs the dispatcher with an empty lanes_auto too (option lane_server_repair, absent = on)
      if settings.lanes==true and ((type(settings.lanes_auto)=='string' and settings.lanes_auto~='') or ld.repair_on(settings)) then
        local sp=require('server_pick')
        local la=require('lane_apply')
        local io_=sp.router_io(self.runtime)
        -- step 4: every lane of lanes_auto (decide_all: one apply at a time by character priority)
        local jok,rec=pcall(function() return canon.decode(io_.read(self.persist..'/'..la.JOURNAL) or 'null') end)
        if not jok or not canon.is_object(rec) then rec=nil end
        local now=runner.wall()
        local ctx=ld.context(status,false)
        for k,v in pairs(la.journal_context(rec,nil,now)) do ctx[k]=v end
        -- a12-65: what the repair needs from the server block and the server change memory (measured_at, limit, rejected, exhausted)
        local sok,spstate=pcall(function() return canon.decode(io_.read(self.runtime..'/'..sp.STATE) or '{}') end)
        ctx.repair=ld.repair_context(status.server_pick~=NULL and status.server_pick or nil,sok and spstate or nil,now)
        local contexts={}
        local ids={};local listed={}
        for _,lid in ipairs(ld.chosen(settings)) do ids[#ids+1]=lid;listed[lid]=true end
        if ld.repair_on(settings) then
          for _,l in ipairs(lanes.lanes) do
            local lid=type(l.lane_id)=='number' and string.format('%d',l.lane_id) or nil
            if lid and l.standard~=true and not listed[lid] then ids[#ids+1]=lid;listed[lid]=true end
          end
        end
        for _,lid in ipairs(ids) do
          local lane_busy=false
          for _,l in ipairs(lanes.lanes) do
            if tostring(l.lane_id)==lid then
              for _,p in ipairs(l.protocols) do if sp.vendor_busy(p.tunnel_id,io_) then lane_busy=true end end
            end
          end
          local own=la.journal_context(rec,tonumber(lid),now)
          contexts[lid]={vendor_busy=lane_busy,lane_carrying=own.lane_carrying,lane_retry_after=own.lane_retry_after}
        end
        local dispatch
        dispatch,self.lane_memory=ld.decide_all(lanes,settings,ctx,now,self.lane_memory,contexts)
        lanes.dispatch=dispatch.primary;lanes.dispatches=dispatch.decisions
        -- a12-71: SERVER-DEAD-NO-ALTERNATIVE reaches the log once per lane episode (it was only in the decision)
        pcall(function()  -- the log line never disturbs the dispatch that follows
          local nl_lines,nl_seen=ld.no_live_lines(dispatch.decisions,self.lane_no_live)
          self.lane_no_live=nl_seen
          for _,line in ipairs(nl_lines) do if runner.log then pcall(runner.log,line) end end
        end)
        if dispatch.borrow~=nil then lanes.borrow=dispatch.borrow end  -- a12-19: free route level 2, decision only
        if rec~=nil then
          lanes.apply=canon.object({phase=rec.phase or NULL,kind=rec.kind or NULL,lane_id=rec.lane_id or NULL,time=rec.time or NULL,note=rec.note or NULL,retry_after=rec.retry_after or NULL,
            country_change=rec.country_change or NULL,server_line=rec.server_line or NULL,check=rec.check or NULL,purpose=rec.purpose or NULL,
            code=rec.code or NULL})  -- a12-65: the repair outcome code (LANE-SERVER-REPAIR / -FAILED / WG-SERVER-NO-HANDSHAKE)
        end
        local row=la.request(lanes.dispatch,runner.wall())
        if row~=nil then io_.write(self.runtime..'/'..la.REQUEST,canon.encode(row)) end
      else
        self.lane_no_live=nil  -- the dispatcher of the repair did not run: the next episode logs again
        lanes.dispatch,self.lane_memory=ld.decide(lanes,settings,ld.context(status,busy),runner.wall(),self.lane_memory)
      end
    end)
  end
  local okkeys,keys=pcall(self.server_key_field,self,rows,status)
  status.server_keys=okkeys and keys or NULL
  if self.loop_summary then status.monitor_loop=self.loop_summary() end  -- only after an error (loop_guard.lua)
  local status_text=canon.encode(status)
  runner.write_atomic(self.runtime..'/status.json',status_text)
  self.status=status;self.published_at=runner.clock()
  -- L1: a failed sample of an Auto channel wakes the supervisor's nap (only a hint, see probe_policy.wake_row)
  pcall(function()
    local wake=policy.wake_row(settings,measured,pair,runner.wall())
    if wake then (runner.write_ram or runner.write_atomic)(self.runtime..'/'..require('channel_model').WAKE_NAME,canon.encode(wake)) end
  end)
  -- hv-core (Lua plan item 8): the Auto supervisor in this process takes this pass from memory, not from the file
  if self.on_status then pcall(self.on_status,status,status_text) end
  local since_save=runner.clock()-self.last_save
  local due
  -- Work mode: the accounting reaches flash once a day (and at shutdown); Diagnostics: every checkpoint interval
  -- and, after an outage edge or a route change, at most once a minute (agent.CRITICAL_SAVE_SPACING).
  if self.diagnosing then
    due=(rel.critical and since_save>=M.CRITICAL_SAVE_SPACING) or since_save>=(clamp_int(settings.checkpoint,60,86400) or 900)
  else due=since_save>=accounting.WORK_CHECKPOINT_SECONDS end
  if due then
    local saved=pcall(function() self:checkpoint() end)
    if saved then self.storage_error=nil;self.last_save=runner.clock();rel.critical=false else self.storage_error='STORAGE-001' end
  end
  self.events=tail(self.events,1000)
end

-- a12-65 F7 (net_freeze.lua; Python: agent.net_freeze_step): the owner option net_freeze_reboot (DEFAULT OFF). Off and nothing
-- remembered: nothing is read or written. On: kernel.hung_task_panic / hung_task_timeout_secs set once per change (the values found
-- before kept in RAM: runtime/net-freeze-saved.json); turned off: those values written back. -> status.net_freeze or nil
M.NET_FREEZE_SAVED='net-freeze-saved.json'
function Monitor:net_freeze_step(settings)
  local nf=require('net_freeze')
  local runner=self.runner
  local enabled=settings.net_freeze_reboot==true
  local path=self.runtime..'/'..M.NET_FREEZE_SAVED
  if self.net_freeze_saved==nil then
    local s=self:read_json(path,NULL)
    self.net_freeze_saved=(type(s)=='table' and s~=NULL) and s or false
  end
  local saved=self.net_freeze_saved or nil
  if not enabled and saved==nil then self.net_freeze_status=nil;return nil end
  if self.net_freeze_status and self.net_freeze_enabled==enabled then return self.net_freeze_status end
  local function read(file) local f=io.open(file,'rb');if not f then return nil end;local t=f:read(32);f:close();return t end
  local current={};for _,k in ipairs(nf.KEYS) do current[k]=read(nf.FILES[k]) end
  local plan=nf.plan(enabled,current,saved)
  local save_failed=false
  if plan.saved~=NULL then  -- the originals are kept BEFORE the first write (a crash mid-way still knows them)
    local okw=pcall(runner.write_ram or runner.write_atomic,path,canon.encode(plan.saved));self.net_freeze_saved=plan.saved
    save_failed=not okw
  end
  -- a12-66 (Nano -65 p4 X1; Python: agent.net_freeze_step): originals that could not be kept are never overwritten - a monitor
  -- restart would read the armed values as "the originals". No /proc write, the status is not cached, the next pass tries again.
  local failed=save_failed and #plan.writes>0
  -- Nano round 2 X2: the first failed write stops; what was written is put back (the values found) and the status is not cached,
  -- so the next pass tries again (only /proc writes, no flash)
  local function put(k,v) local f=io.open(nf.FILES[k],'wb');if not f then return false end;local ok=f:write(v..'\n');local c=f:close();return ok~=nil and c~=nil and c~=false end
  local done={}
  for _,w in ipairs(failed and {} or plan.writes) do
    if not put(w[1],w[2]) then failed=true;break end
    done[#done+1]=w[1]
  end
  if failed then for i=#done,1,-1 do local k=done[i];if current[k] then pcall(put,k,(string.match(current[k],'^%s*([0-9]+)') or current[k])) end end end
  if plan.saved==NULL and not failed then os.remove(path);self.net_freeze_saved=false end  -- forgotten only after the restore worked
  local status=plan.status
  if failed then status.write_failed=true end
  local tell=not (failed and self.net_freeze_failed)  -- a repeated failure is logged once
  self.net_freeze_failed=failed
  if tell and runner.log and (#plan.writes>0 or status.code~=NULL) then
    pcall(runner.log,'NET-FREEZE: option '..(enabled and 'on' or 'off')..' code '..tostring(status.code==NULL and 'none' or status.code)
      ..' writes '..tostring(#plan.writes)..(failed and (save_failed and ' SAVE-FAILED' or ' WRITE-FAILED') or ''))
  end
  self.net_freeze_enabled=enabled;self.net_freeze_status=(not failed) and status or nil
  if not enabled then return nil end
  return status
end

-- a12-70 A70-HANG A (net_canary.lua; Python: agent.net_canary_step): with the owner option net_freeze_reboot ON on a kernel without
-- hung_task_panic (net_freeze NET-FREEZE-UNSUPPORTED, the MT3000), the events-workqueue canary: a short backgrounded child writes
-- /proc/sys/vm/stat_refresh every net_canary.EVERY s; one stuck for net_canary.STUCK s (H1, mtkhnat on the events queue) writes the
-- record on flash, one durable line with the code and reboots (sysrq s, b). After the boot the record is named once
-- (NET-FREEZE-CANARY-REBOOTED). Option off: nothing is spawned or written. Never raises (the caller pcalls). -> status.net_canary or nil
-- io (tests): self.net_canary_io = {read=,write=,spawn=,exists=,uptime=,wall=,log=,boot=,txprobe=}
function M.canary_io(self)
  if self.net_canary_io then return self.net_canary_io end
  local runner=self.runner
  local function read(path,limit) local f=io.open(path,'rb');if not f then return nil end;local t=f:read(limit or 4096);f:close();return t end
  return {
    read=read,
    write=function(path,text) return pcall(runner.write_atomic,path,text) end,
    exists=function(path) local f=io.open(path,'rb');if f then f:close();return true end;return false end,
    spawn=function(script) return os.execute('( '..script..' ) >/dev/null 2>&1 &') end,
    uptime=function() local t=read('/proc/uptime',64);return tonumber(string.match(t or '','^(%S+)')) end,
    wall=function() return runner.wall() end,
    log=function(line) pcall(require('durable').log,line) end,
    boot=function() local t=string.match(read('/proc/sys/kernel/random/boot_id',128) or '','^%s*(%S+)');return t and string.sub(t,1,64) or nil end,
    -- a12-71 KMEM: the kernel memory pressure readings (MemAvailable, SUnreclaim, the 1 minute load), plain file reads
    kmem=function()
      local nc=require('net_canary')
      local ma,su=nc.parse_meminfo(read('/proc/meminfo',8192))
      return {ma_kb=ma,su_kb=su,load=nc.parse_loadavg(read('/proc/loadavg',128))}
    end,
    board=function() return read(require('net_canary').BOARD_FILE,128) end,  -- a12-71 OPA-2b: the TX watch is only for the board it was seen on
    -- a12-70 NETWD: the cheap readings of the TX-hang watch (Python: agent._txhang_probe); the kernel log only while the WAN link is up
    txprobe=function()
      local nc=require('net_canary')
      local function int(t) local d=string.match(t or '','^%s*(%d+)%s*$');return d and tonumber(d) or nil end
      local out={carrier=string.match(read('/sys/class/net/'..nc.TX_IFACE..'/carrier',16) or '','^%s*1')~=nil,
        route=nc.has_default_route(read('/proc/net/route',65536)),clients=nc.lan_clients(read('/proc/net/arp',65536)),
        tx=int(read('/sys/class/net/'..nc.TX_IFACE..'/statistics/tx_packets',32)),ct=int(read('/proc/sys/net/netfilter/nf_conntrack_count',32))}
      if out.carrier and out.route then
        -- a12-71 OPA-2c / Nano X3: through monitor_io's RAM-file command (no pipe read in the uloop daemon: SIGCHLD cuts a pipe read short
        -- and that would look like an empty log, baseline 0). A command that failed is nil = unknown, never an empty log.
        if runner.command_rc then
          local rc,text=runner.command_rc('kernel_tx_timeouts')
          if rc==0 and type(text)=='string' then out.kmsg=string.sub(text,-8192) end
        end
      end
      return out
    end}
end
-- a12-70 NETWD (net_canary.decide_tx; Python: agent.net_txhang_step): the MediaTek TX-hang watch of the owner option net_freeze_reboot
-- (DEFAULT OFF). A new kernel line «ethN: transmit timed out», or eth0 TX + conntrack frozen FROZEN s with the WAN up and LAN clients
-- present: flash record, one line, evidence + reboot -f (sysrq b after REBOOT_WAIT s). -> status part or nil
local function finite_or_null(x) if type(x)=='number' and x==x and x~=math.huge and x~=-math.huge then return canon.float(x) end;return NULL end
-- a12-71 OP-M1: -> true only when the record is on flash (written and read back). The record is the ONLY memory of the boot-loop guard:
-- a reboot without it would leave the guard open for the next boot, so the callers do not reboot when this says false.
local function record_reboot(io_,path,row,kind,now,extra)
  local nc=require('net_canary')
  local hist={}
  for _,e in ipairs(nc.remember(row,now)) do
    hist[#hist+1]=canon.object({wall=canon.float(e.wall or 0),uptime=finite_or_null(e.uptime),boot=e.boot or NULL})
  end
  local data={time=canon.float(now.wall or 0),uptime=canon.float(now.uptime or 0),boot=now.boot or NULL,kind=kind,told=false,history=canon.array(hist)}
  for k,v in pairs(extra) do data[k]=v end
  local text=canon.encode(canon.object(data))
  local ok=io_.write(path,text)
  if ok~=true then return false end
  local back=io_.read(path)
  return back==text
end
-- a12-71 OP-M1: the refusal is named once per kind until a write works again (every pass would repeat the line)
local function record_failed(self,io_,kind,path,why)
  local nc=require('net_canary')
  self.net_record_failed=self.net_record_failed or {}
  if not self.net_record_failed[kind] then
    self.net_record_failed[kind]=true
    io_.log(string.format('%s: %s, but the record of the reboot could not be written to %s (flash full or read-only): no reboot - without the record the boot loop guard would not know about it (the hardware watchdog or the power decides)',
      nc.RECORD_FAILED,why,path))
  end
end
function Monitor:net_txhang_step(io_,enabled,record_path,row,now,confirm,frozen_s)
  local nc=require('net_canary')
  if not enabled then self.net_txhang_mem=nil;self.net_txhang_kmsg=nil;return nil end
  -- a12-71 OPA-2b: the board decides whether the eth0 counters mean the WAN path; an unreadable board is not cached (read again next pass)
  local supported=true
  if io_.board then
    if self.net_txhang_board==nil then
      local text=io_.board()
      if text~=nil then self.net_txhang_board=nc.tx_supported(text) end
      supported=nc.tx_supported(text)
    else supported=self.net_txhang_board end
  end
  if not supported then
    self.net_txhang_mem=nil;self.net_txhang_kmsg=nil
    if not self.net_txhang_nodev then
      self.net_txhang_nodev=true
      io_.log(string.format('%s: the TX hang watch (kernel line / eth0 TX counters) is off on this board: eth0 is not the WAN path here (DSA master of the LAN ports) or the board is unknown; the option net_freeze_reboot keeps only the checks that fit (hung-task / canary)',nc.NOT_FOR_DEVICE))
    end
    return canon.object({action='unsupported',reason=NULL,frozen=NULL,code=nc.NOT_FOR_DEVICE,pending=false})
  end
  local probe=io_.txprobe and io_.txprobe() or {}
  local hit=nil
  if probe.kmsg~=nil then hit,self.net_txhang_kmsg=nc.parse_tx_timeout(probe.kmsg,self.net_txhang_kmsg) end
  local held=nc.guard_held({history=nc.history(row),uptime=now.uptime,wall=now.wall,boot=now.boot})
  local d,mem=nc.decide_tx({enabled=true,tx_supported=true,uptime=now.uptime,carrier=probe.carrier,route=probe.route,clients=probe.clients,tx=probe.tx,ct=probe.ct,
    kmsg=hit,held=held,confirm=confirm,frozen_s=frozen_s},self.net_txhang_mem)
  self.net_txhang_mem=mem
  local why
  if d.reason=='kmsg' then why=string.format('the kernel logged "%s: transmit timed out" again and again while eth0 TX packets did not grow',hit)
  else why=string.format('%s TX packets and the conntrack count did not change for %d s with the WAN link up after the path was alive',nc.TX_IFACE,math.floor(canon.number(d.frozen) or 0)) end
  if d.action=='reboot' then
    if not record_reboot(io_,record_path,row,'txhang',now,{reason=d.reason,iface=hit or NULL,frozen=finite_or_null(d.frozen)}) then
      record_failed(self,io_,'txhang',record_path,why)
      return canon.object({action='record-failed',reason=d.reason,frozen=finite_or_null(d.frozen),code=nc.RECORD_FAILED,pending=false})
    end
    self.net_record_failed=nil
    io_.log(string.format('%s: %s (MediaTek frame engine TX hang, the network path is dead): evidence to %s, the router reboots now (option net_freeze_reboot)',
      nc.TXHANG,why,self.persist..'/'..nc.TXHANG_DIR))
    io_.spawn(nc.txhang_script(self.persist..'/'..nc.TXHANG_DIR))
  elseif d.action=='held' and not self.net_txhang_held then
    self.net_txhang_held=true
    io_.log(string.format('%s: %s, but the watch rebooted the router less than %d s ago or %d times within an hour: no reboot now (boot loop guard); the hardware watchdog or the power decides',
      nc.HELD,why,nc.LOOP_GUARD,nc.MAX_PER_HOUR))
  end
  return canon.object({action=d.action,reason=d.reason,frozen=finite_or_null(d.frozen),code=d.code,pending=d.pending==true})
end
-- a12-71 KMEM (net_canary.decide_kmem; Python: agent.net_kmem_step): the kernel memory pressure hang of 22.11 20:37 (GL MediaTek WiFi driver
-- fails, the unreclaimable slab grows ~1 MB/s, OOM, load 44; conntrack alive, no TX timeout line). Same option net_freeze_reboot, own switch
-- net_freeze_kmem (default on), thresholds net_freeze_kmem_*. -> status part or nil
function Monitor:net_kmem_step(io_,enabled,record_path,row,now,settings)
  local nc=require('net_canary')
  if not enabled or settings.net_freeze_kmem==false or not io_.kmem then self.net_kmem_mem=nil;return nil end
  local p=io_.kmem() or {}
  local held=nc.guard_held({history=nc.history(row),uptime=now.uptime,wall=now.wall,boot=now.boot,loop_guard=nc.KMEM_LOOP_GUARD,max_per_hour=nc.KMEM_MAX_PER_HOUR})
  -- a12-72: after a monitor respawn (OOM kill, self-restart) the episode goes on from the RAM file, a stale one (over 120 s) is ignored
  if self.net_kmem_mem==nil and io_.read then
    local okr,text=pcall(io_.read,nc.KMEM_EPISODE_FILE)
    if okr then self.net_kmem_mem=nc.episode_decode(text,now.uptime) end
  end
  local prev=self.net_kmem_mem
  local d,mem=nc.decide_kmem({enabled=true,uptime=now.uptime,ma_kb=p.ma_kb,load=p.load,su_kb=p.su_kb,held=held,opts=settings},prev)
  self.net_kmem_mem=mem
  if type(now.uptime)~='number' then  -- Nano D3 / 72d D2: an unreadable uptime pass must not wipe a running episode, and nothing below can use it
    self.net_kmem_mem=prev;return canon.object({action='watch',reason=NULL,code=NULL})
  end
  if io_.write then pcall(io_.write,nc.KMEM_EPISODE_FILE,nc.episode_encode(mem)) end
  local o=nc.kmem_opts(settings)
  local why=string.format('kernel memory pressure for %d s: MemAvailable %s MB (below %d MB), load %s (the 1 minute load, limit %d), SUnreclaim %s MB, reason %s',
    math.floor(now.uptime-(canon.number(d.since) or now.uptime)),p.ma_kb and string.format('%d',math.floor(p.ma_kb/1024)) or '?',o.ma_mb,
    p.load and string.format('%.1f',p.load) or '?',o.load,p.su_kb and string.format('%d',math.floor(p.su_kb/1024)) or '?',tostring(d.reason))
  if d.action=='reboot' then
    if not record_reboot(io_,record_path,row,'kmem',now,{reason=d.reason,ma_kb=p.ma_kb or NULL,su_kb=p.su_kb or NULL,load=finite_or_null(p.load)}) then
      record_failed(self,io_,'kmem',record_path,why)
      return canon.object({action='record-failed',reason=d.reason,code=nc.RECORD_FAILED})
    end
    self.net_record_failed=nil
    io_.log(string.format('%s: %s (the kernel / the GL MediaTek driver, not the product; conntrack alive): evidence to %s, the router reboots now (option net_freeze_reboot)',
      nc.KMEM,why,self.persist..'/'..nc.KMEM_DIR))
    io_.spawn(nc.txhang_script(self.persist..'/'..nc.KMEM_DIR))
  elseif d.action=='held' and not self.net_kmem_held then
    self.net_kmem_held=true
    io_.log(string.format('%s: %s, but the watch rebooted the router less than %d s ago or %d times within an hour: no reboot now (boot loop guard); the hardware watchdog or the power decides',
      nc.HELD,why,nc.KMEM_LOOP_GUARD,nc.KMEM_MAX_PER_HOUR))
  end
  return canon.object({action=d.action,reason=d.reason,code=d.code})
end
function Monitor:net_canary_step(settings,freeze)
  local nc=require('net_canary')
  local io_=M.canary_io(self)
  local enabled=settings.net_freeze_reboot==true
  local record_path=self.persist..'/'..nc.RECORD
  -- after a boot: the canary's own reboot is named once (the record stays for the loop guard)
  if self.net_canary_told==nil then
    self.net_canary_told=true
    local text=io_.read(record_path)
    local ok,row=pcall(canon.decode,text or '')
    if ok and canon.is_object(row) and row.told~=true then
      if row.kind=='kmem' then
        io_.log(string.format('%s: the router was rebooted by the network freeze watch: kernel memory pressure (the GL MediaTek driver / the kernel, not the product; %s); evidence %s',
          nc.KMEM,tostring(row.reason),self.persist..'/'..nc.KMEM_DIR))
      elseif row.kind=='txhang' then
        io_.log(string.format('%s: the router was rebooted by the network freeze watch: MediaTek frame engine TX hang (%s); evidence %s',
          nc.TXHANG,row.reason=='kmsg' and 'kernel line' or 'TX and conntrack frozen',self.persist..'/'..nc.TXHANG_DIR))
      else
        io_.log(string.format('%s: the router was rebooted by the network freeze canary: the events queue was stuck %d s (H1, mtkhnat); evidence %s',
          nc.REBOOTED,math.floor(canon.number(row.stuck) or 0),record_path))
      end
      row.told=true;io_.write(record_path,canon.encode(row))
    end
  end
  -- a12-72: the independent ash guard (homensai-vpn-kmemwatch) rebooted the router before this boot: its record on flash is named once
  if self.net_kmem_ash_told==nil then
    self.net_kmem_ash_told=true
    local apath=self.persist..'/'..nc.KMEM_ASH_RECORD
    local text=io_.read(apath)
    if type(text)=='string' and string.find(text,'^KMEM%-ASH ') then
      io_.log(string.format('%s: the router was rebooted by the independent memory guard (homensai-vpn-kmemwatch; the kernel / the GL MediaTek driver, not the product): %s; evidence folder net-kmem-ash-evidence (in %s or /overlay/hv-persist)',
        nc.KMEM_ASH,(string.gsub(string.sub(text,1,300),'%s+',' ')),self.persist))
      io_.write(apath,'TOLD '..string.sub(text,1,300))
    end
  end
  if not enabled then self.net_canary_status=nil;self.net_kmem_mem=nil;self:net_txhang_step(io_,false);return nil end  -- Nano D6: like Python (net_kmem_step(False) drops the episode)
  local row=nil
  do local ok,r=pcall(canon.decode,io_.read(record_path) or '');if ok and canon.is_object(r) then row=r end end
  local now={wall=io_.wall(),uptime=io_.uptime(),boot=io_.boot and io_.boot() or nil}
  local tx=self:net_txhang_step(io_,true,record_path,row,now,nc.confirm_s(settings.net_freeze_confirm_s),nc.frozen_s(settings.net_freeze_frozen_s))
  if tx and tx.action=='reboot' then return canon.object({armed=true,code=nc.TXHANG,action='reboot',stuck=NULL,tx=tx,kmem=NULL}) end
  local km=self:net_kmem_step(io_,true,record_path,row,now,settings)
  if km and km.action=='reboot' then return canon.object({armed=true,code=nc.KMEM,action='reboot',stuck=NULL,tx=tx or NULL,kmem=km}) end
  local hung_task=not (canon.is_object(freeze) and freeze.code==require('net_freeze').UNSUPPORTED)
  if hung_task then  -- the kernel's own hung-task reboot is armed (or the option is still being applied): only the TX-hang watch
    return tx and canon.object({armed=true,code=nc.ARMED,action='tx-only',stuck=NULL,tx=tx,kmem=km or NULL}) or nil
  end
  local start_path,done_path,pid_path=self.runtime..'/'..nc.START,self.runtime..'/'..nc.DONE,self.runtime..'/'..nc.PID
  local pid=nc.parse_pid(io_.read(pid_path))
  local alive=nil  -- a12-70 NANO-A: a killed child (process gone) is lost, not stuck
  if pid then alive=io_.exists('/proc/'..string.format('%d',pid)..'/stat') end
  local d=nc.decide({enabled=true,supported=io_.exists(nc.TRIGGER),uptime=now.uptime,started=nc.parse_stamp(io_.read(start_path)),
    done=nc.parse_stamp(io_.read(done_path)),alive=alive,history=nc.history(row),wall=now.wall,boot=now.boot})
  if d.action=='spawn' then
    io_.spawn(nc.child_script(start_path,done_path,pid_path))
  elseif d.action=='reboot' then
    local stuck=math.floor(d.stuck)
    if record_reboot(io_,record_path,row,'canary',now,{stuck=stuck}) then
      self.net_record_failed=nil
      io_.log(string.format('%s: the events queue did not run for %d s (stat_refresh canary stuck; H1, mtkhnat): the router reboots now to end the network freeze (option net_freeze_reboot)',
        nc.REBOOT,stuck))
      io_.spawn(nc.REBOOT_SCRIPT)
    else  -- a12-71 OP-M1: no record, no reboot
      record_failed(self,io_,'canary',record_path,string.format('the events queue did not run for %d s',stuck))
      d={action='record-failed',stuck=d.stuck,code=nc.RECORD_FAILED}
    end
  elseif d.action=='held' and not self.net_canary_held then
    self.net_canary_held=true
    io_.log(string.format('%s: the events queue is stuck %d s but the canary rebooted less than %d s ago: no second reboot (boot loop guard); the hardware watchdog or the power decides',
      nc.HELD,math.floor(d.stuck),nc.LOOP_GUARD))
  end
  local armed=d.action~='unsupported'
  local status=canon.object({armed=armed,code=d.action=='record-failed' and nc.RECORD_FAILED or (armed and nc.ARMED or require('net_freeze').UNSUPPORTED),action=d.action,stuck=d.stuck,tx=tx or NULL,kmem=km or NULL})
  if self.net_canary_status==nil or self.net_canary_status.armed~=armed then
    io_.log('NET-FREEZE: canary '..(armed and ('armed ('..nc.ARMED..', every '..nc.EVERY..' s, stuck '..nc.STUCK..' s)') or 'unsupported: no '..nc.TRIGGER))
  end
  self.net_canary_status=status
  return status
end

-- a12-65 F1 (lane_identity.lua; Python: agent.lane_identity_pass): the identities of the chosen lanes (flash, written only when they
-- change), the re-binding of a renumbered lane (uci through the private change directory runtime/lane-rebind: never another
-- writer's staged changes; a failed step reverts the private delta and the lane stays NOT-FOUND), status.lanes.identity.
-- -> the lane audit findings of lane_identity (NOT-FOUND / REMAPPED). Settings of this pass are updated in place after a commit.
function Monitor:lane_identity_pass(lanes,settings)
  local runner=self.runner
  local li=require('lane_identity')
  local path=self.persist..'/'..li.FILE
  local memory=self.lane_identity_memory
  if memory==nil then
    local m=self:read_json(path,NULL)
    memory=(m~=NULL and type(m)=='table') and m or canon.object({})
  end
  local now=runner.wall()
  local plan=li.resolve(lanes,settings,memory,now)
  local applied={}
  if #plan.remaps>0 and runner.exec then
    local delta=self.runtime..'/'..li.DELTA
    local function write()
      local rc=runner.exec({'mkdir','-p',delta},{timeout=5})
      if rc~=0 then error('mkdir') end
      os.remove(delta..'/homensai_vpn')  -- a stale private delta of an earlier failed try is never committed
      -- Nano round 2 X1: an owner save that ended after this pass read the settings is never overwritten - the words are read
      -- again under the lock; changed = defer (the next pass plans from the new settings)
      for _,key in ipairs({'lanes_auto','lanes_character'}) do
        local rc,out=runner.exec({'uci','-q','-t',delta,'get','homensai_vpn.main.'..key},{timeout=5})
        local now_value=(rc==0 and type(out)=='string') and string.match(out,'^%s*(.-)%s*$') or ''
        local seen=type(settings[key])=='string' and settings[key] or ''
        if now_value~=seen then error('LANE-REBIND-STALE',0) end
      end
      for _,argv in ipairs(li.uci_steps(plan,settings,delta)) do
        local code=runner.exec(argv,{timeout=10})
        if code~=0 then error('uci '..tostring(argv[5])) end
      end
    end
    -- Nano X1 (a12-65 review): the commit runs under the control lock the settings writer holds (setup.lua save, non-blocking
    -- here): a busy lock defers the remap to the next pass (no NOT-FOUND for it), never a lost owner save
    local ok,locked,err=true,true,nil
    if runner.try_lock then
      local lok,got,werr=pcall(runner.try_lock,self.runtime,function() local w,e=pcall(write);if not w then error(e,0) end;return true end)
      if not lok then ok=false;err=got elseif got==false then locked=false else ok=werr==true or werr==nil end
    else ok,err=pcall(write) end
    if not ok and err=='LANE-REBIND-STALE' then locked=false end  -- the settings changed meanwhile: defer, nothing written
    if not locked then
      plan.deferred=canon.array({});for _,r in ipairs(plan.remaps) do plan.deferred[#plan.deferred+1]=r.from end
      plan.remaps=canon.array({})
    elseif ok then
      li.apply(settings,plan)
      for _,r in ipairs(plan.remaps) do
        applied[#applied+1]=r
        if runner.log then pcall(runner.log,li.log_line(r)) end
      end
    else
      pcall(runner.exec,{'uci','-q','-t',delta,'revert','homensai_vpn'},{timeout=5})
      for _,r in ipairs(plan.remaps) do plan.missing[#plan.missing+1]=r.from end
      plan.remaps=canon.array({})
      if runner.log then pcall(runner.log,li.REMAPPED..': uci write failed, the lane stays '..li.NOT_FOUND) end
    end
  end
  local kept=li.remember(memory,lanes,settings,now,applied)
  local old_text=select(2,pcall(canon.encode,memory))
  local new_text=canon.encode(kept)
  if new_text~=old_text then pcall(runner.write_atomic,path,new_text) end
  self.lane_identity_memory=kept
  lanes.identity=li.public(plan)
  return li.findings(plan,kept,settings,now)
end

-- Network journal + advisor (2.1.0-alpha9, docs/architecture/NETWORK-ADVISOR-2026-11-04.ru.md): the journal in RAM
-- (flash once a day), the nightly `lua advisor.lua run` under nice -n 19, the status field network_advisor.
M.ADVISOR_JOB='command -v nice >/dev/null 2>&1 && exec nice -n 19 /usr/bin/lua /usr/lib/homensai-vpn/lua/advisor.lua run; exec /usr/bin/lua /usr/lib/homensai-vpn/lua/advisor.lua run'
function Monitor:network_advisor(samples,pair,route,native_state,settings,now,owner)
  local runner=self.runner
  if not self.advisor_part then
    local job_running=false
    local io_={read=runner.read_file,write_ram=runner.write_ram or runner.write_atomic,write_flash=runner.write_atomic,
      spawn=function()
        if job_running or not runner.spawn then return false end
        job_running=true
        runner.spawn({'/bin/sh','-c',M.ADVISOR_JOB},300,function() job_running=false end)
        return true
      end}
    self.advisor_part=require('advisor').monitor_part(io_,self.runtime,self.persist,now)
  end
  local J=require('netjournal')
  return self.advisor_part:pass(samples,pair,route,native_state,settings,now,J.local_offset(now),runner.clock(),owner)
end

-- status.lua_backend: what runs in Lua, the detected router capabilities and the temporary bridges.
function Monitor:backend_record()
  local runner=self.runner
  local caps=runner.capabilities and runner.capabilities() or {}
  local record=canon.object()
  for k,v in pairs(caps) do record[k]=v end
  record.monitor='lua';record.version=self.version
  record.native=canon.array({'status','events','history','auto_live','inventory','setup_probe','setup_response','setup_stats','setup_batch',
    'pair_manual','native_start','native_stop','fault_cancel','channel_path','manual_switch_control','scan','system_readiness'})
  record.python=canon.array({'fault_start (the test itself)','other setup_*','statistics',
    'fallbacks of pair_manual/native_start/native_stop/fault_cancel'})
  record.speed_telegram=canon.array({'speed_pause','speed_start','speed_cancel','speed_live','speed_tests','speed worker','telegram reports',
    'telegram_retry','telegram_test (lua CLI)'})
  record.bridges=canon.array()
  record.bridge_fallback=canon.array({'manual_switch_control (only after a failed Lua computation; on demand, never on a timer)'})
  record.not_ported=canon.array({'failure_diagnosis','failover_plan','candidate_hierarchy','suspicion','website/compare histories'})
  return record
end

-- status.system_readiness (system_readiness.snapshot): the page's System readiness card. The dependency/board/
-- storage/preparation checks cost a few file stats and three short `uci -q get` children (the preparation), so they
-- run at most every READINESS_REFRESH seconds; between refreshes every pass publishes the same record with its own
-- time (the page shows its age). The board answer of ubus is read once per process (readiness.lua memo).
M.READINESS_REFRESH=30
function Monitor:system_readiness(settings)
  local runner=self.runner
  local now=runner.clock()
  if self.readiness_value and self.readiness_at and now>=self.readiness_at and now-self.readiness_at<M.READINESS_REFRESH then
    return self.readiness_value
  end
  local base=self.readiness_sys
  if not base and runner.platform_sys then
    local ok,view=pcall(runner.platform_sys)
    if ok and type(view)=='table' then base=view;self.readiness_sys=view end
  end
  if not base then return self.readiness_value end
  local view=setmetatable({preparation=base.preparation or function(s) return require('platform').preparation_snapshot(base,s) end},{__index=base})
  local ok,value=pcall(require('readiness').snapshot,view,settings,runner.wall(),self.readiness_memo)
  if ok then self.readiness_value=value;self.readiness_at=now end
  return self.readiness_value
end

-- One synchronous pass (tests, one-shot tools): starts the pass and drains a fake loop when there is one.
function Monitor:pass()
  self:start_pass()
  if self.runner.drain then self.runner.drain() end
  return self.status
end

------------------------------------------------------------------------------------------------------
-- page fields added at reply time (agent.status_reply)
------------------------------------------------------------------------------------------------------
-- speed_pause.public() natively (plan item 7; was the status bridge)
-- N1 (alpha12-25): false while a restore marker exists or restored settings wait for the reboot (restore_point.control_settled)
function Monitor:restore_settled()
  local ok,settled=pcall(function() return require('restore_point').control_settled(self.runner.read_file,self.runtime) end)
  return ok and settled
end

function Monitor:speed_pause()
  if not self.runner.exists(self.runtime..'/speed-pause.json') then return canon.object({active=false}) end
  return require('speed_pause').public(self.speed_deps)
end

------------------------------------------------------------------------------------------------------
-- speed test and Telegram (plan item 7)
------------------------------------------------------------------------------------------------------
-- speed_pause.gate('monitor'): true = stay quiet (no pass now, look again in a second). The acknowledgement waits
-- until no pass and no ping echo is in flight (agent.py: website/ping samplers idle).
function Monitor:speed_gate()
  if not self.runner.exists(self.runtime..'/speed-pause.json') then return false end
  local ok,quiet=pcall(require('speed_pause').gate,self.speed_deps,'monitor',function()
    return not self.passing and (self.ping.idle==nil or self.ping:idle())
  end)
  return ok and quiet==true
end

-- speed_test.public_status() for the status field. The job part (a small RAM file, worker checks) is read at every
-- call; the flash history is parsed and hashed again only when its files change or once a minute (age cutoff).
function Monitor:speed_tests()
  local runner=self.runner
  local speed=require('speed')
  local function key(name) return tostring(runner.file_key and runner.file_key(name) or nil) end
  local function cached_history(d)
    local history_key=table.concat({key(self.persist..'/speed-history.json'),key(self.persist..'/speed-history.backup.json'),
      tostring(M.retention_days(self.settings)),tostring(math.floor(runner.wall()/60))},'|')
    local cache=self.speed_history_cache
    if runner.file_key and cache and cache.key==history_key then
      if cache.err then error(cache.err,0) end
      local copy=canon.object();for k,v in pairs(cache.value) do copy[k]=v end
      return copy
    end
    local ok,value=pcall(speed.load_history,d)
    self.speed_history_cache={key=history_key,value=ok and value or nil,err=(not ok) and value or nil}
    if not ok then error(value,0) end
    local copy=canon.object();for k,v in pairs(value) do copy[k]=v end
    return copy
  end
  local ok,value=pcall(speed.public_status,self.speed_deps,cached_history)
  if not ok then value=canon.object({code='SPEED-STATUS-UNAVAILABLE',results=canon.array()}) end
  return value
end

M.SPEED_PRUNE_SECONDS=600
function Monitor:speed_pass(data,rows,measured,wan_devices)
  local speed=require('speed')
  local d=self.speed_deps
  local wan=type(wan_devices)=='table' and #wan_devices>0
  speed.observe_traffic(d,wan and wan_devices or measured,wan and 'wan' or 'vpn')
  if speed.active_job(d) then
    for _,p in ipairs(measured) do
      if p.code=='VPN-001' or p.code=='VPN-003' or p.code=='DNS-001' or p.code=='VPN-MTU' then speed.cancel(d);break end
    end
  end
  self.speed_previous=speed.automatic_new(d,rows,self.speed_previous,data)
  -- age cleanup of the flash history: agent.py every 60 s; here every 10 min (parsing and hashing up to 500 rows costs
  -- a sha256sum process and pure-Lua encoding on the MT3000, rows age by whole days)
  local now=self.runner.clock()
  if now-(self.speed_retention_check or -math.huge)>=M.SPEED_PRUNE_SECONDS then
    if speed.prune_history(d) then self.speed_retention_check=now end
  end
end

-- rpc speed_start / speed_cancel / speed_live / telegram_retry; rpc.FALLBACK when the control lock is busy
-- (agent.py then waits for it as before: the event loop never waits).
function Monitor:speed_rpc(method,arguments)
  local speed=require('speed')
  if method=='speed_start' then
    local ok,reply=pcall(speed.start,self.speed_deps,arguments,false)
    if not ok then
      if speed.is_speed_error(reply) then return canon.object({accepted=false,code=reply.code}) end
      error(reply,0)
    end
    if reply==nil then return rpc.FALLBACK end
    return reply
  end
  if next(arguments)~=nil then error({code='RPC-UNEXPECTED-ARGS'},0) end
  local reply
  if method=='speed_cancel' then reply=speed.cancel(self.speed_deps)
  elseif method=='speed_live' then reply=speed.public_live(self.speed_deps)
  elseif method=='telegram_retry' then reply=require('telegram').retry_unknown(self.telegram_deps)
  else return rpc.FALLBACK end
  if reply==nil then return rpc.FALLBACK end
  return reply
end

local function truthy(v) return v~=nil and v~=false and v~=NULL and v~='' and v~=0 end
M.TELEGRAM_SECONDS=300
-- agent.monitor_loop's Telegram part: one delivery at a time in a child process (`lua telegram.lua deliver`) on a
-- copy of this pass; its result is applied at the next pass. The child saves the sender state itself, so a
-- monitor restart never loses a confirmed delivery (no duplicate report).
function Monitor:telegram_field(settings,status)
  local enabled=truthy(settings.telegram_enabled)
  if self.telegram_notice=='TELEGRAM-STATE-CORRUPT' then return canon.object({enabled=enabled,code=self.telegram_notice}) end
  local job=self.telegram_job
  if job and job.done then self:telegram_collect(job);self.telegram_job=nil;job=nil end
  if not job and not enabled then self.telegram_public=canon.object({enabled=false})
  elseif not job then
    local ok,err=pcall(function() self:telegram_start(status,enabled) end)
    if not ok then
      if self.runner.log then self.runner.log('telegram: '..tostring(type(err)=='table' and err.code or err)) end
      self.telegram_job=nil;self.telegram_public=canon.object({enabled=enabled,code='TELEGRAM-REPORT-UNAVAILABLE'})
    end
  end
  if self.telegram_public then return shallow(self.telegram_public) end
  return canon.object({enabled=enabled})
end

-- Review R3-03: the brief's "reliability now, 5 min" (telegram.channel_reliability) counts the checks of the last five
-- minutes, so the child needs them. Only a bounded window goes into the job file: checks of the last
-- TELEGRAM_SAMPLE_SECONDS (five minutes plus room for the delivery delay), at most TELEGRAM_SAMPLE_LIMIT of the newest,
-- each reduced to the fields the formatter reads. Never the whole history.
M.TELEGRAM_SAMPLE_SECONDS=600
M.TELEGRAM_SAMPLE_LIMIT=1000  -- the same cap as the samples of the status (tail 1000), the Python twin passes those
function M.telegram_samples(samples,now)
  local recent=canon.array()
  if type(samples)~='table' or type(now)~='number' then return recent end
  for i=#samples,1,-1 do
    local s=samples[i]
    if #recent>=M.TELEGRAM_SAMPLE_LIMIT then break end
    local at=type(s)=='table' and canon.number(s.time) or nil
    if at and at>=now-M.TELEGRAM_SAMPLE_SECONDS and at<=now+5 then
      recent[#recent+1]=canon.object({id=s.id,time=s.time,code=s.code,dns_ok=s.dns_ok,https_success=s.https_success})
    end
  end
  local ordered=canon.array()
  for i=#recent,1,-1 do ordered[#ordered+1]=recent[i] end
  return ordered
end

function Monitor:telegram_start(status,enabled)
  local runner=self.runner
  local snapshot=canon.object({time=status.time,profiles=status.profiles,events=status.events,native_failover=status.native_failover,
    native_history=status.native_history,accounting=self.accounting:export(),
    samples=M.telegram_samples(self.samples,runner.wall())})
  -- a12-66: the dead servers of the last published pass (this pass computes them after the Telegram start): telegram.dead_server_notice
  local health=type(self.status)=='table' and self.status.server_health or nil
  if type(health)=='table' and health~=NULL then snapshot.server_health=health end
  local base=self.runtime..'/telegram-job-'..canon.unique()
  local job={input=base..'.in.json',output=base..'.out.json',enabled=enabled,done=false}
  local input=canon.object({status=snapshot,saved=self.telegram_saved,now=canon.float(runner.wall())})
  ;(runner.write_ram or runner.write_atomic)(job.input,canon.encode(input))
  self.telegram_job=job
  local function finished() job.done=true end
  if self.telegram_run then self.telegram_run(job,finished)
  elseif runner.spawn then
    runner.spawn({'/usr/bin/lua','/usr/lib/homensai-vpn/lua/telegram.lua','deliver',job.input,job.output},M.TELEGRAM_SECONDS,finished)
  else error('no child process support') end
end

function Monitor:telegram_collect(job)
  local runner=self.runner
  local ok,result=pcall(function() return canon.decode(runner.read_file(job.output)) end)
  pcall(runner.remove,job.input);pcall(runner.remove,job.output)
  if not ok or not is_dict(result) or not is_dict(result.public) then
    self.telegram_public=canon.object({enabled=job.enabled,code='TELEGRAM-REPORT-UNAVAILABLE'});return
  end
  local public=result.public
  if self.telegram_notice then public.storage_notice=self.telegram_notice end
  if result.stored==true then self.telegram_notice=nil
  elseif result.stored==false then public.storage_error='TELEGRAM-STATE-WRITE-FAILED' end
  if is_dict(result.saved) then self.telegram_saved=result.saved end
  self.telegram_public=public
end

-- Best server inside a channel (server_pick.lua, 2.1.0, off by default): one round at a time in a child, at most
-- every 10 min and right after a channel newly failed; the published block is its RAM file (agent.py: a thread).
function Monitor:server_pick_field(settings,rows,status)
  local sp=require('server_pick')
  local runner=self.runner
  local picked=sp.project(self:read_json(self.runtime..'/'..sp.RESULT,NULL))
  -- server display standard: the live kernel peer of a channel is the address in use of its current server
  if picked then picked=require('server_place').live(picked,rows) end
  if self.pick_seen==nil then self.pick_seen=picked and picked.time or false
  elseif picked then
    for _,e in ipairs(sp.events(picked,self.pick_seen or nil)) do self.events[#self.events+1]=e;status.events[#status.events+1]=e end
    self.pick_seen=picked.time
  end
  -- stage 2: the Auto supervisor's own server changes (SERVER-PICKED / SERVER-PICK-FAILED ...) are history events too
  local outcome=self:read_json(self.runtime..'/'..sp.EVENT,NULL)
  if self.pick_event_seen==nil then self.pick_event_seen=is_dict(outcome) and outcome.time or false
  elseif is_dict(outcome) then
    local fresh=sp.events(outcome,self.pick_event_seen or nil,sp.OUTCOME_CODES)
    for _,e in ipairs(fresh) do self.events[#self.events+1]=e;status.events[#status.events+1]=e end
    if #fresh>0 then self.pick_event_seen=outcome.time end
  end
  local failed=sp.failed_interfaces(rows)
  -- a channel that recovered and fails again is a new failure (MT3000 02.11.2026: the second failure of the reserve
  -- within 10 min started no round)
  local still={};for _,iface in ipairs(self.pick_failed or {}) do for _,now_failed in ipairs(failed) do if iface==now_failed then still[#still+1]=iface end end end
  self.pick_failed=still
  local clock=runner.clock()
  local kept={};for _,iface in ipairs(self.pick_retried or {}) do for _,now_failed in ipairs(failed) do if iface==now_failed then kept[#kept+1]=iface end end end
  self.pick_retried=kept
  if not self.pick_running then local retry=sp.carrying_retry(picked,self.pick_failed,self.pick_retried,self.pick_started,clock);self.pick_failed,self.pick_retried=retry.failed,retry.retried end
  local enabled=settings.server_pick==true and not own_vpn_owns_tunnels()
  if self.pick_enabled~=enabled then self.pick_started=nil end  -- the owner switch changed: a round now
  -- a12-65 (A-DESIGN §4.1, root A1; agent.py: the same): a failed lane check starts a round too (measured even with the owner
  -- switch off, never a hand-off); only the pair's tunnels may get a hand-off (request pair)
  local lane_failed=canon.array({})
  if require('lane_dispatch').repair_on(settings) then lane_failed=require('lanes').failed_lane_interfaces(status.lane_checks) end
  local kept_lane={};for _,iface in ipairs(self.pick_lane_failed or {}) do for _,x in ipairs(lane_failed) do if x==iface then kept_lane[#kept_lane+1]=iface end end end
  self.pick_lane_failed=kept_lane
  local both=canon.array({});for _,x in ipairs(failed) do both[#both+1]=x end;for _,x in ipairs(lane_failed) do both[#both+1]=x end
  local seen=canon.array({});for _,x in ipairs(self.pick_failed or {}) do seen[#seen+1]=x end;for _,x in ipairs(self.pick_lane_failed) do seen[#seen+1]=x end
  -- a12-65 (Nano X1): while a lane stays failed a new round every RETRY_AGAIN s (the probe window of a long list moves)
  local lane_again=#lane_failed>0 and self.pick_started~=nil and clock-self.pick_started>=sp.RETRY_AGAIN
  if not self.pick_running and runner.spawn and (sp.due(self.pick_started,seen,both,clock) or lane_again) then
    local request=self.runtime..'/'..sp.REQUEST
    local auto=is_dict(status.auto_control) and status.auto_control.requested=='on'
    local row=canon.object({enabled=enabled,auto_on=auto,failed=failed,model=sp.model_name(settings.server_pick_model),
      server_first=settings.server_first~=false and settings.server_first~='0',  -- a12-71 (LOGIC-71)
      server_order=sp.order_name(settings.server_order),  -- owner 23.11.2026 15:42: 'fastest' (default) | 'list'
      country_lookup=settings.server_country_lookup~=false})
    if #lane_failed>0 then row.measure=lane_failed end
    row.account_other=settings.account_sessions_other;row.account_limit=settings.account_sessions_limit  -- a12-70: the session budget
    row.fresh=require('channel_model').server_first_fresh(settings)  -- a12-72e (A5; agent.py the same): the skip of a failed server of a failed tunnel lasts this long
    local pair=canon.array({})
    for _,key in ipairs({'plan_source_tunnel','plan_target_tunnel'}) do
      local iface=type(settings[key])=='string' and string.match(settings[key],'^[a-z]+:(.+)$') or nil
      if iface then pair[#pair+1]=iface end
    end
    if #pair>0 then row.pair=pair end
    ;(runner.write_ram or runner.write_atomic)(request,canon.encode(row))
    self.pick_running=true;self.pick_started=clock;self.pick_failed=failed;self.pick_enabled=enabled;self.pick_lane_failed=lane_failed
    runner.spawn({'/usr/bin/lua','/usr/lib/homensai-vpn/lua/server_pick.lua','job',request},150,function() self.pick_running=false end)
  elseif not self.pick_running and runner.spawn then
    -- owner 23.11.2026 (agent.py: the same): the background check of the candidates (server_pick.warm_job) while no channel fails and no round
    -- runs, every server_warm_every s; the same child slot as the round (never next to it)
    local CM=require('channel_model')
    local every=CM.server_warm_every(settings)
    if enabled and CM.server_warm_on(settings) and CM.server_first_on(settings) and #failed==0 and #lane_failed==0
       and (self.warm_started==nil or clock-self.warm_started>=every) then
      local pair=canon.array({})
      for _,key in ipairs({'plan_source_tunnel','plan_target_tunnel'}) do
        local iface=type(settings[key])=='string' and string.match(settings[key],'^[a-z]+:(.+)$') or nil
        if iface then pair[#pair+1]=iface end
      end
      if #pair>0 then
        local request=self.runtime..'/'..sp.REQUEST
        ;(runner.write_ram or runner.write_atomic)(request,canon.encode(canon.object({enabled=true,warm=true,warm_only=true,every=every,failed=canon.array({}),pair=pair})))
        self.pick_running=true;self.warm_started=clock
        runner.spawn({'/usr/bin/lua','/usr/lib/homensai-vpn/lua/server_pick.lua','job',request},150,function() self.pick_running=false end)
      end
    end
  end
  return picked or NULL
end

-- Trust on first use of the servers' keys (server_pin.lua, option server_key_pin, default warn): healthy measured
-- channels only, at most every server_pin.RECHECK s per profile; events go to the history like every other event.
function Monitor:pin_io()
  local runner,efs=self.runner,self.endpoint_fs
  return {
    read=function(path,limit)
      local text
      if efs and efs.read then text=efs.read(path,limit) elseif runner.read_file then text=runner.read_file(path) end
      if type(text)~='string' or #text>limit then return nil end
      return text
    end,
    run=function(argv)
      if not runner.exec then return nil end
      local ok,rc,out=pcall(runner.exec,argv,{timeout=2})
      if ok and rc==0 and type(out)=='string' then return out end
      return nil
    end,
    write_ram=function(path,text) (runner.write_ram or runner.write_atomic)(path,text) end,
    write_flash=function(path,text) runner.write_atomic(path,text) end,
    remove=function(path) if runner.remove then runner.remove(path) else os.remove(path) end end}
end
function Monitor:server_key_field(rows,status)
  local sp=require('server_pin')
  if self.pins==nil then self.pins=sp.new(self.runtime,self.persist,self:pin_io()) end
  local text=self.runner.read_file and self.runner.read_file(sp.CONFIG) or nil
  local events,public=self.pins:step(rows,sp.mode(text),self.runner.wall())
  for _,e in ipairs(events) do
    self.events[#self.events+1]=e;status.events[#status.events+1]=e
    if e.code~=sp.PINNED then pcall(require('durable').log,e.code..': '..tostring(e.profile or '')..' '..tostring(e.host or '')) end
  end
  return public
end

-- R3: the writer-ownership alarm (writer_alarm.lua; Python: agent.writer_alarm_field) or null; never breaks the status
function Monitor:writer_alarm()
  local ok,value=pcall(function() return require('writer_alarm').alarm(self.runner.wall(),self.persist,self.runtime) end)
  if ok and value~=nil then return value end
  return NULL
end

-- a12-9 (owner decision 5): status.fast_boot - the RAM file fast-boot.json (pair.fast_boot_write: state 'waiting-vpn'|'carrying',
-- since (uptime s), boot_id, carrier) plus the current uptime in seconds (/proc/uptime); missing, corrupt or of an unknown shape
-- gives null. Never breaks the status. Python: agent.fast_boot_field.
-- seconds since power-on (/proc/uptime), nil when unreadable
function Monitor:uptime()
  local text=self.runner.read_file and self.runner.read_file('/proc/uptime') or nil
  return type(text)=='string' and tonumber(string.match(text,'^%s*([%d%.]+)')) or nil
end

function Monitor:fast_boot()
  local ok,value=pcall(function()
    local row=self:read_json(self.runtime..'/fast-boot.json',NULL)
    if not is_dict(row) then return NULL end
    -- review a12-9: a JSON number like 12.0 decodes to canon's float wrapper (the writer uses canon.float): read it with canon.number
    local since=canon.number(row.since)
    if row.state~='waiting-vpn' and row.state~='carrying' then return NULL end
    if type(since)~='number' or since~=since or since<0 or since==math.huge then return NULL end
    row.since=canon.float(since)
    if type(row.boot_id)~='string' or row.boot_id=='' then return NULL end
    if row.carrier~=nil and row.carrier~=NULL and type(row.carrier)~='string' then return NULL end
    local text=self.runner.read_file and self.runner.read_file('/proc/uptime') or nil
    local up=type(text)=='string' and tonumber(string.match(text,'^%s*([%d%.]+)')) or nil
    if type(row.carrier)~='string' then row.carrier=NULL end
    row.uptime=up==nil and NULL or up
    return row
  end)
  if ok and value~=nil then return value end
  return NULL
end

function Monitor:page_fields(status)
  local runner=self.runner
  local now=runner.wall()
  local env=self.env
  status.speed_pause=self:speed_pause()
  if self.fast_on then status.fast_detect=self.fast:public(runner.clock(),true) end
  -- scan_control.public in Lua (was status_bridge.py); a damaged scan.state leaves the field out, as before
  local okscan,scan=pcall(self.scan_status,self,now)
  if okscan then status.scan=scan end
  status.stats_reset=self:read_json(self.runtime..'/stats-reset-result.json',NULL)
  status.writer_alarm=self:writer_alarm()  -- R3: a long WRITER-UNRESOLVED (agent.py the same)
  -- boot_resume (owner 01.11.2026): the page tells a recovery after a power cut, which resumes Auto by itself,
  -- from a stuck one (agent.py does the same)
  status.boot_resume=self:read_json(self.runtime..'/boot-resume.json',NULL)
  status.pair_handover=self:read_json(self.runtime..'/pair-handover.json',NULL)  -- a12-5: boot handover state, reason, history
  status.fast_boot=self:fast_boot()  -- a12-9: waiting for a VPN after power-on (agent.py the same)
  -- the self-check of the installed files at the service start (homensai-vpn-integrity boot; agent.py the same)
  status.integrity=self:read_json(self.runtime..'/integrity.json',NULL)
  status.lua_dependency=self:read_json(self.runtime..'/lua-deps.json',NULL)  -- G4 (agent.py parity)
  -- a damaged upgrade rolled back to the previous version, or refused without one (postinst; agent.py the same)
  status.upgrade_result=self:read_json(self.persist..'/upgrade-result.json',NULL)
  -- plan item 54: a package install/upgrade/removal runs (or was interrupted); agent.py the same (maintenance.public)
  status.maintenance=require('maintenance').public(runner.read_file,self.persist,runner.wall())
  status.switch_timing=page.switch_timing(env)
  status.auto_control=page.auto_control(env,now)
  -- a12-54 (U1): the countdown of Auto's return after a power-on (boot_return.lua; agent.py the same)
  do
    local okb,value=pcall(function()
      local br=require('boot_return')
      local up=self:uptime()
      return br.field(up,status.native_failover,status.fast_boot,status.auto_control,
        (type(up)=='number' and up<=br.WINDOW) and br.history(self.io,self.persist) or {})
    end)
    status.boot_return=(okb and value~=nil) and value or NULL
  end
  -- manual_switch_control in Lua (page_controls.lua). status_bridge.py is only the fallback of a failed Lua
  -- computation: started on demand (at most every BRIDGE_EVERY s), never on a timer; until it answers, fail-safe.
  local control,manual=self:manual_controls(status,now)
  if not control then
    self.bridge:request()
    local bridged=self.bridge:current(now)
    control=bridged and is_dict(bridged.manual_switch_control) and bridged.manual_switch_control or nil
    local use_pair
    use_pair,manual=page.manual_switch(env,status.native_failover,control and control.available==true or false)
    if not control then control=use_pair and page.controls_fallback(now) or page.legacy_controls_fallback(now) end
  end
  status.manual_switch=manual
  status.manual_switch_control=control
  status.channel_path=self:channel_path(status,now)
  status.speed_tests=self:speed_tests()
end

-- a12-67 (status_cache.lua): the cached 'status' answer for the rpcd plugin. Called by the 1 s watcher: builds the full
-- reply (rpc.status_reply, the same function the bridge answers with) only after the first published pass, at once when
-- no snapshot exists, otherwise only when the plugin asked (WANT) and at most every REFRESH_EVERY s. The marker is
-- removed before the build, so a poll during the build asks again. Returns true when a snapshot was written.
function Monitor:status_snapshot_tick()
  local sc=require('status_cache')
  local runner=self.runner
  local want=self.runtime..'/'..sc.WANT
  local path=self.runtime..'/'..sc.PART
  local asked=runner.exists(want)
  local now=runner.clock()
  if not sc.due(now,self.snapshot_at,asked,runner.exists(path),self.status~=nil) then return false end
  if asked then runner.remove(want) end
  self.snapshot_at=now
  local reply=self.rpc.status_reply()
  local text=sc.snapshot(reply,(runner.clock()-now)*1000)
  if text==nil then return false end
  ;(runner.write_ram or runner.write_atomic)(path,sc.file(text,runner.clock(),runner.wall()))
  return true
end

-- auto_live: auto_control {requested,pair_phase} and the cached channel_path projection, as auto_live.snapshot.
function Monitor:live_fields(result,native,clean)
  local env=self.env
  local now=self.runner.wall()
  local required=clean.mode=='continuous-pair' or clean.proof_scope=='router-probed-ipv4'
  local ok=pcall(function()
    -- the pair state through the cached reader (no hashing of an unchanged file); an invalid state is not valid
    local present=self.runner.exists(self.persist..'/pair-auto-state.json')
    local okv,owned=pcall(page.read_state,env)
    local valid=okv and is_dict(owned) and next(owned)~=nil
    if not valid then owned=canon.object() end
    required=required or (present and clean.proof_scope~='external-lan')
    local request=self:read_json(self.runtime..'/pair-auto-control.json',canon.object())
    local revision=self:read_json(self.runtime..'/auto-control-revision.json',canon.object())
    local stopped=self:read_json(self.persist..'/native-stop.json',canon.object())
    local mode=request.mode;if mode==nil then mode='off' end
    if (mode~='on' and mode~='off') or (mode=='on' and (request.revision~=revision.revision or not valid or stopped.control_revision_failed==true)) then mode='unknown' end
    local phase=valid and owned.phase or nil
    local PH={STARTING=true,RUNNING=true,STOPPING=true,HELD=true,STOPPED=true,FAILED=true}
    if not PH[phase] then phase=nil end
    if mode=='on' and (request.id~=owned.id or request.revision~=owned.revision) then phase='STARTING' end
    if mode~='on' and (phase=='STARTING' or phase=='RUNNING' or phase=='STOPPING') then phase='STOPPING' end
    result.auto_control=canon.object({requested=mode,pair_phase=phase==nil and NULL or phase})
  end)
  if not ok then
    required=required or clean.proof_scope~='external-lan'
    result.auto_control=canon.object({requested='unknown',pair_phase=NULL})
  end
  if required then
    local path=page.cached_projection(native.channel_path,now)
    local s=clean.state
    if s=='BLOCKED' or s=='ARMED' or s=='APPLYING' or s=='WAIT-CLIENT' or s=='RESTORING' or (type(native.blockers)=='table' and native.blockers~=NULL and #native.blockers>0) then
      path=page.from_kernel(nil,clean.source,clean.target,now)
    end
    result.channel_path=path
    clean.mode='continuous-pair'
  end
end

------------------------------------------------------------------------------------------------------
-- fast outage detection (fast_detect.lua, Lua plan item 5)
------------------------------------------------------------------------------------------------------
-- The owner switch: option lua_fast_detect in config main 'main' (default on); re-read only when the file changed.
function Monitor:fast_option()
  local runner=self.runner
  local key=runner.config_mtime and runner.config_mtime() or nil
  if key~=self.fast_key then
    self.fast_key=key
    self.fast_on=key~=nil and fast.option_enabled(runner.config_text and runner.config_text() or nil) or false
  end
  return self.fast_on
end

-- The expert opt-in only (channel_model.heartbeat_k): k lost beats of the source, rewritten every beat, so the row is
-- fresh while the loss goes on; RAM only, nothing at all without the opt-in. `since` (the start of this run of lost beats)
-- keeps one wake per run: on the reserve a long outage of the primary must not turn the 2 s tick into a 1 s tick.
function Monitor:beat_wake(now)
  local CM=require('channel_model')
  local k=CM.heartbeat_k(self.settings)
  if not k then return end
  local seen=self.fast:beat_state(now)
  if not seen or seen.lost<k then return end
  local runner=self.runner
  ;(runner.write_ram or runner.write_atomic)(self.runtime..'/'..CM.WAKE_NAME,canon.encode(canon.object({reason='heartbeat',time=canon.float(runner.wall()),
    id=seen.id,target=seen.target,target_ok=seen.target_ok,lost=seen.lost,since=seen.since and canon.float(seen.since) or NULL})))
end

-- a12-70 data-plane verdict (channel_model.plane_failed; option dataplane_verdict, default off): while the source has a run of
-- unanswered echoes, its row is rewritten every beat in RAM (pair-dataplane.json); nothing at all without the option or while
-- the source answers. `since` is the start of the run on the wall clock (the samples' clock). The row has no authority: Auto
-- needs a failed full probe of the source that started after `since`, the reserve answering, and every guard of its tick.
function Monitor:plane_wake(now)
  local CM=require('channel_model')
  if not CM.plane_on(self.settings) then return end
  local seen=self.fast:plane_state(now)
  if not seen or seen.silent<1 or seen.since==nil then return end
  local runner=self.runner
  local wall=runner.wall()
  ;(runner.write_ram or runner.write_atomic)(self.runtime..'/'..CM.PLANE_NAME,canon.encode(canon.object({reason='dataplane',time=canon.float(wall),
    id=seen.id,target=seen.target,target_ok=seen.target_ok,silent=seen.silent,since=canon.float(wall-(now-seen.since)),
    quiet_s=seen.quiet_s,tx_sent=seen.tx_sent,target_lost=seen.target_lost})))
end

-- One beat (the monitor's 1 s timer). Returns true when a dense confirmation episode just started: the caller
-- starts a pass now. A suspect never switches: it only asks Booster:suspect for real full checks, which apply
-- their own rest/back-off and watching-state rules with the CURRENT Auto state (read only when a suspect exists).
function Monitor:fast_tick()
  local runner=self.runner
  if not self:fast_option() then
    if self.fast.active then self.fast:close() end
    return false
  end
  local now=runner.clock()
  local suspects=self.fast:tick(now)
  pcall(self.beat_wake,self,now)
  pcall(self.plane_wake,self,now)
  self:rtt_flush(now)
  if not suspects then return false end
  local native=self:read_json(self.runtime..'/native-status.json',canon.object())
  local state=is_dict(native) and native.state or nil
  for _,ch in ipairs(suspects) do
    local reason=ch.suspect_reason or fast.REASON
    local item={profile=ch.id,reason=reason,evidence=canon.object(self.fast:evidence(ch,now))}
    local ok,started=pcall(function() return self.booster:suspect(self.settings,{item},self.fast:pair(),state,runner.wall(),self.failure_models) end)
    if ok and started then
      self.fast:disarm(ch.id)
      -- a12-70: DATAPLANE-RECHECK (VPN-MON-079) - the owner's data-plane option started the full check at the first silent echo
      local head=reason==fast.PLANE_REASON and (fast.PLANE_RECHECK_CODE..': ') or 'fast detect: '
      if runner.log then runner.log(head..ch.id..' '..reason..' (lost '..ch.lost..' beats, '..tostring(ch.reason)..'); dense confirmation started') end
      return true
    end
    -- a declined CUSUM fire is not offered again (its sum restarted) and must not delay the heartbeat's own suspect
    if reason~=fast.CUSUM_REASON then self.fast:hold(ch.id,now+fast.RETRY) end
  end
  return false
end

-- Once a minute: the round trips of the pulse into the RAM log heartbeat_rtt_log.lua (option heartbeat_rtt_log, default
-- on). The log reads what the pulse measured and decides nothing; a full or unwritable RAM disk is logged once.
function Monitor:rtt_flush(now)
  if self.rtt_flush_at==nil then self.rtt_flush_at=now+rtt_log.PERIOD;return end
  if now<self.rtt_flush_at then return end
  self.rtt_flush_at=now+rtt_log.PERIOD
  local runner=self.runner
  local rows={}
  for _,id in ipairs(self.fast.order) do rows[#rows+1]={id=id,targets=self.fast:take_rtt(id)} end
  if not rtt_log.enabled(self.settings) then return end
  local ok,err=pcall(function()
    if not self.rtt_writer then self.rtt_writer=rtt_log.Writer(runner,self.runtime) end
    self.rtt_writer:record(rows,runner.wall())
  end)
  if ok then self.rtt_log_error=nil
  elseif self.rtt_log_error~=tostring(err) then
    self.rtt_log_error=tostring(err)
    if runner.log then runner.log('heartbeat rtt log: '..tostring(err)) end
  end
end

-- GL sensors, every second (gl_sensors.lua): the WAN underlay echo, new WireGuard events of the pair devices (a REKEY
-- starts the dense confirmation through Booster:suspect, never a switch) and the crash-log refresh. Returns true when
-- a pass should start now (an episode started, or the WAN came back at the last pass).
function Monitor:gl_tick()
  local runner=self.runner
  local items=self.gl:tick(runner.clock())
  local now_pass=self.gl_pass_now==true
  self.gl_pass_now=false
  if #items==0 then return now_pass end
  local native=self:read_json(self.runtime..'/native-status.json',canon.object())
  local state=is_dict(native) and native.state or nil
  local list={}
  for _,item in ipairs(items) do
    list[#list+1]=canon.object({profile=item.profile,reason=item.reason,evidence=canon.object(item.evidence)})
  end
  local ok,started=pcall(function() return self.booster:suspect(self.settings,list,self.gl_pair,state,runner.wall()) end)
  if ok and started and runner.log then runner.log('wg event: '..tostring(items[1].profile)..' '..tostring(items[1].evidence.event)..'; dense confirmation started') end
  return now_pass or (ok and started==true)
end

-- Seconds until the next pass: the probe policy interval (boost/dense shorter), never overlapping a pass.
function Monitor:next_delay()
  local ok,interval=pcall(function() return self.booster:interval(self.settings,self.runner.wall()) end)
  if not ok or not interval then interval=clamp_int(self.settings.interval,1,3600) or 30 end
  if probe_plan.spread_enabled(self.settings) and self.pass_slot then
    local delay
    self.grid_slot,delay=probe_plan.next_slot(self.pass_slot,interval,(self.pass_started or self.runner.clock())+(self.pass_seconds or 0))
    return delay
  end
  self.grid_slot=nil
  return math.max(1,interval-(self.pass_seconds or 0))
end

-- Optional SQM (sqm.lua): cake on the tunnel egress, off by default (no process, no file while off). The records
-- live in RAM (RUNTIME/sqm-state.json) for the init script's sqm_release at service stop.
function Monitor:sqm_execute()
  local runner=self.runner
  return function(argv) return runner.exec(argv,{timeout=5}) end
end
function Monitor:sqm_pass(settings,measured,status)
  local path=self.runtime..'/'..sqm.STATE_NAME
  if self.sqm_state==nil then
    local ok,value=pcall(function() return self:read_json(path,canon.object()) end)
    self.sqm_state=ok and value or canon.object()
  end
  -- after the stop hook (shutdown) the process still serves until SIGTERM: it never shapes again
  if self.sqm_stopped or not sqm.active(settings,self.sqm_state) or not self.runner.exec then return end
  local ok,new_state,report=pcall(sqm.sync,settings,measured,self.sqm_state,self:sqm_execute(),self.runner.clock())
  if not ok then
    status.sqm=canon.object({enabled=settings.sqm_enabled==true,kbit=NULL,code='SQM-APPLY-FAILED',devices=canon.object()})
    return
  end
  status.sqm=report
  if canon.encode(new_state)~=canon.encode(self.sqm_state) then
    pcall(function() self.io.write_ram(path,new_state) end);self.sqm_state=new_state
  end
end
function Monitor:sqm_release()
  self.sqm_stopped=true
  if self.sqm_state==nil or next(sqm.records(self.sqm_state))==nil or not self.runner.exec then return end
  local state=sqm.release(self.sqm_state,self:sqm_execute())
  pcall(function() self.io.write_ram(self.runtime..'/'..sqm.STATE_NAME,state) end);self.sqm_state=state
end

-- Final save (work mode: the only save besides the daily one). Called from the ubus 'shutdown' hook/stop path.
function Monitor:shutdown()
  pcall(function() self:checkpoint() end)
  pcall(function() self:sqm_release() end)
  self.ping:close()
  pcall(function() self.fast:close() end)
  pcall(require('speed').cancel,self.speed_deps)  -- agent.monitor_loop: a running speed test ends with the monitor
end

------------------------------------------------------------------------------------------------------
-- uloop + ubus wiring (router only; the PC tests never call run())
------------------------------------------------------------------------------------------------------
-- uloop has no signal API in Lua 5.1 on OpenWrt 21.02: procd's SIGTERM ends the process without a final
-- checkpoint. The init script therefore calls `ubus call homensai-vpn-lua shutdown` (root only, not in the
-- rpcd ACL) before procd stops the instance; shutdown saves and keeps serving until procd's SIGTERM.
--
-- start(runner, options, hooks) wires the monitor into an initialised uloop and returns its handle
-- {monitor, conn, ready, kick()} (the caller keeps it: libubox-lua cancels unreferenced timers); run() is the
-- separate monitor process, hv_core.lua (Lua plan item 8) runs the same start() next to the Auto supervisor.
-- hooks.object(object, conn): called before the ubus object is added (both callers guard every method).
-- hooks.report(where, err): hears a failure of the tick or the watcher (loop_guard.recorder).
-- hooks.loop_dead(text): loop_check found the monitor dead although the loop still runs: the caller ends the process
-- (procd restarts it). Without the hook the text is only logged.
-- The tick and the watcher re-arm themselves even when their body fails: one failing callback never ends the
-- monitor's loop (and, inside hv-core, never ends the Auto supervisor sharing the process). Every uloop object of the
-- monitor is guarded by the caller (package.loaded.uloop): a failing callback is reported and the loop goes on, and
-- what it left undone is found by the pass watchdog and by loop_check.
function M.start(runner,options,hooks)
  hooks=hooks or {}
  local uloop=require('uloop');local ubus=require('ubus')
  if runner.attach_loop then runner.attach_loop(uloop) end
  -- leftovers of flash writes a power cut interrupted (POWER-CUT-INTEGRITY-2026-10-31.ru.md), before any read
  pcall(function() require('durable').sweep((options and options.persist) or runner.PERSIST or '/etc/homensai-vpn') end)
  local monitor=M.new(runner,options)
  -- a12-33: the trace ring of this daemon; a ring of the run before (a restart without a reboot) goes to flash once
  pcall(function()
    monitor.trace=trace_ring.new({flash=monitor.persist..'/trace',log=runner.syslog or runner.log,clock=runner.clock,wall=runner.wall})
    monitor.trace_watch=trace_ring.watch()
    monitor.trace:survived()
    monitor.fast.on_event=function(reason) monitor.trace:event(reason) end
  end)
  -- under the event loop a changed switch history is read by a child (monitor_status.native_history)
  if runner.spawn then monitor.env.history_child=true end
  local conn=ubus.connect()
  if not conn then error('ubus connect failed') end
  local object=monitor.rpc.ubus_object(conn,ubus)
  object[rpc.OBJECT].shutdown={function(req,msg) monitor:shutdown();conn:reply(req,{saved=true}) end,{}}
  object[rpc.OBJECT].checkpoint={function(req,msg)
    local ok=pcall(function() monitor:checkpoint() end)
    monitor.last_save=runner.clock();conn:reply(req,{saved=ok}) end,{}}
  if hooks.object then hooks.object(object,conn) end
  conn:add(object)
  -- a12-67: a snapshot of a previous run is never served as this run's answer
  pcall(runner.remove,monitor.runtime..'/'..require('status_cache').PART)
  local ready=monitor.runtime..'/'..(runner.READY or 'lua-monitor.ready')
  pcall(runner.write_ram or runner.write_atomic,ready,canon.encode(canon.object({version=monitor.version,started=runner.wall()})))
  -- Owner decision 31.10.2026: Auto the owner switched on comes back after a power cut (boot_resume.lua)
  local resume=nil
  do
    local ok,made=pcall(function()
      local control=require('control_request')
      local deps=monitor:control_deps()
      return require('boot_resume').new({read=deps.read,exists=deps.exists,now=deps.now,runtime=deps.runtime,persist=deps.persist,
        write_ram=runner.write_ram or runner.write_atomic,FALLBACK=control.FALLBACK,
        uptime=function() local text=runner.read_file('/proc/uptime');return text and tonumber(string.match(text,'^(%S+)')) end,
        intent=function() return deps.intent() end,
        revision=function()
          local locked,revision=deps.try_lock(function() return control.revision_locked(deps) end)
          if not locked then error('busy',0) end
          return revision
        end,
        start=function(arguments) return control.start(deps,arguments) end,
        fallback=function(arguments)
          local request=deps.runtime..'/boot-resume-request.json'
          runner.write_ram(request,canon.encode(arguments))
          runner.spawn({'/bin/sh','-c','/usr/bin/python3 /usr/lib/homensai-vpn/agent.py call native_start <'..request..' >/dev/null 2>&1; rm -f '..request},120,function() end)
        end})
    end)
    if ok then resume=made elseif runner.log then runner.log('boot resume: '..tostring(made)) end
  end
  pcall(function()
    monitor.mem=require('mem_watch').new({runtime=monitor.runtime,read=runner.read_file,exists=runner.exists,remove=runner.remove,
      write=runner.write_ram or runner.write_atomic,log=runner.syslog or runner.log,wall=runner.wall,
      config=runner.config_text,live=runner.live_count,
      roots=function() return {{monitor,'m'},{package.loaded,'pkg'},{debug.getregistry(),'reg'}} end})
  end)
  local timer
  local config_stamp=runner.config_mtime()
  local function failed(where,err)
    if hooks.report then hooks.report(where,err)
    elseif runner.log then pcall(runner.log,where..': '..tostring(err)) end
  end
  local function arm(ms)
    timer:set(ms)
    pcall(function() monitor.tick_due=runner.clock()+ms/1000 end)
  end
  local function tick()
    monitor.tick_rearms=0
    local ok,err=pcall(function()
      -- the speed test's quiet window (speed_pause.gate('monitor')), at the loop boundary like agent.monitor_loop
      if monitor:speed_gate() then arm(1000);return end
      local started=monitor:start_pass(function()
        local delay=M.TICK_RETRY*1000
        local okd,derr=pcall(function()
          config_stamp=runner.config_mtime()
          delay=math.floor(monitor:next_delay()*1000)
        end)
        if not okd then failed('monitor next pass',derr) end
        arm(delay)
      end)
      if not started then arm(1000) end
    end)
    if not ok then
      failed('monitor tick',err)
      arm(1000)
    end
  end
  timer=uloop.timer(tick)
  arm(100)
  -- A changed configuration or a page scan request starts the next pass now (agent.py's 1 s wait loop).
  -- scan_control is not ported: a new scan.request (its file key changed) only starts one pass now.
  local watcher
  local scan_key=runner.file_key and runner.file_key(monitor.runtime..'/scan.request') or nil
  local watch
  local function check_loop()
    local late=monitor:loop_check(runner.clock())
    if not late then return end
    local rearms=(monitor.tick_rearms or 0)+1
    if late=='pass' or rearms>=M.TICK_REARMS then
      local text=late=='pass' and ('MONITOR-PASS-STUCK: a pass outlived its watchdog of '..M.PASS_WATCHDOG..' s')
        or ('MONITOR-TICK-LOST: the next pass did not come after '..rearms..' re-arms')
      if hooks.loop_dead then hooks.loop_dead(text) else failed('monitor loop',text) end
      return
    end
    monitor.tick_rearms=rearms
    failed('monitor loop','MONITOR-TICK-REARMED: the next pass was lost, armed again')
    monitor.tick_due=runner.clock()
    timer:set(1)
  end
  watcher=uloop.timer(function()
    watcher:set(1000)  -- first: nothing below can lose the beat
    local ok,err=pcall(watch)
    if not ok then failed('monitor watcher',err) end
    ok,err=pcall(check_loop)
    if not ok then failed('monitor loop check',err) end
  end)
  watch=function()
    -- Lua plan item 5: the fast-detection pulse rides this timer (one beat per second while it is switched on);
    -- a started confirmation episode begins its first full pass now (a running pass schedules the dense one).
    local okf,suspected=pcall(monitor.fast_tick,monitor)
    if not okf and runner.log then runner.log('fast detect: '..tostring(suspected)) end
    pcall(monitor.trace_tick,monitor)  -- a12-33: one line of the pulse per second into the RAM trace ring
    do  -- a12-67: the cached 'status' answer the rpcd plugin reads (status_cache.lua)
      local oks,serr=pcall(monitor.status_snapshot_tick,monitor)
      if not oks and runner.log then runner.log('status snapshot: '..tostring(serr)) end
    end
    if okf and suspected then monitor:suspected_now(timer) end
    local okg,wanted=pcall(monitor.gl_tick,monitor)
    if not okg and runner.log then runner.log('gl sensors: '..tostring(wanted)) end
    if okg and wanted then monitor:suspected_now(timer) end
    if resume then local okr,err=pcall(resume.tick);if not okr and runner.log then runner.log('boot resume: '..tostring(err)) end end
    -- a12-70 A70-LEAK: the monitor's own memory (mem_watch.lua): census on request, self-restart above the limit
    if monitor.mem then
      local okm,why=pcall(monitor.mem.tick,monitor.mem,runner.clock())
      if not okm and runner.log then runner.log('mem watch: '..tostring(why)) end
      if okm and why and hooks.self_restart then hooks.self_restart(why) end
    end
    -- Diagnostics: `touch /var/run/homensai-vpn/lua-monitor-profile.request` (profiler.lua)
    pcall(function() require('profiler').tick(monitor.runtime,'lua-monitor-profile',60) end)
    if not monitor.passing then
      local stamp=runner.config_mtime()
      local key=runner.file_key and runner.file_key(monitor.runtime..'/scan.request') or nil
      -- a queued statistics reset is applied at the start of a pass (agent.py breaks its wait for it too)
      -- (once per new request file: a request left behind by a busy lock is retried by the normal passes)
      local rkey=runner.file_key and runner.file_key(monitor.runtime..'/'..resets.REQUEST) or nil
      local reset_waiting=rkey~=nil and rkey~=monitor.reset_key
      if reset_waiting then monitor.reset_key=rkey end
      if stamp~=config_stamp or (key~=nil and key~=scan_key) or reset_waiting then config_stamp=stamp;scan_key=key;timer:set(1)
      -- a speed-test pause file: answer it within a second (agent.py breaks its wait loop for it)
      elseif runner.exists(monitor.runtime..'/speed-pause.json') then timer:set(1) end
    end
  end
  watcher:set(1000)
  return {monitor=monitor,conn=conn,ready=ready,timer=timer,watcher=watcher,resume=resume,
    kick=function() if not monitor.passing then timer:set(1) end end}
end

-- run(): the separate monitor process. Every callback runs guarded; an error that still leaves the loop (or the start)
-- is the end of the process, with its full stack in the RAM record, and procd restarts it. The accounting is not saved
-- on this path: a crash loop must not write flash.
-- G4 (emulator install run 1, 07.11.2026): init.d probes the Lua modules before it picks this monitor; should uloop or
-- ubus still be missing here (the probe was skipped, a package removed meanwhile), the process becomes the Python monitor
-- (nixio.exec keeps the pid procd watches) instead of dying at the require under unlimited respawn. Without nixio it
-- exits with the code; procd's next start then probes again and starts Python.
M.LUA_MODULE_PACKAGES={uloop='libubox-lua',ubus='libubus-lua'}
M.PYTHON_MONITOR={'/usr/bin/python3','/usr/lib/homensai-vpn/agent.py','daemon'}
function M.python_fallback(load)
  load=load or require
  for _,name in ipairs({'uloop','ubus'}) do
    if not pcall(load,name) then
      local package=M.LUA_MODULE_PACKAGES[name]
      local line='LUA-MODULE-MISSING: '..name..' (package '..package..') is missing; the Python monitor runs instead; fix: opkg update && opkg install '..package
      os.execute("logger -t homensai-vpn '"..line.."'")
      io.stderr:write(line,'\n')
      local ok,nixio=pcall(load,'nixio')
      if ok and type(nixio)=='table' and nixio.exec then nixio.exec(M.PYTHON_MONITOR[1],M.PYTHON_MONITOR[2],M.PYTHON_MONITOR[3]) end
      return name
    end
  end
  return nil
end

-- a12-72: oom_score_adj of this process -> net_canary.OOM_SCORE_ADJ (-900): the monitor is not the first victim of the OOM killer (hang-1725:
-- killed at 17:26:59, the memory watch lives in it). The children inherit the value. -> true when written. Never raises.
function M.protect_oom(path,value)
  local nc=require('net_canary')
  local ok,res=pcall(function()
    local f=io.open(path or nc.OOM_SCORE_FILE,'w')
    if not f then return false end
    local w=f:write(tostring(value or nc.OOM_SCORE_ADJ))
    local c=f:close()
    return (w and c) and true or false
  end)
  return ok and res==true
end

function M.run(runner,options)
  if M.python_fallback() then os.exit(1) end
  M.protect_oom()
  local guard=require('loop_guard')
  local real=require('uloop')
  local runtime=(options and options.runtime) or runner.RUNTIME
  local recorder=guard.recorder({path=runtime..'/'..guard.RECORD,read=runner.read_file,wall=runner.wall,clock=runner.clock,
    write=runner.write_ram or runner.write_atomic,log=runner.log or function() end})
  recorder.load()
  local dead=false
  local restart=false
  local handle
  local ok,err=xpcall(function()
    package.loaded['uloop']=guard.uloop(real,recorder.report)
    if runner.setup_timezone then runner.setup_timezone() end
    real.init()
    handle=M.start(runner,options,{report=recorder.report,
      object=function(object,conn) guard.guard_object(object,conn,recorder.report) end,
      loop_dead=function(text) dead=true;recorder.fatal('monitor loop',text);real.cancel() end,
      -- a12-70 A70-LEAK: the memory self-watch ends this process cleanly (accounting saved, sockets closed, no tunnel,
      -- route, firewall or Auto action); procd's respawn starts a fresh monitor at once
      self_restart=function(text)
        restart=true
        -- Nano X1: the same clean-up as a service stop of the monitor (checkpoint, SQM records released, pings and the
        -- pulse closed, a running speed test cancelled), so nothing the monitor owns is left behind
        pcall(function() handle.monitor:shutdown() end)
        real.cancel()
      end})
    handle.monitor.loop_summary=recorder.summary
    -- Interruption codes (owner request 01.11.2026, interruption.lua): a monitor restarted by procd without a service
    -- stop (crash, kill) is one event and one system log line. Python: agent.monitor_loop. (hv-core: auto.start_cause.)
    pcall(function()
      local I=require('interruption')
      local m=handle.monitor
      local code=I.monitor_start(I.context(m.runtime,m.persist))
      if code then m.events[#m.events+1]=canon.object({time=runner.wall(),code=code}) end
    end)
    real.run()
  end,guard.trace)
  if not ok then recorder.fatal('monitor',err) end
  if handle then
    pcall(os.remove,handle.ready)
    pcall(function() handle.conn:close() end)
  end
  if dead or not ok then os.exit(1) end
  if restart then os.exit(0) end
end

------------------------------------------------------------------------------------------------------
-- Read-only comparison for the router test (docs/architecture/LUA-MONITOR-ITEM2-2026-10-31.ru.md):
--   lua /usr/lib/homensai-vpn/lua/monitor.lua compare
-- Two Lua passes 5 s apart (the first opens the vendor epochs, the second settles them and sends the pings),
-- then one JSON line per profile: the Lua verdict next to the live verdict of the running (Python) monitor.
-- Every file this run writes stays in /tmp/homensai-lua-compare; the live status.json is only read; no ubus
-- object is registered; nothing of the running service changes. The exit address is not printed.
------------------------------------------------------------------------------------------------------
M.COMPARE_DIR='/tmp/homensai-lua-compare'
function M.compare_rows(lua_status,live_status,ping_cache)
  local function index(status)
    local out={}
    for _,p in ipairs(type(status)=='table' and type(status.profiles)=='table' and status.profiles or {}) do
      if type(p)=='table' and type(p.id)=='string' then out[p.id]=p end
    end
    return out
  end
  local live=index(live_status)
  local rows={}
  for _,p in ipairs(type(lua_status.profiles)=='table' and lua_status.profiles or {}) do
    local function side(row)
      if not row then return NULL end
      local ping=type(row.ping)=='table' and row.ping or {}
      return canon.object({code=row.code==nil and NULL or row.code,https_success=row.https_success==nil and NULL or row.https_success,
        dns_ok=row.dns_ok==nil and NULL or row.dns_ok,rtt_ms=row.rtt_ms==nil and NULL or row.rtt_ms,
        exit_ip_seen=type(row.exit_ip)=='string',exit_country=row.exit_country==nil and NULL or row.exit_country,
        vendor_state=row.vendor_state==nil and NULL or row.vendor_state,
        ping_state=ping.state==nil and NULL or ping.state,ping_ms=ping.rtt_ms==nil and NULL or ping.rtt_ms,
        checks=row.probe_checks==nil and NULL or row.probe_checks})
    end
    local cached=NULL
    for _,value in pairs(ping_cache or {}) do
      if type(value)=='table' and value.vendor_tunnel_id==p.vendor_tunnel_id then cached=canon.object({state=value.state,rtt_ms=value.rtt_ms==nil and NULL or value.rtt_ms}) end
    end
    rows[#rows+1]=canon.object({id=p.id,interface=p.interface==nil and NULL or p.interface,lua=side(p),lua_ping_after=cached,python=side(live[p.id])})
  end
  return rows
end

function M.compare(runner)
  local uloop=require('uloop')
  if runner.setup_timezone then runner.setup_timezone() end
  uloop.init()
  runner.attach_loop(uloop)
  local live_text=runner.read_file(runner.RUNTIME..'/status.json')
  local ok_live,live=pcall(canon.decode,live_text or '{}')
  if not ok_live then live=canon.object() end
  os.execute('mkdir -p '..shq(M.COMPARE_DIR)..' && chmod 700 '..shq(M.COMPARE_DIR))
  runner.configure({RUNTIME=M.COMPARE_DIR,PERSIST=M.COMPARE_DIR})
  local m=M.new(runner,{runtime=M.COMPARE_DIR,persist=M.COMPARE_DIR})
  local durations={}
  local function rss()
    local f=io.open('/proc/self/status','r');if not f then return NULL end
    local text=f:read('*a');f:close()
    return tonumber(string.match(text,'VmRSS:%s*(%d+)')) or NULL
  end
  local function report()
    local status=m.status or canon.object()
    for _,row in ipairs(M.compare_rows(status,live,m.ping.cache)) do print(canon.encode(row)) end
    print(canon.encode(canon.object({summary=true,pass_seconds=canon.array(durations),vm_rss_kb=rss(),error=status.error or NULL,
      lua_backend=status.lua_backend or NULL,python_status_time=live.time or NULL,python_version=live.version or NULL})))
    uloop.cancel()
  end
  local t0=runner.hires()
  m:start_pass(function()
    durations[1]=math.floor((runner.hires()-t0)*1000+0.5)/1000
    uloop.timer(function()
      local t1=runner.hires()
      m:start_pass(function()
        durations[2]=math.floor((runner.hires()-t1)*1000+0.5)/1000
        uloop.timer(report,2500)
      end)
    end,5000)
  end)
  uloop.run()
end

if arg and arg[0] and string.find(arg[0],'monitor%.lua$') and arg[1]=='daemon' then M.run(require('monitor_io')) end
if arg and arg[0] and string.find(arg[0],'monitor%.lua$') and arg[1]=='compare' then M.compare(require('monitor_io')) end

return M
