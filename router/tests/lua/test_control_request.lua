-- control_request.lua (plan item 4): the Start / Stop / failure-test buttons in the Lua monitor, same order and
-- codes as agent.control_reply -> auto_control.start/stop, pair_auto.request, fault_control.start/cancel;
-- FALLBACK (agent.py) for what it cannot decide without waiting, always before anything is written.
-- Python cross-check mode (tests/test_lua_control_request.py):
--   lua test_control_request.lua --dir <directory> start|stop|cancel [policy-json]
-- runs one request on real files under <directory>/run and <directory>/etc and prints the reply.
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/harness.lua')
local canon=require('canon')
local M=require('control_request')

local REV=string.rep('a',32)
local TRIAL=string.rep('d',32)
local NONCE=string.rep('e',32)
local NOW=1793420000.5
local MONO=5000
local MODE='router-probed-ipv4'
local UUID='0123abcd-0123-4567-89ab-0123456789ab\n'
local UUIDHEX='0123abcd0123456789ab0123456789ab'
local obj,arr=canon.object,canon.array

------------------------------------------------------------------------------------------------------
-- real files (Python cross-check)
------------------------------------------------------------------------------------------------------
if arg[1]=='--dir' then
  local dir,action,policy=arg[2],arg[3],arg[4]
  local function read(path)
    local f=io.open(path,'rb');if not f then return nil end
    local text=f:read('*a');f:close();return text
  end
  local function write(path,text)
    local f=assert(io.open(path..'.pending','wb'));f:write(text);f:close();assert(os.rename(path..'.pending',path))
  end
  local runtime,persist=dir..'/run',dir..'/etc'
  local env={run={fs={read=read,write_atomic=write},wall=function() return NOW end,clock=function() return MONO end},runtime=runtime,persist=persist}
  local function wall() return NOW end
  local now_value=tonumber(os.getenv('QA_NOW') or '')
  if now_value then NOW=now_value end
  local deps={read=read,write=write,remove=os.remove,exists=function(p) return read(p)~=nil end,now=function() return NOW end,clock=function() return MONO end,
    runtime=runtime,persist=persist,try_lock=function(fn) return true,fn() end,
    native_policy=function() return policy end,
    journal=function() return require('journal').read({fs={read=read},path=persist..'/native-transaction.json'}) end,
    auto_blocker=function() return nil end,
    preparation=function() return {checks={}} end,
    read_state=function() return require('pair').read_state(env) end,
    intent=function() return require('pair').intent(env) end,
    terminalize=function() return require('manual').terminalize_pending_locked(env,'CANCELLED','CONTROL-REVISION-STALE') end,
    nft=function() return 1,'' end,
    auto_retired_flag=os.getenv('QA_AUTO_RETIRED_FLAG')}  -- a12-97 B-05: the Auto stub flag (tests/test_a1297_auto_retired.py)
  local _=wall
  local arguments=canon.decode(os.getenv('QA_ARGS') or '{}')
  local reply
  if action=='start' then reply=M.start(deps,arguments)
  elseif action=='stop' then reply=M.stop(deps,arguments)
  elseif action=='cancel' then reply=M.fault_cancel(deps,arguments)
  else error('unknown action') end
  if reply==M.FALLBACK then io.write('"FALLBACK"') else io.write(canon.encode(reply)) end
  os.exit(0)
end

------------------------------------------------------------------------------------------------------
-- a fake router
------------------------------------------------------------------------------------------------------
local function world(over)
  over=over or {}
  local files={}
  files['/run/auto-control-revision.json']=canon.encode(obj({revision=REV}))
  files['/proc/sys/kernel/random/uuid']=UUID
  for k,v in pairs(over.files or {}) do files[k]=v end
  local calls={terminalize=0,nft={}}
  local nft=over.nft or {list={{1,''}}}
  local deps={files=files,calls=calls,
    read=function(p) return files[p] end,
    write=function(p,text) if over.write_fails and over.write_fails[p] then error('disk',0) end;files[p]=text end,
    remove=function(p) files[p]=nil end,
    exists=function(p) return files[p]~=nil end,
    now=function() return NOW end,clock=function() return MONO end,runtime='/run',persist='/etc',
    try_lock=function(fn) if over.locked then return false end;return true,fn() end,
    native_policy=function()
      if over.policy==false then return nil end
      return over.policy or canon.encode(obj({settings=obj({pair_auto_mode=MODE,native_trial=TRIAL}),sections=arr()}))
    end,
    journal=function() if over.journal_error then error({code='JOURNAL-ORDER-INVALID'},0) end;return over.journal or obj() end,
    auto_blocker=function() return over.blocker end,
    preparation=function(settings) calls.preparation=settings;return over.prep or {checks={}} end,
    read_state=function() if over.state_error then error({code='PAIR-STATE-UNVERIFIED'},0) end;return over.state or obj() end,
    intent=function() local text=files['/run/pair-auto-control.json'];return text and canon.decode(text) or obj() end,
    terminalize=function() calls.terminalize=calls.terminalize+1;if over.terminalize_fails then error('x',0) end end,
    nft=function(action)
      calls.nft[#calls.nft+1]=action
      local queue=nft[action] or {}
      local step=table.remove(queue,1) or queue.last or {1,''}
      if #queue==0 then queue.last=step end
      return step[1],step[2]
    end}
  return deps
end
local function decode(deps,path) return canon.decode(deps.files[path]) end
local function blockers(reply) return reply.blockers and reply.blockers[1] end
local function start_args(extra)
  local a=obj({control_revision=REV,request_source='manual'})
  for k,v in pairs(extra or {}) do a[k]=v end
  return a
end

------------------------------------------------------------------------------------------------------
-- native_start
------------------------------------------------------------------------------------------------------
t.test('start: one queued pair intent, the same reply as pair_auto.request',function()
  local d=world()
  local reply=M.start(d,start_args())
  t.eq(reply,{accepted=true,queued=true,mode='continuous-pair',proof_scope=MODE,external_lan_verified=false})
  local row=decode(d,'/run/pair-auto-control.json')
  t.eq(row.mode,'on');t.eq(row.revision,REV);t.eq(row.id,UUIDHEX);t.eq(row.request_source,'manual')
  t.truthy(canon.is_float(row.time) and row.time.value==NOW,'time.time() float')
  t.eq(d.calls.preparation.pair_auto_mode,MODE,'the snapshot sees the router settings')
  t.eq(M.start(d,start_args()),{accepted=true,queued=true,already_requested=true},'a repeated click')
  t.eq(decode(d,'/run/pair-auto-control.json').id,UUIDHEX)
  local d2=world()
  M.start(d2,start_args({request_source='browser'}))
  t.eq(decode(d2,'/run/pair-auto-control.json').request_source,'unknown')
end)

t.test('a12-63 F3: the owner Start with a stopped pair tunnel is handed to agent.py (pair_raise.py ifup); a non-owner Start is not',function()
  local d=world();d.pair_tunnels_down=function() return true end
  t.truthy(M.start(d,start_args())==M.FALLBACK,'manual: agent.py brings the tunnels up')
  for _,source in ipairs({'programmatic','test','browser'}) do
    local d2=world();d2.pair_tunnels_down=function() error('never asked for a non-owner Start') end
    t.truthy(M.start(d2,start_args({request_source=source}))~=M.FALLBACK,source..': no ifup, the request is queued as before')
  end
  local d3=world();d3.pair_tunnels_down=function() return false end
  t.eq(M.start(d3,start_args()).accepted,true,'manual, tunnels up: the Lua path as before')
end)

t.test("start: only the owners own Start leaves the boot-resume marker on flash (owner decision 31.10.2026)",function()
  local d=world()
  M.start(d,start_args())
  local marker=decode(d,'/etc/auto-resume.json')
  t.eq(marker.enabled,true);t.eq(marker.request_source,'manual');t.truthy(canon.is_float(marker.time) and marker.time.value==NOW)
  for _,source in ipairs({'programmatic','test','browser'}) do
    local d2=world();M.start(d2,start_args({request_source=source}))
    t.eq(d2.read('/etc/auto-resume.json'),nil,source)
  end
end)

t.test('start: argument shape and revision codes',function()
  t.eq(blockers(M.start(world(),obj({request_source='manual'}))),'CONTROL-REVISION-STALE')
  t.eq(blockers(M.start(world(),start_args({extra=1}))),'CONTROL-REVISION-STALE')
  t.eq(blockers(M.start(world(),obj({control_revision='XYZ'}))),'CONTROL-REVISION-STALE')
  t.eq(blockers(M.start(world(),obj({control_revision=string.rep('b',32)}))),'CONTROL-REVISION-STALE')
  local d=world({files={['/run/auto-control-revision.json']='{"revision":"bad"}'}})
  t.eq(blockers(M.start(d,start_args())),'CONTROL-REVISION-STALE')
  t.eq(decode(d,'/run/auto-control-revision.json').revision,UUIDHEX,'revision_locked creates a missing revision under the lock')
  t.eq(d.files['/run/pair-auto-control.json'],nil)
end)

t.test('start: refusals in Python order, nothing written',function()
  local cases={
    {{policy=canon.encode(obj({sections=arr()}))},'START-STATE-UNVERIFIED'},
    {{policy=canon.encode(obj({settings=arr({1})}))},'START-STATE-UNVERIFIED'},
    {{journal_error=true},'JOURNAL-INTEGRITY-FAILED'},
    {{journal=obj({phase='APPLYING'})},'TRANSACTION-IN-PROGRESS'},
    {{journal=obj({phase='COMMITTED'})},'TRANSACTION-IN-PROGRESS'},
    {{journal=obj({phase='RELEASE-PENDING'})},'TRANSACTION-IN-PROGRESS'},
    {{blocker='PREPARATION-RESTART-REQUIRED'},'PREPARATION-RESTART-REQUIRED'},
    {{state_error=true},'PAIR-STATE-UNVERIFIED'},
    {{state=obj({phase='RUNNING',id=string.rep('c',32)})},'PAIR-RECOVERY-REQUIRED'},
    {{state=obj({phase='HELD',id=string.rep('c',32),recovery_error='PAIR-NETWORK-WRITE-FAILED'})},'PAIR-RECOVERY-REQUIRED'},
  }
  for i,case in ipairs(cases) do
    local d=world(case[1])
    t.eq(blockers(M.start(d,start_args())),case[2],'case '..i)
    t.eq(d.files['/run/pair-auto-control.json'],nil,'case '..i..' wrote nothing')
  end
  local d=world({journal=obj({phase='ROLLED-BACK'}),state=obj({phase='STOPPED',id=string.rep('c',32)})})
  t.eq(M.start(d,start_args()).accepted,true,'a settled journal and a stopped session')
  d=world({prep={checks={{code='PREP-SFE-RUNTIME',state='fail'},{code='PREP-SFE-AUTOLOAD',state='unknown'}}}})
  t.eq(M.start(d,start_args()).accepted,true,'checks Start does not repair do not stop it (as auto_prepare)')
end)

t.test('BH-04: Start refused while the self-check forbids Auto (no-auto / stopped), nothing queued',function()
  for _,mode in ipairs({'no-auto','stopped'}) do
    local d=world({files={['/run/integrity.json']=canon.encode(obj({code='INTEGRITY-TOOL-MISSING',mode=mode,restored=0}))}})
    t.eq(M.start(d,start_args()),{accepted=false,blockers={'INTEGRITY-AUTO-BLOCKED'}},mode)
    t.eq(d.files['/run/pair-auto-control.json'],nil,mode..' wrote no intent')
    t.eq(d.files['/etc/auto-resume.json'],nil,mode..' no resume marker')
    t.eq(blockers(M.start(d,start_args({request_source='programmatic'}))),'INTEGRITY-AUTO-BLOCKED',mode..' programmatic')
  end
  -- a stale revision is still reported first (Python order)
  local d=world({files={['/run/integrity.json']=canon.encode(obj({mode='no-auto'}))}})
  t.eq(blockers(M.start(d,start_args({control_revision=string.rep('b',32)}))),'CONTROL-REVISION-STALE')
  -- other modes, no report, a damaged report: the init gate decides, Start proceeds
  -- a12-33 N3 (owner 15.11.2026): INTEGRITY-UNVERIFIED (no manifest, no pristine copy) is mode normal: Auto NOT blocked
  for _,text in ipairs({canon.encode(obj({mode='normal'})),canon.encode(obj({code='INTEGRITY-UNVERIFIED',mode='normal'})),canon.encode(obj({mode='no-c'})),canon.encode(obj({mode='python'})),'{bad',canon.encode(arr({1}))}) do
    t.eq(M.start(world({files={['/run/integrity.json']=text}}),start_args()).accepted,true,text)
  end
end)

t.test('SERVICE-AUTO-OFF: Start refused while the init runs no Auto supervisor (enabled != 1), nothing queued',function()
  local d=world({files={['/run/service-auto.json']=canon.encode(obj({code='SERVICE-AUTO-OFF',time=1}))}})
  t.eq(M.start(d,start_args()),{accepted=false,blockers={'SERVICE-AUTO-OFF'}},'manual')
  t.eq(blockers(M.start(d,start_args({request_source='programmatic'}))),'SERVICE-AUTO-OFF','programmatic')
  t.eq(d.files['/run/pair-auto-control.json'],nil,'wrote no intent')
  t.eq(d.files['/etc/auto-resume.json'],nil,'no resume marker')
  -- the integrity code first (Python order), a stale revision before both
  d=world({files={['/run/service-auto.json']=canon.encode(obj({code='SERVICE-AUTO-OFF'})),['/run/integrity.json']=canon.encode(obj({mode='no-auto'}))}})
  t.eq(blockers(M.start(d,start_args())),'INTEGRITY-AUTO-BLOCKED')
  t.eq(blockers(M.start(d,start_args({control_revision=string.rep('b',32)}))),'CONTROL-REVISION-STALE')
  -- another code, a damaged record: the init gate decides, Start proceeds
  for _,text in ipairs({canon.encode(obj({code='OTHER'})),'{bad',canon.encode(arr({1}))}) do
    t.eq(M.start(world({files={['/run/service-auto.json']=text}}),start_args()).accepted,true,text)
  end
end)

t.test('VPN-OWN-176: Start refused while the own VPN module runs VPN (Fable a1279 H2), nothing queued',function()
  for _,mode in ipairs({'on','enabling','restoring'}) do
    local d=world({files={['/etc/homensai-ov/mode.json']=canon.encode(obj({mode=mode}))}})
    t.eq(M.start(d,start_args()),{accepted=false,blockers={'OWN-AUTO-REFUSED'}},mode)
    t.eq(d.calls.preparation,nil,'refused before the preparation')
    t.eq(d.files['/run/pair-auto-control.json'],nil,'wrote no intent')
  end
  t.eq(M.start(world(),start_args()).accepted,true,'no file')
  t.eq(M.start(world({files={['/etc/homensai-ov/mode.json']=canon.encode(obj({mode='off'}))}}),start_args()).accepted,true,'off')
  -- Fable a1280 M1: a damaged file / an unknown mode is `unknown` for the module (its kill switch stays): closed, never open
  for _,text in ipairs({'','{"mode":"o','{bad','null','{}',canon.encode(arr({1})),'{"mode":"frozen"}','{"mode":"ON"}','{"mode":null}','"off"'}) do
    local d=world({files={['/etc/homensai-ov/mode.json']=text}})
    t.eq(M.start(d,start_args()),{accepted=false,blockers={'OWN-AUTO-REFUSED'}},text)
    t.eq(d.files['/run/pair-auto-control.json'],nil,text)
  end
  local d=world();local read=d.read
  d.read=function(p) if p=='/etc/homensai-ov/mode.json' then error('symlink',0) end;return read(p) end
  t.eq(M.start(d,start_args()),{accepted=false,blockers={'OWN-AUTO-REFUSED'}},'unreadable')
end)

t.test('VPN-OWN-176: «Наш VPN» switched on during the preflight is refused under the lock (Fable a1280 M2)',function()
  local P='/etc/homensai-ov/mode.json'
  -- after the first locked check
  local d=world();local prep=d.preparation
  d.preparation=function(s) d.files[P]='{"mode":"enabling"}';return prep(s) end
  t.eq(M.start(d,start_args()),{accepted=false,blockers={'OWN-AUTO-REFUSED'}})
  -- after the start of the second locked block, right before the write
  local e=world();local exists,asked=e.exists,0
  e.exists=function(p)
    if p=='/run/speed-pause.json' then asked=asked+1;if asked==2 then e.files[P]='{"mode":"enabling"}' end end
    return exists(p)
  end
  t.eq(M.start(e,start_args()),{accepted=false,blockers={'OWN-AUTO-REFUSED'}})
  for _,x in ipairs({d,e}) do
    t.eq(x.files['/run/pair-auto-control.json'],nil);t.eq(x.files['/etc/auto-resume.json'],nil)
  end
end)

t.test('A81-10: one truth table - a missing mode.json is off only without a takeover mark (control_request.own_vpn_state)',function()
  local P='/etc/homensai-ov/mode.json'
  t.eq(M.own_vpn_state(world(),P),'off')
  for _,m in ipairs(M.OWN_MARKS) do
    local d=world({files={['/etc/homensai-ov/'..m]='x'}})
    t.eq(M.own_vpn_state(d,P),'unknown',m)
    t.eq(M.start(d,start_args()),{accepted=false,blockers={'OWN-AUTO-REFUSED'}},m)
    t.eq(M.own_vpn_state(world({files={['/etc/homensai-ov/'..m]='x',[P]='{"mode":"off"}'}}),P),'off',m)
  end
  for text,want in pairs({['{"mode":"on"}']='on',['{"mode":"enabling"}']='enabling',['{"mode":"restoring"}']='restoring',['{dam']='unknown',
      ['']='unknown',['[1]']='unknown',['{"mode":"x"}']='unknown'}) do
    t.eq(M.own_vpn_state(world({files={[P]=text}}),P),want,text)
  end
  -- monitor.lua asks the same table on real files (server_pick never rewrites GL's profiles while the module may own the tunnels)
  local mon=require('monitor')
  local d=os.tmpname();os.remove(d);assert(os.execute("mkdir -p '"..d.."/gl-neutral'"))
  local function put(p,text) local f=assert(io.open(d..'/'..p,'wb'));f:write(text);f:close() end
  t.eq(mon.own_vpn_owns_tunnels(d..'/mode.json'),false,'no file, no mark')
  put('gl-neutral/99-vpn-client-tunnel-switch','x')
  t.eq(mon.own_vpn_owns_tunnels(d..'/mode.json'),true,'no file, a parked GL hotplug')
  put('mode.json','{"mode":"off"}');t.eq(mon.own_vpn_owns_tunnels(d..'/mode.json'),false,'explicit off')
  put('mode.json','{dam');t.eq(mon.own_vpn_owns_tunnels(d..'/mode.json'),true,'damaged')
  os.execute("rm -rf '"..d.."'")
end)

t.test('A81-09: the Start claim comes first - «Наш VPN» writing after it wins, the module sees it while it stands',function()
  local P='/etc/homensai-ov/mode.json'
  -- the module writes 'enabling' right after the claim (the injected interleaving): refused, no intent, the claim gone
  local d=world();local write=d.write
  d.write=function(p,text) write(p,text);if p=='/run/auto-claim.json' then d.files[P]='{"mode":"enabling"}' end end
  t.eq(M.start(d,start_args()),{accepted=false,blockers={'OWN-AUTO-REFUSED'}})
  t.eq(d.files['/run/pair-auto-control.json'],nil);t.eq(d.files['/run/auto-claim.json'],nil)
  -- the other order: the claim stands while mode.json is read right before the intent, then it goes
  local e=world();local read,seen=e.read,{}
  e.read=function(p) if p==P then seen[#seen+1]=e.files['/run/auto-claim.json']~=nil end;return read(p) end
  t.eq(M.start(e,start_args()).accepted,true)
  t.eq(seen[#seen],true,'the last read of mode.json under the claim')
  t.eq(e.files['/run/auto-claim.json'],nil)
  t.eq(type(e.files['/run/pair-auto-control.json']),'string')
  -- a failed intent write still removes the claim
  local f=world({write_fails={['/run/pair-auto-control.json']=true}})
  pcall(M.start,f,start_args())
  t.eq(f.files['/run/auto-claim.json'],nil)
end)

t.test('start: what Lua cannot decide without waiting goes to agent.py, nothing written',function()
  local cases={
    {locked=true},
    {files={['/run/speed-pause.json']='{}'}},
    {policy=false},
    {policy='{bad'},
    {prep={checks={{code='PREP-SOURCE-AUTOSTART',state='fail'}}}},
    {prep={checks={{code='PREP-HNAT-CONFIG',state='unknown'}}}},
    {policy=canon.encode(obj({settings=obj({native_trial=TRIAL})}))},
    {state=obj({phase='HELD',id=string.rep('c',32),recovery_error='PAIR-EXTERNAL-POLICY-CHANGE'})},
  }
  for i,over in ipairs(cases) do
    local d=world(over)
    t.truthy(M.start(d,start_args())==M.FALLBACK,'case '..i)
    t.eq(d.files['/run/pair-auto-control.json'],nil,'case '..i..' wrote nothing')
  end
end)

-- MT3000 03.11.2026 (2.1.0-alpha6): the owner changed VPN clients in the GL panel; Auto HELD with
-- PAIR-EXTERNAL-POLICY-CHANGE, a new ovpnclient1 (auto unset) and the stock boot link back. The owner's Start goes to
-- agent.py BEFORE the preparation snapshot: there pair_auto.release_for_start hands the session over under the
-- control lock, then auto_prepare repairs and pair_auto.request queues (test_held_start_handover.py,
-- test_lua_control_request.py). Before, the hand-over came only after preparation, which refuses while HELD.
local HELD=obj({phase='HELD',id=string.rep('c',32),recovery_error='PAIR-EXTERNAL-POLICY-CHANGE',owned=arr({'wgclient1','ovpnclient2'})})
local HELD_PREP={checks={{code='PREP-SOURCE-AUTOSTART',state='pass'},{code='PREP-TARGET-AUTOSTART',state='fail'},
  {code='PREP-STOCK-VPN-BOOT',state='fail'}}}
local OFF=canon.encode(obj({mode='off',revision=string.rep('e',32),time=canon.float(NOW-600),request_source='manual'}))
local function copy_of(row,over) local c=canon.decode(canon.encode(row));for k,v in pairs(over or {}) do c[k]=v end;return c end

t.test('start: the owners Start on a session HELD by an outside change goes to agent.py before preparation',function()
  for _,code in ipairs({'PAIR-EXTERNAL-POLICY-CHANGE','PAIR-EXTERNAL-NETWORK-CHANGE','PAIR-EXTERNAL-CONFIG-CHANGE','SOURCE-ORDER-MISMATCH'}) do
    for _,journal in ipairs({obj(),obj({phase='ROLLED-BACK'})}) do
      local d=world({state=copy_of(HELD,{recovery_error=code}),journal=journal,prep=HELD_PREP,files={['/run/pair-auto-control.json']=OFF}})
      t.truthy(M.start(d,start_args())==M.FALLBACK,code)
      t.eq(d.calls.preparation,nil,code..': agent.py hands over first, then prepares')
      t.eq(d.files['/run/pair-auto-control.json'],OFF,code..': nothing written')
      t.eq(d.files['/etc/auto-resume.json'],nil)
    end
  end
  t.truthy(M.held_by_outside_change(world({state=HELD})),'no intent at all')
end)

t.test('start: no early hand-over for a busy journal, a Stop, other codes, an active intent or a non-owner Start',function()
  -- a held/committed journal: Lua answers itself, nothing handed over or written
  for _,phase in ipairs({'COMMITTED','HELD-ON-RESERVE','APPLYING','RESTORING'}) do
    local d=world({state=HELD,journal=obj({phase=phase}),prep=HELD_PREP,files={['/run/pair-auto-control.json']=OFF}})
    t.eq(blockers(M.start(d,start_args())),'TRANSACTION-IN-PROGRESS',phase)
    t.eq(d.files['/run/pair-auto-control.json'],OFF,phase)
  end
  -- Stop rotated the revision: the Start that was pending is refused
  local d=world({state=HELD,prep=HELD_PREP,files={['/run/pair-auto-control.json']=OFF,
    ['/run/auto-control-revision.json']=canon.encode(obj({revision=string.rep('b',32)}))}})
  t.eq(blockers(M.start(d,start_args())),'CONTROL-REVISION-STALE')
  t.eq(d.files['/run/pair-auto-control.json'],OFF)
  -- a preparation record to recover/restart for decides first
  d=world({state=HELD,prep=HELD_PREP,blocker='PREPARATION-RECOVERY-REQUIRED',files={['/run/pair-auto-control.json']=OFF}})
  t.eq(blockers(M.start(d,start_args())),'PREPARATION-RECOVERY-REQUIRED')
  t.eq(d.calls.preparation,nil)
  -- other HELD codes, an active intent, a programmatic/test Start: the ordinary order (snapshot first)
  d=world({state=copy_of(HELD,{recovery_error='UNSAFE-GUARD-DEVICE'}),files={['/run/pair-auto-control.json']=OFF}})
  t.eq(blockers(M.start(d,start_args())),'PAIR-RECOVERY-REQUIRED')
  t.truthy(d.calls.preparation~=nil)
  local on=canon.encode(obj({mode='on',revision=REV,time=canon.float(NOW),id=string.rep('d',32)}))
  t.eq(M.held_by_outside_change(world({state=HELD,files={['/run/pair-auto-control.json']=on}})),false,'an active intent')
  t.eq(M.held_by_outside_change(world({state_error=true})),false,'an unreadable state')
  t.eq(M.held_by_outside_change(world({state=copy_of(HELD,{phase='STOPPED'})})),false,'a stopped session')
  for _,source in ipairs({'programmatic','test','browser'}) do
    d=world({state=HELD,prep={checks={}},files={['/run/pair-auto-control.json']=OFF}})
    t.truthy(M.start(d,start_args({request_source=source}))==M.FALLBACK,source..': release_session in pair_auto.request, as before')
    t.truthy(d.calls.preparation~=nil,source..': preparation snapshot first, as before')
  end
end)

-- a12-45 (Nano round 12 finding 6): while ROLLBACK-GIVEN-UP is published the boot/restart resume of the owner's Auto is the owner's
-- recovery too (agent.py: auto_control.start); another programmatic Start is refused as before. Python: test_auto_control
-- test_a1245_the_boot_resume_of_the_owners_auto_ends_rollback_given_up
t.test('start: a1245 the boot resume of the owners Auto goes to the give-up recovery (agent.py)',function()
  local given=canon.encode(obj({state='BLOCKED',alarm='ROLLBACK-GIVEN-UP'}))
  local keep=M.owner_resume_wanted
  for _,wanted in ipairs({true,false}) do
    M.owner_resume_wanted=function() return wanted end
    local d=world({journal=obj({phase='RESTORING'}),files={['/run/native-status.json']=given}})
    local ok,reply=pcall(M.start,d,start_args({request_source='programmatic'}))
    M.owner_resume_wanted=keep
    t.eq(ok,true)
    if wanted then t.truthy(reply==M.FALLBACK,'the owner resume: agent.py')
    else t.eq(blockers(reply),'TRANSACTION-IN-PROGRESS','no owner resume marker: refused as before') end
  end
end)

-- a12-46 (Nano review of -45, X7 confirmed): give_up's own latch (origin give-up) hid the owner's marker, so the -45 branch above was
-- dead (boot_resume.wanted false). Now only that latch + a valid marker + the published alarm hand the resume's Start to agent.py; an
-- owner Stop latch (no origin) keeps it refused. Python: test_a1246_give_up_resume
t.test('start: a1246 give_ups own latch does not hide the owners marker (agent.py); an owner Stop latch does',function()
  local given=canon.encode(obj({state='BLOCKED',alarm='ROLLBACK-GIVEN-UP'}))
  local marker=require('boot_resume').marker(NOW-500)
  for _,case in ipairs({{'give-up',true},{nil,false}}) do
    local d=world({journal=obj({phase='RESTORING'}),files={['/run/native-status.json']=given,['/etc/auto-resume.json']=marker,
      ['/etc/native-stop.json']=canon.encode(obj({requested=canon.float(NOW-100),trial=canon.null,all_trials=true,origin=case[1]}))}})
    t.eq(M.owner_resume_wanted(d),false,'the latch is newer than the marker')
    local ok,reply=pcall(M.start,d,start_args({request_source='programmatic'}))
    t.eq(ok,true)
    if case[2] then t.truthy(reply==M.FALLBACK,'give_up latch: the owner resume goes to agent.py')
    else t.eq(blockers(reply),'TRANSACTION-IN-PROGRESS','owner Stop latch: refused') end
  end
end)

t.test('stop: a1246 give_ups own latch never answers the owners Stop (already_requested); his latch has no origin',function()
  local d=world({files={['/etc/native-stop.json']=canon.encode(obj({requested=canon.float(NOW+100),trial=canon.null,all_trials=true,origin='give-up'}))}})
  t.eq(M.stop(d,obj({request_source='manual'})),{queued=true})
  local latch=decode(d,'/etc/native-stop.json')
  t.eq(latch.origin,nil);t.eq(latch.all_trials,true);t.eq(latch.requested.value,NOW+100);t.eq(latch.request_source,'manual')
  t.eq(M.stop(d,obj({request_source='manual'})),{queued=true,already_requested=true},'his own latch answers the next Stop')
end)

------------------------------------------------------------------------------------------------------
-- native_stop
------------------------------------------------------------------------------------------------------
t.test('stop: rotated revision, pair intent off, pending click cancelled, trial latch',function()
  local d=world({files={['/run/pair-auto-control.json']=canon.encode(obj({mode='on',revision=REV,time=canon.float(NOW-50),id=string.rep('c',32)}))}})
  local reply=M.stop(d,obj({request_source='manual'}))
  t.eq(reply,{queued=true})
  local revision=decode(d,'/run/auto-control-revision.json').revision
  t.eq(revision,UUIDHEX,'Stop rotates the revision')
  local pair=decode(d,'/run/pair-auto-control.json')
  t.eq(pair.mode,'off');t.eq(pair.revision,UUIDHEX);t.eq(pair.request_source,'manual');t.truthy(canon.is_float(pair.time))
  t.eq(d.calls.terminalize,1)
  local latch=decode(d,'/etc/native-stop.json')
  t.eq(latch.trial,TRIAL);t.eq(latch.all_trials,nil);t.eq(latch.request_source,'manual');t.truthy(canon.is_float(latch.requested))
  t.eq(M.stop(d,obj()),{queued=true,already_requested=true},'the same trial already latched')
end)

t.test('stop: settings unverified or no trial -> global latch; a later start request is superseded',function()
  local d=world({policy=false})
  t.eq(M.stop(d,obj()),{queued=true,settings_unverified=true})
  local latch=decode(d,'/etc/native-stop.json')
  t.eq(latch.all_trials,true);t.eq(latch.trial,canon.null);t.eq(latch.request_source,'unknown')
  t.eq(d.files['/run/pair-auto-control.json'],nil,'no pair intent file: none is created')
  d=world({policy=canon.encode(obj({settings=obj({native_trial=7})}))})
  t.eq(M.stop(d,obj()).settings_unverified,true,'a non-string trial is unverified')
  d=world({files={['/run/auto-control.json']=canon.encode(obj({mode='on',trial=string.rep('9',32),time=canon.float(NOW-5)}))}})
  t.eq(M.stop(d,obj()),{queued=true})
  t.eq(decode(d,'/etc/native-stop.json').all_trials,true,'start request for another trial: global latch')
  d=world({files={['/etc/native-stop.json']=canon.encode(obj({requested=canon.float(NOW+100),trial=TRIAL})),
    ['/run/auto-control.json']=canon.encode(obj({mode='on',trial=TRIAL,time=canon.float(NOW+200)}))}})
  t.eq(M.stop(d,obj()),{queued=true},'an older latch than the start request is renewed')
  t.eq(decode(d,'/etc/native-stop.json').requested.value,NOW+200,'max(time.time(), previous, the request stamp) (F-155-5)')
end)

-- F-155-5 (fault matrix 09.11.2026): the owner's Stop reaches a legacy Start request stamped just after a latch ahead of a
-- stepped-back clock. Shared cases ../fault_findings_f155_cases.json stop_floor (Python: test_fault_findings_f155.StopFloor).
t.test('stop: shared stop_floor cases (F-155-5)',function()
  local f=assert(io.open((arg[0]:match('^(.*)/[^/]*$') or '.')..'/../fault_findings_f155_cases.json','rb'))
  local cases=canon.decode(f:read('*a')).stop_floor;f:close()
  for _,case in ipairs(cases) do
    local files={['/etc/native-stop.json']=canon.encode(obj({requested=canon.float(NOW+canon.number(case.previous)),trial=TRIAL}))}
    if case.request~=canon.null then
      files['/run/auto-control.json']=canon.encode(obj({mode='on',trial=TRIAL,time=canon.float(NOW+canon.number(case.request))}))
    end
    local d=world({files=files})
    t.eq(M.stop(d,obj({request_source='manual'})).queued,true,case.name)
    local got=canon.number(decode(d,'/etc/native-stop.json').requested)-NOW
    t.truthy(math.abs(got-canon.number(case.latch))<1e-5,case.name..': '..tostring(got))
  end
end)

-- T1 (trace conformance 04.11.2026): the latch against auto-resume.json with the pair mode's empty auto-control.json.
-- Python twin: tests/test_trace_fixes.py StopLatch.
local function wanted(d) return require('boot_resume').wanted(d.read,d.persist) end
local function marker(at) return require('boot_resume').marker(at) end
t.test('T1: a Stop after a later Start refreshes the latch',function()
  local d=world({files={['/etc/native-stop.json']=canon.encode(obj({requested=canon.float(NOW-100),trial=TRIAL})),
    ['/etc/auto-resume.json']=marker(NOW-50)}})
  t.eq(wanted(d),true,'the Start is newer')
  t.eq(M.stop(d,obj({request_source='manual'})),{queued=true},'already_requested: auto-control.json has time 0 in pair mode')
  t.eq(select(2,wanted(d)),'AUTO-RESUME-STOPPED')
  t.eq(M.stop(d,obj({request_source='manual'})),{queued=true,already_requested=true},'a repeated Stop writes nothing')
end)
t.test('T1: a global latch is refreshed too and stays global',function()
  local d=world({files={['/etc/native-stop.json']=canon.encode(obj({requested=canon.float(NOW-100),trial=string.rep('a',32),all_trials=true})),
    ['/etc/auto-resume.json']=marker(NOW-50)}})
  t.eq(M.stop(d,obj()),{queued=true})
  t.eq(select(2,wanted(d)),'AUTO-RESUME-STOPPED')
  t.eq(decode(d,'/etc/native-stop.json').all_trials,true,'a refreshed latch never narrows a global one')
end)
t.test('T1: a wall clock behind the marker still ends the resume (no RTC)',function()
  local d=world({files={['/etc/auto-resume.json']=marker(NOW+3600)}})
  t.eq(M.stop(d,obj()),{queued=true})
  local latch=decode(d,'/etc/native-stop.json')
  t.eq(latch.requested.value,NOW+3600);t.truthy(canon.is_float(latch.requested))
  t.eq(select(2,wanted(d)),'AUTO-RESUME-STOPPED')
end)
t.test('T1: a damaged marker never prevents the Stop',function()
  local d=world({files={['/etc/native-stop.json']=canon.encode(obj({requested=canon.float(NOW-100),trial=TRIAL})),['/etc/auto-resume.json']='{broken'}})
  t.eq(M.stop(d,obj()),{queued=true},'an unreadable marker: the latch is written')
  t.eq(decode(d,'/etc/native-stop.json').requested.value,NOW,'and it keeps a real time')
end)
t.test('T1: the give-up latch (auto_control.stop_latch) with the clock behind the marker wins too',function()
  local ctl=require('auto_control')
  local files={['/etc/auto-resume.json']=marker(NOW+3600),['/run/auto-control-revision.json']=canon.encode(obj({revision=REV}))}
  local env={persist='/etc',runtime='/run',
    run={lock=function(fn) return fn() end,wall=function() return NOW end,
         fs={read=function(p) return files[p] end,write_atomic=function(p,text) files[p]=text end}}}
  local ok,err=pcall(ctl.stop_latch,env,TRIAL)
  t.truthy(ok,tostring(err))
  t.eq(select(2,require('boot_resume').wanted(env.run.fs.read,'/etc')),'AUTO-RESUME-STOPPED')
end)

t.test('stop: fields, held lock, failure test and storage failures',function()
  t.eq(M.stop(world(),obj({request_source='manual',x=1})),{error='RPC-UNEXPECTED-ARGS'})
  local d=world({locked=true})
  t.truthy(M.stop(d,obj())==M.FALLBACK);t.eq(d.files['/etc/native-stop.json'],nil)
  d=world({files={['/run/fault-intent.json']='{}'}})
  t.truthy(M.stop(d,obj())==M.FALLBACK,'Stop + failure-test cleanup stay one Python step');t.eq(d.files['/etc/native-stop.json'],nil)
  d=world({write_fails={['/run/auto-control-revision.json']=true}})
  t.eq(M.stop(d,obj()),{queued=false,code='STOP-UNCONFIRMED'})
  local latch=decode(d,'/etc/native-stop.json')
  t.eq(latch.control_revision_failed,true);t.eq(latch.all_trials,true,'a failed rotation latches every trial')
  d=world({write_fails={['/etc/native-stop.json']=true}})
  t.eq(M.stop(d,obj()),{queued=false,code='STOP-UNCONFIRMED'})
  d=world({terminalize_fails=true})
  t.eq(M.stop(d,obj()),{queued=true},'a damaged click row never prevents Stop')
end)

------------------------------------------------------------------------------------------------------
-- failure test
------------------------------------------------------------------------------------------------------
local function intent_files(extra)
  local data=obj({nonce=NONCE,phase='ACTIVE',started=canon.float(NOW-20),['until']=canon.float(NOW+100),monotonic_until=canon.float(MONO+100),
    profiles=arr({'wireguard:peer_1'}),devices=arr({'wgclient1'}),scope='channel',duration=120,control_revision=REV})
  for k,v in pairs(extra or {}) do data[k]=v end
  return {['/run/fault-intent.json']=canon.encode(obj({data=data,sha256=canon.digest(data)}))}
end

t.test('fault_cancel: no test, fields, a removed table, result and history',function()
  t.eq(M.fault_cancel(world(),obj()),{queued=false,code='FAULT-NOT-ACTIVE'})
  t.eq(M.fault_cancel(world(),obj({x=1})),{queued=false,code='FAULT-FIELDS'})
  local d=world({files=intent_files()})
  t.eq(M.fault_cancel(d,obj()),{queued=true,cleaned=true,code='FAULT-CANCELLED',history_error=canon.null})
  t.eq(decode(d,'/run/fault-cancel.json'),{nonce=NONCE})
  local result=decode(d,'/run/fault-result.json')
  t.eq(result.nonce,NONCE);t.eq(result.cleaned,true);t.eq(result.code,'FAULT-CANCELLED')
  local history=decode(d,'/etc/fault-history.json')
  t.eq(history.sha256,canon.digest(history.data));t.eq(#history.data,1)
  t.eq(history.data[1].code,'FAULT-CANCELLED');t.eq(history.data[1].profiles,{'wireguard:peer_1'});t.eq(history.data[1].duration,120)
  t.eq(d.calls.nft,{'list'})
end)

t.test('fault_cancel: own table deleted under the lock and confirmed; foreign and failing tables refused',function()
  local d=world({files=intent_files(),nft={list={{0,'table inet homensai_vpn_fault { comment "homensai-owned-fault-'..NONCE..'" }'},{1,''}},delete={{0,''}}}})
  t.eq(M.fault_cancel(d,obj()).code,'FAULT-CANCELLED');t.eq(d.calls.nft,{'list','delete','list'})
  d=world({files=intent_files(),nft={list={{0,'table inet homensai_vpn_fault { comment "homensai-owned-fault-other" }'}}}})
  t.eq(M.fault_cancel(d,obj()),{accepted=false,code='FAULT-FOREIGN-TABLE'})
  d=world({files=intent_files(),nft={list={{2,''}}}})
  t.eq(M.fault_cancel(d,obj()),{accepted=false,code='FAULT-NFT-QUERY-FAILED'})
  d=world({files=intent_files(),nft={list={{0,'homensai-owned-fault-'..NONCE},{0,'homensai-owned-fault-'..NONCE}},delete={{0,''}}}})
  t.eq(M.fault_cancel(d,obj()),{accepted=false,code='FAULT-CLEANUP-UNCONFIRMED'})
  d=world({files=intent_files(),nft={list={{0,'homensai-owned-fault-'..NONCE}},delete={{1,''}}}})
  t.eq(M.fault_cancel(d,obj()),{accepted=false,code='FAULT-TIMEOUT-RULE-FAILED'})
  d=world({files=intent_files(),nft={list={{124,''}}}})
  t.truthy(M.fault_cancel(d,obj())==M.FALLBACK,'a timed-out query: agent.py repeats the idempotent cancel')
end)

t.test('fault_cancel: corrupt intent, held lock, damaged history',function()
  local files=intent_files();files['/run/fault-intent.json']=string.gsub(files['/run/fault-intent.json'],'"phase":"ACTIVE"','"phase":"ARMED"')
  t.eq(M.fault_cancel(world({files=files}),obj()),{accepted=false,code='FAULT-STATE-CORRUPT'})
  t.truthy(M.fault_cancel(world({files=intent_files(),locked=true}),obj())==M.FALLBACK)
  files=intent_files();files['/etc/fault-history.json']='{"data":[],"sha256":"0"}'
  local d=world({files=files})
  t.eq(M.fault_cancel(d,obj()).history_error,'FAULT-HISTORY-UNAVAILABLE')
  t.eq(d.files['/etc/fault-history.json'],'{"data":[],"sha256":"0"}','a damaged history is not overwritten')
end)

t.test('fault_start: the locked refusals in Lua, every start goes to agent.py',function()
  local d=world({files={['/run/auto-control-revision.json']='{"revision":"x"}'}})
  t.eq(M.fault_start(d,obj()),{accepted=false,code='FAULT-CONTROL-CHANGED'})
  d=world({files=intent_files()})
  t.eq(M.fault_start(d,obj({profile='wireguard:peer_1',scope='channel',duration=60})),{accepted=false,code='FAULT-ALREADY-ACTIVE'})
  local files=intent_files({monotonic_until=canon.float(MONO-1)})
  t.truthy(M.fault_start(world({files=files}),obj())==M.FALLBACK,'an elapsed test')
  files=intent_files();files['/run/fault-result.json']=canon.encode(obj({nonce=NONCE,cleaned=true}))
  t.truthy(M.fault_start(world({files=files}),obj())==M.FALLBACK,'a cleaned test')
  t.truthy(M.fault_start(world(),obj())==M.FALLBACK,'no test yet')
  t.truthy(M.fault_start(world({locked=true}),obj())==M.FALLBACK)
  files=intent_files();files['/run/fault-intent.json']='{"data":{},"sha256":"x"}'
  t.eq(M.fault_start(world({files=files}),obj()),{accepted=false,code='FAULT-STATE-CORRUPT'})
end)

-- plan item 54 (audit F-16): a package install/upgrade/removal holds /etc/maintenance.json (maintenance.lua)
t.test('start: refused during a package operation, nothing written; a stale marker never blocks',function()
  local active=canon.encode(obj({action='upgrade',time=canon.float(NOW-5)}))
  local d=world({files={['/etc/maintenance.json']=active}})
  t.eq(blockers(M.start(d,start_args())),'MAINTENANCE-IN-PROGRESS')
  t.eq(d.files['/run/pair-auto-control.json'],nil)
  local stale=world({files={['/etc/maintenance.json']=canon.encode(obj({action='upgrade',time=canon.float(NOW-2000)}))}})
  t.eq(M.start(stale,start_args()).accepted,true,'a stale marker (power cut mid-upgrade) blocks nothing')
  -- F-16: the guard marks under the same lock between the first check and the write: the second lock refuses
  local raced=world();local real=raced.try_lock;local n=0
  raced.try_lock=function(fn) n=n+1;if n==2 then raced.files['/etc/maintenance.json']=active end;return real(fn) end
  t.eq(blockers(M.start(raced,start_args())),'MAINTENANCE-IN-PROGRESS')
  t.eq(raced.files['/run/pair-auto-control.json'],nil)
  -- the failure test goes to agent.py, which refuses it first (agent.maintenance_refusal)
  t.eq(M.fault_start(world({files={['/etc/maintenance.json']=active}}),obj()),M.FALLBACK)
end)

t.test('R25: firewall flow offloading refuses the pair Start before accepting, nothing written',function()
  local function policy(fw,mode)
    return canon.encode(obj({settings=obj({pair_auto_mode=mode or MODE,native_trial=TRIAL}),sections=arr(),firewall_defaults=fw}))
  end
  for i,row in ipairs({obj({['.name']='d',flow_offloading='1'}),obj({['.name']='d',flow_offloading='0',flow_offloading_hw='1'})}) do
    local d=world({policy=policy(arr({row}))})
    t.eq(M.start(d,start_args()),{accepted=false,blockers={'FLOW-OFFLOAD-ENABLED'}},'case '..i)
    t.eq(d.files['/run/pair-auto-control.json'],nil,'case '..i..' wrote nothing')
    t.eq(d.files['/etc/auto-resume.json'],nil,'case '..i..' no resume marker')
    t.eq(d.calls.preparation,nil,'case '..i..' refused before the preparation snapshot')
  end
  -- refused before the hand-over / auto_prepare fallbacks (auto_control.start: right after auto_blocker)
  local d=world({policy=policy(arr({obj({flow_offloading='1'})})),prep={checks={{code='PREP-HNAT-CONFIG',state='fail'}}}})
  t.eq(blockers(M.start(d,start_args())),'FLOW-OFFLOAD-ENABLED')
  -- auto_blocker first, as in Python
  d=world({policy=policy(arr({obj({flow_offloading='1'})})),blocker='PREPARATION-RESTART-REQUIRED'})
  t.eq(blockers(M.start(d,start_args())),'PREPARATION-RESTART-REQUIRED')
  -- off / absent / null / unreadable rows: accepted as before (begin()'s choose() keeps the final word)
  for i,fw in ipairs({arr({obj({flow_offloading='0',flow_offloading_hw='0'})}),arr({obj({flow_offloading=canon.null})}),arr(),
                      canon.null,arr({'x',obj({flow_offloading='1'})})}) do
    t.eq(M.start(world({policy=policy(fw)}),start_args()).accepted,true,'off case '..i)
  end
  -- the legacy certified-trial Start stays with agent.py (readiness refuses it there)
  t.eq(M.start(world({policy=policy(arr({obj({flow_offloading='1'})}),'certified')}),start_args()),M.FALLBACK)
  t.eq(M.flow_offload_blocker(canon.decode('{"firewall_defaults":[{"flow_offloading":"1"}]}')),'FLOW-OFFLOAD-ENABLED')
end)

t.run()
