-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module, a12-112 loss (owner 02.12 15:10): the background loss probe of the servers' endpoints through the WAN and the facts the
-- walk ranks with. Pure functions only. Python twin: py/ov_loss.py (the reference: read its header - why <= 7 hosts at once, the round,
-- the result file <ram>/loss.json, st['loss'] for the walk). Cases: tests/test_ov_loss112.py.
--   M.targets M.batches M.argv M.parse M.merge M.table M.fresh M.rank_facts M.busy M.due M.ended M.summary M.view_row
local I=require('ov_import')
local OP=require('ov_ovprof')
local M={}
M.BATCH=7
M.COUNT=20  -- a12-113 (review B MED-1): one lost packet = 5 % (see py)
M.WAIT_S=2
M.DEADLINE_S=24
M.TIMEOUT_S=30
M.FIRST_S=60
M.STALE_S=2700
M.MAX_TARGETS=96  -- a13-122: every server is measured, the switched-off ones last (see py)
M.RUN_MAX=600
M.LOSS_S_PER_PCT=0.05
M.RTT_NONE=1e9
M.SETTINGS={loss_every=300,loss_bad=20}  -- a13-122: every 5 minutes (see py)
M.BOUNDS={loss_every={0,86400},loss_bad={1,100}}
M.KEYS={'loss_every','loss_bad'}
M.EVERY_MIN=300  -- a12-113 (review B LOW-3, see py)
M.FILE='loss.json'
M.STOP='loss.stop'
M.SCRIPT=string.format('for h do (ping -q -c %d -W %d -w %d "$h" 2>&1 | sed -n "s/^/$h /p") & done; wait',M.COUNT,M.WAIT_S,M.DEADLINE_S)

local function num(v) return type(v)=='number' and v==v end
-- a12-113 (review 112 B MED-1 / LOW-3, see py): every / stale_s / nodata / bad_twice; rows {loss, rtt, t, prev}
function M.every(v)
  if not num(v) or v<=0 then return 0 end
  return math.max(M.EVERY_MIN,v)
end
function M.stale_s(every)
  if num(every) and every>0 then return math.max(M.STALE_S,3*every) end
  return M.STALE_S
end
function M.nodata(row) return type(row)=='table' and num(row[1]) and num(row[2]) and row[1]>=100 and row[2]<0 end
function M.bad_twice(row,bad)
  return type(row)=='table' and #row==4 and not M.nodata(row) and row[1]>=bad and num(row[4]) and row[4]>=bad
end
function M.token_ok(v) return type(v)=='string' and #v>=1 and #v<=12 and string.find(v,'^%d+$')~=nil end

local function targets_split(model)  -- review A06 (see py)
  local out,seen={},{}
  local m=type(model)=='table' and model or {}
  local function add(h) if I.ipv4(h) and not seen[h] then seen[h]=true;out[#out+1]=h end end
  for _,s in ipairs(m.servers or {}) do
    if type(s)=='table' and OP.on(s) and s.usable==true then add(s.host) end
  end
  for _,e in ipairs(I.ov_entries(m)) do
    for _,s in ipairs(I.ov_hosts(e)) do
      if type(s)=='table' and OP.host_ok(e,s) then add(s.host) end
    end
  end
  local nelig=#out
  -- a13-122: the servers the walk does not take now are measured too, after the others (see py)
  for _,s in ipairs(m.servers or {}) do
    if type(s)=='table' and s['del']~=true then add(s.host) end
  end
  for _,e in ipairs(I.ov_entries(m)) do
    for _,s in ipairs(I.ov_hosts(e)) do
      if type(s)=='table' and s['del']~=true then add(s.host) end
    end
  end
  local elig,rest={},{}
  for i=1,nelig do elig[i]=out[i] end
  for i=nelig+1,#out do rest[#rest+1]=out[i] end
  return elig,rest
end

function M.all_targets(model)
  local e,r=targets_split(model)
  local o={}
  for _,x in ipairs(e) do o[#o+1]=x end
  for _,x in ipairs(r) do o[#o+1]=x end
  return o
end

function M.targets(model,cursor)  -- R3 A06: rotate the entire list (see py)
  local allh=M.all_targets(model)
  if #allh==0 then return {} end
  local c=(type(cursor)=='number' and cursor>=0 and cursor==math.floor(cursor)) and cursor or 0
  local r={}
  local st=c%#allh
  for i=1,math.min(#allh,M.MAX_TARGETS) do r[i]=allh[(st+i-1)%#allh+1] end
  return r
end

function M.advance(model,cursor,attempted)
  local n=#M.all_targets(model)
  local c=(type(cursor)=='number' and cursor>=0 and cursor==math.floor(cursor)) and cursor or 0
  return n>0 and (c+attempted)%n or 0
end

function M.batches(hosts)
  local out={}
  for i=1,#hosts,M.BATCH do
    local b={}
    for j=i,math.min(i+M.BATCH-1,#hosts) do b[#b+1]=hosts[j] end
    out[#out+1]=b
  end
  return out
end

function M.argv(batch)
  if type(batch)~='table' or #batch==0 or #batch>M.BATCH then return nil end
  for _,h in ipairs(batch) do if not I.ipv4(h) then return nil end end
  local a={'sh','-c',M.SCRIPT,'sh'}
  for _,h in ipairs(batch) do a[#a+1]=h end
  return a
end

function M.parse(out,batch)
  local inb={}
  for _,h in ipairs(batch or {}) do inb[h]=true end
  local tx,rtt={},{}
  for ln in string.gmatch(out or '','[^\n]+') do
    ln=string.gsub(ln,'\r$','')
    local h,n,r=string.match(ln,'^(%S+) (%d+) packets transmitted, (%d+) packets received')
    if not h then h,n,r=string.match(ln,'^(%S+) (%d+) packets transmitted, (%d+) received') end
    if h and inb[h] and tonumber(n)>0 then
      n,r=tonumber(n),tonumber(r)
      tx[h]=math.floor(100.0*(n-math.min(r,n))/n+0.5)
    else
      local h2,_mn,avg=string.match(ln,'^(%S+) .-= ([%d%.]+)/([%d%.]+)/')
      local v=avg and tonumber(avg)
      if h2 and inb[h2] and v then rtt[h2]=math.floor(v*10+0.5)/10 end
    end
  end
  local res={}
  for _,h in ipairs(batch or {}) do
    if tx[h]~=nil then res[h]={tx[h],(rtt[h]~=nil and tx[h]<100) and rtt[h] or -1} end
  end
  return res
end

-- a13-149 (audit A7): how old the previous measurement may be to make a pair with a new one (see py pair_s)
function M.pair_s(every,total)
  local n=num(total) and total>0 and total or 0
  return M.stale_s(every)*math.max(1,math.ceil(n/M.MAX_TARGETS))
end

function M.merge(doc,got,now,pair)  -- pair: see py merge
  pair=num(pair) and pair or M.STALE_S
  local d={}
  if type(doc)=='table' then for k,v in pairs(doc) do d[k]=v end end
  local hosts={}
  if type(d.hosts)=='table' then for k,v in pairs(d.hosts) do hosts[k]=v end end
  for h,v in pairs(got or {}) do
    local o=hosts[h]
    local pv=-1
    if type(o)=='table' and #o>=3 and num(o[1]) and num(o[2]) and num(o[3]) and not M.nodata(o) and now-o[3]>=0 and now-o[3]<=pair then pv=o[1] end
    hosts[h]={v[1],v[2],now,pv}
  end
  d.hosts=hosts
  return d
end

function M.table(doc)
  local out={}
  local hosts=type(doc)=='table' and type(doc.hosts)=='table' and doc.hosts or {}
  for h,v in pairs(hosts) do
    if type(h)=='string' and type(v)=='table' and (#v==3 or #v==4) and num(v[1]) and num(v[2]) and num(v[3]) and (#v==3 or num(v[4])) then
      out[h]=#v==4 and v or {v[1],v[2],v[3],-1}
    end
  end
  return out
end

function M.fresh(row,now,stale)
  stale=stale or M.STALE_S
  return type(row)=='table' and (#row==3 or #row==4) and now-row[3]>=0 and now-row[3]<=stale
end

function M.rank_facts(model,tab,now,stale,bad)
  local out={}
  local m=type(model)=='table' and model or {}
  if not num(bad) then bad=M.SETTINGS.loss_bad end
  for _,s in ipairs(m.servers or {}) do
    if type(s)=='table' and type(s.id)=='string' then
      local r=type(s.host)=='string' and tab[s.host] or nil
      if M.fresh(r,now,stale) and not M.nodata(r) then
        out[s.id]={(r[1]<bad or M.bad_twice(r,bad)) and r[1] or math.max(0,bad-1),r[2]}
      end
    end
  end
  -- a12-116: the OpenVPN hosts under 'h:<host>' (shown on the page only, see py)
  for _,e in ipairs(I.ov_entries(m)) do
    for _,s in ipairs(I.ov_hosts(e)) do
      local h=type(s)=='table' and s.host or nil
      local r=type(h)=='string' and tab[h] or nil
      if type(h)=='string' and out['h:'..h]==nil and M.fresh(r,now,stale) and not M.nodata(r) then out['h:'..h]={r[1],r[2]} end
    end
  end
  return out
end

function M.busy(st,connecting)
  local s=type(st)=='table' and st or {}
  if connecting==true then return true end
  for _,k in ipairs({'pending','walk_ep'}) do
    if type(s[k])=='table' and next(s[k])~=nil then return true end
  end
  if type(s.bridge)=='table' and s.bridge.from~=nil then return true end
  for _,v in pairs(type(s.fails)=='table' and s.fails or {}) do if num(v) and v>0 then return true end end
  return false
end

function M.due(mem,now,every,is_busy,wan)
  if not num(every) or every<=0 or is_busy or wan==false or mem.run~=nil then return false end
  if num(mem.last) then return now-mem.last>=every or now<mem.last end
  return num(mem.start) and now-mem.start>=M.FIRST_S
end

function M.ended(doc,token,t0,now)
  if type(doc)=='table' and doc.run==token and num(doc['end']) then
    return doc.stopped==true and 'stopped' or 'done'
  end
  if now-t0>=M.RUN_MAX or now<t0 then return 'lost' end
  return nil
end

function M.summary(doc,token,bad)
  local rows={}
  if type(doc)=='table' and doc.run==token and num(doc.t0) then
    for _,v in pairs(M.table(doc)) do if v[3]>=doc.t0 then rows[#rows+1]=v end end
  end
  local nb,worst,best=0,nil,nil
  for _,v in ipairs(rows) do
    if v[1]>=bad and not M.nodata(v) then nb=nb+1 end
    if worst==nil or v[1]>worst then worst=v[1] end
    if v[2]>=0 and (best==nil or v[2]<best) then best=v[2] end
  end
  return {n=#rows,bad=nb,worst=worst,best_ms=best and math.floor(best+0.5) or nil}
end

function M.view_row(tab,host,now,bad,stale)
  local r=type(host)=='string' and tab[host] or nil
  if type(r)~='table' or (#r~=3 and #r~=4) or now<r[3] then return {} end
  if #r==3 then r={r[1],r[2],r[3],-1} end
  return {loss_pct=r[1],loss_rtt_ms=r[2]>=0 and r[2] or nil,loss_ago=math.floor(now-r[3]+0.5),
    loss_old=not M.fresh(r,now,stale),loss_bad=M.bad_twice(r,bad),loss_none=M.nodata(r)}
end

return M
