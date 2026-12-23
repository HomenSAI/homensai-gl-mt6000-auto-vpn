-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module: decisions on the model (pure). Python twin: py/ov_model.py (the reference; read its header).
--   M.select_server(model,tunnel_id,facts) -> {code,tunnel,from,to,identity_change}
--   M.apply_server(model,tunnel_id,server_id) -> new model      M.switch_member(model,channel_id,tunnel_id) -> model, code
--   M.desired(model,only) -> {links,peers,routes,rules,owned,lanes}
-- Times are monotonic seconds (CLOCK_BOOTTIME), never the wall clock.
local codes=require('ov_codes')
local I=require('ov_import')
local Lanes=require('ov_lanes')
local H=require('ov_health')
local P=require('ov_ovprof')
local M={}

local function C(key) return codes.code(key) end

local function by_id(items,i)
  for _,x in ipairs(items or {}) do if x.id==i then return x end end
  return nil
end

local function deepcopy(v)
  if type(v)~='table' then return v end
  local out={}
  for k,x in pairs(v) do out[k]=deepcopy(x) end
  return out
end
M.deepcopy=deepcopy

local function contains(list,v)
  for _,x in ipairs(list or {}) do if x==v then return true end end
  return false
end

-- a12-81: the owner's order, pin and switches; LANE_OFF = where an off lane's traffic goes (see py/ov_model)
M.LANE_OFF='pair'
function M.order_of(model,proto)
  local o=I.own_of(model).order
  local x=type(o)=='table' and o[proto] or nil
  return type(x)=='table' and x or {}
end
function M.order_mode(model,proto,default)
  local m=M.order_of(model,proto).mode
  if m=='fastest' or m=='list' then return m end
  return default
end
function M.pin_of(model,proto)
  local p=M.order_of(model,proto).pin
  return type(p)=='string' and p or nil
end
function M.member_live(model,c,tid)
  if I.own_of(model).edits~=true then return true end  -- a copy the owner never edited: every member as it is
  local t=by_id(model.tunnels,tid)
  if t~=nil then
    for _,i in ipairs(t.servers or {}) do if P.on(by_id(model.servers,i)) then return true end end
    if c.role=='lane' then for _,i in ipairs(t.other or {}) do if P.on(by_id(model.servers,i)) then return true end end end
    return false
  end
  local e
  for _,x in ipairs(I.ov_entries(model)) do if e==nil and x.id==tid then e=x end end
  if e==nil then return true end
  for _,s in ipairs(e.servers or {}) do if P.host_ok(e,s) then return true end end
  return false
end
function M.lane_on(c) return not (c.role=='lane' and c.enabled==false) end
function M.effective(model)
  local chans,changed={},false
  for _,c in ipairs(model.channels or {}) do
    local drop=false
    if not M.lane_on(c) then
      changed=true;drop=true
      if M.LANE_OFF~='pair' then  -- 'block': its rule and marks stay, its table keeps only the blackhole
        local b={}
        for k,v in pairs(c) do b[k]=v end
        b.members={};b.active=''
        chans[#chans+1]=b
      end
    end
    if not drop then
      local live={}
      for _,m in ipairs(c.members or {}) do if m==c.active or M.member_live(model,c,m) then live[#live+1]=m end end
      if #live~=#(c.members or {}) then
        changed=true
        local c2={}
        for k,v in pairs(c) do c2[k]=v end
        c2.members=live
        c=c2
      end
      chans[#chans+1]=c
    end
  end
  if not changed then return model end
  local out={}
  for k,v in pairs(model) do out[k]=v end
  out.channels=chans
  return out
end
function M.lane_fallback(c) return type(c.fallback)=='table' and c.fallback or {} end
-- a12-82 (owner 26.11 «Держать страну»): see py/ov_model hold_of / leave_order / hold_view
M.HOLD_AFTER=30
M.HOLD_AFTER_MAX=1440
M.NO_COUNTRY='--'
local function cc_ok(v) return type(v)=='string' and string.find(v,'^[a-z][a-z]$')~=nil end
function M.hold_of(c)
  local h=type(c)=='table' and c.hold or nil
  if type(h)~='table' or h.on~=true or not cc_ok(h.country) then return nil end
  local a=h.after
  if not (type(a)=='number' and a==math.floor(a) and a>=1 and a<=M.HOLD_AFTER_MAX) then a=M.HOLD_AFTER end
  local to=nil
  if type(h.to)=='table' then to={};for _,x in ipairs(h.to) do if type(x)=='string' then to[#to+1]=x end end end
  return {country=h.country,leave=h.leave==true,after=a,to=to}
end
function M.leave_order(model,c)
  local h=M.hold_of(c)
  if h==nil then return {} end
  local src=h.to or {}
  if c.role=='lane' then
    src={}
    for _,tid in ipairs(c.members or {}) do
      local t=by_id(model.tunnels,tid)
      if t~=nil and type(t.fallback)=='table' and #t.fallback>0 then src=t.fallback;break end
    end
  end
  local out={}
  for _,x in ipairs(src) do if type(x)=='string' and x~=h.country and not contains(out,x) then out[#out+1]=x end end
  return out
end
local function srv_ok(s) return s~=nil and s.usable==true and P.on(s) and I.ipv4(s.host)~=nil end
M._srv_ok=srv_ok
local function index_of(l,v) for i,x in ipairs(l) do if x==v then return i end end;return nil end
-- a12-82 (Nano n82hold X1): the hold that filters each member, as a list {{mid,cid,spec},...} in model order (see py _hold_governs):
-- a member the pair uses follows the pair's hold (none when the pair does not hold); lane-only members = the intersection of their holds
local function hold_governs(chans,specs)
  local pair,pairc={},{}
  for _,c in ipairs(chans) do
    if c.role=='pair' then pairc[c.id]=true;for _,x in ipairs(c.members or {}) do pair[x]=true end end
  end
  local out,at={},{}
  for _,c in ipairs(chans) do
    local sp=specs[c.id]
    if sp~=nil then
      for _,mid in ipairs(c.members or {}) do
        if not (pair[mid] and c.role~='pair') then
          local i=at[mid]
          if i==nil then
            out[#out+1]={mid,c.id,sp};at[mid]=#out
          elseif c.role=='pair' then
            out[i]={mid,c.id,sp}
          elseif not pairc[out[i][2]] then
            local a,b=out[i][3],sp
            local allow,anyc={},false
            if a[2] then for k,x in ipairs(b[1]) do allow[k]=x end;anyc=b[2]
            elseif b[2] then for k,x in ipairs(a[1]) do allow[k]=x end
            else for _,x in ipairs(a[1]) do if contains(b[1],x) then allow[#allow+1]=x end end end
            out[i]={mid,out[i][2],{allow,anyc,a[3] and b[3]}}
          end
        end
      end
    end
  end
  return out
end
function M.hold_view(model,out,cur)
  local o=type(out)=='table' and out or {}
  local cu=type(cur)=='table' and cur or {}
  local any_hold=false
  for _,c in ipairs(model.channels or {}) do if M.hold_of(c)~=nil then any_hold=true end end
  if not any_hold then return model end
  local tunnels,ents={},{}
  for i,t in ipairs(model.tunnels or {}) do local x={};for k,v in pairs(t) do x[k]=v end;tunnels[i]=x end
  for i,e in ipairs(model.openvpn or {}) do
    if type(e)=='table' then local x={};for k,v in pairs(e) do x[k]=v end;ents[i]=x else ents[i]=e end
  end
  local m={}
  for k,v in pairs(model) do m[k]=v end
  m.tunnels=tunnels
  if type(model.openvpn)=='table' then m.openvpn=ents end
  local srv={}
  for _,s in ipairs(model.servers or {}) do srv[s.id]=s end
  local specs={}  -- channel id -> {allow,anyc,away} of a channel that holds (see py)
  for _,c in ipairs(model.channels or {}) do
    local h=M.hold_of(c)
    if h~=nil then
      local k=o[c.id]
      local away=k==true or (type(k)=='number' and k>=1)
      local lo=away and M.leave_order(model,c) or {}
      local allow={h.country}
      for i,x in ipairs(lo) do if k==true or i<=k then allow[#allow+1]=x end end
      specs[c.id]={allow,away and #lo==0,away}
    end
  end
  local gov=hold_governs(model.channels or {},specs)
  local function inside_of(sp,cc) return type(cc)=='string' and (sp[2] or contains(sp[1],cc)) end
  local function ent_of(mid)
    for _,x in ipairs(ents) do if type(x)=='table' and x.id==mid and x.kind=='ovpn' then return x end end
    return nil
  end
  for _,g in ipairs(gov) do  -- each shared member filtered ONCE, by the hold that governs it (see py)
    local mid,cid,sp=g[1],g[2],g[3]
    local allow,anyc,away=sp[1],sp[2],sp[3]
    local t=by_id(tunnels,mid)
    local e=ent_of(mid)
    if t~=nil then
      local ids={}
      for _,x in ipairs(t.servers or {}) do ids[#ids+1]=x end
      if away then for _,x in ipairs(t.other or {}) do ids[#ids+1]=x end end
      local keep={}
      for _,x in ipairs(ids) do if srv[x]~=nil and inside_of(sp,srv[x].country) then keep[#keep+1]=x end end
      local pos={}
      for i,x in ipairs(keep) do if pos[x]==nil then pos[x]=i end end
      local function rank_of(cc) return index_of(allow,cc) or (#allow+1) end
      table.sort(keep,function(p,q)
        local ra,rb=rank_of(srv[p].country),rank_of(srv[q].country)
        if ra~=rb then return ra<rb end
        return pos[p]<pos[q]
      end)
      t.servers=keep
      t.other=nil
      if anyc then t.countries=nil else local cs={};for i,x in ipairs(allow) do cs[i]=x end;t.countries=cs end
      t.hold=cid
      local ho={};for i,x in ipairs(allow) do ho[i]=x end
      t.hold_order=ho
    elseif e~=nil then
      local own=type(e.countries)=='table' and #e.countries>0 and e.countries or nil
      if not anyc then
        local cs={}
        for _,x in ipairs(allow) do if own==nil or contains(own,x) then cs[#cs+1]=x end end
        if #cs==0 then cs={M.NO_COUNTRY} end
        e.countries=cs
      end
      e.hold=cid
    end
  end
  local new={}
  for _,c in ipairs(model.channels or {}) do
    local sp=specs[c.id]
    if sp==nil then
      new[#new+1]=c
    else
      local members,outs={},{}
      for _,mid in ipairs(c.members or {}) do
        local t=by_id(tunnels,mid)
        local e=ent_of(mid)
        local live,standing,known=false,false,true
        if t~=nil then
          for _,x in ipairs(t.servers or {}) do if srv_ok(srv[x]) then live=true end end
          local a=srv[t.active]
          standing=a==nil or not inside_of(sp,a.country)
        elseif e~=nil then
          for _,x in ipairs(e.servers or {}) do if type(x)=='table' and P.host_ok(e,x) then live=true end end
          standing=cu[mid]~=nil and not inside_of(sp,cu[mid])  -- '' = a running process on a host of an unknown country: outside
        else
          known=false
          members[#members+1]=mid
        end
        if known and (live or mid==c.active) then
          members[#members+1]=mid
          if standing then outs[#outs+1]=mid end  -- outside THIS channel's countries (see py)
        end
      end
      local c2={}
      for k,v in pairs(c) do c2[k]=v end
      c2.members=members
      c2.hold_out=outs
      new[#new+1]=c2
    end
  end
  m.channels=new
  return m
end
function M.must_leave(model,t)
  local s=by_id(model.servers,t.active)
  if s==nil then return false end
  if not P.on(s) then return true end
  if t.hold~=nil then return not contains(t.servers,s.id) end  -- a12-82: the held country (hold_view)
  if I.own_of(model).edits~=true then return false end
  if contains(t.servers,s.id) then return t.countries~=nil and not contains(t.countries,s.country) end
  if contains(t.other,s.id) then
    local any=false
    for _,c in ipairs(model.channels or {}) do
      if c.role=='lane' and contains(c.members,t.id) and M.lane_fallback(c).on~=false then any=true end
    end
    local fb=type(t.fallback)=='table' and #t.fallback>0 and t.fallback or nil
    return not any or (fb~=nil and not contains(fb,s.country))
  end
  return true
end
function M.leaving(model)
  local out={}
  for _,t in ipairs(model.tunnels or {}) do
    local used=false
    for _,c in ipairs(model.channels or {}) do if contains(c.members,t.id) then used=true end end
    if used and M.must_leave(model,t) then out[#out+1]=t.id end
  end
  return out
end

function M.select_server(model,tunnel_id,facts)
  facts=type(facts)=='table' and facts or {}
  local t=by_id(model.tunnels,tunnel_id)
  if t==nil then return {code=C('OWN-UNKNOWN-ID'),tunnel=tunnel_id} end
  local now=type(facts.now)=='number' and facts.now or 0
  local blocked=type(facts.blocked)=='table' and facts.blocked or {}
  local avoid=type(facts.avoid_hosts)=='table' and facts.avoid_hosts or {}
  local active=by_id(model.servers,t.active)
  local out={tunnel=tunnel_id,from=t.active}
  local other=type(t.other)=='table' and t.other or {}
  if type(t.fallback)=='table' and #t.fallback>0 then  -- a12-81: which other countries and in which order
    local o2={}
    for _,cc in ipairs(t.fallback) do
      for _,x in ipairs(other) do local sv=by_id(model.servers,x);if sv~=nil and sv.country==cc then o2[#o2+1]=x end end
    end
    other=o2
  end
  local function allowed(s,foreign)
    if s==nil or not s.usable or not P.on(s) then return false end
    if I.ipv4(s.host)==nil then return false end  -- stage A (T8): only an IPv4 literal ever reaches `wg set`
    if not foreign and t.countries~=nil and not contains(t.countries,s.country) then return false end
    if contains(avoid,s.host) then return false end  -- dead on a neighbour tunnel now
    local until_=blocked[s.id]
    return not (type(until_)=='number' and until_>now)
  end
  local pick
  local target=facts.target
  if target~=nil then
    if target==t.active then out.code=C('OWN-SERVER-SAME');return out end
    local foreign=not contains(t.servers,target)
    if foreign and (not contains(other,target) or not facts.other_country) then out.code=C('OWN-UNKNOWN-ID');return out end
    local s=by_id(model.servers,target)
    if not allowed(s,foreign) then out.code=C('OWN-SERVER-EXHAUSTED');return out end
    pick=s
    if foreign then out.other_country=true end
  else
    local function rank(ids,foreign)
      local other_host,same_host={},{}
      local pin=M.pin_of(model,'wg')  -- a12-81: the server the owner pinned first
      for _,sid in ipairs(ids) do
        if sid~=t.active then
          local s=by_id(model.servers,sid)
          if allowed(s,foreign) then
            if sid==pin then return s end
            if active~=nil and s.host==active.host then same_host[#same_host+1]=s else other_host[#other_host+1]=s end
          end
        end
      end
      return other_host[1] or same_host[1]
    end
    -- Ф3: the own country first; another country only when the caller allows it (a lane of character normal/fast)
    pick=rank(t.servers,false)
    if pick==nil and facts.other_country and #other>0 then
      pick=rank(other,true)
      if pick~=nil then out.other_country=true end
    end
    if pick==nil then out.code=C('OWN-SERVER-EXHAUSTED');return out end
  end
  out.to=pick.id
  out.identity_change=active==nil or pick.identity~=active.identity
  out.code=C('OWN-SERVER-CHANGE')
  return out
end

-- a12-72e FIX (stage V 24.11): every candidate of ONE tunnel in select_server's order; facts.after = the list starts after that
-- server and wraps (server_order 'list') - see py/ov_model.ranked
-- a13-149: an empty list of countries = no list = any country (see py any_country)
function M.any_country(model)
  for _,t in ipairs(type(model.tunnels)=='table' and model.tunnels or {}) do
    if type(t)=='table' and type(t.countries)=='table' and next(t.countries)==nil then t.countries=nil end
  end
  return model
end

function M.ranked(model,tunnel_id,facts)
  facts=type(facts)=='table' and facts or {}
  local t=by_id(model.tunnels,tunnel_id)
  if t==nil then return {} end
  local now=type(facts.now)=='number' and facts.now or 0
  local blocked=type(facts.blocked)=='table' and facts.blocked or {}
  local avoid=type(facts.avoid_hosts)=='table' and facts.avoid_hosts or {}
  local active=by_id(model.servers,t.active)
  local ids={}
  for i,x in ipairs(t.servers or {}) do ids[i]=x end
  local at=nil
  for i,x in ipairs(ids) do if x==facts.after then at=i;break end end
  if at~=nil then
    local r={}
    for i=at+1,#ids do r[#r+1]=ids[i] end
    for i=1,at do r[#r+1]=ids[i] end
    ids=r
  end
  local other_host,same_host={},{}
  for _,sid in ipairs(ids) do
    if sid~=t.active then
      local s=by_id(model.servers,sid)
      local ok=s~=nil and s.usable and P.on(s) and I.ipv4(s.host)~=nil
      if ok and t.countries~=nil and not contains(t.countries,s.country) then ok=false end
      if ok and contains(avoid,s.host) then ok=false end
      if ok and type(blocked[sid])=='number' and blocked[sid]>now then ok=false end
      if ok then
        if active~=nil and s.host==active.host then same_host[#same_host+1]=sid else other_host[#other_host+1]=sid end
      end
    end
  end
  for _,x in ipairs(same_host) do other_host[#other_host+1]=x end
  return other_host
end

function M.apply_server(model,tunnel_id,server_id)
  local m=deepcopy(model)
  local t=by_id(m.tunnels,tunnel_id)
  local s=by_id(m.servers,server_id)
  if t==nil or s==nil or (not contains(t.servers,server_id) and not contains(t.other or {},server_id)) then return m end
  t.active=server_id
  t.identity=s.identity
  return m
end

function M.switch_member(model,channel_id,tunnel_id)
  local m=deepcopy(model)
  local c=by_id(m.channels,channel_id)
  if c==nil then return m,C('OWN-UNKNOWN-ID') end
  if not contains(c.members,tunnel_id) then return m,C('OWN-NOT-MEMBER') end
  if c.active==tunnel_id then return m,C('OWN-PLAN-NOOP') end
  c.active=tunnel_id
  return m,C('OWN-CHANNEL-SWITCH')
end

-- a12-111 item 31: the provider move of the pair (see py switch_tier): the route to a member of the OTHER tier, c.on = the tier carrying
function M.switch_tier(model,channel_id,tunnel_id)
  local m=deepcopy(model)
  local c=by_id(m.channels,channel_id)
  if c==nil or (c.role~='pair' and c.role~='lane') then return m,C('OWN-UNKNOWN-ID') end
  local r=type(c.reserve)=='table' and c.reserve or {}
  if c.role=='lane' then  -- a12-111 (b): a lane with its reserve flag goes through the PAIR's reserve tunnel (see py)
    local pr={}
    for _,x in ipairs(m.channels) do if x.role=='pair' then pr=x;break end end
    r=(c.reserve==true and type(pr.reserve)=='table') and pr.reserve or {}
  end
  local tier
  if contains(r.members or {},tunnel_id) then tier='reserve'
  elseif contains(c.members,tunnel_id) then tier='primary'
  else return m,C('OWN-NOT-MEMBER') end
  if c.active==tunnel_id then return m,C('OWN-PLAN-NOOP') end
  c.active=tunnel_id
  if tier=='reserve' then c.on='reserve' else c.on=nil end
  return m,(tier=='reserve') and C('OWN-PROVIDER-FAILOVER') or C('OWN-PROVIDER-RETURN')
end

-- a12-111: the reserve members kept up (see py reserve_up)
function M.reserve_up(c)
  local r=(type(c)=='table' and type(c.reserve)=='table') and c.reserve or {}
  local mem=r.members or {}
  local src
  if type(r.up)=='table' then src=r.up else src=r.keep or {} end
  local up={}
  for _,x in ipairs(src) do if contains(mem,x) then up[#up+1]=x end end
  -- critic -111 H1: an explicit kept-up set (prov.up) is the truth - the dead carrier is not added back (see py)
  if contains(mem,c.active) and not contains(up,c.active) and type(r.up)~='table' then up[#up+1]=c.active end
  return up
end

-- stage A (lane-budget-per-tunnel): an action plan of ONE tunnel never waits for another tunnel's handshake (see
-- py/ov_model.others_async) -> the devices of every tunnel except tunnel_id
-- -73 indep (stage V Н4): the devices of the lane-only tunnels - never waited for at enable / boot (see py lane_devs)
function M.lane_devs(model)
  local pair={}
  for _,c in ipairs(model.channels or {}) do
    if c.role=='pair' then for _,m in ipairs(c.members or {}) do pair[m]=true end end
  end
  local out={}
  for _,t in ipairs(model.tunnels or {}) do if not pair[t.id] then out[#out+1]=t.dev end end
  return out
end

function M.others_async(model,tunnel_id)
  local out={}
  for _,t in ipairs(model.tunnels or {}) do if t.id~=tunnel_id then out[#out+1]=t.dev end end
  return out
end

-- Ф2: opts = {local=LAN-side devices, dns=redirect port, conntrack=bool} (see py/ov_model.desired); the suppress rule
-- `iif br-lan lookup main suppress_prefixlength 0` (priority 5200) keeps local subnets out of every tunnel (N4)
local function local_dev(x)
  return type(x)=='string' and #x>=1 and #x<=15 and string.find(x,'^[A-Za-z0-9_.-]+$')~=nil and x~=I.LAN
    and string.sub(x,1,#I.DEV_PREFIX)~=I.DEV_PREFIX
end
-- a12-97 S-01 (lab sec-leaks sl-misconfig-wan): the WAN side of the router is never local / direct (see py WAN_IFACE / wan_devs)
local WAN_IFACE={'wan','wwan','secondwan','tethering','modem'}
local function wan_iface(n)
  if type(n)~='string' then return false end
  for _,p in ipairs(WAN_IFACE) do if string.sub(n,1,#p)==p then return true end end
  return false
end
local function wan_ok(x)
  return local_dev(x) and x~='lo' and string.sub(x,1,3)~='ovo'  -- never br-lan, lo, our WireGuard / OpenVPN devices
end
-- the WAN devices of the router -> sorted list (see py/ov_model.wan_devs)
function M.wan_devs(routes,dump,sections)
  local set={}
  if type(routes)=='table' then
    for _,r in ipairs(routes) do
      if type(r)=='table' and r.dst=='default' and wan_ok(r.dev) then set[r.dev]=true end
    end
  end
  local ifs=type(dump)=='table' and dump.interface or nil
  if type(ifs)=='table' then
    for _,i in ipairs(ifs) do
      if type(i)=='table' and wan_iface(i.interface) then
        for _,x in ipairs({i.l3_device or false,i.device or false}) do if wan_ok(x) then set[x]=true end end
      end
    end
  end
  if type(sections)=='table' then
    for _,s in ipairs(sections) do
      if type(s)=='table' and s['.type']=='interface' and wan_iface(s['.name']) then
        for _,k in ipairs({'device','ifname'}) do
          local v=s[k]
          local words=type(v)=='table' and v or {v}
          for _,w in ipairs(words) do
            if type(w)=='string' then for x in string.gmatch(w,'%S+') do if wan_ok(x) then set[x]=true end end end
          end
        end
      end
    end
  end
  local out={}
  for x in pairs(set) do out[#out+1]=x end
  table.sort(out)
  return out
end
-- the WAN devices the owner put into local_ifaces / direct_ifaces -> sorted {{setting,dev}} (see py/ov_model.wan_skipped)
function M.wan_skipped(loc,direct,wan)
  local w={}
  if type(wan)=='table' then for _,x in ipairs(wan) do if type(x)=='string' then w[x]=true end end end
  local seen,out={},{}
  for _,kv in ipairs({{'direct',direct},{'local',loc}}) do
    if type(kv[2])=='table' then
      for _,x in ipairs(kv[2]) do
        if wan_ok(x) and w[x] and not seen[kv[1]..' '..x] then seen[kv[1]..' '..x]=true;out[#out+1]={kv[1],x} end
      end
    end
  end
  table.sort(out,function(a,b) if a[1]~=b[1] then return a[1]<b[1] end;return a[2]<b[2] end)
  return out
end
-- a12-107: the LAN-side networks of GL and the owner's path for each (see py lan_nets / net_plan)
M.NET_MODES={vpn=true,direct=true,block=true}
local NET_SELF_PROTO={wgserver=true,wireguard=true}
local function words(v)
  local out={}
  local l=type(v)=='table' and v or {v}
  for _,w in ipairs(l) do if type(w)=='string' then for x in string.gmatch(w,'%S+') do out[#out+1]=x end end end
  return out
end
local function strs(v)
  local out={}
  if type(v)=='table' then for _,x in ipairs(v) do if type(x)=='string' then out[#out+1]=x end end end
  return out
end
function M.lan_nets(net_sections,fw_sections,wan)
  local w={};for _,x in ipairs(strs(wan)) do w[x]=true end
  local zones,wanz,outz={},{},{}
  local fws=type(fw_sections)=='table' and fw_sections or {}
  for _,s in ipairs(fws) do
    if type(s)=='table' and s['.type']=='zone' and type(s.name)=='string' then zones[#zones+1]={s.name,words(s.network)} end
  end
  for _,z in ipairs(zones) do
    local isw=z[1]=='wan'
    for _,x in ipairs(z[2]) do if wan_iface(x) then isw=true end end
    if isw then wanz[z[1]]=true end
  end
  for _,s in ipairs(fws) do
    if type(s)=='table' and s['.type']=='forwarding' and s.enabled~='0' and type(s.src)=='string' and type(s.dest)=='string'
      and wanz[s.dest] and not wanz[s.src] then outz[s.src]=true end
  end
  local ifs={}
  for _,s in ipairs(type(net_sections)=='table' and net_sections or {}) do
    if type(s)=='table' and s['.type']=='interface' and type(s['.name'])=='string' and ifs[s['.name']]==nil then ifs[s['.name']]=s end
  end
  local out,seen={},{}
  for _,z in ipairs(zones) do
    if outz[z[1]] then
      for _,n in ipairs(z[2]) do
        local s=ifs[n]
        if s~=nil and not wan_iface(n) then
          local d,fn=words(s.device),words(s.ifname)
          local dev
          if #d>0 and string.sub(d[1],1,1)~='@' then dev=d[1]
          elseif s.type=='bridge' then dev='br-'..n
          elseif #fn>0 then dev=fn[1]
          elseif NET_SELF_PROTO[s.proto] then dev=n end
          if dev~=nil and not seen[dev] and not w[dev] and (dev==I.LAN or wan_ok(dev)) then
            seen[dev]=true
            out[#out+1]={name=n,dev=dev,zone=z[1],off=s.disabled=='1'}
          end
        end
      end
    end
  end
  if not seen[I.LAN] then out[#out+1]={name='lan',dev=I.LAN,zone='lan',off=false} end
  table.sort(out,function(a,b)
    local la,lb=a.dev==I.LAN,b.dev==I.LAN
    if la~=lb then return la end
    return a.dev<b.dev
  end)
  return out
end
function M.net_plan(nets,modes,direct,wan)
  modes=type(modes)=='table' and modes or {}
  local dir=strs(direct)
  local dset={};for _,x in ipairs(dir) do dset[x]=true end
  local w={};for _,x in ipairs(strs(wan)) do w[x]=true end
  local out,carry,dl,block={},{},{},{}
  local seen,dseen={},{}
  for _,n in ipairs(type(nets)=='table' and nets or {}) do
    if type(n)=='table' and type(n.dev)=='string' then
      local dev=n.dev
      local mode,fixed
      if dev==I.LAN then mode,fixed='vpn',true
      else
        local m=modes[dev]
        if type(m)=='string' and M.NET_MODES[m] then mode=m elseif dset[dev] then mode='direct' else mode='vpn' end
        fixed=false
        if mode=='vpn' then carry[#carry+1]=dev elseif mode=='direct' then dl[#dl+1]=dev;dseen[dev]=true else block[#block+1]=dev end
      end
      seen[dev]=true
      out[#out+1]={name=n.name,dev=dev,zone=n.zone,off=n.off==true,mode=mode,fixed=fixed}
    end
  end
  local extra={}
  for _,x in ipairs(dir) do extra[#extra+1]=x end
  local mk={}
  for k,v in pairs(modes) do if type(k)=='string' and v=='direct' then mk[#mk+1]=k end end
  table.sort(mk)
  for _,x in ipairs(mk) do extra[#extra+1]=x end
  for _,dev in ipairs(extra) do
    local m=modes[dev]
    if not seen[dev] and not dseen[dev] and (m==nil or m=='direct') and wan_ok(dev) and not w[dev] then dseen[dev]=true;dl[#dl+1]=dev end
  end
  table.sort(carry);table.sort(dl);table.sort(block)
  return {nets=out,carry=carry,direct=dl,block=block}
end

function M.desired(model,only,opts)
  local links,peers,routes,rules={},{},{},{}
  local chans={}
  for _,c in ipairs(model.channels or {}) do
    if only==nil or contains(only,c.id) then chans[#chans+1]=c end
  end
  local used,carriers={},{}
  for _,c in ipairs(chans) do
    carriers[#carriers+1]=c.active
    for _,tid in ipairs(c.members) do if not contains(used,tid) then used[#used+1]=tid end end
    for _,tid in ipairs(M.reserve_up(c)) do if not contains(used,tid) then used[#used+1]=tid end end  -- a12-111: the reserve's kept tunnel is up
  end
  for _,t in ipairs(model.tunnels or {}) do
    if contains(used,t.id) then
      local s=by_id(model.servers,t.active)
      local ident=by_id(model.identities,s.identity)
      local addr={};for i,a in ipairs(ident.address) do addr[i]=a end
      -- stage A: the tunnel MTU from the WAN minus 80 (R10); keepalive 0 -> 25 (T1)
      links[#links+1]={dev=t.dev,identity=ident.id,address=addr,
        mtu=H.tunnel_mtu(type(opts)=='table' and opts.wan_mtu or nil,ident.mtu)}
      local ka=(type(s.keepalive)=='number' and s.keepalive>=1) and s.keepalive or 25
      peers[#peers+1]={dev=t.dev,server=s.id,pub=s.pub,host=s.host,port=s.port,keepalive=ka,psk=s.psk,
        carrier=contains(carriers,t.id)}
    end
  end
  -- a12-107: the other LAN-side networks carried like br-lan (see py desired: carry)
  local o1=type(opts)=='table' and opts or {}
  local wan0,dir0={},{}
  if type(o1.wan)=='table' then for _,x in ipairs(o1.wan) do if type(x)=='string' then wan0[x]=true end end end
  if type(o1.direct)=='table' then for _,x in ipairs(o1.direct) do if type(x)=='string' then dir0[x]=true end end end
  local carry,cseen={},{}
  if type(o1.carry)=='table' then
    for _,x in ipairs(o1.carry) do
      if local_dev(x) and x~='lo' and string.sub(x,1,3)~='ovo' and not wan0[x] and not dir0[x] and not cseen[x] then cseen[x]=true;carry[#carry+1]=x end
    end
  end
  table.sort(carry)
  local function rule_of(c)
    local rule={prio=c.prio,table=c.table}
    if c.role=='pair' then rule.iif=I.LAN else rule.mark=c.mark;rule.mask=I.MARK_MASK end
    return rule
  end
  -- stage G part 3: an OpenVPN member has no wg link/peer; the route goes onto the device the executor reports up and
  -- probed (opts.ovpn_dev), otherwise the table keeps only its blackhole (see py)
  local o0=type(opts)=='table' and opts or {}
  local ovdev=type(o0.ovpn_dev)=='table' and o0.ovpn_dev or {}
  local ovpn,ovlist={},{}
  for _,e in ipairs(model.openvpn or {}) do
    if e.kind=='ovpn' and #P.devs(e)>0 then ovpn[e.id]=e;ovlist[#ovlist+1]=e end
  end
  local holes,follow={},{}
  -- a13-127 (owner 05.12 «да»): a lane riding a PAIR OpenVPN member whose device is not up rides the pair's carrier device (VPN-OWN-705, see py)
  local pair=nil
  for _,x in ipairs(chans) do if x.role=='pair' then pair=x;break end end
  local function pair_dev()
    if pair==nil then return nil end
    if ovpn[pair.active] then local d=ovdev[pair.active];if d~=nil and contains(P.devs(ovpn[pair.active]),d) then return d end;return nil end
    local t=by_id(model.tunnels,pair.active);return t and t.dev or nil
  end
  for _,c in ipairs(chans) do
    rules[#rules+1]=rule_of(c)
    if c.role=='pair' then for _,x in ipairs(carry) do rules[#rules+1]={prio=c.prio,table=c.table,iif=x} end end
    if ovpn[c.active] then
      local dev=ovdev[c.active]
      if dev~=nil and contains(P.devs(ovpn[c.active]),dev) then
        routes[#routes+1]={table=c.table,dev=dev,ovpn=c.active}
      elseif o0.lane_follow_pair~=false and c.role=='lane' and pair~=nil and c.active~=pair.active and contains(pair.members or {},c.active) and pair_dev()~=nil then
        routes[#routes+1]={table=c.table,dev=pair_dev()}
        follow[#follow+1]={channel=c.id,tunnel=c.active,via=pair.active,dev=pair_dev()}
      else holes[#holes+1]=c.table end
    else
      local t=by_id(model.tunnels,c.active)
      if t==nil then holes[#holes+1]=c.table  -- Nano a47f7baa X1: fail closed (see py)
      else routes[#routes+1]={table=c.table,dev=t.dev} end
    end
  end
  -- Ф3: a channel not selected yet keeps its rule + only its blackhole; every lane stays in the nft text (see py)
  if only~=nil then
    for _,c in ipairs(model.channels or {}) do
      if not contains(only,c.id) then
        rules[#rules+1]=rule_of(c);holes[#holes+1]=c.table
        if c.role=='pair' then for _,x in ipairs(carry) do rules[#rules+1]={prio=c.prio,table=c.table,iif=x} end end
      end
    end
  end
  if #chans>0 then
    rules[#rules+1]={prio=I.SUPPRESS_PRIO,iif=I.LAN,table='main',suppress=0}
    for _,x in ipairs(carry) do rules[#rules+1]={prio=I.SUPPRESS_PRIO,iif=x,table='main',suppress=0} end
  end
  local o=type(opts)=='table' and opts or {}
  -- a12-97 S-01: a WAN device (opts.wan, M.wan_devs) is never local nor direct (see py)
  local wan={}
  if type(o.wan)=='table' then for _,x in ipairs(o.wan) do if type(x)=='string' then wan[x]=true end end end
  local loc={}
  if type(o['local'])=='table' then for _,x in ipairs(o['local']) do if local_dev(x) and not wan[x] then loc[#loc+1]=x end end end
  local dns=o.dns
  if not (type(dns)=='number' and dns==math.floor(dns) and dns>=1024 and dns<=65535) then dns=nil end
  -- stable sort by priority (Python sorted() is stable)
  for i=2,#rules do
    local r=rules[i]
    local j=i-1
    while j>=1 and rules[j].prio>r.prio do rules[j+1]=rules[j];j=j-1 end
    rules[j+1]=r
  end
  local lanes={}
  -- Ф3: a lane whose domains the lane resolver answers gets its resolver source port (marked into the lane - C-2)
  local ldns=type(o.lane_dns)=='table' and o.lane_dns or {}
  for _,c in ipairs(model.channels or {}) do
    if c.role=='lane' then
      local l={set=c.targets.set,mark=c.mark}
      if contains(ldns,c.targets.set) then l.sport=Lanes.lane_sport(c.mark) end
      lanes[#lanes+1]=l
    end
  end
  local owned={}
  for i,t in ipairs(model.tunnels or {}) do owned[i]=t.dev end  -- every tunnel of the configuration, in every state
  for _,e in ipairs(ovlist) do for _,d in ipairs(P.devs(e)) do owned[#owned+1]=d end end
  local d={links=links,peers=peers,routes=routes,rules=rules,owned=owned,lanes=lanes,['local']=loc,dns=dns,
    conntrack=o.conntrack~=false}
  if #holes>0 then d.holes=holes end
  if #follow>0 then d.follow=follow end  -- a13-127 (see py)
  do  -- A81-02: the networks the owner left to GL (see py)
    local dl,seen={},{}
    if type(o.direct)=='table' then
      for _,x in ipairs(o.direct) do if local_dev(x) and x~='lo' and not wan[x] and not seen[x] then seen[x]=true;dl[#dl+1]=x end end
    end
    table.sort(dl)
    if #dl>0 then d.direct=dl end
    if #carry>0 then d.carry=carry end  -- a12-107
  end
  if o.fw=='ipt' then d.fw='ipt' end  -- a72c B7: the nat part (masquerade, DNS redirect) goes through iptables (ov_plan.fw_nft_text)
  if o.noct==true then d.noct=true end  -- a12-86: the original-port DNS deny is left out (see py)
  -- stage Б: the ovoN IPv4 addresses (opts.ovpn_addr {ovoN={'a/p'}}) - conntrack cleanup when a channel leaves an
  -- OpenVPN device (see py/ov_model.desired)
  local oa=type(o.ovpn_addr)=='table' and o.ovpn_addr or {}
  local owned={}
  for _,x in ipairs(d.owned) do owned[x]=true end
  local keep,any_=({}),false
  for k,v in pairs(oa) do
    if owned[k] and type(v)=='table' then
      local l={}
      for _,a in ipairs(v) do if type(a)=='string' then l[#l+1]=a end end
      if #l>0 then keep[k]=l;any_=true end
    end
  end
  if any_ then d.ovpn_addr=keep end
  return d
end
M._by_id=by_id  -- a12-111: ov_provctl
return M
