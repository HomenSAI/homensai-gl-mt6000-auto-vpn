-- ROADMAP 21 (owner decision 09.11.2026): ONE Telegram notice "Auto did not resume" per give-up episode (Lua twin of
-- tests/test_boot_notice.py). boot_resume.lua only RECORDS the episode (a hex32 `notice` id in the RAM row boot-resume.json,
-- made when the hour is over, kept by the slow 10-min retries, gone after RUNNING / RESUMED / SKIPPED); telegram.lua's
-- boot_notice TELLS it once, with the owner's Stop re-checked right before the send. The sender cases are shared with the
-- Python runtime: tests/boot_notice_cases.json. Fake sender only: no network, no real token.
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/harness.lua')
local canon=require('canon')
local boot=require('boot_resume')
local tg=require('telegram')

local function read_file(path) local f=assert(io.open(path,'rb'));local s=f:read('*a');f:close();return s end
local CASES=canon.decode(read_file(t.here..'/../boot_notice_cases.json'))
local A=CASES.ids.A
local NOW=5000
local function has(text,part) return string.find(text,part,1,true)~=nil end
local function none(v) return v==nil and 'none' or v end

------------------------------------------------------------------------------------------------------
-- shared cases: key, text
------------------------------------------------------------------------------------------------------
t.test('shared cases: the key',function()
  for _,case in ipairs(CASES.key) do t.eq(none(tg.boot_notice_key(case.row)),case.expect,case.name) end
end)

t.test('shared cases: the text is byte-identical to the Python runtime',function()
  for _,case in ipairs(CASES.text) do
    local lang=(case.lang=='en' or case.lang=='ru') and case.lang or nil
    t.eq(tg.boot_notice_text(case.code,lang),case.expect,case.name)
  end
end)

t.test('the text carries only the code word',function()
  local text=tg.boot_notice_text('AUTH-FAILED',nil)
  for _,secret in ipairs({'123456','SYNTHETIC','token','-100123'}) do t.eq(has(text,secret),false,secret) end
end)

------------------------------------------------------------------------------------------------------
-- the sender on RAM files
------------------------------------------------------------------------------------------------------
local CONFIG={telegram_enabled='1',telegram_chat='-100123',telegram_token='123456:SYNTHETICtokenNOTREAL'}
local TOLD='/run/telegram-boot-notice.json'
local ROW='/run/boot-resume.json'
local function sender(lang,marker)
  local d={runtime='/run',persist='/etc',files={},sent={},mode='ok',write_fails=false,locked=0}
  d.read=function(path) return d.files[path] end
  d.is_link=function() return false end
  d.write=function(path,text)
    if d.write_fails and path==TOLD then error('read-only',0) end
    d.files[path]=text
  end
  d.remove=function(path) d.files[path]=nil end
  d.lock=function(fn) d.locked=d.locked+1;return fn() end
  d.language=function() return (lang=='en' or lang=='ru') and lang or nil end
  d.send=function(_,text)
    if d.mode=='known' then error(tg.delivery_error('TELEGRAM-DNS',false),0) end
    if d.mode=='uncertain' then error(tg.delivery_error('TELEGRAM-TIMEOUT',true),0) end
    if d.mode=='other' then error('boom',0) end
    d.sent[#d.sent+1]=text
  end
  if marker=='garbage' then d.files['/etc/auto-resume.json']='{not json'
  elseif marker~='none' then d.files['/etc/auto-resume.json']=boot.marker(marker) end
  return d
end
local function told(d) local text=d.files[TOLD];return text and canon.decode(text).key or 'none' end
local function snapshot(d) return {d.files['/etc/auto-resume.json'],d.files['/etc/native-stop.json'],d.files[ROW]} end

t.test('shared cases: the sender (once, reset, Stop, failures, power cut, language)',function()
  local texts={};for _,c in ipairs(CASES.text) do texts[c.name]=c.expect end
  for _,case in ipairs(CASES.sender) do
    local d=sender(case.lang,case.marker)
    local state=canon.object()
    for index,step in ipairs(case.steps) do
      local label=case.name..' step '..index
      if step.reboot then for path in pairs(d.files) do if string.sub(path,1,5)=='/run/' then d.files[path]=nil end end end
      if step.row~=nil then
        if step.row=='garbage' then d.files[ROW]='{not json' else d.files[ROW]=canon.encode(step.row) end
      end
      if step.latch~=nil then d.files['/etc/native-stop.json']=canon.encode(canon.object({requested=canon.float(step.latch)})) end
      d.mode=step.send
      d.write_fails=step.write_fails==true
      local before=snapshot(d)
      state=tg.boot_notice(d,CONFIG,state,NOW)
      local expect=step.expect
      t.eq(#d.sent,expect.sent,label)
      t.eq(told(d),expect.told,label)
      t.eq(state.last_code==nil and 'none' or state.last_code,expect.last_code,label)
      if step.attempt then t.eq(canon.number(state.attempt),NOW,label) end
      if step.known~=nil then
        t.eq(canon.number(state.known_failures or 0),step.known,label)
        t.eq(canon.number(state.unknown_deliveries or 0),step.unknown,label)
      end
      if step.text then
        local wanted=texts[step.text]
        if wanted==nil then wanted=tg.boot_notice_text(canon.decode(d.files[ROW]).code,step.text) end
        t.eq(d.sent[#d.sent],wanted,label)
      end
      local after=snapshot(d)
      for i=1,3 do t.eq(after[i],before[i],label..': marker, stop latch and resume row are untouched') end
    end
  end
end)

t.test('no secret in the message or the told file',function()
  local d=sender('en',500)
  d.files[ROW]=canon.encode(canon.object({state='FAILED',trigger='boot',code='AUTH-FAILED',notice=A}))
  tg.boot_notice(d,CONFIG,canon.object(),NOW)
  local blob=d.sent[1]..d.files[TOLD]
  for _,secret in ipairs({'123456:','SYNTHETIC','-100123'}) do t.eq(has(blob,secret),false,secret) end
end)

t.test('the owner Stop that lands during the round is checked inside the lock, right before the send',function()
  local d=sender('en',500)
  d.files[ROW]=canon.encode(canon.object({state='FAILED',trigger='boot',code='AUTH-FAILED',notice=A}))
  local lock=d.lock
  d.lock=function(fn)  -- the Stop is written after the round decided to send and before the send itself
    d.files['/etc/native-stop.json']=canon.encode(canon.object({requested=canon.float(900)}))
    return lock(fn)
  end
  tg.boot_notice(d,CONFIG,canon.object(),NOW)
  t.eq(#d.sent,0)
end)

t.test('deliver asks boot_notice only after the Telegram gate (enabled, valid chat and token)',function()
  local d=sender('en',500)
  d.files[ROW]=canon.encode(canon.object({state='FAILED',trigger='boot',code='AUTH-FAILED',notice=A}))
  d.config=function() return {telegram_enabled='0',telegram_chat='-100123',telegram_token='123456:SYNTHETICtokenNOTREAL'} end
  d.sha256=function() return string.rep('ab',32) end
  local saved=canon.object()
  tg.deliver(d,canon.object(),saved,NOW)
  t.eq(#d.sent,0,'Telegram off: nothing is told')
  d.config=function() return {telegram_enabled='1',telegram_chat='bad',telegram_token='x'} end
  tg.deliver(d,canon.object(),saved,NOW)
  t.eq(#d.sent,0,'invalid chat or token: nothing is told')
end)

t.test('a broken language value is both languages (the real d.language, a stubbed uci)',function()
  package.loaded['uci']=nil
  package.preload['uci']=function() return {cursor=function() return {get=function() return 'EN; rm -rf /' end} end} end
  local d=tg.router({io={},runtime='/run',persist='/etc',send=function() end})
  t.eq(d.language(),nil)
  package.loaded['uci']=nil
  package.preload['uci']=function() return {cursor=function() return {get=function() return 'ru' end} end} end
  t.eq(d.language(),'ru')
  package.loaded['uci']=nil;package.preload['uci']=nil
end)

------------------------------------------------------------------------------------------------------
-- the episode in boot_resume.lua
------------------------------------------------------------------------------------------------------
local function world(o)
  o=o or {}
  local files={['/etc/auto-resume.json']=boot.marker(500)}
  local clock,mono=1000,60
  local ids={n=0}
  local intent=canon.object({mode='off'})
  local calls={start=0}
  local n=0
  local ctx
  ctx={read=function(p) return files[p] end,exists=function(p) return files[p]~=nil end,
    write_ram=function(p,text) files[p]=text;if p=='/run/boot-resume.json' then ctx.log[#ctx.log+1]=canon.decode(text) end end,now=function() return clock end,uptime=function() return mono end,
    runtime='/run',persist='/etc',FALLBACK={},log={},intent=function() return intent end,revision=function() return string.rep('a',32) end,
    fallback=function() end,
    new_id=o.new_id or function() ids.n=ids.n+1;ids[#ids+1]=string.format('%032x',ids.n+4096);return ids[#ids] end}
  ctx.start=function(arguments)
    calls.start=calls.start+1
    if o.final then return canon.object({accepted=false,blockers=canon.array({o.final})}) end
    n=n+1
    intent=canon.object({mode='on',id=string.format('%032x',n),revision=arguments.control_revision})
    return canon.object({accepted=true,queued=true})
  end
  -- P5: the proof the resume needs for RESUMED: the pair session of the current request began (flash record, ran, RUNNING)
  ctx.prove=function()
    local data=canon.object({id=intent.id,phase='RUNNING',ran=true,started=canon.float(1000)})
    files['/etc/'..boot.PAIR_STATE]=canon.encode(canon.object({data=data,sha256=canon.digest(data)}))
    files['/run/'..boot.TRAFFIC]=canon.encode(canon.object({session=intent.id,started=canon.float(1000),role='source',time=canon.float(1000)}))  -- its channel carries traffic (10.11.2026)
  end
  if o.begin then local press=ctx.start;ctx.start=function(a) local reply=press(a);if reply.accepted then ctx.prove() end;return reply end end
  local function fail()  -- the pair start our accepted Start queued fails
    intent=canon.object({mode='off',failed_request_id=intent.id,failure_code='VENDOR-WORKER-QUIET-UNVERIFIED',revision=intent.revision})
  end
  local function advance(s) clock=clock+s;mono=mono+s end
  return ctx,files,calls,advance,fail,ids,function() return mono end
end
local function row(files) return canon.decode(files['/run/boot-resume.json']) end

-- ticks every 5 s; every queued start fails ~20 s after it was accepted while fail_until(elapsed) (its session never begins:
-- no proof, P5); once fail_until is false the accepted Start's session begins (ctx.prove); returns the published rows
local function drive(r,ctx,files,advance,fail,seconds,fail_until,on_second)
  local accepted_at=nil
  for elapsed=0,seconds,5 do
    r.tick()
    if ctx.intent().mode=='on' and accepted_at==nil then accepted_at=elapsed end
    if accepted_at and ctx.intent().mode=='on' and not fail_until(elapsed) then ctx.prove() end
    if accepted_at and elapsed-accepted_at>=20 and ctx.intent().mode=='on' and fail_until(elapsed) then fail();accepted_at=nil end
    if ctx.intent().mode=='off' then accepted_at=nil end
    if on_second then on_second(elapsed) end
    advance(5)
  end
  return ctx.log
end

t.test('one id for the whole episode, none before the hour, the same one on every slow retry',function()
  local ctx,files,calls,advance,fail,ids=world()
  local r=boot.new(ctx)
  local presses_at_hour
  local rows=drive(r,ctx,files,advance,fail,boot.HOUR+4*boot.SLOW_EVERY,function() return true end,
    function(e) if e==boot.HOUR then presses_at_hour=calls.start end end)
  t.eq(ids.n,1,'one id per episode, not one per slow retry')
  local first_failed
  for i,x in ipairs(rows) do if x.state=='FAILED' then first_failed=i;break end end
  t.truthy(first_failed~=nil,'FAILED after the hour')
  for i=1,first_failed-1 do t.eq(rows[i].notice,nil,'no id before the hour is over, row '..i) end
  local failed=0
  for _,x in ipairs(rows) do
    if x.state=='FAILED' then failed=failed+1;t.eq(x.notice,ids[1],'the same id') end
    if x.state=='WAITING' then t.eq(x.notice,nil) end
    t.truthy(x.state~='RESUMED','no proof, never RESUMED (P5)')
  end
  t.truthy(failed>=3,'FAILED rows: '..failed)
  t.truthy(calls.start-presses_at_hour>=3,'the slow retries pressed Start: '..(calls.start-presses_at_hour))
end)

t.test('a slow retry whose session begins and ends again stays inside the episode, same id (P5 + ROADMAP 21)',function()
  local ctx,files,calls,advance,fail,ids=world()
  local r=boot.new(ctx)
  drive(r,ctx,files,advance,fail,boot.HOUR+300,function() return true end)
  t.eq(ids.n,1);t.eq(row(files).state,'FAILED')
  local press=ctx.start
  ctx.start=function(a) local reply=press(a);if reply.accepted then ctx.prove() end;return reply end  -- the session begins ...
  local resumed_inside,flaps=0,0
  for _=1,6*boot.SLOW_EVERY/5 do
    advance(5)
    r.tick()
    if row(files).state=='RESUMED' then
      if row(files).notice==ids[1] then resumed_inside=resumed_inside+1 end
      fail();flaps=flaps+1  -- ... and ends before the next tick
    end
  end
  t.truthy(flaps>=3,'slow presses that began and ended: '..flaps)
  t.eq(resumed_inside,flaps,'the transient RESUMED row keeps the id')
  t.eq(ids.n,1,'never a second id for the same give-up');t.eq(row(files).notice,ids[1])
end)

t.test('the owner Stop ends the episode (no id in the row)',function()
  local ctx,files,_,advance,fail,ids=world()
  local r=boot.new(ctx)
  drive(r,ctx,files,advance,fail,boot.HOUR+2*boot.SLOW_EVERY,function() return true end)
  t.eq(ids.n,1);t.truthy(row(files).notice~=nil or row(files).state~='FAILED')
  files['/etc/native-stop.json']=canon.encode(canon.object({requested=canon.float(900000)}))  -- the owner's Stop
  advance(boot.SLOW_EVERY+5)
  t.eq(r.tick(),'SKIPPED');t.eq(row(files).code,'AUTO-RESUME-STOPPED');t.eq(row(files).notice,nil)
end)

t.test('a resume after the give-up ends the episode',function()
  local ctx,files,_,advance,fail,ids=world()
  local r=boot.new(ctx)
  drive(r,ctx,files,advance,fail,boot.HOUR+5*boot.SLOW_EVERY,function(e) return e<boot.HOUR+700 end)
  t.eq(ids.n,1)
  t.eq(row(files).state,'RESUMED');t.eq(row(files).notice,nil)
end)

t.test('a final code before the hour is no give-up, no id',function()
  local ctx,files,_,_,_,ids=world({final='JOURNAL-INTEGRITY-FAILED'})
  local r=boot.new(ctx)
  t.eq(r.tick(),'FAILED');t.eq(ids.n,0);t.eq(row(files).notice,nil)
end)

t.test('a supervisor restart resume never makes an id',function()
  local ctx,files,_,advance,fail,ids=world({begin=true})
  local r=boot.new(ctx)
  t.eq(r.tick(),'RESUMED')
  advance(boot.HOUR+10);t.eq(r.tick(),'RESUMED')  -- P5: proven at the end of the hour -> done
  files['/run/supervisor-start.json']=canon.encode(canon.object({id=string.rep('c',32),time=canon.float(2000)}))
  ctx.intent=function() return canon.object({mode='off'}) end
  ctx.start=function() return canon.object({accepted=false,blockers=canon.array({'TRANSACTION-IN-PROGRESS'})}) end
  for _=1,300 do advance(5);r.tick() end
  t.eq(row(files).state,'FAILED');t.eq(row(files).trigger,'supervisor-restart');t.eq(ids.n,0);t.eq(row(files).notice,nil)
end)

t.test('an id that cannot be made never breaks the resume, nothing is told',function()
  for _,bad in ipairs({'xyz',string.rep('A',32),5,false}) do
    local c,f,_,adv,fl=world({new_id=function() return bad end})
    local rr=boot.new(c)
    drive(rr,c,f,adv,fl,boot.HOUR+2*boot.SLOW_EVERY,function() return true end)
    t.eq(row(f).state,'FAILED');t.eq(row(f).notice,nil,tostring(bad))
  end
  local c,f,_,adv,fl=world({new_id=function() error('no entropy',0) end})
  local rr=boot.new(c)
  drive(rr,c,f,adv,fl,boot.HOUR+2*boot.SLOW_EVERY,function() return true end)
  t.eq(row(f).state,'FAILED');t.eq(row(f).notice,nil)
end)

t.test('the old rows stay byte-identical: no notice key outside an episode',function()
  local ctx,files=world({begin=true})
  t.eq(boot.new(ctx).tick(),'RESUMED')
  local text=files['/run/boot-resume.json']
  t.eq(has(text,'notice'),false)
  t.eq(text,canon.encode(canon.object({state='RESUMED',code=canon.null,attempts=1,time=canon.float(1000),trigger='boot',supervisor=canon.null})))
end)

------------------------------------------------------------------------------------------------------
-- P5 + ROADMAP 21 together (alpha12-2 integration, 09/10.11.2026): the resume (boot_resume.lua) and the sender (telegram.lua)
-- on the same RAM / flash files. The notice is made only by give_up(): also when the hour ends with the last Start of the
-- hour failing (P5 path: start_failed -> give_up) or still on without proof (AUTO-RESUME-UNCONFIRMED); it is told once per
-- episode, never on the 10-min retries; the owner's Stop, a final RESUMED (proof) and an owner Start that runs end it; a new
-- boot is a new episode. Python twin: tests/test_boot_notice.py Together.
------------------------------------------------------------------------------------------------------
-- plan(elapsed, age of the watched Start) -> 'fail' (its session never began, the pair start fails now), 'prove' (it began), nil
local function together(ctx,files,advance,fail,d,r,from,seconds,plan,trace)
  local state=d.tg_state or canon.object({})
  local accepted_at
  for elapsed=from,from+seconds,5 do
    local on=ctx.intent().mode=='on'
    if on and accepted_at==nil then accepted_at=elapsed end
    if not on then accepted_at=nil end
    local action=plan and on and plan(elapsed,elapsed-accepted_at) or nil
    if action=='fail' then fail();accepted_at=nil elseif action=='prove' then ctx.prove() end
    r.tick()
    state=tg.boot_notice(d,CONFIG,state,NOW+elapsed)
    if trace then trace[#trace+1]={elapsed=elapsed,sent=#d.sent,row=canon.decode(files[ROW])} end
    advance(5)
  end
  d.tg_state=state
  return from+seconds+5
end
local LAST_TICK_OF_HOUR=boot.HOUR       -- the first tick is at elapsed 0 (uptime 60): deadline = elapsed HOUR
local FIRST_AFTER=boot.HOUR+5           -- the first tick past the deadline
local function first_failed(trace) for i,x in ipairs(trace) do if x.row.state=='FAILED' then return i end end end
local function sent_between(trace,a,b) local n=0;for _,x in ipairs(trace) do if x.elapsed>a and x.elapsed<=b then n=x.sent end end;return n end

t.test('P5 + ROADMAP 21: the last Start of the hour fails as the hour ends -> give_up() once, told once, never on the slow retries; Stop resets; a new boot is a new episode',function()
  local ctx,files,calls,advance,fail,ids=world()
  local d=sender('en','none');d.files=files
  local r=boot.new(ctx)
  local trace={}
  local at=together(ctx,files,advance,fail,d,r,0,boot.HOUR+4*boot.SLOW_EVERY,function(e,age)
    if e<boot.HOUR-200 then return age>=20 and 'fail' or nil end  -- an hour of failed Starts (no session ever begins)
    if e==FIRST_AFTER then return 'fail' end                       -- the Start accepted near the end fails as the hour ends
    if e>FIRST_AFTER then return age>=20 and 'fail' or nil end     -- every slow retry fails again
    return nil
  end,trace)
  local i=first_failed(trace)
  t.eq(trace[i].elapsed,FIRST_AFTER,'the give-up comes at the end of the hour')
  t.eq(trace[i-1].row.code,'AUTO-RESUME-STARTING','that Start was being watched (P5 path, not the refused-Start path)')
  t.eq(trace[i].row.code,'VENDOR-WORKER-QUIET-UNVERIFIED','give_up() with the failure code of that Start')
  t.eq(trace[i].row.notice,ids[1]);t.eq(ids.n,1)
  t.eq(trace[i-1].sent,0,'nothing told during the hour');t.eq(trace[i].sent,1,'told in the round of the give-up')
  t.truthy(has(d.sent[1],'Last code: VENDOR-WORKER-QUIET-UNVERIFIED'),d.sent[1])
  local slow=0;for _,x in ipairs(trace) do if x.elapsed>FIRST_AFTER and x.row.state=='FAILED' then t.eq(x.row.notice,ids[1]) end end
  local presses=calls.start
  t.eq(#d.sent,1,'never again on the 10-min retries');t.eq(told(d),ids[1])
  -- the owner's Stop: SKIPPED, the episode ends, the told key is forgotten, nothing is sent
  files['/etc/native-stop.json']=canon.encode(canon.object({requested=canon.float(900000)}))
  at=together(ctx,files,advance,fail,d,r,at,boot.SLOW_EVERY+10,nil)
  t.eq(row(files).state,'SKIPPED');t.eq(row(files).notice,nil);t.eq(told(d),'none');t.eq(#d.sent,1)
  t.truthy(presses>=8,'Starts pressed: '..presses)
  -- a power cut and a new boot with the owner's Auto on: RAM is gone, flash stays -> a new hour, a new episode, a new notice
  local k=0
  local ctx2,files2,_,advance2,fail2,_=world({new_id=function() k=k+1;return string.format('%032x',0xabc000+k) end})
  files2['/etc/native-stop.json']=files['/etc/native-stop.json'];files2['/etc/auto-resume.json']=boot.marker(900001)
  d.files=files2;d.tg_state=nil
  local r2=boot.new(ctx2)
  local trace2={}
  together(ctx2,files2,advance2,fail2,d,r2,0,boot.HOUR+2*boot.SLOW_EVERY,function(e,age)
    if e<boot.HOUR+boot.SLOW_EVERY+60 then return age>=20 and 'fail' or nil end
    return 'prove'                                                 -- a later slow retry runs: a final RESUMED
  end,trace2)
  local j=first_failed(trace2)
  t.eq(trace2[j].row.notice,string.format('%032x',0xabc001));t.eq(k,1,'one id in the new episode')
  t.eq(trace2[j].sent,2,'the new episode is told once')
  t.eq(row(files2).state,'RESUMED');t.eq(row(files2).notice,nil,'the final RESUMED ends the episode')
  t.eq(told(d),'none','the told key is forgotten');t.eq(#d.sent,2,'nothing is sent for the resume')
end)

t.test('P5 + ROADMAP 21: a Start still on without proof when the hour ends (AUTO-RESUME-UNCONFIRMED) -> give_up() once; its later failure and the slow retries keep the id; an owner Start that runs ends it',function()
  local ctx,files,calls,advance,fail,ids=world()
  local d=sender('ru','none');d.files=files
  local r=boot.new(ctx)
  local trace={}
  local at=together(ctx,files,advance,fail,d,r,0,boot.HOUR+3*boot.SLOW_EVERY,function(e,age)
    if e<boot.HOUR-200 then return age>=20 and 'fail' or nil end
    if e==boot.HOUR+300 then return 'fail' end                     -- the unconfirmed Start fails 5 min after the give-up
    if e>boot.HOUR+300 then return age>=20 and 'fail' or nil end
    return nil
  end,trace)
  local i=first_failed(trace)
  t.eq(trace[i].elapsed,FIRST_AFTER);t.eq(trace[i].row.code,'AUTO-RESUME-UNCONFIRMED')
  t.eq(trace[i].row.notice,ids[1]);t.eq(trace[i].sent,1)
  t.truthy(has(d.sent[1],'AUTO-RESUME-UNCONFIRMED') and has(d.sent[1],'Auto не вернулся'),d.sent[1])
  local later
  for _,x in ipairs(trace) do if x.elapsed==boot.HOUR+300 then later=x end end
  t.eq(later.row.state,'FAILED');t.eq(later.row.code,'VENDOR-WORKER-QUIET-UNVERIFIED');t.eq(later.row.notice,ids[1])
  t.eq(ids.n,1);t.eq(#d.sent,1,'the later failure and the slow retries tell nothing')
  t.eq(sent_between(trace,LAST_TICK_OF_HOUR,FIRST_AFTER+3*boot.SLOW_EVERY),1)
  -- the owner presses Start himself while the resume waits for its next slow retry; his session runs -> RESUMED, episode over
  ctx.start(canon.object({control_revision=string.rep('a',32)}));ctx.prove()
  at=together(ctx,files,advance,fail,d,r,at,boot.SLOW_EVERY+10,nil)
  t.eq(row(files).state,'RESUMED');t.eq(row(files).notice,nil);t.eq(told(d),'none');t.eq(#d.sent,1)
end)

------------------------------------------------------------------------------------------------------
-- super-tester gap 2 (10.11.2026): a kill at each point of  give_up -> row with the notice id written -> the sender reads the
-- row -> the Stop is checked (wanted) -> send -> the told key is written. The told key is written only AFTER a confirmed send
-- = at-least-once: after the restart the notice was sent at least once and at most twice, never lost, and never after the
-- owner's Stop. A "kill" here is the death of the process at that exact point: every later effect of the dying code (a write,
-- a send, a remove) is dropped, RAM and flash files stay as they were (a process kill), or RAM is gone too (a power cut).
-- Python twin: tests/test_boot_notice.py Kill.
------------------------------------------------------------------------------------------------------
local STOP_AT=900000
local KILL_POINTS={'id_made','row_write','row_written','row_read','wanted','before_send','sent_not_returned','told_write','told_written'}
-- messages that left before the point (the dying round counts the message that was transmitted)
local LEFT_BEFORE_DEATH={sent_not_returned=1,told_write=1,told_written=1}
-- a kill after the send and before the key is written sends the notice again
local TWICE={sent_not_returned=true,told_write=true}

local function row_recorded(files) local text=files[ROW];return text~=nil and canon.decode(text).notice~=nil end

local function build(point,stop)
  local K={point=point,stop=stop,armed=true,dead=false,phase=nil,after_stop=0}
  local ctx,files,calls,advance,fail,ids=world()
  local d=sender('en','none');d.files=files
  local function die()
    K.dead=true;K.armed=false
    if K.stop then files['/etc/native-stop.json']=canon.encode(canon.object({requested=canon.float(STOP_AT)})) end  -- the owner's Stop lands now
    error('KILLED',0)
  end
  local base_write_ram=ctx.write_ram
  ctx.write_ram=function(p,text)
    if K.dead then return end
    local notice_row=p==ROW and string.find(text,'"notice"',1,true)~=nil
    if K.armed and notice_row and point=='row_write' then die() end
    base_write_ram(p,text)
    if K.armed and notice_row and point=='row_written' then die() end
  end
  local base_new_id=ctx.new_id
  ctx.new_id=function() local id=base_new_id();if K.armed and point=='id_made' then die() end;return id end
  local base_read=d.read
  d.read=function(path)
    if K.dead then error('dead',0) end
    if K.phase=='sender' and K.armed then
      if path==ROW and point=='row_read' then die() end
      if path=='/etc/auto-resume.json' and point=='wanted' then die() end
    end
    return base_read(path)
  end
  local base_write=d.write
  d.write=function(path,text)
    if K.dead then error('dead',0) end
    if path==TOLD and K.armed and point=='told_write' then die() end
    base_write(path,text)
    if path==TOLD and K.armed and point=='told_written' then die() end
  end
  local base_remove=d.remove
  d.remove=function(path) if K.dead then return end;base_remove(path) end
  local base_send=d.send
  d.send=function(c,text)
    if K.dead then error('dead',0) end
    if K.armed and point=='before_send' then die() end
    local stopped=d.files['/etc/native-stop.json']~=nil
    base_send(c,text)
    if stopped then K.after_stop=K.after_stop+1 end  -- a message that left while the owner's Stop was already recorded
    if K.armed and point=='sent_not_returned' then die() end
  end
  return K,ctx,files,d,advance,fail,ids
end

-- every start fails, as in the give-up tests; returns false (and the elapsed second) when the process died
local function run(K,r,ctx,d,advance,fail,from,to,state)
  local accepted_at
  for elapsed=from,to,5 do
    local on=ctx.intent().mode=='on'
    if on and accepted_at==nil then accepted_at=elapsed end
    if not on then accepted_at=nil end
    if on and elapsed-accepted_at>=20 then fail();accepted_at=nil end
    pcall(r.tick)
    if K.dead then return false,elapsed end
    K.phase='sender'
    pcall(function() state.value=tg.boot_notice(d,CONFIG,state.value,NOW+elapsed) end)
    K.phase=nil
    if K.dead then return false,elapsed end
    advance(5)
  end
  return true,to
end

-- Which process dies: the points of the resume (id, row) are in the MONITOR (boot_resume.lua); the sender points run in the
-- delivery CHILD (`lua telegram.lua deliver`), so only the child dies and the monitor's resume object lives on. A restarted
-- monitor finds boot-resume.json in RAM and only watches supervisor restarts (boot_resume.tick, "once per boot"): it never
-- gives up an unfinished hour. So a monitor death before the FAILED row exists publishes no episode, hence no notice (not a
-- sender fault: nothing was ever recorded to be told; reported as a finding), and after row_written the row stays and is told.
local RESUME_SIDE={id_made=true,row_write=true,row_written=true}
local EXPECT_PROCESS_KILL={id_made=0,row_write=0,row_written=1,row_read=1,wanted=1,before_send=1,sent_not_returned=2,told_write=2,told_written=1}

t.test('kill at each point of give_up -> row -> sender -> wanted -> send -> told key (process kill): the notice is sent at most twice, never lost once it is recorded',function()
  for _,point in ipairs(KILL_POINTS) do
    local K,ctx,files,d,advance,fail,ids=build(point,false)
    local state={value=canon.object()}
    local r=boot.new(ctx)
    local alive,at=run(K,r,ctx,d,advance,fail,0,boot.HOUR+2*boot.SLOW_EVERY,state)
    t.eq(alive,false,point..': the kill point was reached')
    t.eq(#d.sent,LEFT_BEFORE_DEATH[point] or 0,point..': messages that left before the death')
    -- the restart: a new process, the RAM and flash files as the dead one left them, no state in memory
    K.dead=false
    if RESUME_SIDE[point] then r=boot.new(ctx) end  -- the monitor died; a sender child dies alone
    state.value=canon.object()
    advance(30)
    t.eq((run(K,r,ctx,d,advance,fail,at+30,at+30+boot.HOUR+3*boot.SLOW_EVERY,state)),true)
    t.truthy(#d.sent<=2,point..': at most twice, sent '..#d.sent)
    t.eq(#d.sent,EXPECT_PROCESS_KILL[point],point..': sent '..#d.sent)
    if RESUME_SIDE[point] and not row_recorded(files) then
      t.eq(told(d),'none',point..': no episode was recorded, nothing is told')
    else
      t.truthy(#d.sent>=1,point..': a recorded notice is never lost')
      local row_now=canon.decode(files[ROW])
      t.eq(row_now.state,'FAILED',point..': still the same give-up episode');t.eq(row_now.notice,ids[1],point..': one id')
      t.eq(told(d),ids[1],point..': told in the end')
    end
    t.eq(K.after_stop,0,point..': nothing after a Stop')
  end
end)

t.test('kill at each point with the owner Stop landing at that moment: nothing is sent after the Stop',function()
  for _,point in ipairs(KILL_POINTS) do
    local K,ctx,files,d,advance,fail=build(point,true)
    local state={value=canon.object()}
    local r=boot.new(ctx)
    local alive,at=run(K,r,ctx,d,advance,fail,0,boot.HOUR+2*boot.SLOW_EVERY,state)
    t.eq(alive,false,point..': the kill point was reached')
    local before=#d.sent
    K.dead=false
    if RESUME_SIDE[point] then r=boot.new(ctx) end
    state.value=canon.object()
    advance(30)
    run(K,r,ctx,d,advance,fail,at+30,at+30+boot.HOUR+3*boot.SLOW_EVERY,state)
    t.eq(#d.sent,before,point..': not one message after the Stop')
    t.eq(K.after_stop,0,point..': no send while the Stop was recorded')
    t.truthy(before<=1)
    if not RESUME_SIDE[point] then  -- the live resume sees the Stop: SKIPPED, the episode ends, the told key is forgotten
      t.eq(row(files).state,'SKIPPED',point..': the resume ends as SKIPPED');t.eq(row(files).notice,nil)
      t.eq(told(d),'none',point..': the told key is forgotten')
    end
  end
end)

t.test('kill + power cut (RAM gone, a new hour, a new episode): one new notice, so at most twice in total, never after the Stop',function()
  for _,stop in ipairs({false,true}) do
    for _,point in ipairs(KILL_POINTS) do
      local state={value=canon.object()}
      local K1,ctxA,filesA,dA,advA,failA=build(point,stop)
      local alive=run(K1,boot.new(ctxA),ctxA,dA,advA,failA,0,boot.HOUR+2*boot.SLOW_EVERY,state)
      t.eq(alive,false,point)
      local before=#dA.sent
      -- the power cut: every RAM file is gone, flash (the marker, the stop latch) stays; the boot starts a new hour
      local n=0
      local ctx2,files2,_,advance2,fail2,ids2=world({new_id=function() n=n+1;return string.format('%032x',0xabc000+n) end})
      for path,text in pairs(filesA) do if string.sub(path,1,5)=='/etc/' then files2[path]=text end end
      K1.dead=false;K1.phase=nil
      dA.files=files2
      local state2={value=canon.object()}
      run(K1,boot.new(ctx2),ctx2,dA,advance2,fail2,0,boot.HOUR+2*boot.SLOW_EVERY,state2)
      local total=#dA.sent
      if stop then
        t.eq(total,before,point..': the Stop is on flash: the new boot sends nothing');t.eq(canon.decode(files2[ROW]).state,'SKIPPED')
      else
        t.eq(total,before+1,point..': one new notice for the new episode');t.truthy(total<=2,point..': at most twice')
        t.eq(canon.decode(files2[ROW]).notice,string.format('%032x',0xabc001))
      end
      t.eq(K1.after_stop,0,point..': nothing after the Stop')
    end
  end
end)

t.run()
