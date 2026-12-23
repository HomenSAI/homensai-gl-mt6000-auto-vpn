-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module, a12-103 flash: the TRANSITION JOURNAL ON FLASH (pure). Python twin: py/ov_tlog.py (the reference: read its header -
-- the file <conf>/trans-log.json, two writes per transition, the boot actions, the wear cap). Shared cases: tests/test_ov_flash103.py +
-- tests/ov_driver_flash103.lua.
--   M.new() M.clean(x) M.begin(lg,key,kind,boot,up,wall,ids) M.finish(lg,key,code,up,wall,ids,boot) M.drop(lg,key)
--   M.stale(lg,boot,kinds) M.switch(lg,before,after,recs,boot,up,wall,code,may_begin)
--   M.interrupted(lg,boot,action,code) M.capped(writes,now,kind) M.view(lg,boot,n) M.merge(rows,lg,boot)
local M={}
M.FILE='trans-log.json'
M.VERSION=1
M.KEEP=50
M.SHOW=10
M.KINDS={'enable','return-gl','hold','switch','server'}
M.MODE_KINDS={'enable','return-gl','hold'}
M.ACTIONS={'return-gl','continue','none','unknown','later'}
M.HOUR_CAP=40
local IDS={'ch','f','fs','fp','t','ts','tp','tk','why'}
local INT_MAX=2147483647
local floor=math.floor
local function set(t) local o={};for _,k in ipairs(t) do o[k]=true end;return o end
local KINDSET,MODESET,ACTSET=set(M.KINDS),set(M.MODE_KINDS),set(M.ACTIONS)
local function keys(t) local o={};for k in pairs(t or {}) do if type(k)=='string' then o[#o+1]=k end end;table.sort(o);return o end
local function copy(t) local o={};for k,v in pairs(t) do o[k]=v end;return o end

local function id(v)
  if type(v)~='string' or v=='' then return nil end
  return string.sub((string.gsub(v,'[^%w_.:%-]','_')),1,32)
end
local function n(v) if type(v)=='number' and v==floor(v) and v>=0 and v<=INT_MAX then return v end;return nil end
local function num(v) return type(v)=='number' end
local function boot(v) if type(v)=='string' and v~='' then return string.sub(v,1,64) end;return nil end
local function code(v) if type(v)=='string' and #v<=16 and string.sub(v,1,8)=='VPN-OWN-' then return v end;return nil end

function M.new() return {v=M.VERSION,open={},done={}} end

local function rec(x,done)
  if type(x)~='table' or not KINDSET[x.k] or boot(x.b)==nil or n(x.u)==nil then return nil end
  local r={k=x.k,b=boot(x.b),u=x.u}
  for _,key in ipairs({'ut','w','ds'}) do if n(x[key])~=nil then r[key]=x[key] end end
  for _,key in ipairs(IDS) do local v=id(x[key]);if v~=nil then r[key]=v end end
  if done then
    local v=id(x.key);if v~=nil then r.key=v end
    if code(x.r)==nil then return nil end
    r.r=x.r
    if x.i==1 then r.i=1 end
    if ACTSET[x.a] then r.a=x.a end
  end
  return r
end

function M.clean(x)
  local lg=M.new()
  if type(x)~='table' or x.v~=M.VERSION then return lg end
  local op=type(x.open)=='table' and x.open or {}
  for _,key in ipairs(keys(op)) do
    local k,r=id(key),rec(op[key],false)
    if k~=nil and r~=nil then lg.open[k]=r end
  end
  local dn=type(x.done)=='table' and x.done or {}
  local all={}
  for _,z in ipairs(dn) do local r=rec(z,true);if r~=nil then all[#all+1]=r end end
  for i=math.max(1,#all-M.KEEP+1),#all do lg.done[#lg.done+1]=all[i] end
  return lg
end

local function put_ids(r,ids)
  for _,key in ipairs(IDS) do local v=id((ids or {})[key]);if v~=nil then r[key]=v end end
end
local function wallv(w) if num(w) and w>0 and w<=INT_MAX then return floor(w) end;return nil end

function M.begin(lg,key,kind,b,up,wall,ids)
  local k=id(key)
  if k==nil or not KINDSET[kind] or boot(b)==nil or not num(up) or up<0 then return false end
  local cur=lg.open[k]
  if cur~=nil and cur.b==boot(b) and MODESET[kind] then return false end  -- a mode transition started again keeps its first start
  local r={k=kind,b=boot(b),u=math.min(floor(up),INT_MAX),ut=math.min(floor(up*10),INT_MAX)}
  local w=wallv(wall)
  if w~=nil then r.w=w end
  put_ids(r,ids)
  lg.open[k]=r
  return true
end

local function move(lg,key,r)
  local d=lg.done
  d[#d+1]=r
  while #d>M.KEEP do table.remove(d,1) end
  lg.open[key]=nil
end

function M.finish(lg,key,c,up,wall,ids,b)
  local k=id(key)
  local cur=k~=nil and lg.open[k] or nil
  if cur==nil or code(c)==nil or (b~=nil and cur.b~=boot(b)) then return nil end
  local r=copy(cur);r.key=k;r.r=c
  if num(up) and up>=0 and cur.ut~=nil then r.ds=math.min(math.max(0,floor(up*10)-cur.ut),INT_MAX) end
  put_ids(r,ids)
  move(lg,k,r)
  return r
end

function M.drop(lg,key)
  local k=id(key)
  if k==nil or lg.open[k]==nil then return false end
  lg.open[k]=nil
  return true
end

function M.interrupted(lg,b,action,c)
  local bb=boot(b)
  local out={}
  for _,k in ipairs(keys(lg.open)) do
    local cur=lg.open[k]
    if bb~=nil and cur.b~=bb then
      local r=copy(cur);r.key=k;r.r=c;r.i=1
      if ACTSET[action] then r.a=action end
      out[#out+1]=r
    end
  end
  for _,r in ipairs(out) do move(lg,r.key,r) end
  return out
end

function M.stale(lg,b,kinds)
  local ks=set(kinds or {'switch'})
  local bb=boot(b)
  local out={}
  for _,k in ipairs(keys(lg.open)) do if lg.open[k].b==bb and ks[lg.open[k].k] then out[#out+1]=k end end
  for _,k in ipairs(out) do lg.open[k]=nil end
  return out
end

function M.switch(lg,before,after,recs,b,up,wall,c,may_begin)
  if may_begin==nil then may_begin=true end
  local changed=false
  local ended={}
  for _,rec in ipairs(recs or {}) do
    local ch=type(rec)=='table' and rec.channel or nil
    if type(ch)=='string' then
      ended[ch]=true
      local r=M.finish(lg,'sw:'..ch,c,up,wall,{t=rec.to,ts=rec.to_server,tp=rec.to_proto,tk=rec.kind},b)
      changed=changed or r~=nil
    end
  end
  before=type(before)=='table' and before or {}
  after=type(after)=='table' and after or {}
  for _,ch in ipairs(keys(after)) do
    local o,bf=after[ch],before[ch]
    if type(o)=='table' and num(o.t0) and (bf==nil or bf.t0~=o.t0 or ended[ch]) then
      local w=wallv(wall)
      if w~=nil and num(up) and up>=o.t0 then w=wallv(w-floor(up-o.t0)) end
      if may_begin and M.begin(lg,'sw:'..ch,'switch',b,o.t0,w,{ch=ch,f=o.from,fs=o.fs,fp=o.fp}) then changed=true end
    end
  end
  for _,ch in ipairs(keys(before)) do
    if after[ch]==nil and not ended[ch] and M.drop(lg,'sw:'..ch) then changed=true end
  end
  return changed
end

function M.is_mode(kind) return MODESET[kind]==true end

function M.capped(writes,now,kind)
  if MODESET[kind] then return false end
  local c=0
  for _,t in ipairs(writes or {}) do if num(t) and now-t>=0 and now-t<3600 then c=c+1 end end
  return c>=M.HOUR_CAP
end

function M.view(lg,b,cnt)
  cnt=cnt or M.SHOW
  local bb=boot(b)
  local op={}
  for _,k in ipairs(keys(lg.open)) do
    local r=copy(lg.open[k]);r.key=k
    if bb~=nil and r.b~=bb then r.cut=1 end
    op[#op+1]=r
  end
  local dn={}
  if cnt>0 then for i=#lg.done,math.max(1,#lg.done-cnt+1),-1 do dn[#dn+1]=lg.done[i] end end
  local ni=0
  for _,r in ipairs(lg.done) do if r.i==1 then ni=ni+1 end end
  return {open=op,done=dn,interrupted=ni}
end

function M.merge(rows,lg,b,since)
  if type(rows)~='table' then return rows end
  if next(lg.open)~=nil or #lg.done>0 then rows.flash=M.view(lg,b) end  -- nothing journaled yet: the status stays as before (see py)
  local cut={}
  for _,r in ipairs(lg.done) do
    if r.i==1 and r.k=='switch' and (type(since)~='number' or (type(r.w)=='number' and r.w>=since)) then cut[#cut+1]=r end  -- a13-125 (see py)
  end
  if #cut==0 then return rows end
  local rec0=type(rows.recent)=='table' and rows.recent or {}
  local both={}
  for _,x in ipairs(rec0) do both[#both+1]=x end
  local nrec=#both
  for _,r in ipairs(cut) do
    local x={k='power-cut',ds=0}
    for _,key in ipairs({'ch','f','fs','fp','w','a'}) do if r[key]~=nil then x[key]=r[key] end end
    both[#both+1]=x
  end
  local idx={}
  for i=1,#both do idx[i]=i end
  table.sort(idx,function(a,c)
    local wa,wc=both[a].w or 0,both[c].w or 0
    if wa~=wc then return wa>wc end
    return a<c
  end)
  local show=nrec>10 and nrec or 10
  local out={}
  for i=1,math.min(show,#idx) do out[i]=both[idx[i]] end
  rows.recent=out
  local kinds=type(rows.kinds)=='table' and rows.kinds or {}
  local last=0
  for _,r in ipairs(cut) do if (r.w or 0)>last then last=r.w end end
  local line={kind='power-cut',n=#cut}  -- a13-149 (Codex r6 #20, see py)
  if last>0 then line.last_wall=last end
  kinds[#kinds+1]=line
  rows.kinds=kinds
  rows.total=(rows.total or 0)+#cut
  return rows
end

return M
