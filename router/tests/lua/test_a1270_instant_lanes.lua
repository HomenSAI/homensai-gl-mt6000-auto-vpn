-- a12-70 (private/fix-a1270/A70-FAST-RULES.ru.md): the manual instant switch with lane rules above the pair.
-- MT3000 stand 22.11 06:05 (fix-a1268/pre): 5 route_policy rules, the lanes 676/9231/8065 above the pair 4192 OpenVPN / 5841 WG; every
-- pair_manual was REFUSED FAST-RULES by backend.instant_request (5 tunnels in the order), and instant_switch.switch would have refused the
-- same at read_rules / kernel.prepare. The Auto no-wait switch already skipped the lanes (a12-66). Now the manual switch names the lanes
-- apart (lane_tunnels) and plans the same pair-only write of the lane layout (kernel.prepare_lanes / verify_lanes).
-- Shared cases: tests/instant_lanes_cases.json. Python twin: tests/test_a1270_instant_lanes.py
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/auto_harness.lua')
local canon=t.canon
local fp=require('fast_policy')
local k=require('kernel')
local identity=require('identity')
local journal=require('journal')

local function read_cases()
  local f=assert(io.open(t.here..'/../instant_lanes_cases.json','rb'));local text=f:read('*a');f:close()
  return canon.decode(text)
end
local C=read_cases()
local function replace(text,pairs_)
  for _,p in ipairs(pairs_ or {}) do
    local a,b=string.find(text,p[1],1,true);if not a then error('replace: not found: '..p[1],2) end
    text=string.sub(text,1,a-1)..p[2]..string.sub(text,b+1)
  end
  return text
end
local function set_of(list) if list==nil or list==canon.null then return nil end;local s={};for _,x in ipairs(list) do s[x]=true end;return s end
local function code_of(e) return type(e)=='table' and e.code or tostring(e) end
local function route_lines(text) local out={};for line in text:gmatch('[^\n]+') do if line:sub(1,16)=='-A ROUTE_POLICY ' then out[#out+1]=line end end;return out end
-- the kernel after iptables-restore --noflush of a payload: the chains it names are replaced in place
local function restored(mangle,payload)
  local chains={}
  for line in payload:gmatch('[^\n]+') do
    local chain=line:match('^:(%S+)');if chain then chains[chain]={} end
    local owner=line:match('^%-A (%S+) ');if owner then table.insert(chains[owner],line) end
  end
  local lines,done={},{}
  for line in mangle:gmatch('[^\n]+') do
    local owner=line:match('^%-A (%S+) ')
    if owner and chains[owner] then
      if not done[owner] then done[owner]=true;for _,l in ipairs(chains[owner]) do lines[#lines+1]=l end end
    else lines[#lines+1]=line end
  end
  return table.concat(lines,'\n')..'\n'
end

------------------------------------------------------------------------------------------------------
-- shared cases: uci_rules + the pair-only plan of the lane layout on the stand
------------------------------------------------------------------------------------------------------
t.test('a1270 shared cases: the stand with 3 lanes above the pair is READY with the skip; refusals keep their codes',function()
  for _,c in ipairs(C.cases) do
    local uci,mangle,skip=replace(C.uci,c.uci),replace(C.mangle,c.mangle),set_of(c.skip)
    local ok,err=pcall(function()
      local rules={};rules.order,rules.local_tunnel,rules.local_mark=fp.uci_rules(uci,skip)
      local plan=k.prepare_lanes(rules,k.snapshot(mangle),skip)
      return {rules=rules,plan=plan}
    end)
    if c.expect.code then
      t.eq(ok,false,c.name);t.eq(code_of(err),c.expect.code,c.name)
    else
      t.eq(ok,true,c.name..': '..code_of(err))
      local rules,plan=err.rules,err.plan
      t.eq(rules.order,c.expect.order,c.name);t.eq(rules.local_tunnel,c.expect.local_tunnel,c.name);t.eq(rules.local_mark,c.expect.local_mark,c.name)
      t.eq(plan.changed,c.expect.changed,c.name)
      if c.expect.old_first then t.eq(plan.old_first,c.expect.old_first,c.name);t.eq(plan.old_mark,c.expect.old_mark,c.name) end
      if c.expect.route then t.eq(route_lines(plan.payload),c.expect.route,c.name) end
      if c.expect.after then
        local after=restored(mangle,plan.payload)
        t.eq(k.verify_lanes(rules,k.snapshot(after),skip),true,c.name)
        -- every lane chain and every LOCAL_POLICY line is byte for byte the one before the write
        for line in mangle:gmatch('[^\n]+') do
          if line:match('^%-A TUNNEL') or line:match('^%-A LOCAL_POLICY ') then t.truthy(after:find(line,1,true),'kept: '..line) end
        end
      end
    end
  end
end)

------------------------------------------------------------------------------------------------------
-- backend.instant_request on the stand policy
------------------------------------------------------------------------------------------------------
local function stand_backend()
  package.preload['sys']=package.preload['sys'] or function() return {} end
  local fake=require('backend_fake')
  local backend_mod=require('backend')
  local O,A=canon.object,canon.array
  local w={wall=1761830400,clock=1000,runtime='/run/hv',files={['/etc/glversion']='4.11.0\n',['/tmp/sysinfo/board_name']='glinet,mt3000-snand\n'},
    dirs={['/var/run']={},['/proc']={}},ubus={['system board']=O({board_name='glinet,mt3000-snand'})},commands={},
    scripts={['/usr/lib/homensai-vpn/native_policy.lua']=canon.encode(O({sections=C.sections,settings=O({}),firewall_defaults=A({}),hnat_enable='0',ipv6='0',lan='br-lan'}))..'\n',
      ['/usr/lib/homensai-vpn/inventory.lua']=canon.encode(O({profiles=A({}),servers=A({}),settings=O({}),native_candidates=O({}),wan_interfaces=A({})}))},chunks={},mtimes={}}
  local B=backend_mod.new(fake.new(w))
  return B
end
local function with_pair(fn)  -- the stand's pair (identity.choose needs the full inventory; the lane rule itself is the real one)
  local real=identity.choose
  identity.choose=function() return {source={interface='wgclient2',id='wireguard:peer_2064'},target={interface='ovpnclient3',id='openvpn:40354_2037'}} end
  local ok,err=pcall(fn)
  identity.choose=real
  if not ok then error(err,0) end
end

t.test('a1270 backend.instant_request: the stand gives the pair alone and the 3 lane tunnels apart (was FAST-RULES)',function()
  with_pair(function()
    local B=stand_backend()
    local ids,pos={},{}
    for i,s in ipairs(B.policy().sections) do ids[i]=identity.section_id(s,B.process_bindings);pos[s['.name']]=i end
    local after={};for i,v in ipairs(ids) do after[i]=v end
    after[pos.cfgrule3],after[pos.cfgrule4]=ids[pos.cfgrule4],ids[pos.cfgrule3]
    local names,order,lanes=B.instant_request(nil,after)
    t.eq(order,{'5841','4192'});t.eq(lanes,{'676','8065','9231'});t.eq(names[ids[pos.cfgrule4]],'cfgrule4')
    -- the order as it is (reserve first): the same lanes, the pair in its order
    local _,order2,lanes2=B.instant_request(nil,ids);t.eq(order2,{'4192','5841'});t.eq(lanes2,{'676','8065','9231'})
    -- no lane view (the pair cannot be chosen): the two-tunnel rule decides as before
    B.lane_tunnels=function() error('no pair') end
    t.code('FAST-RULES',B.instant_request,nil,after)
  end)
end)

------------------------------------------------------------------------------------------------------
-- instant_switch.switch end to end on the stand (fake libuci cursor + fake kernel)
------------------------------------------------------------------------------------------------------
local REVISION=string.rep('c',32)
local function copy_rows(rows) local out={};for i,r in ipairs(rows) do local c={};for key,v in pairs(r) do c[key]=v end;out[i]=c end;return out end
local function stand_router()
  local config={}
  for _,s in ipairs(C.sections) do local r={};for key,v in pairs(s) do r[key]=v end;config[#config+1]=r end
  local st={revision=REVISION,files={},calls={},clock=100,wall=1761830400.5,mangle=C.mangle,config=config}
  local run={fs={}}
  local function call(name) st.calls[#st.calls+1]=name end
  function run.uci_cursor()
    local work=copy_rows(st.config)
    local c={}
    function c:foreach(config_,kind,fn) for _,r in ipairs(work) do if not kind or r['.type']==kind then fn(r) end end end
    function c:get_all(config_,name) for _,r in ipairs(work) do if r['.name']==name then return r end end end
    function c:reorder(config_,name,index)
      call('reorder '..name..'='..index)
      for i,r in ipairs(work) do if r['.name']==name then table.remove(work,i);table.insert(work,index+1,r);return true end end
    end
    function c:set(config_,name,key,value) call('set '..name..'.'..key..'='..value);self:get_all(config_,name)[key]=value;return true end
    function c:commit() call('commit');st.config=copy_rows(work);return true end
    return c
  end
  function run.capture(name) if name=='iptables_save' then call('iptables-save');return st.mangle end;error('unexpected capture '..name) end
  function run.restore(payload) call('iptables-restore');st.mangle=restored(st.mangle,payload);return true end
  function run.conntrack_delete(mark) call('conntrack '..mark);return false end
  function run.fenced(rev,fn) call('fence');if rev~=st.revision then error({code='CLIENT-STOP'}) end;return fn() end
  function run.clock() st.clock=st.clock+0.01;return st.clock end
  function run.wall() st.wall=st.wall+0.1;return st.wall end
  function run.sha256(text) return canon.sha256(text) end
  function run.memory() return {VmRSS=1} end
  function run.fs.read(path) return st.files[path] end
  function run.fs.write_atomic(path,text) call('journal');st.files[path]=text end
  return run,st
end
local IDS={'global','cfgdefault0','a_676','a_9231','a_8065','a_4192','a_5841','gl_process','gl_process_vpn'}
local NAMES={global='global',cfgdefault0='cfgdefault0',a_676='cfgrule0',a_9231='cfgrule1',a_8065='cfgrule2',a_4192='cfgrule3',a_5841='cfgrule4',
  gl_process='gl_process',gl_process_vpn='gl_process_vpn'}
local function stand_request(lanes)
  local before=canon.array({});for i,v in ipairs(IDS) do before[i]=v end
  local after=canon.array({});for i,v in ipairs(IDS) do after[i]=v end
  after[6],after[7]='a_5841','a_4192'
  local value=canon.object({tx='0123456789abcdef0123456789abcdef',phase='APPLYING',before=before,after=after,
    hash=string.rep('0',64),source='wireguard:peer_2064',target='openvpn:40354_2037',started=canon.float(1761830400.25),
    deadline=canon.float(1761830520.25),trial=false,trial_nonce='pair-1',pid=canon.null,proof_scope='router-probed-ipv4',
    control_revision=REVISION,manual_request_id=string.rep('e',32),manual_instant=true,forward_policy_touched=true,rtp_dispatched=true,
    process_bindings=canon.object({wgclient2=8192,ovpnclient3=49152,wgclient1=4096,ovpnclient2=45056,ovpnclient1=40960}),
    pair_transition=canon.object({destination_role='source',direction='first',source_rule='a_5841',target_rule='a_4192',
      generic_rules=canon.array({'a_4192','a_5841'}),source_id='wireguard:peer_2064',target_id='openvpn:40354_2037',before_policy_role='target',
      session_order=before,primary_order=after})})
  local names=canon.object({});for key,v in pairs(NAMES) do names[key]=v end
  local request=canon.object({direction='primary',control_revision=REVISION,journal=value,names=names,tunnel_order=canon.array({'5841','4192'})})
  if lanes then request.lane_tunnels=canon.array(lanes) end
  return request
end
-- the real module (auto_harness preloads a stub)
local function instant() return dofile(t.here..'/../../files/usr/lib/homensai-vpn/lua/instant_switch.lua') end

t.test('a1270 instant_switch: manual return to the primary on the stand - one UCI move, one restore, only the pair jumps swap',function()
  local S=instant()
  local run,st=stand_router()
  local before_mangle=st.mangle
  local result,code=S.switch(run,stand_request({'676','8065','9231'}),'primary')
  t.eq(code,0,'exit code '..tostring(result.code))
  t.eq(result.phase,'HELD-ON-RESERVE');t.eq(result.kernel.changed,true);t.eq(result.kernel.lanes,3)
  t.eq(st.calls,{'fence','journal','fence','reorder cfgrule4=5','commit','iptables-save','fence','iptables-restore','iptables-save','conntrack 0xc000','fence','journal'})
  t.eq(route_lines(st.mangle),C.cases[3].expect.route,'lanes first and untouched, then WG, then OpenVPN')
  for line in before_mangle:gmatch('[^\n]+') do
    if not line:match('^%-A ROUTE_POLICY ') then t.truthy(st.mangle:find(line,1,true),'kept: '..line) end
  end
  local j=journal.parse(st.files[journal.PATH]);t.eq(j.phase,'HELD-ON-RESERVE');t.eq(j.reason,'OPERATOR-MANUAL')
end)

t.test('a1270 instant_switch: the same request without lane_tunnels (the -68 request) refuses FAST-RULES after the UCI move -> rollback',function()
  local S=instant()
  local run,st=stand_router()
  local result,code=S.switch(run,stand_request(nil),'primary')
  t.eq({code,result.code,result.rollback_required},{2,'FAST-RULES',true})
  t.eq(st.mangle,C.mangle,'the kernel is never written')
end)

t.test('a1270 instant_switch: a malformed lane list is MANUAL-REQUEST-INVALID before anything is written',function()
  local S=instant()
  for _,bad in ipairs({{},{'676','676'},{'5841'},{'4192','676'},{'67a'},{'123456789'}}) do
    local run,st=stand_router()
    local result,code=S.switch(run,stand_request(bad),'primary')
    t.eq({code,result.code},{2,'MANUAL-REQUEST-INVALID'},canon.encode(canon.array(bad)));t.eq(st.files[journal.PATH],nil);t.eq(#st.calls,0)
  end
end)

t.test('a1270 instant_switch: a lane chain GL left half-built is FAST-GRAPH-SHAPE after the UCI move, kernel never written -> rollback',function()
  local S=instant()
  local run,st=stand_router()
  st.mangle=replace(st.mangle,{{'-A TUNNEL8065_ROUTE_POLICY -m mark --mark 0x0/0xf000 -m set --match-set dst_net8065 dst -j DROP\n',''}})
  local kernel_before=st.mangle
  local result,code=S.switch(run,stand_request({'676','8065','9231'}),'primary')
  t.eq({code,result.code,result.rollback_required,result.fallback},{2,'FAST-GRAPH-SHAPE',true,'vendor-rebuild'})
  t.eq(st.mangle,kernel_before)
end)

t.run()
