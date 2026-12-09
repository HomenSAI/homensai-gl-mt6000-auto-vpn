-- Fix P5 (plug-cut test on the MT3000 alpha12, 09.11.2026): the boot resume says RESUMED only on proof and keeps pressing Start
-- for the hour while the owner's Start is the newer action. Shared cases tests/resume_proof_cases.json, Python twin
-- tests/test_resume_proof.py (same expected table): boot_resume.new ticked every EVERY s on a simulated clock.
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/harness.lua')
local canon=require('canon')
local M=require('boot_resume')

local function read_file(path) local f=assert(io.open(path,'rb'));local s=f:read('*a');f:close();return s end
local CASES=canon.decode(read_file((arg[0]:match('^(.*)/[^/]*$') or '.')..'/../resume_proof_cases.json'))
local SEEDED=canon.decode(read_file((arg[0]:match('^(.*)/[^/]*$') or '.')..'/../resume_seeded_cases.json'))
local function none(v) return v==nil or v==canon.null end
local LIMIT=M.HOUR+120
local function press_id(n) return string.rep(string.format('%x',n),32) end
local function copy(row) local out=canon.object({});for k,v in pairs(row) do out[k]=v end;return out end

local function replay(case)
  local files={};local mono=60;local wall=1000;local base=mono
  local presses={};local pending={};local seq=0
  local intent=canon.object({mode='off',request_source='programmatic'})  -- the fence of the boot recovery
  local marker=case.marker
  if marker==nil then marker=500 end
  if not none(marker) then files['/etc/auto-resume.json']=M.marker(marker) end
  local latch=case.latch
  if latch==nil then latch=400 end
  if not none(latch) then files['/etc/native-stop.json']=canon.encode(canon.object({requested=canon.float(latch),request_source='manual'})) end
  local function write_state(row,n)
    local id=row.id
    if id=='@press' then id=press_id(n) elseif id=='@id' then id=n end
    local data=canon.object({id=id,phase=row.phase,ran=row.ran,started=canon.float(1000)})
    files['/etc/'..M.PAIR_STATE]=canon.encode(canon.object({data=data,sha256=canon.digest(data)}))
    -- owner decision 10.11.2026: a session that runs carries traffic (the supervisor's proof) unless the row says traffic false
    if row.phase=='RUNNING' and row.traffic~=false then files['/run/'..M.TRAFFIC]=canon.encode(canon.object({session=id,started=canon.float(1000),role='source',time=canon.float(1000)})) end
  end
  local snapshot=nil
  if not none(case.flash_state) then write_state(case.flash_state,nil) end
  local function schedule(at,action) seq=seq+1;pending[#pending+1]={at=at,seq=seq,action=action} end
  local function now() return mono-base end
  -- seeded timelines: the pair start of request id begins 60 s later when the reserve is accepted by then, else fails after 45 s
  local function outcome(id)
    local ok_at=case.ok_at
    if not none(ok_at) and now()+60>=ok_at then schedule(now()+60,{'event',canon.object({state=canon.object({id='@id',phase='RUNNING',ran=true})}),id})
    else schedule(now()+45,{'fail',canon.object({mode='off',failed_request_id=id,failure_code=case.fail_code,request_source='programmatic'}),nil}) end
  end
  if canon.is_array(case.readopt_at) then for k,at in ipairs(case.readopt_at) do schedule(at,{'readopt',k-1,nil}) end end
  local ctx={read=function(p) return files[p] end,exists=function(p) return files[p]~=nil end,write_ram=function(p,text) files[p]=text end,
    now=function() return wall end,uptime=function() return mono end,runtime='/run',persist='/etc',FALLBACK={},
    intent=function() return copy(intent) end,revision=function() return string.rep('a',32) end,fallback=function() end}
  ctx.start=function()
    local n=#presses+1;presses[n]=now()
    local spec={}
    local all=canon.is_object(case.presses) and case.presses['*'] or nil
    if canon.is_object(all) then for k,v in pairs(all) do spec[k]=v end end
    local own=canon.is_object(case.presses) and case.presses[tostring(n)] or nil
    if canon.is_object(own) then for k,v in pairs(own) do spec[k]=v end end
    local row=canon.object({mode='on',id=press_id(n),request_source='programmatic'})
    local on_after=spec.on_after
    if on_after==nil then on_after=0 end
    if on_after==0 then intent=row
    elseif not none(on_after) then schedule(now()+on_after,{'intent',row,n}) end
    if not none(spec.fail_after) then
      schedule(now()+spec.fail_after,{'fail',canon.object({mode='off',failed_request_id=press_id(n),failure_code=spec.failure_code,request_source='programmatic'}),n})
    end
    for _,event in ipairs(case.events) do if event.press==n then schedule(now()+event.after,{'event',event,n}) end end
    if case.ok_at~=nil then outcome(press_id(n)) end
    return canon.object({accepted=true,queued=true})
  end
  local function apply()
    local due,rest={},{}
    for _,item in ipairs(pending) do if item.at<=now() then due[#due+1]=item else rest[#rest+1]=item end end
    pending=rest
    table.sort(due,function(a,b) if a.at~=b.at then return a.at<b.at end;return a.seq<b.seq end)
    for _,item in ipairs(due) do
      local kind,value,n=item.action[1],item.action[2],item.action[3]
      if kind=='intent' then intent=value
      elseif kind=='readopt' then
        if intent.mode=='on' then  -- an outside change: pair.readopt_running re-requests with a new id
          local id=string.rep(string.format('%02x',0xe0+value),16);intent=canon.object({mode='on',id=id,request_source='programmatic'});outcome(id)
        end
      elseif kind=='fail' then if intent.id==value.failed_request_id then intent=value end
      else
        if value.stop==true then files['/etc/native-stop.json']=canon.encode(canon.object({requested=canon.float(900),request_source='manual'})) end
        if not none(value.intent) then
          local row=copy(value.intent)
          for _,key in ipairs({'id','failed_request_id'}) do if row[key]=='@press' then row[key]=press_id(n) end end
          intent=row
        end
        if not none(value.state) then write_state(value.state,n) end
        if not none(value.traffic) then
          local id=value.traffic=='@press' and press_id(n) or value.traffic
          files['/run/'..M.TRAFFIC]=canon.encode(canon.object({session=id,started=canon.float(1000),role='source',time=canon.float(1000)}))
        end
      end
    end
  end
  local r=M.new(ctx)
  r.tick()
  while not r.done and now()<=LIMIT do
    mono=mono+M.EVERY;wall=wall+M.EVERY;apply()
    if now()>LIMIT then break end
    r.tick()
    if case.snapshot_at~=nil and snapshot==nil and now()>=case.snapshot_at then
      local s=canon.decode(files['/run/'..M.STATE]);snapshot={state=s.state,code=not none(s.code) and s.code or nil}
    end
  end
  local row=canon.decode(files['/run/'..M.STATE])
  local code=row.code
  if none(code) then code=nil end
  return {state=row.state,code=code,presses=#presses,snapshot=snapshot}
end

t.test('shared scenarios (resume_proof_cases.json)',function()
  for _,case in ipairs(CASES.scenarios) do
    local got=replay(case)
    local want=case.expect
    local code=want.code
    if none(code) then code=nil end
    t.eq({got.state,got.code},{want.state,code},case.name)
    if want.presses~=nil then t.eq(got.presses,want.presses,case.name)
    else t.truthy(got.presses>=want.presses_min,case.name..': presses '..got.presses) end
    if want.snapshot~=nil then
      local sc=want.snapshot.code;if none(sc) then sc=nil end
      t.eq({got.snapshot and got.snapshot.state,got.snapshot and got.snapshot.code},{want.snapshot.state,sc},case.name..' (snapshot)')
    end
  end
end)

t.test('seeded timelines (resume_seeded_cases.json): the same state, code and presses as the Python twin',function()
  for _,case in ipairs(SEEDED.scenarios) do
    local got=replay(case)
    local code=case.expect.code
    if none(code) then code=nil end
    t.eq({got.state,got.code,got.presses},{case.expect.state,code,case.expect.presses},case.name)
  end
end)

t.test('stop_label: shared cases',function()
  for _,case in ipairs(CASES.stop_label) do
    local files={}
    if not none(case.marker) then files['/etc/auto-resume.json']=M.marker(case.marker) end
    if not none(case.latch) then files['/etc/native-stop.json']=canon.encode(canon.object({requested=canon.float(case.latch)})) end
    if not none(case.resume) then files['/run/'..M.STATE]=canon.encode(case.resume) end
    local reason,row=M.stop_label(function(p) return files[p] end,'/etc','/run')
    t.eq(reason,case.expect,case.name)
    if reason~='CLIENT-STOP' and not none(case.resume) then t.eq(row.state,case.resume.state,case.name) end
    if reason=='CLIENT-STOP' then t.eq(row,nil,case.name) end
  end
end)

t.test('session_running needs the id, ran, a live phase and the checksum',function()
  local files={}
  local id=string.rep('1',32)
  local function write(data,digest) files['/etc/'..M.PAIR_STATE]=canon.encode(canon.object({data=data,sha256=digest or canon.digest(data)})) end
  local function read(p) return files[p] end
  t.eq(M.session_running(read,'/etc',id),false,'no file')
  write(canon.object({id=id,phase='RUNNING',ran=true}));t.eq(M.session_running(read,'/etc',id),true)
  t.eq(M.session_running(read,'/etc',string.rep('2',32)),false,'another id');t.eq(M.session_running(read,'/etc',nil),false)
  write(canon.object({id=id,phase='RUNNING',ran=true}),string.rep('0',64));t.eq(M.session_running(read,'/etc',id),false,'bad checksum')
  for _,c in ipairs({{'STARTING',false},{'STOPPED',true},{'FAILED',true},{'HELD',false}}) do
    write(canon.object({id=id,phase=c[1],ran=c[2]}));t.eq(M.session_running(read,'/etc',id),false,c[1])
  end
  write(canon.object({id=id,phase='HELD',ran=true}));t.eq(M.session_running(read,'/etc',id),true,'held after it ran')
  files['/etc/'..M.PAIR_STATE]='{not json';t.eq(M.session_running(read,'/etc',id),false)
end)

t.test('proof_level needs the traffic record of the same session (owner decision 10.11.2026)',function()
  local files={}
  local id=string.rep('1',32)
  local function read(p) return files[p] end
  t.eq(M.proof_level(read,'/etc','/run',id),nil,'not begun')
  local data=canon.object({id=id,phase='RUNNING',ran=true,started=canon.float(1000)})
  files['/etc/'..M.PAIR_STATE]=canon.encode(canon.object({data=data,sha256=canon.digest(data)}))
  t.eq(M.proof_level(read,'/etc','/run',id),'running','begun, no proof')
  files['/run/'..M.TRAFFIC]=canon.encode(canon.object({session=string.rep('2',32),started=canon.float(1000),role='source',time=1}))
  t.eq(M.proof_level(read,'/etc','/run',id),'running','another session')
  files['/run/'..M.TRAFFIC]=canon.encode(canon.object({session=id,started=canon.float(1000),role='other',time=1}))
  t.eq(M.proof_level(read,'/etc','/run',id),'running','bad role')
  files['/run/'..M.TRAFFIC]=canon.encode(canon.object({session=id,started=canon.float(999),role='target',time=1}))
  t.eq(M.proof_level(read,'/etc','/run',id),'running','review a12-3 v007: a proof of an earlier session instance of the same request')
  files['/run/'..M.TRAFFIC]=canon.encode(canon.object({session=id,role='target',time=1}))
  t.eq(M.proof_level(read,'/etc','/run',id),'running','a proof without the begin stamp')
  files['/run/'..M.TRAFFIC]=canon.encode(canon.object({session=id,started=canon.float(1000),role='target',time=1}))
  t.eq(M.proof_level(read,'/etc','/run',id),'carrying')
  files['/run/'..M.TRAFFIC]='{not json'
  t.eq(M.proof_level(read,'/etc','/run',id),'running')
end)

t.run()
