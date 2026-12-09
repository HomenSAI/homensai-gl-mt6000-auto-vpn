-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-72e merge: the Lua side of test_ov_m72.py. One JSON case on stdin -> one JSON result on stdout.
--   walk    the combined scenario: WG carrier t1 (10 servers) + OpenVPN member v1, the storm guard ON, the WG servers blocked one
--           after another (seq) or all dead (static) -> every WG server once -> OpenVPN -> WG back -> the return per the setting
--           (the same simulation as test_ov_m72.run)
--   import  ov_import.import_gl (s14: the WireGuard tunnel's server list from its GL list)
--   wglist  ov_import.wg_list_peers / wg_list_paths
-- usage: lua5.1 ov_driver_m72.lua <dir of the module's lua files>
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
local out

local function model_wg_ovpn(n)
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

if case.op=='walk' then
  local Ctl=require('ov_ctl')
  local Mo=require('ov_model')
  local spec=case.spec
  local model=model_wg_ovpn(spec.n or 10)
  local cfg=spec.cfg or {}
  local attempt,ok_ticks=spec.attempt or 2,spec.ok_ticks or 2
  local dead={}
  if spec.mode=='static' then for _,x in ipairs(model.tunnels[1].servers) do dead[x]=true end end
  local facts={ovpn_next={v1=false}}
  local st,now,trace,blocks,ok_run,last,moved_at={},0,{},{},0,nil,nil
  for _=1,spec.ticks do
    local t=model.tunnels[1]
    local carrier=model.channels[1].active
    if moved_at~=nil and now-moved_at>=(spec.wg_back or 30) then dead={} end
    if spec.mode=='seq' and #blocks<(spec.blocks or 10) and ok_run>=ok_ticks and carrier=='t1' then
      dead[t.active]=true;blocks[#blocks+1]=t.active;ok_run=0
    end
    local alive=not dead[t.active]
    if alive or carrier~='t1' then ok_run=ok_run+1 else ok_run=0 end
    local act
    act,st=Ctl.decide(model,st,{t1={ok=alive},v1={ok=true}},now,cfg,nil,facts)
    local ev={}
    for _,e in ipairs(st.ev) do ev[#ev+1]=e.code end
    st.ev={}
    local row
    if act['do']=='switch' then
      st=Ctl.after(st,act,true,now,cfg)
      for _,e in ipairs(st.ev) do ev[#ev+1]=e.code end
      st.ev={}
      model=Mo.switch_member(model,act.channel,act.tunnel)
      if act.tunnel=='v1' and moved_at==nil then moved_at=now end
      row={now,'switch',act.tunnel,true,act.code,ev}
      now=now+1
    elseif act['do']=='server' or act['do']=='restart' then
      local sid=act['do']=='server' and act.server or t.active
      local ok=not dead[sid]
      local a2={}
      for k,v in pairs(act) do a2[k]=v end
      if not ok and act['do']=='server' then a2.silent=6;a2.failed_now=true end
      st=Ctl.after(st,a2,ok,now,cfg)
      for _,e in ipairs(st.ev) do ev[#ev+1]=e.code end
      st.ev={}
      if ok and act['do']=='server' then model=Mo.apply_server(model,'t1',act.server) end
      row={now,act['do'],sid,ok,act.code,ev}
      now=now+attempt
    else
      if act.code~=last or #ev>0 then row={now,act['do'],json.null,json.null,act.code,ev} end
      now=now+1
    end
    last=act.code
    st=Ctl.prune(st,now,cfg)
    if row then trace[#trace+1]=row end
  end
  out={trace=trace,blocks=blocks,carrier=model.channels[1].active,active=model.tunnels[1].active}
elseif case.op=='decide' then
  local Ctl=require('ov_ctl')
  out=Ctl.decide(case.model,case.st,case.probes,case.now,case.cfg or {},nil,case.facts or {})
elseif case.op=='import' then
  local I=require('ov_import')
  local model,secrets=I.import_gl(case.texts)
  out={model,secrets}
elseif case.op=='wglist' then
  local I=require('ov_import')
  out={peers=I.wg_list_peers(case.text),paths=I.wg_list_paths(case.texts)}
end
print(json.encode(out))
