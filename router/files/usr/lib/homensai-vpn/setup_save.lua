-- Root-only stdin; only the application's UCI config is writable here.
local testroot=os.getenv('HOMENSAI_SETUP_TEST_ROOT')
if testroot and not testroot:match('^/tmp/homensai%-setup%-test%-[A-Za-z0-9_-]+$') then os.exit(1) end
local function cursor()
  return testroot and require('uci').cursor(testroot..'/config',testroot..'/delta') or require('uci').cursor()
end
local c=cursor()
-- A previous process may have died after save and before commit. Do not merge
-- those unacknowledged changes into a different operator request or discard them.
local savedir=type(c.get_savedir)=='function' and c:get_savedir() or nil
if type(savedir)~='string' or savedir:sub(1,1)~='/' then io.write('SETUP-DELTA-UNVERIFIED');os.exit(1) end
local pending,open_error,open_errno=io.open(savedir..'/homensai_vpn','r')
if pending then
  local byte,read_error=pending:read(1);pending:close()
  if byte then io.write('SETUP-PENDING-DELTA');os.exit(1) end
  if read_error then io.write('SETUP-DELTA-UNVERIFIED');os.exit(1) end
elseif open_errno~=2 then io.write('SETUP-DELTA-UNVERIFIED');os.exit(1) end
local json=require('cjson')
local input=io.read(65537)
if not input or #input>65536 then os.exit(1) end
local data,sections
local committed=false
local ok=pcall(function()
  data=json.decode(input)
  local allowed={dead_server_after=true,server_auth_fails=true,account_sessions_other=true,account_sessions_limit=true,provider_check=true,response_metric=true,response_compare=true,fast_switch=true,boot_mode=true,server_pick=true,server_pick_model=true,lanes=true,lanes_auto=true,lanes_character=true,lane_server_repair=true,lanes_rebind=true,switch_nowait=true,net_freeze_reboot=true,server_country_lookup=true,wg_endpoint_fix=true,fw_zone_restore=true,lua_core=true,stats_mode=true,stats_until=true,stats_retention_mode=true,stats_retention_days=true,stats_retention_mb=true,probe_level=true,probe_boost=true,measure_interval=true,ping_interval=true,live_log_limit=true,history_days=true,checkpoint=true,probe_limit=true,plan_enabled=true,plan_source_tunnel=true,plan_target_tunnel=true,recovery_failures=true,recovery_successes=true,recovery_cooldown=true,recovery_min_dwell=true,recovery_return_policy=true,recovery_priority_member=true,recovery_primary_successes=true,recovery_primary_stable=true,recovery_rescue_stable=true,recovery_attempt_limit=true,recovery_attempt_window=true,recovery_flap_model=true,recovery_flap_limit=true,recovery_flap_window=true,recovery_flap_halflife=true,recovery_flap_suppress=true,recovery_flap_reuse=true,failure_model=true,hmm_theta=true,hmm_dur_b=true,return_pg=true,slider_t=true,slider_fast=true,slider_turbo=true,hmm_or_failures=true,turbo_beats=true,advisor_mode=true,advisor_window=true,enabled=true,plan_source=true,plan_target=true,interval=true,native_duration=true,
    -- the expert group Detector and sensors (setup_detector)
    server_order=true,retry_backoff=true,probe_spread=true,reserve_probe_interval=true,parallel_recheck=true,auto_event_wake=true,wan_sensor=true,wan_recover_grace=true,wg_events=true,
    stall_sensor=true,stall_veto=true,heartbeat_quorum=true,server_key_pin=true,probe_target_log=true,cusum_trigger=true,rtt_watch=true,dataplane_verdict=true,dataplane_quiet=true,dataplane_check_timeout=true,dataplane_prepare=true,server_first=true,server_first_wait=true,server_first_fresh_s=true,server_first_total=true,server_warm=true,server_warm_every=true,gap_starve=true,dataplane_target_series=true,
    native_session_loss=true,setup_complete=true,terms_version=true,terms_time=true,telegram_chat=true,telegram_token=true,
    telegram_enabled=true,telegram_interval=true,telegram_schedule=true,telegram_hour=true,telegram_weekly=true,telegram_monthly=true,telegram_items=true,telegram_layout=true,telegram_what=true,speed_enabled=true,speed_auto_new=true,
    speed_budget_mib=true,speed_duration=true,speed_streams=true,speed_daily_mib=true,speed_busy_mbps=true,
    onboarding_version=true,onboarding_complete=true,onboarding_pair_deferred=true,
    appearance_language=true,appearance_design=true,appearance_theme=true,router_model=true}
  if data.main.telegram_items then
    local value=data.main.telegram_items
    if value~='brief' and value~='none' then
      local known={servers=true,events=true,traffic=true,delta=true,controller=true,controller_events=true,controller_totals=true,gaps=true}
      local seen={}
      assert(type(value)=='string' and #value>0 and #value<=200)
      for part in (value..','):gmatch('(.-),') do assert(known[part] and not seen[part]);seen[part]=true end
    end
  end
  if data.main.telegram_layout then
    local v=data.main.telegram_layout
    assert(v=='compact' or v=='lamps' or v=='timeline')
  end
  if data.main.telegram_what then  -- a12-111 rc2: what Telegram sends - all | loss (only when the internet disappears); a12-112: five levels
    local v=data.main.telegram_what
    assert(v=='all' or v=='normal' or v=='reliability' or v=='errors' or v=='loss')
  end
  if data.main.router_model then
    local selected=data.main.router_model
    assert(selected=='auto' or selected=='mt6000' or selected=='mt3000')
    if selected~='auto' then
      local f=assert(io.open(testroot and testroot..'/board_name' or '/tmp/sysinfo/board_name','r'))
      local board=f:read(128);f:close()
      local actual=({['glinet,gl-mt6000']='mt6000',['glinet,mt3000-snand']='mt3000'})[(board or ''):match('^%s*(.-)%s*$')]
      assert(selected==actual)
    end
  end
  for key,value in pairs(data.main) do
    assert(allowed[key] and type(value)=='string')
    assert(c:set('homensai_vpn','main',key,value))
  end
  -- Only the stored Telegram token may be deleted, and only by an explicit own request; the slider position when the
  -- owner sets his own detector values (advisor_control.manual: the slider detaches).
  for _,key in ipairs(data.delete or {}) do
    assert(key=='telegram_token' or key=='slider_t')
    assert(c:delete('homensai_vpn','main',key))
  end
  local existing={}
  c:foreach('homensai_vpn','server',function(s) existing[s.profile]=s['.name'] end)
  sections={}
  for index,row in ipairs(data.servers) do
    local section=existing[row.profile] or row.section
    sections[index]=section
    assert(section:match('^[A-Za-z0-9_]+$'))
    if not c:get('homensai_vpn',section) then assert(c:set('homensai_vpn',section,'server')) end
    for _,key in ipairs({'profile','name','channel','priority','enabled'}) do assert(c:set('homensai_vpn',section,key,row[key])) end
  end
  -- a12-18 wizard «Архитектура полос» (setup_config.lanes_payload): one section lane_<id> (type lane) per lane
  for _,row in ipairs(data.lanes or {}) do
    assert(type(row.id)=='string' and row.id:match('^[1-9][0-9]?[0-9]?[0-9]?[0-9]?[0-9]?[0-9]?[0-9]?[0-9]?$'))
    local section='lane_'..row.id
    if not c:get('homensai_vpn',section) then assert(c:set('homensai_vpn',section,'lane')) end
    assert(c:get('homensai_vpn',section)=='lane')
    for _,key in ipairs({'purpose','free_route','check_url','priority'}) do
      assert(type(row[key])=='string' and #row[key]<=200)
      if row[key]=='' then c:delete('homensai_vpn',section,key) else assert(c:set('homensai_vpn',section,key,row[key])) end
    end
  end
  assert(c:save('homensai_vpn'));assert(c:commit('homensai_vpn'))
  committed=true
end)
if not ok then c:revert('homensai_vpn');os.exit(1) end
-- The file holds the Telegram token: root-only whatever mode the image or an older package gave it.
-- The path is fixed (the test root is validated above), nothing from the request reaches the command.
os.execute('chmod 0600 '..(testroot and (testroot..'/config/homensai_vpn') or '/etc/config/homensai_vpn'))
-- S-01 (settings audit 16.11.2026): libuci commit is a temporary file + fsync + rename, but the rename itself is not flushed:
-- on UBIFS it can stay in the write buffer for seconds, and a power cut right after the page said "Saved" brings the old
-- file back. The config directory is flushed before the acknowledgement (durable.lua step 5): an fsync of the directory
-- through nixio, without nixio one `sync`. A flush that cannot be proven is SETUP-SAVE-UNCONFIRMED, never a plain OK.
local function flush_config_directory(directory)
  local okn,nixio=pcall(require,'nixio')
  if okn and type(nixio)=='table' and type(nixio.open)=='function' then
    local ok,synced=pcall(function()
      local handle=nixio.open(directory,'r')
      if not handle then return false end
      local result=handle:sync();handle:close()
      return result and true or false
    end)
    if ok and synced then return true end
  end
  local rc=os.execute('sync')
  return rc==0 or rc==true
end
local flushed=flush_config_directory(testroot and (testroot..'/config') or '/etc/config')
-- An acknowledgement must prove all requested values, not only the completion
-- flag. A new cursor reads the committed file, not the writer's staged cache.
local verified=pcall(function()
  local fresh=cursor()
  for key,value in pairs(data.main) do assert(fresh:get('homensai_vpn','main',key)==value) end
  for _,key in ipairs(data.delete or {}) do assert(fresh:get('homensai_vpn','main',key)==nil) end
  for index,row in ipairs(data.servers) do
    for _,key in ipairs({'profile','name','channel','priority','enabled'}) do
      assert(fresh:get('homensai_vpn',sections[index],key)==row[key])
    end
  end
  for _,row in ipairs(data.lanes or {}) do
    for _,key in ipairs({'purpose','free_route','check_url','priority'}) do
      assert((fresh:get('homensai_vpn','lane_'..row.id,key) or '')==row[key])
    end
  end
end)
-- Once committed, a failed readback is uncertain, not a claim of rollback.
if committed and not (verified and flushed) then io.write('SETUP-SAVE-UNCONFIRMED');os.exit(1) end
io.write('OK')
