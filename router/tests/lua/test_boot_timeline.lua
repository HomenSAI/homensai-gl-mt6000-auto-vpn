-- alpha12-18 part 1: the boot timeline for the Log window (Lua twin of tests/test_boot_timeline.py). Every case of
-- tests/boot_timeline_cases.json runs here with the same exact expectations as in the Python runtime.
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/harness.lua')
local canon=require('canon')
local bt=require('boot_timeline')

local function read_file(path) local f=assert(io.open(path,'rb'));local s=f:read('*a');f:close();return s end
local CASES=canon.decode(read_file(t.here..'/../boot_timeline_cases.json'))

-- JSON values as the router passes them: null -> nil, a wrapped number -> a Lua number
local function plain(v)
  if v==nil or v==canon.null then return nil end
  if type(v)=='table' then
    local ok,x=pcall(canon.number,v)
    if ok and type(x)=='number' then return x end
  end
  return v
end
local function files_of(v)
  v=plain(v)
  if type(v)~='table' then return v end
  return {vpn_client_booted_mtime=plain(v.vpn_client_booted_mtime),fw3_state_mtime=plain(v.fw3_state_mtime)}
end
local function logread(case)
  if case.generate~=nil then
    local out={}
    for i=1,plain(case.generate.count) do out[#out+1]=(string.gsub(case.generate.line,'{i}',tostring(i))) end
    return table.concat(out,'\n')
  end
  if case.lines~=nil then
    local out={}
    for _,line in ipairs(case.lines) do out[#out+1]=line end
    return table.concat(out,'\n')
  end
  return plain(case.logread)
end
local function run(case) return bt.build(logread(case),plain(case.uptime),plain(case.epoch),files_of(case.files)) end

local BY_NAME={};for _,case in ipairs(CASES.build) do BY_NAME[case.name]=case end
local FIELDS={'who','code','text_ru','text_en','detail'}
local function same(got,want,label)
  t.truthy(got~=nil,label..': row present')
  if got==nil then return end
  t.eq(got.t,plain(want.t),label..' t')
  for _,f in ipairs(FIELDS) do t.eq(got[f],want[f],label..' '..f) end
end

t.test('shared cases: the case file',function()
  t.truthy(#CASES.build>=12,'cases: '..#CASES.build)
  t.truthy(BY_NAME['sample-alpha12-15-boot']~=nil,'the sample is a case')
end)

t.test('shared cases: build (exact rows, byte-identical to Python)',function()
  for _,case in ipairs(CASES.build) do
    local rows=run(case)
    if case.expect~=nil then
      t.eq(#rows,#case.expect,case.name..': rows')
      for i,want in ipairs(case.expect) do same(rows[i],want,case.name..' row '..i) end
    else
      t.eq(#rows,plain(case.expect_count),case.name..': rows')
      same(rows[1],case.expect_first,case.name..' first')
      same(rows[#rows],case.expect_last,case.name..' last')
    end
  end
end)

t.test('shared cases: format_rows',function()
  for _,case in ipairs(CASES.format) do
    local rows
    if case.rows_from~=nil then rows=run(BY_NAME[case.rows_from]) else rows=plain(case.rows) end
    local got=bt.format_rows(rows,plain(case.lang))
    t.eq(#got,#case.expect,case.name..': lines')
    for i,want in ipairs(case.expect) do t.eq(got[i],want,case.name..' line '..i) end
  end
end)

t.test('shared cases: devices_online (a12-43 GL rotation)',function()
  for _,case in ipairs(CASES.online) do
    local rows
    if case.rows_from~=nil then rows=run(BY_NAME[case.rows_from]) else rows=plain(case.rows) end
    local want=nil
    if case.expect~=nil then want=plain(case.expect) end
    t.eq(bt.devices_online(rows),want,case.name)
  end
end)

local RANK={};for i,code in ipairs(bt.ORDER) do RANK[code]=i end
local function check(rows,label)
  t.eq(type(rows),'table',label)
  t.truthy(#rows<=bt.MAX_ROWS,label..': at most 60 rows')
  local seen,seen_episode={},0
  for i,r in ipairs(rows) do
    t.truthy(type(r.t)=='number' and r.t>=0 and r.t==math.floor(r.t),label..': t')
    t.truthy(bt.WHO[r.who]==true,label..': who')
    t.truthy(RANK[r.code]~=nil,label..': code')
    t.truthy(string.find(r.detail,'[^ -~]')==nil,label..': detail is printable ASCII')
    local key=r.code..'\n'..r.detail..'\n'..r.text_en
    -- a12-45: rotation rows are unique per rotation episode (a DONE / FAILED row closes one). Python: Invariants.check
    local closes=r.code=='BOOT-TL-GL-ROTATION-DONE' or r.code=='BOOT-TL-GL-ROTATION-FAILED'
    if r.code=='BOOT-TL-GL-ROTATION' or closes then key=key..'\n'..tostring(seen_episode) end
    t.truthy(not seen[key],label..': unique');seen[key]=true
    if closes then seen_episode=seen_episode+1 end
    if i>1 then
      local p=rows[i-1]
      t.truthy(p.t<r.t or (p.t==r.t and RANK[p.code]<=RANK[r.code]),label..': sorted')
    end
  end
end

t.test('every case keeps the invariants',function()
  for _,case in ipairs(CASES.build) do check(run(case),case.name) end
end)

t.test('a later capture gives the same rows',function()
  local case=BY_NAME['sample-alpha12-15-boot']
  local a=run(case)
  local b=bt.build(logread(case),plain(case.uptime)+600,plain(case.epoch)+600,files_of(case.files))
  t.eq(#b,#a)
  for i=1,#a do same(b[i],a[i],'row '..i) end
end)

t.test('boxed JSON floats are numbers; an empty result encodes as [] (API review 12.11.2026)',function()
  local case=BY_NAME['float-uptime-epoch-mtime']
  local files=canon.object({vpn_client_booted_mtime=case.files.vpn_client_booted_mtime,fw3_state_mtime=case.files.fw3_state_mtime})
  local rows=bt.build(logread(case),case.uptime,case.epoch,files)
  t.truthy(canon.is_float(case.uptime),'the case really carries a boxed float')
  t.eq(#rows,#case.expect,'boxed uptime/epoch/mtime give the rows')
  for i,r in ipairs(rows) do t.eq(r.t,plain(case.expect[i].t),'t '..i);t.eq(r.code,case.expect[i].code,'code '..i) end
  t.eq(canon.encode(bt.build('',1,1,nil)),'[]','empty -> []')
  t.eq(canon.encode(bt.build(nil,nil,nil,nil)),'[]','junk -> []')
end)

t.test('junk arguments never raise',function()
  local sample=logread(BY_NAME['sample-alpha12-15-boot'])
  local nan,inf=0/0,math.huge
  local calls={{nil,nil,nil,nil},{sample,nan,inf,{}},{sample,-5,1e300,{}},{sample,400.68,1e300,{vpn_client_booted_mtime=nan}},
    {{sample},true,false,7},{string.rep('\255\254\0',100),1,2,nil},{sample,400.68,nil,{fw3_state_mtime=1e30}},
    {sample,function() end,'x',{vpn_client_booted_mtime={}}}}
  for i,c in ipairs(calls) do check(bt.build(c[1],c[2],c[3],c[4]),'call '..i) end
  for _,rows in ipairs({5,'x',{5,{},{t=inf,who='GL',text_en='x'},{t=nan,who='GL',text_en='x'}}}) do
    t.eq(#bt.format_rows(rows,'ru'),0)
  end
  t.eq(#bt.format_rows(nil,'ru'),0)
end)

t.test('mutated logs never raise',function()
  local case=BY_NAME['sample-alpha12-15-boot']
  local lines={};for line in string.gmatch(logread(case)..'\n','([^\n]*)\n') do lines[#lines+1]=line end
  local seed=7
  local function rnd(n) seed=(seed*1103515245+12345)%2147483648;return seed%n end
  for _=1,200 do
    local out={}
    for _,line in ipairs(lines) do
      local roll=rnd(100)
      if roll<10 then line=string.sub(line,1,rnd(#line+1))
      elseif roll<20 and #line>0 then
        local i=rnd(#line)+1
        line=string.sub(line,1,i-1)..string.char(rnd(256))..string.sub(line,i+1)
      elseif roll<25 then line=string.rep(line,3) end
      out[#out+1]=line
    end
    for i=#out,2,-1 do local j=rnd(i)+1;out[i],out[j]=out[j],out[i] end
    check(bt.build(table.concat(out,'\n'),400.68,1794483648.472031,files_of(case.files)),'mutated')
  end
end)

t.run()
