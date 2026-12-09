-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-73: the Lua side of test_ov_stops.py. One JSON case on stdin -> one JSON result on stdout.
--   walk    the owner's scenario through ov_ctl + the OpenVPN executor policy (the same simulation as test_ov_stops.run_owner)
--   decide  ov_stops.decide / active for every rule x settings x untried; the table, the summary; ov_ovpn.may_try tried/untried
-- usage: lua5.1 ov_driver_stops.lua <dir of the module's lua files>
local dir=arg[1]
package.path=dir..'/?.lua;'..package.path
local json=require('cjson')
local case=json.decode(io.read('*a'))
local function strip(v)
  if v==json.null then return nil end
  if type(v)~='table' then return v end
  local o={}
  for k,x in pairs(v) do o[k]=strip(x) end
  return o
end
case=strip(case)
local S=require('ov_stops')
local O=require('ov_ovpn')
local out

local function model_owner(n)
  local servers,ids={},{}
  for i=1,n do
    servers[i]={id='s'..i,host='10.9.0.'..i,port=51820,usable=true,country='de',identity='i1',pub='P'..i,keepalive=25}
    ids[i]='s'..i
  end
  return {identities={{id='i1',address={'10.66.0.2/32'},mtu=1420}},servers=servers,
    tunnels={{id='t1',dev='ovw1',kind='wg',servers=ids,active='s1',identity='i1',countries={'de'}}},
    openvpn={{id='v1',kind='ovpn',dev='ovo1'}},
    channels={{id='c1',role='pair',members={'t1','v1'},active='t1',primary='t1',prio=5290,table=5201}}}
end
local function entry(m)
  local s={}
  for i=1,m do s[i]={host='10.8.0.'..i,port=1194,proto='udp'} end
  return {servers=s}
end
local function count(t) local n=0;for _ in pairs(t) do n=n+1 end;return n end

if case.op=='walk' then
  local Ctl=require('ov_ctl')
  local Mo=require('ov_model')
  local P=require('ov_ovprof')
  local spec=case.spec
  local n,m=spec.n or 10,spec.m or 10
  local model,ent=model_owner(n),entry(m)
  local cfg=spec.cfg or {}
  local ocfg={}
  if cfg.stops~=nil then ocfg={stops=cfg.stops} end
  local attempt,ok_ticks,back=spec.attempt or 2,spec.ok_ticks or 2,spec.back or 30
  local dead_wg,dead_ov,wg_blocks,ov_blocks={},{},{},{}
  local st,ovst,ocur,now,trace,ok_run,last,gone_at,back_at={},{},0,0,{},0,nil,nil,nil
  local function add(l,x) for _,v in ipairs(x) do l[#l+1]=v end;return l end
  for _=1,spec.ticks do
    local t=model.tunnels[1]
    local carrier=model.channels[1].active
    local host=ent.servers[ocur+1].host
    if back_at==nil and gone_at~=nil and now-gone_at>=back then
      dead_wg,dead_ov,back_at={},{},now
      trace[#trace+1]={now,'unblock',json.null,json.null,json.null,{},{}}
    end
    if back_at==nil and ok_run>=ok_ticks then
      if carrier=='t1' and #wg_blocks<n and not dead_wg[t.active] then
        dead_wg[t.active]=true;wg_blocks[#wg_blocks+1]=t.active;ok_run=0
      elseif carrier=='v1' and #ov_blocks<m and not dead_ov[host] then
        dead_ov[host]=true;ov_blocks[#ov_blocks+1]=host;ok_run=0
      end
    end
    local alive={t1=not dead_wg[t.active],v1=not dead_ov[host]}
    if alive[carrier] then ok_run=ok_run+1 else ok_run=0 end
    local nxt=P.pick(ent,ocur,ovst,now,ocfg)
    if #ov_blocks==m and gone_at==nil and (nxt==nil or O.tried(ovst,ent.servers[nxt+1].host,now)) then gone_at=now end
    local facts={ovpn_next={v1=nxt~=nil}}
    local act
    act,st=Ctl.decide(model,st,{t1={ok=alive.t1},v1={ok=alive.v1}},now,cfg,nil,facts)
    local ev,rules={},{}
    for _,e in ipairs(st.ev) do ev[#ev+1]=e.code;if e.rule then rules[#rules+1]=e.rule end end
    st.ev={}
    local row
    local ks=act.all_dead and {'kill_switch'} or {}
    if act['do']=='switch' then
      st=Ctl.after(st,act,true,now,cfg)
      model=Mo.switch_member(model,act.channel,act.tunnel)
      row={now,'switch',act.tunnel,true,act.code,ev,rules}
      now=now+1
    elseif (act['do']=='server' or act['do']=='restart') and act.tunnel=='v1' then
      local evs={}
      ovst=O.soft_failed(ovst,ent.servers[ocur+1].host,now,ocfg,{wan_up=true})
      local idx=P.pick(ent,ocur,ovst,now,ocfg)
      if idx==nil then
        st=Ctl.after(st,act,false,now,cfg)
        row={now,act['do'],'v1:-',false,act.code,ev,rules}
        now=now+1
      else
        local h=ent.servers[idx+1].host
        O.may_try(ovst,h,now,ocfg,{ev=evs})
        ovst=O.started(ovst,now)
        st=Ctl.start_pending(st,act,now,cfg)
        local ok=not dead_ov[h]
        if ok then ocur=idx;ovst=O.connected(ovst,h)
        else ovst=O.soft_failed(ovst,h,now+attempt,ocfg,{wan_up=true}) end
        st=Ctl.resolve_pending(st,'v1',ok,now+attempt,cfg)
        for _,e in ipairs(evs) do ev[#ev+1]=e.code;rules[#rules+1]=e.rule end
        row={now,act['do'],'v1:'..h,ok,act.code,ev,add(rules,ks)}
        now=now+attempt
      end
    elseif act['do']=='server' or act['do']=='restart' then
      local sid=act['do']=='server' and act.server or t.active
      local ok=not dead_wg[sid]
      local a2={}
      for k,v in pairs(act) do a2[k]=v end
      if not ok and act['do']=='server' then a2.silent=6 end
      st=Ctl.after(st,a2,ok,now,cfg)
      if ok and act['do']=='server' then model=Mo.apply_server(model,'t1',act.server) end
      row={now,act['do'],sid,ok,act.code,ev,add(rules,ks)}
      now=now+attempt
    else
      local kd=act.all_dead==true
      if last==nil or last[1]~=act.code or last[2]~=kd or #ev>0 then
        local r2=rules
        if act.rule and act.rule~='kill_switch' then r2[#r2+1]=act.rule end
        if kd then r2[#r2+1]='kill_switch' end
        row={now,act['do'],act.tunnel or json.null,json.null,act.code,ev,r2}
      end
      now=now+1
    end
    last={act.code,act.all_dead==true and act['do']=='none'}
    if count(st.ev)>0 and row~=nil then
      for _,e in ipairs(st.ev) do row[6][#row[6]+1]=e.code end
      for _,e in ipairs(st.ev) do if e.rule then row[7][#row[7]+1]=e.rule end end
    end
    st.ev={}
    st=Ctl.prune(st,now,cfg)
    if row then trace[#trace+1]=row end
  end
  out={trace=trace,wg_blocks=wg_blocks,ov_blocks=ov_blocks,carrier=model.channels[1].active,gone_at=gone_at,back_at=back_at}
elseif case.op=='phases' then  -- Fable a1279 M1/M3: ov_ctl.decide/after over phases of {alive, ticks} (see test_ov_stops.phases_py)
  local Ctl=require('ov_ctl')
  local Mo=require('ov_model')
  local model,st,now,rows=model_owner(10),{},0,{}
  for _,ph in ipairs(case.phases) do
    for _=1,ph[2] do
      local act
      act,st=Ctl.decide(model,st,{t1={ok=ph[1].t1},v1={ok=ph[1].v1}},now,case.cfg,nil,{ovpn_next={v1=true}})
      st.ev={}
      if act['do']=='switch' then
        st=Ctl.after(st,act,case.okswitch,now,case.cfg)
        if case.okswitch then model=Mo.switch_member(model,act.channel,act.tunnel) end
        rows[#rows+1]={now,act.tunnel,act.code,act.bridge or json.null,st.bridge and st.bridge.from or json.null}
      elseif act['do']~='none' then
        st=Ctl.after(st,act,nil,now,case.cfg)
      end
      now=now+1
    end
  end
  out={rows=rows,bridge=st.bridge and st.bridge.from or json.null,carrier=model.channels[1].active}
elseif case.op=='decide' then
  local res={}
  for _,c in ipairs(case.cases) do
    local ev={}
    local a,b,w,h=S.decide(c.rid,{untried=c.untried,wait=5,ev=ev},c.cfg)
    res[#res+1]={a,b,w==nil and json.null or w,h,ev,S.active(c.rid,c.cfg)}
  end
  local st={att={95,96,97,98,99,100},soft={h1={1,10}}}
  local a1,b1,c1=O.may_try(st,'h1',100)
  local a2,b2,c2=O.may_try(st,'h2',100)
  out={decide=res,rules=S.RULES,summary=S.summary({master='off',rules={}}),
    ovpn={{a1,b1 or json.null,c1 or json.null},{a2,b2 or json.null,c2 or json.null}}}
end
print(json.encode(out))
