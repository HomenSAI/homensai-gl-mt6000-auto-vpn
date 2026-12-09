-- boot_resume.lua: the owner's Start comes back after a power cut (owner decision 31.10.2026, soak trial).
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/harness.lua')
local canon=require('canon')
local M=require('boot_resume')

local FALL={}
-- P5: the flash pair record of a session that began (begin() wrote RUNNING, ran) for request id
function M.begun_record(id)
  local data=canon.object({id=id,phase='RUNNING',ran=true,started=canon.float(1000)})
  return canon.encode(canon.object({data=data,sha256=canon.digest(data)}))
end
-- owner decision 10.11.2026 (RESUMED only with traffic): the supervisor's proof that the channel of session id carries traffic
function M.traffic_record(id) return canon.encode(canon.object({session=id,started=canon.float(1000),role='source',time=canon.float(1000)})) end
local function world(o)
  o=o or {}
  local files={};local clock=o.now or 1000;local mono=o.uptime or 60;local calls={start=0,fallback=0}
  if o.marker~=false then files['/etc/auto-resume.json']=M.marker(o.marker_time or 500) end
  if o.latch then files['/etc/native-stop.json']=canon.encode(canon.object({requested=canon.float(o.latch)})) end
  local intent=canon.object({mode='off'})
  local replies=o.replies or {canon.object({accepted=true,queued=true})}
  local ctx={read=function(p) return files[p] end,exists=function(p) return files[p]~=nil end,
    write_ram=function(p,text) files[p]=text end,now=function() return clock end,uptime=function() return mono end,
    runtime='/run',persist='/etc',FALLBACK=FALL,intent=function() return intent end,revision=function() return string.rep('a',32) end,
    start=function(arguments)
      calls.start=calls.start+1;calls.last=arguments
      local reply=replies[math.min(calls.start,#replies)]
      if canon.is_object(reply) and reply.accepted then
        -- P5: the queued request has an id and its pair session begins (the flash record, ran) - the proof RESUMED needs
        intent=canon.object({mode='on',id=string.format('%032x',calls.start)});files['/etc/'..M.PAIR_STATE]=M.begun_record(intent.id);files['/run/'..M.TRAFFIC]=M.traffic_record(intent.id)
      end
      return reply
    end,
    fallback=function() calls.fallback=calls.fallback+1 end}
  -- a supervisor restart: its recovery revoked the intent (fence) and then wrote a fresh token
  ctx.supervisor_start=function(id) intent=canon.object({mode='off'});files['/run/supervisor-start.json']=canon.encode(canon.object({id=id,time=canon.float(clock)})) end
  -- advance(s): both clocks; jump(s): the wall clock only (NTP after a boot without RTC)
  return ctx,files,calls,function(s) clock=clock+s;mono=mono+s end,function(s) clock=clock+s end
end
local function state(files) return canon.decode(files['/run/boot-resume.json']) end

t.test('owner Start before the cut: one programmatic Start after the boot, RESUMED',function()
  local ctx,files,calls=world()
  local r=M.new(ctx)
  t.eq(r.tick(),'RESUMED');t.eq(calls.start,1)
  t.eq(calls.last.request_source,'programmatic');t.eq(calls.last.control_revision,string.rep('a',32))
  t.eq(state(files).state,'RESUMED')
  t.eq(r.tick(),'RESUMED');t.eq(calls.start,1)
end)

-- review a12-3 v009: the traffic rule must be able to fail. Begun without a traffic record, with another request's record, or with
-- an earlier instance's (another begin stamp): WAITING CHANNEL-WAIT, never RESUMED; the record of this instance: RESUMED.
t.test('review v009: RESUMED only with the traffic record of this session instance',function()
  for _,case in ipairs({{'none',nil},{'other',string.rep('f',32)},{'earlier','@id'},{'this','@id'}}) do
    local ctx,files,calls=world()
    local start=ctx.start
    ctx.start=function(a)
      local reply=start(a)
      local id=ctx.intent().id
      files['/run/'..M.TRAFFIC]=nil
      if case[2]~=nil then
        local sid=case[2]=='@id' and id or case[2]
        files['/run/'..M.TRAFFIC]=canon.encode(canon.object({session=sid,started=canon.float(case[1]=='earlier' and 999 or 1000),role='source',time=canon.float(1)}))
      end
      return reply
    end
    local got=M.new(ctx).tick()
    if case[1]=='this' then t.eq(got,'RESUMED',case[1])
    else t.eq({got,state(files).code},{'WAITING',M.CHANNEL_WAIT},case[1]) end
  end
end)

-- review a12-3 v008: a supervisor-restart resume whose session began but whose channel is proven only after WINDOW: FAILED shown,
-- still watched, RESUMED when the proof comes (before: FAILED for good until the next restart)
t.test('review v008: a restart resume keeps watching a begun session for its channel proof',function()
  local ctx,files,calls,advance=world()
  local start=ctx.start
  ctx.start=function(a) local reply=start(a);files['/run/'..M.TRAFFIC]=nil;return reply end
  local r=M.new(ctx)
  r.tick()  -- the boot run (RESUMED needs a proof: none yet)
  advance(5000);files['/run/'..M.STATE]=nil
  local r2=M.new(ctx);local _=r
  r2.tick()  -- a monitor started long after the boot: it only watches supervisor restarts
  ctx.supervisor_start(string.rep('b',32))
  advance(5000)
  local seen={}
  local proof_at=M.WINDOW+120
  local elapsed=0
  local last
  for _=1,math.floor((2*M.WINDOW+200)/M.EVERY) do
    last=r2.tick();if files['/run/'..M.STATE] then seen[state(files).state]=true end
    advance(M.EVERY);elapsed=elapsed+M.EVERY
    if elapsed>=proof_at and files['/run/'..M.TRAFFIC]==nil and ctx.intent().mode=='on' then files['/run/'..M.TRAFFIC]=M.traffic_record(ctx.intent().id) end
    if last=='RESUMED' and r2.done then break end
  end
  local keys={};for k in pairs(seen) do keys[#keys+1]=k end;table.sort(keys)
  t.truthy(seen.FAILED,'FAILED shown when the window ended without proof: '..table.concat(keys,',')..' calls '..calls.start..' last '..tostring(last))
  t.eq(state(files).state,'RESUMED')
end)

t.test('Stop after the Start wins: SKIPPED, nothing pressed',function()
  local ctx,files,calls=world({latch=600})
  t.eq(M.new(ctx).tick(),'SKIPPED');t.eq(calls.start,0);t.eq(state(files).code,'AUTO-RESUME-STOPPED')
end)

t.test('an older Stop does not cancel a later Start',function()
  local ctx,files,calls=world({latch=400})
  t.eq(M.new(ctx).tick(),'RESUMED');t.eq(calls.start,1)
end)

t.test('no marker, a damaged marker, an unreadable latch: SKIPPED',function()
  local ctx,files,calls=world({marker=false});t.eq(M.new(ctx).tick(),'SKIPPED');t.eq(state(files).code,'AUTO-RESUME-NOT-REQUESTED')
  ctx,files,calls=world();files['/etc/auto-resume.json']='{broken';t.eq(M.new(ctx).tick(),'SKIPPED');t.eq(state(files).code,'AUTO-RESUME-MARKER-INVALID')
  ctx,files,calls=world();files['/etc/native-stop.json']='{';t.eq(M.new(ctx).tick(),'SKIPPED');t.eq(state(files).code,'AUTO-RESUME-STOP-UNREADABLE')
  t.eq(calls.start,0)
end)

t.test('once per boot and only soon after the boot',function()
  local ctx,files,calls=world({uptime=2000});t.eq(M.new(ctx).tick(),nil);t.eq(calls.start,0);t.eq(files['/run/boot-resume.json'],nil)
  ctx,files,calls=world();files['/run/boot-resume.json']='{}';t.eq(M.new(ctx).tick(),nil);t.eq(calls.start,0)
end)

t.test('a refusal waits and retries every EVERY (5 s since 01.11.2026); Start checks are never bypassed',function()
  t.eq(M.EVERY,5)
  local busy=canon.object({accepted=false,blockers=canon.array({'TRANSACTION-IN-PROGRESS'})})
  local ctx,files,calls,advance=world({replies={busy,busy,canon.object({accepted=true})}})
  local r=M.new(ctx)
  t.eq(r.tick(),'WAITING');t.eq(state(files).code,'TRANSACTION-IN-PROGRESS')
  advance(2);t.eq(r.tick(),'WAITING');t.eq(calls.start,1)
  advance(3);t.eq(r.tick(),'WAITING');t.eq(calls.start,2)
  advance(5);t.eq(r.tick(),'RESUMED');t.eq(calls.start,3)
end)

t.test('FALLBACK hands Start to agent.py, paced at FALLBACK_EVERY; the intent turning on ends as RESUMED',function()
  local ctx,files,calls,advance=world({replies={FALL}})
  local r=M.new(ctx)
  t.eq(r.tick(),'WAITING');t.eq(calls.fallback,1);t.eq(state(files).code,'AGENT-START')
  advance(M.EVERY);t.eq(r.tick(),'WAITING');t.eq(calls.fallback,1,'never a second agent.py while the first may still run')
  local id=string.rep('c',32)  -- agent.py's Start queued this request and its pair session began (P5: the proof)
  ctx.intent=function() return canon.object({mode='on',id=id}) end;files['/etc/'..M.PAIR_STATE]=M.begun_record(id);files['/run/'..M.TRAFFIC]=M.traffic_record(id)
  advance(M.FALLBACK_EVERY);t.eq(r.tick(),'RESUMED');t.eq(calls.start,1)
end)

t.test('a Stop pressed during the boot window wins before the next attempt (01.11.2026)',function()
  local busy=canon.object({accepted=false,blockers=canon.array({'PAIR-RECOVERY-REQUIRED'})})
  local ctx,files,calls,advance=world({replies={busy,canon.object({accepted=true})}})
  local r=M.new(ctx)
  t.eq(r.tick(),'WAITING');t.eq(calls.start,1)
  files['/etc/native-stop.json']=canon.encode(canon.object({requested=canon.float(1003)}))  -- the owner's Stop
  advance(M.EVERY);t.eq(r.tick(),'SKIPPED');t.eq(state(files).code,'AUTO-RESUME-STOPPED');t.eq(calls.start,1)
  advance(M.EVERY);r.tick();t.eq(calls.start,1)
end)

-- the pair start an accepted Start queued fails (pair.fail_request): intent off with failed_request_id
local function failing_world()
  local ctx,files,calls,advance=world()
  local n=0;local intent=canon.object({mode='off'})
  ctx.intent=function() return intent end
  ctx.start=function(arguments)
    calls.start=calls.start+1;n=n+1
    intent=canon.object({mode='on',id=string.format('%032x',n),revision=arguments.control_revision})
    return canon.object({accepted=true,queued=true})
  end
  -- P5: the pair session of the current request began (begin() wrote RUNNING, ran): the proof RESUMED needs
  ctx.begin=function() files['/etc/'..M.PAIR_STATE]=M.begun_record(intent.id);files['/run/'..M.TRAFFIC]=M.traffic_record(intent.id) end
  ctx.fail=function()
    intent=canon.object({mode='off',failed_request_id=intent.id,failure_code='VENDOR-WORKER-QUIET-UNVERIFIED',revision=intent.revision})
  end
  return ctx,files,calls,advance
end

-- Owner decision 09.11.2026 (plug-cut test, MT3000 alpha12): after a boot the resume keeps trying for HOUR s with a back-off,
-- never a burst; FAILED with the last code only after HOUR, then every SLOW_EVERY s until the owner's Stop.
-- drive(): ticks every 5 s; the queued pair start fails `fail_after` s after it was accepted while fail_until() is true
local function drive(r,ctx,calls,advance,seconds,fail_until,files)
  local accepted_at,starts,t0=nil,{},0
  local seen_failed_before=nil
  local last=calls.start
  for elapsed=0,seconds,5 do
    local st=r.tick()
    if calls.start>last then starts[#starts+1]=elapsed;last=calls.start;accepted_at=elapsed end
    if st=='FAILED' and seen_failed_before==nil then seen_failed_before=elapsed end
    if accepted_at and elapsed-accepted_at>=20 and ctx.intent().mode=='on' then
      if fail_until(elapsed) then ctx.fail() else ctx.begin() end
      accepted_at=nil
    end
    if st=='SKIPPED' then return starts,seen_failed_before,st end
    advance(5)
  end
  return starts,seen_failed_before,r.tick()
end

t.test('vendor busy for 20 min, then OK: pressed again with a back-off (never a burst), RESUMED, never FAILED',function()
  local ctx,files,calls,advance=failing_world()
  local r=M.new(ctx)
  local starts,failed_at,last=drive(r,ctx,calls,advance,1800,function(elapsed) return elapsed<1200 end)
  t.eq(failed_at,nil,'no FAILED inside the hour');t.eq(last,'RESUMED')
  for i=2,#starts do t.truthy(starts[i]-starts[i-1]>=15+20,'a pause of at least 15 s after each failed start') end
  t.truthy(#starts>=10 and #starts<=20,'continuous, bounded: '..#starts)
  local gaps={};for i=2,#starts do gaps[#gaps+1]=starts[i]-starts[i-1] end
  t.truthy(gaps[#gaps]<=120+25+5,'then about every 120 s')
end)

t.test('never OK: FAILED with the last code only after HOUR, slow retries every SLOW_EVERY, the owner Stop ends them',function()
  local ctx,files,calls,advance=failing_world()
  local r=M.new(ctx)
  local starts,failed_at=drive(r,ctx,calls,advance,M.HOUR+2*M.SLOW_EVERY+60,function() return true end)
  t.truthy(failed_at~=nil and failed_at>=M.HOUR,'FAILED only after the hour: '..tostring(failed_at))
  t.eq(state(files).state,'FAILED');t.eq(state(files).code,'VENDOR-WORKER-QUIET-UNVERIFIED')
  local after={};for _,at in ipairs(starts) do if at>M.HOUR then after[#after+1]=at end end
  t.truthy(#after>=2 and #after<=4,'slow retries after the hour: '..#after)
  local n=calls.start
  files['/etc/native-stop.json']=canon.encode(canon.object({requested=canon.float(ctx.now())}))  -- the owner's Stop
  advance(M.SLOW_EVERY+5);t.eq(r.tick(),'SKIPPED');t.eq(state(files).code,'AUTO-RESUME-STOPPED')
  advance(M.SLOW_EVERY+5);r.tick();t.eq(calls.start,n,'nothing after the Stop')
end)

t.test('P5: a running pair start is watched for the window; a later failure, a request not ours or a lost Start is pressed again',function()
  -- plug-cut test 09.11.2026: RESUMED only on proof; a failure after the old 240 s watch is pressed again; the owner's Stop wins
  local ctx,files,calls,advance=failing_world()
  local r=M.new(ctx)
  t.eq(r.tick(),'WAITING');t.eq(state(files).code,'AUTO-RESUME-STARTING')
  ctx.begin();advance(M.EVERY);t.eq(r.tick(),'RESUMED','proven: the session of this request ran')
  advance(300);ctx.fail();t.eq(r.tick(),'WAITING');t.eq(state(files).code,'VENDOR-WORKER-QUIET-UNVERIFIED')
  advance(M.BACKOFF[1]);r.tick();t.eq(calls.start,2,'pressed again after the back-off')
  -- an off row without a newer Stop (lost) or a failed request this resume never saw: pressed again (AUTO-RESUME-START-LOST)
  for _,row in ipairs({canon.object({mode='off',revision=string.rep('a',32)}),canon.object({mode='off',failed_request_id=string.rep('f',32),failure_code='X'})}) do
    local ctx2,files2,calls2,advance2=failing_world()
    local r2=M.new(ctx2)
    r2.tick();ctx2.intent=function() return row end
    advance2(10);t.eq(r2.tick(),'WAITING');t.eq(state(files2).code,'AUTO-RESUME-START-LOST')
    advance2(M.BACKOFF[1]);r2.tick();t.eq(calls2.start,2)
  end
  -- the owner's Stop (a newer latch): SKIPPED at once, never pressed again
  local ctx3,files3,calls3,advance3=failing_world()
  local r3=M.new(ctx3)
  r3.tick();files3['/etc/native-stop.json']=canon.encode(canon.object({requested=canon.float(9000)}))
  ctx3.intent=function() return canon.object({mode='off',request_source='manual'}) end
  advance3(10);t.eq(r3.tick(),'SKIPPED');t.eq(state(files3).code,'AUTO-RESUME-STOPPED');advance3(60);r3.tick();t.eq(calls3.start,1)
end)

t.test('a retry after a failed pair start still respects a Stop and the window',function()
  local ctx,files,calls,advance=failing_world()
  local r=M.new(ctx)
  r.tick();advance(50);ctx.fail();t.eq(r.tick(),'WAITING')
  files['/etc/native-stop.json']=canon.encode(canon.object({requested=canon.float(1060)}))
  advance(M.BACKOFF[1]);t.eq(r.tick(),'SKIPPED');t.eq(calls.start,1)
  -- owner decision 09.11.2026: after the boot window (HOUR) FAILED with the last code, and the next press only after SLOW_EVERY
  local ctx2,files2,calls2,advance2=failing_world()
  local r2=M.new(ctx2)
  r2.tick();advance2(M.HOUR+1);ctx2.fail();t.eq(r2.tick(),'FAILED');t.eq(state(files2).code,'VENDOR-WORKER-QUIET-UNVERIFIED')
  advance2(M.SLOW_EVERY-10);r2.tick();t.eq(calls2.start,1,'no press before SLOW_EVERY')
  advance2(15);r2.tick();t.eq(calls2.start,2,'the slow retry after the hour')
end)

t.test('IR-03: INTEGRITY-AUTO-BLOCKED is final (one press), MAINTENANCE-IN-PROGRESS keeps waiting',function()
  local blocked=canon.object({accepted=false,blockers=canon.array({'INTEGRITY-AUTO-BLOCKED'})})
  local ok=canon.object({accepted=true,queued=true})
  local ctx,files,calls=world({replies={blocked,ok}})
  t.eq(M.new(ctx).tick(),'FAILED');t.eq(state(files).code,'INTEGRITY-AUTO-BLOCKED');t.eq(calls.start,1)
  local maint=canon.object({accepted=false,blockers=canon.array({'MAINTENANCE-IN-PROGRESS'})})
  local ctx2,files2,calls2,advance2=world({replies={maint,maint,ok}})
  local r=M.new(ctx2)
  t.eq(r.tick(),'WAITING');t.eq(state(files2).code,'MAINTENANCE-IN-PROGRESS')
  advance2(M.EVERY);t.eq(r.tick(),'WAITING')
  advance2(M.EVERY);t.eq(r.tick(),'RESUMED');t.eq(calls2.start,3)
end)

t.test('a final refusal ends as FAILED at once; a waiting refusal only after HOUR (owner 09.11.2026), then slow retries',function()
  local bad=canon.object({accepted=false,blockers=canon.array({'JOURNAL-INTEGRITY-FAILED'})})
  local ctx,files=world({replies={bad}});t.eq(M.new(ctx).tick(),'FAILED');t.eq(state(files).code,'JOURNAL-INTEGRITY-FAILED')
  local busy=canon.object({accepted=false,blockers=canon.array({'PAIR-RECOVERY-REQUIRED'})})
  -- first attempt at uptime 60: retried for HOUR s (every EVERY s for CHEAP s, then every REFUSED_EVERY s), then FAILED
  local ctx2,files2,calls2,advance=world({replies={busy}})
  local r=M.new(ctx2)
  r.tick()
  for _=1,M.HOUR/15-1 do advance(15);r.tick() end
  t.eq(state(files2).state,'WAITING','still retrying inside the hour')
  local n=calls2.start
  t.truthy(n<M.CHEAP/15+(M.HOUR-M.CHEAP)/M.REFUSED_EVERY+3,'paced, never a burst: '..n)
  for _=1,6 do advance(15);r.tick() end
  t.eq(state(files2).state,'FAILED');t.eq(state(files2).code,'PAIR-RECOVERY-REQUIRED')
  -- a monitor started late in the boot window still gets the full hour
  local ctx3,files3,_,advance3=world({replies={busy},uptime=800})
  local r3=M.new(ctx3)
  r3.tick()
  for _=1,M.HOUR/15-1 do advance3(15);r3.tick() end
  t.eq(state(files3).state,'WAITING')
  for _=1,6 do advance3(15);r3.tick() end
  t.eq(state(files3).state,'FAILED')
end)

t.test('a forward NTP step of the wall clock right after the boot does not end the window (no RTC)',function()
  local busy=canon.object({accepted=false,blockers=canon.array({'TRANSACTION-IN-PROGRESS'})})
  local ctx,files,calls,advance,jump=world({replies={busy,busy,busy,busy,busy,canon.object({accepted=true})}})
  local r=M.new(ctx)
  t.eq(r.tick(),'WAITING')
  jump(3*3600)          -- chrony: "time sync success" - wall +3 h, uptime unchanged
  t.eq(r.tick(),'WAITING');t.eq(calls.start,1,'the pacing is monotonic too: no extra attempt from the jump')
  for _=1,5 do advance(15);r.tick() end
  t.eq(state(files).state,'RESUMED');t.eq(calls.start,6)
  t.truthy(canon.number(state(files).time)>=1000+3*3600,'the published time is the wall clock')
  -- a backward step does not stall the pacing either
  local ctx2,files2,calls2,advance2,jump2=world({replies={busy,canon.object({accepted=true})}})
  local r2=M.new(ctx2)
  r2.tick();jump2(-3600);advance2(15)
  t.eq(r2.tick(),'RESUMED');t.eq(calls2.start,2)
end)

------------------------------------------------------------------------------------------------------
-- Owner decision extension 31.10.2026: an unintended supervisor restart (kill -9, crash) without a reboot
------------------------------------------------------------------------------------------------------
local T1,T2,T3,T4,T5=string.rep('1',32),string.rep('2',32),string.rep('3',32),string.rep('4',32),string.rep('5',32)

t.test('supervisor killed in idle: its recovery revoked the intent; the monitor resumes once per supervisor start',function()
  local ctx,files,calls,advance=world()
  ctx.supervisor_start(T1)
  local r=M.new(ctx)
  t.eq(r.tick(),'RESUMED');t.eq(calls.start,1);t.eq(state(files).supervisor,T1);t.eq(state(files).trigger,'boot')
  advance(M.HOUR+M.EVERY)  -- P5: the boot run watches its Start for the hour; a restart after it starts a new run
  t.eq(r.tick(),'RESUMED');t.eq(calls.start,1,'the same supervisor start is never resumed twice')
  ctx.supervisor_start(T2)            -- kill -9 in idle, procd restart, recovery fenced the intent
  t.eq(r.tick(),'RESUMED');t.eq(calls.start,2)
  t.eq(state(files).trigger,'supervisor-restart');t.eq(state(files).supervisor,T2)
  t.eq(calls.last.request_source,'programmatic')
  advance(15);t.eq(r.tick(),'RESUMED');t.eq(calls.start,2)
end)

-- a12-41 (Nano round 9, P3 boot-resume-state-exists): a monitor restart in a boot episode still WAITING. The new monitor's first
-- tick starts nothing (it only watches, test_boot_notice Kill), but with no handled start: the next tick resumes once as a supervisor
-- restart, the durable marker deciding. Python: test_a1241_a_cut_waiting_boot_episode_only_watches_then_resumes_once_by_the_marker.
t.test('a12-41: a cut WAITING boot episode only watches, then resumes once by the marker',function()
  local waiting=canon.encode(canon.object({state='WAITING',code='X',attempts=3,trigger='boot',supervisor=T1}))
  local ctx,files,calls=world();ctx.supervisor_start(T1);files['/run/boot-resume.json']=waiting
  local r=M.new(ctx)
  t.eq(r.tick(),nil);t.eq(calls.start,0,'the restarted monitor itself starts nothing at once')
  t.eq(r.tick(),'RESUMED');t.eq(calls.start,1);t.eq(state(files).trigger,'supervisor-restart')
  t.eq(r.tick(),'RESUMED');t.eq(calls.start,1,'once')
  -- a decided row and a supervisor-restart WAITING row: only a new supervisor start is served
  for _,row in ipairs({canon.object({state='RESUMED',trigger='boot',supervisor=T1}),canon.object({state='WAITING',trigger='supervisor-restart',supervisor=T1})}) do
    ctx,files,calls=world();ctx.supervisor_start(T1);files['/run/boot-resume.json']=canon.encode(row)
    r=M.new(ctx);t.eq(r.tick(),nil);t.eq(r.tick(),nil);t.eq(calls.start,0)
  end
  -- the owner's Stop after the cut wins
  ctx,files,calls=world({latch=900});ctx.supervisor_start(T1);files['/run/boot-resume.json']=waiting
  r=M.new(ctx);t.eq(r.tick(),nil);t.eq(r.tick(),'SKIPPED');t.eq(calls.start,0)
end)

-- a12-41 (Nano round 9, P3 lua-wanted-latch-read): a latch that exists but cannot be read fails closed (Python: read_json raises)
t.test('a12-41: an existing but unreadable stop latch is never read as no latch',function()
  local dir=os.tmpname();os.remove(dir);os.execute("mkdir -p '"..dir.."'")
  local f=assert(io.open(dir..'/native-stop.json','wb'));f:write('{}');f:close()
  local read=function(p) if p==dir..'/auto-resume.json' then return M.marker(500) end;return nil end
  local ok,why=M.wanted(read,dir)
  os.execute("rm -rf '"..dir.."'")
  t.eq(ok,false);t.eq(why,'AUTO-RESUME-STOP-UNREADABLE')
  ok,why=M.wanted(read,dir);t.eq(ok,true,'no latch file: resume as before')
end)

t.test('supervisor killed after a deliberate Stop: Auto stays off',function()
  local ctx,files,calls,advance=world()
  ctx.supervisor_start(T1)
  local r=M.new(ctx)
  t.eq(r.tick(),'RESUMED')
  advance(60);files['/etc/native-stop.json']=canon.encode(canon.object({requested=canon.float(1060)}))  -- the owner's Stop
  ctx.supervisor_start(T2)
  t.eq(r.tick(),'SKIPPED');t.eq(state(files).code,'AUTO-RESUME-STOPPED');t.eq(calls.start,1)
end)

t.test('a restart long after the boot is resumed too; a refusal retries in the monotonic window',function()
  local busy=canon.object({accepted=false,blockers=canon.array({'PAIR-RECOVERY-REQUIRED'})})
  local ctx,files,calls,advance=world({uptime=50000,replies={busy,canon.object({accepted=true})}})
  local r=M.new(ctx)
  t.eq(r.tick(),nil,'an old boot is not resumed');t.eq(calls.start,0)
  ctx.supervisor_start(T1)
  t.eq(r.tick(),'WAITING');advance(15);t.eq(r.tick(),'RESUMED');t.eq(calls.start,2)
  -- a restart whose Start keeps being refused ends FAILED after WINDOW (no uptime extension after the boot)
  local ctx2,files2,calls2,advance2=world({uptime=50000,replies={busy}})
  local r2=M.new(ctx2);r2.tick();ctx2.supervisor_start(T1);r2.tick()
  for _=1,40 do advance2(15);r2.tick() end
  t.eq(state(files2).state,'WAITING')
  for _=1,2 do advance2(15);r2.tick() end
  t.eq(state(files2).state,'FAILED')
end)

t.test('a restarted monitor: the token its boot decision handled is not resumed again, a newer one is',function()
  local ctx,files,calls=world()
  ctx.supervisor_start(T1)
  files['/run/boot-resume.json']=canon.encode(canon.object({state='RESUMED',supervisor=T1}))
  local r=M.new(ctx)
  ctx.intent=function() return canon.object({mode='on'}) end
  t.eq(r.tick(),nil);t.eq(calls.start,0)
  local ctx2,files2,calls2=world();files2['/run/boot-resume.json']=canon.encode(canon.object({state='RESUMED',supervisor=T1}))
  ctx2.supervisor_start(T2)
  local r2=M.new(ctx2)
  t.eq(r2.tick(),nil)
  t.eq(r2.tick(),'RESUMED');t.eq(calls2.start,1)
end)

t.test('a crash loop is bounded: inside a run each crash is pressed again only after BACKOFF; a new run per token after it',function()
  -- P5: a supervisor restart fences the intent; while a resume watches its Start that is a lost Start of this run, pressed again
  -- after 15, 30, 60, ... s (never a burst). RESTART_LIMIT still bounds the runs started by new tokens.
  local ctx,files,calls,advance=world()
  local r=M.new(ctx)
  t.eq(r.tick(),'RESUMED')
  local ids={T1,T2,T3,T4,T5,string.rep('6',32),string.rep('7',32),string.rep('8',32),string.rep('9',32),string.rep('0',32)}
  local pressed={}
  local elapsed=0
  for _,id in ipairs(ids) do
    for _=1,2 do
      advance(5);elapsed=elapsed+5;local before=calls.start;r.tick()
      if calls.start>before then pressed[#pressed+1]=elapsed end
    end
    ctx.supervisor_start(id)
  end
  t.truthy(calls.start<=4,'bounded: '..calls.start)
  for i=2,#pressed do t.truthy(pressed[i]-pressed[i-1]>=M.BACKOFF[1],'back-off between presses') end
  t.eq(state(files).code,'AUTO-RESUME-START-LOST')
  -- the crashes stop: the next Start runs and is proven
  for _=1,30 do advance(5);r.tick() end
  t.eq(state(files).state,'RESUMED')
end)

-- a12-33 (real power cut on the MT3000 15.11.2026 11:19-11:29 UTC, series a1231, cycle 3113/3114): the cut came while the reserve was
-- held (journal COMMITTED, RESTART-INTERRUPTED-RESERVE-HOLD), Auto on. After the boot the Lua Start was refused
-- (TRANSACTION-IN-PROGRESS: the supervisor's recovery), then handed to agent.py (HELD + an external-change code: release_session
-- is Python) for minutes. The bench saw «requested off» and pressed Start - the router answered already_requested=true: the resume
-- had queued it. Rule (owner 31.10.2026): Auto the owner switched on comes back by itself; nothing here may end SKIPPED or FAILED,
-- every attempt republishes the row (fresh time, attempts) and RESUMED comes without any owner Start.
t.test('a12-33: reserve hold at the cut - refused, then agent.py for minutes, then RESUMED by itself',function()
  local tip=canon.object({accepted=false,blockers=canon.array({'TRANSACTION-IN-PROGRESS'})})
  local ctx,files,calls,advance=world({replies={tip,FALL}})
  local r=M.new(ctx)
  t.eq(r.tick(),'WAITING');t.eq(state(files).code,'TRANSACTION-IN-PROGRESS')
  local last_time,last_attempts=canon.number(state(files).time),state(files).attempts
  advance(M.EVERY);t.eq(r.tick(),'WAITING');t.eq(state(files).code,'AGENT-START');t.eq(calls.fallback,1)
  for i=1,15 do  -- about four minutes of FALLBACK attempts while the recovery runs (agent.py's Start not through yet)
    advance(M.FALLBACK_EVERY)
    local got=r.tick()
    t.eq(got,'WAITING','attempt '..i)
    local row=state(files)
    t.truthy(canon.number(row.time)>last_time and row.attempts>last_attempts,'every attempt republishes the row '..i)
    last_time,last_attempts=canon.number(row.time),row.attempts
  end
  t.eq(calls.fallback,16)
  local id=string.rep('d',32)  -- agent.py's Start went through: the request, its begun session and the channel proof
  ctx.intent=function() return canon.object({mode='on',id=id}) end
  files['/etc/'..M.PAIR_STATE]=M.begun_record(id);files['/run/'..M.TRAFFIC]=M.traffic_record(id)
  advance(M.FALLBACK_EVERY);t.eq(r.tick(),'RESUMED');t.eq(state(files).trigger,'boot')
  for _=1,10 do advance(5);t.eq(r.tick(),'RESUMED') end
end)

-- a12-46 (Nano review of -45, X7 confirmed): give_up's own latch (origin give-up, stamped after the marker) skipped the resume, so it
-- never pressed the Start that ends ROLLBACK-GIVEN-UP. Now it presses it while the alarm is published; an owner Stop latch (no
-- origin) or an ended alarm still skips. Python: test_a1246_give_up_resume
t.test('a1246: give_ups own latch with ROLLBACK-GIVEN-UP published: the resume presses Start; an owner Stop latch skips',function()
  for _,case in ipairs({{'give-up','BLOCKED',1},{nil,'BLOCKED',0},{'give-up','STOPPED',0}}) do
    local ctx,files,calls=world()
    files['/etc/native-stop.json']=canon.encode(canon.object({requested=canon.float(900),trial=canon.null,all_trials=true,origin=case[1]}))
    files['/run/native-status.json']=canon.encode(canon.object({state=case[2],alarm='ROLLBACK-GIVEN-UP'}))
    t.eq(M.wanted(ctx.read,ctx.persist),false)
    t.eq(M.resume_wanted(ctx.read,ctx.persist,ctx.runtime)==true,case[3]==1)
    local r=M.new(ctx)
    local got=r.tick()
    t.eq(calls.start,case[3],tostring(case[1])..' '..case[2])
    if case[3]==0 then t.eq(got,'SKIPPED');t.eq(state(files).code,'AUTO-RESUME-STOPPED') end
  end
end)

-- a12-68 (OVPN-FAST-FIX F4; MT3000 22.11 01:32: the live rescue closed the journal and Auto stayed STOPPED): a give-up that ended by
-- itself (rollback.give_up_recovered: the latch it ended) lets the resume press Start with the status already STOPPED; an older record
-- (a newer give-up) or the owner's Stop latch still skips. Python: test_a1246_give_up_resume (a1268)
t.test('a1268: a give-up that ended by itself lets the resume press Start; a newer give-up or the owner Stop skips',function()
  for _,case in ipairs({{'give-up',900,1},{'give-up',899,0},{nil,900,0}}) do
    local ctx,files,calls=world()
    files['/etc/native-stop.json']=canon.encode(canon.object({requested=canon.float(900),trial=canon.null,all_trials=true,origin=case[1]}))
    files['/etc/'..M.RECOVERED]=canon.encode(canon.object({time=canon.float(1200),latch=canon.float(case[2]),how='rescue'}))
    files['/run/native-status.json']=canon.encode(canon.object({state='STOPPED',reason='ROLLBACK-GIVE-UP-RESCUED'}))
    t.eq(M.resume_wanted(ctx.read,ctx.persist,ctx.runtime)==true,case[3]==1,tostring(case[1])..' '..case[2])
    local got=M.new(ctx).tick()
    t.eq(calls.start,case[3],tostring(case[1])..' '..case[2])
    if case[3]==0 then t.eq(got,'SKIPPED') end
  end
end)

t.run()
