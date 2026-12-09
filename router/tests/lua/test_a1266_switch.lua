-- a12-66 (private/fix-a1266/SWITCH-FIX.ru.md): the pair switch that never waits for GL's rtp2.sh.
-- Live 21.11.2026 (SRV-SINGLE-TEST a1/a3/a5, a4): every WG->OpenVPN switch ran rtp2.sh, which did not finish in ~50 s while GL re-raised the
-- dead WireGuard -> COMMAND-FAILED -> give-up; a return took 221 s. Here: the shared rules (switch_nowait_cases.json), the pair-only plan of
-- the lane layout (fast_policy skip, kernel.prepare_lanes / verify_lanes), the backend glue (apply_fast with lanes, fast_ready, fast_drift)
-- and the transaction (no GL waits after the direct write, GL-busy tolerated only then, bounded re-assert, the old path unchanged when off).
-- Python twin: tests/test_a1266_switch.py
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/auto_harness.lua')
local canon=t.canon
local S=require('switch_nowait')
local fp=require('fast_policy')
local k=require('kernel')
local T=require('transaction')
t.replace=t.replace or function(text,old,new)
  local a,b=string.find(text,old,1,true);if not a then error('replace: not found: '..old,2) end
  return string.sub(text,1,a-1)..new..string.sub(text,b+1)
end

local function read_cases()
  local f=assert(io.open(t.here..'/../switch_nowait_cases.json','rb'));local text=f:read('*a');f:close()
  return canon.decode(text)
end
local function lines_capture(fn)
  local durable=require('durable');local real=durable.log;local lines={}
  durable.log=function(line) lines[#lines+1]=line end
  local ok,err=pcall(fn)
  durable.log=real
  if not ok then error(err,0) end
  return lines
end
local function has(lines,prefix) for _,l in ipairs(lines) do if string.sub(l,1,#prefix)==prefix then return true end end;return false end
local function count(lines,prefix) local n=0;for _,l in ipairs(lines) do if string.sub(l,1,#prefix)==prefix then n=n+1 end end;return n end

------------------------------------------------------------------------------------------------------
-- shared cases
------------------------------------------------------------------------------------------------------
t.test('switch_nowait: every shared case gives the Python result (enabled, gate, active, reassert, lanes_above)',function()
  local c=read_cases()
  t.eq(S.REASSERT_LIMIT,c.limit);t.eq(S.REASSERT_SPACING,c.spacing)
  for i,row in ipairs(c.enabled) do t.eq(S.enabled(row.settings),row.expect,'enabled '..i) end
  for i,row in ipairs(c.gate) do t.eq(S.gate(row.blockers,row.has_current),row.expect,'gate '..i) end
  for i,row in ipairs(c.active) do t.eq(S.active(row.facts),row.expect,'active '..i) end
  for i,row in ipairs(c.reassert) do
    local action,st=S.reassert(row.state,row.facts)
    t.eq(action,row.expect.action,'reassert action '..i);t.eq(st.count,row.expect.count,'reassert count '..i)
    local last=st.last;if last==nil then last=canon.null end
    t.eq(last,row.expect.last,'reassert last '..i)
  end
  for i,row in ipairs(c.lanes_above) do t.eq(S.lanes_above(row.mangle,row.skip),row.expect,'lanes_above '..i) end
  t.eq(S.COMMIT_HOLD,c.commit_hold)
  for i,row in ipairs(c.hold) do
    local a=row.args
    local function v(x) if x==canon.null then return nil end;return x end
    t.eq(S.hold(v(a[1]),v(a[2]),v(a[3]),v(a[4]),v(a[5])),row.expect,'hold '..i)
  end
  -- Codex R3: the Python shape check (switch_nowait.shape_ok) is the twin of kernel.attest_route
  for i,row in ipairs(c.shape) do
    local ok=pcall(function() k.attest_route(k.parse_mangle(k.snapshot(row.mangle)),row.order) end)
    t.eq(ok,row.expect,'shape '..i)
  end
end)

------------------------------------------------------------------------------------------------------
-- the pair-only plan of the lane layout
------------------------------------------------------------------------------------------------------
local J='-A ROUTE_POLICY -m addrtype ! --dst-type LOCAL -j TUNNEL%s_ROUTE_POLICY'
local function lane_chain(id,mark)
  return string.format('-A TUNNEL%s_ROUTE_POLICY -m comment --comment "TUNNEL%s rule for set mark" -m mark --mark 0x0/0xf000 -m set --match-set dst_net%s dst -j MARK --set-xmark %s/0xf000\n'
    ..'-A TUNNEL%s_ROUTE_POLICY -m mark --mark 0x0/0xf000 -m set --match-set dst_net%s dst -j DROP\n',id,id,id,mark,id,id)
end
-- the live lane layout of the MT3000 stand 21.11 (lanes 676, 9231 above the pair 5841 WG / 4192 OpenVPN), the pair on the WG primary
local function lane_mangle(first,second)
  return table.concat({'*mangle',':PREROUTING ACCEPT [0:0]',':ROUTE_POLICY - [0:0]',':TUNNEL676_ROUTE_POLICY - [0:0]',':TUNNEL9231_ROUTE_POLICY - [0:0]',
    ':TUNNEL4192_ROUTE_POLICY - [0:0]',':TUNNEL5841_ROUTE_POLICY - [0:0]',':TUNNEL10100_LOCAL_POLICY - [0:0]',
    '-A ROUTE_POLICY -m connmark ! --mark 0x0/0xf000 -j CONNMARK --restore-mark --nfmask 0xf000 --ctmask 0xf000',
    '-A ROUTE_POLICY -p udp -m addrtype --dst-type LOCAL -m udp --dport 53 -j RETURN',
    J:format('676'),J:format('9231'),J:format(first),J:format(second),
    '-A TUNNEL10100_LOCAL_POLICY -m comment --comment "TUNNEL10100 rule for set mark" -m connmark --mark 0x0/0xf000 -m mark --mark 0x0/0xf000 -m owner --gid-owner 20000 -j MARK --set-xmark 0x1000/0xf000',
    '-A TUNNEL4192_ROUTE_POLICY -m comment --comment "TUNNEL4192 rule for set mark" -m mark --mark 0x0/0xf000 -j MARK --set-xmark 0xc000/0xf000',
    '-A TUNNEL4192_ROUTE_POLICY -m mark --mark 0x0/0xf000 -j DROP',
    '-A TUNNEL5841_ROUTE_POLICY -m comment --comment "TUNNEL5841 rule for set mark" -m mark --mark 0x0/0xf000 -j MARK --set-xmark 0x2000/0xf000',
    '-A TUNNEL5841_ROUTE_POLICY -m mark --mark 0x0/0xf000 -j DROP'},'\n')..'\n'..lane_chain('676','0x1000')..lane_chain('9231','0xb000')..'COMMIT\n'
end
local LUCI=table.concat({"route_policy.gl_process_vpn=rule_process","route_policy.gl_process_vpn.tunnel_id='10100'","route_policy.gl_process_vpn.enabled='1'",
  "route_policy.gl_process_vpn.mark='0x1000'","route_policy.@rule[0].tunnel_id='676'","route_policy.@rule[1].tunnel_id='9231'",
  "route_policy.@rule[2].tunnel_id='4192'","route_policy.@rule[3].tunnel_id='5841'"},'\n')..'\n'  -- the committed order: OpenVPN first
local SKIP={['676']=true,['9231']=true}

t.test('lane layout: refused without the skip (the old path: rtp2.sh), the pair alone with it; lanes and the local mark stay',function()
  t.code('FAST-RULES',fp.uci_rules,LUCI)
  local order,lt,lm=fp.uci_rules(LUCI,SKIP)
  t.eq(order,{'4192','5841'});t.eq(lt,'10100');t.eq(lm,'0x1000')
  local rules={order=order,local_tunnel=lt,local_mark=lm}
  local before=k.snapshot(lane_mangle('5841','4192'))
  t.code('FAST-ROUTE-CHAIN',k.prepare,rules,before)
  local plan=k.prepare_lanes(rules,before,SKIP)
  t.eq(plan.changed,true);t.eq(plan.old_first,'5841');t.eq(plan.old_mark,'0x2000')
  local route={};for line in plan.payload:gmatch('[^\n]+') do if line:sub(1,16)=='-A ROUTE_POLICY ' then route[#route+1]=line end end
  t.eq({route[3],route[4],route[5],route[6]},{J:format('676'),J:format('9231'),J:format('4192'),J:format('5841')},'only the pair jumps swap')
  t.truthy(plan.payload:find('--set-xmark 0x1000/0xf000',1,true),'the local chain keeps the mark of the first lane')
  -- after the restore the same plan has nothing left and the full shape attests in the new order
  t.eq(k.verify_lanes(rules,k.snapshot(lane_mangle('4192','5841')),SKIP),true)
  t.code('FAST-PATH-UNVERIFIED',k.verify_lanes,rules,k.snapshot(lane_mangle('5841','4192')),SKIP)
end)

t.test('lane layout: a graph the swap cannot make GL-exact is FAST-GRAPH-SHAPE before any write (the vendor rebuild repairs it)',function()
  local order,lt,lm=fp.uci_rules(LUCI,SKIP)
  local rules={order=order,local_tunnel=lt,local_mark=lm}
  local function shape(text) local ok,err=pcall(k.prepare_lanes,rules,k.snapshot(text),SKIP);t.eq(ok,false);t.truthy(fp.is_unsupported(err));return err.code end
  local good=lane_mangle('5841','4192')
  t.eq(shape(t.replace(good,' -m set --match-set dst_net676 dst -j DROP',' -j DROP')),'FAST-GRAPH-SHAPE')  -- a broken lane chain
  t.eq(shape(t.replace(good,'-A TUNNEL4192_ROUTE_POLICY -m mark --mark 0x0/0xf000 -j DROP\n','')),'FAST-GRAPH-SHAPE')  -- a pair chain without its DROP
  -- a lane jump below the pair: the pair jumps are not adjacent -> refused by the plan itself
  local below=t.replace(t.replace(good,J:format('9231')..'\n',''),J:format('4192')..'\n',J:format('4192')..'\n'..J:format('9231')..'\n')
  t.eq(shape(below),'FAST-GRAPH-SHAPE','a lane jump below the pair is not the lane layout of GL')
end)

------------------------------------------------------------------------------------------------------
-- backend glue: apply_fast(lanes), fast_ready, fast_drift (fake router + fake runner)
------------------------------------------------------------------------------------------------------
local function glue()
  package.preload['sys']=package.preload['sys'] or function() return {} end
  local fake=require('backend_fake')
  local backend_mod=require('backend')
  local O,A=canon.object,canon.array
  local w={wall=1761830400,clock=1000,runtime='/run/hv',files={['/etc/glversion']='4.11.0\n',['/tmp/sysinfo/board_name']='glinet,mt3000-snand\n',
    ['/etc/config/homensai_vpn']="config main 'main'\n\toption fast_switch '1'\n"},dirs={['/var/run']={},['/proc']={}},
    ubus={['system board']=O({board_name='glinet,mt3000-snand'})},commands={['nft --version']={rc=0,out='nftables\n'}},
    scripts={['/usr/lib/homensai-vpn/native_policy.lua']=canon.encode(O({sections=A({}),settings=O({}),firewall_defaults=A({}),hnat_enable='0',ipv6='0',lan='br-lan'}))..'\n',
      ['/usr/lib/homensai-vpn/inventory.lua']=canon.encode(O({profiles=A({}),servers=A({}),settings=O({}),native_candidates=O({}),wan_interfaces=A({})}))},chunks={},mtimes={}}
  local sys=fake.new(w)
  package.loaded['instant_switch']=dofile(t.here..'/../../files/usr/lib/homensai-vpn/lua/instant_switch.lua')  -- the harness preloads a stub
  local B=backend_mod.new(sys)
  local env={run={wall=sys.wall,clock=sys.clock,lock=function(fn) return fn() end,require_revision=function() end,fenced=function(r,fn) return fn() end,
    fs={read=function(p) return w.files[p] end}},runtime='/run/hv',persist='/etc/hv',stop=function() return false end,sleep=function() end}
  B.bind(env);env.backend=B
  local R={kernel=lane_mangle('5841','4192'),uci=LUCI,restores={},conntrack={}}
  local runner={capture=function(name) if name=='iptables_save' then return R.kernel end;if name=='uci_show' then return R.uci end;error('capture '..name) end,
    uci_cursor=function() return nil end,
    restore=function(payload)
      R.restores[#R.restores+1]=payload
      -- the fake kernel applies the ROUTE_POLICY of the payload (iptables-restore --noflush replaces the listed chains)
      local route={};for line in payload:gmatch('[^\n]+') do if line:sub(1,16)=='-A ROUTE_POLICY ' then route[#route+1]=line end end
      local out,done={},false
      for line in (R.kernel):gmatch('([^\n]*)\n') do
        if line:sub(1,16)=='-A ROUTE_POLICY ' then if not done then for _,r in ipairs(route) do out[#out+1]=r end;done=true end
        else out[#out+1]=line end
      end
      R.kernel=table.concat(out,'\n')..'\n'
    end,
    conntrack_delete=function(mark) R.conntrack[#R.conntrack+1]=mark;return 0 end}
  package.loaded['runner']=runner
  B.lane_tunnels=function() return {['676']=true,['9231']=true} end
  return B,R,w
end

t.test('backend: apply_fast takes the lane layout only when asked (the transaction of a no-wait switch); ready / drift read-only',function()
  local saved,saved_is=package.loaded['runner'],package.loaded['instant_switch']
  local ok,err=pcall(function()
    local B,R,w=glue()
    -- not asked (rollback, rescue, repair, boot): the lane layout stays unsupported -> apply() uses the vendor rebuild as before
    local ok1,e1=pcall(B.apply_fast,nil,false);t.eq(ok1,false);t.eq(type(e1)=='table' and e1.code or tostring(e1),'FAST-RULES')
    t.eq(B.fast_ready(false),false)
    local ready,why=B.fast_ready(true);t.eq(ready,true,tostring(why))
    t.eq(#R.restores,0,'fast_ready never writes')
    t.eq(B.fast_drift(true),true,'UCI says OpenVPN first, the kernel still WG first')
    local result=B.apply_fast(nil,true)
    t.eq(result.used,true);t.eq(result.changed,true);t.eq(result.lanes,2);t.eq(#R.restores,1);t.eq(R.conntrack,{'0x2000'})
    t.eq(B.fast_drift(true),false,'after the write the kernel follows UCI')
    -- GL rebuilt from the old order: drift, and the re-assert writes it back
    R.kernel=lane_mangle('5841','4192')
    t.eq(B.fast_drift(true),true)
    B.fast_reassert(nil,true);t.eq(B.fast_drift(true),false);t.eq(#R.restores,2)
    -- GL mid-rebuild (a pair chain missing): cannot be planned now -> nil (the attestation decides)
    R.kernel=t.replace(lane_mangle('5841','4192'),'-A TUNNEL4192_ROUTE_POLICY -m mark --mark 0x0/0xf000 -j DROP\n','')
    t.eq(B.fast_drift(true),nil)
    -- the owner settings: switch_nowait default on, '0' off; fast_switch '0' -> not ready
    t.eq(B.switch_nowait_enabled(),true)
    w.files['/etc/config/homensai_vpn']="config main 'main'\n\toption fast_switch '1'\n\toption switch_nowait '0'\n"
    t.eq(B.switch_nowait_enabled(),false)
    w.files['/etc/config/homensai_vpn']="config main 'main'\n\toption fast_switch '0'\n"
    t.eq(select(2,B.fast_ready(true)),'FAST-SWITCH-OFF')
  end)
  package.loaded['runner']=saved;package.loaded['instant_switch']=saved_is
  if not ok then error(err,0) end
end)

------------------------------------------------------------------------------------------------------
-- the transaction (fake backend of auto_harness)
------------------------------------------------------------------------------------------------------
local function pair_attempt(env,extra)
  local opts={control_revision=env.revision,pair_session_order=canon.array({'r1','r2'}),
    probe_evidence=canon.object({source_streak_met=true,reserve_streak_met=true,required_failures=3,required_successes=2})}
  for key,v in pairs(extra or {}) do opts[key]=v end
  return T.attempt(env,env.backend.selection,env.run.wall()+3600,false,opts)
end
-- the no-wait methods on the fake backend; opts.setting/ready/busy_after_write/drift_writes(n: GL rewrites the old order n times)
local function nowait_env(opts)
  opts=opts or {}
  local env=t.env()
  local B=env.backend
  B.switch_nowait_enabled=function() return opts.setting~=false end
  B.fast_ready=function(lanes) if opts.ready==false then return false,'FAST-GRAPH-SHAPE' end;return lanes==true end
  B.reasserts=0
  local apply=B.apply
  B.apply=function(write)
    apply(write)
    B.fast_path={used=B.fast_lanes==true,changed=true,swap_ms=9.5,lanes=2,reason=B.fast_lanes and nil or 'FAST-RULES'}
    if opts.busy_after_write then B.busy=true end  -- GL starts re-raising the dead source right after our write
  end
  B.diagnostic=function()
    if B.busy then return {'VENDOR-WORKER-BUSY'},B.selection end
    if B.settling then return {'VENDOR-SETTLING'},nil end
    return {},B.selection
  end
  B.fast_drift=function() return table.concat(B.kernel,',')~=table.concat(B.uci,',') end
  B.fast_reassert=function() B.reasserts=B.reasserts+1;B.kernel={B.uci[1],B.uci[2]} end
  local rewrites=opts.drift_writes or 0
  B.on_probe=function()
    if rewrites>0 and B.uci[1]=='r2' then rewrites=rewrites-1;B.kernel={'r1','r2'} end  -- GL's late rebuild from the order before our commit
  end
  return env
end

t.test('no-wait switch: GL busy right after the direct write -> no transient wait, COMMITTED, kernel attested, VPN-only guard',function()
  local env=nowait_env({busy_after_write=true})
  local lines=lines_capture(function() pair_attempt(env) end)
  local j=t.journal(env)
  t.eq(j.phase,'COMMITTED');t.eq(env.backend.kernel,{'r2','r1'});t.eq(j.rtp_dispatched,true)
  for _,s in ipairs(env.slept) do t.truthy(s~=T.VERIFY_POLL,'no VERIFY_POLL wait for GL') end
  t.truthy(has(lines,'PAIR-FAST-SWITCH-NOWAIT:'),'the switch names its direct write')
  t.eq(count(lines,'PAIR-FAST-VENDOR-BUSY-IGNORED:'),1,'one line per transaction')
  t.eq(env.backend.guard_calls[1],'full');t.eq(env.backend.guard_calls[#env.backend.guard_calls],'vpn-only')
  t.eq(env.backend.guarded,true,'the kill switch is never opened')
end)

t.test('setting off (switch_nowait 0): the same GL busy waits and refuses VENDOR-WORKER-BUSY as before, rolled back',function()
  local env=nowait_env({setting=false,busy_after_write=true})
  local lines=lines_capture(function() t.eq(pcall(pair_attempt,env),false) end)
  local j=t.journal(env)
  t.truthy(j.phase~='COMMITTED');t.eq(j.failure_code,'VENDOR-WORKER-BUSY')
  local waited=0;for _,s in ipairs(env.slept) do if s==T.VERIFY_POLL then waited=waited+1 end end
  t.truthy(waited>0,'the old bounded wait for GL ran')
  t.eq(has(lines,'PAIR-FAST-'),false,'nothing of the new path')
  t.eq(env.backend.guarded,true)
end)

t.test('the direct write cannot take the graph (FAST-GRAPH-SHAPE): PAIR-FAST-FALLBACK, then the old rules',function()
  local env=nowait_env({ready=false,busy_after_write=true})
  local lines=lines_capture(function() t.eq(pcall(pair_attempt,env),false) end)
  t.eq(t.journal(env).failure_code,'VENDOR-WORKER-BUSY')
  t.truthy(has(lines,'PAIR-FAST-FALLBACK:'))
  t.eq(has(lines,'PAIR-FAST-SWITCH-NOWAIT:'),false)
end)

-- a12-68 (OVPN-FAST-FIX F2; test_a1266_switch.py a1268): every pair switch leaves its no-wait decision in RAM with the reason
t.test('a1268: the no-wait decision of every pair switch is recorded in RAM (READY, the fast_ready code, FAST-NOWAIT-OFF)',function()
  for _,case in ipairs({{{},true,'READY'},{{ready=false},false,'FAST-GRAPH-SHAPE'},{{setting=false},false,'FAST-NOWAIT-OFF'}}) do
    local env=nowait_env(case[1])
    lines_capture(function() pcall(pair_attempt,env) end)
    local rec=canon.decode(env.run.fs.read(env.runtime..'/'..T.FAST_DECISION))
    t.eq({rec.on,rec.reason},{case[2],case[3]},case[3]);t.truthy(type(rec.tx)=='string',case[3])
  end
end)

t.test('VENDOR-SETTLING (no resolved pair) is never tolerated, even on the no-wait path',function()
  local env=nowait_env()
  local apply=env.backend.apply
  env.backend.apply=function(w) apply(w);env.backend.settling=true end
  lines_capture(function() t.eq(pcall(pair_attempt,env),false) end)
  local j=t.journal(env);t.truthy(j.phase~='COMMITTED');t.eq(j.failure_code,'VENDOR-SETTLING')
end)

t.test('GL rewrites the pair rule once during WAIT-CLIENT: written again (1 of 3), COMMITTED on the destination',function()
  local env=nowait_env({busy_after_write=true,drift_writes=1})
  local lines=lines_capture(function() pair_attempt(env) end)
  t.eq(t.journal(env).phase,'COMMITTED');t.eq(env.backend.kernel,{'r2','r1'})
  t.eq(env.backend.reasserts,1);t.eq(count(lines,'PAIR-FAST-REASSERT:'),1)
end)

t.test('GL keeps rewriting: at most 3 re-asserts, then PAIR-FAST-REASSERT-LIMIT and the normal rollback (never a loop)',function()
  local env=nowait_env({drift_writes=100})
  env.backend.probe_ok=false  -- no confirmation: the loop runs, GL rewrites every probe
  local lines=lines_capture(function() t.eq(pcall(pair_attempt,env),false) end)
  t.eq(env.backend.reasserts,S.REASSERT_LIMIT)
  t.truthy(has(lines,'PAIR-FAST-REASSERT-LIMIT:'))
  local j=t.journal(env)
  t.truthy(j.phase~='COMMITTED','phase '..tostring(j.phase)..' reason '..tostring(j.reason));t.eq(j.failure_code,'PAIR-FAST-REASSERT-LIMIT')
  t.eq(env.backend.guarded,true)
end)

t.test('Codex R1: GL already built the new order (the direct write changed nothing), then reverted: the re-assert journals rtp_dispatched first',function()
  local env=nowait_env({drift_writes=1})
  local apply=env.backend.apply
  env.backend.apply=function(w)  -- GL's rebuild landed before our write: the kernel already follows UCI, nothing for write_command('kernel')
    env.backend.kernel={env.backend.uci[1],env.backend.uci[2]}
    env.backend.fast_path={used=env.backend.fast_lanes==true,changed=false,lanes=2}
  end
  local seen=nil
  local reassert=env.backend.fast_reassert
  env.backend.fast_reassert=function(...) seen=T.journal_read(env).rtp_dispatched;return reassert(...) end
  lines_capture(function() pair_attempt(env) end)
  t.eq(env.backend.reasserts,1);t.eq(seen,true,'journaled before the re-assert write');t.eq(t.journal(env).phase,'COMMITTED')
end)

t.test('Codex R4: GL drifts again inside the 2 s spacing at the commit check -> this pass is deferred, the switch still commits',function()
  local env=nowait_env()
  local B=env.backend
  local canon_=canon
  local pass=0
  -- pass 1: GL reverts, the probe fails; pass 2: re-assert at the loop top, GL reverts again right after it and the probe confirms ->
  -- the commit check sees the drift inside the spacing ('wait'): deferred (before the fix: KERNEL-POLICY-UNVERIFIED with 2 re-asserts left)
  B.probe=function()
    pass=pass+1
    if pass<=2 then B.kernel={'r1','r2'} end
    if pass==1 then return canon_.object({code='VPN-001'}) end
    return canon_.object({code=canon_.null,dns_ok=true,https_success=2})
  end
  local lines=lines_capture(function() pair_attempt(env) end)
  t.eq(t.journal(env).phase,'COMMITTED');t.eq(B.reasserts,2,'deferred, then re-asserted once more after the spacing')
  t.eq(B.kernel,{'r2','r1'});t.eq(has(lines,'PAIR-FAST-REASSERT-LIMIT:'),false)
end)

t.test('Nano X1: GL still busy at the commit check -> COMMITTED waits (LAN already on the destination); a late stale rebuild is re-asserted, then COMMITTED',function()
  local env=nowait_env({busy_after_write=true})
  local B=env.backend
  local busy_until=env.run.clock()+20
  B.vendor_busy=function() return env.run.clock()<busy_until end
  local landed=false
  B.on_probe=function()  -- GL's stale rebuild (read before our commit) lands while the commit waits
    if not landed and env.run.clock()>=busy_until-5 then landed=true;B.kernel={'r1','r2'} end
  end
  local lines=lines_capture(function() pair_attempt(env) end)
  local j=t.journal(env)
  t.eq(j.phase,'COMMITTED');t.eq(B.kernel,{'r2','r1'},'the late drift was written back before COMMITTED');t.eq(B.reasserts,1)
  t.truthy(env.run.clock()>=busy_until,'COMMITTED only after GL went quiet')
  t.truthy(has(lines,'PAIR-FAST-VENDOR-BUSY-IGNORED: GL still busy - COMMITTED waits'))
  t.eq(B.guard_calls[#B.guard_calls],'vpn-only')
end)

t.test('Nano X1: GL busy for ever -> the hold ends after COMMIT_HOLD and the switch commits (no rollback, no give-up)',function()
  local env=nowait_env({busy_after_write=true})
  env.backend.vendor_busy=function() return true end
  lines_capture(function() pair_attempt(env) end)
  t.eq(t.journal(env).phase,'COMMITTED')
end)

t.test('a return (pair_return) takes the same no-wait path and closes the journal on the primary (-65 B1 kept)',function()
  local env=nowait_env({busy_after_write=true})
  env.backend.uci={'r2','r1'};env.backend.kernel={'r2','r1'};env.backend.selection.order=canon.array({'r2','r1'})
  local lines=lines_capture(function()
    T.attempt(env,env.backend.selection,env.run.wall()+3600,false,{control_revision=env.revision,pair_destination='source',pair_return=true,
      pair_session_order=canon.array({'r2','r1'})})
  end)
  local j=t.journal(env)
  t.eq(j.phase,'ROLLED-BACK');t.eq(j.reason,'PRIMARY-STABLY-RECOVERED');t.eq(env.backend.kernel,{'r1','r2'})
  t.truthy(has(lines,'PAIR-FAST-SWITCH-NOWAIT:'))
end)

t.test('a kernel repair (pair_reapply) never takes the no-wait path',function()
  local env=nowait_env()
  local fctx_seen=nil
  local steps=T.apply_steps
  T.apply_steps=function(...) fctx_seen=steps(...);return fctx_seen end
  local ok,err=pcall(function()
    env.backend.selection.order=canon.array({'r1','r2'})
    T.attempt(env,env.backend.selection,env.run.wall()+3600,false,{control_revision=env.revision,pair_destination='source',pair_reapply=true,
      pair_session_order=canon.array({'r1','r2'})})
  end)
  T.apply_steps=steps
  if not ok then error(err,0) end
  t.eq(fctx_seen.nowait,false);t.eq(env.backend.fast_lanes,false)
end)

t.test('power cut after the direct write: the journal says the kernel was written (rtp_dispatched) -> recovery does the full restore',function()
  local env=nowait_env()
  local apply=env.backend.apply
  env.backend.apply=function(w) apply(w);error('power cut',0) end  -- the process dies right after the kernel write
  lines_capture(function() pcall(pair_attempt,env) end)
  local j=t.journal(env)
  t.eq(j.rtp_dispatched,true,'a later recovery never treats it as UCI-only work')
  t.eq(env.backend.fast_lanes,false,'the lane flag never outlives the apply')
end)

t.run()
