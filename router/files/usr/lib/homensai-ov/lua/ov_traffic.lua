-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module, a12-117 stats: the 24-hour TRAFFIC of the tunnels (pure; it only observes). Python twin: py/ov_traffic.py (the reference:
-- read its header - the counters, the one-minute buckets, the gaps, the RAM / flash cadence). Shared cases: tests/test_ov_traffic117.py.
--   M.new() M.clean(x) M.saved(tr) M.tick(tr,mono,wall,rx,tx) M.view(tr,wall) M.read_counters(root) M.observe(app,now) M.status(app,st)
local M={}
M.BUCKET=60
M.KEEP=1440
M.MAX_DT=120
M.RAM_EVERY=60
M.FLASH_EVERY=3600
M.FILE='traffic.json'
M.SCHEMA=1
M.BINS=144
local MAX_BYTES=1099511627776  -- 2^40
local INT_MAX=2147483647

local function isint(v,lo,hi) return type(v)=='number' and v==math.floor(v) and v>=lo and v<=hi end
local function r2(x) return math.floor(x*100+0.5)/100 end
local function mb(nbytes,secs) return r2(nbytes*8.0/1e6/secs) end

function M.new() return {v=M.SCHEMA,b={},c=nil,last=nil} end

function M.clean(x)
  local tr=M.new()
  if type(x)~='table' or x.v~=M.SCHEMA then return tr end
  local out={}
  for _,r in ipairs(type(x.b)=='table' and x.b or {}) do
    if type(r)=='table' and #r==3 and isint(r[1],0,INT_MAX) and isint(r[2],0,MAX_BYTES) and isint(r[3],0,MAX_BYTES)
       and not (#out>0 and r[1]<=out[#out][1]) then
      out[#out+1]={r[1],r[2],r[3]}
    end
  end
  if #out>0 then
    local keep={}
    for _,r in ipairs(out) do if r[1]>out[#out][1]-M.KEEP then keep[#keep+1]=r end end
    out=keep
  end
  tr.b=out
  return tr
end

function M.saved(tr) return {v=M.SCHEMA,b=tr.b} end

function M.tick(tr,mono,wall,rx,tx)
  if type(mono)~='number' or not isint(rx,0,9007199254740991) or not isint(tx,0,9007199254740991) then return false end
  local m=math.floor(mono)
  local last=tr.last
  tr.last=m
  local prev=tr.c
  tr.c={rx,tx}
  if type(wall)~='number' or wall<=0 then return false end
  if prev==nil or type(last)~='number' or not (m-last>0 and m-last<=M.MAX_DT) then return false end
  if rx<prev[1] or tx<prev[2] then return false end
  local dl,ul=rx-prev[1],tx-prev[2]
  if dl==0 and ul==0 then return false end
  local idx=math.floor(wall/M.BUCKET)
  local b=tr.b
  if #b==0 or b[#b][1]<idx then
    b[#b+1]={idx,0,0}
    while #b>0 and b[1][1]<=idx-M.KEEP do table.remove(b,1) end
  end
  local bk=b[#b]
  bk[2]=math.min(MAX_BYTES,bk[2]+dl)
  bk[3]=math.min(MAX_BYTES,bk[3]+ul)
  return true
end

function M.view(tr,wall)
  local now=(type(wall)=='number' and wall>0) and math.floor(wall/M.BUCKET) or nil
  if now==nil then
    return {v=M.SCHEMA,now=nil,dl=0,ul=0,minutes=0,avg_dl=0.0,avg_ul=0.0,max_dl=0.0,max_ul=0.0,bins={}}
  end
  local rows,by={},{}
  for _,r in ipairs(tr.b) do
    if r[1]>now-M.KEEP and r[1]<=now then rows[#rows+1]=r;by[r[1]]=r end
  end
  local dl,ul=0,0
  for _,r in ipairs(rows) do dl=dl+r[2];ul=ul+r[3] end
  local minutes=0
  if #rows>0 then minutes=math.max(1,math.min(M.KEEP,now-rows[1][1]+1)) end
  local bins={}
  local per=math.floor(M.KEEP/M.BINS)
  for i=0,M.BINS-1 do
    local lo=now-M.KEEP+1+i*per
    local sd,su=0,0
    for k=lo,lo+per-1 do
      local r=by[k]
      if r then sd=sd+r[2];su=su+r[3] end
    end
    bins[#bins+1]={mb(sd,per*M.BUCKET),mb(su,per*M.BUCKET)}
  end
  local mxd,mxu=0.0,0.0
  for _,r in ipairs(rows) do
    local a,c=mb(r[2],M.BUCKET),mb(r[3],M.BUCKET)
    if a>mxd then mxd=a end
    if c>mxu then mxu=c end
  end
  return {v=M.SCHEMA,now=now,dl=dl,ul=ul,minutes=minutes,
          avg_dl=minutes>0 and mb(dl,minutes*M.BUCKET) or 0.0,avg_ul=minutes>0 and mb(ul,minutes*M.BUCKET) or 0.0,
          max_dl=mxd,max_ul=mxu,bins=bins}
end

local DEVS={}
for i=1,8 do DEVS[#DEVS+1]='ovw'..i end
for i=1,8 do DEVS[#DEVS+1]='ovo'..i end
for i=51,58 do DEVS[#DEVS+1]='ovo'..i end

local function readnum(path)
  local f=io.open(path,'r')
  if not f then return nil end
  local s=f:read('*l')
  f:close()
  return tonumber(s)
end

function M.read_counters(root)
  root=root or '/sys/class/net'
  local rx,tx,found=0,0,false
  for _,d in ipairs(DEVS) do
    local a=readnum(root..'/'..d..'/statistics/rx_bytes')
    local b=readnum(root..'/'..d..'/statistics/tx_bytes')
    if a~=nil and b~=nil then rx=rx+a;tx=tx+b;found=true end
  end
  if found then return rx,tx end
  return nil
end

local function read(app)
  local E=require('ov_exec')
  local x=E.read_json(app:r(M.FILE))
  if type(x)=='table' then return M.clean(x) end
  return M.clean(E.read_json(app:p(M.FILE)))
end

function M.observe(app,now)
  local E=require('ov_exec')
  local tr=app._traffic
  if tr==nil then
    tr=read(app);app._traffic=tr
    app._traffic_ram=now;app._traffic_fl=now
  end
  local w=nil
  if app:clock_synced() then w=app.ctx:wall() end
  local rx,tx=M.read_counters(app.root and app.root~='' and (app.root..'/sys-class-net') or nil)
  if rx==nil then return end
  local n0=#tr.b>0 and tr.b[#tr.b][1] or 0
  if not M.tick(tr,now,w,rx,tx) then return end
  local n1=#tr.b>0 and tr.b[#tr.b][1] or 0
  if n1~=n0 or not (now-app._traffic_ram>=0 and now-app._traffic_ram<M.RAM_EVERY) then
    app._traffic_ram=now
    E.write_json(app:r(M.FILE),M.saved(tr),false)
  end
  if not (now-app._traffic_fl>=0 and now-app._traffic_fl<M.FLASH_EVERY) then
    app._traffic_fl=now
    E.write_json(app:p(M.FILE),M.saved(tr),true)
  end
end

function M.status(app,st)
  local ok,v=pcall(function() return M.view(app._traffic or read(app),app.ctx:wall()) end)
  st.traffic=ok and v or nil
end

return M
