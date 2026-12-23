-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module, a12-111 item 31: PROVIDERS - the main provider and ONE reserve provider (pure). Python twin: py/ov_prov.py (the reference:
-- read its header). Shared cases: tests/test_ov_prov111.py + tests/ov_driver_prov111.lua.
--   M.name_of M.provider_of M.profile M.plan_sessions M.profile_cfg M.primary_name M.reserve_name M.providers M.provider_of_tunnel
--   M.set_reserve M.attach_reserve M.tier_members M.tier_view M.logins_split M.logins_join M.session_limit M.outage_estimate
--   M.settings_ok M.cfg_of; constants SETTINGS BOUNDS KEYS PROFILES KEEP NAMES TITLE
local S=require('ov_stops')
local OP=require('ov_ovprof')
local M={}

M.SETTINGS={provider_failover=1,provider_return_after=120,provider_bridge=1,provider_bridge_after=180,provider_bridge_silent=1,reserve_plan=1,reserve_keep=0}
M.BOUNDS={provider_failover={0,1},provider_return_after={30,1800},provider_bridge={0,1},provider_bridge_after={60,1800},provider_bridge_silent={0,1},
  reserve_plan={1,10},reserve_keep={0,2}}
M.KEYS={'provider_failover','provider_return_after','provider_bridge','provider_bridge_after','provider_bridge_silent','reserve_plan','reserve_keep'}
M.KEEP={'wg','ovpn','both'}
M.NAMES={'nordvpn','proton','mullvad','other'}
M.TITLE={nordvpn='NordVPN',proton='Proton',mullvad='Mullvad',other='VPN'}

local CUR_GAP=S.val('ovpn_login_gap')
local CUR_PACE=S.val('ovpn_login_pace')
local CUR_PAUSE=S.val('ovpn_auth_pause')[1]
M.PROFILES={
  nordvpn={protocols={'wg','ovpn'},max_sessions={10,'official'},login_gap={CUR_GAP,'current'},
    login_pace={CUR_PACE,'current'},auth_pause={CUR_PAUSE,'current'},wg_counts_session={true,'official'},
    proposed={login_gap={90,'measured 30.11.2026 -109 MT3000 (60 s minimum)'},
      login_pace={5,'measured 30.11.2026 -109 MT3000'},auth_pause={600,'official'}}},
  proton={protocols={'wg','ovpn'},max_sessions={1,'official'},login_gap={CUR_GAP,'current'},
    login_pace={CUR_PACE,'current'},auth_pause={CUR_PAUSE,'current'},wg_counts_session={true,'not measured'},
    plans={free=1,plus=10},
    proposed={login_gap={120,'not measured'},login_pace={3,'not measured'},auth_pause={600,'not measured'}}},
  mullvad={protocols={'wg'},max_sessions={5,'official'},login_gap={CUR_GAP,'current'},
    login_pace={CUR_PACE,'current'},auth_pause={CUR_PAUSE,'current'},wg_counts_session={true,'official'},
    proposed={}},
  other={protocols={'wg','ovpn'},max_sessions={1,'not measured'},login_gap={CUR_GAP,'current'},
    login_pace={CUR_PACE,'current'},auth_pause={CUR_PAUSE,'current'},wg_counts_session={true,'not measured'},
    proposed={login_gap={120,'not measured'},login_pace={3,'not measured'},auth_pause={600,'not measured'}}}}
local PROFILES=M.PROFILES
M.SESSION_LIMIT='Maximum connection limit reached'

local function deepcopy(v)
  if type(v)~='table' then return v end
  local o={}
  for k,x in pairs(v) do o[k]=deepcopy(x) end
  return o
end
local function contains(l,v)
  if l==nil then return false end
  for _,x in ipairs(l) do if x==v then return true end end
  return false
end
local function T(v)  -- Python truthiness
  if v==nil or v==false or v==0 or v=='' then return false end
  if type(v)=='table' and next(v)==nil then return false end
  return true
end
local function isint(v) return type(v)=='number' and v==math.floor(v) end
local function ends(v,suf) return #v>=#suf and string.sub(v,-#suf)==suf end
local function sorted_keys(t)
  local o={}
  for k in pairs(t) do o[#o+1]=k end
  table.sort(o)
  return o
end
local function is_dict(t)
  if type(t)~='table' then return false end
  for k in pairs(t) do if type(k)~='string' then return false end end
  return true
end
local function is_list(t)
  if type(t)~='table' then return false end
  for k in pairs(t) do if type(k)~='number' then return false end end
  return true
end

function M.name_of(label)
  if contains(M.NAMES,label) then return label end
  return 'other'
end

local function nord_pool(v) return string.find(v,'^[a-z][a-z]%d*%.wg%.nordhold%.net$')~=nil end
local function proton_free(v)
  local d=string.match(v,'^[a-z][a-z]%-free#(%d+)$')
  return d~=nil and #d<=5
end
local function proton_name(v) return string.find(v,'^proton[%-_ ]')~=nil or string.find(v,'^protonvpn[%-_ ]')~=nil end
local function mullvad_name(v) return string.find(v,'^[a-z][a-z]%-[a-z][a-z][a-z]%-wg%-%d%d%d$')~=nil end

function M.provider_of(name,host,cn,comment)
  for _,v in ipairs({{host},{cn},{name}}) do
    v=v[1]
    if type(v)=='string' then
      v=string.lower(v)
      if ends(v,'.nordvpn.com') or nord_pool(v) then return 'nordvpn' end
      if ends(v,'.protonvpn.net') or ends(v,'.protonvpn.com') or proton_free(v) or proton_name(v) then return 'proton' end
      if ends(v,'.mullvad.net') or mullvad_name(v) then return 'mullvad' end
    end
  end
  if type(comment)=='string' then
    local c=string.gsub(string.lower(comment),'^[# ]+','')
    if string.sub(c,1,6)=='proton' then return 'proton' end
  end
  return 'other'
end

function M.profile(name)
  if type(name)=='string' and PROFILES[name]~=nil then return PROFILES[name] end
  return PROFILES.other
end

function M.plan_sessions(name,plan)
  if isint(plan) and plan>=1 then return math.floor(plan) end
  return M.profile(name).max_sessions[1]
end

function M.profile_cfg(name,ovpn,plan)
  local p=M.profile(name)
  local out={login_gap=p.login_gap[1],login_pace=p.login_pace[1]}
  local ow=type(ovpn)=='table' and ovpn or {}
  for _,k in ipairs({'login_gap','login_pace','auth_backoff','unclean_pause'}) do
    if ow[k]~=nil then out[k]=deepcopy(ow[k]) end
  end
  if out.auth_backoff==nil then
    local ab={p.auth_pause[1]}
    for _,x in ipairs(S.val('ovpn_auth_pause')) do if x>p.auth_pause[1] then ab[#ab+1]=x end end
    out.auth_backoff=ab
  end
  out.max_sessions=M.plan_sessions(name,plan)
  return out
end

local function pair_of(model)
  for _,c in ipairs((model or {}).channels or {}) do
    if type(c)=='table' and c.role=='pair' then return c end
  end
  return nil
end

local function by_id(items,i)
  for _,x in ipairs(items or {}) do
    if type(x)=='table' and x.id==i then return x end
  end
  return nil
end

local function ident_provider(model,ident)
  if type(ident.provider)=='string' and contains(M.NAMES,ident.provider) and ident.provider~='other' then return ident.provider end
  for _,s in ipairs(model.servers or {}) do
    if type(s)=='table' and s.identity==ident.id then
      local n=M.name_of(s.provider)
      if n=='other' then
        local h=s.resolved_from
        if not T(h) then h=s.host end
        n=M.provider_of(s.name,h)
      end
      if n~='other' then return n end
    end
  end
  return 'other'
end

local function entry_provider(model,e)
  if type(e.provider)=='string' and contains(M.NAMES,e.provider) and e.provider~='other' then return e.provider end
  for _,k in ipairs({'provider','provider_auto'}) do  -- ovpnimport: {id, plan} (see py)
    local p=e[k]
    if type(p)=='table' and contains(M.NAMES,p.id) and p.id~='other' then return p.id end
  end
  for _,h in ipairs(e.servers or {}) do
    if type(h)=='table' then
      local n=M.provider_of(h.name,h.host,h.cn)
      if n~='other' then return n end
    end
  end
  local c=pair_of(model)
  if c~=nil and contains(c.members or {},e.id) then return '__primary__' end
  return 'other'
end

function M.primary_name(model)
  local c=pair_of(model)
  if c==nil then return 'other' end
  local ids={c.primary}
  local n=1
  for _,x in ipairs(c.members or {}) do n=n+1;ids[n]=x end
  for i=1,n do
    local tid=ids[i]
    local t=by_id(model.tunnels,tid)
    if t~=nil then
      local s=by_id(model.servers,t.active)
      local idn=(s or {}).identity
      if not T(idn) then idn=t.identity end
      local ident=by_id(model.identities,idn)
      if ident~=nil then return ident_provider(model,ident) end
    end
    local e=by_id(model.openvpn,tid)
    if e~=nil then
      local nm=entry_provider(model,e)
      if nm~='__primary__' and nm~='other' then return nm end
    end
  end
  return 'other'
end

local function roles(model)
  local out={}
  for _,p in ipairs((model or {}).providers or {}) do
    if type(p)=='table' and type(p.name)=='string' and (p.role=='reserve' or p.role=='none') then out[p.name]=p end
  end
  return out
end

function M.reserve_name(model)
  -- a13-122: with the owner's ORDER of the variants the reserve is the provider of the 3rd variant (see py)
  local c0=pair_of(model)
  local t20={}  -- Nano X1 (see py): the live ids of tier2 decide, none = the providers entry below
  for _,x in ipairs(c0~=nil and type(c0.tier2)=='table' and c0.tier2 or {}) do
    if by_id(model.tunnels,x)~=nil or by_id(model.openvpn,x)~=nil then t20[#t20+1]=x end
  end
  if #t20>0 then
    local n=M.provider_of_tunnel(model,t20[1])
    if type(n)=='string' and n~='' then return n end
  end
  local prim=M.primary_name(model)
  local r=roles(model)
  for _,name in ipairs(sorted_keys(r)) do
    if r[name].role=='reserve' and name~=prim then return name end
  end
  return nil
end

function M.providers(model)
  local prim=M.primary_name(model)
  local rl=roles(model)
  local res=M.reserve_name(model)
  local acc={}
  local function add(name,v)
    acc[name]=acc[name] or {}
    acc[name][#acc[name]+1]=v
  end
  for _,i in ipairs(model.identities or {}) do
    if type(i)=='table' and type(i.id)=='string' then add(ident_provider(model,i),'wg:'..i.id) end
  end
  for _,e in ipairs(model.openvpn or {}) do
    if type(e)=='table' and type(e.id)=='string' then
      local n=entry_provider(model,e)
      if n=='__primary__' then n=prim end
      add(n,'ovpn:'..e.id)
    end
  end
  local rest={}
  for k in pairs(acc) do if k~=prim then rest[#rest+1]=k end end
  table.sort(rest)
  local names={prim}
  for _,k in ipairs(rest) do names[#names+1]=k end
  local out={}
  for k,name in ipairs(names) do
    local role='none'
    if name==prim then role='primary' elseif name==res then role='reserve' end
    local r={id='p'..k,name=name,role=role,accounts=acc[name] or {},profile=PROFILES[name]~=nil and name or 'other'}
    local plan=(rl[name] or {}).plan
    if isint(plan) and plan>=1 then r.plan=math.floor(plan) end
    out[#out+1]=r
  end
  return out
end

function M.provider_of_tunnel(model,tid)
  local t=by_id(model.tunnels,tid)
  if t~=nil then
    local s=by_id(model.servers,t.active)
    local idn=(s or {}).identity
    if not T(idn) then idn=t.identity end
    local ident=by_id(model.identities,idn)
    if ident~=nil then return ident_provider(model,ident) end
    return nil
  end
  local e=by_id(model.openvpn,tid)
  if e~=nil then
    local n=entry_provider(model,e)
    if n=='__primary__' then return M.primary_name(model) end
    return n
  end
  return nil
end

local function idset(model,name)
  local ids={}
  for _,i in ipairs(model.identities or {}) do
    if type(i)=='table' and type(i.id)=='string' and ident_provider(model,i)==name then ids[i.id]=true end
  end
  return ids
end

local function usable(model,name)
  local ids=idset(model,name)
  local wg={}
  for _,s in ipairs(model.servers or {}) do
    if type(s)=='table' and s.identity~=nil and ids[s.identity] and s.usable~=false and s.enabled~=false and not T(s.del)
      and type(s.id)=='string' then wg[#wg+1]=s.id end
  end
  local prim=M.primary_name(model)
  local ov={}
  for _,e in ipairs(model.openvpn or {}) do
    if type(e)=='table' and type(e.id)=='string' and T(e.servers or {}) then
      local n=entry_provider(model,e)
      if n=='__primary__' then n=prim end
      if n==name then ov[#ov+1]=e.id end
    end
  end
  return wg,ov
end

local function hosts_of(model,name)
  local out={}
  local prim=M.primary_name(model)
  local ids=idset(model,name)
  for _,s in ipairs(model.servers or {}) do
    if type(s)=='table' and s.identity~=nil and ids[s.identity] then
      for _,h in ipairs({{s.host},{s.resolved_from}}) do
        h=h[1]
        if type(h)=='string' and h~='' then out[string.lower(h)]=true end
      end
    end
  end
  for _,e in ipairs(model.openvpn or {}) do
    if type(e)=='table' then
      local n=entry_provider(model,e)
      if n=='__primary__' then n=prim end
      if n==name then
        for _,h in ipairs(e.servers or {}) do
          if type(h)=='table' and type(h.host)=='string' and h.host~='' then out[string.lower(h.host)]=true end
        end
      end
    end
  end
  return out
end

function M.set_reserve(model,name,plan)
  local m=deepcopy(model)
  local keep={}
  for _,p in ipairs(m.providers or {}) do
    if type(p)=='table' and type(p.name)=='string' and p.role~='reserve' then keep[#keep+1]=p end
  end
  if name==nil or name=='' then
    m.providers=keep
    return m,'OWN-PROVIDER-FAILOVER-OFF'
  end
  if name==M.primary_name(m) then return deepcopy(model),'OWN-PROVIDER-SAME-ACCOUNT' end
  local wg,ov=usable(m,name)
  if #wg==0 and #ov==0 then return deepcopy(model),'OWN-PROVIDER-NO-RESERVE' end
  local a,b=hosts_of(m,name),hosts_of(m,M.primary_name(m))
  for h in pairs(a) do
    if b[h] then return deepcopy(model),'OWN-PROVIDER-SAME-ACCOUNT' end
  end
  local k2={}
  for _,p in ipairs(keep) do if p.name~=name then k2[#k2+1]=p end end
  local r={name=name,role='reserve'}
  local old=roles(model)[name]
  if type(old)=='table' and (old.proto=='wg' or old.proto=='ovpn') then r.proto=old.proto end  -- a13-119: the same reserve provider keeps the protocol it starts with
  if type(old)=='table' and old.prefer==true then r.prefer=true end  -- a13-120: ... and that it is the PREFERRED one (op provider_prefer)
  if isint(plan) and plan>=1 then r.plan=math.floor(plan) end
  k2[#k2+1]=r
  m.providers=k2
  return m,'OWN-PROVIDER-PROFILE'
end

local function numof(v,prefix)
  if type(v)~='string' then return 0 end
  local d=string.match(v,'^'..prefix..'(%d+)$')
  if d~=nil and #d<=6 then return tonumber(d) end
  return 0
end

M.usable=usable  -- a13-119: the op variant_first (ov_servers) asks which protocols a provider can run (py: ov_prov._usable)
M.roles=roles    -- a13-119: the providers entries by name (py: ov_prov._roles)
M.RANK_BAD=20   -- a13-119: see py ov_prov.best_start
M.RANK_GOOD=5
function M.best_start(wg,active,rank)
  if type(rank)~='table' or not contains(wg,active) then return active end
  local r=rank[active]
  if not (type(r)=='table' and type(r[1])=='number' and type(r[2])=='number' and r[1]>=M.RANK_BAD) then return active end
  local best,bl,br=nil,nil,nil
  for sid,x in pairs(rank) do
    if contains(wg,sid) and type(x)=='table' and type(x[1])=='number' and type(x[2])=='number' and x[1]<M.RANK_GOOD then
      local rt=x[2]>=0 and x[2] or 9999
      if best==nil or x[1]<bl or (x[1]==bl and (rt<br or (rt==br and sid<best))) then best,bl,br=sid,x[1],rt end
    end
  end
  return best or active
end
function M.attach_reserve(model,keep_mode,plan,rank)
  keep_mode=keep_mode or 0
  local m=deepcopy(model)
  local c=pair_of(m)
  if c==nil then return m end
  c.reserve=nil
  local name=M.reserve_name(m)
  if name==nil then return m end
  local t2={}
  for _,x in ipairs(type(c.tier2)=='table' and c.tier2 or {}) do
    if by_id(m.tunnels,x)~=nil or by_id(m.openvpn,x)~=nil then t2[#t2+1]=x end
  end
  if #t2>0 then  -- a13-122: the owner's order - the 3rd and 4th variant are the reserve tier as they are (see py)
    local sess=nil
    for _,x in ipairs(t2) do
      local sx=M.plan_sessions(M.provider_of_tunnel(m,x) or name,plan)
      if sess==nil or sx<sess then sess=sx end
    end
    local km=(keep_mode==0 or keep_mode==1 or keep_mode==2) and keep_mode or 0
    if km==2 and (sess<2 or #t2<2) then km=0 end
    local wgm,ovm={},{}  -- Nano X4 / X5 / X6 (see py)
    for _,x in ipairs(t2) do if by_id(m.tunnels,x)~=nil then wgm[#wgm+1]=x else ovm[#ovm+1]=x end end
    local keep
    if km==1 and #t2>1 and #ovm>0 then keep={ovm[1]}
    elseif km==2 then keep={};for i,x in ipairs(t2) do keep[i]=x end
    elseif #wgm>0 then keep={wgm[1]} else keep={t2[1]} end
    local fp=(roles(m)[name] or {}).proto
    local prim=t2[1]
    if fp=='ovpn' and #ovm>0 then prim=ovm[1] elseif fp=='wg' and #wgm>0 then prim=wgm[1] end
    for _,x in ipairs(wgm) do
      local t=by_id(m.tunnels,x)
      local wgu=usable(m,M.provider_of_tunnel(m,x) or name)
      local cand={}
      for _,sid in ipairs(t.servers or {}) do if contains(wgu,sid) then cand[#cand+1]=sid end end
      local best=M.best_start(cand,t.active,rank)
      if best~=t.active and contains(cand,best) then
        t.active=best
        local s2=by_id(m.servers,best)
        if type(s2)=='table' and s2.identity then t.identity=s2.identity end
      end
    end
    c.reserve={provider=name,members=t2,primary=prim,keep=keep,sessions=sess}
    if (roles(m)[name] or {}).prefer==true then c.reserve.prefer=true end
    return m
  end
  local wg,ov=usable(m,name)
  local lane={}
  for _,ch in ipairs(m.channels or {}) do
    if type(ch)=='table' and ch.role=='lane' then for _,x in ipairs(ch.members or {}) do lane[x]=true end end
  end
  local cm=c.members or {}
  local members={}
  if #wg>0 then
    local t=nil
    for _,x in ipairs(m.tunnels or {}) do
      if type(x)=='table' and not lane[x.id] and not contains(cm,x.id) then
        local hit=false
        for _,sid in ipairs(x.servers or {}) do if contains(wg,sid) then hit=true end end
        if hit then t=x;break end
      end
    end
    if t==nil then
      local nmax,dmax=0,0
      for _,x in ipairs(m.tunnels or {}) do
        if type(x)=='table' then
          nmax=math.max(nmax,numof(x.id,'t'))
          dmax=math.max(dmax,numof(x.dev,'ovw'))
        end
      end
      local first=M.best_start(wg,wg[1],rank)  -- a13-119: the best measured server, not the first by id
      local act=by_id(m.servers,first)
      local sv={}
      for i,x in ipairs(wg) do sv[i]=x end
      t={id='t'..(1+nmax),dev='ovw'..(1+dmax),kind='wg',identity=act.identity,servers=sv,active=first,cost=0,provider=name}  -- a13-149: no countries = any (see py)
      m.tunnels=m.tunnels or {}
      m.tunnels[#m.tunnels+1]=t
    else
      local best=M.best_start(wg,t.active,rank)  -- a13-119: a kept server of 20 % loss and more is replaced by a measured good one
      if best~=t.active and contains(t.servers or {},best) then
        t.active=best
        local s2=by_id(m.servers,best)
        if type(s2)=='table' and s2.identity then t.identity=s2.identity end
      end
    end
    members[#members+1]=t.id
  end
  for _,eid in ipairs(ov) do
    if not lane[eid] and not contains(cm,eid) then members[#members+1]=eid;break end
  end
  if #members==0 then return m end
  local sess=M.plan_sessions(name,plan)
  local km=(keep_mode==0 or keep_mode==1 or keep_mode==2) and keep_mode or 0
  if km==2 and (sess<2 or #members<2) then km=0 end
  local keep
  if km==1 and #members>1 then keep={members[2]}
  elseif km==2 then keep={};for i,x in ipairs(members) do keep[i]=x end
  else keep={members[1]} end
  -- a13-119 (owner 03.12 «произвольный порядок вариантов»): the protocol the reserve provider starts with (providers entry 'proto'; see py)
  local first=(roles(m)[name] or {}).proto
  local prim=members[1]
  if first=='ovpn' and #members>1 and by_id(m.openvpn,members[#members])~=nil then prim=members[#members] end
  c.reserve={provider=name,members=members,primary=prim,keep=keep,sessions=sess}
  if (roles(m)[name] or {}).prefer==true then c.reserve.prefer=true end  -- a13-120 (see py)
  return m
end

-- a13-122 (owner 04.12): the ORDER of the variants «provider + protocol» (see py variant_member / apply_variants)
M.VARIANTS_MAX=4
function M.pair_pref(model)  -- the channels of the pair in the order the module prefers them (see py)
  local c0=pair_of(model)
  local pref={}
  if c0~=nil then
    for _,x in ipairs(c0.members or {}) do pref[#pref+1]=x end
    for _,x in ipairs(c0.tier2 or {}) do pref[#pref+1]=x end
    for _,x in ipairs((type(c0.reserve)=='table' and c0.reserve.members) or {}) do pref[#pref+1]=x end
  end
  return pref
end

function M.variant_member(model,provider,proto,create)
  if proto~='wg' and proto~='ovpn' then return nil end
  local wg,ov=usable(model,provider)
  if proto=='ovpn' then  -- review A05 / round 2 (see py): host_ok (not off, not away, in the line's countries); the pair's channels first
    local pref=M.pair_pref(model)
    local order={}
    for _,x in ipairs(pref) do if contains(ov,x) then order[#order+1]=x end end
    for _,x in ipairs(ov) do if not contains(pref,x) then order[#order+1]=x end end
    for _,eid in ipairs(order) do
      local e=by_id(model.openvpn,eid)
      if e~=nil then
        for _,h in ipairs(e.servers or {}) do
          if type(h)=='table' and OP.host_ok(e,h) then return eid end
        end
      end
    end
    return nil
  end
  if #wg==0 then return nil end
  local lane={}
  for _,ch in ipairs(model.channels or {}) do
    if type(ch)=='table' and ch.role=='lane' then for _,x in ipairs(ch.members or {}) do lane[x]=true end end
  end
  -- review A05 / A03 (see py): only a tunnel whose every server is the provider's; the pair's channels first
  local own={}
  local ids=idset(model,provider)
  for _,s in ipairs(model.servers or {}) do
    if type(s)=='table' and s.identity~=nil and ids[s.identity] and type(s.id)=='string' then own[s.id]=true end
  end
  local pref=M.pair_pref(model)
  local ordered={}
  for _,tid in ipairs(pref) do
    for _,x in ipairs(model.tunnels or {}) do if type(x)=='table' and x.id==tid then ordered[#ordered+1]=x end end
  end
  for _,x in ipairs(model.tunnels or {}) do
    if type(x)=='table' and not contains(pref,x.id) then ordered[#ordered+1]=x end
  end
  for _,x in ipairs(ordered) do
    if not lane[x.id] then
      local any,all=false,true
      for _,sid in ipairs(x.servers or {}) do
        if type(sid)=='string' then
          if contains(wg,sid) then any=true end
          if not own[sid] then all=false end
        end
      end
      if any and all then return x.id end
    end
  end
  if not create then return nil end
  local nmax,dmax=0,0
  for _,x in ipairs(model.tunnels or {}) do
    if type(x)=='table' then
      nmax=math.max(nmax,numof(x.id,'t'))
      dmax=math.max(dmax,numof(x.dev,'ovw'))
    end
  end
  local act=by_id(model.servers,wg[1])
  local sv={}
  for i,x in ipairs(wg) do sv[i]=x end
  local t={id='t'..(1+nmax),dev='ovw'..(1+dmax),kind='wg',identity=act.identity,servers=sv,active=wg[1],cost=0,provider=provider}  -- a13-149 (see py)
  model.tunnels=model.tunnels or {}
  model.tunnels[#model.tunnels+1]=t
  return t.id
end

function M.apply_variants(model,order)
  if type(order)~='table' or #order<2 or #order>M.VARIANTS_MAX then return model,'form' end
  local known={}
  for _,p in ipairs(M.providers(model)) do known[p.name]=true end
  local seen={}
  for _,v in ipairs(order) do
    if type(v)~='table' or (v.proto~='wg' and v.proto~='ovpn') or type(v.provider)~='string' then return model,'form' end
    if not known[v.provider] then return model,'unknown' end
    local k=v.provider..'|'..v.proto
    if seen[k] then return model,'duplicate' end
    seen[k]=true
  end
  local m=deepcopy(model)
  local c=pair_of(m)
  if c==nil then return model,'unknown' end
  local ids={}
  for _,v in ipairs(order) do
    local mid=M.variant_member(m,v.provider,v.proto,true)
    if mid==nil then return model,'no_member' end
    if contains(ids,mid) then return model,'duplicate' end
    ids[#ids+1]=mid
  end
  c.members={ids[1],ids[2]}
  c.primary=ids[1]
  if not contains(c.members,c.active) then c.active=ids[1] end
  c.reserve=nil
  if #ids>2 then
    c.tier2={}
    for i=3,#ids do c.tier2[#c.tier2+1]=ids[i] end
  else c.tier2=nil end
  m.variants={}
  for i,v in ipairs(order) do m.variants[i]={provider=v.provider,proto=v.proto} end
  local old=roles(model)
  local keep={}
  for _,p in ipairs(m.providers or {}) do
    if type(p)=='table' and type(p.name)=='string' and p.role~='reserve' then keep[#keep+1]=p end
  end
  if #ids>2 then
    local rname=M.provider_of_tunnel(m,ids[3])
    local r={name=rname,role='reserve',proto=order[3].proto}  -- Nano X5
    if old[rname]~=nil and old[rname].role=='reserve' then
      if old[rname].plan~=nil then r.plan=old[rname].plan end
      if old[rname].prefer~=nil then r.prefer=old[rname].prefer end
    end
    local k2={}
    for _,p in ipairs(keep) do if p.name~=rname then k2[#k2+1]=p end end
    k2[#k2+1]=r
    keep=k2
  end
  m.providers=keep
  if #m.providers==0 then m.providers=nil end
  return m,nil
end

function M.tier_members(model,tier)
  local c=pair_of(model)
  if c==nil then return {} end
  local src
  if tier=='reserve' then
    local r=type(c.reserve)=='table' and c.reserve or {}
    src=r.members or {}
  else src=c.members or {} end
  local o={}
  for i,x in ipairs(src) do o[i]=x end
  return o
end

function M.tier_view(model,tier,active,members)
  local m={}
  for k,v in pairs(model) do m[k]=v end
  local chs={}
  for i,x in ipairs(model.channels or {}) do
    if type(x)=='table' and x.role=='pair' then
      local y={}
      for k,v in pairs(x) do y[k]=v end
      chs[i]=y
    else chs[i]=x end
  end
  m.channels=chs
  local c=pair_of(m)
  if c==nil then return m end
  local r=type(c.reserve)=='table' and c.reserve or {}
  local mem,prim={},nil
  if tier=='reserve' then
    for _,x in ipairs(members~=nil and members or r.members or {}) do
      if contains(r.members or {},x) then mem[#mem+1]=x end
    end
    if contains(mem,r.primary) then prim=r.primary else prim=mem[1] end
  else
    for _,x in ipairs(members~=nil and members or c.members or {}) do
      if contains(c.members or {},x) then mem[#mem+1]=x end
    end
    if contains(mem,c.primary) then prim=c.primary else prim=mem[1] end
  end
  c.members=mem
  c.primary=prim
  if contains(mem,active) then c.active=active
  elseif contains(mem,c.active) then -- keep
  else c.active=prim end
  c.reserve=nil
  c.on=nil
  return m
end

M.LOGIN_KEYS={'logins','last','unclean'}

function M.logins_split(saved,primary)
  if type(saved)~='table' then return {} end
  local head={}
  for _,k in ipairs({'boot','t'}) do if saved[k]~=nil then head[k]=saved[k] end end
  local out={}
  if saved.v==2 and is_dict(saved.accounts) then
    for _,name in ipairs(sorted_keys(saved.accounts)) do
      local a=saved.accounts[name]
      if type(name)=='string' and is_dict(a) then
        local d={}
        for k,v in pairs(head) do d[k]=v end
        for _,k in ipairs(M.LOGIN_KEYS) do if a[k]~=nil then d[k]=deepcopy(a[k]) end end
        out[name]=d
      end
    end
    return out
  end
  local d={}
  for k,v in pairs(head) do d[k]=v end
  for _,k in ipairs(M.LOGIN_KEYS) do if saved[k]~=nil then d[k]=deepcopy(saved[k]) end end
  out[type(primary)=='string' and primary or 'other']=d
  return out
end

function M.logins_join(docs,boot,now)
  local acc={}
  local d=is_dict(docs) and docs or {}
  for _,name in ipairs(sorted_keys(d)) do
    local a=d[name]
    if type(name)=='string' and is_dict(a) then
      local x={}
      for _,k in ipairs(M.LOGIN_KEYS) do if a[k]~=nil then x[k]=deepcopy(a[k]) end end
      if next(x)~=nil then acc[name]=x end
    end
  end
  return {v=2,boot=boot,t=now,accounts=acc}
end

function M.session_limit(text)
  if type(text)~='string' then return false end
  return string.find(string.lower(text),string.lower(M.SESSION_LIMIT),1,true)~=nil
end

function M.outage_estimate(n_wg,n_ovpn,gap,pace,wg_try)
  wg_try=wg_try or 11
  n_wg=(isint(n_wg) and n_wg>0) and n_wg or 0
  n_ovpn=(isint(n_ovpn) and n_ovpn>0) and n_ovpn or 0
  local g=(type(gap)=='number' and gap>0) and gap or 0
  local p=(type(pace)=='number' and pace>0) and 600.0/pace or 0
  local v=n_wg*wg_try+n_ovpn*math.max(g,p)
  if v>=0 then return math.floor(v) end
  return -math.floor(-v)
end

function M.settings_ok(key,v)
  local b=M.BOUNDS[key]
  return b~=nil and isint(v) and b[1]<=v and v<=b[2]
end

function M.cfg_of(settings)
  local s=type(settings)=='table' and settings or {}
  local out={}
  for _,k in ipairs(M.KEYS) do
    if M.settings_ok(k,s[k]) then out[k]=math.floor(s[k]) else out[k]=M.SETTINGS[k] end
  end
  return out
end

-- a12-111 (b): a lane's «use the reserve provider» flag (see py lane_reserve / set_lane_reserve)
function M.lane_reserve(c)
  return type(c)=='table' and c.role=='lane' and c.reserve==true
end

function M.set_lane_reserve(model,cid,on)
  local m=deepcopy(model)
  for _,c in ipairs(m.channels or {}) do
    if type(c)=='table' and c.id==cid and c.role=='lane' then
      if on==true then c.reserve=true else c.reserve=nil end
      return m,'OWN-SETTING-SAVED'
    end
  end
  return deepcopy(model),'OWN-UNKNOWN-ID'
end

-- critic -111 C1 / M1 (G20): the boot starts with the pair on its primary and every lane on its own member (see py boot_model)
function M.boot_model(model)
  local m=type(model)=='table' and deepcopy(model) or model
  local changed=false
  for _,c in ipairs((m or {}).channels or {}) do
    if type(c)=='table' and (c.role=='pair' or c.role=='lane') then
      local mem=c.members or {}
      if c.on~=nil or (#mem>0 and not contains(mem,c.active)) then
        local home
        if c.role=='pair' and contains(mem,c.primary) then home=c.primary elseif #mem>0 then home=mem[1] else home=c.active end
        c.active=home
        c.on=nil
        changed=true
      end
    end
  end
  return m,changed
end

return M
