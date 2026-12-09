-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- backend.lua: native_switch.Linux for the Lua Auto supervisor (2.0.0-lua line, plan item 1).
--
--   local backend=require('backend').new(sys)   -- sys.lua on the router, a fake table in tests
--   backend.bind(env)                           -- env.deps / env.net for transaction/pair/rollback/manual
--
-- Same results as Python for the same router state: policy(), order() (section_id/policy_order/policy_hash
-- digests), diagnostic() (board/firmware, accelerators, vendor pins, native_platform.assess, device profile,
-- choose(), resolve_pair freshness, live route bindings, vendor_identity), kernel_fingerprint(),
-- attest_policy(), reorder(), apply() (fast path, else rtp2.sh), guard()/unguard()/devices(), recovery_ready().
--
-- CPU: Python re-ran every read on every tick (43 % of a core while idle). Here every input is cached by a
-- cheap key and every computation by its exact inputs:
--   * UCI-derived JSON (native_policy.lua, inventory.lua, the pair network read) by inode/size/mtime of
--     /etc/config/<pkg> and of the uncommitted delta /tmp/.uci/<pkg>; every own write drops the caches;
--   * vendor file pins by the file's inode/size/mtime/ctime; status.json decoded once per monitor write;
--   * section digests memoised by their canonical text (sha256 may be a process on the router);
--   * kernel_fingerprint/attest by the iptables-save text without counters, the `ip rule` text, the policy text
--     and the selection; `ip route get` answers by the route and rule texts;
--   * the board and the nft binary once per process, acceleration once per 60 s (as Python).
-- Live facts are still read on every call: iptables-save and ip rule (kernel proofs), the netifd status (libubus, in
-- process), the vendor locks and the clock; the route/rule tables of the diagnostic and the vendor workers (/proc) on
-- every diagnostic() that may be followed by a write. Only diagnostic_idle() (the idle pass, the page) may answer
-- them from the idle view (platform.view, owner decision 08.11.2026: refreshed on events, own writes and at least every
-- 50 s). Nothing else is skipped because it "probably did not change": a cache answers only when its key read back equal.
--
-- Live probe (plan item 4): probe()/trace() run natively in Lua (live_probe.lua over sys.probe_io: route
-- binding before/after, three `curl --interface` HTTPS checks and a device-bound UDP DNS check side by side) with
-- the fields and codes of lua_bridge.py. The Python bridge stays as the fallback: `option lua_probe '0'` in
-- /etc/config/homensai_vpn, a router without nixio/curl, or a Lua fault inside the native probe (logged).
-- Only health(), the WAIT-CLIENT confirmation and a manual click probe live; a negative health answer is reused
-- for 10 s so a primary that the monitor calls healthy but the bound probe does not is not re-probed every tick.
local canon=require('canon')
local ctl=require('auto_control')
local py=require('py')
local identity=require('identity')
local diagnosis=require('diagnosis')
local attest=require('attest')
local platform=require('platform')
local kernel=require('kernel')
local fp=require('fast_policy')
local plain=require('plain_openwrt')

local M={}
local NULL=canon.null
local isnone,eq=py.isnone,py.eq
local refuse=ctl.refuse
local value_error=identity.value_error

M.VERSION=require('version')
M.HELPER='/usr/lib/homensai-vpn/native_policy.lua'
M.INVENTORY='/usr/lib/homensai-vpn/inventory.lua'
M.BRIDGE='/usr/lib/homensai-vpn/lua_bridge.py'
M.LIB='/usr/lib/homensai-vpn'
M.PERSIST='/etc/homensai-vpn'
M.TABLE='homensai_vpn_guard'
M.GUARD_RELEASE_SECONDS=90
M.RTP_TIMEOUT=45
M.TERMS_VERSION=require('terms')
M.TARGETS={'1.1.1.1','8.8.8.8','9.9.9.9'}
M.HEALTH_NEGATIVE_SECONDS=10
-- health(id, reuse): a caller may accept a positive live probe up to `reuse` seconds old. Only the steady manual
-- hold (manual.held_reserve, every pass) does (alpha11: each live probe was then a Python start, ~30 % of a core
-- while a hold lasted). Transitions always probe live; a failing held channel is also seen by the monitor.
M.ALLOWED_DIAGNOSTIC={['RESERVE-NOT-CONNECTED']=true,['PROFILE-IDENTITY-CHANGED']=true,['VENDOR-SETTLING']=true,
  ['OBSERVATION-STALE']=true,['VENDOR-IDENTITY-UNKNOWN']=true}

local SAFE_SECTION='^[A-Za-z0-9_]+$'
local function safe_section(s) return type(s)=='string' and #s>=1 and #s<=64 and string.find(s,SAFE_SECTION)~=nil end
local function agent_safe(s) return type(s)=='string' and #s>=1 and #s<=96 and string.find(s,'^[A-Za-z0-9_.:-]+$')~=nil end
local function strip(s) return (string.match(s,'^%s*(.-)%s*$')) end
local function same_list(a,b)
  if type(a)~='table' or type(b)~='table' or #a~=#b then return false end
  for i=1,#a do if a[i]~=b[i] then return false end end
  return true
end
local function getd_none(v) if v==NULL then return nil end;return v end
local function code_of(err)
  if type(err)=='table' and type(err.code)=='string' and not err.value_error then return err.code end
  return nil
end

function M.new(sys)
  local B={process_bindings=nil,fast_path=nil}
  local env=nil
  local caches={}
  local memo_digest={}
  local memo_count=0

  -- digest(value) with a memo of the canonical text (bounded)
  local function digest(value)
    local text=canon.encode(value)
    local hit=memo_digest[text]
    if hit then return hit end
    if memo_count>=2048 then memo_digest={};memo_count=0 end
    hit=canon.sha256(text);memo_digest[text]=hit;memo_count=memo_count+1
    return hit
  end
  B.digest=digest
  identity.set_digest(digest)

  -- every own write: the backend caches and the idle views of platform.view (route/rule tables, /proc walk) go
  function B.invalidate() caches={};platform.forget_view(sys) end

  local function uci_key(packages)
    local parts={}
    for _,p in ipairs(packages) do parts[#parts+1]=sys.key('/etc/config/'..p);parts[#parts+1]=sys.key('/tmp/.uci/'..p) end
    return table.concat(parts,'|')
  end
  -- cached(name, key, read): read() runs only when key changed; callers get a deep copy
  local function cached(name,key,read)
    local row=caches[name]
    if row and row.key==key then return row end
    local text,value=read()
    row={key=key,text=text,value=value}
    caches[name]=row
    return row
  end

  ------------------------------------------------------------------------------------------------------
  -- reads
  ------------------------------------------------------------------------------------------------------
  local POLICY_PACKAGES={'route_policy','firewall','homensai_vpn','mtkhnat','glipv6','network'}
  local function policy_row()
    return cached('policy',uci_key(POLICY_PACKAGES),function()
      -- a failed helper or reply is a coded refusal (Python: SubprocessError/ValueError -> NATIVE-SYSTEM-001 in the
      -- loop, POLICY-READ-FAILED inside diagnostic()), never a Lua error that would end the supervisor
      local ok,text=pcall(sys.script,M.HELPER)
      if not ok then value_error('NATIVE-SYSTEM-001') end
      local dok,value=pcall(canon.decode,text)
      if not dok or not canon.is_object(value) then value_error('NATIVE-SYSTEM-001') end
      return text,value
    end)
  end
  function B.policy() return py.copy(policy_row().value) end
  B.policy_text=function() return policy_row().text end

  local INVENTORY_PACKAGES={'network','ovpnclient','wireguard','homensai_vpn','route_policy','firewall','openvpn'}  -- openvpn: plain OpenWrt channels
  function B.inventory()
    local row=cached('inventory',uci_key(INVENTORY_PACKAGES)..'|'..sys.key('/tmp/sysinfo/board_name'),function()
      local ok,text=pcall(sys.script,M.INVENTORY)
      if not ok then value_error('NATIVE-SYSTEM-001') end
      local dok,data=pcall(canon.decode,text)
      if not dok or not canon.is_object(data) then value_error('NATIVE-SYSTEM-001') end
      for _,key in ipairs({'profiles','servers','native_candidates','wan_interfaces'}) do
        local value=data[key]
        if value==nil then value=canon.array({}) end
        if canon.is_object(value) and next(value)==nil then value=canon.array({}) end
        if not canon.is_array(value) then value_error('POLICY-READ-FAILED') end
        data[key]=value
      end
      local profiles={}
      for _,p in ipairs(data.profiles) do
        if not canon.is_object(p) then value_error('POLICY-READ-FAILED') end
        local id,section=p.id,p.section
        if id==nil then id='' end;if section==nil then section='' end
        if agent_safe(id) and agent_safe(section) then profiles[#profiles+1]=p end
      end
      for _,p in ipairs(profiles) do
        local name=p.name;if name==nil then name=p.id end
        p.name=py.prefix(py.str(name),64)
        if py.truthy(p.interface) and not agent_safe(p.interface) then p.interface=NULL end
      end
      while #profiles>400 do table.remove(profiles) end
      data.profiles=canon.array(profiles)
      return text,data
    end)
    return py.copy(row.value)
  end

  -- status.json (agent.read_json rules), decoded once per monitor write
  function B.status()
    local path=sys.RUNTIME..'/status.json'
    local st=sys.lstat(path)
    if st and st.type=='lnk' then value_error('POLICY-READ-FAILED') end
    if not st then return canon.object({}) end
    if st.size>4*1024*1024 then value_error('POLICY-READ-FAILED') end
    local key=sys.key(path)
    local row=cached('status',key,function()
      local text=sys.read(path,4*1024*1024)
      if text==nil then return nil,canon.object({}) end
      local ok,value=pcall(ctl.decode_resident,path,text)
      if not ok then value_error('POLICY-READ-FAILED') end
      return nil,value
    end)
    return row.value
  end

  function B.use_process_bindings(bindings)
    local ok,value=pcall(identity.validate,bindings)
    if not ok then refuse('POLICY-IDENTITY-CHANGED') end
    B.process_bindings=value
  end

  local function order_of(sections,bindings)
    return identity.policy_order(sections,bindings),identity.policy_hash(sections,bindings)
  end
  function B.order()
    local row=policy_row()
    local key=row.key..'|'..(B.process_bindings and canon.encode(B.process_bindings) or '-')
    local memo=caches.order
    if not (memo and memo.key==key) then
      local o,h=order_of(row.value.sections,B.process_bindings)
      memo={key=key,order=o,hash=h};caches.order=memo
    end
    return py.copy(memo.order),memo.hash
  end

  function B.candidates()
    local data=B.policy()
    local profiles={}
    for _,p in ipairs(B.inventory().profiles) do if py.truthy(p.interface) then profiles[p.interface]=p end end
    local values={}
    for index,s in ipairs(data.sections) do
      local profile=type(s.via)=='string' and profiles[s.via] or nil
      if s['.type']=='rule' and s.enabled=='1' and s.killswitch=='1' and not identity.constrained(s) and profile then
        values[#values+1]=canon.object({id=profile.id,order=index-1,protocol=profile.protocol==nil and NULL or profile.protocol})
      end
    end
    return canon.array(values)
  end
  function B.acceleration() return platform.acceleration(sys) end

  -- disable_acceleration(request): native_switch.disable_acceleration in Lua (F-44, owner 08.11.2026: "include it").
  -- Runs ONLY for the owner's explicit, authenticated own-config request `native_prepare_acceleration=off-<32 hex>`
  -- (never on a default install; auto.lua refuses it during a transaction). Same steps, same record
  -- (<persist>/acceleration-prepare.json: before/request/phase/step/attempts/after) and same codes as Python:
  -- vendor config (mtkhnat.global.enable=0, firewall flow_offloading[_hw]=0 + reload), stop shortcut-fe, plain rmmod
  -- of fast_classifier/shortcut_fe only (never -f, never an Ethernet/Wi-Fi driver), mtkhnat reload, hnat hook_toggle 0
  -- (no symlinked debugfs), and only when the hook cannot be verified: stop mtkhnat + plain rmmod. Every check reads
  -- the kernel FRESH (the 60 s acceleration cache would show a module that is already gone). The same request is
  -- done once (DONE is kept), at most 3 attempts per request. A failed required step is ACCELERATION-PREPARE-STEP-
  -- FAILED, a step over its bound ACCELERATION-PREPARE-TIMEOUT (the record names the step).
  local PREPARE_NAME='acceleration-prepare.json'
  local function prepare_path() return ((env and env.persist) or M.PERSIST)..'/'..PREPARE_NAME end
  local function fresh_acceleration() platform.forget_acceleration();return B.acceleration() end
  local function loaded_set(a) local s={};for _,m in ipairs(a.loaded or {}) do s[m]=true end;return s end
  local function prepare_run(argv,timeout,optional)
    local rc=sys.exec(argv,{timeout=timeout or 5})
    if rc==124 or rc==143 or rc==137 then refuse('ACCELERATION-PREPARE-TIMEOUT') end
    if rc~=0 and not optional then refuse('ACCELERATION-PREPARE-STEP-FAILED') end
    return rc
  end
  function B.disable_acceleration(request)
    if type(request)~='string' or #request~=36 or not string.find(request,'^off%-'..string.rep('[a-f0-9]',32)..'$') then
      refuse('INVALID-ACCELERATION-REQUEST')
    end
    local path=prepare_path()
    local saved=ctl.read_json(env.run,path,canon.object({}))
    if not canon.is_object(saved) then saved=canon.object({}) end
    if saved.request==request and saved.phase=='DONE' then return saved end
    local attempts=0
    if saved.request==request then attempts=canon.number(saved.attempts) or 0 end
    if attempts>=3 then refuse('ACCELERATION-PREPARE-ATTEMPT-LIMIT') end
    local data=B.policy()
    if not py.truthy(saved.before) then
      local defaults={}
      for _,s in ipairs(canon.is_array(data.firewall_defaults) and data.firewall_defaults or {}) do
        defaults[#defaults+1]=canon.object({['.name']=s['.name']==nil and NULL or s['.name'],
          flow_offloading=s.flow_offloading==nil and NULL or s.flow_offloading,flow_offloading_hw=s.flow_offloading_hw==nil and NULL or s.flow_offloading_hw})
      end
      saved.before=canon.object({hnat_enable=data.hnat_enable==nil and NULL or data.hnat_enable,acceleration=fresh_acceleration(),
        firewall_defaults=canon.array(defaults)})
    end
    saved.request=request;saved.phase='STARTED';saved.time=canon.float(env.run.wall());saved.attempts=attempts+1
    ctl.write_json(env.run,path,saved)
    local function step(name) saved.step=name;ctl.write_json(env.run,path,saved) end
    step('vendor-config')
    if data.hnat_enable~='0' then
      prepare_run({'uci','set','mtkhnat.global.enable=0'});prepare_run({'uci','commit','mtkhnat'})
    end
    local changed=false
    for _,section in ipairs(canon.is_array(data.firewall_defaults) and data.firewall_defaults or {}) do
      if not safe_section(section['.name']) then refuse('UNSAFE-FIREWALL-SECTION') end
      for _,key in ipairs({'flow_offloading','flow_offloading_hw'}) do
        if section[key]=='1' then prepare_run({'uci','set','firewall.'..section['.name']..'.'..key..'=0'});changed=true end
      end
    end
    if changed then prepare_run({'uci','commit','firewall'});prepare_run({'/etc/init.d/firewall','reload'},30) end
    step('stop-shortcut-fe')
    -- already stopped can return nonzero: the kernel state is checked below
    if sys.exists('/etc/init.d/shortcut-fe') then prepare_run({'/etc/init.d/shortcut-fe','stop'},20,true) end
    -- plain rmmod refuses modules with users/dependants: never forced, never an Ethernet/Wi-Fi driver
    for _,module in ipairs({'fast_classifier','shortcut_fe'}) do
      if loaded_set(fresh_acceleration())[module] then step('unload-unused-'..module);prepare_run({'rmmod',module}) end
    end
    step('reload-mtkhnat')
    if sys.exists('/etc/init.d/mtkhnat') then prepare_run({'/etc/init.d/mtkhnat','reload'},20,true) end
    step('read-runtime-hook')
    local debug_st=sys.lstat('/sys/kernel/debug')
    if debug_st and debug_st.type=='lnk' then refuse('UNEXPECTED-DEBUGFS-PATH') end
    local hook='/sys/kernel/debug/hnat/hook_toggle'
    local hook_verified=false
    if sys.exists(hook) then  -- Python Path.exists (follows a link), then is_symlink
      local hook_st=sys.lstat(hook)
      if hook_st and hook_st.type=='lnk' then refuse('UNEXPECTED-HNAT-PATH') end
      if not sys.write_plain(hook,'0\n') then refuse('ACCELERATION-PREPARE-STEP-FAILED') end
      hook_verified=fresh_acceleration().hnat_runtime=='disabled'
    end
    local now=loaded_set(fresh_acceleration())
    if not hook_verified and (now.mtkhnat or now.mtk_hnat) then
      step('stop-mtkhnat-service')
      if sys.exists('/etc/init.d/mtkhnat') then prepare_run({'/etc/init.d/mtkhnat','stop'},20,true) end
      for _,module in ipairs({'mtkhnat','mtk_hnat'}) do
        if loaded_set(fresh_acceleration())[module] then step('unload-unused-'..module);prepare_run({'rmmod',module}) end
      end
    end
    local acceleration=fresh_acceleration()
    local final=loaded_set(acceleration)
    if final.shortcut_fe or final.fast_classifier then refuse('SFE-DISABLE-UNVERIFIED') end
    if (final.mtkhnat or final.mtk_hnat) and acceleration.hnat_runtime~='disabled' then refuse('HNAT-DISABLE-UNVERIFIED') end
    saved.phase='DONE';saved.after=acceleration;saved.finished=canon.float(env.run.wall())
    ctl.write_json(env.run,path,saved)
    return saved
  end

  function B.history_days()
    local ok,data=pcall(B.inventory)
    -- retention_settings.configured_days(): the owner's period (time or size mode), 1..30 days
    return require('retention').days(ok and canon.is_object(data.settings) and data.settings or nil)
  end

  local board=nil
  local function board_info()
    if board then return board end
    local value=sys.ubus('system','board')
    if not canon.is_object(value) then value_error('FIRMWARE-UNKNOWN') end
    board=value
    return board
  end
  B.board_info=board_info
  local nft_ok=false
  local function nft_available()
    if nft_ok then return true end
    nft_ok=sys.exec({'nft','--version'},{timeout=5})==0
    return nft_ok
  end
  local function detect() return identity.detect(sys.read('/tmp/sysinfo/board_name',128)) end
  B.detect=detect

  ------------------------------------------------------------------------------------------------------
  -- route bindings (agent.route_binding), reads shared by both roles of one diagnostic
  ------------------------------------------------------------------------------------------------------
  local function ip_json(argv)
    local text=sys.command(argv,{timeout=5})
    local ok,value=pcall(canon.decode,text)
    if not ok then value_error('POLICY-READ-FAILED') end
    return text,value
  end
  -- TODO-PERF 4.2: a fresh read decodes the JSON again only for a changed text (an unchanged output gives the same
  -- decoded value). The decoded rows are read, never changed, by route_binding. No `ip monitor`: see
  -- DIAGNOSTIC-CACHE-2026-11-01.
  local function ip_json_memo(name,argv)
    local text=sys.command(argv,{timeout=5})
    local memo=caches[name]
    if memo and memo.text==text then return text,memo.value end
    caches[name]=nil
    local ok,value=pcall(canon.decode,text)
    if not ok then value_error('POLICY-READ-FAILED') end
    caches[name]={text=text,value=value}
    return text,value
  end
  -- route_reads(mode): the whole route and rule tables (`table all`: route_binding and the cached `ip route get` answers
  -- depend on every table a rule can reach). mode 'idle' (owner decision 08.11.2026, R10): the idle view of
  -- platform.view - refreshed on every netifd/device event (hotplug), on every own write (invalidate) and at least every
  -- VIEW_MAX_AGE s; nil/'fresh': read now (every diagnostic before a write). reused=true: answered from the idle view.
  local function route_reads(mode)
    local view,computed=platform.view(sys,'routes',mode,function()
      local routes_text,routes=ip_json_memo('routes_json',{'ip','-4','-j','route','show','table','all'})
      local rules_text,rules=ip_json_memo('rules_json',{'ip','-4','-j','rule','show'})
      return {routes_text=routes_text,routes=routes,rules_text=rules_text,rules=rules}
    end)
    local key=view.routes_text..'\0'..view.rules_text
    if not (caches.route_get and caches.route_get.key==key) then caches.route_get={key=key,answers={}} end
    return {routes=view.routes,rules=view.rules,answers=caches.route_get.answers,reused=not computed}
  end
  function B.route_binding(logical,reads)
    local status=sys.ubus('network.interface.'..logical,'status')
    if status==nil then value_error('POLICY-READ-FAILED') end
    if not py.truthy(status.up) then return canon.object({code='VPN-001'}) end
    local device=status.l3_device
    if device==nil then device='' end
    if not agent_safe(device) or #device>15 then return canon.object({code='ROUTE-001'}) end
    reads=reads or route_reads()
    if not canon.is_array(reads.routes) or not canon.is_array(reads.rules) then value_error('POLICY-READ-FAILED') end
    local tables={}
    for _,r in ipairs(reads.routes) do
      if canon.is_object(r) and r.dev==device and r.dst=='default' then local t=r.table;if t==nil then t='main' end;tables[py.str(t)]=true end
    end
    local seen,candidates={},{}
    for _,rule in ipairs(reads.rules) do
      if canon.is_object(rule) and tables[py.str(rule.table)] and py.truthy(rule.fwmark) then
        local mark=py.int_auto(py.str(rule.fwmark))
        if mark==nil then value_error('POLICY-READ-FAILED') end
        if mark>0 then
          local key=string.format('%d\0%s',mark,py.str(rule.table))
          if not seen[key] then seen[key]=true;candidates[#candidates+1]={mark,py.str(rule.table)} end
        end
      end
    end
    -- plain OpenWrt (ROADMAP item 7, probe.route_binding): no fwmark rule there, the device-only binding; GL unchanged
    if #candidates==0 and plain.detected()==plain.PLAIN then
      local answers={}
      for i,address in ipairs(M.TARGETS) do local _,value=ip_json({'ip','-4','-j','route','get',address,'oif',device});answers[i]=value end
      local raw=sys.read('/sys/class/net/'..device..'/ifindex',64)
      local b=plain.device_binding(device,answers,raw and py.int(raw))
      if b.code==nil then b.code=NULL end
      return canon.object(b)
    end
    if #candidates~=1 then return canon.object({code='CHECK-001',device=device}) end
    local mark,table_=candidates[1][1],candidates[1][2]
    for _,address in ipairs(M.TARGETS) do
      local key=address..'\0'..mark
      local answer=reads.answers[key]
      if answer==nil then
        local _,value=ip_json({'ip','-4','-j','route','get',address,'mark',string.format('%d',mark)})
        answer=value;reads.answers[key]=value
      end
      local t=canon.is_array(answer) and #answer==1 and canon.is_object(answer[1]) and answer[1].table or nil
      if t==nil then t='main' end
      if not canon.is_array(answer) or #answer~=1 or answer[1].dev~=device or py.str(t)~=table_ then
        return canon.object({code='ROUTE-001',device=device})
      end
    end
    local raw=sys.read('/sys/class/net/'..device..'/ifindex',64)
    local ifindex=raw and py.int(raw)
    if ifindex==nil then value_error('POLICY-READ-FAILED') end
    if ifindex<=0 then return canon.object({code='CHECK-001',device=device}) end
    return canon.object({code=NULL,device=device,mark=mark,table=table_,ifindex=ifindex})
  end

  ------------------------------------------------------------------------------------------------------
  -- diagnostic()
  ------------------------------------------------------------------------------------------------------
  -- the package's own pin list, decoded once per file fingerprint (platform.cached_file, TODO-PERF 4.1)
  local function audit_order()
    local path=M.LIB..'/native-audit-hashes.json'
    local row=platform.cached_file(sys,'audit-order',path,function()
      local text=sys.read(path)
      if not text then value_error('VENDOR-CODE-UNVERIFIED') end
      local value=canon.decode(text)
      if not canon.is_object(value) then value_error('VENDOR-CODE-UNVERIFIED') end
      local names={}
      for name in string.gmatch(text,'"([^"]+)"%s*:') do if value[name]~=nil then names[#names+1]=name end end
      return {value=value,names=names}
    end)
    return row.value,row.names
  end

  -- server_pin.lua (option server_key_pin 'enforce'): SERVER-KEY-UNACCEPTED when one of the profiles has a changed, not yet
  -- accepted server key, else nil. No blocker of diagnostic() any more (review 04.11.2026, findings 1, 2): see
  -- native_switch.key_unaccepted, the twin with the reasons. Refused only for a move onto the channel (T.key_unaccepted).
  function B.key_unaccepted(profiles)
    local okpin,pinned=pcall(require('server_pin').gate,function(path)
      local okr,text=pcall(sys.read,path,2*1024*1024);if okr then return text end;return nil
    end,sys.RUNTIME,M.PERSIST,profiles)
    if okpin then return pinned end
    return nil
  end
  -- native_switch.key_blockers: for the display of the legacy one-shot buttons either channel counts
  function B.key_blockers(blockers,selection)
    if not canon.is_object(selection) then return blockers end
    local profiles={}
    for _,role in ipairs({'source','target'}) do
      if selection[role] and type(selection[role].id)=='string' then profiles[#profiles+1]=selection[role].id end
    end
    local pinned=B.key_unaccepted(profiles)
    if pinned then
      for _,b in ipairs(blockers) do if b==pinned then return blockers end end
      blockers[#blockers+1]=pinned
    end
    return blockers
  end

  -- diagnostic(mode): mode nil/'fresh' (every caller that may write next: transaction, manual, recovery, rollback, the
  -- pre-write diagnostic of pair.tick): live route/rule tables and a full /proc walk. mode 'idle' (B.diagnostic_idle:
  -- the idle pair.tick pass and the page): both may come from the idle view (platform.view); a cached route view may only
  -- confirm a binding - any negative finding is read again from the kernel before it becomes a blocker.
  local last_reused=false
  function B.diagnostic(view_mode)
    if view_mode~='idle' then view_mode='fresh' end
    local hits=platform.view_hit_count(sys)
    local blockers={}
    local function add(code) blockers[#blockers+1]=code end
    local reason=platform.auto_blocker(sys,M.PERSIST)
    if reason then add(reason) end
    local brd=canon.object({})
    local fok=pcall(function()
      brd=board_info()
      local name=brd.board_name
      if not (name=='glinet,gl-mt6000' or name=='glinet,mt3000-snand') then add('UNSUPPORTED-BOARD') end
      local version=sys.read('/etc/glversion')
      if version==nil then value_error('FIRMWARE-UNKNOWN') end
      if strip(version)~='4.11.0' then add('UNSUPPORTED-FIRMWARE') end
    end)
    if not fok then add('FIRMWARE-UNKNOWN') end
    local acceleration=B.acceleration()
    local loaded={}
    for _,m in ipairs(acceleration.loaded) do loaded[m]=true end
    if loaded.shortcut_fe or loaded.fast_classifier then add('SOFTWARE-ACCELERATOR-UNVERIFIED') end
    if not nft_available() then add('NFT-GUARD-UNAVAILABLE') end
    local aok=pcall(function()
      local pins,names=audit_order()
      for _,name in ipairs(names) do
        if platform.sha_file(sys,name)~=pins[name] then add('VENDOR-CODE-CHANGED') end
      end
    end)
    if not aok then add('VENDOR-CODE-UNVERIFIED') end
    local selection=nil
    local ok,err=pcall(function()
      local data=B.policy();local lan=data.lan
      local settings=data.settings;if settings==nil then settings=canon.object({}) end
      for _,code in ipairs(platform.assess(sys,brd,data,view_mode)) do add(code) end
      local model=settings.router_model;if model==nil then model='auto' end
      local mok,merr=pcall(identity.validate_model,model,detect())
      if not mok then add(merr.code) end
      local mode=settings.monitor_only
      if not isnone(mode) and mode~='0' then add(mode=='1' and 'MONITOR-ONLY-DEPLOYMENT' or 'MONITOR-ONLY-INVALID') end
      if settings.terms_version~=M.TERMS_VERSION then add('TERMS-NOT-ACCEPTED') end
      if (loaded.mtkhnat or loaded.mtk_hnat) and (data.hnat_enable~='0' or acceleration.hnat_runtime~='disabled') then add('HARDWARE-ACCELERATOR-UNVERIFIED') end
      if lan~='br-lan' then add('LAN-LAYOUT-UNSUPPORTED') end
      local metadata=B.inventory()
      selection=identity.choose(data,metadata.profiles)
      if brd.board_name=='glinet,mt3000-snand' then
        if not pcall(identity.selection_interfaces,selection) then add('EXISTING-TUNNEL-BINDING-UNVERIFIED') end
      end
      B.use_process_bindings(getd_none(selection.process_bindings))
      local interval=settings.interval;if interval==nil then interval='10' end
      interval=py.int(interval)
      if interval==nil then refuse('OBSERVATION-STALE') end
      local observed=B.status()
      -- the vendor settle period of pair.settle_for (at most SETTLE_MAX, owner decision 01.11.2026, variant B);
      -- alpha24 computed it here as 2 x interval, so the Auto diagnostic still waited 120 s at probe level 1
      local settle=math.max(30,math.min(require('pair').SETTLE_MAX,interval*2))
      local pair=diagnosis.resolve_pair(observed,settings,canon.float(sys.wall()),math.max(30,math.min(900,interval*3)),settle,diagnosis.flap_window(settle),nil,B.leave_source==true)
      if pair.coordination.state~='READY' then refuse(pair.coordination.code) end
      local unstable=pair.coordination.code==diagnosis.SOURCE_UNSTABLE
      local function bind_roles(reads_of)
      local reads=nil
      for _,role in ipairs({'source','target'}) do
        local current,measured=selection[role],pair[role]
        for _,key in ipairs({'id','protocol','interface','vendor_tunnel_id'}) do
          if not eq(current[key],measured[key]) then refuse('PROFILE-IDENTITY-CHANGED') end
        end
        local row=py.copy(current)
        for _,key in ipairs({'vendor_generation','vendor_state','vendor_changed_at'}) do local v=measured[key];row[key]=v==nil and NULL or v end
        selection[role]=row
        reads=reads or reads_of()
        local live=B.route_binding(current.interface,reads)
        if role=='target' and live.code=='VPN-001' and measured.code=='VPN-001' then refuse('RESERVE-NOT-CONNECTED') end
        if role=='source' and (unstable or B.leave_source) then  -- leave_source (a12-57 W1c): GL restarts the failed source meanwhile
          -- An unstable source (it keeps being rebuilt) is only left, never used: its live binding is down or
          -- bound now (its older measurement may be of a former device); a half-built one is still settling.
          if not isnone(live.code) and live.code~='VPN-001' and not B.leave_source then refuse('VENDOR-SETTLING') end
        else
          local tolerated=role=='source' and live.code=='VPN-001' and measured.code=='VPN-001'
          local changed=false
          for _,key in ipairs({'device','mark','table','ifindex'}) do if not eq(live[key],measured[key]) then changed=true end end
          if (not isnone(live.code) and not tolerated) or changed then refuse('PROFILE-IDENTITY-CHANGED') end
        end
        local binding=canon.object({})
        for _,key in ipairs({'code','device','mark','table','ifindex'}) do local v=live[key];binding[key]=v==nil and NULL or v end
        row.kernel_binding=binding
      end
      end
      local reused=false
      local bok,berr=pcall(bind_roles,function() local r=route_reads(view_mode);reused=r.reused;return r end)
      if not bok then
        if not reused then error(berr,0) end
        bind_roles(function() return route_reads('fresh') end)  -- the cached view only confirms: read the kernel again
      end
      local proof=canon.object({})
      for _,role in ipairs({'source','target'}) do
        proof[role]=canon.object({profile=identity.profile_identity(selection[role]) or NULL,kernel=selection[role].kernel_binding})
      end
      selection.vendor_identity=digest(proof)
      selection.coordination=pair.coordination
      selection.settings_hash=identity.fingerprint(settings)
      local groups,disabled={},{}
      for _,s in ipairs(metadata.servers) do
        if canon.is_object(s) then
          local channel=s.channel;if channel==nil then channel='default' end
          if s.profile~=nil and s.profile~=NULL then groups[s.profile]=channel end
          if s.enabled==false and type(s.profile)=='string' then disabled[s.profile]=true end
        end
      end
      for _,role in ipairs({'source','target'}) do
        local profile=selection[role]
        local channel=groups[profile.id]
        if channel==nil then channel=profile.group_id;if channel==nil then channel='default' end end
        profile.channel=channel
      end
      if disabled[selection.source.id] or disabled[selection.target.id] then add('PROFILE-NOT-MONITORED') end
    end)
    if not ok then
      add(code_of(err) or 'POLICY-READ-FAILED');selection=nil
    end
    if platform.tunnel_switch_locks(sys) or platform.rtp_lock_busy(sys) then add('VENDOR-WORKER-BUSY') end
    last_reused=view_mode=='idle' and platform.view_hit_count(sys)>hits
    return py.unique(blockers),selection
  end
  -- the idle pass and the page (never followed by a write without a fresh diagnostic())
  function B.diagnostic_idle() return B.diagnostic('idle') end
  -- view_reused(): the last diagnostic answered a part (route view or /proc walk) from the idle view; pair.tick then
  -- treats blockers of its fresh pre-write diagnostic as blockers of this pass (they were hidden by the view)
  function B.view_reused() return last_reused end

  ------------------------------------------------------------------------------------------------------
  -- kernel reads: fingerprint and attestation
  ------------------------------------------------------------------------------------------------------
  local function strict_text(bytes)
    if not canon.valid_utf8(bytes) then value_error('KERNEL-POLICY-UNVERIFIED') end
    return bytes
  end
  local function mangle_text() return strict_text(sys.command({'iptables-save','-t','mangle'},{timeout=5})) end
  local function rules_read()
    local text=sys.command({'ip','-4','-j','rule','show'},{timeout=5})
    local ok,value=pcall(canon.decode,text)
    if not ok then value_error('KERNEL-POLICY-UNVERIFIED') end
    return text,value
  end
  -- the mangle text without comments and packet counters (parse_mangle ignores both)
  local function graph_key(text)
    text=string.gsub('\n'..text,'\n#[^\n]*','\n')
    return (string.gsub(text,'\n(:[^ \n]+ [^ \n]+) %[%d+:%d+%]','\n%1'))
  end
  local function parsed(text)
    local key=graph_key(text)
    local memo=caches.parsed
    if memo and memo.key==key then return memo.chains,memo.value end
    local chains=attest.parse(text)
    local value=attest.as_value(chains)
    caches.parsed={key=key,chains=chains,value=value,text=canon.encode(value)}
    return chains,value
  end
  local function parsed_text(text) parsed(text);return caches.parsed.text end

  function B.vendor_busy_seen(scan) return platform.vendor_busy_seen(sys,scan) end
  function B.kernel_fingerprint()
    local ok,result=pcall(function()
      local before=mangle_text()
      local before_value=parsed_text(before)
      local rules_text,rules=rules_read()
      local after=mangle_text()
      local after_value=parsed_text(after)
      local rules_text2,rules2=rules_read()
      if before_value~=after_value or (rules_text~=rules_text2 and not eq(rules,rules2)) then return nil end
      local key=before_value..'\0'..rules_text
      local memo=caches.fingerprint
      if memo and memo.key==key then return memo.value end
      local value=digest(canon.object({mangle=select(2,parsed(before)),rules=rules}))
      caches.fingerprint={key=key,value=value}
      return value
    end)
    if ok then return result end
    return nil
  end

  function B.network_rows()
    local net=B.net or require('net').new(env,sys)
    return net.network()
  end

  function B.attest_policy(selection,tolerate_busy)  -- a12-71 (boot): tolerate_busy = GL's busy worker is no diagnostic blocker (switch_nowait.diag_foreign; rollback.restore_attest)
    local failed=canon.object({verified=false,repairable_missing=false,code='KERNEL-POLICY-UNVERIFIED',time=canon.float(sys.wall())})
    caches.attested_chains=nil
    -- a12-6 (MT3000 plug P3, 10.11.2026): every failure names its check in 'site' (attest.lua bad(site) or the stage below);
    -- the code stays KERNEL-POLICY-UNVERIFIED. The boot handover keeps it in its refusal reason. Python: Linux.attest_policy.
    local stage='diagnostic'
    local function fail(site)
      failed.site=string.sub(tostring(site or stage),1,80);return failed
    end
    local ok,result=pcall(function()
      if selection==nil then
        local blockers,current=B.diagnostic()
        if #blockers>0 or not current then
          local foreign=require('switch_nowait').diag_foreign(blockers,tolerate_busy==true)
          if #foreign>0 then return fail('diag:'..table.concat(foreign,',')) end
          stage='choose'
          current=identity.choose(B.policy(),B.inventory().profiles)
          for _,key in ipairs({'source','target'}) do current[key].kernel_binding=B.route_binding(current[key].interface) end
        end
        selection=current
      end
      if not platform.slot_contract_verified(sys,M.LIB) then return fail('slot') end
      stage='static'
      local network_before=B.network_rows()
      selection=attest.static_bindings(selection,network_before)
      local expected_order,expected_hash=selection.order,selection.hash
      stage='order'
      B.use_process_bindings(getd_none(selection.process_bindings))
      local row=policy_row()
      local policy=row.value
      local o,h=order_of(policy.sections,B.process_bindings)
      if not same_list(o,expected_order) or h~=expected_hash then return fail() end
      stage='read'
      local before=mangle_text()
      local rules_text,rules=rules_read()
      local after=mangle_text()
      local before_value=parsed_text(before)
      local after_value=parsed_text(after)
      local rules_text2,rules2=rules_read()
      local lo,lh=B.order()
      if before_value~=after_value or (rules_text~=rules_text2 and not eq(rules,rules2)) or not same_list(lo,expected_order) or lh~=expected_hash
         or canon.encode(B.network_rows())~=canon.encode(network_before) then return fail('unstable-read') end
      local fkey=before_value..'\0'..rules_text
      local fingerprint
      if caches.fingerprint and caches.fingerprint.key==fkey then fingerprint=caches.fingerprint.value
      else
        local _,value=parsed(before)
        fingerprint=digest(canon.object({mangle=value,rules=rules}))
        caches.fingerprint={key=fkey,value=fingerprint}
      end
      failed.kernel_fingerprint=fingerprint
      -- attest/missing_only read only these selection fields (the coordination time changes on every call)
      local used=canon.object({order=selection.order,hash=selection.hash,process_bindings=selection.process_bindings==nil and NULL or selection.process_bindings})
      for _,key in ipairs({'source_rule','target_rule','direction','generic_rules'}) do local v=selection[key];used[key]=v==nil and NULL or v end
      for _,role in ipairs({'source','target'}) do
        local r=selection[role]
        used[role]=canon.object({id=r.id==nil and NULL or r.id,kernel_binding=r.kernel_binding==nil and NULL or r.kernel_binding})
      end
      stage='attest'
      -- boot-B/P2: the own carry of this boot's rollback (pair.rollback_carry_table) is our rule, not a foreign one. Python: Linux.attest_policy
      local carry=nil
      if env~=nil then
        local cok,value=pcall(function() return require('pair').rollback_carry_table(env) end)
        if cok and type(value)=='string' then carry=value end
      end
      local akey=fkey..'\0'..row.key..'\0'..canon.encode(used)..'\0'..(carry or '')
      local memo=caches.attest
      local verdict
      if memo and memo.key==akey then verdict=memo.verdict
      else
        local aok,value=pcall(attest.attest,policy,selection,before,rules,carry)
        if aok then verdict={result=value}
        else
          local mok,missing=pcall(attest.missing_only,policy,selection,before,rules,carry)
          verdict={missing=mok and missing==true,site=type(value)=='table' and type(value.site)=='string' and value.site or 'attest'}
          -- a12-49 (9561): GL's skeleton is named for the session's paced stock rebuild only (Python: Linux.attest_policy)
          if not verdict.missing then
            local sok,skeleton=pcall(attest.skeleton_only,policy,selection,before,rules,carry)
            verdict.skeleton=sok and skeleton==true
          end
        end
        caches.attest={key=akey,verdict=verdict}
      end
      if verdict.result==nil then
        failed.repairable_missing=verdict.missing
        if verdict.skeleton then failed.gl_skeleton=true end
        return fail(verdict.site)
      end
      caches.attested_chains=(parsed(before))  -- dns_mark_follow(): the verified graph of this attestation
      local out=py.copy(verdict.result)
      out.time=canon.float(sys.wall());out.kernel_fingerprint=fingerprint
      return out
    end)
    if ok then return result end
    local site=type(result)=='table' and type(result.site)=='string' and result.site or nil
    if site==nil then
      site=stage..':'..(type(result)=='table' and (result.value_error and 'ValueError' or tostring(result.code)) or 'error')
    end
    return fail(site)
  end

  ------------------------------------------------------------------------------------------------------
  -- writes
  ------------------------------------------------------------------------------------------------------
  -- write_command(kind, fn, detail): kind 'uci' | 'kernel' | 'rtp'; fn may return a waiter (a function) for a
  -- command dispatched under the lock and awaited outside it (Python forward_dispatch).
  local function run_write(write_command,kind,fn,detail)
    local result
    if write_command then result=write_command(kind,fn,detail)
    else result=fn();if type(result)=='function' then result=result() end end
    B.invalidate()
    return result
  end
  B.run_write=run_write

  -- review F-23 (06.11.2026): the UCI commands of a switch are started under the fence and awaited outside it with a
  -- bound (Python forward_dispatch, timeout 5 s): a hung `uci` never holds the control lock, so Stop goes through.
  -- The caller (run_write, transaction.write_command, rollback/recovery/forward_resume) calls the returned function.
  local UCI_TIMEOUT=5
  -- R2-01: a dispatched writer (uci reorder/commit, rtp2.sh) that did not finish in time is terminated and its exit
  -- confirmed (sys.terminate) before anyone may roll back. When its exit cannot be established, the writer may
  -- still run: the handle is recorded in the RAM marker and the error carries unresolved=true. transaction.attempt
  -- then leaves the journal APPLYING (no rollback), and rollback.rollback refuses (WRITER-UNRESOLVED) while
  -- B.writer_unresolved() still sees no exit status, so a late `uci commit` can never land after a restore.
  B.UNRESOLVED_MARKER='writer-unresolved'
  -- R4-01: the ownership record of a dispatched writer goes to flash (durable write) BEFORE the writer starts and is
  -- removed only once its exit is established. A record that cannot be written means no writer starts. Recovery
  -- consults the record: while it exists, the writer is unresolved unless its status file (the RAM marker or the
  -- record names it) proves its exit, or the record is from another boot (no writer survives a reboot). A record or
  -- marker that cannot be read back, or cannot be parsed, is never read as 'no unresolved writer'.
  B.WRITER_RECORD='writer-pending.json'
  B.BOOT_ID='/proc/sys/kernel/random/boot_id'
  local function marker_path() return (env and env.runtime or sys.RUNTIME)..'/'..B.UNRESOLVED_MARKER end
  local function record_path() return (env and (env.persist or env.runtime) or sys.RUNTIME)..'/'..B.WRITER_RECORD end
  local function boot_id()
    local ok,text=pcall(sys.read,B.BOOT_ID,256)
    if not ok or type(text)~='string' then return '' end
    return string.match(text,'^%s*(.-)%s*$')
  end
  local function record_writer(argv)
    local status=(env and env.runtime or sys.RUNTIME)..'/.spawn-'..canon.unique()..'.status'
    local record=canon.encode(canon.object({argv=canon.array(argv),status=status,boot_id=boot_id(),time=canon.float(sys.wall())}))
    local ok=pcall(sys.write_atomic,record_path(),record)
    if not ok then
      pcall(function() require('durable').log('WRITER-RECORD-FAILED: the writer ownership record could not be saved, no command started') end)
      refuse('COMMAND-FAILED')
    end
    return status
  end
  local function writer_done() pcall(sys.remove,record_path());pcall(sys.remove,marker_path()) end
  local function unresolved(handle)
    pcall(sys.write_private,marker_path(),tostring(handle))
    error(setmetatable({code='WRITER-UNRESOLVED',unresolved=true,handle=handle},ctl.Refused),0)
  end
  -- the awaited exit status of a spawned writer: nil never leaves this function
  local function await_writer(handle,seconds)
    local rc=sys.wait(handle,seconds)
    if rc==nil then
      local confirmed=type(sys.terminate)=='function' and sys.terminate(handle,seconds) or false
      B.invalidate()
      if not confirmed then unresolved(handle) end
      writer_done()
      refuse('COMMAND-FAILED')
    end
    B.invalidate()
    writer_done()
    return rc
  end
  B.await_writer=await_writer
  -- true while a recorded writer's exit is still unknown (record and marker are dropped once its exit is established)
  function B.writer_unresolved()
    local rok,record=pcall(sys.read,record_path(),65536)
    if not rok then return true end
    local mok,marker=pcall(sys.read,marker_path(),4096)
    if not mok then return true end
    if record==nil and (marker==nil or marker=='') then return false end
    local handle=type(marker)=='string' and string.match(marker,'^%s*(.-)%s*$') or ''
    local recorded_boot=nil
    if record~=nil then
      local pok,value=pcall(canon.decode,record)
      if not pok or type(value)~='table' then return true end
      if handle=='' and type(value.status)=='string' then handle=value.status end
      if type(value.boot_id)=='string' then recorded_boot=value.boot_id end
    end
    if handle~='' and type(sys.finished)=='function' and sys.finished(handle) then writer_done();return false end
    if recorded_boot~=nil and recorded_boot~='' then
      local now=boot_id()
      if now~='' and now~=recorded_boot then writer_done();return false end
    end
    return true
  end
  local function uci_dispatch(argv)
    return function()
      local status=record_writer(argv)
      local handle=sys.spawn(argv,{timeout=UCI_TIMEOUT,status=status})
      if not handle then writer_done();refuse('COMMAND-FAILED') end
      return function()
        local rc=await_writer(handle,UCI_TIMEOUT+5)
        if rc~=0 then refuse('COMMAND-FAILED') end
      end
    end
  end

  function B.forward_dispatch(argv,revision,timeout)
    local handle
    env.run.lock(function()
      require('transaction').require_control_revision(env,revision)
      local status=record_writer(argv)
      handle=sys.spawn(argv,{timeout=timeout,status=status})
      if not handle then writer_done() end
    end,env.runtime)
    if not handle then refuse('COMMAND-FAILED') end
    local rc=await_writer(handle,(timeout or 5)+5)
    if rc~=0 then refuse('COMMAND-FAILED') end
  end
  -- F-24 / D11: the pair network write (net.set_disabled) as a bounded child, like Python's 8 s subprocess.run of
  -- NETWORK_WRITE: the writer record on flash first, the spawn under the control lock with pair_auto's own revision
  -- check (CONTROL-REVISION-STALE) - or without the lock when no revision is given, as in Python - and the wait
  -- outside the lock, through await_writer (confirmed termination or WRITER-UNRESOLVED). A non-zero exit is
  -- COMMAND-FAILED; the caller maps it to its own code.
  function B.network_dispatch(argv,revision,timeout)
    local handle
    local function start()
      local status=record_writer(argv)
      handle=sys.spawn(argv,{timeout=timeout,status=status})
      if not handle then writer_done() end
    end
    if revision==nil then start()
    else
      env.run.lock(function()
        if ctl.revision_locked(env)~=revision then value_error('CONTROL-REVISION-STALE') end
        start()
      end,env.runtime)
    end
    if not handle then refuse('COMMAND-FAILED') end
    local rc=await_writer(handle,(timeout or 5)+5)
    if rc~=0 then refuse('COMMAND-FAILED') end
  end

  function B.reorder(order,before_write,write_command)
    local sections=policy_row().value.sections
    local current=identity.policy_order(sections,B.process_bindings)
    local want={};for _,x in ipairs(order) do want[x]=true end
    local have={};for _,x in ipairs(current) do have[x]=true end
    local same=#order==#current
    for k in pairs(want) do if not have[k] then same=false end end
    for k in pairs(have) do if not want[k] then same=false end end
    if not same then refuse('POLICY-IDENTITY-CHANGED') end
    local fingerprint=identity.policy_hash(sections,B.process_bindings)
    local expected={};for i,x in ipairs(current) do expected[i]=x end
    local moved=false
    for index,identifier in ipairs(order) do
      if expected[index]~=identifier then
        local live=policy_row().value.sections
        local lo,lh=order_of(live,B.process_bindings)
        if lh~=fingerprint or not same_list(lo,expected) then refuse('POLICY-IDENTITY-CHANGED') end
        local names={}
        for _,s in ipairs(live) do names[identity.section_id(s,B.process_bindings)]=s['.name'] end
        local section=names[identifier]
        if not safe_section(section) then refuse('UNSAFE-SECTION') end
        if before_write then before_write() end
        local position=string.format('%d',index-1)
        run_write(write_command,'uci',uci_dispatch({'uci','reorder','route_policy.'..section..'='..position}),
          {op='reorder',section=section,index=index-1})
        for i=#expected,1,-1 do if expected[i]==identifier then table.remove(expected,i) end end
        table.insert(expected,index,identifier);moved=true
        local o,h=B.order()
        if not same_list(o,expected) or h~=fingerprint then refuse('POLICY-REORDER-UNVERIFIED') end
      end
    end
    if moved then
      local o,h=B.order()
      if not same_list(o,order) or h~=fingerprint then refuse('POLICY-IDENTITY-CHANGED') end
      if before_write then before_write() end
      run_write(write_command,'uci',uci_dispatch({'uci','commit','route_policy'}),{op='commit'})
    end
    local o,h=B.order()
    if not same_list(o,order) or h~=fingerprint then refuse('POLICY-REORDER-UNVERIFIED') end
  end
  -- the restore commit of rollback/recovery: synchronous, bounded by the same timeout (F-23)
  function B.uci_commit() sys.command({'uci','commit','route_policy'},{timeout=UCI_TIMEOUT});B.invalidate() end

  -- process_policy.synchronization_script, run in this process: CAS of the two derived gl_process_vpn fields
  local function synchronize(system,first)
    local stage=sys.RUNTIME..'/homensai-process-'..sys.unique()
    if not sys.mkdir(stage,448) then refuse('COMMAND-FAILED') end
    local ok=pcall(function()
      local base=sys.uci_cursor()
      if not base then error('uci') end
      local pending=base:changes('route_policy');assert(not pending or next(pending)==nil,'pending')
      local c=sys.uci_cursor('/etc/config',stage)
      local s=c:get_all('route_policy','gl_process_vpn')
      assert(s and s['.type']=='rule_process' and s.enabled=='1' and s.from_type=='process_gid','identity')
      assert(s.via==system.via and s.mark==system.mark,'changed')
      local found=nil
      c:foreach('route_policy','rule',function(r) if not found and r.enabled=='1' and r.via~='novpn' then found=r end end)
      assert(found and found.via==first.via and found.mark==first.mark,'order')
      assert(c:set('route_policy','gl_process_vpn','via',found.via))
      assert(c:set('route_policy','gl_process_vpn','mark',found.mark))
      assert(c:save('route_policy'));assert(c:commit('route_policy'))
      local fresh=sys.uci_cursor('/etc/config',stage)
      assert(fresh:get('route_policy','gl_process_vpn','via')==found.via and fresh:get('route_policy','gl_process_vpn','mark')==found.mark,'readback')
    end)
    for _,name in ipairs(sys.dir(stage) or {}) do sys.remove(stage..'/'..name) end
    sys.rmdir(stage)
    if not ok then refuse('COMMAND-FAILED') end
  end

  function B.fast_switch_enabled()
    local text=sys.read('/etc/config/homensai_vpn')
    if not text then return false end
    return not require('uci_text').off(text,'fast_switch')  -- a12-13 CR-07: any quoting, main section
  end

  -- a12-66 (private/fix-a1266/SWITCH-FIX.ru.md): the owner setting «быстрый переход без ожидания GL» (option switch_nowait, default on;
  -- inventory main.switch_nowait). Without the config file: off, as fast_switch_enabled.
  function B.switch_nowait_enabled()
    local text=sys.read('/etc/config/homensai_vpn')
    if not text then return false end
    return not require('uci_text').off(text,'switch_nowait')
  end
  -- a12-66: set by transaction.apply_steps only around the writes of a no-wait pair switch; every other apply() (rollback, live rescue,
  -- kernel repair, boot) keeps the two-tunnel fast path or the vendor rebuild exactly as before
  B.fast_lanes=false
  -- a12-71 (B2): apply() with the direct write of the lane layout allowed or not, the flag never outliving the call (the restore of a pair:
  -- rollback, rescue, held fallback, recovery; rollback.pair_apply decides by switch_nowait.restore_lanes). Python: Linux.apply_lanes
  function B.apply_lanes(write_command,lanes)
    local previous=B.fast_lanes
    B.fast_lanes=lanes==true
    local ok,err=pcall(B.apply,write_command)
    B.fast_lanes=previous==true
    if not ok then error(err,0) end
  end
  -- the rules of the direct write: the two-tunnel layout as before; with lanes=true and only the lane rules above the pair in the way
  -- (FAST-RULES), the same rules with those lanes left out. Returns rules, skip (nil for the two-tunnel layout).
  local function fast_rules(run,lanes)
    local is=require('instant_switch')
    local ok,rules=pcall(is.read_rules,run)
    if ok then return rules,nil end
    if not (lanes==true and fp.is_unsupported(rules) and rules.code=='FAST-RULES') then error(rules,0) end
    local lok,skip=pcall(B.lane_tunnels)
    if not lok or type(skip)~='table' or next(skip)==nil then error(rules,0) end
    return is.read_rules(run,skip),skip
  end
  local function fast_plan(rules,snapshot,skip)
    if skip then return kernel.prepare_lanes(rules,snapshot,skip) end
    return kernel.prepare(rules,snapshot)
  end
  local function count_of(set) local n=0;for _ in pairs(set or {}) do n=n+1 end;return n end
  function B.apply_fast(write,lanes)
    local run=require('runner')
    local rules,skip=fast_rules(run,lanes==true)
    local before=kernel.snapshot(run.capture('iptables_save'))
    local plan=fast_plan(rules,before,skip)
    if not plan.changed then return {used=true,changed=false,lanes=count_of(skip)} end
    local started=sys.clock()
    run_write(write,'kernel',function() run.restore(plan.payload) end,{op='kernel'})
    local swap_ms=math.floor((sys.clock()-started)*10000+0.5)/10
    local after=kernel.snapshot(run.capture('iptables_save'))
    if skip then kernel.verify_lanes(rules,after,skip) else kernel.verify(rules,after) end
    pcall(run.conntrack_delete,plan.old_mark)
    return {used=true,changed=true,swap_ms=swap_ms,lanes=count_of(skip)}
  end
  -- a12-66: read-only - would apply() take the direct kernel write now (MT3000, fast_switch on, the live rules and graph plan; lanes=true
  -- also the lane layout)? true, or false and the reason code. Never writes.
  function B.fast_ready(lanes)
    if detect()~='mt3000' then return false,'FAST-PLATFORM' end
    if not B.fast_switch_enabled() then return false,'FAST-SWITCH-OFF' end
    local ok,err=pcall(function()
      local run=require('runner')
      local rules,skip=fast_rules(run,lanes==true)
      fast_plan(rules,kernel.snapshot(run.capture('iptables_save')),skip)
    end)
    if ok then return true end
    return false,code_of(err) or 'FAST-PATH-UNVERIFIED'
  end
  -- a12-66: has the kernel left the committed UCI order of the pair (GL rebuilt the graph from an order read before our commit)?
  -- true / false, nil when the graph cannot be planned now (GL mid-rebuild: the attestation decides). Read-only.
  function B.fast_drift(lanes)
    local ok,changed=pcall(function()
      local run=require('runner')
      local rules,skip=fast_rules(run,lanes==true)
      return fast_plan(rules,kernel.snapshot(run.capture('iptables_save')),skip).changed
    end)
    if not ok then return nil end
    return changed==true
  end
  -- a12-66: put the pair's jumps back in the committed order (the same direct write; the LAN DNS mark follows). write: the fenced writer
  function B.fast_reassert(write,lanes)
    local result=B.apply_fast(write,lanes)
    B.invalidate()
    if B.dns_mark_sync then pcall(function() B.dns_mark=B.dns_mark_sync() end) end
    return result
  end

  -- a12-6 (MT3000 plug P3): after a cold boot of the prepared router the stock route-policy graph is missing (rtp2.sh exits
  -- without the stock vpn-client boot marker). true only on the MT3000 with a wholly unrouted kernel (no TUNNEL chain, no LAN
  -- mark: nothing to overwrite) and a free vendor lock. Read-only. Python: Linux.boot_kernel_unrouted.
  function B.boot_kernel_unrouted()
    if detect()~='mt3000' then return false end
    local ok,unrouted=pcall(function() return attest.unrouted(mangle_text()) end)
    return ok and unrouted==true and not platform.rtp_lock_busy(sys)
  end
  -- the stock rebuild of the committed order: the stock boot prefix again, then apply() (rtp2.sh on a missing graph)
  function B.boot_rebuild()
    if not pcall(platform.rtp_recovery_prefix,sys) then refuse('RTP-BOOT-PRECONDITION-UNVERIFIED') end
    B.apply()
  end
  -- a12-9 early carry (Python: Linux.carry_view / carry_swap): read-only view of the saved order and the kernel's two tunnel jumps, and ONE
  -- atomic iptables-restore of ROUTE_POLICY with the two jumps swapped. Volatile: no UCI, no rtp2.sh. The pairing profile<->tunnel is positional
  -- (B.order() identifiers with the enabled rule tunnel_ids of /etc/config/route_policy in file order); anything but two of each refuses.
  local function carry_read()
    if detect()~='mt3000' then refuse('BOOT-CARRY-PLATFORM') end
    local cp=require('carry_policy')
    local uci=sys.read('/etc/config/route_policy')
    local tunnels=cp.rules(uci)
    local mangle=mangle_text()
    local first=tunnels and cp.kernel_first(mangle,tunnels) or nil
    local skip=nil
    if not first then
      -- a12-56 O1: lane rules above the pair add rules / jumps of their own; only they are left out, the pair stays exact
      skip=B.lane_tunnels()
      if next(skip)==nil then refuse('BOOT-CARRY-GRAPH') end
      tunnels=cp.rules(uci,skip)
      first=tunnels and cp.kernel_first(mangle,tunnels,skip) or nil
      if not first then refuse('BOOT-CARRY-GRAPH') end
    end
    -- review a12-9: the profile of each tunnel by its rule (via = the profile's interface), never by position in the policy order
    -- (B.order() lists every policy section id): the pair's two enabled rules in UCI order must be exactly the saved tunnel order
    local data=B.policy()
    local selection=identity.choose(data,B.inventory().profiles)
    local by_via={}
    for _,role in ipairs({'source','target'}) do by_via[selection[role].interface]=selection[role].id end
    local identifiers,ids={},{}
    for _,s in ipairs(data.sections) do
      if s['.type']=='rule' and s.enabled=='1' and by_via[s.via]~=nil then identifiers[#identifiers+1]=by_via[s.via];ids[#ids+1]=tostring(s.tunnel_id) end
    end
    if #identifiers~=2 or identifiers[1]==identifiers[2] or ids[1]~=tunnels[1] or ids[2]~=tunnels[2] then refuse('BOOT-CARRY-ORDER') end
    return {profiles={identifiers[1],identifiers[2]},tunnels={tunnels[1],tunnels[2]},kernel_first=first},mangle,skip
  end
  -- a12-56 O1 (Python: Linux._lane_tunnels): {tunnel_id=true} of the enabled constrained rules above the pair's first rule
  function B.lane_tunnels()
    local data=B.policy()
    local selection=identity.choose(data,B.inventory().profiles)
    local vias={}
    for _,role in ipairs({'source','target'}) do vias[selection[role].interface]=true end
    local rows={}
    for _,s in ipairs(data.sections) do if s['.type']=='rule' then rows[#rows+1]=s end end
    local first
    for i,s in ipairs(rows) do if s.enabled=='1' and vias[s.via] then first=i;break end end
    local out={}
    if not first then return out end
    for i=1,first-1 do
      local s=rows[i]
      if s.enabled=='1' and not vias[s.via] and s.tunnel_id~=nil and identity.lane_constrained(s) then out[tostring(s.tunnel_id)]=true end
    end
    return out
  end
  -- a12-57 W1: transaction.lane_budget for this router's lane tunnels (Python: Linux.lane_budget); the plain pair numbers when none stand
  function B.lane_budget()
    local ok,tunnels=pcall(B.lane_tunnels)
    local count=0
    if ok and type(tunnels)=='table' then for _ in pairs(tunnels) do count=count+1 end end
    return require('transaction').lane_budget(count)
  end
  -- a12-57 W1c (Python: native_switch._source_restarted_only): the measured pair differs from the selection ONLY in the source's
  -- vendor generation / kernel binding (GL restarted the failed source) - same id, protocol, interface, vendor tunnel - and the
  -- digest of (the selection's source, the measured target) equals the selection's vendor_identity.
  function B.source_restarted_only(current,selection)
    local ok,result=pcall(function()
      local old,new=selection.source,current.source
      for _,key in ipairs({'id','protocol','interface','vendor_tunnel_id'}) do if not eq(new[key],old[key]) then return false end end
      local sp=identity.profile_identity(old)
      local tp=identity.profile_identity(current.target)
      if not sp or not tp then return false end
      local proof=canon.object({})
      proof.source=canon.object({profile=sp,kernel=old.kernel_binding})
      proof.target=canon.object({profile=tp,kernel=current.target.kernel_binding})
      return digest(proof)==selection.vendor_identity
    end)
    return ok and result==true
  end
  function B.carry_view() return (carry_read()) end
  function B.carry_swap(first)
    local cp=require('carry_policy')
    local view,mangle,skip=carry_read()
    local index=first==view.profiles[1] and 1 or (first==view.profiles[2] and 2 or nil)
    if not index then refuse('BOOT-CARRY-PROFILE') end
    if platform.rtp_lock_busy(sys) then refuse('VENDOR-WORKER-BUSY') end
    local want={view.tunnels[index],view.tunnels[3-index]}
    local plan=cp.plan(mangle,want,skip)
    if not plan then refuse('BOOT-CARRY-GRAPH') end
    if not plan.changed then return {changed=false,first=want[1]} end
    local run=require('runner')
    if not pcall(run.restore,plan.payload) then refuse('COMMAND-FAILED') end
    local after=cp.plan(mangle_text(),want,skip)
    if not after or after.changed then refuse('BOOT-CARRY-UNVERIFIED') end
    pcall(run.conntrack_delete,plan.old_mark)
    if B.dns_mark_sync then pcall(B.dns_mark_sync) end  -- review a12-9: LAN DNS follows the new first jump (as apply does)
    return {changed=true,first=want[1]}
  end
  -- a12-10 early carry (Python: Linux.carry_platform / carry_pair / tunnel_up / carry_build). Read-only helpers and the stock graph build without
  -- any wait: the caller (pair.early_carry) decides; GL's killswitch keeps the LAN VPN-only whatever the state of the tunnels.
  function B.carry_platform()
    local ok,detected=pcall(detect)
    return ok and detected=='mt3000'
  end
  -- the pair's two profiles in the saved (UCI rule) order: {{id=,interface=},{id=,interface=}}; no kernel read
  function B.carry_pair()
    local data=B.policy()
    local selection=identity.choose(data,B.inventory().profiles)
    local by_via={}
    for _,role in ipairs({'source','target'}) do by_via[selection[role].interface]=selection[role].id end
    local out={}
    for _,s in ipairs(data.sections) do
      if s['.type']=='rule' and s.enabled=='1' and by_via[s.via]~=nil then out[#out+1]={id=by_via[s.via],interface=s.via} end
    end
    if #out~=2 or out[1].interface==out[2].interface then refuse('BOOT-CARRY-ORDER') end
    return out
  end
  -- netifd says the interface of the profile is up (read-only; false on any error)
  function B.tunnel_up(profile)
    local ok,up=pcall(function()
      local interface=type(profile)=='table' and profile.interface or nil
      if type(interface)~='string' or not string.match(interface,'^[%w_]+$') then return false end
      local handle=io.popen('ubus -t 3 call network.interface.'..interface..' status 2>/dev/null')
      if not handle then return false end
      local text=handle:read('*a')
      handle:close()
      return type(text)=='string' and string.find(text,'"up":%s*true')~=nil
    end)
    return ok and up==true
  end
  -- a12-19 C (read-only): seconds netifd reports the profile's interface up (status 'uptime'), or nil. Python: Linux.tunnel_uptime
  function B.tunnel_uptime(profile)
    local ok,age=pcall(function()
      local interface=type(profile)=='table' and profile.interface or nil
      if type(interface)~='string' or not string.match(interface,'^[%w_]+$') then return nil end
      local handle=io.popen('ubus -t 3 call network.interface.'..interface..' status 2>/dev/null')
      if not handle then return nil end
      local text=handle:read('*a')
      handle:close()
      if type(text)~='string' or string.find(text,'"up":%s*true')==nil then return nil end
      local value=string.match(text,'"uptime":%s*(%d+)')
      return value and tonumber(value) or nil
    end)
    if ok and type(age)=='number' then return age end
    return nil
  end
  -- boot-B: start ONE pair client that netifd reports stopped (`ubus call network.interface.<if> up`: never the down+up of ifup, so a
  -- client already up or connecting is never restarted) and that the owner has enabled (network.<if>.disabled '0'). No UCI or flash
  -- write. true when dispatched; false when not allowed or on any error. Python: Linux.tunnel_start
  function B.tunnel_start(profile)
    local ok,done=pcall(function()
      local interface=type(profile)=='table' and profile.interface or nil
      if type(interface)~='string' or #interface>14 then return false end
      if not (string.match(interface,'^wgclient[1-9]%d?%d?%d?$') or string.match(interface,'^ovpnclient[1-9]%d?%d?%d?$')) then return false end
      local function read(cmd)
        local handle=io.popen(cmd..' 2>/dev/null')
        if not handle then return nil end
        local text=handle:read('*a');handle:close()
        return text
      end
      local disabled=read('uci -q get network.'..interface..'.disabled')
      if type(disabled)~='string' or string.match(disabled,'^%s*(.-)%s*$')~='0' then return false end
      local status=read('ubus -t 3 call network.interface.'..interface..' status')
      if type(status)~='string' or not string.find(status,'"up":%s*false') or string.find(status,'"pending":%s*true')
         or string.find(status,'"available":%s*false') then return false end
      local rc=read('ubus -t 3 call network.interface.'..interface..' up >/dev/null; echo $?')
      return type(rc)=='string' and string.match(rc,'^%s*(.-)%s*$')=='0'
    end)
    return ok and done==true
  end
  -- the stock graph of the committed order on a wholly unrouted kernel: recovery prefix + ONE rtp2.sh, no wait_quiet, no synchronization,
  -- no attestation. false = nothing to build (kernel not unrouted); refused VENDOR-WORKER-BUSY when the vendor lock is busy at this instant
  function B.carry_build()
    if detect()~='mt3000' then refuse('BOOT-CARRY-PLATFORM') end
    local ok,unrouted=pcall(function() return attest.unrouted(mangle_text()) end)
    if not (ok and unrouted==true) then return false end
    if platform.rtp_lock_busy(sys) then refuse('VENDOR-WORKER-BUSY') end
    if not pcall(platform.rtp_recovery_prefix,sys) then refuse('RTP-BOOT-PRECONDITION-UNVERIFIED') end
    run_write(nil,'rtp',function(timeout)
      timeout=timeout or M.RTP_TIMEOUT
      local handle=sys.spawn({'/usr/bin/rtp2.sh','not_reload_network'},{timeout=timeout})
      if not handle then refuse('COMMAND-FAILED') end
      return function()
        local rc=await_writer(handle,timeout+5)
        if rc~=0 then refuse('COMMAND-FAILED') end
      end
    end,{op='rtp'})
    return true
  end
  -- a12-11 OWN early carry (Python: Linux.tunnel_device / own_install / own_remove / own_present / own_ready; module own_carry):
  -- volatile ip rule prio 5000 'iif br-lan lookup 5100' (a12-20: always our table, default dev + blackhole default) + chains HOMENSAI_CARRY_FWD / HOMENSAI_CARRY_NAT
  -- (no '!fw3' comment: fw3 reloads keep them). Never a route via the WAN, nothing for IPv6, nothing on flash.
  local own=require('own_carry')
  function B.tunnel_device(profile)
    local ok,dev=pcall(function()
      local interface=type(profile)=='table' and profile.interface or nil
      if type(interface)~='string' or not string.match(interface,'^[%w_]+$') then return nil end
      local handle=io.popen('ubus -t 3 call network.interface.'..interface..' status 2>/dev/null')
      if not handle then return nil end
      local text=handle:read('*a')
      handle:close()
      if type(text)~='string' then return nil end
      return string.match(text,'"l3_device":%s*"([%w_%.%-]+)"')
    end)
    if ok and own.valid_dev(dev) then return dev end
    return nil
  end
  -- a12-22 WireGuard endpoint seed (module wg_seed; Python: Linux.wg_profile / wg_peer / wg_kick / resolve / dns_reload / seed_contract /
  -- tunnel_restart / wan_up). Read-only except wg_kick (runtime peer re-create from the device's own live config), dns_reload (SIGHUP)
  -- and tunnel_restart (netifd down+up of a wgclient interface). No UCI write, no flash write, never a key in a log.
  local function trimmed(rc,out) if rc==0 and type(out)=='string' then return (string.match(out,'^%s*(.-)%s*$')) end;return nil end
  function B.wg_profile(profile)
    local wgs=require('wg_seed')
    local ok,prof=pcall(function()
      local interface=type(profile)=='table' and profile.interface or nil
      local ident=type(profile)=='table' and profile.id or nil
      if type(interface)~='string' or #interface>12 or not string.match(interface,'^wgclient[1-9]%d*$') then return nil end
      if type(ident)~='string' or #ident>24 or not string.match(ident,'^wireguard:peer_%d+$') then return nil end
      local section=string.sub(ident,11)
      if trimmed(sys.exec({'uci','-q','get','network.'..interface..'.config'},{timeout=5}))~=section then return nil end
      local host,port=wgs.endpoint(trimmed(sys.exec({'uci','-q','get','wireguard.'..section..'.end_point'},{timeout=5})))
      local pub=trimmed(sys.exec({'uci','-q','get','wireguard.'..section..'.public_key'},{timeout=5}))
      if host==nil or not wgs.valid_pub(pub) then return nil end
      return {host=host,port=port,pub=pub}
    end)
    if ok then return prof end
    return nil
  end
  function B.wg_peer(dev)
    local wgs=require('wg_seed')
    local ok,peer=pcall(function()
      if not wgs.valid_dev(dev) then return nil end
      local rc1,endpoints=sys.exec({'wg','show',dev,'endpoints'},{timeout=5})
      local rc2,handshakes=sys.exec({'wg','show',dev,'latest-handshakes'},{timeout=5})
      if rc1~=0 or rc2~=0 then return nil end
      return wgs.parse_peer(endpoints,handshakes)
    end)
    if ok then return peer end
    return nil
  end
  function B.wg_kick(dev,pub)
    local wgs=require('wg_seed')
    local ok,done=pcall(function()
      if not wgs.valid_dev(dev) or not wgs.valid_pub(pub) or type(sys.exec_stdin)~='function' then return false end
      local rc,conf=sys.exec({'wg','showconf',dev},{timeout=5})  -- holds the private key: memory only, never logged or stored
      if rc~=0 or not wgs.conf_ok(conf,pub) then return false end
      return sys.exec_stdin({'wg','setconf',dev,'/dev/stdin'},conf)==true
    end)
    return ok and done==true
  end
  function B.resolve(host,seconds)
    local wgs=require('wg_seed')
    local ok,answer=pcall(function()
      if not wgs.valid_host(host) then return nil end
      local rc,out=sys.exec({'nslookup',host,'127.0.0.1'},{timeout=math.max(1,math.floor(tonumber(seconds) or 2)),max=65536})
      if rc==124 or rc==255 then return nil end
      return wgs.parse_nslookup(out)
    end)
    if ok then return answer end
    return nil
  end
  function B.dns_reload()
    local ok,rc=pcall(sys.exec,{'killall','-HUP','dnsmasq'},{timeout=5})
    return ok and rc==0
  end
  function B.seed_contract()
    local wgs=require('wg_seed')
    local ok,good=pcall(function()
      local st=sys.stat('/tmp/hosts')
      if not st or st.type~='dir' then return false end
      local resolv=sys.read('/etc/resolv.conf',65536)
      local configs={}
      local names=sys.dir('/var/etc') or {}
      table.sort(names)
      for _,name in ipairs(names) do
        if string.sub(name,1,12)=='dnsmasq.conf' and #configs<8 then configs[#configs+1]=sys.read('/var/etc/'..name,262144) end
      end
      return wgs.contract_ok(resolv,configs)
    end)
    return ok and good==true
  end
  function B.tunnel_restart(profile)
    local ok,done=pcall(function()
      local interface=type(profile)=='table' and profile.interface or nil
      if type(interface)~='string' or #interface>12 or not string.match(interface,'^wgclient[1-9]%d*$') then return false end
      sys.exec({'ubus','-t','3','call','network.interface.'..interface,'down'},{timeout=5})
      for _=1,2 do
        if sys.exec({'ubus','-t','3','call','network.interface.'..interface,'up'},{timeout=5})==0 then return true end
      end
      return false
    end)
    return ok and done==true
  end
  function B.wan_up()
    local ok,up=pcall(function()
      local rc,out=sys.exec({'ubus','-t','3','call','network.interface','dump'},{timeout=5})
      if rc~=0 then return false end
      local dump=canon.decode(out)
      local rows=type(dump)=='table' and dump.interface or nil
      for _,row in ipairs(type(rows)=='table' and rows or {}) do
        local name=type(row)=='table' and row.interface or nil
        if type(name)=='string' and (name=='wan' or name=='wwan' or string.match(name,'^wan%d+$')) and row.up==true then return true end
      end
      return false
    end)
    return ok and up==true
  end
  -- a12-26 A: the devices of the OTHER pair tunnels netifd reports up (own_carry's DNS cache asks through them too); {} on any error.
  -- Python: Linux._carry_others
  local function carry_others(dev)
    local out={}
    pcall(function()
      for _,m in ipairs(B.carry_pair()) do
        if B.tunnel_up(m)==true then
          local d=B.tunnel_device(m)
          if own.valid_dev(d) and d~=dev then out[#out+1]=d end
        end
      end
    end)
    return out
  end
  function B.own_install(dev)
    if detect()~='mt3000' then refuse('BOOT-CARRY-PLATFORM') end
    -- a12-33: pair_own sets B.own_dns_mode from the carry marker: 'off' = handed to the router's resolver, 'server' = the redirect to
    -- own.DNS_SERVER without the cache, else the cache. Python: Linux.own_install
    local mode=B.own_dns_mode
    local cache={others=carry_others(dev)}
    if mode=='server' then cache=nil end
    if not B.own_window then
      -- a12-46 (router -45: the window opened at session-starting, 195 s, and missed the 170 s DNS gap): the gated takeover journal
      -- window opens at the first own-carry step (once per process; window_start is once per boot). Python: Linux.own_install
      B.own_window=true
      pcall(function() require('takeover_journal').window_start('own-carry') end)
    end
    local t,code=own.install(dev,own.exec,require('runner').RUNTIME,cache,mode~='off')
    if t==nil then refuse(code or 'OWN-CARRY-FAILED') end
    return t
  end
  function B.own_remove()
    local ok,removed=pcall(own.remove,own.exec,require('runner').RUNTIME)
    return ok and removed==true
  end
  -- a12-33: the DNS hand-over of the own carry. Python: Linux.own_dns_counters / gl_dns_started / gl_dns_proof / own_dns_release /
  -- own_dns_server
  function B.own_dns_counters()
    local ok,res=pcall(function()
      local rn,nat=own.exec({'iptables-save','-c','-t','nat'})
      local rf,filt=own.exec({'iptables-save','-c','-t','filter'})
      if rn~=0 or rf~=0 then return nil end
      return own.dns_counters(nat,filt)
    end)
    if ok then return res end
    return nil
  end
  function B.gl_dns_started()
    local ok,res=pcall(own.gl_dns_started)
    if ok then return res end
    return nil
  end
  function B.gl_dns_live()  -- a12-48 (H3, read-only). Python: Linux.gl_dns_live
    local ok,res=pcall(own.gl_dns_live)
    if ok then return res end
    return nil
  end
  function B.gl_dns_proof(quick)  -- a12-41: quick = one ask bounded by own.DNS_POLL_PROOF_SECONDS. Python: Linux.gl_dns_proof
    local x=own.exec
    if quick then x=function(argv) return own.exec(argv,own.DNS_POLL_PROOF_SECONDS) end end
    local ok,res=pcall(own.gl_dns_proof,x)
    return ok and res==true
  end
  function B.own_dns_release()
    local ok,res=pcall(own.dns_release,own.exec,require('runner').RUNTIME)
    return ok and res==true
  end
  function B.own_dns_server()
    local ok,res=pcall(own.dns_server,own.exec,require('runner').RUNTIME)
    return ok and res==true
  end
  function B.own_present()
    local ok,present=pcall(own.present,own.exec,require('runner').RUNTIME)
    return ok and present==true
  end
  -- GL's own path for dev is complete (route table + fwmark rule + fw3 lan->zone forward + MASQUERADE) and the vendor worker idle;
  -- a12-20: and proven for the LAN (GL's mark routed out of dev, the router's LAN resolver answers: own_carry.ready)
  function B.own_ready(dev)
    if platform.rtp_lock_busy(sys) then return false end
    local ok,ready=pcall(own.ready,dev,own.exec)
    return ok and ready==true
  end
  function B.apply(write_command)
    local detected=detect()
    if detected=='mt3000' then
      if not pcall(platform.rtp_ready,sys) then refuse('RTP-BOOT-PRECONDITION-UNVERIFIED') end
    end
    local sections=policy_row().value.sections
    local bindings=B.process_bindings
    local need=false
    if bindings~=nil then
      local aok,applied=pcall(identity.applied,sections,bindings)
      if not aok then refuse('POLICY-IDENTITY-CHANGED') end
      if not applied then
        local system,first=identity.system_of(sections),identity.first_vpn_rule(sections)
        local mok,first_mark=pcall(identity.mark,first and first.mark)
        if not system or not identity.recognizes(system,bindings) or not first or type(first.via)~='string' or bindings[first.via]==nil
           or not mok or first_mark~=bindings[first.via] then refuse('POLICY-IDENTITY-CHANGED') end
        need={system={via=system.via,mark=system.mark},first={via=first.via,mark=first.mark}}
      end
    end
    if need then run_write(write_command,'uci',function() synchronize(need.system,need.first) end,{op='sync'}) end
    B.fast_path=nil
    if detected=='mt3000' and B.fast_switch_enabled() then
      local ok,result=pcall(B.apply_fast,write_command,B.fast_lanes==true)
      if ok then B.fast_path=result
      elseif fp.is_unsupported(result) then B.fast_path={used=false,reason=result.code}
      else error(result,0) end
    end
    local used=B.fast_path and B.fast_path.used
    -- a12-41 (Nano round 10 F2/F3): which writer rewrote the kernel graph (fast restore, or rtp2.sh with its dnsmasq restart). Python: apply
    pcall(function() require('takeover_journal').event('apply',{fast=used and 1 or 0,reason=B.fast_path and B.fast_path.reason or '-',
      lanes=B.fast_path and B.fast_path.lanes or 0}) end)
    local lane_rtp,lane_quiet
    if not used then lane_rtp,lane_quiet=B.lane_budget() end
    if not used then
      run_write(write_command,'rtp',function(timeout)
        timeout=timeout or lane_rtp
        local handle=sys.spawn({'/usr/bin/rtp2.sh','not_reload_network'},{timeout=timeout})
        if not handle then refuse('COMMAND-FAILED') end
        return function()
          local rc=await_writer(handle,timeout+5)
          if rc~=0 then refuse('COMMAND-FAILED') end
        end
      end,{op='rtp'})
    end
    if detected=='mt3000' and not used then
      local ok,err=pcall(platform.wait_quiet,sys,lane_quiet)
      if not ok then
        local code=type(err)=='table' and err.code or nil
        refuse((code=='VENDOR-WORKER-BUSY' or code=='VENDOR-WORKER-QUIET-UNVERIFIED') and code or 'VENDOR-WORKER-QUIET-UNVERIFIED')
      end
    end
    local vok,verified=pcall(identity.applied,policy_row().value.sections,B.process_bindings)
    if not vok or not verified then refuse('POLICY-IDENTITY-CHANGED') end
    B.dns_mark=B.dns_mark_sync()  -- LAN DNS follows the route just applied (switch, rollback, boot restore)
  end

  -- dns_mark_sync(chains): the GL dns_mark rules follow the first ROUTE_POLICY jump of the live kernel graph
  -- (dns_mark.lua). Never raises; DNS-MARK-UNVERIFIED is logged and never rolls a traffic switch back. Without
  -- /proc/dns_mark (other firmware) nothing is read: DNS-MARK-UNAVAILABLE.
  -- a12-65 F2 (C3 of the 19-21.11 marathon; Python: Linux.lane_dns_ids): {tunnel_id string=true} of every lane rule (a constrained
  -- rule with a tunnel_id whose via is not the pair's - every constrained tunnel rule when the pair cannot be told - at any place,
  -- enabled or not), or nil when there is none or the policy cannot be read (the old behaviour: the first jump). The DNS mark follows the pair, never a lane.
  function B.lane_dns_ids()
    local ok,out=pcall(function()
      local data=B.policy()
      -- a12-66 (Nano -65 p3 X3; Python: Linux.lane_dns_ids): a pair that cannot be told no longer brings back the old first jump
      -- (maybe a lane's) for every dns_mark rule: every constrained tunnel rule counts as a lane then
      -- Nano round m2 X1: only while an enabled UNconstrained tunnel rule exists (the jump the mark then follows); a constrained pair
      -- without such a rule cannot be told from a lane -> nil (the old first jump), never every pair jump skipped
      local vias,told={},false
      pcall(function()
        local selection=identity.choose(data,B.inventory().profiles)
        local v={}
        for _,role in ipairs({'source','target'}) do v[selection[role].interface]=true end
        vias=v;told=true
      end)
      local tunnel,open={},false
      for _,s in ipairs(data.sections) do
        if s['.type']=='rule' and type(s.via)=='string' and s.tunnel_id~=nil and string.find(tostring(s.tunnel_id),'^[0-9]+$') then
          tunnel[#tunnel+1]=s
          if s.enabled~='0' and not identity.lane_constrained(s) then open=true end
        end
      end
      if not told and not open then return nil end
      local ids,any={},false
      for _,s in ipairs(tunnel) do
        if not vias[s.via] and identity.lane_constrained(s) then ids[tostring(s.tunnel_id)]=true;any=true end
      end
      if not any then return nil end
      return ids
    end)
    if ok then return out end
    return nil
  end
  function B.dns_mark_sync(chains)
    local dm=require('dns_mark')
    local ok,result=pcall(function()
      if not dm.available() then return dm.sync(nil) end
      if chains==nil then chains=attest.parse(mangle_text()) end
      local lanes=B.lane_dns_ids()
      local rules=nil
      if lanes then rules={};for id in pairs(lanes) do rules['rule'..id]=true end end
      return dm.sync(dm.active_from_chains(chains,kernel.fields,lanes),{lanes=rules})
    end)
    if not ok or type(result)~='table' then result=dm.failed() end
    local warning=type(result.warning)=='string' and result.warning or nil
    if result.code==dm.UNVERIFIED or (tonumber(result.written) or 0)>0 or warning~=B.dns_mark_warning then
      require('durable').log('DNS-MARK-SYNC: active '..tostring(result.active)..' written '..tostring(result.written)
        ..' code '..tostring(result.code==NULL and 'none' or result.code)
        ..(result.kept~=nil and (' kept '..tostring(#result.kept)..' warning '..(warning or 'none')) or ''))
    end
    B.dns_mark_warning=warning  -- a12-65 F2: DNS-MARK-ON-LANE is logged once per change, not on every pass
    return result
  end
  -- The Auto supervisor's pass: only after a verified attestation of this very pass (its graph, no new read).
  function B.dns_mark_follow()
    local chains=caches.attested_chains
    if chains==nil then return nil end
    local result=B.dns_mark_sync(chains)
    B.dns_dual=B.dns_dual_follow(chains,result)
    return result
  end
  -- dns_dual_follow(chains, mark_result): LAN DNS through both tunnels (dns_dual.lua, owner option dns_dual, default
  -- off). Each GL per-tunnel dnsmasq of the pair also asks the other tunnel (server=<ip>@<device>); option off: every
  -- snippet removed. Never raises; DNS-DUAL-UNVERIFIED is logged and never touches the traffic route.
  function B.dns_dual_follow(chains,mark)
    local dd=require('dns_dual')
    local active=type(mark)=='table' and type(mark.active)=='string' and mark.active or nil
    local ok,result=pcall(dd.follow,chains,kernel.fields,{active=active})
    if not ok or type(result)~='table' then result=dd.failed() end
    if result.code==dd.UNVERIFIED or (tonumber(result.changed) or 0)>0 then require('durable').log(dd.summary(result)) end
    return result
  end
  -- dns_dual_off(): Auto released the pair (unguard): GL's own per-tunnel dnsmasq configuration again
  function B.dns_dual_off()
    local dd=require('dns_dual')
    local ok,result=pcall(dd.off)
    if not ok or type(result)~='table' then result=dd.failed() end
    if result.code==dd.UNVERIFIED or (tonumber(result.changed) or 0)>0 then require('durable').log(dd.summary(result)) end
    B.dns_dual=result
    return result
  end

  ------------------------------------------------------------------------------------------------------
  -- guard
  ------------------------------------------------------------------------------------------------------
  function B.guard_exists()
    local rc,out=sys.exec({'nft','list','table','inet',M.TABLE},{timeout=5})
    if rc==0 then
      if not string.find(out,'homensai-owned-guard',1,true) then refuse('FOREIGN-GUARD-TABLE') end
      return true
    end
    if rc~=1 then refuse('GUARD-QUERY-FAILED') end
    return false
  end
  -- a12-23 F1 (plug alpha12-21 P6): our guard as kind, devices, seconds left. kind nil: no table, or an inert one (the self-releasing
  -- element of a full or narrowed block expired); 'full': the LAN-wide block blocked_lan_<gen>; 'vpn': VPN-only on devices (a set),
  -- seconds nil when permanent, else the narrowed block's time left (narrowed_lan_<gen>). nft prints a one-element set without braces;
  -- an element with no readable expiry counts GUARD_RELEASE_SECONDS. Read-only. Python: native_switch.Linux._guard_read
  function B.guard_read()
    local rc,out=sys.exec({'nft','list','table','inet',M.TABLE},{timeout=5})
    if rc==1 then return nil end
    if rc~=0 then refuse('GUARD-QUERY-FAILED') end
    out=out or ''
    if not string.find(out,'homensai-owned-guard',1,true) then refuse('FOREIGN-GUARD-TABLE') end
    local full=string.find(out,'blocked_lan_',1,true)~=nil
    local left=nil
    if full or string.find(out,'narrowed_lan_',1,true) then
      if not string.match(out,'elements = {[^}]*"br%-lan"') then return nil end  -- the element expired: inert, nothing blocks
      local e=string.match(out,'"br%-lan" timeout %S+ expires ([%dmshd]+)') or string.match(out,'"br%-lan" expires ([%dmshd]+)')
      if e then
        left=0
        local unit={d=86400,h=3600,m=60,s=1,ms=0.001}
        for v,u in string.gmatch(e,'(%d+)(%a+)') do left=left+tonumber(v)*(unit[u] or 0) end
      else left=M.GUARD_RELEASE_SECONDS end
      if left<1 then return nil end
    end
    if full then return 'full',nil,left end
    local s=string.match(out,'oifname != (%b{})') or string.match(out,'oifname != ("[^"]+")')
    if not s then refuse('GUARD-QUERY-FAILED') end
    local set={};for d in string.gmatch(s,'"([^"]+)"') do set[d]=true end
    return 'vpn',set,left
  end
  -- nil (no guard, or an inert one), 'full' or the set {dev=true} of the VPN-only devices. Python: Linux.guard_state
  function B.guard_state()
    local kind,set=B.guard_read()
    if kind=='vpn' then return set end
    return kind
  end
  -- a12-23 F1: an existing LAN-wide block becomes VPN-only on devices, an existing VPN-only guard is extended by devices (pair tunnel
  -- devices only; LAN -> WAN and IPv6 dropped). The end stays: a narrowed full block keeps exactly the time its full block had left
  -- (narrowed_lan_<gen>, kernel timeout; the full block's release job deletes only its own blocked_lan_<gen> element, a no-op after
  -- the swap), a permanent guard stays permanent. Never installs a guard where none stands (one nft transaction deletes the old table
  -- first); with a revision dispatched under the control lock. -> the sorted list written or false. Python: Linux.guard_narrow
  function B.guard_narrow(devices,control_revision)
    if type(devices)~='table' or #devices==0 then return false end
    local kind,have,left=B.guard_read()
    if kind==nil then return false end
    local want,add={},kind=='full'
    if kind=='vpn' then for d in pairs(have) do want[d]=true end end
    for _,d in ipairs(devices) do if not want[d] then want[d]=true;add=true end end
    if not add then return false end
    local list={};for d in pairs(want) do list[#list+1]=d end;table.sort(list)
    B.guard(list,control_revision,true,left)
    return list
  end
  -- a12-41 (plug a1239 stage B, 8143: the guard table was re-created twice within 4 s while GL reloaded its firewall): true when our
  -- permanent VPN-only guard on exactly the devices of set already stands (both rules, no timed set) - the write would give the same
  -- table. Read-only; any doubt is false = written as before. Python: Linux._guard_same
  function B.guard_same(set)
    local rc,out=sys.exec({'nft','list','table','inet',M.TABLE},{timeout=5})
    if rc~=0 then return false end
    out=out or ''
    if not string.find(out,'homensai-owned-guard',1,true) or string.find(out,'blocked_lan_',1,true) or string.find(out,'narrowed_lan_',1,true) then return false end
    if not string.find(out,'iifname "br-lan" meta nfproto ipv6 drop',1,true) then return false end
    local s=string.match(out,'iifname "br%-lan" oifname != (%b{})') or string.match(out,'iifname "br%-lan" oifname != ("[^"]+")')
    if not s then return false end
    local have,n={},0
    for d in string.gmatch(s,'"([^"]+)"') do if not have[d] then have[d]=true;n=n+1 end end
    for d in pairs(set) do if not have[d] then return false end;n=n-1 end
    return n==0
  end
  -- a12-57 W3 (plug F1A, 18.11.2026; Python: Linux.active_pair_device): the l3 device of the pair profile whose rule stands first, ONLY
  -- while lane rules stand above the pair (nil otherwise: the pair without lanes is unchanged); the interface name when netifd shows no
  -- l3 device (profile down). A VPN-only guard built from devices() (up tunnels) missed the failed source: after a rollback onto it the
  -- LAN was dead until the owner's Stop. Observation-grade, never raises.
  function B.active_pair_device()
    local ok,name=pcall(function()
      if next(B.lane_tunnels())==nil then return nil end
      local data=B.policy()
      local selection=identity.choose(data,B.inventory().profiles)
      local vias={}
      for _,role in ipairs({'source','target'}) do vias[selection[role].interface]=true end
      for _,s in ipairs(data.sections) do
        if s['.type']=='rule' and s.enabled=='1' and vias[s.via] then
          local st=sys.ubus('network.interface.'..s.via,'status')
          local dev=canon.is_object(st) and st.l3_device or nil
          if type(dev)~='string' or dev=='' then dev=s.via end
          if safe_section(dev) and #dev<=15 then return dev end
          return nil
        end
      end
      return nil
    end)
    if ok then return name end
    return nil
  end
  -- a12-57 W3b (Python: Linux.lane_devices): l3 devices (the interface name when netifd shows none = lane down) of every enabled lane
  -- rule above the pair (constrained, wgclient/ovpnclient via, not the pair's). A VPN-only guard allows them up or down: wgclient2 was
  -- down while the pair switched, and every lane site stayed dead after it came back. {} without lane rules; never raises.
  -- a12-65 F3 (C5 of the 19-21.11 marathon: in BLOCKED ROLLBACK-GIVEN-UP the guard was {wgclient2, ovpnclient3} and every lane site
  -- stayed dead): the lane tunnels come from the CONFIGURATION - every lane rule (constrained, a wgclient/ovpnclient via, not the
  -- pair's) at ANY place and enabled or not (a lane apply enables the second rule of a lane later; a rollback may have moved the
  -- pair up) - never from "up now" or "above the pair now". Only VPN tunnel devices are ever added (an l3 device that is not a
  -- wgclient/ovpnclient/tun/wg device falls back to the interface name): the guard never opens LAN -> WAN.
  local function vpn_device(dev,name)
    if type(dev)=='string' and (string.find(dev,'^wgclient%d+$') or string.find(dev,'^ovpnclient%d+$') or string.find(dev,'^tun%d+$') or string.find(dev,'^wg%d+$')) then return dev end
    return name
  end
  B.vpn_device=vpn_device
  function B.lane_devices()
    local ok,out=pcall(function()
      local data=B.policy()
      local vias={}
      -- the pair is not selectable (stopped): every constrained tunnel rule is a lane (Python: the same fallback)
      local oksel,selection=pcall(function() return identity.choose(data,B.inventory().profiles) end)
      if oksel then for _,role in ipairs({'source','target'}) do vias[selection[role].interface]=true end end
      local res,seen={},{}
      for _,s in ipairs(data.sections) do
        local name=s.via
        if s['.type']=='rule' and type(name)=='string' and not vias[name] and s.tunnel_id~=nil and identity.lane_constrained(s)
           and (string.find(name,'^wgclient%d%d?%d?$') or string.find(name,'^ovpnclient%d%d?%d?$')) then
          local okst,st=pcall(sys.ubus,'network.interface.'..name,'status')  -- per rule, as the Python twin
          local dev=vpn_device(okst and canon.is_object(st) and st.l3_device or nil,name)
          if safe_section(dev) and #dev<=15 and not seen[dev] then seen[dev]=true;res[#res+1]=dev end
        end
      end
      return res
    end)
    if ok then return out end
    return {}
  end
  -- a12-65 F3: guard_repair at most every GUARD_REPAIR_SECONDS from the supervisor loop and the give-up loop (every state, not only a
  -- verified pass): a VPN-only guard of ours that misses a lane tunnel of the configuration gets it. Never raises. Python: the same.
  B.GUARD_REPAIR_SECONDS=30
  function B.guard_repair_paced()
    local now=sys.clock()
    if B.guard_repaired_at~=nil and now-B.guard_repaired_at>=0 and now-B.guard_repaired_at<B.GUARD_REPAIR_SECONDS then return false end
    B.guard_repaired_at=now
    local ok,written=pcall(B.guard_repair)
    if ok and written then
      pcall(function() require('durable').log('GUARD-LANES-REPAIRED: the VPN-only guard now allows '..table.concat(written,',')) end)
      return written
    end
    return false
  end
  -- a12-57 W3/W3b (Python: Linux.guard_extras): what a VPN-only guard of ours always allows while lane rules stand: the active pair
  -- profile and every lane tunnel ({} without lane rules).
  function B.guard_extras()
    local lanes=B.lane_devices()
    local out={}
    local seen={}
    local first=B.active_pair_device()  -- nil without lane tunnels
    if first then seen[first]=true;out[1]=first end
    for _,d in ipairs(lanes) do if not seen[d] then seen[d]=true;out[#out+1]=d end end
    return out
  end
  -- a12-57 W3/W3b (Python: Linux.guard_repair): an existing VPN-only guard of ours that misses the active pair profile's device or a lane
  -- tunnel (lane rules above the pair only) is extended by the missing ones (guard_narrow). A full block or no guard: nothing.
  -- -> the written list or false
  function B.guard_repair(control_revision)
    local extras=B.guard_extras()
    if #extras==0 then return false end
    local kind,have=B.guard_read()
    if kind~='vpn' then return false end
    local missing={}
    for _,d in ipairs(extras) do if not have[d] then missing[#missing+1]=d end end
    if #missing==0 then return false end
    return B.guard_narrow(missing,control_revision)
  end
  function B.guard(devices,control_revision,replace,expires)
    local exists=B.guard_exists()
    if replace==true and (not exists or devices==nil) then refuse('GUARD-INSTALL-FAILED') end
    local rules,generation,narrowed,ttl
    if devices~=nil then
      if #devices>0 then
        local present={}
        for _,d in ipairs(devices) do present[d]=true end
        local copy
        for _,d in ipairs(B.guard_extras()) do  -- a12-57 W3/W3b: the active pair profile and every lane tunnel are always allowed (lane rules only)
          if not present[d] then
            if not copy then copy={};for i,v in ipairs(devices) do copy[i]=v end end
            present[d]=true;copy[#copy+1]=d
          end
        end
        if copy then devices=copy end
      end
      if #devices==0 then refuse('UNSAFE-GUARD-DEVICE') end
      local set,list={},{}
      for _,d in ipairs(devices) do
        if not safe_section(d) or #d>15 then refuse('UNSAFE-GUARD-DEVICE') end
        if not set[d] then set[d]=true;list[#list+1]=d end
      end
      table.sort(list)
      if exists and expires==nil and B.guard_same(set) then
        -- a12-41: the same permanent VPN-only guard stands: no rewrite (nothing changes for the LAN; one nft write less)
        local tjok,tj=pcall(require,'takeover_journal')
        if tjok then pcall(tj.event,'guard',{step='same',devices=table.concat(list,',')}) end
        return
      end
      local quoted={};for i,d in ipairs(list) do quoted[i]='"'..d..'"' end
      local lan='"br-lan"'
      if expires~=nil then
        -- a12-23 F1: a narrowed block keeps its end (never the name blocked_lan_: guard_read would take it for the full block)
        narrowed=string.sub(string.gsub(sys.unique(),'[^0-9a-f]',''),1,8)
        if #narrowed~=8 then refuse('GUARD-CHECK-FAILED') end
        ttl=math.max(1,math.ceil(expires));lan='@narrowed_lan_'..narrowed
      end
      rules={'iifname '..lan..' meta nfproto ipv6 drop comment "homensai-owned-guard"',
             'iifname '..lan..' oifname != { '..table.concat(quoted,', ')..' } drop comment "homensai-owned-guard"'}
    else
      generation=string.sub(string.gsub(sys.unique(),'[^0-9a-f]',''),1,8)
      if #generation~=8 then refuse('GUARD-CHECK-FAILED') end
      rules={'iifname @blocked_lan_'..generation..' drop comment "homensai-owned-guard-'..generation..'"'}
    end
    local lines={}
    if exists then lines[#lines+1]='delete table inet '..M.TABLE..';\n' end
    lines[#lines+1]='table inet '..M.TABLE..' {\n'
    if devices==nil then
      lines[#lines+1]=string.format('  set blocked_lan_%s { type ifname; flags timeout; timeout %ds; elements = { "br-lan" timeout %ds }; }\n',
        generation,M.GUARD_RELEASE_SECONDS,M.GUARD_RELEASE_SECONDS)
    elseif narrowed~=nil then
      lines[#lines+1]=string.format('  set narrowed_lan_%s { type ifname; flags timeout; elements = { "br-lan" timeout %ds }; }\n',narrowed,ttl)
    end
    lines[#lines+1]='  chain forward {\n    type filter hook forward priority -310; policy accept;\n'
    for _,rule in ipairs(rules) do lines[#lines+1]='    '..rule..';\n' end
    lines[#lines+1]='  }\n}\n'
    local path=sys.RUNTIME..'/guard-'..sys.unique()..'.nft'
    sys.write_private(path,table.concat(lines))
    local ok,err=pcall(function()
      if sys.exec({'nft','-c','-f',path},{timeout=5})~=0 then refuse('GUARD-CHECK-FAILED') end
      if devices==nil and not sys.guard_release(generation,M.GUARD_RELEASE_SECONDS,M.TABLE) then refuse('GUARD-RELEASE-ARM-FAILED') end
      if control_revision==nil then
        if sys.exec({'nft','-f',path},{timeout=5})~=0 then refuse('GUARD-INSTALL-FAILED') end
      else
        B.forward_dispatch({'nft','-f',path},control_revision,5)
      end
    end)
    sys.remove(path)
    if not ok then error(err,0) end
    if not B.guard_exists() then refuse('GUARD-INSTALL-FAILED') end
  end
  -- rst_off(): the optional active TCP reset table (flow_reset.lua) goes away when the pair is released; best effort, never raises
  function B.rst_off()
    local ok,result=pcall(function()
      local fr=require('flow_reset')
      return fr.remove({exec=function(argv) local rc,out=sys.exec(argv,{timeout=fr.RST_TIMEOUT});return rc,out,false end,
        log=function(line) require('durable').log(line) end})
    end)
    return ok and result or 'failed'
  end
  function B.unguard()
    if B.guard_exists() then sys.exec({'nft','delete','table','inet',M.TABLE},{timeout=5}) end
    if B.guard_exists() then refuse('GUARD-RELEASE-UNCONFIRMED') end
    B.rst_off()
    B.dns_dual_off()  -- the pair is released: no DNS-through-both-tunnels snippet stays behind
  end
  function B.devices()
    local devices={}
    for _,p in ipairs(B.inventory().profiles) do
      if py.truthy(p.interface) and p.administrative_state~='disabled' then
        local s=sys.ubus('network.interface.'..p.interface,'status')
        if not canon.is_object(s) then refuse('GUARD-DEVICE-UNVERIFIED') end
        if py.truthy(s.up) and py.truthy(s.l3_device) then devices[#devices+1]=s.l3_device end
      end
    end
    return devices
  end
  -- flow_reset(old_id, new_id): drop the LAN flows still NATed to the channel left (flow_reset.lua); the
  -- addresses are read from netifd now (in process), the command is bounded; never raises a switch failure.
  function B.flow_reset(old_id,new_id)
    local fr=require('flow_reset')
    local function status(id)
      for _,p in ipairs(B.inventory().profiles) do
        if p.id==id and py.truthy(p.interface) then
          local s=sys.ubus('network.interface.'..p.interface,'status')
          if canon.is_object(s) then return s end
          return nil
        end
      end
      return nil
    end
    local config=sys.read(fr.CONFIG)
    if not fr.enabled(config) then return {code='FLOW-RESET-OFF',deleted=0} end
    return fr.run({config=config,old_status=status(old_id),new_status=status(new_id),
      exec=function(argv) local rc,out=sys.exec(argv,{timeout=fr.TIMEOUT,max=16*1024*1024});return rc,out,false end,
      -- the expert opt-in active reset (option flow_reset_rst '1'): one atomic nft batch from a private RAM file
      -- (vendor nft cannot read '-': /dev/stdin is absent), bounded; any failure is only the FLOW-RESET-RST code
      rst=function(script)
        local path=sys.RUNTIME..'/rst-'..sys.unique()..'.nft'
        sys.write_private(path,script)
        local ok,rc=pcall(sys.exec,{'nft','-f',path},{timeout=fr.RST_TIMEOUT})
        sys.remove(path)
        if not ok then error(rc,0) end
        return rc,false
      end,
      log=function(line) require('durable').log(line) end})
  end

  ------------------------------------------------------------------------------------------------------
  -- own config: lease, native options
  ------------------------------------------------------------------------------------------------------
  function B.write_lease(scope,trial,until_text)
    local stage=sys.RUNTIME..'/pair-lease-'..sys.unique()
    if not sys.mkdir(stage,448) then refuse('COMMAND-FAILED') end
    local ok=pcall(function()
      local c=sys.uci_cursor('/etc/config',stage)
      assert(c:set('homensai_vpn','main','native_proof_scope',scope))
      assert(c:set('homensai_vpn','main','native_trial',trial))
      assert(c:set('homensai_vpn','main','native_until',until_text))
      assert(c:save('homensai_vpn'));assert(c:commit('homensai_vpn'))
    end)
    for _,name in ipairs(sys.dir(stage) or {}) do sys.remove(stage..'/'..name) end
    sys.rmdir(stage)
    B.invalidate()
    if not ok then refuse('COMMAND-FAILED') end
  end
  function B.clear_native_options()
    local rc,out=sys.exec({'uci','-q','changes','homensai_vpn'},{timeout=10})
    if rc~=0 or strip(out)~='' then return false end
    local batch="set homensai_vpn.main.native_enabled='0'\nset homensai_vpn.main.native_until='0'\nset homensai_vpn.main.native_trial=''\ncommit homensai_vpn\n"
    local ok=sys.exec({'uci','-q','batch'},{timeout=10,input=batch})==0
    B.invalidate()
    return ok
  end

  ------------------------------------------------------------------------------------------------------
  -- probes (native live_probe.lua, lua_bridge.py fallback), health, recovery readiness
  ------------------------------------------------------------------------------------------------------
  local function bridge(action,profile)
    local path=sys.RUNTIME..'/.bridge-'..sys.unique()..'.json'
    sys.write_private(path,canon.encode(profile))
    local rc,out=sys.exec({'python3',M.BRIDGE,action,path},{timeout=40})
    sys.remove(path)
    local last=nil
    for line in string.gmatch(out or '','[^\n]+') do last=line end
    local ok,value=pcall(canon.decode,last or '')
    if rc~=0 or not ok or not canon.is_object(value) then return nil end
    return value
  end
  B.bridge=bridge
  local function bridge_probe(profile)
    local value=bridge('probe',profile)
    if not value then return canon.object({id=profile.id,code='SYSTEM-001',scope='router-originated',lan_path_verified=false}) end
    return value
  end
  local function bridge_trace(profile)
    local value=bridge('trace',profile)
    if not value then refuse('NATIVE-SYSTEM-001') end
    if type(value.exit)=='string' then return value.exit end
    if type(value.code)=='string' and ctl.code_ok(value.code) then refuse(value.code) end
    refuse('NATIVE-SYSTEM-001')
  end
  -- native_probe_enabled(): not `option lua_probe '0'`, and the router has the native primitives
  function B.native_probe_enabled()
    if not (sys.probe_io and sys.probe_capable and sys.probe_capable()) then return false end
    local text=sys.read('/etc/config/homensai_vpn')
    if text and require('uci_text').off(text,'lua_probe') then return false end  -- a12-13 CR-07: any quoting
    return true
  end
  local live=nil
  local function live_probe()
    if not live then
      live=require('live_probe').new({wall=sys.wall,clock=sys.clock,random=sys.random,probe_io=sys.probe_io,probe_begin=sys.probe_begin,probe_finish=sys.probe_finish,
        route_binding=function(logical) return B.route_binding(logical) end,
        -- option probe_dns (probe_trust.dns_mode): the configuration text keyed by its size and change time
        config_key=function() local st=sys.stat and sys.stat('/etc/config/homensai_vpn');return st and (tostring(st.mtime)..':'..tostring(st.size)..':'..tostring(st.ino)) or nil end,
        config_text=function() return sys.read('/etc/config/homensai_vpn') end})
    end
    return live
  end
  B.native_faults=0
  -- native(fn, ...): a router answer or a coded refusal passes through; a Lua fault is logged and the caller
  -- uses the Python bridge for this call
  local function native(name,fn,...)
    local results={pcall(fn,...)}
    if results[1] then return true,unpack(results,2) end
    local err=results[2]
    if type(err)=='table' and type(err.code)=='string' then error(err,0) end
    B.native_faults=B.native_faults+1
    pcall(function() io.stderr:write('hv-auto: native ',name,' failed, using lua_bridge.py: ',tostring(err),'\n') end)
    return false
  end
  -- probe(profile, keep): keep=true (the WAIT-CLIENT confirmation) lets the next trace() of the same profile
  -- within 2 s use this very measurement instead of probing again
  function B.probe(profile,keep)
    if B.native_probe_enabled() then
      local ok,value=native('probe',live_probe().probe,profile,keep)
      if ok then return value end
    end
    return bridge_probe(profile)
  end
  function B.trace(profile)
    if B.native_probe_enabled() then
      local ok,value=native('trace',live_probe().trace,profile)
      if ok then return value end
    end
    return bridge_trace(profile)
  end
  -- F-40: one remembered answer per identifier, valid only for the same channel generation (profile identity, vendor
  -- tunnel and generation, the process binding of the policy). A rebound or rebuilt channel is probed afresh and never
  -- inherits the former binding's healthy (or failed) answer. Bounded: at most one row per inventory identifier.
  local negative={}
  local positive={}
  local function health_key(identifier,profile)
    if not profile then return 'missing' end
    local parts={}
    for _,k in ipairs({'id','section','protocol','interface','vendor_tunnel_id','vendor_generation','generation','vendor_changed_at','administrative_state'}) do
      local v=profile[k]
      parts[#parts+1]=k..'='..((v==nil or isnone(v)) and '-' or canon.encode(v))
    end
    local binding=B.process_bindings and B.process_bindings[identifier]
    parts[#parts+1]='binding='..(binding==nil and '-' or canon.encode(binding))
    return table.concat(parts,'|')
  end
  B.health_key=health_key
  B.last_health={}  -- a12-69: identifier -> {code, dns_ok, https} of the last health() probe (bounded by the inventory ids)
  -- lanes step 3b: the lane check needs the profile in Auto's list (inventory) with an interface (pair_auto twin)
  function B.profile_known(identifier)
    for _,p in ipairs(B.inventory().profiles) do if p.id==identifier and py.truthy(p.interface) then return true end end
    return false
  end
  function B.health(identifier,reuse)
    local profile=nil
    for _,p in ipairs(B.inventory().profiles) do if p.id==identifier then profile=p;break end end
    local key=health_key(identifier,profile)
    local row=negative[identifier]
    if row and row.key==key and sys.clock()-row.time>=0 and sys.clock()-row.time<M.HEALTH_NEGATIVE_SECONDS then return row.value end
    local good=positive[identifier]
    if reuse and good and good.key==key and sys.clock()-good.time>=0 and sys.clock()-good.time<reuse then return true end
    local value
    if not profile or not py.truthy(profile.interface) then value=false;B.last_health[identifier]={code='PROFILE-INACTIVE'}
    else
      local result=B.probe(profile)
      local hs=result.https_success;if hs==nil then hs=0 end
      -- a12-69 (native_switch.Linux.health): the last measured answer, for the log note of a timed out server change
      B.last_health[identifier]={code=not isnone(result.code) and result.code or nil,dns_ok=result.dns_ok==true,https=canon.number(hs) or 0}
      if isnone(result.code) and result.dns_ok==true and (canon.number(hs) or 0)>=2 then value=true
      elseif result.code=='VPN-001' or result.code=='VPN-003' or result.code=='DNS-001' or result.code=='PROFILE-INACTIVE' then value=false
      else value=nil end
    end
    if value==true then negative[identifier]=nil;positive[identifier]={time=sys.clock(),key=key}
    else negative[identifier]={time=sys.clock(),value=value,key=key};positive[identifier]=nil end
    return value
  end
  -- recheck(identifier, seconds) -> true (the source passes DNS + 2 of 3 HTTPS now) | false | nil (no answer):
  -- the late-switch recheck (pair.late_recheck), one native probe with a short wait. Never the Python bridge (its
  -- start alone takes about 2 s) and never the negative health cache; only a true answer stops a failover.
  function B.recheck(identifier,seconds)
    if not B.native_probe_enabled() then return nil end
    local profile=nil
    for _,p in ipairs(B.inventory().profiles) do if p.id==identifier then profile=p;break end end
    if not profile or not py.truthy(profile.interface) then return false end
    local ok,result=native('probe',live_probe().probe,profile,false,seconds)
    if not ok then return nil end
    local hs=result.https_success;if hs==nil then hs=0 end
    return isnone(result.code) and result.dns_ok==true and (canon.number(hs) or 0)>=2
  end
  -- recheck_begin / recheck_finish: B.recheck in two halves (L2, pair.recheck_begin): the checks run in the background
  -- beside the preparation. begin -> pending, or nil when the native probe cannot run (the caller then probes in one go).
  function B.recheck_begin(identifier,seconds)
    if not B.native_probe_enabled() or not sys.probe_begin then return nil end
    local profile=nil
    for _,p in ipairs(B.inventory().profiles) do if p.id==identifier then profile=p;break end end
    if not profile or not py.truthy(profile.interface) then return nil end
    local ok,pending=native('probe',live_probe().probe_begin,profile,seconds)
    if ok then return pending end
    return nil
  end
  function B.recheck_finish(pending)
    local ok,result=native('probe',live_probe().probe_finish,pending)
    if not ok then return nil end
    local hs=result.https_success;if hs==nil then hs=0 end
    return isnone(result.code) and result.dns_ok==true and (canon.number(hs) or 0)>=2
  end
  function B.recovery_ready(identifier,settings)
    local pair=require('pair')
    local policy=pair.recovery_normalized(settings)
    local status=B.status()
    local age=pair.valid_for(settings)
    local now=sys.wall()
    local resolved=diagnosis.resolve_pair(status,settings,canon.float(now),age,pair.settle_for(settings))
    local row=nil
    for _,role in ipairs({'source','target'}) do
      local r=resolved[role]
      if not isnone(r) and r.id==identifier then row=r;break end
    end
    if resolved.coordination.state~='READY' or row==nil then return false end
    local samples=status.samples;if samples==nil then samples=canon.array({}) end
    if not pair.stable_success(diagnosis.scoped_samples(samples,row),identifier,policy.primary_successes,pair.stable_seconds(settings,policy),sys.wall(),age) then return false end
    return B.health(identifier)==true
  end

  ------------------------------------------------------------------------------------------------------
  -- pair helpers
  ------------------------------------------------------------------------------------------------------
  function B.selection_interfaces(selection) return identity.selection_interfaces(selection) end
  -- -> names, the pair's two tunnel ids in `after` order, the lane tunnel ids (sorted) or nil. a12-70 (the internal design notes;
  -- stand 22.11 06:05: 3 lane rules above the pair -> 5 tunnels -> FAST-RULES, every manual switch refused): with lane rules above the pair
  -- (B.lane_tunnels, the same set the Auto no-wait switch skips) the lane tunnels are named apart and instant_switch plans the pair-only
  -- write of the lane layout (kernel.prepare_lanes: the GL-exact shape before, verify_lanes after); anything but two pair tunnels: FAST-RULES.
  -- Read-only. Python: native_switch.instant_tunnels.
  function B.instant_request(selection,after)
    local sections=policy_row().value.sections
    local names,tunnels=canon.object({}),{}
    for _,s in ipairs(sections) do
      local id=identity.section_id(s,B.process_bindings)
      names[id]=s['.name']
      local enabled=s.enabled;if enabled==nil then enabled='1' end
      if s['.type']=='rule' and enabled~='0' and py.truthy(s.tunnel_id) then tunnels[id]=py.str(s.tunnel_id) end
    end
    local found={}
    for _,id in ipairs(after) do if tunnels[id] then found[#found+1]=tunnels[id] end end
    local skip,lanes=nil,nil
    if #found~=2 then
      local ok,set=pcall(B.lane_tunnels)
      if ok and type(set)=='table' and next(set)~=nil then
        skip,lanes=set,{}
        for id in pairs(set) do lanes[#lanes+1]=id end
        table.sort(lanes)
      end
    end
    local order={}
    for _,tunnel in ipairs(found) do if not (skip and skip[tunnel]) then order[#order+1]=tunnel end end
    if #order~=2 then refuse('FAST-RULES') end
    return names,canon.array(order),lanes and canon.array(lanes) or nil
  end
  function B.pair_preflight(settings)
    local brd=sys.read('/tmp/sysinfo/board_name')
    if not brd or strip(brd)~='glinet,mt3000-snand' then value_error('PAIR-PLATFORM-UNVERIFIED') end
    local version=sys.read('/etc/glversion')
    if not version or strip(version)~='4.11.0' then value_error('UNSUPPORTED-FIRMWARE') end
    local preparation=platform.preparation_snapshot(sys,settings)
    if preparation.state~='pass' then
      for _,row in ipairs(preparation.checks) do if row.state~='pass' then value_error(row.code) end end
      value_error('PAIR-PREPARATION-REQUIRED')
    end
    local model=settings.router_model;if model==nil then model='auto' end
    identity.validate_model(model,detect())
    local pins={}
    for name,sha in pairs(platform.PINS) do pins[name]=sha end
    local audit=platform.audit_pins(sys,M.LIB)
    for name,sha in pairs(audit) do pins[name]=sha end
    for name,sha in pairs(pins) do if platform.sha_file(sys,name)~=sha then value_error('VENDOR-CODE-CHANGED') end end
    local acceleration=B.acceleration()
    local loaded={};for _,m in ipairs(acceleration.loaded) do loaded[m]=true end
    if loaded.shortcut_fe or loaded.fast_classifier or ((loaded.mtkhnat or loaded.mtk_hnat) and acceleration.hnat_runtime~='disabled') then
      value_error('PAIR-PREPARATION-REQUIRED')
    end
    local data=B.policy()
    local errors=platform.assess(sys,board_info(),data)
    for _,code in ipairs(errors) do if code~='FW3-SELECTED-ZONE-UNVERIFIED' and code~='FW3-TUNNEL-ZONE-MISSING' then value_error(code) end end
    local selection=identity.choose(data,B.inventory().profiles)
    identity.selection_interfaces(selection)
    B.use_process_bindings(getd_none(selection.process_bindings))
    return selection
  end
  function B.speed_active() return sys.lstat(sys.RUNTIME..'/speed-pause.json')~=nil end
  -- speed_pause.gate('auto') at the top of every pass, like native_switch.serve() (plan item 7): the Lua supervisor
  -- acknowledges the speed test's quiet window with the same file, fields and timeouts as the Python one.
  local pause_deps
  function B.speed_gate(role)
    if sys.lstat(sys.RUNTIME..'/speed-pause.json')==nil then return false end
    local pause=require('speed_pause')
    pause_deps=pause_deps or pause.router({runtime=sys.RUNTIME,clock=sys.clock,wall=sys.wall})
    return pause.gate(pause_deps,role)
  end
  -- (a12-66: also the COMMIT hold of the no-wait switch, transaction.attempt; Nano r2 X1: one definition only)
  function B.vendor_busy() return platform.tunnel_switch_locks(sys) or sys.lstat(platform.RTP_LOCK)~=nil end
  -- A Python apply child of a journal written by the Python line: kill only that exact process group.
  function B.kill_apply_child(pid,tx)
    if not py.is_int(pid) or pid<=1 or type(tx)~='string' or not string.find(tx,'^[a-f0-9]+$') then return end
    local command=sys.read('/proc/'..string.format('%d',pid)..'/cmdline',8192)
    if command and string.find(kernel.decode(command),'native_switch.py\0apply\0'..tx,1,true) then
      sys.exec({'kill','-9','-'..string.format('%d',pid)},{timeout=5})
    end
  end

  ------------------------------------------------------------------------------------------------------
  -- 03.11.2026: after the owner's Stop the GL VPN dashboard manages the pair's tunnels again. Called after every pair
  -- tick (auto.lua); the deciding files are compared by identity first (preparation_control.after_stop_key), so an idle
  -- tick starts no child. When one changed: `python3 preparation_control.py restore-autostart` (the one writer of the
  -- preparation records; it re-checks every condition under the control lock). Returns the decoded answer or nil.
  ------------------------------------------------------------------------------------------------------
  M.PREPARATION_CONTROL='/usr/lib/homensai-vpn/preparation_control.py'
  local after_stop_last=nil
  -- Review 04.11.2026 (finding 3): of the session record only what restore-autostart decides from
  -- (preparation_control.SESSION_FIELDS). Its file identity changed on every STOPPING/HELD pair of writes of a HELD session
  -- (a held journal, a damped return): python3 started on every pass although nothing it decides from had changed.
  local function session_key(path)
    local ok,data=pcall(function() return canon.decode(sys.read(path) or '{}').data end)
    if not ok then return 'unreadable' end
    if data==nil then return 'empty' end
    if not canon.is_object(data) then return 'unreadable' end
    local parts={}
    for i,name in ipairs({'id','phase','recovery_error','started','owned','kept','handover'}) do
      local value=data[name]
      if value==nil then parts[i]='-' else parts[i]=canon.encode(value) end
    end
    return table.concat(parts,',')
  end
  local function after_stop_key()
    local directory=env.persist..'/preparation-changes'
    local names=sys.dir(directory)
    if not names or #names==0 then return nil end
    local ok,intent=pcall(function() return canon.decode(sys.read(env.runtime..'/pair-auto-control.json') or '{}') end)
    if ok and canon.is_object(intent) and intent.mode=='on' then return nil end  -- Auto runs: nothing to restore
    local parts={}
    for i,path in ipairs({directory,'/etc/config/network','/etc/rc.d',env.persist..'/native-stop.json',env.runtime..'/pair-auto-control.json',
                          env.persist..'/native-transaction.json',
                          -- a12-20 (plug alpha12-18 P4): the manual-control files, the resume marker and the stock-start note, as
                          -- preparation_control.after_stop_key (a skip while the Stop was still pending was never retried this boot)
                          env.runtime..'/manual-control.json',env.runtime..'/pair-manual-control.json',env.persist..'/auto-resume.json',
                          env.runtime..'/stock-vpn-start.json'}) do parts[i]=sys.key(path) end
    parts[#parts+1]=session_key(env.persist..'/pair-auto-state.json')
    return table.concat(parts,'|')
  end
  B.after_stop_key=after_stop_key
  function B.autostart_after_stop()
    local ok,key=pcall(after_stop_key)
    if not ok or key==nil or key==after_stop_last then return nil end
    local rc,out=sys.exec({'python3',M.PREPARATION_CONTROL,'restore-autostart'},{timeout=120})  -- a12-20: + up to 15 s stock vpn-client boot; a12-72c: or up to 60 s stock rtp2.sh rebuild
    local last=nil
    for line in string.gmatch(out or '','[^\n]+') do last=line end
    local dok,value=pcall(canon.decode,last or '')
    local kok,next_key=pcall(after_stop_key)
    after_stop_last=kok and next_key or nil
    if rc~=0 or not dok or not canon.is_object(value) then return nil end
    return value
  end
  -- a12-47 (owner decision 17.11.2026): the restore before the return from the reserve of a session the owner stopped with Auto off
  -- (pair.prep_before_rollback; preparation_control.autostart_before_rollback, its own memory of the same key)
  local before_rollback_last=nil
  function B.autostart_before_rollback()
    local ok,key=pcall(after_stop_key)
    if not ok or key==nil or key==before_rollback_last then return nil end
    local rc,out=sys.exec({'python3',M.PREPARATION_CONTROL,'restore-autostart','before-rollback'},{timeout=120})
    local last=nil
    for line in string.gmatch(out or '','[^\n]+') do last=line end
    local dok,value=pcall(canon.decode,last or '')
    local kok,next_key=pcall(after_stop_key)
    before_rollback_last=kok and next_key or nil
    if rc~=0 or not dok or not canon.is_object(value) then return nil end
    return value
  end

  ------------------------------------------------------------------------------------------------------
  -- env wiring
  ------------------------------------------------------------------------------------------------------
  function B.bind(e)
    env=e
    B.net=require('net').new(env,sys)
    local deps=require('deps').new(env,sys,B)
    B.deps=deps
    env.net=B.net;env.deps=deps
    return B
  end
  B.sys=sys
  B.VERSION=M.VERSION
  return B
end

return M
