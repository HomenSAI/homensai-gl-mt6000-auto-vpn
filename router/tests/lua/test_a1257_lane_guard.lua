-- a12-57 W1 (budgets with lane tunnels, identity of the restarted source) and W3 (our VPN-only guard always allows the active pair
-- profile). Python twin: tests/test_a1257_lane_guard.py (the same numbers and the same nft cases).
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/harness.lua')
package.preload['sys']=function() return {} end
local canon=require('canon')
local fake=require('backend_fake')
local backend_mod=require('backend')
local T=require('transaction')
local NOW=1761830400

local function O(t_) return canon.object(t_) end
local function A(t_) return canon.array(t_) end

-- the pair: wg wgclient1 (source), ovpn ovpnclient1 (target); with lanes a constrained rule on wgclient2 stands above them
local function sections(lanes,reserve_first)
  local wg=O({['.name']='cfg0123ab',['.anonymous']=true,['.type']='rule',['.index']=2,enabled='1',killswitch='1',via='wgclient1',via_type='wireguard',
    peer_id='2002',mark='0x1000',tunnel_id='5841',options_in_used='0'})
  local ovpn=O({['.name']='cfg0456cd',['.anonymous']=true,['.type']='rule',['.index']=3,enabled='1',killswitch='1',via='ovpnclient1',via_type='openvpn',
    group_id='40354',client_id='2020',mark='0xb000',tunnel_id='4192',options_in_used='0'})
  local lane=O({['.name']='cfglane01',['.anonymous']=true,['.type']='rule',['.index']=1,enabled='1',killswitch='1',via='wgclient2',via_type='wireguard',
    peer_id='2003',mark='0x2000',tunnel_id='5999',from_type='ip',['from']='192.168.8.50',options_in_used='0'})
  local rows={O({['.name']='global',['.anonymous']=false,['.type']='policy',enabled='1'}),O({['.name']='default',['.anonymous']=false,['.type']='default',enabled='0'})}
  if lanes then rows[#rows+1]=lane end
  if reserve_first then rows[#rows+1]=ovpn;rows[#rows+1]=wg else rows[#rows+1]=wg;rows[#rows+1]=ovpn end
  return A(rows)
end
local function policy_text(lanes,reserve_first)
  return canon.encode(O({sections=sections(lanes,reserve_first),settings=O({plan_source='wireguard:peer_2002',plan_target='openvpn:40354_2020',
    native_order_direction='first',terms_version=require('terms'),interval='10'}),firewall_defaults=A({}),hnat_enable='0',ipv6='0',lan='br-lan',
    firewall_include=O({path='/usr/bin/rtp2.sh',type='script',reload='0'})}))..'\n'
end
local INVENTORY=canon.encode(O({profiles=A({
  O({id='wireguard:peer_2002',section='peer_2002',protocol='wireguard',name='WG',interface='wgclient1',vendor_tunnel_id='wireguard:wgclient1',administrative_state='enabled'}),
  O({id='openvpn:40354_2020',section='40354_2020',protocol='openvpn',name='OV',interface='ovpnclient1',vendor_tunnel_id='openvpn:ovpnclient1',administrative_state='enabled'}),
  O({id='wireguard:peer_2003',section='peer_2003',protocol='wireguard',name='WG2',interface='wgclient2',vendor_tunnel_id='wireguard:wgclient2',administrative_state='enabled'})}),
  servers=A({}),settings=O({history_days=5}),native_candidates=O({}),wan_interfaces=A({'wan'})}))

local function world(lanes,reserve_first,wg_up,lane_up)
  return {wall=NOW,clock=1000,runtime='/run/hv',files={['/etc/glversion']='4.11.0\n'},dirs={['/var/run']={},['/proc']={}},
    ubus={['system board']=O({board_name='glinet,gl-mt6000'}),
          ['network.interface.wgclient1 status']=wg_up and O({up=true,l3_device='wgclient1'}) or O({up=false}),
          ['network.interface.ovpnclient1 status']=O({up=true,l3_device='ovpnclient1'}),
          ['network.interface.wgclient2 status']=(lane_up==false) and O({up=false}) or O({up=true,l3_device='wgclient2'})},
    commands={['nft --version']={rc=0,out='nftables\n'}},scripts={['/usr/lib/homensai-vpn/native_policy.lua']=policy_text(lanes,reserve_first),
      ['/usr/lib/homensai-vpn/inventory.lua']=INVENTORY},chunks={},mtimes={}}
end
local function backend(w)
  local sys=fake.new(w)
  local B=backend_mod.new(sys)
  local env={run={wall=sys.wall,clock=sys.clock,lock=function(fn) return fn() end,require_revision=function() end,fenced=function(r,fn) return fn() end,
    fs={read=function(p) return w.files[p] end}},runtime='/run/hv',persist='/etc/hv',stop=function() return false end,sleep=function() end}
  B.bind(env);env.backend=B
  return B,sys,env
end

-- our guard table as nft keeps it (a small model of test_backend.lua's nft_model: VPN-only and full rules, no timed sets needed here)
local function nft_model(w)
  local k={tbl=nil}
  function k.text()
    local out={'table inet homensai_vpn_guard {','\tchain forward {\n\t\ttype filter hook forward priority -310; policy accept;'}
    for _,r in ipairs(k.tbl.rules) do
      local oif=''
      if r.oifs then
        local q={};for i,d in ipairs(r.oifs) do q[i]='"'..d..'"' end;oif='oifname != { '..table.concat(q,', ')..' } '
      end
      out[#out+1]='\t\tiifname '..r.iif..' '..(r.six and 'meta nfproto ipv6 ' or '')..oif..'drop comment "'..r.comment..'"'
    end
    out[#out+1]='\t}\n}'
    return table.concat(out,'\n')..'\n'
  end
  function k.apply(text)
    local tbl={rules={}}
    for line in string.gmatch(text,'[^\n]+') do
      local iif,rest=string.match(line,'^%s*iifname (%S+) (.*)$')
      if iif then
        local r={iif=iif,six=string.find(rest,'meta nfproto ipv6',1,true)~=nil,comment=string.match(rest,'comment "([^"]+)"')}
        local s=string.match(rest,'oifname != (%b{})')
        if s then r.oifs={};for d in string.gmatch(s,'"([^"]+)"') do r.oifs[#r.oifs+1]=d end end
        tbl.rules[#tbl.rules+1]=r
      end
    end
    k.tbl=tbl;return 0
  end
  -- the invariant: does the guard drop LAN traffic out of this device?
  function k.drops_lan_to(device)
    if k.tbl==nil then return false end
    for _,r in ipairs(k.tbl.rules) do
      if r.iif=='"br-lan"' and not r.six then
        local hit=r.oifs==nil
        if r.oifs then hit=true;for _,d in ipairs(r.oifs) do if d==device then hit=false end end end
        if hit then return true end
      end
    end
    return false
  end
  w.handler=function(argv)
    if argv[1]~='nft' then return nil end
    if argv[2]=='list' then if k.tbl then return 0,k.text() end;return 1,'' end
    if argv[2]=='-c' then return 0,'' end
    if argv[2]=='-f' then return k.apply(w.files[argv[3]] or '') end
    if argv[2]=='delete' then k.tbl=nil;return 0,'' end
  end
  return k
end

-- W1: the budgets
t.test('W1 lane_budget: the pair numbers without lane tunnels, +10 s per lane tunnel (at most 3) with them',function()
  local function row(...) return table.concat({...},',') end
  t.eq(row(T.lane_budget(0)),'45,20,20,0','no lane tunnel: the budgets of the two-tunnel pair')
  t.eq(row(T.lane_budget(1)),'55,30,40,40','1: rtp 55, quiet 30, verify 40, deadline +40')
  t.eq(row(T.lane_budget(2)),'65,40,60,80','2')
  t.eq(row(T.lane_budget(3)),'75,50,60,100','3: verify capped at 60')
  t.eq(row(T.lane_budget(9)),row(T.lane_budget(3)),'at most 3 lane tunnels count')
  t.eq(T.lane_budget(3)>0 and select(4,T.lane_budget(3))<=T.LANE_EXTRA_MAX,true)
  t.eq(row(T.budget_of({backend={}})),'45,20,20,0','a backend without a lane view: the plain numbers')
end)

t.test('W1 backend.lane_budget counts the tunnels of the lane rules above the pair only',function()
  local B=backend(world(false,false,true));t.eq(table.concat({B.lane_budget()},','),'45,20,20,0','no lanes')
  local B2=backend(world(true,false,true));t.eq(table.concat({B2.lane_budget()},','),'55,30,40,40','one lane tunnel (wgclient2)')
end)

-- W1c: the restarted source
t.test('W1c source_restarted_only: only the source generation / binding differs, the target must be the same',function()
  local w=world(true,false,true);local B=backend(w)
  local function sel(gen,ifindex,tgen)
    local function row(id,iface,g,idx) return O({id=id,protocol=id:match('^(%a+)'),interface=iface,vendor_tunnel_id=(id:match('^(%a+)')=='wireguard' and 'wireguard:' or 'openvpn:')..iface,
      vendor_generation=g,kernel_binding=O({code=canon.null,device=iface,mark='0x1000',table='1',ifindex=idx})}) end
    return O({source=row('wireguard:peer_2002','wgclient1',gen,ifindex),target=row('openvpn:40354_2020','ovpnclient1',tgen,9)})
  end
  local identity=require('identity')
  local function ident(s)
    local proof=O({})
    for _,role in ipairs({'source','target'}) do proof[role]=O({profile=identity.profile_identity(s[role]) or canon.null,kernel=s[role].kernel_binding}) end
    return B.digest(proof)
  end
  local old=sel(string.rep('a',32),4,string.rep('c',32))
  old.vendor_identity=ident(old)
  local restarted=sel(string.rep('b',32),11,string.rep('c',32))
  restarted.vendor_identity=ident(restarted)
  t.eq(B.source_restarted_only(restarted,old),true,'the failed source was restarted by GL: new generation, new ifindex')
  local target_changed=sel(string.rep('b',32),11,string.rep('d',32));target_changed.vendor_identity=ident(target_changed)
  t.eq(B.source_restarted_only(target_changed,old),false,'a changed target is never tolerated')
  local other=sel(string.rep('b',32),11,string.rep('c',32));other.source.interface='wgclient9';other.vendor_identity=ident(other)
  t.eq(B.source_restarted_only(other,old),false,'another interface is another profile')
end)

-- W3: the guard
t.test('W3 a VPN-only guard built while the failed source is down still allows it (lane rules above the pair)',function()
  local w=world(true,false,false);local B=backend(w);local k=nft_model(w)
  t.eq(table.concat(B.devices(),','),'ovpnclient1,wgclient2','the failed source is not among the up devices')
  t.eq(B.active_pair_device(),'wgclient1','the active profile: the pair rule that stands first')
  B.guard(B.devices())
  t.eq(k.drops_lan_to('wgclient1'),false,'the active profile is allowed')
  t.eq(k.drops_lan_to('ovpnclient1') or k.drops_lan_to('wgclient2'),false)
  t.eq(k.drops_lan_to('eth1'),true,'LAN to WAN stays dropped')
end)

t.test('W3 INVARIANT: an old guard without the active profile is repaired in the OBSERVING pass',function()
  local w=world(true,false,true);local B=backend(w);local k=nft_model(w)
  -- the guard of the failed transaction: VPN-only on {ovpnclient1, ovpnclient2}, no wgclient1
  k.tbl={rules={{iif='"br-lan"',six=true,comment='homensai-owned-guard'},{iif='"br-lan"',oifs={'ovpnclient1','ovpnclient2'},comment='homensai-owned-guard'}}}
  t.eq(k.drops_lan_to('wgclient1'),true,'the dead LAN of W3')
  t.truthy(B.guard_repair())
  t.eq(k.drops_lan_to('wgclient1'),false,'OBSERVING on wgclient1: our guard does not drop its traffic')
  t.eq(k.drops_lan_to('ovpnclient2'),false,'the former devices stay')
  t.eq(k.drops_lan_to('eth1'),true)
  t.eq(B.guard_repair(),false,'nothing to do the second time')
end)

t.test('W3 the active profile follows the policy order (reserve first: the reserve device)',function()
  local B=backend(world(true,true,true))
  t.eq(B.active_pair_device(),'ovpnclient1')
end)

t.test('W3 without lane rules nothing changes: no extra device, no repair',function()
  local w=world(false,false,false);local B=backend(w);local k=nft_model(w)
  t.eq(B.active_pair_device(),nil)
  B.guard(B.devices())
  t.eq(k.drops_lan_to('wgclient1'),true,'the pair without lanes: exactly the up devices as before')
  t.eq(B.guard_repair(),false)
end)

t.test('W3b a VPN-only guard built while the lane is down still allows it',function()
  local w=world(true,false,false,false);local B=backend(w);local k=nft_model(w)
  t.eq(table.concat(B.devices(),','),'ovpnclient1','only the target is up')
  t.eq(table.concat(B.lane_devices(),','),'wgclient2')
  B.guard(B.devices())
  t.eq(k.drops_lan_to('wgclient2'),false,'the lane tunnel is allowed although it was down')
  t.eq(k.drops_lan_to('wgclient1') or k.drops_lan_to('ovpnclient1'),false)
  t.eq(k.drops_lan_to('eth1'),true,'still a VPN-only guard')
end)

t.test('W3b repair adds a missing lane interface',function()
  local w=world(true,false,true);local B=backend(w);local k=nft_model(w)
  k.tbl={rules={{iif='"br-lan"',six=true,comment='homensai-owned-guard'},{iif='"br-lan"',oifs={'wgclient1','ovpnclient1','ovpnclient2'},comment='homensai-owned-guard'}}}
  t.eq(k.drops_lan_to('wgclient2'),true,'the dead lane sites of W3b')
  t.truthy(B.guard_repair())
  t.eq(k.drops_lan_to('wgclient2'),false)
  t.eq(k.drops_lan_to('ovpnclient2'),false,'the former devices stay')
  t.eq(k.drops_lan_to('eth1'),true)
  t.eq(B.guard_repair(),false,'nothing to do the second time')
end)

t.test('W3b no lane rules unchanged',function()
  local w=world(false,false,false,false);local B=backend(w);local k=nft_model(w)
  t.eq(#B.lane_devices(),0);t.eq(#B.guard_extras(),0)
  B.guard(B.devices())
  t.eq(k.drops_lan_to('wgclient1') and k.drops_lan_to('wgclient2'),true,'exactly the up devices as before')
end)

t.test('W3b Nano X1/X3: no lane device keeps the active pair device; a disabled pair rule does not hide lanes',function()
  local w=world(true,false,false,false)
  w.scripts['/usr/lib/homensai-vpn/native_policy.lua']=(policy_text(true,false):gsub('"via":"wgclient2"','"via":"wan"'))
  local B2=backend(w)
  t.eq(#B2.lane_devices(),0);t.eq(table.concat(B2.guard_extras(),','),'wgclient1','W3 behaviour kept')
  local w3=world(true,false,false,false)
  w3.scripts['/usr/lib/homensai-vpn/native_policy.lua']=(policy_text(true,false):gsub('"via":"wgclient1"','"via":"x1"'):gsub('"via":"ovpnclient1"','"via":"x2"'))
  local B3=backend(w3);t.eq(table.concat(B3.lane_devices(),','),'wgclient2','pair rules not found: the lane still counts')
end)

t.test('a12-65 F3: lanes from the configuration - disabled or below the pair still count; a non-tunnel via or device never',function()
  local off=canon.decode(policy_text(true,false))
  for _,s in ipairs(off.sections) do if s.via=='wgclient2' then s.enabled='0' end end
  local w=world(true,false,false,false)
  w.scripts['/usr/lib/homensai-vpn/native_policy.lua']=canon.encode(off)
  local B=backend(w);t.eq(table.concat(B.lane_devices(),','),'wgclient2','a disabled lane rule is part of the configuration')
  local text=canon.decode(policy_text(true,false))
  local lane
  for i,s in ipairs(text.sections) do if s.via=='wgclient2' then lane=table.remove(text.sections,i);break end end
  text.sections[#text.sections+1]=lane
  local w2=world(true,false,false,false);w2.scripts['/usr/lib/homensai-vpn/native_policy.lua']=canon.encode(text)
  t.eq(table.concat(backend(w2).lane_devices(),','),'wgclient2','a lane rule below the pair still counts')
  local B3=backend(world(true,false,false,false))
  t.eq(B3.vpn_device('br-lan','wgclient2'),'wgclient2');t.eq(B3.vpn_device('tun0','x'),'tun0');t.eq(B3.vpn_device(nil,'x'),'x')
  t.eq(B3.vpn_device('ovpnclient12','x'),'ovpnclient12');t.eq(B3.vpn_device('eth0','ovpnclient1'),'ovpnclient1')
end)

t.test('a12-65 F3: the paced repair runs at most every GUARD_REPAIR_SECONDS and never raises',function()
  local B=backend(world(true,false,true))
  local n=0
  B.guard_repair=function() n=n+1;return {'wgclient2'} end
  t.truthy(B.guard_repair_paced());t.eq(B.guard_repair_paced(),false);t.eq(n,1)
  B.guard_repaired_at=B.guard_repaired_at-31;t.truthy(B.guard_repair_paced());t.eq(n,2)
  B.guard_repair=function() error('nft') end;B.guard_repaired_at=nil
  t.eq(B.guard_repair_paced(),false)
end)

t.test('W3 a full block is not narrowed by the repair',function()
  local w=world(true,false,true);local B=backend(w);local k=nft_model(w)
  k.tbl={rules={{iif='@blocked_lan_12345678',comment='homensai-owned-guard-12345678'}}}
  t.eq(B.guard_repair(),false)
end)

-- W1 pair-only: the source re-resolved by GL during the switch (cases shared with test_a1257_lane_guard.py)
t.test('W1 resolve_pair leaving: the settling / rebound failed source does not block; the target does',function()
  local function read_file(path) local f=assert(io.open(path,'rb'));local text=f:read('*a');f:close();return text end
  local DATA=canon.decode(read_file(t.here..'/../source_leaving_cases.json'))
  local D=require('diagnosis')
  local function shape(pair)
    local c=pair.coordination
    local src=pair.source
    return table.concat({c.code,c.state,(src~=nil and src~=canon.null) and src.id or 'nil'},'|')
  end
  local function want(a) return table.concat({a[1],a[2],a[3]==canon.null and 'nil' or a[3]},'|') end
  for _,case in ipairs(DATA.cases) do
    t.eq(shape(D.resolve_pair(case.status,DATA.settings,DATA.now,30,30)),want(case.strict),case.name..' (strict)')
    t.eq(shape(D.resolve_pair(case.status,DATA.settings,DATA.now,30,30,nil,true)),want(case.leaving),case.name..' (leaving)')
  end
end)

t.run()
