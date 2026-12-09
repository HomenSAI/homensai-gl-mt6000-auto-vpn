-- backend.lua with a fake router (backend_fake.lua): caches answer only for unchanged reads, writes go through
-- write_command with the facts recovery needs, the guard, the probe bridge and the negative health memo,
-- recovery.record_step, the env wiring. The same-as-Python checks are in tests/test_lua_backend.py.
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/harness.lua')
package.preload['sys']=function() return {} end
local canon=require('canon')
local fake=require('backend_fake')
local backend_mod=require('backend')
local identity=require('identity')
local platform=require('platform')
local recovery=require('recovery')
local NOW=1761830400

local function O(t_) return canon.object(t_) end
local function A(t_) return canon.array(t_) end
local function sections(reserve_first)
  local wg=O({['.name']='cfg0123ab',['.anonymous']=true,['.type']='rule',['.index']=2,enabled='1',killswitch='1',via='wgclient1',via_type='wireguard',
    peer_id='2002',mark='0x1000',tunnel_id='5841',options_in_used='0'})
  local ovpn=O({['.name']='cfg0456cd',['.anonymous']=true,['.type']='rule',['.index']=3,enabled='1',killswitch='1',via='ovpnclient2',via_type='openvpn',
    group_id='40354',client_id='2020',mark='0xb000',tunnel_id='4192',options_in_used='0'})
  local rows={O({['.name']='global',['.anonymous']=false,['.type']='policy',enabled='1'}),O({['.name']='default',['.anonymous']=false,['.type']='default',enabled='0'})}
  if reserve_first then rows[3]=ovpn;rows[4]=wg else rows[3]=wg;rows[4]=ovpn end
  rows[5]=O({['.name']='gl_process_vpn',['.anonymous']=false,['.type']='rule_process',enabled='1',from_type='process_gid',via=reserve_first and 'ovpnclient2' or 'wgclient1',
    mark=reserve_first and '0xb000' or '0x1000',tunnel_id='10100'})
  return A(rows)
end
local function policy_text(reserve_first)
  return canon.encode(O({sections=sections(reserve_first),settings=O({plan_source='wireguard:peer_2002',plan_target='openvpn:40354_2020',
    native_order_direction='first',terms_version=require('terms'),interval='10'}),firewall_defaults=A({}),hnat_enable='0',ipv6='0',lan='br-lan',
    firewall_include=O({path='/usr/bin/rtp2.sh',type='script',reload='0'})}))..'\n'
end
local INVENTORY=canon.encode(O({profiles=A({
  O({id='wireguard:peer_2002',section='peer_2002',protocol='wireguard',name='WG',interface='wgclient1',vendor_tunnel_id='wireguard:wgclient1',administrative_state='enabled'}),
  O({id='openvpn:40354_2020',section='40354_2020',protocol='openvpn',name='OV',interface='ovpnclient2',vendor_tunnel_id='openvpn:ovpnclient2',administrative_state='enabled'})}),
  servers=A({}),settings=O({history_days=5}),native_candidates=O({}),wan_interfaces=A({'wan'})}))

local function world()
  local w={wall=NOW,clock=1000,runtime='/run/hv',files={['/etc/glversion']='4.11.0\n'},dirs={['/var/run']={},['/proc']={}},
    ubus={['system board']=O({board_name='glinet,gl-mt6000'}),['network.interface.wgclient1 status']=O({up=true,l3_device='wgclient1'}),
          ['network.interface.ovpnclient2 status']=O({up=true,l3_device='ovpnclient2'})},
    commands={['nft --version']={rc=0,out='nftables\n'}},scripts={['/usr/lib/homensai-vpn/native_policy.lua']=policy_text(false),
      ['/usr/lib/homensai-vpn/inventory.lua']=INVENTORY},chunks={},mtimes={}}
  return w
end
local function backend(w)
  local sys=fake.new(w)
  local B=backend_mod.new(sys)
  local locks=0
  local env={run={wall=sys.wall,clock=sys.clock,lock=function(fn) locks=locks+1;return fn() end,require_revision=function(r) if r~=string.rep('7',32) then error(setmetatable({code='CLIENT-STOP'},require('auto_control').Refused),0) end end,
    fenced=function(r,fn) return fn() end,fs={read=function(p) return w.files[p] end}},runtime='/run/hv',persist='/etc/hv',stop=function() return false end,sleep=function() end}
  B.bind(env);env.backend=B
  B.acceleration=function() return O({loaded=A({}),hnat_runtime='disabled'}) end
  return B,sys,env
end

t.test('policy/inventory/order are read once while their UCI files are unchanged; a delta write is seen at once',function()
  local w=world();local B,sys=backend(w)
  local o1,h1=B.order();local o2,h2=B.order();B.policy();B.inventory();B.inventory()
  t.eq(sys.calls['script:/usr/lib/homensai-vpn/native_policy.lua'],1,'policy script once')
  t.eq(sys.calls['script:/usr/lib/homensai-vpn/inventory.lua'],1,'inventory script once')
  t.eq(h1,h2);t.eq(#o1,5)
  -- an uncommitted `uci reorder` writes /tmp/.uci/route_policy: the next read must see it
  w.files['/tmp/.uci/route_policy']="route_policy.cfg0456cd='rule'\n";w.scripts['/usr/lib/homensai-vpn/native_policy.lua']=policy_text(true)
  local o3,h3=B.order()
  t.eq(sys.calls['script:/usr/lib/homensai-vpn/native_policy.lua'],2,'re-read after the delta changed')
  t.eq(o3[3],o1[4],'moved');t.truthy(h3~=h1,'the process binding follows the first rule: another hash')
end)

t.test('policy() hands out copies: a caller cannot change the cached data',function()
  local B=backend(world())
  local d=B.policy();d.sections[1].enabled='0';d.settings.terms_version='x'
  local again=B.policy()
  t.eq(again.sections[1].enabled,'1');t.eq(again.settings.terms_version,require('terms'))
  t.eq(B.history_days(),5)
end)

t.test('the idle tick costs reads, not processes: the second diagnostic starts no script, no hash and no route lookup',function()
  local w=world()
  w.ubus['system board']=O({board_name='glinet,gl-mt6000'})
  local B,sys=backend(w)
  B.diagnostic()
  local before={}
  for k,v in pairs(sys.calls) do before[k]=v end
  B.diagnostic();B.diagnostic()
  local function grew(name) return (sys.calls[name] or 0)-(before[name] or 0) end
  t.eq(grew('script:/usr/lib/homensai-vpn/native_policy.lua'),0)
  t.eq(grew('script:/usr/lib/homensai-vpn/inventory.lua'),0)
  t.eq(grew('ubus:system'),0,'board read once per process')
  t.eq(grew('exec:nft'),0,'nft --version once per process')
end)

t.test('a vendor lock is the VENDOR-WORKER-BUSY blocker, whatever its holder: no observation takes it away',function()
  local function blockers(change)
    local w=world()
    w.ubus['system board']=O({board_name='glinet,gl-mt6000'})
    change(w)
    local B=backend(w)
    local found=B.diagnostic()
    local busy=false
    for _,code in ipairs(found) do if code=='VENDOR-WORKER-BUSY' then busy=true end end
    return busy,B
  end
  t.eq((blockers(function() end)),false,'no lock')
  local busy,B=blockers(function(w) w.files[platform.RTP_LOCK]='24680\n' end)
  t.eq(busy,true,'the rtp2 file of a dead holder')
  local row=B.vendor_busy_seen(false)
  t.eq(row.kind,'rtp-lock-dead');t.eq(row.pid,24680)
  t.eq((B.diagnostic()),B.diagnostic(),'reading it changed nothing')
  t.eq((blockers(function(w) w.dirs['/var/run']={'tunnel-switch-1.lock'} end)),true,'a tunnel-switch lock')
end)

t.test('uci reorder: one move per changed index, then one commit; write_command gets the facts record_step checks',function()
  local w=world();local B,sys=backend(w)
  local reordered=false
  w.handler=function(argv)
    if argv[1]=='uci' and argv[2]=='reorder' then
      reordered=true;w.scripts['/usr/lib/homensai-vpn/native_policy.lua']=policy_text(true)
      w.files['/tmp/.uci/route_policy']='x';return 0,''
    end
    if argv[1]=='uci' and argv[2]=='commit' then w.files['/tmp/.uci/route_policy']=nil;return 0,'' end
  end
  -- the process binding is part of the identity; the swap is checked with it
  B.use_process_bindings(O({wgclient1=4096,ovpnclient2=45056}))
  local order=B.order()
  local target=A({order[1],order[2],order[4],order[3],order[5]})
  local writes={}
  B.reorder(target,nil,function(kind,fn,detail) writes[#writes+1]={kind,detail};return fn() end)
  -- the derived gl_process_vpn fields follow the first rule and are outside the identity: same hash, new order
  t.eq(#writes,2)
  t.eq(writes[1][1],'uci');t.eq(writes[1][2].op,'reorder');t.eq(writes[1][2].section,'cfg0456cd');t.eq(writes[1][2].index,2)
  t.eq(writes[2][2].op,'commit')
  t.truthy(reordered)
  local live=B.order()
  t.eq(live[3],order[4])
end)

-- R2-01: a `uci reorder` that never exits is terminated; only a confirmed exit is a plain COMMAND-FAILED, an exit that
-- cannot be established leaves the writer recorded as unresolved so no rollback runs over it
t.test('a hung uci writer: confirmed termination is COMMAND-FAILED, an unconfirmed one is WRITER-UNRESOLVED and blocks rollback',function()
  local function hung_world(terminate)
    local w=world();local B,sys,env=backend(w)
    w.terminate=terminate
    sys.wait=function() return nil end  -- never finishes in time
    B.use_process_bindings(O({wgclient1=4096,ovpnclient2=45056}))
    local order=B.order()
    local target=A({order[1],order[2],order[4],order[3],order[5]})
    local through=function(kind,fn) local r=fn();if type(r)=='function' then r=r() end;return r end
    return w,B,sys,env,target,through
  end
  local w,B,sys,env,target,through=hung_world(true)
  local err=t.raises(B.reorder,target,nil,through)
  t.eq(err.code,'COMMAND-FAILED');t.eq(sys.terminated,1,'the writer was terminated');t.eq(B.writer_unresolved(),false)
  w,B,sys,env,target,through=hung_world(false)
  err=t.raises(B.reorder,target,nil,through)
  t.eq(err.code,'WRITER-UNRESOLVED');t.eq(err.unresolved,true)
  t.truthy(w.files['/run/hv/writer-unresolved'],'the handle is recorded in RAM')
  t.eq(B.writer_unresolved(),true,'still unresolved while no exit status exists')
  local rollback=require('rollback')
  local rerr=t.raises(rollback.rollback,env,O({phase='APPLYING',before=A({}),after=A({}),hash=t.HEX64 or string.rep('a',64)}),'TRANSACTION-FAILED')
  t.eq(rerr.code,'WRITER-UNRESOLVED','no rollback while the writer may still run')
  w.finished=true
  t.eq(B.writer_unresolved(),false,'the exit status appeared: resolved');t.eq(w.files['/run/hv/writer-unresolved'],nil,'marker dropped')
end)

-- R4-01 (night2 N3-regress 2): the writer ownership record is on flash before the writer starts; a RAM marker that
-- could not be saved (RAM full) never reads as 'no unresolved writer'; a record that cannot be written starts nothing
t.test('writer record: written to flash before dispatch, dropped after a confirmed exit, kept while unresolved',function()
  local RECORD='/etc/hv/writer-pending.json'
  local function hung_world(terminate)
    local w=world();local B,sys,env=backend(w)
    w.terminate=terminate
    sys.wait=function() return nil end
    B.use_process_bindings(O({wgclient1=4096,ovpnclient2=45056}))
    local order=B.order()
    local target=A({order[1],order[2],order[4],order[3],order[5]})
    local through=function(kind,fn) local r=fn();if type(r)=='function' then r=r() end;return r end
    return w,B,sys,env,target,through
  end
  -- a normal reorder: the record exists while the command runs and is gone afterwards
  do
    local w=world();local B,sys=backend(w)
    local seen_record=false
    w.handler=function(argv)
      if argv[1]=='uci' and argv[2]=='reorder' then
        seen_record=w.files[RECORD]~=nil;w.scripts['/usr/lib/homensai-vpn/native_policy.lua']=policy_text(true)
        w.files['/tmp/.uci/route_policy']='x';return 0,''
      end
      if argv[1]=='uci' and argv[2]=='commit' then w.files['/tmp/.uci/route_policy']=nil;return 0,'' end
    end
    B.use_process_bindings(O({wgclient1=4096,ovpnclient2=45056}))
    local order=B.order()
    B.reorder(A({order[1],order[2],order[4],order[3],order[5]}),nil,function(kind,fn) local r=fn();if type(r)=='function' then r=r() end;return r end)
    t.truthy(seen_record,'the record was on flash when the uci command ran')
    t.eq(w.files[RECORD],nil,'record dropped after the confirmed exit');t.eq(B.writer_unresolved(),false)
    local atomic=0;for _,row in ipairs(sys.writes) do if row[1]=='atomic' and row[2]==RECORD then atomic=atomic+1 end end
    t.truthy(atomic>=1,'the record went through the durable writer')
  end
  -- flash refuses the record: no command starts
  do
    local w,B,sys,env,target,through=hung_world(true)
    w.atomic_fail=true
    local err=t.raises(B.reorder,target,nil,through)
    t.eq(err.code,'COMMAND-FAILED');t.eq(#sys.spawned,0,'nothing was dispatched');t.eq(B.writer_unresolved(),false)
  end
  -- the RAM marker cannot be saved (RAM full): the flash record alone keeps the writer unresolved
  do
    local w,B,sys,env,target,through=hung_world(false)
    w.private_fail=true
    local err=t.raises(B.reorder,target,nil,through)
    t.eq(err.code,'WRITER-UNRESOLVED')
    t.eq(w.files['/run/hv/writer-unresolved'],nil,'no RAM marker could be written')
    t.truthy(w.files[RECORD],'the flash record is still there')
    t.eq(B.writer_unresolved(),true,'recovery still sees the unresolved writer')
    local rerr=t.raises(require('rollback').rollback,env,O({phase='APPLYING',before=A({}),after=A({}),hash=string.rep('a',64)}),'TRANSACTION-FAILED')
    t.eq(rerr.code,'WRITER-UNRESOLVED')
    w.finished=true
    t.eq(B.writer_unresolved(),false,'the status named by the record appeared: resolved');t.eq(w.files[RECORD],nil,'record dropped')
  end
  -- an unreadable or unparsable record is never 'no writer'; a record of another boot is resolved (no writer survives a reboot)
  do
    local w,B=hung_world(false)
    w.files[RECORD]='{not json'
    t.eq(B.writer_unresolved(),true,'garbage record: unresolved')
    w.files[RECORD]=string.rep('x',70000)
    t.eq(B.writer_unresolved(),true,'oversize record (read refused): unresolved')
    w.files[RECORD]=canon.encode(O({argv=A({'uci','commit'}),status='/run/hv/.spawn-x.status',boot_id='old-boot'}))
    w.files['/proc/sys/kernel/random/boot_id']='new-boot\n'
    t.eq(B.writer_unresolved(),false,'another boot: the writer is gone');t.eq(w.files[RECORD],nil)
    w.files[RECORD]=canon.encode(O({argv=A({'uci','commit'}),status='/run/hv/.spawn-x.status',boot_id='new-boot'}))
    t.eq(B.writer_unresolved(),true,'same boot, no status: unresolved')
  end
end)

t.test('reorder of an unknown identity or an unsafe section name is refused before any write',function()
  local B,sys=backend(world())
  local order=B.order()
  local e=t.raises(B.reorder,A({order[1],order[2],order[3],order[4],'other'}))
  t.eq(e.code,'POLICY-IDENTITY-CHANGED')
  t.eq(sys.calls['exec:uci'],nil)
end)

t.test('guard: VPN-only rules from validated devices, a timed full block with its own release generation',function()
  local w=world();local B,sys=backend(w)
  local installed=false
  w.handler=function(argv)
    if argv[1]~='nft' then return nil end
    if argv[2]=='list' then return installed and 0 or 1,installed and 'comment "homensai-owned-guard"' or '' end
    if argv[2]=='-c' then return 0,'' end
    if argv[2]=='-f' then installed=true;return 0,'' end
    if argv[2]=='delete' then installed=false;return 0,'' end
  end
  B.guard(B.devices())
  t.truthy(installed);t.eq(sys.calls.guard_release,nil,'no release job for the VPN-only guard')
  B.guard()
  t.truthy(w.released and #w.released==8,'release armed for the generation')
  B.unguard();t.truthy(not installed)
  t.eq(t.raises(B.guard,{'br-lan; flush ruleset'}).code,'UNSAFE-GUARD-DEVICE')
  w.handler=function(argv) if argv[1]=='nft' and argv[2]=='list' then return 0,'table inet homensai_vpn_guard { }' end end
  t.eq(t.raises(B.guard_exists).code,'FOREIGN-GUARD-TABLE')
end)

-- a12-23 F1: our guard table as the kernel keeps it - timed set elements expire on the clock, 'nft list' prints like nft (a one-element
-- set without braces), 'nft -f' applies one transaction (a 'delete table' of a missing table aborts it), the release job deletes only
-- its own element. Python twin: test_own_carry.py NftModel
local function nft_time(s) s=math.floor(s);if s>=60 then return string.format('%dm%ds',math.floor(s/60),s%60) end;return s..'s' end
local function nft_model(w)
  local k={clock=0,tbl=nil,scripts={}}
  function k.alive(name) local e=k.tbl and k.tbl.sets[name];return e~=nil and e~=false and k.clock<e end
  function k.text()
    local out={'table inet homensai_vpn_guard {'}
    for name,e in pairs(k.tbl.sets) do
      out[#out+1]='\tset '..name..' {\n\t\ttype ifname\n\t\tflags timeout'
      if e and k.clock<e then out[#out+1]='\t\telements = { "br-lan" timeout '..nft_time(k.tbl.ttl[name])..' expires '..nft_time(e-k.clock)..' }' end
      out[#out+1]='\t}'
    end
    out[#out+1]='\tchain forward {\n\t\ttype filter hook forward priority -310; policy accept;'
    for _,r in ipairs(k.tbl.rules) do
      local oif=''
      if r.oifs then
        if #r.oifs==1 then oif='oifname != "'..r.oifs[1]..'" '
        else local q={};for i,d in ipairs(r.oifs) do q[i]='"'..d..'"' end;oif='oifname != { '..table.concat(q,', ')..' } ' end
      end
      out[#out+1]='\t\tiifname '..r.iif..' '..(r.six and 'meta nfproto ipv6 ' or '')..oif..'drop comment "'..r.comment..'"'
    end
    out[#out+1]='\t}\n}'
    return table.concat(out,'\n')..'\n'
  end
  function k.apply(text)
    k.scripts[#k.scripts+1]=text
    if string.sub(text,1,12)=='delete table' and k.tbl==nil then return 1 end
    local t={sets={},ttl={},rules={}}
    for name,sec in string.gmatch(text,'set (%w+_%w+_%x+) {[^\n]-elements = { "br%-lan" timeout (%d+)s }') do
      t.sets[name]=k.clock+tonumber(sec);t.ttl[name]=tonumber(sec)
    end
    for line in string.gmatch(text,'[^\n]+') do
      local iif,rest=string.match(line,'^%s*iifname (%S+) (.*)$')
      if iif then
        local r={iif=iif,six=string.find(rest,'meta nfproto ipv6',1,true)~=nil,comment=string.match(rest,'comment "([^"]+)"')}
        local s=string.match(rest,'oifname != (%b{})')
        if s then r.oifs={};for d in string.gmatch(s,'"([^"]+)"') do r.oifs[#r.oifs+1]=d end end
        t.rules[#t.rules+1]=r
      end
    end
    k.tbl=t;return 0
  end
  function k.job(generation)  -- the release job at its time: nft delete element inet <table> blocked_lan_<gen> { "br-lan" }
    local name='blocked_lan_'..generation
    if k.tbl==nil or not k.alive(name) then return 1 end
    k.tbl.sets[name]=false;return 0
  end
  function k.forwarded(out,ipv6)
    if k.tbl==nil then return true end
    for _,r in ipairs(k.tbl.rules) do
      local lan=r.iif=='"br-lan"' or (string.sub(r.iif,1,1)=='@' and k.alive(string.sub(r.iif,2)))
      local hit=r.oifs==nil
      if r.oifs then hit=true;for _,d in ipairs(r.oifs) do if d==out then hit=false end end end
      if lan and (not r.six or ipv6) and hit then return false end
    end
    return true
  end
  w.handler=function(argv)
    if argv[1]~='nft' then return nil end
    if argv[2]=='list' then if k.tbl then return 0,k.text() end;return 1,'' end
    if argv[2]=='-c' then return 0,'' end
    if argv[2]=='-f' then return k.apply(w.files[argv[3]] or '') end
  end
  return k
end

t.test('a1223 arm, narrow, fire the job: the narrowed block ends exactly when the full block would have',function()
  -- Python twin: test_own_carry.py GuardNarrowBackendTests
  local w=world();local B,sys=backend(w);local k=nft_model(w)
  k.clock=57;B.guard()  -- the outside-change hold: the full block, its release job at +90 s
  t.eq(B.guard_state(),'full');t.truthy(w.released,'the release job is armed');t.eq(k.forwarded('wgclient1'),false)
  k.clock=68
  local written=B.guard_narrow({'wgclient1','ovpnclient1'})
  t.eq(table.concat(written,','),'ovpnclient1,wgclient1')
  local last=k.scripts[#k.scripts]
  t.truthy(string.find(last,'delete table inet homensai_vpn_guard;\n',1,true)==1,'one transaction, the old table first')
  t.truthy(string.find(last,'narrowed_lan_',1,true));t.truthy(not string.find(last,'blocked_lan_',1,true))
  t.truthy(string.find(last,'"br-lan" timeout 79s',1,true),'the time the full block had left')
  t.eq(sys.calls.guard_release,1,'no job of its own: the kernel timeout ends it')
  local st=B.guard_state();t.eq(st.wgclient1 and st.ovpnclient1,true)
  t.eq(k.forwarded('wgclient1'),true);t.eq(k.forwarded('eth0'),false);t.eq(k.forwarded('wgclient1',true),false)
  k.clock=146;t.eq(k.forwarded('eth0'),false,'still VPN-only before the full block end')
  k.clock=147
  t.eq(k.job(w.released),1,'the old job deletes only its own blocked_lan_ element: a no-op now')
  t.truthy(k.tbl~=nil,'it never deletes the table')
  t.eq(k.forwarded('eth0'),true,'the narrowed block ended exactly when the full block would have')
  t.eq(B.guard_state(),nil,'an expired table is inert');t.eq(B.guard_narrow({'wgclient1'}),false)
end)

t.test('a1223 an expired full block is not narrowed; a permanent VPN-only guard is extended and stays permanent',function()
  local w=world();local B=backend(w);local k=nft_model(w)
  k.clock=0;B.guard();k.clock=95
  t.eq(B.guard_state(),nil);t.eq(B.guard_narrow({'wgclient1'}),false);t.eq(#k.scripts,1)
  B.guard({'wgclient1'})
  local st=B.guard_state();t.eq(st.wgclient1,true,'nft prints a one-element set without braces')
  t.eq(B.guard_narrow({'wgclient1'}),false,'already covered: nothing written')
  t.eq(table.concat(B.guard_narrow({'ovpnclient1'}),','),'ovpnclient1,wgclient1')
  local last=k.scripts[#k.scripts]
  t.truthy(not string.find(last,'narrowed_lan_',1,true))
  t.truthy(string.find(last,'iifname "br-lan" oifname != { "ovpnclient1", "wgclient1" } drop',1,true))
  k.clock=10000;t.eq(k.forwarded('eth0'),false,'permanent until Start or Stop, as before')
end)

-- a12-41 (plug a1239 stage B 8143: the guard re-created twice in 4 s while GL reloaded its firewall). Python:
-- test_own_carry.GuardNarrowBackendTests.test_a1241_the_same_permanent_guard_is_not_rewritten
t.test('a1241 the same permanent guard is not rewritten; other devices, timed and narrowed guards are',function()
  local w=world();local B=backend(w);local k=nft_model(w)
  B.guard({'wgclient1','ovpnclient1'});t.eq(#k.scripts,1)
  B.guard({'ovpnclient1','wgclient1'});B.guard({'wgclient1','ovpnclient1'},string.rep('7',32))
  t.eq(#k.scripts,1,'the same guard: nothing written')
  B.guard({'wgclient1'});t.eq(#k.scripts,2,'other devices: written')
  B.guard();t.eq(#k.scripts,3,'the full block: written')
  B.guard({'wgclient1'});t.eq(#k.scripts,4,'from the full block to VPN-only: written')
  k.clock=0;B.guard();B.guard_narrow({'wgclient1'},string.rep('7',32));local count=#k.scripts
  B.guard({'wgclient1'});t.eq(#k.scripts,count+1,'a narrowed (timed) guard becomes permanent: written')
  t.eq(k.forwarded('eth0'),false);t.eq(k.forwarded('wgclient1'),true)
end)

t.test('a1223 no guard or a stale revision writes nothing',function()
  local w=world();local B=backend(w);local k=nft_model(w)
  t.eq(B.guard_narrow({'wgclient1'}),false)
  t.eq(t.raises(B.guard,{'wgclient1'},nil,true).code,'GUARD-INSTALL-FAILED')
  t.eq(B.guard_narrow({}),false);t.eq(#k.scripts,0);t.eq(k.tbl,nil)
  B.guard()
  t.eq(t.raises(B.guard_narrow,{'wgclient1'},string.rep('8',32)).code,'CLIENT-STOP','a Stop rotated the revision: refused under the lock')
  t.eq(B.guard_state(),'full','the block is unchanged')
  t.eq(table.concat(B.guard_narrow({'wgclient1'},string.rep('7',32)),','),'wgclient1','the current revision: dispatched under the lock')
end)

t.test('guard with a control revision is dispatched under the lock and fails closed on Stop',function()
  local w=world();local B,sys,env=backend(w)
  w.handler=function(argv) if argv[1]=='nft' then return argv[2]=='list' and 1 or 0,'' end end
  local e=t.raises(B.guard,{'wgclient1'},string.rep('8',32))
  t.eq(e.code,'CLIENT-STOP')
end)

t.test('probe bridge: one Python process per health check; a negative answer is reused for 10 s, a positive never',function()
  local w=world();local B,sys=backend(w)
  local healthy=false
  w.handler=function(argv)
    if argv[1]=='python3' then
      return 0,canon.encode(O({id='x',code=healthy and canon.null or 'VPN-003',dns_ok=healthy,https_success=healthy and 2 or 0}))..'\n'
    end
  end
  t.eq(B.health('wireguard:peer_2002'),false)
  t.eq(B.health('wireguard:peer_2002'),false)
  t.eq(sys.calls['exec:python3'],1,'memo within 10 s')
  healthy=true;w.clock=w.clock+11
  t.eq(B.health('wireguard:peer_2002'),true)
  t.eq(B.health('wireguard:peer_2002'),true)
  t.eq(sys.calls['exec:python3'],3,'a positive answer is never reused')
  -- the steady manual hold may reuse a positive answer for `reuse` seconds; a negative one ends the reuse
  t.eq(B.health('wireguard:peer_2002',30),true)
  t.eq(sys.calls['exec:python3'],3,'reused by the hold')
  w.clock=w.clock+31
  t.eq(B.health('wireguard:peer_2002',30),true)
  t.eq(sys.calls['exec:python3'],4,'older than the reuse window: live again')
  healthy=false;w.clock=w.clock+31
  t.eq(B.health('wireguard:peer_2002',30),false)
  healthy=true;w.clock=w.clock+11
  t.eq(B.health('wireguard:peer_2002',30),true)
  t.eq(sys.calls['exec:python3'],6,'after a failure the next answer is live')
  t.eq(B.health('unknown:x'),false)
  -- F-40: the remembered answer belongs to one channel generation; a rebound channel is probed afresh
  w.clock=w.clock+31;healthy=true
  t.eq(B.health('wireguard:peer_2002',30),true)
  local before=sys.calls['exec:python3']
  local rebound=canon.decode(INVENTORY);rebound.profiles[1].vendor_tunnel_id='wireguard:wgclient9';rebound.profiles[1].interface='wgclient9'
  w.scripts['/usr/lib/homensai-vpn/inventory.lua']=canon.encode(rebound);B.invalidate()
  healthy=false
  t.eq(B.health('wireguard:peer_2002',30),false,'a rebound channel does not inherit the old healthy result')
  t.eq(sys.calls['exec:python3'],before+1,'probed afresh')
  w.scripts['/usr/lib/homensai-vpn/inventory.lua']=INVENTORY;B.invalidate();healthy=true
  t.eq(B.health('wireguard:peer_2002'),true,'nor a former failure inside the 10 s window')
  t.eq(sys.calls['exec:python3'],before+2)
  t.truthy(B.health_key('wireguard:peer_2002',rebound.profiles[1])~=B.health_key('wireguard:peer_2002',canon.decode(INVENTORY).profiles[1]))
  t.eq(B.health('wireguard:peer_2002',30),true);t.eq(sys.calls['exec:python3'],before+2,'same generation: reused by the hold')
  B.process_bindings=O({['wireguard:peer_2002']=O({pid=4242})})
  t.eq(B.health('wireguard:peer_2002',30),true);t.eq(sys.calls['exec:python3'],before+3,'a changed process binding is a new generation')
  B.process_bindings=nil
  w.handler=function(argv) if argv[1]=='python3' then return 0,'{"code":"EXIT-TRACE-FAILED"}\n' end end
  t.eq(t.raises(B.trace,O({id='wireguard:peer_2002'})).code,'EXIT-TRACE-FAILED')
  w.handler=function(argv) if argv[1]=='python3' then return 0,'{"exit":"198.51.100.7"}\n' end end
  t.eq(B.trace(O({id='wireguard:peer_2002'})),'198.51.100.7')
end)

t.test('clear_native_options never overwrites pending foreign changes',function()
  local w=world();local B,sys=backend(w)
  w.commands['uci -q changes homensai_vpn']={rc=0,out="homensai_vpn.main.x='1'\n"}
  t.eq(B.clear_native_options(),false)
  w.commands['uci -q changes homensai_vpn']={rc=0,out=''}
  w.commands['uci -q batch']={rc=0,out=''}
  t.eq(B.clear_native_options(),true)
end)

t.test('apply on a non-MT3000 board: process binding CAS, then rtp2.sh dispatched through write_command',function()
  local w=world()
  w.scripts['/usr/lib/homensai-vpn/native_policy.lua']=policy_text(false)
  local B,sys=backend(w)
  B.use_process_bindings(O({wgclient1=4096,ovpnclient2=45056}))
  w.commands['/usr/bin/rtp2.sh not_reload_network']={rc=0,out=''}
  local kinds={}
  B.apply(function(kind,fn,detail) kinds[#kinds+1]=kind;local r=fn();if type(r)=='function' then r=r() end;return r end)
  t.eq(kinds,{'rtp'},'already applied: no CAS write')
  t.eq(sys.spawned[1],'/usr/bin/rtp2.sh not_reload_network')
  w.commands['/usr/bin/rtp2.sh not_reload_network']={rc=1,out=''}
  t.eq(t.raises(B.apply,function(kind,fn) local r=fn();if type(r)=='function' then r=r() end;return r end).code,'COMMAND-FAILED')
end)

t.test('apply: LAN DNS follows the first ROUTE_POLICY jump; follow() needs this pass verified attestation',function()
  local dm=require('dns_mark')
  local root=os.tmpname();os.remove(root)
  assert(os.execute("mkdir -p '"..root.."/rule5841' '"..root.."/rule4192'"))
  local function put(path,text) local f=assert(io.open(path,'wb'));f:write(text);f:close() end
  local function get(path) local f=assert(io.open(path,'rb'));local s=f:read('*a');f:close();return s end
  put(root..'/dump','Rule 5841: Mark: 0x1000\nRule 4192: Mark: 0xb000\n')
  put(root..'/rule5841/mark','0x1000\n');put(root..'/rule4192/mark','0xb000\n')
  local saved_root=dm.ROOT;dm.ROOT=root
  local ok,err=pcall(function()
    local w=world()
    local B=backend(w)
    B.use_process_bindings(O({wgclient1=4096,ovpnclient2=45056}))
    w.commands['/usr/bin/rtp2.sh not_reload_network']={rc=0,out=''}
    local mangle=table.concat({'*mangle',':PREROUTING ACCEPT [0:0]',':ROUTE_POLICY - [0:0]',':TUNNEL4192_ROUTE_POLICY - [0:0]',
      ':TUNNEL5841_ROUTE_POLICY - [0:0]',
      '-A ROUTE_POLICY -m addrtype ! --dst-type LOCAL -j TUNNEL4192_ROUTE_POLICY',
      '-A ROUTE_POLICY -m addrtype ! --dst-type LOCAL -j TUNNEL5841_ROUTE_POLICY',
      '-A TUNNEL4192_ROUTE_POLICY -m mark --mark 0x0/0xf000 -j MARK --set-xmark 0xb000/0xf000',
      '-A TUNNEL5841_ROUTE_POLICY -m mark --mark 0x0/0xf000 -j MARK --set-xmark 0x1000/0xf000','COMMIT',''},'\n')
    w.commands['iptables-save -t mangle']={rc=0,out=mangle}
    B.apply(function(kind,fn) local r=fn();if type(r)=='function' then r=r() end;return r end)
    t.eq({B.dns_mark.active,B.dns_mark.verified,B.dns_mark.written},{'0xb000',true,1})
    t.eq({get(root..'/rule5841/mark'),get(root..'/rule4192/mark')},{'0xb000\n','0xb000\n'})
    t.eq(B.dns_mark_follow(),nil,'no verified attestation in this pass: nothing written')
    w.commands['iptables-save -t mangle']={rc=1,out=''}
    B.invalidate()
    t.eq(B.dns_mark_sync().code,'DNS-MARK-UNVERIFIED','an unreadable kernel graph is reported, never raised')
  end)
  dm.ROOT=saved_root;os.execute("rm -rf '"..root.."'")
  if not ok then error(err,0) end
end)

t.test('a12-66 (Nano -65 p3 X3): lane_dns_ids - pair told: non-pair constrained; pair not told: every constrained; no policy: nil',function()
  local w=world();local B=backend(w)
  local data={sections={{['.type']='rule',via='wgclient1',tunnel_id='676',to_list_external='x'},
    {['.type']='rule',via='wgclient2',tunnel_id='5841'},{['.type']='rule',via='ovpnclient3',tunnel_id='4192'},
    {['.type']='rule',via='ovpnclient1',tunnel_id='8065',enabled='0',from='192.168.8.5'},
    {['.type']='rule',via='ovpnclient3',tunnel_id='4193',from='192.168.8.9'}}}
  local saved_choose=identity.choose
  local ok,err=pcall(function()
    B.policy=function() return data end
    B.inventory=function() return {profiles={}} end
    identity.choose=function() return {source={interface='wgclient2'},target={interface='ovpnclient3'}} end
    local ids=B.lane_dns_ids();local list={};for k in pairs(ids) do list[#list+1]=k end;table.sort(list)
    t.eq(table.concat(list,','),'676,8065','a constrained rule of the pair is not a lane')
    identity.choose=function() error('PAIR-NOT-SELECTED',0) end
    ids=B.lane_dns_ids();list={};for k in pairs(ids) do list[#list+1]=k end;table.sort(list)
    t.eq(table.concat(list,','),'4193,676,8065','pair not told: every constrained tunnel rule is a lane (never the old first jump)')
    -- Nano round m2 X1: no enabled unconstrained tunnel rule -> a constrained pair cannot be told from a lane: nil (old first jump)
    local saved_sections=data.sections
    data.sections={saved_sections[1],saved_sections[4],saved_sections[5],{['.type']='rule',via='wgclient2',tunnel_id='5841',from='192.168.8.0/24'}}
    t.eq(B.lane_dns_ids(),nil,'all constrained, pair not told')
    data.sections=saved_sections
    B.policy=function() error('policy',0) end
    t.eq(B.lane_dns_ids(),nil,'the policy cannot be read: the old first jump')
  end)
  identity.choose=saved_choose
  if not ok then error(err,0) end
end)

t.test('dns_dual: the verified pass follows dns_mark with its active mark; unguard removes; never raises',function()
  local dd=require('dns_dual')
  local saved_follow,saved_off=dd.follow,dd.off
  local seen,offs={},0
  local ok,err=pcall(function()
    local w=world();local B,sys=backend(w)
    dd.follow=function(chains,fields,opts) seen[#seen+1]={chains,opts.active};return canon.object({enabled=true,code=canon.null,changed=0,instances=canon.array({})}) end
    dd.off=function() offs=offs+1;return canon.object({enabled=false,code=canon.null,changed=0,instances=canon.array({})}) end
    local chains={ROUTE_POLICY={}}
    B.dns_mark_sync=function(c) t.truthy(c==chains);return {active='0xb000'} end
    t.eq(B.dns_mark_follow(),nil,'no verified attestation: nothing')
    t.eq(#seen,0)
    -- the verified graph of this pass (attest_policy keeps it in the backend's private caches)
    local i=1
    while true do
      local name,value=debug.getupvalue(B.dns_mark_follow,i)
      if name==nil then error('caches upvalue not found') end
      if name=='caches' then value.attested_chains=chains;break end
      i=i+1
    end
    t.eq(B.dns_mark_follow(),{active='0xb000'})
    t.eq(seen[1][2],'0xb000');t.truthy(seen[1][1]==chains)
    t.eq(B.dns_dual.enabled,true)
    dd.follow=function() error('boom') end
    t.eq(B.dns_dual_follow(chains,{active=canon.null}).code,'DNS-DUAL-UNVERIFIED','an error is reported, never raised')
    local installed=true
    w.handler=function(argv)
      if argv[1]~='nft' then return nil end
      if argv[2]=='list' then return installed and 0 or 1,installed and 'comment "homensai-owned-guard"' or '' end
      if argv[2]=='delete' then installed=false;return 0,'' end
    end
    B.unguard()
    t.eq(offs,1,'released pair: snippets removed')
    installed=true
    w.handler=function(argv) if argv[1]=='nft' and argv[2]=='list' then return 0,'comment "homensai-owned-guard"' end;return 0,'' end
    t.eq(t.raises(B.unguard).code,'GUARD-RELEASE-UNCONFIRMED')
    t.eq(offs,1,'guard still there: the snippets stay')
  end)
  dd.follow,dd.off=saved_follow,saved_off
  if not ok then error(err,0) end
end)

t.test('fast_switch option and instant_request follow the Python readers',function()
  local w=world();local B=backend(w)
  t.eq(B.fast_switch_enabled(),false,'no config file')
  w.files['/etc/config/homensai_vpn']="config main 'main'\n\toption fast_switch '1'\n"
  t.eq(B.fast_switch_enabled(),true)
  w.files['/etc/config/homensai_vpn']="config main 'main'\n  option fast_switch 0\n"
  t.eq(B.fast_switch_enabled(),false)
  local order=B.order()
  local names,tunnels=B.instant_request(nil,A({order[1],order[2],order[4],order[3],order[5]}))
  t.eq(tunnels,{'4192','5841'});t.eq(names[order[3]],'cfg0123ab')
end)

t.test('recovery.record_step persists the exact pending move before it is dispatched',function()
  local w=world();local B,sys,env=backend(w)
  local journal_store=nil
  package.loaded.transaction=nil
  local T=require('transaction')
  local bindings=O({wgclient1=4096,ovpnclient2=45056})
  B.use_process_bindings(bindings)
  local order=B.order()
  local before=A({order[1],order[2],order[4],order[3],order[5]})
  local j=O({phase='RESTORING',before=order,after=before,restore_before_order=before,restore_target_order=order,restore_before_verified=true,
    restore_kernel_fingerprint=string.rep('f',64),hash=select(2,B.order()),process_bindings=bindings})
  local saved_read,saved_write=T.journal_read,T.journal_write
  T.journal_read=function() return canon.decode(canon.encode(journal_store or j)) end
  T.journal_write=function(_,v) journal_store=canon.decode(canon.encode(v)) end
  -- the live UCI order is still `after`
  w.scripts['/usr/lib/homensai-vpn/native_policy.lua']=policy_text(true);B.invalidate()
  local ok,err=pcall(recovery.record_step,env,j,'uci',{op='reorder',section='cfg0123ab',index=2})
  T.journal_read,T.journal_write=saved_read,saved_write
  t.truthy(ok,tostring(err and err.code))
  t.eq(journal_store.restore_order_step.kind,'reorder');t.eq(journal_store.restore_order_step.index,2)
  t.eq(journal_store.restore_order_step.section,order[3])
  -- a different command line than the recorded plan is refused
  T.journal_read=function() return canon.decode(canon.encode(journal_store)) end
  T.journal_write=function(_,v) journal_store=canon.decode(canon.encode(v)) end
  local j2=canon.decode(canon.encode(journal_store))
  local ok2,err2=pcall(recovery.record_step,env,j2,'uci',{op='reorder',section='cfg0456cd',index=2})
  T.journal_read,T.journal_write=saved_read,saved_write
  t.truthy(not ok2 and err2.code=='POLICY-IDENTITY-CHANGED')
  -- other kinds are not recorded
  t.eq(recovery.record_step(env,j,'kernel',{op='kernel'}),nil)
end)

t.test('bind() wires env.net and the deps transaction/pair/rollback call',function()
  local B,sys,env=backend(world())
  for _,name in ipairs({'resolve_pair','diagnose','profile_identity','rtp_boot','rollback_recovery','activation_finalize','record_switch_time','manual_control','testing_profile','from_kernel'}) do
    t.truthy(env.deps[name]~=nil,name)
  end
  for _,name in ipairs({'vendor_rebuild_applies','rebuild','vendor_settled','order_allowed','promote_forward','authorize','record_step','settled'}) do
    t.truthy(type(env.deps.rollback_recovery[name])=='function',name)
  end
  for _,name in ipairs({'network','identity','configs','changed','set_disabled','client_down','ifup','ifdown','quiet','interface_exists','static_firewall_digest','firewall_bytes'}) do
    t.truthy(type(env.net[name])=='function',name)
  end
  t.eq(env.deps.testing_profile('x'),false)
end)

t.test('net.configs hashes a config file once per change of its content (F-41: read on every call, hashed once)',function()
  local w=world();local B,sys,env=backend(w)
  for _,name in ipairs(require('net').CONFIGS) do w.files['/etc/config/'..name]="config x '"..name.."'\n" end
  local hashes=0
  local real=canon.sha256
  canon.sha256=function(text) hashes=hashes+1;return real(text) end
  local first=env.net.configs(identity.LEGACY)
  local after_first=hashes
  local reads=sys.calls['read:/etc/config/firewall']
  env.net.configs(identity.LEGACY)
  t.eq(sys.calls['read:/etc/config/firewall'],reads+1,'unchanged: read again (bounded), compared by content')
  t.eq(hashes,after_first,'unchanged: not hashed again')
  w.files['/etc/config/firewall']="config x 'firewall2'\n"
  local second=env.net.configs(identity.LEGACY)
  canon.sha256=real
  t.truthy(second.firewall~=first.firewall and second.dhcp==first.dhcp)
end)

t.test('platform workers: kernel threads and zombies are skipped, a worker process is busy, a vanished pid is not an error',function()
  local w=world()
  w.dirs['/proc']={'1','2','3','4','self'}
  w.files['/proc/locks']=''
  w.files['/proc/1/stat']='1 (procd) S 0 1 1 0 -1 4194560 1 2 3 4 5 6 7 8 20 0 1 0 15 0 0'
  w.files['/proc/1/cmdline']='/sbin/procd\0';w.files['/proc/1/wchan']='0'
  w.files['/proc/2/stat']='2 (kthreadd) S 0 0 0 0 -1 2129984 0 0 0 0 0 0 0 0 20 0 1 0 15 0 0'
  w.files['/proc/3/stat']='3 (sh) S 1 3 3 0 -1 4194304 1 2 3 4 5 6 7 8 20 0 1 0 99 0 0'
  w.files['/proc/3/cmdline']='/bin/sh\0/usr/bin/rtp2.sh\0not_reload_network\0';w.files['/proc/3/wchan']='do_wait'
  local sys=fake.new(w)
  local row=platform.workers(sys)
  t.eq(row.busy,1);t.eq(row.verified,true)
  w.files['/proc/3/cmdline']='/bin/sh\0'
  t.eq(platform.workers(sys).busy,0)
  w.files['/proc/locks']='1: FLOCK  ADVISORY  WRITE 1234 00:0e:5678 0 EOF\n'
  w.files['/tmp/run/fw3.lock']='';w.devs={['/tmp/run/fw3.lock']=14};w.inodes={['/tmp/run/fw3.lock']=5678}
  t.eq(platform.workers(sys).busy,1,'a held fw3 lock')
end)

t.test('recovery_ready: the primary stability asked is pair.stable_seconds (rescue_stable after a failed reserve, 03.11.2026)',function()
  local w=world();local B=backend(w)
  local diagnosis=require('diagnosis')
  local samples=A({O({id='primary',time=NOW-15,code=canon.null,dns_ok=true,https_success=2}),O({id='primary',time=NOW-5,code=canon.null,dns_ok=true,https_success=2})})
  local real_resolve,real_scoped=diagnosis.resolve_pair,diagnosis.scoped_samples
  diagnosis.resolve_pair=function() return {coordination={state='READY'},source=O({id='primary'}),target=canon.null} end
  diagnosis.scoped_samples=function(rows) return rows end
  B.status=function() return O({samples=samples}) end
  B.health=function() return true end
  local pair=require('pair')
  local ok,err=pcall(function()
    t.eq(B.recovery_ready('primary',O({interval='10'})),false,'10 s of health is not primary_stable (120 s)')
    t.eq(B.recovery_ready('primary',pair.rescue_settings(O({interval='10'}))),true,'enough for rescue_stable (10 s)')
    t.eq(B.recovery_ready('primary',pair.rescue_settings(O({interval='10',recovery_rescue_stable='0'}))),false,'0 = the full primary_stable')
    t.eq(B.recovery_ready('primary',pair.rescue_settings(O({interval='10',recovery_rescue_stable='11'}))),false)
  end)
  diagnosis.resolve_pair,diagnosis.scoped_samples=real_resolve,real_scoped
  if not ok then error(err,0) end
end)

t.test('autostart_after_stop: one python child per change of the deciding files, none while Auto runs or without records',function()
  local w=world();local B,sys,env=backend(w)
  local runs=0
  w.commands['python3 /usr/lib/homensai-vpn/preparation_control.py restore-autostart']=function()
    runs=runs+1;return 0,'{"code": null, "kept": [], "restored": ["wgclient1"]}'..string.char(10) end
  t.eq(B.autostart_after_stop(),nil,'no preparation records: nothing to look at');t.eq(runs,0)
  w.dirs['/etc/hv/preparation-changes']={'0123456789abcdef0123456789abcdef.json'}
  w.files['/etc/hv/native-stop.json']='{"requested": 2000.0, "request_source": "manual"}'
  local result=B.autostart_after_stop();t.eq(runs,1);t.eq(result.restored[1],'wgclient1')
  t.eq(B.autostart_after_stop(),nil,'idle tick: same files, no child');t.eq(runs,1)
  w.files['/etc/hv/native-stop.json']='{"requested": 3000.0, "request_source": "manual"}';w.mtimes['/etc/hv/native-stop.json']=2
  B.autostart_after_stop();t.eq(runs,2,'a new Stop is looked at')
  w.files['/run/hv/pair-auto-control.json']='{"mode": "on", "revision": "r"}'
  t.eq(B.autostart_after_stop(),nil);t.eq(runs,2,'Auto runs: no child')
end)

t.test('autostart_after_stop: a rewritten session record with the same decision starts no python child (review 04.11, finding 3)',function()
  local w=world();local B,sys,env=backend(w)
  local runs=0
  w.commands['python3 /usr/lib/homensai-vpn/preparation_control.py restore-autostart']=function()
    runs=runs+1;return 0,'{"code": null, "kept": [], "restored": []}'..string.char(10) end
  w.dirs['/etc/hv/preparation-changes']={'0123456789abcdef0123456789abcdef.json'}
  local mtime=1
  local function write(phase,code,owned)
    mtime=mtime+1
    w.files['/etc/hv/pair-auto-state.json']=string.format('{"data": {"id": "%s", "owned": [%s], "phase": "%s", "recovery_error": "%s", "started": 1000.0}, "sha256": "x"}',
      string.rep('a',32),owned or '"wgclient1"',phase,code)
    w.mtimes['/etc/hv/pair-auto-state.json']=mtime
  end
  write('HELD','PAIR-RECOVERY-REQUIRED')
  B.autostart_after_stop();t.eq(runs,1)
  for _=1,3 do
    write('STOPPING','PAIR-RECOVERY-REQUIRED');write('HELD','PAIR-RECOVERY-REQUIRED')
    B.autostart_after_stop()
  end
  t.eq(runs,1,'python3 on every pass before the fix')
  write('HELD','PAIR-EXTERNAL-NETWORK-CHANGE');B.autostart_after_stop();t.eq(runs,2,'the code decides')
  write('STOPPED','PAIR-EXTERNAL-NETWORK-CHANGE');B.autostart_after_stop();t.eq(runs,3,'the phase decides')
  write('STOPPED','PAIR-EXTERNAL-NETWORK-CHANGE','');B.autostart_after_stop();t.eq(runs,4,'the owned list decides')
end)

-- a12-46 (Python twin: test_own_carry.py test_a1246_takeover_window_opens_at_the_first_own_carry_step)
t.test('a1246 own window: the takeover journal window opens at the first own-carry step, once per process',function()
  local w=world();w.files['/tmp/sysinfo/board_name']='glinet,mt3000-snand';local B=backend(w)
  local tj=require('takeover_journal');local own=require('own_carry')
  local old_ws,old_install=tj.window_start,own.install;local seen={}
  tj.window_start=function(reason) seen[#seen+1]='window '..tostring(reason) end
  own.install=function(dev) seen[#seen+1]='install '..dev;return '5100' end
  local ok,err=pcall(function() t.eq(B.own_install('wgclient1'),'5100');t.eq(B.own_install('wgclient1'),'5100') end)
  tj.window_start,own.install=old_ws,old_install
  if not ok then error(err,0) end
  t.eq(table.concat(seen,'|'),'window own-carry|install wgclient1|install wgclient1')
end)

t.run()
