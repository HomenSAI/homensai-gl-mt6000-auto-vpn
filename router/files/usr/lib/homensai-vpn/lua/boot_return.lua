-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- boot_return.lua: twin of boot_return.py (a12-54, U1): the countdown «Auto is returning: ~N s» after a power-on with the owner's
-- Auto on. Pure functions plus one recorder (monitor.lua passes read/write closures). Same cases: tests/boot_return_cases.json.
local canon=require('canon')
local NULL=canon.null
local M={}
M.FILE='boot-return.json';M.SEEN='boot-return-seen.json';M.SHOWN='boot-return-shown.json';M.EARLY=150
M.OWNER={['ROLLBACK-GIVEN-UP']=true}  -- a blocker only the owner's Start ends: no countdown
M.DEFAULT=200;M.KEEP=10;M.WINDOW=900
M.WORKING={OBSERVING=true,COMMITTED=true,['DEGRADED-ON-RESERVE']=true}
M.STAGES={gl={'ждём, пока GL.iNet закончит свой запуск','waiting for GL.iNet to finish its start'},
  routes={'проверяем маршруты GL','checking the GL routes'},
  channels={'проверяем оба канала','checking both channels'}}
M.HELP={'Справка: «После включения интернет есть, а Auto возвращается ~3 минуты»','Help: "Internet is back after power-on but Auto takes ~3 minutes"'}

local function num(v) return canon.number(v) end
local function whole(v) local n=num(v);return n~=nil and n==n and n~=math.huge and n~=-math.huge and n==math.floor(n) end
local function dict(v) return canon.is_object(v) end

-- clean(raw): the recorded durations of a file body: whole seconds 1..WINDOW, the newest KEEP
function M.clean(raw)
  local rows={}
  local list=dict(raw) and raw.durations or nil
  if type(list)=='table' and list~=NULL and not dict(list) then
    for _,x in ipairs(list) do if whole(x) and num(x)>=1 and num(x)<=M.WINDOW then rows[#rows+1]=math.floor(num(x)) end end
  end
  local out={}
  for i=math.max(1,#rows-M.KEEP+1),#rows do out[#out+1]=rows[i] end
  return out
end

function M.estimate(durations)
  local rows=M.clean(canon.object({durations=durations}))
  table.sort(rows)
  if #rows==0 then return M.DEFAULT end
  local middle=math.floor(#rows/2)
  if #rows%2==1 then return rows[middle+1] end
  return math.floor((rows[middle]+rows[middle+1])/2)
end

function M.stage(native,fast_boot,auto)
  if not dict(auto) or auto.requested~='on' then return nil end
  native=dict(native) and native or {}
  local state=native.state
  if M.WORKING[state] then return nil end
  local codes={}
  if type(native.reason)=='string' then codes[#codes+1]=native.reason end
  if type(native.blockers)=='table' and native.blockers~=NULL and not dict(native.blockers) then
    for _,c in ipairs(native.blockers) do if type(c)=='string' then codes[#codes+1]=c end end
  end
  for _,c in ipairs(codes) do if M.OWNER[c] then return nil end end
  for _,c in ipairs(codes) do if c=='GL-SETTLING' then return 'gl' end end
  for _,c in ipairs(codes) do if string.sub(c,1,3)=='GL-' then return 'routes' end end
  if type(state)~='string' or state=='SERVICE-STOPPED' then return 'gl' end
  return 'channels'
end

function M.field(uptime,native,fast_boot,auto,durations)
  local u=num(uptime)
  if type(u)~='number' or u~=u or u==math.huge or u<0 or u>M.WINDOW then return nil end
  local where=M.stage(native,fast_boot,auto)
  if where==nil then return nil end
  local est=M.estimate(durations);local up=math.floor(u)
  local left=est-up
  local longer=left<=0
  local s=M.STAGES[where]
  local head_ru,head_en
  if longer then head_ru,head_en='Auto возвращается: дольше обычного','Auto is returning: longer than usual'
  else head_ru,head_en=string.format('Auto возвращается: ~%d с',left),string.format('Auto is returning: ~%d s',left) end
  return canon.object({est=est,uptime=up,left=longer and NULL or left,longer=longer,stage=where,
    ru=head_ru..' · '..s[1]..' · '..M.HELP[1],en=head_en..' · '..s[2]..' · '..M.HELP[2]})
end

-- note(io, runtime, persist, native_state, uptime): once per boot, when the controller first shows OBSERVING, remember the uptime.
-- io: read_json(path,default), write_json(path,value) (flash), write_ram(path,value). Never raises. -> true when recorded.
function M.history(io,persist)
  local ok,rows=pcall(function() return M.clean(io.read_json(persist..'/'..M.FILE,NULL)) end)
  return ok and rows or {}
end

function M.note(io,runtime,persist,native_state,uptime,auto)
  local ok,recorded=pcall(function()
    local u=num(uptime)
    local good=type(u)=='number' and u==u and u~=math.huge and u~=-math.huge
    local function has(name) local v=io.read_json(runtime..'/'..name,NULL);return v~=NULL and v~=nil end
    if dict(auto) and auto.requested=='on' and not M.WORKING[native_state] and good and u>=0 and u<=M.EARLY and not has(M.SHOWN) then
      io.write_ram(runtime..'/'..M.SHOWN,canon.object({uptime=math.floor(u)}))
    end
    if native_state~='OBSERVING' then return false end
    if has(M.SEEN) then return false end
    local early=has(M.SHOWN)
    io.write_ram(runtime..'/'..M.SEEN,canon.object({uptime=good and math.floor(u) or NULL}))
    if not early or not good or u<1 or u>M.WINDOW then return false end
    local rows=M.history(io,persist)
    rows[#rows+1]=math.floor(u)
    local out={}
    for i=math.max(1,#rows-M.KEEP+1),#rows do out[#out+1]=rows[i] end
    io.write_json(persist..'/'..M.FILE,canon.object({durations=canon.array(out)}))
    return true
  end)
  return ok and recorded==true
end

return M
