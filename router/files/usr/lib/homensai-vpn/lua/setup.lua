-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- setup.lua: the three page settings answered natively by the Lua monitor (owner plan item 3):
--   setup_probe     setup_config.probe_payload    -> probe_level, probe_boost, interval, measure_interval
--   setup_response  setup_config.response_payload -> response_metric [, response_compare] [, fast_switch] [, ping_interval] [, server_pick]
--                   [, server_pick_model ('simple' | 'bayes', server_pick.lua M.model_name)]
--   setup_stats     stats_mode.payload            -> stats_mode, stats_until
--                   (mode 'retention': retention_settings.payload -> stats_retention_mode/_days/_mb [, history_days])
-- Same validation codes, same guards and the same UCI keys/values as setup_config.save(); the write is the
-- setup_save.lua procedure (refuse a pending delta, set, save, commit, verify with a fresh cursor) done in this
-- process with libuci instead of a child. Answers: {"saved":true,"mode":"monitor","requires_lan_certification":true}
-- or {"saved":false,"code":...}.
-- When a guard cannot be decided here without waiting (the control lock is held by someone else, or a speed
-- test pause file exists: speed_pause.public() needs Python's monotonic lease rules) the call returns
-- FALLBACK and the rpcd dispatcher lets agent.py answer exactly as before. Nothing waits in the event loop.
-- deps: {runner=<monitor runner>, runtime=, persist=, cursor=function() -> uci cursor, now=function()}
local canon=require('canon')

local M={}
M.FALLBACK={}
M.LEVELS={[1]={60,300},[2]={30,120},[3]={20,60},[4]={15,45},[5]={10,30}}
M.FORCED_BOOST={[1]=true,[2]=true}
M.RESPONSE_METRICS={['icmp-1.1.1.1']=true,['icmp-8.8.8.8']=true,['icmp-9.9.9.9']=true,websites=true}
M.PING_MIN,M.PING_MAX,M.PING_STEP=10,300,10  -- probe_policy.PING_INTERVAL_MIN/MAX/STEP
M.HOURS={[24]=true,[72]=true,[168]=true,[336]=true}
M.WRITER_CODES={['SETUP-PENDING-DELTA']=true,['SETUP-DELTA-UNVERIFIED']=true,['SETUP-SAVE-UNCONFIRMED']=true}
local NULL=canon.null

local function fail(code) error({code=code},0) end
local function is_dict(v) return canon.is_object(v) end
local function keys_are(t,list)
  local want={};for _,k in ipairs(list) do want[k]=true end
  local n=0
  for k in pairs(t) do if not want[k] then return false end;n=n+1 end
  return n==#list
end
local function keys_within(t,list)
  local want={};for _,k in ipairs(list) do want[k]=true end
  for k in pairs(t) do if not want[k] then return false end end
  return true
end
-- Python `type(v) is int`: a plain integral Lua number (canon boxes JSON floats like 3.0).
local function pyint(v) return type(v)=='number' and v%1==0 end

------------------------------------------------------------------------------------------------------
-- payloads (validation codes of setup_config.py / stats_mode.py)
------------------------------------------------------------------------------------------------------
function M.probe_payload(arguments)
  if not is_dict(arguments) or not keys_are(arguments,{'level','boost'}) or type(arguments.boost)~='boolean' then fail('PROBE-SETTINGS-FIELDS') end
  local level=arguments.level
  if not pyint(level) or not M.LEVELS[level] then fail('PROBE-SETTINGS-RANGE') end
  local boost=arguments.boost or M.FORCED_BOOST[level]==true
  return {probe_level=tostring(level),probe_boost=boost and '1' or '0',
    interval=tostring(M.LEVELS[level][1]),measure_interval=tostring(M.LEVELS[level][2])}
end

-- step 4: option lanes_auto '<id> <id> ...' (at most 8, each 1..9 digits, one space between) and option lanes_character
-- '<id>:stable|normal|fast ...' (setup_config.response_payload: the same grammar); '' is allowed
function M.lanes_list(value,characters)
  if type(value)~='string' then return false end
  if value=='' then return true end
  local n=0
  for word in string.gmatch(value..' ','([^ ]*) ') do
    n=n+1
    if n>8 then return false end
    local id,name=word,nil
    if characters then id,name=string.match(word,'^([^:]*):(.*)$') end
    if id==nil or #id<1 or #id>9 or not string.find(id,'^[0-9]+$') then return false end
    if characters and name~='stable' and name~='normal' and name~='fast' then return false end
  end
  return true
end

function M.response_payload(arguments)
  if not is_dict(arguments) or arguments.metric==nil or not keys_within(arguments,{'metric','compare','fast_switch','ping_interval','server_pick','server_pick_model','boot_mode','lanes','lanes_auto','lanes_character','server_country_lookup','wg_endpoint_fix','fw_zone_restore','lane_server_repair','lanes_rebind','net_freeze_reboot','switch_nowait','dead_server_after','server_auth_fails','account_sessions_other','account_sessions_limit','provider_check'})
     or type(arguments.metric)~='string' or not M.RESPONSE_METRICS[arguments.metric] then fail('RESPONSE-METRIC-INVALID') end
  local model=arguments.server_pick_model
  if model~=nil and model~='simple' and model~='bayes' then fail('RESPONSE-METRIC-INVALID') end
  -- a12-8: after a power cut 'fast' (the first channel at once, default) or 'same' (pair.boot_fast_carry)
  local boot=arguments.boot_mode
  if boot~=nil and boot~='fast' and boot~='same' then fail('RESPONSE-METRIC-INVALID') end
  for _,key in ipairs({'compare','fast_switch','server_pick','lanes','server_country_lookup','wg_endpoint_fix','fw_zone_restore','lane_server_repair','lanes_rebind','net_freeze_reboot','switch_nowait'}) do
    if arguments[key]~=nil and type(arguments[key])~='boolean' then fail('RESPONSE-METRIC-INVALID') end
  end
  local lane=arguments.lanes_auto
  if lane~=nil and not M.lanes_list(lane,false) then fail('RESPONSE-METRIC-INVALID') end
  local character=arguments.lanes_character
  if character~=nil and not M.lanes_list(character,true) then fail('RESPONSE-METRIC-INVALID') end
  -- Owner ping cadence: whole seconds 10..300 in steps of 10 (probe_policy.ping_interval reads it back).
  local ping=arguments.ping_interval
  if ping~=nil and (not pyint(ping) or ping<M.PING_MIN or ping>M.PING_MAX or ping%M.PING_STEP~=0) then fail('PING-INTERVAL-INVALID') end
  local main={response_metric=arguments.metric}
  if arguments.compare~=nil then main.response_compare=arguments.compare and '1' or '0' end
  if arguments.fast_switch~=nil then main.fast_switch=arguments.fast_switch and '1' or '0' end
  if ping~=nil then main.ping_interval=string.format('%d',ping) end
  if arguments.server_pick~=nil then main.server_pick=arguments.server_pick and '1' or '0' end
  if model~=nil then main.server_pick_model=model end  -- the pick's model (option server_pick_model, expert setting)
  if boot~=nil then main.boot_mode=boot end
  -- lanes: the expert opt-in and the ONE extra lane Auto may manage (setup_config.response_payload: the same)
  if arguments.lanes~=nil then main.lanes=arguments.lanes and '1' or '0' end
  if lane~=nil then main.lanes_auto=lane end
  if character~=nil then main.lanes_character=character end
  -- a12-65 (lane_dispatch.decide_repair): replace a dead server inside a lane: absent or '1' = on
  if arguments.lane_server_repair~=nil then main.lane_server_repair=arguments.lane_server_repair and '1' or '0' end
  -- registry lookup of server countries (server_place.lua, option server_country_lookup): absent or '1' = on
  if arguments.server_country_lookup~=nil then main.server_country_lookup=arguments.server_country_lookup and '1' or '0' end
  -- a12-59 (wg_endpoint_fix.py): auto-correction of pool end_points of GL's WireGuard peers: absent or '1' = on
  if arguments.wg_endpoint_fix~=nil then main.wg_endpoint_fix=arguments.wg_endpoint_fix and '1' or '0' end
  -- a12-63 (fw_zone_restore.lua): recreate a lost GL firewall zone of a pair tunnel: ONLY '1' = allowed, absent / '0' = report only (DEFAULT OFF)
  if arguments.fw_zone_restore~=nil then main.fw_zone_restore=arguments.fw_zone_restore and '1' or '0' end
  -- a12-65 F1 (lane_identity.lua): re-bind a lane GL renumbered by its rule: absent or '1' = on
  if arguments.lanes_rebind~=nil then main.lanes_rebind=arguments.lanes_rebind and '1' or '0' end
  -- a12-66 (server_health.lua): failures in a row that make a server «dead» on the page and in Telegram: 1..10 (default 3)
  local dead_after=arguments.dead_server_after
  if dead_after~=nil and (not pyint(dead_after) or dead_after<1 or dead_after>10) then fail('RESPONSE-METRIC-INVALID') end
  if dead_after~=nil then main.dead_server_after=string.format('%d',dead_after) end
  -- a12-70 (server_pick.auth_k): AUTH_FAILED in a row before an OpenVPN server is excluded for 30 min: 1..10 (default 3)
  local auth_fails=arguments.server_auth_fails
  if auth_fails~=nil and (not pyint(auth_fails) or auth_fails<1 or auth_fails>10) then fail('RESPONSE-METRIC-INVALID') end
  if auth_fails~=nil then main.server_auth_fails=string.format('%d',auth_fails) end
  -- a12-70 (server_pick.with_budget): sessions of the account used by the owner's other devices 0..50 (default 0), limit 1..50 (default 10)
  for _,key in ipairs({'account_sessions_other','account_sessions_limit'}) do
    local v=arguments[key]
    if v~=nil and (not pyint(v) or v<(key=='account_sessions_limit' and 1 or 0) or v>50) then fail('RESPONSE-METRIC-INVALID') end
    if v~=nil then main[key]=string.format('%d',v) end
  end
  -- a12-70 (ext_detect): how often the active provider check runs: manual|week|day|6h|1h|inf (DEFAULT manual)
  local pc=arguments.provider_check
  if pc~=nil then
    if pc~='manual' and pc~='week' and pc~='day' and pc~='6h' and pc~='1h' and pc~='inf' then fail('RESPONSE-METRIC-INVALID') end
    main.provider_check=pc
  end
  if arguments.switch_nowait~=nil then main.switch_nowait=arguments.switch_nowait and '1' or '0' end  -- a12-66: pair switch without waiting for GL (default on)
  -- a12-65 F7 (net_freeze.lua): reboot on a network freeze: ONLY '1' = on, absent / '0' = off (DEFAULT OFF)
  if arguments.net_freeze_reboot~=nil then main.net_freeze_reboot=arguments.net_freeze_reboot and '1' or '0' end
  return main
end

function M.stats_payload(arguments,now)
  if is_dict(arguments) and arguments.mode=='retention' then return require('retention').payload(arguments) end
  if not is_dict(arguments) or (arguments.mode~='work' and arguments.mode~='diagnostic') then fail('STATS-SETTINGS-FIELDS') end
  if arguments.mode=='work' then
    if not keys_are(arguments,{'mode'}) then fail('STATS-SETTINGS-FIELDS') end
    return {stats_mode='work',stats_until='0'}
  end
  if not keys_are(arguments,{'mode','hours'}) or not pyint(arguments.hours) or not M.HOURS[arguments.hours] then fail('STATS-SETTINGS-FIELDS') end
  return {stats_mode='diagnostic',stats_until=string.format('%d',math.floor(now+arguments.hours*3600))}
end

M.KIND={setup_probe='probe',setup_response='response',setup_stats='stats'}

------------------------------------------------------------------------------------------------------
-- guards
------------------------------------------------------------------------------------------------------
-- rpc_throttle.allow(key, interval): RAM state under its own flock; any doubt allows the call.
function M.allow(deps,key,interval,now)
  local runner=deps.runner
  local path=deps.runtime..'/rpc-throttle.json'
  local ok,locked,allowed=pcall(runner.try_lock,deps.runtime,function()
    local rows=canon.object()
    local size=runner.file_size(path)
    if size and size<65536 then
      local okr,value=pcall(function() return canon.decode(runner.read_file(path)) end)
      if okr and is_dict(value) then rows=value end
    end
    local last=canon.number(rows[key])
    if last and 0<=now-last and now-last<interval then return false end
    local kept=canon.object()
    for k,v in pairs(rows) do local x=canon.number(v);if x and 0<=now-x and now-x<3600 then kept[k]=v end end
    kept[key]=canon.float(now)
    pcall(runner.write_ram,path,canon.encode(kept))
    return true
  end,'rpc-throttle.lock')
  if not ok or not locked then return true end
  return allowed
end

-- native_switch.journal_read().get('phase'); Refused -> CONFIG-RECOVERY-UNVERIFIED
function M.journal_phase(deps)
  local journal=require('journal')
  local runner=deps.runner
  local ok,value=pcall(journal.read,{fs={read=runner.read_file,unsafe=runner.unsafe},path=deps.persist..'/native-transaction.json'})
  if not ok then return nil,'CONFIG-RECOVERY-UNVERIFIED' end
  return value.phase
end

------------------------------------------------------------------------------------------------------
-- the UCI write (setup_save.lua for 'main' keys)
------------------------------------------------------------------------------------------------------
M.ALLOWED={dead_server_after=true,server_auth_fails=true,account_sessions_other=true,account_sessions_limit=true,provider_check=true,response_metric=true,response_compare=true,fast_switch=true,boot_mode=true,server_pick=true,server_pick_model=true,lanes=true,lanes_auto=true,lanes_character=true,lane_server_repair=true,lanes_rebind=true,net_freeze_reboot=true,switch_nowait=true,server_country_lookup=true,wg_endpoint_fix=true,fw_zone_restore=true,stats_mode=true,stats_until=true,probe_level=true,
  stats_retention_mode=true,stats_retention_days=true,stats_retention_mb=true,history_days=true,
  probe_boost=true,interval=true,measure_interval=true,ping_interval=true}

function M.write(deps,main)
  local c=deps.cursor()
  local savedir=type(c.get_savedir)=='function' and c:get_savedir() or nil
  if type(savedir)~='string' or string.sub(savedir,1,1)~='/' then return 'SETUP-DELTA-UNVERIFIED' end
  local pending,_,open_errno=io.open(savedir..'/homensai_vpn','r')
  if pending then
    local byte,read_error=pending:read(1);pending:close()
    if byte then return 'SETUP-PENDING-DELTA' end
    if read_error then return 'SETUP-DELTA-UNVERIFIED' end
  elseif open_errno~=2 then return 'SETUP-DELTA-UNVERIFIED' end
  local committed=false
  local ok=pcall(function()
    for key,value in pairs(main) do
      assert(M.ALLOWED[key] and type(value)=='string')
      assert(c:set('homensai_vpn','main',key,value))
    end
    assert(c:save('homensai_vpn'));assert(c:commit('homensai_vpn'))
    committed=true
  end)
  if not ok then pcall(function() c:revert('homensai_vpn') end);return 'SETUP-SAVE-FAILED' end
  -- S-01 (settings audit 16.11.2026): the commit's rename is flushed before saved=true (setup_save.lua: the same rule)
  local directory=type(c.get_confdir)=='function' and c:get_confdir() or nil
  if type(directory)~='string' or string.sub(directory,1,1)~='/' then directory='/etc/config' end
  local okf,flushed=pcall(deps.sync_config or M.sync_config,directory)
  local verified=pcall(function()
    local fresh=deps.cursor()
    for key,value in pairs(main) do assert(fresh:get('homensai_vpn','main',key)==value) end
  end)
  if committed and not (verified and okf and flushed==true) then return 'SETUP-SAVE-UNCONFIRMED' end
  return nil
end

-- S-01: libuci commit = temporary file + fsync + rename, without an fsync of the directory; on UBIFS the rename can stay in
-- the write buffer for seconds and a power cut right after "Saved" brings the old file back. durable.lua step 5: an fsync of
-- the directory (nixio), otherwise one `sync`. -> true only when the flush is proven.
function M.sync_config(directory)
  local durable=require('durable')
  return durable.sync_directory(directory) or durable.ops.sync_all()==true
end

------------------------------------------------------------------------------------------------------
-- setup_config.save(arguments, kind) for probe/response/stats
------------------------------------------------------------------------------------------------------
-- Returns the reply object, or M.FALLBACK when agent.py must answer.
function M.save(deps,method,arguments)
  if method=='setup_batch' then return M.save_batch(deps,arguments) end
  local kind=M.KIND[method]
  if not kind then error('SETUP-KIND',0) end
  local now=deps.now()
  local ok,main=pcall(function()
    if kind=='probe' then return M.probe_payload(arguments)
    elseif kind=='response' then return M.response_payload(arguments)
    else return M.stats_payload(arguments,now) end
  end)
  if not ok then
    local code=type(main)=='table' and main.code or 'SETUP-INVALID'
    return canon.object({saved=false,code=code})
  end
  local runner=deps.runner
  if kind=='probe' and runner.exists(deps.runtime..'/speed-pause.json') then return M.FALLBACK end
  local okl,locked,reply=pcall(runner.try_lock,deps.runtime,function()
    if kind=='probe' then
      local phase,refused=M.journal_phase(deps)
      if refused then return canon.object({saved=false,code=refused}) end
      if phase=='ARMED' or phase=='APPLYING' or phase=='WAIT-CLIENT' or phase=='RESTORING' then
        return canon.object({saved=false,code='PROBE-SETTINGS-BUSY'})
      end
    end
    if not M.allow(deps,'setup:'..kind,2,now) then return canon.object({saved=false,code='RPC-RATE-LIMIT'}) end
    local code=M.write(deps,main)
    if code then return canon.object({saved=false,code=M.WRITER_CODES[code] and code or 'SETUP-SAVE-FAILED'}) end
    return canon.object({saved=true,mode='monitor',requires_lan_certification=true})
  end)
  if not okl then error('SYSTEM-001',0) end
  if not locked then return M.FALLBACK end
  return reply
end

------------------------------------------------------------------------------------------------------
-- setup_config.save_batch (O8, settings audit 16.11.2026): one settings card = one call = one uci commit
------------------------------------------------------------------------------------------------------
-- {parts:[{method,args},...]}: the same structure check and codes as setup_config.batch_parts / batch_merge. Parts of
-- setup_probe / setup_response / setup_stats are answered here; a batch with any other method (or a guard Lua cannot decide
-- without waiting) is FALLBACK: agent.py answers it with the same request bytes.
M.BATCH_METHODS={setup_probe='probe',setup_response='response',setup_stats='stats',setup_monitor='monitor',
  setup_recovery='recovery',setup_detector='detector',setup_system='system',setup_lanes='lanes'}
M.BATCH_MAX=12

function M.batch_parts(arguments)
  if not is_dict(arguments) or not keys_are(arguments,{'parts'}) or not canon.is_array(arguments.parts)
     or #arguments.parts<1 or #arguments.parts>M.BATCH_MAX then fail('SETUP-FIELDS') end
  local parts,seen={},{}
  for _,part in ipairs(arguments.parts) do
    if not is_dict(part) or not keys_are(part,{'method','args'}) or type(part.method)~='string'
       or not M.BATCH_METHODS[part.method] or not is_dict(part.args) then fail('SETUP-FIELDS') end
    local kind=M.BATCH_METHODS[part.method]
    if kind~='lanes' and seen[kind] then fail('SETUP-FIELDS') end
    seen[kind]=true;parts[#parts+1]={kind=kind,args=part.args}
  end
  return parts
end

function M.save_batch(deps,arguments)
  local now=deps.now()
  local ok,parts=pcall(M.batch_parts,arguments)
  if not ok then return canon.object({saved=false,code=type(parts)=='table' and parts.code or 'SETUP-INVALID'}) end
  local probe=false
  for _,part in ipairs(parts) do
    if part.kind~='probe' and part.kind~='response' and part.kind~='stats' then return M.FALLBACK end
    if part.kind=='probe' then probe=true end
  end
  local okp,main=pcall(function()
    local merged={}
    for _,part in ipairs(parts) do
      local payload
      if part.kind=='probe' then payload=M.probe_payload(part.args)
      elseif part.kind=='response' then payload=M.response_payload(part.args)
      else payload=M.stats_payload(part.args,now) end
      for key,value in pairs(payload) do
        if merged[key]~=nil and merged[key]~=value then fail('SETUP-FIELDS') end
        merged[key]=value
      end
    end
    return merged
  end)
  if not okp then return canon.object({saved=false,code=type(main)=='table' and main.code or 'SETUP-INVALID'}) end
  local runner=deps.runner
  if probe and runner.exists(deps.runtime..'/speed-pause.json') then return M.FALLBACK end
  local okl,locked,reply=pcall(runner.try_lock,deps.runtime,function()
    if probe then
      local phase,refused=M.journal_phase(deps)
      if refused then return canon.object({saved=false,code=refused}) end
      if phase=='ARMED' or phase=='APPLYING' or phase=='WAIT-CLIENT' or phase=='RESTORING' then
        return canon.object({saved=false,code='PROBE-SETTINGS-BUSY'})
      end
    end
    if not M.allow(deps,'setup:batch',2,now) then return canon.object({saved=false,code='RPC-RATE-LIMIT'}) end
    local code=M.write(deps,main)
    if code then return canon.object({saved=false,code=M.WRITER_CODES[code] and code or 'SETUP-SAVE-FAILED'}) end
    return canon.object({saved=true,mode='monitor',requires_lan_certification=true})
  end)
  if not okl then error('SYSTEM-001',0) end
  if not locked then return M.FALLBACK end
  return reply
end

return M
