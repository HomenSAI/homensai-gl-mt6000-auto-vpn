-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module, a12-112 stats: the 24-hour TIMELINE of the LAN carrier (pure; it only observes). Python twin: py/ov_tline.py (the
-- reference: read its header - the sample, the 5-minute buckets, the losses, the RAM / flash cadence). Shared cases:
-- tests/test_ov_tline.py + tests/ov_driver_tline.lua.
--   M.new() M.clean(x) M.key(prov,proto,bridge,reserve) M.tick(tl,mono,wall,smp) M.saved(tl) M.view(tl,wall) M.sample(model,view,st,prov_of)
--   M.observe(app,model,view,st,now) M.status(app,st)
local M={}
M.BUCKET=300
M.KEEP=288
M.MAX_DT=120
M.RAM_EVERY=60
M.FLASH_EVERY=3600
M.FILE='timeline.json'
M.SCHEMA=1
local INT_MAX=2147483647

local function isint(v,lo,hi) return type(v)=='number' and v==math.floor(v) and v>=lo and v<=hi end

local function keyok(k)
  if type(k)~='string' then return false end
  local p,proto,b,r=k:match('^([^|]+)|([^|]+)|([01])|([01])$')
  if not p or (p~='?' and (#p>32 or p:find('[^%w ._+-]'))) then return false end
  return proto=='wg' or proto=='ovpn' or proto=='?'
end

function M.new() return {v=M.SCHEMA,b={},dn=nil,last=nil,f=0,pd=0} end

function M.key(prov,proto,bridge,reserve)
  local p=type(prov)=='string' and prov:gsub('[^%w ._+-]',''):sub(1,32) or ''
  if p=='' then p='?' end
  if proto~='wg' and proto~='ovpn' then proto='?' end
  return p..'|'..proto..'|'..(bridge and '1' or '0')..'|'..(reserve and '1' or '0')
end

function M.clean(x)
  local tl=M.new()
  if type(x)~='table' or x.v~=M.SCHEMA then return tl end
  local out={}
  for _,r in ipairs(type(x.b)=='table' and x.b or {}) do
    if type(r)=='table' and #r==5 and isint(r[1],0,INT_MAX) and isint(r[2],0,2*M.BUCKET) and isint(r[3],0,2*M.BUCKET)
        and isint(r[4],0,INT_MAX) and not (#out>0 and r[1]<=out[#out][1]) then
      local c,n={},0
      if type(r[5])=='table' then
        local ks={}
        for k in pairs(r[5]) do if type(k)=='string' then ks[#ks+1]=k end end
        table.sort(ks)
        for _,k in ipairs(ks) do
          local s=r[5][k]
          if keyok(k) and isint(s,1,2*M.BUCKET) and n<16 then c[k]=s;n=n+1 end
        end
      end
      out[#out+1]={r[1],r[2],r[3],r[4],c}
    end
  end
  if #out>0 then
    local top,o2=out[#out][1],{}
    for _,r in ipairs(out) do if r[1]>top-M.KEEP then o2[#o2+1]=r end end
    out=o2
  end
  tl.b=out
  tl.dn=isint(x.dn,0,INT_MAX) and x.dn or nil
  tl.w=tl.dn~=nil and isint(x.w,1,9007199254740992) and x.w or nil
  return tl
end

function M.saved(tl) return {v=M.SCHEMA,b=tl.b,dn=tl.dn,w=tl.dn~=nil and tl.w or nil} end

-- a13-149 (audit A5): the wall clock went back by 2 buckets or more -> the rows left in the future come back (see py rebase)
function M.rebase(b,idx)
  local d=#b>0 and b[#b][1]-idx or 0
  if d<2 then return 0 end
  local n=1
  while b[n][1]<=idx do n=n+1 end
  if n>1 and b[n][1]-d<=b[n-1][1] then n=1 end
  for i=n,#b do b[i][1]=b[i][1]-d end
  return d
end

-- a12-113 (review A MED-1): a loss only after smp.need (fails_needed; absent = 1) not-ok ticks in a row; skip = no verdict (see py)
function M.tick(tl,mono,wall,smp)
  if type(mono)~='number' then return false end
  local m=math.floor(mono)
  local last=tl.last
  tl.last=m
  if smp==nil then
    tl.f=0;tl.pd=0
    if tl.dn~=nil then tl.dn=nil;return true end
    return false
  end
  local dt=0
  if type(last)=='number' and m-last>0 and m-last<=M.MAX_DT then dt=m-last end
  local changed=false
  if type(last)=='number' and m-last>M.MAX_DT then  -- a13-149 (audit A6): a gap ends the loss before it (see py)
    tl.f=0;tl.pd=0
    changed=tl.dn~=nil
    tl.dn=nil
  end
  if type(wall)~='number' or wall<=0 then return changed end
  local idx=math.floor(wall/M.BUCKET)
  local b=tl.b
  if last==nil and tl.dn~=nil and not (wall-(tl.w or 0)>=0 and wall-(tl.w or 0)<=M.MAX_DT+M.RAM_EVERY) then tl.dn=nil;changed=true end  -- audit A6, Codex r5 #14 (see py)
  tl.w=math.floor(wall)
  if M.rebase(b,idx)~=0 then changed=true end
  if #b==0 or b[#b][1]<idx then
    b[#b+1]={idx,0,0,0,{}}
    while #b>0 and b[1][1]<=idx-M.KEEP do table.remove(b,1) end
    changed=true
  end
  local bk=b[#b]
  local need=isint(smp.need,1,10) and smp.need or 1
  local f,pd=tl.f or 0,tl.pd or 0
  if smp.skip==true then
    if tl.dn==nil then
      tl.pd=math.min(2*M.BUCKET,pd+dt)  -- decided by the next judged tick
      return changed
    end
    -- a confirmed loss goes on (its carrier is being replaced): the loss seconds below
  elseif smp.ok==true then
    dt=dt+pd
    tl.f=0;tl.pd=0
    if dt>0 then
      local k=keyok(smp.key) and smp.key or '?|?|0|0'
      bk[5][k]=math.min(2*M.BUCKET,(bk[5][k] or 0)+dt)
      changed=true
    end
    if tl.dn~=nil then tl.dn=nil;changed=true end
    return changed
  elseif tl.dn==nil then
    f=f+1
    if f<need then  -- not a loss yet: one probe more must fail in a row
      tl.f=f;tl.pd=math.min(2*M.BUCKET,pd+dt)
      return changed
    end
    tl.f=0;tl.pd=0
    tl.dn=0
    dt=dt+pd
    changed=true
  end
  if dt>0 then
    if tl.dn==0 then bk[3]=math.min(2*M.BUCKET,bk[3]+1) end
    tl.dn=tl.dn+dt
    bk[2]=math.min(2*M.BUCKET,bk[2]+dt)
    bk[4]=math.max(bk[4],tl.dn)
    changed=true
  end
  return changed
end

function M.view(tl,wall)
  local now=nil
  if type(wall)=='number' and wall>0 then now=math.floor(wall/M.BUCKET) end
  local b={}
  for _,r in ipairs(tl.b) do if now==nil or (r[1]>now-M.KEEP and r[1]<=now) then b[#b+1]=r end end
  return {v=M.SCHEMA,bucket=M.BUCKET,now=now,b=b,dn=tl.dn}
end

function M.sample(model,view,st,prov_of)
  local pair=nil
  for _,c in ipairs(type(model.channels)=='table' and model.channels or {}) do
    if type(c)=='table' and c.role=='pair' and c.active then pair=c;break end
  end
  if pair==nil then return nil end
  local ch=(view.channels or {})[pair.id] or {}
  local tid=ch.carrier or pair.active
  local proto=((view.tunnels or {})[tid] or {}).proto
  local okp,prov=pcall(prov_of,model,tid)
  if not okp then prov=nil end
  local smp={key=M.key(prov,proto,view.bridge~=nil,pair.on=='reserve'),ok=ch.ok==true and view.wan~='down'}
  if ch.skip==true and view.wan~='down' then smp.skip=true end  -- a12-113: no verdict in this tick (see py)
  return smp
end

-- the daemon side (see py)
local function read(app)
  local E=require('ov_exec')
  local x=E.read_json(app:r(M.FILE))
  if type(x)=='table' then return M.clean(x) end
  local tl=M.clean(E.read_json(app:p(M.FILE)))
  tl.dn=nil  -- a12-113 (review A LOW-1): the hourly flash copy (a reboot) never resurrects an ongoing loss
  return tl
end

function M.observe(app,model,view,st,now)
  local E=require('ov_exec')
  local PV=require('ov_prov')
  local tl=app._tline
  if tl==nil then
    tl=read(app);app._tline=tl
    app._tline_ram=now;app._tline_fl=now
  end
  local w=nil
  if app:clock_synced() then w=app.ctx:wall() end
  local n0=#tl.b>0 and tl.b[#tl.b][1] or 0
  local smp=M.sample(model,view,st,PV.provider_of_tunnel)
  if smp~=nil then smp.need=(type(app.settings)=='table') and app.settings.fails_needed or nil end  -- a12-113 (see py)
  if not M.tick(tl,now,w,smp) then return end
  local n1=#tl.b>0 and tl.b[#tl.b][1] or 0
  if n1~=n0 or not (now-app._tline_ram>=0 and now-app._tline_ram<M.RAM_EVERY) then
    app._tline_ram=now
    E.write_json(app:r(M.FILE),M.saved(tl),false)
  end
  if not (now-app._tline_fl>=0 and now-app._tline_fl<M.FLASH_EVERY) then
    app._tline_fl=now
    E.write_json(app:p(M.FILE),M.saved(tl),true)
  end
end

function M.status(app,st)
  -- a13-137 O12: the daemon's own timeline (memory, this tick), never the RAM copy of at most every RAM_EVERY s (see py)
  local ok,v=pcall(function() return M.view(type(app._tline)=='table' and app._tline or read(app),app.ctx:wall()) end)
  st.timeline=ok and v or nil
end

return M
