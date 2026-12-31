-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module, stage Ф1: the command line the router runs (boot service, daemon, watchdog, owner actions). Python
-- twin: py/ov_main.py (the reference; read its header for the commands and the files). Same arguments, same files,
-- same codes:  lua ov_main.lua --conf DIR --ram DIR <import|enable|early|boot|daemon|tick|server|switch|resume|restore|status|prove|restart|mode|start|rpc>
local here=string.match(arg and arg[0] or '','^(.*)/[^/]*$') or '.'
package.path=here..'/?.lua;'..package.path
pcall(require,'ov_fmt')  -- a13-162: string.format safe beyond int32 (before any module keeps a copy of it)
local json=require('cjson')
local codes=require('ov_codes')
local Ctl=require('ov_ctl')
local D=require('ov_dns')
local E=require('ov_exec')
local G=require('ov_gate')
local H=require('ov_health')
local Judge=require('ov_judge')  -- a13-130 judge (see py)
local W=require('ov_watch')  -- a13-162: the big packet check, the LAN past the tunnels (see py)
local OL=require('ov_online')  -- a13-137 stage 5: the readiness map «интернет всегда» (see py)
local I=require('ov_import')
local J=require('ov_journal')
local K=require('ov_kernel')
local Lanes=require('ov_lanes')
local Mo=require('ov_model')
local Srv=require('ov_servers')
local Up=require('ov_upload')
local PF=require('ov_ovprof')
-- a12-83 R82-06 + a12-110: the facts of ov_ovprof.pick for an executor - its episode, and testing while every member is dead (see py _ovpn_epf)
local function epf(t)
  if t.ep==nil and t.testing~=true and t.probe==nil then return nil end
  return {ep=t.ep,testing=t.testing==true or nil,probe=t.probe}  -- a12-111 probewalk: + the probe's view (see py)
end
local Mode=require('ov_mode')
local P=require('ov_plan')
local Pr=require('ov_proof')
local NW=require('ov_netwd')
local NL=require('ov_netlog')  -- a12-111 stick week: the internet-loss recorder (see py)
local U=require('ov_uci')
local S=require('ov_stops')
local Tr=require('ov_trans')
local TL=require('ov_tlog')  -- a12-103 flash: the transition journal on flash
local BT=require('ov_boottl')  -- a12-108 tg: the boot timeline and the alive stamp on flash
local UB=require('ov_usb')  -- a12-107 usb: the logs on a USB stick
local NS=require('ov_news')  -- a12-110 news: the news line and the update check
local NK=require('ov_nordkeys')  -- a12-111 nordkeys (F3): the NordVPN servers GL keeps without a key
local GL=require('ov_glog')  -- a12-111 glog: the state journal
local WR=require('ov_wear')  -- a12-111 wear: the flash wear indicator
local SK=require('ov_stick')  -- a12-111: the stick trust, the PIN, the Telegram answers
local TLN=require('ov_tline')  -- a12-112 stats: the 24-hour timeline of the LAN carrier
local TRF=require('ov_traffic')  -- a12-117 stats: the 24-hour traffic / speed (see py)
local JR=require('ov_jview')  -- a13-119: the journal by time (ov_journal = the transaction journal)
local ST=require('ov_state')  -- a13-137 «единое ядро данных»: the ONE state snapshot (see py)
local SHD=require('ov_shadowd')  -- a12-111 shadow: the detector science shadow (read only)
local LD=require('ov_lossd')  -- a12-112 loss: the background WAN loss probe (the daemon side, see py)
local LS=require('ov_loss')
local OPD=require('ov_ovprobed')  -- a12-111 ovprobe: the OpenVPN liveness probe without a login (the daemon side, see py)
local AP=require('ov_autopool')  -- a12-111 nordpool: «Автопул провайдера» (see py ov_autopool)
local DW=require('ov_dnswd')  -- a12-111 rc4: «DNS-сторож» (see py ov_dnswd)
local Pe=require('ov_persist')  -- a12-96: the walk memory on flash

local SETTINGS={probe_targets={'1.1.1.1','9.9.9.9'},fails_needed=S.val('fails_needed'),all_dead='killswitch',all_dead_gl_after=S.val('all_dead_gl_after'),
  wan_wait=S.val('wan_wait'),handshake_wait=S.val('handshake_wait'),tick=1.0,
  -- Ф2 user settings (see py/ov_main.SETTINGS); wan_targets nil = the probe targets
  -- owner 23.11 (the stage-V test behaves LIKE THE PRODUCT, see py/ov_main.SETTINGS): a failed server is excluded 30 min, the return after
  -- an emergency switch follows the product policy (default never; product_apply reads the product's recovery settings)
  block_steps=S.val('block_steps'),strike_forget=S.val('strike_forget'),window=20,return_primary='never',return_after=S.val('return_after'),return_max=S.val('return_max'),
  return_flap=S.val('return_flap'),return_reset=S.val('return_reset'),hold=S.val('switch_hold'),budget_window=S.val('budget_window'),budget_optional=S.val('budget_optional'),budget_return=S.val('budget_return'),restart='on',restart_every=S.val('restart_every'),
  restart_wait=S.val('restart_wait'),conntrack_old=true,dns='tunnel',dns_servers={'1.1.1.1','9.9.9.9'},dns_port=5358,local_ifaces={},direct_ifaces={},net_mode={},
  proof_url='https://api.nordvpn.com/v1/servers',proof_every=21600,
  -- Ф3 (lanes, see py/ov_main.SETTINGS): per-lane settings, lane budget, lane resolver, list refill; WAN TCP fallback
  lanes={},budget_lane=S.val('budget_lane'),lane_return_after=0,lane_ttl_min=300,lane_ttl_grace=300,lane_dns_port=5357,lane_refill=60,
  wan_tcp={'1.1.1.1:443','9.9.9.9:443'},
  -- stage A (see py/ov_main.SETTINGS): dead threshold, clock source, account sessions, attempts, jitter, check
  dead_wait=S.val('dead_wait'),clock='ntp',account_sessions=S.val('session_budget'),sessions_others=S.knob('sessions_others'),attempts_per_min=S.val('storm'),jitter=10,check_after=S.val('account_check'),
  -- the owner's golden rule (23.11, see py/ov_main.SETTINGS)
  server_first='on',first_total=S.val('first_total'),
  bridge='on',  -- owner 25.11: the bridge (see py SETTINGS)
  hold_gl=true,  -- owner 26.11 (14): the return to GL keeps our block until GL's VPN is confirmed (see py SETTINGS)
  usb_logs=0,  -- a12-107 usb: 0 off (default, owner 29.11 13:58), 1 auto, 2 stick only (see py SETTINGS, ov_usb)
  usb_state=1,  -- a12-108 (e): the 1-second state recording on the stick (see py SETTINGS)
  usb_warn_new=1,  -- 30.11 (a12-110): warn about a new USB stick (see py SETTINGS)
  nord_keys=1,  -- a12-111 nordkeys (F3): the keyless NordVPN peers get their key and station through a tunnel (1 on - the default, 0 off; see py SETTINGS)
  gl_ui=1,  -- a12-111 glui: the GL admin page note + GL's VPN buttons caught (1 on - the default, 0 off; see py SETTINGS)
  news=1,news_channel=0,  -- a12-110 news: the news line + update check on (1) / off (0); 0 stable only / 1 stable + alpha (see py SETTINGS)
  glog=1,glog_flash=1,glog_flash_mb=GL.FLASH_MB[3],glog_usb_mb=GL.USB_MB[3],  -- a12-111 glog: the state journal (see py SETTINGS)
  glog_flash_hours=GL.FLASH_HOURS[3],glog_flash_hours_nostick=GL.NOSTICK_HOURS[3],glog_usb_days=GL.USB_DAYS[3],  -- owner 30.11 ~18:00: the retention
  flash_rated_cycles=WR.RATED[3],  -- a12-111 wear (see py SETTINGS)
  net_min_s=NL.MIN_S[3],  -- a12-111 stick week (see py SETTINGS)
  enable_ovpn_wait=S.val('enable_ovpn_wait'),enable_ovpn_hosts=S.val('enable_ovpn_hosts'),  -- a12-102: the OpenVPN try of the enable (see py SETTINGS)
  wan_cold=S.val('wan_cold'),  -- a12-102 (stand -101 c3): the cold WAN window (see py SETTINGS)
  gl_lan_watch=S.val('gl_lan_watch'),  -- a12-103: the watch of GL's LAN clients after the return (see py SETTINGS)
  bridge_confirm=S.val('bridge_confirm'),  -- a12-82: the bridge's own values (see py BRIDGE_KEYS)
  bridge_flap=S.val('bridge_flap'),bridge_flap_window=S.val('bridge_flap_window'),bridge_budget=S.val('bridge_budget'),
  bridge_window=S.val('bridge_window'),bridge_stable=S.val('bridge_stable'),
  walk_fresh=S.val('walk_fresh'),  -- a12-82 W1 (see py)
  outage_max=S.val('outage_max'),  -- a12-112 outage (owner 30.11 ~18:55): the outage guard, bridge on (see py SETTINGS)
  steady_miss=S.val('steady_miss'),  -- a12-107: isolated lost probes keep the answer window (see py SETTINGS)
  passive_max=20,  -- a12-111 walkfix R2: the cap of the passive liveness, 0 = off (see py SETTINGS)
  -- a12-110 (analogs ideas 1, 2, 7; see py SETTINGS): k of the probe targets, the quality thresholds, the throughput probe, the signal
  -- budget, the Telegram notices per hour
  probe_need=1,q_fail_loss=40,q_fail_rtt=1000,q_rec_loss=10,q_rec_rtt=500,q_min=10,q_switch=0,q_hold=60,
  tput_rate=0,tput_every=900,tput_bytes=262144,tput_timeout=15,tput_url='https://speed.cloudflare.com/__down?bytes=262144',  -- golden3 H-2: tput off
  signal_max=2,tg_max_hour=6,
  ovpn_walk_cap=0,  -- a12-110 golden3 (decision 8): the optional OpenVPN walk cap, off by default (see py SETTINGS)
  server_order='fastest',  -- owner 23.11: the product setting server_order 'fastest' | 'list'
  follow_product=true,  -- owner 23.11: the module follows the product Settings (product_apply); false = the lab / stand switch
  -- the background check of the spare WireGuard servers (23.11, see py/ov_main.SETTINGS)
  warm='on',warm_every=S.val('warm_every'),warm_fresh=S.val('warm_fresh'),warm_best=2,
  test='on',test_window=6,test_batch=4,  -- a12-110: the continuous test while every member of the pair is dead (see py SETTINGS)
  -- stage Б (see py/ov_main.SETTINGS): «Full VPN control» OFF by default + the confirmed warning version; OpenVPN settings
  full_control=false,full_control_consent=0,ovpn={},
  -- lesson 12: the network watchdog (ov_netwd.CFG keys; enabled = reboot on a hang, default OFF)
  netwd={},netwd_dev='eth0',
  -- a12-72e (owner 24.11 08:20): 'on' = the hand-off also takes GL's route policy runtime; gl_watch = s between the healer's checks
  gl_takeover='on',gl_watch=S.val('gl_watch'),round_pause=S.val('round_pause'),
  -- a12-73: the stop module (ov_stops): the master switch and the per-rule flags (see py/ov_main.SETTINGS)
  stops={master='on',rules={}},
  -- -73 indep: GL vs the module's own copy every gl_sync_every s; 'add' = new servers go into the copy, 'off' = reported only (see py)
  gl_sync='off',gl_sync_every=S.val('gl_sync_every'),gl_lists='follow'}  -- coordinator 24.11 19:20: comparison deferred (see py)
-- stage A (№22): unreadable settings = the strictest variant
local STRICT={local_ifaces={},direct_ifaces={},all_dead='killswitch',dns='tunnel',lanes={}}
local LUA_BIN=(arg and arg[-1]) or 'lua'  -- Ф3: the interpreter that runs the lane resolver twin
local SCRIPT=(arg and arg[0]) or '/usr/lib/homensai-ov/lua/ov_main.lua'  -- part 5: `start` in the background
local OPTIONAL={wan_targets=true}  -- settings without a default (nil) that settings.json may still set
local CTL_KEYS={'fails_needed','all_dead','all_dead_gl_after','block_steps','strike_forget','window','return_primary',
  'return_after','return_max','return_flap','return_reset','hold','budget_window','budget_optional','budget_return','restart','restart_every',
  'budget_lane','dead_wait','account_sessions','sessions_others','attempts_per_min','jitter','check_after',
  'server_first','first_total','warm','warm_every','warm_fresh','warm_best','server_order','stops','round_pause','bridge','wan_cold',  -- a12-102: + wan_cold
  'steady_miss',  -- a12-107
  'passive_max',  -- a12-111 walkfix R2
  'test','test_window','test_batch'}  -- a12-110
local BRIDGE_KEYS={'bridge_confirm','bridge_flap','bridge_flap_window','bridge_budget','bridge_window','bridge_stable','walk_fresh',
  'outage_max'}  -- a12-112 outage: + outage_max (see py)
 --  -- a12-82: the bridge's values the owner sets on the page (see py BRIDGE_KEYS)
for _,k in ipairs(BRIDGE_KEYS) do CTL_KEYS[#CTL_KEYS+1]=k end
-- a12-110: the analogs settings the page saves and the daemon takes over (see py ANALOG_KEYS)
local ANALOG_KEYS={'probe_need','q_fail_loss','q_fail_rtt','q_rec_loss','q_rec_rtt','q_min','q_switch','q_hold','tput_rate',
  'tput_every','tput_bytes','tput_timeout','signal_max','tg_max_hour','ovpn_walk_cap','net_min_s'}  -- a12-110 golden3: + ovpn_walk_cap; a12-111 stick week: + net_min_s
local TEST_KEYS={'test_window','test_batch'}  -- a12-110 integ (see py)
local PV=require('ov_prov')  -- a12-111 item 31: the providers, the reserve's settings (see py PROV_KEYS)
local ND=require('ov_neurod')  -- a13-158: the net watches the background checks and learns; it decides nothing (see py)
local PC=require('ov_provctl')  -- a12-111 item 31 stage D: the decision of the provider level
local PROV_KEYS=PV.KEYS
for k,v in pairs(PV.SETTINGS) do SETTINGS[k]=v end
local LOSS_KEYS=LS.KEYS  -- a12-112 loss (see py LOSS_KEYS)
local ONLINE_KEYS=OL.KEYS  -- a13-137 stage 5: the readiness map's cadence (see py ONLINE_KEYS)
for k,v in pairs(OL.SETTINGS) do SETTINGS[k]=v end
CTL_KEYS[#CTL_KEYS+1]='online_strict'  -- owner 13.12 (see py)
for k,v in pairs(LS.SETTINGS) do SETTINGS[k]=v end
local EVENTS_MAX=64*1024
local GATE_CONFIRM=S.val('gate_confirm')  -- Fable F-M3: consecutive confirmed gate refusals before the return to GL (tick-gate)
local GATE_CONFIRM_GAP=1  -- s between those readings (inside one gate check, see py/ov_main)
local function C(key) return codes.code(key) end
local function by_id(items,i) for _,x in ipairs(items or {}) do if x.id==i then return x end end;return nil end
local function contains(l,v) for _,x in ipairs(l or {}) do if x==v then return true end end;return false end
local function join(l,sep) local o={};for i,x in ipairs(l or {}) do o[i]=tostring(x) end;return table.concat(o,sep) end
local function empty_desired() return {links={},peers={},routes={},rules={},owned={},lanes={}} end
-- deep equality of JSON-like values (an empty table equals an empty table: cjson cannot tell {} from [])
-- a12-108 (owner 29.11 ~19:54): an OpenVPN login value that takes the account protection off needs the page's risk ack (see py ovpn_risky)
local OVPN_PACE_SAFE=6
local function ovpn_risky(action,version)
  local name=type(action)=='string' and string.match(action,'^set:(.*)$') or nil
  local v=(type(version)=='string' and string.match(version,'^%d+$')) and tonumber(version) or nil
  if name=='ovpn_login_pace' then return v==nil or v>OVPN_PACE_SAFE end
  if name=='ovpn_login_gap' or name=='ovpn_unclean_pause' then return v==nil or v==0 end
  return false
end
local function deep_eq(a,b)
  if type(a)~=type(b) then return false end
  if type(a)~='table' then return a==b end
  for k,v in pairs(a) do if not deep_eq(v,b[k]) then return false end end
  for k in pairs(b) do if a[k]==nil then return false end end
  return true
end

local RESERVE_HS_WAIT=25  -- a13-119: the handshake wait of the move to the reserve PROVIDER (see prov_move)
local App={}
App.__index=App

-- a settings.json value of the wrong type or range is ignored (see py/ov_main._same_type, Nano F2 r2-D1,D2,D5)
local MIN_SETTING={test_window=4,test_batch=1,warm_every=60,warm_fresh=120,warm_best=1,handshake_wait=1,restart_wait=1,wan_wait=1,tick=0.2,dns_port=1024,lane_dns_port=1024,lane_refill=5,gl_sync_every=300,
  dead_wait=S.val('dead_wait'),account_sessions=1,attempts_per_min=1,check_after=1,gl_watch=5,
  bridge_confirm=1,bridge_flap=1,bridge_flap_window=60,bridge_budget=1,bridge_window=60,bridge_stable=1,walk_fresh=1,fails_needed=2,  -- a12-84: fails_needed 2..10 like the page (see py)
  outage_max=60,  -- a12-112 outage: 60..1800 s (see py)
  probe_need=1,q_fail_loss=1,q_fail_rtt=50,q_min=3,tput_every=300,tput_bytes=16384,tput_timeout=5,tg_max_hour=1,net_min_s=NL.MIN_S[1],  -- a12-110 (see py); a12-111 stick week
  glog_flash_mb=GL.FLASH_MB[1],glog_usb_mb=GL.USB_MB[1],
    glog_flash_hours=GL.FLASH_HOURS[1],glog_flash_hours_nostick=GL.NOSTICK_HOURS[1],glog_usb_days=GL.USB_DAYS[1],flash_rated_cycles=WR.RATED[1]}  -- a12-111 glog (see py)
local MAX_SETTING={dns_port=65535,lane_dns_port=65535,warm_fresh=900,warm_best=2,fails_needed=10,
  -- E82-11: the bridge's values and walk_fresh have an upper bound too (see py MAX_SETTING)
  bridge_confirm=3600,bridge_flap=100,bridge_flap_window=86400,bridge_budget=100,bridge_window=86400,bridge_stable=86400,walk_fresh=86400,enable_ovpn_wait=1800,enable_ovpn_hosts=20,wan_cold=900,gl_lan_watch=1800,usb_logs=2,usb_state=1,usb_warn_new=1,news=1,news_channel=1,gl_ui=1,nord_keys=1,glog=1,glog_flash=2,glog_flash_mb=GL.FLASH_MB[2],glog_usb_mb=GL.USB_MB[2],glog_flash_hours=GL.FLASH_HOURS[2],
  glog_flash_hours_nostick=GL.NOSTICK_HOURS[2],glog_usb_days=GL.USB_DAYS[2],flash_rated_cycles=WR.RATED[2],  -- a12-111 glog / wear; a12-102, a12-103, a12-107 usb, a12-108 (e), a12-110
  steady_miss=10,  -- a12-107: at most half of the probe window (see py)
  passive_max=600,  -- a12-111 walkfix R2: at most 10 min (see py)
  outage_max=1800,  -- a12-112 outage: 60..1800 s (see py)
  probe_need=4,q_fail_loss=100,q_fail_rtt=10000,q_rec_loss=99,q_rec_rtt=10000,q_min=20,q_switch=1,q_hold=3600,tput_rate=100000,  -- a12-110
  tput_every=86400,tput_bytes=4194304,tput_timeout=60,signal_max=20,tg_max_hour=60,ovpn_walk_cap=1,net_min_s=NL.MIN_S[2],  -- a12-110 golden3: 0 off / 1 on
  test_window=60,test_batch=16}  -- a12-110 (see py)
for k,b in pairs(PV.BOUNDS) do MIN_SETTING[k]=b[1];MAX_SETTING[k]=b[2] end  -- a12-111 (see py)
for k,b in pairs(LS.BOUNDS) do MIN_SETTING[k]=b[1];MAX_SETTING[k]=b[2] end  -- a12-112 loss (see py)
for k,b in pairs(OL.BOUNDS) do MIN_SETTING[k]=b[1];MAX_SETTING[k]=b[2] end  -- a13-137 stage 5 (see py)
-- a12-110: tput_url = an HTTPS address of safe characters, no quote (see py TPUT_URL)
local function tput_url_ok(v)
  if type(v)~='string' or #v>270 then return false end
  local host,rest=string.match(v,'^https://([%w%.%-]+)(.*)$')
  if host==nil or #host<1 or #host>100 then return false end
  local port,path=string.match(rest,'^:(%d+)(.*)$')
  if port~=nil then
    if #port>5 then return false end
    rest=path
  end
  if rest=='' then return true end
  return #rest<=151 and string.match(rest,'^/[%w%._~/%?=&%%%-]*$')~=nil
end
local NONEMPTY={probe_targets=true,dns_servers=true}  -- Nano F2 r3-X3: an empty list would blind the controller / DNS
local function setting_ok(k,d,v)
  if k=='netwd' then return type(v)=='table' and #v==0 end  -- Opus 22.11 OP-M3: an object (the Python twin: a dict), not an array
  if k=='net_mode' then return type(v)=='table' and #v==0 end  -- critic 107 LOW: an object like the py twin's dict (an array is ignored)
  if k=='tput_url' then return tput_url_ok(v) end  -- a12-110 (see py _same_type)
  if k=='lanes' or k=='ovpn' or k=='stops' then return type(v)=='table' end  -- a12-73 lab gl411: stops is an OBJECT (master, rules), checked by ov_stops  -- stage Б: ovpn values checked by ov_ovpn  -- Ф3: an object (each lane checked by ov_lanes.lane_cfg)
  if type(d)=='table' then
    if type(v)~='table' then return false end
    if NONEMPTY[k] and #v==0 then return false end
    local n=0
    for _ in pairs(v) do n=n+1 end
    if n~=#v then return false end  -- an object, not an array
    for _,x in ipairs(v) do
      if k=='block_steps' then if type(x)~='number' then return false end
      elseif type(x)~='string' then return false end
    end
    return true
  end
  if type(v)~=type(d) then return false end
  if type(d)=='number' then
    if (k=='dns_port' or k=='lane_dns_port') and v~=math.floor(v) then return false end  -- a72d: a port is a whole number (`%d` raises on a fraction)
    return v>=(MIN_SETTING[k] or 0) and v<=(MAX_SETTING[k] or v)
  end
  return true
end

-- a12-82 (read only, the page's server lists; see py status_hosts): the OpenVPN hosts of the copy, each id once
local function status_hosts(model)
  local out,seen={},{}
  for _,e in ipairs(I.ov_entries(model)) do
    for _,s in ipairs(I.ov_hosts(e)) do
      if type(s.id)=='string' and not seen[s.id] then
        seen[s.id]=true
        out[#out+1]={id=s.id,entry=e.id or json.null,name=s.label or s.name or json.null,host=s.host or json.null,country=s.country or json.null,
          enabled=PF.on(s)}
      end
    end
  end
  return out
end

-- a94 B5: what a rule ACTS with now (see py STOPS_NOW / stops_now): {rule id, the settings key}; the OpenVPN keys come from ov_ovpn.cfg_now
local STOPS_NOW={{'handshake_wait','handshake_wait'},{'dead_wait','dead_wait'},{'restart_wait','restart_wait'},{'wan_wait','wan_wait'},
  {'gl_sync_every','gl_sync_every'},{'gl_watch','gl_watch'},{'walk_fresh','walk_fresh'},{'fails_needed','fails_needed'},
  {'block_steps','block_steps'},{'strike_forget','strike_forget'},{'return_after','return_after'},
  {'return_max','return_max'},{'return_flap','return_flap'},{'return_reset','return_reset'},{'switch_hold','hold'},
  {'budget_window','budget_window'},{'budget_optional','budget_optional'},{'budget_return','budget_return'},
  {'budget_lane','budget_lane'},{'restart_every','restart_every'},{'storm','attempts_per_min'},
  {'account_check','check_after'},{'account_pause','account_backoff'},{'first_total','first_total'},
  {'warm_every','warm_every'},{'warm_fresh','warm_fresh'},{'all_dead_gl_after','all_dead_gl_after'},
  {'round_pause','round_pause'},{'bridge_confirm','bridge_confirm'},{'bridge_flap','bridge_flap'},
  {'bridge_flap_window','bridge_flap_window'},{'bridge_budget','bridge_budget'},{'bridge_window','bridge_window'},
  {'bridge_stable','bridge_stable'},{'enable_ovpn_wait','enable_ovpn_wait'},{'enable_ovpn_hosts','enable_ovpn_hosts'},
  {'wan_cold','wan_cold'},{'gl_lan_watch','gl_lan_watch'},{'steady_miss','steady_miss'},  -- a12-107
  {'outage_max','outage_max'}}  -- a12-112 outage
local STOPS_NOW_OVPN={{'ovpn_auth_pause','auth_backoff'},{'ovpn_login_pace','login_pace'},{'ovpn_login_gap','login_gap'},
  {'ovpn_unclean_pause','unclean_pause'},{'ovpn_soft_backoff','soft_backoff'},{'ovpn_soft_window','soft_window'},
  {'ovpn_self_retry','self_retry'},{'ovpn_later_round','later_gap'},{'ovpn_kill_pause','kill_pause'},{'ovpn_stop_wait','stop_wait'},
  {'ovpn_session_gap','session_gap'}}  -- a12-111 sessgap
local function copy_list(v)
  if type(v)~='table' then return v end
  local o={}
  for i,x in ipairs(v) do o[i]=x end
  return o
end
local function stops_now(settings)
  local out={}
  for _,p in ipairs(STOPS_NOW) do
    local v=settings[p[2]]
    if v~=nil and v~=json.null then out[p[1]]=copy_list(v) end
  end
  local oc=require('ov_ovpn').cfg_now(settings.ovpn)
  for _,p in ipairs(STOPS_NOW_OVPN) do
    if oc[p[2]]~=nil then out[p[1]]=copy_list(oc[p[2]]) end
  end
  if type(settings.account_sessions)=='number' and type(settings.sessions_others)=='number' then
    out.session_budget=settings.account_sessions-settings.sessions_others
  end
  return out
end

-- a12-82 (read only, the page's lines table; see py status_holds): the hold of every channel
local function status_holds(model)
  local out={}
  for _,c in ipairs(model.channels or {}) do
    if type(c)=='table' and type(c.id)=='string' then
      local h=Mo.hold_of(c)
      out[#out+1]={channel=c.id,role=c.role or json.null,on=h~=nil,country=h and h.country or json.null,leave=(h and h.leave) and true or false,
        after=h and h.after or json.null}
    end
  end
  return out
end

-- owner 23.11: the product's recovery settings (UCI homensai_vpn.main.*; a value that is not a string = unset) -> the module's controller
-- settings, see py/ov_main.product_map. A key missing from v (unread) is not mentioned in the answer.
local function product_map(v)
  local out={}
  local function str(k) local x=v[k];return type(x)=='string' and x or nil end
  local function num(k,default,lo,hi)
    local x=str(k)
    local n=(x and string.match(x,'^%s*(%d+)%s*$')) and tonumber(string.match(x,'^%s*(%d+)%s*$')) or default
    if n>=lo and n<=hi then return n end
    return default
  end
  if v.recovery_return_policy~=nil then
    local pol=str('recovery_return_policy')
    local member=str('recovery_priority_member')
    if pol=='healthy_primary' then
      out.return_primary='always';out.return_after=num('recovery_primary_stable',120,30,600)
    elseif pol=='priority_channel' and (member==nil or member=='primary') then
      out.return_primary='always';out.return_after=math.max(10,num('recovery_rescue_stable',10,0,60))
    else
      out.return_primary='never'
    end
  end
  if v.server_order~=nil then out.server_order=(str('server_order')=='list') and 'list' or 'fastest' end
  local function off(k) local x=str(k);if x==nil then return false end;x=string.match(x,'^%s*(.-)%s*$');return x=='0' or x=='false' or x=='off' end
  if v.server_first~=nil then out.server_first=off('server_first') and 'off' or 'on' end
  if v.server_first_total~=nil then out.first_total=num('server_first_total',0,10,600) end
  if v.server_warm~=nil then out.warm=off('server_warm') and 'off' or 'on' end
  if v.server_warm_every~=nil then out.warm_every=num('server_warm_every',240,60,1800) end
  if v.server_first_fresh_s~=nil then out.warm_fresh=num('server_first_fresh_s',300,120,900) end
  if v.lanes_character~=nil then
    local chars={}
    local x=str('lanes_character')
    if x then
      for part in string.gmatch((string.gsub(x,',',' ')),'%S+') do
        local lid,name=string.match(part,'^([^:]*):(.*)$')
        if lid and string.match(lid,'^%d+$') and (name=='stable' or name=='normal' or name=='fast') then chars['dst_net'..lid]=name end
      end
    end
    out.lane_chars=chars
  end
  if v.account_sessions_limit~=nil then out.account_sessions=num('account_sessions_limit',10,1,50) end
  if v.account_sessions_other~=nil then out.sessions_others=num('account_sessions_other',S.knob('sessions_others'),0,50) end  -- a12-98 AR-07
  if v.net_freeze_reboot~=nil then
    local x=str('net_freeze_reboot')
    out.netwd_enabled=(x~=nil and string.match(x,'^%s*(.-)%s*$')=='1')
  end
  for _,k in ipairs(OL.KEYS) do  -- a13-137 stage 5 (see py)
    local u=OL.UCI[k]
    if type(v[u])=='string' then out[k]=num(u,OL.SETTINGS[k],OL.BOUNDS[k][1],OL.BOUNDS[k][2]) end
  end
  return out
end

function App.boot_id()  -- the kernel's id of this boot ('' when unreadable), see py boot_id
  return ((E.read_file('/proc/sys/kernel/random/boot_id') or ''):gsub('%s',''))
end

-- security review 111 L-6: the removal journal of store_write (see py FORGET_FILE / forget_strip / forget_finish)
App.FORGET_FILE='secrets.forget.json'
function App.forget_strip(conf,keys)
  local path=conf..'/secrets.prev.json'
  local old=E.read_json(path)
  if type(old)~='table' then return 'none' end
  local hit=false
  for _,k in ipairs(keys) do if old[k]~=nil then hit=true;old[k]=nil end end
  if not hit then return 'none' end
  if next(old)==nil then old=json.decode('{}') end
  return pcall(E.write_bytes,path,json.encode(old),true,'600') and 'clean' or 'failed'
end
function App.forget_finish(conf,m,mp)
  local path=conf..'/'..App.FORGET_FILE
  local j=E.read_json(path)
  if j==nil then return nil end
  local keys={}
  if type(j)=='table' and type(j.keys)=='table' then for _,k in ipairs(j.keys) do if type(k)=='string' then keys[#keys+1]=k end end end
  local state='none'
  if #keys>0 and m~=nil and mp~=nil and m~=mp then state=App.forget_strip(conf,keys) end
  if state~='failed' then pcall(E.remove_durable,path) end
  return state
end
function App.store_back(conf,torn)  -- -> true | false | nil (unreadable), see py _store_back
  local m,merr=E.read_file(conf..'/model.json')
  local mp,perr=E.read_file(conf..'/model.prev.json')
  if merr~=nil or perr~=nil then return nil end  -- a13-149 (Codex 149 #1): unreadable is not «never written» (see py: OSError)
  if m==nil then m=mp end  -- owner 01.12 dup: the cut between the rename and the new model.json (see py)
  local s,serr=E.read_file(conf..'/secrets.json')
  local sp,sperr=E.read_file(conf..'/secrets.prev.json')
  if serr~=nil or sperr~=nil then return nil end
  if m~=nil and mp~=nil then App.forget_finish(conf,m,mp) end  -- security review 111 L-6 (see py)
  if not torn or m==nil or mp==nil or s==nil or sp==nil or m~=mp or s==sp then return false end
  return E.replace_durable(conf..'/secrets.prev.json',conf..'/secrets.json')==true
end
-- Nano indep p2 X2: a copy torn between secrets.json and model.json -> the previous secrets back (see py store_recover)
function App.store_recover(conf)
  -- Fable FR73 #3 + Nano a73-fable X1: a live writer of THIS boot = not torn; a stale mark is removed (see py)
  -- a13-149 (Codex 149 #2): only the stale mark of a store_write that had the previous pair whole says «torn» (see py)
  local wt,werr=E.read_file(conf..'/store.writing')
  if werr~=nil then return false end
  local torn=false
  if wt~=nil then
    local w,b=wt:match('^%s*(%d+)%s+(%S+)')
    if w and tonumber(w)>0 and b==App.boot_id() and E.read_file('/proc/'..w..'/stat')~=nil then return false end
    torn=wt:match('^%s*%S+%s+%S+%s*$')~=nil
  end
  local done=App.store_back(conf,torn)
  if done==nil then return false end
  if wt~=nil then E.remove_durable(conf..'/store.writing') end  -- the mark goes last
  return done
end

local function new_app(conf,ram,out)
  local self=setmetatable({conf=conf,ram=ram,out=out or print,daemon=false,locked=false,gate_t=nil},App)
  os.execute("mkdir -p '"..ram.."' && chmod 700 '"..ram.."'")
  self.ro_busy,self.ro_refused,self.ro_rel_t=false,{},nil  -- a12-107 (see py)
  self.ro_new=self:flash_ro_init()  -- a12-107 (critic M-3): FIRST - the settings and the secrets below come from the RAM shadow
  App.store_recover(conf)  -- Nano indep p2 X2 (see py store_recover)
  local secrets=E.read_json(conf..'/secrets.json')
  self.ctx=E.ctx(conf,ram,type(secrets)=='table' and secrets or {},function(line) self:event(line) end)
  self.settings={}
  for k,v in pairs(SETTINGS) do self.settings[k]=v end
  local s=E.read_json(conf..'/settings.json')
  if type(s)=='table' then
    -- a value of the wrong type is ignored (Nano F2 p3-D5, see py/ov_main._same_type)
    for k,d in pairs(SETTINGS) do if s[k]~=nil and setting_ok(k,d,s[k]) then self.settings[k]=s[k] end end
    for k in pairs(OPTIONAL) do
      local v=s[k]
      local good=type(v)=='table'
      for _,x in ipairs(good and v or {}) do if type(x)~='string' then good=false end end
      if good then self.settings[k]=v end
    end
  end
  self.settings_bad=s==false or (s~=nil and type(s)~='table')
  if self.settings_bad then for k,v in pairs(STRICT) do self.settings[k]=v end end  -- stage A (№22, VPN-OWN-103)
  -- owner 23.11: a key the module's own settings.json sets explicitly is never overridden by the product's settings
  self.lane_chars={}  -- product lane characters {dst_net<id>: character} (product_apply)
  self.glw_t,self.glw0,self.glw_key=nil,nil,nil  -- the GL failover watch (gl_watch)
  self.ptr,self.ptp,self.ptms=false,{},0  -- a12-107 probe: the router-side probe trace (ptrace)
  self.gls_t=nil  -- -73 indep: the last comparison of GL with the module's copy (gl_sync)
  self.prod,self.prod_t={},nil  -- the product settings the daemon follows (status 'product') and when they were read
  self.wan_mtu=nil
  self.wan_devs,self.wan_read={},false  -- a12-97 S-01: the WAN devices seen in this process (App:wan_devs_read; never local / direct)
  self.ready=nil  -- stage A: set by every tick; nil = an owner command computes it (ready_devs)
  self.ov={}  -- stage Б: {OpenVPN member id: ov_ovrun Tunnel} (the processes are children of this daemon)
  self.ovcheck={}  -- {tid: {dev, verdict, code}} the last check of every OpenVPN member
  self.ovjob,self.ovfin={},{}  -- stage B part 2: see py App.__init__ (_ovjob/_ovfin)
  self.ovslot,self.ovclaim,self.ovprobe_seen,self.ovrank={},{},nil,{}  -- a12-111 onesession (see py)
  self.ovwait={}  -- a12-96: {tid: key} the login wait last said by ovpn_action (said once, see py _ovwait)
  self.ovcaps=nil  -- a12-73: the launch of the openvpn binary (App:ovpn_caps)
  self.warm=nil  -- the background check in flight {dev,tunnel,server,pub,t0} (one at a time, see py _warm)
  self.test=nil  -- a12-110: the continuous test {since,cursor,batch,t0} (see py _test)
  self.trans,self.trans_now,self.trans_sm,self.trans_flash,self.trans_dirty=nil,nil,nil,nil,false  -- a12-82: see py App.__init__
  self.tlog_w,self.trans_fw,self.tlog_fresh={},{},false  -- a12-103 flash: see py App.__init__
  self.bt,self.alive_t,self.alive_net,self.alive_ok=nil,nil,nil,false  -- a12-108 tg: see py App.__init__
  self.usb,self.usb_buf,self.usb_hbuf,self.usb_last,self.usb_next=nil,UB.new_buf(),UB.new_buf(),nil,nil  -- a12-107 usb: see py App.__init__
  self.usb_mt,self.usb_sig,self.usb_copied,self.usb_pend,self.usb_copy_t,self.usb_diag_t,self.usb_sett=nil,nil,{},{},nil,nil,nil
  self.usb_mblock={}  -- a12-108 (d): see py _usb_mblock
  self.usb_rec_take,self.usb_rec_since=nil,nil  -- a12-108 (e): see py
  self.usb_bad,self.usb_kinds,self.usb_ksaid,self.usb_ident={},{},{},nil  -- a12-107 failure modes (see py)
  self.usb_writer,self.usb_nseq,self.usb_bseq,self.usb_lostn,self.usb_hung,self.usb_spawn_t=false,0,0,0,false,nil  -- critic H-1 (see py)
  self.usb_badn,self.usb_keys,self.usb_take,self.usb_slows,self.usb_errs,self.usb_errt={},{},0,{},0,nil  -- the failure matrix (see py)
  self.usb_dtake,self.usb_dfile,self.usb_abs_t,self.usb_remind=nil,nil,nil,nil
  self.usb_retry,self.usb_ok_t,self.usb_wchk,self.usb_lost_t,self.usb_sysblk=0,nil,nil,nil,false  -- a12-109 the writer (see py)
  self.usb_pwr,self.usb_pwr_t,self.usb_fix_t=nil,nil,nil
  self.usb_unk,self.usb_prepared,self.usb_btext,self.usb_warn=nil,nil,'',nil  -- 30.11 (a12-110): the stick identity (see py)
  self.usb_kdev,self.usb_kdirty={},{}  -- 30.11 (a12-110): the USB partition each kernel kind named; the writer's dirty partitions (see py)
  self.nl,self.nl_hist,self.nl_obs,self.nl_seen,self.nl_sys,self.nl_smp=nil,nil,nil,false,nil,nil  -- a12-111 stick week (see py)
  self.nl_dirty,self.nl_w,self.nl_hpend=false,nil,false
  self.core_seq,self.last_code,self.usb_stl=0,nil,{}  -- a12-108 «одно ядро данных» (see py)
  self.kit_t,self.kit_t1,self.kit_gen,self.kit_said,self.kit_bad=nil,nil,nil,nil,{}  -- a12-108 the recovery kit (see py)
  self.fw,self.fw_fail=nil,nil  -- a72c B7: the firewall backend of this process (App:fw_backend)
  self.fwct=nil  -- a12-86: does this nft take the original-port DNS deny (see py App._ct)
  self.fwct_fail=nil  -- a12-86 Nano n86dnsct X1: see py App._ct_fail
  self:flash_ro_arm()  -- a12-107: the hook says VPN-OWN-388 now that say() works (see py)
  return self
end

function App:p(name) return self.conf..'/'..name end
function App:r(name) return self.ram..'/'..name end

-- a12-107 (stand -105 E4): THE READ-ONLY FLASH - see py App.flash_ro_init and ov_exec FLASH_RO (VPN-OWN-388 / 389)
App.FLASH_RO_FILE='flash-ro.json'
function App:flash_ro_init()  -- the first step of every process: the state, no hook yet -> 'mount' | nil (see py)
  local R=E.FLASH_RO
  R.on,R.why,R.ram,R.hook=false,nil,self.ram,nil
  local f=io.open(self:r(App.FLASH_RO_FILE),'rb')
  if f then
    f:close()
    E.ro_enter('marker')  -- found by another process of this boot: said there already
    return nil
  end
  local m=io.open(E.MOUNTS,'rb')
  local text=''
  if m then text=m:read('*a') or '';m:close() end
  if E.mounts_ro(text)==true then E.ro_enter('mount');return 'mount' end
  return nil
end
function App:flash_ro_arm()
  E.FLASH_RO.hook=function(why) self:flash_ro_hook(why) end
  if self.ro_new then self:flash_ro_hook(self.ro_new) end
  return E.FLASH_RO.on
end
function App:flash_ro() return E.FLASH_RO.on==true end
function App:flash_ro_enter(why) return E.ro_enter(why) end
function App:flash_ro_hook(why)
  if self.ro_busy then return end
  self.ro_busy=true
  pcall(E.write_json,self:r(App.FLASH_RO_FILE),{t=math.floor(self.ctx:clock()*1000+0.5)/1000,why=why,pid=tonumber((E.read_file('/proc/self/stat') or ''):match('^(%d+)'))},false)
  if E.ro_said(self.ram) then pcall(function() self:say(C('OWN-FLASH-RO'),{{'why',why},{'mode',self:mode()}}) end) end  -- critic L-8
  self.ro_busy=false
end
function App:flash_ro_view()  -- the page's status: nil = writable, else {why, t} (see py)
  if not self:flash_ro() then return nil end
  local mk=E.read_json(self:r(App.FLASH_RO_FILE))
  if type(mk)~='table' then mk={} end
  return {why=type(mk.why)=='string' and mk.why or E.FLASH_RO.why,t=type(mk.t)=='number' and mk.t or nil}
end
function App:flash_ro_refused(action,reason,more)  -- VPN-OWN-389, once per action and reason in a process (critic M-2), or nil (see py)
  if not self:flash_ro() then return nil end
  local code=C('OWN-FLASH-RO-REFUSED')
  local k=tostring(action)..'|'..tostring(reason)
  if self.ro_refused[k] then return code end
  self.ro_refused[k]=true
  local fields={{'action',action},{'reason',reason},{'mode',self:mode()}}
  for _,x in ipairs(more or {}) do fields[#fields+1]=x end
  return self:say(code,fields)
end
function App:owner_write_refused(what)  -- a12-107 (Nano integ107 X1): an owner's save that must persist -> VPN-OWN-389 or nil (see py)
  if not self:flash_ro() then E.ro_undo_arm() end
  return self:flash_ro_refused(what,'owner-write')
end
function App:owner_write_lost(what,kept)  -- a13-149 (Codex 149 #4): the flash turned read-only at the owner's very write (see py)
  if not self:flash_ro() then return nil end
  E.ro_undo()
  if kept() then return nil end
  local wt=E.read_file(self:p('store.writing'))
  if wt~=nil then App.store_back(self.conf,wt:match('^%s*%S+%s+%S+%s*$')~=nil) end  -- the pair back whole (see py)
  self:secrets_reload()
  return self:flash_ro_refused(what,'owner-write')
end
App.RO_RELEASE_EVERY=10
function App:flash_ro_release(by)  -- critic M-1: the RAM-only end of a return when GL's own VPN answers (see py)
  if not self:flash_ro() then return nil end
  self.ro_rel_t=self.ctx:clock()
  local b=self:gl_backup_read()
  local taken=self:gl_ro_taken(b)  -- critic 107 HIGH-1: never while anything of GL is left taken (see py)
  if #taken>0 then
    self:flash_ro_refused('return-gl',by,{{'gl',table.concat(taken,',')}})
    return nil
  end
  local devs={}
  if type(b)=='table' then
    devs=P.gl_carriers(b) or {}
    if #devs==0 then for _,c in ipairs(type(b.up)=='table' and b.up or {}) do if type(c)=='string' then devs[#devs+1]=c end end end
  end
  if #devs==0 then
    local f=self:gl_facts(true)
    local auto=type(f.auto)=='table' and f.auto or {}
    for _,n in ipairs(type(f.names)=='table' and f.names or {}) do if auto[n]~='0' then devs[#devs+1]=n end end
    table.sort(devs)
  end
  local argv=P.gl_hold_cmd(devs,self.settings.probe_targets)
  if argv==nil then return nil end
  local rc,out=self.ctx:run(argv,nil,nil,P.gl_hold_budget(devs,self.settings.probe_targets))
  local a=P.gl_hold_read(rc==0 and out or '')
  if a==nil or not a.ready then return nil end
  self:remove_ours(self:model() or {channels={},tunnels={}})
  self:dns_stop()
  self:set_mode('off')  -- the RAM shadow (the flash is read-only)
  self:guard_lift('flash-ro')
  self:walk_clear()
  return self:say(C('OWN-GL-HOLD-CONFIRMED'),{{'by',by},{'dev',a.ready},{'flash','ro'}})
end
-- nanohigh (Nano A-hunt H07/H08): the RO-idle daemon's look at the kill switch every RO_RELEASE_EVERY s - our nft table (or, under the
-- iptables backend, our hooks) gone -> the kill switch of the applied state again (killswitch_rearm, no flash write), see py
function App:flash_ro_guard()
  local model=self:model()
  if model==nil then return nil end
  local o=self:kernel(model).observed
  if o==nil or (o.nft_present and o.nft_broken~=true and (self:fw_backend()~='ipt' or o.ipt_hooked)) then return nil end  -- a13-137 C2
  return self:killswitch_rearm(o.nft_broken==true)  -- a13-137 R11: a broken one rebuilt
end
function App:flash_ro_idle()  -- alive, never a procd crash loop; the RAM-only end of the return when GL's VPN answers (see py)
  while true do
    local m=self:mode()
    if m=='on' or m=='off' then return C('OWN-FLASH-RO') end
    self:heartbeat(true)
    if self.ro_rel_t==nil or self.ctx:clock()-self.ro_rel_t>=App.RO_RELEASE_EVERY then
      self.ro_rel_t=self.ctx:clock()
      if self:lock(5) then
        local ok,err=pcall(function()
          local m2=self:mode();if m2~='on' and m2~='off' then self:flash_ro_release('flash-ro-'..m2) end
          m2=self:mode();if m2~='on' and m2~='off' then self:flash_ro_guard() end  -- nanohigh H07: the kill switch checked while idle (see py)
        end)
        self:unlock()
        if not ok then error(err,0) end
      end
    else
      self.ctx:sleep(math.max(math.min(self.settings.tick,App.RO_RELEASE_EVERY),1))
    end
  end
end

function App:event(line)
  local path=self:r('events.log')
  local f=io.open(path,'rb')
  if f then
    local size=f:seek('end');f:close()
    if size and size>EVENTS_MAX then os.rename(path,path..'.1') end
  end
  f=io.open(path,'ab')
  if f then f:write(string.format('%.3f %s\n',self.ctx:clock(),line));f:close() end
  if self:usb_takes() then  -- a12-107 usb: the mirror (wall + uptime, see py)
    pcall(function()
      local w=self.ctx:wall()
      UB.buf_add(self.usb_buf,string.format('%d %.3f %s\n',(type(w)=='number' and w>0) and math.floor(w) or 0,self.ctx:clock(),line))
    end)
  end
end

function App:say(code,fields)
  self.last_code=code  -- a12-108: the core snapshot names the last code
  local line=J.line(code,fields or {})
  self:event(line)
  self:glog_put('E',line)  -- a12-111 glog: every line of every process into the state journal (see py)
  if self.nl~=nil and NL.wants(self.nl,code) then  -- a12-111 stick week: a step of the open loss episodes; a13-143: + a PRE line (see py)
    if pcall(NL.feed,self.nl,self.ctx:clock(),code,fields or {}) then self.nl_dirty=true end
  end
  if self.trans~=nil then pcall(App.trans_feed,self,code,fields or {}) end  -- a12-82: the statistics never break the module
  self.out(line)
  local okn,told=pcall(App.notice,self,code,fields or {})  -- a full tmpfs never breaks a command
  self.last_told=okn and told or nil  -- critic -110 M-5: the kind told (queued for Telegram) or nil (see py)
  pcall(App.stop_note,self,code,fields or {})
  return code
end

function App:probe_note(code,fields)
  local ok,err=pcall(self.say,self,code,fields)
  if not ok then pcall(self.event,self,'probe-note '..code..' '..tostring(err)) end
  return ok
end
-- a12-107 usb: the logs on a USB stick (ov_usb; see py App.usb_* - the same rules, the same files, the same codes). Critic H-1: the daemon
-- never touches the stick (RAM spool <ram>/usb-spool/ only); the writer process `usb-writer <daemon pid>` writes, reports its state with a
-- heartbeat (<ram>/usb.json) and its codes (<ram>/usb-notes/). C-1: the writer never follows a link on the stick (lstat of every node).
App.USB_MOUNTS='/proc/mounts'
App.USB_PARTS='/proc/partitions'
App.USB_HOST='/proc/sys/kernel/hostname'
App.USB_ROOTS=UB.ROOTS
App.USB_FILE='usb.json'
App.USB_CMD='usb-cmd.json'
App.USB_WPID='usb-writer.pid'
App.USB_SPOOL='usb-spool'
App.USB_NOTES='usb-notes'
App.USB_DFILE='usb-d.json'
App.USB_PREP='usb-prepare.json'
App.USB_DEVDIR='/dev'
App.USB_SYSDIR='/sys'
App.REREAD_WAIT=20
App.USB_SWAPS='/proc/swaps'  -- critic 108 M-4 (see py)
App.KIT_SRC='/usr/lib/homensai-ov/recovery'
App.OPKG_CONTROL='/usr/lib/opkg/info/homensai-auto-vpn.control'
App.IPK_DIR='/tmp'
App.USB_BOARD='/tmp/sysinfo/board_name'
App.USB_GLVER='/etc/glversion'
local okx,nx=pcall(require,'nixio')
if not (okx and type(nx)=='table') then nx=nil end
App.usb_nixio=nx  -- tests set nil (the image has none; the router's LuCI ships it)
local function usb_unsafe(why) return {usb=true,unsafe=true,name='UNSAFE',why=why} end
local function usb_err(msg,num) return {usb=true,name=UB.err_name(num,msg)} end
local function usb_try(v,msg,num) if v==nil then error(usb_err(msg,num),0) end;return v end
local function usb_ename(e) if type(e)=='table' and e.usb then return e.name end;return UB.err_name(nil,tostring(e)) end
local function usb_ls(d)  -- the names of a RAM directory (spool / notes), sorted; never a stick path
  local out={}
  local x=App.usb_nixio
  if x and x.fs and x.fs.dir then
    local ok,it=pcall(x.fs.dir,d)
    if ok and it then for n in it do if UB.batch_ok(n) then out[#out+1]=n end end end
  else
    local p=io.popen("ls -1 '"..d.."' 2>/dev/null")
    if p then for n in p:lines() do if UB.batch_ok(n) then out[#out+1]=n end end;p:close() end
  end
  table.sort(out)
  return out
end
local function usb_mkram(d) os.execute("mkdir -p '"..d.."' 2>/dev/null") end
local function usb_lsx(d)  -- the names of a stick folder (nixio only: the writer never runs without it)
  local out={}
  local x=App.usb_nixio
  if x and x.fs and x.fs.dir then
    local ok,it=pcall(x.fs.dir,d)
    if ok and it then for n in it do out[#out+1]=n end end
  end
  table.sort(out)
  return out
end
function App:usb_flash_now() return self.usb==nil or self.usb.target=='internal' end
-- ---- the writer side ----
function App:usb_say(code,fields)
  if not self.usb_writer then return self:say(code,fields) end
  self.usb_nseq=self.usb_nseq+1
  pcall(function()
    usb_mkram(self:r(App.USB_NOTES))
    E.write_json(self:r(App.USB_NOTES)..'/'..UB.batch_name(self.ctx:clock(),self.usb_nseq),{code,fields},false)
  end)
  return code
end
function App:usb_free(d)
  local x=App.usb_nixio
  if x and x.fs and x.fs.statvfs then
    local ok,s=pcall(x.fs.statvfs,d)
    if ok and type(s)=='table' and type(s.bavail)=='number' and type(s.frsize)=='number' then return math.floor(s.bavail*s.frsize/1048576) end
  end
  return nil
end
function App:usb_total(d)
  local x=App.usb_nixio
  if x and x.fs and x.fs.statvfs then
    local ok,s=pcall(x.fs.statvfs,d)
    if ok and type(s)=='table' and type(s.blocks)=='number' and type(s.frsize)=='number' then return math.floor(s.blocks*s.frsize/1048576) end
  end
  return nil
end
function App:usb_labels()  -- `block info` (the partition labels, matrix M-012)
  local rc,out=self.ctx:run({'block','info'})
  if rc==0 and type(out)=='string' then return out end
  return ''
end
function App:usb_timer() return self.ctx:clock() end  -- the budgets' clock (tests replace it)
-- matrix M-128: the Lua writer works only with nixio (lstat / mkdir / fsync without a shell); without it no stick is used (400 why=tool)
function App:usb_lstat(p)  -- {type,dev,nlink,size} of p itself (never followed) or nil (absent)
  local x=App.usb_nixio
  local s=x.fs.lstat(p)
  if not s then return nil end
  local t=(s.type=='dir' or s.type=='reg' or s.type=='lnk') and s.type or 'other'
  return {type=t,dev=s.dev,nlink=s.nlink,size=s.size,ino=s.ino}
end
function App:usb_node(p,want,dev,absent_ok)
  local st=self:usb_lstat(p)
  local why=UB.check_node(st,dev,want)
  if why=='absent' and absent_ok~=false then return nil end
  if why~='ok' then error(usb_unsafe(why),0) end
  return st
end
local function nx_err_early(c1,c2) return usb_err(type(c2)=='string' and c2 or tostring(c1),type(c1)=='number' and c1 or nil) end
function App:usb_base(mount,sub)  -- every level re-checked from the mount before each use (the Lua io lib has no openat; see py, M-126)
  if not UB.path_ok(mount) or not UB.path_ok('/'..sub) then error(usb_unsafe('path'),0) end
  local top=self:usb_lstat(mount)
  if top==nil then error(usb_err('No such file or directory',2),0) end  -- a12-109: as the py twin (os.open = ENOENT)
  if top.type~='dir' then error(usb_unsafe('mount'),0) end
  local dev,p=top.dev,mount
  local new,old=mount..'/'..UB.TOP,mount..'/'..UB.LEGACY_TOP  -- owner 29.11 14:05 (see py)
  if string.match(sub,'^[^/]+')==UB.TOP and self:usb_node(new,'dir',dev)==nil and self:usb_node(old,'dir',dev)~=nil then
    usb_try(os.rename(old,new))
  end
  for part in string.gmatch(sub,'[^/]+') do
    p=p..'/'..part
    if self:usb_node(p,'dir',dev)==nil then
      -- a12-109 (stand -108 30.11: no folder ever made, every look 397 error=write): nixio reads a mode as the decimal digits of the
      -- octal mode (755 = rwxr-xr-x); 493 (= 0755 in decimal) raised «bad argument #2» at every look
      local okm,c1,c2=App.usb_nixio.fs.mkdir(p,755)
      if not okm and self:usb_lstat(p)==nil then error(nx_err_early(c1,c2),0) end
      self:usb_node(p,'dir',dev,false)
    end
  end
  return p,dev
end
local function usb_sync(path)  -- the file's data on the stick (nixio fsync; never a global sync - matrix M-099..M-102)
  local x=App.usb_nixio
  if x and x.open then local h=x.open(path,'r');if h then h:sync();h:close() end end
end
-- critic 108 (Nano integ108 X1): a stick file is opened by nixio and checked AFTER the open - the opened file (fstat) must be the
-- regular file the path names now (lstat: one link, the stick's device, the same inode): a link planted between the check and the open is
-- refused before a byte is written or read; a new file is created with O_EXCL (never through a link). (The Lua io lib has no O_NOFOLLOW.)
local function nx_err(c1,c2) return usb_err(type(c2)=='string' and c2 or tostring(c1),type(c1)=='number' and c1 or nil) end
function App:usb_fopen(path,dev,how)  -- how: 'new' | 'append' | 'read'
  local x=App.usb_nixio
  local fh,c1,c2
  if how=='new' then fh,c1,c2=x.open(path,x.open_flags('wronly','creat','excl'),644)  -- a12-109: nixio mode digits (644 = rw-r--r--; 420 was r---w----)
  elseif how=='append' and self:usb_lstat(path)==nil then fh,c1,c2=x.open(path,x.open_flags('wronly','creat','excl','append'),644)
  elseif how=='append' then fh,c1,c2=x.open(path,x.open_flags('wronly','append'))
  else fh,c1,c2=x.open(path,'r') end
  if not fh then error(nx_err(c1,c2),0) end
  local fs,ls=fh:stat(),self:usb_lstat(path)
  if type(fs)~='table' or ls==nil or ls.type~='reg' or ls.dev~=dev or ls.nlink~=1 or fs.dev~=ls.dev or fs.ino~=ls.ino then
    fh:close()
    error(usb_unsafe('link'),0)
  end
  return fh
end
local function usb_fread(fh,cap)  -- the whole file in 64 KiB reads; over cap bytes = nil (never a large file in memory)
  local parts,n=({}),0
  while true do
    local s=fh:read(65536)
    if not s or s=='' then break end
    n=n+#s
    if cap and n>cap then fh:close();return nil end
    parts[#parts+1]=s
  end
  fh:close()
  return table.concat(parts)
end
function App:usb_write_file(path,dev,mode,data)  -- a regular file on the stick, never through a link (lstat before, fstat = lstat after the open)
  self:usb_node(path,'reg',dev)
  local fh=self:usb_fopen(path,dev,(mode=='ab') and 'append' or 'new')
  local pos=1
  while pos<=#data do
    local n,c1,c2=fh:write(string.sub(data,pos,pos+65535))
    if not n then fh:close();error(nx_err(c1,c2),0) end
    pos=pos+n
  end
  local sok,s1,s2=fh:sync()  -- a13-158 (Codex): a failed sync is a failed write
  fh:close()
  if not sok then error(nx_err(s1,s2),0) end
  self:usb_node(path,'reg',dev,false)
end
function App:usb_probe(base,dev)
  local ok,e=pcall(function()
    local path=base..'/'..UB.PROBE
    if self:usb_node(path,'reg',dev)~=nil then usb_try(os.remove(path)) end
    self:usb_write_file(path,dev,'wb','homensai\n')
    self:usb_node(path,'reg',dev,false)
    local s=usb_fread(self:usb_fopen(path,dev,'read'),4096)
    usb_try(os.remove(path))
    if s~='homensai\n' then error(usb_err('EIO'),0) end
  end)
  if ok then return nil end
  if type(e)~='table' or not e.usb then error(e,0) end  -- a12-109: not a stick error = an internal error (M-032, 408; see py)
  return usb_ename(e)
end
function App:usb_state(st,code)
  st.lost=self.usb_lostn;st.take=self.usb_take;st.errs=self.usb_errs
  if code~=nil then st.code=code elseif type(self.usb)=='table' and self.usb.code then st.code=self.usb.code end
  self.usb=st
  self:usb_beat()
  return st
end
function App:usb_beat()
  local st=type(self.usb)=='table' and self.usb or {target='internal',why='starting'}
  local out={}
  for _,k in ipairs(UB.KEPT) do out[k]=st[k] end
  out.errs=self.usb_errs
  out.hb=self.ctx:clock()
  if st.target=='usb' then out.ok=self.usb_ok_t;out.pwr=(self.usb_pwr or {}).state;out.fix=self.usb_fix_t end  -- a12-109 (see py)
  pcall(E.write_json,self:r(App.USB_FILE),out,false)
  local base=(st.target=='usb' and type(st.base)=='string') and st.base or nil
  if base~=self.usb_mbase then  -- the stick in use for the server-list restore (RAM only, on change; see py)
    if base==nil then os.remove(self:r(UB.USB_MIRROR)) else pcall(E.write_json,self:r(UB.USB_MIRROR),{base=base},false) end
    self.usb_mbase=base
  end
end
function App:usb_hold(key,now)  -- 5 -> 20 min in a row, never longer (M-011, owner 01.12, see py)
  local n=(self.usb_badn[key] or 0)+1
  self.usb_badn[key]=n
  self.usb_bad[key]=now+UB.hold_for(n)
  return n
end
function App:usb_marked(cands)  -- M-012 (see py)
  local out={}
  for _,c in ipairs(cands) do
    for _,top in ipairs({UB.TOP,UB.LEGACY_TOP}) do
      local ok,st=pcall(App.usb_lstat,self,c.dir..'/'..top)
      if ok and st and st.type=='dir' then out[#out+1]=c.dir;break end
    end
  end
  return out
end
function App:usb_trytest(picked,sub)  -- M-059: a slow first test is repeated once (see py _usb_try)
  local err,dt
  for _=1,2 do
    local t0=self:usb_timer()
    local base,dev
    local ok,e=pcall(function() base,dev=self:usb_base(picked.dir,sub) end)
    if not ok and (type(e)~='table' or not e.usb) then error(e,0) end  -- a12-109 (see usb_probe)
    if ok then err=self:usb_probe(base,dev) else err=usb_ename(e) end
    dt=self:usb_timer()-t0
    if err~=nil or dt<=UB.PROBE_SLOW then break end
  end
  return err,dt
end
function App:usb_detect(now)  -- see py usb_detect
  local sett=UB.setting(self.settings.usb_logs)
  self.usb_sett=sett
  local prev=self.usb
  local picked,why,sub,odd,dt,lerr=nil,'off',nil,nil,nil,nil
  local disks,kitc=nil,nil
  if sett~=0 then
    local text=E.read_file(App.USB_MOUNTS) or ''
    local all=UB.mounts(text,App.USB_ROOTS)
    self.usb_sig=UB.signature(all)
    self.usb_keys={}
    for _,c in ipairs(all) do self.usb_keys[#self.usb_keys+1]=c.dev..' '..c.dir end
    local cands,unsafe={},{}
    for _,c in ipairs(all) do if UB.path_ok(c.dir) then cands[#cands+1]=c else unsafe[#unsafe+1]=c end end
    if App.usb_nixio==nil then
      if #all>0 then why,odd='tool',all[1] else why='none' end
    else
      local cur=(type(prev)=='table' and prev.target=='usb') and prev.dir or nil
      local okc,rw={},{}
      for _,c in ipairs(cands) do if (self.usb_bad[c.dev..' '..c.dir] or 0)<=now and not self:usb_dead(c.dev) then okc[#okc+1]=c end end
      local ptext=E.read_file(App.USB_PARTS) or ''
      self.usb_btext=(#okc>0 or #UB.parts(ptext)>0) and self:usb_labels() or ''  -- a12-110: + the UUIDs of the identity
      local labs=UB.labels(self.usb_btext)
      local devs={}
      for _,c in ipairs(all) do devs[#devs+1]=c.dev end
      self:usb_stick_gone(devs)  -- a12-110: a refused / unknown stick that was removed is forgotten (see py)
      disks=UB.disks(ptext,labs)  -- a12-108 (see py)
      for _,dk in ipairs(disks) do dk.id=self:usb_disk_id(dk.name) end  -- critic 108 H-2 (see py)
      local rwc={}
      for _,c in ipairs(cands) do if not c.ro then rwc[#rwc+1]=c end end
      kitc=UB.roles(rwc,labs).kit
      local datac=okc
      if #okc>1 then datac={};for _,c in ipairs(okc) do if labs[c.dev]~=UB.KIT_LABEL then datac[#datac+1]=c end end end
      local frees={}
      for _,c in ipairs(datac) do if not c.ro then frees[c.dir]=self:usb_free(c.dir);rw[#rw+1]=c end end
      picked,why=UB.pick(datac,frees,nil,cur,self:usb_marked(rw),labs)
      if why=='none' and #okc<#cands then why='held' end
      if why=='ro' then for _,c in ipairs(cands) do if c.ro and odd==nil then odd=c end end end
      if why=='none' and #unsafe>0 then why,odd='unsafe',unsafe[1]
      elseif why=='none' then
        local fr,un=UB.foreign(text),UB.unmounted(UB.parts(E.read_file(App.USB_PARTS) or ''),text)
        if #fr>0 then why,odd='fs',fr[1]
        elseif #un>0 then why,odd='unmounted',{dev='/dev/'..un[1]} end
      end
      if picked~=nil and picked.dir~=cur then  -- 30.11 (a12-110): an unknown stick is not used (see py)
        local blocked=self:usb_stick_check(picked,now)
        if blocked~=nil then return blocked end
      end
      if picked~=nil and picked.dir~=cur then  -- 30.11 (a12-110): a dirty stick of ours is checked before it is taken (see py)
        local checking=self:usb_fsck_start(picked,labs,now)
        if checking~=nil then return checking end
      end
      if picked~=nil then
        sub=UB.TOP..'/'..UB.host_dir(E.read_file(App.USB_HOST) or '')
        local err
        err,dt=self:usb_trytest(picked,sub)
        lerr=err
        local key=picked.dev..' '..picked.dir
        if err=='UNSAFE' then
          self:usb_hold(key,now)
          odd,picked,why=picked,nil,'unsafe'
        elseif err~=nil then
          picked=nil
          why=(UB.fail_kind(err)=='full') and 'small' or 'write'
        elseif dt>UB.PROBE_SLOW then
          self:usb_hold(key,now)
          odd,picked,why=picked,nil,'slow'
        end
      end
    end
  end
  if picked==nil and sett~=0 and type(prev)=='table' and prev.target=='usb' and self:usb_dead(prev.dev) then
    return self:usb_watch_lost('gone',nil,now)  -- a12-109 (see py)
  end
  local dec=UB.decide(sett,picked,why,prev)
  local st={target=dec.target,why=dec.why}
  if sett~=0 then st.disks=disks;st.kit=kitc and kitc.dir or nil end
  if picked~=nil then st.dir=picked.dir;st.base=picked.dir..'/'..sub;st.sub=sub;st.dev=picked.dev;st.fs=picked.fs;st.free_mb=picked.free end
  local code=nil
  odd=odd or {}
  if picked~=nil and (dec.say=='OWN-USB-USED' or not (type(prev)=='table' and prev.target=='usb')) then
    local key=picked.dev..' '..picked.dir
    self.usb_take=self.usb_take+1  -- M-014 (see py)
    self.usb_tt=now
    self.usb_slows={}
    if (self.usb_badn[key] or 0)==0 then  -- M-011: a stick taken again after a hold is not said again
      code=self:usb_say(C('OWN-USB-USED'),{{'dir',sub},{'dev',picked.dev},{'fs',picked.fs},{'free',picked.free}})
      local idn=UB.ident(picked,self:usb_total(picked.dir))
      if self.usb_ident~=nil and idn~=self.usb_ident then self:usb_say(C('OWN-USB-CHANGED'),{{'dev',picked.dev},{'fs',picked.fs},{'dir',sub}}) end
      self.usb_ident=idn
      if picked.fs=='fuseblk' then self:usb_say(C('OWN-USB-NTFS-FUSE'),{{'dev',picked.dev},{'dir',sub}}) end
      if self.usb_lost_t~=nil then  -- a12-109 (see py; M-011: not after a hold)
        self:usb_say(C('OWN-USB-BACK'),{{'after',(now>=self.usb_lost_t) and math.floor(now-self.usb_lost_t) or nil},
          {'was',type(prev)=='table' and prev.code or nil},{'dev',picked.dev}})
      end
    end
    self.usb_ok_t,self.usb_wchk,self.usb_lost_t=now,now,nil  -- a12-109 (see py)
    self:usb_pwr_take(picked,now)
  elseif dec.say=='OWN-USB-LOST' then code=self:usb_say(C('OWN-USB-LOST'),{{'error',why},{'errno',lerr},{'where','look'}})
  elseif dec.say=='OWN-USB-FULL' then code=self:usb_say(C('OWN-USB-FULL'),{{'free',nil},{'need',UB.MIN_TAKE}})
  elseif dec.say=='OWN-USB-MISSING' then code=self:usb_say(C('OWN-USB-MISSING'),{{'why',why}})
  elseif dec.say=='OWN-USB-UNSUPPORTED' then code=self:usb_say(C('OWN-USB-UNSUPPORTED'),{{'why',why},{'dev',odd.dev},{'fs',odd.fs}})
  elseif dec.say=='OWN-USB-READONLY' then code=self:usb_say(C('OWN-USB-READONLY'),{{'dev',odd.dev},{'fs',odd.fs}})
  elseif dec.say=='OWN-USB-SLOW' then
    code=self:usb_say(C('OWN-USB-SLOW'),{{'seconds',dt and math.floor(dt*10+0.5)/10 or nil},{'where','test'},{'fs',odd.fs}})
  end
  if picked==nil then  -- a12-109 (see py)
    if type(prev)=='table' and prev.target=='usb' then
      self:usb_pwr_release()
      if self.usb_lost_t==nil then self.usb_lost_t=now end
    elseif why=='write' and self.usb_lost_t==nil then self.usb_lost_t=now end
    if sett~=0 and UB.RETRY_WHY[why] then
      self.usb_retry=self.usb_retry+1
      self.usb_next=now+UB.retry_after(self.usb_retry)
    else self.usb_retry=0 end
  else self.usb_retry=0 end
  return self:usb_state(st,code)
end
function App:usb_kernel(now)  -- see py usb_kernel
  local kinds=self.usb_kinds
  self.usb_kinds={}
  local due=false
  local cur=type(self.usb)=='table' and self.usb or {}
  for _,k in ipairs(kinds) do
    if UB.KINDS_EXTRA[k] then self.usb_wchk=nil end  -- a12-109: a USB device left (see py)
    if UB.KMSG_CODE[k] then
      local last=self.usb_ksaid[k]
      local code=nil
      if last==nil or now-last>=UB.KMSG_GAP or now<last then
        self.usb_ksaid[k]=now
        code=self:usb_say(C(UB.KMSG_CODE[k]),{{'kind',k},{'dev',self.usb_kdev[k] or cur.dev}})  -- 30.11 (a12-110): the line's partition
      end
      if UB.LEAVE[k] and cur.target=='usb' then
        self:usb_hold(cur.dev..' '..cur.dir,now)
        self:usb_pwr_release()  -- a12-109
        if self.usb_lost_t==nil then self.usb_lost_t=now end
        local sett=UB.setting(self.settings.usb_logs)
        self:usb_state({target=(sett==2) and 'ram' or 'internal',why='held'},code)
        cur=self.usb
      end
      if k=='fserr' or k=='power' or k=='dirty' then due=true end  -- 30.11 (a12-110): + dirty (see py)
    end
  end
  self.usb_kdev={}
  return due
end
function App:usb_fail(name,where)  -- see py usb_fail (M-011)
  local full=UB.fail_kind(name)=='full'
  local sett=UB.setting(self.settings.usb_logs)
  local cur=type(self.usb)=='table' and self.usb or {}
  local now=self.ctx:clock()
  local n=cur.dev and self:usb_hold(cur.dev..' '..tostring(cur.dir),now) or 1
  self:usb_pwr_release()  -- a12-109 (see py)
  if self.usb_lost_t==nil then self.usb_lost_t=now end
  local st,code
  if name=='UNSAFE' then
    st={target=(sett==2) and 'ram' or 'internal',why='unsafe'}
    if n==1 then code=self:usb_say(C('OWN-USB-UNSUPPORTED'),{{'why','unsafe'},{'dev',cur.dev},{'fs',cur.fs},{'where',where}}) end
  elseif full then
    st={target=(sett==2) and 'ram' or 'internal',why='small'}
    if n==1 then code=self:usb_say(C('OWN-USB-FULL'),{{'free',0},{'need',UB.MIN_TAKE},{'error',name},{'where',where}}) end
  else
    st={target=(sett==2) and 'ram' or 'internal',why='write'}
    if n==1 then code=self:usb_say(C('OWN-USB-LOST'),{{'error',name},{'where',where}}) end
  end
  self.usb_next=now+UB.DETECT_EVERY
  return self:usb_state(st,code)
end
-- ---- a12-109 the stick WATCHDOG (see py usb_dead .. usb_watch_lost): in the writer only, never in the daemon ----
local function usb_isdir(p) local f=io.open(p..'/.','r');if f then f:close();return true end;return false end
local function usb_dname(p) return string.match(p,'^(.*)/[^/]*$') or '' end
local function usb_text(p) return E.read_file(p) or '' end
local function usb_trim(v) return (string.match(v or '','^%s*(.-)%s*$')) end
function App:usb_dead(dev)
  local disk=UB.disk_of(dev)
  return disk~=nil and usb_isdir(App.USB_SYSDIR..'/block') and not usb_isdir(App.USB_SYSDIR..'/block/'..disk)
end
function App:usb_sys_write(path,value)
  local f=io.open(path,'w')
  if not f then return false end
  local ok=f:write(value..'\n')
  local okc=f:close()
  return ok~=nil and okc~=nil and okc~=false
end
function App:usb_pwr_take(picked,now)
  self.usb_pwr=nil
  local disk=UB.disk_of(picked.dev)
  local base=App.USB_SYSDIR..'/block/'..tostring(disk)
  self.usb_sysblk=disk~=nil and usb_isdir(base)
  if not self.usb_sysblk then return end
  local top=self:usb_realpath(App.USB_SYSDIR)
  local p=self:usb_realpath(base..'/device')
  if not top or not p then return end
  local found=false
  for _=1,8 do
    p=usb_dname(p)
    if string.sub(p,1,#top+1)~=top..'/' or not string.find(p,'/usb',1,true) then return end
    if E.read_file(p..'/idVendor')~=nil and E.read_file(p..'/power/control')~=nil then found=true;break end
  end
  if not found then return end
  local saved=E.read_json(self:r(UB.PWR_FILE))
  local prev=(type(saved)=='table' and saved.path==p..'/power/control') and saved.prev or nil
  if prev~='auto' and prev~='on' then prev=nil end
  self.usb_pwr={path=p..'/power/control',dir=p,prev=prev,state='on'}
  self:usb_pwr_check(now)
end
function App:usb_pwr_check(now)
  local pw=self.usb_pwr
  if not pw then return end
  if not UB.pwr_fix(usb_text(pw.path)) then return end
  if pw.prev==nil then
    pw.prev='auto'
    pcall(E.write_json,self:r(UB.PWR_FILE),{path=pw.path,prev='auto'},false)
  end
  local ok=self:usb_sys_write(pw.path,'on')
  pw.state=ok and 'set' or 'fail'
  self.usb_fix_t=now
  if self.usb_pwr_t==nil or now-self.usb_pwr_t>=UB.SLEEP_GAP or now<self.usb_pwr_t then
    self.usb_pwr_t=now
    local delay=usb_trim(usb_text(pw.dir..'/power/autosuspend_delay_ms'))
    local status=string.sub(usb_trim(usb_text(pw.dir..'/power/runtime_status')),1,16)
    self:usb_say(C('OWN-USB-AUTOSUSPEND'),{{'dev',string.match(pw.dir,'([^/]+)$')},
      {'delay',string.match(delay,'^%-?%d+$') and #delay<=10 and tonumber(delay) or nil},{'status',status~='' and status or nil},
      {'set',ok and 'on' or 'failed'}})
  end
end
function App:usb_pwr_release()
  local pw=self.usb_pwr
  self.usb_pwr=nil
  local saved=E.read_json(self:r(UB.PWR_FILE))
  local path=(pw and pw.path) or (type(saved)=='table' and saved.path) or nil
  local prev=(pw and pw.prev) or (type(saved)=='table' and saved.prev) or nil
  local top=self:usb_realpath(App.USB_SYSDIR)
  if type(path)=='string' and (prev=='auto' or prev=='on') and string.sub(path,-14)=='/power/control' and top
      and string.sub(path,1,#top+1)==top..'/' and E.read_file(path)~=nil then
    self:usb_sys_write(path,prev)
  end
  if saved~=nil then os.remove(self:r(UB.PWR_FILE)) end
end
function App:usb_watch(now)
  local cur=type(self.usb)=='table' and self.usb or {}
  if cur.target~='usb' or not cur.dev or not cur.sub then return end
  if self.usb_wchk==nil or now-self.usb_wchk>=UB.WATCH_CHECK or now<self.usb_wchk then
    self.usb_wchk=now
    local disk=UB.disk_of(cur.dev)
    if self.usb_sysblk and disk then
      local base=App.USB_SYSDIR..'/block/'..disk
      local gone=UB.dev_gone(usb_isdir(base),usb_text(base..'/device/state'))
      if gone~=nil then return self:usb_watch_lost(gone,nil,now) end
    end
    self:usb_pwr_check(now)
  end
  if self.usb_ok_t~=nil and now-self.usb_ok_t>=0 and now-self.usb_ok_t<UB.WATCH_EVERY then return end
  local t0=self:usb_timer()
  local base,dev
  local ok,e=pcall(function() base,dev=self:usb_base(cur.dir,cur.sub) end)
  if not ok and (type(e)~='table' or not e.usb) then error(e,0) end
  local err
  if ok then err=self:usb_probe(base,dev) else err=usb_ename(e) end
  local dt=self:usb_timer()-t0
  if err=='UNSAFE' or (err~=nil and UB.fail_kind(err)=='full') then return self:usb_fail(err,'watch') end
  if err~=nil then return self:usb_watch_lost('io',err,now) end
  self.usb_ok_t=now
  self.usb_slows[#self.usb_slows+1]=dt>UB.FLUSH_SLOW
  while #self.usb_slows>3 do table.remove(self.usb_slows,1) end
  if UB.slow_rule(self.usb_slows) then
    local n=self:usb_hold(cur.dev..' '..cur.dir,now)
    local code=nil
    if n==1 then code=self:usb_say(C('OWN-USB-SLOW'),{{'seconds',math.floor(dt*10+0.5)/10},{'where','watch'},{'fs',cur.fs}}) end
    self:usb_pwr_release()
    if self.usb_lost_t==nil then self.usb_lost_t=now end
    local sett=UB.setting(self.settings.usb_logs)
    self:usb_state({target=(sett==2) and 'ram' or 'internal',why='slow'},code)
  end
end
function App:usb_watch_lost(why,err,now)
  local cur=type(self.usb)=='table' and self.usb or {}
  local n=1
  if why=='io' and cur.dev then n=self:usb_hold(cur.dev..' '..tostring(cur.dir),now) end
  self:usb_pwr_release()
  local code=nil
  if n==1 then
    local idle=(self.usb_ok_t~=nil and now>=self.usb_ok_t) and math.floor(now-self.usb_ok_t) or nil
    code=self:usb_say(C('OWN-USB-WATCH-LOST'),{{'why',why},{'error',err},{'idle',idle},{'dev',cur.dev}})
  end
  if self.usb_lost_t==nil then self.usb_lost_t=now end
  self.usb_retry=0
  self.usb_next=now+UB.RETRY_STEPS[1]
  local sett=UB.setting(self.settings.usb_logs)
  return self:usb_state({target=(sett==2) and 'ram' or 'internal',why='write'},code)
end
function App:usb_append(base,dev,name,text,size,keep)
  if not UB.allowed(name) then error(usb_unsafe('name'),0) end
  local path=base..'/'..name
  local st=self:usb_node(path,'reg',dev)
  local cur=st and st.size or 0
  if cur>0 and cur+#text>size then
    local plan=UB.rotation(name,keep)
    if self:usb_node(base..'/'..plan.remove,'reg',dev)~=nil then usb_try(os.remove(base..'/'..plan.remove)) end
    for _,ab in ipairs(plan.renames) do
      if self:usb_node(base..'/'..ab[1],'reg',dev)~=nil then
        self:usb_node(base..'/'..ab[2],'reg',dev)
        usb_try(os.rename(base..'/'..ab[1],base..'/'..ab[2]))
      end
    end
  end
  self:usb_write_file(path,dev,'ab',text)
end
function App:usb_copy(base,dev,name,text,ok)  -- M-022: <name>.tmp written, synced, then renamed over the copy (see py; ok = the name rule)
  if not (ok or UB.allowed)(name) then error(usb_unsafe('name'),0) end
  local tmp=base..'/'..UB.tmp_name(name)
  if self:usb_node(tmp,'reg',dev)~=nil then usb_try(os.remove(tmp)) end
  self:usb_write_file(tmp,dev,'wb',text)
  self:usb_node(base..'/'..name,'reg',dev)
  usb_try(os.rename(tmp,base..'/'..name))
  local h,o1,o2=App.usb_nixio.open(base,'r')  -- a13-158 (Codex): the name is on the stick too before anybody says «written» (as py)
  if not h then error(nx_err(o1,o2),0) end
  local sok,s1,s2=h:sync()
  h:close()
  if not sok then error(nx_err(s1,s2),0) end
end
function App:usb_states(cur,dev,b)  -- a12-108 (e): see py _usb_states (days/<YYYY-MM-DD>/state-1s/<HH>.jsonl)
  local groups,keys,first={},{},nil
  for line in string.gmatch(b.state,'[^\n]+\n?') do
    local ok,x=pcall(json.decode,line)
    if ok and type(x)=='table' then
      if first==nil and type(x.t)=='number' then first=x.t end
      local day,name=UB.rec_where(x.t)
      local k=day..'/'..name
      if not groups[k] then groups[k]={};keys[#keys+1]=k end
      local g=groups[k]
      g[#g+1]=(string.sub(line,-1)=='\n') and line or (line..'\n')
    end
  end
  table.sort(keys)
  for i,k in ipairs(keys) do
    local day,name=string.match(k,'^([^/]+)/([^/]+)$')
    if not UB.day_ok(day) or not UB.rec_ok(name) then error(usb_unsafe('name'),0) end
    local base,sdev=self:usb_base(cur.dir,cur.sub..'/'..UB.STATE_DAYS..'/'..day..'/'..UB.STATE_SUB)
    if sdev~=dev then error(usb_unsafe('dev'),0) end
    self:usb_write_file(base..'/'..name,dev,'ab',(b['try'] and '\n' or '')..table.concat(groups[k]))
    local rest={}
    for j=i+1,#keys do rest[#rest+1]=table.concat(groups[keys[j]]) end
    b.state=table.concat(rest)  -- written: never twice; a stick error leaves the rest for usb_rest (see py)
  end
  b.state=''
  local total=self:usb_rec_trim(cur,dev)
  if self.usb_rec_take~=self.usb_take or self.usb_rec_since==nil then self.usb_rec_take,self.usb_rec_since=self.usb_take,first end
  if type(self.usb)=='table' and self.usb.target=='usb' then
    self.usb.rec={mb=math.floor(total/(1024*1024)),since=math.floor(self.usb_rec_since or 0)}
  end
end
function App:usb_rec_trim(cur,dev)  -- see py _usb_rec_trim
  local days,ddev=self:usb_base(cur.dir,cur.sub..'/'..UB.STATE_DAYS)
  if ddev~=dev then error(usb_unsafe('dev'),0) end
  local files,dirs={},{}
  for _,day in ipairs(usb_lsx(days)) do
    if UB.day_ok(day) and self:usb_node(days..'/'..day,'dir',dev)~=nil and self:usb_node(days..'/'..day..'/'..UB.STATE_SUB,'dir',dev)~=nil then
      local sd=days..'/'..day..'/'..UB.STATE_SUB
      dirs[#dirs+1]=day
      for _,n in ipairs(usb_lsx(sd)) do
        if UB.rec_ok(n) then
          local st=self:usb_lstat(sd..'/'..n)
          if st and st.type=='reg' then files[#files+1]={day..'/'..n,st.size} end
        end
      end
    end
  end
  local total=0;for _,f in ipairs(files) do total=total+f[2] end
  local gone,gs=UB.rec_trim(files,UB.rec_cap(total,self:usb_free(cur.dir))),{}  -- a12-111 stick week (see py)
  for _,f in ipairs(gone) do
    gs[f]=true
    local day,n=string.match(f,'^([^/]+)/([^/]+)$')
    local path=days..'/'..day..'/'..UB.STATE_SUB..'/'..n
    self:usb_node(path,'reg',dev)
    usb_try(os.remove(path))
  end
  for _,day in ipairs(dirs) do
    local sd=days..'/'..day..'/'..UB.STATE_SUB
    if #usb_lsx(sd)==0 then usb_try(os.remove(sd));usb_try(os.remove(days..'/'..day)) end
  end
  local total=0
  for _,f in ipairs(files) do if not gs[f[1]] then total=total+f[2] end end
  return total
end
function App:usb_version(base,dev)  -- a13-137 (owner 14.12): see py _usb_version
  local step=UB.version_step(self:usb_read_small(base..'/'..UB.VERSION,dev),self:glog_pkg(),self.ctx:wall())
  if step==nil then return nil end
  self:usb_append(base,dev,UB.VERSIONS,step.line,UB.VERSIONS_SIZE,2)
  self:usb_copy(base,dev,UB.VERSION,step.json)
  self:usb_say(C('OWN-VERSION-CHANGED'),{{'from',step.prev},{'to',self:glog_pkg()}})
  return step
end
function App:usb_read_small(path,dev)  -- see py _usb_read_small
  if self:usb_node(path,'reg',dev)==nil then return nil end
  local s=usb_fread(self:usb_fopen(path,dev,'read'),8*1024*1024) or ''  -- Nano X1 / X3
  self:usb_node(path,'reg',dev,false)
  return s
end
function App:usb_mirror_write(cur,dev,mir)  -- a12-108 (d): see py _usb_mirror_write
  local mb,mdev=self:usb_base(cur.dir,cur.sub..'/'..UB.MIRROR_DIR)
  if mdev~=dev then error(usb_unsafe('dev'),0) end
  local hb=nil
  local names={}
  for n in pairs(mir) do names[#names+1]=n end
  table.sort(names)
  for _,n in ipairs(names) do
    local text=mir[n]
    local hits=UB.secret_hits(text)
    if #hits>0 then
      self:usb_say(C('OWN-USB-SECRET-BLOCK'),{{'name',n},{'kinds',table.concat(hits,',')},{'where','writer'}})
    else
      local prev=self:usb_read_small(mb..'/'..n,dev)
      if prev~=text then
        local dup=UB.MIRROR_DUP[n]
        if dup~=nil and prev~=nil then  -- the server list: the current RENAMED to the duplicate (no second write; see py)
          self:usb_node(mb..'/'..dup,'reg',dev)
          usb_try(os.rename(mb..'/'..n,mb..'/'..dup))
        end
        self:usb_copy(mb,dev,n,text,UB.mirror_ok)
        if hb==nil then hb=self:usb_base(cur.dir,cur.sub..'/'..UB.MIRROR_DIR..'/'..UB.MIRROR_HIST) end
        if dup==nil then
          local w=self.ctx:wall()
          self:usb_copy(hb,dev,UB.mirror_hist_name(n,type(w)=='number' and w or 0),text,UB.mirror_ok)
        end
      end
    end
  end
  if hb~=nil then
    local hs={}
    for _,n in ipairs(usb_lsx(hb)) do if UB.mirror_hist_stem(n) then hs[#hs+1]=n end end
    for _,n in ipairs(UB.mirror_hist_trim(hs)) do
      self:usb_node(hb..'/'..n,'reg',dev)
      usb_try(os.remove(hb..'/'..n))
    end
  end
end
function App:usb_conf_mirror()  -- a12-108 (d), the daemon (RAM only): see py usb_conf_mirror
  for _,name in ipairs(UB.MIRROR_FILES) do
    local raw=E.read_file(self:p(name))
    if raw~=nil then
      local text,hits=UB.mirror_text(raw,json)
      if text==nil then
        local sig=table.concat(hits,',')..' '..#raw..' '..string.sub(raw,1,256)..string.sub(raw,-256)  -- the content's signature (the sha helper comes later in the file)
        if self.usb_mblock[name]~=sig then
          self.usb_mblock[name]=sig
          self:say(C('OWN-USB-SECRET-BLOCK'),{{'name',name},{'kinds',table.concat(hits,',')},{'where','daemon'}})
        end
      else
        self.usb_mblock[name]=nil
        local key=UB.MIRROR_DIR..'/'..name
        if self.usb_copied[key]~=text then self.usb_pend[key]=text end
      end
    end
  end
end
function App:usb_write_batch(b,now)  -- see py usb_write_batch (M-060: 2 of the last 3 slow)
  local cur=type(self.usb)=='table' and self.usb or {}
  if cur.target~='usb' or type(b)~='table' then
    if type(b)=='table' and ((b.ev or '')~='' or (b.hist or '')~='') then self.usb_lostn=self.usb_lostn+1 end
    return false
  end
  local t0=self:usb_timer()
  local ok,e=pcall(function()
    local base,dev=self:usb_base(cur.dir,cur.sub)
    if self.usb_ver_take~=self.usb_take then  -- a13-137 (owner 14.12): see py usb_write_batch / _usb_version
      self:usb_version(base,dev)
      self.usb_ver_take=self.usb_take
    end
    for _,p in ipairs({{'ev',UB.EVENTS,UB.EVENTS_SIZE,UB.EVENTS_KEEP},{'hist',UB.HIST,UB.HIST_SIZE,2}}) do
      local text=b[p[1]]
      if type(text)=='string' and text~='' then
        b[p[1]]='\n'..(string.gsub(text,'^\n+',''))  -- a13-157: until it is written (see py)
        self:usb_append(base,dev,p[2],text,p[3],p[4])
        b[p[1]]=''
      end
    end
    local cp=type(b.copies)=='table' and b.copies or {}
    local names={}
    for k,v in pairs(cp) do if UB.allowed(k) and type(v)=='string' then names[#names+1]=k end end  -- never a name outside ov_usb.ALLOW
    table.sort(names)
    for _,k in ipairs(names) do self:usb_copy(base,dev,k,cp[k]) end
    local pre,mir,any=UB.MIRROR_DIR..'/',{},false
    for k,v in pairs(cp) do
      local n=(type(k)=='string' and string.sub(k,1,#pre)==pre) and string.sub(k,#pre+1) or nil
      if n and type(v)=='string' and UB.mirror_ok(n) and UB.mirror_hist_stem(n)==nil then mir[n]=v;any=true end
    end
    if any then self:usb_mirror_write(cur,dev,mir) end
    if type(b.state)=='string' and b.state~='' then
      self:usb_states(cur,dev,b)
    end
  end)
  if not ok then
    pcall(App.usb_fail,self,usb_ename(e),'write')
    return false
  end
  local dt=self:usb_timer()-t0
  local key=cur.dev..' '..cur.dir
  self.usb_ok_t=now  -- a12-109: a written batch is the watchdog's test too
  self.usb_slows[#self.usb_slows+1]=dt>UB.FLUSH_SLOW
  while #self.usb_slows>3 do table.remove(self.usb_slows,1) end
  if UB.slow_rule(self.usb_slows) then
    local n=self:usb_hold(key,now)
    self:usb_pwr_release()  -- a12-109
    if self.usb_lost_t==nil then self.usb_lost_t=now end
    local code=nil
    if n==1 then code=self:usb_say(C('OWN-USB-SLOW'),{{'seconds',math.floor(dt*10+0.5)/10},{'where','write'},{'fs',cur.fs}}) end
    local sett=UB.setting(self.settings.usb_logs)
    self:usb_state({target=(sett==2) and 'ram' or 'internal',why='slow'},code)
  elseif dt<=UB.FLUSH_SLOW and self.usb_tt~=nil and now-self.usb_tt>=UB.GOOD_AFTER then
    self.usb_badn[key]=nil  -- good for GOOD_AFTER s since the take (see py)
  end
  return true
end
function App:usb_rest(b)  -- a13-157: what a failed batch did not write yet, while its stick is only held (see py)
  if not self:usb_waits() or type(b)~='table' then return nil end
  local n=type(b['try'])=='number' and b['try'] or 0
  local rest,any={['try']=n+1},false
  for _,k in ipairs({'ev','hist','state'}) do if type(b[k])=='string' and b[k]~='' then rest[k]=b[k];any=true end end
  if not any or n+1>=UB.REST_TRIES then return nil end
  return rest
end
function App:usb_tools()  -- a12-108 (see py)
  local out={}
  for _,x in ipairs({'mkfs.exfat','mkfs.ext4'}) do
    for _,d in ipairs(UB.TOOLS_DIRS) do
      local f=io.open(d..'/'..x,'rb')
      if f then f:close();out[#out+1]=x;break end
    end
  end
  return out
end
function App:usb_write_mbr(name,kit_mb,size_mb)  -- see py usb_write_mbr
  local data=UB.mbr(size_mb*2048,kit_mb)
  if data==nil then return 'size' end
  local f,msg,num=io.open(App.USB_DEVDIR..'/'..name,'r+b')
  if not f then return UB.err_name(num,msg) end
  local ok,err=pcall(function()
    local z=string.rep('\0',65536)
    for _=1,16 do assert(f:write(z)) end
    assert(f:seek('set',0))
    assert(f:write(data))
    assert(f:flush())
  end)
  f:close()
  if not ok then return UB.err_name(nil,tostring(err)) end
  local x=App.usb_nixio
  if x and x.open then local h=x.open(App.USB_DEVDIR..'/'..name,'r');if h then h:sync();h:close() end end
  return nil
end
function App:usb_reread(name)  -- see py usb_reread (sysfs delete + SCSI rescan, no blockdev)
  local f=io.open(App.USB_SYSDIR..'/block/'..name..'/device/delete','w')
  if f then f:write('1\n');f:close() end
  local hosts=App.USB_SYSDIR..'/class/scsi_host'
  for _,h in ipairs(usb_lsx(hosts)) do
    local s=io.open(hosts..'/'..h..'/scan','w')
    if s then s:write('- - -\n');s:close() end
  end
  for _=1,App.REREAD_WAIT*2 do
    local all=true
    for i=1,2 do
      local d=io.open(App.USB_DEVDIR..'/'..name..string.format('%d',i),'rb')
      if d then d:close() else all=false end
    end
    if all then return true end
    self.ctx:sleep(0.5)
  end
  return false
end
local function first_line(path) local s=E.read_file(path);return s and string.match(s,'^([^\n]*)') or '' end
function App:usb_realpath(p)  -- nixio only (the Lua writer never prepares a stick without it: nil = 461 why=bus)
  local x=App.usb_nixio
  if x and x.fs and x.fs.realpath then local ok,r=pcall(x.fs.realpath,p);if ok and type(r)=='string' then return r end end
  return nil
end
local function dirname(p) return string.match(p,'^(.*)/[^/]*$') or '' end
function App:usb_disk_id(name)  -- critic 108 H-2 (see py usb_disk_id)
  local base=App.USB_SYSDIR..'/block/'..name
  local serial,p='',self:usb_realpath(base..'/device')
  for _=1,8 do
    if not p or p=='' then break end
    p=dirname(p)
    if E.read_file(p..'/idVendor')~=nil and E.read_file(p..'/serial')~=nil then serial=first_line(p..'/serial');break end
  end
  return UB.disk_id(first_line(base..'/device/vendor'),first_line(base..'/device/model'),serial)
end
function App:usb_prepare_bound(req,name)  -- critic 108 H-2 / M-4 (see py usb_prepare_bound)
  local size=nil
  for _,d in ipairs(UB.disks(E.read_file(App.USB_PARTS) or '')) do if d.name==name then size=d.size_mb end end
  local why=UB.prepare_guard(name,self:usb_realpath(App.USB_SYSDIR..'/block/'..name),E.read_file(App.USB_SWAPS) or '')
  if why~=nil then return why end
  if size==nil or req.size~=size or (req.disk or '')~=self:usb_disk_id(name) then return 'disk' end
  if #UB.still_mounted(name,E.read_file(App.USB_MOUNTS) or '')>0 then return 'busy' end
  return nil
end
function App:usb_prepare(req,now)  -- a12-108 «Подготовить флешку» in the writer (see py; critic 108 H-2 / M-4)
  local name,word=req.name,req.word
  local ptext=E.read_file(App.USB_PARTS) or ''
  local mtext=E.read_file(App.USB_MOUNTS) or ''
  local why
  if not UB.prepare_fresh(req.t,now) then why='stale' else why=UB.prepare_check(name,word,ptext,mtext) end
  local plan
  local size=0
  if why==nil then
    for _,d in ipairs(UB.disks(ptext)) do if d.name==name then size=d.size_mb end end
    plan,why=UB.prepare_plan(name,size,self:usb_tools(),mtext)
    if why==nil and size*2048>UB.MBR_MAX then why='big' end
    if why==nil then
      local b=self:usb_prepare_bound(req,name)
      if b~='busy' then why=b end  -- mounted partitions are unmounted by the plan first
    end
  end
  if why~=nil then
    self:usb_say(C('OWN-USB-PREPARE-REFUSED'),{{'why',why},{'dev',type(name)=='string' and name or nil}})
    return false
  end
  local sett=UB.setting(self.settings.usb_logs)
  self:usb_state({target=(sett==2) and 'ram' or 'internal',why='preparing'})
  for _,step in ipairs(plan) do
    local rc,err
    if step[1][1]=='@mbr' then
      local b=self:usb_prepare_bound(req,name)  -- right before the first byte is written (see py)
      if b~=nil then
        self:usb_say(C('OWN-USB-PREPARE-REFUSED'),{{'why',b},{'dev',name}})
        self:usb_state({target=(sett==2) and 'ram' or 'internal',why='prepare-failed'})
        return false
      end
      local e=self:usb_write_mbr(name,tonumber(step[1][3]),size)
      if e==nil then rc,err=0,'' else rc,err=1,e end
    elseif step[1][1]=='@reread' then
      if self:usb_reread(name) then rc,err=0,'' else rc,err=1,'no /dev/'..name..'1 /dev/'..name..'2' end
      local b=nil
      if rc==0 then b=self:usb_prepare_bound(req,name) end
      if b~=nil and b~='busy' then rc,err=1,'another disk ('..b..')' end  -- a13-153: before mkfs (see py)
    elseif step[1][1]=='@mountd' then  -- fix usbfsck: verified in /proc/mounts (see py)
      local bad=self:usb_mountd(step[1][2],step[1][3],step[1][4])
      if #bad==0 then rc,err=0,'' else rc,err=1,'not mounted '..table.concat(bad,' ') end
    else
      local _
      rc,_,err=self.ctx:run(step[1],step[2],nil,600)
    end
    if rc~=0 and step[1][1]=='umount' then  -- critic 108 M-4: never the MBR / mkfs on a disk still mounted (see py)
      local e=err and string.sub((string.gsub(err,'^%s*(.-)%s*$','%1')),1,80) or nil
      self:usb_say(C('OWN-USB-PREPARE-REFUSED'),{{'why','busy'},{'dev',name},{'error',(e~='' and e) or nil}})
      self:usb_state({target=(sett==2) and 'ram' or 'internal',why='prepare-failed'})
      return false
    end
    if rc~=0 and step[1][1]~='block' then
      step={{(string.gsub(step[1][1],'^@',''))}}
      local e=err and string.sub((string.gsub(err,'^%s*(.-)%s*$','%1')),1,80) or nil
      self:usb_say(C('OWN-USB-FORMAT-FAIL'),{{'dev',name},{'step',step[1][1]},{'rc',rc},{'error',(e~='' and e) or nil}})
      self:usb_state({target=(sett==2) and 'ram' or 'internal',why='prepare-failed'})
      return false  -- the next regular look (see py)
    end
  end
  self:usb_say(C('OWN-USB-FORMAT'),{{'dev',name},{'kit',UB.KIT_LABEL},{'data',UB.DATA_LABEL}})
  self.usb_bad,self.usb_badn,self.usb_mt={},{},nil
  local ven,mod,ser=self:usb_sys_ident(name)
  self.usb_prepared=UB.ident_make(ser,ven,mod,size,'','')  -- 30.11 (a12-110) + critic -110 M-1 (a): a weak stick too (see py)
  self.usb_prepared.disk=name
  return true
end
function App:usb_ws_fresh(ws,now)  -- see py usb_ws_fresh
  if type(ws)~='table' or type(ws.hb)~='number' then return false end
  local lim=(ws.why=='preparing' or ws.why=='checking') and UB.PREP_STALE or UB.WRITER_STALE  -- 30.11 (a12-110): + the check
  return now-ws.hb>=-5 and now-ws.hb<=lim
end
function App:usb_prepare_ask(name,word,size,disk)  -- the page's request (see py; critic 108 H-2: + size / disk, never 462 without a live writer)
  if not UB.WORDS[word] then return self:say(C('OWN-USB-PREPARE-REFUSED'),{{'why','word'},{'dev',type(name)=='string' and name or nil}}) end
  if type(name)~='string' or not string.match(name,'^sd%l+$') then return self:say(C('OWN-USB-PREPARE-REFUSED'),{{'why','dev'},{'dev',nil}}) end
  if UB.setting(self.settings.usb_logs)==0 then return self:say(C('OWN-USB-PREPARE-REFUSED'),{{'why','off'},{'dev',name}}) end
  if type(size)~='number' or size~=math.floor(size) or size<=0 or type(disk)~='string' or #disk>80 then
    return self:say(C('OWN-USB-PREPARE-REFUSED'),{{'why','disk'},{'dev',name}})
  end
  if not self:usb_writer_alive() or not self:usb_ws_fresh(E.read_json(self:r(App.USB_FILE)),self.ctx:clock()) then
    return self:say(C('OWN-USB-PREPARE-REFUSED'),{{'why','writer'},{'dev',name}})
  end
  E.write_json(self:r(App.USB_PREP),{name=name,word=word,t=self.ctx:clock(),size=size,disk=disk},false)
  return self:say(C('OWN-USB-PREPARE-STARTED'),{{'dev',name}})
end
-- ---- 30.11 (a12-110; owner 30.11 ~13:00) the IDENTITY of the stick the module uses (see py usb_sys_ident .. usb_stick_ask) ----
function App:usb_sys_ident(name)
  local base=App.USB_SYSDIR..'/block/'..name
  local serial,p='',self:usb_realpath(base..'/device')
  for _=1,8 do
    if not p or p=='' then break end
    p=dirname(p)
    if E.read_file(p..'/idVendor')~=nil and E.read_file(p..'/serial')~=nil then serial=first_line(p..'/serial');break end
  end
  return first_line(base..'/device/vendor'),first_line(base..'/device/model'),serial
end
function App:usb_stick_ident(picked)
  local disk=UB.disk_of(picked.dev) or ''
  local vendor,model,serial=self:usb_sys_ident(disk)
  local size=0
  for _,d in ipairs(UB.disks(E.read_file(App.USB_PARTS) or '')) do if d.name==disk then size=d.size_mb end end
  local um=UB.uuids(self.usb_btext)
  return UB.ident_make(serial,vendor,model,size,um[picked.dev],UB.labels(self.usb_btext)[picked.dev],UB.disk_parts(um,disk))  -- critic -110 M-1
end
function App:usb_day()
  local w=self.ctx:wall()
  if type(w)=='number' and w>1.6e9 then return os.date('!%Y-%m-%d',math.floor(w)) end
  return nil
end
function App:usb_stick_save(x)
  if deep_eq(E.read_json(self:p(UB.STICK_FILE)),x) then return false end
  E.write_json(self:p(UB.STICK_FILE),x,true)
  return true
end
function App:usb_stick_gone(devs)
  local here={}
  for _,d in ipairs(devs) do here[d]=true end
  local ref=E.read_json(self:r(UB.REFUSED_FILE))
  ref=type(ref)=='table' and ref or {}
  local keep,changed={},false
  for k,v in pairs(ref) do if here[k] and type(v)=='string' then keep[k]=v else changed=true end end
  if changed then E.write_json(self:r(UB.REFUSED_FILE),keep,false) end
  local pend=E.read_json(self:r(UB.UNKNOWN_FILE))
  if type(pend)=='table' and not here[pend.dev or ''] then os.remove(self:r(UB.UNKNOWN_FILE)) end
  if self.usb_unk~=nil and not here[self.usb_unk_dev or ''] then self.usb_unk=nil end  -- removed: plugged in again = said again (see py)
end
function App:usb_stick_check(picked,now) return SK.check(self,picked,now) end  -- a12-111: the trust modes, the history, the Telegram question (see py)
function App:usb_stick_ask(what,token,pin,via) return SK.ask(self,what,token,pin,via) end  -- a12-111: accept / forget need the PIN when one is set
-- ---- 30.11 (a12-110; owner 30.11 ~12:30) the check of a dirty exFAT stick of ours BEFORE it is taken (see py usb_bootsec .. usb_fsck_poll) ----
function App:usb_bootsec(dev)  -- critic -110 B(1): a read-only read of the first 512 bytes (see py)
  local f=io.open(App.USB_DEVDIR..'/'..string.sub(dev,6),'rb')
  if not f then return nil end
  local d=f:read(512)
  f:close()
  return d
end
App.USB_KMSG='/dev/kmsg'  -- critic -110 M-2 (see py)
function App:usb_kring()  -- critic -110 M-2: this boot's kernel log from its start, one non-blocking read through nixio (see py)
  local x=App.usb_nixio
  if not (x and x.open) then return '' end
  local fd=x.open(App.USB_KMSG,'r')
  if not fd then return '' end
  if fd.setblocking then pcall(fd.setblocking,fd,false) end
  local out={}
  for _=1,8192 do
    local ok,rec,_,errno=pcall(fd.read,fd,8192)
    if not ok then break end
    if rec==nil or rec==false then
      if errno~=32 then break end  -- EPIPE: records overwritten meanwhile - the next one
    elseif rec=='' then break
    else out[#out+1]=(string.gsub(rec,'\n$','')) end
  end
  pcall(fd.close,fd)
  return table.concat(out,'\n')
end
function App:usb_boot_dirty(name)  -- critic -110 M-2 (see py)
  local f=self:r(UB.KSCAN_FILE)
  local x=E.read_json(f)
  local fresh=not (type(x)=='table' and type(x.devs)=='table')
  local devs={}
  if fresh then devs=UB.kring_dirty(self:usb_kring())
  else for _,d in ipairs(x.devs) do if type(d)=='string' and string.match(d,'^sd%l+%d*$') then devs[#devs+1]=d end end end
  local hit,rest=false,{}
  for _,d in ipairs(devs) do if d==name then hit=true else rest[#rest+1]=d end end
  if fresh or hit then pcall(E.write_json,f,{v=1,devs=rest},false) end
  return hit
end
function App:usb_fsck_tool()  -- an EXECUTABLE fsck.exfat or nil (see py)
  for _,d in ipairs(UB.TOOLS_DIRS) do
    local p=d..'/'..UB.FSCK_TOOL
    local f=io.open(p,'rb')
    if f then
      f:close()
      local st=os.execute("test -f '"..p.."' && test -x '"..p.."'")
      if st==0 or st==true then return p end
    end
  end
  return nil
end
function App:usb_fsck_kind(tool)  -- 01.12: the fsck flavour, read once per writer (see py)
  self.usb_fkind=self.usb_fkind or {}
  if self.usb_fkind[tool]==nil then
    local _,out,err=self.ctx:run({tool,'-V'},nil,nil,10)
    self.usb_fkind[tool]=UB.fsck_kind((out or '')..'\n'..(err or ''))
  end
  return self.usb_fkind[tool]
end
function App:usb_mountd(name,root,disk)  -- «Подготовить флешку»: mounted like GL's mountd, verified (see py)
  local bad={}
  for _,x in ipairs(UB.mountd_parts(name,root,disk)) do
    if not UB.mounted_at(E.read_file(App.USB_MOUNTS) or '',x[1]) then
      self.ctx:run({'mkdir','-p',x[3]},nil,nil,30)
      self.ctx:run({'mount','-t',x[2],x[1],x[3]},nil,nil,60)
    end
    if not UB.mounted_at(E.read_file(App.USB_MOUNTS) or '',x[1]) then bad[#bad+1]=x[1] end
  end
  return bad
end
function App:usb_fsck_spawn(tool,dev)  -- its own process: detached by the shell, never waited for, never killed
  local argv={'sh','-c',UB.FSCK_SH,'fsck',dev,self:r(UB.FSCK_RC),self:r(UB.FSCK_PID),tool}
  local q={}
  for i,x in ipairs(argv) do q[i]="'"..string.gsub(x,"'","'\\''").."'" end
  os.execute(table.concat(q,' ')..' </dev/null >/dev/null 2>&1 &')
  return true
end
function App:usb_fsck_alive(pid)
  local st=E.read_file('/proc/'..string.format('%d',pid)..'/stat')
  if type(st)~='string' then return false end
  local state=string.match(st,'.*%)%s+(%a)')
  return state~=nil and state~='Z'
end
function App:usb_fsck_files()
  for _,n in ipairs({UB.FSCK_RC,UB.FSCK_PID,UB.FSCK_RC..'.tmp'}) do os.remove(self:r(n)) end
end
function App:usb_on_dev(dev)
  for line in string.gmatch((E.read_file(App.USB_MOUNTS) or '')..'\n','([^\n]*)\n') do
    if string.match(line,'^(%S+)')==dev then return true end
  end
  return false
end
local function fsck_state(self,sett) return self:usb_state({target=(sett==2) and 'ram' or 'internal',why='checking'}) end
function App:usb_fsck_start(picked,labs,now)
  local dev=type(picked)=='table' and picked.dev or nil
  if type(dev)~='string' or not string.match(dev,'^/dev/sd%l+%d*$') or picked.fs~='exfat' then return nil end
  local ours=false
  for _,l in ipairs(UB.LABELS) do if labs[dev]==l then ours=true end end
  if not ours then return nil end  -- the owner's other sticks are never unmounted
  local name=string.sub(dev,6)
  local fd=UB.fsck_clean(E.read_json(self:r(UB.FSCK_FILE)))
  if fd.run~=nil then return nil end
  local kline=self.usb_kdirty[name]==true
  self.usb_kdirty[name]=nil
  local boot=self:usb_boot_dirty(name)  -- critic -110 M-2: the boot line used at the first look (see py)
  if not kline and not (boot and UB.exfat_dirty(self:usb_bootsec(dev))~=false) then return nil end  -- never the bit alone (see py)
  if (fd.devs[name] or {}).left==1 then return nil end  -- fix usbfsck: this boot's check left the VolumeDirty bit (see py)
  local n=(fd.devs[name] or {}).n or 0
  if n>=UB.FSCK_MAX then return nil end
  fd.devs[name]={n=n+1}
  E.write_json(self:r(UB.FSCK_FILE),fd,false)
  local tool=self:usb_fsck_tool()
  local kind=nil
  if tool~=nil then kind=self:usb_fsck_kind(tool) end
  if kind~=UB.FSCK_REPAIR then  -- no tool / no repair (GL: relan 1.2.x): never unmounted, taken as it is, said once (see py)
    fd.devs[name].left=1
    E.write_json(self:r(UB.FSCK_FILE),fd,false)
    local bit=UB.exfat_dirty(self:usb_bootsec(dev))
    local bv=nil
    if bit==true then bv=1 elseif bit==false then bv=0 end
    self:usb_say(C('OWN-USB-FSCK'),{{'why',tool==nil and 'tool' or 'norepair'},{'dev',dev},{'rc',nil},{'seconds',nil},{'dirty',bv}})
    return nil
  end
  local mnt=UB.mnt_rec(E.read_file(App.USB_MOUNTS) or '',dev,picked.dir)  -- fix usbfsck: how it is mounted (see py)
  local rc=self.ctx:run({'umount',picked.dir},nil,nil,30)  -- critic -110 B(4): never a lazy unmount (-l)
  if rc~=0 or self:usb_on_dev(dev) then
    local back,mrc=true,nil
    if rc==0 then back,mrc=self:usb_remount(dev,mnt,false) end  -- the mount point taken away comes back the way it was (see py)
    self:usb_say(C('OWN-USB-FSCK'),{{'why','busy'},{'dev',dev},{'rc',rc},{'seconds',nil},{'dirty',nil}})
    if not back then self:usb_say(C('OWN-USB-FSCK'),{{'why','nomount'},{'dev',dev},{'rc',mrc},{'seconds',nil},{'dirty',nil}}) end
    return nil
  end
  self:usb_fsck_files()
  fd.run={dev=dev,t0=now,long=0,mnt=mnt}
  E.write_json(self:r(UB.FSCK_FILE),fd,false)
  if not self:usb_fsck_spawn(tool,dev) then
    local f=io.open(self:r(UB.FSCK_RC),'w');if f then f:write('-1\n');f:close() end
  end
  return fsck_state(self,UB.setting(self.settings.usb_logs))
end
function App:usb_fsck_poll(now)
  local fd=UB.fsck_clean(E.read_json(self:r(UB.FSCK_FILE)))
  local run=fd.run
  if run==nil then return false end
  local rc=UB.fsck_rc(E.read_file(self:r(UB.FSCK_RC)) or '')
  if rc==nil then
    local ptxt=string.match(E.read_file(self:r(UB.FSCK_PID)) or '','^%s*(.-)%s*$')
    local pid=string.match(ptxt,'^%d+$') and tonumber(ptxt) or nil
    if pid~=nil and not self:usb_fsck_alive(pid) then
      rc=UB.fsck_rc(E.read_file(self:r(UB.FSCK_RC)) or '') or -1
    elseif pid==nil and now-run.t0>=UB.FSCK_LOST then rc=-1 end
  end
  if rc==nil then
    if run.long~=1 and now-run.t0>=UB.FSCK_LONG then
      run.long=1
      E.write_json(self:r(UB.FSCK_FILE),fd,false)
      self:usb_say(C('OWN-USB-FSCK'),{{'why','long'},{'dev',run.dev},{'rc',nil},{'seconds',math.floor(now-run.t0)},{'dirty',nil}})
    end
    if type(self.usb)~='table' or self.usb.why~='checking' then fsck_state(self,UB.setting(self.settings.usb_logs)) end
    return true
  end
  fd.run=nil
  local name=string.sub(run.dev,6)
  local dirty=UB.exfat_dirty(self:usb_bootsec(run.dev))  -- fix usbfsck: the bit after the check, still unmounted (see py)
  if dirty~=false then
    local o=fd.devs[name] or {n=1}
    fd.devs[name]={n=o.n,left=1}
  end
  E.write_json(self:r(UB.FSCK_FILE),fd,false)
  self:usb_fsck_files()
  local back,mrc=self:usb_remount(run.dev,run.mnt,true)  -- fix usbfsck: the way it was (GL: never `block mount`), see py
  local why=UB.FSCK_NORUN[rc] and 'tool' or 'done'  -- the program could not run (126 / 127), see py
  local dv=nil
  if dirty==true then dv=1 elseif dirty==false then dv=0 end
  self:usb_say(C('OWN-USB-FSCK'),{{'why',why},{'dev',run.dev},{'rc',rc},{'seconds',math.max(0,math.floor(now-run.t0))},{'dirty',dv}})
  if not back then self:usb_say(C('OWN-USB-FSCK'),{{'why','nomount'},{'dev',run.dev},{'rc',mrc},{'seconds',nil},{'dirty',nil}}) end
  self.usb_next,self.usb_mt,self.usb_retry=now,nil,0  -- a look at once (see py)
  return false
end
function App:usb_back(dev,mnt,anywhere)  -- fix usbfsck (see py _usb_back)
  return UB.mounted_at(E.read_file(App.USB_MOUNTS) or '',dev,(not anywhere and mnt~=nil) and mnt.dir or nil)
end
function App:usb_remount(dev,mnt,anywhere)  -- fix usbfsck (see py): -> true,nil | false, the rc of the last mount try
  local last=nil
  for _,argv in ipairs(UB.remount_plan(dev,mnt)) do
    if self:usb_back(dev,mnt,anywhere) then return true,nil end
    local rc=self.ctx:run(argv,nil,nil,60)
    if argv[1]~='mkdir' then last=rc end
  end
  if self:usb_back(dev,mnt,anywhere) then return true,nil end
  return false,last
end
-- ---- a12-108 the recovery kit on HSKIT (see py usb_kit .. usb_recover_check) ----
local function sha_of_file(path)  -- busybox sha256sum on the router (the writer runs no python)
  local p=io.popen("sha256sum '"..path.."' 2>/dev/null")
  if not p then return nil end
  local s=p:read('*l');p:close()
  return s and string.match(s,'^(%x+)') or nil
end
local function sha_of_text(text)
  local tmp=os.tmpname()
  local f=io.open(tmp,'wb')
  if not f then return nil end
  f:write(text);f:close()
  local s=sha_of_file(tmp)
  os.remove(tmp)
  return s
end
App.sha_of_text=sha_of_text
function App:usb_kit_sources()
  local raw=E.read_file(App.KIT_SRC..'/KIT.json')
  local ok,kit=pcall(json.decode,raw or '')
  if not ok or type(kit)~='table' then return {},nil end
  local names={}
  for n in pairs(type(kit.files)=='table' and kit.files or {}) do if UB.KIT_ALLOW[n] then names[#names+1]=n end end
  table.sort(names)
  for _,n in ipairs({'KIT.json','hs-recover.sha256','hs-recover.sha256.sig'}) do names[#names+1]=n end
  local out={}
  for _,n in ipairs(names) do
    local s=E.read_file(App.KIT_SRC..'/'..n)
    if s then out[n]=(string.gsub(s,'\r\n','\n')) end
  end
  return out,kit.version
end
App.KIT_FILE_MAX=64*1024*1024  -- Nano integ108 X3: a kit file read into memory is at most this (a larger one = missing, see py)
function App:kit_file(base,dev,name,cap)  -- never through a link (Nano X1), never larger than cap (X3)
  local path=base..'/'..name
  if self:usb_node(path,'reg',dev)==nil then return nil end
  return usb_fread(self:usb_fopen(path,dev,'read'),cap or App.KIT_FILE_MAX)
end
function App:usb_kit_auth()  -- a12-108 X4 (see py usb_kit_auth)
  return UB.auth_parse(E.read_file(self:p(UB.AUTH_FILE)))
end
function App:usb_mac(text)  -- a12-108 X4 (see py usb_mac: hs-crypt.sh mac, the key file stays on flash)
  local d=self:r('kit-tmp')
  usb_mkram(d)
  os.execute("chmod 700 '"..d.."'")
  local f=io.open(d..'/mt','wb')
  if not f then return nil end
  f:write(text);f:close()
  local rc,out=self.ctx:run({'sh',App.KIT_SRC..'/hs-crypt.sh','mac',E.ro_read_path(self:p(UB.AUTH_FILE)),d..'/mt'},nil,nil,60)  -- critic 108 M-1
  os.remove(d..'/mt')
  local mac=(rc==0) and string.match(out or '','^%s*(%x+)%s*$') or nil
  if mac and #mac==64 and not string.find(mac,'%u') then return mac end
  return nil
end
function App:kit_read(base,dev,auth)  -- a12-108 X4: + the MAC of a copy of the current salt (see py _kit_read; critic 108 C-1: src)
  local mt,ms=self:kit_file(base,dev,'MANIFEST.txt'),self:kit_file(base,dev,'MANIFEST.sha256')
  if mt==nil and ms==nil then return nil end
  local m=mt and UB.manifest_parse(mt) or nil
  if m==nil or ms==nil or string.match(ms,'^(%x+)')~=sha_of_file(base..'/MANIFEST.txt') then
    return {ok=false,m=m or {gen=0,files={}},file='MANIFEST.txt',src=false}
  end
  local ns={}
  for n in pairs(m.files) do ns[#ns+1]=n end
  table.sort(ns)
  for _,n in ipairs(ns) do
    if self:usb_node(base..'/'..n,'reg',dev)==nil or sha_of_file(base..'/'..n)~=m.files[n][1] then return {ok=false,m=m,file=n,src=false} end
    self:usb_beat()  -- critic 108 M-3: between the kit steps
  end
  local src=false
  if auth and m.auth==auth.salt then
    local want=self:usb_mac(mt)
    local have=self:kit_file(base,dev,UB.MAC_FILE)
    have=have and string.match(have,'^%s*(%x+)') or nil
    if want~=nil and have~=want then return {ok=false,m=m,file=UB.MAC_FILE,src=false} end
    src=want~=nil and have==want  -- fail closed: no openssl / an error = never a source (see py)
  end
  return {ok=true,m=m,src=src}
end
function App:kit_write(base,dev,gen,src,meta)
  local files,ns={},{}
  for n in pairs(src) do ns[#ns+1]=n end
  table.sort(ns)
  for _,n in ipairs(ns) do
    self:usb_copy(base,dev,n,src[n])
    files[n]={sha_of_text(src[n]),#src[n]}
    self:usb_beat()  -- critic 108 M-3: between the kit steps
  end
  local mt=UB.manifest_text(gen,meta,files)
  local mj={model=meta.model,gl=meta.gl,pkg=meta.pkg,t=meta.t,gen=gen,files=files,missing=UB.kit_missing(ns),cfg=meta.cfg,mod=meta.mod,pkgv=meta.pkgv,auth=meta.auth,pubh=meta.pubh}
  self:usb_copy(base,dev,'MANIFEST.json',json.encode(mj)..'\n')
  self:usb_copy(base,dev,'MANIFEST.txt',mt)
  if meta.auth then  -- a12-108 X4: the MAC of the owner's phrase key, before the commit point (see py)
    local mac=self:usb_mac(mt)
    if mac then self:usb_copy(base,dev,UB.MAC_FILE,mac..'  MANIFEST.txt\n') end
  end
  self:usb_copy(base,dev,'MANIFEST.sha256',sha_of_text(mt)..'  MANIFEST.txt\n')  -- the commit point of the copy
end
function App:usb_kit(now)
  local st=type(self.usb)=='table' and self.usb or {}
  if UB.setting(self.settings.usb_logs)==0 or type(st.kit)~='string' then return end
  local due=self.kit_t==nil or now-self.kit_t>=UB.KIT_EVERY or now<self.kit_t or (self.kit_t1~=nil and now-self.kit_t1>=UB.KIT_SECOND)
  if not due then return end
  self.kit_t=now
  local ok,e=pcall(function()
    local src,ver=self:usb_kit_sources()
    if next(src)==nil then return end
    local function first(path) local s=E.read_file(path);return s and string.match(s,'^%s*(%S+)') or nil end
    local meta={model=first(App.USB_BOARD),gl=first(App.USB_GLVER),pkg=ver}
    local auth=self:usb_kit_auth()  -- a12-108 X4 (see py)
    if auth then meta.auth=auth.salt end
    local sub=UB.TOP..'/'..UB.host_dir(E.read_file(App.USB_HOST) or '')..'/recovery'
    local bases,states={},{}
    for _,x in ipairs({'A','B'}) do
      local b,d=self:usb_base(st.kit,sub..'/'..x)
      bases[x]={b,d}
      states[x]=self:kit_read(b,d,auth)
      self:usb_beat()
    end
    local best=nil  -- critic 108 C-1: only a copy MACed with the owner's k_auth lends files to the next generation (see py)
    for _,x in ipairs({'A','B'}) do
      if states[x] and states[x].ok and states[x].src and (best==nil or states[x].m.gen>states[best].m.gen) then best=x end
    end
    local pm=best and states[best].m or nil
    local dyn,extra=self:usb_kit_dynamic(pm,function(n) if not best or not pm.files[n] then return nil end;return self:kit_file(bases[best][1],bases[best][2],n) end)
    self:usb_beat()
    for n,v in pairs(dyn) do src[n]=v end
    for k,v in pairs(extra) do meta[k]=v end
    local want={}
    for n,s in pairs(src) do want[n]=sha_of_text(s) end
    local plan=UB.kit_plan(states.A,states.B,want,meta,now,self.kit_t1)
    for _,x in ipairs(plan.bad) do
      local key=x..'|'..tostring(plan.gen)..'|'..tostring(states[x].file)
      if not self.kit_bad[key] then
        self.kit_bad[key]=true
        if #plan.bad==2 then self:usb_say(C('OWN-USB-KIT-BAD'),{{'file',states[x].file}})
        else self:usb_say(C('OWN-USB-COPY-BAD'),{{'copy',x},{'file',states[x].file}}) end
      end
    end
    if plan.write then
      local isfirst=true
      for _,s in pairs(states) do if s and s.ok and s.m.gen==plan.gen then isfirst=false end end
      local w=self.ctx:wall()
      self:kit_write(bases[plan.write][1],bases[plan.write][2],plan.gen,src,{model=meta.model,gl=meta.gl,pkg=meta.pkg,t=math.floor(type(w)=='number' and w or 0),cfg=meta.cfg,mod=meta.mod,pkgv=meta.pkgv,auth=meta.auth,pubh=meta.pubh})
      self.kit_t1=isfirst and now or nil
      for k in pairs(self.kit_bad) do if string.sub(k,1,1)==plan.write then self.kit_bad[k]=nil end end
    end
    self.kit_gen=plan.gen
    if type(self.usb)=='table' then self.usb.kitgen=plan.gen end
    if self.kit_said~=self.usb_take then
      self.kit_said=self.usb_take
      local names={}
      for n in pairs(src) do names[#names+1]=n end
      local miss=UB.kit_missing(names)
      if #miss>0 then self:usb_say(C('OWN-USB-KIT-OLD'),{{'missing',table.concat(miss,',')},{'gen',plan.gen}}) end
    end
  end)
  if not ok then self:usb_internal('kit',e) end
end
function App:usb_encrypt(plain,pub)  -- see py usb_encrypt (hs-crypt.sh, the router's OpenSSL)
  local d=self:r('kit-tmp')
  usb_mkram(d)
  os.execute("chmod 700 '"..d.."'")
  local f=io.open(d..'/plain','wb')
  if not f then return nil end
  f:write(plain);f:close()
  local rc=self.ctx:run({'sh',App.KIT_SRC..'/hs-crypt.sh','enc',E.ro_read_path(pub),d..'/plain',d..'/out'},nil,nil,120)  -- critic 108 M-1
  local out=(rc==0) and E.read_file(d..'/out') or nil
  os.remove(d..'/plain');os.remove(d..'/out')
  return out
end
function App:kit_make(argv,file)
  local d=self:r('kit-tmp')
  usb_mkram(d)
  os.execute("chmod 700 '"..d.."'")
  local rc=self.ctx:run(argv,nil,nil,120)
  local out=(rc==0) and E.read_file(d..'/'..file) or nil
  os.remove(d..'/'..file)
  return out
end
function App:usb_kit_dynamic(prev,prevget)  -- see py usb_kit_dynamic (critic 108 C-1: prev = a MACed copy, never firmware; H-1: pubh)
  local out,meta={},{}
  local pm=prev or {files={}}
  local pub=self:p('kit-pub.pem')
  local pubtext=E.read_file(pub)
  local pubsha=pubtext and sha_of_text(pubtext) or nil
  local pubh=pubsha and string.sub(pubsha,1,16) or nil
  if pubtext then out['pub.pem']=pubtext;meta.pubh=pubh end
  local same=pubh~=nil and pm.pubh==pubh  -- the encrypted parts of prev were made for this key
  local key=E.read_file(self:r('usb-key.pem'))
  if key==nil and pm.files['key.pem'] and pubsha and pm.files['pub.pem'] and pm.files['pub.pem'][1]==pubsha then key=prevget('key.pem') end
  if key then out['key.pem']=key end
  local ver=UB.control_version(E.read_file(App.OPKG_CONTROL) or '')
  local name=UB.ipk_name(ver)
  local ipk=name and E.read_file(App.IPK_DIR..'/'..name) or nil
  if ipk==nil and ver and pm.pkgv==ver and pm.files['package.ipk'] then ipk=prevget('package.ipk') end
  if ipk then out['package.ipk']=ipk;meta.pkgv=ver end
  -- critic 108 C-1 (owner 29.11 21:37): firmware.tar is never taken into the kit from the stick (see py)
  if pubtext then
    local core=E.read_json(self:r(UB.CORE))
    local d=self:r('kit-tmp')
    for _,spec in ipairs({{'cfg.tgz.hse','cfg',{'sysupgrade','-b',d..'/cfg.tgz'},'cfg.tgz'},{'module.tgz.hse','mod',{'tar','czf',d..'/mod.tgz','-C',self.conf,'--exclude=./kit-auth.key','--exclude=kit-auth.key','--exclude=./usb-key.pem','--exclude=usb-key.pem','.'},'mod.tgz'}}) do
      local part,dk=spec[1],spec[2]
      local plain=UB.steady(core) and self:kit_make(spec[3],spec[4]) or nil
      self:usb_beat()  -- critic 108 M-3
      local digest=plain and sha_of_text(UB.tgz_digest_input(plain)) or nil
      if same and digest~=nil and digest==pm[dk] and pm.files[part] then plain=nil end
      local done=false
      if plain~=nil then
        local enc=self:usb_encrypt(plain,pub)
        self:usb_beat()
        if enc then
          if part=='cfg.tgz.hse' and pm.files['cfg.tgz.hse'] and same then local old=prevget('cfg.tgz.hse');if old then out['cfg-prev.tgz.hse']=old end end
          out[part]=enc;meta[dk]=digest;done=true
        end
      end
      if not done then
        local keep=(part=='cfg.tgz.hse') and {part,'cfg-prev.tgz.hse'} or {part}
        for _,n in ipairs(keep) do if pm.files[n] and same then local old=prevget(n);if old then out[n]=old end end end  -- critic 108 H-1
        if pm[dk] and out[part] then meta[dk]=pm[dk] end
      end
    end
  end
  return out,meta
end
function App:usb_keygen(phrase)  -- see py usb_keygen (the phrase never on flash)
  if type(phrase)~='string' or #phrase<UB.PASS_MIN or string.find(phrase,'[\r\n]') then
    return self:say(C('OWN-USB-RECOVER-REFUSED'),{{'mode','keygen'},{'why','phrase'}}),nil  -- one line: openssl reads line 1
  end
  if UB.setting(self.settings.usb_logs)==0 then return self:say(C('OWN-USB-RECOVER-REFUSED'),{{'mode','keygen'},{'why','off'}}),nil end
  local ro=self:owner_write_refused('usb-keygen')  -- a12-108: the keys must persist (see py)
  if ro then return ro,nil end
  local d=self:r('kit-key')
  usb_mkram(d)
  os.execute("chmod 700 '"..d.."'")
  local pf=d..'/pass'
  local f=io.open(pf,'wb')
  if f then f:write(phrase);f:close() end
  os.execute("chmod 600 '"..pf.."'")
  local rc=self.ctx:run({'sh',App.KIT_SRC..'/hs-crypt.sh','keygen',d..'/priv.pem',d..'/pub.pem',pf},nil,nil,120)
  local ksalt,kkey=nil,nil
  if rc==0 then  -- a12-108 X4: k_auth of the same phrase, a new salt (see py usb_keygen)
    local rk,ko=self.ctx:run({'sh',App.KIT_SRC..'/hs-crypt.sh','kauth',pf,'new'},nil,nil,120)
    if rk==0 then ksalt,kkey=UB.kauth_out(ko) end
    if ksalt==nil then rc=(rk~=0) and rk or 5 end
  end
  os.remove(pf)
  local priv,pub=E.read_file(d..'/priv.pem'),E.read_file(d..'/pub.pem')
  os.remove(d..'/priv.pem');os.remove(d..'/pub.pem')
  if rc~=0 or not priv or not pub or ksalt==nil then
    return self:say(C('OWN-USB-RECOVER-REFUSED'),{{'mode','keygen'},{'why',(rc==3) and 'crypto' or 'keygen'},{'rc',rc}}),nil
  end
  -- critic 108 M-2: k_auth first, the public key last; a failed write or a flash read-only meanwhile puts both back (see py)
  local pa,pp=self:p(UB.AUTH_FILE),self:p('kit-pub.pem')
  local olda,oldp=E.read_file(pa),E.read_file(pp)
  local wrote=pcall(function()
    E.write_bytes(pa,UB.auth_text(ksalt,kkey),true,'0600')
    E.write_bytes(pp,pub,true,'0644')
  end)
  if not wrote or self:flash_ro() then
    for _,x in ipairs({{pp,oldp,'0644'},{pa,olda,'0600'}}) do
      pcall(function() if x[2]==nil then E.remove_durable(x[1]) else E.write_bytes(x[1],x[2],true,x[3]) end end)
    end
    if self:flash_ro() then return self:owner_write_refused('usb-keygen'),nil end
    return self:say(C('OWN-USB-RECOVER-REFUSED'),{{'mode','keygen'},{'why','keygen'},{'rc',5}}),nil
  end
  E.write_bytes(self:r('usb-key.pem'),priv,false,'0600')
  return self:say(C('OWN-USB-KEY'),{{'pub',string.sub(sha_of_text(pub) or '',1,12)}}),priv
end
function App:usb_recover_check()  -- see py (only the installed program, --check)
  local ws=E.read_json(self:r(App.USB_FILE))
  local kit=type(ws)=='table' and ws.kit or nil
  if type(kit)~='string' or not UB.path_ok(kit) then
    return self:say(C('OWN-USB-RECOVER-REFUSED'),{{'mode','check'},{'why','kit-missing'}}),{}
  end
  local rc,out=self.ctx:run({'sh',App.KIT_SRC..'/hs-recover.sh','--check','--kit',kit..'/'..UB.TOP..'/'..UB.host_dir(E.read_file(App.USB_HOST) or '')..'/recovery'},nil,nil,120)
  local lines={}
  for l in string.gmatch((out or '')..'\n','([^\n]*)\n') do if string.sub(l,1,6)=='HSREC ' then lines[#lines+1]=l end end
  while #lines>60 do table.remove(lines,1) end
  local last=lines[#lines] or ''
  local f={}
  for k,v in string.gmatch(string.sub(last,7),'(%w+)=(%S+)') do f[k]=v end
  if f.result=='ok' then return self:say(C('OWN-USB-RECOVER'),{{'mode','check'},{'why',f.why}}),lines end
  return self:say(C('OWN-USB-RECOVER-REFUSED'),{{'mode','check'},{'why',f.why or 'run'},{'rc',rc}}),lines
end
function App:usb_internal(where,e)  -- M-032 (see py)
  self.usb_errs=self.usb_errs+1
  local now=self.ctx:clock()
  if self.usb_errt==nil or now-self.usb_errt>=UB.INTERNAL_GAP or now<self.usb_errt then
    self.usb_errt=now
    pcall(App.usb_say,self,C('OWN-USB-INTERNAL'),{{'where',where},{'error',string.sub(tostring(e),1,60)},{'n',self.usb_errs}})
  end
end
function App:usb_writer_step(now)  -- see py usb_writer_step
  local written=nil
  local ok,e=pcall(function()
    local cmd=E.read_json(self:r(App.USB_CMD))
    if type(cmd)=='table' and cmd.setting~=nil then self.settings.usb_logs=UB.setting(cmd.setting) end
    if type(cmd)=='table' and cmd.warn~=nil then self.settings.usb_warn_new=UB.warn_setting(cmd.warn) end  -- 30.11 (a12-110)
    local poke=E.read_file(self:r(UB.STICK_POKE))~=nil  -- 30.11 (a12-110): the owner's choice about the stick: a look at once
    if poke then os.remove(self:r(UB.STICK_POKE)) end
    local sp=self:r(App.USB_SPOOL)
    local batches={}
    for _,n in ipairs(usb_ls(sp)) do
      local b=E.read_json(sp..'/'..n)
      batches[#batches+1]={n,b}
      for _,k in ipairs(type(b)=='table' and type(b.kinds)=='table' and b.kinds or {}) do
        local seen=false
        for _,x in ipairs(self.usb_kinds) do if x==k then seen=true end end
        if (UB.KMSG_CODE[k] or UB.KINDS_EXTRA[k]) and not seen then self.usb_kinds[#self.usb_kinds+1]=k end
      end
      local kd=type(b)=='table' and type(b.kdev)=='table' and b.kdev or {}
      for k,v in pairs(kd) do  -- 30.11 (a12-110): the partition each kernel kind named
        if UB.KMSG_CODE[k] and type(v)=='string' and string.match(v,'^/dev/sd%l+%d*$') then
          self.usb_kdev[k]=v
          if k=='dirty' then self.usb_kdirty[string.sub(v,6)]=true end
        end
      end
    end
    local checking=self:usb_fsck_poll(now)  -- 30.11 (a12-110): while a check runs no look, no kit, no watchdog (see py)
    local due=self.usb==nil or self.usb_next==nil or now>=self.usb_next or now<self.usb_next-UB.DETECT_EVERY
    if due or self.usb_mt==nil or now-self.usb_mt>=UB.MOUNTS_EVERY or now<self.usb_mt then  -- a12-109: for a look due by time too (see py)
      if not due then self.usb_mt=now end
      local all=UB.mounts(E.read_file(App.USB_MOUNTS) or '',App.USB_ROOTS)
      if UB.signature(all)~=self.usb_sig then
        due=true
        self.usb_retry=0  -- a12-109 (see py)
        local keys={}
        for _,c in ipairs(all) do keys[#keys+1]=c.dev..' '..c.dir end
        for _,k in ipairs(UB.replugged(self.usb_keys,keys)) do self.usb_bad[k]=nil;self.usb_badn[k]=nil end  -- M-033
      end
    end
    if #self.usb_kinds>0 and self:usb_kernel(now) then due=true end
    if self.usb_sett~=UB.setting(self.settings.usb_logs) or poke then due=true end
    local req=(not checking) and E.read_json(self:r(App.USB_PREP)) or nil
    if type(req)=='table' then  -- a12-108 «Подготовить флешку» (see py)
      os.remove(self:r(App.USB_PREP))
      if self:usb_prepare(req,now) then due=true end
    end
    if due and not checking then
      self.usb_next=now+UB.DETECT_EVERY
      self:usb_detect(now)
    end
    if not checking then SK.swap(self,now) end  -- a12-111: another stick in the same place = nothing more written to it (see py)
    for _,nb in ipairs(batches) do
      if not (self:usb_waits() and type(nb[2])=='table' and nb[2].kinds==nil) then  -- a13-157: a batch waits for the next take (see py)
        local okb=self:usb_write_batch(nb[2],now)
        if written==nil then written=okb else written=written and okb end
        local rest=(not okb) and self:usb_rest(nb[2]) or nil  -- a13-157 (see py)
        if not okb and rest==nil and type(nb[2])=='table' and type(nb[2].state)=='string' then  -- a13-158 (see py)
          self.usb_lostn=self.usb_lostn+select(2,string.gsub(nb[2].state,'\n',''))
        end
        if rest~=nil then E.write_json(sp..'/'..nb[1],rest,false) else os.remove(sp..'/'..nb[1]) end
      end
    end
    if not checking then
      SK.eject(self,now)  -- a12-111: «Безопасно извлечь» (see py)
      self:usb_watch(now)  -- a12-109: the stick watchdog (see py)
      self:usb_kit(now)  -- a12-108: the recovery kit on HSKIT (see py)
      SK.files(self,now)  -- a12-111: the trust mark and INDEX.html (see py)
    end
    self:usb_beat()
  end)
  if not ok then self:usb_internal('writer',e) end
  return written
end
function App:cmd_usb_writer(dpid)
  self.usb_writer=true
  dpid=tonumber(dpid)
  local f=io.open(self:r(App.USB_WPID),'w')
  if f then f:write(string.format('%d\n',E.pid()));f:close() end
  while true do
    local alive=false
    if dpid then local h=io.open('/proc/'..string.format('%d',dpid)..'/stat','r');if h then h:close();alive=true end end
    self:usb_writer_step(self.ctx:clock())
    if not alive or UB.setting(self.settings.usb_logs)==0 then
      self:glog_usb_step(self.ctx:clock())  -- a12-111 glog: the last records (see py)
      pcall(App.usb_pwr_release,self);break  -- a12-109 (see py)
    end
    self:glog_usb_slices(1)  -- a12-111 glog: the second in USB_POLL slices with a copy of the journal each (see py)
  end
  return C('OWN-PLAN-NOOP')
end
-- a12-111 glog: the STATE JOURNAL (see py App.glog_*; ov_glog). Every process appends to the RAM journal <ram>/gNNNNNNNN.glog only (one write);
-- the flash writer process `glog-writer <daemon pid>` copies to <conf>/glog/ (nixio write + fsync within the wear budget), the stick
-- writer (usb-writer) to <host>/glog/ on the stick every USB_POLL s; each copier keeps its offsets in RAM.
App.GLOG_WPID='glog-writer.pid'
App.GLOG_WFILE='glog-w.json'
App.GLOG_UFILE='glog-u.json'
App.GLOG_CMD='glog-cmd.json'
App.GLOG_NOTES='glog-notes'
App.GLOG_READ_MAX=256*1024
local function glog_ls(d)  -- the segment names of a folder, sorted (nixio, else `ls` - the test image)
  local out={}
  local x=App.usb_nixio
  if x and x.fs and x.fs.dir then
    local ok,it=pcall(x.fs.dir,d)
    if ok and it then for n in it do if GL.seg_ok(n) then out[#out+1]=n end end end
  else
    local p=io.popen("ls -1 '"..string.gsub(d,"'","'\\''").."' 2>/dev/null")
    if p then for n in p:lines() do if GL.seg_ok(n) then out[#out+1]=n end end;p:close() end
  end
  table.sort(out)
  return out
end
local function glog_size(p) local f=io.open(p,'rb');if not f then return nil end;local s=f:seek('end');f:close();return s end
local function glog_isdir(d) local f=io.open(d..'/.','rb');if f then f:close();return true end;return false end
local function glog_mkdir(d)
  if glog_isdir(d) then return end
  local x=App.usb_nixio
  if x and x.fs and x.fs.mkdir then x.fs.mkdir(d,700) end
  if not glog_isdir(d) then os.execute("mkdir -p '"..string.gsub(d,"'","'\\''").."' 2>/dev/null") end
end
local function glog_lines(s) local _,n=string.gsub(s,'\n','');return n end
function App:glog_on() return GL.on(self.settings.glog)==1 end
function App:glog_cfg()  -- see py glog_cfg (owner 30.11 ~18:00: + the retention)
  return {on=GL.on(self.settings.glog),mode=GL.flash_mode(self.settings.glog_flash),mb=GL.setting(self.settings.glog_flash_mb,GL.FLASH_MB),
    hours=GL.setting(self.settings.glog_flash_hours,GL.FLASH_HOURS),hours_ns=GL.setting(self.settings.glog_flash_hours_nostick,GL.NOSTICK_HOURS),
    udays=GL.setting(self.settings.glog_usb_days,GL.USB_DAYS),umb=GL.setting(self.settings.glog_usb_mb,GL.USB_MB)}
end
App.GLOG_CMD_KEYS={{'on','glog'},{'mode','glog_flash'},{'mb','glog_flash_mb'},{'hours','glog_flash_hours'},
  {'hours_ns','glog_flash_hours_nostick'},{'udays','glog_usb_days'},{'umb','glog_usb_mb'}}
local function glog_ends_text(head,tail) return GL.first_wall(head or ''),GL.last_wall(tail or '') end
local function glog_ends(path)  -- the wall ms of the first and of the last record of a segment file (see py _glog_ends)
  local f=io.open(path,'rb')
  if not f then return nil,nil end
  local head=f:read(GL.MAX_BODY+32) or ''
  local size=f:seek('end')
  f:seek('set',math.max(0,size-GL.TAIL))
  local tail=f:read(GL.TAIL) or ''
  f:close()
  return glog_ends_text(head,tail)
end
local okgx,gx=pcall(require,'nixio')
function App:glog_wall_ms()  -- ms of the wall clock: nixio.gettimeofday (Ctx:wall() = os.time() has whole seconds only); a test's clock as set
  if rawget(self.ctx,'wall')==nil and okgx and type(gx)=='table' and gx.gettimeofday then
    local s,u=gx.gettimeofday()
    return s*1000+math.floor(u/1000)
  end
  local w=self.ctx:wall()
  if type(w)=='number' and w>0 then return math.floor(w*1000) end
  return 0
end
function App:glog_put(typ,payload)  -- see py glog_put (never raises)
  if not self:glog_on() then return false end
  local ok=pcall(function()
    self.glog_n=(self.glog_n or 0)+1
    self.glog_pid=self.glog_pid or E.pid()
    self.glog_boot=self.glog_boot or self.ctx:boot_id()  -- one process lives in one boot
    local line=GL.record(math.floor(self.ctx:clock()*1000),self:glog_wall_ms(),self.glog_boot,self.glog_pid,self.glog_n,typ,payload)
    local path=self:glog_seg(#line)
    local f=io.open(path,'ab')
    if not f then error('open',0) end
    f:setvbuf('full',#line+64)  -- ONE write() of the whole record (O_APPEND: never mixed with another process's record)
    f:write(line);f:close()
  end)
  if not ok then self.glog_lost=(self.glog_lost or 0)+1;return false end
  return true
end
function App:glog_ram_segs(d)
  local segs={}
  for _,x in ipairs(glog_ls(d)) do local s=glog_size(d..'/'..x);if s then segs[#segs+1]={x,s} end end
  return segs
end
function App:glog_seg(n)  -- see py _glog_seg (the segments lie in <ram> itself: no folder to make, no fork)
  local d=self.ram
  if self.glog_cur then
    local s=glog_size(d..'/'..self.glog_cur)
    if s and s+n<=GL.RAM_SEG then return d..'/'..self.glog_cur end
  end
  local segs=self:glog_ram_segs(d)
  local cur=nil
  if #segs>0 and segs[#segs][2]+n<=GL.RAM_SEG then cur=segs[#segs][1] end
  if cur==nil then
    local names={}
    for i,s in ipairs(segs) do names[i]=s[1] end
    cur=GL.next_seg(names)
    segs[#segs+1]={cur,0}
  end
  for _,x in ipairs(GL.trim(segs,GL.RAM_MAX-GL.RAM_SEG)) do os.remove(d..'/'..x) end  -- room for the new one (see py)
  self.glog_cur=cur
  return d..'/'..cur
end
function App:glog_pkg()
  local s=E.read_file(App.OPKG_CONTROL)
  local v=s and string.match(s,'\nVersion:%s*(%S+)') or (s and string.match(s,'^Version:%s*(%S+)')) or nil
  return v and string.sub(v,1,40) or nil
end
function App:glog_start(role) return self:glog_put('B',GL.enc({role=role,v=GL.VERSION,pkg=self:glog_pkg()})) end
function App:glog_state(core,now)  -- see py glog_state (never raises)
  if not self:glog_on() or type(core)~='table' then return nil end
  local ok,res=pcall(function()
    local ctl=E.read_json(self:r('ctl.json'))
    local hosts=self:walk_hosts()
    local st=GL.state(core,ctl,hosts,false)
    local key=GL.state_key(st)
    local due=GL.state_due(self.glog_key,self.glog_kt,key,now)
    if due==nil then return nil end
    if due=='key' or self.glog_kt==nil then
      st=GL.state(core,ctl,hosts,true);self.glog_kt=now
      if self.wear_rec~=nil then st.wear=self.wear_rec;self.wear_rec=nil end  -- a12-111 wear: the daily record (see py)
    end
    self.glog_key=key
    self:glog_put('S',GL.snap_text(st))  -- nanohigh H04 (see py)
    return due
  end)
  if not ok then self:usb_internal('glog',res);return nil end
  return res
end
-- ---- the copiers ----
function App:glog_take(offs,cap)  -- see py glog_take -> data, offs, lost
  cap=cap or App.GLOG_READ_MAX
  local d=self.ram
  local names=glog_ls(d)
  local o={}
  for k,v in pairs(offs or {}) do if type(k)=='string' and type(v)=='number' then o[k]=v end end
  local lost,known=0,nil
  for k in pairs(o) do local x=GL.seg_num(k);if x and (known==nil or x>known) then known=x end end
  if known and #names>0 then lost=math.max(0,GL.seg_num(names[1])-known-1) end
  local have={}
  for _,n in ipairs(names) do have[n]=true end
  for k in pairs(o) do if not have[k] then o[k]=nil end end
  local out,size={},0
  for _,n in ipairs(names) do
    if size>=cap then break end
    local off=o[n] or 0
    local f=io.open(d..'/'..n,'rb')
    if f then
      f:seek('set',off)
      local data=f:read(cap-size) or ''
      f:close()
      local k=GL.complete(data)
      if k>0 then out[#out+1]=string.sub(data,1,k);size=size+k;o[n]=off+k
      elseif o[n]==nil then o[n]=off end
    end
  end
  return table.concat(out),o,lost
end
function App:glog_note(code,fields)
  pcall(function()
    local d=self:r(App.GLOG_NOTES)
    glog_mkdir(d)
    self.glog_ns=(self.glog_ns or 0)+1
    E.write_json(d..'/'..UB.batch_name(self.ctx:clock(),self.glog_ns),{code,fields},false)
  end)
end
function App:glog_notes_take()
  local d=self:r(App.GLOG_NOTES)
  for _,n in ipairs(usb_ls(d)) do
    local x=E.read_json(d..'/'..n)
    os.remove(d..'/'..n)
    if type(x)=='table' and type(x[1])=='string' and GL.NOTE_CODES[x[1]] and type(x[2])=='table' then
      local fs={}
      for _,fl in ipairs(x[2]) do if type(fl)=='table' and fl[1]~=nil then fs[#fs+1]={fl[1],fl[2]} end end
      self:say(x[1],fs)
    end
  end
end
local function num0(v) if type(v)=='number' then return v end;return 0 end
function App:glog_wstart(now)  -- see py glog_wstart
  local boot=self.ctx:boot_id()
  local x=E.read_json(self:r(App.GLOG_WFILE))
  if type(x)~='table' or x.boot~=boot then x={} end
  local offs=type(x.offs)=='table' and x.offs or {}
  local it=x.intent
  if type(it)=='table' and GL.seg_ok(it.seg) and type(it.offs)=='table' and type(it.size)=='number' and type(it.len)=='number' then
    local sz=glog_size(self:p(GL.DIR)..'/'..it.seg)  -- see py: the batch of a killed writer landed whole = its offsets
    if sz and sz>=it.size+it.len then offs=it.offs end
  end
  self.gw={boot=boot,offs=offs,seg=nil,size=0,n=num0(x.n),lost=num0(x.lost),drop=num0(x.drop),
    errs=num0(x.errs),saver=nil,err_t=nil,hb=nil,pend='',poffs=nil,last=nil,b=GL.bucket(now),trim_t=nil,oldest=nil,keep_h=nil}
  local torn,bad,prev=0,0,nil
  local d=self:p(GL.DIR)
  local ok,e=pcall(function()
    if not self:flash_ro() then glog_mkdir(d) end
    local names=glog_ls(d)
    if #names>0 then
      prev=names[#names]
      local s=GL.scan(E.read_file(d..'/'..prev) or '')
      torn,bad=s.torn,s.bad
    end
    self.gw.seg=GL.next_seg(names)
  end)
  if not ok then self.gw.seg=GL.seg_name(1);self:glog_werr(e,now) end
  if torn>0 or bad>0 then self:glog_note(C('OWN-GLOG-TORN'),{{'where','flash'},{'seg',prev},{'torn',torn},{'bad',bad}}) end
  local cfg=self:glog_cfg()
  self:glog_note(C('OWN-GLOG-WRITER'),{{'where','flash'},{'seg',self.gw.seg},{'mode',cfg.mode},{'mb',cfg.mb}})
  return self.gw
end
function App:glog_werr(e,now)
  local gw=self.gw
  gw.errs=gw.errs+1
  if gw.err_t==nil or now-gw.err_t>=600 or now<gw.err_t then
    gw.err_t=now
    local name
    if type(e)=='table' and e.glog then name=UB.err_name(e.num,e.msg) else name=UB.err_name(nil,tostring(e)) end
    self:glog_note(C('OWN-GLOG-WRITE-FAILED'),{{'where','flash'},{'error',name}})
  end
end
function App:glog_commit(data,cfg)  -- see py glog_commit
  local gw=self.gw
  local d=self:p(GL.DIR)
  if gw.size>0 and gw.size+#data>GL.FLASH_SEG then
    local names=glog_ls(d)
    names[#names+1]=gw.seg
    gw.seg=GL.next_seg(names);gw.size=0
  end
  local path=d..'/'..gw.seg
  local new=glog_size(path)==nil
  local x=App.usb_nixio
  if x and x.open then
    local fh,c1,c2=x.open(path,x.open_flags('wronly','creat','append'),600)  -- nixio mode digits (600 = rw-------)
    if not fh then error({glog=true,num=c1,msg=tostring(c2 or c1)},0) end
    local pos=1
    while pos<=#data do
      local n,e1,e2=fh:write(string.sub(data,pos,pos+65535))
      if not n then fh:close();error({glog=true,num=e1,msg=tostring(e2 or e1)},0) end
      pos=pos+n
    end
    fh:sync();fh:close()
  else
    local f,err=io.open(path,'ab')  -- the test image (no nixio, no fsync)
    if not f then error({glog=true,msg=tostring(err)},0) end
    f:write(data);f:close()
  end
  gw.size=gw.size+#data
  if new then
    E.sync_dir(d)
    gw.trim_t=nil  -- a new segment: the trims at the end of this step (see py)
  end
end
function App:glog_stick_active()  -- see py glog_stick_active
  local ws=E.read_json(self:r(App.USB_FILE))
  return type(ws)=='table' and ws.target=='usb' and self:usb_ws_fresh(ws,self.ctx:clock()) and self:glog_on()
end
function App:glog_flash_trim(cfg)  -- see py glog_flash_trim (owner 30.11 ~18:00: the flash keeps hours)
  local gw=self.gw
  local d=self:p(GL.DIR)
  local keep_h=self:glog_stick_active() and cfg.hours or cfg.hours_ns
  gw.keep_h=keep_h
  local names=glog_ls(d)
  if self:clock_synced() then
    local now_ms=self:glog_wall_ms()
    for i=1,#names-1 do
      local n=names[i]
      if n==gw.seg then break end
      local _,last=glog_ends(d..'/'..n)
      if not GL.age_old(last,now_ms,keep_h*3600000) then break end
      if not os.remove(d..'/'..n) then break end
    end
  end
  local segs={}
  for _,n in ipairs(glog_ls(d)) do local s=glog_size(d..'/'..n);if s then segs[#segs+1]={n,s} end end
  for _,n in ipairs(GL.trim(segs,cfg.mb*1024*1024)) do os.remove(d..'/'..n) end
  gw.oldest=nil
  for _,n in ipairs(glog_ls(d)) do
    local first=glog_ends(d..'/'..n)
    if first~=nil then gw.oldest=first;break end
  end
end
function App:glog_wstate(gw,cfg,intent)
  E.write_json(self:r(App.GLOG_WFILE),{hb=gw.hb,boot=gw.boot,offs=gw.offs,seg=gw.seg,n=gw.n,lost=gw.lost,drop=gw.drop,saver=gw.saver,
    errs=gw.errs,mode=cfg.mode,pid=self.glog_pid or E.pid(),oldest=gw.oldest,keep_h=gw.keep_h,intent=intent},false)
end
function App:glog_intent(gw,cfg)  -- see py _glog_intent
  local seg,size=gw.seg,gw.size
  if size>0 and size+#gw.pend>GL.FLASH_SEG then seg,size=nil,0 end
  if seg~=nil then size=glog_size(self:p(GL.DIR)..'/'..seg) or 0 end
  self:glog_wstate(gw,cfg,seg~=nil and {seg=seg,size=size,len=#gw.pend,offs=gw.poffs} or nil)
end
function App:glog_wstep(now,force)  -- see py glog_wstep (never raises)
  local gw=self.gw
  local ok,res=pcall(function()
    local cmd=E.read_json(self:r(App.GLOG_CMD))
    if type(cmd)=='table' then for _,ks in ipairs(App.GLOG_CMD_KEYS) do if cmd[ks[1]]~=nil then self.settings[ks[2]]=cmd[ks[1]] end end end
    local cfg=self:glog_cfg()
    local base=gw.poffs~=nil and gw.poffs or gw.offs
    local data,offs,lost=self:glog_take(base)
    if lost>0 then
      gw.lost=gw.lost+lost
      self:glog_note(C('OWN-GLOG-LOST'),{{'where','flash'},{'segments',lost}})
    end
    if data~='' or gw.poffs==nil then gw.pend=gw.pend..data;gw.poffs=offs end
    local plan=nil
    local off=cfg.on~=1 or cfg.mode==0 or self:flash_ro()
    if off then
      if gw.pend~='' then plan='drop' end
    else
      plan=GL.flash_plan(gw.b,now,#gw.pend,cfg.mode,gw.last)
      if plan=='wait' and force then plan='commit' end
    end
    if plan=='commit' then
      self:glog_intent(gw,cfg)
      local okc,e=pcall(App.glog_commit,self,gw.pend,cfg)
      if okc then
        GL.flash_spent(gw.b,#gw.pend)
        gw.n=gw.n+glog_lines(gw.pend)
        gw.last=now
        gw.offs,gw.pend,gw.poffs=gw.poffs,'',nil
      else
        self:glog_werr(e,now)
        if #gw.pend>GL.RAM_SEG then
          gw.drop=gw.drop+glog_lines(gw.pend)
          gw.offs,gw.pend,gw.poffs=gw.poffs,'',nil
        end
      end
    elseif plan=='drop' then
      if not off then gw.drop=gw.drop+glog_lines(gw.pend) end
      gw.offs,gw.pend,gw.poffs=gw.poffs,'',nil
    end
    local sv=nil
    if cfg.on==1 and cfg.mode~=0 then sv=GL.saver(gw.b) end
    if sv~=gw.saver then
      if sv~=nil then self:glog_note(C('OWN-GLOG-SAVER'),{{'why',sv},{'mb_hour',math.floor(gw.b.hb/(1024*1024))},{'dropped',gw.drop}}) end
      gw.saver=sv
    end
    local trim=gw.trim_t==nil or now-gw.trim_t>=GL.TRIM_EVERY or now<gw.trim_t
    if trim and not self:flash_ro() then
      gw.trim_t=now
      local okt,et=pcall(App.glog_flash_trim,self,cfg)
      if not okt then self:glog_werr(et,now) end
    end
    if trim or gw.hb==nil or now-gw.hb>=1 or now<gw.hb or plan=='commit' or plan=='drop' then
      gw.hb=now
      self:glog_wstate(gw,cfg)
    end
    return plan
  end)
  if not ok then self:usb_internal('glog-writer',res);return nil end
  return res
end
function App:cmd_glog_writer(dpid)  -- see py cmd_glog_writer
  dpid=tonumber(dpid)
  local me=E.pid()
  self.glog_pid=me
  local f=io.open(self:r(App.GLOG_WPID),'w')
  if f then f:write(string.format('%.0f\n',me));f:close() end
  self:glog_start('glog-writer')
  self:glog_wstart(self.ctx:clock())
  while true do
    local alive=false
    if dpid then local h=io.open('/proc/'..string.format('%.0f',dpid)..'/stat','r');if h then h:close();alive=true end end
    local s=E.read_file(self:r(App.GLOG_WPID))
    local mine=s~=nil and tonumber(string.match(s,'^(%d+)'))==me
    local cfg=self:glog_cfg()
    local fin=(not alive) or (not mine) or cfg.on~=1 or cfg.mode==0
    self:glog_wstep(self.ctx:clock(),fin)
    if fin then break end
    self.ctx:sleep(GL.POLL)
  end
  return C('OWN-PLAN-NOOP')
end
function App:glog_writer_alive()
  local s=E.read_file(self:r(App.GLOG_WPID))
  local pid=s and tonumber(string.match(s,'^(%d+)')) or nil
  return self:worker_alive(pid,'glog-writer')
end
function App:glog_spawn(now)  -- see py glog_spawn
  if self.glog_spawn_t~=nil and now-self.glog_spawn_t>=0 and now-self.glog_spawn_t<30 then return false end
  self.glog_spawn_t=now
  local argv={LUA_BIN,SCRIPT,'--conf',self.conf,'--ram',self.ram,'glog-writer',string.format('%.0f',E.pid())}
  local root=self.root or ''
  if root~='' then E.write_json(root..'/glog-spawned.json',argv,false);return true end
  local q={}
  for i,x in ipairs(argv) do q[i]="'"..string.gsub(x,"'","'\\''").."'" end
  os.execute(table.concat(q,' ')..' </dev/null >/dev/null 2>&1 &')
  return true
end
local function same_cfg(a,b)
  if type(a)~='table' or type(b)~='table' then return false end
  for _,ks in ipairs(App.GLOG_CMD_KEYS) do if a[ks[1]]~=b[ks[1]] then return false end end
  return true
end
function App:glog_tick(now)  -- see py glog_tick (never raises)
  local ok,res=pcall(function()
    now=now or self.ctx:clock()
    local cfg=self:glog_cfg()
    if not same_cfg(cfg,self.glog_cfgw) then E.write_json(self:r(App.GLOG_CMD),cfg,false);self.glog_cfgw=cfg end
    self:glog_notes_take()
    if cfg.on~=1 or cfg.mode==0 then return false end
    local ws=E.read_json(self:r(App.GLOG_WFILE))
    local fresh=type(ws)=='table' and type(ws.hb)=='number' and now-ws.hb>=-5 and now-ws.hb<=GL.WRITER_STALE
    if not self:glog_writer_alive() then return self:glog_spawn(now) end
    if not fresh and type(ws)=='table' and ws.boot==self.ctx:boot_id() and not self.glog_hung then
      self.glog_hung=true
      self:say(C('OWN-GLOG-WRITER-HUNG'),{{'seconds',type(ws.hb)=='number' and math.floor(now-ws.hb) or nil},{'pid',ws.pid}})
      self.glog_spawn_t=nil
      return self:glog_spawn(now)
    end
    if fresh then self.glog_hung=false end
    return true
  end)
  if not ok then self:usb_internal('glog',res);return false end
  return res
end
-- ---- the stick copier (inside usb-writer; see py glog_usb_step) ----
function App:glog_usb_step(now)
  local cur=type(self.usb)=='table' and self.usb or {}
  if not self:glog_on() and cur.target=='usb' then  -- a13-153: switched on on the page (see py)
    local cmd=E.read_json(self:r(App.GLOG_CMD))
    if type(cmd)=='table' and cmd.on==1 then self.settings.glog=1 end
  end
  if not self:glog_on() or cur.target~='usb' or type(cur.dir)~='string' or type(cur.sub)~='string' or App.usb_nixio==nil then return false end
  if self.gu==nil then
    local x=E.read_json(self:r(App.GLOG_UFILE))
    if type(x)~='table' or x.boot~=self.ctx:boot_id() then x={} end
    self.gu={boot=self.ctx:boot_id(),offs=type(x.offs)=='table' and x.offs or {},seg=nil,size=0,take=nil,n=num0(x.n),lost=num0(x.lost),
      trim_t=nil,oldest=x.oldest}
  end
  local gu=self.gu
  local function ustate() E.write_json(self:r(App.GLOG_UFILE),{boot=gu.boot,offs=gu.offs,seg=gu.seg,size=gu.size,n=gu.n,lost=gu.lost,oldest=gu.oldest},false) end
  local ok,e=pcall(function()
    local data,offs,lost=self:glog_take(gu.offs)
    if lost>0 then gu.lost=gu.lost+lost end
    local trim=gu.trim_t==nil or now-gu.trim_t>=GL.TRIM_EVERY or now<gu.trim_t
    if data=='' and not trim then gu.offs=offs;return false end
    local cmd=E.read_json(self:r(App.GLOG_CMD))  -- the daemon's values of the stick copy (see py)
    if type(cmd)=='table' then
      for _,ks in ipairs(App.GLOG_CMD_KEYS) do
        if cmd[ks[1]]~=nil and (ks[1]=='udays' or ks[1]=='umb' or ks[1]=='on') then self.settings[ks[2]]=cmd[ks[1]] end
      end
    end
    local mb=GL.setting(self.settings.glog_usb_mb,GL.USB_MB)
    local p,dev=self:usb_base(cur.dir,cur.sub..'/'..GL.DIR)
    if data=='' then
      self:glog_usb_trim(p,dev,mb,{})
      gu.trim_t=now
      gu.offs=offs
      ustate()
      return false
    end
    if gu.seg==nil or gu.take~=self.usb_take or gu.size+#data>GL.USB_SEG then
      local all={}
      for _,n in ipairs(usb_lsx(p)) do if GL.seg_ok(n) then all[#all+1]=n end end
      if gu.seg then all[#all+1]=gu.seg end
      gu.seg,gu.size,gu.take=GL.next_seg(all),0,self.usb_take
      trim=true
    end
    local path=p..'/'..gu.seg
    local new=self:usb_lstat(path)==nil
    self:usb_node(path,'reg',dev)
    local fh=self:usb_fopen(path,dev,'append')
    local pos=1
    while pos<=#data do
      local n,c1,c2=fh:write(string.sub(data,pos,pos+65535))
      if not n then fh:close();error(usb_err(type(c2)=='string' and c2 or tostring(c1),type(c1)=='number' and c1 or nil),0) end
      pos=pos+n
    end
    fh:sync();fh:close()
    if new then usb_sync(p) end
    if trim then
      self:glog_usb_trim(p,dev,mb,{[gu.seg]=true})
      gu.trim_t=now
    end
    gu.size=gu.size+#data
    gu.n=gu.n+glog_lines(data)
    gu.offs=offs
    ustate()
    self.usb_ok_t=now
    return true
  end)
  if not ok then
    gu.seg=nil
    pcall(App.usb_fail,self,usb_ename(e),'write')
    return false
  end
  return e
end
function App:glog_usb_ends(path,dev)  -- see py _glog_usb_ends (a stick segment is at most USB_SEG: read whole, never through a link)
  local fh=self:usb_fopen(path,dev,'read')
  local s=usb_fread(fh,GL.USB_SEG*2) or ''
  return glog_ends_text(string.sub(s,1,GL.MAX_BODY+32),string.sub(s,math.max(1,#s-GL.TAIL+1)))
end
function App:glog_usb_trim(p,dev,mb,keep)  -- see py _glog_usb_trim (owner 30.11 ~18:00: the stick keeps glog_usb_days)
  local gu=self.gu
  local days=GL.setting(self.settings.glog_usb_days,GL.USB_DAYS)
  local function segs_of()
    local out={}
    for _,n in ipairs(usb_lsx(p)) do if GL.seg_ok(n) then out[#out+1]=n end end
    return out
  end
  local names=segs_of()
  if self:clock_synced() then
    local now_ms=self:glog_wall_ms()
    for i=1,#names-1 do
      local n=names[i]
      if keep[n] then break end
      local _,last=self:glog_usb_ends(p..'/'..n,dev)
      if not GL.age_old(last,now_ms,days*86400000) then break end
      self:usb_node(p..'/'..n,'reg',dev)
      os.remove(p..'/'..n)
    end
  end
  names=segs_of()
  local have,segs={},{}
  for _,n in ipairs(names) do
    have[n]=true
    local st=self:usb_lstat(p..'/'..n)
    if st~=nil and st.type=='reg' then segs[#segs+1]={n,st.size} end
  end
  for k in pairs(keep) do if not have[k] then segs[#segs+1]={k,0} end end
  for _,n in ipairs(GL.trim(segs,mb*1024*1024)) do
    self:usb_node(p..'/'..n,'reg',dev)
    os.remove(p..'/'..n)
  end
  gu.oldest=nil
  for _,n in ipairs(segs_of()) do
    local first=self:glog_usb_ends(p..'/'..n,dev)
    if first~=nil then gu.oldest=first;break end
  end
end
function App:glog_usb_slices(total)
  local k=math.max(1,math.floor((total or 1)/GL.USB_POLL+0.5))
  for _=1,k do
    self:glog_usb_step(self.ctx:clock())
    self.ctx:sleep(GL.USB_POLL)
  end
end
-- ---- the reader ----
function App:glog_dirs()
  local out={self.ram,self:p(GL.DIR)}
  for _,c in ipairs(UB.mounts(E.read_file(App.USB_MOUNTS) or '',App.USB_ROOTS)) do
    local base=c.dir..'/'..UB.TOP
    local p=io.popen("ls -1 '"..string.gsub(base,"'","'\\''").."' 2>/dev/null")
    if p then
      for h in p:lines() do
        local d=base..'/'..h..'/'..GL.DIR
        if string.match(h,'^[%w_%-]+$') and glog_isdir(d) then out[#out+1]=d end
      end
      p:close()
    end
  end
  return out
end
function App:glog_pick(names,d,t,tail)  -- see py glog_pick (the index = the first record of each segment)
  local out={}
  if t==nil then
    for i=math.max(1,#names-(tail or 2)+1),#names do out[#out+1]=names[i] end
    return out
  end
  local firsts={}
  for i,n in ipairs(names) do
    local w=nil
    local f=io.open(d..'/'..n,'rb')
    if f then
      local l=f:read('*l');f:close()
      local r=l and GL.parse(l) or nil
      if r and r.wall>0 then w=r.wall end
    end
    firsts[i]=w or false
  end
  local lo=t-2*GL.KEYFRAME*1000
  local e,s=0,1
  for i,w in ipairs(firsts) do
    if w~=false and w<=t then e=i end
    if w~=false and w<=lo then s=i end
  end
  for i=s,e do out[#out+1]=names[i] end
  return out
end
function App:glog_read(dirs,t,tail)
  local parts={}
  local info={bad=0,torn=0,segments=0,dirs=0}
  for _,d in ipairs(dirs or self:glog_dirs()) do
    if glog_isdir(d) then
      info.dirs=info.dirs+1
      local recs={}
      local names=glog_ls(d)
      if t~=nil or tail~=nil then names=self:glog_pick(names,d,t,tail or 2) end
      for _,n in ipairs(names) do
        local s=GL.scan(E.read_file(d..'/'..n) or '')
        for _,r in ipairs(s.recs) do recs[#recs+1]=r end
        info.bad=info.bad+s.bad;info.torn=info.torn+s.torn;info.segments=info.segments+1
      end
      parts[#parts+1]=recs
    end
  end
  return GL.merge(parts),info
end
local function glog_parse_t(s)
  if string.match(s,'^%d+$') then return tonumber(s) end
  local y,mo,d,h,mi,se,frac=string.match(s,'^(%d%d%d%d)%-(%d%d)%-(%d%d)[T ](%d%d):(%d%d):(%d%d)%.?(%d*)Z?$')
  if not y then return nil end
  y,mo,d=tonumber(y),tonumber(mo),tonumber(d)
  -- days from the civil date (UTC; no os.time: the router's local zone must not move it)
  if mo<=2 then y=y-1 end
  local era=math.floor(y/400)
  local yoe=y-era*400
  local mp=(mo+9)%12
  local doy=math.floor((153*mp+2)/5)+d-1
  local doe=yoe*365+math.floor(yoe/4)-math.floor(yoe/100)+doy
  local days=era*146097+doe-719468
  frac=string.sub((frac or '')..'000',1,3)
  return ((days*24+tonumber(h))*60+tonumber(mi))*60000+tonumber(se)*1000+tonumber(frac)
end
App.glog_parse_t=glog_parse_t
function App:cmd_glog_at(t,n)  -- see py cmd_glog_at
  local tt=nil
  if t and t~='' then
    tt=glog_parse_t(t)
    if tt==nil then io.write(json.encode({error='time'}),'\n');return C('OWN-PLAN-NOOP') end
  end
  local recs,info=self:glog_read(nil,tt,tt==nil and 2 or nil)
  local out={records=#recs,bad=info.bad,torn=info.torn,segments=info.segments,dirs=info.dirs}
  if tt~=nil then
    out.at=tt
    local a=GL.at(recs,tt)
    out.state=a.state or json.null;out.s_wall=a.s_wall or json.null;out.events=a.events;out.boot=a.boot or json.null
  else
    local off=GL.offsets(recs)
    local k=tonumber(n) or 20
    local last={}
    for i=math.max(1,#recs-k+1),#recs do local r=recs[i];last[#last+1]={GL.wall_of(r,off),r.t,string.sub(r.p,1,400)} end
    out.last=last
  end
  io.write(json.encode(out),'\n')
  return C('OWN-PLAN-NOOP')
end
function App:glog_view()  -- see py glog_view
  local cfg=self:glog_cfg()
  local v={on=cfg.on,flash_mode=cfg.mode,flash_mb=cfg.mb,usb_mb=cfg.umb,flash_hours=cfg.hours,flash_hours_nostick=cfg.hours_ns,usb_days=cfg.udays}
  v.ram={oldest=json.null}  -- owner 30.11 ~18:00: the oldest record time of every medium (see py)
  for _,n in ipairs(glog_ls(self.ram)) do
    local first=glog_ends(self.ram..'/'..n)
    if first~=nil then v.ram.oldest=first;break end
  end
  local ws=E.read_json(self:r(App.GLOG_WFILE))
  if type(ws)=='table' then
    local now=self.ctx:clock()
    v.flash={seg=ws.seg,n=ws.n,lost=ws.lost,drop=ws.drop,saver=ws.saver,errs=ws.errs,oldest=ws.oldest,keep_h=ws.keep_h,
      fresh=type(ws.hb)=='number' and now-ws.hb>=-5 and now-ws.hb<=GL.WRITER_STALE}
  end
  local us=E.read_json(self:r(App.GLOG_UFILE))
  if type(us)=='table' then v.usb={seg=us.seg,n=us.n,lost=us.lost,oldest=us.oldest} end
  return v
end
-- a12-111 wear (owner 30.11 ~18:00): the FLASH WEAR INDICATOR (see py App.wear_*; ov_wear)
App.WEAR_DEBUG=WR.DEBUG
App.WEAR_SYS=WR.SYS
function App:wear_read()  -- see py wear_read (read only)
  local detail=nil
  local f=io.open(App.WEAR_DEBUG,'r')
  if f then detail=WR.parse_detail(f:read(1048576) or '');f:close() end
  local sysv={}
  for _,k in ipairs(WR.SYS_KEYS) do
    local g=io.open(App.WEAR_SYS..'/'..k,'r')
    if g then local v=WR.num(g:read(64) or '');g:close();if v~=nil then sysv[k]=v end end
  end
  return WR.view(detail,sysv,self.settings.flash_rated_cycles,math.floor(self.ctx:clock()))
end
function App:wear_date()
  if not self:clock_synced() then return nil end
  local w=self.ctx:wall()
  if type(w)=='number' and w>0 then return os.date('!%Y-%m-%d',math.floor(w)) end
  return nil
end
local function wear_said_same(a,b) return a.lv==b.lv and a.bad==b.bad end
function App:wear_tick(now)  -- see py wear_tick (never raises)
  local ok,res=pcall(function()
    now=now or self.ctx:clock()
    if self.wear_t~=nil and now-self.wear_t>=0 and now-self.wear_t<WR.EVERY then return false end
    self.wear_t=now
    local x=E.read_json(self:r(WR.FILE))
    local days=(type(x)=='table' and type(x.days)=='table') and x.days or {}
    local v=self:wear_read()
    if v.src~=nil then
      local rec
      days,rec=WR.day_add(days,self:wear_date(),v.max_ec,v.mean_ec)
      if rec~=nil then self.wear_rec=rec end
    end
    v.days=days
    E.write_json(self:r(WR.FILE),v,false)
    local raw=E.read_json(self:p(WR.SAID))
    local notes,said=WR.notes(raw,v)
    if v.src~=nil and (type(raw)~='table' or not wear_said_same(said,WR.clean_said(raw))) and not self:flash_ro() then
      E.write_json(self:p(WR.SAID),said,true)
    end
    for _,n in ipairs(notes) do self:say(C(n[1]),n[2]) end
    return true
  end)
  if not ok then self:usb_internal('wear',res);return false end
  return res
end
function App:wear_view()  -- see py wear_view
  local ok,res=pcall(function()
    local x=E.read_json(self:r(WR.FILE))
    local now=self.ctx:clock()
    local r=WR.rated(self.settings.flash_rated_cycles)
    if type(x)~='table' or type(x.ts)~='number' or not (now-x.ts>=0 and now-x.ts<WR.EVERY) or x.rated~=r then
      local days=(type(x)=='table' and type(x.days)=='table') and x.days or {}
      x=self:wear_read()
      x.days=days
      if not self.state_ro then pcall(E.write_json,self:r(WR.FILE),x,false) end  -- a13-137: a read never writes (see py)
    end
    local out={}
    for _,k in ipairs(WR.VIEW) do if x[k]~=nil then out[k]=x[k] end end
    for k,v in pairs(WR.day_delta(x.days)) do out[k]=v end
    return out
  end)
  if ok then return res end
  return nil
end
-- ---- the daemon side (RAM only) ----
function App:usb_writer_alive()
  local s=E.read_file(self:r(App.USB_WPID))
  local pid=s and tonumber(string.match(s,'^(%d+)')) or nil
  return self:worker_alive(pid,'usb-writer')
end
function App:usb_spawn(now)
  if self.usb_spawn_t~=nil and now-self.usb_spawn_t>=0 and now-self.usb_spawn_t<30 then return false end
  self.usb_spawn_t=now
  local argv={LUA_BIN,SCRIPT,'--conf',self.conf,'--ram',self.ram,'usb-writer',string.format('%d',E.pid())}
  local root=self.root or ''
  if root~='' then E.write_json(root..'/usb-spawned.json',argv,false);return true end
  local q={}
  for i,x in ipairs(argv) do q[i]="'"..string.gsub(x,"'","'\\''").."'" end
  os.execute(table.concat(q,' ')..' </dev/null >/dev/null 2>&1 &')
  return true
end
function App:usb_notes_take()
  local d=self:r(App.USB_NOTES)
  for _,n in ipairs(usb_ls(d)) do
    local x=E.read_json(d..'/'..n)
    os.remove(d..'/'..n)
    if type(x)=='table' and type(x[1])=='string' and UB.NOTE_CODES[x[1]] then
      local fs={}
      for _,fl in ipairs(type(x[2])=='table' and x[2] or {}) do if type(fl)=='table' then fs[#fs+1]={fl[1],fl[2]} end end
      self:say(x[1],fs)
    end
  end
end
function App:usb_waits()  -- a13-157: the stick is only held: the lines wait in RAM (see py)
  local u=self.usb
  return type(u)=='table' and u.target~='usb' and UB.KEEP_WHY[u.why or '']==true
end
function App:usb_takes() return type(self.usb)=='table' and (self.usb.target=='usb' or self:usb_waits()) end
function App:usb_hist(rec,wall)
  if self:usb_takes() then pcall(function() UB.buf_add(self.usb_hbuf,UB.hist_line(rec,wall)) end) end
end
function App:usb_klog(lines)
  if UB.setting(self.settings.usb_logs)==0 then return end
  for _,line in ipairs(lines or {}) do
    local k=UB.kmsg_kind(line)
    if k==nil and UB.kmsg_gone(line) then k='gone' end  -- a12-109 (see py)
    if k~=nil then
      local seen=false
      for _,x in ipairs(self.usb_kinds) do if x==k then seen=true end end
      if not seen then self.usb_kinds[#self.usb_kinds+1]=k end
    end
    local kd=UB.kmsg_dev(line)
    if k~=nil and UB.KMSG_CODE[k] and kd~=nil then self.usb_kdev[k]='/dev/'..kd end  -- 30.11 (a12-110): tied to the line's partition
  end
end
function App:usb_spool(batch)
  local sp=self:r(App.USB_SPOOL)
  usb_mkram(sp)
  local total=0
  for _,n in ipairs(usb_ls(sp)) do
    local f=io.open(sp..'/'..n,'rb')
    if f then total=total+(f:seek('end') or 0);f:close() end
  end
  if total>UB.SPOOL_MAX then  -- M-029: the lines are counted as lost (see py)
    local _,ne=string.gsub(batch.ev or '','\n','');local _,nh=string.gsub(batch.hist or '','\n','')
    self.usb_buf.lost=self.usb_buf.lost+((batch.state or '')~='' and ne+nh or math.max(1,ne+nh));return false
  end
  self.usb_bseq=self.usb_bseq+1
  E.write_json(sp..'/'..UB.batch_name(self.ctx:clock(),self.usb_bseq),batch,false)
  return true
end
function App:usb_flush_all(now)  -- a13-158: the daemon ends (see py)
  for _=1,16 do
    if not self:usb_flush(now,true) or #self.usb_stl==0 then break end
    self.usb_last=nil
  end
  self.usb_buf.lost=self.usb_buf.lost+#self.usb_stl
end
function App:usb_flush(now,force)  -- the daemon's batch into the RAM spool (never the stick), see py
  if self.usb==nil or self.usb.target~='usb' then return false end
  local n=self.usb_buf.n+self.usb_hbuf.n
  for _,v in pairs(self.usb_pend) do n=n+#v end
  for _,x in ipairs(self.usb_stl) do n=n+#x end
  if not UB.flush_due(n,self.usb_last,now,force) then return false end
  self.usb_last=now
  local cp={}
  for k,v in pairs(self.usb_pend) do cp[k]=v end
  local k,size=0,0  -- a13-158 (Codex): in parts, and only what is in the spool leaves the daemon (see py)
  while k<#self.usb_stl and (k==0 or size+#self.usb_stl[k+1]<=UB.STATE_PART) do k=k+1;size=size+#self.usb_stl[k] end
  local stl=table.concat(self.usb_stl,'',1,k)
  local ok,r=pcall(App.usb_spool,self,{ev=table.concat(self.usb_buf.lines),hist=table.concat(self.usb_hbuf.lines),copies=cp,state=stl})
  if not ok then
    self.usb_buf.lost=self.usb_buf.lost+math.max(1,#self.usb_buf.lines+#self.usb_hbuf.lines)  -- M-029 (see py)
    self:usb_internal('flush',r)  -- a13-162: never silent (MT6000 28.12: every batch failed for 21 h and nothing said so)
  end
  ok=ok and r==true
  if ok then
    local left={}
    for i=k+1,#self.usb_stl do left[#left+1]=self.usb_stl[i] end
    self.usb_stl=left
    for n2,v in pairs(self.usb_pend) do self.usb_copied[n2]=v end
  end
  self.usb_buf.lines,self.usb_buf.n={},0
  self.usb_hbuf.lines,self.usb_hbuf.n={},0
  self.usb_pend={}
  return ok
end
function App:usb_mirror(now)
  if self.usb_copy_t==nil or now-self.usb_copy_t>=UB.COPY_EVERY or now<self.usb_copy_t then
    self.usb_copy_t=now
    for _,x in ipairs({{self:p(TL.FILE),'trans-log.json'},{self:r(App.TRANS_FILE),'transitions.json'}}) do
      local data=E.read_file(x[1])
      if data~=nil and data~='' and self.usb_copied[x[2]]~=data then self.usb_pend[x[2]]=data end
    end
    self:usb_conf_mirror()  -- a12-108 (d): see py
  end
  if self.usb_diag_t==nil or now-self.usb_diag_t>=UB.DIAG_EVERY or now<self.usb_diag_t then
    self.usb_diag_t=now
    local data=E.read_file(self:r('ctl.json'))
    if data~=nil then self.usb_pend['diag-ctl.json']=data end
  end
end
function App:usb_tick(now)  -- the daemon (RAM only), see py usb_tick
  local okt,et=pcall(function()
    now=now or self.ctx:clock()
    local sett=UB.setting(self.settings.usb_logs)
    local warn=UB.warn_setting(self.settings.usb_warn_new)
    if self.usb_sett~=sett or self.usb_warn~=warn then  -- 30.11 (a12-110): + the warning about a new stick
      E.write_json(self:r(App.USB_CMD),{setting=sett,warn=warn},false)
      self.usb_sett,self.usb_warn=sett,warn
    end
    local ws=E.read_json(self:r(App.USB_FILE))
    local fresh=self:usb_ws_fresh(ws,now)
    if sett==0 then self.usb={target='internal',why='off'}
    else
      if not self:usb_writer_alive() then self:usb_spawn(now) end
      if fresh then
        self.usb,self.usb_hung=ws,false
        if ws.take~=self.usb_dtake then  -- M-014 (see py)
          self.usb_dtake=ws.take
          self.usb_copied,self.usb_copy_t,self.usb_diag_t={},nil,nil
        end
      else
        if type(self.usb)=='table' and self.usb.target=='usb' and not self.usb_hung then
          self.usb_hung=true
          self:say(C('OWN-USB-SLOW'),{{'seconds',nil},{'where','hung'}})
        end
        self.usb={target=(sett==2) and 'ram' or 'internal',why=self.usb_hung and 'hung' or 'starting'}
      end
    end
    self:usb_notes_take()  -- after the state (see py)
    if #self.usb_kinds>0 then
      local kinds,kdev=self.usb_kinds,self.usb_kdev
      self.usb_kinds,self.usb_kdev={},{}
      if next(kdev)~=nil then self:usb_spool({kinds=kinds,kdev=kdev}) else self:usb_spool({kinds=kinds}) end  -- 30.11 (a12-110)
    end
    if self.usb.target=='usb' then
      self:usb_mirror(now)
      self:usb_flush(now)
    else
      if not self:usb_waits() then
        self.usb_buf.lines,self.usb_buf.n={},0
        self.usb_hbuf.lines,self.usb_hbuf.n={},0
        self.usb_stl={}
      end
      self.usb_pend={}
    end
    self:usb_absent(now,sett)
    SK.answers(self)  -- a12-111: the owner's Telegram answers about a waiting stick (see py)
    self:usb_dsave()
  end)
  if not okt then self:usb_internal('daemon',et);pcall(App.usb_dsave,self) end  -- M-032: never silent (see py)
end
function App:usb_absent(now,sett)  -- M-001 (see py)
  if sett==0 or self.usb.target=='usb' then self.usb_abs_t=nil;return end
  if self.usb_abs_t==nil or now<self.usb_abs_t then self.usb_abs_t=now end
  if now-self.usb_abs_t>=UB.ABSENT_REMIND and (self.usb_remind==nil or now-self.usb_remind>=UB.REMIND_GAP or now<self.usb_remind) then
    self.usb_remind=now
    self:say(C('OWN-USB-ABSENT-LONG'),{{'hours',math.floor((now-self.usb_abs_t)/3600)},{'why',self.usb.why},{'code',self.usb.code}})
  end
end
function App:usb_dsave()
  local d={lost=self.usb_buf.lost+self.usb_hbuf.lost,errs=self.usb_errs}
  if self.usb_dfile==nil or self.usb_dfile.lost~=d.lost or self.usb_dfile.errs~=d.errs then
    E.write_json(self:r(App.USB_DFILE),d,false)
    self.usb_dfile=d
  end
end
-- a12-108 «одно ядро данных»: the daemon's ONE published snapshot <ram>/core.json (see py core_build .. core_logs)
local function proc_first(path,key)
  local s=E.read_file(path)
  if not s then return nil end
  if key==nil then return string.match(s,'^%s*(%S+)') end
  local v=string.match(s,'\n'..key..':%s+(%d+)') or string.match(s,'^'..key..':%s+(%d+)')
  return v and tonumber(v) or nil
end
function App:core_build(now)
  local model=self:model() or {}
  local ctl=E.read_json(self:r('ctl.json'))
  if type(ctl)~='table' then ctl={} end
  local tun,ids={},{}
  for _,t in ipairs(model.tunnels or {}) do if type(t)=='table' and type(t.id)=='string' then tun[t.id]=t;ids[#ids+1]=t.id end end
  table.sort(ids)
  local chans,tunnels={},{}
  for _,c in ipairs(model.channels or {}) do
    if type(c)=='table' then chans[#chans+1]={id=c.id,role=c.role,carrier=c.active,server=(tun[c.active] or {}).active} end
  end
  for _,k in ipairs(ids) do tunnels[#tunnels+1]={id=k,server=tun[k].active,dev=tun[k].dev} end
  local tr={}
  for k in pairs(((self.trans or {}).open) or {}) do tr[#tr+1]=k end
  table.sort(tr)
  local g=E.read_json(self:r('guard.json'))
  local w=self.ctx:wall()
  local br=ctl.bridge
  local core={v=UB.CORE_VERSION,seq=self.core_seq,t=(type(w)=='number' and w>0) and math.floor(w) or 0,synced=self:clock_synced()==true,
    boot=self.ctx:boot_id(),up=math.floor(now*10+0.5)/10,mode=self:mode(),wan=ctl.wan,bridge=type(br)=='table' and br.from or nil,
    channels=chans,tunnels=tunnels,guard=type(g)=='table' and g or nil,trans=tr,last=self.last_code,
    logs=UB.view(type(self.usb)=='table' and self.usb or nil,self.settings.usb_logs),
    load=proc_first('/proc/loadavg'),mem=proc_first('/proc/meminfo','MemAvailable')}
  -- a12-108 tg: the boot timeline and the probe quality of every tunnel (see py core_build)
  if type(self.bt)=='table' then core.bt=self.bt end
  core.bypass=self.wbp_n  -- a13-162: LAN packets past the tunnels since the counter was set up (nil = not counted)
  local on={}
  for _,k in ipairs(ids) do if (tun[k].kind or 'wg')=='wg' then on[k]=tun[k].active end end
  for k,dev in pairs(Mode.alive_devs(self.ovcheck)) do if on[k]==nil then on[k]=self:online_ovpn_idn(k,dev) end end
  local ex=self.wb~=nil and W.exits(self.wb.book,on) or {}
  if next(ex)~=nil then core.exit=ex end  -- a13-162: the country each carrier leaves from, as the site itself saw it
  local q={}
  local stats=type(ctl.stats)=='table' and ctl.stats or {}
  local tids={}
  for tid in pairs(stats) do if type(tid)=='string' then tids[#tids+1]=tid end end
  table.sort(tids)
  for _,tid in ipairs(tids) do
    local x=stats[tid]
    if type(x)=='table' then
      local y={}
      if type(x.rtt)=='number' and x.rtt==x.rtt and x.rtt>=0 then y.rtt=math.floor(x.rtt+0.5) end
      if type(x.ring)=='string' and x.ring~='' then
        local _,zeros=string.gsub(x.ring,'0','')
        y.loss=math.floor(zeros*100/#x.ring)
      end
      q[tid]=y
    end
  end
  core.q=q
  if self.nl~=nil then core.net=NL.view(self.nl,self.nl_obs) end  -- a12-111 stick week (see py)
  return core
end
function App:core_publish(now)
  local ok,res=pcall(function()
    now=now or self.ctx:clock()
    self.core_seq=self.core_seq+1
    local core=self:core_build(now)
    E.write_json(self:r(UB.CORE),core,false)
    self:glog_state(core,now)  -- a12-111 glog (see py)
    self:nl_loop(now)  -- a12-111 stick week (see py)
    if self:usb_takes() and UB.rec_setting(self.settings.usb_state)==1 then  -- a13-158: also while the stick is only held (see py)
      self.usb_stl[#self.usb_stl+1]=json.encode(core)..'\n'
      while #self.usb_stl>UB.STATE_KEEP do table.remove(self.usb_stl,1);self.usb_buf.lost=self.usb_buf.lost+1 end
    end
    return core
  end)
  if not ok then self:usb_internal('core',res);return nil end
  return res
end
function App:core_view()
  local x=E.read_json(self:r(UB.CORE))
  if type(x)=='table' and x.v==UB.CORE_VERSION then return x end
  return nil
end
-- a12-108 tg: the boot timeline of this boot and the last sign of life on flash (ov_boottl; see py bt_start / bt_mark / bt_observe /
-- alive_stamp)
function App:bt_start()
  local ok,bt=pcall(function()
    local b=self.ctx:boot_id()
    local x=BT.clean(E.read_json(self:r(BT.FILE)),b)
    local fresh=x==nil
    if x==nil then
      x=BT.new(b,self.ctx:clock(),E.read_json(self:p(BT.ALIVE_FILE)))
      E.write_json(self:r(BT.FILE),x,false)
    end
    return {x,fresh}
  end)
  self.bt=ok and bt[1] or nil
  if ok and self.daemon then  -- a12-111 stick week: the facts of the previous boot / a syslog excerpt of a restart (see py)
    if bt[2] then self:nl_boot(bt[1]) else self:nl_sys_add('restart',nil) end
  end
  return self.bt
end
-- a12-111 stick week (owner 01.12): the INTERNET-LOSS RECORDER (ov_netlog; it only observes, never decides). See py App.nl_*.
App.NL_WRITE_EVERY=10
App.NL_RUN='/etc/homensai-vpn/service-run.json'
App.NL_PSTORE='/sys/fs/pstore'
App.NL_WDT='/sys/class/watchdog/watchdog0/bootstatus'
App.NL_PSTORE_LINES=20
App.NL_LOGREAD={'logread','-l',tostring(NL.SYS_READ)}  -- lesson 14: the only use (see py NL_LOGREAD)
function App:nl_load()
  if self.nl~=nil then return self.nl end
  local ok=pcall(function()
    local x=E.read_json(self:r(NL.FILE))
    self.nl_hist=NL.hist_clean(E.read_json(self:p(NL.HIST_FILE)))
    self.nl=NL.clean(x)
    local trk={}  -- a new daemon: the predecessor's answers prove nothing about the restart; its last tick is kept (rc3, see py)
    for k,v in pairs(self.nl.trk) do trk[k]={t=v.t} end
    self.nl.trk=trk
    self.nl_fresh=true
    if type(x)~='table' then
      local m=0
      for _,r in ipairs(self.nl_hist.e) do if r[5]>m then m=r[5] end end
      self.nl.seq=m
      self.nl.told=m
    end
  end)
  if not ok or self.nl==nil then self.nl,self.nl_hist=NL.new(),NL.hist_clean(nil) end
  return self.nl
end
App.NL_SYS_PEND=3
function App:nl_sys_add(why,eid)  -- see py
  local q=self.nl_sys or {}
  q[#q+1]={why,eid}
  while #q>App.NL_SYS_PEND do table.remove(q,1) end
  self.nl_sys=q
end
function App:nl_cfg() return {min_s=NL.min_s(self.settings.net_min_s)} end
function App:nl_wall(synced)
  local w=self.ctx:wall()
  if synced and type(w)=='number' and w>0 then return w end
  return 0
end
function App:nl_observe(model,probes,st,wan,now,synced)
  local ok,err=pcall(function()
    local s=self:nl_load()
    local view=self:trans_view(model,probes,st)
    local roles={}
    for _,c in ipairs(model.channels or {}) do if type(c)=='table' and type(c.id)=='string' then roles[c.id]=c.role end end
    local chans={}
    for ch,v in pairs(view.channels or {}) do
      local t=(view.tunnels or {})[v.carrier] or {}
      chans[ch]={role=roles[ch],carrier=v.carrier,server=t.server,proto=t.proto,ok=v.ok==true}
    end
    local smp=type(self.nl_smp)=='table' and self.nl_smp or {}
    local ld=proc_first('/proc/loadavg')
    local load=ld and tonumber(ld) and math.floor(tonumber(ld)*100+0.5) or nil
    local obs={mode='on',chans=chans,wan=wan,bridge=view.bridge,route=smp.route,link=smp.carrier,ct=smp.ct,
               mem=proc_first('/proc/meminfo','MemAvailable'),load=load,last=self.last_code,boot=self.ctx:boot_id()}
    if self.nl_fresh then obs.fresh=true end  -- rc3 (see py)
    self.nl_fresh=false
    self.nl_obs,self.nl_seen=obs,true
    self:nl_events(NL.step(s,now,self:nl_wall(synced),obs,self:nl_cfg()),obs,now,synced)
  end)
  if not ok then self:event('netlog-observe '..tostring(err):sub(1,80)) end
end
function App:nl_events(ev,obs,now,synced)
  local s=self.nl
  for _,e in ipairs(ev) do
    if e[1]=='lost' then
      self:say(C('OWN-NET-LOST'),NL.lost_fields(e[2],obs,now))
      self:nl_sys_add('lost',e[2].id)
    elseif e[1]=='blip' then
      self:say(C('OWN-NET-BLIP'),NL.blip_fields(e[2]))
      self:nl_hist_add(e[2],'blip',synced)
    elseif e[1]=='back' then
      local ep=e[2]
      local r=NL.tell(s,now,self:alert_limit())
      local one=r~=nil and r[1]==ep.id and r[2]==ep.id
      self:say(C('OWN-NET-BACK'),NL.back_fields(ep,one and ep.id or nil))
      if r~=nil and not one then self:say(C('OWN-NET-FOLDED'),{{'first',r[1]},{'last',r[2]},{'n',r[3]}}) end
      self:nl_hist_add(ep,'loss',synced)
      self:nl_sys_add('back',ep.id)
    elseif e[1]=='day' then
      local ks={};for ch in pairs(e[3]) do ks[#ks+1]=ch end;table.sort(ks)
      for _,ch in ipairs(ks) do self:say(C('OWN-NET-DAY'),NL.day_fields(e[2],ch,e[3][ch])) end
    end
  end
  if #ev>0 then self.nl_dirty=true end
end
function App:nl_hist_add(ep,kind,synced)
  self.nl_hist=NL.hist_add(self.nl_hist,ep,kind,self:nl_wall(synced))
  self.nl_hpend=true
end
function App:nl_loop(now)
  if not self.daemon then return end
  local ok,err=pcall(function()
    local s=self:nl_load()
    local synced=self:clock_synced()==true
    local m=self:mode()
    if not self.nl_seen and m~='on' then
      local obs={mode=m}
      self:nl_events(NL.step(s,now,self:nl_wall(synced),obs,self:nl_cfg()),obs,now,synced)
      self.nl_obs=nil
    end
    local fresh=self.nl_seen  -- rc4 review MED-3 (see py)
    self.nl_seen=false
    local untold=false
    for _,e in ipairs(s.items) do if e.id>s.told and e.role=='pair' then untold=true end end
    if untold then
      local r=NL.tell(s,now,self:alert_limit())
      if r~=nil then self:say(C('OWN-NET-FOLDED'),{{'first',r[1]},{'last',r[2]},{'n',r[3]}});self.nl_dirty=true end
    end
    if m=='on' then self:nl_dns(s,now);self:dnswd_loop(s,now,fresh) end  -- a12-111 stick week 2; rc4: the DNS watchdog (see py)
    local pend=self.nl_sys or {}
    self.nl_sys=nil
    for i=1,math.min(#pend,App.NL_SYS_PEND) do  -- see py: every pending excerpt, each within the hourly budget
      if NL.syslog_take(s,now) then self:nl_syslog(pend[i][1],pend[i][2]);self.nl_dirty=true end
    end
    if self.nl_hpend and NL.hist_due(s,now) then
      self.nl_hpend=false
      s.hw[#s.hw+1]=now
      E.write_json(self:p(NL.HIST_FILE),self.nl_hist)
      self.nl_dirty=true
    end
    if self.nl_dirty or self.nl_w==nil or now-self.nl_w<0 or now-self.nl_w>=App.NL_WRITE_EVERY then
      E.write_json(self:r(NL.FILE),s,false)
      self.nl_dirty,self.nl_w=false,now
    end
  end)
  if not ok then self:event('netlog-loop '..tostring(err):sub(1,80)) end
end
App.NL_DNS_FILE='dnsprobe.out'
function App:nl_dns(s,now)  -- see py nl_dns
  if not NL.dns_due(s,now) then return end
  local path=self:r(App.NL_DNS_FILE)
  local text=E.read_file(path)
  if text~=nil then os.remove(path);text=string.sub(text,1,4096) end
  local ok,why=NL.dns_parse(text)
  local ev=NL.dns_step(s,now,ok,why)
  if ev~=nil then self:say(ev[1]=='fail' and C('OWN-NET-DNS') or C('OWN-NET-DNS-BACK'),ev[2]) end
  local name=NL.dns_name(now,App.pid and App.pid() or 0)
  local cmd=string.format('(timeout %d nslookup %s 127.0.0.1 >"%s.tmp" 2>&1; echo rc=$? >>"%s.tmp"; mv -f "%s.tmp" "%s") >/dev/null 2>&1 &',
    NL.DNS_WAIT,name,path,path,path,path)
  self.ctx:run({'sh','-c',cmd},nil,nil,5)
end
function App:dnswd_healthy(s)  -- a12-111 rc4 (see py dnswd_healthy)
  local obs=self.nl_obs
  if type(obs)~='table' or obs.mode~='on' or obs.wan==false or (type(s.open)=='table' and next(s.open)~=nil) then return false end
  for _,c in pairs(type(obs.chans)=='table' and obs.chans or {}) do if type(c)=='table' and c.ok==true then return true end end
  return false
end
function App:dnswd_loop(s,now,fresh)  -- a12-111 rc4 «DNS-сторож» (see py dnswd_loop); never raises
  local ok,err=pcall(function()
    local on=self.settings.dns_watch
    if on==nil then on=DW.SETTINGS.dns_watch end
    if on~=1 then return end
    if self.dw==nil then self.dw=DW.clean(E.read_json(self:r(DW.FILE))) end
    local dw=self.dw
    if not DW.due(dw,now) then return end
    local path=self:r(DW.OUT)
    local text=E.read_file(path)
    if text~=nil then os.remove(path);text=string.sub(text,1,65536) end
    local p=DW.parse(text)
    if p.done then dw.ports=p.ports end
    local healthy=fresh==true and self:dnswd_healthy(s) and self:mode()=='on' and self:restore_pending()==nil  -- rc4b A LOW-4 (see py)
    local r=DW.step(dw,now,p.done and p.res or {},healthy)
    for _,e in ipairs(r.ev) do self:say(C(e[1]),e[2]) end
    if r.restart then self:dnswd_restart(r.restart,#dw.r) end
    E.write_json(self:r(DW.FILE),dw,false)
    local f=io.open(path..'.tmp','r')
    if f then  -- the previous round still runs; rc4b B MED-2: an orphan .tmp is removed after ORPHAN rounds (see py)
      f:close();self.dw_busy=(self.dw_busy or 0)+1
      if self.dw_busy<DW.ORPHAN then return end
      os.remove(path..'.tmp')
    end
    self.dw_busy=0
    local skip={self.settings.dns_port,self.settings.lane_dns_port}  -- see py: own ports never a GL one
    local own=self:dnswd_own_ok() and self.settings.dns_port or nil  -- the module dnsmasq with its local localhost (see py)
    local ports=self.settings.dns=='tunnel' and {} or dw.ports  -- rc4b A MED-2 / B MED-1: GL instances only when the LAN DNS goes via GL (see py)
    self.ctx:run(DW.probe_argv(DW.targets(ports,own,skip),nil,path),nil,nil,5)  -- rc4b A HIGH-1 (body = own argument); no external name (A LOW-1)
  end)
  if not ok then self:event('dnswd '..tostring(err):sub(1,80)) end
end
function App:dnswd_own_ok()  -- see py dnswd_own_ok
  if self.settings.dns~='tunnel' or not self:pid_alive() then return false end
  local c=E.read_file(self:r('dnsmasq.conf'))
  return type(c)=='string' and string.find(string.sub(c,1,8192),DW.OWN_MARK,1,true)~=nil
end
function App:dnswd_restart(ids,n)  -- see py dnswd_restart
  local rc,sys,own,ownr='-',false,false,nil
  for _,i in ipairs(ids) do if i=='own' then own=true else sys=true end end
  if own then  -- rc5 (critic A2 LOW-2): FIRST, before the system restart starts new GL dnsmasq processes (see py)
    local pid=self:pid_alive()
    if pid then self.ctx:run({'kill','-9',pid}) end  -- rc4b A MED-1: SIGKILL (a hung / stopped dnsmasq never handles TERM)
    ownr=pid and 'stopped' or 'none'
  end
  if sys then self.ctx:run({'sh','-c','/etc/init.d/dnsmasq restart >/dev/null 2>&1 &'},nil,nil,5);rc='bg' end  -- review MED-4 (see py)
  local f={{'who',table.concat(ids,',')},{'rc',rc},{'n',n}}
  if ownr then f[#f+1]={'own',ownr} end
  return self:say(C('OWN-DNSWD-RESTART'),f)
end
function App:nl_offload()  -- see py nl_offload
  local ok,res=pcall(function()
    local off=self.gate_off
    if type(off)~='table' then return nil end
    local function raw(x) if x==false then return nil end;return x end
    local f=NL.offload_change(self:nl_load(),NL.offload_view(raw(off[1]),raw(off[2]),E.read_file((self.root or '')..'/proc/modules')))
    if f~=nil then self.nl_dirty=true;return self:say(C('OWN-OFFLOAD-STATE'),f) end
    return nil
  end)
  if not ok then self:event('netlog-offload '..tostring(res):sub(1,80));return nil end
  return res
end
function App:nl_syslog(why,eid)
  local rc,out=self.ctx:run({App.NL_LOGREAD[1],App.NL_LOGREAD[2],App.NL_LOGREAD[3]},nil,256*1024,5)
  local win=NL.syslog_win(self:nl_load(),eid,self.ctx:clock(),self.ctx:wall())  -- a13-149: only the lines of that loss (see py)
  local lines=NL.syslog_pick(rc==0 and type(out)=='string' and out or '',win)
  local tag=eid==nil and '-' or tostring(eid)
  self:say(C('OWN-SYSLOG'),{{'why',why},{'id',eid},{'n',#lines},{'rc',rc}})
  for _,line in ipairs(lines) do self:event('syslog '..tag..' '..line) end
end
function App:nl_klog(smp)
  local ok,err=pcall(function()
    if type(smp)~='table' then return end
    self.nl_smp=smp
    local s=self:nl_load()
    local now=self.ctx:clock()
    for _,line in ipairs(smp.klog or {}) do
      local kind=NL.klog_kind(line)
      if kind~=nil then
        local d=NL.klog_take(s,kind,now)
        if d~=nil then self:say(C('OWN-KLOG'),{{'kind',kind},{'dropped',d},{'line',NL.klog_line(line)}}) end
        self.nl_dirty=true
      end
    end
  end)
  if not ok then self:event('netlog-klog '..tostring(err):sub(1,80)) end
end
local function nl_ls(d)  -- the names of a sysfs / pstore folder (nixio, else ls), sorted
  local out={}
  local x=App.usb_nixio
  if x and x.fs and x.fs.dir then
    local ok,it=pcall(x.fs.dir,d)
    if ok and it then for n in it do out[#out+1]=n end end
  else
    local p=io.popen("ls -1 '"..d.."' 2>/dev/null")
    if p then for n in p:lines() do out[#out+1]=n end;p:close() end
  end
  local good={}
  for _,n in ipairs(out) do if #n<=64 and string.match(n,'^[%w._%-]+$') then good[#good+1]=n end end
  table.sort(good)
  return good
end
function App:nl_boot(bt)
  local ok,err=pcall(function()
    local root=self.root or ''
    local prev=type(bt.prev)=='table' and bt.prev or {}
    local w=(type(prev.w)=='number' and prev.w==math.floor(prev.w)) and prev.w or nil
    local okr,run=pcall(json.decode,E.read_file(root..App.NL_RUN) or 'null')
    run=(okr and type(run)=='table') and run or {}
    local rt=type(run.time)=='number' and run.time or nil
    local stop='unknown'
    if w~=nil and rt~=nil then
      if run.state=='stopped' and rt>=w-5 then stop='clean'
      elseif (run.state=='starting' or run.state=='running') and rt<=w+5 then stop='none' end
    end
    local reason=nil
    if stop=='clean' and (run.reason=='reboot' or run.reason=='planned-reboot') then reason=run.reason end
    local names=nl_ls(root..App.NL_PSTORE)
    while #names>8 do table.remove(names) end
    local wd=string.match(E.read_file(root..App.NL_WDT) or '','^%s*(%d+)%s*$')
    local synced=self:clock_synced()==true
    local wall=self:nl_wall(synced)
    local gap=nil
    if wall>0 and w~=nil and wall>=w then gap=math.floor(wall-w) end
    local pb=type(prev.b)=='string' and string.sub(prev.b,1,8) or ''
    if NL.boot_open(self:nl_load(),prev,stop,self.ctx:boot_id()) then self.nl_dirty=true end  -- review B L1 (see py)
    self:say(C('OWN-BOOT-PREV'),{{'prev_boot',pb~='' and pb or nil},{'prev_up',prev.u},{'prev_w',w},{'prev_net',prev.net},
      {'stop',stop},{'reason',reason},{'pstore',#names},{'wdt',wd and tonumber(wd) or nil},{'gap_s',gap}})
    local left=App.NL_PSTORE_LINES
    for _,n in ipairs(names) do
      local text=E.read_file(root..App.NL_PSTORE..'/'..n) or ''
      local lines={}
      for l in string.gmatch(text..'\n','([^\n]*)\n') do if string.match(l,'%S') then lines[#lines+1]=l end end
      local from=math.max(1,#lines-left+1)
      if left<=0 then from=#lines+1 end
      for i=from,#lines do self:event('syslog pstore '..NL.klog_line(lines[i])) end
      left=left-(#lines-from+1)
    end
    self:nl_sys_add('boot',nil)
  end)
  if not ok then self:event('netlog-boot '..tostring(err):sub(1,80)) end
end
function App:bt_mark(key)
  if self.bt==nil then return false end
  local ok,res=pcall(function()
    if BT.mark(self.bt,key,self.ctx:clock()) then E.write_json(self:r(BT.FILE),self.bt,false);return true end
    return false
  end)
  return ok and res==true
end
function App:bt_observe(model,view,now)
  if self.bt==nil then return false end
  local ok,res=pcall(function()
    local roles={}
    for _,c in ipairs(model.channels or {}) do if type(c)=='table' and type(c.id)=='string' then roles[c.id]=c.role end end
    local tun=type(view.tunnels)=='table' and view.tunnels or {}
    local vch=type(view.channels)=='table' and view.channels or {}
    local ids={}
    for ch in pairs(vch) do if type(ch)=='string' then ids[#ids+1]=ch end end
    table.sort(ids)
    local chans={}
    local pair_ok=false
    for _,ch in ipairs(ids) do
      local v=vch[ch]
      local t=type(tun[v.carrier])=='table' and tun[v.carrier] or {}
      local role=roles[ch]=='pair' and 'pair' or 'lane'
      chans[#chans+1]={id=ch,role=role,carrier=v.carrier,server=t.server,proto=t.proto,ok=v.ok==true}
      if role=='pair' and v.ok==true then pair_ok=true end
    end
    self.alive_ok=pair_ok
    local had=self.bt.net~=nil
    if not BT.observe(self.bt,chans,now) then return false end
    E.write_json(self:r(BT.FILE),self.bt,false)
    if not had and self.bt.net~=nil and self.bt.start<=BT.WINDOW then
      self:say(C('OWN-BOOT-ONLINE'),{{'after',self.bt.net},{'tun',self.bt.tun},{'start',self.bt.start},{'prev',self.bt.prev~=nil}})
    end
    return true
  end)
  return ok and res==true
end
function App:alive_stamp(now)
  local ok,res=pcall(function()
    if self.bt==nil or self:mode()~='on' or self:flash_ro() or not self:clock_synced() then return false end
    now=now or self.ctx:clock()
    local net=self.alive_ok==true
    if not BT.alive_due(self.alive_t,self.alive_net,now,net) then return false end
    local rec=BT.alive(self.ctx:boot_id(),now,self.ctx:wall(),net)
    if rec==nil then return false end
    self.alive_t,self.alive_net=now,rec.net  -- a refused write is not retried every second
    E.write_json(self:p(BT.ALIVE_FILE),rec,true)
    return true
  end)
  return ok and res==true
end
function App:core_logs()
  local c=self:core_view()
  if c~=nil and type(c.logs)=='table' and c.boot==self.ctx:boot_id() and type(c.up)=='number' and self.ctx:clock()-c.up>=-5
      and self.ctx:clock()-c.up<=UB.CORE_STALE then return c.logs end
  return self:usb_view()
end
function App:usb_view()
  local st=E.read_json(self:r(App.USB_FILE))
  if type(st)~='table' then st=nil end
  if st~=nil then
    local now=self.ctx:clock()
    local lim=(st.why=='preparing' or st.why=='checking') and UB.PREP_STALE or UB.WRITER_STALE  -- 30.11 (a12-110)
    if not (type(st.hb)=='number' and now-st.hb>=-5 and now-st.hb<=lim) then st={target='internal',why='hung',code=st.code,lost=st.lost,errs=st.errs} end
  end
  local dd=E.read_json(self:r(App.USB_DFILE))
  if type(dd)=='table' then  -- the daemon's own counters add to the writer's (see py)
    st=st or {}
    for _,k in ipairs({'lost','errs'}) do
      if type(dd[k])=='number' then st[k]=math.floor((type(st[k])=='number' and st[k] or 0)+dd[k]) end
    end
  end
  return UB.view(st,self.settings.usb_logs)
end
-- a12-82: the transition statistics (ov_trans; see py App.trans_read .. trans_flush) - the module only OBSERVES
App.TRANS_FILE='transitions.json'
function App:trans_read()
  local x=E.read_json(self:r(App.TRANS_FILE))
  if type(x)~='table' then x=E.read_json(self:p(App.TRANS_FILE)) end
  return Tr.summary_clean(x)
end
function App:trans_feed(code,fields)
  local now=self.trans_now
  if now==nil then now=self.ctx:clock() end
  local before=self:trans_opens()
  local recs=Tr.feed(self.trans,now,self.ctx:clock(),code,fields)
  self:trans_done(recs)
  self:tlog_switch(before,recs)
end
-- a12-103 flash: the stopwatch's open transitions {channel={t0,from,fs,fp}} (a copy) and their flash journal (see py)
function App:trans_opens()
  local out={}
  for ch,o in pairs((self.trans or {}).open or {}) do out[ch]={t0=o.t0,from=o.from,fs=o.fs,fp=o.fp} end
  return out
end
local function opens_same(a,b)
  for k,x in pairs(a) do local y=b[k];if y==nil or y.t0~=x.t0 or y.from~=x.from or y.fs~=x.fs or y.fp~=x.fp then return false end end
  for k in pairs(b) do if a[k]==nil then return false end end
  return true
end
local function recent(ts,now)
  local o={}
  for _,t in ipairs(ts) do if now-t>=0 and now-t<3600 then o[#o+1]=t end end
  o[#o+1]=now
  return o
end
function App:tlog_switch(before,recs)
  local after=self:trans_opens()
  if opens_same(before,after) and #(recs or {})==0 and self.tlog_fresh then return false end
  local now=self.ctx:clock()
  local lg=self:tlog_read()
  local changed=false
  if not self.tlog_fresh then
    self.tlog_fresh=true
    changed=#TL.stale(lg,self.ctx:boot_id())>0
  end
  local may=not TL.capped(self.tlog_w,now,'switch')
  changed=TL.switch(lg,before,after,recs,self.ctx:boot_id(),now,self:tlog_wall(),C('OWN-TRANSITION'),may) or changed
  if not changed then return false end
  self.tlog_w=recent(self.tlog_w,now)
  return self:tlog_write(lg,'switch','switch')
end
function App:trans_view(model,probes,st)
  local tun={}
  for _,t in ipairs(model.tunnels or {}) do tun[t.id]={server=t.active,proto='wg'} end
  for _,e in ipairs(Mode.ovpn_members(model)) do
    local x,sid=self.ov[e.id],nil
    if x~=nil and x.idx~=nil then
      local sv=(x.entry.servers or {})[x.idx+1]
      if type(sv)=='table' and type(sv.id)=='string' then sid=sv.id end
    end
    tun[e.id]={server=sid,proto='ovpn'}
  end
  local chans={}
  local fl=self.follow_prev or {}
  for _,c in ipairs(model.channels or {}) do
    if type(c.active)=='string' and c.active~='' then
      local m={}
      for _,x in ipairs(c.members or {}) do m[#m+1]=x end
      local car=(fl[c.id] and fl[c.id].via) or c.active  -- a13-128: a lane riding the pair's carrier is measured through that carrier (see py)
      chans[c.id]={carrier=car,members=m,ok=(probes[car] or {}).ok==true,skip=probes[car]==nil}  -- a12-113 (see py)
    end
  end
  local br=type(st.bridge)=='table' and st.bridge or {}
  return {wan=st.wan,bridge=br.from,channels=chans,tunnels=tun}
end
App.TRANS_RESET='trans-reset.json'  -- <ram>: the owner's request (RPC trans_reset) for the daemon (see py trans_reset_request)
function App:trans_reset_request()
  E.write_json(self:r(App.TRANS_RESET),{t=self.ctx:clock()},false)
  local code=self:say(C('OWN-TRANS-RESET'),{{'phase','REQUESTED'}})
  return {done=true,code=code,phase='REQUESTED'}
end
function App:trans_reset_take()
  local path=self:r(App.TRANS_RESET)
  local raw=E.read_json(path)
  if raw==nil then return end
  os.remove(path)
  local now=self.ctx:clock()
  local t0=type(raw)=='table' and raw.t or nil
  if type(t0)~='number' or now-t0<0 or now-t0>300 then return end
  local old=self.trans_sm or self:trans_read()
  local arch='none'
  local d=self:p('archive')
  os.execute('mkdir -p '..d..' >/dev/null 2>&1')
  local w=self.ctx:wall()
  local stamp=(self:clock_synced() and type(w)=='number') and os.date('!%Y%m%d-%H%M%S',math.floor(w)) or ('b'..tostring(math.floor(now)))
  local okw=pcall(E.write_json,d..'/transitions-'..stamp..'.json',old,true)
  if okw then arch='flash' end
  self.trans_sm=Tr.summary_new()
  do local sm0=Tr.summary_clean(old);self.trans_sm.recent,self.trans_sm.d,self.trans_sm.dp=sm0.recent,sm0.d,sm0.dp end  -- a13-125: the 24 h tiles; a13-149 (Codex r6 #6, see py)
  if self:clock_synced() and type(w)=='number' then self.trans_sm.since=math.floor(w) end  -- a13-125 (see py)
  self.trans_dirty=true
  E.write_json(self:r(App.TRANS_FILE),self.trans_sm,false)
  self:trans_flush(now,true)
  self:say(C('OWN-TRANS-RESET'),{{'phase','DONE'},{'archive',arch}})
end
function App:trans_observe(model,probes,st,now)
  if self.trans==nil then return end
  pcall(function() self:trans_reset_take() end)  -- a12-119: the owner's «Сбросить» (see py)
  pcall(function()
    self.trans_now=now
    if self.trans_sm==nil then  -- a new daemon: a RAM copy newer than the flash copy is written once (see py)
      self.trans_sm=self:trans_read()
      local fl=Tr.summary_clean(E.read_json(self:p(App.TRANS_FILE)))
      self.trans_dirty=not Tr.same(fl,self.trans_sm)
    end
    local before=self:trans_opens()
    local view=self:trans_view(model,probes,st)
    local recs=Tr.observe(self.trans,now,view)
    self:trans_done(recs)
    self:tlog_switch(before,recs)
    self:trans_flush(now)
    self:bt_observe(model,view,now)  -- a12-108 tg: the first answers of this boot (see py)
  end)
  pcall(function() TLN.observe(self,model,self:trans_view(model,probes,st),st,now) end)  -- a12-112 stats: the 24-hour timeline (see py)
  pcall(function() TRF.observe(self,now) end)  -- a12-117 stats: the 24-hour traffic (see py)
end
function App:trans_done(recs)
  if #recs==0 then return end
  if self.trans_sm==nil then self.trans_sm=self:trans_read() end
  local w=self.ctx:wall()
  if type(w)~='number' or w<=0 or not self:clock_synced() then w=nil else w=math.floor(w) end  -- Codex r6 #19
  for _,r in ipairs(recs) do
    self:say(C('OWN-TRANSITION'),Tr.fields(r))
    Tr.add(self.trans_sm,r,w)
    self:usb_hist(r,w)  -- a12-107 usb: the long history on the stick
  end
  self.trans_dirty=true
  E.write_json(self:r(App.TRANS_FILE),self.trans_sm,false)
  self:trans_flush(self.ctx:clock(),true)
  self:usb_flush(self.ctx:clock(),true)
end
-- a12-103 flash: a finished transition (done) is written at once while under the wear cap, else the 10-minute cadence (see py)
function App:trans_flush(now,done)
  if self.trans_sm==nil or not self.trans_dirty then return end
  -- a12-107 usb: with the stick (or «stick only» without one) the flash copy keeps the 10-minute cadence (see py)
  if not (done and self:usb_flash_now() and not TL.capped(self.trans_fw,now,'switch')) and not Tr.flash_due(self.trans_flash,now,true) then return end
  self.trans_flash=now
  self.trans_fw=recent(self.trans_fw,now)
  E.write_json(self:p(App.TRANS_FILE),self.trans_sm,true)
  self.trans_dirty=false
end
-- a12-103 flash: the transition journal on flash (ov_tlog, <conf>/trans-log.json): two synced writes per transition (see py)
function App:tlog_read() return TL.clean(E.read_json(self:p(TL.FILE))) end
function App:tlog_wall()
  local ok,v=pcall(function()
    local w=self.ctx:wall()
    if self:clock_synced() and type(w)=='number' and w>0 then return math.floor(w) end
    return nil
  end)
  if ok then return v end
  return nil
end
function App:tlog_write(lg,what,kind)
  local ok,e=pcall(E.write_json,self:p(TL.FILE),lg,true)
  if ok then return true end
  self:say(C('OWN-TLOG-FAILED'),{{'what',what},{'kind',kind},{'error',string.sub(tostring(e),1,60)}})
  return false
end
function App:tlog_said(moved)
  for _,r in ipairs(moved) do
    self:say(C('OWN-TRANS-POWERCUT'),{{'kind',r.k},{'key',r.key},{'since',r.w},{'up',r.u},{'action',r.a}})
  end
end
function App:tlog_begin(key,kind,ids)
  local ok,v=pcall(function()
    local now=self.ctx:clock()
    if TL.capped(self.tlog_w,now,kind) then return false end
    local lg=self:tlog_read()
    local moved=TL.interrupted(lg,self.ctx:boot_id(),'later',C('OWN-TRANS-POWERCUT'))
    if not TL.begin(lg,key,kind,self.ctx:boot_id(),now,self:tlog_wall(),ids) and #moved==0 then return false end
    if not TL.is_mode(kind) then self.tlog_w=recent(self.tlog_w,now) end
    local w=self:tlog_write(lg,'begin',kind)
    self:tlog_said(moved)
    return w
  end)
  return ok and v or false
end
function App:tlog_end(key,code,ids)
  local ok,v=pcall(function()
    local lg=self:tlog_read()
    local r=TL.finish(lg,key,code,self.ctx:clock(),self:tlog_wall(),ids,self.ctx:boot_id())
    if r==nil then return nil end
    self:tlog_write(lg,'end',r.k)
    return r
  end)
  if ok then return v end
  return nil
end
function App:tlog_boot(action)
  local ok,v=pcall(function()
    local lg=self:tlog_read()
    local moved=TL.interrupted(lg,self.ctx:boot_id(),action,C('OWN-TRANS-POWERCUT'))
    if #moved>0 then
      self:tlog_write(lg,'boot',moved[1].k)
      self:tlog_said(moved)
    end
    return moved
  end)
  return ok and v or {}
end
function App:flash_sweep()  -- a12-103 flash: the temporary files of a write the power cut go at the boot (see py)
  local ok,names=pcall(E.pending_sweep,self.conf)
  if not ok or type(names)~='table' then names={} end
  if #names>0 then
    local top={}
    for i=1,math.min(8,#names) do top[i]=names[i] end
    self:say(C('OWN-FLASH-LEFTOVER'),{{'names',table.concat(top,',')},{'n',#names}})
  end
  return names
end
-- a12-73: every stop / refusal / override naming its ov_stops rule -> the RAM ring <ram>/stops.json (see py/ov_main._stop_note)
App.STOPS_KEEP=20
function App:stop_note(code,fields)
  local rule,how
  for _,f in ipairs(fields) do
    if f[1]=='rule' then rule=f[2] elseif f[1]=='how' then how=f[2] end
  end
  if type(rule)~='string' then return end
  local ring=E.read_json(self:r('stops.json'))
  if type(ring)~='table' then ring={} end
  ring[#ring+1]={t=math.floor(self.ctx:clock()*1000+0.5)/1000,code=code,number=codes.CODES[code].number,rule=rule,
    how=how or 'stop',text=codes.CODES[code].ru}
  local out={}
  for i=math.max(1,#ring-App.STOPS_KEEP+1),#ring do out[#out+1]=ring[i] end
  E.write_json(self:r('stops.json'),out,false)
end

-- stage Б part 5: the Telegram notices of the key mode events -> the RAM ring <ram>/notices.json (see py/ov_main.notice;
-- the product's Telegram round sends them, at most one per kind per hour)
App.NOTICE_EVERY=3600
App.NOTICE_KEEP=16  -- a12-97: more kinds (T2) - the ring holds what a long time without a VPN carrier collects (see py)
local function field(fields,k) for _,f in ipairs(fields) do if f[1]==k then return f[2] end end;return nil end
local function int_ok(v) return type(v)=='number' and v==math.floor(v) end
-- a12-82: «Держать страну» - the line waits for its country / left it after N minutes / is back (reason = '<country>-<channel>')
App.HOLD_KINDS={['OWN-HOLD-WAIT']='hold-wait',['OWN-HOLD-LEFT']='hold-left',['OWN-HOLD-BACK']='hold-back'}
-- a12-97 T2 (see py NOTICE_KINDS): the code key -> the kind of the new notices
App.NOTICE_KINDS={['OWN-ALL-DEAD']='all-dead',['OWN-WALK-DONE']='all-dead',['OWN-RESTORE-ROLLED-BACK']='return-failed',
  ['OWN-RESTORE-GIVEN-UP']='return-failed',['OWN-DAEMON-CRASHLOOP']='crash-loop',['OWN-DAEMON-REARM']='rearm',['OWN-ENABLE-ABORTED']='enable-failed',
  ['OWN-PERSIST-DAMAGED']='flash',['OWN-PERSIST-WRITE-FAILED']='flash',['OWN-GL-HOLD-CONFIRMED']='gl-hold-end',['OWN-GL-HOLD-RELEASED']='gl-hold-end',
  ['OWN-GL-HOLD-RAISE']='gl-hold-raise',['OWN-TRANS-POWERCUT']='power-cut',['OWN-FLASH-RO']='flash-ro',['OWN-USB-ABSENT-LONG']='usb-absent',
  ['OWN-FW-CHANGED-OK']='fw-changed',['OWN-FW-INCOMPATIBLE']='fw-incompatible',['OWN-FW-UPGRADE-PREPARED']='fw-upgrade',['OWN-FW-UPGRADE-UNPREPARED']='fw-upgrade',
  ['OWN-NEWS-UPDATE']='update',  -- a12-110 news (see py)
  ['OWN-AUTOPOOL-CHANGED']='autopool',  -- a12-111 nordpool (see py)
  ['OWN-DNSWD-RESTART']='dns-restart',['OWN-DNSWD-NO-HELP']='dns-no-help',['OWN-DNSWD-PAUSED']='dns-paused',  -- a12-111 rc4 (see py)
  ['OWN-PROVIDER-FAILOVER']='provider',['OWN-PROVIDER-BRIDGE']='provider-bridge',['OWN-PROVIDER-RETURN']='provider-return',  -- a12-111 (see py)
  ['OWN-PROVIDER-RETURN-FLAP']='provider-flap',['OWN-PROVIDER-ALL-DEAD']='provider-dead',['OWN-PROVIDER-SESSION-LIMIT']='provider-limit',
  ['OWN-PROVIDER-FAILOVER-OFF']='provider-off',['OWN-PROVIDER-RESERVE-HOLD']='provider-hold',['OWN-OVPN-SESSIONS-NEED']='ovpn-sessions',
  ['OWN-BOOT-ONLINE']='boot',['OWN-FLASH-WEAR']='flash-wear',['OWN-FLASH-WEAR-CRITICAL']='flash-wear',['OWN-FLASH-BAD-BLOCKS']='flash-bad',['OWN-USB-LOST']='usb-lost',['OWN-USB-WATCH-LOST']='usb-lost',['OWN-USB-BACK']='usb-back',['OWN-USB-UNKNOWN']='usb-unknown'}  -- a12-98 G-02, a12-103 flash, a12-107, a12-108 fw/tg, a12-109 (see py)
App.TIMELINE_KINDS={['power-cut']=true,boot=true,['gl-hold']=true,['gl-hold-end']=true,['auto-return']=true}  -- a12-108 tg (see py)
App.SAFETY_QUIET={kill_switch=true,plan_lock=true}  -- all-dead has its own kind; the lock is the normal «one plan at a time»
-- a12-110 (analogs idea 7): the alert limiter (see py ALERT_NEVER_HELD / notice / notice_release)
App.ALERT_NEVER_HELD={['net-loss']=true,['provider-dead']=true,['all-dead']=true,['all-dead-end']=true,['safety-stop']=true,['flash-ro']=true,flash=true,['fw-incompatible']=true,
  ['fw-upgrade']=true,['crash-loop']=true,rearm=true,['return-failed']=true,['needs-owner']=true,['auto-return']=true,['gl-hold']=true,
  ['gl-retaken-fail']=true,['power-cut']=true,boot=true,enabled=true,['gl-returned']=true,['enable-failed']=true,['alert-sum']=true,
  ['gl-hold-raise']=true,['gl-hold-end']=true,update=true,
  ['usb-ask']=true,['usb-answer']=true,['pin-reset']=true,['pin-set']=true,['pin-locked']=true,['usb-swapped']=true,['trust-mode']=true}  -- critic -110 H-3 (the hold raised again / ended), M-5 (update), see py; a12-111 stick
App.NOTICE_EACH={['net-loss']=true,update=true,['usb-ask']=true,['usb-answer']=true,['pin-reset']=true,['pin-set']=true,['pin-locked']=true}  -- a12-111 (see py)
App.STICK_KINDS={['OWN-USB-SWAPPED']='usb-swapped',['OWN-USB-PIN-RESET-SENT']='pin-reset',['OWN-USB-PIN-SET']='pin-set',
  ['OWN-USB-TRUST-MODE']='trust-mode',['OWN-USB-TG-FOREIGN']='tg-foreign',['OWN-USB-TRUST-AUTO']='usb-trust-auto'}
App.ALERT_SUM_WAIT=3600
App.ALERT_HELD_MAX=32
local function held_of(data)
  local o={}
  if type(data.held)~='table' then return o end
  for k,v in pairs(data.held) do
    if type(k)=='string' and string.match(k,'^OWN%-[A-Z0-9%-]+$') and #k<=64 and type(v)=='table' and int_ok(v[1]) and v[1]>0
      and type(v[2])=='string' then o[k]={v[1],v[2]} end
  end
  return o
end
local function ah_of(data,now)
  local o={}
  for _,x in ipairs(type(data.ah)=='table' and data.ah or {}) do if int_ok(x) and now-x> -86400 and now-x<3600 then o[#o+1]=x end end  -- a13-137 R6/R7 (see py)
  return o
end
local function sorted_keys(t) local o={};for k in pairs(t) do o[#o+1]=k end;table.sort(o);return o end
function App:alert_limit()
  local v=self.settings.tg_max_hour
  if type(v)=='number' and v>=1 then return math.floor(v) end
  return SETTINGS.tg_max_hour
end
function App:notice_release(now)
  now=math.floor(now or os.time())
  local data=E.read_json(self:r('notices.json'))
  if type(data)~='table' then return nil end
  local held=held_of(data)
  local hs=data.hs
  if next(held)==nil or not int_ok(hs) or now-hs<0 or now-hs<App.ALERT_SUM_WAIT or #ah_of(data,now)>=self:alert_limit() then return nil end
  local total,parts=0,{}
  for _,k in ipairs(sorted_keys(held)) do
    total=total+held[k][1]
    if codes.BY_KEY[k] then parts[#parts+1]=string.format('%s:%d',codes.BY_KEY[k],held[k][1]) end
  end
  return self:say(C('OWN-ALERT-SUMMARY'),{{'held',total},{'codes',table.concat(parts,',')}})
end
-- the kind and the reason of a journal line (nil = no notice); see py notice_kind
function App.notice_kind(code,fields)
  local row=codes.CODES[code]
  if row==nil then return nil end
  local reason=field(fields,'reason')
  local key=row.key
  if App.HOLD_KINDS[key]~=nil then  -- a12-97 E-25: a missing country or line = no reason (never 'nil-nil'; Telegram says «one of the lines»)
    local cn,ch=field(fields,'country'),field(fields,'channel')
    if type(cn)~='string' or type(ch)~='string' or cn=='' or ch=='' then return App.HOLD_KINDS[key],'' end
    return App.HOLD_KINDS[key],string.lower(cn)..'-'..string.lower(ch)
  end
  if key=='OWN-ENABLED' then return 'enabled',reason end
  if key=='OWN-ACCOUNT-SUSPECT' then return 'account-suspect',reason end
  if key=='OWN-RESTORED' then return (reason=='owner' or reason=='setting-off') and 'gl-returned' or 'auto-return',reason end
  if key=='OWN-RETURN-NEEDS-OWNER' then return 'needs-owner',reason end  -- a12-83 R82-11 (see py)
  if key=='OWN-GL-HOLD' then return 'gl-hold',reason end
  if key=='OWN-QUALITY-DEGRADED' or key=='OWN-QUALITY-FAIL' or key=='OWN-TUNNEL-SLOW' then  -- a12-110: reason = the tunnel (see py)
    local t=field(fields,'tunnel')
    if field(fields,'carrier')==false then return nil,nil end  -- critic -110 M-4: a spare tunnel: the journal only (see py)
    if key=='OWN-TUNNEL-SLOW' then  -- critic -110 M-3: a held signal changed nothing (see py)
      return field(fields,'signal')=='held' and 'slow-held' or 'slow',type(t)=='string' and string.lower(t) or ''
    end
    return 'quality',type(t)=='string' and string.lower(t) or ''
  end
  if key=='OWN-ALERT-SUMMARY' then return 'alert-sum',tostring(field(fields,'held')) end
  if key=='OWN-NET-BACK' then  -- a12-111 stick week (see py)
    local t=field(fields,'tell')
    if type(t)=='number' and t==math.floor(t) then return 'net-loss',string.format('%d',t) end
    return nil,nil
  end
  if key=='OWN-NET-FOLDED' then
    local a,b=field(fields,'first'),field(fields,'last')
    if type(a)~='number' or type(b)~='number' then return nil,nil end
    if a==b then return 'net-loss',string.format('%d',a) end
    return 'net-loss',string.format('%d-%d',a,b)
  end
  if key=='OWN-RECOVERED' then return 'all-dead-end',field(fields,'channel') end  -- only after an all-dead notice (App:notice)
  if key=='OWN-GL-RETAKEN' then
    if field(fields,'ok')==false then return 'gl-retaken-fail',field(fields,'item') end
    return nil
  end
  if key=='OWN-USB-TRUST-ASK' then  -- a12-111: the Telegram question (only with a PIN and Telegram; see py)
    if field(fields,'tg')==1 then return 'usb-ask',nil end
    return nil
  end
  if key=='OWN-USB-STICK-SAVED' and field(fields,'via')=='telegram' then
    local d=field(fields,'do')
    return 'usb-answer',(d=='accept' or d=='refuse') and d or nil
  end
  if key=='OWN-USB-STICK-REFUSED' and field(fields,'via')=='telegram' then return 'usb-answer','stale' end
  if key=='OWN-USB-PIN-WRONG' and field(fields,'where')=='telegram' then return 'usb-answer','wrong' end
  if key=='OWN-USB-PIN-BUSY' then  -- security review 111 M-1 (see py)
    if field(fields,'where')=='telegram' then return 'usb-answer','busy' end
    return nil
  end
  if key=='OWN-USB-TG-UNBOUND' then return 'usb-answer','unbound' end  -- security review 111 L-1 / L-3 (see py)
  if key=='OWN-USB-PIN-LOCKED' then
    if field(fields,'new')==1 then return 'pin-locked',field(fields,'where') end
    if field(fields,'where')=='telegram' then return 'usb-answer','locked' end
    return nil
  end
  if App.STICK_KINDS[key] then
    local sk=App.STICK_KINDS[key]
    if sk=='pin-set' then return sk,field(fields,'do') end
    if sk=='trust-mode' then local m=field(fields,'mode');return sk,type(m)=='string' and string.lower(m) or nil end
    return sk,nil
  end
  local k=App.NOTICE_KINDS[key]
  if k=='flash' then return k,key=='OWN-PERSIST-DAMAGED' and 'damaged' or 'write-failed' end
  if k=='power-cut' then return k,field(fields,'action') end  -- a12-103 flash: what the boot did (see py)
  if k=='flash-ro' then return k,field(fields,'why') end  -- a12-107: how the read-only flash was found
  if k=='usb-lost' then return k,(key=='OWN-USB-WATCH-LOST') and field(fields,'why') or field(fields,'where') end  -- a12-109 (see py)
  if k=='usb-back' or k=='usb-unknown' then return k,nil end  -- a12-110 (see py)
  if k=='update' then return k,field(fields,'channel') end  -- a12-110 news (see py)
  if k=='fw-incompatible' then  -- a12-108 fw: only where the module matters (see py)
    if field(fields,'relevant')==false then return nil end
    local w=field(fields,'why')
    return k,type(w)=='string' and (string.gsub(string.match(w,'^[^,]*'),'_','-')) or nil
  end
  if k=='fw-changed' then return k,nil end
  if k=='fw-upgrade' then
    if key=='OWN-FW-UPGRADE-PREPARED' then return k,field(fields,'how') end
    return k,'failed-'..tostring(field(fields,'why') or '-')
  end
  if k=='gl-hold-end' then return k,key=='OWN-GL-HOLD-CONFIRMED' and 'confirmed' or 'released' end
  if k=='all-dead' then
    -- a13-119: the end of the walk of the RESERVE tier is the journal only (see py)
    if key=='OWN-WALK-DONE' and field(fields,'tier')=='reserve' then return nil,nil end
    return k,field(fields,'channel') or field(fields,'tunnel')
  end
  if (k=='provider' or k=='provider-bridge' or k=='provider-return' or k=='provider-flap' or k=='provider-off') then  -- Fable P2 (see py)
    local ph=field(fields,'phase')
    if ph~=nil and ph~='COMMITTED' then return nil,nil end
  end
  if k=='provider' or k=='provider-return' then  -- a12-111 (see py)
    local w=field(fields,'why')
    if type(w)=='string' then w=string.gsub(w,'_','-') else w=nil end
    return k,w
  end
  if k=='provider-hold' then
    local cc=field(fields,'country')
    return k,type(cc)=='string' and string.lower(cc) or nil
  end
  if k=='rearm' then return k,field(fields,'n') and tostring(field(fields,'n')) or nil end
  if k~=nil then return k,reason end
  local rule=field(fields,'rule')  -- a safety rule of ov_stops stopped an action
  if type(rule)=='string' and not App.SAFETY_QUIET[rule] and S.rule(rule)~=nil and S.rule(rule).safety==true then
    return 'safety-stop',(string.gsub(rule,'_','-'))
  end
  return nil
end
-- a12-100: the stand's test marker - every notice told while it exists carries test=true (see py TEST_MARK / test_mode)
App.TEST_MARK='/tmp/homensai-ov-test'
function App:test_mode()
  local f=io.open((self.root or '')..App.TEST_MARK,'rb')
  if f then f:close();return true end
  return false
end
function App:notice(code,fields)
  local kind,reason=App.notice_kind(code,fields)
  if kind==nil then return nil end
  if type(reason)~='string' or not string.match(reason,'^[a-z0-9%-]+$') or #reason>40 then reason='' end
  local now=os.time()
  local path=self:r('notices.json')
  local data=E.read_json(path)
  if type(data)~='table' then data={} end
  -- a12-97: the end of «all servers dead» is told only after its start was; the start mark is kept even when the hour holds the notice
  local dead=int_ok(data.dead) and data.dead or nil
  if kind=='all-dead-end' and dead==nil then return nil end
  local last=type(data.last)=='table' and data.last or {}
  local n=int_ok(data.n) and data.n or 0
  local items={}
  for _,x in ipairs(type(data.items)=='table' and data.items or {}) do if type(x)=='table' then items[#items+1]=x end end
  if code==C('OWN-ALL-DEAD') then dead=dead or now  -- 159 (one channel walked) is told too, but the end follows VPN-OWN-059 of 055
  elseif kind=='all-dead-end' or kind=='gl-returned' or kind=='auto-return' or kind=='enabled' then dead=nil end
  local boot=App.TIMELINE_KINDS[kind] and self.ctx:boot_id() or nil
  if kind=='boot' then  -- a12-108 tg: the power-cut notice of this boot carries the timeline (see py)
    for _,x in ipairs(items) do if x.kind=='power-cut' and x.b==boot then return nil end end
  end
  local prev=last[kind]
  local told=kind
  local held0=held_of(data)  -- a12-110: the alert limiter (see py notice)
  local held=held_of(data)
  local ah=ah_of(data,now)
  local hs=int_ok(data.hs) and data.hs or nil
  if kind~='alert-sum' and ((not App.NOTICE_EACH[kind] and int_ok(prev) and now-prev> -86400 and now-prev<App.NOTICE_EVERY)  -- a12-110 news: an update is once per version (see py)
      or (not App.ALERT_NEVER_HELD[kind] and #ah>=self:alert_limit())) then
    told=nil
    local k=codes.CODES[code].key
    held[k]={(held[k] and held[k][1] or 0)+1,kind}  -- folded with its count (told in the next summary)
    local ks=sorted_keys(held)
    if #ks>App.ALERT_HELD_MAX then held[ks[1]]=nil end
    hs=hs or now
  else
    local item={n=n+1,t=now,kind=kind,code=code,key=codes.CODES[code].key,reason=reason}
    if kind=='alert-sum' then  -- the summary carries the folded codes and their counts; the folding starts anew
      local l={}
      for _,k in ipairs(sorted_keys(held)) do l[#l+1]={k,held[k][1]} end
      item.held=l
      held,hs={},nil
    end
    if self:test_mode() then item.test=true end  -- a12-100: told during a stand test
    if type(boot)=='string' and boot~='' then item.b=string.sub(boot,1,64) end  -- a12-108 tg: the boot of the timeline
    local ver=kind=='update' and field(fields,'version') or nil
    if type(ver)=='string' and #ver<=40 and string.match(ver,'^[%w%.%-]+$') then item.ver=ver end  -- a12-110 news (see py)
    local st=kind=='usb-ask' and field(fields,'stick') or nil
    if type(st)=='string' and #st>=1 and #st<=60 and string.match(st,'^[%w %._%-]+$') then item.stick=st end  -- a12-111 (see py)
    local qt=kind=='usb-ask' and field(fields,'q') or nil
    if type(qt)=='string' and #qt>=1 and #qt<=24 and string.match(qt,'^%w+$') then item.q=qt end  -- security review 111 L-1 (see py)
    if kind=='pin-reset' and type(self.stick_secret)=='string' then item.rc=self.stick_secret end  -- a12-111: this RAM item only (see py)
    items[#items+1]=item
    while #items>App.NOTICE_KEEP do table.remove(items,1) end
    last[kind]=now
    n=n+1
    if not App.ALERT_NEVER_HELD[kind] then ah[#ah+1]=now end
  end
  if told==nil and dead==(int_ok(data.dead) and data.dead or nil) and deep_eq(held,held0) then return nil end  -- nothing changed: no write
  local out={v=1,n=n,last=last,items=items,dead=dead}
  if next(held)~=nil then out.held,out.hs=held,hs end
  if #ah>0 then out.ah=ah end
  E.write_json(path,out,false)
  return told
end

-- a12-97 T1 (see py egress_write): <ram>/egress.json - the live carrier devices of this tick for the product's Telegram
App.EGRESS_FILE='egress.json'
App.EGRESS_KEEP=90
function App.egress_dev(d) return type(d)=='string' and (string.match(d,'^ovw%d%d?$')~=nil or string.match(d,'^ovo%d%d?$')~=nil) end
local function ms(x) return math.floor(x*1000+0.5)/1000 end
function App:egress_write(model,probes,devs,now)
  local ovalive=Mode.alive_devs(self.ovcheck)
  local order,seen={},{}
  local function add(tid,role) if type(tid)=='string' and not seen[tid] then seen[tid]=true;order[#order+1]={tid,role} end end
  local chans=model.channels or {}
  for _,c in ipairs(chans) do if c.role=='pair' then add(c.active,'pair') end end
  for _,c in ipairs(chans) do if c.role=='pair' then for _,m in ipairs(c.members or {}) do add(m,'pair') end end end
  for _,c in ipairs(chans) do
    if c.role~='pair' then add(c.active,'lane');for _,m in ipairs(c.members or {}) do add(m,'lane') end end
  end
  local old=E.read_json(self:r(App.EGRESS_FILE))
  local before={}
  if type(old)=='table' and type(old.devs)=='table' then
    for _,e in ipairs(old.devs) do if type(e)=='table' and type(e.dev)=='string' and type(e.ok)=='number' then before[e.dev]=e.ok end end
  end
  local out={}
  for _,x in ipairs(order) do
    local tid,role=x[1],x[2]
    local dev
    if Mode.is_ovpn(model,tid) then dev=ovalive[tid] or ((self.ov or {})[tid] or {}).dev
    else
      local t=by_id(model.tunnels,tid)
      if t~=nil and contains(devs,t.dev) then dev=t.dev end
    end
    if App.egress_dev(dev) then
      local ok
      if probes[tid]~=nil and probes[tid].ok==true then ok=now
      elseif before[dev]~=nil and now-before[dev]>=0 and now-before[dev]<=App.EGRESS_KEEP then ok=before[dev] end
      if ok~=nil then out[#out+1]={dev=dev,tunnel=tid,role=role,ok=ms(ok)} end
    end
  end
  E.write_json(self:r(App.EGRESS_FILE),{v=1,up=ms(now),devs=out},false)
  return out
end

local function model_ok(m)
  return type(m)=='table' and type(m.tunnels)=='table' and type(m.servers)=='table' and type(m.channels)=='table'
end
App.MODEL_PREV='model.prev.json'  -- owner 01.12 «только с дублем» (see py)
function App:model()
  local m=E.read_json(self:p('model.json'))
  -- Nano a72-1 X1: a model.json without its lists (damaged by hand) is no model (see py ov_main.model)
  if model_ok(m) then return Mo.any_country(m) end
  m=self:model_restore(m)
  return m~=nil and Mo.any_country(m) or nil
end
function App:model_stick()  -- see py model_stick
  local x=E.read_json(self:r(UB.USB_MIRROR))
  local base=type(x)=='table' and x.base or nil
  local out={}
  if type(base)~='string' or string.sub(base,1,1)~='/' then return out end
  for _,sn in ipairs({{'stick','model.json'},{'stick-prev',UB.MIRROR_DUP['model.json']}}) do
    local m=E.read_json(base..'/'..UB.MIRROR_DIR..'/'..sn[2])
    if model_ok(m) and not string.find(json.encode(m),'"'..'%*%*%*'..'"') then out[#out+1]={sn[1],m} end
  end
  return out
end
function App:model_told(src,m,cur)  -- VPN-OWN-693 once per source and revision (see py)
  local rev=I.own_rev(m)
  local x=E.read_json(self:r('model-restored.json'))
  if type(x)=='table' and x.from==src and x.rev==rev then return end
  E.write_json(self:r('model-restored.json'),{from=src,rev=rev},false)
  self:say(C('OWN-MODEL-RESTORED'),{{'from',src},{'rev',rev},{'servers',#m.servers},{'was',cur==nil and 'missing' or 'damaged'}})
end
function App:model_restore(cur)  -- see py model_restore
  local ok,res=pcall(function()
    local prev=E.read_json(self:p(App.MODEL_PREV))
    if model_ok(prev) then self:model_told('prev',prev,cur);return prev end
    if cur==nil and prev==nil then return nil end
    for _,x in ipairs(self:model_stick()) do
      E.write_json(self:p('model.json'),x[2],true)
      self:model_told(x[1],x[2],cur)
      return x[2]
    end
    return nil
  end)
  if ok then return res end
  return nil
end
function App:save_model(m,rotate)  -- the current RENAMED to model.prev.json, then the durable write (see py)
  local path=self:p('model.json')
  if rotate~=false and E.ro_path(path)==nil and model_ok(E.read_json(path)) then os.rename(path,self:p(App.MODEL_PREV)) end
  E.write_json(path,m,true)
end
-- the owner's choice of a pair member holds the CHANNEL (see py manual_holds): {channel id: member}
function App:manual_holds(model,walked)
  local raw=E.read_json(self:p('manual.json'))
  if type(raw)~='table' then raw={} end
  local out,keep,same={},{},true
  for _,c in ipairs((model or {}).channels or {}) do
    if c.role=='pair' and raw[c.id]==c.active and c.active~=c.primary then out[c.id]=c.active;keep[c.id]=c.active end
    if c.role=='pair' and type(c.reserve)=='table' and self.settings.provider_failover~=0 then  -- critic -111 H2 (S12): a hold of a reserve member (see py)
      for _,m in ipairs(c.reserve.members or {}) do if raw[c.id]==m then out[c.id]=m;keep[c.id]=m end end
    end
    -- Fable a1279 M7: the owner's choice is kept while a bridge walks it (walked = ctl.json bridge.from, see py)
    if c.role=='pair' and raw[c.id]~=c.active and type(walked)=='string' and raw[c.id]==walked and walked~=c.primary then
      for _,m in ipairs(c.members or {}) do if m==walked then keep[c.id]=walked end end
    end
  end
  for k,v in pairs(raw) do if keep[k]~=v then same=false end end
  for k,v in pairs(keep) do if raw[k]~=v then same=false end end
  if not same then E.write_json(self:p('manual.json'),keep,true) end
  return out
end
function App:bridge_owner(model,st)  -- a13-152 (L-29 b): «switch here» on the carrying tunnel ends the bridge of the owner's member (see py)
  local br=st.bridge
  if type(br)~='table' then return end
  local raw=E.read_json(self:p('manual.json'))
  local kept=false
  for _,c in ipairs((model or {}).channels or {}) do
    if c.role=='pair' and type(raw)=='table' and br.from~=nil and raw[c.id]==br.from then kept=true end
  end
  if kept then br.held=true elseif br.held==true then st.bridge=nil end
end
function App:set_manual(model,cid,tid)
  local raw=E.read_json(self:p('manual.json'))
  if type(raw)~='table' then raw={} end
  local c
  for _,x in ipairs(model.channels or {}) do if x.id==cid then c=x end end
  if c~=nil and tid~=c.primary then raw[cid]=tid else raw[cid]=nil end
  E.write_json(self:p('manual.json'),raw,true)
end
-- Opus 22.11 OP-M7: an unreadable / empty file or a value outside MODES is `unknown` - never `off` (VPN-OWN-147). A81-10: a MISSING
-- mode.json is `off` only without a takeover mark, else `unknown` too (VPN-OWN-227): the one truth table Mode.owner (see py)
App.MODES={off=true,on=true,enabling=true,restoring=true}
function App:mode()
  return Mode.owner(E.read_json(self:p('mode.json')),function()  -- a12-107 (critic M-3): the marks through the RAM shadow
    local out={}
    for _,m in ipairs(Mode.TAKEOVER_MARKS) do if E.ro_exists(self.conf..'/'..m) then out[#out+1]=m end end
    return out
  end)
end
function App:set_mode(mode)
  E.write_json(self:p('mode.json'),{mode=mode},true)
  if mode=='off' then os.remove(self:r('off-result.json')) end  -- a96 B95-03 (see py)
  if mode=='off' or mode=='enabling' then os.remove(self:r(App.STARTS_FILE)) end  -- a12-98 G-07: the crash evidence of one run (see py)
end

-- kernel ----------------------------------------------------------------------------------------------------------------
function App:idpub(model)
  if self._idpub==nil then self._idpub=E.identity_pubs(self.ctx,model) end
  return self._idpub
end

function App:hint()
  local st=E.read_json(self:r('state.json'))
  local jr=E.read_json(self:r('journal.json'))
  local texts,peers={},{}
  if type(st)=='table' then
    if type(st.nft)=='string' then texts[#texts+1]=st.nft end
    peers=type(st.peers)=='table' and st.peers or {}
  end
  local sec={}
  for i,t in ipairs(texts) do sec[i]=t end
  if type(jr)=='table' and type(jr.plan)=='table' then
    local ph=type(jr.journal)=='table' and jr.journal.phase or nil
    -- a13-137 R13/R14: a transition's texts vouch only while it runs; a finished plan without the state written after it: only its
    -- own text (state.json stale); with it: only state.json (see py hint)
    local done=ph=='COMMITTED' or ph=='ROLLED-BACK'
    local all={['nft:final']=true,['nft:union']=true,['nft:old']=true}
    local trust
    if jr.state_written==true and type(st)=='table' and K.nft_meta_text(st.nft)~=nil then trust={}  -- R15/R16: an own state text only (see py)
    else
      trust=ph=='COMMITTED' and {['nft:final']=true} or ph=='ROLLED-BACK' and {['nft:old']=true} or all
      local pt=type(jr.plan.texts)=='table' and jr.plan.texts or {}
      local has=false
      for k in pairs(trust) do if K.nft_meta_text(pt[k])~=nil then has=true end end  -- R17: an own text only (see py)
      if done and has then
        sec={}  -- a plan with no nft text (a peer restart): state.json stays the reference (see py)
        local ref=self:applied_ref()  -- R18: the reference = the applied state of the rearm / repair (see py)
        if type(ref)=='table' then sec={P.after(ref).nft};trust={} end
      end
    end
    for _,k in ipairs({'nft:final','nft:union','nft:old'}) do
      local t=(jr.plan.texts or {})[k]
      if type(t)=='string' and not contains(texts,t) then texts[#texts+1]=t end
      if type(t)=='string' and trust[k] and not contains(sec,t) then sec[#sec+1]=t end
    end
  end
  return {nft_texts=texts,peers=peers,sec_texts=sec}
end

-- review 26.11: the routing kill switch of early, boot and the tick repair covers the EFFECTIVE model (see py App.killswitch_routes)
function App:killswitch_routes(model) return E.routing_killswitch(self.ctx,Mo.effective(model),self:net_plan().carry) end  -- a12-107: + carry

function App:kernel(model)
  -- a13-137: the status of the state reuses the kernel this daemon read in this tick (younger than STATE_KERNEL_AGE s; see py status_kernel)
  if self.status_only and self.daemon and self.klast~=nil and self.ctx:clock()-(self.klast_t or -1e9)<App.STATE_KERNEL_AGE
    and self.klast_key==App.kernel_key(model) then return self.klast end  -- Nano D9: the same model only (see py kernel_key)
  self:fw_backend()  -- a72c B7: sets ctx.fw before the kernel is read (the iptables part is read only under that backend)
  local k=E.read_kernel(self.ctx,model,self:idpub(model),self:hint())
  self.klast,self.klast_t,self.klast_key=k,self.ctx:clock(),App.kernel_key(model)  -- a13-137: the state of the same tick reuses this read (see py)
  return k
end
function App.kernel_key(model)  -- Nano D9: the model a kernel read belongs to (see py kernel_key)
  local m=type(model)=='table' and model or {}
  local function part(xs,ks)
    local o={}
    for _,x in ipairs(type(xs)=='table' and xs or {}) do
      if type(x)=='table' then
        local f={}
        for i,k in ipairs(ks) do local v=x[k];f[i]=(v==nil) and 'None' or tostring(v) end
        o[#o+1]=table.concat(f,':')
      end
    end
    return table.concat(o,';')
  end
  return table.concat({part(m.tunnels,{'id','dev','active','identity'}),part(m.openvpn,{'id','dev'}),part(m.channels,{'id','active'})},'|')
end

-- the desired state with the Ф2 user settings (see py/ov_main.App.want)
function App:want(model,only)
  if not self.wan_read then self:wan_devs_read() end  -- a12-97 S-01: the first want() of every process knows the WAN devices (see py)
  model=Mo.effective(model)  -- a12-81 (see py)
  local ldns={}
  if self.settings.dns=='tunnel' then
    local lr=self:lanes_read(model)
    local names={};for n in pairs(lr) do names[#names+1]=n end;table.sort(names)
    for _,n in ipairs(names) do if #lr[n].domains>0 then ldns[#ldns+1]=n end end
  end
  local np=self:net_plan()  -- a12-107 (see py want)
  local d=Mo.desired(model,only,{['local']=self.settings.local_ifaces,direct=np.direct,carry=np.carry,wan=self.wan_devs,wan_mtu=self.wan_mtu,
    dns=self.settings.dns=='tunnel' and self.settings.dns_port or nil,conntrack=self.settings.conntrack_old~=false,
    lane_dns=ldns,ovpn_dev=Mode.alive_devs(self.ovcheck),ovpn_addr=self:ovpn_addr(model),fw=self:fw_backend(),noct=self:fw_noct(),
    lane_follow_pair=self.settings.lane_follow_pair~=false})
  if only==nil then self:follow_say(d.follow or {}) end  -- Nano a127 X1 (see py)
  return d
end

-- a13-127: VPN-OWN-705 once per change of a lane riding the pair's carrier, only by the daemon (see py follow_say)
function App:follow_say(follow)
  if not self.daemon then return end
  local first=self.follow_prev==nil
  local changed=first
  local now,old,keys,seen={},self.follow_prev or {},{},{}
  for _,f in ipairs(follow) do now[f.channel]=f end
  for k in pairs(now) do if not seen[k] then seen[k]=true;keys[#keys+1]=k end end
  for k in pairs(old) do if not seen[k] then seen[k]=true;keys[#keys+1]=k end end
  table.sort(keys)
  for _,ch in ipairs(keys) do
    local a,b=old[ch],now[ch]
    if b~=nil and (a==nil or a.via~=b.via or a.dev~=b.dev) then
      self:say(C('OWN-LANE-FOLLOWS-PAIR'),{{'channel',ch},{'on',1},{'tunnel',b.tunnel},{'via',b.via},{'dev',b.dev}})
      changed=true
    elseif b==nil and a~=nil then
      self:say(C('OWN-LANE-FOLLOWS-PAIR'),{{'channel',ch},{'on',0},{'tunnel',a.tunnel}})
      changed=true
    end
  end
  self.follow_prev=now
  if changed then self:follow_write(follow) end
end

App.FOLLOW_FILE='follow.json'  -- <ram>: the lanes that ride the pair's carrier now (a13-128, see py follow_write)
function App:follow_write(follow)
  local rows={}
  for _,f in ipairs(follow) do rows[#rows+1]={channel=f.channel,tunnel=f.tunnel,via=f.via,dev=f.dev} end
  pcall(function() E.write_json(self:r(App.FOLLOW_FILE),{t=self.ctx:clock(),rows=rows},false) end)
end

function App:follow_read()
  local out={}
  local ok=pcall(function()
    if not self:pid_alive() then return end
    local d=E.read_json(self:r(App.FOLLOW_FILE))
    local rows=type(d)=='table' and d.rows or nil
    for _,f in ipairs(type(rows)=='table' and rows or {}) do
      if type(f)=='table' and type(f.channel)=='string' and type(f.via)=='string' then out[f.channel]={tunnel=f.tunnel,via=f.via,dev=f.dev} end
    end
  end)
  if not ok then return {} end
  return out
end

-- stage Б: the mode setting and the OpenVPN members (see py/ov_main.App.mode_allowed / ovpn_probe) ----------------------
function App:mode_allowed()
  if self.settings_bad then return {ok=false,code=C('OWN-MODE-NOT-ALLOWED'),bad=true} end
  local a=Mode.allowed(self.settings)
  a.bad=false
  return a
end

-- a12-73: how this router's openvpn runs (GL 4.11 openvpn 2.6.12 has no management interface; see py App.ovpn_caps):
-- {launch='mgmt'|'nomgmt'|nil (cannot run at all), run, mgmt, why, version} or nil (a status poll). Once per boot + every import.
App.OVPN_CAPS_FILE='ovpn-caps.json'
App.OVHOSTS_FILE='ovpn-hosts.json'  -- a12-95 F95G-06: the executor's host memory across a daemon restart (RAM, see py)
App.WALK_FILES={'ctl.json',App.OVHOSTS_FILE}  -- a12-95: the walk memory in RAM (see py)
function App:walk_clear()  -- a12-95 (Fable OG2-03, Nano n95og2): the ONE place that forgets the walk memory (see py)
  for _,name in ipairs(App.WALK_FILES) do os.remove(self:r(name)) end
  self.ovhosts=nil
  self:owner_walk_end();self:owner_pick_end()  -- a13-153: a command that still waits ends with the mode (see py)
  self:walk_forget()  -- a12-96 (Fable OG2-07): the flash copy goes on every exit from the mode (see py)
end
function App:ovhosts_in(tid,t)  -- a12-95 F95G-06: a new executor takes the earlier one's soft / held (see py _ovhosts_in)
  if self.ovhosts==nil then
    local x=E.read_json(self:r(App.OVHOSTS_FILE))
    self.ovhosts=type(x)=='table' and x or {}
  end
  local rec=self.ovhosts[tid]
  if type(rec)=='table' then
    local st={}
    for k,v in pairs(type(t.st)=='table' and t.st or {}) do st[k]=v end
    for _,k in ipairs({'soft','held'}) do
      if type(rec[k])=='table' and next(rec[k])~=nil then st[k]=rec[k] end
    end
    t.st=st
  end
end
function App:ovhosts_out(tid,t)  -- a12-95 F95G-06: written when it changed (see py _ovhosts_out)
  local st=type(t.st)=='table' and t.st or {}
  local rec={}
  for _,k in ipairs({'soft','held'}) do
    if type(st[k])=='table' and next(st[k])~=nil then rec[k]=st[k] end
  end
  if self.ovhosts==nil then self.ovhosts={} end
  if deep_eq(self.ovhosts[tid] or {},rec) then return end
  if next(rec)~=nil then
    local copy={}
    for k,v in pairs(rec) do local m={};for h,x in pairs(v) do m[h]=type(x)=='table' and {x[1],x[2]} or x end;copy[k]=m end
    self.ovhosts[tid]=copy
  else self.ovhosts[tid]=nil end
  pcall(E.write_json,self:r(App.OVHOSTS_FILE),self.ovhosts,false)
end
-- a12-96 (owner 27.11 ~16:40): the walk memory on flash (ov_persist; see py App.walk_restore / walk_reage / walk_wan / walk_freeze /
-- walk_save / walk_forget and the internal design notes)
function App.file_exists(path) local f=io.open(path,'rb');if f then f:close();return true end;return false end
function App:walk_restore()
  if self.wrest then return nil end
  self.wrest=true
  if App.file_exists(self:r('ctl.json')) then  -- a daemon restart in the same boot: RAM is newer (see py)
    local meta=E.read_json(self:r(Pe.META))
    if type(meta)=='table' and type(meta.reage)=='table' then self.wre=meta.reage end
    return nil
  end
  local path=self:p(Pe.FILE)
  local saved=E.read_json(path)
  if saved==nil then return nil end
  local now,wall=self.ctx:clock(),self.ctx:wall()
  local snap,info=Pe.restore(saved,self.ctx:boot_id(),now,wall,self:clock_synced(),self:ctl_cfg())
  local code=info.code
  if code=='OWN-PERSIST-DAMAGED' then
    local data=E.read_file(path)
    if data~=nil then local f=io.open(self:r(Pe.BAD),'wb');if f then f:write(string.sub(data,1,65536));f:close() end end
    self.wforeign=true
    return self:say(C(code),{{'why',info.why},{'file',path}})
  end
  if snap==nil then
    os.remove(path)
    return self:say(C(code),{{'why',info.why},{'off_s',info.off},{'clock',info.clock}})
  end
  if next(snap.ctl)~=nil then E.write_json(self:r('ctl.json'),snap.ctl,false) end
  if next(snap.hosts)~=nil and not App.file_exists(self:r(App.OVHOSTS_FILE)) then
    E.write_json(self:r(App.OVHOSTS_FILE),snap.hosts,false)
    self.ovhosts=nil
  end
  if info.clock=='same-boot' then self.wsaved=snap else self.wforeign=true end
  self.wre=info.reage
  if self.wre~=nil then pcall(E.write_json,self:r(Pe.META),{reage=self.wre},false) end
  return self:say(C(code),{{'why',info.why},{'clock',info.clock},{'off_s',info.off},{'episodes',info.episodes},{'tried',info.tried},
    {'held',info.held},{'blocked',info.blocked},{'ntp_later',self.wre~=nil}})
end
function App:walk_hosts()
  if self.ovhosts==nil then
    local x=E.read_json(self:r(App.OVHOSTS_FILE))
    self.ovhosts=type(x)=='table' and x or {}
  end
  return self.ovhosts
end
function App:walk_reage(raw,now,cfg)
  local rec=self.wre
  if rec==nil or not self:clock_synced() then return raw end
  self.wre=nil
  os.remove(self:r(Pe.META))
  local wall=self.ctx:wall()
  local hosts=self:walk_hosts()
  local _,info=Pe.reage({ctl=raw,hosts=hosts},rec,now,wall,cfg)
  for tid,t in pairs(self.ov or {}) do  -- the live executors hold their own copy of the host memory
    if type(t.st)=='table' then
      local v={}
      for _,k in ipairs({'soft','held'}) do if type(t.st[k])=='table' then v[k]=t.st[k] end end
      Pe.reage({hosts={[tid]=v}},rec,now,wall,cfg)
    end
  end
  if next(hosts)~=nil then pcall(E.write_json,self:r(App.OVHOSTS_FILE),hosts,false) end
  self:say(C('OWN-PERSIST-REAGED'),{{'off_s',info.off},{'moved',info.n},{'episodes_end',info.long}})
  return raw
end
function App:walk_wan(raw,st,act,now)
  if raw.wan~='down' and st.wan=='down' then
    local sids
    st,sids=Pe.withdraw(st,now-Pe.WAN_GRACE,now)
    if #sids>0 then self.wurg=true end  -- a12-98 (critic A-06): written at the urgent cadence (see py)
    if #sids>0 then self:say(C('OWN-WAN-FAIL-WITHDRAWN'),{{'servers',table.concat(sids,',')},{'seconds',Pe.WAN_GRACE}}) end
  elseif raw.wan=='down' and st.wan=='up' then
    st=Pe.keep_episodes(st,now)
  end
  if act.code==C('OWN-TICK-LATE') then st=Pe.keep_episodes(st,now) end
  return st
end
function App:walk_freeze(raw,now)
  local last=self.wlast
  self.wlast=now
  if raw.wan~='down' then self.wfrz=0;return raw end
  local d=last~=nil and now-last or 0
  local frz=self.wfrz or 0
  if d>0 and d<=30 and frz+d<=Pe.FREEZE_MAX then
    Pe.freeze(raw,d,self.wre)  -- Nano n96persist X1: a pending re-age moves with the freeze (see py)
    if self.wre~=nil then pcall(E.write_json,self:r(Pe.META),{reage=self.wre},false) end
    self.wfrz=frz+d
    self:walk_freeze_hosts(raw,d)
  end
  return raw
end
function App:walk_freeze_hosts(raw,d)  -- a12-96 (review O1-01): the host records + the verdict time move with the freeze (see py)
  if type(raw.wan_since)=='number' then raw.wan_since=raw.wan_since+d end
  local seen={}  -- the executor's soft / held may be the very tables of the RAM host memory: each moved once (see py)
  local function move(st)
    if type(st)~='table' then return end
    if type(st.soft)=='table' and not seen[st.soft] then
      seen[st.soft]=true
      for _,r in pairs(st.soft) do
        if type(r)=='table' and type(r[2])=='number' and not seen[r] then seen[r]=true;r[2]=r[2]+d end
      end
    end
    if type(st.held)=='table' and not seen[st.held] then
      seen[st.held]=true
      for h,v in pairs(st.held) do if type(v)=='number' then st.held[h]=v+d end end
    end
  end
  for _,t in pairs(self.ov or {}) do
    move(t.st)
    if type(t.ep)=='number' then  -- a13-148 (Codex 148 r4 #3): the silent-login evidence of the current episode moves with walk_ep (see py)
      if type(t.sil)=='table' and t.sil[1]==t.ep then t.sil[1]=t.ep+d end
      t.ep=t.ep+d
    end
  end
  local cache=self.ovhosts
  if cache==nil then
    local x=E.read_json(self:r(App.OVHOSTS_FILE))
    cache=type(x)=='table' and x or {}
  end
  for _,rec in pairs(cache) do move(rec) end
  self.ovhosts=cache
  if next(cache)~=nil then pcall(E.write_json,self:r(App.OVHOSTS_FILE),cache,false) end
end
function App:walk_save(st,now)
  if not self.wsinit then
    self.wsinit=true
    self.wt,self.wn=nil,{}
    if self.wsaved==nil and not self.wforeign then
      local x=E.read_json(self:p(Pe.FILE))
      if x~=nil and (Pe.valid(x)~='' or x.boot~=self.ctx:boot_id()) then self.wforeign=true
      elseif type(x)=='table' then self.wsaved={ctl=x.ctl,hosts=x.hosts or {}} end
    end
  end
  local snap=Pe.snapshot(st,self:walk_hosts())
  local kind=Pe.change(self.wsaved,snap)
  if kind==nil then self.wurg=false end  -- a12-98 A-06 (see py)
  if kind~=nil and st.wan=='down' and not self.wurg then kind='idle'  -- nothing is judged while the WAN is down (see py)
  elseif self.wurg and kind~=nil then kind=(kind=='fail') and 'fail' or 'urgent' end  -- a12-98 A-06: a withdrawal is never deferred (see py)
  if self.wforeign then kind=kind or 'normal' end
  if not Pe.due(self.wt,kind,self.wn,now) then return end
  self.wt=now
  local ok,err=pcall(E.write_json,self:p(Pe.FILE),Pe.file(snap,self.ctx:boot_id(),now,self.ctx:wall(),self:clock_synced(),Pe.used(st,now),self.wre),true)  -- a12-97 A-02; a12-98 A-04
  if not ok then
    if not self.wfail then
      self.wfail=true
      self:say(C('OWN-PERSIST-WRITE-FAILED'),{{'error',tostring(err)},{'retry_s',Pe.gap(kind,self.wn,now)}})
    end
    return
  end
  self.wfail,self.wforeign,self.wsaved,self.wurg=false,false,snap,false
  local wn={}
  for _,t in ipairs(self.wn) do if now-t>=0 and now-t<3600 then wn[#wn+1]=t end end
  wn[#wn+1]=now
  self.wn=wn
end
function App:walk_forget()
  os.remove(self:p(Pe.FILE))
  os.remove(self:r(Pe.META))
  self.wsaved,self.wre,self.wforeign={ctl={},hosts={}},nil,false
end
App.RPC_MARK='rpc-lua.json'  -- a12-73: {action, t} before a mutating RPC action (the Python fallback reads it, see py)
App.RPC_DIR='/var/run/homensai-vpn'  -- security review 111 L-4 (see py rpc_sweep)
App.RPC_SWEEP_EVERY=60
function App:rpc_sweep(where)
  local t=self.ctx:clock()
  if where~='rpc' and (self.cmd_sweep_t==nil or t<self.cmd_sweep_t or t-self.cmd_sweep_t>=E.CMD_LEFT_AGE) then  -- a13-149 (C1, see py)
    self.cmd_sweep_t=t
    local okc,left=pcall(E.cmd_sweep,self.ram)
    if okc and left>0 then pcall(self.event,self,'cmd-files-removed '..string.format('%d',left)) end
  end
  local ok,n=pcall(E.rpc_in_sweep,App.RPC_DIR)
  if ok and type(n)=='number' and n>0 then
    local oks,code=pcall(function() return self:say(C('OWN-RPC-STALE-REMOVED'),{{'n',n},{'where',where}}) end)
    if oks then return code end
  end
  return nil
end
App.CAPS_RETRY=600
function App:ovpn_caps(fresh)
  -- Nano a73 p2 X1: every call reads the RAM file again; «cannot run» is probed again after CAPS_RETRY s (see py)
  local rec=E.read_json(self:r(App.OVPN_CAPS_FILE))
  if not fresh and type(rec)=='table' and rec.boot==self.ctx:boot_id() and type(rec.run)=='boolean'
      and (rec.launch=='mgmt' or rec.launch=='nomgmt' or rec.launch==json.null or rec.launch==nil)  -- a13-153: read_json gives nil for null
      and ((rec.launch~=nil and rec.launch~=json.null) or self.status_only or type(rec.t)~='number'
        or (self.ctx:clock()-rec.t>=0 and self.ctx:clock()-rec.t<App.CAPS_RETRY)) then
    if rec.launch==json.null then rec.launch=nil end
    self.ovcaps=rec
    return rec
  end
  if self.status_only then return nil end
  local R=require('ov_ovrun')  -- lazily: a model without OpenVPN never loads the executor
  local c=R.caps(function(argv)
    local rc,out,err=self.ctx:run(argv)
    return rc,(out or '')..(err or '')
  end,self:r('ovpn')..'/probe')
  c.boot=self.ctx:boot_id();c.t=self.ctx:clock()
  local rec2={}
  for k,v in pairs(c) do rec2[k]=v end
  rec2.launch=c.launch or json.null
  rec2.version=c.version or json.null
  E.write_json(self:r(App.OVPN_CAPS_FILE),rec2,false)
  if c.launch~=nil then
    self:say(C('OWN-OVPN-LAUNCH'),{{'management',c.launch=='mgmt' and 'yes' or 'no'},{'version',c.version or '-'}})
  else
    self:say(C('OWN-OVPN-UNRUNNABLE'),{{'why',c.why},{'version',c.version or '-'}})
  end
  self.ovcaps=c
  return c
end

function App:ovpn_addr(model)
  if #Mode.ovpn_members(model)==0 then return {} end
  local rc,out=self.ctx:run({'ip','-j','-4','addr','show'})
  if rc~=0 then return {} end
  return Mode.ovpn_addr(out)
end

function App:ovlogins_in(t,now)  -- Fable a1279 H3: the login pace counts the ACCOUNT's logins (F79-6: uptime + boot, see py _ovlogins_in)
  -- a12-111 (c): ONE list per PROVIDER account ('main' = the main provider; ovpn-logins.json v2 when another one logged in) (see py)
  local key=self:ovkey(t)
  local keep=require('ov_ovpn').login_keep(self.settings.ovpn)  -- Fable a1279 L5 (see py)
  if self.ovacc==nil then
    self.ovacc={}
    if self.ovlg~=nil then  -- set before (a test): the main account's list
      self.ovacc.main={lg=self.ovlg,t=self.ovlg_t,marks=self.ovmarks or {}}
    else
      local O=require('ov_ovpn')
      local saved=E.read_json(self:p('ovpn-logins.json'))
      local docs
      if type(saved)=='table' and saved[1]==nil then docs=PV.logins_split(saved,'main') else docs={main=saved} end  -- the bare list of -79 = the main one (see py)
      local names={}
      for name in pairs(docs) do names[#names+1]=name end
      table.sort(names)
      for _,name in ipairs(names) do
        local lg0,same=O.logins_load(docs[name],self.ctx:boot_id(),now,keep)
        self.ovacc[name]={lg=lg0,t=same and docs[name].t or nil,marks=O.marks_load(docs[name],self.ctx:boot_id(),now)}
      end
    end
  end
  local a=self.ovacc[key] or {lg={},t=nil,marks={}}
  self.ovlg,self.ovlg_t,self.ovmarks=a.lg,a.t,a.marks
  local lg={}
  for _,x in ipairs(self.ovlg) do if now-x>=0 and now-x<keep then lg[#lg+1]=x end end
  table.sort(lg)
  self.ovlg=lg
  self.ovacc[key]={lg=self.ovlg,t=self.ovlg_t,marks=self.ovmarks}
  local st={}
  if type(t.st)=='table' then for k,v in pairs(t.st) do st[k]=v end end
  local c={}
  for i,x in ipairs(lg) do c[i]=x end
  st.logins=c
  local mk=self.ovmarks or {}
  st.last,st.unclean=mk.last,mk.unclean  -- a12-82: the ACCOUNT's anchors (see py)
  st.closed=self:ovclosed_get(key,now)  -- a12-111 sessgap: the exit of the account's last OpenVPN process, RAM only (see py)
  st.glcool=self:glcool_now(now)  -- a12-97 C1/C2: the hosts GL's OpenVPN client just left (see py)
  st.linger=nil
  if self.linger~=nil then st.linger={at=self.linger.at,used=self.linger.used==true} end  -- a12-103: the account's one retry (see py)
  t.st=st
end

function App:ovlogins_out(t,now)  -- written on a new login; logins of an earlier boot again every SAVE_EVERY s (see py)
  local O=require('ov_ovpn')
  local new,again={},false
  local keep=O.login_keep(self.settings.ovpn)  -- Fable a1279 L5
  local key=self:ovkey(t)  -- a12-111 (c): this member's provider account (see py)
  if type(self.ovacc)=='table' and self.ovacc[key]~=nil then
    local a=self.ovacc[key]
    self.ovlg,self.ovlg_t,self.ovmarks=a.lg,a.t,a.marks
  end
  if type(t.st)=='table' and type(t.st.logins)=='table' then
    for _,x in ipairs(t.st.logins) do if type(x)=='number' and now-x>=0 and now-x<keep then new[#new+1]=x end end
  end
  table.sort(new)
  -- a12-82: the member's step may only have moved the account's anchors - its values are the account's now (see py)
  local st=type(t.st)=='table' and t.st or {}
  self:ovclosed_out(t)  -- a12-111 sessgap: an exit of the step, RAM only (see py)
  local lg=O.linger_norm(st.linger)
  if lg~=nil and lg.used and self.linger~=nil and not self.linger.used then  -- a12-103: the one retry is spent (see py)
    self.linger={at=self.linger.at,used=true}
    pcall(E.write_json,self:r(App.LINGER_FILE),self.linger,false)
  end
  local marks={last=type(st.last)=='number' and st.last or nil,unclean=type(st.unclean)=='number' and st.unclean or nil}
  local old=false
  for _,x in ipairs(new) do if x<=0 then old=true end end
  for _,x in pairs(marks) do if x<=0 then old=true end end
  if old then again=self.ovlg_t==nil or now-self.ovlg_t>=O.SAVE_EVERY end
  if deep_eq(new,self.ovlg) and deep_eq(marks,self.ovmarks or {}) and not again then return end
  self.ovlg,self.ovlg_t,self.ovmarks=new,now,marks
  local acc=type(self.ovacc)=='table' and self.ovacc or {}
  acc[key]={lg=new,t=now,marks=marks}
  self.ovacc=acc
  local docs,names={},{}
  for k,v in pairs(acc) do docs[k]=O.logins_file(v.lg,self.ctx:boot_id(),now,v.marks);names[#names+1]=k end
  local out
  if #names==1 and names[1]=='main' then out=docs.main  -- v1 while only the main one
  else out=PV.logins_join(docs,self.ctx:boot_id(),now) end
  pcall(E.write_json,self:p('ovpn-logins.json'),out,true)
end

function App:ovpn_flight()  -- Fable P6 (see py ovpn_flight)
  local busy,tried={},{}
  for tid,t in pairs(self.ov) do
    if t.job~=nil then busy[tid]=true end
    if type(t.att)=='table' and t.att[1]==t.ep and type(t.att[2])=='number' and t.att[2]>0 then tried[tid]=t.att[2] end
  end
  return busy,tried
end
function App:ovpn_silent()  -- a13-148 (Codex 147 r1 #1 / #4): {member: {episode, n}} of the current episode (see py ovpn_silent)
  local out={}
  for tid,t in pairs(self.ov) do
    local v=t.sil
    if type(v)=='table' and v[1]~=nil and v[1]==t.ep and type(v[2])=='table' then
      local n=0
      for _ in pairs(v[2]) do n=n+1 end
      if n>0 then out[tid]={v[1],n} end
    end
  end
  return out
end
-- a12-111 sessgap (owner 01.12): the exit of the last OpenVPN process of each provider account, RAM only (see py _ovclosed_get)
App.CLOSED_FILE='ovpn-closed.json'
function App:ovclosed_get(key,now)
  if self.ovclosed==nil then
    self.ovclosed={}
    local saved=E.read_json(self:r(App.CLOSED_FILE))
    if type(saved)=='table' and saved.boot==self.ctx:boot_id() and type(saved.closed)=='table' then
      for k,v in pairs(saved.closed) do if type(k)=='string' and type(v)=='number' then self.ovclosed[k]=v end end
    end
  end
  local v=self.ovclosed[key]
  if v~=nil and (now==nil or v-now<3600) then return v end
  return nil
end
function App:ovclosed_out(t)  -- the latest exit of the account wins; RAM file only (see py _ovclosed_out)
  local st=type(t.st)=='table' and t.st or {}
  local v=st.closed
  if type(v)~='number' then return end
  local key=self:ovkey(t)
  local old=self:ovclosed_get(key)
  if old~=nil and v<=old then return end
  self.ovclosed[key]=v
  local c={}
  for k,x in pairs(self.ovclosed) do c[k]=x end
  pcall(E.write_json,self:r(App.CLOSED_FILE),{boot=self.ctx:boot_id(),closed=c},false)
end
function App:ovdown(t,now)  -- a member's processes stop: their exits are the account's session-gap anchor (see py _ovdown)
  t:down(now)
  self:ovclosed_out(t)
end

function App:ovkey(t)  -- a12-111 (c): the provider account of an OpenVPN member's logins (see py _ovkey)
  local e=type(t.entry)=='table' and t.entry or {}
  local p=e.provider
  if type(p)~='string' then p=require('ov_ovpn').provider_of_entry(e).id end  -- step 3: the profile / host names (see py)
  local prim=self.prov_primary
  if type(p)=='string' and prim~=nil and p~='other' and p~=prim and contains(PV.NAMES,p) then return p end
  return 'main'
end

function App:ovacct_key(tid)  -- the provider account of a member = the login of its profile ('' = unknown), RAM only
  local sec=type(self.ctx.secrets)=='table' and self.ctx.secrets['ovpn:'..tid] or nil
  return type(sec)=='table' and type(sec.user)=='string' and sec.user or ''
end

function App:ovacct_in(tid,t,now)  -- a12-80: the login pause after AUTH_FAILED is the ACCOUNT's (see py _ovacct_in)
  local O=require('ov_ovpn')
  if self.ovacct==nil then
    local saved=E.read_json(self:p('ovpn-acct.json'))
    local rows,same=O.accounts_load(saved,self.ctx:boot_id(),now,self.settings.ovpn)
    self.ovacct,self.ovacct_names={},{}
    local names={}
    for name in pairs(rows) do names[#names+1]=name end
    table.sort(names)
    for _,name in ipairs(names) do
      local k=self:ovacct_key(name)
      if self.ovacct[k]==nil or self.ovacct[k]['until']<rows[name]['until'] then
        self.ovacct[k]=rows[name];self.ovacct_names[k]=name
      end
    end
    if same or #names==0 then self.ovacct_file=rows end  -- the live rows of the file (nil = write it anew)
    self.ovacct_t=same and saved.t or nil
  end
  local st={}
  if type(t.st)=='table' then for k,v in pairs(t.st) do st[k]=v end end
  st.account=O.account_row({account=self.ovacct[self:ovacct_key(tid)]})
  t.st=st
  -- a12-111 (BACKLOG-110 item 28): the provider profile of the member's account - its pace and its session limit (see py)
  local sec=type(self.ctx.secrets)=='table' and self.ctx.secrets['ovpn:'..tid] or nil
  local lim=O.limits(O.provider_of_entry(t.entry,type(sec)=='table' and sec.ca or nil))
  local slot=(self.ovslot or {})[tid]~=false  -- a12-111 onesession: the session plan's word
  local c={}
  for k,v in pairs(type(self.settings.ovpn)=='table' and self.settings.ovpn or {}) do c[k]=v end
  c.stops=self.settings.stops
  t.cfg=O.account_cfg(c,lim)
  local key,open=self:ovacct_key(tid),0
  for k,o in pairs(self.ov) do
    if k~=tid and self:ovacct_key(k)==key and type(o)=='table' and (o.dev~=nil or o.job~=nil) then open=open+1 end
  end
  t.acct={max=(O.account_sessions(t.entry,type(sec)=='table' and sec.ca or nil,self.settings.ovpn)),open=open,slot=slot}  -- a12-111 onesession: + slot
end

function App:ovacct_out(tid,t,now,t0)  -- the account's row follows the member's step; the live pauses go to flash (see py _ovacct_out)
  local O=require('ov_ovpn')
  local key=self:ovacct_key(tid)
  local cur,new=self.ovacct[key] or O.account_row({}),O.account_row(t.st)
  local stale=new['until']==nil and cur['until']~=nil and cur['until']>now and t0~=nil and cur.last~=nil and t0<cur.last
  if not deep_eq(new,cur) and not stale then
    self.ovacct[key]=new
    local name
    for k in pairs(type(self.ctx.secrets)=='table' and self.ctx.secrets or {}) do
      local id=type(k)=='string' and k:match('^ovpn:(.*)$') or nil
      if id and self:ovacct_key(id)==key and (name==nil or id<name) then name=id end
    end
    self.ovacct_names[key]=name or tid
  end
  local out={}
  for k,v in pairs(self.ovacct) do if v['until']~=nil and v['until']>now then out[self.ovacct_names[k]]=v end end
  if deep_eq(out,self.ovacct_file) and not (next(out)~=nil and (self.ovacct_t==nil or now-self.ovacct_t>=O.SAVE_EVERY)) then return end
  self.ovacct_file,self.ovacct_t=out,now
  pcall(E.write_json,self:p('ovpn-acct.json'),O.accounts_file(out,self.ctx:boot_id(),now),true)
end

-- one step of a member inside the account's login list and pause; Nano X1: an error never loses the login it already made (see py)
function App:ov_step(tid,t,now,fn)
  self:ovlogins_in(t,now)
  self:ovacct_in(tid,t,now)
  local t0=type(t.job)=='table' and t.job.t0 or nil
  local ok,a,b=pcall(fn)
  self:ovlogins_out(t,now)
  self:ovacct_out(tid,t,now,t0)
  if not ok then error(a,0) end
  return a,b
end

function App:ovpn_probe(model,now)
  local R=require('ov_ovrun')  -- lazily: a model without OpenVPN never loads the executor
  local tables={}
  for _,c in ipairs(model.channels) do tables[c.active]=c.table end
  local out,seen={},{}
  local caps=#Mode.ovpn_members(model)>0 and self:ovpn_caps() or nil
  local launch='mgmt'
  if type(caps)=='table' then launch=caps.launch end
  local app=self
  self:ovpn_refresh(now)  -- a12-98: an adopted process of an older launch is restarted once (see py)
  local O_=require('ov_ovpn')  -- a12-111 onesession
  self.ovmodel=model
  self:ovpn_slots(model,now)  -- a12-111 onesession: who may hold a session; the others give theirs back first (see py)
  self:ovpn_release(model,now)
  local function log(code,fields)
    if not code then return end
    if code==C('OWN-OVPN-HOST-TRY') and type(fields)=='table' and app.ov[fields.tunnel]~=nil then
      app:ovhosts_out(fields.tunnel,app.ov[fields.tunnel])  -- a12-95: the host memory on disk BEFORE the attempt's line (see py _ovlog)
      OPD.login(app,code,fields)  -- a12-111 ovprobe: a real login succeeded -> the key calibration of that host (see py)
    end
    local keys,l={},{}
    for k2 in pairs(fields or {}) do keys[#keys+1]=k2 end
    table.sort(keys)
    for _,k2 in ipairs(keys) do l[#l+1]={k2,fields[k2]} end
    app:say(code,l)
  end
  for _,e in ipairs(Mode.ovpn_members(model)) do
    local tid=e.id
    seen[tid]=true
    local t=self.ov[tid]
    -- the profile changed, or the launch of the binary (a12-73, Nano a73 p2 X1: openvpn repaired)
    local keep=false
    if t~=nil and not deep_eq(t.entry,e) and t.launch==(launch or 'none') then  -- a12-81: an adoptable change of the host list (see py)
      local idx
      local run
      keep,idx,run=PF.adopt(t.entry,e,t.idx)
      if keep and t.job==nil then t.entry,t.idx=run,idx end
    end
    if t~=nil and not keep and (not deep_eq(t.entry,e) or t.launch~=(launch or 'none')) then self:ovdown(t,now);t=nil;self.ovjob[tid]=nil end  -- a12-111 sessgap
    if t==nil then
      -- Nano 77046709 X3: the WAN fact always comes from here
      t=R.Tunnel(e,tables[tid],self.ctx.secrets['ovpn:'..tid] or {},self:r('ovpn'),self.settings.probe_targets,log,
        nil,(function() local c={};for k,v in pairs(self.settings.ovpn or {}) do c[k]=v end;c.stops=self.settings.stops;return c end)(),
        function() return self:wan_up() end,launch or 'mgmt')  -- a12-73: the launch of this binary
      -- a12-73: the binary cannot run at all (VPN-OWN-167 said once by ovpn_caps): never started
      t.launch=launch or 'none'
      if launch==nil then t.bad={code=C('OWN-OVPN-UNRUNNABLE'),why=caps.why or 'options'} end
      self.ov[tid]=t
      self:ovhosts_in(tid,t)  -- a12-95 F95G-06 (see py)
      t.table=tables[tid]
      -- a12-82 (owner rule 3, A81-13): a restart of the daemon adopts this member's live process - zero logins (see py)
      for _,dev in ipairs(PF.devs(e)) do
        if (self.ovadopt or {})[dev]~=nil and t.dev==nil then
          self.ovadopt[dev]=nil
          self:ov_step(tid,t,now,function() return t:adopt(dev,now) end)
        end
      end
    end
    t.table=tables[tid]
    -- stage B part 2: the tick never waits for CONNECTED (see py ovpn_probe)
    local r
    local slot=self.ovslot[tid]~=false  -- a12-111 onesession
    if t.job~=nil then r=self:ov_step(tid,t,now,function() return t:poll(now) end)  -- the account's lists around every step
    elseif t.dev==nil and t.bad==nil and slot then r=self:ov_step(tid,t,now,function() return t:switch(now,false) end) end  -- Nano a73 p2 X2
    if r~=nil and not r.pending then self.ovfin[tid]=r end
    if t.dev==nil and t.job==nil and not slot then  -- a12-111 onesession: no session of the account for it (see py)
      local rk=self.ovrank[tid] or 9
      local hv=nil
      if rk>O_.RANK_LANE then hv=self:ovpn_held(tid,e,now) end
      self.ovcheck[tid]={dev=nil,verdict='held',code=C('OWN-OVPN-ACCT-SESSIONS'),connecting=false,probe=hv}
      self:ovhosts_out(tid,t)
      self.ovnull=self.ovnull or {}
      if hv==nil and rk>O_.RANK_LANE and not self:ovpn_unjudged(tid,now) then out[tid]={ok=false,rtt=nil,skip=true}
      else out[tid]={ok=hv==true,rtt=nil,held=true} end  -- walkfix R1: no session - a switch onto it is a login that claims it (see py)
      if hv~=nil then self.ovnull[tid]=nil end
    else
    self.ovnull=self.ovnull or {}
    self.ovnull[tid]=nil  -- Fable stage 6 B-1: a member with its session is judged by its process (see py)
    local verdict,code
    if t.dev~=nil then verdict,code=self:ov_step(tid,t,now,function() return t:check(now) end)
    elseif t.job~=nil then verdict,code='connecting',nil
    else verdict,code='dead',(t.bad and t.bad.code) or (r and r.code) or C('OWN-OVPN-FATAL') end
    self.ovcheck[tid]={dev=t.dev,verdict=verdict,code=code,connecting=t.job~=nil}
    self:ovhosts_out(tid,t)  -- a12-95 F95G-06
    -- Nano 7181cdc9 X1: the real verdict; only the member whose pending action IS this job skips the tick (see py)
    out[tid]={ok=verdict=='alive',rtt=nil,skip=t.job~=nil and (self.ovjob[tid]==t.job.gen or (self.ovref or {})[tid]==t.job.gen)}
    if verdict=='alive' and code==C('OWN-PASSIVE-ALIVE') then out[tid].passive=true end  -- walkfix R2 (see py)
    end
  end
  local gone={}
  for tid in pairs(self.ov) do if not seen[tid] then gone[#gone+1]=tid end end
  table.sort(gone)
  for _,tid in ipairs(gone) do
    local t=self.ov[tid]
    self:ovdown(t,now);self.ov[tid]=nil;self.ovcheck[tid]=nil;self.ovjob[tid]=nil  -- a12-111 sessgap
    t.st={};self:ovhosts_out(tid,t)  -- a12-95 Fable OG2-04: its host memory goes (see py)
  end
  if next(self.ovadopt or {})~=nil then  -- a12-82: nobody took them - stopped, unclean (see py)
    local own,why={},{}  -- a12-108: each one is said with the reason: twin / tunnel (see py)
    for _,e in ipairs(Mode.ovpn_members(model)) do for _,d in ipairs(PF.devs(e)) do own[d]=e.id end end
    for n in pairs(self.ovadopt) do
      if own[n]~=nil then why[n]={{'tunnel',own[n]},{'why','twin'}} else why[n]={{'why','tunnel'}} end
    end
    self:ovpn_orphans(now,why)
  end
  if next(self.ov)~=nil or next(seen)~=nil or #gone>0 then E.write_json(self:r('ovpn.json'),self:ovpn_view(),false) end  -- a13-137 O9: the last member gone is written too (see py)
  return out
end

-- a12-98: an ADOPTED member started by an older launch is restarted once, one at a time, under the account's pace (see py ovpn_refresh)
App.REFRESH_CARRIER_AFTER=600
App.REFRESH_RETRY=300  -- a12-98 (Nano core98 X1, see py)
function App:ovpn_refresh(now)
  local ref={}
  local busy=false
  for tid,gen in pairs(self.ovref or {}) do
    local t=self.ov[tid]
    if t~=nil and t.job~=nil and t.job.gen==gen then ref[tid]=gen;busy=true end
  end
  self.ovref=ref
  if busy then return nil end
  for _,t in pairs(self.ov) do if t.job~=nil then return nil end end
  local cands={}
  for tid,t in pairs(self.ov) do
    if type(t.stale)=='table' and #t.stale>0 and t.dev~=nil and (self.ovcheck[tid] or {}).verdict=='alive' then cands[#cands+1]=tid end
  end
  table.sort(cands,function(a,b)
    local ca,cb=self.ov[a].table~=nil,self.ov[b].table~=nil
    if ca~=cb then return not ca end
    return a<b
  end)
  local O=require('ov_ovpn')
  for _,tid in ipairs(cands) do
    local t=self.ov[tid]
    local carrier=t.table~=nil
    if t.stale_t==nil then t.stale_t=now end
    if not (carrier and now-t.stale_t<App.REFRESH_CARRIER_AFTER) and not (type(t.stale_retry)=='number' and now<t.stale_retry) then
      self:ovlogins_in(t,now);self:ovacct_in(tid,t,now)
      if O.may_login(t.st,now,t.cfg) then
        local dev0=t.dev
        local res=self:ov_step(tid,t,now,function() return t:restart(now,false) end) or {}
        if not res.wait then
          local flags=t.stale
          local done=res.pending==true or res.ok==true or t.dev==nil or t.dev~=dev0  -- Nano core98 X1 (see py)
          if done then t.stale,t.stale_retry=nil,nil else t.stale_retry=now+App.REFRESH_RETRY end
          if res.pending then self.ovref[tid]=res.gen end
          local fl={{'tunnel',tid},{'step',done and 'restart' or 'retry'},{'carrier',carrier},{'n',#flags},{'code',res.code},
            {'pending',res.pending==true}}
          if not done then fl[#fl+1]={'retry_in',App.REFRESH_RETRY} end
          self:say(C('OWN-OVPN-ARGV-STALE'),fl)
          return tid
        end
      end
    end
  end
  return nil
end

-- a12-111 lanespare: {OpenVPN member id: {s...}} the steps of its ovpn_self_retry, each capped by its ovpn_fail_hold (see py ovpn_retry)
function App:ovpn_retry()
  local O=require('ov_ovpn')
  local out={}
  for tid,t in pairs(self.ov) do
    local cap=O.fail_hold(t.cfg)
    local l={}
    for i,x in ipairs(O.cfg_now(t.cfg).self_retry) do l[i]=math.min(x,cap) end
    out[tid]=l
  end
  return out
end

function App:ovpn_next(now)
  local out={}
  for tid,t in pairs(self.ov) do
    self:ovlogins_in(t,now);self:ovacct_in(tid,t,now)
    -- a12-96 (review O1-02): a bad executor / one in its start back-off has nothing to try now (see py)
    out[tid]=App.ovpn_stuck(t,now)==nil and (PF.pick(t.entry,t.idx,t.st,now,t.cfg,epf(t))~=nil
      or (t.again~=nil and t.again_ok~=nil and t:again_ok(now)==true))  -- a12-98 X2: the same-host retry may start (see py)
  end
  return out
end
function App.ovpn_stuck(t,now)  -- a12-96 (review O1-02): 'bad' | 'backoff' | nil (see py _ovpn_stuck)
  if t.bad~=nil then return 'bad' end
  if type(t.errs)=='table' and type(t.errs[2])=='number' and now<t.errs[2] then return 'backoff' end
  return nil
end
-- a12-83 R82-06 (W1 for OpenVPN): every executor learns its member's current failure episode (ov_ctl walk_ep; see py ovpn_ep)
function App:ovpn_ep(st)
  local ep=PC.walk_eps(st)  -- a12-111 (d): + the reserve tier's episodes (see py)
  for tid,t in pairs(self.ov) do t.ep=type(ep[tid])=='number' and ep[tid] or nil end
end

-- a12-82: {OpenVPN member id: the country of the host its running process stands on ('' = unknown)} - for the held country (see py)
function App:ovpn_countries()
  local out={}
  for tid,t in pairs(self.ov or {}) do
    local srv=t.entry.servers or {}
    if t.dev~=nil and t.idx~=nil and srv[t.idx+1]~=nil then out[tid]=srv[t.idx+1].country or '' end
  end
  return out
end

function App:ovpn_wait(now)  -- Fable a1279 M4: {tid: {code, retry_at}} an UNTRIED host only waits for its time (see py)
  local out=self:ovpn_waits(now)
  return out
end
function App:ovpn_hosts_now()  -- a12-110 golden3 (decision 10, A-6): {OpenVPN member: the host its process stands on} (see py)
  local out={}
  for tid,t in pairs(self.ov) do
    local sv=type(t.idx)=='number' and (t.entry.servers or {})[t.idx+1] or nil
    if t.dev~=nil and type(sv)=='table' and type(sv.host)=='string' then out[tid]=sv.host end
  end
  return out
end
function App:ovpn_cap_facts()  -- a12-110 golden3 (decision 8): the cap facts only with the setting ovpn_walk_cap 1 (see py)
  if math.floor(tonumber(self.settings.ovpn_walk_cap) or 0)==1 then return self:ovpn_walk_cap() end
  return nil
end
function App:ovpn_walk_cap()  -- a12-95 (Fable A95-01): the safety cap of the pacing wait (see py)
  local O=require('ov_ovpn')
  local PF=require('ov_ovprof')
  local R=require('ov_ovrun')
  local out={}
  for tid,t in pairs(self.ov) do
    local hs,n={},0
    for _,s in ipairs(t.entry.servers or {}) do
      if type(s)=='table' and PF.host_ok(t.entry,s) and s.host~=nil and not hs[s.host] then hs[s.host]=true;n=n+1 end
    end
    if n>0 then
      local c=O.cfg_now(t.cfg)
      out[tid]=n*(math.max(c.login_gap,O.unclean_wait(t.cfg))+R.CONNECT_WAIT+O.session_wait(t.cfg))*2  -- a12-111 sessgap (see py)
    end
  end
  return out
end

function App:ovpn_waits(now)  -- a12-95: -> ovpn_wait, {tid: true} one of the waiting hosts is UNTRIED in the episode (see py)
  local PF=require('ov_ovprof')
  local OV=require('ov_ovpn')
  local R=require('ov_ovrun')
  local out,fresh={},{}
  for tid,t in pairs(self.ov) do
    local stuck=App.ovpn_stuck(t,now)  -- a12-96 (review O1-02, see py)
    local idx,why
    if stuck==nil and t.again~=nil and t.again_ok~=nil and t:again_ok(now)==true then stuck='again' end  -- a12-98 X2: no wait (see py)
    if stuck==nil then local i,_c,w=PF.pick(t.entry,t.idx,t.st,now,t.cfg,epf(t));idx,why=i,w end
    if stuck=='backoff' then out[tid]={C('OWN-OVPN-FATAL'),t.errs[2]} end
    local best,untried
    for _,w in ipairs((stuck==nil and idx==nil) and why or {}) do
      -- a12-82: the account's gap / unclean pause holds a tried host whose own hold is over too - a wait (see py)
      if type(w.at)=='number' and w.at>now then
        local fr=not OV.tried(t.st,t.entry.servers[w.idx+1].host,now,t.ep)
        if R.WAIT_CODES[w.code]~=nil or fr then
          -- a12-95 F95G-01: only a PACING wait of an untried host keeps the walk open (never the account pause, see py)
          if fr and (w.code==C('OWN-OVPN-LOGIN-GAP') or w.code==C('OWN-OVPN-UNCLEAN') or w.code==C('OWN-OVPN-LOGIN-PACE')
            or w.code==C('OWN-OVPN-GL-SESSION') or w.code==C('OWN-OVPN-SESSION-GAP')) then untried=true end  -- a12-97 C1 (see py PACE_CODES); a12-111 sessgap
          if best==nil or w.at<best.at or (w.at==best.at and w.idx<best.idx) then best=w end
        end
      end
    end
    if best~=nil then
      out[tid]={best.code,best.at}
      if untried then fresh[tid]=true end
    end
  end
  return out,fresh
end
-- a12-110 / a12-112: {OpenVPN member id: true | false} - a host of the executor's candidates is still untried in the member's failure
-- episode (ov_ovpn.tried with its episode); false = the walk of this episode is over: what the executor offers now is a LATER round.
-- a12-112 (twin drift found while fixing Fable stage 4 F1/F2/F4: the Python daemon gave this fact since -110, the Lua daemon did not - the
-- walk end of the continuous test, F1's stale-facts guard and F4 never acted on the router's own twin) - see py ovpn_untried
function App:ovpn_untried(now)
  local OV=require('ov_ovpn')
  local out={}
  for tid,t in pairs(self.ov) do
    local srv=t.entry.servers or {}
    local any=false
    for _,i in ipairs(PF.candidates(t.entry,t.idx,t.st,now,t.ep,t.probe)) do  -- a12-111 probewalk: + the probe's view
      if not OV.tried(t.st,srv[i+1].host,now,t.ep) then any=true;break end
    end
    out[tid]=any
  end
  return out
end
-- a12-111 probewalk: the probe's answers to every executor's walk + facts ovpn_pdead / ovpn_ahead for ov_ctl (see py ovpn_probe_in)
function App:ovpn_probe_in(facts,now)
  local op=facts.ovprobe
  local on=facts.ovprobe_on==true and type(op)=='table'
  local cal=type(facts.ovprobe_cal)=='table' and facts.ovprobe_cal or {}
  local fr=facts.ovprobe_fresh or self.settings.ovpn_probe_fresh  -- the producer's copy of the setting (see py)
  local sk,ah=nil,nil
  for tid,t in pairs(self.ov) do
    t.probe=on and PF.probe_view(t.entry,op,now,fr,cal[tid],t.ep) or nil  -- R2 M-1: + ep
    if on then
      local n=PF.probe_skipped(t.entry,t.idx,t.st,now,t.ep,t.probe)
      if n>0 then sk=sk or {};sk[tid]=n end
      local a=PF.probe_ahead(t.entry,t.idx,t.st,now,t.ep,op,fr)
      if #a>0 then ah=ah or {};ah[tid]=a end
    end
  end
  if sk then facts.ovpn_pdead=sk end
  if ah then facts.ovpn_ahead=ah end
end

-- a12-111 probeguard: {tid={host={ok,failed}}} - may a login to each host of the member start now, its last failure (see py ovpn_try)
function App:ovpn_try(now)
  local OV=require('ov_ovpn')
  local out={}
  for tid,t in pairs(self.ov) do
    local hs={}
    for _,s in ipairs(t.entry.servers or {}) do
      if type(s)=='table' and type(s.host)=='string' and not s.away and PF.host_ok(t.entry,s) and hs[s.host]==nil then
        local fa=OV.failed_at(t.st,s.host)
        hs[s.host]={ok=type(t.may_host)=='function' and t:may_host(s.host,now,true)==true,failed=type(fa)=='number' and fa or 0}  -- a test double: no
        if type(t.may_host)=='function' and (self.ovslot or {})[tid]==false then  -- walkfix R1: 'carry' (see py)
          hs[s.host].carry=t:may_host(s.host,now,true,false)==true
        end
      end
    end
    out[tid]=hs
  end
  return out
end

function App:ovpn_view()
  local out={}
  for tid,t in pairs(self.ov) do
    local c=self.ovcheck[tid] or {}
    local held=type(t.st)=='table' and type(t.st.held)=='table' and t.st.held or {}
    local h={}
    for k2,v in pairs(held) do h[k2]=v end
    out[tid]={dev=t.dev or json.null,verdict=c.verdict or json.null,code=c.code or json.null,connecting=t.job~=nil,
      host=t.idx and t.entry.servers[t.idx+1] and t.entry.servers[t.idx+1].host or json.null,held=h}
    -- a12-81: which server row it is (and the one being connected), the failed hosts - for the page (see py)
    local function row(i) local s=i~=nil and t.entry.servers[i+1] or nil;return s and {s.host,s.port,s.proto} or nil end
    out[tid].now=row(t.idx)
    if t.job~=nil then out[tid].next=row(t.job.idx) end
    local soft=type(t.st)=='table' and type(t.st.soft)=='table' and t.st.soft or {}
    if next(soft)~=nil then local s2={};for k2,v in pairs(soft) do s2[k2]=v end;out[tid].soft=s2 end
  end
  return out
end

-- a12-111 onesession (owner 01.12): the OpenVPN sessions per account (rc4 owner 02.12: NordVPN 2), module-wide (see py ovpn_slots .. ovpn_held)
App.OVCLAIM_TTL=300  -- a13-153: its own name (the module claim's CLAIM_TTL=30 below replaced it)

function App:ovpn_slots(model,now)
  local O_=require('ov_ovpn')
  local ents={}
  for _,e in ipairs(Mode.ovpn_members(model)) do ents[e.id]=e end
  local rank,chans={},{}
  for _,c in ipairs(model.channels or {}) do
    local pair=c.role=='pair'
    for _,tid in ipairs(c.members or {}) do
      if ents[tid]~=nil then
        local cl=self.ovclaim[tid]
        local claim=type(cl)=='table' and cl[2]==c.id and now-cl[1]>=0 and now-cl[1]<App.OVCLAIM_TTL
        local fl=self.ovfails or {}
        if claim and c.active~=tid and fl[c.active]~=nil and (tonumber(fl[c.active]) or 0)==0 then  -- walkfix R1 (see py)
          claim=false
          self.ovclaim[tid]=nil
        end
        local r
        if c.active==tid or claim then r=pair and O_.RANK_PAIR or O_.RANK_LANE else r=pair and O_.RANK_PAIR_SPARE or O_.RANK_LANE_SPARE end
        rank[tid]=math.min(rank[tid] or 9,r)
        if c.active==tid or claim then chans[tid]=chans[tid] or {};chans[tid][#chans[tid]+1]=c.id end
      end
    end
  end
  local keep={}
  for k,v in pairs(self.ovclaim) do if rank[k]~=nil and type(v)=='table' and now-v[1]>=0 and now-v[1]<App.OVCLAIM_TTL then keep[k]=v end end
  self.ovclaim=keep
  local ids={}
  for tid in pairs(rank) do ids[#ids+1]=tid end
  table.sort(ids)
  local rows={}
  for _,tid in ipairs(ids) do
    local sec=type(self.ctx.secrets)=='table' and self.ctx.secrets['ovpn:'..tid] or nil
    local n=O_.account_sessions(ents[tid],type(sec)=='table' and sec.ca or nil,self.settings.ovpn)  -- configurable (see py)
    local t=self.ov[tid]
    rows[#rows+1]={tid=tid,key=self:ovacct_key(tid),max=n,rank=rank[tid],holds=t~=nil and (t.dev~=nil or t.job~=nil)}
  end
  self.ovslot=O_.session_plan(rows)
  self.ovrank=rank
  self:ovpn_need(rows,chans)
  return self.ovslot
end
function App:ovpn_need(rows,chans)  -- a12-111 onesession (owner 01.12 ~12:45, multi-lane): N needed vs M allowed per account (see py)
  local need,allow,wait,tids,keys={},{},{},{},{}
  for _,r in ipairs(rows) do
    local k=r.key
    if tids[k]==nil then tids[k]={};keys[#keys+1]=k end
    tids[k][#tids[k]+1]=r.tid
    allow[k]=math.max(allow[k] or 0,type(r.max)=='number' and r.max or 0)
    need[k]=(need[k] or 0)+#(chans[r.tid] or {})
    if self.ovslot[r.tid]==false then
      wait[k]=wait[k] or {}
      for _,c in ipairs(chans[r.tid] or {}) do wait[k][#wait[k]+1]=c end
    end
  end
  table.sort(keys)
  local said=self.ovneed_said or {}
  local out,said2={},{}
  for _,k in ipairs(keys) do
    local seen,w={},{}
    for _,c in ipairs(wait[k] or {}) do if not seen[c] then seen[c]=true;w[#w+1]=c end end
    table.sort(w)
    for _,tid in ipairs(tids[k]) do out[tid]={need=need[k] or 0,allowed=allow[k] or 0,wait=w} end
    local sig=nil
    if (need[k] or 0)>(allow[k] or 0) then sig=string.format('%d|%d|%s',need[k],allow[k],table.concat(w,',')) end
    if sig~=nil and said[k]~=sig then
      local ts={}
      for i,x in ipairs(tids[k]) do ts[i]=x end
      table.sort(ts)
      self:say(C('OWN-OVPN-SESSIONS-NEED'),{{'need',need[k]},{'allowed',allow[k]},{'lines',#w>0 and table.concat(w,',') or '-'},
        {'tunnels',table.concat(ts,',')},{'reason',string.format('need%d-allowed%d',need[k],allow[k])}})
    end
    said2[k]=sig
  end
  self.ovneed_said=said2
  local enc=json and json.encode or nil
  local a=enc and enc(out) or nil
  if a==nil or a~=self.ovneed_enc then
    self.ovneed_enc=a
    pcall(function() E.write_json(self:r('ovpn-need.json'),out,false) end)
  end
end
-- Fable stage 6 B-1 (blocker): a spare without the account's session and without a fresh probe verdict is judged NOT alive at once
-- with the probe off, else after 2 x ovpn_probe_every s - never left out of the controller's tick for good (see py ovpn_unjudged)
function App:ovpn_unjudged(tid,now)
  self.ovnull=self.ovnull or {}
  if self.ovnull[tid]==nil then self.ovnull[tid]=now end
  local s=self.settings or {}
  if s.ovpn_probe==0 then return true end
  local every=s.ovpn_probe_every
  if type(every)~='number' or every<=0 or every~=math.floor(every) then every=60 end
  return now-self.ovnull[tid]>=2*every
end

function App:ovpn_release(model,now)
  local ids={}
  for tid in pairs(self.ovslot) do ids[#ids+1]=tid end
  table.sort(ids)
  for _,tid in ipairs(ids) do
    local t=self.ov[tid]
    if self.ovslot[tid]==false and t~=nil and (t.dev~=nil or t.job~=nil) then
      self:ovdown(t,now)  -- Fable stage 6 M-2: the release is a close too (see py)
      self.ovjob[tid]=nil
      self.ovcheck[tid]={dev=nil,verdict='held',code=C('OWN-OVPN-ACCT-SESSIONS'),connecting=false}
      self:say(C('OWN-OVPN-ACCT-SESSIONS'),{{'tunnel',tid},{'step','release'},{'rank',self.ovrank[tid]}})
    end
  end
end
function App.tier_fails(st,model)  -- the main tier's misses; the pair's carrier on the reserve = its own (a13-155 Codex 155 r3 #2, r4 #2, see py)
  st=type(st)=='table' and st or {}
  local out={}
  for k,v in pairs(type(st.fails)=='table' and st.fails or {}) do out[k]=v end
  local rst=type(st.prov)=='table' and st.prov.rst or nil
  local rf=type(rst)=='table' and type(rst.fails)=='table' and rst.fails or {}
  for _,c in ipairs(type(model)=='table' and model.channels or {}) do
    if c.role=='pair' and c.active~=nil then
      local own=false
      for _,x in ipairs(c.members or {}) do if x==c.active then own=true end end
      if not own then out[c.active]=rf[c.active] end
    end
  end
  return out
end
function App:ovpn_claim(tid,st,cfg,model,now,dry)
  local need=(type(cfg)=='table' and type(cfg.fails_needed)=='number') and cfg.fails_needed or 2
  local fails=(type(st)=='table' and type(st.fails)=='table') and st.fails or {}
  local pv=(type(st)=='table' and type(st.prov)=='table') and st.prov or {}
  for _,c in ipairs((type(model)=='table' and model.channels) or {}) do
    local a,has,own,fl=c.active,false,false,fails
    for _,x in ipairs(c.members or {}) do
      if x==tid then has=true end
      if x==a then own=true end
    end
    if not own and c.role=='pair' then  -- a13-155 (Codex 155-01): on the reserve its own misses count (see py)
      fl=(type(pv.rst)=='table' and type(pv.rst.fails)=='table') and pv.rst.fails or {}
    end
    if has and a~=tid and a~=nil and (tonumber(fl[a]) or 0)>=need then
      if dry~=true then self.ovclaim[tid]={now,c.id} end
      return true
    end
  end
  return false
end
App.HELD_VOID=900  -- walkfix (Fable 7 #3, see py)
function App:ovpn_held(tid,e,now)
  local fx=type(self.ovprobe_seen)=='table' and self.ovprobe_seen or {}
  local fresh=type(self.settings.ovpn_probe_fresh)=='number' and self.settings.ovpn_probe_fresh or 600
  -- walkfix (Fable stage 7 #3): the account's login pause / a real login refused on the host within HELD_VOID s voids the answer (see py)
  local t=(self.ov or {})[tid]
  local tst=t~=nil and type(t.st)=='table' and t.st or {}
  local acct=type(tst.account)=='table' and tst.account or {}
  if type(acct['until'])=='number' and now<acct['until'] then return false end
  local OV=require('ov_ovpn')
  local any,alive=false,false
  for _,s in ipairs(e.servers or {}) do
    local x=type(s)=='table' and PF.host_ok(e,s) and fx[s.host] or nil
    local v=nil
    if type(x)=='table' then v=PF.probe_alive(s,x,now,fresh) end  -- a13-137 C10: one reader of the probe (see py)
    if v~=nil then
      any=true
      local fa=OV.failed_at(tst,s.host)
      local void=type(fa)=='number' and fa~=0 and now-fa>=0 and now-fa<App.HELD_VOID
      if v and not void then alive=true end
    end
  end
  if alive then return true end
  if any then return false end
  return nil
end
function App:ovpn_acct_ids()  -- {profile: 'a<N>'} (see py)
  local sec=type(self.ctx.secrets)=='table' and self.ctx.secrets or {}
  local ks={}
  for k in pairs(sec) do if string.sub(k,1,5)=='ovpn:' and type(sec[k])=='table' then ks[#ks+1]=k end end
  table.sort(ks)
  local keys,n,out={},0,{}
  for _,k in ipairs(ks) do
    local u=self:ovacct_key(string.sub(k,6))
    if keys[u]==nil then n=n+1;keys[u]='a'..string.format('%d',n) end
    out[string.sub(k,6)]=keys[u]
  end
  return out
end

function App:ovpn_action(act,st,now,cfg,model)
  -- both kinds = the executor's next allowed server (see py/ov_main.App.ovpn_action)
  local t=self.ov[act.tunnel]
  -- (23.11: a 'server' action = the next host; a 'restart' action = the current host again, ov_ovrun Tunnel:restart)
  local res=nil
  if t then
    self:ovpn_ep(st)  -- a12-83 R82-06: the episode decide() / decide_lanes() just opened counts for this very change (see py)
    local m0=type(model)=='table' and model or self.ovmodel
    if type(m0)=='table' and self:ovpn_claim(act.tunnel,st,cfg,m0,now) then  -- a12-111 onesession: it must carry - its place (see py)
      self:ovpn_slots(m0,now)
      self:ovpn_release(m0,now)
    end
    res=self:ov_step(act.tunnel,t,now,function()  -- F79-5 (see py): a controller rotation is a login of the account too
      if act.leave==true then return t:switch(now,false,false) end  -- a12-81: the owner took the host away - it did not fail
      if act['do']=='server' and type(act.owner_pick_id)=='string' and type(act.probe)=='table' then return t:switch_owner(act.owner_pick_id,act.probe,now) end
      if act['do']=='server' then return t:switch(now,false,nil,type(act.probe)=='table' and act.probe or nil) end  -- a12-111 probeguard
      return t:restart(now,false)
    end)
  end
  local a2={}
  for k2,v in pairs(act) do a2[k2]=v end
  a2['do']='restart';a2.server=nil  -- the executor chose the host
  a2.rotate=act['do']=='server'  -- a rotation keeps the restart clock
  if act.owner_pick_id~=nil and not (res~=nil and (res.pending or res.ok)) then
    self:say(res and res.code or C('OWN-OVPN-NO-CANDIDATE'),{{'tunnel',act.tunnel},{'server',act.owner_pick_id},{'why','owner-pick-not-started'},{'retry_at',res and res.retry_at or nil}})
  end
  if not (res~=nil and res.wait) then self.ovwait[act.tunnel]=nil end  -- a12-96: an attempt (or no executor) ends the wait that was said (see py)
  if res~=nil and res.pending then  -- stage B part 2: asynchronous (see py ovpn_action)
    if self.ovnone then self.ovnone[act.tunnel]=nil end  -- a13-142 F3: a login was started (see py)
    self.ovjob[act.tunnel]=res.gen
    st=PC.start_pending_tier(st,a2,now,cfg)
    local f={{'tunnel',act.tunnel},{'live','pending'},{'ovpn',true},{'async',true},{'gen',res.gen}}
    if act.spare_fix then f[#f+1]={'spare',true} end  -- a12-111 lanespare (see py)
    self:say(act.code,f)
    return st
  end
  local ok=res~=nil and res.ok==true
  if ok then self.ovcheck[act.tunnel]={dev=t.dev,verdict='alive',code=res.code} end  -- see py ovpn_action
  if not ok and res~=nil and res.wait then  -- a12-82: nothing was attempted - no attempt for ov_ctl either (see py)
    local key=tostring(act.code)..'|'..tostring(res.code)..'|'..tostring(res.retry_at)  -- a12-96: said once per wait (see py)
    if self.ovnone then self.ovnone[act.tunnel]=nil end  -- a13-143 (review): a wait ends the F3 run (see py)
    if self.ovwait[act.tunnel]~=key then
      self.ovwait[act.tunnel]=key
      self:say(act.code,{{'tunnel',act.tunnel},{'live','wait'},{'ovpn',true},{'code',res.code},{'retry_at',res.retry_at}})
    else
      self.ovquiet=true  -- a13-143 C: nothing new was done or said (see py)
    end
    return st
  end
  if not ok and res~=nil and res.wan_down then ok=nil  -- a12-82: no WAN - nothing was started, nobody failed
  elseif not ok and self:wan_up()==false then ok=nil end  -- owner decision 21.11 #11
  st=PC.after_tier(st,a2,ok,now,cfg,model)  -- a12-88: model scopes the account check
  self.ovnone=self.ovnone or {}
  if ok==false and res~=nil and res.code==C('OWN-OVPN-NO-CANDIDATE') and res.gen==nil then  -- a13-142 F3: no login made (see py)
    local key=tostring(act.code)..'|'..tostring(res.code)
    if self.ovnone[act.tunnel]==key then self.ovquiet=true; return st end  -- a13-143 C (see py)
    self.ovnone[act.tunnel]=key
  else
    self.ovnone[act.tunnel]=nil
  end
  local f={{'tunnel',act.tunnel},{'live',ok},{'ovpn',true},{'code',res and res.code or nil}}
  if act.spare_fix then f[#f+1]={'spare',true} end  -- a12-111 lanespare (see py)
  self:say(act.code,f)
  return st
end

-- stage B part 2: the executor jobs vs ov_ctl's pending actions, before decide() (see py ovpn_settle)
function App:ovpn_settle(st,now,cfg,model)
  local ids={}
  for tid in pairs(self.ovjob) do ids[#ids+1]=tid end
  table.sort(ids)
  for _,tid in ipairs(ids) do
    local t=self.ov[tid]
    if t~=nil and t.job~=nil and t.job.gen==self.ovjob[tid] then st=PC.hold_pending_tier(st,tid,now,cfg,PC.tier_of(model,tid)) end  -- a12-111 (d)
  end
  ids={}
  for tid in pairs(self.ovfin) do ids[#ids+1]=tid end
  table.sort(ids)
  for _,tid in ipairs(ids) do
    local r=self.ovfin[tid]
    self.ovfin[tid]=nil
    if self.ovjob[tid]~=nil and self.ovjob[tid]==r.gen then
      self.ovjob[tid]=nil
      local ok=r.ok==true
      if not ok and (r.wait or r.wan_down) then ok=nil  -- a12-82: a wait of the account / no WAN - nobody failed
      elseif not ok and self:wan_up()==false then ok=nil end  -- owner decision 21.11 #11
      local rs
      if PC.tier_of(model,tid)=='reserve' then st,rs=PC.resolve_pending_tier(st,tid,ok,now,cfg,'reserve')  -- a12-111 (d)
      else st,rs=Ctl.resolve_pending(st,tid,ok,now,cfg,model) end  -- a12-88
      if rs~=nil and ok~=nil then
        self:say(ok and C('OWN-ASYNC-OK') or C('OWN-ASYNC-FAIL'),
          {{'tunnel',tid},{'do',rs['do']},{'ovpn',true},{'code',r.code},{'gen',r.gen}})
      end
    end
  end
  return st
end

-- a12-103 (stand -102 trans102 S1): <conf>/ovpn-live.json {boot, hosts} = the hosts of our OpenVPN processes; a daemon of another boot that
-- finds hosts there = our sessions were interrupted - st.linger for every member (see py linger_boot / ovlive_write)
App.LIVE_FILE='ovpn-live.json'
App.LINGER_FILE='ovpn-linger.json'
function App:linger_boot()
  local boot=self.ctx:boot_id()
  local live=E.read_json(self:p(App.LIVE_FILE))
  if type(live)=='table' and live.boot~=boot then
    local n=0
    for _,h in ipairs(type(live.hosts)=='table' and live.hosts or {}) do if type(h)=='string' and h~='' then n=n+1 end end
    if n>0 then
      self.linger={at=self.ctx:clock(),used=false}
      pcall(E.write_json,self:r(App.LINGER_FILE),self.linger,false)
    end
    pcall(E.write_json,self:p(App.LIVE_FILE),{boot=boot,hosts=json.empty_array or {}},true)
    self.ovlive={}
  else
    self.linger=require('ov_ovpn').linger_norm(E.read_json(self:r(App.LINGER_FILE)))
  end
  return self.linger
end
function App:ovlive_write(hosts)
  if hosts==nil then
    local set={}
    for _,t in pairs(self.ov or {}) do
      for d in pairs(t.procs or {}) do local h=(t.hosts or {})[d];if type(h)=='string' and h~='' then set[h]=true end end
    end
    hosts={}
    for h in pairs(set) do hosts[#hosts+1]=h end
    table.sort(hosts)
  end
  if self.ovlive~=nil and deep_eq(hosts,self.ovlive) then return false end
  if not pcall(E.write_json,self:p(App.LIVE_FILE),{boot=self.ctx:boot_id(),hosts=hosts},true) then return false end
  self.ovlive=hosts
  return true
end

function App:ovpn_down(force)
  local ids={}
  for tid in pairs(self.ov) do ids[#ids+1]=tid end
  table.sort(ids)
  local okc,now=pcall(function() return self.ctx:clock() end)  -- a12-111 sessgap: the exits of the stopped processes (see py)
  if not okc or type(now)~='number' then now=nil end
  for _,tid in ipairs(ids) do self:ovdown(self.ov[tid],now);self.ov[tid]=nil end
  self.ovcheck={}
  self.ovjob,self.ovfin,self.ovref={},{},{}  -- a12-98: + the refresh jobs
  self.ovadopt={}
  self:ovpn_sweep(force)
  if self.daemon or force then self:ovlive_write({}) end  -- a12-103: our sessions ended cleanly (see py)
end

-- a12-82: the processes kept for adoption that no member took are stopped - an unclean end of the account (see py ovpn_orphans)
function App:ovpn_orphans(now,why)
  local only,names={},{}
  for name in pairs(self.ovadopt or {}) do only[name]=true;names[#names+1]=name end
  self.ovadopt={}
  table.sort(names)
  for _,n in ipairs(names) do  -- a12-108: every one is said first - never stopped silently (see py)
    local l={{'dev',n}}
    for _,x in ipairs((why or {})[n] or {{'why','mode'}}) do l[#l+1]=x end
    self:say(C('OWN-OVPN-ADOPT-REFUSED'),l)
  end
  local pids=require('ov_ovrun').sweep(self:r('ovpn'),nil,nil,only)
  if #pids>0 then
    local l={}
    for _,p in ipairs(pids) do l[#l+1]=tostring(p) end
    self:say(C('OWN-OVPN-ORPHAN'),{{'pids',table.concat(l,',')}})
    self:ovpn_unclean(now,'orphan')
  end
end

-- a12-82: an unclean end that belongs to no member: the account's anchor moves (see py ovpn_unclean)
function App:ovpn_unclean(now,why)
  local O=require('ov_ovpn')
  local t={st={}}
  self:ovlogins_in(t,now)
  t.st=O.session_end(O.unclean_end(t.st,now),now)  -- a12-111 sessgap: the orphans exited too (see py)
  self:ovlogins_out(t,now)
  local c={}
  for k,v in pairs(self.settings.ovpn or {}) do c[k]=v end
  c.stops=self.settings.stops
  local up=O.unclean_wait(c)
  if up>0 then self:say(C('OWN-OVPN-UNCLEAN'),{{'why',why},{'retry_in',up}}) end
end

local function read_all(path)
  local f=io.open(path,'rb')
  if not f then return nil end
  local s=f:read('*a');f:close()
  return s
end
local function self_pid() return tonumber((read_all('/proc/self/stat') or ''):match('^(%d+)')) end

-- Nano 404c3e26 X3: the pid of ANOTHER live module daemon (see py other_daemon) or nil
function App:other_daemon()
  local pid=tonumber((read_all(self:r('daemon.pid')) or ''):match('(%d+)'))
  if not pid then return nil end
  local cmd=read_all('/proc/'..pid..'/cmdline') or ''
  if pid~=self_pid() and cmd:find('ov_main',1,true) then return pid end
  return nil
end

-- Nano 5199b7f6 X1: openvpn processes of an earlier run are stopped by their pid files (see py ovpn_sweep);
-- Nano 404c3e26 X3: never while another daemon lives
function App:ovpn_sweep(force,adopt)
  local d=self:r('ovpn')
  -- a12-73 stand (25.11 04:30): force = the return to GL from the RPC process: the daemon's processes go too (see py)
  if not os.rename(d,d) or (self:other_daemon() and not force) then return {} end  -- no run directory: nothing to sweep, the executor is not loaded
  -- a12-82 (owner rule 3, A81-13): at the daemon start the live processes of the earlier run are kept for adoption (see py)
  local R=require('ov_ovrun')
  self.ovadopt=adopt and R.live_runs(d) or {}
  local keep={}
  for name in pairs(self.ovadopt) do keep[name]=true end
  local pids=R.sweep(d,nil,keep)
  if #pids>0 then
    local l={}
    for _,p in ipairs(pids) do l[#l+1]=tostring(p) end
    self:say(C('OWN-OVPN-ORPHAN'),{{'pids',table.concat(l,',')}})
    if adopt then self:ovpn_unclean(self.ctx:clock(),'orphan') end
  end
  return pids
end

-- Ф3 lanes (see py/ov_main.App.lanes_read / lanes_cfg / lanes_sync / lane_resolver_conf) -----------------------------------
local function djb2(text)  -- change detection of a list file (not security): 32-bit djb2 + length
  local h=5381
  for i=1,#text do h=(h*33+string.byte(text,i))%4294967296 end
  -- a12-73 lab gl411: the firmware Lua (LNUM int32) raises on %x / %d of a number >= 2^31 - two 16-bit halves each
  local function hex8(n) return string.format('%04x%04x',math.floor(n/65536),n%65536) end
  return hex8(#text%4294967296)..hex8(h)
end

function App:lanes_read(model)
  self._lhash=self._lhash or {}
  local out={}
  for _,c in ipairs(model.channels or {}) do
    if c.role=='lane' then
      local name,path=c.targets.set,c.targets.list
      local text,err
      local from_gl=false
      local gl=c.targets.gl_list
      if type(gl)=='string' and gl~=path and self.settings.gl_lists~='copy' then  -- gl_lists copy: never a read of GL
        -- -73 indep: GL's list while GL has one (the copy kept current), else the module's copy (see py lanes_read)
        local f=io.open(gl,'rb')
        if f then
          local t=f:read(256*1024) or ''
          f:close()
          if I.list_key(t)~=nil then
            text=t;from_gl=true
            if not self.status_only and self:read_own(path)~=t then pcall(self.write_text,self,path,t) end
          end
        end
      end
      if text==nil and path then
        local f=io.open(path,'rb')
        if f then text=f:read(256*1024) or '';f:close() else err='unreadable' end
      end
      -- -81: the owner's own list wins; an unreadable one is reported, the lane goes on with GL's list / the copy (see py)
      local base,source=text,from_gl and 'gl' or 'copy'
      local own,state=self:lane_own(name,c.targets)
      if state=='ok' then text=own;path=self:lane_own_path(name);err=nil;source='own'
      elseif state=='bad' then path=self:lane_own_path(name);err='own-unreadable';source='bad'
      elseif state=='foreign' then source='foreign' end  -- saved for another GL rule: never applied (VPN-OWN-190), the file is kept
      local x=Lanes.parse_list(text)
      x.saved=state=='foreign' and own or nil
      local cache=self._lhash[name]
      local h
      if cache and cache[1]==(text or '') then h=cache[2] else h=djb2(text or '');self._lhash[name]={text or '',h} end
      x.path=path;x.error=err;x.text_hash=h;x.source=source;x.text=text;x.base=base
      out[name]=x
    end
  end
  return out
end

-- -81: the owner's own address list of a lane (see py lane_own / lane_view / cmd_lane_put)
local function set_ok(s) return type(s)=='string' and #s<=31 and string.find(s,'^[A-Za-z0-9_]+$')~=nil end
function App:lane_own_path(name) return self.conf..'/'..I.LIST_DIR..'/'..name..'.own' end
function App:lane_own(name,targets,path)
  if not set_ok(name) then return nil,'absent' end
  local f,_,errno=io.open(path or self:lane_own_path(name),'rb')
  if not f then
    if errno==2 or errno==20 then return nil,'absent' end  -- ENOENT / ENOTDIR
    return nil,'bad'
  end
  local raw,rerr=f:read(Lanes.LIST_TEXT_MAX+201)
  f:close()
  if rerr or raw==nil then return nil,'bad' end
  if #raw>Lanes.LIST_TEXT_MAX+200 or string.find(raw,'[\128-\255]') then return nil,'bad' end
  local x=Lanes.parse_list(raw)
  if #x.nets==0 and #x.domains==0 then return nil,'bad' end
  local id=string.match(raw,'^# lane%-id: ([!-~]+)\n')
  if id and #id>120 then id=nil end
  local gid=type(targets)=='table' and targets.gl_id or nil
  if id=='-' and type(gid)=='string' then
    -- a12-81 review: saved while the lane's GL rule was not known ('-'): bound to the first known id (see py)
    raw='# lane-id: '..gid..'\n'..string.sub(raw,(string.find(raw,'\n',1,true))+1)
    if path==nil and not self.status_only then pcall(self.write_text,self,self:lane_own_path(name),raw) end
    return raw,'ok'
  end
  return raw,(id and (gid==nil or gid==id)) and 'ok' or 'foreign'
end
function App:lane_own_files()
  local out={}
  for _,n in ipairs(E.ro_listdir(self.conf..'/'..I.LIST_DIR)) do  -- a12-107 (critic M-3): the RAM shadow too
    local s=string.match(n,'^([A-Za-z0-9_]+)%.own$')
    if s and #s<=31 then out[#out+1]=s end
  end
  table.sort(out)
  return out
end

function App:lane_view(name)
  if not set_ok(name) then return nil end
  local chan
  for _,c in ipairs((self:model() or {}).channels or {}) do
    if c.role=='lane' and type(c.targets)=='table' and c.targets.set==name then chan=c;break end
  end
  if not chan then return nil end
  local was=self.status_only
  self.status_only=true
  local ok,res=pcall(self.lanes_read,self,{channels={chan}})
  self.status_only=was
  if not ok then error(res,0) end
  local x=res[name]
  local r,b=Lanes.check_list(x.text),Lanes.check_list(x.base)
  local prev=x.saved
  if prev==nil then prev=(self:lane_own(name,{},self:lane_own_path(name)..'.prev')) end
  return {set=name,targets=chan.targets,prev_items=Lanes.check_list(prev).items,source=x.source,rev=Lanes.list_rev(x.source,r.items),items=r.items,domains=r.domains,nets=r.nets,bad_n=r.bad_n,
    gl_items=b.items,max_domains=Lanes.MAX_DOMAINS,max_nets=Lanes.MAX_NETS,max_text=Lanes.LIST_TEXT_MAX}
end

function App:cmd_lane_put(name,rev,text)
  local function no(why,r)
    return self:say(C('OWN-LANE-LIST-REFUSED'),{{'lane',why~='lane' and name or '-'},{'why',why},{'bad',r and r.bad_n or 0}}),why,r
  end
  local refused=self:owner_write_refused('lane-list')  -- a12-107 (Nano integ107 X1)
  if refused then return refused,'flash-ro',nil end
  local v=self:lane_view(name)
  if v==nil then return no('lane') end
  if type(text)~='string' or #text>Lanes.LIST_TEXT_MAX then return no('size') end
  local r=Lanes.check_list(text)
  if r.bad_n>0 then return no('form',r) end
  if #r.items==0 then return no('empty',r) end
  local out=table.concat(r.items,'\n')..'\n'
  if #out>Lanes.LIST_TEXT_MAX then return no('size',r) end
  if v.source=='bad' then return no('unreadable',r) end
  local f={{'how','edit'},{'lane',name},{'domains',r.domains},{'nets',r.nets},{'lists',1}}
  if v.source=='own' and table.concat(v.items,'\n')==table.concat(r.items,'\n') then
    f[#f+1]={'changed',0}
    return self:say(C('OWN-STORE-SAVED'),f),nil,r
  end
  if rev~=v.rev then return no('revision',r) end
  local path=self:lane_own_path(name)
  local gid=v.targets.gl_id
  if gid==nil then  -- a model imported before -81: the rule GL has now
    local rc,rp=self.ctx:run({'uci','-q','show','route_policy'})
    gid=I.lane_gl_id(rc==0 and rp or '',name,v.targets.gl_list or v.targets.list)
  end
  local okp=true
  if v.source=='foreign' then okp=os.rename(path,path..'.prev') end  -- the list of the other rule stays recoverable
  if not okp or not pcall(self.write_text,self,path,'# lane-id: '..(gid or '-')..'\n'..out) then
    os.remove(path..'.pending')
    return no('write',r)
  end
  local lost=self:owner_write_lost('lane-list',function()
    local x=self:lane_view(name)
    return x~=nil and table.concat(x.items,'\n')==table.concat(r.items,'\n')
  end)
  if lost then return lost,'flash-ro',nil end
  return self:say(C('OWN-STORE-SAVED'),f),nil,r
end

function App:cmd_lane_gl(name,rev)  -- «Вернуться к списку GL» (see py)
  local function no(why) return self:say(C('OWN-LANE-LIST-REFUSED'),{{'lane',why~='lane' and name or '-'},{'why',why},{'bad',0}}),why,nil end
  local refused=self:owner_write_refused('lane-list')  -- a12-107 (Nano integ107 X1)
  if refused then return refused,'flash-ro',nil end
  local v=self:lane_view(name)
  if v==nil then return no('lane') end
  local f={{'how','gl-list'},{'lane',name},{'lists',1}}
  if v.source=='gl' or v.source=='copy' then
    f[#f+1]={'changed',0}
    return self:say(C('OWN-STORE-SAVED'),f),nil,nil
  end
  if rev~=v.rev then return no('revision') end
  if #v.gl_items==0 then return no('nogl') end
  local path=self:lane_own_path(name)
  if not os.rename(path,path..'.prev') then return no('write') end
  return self:say(C('OWN-STORE-SAVED'),f),nil,nil
end

function App:lanes_cfg(model)
  local d={probe_targets=self.settings.probe_targets,dns_servers=self.settings.dns_servers,
    return_after=self.settings.lane_return_after}
  local out={}
  local lanes={}
  for k,x in pairs(type(self.settings.lanes)=='table' and self.settings.lanes or {}) do
    if type(x)=='table' then local y={};for a,b in pairs(x) do y[a]=b end;lanes[k]=y end
  end
  for name,ch in pairs(self.lane_chars) do  -- owner 23.11: the character of a lane is the product setting lanes_character
    lanes[name]=lanes[name] or {};lanes[name].character=ch
  end
  for _,c in ipairs(model.channels or {}) do  -- a product lane that is not listed is normal (the product default)
    local n=type(c.targets)=='table' and c.targets.set or nil
    if self.prod.lane_chars~=nil and c.role=='lane' and type(n)=='string' and string.match(n,'^dst_net%d+$') and self.lane_chars[n]==nil then
      lanes[n]=lanes[n] or {};lanes[n].character='normal'
    end
  end
  for _,c in ipairs(model.channels or {}) do  -- a12-81: what the owner chose on the page wins over settings.json
    local n=type(c.targets)=='table' and c.targets.set or nil
    if c.role=='lane' and type(n)=='string' then
      local on=Mo.lane_fallback(c).on
      if type(on)=='boolean' then lanes[n]=lanes[n] or {};lanes[n].other_country=on end
      if type(c.other_protocol)=='boolean' then lanes[n]=lanes[n] or {};lanes[n].other_protocol=c.other_protocol end
    end
  end
  for _,c in ipairs(model.channels or {}) do
    if c.role=='lane' then out[c.targets.set]=Lanes.lane_cfg(lanes,c.targets.set,d) end
  end
  return out
end

function App:lanes_sync(model,force)
  model=Mo.effective(model)  -- a12-81
  local lanes=self:lanes_read(model)
  local mem=E.read_json(self:r('lanefill.json'))
  mem=type(mem)=='table' and mem or {}
  local now=self.ctx:clock()
  local changed=false
  local names={};for n in pairs(lanes) do names[#names+1]=n end;table.sort(names)
  for _,name in ipairs(names) do
    local x=lanes[name]
    local m=type(mem[name])=='table' and mem[name] or {}
    if (x.error or x.refused_n>0) and m.bad~=x.text_hash then
      local sample={};for i=1,math.min(3,#x.refused) do sample[i]=x.refused[i] end
      self:say(C('OWN-LANE-LIST-BAD'),{{'lane',name},{'path',x.path},{'error',x.error},{'refused',x.refused_n},
        {'sample',table.concat(sample,',')}})
      m.bad=x.text_hash
      changed=true
    end
    if (x.source=='foreign')~=(m.foreign==true) then  -- -81: said once, until it is settled (see py)
      m.foreign=x.source=='foreign'
      changed=true
      if m.foreign then self:say(C('OWN-LANE-LIST-FOREIGN'),{{'lane',name},{'follows','gl'}}) end
    end
    local stale=type(m.t)~='number' or now-m.t>=self.settings.lane_refill or now<m.t
    if force or m.hash~=x.text_hash or stale then
      local t_f=self.ctx:clock()
      local rc,_,err=self.ctx:run({'nft','-f','/dev/stdin'},Lanes.nets_fill_text(name,x.nets))
      self:ptrace(string.format('lanefill %s rc=%d ms=%d nets=%d',name,rc,math.floor((self.ctx:clock()-t_f)*1000),#x.nets))  -- a12-107 probe
      if rc==0 then
        if m.hash~=x.text_hash or force then
          self:say(C('OWN-LANE-FILL'),{{'lane',name},{'nets',#x.nets},{'domains',#x.domains},{'refused',x.refused_n}})
        end
        m.hash=x.text_hash;m.t=now
      else
        self:say(C('OWN-STEP-FAILED'),{{'cmd','nft lane fill'},{'lane',name},{'err',string.sub(err or '',1,80)}})
        m.hash=nil
      end
      changed=true
    end
    mem[name]=m
  end
  if changed then E.write_json(self:r('lanefill.json'),mem,false) end
  return lanes
end

function App:lane_resolver_conf(model,lanes)
  model=Mo.effective(model)  -- a12-81
  lanes=lanes or self:lanes_read(model)
  local cfgs=self:lanes_cfg(model)
  local items={}
  for _,c in ipairs(model.channels or {}) do
    if c.role=='lane' then
      local name=c.targets.set
      if lanes[name] and #lanes[name].domains>0 then
        items[#items+1]={set=name,domains=lanes[name].domains,servers=cfgs[name].dns_servers,sport=Lanes.lane_sport(c.mark)}
      end
    end
  end
  return Lanes.resolver_conf(items,self.settings.lane_dns_port,self.settings.lane_ttl_min,self.settings.lane_ttl_grace)
end

function App:lanedns_pid()
  local pid=E.read_file(self:r('lanedns.pid'))
  pid=pid and string.match(pid,'^%s*(%d+)%s*$') or nil
  if not pid then return nil end
  local cmd=E.read_file('/proc/'..pid..'/cmdline')
  if cmd and string.find(cmd,'ov_lanedns',1,true) then return pid end
  return nil
end

function App:lanedns_ensure(conf)
  if #conf.lanes==0 then return self:lanedns_stop() end
  self:write_if_changed(self:r('lanedns.json'),json.encode(conf))
  if self:lanedns_pid() then return true end
  self.ctx:run({'sh','-c','exec "$@" </dev/null >/dev/null 2>&1 &','ov',LUA_BIN,here..'/ov_lanedns.lua','--ram',self.ram})
  local t0=self.ctx:clock()
  -- stage A kernel rerun: an interpreter start under load can take > 2 s - wait <= 5 s (py: LANEDNS_START_WAIT)
  while not self:lanedns_pid() and self.ctx:clock()-t0<5 do self.ctx:sleep(0.1) end
  if not self:lanedns_pid() then self:say(C('OWN-LANE-DNS-FAIL'),{{'port',conf.port}});return false end
  local names,nd={},0
  for i,l in ipairs(conf.lanes) do names[i]=l.set;nd=nd+#l.domains end
  self:say(C('OWN-LANE-DNS-UP'),{{'port',conf.port},{'lanes',table.concat(names,',')},{'domains',nd}})
  self:say(C('OWN-DOH-WARNING'),{{'canary',D.CANARY}})
  return true
end

function App:lanedns_stop()
  local pid=self:lanedns_pid()
  if pid then self.ctx:run({'kill',pid}) end
  os.remove(self:r('lanedns.json'));os.remove(self:r('lanedns.pid'))
  return true
end

-- Ф3 (lesson A-5): the probes of ALL tunnels at once (see py/ov_main.App.probe_many) -> {tid: {ok, rtt}}
-- a12-107 probe: the router-side probe trace (<ram>/probe-trace.on -> <ram>/probe-trace.log, PTRACE_MAX bytes + one older copy .1):
-- the loop's parts, the lane refills, every probed tunnel and the route / load of a failed one (see py ptrace)
App.PTRACE_FLAG='probe-trace.on'
App.PTRACE_LOG='probe-trace.log'
App.PTRACE_MAX=262144

function App:ptrace_on()
  local f=io.open(self:r(App.PTRACE_FLAG),'r')
  local on=f~=nil
  if f then f:close() end
  if not on then os.remove(self:r(App.PTRACE_LOG));os.remove(self:r(App.PTRACE_LOG..'.1')) end
  self.ptr=on
  return on
end

function App:ptrace(text)
  if not self.ptr then return end
  local p=self:r(App.PTRACE_LOG)
  local f=io.open(p,'r')
  if f then
    local size=f:seek('end')
    f:close()
    if size and size>=App.PTRACE_MAX then os.rename(p,p..'.1') end
  end
  f=io.open(p,'a')
  if f then f:write(string.format('%.2f %s\n',self.ctx:clock(),text));f:close() end
end

-- the ping's own error line of a failed target (see py PING_WHY)
local function ping_why(text)
  for line in string.gmatch(text or '','[^\n]+') do
    if string.find(line,'^ping: ') or string.find(line,'[Uu]nreachable') or string.find(line,'[Ii]nvalid') or string.find(line,'[Pp]ermitted') then
      return line
    end
  end
  return nil
end

function App:ptrace_miss(tid,dev,targets)
  local ip=targets[1]
  local route='-'
  if ip and I.ipv4(ip) and type(dev)=='string' and string.find(dev,'^ovw%d%d?$') then
    local rc,out,err=self.ctx:run({'ip','-4','route','get',ip,'oif',dev})
    local text=rc==0 and (out or '') or string.format('rc%d:%s',rc,err or '')
    text=string.match(text,'^%s*([^\n]*)') or ''
    route=H.trace_word((string.gsub(text,'%s+$','')),120)
  end
  local load='-'
  local f=io.open('/proc/loadavg','r')
  if f then
    local a,b,c=string.match(f:read('*l') or '','^(%S+)%s+(%S+)%s+(%S+)')
    f:close()
    if a then load=H.trace_word(a..' '..b..' '..c) end
  end
  self:ptrace(string.format('miss %s route=%s load=%s',H.trace_word(tid,31),route,load))
end

-- a12-107 probe: the loop line of the trace (see py ptrace_loop)
function App.ptrace_loop(t0,marks,stop)
  local out,prev={'loop'},t0
  for _,k in ipairs({'set','glw','sync','tick'}) do
    local v=marks[k]
    out[#out+1]=k..'='..(v==nil and '-' or string.format('%d',math.floor((v-prev)*1000+0.5)))
    if v~=nil then prev=v end
  end
  out[#out+1]=string.format('rest=%d',math.floor((stop-prev)*1000+0.5))
  out[#out+1]=string.format('all=%d',math.floor((stop-t0)*1000+0.5))
  return table.concat(out,' ')
end

function App:probe_many(items)
  local d=self:r('probe')
  os.execute("mkdir -p '"..d.."' && chmod 700 '"..d.."'")
  local jobs,script={},{}
  local out={}
  local need=math.floor(tonumber(self.settings.probe_need) or 1)  -- a12-110: k of the targets must answer (see py)
  local many,ans={},{}
  for _,it in ipairs(items) do
    local tid,dev,tmo,targets=it[1],it[2],it[3],it[4]
    out[tid]={ok=false}
    if type(tid)=='string' and #tid<=31 and string.find(tid,'^[A-Za-z0-9_.-]+$') and type(dev)=='string'
      and string.find(dev,'^ovw%d%d?$') then
      local i=0
      for _,t in ipairs(targets or {}) do
        if I.ipv4(t) and i<math.max(2,need) then
          local f=d..'/p.'..tid..'.'..i
          jobs[#jobs+1]={tid,i,f}
          os.remove(f)
          script[#script+1]=string.format('( ping -n -q -c 1 -W %d -I %s %s >%s 2>&1; echo "rc=$?" >>%s ) &',
            math.floor(tmo),dev,t,f,f)
          i=i+1
        end
      end
      many[tid]=i
    end
  end
  if #script==0 then return out end
  local tmax=0  -- like the Python twin: the deadline of the whole group is the longest ping wait + 3 s (Nano a72b-3)
  for _,it in ipairs(items) do tmax=math.max(tmax,math.floor(it[3] or 0)) end
  local t0=self.ctx:clock()
  self.ctx:run({'sh','-c',table.concat(script,' ')..' wait'},nil,nil,tmax+3)
  self.ptms,self.ptp=(self.ctx:clock()-t0)*1000,{}  -- a12-107 probe: the trace's view (ptrace)
  table.sort(jobs,function(a,b) if a[1]~=b[1] then return a[1]<b[1] end return a[2]<b[2] end)
  for _,j in ipairs(jobs) do
    local text=E.read_file(j[3])
    if self.ptr then
      local rc=string.match(text or '','rc=(%d+)')
      local avg=string.match(text or '','= [%d%.]+/([%d%.]+)/')
      local tg
      for _,it in ipairs(items) do
        if it[1]==j[1] then
          local i=0
          for _,t in ipairs(it[4] or {}) do if I.ipv4(t) then if i==j[2] then tg=t end;i=i+1 end end
        end
      end
      local why=nil
      if rc~='0' then why=ping_why(text) or (text==nil and 'nofile' or nil) end
      self.ptp[j[1]]=self.ptp[j[1]] or {}
      local l=self.ptp[j[1]]
      l[#l+1]={tg,rc and tonumber(rc) or nil,avg and tonumber(avg) or nil,why}
    end
    if text and string.find(text,'rc=0',1,true) then
      local avg=string.match(text,'= [%d%.]+/([%d%.]+)/')
      local a=ans[j[1]]
      if a==nil then a={0,avg and tonumber(avg) or nil};ans[j[1]]=a end
      a[1]=a[1]+1
    end
  end
  for tid,a in pairs(ans) do
    if a[1]>=math.min(need,many[tid] or 1) then out[tid]={ok=true,rtt=a[2]} end
  end
  return out
end

-- a12-115 (see py App.dev_moves / ovpn_dev_follow)
function App.dev_moves(committed,wanted)
  if type(committed)~='table' or committed.closed or type(wanted)~='table' then return {} end
  local function by_table(st)
    local out,keys={},{}
    for _,r in ipairs(st.routes or {}) do
      if type(r)=='table' and type(r.dev)=='string' and r.table~=nil then
        local k=tostring(r.table)
        if out[k]==nil then keys[#keys+1]=k end
        out[k]={r.table,r.dev}
      end
    end
    return out,keys
  end
  local c,ck=by_table(committed)
  local w=by_table(wanted)
  table.sort(ck)
  local res={}
  for _,k in ipairs(ck) do
    local a,b=c[k],w[k]
    if b~=nil and a[2]~=b[2] and a[2]:sub(1,3)=='ovo' and b[2]:sub(1,3)=='ovo' then res[#res+1]={a[1],a[2],b[2]} end
  end
  return res
end

-- a13-127: the tables of the lanes riding a pair member and their route moves (see py ride_tables / ride_moves)
function App.ride_tables(model)
  local chans=(model or {}).channels or {}
  local pm,out={},{}
  for _,c in ipairs(chans) do if c.role=='pair' then for _,m in ipairs(c.members or {}) do pm[m]=true end end end
  for _,c in ipairs(chans) do if c.role=='lane' and c.active~=nil and pm[c.active] and c.table~=nil then out[#out+1]=c.table end end
  return out
end

function App.ride_moves(committed,wanted,ride)
  if type(committed)~='table' or committed.closed or type(wanted)~='table' or type(ride)~='table' or #ride==0 then return {} end
  local function by_table(st)
    local out={}
    for _,r in ipairs(st.routes or {}) do if type(r)=='table' and type(r.dev)=='string' and r.table~=nil then out[tostring(r.table)]=r.dev end end
    return out
  end
  local c,w=by_table(committed),by_table(wanted)
  local seen,keys,orig={},{},{}
  for _,tb in ipairs(ride) do local k=tostring(tb);if not seen[k] then seen[k]=true;keys[#keys+1]=k;orig[k]=tb end end
  table.sort(keys)
  local res={}
  for _,k in ipairs(keys) do if w[k]~=nil and c[k]~=w[k] then res[#res+1]={orig[k],c[k],w[k]} end end
  return res
end

function App:ovpn_dev_follow(model)
  local ok,c,w=pcall(function() return self:committed(),self:want(model) end)
  if not ok then return nil end
  local moves=App.dev_moves(c,w)
  local ride=App.ride_moves(c,w,App.ride_tables(Mo.effective(model)))  -- a13-127 (VPN-OWN-705, said by want)
  local rt,keep={},{}
  for _,r in ipairs(ride) do rt[tostring(r[1])]=true end
  for _,m in ipairs(moves) do if not rt[tostring(m[1])] then keep[#keep+1]=m end end
  moves=keep
  if #moves==0 and #ride==0 then return nil end
  local res=self:converge(model,w,'ovpn-dev')
  for _,m in ipairs(moves) do
    self:say(C('OWN-OVPN-DEV-FOLLOW'),{{'table',m[1]},{'from',m[2]},{'to',m[3]},{'phase',res and res.phase or nil}})
  end
  return res
end

function App:committed()
  local st=E.read_json(self:r('state.json'))
  return type(st)=='table' and st.desired or nil
end

-- only the Ф2 setting parts of a fully committed state (see py/ov_main.App.settings_changed)
function App:settings_changed(model)
  local c,w=self:applied_ref(),self:want(model)  -- R18 (see py)
  if type(c)~='table' or c.closed then return false end
  -- stage A (R10): a changed WAN MTU is applied by one diff plan
  local cl=type(c.links)=='table' and c.links or {}
  if #cl==#w.links then
    for i,l in ipairs(w.links) do if cl[i].mtu~=l.mtu then return true end end
  end
  if not (deep_eq(c['local'] or {},w['local'] or {}) and c.dns==w.dns and (c.conntrack==true)==(w.conntrack==true)
    and deep_eq(c.lanes or {},w.lanes or {}) and deep_eq(c.direct or {},w.direct or {}) and deep_eq(c.carry or {},w.carry or {})) then return true end  -- a12-107: + carry
  -- a13-149 (Codex r5 #4): the resting reserve's best measured server is installed, not only taken in memory (see py)
  local now=self.ctx:clock()
  local due=self.own_plan_t==nil or not (now-self.own_plan_t>=0 and now-self.own_plan_t<App.OWN_PLAN_EVERY)
  local rdev={}
  for _,d in ipairs(App.reserve_devs(model)) do rdev[d]=true end
  local has={}
  for _,p in ipairs(type(c.peers)=='table' and c.peers or {}) do if type(p)=='table' and p.dev~=nil and rdev[p.dev] then has[p.dev]=p.server or '' end end
  if due then
    for _,p in ipairs(w.peers or {}) do
      if has[p.dev]~=nil and has[p.dev]~=p.server then self.own_plan_t=now;return true end
    end
  end
  -- a12-81: the owner's edit changed which tunnels are in the state (see py settings_changed)
  if I.own_of(model).edits~=true or #cl==0 then return false end
  local a,b={},{}
  for i,l in ipairs(cl) do a[i]=tostring(l.dev) end
  for i,l in ipairs(w.links) do b[i]=l.dev end
  table.sort(a);table.sort(b)
  if table.concat(a,' ')==table.concat(b,' ') then return false end
  if not due then return false end
  self.own_plan_t=now
  return true
end
App.OWN_PLAN_EVERY=10
function App.reserve_devs(model)  -- a13-149 (see py)
  local out={}
  for _,c in ipairs(model.channels or {}) do
    local r=c.role=='pair' and type(c.reserve)=='table' and c.reserve or {}
    for _,t in ipairs(model.tunnels or {}) do
      if contains(r.members or {},t.id) and t.id~=c.active then out[#out+1]=t.dev end
    end
  end
  return out
end
function App:own_async(model)
  if I.own_of(model).edits~=true then return Mo.lane_devs(model) end  -- a12-86: lane tunnels never block a settings plan (see py)
  local out={}
  for i,t in ipairs(model.tunnels) do out[i]=t.dev end
  return out
end

App.OPEN_PHASES={APPLYING=true,['ROLLING-BACK']=true,['ROLLBACK-INCOMPLETE']=true}
function App:commit_state(desired)  -- a13-137 R14..R16: close a superseded open plan FIRST, then the state, then the mark (see py)
  local a=P.after(desired)
  local path=self:r('journal.json')
  local jr=E.read_json(path)
  if type(jr)=='table' and type(jr.journal)=='table' and App.OPEN_PHASES[jr.journal.phase] then
    local j2={}
    for k,v in pairs(jr.journal) do j2[k]=v end
    j2.phase='COMMITTED'
    jr.journal=j2
    jr.plan={texts={['nft:final']=a.nft},steps={}}
    jr.target=desired
    jr.superseded=true
    jr.state_written=false
    if not pcall(E.write_json,path,jr,false) then jr=nil;os.remove(path) end
  end
  E.write_json(self:r('state.json'),{desired=desired,nft=a.nft,peers=a.peers},false)
  if type(jr)=='table' and jr.state_written~=true then
    jr.state_written=true
    pcall(E.write_json,path,jr,false)
  end
end

-- one process at a time changes the kernel (see py/ov_main.App.lock)
local function exists_path(p) return E.ro_exists(p) end  -- a12-107 (critic M-3): the RAM shadow first while the flash is read-only
function App:lock(wait)
  wait=wait or S.val('plan_lock')  -- a12-73: the safety rule plan_lock of ov_stops
  if self.locked then return true end
  local path=self:r('lock')
  local t0=self.ctx:clock()
  while true do
    if os.execute("mkdir '"..path.."' 2>/dev/null")==0 then
      local f=io.open(path..'/pid','wb');if f then f:write(tostring(E.pid()));f:close() end
      self.locked=true
      return true
    end
    local pid=E.read_file(path..'/pid')
    pid=pid and string.match(pid,'^(%d+)') or nil
    local stale=false
    if pid then stale=not exists_path('/proc/'..pid..'/stat')
    else
      local rc,out=self.ctx:run({'stat','-c','%Y',path})
      local mt=rc==0 and tonumber(string.match(out,'^(%d+)')) or nil
      stale=mt~=nil and os.time()-mt>10
    end
    if stale then self:lock_break(path,pid or '')
    else
      if self.ctx:clock()-t0>=wait then return false end
      self.ctx:sleep(0.2)
    end
  end
end
-- Fable 22.11 F-L1: an ATOMIC takeover of a stale lock (see py/ov_main.lock_break): rename away, check the judged
-- dead holder is the one inside, else put it back; mkdir then decides between the waiting processes
function App:lock_break(path,pid)
  -- a12-73 lab gl411: no %d for the ms counter (>= 2^31 after 24.8 days of uptime on the firmware Lua int32)
  local tmp=string.format('%s.stale.%d.%s',path,E.pid(),string.format('%.0f',math.floor(self.ctx:clock()*1000)))
  if not os.rename(path,tmp) then return false end
  local now=E.read_file(tmp..'/pid')
  now=now and string.match(now,'^%s*(.-)%s*$') or ''
  if now~=pid then os.rename(tmp,path);return false end
  os.remove(tmp..'/pid');os.remove(tmp)
  return true
end
function App:unlock(force)
  if not (self.locked or force) then return end
  os.remove(self:r('lock')..'/pid')
  os.remove(self:r('lock'))
  self.locked=false
end

-- a12-83 R82-07: a permanent refusal said once per REFUSE_HOLD s, no decided plan tried meanwhile (see py _refuse / refuse_skip)
App.REFUSE_HOLD=60
function App:refuse(code,fields)
  local now=self.ctx:clock()
  local r=self.refused
  if r==nil or r[1]~=code or not (now-r[2]>=0 and now-r[2]<App.REFUSE_HOLD) then
    self.refused={code,now}
    local f={}
    for i,x in ipairs(fields) do f[i]=x end
    f[#f+1]={'retry_in',App.REFUSE_HOLD}
    self:say(code,f)
  end
  return nil
end
function App:refuse_skip(model,a)
  if not (a['do']=='switch' or a['do']=='restart' or a['do']=='server') or (a['do']~='switch' and Mode.is_ovpn(model,a.tunnel)) then
    return false
  end
  local r=self.refused
  return r~=nil and self.ctx:clock()-r[2]>=0 and self.ctx:clock()-r[2]<App.REFUSE_HOLD
end
function App:ready_plus(base,add)
  local out={};for _,d in ipairs(base or {}) do out[#out+1]=d end
  for _,d in ipairs(add or {}) do out[#out+1]=d end
  return out
end
function App:converge(model,desired,kind,fail_closed,async_devs,hs,ready_add)  -- a12-98: hs = this plan's handshake wait (see py)
  if fail_closed==nil then fail_closed=true end
  if self.daemon then self:heartbeat() end  -- a boot can take a minute: the watchdog must see us alive (F1-X2)
  local k=self:kernel(model)
  if k.observed==nil then self:say(k.code);return nil end
  if type(k.foreign_routes)=='table' and #k.foreign_routes>0 then  -- stage A (№13): never plan over a foreign route
    local f=k.foreign_routes[1]
    return self:refuse(C('OWN-ROUTE-FOREIGN'),{{'table',f.table},{'dst',f.dst},{'dev',f.dev},{'count',#k.foreign_routes}})
  end
  local plan=P.build(desired,k.observed,fail_closed)
  if P.check_secrets(plan,self.ctx.secrets)~=nil then return self:refuse(C('OWN-SECRET-IN-ARGV'),{}) end
  self.refused=nil  -- a12-83 R82-07: the refusal is over (see py)
  if #plan.steps==0 then
    self:commit_state(desired)
    return {code=plan.code,phase='COMMITTED',waited={},steps=0}
  end
  local res=E.apply(self.ctx,plan,desired,self:applied_ref(),self:r('journal.json'),kind,fail_closed,false,  -- R16: the trusted prev
    {handshake=hs or self.settings.handshake_wait,async=async_devs or {},ready=self:ready_plus(self.ready or self:ready_devs(model,k),ready_add)},model)
  res.steps=#plan.steps
  local ld={};for i,x in ipairs(desired.links) do ld[i]=x.dev end
  E.loose_rp(self.ctx,ld)
  res.conntrack={}
  for _,s in ipairs(plan.steps) do
    if s.kind=='cmd' and s.argv[1]=='conntrack' then res.conntrack[#res.conntrack+1]=s.argv[#s.argv] end
  end
  if res.phase=='COMMITTED' then self:commit_state(desired)
  elseif desired.noct~=true then
    local why=E.ct_load_refused(res.failed_cmd)
    if why~=nil then  -- a12-89 F88-05: the kernel refused the ct match only at the real load - the same plan once more without it
      self:ct_refused(why)
      local d2={}
      for k,v in pairs(desired) do d2[k]=v end
      d2.noct=true
      return self:converge(model,d2,kind,fail_closed,async_devs,hs,ready_add)
    end
  end
  return res
end
-- a12-89 (Fable F88-05): the real load refused the ct match `nft -c` took - ct=false kept for the boot, VPN-OWN-300 (see py)
function App:ct_refused(why)
  self.fwct=false
  self:say(C('OWN-DNS-CT-NONE'),{{'why',why}})
  local rec=E.read_json(self:r(App.FW_FILE))
  if type(rec)=='table' and rec.boot==self.ctx:boot_id() then
    rec.ct=false
    E.write_json(self:r(App.FW_FILE),rec,false)
  end
end

-- gate ------------------------------------------------------------------------------------------------------------------
function App:uci_get(key)
  local rc,out=self.ctx:run({'uci','-q','get',key})
  if rc~=0 then return nil end
  return string.match(out,'^%s*(.-)%s*$')
end

local function exists(path) local f=io.open(path,'rb');if f then f:close();return true end;return false end
local function which(name)
  for d in string.gmatch(os.getenv('PATH') or '/usr/sbin:/usr/bin:/sbin:/bin','[^:]+') do
    if exists(d..'/'..name) then return true end
  end
  return false
end

-- Fable F-M3: `uci -q get` rc 1 = not set (a read value: nil); any other failure = the fact is unread
function App:uci_fact(key,name,unread)
  local rc,out=self.ctx:run({'uci','-q','get',key})
  if rc==0 then return string.match(out or '','^%s*(.-)%s*$') end
  if rc~=1 and not contains(unread,name) then unread[#unread+1]=name end
  return nil
end

-- Fable F-M3: «no such file» (errno 2) is a read value (nil); any other open/read failure = the fact is unread
local function read_fact(path,name,unread)
  local f,_,errno=io.open(path,'rb')
  if not f then
    if errno~=2 then unread[#unread+1]=name end
    return nil
  end
  local s=f:read('*a')
  f:close()
  if s==nil then unread[#unread+1]=name end
  return s
end

-- a12-111 mt6000fit F2: Shortcut-FE accelerates only through a connection manager (fast_classifier / shortcut_fe_cm loaded:
-- /sys/module/<name>/initstate 'live') -> '1' = offload (VPN-OWN-049); shortcut_fe alone -> nil (see py sfe_fact)
App.SFE_CM={'fast_classifier','shortcut_fe_cm'}
function App:sfe_fact()
  for _,name in ipairs(App.SFE_CM) do
    local t=E.read_file((self.root or '')..'/sys/module/'..name..'/initstate')
    if type(t)=='string' and string.match(t,'^%s*(.-)%s*$')=='live' then return '1' end
  end
  return nil
end
function App:gate_facts()
  local unread={}
  local jr=E.read_json(self:r('journal.json'))
  local gj=E.read_json(self:p('gl-journal.json'))
  local open_j=false
  for _,x in ipairs({jr or false,gj or false}) do
    if type(x)=='table' and type(x.journal)=='table' and (x.journal.phase=='APPLYING' or x.journal.phase=='ROLLING-BACK') then
      open_j=true
    end
  end
  local sha
  if read_fact('/etc/init.d/vpn-client','init_sha256',unread)~=nil then
    local rc,out=self.ctx:run({'sha256sum','/etc/init.d/vpn-client'})
    sha=rc==0 and string.match(out or '','^(%x+)') or nil
    if sha==nil then unread[#unread+1]='init_sha256' end  -- the file is there, its hash was not read
  elseif not contains(unread,'init_sha256') then
    sha=G.ABSENT  -- -73 indep: GL's VPN service removed (see py gate_facts)
  end
  local board=read_fact('/tmp/sysinfo/board_name','board',unread)
  local fw=read_fact('/etc/glversion','firmware',unread)
  local off1=self:uci_fact('firewall.@defaults[0].flow_offloading','offload',unread)
  local off2=self:uci_fact('firewall.@defaults[0].flow_offloading_hw','offload',unread)
  local off3=self:uci_fact('mtkhnat.global.enable','offload',unread)  -- a12-111: MediaTek HNAT (see py gate_facts; no option = off)
  self.gate_off={off1 or false,off2 or false}  -- a12-111 stick week 2: the raw values for VPN-OWN-689 (see py; false = unread)
  local offload=off1=='1' or off2=='1' or off3=='1' or self:sfe_fact()=='1'  -- a12-111 mt6000fit F2: + Shortcut-FE with a connection manager
  if offload then  -- one key read as on = offload confirmed on
    for i=#unread,1,-1 do if unread[i]=='offload' then table.remove(unread,i) end end
  end
  -- a72c B4: ONE source of truth for «full control confirmed» = the module's own settings.json (what the page's confirm writes);
  -- B1: the experiment mark of the phases 1-3 is the owner's confirmation now; B0: the product's REAL Auto state (see py)
  if self.settings_bad and not contains(unread,'setting') then unread[#unread+1]='setting' end
  local allowed=self:mode_allowed().ok
  local auto=self:auto_fact(unread)
  local fwb=self:fw_backend()
  if fwb==nil and not contains(unread,'fw') then unread[#unread+1]='fw' end  -- Nano a72c X1 (see py)
  table.sort(unread)
  return {setting=allowed and 'on' or nil,mark=allowed or exists(self:p('experiment-mark')),
    board=board and string.match(board,'^%s*(.-)%s*$') or nil,firmware=fw and string.match(fw,'^%s*(.-)%s*$') or nil,
    init_sha256=sha,tools={wg=which('wg'),nft=which('nft'),proto=exists('/lib/netifd/proto/wireguard.sh'),fw=fwb or false},  -- false = the detection failed (nil would read as «legacy facts»)
    offload=offload,auto_on=auto,journal_open=open_j,gl_switching=contains(self:gl_failover().running,'tunnel-switch.sh'),
    mark_conflict=#self:foreign_marks()>0,unread=unread}
end

-- a72c B0: the product's REAL Auto state (ov_gate.auto_running): `ubus call homensai-vpn auto_live`, else the product's own state files.
-- Never the uci option `auto_enabled` (the product writes it nowhere). The module never stops Auto itself: a running Auto refuses the
-- enable with VPN-OWN-047. Unknown = refused too (and an unread fact).
App.PRODUCT_RUNTIME,App.PRODUCT_PERSIST='/var/run/homensai-vpn','/etc/homensai-vpn'
function App:auto_fact(unread)
  local rc,out=self.ctx:run({'ubus','-t','8','call','homensai-vpn','auto_live'})
  local live=nil
  if rc==0 then
    local ok,v=pcall(json.decode,out)
    if ok then live=v end
  end
  local function rd(path)
    local v=E.read_json((self.root or '')..path)
    return v
  end
  local files={pair=rd(App.PRODUCT_RUNTIME..'/pair-auto-control.json'),legacy=rd(App.PRODUCT_RUNTIME..'/auto-control.json'),
    stop=rd(App.PRODUCT_PERSIST..'/native-stop.json')}
  local v=G.auto_running(live,files)
  if v==nil and not contains(unread,'auto_on') then unread[#unread+1]='auto_on' end
  return v
end

-- A81-09: the race «M2» - write first, check after (see py/ov_main.auto_claimed / enable_claim)
App.AUTO_CLAIM='auto-claim.json'
App.CLAIM_TTL=30
App.CLAIM_CMD='homensai-vpn'  -- Nano n82mode X1: the command line of a claim's process names the Auto product (see py)
function App:auto_claimed()
  local function rd(path) return E.read_json((self.root or '')..path) end
  local v=G.auto_running(nil,{pair=rd(App.PRODUCT_RUNTIME..'/pair-auto-control.json'),legacy=rd(App.PRODUCT_RUNTIME..'/auto-control.json'),
    stop=rd(App.PRODUCT_PERSIST..'/native-stop.json')})
  if v==nil then return 'unread' end
  if v then return 'intent' end
  local c=rd(App.PRODUCT_RUNTIME..'/'..App.AUTO_CLAIM)
  if c==nil then return '' end
  if type(c)~='table' then return 'claim' end
  local fresh=type(c.t)=='number' and math.abs(self.ctx:wall()-c.t)<App.CLAIM_TTL
  if type(c.pid)=='number' and c.pid==math.floor(c.pid) then
    -- Nano n82mode X1: the pid lives, IS the Auto product and the claim is younger than the TTL (see py)
    local f=io.open(string.format('%s/proc/%.0f/cmdline',self.root or '',c.pid),'rb')
    if not f then return '' end
    local cmd=f:read(4096) or ''
    f:close()
    if fresh and string.find(cmd,App.CLAIM_CMD,1,true) then return 'claim' end
    return ''
  end
  if fresh then return 'claim' end
  return ''
end
function App:enable_claim(kept)
  self:tlog_begin('enable','enable')  -- a12-103 flash: the open record first (see py)
  self:set_mode('enabling')
  os.remove(self:r(App.LAN_WATCH_FILE))  -- a12-104: the LAN watch of an earlier return ends now (see py)
  local race=self:auto_claimed()
  if race=='' then return nil end
  self:set_mode('off')
  if not kept then self:gl_backup_retire() end
  return self:say(C('OWN-ENABLE-RACE'),{{'auto',race}})
end

-- a72c B7: 'nft' | 'ipt' | nil - the NAT path of the data plane, detected ONCE per boot (the RAM file keeps the answer for every
-- process; a failed detection is never kept, but repeated at most every 30 s). See py/ov_main.App.fw_backend
App.FW_FILE='fw-backend.json'
function App:fw_backend()
  if self.fw~=nil then self:ct_again();return self.fw end
  local rec=E.read_json(self:r(App.FW_FILE))
  if type(rec)=='table' and (rec.fw=='nft' or rec.fw=='ipt') and rec.boot==self.ctx:boot_id() then
    self.fw=rec.fw
    if rec.ct==true or rec.ct==false then
      self.fwct=rec.ct
    else  -- not known yet: only the ct probe is asked (see py)
      self:ct_again()
    end
  else
    if self.status_only then return nil end  -- a status poll never probes the kernel (two probes at once would disturb each other)
    local now=self.ctx:clock()
    if self.fw_fail~=nil and now-self.fw_fail>=0 and now-self.fw_fail<30 then return nil end
    local res=E.detect_fw(self.ctx)
    if res.fw==nil then
      self.fw_fail=now
      self:say(C('OWN-GATE-NO-FW'),{{'why',res.why}})
      return nil
    end
    self.fw=res.fw
    self:say(C('OWN-FW-BACKEND'),{{'backend',self.fw=='ipt' and 'iptables' or 'nft'},{'why',res.why}})
    E.write_json(self:r(App.FW_FILE),{fw=self.fw,boot=self.ctx:boot_id(),why=res.why},false)
    self:ct_again()
  end
  self.ctx.fw=self.fw
  return self.fw
end

-- a12-86 (Nano n85dnsct X1, n86dnsct X1): see py App._ct_again / fw_noct
function App:ct_again()
  if self.fwct~=nil or self.status_only then return end
  local now=self.ctx:clock()
  if self.fwct_fail~=nil and now-self.fwct_fail>=0 and now-self.fwct_fail<30 then return end
  local r=E.detect_ct(self.ctx)
  if r.ct==nil then self.fwct_fail=now;return end
  self.fwct=r.ct
  if not r.ct then self:say(C('OWN-DNS-CT-NONE'),{{'why',r.why}}) end
  local rec=E.read_json(self:r(App.FW_FILE))
  if type(rec)=='table' and rec.boot==self.ctx:boot_id() then
    rec.ct=self.fwct
    E.write_json(self:r(App.FW_FILE),rec,false)
  end
end
function App:fw_noct()
  self:fw_backend()
  return self.fwct~=true
end

-- stage A (see py/ov_main.App.foreign_marks / clock_synced / wan_mtu_read / boot_notes / flush_ev)
function App:foreign_marks()
  local rc,out=self.ctx:run({'ip','-j','-4','rule','show'})
  return rc==0 and (K.foreign_marks(out) or {}) or {}
end

-- stage A (T11/T5): ready reserves for an owner command (see py/ov_main.App.ready_devs)
function App:ready_devs(model,k)
  local hf=E.read_json(self:r('health.json'))
  local peers=(type(hf)=='table' and type(hf.h)=='table' and type(hf.h.peers)=='table') and hf.h.peers or {}
  local now,wall,synced=self.ctx:clock(),self.ctx:wall(),self:clock_synced()
  local out={}
  for _,t in ipairs(model.tunnels or {}) do
    local s=by_id(model.servers,t.active)
    local hs=s and ((k.handshakes or {})[t.dev] or {})[s.pub] or nil
    if type(hs)=='number' and hs>0 then
      local m=type(peers[t.id])=='table' and peers[t.id] or {}
      local age
      if m.pub==s.pub and m.hs==hs and type(m.seen)=='number' then age=now-m.seen
      elseif synced then age=wall-hs end
      if age~=nil and age>=0 and age<=H.STALE then out[#out+1]=t.dev end
    end
  end
  return out
end

App.CLOCK_EVERY=15
function App:clock_synced()
  if self.settings.clock=='trusted' or exists(self:r('clock-synced')) then return true end
  -- a72d O3 (py twin): GL runs chrony (no sysntpd hotplug event): ask it, at most every CLOCK_EVERY s; no chronyc at all = a plausible wall clock
  local now=self.ctx:clock()
  local c=self._clk
  if c~=nil and now-c[1]>=0 and now-c[1]<App.CLOCK_EVERY then return c[2] end
  local rc,out=self.ctx:run({'chronyc','tracking'},nil,nil,2)
  local ok
  if rc==127 then ok=H.wall_plausible(self.ctx:wall())
  elseif rc==0 then ok=H.chrony_synced(out)==true
  else ok=false end
  self._clk={now,ok}
  return ok
end

-- `ip -j -4 route show default` (table main) decoded; nil = unreadable (see py App.default_routes)
function App:default_routes()
  local rc,out=self.ctx:run({'ip','-j','-4','route','show','default'})
  local ok,v=pcall(json.decode,rc==0 and out or '')
  if ok and type(v)=='table' then return v end
  return nil
end

-- a12-97 S-01: the WAN devices (default routes of main + GL's WAN-side interfaces: ubus dump, uci at S19), kept for the process
-- (see py App.wan_devs_read)
function App:wan_devs_read(routes)
  if routes==nil then routes=self:default_routes() end
  local rc,out=self.ctx:run({'ubus','-t','4','call','network.interface','dump'})
  local ok,dump=pcall(json.decode,rc==0 and out or '')
  local secs
  if not (ok and type(dump)=='table' and type(dump.interface)=='table') then
    dump=nil
    local rc2,out2=self.ctx:run({'uci','-q','show','network'})
    if rc2==0 then secs=U.parse_show(out2 or '') end
  end
  local set={}
  for _,x in ipairs(self.wan_devs or {}) do set[x]=true end
  for _,x in ipairs(Mo.wan_devs(routes,dump,secs)) do set[x]=true end
  local out3={}
  for x in pairs(set) do out3[#out3+1]=x end
  table.sort(out3)
  self.wan_devs=out3
  self.wan_read=true
  return out3
end

-- a12-107: GL's network and firewall files, the LAN-side networks and their paths (see py nets_read / net_plan / nets_note)
App.NET_FILES={'/etc/config/network','/etc/config/firewall'}
function App:nets_read()
  local texts={}
  for i,path in ipairs(App.NET_FILES) do
    local f=io.open(path,'rb')
    if f then texts[i]=f:read('*a') or '';f:close() else texts[i]=false end
  end
  local key={}
  for i=1,#App.NET_FILES do key[i]=texts[i] end
  key[#App.NET_FILES+1]=table.concat(self.wan_devs or {},',')
  if self.nets~=nil and self.nets_key~=nil then
    local same=true
    for i=1,#key do if key[i]~=self.nets_key[i] then same=false end end
    if same then return self.nets end
  end
  local lost={}
  for i,t in ipairs(texts) do
    if t==false and self.nets_key~=nil and self.nets_key[i]~=false then lost[#lost+1]=App.NET_FILES[i] end
  end
  if #lost>0 then
    local l=table.concat(lost,',')
    if l~=self.nets_unread then self:say(C('OWN-NETS-UNREAD'),{{'file',l}});self.nets_unread=l end
    return self.nets
  end
  self.nets_unread=nil
  local net=texts[1] and (U.parse_file(texts[1])) or {}
  local fw=texts[2] and (U.parse_file(texts[2])) or {}
  self.nets=Mo.lan_nets(net,fw,self.wan_devs)
  self.nets_key=key
  return self.nets
end
function App:net_plan() return Mo.net_plan(self:nets_read(),self.settings.net_mode,self.settings.direct_ifaces,self.wan_devs) end
function App:nets_note()
  local pl=self:net_plan()
  local function j(l) return #l>0 and table.concat(l,',') or '-' end
  local key=j(pl.carry)..'|'..j(pl.direct)..'|'..j(pl.block)
  if key~=self.nets_said then
    if #pl.nets>1 or self.nets_said~=nil then
      local v={I.LAN};for _,x in ipairs(pl.carry) do v[#v+1]=x end
      self:say(C('OWN-NETS'),{{'vpn',table.concat(v,',')},{'direct',j(pl.direct)},{'block',j(pl.block)}})
    end
    self.nets_said=key
  end
end

-- a12-97 S-01: a WAN device in local_ifaces / direct_ifaces is skipped - said once per change (VPN-OWN-357, see py App.wan_note)
function App:wan_note()
  local s=Mo.wan_skipped(self.settings.local_ifaces,self.settings.direct_ifaces,self.wan_devs)
  local l,d,keys={},{},{}
  for _,x in ipairs(s) do
    keys[#keys+1]=x[1]..':'..x[2]
    if x[1]=='local' then l[#l+1]=x[2] else d[#d+1]=x[2] end
  end
  local key=table.concat(keys,',')
  if key~=(self.wan_said or '') then
    if #s>0 then
      self:say(C('OWN-LOCAL-IS-WAN'),{{'local',#l>0 and table.concat(l,',') or '-'},{'direct',#d>0 and table.concat(d,',') or '-'},
        {'wan',table.concat(self.wan_devs or {},',')}})
    end
    self.wan_said=key
  end
end

function App:wan_mtu_read()
  local v=self:default_routes()
  local dev
  if type(v)=='table' then
    for _,x in ipairs(v) do
      if type(x)=='table' and x.dst=='default' and type(x.dev)=='string' and string.sub(x.dev,1,#I.DEV_PREFIX)~=I.DEV_PREFIX then
        dev=x.dev;break
      end
    end
  end
  self:wan_devs_read(v)  -- a12-97 S-01
  local mtu
  if dev and string.find(dev,'^[A-Za-z0-9_.%-]+$') and #dev<=31 then
    local rc2,out2=self.ctx:run({'ip','-j','link','show','dev',dev})
    local ok2,v2=pcall(json.decode,rc2==0 and out2 or '')
    if ok2 and type(v2)=='table' and type(v2[1])=='table' and type(v2[1].mtu)=='number' then mtu=v2[1].mtu end
  end
  if mtu~=nil and mtu~=self.wan_mtu then
    self:say(C('OWN-WAN-MTU'),{{'dev',dev},{'wan_mtu',mtu},{'tunnel_mtu',mtu-80}})
  end
  if mtu~=nil then self.wan_mtu=mtu end
  return self.wan_mtu
end

function App:boot_notes(model)
  if self.settings_bad then self:say(C('OWN-SETTINGS-UNREADABLE'),{{'file',self:p('settings.json')},{'mode','strict'}}) end
  local budget=self.settings.account_sessions-self.settings.sessions_others
  local n=#(model.tunnels or {})
  if n+1>budget then
    self:say(C('OWN-SESSION-BUDGET'),{{'tunnels',n},{'budget',budget},{'others',self.settings.sessions_others}})
  end
end

-- stage A (emergency path): did rx grow DURING the failed probes? (see py/ov_main.rx_window)
-- a12-110 (analogs ideas 1 and 2, see py analog_step) ---------------------------------------------------------------------------------
App.TPUT_FILE='tput.out'
App.TPUT_GRACE=30  -- critic -110 H-1 (see py)
App.ONCE_HOUR=3600
function App:dev_rx(dev)
  local t=E.read_file(string.format('%s/sys/class/net/%s/statistics/rx_bytes',self.root or '',tostring(dev)))
  local v=t and string.match(t,'^%s*(%d+)%s*$')
  return v and tonumber(v) or nil
end
function App:self_argv()  -- this module's own command line for a background process (see py)
  return {LUA_BIN,SCRIPT,'--conf',self.conf,'--ram',self.ram}
end
function App:tput_start(cand)  -- critic -110 H-1: the module's own process `tput-fetch <dev>` (see py)
  local dev=cand[3]
  local url=self.settings.tput_url
  if type(dev)~='string' or not string.match(dev,'^ovw%d%d?$') or not tput_url_ok(url) or H.tput_target(url)==nil then return false end
  local f=self:r(App.TPUT_FILE)
  os.remove(f)
  local argv=self:self_argv()
  argv[#argv+1]='tput-fetch';argv[#argv+1]=dev
  local root=self.root or ''
  if root~='' then return (pcall(E.write_json,root..'/tput-spawned.json',argv,false)) end  -- tests (see py)
  local q={}
  for i,x in ipairs(argv) do q[i]=App.qsh(x) end
  local rc=os.execute(table.concat(q,' ')..' </dev/null >/dev/null 2>&1 &')  -- like news-fetch: never through ctx.run (its argv guard refuses quotes)
  return rc==0 or rc==true
end
function App:cmd_loss_probe(token)  -- a12-112 loss: one background loss round (ov_lossd.run, see py)
  local ok,err=pcall(LD.run,self,token)
  if not ok then self:event('loss-probe '..tostring(err):sub(1,80)) end
  return C('OWN-PLAN-NOOP')
end
function App:cmd_tput_fetch(dev)  -- critic -110 H-1: the name through the tunnel (ov_news.doh_argv), then the pinned download (see py)
  local url=self.settings.tput_url
  local host,_port,lit=nil,nil,nil
  if tput_url_ok(url) then host,_port,lit=H.tput_target(url) end
  local line=' rc=2'
  if type(dev)=='string' and string.match(dev,'^ovw%d%d?$') and host~=nil then
    local ip=nil
    if not lit then
      local argv=NS.doh_argv(dev,host)
      local rc,out=1,''
      if argv then rc,out=self.ctx:run(argv,nil,NS.MAX_BYTES,12) end
      ip=rc==0 and NS.doh_address(out) or nil
    end
    local argv=(lit or ip~=nil) and H.tput_argv(dev,url,ip,self.settings) or nil
    if argv==nil then line=string.format(' rc=%d',H.TPUT_DNS_RC)
    else
      local rc,out=self.ctx:run(argv,nil,256,math.floor(self.settings.tput_timeout)+5)
      local o=string.match(out or '','^%s*(.-)%s*$') or ''
      line=string.format('%s rc=%d',string.sub(o,1,120),rc)
    end
  end
  pcall(E.write_bytes,self:r(App.TPUT_FILE),line..'\n',false)
  return C('OWN-PLAN-NOOP')
end
App.SHARED_KEY_EVERY=86400  -- a13-146 (see py)
function App:say_hourly(hf,key,code,fields,now,period)  -- a13-146: + period (see py)
  local once=type(hf.once)=='table' and hf.once or {}
  local t=once[key]
  if type(t)=='number' and now-t>=0 and now-t<(period or App.ONCE_HOUR) then return nil end
  once[key]=now
  hf.once=once
  return self:say(code,fields)
end
function App:ovpn_sid(tid)  -- a13-153 (see py)
  local x=(self.ov or {})[tid]
  if x==nil or type(x.idx)~='number' then return nil end
  local h=(x.entry.servers or {})[x.idx+1]
  return type(h)=='table' and type(h.id)=='string' and h.id or nil
end
function App:analog_step(model,probes,st,now,hf)
  local cfg=self.settings
  local need=math.floor(cfg.fails_needed)
  local fails=type(st.fails)=='table' and st.fails or {}
  local pending=type(st.pending)=='table' and st.pending or {}
  local wg={}
  for _,t in ipairs(model.tunnels or {}) do wg[t.id]=t end
  local cset,carriers={},{}
  for _,c in ipairs(model.channels or {}) do
    local a=c.active
    if type(a)=='string' and wg[a]~=nil and not Mode.is_ovpn(model,a) and not cset[a] then cset[a]=true;carriers[#carriers+1]=a end
  end
  table.sort(carriers)
  local watched={}  -- a13-153: + the pair's OpenVPN carrier (see py)
  for a in pairs(cset) do watched[a]=true end
  for _,c in ipairs(model.channels or {}) do if c.role=='pair' and type(c.active)=='string' then watched[c.active]=true end end
  do  -- a13-146 (owner 20.12): two carriers on one WireGuard key - said once a day; a13-148: by the LOCAL public key (see py)
    local okp,idp=pcall(self.idpub,self,model)
    if not okp or type(idp)~='table' then idp={} end
    local ids,order={},{}
    for _,tid in ipairs(carriers) do
      local idn=wg[tid].identity
      if type(idn)=='string' and idn~='' then
        local k=idp[idn]
        if type(k)~='string' or k=='' then k='id:'..idn end
        if ids[k]==nil then ids[k]={};order[#order+1]=k end
        local l=ids[k];l[#l+1]=tid
      end
    end
    table.sort(order)
    for _,k in ipairs(order) do
      if #ids[k]>1 then
        table.sort(ids[k])
        self:say_hourly(hf,'shared-key',C('OWN-SHARED-KEY'),{{'tunnels',table.concat(ids[k],',')}},now,App.SHARED_KEY_EVERY)
        break
      end
    end
  end
  local tids={}
  for tid in pairs(probes) do tids[#tids+1]=tid end
  table.sort(tids)
  local signals={}
  local q=H.quality_keep(hf.q,tids)
  for _,tid in ipairs(tids) do
    local p=probes[tid]
    local sid=wg[tid] and wg[tid].active or nil
    local ok=p.ok==true
    local dead=(tonumber(fails[tid]) or 0)+(ok and 0 or 1)>=need or (p.txnorx==true and not ok)
    local o
    q,o=H.quality(q,tid,sid,ok,p.rtt,now,cfg,dead,cset[tid]==true and pending[tid]==nil)
    local f={{'tunnel',tid},{'server',sid},{'loss',o.loss},{'rtt',o.rtt},{'n',o.n},{'carrier',cset[tid]==true}}  -- critic -110 M-4 (see py)
    local function plus(extra) local x={};for i,v in ipairs(f) do x[i]=v end;for _,v in ipairs(extra) do x[#x+1]=v end;return x end
    if o.ev=='degraded' then
      self:say(C('OWN-QUALITY-DEGRADED'),plus({{'fail_loss',cfg.q_fail_loss},{'fail_rtt',cfg.q_fail_rtt},{'switch',math.floor(cfg.q_switch)}}))
    elseif o.ev=='recovered' then
      self:say(C('OWN-QUALITY-RECOVERED'),plus({{'rec_loss',cfg.q_rec_loss},{'rec_rtt',cfg.q_rec_rtt}}))
    end
    if o.force then signals[#signals+1]={tid,'OWN-QUALITY-FAIL',plus({{'hold',cfg.q_hold}})} end
  end
  hf.q=q
  if st.wan=='down' then hf.again=nil end  -- a13-151 (see py)
  local qs=H.quality_keep(hf.qs,tids)
  for _,tid in ipairs(tids) do  -- a13-145 (owner 20.12, see py): no site through a carrier for Q_SITE s = one signal per run
    local p=probes[tid]
    local fire
    qs,fire=H.site_due(qs,tid,watched[tid]==true and pending[tid]==nil,p.ok==true,p.noyes,now)
    if (self.lateyes or {})[tid] and type(hf.again)=='table' and hf.again[1]==tid then hf.again=nil end
    fire=H.site_again(hf,tid,wg[tid] and wg[tid].active or nil,cset[tid]==true and pending[tid]==nil,p.ok==true,p.ready,now) or fire  -- a13-151 (see py)
    local had=false
    for _,x in ipairs(signals) do if x[1]==tid then had=true end end
    if fire and not had then
      signals[#signals+1]={tid,'OWN-QUALITY-FAIL',{{'tunnel',tid},{'server',wg[tid] and wg[tid].active or self:ovpn_sid(tid)},{'carrier',true},
        {'hold',H.Q_SITE},{'why','sites'},{'noyes',p.noyes}}}
    end
  end
  hf.qs=qs
  self.lateyes=nil
  local tp={}
  if type(hf.tp)=='table' then for k,v in pairs(hf.tp) do tp[k]=v end end
  local run=type(tp.run)=='table' and tp.run or nil
  if run~=nil then
    local text=E.read_file(self:r(App.TPUT_FILE))
    local res=H.tput_parse(text)
    local t0=type(run.t0)=='number' and run.t0 or now
    if res~=nil or now-t0<0 or now-t0>math.floor(cfg.tput_timeout)+App.TPUT_GRACE then
      local cand={run.tid,run.sid,run.dev}
      local rx1,rx0=self:dev_rx(run.dev or ''),run.rx0
      local rx=nil
      if type(rx1)=='number' and type(rx0)=='number' and rx1>=rx0 then rx=rx1-rx0-math.floor(tonumber((res or {}).bytes) or 0) end
      local v=H.tput_judge(res,cfg,rx)
      local confirmed
      tp,confirmed=H.tput_after(tp,cand,v,now)
      self:event(string.format('tput %s %s v=%s rate=%s why=%s',tostring(cand[1]),tostring(cand[2]),v.v,
        v.rate~=nil and string.format('%d',v.rate) or 'None',v.why))
      if v.v=='unknown' then self:say_hourly(hf,'tput-unknown',C('OWN-TPUT-UNKNOWN'),{{'tunnel',cand[1]},{'why',v.why}},now) end
      if confirmed and wg[cand[1]]~=nil and wg[cand[1]].active==cand[2] then
        signals[#signals+1]={cand[1],'OWN-TUNNEL-SLOW',{{'tunnel',cand[1]},{'server',cand[2]},{'rate',v.rate},
          {'limit',math.floor(cfg.tput_rate)},{'why',v.why}}}
      end
      os.remove(self:r(App.TPUT_FILE))
    end
  else
    local cands={}
    for _,tid in ipairs(carriers) do
      local dv=wg[tid].dev  -- only OUR WireGuard devices (never a WAN device, see py)
      if probes[tid]~=nil and probes[tid].ok==true and pending[tid]==nil and type(dv)=='string' and string.match(dv,'^ovw%d%d?$') then
        cands[#cands+1]={tid,wg[tid].active,dv}
      end
    end
    local c=H.tput_due(tp,now,cfg,cands)
    if c~=nil then
      if self:tput_start(c) then tp.run={tid=c[1],sid=c[2],dev=c[3],t0=now,rx0=self:dev_rx(c[3])} end
      tp.last,tp.rr=now,c[1]  -- a start that failed is tried again after tput_every s, never every tick (see py)
    end
  end
  hf.tp=tp
  local ctl=#signals>0 and self:ctl_cfg() or nil
  for _,sg in ipairs(signals) do
    local tid,key,f=sg[1],sg[2],sg[3]
    local sites=false
    for _,x in ipairs(f) do if x[1]=='why' and x[2]=='sites' then sites=true end end
    if probes[tid]~=nil and probes[tid].force~=nil then  -- a13-151: one signal per tunnel and tick (see py)
    elseif probes[tid]~=nil and probes[tid].ok==true and Ctl.signal_target(model,st,tid,now,ctl)==nil
      and not (sites and Ctl.signal_other(model,st,tid,probes,self.settings.provider_failover==1)) then  -- a13-153 (see py)
      -- a12-110 golden3 H-2: nothing to change to - no signal, only the report (see py)
      local x={}
      for i,v in ipairs(f) do x[i]=v end
      x[#x+1]={'signal','none'}
      self:say(C(key),x)
    elseif probes[tid]~=nil and probes[tid].ok==true then
      local sig,allowed=H.signal_take(hf.sig,now,cfg.signal_max)
      hf.sig=sig
      if key=='OWN-TUNNEL-SLOW' or allowed then
        local x={}
        for i,v in ipairs(f) do x[i]=v end
        x[#x+1]={'signal',allowed and 'yes' or 'held'}
        self:say(C(key),x)
      end
      if allowed then
        local p={}
        for k,v in pairs(probes[tid]) do p[k]=v end
        p.force=key  -- a12-110 golden3 H-2: the tunnel works - the probe stays ok (see py)
        probes[tid]=p
      else
        self:say_hourly(hf,'signal-held',C('OWN-SIGNAL-HELD'),{{'tunnel',tid},{'why',key},{'used',#sig},
          {'limit',math.floor(cfg.signal_max)}},now)
        if sites and H.spent_ok(hf.sp,now) and Ctl.signal_other(model,st,tid,probes,self.settings.provider_failover==1) then  -- a13-158: the limit never holds the way out (see py)
          local p={}
          for k,v in pairs(probes[tid]) do p[k]=v end
          p.force,p.spent=key,true
          probes[tid]=p
        end
      end
    end
  end
  self.sigsite={};self.sigback=nil  -- a13-151 (see py)
  for _,sg in ipairs(signals) do  -- a13-145 (Codex 145 r2 H2, see py): a site signal not issued gives its try back
    local site=false
    for _,v in ipairs(sg[3]) do if v[1]=='why' and v[2]=='sites' then site=true end end
    local p=probes[sg[1]]
    if site and not (type(p)=='table' and p.force==sg[2]) then hf.qs=H.site_uncount(hf.qs,sg[1]) elseif site then self.sigsite[sg[1]]=p.spent==true and 'spent' or false;if p.spent==true then self.spent=sg[1] end end
  end
  return probes
end

-- a13-130 judge of a tunnel's liveness (see py judge_tick / judge_start / judge_collect)
local function jcopy(p) local q={} for k,v in pairs(p) do q[k]=v end return q end
function App:judge_tick(probes,items,info,kpeers,now,wan_down,carriers,pair_reserves)  -- (see py judge_tick)
  self.jrx=self.jrx or {}
  self.jjob=self.jjob or {}
  self.jres=self.jres or {}
  self.jlast=self.jlast or {}
  self.jwait=self.jwait or {}
  self.jlate=self.jlate or {}
  local out={}
  for k,v in pairs(probes) do out[k]=v end
  for tid,kp in pairs(kpeers or {}) do
    local h=self.jrx[tid]
    local idn=App.judge_key_of(kp)  -- a13-137 C8: the measurement identity (see py)
    local rx=type(kp)=='table' and kp.rx or nil
    if h==nil or h.id~=idn or type(rx)~='number' or (#h.pts>0 and rx<h.pts[#h.pts][2]) then h={id=idn,pts={}} end
    if type(rx)=='number' then
      local keep={}
      for _,x in ipairs(h.pts) do if now-x[1]<=12 then keep[#keep+1]=x end end
      if #h.pts==0 or h.pts[#h.pts][2]~=rx then h.still=now end  -- a13-150 M1 (see py)
      keep[#keep+1]={now,rx}
      h.pts=keep
    end
    self.jrx[tid]=h
  end
  if wan_down then  -- trio R5/R6: a result across a WAN outage proves nothing, the running check too (see py)
    self.jres={};self.jwait={}
    self.jrx={}  -- a13-137 C9: the RX window too (see py)
    for _,job in pairs(self.jjob) do self.jlate[#self.jlate+1]=job.path end
    self.jjob={}
  end
  local keys,known={},{}
  for _,it in ipairs(items) do
    local kp=type(kpeers)=='table' and kpeers[it[1]] or nil
    local kk=App.judge_key_of(kp)
    keys[it[1]]=tostring(it[2])..'#'..tostring(kk)  -- a13-137 C8 (see py)
    known[it[1]]=kk~=nil
  end
  self.jdns=self.jdns or {}
  -- a13-142 F1: the readiness map learns addresses too - only a known judge key that differs drops an entry (see py)
  for tid,entry in pairs(self.jdns) do if known[tid] and keys[tid]~=entry.key then self.jdns[tid]=nil end end
  for tid,job in pairs(self.jjob) do  -- trio R4: a check of an older device / peer frees the slot (see py)
    if keys[tid]~=job.key then self.jjob[tid]=nil;self.jlate[#self.jlate+1]=job.path end
  end
  self:judge_collect(now)
  for tid,p in pairs(probes) do  -- trio R4: an OpenVPN CARRIER alive by its bytecount = alive by its traffic (see py)
    if keys[tid]==nil and carriers[tid] and type(p)=='table' and p.ok==true and p.passive then
      local q=jcopy(p);q.nocap=true;q.judged='traffic';out[tid]=q
    end
  end
  local due={}
  for _,it in ipairs(items) do
    local tid,dev=it[1],it[2]
    local p=out[tid]
    local key=keys[tid]
    if type(p)=='table' and p.ok==true and not p.passive then
      self.jres[tid]=nil;self.jwait[tid]=nil  -- the ping answered: the earlier suspicion is void, its running job too (see py)
      local job=self.jjob[tid]
      if job~=nil then self.jjob[tid]=nil;self.jlate[#self.jlate+1]=job.path end
    elseif type(p)=='table' then
      local pts={}
      for _,x in ipairs((self.jrx[tid] or {}).pts or {}) do if now-x[1]<=10.5 then pts[#pts+1]=x end end
      local rx10=nil
      if #pts>=2 and pts[#pts][1]-pts[1][1]>=5 then rx10=pts[#pts][2]-pts[1][2] end
      local r=self.jres[tid]
      local fresh=nil
      if r~=nil and r.key==key and now-r.t>=0 and now-r.t<Judge.WEB_FRESH then fresh=r end
      local ti=type(info)=='table' and type(info.tunnels)=='table' and info.tunnels[tid] or {}
      local wan=nil
      if wan_down then wan=false end  -- trio 07.12 (Codex F03): «wan_down and false or nil» was always nil
      local still=fresh and (self.jrx[tid] or {}).still or nil  -- a13-150 M1 (see py)
      local j=Judge.judge({ping=false,rx10=rx10,hs_age=ti.hs_age,txnorx=p.txnorx==true,sites=fresh and fresh.sites or nil,wan=wan,
        quiet=still and now-still or nil,age=still and now-fresh.t or nil})
      if fresh~=nil and (j.why=='sites' or j.why=='address') and not fresh.said then
        local w=fresh.sites
        local fields={{'tunnel',tid},{'answered',w.ok},{'asked',w.asked},{'net',w.net},{'rx_ten',rx10}}
        if w.cache_hits then fields[#fields+1]={'cache_hits',w.cache_hits} end
        if j.why=='address' then fields[#fields+1]={'addresses',w.addr_net} end
        fresh.said=self:probe_note(j.verdict=='alive' and C('OWN-WEB-CONFIRM-ALIVE') or C('OWN-WEB-CONFIRM-DEAD'),
          fields)
      end
      local seen=self.jlast[tid]
      if seen~=nil and seen[1]~=key then seen=nil end
      local partial=j.kind=='partial'
      local renew=(partial or (j.why=='sites' and j.verdict=='alive')) and now-fresh.t>=Judge.WEB_FRESH/2
      local need_x=j.kind=='traffic' and not carriers[tid]  -- trio R11 (see py)
      local w0=self.jwait[tid]  -- all-variants: paced after the wait episode (see py)
      local slow=(need_x or (w0~=nil and now-w0[2]>=Judge.WAIT_MAX)) and seen~=nil and now-seen[2]>=0 and now-seen[2]<Judge.WAIT_MAX
      if slow then need_x=false end
      if (j.need_sites and not slow) or renew or need_x or (j.kind=='traffic' and carriers[tid] and (seen==nil or now-seen[2]>=Judge.TRAFFIC_EVERY)) then
        due[#due+1]={(j.need_sites or renew or need_x) and 0 or 1,seen and seen[2] or -1,carriers[tid] and 0 or 1,tid,dev,key,it[4]}
      end
      if j.verdict=='alive' or j.verdict=='dead' or j.why=='wan' then self.jwait[tid]=nil end
      if j.verdict=='alive' and j.kind=='active' then
        local q=jcopy(p);q.ok=true;q.judged=j.why;q.passive=nil;q.txnorx=nil
        if j.why=='sites' then q.web_age=now-fresh.t end  -- trio R7 (see py)
        out[tid]=q
      elseif j.verdict=='alive' and carriers[tid] then
        local q=jcopy(p);q.ok=true;q.passive=true;q.nocap=true;q.judged='traffic';out[tid]=q
      elseif partial and carriers[tid] then
        self.jwait[tid]=nil
        local q=jcopy(p);q.ok=true;q.passive=true;q.nocap=true;q.judged='sites-partial';out[tid]=q
      elseif j.verdict=='dead' then
        local q=jcopy(p);q.ok=false;q.judged='dead';q.passive=nil;q.nocap=nil;out[tid]=q
      elseif j.verdict=='unknown' and j.why~='wan' and (partial or j.need_sites or self.jjob[tid]~=nil) then
        local w0=self.jwait[tid]
        if w0==nil or w0[1]~=key or w0[2]>now then w0={key,now};self.jwait[tid]=w0 end
        if now-w0[2]<Judge.WAIT_MAX then local q=jcopy(p);q.wait_sites=true;out[tid]=q end
      end
    end
  end
  if #due>0 then
    local busy={}
    for _,job in pairs(self.jjob) do busy[job.slot or 'main']=true end
    table.sort(due,function(x,y)
      for i=1,3 do if x[i]~=y[i] then return x[i]<y[i] end end
      return tostring(x[4])<tostring(y[4])
    end)
    for _,d in ipairs(due) do
      local tid=d[4]
      local slot=pair_reserves and pair_reserves[tid] and 'reserve' or 'main'
      if not busy[slot] and self.jjob[tid]==nil and self:judge_start(tid,d[5],d[6],now,slot,d[7]) then
        busy[slot]=true
        self.jlast[d[4]]={d[6],now}
        local q=out[d[4]]
        if type(q)=='table' and q.ok~=true and not q.wait_sites then
          local w0=self.jwait[d[4]]
          if w0==nil then w0={d[6],now};self.jwait[d[4]]=w0 end
          if now-w0[2]<Judge.WAIT_MAX then q=jcopy(q);q.wait_sites=true;out[d[4]]=q end
        end
      end
    end
  end
  return out
end

-- a13-162: the big packet check of every carrier (see py watch_big)
function App:watch_big(probes,items,carriers,srv,scope,now,wan_down)
  if self.wb==nil or wan_down then
    for _,job in pairs((self.wb or {}).job or {}) do self:watch_drop(job.path) end
    local keep,some={},false  -- a13-164: what was lossy stays watched past the outage (see py)
    for tid,st in pairs(((self.wb or {}).book or {}).tun or {}) do
      if st.bad or st.watch then keep[tid]=W.carried(st);some=true end
    end
    self.wb={book=some and {tun=keep} or {},job={}}
    if wan_down then return probes end
  end
  local book,job=self.wb.book,self.wb.job
  local hold={};self.wb.hold=hold  -- a13-164 (see py)
  local done={}
  for tid in pairs(job) do done[#done+1]=tid end
  table.sort(done)
  for _,tid in ipairs(done) do
    local j=job[tid]
    local text=E.read_file(j.path)
    if text~=nil then
      self:watch_drop(j.path);job[tid]=nil
      if j.key==srv[tid] then
        local act=W.step(book,scope[tid] or tid,tid,j.key,W.parse(text),now)
        if act=='lost' then self:probe_note(C('OWN-BIG-PACKET-LOST'),{{'tunnel',tid},{'server',j.key}})
        elseif act=='path' then self:probe_note(C('OWN-BIG-PACKET-PATH'),{{'tunnel',tid},{'minutes',math.floor(W.SUSPEND/60)}}) end
      end
    elseif now-j.start>W.BIG_TMO+12 or now<j.start then
      self:watch_drop(j.path);job[tid]=nil
    end
  end
  for tid,st in pairs(book.tun or {}) do  -- a13-164: the country of another server says nothing (see py)
    if type(srv[tid])~='string' or st.key~=W.server(srv[tid]) then st.loc=nil end
  end
  local out={}
  for k,v in pairs(probes) do out[k]=v end
  for _,it in ipairs(items) do
    local tid,dev=it[1],it[2]
    local p,key,sc=out[tid],srv[tid],scope[tid] or tid
    if type(key)=='string' and type(p)=='table' and p.ok==true then
      book.tun=book.tun or {}
      local st=book.tun[tid]
      local wanted=st~=nil and (st.bad==true or st.watch==true)  -- see py
      local who=W.server(key)
      if st~=nil and st.key~=who and (st.bad==true or st.watch==true) then  -- a13-164: the server after a lossy one (see py)
        st=W.fresh(st,who);st.since=now;book.tun[tid]=st;wanted=true
        if job[tid]~=nil and W.server(job[tid].key)~=who then self:watch_drop(job[tid].path);job[tid]=nil end
      end
      if (carriers[tid] or wanted) and job[tid]==nil and not W.suspended({['until']=book['until']},sc,now) and W.due(st,key,now) then
        if st==nil or st.key~=who then st=W.fresh(st,who);st.since=now;book.tun[tid]=st end
        st.turn=(st.turn or 0)+1
        local path=self:judge_spawn('big-'..tid,W.script(dev,it[4],st.ask or 1,st.turn-1))
        if path~=nil then st.t=now;job[tid]={key=key,start=now,path=path} end
      end
      if W.lost(book,sc,tid,key,now) then
        local q=jcopy(p);q.ok=false;q.judged='dead'
        if p.passive~=true and p.held~=true then q.lossy=true end  -- a13-164: it answered the ping (see py)
        q.passive=nil;q.nocap=nil;out[tid]=q
      end
      if not carriers[tid] and W.unproven(book,sc,tid,key,now) then hold[tid]=true end
    end
  end
  return out
end

function App:watch_hold(probes)  -- a13-164: no automatic move onto a server not yet through the check (see py)
  local out={}
  for k,v in pairs(probes) do out[k]=v end
  for tid in pairs((self.wb or {}).hold or {}) do
    if type(out[tid])=='table' then local q=jcopy(out[tid]);q.ready=false;out[tid]=q end
  end
  return out
end

function App:watch_drop(path)  -- see py _watch_drop
  if os.remove(path) then os.remove(path..'.tmp');return end
  self.jlate=self.jlate or {};self.jlate[#self.jlate+1]=path  -- the child may still run: its .tmp stays (see py)
end

function App:watch_bypass_safe(now)  -- counting never breaks the daemon; its failure is said, not swallowed
  local okb,err=pcall(self.watch_bypass,self,now)
  if not okb then pcall(self.event,self,'watch-bypass '..tostring(err)) end
end

function App:watch_table_drop()
  self.ctx:run({'nft','delete','table','inet',W.NFT_TABLE},nil,nil,5)
  self.wbp_n,self.wbp_last,self.wbp_txt,self.wbp_failed=nil,nil,nil,nil
end

-- a13-162: the LAN packets that leave past the tunnels (see py watch_bypass)
function App:watch_bypass(now)
  if now-(self.wbp_t or -1e9)<W.BYPASS_EVERY and now>=(self.wbp_t or 0) then return end
  self.wbp_t=now
  local list={'nft','list','table','inet',W.NFT_TABLE}
  local rc,out=self.ctx:run(list,nil,nil,5)
  if self:mode()~='on' then
    self.wbp_failed=nil  -- a new run of the mode says its own first failure
    if rc==0 then self:watch_table_drop() end
    return
  end
  local pl=self:net_plan()
  local ins,keep={I.LAN},{}
  for _,x in ipairs(pl.carry or {}) do ins[#ins+1]=x end
  for _,x in ipairs(pl.block or {}) do ins[#ins+1]=x end  -- a13-164: nothing of a blocked network may leave at all
  for _,x in ipairs(pl.direct or {}) do keep[#keep+1]=x end
  for _,x in ipairs(self.settings.local_ifaces or {}) do if type(x)=='string' then keep[#keep+1]=x end end
  local text=W.nft_setup(ins,keep,self.wan_devs)
  local n=nil
  if rc==0 and self.wbp_txt==text then n=W.nft_count(out,string.find(text,'hv_ov_bypass_wan',1,true)~=nil) end
  if n==nil then
    local rcl,_o,err=self.ctx:run({'nft','-f','/dev/stdin'},text,nil,5)  -- the router has no /dev/stdin and nft 0.9.6 reads '-' from it: E.STDIN_REF is replaced by a file
    local okrc=rcl==0
    if not okrc and not self.wbp_failed then  -- a13-164: said once per streak of failures (see py)
      local first=string.match(string.match(tostring(err or ''),'^%s*(.-)%s*$') or '','^[^\n]*')
      self:probe_note(C('OWN-BYPASS-OFF'),{{'rc',rcl},{'error',string.sub(first~='' and first or '-',1,160)}})
    end
    self.wbp_failed=not okrc
    self.wbp_n=nil
    if okrc then self.wbp_last,self.wbp_txt=0,text else self.wbp_last,self.wbp_txt=nil,nil end  -- see py
    return
  end
  self.wbp_n=n
  if self.wbp_last~=nil and n>self.wbp_last and (self.wbp_said==nil or now-self.wbp_said>=W.BYPASS_SAY or now<self.wbp_said) then
    self.wbp_said=now
    self:probe_note(C('OWN-BYPASS-SEEN'),{{'packets',n-self.wbp_last}})
  end
  self.wbp_last=n
end

function App.judge_idn(t,s,st)  -- a13-137 C8: peer key + server + endpoint + connection generation (see py judge_idn)
  local function rs(d)
    local v=type(d)=='table' and type(d.restarts)=='table' and d.restarts[t.id] or nil
    return type(v)=='number' and v or nil
  end
  -- a13-137 R4-2: the LATEST restart of the main tier and the reserve tier (prov.rst.restarts) (see py)
  local pv=type(st)=='table' and type(st.prov)=='table' and st.prov or nil
  local a,b=rs(st),rs(pv and pv.rst or nil)
  local r=(a and b) and math.max(a,b) or a or b
  return table.concat({tostring(s.pub),tostring(t.active),tostring(s.host),tostring(s.port),
    type(r)=='number' and string.format('%.3f',r) or '-'},'|')
end
function App.judge_key_of(kp)  -- (see py judge_key_of)
  if type(kp)~='table' then return nil end
  if kp.idn~=nil then return kp.idn end
  return kp.pub
end

function App:judge_start(tid,dev,key,now,slot,targets)
  local cached=Judge.dns_known(self.jlast_ip,(self.jdns or {})[tid],key,now)
  local script=Judge.web_script(dev,self.settings.dns_port,nil,cached,nil,targets)
  local path=self:judge_spawn(tid,script)
  if path==nil then return false end
  self.jjob[tid]={key=key,start=now,path=path,slot=slot or 'main'}
  return true
end

function App:judge_spawn(tid,script)  -- one site check in the background -> the path of its result file | nil (see py judge_spawn)
  if script==nil or not string.match(tostring(tid),'^[A-Za-z0-9_.-]+$') or #tostring(tid)>31 then return nil end
  self.jseq=(self.jseq or 0)%999999+1  -- trio 07.12: every attempt has its own file (see py)
  if self.jsalt==nil then  -- the first check of this process: the leftovers of a killed daemon go (see py)
    local d=string.match(self:r('judge.x'),'^(.*)/[^/]*$')
    local p=d and io.popen("ls -1 '"..string.gsub(d,"'","'\\''").."' 2>/dev/null") or nil
    if p then for n in p:lines() do if string.sub(n,1,6)=='judge.' then os.remove(d..'/'..n) end end;p:close() end
  end
  self.jsalt=self.jsalt or ((os.time()%1000000)..'-'..(string.match(tostring({}),'0x(%x+)') or string.match(tostring({}),'(%x+)$') or '0'))  -- trio R4/R5: unique per process (see py)
  local path=self:r('judge.'..tid..'.'..self.jsalt..'.'..self.jseq)
  local inner=string.gsub(string.gsub(script,'%s+$',''),';$','')
  local body='( { '..inner..'; } > '..path..'.tmp 2>/dev/null; mv -f '..path..'.tmp '..path..' ) >/dev/null 2>&1 &\n'
  local rc=self.ctx:run({'sh','-s'},body,nil,5)
  if rc~=0 then return nil end
  return path
end

function App:judge_collect(now)
  self.jlate=self.jlate or {}
  for tid,job in pairs(self.jjob or {}) do
    local late=now-job.start>Judge.WEB_TMO+12 or now<job.start
    local text=E.read_file(job.path)
    if text==nil then
      if late then self.jjob[tid]=nil;self.jlate[#self.jlate+1]=job.path end
    else
      os.remove(job.path);os.remove(job.path..'.tmp')
      self.jjob[tid]=nil
      local sites=Judge.web_parse(text)
      if OL.usable(now-job.start,sites) then  -- a13-151 (see py)
        self.jres[tid]={key=job.key,t=job.start,sites=sites,used=false}
        self:online_dns_learn(tid,job.key,text,job.start)
      end
    end
  end
  local keep={}
  for _,p in ipairs(self.jlate) do if not os.remove(p) then keep[#keep+1]=p end end
  while #keep>20 do table.remove(keep,1) end
  self.jlate=keep
end

-- a13-137 stage 5 «ИНТЕРНЕТ ВСЕГДА»: the readiness map (see py online_tick / ov_online) ---------------------------------------------------
function App:judge_rx10(tid,now)  -- (see py judge_rx10)
  local pts={}
  for _,x in ipairs(((self.jrx or {})[tid] or {}).pts or {}) do if now-x[1]<=10.5 then pts[#pts+1]=x end end
  if #pts>=2 and pts[#pts][1]-pts[1][1]>=5 then return pts[#pts][2]-pts[1][2] end
  return nil
end

function App:online_ovpn_idn(tid,dev)  -- (see py)
  local t=(self.ov or {})[tid]
  local host=t~=nil and type(t.hosts)=='table' and t.hosts[dev] or nil
  local proc=t~=nil and type(t.procs)=='table' and t.procs[dev] or nil  -- a13-137 R3-2: + the process's pid (see py)
  local pid=type(proc)=='table' and (proc.pid or (type(proc.p)=='table' and proc.p.pid)) or nil
  return 'ovpn|'..tostring(dev)..'|'..(type(host)=='string' and host or '')..'|'..(type(pid)=='number' and string.format('%d',pid) or '')
end

function App.online_failed(probes)  -- the map failed this tick: no map = no move; Nano D6: a held member keeps stamp's form (see py)
  for _,p in pairs(probes or {}) do if type(p)=='table' and p.held~=true then p.ready=false end end
  return probes
end
function App:online_dns_learn(tid,key,text,start)  -- a13-142 F1 (see py online_dns_learn)
  self.jdns=self.jdns or {}
  local entry=self.jdns[tid]
  Judge.dns_forget(text,entry,key)
  self.jlast_ip=self.jlast_ip or {}  -- a13-150 F16: of any tunnel (see py)
  for line in string.gmatch(text,'[^\n]+') do if string.sub(line,1,2)=='N ' then self.jlast_ip[string.sub(line,3)]=nil end end
  local learned=Judge.dns_learn(text,start)
  if next(learned) then
    if entry==nil or entry.key~=key then entry={key=key,hosts={}};self.jdns[tid]=entry end
    for host,x in pairs(learned) do entry.hosts[host]=x;self.jlast_ip[host]=x end
  end
end

function App:pin_case(model,st,probes,tid,now)  -- a13-150 F16 (see py)
  local c={}
  for _,x in ipairs(type(model)=='table' and model.channels or {}) do if x.role=='pair' then c=x;break end end
  local mem=type(c.reserve)=='table' and c.reserve.members or {}
  local s=type(st)=='table' and st or {}
  if contains(mem,c.active) then s=type(s.prov)=='table' and type(s.prov.rst)=='table' and s.prov.rst or {} end
  local p=(probes or {})[c.active]
  local n=type(s.fails)=='table' and tonumber(s.fails[c.active]) or 0
  return Judge.dns_fresh(self.jlast_ip,now)<Judge.SITE_QUORUM and contains(mem,tid) and not (type(p)=='table' and p.ok==true) and n>=self.settings.fails_needed
end

function App:online_tick(probes,items,kpeers,now,wan_down,carriers,ovdevs,model,st)  -- (see py online_tick)
  self.omap=self.omap or OL.new()
  self.ojob=self.ojob or {}
  self.jlate=self.jlate or {}
  local m,c,jobs=self.omap,OL.cfg(self.settings),self.ojob
  local tunnels={}
  for _,t in ipairs(type(model)=='table' and model.tunnels or {}) do if type(t)=='table' and t.id~=nil then tunnels[t.id]=t end end
  local servers={}
  for _,x in ipairs(type(model)=='table' and model.servers or {}) do if type(x)=='table' and x.id~=nil then servers[x.id]=x end end
  local tun,tids={},{}
  for _,it in ipairs(items) do
    local idn=App.judge_key_of(type(kpeers)=='table' and kpeers[it[1]] or nil)
    local t=tunnels[it[1]]
    if idn==nil and t~=nil and t.active~=nil and servers[t.active]~=nil then
      idn=App.judge_idn(t,servers[t.active],st)  -- no handshake read yet: the identity from the model + the restart generation (see py)
    end
    if idn~=nil then tun[it[1]]={it[2],idn,(tunnels[it[1]] or {}).active};tids[#tids+1]=it[1] end
  end
  local ov={}
  for tid in pairs(ovdevs or {}) do ov[#ov+1]=tid end
  table.sort(ov)
  self.jrx=self.jrx or {}
  for _,tid in ipairs(ov) do
    if tun[tid]==nil then
      tun[tid]={ovdevs[tid],self:online_ovpn_idn(tid,ovdevs[tid]),nil};tids[#tids+1]=tid
      if not wan_down then  -- a13-137 F2: the OpenVPN device's RX window from its own counter (see py)
        local rx=self:dev_rx(ovdevs[tid])
        local h=self.jrx[tid]
        if h==nil or h.id~=tun[tid][2] or rx==nil or (#h.pts>0 and rx<h.pts[#h.pts][2]) then h={id=tun[tid][2],pts={}} end
        if rx~=nil then
          local keep={}
          for _,x in ipairs(h.pts) do if now-x[1]<=12 then keep[#keep+1]=x end end
          keep[#keep+1]={now,rx}
          h.pts=keep
        end
        self.jrx[tid]=h
      end
    end
  end
  table.sort(tids)
  if wan_down then
    OL.wan_down(m)
    for _,job in pairs(jobs) do self.jlate[#self.jlate+1]=job.path end
    self.ojob={};jobs=self.ojob
  end
  local pact
  for _,x in ipairs(type(model)=='table' and model.channels or {}) do if x.role=='pair' then pact=x.active;break end end
  local cp=pact and (probes or {})[pact] or nil
  local dark=not (type(cp)=='table' and cp.ok==true)  -- a13-151 (see py)
  for tid,job in pairs(jobs) do  -- (1) the map's own checks
    local late=now-job.start>OL.JOB_MAX or now<job.start
    local cur=tun[tid]
    local text=E.read_file(job.path)
    if text==nil then
      if late or cur==nil or cur[2]~=job.idn then jobs[tid]=nil;self.jlate[#self.jlate+1]=job.path end
    else
      os.remove(job.path);os.remove(job.path..'.tmp')
      jobs[tid]=nil
      local sites=Judge.web_parse(text,job.only)
      local proven=job.pin==true and Judge.addr_proven(text)
      if not dark and carriers[tid] and cur~=nil and cur[2]==job.idn and late and OL.usable(now-job.start,sites,job.only,proven) then self.lateyes=self.lateyes or {};self.lateyes[tid]=true end  -- a13-151 (see py)
      if cur~=nil and cur[2]==job.idn and (OL.usable(now-job.start,sites,job.only,proven,dark) or (sites==nil and not late)) then  -- a13-151 (see py)
        if sites~=nil then self:online_dns_learn(tid,tostring(cur[1])..'#'..tostring(cur[2]),text,job.start) end  -- a13-142 F1 (see py)
        OL.note(m,tid,tid,cur[3],cur[2],job.only~=nil and 'light' or 'full',sites,self:judge_rx10(tid,now),job.start,
          proven)
      end
    end
  end
  for tid,r in pairs(self.jres or {}) do  -- the judge's own six-site results count too (see py)
    local cur=tun[tid]
    if cur~=nil and not r.omap and r.key==tostring(cur[1])..'#'..tostring(cur[2]) then
      r.omap=true
      if OL.usable(now-r.t,r.sites,nil,false,dark) then OL.note(m,tid,tid,cur[3],cur[2],'full',r.sites,self:judge_rx10(tid,now),r.t) end  -- a13-151 (see py)
    end
  end
  OL.prune(m,tids)
  self.jdns=self.jdns or {}
  for tid in pairs(self.jdns) do if tun[tid]==nil then self.jdns[tid]=nil end end  -- a13-142 F1: no longer checked (see py)
  if not wan_down then  -- (2) the due checks (see py)
    local due={}
    for _,tid in ipairs(tids) do
      local x=tun[tid]
      local role=carriers[tid] and 'carrier' or 'reserve'
      local kind=OL.due(m,tid,x[2],role,now,c)
      if kind~=nil and jobs[tid]==nil then
        local e=m.items[tid] or {}
        due[#due+1]={(e.urgent and e.idn==x[2]) and 0 or 1,role=='carrier' and 0 or 1,tid,kind}
      end
    end
    table.sort(due,function(a,b)
      if a[1]~=b[1] then return a[1]<b[1] end
      if a[2]~=b[2] then return a[2]<b[2] end
      if a[3]~=b[3] then return a[3]<b[3] end
      return a[4]<b[4]
    end)
    -- Keep one slot fair under sustained carrier saturation (see Python).
    local best,oldest=nil,nil
    for i,d in ipairs(due) do
      local e=m.items[d[3]] or {}
      local at=(e.idn==tun[d[3]][2] and e.tried) or -1
      if oldest==nil or at<oldest then best,oldest=i,at end
    end
    local occupied=0
    for _ in pairs(jobs) do occupied=occupied+1 end
    if best and #due+occupied>OL.JOBS and (oldest<0 or now-oldest>=c.online_reserve) then
      local row=table.remove(due,best)
      table.insert(due,1,row)
    end
    local n=0
    for _ in pairs(jobs) do n=n+1 end
    for _,d in ipairs(due) do
      if n>=OL.JOBS then break end
      local tid,kind=d[3],d[4]
      local x=tun[tid]
      local only=nil
      if kind=='light' then only=OL.light_site(m,tid) end
      local cached=Judge.dns_known(self.jlast_ip,(self.jdns or {})[tid],tostring(x[1])..'#'..tostring(x[2]),now)
      local pin=only==nil and self:pin_case(model,st,probes,tid,now)
      local path=self:judge_spawn(tid,Judge.web_script(x[1],self.settings.dns_port,nil,cached,only,only==nil and self.settings.probe_targets or nil))  -- a13-152: every full check (see py)
      if path~=nil then
        jobs[tid]={idn=x[2],start=now,path=path,only=only,pin=pin}
        n=n+1
        OL.started(m,tid,tid,x[3],x[2],now,carriers[tid] and 'carrier' or 'reserve')
      end
    end
  end
  local view=OL.view(m,now,c)
  local sig={}
  for _,x in ipairs(view.items) do sig[#sig+1]=tostring(x.key)..'|'..tostring(x.state)..'|'..tostring(x.at) end
  for _,k in ipairs(OL.KEYS) do sig[#sig+1]=k..'='..tostring(c[k]) end  -- a13-137 R11: the shown settings too (see py)
  sig=table.concat(sig,';')
  if sig~=self.osig then
    view.up=now
    local okw,errw=pcall(E.write_json,self:r('ready.json'),view,false)
    if okw then self.osig=sig  -- a13-137 R5: remembered only once written (see py)
    else self.osig=nil;self:usb_internal('ready',errw) end
  end
  local idns={}
  for tid,x in pairs(tun) do idns[tid]=x[2] end
  return OL.stamp(probes,m,idns,now,c)
end

function App:rx_window(model,k,failed)
  local out={}
  if #failed==0 then return out end
  local rc,text=self.ctx:run({'wg','show','all','transfer'})
  for _,x in ipairs(failed) do
    local tid,dev=x[1],x[2]
    local s=by_id(model.servers,by_id(model.tunnels,tid).active)
    local xf=s and ((k.transfer or {})[dev] or {})[s.pub] or nil
    local after=nil
    if s and rc==0 then after=K.rx_of(text,dev,s.pub) end
    local w=H.rx_window(xf and xf[1] or nil,after)
    if w~=nil then out[tid]=w end
  end
  return out
end

function App:flush_ev(st)
  local pv=type(st.prov)=='table' and st.prov or {}
  local rs=type(pv.rst)=='table' and pv.rst or nil
  local all={}
  for _,e in ipairs(type(st.ev)=='table' and st.ev or {}) do all[#all+1]=e end
  for _,e in ipairs(rs and type(rs.ev)=='table' and rs.ev or {}) do  -- a12-111: + the reserve tier's events (see py)
    local x={}
    for k,v in pairs(e) do x[k]=v end
    x.tier='reserve'
    all[#all+1]=x
  end
  for _,e in ipairs(all) do
    local ks={}
    for k in pairs(e) do if k~='code' then ks[#ks+1]=k end end
    table.sort(ks)
    local fields={}
    for _,k in ipairs(ks) do
      local v=e[k]
      if type(v)=='table' then v=join(v,',') end
      fields[#fields+1]={k,v}
    end
    self:say(e.code,fields)
  end
  st.ev={}
  if rs then rs.ev={} end
end

-- a12-111 item 31 (stage D): the reserve tier of the pair when the owner chose a reserve provider (see py prov_attach): first step = its
-- WireGuard member only; the kept-up members follow the provider state (prov.up)
function App:prov_attach(full,model,st)
  if PV.reserve_name(full)==nil then return full,model end
  self.prov_primary=PV.primary_name(full)  -- a12-111 (c): the main provider of the per-provider login lists
  local pv=type(st.prov)=='table' and st.prov or {}
  -- a13-119: the reserve waits on its best MEASURED server (never while the reserve carries; see py)
  local rs=type(pv.rst)=='table' and pv.rst or {}  -- a13-149 (Codex r6 #4): nor while it is walked (see py)
  local calm=pv.on~='reserve' and pv.dark==nil and next(type(rs.pending)=='table' and rs.pending or {})==nil
  for _,t in ipairs(full.tunnels or {}) do local n=type(rs.fails)=='table' and rs.fails[t.id] or 0;if type(n)=='number' and n>0 then calm=false end end
  local rank=(calm and type(st.loss)=='table') and st.loss or nil
  if rank~=nil then  -- a13-150 (review 2, R2-5, see py)
    local man=E.read_json(self:p('manual.json'))
    for _,c in ipairs(full.channels or {}) do
      local w=c.role=='pair' and type(man)=='table' and man[c.id] or nil
      if w~=nil and not contains(c.members or {},w) then rank=nil end
    end
  end
  if rank~=nil then  -- a13-150 F9: never a server the reserve's own walk just found dead (see py)
    local bad,r2={},{}
    for _,t in ipairs(full.tunnels or {}) do for x in pairs(type(rs.failed_at)=='table' and rs.failed_at[t.id] or {}) do bad[x]=true end end
    for x in pairs(type(rs.blocked)=='table' and rs.blocked or {}) do bad[x]=true end
    for _,t in ipairs(full.tunnels or {}) do if t.active then bad[t.active]=nil end end
    for x,v in pairs(rank) do if not bad[x] then r2[x]=v end end
    rank=r2
  end
  local f2=PV.attach_reserve(full,self.settings.reserve_keep,self.settings.reserve_plan,rank)
  for _,c in ipairs(f2.channels) do
    local r=(c.role=='pair' and type(c.reserve)=='table') and c.reserve or nil
    if r~=nil then
      local mem={}
      for _,x in ipairs(r.members) do mem[#mem+1]=x end  -- a12-111 (d): its OpenVPN member too (see py)
      if #mem==0 then c.reserve=nil
      else
        r.members=mem
        if not contains(mem,r.primary) then r.primary=mem[1] end  -- a13-119: the reserve's first protocol (variant_first)
        local keep={}
        for _,x in ipairs(r.keep or {}) do if contains(mem,x) then keep[#keep+1]=x end end
        if #keep==0 then keep={mem[1]} end
        r.keep=keep
        local up={}
        for _,x in ipairs(type(pv.up)=='table' and pv.up or {}) do if contains(mem,x) then up[#up+1]=x end end
        if #up==0 then for _,x in ipairs(keep) do up[#up+1]=x end end
        r.up=up
      end
    end
  end
  return f2,App.reserve_held(Mo.hold_view(Mo.effective(f2),Ctl.hold_out(st),self:ovpn_countries()),Ctl.hold_out(st))
end

-- a12-111 item 31: the provider move (do 'tier': one route replace) or the reserve's kept tunnel (do 'keep') (see py prov_move)
function App.reserve_upped(m,st)  -- the reserve's kept-up members of the provider state (see py)
  local pv=type(st.prov)=='table' and st.prov or {}
  local chans={}
  for _,c in ipairs(m.channels) do
    if c.role=='pair' and type(c.reserve)=='table' then
      local c2,r2,up={},{},{}
      for k,v in pairs(c) do c2[k]=v end
      for k,v in pairs(c.reserve) do r2[k]=v end
      for _,x in ipairs(type(pv.up)=='table' and #pv.up>0 and pv.up or c.reserve.keep or {}) do up[#up+1]=x end
      r2.up=up
      c2.reserve=r2
      chans[#chans+1]=c2
    else chans[#chans+1]=c end
  end
  local out={}
  for k,v in pairs(m) do out[k]=v end
  out.channels=chans
  return out
end
function App:reserve_best_kept(full)  -- a13-149 (Codex r6 #4, see py)
  local rdev,want={},{}
  for _,d in ipairs(App.reserve_devs(full)) do rdev[d]=true end
  for _,t in ipairs(full.tunnels or {}) do if rdev[t.dev] then want[t.id]=t end end
  local m=self:model()
  local diff=false
  for _,t in ipairs(m and m.tunnels or {}) do
    local w=want[t.id]
    if w~=nil and w.active~=t.active and contains(t.servers or {},w.active) then t.active=w.active;t.identity=w.identity;diff=true end
  end
  if diff then self:save_model(m) end
end
function App.reserve_held(m,out)  -- a13-149 (Codex r6 #1, see py)
  for _,c in ipairs(m.channels or {}) do
    local h=c.role=='pair' and type(c.reserve)=='table' and Mo.hold_of(c) or nil
    if h~=nil and not (out or {})[c.id] then
      local ents={}
      for i,e in ipairs(m.openvpn or {}) do
        local home=false
        if type(e)=='table' and contains(c.reserve.members or {},e.id) then
          for _,x in ipairs(e.servers or {}) do if type(x)=='table' and x.country==h.country then home=true end end
        end
        if home then
          local e2={}
          for k,v in pairs(e) do e2[k]=v end
          e2.countries={h.country}
          e=e2
        end
        ents[i]=e
      end
      local m2={}
      for k,v in pairs(m) do m2[k]=v end
      m2.openvpn=ents
      m=m2
    end
  end
  return m
end
function App:dns_follow(st,lanes)  -- a13-152: the module DNS follows the provider move in the same tick (see py)
  local m=self.moved
  self.moved=nil
  if m==nil then return end
  local _f,m2=self:prov_attach(m,Mo.effective(m),st)
  self:dns_ensure(Mo.hold_view(m2,Ctl.hold_out(st),self:ovpn_countries()),lanes)
end
function App:wan_seen(probes)  -- a13-152: a tunnel that answers in two ticks running = the line is there (see py)
  for _,p in pairs(probes) do  -- a13-164 (see py)
    if type(p)=='table' and p.lossy==true then self.wan_thru=(self.wan_thru or 0)+1;return true end
  end
  local up=self:wan_up()
  local through=false
  for tid,p in pairs(probes) do
    if type(p)=='table' and p.ok==true and p.passive~=true and p.held~=true and p.skip~=true and (type(p.rtt)=='number' or self.ov[tid]~=nil) then through=true end
  end
  if up or not through then self.wan_thru=0 else self.wan_thru=(self.wan_thru or 0)+1 end
  if self.wan_thru>=2 then return true end
  return up
end
function App:prov_move(full,act,st,now,cfg)
  local m2=full
  if act['do']=='tier' then m2=Mo.switch_tier(full,act.channel,act.tunnel) end
  local m3=App.reserve_upped(m2,st)
  for _,x in ipairs(act['do']=='keep' and type(act.down)=='table' and act.down or {}) do  -- a13-149 (Codex r6 #2 / r7 #2, see py)
    local t=self.ov[x]
    if t~=nil and (t.dev~=nil or t.job~=nil) then self:ovdown(t,now);self.ovjob[x]=nil end
  end
  local hs=nil
  if act['do']=='tier' and act.tier=='reserve' then hs=math.max(self.settings.handshake_wait,RESERVE_HS_WAIT) end  -- a13-119 (see py prov_move)
  -- a13-122: the device of the reserve member is ready for the wait (see py prov_move)
  local radd=nil
  if act['do']=='tier' and act.tier=='reserve' then
    radd={};for _,t in ipairs(m3.tunnels or {}) do if t.id==act.tunnel then radd[#radd+1]=t.dev end end
  end
  local adevs=Mo.others_async(m3,act.tunnel)
  if act.forced==true then for _,t in ipairs(m3.tunnels or {}) do if t.id==act.tunnel then adevs[#adevs+1]=t.dev end end end  -- a13-150 F10 (see py)
  local res=self:converge(m3,self:want(m3),'switch',nil,adevs,hs,radd)
  local ok=res~=nil and res.phase=='COMMITTED'
  self.prov_ok=ok
  if ok and act['do']=='tier' then self:save_model(m3);self.moved=m3 end
  if ok and act['do']=='tier' and act.tier=='reserve' and type(st.prov)=='table' then st.prov.try_to=nil end  -- a13-150 (Codex r4 B1, see py)
  if ok and act['do']=='tier' and act.tier=='primary' and act.why~='hold' and act.lane~=true then
    self:reserve_wait_drop(m3,act.channel,(by_id(full.channels or {},act.channel) or {}).active)  -- a13-150 (review 2, R2-3; Codex r3 A1, see py)
  end
  if act.quiet then return st end
  local fields={}
  for _,k in ipairs({'channel','tunnel','tier','why','from_provider','to_provider','tried','seconds','seconds_on_reserve','stable_s','after','silent'}) do  -- a13-146 (Codex r1 L1): + silent
    if act[k]~=nil then fields[#fields+1]={k,act[k]} end
  end
  local frm=act.from
  if frm==nil then for _,c in ipairs(full.channels) do if c.id==act.channel then frm=c.active end end end
  fields[#fields+1]={'from',frm}
  fields[#fields+1]={'to',act.tunnel}  -- 203: from / to (see py)
  fields[#fields+1]={'phase',res and res.phase or nil}
  self:say(act.code,fields)
  return st
end

function App:gate(boot)
  local allow=G.effective_allow(E.read_json(self:p('gate-allow.json')))  -- a72c B1: shipped values + the owner's file
  local f=self:gate_facts()
  local g=G.check(f,allow,boot)
  g.unread=f.unread or {}
  if not boot then  -- a12-108 fw: the enable on a firmware the module is not verified for is refused with THAT code first (see py)
    local fw=self:fw_check('enable')
    if fw.state=='incompatible' then
      local rs={fw.code}
      for _,x in ipairs(g.reasons or {}) do if x~=fw.code then rs[#rs+1]=x end end
      g.ok,g.code,g.reasons=false,fw.code,rs
    end
  end
  return g
end

-- a12-108 fw: THE FIRMWARE COMPATIBILITY CHECK of the module (see py App.fw_facts .. fw_view; the record <conf>/fw-compat.json)
App.FW_STATE='fw-compat.json'
App.FW_UPGRADE='fw-upgrade.json'
App.FW_BY={boot=true,install=true,enable=true,owner=true}
App.FW_CMP={'state','code','why','changed','relevant','facts','allow'}
local function fw_txt(s)
  if type(s)~='string' then return nil end
  s=string.match(s,'^%s*(.-)%s*$')
  if s=='' or #s>120 or not string.match(s,'^[%w,%._%+~%-]+$') then return nil end
  return s
end
function App:fw_facts()
  local unread={}
  local root=self.root or ''
  local f={}
  for _,kp in ipairs({{'board','/tmp/sysinfo/board_name'},{'firmware','/etc/glversion'},{'build','/etc/version.build'},
                      {'kernel','/proc/sys/kernel/osrelease'}}) do
    f[kp[1]]=fw_txt(read_fact(root..kp[2],kp[1],unread))
  end
  if read_fact(root..'/etc/init.d/vpn-client','init_sha256',unread)~=nil then
    local rc,out=self.ctx:run({'sha256sum',root..'/etc/init.d/vpn-client'})
    f.init_sha256=rc==0 and string.match(out or '','^(%x+)') or nil
    if f.init_sha256==nil then unread[#unread+1]='init_sha256' end
  elseif not contains(unread,'init_sha256') then
    f.init_sha256=G.ABSENT
  end
  f.tools={wg=which('wg'),nft=which('nft'),proto=exists(root..'/lib/netifd/proto/wireguard.sh')}
  table.sort(unread)
  f.unread=unread
  return f
end
function App:fw_state()
  local s=E.read_json(self:p(App.FW_STATE))
  if type(s)=='table' then return s end
  return nil
end
function App:fw_check(by)
  if not App.FW_BY[by] then by='boot' end
  local f=self:fw_facts()
  local old=self:fw_state() or {}
  local seen=nil
  if type(old.facts)=='table' then
    seen={}
    for _,k in ipairs(G.FP_KEYS) do if type(old.facts[k])=='string' then seen[k]=old.facts[k] end end
  end
  local allow=G.effective_allow(E.read_json(self:p('gate-allow.json')))
  local used=E.ro_exists(self:p('mode.json'))
  local r=G.fw_compat(f,allow,seen,used)
  local fp={}
  for _,k in ipairs(G.FP_KEYS) do fp[k]=f[k] end
  local prev=nil
  if #r.changed>0 then
    prev={}
    for _,k in ipairs(G.FP_KEYS) do prev[k]=seen[k] end
  elseif type(old.prev)=='table' then prev=old.prev end
  local st={v=1,state=r.state,code=r.code,why=r.why,changed=r.changed,relevant=r.relevant,facts=fp,prev=prev or json.null,
    allow=allow.boards,by=by,t=math.floor(self.ctx:wall())}
  local new=false
  for _,k in ipairs(App.FW_CMP) do
    local o=old[k]
    if k=='facts' and type(o)=='table' then  -- a null of the Python writer is no value (see py: None)
      local n={}
      for _,x in ipairs(G.FP_KEYS) do if type(o[x])=='string' then n[x]=o[x] end end
      o=n
    end
    if not deep_eq(st[k],o) then new=true end
  end
  if new then pcall(E.write_json,self:p(App.FW_STATE),st,true) end  -- the verdict still answers; the next check writes it again
  local quiet=r.state=='ok' and old.state=='changed-ok' and (by=='boot' or by=='enable')  -- see py
  if (new and not quiet) or by=='owner' or by=='install' then
    local fields={{'by',by},{'board',fp.board or '-'},{'firmware',fp.firmware or '-'},{'build',fp.build or '-'},{'kernel',fp.kernel or '-'}}
    if #r.changed>0 then
      fields[#fields+1]={'changed',table.concat(r.changed,',')}
      fields[#fields+1]={'prev',(seen and seen.firmware) or '-'}
    end
    if #r.why>0 then
      fields[#fields+1]={'why',table.concat(r.why,',')}
      fields[#fields+1]={'relevant',r.relevant}
    end
    self:say(r.code,fields)
  end
  self:fw_upgrade_note()
  return r
end
function App:fw_upgrade_note()
  local u=E.read_json(self:p(App.FW_UPGRADE))
  if u==nil then return end
  if type(u)~='table' then u={} end
  local function word(v) if type(v)=='string' and string.match(v,'^[a-z%-]+$') and #v<=20 then return v end;return '-' end
  if u.ok==true then
    self:say(C('OWN-FW-UPGRADE-PREPARED'),{{'how',word(u.how)},{'mode',word(u.mode)},{'t',u.t}})
  else
    self:say(C('OWN-FW-UPGRADE-UNPREPARED'),{{'why',word(u.why)},{'mode',word(u.mode)},{'t',u.t}})
  end
  pcall(E.replace_durable,self:p(App.FW_UPGRADE),self:p('fw-upgrade.prev.json'))
end
function App:cmd_fwcheck(by) return self:fw_check(by or 'boot').code end
function App:fw_view()
  local s=self:fw_state()
  if s==nil then return nil end
  local function ok(v) if type(v)=='string' and #v<=120 then return v end;return nil end
  local function lst(v)
    local o={}
    if type(v)=='table' then for _,x in ipairs(v) do if type(x)=='string' and #o<8 then o[#o+1]=x end end end
    return setmetatable(o,json.array_mt or {})
  end
  local function fp(v)
    if type(v)~='table' then return json.null end
    local o={}
    for _,k in ipairs(G.FP_KEYS) do o[k]=ok(v[k]) or json.null end
    return o
  end
  local state=(s.state=='ok' or s.state=='changed-ok' or s.state=='incompatible') and s.state or 'incompatible'
  local rel=s.relevant==true
  return {state=state,code=ok(s.code) or json.null,why=lst(s.why),changed=lst(s.changed),relevant=rel,facts=fp(s.facts),prev=fp(s.prev),
    by=ok(s.by) or json.null,t=(type(s.t)=='number' and s.t==math.floor(s.t)) and s.t or json.null,banner=state=='incompatible' and rel}
end

-- The gate while the mode is on (every 30 s) -> nil (keep steering) or the code of the return to GL. Fable F-M3:
-- GATE_CONFIRM consecutive confirmed refusals, GATE_CONFIRM_GAP s apart inside this check, before restore('tick-gate');
-- a good reading ends the check; a refusal resting on an unread fact is VPN-OWN-143: current state and kill switch
-- stay, the next check in 30 s (see py/ov_main)
function App:tick_gate(now)
  if self.gate_t~=nil and now-self.gate_t<30 then return nil end
  self.gate_t=now
  self:wan_mtu_read()  -- stage A (R10)
  local n=0
  while true do
    local g=self:gate(true)
    self:nl_offload()  -- a12-111 stick week 2 (see py; never raises)
    if g.ok then
      self.frozen=false;self.frozen_code=nil  -- Opus 22.11 OP-M4: the gate reads good again - steering resumes
      return nil
    end
    local conf=G.confirmed(g,g.unread)
    if #conf==0 then
      self:say(C('OWN-GATE-UNREADABLE'),{{'facts',join(g.unread,',')},{'reasons',join(g.reasons,',')},{'when','tick'}})
      return nil
    end
    n=n+1
    self:say(conf[1],{{'reasons',join(conf,',')},{'when','tick'},{'confirm',string.format('%d/%d',n,GATE_CONFIRM)}})
    if n>=GATE_CONFIRM then break end
    self.ctx:sleep(GATE_CONFIRM_GAP)
  end
  local code=self:restore('tick-gate')
  if code==C('OWN-RESTORE-GIVEN-UP') or code==C('OWN-FLASH-RO-REFUSED') then return nil end  -- a12-107 critic M-2  -- Opus 22.11 OP-H1: returns are paused - keep steering
  -- GL cannot take over (damaged copy): stop changing the kernel, keep the kill switch (see py/ov_main)
  if self:mode()~='off' then self.frozen=true;self.frozen_code=code end
  return code
end

-- commands --------------------------------------------------------------------------------------------------------------
-- a12-72e Ф6: one small GL file the import reads -> text | nil (missing, unreadable, larger than limit) - see py
-- Nano p3 D2: UTF-8 like the Python twin (raw.decode('utf-8')); an invalid file is «not read»
function App.utf8_ok(s)
  local i,n=1,#s
  while i<=n do
    local c=s:byte(i)
    local k=c<0x80 and 0 or (c>=0xC2 and c<=0xDF) and 1 or (c>=0xE0 and c<=0xEF) and 2 or (c>=0xF0 and c<=0xF4) and 3 or nil
    if k==nil then return false end
    for j=1,k do
      local d=s:byte(i+j)
      if d==nil or d<0x80 or d>0xBF then return false end
    end
    if k==2 then
      local d=s:byte(i+1)
      if (c==0xE0 and d<0xA0) or (c==0xED and d>0x9F) then return false end
    elseif k==3 then
      local d=s:byte(i+1)
      if (c==0xF0 and d<0x90) or (c==0xF4 and d>0x8F) then return false end
    end
    i=i+k+1
  end
  return true
end

function App:read_small(path,limit)
  limit=limit or 65536
  local f=io.open((self.root or '')..path,'rb')
  if not f then return nil end
  local raw,err=f:read(limit+1)
  f:close()
  if raw==nil then  -- nil + an error = unreadable (a directory, an I/O error) like Python's OSError; nil alone = an empty file
    if err~=nil then return nil end
    return ''
  end
  if #raw>limit or not App.utf8_ok(raw) then return nil end
  return raw
end

-- a12-72e Ф6: the GL files behind the OpenVPN clients and the lanes -> texts for import_gl (see py/ov_main.gl_ovpn_texts)
function App:gl_ovpn_texts(texts)
  local lists,profiles,auth,llists={},{},{},{}
  local function sorted_keys(t) local o={};for k in pairs(t) do o[#o+1]=k end;table.sort(o);return o end
  local lp=I.ovpn_list_paths(texts)
  for _,rule in ipairs(sorted_keys(lp)) do  -- Nano p3 D3: every path checked again right before the read (see py)
    local t=I.read_ok(lp[rule],'list') and self:read_small(lp[rule]) or nil
    if t~=nil then lists[rule]=t end
  end
  local pp=I.ovpn_profile_paths(texts,lists)
  for _,sec in ipairs(sorted_keys(pp)) do
    local t=I.read_ok(pp[sec],'ovpn') and self:read_small(pp[sec]) or nil
    if t~=nil then profiles[sec]=t end
  end
  for _,path in ipairs(I.ovpn_auth_paths(profiles)) do
    local t=I.read_ok(path,'ovpn') and self:read_small(path,1024) or nil
    if t~=nil then auth[path]=t end
  end
  local wlists={}  -- a12-72e merge (s14): the WireGuard tunnels' GL lists (see py)
  local wp=I.wg_list_paths(texts)
  for _,rule in ipairs(sorted_keys(wp)) do
    local t=I.read_ok(wp[rule],'list') and self:read_small(wp[rule]) or nil
    if t~=nil then wlists[rule]=t end
  end
  for _,path in ipairs(I.lane_list_paths(texts)) do
    local t=I.read_ok(path,'lane') and self:read_small(path,App.LANE_LIST_MAX) or nil
    if t~=nil then llists[path]=t end
  end
  local out={}
  for k,v in pairs(texts) do out[k]=v end
  out.ovpn_lists,out.ovpn_profiles,out.ovpn_auth,out.lane_lists,out.wg_lists=lists,profiles,auth,llists,wlists
  return out
end

-- the GL VPN data as it is NOW (uci show + GL's files behind them); only read (see py gl_texts)
function App:prev_secrets()  -- a12-85 (Nano n85ids X1): table | nil (missing) | false (damaged); never an error (see py)
  local ok,v=pcall(E.read_json,self:p('secrets.json'))
  if not ok then return false end
  return v
end
function App:gl_texts()
  local texts={}
  for _,name in ipairs({'network','wireguard','ovpnclient','route_policy'}) do
    local rc,out=self.ctx:run({'uci','-q','show',name})
    texts[name]=rc==0 and out or ''
  end
  return self:gl_ovpn_texts(texts)  -- a12-72e Ф6: GL's OpenVPN profiles, server lists, login; the lane lists
end

-- -73 indep (owner 24.11 ~15:15 «чтобы наш VPN работал без GL»): GL is read into the module's OWN copy (model.json, secrets.json 0600,
-- lists/<set>.list); from then on the module runs from the copy only (see py cmd_import)
function App:cmd_import(how)
  how=(how=='refresh' or how=='auto' or how=='upgrade' or how=='replace') and how or 'import'
  if how=='import' or how=='refresh' or how=='replace' then  -- a12-107 (Nano integ107 X1): the owner's import (see py)
    local refused=self:owner_write_refused('import-'..how)
    if refused then return refused end
  end
  local texts=self:gl_texts()
  -- a72c B3: GL keeps the end_point of its WireGuard servers by NAME: the names are resolved here, on the router
  local old=self:model()
  local running=old~=nil and self:mode()~='off'
  local opts
  if running then opts={resolved=I.known_names(old),resolve=E.resolver(self.ctx,S.val('gl_sync_resolve'))}  -- a12-81 (see py)
  else opts={resolve=E.resolver(self.ctx)} end
  opts.nord_keys=self.settings.nord_keys  -- a12-111 nordkeys (F3): the keyless NordVPN peers (nil = the default on)
  if type(texts.ovpnclient)=='string' and texts.ovpnclient:find('%S') then  -- a12-73: can this openvpn run the GL clients?
    local caps=self:ovpn_caps(true)
    if type(caps)=='table' and caps.launch==nil then opts.ovpn_unrunnable=caps.why or 'options' end
  end
  local model,secrets=I.import_gl(texts,opts)
  if #(model.channels or {})==0 then
    if old~=nil then
      return self:say(C('OWN-GL-EMPTY'),{{'how',how},{'store','kept'},{'tunnels',#old.tunnels},{'servers',#old.servers}})
    end
    return self:say(C('OWN-NO-WG-SERVER'))
  end
  if how=='replace' then
    if running then  -- a12-86: «Заменить копию из GL» only with the mode off (see py)
      return self:say(C('OWN-REPLACE-REFUSED'),{{'why','mode'},{'mode',self:mode()}})
    end
  elseif old~=nil and (I.own_of(old).edits==true or (running and how=='refresh')) then  -- a12-81: only additions (a12-86: + the GL lanes; see py)
    self:secrets_reload()
    return self:store_merge(old,model,secrets,texts,how)
  end
  if running then  -- coordinator 24.11 19:20: the copy changes only with the mode off (see py)
    return self:say(C('OWN-PLAN-NOOP'),{{'mode',self:mode()},{'action',how},{'why','mode-off-only'}})
  end
  -- a12-85 (Nano n84small X1): the same records keep their ids of the replaced copy, the others get ids above it (see py)
  local psec=nil
  if old~=nil then psec=self:prev_secrets() end
  local why=I.secrets_fit(old,psec)
  if why~=nil then  -- Nano n85ids X1 (see py)
    self:say(C('OWN-IMPORT-KEYS-UNREAD'),{{'how',how},{'why',why},{'accounts',#(old.identities or {})}})
  end
  model,secrets=I.renumber(model,secrets,old,type(psec)=='table' and psec or nil)
  if how=='replace' and old~=nil then  -- a12-86: the copy before goes to a backup file first - never replaced without it (see py)
    local okb,bk=pcall(self.copy_backup,self)
    if not okb then return self:say(C('OWN-REPLACE-REFUSED'),{{'why','backup'},{'mode',self:mode()}}) end
    self:say(C('OWN-COPY-BACKUP'),{{'file',bk or '-'},{'rev',I.own_rev(old)},{'edits',I.own_of(old).edits==true}})
  end
  local d=old~=nil and I.compare(old,model) or nil
  local lists=I.own_lists(model,texts.lane_lists,self.conf)
  I.lane_ids(model,texts.route_policy)  -- -81
  self:store_write(model,secrets,lists,how)
  if how=='import' or how=='refresh' or how=='replace' then
    local lost=self:owner_write_lost('import-'..how,function() return I.own_rev(self:model() or {})==I.own_rev(model) end)
    if lost then return lost end
  end
  local n=0;for _ in pairs(lists) do n=n+1 end
  local f={{'how',how},{'servers',#model.servers},{'tunnels',#model.tunnels+#(model.openvpn or {})},{'lists',n}}
  if d~=nil then f[#f+1]={'added',d.new};f[#f+1]={'gone',d.gone} end
  local kept,states={},{}  -- -81: the owner's own lane lists stay in force, said aloud
  for _,c in ipairs(model.channels) do
    if c.role=='lane' then
      local _,state=self:lane_own(c.targets.set,c.targets)
      states[c.targets.set]=state
      if state=='ok' or state=='bad' then kept[#kept+1]=c.targets.set end
    end
  end
  table.sort(kept)
  if #kept>0 then f[#f+1]={'own_lists',table.concat(kept,',')} end
  for _,nm in ipairs(self:lane_own_files()) do  -- a saved list whose lane is gone or is another GL rule now: kept, not applied, named
    if states[nm]==nil or states[nm]=='foreign' then
      self:say(C('OWN-LANE-LIST-FOREIGN'),{{'lane',nm},{'follows',states[nm] and 'gl' or 'no-lane'}})
    end
  end
  self:say(C('OWN-STORE-SAVED'),f)
  return self:say(C('OWN-PLAN-READY'),{{'tunnels',#model.tunnels},{'channels',#model.channels},{'servers',#model.servers}})
end

local function qsh(s) return "'"..(string.gsub(s,"'","'\\''")).."'" end
App.qsh=qsh
-- -73 indep: one file of the module's copy (a lane list): atomic, on flash before the rename (see py _write_text)
function App:write_text(path,text)
  E.write_bytes(path,text,true,'644',path..'.pending')  -- a12-103 flash: the one durable helper (nixio fsync of the file + the directory; before: a global `sync`)
end

-- a file of the module's own copy -> text | nil (never GL's)
function App:read_own(path)
  local f=io.open(E.ro_read_path(path),'rb')  -- a12-107 (critic M-3)
  if not f then return nil end
  local raw=f:read(App.LANE_LIST_MAX+1)
  f:close()
  if raw==nil then return '' end
  if #raw>App.LANE_LIST_MAX or not App.utf8_ok(raw) then return nil end
  return raw
end

-- -73 indep: the copy on flash - lists, secrets, the model LAST; lists nobody names any more go (see py store_write)
function App:secrets_reload()  -- a12-81 (see py)
  local s=E.read_json(self:p('secrets.json'))
  if type(s)=='table' then self.ctx.secrets=s;self._idpub=nil end
end
function App:own_sync(model)
  local r=I.own_rev(model)
  if r~=self._own_rev then self._own_rev=r;self:secrets_reload() end
end
function App:store_write(model,secrets,lists,how,forget)  -- security review 111 L-6: + forget (see py store_write)
  local d=self.conf..'/'..I.LIST_DIR
  local fk,fseen={},{}
  for _,k in ipairs(type(forget)=='table' and forget or {}) do if type(k)=='string' and not fseen[k] then fseen[k]=true;fk[#fk+1]=k end end
  table.sort(fk)
  self.forget_state=nil
  local paths={}
  for p in pairs(lists) do paths[#paths+1]=p end
  table.sort(paths)
  for _,p in ipairs(paths) do self:write_text(p,lists[p]) end
  local who=tostring(E.pid())..' '..(App.boot_id()~='' and App.boot_id() or '-')
  do local f=io.open(self:p('store.writing'),'w');if f then f:write(who..' prev');f:close() end end  -- Fable FR73 #3; a13-149: «prev» = nothing torn yet (see py)
  if #fk>0 then E.write_json(self:p(App.FORGET_FILE),{v=1,keys=fk},true) end  -- L-6: the journal BEFORE the previous pair
  local whole=true  -- a13-149 (Codex 149 #2): a previous pair that cannot be read or written stops the write here (see py)
  for _,name in ipairs({'secrets','model'}) do  -- Nano indep p2 X2: the previous pair first (see py store_write)
    local data,derr=E.read_file(self:p(name..'.json'))
    if derr~=nil then error(derr,0) end
    if data~=nil then
      E.write_bytes(self:p(name..'.prev.json'),data,true,'600')  -- a12-103 flash: the one durable helper (see py)
    else whole=whole and name=='model' and model_ok(E.read_json(self:p(App.MODEL_PREV))) end
  end
  -- a12-81: the own block, the stable OpenVPN host ids, a higher revision (see py store_write)
  local prev=self:model()
  local rev=math.max(I.own_rev(prev),I.own_rev(model))+1
  local up=I.seal_ids(I.upgrade(model),prev)  -- a12-84: an import / GL refresh never gives an id of the copy it replaces (see py)
  up.own.rev=rev
  for k in pairs(model) do model[k]=nil end
  for k,v in pairs(up) do model[k]=v end
  model.store={schema=I.STORE_SCHEMA,how=how,t=os.time()}
  if whole then E.write_bytes(self:p('store.writing'),who,true,'600') end
  E.write_json(self:p('secrets.json'),secrets,true)
  os.execute('chmod 600 '..qsh(self:p('secrets.json')))
  self:save_model(model)
  if #fk>0 then  -- L-6: the model is saved - the removed keys leave the previous copy, then the journal (see py)
    self.forget_state=App.forget_strip(self.conf,fk)
    if self.forget_state~='failed' then pcall(E.remove_durable,self:p(App.FORGET_FILE)) end
  end
  E.remove_durable(self:p('store.writing'))  -- Fable FR73 #3: the pair is whole again; a13-149: durably (see py)
  self.ctx.secrets=secrets
  local keep={}
  for p in pairs(lists) do keep[p]=true end
  for _,c in ipairs(model.channels or {}) do
    if c.role=='lane' and type(c.targets)=='table' and type(c.targets.list)=='string' then keep[c.targets.list]=true end
  end
  for _,n in ipairs(E.ro_listdir(d)) do  -- a12-107 (critic M-3): the RAM shadow too
    if string.find(n,'%.list$') and not keep[d..'/'..n] then E.remove_durable(d..'/'..n) end
  end
end

-- {copy path: text} of the lane lists of the module's copy
function App:own_texts(model)
  local out={}
  for _,c in ipairs(model.channels or {}) do
    local t=c.role=='lane' and c.targets or nil
    if type(t)=='table' and type(t.gl_list)=='string' and type(t.list)=='string' and t.list~=t.gl_list then out[t.list]=self:read_own(t.list) end
  end
  return out
end

local function diff_fields(how,d,extra)
  local function names(l) local o={};for _,x in ipairs(l) do if type(x)=='string' then o[#o+1]=x end end;return #o>0 and table.concat(o,',') or '-' end
  local f={{'how',how},{'new',d.new},{'usable',d.usable},{'gone',d.gone},{'tunnels_new',names(d.tunnels_new)},
    {'tunnels_gone',names(d.tunnels_gone)},{'lists',names(d.lists)},{'channels',names(d.channels or {})}}
  if extra then f[#f+1]=extra end
  return f
end
local diff_key=I.diff_key

function App:sync_note(key)
  pcall(E.write_json,self:r('gl-sync.json'),{key=key,t=os.time()},false)
end

-- -73 indep: while the mode runs, GL's newer data goes in ONLY as additions; the rest is named by VPN-OWN-169 (see py store_merge)
function App:store_merge(old,fresh,fsec,texts,how)
  local sec=type(self.ctx.secrets)=='table' and self.ctx.secrets or {}
  local gl=type(texts.lane_lists)=='table' and texts.lane_lists or {}
  local own=self:own_texts(old)
  local d=I.compare(old,fresh,own,gl)
  local m,sec2,added=I.merge_new(old,sec,fresh,fsec)
  local lists,nl={},0
  local want={}
  for _,x in ipairs(d.lists) do want[x]=true end
  for _,c in ipairs(m.channels or {}) do
    local t=c.role=='lane' and c.targets or nil
    if type(t)=='table' and want[t.set] and type(gl[t.gl_list or ''])=='string' then lists[t.list]=gl[t.gl_list];nl=nl+1 end
  end
  -- a12-86: a lane GL has and the copy lacked gets its own copy of the GL list and its GL rule identity (see py store_merge)
  local isnew,new,srv={},{},0
  for _,x in ipairs(added) do if string.sub(x,1,5)=='lane:' then isnew[x]=true else srv=srv+1 end end
  for _,c in ipairs(m.channels or {}) do
    if c.role=='lane' and isnew[I.lane_key(type(c.targets)=='table' and c.targets.set or nil)] then new[#new+1]=c end
  end
  for p,t in pairs(I.own_lists({channels=new},gl,self.conf)) do
    if lists[p]==nil then nl=nl+1 end
    lists[p]=t
  end
  I.lane_ids({channels=new},texts.route_policy)
  local code
  if #added>0 or nl>0 then
    self:store_write(m,sec2,lists,how)
    if how=='import' or how=='refresh' or how=='replace' then
      local lost=self:owner_write_lost('import-'..how,function() return I.own_rev(self:model() or {})==I.own_rev(m) end)
      if lost then return lost end
    end
    local f={{'how',how},{'servers',#m.servers},{'added',srv},{'lists',nl}}
    if #new>0 then
      local names={}
      for i,c in ipairs(new) do names[i]=c.targets.set end
      f[#f+1]={'lanes',table.concat(names,',')}
    end
    code=self:say(C('OWN-STORE-SAVED'),f)
    for _,c in ipairs(new) do  -- the running daemon builds it with its next plan (see py)
      self:say(C('OWN-LANE-ADDED'),{{'how',how},{'lane',c.targets.set},{'line',c.id},{'members',table.concat(c.members,',')},
        {'applies',self:mode()=='on' and 'now' or 'enable'}})
    end
    for p,t in pairs(lists) do own[p]=t end
  end
  local rest=I.compare(m,fresh,own,gl)
  if I.diff_any(rest) then
    local key=diff_key(rest)
    local last=E.read_json(self:r('gl-sync.json'))
    if how~='auto' or type(last)~='table' or last.key~=key then code=self:say(C('OWN-GL-DIFF'),diff_fields(how,rest)) end
    self:sync_note(key)
  else
    self:sync_note('same')
  end
  if code==nil and how~='auto' then code=self:say(C('OWN-PLAN-NOOP'),{{'how',how},{'gl','same'}}) end  -- the daemon says nothing then
  return code
end

-- gl_sync 'off': the difference is only reported, once per difference (see py _sync_report)
function App:sync_report(old,fresh,texts)
  local gl=type(texts.lane_lists)=='table' and texts.lane_lists or {}
  local d=I.compare(old,fresh,self:own_texts(old),gl)
  if not I.diff_any(d) then self:sync_note('same');return nil end
  local key=diff_key(d)
  local last=E.read_json(self:r('gl-sync.json'))
  self:sync_note(key)
  if type(last)=='table' and last.key==key then return nil end
  return self:say(C('OWN-GL-DIFF'),diff_fields('auto',d,{'gl_sync','off'}))
end

-- -73 indep: the daemon compares GL with the module's copy every gl_sync_every s (see py gl_sync)
function App:gl_sync(force)
  local now=self.ctx:clock()
  if self:mode()~='on' or (self.settings.gl_sync~='report' and self.settings.gl_sync~='add') then return nil end  -- off by default
  if self.gls_t==nil and not force then self.gls_t=now;return nil end
  if not force and now-self.gls_t<self.settings.gl_sync_every then return nil end
  self.gls_t=now
  local old=self:model()
  if old==nil then return nil end
  local texts=self:gl_texts()
  local fresh,fsec=I.import_gl(texts,{resolved=I.known_names(old),resolve=E.resolver(self.ctx,S.val('gl_sync_resolve')),nord_keys=self.settings.nord_keys})  -- a12-111 nordkeys: + nord_keys
  if #(fresh.channels or {})==0 then
    local last=E.read_json(self:r('gl-sync.json'))
    if type(last)~='table' or last.key~='empty' then
      self:sync_note('empty')
      return self:say(C('OWN-GL-EMPTY'),{{'how','auto'},{'store','kept'},{'tunnels',#old.tunnels},{'servers',#old.servers}})
    end
    return nil
  end
  if self.settings.gl_sync~='add' then return self:sync_report(old,fresh,texts) end  -- 'report'
  return self:store_merge(old,fresh,fsec,texts,'auto')
end

-- -73 indep: «Обновить из GL» (the command; the page starts it in the background) -> <ram>/refresh.json (see py cmd_refresh)
function App:cmd_refresh()
  local ok,code=pcall(self.cmd_import,self,'refresh')
  E.write_json(self:r('refresh.json'),{code=(ok and code) or C('OWN-STATE-UNKNOWN'),t=os.time()},false)
  if not ok then error(code,0) end
  return code
end

function App:spawn_refresh(cmd,args)
  cmd=cmd=='replace' and 'replace' or 'refresh'  -- a12-86: also `replace <base>` (see py)
  local argv={LUA_BIN,SCRIPT,'--conf',self.conf,'--ram',self.ram,cmd}
  for _,x in ipairs(args or {}) do argv[#argv+1]=x end
  E.write_json(self:r('refresh.json'),{code=C('OWN-REFRESH-STARTED'),t=os.time()},false)
  local root=self.root or ''
  if root~='' then
    E.write_json(root..'/spawned.json',argv,false)
  else
    local q={}
    for i,x in ipairs(argv) do q[i]=qsh(x) end
    local rc=os.execute(table.concat(q,' ')..' </dev/null >/dev/null 2>&1 &')
    if rc~=0 and rc~=true then
      E.write_json(self:r('refresh.json'),{code=C('OWN-STATE-UNKNOWN'),t=os.time()},false)
      return self:say(C('OWN-STATE-UNKNOWN'),{{'action',cmd},{'spawn','failed'}})
    end
  end
  return self:say(C('OWN-REFRESH-STARTED'),{{'action',cmd}})
end

-- a12-110 news: the news line and the update check (see py: the fetch process, ONLY through a VPN, the files, the codes) ----------------
App.NEWS_FILE='news.json'
App.NEWS_STATE_FILE='news-state.json'
App.NEWS_TOLD_FILE='news-told.json'
App.NEWS_RUN_DIR='news-run'  -- critic -110 M-6: the atomic claim of the one fetch (see py)
App.NEWS_NOTES='news-notes'  -- critic -110 M-6: the fetch process's codes for the daemon (see py)
App.NEWS_NOTE_CODES={['VPN-OWN-495']=true,['VPN-OWN-496']=true,['VPN-OWN-497']=true}
local function nnum(v) return type(v)=='number' and v==v end
local function jn(v) if v==nil then return json.null end;return v end
function App:news_on() return self.settings.news~=0 end
function App:news_channel() return self.settings.news_channel==1 and 1 or 0 end
function App:news_installed()
  local v=UB.control_version(E.read_file((self.root or '')..App.OPKG_CONTROL) or '')
  if NS.version_key(v)~=nil then return v end
  return nil
end
function App:news_state()
  local st=E.read_json(self:r(App.NEWS_STATE_FILE))
  return type(st)=='table' and st or {}
end
function App:news_state_put(st)
  return (pcall(E.write_json,self:r(App.NEWS_STATE_FILE),st,false))
end
function App:news_data()
  for _,path in ipairs({self:r(App.NEWS_FILE),self:p(App.NEWS_FILE)}) do
    local d=E.read_json(path)
    if type(d)=='table' and d.v==1 and type(d.items)=='table' then
      local items={}
      for i,x in ipairs(d.items) do
        if i>NS.MAX_ITEMS then break end
        local c=NS.clean_item(x)
        if c~=nil then items[#items+1]=c end
      end
      local lat0=type(d.latest)=='table' and d.latest or {}
      local lat={}
      for _,k in ipairs(NS.CHANNELS) do local c=NS.clean_channel(lat0[k]);if c~=nil then lat[k]=c end end
      local et0=type(d.etag)=='table' and d.etag or {}
      local et={}
      for _,k in ipairs({'news','latest'}) do if NS.etag_ok(et0[k]) then et[k]=et0[k] end end
      local out={v=1,items=items,updated=NS.date_ok(d.updated) and d.updated or '',latest=lat,lupd=NS.date_ok(d.lupd) and d.lupd or '',etag=et}
      if nnum(d.t) then out.t=math.floor(d.t) end
      if d.via=='own' or d.via=='gl' then out.via=d.via end
      return out
    end
  end
  return nil
end
function App:news_carrier()
  local m=self:mode()
  if m=='on' then
    local dev=NS.egress_pick(E.read_json(self:r(App.EGRESS_FILE)),self.ctx:clock())
    if dev then return 'own',dev end
    return nil,nil
  end
  if m~='off' then return nil,nil end
  local rc,out=self.ctx:run({'uci','-q','show','network'})
  local sections=U.parse_show(rc==0 and out or '')
  for _,s in ipairs(sections) do
    local name=s['.name']
    if (s.proto=='wgclient' or s.proto=='ovpnclient') and type(name)=='string' and #name<=31 and string.match(name,'^[%w_%.%-]+$') then
      local r2,st=self.ctx:run({'ubus','call','network.interface.'..name,'status'})
      local dev=r2==0 and NS.gl_dev(st) or nil
      if dev then return 'gl',dev end
    end
  end
  return nil,nil
end
function App:news_get1(dev,ip,url,etag)
  local cap=NS.MAX_BYTES+NS.HDR_MAX
  local rc,out=self.ctx:run(NS.fetch_argv(dev,url,ip,etag),nil,cap,NS.TIMEOUT+5)
  if rc==63 or #(out or '')>cap then return nil,'size',nil end
  if rc~=0 then return nil,'net',nil end
  local status,tag,body=NS.http_split(out)
  if status==nil then return nil,'http',nil end
  return status,tag,body
end
function App:news_files(dev,data,res)
  local rc,out=self.ctx:run(NS.doh_argv(dev),nil,NS.MAX_BYTES,12)
  local ip=rc==0 and NS.doh_address(out) or nil
  if ip==nil then res.why,res.where='net','dns';return nil end
  local new={}
  if data then for k,v in pairs(data) do new[k]=v end else new={v=1,items={},updated='',latest={},lupd='',etag={}} end
  local etags={}
  for k,v in pairs(type(new.etag)=='table' and new.etag or {}) do etags[k]=v end
  local got=false
  local function fail(why,where,status) if res.why==nil then res.why,res.where,res.status=why,where,status end end
  for _,pu in ipairs({{'news',NS.NEWS_URL},{'latest',NS.LATEST_URL}}) do
    local part,url=pu[1],pu[2]
    local held=data~=nil and etags[part] or nil
    local status,tag,body=self:news_get1(dev,ip,url,held)
    if status==nil then fail(tag,part)
    elseif status==304 and held then res[part]='same';got=true
    elseif status~=200 then fail('http',part,status)
    else
      local okp=true
      if part=='news' then
        local x,why,n=NS.parse_news(body)
        if x==nil then fail(why,part);okp=false
        else
          res[part]=(deep_eq(x.items,new.items) and x.updated==new.updated) and 'same' or 'new'
          new.items,new.updated=x.items,x.updated
          res.items,res.dropped=#x.items,n-#x.items
        end
      else
        local x,why=NS.parse_latest(body)
        if x==nil then fail(why,part);okp=false
        else
          res[part]=(deep_eq(x.channels,new.latest) and x.updated==new.lupd) and 'same' or 'new'
          new.latest,new.lupd=x.channels,x.updated
        end
      end
      if okp then etags[part]=tag;got=true end
    end
  end
  new.etag=etags
  if got then return new end
  return nil
end
function App:news_flash(data,wall)
  local old=E.read_json(self:p(App.NEWS_FILE))
  if type(old)=='table' then
    local same=true
    for _,k in ipairs({'items','updated','latest','lupd','etag'}) do
      local a,b=old[k],data[k]
      if not deep_eq(a==nil and json.null or a,b==nil and json.null or b) then same=false end
    end
    if same then return false end
  end
  local w=type(old)=='table' and old.w or nil
  if nnum(w) and wall-w>=0 and wall-w<NS.FLASH_EVERY then return false end
  local copy={}
  for k,v in pairs(data) do copy[k]=v end
  copy.w=math.floor(wall)
  return (pcall(E.write_json,self:p(App.NEWS_FILE),copy,true))
end
function App:news_update_said(data)
  local inst=self:news_installed()
  local up=NS.update_for(type(data)=='table' and {channels=data.latest} or nil,inst,self:news_channel())
  if up==nil then return nil end
  local told=E.read_json(self:p(App.NEWS_TOLD_FILE))
  if type(told)=='table' and told.version==up.version then return nil end
  return self:news_say(C('OWN-NEWS-UPDATE'),{{'version',up.version},{'channel',up.channel},{'installed',inst}})  -- critic -110 M-5 (see py)
end
function App:news_say(code,fields)  -- critic -110 M-6: a note in the fetch process, said at once inline (see py)
  if not self.news_proc then return self:news_said(code,fields) end
  self.news_nseq=(self.news_nseq or 0)+1
  pcall(function()
    os.execute('mkdir -p '..qsh(self:r(App.NEWS_NOTES))..' 2>/dev/null')
    local fs={}
    for i,f in ipairs(fields) do fs[i]={f[1],jn(f[2])} end
    E.write_json(self:r(App.NEWS_NOTES)..'/'..UB.batch_name(self.ctx:clock(),self.news_nseq),{code,fs},false)
  end)
  return code
end
function App:news_said(code,fields)  -- critic -110 M-5: 497 only for a version not told yet, the mark only after the notice (see py)
  if code~=C('OWN-NEWS-UPDATE') then return self:say(code,fields) end
  local ver=nil
  for _,f in ipairs(fields) do if f[1]=='version' then ver=f[2] end end
  local told=E.read_json(self:p(App.NEWS_TOLD_FILE))
  if type(ver)~='string' or (type(told)=='table' and told.version==ver) or self.news_told==ver then return nil end
  self.last_told=nil
  self:say(code,fields)
  if self.last_told=='update' then
    self.news_told=ver
    pcall(E.write_json,self:p(App.NEWS_TOLD_FILE),{v=1,version=ver},true)
  end
  return code
end
function App:news_notes_take()  -- the daemon: the fetch process's codes (only 495 / 496 / 497) said here (see py)
  local d=self:r(App.NEWS_NOTES)
  local f=io.open(d..'/.','rb')
  if not f then return end
  f:close()
  for _,n in ipairs(usb_ls(d)) do
    local x=E.read_json(d..'/'..n)
    os.remove(d..'/'..n)
    if type(x)=='table' and type(x[1])=='string' and App.NEWS_NOTE_CODES[x[1]] and type(x[2])=='table' then
      local fs={}
      for _,fl in ipairs(x[2]) do
        if type(fl)=='table' and type(fl[1])=='string' then local v=fl[2];if v==json.null then v=nil end;fs[#fs+1]={fl[1],v} end
      end
      self:news_said(x[1],fs)
    end
  end
end
function App:news_release() os.execute('rm -rf '..qsh(self:r(App.NEWS_RUN_DIR))..' 2>/dev/null') end
function App:news_claim_stale(t,now)
  if nnum(t) then return not (now-t>=-5 and now-t<NS.RUN_STALE) end
  local first=self.news_orphan
  if not nnum(first) or now<first then self.news_orphan=now;return false end
  return now-first>=NS.RUN_STALE
end
function App:news_claim(now,by)  -- critic -110 M-6: the atomic claim of the one fetch (see py) -> ok, wait, why
  local ok,wait=NS.due(self:news_state(),now,by)
  if not ok then return false,wait,nil end
  local d=self:r(App.NEWS_RUN_DIR)
  local got=false
  for _=1,2 do
    local rc=os.execute('mkdir '..qsh(d)..' 2>/dev/null')
    if rc==0 or rc==true then got=true;break end
    local t=E.read_json(d..'/t.json')
    t=type(t)=='table' and t.t or nil
    if not self:news_claim_stale(t,now) then return false,NS.RUN_STALE,'running' end
    self:news_release()
  end
  if not got then return false,NS.RUN_STALE,'running' end
  self.news_orphan=nil
  pcall(E.write_json,d..'/t.json',{t=now},false)
  local st=self:news_state()
  ok,wait=NS.due(st,now,by)
  if not ok then self:news_release();return false,wait,nil end
  st.run=now
  if by=='owner' then st.own=now end
  self:news_state_put(st)
  return true,0,nil
end
function App:cmd_news_fetch(by)
  if by~='tick' and by~='page' and by~='owner' then by='tick' end
  local now,wall=self.ctx:clock(),math.floor(self.ctx:wall())
  local st=self:news_state()
  local res={}
  local via,dev,data,new=nil,nil,self:news_data(),nil
  local ok,err=pcall(function()
    if not self:news_on() then res.why='off'
    else
      via,dev=self:news_carrier()
      if dev==nil then res.why='no-vpn'  -- nothing was run: never a request past the VPN
      else new=self:news_files(dev,data,res) end
    end
  end)
  if not ok then res.why,res.where='net','internal' end  -- critic -110 L-2: the same word in both twins (see py)
  st=self:news_state()  -- critic -110 M-6: read again right before the write (see py)
  local n=nnum(st.n) and st.n or 0
  local pw,pwh=st.why or '',st.where or ''
  local st2={}
  for k,v in pairs(st) do st2[k]=v end
  st2.v=1;st2.n=math.floor(n)+1;st2.u=now;st2.by=by;st2.why=res.why or '';st2.where=res.where or '';st2['try']=wall;st2.run=nil
  if res.why==nil then st2.ok=wall end
  self:news_state_put(st2)
  self:news_release()
  if res.why=='off' then return C('OWN-PLAN-NOOP') end
  if new~=nil then
    if res.why==nil then new.t,new.via=wall,via end
    pcall(E.write_json,self:r(App.NEWS_FILE),new,false)
    self:news_flash(new,wall)
    data=new
  end
  local code
  if res.why==nil then
    code=self:news_say(C('OWN-NEWS-FETCHED'),{{'via',via},{'dev',dev},{'news',res.news},{'latest',res.latest},{'items',res.items},{'dropped',res.dropped},{'by',by}})
  elseif res.why~=pw or (res.where or '')~=pwh or by=='owner' then
    code=self:news_say(C('OWN-NEWS-FAILED'),{{'why',res.why},{'where',res.where},{'status',res.status},{'via',via},{'by',by}})
  else code=C('OWN-NEWS-FAILED') end
  if data~=nil then self:news_update_said(data) end
  return code
end
function App:news_spawn(by)
  local argv={LUA_BIN,SCRIPT,'--conf',self.conf,'--ram',self.ram,'news-fetch',by}
  local root=self.root or ''
  if root~='' then return (pcall(E.write_json,root..'/news-spawned.json',argv,false)) end
  local q={}
  for i,x in ipairs(argv) do q[i]=qsh(x) end
  local rc=os.execute(table.concat(q,' ')..' </dev/null >/dev/null 2>&1 &')
  return rc==0 or rc==true
end
function App:news_tick()
  pcall(App.news_notes_take,self)  -- critic -110 M-6: the fetch process's notes, every loop (see py)
  local ok,res=pcall(function()
    local now=self.ctx:clock()
    if self.news_next~=nil and now<self.news_next then return false end
    self.news_next=now+30
    if not self:news_on() then return false end
    local due,wait,why=self:news_claim(now,'tick')
    if not due then
      if why==nil then self.news_next=now+math.min(math.max(wait,1),300) end
      return false
    end
    if self:news_spawn('tick') then return true end
    local st=self:news_state()
    st.run=nil
    self:news_state_put(st)
    self:news_release()
    return false
  end)
  return ok and res or false
end
function App:news_running(st,now)
  local run=st.run
  return nnum(run) and now-run>=0 and now-run<NS.RUN_STALE
end
function App:news_brief()
  local on=self:news_on()
  local st=self:news_state()
  return {on=on,n=nnum(st.n) and math.floor(st.n) or 0,due=on and (NS.due(st,self.ctx:clock(),'page'))}
end
function App:news_view()
  local on,ch,now=self:news_on(),self:news_channel(),self.ctx:clock()
  local st=self:news_state()
  local inst=self:news_installed()
  local data=on and self:news_data() or nil
  local items=data and NS.show_items(data,inst,ch,NS.today(self.ctx:wall())) or {}
  local up=data and NS.update_for({channels=data.latest},inst,ch) or nil
  if up~=nil then
    up.text={ru='',en=''}
    for _,x in ipairs(data.items or {}) do
      if x.kind=='ready' and x.version==up.version then up.text=x.text;break end
    end
  end
  local due_ok=NS.due(st,now,'page')
  local own_ok,wait=NS.due(st,now,'owner')
  local tr=st['try']
  return {on=on,channel=ch,items=items,update=jn(up),installed=jn(inst),t=jn(data and data.t or nil),via=jn(data and data.via or nil),
    why=jn(st.why~='' and st.why or nil),where=jn(st.where~='' and st.where or nil),['try']=jn(nnum(tr) and math.floor(tr) or nil),
    due=on and due_ok,running=self:news_running(st,now),wait=own_ok and 0 or wait,src=NS.SOURCE,n=nnum(st.n) and math.floor(st.n) or 0}
end
function App:news_check(by)
  by=(by=='page') and 'page' or 'owner'
  if not self:news_on() then return {done=false,code=json.null,why='off',wait=0,news=self:news_view()} end
  local now=self.ctx:clock()
  local ok,wait,held=self:news_claim(now,by)  -- critic -110 M-6: the atomic claim (see py)
  if not ok then
    local st=self:news_state()
    local why=held or (self:news_running(st,now) and 'running' or (by=='owner' and 'rate' or 'fresh'))
    return {done=false,code=json.null,why=why,wait=wait,news=self:news_view()}
  end
  if not self:news_spawn(by) then
    local st=self:news_state()
    st.run=nil
    self:news_state_put(st)
    self:news_release()
    return {done=false,code=json.null,why='spawn',wait=0,news=self:news_view()}
  end
  return {done=true,code=json.null,why=json.null,wait=0,news=self:news_view()}
end

-- a12-86 («Заменить копию из GL»): the copy before -> <conf>/backup/model-<time>.json + secrets-<time>.json (0600, on flash before the
-- rename), the BACKUP_KEEP newest pairs stay (see py copy_backup). -> path | nil (no copy); an error = no backup (the caller refuses)
App.BACKUP_DIR='backup'
App.BACKUP_KEEP=3
function App:copy_backup()
  local d=self.conf..'/'..App.BACKUP_DIR
  os.execute('mkdir -p '..qsh(d)..' && chmod 700 '..qsh(d))
  local model,merr=E.read_file(self:p('model.json'))
  if merr~=nil then error('backup read failed',0) end  -- a13-149 (Codex 149 #1): unreadable is not «no copy» (see py: OSError)
  if model==nil then return nil end
  local secret,serr=E.read_file(self:p('secrets.json'))
  if serr~=nil then error('backup read failed',0) end
  local function list()
    local got={}
    for _,n in ipairs(E.ro_listdir(d)) do  -- a12-107 (critic M-3): the RAM shadow too
      local a,b=string.match(n,'^model%-(%d%d%d%d%d%d%d%d%-%d%d%d%d%d%d)%-?(%d*)%.json$')
      if a and #b<=3 then got[#got+1]={a,tonumber(b) or 1,n} end
    end
    return got
  end
  local stamp=os.date('%Y%m%d-%H%M%S')
  local top=0
  for _,x in ipairs(list()) do if x[1]==stamp and x[2]>top then top=x[2] end end
  local tag=top>0 and (stamp..'-'..string.format('%d',top+1)) or stamp  -- always above every backup of this second (see py)
  local out
  for _,x in ipairs({{'secrets',secret},{'model',model}}) do  -- the model last: a model backup always has its keys beside it
    if x[2]~=nil then
      local path=d..'/'..x[1]..'-'..tag..'.json'
      local okb=pcall(E.write_bytes,path,x[2],true,'600')  -- a12-103 flash: the one durable helper (see py)
      if not okb then error('backup write failed',0) end
      out=path
    end
  end
  local got=list()
  table.sort(got,function(x,y) if x[1]~=y[1] then return x[1]<y[1] end return x[2]<y[2] end)
  for k=1,#got-App.BACKUP_KEEP do
    E.remove_durable(d..'/'..got[k][3])  -- a12-107: the shadow's too while the flash is read-only
    E.remove_durable(d..'/secrets'..string.sub(got[k][3],6))
  end
  return out
end

-- a12-86 «Заменить копию из GL»: mode off + the confirmed revision, the backup, then the whole import (see py cmd_replace)
function App:cmd_replace(base)
  local ok,code=pcall(function()
    local old=self:model()
    local rev=I.own_rev(old or {})
    if self:mode()~='off' then return self:say(C('OWN-REPLACE-REFUSED'),{{'why','mode'},{'mode',self:mode()}}) end
    if old~=nil and base~=string.format('%d',rev) then return self:say(C('OWN-REPLACE-REFUSED'),{{'why','revision'},{'rev',rev}}) end
    return self:cmd_import('replace')
  end)
  E.write_json(self:r('refresh.json'),{code=(ok and code) or C('OWN-STATE-UNKNOWN'),t=os.time()},false)
  if not ok then error(code,0) end
  return code
end

function App:store_status(model)
  local st=type(model.store)=='table' and model.store or {}
  local rf=E.read_json(self:r('refresh.json'))
  local sy=E.read_json(self:r('gl-sync.json'))
  local lists=0
  for _,c in ipairs(model.channels or {}) do
    local t=c.targets
    if type(t)=='table' and type(t.gl_list)=='string' and t.list~=t.gl_list then lists=lists+1 end
  end
  local last=json.null
  if type(sy)=='table' and (sy.key=='same' or sy.key=='empty') then last=sy.key
  elseif type(sy)=='table' and sy.key then last='diff' end
  return {how=st.how or json.null,t=st.t or json.null,servers=#(model.servers or {}),tunnels=#(model.tunnels or {})+#(model.openvpn or {}),
    lists=lists,gl_sync=self.settings.gl_sync,refresh=type(rf)=='table' and rf or json.null,last_sync=last}
end

function App:pair_ids(model)
  local out={}
  for _,c in ipairs(model.channels) do if c.role=='pair' then out[#out+1]=c.id end end
  return out
end

-- a12-98 (stand -97: one silent WireGuard host aborted the enable): the enable walks the pair's other WireGuard servers (see py)
App.ENABLE_WALK=120
function App:bring_up(model)
  self.enable_model,self.enable_walk_info=model,nil
  local full=self:want(model)
  local r0=self:converge(model,E.closed(full),'killswitch')
  if not r0 or r0.phase~='COMMITTED' then return false end
  self:say(C('OWN-BOOT-KILLSWITCH'),{{'owned',join(full.owned,',')}})
  self:lanes_sync(model,true)  -- a12-108 laneboot: the lane sets BEFORE the pair carries (see py/ov_main.cmd_boot)
  local r1=self:converge(model,self:want(model,self:pair_ids(model)),'boot-pair',nil,nil,self:leave_hs())
  if not r1 or r1.phase~='COMMITTED' then
    model,r1=self:enable_walk(model,r1)
    if not r1 or r1.phase~='COMMITTED' then return false end
    self.enable_model=model
    full=self:want(model)
  end
  local r2=self:converge(model,full,'boot-all',nil,Mo.lane_devs(model))  -- -73 indep (stage V Н4): a silent lane server never rolls the enable back
  if r2~=nil and r2.phase=='COMMITTED' then self:lanes_sync(model) end  -- Ф3: a list changed meanwhile / a failed fill (a12-108: no second forced fill)
  return r2~=nil and r2.phase=='COMMITTED'
end

local function hs_silent(res)  -- a12-98: the plan failed only on a required handshake (see py _hs_silent)
  if type(res)~='table' then return false end
  for _,w in ipairs(res.waited or {}) do if type(w)=='table' and w[3]==false then return true end end
  return false
end
function App:enable_walk(model,r1)  -- a12-98: the enable's walk over the pair's other WireGuard servers (see py)
  local t0=self.ctx:clock()
  local tried,ovpn={},{}
  local walk={tried=tried,s=0,ovpn=ovpn,why='plan'}  -- a12-102: why = silent | plan (see py)
  self.enable_walk_info=walk
  local c=nil
  for _,x in ipairs(model.channels or {}) do if x.role=='pair' then c=x;break end end
  if c==nil or not hs_silent(r1) then return model,r1 end
  local members={c.active}
  for _,m in ipairs(c.members or {}) do if m~=c.active then members[#members+1]=m end end
  for _,tid in ipairs(members) do
    local t=nil
    for _,x in ipairs(model.tunnels or {}) do if x.id==tid then t=x end end
    if Mode.is_ovpn(model,tid) then ovpn[#ovpn+1]=tid
    elseif t~=nil then
      local base=model
      if tid~=c.active then base=(Mo.switch_member(model,c.id,tid)) end
      local cand=nil
      if tid~=c.active then cand=t.active else tried[#tried+1]=tid..':'..tostring(t.active) end
      while self.ctx:clock()-t0<App.ENABLE_WALK do
        if cand==nil then
          local blocked={}
          for _,x in ipairs(tried) do
            local a,b=string.match(x,'^([^:]*):(.*)$')
            if a==tid then blocked[b]=t0+86400 end
          end
          local sel=Mo.select_server(base,tid,{now=self.ctx:clock(),blocked=blocked})
          if sel.code~=C('OWN-SERVER-CHANGE') then break end
          cand=sel.to
        end
        local m2=Mo.apply_server(base,tid,cand)
        tried[#tried+1]=tid..':'..cand
        local sid=cand
        cand=nil
        r1=self:converge(m2,self:want(m2,self:pair_ids(m2)),'boot-pair',nil,nil,self:leave_hs())
        local ok=r1~=nil and r1.phase=='COMMITTED'
        self:say(C('OWN-SERVER-CHANGE'),{{'tunnel',tid},{'server',sid},{'enable',true},{'phase',r1 and r1.phase or nil}})
        if ok then
          self:save_model(m2)
          walk.s=math.floor(self.ctx:clock()-t0)
          return m2,r1
        end
        if not hs_silent(r1) then walk.s=math.floor(self.ctx:clock()-t0);return model,r1 end
      end
    end
  end
  walk.s=math.floor(self.ctx:clock()-t0)
  if hs_silent(r1) then walk.why='silent' end  -- a12-102 (see py)
  return model,r1
end

-- a12-102 (owner decision 28.11 ~21:20): the enable also tries OpenVPN when every WireGuard member of the pair stayed silent (see py)
App.ENABLE_OVPN_STEP=2
App.ENABLE_OVPN_FRESH=15
function App:enable_ovpn_pick(model,walk)
  self.enable_ovpn=nil
  if not self.confirm_daemon or (self.settings.enable_ovpn_wait or 0)<=0 then return nil end
  local w=type(walk)=='table' and walk or {}
  local tried=w.tried or {}
  local why=w.why or (#tried>0 and 'silent' or 'plan')
  if why~='silent' or #tried==0 then return nil end
  local c=nil
  for _,x in ipairs(model.channels or {}) do if x.role=='pair' then c=x;break end end
  if c==nil then return nil end
  local tid=nil
  for _,m in ipairs(w.ovpn or {}) do
    local member=false
    for _,x in ipairs(c.members or {}) do if x==m then member=true end end
    if member and Mode.is_ovpn(model,m) then tid=m;break end
  end
  if tid==nil then return nil end
  local m2,code=Mo.switch_member(model,c.id,tid)
  if code~=C('OWN-CHANNEL-SWITCH') then return nil end
  self.enable_ovpn={tid=tid,from=c.active,channel=c.id}
  return m2
end
function App:enable_ovpn_carried(now)
  local e=E.read_json(self:r(App.EGRESS_FILE))
  local up=type(e)=='table' and e.up or nil
  if type(up)~='number' or now-up<0 or now-up>App.ENABLE_OVPN_FRESH then return nil end
  local act=nil
  for _,c in ipairs((self:model() or {}).channels or {}) do if c.role=='pair' then act=c.active;break end end
  for _,d in ipairs(type(e.devs)=='table' and e.devs or {}) do
    if type(d)=='table' and d.role=='pair' and type(d.tunnel)=='string' and (type(act)~='string' or d.tunnel==act)  -- a13-153: never a standby (see py)
      and type(d.ok)=='number' and up-d.ok<=1 then return d.tunnel end
  end
  return nil
end
function App:enable_ovpn_logins(t0,now)
  local O=require('ov_ovpn')
  local lg=O.logins_load(E.read_json(self:p('ovpn-logins.json')),self.ctx:boot_id(),now,O.login_keep(self.settings.ovpn))
  local n,last=0,nil
  for _,x in ipairs(lg or {}) do if x>=t0 then n=n+1;if last==nil or x>last then last=x end end end
  return n,last
end
function App:enable_ovpn_wait(walk,t_enable,t0)  -- t0 = the hand-off: the window and the login count start there (see py)
  local o=self.enable_ovpn or {}
  local wait,cap=self.settings.enable_ovpn_wait,self.settings.enable_ovpn_hosts
  local tr=walk.tried or {}
  local wg=#tr>0 and table.concat(tr,',') or '-'
  E.write_json(self:r('enable.json'),{code=C('OWN-ENABLE-OVPN'),t=os.time(),wait=wait,hosts=cap,ovpn=o.tid},false)
  self:say(C('OWN-ENABLE-OVPN'),{{'wg_tried',wg},{'ovpn',o.tid},{'wait',wait},{'hosts',cap}})
  self:unlock()  -- the daemon ticks (and logs in) meanwhile; the owner's off may come too
  local connect=S.val('ovpn_connect_wait')
  local fin='timeout'
  while true do
    local now=self.ctx:clock()
    local n,last=self:enable_ovpn_logins(t0,now)
    if self:mode()~='on' then
      local en=E.read_json(self:r('enable.json'))
      if type(en)=='table' and en.code==C('OWN-ENABLE-CANCELLED') then return C('OWN-ENABLE-CANCELLED') end
      fin='returned'
      break
    end
    local got=self:enable_ovpn_carried(now)
    if got~=nil then
      return self:say(C('OWN-ENABLED'),{{'tunnels',#((self.enable_model or {}).tunnels or {})},{'ovpn',true},{'carrier',got},
        {'ovpn_tried',n},{'seconds',math.floor(now-t_enable)}})
    end
    if cap>0 and n>=cap and last~=nil and now-last>=connect+2*App.ENABLE_OVPN_STEP then fin='hosts';break end
    if now-t0>=wait then break end
    self.ctx:sleep(App.ENABLE_OVPN_STEP)
  end
  local n=self:enable_ovpn_logins(t0,self.ctx:clock())
  if fin~='returned' then
    if not self:lock(60) then fin='lock'
    elseif self:mode()=='on' and self:enable_ovpn_carried(self.ctx:clock())~=nil then  -- a13-153: it carries by now (see py)
      return self:say(C('OWN-ENABLED'),{{'tunnels',#((self.enable_model or {}).tunnels or {})},{'ovpn',true},
        {'carrier',self:enable_ovpn_carried(self.ctx:clock())},{'ovpn_tried',n},{'seconds',math.floor(self.ctx:clock()-t_enable)}})
    elseif self:mode()=='on' then
      self:restore('enable-ovpn-failed')
      self:enable_ovpn_undo()
    end
  end
  return self:say(C('OWN-ENABLE-ABORTED'),{{'wg_tried',wg},{'seconds',math.floor(self.ctx:clock()-t_enable)},
    {'ovpn',#(walk.ovpn or {})>0 and table.concat(walk.ovpn,',') or '-'},{'ovpn_tried',n},{'why','ovpn'},{'end',fin},{'wait',wait},
    {'mode',self:mode()}})
end
function App:enable_ovpn_undo()
  local o=self.enable_ovpn or {}
  local m=self:model()
  if m==nil or self:mode()~='off' or not o.from then return nil end
  local c=nil
  for _,x in ipairs(m.channels or {}) do if x.id==o.channel then c=x end end
  if c==nil or c.active~=o.tid then return nil end
  local m2,code=Mo.switch_member(m,c.id,o.from)
  if code==C('OWN-CHANNEL-SWITCH') then self:save_model(m2);return o.from end
  return nil
end

function App:gl_backup()
  local rc,out=self.ctx:run({'uci','-q','show','network'})
  local sections=U.parse_show(rc==0 and out or '')
  local links={}
  local rl,lo=self.ctx:run({'ls','-1',(self.root or '')..'/etc/rc.d'})
  if rl==0 then for n in string.gmatch(lo,'[^\n]+') do links[#links+1]=n end end
  table.sort(links)
  local up={}
  for _,s in ipairs(sections) do
    local name=s['.name']
    if (s.proto=='wgclient' or s.proto=='ovpnclient') and type(name)=='string' then
      local r2,st=self.ctx:run({'ubus','call','network.interface.'..name,'status'})
      local ok,v=pcall(json.decode,st or '')
      if r2==0 and ok and type(v)=='table' and v.up==true then up[#up+1]=name end
    end
  end
  local hp=io.open((self.root or '')..P.GL_HOTPLUG,'rb')  -- the failover trigger of GL
  if hp then hp:close() end
  local rtp,rules,via,lan=nil,nil,nil,nil
  if self.settings.gl_takeover~='off' then  -- a12-72e: GL's route policy is taken when its global option is '1'
    rtp={enabled=self:rp_enabled(),booted=exists_path((self.root or '')..P.GL_BOOTED)}
    local secs=self:rp_sections()  -- -73 indep: GL's VPN off entirely - every GL VPN rule that is on (+ its client: Nano p3 X3)
    if secs~=nil then rules,via,lan=P.rules_on(secs),P.rules_via(secs),P.rules_lan(secs) end
  end
  local init=exists_path((self.root or '')..'/etc/init.d/vpn-client')  -- -73 indep: GL's VPN service script may be gone
  for _,x in ipairs(links) do if string.find(x,'^[SK]%d%dvpn%-client$') then init=true end end
  return P.gl_backup(sections,links,up,hp~=nil,rtp,rules,via,init,lan,self.settings.gl_takeover~='off')  -- a12-84: the family
end

-- -73 indep: the route_policy rules GL has switched on now; nil = unreadable / absent (see py _rules_on)
function App:rp_sections()
  local rc,out=self.ctx:run({'uci','-q','show','route_policy'})
  if rc~=0 then return nil end
  return (U.parse_show(out or ''))
end
function App:rules_on()
  local secs=self:rp_sections()
  if secs==nil then return nil end
  return P.rules_on(secs)
end

-- route_policy.global.enabled as uci prints it (nil = absent or unreadable)
function App:rp_enabled()
  local rc,out=self.ctx:run({'uci','-q','get','route_policy.global.enabled'})
  if rc~=0 then return nil end
  return (string.gsub(out or '','^%s*(.-)%s*$','%1'))
end

-- a12-72e: GL's own state of the taken items now (see py/ov_main.gl_facts); nil = could not be read
function App:gl_facts(auto,up,full)  -- a12-84: full = GL's VPN family read too (see py gl_facts)
  local root=self.root or ''
  local links=nil
  local rl,lo=self.ctx:run({'ls','-1',root..'/etc/rc.d'})
  if rl==0 then
    links={}
    for n in string.gmatch(lo or '','[^\n]+') do if string.find(n,'^[SK]%d%dvpn%-client$') then links[#links+1]=n end end
    table.sort(links)
  end
  local f={hotplug=exists_path(root..P.GL_HOTPLUG),links=links,rp=self:rp_enabled(),booted=exists_path(root..P.GL_BOOTED),
    rules_on=self:rules_on()}
  if auto then
    local rc,out=self.ctx:run({'uci','-q','show','network'})
    if rc==0 then
      f.auto={}
      for _,sec in ipairs(U.parse_show(out or '')) do
        if (sec.proto=='wgclient' or sec.proto=='ovpnclient') and type(sec['.name'])=='string' then
          f.auto[sec['.name']]=(sec.auto=='0' or sec.auto=='1') and sec.auto or nil
        end
      end
      local names={}  -- -73 indep: the GL VPN clients that exist now (see py gl_facts)
      for _,sec in ipairs(U.parse_show(out or '')) do
        if (sec.proto=='wgclient' or sec.proto=='ovpnclient') and type(sec['.name'])=='string' then names[#names+1]=sec['.name'] end
      end
      table.sort(names)
      f.names=names
      local nr={}  -- Nano a73-netrules X1: GL's uci network VPN rules that exist now (see py gl_facts)
      for _,sec in ipairs(U.parse_show(out or '')) do
        if sec['.type']=='rule' and P.netrule_sec(sec['.name']) then nr[#nr+1]=sec['.name'] end
      end
      table.sort(nr)
      f.netrules=nr
      f.tables=P.gl_client_table_map(U.parse_show(out or ''))  -- a12-98 G-04 (see py)
      if up then  -- -73 indep: the GL VPN clients up now (see py gl_facts)
        f.up={}
        for _,name in ipairs(names) do
          local r2,st=self.ctx:run({'ubus','call','network.interface.'..name,'status'})
          local okj,v=pcall(json.decode,st or '')
          -- F79-4 (see py gl_facts): a GL client whose kernel link exists counts as up too
          if (r2==0 and okj and type(v)=='table' and v.up==true) or exists_path(root..'/sys/class/net/'..name..'/operstate') then f.up[#f.up+1]=name end
        end
        local tables=P.gl_client_tables(U.parse_show(out or ''))  -- F80-2 (see py)
        if #tables>0 then
          local r3,rt=self.ctx:run({'ip','-4','rule','show'})
          if r3==0 then f.iprules=P.gl_rules_left(rt,tables) end
        end
      end
    end
  end
  if full and self:gl_vpn_present() then
    local rc3,ft=self.ctx:run({'sh','-s'},P.FULL_READ,nil,P.FULL_READ_TIMEOUT)  -- F84-01: bounded
    f.full=rc3==0 and P.full_facts(ft) or nil
    if f.full==nil then f.full=false end  -- read but unreadable (py None: 'full' in facts)
  end
  f.full_records=self:full_records()
  return f
end

-- a12-84 (owner 26.11 18:12, THE MAIN GOAL): GL's VPN off COMPLETELY while the mode is on - the rest of GL's VPN family (see py)
function App:gl_vpn_present() return exists_path((self.root or '')..P.GL_RTP) end
function App:full_records()
  local out={}
  for _,n in ipairs(P.FULL_RECORD_NAMES) do if exists_path((self.root or '')..P.GL_FULL_DIR..'/'..n) then out[#out+1]=n end end
  return out
end
function App:full(b,take)  -- the copy as the module uses it (see py _full)
  if type(b)~='table' or b.full==true then return b end
  if (take and self.settings.gl_takeover~='off') or #self:full_records()>0 then
    local c={}
    for k2,v in pairs(b) do c[k2]=v end
    c.full=true
    return c
  end
  return b
end
function App:gl_full_take(why)  -- VPN-OWN-280 (see py gl_full_take)
  if not self:gl_vpn_present() then return nil end
  local rc,out=self.ctx:run({'sh','-s'},P.full_off_text(P.FULL_TAKE,false),nil,60)  -- a12-86: no leftovers (see py)
  local summ=P.full_summary(out)
  local kv={{'why',why},{'ok',rc==0 and summ~=nil}}
  for _,x in ipairs(summ or {}) do kv[#kv+1]=x end
  local code=self:say(C('OWN-GL-FULL-TAKEN'),kv)
  if summ~=nil then  -- F84-03 / F84-08 (see py)
    local sv={}
    for _,x in ipairs(summ) do sv[x[1]]=x[2] end
    local kept={}
    for x in string.gmatch(sv.kept,'[^,]+') do if x~='-' then kept[#kept+1]=x end end
    self:gl_family_said({kept=kept,unread=sv.hooks=='unread' and {'hooks'} or {}})
  end
  return code
end
function App:gl_full_give(reason)  -- VPN-OWN-281 (see py gl_full_give)
  if #self:full_records()==0 then return nil end
  local rc,out=self.ctx:run({'sh','-s'},P.full_on_text(),nil,60)
  local left=nil
  if rc==0 then left=P.full_left(out) end
  local lv=nil
  if left~=nil then lv=#left>0 and table.concat(left,',') or '-' end
  return self:say(C('OWN-GL-FULL-RETURNED'),{{'reason',reason},{'ok',left~=nil and #left==0},{'left',lv}})
end

function App:cmd_enable()  -- a12-103 flash: the enable's record ends with the code it returns (see py)
  local code=self:cmd_enable0()
  self:tlog_end('enable',code)
  return code
end
function App:cmd_enable0()
  local refused=self:flash_ro_refused('enable','owner')  -- a12-107 (see py)
  if refused then return refused end
  local a=self:mode_allowed()  -- stage Б: never without the owner's setting and the confirmed warning
  if not a.ok then
    return self:say(a.code,{{'full_control',self.settings.full_control},{'consent',self.settings.full_control_consent},
      {'warning_version',Mode.WARNING_VERSION}})
  end
  if self:mode()~='off' then  -- Nano n82mode X2: never over a running / enabling / restoring / unknown mode (see py)
    return self:say(C('OWN-PLAN-NOOP'),{{'mode',self:mode()},{'action','enable'}})
  end
  local g=self:gate(false)
  if not g.ok then return self:say(g.code,{{'reasons',join(g.reasons,',')}}) end
  local svc=self:service_ensure('enable')  -- a12-111 rc4c W1: before anything is touched; rc5 (critic B2 LOW-1): after the gate (see py)
  if svc~=nil then return svc end
  local model=self:model()
  if model==nil then return self:say(C('OWN-UCI-UNREADABLE')) end
  -- Codex 22.11 H5: a GL copy left by an unfinished return to GL is the ORIGINAL GL state: never overwritten
  local b=self:gl_backup_read('enable')
  local kept=b~=nil
  local refreshed=false
  if kept and self:mode()=='off' then
    -- a12-72e FIX Н6: kept only while GL still shows our hand-off (an unfinished return); else stale -> prev + a fresh copy (see py)
    local facts=self:gl_facts(true)
    facts.neutral=exists_path((self.root or '')..P.GL_NEUTRAL)
    if not P.gl_backup_unfinished(b,facts) then
      self:gl_backup_retire()
      kept,refreshed=false,true
    end
  end
  if not kept then
    b=self:gl_backup()
    if not self:gl_backup_write(b) then  -- A81-08: both copies on flash and read back BEFORE the first change
      return self:say(C('OWN-GL-BACKUP-UNVERIFIED'),{{'copies',table.concat(App.GL_COPIES,',')}})
    end
    self:records_stale('enable')  -- a12-98 G-06 / G-04: GL runs as GL (see py)
    self:gl_before_write()
  end
  self:boot_notes(model)
  self:wan_mtu_read()
  local rc0=self:enable_claim(kept)  -- A81-09: write first, check after
  if rc0~=nil then return rc0 end
  self:walk_clear()  -- a12-97 (critic A-05): an enable starts every walk clean (see py)
  self:stale_devs_drop(model)  -- a12-97: a tunnel of ours left from an earlier run never comes up with its old peer (see py)
  local t_enable=self.ctx:clock()
  local ovtry=false
  if not self:bring_up(model) then
    local w=self.enable_walk_info or {}
    local m2=self:enable_ovpn_pick(model,w)  -- a12-102: every WireGuard member silent -> the pair on its OpenVPN member (see py)
    local r2=nil
    if m2~=nil then r2=self:converge(m2,self:want(m2),'enable-ovpn',nil,Mo.lane_devs(m2)) end
    if r2~=nil and r2.phase=='COMMITTED' then
      self:save_model(m2)
      self.enable_model,ovtry=m2,true
      self:lanes_sync(m2,true)
    else
      self:converge(model,empty_desired(),'enable-abort',false)
      self:set_mode('off')
      if not kept then self:gl_backup_retire() end  -- GL was never touched: the copy is spent
      local tr=w.tried or {}
      local why=w.why or (#tr>0 and 'silent' or 'plan')
      if m2~=nil then why='plan' end
      self:say(C('OWN-ENABLE-ABORTED'),{{'wg_tried',#tr>0 and table.concat(tr,',') or '-'},{'seconds',w.s or 0},  -- a12-98; a12-102 (see py)
        {'ovpn',#(w.ovpn or {})>0 and table.concat(w.ovpn,',') or '-'},{'ovpn_tried',0},{'why',why}})
      return self:say(C('OWN-JOURNAL-ROLLED-BACK'),{{'step','enable'}})
    end
  end
  model=self.enable_model or model  -- a12-98: the server the enable walk found
  self:dns_ensure(model)
  local glo=self:gl_ovpn_read(b)  -- a12-97 C1: GL's OpenVPN hosts, read BEFORE the hand-off stops them (see py)
  local off=P.gl_off_steps(b)
  local res=E.apply(self.ctx,off,nil,nil,self:p('gl-journal.json'),'gl-off',false,true)
  if res.phase~='COMMITTED' then self:restore('enable-gl-off-failed');self:enable_ovpn_undo();return res.code end  -- nanohigh H17 (see py)
  self:gl_cool_write(glo)  -- from now on the provider may still hold GL's sessions at those hosts
  self:gl_ovpn_gone(glo)  -- a12-104 (stand -103 toggle82): no GL OpenVPN process lives on into the mode «on» (see py)
  b=self:full(b,true)  -- a12-84: the rest of GL's VPN family (also when an older copy was kept)
  if P.gl_full(b) then self:gl_full_take('enable') end
  local taken=P.gl_taken(b)  -- a12-72e: what GL no longer runs
  self:say(C('OWN-GL-TAKEN'),{{'items',#taken>0 and table.concat(taken,',') or '-'}})
  self:set_mode('on')
  E.remove_durable(self:p(App.ORPHAN_MARK))  -- a12-98 G-03: an orphan block of the init ends; a12-103 flash: durably (see py)
  local t_hand=self.ctx:clock()  -- a12-102: the OpenVPN try counts its window and the account's logins from here (see py)
  if self.confirm_daemon then  -- Codex 22.11 H4: the «enable» button: the controller daemon must be alive and through
    local okd,code=self:daemon_start()  -- its first pass, else the enable is rolled back to GL
    if not okd then
      if self.locked then self:enable_ovpn_undo() end  -- nanohigh H17: the rollback under our lock (see py)
      return code
    end
  end
  if ovtry then return self:enable_ovpn_wait(self.enable_walk_info or {},t_enable,t_hand) end  -- a12-102 (see py)
  return self:say(C('OWN-ENABLED'),{{'tunnels',#model.tunnels},{'gl_backup',kept and 'kept' or (refreshed and 'refreshed' or 'new')}})
end

-- a12-97 (C1/C2): the GL stop record in RAM - the hosts GL's OpenVPN clients used when the enable stopped them (see py GL_COOL_FILE)
App.GL_COOL_FILE='gl-ovpn-cool.json'
function App:gl_ovpn_read(b)  -- -> {devs, hosts, any} or nil (no GL OpenVPN client up in the copy), see py
  local up={}
  for _,i in ipairs(type(b)=='table' and type(b.up)=='table' and b.up or {}) do if I.ovpn_client(i) then up[#up+1]=i end end
  if #up==0 then return nil end
  table.sort(up)
  local rc,out=self.ctx:run({'sh','-s'},P.GL_OVPN_READ,nil,10)
  local r=P.gl_ovpn_hosts(rc==0 and out or '')
  if r==nil then return {devs=up,hosts={},any=true} end
  return {devs=#r.devs>0 and r.devs or up,hosts=r.hosts,any=#r.hosts==0}
end
-- a12-104 (stand -103 toggle82): every GL OpenVPN process after the hand-off is waited for up to GL_GONE_WAIT s, one still there is
-- killed; VPN-OWN-384; a client the copy did not know joins the stop record with any=true (see py gl_ovpn_gone) -> the clients seen
function App:gl_ovpn_gone(glo)
  local t0=self.ctx:clock()
  local seen,last=nil,nil
  for _=1,math.floor(P.GL_GONE_WAIT/P.GL_GONE_POLL)+1 do  -- bounded also with a clock that stands still
    local rc,out=self.ctx:run({'sh','-s'},P.GL_OVPN_PIDS,nil,10)
    last=P.gl_ovpn_pids(rc==0 and out or '')
    if last==nil or #last.pids==0 then break end
    seen=last
    if self.ctx:clock()-t0>=P.GL_GONE_WAIT then break end
    self.ctx:sleep(P.GL_GONE_POLL)
  end
  if seen==nil then return {} end
  local left=(last~=nil and #last.pids>0) and last or nil
  if left~=nil then self.ctx:run({'sh','-s','kill'},P.GL_OVPN_PIDS,nil,10) end
  self:say(C('OWN-GL-OVPN-LEFT'),{{'devs',table.concat(seen.devs,',')},{'waited_s',string.format('%.1f',self.ctx:clock()-t0)},
    {'killed',left and #left.pids or 0}})
  local known=type(glo)=='table' and glo.devs or {}
  local isk,new={},false
  for _,d in ipairs(known) do isk[d]=true end
  local all={}
  for _,d in ipairs(known) do all[#all+1]=d end
  for _,d in ipairs(seen.devs) do if not isk[d] then new=true;isk[d]=true;all[#all+1]=d end end
  if new then
    table.sort(all)
    local hosts={}
    for _,h in ipairs(type(glo)=='table' and glo.hosts or {}) do hosts[#hosts+1]=h end
    self:gl_cool_write({devs=all,hosts=hosts,any=true})
  end
  return seen.devs
end
function App:gl_cool_write(glo)  -- the record for the daemon (none = an old one goes) + VPN-OWN-360 once (see py)
  os.remove(self:r(App.GL_COOL_FILE))
  self.glc=nil
  if glo==nil then return end
  pcall(E.write_json,self:r(App.GL_COOL_FILE),{boot=self.ctx:boot_id(),at=self.ctx:clock(),hosts=glo.hosts,any=glo.any==true},false)
  local c={}
  for k,v in pairs(self.settings.ovpn or {}) do c[k]=v end
  c.stops=self.settings.stops
  local wait=require('ov_ovpn').gl_cool_wait(c)
  self:say(C('OWN-OVPN-GL-SESSION'),{{'hosts',#glo.hosts>0 and table.concat(glo.hosts,',') or '-'},{'any',glo.any==true},
    {'devs',#glo.devs>0 and table.concat(glo.devs,',') or '-'},{'wait_s',wait}})
end
function App:glcool_now(now)  -- the record of this boot while its window lasts -> st.glcool or nil (see py)
  -- a12-98 (Nano ret97 X1): the file is looked at on every call and parsed again only when its text changed (another enable of this boot)
  local O=require('ov_ovpn')
  local raw=E.read_file(self:r(App.GL_COOL_FILE))
  if raw==nil then self.glc=nil;return nil end
  local c=self.glc
  if type(c)~='table' or c.raw~=raw then
    local ok,x=pcall(json.decode,raw)
    c={raw=raw,x=ok and E.strip(x) or nil}
    self.glc=c
  end
  local g=c.x
  if type(g)~='table' or g.boot~=self.ctx:boot_id() then return nil end
  local v=O.glcool_norm(g)
  if v==nil or not (now-v.at>=0 and now-v.at<O.GL_COOL_AUTH) then return nil end
  return v
end
function App:stale_devs_drop(model)  -- a link of a tunnel of ours left while the mode was off goes before the bring-up (see py)
  local devs={}
  for _,t in ipairs(model.tunnels or {}) do
    if type(t.dev)=='string' and E.read_file((self.root or '')..'/sys/class/net/'..t.dev..'/ifindex')~=nil then devs[#devs+1]=t.dev end
  end
  for _,d in ipairs(devs) do self.ctx:run({'ip','link','del','dev',d}) end
  if #devs>0 then self:say(C('OWN-ENABLE-STALE-DEV'),{{'devs',table.concat(devs,',')}}) end
  return devs
end

-- A81-08: two copies of GL, the first good one is read; none good = no blind automatic return (see py/ov_main.GL_COPIES)
App.GL_COPIES={'gl-backup.json','gl-backup.2.json'}
function App:gl_backup_read(say)
  for i,name in ipairs(App.GL_COPIES) do
    local b=E.read_json(self:p(name))
    if P.gl_backup_ok(b) then
      if i>1 and say then self:say(C('OWN-GL-BACKUP-SPARE'),{{'reason',say},{'copy',name}}) end
      return b
    end
  end
  return nil
end
local function file_there(p) return E.ro_exists(p) end  -- a12-107 (critic M-3)
function App:gl_backup_any()
  for _,n in ipairs(App.GL_COPIES) do if file_there(self:p(n)) then return true end end
  return false
end
function App:gl_backup_copies()
  local out={}
  for _,n in ipairs(App.GL_COPIES) do if file_there(self:p(n)) then out[#out+1]=n end end
  return #out>0 and table.concat(out,',') or '-'
end
function App:gl_backup_write(b)
  local ok=pcall(function()
    for _,name in ipairs(App.GL_COPIES) do E.write_json(self:p(name),b,true) end
  end)
  if ok then
    for _,name in ipairs(App.GL_COPIES) do if not deep_eq(E.read_json(self:p(name)),b) then ok=false end end
  end
  if not ok then for _,name in ipairs(App.GL_COPIES) do os.remove(self:p(name)) end end
  return ok
end
function App:gl_backup_retire()  -- the copy is spent (GL back or never touched): kept as gl-backup.prev.json; the second goes (A81-08)
  for _,name in ipairs(App.GL_COPIES) do  -- a12-103 flash: the rename and the removal on flash (see py)
    if E.replace_durable(self:p(name),self:p('gl-backup.prev.json')) then break end
  end
  E.remove_durable(self:p('gl-backup.2.json'))
end
function App:return_needs_owner(reason)  -- A81-08: VPN-OWN-226 once per reason in this process (see py)
  self.needs_owner=self.needs_owner or {}
  if not self.needs_owner[reason] then
    self.needs_owner[reason]=true
    self:say(C('OWN-RETURN-NEEDS-OWNER'),{{'reason',reason},{'mode',self:mode()},{'copies',self:gl_backup_copies()}})
  end
  return C('OWN-RETURN-NEEDS-OWNER')
end

-- Codex 22.11 H4/M5: the pid is a live module daemon (its cmdline names ov_main and daemon), not a reused pid
function App:daemon_alive(pid)
  if type(pid)~='number' or pid~=math.floor(pid) or pid<0 or pid>=2^53 then return false end  -- a72d: `%d` raises on a fraction
  local f=io.open((self.root or '')..'/proc/'..string.format('%d',pid)..'/cmdline','rb')
  if not f then return false end
  local cmd=f:read(4096) or '';f:close()
  return string.find(cmd,'ov_main',1,true)~=nil and string.find(cmd,'daemon',1,true)~=nil
end

-- Codex 22.11 H4: start the service (procd -> early + daemon) and wait for a heartbeat of the first controller pass
-- (ready=true) from a live module daemon; on failure the enable is rolled back to GL -> ok, code
function App:daemon_start()
  self:unlock()  -- the init's `early` and the daemon take the module lock themselves
  local root=self.root or ''
  if root~='' then E.write_json(root..'/daemon-start.json',{App.SERVICE_DST,'start'},false)
  else self.ctx:run({App.SERVICE_DST,'start'}) end
  local t0=self.ctx:clock()
  local wait=self.daemon_wait or 120
  local why='timeout'
  while true do
    local hb=E.read_json(self:r('heartbeat.json'))
    if type(hb)=='table' and hb.ready==true and self:daemon_alive(hb.pid) then return true,nil end
    if self:mode()~='on' then why='mode-'..self:mode();break end  -- the daemon's own boot handed control back
    if self.ctx:clock()-t0>=wait then break end
    self.ctx:sleep(0.5)
  end
  local code=self:say(C('OWN-DAEMON-DEAD'),{{'why',why},{'waited',wait}})
  if why=='timeout' and self:lock(60) then self:restore('enable-daemon-dead') end
  return false,code
end

function App:wan_ready()
  local rc,out=self.ctx:run({'ip','-j','-4','route','show','default'})
  local ok,v=pcall(json.decode,out or '')
  if rc~=0 or not ok or type(v)~='table' then return false end
  for _,x in ipairs(v) do
    if type(x)=='table' and x.dst=='default' and string.sub(tostring(x.dev or ''),1,#I.DEV_PREFIX)~=I.DEV_PREFIX then
      return true
    end
  end
  return false
end

-- synchronous, from the init script before netifd (see py/ov_main.App.cmd_early)
-- Codex 22.11 H3: anything but both kill switches proven = VPN-OWN-136 (perm, exit 1): the init then sets its
-- independent minimal block (forwarding off) that the module lifts only at a proven state (guard_lift)
function App:cmd_early()
  local mode=self:mode()
  if mode=='unknown' then  -- Opus 22.11 OP-M7: an unreadable mode file is never «off»: the guard, the daemon decides
    self:say(C('OWN-MODE-UNKNOWN'),{{'when','early'}})
    return self:say(C('OWN-BOOT-GUARD'),{{'mode',mode},{'why','mode-unknown'}})
  end
  if mode=='enabling' or mode=='restoring' then  -- Codex 22.11 H2: interrupted transition, the daemon recovers it
    return self:say(C('OWN-BOOT-GUARD'),{{'mode',mode},{'why','interrupted'}})
  end
  if mode~='on' then return self:say(C('OWN-OFF')) end
  local model=self:model()
  if model==nil then
    self:say(C('OWN-UCI-UNREADABLE'))
    return self:say(C('OWN-BOOT-GUARD'),{{'why','no-model'}})
  end
  if self.settings_bad then self:say(C('OWN-SETTINGS-UNREADABLE'),{{'file',self:p('settings.json')},{'mode','strict'}}) end
  local full=self:want(model)
  local routed=self:killswitch_routes(model)
  local live=self:kept_whole(model,self:kernel(model).observed)
  local r0
  if live~=nil and #(live.links or {})>0 and live.nft_present then
    r0={phase='COMMITTED',kept=true}  -- a service start on a running mode (H4) keeps the live tunnels (see cmd_boot)
  else r0=self:converge(model,E.closed(full),'killswitch') end
  local nft=r0~=nil and r0.phase=='COMMITTED'
  if not (routed and nft) then
    return self:say(C('OWN-BOOT-GUARD'),{{'owned',join(full.owned,',')},{'routing',routed},{'nft',nft},{'why','killswitch'}})
  end
  return self:say(C('OWN-BOOT-KILLSWITCH'),{{'owned',join(full.owned,',')},{'routing',routed},
    {'nft',nft},{'kept',r0.kept==true},{'early',true}})
end

App.GUARD_TABLE='homensai_ov_guard'

-- Codex 22.11 H3: lift the init's minimal block (<ram>/guard.json) at a proven state: our nft kill switch committed
-- or GL back with its route confirmed; the forwarding values from before the block come back
function App:guard_lift(by)
  local g=E.read_json(self:r('guard.json'))
  if g==nil then return false end
  local function val(x) if x=='0' or x=='1' then return x end return '1' end
  local f4=val(type(g)=='table' and g.forward4 or nil)
  local f6=val(type(g)=='table' and g.forward6 or nil)
  -- Opus 22.11 OP-L3: the results are checked; a block that is still there (or a forwarding value not set) keeps
  -- guard.json - the lift is repeated at the next proven state, never forgotten (VPN-OWN-146)
  local failed={}
  if self.ctx:run({'nft','delete','table','inet',App.GUARD_TABLE})~=0 and
     self.ctx:run({'nft','list','table','inet',App.GUARD_TABLE})==0 then
    failed[#failed+1]='nft'  -- the delete failed and the table is still listed (a missing table is fine)
  end
  local ipt=file_there(self:r(P.GUARD_IPT_MARK))  -- a12-106: the init's iptables fallback of the guard (see py)
  if ipt and self.ctx:run({'sh','-c',P.GUARD_IPT_LIFT})~=0 then failed[#failed+1]='iptables' end
  if self.ctx:run({'sysctl','-w','net.ipv4.ip_forward='..f4})~=0 then failed[#failed+1]='net.ipv4.ip_forward' end
  if self.ctx:run({'sysctl','-w','net.ipv6.conf.all.forwarding='..f6})~=0 then failed[#failed+1]='net.ipv6.conf.all.forwarding' end
  if #failed>0 then
    self:say(C('OWN-GUARD-LIFT-FAILED'),{{'by',by},{'failed',join(failed,',')}})
    return false
  end
  os.remove(self:r('guard.json'))
  if ipt then os.remove(self:r(P.GUARD_IPT_MARK)) end
  self:say(C('OWN-BOOT-KILLSWITCH'),{{'guard','lifted'},{'by',by},{'forward_ipv_four',f4},{'forward_ipv_six',f6}})
  return true
end

-- Codex 22.11 H2/H6: the watchdog's way out of an interrupted enabling/restoring (nobody holds the lock)
function App:cmd_recover(by)
  by=by or 'watchdog'
  local mode=self:mode()
  if mode=='unknown' then return self:unknown_mode(by) end
  if mode~='enabling' and mode~='restoring' then
    return self:say(C('OWN-PLAN-NOOP'),{{'mode',mode},{'action','recover'}})
  end
  if mode=='restoring' and self:holding() then return self:hold_check(by) end  -- (14): the block waits for GL's VPN
  self:say(C('OWN-INTERRUPTED'),{{'mode',mode},{'by',by}})
  return self:restore(by..'-'..mode)
end

-- Opus 22.11 OP-M7: mode.json unreadable / empty / unknown value. With a GL copy the return to GL runs (the safe side:
-- our kill switch and the boot block stay until GL is proven back); without a copy GL was never touched: the mode is
-- `off`, the block goes.
function App:unknown_mode(by)
  local marks=Mode.takeover_marks(self.conf)
  if E.read_json(self:p('mode.json'))==nil then  -- A81-10: the file is gone, a takeover mark says GL was switched off by us
    self:say(C('OWN-MODE-MISSING'),{{'when',by},{'marks',#marks>0 and table.concat(marks,',') or '-'}})
  else
    self:say(C('OWN-MODE-UNKNOWN'),{{'when',by}})
  end
  if self:gl_backup_read(by)~=nil then return self:restore(by..'-unknown') end
  if #marks>0 then return self:return_needs_owner(by..'-unknown') end  -- A81-08/10: GL is off by us: never «off» blind
  self:set_mode('off')
  self:guard_lift(by..'-no-copy')
  self:walk_clear()  -- a12-95 (Nano n95og2): this way to off forgets the walk memory too (see py)
  return C('OWN-MODE-UNKNOWN')
end

function App:kept_whole(model,live)  -- a13-153 (Astra 24.12, P0): our tunnels are kept only behind a WHOLE kill switch (see py)
  if live==nil or #(live.links or {})==0 or not live.nft_present or self:nft_whole({observed=live}) then return live end
  self:killswitch_rearm(true)
  local again=self:kernel(model).observed
  if self:nft_whole({observed=again}) then return again end
  if E.read_json(self:r('guard.json'))~=nil then return nil end
  return live
end

function App:cmd_boot()
  local mode=self:mode()
  self:flash_sweep()  -- a12-103 flash: the leftovers of a cut write, then the transitions the cut interrupted (see py)
  self:tlog_boot(({on='continue',off='none',enabling='return-gl',restoring='return-gl'})[mode] or 'unknown')
  if mode=='unknown' then return self:unknown_mode('boot') end
  if mode=='enabling' or mode=='restoring' then
    self:say(C('OWN-INTERRUPTED'),{{'mode',mode}})
    return self:restore('boot-'..mode)  -- the init's guard holds the LAN closed until GL is proven back
  end
  if mode~='on' then return self:say(C('OWN-OFF')) end
  local a=self:mode_allowed()
  if not a.ok and not a.bad then  -- stage Б: the owner turned the setting off - everything goes back to GL
    self:say(a.code,{{'when','boot'}})
    return self:restore('setting-off')
  end
  local g=self:gate(true)
  if not g.ok and #G.confirmed(g,g.unread)==0 then
    -- Fable F-M3: an unread fact is not a refusal - stay with the kill switch, the tick gate reads again
    self:say(C('OWN-GATE-UNREADABLE'),{{'facts',join(g.unread,',')},{'reasons',join(g.reasons,',')},{'when','boot'}})
  elseif not g.ok then
    self:say(g.code,{{'reasons',join(g.reasons,',')}})
    return self:restore('boot-gate')
  end
  local gj=E.read_json(self:p('gl-journal.json'))
  if type(gj)=='table' and type(gj.journal)=='table' then
    local act=J.on_boot(gj.journal,self.ctx:boot_id())
    if act.action=='gl-revert' or act.action=='gl-restore' then
      self:say(act.code,{{'action',act.action}})
      return self:restore('boot-'..act.action)
    end
  end
  local model=self:model()
  if model==nil then return self:restore('boot-no-model') end
  local routed=self:killswitch_routes(model)  -- a13-148 (CI py39 KillSwitchOffLane): the kill switch FIRST, before any kernel read (see py)
  local live0=self:kernel(model).observed
  if live0==nil then live0=self:kernel(model).observed end  -- a13-148 (Codex 148 r1 #6): read once more (see py)
  if not (live0~=nil and #live0.links>0 and live0.nft_present) then  -- a13-148 (Codex 147 r1 #3): only a COLD boot (see py)
    local moved
    model,moved=PV.boot_model(model)  -- critic -111 C1 / M1 (see py)
    if moved then self:save_model(model) end
  end
  self:boot_notes(model)
  local full=self:want(model)
  local live=self:kept_whole(model,live0)  -- a13-148 (Codex 148 r1 #6): ONE observation decides the boot (see py)
  local r0
  if live~=nil and #live.links>0 and live.nft_present then
    r0={phase='COMMITTED',kept=true}  -- a daemon restart in the same boot keeps the live tunnels (see py/ov_main.cmd_boot)
  else r0=self:converge(model,E.closed(full),'killswitch') end
  self:say(C('OWN-BOOT-KILLSWITCH'),{{'owned',join(full.owned,',')},{'routing',routed},
    {'nft',r0~=nil and r0.phase=='COMMITTED'},{'kept',r0~=nil and r0.kept==true}})
  if r0~=nil and r0.phase=='COMMITTED' then
    self:guard_lift('boot-killswitch')  -- Codex 22.11 H3: policy proven
    -- a12-108 laneboot (stand -107 30.11 01:12:02): the lane sets are filled BEFORE boot-pair - after a reboot they are new and empty, a
    -- lane target got no mark and the pair's rule carried it until boot-all (see py/ov_main.cmd_boot); an owner-off lane has no set (effective)
    self:lanes_sync(model,true)
  end
  local t0=self.ctx:clock()
  while not self:wan_ready() do
    if self.daemon then self:heartbeat() end
    if self.ctx:clock()-t0>=self.settings.wan_wait then
      self:say(C('OWN-WAN-WAIT'),{{'seconds',self.settings.wan_wait}})
      break
    end
    self.ctx:sleep(0.5)
  end
  self:wan_mtu_read()  -- stage A (R10)
  local r1
  if r0~=nil and r0.kept then r1=r0  -- a72d O5 (py twin): live tunnels - no pair-only pass (it would take the lanes down and rebuild them)
  else r1=self:converge(model,self:want(model,self:pair_ids(model)),'boot-pair') end
  if r1 and r1.phase=='COMMITTED' then
    self:bt_mark('tun')  -- a12-108 tg: the «Own VPN» tunnels of the boot are up (see py)
    self:dns_ensure(model)
    -- Nano ae70095b X2: the full state AFTER the WAN MTU read (else boot-all would undo the WAN MTU of boot-pair)
    -- a12-103 (stand powercut t4): the boot never waits for a lane tunnel's handshake, like the enable (see py/ov_main.cmd_boot)
    local r2=self:converge(model,self:want(model),'boot-all',nil,Mo.lane_devs(model))
    if r2 and r2.phase=='COMMITTED' then self:lanes_sync(model,not (r0~=nil and r0.phase=='COMMITTED')) end  -- Ф3: forced only when the kill switch did not fill (a12-108)
  else
    self:boot_cold()  -- a12-102: the boot pair got no handshake - the cold WAN window of the boot (see py)
  end
  return C('OWN-PLAN-READY')
end

-- a12-102 (stand -101 c3): the cold WAN window after a boot pair that did not come up; the WAN not answering yet = down (see py boot_cold)
function App:boot_cold()
  if not ((self.settings.wan_cold or 0)>0) then return nil end
  local now=self.ctx:clock()
  local up=self:wan_up()
  if up then return nil end  -- walkfix M1: the WAN answers already - no cold window, the same rules as without a reboot (see py)
  local st=E.read_json(self:r('ctl.json'))
  if type(st)~='table' then st={} end
  st.wan_up=now
  if not up then st.wan='down';st.wan_dn=now;st.wan_since=now end
  E.write_json(self:r('ctl.json'),st,false)
  return self:say(C('OWN-WAN-COLD'),{{'seconds',self.settings.wan_cold},{'boot',true},{'wan',up==true}})
end

-- Ф2 (C-3): a probe THROUGH the tunnel, two targets, timeout from the measured RTT -> {ok, rtt} (see py/ov_main.probe)
function App:probe(dev,timeout)
  timeout=timeout or 1
  for i=1,math.min(2,#self.settings.probe_targets) do
    local rc,out=self.ctx:run({'ping','-n','-q','-c','1','-W',tostring(timeout),'-I',dev,self.settings.probe_targets[i]})
    if rc==0 then
      local avg=string.match(out or '','= [%d%.]+/([%d%.]+)/')
      return {ok=true,rtt=avg and tonumber(avg) or nil}
    end
  end
  return {ok=false}
end

-- Ф2 (ROADMAP 11): «no WAN» != «tunnel dead» (see py/ov_main.wan_up)
function App:wan_up()
  if not self:wan_ready() then return false end
  local targets=self.settings.wan_targets
  if type(targets)~='table' or #targets==0 then targets=self.settings.probe_targets end  -- Nano F2 p3-D2
  for i=1,math.min(2,#targets) do
    if self.ctx:run({'ping','-n','-q','-c','1','-W','1',targets[i]})==0 then self.wan_tcp=false;return true end
  end
  -- Ф3: ICMP filtered by the provider -> a TCP connection outside the VPN counts (see py/ov_main.wan_up)
  local list=type(self.settings.wan_tcp)=='table' and self.settings.wan_tcp or {}
  for idx=1,math.min(2,#list) do  -- the first two entries, like the Python twin
    local hp=list[idx]
    local ip,port=string.match(type(hp)=='string' and hp or '','^(%d+%.%d+%.%d+%.%d+):(%d+)$')
    if ip and I.ipv4(ip) and tonumber(port)>=1 and tonumber(port)<=65535 then
      local rc=self.ctx:run({'curl','-s','-o','/dev/null','--connect-timeout','1','--max-time','2','http://'..ip..':'..port..'/'})
      if rc==0 or rc==1 or rc==8 or rc==18 or rc==35 or rc==52 or rc==56 then
        if not self.wan_tcp then self:say(C('OWN-WAN-TCP'),{{'target',hp},{'rc',rc}}) end
        self.wan_tcp=true
        return true
      end
    end
  end
  return false
end

-- owner 23.11 (stage V behaves LIKE THE PRODUCT): see py/ov_main.product_apply
local PRODUCT_UCI={'recovery_return_policy','recovery_primary_stable','recovery_rescue_stable','recovery_priority_member','server_order',
  'server_first','server_first_total','server_warm','server_warm_every','server_first_fresh_s','lanes_character','net_freeze_reboot','account_sessions_limit','account_sessions_other',
  'online_carrier_s','online_reserve_s','online_sweep_s','online_fresh_s','online_strict'}  -- a12-98 AR-06: no server_bridge (see py); a13-137 stage 5
local PRODUCT_EVERY=60

-- owner 23.11 (17:00): ONE owner of the tunnels while the mode is on, see py/ov_main.gl_failover / gl_watch
local GL_SWITCH_PROCS={'tunnel-switch.sh','vpn-failover-watcher.sh'}
local GL_PROFILES_CMD={'sh','-c','cat /etc/vpn_profiles.d/* 2>/dev/null | sha256sum'}
local GL_WATCH_EVERY=60
function App:gl_failover()
  local rc,out=self.ctx:run({'ps','w'})
  local running={}
  for _,n in ipairs(GL_SWITCH_PROCS) do if rc==0 and string.find(out or '',n,1,true) then running[#running+1]=n end end
  table.sort(running)
  local rc2,out2=self.ctx:run(GL_PROFILES_CMD)
  local full=rc2==0 and string.match(out2 or '','^(%x+)') or nil
  local h=(full and #full==64) and string.sub(full,1,12) or nil
  local hp=io.open((self.root or '')..P.GL_HOTPLUG,'rb')  -- true = GL's failover trigger is in the hotplug directory
  if hp then hp:close() end
  return {running=running,profiles=h,hotplug=(hp~=nil)}
end

function App:gl_watch(force)
  local now=self.ctx:clock()
  if not force and self.glw_t~=nil and now-self.glw_t<self.settings.gl_watch then return end
  self.glw_t=now
  self:service_refresh()  -- F80-3
  self:gl_heal(now)  -- a12-93: the check's own time (see py gl_heal)
  local g=self:gl_failover()
  if self.glw0==nil then
    self.glw0=g.profiles or false
    E.write_json(self:r('gl-profiles.json'),{profiles=g.profiles or json.null},false)  -- the status (a separate process) compares with it
  end
  local changed=g.profiles~=nil and self.glw0~=false and g.profiles~=self.glw0
  local key=table.concat(g.running,',')..'|'..tostring(changed)..'|'..tostring(g.hotplug)
  if (#g.running>0 or changed or g.hotplug) and key~=self.glw_key then
    self:say(C('OWN-GL-FAILOVER-ACTIVE'),{{'scripts',#g.running>0 and table.concat(g.running,',') or '-'},{'profiles_changed',changed},{'gl_hotplug',g.hotplug}})
  end
  self.glw_key=key
end
-- a12-72e (owner 24.11 08:20): the healer - a taken GL item that came back is taken again (VPN-OWN-157), see py/ov_main.gl_heal
local function deq(a,b)  -- F84-06: deep equality of two decoded JSON values (the last family read)
  if type(a)~='table' or type(b)~='table' then return a==b end
  for k,v in pairs(a) do if not deq(v,b[k]) then return false end end
  for k,_ in pairs(b) do if a[k]==nil then return false end end
  return true
end
function App:gl_heal(t0)  -- a12-93: t0 = the time the check STARTED, the pauses count from it (see py)
  t0=t0 or self.ctx:clock()
  if self:mode()~='on' then return {} end
  local b=self:gl_backup_read()
  if b==nil then return {} end
  b=self:full(b,true)  -- a12-84: the family is watched too (a copy of an older build as well)
  local full=P.gl_full(b)
  local facts=self:gl_facts(true,true,full)  -- -73 indep: the clients' autostart and state too
  if full and facts.full~=nil then
    self:beat()  -- F84-01: the family read may take up to FULL_READ_TIMEOUT s (see py)
    self:gl_family_said(facts.full)
  end
  local drift=P.gl_drift(b,facts)
  local st=E.read_json(self:r('gl-takeover.json'))
  st=type(st)=='table' and st or {}
  local fam=st.family
  if full and facts.full~=nil then fam=facts.full end
  if fam==false then fam=json.null end
  if #drift==0 and deq(fam,st.family) then return {} end
  local healed=type(st.healed)=='table' and st.healed or {}
  local failed={}
  if type(st.failed)=='table' then for _,x in ipairs(st.failed) do failed[#failed+1]=x end end
  local nxt=type(st.next)=='table' and st.next or {}
  local fails=type(st.fails)=='table' and st.fails or {}
  local now=t0
  local due={}
  for _,i in ipairs(drift) do if not (type(nxt[i])=='number' and now<nxt[i]-P.HEAL_EARLY) then due[#due+1]=i end end
  local function took(item,ok,family)
    if ok then
      local n=healed[item]
      healed[item]=((type(n)=='number' and n==math.floor(n)) and n or 0)+1
      nxt[item]=now+P.gl_heal_wait(healed[item],self.settings.gl_watch,self.settings,item)  -- Nano a72e p2 X3: back-off
      local keep={}
      for _,x in ipairs(failed) do if x~=item then keep[#keep+1]=x end end
      failed=keep
      fails[item]=nil
      self:say(C('OWN-GL-RETAKEN'),{{'item',item},{'ok',true}})
      return
    end
    if family then  -- F84-04: a family piece that does not go is retried with a growing pause (see py)
      local k=fails[item]
      fails[item]=((type(k)=='number' and k==math.floor(k)) and k or 0)+1
      nxt[item]=now+P.gl_heal_wait(fails[item],self.settings.gl_watch,self.settings)
    end
    if not contains(failed,item) then
      failed[#failed+1]=item
      self:say(C('OWN-GL-RETAKEN'),{{'item',item},{'ok',false}})
    end
  end
  local fdue={}
  for _,item in ipairs(due) do
    if contains(P.FULL_ITEMS,item) then fdue[#fdue+1]=item
    else
      -- -73 indep: the command from the facts just read (rules / clients / autostart that came back)
      local argv,stdin=P.gl_heal_cmd(item,b,facts)
      local rc=self.ctx:run(argv or P.gl_heal_steps({item})[1],stdin)
      took(item,rc==0,false)
    end
  end
  local batch=P.gl_heal_batch(fdue)
  if #batch>0 then  -- F84-01: ONE family command per tick (bounded), a heartbeat after it (see py)
    local rc=self.ctx:run({'sh','-s'},P.full_off_text(batch,true),nil,P.FULL_ITEM_TIMEOUT)
    self:beat()
    for _,item in ipairs(batch) do took(item,rc==0,true) end
  end
  if next(fails)==nil then fails=json.decode('{}') end
  pcall(E.write_json,self:r('gl-takeover.json'),{healed=healed,failed=failed,next=nxt,fails=fails,family=fam},false)  -- a full tmpfs never stops the daemon
  return drift
end
function App:beat()  -- F84-01: a heartbeat in the middle of a long step of the daemon (see py _beat)
  if self.daemon then self:heartbeat(self.hb_ready) end
end
function App:gl_family_said(fam)  -- F84-03 / F84-08: VPN-OWN-282 / 283 when they change (see py _gl_family_said)
  if type(fam)~='table' then return end
  local kept,unread={},{}
  for _,x in ipairs(fam.kept or {}) do kept[#kept+1]=x end
  for _,x in ipairs(fam.unread or {}) do unread[#unread+1]=x end
  table.sort(kept);table.sort(unread)
  local old=E.read_json(self:r('gl-family-said.json'))
  old=type(old)=='table' and old or {}
  local ok_=type(old.kept)=='table' and old.kept or nil
  local ou=type(old.unread)=='table' and old.unread or nil
  local sk,su=deq(kept,ok_ or false),deq(unread,ou or false)
  if sk and su then return end
  if #kept>0 and not sk then self:say(C('OWN-GL-REMOTE-KEPT'),{{'kept',table.concat(kept,',')}}) end
  if #unread>0 and not su then self:say(C('OWN-GL-HOOKS-UNREAD'),{{'items',table.concat(unread,',')},{'why','fw4'}}) end
  pcall(E.write_json,self:r('gl-family-said.json'),{kept=#kept>0 and kept or json.decode('[]'),unread=#unread>0 and unread or json.decode('[]')},false)
end

-- E82-03 (review -82): the keys the page «Настройки» saves; the running daemon takes them over on the mark <ram>/settings.changed (see py
-- App.RELOAD_KEYS / settings_reload)
App.RELOAD_KEYS={'warm_best','fails_needed'}
for _,k in ipairs(BRIDGE_KEYS) do App.RELOAD_KEYS[#App.RELOAD_KEYS+1]=k end
for _,k in ipairs({'hold_gl','bridge','stops','ovpn','net_mode','direct_ifaces','usb_logs','usb_state','usb_warn_new','news','news_channel','gl_ui','nord_keys','glog','glog_flash','glog_flash_mb','glog_usb_mb','glog_flash_hours','glog_flash_hours_nostick','glog_usb_days','flash_rated_cycles'}) do App.RELOAD_KEYS[#App.RELOAD_KEYS+1]=k end  -- a12-107: + net_mode, direct_ifaces, usb_logs; a12-108: + usb_state; a12-110: + usb_warn_new
for _,k in ipairs(ANALOG_KEYS) do App.RELOAD_KEYS[#App.RELOAD_KEYS+1]=k end  -- a12-110 (see py)
App.RELOAD_KEYS[#App.RELOAD_KEYS+1]='tput_url'
App.RELOAD_KEYS[#App.RELOAD_KEYS+1]='test'  -- a12-110 integ (see py)
for _,k in ipairs(TEST_KEYS) do App.RELOAD_KEYS[#App.RELOAD_KEYS+1]=k end
for _,k in ipairs(PROV_KEYS) do App.RELOAD_KEYS[#App.RELOAD_KEYS+1]=k end  -- a12-111 (see py)
for _,k in ipairs(LOSS_KEYS) do App.RELOAD_KEYS[#App.RELOAD_KEYS+1]=k end  -- a12-112 loss (see py)
for _,k in ipairs(ONLINE_KEYS) do App.RELOAD_KEYS[#App.RELOAD_KEYS+1]=k end  -- a13-137 stage 5 (see py)
App.RELOAD_FLAG='settings.changed'
function App:settings_reload()
  local f=self:r(App.RELOAD_FLAG)
  local h=io.open(f,'rb')
  if h then
    h:close()
    if not os.remove(f) then return {} end  -- the mark goes first, then the file is read (see py)
    self.reload_due=true  -- a13-149 (Codex 149 #3): due until settings.json was read (see py)
  end
  if not self.reload_due then return {} end
  if self.settings_bad then self.reload_due=false;return {} end
  local s=E.read_json(self:p('settings.json'))
  if type(s)~='table' then return {} end
  self.reload_due=false
  local before={}
  for _,k in ipairs(App.RELOAD_KEYS) do before[k]=self.settings[k] end
  for _,k in ipairs(App.RELOAD_KEYS) do
    if s[k]~=nil and setting_ok(k,SETTINGS[k],s[k]) then self.settings[k]=s[k] else self.settings[k]=SETTINGS[k] end
  end
  self:product_apply(true)
  local changed={}
  for _,k in ipairs(App.RELOAD_KEYS) do if not deep_eq(self.settings[k],before[k]) then changed[#changed+1]=k end end
  table.sort(changed)
  if #changed>0 then
    for _,t in pairs(self.ov or {}) do
      local c={}
      for k,v in pairs(self.settings.ovpn or {}) do c[k]=v end
      c.stops=self.settings.stops
      t.cfg=c
    end
    self:event('settings-reloaded '..table.concat(changed,','))
  end
  return changed
end

function App:product_apply(force)
  if self.settings.follow_product~=true then return end
  local now=self.ctx:clock()
  if not force and self.prod_t~=nil and now-self.prod_t<PRODUCT_EVERY then return end
  self.prod_t=now
  local unread,vals={},{}
  for _,k in ipairs(PRODUCT_UCI) do
    local v=self:uci_fact('homensai_vpn.main.'..k,k,unread)
    if not contains(unread,k) then if v==nil then vals[k]=false else vals[k]=v end end  -- false = read, unset
  end
  local got=product_map(vals)
  local chars,nw=got.lane_chars,got.netwd_enabled
  got.lane_chars=nil;got.netwd_enabled=nil
  for k,v in pairs(got) do self.settings[k]=v end
  if chars~=nil then self.lane_chars=chars end
  if nw~=nil then
    local n={}
    for k,v in pairs(type(self.settings.netwd)=='table' and self.settings.netwd or {}) do n[k]=v end
    n.enabled=nw;self.settings.netwd=n
  end
  local shown={}
  for k,v in pairs(got) do shown[k]=v end
  if chars~=nil then shown.lane_chars=chars end
  if nw~=nil then shown.netwd_enabled=nw end
  -- Fable a1280 H1 + a12-108 (stand 29.11 19:17: a line every ~11 s from the one-shot RPC processes): only the daemon says it, on a
  -- real change (a deep comparison: cjson's key order is not stable between two tables)
  if self.daemon and not self.status_only and not deep_eq(shown,type(self.prod)=='table' and self.prod or {}) then
    self:event('product-settings '..json.encode(shown))
  end
  self.prod=shown
end

function App:ctl_cfg()
  local out={}
  for _,k in ipairs(CTL_KEYS) do out[k]=self.settings[k] end
  for _,k in ipairs(PROV_KEYS) do out[k]=self.settings[k] end  -- a12-111 (see py)
  for _,k in ipairs(LOSS_KEYS) do out[k]=self.settings[k] end  -- a12-112 loss: loss_bad for the walk (see py)
  out.pending_wait=self.settings.dead_wait  -- Ф3 async judgement; stage A (T2): only after the dead threshold
  return out
end

function App:note_once(st,code,fields)
  if st._note~=code then self:say(code,fields) end
  st._note=code
end

-- a12-81: the owner took away the server a tunnel stands on (see py own_gone / own_leave / own_purge)
function App:own_gone(model)
  local out=Mo.leaving(model)
  for _,e in ipairs(Mode.ovpn_members(model)) do
    local t=self.ov[e.id]
    if t~=nil and t.job==nil and t.idx~=nil and t.dev~=nil then
      local sv=(t.entry.servers or {})[t.idx+1]
      if sv~=nil and not PF.host_ok(t.entry,sv) then out[#out+1]=e.id end
    end
  end
  return out
end
function App:own_leave(full,model,st,act,probes,now,cfg,lcfg,wan,facts)
  local gone=self:own_gone(model)
  if #gone==0 then self.own_note=nil;return st,act end  -- a12-89: the next leave is said again
  local la
  la,st=Ctl.decide_leave(model,st,probes,now,cfg,lcfg,wan,facts,gone)
  local said,now_said=self.own_note or {},{}  -- a12-89: every (tunnel, code) once while it lasts (see py)
  for _,n in ipairs(la.notes) do
    local note=tostring(n.tunnel)..' '..tostring(n.code)
    now_said[note]=true
    if not said[note] then
      local f={{'tunnel',n.tunnel},{'leave',true},{'retry_at',n.retry_at}}
      if n.rule then f[#f+1]={'rule',n.rule} end
      self:say(n.code,f)
    end
  end
  self.own_note=#la.notes>0 and now_said or nil
  if self:refuse_skip(model,la) then return st,act end  -- a12-83 R82-07
  if la['do']=='switch' then
    local refused=Mode.switch_refused(model,la.tunnel,Mode.alive_devs(self.ovcheck))
    if refused then
      st=Ctl.after(st,la,false,now,cfg)
      self:say(refused,{{'channel',la.channel},{'to',la.tunnel},{'from',la.from},{'leave',true}})
    else
      local m2=Mo.switch_member(full,la.channel,la.tunnel)
      local res=self:converge(m2,self:want(m2),'switch',nil,Mo.others_async(m2,la.tunnel))
      local ok=res~=nil and res.phase=='COMMITTED'
      if ok then self:save_model(m2) end
      local verdict=ok;if res==nil then verdict=nil end  -- A81-07: no plan (kernel unread) = no verdict
      st=Ctl.after(st,la,verdict,now,cfg)
      self:say(la.code,{{'channel',la.channel},{'to',la.tunnel},{'from',la.from},{'leave',true},{'phase',res and res.phase or nil}})
    end
  elseif la['do']=='server' then
    if Mode.is_ovpn(model,la.tunnel) then st=self:ovpn_action(la,st,now,cfg,model)
    else st=self:run_action(full,la,st,now,cfg,la.wait~=true) end
  else return st,act end
  return st,la
end
function App:own_purge(model)
  local busy={}
  for _,t in pairs(self.ov) do
    local srv=t.entry.servers or {}
    local l={t.idx}
    if t.job~=nil then l[#l+1]=t.job.idx end
    for _,i in ipairs(l) do local s=srv[i+1];if s~=nil and type(s.id)=='string' then busy[#busy+1]=s.id end end
  end
  if not Srv.purgeable(model,busy) then return model end
  local m,sec,gone,psk=Srv.purge(model,self.ctx.secrets,busy)
  if psk then
    E.write_json(self:p('secrets.json'),sec,true)
    os.execute('chmod 600 '..App.qsh(self:p('secrets.json')))
    self.ctx.secrets=sec
  end
  self:save_model(m)
  for _,sid in ipairs(gone) do self:say(C('OWN-EDIT-REMOVED'),{{'server',sid}}) end
  return m
end

-- the safety self-check of every tick (see py App.tick_guard): the nft table / our iptables part, and (A81-04) every ip rule and
-- blackhole of the applied state; anything missing = the boot repair. -> kernel read, repaired
function App:tick_guard(full)
  local k=self:kernel(full)
  local o=k.observed
  if o==nil then return k,false end
  self:rule_foreign_note(k)
  if type(k.foreign_routes)=='table' and #k.foreign_routes>0 then
    -- a13-137 R2-1 (Codex 6.3 re-review №1, CRITICAL): the guard removes a foreign route of our tables itself, reads again, VPN-OWN-713,
    -- and repairs the nft table below whatever the plan says (see py)
    local broken0=(not o.nft_present) or o.nft_broken==true or (self:fw_backend()=='ipt' and not o.ipt_hooked)
    local rb0=o.nft_broken==true  -- R11 (see py)
    k=self:route_foreign_clear(full,k.foreign_routes)
    o=k.observed
    if o==nil then
      if broken0 then  -- a13-137 R3-1: seen broken, the read failed - rewrite the nft table now (see py)
        self:say(C('OWN-BOOT-KILLSWITCH'),{{'repair',true},{'broken',true}})
        self:killswitch_rearm(rb0)
      end
      return k,true
    end
  else
    self.route_foreign_said=nil
  end
  -- a13-137 C2: our table without its LAN-blocking part is repaired like a missing one (see py)
  local tbl=(not o.nft_present) or o.nft_broken==true or (self:fw_backend()=='ipt' and not o.ipt_hooked)
  local c=self:applied_ref()  -- R18: the trusted applied state (see py)
  local ref=type(c)=='table' and c or self:want(full)
  local live,lseen={},{}  -- a13-137 C1: the alive OpenVPN devices (see py)
  for _,d in pairs(Mode.alive_devs(self.ovcheck)) do if not lseen[d] then lseen[d]=true;live[#live+1]=d end end
  table.sort(live)
  local miss=P.routing_missing(ref,o,live)
  if not tbl and #miss==0 then self.guard_note=nil;return k,false end
  if tbl then
    local f={{'repair',true}}
    if o.nft_present then f[#f+1]={'broken',true} end
    self:say(C('OWN-BOOT-KILLSWITCH'),f)
  end
  self:killswitch_routes(full)  -- review 26.11: the same coverage as at boot (effective inside)
  self:converge(full,self.frozen and ref or self:want(full),'repair')  -- a12-83 R82-12: frozen = the guard only (see py)
  k=self:kernel(full)
  if tbl then  -- a13-137 F1 (review C1): the repair confirmed by the next read (see py)
    local done=self:nft_whole(k)
    if not done then
      -- a13-137 R2-1: converge refused or failed - the nft table written WITHOUT the plan and read again (see py); R11: removed and
      -- written anew (one atomic nft -f)
      self:killswitch_rearm(true)
      k=self:kernel(full)
      done=self:nft_whole(k)
    end
    if not done then self:say(C('OWN-BOOT-KILLSWITCH'),{{'repair',true},{'ok',false}}) end
  end
  if #miss>0 then
    local left=k.observed~=nil and P.routing_missing(ref,k.observed,live) or nil
    local ok=left~=nil and #left==0
    local note=table.concat(miss,',')..'|'..tostring(ok)
    if note~=self.guard_note then
      local f={{'missing',table.concat(miss,',')},{'ok',ok}}
      if left~=nil and #left>0 then f[#f+1]={'left',table.concat(left,',')} end
      self:say(C('OWN-ROUTING-REPAIRED'),f)
    end
    self.guard_note=note
  end
  return k,true
end

function App:nft_whole(k)  -- a13-137 R2-1 (see py App._nft_whole)
  local o=type(k)=='table' and k.observed or nil
  return type(o)=='table' and o.nft_present==true and o.nft_broken~=true and (self:fw_backend()~='ipt' or o.ipt_hooked==true)
end

App.ROUTE_TYPES={unicast=true,['local']=true,broadcast=true,multicast=true,throw=true,unreachable=true,prohibit=true,blackhole=true,nat=true,anycast=true}
-- a13-137 R2-1: the exact `ip route del` of one foreign route of our table, or nil (see py App.route_foreign_argv)
function App.route_foreign_argv(f)
  local dst,dev,t=f.dst,f.dev,f.table
  if type(t)~='number' or t~=math.floor(t) or type(dst)~='string' or type(dev)~='string' then return nil end
  if not (dst=='default' or dst:match('^[%x.:]+$') or dst:match('^[%x.:]+/%d%d?%d?$')) then return nil end
  if dev=='?' then  -- a13-137 R11: a multipath route - by dst + proto (+ metric), one route of the table, never ours (see py)
    local pr,m=f.proto,f.metric
    if f.one~=true or type(pr)~='string' or #pr<1 or #pr>16 or not pr:match('^[a-z0-9_]+$') or pr=='199' or pr=='0' or pr=='unspec' then
      return nil  -- R12: proto 0 / unspec names no protocol (see py)
    end
    local a={'ip','route','del',dst,'table',tostring(t),'proto',pr}
    if type(m)=='number' and m>=0 and m==math.floor(m) then a[#a+1]='metric'; a[#a+1]=string.format('%d',m) end
    return a
  end
  if App.ROUTE_TYPES[dev] then
    if dev=='unicast' or (dev=='blackhole' and dst=='default') then return nil end  -- R12: `del unicast <dst>` = any route (see py)
    return {'ip','route','del',dev,dst,'table',tostring(t)}
  end
  if #dev<1 or #dev>15 or not dev:match('^[%w_.@-]+$') then return nil end
  return {'ip','route','del',dst,'dev',dev,'table',tostring(t)}
end

-- a13-137 R2-1 (Codex 6.3 re-review №1): every foreign route deleted, the kernel read again, VPN-OWN-713 once per change (see py)
function App:route_foreign_clear(full,foreign)
  local removed=0
  for _,f in ipairs(foreign) do
    local argv=App.route_foreign_argv(f)
    if argv~=nil and self.ctx:run(argv)==0 then removed=removed+1 end
  end
  local k=self:kernel(full)
  local left=foreign
  if k.observed~=nil then left=type(k.foreign_routes)=='table' and k.foreign_routes or {} end
  local parts={}
  for i,x in ipairs(foreign) do parts[i]=string.format('%s/%s/%s',tostring(x.table),tostring(x.dst),tostring(x.dev)) end
  local key=table.concat(parts,';')..'|'..#left
  if key~=self.route_foreign_said then
    local f0=foreign[1]
    self:say(C('OWN-ROUTE-FOREIGN-REMOVED'),{{'count',#foreign},{'table',f0.table},{'dst',f0.dst},{'dev',f0.dev},{'removed',removed},
                                             {'left',#left},{'ok',#left==0}})
    self.route_foreign_said=key
  end
  return k
end

-- a13-137 C6/C7: a foreign rule in the module's priority range - never deleted, said once per change, VPN-OWN-711 (see py App.rule_foreign_note)
function App:rule_foreign_note(k)
  local f=type(k.foreign_rules)=='table' and k.foreign_rules or {}
  local parts={}
  for i,x in ipairs(f) do parts[i]=string.format('%d/%s/%s',x.prio,x.table,x.keys) end
  local key=table.concat(parts,';')
  if key~=(self.rule_foreign_said or '') then
    if #f>0 then self:say(C('OWN-RULE-FOREIGN'),{{'count',#f},{'prio',f[1].prio},{'table',f[1].table},{'keys',f[1].keys}}) end
    self.rule_foreign_said=key
  end
end

-- A81-02: the networks the owner set to «напрямую» are left to GL's firewall - said once per change (see py App.direct_note)
function App:direct_note()
  local d=Mo.desired({channels={},tunnels={}},nil,{direct=self:net_plan().direct,wan=self.wan_devs}).direct or {}  -- a12-107: + net_mode
  local key=table.concat(d,',')
  if key~=self.direct_said then
    if #d>0 or (self.direct_said or '')~='' then self:say(C('OWN-NET-DIRECT'),{{'direct',#d>0 and key or '-'}}) end
    self.direct_said=key
  end
end

-- A81-07: the kernel could not be read = UNKNOWN, never «every probe failed» (see py App.kernel_unread)
App.KERNEL_UNREAD_SAY=3
function App:kernel_unread(k)
  self.unread=(self.unread or 0)+1
  if self.unread==App.KERNEL_UNREAD_SAY then self:say(C('OWN-KERNEL-UNREAD'),{{'ticks',self.unread},{'read',k.code}}) end
  if self.unread%App.KERNEL_REARM_EVERY==0 then self:killswitch_rearm() end
  return k.code or C('OWN-STATE-UNKNOWN')
end
App.KERNEL_REARM_EVERY=10  -- a12-98 (review ARCH-96 AR-20): see py
function App:applied_ref()  -- a13-137 R15: the applied desired state by the rule of hint() (see py applied_ref)
  local st=E.read_json(self:r('state.json'))
  local jr=E.read_json(self:r('journal.json'))
  local written=type(st)=='table' and K.nft_meta_text(st.nft)~=nil  -- R16 (see py)
  if type(jr)=='table' and type(jr.journal)=='table' and not (jr.state_written==true and written) then
    local ph=jr.journal.phase
    local pt=type(jr.plan)=='table' and jr.plan.texts or nil
    local ref=(ph=='COMMITTED' and jr.target) or (ph~='COMMITTED' and jr.prev) or nil
    if App.OPEN_PHASES[ph] and type(ref)=='table' then return ref end  -- R17: an open plan started from its prev (see py)
    local x=type(pt)=='table' and pt[ph=='COMMITTED' and 'nft:final' or 'nft:old'] or nil
    if (ph=='COMMITTED' or ph=='ROLLED-BACK') and type(ref)=='table' and K.nft_meta_text(x)~=nil then return ref end  -- R17: own text
  end
  return self:committed()
end
function App:restart_journal(plan,d)  -- a13-137 R16/R17: the applied table as final + old, the applied state as target (see py)
  local tx=type(plan.texts)=='table' and plan.texts or {}
  for _,k in ipairs({'nft:final','nft:union','nft:old'}) do if K.nft_meta_text(tx[k])~=nil then return plan,d end end
  local ref=self:applied_ref()
  if type(ref)~='table' then return plan,d end
  local t=P.after(ref).nft
  local t2={}
  for k,v in pairs(tx) do t2[k]=v end
  t2['nft:final']=t
  t2['nft:old']=t
  local p2={}
  for k,v in pairs(plan) do p2[k]=v end
  p2.texts=t2
  return p2,ref
end
function App:killswitch_rearm(rebuild)  -- the kill switch of the applied state without a kernel read, VPN-OWN-363 (see py)
  local model=self:model()
  local c=self:applied_ref()  -- R15: the same applied state the guard trusts (see py)
  local ref=type(c)=='table' and c or (model~=nil and self:want(model) or nil)
  local steps=P.rearm_steps(ref,rebuild)
  if rebuild then self.lanes_refill=true end  -- a13-137 R12: the next readable tick refills the lane sets (see py)
  local failed={}
  for _,s in ipairs(steps) do
    if self.ctx:run(s.argv,s.stdin)~=0 then failed[#failed+1]=s.argv[1]..' '..s.argv[2] end
  end
  local ok=#steps>0 and #failed==0
  local key=tostring(ok)..'|'..table.concat(failed,',')
  if self.rearm_said==nil or key~=self.rearm_said then
    local f={{'ticks',self.unread},{'ok',ok},{'steps',#steps}}
    if #failed>0 then f[#f+1]={'failed',table.concat(failed,',')} end
    self:say(C('OWN-KILLSWITCH-REARM'),f)
  end
  self.rearm_said=key
  return ok
end

function App:cmd_tick()
  if self:mode()~='on' then return self:say(C('OWN-OFF')) end
  -- A81-01 (b): the safety self-check runs FIRST, in every state of the tick (see py cmd_tick)
  local model=self:model()
  local full,gk,grep
  if model~=nil then
    self:own_sync(model)  -- a12-81: another revision of the copy - its new keys first
    full=self:own_purge(model)
    gk,grep=self:tick_guard(full)
  end
  local a=self:mode_allowed()
  if not a.ok and not a.bad then  -- stage Б: the automatic return to GL when the setting goes off
    self:say(a.code,{{'when','tick'}})
    local code=self:restore('setting-off')
    -- Opus 22.11 OP-H1: paused returns keep steering; A81-08: so does a return no copy allows (said once)
    if code~=C('OWN-RESTORE-GIVEN-UP') and code~=C('OWN-RETURN-NEEDS-OWNER') and code~=C('OWN-FLASH-RO-REFUSED') then return code end  -- a12-107 M-2
    gk=nil  -- read the kernel again below
  end
  if model==nil then return self:restore('tick-no-model') end
  model=Mo.effective(full)  -- a12-81: what the controller steers; `full` = the copy that is written back
  local now=self.ctx:clock()
  do  -- flow offload / firmware changed under us (F1-X3), Fable F-M3 confirmation
    local code=self:tick_gate(now)
    if code~=nil then return code end
  end
  if self.frozen then return self.frozen_code or C('OWN-GL-BACKUP-BAD') end  -- the real reason (OP-M4)
  self:walk_restore()  -- a12-96: a boot - the walk memory from flash (once per process, see py)
  local raw=E.read_json(self:r('ctl.json'))
  raw=type(raw)=='table' and raw or {}
  if raw.rank==nil then  -- Fable FR73 #5: the speed table survives a reboot / a GL return (see py)
    local rk=E.read_json(self:p('rank.json'))
    if type(rk)=='table' then raw.rank=rk end
  end
  local cfg=self:ctl_cfg()
  raw=self:walk_freeze(self:walk_reage(raw,now,cfg),now)  -- a12-96: NTP after a restore; no aging while the WAN is down (see py)
  local st=PC.prune_tier(raw,now,cfg)  -- a13-150 (Codex r1 A3, see py)
  st._note=raw._note
  full,model=self:prov_attach(full,model,st)  -- a12-111 item 31 (stage D): the reserve tier of the pair (see py)
  -- a12-82 (owner 26.11 «Держать страну»): the ONE filter of the candidates of every held channel (see py); the kernel plan keeps `full`
  self.ovcc=self:ovpn_countries()
  model=Mo.hold_view(model,Ctl.hold_out(st),self.ovcc)
  local k,repaired=gk,grep  -- Ф3: after a repair the lane sets are refilled (lanes_sync force)
  if k==nil then k,repaired=self:tick_guard(full) end
  if not repaired and k.observed~=nil and self:settings_changed(full) then
    -- Ф2/Ф3: a user setting changed (see py/ov_main.cmd_tick / settings_changed)
    local cr=self:converge(full,self:want(full),'settings',nil,self:own_async(full))
    if cr~=nil and cr.phase=='COMMITTED' then self:reserve_best_kept(full) end  -- a13-149 (see py)
    k=self:kernel(full)
  end
  self:direct_note()
  self:nets_note()  -- a12-107
  self:wan_note()  -- a12-97 S-01
  if k.observed==nil then return self:kernel_unread(k) end  -- A81-07 (see py)
  if (self.unread or 0)>0 then self.rearm_said=nil end  -- a12-98 AR-20: a new streak says its rearm again
  self.unread=0
  local t_l=self.ctx:clock()
  local refill=self.lanes_refill==true
  self.lanes_refill=nil
  local lanes=self:lanes_sync(model,repaired or refill)  -- a13-137 R12: forced after a rebuild (see py)
  if self.ptr then self:ptrace(string.format('lanes ms=%d',math.floor((self.ctx:clock()-t_l)*1000))) end  -- a12-107 probe
  self:dns_ensure(model,lanes)
  local devs={}
  if k.observed then for _,l in ipairs(k.observed.links) do devs[#devs+1]=l.dev end end
  E.loose_rp(self.ctx,devs)
  local wall=self.ctx:wall()
  local lcfg=self:lanes_cfg(model)
  local pair_tids,pair_carriers,pair_reserves={},{},{}
  for _,c in ipairs(model.channels) do
    if c.role=='pair' then
      if c.active then pair_carriers[c.active]=true end
      for _,m in ipairs(c.members) do pair_tids[#pair_tids+1]=m end
    end
  end
  for _,tid in ipairs(pair_tids) do if not pair_carriers[tid] then pair_reserves[tid]=true end end
  local items,order={},{}
  for _,c in ipairs(model.channels) do  -- Ф3: the pair members and every lane tunnel, probed at once
    local list=c.members  -- a lane's other-protocol member is probed too (decide_lanes second stage)
    for _,tid in ipairs(list) do
      if not contains(order,tid) and not (c.role=='lane' and contains(pair_tids,tid)) and Mode.is_ovpn(model,tid) then
        order[#order+1]=tid  -- stage Б: probed by the OpenVPN executor (ovpn_probe)
      elseif not contains(order,tid) and not (c.role=='lane' and contains(pair_tids,tid)) then
        local t=by_id(model.tunnels,tid)
        local targets=c.role=='pair' and self.settings.probe_targets or lcfg[c.targets.set].probe_targets
        order[#order+1]=tid
        if contains(devs,t.dev) then items[#items+1]={tid,t.dev,Ctl.probe_timeout(st,tid),targets} end
      end
    end
  end
  for _,c in ipairs(model.channels) do  -- a12-111: the reserve's kept-up members are probed every tick (see py)
    if c.role=='pair' then
      for _,tid in ipairs(Mo.reserve_up(c)) do
        if not pair_carriers[tid] then pair_reserves[tid]=true end
        local t=by_id(model.tunnels,tid)
        if not contains(order,tid) and (t~=nil or Mode.is_ovpn(model,tid)) then
          order[#order+1]=tid  -- a13-150 F5: the reserve's OpenVPN member too, probed by the executor (see py)
          if t~=nil and contains(devs,t.dev) then items[#items+1]={tid,t.dev,Ctl.probe_timeout(st,tid),self.settings.probe_targets} end
        end
      end
    end
  end
  local got=self:probe_many(items)
  self.ovfails=App.tier_fails(st,model)  -- walkfix R1: ovpn_slots ends a claim when the channel's carrier answers again (see py)
  for tid,x in pairs(self:ovpn_probe(model,now)) do got[tid]=x end
  st=self:ovpn_settle(st,now,cfg,model)  -- stage B part 2: before decide() judges the pending actions
  self:ovpn_dev_follow(full)  -- Nano a116 X1: the full copy; a12-115 (incident 03.12 09:23): the carrier route follows a new OpenVPN device (see py)
  local failed={}
  for _,x in ipairs(items) do if not (got[x[1]] or {}).ok then failed[#failed+1]=x end end
  local window=self:rx_window(model,k,failed)
  -- stage A: tunnel health from the kernel counters and the clocks (see py/ov_main.cmd_tick)
  local hf=E.read_json(self:r('health.json'))
  hf=type(hf)=='table' and hf or {}
  local notes=type(hf.notes)=='table' and hf.notes or {}
  local kpeers,nk={},0
  for _,t in ipairs(model.tunnels) do
    local s=by_id(model.servers,t.active)
    local hs=s and ((k.handshakes or {})[t.dev] or {})[s.pub] or nil
    local xf=s and ((k.transfer or {})[t.dev] or {})[s.pub] or nil
    if s and contains(devs,t.dev) and hs~=nil then
      kpeers[t.id]={pub=s.pub,hs=hs,rx=xf and xf[1] or nil,tx=xf and xf[2] or nil,idn=App.judge_idn(t,s,st)}  -- a13-137 C8 (see py)
      nk=nk+1
    end
  end
  local synced=self:clock_synced()
  -- kernel-lab finding: while / right after the WAN is down the rx/tx baselines start anew (no «tx without rx»)
  local h,info=H.track(hf.h,now,wall,synced,kpeers,self.settings.tick,raw.wan=='down')
  if info.jump then self:say(C('OWN-CLOCK-JUMP'),{{'seconds',info.jump},{'no_penalty_s',math.floor(h.nopen-now+0.5)}}) end
  if not synced and not notes.unsynced then self:say(C('OWN-CLOCK-UNSYNCED'),{{'flag',self:r('clock-synced')}}) end
  notes.unsynced=not synced
  local probes={}
  for _,tid in ipairs(order) do
    local g=got[tid] or {ok=false}
    if not g.skip then  -- Nano 7181cdc9 X1: judged by its running executor job only
      local p={}  -- trio 07.12 (Codex R2 #1): every field of the probe as in py (passive / held of OpenVPN were lost)
      for k2,v in pairs(g) do if k2~='skip' then p[k2]=v end end
      if p.ok==nil then p.ok=false end
      p.gen=PC.tier_of(model,tid)=='reserve' and PC.gen_of(st) or st.gen  -- a13-150 F4: each tier counts its own (see py)
      probes[tid]=p  -- №18: the generation the probe was taken in
    end
  end
  probes=H.adjust(probes,info,window)
  if not self.jboot then st.wsite=nil;st.wsgen=nil;self.jboot=true end  -- all-variants 2: a new process (see py)
  do  -- a13-130 judge (see py): never breaks the tick
    local carriers={}
    for _,c in ipairs(model.channels or {}) do if c.active then carriers[c.active]=true end end
    local okj,res=pcall(function() return self:judge_tick(probes,items,info,kpeers,now,raw.wan=='down',carriers,pair_reserves) end)
    if okj and type(res)=='table' then probes=res else self:event('judge '..tostring(res)) end
    local okw,wres=pcall(function()  -- a13-162 (see py)
      local srv,scope,witems,seen={},{},{},{}
      for _,t in ipairs(model.tunnels or {}) do if type(t)=='table' and t.id then srv[t.id]=t.active end end
      for pass=1,2 do
        for _,c in ipairs(model.channels or {}) do
          if (c.role=='pair')==(pass==1) then
            for _,list in ipairs({c.members or {},Mo.reserve_up(c)}) do
              for _,tid in ipairs(list) do scope[tid]=scope[tid] or c.id end
            end
          end
        end
      end
      for _,it in ipairs(items) do witems[#witems+1]=it;seen[it[1]]=true end
      local alive=Mode.alive_devs(self.ovcheck)
      local ids={}
      for tid in pairs(alive) do if not seen[tid] then ids[#ids+1]=tid end end
      table.sort(ids)
      for _,tid in ipairs(ids) do witems[#witems+1]={tid,alive[tid]};srv[tid]=self:online_ovpn_idn(tid,alive[tid]) end
      return self:watch_big(probes,witems,carriers,srv,scope,now,raw.wan=='down')
    end)
    if okw and type(wres)=='table' then probes=wres else self:event('watch '..tostring(wres)) end
    local oko,ores=pcall(function() return self:online_tick(probes,items,kpeers,now,raw.wan=='down',carriers,Mode.alive_devs(self.ovcheck),model,st) end)
    if oko and type(ores)=='table' then probes=ores else  -- a13-137 stage 5: no map = no move (see py)
      self:event('online '..tostring(ores))
      probes=App.online_failed(probes)
    end
  end
  probes=self:watch_hold(probes)  -- a13-164
  if self.ptr then  -- a12-107 probe: every probed WireGuard tunnel, a failed one with its route and the load (see py)
    for _,it in ipairs(items) do
      local tid=it[1]
      self:ptrace(H.trace_probe(tid,it[2],it[3],self.ptms,self.ptp[tid],probes[tid],window[tid],(info.tunnels[tid] or {}).rx_grew))
      if not (got[tid] or {}).ok then
        local tg={}
        for _,t in ipairs(it[4] or {}) do if I.ipv4(t) then tg[#tg+1]=t end end
        self:ptrace_miss(tid,it[2],tg)
      end
    end
  end
  do  -- a12-110: the quality thresholds and the throughput probe (failure signals on the probes; never breaks the tick, see py)
    local okq,res=pcall(self.analog_step,self,model,probes,st,now,hf)
    if okq then probes=res else self:event('analog-step '..tostring(res)) end
  end
  self:trans_observe(model,probes,st,now)  -- a12-82: the stopwatch only reads (never changes probes / st)
  local pa=type(notes.passive)=='table' and notes.passive or {}
  for _,tid in ipairs(order) do
    -- Nano 22a716eb X1 (HIGH): a member judged by its running job has no probe (as the py twin, it is skipped)
    if probes[tid]~=nil then
      local on=probes[tid].passive==true
      if on and not pa[tid] then self:say(C('OWN-PASSIVE-ALIVE'),{{'tunnel',tid},{'hs_age',probes[tid].hs_age}}) end
      pa[tid]=on
    end
  end
  notes.passive=pa
  self:ping_note(model,probes,st,now)  -- a12-81: the last measured ping per server
  local sb=type(notes.standby)=='table' and notes.standby or {}
  local carriers={}
  for _,c in ipairs(model.channels) do if c.role=='pair' then carriers[#carriers+1]=c.active end end
  self.ready={}
  local ovalive=Mode.alive_devs(self.ovcheck)
  for _,tid in ipairs(pair_tids) do
   if Mode.is_ovpn(model,tid) then  -- stage Б: an OpenVPN reserve is ready when its last check was alive
    if ovalive[tid] then self.ready[#self.ready+1]=ovalive[tid] end
   else
    local t=by_id(model.tunnels,tid)
    local state=(info.tunnels[tid] or {}).standby
    if state=='ok' or state=='aging' or (probes[tid] and probes[tid].ok) then self.ready[#self.ready+1]=t.dev end
    if not contains(carriers,tid) then
      if (state=='aging' or state=='stale') and sb[tid]~=state then
        self:say(state=='aging' and C('OWN-RESERVE-AGING') or C('OWN-RESERVE-NOT-READY'),
          {{'tunnel',tid},{'hs_age',(info.tunnels[tid] or {}).hs_age}})
      end
      sb[tid]=state or false
    end
   end
  end
  notes.standby=sb
  -- a12-89: a WireGuard lane member that does not carry and answered THIS tick through its own tunnel is a ready reserve too (see py)
  -- a12-92 (Nano n90c9 X1): never a member on a server the owner took away (see py)
  local gone=self:own_gone(model)
  for _,dev in ipairs(Ctl.lane_ready(model,probes,gone)) do
    if not contains(self.ready,dev) then self.ready[#self.ready+1]=dev end
  end
  -- a12-111 rc4 reserve: the reserve's kept-up members are ready by the pair members' criterion (WireGuard: answered THIS tick;
  -- OpenVPN: last check alive); never one on a server the owner took away (see py)
  for _,dev in ipairs(Ctl.reserve_ready(model,probes,ovalive,gone)) do
    if not contains(self.ready,dev) then self.ready[#self.ready+1]=dev end
  end
  for _,t in pairs(self.ov) do if t.dev~=nil then nk=nk+1 end end  -- a12-72e Ф6: an OpenVPN process is a session of the account too
  local facts={late=info.late,no_penalty=info.no_penalty,sessions=nk,jumped=type(h)=='table' and h.nopen~=nil}  -- walkfix L2 (see py)
  OPD.facts(self,model,facts,now)  -- a12-111 ovprobe (never raises); a12-111 probewalk: before the executors' facts (see py)
  if next(self.ov)~=nil then  -- see py ovpn_next (a12-95: + ovpn_fresh)
    self:ovpn_ep(st);self:ovpn_probe_in(facts,now);facts.ovpn_next=self:ovpn_next(now);  -- a12-111 probewalk: + the probe (see py)
    facts.ovpn_wait,facts.ovpn_fresh=self:ovpn_waits(now)
    facts.ovpn_host=self:ovpn_hosts_now()  -- a12-110 golden3 decision 10 (see py)
    facts.ovpn_cap=self:ovpn_cap_facts()  -- a12-110 golden3 decision 8: only with its setting on (nil = no cap, see py)
    facts.ovpn_untried=self:ovpn_untried(now)  -- a12-110 / a12-112: the walk of the episode is over (see py; was missing in this twin)
    facts.ovpn_busy,facts.ovpn_tried=self:ovpn_flight()  -- Fable P6 (see py)
    facts.ovpn_silent=self:ovpn_silent()  -- a13-148 (see py)
    facts.ovpn_try=self:ovpn_try(now)  -- a12-111 probeguard: which probed host a real login may take now (see py)
    facts.ovpn_retry=self:ovpn_retry()  -- a12-111 lanespare: the calm retry of a dead spare (see py)
  end
  -- a12-89: never the target of a move back (see py / ov_ctl _gone); `gone` from above
  if #gone>0 then facts.gone=gone end
  local holds=self:manual_holds(model,(st.bridge or {}).from)  -- M7 (see py)
  self:bridge_owner(model,st)
  if next(holds)~=nil then facts.manual=holds end  -- the owner's choice of a channel member holds the channel
  local all_ok=true
  for _,tid in ipairs(order) do if probes[tid]~=nil and not probes[tid].ok and not probes[tid].lossy then all_ok=false end end  -- X1: py all(probes.values()); a13-164: «lossy» answered its ping
  local wan=nil
  if not all_ok then wan=self:wan_seen(probes) end
  self:nl_observe(model,probes,st,wan,now,synced)  -- a12-111 stick week: the loss recorder only reads (see py; never raises)
  local act
  for _,c in ipairs(model.channels) do  -- a12-111: the reserve tier's facts (see py)
    if c.role=='pair' and type(c.reserve)=='table' then
      local fr={}
      for _,x in ipairs({'ovpn_next','ovpn_wait','ovpn_fresh','ovpn_untried','ovpn_busy','ovpn_tried','ovpn_silent','ovpn_host'}) do fr[x]=facts[x] end
      facts.reserve=fr
    end
  end
  self.ovprobe_seen=facts.ovprobe  -- a12-111 onesession: the probe without a login judges a spare without a session next tick (see py)
  self:neuro_facts(st,now)  -- a13-161 council (see py)
  st=LD.facts(self,model,st,now)  -- a12-112 loss: the fresh WAN loss / rtt for the walk's order (never raises, see py)
  act,st=PC.decide_providers(model,st,probes,now,cfg,wan,facts)
  pcall(App.egress_write,self,model,probes,devs,now)  -- a12-97 T1: the carriers for the product's Telegram (never breaks the tick)
  if self.daemon then SHD.tick(self,probes,act,now,cfg,wan,info.late) end  -- a12-111 shadow: the same probes and verdicts (see py)
  if raw.wan=='down' and st.wan=='up' then  -- a12-82 (L1/L5, R5): VPN-OWN-061 for OpenVPN too (see py)
    local since=type(raw.wan_since)=='number' and raw.wan_since-Pe.WAN_GRACE or nil  -- a12-96 O1-01 (see py)
    for _,t in pairs(self.ov) do t:wan_restored(since) end
  end
  if st.wan=='down' then
    if raw.wan~='down' or type(st.wan_since)~='number' then st.wan_since=now end
  else
    st.wan_since=nil
  end
  st=self:walk_wan(raw,st,act,now)  -- a12-96: failures just before the WAN-down verdict are not the servers' (see py)
  st._note=raw._note  -- decide() keeps only its own keys
  st._lnote=type(raw._lnote)=='table' and raw._lnote or {}
  if act.carry~=true or not self:ovpn_claim(act.tunnel,st,cfg,model,now,true) then PC._unclaim(st) end  -- a13-155 (Codex 155-07, r3 #3, see py)
  self:flush_ev(st)  -- a12-72e Ф6: the controller's events BEFORE the action they lead to (see py)
  for _,d in ipairs(act.dead_now or {}) do
    local p=probes[d.tunnel] or {}
    local f={{'tunnel',d.tunnel},{'loss',Ctl.loss(st,d.tunnel)},{'rtt',(st.stats[d.tunnel] or {}).rtt},{'hs_age',p.hs_age}}
    if d.passive_s~=nil then f[#f+1]={'passive_s',d.passive_s} end  -- walkfix R2 (see py)
    self:say(d.code,f)
  end
  for _,r in ipairs(act.resolved or {}) do  -- Ф3: the asynchronous actions judged by this tick's probes
    if r.ok~=nil then
      self:say(r.ok and C('OWN-ASYNC-OK') or C('OWN-ASYNC-FAIL'),{{'tunnel',r.tunnel},{'do',r['do']},{'server',r.server}})
      local blocked=st.blocked[r.server]~=nil  -- stage A: no penalty / suspect account = no block
      if r.ok==false and r['do']=='server' and r.server~='' and blocked then
        self:say(C('OWN-SERVER-BLOCKED'),{{'server',r.server},{'seconds',math.floor(Ctl.blocked_for(st,r.server,now)+0.5)},
          {'strike',(st.strikes[r.server] or {0})[1]}})
      end
      if r['do']=='server' and r.server~='' then
        local j=r.ok
        if j==false and not blocked then j=nil end
        self:proof_outcome(r.server,j,act.all_dead==true or st.dead_since~=nil)  -- walkfix R3 (see py)
      end
    end
  end
  local code=act.code
  if act['do']=='none' then  -- a12-113: the owner's OpenVPN host from «Перейти сейчас» on a quiet tick (see py)
    local pick=self:owner_pick_take(model,now)
    if pick~=nil then
      local a2={}
      for k,v in pairs(act) do a2[k]=v end
      for k,v in pairs(pick) do a2[k]=v end
      act,code=a2,pick.code
    else  -- a13-131: the owner walk of «Переключиться сюда» (see py)
      local w=self:owner_walk_step(full,model,st,probes,now,raw.wan=='down' or act.wan==false or st.wan=='down' or act.code==C('OWN-TICK-LATE'))  -- (see py)
      if w~=nil then
        local a2={}
        for k,v in pairs(act) do a2[k]=v end
        for k,v in pairs(w) do a2[k]=v end
        act,code=a2,w.code
      end
    end
  end
  if act.tier=='reserve' and (act['do']=='server' or act['do']=='restart') and (act.down~=nil or act.up~=nil) then  -- a12-111 (d), see py
    local a2={}
    for k,v in pairs(act) do a2[k]=v end
    a2['do']='keep';a2.quiet=true
    full=App.reserve_upped(full,st)  -- Codex r6 #3 (see py)
    self.prov_ok=false
    st=self:prov_move(full,a2,st,now,cfg)
    if not self.prov_ok and not Mode.is_ovpn(model,act.tunnel) then
      st=PC.after_tier(st,act,nil,now,cfg)
      local a3={}
      for k,v in pairs(act) do a3[k]=v end
      a3['do']='held'
      act=a3
    elseif Mode.is_ovpn(model,act.tunnel) and self.ov[act.tunnel]==nil then
      st=PC.after_tier(st,act,nil,now,cfg)
      local a3={}
      for k,v in pairs(act) do a3[k]=v end
      a3['do']='held'
      act=a3
    end
  end
  if self:refuse_skip(model,act) then  -- a12-83 R82-07: not tried, not judged (see py)
    local a2={};for k2,v in pairs(act) do a2[k2]=v end;a2['do']='held';act=a2
  end
  local refused=act['do']=='switch' and Mode.switch_refused(model,act.tunnel,Mode.alive_devs(self.ovcheck)) or nil
  if refused then  -- stage Б: never route the pair onto an OpenVPN reserve that is not alive
    -- walkfix R1 (review A R1 / B H1): no session of its account - no penalty, the claim of the pair's rank (see py)
    local slotless=refused==C('OWN-OVPN-RESERVE-NOT-ALIVE') and (self.ovslot or {})[act.tunnel]==false
      and (self.ovcheck[act.tunnel] or {}).probe==true and self:ovpn_claim(act.tunnel,st,cfg,model,now)  -- (Nano) probed alive only
    if slotless then
      self:ovpn_slots(model,now)
      self:ovpn_release(model,now)
      st=PC.after_tier(st,act,nil,now,cfg)
      self:say(refused,{{'channel',act.channel},{'to',act.tunnel},{'from',act.from},{'claim',true}})
    else
      st=PC.after_tier(st,act,false,now,cfg)
      self:say(refused,{{'channel',act.channel},{'to',act.tunnel},{'from',act.from}})
    end
  elseif act['do']=='tier' or act['do']=='keep' then  -- a12-111 item 31: the provider move / the reserve's kept tunnel (see py)
    st=self:prov_move(full,act,st,now,cfg)
    if act.signal and self.prov_ok and (self.sigsite or {})[act.from]~=nil then self.sigsite[act.from]=true end  -- a13-154 (see py)
    self:dns_follow(st,lanes)
  elseif act['do']=='switch' and act.tier=='reserve' then
    local a3={}
    for k,v in pairs(act) do a3[k]=v end
    a3['do']='tier'
    st=self:prov_move(full,a3,st,now,cfg)
    self:dns_follow(st,lanes)
  elseif act['do']=='switch' then
    local m2=Mo.switch_member(full,act.channel,act.tunnel)
    -- stage A: the emergency switch never waits for a lane (or any other) tunnel's handshake
    local res=self:converge(m2,self:want(m2),'switch',nil,Mo.others_async(m2,act.tunnel))
    local ok=res~=nil and res.phase=='COMMITTED'
    if ok then self:save_model(m2) end
    if ok and (act.leave~=nil or act.signal~=nil) and (self.sigsite or {})[act.from]~=nil then self.sigsite[act.from]=true end  -- a13-152 (Codex r1 1, see py)
    if ok and act.owner==true then self:set_manual(m2,act.channel,act.tunnel) end  -- a13-150 (Codex r2 A1, see py)
    local verdict=ok;if res==nil then verdict=nil end  -- A81-07: no plan (kernel unread) = no verdict
    st=PC.after_tier(st,act,verdict,now,cfg)
    self:say(code,Ctl.switch_fields(act,res and res.phase or nil))  -- a12-82 L12: + bridge=start|back (see py)
    if ok and #(res.conntrack or {})>0 then self:say(C('OWN-CONNTRACK-OLD'),{{'addresses',join(res.conntrack,',')}}) end
  elseif (act['do']=='restart' or act['do']=='server') and Mode.is_ovpn(model,act.tunnel) then
    st=self:ovpn_action(act,st,now,cfg,model)
  elseif act['do']=='restart' or act['do']=='server' then
    -- Ф3 (A-5): the maintenance of a pair member that does not carry (optional) never waits in the tick
    -- a fresh live server (the background check answered within the window) is applied WITHOUT a probe: no wait
    st=self:run_action(full,act,st,now,cfg,Ctl.asynchronous(act))  -- a12-82 L8: + the walk behind a live bridge (see py)
  elseif act['do']=='held' then
    local _=nil  -- a12-83 R82-07
  elseif act['do']=='gl-restore' then
    self:say(code,{{'all_dead',true},{'action','gl-restore'}})
    self:flush_ev(st)
    E.write_json(self:r('ctl.json'),st,false)
    local code=self:restore('all-dead-setting')
    if code~=C('OWN-RESTORE-GIVEN-UP') and code~=C('OWN-FLASH-RO-REFUSED') then return code end  -- a12-107 critic M-2
  elseif code==C('OWN-RETURN-PRIMARY') or code==C('OWN-RECOVERED') or code==C('OWN-WAN-BACK') then
    self:say(code,{{'channel',act.channel}})
  elseif code~=C('OWN-PLAN-NOOP') and act.carried==true then
    st._note='carried:'..tostring(code)  -- a13-143 B: the reserve provider carries the LAN - not said, its own marker (see py)
  elseif code~=C('OWN-PLAN-NOOP') then
    local nf={{'all_dead',act.all_dead},{'retry_at',act.retry_at},{'tunnel',act.tunnel}}
    if act.rule then nf[#nf+1]={'rule',act.rule} end
    self:note_once(st,code,nf)
  end
  if code==C('OWN-PLAN-NOOP') or act['do']~='none' then st._note=nil end
  if act['do']=='none' and wan~=false then
    local keep_n,keep_l=st._note,st._lnote
    st,act=self:own_leave(full,model,st,act,probes,now,cfg,lcfg,wan,facts)  -- a12-81: the owner's edit, the normal change
    st._note,st._lnote=keep_n,keep_l
  end
  if act['do']=='none' and wan~=false then
    -- Ф3: the lanes, after the pair (the pair's emergency always first; one plan per tick)
    local la,st2=Ctl.decide_lanes(PC.lanes_view(model,st),st,probes,now,cfg,lcfg,wan,facts)  -- a12-111 (b)
    if la['do']=='none' and wan~=false then  -- a12-111 (b): a lane's own walk is over and its flag «use the reserve» is on
      local lr
      lr,st2=PC.decide_lane_reserve(model,st2,probes,now,cfg,lcfg,facts,wan)
      if lr~=nil then st2=self:prov_move(full,lr,st2,now,cfg) end
    end
    st2._note,st2._lnote=st._note,st._lnote or {}
    st=st2
    self:flush_ev(st)  -- a12-110 K110-3: the lane's walk end BEFORE the move it leads to (see py)
    local seen={}
    for _,n in ipairs(la.notes) do
      seen[#seen+1]=n.channel
      if st._lnote[n.channel]~=n.code then
        local nf={{'lane',n.channel},{'tunnel',n.tunnel},{'retry_at',n.retry_at}}
        if n.rule then nf[#nf+1]={'rule',n.rule} end
        self:say(n.code,nf)
      end
      st._lnote[n.channel]=n.code
    end
    if (la['do']=='restart' or la['do']=='server' or la['do']=='switch') and not self:refuse_skip(model,la) then  -- R82-07
      seen[#seen+1]=la.channel
      local prior=st._lnote[la.channel]
      st._lnote[la.channel]=nil
      local keep_n,keep_l=st._note,st._lnote
      self.ovquiet=false
      if la['do']=='switch' then st=self:lane_switch(full,la,st,now,cfg)  -- the second stage: another protocol
      elseif Mode.is_ovpn(model,la.tunnel) then st=self:ovpn_action(la,st,now,cfg,model)  -- an OpenVPN lane
      else st=self:run_action(full,la,st,now,cfg,la.async==true) end
      st._note,st._lnote=keep_n,keep_l  -- ov_ctl keeps only its own keys
      if self.ovquiet then st._lnote[la.channel]=prior; self.ovquiet=false end  -- a13-143 C: a repeated refusal keeps the said note (see py)
    end
    for ch in pairs(st._lnote) do if not contains(seen,ch) then st._lnote[ch]=nil end end
  end
  do
    local keep_n,keep_l=st._note,st._lnote
    local hf={}  -- a12-82: the wait of a held country (see py)
    for k2,v in pairs(facts) do hf[k2]=v end
    hf.ovpn_country=self.ovcc
    st=Ctl.hold_track(model,st,now,wan,cfg,lcfg,hf)
    st._note,st._lnote=keep_n,keep_l
    st=self:warm_step(model,st,act,wan,facts,now,cfg)
    st._note,st._lnote=keep_n,keep_l
    st=self:test_step(model,st,act,wan,facts,now,cfg)  -- a12-110: the continuous test while every member is dead (see py)
    st._note,st._lnote=keep_n,keep_l
  end
  OPD.step(self,model,facts,wan,now)  -- a12-111 ovprobe: the requests + the next batch of the helper (never raises, see py)
  LD.step(self,model,st,wan,now)  -- a12-112 loss: the background loss round (never while a walk runs; never raises, see py)
  self:neuro_watch(model,st,act,probes,h.peers,wan,now)  -- a13-158: records only (never raises, see py)
  -- a12-72e Ф6 (Nano p3 D1): an OpenVPN member got another device in THIS tick: the module DNS follows now (see py)
  if App.devs_key(self:ovpn_dns_devs())~=App.devs_key(self.dnsov) then self:dns_ensure(model,lanes) end
  self:flush_ev(st)
  E.write_json(self:r('ctl.json'),st,false)
  if self.daemon and (act['do']=='switch' or act['do']=='tier' or act['do']=='server') then self:state_publish(true) end  -- a13-153: the page learns the move at once (see py)
  do  -- a12-96: the walk memory on flash (never stops the tick, see py)
    local okw,werr=pcall(self.walk_save,self,st,now)
    if not okw then self:say(C('OWN-PERSIST-WRITE-FAILED'),{{'error',tostring(werr)}}) end
  end
  if st.rank~=nil and next(st.rank)~=nil and now-(self.rank_saved or 0)>=600 then  -- Fable FR73 #5: flash at most every 10 min
    if pcall(E.write_json,self:p('rank.json'),st.rank,true) then self.rank_saved=now end
  end
  -- stage A (№2): the next tick's lateness is measured from the END of this one
  if self.sigback~=nil then H.signal_back(hf,self.sigback[1],self.sigback[2],self.ctx:clock());self.sigback=nil end  -- a13-151 (see py)
  if self.spent~=nil and (self.sigsite or {})[self.spent]==true then hf.sp=H.spent_note(hf.sp,self.ctx:clock()) end  -- a13-158 (see py)
  self.spent=nil
  for x,ran in pairs(self.sigsite or {}) do
    if ran==false then H.signal_unused(hf,x) elseif ran=='spent' then hf.qs=H.site_uncount(hf.qs,x) end  -- a13-158 (see py)
  end
  self.sigsite={}
  local hw={h=H.tick_end(h,self.ctx:clock()),notes=notes}
  for _,x in ipairs({'q','qs','tp','sig','sp','once','again','back'}) do if hf[x]~=nil then hw[x]=hf[x] end end  -- a12-110 (see py)
  E.write_json(self:r('health.json'),hw,false)
  return code
end

-- a restart / server change of one tunnel decided by ov_ctl, pair or lane (see py/ov_main.App.run_action)
function App:leave_hs()  -- a12-98 (stand -96 o6): the owner's leave waits for the third WireGuard initiation (see py)
  return math.max(self.settings.handshake_wait,self.settings.dead_wait+1)
end

-- a12-100 (stand -99): the background kick of the new peer's handshake after a server change of a tunnel that carries no channel (see py)
function App:wg_kick(model,tid,sid)
  for _,c in ipairs(model.channels or {}) do if c.active==tid then return nil end end
  local t,s
  for _,x in ipairs(model.tunnels or {}) do if x.id==tid then t=x end end
  for _,x in ipairs(model.servers or {}) do if x.id==sid then s=x end end
  if t==nil or s==nil then return nil end
  local argv=P.wg_kick_argv(t.dev,s.pub,s.keepalive)
  if argv==nil then return nil end
  local rc=self.ctx:run(argv)
  self:say(C('OWN-WG-KICK'),{{'tunnel',tid},{'server',sid},{'dev',t.dev},{'rc',rc}})
  return argv
end
-- a12-112 outage (owner 30.11 ~18:55): the continuous test goes on BESIDE a real WireGuard walk step with the bridge on; only the action's
-- own server (and its host) is kept out -> beside, clash(sid) (see py test_beside)
local function test_beside(model,act,wg_real,cfg)
  if not wg_real or cfg.bridge~='on' then return false,nil end
  local sid=act.server
  if act['do']=='restart' then
    local tt=by_id(model.tunnels or {},act.tunnel)
    sid=tt and tt.active or nil
  end
  local hosts={}
  for _,x in ipairs(model.servers or {}) do if type(x)=='table' and x.id~=nil then hosts[x.id]=x.host end end
  local host=type(sid)=='string' and hosts[sid] or nil
  if host==nil or host=='' then return false,nil end
  return true,function(x) return x==sid or hosts[x]==host end
end

function App:run_action(model,act,st,now,cfg,async)
  local code=act.code
  local tid=act.tunnel
  if act.signal and (self.sigsite or {})[tid]~=nil then self.sigsite[tid]=true end  -- a13-151 (see py)
  local dev=by_id(model.tunnels,tid).dev
  local fields={{'tunnel',tid}}
  if act.lane then fields[#fields+1]={'lane',act.channel} end
  if self.warm~=nil and act.server~=nil and self.warm.server==act.server then self:warm_stop() end  -- a13-155 (Codex 155-05, see py)
  if self.test~=nil and self.test.batch~=nil then  -- a12-110: the test's interface goes first; a12-112: only a batch holding the step's server (see py)
    local beside,clash=test_beside(model,act,not Mode.is_ovpn(model,tid),Ctl._cfg_of(cfg))
    local hit=not beside
    if beside then for _,x in ipairs(self.test.batch) do if clash(x.server) then hit=true end end end
    if hit then self:test_stop() end
  end
  if Ctl.cold(st,now,cfg) then  -- a12-102 (stand -101 c3): the cold WAN window - asynchronous, a silence is no verdict (see py)
    local a2={}
    for kk,v in pairs(act) do a2[kk]=v end
    a2.cold=true
    act=a2
    async=true
    fields[#fields+1]={'cold',true}
  end
  if act.probe==true then fields[#fields+1]={'probe',true} end  -- a12-111 F5: the bridge probe (ov_trans: no tried)
  local function more(extra) local o={};for i,x in ipairs(fields) do o[i]=x end;for _,x in ipairs(extra) do o[#o+1]=x end;return o end
  if act['do']=='restart' then
    local ok=self:restart(model,tid,async)
    if ok=='pending' then st=PC.start_pending_tier(st,act,now,cfg)
    else
      if ok==false and self:wan_up()==false then ok=nil end  -- the WAN died meanwhile: nobody is judged
      st=PC.after_tier(st,act,ok,now,cfg,model)
    end
    self:say(code,more({{'live',ok},{'all_dead',act.all_dead==true},{'async',async}}))
    return st
  end
  local m2=Mo.apply_server(model,tid,act.server)
  local adevs=Mo.others_async(m2,tid)
  if async then adevs[#adevs+1]=dev end
  local res=self:converge(m2,self:want(m2),'server',nil,adevs,(act.leave==true and not async) and self:leave_hs() or nil)  -- a12-98
  local ok=res~=nil and res.phase=='COMMITTED'
  if ok then
    self:save_model(m2)
    self:wg_kick(m2,tid,act.server)  -- a12-100: a member that does not carry gets its new handshake kicked (see py)
  end
  if ok and async then
    st=PC.start_pending_tier(st,act,now,cfg)
    self:say(code,more({{'server',act.server},{'all_dead',act.all_dead==true},{'phase',res.phase},{'async',true}}))
    return st
  end
  local live,last
  for _,w in ipairs(res and res.waited or {}) do if w[1]==dev then live=w[3];last=w end end
  local good=ok and live~=false
  local judged=good
  if res==nil then judged=nil  -- A81-07: no plan was built (kernel unread, a foreign route): the server was never asked (see py)
  elseif not good and self:wan_up()==false then judged=nil end  -- owner decision 21.11 #11: never while the WAN is down
  local a2={}
  for kk,v in pairs(act) do a2[kk]=v end
  if not good and res~=nil and act.signal and (self.sigsite or {})[tid]~=nil then self.sigback={tid,by_id(model.tunnels,tid).active} end  -- a13-151 (see py)
  if not good and res~=nil then a2.failed_now=true end  -- a72d O6: judged or not, the next pick skips it (ov_ctl.after)
  if good and last and type(last[2])=='number' then a2.hs_s=last[2] end  -- a12-73: seconds to the first handshake -> speed table
  if not good and last then a2.silent=last[2];a2.diag=last[4] end  -- stage A: silent seconds (T2) + diagnosis (T3)
  st=PC.after_tier(st,a2,judged,now,cfg,model)
  self:say(code,more({{'server',act.server},{'all_dead',act.all_dead==true},{'phase',res and res.phase or nil}}))
  local blocked=st.blocked[act.server]~=nil  -- stage A: slow / no penalty / cookie / suspect = no block
  if judged==false and blocked then
    self:say(C('OWN-SERVER-BLOCKED'),{{'server',act.server},{'seconds',math.floor(Ctl.blocked_for(st,act.server,now)+0.5)},
      {'strike',(st.strikes[act.server] or {0})[1]}})
  end
  if judged==false and not blocked then judged=nil end
  self:proof_outcome(act.server,judged,act.all_dead==true or st.dead_since~=nil)  -- walkfix R3 (see py)
  return st
end

-- Ф2 (N8): restart of a stuck tunnel on the same interface (see py/ov_main.restart) -> true | false | 'pending' (Ф3 async)
function App:restart(model,tid,async)
  local d=self:want(model)
  local t=by_id(model.tunnels,tid)
  local peer
  for _,p in ipairs(d.peers) do if p.dev==t.dev then peer=p;break end end
  if peer==nil then return false end
  -- a12-102 (stand -101 c3: «No such device»): the device gone from the kernel = the full build (see py/ov_main.restart)
  local plan=P.restart_plan(peer,self.settings.restart_wait,d,self:kernel(model).observed)
  if P.check_secrets(plan,self.ctx.secrets)~=nil then self:say(C('OWN-SECRET-IN-ARGV'));return false end
  local ref=self:applied_ref()  -- a13-137 R18: a wanted peer that differs from the applied one = a full plan (see py)
  local ap=nil
  if type(ref)=='table' then
    for _,p in ipairs(type(ref.peers)=='table' and ref.peers or {}) do if type(p)=='table' and p.dev==t.dev then ap=p;break end end
  end
  if plan.rebuild or (ap~=nil and not deep_eq(ap,peer)) then
    if plan.rebuild then self:say(C('OWN-TUNNEL-REBUILD'),{{'tunnel',tid},{'dev',t.dev}}) end
    local adevs=Mo.others_async(model,tid)
    if async then adevs[#adevs+1]=t.dev end
    local res=self:converge(model,d,'restart',nil,adevs)
    if res==nil or res.phase~='COMMITTED' then return false end
    if async then return 'pending' end
    local live=nil
    for _,w in ipairs(res.waited or {}) do if w[1]==t.dev then live=w[3] end end
    return live==true
  end
  local target
  plan,target=self:restart_journal(plan,d)
  local res=E.apply(self.ctx,plan,target,self:applied_ref(),self:r('journal.json'),'restart',true,false,
    {handshake=self.settings.restart_wait,async=async and {t.dev} or {}},model)
  if res.phase~='COMMITTED' then return false end
  if async then return 'pending' end
  local w=res.waited[#res.waited]
  return w~=nil and w[3]==true
end

-- Ф2 module DNS (K12), see py/ov_main.dns_ensure ------------------------------------------------------------------------
function App:pid_alive()
  local pid=E.read_file(self:r('dnsmasq.pid'))
  pid=pid and string.match(pid,'^%s*(%d+)%s*$') or nil
  if not pid then return nil end
  local cmd=E.read_file('/proc/'..pid..'/cmdline')
  if DW.own_cmdline(cmd,self:r('dnsmasq.conf')) then return pid end  -- rc5 (critic A2 LOW-2): OUR conf only, never a GL dnsmasq (see py)
  return nil
end

function App:write_if_changed(path,text)
  if E.read_file(path)==text then return false end
  local f=assert(io.open(path..'.pending','wb'))
  f:write(text);f:close()
  os.execute("chmod 644 '"..path..".pending'")
  assert(os.rename(path..'.pending',path))
  return true
end

-- a12-72e Ф6 (Nano p3 D4): {OpenVPN member id=its current device} while its process holds one (see py ovpn_dns_devs)
function App:ovpn_dns_devs()
  local out={}
  for tid,t in pairs(self.ov) do  -- a13-157: a process that ended holds no device (see py)
    if t.dev~=nil and not t.gone then out[tid]=t.dev end
  end
  return out
end
function App.devs_key(t)
  if t==nil then return nil end
  local ks={}
  for k,v in pairs(t) do ks[#ks+1]=k..'='..v end
  table.sort(ks)
  return table.concat(ks,',')
end

-- a13-129 (Nano a129b X1, a129c X1/X2): SIGTERM, up to 3 s, SIGKILL, up to 1 s more; «still there» = pid_alive (our conf in the
-- cmdline, never a reused pid) -> true = gone (see py dns_stop_wait)
function App:dns_stop_wait(pid)
  self.ctx:run({'kill',pid})
  for i=0,19 do
    if self:pid_alive()~=pid then return true end
    if i==15 then self.ctx:run({'kill','-9',pid}) end
    self.ctx:sleep(0.2)
  end
  return self:pid_alive()~=pid
end

function App:dns_ensure(model,lanes)
  self.dnsov=self:ovpn_dns_devs()  -- a12-72e Ф6: the OpenVPN pair devices this call wrote (cmd_tick compares)
  if self.settings.dns~='tunnel' then return self:dns_stop() end
  local lconf=self:lane_resolver_conf(model,lanes)  -- Ф3: lane domains -> the lane resolver (servers-file, no restart)
  self:lanedns_ensure(lconf)
  local ldoms={}
  for _,l in ipairs(lconf.lanes) do for _,d in ipairs(l.domains) do ldoms[#ldoms+1]=d end end
  -- dnsmasq reads the servers-file after dropping root: its own 0755 dir, 0644 file (see py/ov_main.dns_ensure)
  local ddir=(string.match(self.ram,'^(.-)/*$') or self.ram)..'-dns'
  os.execute("mkdir -p '"..ddir.."' && chmod 755 '"..ddir.."'")
  -- a13-129: the upstream lines server=<ip>@<dev> go into the configuration (read while root, see py/ov_dns.conf_text)
  local up,srv=D.split_upstream(D.servers_text(model,self.settings.dns_servers,ldoms,
    self.settings.lane_dns_port,self.dnsov))  -- a12-72e Ф6: + the device of every OpenVPN pair member
  local changed=self:write_if_changed(ddir..'/servers',srv)
  local conf_changed=self:write_if_changed(self:r('dnsmasq.conf'),D.conf_text(self.settings.dns_port,ddir..'/servers',self:net_plan().carry,up))  -- a12-107: + carry
  local pid=self:pid_alive()
  if pid and conf_changed then
    -- a13-129 (Nano a129b X1): wait until the old instance left its port (see py dns_ensure)
    if not self:dns_stop_wait(pid) then  -- Nano a129c X2: never a second instance on a busy port
      os.remove(self:r('dnsmasq.conf'))  -- Nano a129full X1 / Codex a129: the next tick restarts again (see py)
      self:say(C('OWN-DNS-FAIL'),{{'rc','busy'},{'err','the old instance did not exit'}})
      return false
    end
    pid=nil
  end
  if pid then
    if changed then
      self.ctx:run({'kill','-HUP',pid})
      self:say(C('OWN-DNS-UP'),{{'reload',true}})
    end
    return true
  end
  local rc,_,err=self.ctx:run({'dnsmasq','--conf-file='..self:r('dnsmasq.conf'),'--pid-file='..self:r('dnsmasq.pid')})
  if rc~=0 then
    self:say(C('OWN-DNS-FAIL'),{{'rc',rc},{'err',string.sub(string.match(err or '','^%s*(.-)%s*$') or '',1,80)}})
    return false
  end
  self:say(C('OWN-DNS-UP'),{{'port',self.settings.dns_port},{'devs',join(D.pair_devs(model,self.dnsov),',')}})
  return true
end

function App:dns_stop()
  self:lanedns_stop()
  local pid=self:pid_alive()
  if pid then self.ctx:run({'kill',pid}) end
  os.remove(self:r('dnsmasq.pid'))
  return true
end

-- Ф2 NordVPN address proof (K13), see py/ov_main.cmd_prove ----------------------------------------------------------------
-- a12-111 mt6000fit (F1/F3, MT6000 01.12): the proof through ANY live VPN device (also OpenVPN ovoN), never the plain internet; the
-- city / country lists; the retired server and the pool swap; prove-bg from the daemon (see py cmd_prove and its notes)
App.PROOF_FILE='proof.json'
function App:proof_state()
  local x=E.read_json(self:r(App.PROOF_FILE))
  return type(x)=='table' and x or {}
end
function App:proof_doh(dev,name)
  local argv=NS.doh_argv(dev,name)
  if not argv then return nil,false end
  local rc,out=self.ctx:run(argv,nil,NS.MAX_BYTES,12)
  if rc~=0 then return nil,false end
  return NS.doh_address(out),Pr.doh_nx(out)
end
function App:proof_gone(dev,x,recs,v)
  local _,nx=self:proof_doh(dev,x.name)
  if not nx then return v end
  local ip=type(x.host)=='string' and (self:proof_doh(dev,x.host)) or nil
  local name2,rec2
  if ip then name2,rec2=Pr.by_station(recs,ip) end
  if rec2~=nil then
    local v2=Pr.judge(rec2,name2,nil)
    if v2.ok then v2.retired=true;v2.swap=name2;return v2 end
  end
  return {ok=false,code=C('OWN-SERVER-RETIRED'),reason='retired',retired=true}
end
function App:proof_fetch(dev,items)
  local b=Pr.api_base(self.settings.proof_url)
  if b==nil then return 'answer',{} end
  local ip=nil
  if b.ip==nil then
    ip=self:proof_doh(dev,b.host)
    if ip==nil then return 'dns',{} end
  end
  local cache=E.read_json(self:r('proof-countries.json'))
  local cmap=type(cache)=='table' and type(cache.map)=='table' and next(cache.map)~=nil and cache.map or nil
  if not cmap then
    local rc,out=self.ctx:run(Pr.fetch_argv(dev,Pr.countries_url(b),b,ip),nil,Pr.LIST_MAX_BYTES,25)
    cmap=rc==0 and Pr.parse_countries(out) or nil
    if not cmap then return (rc~=0 and 'net' or 'answer'),{} end
    E.write_json(self:r('proof-countries.json'),{map=cmap},false)
  end
  local verdicts,why={},nil
  local areas=Pr.countries_of(items,cmap)
  for _,x in ipairs(items) do
    if not contains(areas,Pr.area_of(x,cmap)) then
      verdicts[#verdicts+1]={x,{ok=false,code=C('OWN-SERVER-UNSUITABLE'),reason='country'}}
    end
  end
  for _,area in ipairs(areas) do
    local rc,out=self.ctx:run(Pr.fetch_argv(dev,Pr.servers_url(b,cmap[area],string.find(area,'/',1,true)~=nil),b,ip),nil,
      Pr.LIST_MAX_BYTES,25)
    local recs,bad
    if rc==63 or #(out or '')>Pr.LIST_MAX_BYTES then recs,bad=nil,{code=C('OWN-API-TOO-BIG'),reason='bytes'}
    elseif rc~=0 then recs,bad=nil,{code=C('OWN-PROOF-UNAVAILABLE'),reason='net'}
    else recs,bad=Pr.parse_list(out) end
    for _,x in ipairs(items) do
      if Pr.area_of(x,cmap)==area then
        if recs==nil then
          why=why or (bad.reason=='net' and 'net' or 'answer')
          verdicts[#verdicts+1]={x,{ok=false,code=bad.code,reason=bad.reason}}
        else
          local v=Pr.judge(recs[x.name],x.name,x.k=='pool' and x.pub or nil)
          if x.k=='pool' and not v.ok and v.reason=='no-name' then v=self:proof_gone(dev,x,recs,v) end
          verdicts[#verdicts+1]={x,v}
        end
      end
    end
  end
  return why,verdicts
end
function App:proof_commit(verdicts,dev)
  local model=self:model()
  if model==nil then return self:say(C('OWN-UCI-UNREADABLE')) end
  local code=C('OWN-PLAN-NOOP')
  local changed=false
  for _,xv in ipairs(verdicts) do
    local x,v=xv[1],xv[2]
    local sid,skip=nil,false
    if x.k=='pool' then
      sid=x.sid
      local s=by_id(model.servers,sid)
      if s==nil or s.proof~=nil or s.pub~=x.pub or s.proposed_host~=x.name then skip=true
      else
        if v.retired then self:say(C('OWN-SERVER-RETIRED'),{{'server',sid},{'name',x.name},{'swap',v.swap}}) end
        if v.ok and v.swap then model=Pr.apply_swap(model,sid,v.station,v.swap,v.pub);changed=true
        elseif v.ok then model=Pr.apply(model,sid,v.station);changed=true
        elseif v.code==C('OWN-PROOF-MISMATCH') or v.code==C('OWN-SERVER-RETIRED') then model=Pr.refuse(model,sid,v.reason);changed=true end
      end
    else
      if v.ok then model,sid=Pr.apply_key(model,x.iface,x.name,v.station,v.pub);changed=true
      elseif v.code==C('OWN-PROOF-MISMATCH') then model=Pr.refuse_key(model,x.iface,x.name,v.reason);changed=true end
    end
    if not skip then
      if v.code==C('OWN-SERVER-RETIRED') then code=v.code
      else
        -- a12-111 codes review: the key in the provider list differs from GL's = the provider changed the key of the server
        local vcode=(v.code==C('OWN-PROOF-MISMATCH') and v.reason=='key') and C('OWN-SERVER-KEY-CHANGED') or v.code
        code=self:say(vcode,{{'server',sid},{'name',v.swap or x.name},{'station',v.station},{'reason',v.reason},{'via',dev}})
      end
    end
  end
  local joined
  model,joined=Pr.join(model)
  for _,j in ipairs(joined) do
    changed=true
    local ids={}
    for i=1,math.min(#j.ids,12) do ids[i]=j.ids[i] end
    code=self:say(C('OWN-PROOF-JOINED'),{{'tunnel',j.tunnel},{'new',j.new},{'servers',#j.ids},{'ids',table.concat(ids,',')},{'other',j.other}})
  end
  if changed then
    if type(model.own)=='table' then model.own.rev=I.own_rev(model)+1 end  -- a12-81: a changed copy has a higher revision
    self:save_model(model)
  end
  return code
end
function App:proof_note(why,n,now)
  local st=self:proof_state()
  st.run=nil
  st.v,st.t,st.why,st.n=1,now,why or '',n
  E.write_json(self:r(App.PROOF_FILE),st,false)
end
function App:cmd_prove(bg)
  local now=self.ctx:clock()
  local model=self:model()
  if model==nil then self:proof_note('model',0,now);return self:say(C('OWN-UCI-UNREADABLE')) end
  local items=require('ov_nordkeys').wanted(Pr.wanted(model),self.settings.nord_keys)  -- a12-111 nordkeys: off = no keyless asks (see py)
  if #items==0 then self:proof_note('none',0,now);return self:say(C('OWN-PLAN-NOOP'),{{'proof','none'}}) end
  local _,dev=self:news_carrier()
  if dev==nil then
    local again=bg and self:proof_state().why=='no-vpn'  -- the runs of the daemon say it once per streak
    self:proof_note('no-vpn',#items,now)
    if again then return C('OWN-PROOF-NO-VPN') end
    return self:say(C('OWN-PROOF-NO-VPN'),{{'mode',self:mode()},{'servers',#items}})
  end
  local ok,why,verdicts=pcall(App.proof_fetch,self,dev,items)
  if not ok then why,verdicts='net',{} end
  if why~=nil and #verdicts==0 then
    self:proof_note(why,#items,now)
    return self:say(C('OWN-PROOF-UNAVAILABLE'),{{'reason',why},{'via',dev},{'servers',#items}})
  end
  if bg and not self:lock(15) then
    self:proof_note('busy',#items,now)
    return self:say(C('OWN-GATE-BUSY'),{{'lock','prove'}})
  end
  local ok2,code=pcall(App.proof_commit,self,verdicts,dev)
  if bg then self:unlock() end
  if not ok2 then self:proof_note('error',#items,now);error(code,0) end  -- Nano F2: a failed write is a failed run (see py)
  self:proof_note(why,#items,now)
  return code
end
function App:proof_spawn()
  local argv={LUA_BIN,SCRIPT,'--conf',self.conf,'--ram',self.ram,'prove-bg'}
  local root=self.root or ''
  if root~='' then return (pcall(E.write_json,root..'/prove-spawned.json',argv,false)) end
  local q={}
  for i,x in ipairs(argv) do q[i]=qsh(x) end
  local rc=os.execute(table.concat(q,' ')..' </dev/null >/dev/null 2>&1 &')
  return rc==0 or rc==true
end
function App:autopool_spawn()  -- a12-111 nordpool (see py autopool_spawn)
  local argv={LUA_BIN,SCRIPT,'--conf',self.conf,'--ram',self.ram,'autopool-bg'}
  local root=self.root or ''
  if root~='' then return (pcall(E.write_json,root..'/autopool-spawned.json',argv,false)) end
  local q={}
  for i,x in ipairs(argv) do q[i]=qsh(x) end
  local rc=os.execute(table.concat(q,' ')..' </dev/null >/dev/null 2>&1 &')
  return rc==0 or rc==true
end
function App:proof_tick()
  local ok,res=pcall(function()
    local now=self.ctx:clock()
    if self.proof_next~=nil and now<self.proof_next then return false end
    self.proof_next=now+60
    if self:mode()~='on' then return false end  -- a return to GL runs: no proof now
    local model=self:model()
    if model==nil or #Pr.wanted(model)==0 then return false end
    local st=self:proof_state()
    if not Pr.due(st,now,self.settings.proof_every) then return false end
    st.run=now
    E.write_json(self:r(App.PROOF_FILE),st,false)
    return self:proof_spawn()
  end)
  return ok and res or false
end

function App:proof_outcome(sid,judged,outage)  -- walkfix R3: + outage (see py)
  if judged==nil then return end
  local model=self:model()
  local s=model and by_id(model.servers,sid) or nil
  if not s or type(s.proof)~='table' or (s.proof.old_host==nil and s.proof.keyless~=true) or s.proof.ok then return end
  if judged then self:save_model(Pr.mark_ok(model,sid))
  else
    local m2,how=Pr.failed(model,sid,outage==true)
    if how=='counted' or how=='reverted' then self:save_model(m2) end
    if how=='reverted' then self:say(C('OWN-PROOF-REVERTED'),{{'server',sid},{'station',s.proof.station}}) end
  end
end

-- Codex 22.11 M5: `up` = /proc/uptime (the watchdog's clock, never the wall clock); ready = past the first boot pass (H4)
local function uptime()
  local f=io.open('/proc/uptime','rb')
  local s=f and f:read('*l') or '0'
  if f then f:close() end
  return tonumber(string.match(s,'^([%d%.]+)')) or 0
end
-- a12-97 R2/R3 (see py daemon_note): the start stamps of the daemon (the watchdog's crash-loop evidence) and the watchdog's new start
App.STARTS_FILE='daemon.starts'
App.STARTS_KEEP=8
App.CRASH_WINDOW=600
App.CRASH_STARTS=3
function App:starts_read()
  local f=io.open(self:r(App.STARTS_FILE),'rb')
  local text=f and f:read(400) or ''
  if f then f:close() end
  local out={}
  for t in string.gmatch(text,'%d+') do if #t<=10 then out[#out+1]=tonumber(t) end end
  return out
end
function App:starts_recent(now)
  local n=0
  for _,t in ipairs(self:starts_read()) do if t<=now and now-t<=App.CRASH_WINDOW then n=n+1 end end
  return n
end
function App:daemon_note()
  local now=math.floor(self.ctx:clock())
  local list=self:starts_read()
  local keep={}
  for _,t in ipairs(list) do if t<=now then keep[#keep+1]=t end end  -- a new boot: the stamps of the old one go
  keep[#keep+1]=now
  local parts={}
  for i=math.max(1,#keep-App.STARTS_KEEP+1),#keep do parts[#parts+1]=string.format('%d',keep[i]) end
  local f=io.open(self:r(App.STARTS_FILE),'wb')
  if f then f:write(table.concat(parts,' '),'\n');f:close() end
end
function App:rearm_said()
  local path=self:r('rearm.json')
  local f=io.open(path,'rb')
  if not f then return nil end
  f:close()
  local x=E.read_json(path)
  os.remove(path)
  local n=(type(x)=='table' and int_ok(x.n) and x.n>=1 and x.n<=9) and x.n or nil
  local why=(type(x)=='table' and type(x.why)=='string' and string.match(x.why,'^[a-z0-9%-]+$') and #x.why<=40) and x.why or nil
  return self:say(C('OWN-DAEMON-REARM'),{{'n',n},{'why',why}})
end

-- nanohigh (Nano A-hunt H13): «No space left on device» (a full tmpfs / flash) raised past ov_exec (see py tick_nospace / heartbeat)
function App.nospace(err) return string.find(tostring(err),'No space left on device',1,true)~=nil end
function App:tick_nospace()
  if self.nospace_said then return nil end
  self.nospace_said=true
  local ok,code=pcall(self.say,self,C('OWN-STATE-UNKNOWN'),{{'action','tick'},{'error','ENOSPC'}})
  return ok and code or nil
end
function App:heartbeat(ready)
  self.hb_ready=ready==true  -- F84-01: beat keeps it
  local ok,err=pcall(E.write_json,self:r('heartbeat.json'),{t=self.ctx:clock(),up=uptime(),pid=E.pid(),ready=ready==true},false)
  if not ok and not App.nospace(err) then error(err,0) end  -- nanohigh H13: never ends the daemon on a full tmpfs (see py)
end

-- lesson 12: one network watchdog step (ov_netwd); evidence on flash BEFORE the reboot; reboot only for reboot=true
-- (setting on + the boot-loop guard); never raises into the daemon loop
-- the second stage of a lane: it moves to its member of another protocol (see py lane_switch)
function App:lane_switch(model,act,st,now,cfg)
  local refused=Mode.switch_refused(model,act.tunnel,Mode.alive_devs(self.ovcheck))
  if refused then
    -- walkfix R5: no session of its account - the lane claims it with its rank (never over the pair's carrier); not granted = it waits,
    -- VPN-OWN-583 step=wait, not 131 (see py)
    local wait=refused==C('OWN-OVPN-RESERVE-NOT-ALIVE') and (self.ovslot or {})[act.tunnel]==false
    local got=false
    -- -111 rc3 sess: the session plan works on the effective model (no lane the owner switched off; see py)
    local eff=Mo.effective(model)
    if wait and (self.ovcheck[act.tunnel] or {}).probe==true and self:ovpn_claim(act.tunnel,st,cfg,eff,now) then
      self:ovpn_slots(eff,now)
      self:ovpn_release(eff,now)
      got=(self.ovslot or {})[act.tunnel]==true
    end
    if got then st=PC.after_tier(st,act,nil,now,cfg) else st=PC.after_tier(st,act,false,now,cfg) end
    if wait then
      self:say(C('OWN-OVPN-ACCT-SESSIONS'),{{'channel',act.channel},{'to',act.tunnel},{'from',act.from},{'lane',true},{'step',got and 'claim' or 'wait'}})
    else
      self:say(refused,{{'channel',act.channel},{'to',act.tunnel},{'from',act.from},{'lane',true}})
    end
    return st
  end
  local m2=Mo.switch_member(model,act.channel,act.tunnel)
  local res=self:converge(m2,self:want(m2),'switch',nil,Mo.others_async(m2,act.tunnel))
  local ok=res~=nil and res.phase=='COMMITTED'
  if ok then self:save_model(m2) end
  local verdict=ok;if res==nil then verdict=nil end  -- A81-07: no plan = no verdict
  st=PC.after_tier(st,act,verdict,now,cfg)
  self:say(act.code,{{'channel',act.channel},{'to',act.tunnel},{'from',act.from},{'lane',true},
    {'phase',res and res.phase or nil}})
  return st
end

function App:neuro_facts(st,now) ND.facts(self,st,now) end
function App:neuro_watch(...) ND.watch(self,...);require('ov_neurostick').step(self,(select(7,...))) end  -- a method: the tick function is at Lua's limit of outer names

-- remove the background check's interface (see py warm_stop)
function App:warm_stop()
  self.warm=nil
  ND.probe_end(self,nil,true)  -- a13-158: a check still open here was cut (see py)
  self.ctx:run(P.warm_down(P.WARM_DEV))
end

-- the background check of the spare WireGuard servers, one probe at a time, never inside a wait (see py warm_step)
function App:warm_step(model,st,act,wan,facts,now,cfg)
  local w=self.warm
  local real=act['do']~='none' or wan==false or facts.late==true
  if w~=nil then
    if real then self:warm_stop();return st end
    local t1=self.ctx:clock()
    local hs=E.handshake(self.ctx,w.dev,w.pub)
    local live=hs~=nil and hs>0
    ND.heard(self,hs,live and self.ctx:clock() or t1)  -- a handshake: the time AFTER the read (see py)
    if not live and now-w.t0<Ctl.warm_wait(cfg) then return st end  -- a12-72e FIX Н7: 22 s, not 11 s, before «dead»
    ND.probe_end(self,self.ctx:clock())
    self:warm_stop()
    local keep_n,keep_l=st._note,st._lnote
    st=Ctl.warm_note(st,w.server,live,now,cfg,now-w.t0)
    st._note,st._lnote=keep_n,keep_l
    self:say(live and C('OWN-WARM-OK') or C('OWN-WARM-FAIL'),
      {{'tunnel',w.tunnel},{'server',w.server},{'seconds',math.floor((now-w.t0)*10+0.5)/10}})
    return st
  end
  if real or self.settings.warm~='on' then return st end
  local cand=Ctl.warm_pick(PC.lanes_view(model,st),st,now,cfg,facts)  -- a13-155 (Codex 155-03, see py)
  if cand==nil then return st end
  local srv=by_id(model.servers,cand.server)
  local keep_n,keep_l=st._note,st._lnote
  st=Ctl.warm_note(st,cand.server,nil,now,cfg)  -- the storm guard's clock starts with the START
  st._note,st._lnote=keep_n,keep_l
  if srv==nil then return st end
  self.ctx:run(P.warm_down(P.WARM_DEV))  -- a stray interface of a dead daemon
  local plan=P.warm_steps(P.WARM_DEV,srv)
  if P.check_secrets(plan,self.ctx.secrets)~=nil then self:say(C('OWN-SECRET-IN-ARGV'));return st end
  local t1=self.ctx:clock()  -- the net's ten seconds count from here (see py)
  for _,s in ipairs(plan.steps) do
    local data,have=E.stdin_of(self.ctx,plan,s.stdin)
    local rc=1
    if have then rc=self.ctx:run(s.argv,data) end
    if rc~=0 then self:warm_stop();return st end  -- our own failure is no evidence about the server
  end
  self.warm={dev=P.WARM_DEV,tunnel=cand.tunnel,server=cand.server,pub=srv.pub,t0=now}
  ND.probe_start(self,st,cand.server,t1,tostring(srv.pub)..'@'..tostring(srv.host))
  return st
end

-- a12-110: remove the continuous test's interface; with why the testing itself ends (VPN-OWN-541 once, see py test_stop)
function App:test_stop(why,now)
  local t=self.test
  if t~=nil and t.batch~=nil then
    self.ctx:run(P.warm_down(P.TEST_DEV))
    t.batch=nil
  end
  if why~=nil and t~=nil then
    self.test=nil
    local f={{'why',why}}
    if now~=nil then f[#f+1]={'seconds',math.floor((now-t.since)*10+0.5)/10} end
    self:say(C('OWN-TEST-STOP'),f)
  end
end

-- a12-110 (owner 30.11 ~16:30): TESTING is separate from CARRYING - the WireGuard servers of the dead members are tested round after round
-- on a throw-away interface while every member of the pair is dead (see py test_step)
function App:test_step(model,st,act,wan,facts,now,cfg)
  local t=self.test
  cfg=Ctl._cfg_of(cfg)
  local off=self.settings.test~='on'
  local down=wan==false or facts.late==true
  local cands=nil
  if not off and not down then cands=Ctl.test_cands(model,st,now,cfg,facts) end
  local pair={}
  for _,c in ipairs(model.channels or {}) do
    if c.role=='pair' then for _,m in ipairs(c.members or {}) do pair[m]=true end end
  end
  for tid,ex in pairs(self.ov or {}) do  -- the OpenVPN members of the dead pair are tested at the account's pace (see py)
    ex.testing=cands~=nil and #cands>0 and pair[tid]==true
  end
  if cands==nil or #cands==0 then
    if t~=nil then self:test_stop(off and 'off' or (wan==false and 'wan' or 'recovered'),now) end
    return st
  end
  local tun=act.tunnel
  local wg_real=(act['do']=='server' or act['do']=='restart') and type(tun)=='string' and not Mode.is_ovpn(model,tun)
  local beside,clash=test_beside(model,act,wg_real,cfg)  -- a12-112 outage: the test beside a real WireGuard walk step (see py)
  if t==nil then
    self.ctx:run(P.warm_down(P.TEST_DEV))  -- a stray interface of a dead daemon
    t={since=now,cursor=0,batch=nil,t0=nil}
    self.test=t
    self:say(C('OWN-TEST-START'),{{'servers',#cands},{'batch',cfg.test_batch},{'window',cfg.test_window}})
  end
  if t.batch~=nil then
    local hit=false
    if beside then for _,x in ipairs(t.batch) do if clash(x.server) then hit=true end end end
    if wg_real and (not beside or hit) then self:test_stop();return st end  -- abandoned without a verdict
    local rc,out=self.ctx:run({'wg','show',P.TEST_DEV,'latest-handshakes'})
    local live={}
    for _,x in ipairs(t.batch) do
      if rc==0 and (K.handshake_of(out,P.TEST_DEV,x.pub) or 0)>0 then live[#live+1]=x end
    end
    if #live==0 and now-t.t0<cfg.test_window then return st end
    self:test_stop()  -- the interface goes BEFORE a tunnel takes the answering server
    local keep_n,keep_l=st._note,st._lnote
    for _,x in ipairs(live) do
      st=Ctl.warm_note(st,x.server,true,now,cfg)
      self:say(C('OWN-TEST-ANSWER'),{{'tunnel',x.tunnel},{'server',x.server},{'seconds',math.floor((now-t.since)*10+0.5)/10}})
    end
    st._note,st._lnote=keep_n,keep_l
    if #live>0 then return st end  -- decide takes it in the next tick (tested_live)
  end
  if wg_real and not beside then return st end
  local n=#cands
  local start=t.cursor%n
  local batch,ident,nxt,other={},nil,n,nil
  for i=0,n-1 do
    local c=cands[((start+i)%n)+1]
    local srv=by_id(model.servers,c[2])
    if srv~=nil and srv.pub and srv.pub~='' and (ident==nil or srv.identity==ident) and not (beside and clash(c[2])) then
      ident=srv.identity
      batch[#batch+1]={tunnel=c[1],server=c[2],pub=srv.pub,srv=srv}
      if #batch>=math.floor(cfg.test_batch) then nxt=i+1;break end
    elseif srv~=nil and srv.pub and srv.pub~='' and ident~=nil and srv.identity~=ident and other==nil then other=i end  -- a13-153 (see py)
  end
  if #batch<math.floor(cfg.test_batch) and other~=nil then nxt=other end
  t.cursor=(start+nxt)%n  -- the next batch starts after the last server taken (one identity per batch)
  if #batch==0 then return st end
  local srvs={}
  for _,x in ipairs(batch) do srvs[#srvs+1]=x.srv end
  local plan=P.test_steps(P.TEST_DEV,srvs)
  if P.check_secrets(plan,self.ctx.secrets)~=nil then self:say(C('OWN-SECRET-IN-ARGV'));return st end
  for _,s in ipairs(plan.steps) do
    local data,have=E.stdin_of(self.ctx,plan,s.stdin)
    local rc=1
    if have then rc=self.ctx:run(s.argv,data) end
    if rc~=0 then self.ctx:run(P.warm_down(P.TEST_DEV));return st end  -- our own failure is no evidence about the servers
  end
  local b={}
  for _,x in ipairs(batch) do b[#b+1]={tunnel=x.tunnel,server=x.server,pub=x.pub} end
  t.batch=b
  t.t0=now
  return st
end

function App:netwd_tick(smp)
  local ok,v=pcall(function()
    if smp==nil then
      if self.nw_kmsg==nil then self.nw_kmsg=NW.kmsg() or false end
      smp=NW.sample(self.settings.netwd_dev,self.nw_kmsg or nil)
    end
    pcall(App.usb_klog,self,smp.klog)  -- a12-107 usb: the stick's kernel findings (see py)
    self:nl_klog(smp)  -- a12-111 stick week: the kernel lines that explain an outage (see py; never raises)
    local persist=E.read_json(self:p('netwd.json'))  -- false = damaged: the history is unknown, never a reboot
    if smp.busy==nil then  -- OP-M6: a transition / the module lock runs
      smp.busy=self:mode()~='on' or exists_path(self:r('lock'))
    end
    local nper,v
    self.nw,nper,v=NW.step(self.nw,persist,smp,self.settings.netwd)
    local old=type(persist)=='table' and type(persist.chain)=='table' and #persist.chain or 0
    -- nper==false = still an unknown history: the damaged file is left alone; a healed one (persist==false) is written
    if nper~=false and (persist==false or #nper.chain~=old or (#nper.chain>0 and nper.chain[#nper.chain]~=persist.chain[old])) then
      E.write_json(self:p('netwd.json'),nper,true)
    end
    if v==nil then return nil end
    local name=string.format('netwd-%s-%d.json',tostring(smp.boot):sub(1,8),math.floor(smp.up or 0))
    E.write_json(self:p(name),NW.evidence(smp,v),true)
    -- Opus 22.11 OP-M6: the decision is published with its code (event log + notice), not only noticed
    self:say(v.code,{{'reason',v.reason},{'frozen_s',v.frozen_s},{'chain',v.chain},{'evidence',name}})
    if v.reboot and not self:reboot_now() then
      self.nw.fired=nil  -- the reboot did not start: the next step decides again (the chain is kept)
      self:say(C('OWN-NETWD-HANG'),{{'reason','reboot-not-started'},{'evidence',name}})
    end
    return v
  end)
  if not ok then io.stderr:write('ov_netwd: '..tostring(v)..string.char(10)) end
  return ok and v or nil
end

App.REBOOT_CMD='(sleep 10; echo 1 >/proc/sys/kernel/sysrq; echo b >/proc/sysrq-trigger) >/dev/null 2>&1 & '..
  'sync; reboot -f >/dev/null 2>&1 &'

-- Opus 22.11 OP-M6: like the product's watchdog - `reboot -f` in the background (a plain reboot goes through procd / rc.d
-- and may never finish on a hung network block) and the sysrq `b` after 10 s. -> the shell started
function App:reboot_now()
  return self.ctx:run({'sh','-c',App.REBOOT_CMD})==0
end

-- a13-150 (MT3000 20.-21.12: the kernel ended processes 11 times for want of memory, once this daemon while every WireGuard was dead): the kernel takes
-- others first. -500 and not less: a daemon that grew past half of the memory is a candidate again. Its children inherit it (OpenVPN, the DNS)
App.OOM_ADJ=-500
App.OOM_FILE='/proc/self/oom_score_adj'
function App.oom_protect(path)  -- -> written? (no right to lower it = as before)
  local f=io.open(path or App.OOM_FILE,'w')
  if not f then return false end
  local w=f:write(tostring(App.OOM_ADJ))
  local c=f:close()
  return w~=nil and c==true
end
function App:cmd_daemon()
  self.daemon=true
  self.trans=Tr.new()  -- a12-82: a new daemon = no open transition (see py)
  -- E82-14 (review -82): the daemon loads the OpenVPN executor at its start (see py cmd_daemon): a package upgrade that
  -- replaces the files under a daemon left running (enabling / restoring) never mixes a new ov_ovrun / ov_ovpn into the old ov_main
  pcall(require,'ov_ovrun')
  self.ctx.lines_max=0  -- Codex 22.11 M6: the daemon logs through the event logger only, nothing kept in memory
  App.oom_protect()
  self:heartbeat()  -- first thing (F1-X2)
  if self:mode()~='off' then pcall(App.daemon_note,self) end  -- a12-97 R2 / a12-98 G-07: stamped unless the mode is off (see py)
  self:daemon_settle()  -- a12-105 (Nano X2): an enable / a return running in another process - wait for it (see py)
  if not self:lock() then return self:say(C('OWN-GATE-BUSY'),{{'lock','boot'}}) end
  local other=self:other_daemon()
  if other then self:unlock();return self:say(C('OWN-GATE-BUSY'),{{'daemon',other}}) end  -- Nano 404c3e26 X3
  -- Nano 22a716eb X2: the pid file and the sweep run inside the protected part, so the lock is always released
  local ok,code=pcall(function()
    E.write_json(self:r('daemon.pid'),self_pid(),false)
    self:rpc_sweep('start')  -- security review 111 L-4 (see py)
    self.rpc_sweep_t=self.ctx:clock()
    self:glog_start('daemon')  -- a12-111 glog (see py)
    self:bt_start()  -- a12-108 tg: the boot timeline (see py)
    self:rearm_said()  -- a12-97 R3: the watchdog started us again after a return that did not finish (VPN-OWN-355, see py)
    if self:mode()=='on' then  -- a12-96: the walk memory from flash before the boot starts any member (see py)
      local okr,rerr=pcall(self.walk_restore,self)
      if not okr then self:say(C('OWN-PERSIST-DAMAGED'),{{'why',tostring(rerr)}}) end
    end
    pcall(self.linger_boot,self)  -- a12-103: our OpenVPN session interrupted by the boot (see py)
    self:product_apply(true)  -- owner 23.11: the product's return policy / walk order
    self:gl_watch(true)  -- owner 23.11: GL's own switching scripts must not compete
    self:ovpn_sweep(false,self:mode()=='on')  -- Nano 5199b7f6 X1 / a12-82: live ones kept for adoption only while the mode is 'on' (see py)
    local m0=self:model()  -- Nano a73 p2 X6: the openvpn launch is probed here, before the first tick (see py)
    if type(m0)=='table' and #Mode.ovpn_members(m0)>0 then self:ovpn_caps() end
    local c=self:cmd_boot()
    self:off_boot()  -- a96 B95-02 (see py off_boot)
    return c
  end)
  self:unlock()
  if not ok then
    if not E.erofs(code) then error(code,0) end
    self:flash_ro_enter('boot')  -- a12-107: EROFS past ov_exec - the read-only flash, never a daemon crash (see py)
    code=C('OWN-FLASH-RO')
  end
  if self:flash_ro() and self:mode()~='on' and self:mode()~='off' and not self:holding() then
    code=self:flash_ro_idle()  -- a12-107: alive (never a procd crash loop) until GL's VPN answers (see py)
  end
  if self:mode()~='on' and not self:holding() then  -- (14): a held block keeps the daemon
    self:ovpn_down()
    self:core_publish()  -- a12-108 tg: the boot timeline stays readable (see py)
    self:daemon_retire()  -- a12-105 G-07: the mode is off - procd must not start us again (see py)
    return code
  end
  -- Codex 22.11 H6: during a return to GL (restoring) the daemon stays and keeps its carriers (no tick) until GL's
  -- route is confirmed and the mode is off - or the return is rolled back to on
  while true do
    local m=self:mode()
    if m~='on' and m~='restoring' then break end
    if m=='restoring' and self:flash_ro() and not self:holding() then self:flash_ro_idle();m=self:mode() end  -- a12-107 critic M-1
    if m~='on' and m~='restoring' then break end
    if m~='on' and next(self.ovadopt or {})~=nil then self:ovpn_orphans(self.ctx:clock()) end  -- a12-82 integration (see py)
    self:heartbeat(true)
    local t0=self.ctx:clock()
    if t0-(self.rpc_sweep_t or 0)>=App.RPC_SWEEP_EVERY or t0<(self.rpc_sweep_t or 0) then self.rpc_sweep_t=t0;self:rpc_sweep('tick') end  -- security review 111 L-4
    local pt=nil  -- a12-107 probe: the durations of this loop's parts (see py)
    if self:ptrace_on() then pt={} end
    if m=='on' then
      self:settings_reload()  -- E82-03: a value saved on the page works in the running module (see py)
      self:product_apply()
    end
    if pt then pt.set=self.ctx:clock() end
    if m=='restoring' and self:holding() and self.ctx:clock()-(self.hold_t or 0)>=App.HOLD_EVERY and self:lock(5) then
      local okh,eh=pcall(function() self:hold_check('daemon') end)  -- (14): under the lock (see py)
      self:unlock()
      if not okh then error(eh,0) end
    end
    local pend=nil
    if m=='on' then pend=self:restore_pending() end
    if pend=='pickup' then self:daemon_pickup()  -- a12-103: the owner's return whose worker never ran - the daemon runs it now (see py)
    elseif m=='on' and pend==nil and self:lock(5) then  -- an owner command holds the lock: skip this tick, never queue up
      -- a12-72e: the healer inside the lock - it never races an owner's return to GL
      local okt,err=pcall(function()
        self:gl_watch()
        if pt then pt.glw=self.ctx:clock() end
        local oks,es=pcall(self.gl_sync,self)  -- Nano indep p2 X1: the opt-in comparison never stops the daemon
        if not oks then self:say(C('OWN-STATE-UNKNOWN'),{{'action','gl_sync'},{'error',(string.gsub(string.sub(tostring(es),1,60),'[^%w_.:-]','_'))}}) end
        if pt then pt.sync=self.ctx:clock() end
        self:cmd_tick()
        if pt then pt.tick=self.ctx:clock() end
        self:ovlive_write()  -- a12-103: the flash mark of our running OpenVPN sessions (see py)
        self.nospace_said=nil  -- nanohigh H13: a whole tick again (see py)
      end)  -- -73 indep: gl_sync (rare, never waits on DNS)
      self:unlock()
      if not okt and App.nospace(err) then self:tick_nospace();okt=true end  -- nanohigh H13: a full tmpfs / flash ends this tick only (see py)
      if not okt then
        -- a12-104: an argument refusal raised past ov_exec Ctx:run (which itself returns 126 + VPN-OWN-383) ends this tick only (see py)
        if type(err)=='string' and string.sub(err,1,#E.ARGV_REFUSED)==E.ARGV_REFUSED then
          self:say(C('OWN-ARGV-REFUSED'),{{'where','tick'},{'error',string.sub(err,1,96)}})
        elseif E.erofs(err) then self:flash_ro_enter('tick')  -- a12-107: ends this tick only (see py)
        else error(err,0) end
      end
    end
    self:netwd_tick()  -- lesson 12: outside the lock - a held lock never blinds the watchdog
    self:usb_tick()  -- a12-107 usb: outside the lock; never raises
    self:glog_tick()  -- a12-111 glog: the flash writer of the state journal (see py)
    self:wear_tick()  -- a12-111 wear: the flash wear counters, at most once per hour (see py)
    self:watch_bypass_safe(self.ctx:clock())  -- a13-162 (see py)
    if self.ctx:clock()-(self.nrel_t or -1e9)>=30 then  -- a12-110: the held Telegram notices (see py)
      self.nrel_t=self.ctx:clock()
      pcall(self.notice_release,self)
    end
    self:news_tick()  -- a12-110 news: a separate short process when due (see py); never raises
    self:proof_tick()  -- a12-111 mt6000fit: the NordVPN proof of the waiting servers (a separate short process, see py); never raises
    AP.tick(self)  -- a12-111 nordpool: the provider auto-pool refresh (`autopool-bg`, see py); never raises
    local core=self:core_publish()  -- a12-108: the ONE published state (see py)
    self:state_publish(false,App.state_sig(core))  -- a13-137: the ONE state of the page (ov_state; F15: every TICK_S or on a change, see py)
    self:alive_stamp()  -- a12-108 tg: the last sign of life on flash (see py)
    self:heartbeat(true)
    if pt then self:ptrace(App.ptrace_loop(t0,pt,self.ctx:clock())) end
    local rest=self.settings.tick-(self.ctx:clock()-t0)
    if rest<0.5 then rest=0.5 end  -- Fable FR73 #1: always a gap OUTSIDE the lock (the lock polls every 0.2 s) for an owner command
    self.ctx:sleep(rest)
  end
  self:core_publish()  -- a12-111 stick week 2: the last snapshot - the loss recorder closes its episodes (see py)
  self:ovpn_down()  -- Nano 5199b7f6 X1: the mode went off elsewhere: our children go with us
  self:watch_table_drop()  -- a13-162
  self.usb_last=nil  -- a12-107 usb: the last batch into the RAM spool (the writer drains it; never the stick here - critic H-1)
  pcall(App.usb_flush_all,self,self.ctx:clock())
  self:daemon_retire()  -- a12-105 G-07: the return to GL completed - the service leaves procd with the daemon (see py)
  return C('OWN-OFF')
end

-- a12-105 G-07: the daemon that ends with the mode `off` removes the module service from procd (`respawn 60 2 5` restarted ANY exit: 5
-- starts that found the mode off, then a false «crash loop» in the log after every return to GL). Under the module lock, the mode read
-- `off` again under it; procd ends this process with SIGTERM while it removes the instance (the last step). VPN-OWN-385. Tests (root
-- set): the argv goes to <root>/daemon-retire.json, nothing runs. See py daemon_retire.
App.SERVICE_NAME='homensai-ov'
App.RETIRE_ARGV={'ubus','call','service','delete','{"name":"homensai-ov"}'}
App.SETTLE_MAX=900
function App:daemon_retire()
  if not self.daemon or self:mode()~='off' then return nil end
  local t0=self.ctx:clock()
  while not self:lock(5) do  -- a12-105 (Nano X2): wait for a busy lock while the mode stays off (see py)
    if self:mode()~='off' or self.ctx:clock()-t0>=App.SETTLE_MAX then return nil end  -- an enable began: one respawn waits for it
    self:heartbeat()
    self.ctx:sleep(1)
  end
  local ok,res=pcall(function()
    if self:mode()~='off' or file_there(self:p(App.HOLD_FILE)) then return nil end
    pcall(App.off_finish_retire,self)  -- a13-137 (see py)
    os.remove(self:r(App.STATE_FILE))  -- a13-137 F6 (see py)
    local code=self:say(C('OWN-DAEMON-RETIRED'),{{'service',App.SERVICE_NAME},{'why','mode-off'}})
    local argv={}
    for i,a in ipairs(App.RETIRE_ARGV) do argv[i]=a end
    local root=self.root or ''
    if root~='' then E.write_json(root..'/daemon-retire.json',argv,false) else self.ctx:run(argv) end
    return code
  end)
  self:unlock()
  if not ok then error(res,0) end
  return res
end
-- the module lock is held by another live process (see py lock_held)
function App:lock_held()
  local pid=E.read_file(self:r('lock')..'/pid')
  pid=pid and string.match(pid,'^%s*(%d+)%s*$') or nil
  return pid~=nil and pid~=tostring(E.pid()) and exists_path('/proc/'..pid..'/stat')
end
-- a12-105 (Nano X2): a daemon started while another process runs a transition under the lock waits for it (see py daemon_settle)
function App:daemon_settle()
  local t0,waited=self.ctx:clock(),false
  while (self:mode()=='enabling' or self:mode()=='restoring') and self:lock_held() and self.ctx:clock()-t0<App.SETTLE_MAX do
    waited=true
    self:heartbeat()
    self.ctx:sleep(1)
  end
  return waited
end

function App:cmd_server(tid,sid)
  if self:mode()~='on' then return self:say(C('OWN-OFF'),{{'tunnel',tid}}) end  -- Nano F2 r2-D3
  local model=self:model()
  -- Review R3 A04: owner RPC observes live server blocks, just like the daemon.
  local raw=E.read_json(self:r('ctl.json'))
  local now=self.ctx:clock()
  if sid~=nil and Ctl.blocked_for(raw,sid,now)>0 then return self:say(C('OWN-SERVER-EXHAUSTED'),{{'tunnel',tid},{'server',sid},{'why','blocked'}}) end
  local sel=Mo.select_server(model,tid,{now=now,target=sid,blocked=type(raw)=='table' and raw.blocked or nil})
  if sel.code~=C('OWN-SERVER-CHANGE') then return self:say(sel.code,{{'tunnel',tid}}) end
  local m2=Mo.apply_server(model,tid,sel.to)
  local cur=by_id(model.tunnels or {},tid)
  self:tlog_begin('server:'..tid,'server',{f=tid,fs=cur and cur.active or nil,t=tid,ts=sel.to})  -- a12-103 flash (see py)
  local res=self:converge(m2,self:want(m2),'server',nil,Mo.others_async(m2,tid))
  if res and res.phase=='COMMITTED' then
    self:save_model(m2)
    raw=E.read_json(self:r('ctl.json'))
    if type(raw)=='table' and type(raw.pending)=='table' and raw.pending[tid]~=nil then  -- a13-153: the daemon's attempt on the server before (see py)
      raw.pending[tid]=nil
      if type(raw.held)=='table' then raw.held[tid]=nil end
      E.write_json(self:r('ctl.json'),raw,false)
    end
    self:wg_kick(m2,tid,sel.to)  -- a12-102: the owner's change of a member that does not carry gets its handshake kicked too (see py)
  end
  local dev=by_id(m2.tunnels,tid).dev
  local last
  for _,x in ipairs(res and res.waited or {}) do if x[1]==dev then last=x end end
  local code=self:say(res and res.code or C('OWN-STATE-UNKNOWN'),{{'tunnel',tid},{'to',sel.to},
    {'identity_change',sel.identity_change},{'wait',last and last[2] or nil},{'live',last and last[3] or nil}})
  if res then self:proof_outcome(sel.to,res.phase=='COMMITTED' and (last==nil or last[3]==true)) end
  self:tlog_end('server:'..tid,code)  -- a12-103 flash
  return code
end

-- a12-113 (owner 02.12 21:30 / 21:40): the RPC «Перейти сейчас» - this server of this member now, and the pair channel holds the member
-- (WireGuard: cmd_server; OpenVPN: the daemon's executor takes THAT host at its next quiet tick, owner-pick.json). See py server_now.
App.OWNER_PICK_OVPN=true  -- a12-115 open again (see py)
App.OWNER_PICK='owner-pick.json'
App.OWNER_PICK_TTL=120
local function lan_stage(code)  -- round 2 A02 (see py _lan_stage)
  if code==C('OWN-JOURNAL-COMMITTED') then return 'COMMITTED' end
  if code==C('OWN-PROVIDER-FAILOVER') or code==C('OWN-OWNER-WALK') then return 'REQUESTED' end  -- a13-137 F5 (see py)
  return 'REFUSED'
end
function App:server_now(tid,sid)
  self._sn={server=nil,lan='NONE'}  -- round 2 A02: the stages of this command
  if type(tid)~='string' or type(sid)~='string' or tid=='' or sid=='' then
    return self:say(C('OWN-UNKNOWN-ID'),{{'action','server_now'}})
  end
  if self:mode()~='on' then return self:say(C('OWN-OFF'),{{'action','server_now'},{'tunnel',tid}}) end
  local model=self:model() or {}
  local t,e,host
  for _,x in ipairs(model.tunnels or {}) do if type(x)=='table' and x.id==tid then t=x;break end end
  for _,x in ipairs(model.openvpn or {}) do if type(x)=='table' and x.id==tid then e=x;break end end
  if t~=nil then
    local mine=false
    for _,x in ipairs(t.servers or {}) do if x==sid then mine=true;break end end
    if not mine then return self:say(C('OWN-UNKNOWN-ID'),{{'action','server_now'},{'tunnel',tid},{'server',sid}}) end
  elseif e~=nil and not App.OWNER_PICK_OVPN then  -- a12-114: closed until the LAN path after a host change is proven (see py)
    return self:say(C('OWN-NOT-SUPPORTED'),{{'action','server_now'},{'tunnel',tid},{'why','ovpn-closed'}})
  elseif e~=nil then
    for _,h in ipairs(e.servers or {}) do if type(h)=='table' and h.id==sid then host=h;break end end
    if host==nil or type(host.host)~='string' then return self:say(C('OWN-UNKNOWN-ID'),{{'action','server_now'},{'tunnel',tid},{'server',sid}}) end
  else
    return self:say(C('OWN-UNKNOWN-ID'),{{'action','server_now'},{'tunnel',tid}})
  end
  if not self:lock(15) then return self:say(C('OWN-GATE-BUSY'),{{'lock','ownvpn'}}) end
  local ok,r=pcall(function()
    local code
    -- Re-read under lock; reject stale ids and active blocks (see Python).
    if self:mode()~='on' then return self:say(C('OWN-OFF'),{{'action','server_now'},{'tunnel',tid}}) end
    local current=self:model() or {}
    t=by_id(current.tunnels or {},tid);e=by_id(current.openvpn or {},tid)
    if t~=nil then
      if not contains(t.servers or {},sid) then return self:say(C('OWN-UNKNOWN-ID'),{{'tunnel',tid},{'server',sid}}) end
      self:owner_walk_end()  -- a13-131: a new owner command ends an older walk (see py)
      self:owner_pick_end()  -- a13-153 (see py)
      if Ctl.blocked_for(E.read_json(self:r('ctl.json')),sid,self.ctx:clock())>0 then code=C('OWN-SERVER-EXHAUSTED')  -- a13-131 (see py)
      elseif t.active~=sid then code=self:cmd_server(tid,sid) else code=C('OWN-SERVER-SAME') end
      if code~=C('OWN-JOURNAL-COMMITTED') and code~=C('OWN-SERVER-SAME') then
        if self:owner_walk_start(current,tid,sid) then self._sn.server='REQUESTED';self._sn.lan='REQUESTED';return C('OWN-OWNER-WALK') end
        self._sn.server='REFUSED';return code
      end
      self._sn.server=(code==C('OWN-SERVER-SAME')) and 'NOOP' or 'COMMITTED'
    else
      if e==nil or not App.OWNER_PICK_OVPN then return self:say(C('OWN-UNKNOWN-ID'),{{'tunnel',tid},{'server',sid}}) end
      host=by_id(e.servers or {},sid)
      if host==nil or type(host.host)~='string' or not PF.host_ok(e,host) then self._sn.server='REFUSED';return self:say(C('OWN-SERVER-EXHAUSTED'),{{'tunnel',tid},{'server',sid},{'why','ineligible'}}) end
      -- round 4 (see py): a COLD channel (no executor = no key in ovpn.json) refuses here, it is not «accepted» and dropped
      local ovj=E.read_json(self:r('ovpn.json'))
      if type(ovj)~='table' or ovj[tid]==nil then
        self._sn.server='REFUSED';self._sn.why='ovpn-not-running'
        return self:say(C('OWN-NOT-SUPPORTED'),{{'tunnel',tid},{'server',sid},{'why','ovpn-not-running'}})
      end
      local old=E.read_json(self:r(App.OWNER_PICK));local now=self.ctx:clock()
      if type(old)=='table' and type(old.t)=='number' and now-old.t>=0 and now-old.t<=App.OWNER_PICK_TTL then self._sn.server='REFUSED';return self:say(C('OWN-GATE-BUSY'),{{'tunnel',tid},{'server',sid},{'why','owner-pick-pending'}}) end
      self:owner_walk_end()  -- a13-131; a13-150 (Codex r5 R3): only an accepted one (see py)
      E.write_json(self:r(App.OWNER_PICK),{tunnel=tid,server=sid,t=now,want={host=host.host,port=host.port,proto=host.proto}},false)
      self:say(C('OWN-SERVER-CHANGE'),{{'tunnel',tid},{'server',sid},{'owner',true},{'phase','REQUESTED'}})
      self._sn.server='REQUESTED'
      code=C('OWN-JOURNAL-COMMITTED')
    end
    local m=self:model() or {}
    local ch
    for _,c in ipairs(Mo.effective(m).channels or {}) do
      if c.role=='pair' then
        for _,x in ipairs(c.members or {}) do if x==tid then ch=c;break end end
      end
      if ch then break end
    end
    if ch==nil then
      -- a12-118: the tunnel is the RESERVE provider's member of the pair -> the same «switch here» as the reserve's card (see py)
      if t~=nil and PV.reserve_name(m)~=nil then  -- Nano a118 X4: a WireGuard reserve tunnel only (see py)
        local fr=PV.attach_reserve(m,self.settings.reserve_keep,self.settings.reserve_plan)
        for _,c in ipairs(fr.channels) do
          if c.role=='pair' and type(c.reserve)=='table' and contains(c.reserve.members or {},tid) then
            local c2=self:cmd_switch(c.id,tid);self._sn.lan=lan_stage(c2);return c2
          end
        end
      end
      return code
    end
    if ch.active~=tid then
      local c2=self:cmd_switch(ch.id,tid);self._sn.lan=lan_stage(c2)
      if t~=nil and self._sn.lan=='REFUSED' and self:owner_walk_start(m,tid,sid) then self._sn.lan='REQUESTED';return C('OWN-OWNER-WALK') end  -- a13-131 (see py)
      if self._sn.lan=='COMMITTED' then self:owner_walk_end() end
      return c2
    end
    self:set_manual(m,ch.id,tid)
    self._sn.lan='CARRIER'
    self:owner_walk_end()
    return code
  end)
  self:unlock()
  if not ok then error(r,0) end
  return r
end

-- a13-131 (owner 07.12): «Переключиться сюда» is a COMMAND - the owner walk over the tunnel's servers (see py owner_walk_start / _step)
App.OWNER_WALK='owner-walk.json'
App.OWNER_WALK_TTL=900
function App:owner_walk_start(model,tid,sid)  -- (see py: only a non-carrying member of the pair)
  local t=by_id((model or {}).tunnels or {},tid)
  local pair
  for _,c in ipairs(Mo.effective(model or {}).channels or {}) do if c.role=='pair' and contains(c.members or {},tid) then pair=c;break end end
  if t==nil or pair==nil or pair.active==tid or #(t.servers or {})<2 then return false end
  E.write_json(self:r(App.OWNER_WALK),{tunnel=tid,channel=pair.id,tried={sid},t=self.ctx:clock()},false)
  self:reserve_wait_drop(model,pair.id)
  self:probe_note(C('OWN-OWNER-WALK'),{{'tunnel',tid},{'failed',sid},{'phase','START'}})
  return true
end

function App:owner_walk_end() os.remove(self:r(App.OWNER_WALK)) end  -- (see py)
function App:owner_pick_end() os.remove(self:r(App.OWNER_PICK)) end  -- a13-153 (see py)

function App:owner_fresh(model,tid)  -- a13-137 F5: the map's fresh «yes» of `tid` from <ram>/ready.json (see py owner_fresh)
  local v=E.read_json(self:r('ready.json'))
  if type(v)~='table' or type(v.items)~='table' then return false end
  local lim=type(v.fresh_s)=='number' and v.fresh_s or OL.SETTINGS.online_fresh
  lim=math.min(lim,OL.cfg(self.settings).online_fresh,OL.FRESH_MAX)  -- a13-137 R11: the owner's current setting too (see py)
  local now=self.ctx:clock()
  local t=by_id((model or {}).tunnels or {},tid)
  if t==nil then return false end  -- a13-137 R2-2: an OpenVPN member: the move is always the daemon's (see py)
  local s=by_id((model or {}).servers or {},t.active)
  if s==nil then return false end
  local ctl=E.read_json(self:r('ctl.json'))  -- a13-137 R3-2: the whole identity incl. the restart clock (see py)
  local want=App.judge_idn(t,s,type(ctl)=='table' and ctl or nil)
  for _,x in ipairs(v.items) do
    if type(x)=='table' and x.key==tid and x.state=='yes' and type(x.at)=='number' and now-x.at>=0 and now-x.at<=lim then
      -- a13-137 R2-2: only the SAME measurement identity as the current server (see py)
      return x.server==t.active and type(x.idn)=='string' and x.idn==want
    end
  end
  return false
end

function App:owner_switch_request(model,cid,tid)  -- a13-137 F5: the walk / its wait form (see py owner_switch_request)
  local t=by_id((model or {}).tunnels or {},tid)
  local pair
  for _,c in ipairs(Mo.effective(model or {}).channels or {}) do if c.role=='pair' and contains(c.members or {},tid) then pair=c;break end end
  local now=self.ctx:clock()
  if t~=nil and pair~=nil and pair.id==cid and pair.active~=tid and #(t.servers or {})>=2 then
    E.write_json(self:r(App.OWNER_WALK),{tunnel=tid,channel=cid,tried={},t=now},false)
  else
    E.write_json(self:r(App.OWNER_WALK),{tunnel=tid,channel=cid,tried={},t=now,wait=true},false)
  end
  self:reserve_wait_drop(model,cid)
  self:probe_note(C('OWN-OWNER-WALK'),{{'tunnel',tid},{'channel',cid},{'phase','START'},{'why','no-fresh-yes'}})
end

function App:reserve_wait_drop(model,cid,only)  -- a13-150 F19 (Codex r1 A4, see py)
  local raw=E.read_json(self:p('manual.json'))
  local c=by_id((model or {}).channels or {},cid)
  local x=type(raw)=='table' and raw[cid] or nil
  if c~=nil and x~=nil and not contains(c.members or {},x) and c.active~=x and (only==nil or only==x) then
    raw[cid]=nil
    E.write_json(self:p('manual.json'),raw,true)
  end
end

function App:owner_walk_allowed(model,t,st,now)  -- (see py owner_walk_allowed)
  local out={}
  for _,sid in ipairs(t.servers or {}) do
    local sv=by_id((model or {}).servers or {},sid)
    local ok=sv~=nil and sv.usable and PF.on(sv) and I.ipv4(sv.host)~=nil
    if ok and t.countries~=nil and not contains(t.countries,sv.country) then ok=false end
    if ok and Ctl.blocked_for(st,sid,now)>0 then ok=false end
    if ok then out[#out+1]=sid end
  end
  return out
end

function App:owner_walk_step(full,model,st,probes,now,wan_down)  -- (see py owner_walk_step)
  local raw=E.read_json(self:r(App.OWNER_WALK))
  if type(raw)~='table' or wan_down then return nil end
  local tid,t0=raw.tunnel,raw.t
  local tried={}
  if type(raw.tried)=='table' then for _,x in ipairs(raw.tried) do if type(x)=='string' then tried[#tried+1]=x end end end
  local function finish(code,why)
    self:owner_walk_end()
    self:probe_note(code,{{'tunnel',tid},{'tried',#tried},{'why',why}})
    return nil
  end
  local function put(cur,at,moving)
    E.write_json(self:r(App.OWNER_WALK),{tunnel=tid,channel=raw.channel,tried=tried,t=t0,cur=cur,at=at,moving=moving},false)
  end
  if type(tid)~='string' or type(t0)~='number' or now-t0<0 or now-t0>App.OWNER_WALK_TTL then return finish(C('OWN-OWNER-WALK-EXHAUSTED'),'timeout') end
  if raw.wait==true then  -- a13-137 F5: the WAIT form (see py)
    local ch
    for _,c in ipairs(full.channels or {}) do if c.id==raw.channel and contains(c.members or {},tid) then ch=c;break end end
    if ch==nil then return finish(C('OWN-OWNER-WALK-EXHAUSTED'),'gone') end
    if ch.active==tid then
      self:owner_walk_end()
      self:set_manual(full,ch.id,tid)
      self:probe_note(C('OWN-OWNER-WALK-DONE'),{{'tunnel',tid},{'tried',0},{'why','carrier'}})
      return nil
    end
    local wat=type(raw.at)=='number' and raw.at or 0
    if raw.moving and now-wat>=0 and now-wat<3 then return nil end
    local p=type(probes)=='table' and probes[tid] or nil
    if type(p)=='table' and p.ok==true and Ctl._fresh_answer(probes,tid) and not (type(st.pending)=='table' and st.pending[tid]~=nil)
        and not Ctl.switch_held(st,tid,now,self.settings) then  -- a13-137 (Nano X1): no retry storm after a failed switch (see py)
      E.write_json(self:r(App.OWNER_WALK),{tunnel=tid,channel=raw.channel,tried=tried,t=t0,wait=true,moving=true,at=now},false)
      return {['do']='switch',channel=ch.id,tunnel=tid,from=ch.active,owner=true,code=C('OWN-CHANNEL-SWITCH')}
    end
    if raw.moving then E.write_json(self:r(App.OWNER_WALK),{tunnel=tid,channel=raw.channel,tried=tried,t=t0,wait=true},false) end
    return nil
  end
  local t=by_id(full.tunnels or {},tid)
  local pair
  for _,c in ipairs(full.channels or {}) do if c.role=='pair' and contains(c.members or {},tid) then pair=c;break end end
  if t==nil or pair==nil then return finish(C('OWN-OWNER-WALK-EXHAUSTED'),'gone') end
  if type(st.pending)=='table' and st.pending[tid]~=nil then return nil end
  local cur=type(raw.cur)=='string' and raw.cur or nil
  local p=type(probes)=='table' and probes[tid] or nil
  local at=type(raw.at)=='number' and raw.at or 0
  if pair.active==tid and not (raw.moving and t.active==cur) then  -- Codex walk r2/r3 P0: it carries now - never a server change of the carrier (see py)
    self:owner_walk_end()
    self:set_manual(full,pair.id,tid)
    self:probe_note(C('OWN-OWNER-WALK-DONE'),{{'tunnel',tid},{'server',t.active},{'tried',#tried},{'why','carrier'}})
    return nil
  end
  local mt=by_id((model or {}).tunnels or {},tid) or t
  local oks={}
  for _,x in ipairs(self:owner_walk_allowed(model or {},mt,st,now)) do oks[x]=true end
  local function switch(c)
    put(c,now,true)
    return {['do']='switch',channel=pair.id,tunnel=tid,from=pair.active,owner=true,code=C('OWN-CHANNEL-SWITCH')}
  end
  if raw.moving and cur~=nil then
    if pair.active==tid and t.active==cur then
      self:owner_walk_end()
      self:set_manual(full,pair.id,tid)
      self:probe_note(C('OWN-OWNER-WALK-DONE'),{{'tunnel',tid},{'server',cur},{'tried',#tried+1}})
      return nil
    end
    if now-at>=0 and now-at<3 then return nil end
    tried[#tried+1]=cur
    cur=nil
  end
  local fresh=type(p)=='table' and p.ok==true and Ctl._fresh_answer(probes,tid)  -- a13-137 F4: the one criterion (see py)
  if cur~=nil and type(p)=='table' and (p.wait_sites or (p.ok==true and not fresh)) and t.active==cur and now-at>=0 and now-at<60 then return nil end  -- R11 (see py)
  if cur~=nil then
    if t.active==cur and fresh and oks[cur] then return switch(cur) end  -- (see py: still allowed)
    if now-at>=0 and now-at<3 then return nil end
    tried[#tried+1]=cur
  end
  local skip={}
  for _,x in ipairs(tried) do skip[x]=true end
  local allowed={}
  for _,x in ipairs(mt.servers or {}) do if not skip[x] and oks[x] then allowed[#allowed+1]=x end end
  local act=t.active
  if cur==nil and contains(allowed,act) and type(p)=='table' and (p.wait_sites or (p.ok==true and not fresh)) then put(act,now,nil);return nil end  -- R10/R11 (see py)
  if fresh and contains(allowed,act) then return switch(act) end
  local cands={}
  for _,x in ipairs(allowed) do if x~=act then cands[#cands+1]=x end end
  if Mo.order_mode(model,'wg',self.settings.server_order)~='list' then cands=Ctl.rank_order(st,cands) end  -- a13-153 (see py)
  if #cands==0 then return finish(C('OWN-OWNER-WALK-EXHAUSTED'),'no-server') end
  local nxt=cands[1]
  put(nxt,now,nil)
  self:probe_note(C('OWN-OWNER-WALK'),{{'tunnel',tid},{'server',nxt},{'tried',#tried},{'phase','NEXT'}})
  return {['do']='server',code=C('OWN-SERVER-CHANGE'),tunnel=tid,server=nxt,owner=true}
end

-- a12-113: the owner's OpenVPN host (server_now), once, while fresh -> an ov_ctl-like action | nil (see py owner_pick_take)
function App:owner_pick_take(model,now)
  local raw=E.read_json(self:r(App.OWNER_PICK))
  if type(raw)~='table' then return nil end
  os.remove(self:r(App.OWNER_PICK))
  local tid,want,t0=raw.tunnel,raw.want,raw.t
  if type(tid)~='string' or type(want)~='table' or type(t0)~='number' or now-t0<0 or now-t0>App.OWNER_PICK_TTL then
    if type(tid)=='string' then self:say(C('OWN-OVPN-NO-CANDIDATE'),{{'tunnel',tid},{'server',raw.server},{'why','owner-pick-expired'}}) end  -- a13-153 (see py)
    return nil
  end
  if not Mode.is_ovpn(model,tid) or self.ov[tid]==nil then self:say(C('OWN-OVPN-NO-CANDIDATE'),{{'tunnel',tid},{'server',raw.server},{'why','owner-pick-executor-not-ready'}});return nil end
  local entry=by_id(model.openvpn or {},tid)
  local host=entry and by_id(entry.servers or {},raw.server) or nil
  if host==nil or not PF.host_ok(entry,host) or host.host~=want.host or host.port~=want.port or host.proto~=want.proto then
    self:say(C('OWN-SERVER-EXHAUSTED'),{{'tunnel',tid},{'server',raw.server},{'why','stale-owner-pick'}});return nil
  end
  return {['do']='server',tunnel=tid,probe=want,code=C('OWN-SERVER-CHANGE'),owner=true,owner_pick_id=raw.server}
end

function App:cmd_restart(tid)
  if self:mode()~='on' then return self:say(C('OWN-OFF'),{{'tunnel',tid}}) end  -- Nano F2 p3-D3
  local model=self:model()
  if model==nil or by_id(model.tunnels,tid)==nil then return self:say(C('OWN-UNKNOWN-ID'),{{'tunnel',tid}}) end
  local ok=self:restart(model,tid)
  return self:say(C('OWN-TUNNEL-RESTART'),{{'tunnel',tid},{'live',ok}})
end

function App:cmd_switch(cid,tid)
  if self:mode()~='on' then return self:say(C('OWN-OFF'),{{'channel',cid}}) end  -- Nano F2 r2-D3
  local model=self:model()
  if model~=nil and PV.reserve_name(model)~=nil then  -- critic -111 H2 (S12): «switch here» on the reserve's card (see py)
    local fr=PV.attach_reserve(model,self.settings.reserve_keep,self.settings.reserve_plan)
    for _,c in ipairs(fr.channels) do
      if c.id==cid and c.role=='pair' and type(c.reserve)=='table' and contains(c.reserve.members or {},tid) then
        if self.settings.provider_failover==0 then  -- a13-150 (Codex r2 A2, see py)
          return self:say(C('OWN-PROVIDER-FAILOVER-OFF'),{{'channel',cid},{'to',tid},{'owner',true},{'phase','REFUSED'}})
        end
        self:set_manual(fr,cid,tid)
        self:owner_walk_end()  -- a13-150 F19 (see py)
        return self:say(C('OWN-PROVIDER-FAILOVER'),{{'channel',cid},{'to',tid},{'owner',true},{'phase','REQUESTED'}})
      end
    end
  end
  local m2,code=Mo.switch_member(model,cid,tid)
  if code==C('OWN-CHANNEL-SWITCH') then  -- a12-81: every server of that member is switched off (see py)
    local live=false
    for _,c in ipairs(Mo.effective(model).channels) do if c.id==cid and contains(c.members,tid) then live=true end end
    if not live then code=C('OWN-NOT-MEMBER') end
  end
  if code==C('OWN-PLAN-NOOP') then  -- a13-150 F19: the carrier itself takes back a command that still waits (see py)
    local raw=E.read_json(self:p('manual.json'))
    local ctl=E.read_json(self:r('ctl.json'))
    local bridged=false
    if type(ctl)=='table' and type(ctl.bridge)=='table' then
      for _,c in ipairs(model.channels or {}) do if c.id==cid and c.role=='pair' then bridged=true end end
    end
    -- a13-152 (L-29 b): the bridge ends too, the LAN stays here (see py)
    if bridged or (type(raw)=='table' and raw[cid]~=nil and raw[cid]~=tid) then self:set_manual(model,cid,tid) end
    self:owner_walk_end()
  end
  if code~=C('OWN-CHANNEL-SWITCH') then return self:say(code,{{'channel',cid},{'to',tid}}) end
  -- Nano a94ea634/66701483 X1: the same refusal as the tick (131); the checks come from the daemon's view ovpn.json
  if next(self.ovcheck)==nil then
    local ov=E.read_json(self:r('ovpn.json'))
    for k,v in pairs(type(ov)=='table' and ov or {}) do
      if type(v)=='table' then self.ovcheck[k]={dev=v.dev,verdict=v.verdict,code=v.code} end
    end
  end
  local refused=Mode.switch_refused(model,tid,Mode.alive_devs(self.ovcheck))
  if refused then return self:say(refused,{{'channel',cid},{'to',tid},{'owner',true}}) end
  if not self:owner_fresh(model,tid) then  -- a13-137 F5: only onto a fresh site «yes», else the daemon takes the command (see py)
    self:owner_switch_request(model,cid,tid)
    return self:say(C('OWN-OWNER-WALK'),{{'channel',cid},{'to',tid},{'owner',true},{'phase','REQUESTED'}})
  end
  local res=self:converge(m2,self:want(m2),'switch',nil,Mo.others_async(m2,tid))
  if res and res.phase=='COMMITTED' then self:save_model(m2);self:set_manual(m2,cid,tid);self:owner_walk_end() end  -- a13-131 (see py)
  return self:say(res and res.code or C('OWN-STATE-UNKNOWN'),{{'channel',cid},{'to',tid}})
end

function App:cmd_resume()
  if self:mode()~='on' then return self:say(C('OWN-OFF'),{{'action','resume'}}) end  -- Nano F2 r3-X2
  local jr=E.read_json(self:r('journal.json'))
  if type(jr)~='table' or type(jr.journal)~='table' then return self:say(C('OWN-PLAN-NOOP')) end
  local act=J.on_boot(jr.journal,self.ctx:boot_id())
  if act.action~='resume' then return self:say(act.code,{{'action',act.action}}) end
  local model=self:model()
  local rolling=jr.journal.phase=='ROLLING-BACK'
  local target  -- Nano a94ea634/66701483 X2: no and/or here (rolling with prev==nil must not resume FORWARD)
  if rolling then target=jr.prev else target=jr.target end
  if target==nil then target=jr.fail_closed and E.closed(jr.target) or empty_desired() end
  self:say(act.code,{{'direction',rolling and 'back' or 'forward'},{'done',jr.journal.done},{'total',jr.journal.total}})
  if not rolling then  -- Nano F2 p2-X1 / r2-D4 / r3-X1: pending conntrack deletions BEFORE the re-plan, «moved» read
    -- from the LIVE kernel (the kill may come after the replace ran but before the journal recorded it; see py)
    local done=jr.journal.done
    local steps=type(jr.plan)=='table' and jr.plan.steps or {}
    local kk=self:kernel(type(jr.model)=='table' and jr.model or model)
    local live=kk.observed and kk.observed.routes or {}
    local moved=false
    for _,s in ipairs(steps) do
      local a=s.argv
      -- stage A: `ip route replace default dev D table T proto 199`; Nano a94ea634/66701483 X3: the route/replace/default
      -- checks were inside the comment (a false «moved» ran the pending conntrack deletions too early)
      if s.kind=='cmd' and type(a)=='table' and #a>=8 and a[1]=='ip' and a[2]=='route' and a[3]=='replace'
        and a[4]=='default' and type(a[8])=='string' and string.find(a[8],'^%d+$') then
        for _,r in ipairs(live) do if r.table==tonumber(a[8]) and r.dev==a[6] then moved=true end end
      end
    end
    for _,s in ipairs(steps) do
      if moved and s.kind=='cmd' and type(s.argv)=='table' and s.argv[1]=='conntrack' and s.n>done then self.ctx:run(s.argv) end
    end
  end
  local fwd_model=(not rolling and type(jr.model)=='table') and jr.model or nil
  local adevs=nil  -- a13-137 R18: a peer restart's resume waits asynchronously (see py)
  if jr.journal.kind=='restart' and type(target)=='table' then
    adevs={}
    for _,l in ipairs(type(target.links)=='table' and target.links or {}) do if type(l)=='table' then adevs[#adevs+1]=l.dev end end
  end
  local res=self:converge(fwd_model or model,target,'resume',jr.fail_closed==true,adevs)
  if res and res.phase=='COMMITTED' and fwd_model then self:save_model(fwd_model) end
  return self:say(res and res.code or C('OWN-STATE-UNKNOWN'),{{'phase',res and res.phase or nil}})
end

function App:restore(reason)  -- a12-103 flash: the return's record ends with the code it gives (see py)
  local code=self:restore0(reason)
  self:tlog_end('return-gl',code)
  return code
end
function App:restore0(reason)
  if self:flash_ro() then  -- a12-107: never halfway; critic M-1: the RAM-only end when GL's VPN answers (see py)
    if self:mode()~='on' or reason=='owner' then
      local done=self:flash_ro_release(reason)
      if done then return done end
    end
    return self:flash_ro_refused('return-gl',reason)
  end
  if reason=='watchdog-crashloop' then  -- a12-97 R2: the watchdog found the daemon in a crash loop (see py restore)
    self:say(C('OWN-DAEMON-CRASHLOOP'),{{'reason',reason},{'starts',self:starts_recent(math.floor(self.ctx:clock()))}})
  end
  self:warm_stop()  -- the background check's interface never outlives the mode
  ND.flush(self)  -- a13-158: what is learned goes to flash (see py)
  self:test_stop('off')  -- a12-110: nor does the continuous test's
  OPD.stop(self)  -- a12-111 ovprobe: nor does the probe helper
  LD.stop(self)  -- a12-112 loss: nor does a loss round (see py)
  if self:holding() then  -- (14): GL is back already - only the check (see py)
    self:tlog_begin('hold','hold',{why=reason})  -- a12-103 flash: a hold found after a boot is timed again (once per boot)
    return self:hold_check(reason)
  end
  self:hold_stale()
  local b=self:gl_backup_read(reason)
  if b==nil then
    if reason~='owner' then return self:return_needs_owner(reason) end  -- A81-08: never blind without the owner
    b=P.gl_backup_emergency(file_there((self.root or '')..'/etc/init.d/vpn-client'))
    self:say(C('OWN-GL-EMERGENCY'),{{'reason',reason},{'mode',self:mode()},{'copies',self:gl_backup_copies()}})
  end
  b=self:full(b)  -- a12-84: the records of GL's VPN family on flash are given back with GL (restore_done)
  local model=self:model() or {servers={},channels={},identities={},tunnels={}}
  local was=self:mode()
  if was=='on' and not self:restore_budget(reason) then return C('OWN-RESTORE-GIVEN-UP') end
  local interrupted=was~='on'  -- Opus 22.11 OP-H1: enabling / restoring / unknown found by a boot or the watchdog
  self:tlog_begin('return-gl','return-gl',{why=reason})  -- a12-103 flash: before the first step of the return
  self:set_mode('restoring')
  -- a12-73 stand: GL's OpenVPN login never meets ours; 25.11 04:30: also from the RPC process; Nano a77 X1: before the blind return too (see py)
  if P.gl_ovpn_returns(b) then self:ovpn_down(true) end
  -- a12-98 G-01: a return found by the boot waits for netifd first (see py restore)
  self:net_wait(reason)
  local names=self:gl_facts(true).names
  if type(names)~='table' or #names==0 then names=nil end
  local k=self:kernel(model)
  if k.observed==nil then return self:restore_blind(b,model,reason,interrupted) end  -- kernel unreadable (F1-X4)
  local pf=self:r('gl-path')  -- F80-1: the answer of the step «GL's way for the LAN is built»
  os.remove(pf)
  local keep=self:hold_keep(b,reason)  -- (14) owner 26.11: our kill switch stays after GL is back until GL's VPN is confirmed (see py)
  local plan
  if was=='enabling' and self:gl_untouched(b) then  -- a12-106 (stand -105 E1): nothing of GL was taken - nothing to give back (see py)
    self:say(C('OWN-ENABLE-CUT-UNTOUCHED'),{{'reason',reason},{'hold',keep~=nil},{'clients',#b.up>0 and table.concat(b.up,',') or '-'}})
    plan=P.gl_untouched_steps(b,k.observed,keep)
  else
    plan=P.gl_restore_steps(b,k.observed,interrupted,pf,keep,names)
  end
  local res=E.apply(self.ctx,plan,nil,nil,self:p('gl-journal.json'),'gl-restore',false,true)
  if res.phase~='COMMITTED' then return self:restore_failed(b,plan,res,reason,was) end
  self:restore_done(b,res,reason)
  local path=self:gl_path(plan,pf,res,reason)
  if keep~=nil then return self:hold_begin(b,reason,path) end
  self:dns_stop()  -- GL's own dnsmasq serves the LAN again (our redirect went with our nft table)
  self:ovpn_down()  -- stage Б: our OpenVPN processes go (GL's own client is back)
  self:set_mode('off')
  self:gl_backup_retire()  -- Codex 22.11 H5: the return to GL is complete, the copy is spent
  self:return_end(reason)  -- a12-98 G-04 / G-06
  if interrupted then self:lan_watch_start(b,'interrupted') end  -- a12-103 (see py)
  self:guard_lift('gl-restored')
  self:restore_tries_clear()
  for _,name in ipairs({'state.json','journal.json','heartbeat.json','watchdog.starts','egress.json','daemon.starts','rearm.json'}) do os.remove(self:r(name)) end
  self:walk_clear()  -- a12-95: the walk memory goes with the mode (see py)
  local f={{'reason',reason}}
  for _,x in ipairs(path) do f[#f+1]=x end
  local code=self:say(C('OWN-RESTORED'),f)
  self:gl_settle_start()  -- a12-100: the kernel items of the check, once GL settled (see py)
  return code
end

-- F80-1: what the step «GL's way for the LAN is built» answered -> the fields of VPN-OWN-058 (see py/ov_main._gl_path)
function App:gl_path(plan,pf,res,reason)
  local planned=false
  for _,s in ipairs(plan.steps) do
    for _,x in ipairs(s.argv or {}) do if string.find(x,pf,1,true) then planned=true end end
  end
  if not planned then return {} end
  local f=io.open(pf,'rb')
  local text=f and f:read(400) or nil
  if f then f:close() end
  local a=P.gl_path_read(text)
  if a==nil then return {{'lan_path','unknown'}} end
  if #a.late>0 and res.gl_route=='clients' then
    self:say(C('OWN-GL-PARTIAL'),{{'reason',reason},{'late',table.concat(a.late,',')},{'up',nil},{'seconds',a.seconds}})
  end
  local out={{'lan_path',a.ready and 'ready' or 'late'},{'lan_path_s',a.seconds}}
  if a.miss~='' then out[#out+1]={'lan_path_miss',a.miss} end
  return out
end

-- Opus 22.11 OP-H1: bounded automatic returns (see py/ov_main): a return that rolls back to `on` (VPN-OWN-139) counts;
-- RESTORE_TRIES in a row pause the automatic returns for RESTORE_PAUSE s (uptime), VPN-OWN-144 once; the owner always tries
App.RESTORE_TRIES=3
App.RESTORE_PAUSE=1800

function App:restore_budget(reason)
  if reason=='owner' then return true end
  local st=E.read_json(self:r('restore-tries.json'))
  if type(st)~='table' then return true end
  local now=self.ctx:clock()
  if type(st.until_t)=='number' and now<st.until_t then
    if not st.said then
      st.said=true
      pcall(E.write_json,self:r('restore-tries.json'),st,false)
      self:say(C('OWN-RESTORE-GIVEN-UP'),{{'reason',reason},{'tries',st.tries},{'left_s',math.floor(st.until_t-now)}})
    end
    return false
  end
  return true
end

function App:restore_count(reason)
  if reason=='owner' then return end  -- the owner's button never starts or extends a pause
  local st=E.read_json(self:r('restore-tries.json'))
  local n=(type(st)=='table' and int_ok(st.n)) and st.n or 0
  n=n+1
  local new={n=n}
  if n>=App.RESTORE_TRIES then new={n=0,until_t=self.ctx:clock()+App.RESTORE_PAUSE,said=false,tries=n} end
  pcall(E.write_json,self:r('restore-tries.json'),new,false)
end

function App:restore_tries_clear() os.remove(self:r('restore-tries.json')) end

-- the return to GL passed the route wait: the 'default' proof with clients that were up at the copy = VPN-OWN-145
function App:restore_done(b,res,reason)
  if res.gl_route=='default' and #b.up>0 then
    self:say(C('OWN-RESTORE-NO-GL-VPN'),{{'reason',reason},{'clients',join(b.up,',')}})
  elseif res.gl_route=='partial' then  -- a12-72e FIX: GL carries, some of its clients are late (GL's failover goes on)
    local late,up,isl={},{},{}
    for _,i in ipairs(type(res.gl_late)=='table' and res.gl_late or {}) do
      if type(i)=='string' then late[#late+1]=i;isl[i]=true end
    end
    for _,i in ipairs(b.up) do if not isl[i] then up[#up+1]=i end end
    self:say(C('OWN-GL-PARTIAL'),{{'reason',reason},{'late',#late>0 and table.concat(late,',') or nil},
      {'up',#up>0 and table.concat(up,',') or nil},{'seconds',res.gl_seconds}})
  end
  if self.fw=='ipt' then self.ctx:run(P.IPT_REMOVE) end  -- Nano a72c p2 X2 (see py)
  self:gl_full_give(reason)  -- a12-84: GL's VPN family back exactly as recorded (after GL's own start)
  self:gl_check(b,reason,'return')  -- a12-72e / a12-98 G-04: the check «GL before == after» (report only: VPN-OWN-158)
  os.remove(self:r('gl-takeover.json'))
end

-- a12-98 G-04: the snapshot «GL before» and the check against it (see py BEFORE_FILE / gl_snap / gl_before_write / gl_check)
App.BEFORE_FILE='gl-before.json'
function App:gl_snap(up)
  if not self:gl_vpn_present() then return nil end
  local f=self:gl_facts(true,up)
  local rc,out=self.ctx:run({'sh','-s'},P.GL_SNAP_READ,nil,P.GL_SNAP_TIMEOUT)
  local snap=rc==0 and P.gl_snap_read(out,f.tables) or nil
  if snap==nil or type(f.netrules)~='table' then return nil end
  snap.netrules=f.netrules
  snap.tables=f.tables or {}
  if up then snap.up=f.up or {} end
  return snap
end
function App:gl_before_write()
  local snap=self:gl_snap(false)
  if snap==nil then os.remove(self:p(App.BEFORE_FILE)) else pcall(E.write_json,self:p(App.BEFORE_FILE),snap,true) end
end
-- a12-100 (stand -99): the kernel items GL builds by itself after its start are compared again once GL settled (see py gl_check)
App.SETTLE_FILE='gl-settle.json'
App.SETTLE_ITEMS={fwkernel=true,iprules=true,dnsmasq=true}
App.SETTLE_STEP=15
App.SETTLE_TRIES=6
function App:gl_check(b,reason,when,deep)
  local diff=P.gl_backup_ok(b) and P.gl_diff(b,self:gl_facts(true)) or {}
  local before=E.read_json(self:p(App.BEFORE_FILE))
  local late={}
  if type(before)=='table' then
    for _,i in ipairs(P.gl_snap_diff(before,self:gl_snap(deep==true),deep==true)) do
      if App.SETTLE_ITEMS[i] then late[#late+1]=i
      elseif not contains(diff,i) then diff[#diff+1]=i end
    end
  end
  if #diff>0 then self:say(C('OWN-GL-RESTORE-DIFF'),{{'items',table.concat(diff,',')},{'reason',reason},{'when',when}}) end
  self.settle=nil
  if #late>0 then self.settle={items=late,reason=reason,when=when,deep=deep==true,before=before} end
  local all={}
  for _,i in ipairs(diff) do all[#all+1]=i end
  for _,i in ipairs(late) do all[#all+1]=i end
  return all
end
-- a12-98 G-06: the family records a finished return left go aside (see py records_stale)
App.STALE_DIR='gl-neutral.stale'
function App:records_stale(when)
  local left=self:full_records()
  if #left==0 then return {} end
  local tops,seen={},{}
  for _,n in ipairs(left) do
    local t=string.match(n,'^[^/]+')
    if t and not seen[t] then seen[t]=true;tops[#tops+1]=t end
  end
  table.sort(tops)
  local argv={'sh','-c',P.RECORDS_STALE_SH,'sh',(self.root or '')..P.GL_FULL_DIR,self:p(App.STALE_DIR)}
  for _,t in ipairs(tops) do argv[#argv+1]=t end
  local rc,out=self.ctx:run(argv)
  local moved=P.records_moved(rc==0 and out or '')
  self:say(C('OWN-GL-RECORDS-STALE'),{{'when',when},{'records',table.concat(left,',')},{'moved',#moved>0 and table.concat(moved,',') or '-'}})
  return moved
end
function App:return_end(reason)  -- a12-98: the return is complete (see py _return_end)
  pcall(self.records_stale,self,'return')
  E.replace_durable(self:p(App.BEFORE_FILE),self:p('gl-before.prev.json'))  -- a12-103 flash: durably
end

-- Codex 22.11 H6: the return to GL failed. Up to the GL route wait our objects and carriers are untouched (the teardown
-- comes after it): from a running mode GL goes off again by its own settings and the mode is `on` again (VPN-OWN-139).
-- Otherwise (failure in our teardown, or GL could not be switched off) the mode stays `restoring`: the daemon keeps its
-- carriers, the watchdog / the next boot retries the return (controlled recovery, the kill switch stays).
function App:restore_failed(b,plan,res,reason,was)
  local wait_n
  for _,s in ipairs(plan.steps) do if s.kind=='wait' and s.wait=='gl-route' then wait_n=s.n end end
  -- a12-72e FIX: GL's hotplug comes back AFTER the wait - up to the last GL step our objects are untouched (see py)
  if wait_n~=nil then
    for _,s in ipairs(plan.steps) do if s.phase=='gl-restore' and s.n>wait_n then wait_n=s.n end end
  end
  if was=='on' and wait_n~=nil and type(res.failed)=='number' and res.failed<=wait_n then
    local back=E.apply(self.ctx,P.gl_off_steps(b,true),nil,nil,self:p('gl-journal.json'),'gl-off',false,true)
    if back.phase=='COMMITTED' then
      if P.gl_full(b) then self:gl_full_take('rollback') end  -- a12-84: the family goes off again
      self:set_mode('on')
      self:restore_count(reason)
      return self:say(C('OWN-RESTORE-ROLLED-BACK'),{{'reason',reason},{'failed',res.failed},{'code',res.code}})
    end
  end
  return self:say(res.code,{{'reason',reason},{'mode','restoring'}})
end

-- owner 26.11 (14): hold our block until GL's VPN is confirmed (read py/ov_main HOLD_FILE: the state, the checks, the owner's release)
App.HOLD_FILE='gl-hold.json'
App.HOLD_EVERY=10
function App:holding() return file_there(self:p(App.HOLD_FILE)) and self:mode()=='restoring' end  -- + the mode (see py holding)
function App:hold_stale()  -- a record beside another mode never turns a return into a mere check (see py)
  if file_there(self:p(App.HOLD_FILE)) and not self:holding() then
    E.remove_durable(self:p(App.HOLD_FILE));os.remove(self:r('gl-hold-last.json'));os.remove(self:r(App.RAISE_FILE))  -- a12-103 flash
  end
end
-- (14) the kill-switch-only state kept until GL's VPN is confirmed, or nil; a12-83 R82-03 (VPN-OWN-261) / R82-02 deny53 (see py hold_keep)
function App:gl_untouched(b)  -- a12-106: GL exactly as the copy recorded it (see py)
  return P.gl_untouched(b,self:gl_facts(true),self:gl_marks(),self:full_records())
end
function App:gl_marks()  -- the neutral takeover marks present (P.GL_UNTOUCHED_MARKS)
  local marks={}
  for _,m in ipairs(P.GL_UNTOUCHED_MARKS) do
    if exists_path(self.conf..'/'..m) or exists_path((self.root or '')..'/etc/homensai-ov/'..m) then marks[#marks+1]=m end
  end
  return marks
end
function App:gl_ro_taken(b)  -- a12-107 (critic 107 HIGH-1): the items of GL still taken by the module ({} = GL is whole) (see py)
  return P.gl_ro_taken(b,self:gl_facts(true),self:gl_marks(),self:full_records(),self:gl_vpn_present())
end
function App:hold_keep(b,reason)
  if self.settings.hold_gl~=true or self:model()==nil then return nil end
  local none=P.gl_hold_none(b,self:gl_facts(true).names)
  if none~=nil then
    self:say(C('OWN-GL-HOLD-NONE'),{{'reason',reason},{'why',none}})
    return nil
  end
  local keep=E.closed(self:want(self:model()))
  keep.deny53=true
  return keep
end
function App:hold_begin(b,reason,path)
  self:ovpn_down(true)  -- our OpenVPN processes are tunnels too: GL owns the tunnels now; force: the daemon's too (see py _hold_begin)
  local f=self:gl_facts(true)
  -- a12-83 (twin parity, found with R82-03): every GL client that exists (f.names) - f.auto has no key for a client without its autostart value (see py)
  local names=type(f.names)=='table' and f.names or {}
  local devs=P.gl_hold_devs(b,names)
  self:tlog_begin('hold','hold',{why=reason})  -- a12-103 flash: the held block is a transition of its own
  E.write_json(self:p(App.HOLD_FILE),{t=math.floor(self.ctx:wall()),reason=reason,devs=devs},true)
  local fl={{'reason',reason},{'devs',#devs>0 and table.concat(devs,',') or '-'}}
  for _,x in ipairs(path or {}) do fl[#fl+1]=x end
  self:say(C('OWN-GL-HOLD'),fl)
  return self:hold_check(reason)
end
function App:hold_check(by)
  self.hold_t=self.ctx:clock()
  if not self:holding() then return C('OWN-PLAN-NOOP') end  -- a12-98: the hold ended in another process meanwhile (see py)
  local h=E.read_json(self:p(App.HOLD_FILE))
  h=type(h)=='table' and h or {}
  if type(h.devs)=='table' and P.gl_hold_none({},h.devs)=='none' then return self:hold_finish(by,nil,'none') end  -- R82-03 (see py)
  local argv=P.gl_hold_cmd(h.devs,self.settings.probe_targets)
  local a=nil
  if argv~=nil then  -- Nano n82mode X3: its own deadline (see py)
    local rc,out=self.ctx:run(argv,nil,nil,P.gl_hold_budget(h.devs,self.settings.probe_targets))
    a=P.gl_hold_read(rc==0 and out or '')
  end
  if a~=nil and a.ready then return self:hold_finish(by,a.ready) end
  local miss=a~=nil and a.miss or (argv==nil and 'none' or 'unread')
  local last=E.read_json(self:r('gl-hold-last.json'))
  if type(last)~='table' or last.miss~=miss then  -- said when what is missing changes (see py)
    pcall(E.write_json,self:r('gl-hold-last.json'),{miss=miss,t=math.floor(self.ctx:wall())},false)
    self:say(C('OWN-GL-HOLD-WAIT'),{{'by',by},{'miss',miss~='' and miss or '-'}})
  end
  self:hold_raise(by,h,miss)
  return C('OWN-GL-HOLD')
end
-- a12-98 G-02: the module raises GL's VPN again while the hold waits (see py hold_raise); a12-101: never while a GL client makes progress
-- (stand -99, ov_plan.gl_raise_step decides)
App.HOLD_RAISE_EVERY=P.GL_RAISE_EVERY
App.RAISE_FILE='gl-hold-raise.json'
function App:hold_raise(by,h,miss)
  local devs={}
  for _,d in ipairs(type(h.devs)=='table' and h.devs or {}) do if type(d)=='string' and (I.wg_client(d) or I.ovpn_client(d)) then devs[#devs+1]=d end end
  if #devs==0 then return nil end
  local path,now=self:r(App.RAISE_FILE),self.ctx:clock()
  local st,due=P.gl_raise_step(E.read_json(path),devs,miss,now)
  due=due and self:net_ready()
  if due then st.n,st.at=st.n+1,now end
  local n=st.n
  if not pcall(E.write_json,path,st,false) then return nil end
  if not due then return nil end
  self:beat()
  local rc=self.ctx:run({'sh','-s'},P.gl_raise_text(devs),nil,P.GL_RAISE_TIMEOUT)
  self:beat()
  local waited=nil
  if type(h.t)=='number' and h.t>0 then waited=math.floor(self.ctx:wall()-h.t) end
  return self:say(C('OWN-GL-HOLD-RAISE'),{{'by',by},{'n',n},{'devs',table.concat(devs,',')},{'miss',(miss and miss~='') and miss or '-'},
    {'waited_s',waited},{'rc',rc}})
end
-- a12-98 G-01: netifd ready (see py net_ready / net_wait)
App.NET_WAIT=120
function App:net_ready()  -- netifd answers its dump; never the GL clients (-98 stand 17:40, see py)
  if not exists_path((self.root or '')..'/sbin/netifd') then return true end
  local rc,out=self.ctx:run({'ubus','-t','2','call','network.interface','dump'},nil,nil,5)
  if rc~=0 then return false end
  local names=P.net_dump_names(out)
  return (names~=nil and #names>0) or string.find(out or '','"interface"',1,true)~=nil
end
function App:net_wait(why)
  if self:net_ready() then return true end
  local t0,steps,ok=self.ctx:clock(),0,false
  while steps<App.NET_WAIT*2 and self.ctx:clock()-t0<App.NET_WAIT do
    self:beat()
    self.ctx:sleep(0.5)
    steps=steps+1
    if self:net_ready() then ok=true;break end
  end
  self:say(C('OWN-NET-WAIT'),{{'why',why},{'ready',ok},{'waited_s',math.floor(self.ctx:clock()-t0)}})
  return ok
end
function App:hold_finish(by,dev,why)
  self:remove_ours(self:model() or {channels={},tunnels={}})
  self:dns_stop()
  self.settle=nil  -- a12-100: the check of the return is superseded by this one
  local b=self:gl_backup_read()  -- a12-103: also the LAN clients of the watch after the hold (see py)
  local okc,ec=pcall(self.gl_check,self,b,by,'hold-end',dev~=nil)  -- a12-98 G-04: the check again (see py)
  if not okc then self:say(C('OWN-STATE-UNKNOWN'),{{'action','gl_check'},{'error',tostring(ec):sub(1,60)}}) end
  self:set_mode('off')
  self:gl_backup_retire()
  self:return_end(by)  -- a12-98 G-04 / G-06
  self:lan_watch_start(b,'hold-end')  -- a12-103: before the raise record goes (see py)
  E.remove_durable(self:p(App.HOLD_FILE));os.remove(self:r('gl-hold-last.json'));os.remove(self:r(App.RAISE_FILE))  -- a12-103 flash
  self:guard_lift('gl-restored')
  self:restore_tries_clear()
  for _,name in ipairs({'state.json','journal.json','heartbeat.json','watchdog.starts','egress.json','daemon.starts','rearm.json'}) do os.remove(self:r(name)) end
  self:walk_clear()  -- a12-95: the walk memory goes with the mode (see py)
  local res
  if dev then res=self:say(C('OWN-GL-HOLD-CONFIRMED'),{{'by',by},{'dev',dev}})
  elseif why then res=self:say(C('OWN-GL-HOLD-NONE'),{{'by',by},{'why',why}})  -- a12-83 R82-03 (see py)
  else res=self:say(C('OWN-GL-HOLD-RELEASED'),{{'by',by}}) end
  self:tlog_end('hold',res)  -- a12-103 flash
  local okf,ef=pcall(self.off_finish,self)  -- a94 B2: the held block is confirmed / released - a pending background off completes now
  if not okf then pcall(self.off_failed,self,ef) end  -- a96 B95-04 (see py)
  self:gl_settle_start()  -- a12-100: the kernel items of the hold-end check, once GL settled (see py)
  return res
end
-- a12-103 (stand -101 23:05, a power cut during the hold: the mode off at ~132 s, the LAN's GL client ovpnclient3 later - the PC got its
-- internet at 361 s): after the hold ends and after an interrupted return finishes at the boot, `gl-lan-watch <id>` watches the GL clients
-- of the LAN rules for at most gl_lan_watch s and gently raises a client still not up (see py lan_watch_start .. cmd_gl_lan_watch)
App.LAN_WATCH_FILE='gl-lan-watch.json'
function App:lan_watch_start(b,by)
  local secs=self.settings.gl_lan_watch or 0
  local devs=type(b)=='table' and P.gl_carriers(b) or {}
  if #devs==0 or not (secs>0) or self:mode()~='off' then return nil end
  local rst=E.read_json(self:r(App.RAISE_FILE))  -- the hold's raise record (its timers continue); nil after a plain return
  local wid=string.format('%d-%d-%d',math.floor(self.ctx:wall()),E.pid(),math.random(10000000,99999999))
  local now=self.ctx:clock()
  local argv={LUA_BIN,SCRIPT,'--conf',self.conf,'--ram',self.ram,'gl-lan-watch',wid}
  local rec={id=wid,devs=devs,t0=now,['until']=now+secs,by=by,rec=type(rst)=='table' and rst or json.null}
  if not pcall(E.write_json,self:r(App.LAN_WATCH_FILE),rec,false) then return nil end
  local root=self.root or ''
  if root~='' then
    if not pcall(E.write_json,root..'/spawned-lanwatch.json',argv,false) then return nil end
  else
    local q={}
    for i,x in ipairs(argv) do q[i]="'"..string.gsub(x,"'","'\\''").."'" end  -- (= shq, defined further down)
    local rc=os.execute(table.concat(q,' ')..' </dev/null >/dev/null 2>&1 &')
    if rc~=0 and rc~=true then return nil end
  end
  return wid
end
function App:lan_check(devs)
  local up,miss={},{}
  for _,d in ipairs(devs) do
    local argv=P.gl_hold_cmd({d},self.settings.probe_targets)
    if argv~=nil then
      local rc,out=self.ctx:run(argv,nil,nil,P.gl_hold_budget({d},self.settings.probe_targets))
      local a=P.gl_hold_read(rc==0 and out or '')
      if a~=nil and a.ready==d then up[#up+1]=d
      elseif a~=nil and a.miss~='' then miss[#miss+1]=a.miss end
    end
  end
  return up,table.concat(miss,',')
end
function App:lan_watch_drop(wid)
  local cur=E.read_json(self:r(App.LAN_WATCH_FILE))
  if type(cur)=='table' and cur.id==wid then os.remove(self:r(App.LAN_WATCH_FILE)) end
end
function App:lan_watch_round(wid)
  local path=self:r(App.LAN_WATCH_FILE)
  local st=E.read_json(path)
  if type(st)~='table' or st.id~=wid or type(st.devs)~='table' then return 'end' end  -- a newer watch owns the file
  if self:mode()~='off' then self:lan_watch_drop(wid);return 'end' end  -- enabled again: GL is switched off by design
  local now=self.ctx:clock()
  local devs={}
  for _,d in ipairs(st.devs) do if type(d)=='string' then devs[#devs+1]=d end end
  local up,miss=self:lan_check(devs)
  local isup={}
  for _,d in ipairs(up) do isup[d]=true end
  local left={}
  for _,d in ipairs(devs) do if not isup[d] then left[#left+1]=d end end
  local waited=type(st.t0)=='number' and math.floor(now-st.t0) or nil
  local rec=type(st.rec)=='table' and st.rec or nil
  if #left==0 or not (now<(tonumber(st['until']) or 0)) then
    self:lan_watch_drop(wid)
    local f={{'by',st.by},{'end',#left>0 and 'left' or 'up'},{'devs',table.concat(st.devs,',')},{'n',(rec and rec.n) or 0},{'waited_s',waited}}
    if #left>0 then f[#f+1]={'left',table.concat(left,',')};f[#f+1]={'miss',miss~='' and miss or '-'} end
    self:say(C('OWN-GL-LAN-RAISE'),f)
    return 'end'
  end
  local rst,due=P.gl_raise_step(rec,left,miss,now,P.GL_LAN_RAISE_FIRST,P.GL_LAN_RAISE_QUIET)  -- a12-106 (see py)
  local rc=nil
  if due and self:net_ready() and self:lock(5) then
    local ok,err=pcall(function()
      if self:mode()=='off' then
        rst.n,rst.at=rst.n+1,now
        rc=self.ctx:run({'sh','-s'},P.gl_raise_text(left,true),nil,P.GL_RAISE_TIMEOUT)
      end
    end)
    self:unlock()
    if not ok then error(err,0) end
  end
  local cur=E.read_json(path)
  if type(cur)~='table' or cur.id~=wid then return 'end' end
  cur.devs=left
  cur.rec=rst
  E.write_json(path,cur,false)
  if rc~=nil then
    self:say(C('OWN-GL-LAN-RAISE'),{{'by',st.by},{'n',rst.n},{'devs',table.concat(left,',')},{'miss',miss~='' and miss or '-'},{'waited_s',waited},{'rc',rc}})
  end
  return 'wait'
end
function App:cmd_gl_lan_watch(wid)
  if not wid then return C('OWN-PLAN-NOOP') end
  while self:lan_watch_round(wid)=='wait' do self.ctx:sleep(App.HOLD_EVERY) end
  return C('OWN-PLAN-NOOP')
end

function App:hold_view()
  if not self:holding() then return self:orphan_hold_view() end  -- a stale record is never shown as a held block (see py)
  local h=E.read_json(self:p(App.HOLD_FILE))
  if type(h)~='table' then return {since=json.null,reason=json.null,devs={},miss='unread'} end
  local last=E.read_json(self:r('gl-hold-last.json'))
  local devs={}
  for _,d in ipairs(type(h.devs)=='table' and h.devs or {}) do if type(d)=='string' then devs[#devs+1]=d end end
  return {since=h.t or json.null,reason=h.reason or json.null,devs=devs,miss=type(last)=='table' and last.miss or json.null}
end
function App:cmd_hold_release()
  if not self:holding() then
    if self:orphan_hold_view()~=nil then return self:orphan_release('owner') end  -- a12-98 G-03 (see py)
    return self:say(C('OWN-PLAN-NOOP'),{{'action','hold_release'},{'mode',self:mode()}})
  end
  return self:hold_finish('owner')
end
-- a12-98 G-03: the init's orphan block (see py ORPHAN_MARK)
App.ORPHAN_MARK='orphan-hold'
function App:orphan_hold_view()
  if self:mode()~='off' then return nil end  -- Nano ret98 X1: only with the mode off (see py)
  local f=io.open(E.ro_read_path(self:p(App.ORPHAN_MARK)),'rb')  -- a12-107 (critic M-3)
  if not f then return nil end
  local text=f:read(400) or ''
  f:close()
  local devs={}
  local d=string.match('\n'..text,'\ndevs=([a-z0-9 ]*)\n') or string.match('\n'..text,'\ndevs=([a-z0-9 ]*)$')
  for x in string.gmatch(d or '','%S+') do if I.wg_client(x) or I.ovpn_client(x) then devs[#devs+1]=x end end
  local t=string.match('\n'..text,'\nt=(%d+)\n') or string.match('\n'..text,'\nt=(%d+)$')
  return {since=(t and #t<=12) and tonumber(t) or json.null,reason='orphan',devs=devs,miss=json.null,orphan=true}
end
function App:orphan_release(by)
  E.remove_durable(self:p(App.ORPHAN_MARK))  -- a12-103 flash (see py)
  self:guard_lift('orphan-'..by)
  return self:say(C('OWN-GL-HOLD-RELEASED'),{{'by',by},{'orphan',true}})
end
function App:remove_ours(model)  -- every object of ours, blind (any may be gone already: errors ignored)
  -- a12-105 (Nano -104 HIGH): every rule with its full spec (P.rule_del) - a foreign rule at the same priority is never touched
  local cmds={{'nft','delete','table','inet',P.NFT_TABLE},{'nft','delete','table','inet',W.NFT_TABLE},P.IPT_REMOVE,P.suppress_rule_del()}  -- a72c B7: also the nat chains
  for _,c in ipairs(model.channels or {}) do
    cmds[#cmds+1]=P.channel_rule_del(c)
    cmds[#cmds+1]={'ip','route','flush','table',tostring(c.table)}
  end
  do  -- a12-107: the rules of the carried networks: those of the applied state and of the current plan (see py)
    local extra={}
    local c=self:committed()
    for _,r in ipairs(type(c)=='table' and type(c.rules)=='table' and c.rules or {}) do
      if type(r)=='table' and type(r.iif)=='string' and r.iif~=I.LAN and type(r.prio)=='number' then extra[#extra+1]=r end
    end
    local carry=self:net_plan().carry
    for _,x in ipairs(carry) do extra[#extra+1]={prio=I.SUPPRESS_PRIO,iif=x,table='main',suppress=0} end
    for _,ch in ipairs(model.channels or {}) do
      if ch.role=='pair' then for _,x in ipairs(carry) do extra[#extra+1]={prio=ch.prio,table=ch.table,iif=x} end end
    end
    for _,r in ipairs(extra) do
      local argv=P.rule_del(r)
      local k=table.concat(argv,' ')
      local dup=false
      for _,a in ipairs(cmds) do if table.concat(a,' ')==k then dup=true end end
      if not dup then cmds[#cmds+1]=argv end
    end
  end
  for _,t in ipairs(model.tunnels or {}) do cmds[#cmds+1]={'ip','link','del','dev',t.dev} end
  for _,argv in ipairs(cmds) do self.ctx:run(argv) end
end

function App:restore_blind(b,model,reason,interrupted)
  local plan=P.gl_restore_steps(b,{},interrupted)
  local res=E.apply(self.ctx,plan,nil,nil,self:p('gl-journal.json'),'gl-restore',false,true)
  if res.phase~='COMMITTED' then return self:say(res.code,{{'reason',reason},{'blind',true}}) end
  self:restore_done(b,res,reason)
  if self:hold_keep(b,reason)~=nil then  -- a13-153 (Astra 24.12, P0): the hold holds here too (see py)
    for _,t in ipairs(model.tunnels or {}) do self.ctx:run({'ip','link','del','dev',t.dev}) end
    self:killswitch_routes(model)
    self:killswitch_rearm(true)
    return self:hold_begin(b,reason,{{'blind',true}})
  end
  self:remove_ours(model)  -- (the kernel is unreadable; no hold is wanted - the return as before)
  self:dns_stop()
  self:ovpn_down()  -- stage Б: our OpenVPN processes go
  self:set_mode('off')
  self:gl_backup_retire()
  self:return_end(reason)  -- a12-98 G-04 / G-06
  self:guard_lift('gl-restored')
  self:restore_tries_clear()
  for _,name in ipairs({'state.json','journal.json','heartbeat.json','watchdog.starts','egress.json','daemon.starts','rearm.json'}) do os.remove(self:r(name)) end
  self:walk_clear()  -- a12-95: the walk memory goes with the mode (see py)
  local code=self:say(C('OWN-RESTORED'),{{'reason',reason},{'blind',true}})
  self:gl_settle_start()  -- a12-100
  return code
end

-- stage Б part 4: the owner's setting command (RPC `ownvpn`) - see py/ov_main.cmd_mode
App.LANE_LIST_MAX=1048576  -- a12-72e Ф6: a lane target list read by the import (its content decides one lane, two protocols)
App.SERVICE_SRC='/usr/lib/homensai-ov/service/homensai-ov.init'
App.SERVICE_DST='/etc/init.d/homensai-ov'

local function shq(s) return "'"..string.gsub(s,"'","'\\''").."'" end

-- F80-3: the installed copy of the init script follows the package's file (see py/ov_main.service_refresh)
function App:service_refresh()
  local root=self.root or ''
  local src,dst=root..App.SERVICE_SRC,root..App.SERVICE_DST
  local function rd(p) local h=io.open(p,'rb');if not h then return nil end;local d=h:read('*a');h:close();return d end
  local data,old=rd(src),rd(dst)
  if data==nil or old==nil then return 'absent' end
  if data==old then return 'same' end
  if string.sub(data,1,24)~='#!/bin/sh /etc/rc.common' or not string.find(data,'stop_service()',1,true) or string.sub(data,-2)~='}\n' then return 'error' end
  if not pcall(E.write_bytes,dst,data,true,'755') then return 'error' end  -- a12-103 flash: synced before the rename (see py)
  return 'refreshed'
end

function App:service_set(on,nostop)
  local root=self.root or ''
  local src,dst=root..App.SERVICE_SRC,root..App.SERVICE_DST
  if on then
    local f=io.open(src,'rb')
    if not f then return 'absent' end
    local data=f:read('*a');f:close()
    os.execute('mkdir -p '..shq(string.match(dst,'^(.*)/[^/]*$')))
    if not pcall(E.write_bytes,dst,data,true,'755') then return 'error' end  -- a12-103 flash: synced before the rename (see py)
    if root=='' then self.ctx:run({dst,'enable'}) end
    return 'installed'
  end
  local f=io.open(dst,'rb')
  if not f then return 'absent' end
  f:close()
  if root=='' then
    if not nostop then self.ctx:run({dst,'stop'}) end  -- a13-137: the retiring daemon never stops itself (see py)
    self.ctx:run({dst,'disable'})
  end  -- Nano a72-5 X2: the watchdog instance goes with it (py twin)
  if not os.remove(dst) then return 'error' end
  return 'removed'
end

-- a12-111 rc4c W1: the enable of an ACCEPTED install first makes sure the boot service exists and is enabled, like `mode confirm`
-- (VPN-OWN-698); cannot be installed -> VPN-OWN-699 at once, nothing touched (see py service_ensure)
App.RC_D='/etc/rc.d'
function App:service_ensure(action)
  local root=self.root or ''
  local src,dst=root..App.SERVICE_SRC,root..App.SERVICE_DST
  if exists(dst) then
    if root=='' then
      local linked=false
      local h=io.popen('ls -1 '..shq(App.RC_D)..' 2>/dev/null')
      if h then
        for n in h:lines() do if string.sub(n,1,1)=='S' and string.sub(n,-11)=='homensai-ov' then linked=true end end
        h:close()
      end
      if not linked then
        self.ctx:run({dst,'enable'})  -- the copy is there, its autostart link is not
        self:say(C('OWN-SERVICE-REINSTALLED'),{{'service','enabled'},{'action',action}})
      end
    end
    return nil
  end
  if not exists(src) then return nil end  -- no package service file: nothing to ensure (see py)
  local svc=self:service_set(true)
  if svc~='installed' then return self:say(C('OWN-SERVICE-MISSING'),{{'service',svc},{'action',action}}) end
  local f={{'service',svc},{'action',action}}
  for _,x in ipairs(self:extras_set(true,true)) do f[#f+1]=x end  -- rc5 (critic B2 LOW-2): the GL page note in the background (see py)
  self:say(C('OWN-SERVICE-REINSTALLED'),f)
  return nil
end

-- part 5: the watchdog cron line and the NTP hotplug go with the service (confirm) and leave with it (off); see py
-- owner 23.11 (stage V part A): the watchdog is NOT a cron line any more (see py/ov_main.cron_set): GL runs its own crond on /tmp/gl_crontabs
App.CRON_FILE='/etc/crontabs/root'
App.CRON_MARK='# homensai-ov-watchdog'
App.NTP_SRC='/usr/lib/homensai-ov/service/homensai-ov-ntp.hotplug'
App.NTP_DST='/etc/hotplug.d/ntp/90-homensai-ov'

-- a12-108 fw: + the firmware-upgrade hook /lib/upgrade/homensai-ov.sh (see py upghook_set)
App.UPG_SRC='/usr/lib/homensai-ov/service/homensai-ov-upgrade.sh'
App.UPG_DST='/lib/upgrade/homensai-ov.sh'
-- a12-111 glui: + the note on GL's admin pages (see py glui_set)
App.GLUI_SH='/usr/lib/homensai-ov/service/homensai-ov-glui.sh'
App.GLUI_WORDS={installed=true,same=true,failed=true,removed=true,absent=true}
function App:extras_set(on,glui_bg)  -- rc5: glui_bg = the note synced in the background (see py extras_set)
  local w,n,u=self:cron_set(on),self:hotplug_set(on),self:upghook_set(on)  -- the order of py (the note last)
  local g
  if glui_bg then g=self:glui_bg() else g=self:glui_set(on) end
  return {{'watchdog',w},{'ntp',n},{'upgrade',u},{'glui',g}}
end
function App:glui_bg()  -- rc5 (critic B2 LOW-2): `timeout 60 ... sync` in the background, never waited for (see py glui_bg)
  local root=self.root or ''
  local f=io.open(root..App.GLUI_SH,'rb')
  if not f then return 'absent' end
  f:close()
  if root~='' then return 'skipped' end
  self.ctx:run({'sh','-c','timeout 60 /bin/sh '..App.GLUI_SH..' sync </dev/null >/dev/null 2>&1 &'},nil,nil,5)
  return 'bg'
end
function App:glui_set(on) return self:glui_run(on and 'apply' or 'remove') end
function App:glui_run(op)
  local root=self.root or ''
  local src=root..App.GLUI_SH
  local f=io.open(src,'rb')
  if not f then return 'absent' end
  f:close()
  if root~='' then return 'skipped' end
  local rc,out=self.ctx:run({'/bin/sh',src,op},nil,nil,60)
  local last=string.match(out or '','(%S+)%s*$')
  if rc==0 and last and App.GLUI_WORDS[last] then return last end
  return 'error'
end
function App:upghook_set(on)
  local root=self.root or ''
  local src,dst=root..App.UPG_SRC,root..App.UPG_DST
  if on then
    local f=io.open(src,'rb')
    if not f then return 'absent' end
    local data=f:read('*a');f:close()
    os.execute('mkdir -p '..shq(string.match(dst,'^(.*)/[^/]*$')))
    if not pcall(E.write_bytes,dst,data,true,'644') then return 'error' end
    return 'installed'
  end
  local f=io.open(dst,'rb')
  if not f then return 'absent' end
  f:close()
  if not os.remove(dst) then return 'error' end
  return 'removed'
end

function App:cron_set(on)
  local root=self.root or ''
  local path=root..App.CRON_FILE
  local f=io.open(path,'rb')
  if not f then return on and 'service' or 'absent' end
  local text=f:read('*a');f:close()
  local lines={}
  for l in string.gmatch(text,'([^\n]*)\n') do lines[#lines+1]=l end
  local tail=string.match(text,'([^\n]+)$')
  if tail then lines[#lines+1]=tail end
  local keep={}
  for _,l in ipairs(lines) do if not string.find(l,App.CRON_MARK,1,true) then keep[#keep+1]=l end end
  if #keep==#lines then return on and 'service' or 'absent' end
  if #keep>0 then
    if not pcall(E.write_bytes,path,table.concat(keep,'\n')..'\n',true,'600') then return 'error' end  -- a12-103 flash (see py)
  else
    if not os.remove(path) then return 'error' end
  end
  if root=='' then self.ctx:run({'/etc/init.d/cron','restart'}) end
  return 'removed'
end

function App:hotplug_set(on)
  local root=self.root or ''
  local src,dst=root..App.NTP_SRC,root..App.NTP_DST
  if on then
    local f=io.open(src,'rb')
    if not f then return 'absent' end
    local data=f:read('*a');f:close()
    os.execute('mkdir -p '..shq(string.match(dst,'^(.*)/[^/]*$')))
    if not pcall(E.write_bytes,dst,data,true,'644') then return 'error' end  -- a12-103 flash: synced before the rename (see py)
    return 'installed'
  end
  local f=io.open(dst,'rb')
  if not f then return 'absent' end
  f:close()
  if not os.remove(dst) then return 'error' end
  return 'removed'
end

-- part 5 (coordinator 22.11, two steps): the «enable» button's checks that answer at once -> code, start?
App.OP_TTL=900  -- Codex 22.11 H5: an enable reservation older than this (uptime s) is stale (its worker died)

-- runs under the module lock: Codex 22.11 H5 - ONE enable operation is reserved (<ram>/enable-op.json {id, t})
function App:enable_check()
  local refused=self:flash_ro_refused('enable','owner')  -- a12-107 (see py)
  if refused then return refused,false end
  local a=self:mode_allowed()
  if not a.ok then return self:say(a.code,{{'action','enable'}}),false end
  if self:holding() then return self:say(C('OWN-ENABLE-HOLD'),{{'mode',self:mode()},{'action','enable'}}),false end  -- a94 B4 (A-17)
  if self:mode()~='off' then return self:say(C('OWN-PLAN-NOOP'),{{'mode',self:mode()},{'action','enable'}}),false end
  local svc=self:service_ensure('enable')  -- a12-111 rc4c W1 (see py)
  if svc~=nil then return svc,false end
  local op=E.read_json(self:r('enable-op.json'))
  local now=self.ctx:clock()
  if type(op)=='table' and type(op.t)=='number' and now-op.t>=0 and now-op.t<App.OP_TTL then
    local en=E.read_json(self:r('enable.json'))
    local waiting=type(en)=='table' and en.code==C('OWN-ENABLE-WAITING')
    -- a12-86: waiting already - only while its worker checks in (Nano n86enable X2, see py); a stale mark = cleared, a new start;
    -- a12-89 Nano n89fable X1: the same for an enable whose worker is gone (see py enable_lost)
    local lost=nil
    if type(en)=='table' and (en.code==C('OWN-ENABLE-WAITING') or en.code==C('OWN-ENABLE-STARTED') or en.code==C('OWN-ENABLE-OVPN')) then lost=self:enable_lost(en,op) end  -- a12-102: + 374
    if lost==nil then
      if waiting then return C('OWN-ENABLE-WAITING'),false end
      return self:say(C('OWN-PLAN-NOOP'),{{'op','busy'},{'action','enable'}}),false
    end
    local la=lost[2]
    if la==json.null then la=nil end
    self:say(C('OWN-PLAN-NOOP'),{{'op',waiting and 'stale-wait' or 'stale-enable'},{'action','enable'},{'age',la}})
    os.remove(self:r('enable-op.json'))
  end
  local id=string.format('%d-%d-%d',E.pid(),os.time(),math.random(100000,999999))
  E.write_json(self:r('enable-op.json'),{id=id,t=now},false)
  self.op_id=id
  self:off_drop()  -- a94 B2: a new enable of the owner ends a pending background off (the consent stays)
  return nil,true
end

-- `start` in the background (see py/ov_main.spawn_start); under --root (tests) only <root>/spawned.json is written
-- a12-72e FIX Н4 (under the module lock): ONE background return to GL is reserved (see py restore_check) -> code, spawn?
function App:restore_check()
  if self:gl_backup_read()==nil and self:mode()=='off' then  -- A81-08: refused only when nothing of the module runs (see py)
    return self:say(C('OWN-GL-BACKUP-BAD'),{{'reason','owner'}}),false
  end
  local op=E.read_json(self:r('restore-op.json'))
  local now=self.ctx:clock()
  if type(op)=='table' and type(op.t)=='number' and now-op.t>=0 and now-op.t<App.OP_TTL then
    return self:say(C('OWN-PLAN-NOOP'),{{'op','busy'},{'action','restore'}}),false
  end
  self.op_id=string.format('%d-%d-%d',E.pid(),os.time(),math.random(100000,999999))
  E.write_json(self:r('restore-op.json'),{id=self.op_id,t=now},false)
  return C('OWN-RESTORE-STARTED'),true
end

-- a12-72e FIX Н4: `restore-bg <id>` in the background; the result -> <ram>/restore.json (status.restore)
function App:spawn_restore()
  local argv={LUA_BIN,SCRIPT,'--conf',self.conf,'--ram',self.ram,'restore-bg',self.op_id}
  E.write_json(self:r('restore.json'),{code=C('OWN-RESTORE-STARTED'),t=os.time()},false)
  local root=self.root or ''
  if root~='' then
    E.write_json(root..'/spawned.json',argv,false)
  else
    local q={}
    for i,x in ipairs(argv) do q[i]=shq(x) end
    local rc=os.execute(table.concat(q,' ')..' </dev/null >/dev/null 2>&1 &')
    if rc~=0 and rc~=true then
      os.remove(self:r('restore-op.json'))
      E.write_json(self:r('restore.json'),{code=C('OWN-STATE-UNKNOWN'),t=os.time()},false)
      return self:say(C('OWN-STATE-UNKNOWN'),{{'action','restore'},{'spawn','failed'}})
    end
  end
  return self:say(C('OWN-RESTORE-STARTED'),{{'action','restore'}})
end

-- a12-100: the second look at the kernel items of the check «GL before = after» in a process of its own (see py gl_settle_start /
-- cmd_gl_settle)
function App:gl_settle_start()
  local st=self.settle
  self.settle=nil
  if type(st)~='table' or type(st.items)~='table' or #st.items==0 or self:mode()~='off' then return nil end
  local sid=string.format('%d-%d-%d',math.floor(self.ctx:wall()),E.pid(),math.random(10000000,99999999))
  local argv={LUA_BIN,SCRIPT,'--conf',self.conf,'--ram',self.ram,'gl-settle',sid}
  local rec={id=sid,items=st.items,reason=st.reason,when=st.when,deep=st.deep==true,before=st.before}
  local ok=pcall(E.write_json,self:r(App.SETTLE_FILE),rec,false)
  local root=self.root or ''
  if ok and root~='' then
    ok=pcall(E.write_json,root..'/spawned-settle.json',argv,false)
  elseif ok then
    local q={}
    for i,x in ipairs(argv) do q[i]=shq(x) end
    local rc=os.execute(table.concat(q,' ')..' </dev/null >/dev/null 2>&1 &')
    ok=(rc==0 or rc==true)
  end
  if not ok then  -- no second look possible: what differs now is said now (see py)
    os.remove(self:r(App.SETTLE_FILE))
    return self:say(C('OWN-GL-RESTORE-DIFF'),{{'items',table.concat(st.items,',')},{'reason',st.reason},{'when',st.when},{'settle','failed'}})
  end
  return sid
end
function App:cmd_gl_settle(sid)
  local path=self:r(App.SETTLE_FILE)
  local st=E.read_json(path)
  if not sid or type(st)~='table' or st.id~=sid or type(st.before)~='table' then return C('OWN-PLAN-NOOP') end
  local items={}
  for _,i in ipairs(type(st.items)=='table' and st.items or {}) do if App.SETTLE_ITEMS[i] then items[#items+1]=i end end
  local before,deep,t0=st.before,st.deep==true,self.ctx:clock()
  for _=1,App.SETTLE_TRIES do
    if #items==0 then break end
    self.ctx:sleep(App.SETTLE_STEP)
    local cur=E.read_json(path)
    if type(cur)~='table' or cur.id~=sid then return C('OWN-PLAN-NOOP') end  -- a newer check owns the file
    if self:mode()~='off' then items={};break end  -- enabled again: GL is switched off by design
    local snap=self:gl_snap(deep)
    if snap~=nil then  -- unread: the last answer stands
      local now={}
      for _,i in ipairs(P.gl_snap_diff(before,snap,deep)) do if App.SETTLE_ITEMS[i] then now[#now+1]=i end end
      items=now
    end
  end
  local cur=E.read_json(path)
  if type(cur)=='table' and cur.id==sid then os.remove(path) end
  if #items==0 then return C('OWN-PLAN-NOOP') end
  return self:say(C('OWN-GL-RESTORE-DIFF'),{{'items',table.concat(items,',')},{'reason',st.reason},{'when',st.when},
    {'settled_s',math.floor(self.ctx:clock()-t0)}})
end

-- a12-72e FIX Н4: the background return (under the module lock, main): only the worker of the reservation runs
function App:cmd_restore_bg(id)
  local op=E.read_json(self:r('restore-op.json'))
  local mine=type(op)=='table' and op.id or nil
  if mine==nil or mine~=id then return self:say(C('OWN-PLAN-NOOP'),{{'op','stale'},{'action','restore'}}) end
  op.pid=E.pid()
  E.write_json(self:r('restore-op.json'),op,false)  -- a12-103: the return runs (restore_pending)
  local ok,code=pcall(function()
    if self:mode()=='off' then return self:say(C('OWN-PLAN-NOOP'),{{'mode','off'},{'action','restore'}}) end
    return self:restore('owner')
  end)
  os.remove(self:r('restore-op.json'))
  if not ok then  -- Nano fix72e2 p1 X1: the page must not wait for VPN-OWN-163 forever
    E.write_json(self:r('restore.json'),{code=C('OWN-STATE-UNKNOWN'),t=os.time()},false)
    error(code,0)
  end
  E.write_json(self:r('restore.json'),{code=code,t=os.time()},false)
  -- a94 B2: the return succeeded and the page's off was pending - the consent goes only now; a95 F94-01: a return that ended with the mode
  -- on (rolled back) drops the marker, the consent stays; F94-07: a failure here never leaves «the return runs» behind (see py)
  local ok2,e2=pcall(self.off_settle,self,code)
  if not ok2 then pcall(self.off_failed,self,e2) end
  return code
end

-- a12-103 (stand -101 22:14: VPN-OWN-163 and the mode «on» for 600 s): the daemon gives the lock away while a fresh reservation of a return
-- waits for its worker and runs the return itself when nobody stamped it within RESTORE_PICKUP s (see py restore_pending / restore_pickup)
App.RESTORE_PICKUP=30
function App:restore_pending()
  local op=E.read_json(self:r('restore-op.json'))
  if type(op)~='table' or type(op.t)~='number' then return nil end
  local age=self.ctx:clock()-op.t
  if not (age>=0 and age<App.OP_TTL) then return nil end
  if self:worker_alive(op.pid,'restore-bg') or age<App.RESTORE_PICKUP then return 'yield' end
  return 'pickup'
end
-- Nano fix103 X1: the daemon's branch under the lock; a return that raised never kills the daemon (see py daemon_pickup)
function App:daemon_pickup()
  if not self:lock(5) then return nil end
  local okp,res=pcall(function() return self:restore_pickup() end)
  self:unlock()
  if okp then return res end
  return self:say(C('OWN-STATE-UNKNOWN'),{{'action','restore_pickup'},{'error',(string.gsub(string.sub(tostring(res),1,60),'[^%w_.:-]','_'))}})
end
function App:restore_pickup()
  if self:restore_pending()~='pickup' then return nil end
  local op=E.read_json(self:r('restore-op.json'))
  self:say(C('OWN-RESTORE-STARTED'),{{'action','restore'},{'by','daemon'},{'why','worker-lost'},{'age_s',math.floor(self.ctx:clock()-op.t)}})
  return self:cmd_restore_bg(op.id)
end

function App:spawn_start()
  local argv={LUA_BIN,SCRIPT,'--conf',self.conf,'--ram',self.ram,'start',self.op_id}
  E.write_json(self:r('enable.json'),{code=C('OWN-ENABLE-STARTED'),t=os.time()},false)
  os.remove(self:r('restore.json'))  -- a12-72e FIX Н4: the result of an earlier return is not this session's
  local root=self.root or ''
  if root~='' then
    E.write_json(root..'/spawned.json',argv,false)
  else
    local q={}
    for i,x in ipairs(argv) do q[i]=shq(x) end
    local rc=os.execute(table.concat(q,' ')..' </dev/null >/dev/null 2>&1 &')
    if rc~=0 and rc~=true then
      os.remove(self:r('enable-op.json'))  -- Opus 22.11 OP-L4: the worker never started - no reservation for 900 s
      E.write_json(self:r('enable.json'),{code=C('OWN-STATE-UNKNOWN'),t=os.time()},false)
      return self:say(C('OWN-STATE-UNKNOWN'),{{'action','enable'},{'spawn','failed'}})
    end
  end
  return self:say(C('OWN-ENABLE-STARTED'),{{'action','enable'}})
end

-- the «enable» button's background command: import when there is no model yet, then enable (see py/ov_main.cmd_start)
-- Codex 22.11 H5: runs under the module lock; the worker re-checks its reservation id and the mode before any import
-- or GL copy; a stale worker (another id, no reservation, mode not off) changes nothing, not even enable.json
function App:cmd_start(id)
  local op=E.read_json(self:r('enable-op.json'))
  local mine=type(op)=='table' and op.id or nil
  if mine~=id then return self:say(C('OWN-PLAN-NOOP'),{{'op','stale'},{'action','start'}}) end
  if self:mode()~='off' then
    if mine then os.remove(self:r('enable-op.json')) end
    return self:say(C('OWN-PLAN-NOOP'),{{'mode',self:mode()},{'action','start'}})
  end
  if mine then  -- a12-89 Nano n89fable X1: the worker's pid in its reservation (see py)
    op.pid=E.pid()
    E.write_json(self:r('enable-op.json'),op,false)
  end
  local ok,code=pcall(function()
    local m0=self:model()
    if m0==nil then
      local c=self:cmd_import()
      if c~=C('OWN-PLAN-READY') then return c end
    elseif I.store_stale(m0) then  -- -73 indep (stage V -72e Н4): an older copy is refreshed from GL at this enable (see py)
      local c=self:cmd_import('upgrade')
      if c~=C('OWN-PLAN-READY') and c~=C('OWN-GL-EMPTY') then return c end
    end
    self.confirm_daemon=true  -- Codex 22.11 H4
    return self:enable_wait(self:cmd_enable(),id)
  end)
  local mine2=self:enable_op_drop(id) or id==nil  -- a12-86: only this worker's reservation (see py)
  if not ok then error(code,0) end
  if mine2 then E.write_json(self:r('enable.json'),{code=code,t=os.time()},false) end  -- a12-86: never over a later press
  return code
end

App.ENABLE_WAIT=S.val('enable_wait')  -- a12-86: s the owner's pressed «enable» waits for a busy gate (VPN-OWN-048) before VPN-OWN-311
App.ENABLE_WAIT_STEP=S.val('enable_wait_step')  -- s between two looks at the gate (the module lock is free in between)
App.ENABLE_BEAT_STALE=S.val('enable_wait_beat')  -- Nano n86enable X2: a waiting worker's mark older than this = the worker is gone

-- a12-86 (Nano n86enable X2): the waiting worker checks in ('beat' in its reservation), under the module lock only (see py)
function App:enable_beat(id)
  local op=E.read_json(self:r('enable-op.json'))
  if self.locked and type(op)=='table' and op.id~=nil and op.id==id then
    op.beat=self.ctx:clock()
    E.write_json(self:r('enable-op.json'),op,false)
  end
end

-- a12-89 (Fable F88-03): the waiting worker runs the enable itself - status.enable = VPN-OWN-135 again, the reservation time restarts
-- (under the module lock, this reservation only; see py enable_begin)
function App:enable_begin(id)
  local op=E.read_json(self:r('enable-op.json'))
  if not (self.locked and type(op)=='table' and op.id~=nil and op.id==id) then return end
  local now=self.ctx:clock()
  op.t=now;op.beat=now
  E.write_json(self:r('enable-op.json'),op,false)
  E.write_json(self:r('enable.json'),{code=C('OWN-ENABLE-STARTED'),t=os.time(),after='wait'},false)
end

App.ENABLE_START_GRACE=120  -- a12-89 Nano n89fable X1: s a reserved enable may run without a worker pid (see py)
App.ENABLE_DROP_GRACE=60  -- s between the worker's drop of its reservation and its final enable.json

-- a12-89 (Nano n89fable X1): the pid is a live `start` worker of the module (cmdline names ov_main and start; see py worker_alive)
function App:worker_alive(pid,word)  -- a12-103: word 'restore-bg' for the worker of a return (default 'start')
  if type(pid)~='number' or pid~=math.floor(pid) or pid<=0 or pid>=2^53 then return false end
  local f=io.open((self.root or '')..'/proc/'..string.format('%d',pid)..'/cmdline','rb')
  if not f then return false end
  local cmd=f:read(4096) or '';f:close()
  return string.find(cmd,'ov_main',1,true)~=nil and string.find(cmd,word or 'start',1,true)~=nil
end

-- a12-89 (Fable F88-03, Nano n89fable X1): is the press shown by en still served by a worker? -> nil | {why, age} (see py enable_lost)
function App:enable_lost(en,op)
  if type(en)~='table' then return nil end
  local now=self.ctx:clock()
  if en.code==C('OWN-ENABLE-WAITING') then
    local beat=type(op)=='table' and op.beat or nil
    local age=type(beat)=='number' and now-beat or nil
    if age~=nil and age>=0 and age<App.ENABLE_BEAT_STALE then return nil end
    if beat==nil and type(op)=='table' and op.pid~=nil and self:worker_alive(op.pid) then return nil end  -- a12-92 Nano n90c9 X3 (see py)
    return {'beat',(age~=nil and age>=0) and math.floor(age) or json.null}
  end
  if en.code~=C('OWN-ENABLE-STARTED') and en.code~=C('OWN-ENABLE-OVPN') then return nil end  -- a12-102: + the OpenVPN try (see py)
  if type(op)~='table' then
    if type(en.t)=='number' and self.ctx:wall()-en.t>=App.ENABLE_DROP_GRACE then return {'no-op',json.null} end
    return nil
  end
  local age=type(op.t)=='number' and now-op.t or nil
  if age~=nil and age>=0 then age=math.floor(age) else age=nil end
  if op.pid~=nil then
    if self:worker_alive(op.pid) then return nil end
    return {'dead',age or json.null}
  end
  if age~=nil and age>=App.ENABLE_START_GRACE then return {'no-worker',age} end
  return nil
end

-- a12-89 (Fable F88-03, Nano n89fable X1): status.enable as it is now - a «waiting» / «enabling» whose worker is gone = VPN-OWN-313
function App:enable_view(en)
  if type(en)~='table' then return nil end
  local lost=self:enable_lost(en,E.read_json(self:r('enable-op.json')))
  if lost==nil then return en end
  return {code=C('OWN-ENABLE-WAIT-LOST'),t=en.t,was=en.code,why=lost[1],age=lost[2]}
end

-- a12-86: removes <ram>/enable-op.json only while it is the reservation id -> true (it was this worker's)
function App:enable_op_drop(id)
  local op=E.read_json(self:r('enable-op.json'))
  if not (type(op)=='table' and op.id~=nil and op.id==id) then return false end
  os.remove(self:r('enable-op.json'))
  return true
end

-- a12-86 (stand -83 26.11 21:32): the owner's pressed «enable» waits while the gate refuses ONLY for an open operation
-- (VPN-OWN-048), then runs again; see py/ov_main.enable_wait. RAM only: a reboot ends the wait, the owner presses again
function App:enable_wait(code,id)
  if code~=C('OWN-GATE-BUSY') or id==nil then return code end  -- no reservation id = no press of the owner to keep
  local t0=self.ctx:clock()
  local tries=1
  self:say(C('OWN-ENABLE-WAITING'),{{'wait',App.ENABLE_WAIT},{'step',App.ENABLE_WAIT_STEP}})
  E.write_json(self:r('enable.json'),{code=C('OWN-ENABLE-WAITING'),t=os.time(),wait=App.ENABLE_WAIT},false)
  self:enable_beat(id)
  while true do
    self:unlock()
    self.ctx:sleep(App.ENABLE_WAIT_STEP)
    local waited=self.ctx:clock()-t0
    if self:lock(App.ENABLE_WAIT_STEP) then
      local op=E.read_json(self:r('enable-op.json'))
      if not (type(op)=='table' and op.id~=nil and op.id==id) then
        return C('OWN-ENABLE-CANCELLED')  -- enable_cancel said it and wrote status.enable
      end
      if self:mode()~='off' then return self:say(C('OWN-PLAN-NOOP'),{{'mode',self:mode()},{'action','start'}}) end
      self:enable_beat(id)
      tries=tries+1
      local g=self:gate()
      local only=type(g.reasons)=='table' and #g.reasons==1 and g.reasons[1]==C('OWN-GATE-BUSY')
      if g.ok or not only then
        self:enable_begin(id)
        local c=self:cmd_enable()  -- free (or another reason: its own final code); the gate is read again there
        if c~=C('OWN-GATE-BUSY') then return c end
        if self.locked then  -- busy again inside enable: waiting again (see py)
          E.write_json(self:r('enable.json'),{code=C('OWN-ENABLE-WAITING'),t=os.time(),wait=App.ENABLE_WAIT},false)
          self:enable_beat(id)
        end
      end
    end
    if waited>=App.ENABLE_WAIT then
      return self:say(C('OWN-ENABLE-WAIT-EXPIRED'),{{'waited',math.floor(waited)},{'tries',tries}})
    end
  end
end

-- a12-86: the owner's «off» / «restore» (under the module lock) ends a pending enable of his own press (see py enable_cancel)
function App:enable_cancel(action)
  local op=E.read_json(self:r('enable-op.json'))
  if type(op)~='table' then return nil end
  local en=E.read_json(self:r('enable.json'))
  if not os.remove(self:r('enable-op.json')) then return nil end
  E.write_json(self:r('enable.json'),{code=C('OWN-ENABLE-CANCELLED'),t=os.time()},false)
  return self:say(C('OWN-ENABLE-CANCELLED'),{{'action',action},
    {'waiting',type(en)=='table' and en.code==C('OWN-ENABLE-WAITING')}})
end

function App:cmd_mode(sub,version)
  local path=self:p('settings.json')
  if sub=='confirm' then
    if type(version)~='string' or not string.match(version,'^%d+$') or tonumber(version)~=Mode.WARNING_VERSION then
      return self:say(C('OWN-CONSENT-MISSING'),{{'given',version},{'warning_version',Mode.WARNING_VERSION}})
    end
    local refused=self:owner_write_refused('confirm')  -- a12-107 (Nano integ107 X1)
    if refused then return refused end
    local raw=E.read_json(path)
    if self.settings_bad or (raw~=nil and type(raw)~='table') then
      return self:say(C('OWN-SETTINGS-UNREADABLE'),{{'file',path},{'write','refused'}})
    end
    local s=raw or {}
    s.full_control=true;s.full_control_consent=Mode.WARNING_VERSION
    E.write_json(path,s,true)
    local lost=self:owner_write_lost('confirm',function() return deep_eq(E.read_json(path),s) end)
    if lost then return lost end
    self.settings.full_control=true;self.settings.full_control_consent=Mode.WARNING_VERSION
    self:off_drop()  -- a94 B2: a new confirmation of the owner ends a pending background off (the consent stays)
    local f={{'warning_version',Mode.WARNING_VERSION},{'service',self:service_set(true)}}
    for _,x in ipairs(self:extras_set(true)) do f[#f+1]=x end
    return self:say(C('OWN-MODE-CONFIRMED'),f)
  end
  if sub=='off' then
    self:consent_clear()
    self:off_drop()  -- a94 B2: the consent is cleared now - nothing pending any more
    self:enable_cancel('off')  -- a12-86: a pending enable of the owner's press ends with the setting
    if self:mode()~='off' then
      local code=self:restore('setting-off')
      if code~=C('OWN-RESTORED') then return code end  -- GL is not back yet: the service stays
    end
    local f={{'service',self:service_set(false)}}
    for _,x in ipairs(self:extras_set(false)) do f[#f+1]=x end
    return self:say(C('OWN-MODE-OFF-SAVED'),f)
  end
  return self:say(C('OWN-CONSENT-MISSING'),{{'given',sub},{'usage','mode confirm <version> | mode off'}})
end

-- a94 B2 (UI review A-01 / B-02): the page's «off» with the mode not off returns control to GL IN THE BACKGROUND; the consent goes only after
-- the return succeeded (see py: _consent_clear / off_background / off_finish / off_finish_rpc)
function App:consent_clear()
  local path=self:p('settings.json')
  local raw=E.read_json(path)
  if raw~=nil and type(raw)~='table' then os.rename(path,path..'.bad');raw=nil end
  local s=raw or {}
  s.full_control=false;s.full_control_consent=0
  E.write_json(path,s,true)
  self.settings.full_control=false;self.settings.full_control_consent=0
end
App.OFF_PENDING='off-pending.json'
function App:off_pending() return file_there(self:p(App.OFF_PENDING)) end
App.OFF_RESULT='off-result.json'  -- a95 F94-01: <ram>/off-result.json {code, cause, why, mode, t} (see py off_settle)
function App:off_drop() E.remove_durable(self:p(App.OFF_PENDING));os.remove(self:r(App.OFF_RESULT)) end  -- a12-103 flash: durably  -- a95: the shown outcome goes too
function App:off_return_running()
  local op=E.read_json(self:r('restore-op.json'))
  local now=self.ctx:clock()
  return type(op)=='table' and type(op.t)=='number' and now-op.t>=0 and now-op.t<App.OP_TTL
end
-- a95 F94-01 (Fable review -94; under the module lock): the marker of a pending off is resolved by the real state (see py off_settle)
function App:off_settle(cause,why0)
  if not self:off_pending() then return nil end
  local mode=self:mode()
  if mode=='off' then return self:off_finish() end
  if mode~='on' or self:off_return_running() then return nil end
  if cause==nil then
    local rs=E.read_json(self:r('restore.json'))
    cause=(type(rs)=='table' and type(rs.code)=='string') and rs.code or nil
  end
  local why=why0 or ((cause==C('OWN-RESTORE-ROLLED-BACK')) and 'rolled-back' or 'lost')
  self:off_drop()
  local code=self:say(C('OWN-OFF-NOT-DONE'),{{'cause',cause or '-'},{'why',why},{'mode',mode}})
  E.write_json(self:r(App.OFF_RESULT),{code=code,cause=cause or json.null,why=why,mode=mode,t=math.floor(self.ctx:wall())},false)
  return code
end
-- a96 B95-02 (see py off_boot): the marker left by a power cut / a restart: not resumed, the consent stays, VPN-OWN-329 why=boot at once
function App:off_boot()
  local ok,r=pcall(self.off_settle,self,nil,'boot')
  if not ok then pcall(self.off_failed,self,r);return nil end
  return r
end
function App:off_result()
  local x=E.read_json(self:r(App.OFF_RESULT))
  if type(x)=='table' and type(x.code)=='string' then return x end
  return json.null
end
-- a95 F94-07: finishing a pending off failed - said once per distinct error, never raised into a status read (see py _off_failed)
function App:off_failed(e)
  local err=string.sub(tostring(e),1,120)
  local last=E.read_json(self:r('off-fail.json'))
  if not (type(last)=='table' and last.err==err) then
    self:say(C('OWN-OFF-FINISH-FAILED'),{{'err',err}})
    pcall(E.write_json,self:r('off-fail.json'),{err=err,t=math.floor(self.ctx:wall())},false)
  end
end
function App:off_background()
  self:off_drop()  -- a95 F94-01: the outcome of an earlier off is not this one's
  E.write_json(self:p(App.OFF_PENDING),{t=math.floor(self.ctx:wall())},true)
  self:enable_cancel('off')
  local code,spawn=self:restore_check()
  self:say(C('OWN-OFF-PENDING'),{{'restore',spawn and 'started' or 'busy'}})
  return code,spawn
end
function App:off_finish()
  if not self:off_pending() or self:mode()~='off' then return nil end
  local st=E.read_json(self:p(App.OFF_PENDING))
  st=type(st)=='table' and st or {}
  if not st.consent_cleared then self:consent_clear() end
  if self.daemon then
    st.consent_cleared=true
    E.write_json(self:p(App.OFF_PENDING),st,true)
    return self:say(C('OWN-MODE-OFF-SAVED'),{{'service','pending'}})
  end
  local f={{'service',self:service_set(false)}}
  for _,x in ipairs(self:extras_set(false)) do f[#f+1]=x end
  self:off_drop()
  return self:say(C('OWN-MODE-OFF-SAVED'),f)
end
-- a13-137: the retiring daemon (the mode is off, the lock held) finishes a pending off like a page call did: the consent, the extras, the boot
-- service (disabled and removed WITHOUT `stop`: the retire takes the instance out of procd next) - see py off_finish_retire
function App:off_finish_retire()
  if not self:off_pending() or self:mode()~='off' then return nil end
  local st=E.read_json(self:p(App.OFF_PENDING))
  st=type(st)=='table' and st or {}
  if not st.consent_cleared then self:consent_clear() end
  local f={{'service',self:service_set(false,true)}}
  for _,x in ipairs(self:extras_set(false)) do f[#f+1]=x end
  self:off_drop()
  return self:say(C('OWN-MODE-OFF-SAVED'),f)
end
function App:off_finish_rpc()  -- a95 F94-01 / F94-07 (see py off_finish_rpc): settle, a failure is said, the status always answers
  if self.daemon or not self:off_pending() then return end
  local m=self:mode()
  if m~='off' and m~='on' then return end
  if not self:lock(0) then return end
  local ok,err=pcall(self.off_settle,self)
  self:unlock()
  if not ok then pcall(self.off_failed,self,err) end
end
-- a12-73 / a94 B3: the Lua RPC's own mark (the Python fallback reads it; see py lua_started)
function App:rpc_mark(action) pcall(E.write_json,self:r(App.RPC_MARK),{action=action,t=self.ctx:clock()},false) end

-- rpcd methods ownvpn / ownvpn_status (see py/ov_main.App.rpc) -> the JSON answer text
-- 23.11 (2): the page «Full VPN control» shows and SAVES (only that) the settings of the golden rule (see py cmd_setting)
App.PAGE_ONOFF={'warm','server_first'}
App.PAGE_NUM={'warm_every','warm_fresh','warm_best','first_total','fails_needed'}
for _,k in ipairs(BRIDGE_KEYS) do App.PAGE_NUM[#App.PAGE_NUM+1]=k end
for _,k in ipairs(ANALOG_KEYS) do App.PAGE_NUM[#App.PAGE_NUM+1]=k end  -- a12-110 (see py)
for _,k in ipairs(TEST_KEYS) do App.PAGE_NUM[#App.PAGE_NUM+1]=k end  -- a12-110 integ (see py)
for _,k in ipairs(PROV_KEYS) do App.PAGE_NUM[#App.PAGE_NUM+1]=k end  -- a12-111 (see py)
for _,k in ipairs(LOSS_KEYS) do App.PAGE_NUM[#App.PAGE_NUM+1]=k end  -- a12-112 loss (see py)
for _,k in ipairs(ONLINE_KEYS) do App.PAGE_NUM[#App.PAGE_NUM+1]=k end  -- a13-137 stage 5 (see py)
-- owner 23.11: those are the product's own Settings (Settings -> Detector); the page only SHOWS them. warm_best has no product analog
App.PAGE_SAVE={'warm_best','fails_needed'}  -- a12-82: + fails_needed (see py)
for _,k in ipairs(BRIDGE_KEYS) do App.PAGE_SAVE[#App.PAGE_SAVE+1]=k end  -- a12-82 (see py)
App.PAGE_SAVE[#App.PAGE_SAVE+1]='usb_logs'  -- a12-107 usb (see py)
App.PAGE_SAVE[#App.PAGE_SAVE+1]='usb_state'  -- a12-108 (e) (see py)
App.PAGE_SAVE[#App.PAGE_SAVE+1]='usb_warn_new'  -- 30.11 (a12-110) (see py)
App.PAGE_SAVE[#App.PAGE_SAVE+1]='news'  -- a12-110 news (see py)
App.PAGE_SAVE[#App.PAGE_SAVE+1]='news_channel'
App.PAGE_SAVE[#App.PAGE_SAVE+1]='gl_ui'  -- a12-111 glui (see py)
App.PAGE_SAVE[#App.PAGE_SAVE+1]='nord_keys'  -- a12-111 nordkeys (see py)
for _,k in ipairs({'glog','glog_flash','glog_flash_mb','glog_usb_mb','glog_flash_hours','glog_flash_hours_nostick','glog_usb_days','flash_rated_cycles'}) do App.PAGE_SAVE[#App.PAGE_SAVE+1]=k end  -- a12-111 glog (see py)
for _,k in ipairs(ANALOG_KEYS) do App.PAGE_SAVE[#App.PAGE_SAVE+1]=k end  -- a12-110 (see py)
for _,k in ipairs(TEST_KEYS) do App.PAGE_SAVE[#App.PAGE_SAVE+1]=k end  -- a12-110 integ (see py)
for _,k in ipairs(PROV_KEYS) do App.PAGE_SAVE[#App.PAGE_SAVE+1]=k end  -- a12-111 (see py)
for _,k in ipairs(LOSS_KEYS) do App.PAGE_SAVE[#App.PAGE_SAVE+1]=k end  -- a12-112 loss (see py)
for _,k in ipairs(ONLINE_KEYS) do App.PAGE_SAVE[#App.PAGE_SAVE+1]=k end  -- a13-137 stage 5 (see py)
local function in_list(l,x) for _,v in ipairs(l) do if v==x then return true end end return false end
-- a12-111 shadow: the two settings of the detector science shadow, their bounds, the page's save / reload lists (see py)
for k,v in pairs(SHD.SETTINGS) do SETTINGS[k]=v end
for k,v in pairs(SHD.MIN) do MIN_SETTING[k]=v end
for k,v in pairs(SHD.MAX) do MAX_SETTING[k]=v end
for _,k in ipairs(SHD.KEYS) do App.PAGE_SAVE[#App.PAGE_SAVE+1]=k;App.RELOAD_KEYS[#App.RELOAD_KEYS+1]=k end
-- a12-111 ovprobe: the two settings of the OpenVPN probe without a login (see py)
for k,v in pairs(OPD.SETTINGS) do SETTINGS[k]=v end
for k,v in pairs(OPD.MIN) do MIN_SETTING[k]=v end
for k,v in pairs(OPD.MAX) do MAX_SETTING[k]=v end
for _,k in ipairs(OPD.KEYS) do App.PAGE_SAVE[#App.PAGE_SAVE+1]=k;App.RELOAD_KEYS[#App.RELOAD_KEYS+1]=k end
-- a12-111 nordpool: the three settings of the provider auto-pool (see py)
for k,v in pairs(AP.SETTINGS) do SETTINGS[k]=v end
for k,v in pairs(AP.MIN) do MIN_SETTING[k]=v end
for k,v in pairs(AP.MAX) do MAX_SETTING[k]=v end
for _,k in ipairs(AP.KEYS) do App.PAGE_SAVE[#App.PAGE_SAVE+1]=k;App.RELOAD_KEYS[#App.RELOAD_KEYS+1]=k end
-- a13-161 council: the votes of the methods order the servers (1) or only learn (0) (see py)
for k,v in pairs(require('ov_councild').SETTINGS) do SETTINGS[k]=v end
for k,v in pairs(require('ov_councild').MAX) do MAX_SETTING[k]=v end
for _,k in ipairs(require('ov_councild').KEYS) do App.PAGE_SAVE[#App.PAGE_SAVE+1]=k;App.RELOAD_KEYS[#App.RELOAD_KEYS+1]=k end
-- a12-111 rc4: the DNS watchdog switch (see py)
for k,v in pairs(DW.SETTINGS) do SETTINGS[k]=v end
for k,v in pairs(DW.MIN) do MIN_SETTING[k]=v end
for k,v in pairs(DW.MAX) do MAX_SETTING[k]=v end
for _,k in ipairs(DW.KEYS) do App.PAGE_SAVE[#App.PAGE_SAVE+1]=k;App.RELOAD_KEYS[#App.RELOAD_KEYS+1]=k end
function App:cmd_setting(action,version)
  local kind,name=string.match(action,'^(%a+):(.*)$')
  local val=(type(version)=='string' and string.match(version,'^%d+$')) and tonumber(version) or nil
  local fields={{'setting',action},{'value',val}}
  self.note=nil  -- a94 B6: the extra code of this save (VPN-OWN-326), the rpc answers it as 'note'
  if val==nil then return self:say(C('OWN-SETTING-REFUSED'),fields) end
  local refused=self:owner_write_refused('setting')  -- a12-107 (Nano integ107 X1): nothing saved (see py)
  if refused then return refused end
  local new
  if kind=='set' and in_list(App.PAGE_SAVE,name) and setting_ok(name,SETTINGS[name],val) then new=val
  elseif kind=='set' and name=='hold_gl' and (val==0 or val==1) then new=(val==1)  -- owner 26.11 (14)
  elseif kind=='set' and require('ov_ovpn').PAGE[name]~=nil then  -- a12-82: the account's OpenVPN login values (see py)
    local raw0=E.read_json(self:p('settings.json'))
    new=require('ov_ovpn').page_set(type(raw0)=='table' and type(raw0.ovpn)=='table' and raw0.ovpn or {},name,val) and val or nil
  elseif kind=='set' and name=='bridge' and (val==0 or val==1) then new=(val==1) and 'on' or 'off'  -- owner 25.11 (see py)
  elseif kind=='set' and name=='test' and (val==0 or val==1) then new=(val==1) and 'on' or 'off'  -- a12-110 integ (see py)
  elseif kind=='stop' and (val==0 or val==1) and name=='master' then new=(val==1) and 'on' or 'off'  -- a12-83 «Остановки» (see py)
  elseif kind=='stop' and (val==0 or val==1) and S.rule(name)~=nil and S.rule(name).switchable and not S.rule(name).safety then new=(val==1)
  elseif kind=='net' and (val==0 or val==1 or val==2) and name~=I.LAN then  -- a12-107: a detected LAN-side network (see py)
    for _,n in ipairs(self:net_plan().nets) do if n.dev==name then new=({'vpn','direct','block'})[val+1] end end
  elseif kind=='lane' and (val==0 or val==1) and string.match(name or '','^[A-Za-z0-9_.-]+$') and #(name or '')<=31 then
    local found=false
    for _,c in ipairs((self:model() or {}).channels or {}) do
      if c.role=='lane' and type(c.targets)=='table' and c.targets.set==name then found=true end
    end
    if found then new=(val==1) end
  end
  if new==nil then return self:say(C('OWN-SETTING-REFUSED'),fields) end
  local raw=E.read_json(self:p('settings.json'))
  if self.settings_bad or (raw~=nil and type(raw)~='table') then
    return self:say(C('OWN-SETTINGS-UNREADABLE'),{{'file',self:p('settings.json')},{'write','refused'}})
  end
  local s={}
  for k,v in pairs(raw or {}) do s[k]=v end
  if kind=='set' and require('ov_ovpn').PAGE[name]~=nil then
    s.ovpn=require('ov_ovpn').page_set(type(s.ovpn)=='table' and s.ovpn or {},name,val)  -- the file's own ovpn keys kept (see py)
  elseif kind=='lane' then
    local lanes={}
    for k,v in pairs(type(s.lanes)=='table' and s.lanes or {}) do lanes[k]=v end
    local x={}
    for k,v in pairs(type(lanes[name])=='table' and lanes[name] or {}) do x[k]=v end
    x.other_protocol=new
    lanes[name]=x
    s.lanes=lanes
  elseif kind=='net' then  -- a12-107: net_mode {device: mode}; the device leaves direct_ifaces (see py)
    local nm={}
    for k,v in pairs(type(s.net_mode)=='table' and s.net_mode or {}) do nm[k]=v end
    nm[name]=new
    s.net_mode=nm
    if type(s.direct_ifaces)=='table' and in_list(s.direct_ifaces,name) then
      local l={}
      for _,x in ipairs(s.direct_ifaces) do if x~=name then l[#l+1]=x end end
      s.direct_ifaces=l
    end
  elseif kind=='stop' then  -- a12-83 (see py)
    local st=S.conf(s)
    if name=='master' then st.master=new else st.rules[name]=new end
    s.stops=st
  else s[name]=new end
  if type(s.net_mode)=='table' and next(s.net_mode)==nil then s.net_mode=nil end  -- critic 107 LOW: never an empty table that a json
  -- library could write as [] (the py twin would ignore it); absent = the default {} in both twins
  E.write_json(self:p('settings.json'),s,true)
  local lost=self:owner_write_lost('setting',function() return deep_eq(E.read_json(self:p('settings.json')),s) end)
  if lost then return lost end
  -- E82-03: the running daemon re-reads the page's keys (settings_reload); a lane's other protocol waits for the next start (see py)
  -- Nano n83edge X2: 'now' only for a key the daemon re-reads (see py)
  local live=kind=='stop' or kind=='net' or (kind=='set' and (in_list(App.RELOAD_KEYS,name) or require('ov_ovpn').PAGE[name]~=nil))  -- a12-107: + net
  if live then E.write_json(self:r(App.RELOAD_FLAG),{t=self.ctx:clock()},false) end
  self.applies=(live and self:mode()=='on') and 'now' or 'next'
  local sf={{'setting',action},{'value',new},{'applies',self.applies=='now' and 'now' or 'at the next start of the mode'}}
  if kind=='set' and name=='gl_ui' then sf[#sf+1]={'glui',self:glui_run('sync')} end  -- a12-111 glui (see py)
  local res=self:say(C('OWN-SETTING-SAVED'),sf)
  if kind=='stop' and val==0 and (name=='master' or in_list(S.ACCOUNT_GUARDS,name)) then  -- a94 B6 (see py)
    self.note=self:say(C('OWN-ACCOUNT-GUARD-OFF'),{{'rule',name}})
  end
  return res
end

-- a12-81 (owner 25.11): the page «Servers and lines» (see py own_busy .. cmd_edit; private/ownvpn/ui-servers-mockup/API-CONTRACT.ru.md)
function App:own_busy(model)
  local ov=E.read_json(self:r('ovpn.json'))
  local out={}
  for _,e in ipairs(I.ov_entries(I.upgrade(model))) do
    local o=type(ov)=='table' and type(ov[e.id])=='table' and ov[e.id] or {}
    for _,k in ipairs({'now','next'}) do
      local h=o[k]
      if type(h)=='table' and #h==3 then
        for _,s in ipairs(I.ov_hosts(e)) do
          if s.host==h[1] and s.port==h[2] and s.proto==h[3] then out[e.id]=out[e.id] or {};local l=out[e.id];l[#l+1]=s.id end
        end
      end
    end
  end
  return out
end
function App:own_ctx(model)
  local stable,foreign={},{}
  for n,x in pairs(self:lanes_cfg(model)) do
    if x.character=='stable' then stable[#stable+1]=n end
    foreign[n]=x.other_country
  end
  table.sort(stable)
  return {mode=self:mode(),busy=self:own_busy(model),stable=stable,foreign=foreign}
end
function App:servers_view()
  self:product_apply(true)
  local model=self:model()
  if model==nil then return {done=false,code=C('OWN-EDIT-REFUSED'),why='no_copy',rev=0,mode=self:mode()} end
  local ctl=E.read_json(self:r('ctl.json'))
  local now=self.ctx:clock()
  local cfg=self:ctl_cfg()
  local st=Ctl.prune(type(ctl)=='table' and ctl or {},now,cfg)
  if st.rank==nil then local rk=E.read_json(self:p('rank.json'));if type(rk)=='table' then st.rank=rk end end
  local login={}
  local ovca={}  -- a12-111: the CA of each OpenVPN profile (the provider detection; never in the answer)
  for k,v in pairs(type(self.ctx.secrets)=='table' and self.ctx.secrets or {}) do
    if string.sub(k,1,5)=='ovpn:' and type(v)=='table' and type(v.user)=='string' and v.user~='' then login[#login+1]=string.sub(k,6) end
    if string.sub(k,1,5)=='ovpn:' and type(v)=='table' then ovca[string.sub(k,6)]=v.ca end
  end
  local v=Srv.view(model,{mode=self:mode(),now=now,ctl=st,cfg=cfg,ovpn=E.read_json(self:r('ovpn.json')),lanes=self:lanes_cfg(model),
    ping=self:ping_read(now),login=login,ovpn_cfg=self.settings.ovpn,ovpn_ca=ovca,
    prov=type(ctl)=='table' and ctl.prov or nil,prov_cfg=self.settings,ovpn_acct=self:ovpn_acct_ids(),ovpn_need=E.read_json(self:r('ovpn-need.json')),
    loss=LD.read(self),loss_bad=self.settings.loss_bad,loss_stale=LS.stale_s(LS.every(self.settings.loss_every))})  -- a12-112 loss: the page's loss / rtt (see py)  -- a12-111 onesession: n of m sessions (see py)  -- a12-111 item 31: the reserve provider block (see py)  -- a12-111: the account's pace as the executor uses it
  ST.overlay(v,self:_state_rpc({}))  -- a13-152 «единое ядро»: what WORKS comes from the one served state (see py)
  v.done=true
  return v
end
App.PING_EVERY=5
function App:ping_read(now)
  local d=E.read_json(self:r('ping.json'))
  local out={}
  for k,v in pairs(type(d)=='table' and d or {}) do
    if type(v)=='table' and #v==2 and type(v[1])=='number' and type(v[2])=='number' and now-v[2]>=0 then out[k]=v end
  end
  return out
end
function App:ping_note(model,probes,st,now)  -- a12-81: the last really measured ping per WireGuard server (see py)
  if self.ping==nil then self.ping=self:ping_read(now);self.ping_t=nil end
  for tid,p in pairs(probes) do
    local t=by_id(model.tunnels,tid)
    if t~=nil and st.pending[tid]==nil and p.ok==true and p.passive~=true and type(p.rtt)=='number' then
      self.ping[t.active]={math.floor(p.rtt*10+0.5)/10,math.floor(now*10+0.5)/10}
    end
  end
  if next(self.ping)~=nil and (self.ping_t==nil or now-self.ping_t>=App.PING_EVERY or now<self.ping_t) then
    local keep={}
    for _,s in ipairs(model.servers or {}) do if self.ping[s.id]~=nil then keep[s.id]=self.ping[s.id] end end
    self.ping=keep;self.ping_t=now
    pcall(E.write_json,self:r('ping.json'),keep,false)
  end
end
App.UPLOAD='/tmp/homensai-ov-upload'  -- the ONE file LuCI's cgi-upload may write for this page
App.STASH_KEEP=4
function App:stash_del(token)
  if type(token)=='string' and #token==32 and string.find(token,'^[0-9a-f]+$') then os.remove(self:r('upload-'..token..'.json')) end
end
function App:stash_list()
  local out,now={},self.ctx:clock()
  local p=io.popen('ls -1 '..App.qsh(self.ram)..' 2>/dev/null')
  local names=p and p:read('*a') or ''
  if p then p:close() end
  for n in string.gmatch(names,'[^\n]+') do
    local token=string.match(n,'^upload%-([0-9a-f]+)%.json$')
    if token and #token==32 then
      local d=E.read_json(self:r(n))
      local t=type(d)=='table' and d.t or nil
      if type(t)~='number' or now-t<0 or now-t>=Srv.TOKEN_TTL then self:stash_del(token)
      else out[#out+1]={token,t} end
    end
  end
  table.sort(out,function(a,b) if a[2]~=b[2] then return a[2]<b[2] end return a[1]<b[1] end)
  return out
end
function App:stash_read()
  local out={}
  for _,x in ipairs(self:stash_list()) do
    local d=E.read_json(self:r('upload-'..x[1]..'.json'))
    if type(d)=='table' then out[x[1]]={items=d.items,names=d.names} end
  end
  return out
end
function App:stash_drop(ops)
  for _,op in ipairs(ops) do
    local f=type(op)=='table' and op.from or nil
    if type(f)=='table' then self:stash_del(f.token) end
  end
end
-- `ls -lnd <file>` + `ls -lnd <dir>` output (GNU and BusyBox: columns padded with spaces) -> true when <file> is a regular file with
-- exactly one link and the owner (numeric uid) of <dir>, a directory (review 26.11: fixture lines of the target router in test_ov_srv)
function App.upload_ls_ok(out)
  local mode,links,uid,dmode,duid=string.match(type(out)=='string' and out or '','^(%S+)%s+(%d+)%s+(%d+)[^\n]*\n(%S+)%s+%d+%s+(%d+)')
  return mode~=nil and string.sub(mode,1,1)=='-' and links=='1' and string.sub(dmode,1,1)=='d' and uid==duid
end
function App:upload_take()
  -- review 26.11 (see py): the name in /tmp is never trusted - moved first into the own RAM directory (0700, a rename moves a link itself),
  -- then read only as a regular file of the RAM directory's owner with one link (no other process can swap it there); erased at once
  local src,dst=(self.root or '')..App.UPLOAD,self:r('upload.in')
  local q,qd=App.qsh(src),App.qsh(dst)
  if E.exit_code(os.execute('[ -f '..q..' ] && [ ! -h '..q..' ]'))~=0 then os.remove(src);return nil end
  if not os.rename(src,dst) then return nil end
  local p=io.popen('{ [ -f '..qd..' ] && [ ! -h '..qd..' ] && ls -lnd '..qd..' && ls -lnd '..App.qsh(self.ram)..'; } 2>/dev/null')
  local out=p and p:read('*a') or ''
  if p then p:close() end
  local data
  if App.upload_ls_ok(out) then
    local f=io.open(dst,'rb')
    if f then data=f:read(Srv.UPLOAD_MAX+1) or '';f:close() end
  end
  os.remove(dst)
  return data
end
function App:cmd_parse(req)
  local function no(why) return {done=false,code=self:say(C('OWN-UPLOAD-BAD'),{{'why',why}}),why=why,items={}} end
  local name,data=req.name,req.text
  if not Up.name_safe(name) then return no('type') end
  if type(data)=='string' and data~='' then
    if #data>Srv.TEXT_MAX then return no('size') end
  else
    data=self:upload_take()
    if data==nil then return no('missing') end
    if #data>Srv.UPLOAD_MAX then return no('size') end
  end
  if #data==0 then return no('empty') end
  local model=self:model()
  if model==nil then return no('no_copy') end
  local kind=Up.kind(name,data)
  if kind==nil then return no('type') end
  local files,why
  if kind=='zip' then
    files,why=Up.unzip(data)
    if files==nil then return no(why) end
  else files={{name,#data<=Up.MAX_FILE and data}} end
  if #files==0 then return no('empty') end
  local fn=E.resolver(self.ctx,S.val('gl_sync_resolve'))
  local stash,rows,names=Up.items(files,model,self.ctx.secrets,fn)
  local rnd=io.open('/dev/urandom','rb')
  local raw=rnd and rnd:read(16) or nil
  if rnd then rnd:close() end
  if raw==nil or #raw~=16 then return no('write') end
  local token=string.gsub(raw,'.',function(c) return string.format('%02x',string.byte(c)) end)
  if #token~=32 then  -- a '\n' byte is no '.' match of gsub in every Lua build
    token=''
    for i=1,16 do token=token..string.format('%02x',string.byte(raw,i)) end
  end
  local l=self:stash_list()
  for i=1,#l-(App.STASH_KEEP-1) do self:stash_del(l[i][1]) end
  local path=self:r('upload-'..token..'.json')
  E.write_json(path,{t=self.ctx:clock(),items=next(stash)~=nil and stash or nil,names=names},false)
  os.execute('chmod 600 '..App.qsh(path))
  local n=0
  for _ in pairs(stash) do n=n+1 end
  local code=self:say(C('OWN-UPLOAD-READY'),{{'files',#files},{'servers',n},{'rows',#rows}})
  return {done=true,code=code,token=token,expires=Srv.TOKEN_TTL,items=rows}
end
-- a12-111 (after the copy of an edit is written): the removed account's keys leave secrets.prev.json, the site lists of removed lanes
-- the owner created leave the flash (see py edit_after) -> 'clean' | 'none' | 'failed'
function App:edit_after(r)
  local forget,state={},'none'
  for _,k in ipairs(type(r.forget)=='table' and r.forget or {}) do if type(k)=='string' then forget[#forget+1]=k end end
  if #forget>0 and self.forget_state~=nil then state,forget=self.forget_state,{} end  -- security review 111 L-6: store_write did it
  if #forget>0 then
    local path=self:p('secrets.prev.json')
    local old=E.read_json(path)
    local hit=false
    if type(old)=='table' then for _,k in ipairs(forget) do if old[k]~=nil then hit=true;old[k]=nil end end end
    if hit then
      state=pcall(E.write_bytes,path,json.encode(old),true,'600') and 'clean' or 'failed'
    end
  end
  for _,st in ipairs(type(r.lists_gone)=='table' and r.lists_gone or {}) do
    if type(st)=='string' and #st<=31 and string.find(st,'^[A-Za-z0-9_]+$') then
      E.remove_durable(self:lane_own_path(st))
      E.remove_durable(self:lane_own_path(st)..'.prev')
    end
  end
  return state
end

function App:cmd_edit(req)
  local base,rid,ops=req.base,req.rid,req.ops
  local function no(why,rev,errors,key)
    local c=self:say(C(key or 'OWN-EDIT-REFUSED'),{{'why',why},{'errors',#(errors or {})}})
    return {done=false,code=c,why=why,rev=rev,errors=errors or {}}
  end
  if type(rid)~='string' or not Srv.rid_ok(rid) or not Srv.is_list(ops) or #ops<1 or #ops>Srv.OPS_MAX
    or type(base)~='number' or base~=math.floor(base) then return no('form',I.own_rev(self:model() or {})) end
  local refused=self:owner_write_refused('edit')  -- a12-107 (Nano integ107 X1): nothing changed (see py)
  if refused then return {done=false,code=refused,why='flash-ro',rev=I.own_rev(self:model() or {}),errors={}} end
  -- the names are resolved BEFORE the lock: a dead DNS never holds the daemon's tick
  local fn=E.resolver(self.ctx,S.val('gl_sync_resolve'))
  local resolved={}
  for _,n in ipairs(Srv.names_of(ops)) do resolved[n]=fn(n) end
  local stash=self:stash_read()
  for _,op in ipairs(ops) do  -- the names of a parsed file were resolved at its preview
    local f=type(op)=='table' and op.from or nil
    local st=type(f)=='table' and type(f.token)=='string' and stash[f.token] or nil
    if type(st)=='table' and type(st.names)=='table' then for k,v in pairs(st.names) do resolved[k]=v end end
  end
  if not self:lock(15) then return no('busy',I.own_rev(self:model() or {}),nil,'OWN-GATE-BUSY') end
  local ok,ans=pcall(function()
    local model=self:model()
    if model==nil then return no('no_copy',0) end
    local rev=I.own_rev(model)
    local last=I.own_of(model).last
    if type(last)=='table' and last.rid==rid then  -- the same «Save» again: done already (see py)
      local old=E.read_json(self:r('edit-last.json'))
      if type(old)=='table' and old.rid==rid and type(old.answer)=='table' then return old.answer end
      return {done=true,code=C('OWN-STORE-SAVED'),rev=rev,results={},leaving={},notes={}}
    end
    local mode=self:mode()
    if mode~='off' and mode~='on' then return no('mode',rev) end
    if base~=rev then return no('revision',rev) end
    self:secrets_reload()
    local ctx=self:own_ctx(model)
    ctx.resolved=resolved;ctx.stash=stash
    local r=Srv.edit(model,self.ctx.secrets,ops,ctx)
    if not r.ok then return no(r.why,rev,r.errors) end
    local m=r.model
    m.own.last={code=C('OWN-STORE-SAVED'),t=os.time(),rid=rid}
    local lists={}  -- a12-111: the site list of a lane the owner created (see py)
    for st,text in pairs(type(r.lists)=='table' and r.lists or {}) do lists[self:lane_own_path(st)]=text end
    if not pcall(self.store_write,self,m,r.secrets,lists,'edit',r.forget) then return no('write',rev) end  -- security review 111 L-6: + the removed keys
    local lost=self:owner_write_lost('edit',function() return I.own_rev(self:model() or {})==I.own_rev(m) end)
    if lost then return {done=false,code=lost,why='flash-ro',rev=I.own_rev(self:model() or {}),errors={}} end
    local prev=self:edit_after(r)
    local SAID={add=true,remove=true,enable=true,order=true,mode=true,pin=true,lane=true,lane_remove=true,account_remove=true,lane_create=true,provider=true,provider_reserve=true,sessions=true}  -- a12-111: + provider (ovpn import); + provider_reserve (item 31)
    for _,x in ipairs(r.results) do
      local o=ops[x.i+1]
      if SAID[o.op] then
        local f={{'op',o.op},{'id',x.id==nil and '-' or x.id}}
        if o.op=='enable' or o.op=='lane' or o.op=='provider_reserve' then f[#f+1]={'on',o.on} end
        if o.op=='account_remove' then f[#f+1]={'prev',prev} end
        self:say(x.code,f)
      end
    end
    for _,x in ipairs(r.notes) do  -- a12-111: a server that leaves its tunnel through a members change (see py)
      if x.code==C('OWN-EDIT-LEAVING') then self:say(x.code,{{'op','members'},{'id',x.server},{'tunnel',x.tunnel}}) end
    end
    self:say(C('OWN-STORE-SAVED'),{{'how','edit'},{'ops',#ops},{'rev',I.own_rev(m)},{'servers',#m.servers},
      {'leaving',#r.leaving>0 and table.concat(r.leaving,',') or '-'}})
    local a={done=true,code=C('OWN-STORE-SAVED'),rev=I.own_rev(m),results=r.results,leaving=r.leaving,notes=r.notes}
    pcall(E.write_json,self:r('edit-last.json'),{rid=rid,answer=a},false)
    self:stash_drop(ops)
    return a
  end)
  self:unlock()
  if not ok then error(ans,0) end
  return ans
end

function App:rpc(method,text)
  local lines={}
  local out=self.out
  self.out=function(l) lines[#lines+1]=l end
  local rid=nil
  local ok,res=pcall(function()
    if method=='ownvpn_state' then  -- a13-137: the ONE read of the page (see py)
      local good,req=pcall(json.decode,text or '')
      if not good or type(req)~='table' then req={} end
      return json.encode(self:state_rpc(req))
    end
    if method=='ownvpn' then  -- a13-137 O15: the request id of the one command entry (see py)
      local good,req=pcall(json.decode,text or '')
      rid=good and self:rid_of(req) or nil
      if rid then
        local seen=self:rid_seen(rid)
        if seen then
          rid=nil
          if type(seen.ans)=='string' then return seen.ans end
          return json.encode({done=false,code=C('OWN-GATE-BUSY'),why='rid',rid=good and req.rid or json.null,status=json.null})
        end
        if not self:rid_claim(rid) then  -- claimed before anything runs; a13-137 F9: never a second run (see py)
          local r0=rid
          rid=nil
          return json.encode({done=false,code=C('OWN-GATE-BUSY'),why='rid',rid=r0,status=json.null})
        end
      end
    end
    if method=='ownvpn' or method=='ownvpn_status' then self:off_finish_rpc() end  -- a94 B2 (see py)
    if method=='ownvpn_view' then  -- a94 B7 (B-11): the READ ACL serves ONLY the server list and one lane's address list (see py)
      local good,req=pcall(json.decode,text or '')
      if not good or type(req)~='table' then req={} end
      local action=type(req.action)=='string' and req.action or ''
      self.status_only=true  -- a95 F94-08: the read method writes nothing (see py)
      if action=='servers_get' then return json.encode(self:servers_view()) end
      if action=='journal_get' then req.until_=req['until'];return json.encode(self:journal_view(req)) end  -- a12-119 (see py)
      if action=='shadow_get' then return json.encode(SHD.get(self)) end  -- a12-111 shadow (see py)
      if action=='news_get' then return json.encode({done=true,code=json.null,why=json.null,news=self:news_view()}) end  -- a12-110 news (see py)
      local lget=string.match(action,'^lane_get:(.*)$')
      if lget then
        local view=self:lane_view(lget)
        if view==nil then return json.encode({done=false,code=C('OWN-LANE-LIST-REFUSED'),why='lane',lane=json.null}) end
        view.targets=nil
        return json.encode({done=true,code=json.null,why=json.null,lane=view})
      end
      return json.encode({done=false,code=C('OWN-VIEW-REFUSED'),why='action',status=json.null})  -- a95 F94-08: answered, not logged
    end
    if method=='ownvpn' then
      local good,req=true,{}
      if not string.match(text or '','^%s*$') then  -- only a JSON object is a request (cjson reads [1] as a table: see py)
        if string.match(text,'^%s*{') then good,req=pcall(json.decode,text) else good=false end
      end
      if not good or type(req)~='table' then  -- a95 B-10: a broken / cut request never answers with the status (see py)
        return json.encode({done=false,code=self:say(C('OWN-UNKNOWN-ACTION'),{{'action','-'},{'why','parse'}}),why='parse',status=json.null})
      end
      local action=type(req.action)=='string' and req.action or ''
      local v=req.version
      local version=(type(v)=='number' and v==math.floor(v) and v>=0) and string.format('%d',v) or ''
      local lget,lput=string.match(action,'^lane_get:(.*)$'),string.match(action,'^lane_put:(.*)$')
      if lget then  -- -81: the address list of one lane (read only, no lock)
        local view=self:lane_view(lget)
        if view==nil then return json.encode({done=false,code=C('OWN-LANE-LIST-REFUSED'),why='lane',lane=json.null}) end
        view.targets=nil
        return json.encode({done=true,code=json.null,why=json.null,lane=view})
      end
      local lgl=string.match(action,'^lane_gl:(.*)$')
      if lput or lgl then  -- -81: the owner's address list of one lane / back to GL's list
        local code,why,chk
        if not self:lock(15) then code,why=self:say(C('OWN-GATE-BUSY'),{{'lock','ownvpn'}}),'busy'
        else
          local ok2,a,b2,c2
          if lput then ok2,a,b2,c2=pcall(self.cmd_lane_put,self,lput,req.rev,req.list)
          else ok2,a,b2,c2=pcall(self.cmd_lane_gl,self,lgl,req.rev) end
          self:unlock()
          if not ok2 then error(a,0) end
          code,why,chk=a,b2,c2
        end
        local lv=self:lane_view(lput or lgl)
        if lv then lv.targets=nil end
        return json.encode({done=code==C('OWN-STORE-SAVED'),code=code,why=why or json.null,bad=chk and chk.bad or {},bad_n=chk and chk.bad_n or 0,
          dup=chk and chk.dup or 0,lane=lv or json.null})
      end
      if action=='usb_keygen' then  -- a12-108 the owner's recovery key (see py)
        local code,key=self:usb_keygen(req.text)
        return json.encode({done=code==C('OWN-USB-KEY'),code=code,key=key or json.null})
      end
      if action=='usb_recover_check' then  -- a12-108 (see py)
        local code,out=self:usb_recover_check()
        return json.encode({done=code==C('OWN-USB-RECOVER'),code=code,lines=out})
      end
      if action=='usb_stick' then  -- 30.11 (a12-110): text = accept | refuse | forget, name = the token (see py)
        local code=self:usb_stick_ask(req.text,req.name,req.token)  -- a12-111: token = the PIN (never logged)
        local okst=pcall(function() self:cmd_status() end)
        return '{"code":'..json.encode(code)..',"done":'..tostring(code==C('OWN-USB-STICK-SAVED'))..',"status":'..(okst and lines[#lines] or 'null')..'}'
      end
      if action=='usb_pin' or action=='usb_trust' or action=='usb_eject' then  -- a12-111 (ov_stick, see py)
        local r
        if action=='usb_pin' then r=SK.set_pin(self,req) elseif action=='usb_trust' then r=SK.set_mode(self,req.text,req.token)
        else r=SK.eject_ask(self,req.token) end
        local okst=pcall(function() self:cmd_status() end)
        return '{"code":'..json.encode(r.code or json.null)..',"done":'..tostring(r.done==true)..',"status":'..(okst and lines[#lines] or 'null')..'}'
      end
      if action=='usb_prepare' then  -- a12-108 «Подготовить флешку» (see py)
        local gate=SK.pin_gate(self,req.token,'page')  -- a12-111: the PIN when one is set (see py)
        if gate~=nil then
          local okst=pcall(function() self:cmd_status() end)
          return '{"code":'..json.encode(gate)..',"done":false,"status":'..(okst and lines[#lines] or 'null')..'}'
        end
        local code=self:usb_prepare_ask(req.name,req.text,req.size,req.disk)  -- critic 108 H-2 (see py)
        local okst=pcall(function() self:cmd_status() end)
        return '{"code":'..json.encode(code)..',"done":'..tostring(code==C('OWN-USB-PREPARE-STARTED'))..',"status":'..(okst and lines[#lines] or 'null')..'}'
      end
      if string.match(action,'^set:') or string.match(action,'^lane:') or string.match(action,'^stop:') or string.match(action,'^net:') then  -- 23.11 (2); a12-83: + stop:<rule>; a12-107: + net:<dev>
        local code
        local stop=string.match(action,'^stop:(.*)$')
        self.note=nil
        if string.match(action,'^net:') and version=='1' and req.ack~='risk' then  -- a12-107: «direct» needs the page's risk ack (see py)
          code=self:say(C('OWN-NET-DIRECT-ACK'),{{'net',string.sub(action,5)}})
        elseif stop and version~='1' and (stop=='master' or in_list(S.ACCOUNT_GUARDS,stop)) and req.ack~='risk' then  -- Nano n95uiM X1: only 1 passes (see py)
          code=self:say(C('OWN-RISK-ACK-MISSING'),{{'rule',stop}})  -- a95 F94-06: the page's risk confirmation is needed (see py)
        elseif ovpn_risky(action,version) and req.ack~='risk' then  -- a12-108: an OpenVPN login value that takes the protection off (see py)
          code=self:say(C('OWN-OVPN-RISK-ACK'),{{'setting',string.sub(action,5)},{'value',version}})
        elseif not self:lock(15) then code=self:say(C('OWN-GATE-BUSY'),{{'lock','ownvpn'}})
        else
          local ok2,r2=pcall(function() return self:cmd_setting(action,version) end)
          self:unlock()
          if not ok2 then error(r2,0) end
          code=r2
        end
        lines={}
        local okst=pcall(function() self:cmd_status() end)  -- a94 B3 (B-07): the setting is saved - a status failure still answers
        local saved=code==C('OWN-SETTING-SAVED')  -- E82-03: 'now' / 'next' (see py)
        return '{"applies":'..(saved and json.encode(self.applies or 'next') or 'null')..',"code":'..json.encode(code)..',"done":'..tostring(saved)..',"note":'..((saved and self.note) and json.encode(self.note) or 'null')..',"status":'..(okst and lines[#lines] or 'null')..'}'
      end
      if action=='fwcheck' then  -- a12-108 fw: the owner re-runs the firmware check (no lock: only its record, see py)
        local code=self:cmd_fwcheck('owner')
        lines={}
        local okst=pcall(function() self:cmd_status() end)
        return '{"code":'..json.encode(code)..',"done":'..tostring(code~=C('OWN-FW-INCOMPATIBLE'))..',"status":'..(okst and lines[#lines] or 'null')..'}'
      end
      if action=='shadow_run' or action=='shadow_stop' then return json.encode(SHD.request(self,req.version,action=='shadow_stop')) end  -- a12-111 shadow (see py)
      if action=='news_check' then return json.encode(self:news_check(req.by)) end  -- a12-110 news (see py)
      if action=='neuro_put' then return json.encode(ND.copy_put(self,req.doc,self:state_daemon_alive())) end  -- a13-158 (see py)
      if action=='trans_reset' then return json.encode(self:trans_reset_request()) end  -- a12-119 (see py)
      if action=='servers_get' then return json.encode(self:servers_view()) end  -- a12-81: the page «Servers and lines»
      if action=='edit' then return json.encode(self:cmd_edit(req)) end
      if action=='parse' then return json.encode(self:cmd_parse(req)) end
      if action=='parse_drop' then self:stash_del(req.token);return json.encode({done=true}) end
      if action=='refresh' or action=='replace' or action=='hold_release' or action=='server_now' then  -- a94 B3: the mark of py's fallback (see py lua_started)
        self:rpc_mark(action)
      end
      if action=='refresh' then  -- -73 indep: «Обновить из GL» in the background (the command takes the lock itself)
        local code=self:spawn_refresh()
        lines={}
        local okst=pcall(function() self:cmd_status() end)
        return '{"code":'..json.encode(code)..',"done":'..tostring(code==C('OWN-REFRESH-STARTED'))..',"status":'..(okst and lines[#lines] or 'null')..'}'
      end
      if action=='replace' then  -- a12-86 «Заменить копию из GL»: base = the revision the owner confirmed (see py rpc)
        local base=req.base
        local cur=self:model()
        local rev=I.own_rev(cur or {})
        local code,why
        if type(base)~='number' or base~=math.floor(base) or base<0 then
          code,why=self:say(C('OWN-REPLACE-REFUSED'),{{'why','form'}}),'form'
        elseif self:mode()~='off' then
          code,why=self:say(C('OWN-REPLACE-REFUSED'),{{'why','mode'},{'mode',self:mode()}}),'mode'
        elseif cur~=nil and base~=rev then
          code,why=self:say(C('OWN-REPLACE-REFUSED'),{{'why','revision'},{'rev',rev}}),'revision'
        else
          code=self:spawn_refresh('replace',{string.format('%d',base)})
        end
        lines={}
        local okst=pcall(function() self:cmd_status() end)
        return '{"code":'..json.encode(code)..',"done":'..tostring(code==C('OWN-REFRESH-STARTED'))..',"rev":'..string.format('%d',rev)..
          ',"status":'..(okst and lines[#lines] or 'null')..',"why":'..(why and json.encode(why) or 'null')..'}'
      end
      if action=='check_now' then  -- a12-117 «Проверить сейчас» (see py)
        local ok=self:mode()=='on' and (self.settings.loss_every or 0)>0
        lines={}
        if ok then E.write_json(self:r('loss.now'),{t=self.ctx:clock()},false) end
        local code=ok and json.null or self:say(C('OWN-OFF'),{{'action','check_now'}})
        lines={}
        local okst=pcall(function() self:cmd_status() end)
        return '{"code":'..json.encode(code)..',"done":'..tostring(ok)..',"status":'..(okst and lines[#lines] or 'null')..'}'
      end
      if action=='server_now' then  -- a12-113 «Перейти сейчас» (see py rpc)
        local code=self:server_now(req.tunnel,req.server)
        local ph=Srv.server_now_phase(self:model() or {},code,req.tunnel,self._sn)  -- review A02 / round 2 (see py)
        lines={}
        local okst=pcall(function() self:cmd_status() end)
        return '{"code":'..json.encode(code)..',"done":'..tostring(code==C('OWN-JOURNAL-COMMITTED'))..',"accepted":'..tostring(ph.accepted)..',"phase":"'..ph.phase..'","moves_lan":'..tostring(ph.moves_lan)..',"lan_phase":"'..ph.lan_phase..'"'..(ph.server_phase and (',"server_phase":"'..ph.server_phase..'"') or '')..((type(self._sn)=='table' and type(self._sn.why)=='string') and (',"why":"'..self._sn.why..'"') or '')..',"status":'..(okst and lines[#lines] or 'null')..'}'
      end
      if action=='hold_release' then  -- (14) «Снять блокировку» (see py rpc)
        local code
        if not self:lock(15) then code=self:say(C('OWN-GATE-BUSY'),{{'lock','ownvpn'}})
        else
          local ok2,r2=pcall(function() return self:cmd_hold_release() end)
          self:unlock()
          if not ok2 then error(r2,0) end
          code=r2
        end
        lines={}
        local okst=pcall(function() self:cmd_status() end)
        return '{"code":'..json.encode(code)..',"done":'..tostring(code==C('OWN-GL-HOLD-RELEASED'))..',"status":'..(okst and lines[#lines] or 'null')..'}'
      end
      if action=='confirm' or action=='off' or action=='enable' or action=='restore' then
        local code,spawn
        -- a12-73: the Python fallback must never run again what this RPC begins (stand -72e: enable ran twice); see py rpc
        pcall(E.write_json,self:r(App.RPC_MARK),{action=action,t=self.ctx:clock()},false)
        if not self:lock(15) then code=self:say(C('OWN-GATE-BUSY'),{{'lock','ownvpn'}})  -- LuCI gives a call 20 s
        else
          local ok2,r2,r3=pcall(function()
            if action=='confirm' then return App.cmd_mode(self,action,version) end
            if action=='off' then
              if self:mode()=='off' then return App.cmd_mode(self,'off',nil) end  -- as before: cheap, synchronous
              return self:off_background()  -- a94 B2: control goes back to GL in the background, the consent goes after it succeeded
            end
            if action=='enable' then return self:enable_check() end
            if self:mode()=='off' then  -- a12-86: «restore» cancels a pending enable (VPN-OWN-312)
              return self:enable_cancel('restore') or self:say(C('OWN-PLAN-NOOP'),{{'mode','off'},{'action','restore'}})
            end
            return self:restore_check()  -- a12-72e FIX Н4: the return in the background (see py rpc)
          end)
          self:unlock()
          if not ok2 then error(r2,0) end
          code,spawn=r2,r3
        end
        if spawn==true and (action=='restore' or action=='off') then
          code=self:spawn_restore()
          if action=='off' and code~=C('OWN-RESTORE-STARTED') then self:off_finish_rpc() end  -- a95 F94-01: never started (see py)
        elseif spawn==true then code=self:spawn_start() end  -- after the unlock: `start` takes the lock itself
        lines={}
        -- a12-73: the action already ran - a status failure still answers (an empty answer made rpcd run the Python fallback)
        local okst=pcall(function() self:cmd_status() end)
        local st=okst and lines[#lines] or 'null'
        local done=(code==C('OWN-MODE-CONFIRMED') or code==C('OWN-MODE-OFF-SAVED') or code==C('OWN-ENABLE-STARTED') or
          code==C('OWN-RESTORED') or code==C('OWN-RESTORE-STARTED') or code==C('OWN-ENABLE-CANCELLED'))
        -- the status text is embedded as it is (no decode/encode round: cjson would turn [] into {})
        return '{"code":'..json.encode(code)..',"done":'..tostring(done)..',"status":'..st..'}'
      end
      if action~='' then  -- a95 B-10: an unknown action is said as such (never «no consent»); nothing is changed (see py)
        local shown=string.sub((string.gsub(action,'[^%w_:.%-]','?')),1,40)
        return json.encode({done=false,code=self:say(C('OWN-UNKNOWN-ACTION'),{{'action',shown},{'why','action'}}),why='action',status=json.null})
      end
    end
    self:cmd_status()
    return lines[#lines]
  end)
  if method=='ownvpn' then self:rpc_sweep('rpc') end  -- security review 111 L-4: after every write call, its line still captured (see py)
  if ok and rid and type(res)=='string' and string.match(res,'^%s*{%s*"') then
    local okd,ans=pcall(json.decode,res)
    if not okd or type(ans)~='table' then ans={done=true,broken=true} end  -- a13-137 R9: an undecodable answer = it may have run (see py)
    if ans.broken then
      self:rid_end(rid,self.rid_tok_c,'done')
    elseif ans.done~=true and ans.accepted~=true then  -- a13-137 R9: an ACCEPTED command ran (server_now) - kept like a done one (see py)
      self:rid_put(rid,nil,true)  -- a refusal (busy, revision, form...): nothing ran, the claim goes - the SAME rid may be sent again (see py)
    else
      -- a13-137: + rid and seq = the state in which the result is seen (the next one the daemon writes); spliced, the embedded status text
      -- stays as it is (no encode round)
      local st=E.read_json(self:r(App.STATE_FILE))
      local seq=(type(st)=='table' and type(st.meta)=='table' and type(st.meta.seq)=='number') and string.format('%d',st.meta.seq+1) or 'null'
      res='{"rid":'..json.encode(rid)..',"seq":'..seq..','..string.gsub(res,'^%s*{','',1)
      if #res<=16384 then self:rid_put(rid,res)
      else
        local short={done=ans.done==true,code=ans.code==nil and json.null or ans.code,rid=rid,status=json.null}
        for _,k in ipairs({'accepted','phase','moves_lan','lan_phase','server_phase','why'}) do if ans[k]~=nil then short[k]=ans[k] end end  -- a13-137 R10 (see py)
        self:rid_put(rid,json.encode(short))
      end
    end
  end
  if rid and not (ok and type(res)=='string' and string.match(res,'^%s*{%s*"')) then
    self:rid_end(rid,self.rid_tok_c,'done')  -- a13-137 R8 (Nano X2): an error / a broken answer - finished, a repeat refused (see py)
  end
  self.out=out
  if not ok then error(res,0) end
  return res
end

local JOURNAL_FILES={'events.log.4','events.log.3','events.log.2','events.log.1','events.log'}
local JOURNAL_MAX=3*1024*1024
-- a12-119: the lines of the event log copy on the USB stick (see py journal_stick_lines): no link (lstat), a regular file, the newest JOURNAL_MAX
function App:journal_stick_lines()
  local m=E.read_json(self:r('usb-mirror.json'))
  local base=type(m)=='table' and m.base or nil
  if type(base)~='string' or string.sub(base,1,5)~='/mnt/' or not UB.path_ok(base) then return nil end
  local out,got={},false
  for _,name in ipairs(JOURNAL_FILES) do
    local p=base..'/'..name
    local st=self:usb_lstat(p)
    if st~=nil and st.type=='reg' then
      local f=io.open(p,'rb')
      if f then
        local size=f:seek('end') or 0
        local cut=math.max(0,size-JOURNAL_MAX)
        f:seek('set',cut)
        local data=f:read('*a') or ''
        f:close()
        if cut>0 then data=string.match(data,'\n(.*)$') or '' end
        for l in string.gmatch(data,'[^\n]*') do out[#out+1]=l end
        got=true
      end
    end
  end
  if got then return out end
  return nil
end
function App:journal_ram_lines()
  local now_m,now_w=self.ctx:clock(),self.ctx:wall()
  local out={}
  for _,name in ipairs({'events.log.1','events.log'}) do
    local f=io.open(self:r(name),'rb')
    if f then
      local data=f:read('*a') or ''
      f:close()
      for l in string.gmatch(data,'[^\n]+') do
        local t,code,rest=string.match(l,'^(%d[%d.]*) (VPN%-OWN%-%d+)(.*)$')
        if t and (string.match(t,'^%d+$') or string.match(t,'^%d+%.%d+$')) and (rest=='' or string.sub(rest,1,1)==' ') then
          out[#out+1]=string.format('%d %s %s%s',math.floor(now_w-(now_m-tonumber(t))),t,code,rest)
        end
      end
    end
  end
  return out
end
function App:journal_view(req)
  req=type(req)=='table' and req or {}
  if not self:clock_synced() then return {done=false,why='clock',rows=setmetatable({},{__jsontype='array'})} end
  local wall=math.floor(self.ctx:wall())
  local period=JR.PERIODS[req.period] and req.period or '6h'
  local upto=(type(req.until_)=='number' and req.until_==math.floor(req.until_)) and req.until_ or nil
  local lines=self:journal_stick_lines()
  local source='usb'
  if lines==nil then lines,source=self:journal_ram_lines(),'ram' end
  local before=(type(req.before)=='string' and #req.before<=80) and req.before or nil  -- a13-137 O7: the stable id cursor (see py)
  local r=JR.select(lines,wall-JR.period_s(period),upto,type(req.limit)=='number' and req.limit or 200,before,source=='ram' and 'up' or 'wup')
  return {done=true,source=source,period=period,now=wall,since=wall-JR.period_s(period),oldest=r.oldest==nil and json.null or r.oldest,
          rows=#r.rows>0 and r.rows or setmetatable({},{__jsontype='array'}),more_before=r.more_before==nil and json.null or r.more_before,
          cursor=r.cursor==nil and json.null or r.cursor}
end
function App:events_tail(n)  -- owner 25.11, Fable a1280 H1/L4 (see py events_tail)
  local out={}
  for _,name in ipairs({'events.log','events.log.1'}) do
    local f=io.open(self:r(name),'rb')
    local size=f and f:seek('end')
    if f then
      local at=math.max(0,(size or 0)-EVENTS_MAX)
      f:seek('set',at)
      local data=f:read('*a') or ''
      f:close()
      if at>0 then data=string.match(data,'\n(.*)$') or '' end  -- L4: the first line of the window may be cut
      local ev={}
      for l in string.gmatch(data,'[^\n]+') do
        local t,code,rest=string.match(l,'^(%d[%d.]*) (VPN%-OWN%-%d+)(.*)$')
        if t and (string.match(t,'^%d+$') or string.match(t,'^%d+%.%d+$')) and (rest=='' or string.sub(rest,1,1)==' ') then
          ev[#ev+1]={tonumber(t),code,string.sub(rest,2,201)}
        end
      end
      local both={}
      for i=math.max(1,#ev-(n-#out)+1),#ev do both[#both+1]=ev[i] end
      for _,x in ipairs(out) do both[#both+1]=x end
      out=both
      if #out>=n then break end
    end
  end
  return out
end

function App:cmd_status()
  self.status_only=true  -- a72c B7: the status shows the detected backend, it never detects
  local ok,res=pcall(self.cmd_status_run,self)
  self.status_only=false
  if not ok then error(res,0) end
  return res
end

-- a12-94 B-06: our firewall guard as the kernel read saw it (see py status_guard)
local function status_guard(k,fw)  -- a95 F94-05: + ok, the rule tick_guard repairs by (see py)
  local obs=type(k)=='table' and k.observed or nil
  if type(obs)~='table' then return json.null end
  local ipt=json.null
  if obs.ipt_hooked~=nil then ipt=obs.ipt_hooked==true end
  local nft=obs.nft_present==true and obs.nft_broken~=true  -- a13-137 C2 (see py)
  return {nft=nft,ipt=ipt,ok=nft and not (fw=='ipt' and obs.ipt_hooked~=true)}
end

function App:status_guard_of(k,fw) return status_guard(k,fw or self:fw_backend()) end  -- a12-94 B-06 (see py)

function App:cmd_status_run()
  local st=self:status_table()
  self.out(json.encode(st))
  return st.code
end

-- a13-137: the status object (the `detail` of the state; ownvpn_status for the older callers) - see py status_table
function App:status_table()
  if not self.daemon then self:product_apply(true) end  -- Nano a72-4 X1: the status is a one-shot process (see py cmd_status)
  local model=self:model() or {servers={},channels={},tunnels={},identities={}}
  local k={leak_packets=nil}
  if #(model.tunnels or {})>0 or #(model.openvpn or {})>0 then k=self:kernel(model) end  -- a95 F94-11: OpenVPN only is read too (see py)
  local chans={}
  local ov=E.read_json(self:r('ovpn.json'))
  ov=type(ov)=='table' and ov or {}
  for _,c in ipairs(model.channels or {}) do
    if Mode.is_ovpn(model,c.active) then  -- stage Б: an OpenVPN carrier (device/host from the executor)
      local x=type(ov[c.active])=='table' and ov[c.active] or {}
      chans[#chans+1]={channel=c.id,role=c.role,tunnel=c.active,dev=x.dev or json.null,server=json.null,
        host=x.host or json.null,port=json.null,kind='ovpn'}
    else
      local t=by_id(model.tunnels,c.active)
      local s=t and by_id(model.servers,t.active)
      if t==nil or s==nil then  -- a12-73 (stand -72e: the status crashed): shown, never a crash (see py)
        chans[#chans+1]={channel=c.id,role=c.role,tunnel=c.active,dev=t and t.dev or json.null,server=json.null,host=json.null,
          port=json.null}
      else
        chans[#chans+1]={channel=c.id,role=c.role,tunnel=t.id,dev=t.dev,server=s.id,host=s.host,port=s.port}
      end
    end
  end
  local jr=E.read_json(self:r('journal.json'))
  local ctl=E.read_json(self:r('ctl.json'))
  local cs=Ctl.prune(type(ctl)=='table' and ctl or {},self.ctx:clock(),self:ctl_cfg())
  local tunnels={}
  for _,t in ipairs(model.tunnels or {}) do  -- Ф2 (C-3 / N3): probe statistics of every tunnel, one call
    local x=cs.stats[t.id] or {}
    tunnels[#tunnels+1]={tunnel=t.id,dev=t.dev,server=t.active,cost=t.cost or 0,loss=Ctl.loss(cs,t.id) or json.null,
      rtt=x.rtt or json.null,fails=cs.fails[t.id] or 0,ok_since=x.ok_since or json.null,provider=PV.provider_of_tunnel(model,t.id) or json.null}
  end
  local lanes,doh={},false
  local fol=self:follow_read()  -- a13-128
  local lr=#(model.channels or {})>0 and self:lanes_read(model) or {}
  local lc=#(model.channels or {})>0 and self:lanes_cfg(model) or {}
  for _,c in ipairs(model.channels or {}) do  -- Ф3: every lane - tunnel, server, country, character, targets
    if c.role=='lane' then
      -- a12-73 (stand -72e: ov_main.lua:2771 'attempt to index local t (nil)' on lane c3 carried by OpenVPN v2): see py
      local t=by_id(model.tunnels,c.active) or {id=c.active,dev=json.null}
      local sv=(t.active~=nil and by_id(model.servers,t.active)) or {id=json.null}
      if Mode.is_ovpn(model,c.active) then
        local ox=type(ov[c.active])=='table' and ov[c.active] or {}
        local t2={}
        for k2,v2 in pairs(t) do t2[k2]=v2 end
        t2.dev=ox.dev or json.null
        t=t2
      end
      local name=c.targets.set
      local x=lr[name] or {}
      lanes[#lanes+1]={channel=c.id,set=name,name=c.label or name,enabled=Mo.lane_on(c),tunnel=t.id,dev=t.dev,server=sv.id,country=sv.country or json.null,
        home=t.countries or json.null,character=lc[name].character,other_country=lc[name].other_country,
        other_protocol=lc[name].other_protocol,nets=#(x.nets or {}),domains=#(x.domains or {}),refused=x.refused_n or 0,pending=cs.pending[t.id] or json.null,
        follow=(fol[c.id] and {via=fol[c.id].via,dev=fol[c.id].dev}) or json.null}  -- a13-128
      if #(x.domains or {})>0 then doh=true end
    end
  end
  local lst=E.read_json(self:r('lanedns.stat'))
  -- owner 23.11: freshness of the background check of the spare servers (see py cmd_status)
  local wm=cs.warm or {}
  local now=self.ctx:clock()
  local fresh=math.min(900,math.max(120,self.settings.warm_fresh))  -- as ov_ctl's window
  local warm={}
  local seen={}
  for sid in pairs(wm.ok or {}) do seen[sid]=true end
  for sid in pairs(wm.fail or {}) do seen[sid]=true end
  for sid in pairs(seen) do
    local sv=by_id(model.servers,sid)
    local ok_t,bad_t=(wm.ok or {})[sid],(wm.fail or {})[sid]
    local alive=ok_t~=nil and (bad_t==nil or ok_t>=bad_t)
    local at=alive and ok_t or bad_t
    local tun
    for _,t in ipairs(model.tunnels or {}) do
      for _,x in ipairs(t.servers or {}) do if x==sid and tun==nil then tun=t.id end end
    end
    warm[sid]={state=alive and 'alive' or 'dead',ago=math.max(0,math.floor(now-at+0.5)),fresh=(now-at>=0 and now-at<=fresh),
      host=sv and sv.host or json.null,country=sv and sv.country or json.null,tunnel=tun or json.null}
  end
  -- owner 25.11 «единый источник» (see py _cmd_status): the server list of the copy and the last events
  local srv={}
  for _,s in ipairs(model.servers or {}) do
    if type(s)=='table' and type(s.id)=='string' then
      local tun=nil
      local tuns={}
      for _,t in ipairs(model.tunnels or {}) do if contains(t.servers or {},s.id) then tuns[#tuns+1]=t.id;tun=tun or t.id end end
      srv[#srv+1]={id=s.id,name=s.label or s.name or json.null,host=s.host or json.null,country=s.country or json.null,usable=s.usable~=false,enabled=PF.on(s),tunnel=tun or json.null,tunnels=tuns}  -- a13-144 E (see py)
    end
  end
  local st={code=C('OWN-PLAN-NOOP'),flash_ro=self:flash_ro_view() or json.null,mode=self:mode(),fw=self:fw_backend(),dns_ct=(self.fwct==nil) and json.null or self.fwct,channels=chans,tunnels=tunnels,wan=cs.wan,bridge=cs.bridge,blocked=cs.blocked,
    strikes=cs.strikes,dns=self:pid_alive()~=nil,journal=type(jr)=='table' and jr.journal or json.null,
    leak_packets=k.leak_packets or json.null,ctl=ctl or json.null,lanes=lanes,doh_warning=doh,pending=cs.pending,
    guard=status_guard(k,self:fw_backend()),  -- a12-94 B-06 (see py status_guard)
    lanedns=(type(lst)=='table' and self:lanedns_pid()) and lst or json.null}
  -- stage A: clock / health / account / settings state (see py/ov_main.cmd_status)
  local hf=E.read_json(self:r('health.json'))
  st.clock_synced=self:clock_synced()
  st.settings_bad=self.settings_bad==true
  st.health=(type(hf)=='table' and type(hf.h)=='table') and hf.h.peers or json.null
  st.check=cs.check or json.null
  st.cool=cs.cool;st.silent=cs.silent;st.prob=cs.prob
  -- stage Б: the product setting and the OpenVPN members (see py/ov_main.cmd_status)
  local ma=self:mode_allowed()
  st.full_control={setting=self.settings.full_control,consent=self.settings.full_control_consent,
    warning_version=Mode.WARNING_VERSION,allowed=ma.ok,code=ma.code or json.null,off_pending=self:off_pending(),  -- a94 B2
    off_result=self:off_result()}  -- a95 F94-01: an off that did not finish (code + cause)
  st.ovpn=ov
  do  -- owner 23.11: GL's own switching scripts (read only) and whether GL's profile files changed since the daemon started
    local g=self:gl_failover()
    local glb=self.glw0
    if glb==nil then local f=E.read_json(self:r('gl-profiles.json'));glb=type(f)=='table' and type(f.profiles)=='string' and f.profiles or nil end
    st.gl_failover={running=g.running,hotplug=g.hotplug,profiles=g.profiles or json.null,changed=(glb~=nil and glb~=false and g.profiles~=nil and g.profiles~=glb)}
  end
  do  -- a12-72e: the GL items the mode took ('off' = still off, 'gl' = GL has it back and the healer takes it again)
    local bk=self:gl_backup_read()  -- A81-08: the first good copy
    local m=self:mode()
    st.gl_takeover=json.null
    if bk~=nil and (m=='on' or m=='enabling' or m=='restoring') then
      local ht=E.read_json(self:r('gl-takeover.json'))
      ht=type(ht)=='table' and ht or {}
      -- F84-06: the copy as the module uses it and the healer's last read of GL's VPN family (see py)
      local gb=self:full(bk,self:gl_vpn_present())
      local gf=self:gl_facts(false)
      if P.gl_full(gb) and ht.family~=nil then gf.full=type(ht.family)=='table' and ht.family or false end
      st.gl_takeover={taken=P.gl_taken(gb),state=P.gl_take_state(gb,gf),
        healed=type(ht.healed)=='table' and ht.healed or {},failed=type(ht.failed)=='table' and ht.failed or {}}
    end
  end
  st.settings={warm=self.settings.warm,server_first=self.settings.server_first,warm_every=self.settings.warm_every,
    warm_fresh=self.settings.warm_fresh,warm_best=self.settings.warm_best,first_total=self.settings.first_total,bridge=self.settings.bridge,
    hold_gl=self.settings.hold_gl,direct_ifaces=self.settings.direct_ifaces or {},fails_needed=self.settings.fails_needed,
    net_mode=self.settings.net_mode or {},  -- a12-107
    stops=S.conf(self.settings),usb_logs=UB.setting(self.settings.usb_logs),usb_state=UB.rec_setting(self.settings.usb_state),usb_warn_new=UB.warn_setting(self.settings.usb_warn_new),
    news=self:news_on() and 1 or 0,news_channel=self:news_channel(),nord_keys=NK.on(self.settings.nord_keys) and 1 or 0,gl_ui=self.settings.gl_ui==0 and 0 or 1}  -- a12-111 glui: + gl_ui  -- a12-110: + usb_warn_new, news; a12-107 usb: + usb_logs  -- a12-82 (see py PAGE_NUM); a12-83: the page «Остановки»
  st.holds=status_holds(model)  -- a12-82 (read only, see py status_holds)
  st.hosts=status_hosts(model)  -- a12-82 (read only, see py status_hosts)
  st.hold=self:hold_view() or json.null  -- (14) the held block (see py hold_view)
  st.nets=self:net_plan().nets  -- a12-107 (see py)
  st.logs=self:core_logs()  -- a12-107 usb: where the logs go; a12-108: from the published core snapshot (see py)
  st.core=self:core_view() or json.null  -- a12-108 «одно ядро данных»: the daemon's published snapshot, verbatim
  st.glog=self:glog_view()  -- a12-111 glog: the state journal (see py)
  st.flash_wear=self:wear_view() or json.null  -- a12-111 wear (see py)
  st.providers=Srv.providers_view(model,{mode=self:mode(),now=now,cfg=self:ctl_cfg(),prov=type(ctl)=='table' and ctl.prov or nil,
    prov_cfg=self.settings})  -- a12-111 item 31: the main provider / the reserve and its readiness (see py)
  st.bridge_est=require('ov_estim').estimate(model,self.settings,self:trans_read())  -- a12-111: the time without internet per bridge position (see py)
  local ovneed=E.read_json(self:r('ovpn-need.json'))  -- a12-111 rc2 indicators: «нужно N / разрешено M» per account (see py; cjson gives an empty «wait» back as {})
  st.ovpn_need=type(ovneed)=='table' and ovneed[1]==nil and ovneed or json.null  -- missing / damaged / a list = null in both twins
  local okstick,stv=pcall(SK.status,self)  -- a12-111: the page «Флешка» (see py)
  st.stick=okstick and stv or json.null
  st.settings.flash_rated_cycles=WR.rated(self.settings.flash_rated_cycles)
  st.settings.glog=GL.on(self.settings.glog);st.settings.glog_flash=GL.flash_mode(self.settings.glog_flash)  -- a12-111 glog (see py)
  st.settings.glog_flash_mb=GL.setting(self.settings.glog_flash_mb,GL.FLASH_MB);st.settings.glog_usb_mb=GL.setting(self.settings.glog_usb_mb,GL.USB_MB)
  st.settings.glog_flash_hours=GL.setting(self.settings.glog_flash_hours,GL.FLASH_HOURS)  -- owner 30.11 ~18:00: the retention (see py)
  st.settings.glog_flash_hours_nostick=GL.setting(self.settings.glog_flash_hours_nostick,GL.NOSTICK_HOURS)
  st.settings.glog_usb_days=GL.setting(self.settings.glog_usb_days,GL.USB_DAYS)
  st.fwcompat=self:fw_view() or json.null  -- a12-108 fw (see py; status.fw is the firewall backend)
  st.news=self:news_brief()  -- a12-110 news (see py)
  for _,k in ipairs(BRIDGE_KEYS) do st.settings[k]=self.settings[k] end  -- a12-82 (see py PAGE_NUM)
  for _,k in ipairs(ANALOG_KEYS) do st.settings[k]=self.settings[k] end  -- a12-110 (see py PAGE_NUM)
  for _,k in ipairs(TEST_KEYS) do st.settings[k]=self.settings[k] end  -- a12-110 integ (see py PAGE_NUM)
  for _,k in ipairs(PROV_KEYS) do st.settings[k]=self.settings[k] end  -- a12-111 (see py PAGE_NUM)
  for _,k in ipairs(LOSS_KEYS) do st.settings[k]=self.settings[k] end  -- a12-112 loss (see py PAGE_NUM)
  for _,k in ipairs(ONLINE_KEYS) do st.settings[k]=self.settings[k] end  -- a13-137 stage 5 (see py PAGE_NUM)
  st.settings.test=self.settings.test  -- a12-110 integ (see py)
  for k,v in pairs(require('ov_ovpn').page_view(self.settings.ovpn)) do st.settings[k]=v end  -- a12-82: the OpenVPN login values (see py)
  st.settings.stops_now=stops_now(self.settings)  -- a94 B5: what each rule acts with now (see py)
  st.warm=warm
  st.servers=srv;st.events=self:events_tail(40);st.clock=math.floor(now*1000+0.5)/1000  -- owner 25.11 (see py)
  -- owner 23.11: what the daemon takes from the product's settings (return policy, walk order) and what it runs with
  st.product={applied=self.prod,return_primary=self.settings.return_primary,
    return_after=self.settings.return_after,server_order=self.settings.server_order,block_steps=self.settings.block_steps}
  local en=E.read_json(self:r('enable.json'))  -- part 5: the last result of the «enable» button
  st.enable=self:enable_view(en) or json.null  -- a12-89 F88-03: a broken wait = VPN-OWN-313 (see py)
  local rs=E.read_json(self:r('restore.json'))  -- a12-72e FIX Н4: the last result of «Вернуть управление GL»
  st.restore=type(rs)=='table' and rs or json.null
  -- a12-73: the stop module - the master switch, the rules switched off, the last stops / overrides with their rule (see py)
  st.stops=S.summary(self.settings)
  local sl=E.read_json(self:r('stops.json'))
  st.stops.last=type(sl)=='table' and sl or {}
  st.edit_rev=I.own_rev(model)  -- a12-81 (see py)
  st.transitions=TL.merge(Tr.rows(self:trans_read(),math.floor(self.ctx:wall()),App.pair_id(model)),self:tlog_read(),self.ctx:boot_id(),self:trans_read().since)  -- a12-103 flash: + the journal  -- E82-08: + the 24 h summary  -- a12-82: the transition statistics (see py)
  st.store=self:store_status(model)  -- -73 indep: the module's own copy and the last «Обновить из GL» / comparison
  SHD.status(self,st)  -- a12-111 shadow (see py)
  OPD.status(self,st,model)  -- a12-111 ovprobe (see py)
  TLN.status(self,st)  -- a12-112 stats: st.timeline (see py)
  TRF.status(self,st)  -- a12-117 stats: st.traffic (see py)
  AP.status(self,st,model)  -- a12-111 nordpool (see py)
  if type(st.settings)=='table' then st.settings.dns_watch=self.settings.dns_watch==0 and 0 or 1;st.settings.council=self.settings.council==0 and 0 or 1 end  -- a12-111 rc4, a13-161 (see py)
  local okn,nl=pcall(function() return NL.status_view(E.read_json(self:r(NL.FILE)),E.read_json(self:p(NL.HIST_FILE)),self.ctx:wall(),App.pair_id(model),self.settings.net_min_s) end)
  if okn and nl~=nil then st.netloss=nl end  -- integ -111: the internet-loss recorder (see py)
  return st
end

-- a13-137 «ЕДИНОЕ ЯДРО ДАННЫХ» (owner 12.12): the daemon builds the ONE state (ov_state) once per state tick and writes it to RAM whole
-- (atomic rename); the rpc ownvpn_state gives the file back with its age (ST.serve) and writes nothing. See py state_inputs / state_publish.
function App.pair_id(model)  -- (see py)
  for _,c in ipairs(type(model)=='table' and model.channels or {}) do if type(c)=='table' and c.role=='pair' then return c.id end end
  return nil
end
App.STATE_FILE='core-state.json'  -- NOT state.json: that is the APPLIED plan (routing)
App.STATE_KERNEL_AGE=10
function App:state_inputs(st,model,source)
  local chans={}
  for _,c in ipairs(model.channels or {}) do
    if type(c)=='table' then chans[#chans+1]={id=c.id,role=c.role,active=c.active,members=c.members or {}} end
  end
  local ovh,seen={},{}
  for _,e in ipairs(I.ov_entries(model)) do
    for _,s in ipairs(I.ov_hosts(e)) do
      if type(s.id)=='string' and seen[s.id] then
        local en=seen[s.id].entries;en[#en+1]=e.id  -- a13-152 (Codex r1 4, see py)
      elseif type(s.id)=='string' then
        ovh[#ovh+1]={id=s.id,entries={e.id},entry=e.id,name=s.label or s.name,host=s.host,port=s.port,proto=s.proto,country=s.country,enabled=PF.on(s)}
        seen[s.id]=ovh[#ovh]
      end
    end
  end
  local prov={}
  for _,sec in ipairs({'tunnels','openvpn'}) do
    for _,t in ipairs(model[sec] or {}) do
      if type(t)=='table' and type(t.id)=='string' then
        local okp,pn=pcall(PV.provider_of_tunnel,model,t.id)
        if okp and pn~=nil then prov[t.id]=pn end
      end
    end
  end
  local ps=E.read_json(self:r(OPD.FILE))
  local jt={}
  local okj,jr=pcall(function() return JR.select(self:journal_ram_lines(),nil,nil,ST.TAIL,nil,'up') end)
  if okj and type(jr)=='table' then jt=jr.rows end
  local cls={}
  for _,r in ipairs(jt) do local row=codes.CODES[r[2]];if row then cls[r[2]]=row.class end end
  local okn,nv=pcall(self.news_view,self)
  local w=self.ctx:wall()
  return {st=st,chans=chans,ovh=ovh,probe={hosts=type(ps)=='table' and type(ps.hosts)=='table' and ps.hosts or {}},
    loss=LD.read(self),loss_stale=LS.stale_s(LS.every(self.settings.loss_every)),prov=prov,jtail=jt,cls=cls,news=okn and nv or nil,
    ready=E.read_json(self:r('ready.json')),  -- a13-137 stage 5: the readiness map (see py)
    now=self.ctx:clock(),wall=(type(w)=='number' and w>0) and w or nil,synced=self:clock_synced()==true,
    meta={seq=self.state_seq or 0,boot=self.ctx:boot_id(),pid=self_pid(),tick_s=ST.TICK_S,source=source}}
end
function App:state_build(source)
  local model=self:model() or {servers={},channels={},tunnels={},identities={}}
  local st=self:status_table()
  local inp=self:state_inputs(st,model,source)
  -- 139: match the live map to the current peer and connection generation.
  if source=='daemon' then
    local by_id,proof,identities={},{},{}
    for tid,dev in pairs(Mode.alive_devs(self.ovcheck)) do identities[tid]=self:online_ovpn_idn(tid,dev) end
    for _,s in ipairs(model.servers or {}) do if type(s)=='table' and s.id then by_id[s.id]=s end end
    for _,t in ipairs(model.tunnels or {}) do
      if t.id and by_id[t.active] and self.omap then
        local identity=App.judge_idn(t,by_id[t.active],st.ctl)
        identities[t.id]=identity
        if OL.fresh(self.omap,t.id,identity,inp.now,OL.cfg(self.settings))~=nil then proof[t.id]=t.active end
      end
    end
    if type(inp.ready)=='table' and type(inp.ready.items)=='table' then
      for _,item in ipairs(inp.ready.items) do
        if type(item)=='table' and item.state=='yes' and type(item.key)=='string' and item.key==item.tunnel and
            (not identities[item.key] or identities[item.key]~=item.idn) then
          item.state,item.why,item.at,item.ok,item.asked='unchecked','identity',nil,nil,nil
        end
      end
    end
    for _,row in ipairs(st.tunnels or {}) do
      if row.server and proof[row.tunnel]==row.server then row.sites_confirmed=true end
    end
    for tid,row in pairs(st.ovpn or {}) do
      if type(row)=='table' and row.verdict~='alive' and row.connecting~=true and self.ovacct then  -- a13-149 (see py)
        local until_t=(self.ovacct[self:ovacct_key(tid)] or {})['until']
        if type(until_t)=='number' and until_t>inp.now then row.auth_wait_s=math.floor(until_t-inp.now)+1 end
      end
    end
  end
  return ST.build(inp)
end
function App.state_sig(core)  -- a13-137 F15: the cheap change signature of the loop's snapshot (see py state_sig)
  if type(core)~='table' then return nil end
  local ch,tu,tr={},{},{}
  for _,c in ipairs(type(core.channels)=='table' and core.channels or {}) do
    if type(c)=='table' then ch[#ch+1]=tostring(c.id)..':'..tostring(c.carrier)..':'..tostring(c.server) end
  end
  for _,t in ipairs(type(core.tunnels)=='table' and core.tunnels or {}) do
    if type(t)=='table' then tu[#tu+1]=tostring(t.id)..':'..tostring(t.server) end
  end
  for _,x in ipairs(type(core.trans)=='table' and core.trans or {}) do tr[#tr+1]=tostring(x) end
  return table.concat({tostring(core.mode),tostring(core.wan),tostring(core.bridge),table.concat(ch,';'),table.concat(tu,';'),
    table.concat(tr,','),tostring(core.last)},'|')
end
function App:state_publish(force,sig)  -- F15: at most every MIN_GAP s; between TICK_S writes only on a changed signature (see py)
  local now=self.ctx:clock()
  if not force and self.state_t~=nil and now-self.state_t>=0 then
    if now-self.state_t<ST.MIN_GAP then return nil end
    if now-self.state_t<ST.TICK_S and (sig==nil or sig==self.state_sig_last) then return nil end
  end
  self.state_t=now
  if sig~=nil then self.state_sig_last=sig end
  local ok,err=pcall(function()
    self.state_seq=(self.state_seq or 0)+1
    self.status_only=true  -- the status part only reads (see py)
    local okb,s=pcall(self.state_build,self,'daemon')
    self.status_only=false
    if not okb then error(s,0) end
    E.write_json(self:r(App.STATE_FILE),s,false)
    self:core_check(s,now)
  end)
  if not ok then
    self.state_sig_last=nil  -- a13-137 (Nano a137fix X2): a failed write is no publication - the next loop past MIN_GAP writes again
    self:usb_internal('state',err)
  end
  return ok
end
App.CORE_AGAIN=3600
function App:core_check(s,now)  -- a13-152: two states running contradict themselves the same way (see py core_check)
  local bad=((s.meta or {}).check or {}).bad or {}
  local key=table.concat(bad,',')
  local was=self.core_bad or ''
  self.core_bad=key
  if key=='' or key~=was then return end
  local keep={}
  for k,t in pairs(self.core_said or {}) do if now-t>=0 and now-t<App.CORE_AGAIN then keep[k]=t end end
  self.core_said=keep
  if keep[key]~=nil then return end
  keep[key]=now
  self:say(C('OWN-CORE-CHECK'),{{'rules',key}})
end
function App:state_daemon_alive()  -- the pid the daemon wrote is a live module daemon (daemon_alive: its cmdline, never a reused pid)
  return self:daemon_alive(E.read_json(self:r('daemon.pid')))
end
-- the rpc method ownvpn_state (read ACL): the written state + age_s (ST.serve); part = journal | servers | lane:<set> | news | shadow | neuro: the
-- longer reads of the same module (read only). Nothing is written here: the mode off (no daemon) answers a state built now, read only.
function App:state_rpc(req)
  req=type(req)=='table' and req or {}
  local was=self.status_only
  self.status_only=true
  local ok,r=pcall(self._state_rpc,self,req)
  self.status_only=was  -- Nano D8 (see py)
  if not ok then error(r,0) end
  return r
end
function App:_state_rpc(req)
  local part=type(req.part)=='string' and req.part or ''
  if part=='journal' then req.until_=req['until'];return self:journal_view(req) end
  if part=='servers' then return self:servers_view() end
  if part=='news' then return {done=true,code=json.null,why=json.null,news=self:news_view()} end
  if part=='shadow' then return SHD.get(self) end
  if part=='neuro' then return ND.view(self) end
  if part=='neuro-copy' then return ND.copy_get(self) end
  local lset=string.match(part,'^lane:(.*)$')
  if lset then
    local view=self:lane_view(lset)
    if view==nil then return {done=false,code=C('OWN-LANE-LIST-REFUSED'),why='lane',lane=json.null} end
    view.targets=nil
    return {done=true,code=json.null,why=json.null,lane=view}
  end
  local mode=self:mode()
  local alive=self:state_daemon_alive()
  local s=E.read_json(self:r(App.STATE_FILE))
  if type(s)~='table' then s=nil end
  local boot=self.ctx:boot_id()
  if not alive and mode~='on' and mode~='enabling' and mode~='restoring' then  -- a13-137 F6: always built anew (see py)
    self.state_ro=true  -- the mode is off: no daemon writes a state; this one is built now and written nowhere (see py)
    local okb,b=pcall(self.state_build,self,'rpc')
    self.state_ro=false
    if okb then s=b end
  end
  return ST.serve(s,self.ctx:clock(),boot,alive,mode,alive and E.read_json(self:r('daemon.pid')) or nil)
end
-- a13-137 O15: one command entry with a request id - a repeated rid (the Python fallback of a Lua failure, a resent click) never runs twice
App.RID_FILE='rid.json'
App.RID_TTL=120
App.RID_KEEP=32
function App:rid_of(req)
  local rid=type(req)=='table' and req.rid or nil
  if type(rid)~='string' or rid=='' or #rid>64 or string.find(rid,'[^%w_.:-]') then return nil end
  return rid
end
function App:rid_read()
  local x=E.read_json(self:r(App.RID_FILE))
  return type(x)=='table' and x or {}
end
function App:rid_seen(rid)
  local x=self:rid_read()[rid]
  local now=self.ctx:clock()
  if type(x)~='table' or type(x.t)~='number' or not (now-x.t>=0 and now-x.t<App.RID_TTL) then return nil end
  return x
end
App.RID_LOCK='rid.lock'
App.RID_LOCK_WAIT=3
App.RID_LOCK_STALE=5
function App:rid_lock(wait)  -- a13-137 F9: the short lock of rid.json between the rpc processes, mkdir (see py)
  local path=self:r(App.RID_LOCK)
  local t0=self.ctx:clock()
  wait=wait or App.RID_LOCK_WAIT
  local tok=string.format('%s-%.6f',tostring({}):match('0x(%x+)') or '0',self.ctx:clock())
  local function mtime(p)
    local rc,out=self.ctx:run({'stat','-c','%Y',p})
    return rc==0 and tonumber(string.match(out or '','^(%d+)')) or nil
  end
  while true do
    local mk=os.execute("mkdir '"..path.."' 2>/dev/null")
    if mk==0 or mk==true then
      local f=io.open(path..'/owner','w')  -- a13-137 R2-5: the holder's token; R3-5: not written = no lock (see py)
      if not f then os.remove(path);return false end
      local w=f:write(tok);local cl=f:close()  -- a13-137 R4-5: a token not written = no lock (see py)
      if not w or not cl then os.remove(path..'/owner');os.remove(path);return false end
      self.rid_tok=tok
      return true
    end
    local mt=mtime(path)
    if mt~=nil and os.time()-mt>App.RID_LOCK_STALE then  -- R2-5 / R3-5: moved aside atomically; a young one is put back (see py)
      local side=path..'.stale.'..tok
      if os.rename(path,side) then
        local om=mtime(side..'/owner')
        if om~=nil and os.time()-om<=App.RID_LOCK_STALE then
          if not os.rename(side,path) then os.remove(side..'/owner');os.remove(side) end  -- a13-137 R4-5: never an orphan (see py)
        else os.remove(side..'/owner');os.remove(side) end
      end
    elseif mt==nil and not exists_path(path) then  -- gone meanwhile: try again
    else
      if self.ctx:clock()-t0>=wait then return false end
      self.ctx:sleep(0.05)
    end
  end
end
function App:rid_mine()  -- a13-137 R4-5: the lock at the path is still this holder's (see py _rid_mine)
  local f=io.open(self:r(App.RID_LOCK)..'/owner','r')
  if not f then return false end
  local v=f:read('*a');f:close()
  return self.rid_tok~=nil and v==self.rid_tok
end
function App:rid_unlock()  -- a13-137 R2-5: only the holder's own lock (see py)
  local path=self:r(App.RID_LOCK)
  local f=io.open(path..'/owner','r')
  local mine=false
  if f then mine=f:read('*a')==self.rid_tok;f:close() end
  if mine then os.remove(path..'/owner');os.remove(path) end
  self.rid_tok=nil
end
function App:rid_claim(rid)  -- a13-137 F9: the check and the claim in ONE step (see py)
  if not self:rid_lock() then return false end
  local ok,r=pcall(function()
    if self:rid_seen(rid)~=nil or not self:rid_mine() then return false end
    local tok=self:rid_mark(rid)  -- a13-137 R5-R7: the atomic per-rid marker, its state only by mkdir / rename (see py rid_claim)
    if tok==nil then return false end
    self.rid_tok_c=tok
    pcall(self._rid_write,self,rid,nil,false)  -- the «running» note (see py)
    return true
  end)
  self:rid_unlock()
  return ok and r==true
end
App.RID_DIR='rid.d'
App.RID_SWEEP=1200
local rid_seq=0
function App:rid_sweep(base,skip)  -- a13-137 R7 (see py _rid_sweep): finished markers only, the state file taken by rename first
  local now=self.ctx:clock()  -- a13-137 R9: the monotonic clock (see py)
  local p=io.popen("ls -1a '"..base.."' 2>/dev/null")
  if not p then return end
  local names={}
  for x in p:lines() do if x~='.' and x~='..' then names[#names+1]=x end end
  p:close()
  local function old(t) return now-t>App.RID_SWEEP end
  for _,x in ipairs(names) do
    if string.sub(x,1,3)=='.t-' then self:rid_tmp_sweep(base,x)  -- R12 (see py)
    elseif string.sub(x,1,3)=='.x-' then App.rid_gone(base..'/'..x)
    elseif string.sub(x,1,2)=='r-' then  -- a13-137 R9: its own old marker too (see py)
      local q=base..'/'..x
      local found=false
      for _,st in ipairs({'done','released'}) do
        local h=io.open(q..'/'..st,'r')
        if h then
          found=true
          h:close()
          local t=App.rid_time(q..'/'..st)
          if t~=nil and old(t) and os.rename(q..'/'..st,q..'/swept') then
            local t2=App.rid_time(q..'/swept')  -- a13-137 R8/R9: re-read what was taken; young or unknown = back (see py)
            if t2==nil or not old(t2) then os.rename(q..'/swept',q..'/'..st)
            else os.remove(q..'/swept');os.remove(q) end
          end
          break
        end
      end
      if not found then self:rid_orphan(q,old) end
    end
  end
end
function App:rid_orphan(q,old)  -- a13-137 R11 (Nano a137r10 X1): an empty marker / only `swept` left by a crash goes once old (see py)
  local p=io.popen("ls -1a '"..q.."' 2>/dev/null")
  if not p then return end
  local have={}
  for x in p:lines() do if x~='.' and x~='..' then have[#have+1]=x end end
  p:close()
  if #have==1 and have[1]=='swept' then
    local t=App.rid_time(q..'/swept')
    if t~=nil and old(t) then os.remove(q..'/swept');os.remove(q) end
  elseif #have==0 then
    local d=io.popen("date -r '"..q.."' +%s 2>/dev/null")
    local mt=d and tonumber((d:read('*l') or ''):match('^%s*(%d+)%s*$') or '')
    if d then d:close() end
    if mt~=nil and os.time()-mt>App.RID_SWEEP then os.remove(q) end
  end
end
function App:rid_mark(rid)  -- a13-137 R7: -> its token | nil (see py _rid_mark); rid matches RID_RE (no quote can be in it)
  local base=self:r(App.RID_DIR)
  local p=base..'/r-'..rid  -- a13-137 R8: 'r-<rid>' (see py _rid_path)
  rid_seq=rid_seq+1
  local pf=io.open('/proc/self/stat','r')  -- the pid: a token unique among the live processes (+ time, + sequence)
  local pid=pf and (pf:read('*l') or ''):match('^(%d+)') or (tostring({}):match('0x(%x+)') or '0')
  if pf then pf:close() end
  local tok=string.format('%s-%d-%d',pid,os.time(),rid_seq)
  local mine=p..'/taken.'..tok
  os.execute("mkdir -p '"..base.."' 2>/dev/null")
  self:rid_sweep(base,'r-'..rid)
  -- a13-137 R12 (Codex 6.3 r12 HIGH): ONE atomic step - a private directory with the token inside renamed onto r-<rid> (see py)
  local tmp=base..'/.t-'..tok
  local mk=os.execute("mkdir '"..tmp.."' 2>/dev/null")
  if not (mk==0 or mk==true) then return nil end
  local f=io.open(tmp..'/taken.'..tok,'w')
  local w=f and f:write(tok)
  local c=f and f:close()
  if w and c and os.rename(tmp,p) then return tok end
  os.remove(tmp..'/taken.'..tok);os.remove(tmp)
  if os.rename(p..'/released',mine) then return tok end  -- a claim after a refusal: one renamer wins (see py)
  return nil
end
local function rid_gone(g)  -- a13-137 R12: a swept private directory (see py _rid_gone)
  local p=io.popen("ls -1a '"..g.."' 2>/dev/null")
  if p then
    for x in p:lines() do if x~='.' and x~='..' then os.remove(g..'/'..x) end end
    p:close()
  end
  os.remove(g)
end
function App:rid_tmp_sweep(base,x)  -- a13-137 R12: an old `.t-<tok>` renamed away first, then removed (see py _rid_tmp_sweep)
  local q=base..'/'..x
  local d=io.popen("date -r '"..q.."' +%s 2>/dev/null")
  local mt=d and tonumber((d:read('*l') or ''):match('^%s*(%d+)%s*$') or '')
  if d then d:close() end
  if mt==nil or os.time()-mt<=App.RID_SWEEP then return end
  rid_seq=rid_seq+1
  local g=base..'/.x-'..os.time()..'-'..rid_seq..'-'..(tostring({}):match('0x(%x+)') or '0')
  if os.rename(q,g) then rid_gone(g) end
end
App.rid_gone=rid_gone
function App:rid_end(rid,tok,state)  -- a13-137 R7: the holder ends its claim (see py _rid_end)
  if tok==nil then return end
  local p=self:r(App.RID_DIR)..'/r-'..rid
  local mine=p..'/taken.'..tok
  local sf=p..'/'..state
  local f0=io.open(mine,'r+')  -- a13-137 R10: the token goes in BEFORE the rename (an old «released» end time never rides along) (see py)
  if not f0 then return end
  local w0=f0:write(string.format('%-32s',tok))
  local c0=f0:close()
  if not (w0 and c0) then return end
  if not os.rename(mine,sf) then return end  -- a13-137 R9: rename FIRST (only the holder has taken.<tok>), then the end time (see py)
  local f=io.open(sf,'r+')  -- never a create
  if not f then return end
  f:write(string.format('%-32.3f',self.ctx:clock()))  -- the monotonic clock, padded over the token; a failed write = the token
  f:close()                                           -- stays = an unknown age = never swept (R8 X1: the safe side, as py)
end
function App.rid_time(f)  -- the end time in a state file -> number | nil (the token still there: unknown) (see py _rid_time)
  local h=io.open(f,'r')
  if not h then return nil end
  local v=(h:read('*a') or ''):match('^%s*(.-)%s*$')
  h:close()
  if string.match(v,'^%d+$') or string.match(v,'^%d+%.%d+$') then return tonumber(v) end
  return nil
end
function App:rid_put(rid,ans,drop)  -- drop: the claim of rid goes; a13-137 F9: under rid_lock (see py)
  self:rid_end(rid,self.rid_tok_c,drop and 'released' or 'done')  -- a13-137 R7: the marker ends first (see py)
  if not self:rid_lock(App.RID_LOCK_STALE+1) then return false end  -- a13-137 R2-5 / R3-3: past a dead holder's lock (see py)
  local ok,r=pcall(function() return self:rid_mine() and self:_rid_write(rid,ans,drop) end)
  self:rid_unlock()
  return ok and r==true
end
function App:_rid_write(rid,ans,drop)
  local all=self:rid_read()
  local now=self.ctx:clock()
  local keep={}
  for k,v in pairs(all) do if k~=rid and type(v)=='table' and type(v.t)=='number' and now-v.t>=0 and now-v.t<App.RID_TTL then keep[#keep+1]={k,v} end end
  table.sort(keep,function(a,b) if a[2].t~=b[2].t then return a[2].t>b[2].t end return a[1]<b[1] end)
  local out={}
  for i=1,math.min(#keep,App.RID_KEEP-1) do out[keep[i][1]]=keep[i][2] end
  if not drop then out[rid]={t=now,ans=ans or json.null} end
  if not pcall(E.write_json,self:r(App.RID_FILE),out,false) then return false end
  local got=self:rid_read()
  if drop then return got[rid]==nil end
  return type(got[rid])=='table' and type(got[rid].t)=='number' and math.abs(got[rid].t-now)<0.01  -- cjson: 14 digits
end

local function main(args)
  local conf,ram,root='/etc/homensai-ov','/var/run/homensai-ov',''
  local i=1
  while args[i] and string.sub(args[i],1,2)=='--' do
    if args[i]=='--conf' then conf=args[i+1] elseif args[i]=='--ram' then ram=args[i+1]
    elseif args[i]=='--root' then root=args[i+1] end  -- tests: service files under this prefix (see py main)
    i=i+2
  end
  local cmd=args[i]
  local rest={}
  for k=i+1,#args do rest[#rest+1]=args[k] end
  if not cmd then io.stderr:write('usage: ov_main.lua --conf DIR --ram DIR <command>\n');return 2 end
  local app=new_app(conf,ram)
  app.root=root
  if cmd=='rpc' then  -- stage Б part 4: rpcd methods ownvpn / ownvpn_status, one JSON answer on stdout
    if rest[1]~='ownvpn' and rest[1]~='ownvpn_status' and rest[1]~='ownvpn_view' and rest[1]~='ownvpn_state' then io.stderr:write('unknown rpc method\n');return 2 end
    local text=rest[1]~='ownvpn_status' and (io.read(65537) or '') or ''  -- a94 B7: ownvpn_view carries a request too
    io.write(app:rpc(rest[1],text),'\n')
    return 0
  end
  local table_={mode=App.cmd_mode,import=App.cmd_import,enable=App.cmd_enable,early=App.cmd_early,boot=App.cmd_boot,daemon=App.cmd_daemon,tick=App.cmd_tick,
    server=App.cmd_server,switch=App.cmd_switch,resume=App.cmd_resume,status=App.cmd_status,prove=function(self) return self:cmd_prove(false) end,
    ['prove-bg']=function(self) return self:cmd_prove(true) end,autopool=function(self) return AP.run(self,false) end,['autopool-bg']=function(self) return AP.run(self,true) end,restart=App.cmd_restart,start=App.cmd_start,
    recover=App.cmd_recover,
    restore=function(self,reason) return self:restore(reason or 'owner') end,
    ['restore-bg']=function(self,id) return self:cmd_restore_bg(id) end,
    ['hold-release']=function(self) return self:cmd_hold_release() end,  -- E82-04 (see py)
    ['gl-settle']=function(self,id) return self:cmd_gl_settle(id) end,  -- a12-100 (no lock: it only reads, see py)
    ['gl-lan-watch']=function(self,id) return self:cmd_gl_lan_watch(id) end,
    ['glog-writer']=function(self,dpid) return self:cmd_glog_writer(dpid) end,  -- a12-111 glog: the flash writer (no lock, see py)
    ['glog-at']=function(self,t,n) return self:cmd_glog_at(t,n) end,  -- a12-111 glog: the reader (no lock)
    ['usb-writer']=function(self,dpid) return self:cmd_usb_writer(dpid) end,  -- a12-107 usb (critic H-1): the stick writer process (no lock)  -- a12-103 (the lock only for a raise, see py)
    refresh=App.cmd_refresh,sync=function(self) return self:gl_sync(true) or C('OWN-PLAN-NOOP') end,
    ['news-fetch']=function(self,by) return self:cmd_news_fetch(by or 'tick') end,  -- a12-110 news: the fetch process (no lock, see py)
    ['tput-fetch']=function(self,dev) return self:cmd_tput_fetch(dev) end,  -- critic -110 H-1: the throughput probe (no lock, see py)
    ['neuro-save']=function(self) ND.save_run(self);return C('OWN-PLAN-NOOP') end,  -- a13-158: the net to the router's flash (no lock)
    ['neuro-put']=function(self) require('ov_neurostick').put(self);return C('OWN-PLAN-NOOP') end,  -- a13-158: one batch to the stick (no lock)
    ['loss-probe']=function(self,token) return self:cmd_loss_probe(token) end,  -- a12-112 loss: one background loss round (no lock, see py)
    fwcheck=function(self,by) return self:cmd_fwcheck(by or 'boot') end,  -- a12-108 fw (no lock: it writes only its record, see py)
    replace=function(self,base) return self:cmd_replace(base or '') end}  -- a12-86 «Заменить копию из GL» (rpc action 'replace')
  local fn=table_[cmd]
  if not fn then io.stderr:write('unknown command\n');return 2 end
  local code
  if cmd=='glog-writer' or cmd=='glog-at' then code=fn(app,rest[1],rest[2])  -- a12-111 glog: no lock (see py)
  elseif cmd=='status' or cmd=='daemon' or cmd=='gl-settle' or cmd=='gl-lan-watch' or cmd=='usb-writer' or cmd=='fwcheck' then code=fn(app,rest[1],rest[2])
  elseif cmd=='prove-bg' or cmd=='autopool-bg' then code=fn(app,rest[1],rest[2])  -- a12-111 mt6000fit: the lock for its write only (see py)
  elseif cmd=='news-fetch' then app.news_proc=true;code=fn(app,rest[1],rest[2])  -- a12-110 news: no lock; critic -110 M-6: notes (see py)
  elseif cmd=='tput-fetch' or cmd=='loss-probe' or cmd=='neuro-put' or cmd=='neuro-save' then code=fn(app,rest[1],rest[2])  -- critic -110 H-1: no lock; a12-112 loss: the same (see py)
  elseif not app:lock(cmd=='early' and 5 or 60) then
    -- Opus 22.11 OP-L2: `early` never reports success without proving both kill switches: busy = VPN-OWN-136 (the init sets
    -- its independent block); the wait is short (S19 must not stall the boot for a minute)
    if cmd=='early' then code=app:say(C('OWN-BOOT-GUARD'),{{'why','busy'}})
    else code=app:say(C('OWN-GATE-BUSY'),{{'lock',cmd}}) end
  else
    local ok,res=pcall(fn,app,rest[1],rest[2])
    app:unlock()
    if not ok then error(res,0) end
    code=res
  end
  local row=codes.CODES[code]
  if row and row.class=='perm' then return 1 end
  return 0
end

-- tests (part 5): OV_MAIN_LIB=1 + dofile gives the App without running a command (never set on the router)
if os.getenv('OV_MAIN_LIB')=='1' then return {App=App,new=new_app,product_map=product_map} end
os.exit(main(arg or {}))
