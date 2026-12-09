-- R3 (2.1.0-alpha12): writer_alarm.lua on the shared cases of writer_alarm.py (../writer_alarm_cases.json) and the
-- Telegram writer notice key/text (telegram.lua, twin of telegram_report.writer_notice_*). Python: ../test_writer_alarm.py.
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/harness.lua')
local canon=require('canon')
local W=require('writer_alarm')

local function read_file(path) local f=assert(io.open(path,'rb'));local s=f:read('*a');f:close();return s end
local function write_file(path,text) local f=assert(io.open(path,'wb'));f:write(text);f:close() end
local DATA=canon.decode(read_file(t.here..'/../writer_alarm_cases.json'))
local NOW=canon.number(DATA.now)
local base=(os.getenv('HOMENSAI_TEST_RUNTIME') or os.getenv('TMPDIR') or '/tmp')..'/writer-alarm-lua-'..tostring(os.time())

local function value_of(v) if canon.is_float(v) then return canon.number(v) end;if v==canon.null then return nil end;return v end

local count=0
local function build(case)
  count=count+1
  local root=base..'-'..count
  os.execute("rm -rf '"..root.."' && mkdir -p '"..root.."/persist' '"..root.."/runtime'")
  local persist,runtime=root..'/persist',root..'/runtime'
  local function fill(text) return (string.gsub(text,'{runtime}',runtime)) end
  local record,marker=value_of(case.record),value_of(case.marker)
  if record~=nil then
    local text=type(record)=='string' and record or canon.encode(record)
    write_file(persist..'/'..W.RECORD,fill(text))
  end
  if marker~=nil then write_file(runtime..'/'..W.MARKER,fill(marker)) end
  if case.status==true then
    local named=marker and string.match(fill(marker),'^%s*(.-)%s*$') or fill(record.status)
    write_file(named,'0\n')
  end
  local boot=root..'/boot_id'
  if value_of(case.boot)~=nil then write_file(boot,case.boot..'\n') end
  return root,persist,runtime,boot
end

t.test('alarm: the shared cases of writer_alarm.py',function()
  for _,case in ipairs(DATA.cases) do
    local root,persist,runtime,boot=build(case)
    local got=W.alarm(NOW,persist,runtime,boot)
    local expect=value_of(case.expect)
    if expect==nil then t.eq(got,nil,case.name)
    else
      t.truthy(got~=nil,case.name..': expected an alarm')
      for key,value in pairs(expect) do t.eq(value_of(got[key]),value_of(value),case.name..' '..key) end
      if expect.since==nil then t.truthy(type(value_of(got.since))=='number',case.name..': file time') end
    end
    os.execute("rm -rf '"..root.."'")
  end
end)

t.test('constants: the same as writer_alarm.py',function()
  t.eq({W.RECORD,W.MARKER,W.ALARM_AFTER,W.CODE},{'writer-pending.json','writer-unresolved',300,'WRITER-UNRESOLVED-ALARM'})
end)

t.test('telegram writer notice: key and text as telegram_report.py',function()
  local tg=require('telegram')
  local alarm=canon.object({code='WRITER-UNRESOLVED-ALARM',since=canon.float(999600.7),age=400,command='uci',damaged=true})
  t.eq(tg.writer_notice_key(alarm),'WRITER:999600')
  t.eq(tg.writer_notice_key(canon.object({code='WRITER-UNRESOLVED-ALARM',since=canon.null})),'WRITER:damaged')
  t.eq(tg.writer_notice_key(nil),nil)
  t.eq(tg.writer_notice_key(canon.object({code='OTHER'})),nil)
  local text=tg.writer_notice_text(alarm)
  t.truthy(string.find(text,'HomenSAI Auto VPN notice: WRITER-UNRESOLVED-ALARM\n',1,true)==1,'header')
  for _,part in ipairs({'(uci) has not confirmed its end for 400 s','cannot be read back','Clear the stuck writer record',
                        'Снять зависшую запись','не подтвердила завершение уже 400 с'}) do
    t.truthy(string.find(text,part,1,true),part)
  end
  local unsafe=tg.writer_notice_text(canon.object({code='WRITER-UNRESOLVED-ALARM',command='x;reboot',age=canon.null}))
  t.truthy(string.find(unsafe,'(unknown)',1,true) and string.find(unsafe,'for ? s',1,true),'unsafe command and unknown age')
end)

t.run()
