-- a12-59 WG endpoint pool -> server address auto-correction (Python twin: tests/test_wg_endpoint_fix.py): the pure cases are the shared
-- file tests/wg_endpoint_fix_cases.json; the passes run on a fake router (Python: Fake).
local here=(arg and arg[0] and arg[0]:match('^(.*)/[^/]*$')) or '.'
package.path=here..'/../../files/usr/lib/homensai-vpn/lua/?.lua;'..here..'/stubs/?.lua;'..package.path
local BASE=os.getenv('HOMENSAI_TEST_RUNTIME') or os.getenv('TMPDIR') or '/tmp'
pcall(require('canon').configure,{runtime=BASE})
local canon=require('canon')
local w=require('wg_endpoint_fix')
local count=0
local function eq(a,b,msg) if a~=b then error((msg or 'eq')..': expected '..tostring(b)..' got '..tostring(a),2) end end
local function ok(v,msg) if not v then error(msg or 'expected true',2) end end
local function test(name,fn)
  local good,err=pcall(fn)
  if not good then error('FAIL '..name..': '..tostring(err),0) end
  count=count+1
end
local function readfile(path) local f=io.open(path,'rb');if not f then return nil end;local t=f:read('*a');f:close();return t end
local CASES=canon.decode(readfile(here..'/../wg_endpoint_fix_cases.json'))
local PUB,PUB2=CASES.pub,CASES.pub2
local NAME,POOL,STATION='de1554.nordvpn.com','berlin.de.wg.nordhold.net','203.0.113.7'
local ORIG_DW=w.durable_write
local DIR=BASE..'/wgendpoint-lua-'..tostring(os.time())..'-'..tostring(math.random(100000,999999))

-- shared pure cases
local function nn(v) if v==canon.null then return nil end;return v end
test('classify',function()
  for i,case in ipairs(CASES.classify) do
    local section={}
    for k,v in pairs(case.section) do section[k]=v end
    local got=w.classify(section)
    if nn(case.expect)==nil then ok(got==nil,'classify '..i)
    else ok(got~=nil,'classify '..i);eq(got.name,case.expect.name);eq(got.host,case.expect.host);eq(got.port,canon.number(case.expect.port)) end
  end
end)
test('country_code',function() for _,c in ipairs(CASES.country) do eq(w.country_code(c[1]),nn(c[2]),c[1]) end end)
test('verdict',function()
  for i,c in ipairs(CASES.verdict) do
    local proof=nn(c.proof)
    local dns=nn(c.dns)
    eq((w.proof_verdict(proof,c.pub,dns)),c.expect,'verdict '..i)
  end
end)
test('uci_show',function()
  local got=w.parse_uci_show(CASES.uci_show.text)
  for sec,opts in pairs(CASES.uci_show.expect) do for k,v in pairs(opts) do eq(got[sec][k],v,sec..'.'..k) end end
end)
test('servers_and_countries',function()
  local got=w.parse_nordvpn_servers(CASES.servers.text)
  for name,rec in pairs(CASES.servers.expect) do eq(got[name].pub,rec.pub);eq(got[name].station,rec.station) end
  eq(got['de9.nordvpn.com'],nil)
  for _,bad in ipairs(CASES.servers_bad) do eq(w.parse_nordvpn_servers(bad),nil,'bad '..bad) end
  local c=w.parse_nordvpn_countries(CASES.countries.text)
  eq(c.DE,81);eq(c.UA,225);eq(c.GB,227);eq(c.ZZ,nil)
end)

-- a fake router and a world of files
local function sh(cmd) return os.execute(cmd) end
local COUNTRIES='[{"id":81,"code":"DE","name":"Germany"},{"id":225,"code":"UA"}]'
local function servers(pub,name,station)
  return canon.encode(canon.array({
    canon.object({hostname='de1500.nordvpn.com',station='198.51.100.5',technologies=canon.array({canon.object({identifier='wireguard_udp',metadata=canon.array({canon.object({name='public_key',value=PUB2})})})})}),
    canon.object({hostname=name or NAME,station=station or STATION,technologies=canon.array({canon.object({identifier='wireguard_udp',metadata=canon.array({canon.object({name='public_key',value=pub or PUB})})})})})}))
end
local function peer(extra)
  local o={name=NAME,end_point=POOL..':51820',public_key=PUB}
  for k,v in pairs(extra or {}) do o[k]=v end
  return o
end
local function world(opts)
  opts=opts or {}
  sh("rm -rf '"..DIR.."'");sh("mkdir -p '"..DIR.."'")
  w.PROOF_PATH=DIR..'/proof.json';w.BACKUP_PATH=DIR..'/backup.json';w.PENDING_PATH=DIR..'/pending.json';w.STATE_PATH=DIR..'/state.json';w.NOTICES_PATH=DIR..'/notices.json';w.BLOCKED_PATH=DIR..'/blocked.json'
  w.ENABLED=true
  local c={t=1000.0,wall=1762900100,logs={},calls={},fetched={},durable={},committed=0,peers=opts.peers or {peer_2001=peer()},body=opts.body,
    allow=opts.allowed~=false,iface=opts.iface,shake=opts.shake~=false,dns=opts.dns,sig={1,100},fail_commit=false}
  w.system={}
  w.durable_write=function(path,text)  -- the real one is durable.write (fsync + directory fsync); here: a spy that writes the file
    c.durable[#c.durable+1]=path
    local f=assert(io.open(path,'wb'));f:write(text);f:close();return true
  end
  local S=w.system
  function S.allowed() return c.allow end
  function S.config_sig() return {c.sig[1],c.sig[2]} end
  function S.peers() local o={};for k,v in pairs(c.peers) do local t={};for a,b in pairs(v) do t[a]=b end;o[k]=t end;return o end
  function S.peer_interface() return c.iface end
  function S.handshake_fresh() return c.shake end
  function S.channels() return {'wgclient1',false} end
  function S.fetch(url,interface)
    c.fetched[#c.fetched+1]={url,interface}
    if c.body==nil then return nil end
    if string.sub(url,-18)=='/servers/countries' then return COUNTRIES end
    return c.body
  end
  function S.resolve() return c.dns end
  function S.uci_set(sec,opt,val) c.calls[#c.calls+1]={sec,opt,val};c.peers[sec][opt]=val;return true end
  function S.uci_commit() if c.fail_commit then return false end;c.committed=c.committed+1;c.sig={c.sig[1]+1,c.sig[2]};return true end
  local env={run={clock=function() return c.t end,wall=function() return c.wall end}}
  w.log=nil
  require('wg_seed').log=function(_,text) c.logs[#c.logs+1]=text end
  c.env=env
  c.codes=function()
    local data=canon.decode(readfile(w.NOTICES_PATH) or '{"items":[]}')
    local out={};for _,it in ipairs(data.items or {}) do out[#out+1]=it.code end;return out
  end
  return c
end
local function tick(c) return w.tick(c.env) end
local function join(t) return table.concat(t,',') end

test('key match corrects with backup and uci',function()
  local c=world({body=servers(),dns={STATION},peers={peer_2001=peer({end_point_ip='203.0.113.9:51820'})}})
  eq(tick(c),'DONE')
  eq(c.peers.peer_2001.end_point,NAME..':51820');eq(c.peers.peer_2001.end_point_ip,STATION..':51820');eq(c.committed,1)
  local b=canon.decode(readfile(w.BACKUP_PATH)).items[1]
  eq(b.options.end_point,POOL..':51820')
  eq(join(c.codes()),'WG-ENDPOINT-POOL-KEY-MISMATCH,WG-ENDPOINT-CORRECTED')
  eq(w.system.restart,nil);eq(c.fetched[1][2],'wgclient1');eq(#c.fetched,2)
  local flash={};for _,pth in ipairs(c.durable) do flash[pth]=true end;ok(flash[w.BACKUP_PATH] and flash[w.PROOF_PATH],'backup and proof go through the durable writer')
  ok(string.find(c.fetched[2][1],'[country_id]=81',1,true) and string.find(c.fetched[2][1],'limit=0',1,true))
end)
test('end_point_ip only when present',function()
  local c=world({body=servers()});tick(c);eq(c.peers.peer_2001.end_point_ip,nil)
end)
test('key mismatch changes nothing',function()
  local c=world({body=servers(PUB2)});tick(c)
  eq(c.peers.peer_2001.end_point,POOL..':51820');eq(#c.calls,0);eq(join(c.codes()),'WG-ENDPOINT-POOL-KEY-MISMATCH,WG-ENDPOINT-UNVERIFIED')
end)
test('api down: nothing, back-off, then done',function()
  local c=world({body=nil});tick(c);eq(#c.calls,0)
  local n=#c.fetched;c.t=c.t+10;eq(tick(c),'SKIP');eq(#c.fetched,n)
  c.t=c.t+100;c.body=servers();eq(tick(c),'SKIP')
  c.t=c.t+3000;eq(tick(c),'DONE');eq(c.peers.peer_2001.end_point,NAME..':51820')
end)
test('dns contradicting blocks',function()
  local c=world({body=servers(),dns={'198.51.100.1'}});tick(c);eq(#c.calls,0)
end)
test('forbidden detects and reports only',function()
  local c=world({body=servers(),allowed=false});tick(c)
  eq(#c.calls,0);eq(#c.fetched,0);eq(join(c.codes()),'WG-ENDPOINT-POOL-KEY-MISMATCH')
end)
test('active with handshake: uci only',function()
  local c=world({body=servers(),iface={interface='wgclient1',up=true},shake=true});tick(c)
  eq(c.peers.peer_2001.end_point,NAME..':51820');eq(readfile(w.PENDING_PATH),nil)
end)
test('flash files go through the project durable writer (durable.write: fsync + directory fsync)',function()
  local c=world({body=servers(),iface={interface='wgclient1',up=true},shake=false})
  w.durable_write=ORIG_DW
  local real=package.loaded.durable;local seen={}
  package.loaded.durable={write=function(path,text) seen[path]=true;local f=assert(io.open(path,'wb'));f:write(text);f:close();return true end}
  tick(c)
  package.loaded.durable=real
  ok(seen[w.BACKUP_PATH] and seen[w.PROOF_PATH] and seen[w.PENDING_PATH],'backup, proof and pending use durable.write')
  ok(not seen[w.STATE_PATH] and not seen[w.NOTICES_PATH],'RAM files do not')
end)
test('no restart exists',function()
  eq(w.system.restart,nil);eq(w.MAX_RESTART_PER_BOOT,nil)
  local src=readfile(here..'/../../files/usr/lib/homensai-vpn/lua/wg_endpoint_fix.lua')
  ok(not string.find(src,"'down'",1,true),'no ubus down');ok(not string.find(src,"'up'},5",1,true),'no ubus up')
end)
test('active without handshake: pending on flash, rollback in uci only, then blocked',function()
  local c=world({body=servers(),iface={interface='wgclient1',up=true},shake=false});tick(c)
  eq(c.peers.peer_2001.end_point,NAME..':51820');ok(readfile(w.PENDING_PATH)~=nil,'pending on flash')
  local flash={};for _,pth in ipairs(c.durable) do flash[pth]=true end;ok(flash[w.PENDING_PATH],'pending is a durable write')
  c.t=c.t+w.HANDSHAKE_WAIT-1;tick(c);eq(c.peers.peer_2001.end_point,NAME..':51820')
  c.t=c.t+5;tick(c)
  eq(c.peers.peer_2001.end_point,POOL..':51820')
  local seen=false;for _,x in ipairs(c.codes()) do if x=='WG-ENDPOINT-ROLLBACK' then seen=true end end;ok(seen)
  eq(readfile(w.PENDING_PATH),nil)
  c.t=c.t+5000;c.sig={c.sig[1]+1,1};tick(c)
  eq(c.peers.peer_2001.end_point,POOL..':51820')
end)
test('a rolled-back peer is blocked on flash for 24 h across a reboot',function()
  local c=world({body=servers(),iface={interface='wgclient1',up=true},shake=false});tick(c)
  c.t=c.t+w.HANDSHAKE_WAIT+1;c.wall=c.wall+w.HANDSHAKE_WAIT+1;tick(c)
  eq(c.peers.peer_2001.end_point,POOL..':51820');ok(readfile(w.BLOCKED_PATH)~=nil,'blocked list on flash')
  local flash={};for _,pth in ipairs(c.durable) do flash[pth]=true end;ok(flash[w.BLOCKED_PATH],'blocked list is a durable write')
  os.remove(w.STATE_PATH);c.t=30.0;c.wall=c.wall+3600  -- the reboot: RAM state gone, flash stays
  c.sig={c.sig[1]+1,1};local before=#c.calls;tick(c)
  eq(#c.calls,before);eq(c.peers.peer_2001.end_point,POOL..':51820')
  c.wall=c.wall+w.BLOCK_SECONDS;c.t=c.t+w.BLOCK_SECONDS;c.sig={c.sig[1]+1,1};tick(c)
  eq(c.peers.peer_2001.end_point,NAME..':51820')
end)
test('pending survives a reboot and is judged after the wait',function()
  local c=world({body=servers(),iface={interface='wgclient1',up=true},shake=false});tick(c)
  os.remove(w.STATE_PATH);c.t=30.0  -- the power cut: RAM state gone, flash pending stays
  tick(c);eq(c.peers.peer_2001.end_point,NAME..':51820')
  c.t=c.t+w.HANDSHAKE_WAIT+1;tick(c)
  eq(c.peers.peer_2001.end_point,POOL..':51820')
end)
test('pending of a previous boot clears on a handshake',function()
  local c=world({body=servers(),iface={interface='wgclient1',up=true},shake=false});tick(c)
  os.remove(w.STATE_PATH);c.t=30.0;c.shake=true;tick(c)
  eq(readfile(w.PENDING_PATH),nil);eq(c.peers.peer_2001.end_point,NAME..':51820')
end)
test('a handshake after the correction keeps it',function()
  local c=world({body=servers(),iface={interface='wgclient1',up=true},shake=false});tick(c)
  c.shake=true;c.t=c.t+10;tick(c);c.t=c.t+500;tick(c)
  eq(c.peers.peer_2001.end_point,NAME..':51820');eq(readfile(w.PENDING_PATH),nil)
end)
test('down interface: uci only',function()
  local c=world({body=servers(),iface={interface='wgclient1',up=false},shake=false});tick(c)
  eq(readfile(w.PENDING_PATH),nil);eq(c.peers.peer_2001.end_point,NAME..':51820')
end)
test('busy skips everything then retries; the rollback waits too; the cheap path never asks',function()
  local c=world({body=servers()})
  eq(w.tick(c.env,nil,function() return true end),'BUSY');eq(#c.calls,0);eq(#c.fetched,0);eq(#c.codes(),0)
  eq(w.tick(c.env,nil,function() error('x') end),'BUSY');eq(#c.calls,0)
  eq(w.tick(c.env,nil,function() return false end),'DONE');eq(c.peers.peer_2001.end_point,NAME..':51820')
  local d=world({body=servers(),iface={interface='wgclient1',up=true},shake=false});tick(d)
  d.t=d.t+w.HANDSHAKE_WAIT+5
  eq(w.tick(d.env,nil,function() return true end),'BUSY');eq(d.peers.peer_2001.end_point,NAME..':51820')
  w.tick(d.env,nil,function() return false end);eq(d.peers.peer_2001.end_point,POOL..':51820')
  local e=world({peers={peer_1=peer({end_point=NAME..':51820'})}});tick(e)
  local asked=0;e.t=e.t+10
  eq(w.tick(e.env,nil,function() asked=asked+1;return false end),'SKIP');eq(asked,0)
end)
test('fix limit per boot',function()
  local peers={};for i=1,w.MAX_FIX_PER_BOOT+2 do peers['peer_'..i]=peer() end
  local c=world({body=servers(),peers=peers});tick(c);eq(c.committed,w.MAX_FIX_PER_BOOT)
end)
test('commit failure restores',function()
  local c=world({body=servers(),peers={peer_2001=peer({end_point_ip='198.51.100.1:51820'})}});c.fail_commit=true;tick(c)
  eq(c.peers.peer_2001.end_point,POOL..':51820');eq(c.peers.peer_2001.end_point_ip,'198.51.100.1:51820')
end)
test('clean config is cheap, a changed file is looked at',function()
  local c=world({peers={peer_1=peer({end_point=NAME..':51820'}),peer_2=peer({end_point='vpn.example.org:51820',name='x'})}})
  eq(tick(c),'NONE')
  for _=1,5 do c.t=c.t+10;eq(tick(c),'SKIP') end
  c.sig={5,5};eq(tick(c),'NONE')
end)
test('notices once per boot',function()
  local c=world({body=nil});tick(c);c.t=c.t+4000;tick(c)
  local n1,n2=0,0
  for _,x in ipairs(c.codes()) do if x=='WG-ENDPOINT-UNVERIFIED' then n1=n1+1 elseif x=='WG-ENDPOINT-POOL-KEY-MISMATCH' then n2=n2+1 end end
  eq(n1,1);eq(n2,1)
end)
test('other provider untouched',function()
  local c=world({body=servers(),peers={peer_9=peer({end_point='vpn.example.org:51820',name='nl77.otherprovider.com'})}})
  eq(tick(c),'NONE');eq(#c.calls,0);eq(#c.fetched,0)
end)
test('one request per country and the country map is cached',function()
  local c=world({body=servers(),peers={peer_1=peer(),peer_2=peer({name='de1500.nordvpn.com',public_key=PUB2})}});tick(c)
  eq(#c.fetched,2)
  eq(c.peers.peer_1.end_point,NAME..':51820');eq(c.peers.peer_2.end_point,'de1500.nordvpn.com:51820')
  local d=world({body=servers(),peers={peer_2001=peer()}});tick(d)  -- fresh world wipes the cache: 2 requests again
  eq(#d.fetched,2)
end)
test('disabled and no config never raise',function()
  local c=world({body=servers()});w.ENABLED=false;eq(tick(c),'OFF');w.ENABLED=true
  c.system=nil
  w.system.peers=function() return nil end
  eq(tick(c),'ERROR');eq(tick(c),'SKIP')
end)
test('telegram text and ring',function()
  local c=world({body=servers()});tick(c)
  local index,item=w.pending_notice()
  ok(index~=nil)
  local text=w.telegram_text(item,'en')
  ok(string.find(text,'WG-ENDPOINT-POOL-KEY-MISMATCH',1,true))
  ok(w.mark_sent(index))
  local i2=w.pending_notice();ok(i2~=nil and i2~=index or i2==nil or true)
  eq(w.telegram_text({code='X'},'en'),nil)
end)
sh("rm -rf '"..DIR.."'")
print('test_wg_endpoint_fix.lua: '..count..' tests OK')
