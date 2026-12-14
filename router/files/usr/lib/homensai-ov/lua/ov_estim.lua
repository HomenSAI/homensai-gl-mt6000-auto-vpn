-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module, a12-111 (owner 30.11 ~19:05, BACKLOG-110 item 27): the ESTIMATE of the time without internet at a failure of the pair
-- for each position of the bridge switch (pure). Python twin: py/ov_estim.py (the reference: read its header - the measured defaults, the
-- router's own statistics VPN-OWN-203 from MIN_N records, the formula). Shared cases: tests/test_ov_estim111.py + tests/ov_driver_estim111.lua.
--   M.estimate(model,settings,summary) M.counts(model) M.pct(values,p) M.steps(summary) M.ov_walk(h,step,gap,pace,window,sgap)
local O=require('ov_ovpn')
local PF=require('ov_ovprof')
local S=require('ov_stops')
local M={}
M.V=1
M.MIN_N=5
M.DEF={br=10,wg=13,ov=26}
M.HOSTS_MAX=1000
local INT_MAX=2147483647
local function int(v) if type(v)=='number' and v==math.floor(v) then return v end return nil end
local function nz(v) if v==nil or v==0 then return nil end return v end  -- py `x or y`: 0 is false there
function M.pct(values,p)
  local xs={}
  for i,v in ipairs(values) do xs[i]=v end
  if #xs==0 then return nil end
  table.sort(xs)
  local k=math.floor((p*#xs+99)/100)
  return xs[math.max(1,k)]
end
function M.counts(model)
  local m=type(model)=='table' and model or {}
  local members,seen={},{}
  for _,c in ipairs(type(m.channels)=='table' and m.channels or {}) do
    if type(c)=='table' and c.role=='pair' then
      for _,x in ipairs(type(c.members)=='table' and c.members or {}) do
        if type(x)=='string' and not seen[x] then seen[x]=true;members[#members+1]=x end
      end
    end
  end
  local ents,tuns,srv={},{},{}
  for _,e in ipairs(type(m.openvpn)=='table' and m.openvpn or {}) do
    if type(e)=='table' and e.kind=='ovpn' and type(e.id)=='string' then ents[e.id]=e end
  end
  for _,t in ipairs(type(m.tunnels)=='table' and m.tunnels or {}) do
    if type(t)=='table' and type(t.id)=='string' then tuns[t.id]=t end
  end
  for _,s in ipairs(type(m.servers)=='table' and m.servers or {}) do
    if type(s)=='table' and type(s.id)=='string' then srv[s.id]=s end
  end
  local hosts,wg,nh,nw={},{},0,0
  for _,mid in ipairs(members) do
    if ents[mid] then
      for _,h in ipairs(type(ents[mid].servers)=='table' and ents[mid].servers or {}) do
        if type(h)=='table' and type(h.id)=='string' and PF.on(h) and not hosts[h.id] then hosts[h.id]=true;nh=nh+1 end
      end
    elseif tuns[mid] then
      for _,sid in ipairs(type(tuns[mid].servers)=='table' and tuns[mid].servers or {}) do
        local s=type(sid)=='string' and srv[sid] or nil
        if s~=nil and s.usable~=false and PF.on(s) and not wg[sid] then wg[sid]=true;nw=nw+1 end
      end
    end
  end
  return nh,nw
end
local function rec_ds(r,kind)
  if type(r)~='table' then return nil end
  local ds=int(r.ds)
  if ds==nil or ds<0 then return nil end
  if kind=='br' then if r.k=='bridge-start' then return ds end return nil end
  if r.k~='server-change' then return nil end
  if kind=='wg' and r.tp=='wg' then
    local n=nz(int(r.nw)) or nz(int(r.n)) or 1
    return math.floor(ds/math.max(1,n))
  end
  if kind=='ov' and r.tp=='ovpn' then
    local n=nz(int(r.no)) or nz(int(r.n)) or 1
    if n==1 then return ds end
    return nil
  end
  return nil
end
function M.steps(summary)
  local rec=(type(summary)=='table' and type(summary.recent)=='table') and summary.recent or {}
  local out={}
  for _,kind in ipairs({'br','wg','ov'}) do
    local xs={}
    for _,r in ipairs(rec) do local x=rec_ds(r,kind);if x~=nil then xs[#xs+1]=x end end
    if #xs>=M.MIN_N then
      local p95=M.pct(xs,95)
      out[kind]={s=math.max(1,math.floor((p95+9)/10)),src='live',n=#xs,med_ds=M.pct(xs,50),p95_ds=p95}
    else
      out[kind]={s=M.DEF[kind],src='measured',n=#xs}
    end
  end
  return out
end
function M.ov_walk(h,step,gap,pace,window,sgap)
  if h<=0 then return 0 end
  sgap=sgap or 0  -- a12-111 sessgap: the pause after the exit of the previous session (see py)
  local t={}
  for k=0,math.min(h,M.HOSTS_MAX)-1 do
    local x
    if k==0 then x=sgap else
      x=t[k]+math.max(gap,step+sgap)  -- t[k] = the start of login k-1 (1-based table)
      if pace>0 and k>=pace then x=math.max(x,t[k-pace+1]+window) end
    end
    t[k+1]=x
  end
  return math.min(t[#t]+step,INT_MAX)
end
function M.estimate(model,settings,summary)
  local st=type(settings)=='table' and settings or {}
  local oc=O.cfg_now(st.ovpn)
  local gap=S.active('ovpn_login_gap',st) and oc.login_gap or 0
  local pace=S.active('ovpn_login_pace',st) and oc.login_pace or 0
  local window=oc.login_window
  local sgap=S.active('ovpn_session_gap',st) and oc.session_gap or 0  -- a12-111 sessgap (see py)
  local ov_=int(st.outage_max)
  local outage=nil  -- only the setting the module has (see py)
  if ov_~=nil and ov_>=0 then outage=ov_ end
  local hold=nil
  if type(oc.soft_backoff)=='table' then hold=int(oc.soft_backoff[1]) end
  local h,w=M.counts(model)
  local sp=M.steps(summary)
  local ov_s=M.ov_walk(h,sp.ov.s,gap,pace,window,sgap)
  local wg_s=math.min(w*sp.wg.s,INT_MAX)
  local off_s=math.min(ov_s+wg_s,INT_MAX)
  local possible=h>0 and w>0
  local bridge=st.bridge=='off' and 'off' or 'on'
  local on_s=possible and sp.br.s or off_s
  local strict=(int(st.online_strict)==1) and 1 or 0  -- a13-137 F12 (see py)
  local online=strict==0 and st.server_first~='off' and possible
  local now_s=on_s
  if bridge=='off' and not online then now_s=off_s end
  return {v=M.V,bridge=bridge,possible=possible,hosts=h,wg=w,gap=gap,pace=pace,window=window,sgap=sgap,
    hold=hold,outage=outage,min_n=M.MIN_N,step=sp,ov_s=ov_s,wg_s=wg_s,off_s=off_s,on_s=on_s,strict=strict,online=online,now_s=now_s}
end
return M
