-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module, a12-117 stats: the 24-hour TRAFFIC of the tunnels (pure; it only observes). Python twin: py/ov_traffic.py (the reference:
-- read its header - the counters, the one-minute buckets, the gaps, the RAM / flash cadence). Shared cases: tests/test_ov_traffic117.py.
--   M.new() M.clean(x) M.saved(tr) M.tick(tr,mono,wall,devs) M.view(tr,wall) M.read_devs(root) M.observe(app,now) M.status(app,st)
local TLN=require('ov_tline')
local M={}
M.BUCKET=60
M.KEEP=1440
M.MAX_DT=120
M.RAM_EVERY=60
M.FLASH_EVERY=3600
M.FILE='traffic.json'
M.SCHEMA=1
M.BINS=144
M.SPAN=10
local MAX_BYTES=1099511627776  -- 2^40
local INT_MAX=2147483647

local function isint(v,lo,hi) return type(v)=='number' and v==math.floor(v) and v>=lo and v<=hi end
local function r2(x) return math.floor(x*100+0.5)/100 end
local function mb(nbytes,secs) return r2(nbytes*8.0/1e6/secs) end

function M.new() return {v=M.SCHEMA,b={},m={},c=nil,last=nil} end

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
  local cov={}
  for _,r in ipairs(type(x.m)=='table' and x.m or {}) do
    if type(r)=='table' and #r==2 and isint(r[1],0,INT_MAX) and isint(r[2],1,2^M.SPAN-1) and not (#cov>0 and r[1]<=cov[#cov][1]) then
      cov[#cov+1]={r[1],r[2]}
    end
  end
  for _,r in ipairs(cov) do if r[1]>=cov[#cov][1]-M.BINS then tr.m[#tr.m+1]=r end end
  return tr
end

function M.saved(tr) return {v=M.SCHEMA,b=tr.b,m=tr.m} end

-- a13-149 (audit A3): the bytes since the previous reading of EVERY device; the baselines move (see py _deltas)
local function deltas(tr,m,devs)
  local old,new=tr.c or {},{}
  local dl,ul,seen=0,0,false
  for d,v in pairs(devs) do
    local p=old[d]
    new[d]={v[1],v[2],m}
    if p~=nil and m-p[3]>0 and m-p[3]<=M.MAX_DT and v[1]>=p[1] and v[2]>=p[2] then dl=dl+v[1]-p[1];ul=ul+v[2]-p[2];seen=true end
  end
  for d,p in pairs(old) do
    if new[d]==nil and m-p[3]>=0 and m-p[3]<=M.MAX_DT then new[d]=p end
  end
  tr.c=new
  return dl,ul,seen
end

-- a13-149 (audit A4): the minute was measured, counted once (see py _measured)
local function measured(tr,idx)
  local cov=tr.m
  local k=math.floor(idx/M.SPAN)
  local bit=2^(idx%M.SPAN)
  if #cov==0 or cov[#cov][1]<k then
    cov[#cov+1]={k,0}
    while cov[1][1]<k-M.BINS do table.remove(cov,1) end
  end
  local c=cov[#cov]
  if c[1]~=k or math.floor(c[2]/bit)%2==1 then return false end
  c[2]=c[2]+bit
  return true
end

function M.tick(tr,mono,wall,devs)
  if type(mono)~='number' or type(devs)~='table' then return false end
  for _,v in pairs(devs) do
    if not isint(v[1],0,9007199254740991) or not isint(v[2],0,9007199254740991) then return false end
  end
  local m=math.floor(mono)
  local last=tr.last
  tr.last=m
  local dl,ul,seen=deltas(tr,m,devs)
  if type(wall)~='number' or wall<=0 then return false end
  if type(last)~='number' or not (m-last>0 and m-last<=M.MAX_DT) then return false end
  local idx=math.floor(wall/M.BUCKET)
  local b=tr.b
  local changed=TLN.rebase(b,idx)>0
  if TLN.rebase(tr.m,math.floor(idx/M.SPAN))>0 then changed=true end
  if seen and measured(tr,idx) then changed=true end  -- Codex r5 #11 (see py)
  if dl==0 and ul==0 then return changed end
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
  local cov,minutes={},0  -- a13-149 (audit A4): the measured minutes; rows older than the coverage = the span as before (see py)
  for _,r in ipairs(tr.m) do if r[1]>=math.floor(now/M.SPAN)-M.BINS then
    cov[#cov+1]=r
    for i=0,M.SPAN-1 do  -- Codex r6 #16: exactly the minutes of these 24 h (see py)
      local x=r[1]*M.SPAN+i
      if math.floor(r[2]/2^i)%2==1 and x>now-M.KEEP and x<=now then minutes=minutes+1 end
    end
  end end
  if #rows>0 and (#cov==0 or math.floor(rows[1][1]/M.SPAN)<cov[1][1]) then minutes=math.max(1,math.min(M.KEEP,now-rows[1][1]+1)) end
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

function M.read_devs(root)
  root=root or '/sys/class/net'
  local out,found={},false
  for _,d in ipairs(DEVS) do
    local a=readnum(root..'/'..d..'/statistics/rx_bytes')
    local b=readnum(root..'/'..d..'/statistics/tx_bytes')
    if a~=nil and b~=nil then out[d]={a,b};found=true end
  end
  if found then return out end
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
  local c=M.read_devs(app.root and app.root~='' and (app.root..'/sys-class-net') or nil)
  if c==nil then return end
  local n0=#tr.b>0 and tr.b[#tr.b][1] or 0
  if not M.tick(tr,now,w,c) then return end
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
