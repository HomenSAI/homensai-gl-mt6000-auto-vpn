-- Lanes step 3b part 2: the shared world of tests/lua/test_auto_lanes.lua and tests/lua/trace_driver_lanes.lua (the twin of
-- tests/test_pair_lanes.World): the fixture rules of tools/formal/lanes_apply_check.py on a fake router (staged uci,
-- network), the real section ids and policy hash (identity.lua), a pair session read fresh, the lane io (RAM hand-off,
-- flash journal) and the checks of every pass (W.pair_sees_nothing). A crash: from the crash point on no effect lands.
return function(t)
local canon=t.canon
local pair=require('pair')
local A=require('lane_apply')
local T=require('transaction')
local identity=require('identity')
local P=pair.policy
local NULL=canon.null
local SID=string.rep('11',16)

local function copy(v) return canon.decode(canon.encode(v)) end
local function sha(v) return canon.sha256(canon.encode(v)) end

-- the fixture rules (lanes_apply_check.sections): process rule, the lane rules (WireGuard + OpenVPN, same filter), the pair
local function sections(lanes)
  local rows={{'gl_process_vpn','rule_process',{enabled='1',from_type='process_gid',via='wgclient1'}}}
  local function wg(o,tid,iface,peer) o.via=iface;o.via_type='wireguard';o.tunnel_id=tostring(tid);o.group_id='10004';o.peer_id=peer;o.profiles='/etc/vpn_profiles.d/profile'..tid;return o end
  local function ov(o,tid,iface,client) o.via=iface;o.via_type='openvpn';o.tunnel_id=tostring(tid);o.group_id='1';o.client_id=client;o.profiles='/etc/vpn_profiles.d/profile'..tid;return o end
  for i=1,lanes do
    local function filt()
      if i%2==1 then return {to_type='domain',to={'lane'..i..'.example','b'..i..'.example'}} end
      return {from_type='mac',from={'aa:bb:cc:dd:ee:0'..i}}
    end
    local a=filt();a.enabled='1';a.killswitch='1';rows[#rows+1]={'lane'..i..'_wg','rule',wg(a,6000+10*i,'wgclient'..(i+1),tostring(100+i))}
    local b=filt();b.enabled=(i==2) and '0' or '1';b.killswitch='1';rows[#rows+1]={'lane'..i..'_ov','rule',ov(b,6001+10*i,'ovpnclient'..(i+2),tostring(200+i))}
  end
  rows[#rows+1]={'pair_wg','rule',wg({enabled='1',killswitch='1'},5841,'wgclient1','3')}
  rows[#rows+1]={'pair_ov','rule',ov({enabled='1',killswitch='1'},4192,'ovpnclient2','2')}
  return rows
end
local function show(rows)
  local out={}
  for _,r in ipairs(rows) do
    out[#out+1]='route_policy.'..r[1]..'='..r[2]
    local keys={};for k in pairs(r[3]) do keys[#keys+1]=k end;table.sort(keys)
    for _,k in ipairs(keys) do
      local v=r[3][k]
      if type(v)=='table' then local q={};for i,x in ipairs(v) do q[i]="'"..x.."'" end;out[#out+1]='route_policy.'..r[1]..'.'..k..'='..table.concat(q,' ')
      else out[#out+1]='route_policy.'..r[1]..'.'..k.."='"..v.."'" end
    end
  end
  return table.concat(out,'\n')..'\n'
end

-- the router: committed + staged route_policy and network (lanes_apply_check.Router)
local function router(rows)
  local R={committed=copy(rows),staged=nil,net={},net_staged=nil,calls=0,die=nil,dead=false}
  local function cur() return R.staged or R.committed end
  local function find(rs,name) for _,r in ipairs(rs) do if r[1]==name then return r end end end
  function R.exec(argv)
    R.calls=R.calls+1
    if R.die and R.calls>=R.die then R.dead=true end
    if R.dead then error('died',0) end
    local line=table.concat(argv,' ')
    if line=='uci -q -X show route_policy' then return 0,show(R.committed) end
    if argv[1]=='uci' and argv[2]=='reorder' then
      local name,index=string.match(argv[3],'^route_policy%.([%w_]+)=(%d+)$');local rs=copy(cur())
      local at;for i,r in ipairs(rs) do if r[1]==name then at=i end end
      local row=table.remove(rs,at);table.insert(rs,tonumber(index)+1,row);R.staged=rs;return 0,''
    end
    if argv[1]=='uci' and argv[2]=='set' then
      local path,value=string.match(argv[3],'^([^=]+)=(.*)$');local cfg,name,key=string.match(path,'^([^.]+)%.([^.]+)%.(.+)$')
      if cfg=='network' then
        local n={};for k,v in pairs(R.net_staged or R.net) do n[k]={};for k2,v2 in pairs(v) do n[k][k2]=v2 end end
        n[name]=n[name] or {};n[name][key]=value;R.net_staged=n;return 0,''
      end
      local rs=copy(cur());find(rs,name)[3][key]=value;R.staged=rs;return 0,''
    end
    if argv[1]=='uci' and argv[2]=='-q' and argv[3]=='delete' then
      local name,key=string.match(argv[4],'^route_policy%.([^.]+)%.(.+)$');local rs=copy(cur());find(rs,name)[3][key]=nil;R.staged=rs;return 0,''
    end
    if line=='uci commit route_policy' then if R.staged then R.committed=R.staged;R.staged=nil end;return 0,'' end
    if line=='uci commit network' then if R.net_staged then R.net=R.net_staged;R.net_staged=nil end;return 0,'' end
    if argv[1]=='/usr/bin/rtp2.sh' or argv[1]=='sh' or argv[1]=='ifdown' or argv[1]=='ifup' then return 0,'' end
    return 1,''
  end
  return R
end

local MANAGED={wgclient1='wgclient',ovpnclient2='ovpnclient'}

local function world(opts)
  opts=opts or {}
  local lanes=opts.lanes or 2
  local rows=sections(lanes)
  if opts.start=='jumped' then  -- protocol 2 of lane 1 first and enabled
    local ov=table.remove(rows,3);ov[3].enabled='1';table.insert(rows,2,ov)
  end
  local env=t.env({settings=t.settings({lanes='1',lanes_auto='6010'})})
  local W={R=router(rows),files={},checked={},healthy=opts.healthy~=false,wireguard='wg-0',journal=canon.object({}),lanes=lanes}
  local B=env.backend
  function W.sections()
    local out=canon.array({})
    for i,r in ipairs(W.R.committed) do
      local s=canon.object({['.name']=r[1],['.type']=r[2],['.anonymous']=true})
      for k,v in pairs(r[3]) do s[k]=type(v)=='table' and canon.array(copy(v)) or v end
      out[i]=s
    end
    return out
  end
  B.policy=function() return canon.object({settings=canon.object({}),sections=W.sections()}) end
  B.order=function() local s=W.sections();return identity.policy_order(s,nil),identity.policy_hash(s,nil) end
  B.health=function(id) W.checked[#W.checked+1]=id;if W.health then return W.health(id) end;return W.healthy end
  function W.rows()
    local out={canon.object({['.name']='wgclient1',proto='wgclient',config='peer_3',disabled='0'}),canon.object({['.name']='ovpnclient2',proto='ovpnclient',config='1_2',disabled='0'})}
    for i=1,lanes do
      out[#out+1]=canon.object({['.name']='wgclient'..(i+1),proto='wgclient',config='peer_'..(100+i),disabled='0'})
      out[#out+1]=canon.object({['.name']='ovpnclient'..(i+2),proto='ovpnclient',config='1_'..(200+i),disabled='0'})
    end
    for _,row in ipairs(out) do for k,v in pairs(W.R.net[row['.name']] or {}) do row[k]=v end end
    if W.deleted then local kept={};for _,row in ipairs(out) do if not W.deleted[row['.name']] then kept[#kept+1]=row end end;out=kept end
    return canon.array(out)
  end
  function W.identity(rs,managed)
    local list=canon.array({})
    for i,r in ipairs(rs) do local o=canon.object({});for k,v in pairs(r) do if not ((managed or MANAGED)[r['.name']] and k=='disabled') then o[k]=v end end;list[i]=o end
    return sha(list)
  end
  function W.configs()
    local names=canon.array({});for _,r in ipairs(W.R.committed) do if r[2]=='rule' then names[#names+1]=r[1] end end
    return canon.object({route_policy=canon.sha256(show(W.R.committed)),wireguard=canon.sha256(W.wireguard),ovpnclient=canon.sha256('ov'),
      firewall=sha(canon.array({'static',names})),wireless=canon.sha256('wl'),dhcp=canon.sha256('dhcp'),['gl-dns-v2']=canon.sha256('dns')})
  end
  env.net={network=function() return W.rows() end,identity=function(rs,m) return W.identity(rs,m) end,configs=function() return W.configs() end,
    changed=function(state,observed,skip)
      for name,v in pairs(state.protected) do
        if name~='route_policy' and not (skip and skip[name]) and observed[name]~=v then return true end
      end
      return false
    end,
    static_firewall_digest=function() return canon.sha256('static') end,forget=function() end,client_down=function() return false end}
  -- a crash: the process stops at the crash point; Lua pcall would catch an error, so every effect after it is dropped
  local fs_write=env.run.fs.write_atomic
  env.run.fs.write_atomic=function(p,x) if W.R.dead then return end;return fs_write(p,x) end
  env.lane_io={runtime=env.runtime,persist=env.persist,
    read=function(p) return W.files[p] end,write=function(p,x) if W.R.dead then return true end;W.files[p]=x;return true end,
    exec=function(argv,s)
      if argv[1]=='sh' and (argv[4]=='wg_probe' or argv[4]=='ovpn_probe') then  -- a12-66 (SRV-NOHS): the probe handshake
        W.probes=W.probes or {};W.probes[#W.probes+1]=argv[5]..'/'..argv[6];return W.probe_rc or 0,''
      end
      if W.fail_argv and table.concat(argv,' ')==W.fail_argv then W.fail_argv=nil;return 1,'' end  -- a12-71: one failing step (the undo then passes)
      if argv[1]=='sh' then W.wireguard='wg-'..argv[6];if W.on_provider then W.on_provider(W) end end  -- GL may rewrite wireguard (update_provider_config); W5: and the pair's tunnel
      local rc,out=W.R.exec(argv)
      if W.foreign and table.concat(argv,' ')=='uci commit route_policy' then W.foreign(W.R) end
      return rc,out
    end}
  env.lane_poll=5
  env.run.fs.write_atomic(env.runtime..'/pair-auto-control.json',canon.encode(canon.object({mode='on',revision=env.revision,time=canon.float(env.run.wall()),id=SID,request_source='manual'})))
  -- the session at Start, read fresh
  local order,hash=B.order()
  local s=W.sections();local function rule(name) for i,x in ipairs(s) do if x['.name']==name then return order[i] end end end
  local sel=canon.object({source_rule=rule('pair_wg'),target_rule=rule('pair_ov'),direction='first',generic_rules=canon.array({rule('pair_wg'),rule('pair_ov')}),
    source=canon.object({id='wireguard:peer_3'}),target=canon.object({id='openvpn:1_2'}),order=order})
  local state=canon.object({id=SID,phase='RUNNING',ran=true,started=canon.float(env.run.wall()-1000),revision=env.revision,network_identity=W.identity(W.rows()),
    interfaces=canon.object({wgclient1='wgclient',ovpnclient2='ovpnclient'}),protected=W.configs(),owned=canon.array({}),
    before_flags=canon.object({wgclient1='0',ovpnclient2='0'}),order=copy(order),policy_hash=hash,policy_roles=P.proof(sel),
    selected_policy=canon.object({role='source',order=copy(order),hash=hash,since=canon.float(5)})})
  if opts.journal=='rolled-back' then
    W.journal=canon.object({phase='ROLLED-BACK',tx=string.rep('1',32),hash=hash,before=copy(order),after=P.desired_order(P.proof(sel),order,'target'),
      restored_order=copy(order),source='wireguard:peer_3',target='openvpn:1_2',pair_transition=P.transition(sel,copy(order),'target')})
  elseif opts.journal=='committed' then W.journal=canon.object({phase='COMMITTED',tx=string.rep('2',32)}) end
  T.journal_read=function() return copy(W.journal) end
  T.journal_write=function(e,value) if not W.R.dead then W.journal=copy(value) end end
  pair.save(env,state)
  function W.record() local text=W.files[env.persist..'/'..A.JOURNAL];if text then return canon.decode(text) end;return nil end
  function W.hand_off(kind,lane,now)
    lane=lane or 1
    local wg,ov=6000+10*lane,6001+10*lane
    local row
    if kind=='protocol' then row=canon.object({lane_id=wg,action='protocol',tunnel_id=wg,to_tunnel_id=ov,from=NULL,to=NULL})
    elseif kind=='return' then row=canon.object({lane_id=wg,action='return',tunnel_id=ov,to_tunnel_id=wg,from=NULL,to=NULL})
    else row=canon.object({lane_id=wg,action='server',tunnel_id=wg,to_tunnel_id=NULL,from='10004_'..(100+lane),to='10004_999'}) end
    row.time=canon.float(now or env.run.wall())
    W.files[env.runtime..'/'..A.REQUEST]=canon.encode(row)
  end
  function W.hand_off_row(row) row.time=canon.float(env.run.wall());W.files[env.runtime..'/'..A.REQUEST]=canon.encode(row) end
  -- the checks of every pass: network identity, protected configs, the live order, the selected policy
  function W.pair_sees_nothing(st,name)
    local lo,lh=B.order()
    t.eq(W.identity(W.rows()),st.network_identity,(name or '')..' PAIR-EXTERNAL-NETWORK-CHANGE')
    t.eq(env.net.changed(st,W.configs()),false,(name or '')..' PAIR-EXTERNAL-CONFIG-CHANGE')
    t.eq(P.state_order_matches(st,W.journal,lo,lh),true,(name or '')..' PAIR-EXTERNAL-POLICY-CHANGE')
    t.eq(st.selected_policy.order,lo,name);t.eq(st.selected_policy.hash,lh,name)
    t.eq(st.lane_change,nil,name)
    if W.journal.pair_transition~=nil then
      t.truthy(pcall(P.metadata,W.journal),name)
      t.eq(W.journal.pair_transition.session_order,st.order,name);t.eq(W.journal.hash,st.policy_hash,name)
    end
  end
  return env,W,state
end


return {world=world,sections=sections,show=show,SID=SID,MANAGED=MANAGED}
end
