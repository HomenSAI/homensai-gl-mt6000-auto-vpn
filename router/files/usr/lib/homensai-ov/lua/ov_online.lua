-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module a13-137 stage 5 «ИНТЕРНЕТ ВСЕГДА» (owner 13.12.2026): the READINESS MAP. Pure functions only. Python twin: py/ov_online.py
-- (the reference: read its header - the cadence settings, the entry, yes / unsure / no, DEAD_N, the stamp the controller reads).
-- Shared cases: tests/test_ov_online137.py.
--   M.cfg M.new M.entry M.due M.started M.light_site M.note M.fresh M.dead M.stamp M.wan_down M.prune M.sweep_key M.sweep_pick M.view
local Judge=require('ov_judge')
local M={}
M.SETTINGS={online_carrier=5,online_reserve=15,online_sweep=30,online_fresh=120,online_strict=0}
M.FRESH_MAX=120  -- a13-137 F7: the owner's limit of a «yes» for a move (see py)
M.BOUNDS={online_carrier={2,300},online_reserve={5,900},online_sweep={10,3600},online_fresh={30,M.FRESH_MAX},online_strict={0,1}}
M.KEYS={'online_carrier','online_reserve','online_sweep','online_fresh','online_strict'}
M.UCI={online_carrier='online_carrier_s',online_reserve='online_reserve_s',online_sweep='online_sweep_s',online_fresh='online_fresh_s',
  online_strict='online_strict'}  -- the product UCI option of each key (see py)
M.SWEEP_ACTIVE=false  -- owner 13.12: the sweep is not wired in -137 (see py)
M.DEAD_N=2
M.ROW_SHARE=8  -- a13-150 (see py)
M.PAGE_SHARE=4  -- a13-153 (see py)
M.ROW_KEEP=40  -- a13-153 (see py)
M.NOYES_FRESH=20  -- a13-145 (Codex 145 M2, see py)
M.JOBS=4
M.JOB_MAX=Judge.WEB_TMO+12
M.READ_MAX=60  -- a13-151 (see py usable)
M.STATES={'unchecked','yes','unsure','no'}

local function num(v) return type(v)=='number' and v==v end
local function r1(x) return math.floor(x*10+0.5)/10 end

function M.cfg(settings)
  local s=type(settings)=='table' and settings or {}
  local out={}
  for _,k in ipairs(M.KEYS) do
    local v=s[k]
    local b=M.BOUNDS[k]
    if num(v) and math.floor(v)==v and v>=b[1] and v<=b[2] then out[k]=math.floor(v) else out[k]=M.SETTINGS[k] end
  end
  return out
end

function M.new() return {items={},sweep={cursor=0,at=nil},light={}} end

local function mm(m)
  if type(m)~='table' then m=M.new() end
  if type(m.items)~='table' then m.items={} end
  if type(m.sweep)~='table' then m.sweep={cursor=0} end
  if type(m.light)~='table' then m.light={} end
  return m
end

function M.entry(m,key,tid,sid,idn)
  local items=mm(m).items
  local e=items[key]
  if type(e)~='table' or e.idn~=idn then
    e={tunnel=tid,server=sid,idn=idn,state='unchecked',why='no-check',kind=nil,at=nil,ok=nil,asked=nil,net=nil,fails=0,full=true,
       urgent=false,tried=nil}
    items[key]=e
  end
  return e
end

local function get(m,key,idn)
  local e=mm(m).items[key]
  if type(e)=='table' and e.idn==idn then return e end
  return nil
end

function M.due(m,key,idn,role,now,c)  -- 'full' | 'light' | nil (see py)
  local e=get(m,key,idn)
  if e==nil or e.tried==nil then return 'full' end
  if role~='carrier' and e.role=='carrier' then e.role=role end  -- a13-137 R5/R6: no carrier any more, before the urgent return (see py)
  if e.urgent then return 'full' end
  if role=='carrier' and e.role~='carrier' then return 'full' end  -- a13-137 R4-4: a new carrier = at once (see py)
  local every=role=='carrier' and c.online_carrier or c.online_reserve
  local t=e.tried
  if now-t>=every or now<t then
    if e.full then return 'full' end
    return 'light'
  end
  return nil
end

function M.started(m,key,tid,sid,idn,now,role)
  local e=M.entry(m,key,tid,sid,idn)
  e.tried=now
  e.urgent=false
  e.role=role  -- a13-137 R4-4 (see py)
  return e
end

function M.light_site(m,key)
  local lt=mm(m).light
  local i=num(lt[key]) and lt[key] or 0
  i=math.floor(i)%#Judge.SITES
  lt[key]=(i+1)%#Judge.SITES
  return i
end

function M.note(m,key,tid,sid,idn,kind,sites,rx10,at,proven)  -- (see py)
  local e=M.entry(m,key,tid,sid,idn)
  if type(sites)~='table' or not num(sites.asked) or not num(sites.ok) or not num(at) then return e.state end
  if num(e.at) and at<e.at then return e.state end
  e.at=at;e.kind=kind;e.ok=math.floor(sites.ok);e.asked=math.floor(sites.asked)
  if num(sites.net) then e.net=math.floor(sites.net) else e.net=nil end
  e.anet=num(sites.addr) and sites.addr>=Judge.ADDR_MIN and sites.addr_net==sites.addr  -- a13-154 (see py)
  if kind=='light' then
    if sites.ok>=1 then
      e.state='yes';e.why='site';e.fails=0;e.full=false;e.urgent=false
    else
      e.state='unsure';e.why='light-miss';e.full=true;e.urgent=true;e.fails=0;e.rxlive=false  -- a13-137 R2-8 (see py)
    end
    return M._nos(e,at,sites.dns)
  end
  local j=Judge.judge({ping=false,rx10=rx10,sites=sites})
  if j.verdict=='alive' and j.kind=='active' then
    e.state='yes';e.why='sites';e.fails=0;e.full=false;e.urgent=false;e.rxlive=false
  elseif proven then e.state='yes';e.why='address';e.fails=0;e.full=true;e.urgent=false;e.rxlive=false  -- a13-150 F16 (see py)
  elseif M.none_opened(sites) and num(sites.addr_ok) and sites.addr_ok>=Judge.ADDR_MIN then  -- a13-152: only port 80 is closed (see py)
    local n=(tonumber(e.addrs) or 0)+1
    if n>=2 then e.state='yes';e.why='address';e.fails=0;e.full=true;e.urgent=false;e.rxlive=false
    elseif e.state~='no' then e.state='unsure';e.why='address';e.full=true;e.urgent=true end
    e.addrs=n
    return M._nos(e,at,sites.dns,sites.addr,sites.addr_ok)
  elseif M.none_opened(sites) then  -- a13-137 F2: no site opened = an active failure whatever the RX (see py)
    local live=num(rx10) and rx10>=Judge.TRAFFIC_MIN
    e.state='no';e.fails=(tonumber(e.fails) or 0)+1;e.full=true;e.urgent=false;e.rxlive=live and true or false;e.no_at=at
    if j.verdict=='dead' then e.why='sites' elseif live then e.why='sites-traffic' else e.why='sites-none' end
  else  -- a13-137 F8: an inconclusive check breaks the row (see py)
    e.state='unsure';e.why=j.why;e.full=true;e.urgent=false;e.fails=0;e.rxlive=false
  end
  e.addrs=nil
  return M._nos(e,at,sites.dns,sites.addr,sites.addr_ok)
end

function M._nos(e,at,dns,addr,addr_ok)  -- a13-145; a13-150: the share of the opened sites of the row (see py)
  if e.state=='yes' then e.nos=nil;e.row=nil;return e.state end
  local ok=num(e.ok) and e.ok or 0
  local tried=math.max(ok,(num(e.asked) and e.asked or 0)-(num(dns) and math.floor(dns) or 0))
  local row={}  -- a13-153: the longest run of the last checks that satisfies the shares (see py)
  if num(e.nos) and type(e.row)=='table' then
    for _,x in ipairs(e.row) do if type(x)=='table' and #x==6 then row[#row+1]=x end end
    while #row>M.ROW_KEEP-1 do table.remove(row,1) end
  end
  row[#row+1]={at,ok,tried,num(addr) and math.floor(addr) or 0,num(addr_ok) and math.floor(addr_ok) or 0,math.max(tried,num(e.asked) and math.floor(e.asked) or 0)}
  e.nos=at
  local o,t,w,a,r,q=0,0,0,0,0,0
  for i=#row,1,-1 do
    local x=row[i]
    o,t,w,a,r,q=o+x[2],t+x[3],w+(x[2]>=1 and 1 or 0),a+x[4],r+x[5],q+x[6]
    if o==0 or (o*M.ROW_SHARE<=t and w*3<=#row-i+2) or (a>0 and r*M.ROW_SHARE<=a and o*M.PAGE_SHARE<=q) then e.nos=x[1] end
  end
  e.row=row
  return e.state
end

function M.noyes(m,key,idn,now)  -- a13-145 (see py)
  local e=get(m,key,idn)
  if e==nil or e.state=='yes' or not num(e.nos) or now<e.nos then return nil end
  return r1(now-e.nos)
end

function M.usable(age,sites,only,proven,dark)  -- a13-151 (see py)
  if not (age>=0 and age<=M.READ_MAX) or type(sites)~='table' then return false end
  return age<=M.JOB_MAX or (dark==nil or dark==true) and (proven==true or (num(sites.ok) and sites.ok>=(only==nil and Judge.SITE_QUORUM or 1)))
end

function M.none_opened(sites)  -- (see py)
  if type(sites)~='table' or sites.asked~=#Judge.SITES or sites.ok~=0 then return false end
  local dns=num(sites.dns) and sites.dns or 0
  return sites.asked-dns>=Judge.SITE_QUORUM
end

function M.fresh(m,key,idn,now,c)
  local e=get(m,key,idn)
  if e==nil or e.state~='yes' or not num(e.at) then return nil end
  local age=now-e.at
  if age>=0 and age<=c.online_fresh then return age end
  return nil
end

function M.dead(m,key,idn)  -- (see py: DEAD_N, + 1 when the last failure saw data arriving)
  local e=get(m,key,idn)
  if e==nil then return false end
  local need=M.DEAD_N+(e.rxlive==true and 1 or 0)
  return e.state=='no' and (tonumber(e.fails) or 0)>=need
end

function M._recent(m,key,idn,now,c)  -- a13-149 (Codex r5 #13): a «no» counts only while the checks go on (see py)
  local e=get(m,key,idn)
  if e==nil then return false end
  local at=num(e.no_at) and e.no_at or e.at  -- a13-153: dated by the last check that FAILED (see py)
  return num(at) and now-at<=math.max(c.online_fresh,2*c.online_reserve)
end

function M.stamp(probes,m,idns,now,c)  -- (see py)
  local out={}
  for tid,p in pairs(probes or {}) do
    if type(p)~='table' or p.held==true then out[tid]=p else  -- a held OpenVPN member: no device, its switch is a login (see py)
      local q={}
      for k,v in pairs(p) do q[k]=v end
      local idn=(idns or {})[tid]
      local age=nil
      if idn~=nil then age=M.fresh(m,tid,idn,now,c) end
      if age~=nil then q.ready=r1(age) else q.ready=false end
      local ny=nil
      if idn~=nil then ny=M.noyes(m,tid,idn,now) end
      local le=ny~=nil and get(m,tid,idn) or nil
      local lost=le~=nil and num(le.net) and le.net>=1  -- a13-154: + both addresses silent while names were found now and then in this row (see py)
      if le~=nil and not lost and le.anet==true then for _,x in ipairs(le.row or {}) do if x[3]>0 then lost=true end end end
      if le==nil or not lost or not num(le.at) or now-le.at<0 or now-le.at>M.NOYES_FRESH then ny=nil end  -- the last check failed on the NETWORK (see py)
      q.noyes=ny  -- a13-145: s without a site «yes» (see py)
      local dd=idn~=nil and M.dead(m,tid,idn) and M._recent(m,tid,idn,now,c)
      if dd then q.dead=true end  -- a13-137 (Nano X1): the map's confirmed death (see py)
      if dd and q.ok==true then
        q.ok=false;q.judged='dead-active';q.passive=nil;q.nocap=nil;q.web_age=nil
      end
      out[tid]=q
    end
  end
  return out
end

function M.wan_down(m)
  mm(m).items={}
  return m
end

function M.prune(m,keys)
  local items=mm(m).items
  local keep={}
  for _,k in ipairs(keys or {}) do keep[k]=true end
  for k in pairs(items) do if not keep[k] then items[k]=nil end end
  for k in pairs(m.light) do if not keep[k] then m.light[k]=nil end end
  return m
end

function M.sweep_key(sid) return 's:'..tostring(sid) end

function M.sweep_pick(m,cands,now,c)  -- (see py)
  local sw=mm(m).sweep
  if type(cands)~='table' or #cands==0 then return nil end
  if num(sw.at) and now-sw.at>=0 and now-sw.at<c.online_sweep then return nil end
  local i=0
  if num(sw.cursor) then i=math.floor(sw.cursor)%#cands end
  sw.cursor=(i+1)%#cands
  sw.at=now
  return cands[i+1]
end

function M.view(m,now,c)  -- (see py)
  local items=mm(m).items
  local keys={}
  for k in pairs(items) do keys[#keys+1]=k end
  table.sort(keys)
  local rows={}
  for _,k in ipairs(keys) do
    local e=items[k]
    local age=nil
    if num(e.at) then age=now-e.at end
    rows[#rows+1]={key=k,tunnel=e.tunnel,server=e.server,idn=e.idn,state=e.state,why=e.why,kind=e.kind,at=e.at,age=age and r1(age) or nil,
                   ok=e.ok,asked=e.asked,fresh=e.state=='yes' and age~=nil and age>=0 and age<=c.online_fresh}
  end
  return {carrier_s=c.online_carrier,reserve_s=c.online_reserve,sweep_s=c.online_sweep,fresh_s=c.online_fresh,strict=c.online_strict,
    sweep_active=M.SWEEP_ACTIVE,items=rows}
end

return M
