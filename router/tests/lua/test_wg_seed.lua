-- a12-22 WireGuard endpoint seed (Python twin: tests/test_wg_seed.py, the same cases): disabled = no effect at all, seed write/remove,
-- expiry, verified-only refresh, Stop cleanup, a power cut at every step, the pure parsers, the pair_own/pair wiring.
local here=(arg and arg[0] and arg[0]:match('^(.*)/[^/]*$')) or '.'
package.path=here..'/../../files/usr/lib/homensai-vpn/lua/?.lua;'..here..'/stubs/?.lua;'..package.path
local BASE=os.getenv('HOMENSAI_TEST_RUNTIME') or os.getenv('TMPDIR') or '/tmp'
pcall(require('canon').configure,{runtime=BASE})
local canon=require('canon')
local w=require('wg_seed')
local pair=require('pair')
local count=0
local function eq(a,b,msg) if a~=b then error((msg or 'eq')..': expected '..tostring(b)..' got '..tostring(a),2) end end
local function ok(v,msg) if not v then error(msg or 'expected true',2) end end
local function test(name,fn)
  local good,err=pcall(fn)
  if not good then error('FAIL '..name..': '..tostring(err),0) end
  count=count+1
end
local PUB=string.rep('A',43)..'='
local PUB2=string.rep('B',43)..'='
local HOST='vpn-endpoint.example'
local IP='203.0.113.7'
local WALL=1762900100
local WG={id='wireguard:peer_2009',interface='wgclient1'}
local OV={id='openvpn:40354_2034',interface='ovpnclient1'}
local ORIG={}
for _,k in ipairs({'WG_CACHE_PATH','WG_SEED_HOSTS','WG_SEED_TMP','WG_SEED_STATE','WG_SEED_CLAIMS','WG_SEED_ENABLED','GL_NUDGE_CLAIM','log','durable_write'}) do ORIG[k]=w[k] end
local DIR=BASE..'/wgseed-lua-'..tostring(os.time())..'-'..tostring(math.random(100000,999999))
local function sh(cmd) return os.execute(cmd) end
local function read(path) local f=io.open(path,'rb');if not f then return nil end;local t=f:read('*a');f:close();return t end
local function write(path,text) local f=assert(io.open(path,'wb'));f:write(text);f:close() end
local function exists(path) return os.rename(path,path)==true end

-- a fresh world: the files of one boot in DIR, a clock, the router as wg_seed sees it (Python twin: Base / Backend)
local function world()
  sh("rm -rf '"..DIR.."'");sh("mkdir -p '"..DIR.."/hosts' '"..DIR.."/etc'")
  w.WG_CACHE_PATH=DIR..'/etc/wg-endpoint.json';w.WG_SEED_HOSTS=DIR..'/hosts/homensai-wg-seed';w.WG_SEED_TMP=DIR..'/seed.tmp'
  w.GL_NUDGE_CLAIM=DIR..'/nudge.claim';w.WG_SEED_STATE=DIR..'/state.json';w.WG_SEED_CLAIMS=DIR..'/claims';w.WG_SEED_ENABLED=true
  local c={t=56.0,wall=WALL,logs={},calls={}}
  require('gl_nudge').switching=function() return false end  -- a12-41: no GL rotation unless a test says so
  w.log=function(_,text) c.logs[#c.logs+1]=text end
  w.durable_write=ORIG.durable_write
  local b={up={},peer=nil,shake_at=nil,answer={IP},contract=true,wan=false,prof={host=HOST,port=51820,pub=PUB},up_at=nil}
  local function call(...) c.calls[#c.calls+1]=table.concat({...},' ') end
  function b.wg_profile(m) if string.sub(m.interface,1,8)=='wgclient' then return {host=b.prof.host,port=b.prof.port,pub=b.prof.pub} end;return nil end
  function b.wg_peer(dev)
    if b.peer==nil then return nil end
    local p={pub=b.peer.pub,ip=b.peer.ip,port=b.peer.port,handshake=b.peer.handshake}
    if b.shake_at~=nil and c.t>=b.shake_at then p.handshake=WALL-1 end
    return p
  end
  function b.wg_kick(dev,pub) call('kick',dev);return true end
  function b.resolve(host) call('resolve',host);return b.answer end
  function b.dns_reload() call('reload');return true end
  function b.seed_contract() return b.contract end
  function b.tunnel_restart(m) call('restart',m.id);return true end
  function b.tunnel_up(m) return b.up[m.id]==true or (b.up_at~=nil and c.t>=b.up_at) end
  function b.tunnel_device(m) return m.interface end
  function b.carry_pair() return {WG,OV} end
  function b.sleep(s) c.t=c.t+s end
  function b.wan_up() return b.wan end
  c.b=b
  c.env={run={clock=function() return c.t end,wall=function() return c.wall end},backend=b}
  return c
end
local function calls_of(c,text) local n=0;for _,x in ipairs(c.calls) do if x==text then n=n+1 end end;return n end
local function put_cache(age,uses,over)
  local entry={interface='wgclient1',host=HOST,port=51820,pub=PUB,ip=IP,verified_at=WALL-(age or 3600),uses=uses or 0}
  for k,v in pairs(over or {}) do entry[k]=v end
  local e=canon.object({});for k,v in pairs(entry) do e[k]=v end
  write(w.WG_CACHE_PATH,canon.encode(canon.object({v=1,entries=canon.object({[WG.id]=e})})))
end
local function entry() return w.load()[WG.id] end
local function hosts() return read(w.WG_SEED_HOSTS) end
local function seeded(c)
  put_cache()
  eq(w.seed_boot(c.env,{WG,OV}),'SEEDED','seeded')
  c.b.peer={pub=PUB,ip=IP,port=51820,handshake=0}
  c.calls={};c.t=67.0;c.b.wan=true
end
local function snapshot()
  local h=io.popen("cd '"..DIR.."' && find . -type f | sort | while read f; do echo \"$f\"; cat \"$f\"; done")
  local t=h:read('*a');h:close();return t
end

-- disabled (the shipped default)
test('disabled flag has no effect at all',function()
  local c=world();put_cache(3600,1);write(w.WG_SEED_HOSTS,IP..' '..HOST..'\n')
  local before=snapshot()
  local strict=setmetatable({},{__index=function(_,k) error('backend.'..k..' asked while disabled',0) end})
  local env={run=c.env.run,backend=strict}
  w.WG_SEED_ENABLED=false
  for _,t in ipairs({56.0,67.0,120.0,700.0}) do
    c.t=t
    eq(w.seed_boot(env,{WG,OV}),'OFF');eq(w.seed_wan_up(env,true),'OFF');eq(w.seed_tick(env),'OFF')
    eq(w.refresh(env),'OFF');eq(w.stop(env),'OFF');eq(pair.wg_side(env),'OFF')
  end
  eq(snapshot(),before,'files unchanged');eq(#c.logs,0,'no log')
end)
-- a12-26 B (plug alpha12-23/-24: wgclient1 up ~64 s after wwan instead of ~2 s in 17 % of the boots, netifd 'Try again' at 58-66 s):
-- the server address memory ships ON (changed consciously; was: shipped OFF since a12-22). Python: test_a1226_shipped_default_is_on
test('a1226 shipped default is on',function()
  package.loaded['wg_seed']=nil
  local fresh=require('wg_seed')
  eq(fresh.WG_SEED_ENABLED,true)
  package.loaded['wg_seed']=w
end)

-- seed_boot
test('seed writes hosts, counts the use and reloads once per boot',function()
  local c=world();put_cache()
  eq(w.seed_boot(c.env,{WG,OV}),'SEEDED')
  eq(hosts(),IP..' '..HOST..'\n');eq(entry().uses,1);eq(calls_of(c,'reload'),1)
  eq(c.logs[1],'WG-SEED-SEEDED: wireguard:peer_2009 '..HOST..' -> '..IP..' (use 1) at 56 s')
  eq(w.seed_boot(c.env,{WG,OV}),'ALREADY');eq(entry().uses,1)
end)
test('seed refuses an expired or foreign cache',function()
  for _,case in ipairs({{age=8*86400},{age=-60},{uses=3},{uses=-1},{uses=canon.float(1.0)},{over={pub=PUB2}},{over={host='other.example'}},
      {over={port=51821}},{over={ip='127.0.0.1'}},{over={ip='203.0.113.07'}},{over={ip='10.0.0'}},{over={interface='wgclient2'}},{over={verified_at='x'}}}) do
    local c=world();put_cache(case.age,case.uses,case.over)
    eq(w.seed_boot(c.env,{WG,OV}),'WG-SEED-NO-CACHE');eq(hosts(),nil)
  end
end)
test('seed refuses without the contract, with the WAN up, a literal or a bad name',function()
  local c=world();put_cache();c.b.contract=false
  eq(w.seed_boot(c.env,{WG,OV}),'CONTRACT')
  c.b.contract=true
  for _,host in ipairs({'198.51.100.1','vpn.example\n1.2.3.4 evil.example','-bad.example','localhost','vpn example.com'}) do
    c.b.prof.host=host;eq(w.seed_boot(c.env,{WG,OV}),'WG-SEED-NO-CACHE')
  end
  eq(hosts(),nil);eq(entry().uses,0)
end)
test('seed skips a tunnel already up and the window',function()
  local c=world();put_cache();c.b.up[WG.id]=true
  eq(w.seed_boot(c.env,{WG,OV}),'WG-SEED-NO-CACHE')
  c.b.up={};c.t=601.0
  eq(w.seed_boot(c.env,{WG,OV}),'WINDOW');eq(hosts(),nil)
end)
test('an ambiguous host is never seeded',function()
  local c=world()
  local wg2={id='wireguard:peer_7',interface='wgclient2'}
  local e1=canon.object({interface='wgclient1',host=HOST,port=51820,pub=PUB,ip=IP,verified_at=WALL-60,uses=0})
  local e2=canon.object({interface='wgclient2',host=HOST,port=51820,pub=PUB,ip='203.0.113.9',verified_at=WALL-60,uses=0})
  write(w.WG_CACHE_PATH,canon.encode(canon.object({v=1,entries=canon.object({[WG.id]=e1,[wg2.id]=e2})})))
  eq(w.seed_boot(c.env,{WG,wg2}),'AMBIGUOUS');eq(hosts(),nil)
end)
test('missing backend methods do nothing',function()
  local c=world();put_cache()
  local env={run=c.env.run,backend={carry_pair=function() return {WG} end}}
  eq(w.seed_boot(env,{WG}),'NONE');eq(w.refresh(env),'NONE');eq(entry().uses,0)
end)

-- WAN up
test('WAN up: the seed goes first, then the kick and the handshake',function()
  local c=world();seeded(c);c.b.shake_at=67.3;c.b.up[WG.id]=true  -- a12-30: the handshake counts with netifd's 'up'
  eq(w.seed_wan_up(c.env,true),'HANDSHAKE');eq(hosts(),nil)
  eq(c.calls[1],'kick wgclient1');eq(c.calls[2],'reload');eq(#c.calls,2);eq(calls_of(c,'restart '..WG.id),0)
  eq(w.seed_tick(c.env),'DONE')
end)
test('WAN up: a wrong IP restarts once and is forgotten',function()
  local c=world();seeded(c);c.b.answer={'198.51.100.9'}
  eq(w.seed_wan_up(c.env,true),'WRONG');eq(calls_of(c,'restart '..WG.id),1);eq(entry(),nil)
  eq(w.seed_wan_up(c.env,true),'DONE')
  c.t=100.0;eq(w.seed_tick(c.env),'DONE');eq(calls_of(c,'restart '..WG.id),1)
end)
test('WAN up: no handshake falls back once within the bound',function()
  local c=world();seeded(c);c.b.answer=nil
  eq(w.seed_wan_up(c.env,true),'WG-SEED-NO-HANDSHAKE');eq(calls_of(c,'restart '..WG.id),1)
  ok(c.t>=67.0+w.WG_SEED_HOLD-1e-9 and c.t<67.0+w.WG_SEED_HOLD+0.5,'bound '..c.t)
  ok(entry()~=nil,'kept')
end)
test('WAN up: a stock resolution is left alone',function()
  local c=world();seeded(c);c.b.peer.ip='198.51.100.9'
  eq(w.seed_wan_up(c.env,true),'STOCK');eq(calls_of(c,'kick wgclient1'),0);eq(calls_of(c,'restart '..WG.id),0)
end)
test('WAN up: a handshake already there needs no kick',function()
  local c=world();seeded(c);c.b.peer.handshake=WALL-2;c.b.up[WG.id]=true
  eq(w.seed_wan_up(c.env,true),'HANDSHAKE');eq(calls_of(c,'kick wgclient1'),0)
end)
test('a1230 a handshake before netifd up keeps the seed',function()
  local c=world();seeded(c);c.b.peer.handshake=WALL-2
  eq(w.seed_wan_up(c.env,false),'WAIT');eq(hosts(),IP..' '..HOST..'\n');eq(calls_of(c,'restart '..WG.id),0)
  c.t=75.0;eq(w.seed_tick(c.env),'WAIT');ok(hosts()~=nil)
  c.b.up[WG.id]=true
  eq(w.seed_tick(c.env),'HANDSHAKE');eq(hosts(),nil);eq(w.seed_tick(c.env),'DONE')
end)
test('a1230 the kicked handshake also waits for netifd',function()
  local c=world();seeded(c);c.b.shake_at=67.3
  eq(w.seed_wan_up(c.env,false),'WAIT');eq(calls_of(c,'kick wgclient1'),1);ok(hosts()~=nil)
end)
test('a1230 the wait for up is bounded',function()
  local c=world();seeded(c);c.b.peer.handshake=WALL-2
  eq(w.seed_wan_up(c.env,false),'WAIT')
  c.t=67.0+w.WG_SEED_UP_HOLD+1
  eq(w.seed_tick(c.env),'HANDSHAKE');eq(hosts(),nil);eq(calls_of(c,'restart '..WG.id),0)
end)
test('WAN up: no seed, no action',function()
  local c=world();eq(w.seed_wan_up(c.env,true),'NONE');eq(#c.calls,0)
end)

-- tick
test('tick: the backstop when the hotplug is missed',function()
  local c=world();seeded(c)
  eq(w.seed_tick(c.env),'WAIT');ok(hosts()~=nil,'held');eq(calls_of(c,'kick wgclient1'),1)
  eq(w.seed_tick(c.env),'WAIT')
  c.t=67.0+w.WG_SEED_HOLD+1.5;eq(w.seed_tick(c.env),'WG-SEED-NO-HANDSHAKE');eq(hosts(),nil);eq(calls_of(c,'restart '..WG.id),1)
  c.t=c.t+4.0;eq(w.seed_tick(c.env),'DONE');eq(calls_of(c,'restart '..WG.id),1)
end)
test('tick: the backstop when the hotplug process died after its claim',function()
  local c=world();seeded(c);sh("mkdir -p '"..w.WG_SEED_CLAIMS.."/wan'")
  eq(w.seed_tick(c.env),'CLAIMED');ok(hosts()~=nil)
  c.t=70.5;eq(w.seed_tick(c.env),'WAIT')
  c.t=67.0+w.WG_SEED_HOLD+1.5;eq(w.seed_tick(c.env),'WG-SEED-NO-HANDSHAKE');eq(hosts(),nil);eq(calls_of(c,'restart '..WG.id),1)
end)
test('tick: the window end without a WAN clears the seed',function()
  local c=world();seeded(c);c.b.wan=false;c.t=601.0
  eq(w.seed_tick(c.env),'WINDOW');eq(hosts(),nil);eq(w.seed_tick(c.env),'DONE')
end)
test('tick: a leftover seed without state goes after the window',function()
  local c=world();write(w.WG_SEED_HOSTS,IP..' '..HOST..'\n')
  eq(w.seed_tick(c.env),'NONE');ok(hosts()~=nil)
  c.t=601.0;eq(w.seed_tick(c.env),'NONE');eq(hosts(),nil)
end)

-- a12-27 finding 1/6/7 (Python: A1227HoldTests / A1227BoundTests)
local function late(c)
  put_cache();c.b.wan=true;c.t=70.0
  eq(w.seed_boot(c.env,{WG,OV}),'SEEDED')
end
test('a1227 seed_boot acts with the WAN already up',function()
  local c=world();late(c)
  eq(hosts(),IP..' '..HOST..'\n');eq(entry().uses,1);eq(w.seed_boot(c.env,{WG,OV}),'ALREADY')
end)
test('a1227 a late seed is held until the handshake, then removed',function()
  local c=world();late(c)
  c.b.peer={pub=PUB,ip=IP,port=51820,handshake=0}
  c.t=75.0;eq(w.seed_tick(c.env),'WAIT');ok(hosts()~=nil);eq(calls_of(c,'kick wgclient1'),1)
  c.t=80.0;eq(w.seed_tick(c.env),'WAIT');eq(calls_of(c,'kick wgclient1'),1)
  c.b.peer.handshake=WALL-1;c.b.up[WG.id]=true
  eq(w.seed_tick(c.env),'HANDSHAKE');eq(hosts(),nil);eq(calls_of(c,'restart '..WG.id),0);eq(w.seed_tick(c.env),'DONE')
end)
test('a1227 a late seed goes at the deadline with one restart',function()
  local c=world();late(c)
  c.b.peer={pub=PUB,ip=IP,port=51820,handshake=0};c.b.answer={'198.51.100.9'}
  c.t=70.0+w.WG_SEED_HOLD+1.5
  eq(w.seed_tick(c.env),'WRONG');eq(hosts(),nil);eq(entry(),nil);eq(calls_of(c,'restart '..WG.id),1)
end)
test('a1227 the WAN ifup hotplug never removes the seed without a handshake',function()
  local c=world();seeded(c)
  eq(w.seed_wan_up(c.env,false),'WAIT');eq(hosts(),IP..' '..HOST..'\n')
  eq(w.seed_wan_up(c.env,false),'CLAIMED');ok(hosts()~=nil)
end)
test('a1227 a hotplug before the seed leaves a fresh seed alone',function()
  local c=world();eq(w.seed_wan_up(c.env,true),'NONE')
  put_cache();c.b.wan=true
  eq(w.seed_boot(c.env,{WG,OV}),'SEEDED');ok(hosts()~=nil)
end)
test('a1227 a peer on another address releases the seed',function()
  local c=world();late(c);c.b.peer={pub=PUB,ip='198.51.100.9',port=51820,handshake=0}
  eq(w.seed_tick(c.env),'STOCK');eq(hosts(),nil)
end)
test('a1227 an oversized cache is no cache',function()
  local c=world();put_cache()
  write(w.WG_CACHE_PATH,read(w.WG_CACHE_PATH):sub(1,-2)..',"pad":"'..string.rep('x',2*1024*1024)..'"}')
  eq(next(w.load()),nil);eq(w.seed_boot(c.env,{WG,OV}),'WG-SEED-NO-CACHE');eq(hosts(),nil)
end)
test('a1227 a state without the hosts line does not block a reseed',function()
  local c=world();put_cache()
  local seed=canon.object({host=HOST,port=51820,pub=PUB,ip=IP,interface='wgclient1'})
  write(w.WG_SEED_STATE,canon.encode(canon.object({seeded=canon.object({[WG.id]=seed}),seeded_at=canon.float(56.0)})))
  eq(hosts(),nil);eq(w.seed_boot(c.env,{WG,OV}),'SEEDED');ok(hosts()~=nil)
end)

-- refresh
local function live(c,shake)
  c.t=120.0;c.b.up[WG.id]=true;c.b.wan=true
  c.b.peer={pub=PUB,ip=IP,port=51820,handshake=WALL-(shake or 20)}
end
test('refresh only from a verified resolution',function()
  local c=world();live(c);c.b.answer={'198.51.100.9'}
  eq(w.refresh(c.env),'NONE');eq(entry(),nil)
  c.t=181.0;c.b.answer={IP,'203.0.113.8'}
  eq(w.refresh(c.env),'REFRESHED')
  local e=entry()
  eq(e.interface,'wgclient1');eq(e.host,HOST);eq(e.port,51820);eq(e.pub,PUB);eq(e.ip,IP);eq(e.verified_at,WALL);eq(e.uses,0)
  local n=0;for _ in pairs(e) do n=n+1 end;eq(n,7,'fields')
  eq(string.sub(c.logs[#c.logs],1,35),'WG-SEED-CACHE: wireguard:peer_2009 ')
  eq(w.refresh(c.env),'DONE')
end)
test('refresh refuses',function()
  for _,case in ipairs({{'seed','SEED'},{'stale','NONE'},{'pub','NONE'},{'port','NONE'},{'early','EARLY'},{'gate','GATE'},{'noshake','NONE'},
      {'down','NONE'},{'nxdomain','NONE'}}) do
    local c=world();live(c);local allowed=nil
    local k=case[1]
    if k=='seed' then write(w.WG_SEED_HOSTS,IP..' '..HOST..'\n') end
    if k=='stale' then c.b.peer.handshake=WALL-1000 end
    if k=='pub' then c.b.peer.pub=PUB2 end
    if k=='port' then c.b.peer.port=51821 end
    if k=='early' then c.t=60.0 end
    if k=='gate' then allowed=function() return false end end
    if k=='noshake' then c.b.peer.handshake=0 end
    if k=='down' then c.b.up={} end
    if k=='nxdomain' then c.b.answer={} end
    eq(w.refresh(c.env,allowed),case[2],k);eq(entry(),nil,k)
  end
end)
test('refresh tries are bounded and spaced per day',function()
  local c=world();live(c);c.b.answer=nil
  local none=0
  for step=0,11 do c.t=120.0+step*30;if w.refresh(c.env)=='NONE' then none=none+1 end end
  eq(none,w.WG_REFRESH_TRIES);eq(calls_of(c,'resolve '..HOST),w.WG_REFRESH_TRIES)
  c.t=86400.0+120;c.b.answer={IP}
  eq(w.refresh(c.env),'REFRESHED')
end)
test('refresh resets the use count and rewrites at most daily',function()
  local c=world();put_cache(3600,2);live(c)
  eq(w.refresh(c.env),'REFRESHED');eq(entry().uses,0)
  c.t=86400.0+120;c.wall=WALL+3600;c.b.peer.handshake=WALL+3600-10
  eq(w.refresh(c.env),'FRESH');eq(entry().verified_at,WALL)
  c.t=2*86400.0+120;c.wall=WALL+86400;c.b.peer.handshake=WALL+86400-10
  eq(w.refresh(c.env),'REFRESHED');eq(entry().verified_at,WALL+86400)
end)

-- Stop
test('Stop removes seed, state, claims and cache and gives the peer back',function()
  local c=world();seeded(c);c.b.wan=false;sh("mkdir -p '"..w.WG_SEED_CLAIMS.."/wan'")
  ok(w.present())
  eq(w.stop(c.env),'STOPPED')
  eq(hosts(),nil);eq(entry(),nil);ok(not exists(w.WG_SEED_STATE));ok(not exists(w.WG_SEED_CLAIMS))
  eq(calls_of(c,'restart '..WG.id),1);ok(not w.present())
  eq(w.seed_wan_up(c.env,true),'NONE')
end)
test('Stop after a handshake restarts nothing',function()
  local c=world();seeded(c);c.b.peer.handshake=WALL-3
  eq(w.stop(c.env),'STOPPED');eq(calls_of(c,'restart '..WG.id),0)
end)

-- a12-31 (owner 15.11.2026; plug P4): under Stop the seed hosts line (RAM) is KEPT through the boot window until the normal release (netifd
-- up, at most WG_SEED_UP_HOLD s after the WAN), then removed; no kick, no restart, no cache write. Python twin: StopBootTests
local function stopped(c)
  put_cache()
  eq(w.seed_boot(c.env,{WG,OV},true),'SEEDED','seeded under Stop')
  c.b.peer={pub=PUB,ip=IP,port=51820,handshake=0}
  c.calls={};c.t=67.0;c.b.wan=true
end
-- a12-41: at most the one Stop re-kick (a restart), never a wg kick
local function no_kick_or_restart(c) local n=0;for _,x in ipairs(c.calls) do if x:match('^kick') then return false end;if x:match('^restart') then n=n+1 end end;return n<=1 end
local function logged(c,text) for _,x in ipairs(c.logs) do if x:find(text,1,true) then return true end end;return false end
test('a1231 boot under Stop seeds and logs',function()
  local c=world();stopped(c)
  eq(hosts(),IP..' '..HOST..'\n');ok(logged(c,'WG-SEED-KEPT-STOP'));eq(entry().uses,1)
end)
test('a1231 the seed is kept until netifd up, then removed without kick or restart',function()
  local c=world();stopped(c)
  eq(w.seed_wan_up(c.env,false),'WAIT')
  c.t=100.0;eq(w.seed_tick(c.env),'WAIT');ok(hosts()~=nil)
  c.b.up[WG.id]=true;c.b.peer.handshake=WALL-1
  eq(w.seed_tick(c.env),'UP');eq(hosts(),nil);ok(no_kick_or_restart(c))
end)
test('a1231 the hold is bounded after the WAN',function()
  local c=world();stopped(c)
  eq(w.seed_wan_up(c.env,false),'WAIT')
  c.t=67.0+w.WG_SEED_UP_HOLD+1
  eq(w.seed_tick(c.env),'RELEASED');eq(hosts(),nil);ok(no_kick_or_restart(c))
end)
test('a1231 owner Stop after the hold removes everything of ours but the cache',function()
  local c=world();stopped(c);c.t=200.0;c.b.up[WG.id]=true
  w.seed_tick(c.env)
  ok(w.present(true))
  eq(w.stop(c.env,true),'STOPPED')
  eq(hosts(),nil);ok(entry()~=nil);ok(not exists(w.WG_SEED_STATE));ok(not exists(w.WG_SEED_CLAIMS));ok(not w.present(true))
end)
test('a1231 owner Stop inside the boot window keeps a held seed',function()
  local c=world();seeded(c)
  eq(w.stop(c.env,true),'HELD');eq(hosts(),IP..' '..HOST..'\n')
  eq(w.stop(c.env,true),'HELD')
  local n=0;for _,x in ipairs(c.logs) do if x:find('WG-SEED-KEPT-STOP',1,true) then n=n+1 end end
  eq(n,1);ok(no_kick_or_restart(c))
  c.b.up[WG.id]=true;c.t=70.0
  eq(w.seed_tick(c.env),'UP');eq(hosts(),nil)
end)
test('a1231 owner Stop after the window removes the seed as before',function()
  local c=world();seeded(c);c.t=w.WG_SEED_WINDOW+5
  eq(w.stop(c.env,true),'STOPPED');eq(hosts(),nil)
end)
test('a1231 other gates still remove the cache and the seed',function()
  local c=world();seeded(c)
  eq(w.stop(c.env),'STOPPED');eq(hosts(),nil);eq(entry(),nil)
end)

-- a12-41 (plug a1239 P4/P8, WG-SEED-NO-REKICK): under Stop the seeded member that is down, has no handshake and sees the WAN up is
-- restarted through netifd ONCE per boot, seed kept; never when up / handshake / after gl_nudge's claim / late / without Stop.
-- Python twin: A1241StopRekickTests
local function restarts(c) return calls_of(c,'restart '..WG.id) end
local function rekick_lines(c) local o={};for _,x in ipairs(c.logs) do if x:sub(1,20)=='WG-SEED-STOP-REKICK:' then o[#o+1]=x end end;return o end
local function seed_stop(c,at,wan,peer)
  put_cache();c.t=at or 72.0;c.b.wan=(wan~=false)
  if peer~=nil then c.b.peer=peer end
  return w.seed_boot(c.env,{WG,OV},true)
end
-- a12-43 (plug -41 P4 43497): never a restart under Stop; the old condition logs once; no KEPT-STOP seed from GL_QUIET_FROM or while GL
-- rotates; a held seed goes when GL's rotation starts. Python twin: A1241StopRekickTests (a1243 cases)
test('a1243 the old condition only logs once and keeps the seed',function()
  local c=world();eq(seed_stop(c),'SEEDED')
  eq(restarts(c),0);eq(hosts(),IP..' '..HOST..'\n')
  eq(#rekick_lines(c),1);eq(rekick_lines(c)[1],'WG-SEED-STOP-REKICK: '..WG.id..' not up and no handshake with the seed in place at 72.0 s; no netifd restart '
    ..'(the early stock reload is the one boot action, GL finishes its own start)')
  for _,x in ipairs(c.calls) do ok(not x:match('^kick'),'no wg kick') end
  for _,t in ipairs({73.0,74.0}) do c.t=t;w.seed_tick(c.env);w.seed_wan_up(c.env,false) end
  eq(restarts(c),0);eq(#rekick_lines(c),1)
  ok(os.execute("test -d '"..w.GL_NUDGE_CLAIM.."'")~=0,'the nudge claim is never taken')
end)
test('a1243 no peer or no handshake is never restarted',function()
  for _,peer in ipairs({false,{pub=PUB,ip=IP,port=51820,handshake=0}}) do
    local c=world();eq(seed_stop(c,72.0,true,peer or nil),'SEEDED');eq(restarts(c),0);eq(#rekick_lines(c),1)
  end
end)
test('a1243 the WAN comes later: the first decision pass logs, no restart',function()
  local c=world();eq(seed_stop(c,56.0,false),'SEEDED')
  c.t=70.0;c.b.wan=true
  eq(w.seed_wan_up(c.env,false),'WAIT')
  c.t=73.0;w.seed_tick(c.env);eq(restarts(c),0);eq(#rekick_lines(c),1)
end)
test('a1241 nothing when up, shaken, late or without the WAN',function()
  local c=world();c.b.up[WG.id]=true;eq(seed_stop(c),'WG-SEED-NO-CACHE');eq(#rekick_lines(c),0)
  c=world();eq(seed_stop(c,72.0,true,{pub=PUB,ip=IP,port=51820,handshake=WALL-2}),'SEEDED');eq(#rekick_lines(c),0)
  c=world();eq(seed_stop(c,w.GL_QUIET_FROM),'LATE');eq(hosts(),nil)  -- a12-43: GL's own start window
  c=world();eq(seed_stop(c,72.0,false),'SEEDED');eq(restarts(c),0);eq(#rekick_lines(c),0)
end)
test('a1243 no seed while GL rotates; a held seed goes when it starts',function()
  local gn=require('gl_nudge')
  local c=world();gn.switching=function() return true end
  eq(seed_stop(c,60.0),'SWITCHING');eq(hosts(),nil)
  c=world();eq(seed_stop(c,60.0,false),'SEEDED')
  c.t=70.0;c.b.wan=true;gn.switching=function() return true end
  eq(w.seed_wan_up(c.env,false),'SWITCHING');eq(hosts(),nil)
  local found=false
  for _,x in ipairs(c.logs) do if x=='WG-SEED-KEPT-STOP: '..WG.id..' released (SWITCHING) at 70.0 s' then found=true end end
  ok(found,'released (SWITCHING) line');eq(restarts(c),0)
end)
test('a1241 not under Auto or other boots',function()
  local c=world();put_cache();c.t=72.0;c.b.wan=true
  eq(w.seed_boot(c.env,{WG,OV}),'SEEDED');w.seed_tick(c.env)
  eq(restarts(c),0);eq(#rekick_lines(c),0)
end)

-- a12-33 (plug P4 a1231: uses=3 from 10:22 on although Auto ran): a handshake of the peer on the SEEDED address with the seeded key resets
-- the use count (HANDSHAKE in decide, UP in stop_pass); RELEASED never does. Under Stop every outcome but SEEDED leaves
-- WG-SEED-KEPT-STOP-SKIP: <status> (<member> <reason>). Python twin: A1233SeedResetTests
local function boot33(c,stop)
  os.remove(w.WG_SEED_HOSTS);os.remove(w.WG_SEED_TMP);os.remove(w.WG_SEED_STATE);sh("rm -rf '"..w.WG_SEED_CLAIMS.."'")
  c.t=56.0;c.b.wan=false;c.b.peer=nil;c.b.up={};c.calls={};c.logs={}
  local status=w.seed_boot(c.env,{WG,OV},stop)
  if status~='SEEDED' then return status,nil end
  c.t=67.0;c.b.wan=true
  c.b.peer={pub=PUB,ip=IP,port=51820,handshake=WALL-1};c.b.up[WG.id]=true
  return status,w.seed_wan_up(c.env,false)
end
local function skip_lines(c) local o={};for _,x in ipairs(c.logs) do if x:sub(1,23)=='WG-SEED-KEPT-STOP-SKIP:' then o[#o+1]=x end end;return o end
local function one(list,want,msg) eq(#list,1,(msg or '')..' count');eq(list[1],want,msg) end
test('a1233 P4 P1 P4 P1 P4: seeded in every P4, the use count reset by each proof',function()
  local c=world();put_cache()
  local want={{'SEEDED','UP'},{'SEEDED','HANDSHAKE'},{'SEEDED','UP'},{'SEEDED','HANDSHAKE'},{'SEEDED','UP'}}
  for i,stop in ipairs({true,false,true,false,true}) do
    local status,decided=boot33(c,stop)
    eq(status,want[i][1],'boot '..i);eq(decided,want[i][2],'boot '..i);eq(entry().uses,0,'uses after boot '..i)
    local reset=false;for _,x in ipairs(c.logs) do if x:sub(-12)==', uses reset' then reset=true end end
    ok(reset,'reset logged in boot '..i)
  end
  ok(no_kick_or_restart(c))
end)
test('a1233 an exhausted entry is skipped for uses',function()
  local c=world();put_cache(3600,w.WG_CACHE_MAX_USES)
  local status,decided=boot33(c,true)
  eq(status,'WG-SEED-NO-CACHE');eq(decided,nil)
  one(skip_lines(c),'WG-SEED-KEPT-STOP-SKIP: WG-SEED-NO-CACHE ('..WG.id..' uses) at 56 s');eq(hosts(),nil)
end)
test('a1233 skip reasons under Stop',function()
  for _,case in ipairs({{'missing',nil},{'expired',{w.WG_CACHE_MAX_AGE+10,0,nil}},{'profile',{3600,0,{host='other.example'}}},
                        {'invalid',{3600,0,{ip='not-an-ip'}}}}) do
    local c=world()
    if case[2]~=nil then put_cache(case[2][1],case[2][2],case[2][3]) end
    eq(boot33(c,true),'WG-SEED-NO-CACHE',case[1])
    one(skip_lines(c),'WG-SEED-KEPT-STOP-SKIP: WG-SEED-NO-CACHE ('..WG.id..' '..case[1]..') at 56 s',case[1])
  end
end)
test('a1233 every member already up is skip UP',function()
  local c=world();put_cache();c.b.up[WG.id]=true;c.logs={}
  eq(w.seed_boot(c.env,{WG,OV},true),'WG-SEED-NO-CACHE')
  one(skip_lines(c),'WG-SEED-KEPT-STOP-SKIP: WG-SEED-NO-CACHE ('..WG.id..' UP) at 56 s');eq(entry().uses,0)
end)
test('a1233 other statuses are logged under Stop and never without it',function()
  local c=world();put_cache();c.t=w.WG_SEED_WINDOW+1
  eq(w.seed_boot(c.env,{WG,OV},true),'WINDOW')
  one(skip_lines(c),'WG-SEED-KEPT-STOP-SKIP: WINDOW at '..string.format('%d',w.WG_SEED_WINDOW+1)..' s')
  c.logs={};c.t=56.0;c.b.contract=false
  eq(w.seed_boot(c.env,{WG,OV},true),'CONTRACT');one(skip_lines(c),'WG-SEED-KEPT-STOP-SKIP: CONTRACT at 56 s')
  c.logs={};eq(w.seed_boot(c.env,{WG,OV}),'CONTRACT');eq(#skip_lines(c),0)
  c.b.contract=true;w.WG_SEED_ENABLED=false
  eq(w.seed_boot(c.env,{WG,OV},true),'OFF');w.WG_SEED_ENABLED=true
  eq(#skip_lines(c),0,'switched off: silent')
end)
test('a1233 RELEASED without netifd up never resets',function()
  local c=world();put_cache()
  eq(w.seed_boot(c.env,{WG,OV},true),'SEEDED')
  c.b.peer={pub=PUB,ip=IP,port=51820,handshake=WALL-1};c.b.wan=true;c.t=67.0
  eq(w.seed_wan_up(c.env,false),'WAIT')
  c.t=67.0+w.WG_SEED_UP_HOLD+1
  eq(w.seed_tick(c.env),'RELEASED');eq(entry().uses,1)
  for _,x in ipairs(c.logs) do ok(not x:find('uses reset',1,true),x) end
end)
test('a1233 UP without the proof on the seeded address never resets',function()
  for _,case in ipairs({{'no handshake',{pub=PUB,ip=IP,port=51820,handshake=0}},{'another address',{pub=PUB,ip='203.0.113.9',port=51820,handshake=WALL-1}},
                        {'another key',{pub=PUB2,ip=IP,port=51820,handshake=WALL-1}}}) do
    local c=world();put_cache()
    eq(w.seed_boot(c.env,{WG,OV},true),'SEEDED',case[1])
    c.b.peer=case[2];c.b.wan=true;c.b.up[WG.id]=true;c.t=67.0
    eq(w.seed_wan_up(c.env,false),'UP',case[1]);eq(entry().uses,1,case[1])
  end
end)
test('a1233 the reset touches only the matching entry',function()
  local c=world();put_cache()
  eq(w.seed_boot(c.env,{WG,OV},true),'SEEDED')
  put_cache(3600,2,{ip='203.0.113.9'})
  c.b.peer={pub=PUB,ip=IP,port=51820,handshake=WALL-1};c.b.wan=true;c.b.up[WG.id]=true;c.t=67.0
  eq(w.seed_wan_up(c.env,false),'UP');eq(entry().ip,'203.0.113.9');eq(entry().uses,2)
end)

-- power cut at every step (RAM gone, the flash cache old or new, never torn)
local function cut(c)
  os.remove(w.WG_SEED_HOSTS);os.remove(w.WG_SEED_TMP);os.remove(w.WG_SEED_STATE);sh("rm -rf '"..w.WG_SEED_CLAIMS.."'")
  c.t=56.0;c.b.wan=false;c.calls={};c.b.peer=nil;c.b.shake_at=nil
end
test('cut after the use count, before the seed',function()
  local c=world();put_cache()
  local real_open=io.open
  io.open=function(path,mode) if string.sub(path,1,#w.WG_SEED_STATE+4)==w.WG_SEED_STATE..'.tmp' then error('cut',0) end;return real_open(path,mode) end
  local status=w.seed_boot(c.env,{WG,OV})
  io.open=real_open
  eq(status,'WG-SEED-STATE-WRITE');eq(entry().uses,1);eq(hosts(),nil)
  cut(c)
  eq(w.seed_boot(c.env,{WG,OV}),'SEEDED');eq(entry().uses,2)
end)
test('cut while seeded and before the WAN, three times: expired',function()
  local c=world();put_cache()
  local got={}
  for i=1,4 do got[i]=w.seed_boot(c.env,{WG,OV});cut(c) end
  eq(table.concat(got,','),'SEEDED,SEEDED,SEEDED,WG-SEED-NO-CACHE');eq(hosts(),nil)
end)
test('cut during the cache write keeps the old file',function()
  local c=world();put_cache(3600,1)
  local old=read(w.WG_CACHE_PATH)
  w.durable_write=function() error('durable: cut',0) end
  eq(w.seed_boot(c.env,{WG,OV}),'WG-SEED-CACHE-WRITE')
  w.durable_write=ORIG.durable_write
  eq(read(w.WG_CACHE_PATH),old);eq(hosts(),nil)
end)
test('a torn or foreign cache is no cache',function()
  local c=world()
  for _,text in ipairs({'{"v":1,"entries":{"wireguard:peer_2009":{"ip":"203.0','','[]','{"v":2,"entries":{}}','{"v":1,"entries":[]}'}) do
    write(w.WG_CACHE_PATH,text)
    eq(w.seed_boot(c.env,{WG,OV}),'WG-SEED-NO-CACHE');eq(hosts(),nil)
  end
end)
test('cut after the WAN claim, before any decision',function()
  local c=world();seeded(c);sh("mkdir -p '"..w.WG_SEED_CLAIMS.."/wan'")
  cut(c)
  eq(w.seed_tick(c.env),'NONE')
  eq(w.seed_boot(c.env,{WG,OV}),'SEEDED')
  c.b.peer={pub=PUB,ip=IP,port=51820,handshake=0};c.t=67.0;c.b.wan=true;c.b.shake_at=67.2;c.b.up[WG.id]=true
  eq(w.seed_wan_up(c.env,true),'HANDSHAKE')
end)
test('cut during the refresh write keeps the old entry',function()
  local c=world();put_cache(3600,2)
  c.t=120.0;c.b.up[WG.id]=true;c.b.wan=true;c.b.peer={pub=PUB,ip=IP,port=51820,handshake=WALL-20}
  w.durable_write=function() error('durable: cut',0) end
  eq(w.refresh(c.env),'WG-SEED-CACHE-WRITE')
  w.durable_write=ORIG.durable_write
  eq(entry().uses,2)
end)

-- parsers (Python: ParserTests)
test('ipv4 and names',function()
  eq(w.ipv4('203.0.113.7'),'203.0.113.7')
  for _,bad in ipairs({'203.0.113.07','256.1.1.1','127.0.0.1','0.1.2.3','169.254.1.1','224.0.0.1','1.2.3','1.2.3.4 '}) do eq(w.ipv4(bad),nil,bad) end
  eq(w.ipv4(nil),nil);eq(w.ipv4(7),nil)
  ok(w.valid_host('vpn-1.example.com'))
  for _,bad in ipairs({'localhost','1.2.3.4','-a.example','a..example','VPN.example','a_b.example',string.rep('x',64)..'.example'}) do ok(not w.valid_host(bad),bad) end
  local h,p=w.endpoint('VPN.Example.com:51820');eq(h,'vpn.example.com');eq(p,51820)
  for _,bad in ipairs({'vpn.example.com','vpn.example.com:0','vpn.example.com:65536','1.2.3.4:51820','[2001:db8::1]:51820','a b:1'}) do eq(w.endpoint(bad),nil,bad) end
end)
test('parse_peer',function()
  local p=w.parse_peer(PUB..'\t203.0.113.7:51820\n',PUB..'\t0\n')
  eq(p.pub,PUB);eq(p.ip,IP);eq(p.port,51820);eq(p.handshake,0)
  eq(w.parse_peer(PUB..'\t203.0.113.7:51820\n',PUB..'\t1762900000\n').handshake,1762900000)
  for _,case in ipairs({{PUB..'\t(none)\n',PUB..'\t0\n'},{PUB..'\t[2001:db8::1]:51820\n',PUB..'\t0\n'},
      {PUB..'\t203.0.113.7:51820\n'..PUB2..'\t203.0.113.8:51820\n',PUB..'\t0\n'..PUB2..'\t0\n'},
      {PUB..'\t203.0.113.7:51820\n',PUB2..'\t0\n'},{'',''},{PUB..'\t203.0.113.7:51820\n',PUB..'\t-1\n'}}) do
    eq(w.parse_peer(case[1],case[2]),nil)
  end
end)
test('parse_nslookup',function()
  local good='Server:\t\t127.0.0.1\nAddress:\t127.0.0.1:53\n\nNon-authoritative answer:\nName:\tvpn.example\nAddress: 203.0.113.7\n\nNon-authoritative answer:\nName:\tvpn.example\nAddress: 2001:db8::7\n'
  local a=w.parse_nslookup(good);eq(#a,1);eq(a[1],'203.0.113.7')
  eq(#w.parse_nslookup("Server:\t\t127.0.0.1\nAddress:\t127.0.0.1:53\n\n** server can't find vpn.example: NXDOMAIN\n"),0)
  eq(w.parse_nslookup(';; connection timed out; no servers could be reached\n'),nil)
  eq(w.parse_nslookup('Server:\t\t127.0.0.1\nAddress:\t127.0.0.1:53\n'),nil)
end)
test('conf_ok',function()
  local key=string.rep('k',43)..'='
  local good='[Interface]\nPrivateKey = '..key..'\nListenPort = 51820\nFwMark = 0x1000\n\n[Peer]\nPublicKey = '..PUB..'\nAllowedIPs = 0.0.0.0/0\nEndpoint = 203.0.113.7:51820\n'
  ok(w.conf_ok(good,PUB));ok(not w.conf_ok(good,PUB2));ok(not w.conf_ok('',PUB))
  ok(not w.conf_ok(good..'\n[Peer]\nPublicKey = '..PUB2..'\nEndpoint = 1.2.3.4:1\n',PUB))
  ok(not w.conf_ok((string.gsub(good,'Endpoint = 203%.0%.113%.7:51820\n','')),PUB))
  ok(not w.conf_ok((string.gsub(good,'PrivateKey = [^\n]+\n','')),PUB))
end)
test('contract_ok',function()
  local conf='# auto-generated\nno-resolv\naddn-hosts=/tmp/hosts\n'
  ok(w.contract_ok('search lan\nnameserver 127.0.0.1\nnameserver ::1\n',{'x',conf}))
  ok(not w.contract_ok('nameserver 192.168.8.1\nnameserver 127.0.0.1\n',{conf}))
  ok(not w.contract_ok('nameserver 127.0.0.1\n',{'addn-hosts=/tmp/hosts/dhcp.cfg01411c\n'}))
  ok(not w.contract_ok(nil,{conf}))
end)

-- wiring (Python: WiringTests)
local keys={'own_gate','carry_session_live','carry_marker','FAST_CARRY_WINDOW'}
local orig={};for _,k in ipairs(keys) do orig[k]=pair[k] end
local orig_seed_boot=w.seed_boot
test('own_boot_start seeds before the start',function()
  local c=world();local order={}
  pair.own_gate=function() return nil,nil end
  pair.carry_session_live=function() return false end
  pair.carry_marker=function() return nil end
  w.seed_boot=function(env,down) local ids={};for _,m in ipairs(down) do ids[#ids+1]=m.id end;order[#order+1]='seed '..table.concat(ids,',');return 'SEEDED' end
  c.b.own_install=function() return '5100' end
  c.b.tunnel_start=function(m) order[#order+1]='start '..m.id;return true end
  local status=pair.own_boot_start(c.env)
  w.seed_boot=orig_seed_boot
  eq(status,'STARTED');eq(table.concat(order,'|'),'seed '..WG.id..','..OV.id..'|start '..WG.id..'|start '..OV.id)
end)
test('a1226 own_boot_start seeds the remembered address before the start',function()
  local c=world();put_cache();local order={}
  pair.own_gate=function() return nil,nil end
  pair.carry_session_live=function() return false end
  pair.carry_marker=function() return nil end
  local real_reload=c.b.dns_reload
  c.b.dns_reload=function() order[#order+1]='reload '..tostring(hosts());return real_reload() end
  c.b.own_install=function() return '5100' end
  c.b.tunnel_start=function(m) order[#order+1]='start '..m.id..' '..tostring(hosts());return true end
  eq(pair.own_boot_start(c.env),'STARTED')
  local line=IP..' '..HOST..'\n'
  eq(table.concat(order,'|'),'reload '..line..'|start '..WG.id..' '..line..'|start '..OV.id..' '..line)
  eq(entry().uses,1)
end)
test('own_boot_start with the real seed off changes nothing',function()
  local c=world();put_cache();w.WG_SEED_ENABLED=false
  pair.own_gate=function() return nil,nil end
  pair.carry_session_live=function() return false end
  pair.carry_marker=function() return nil end
  c.b.own_install=function() return '5100' end
  c.b.tunnel_start=function() return true end
  eq(pair.own_boot_start(c.env),'STARTED');eq(hosts(),nil);eq(entry().uses,0)
end)
local function boot_world(c,reason)
  pair.own_gate=function() return reason,nil end
  pair.carry_session_live=function() return false end
  pair.carry_marker=function() return nil end
  c.b.own_install=function() return '5100' end
  c.started={}
  c.b.tunnel_start=function(m) c.started[#c.started+1]=m.id;return true end
end
test('a1231 own_boot_start under Stop seeds only and starts nothing',function()
  local c=world();put_cache();boot_world(c,'BOOT-CARRY-NOT-WANTED')
  eq(pair.own_boot_start(c.env),'BOOT-CARRY-NOT-WANTED')
  eq(hosts(),IP..' '..HOST..'\n');eq(#c.started,0)
end)
test('a1231 own_boot_start under other closed gates seeds nothing',function()
  for _,reason in ipairs({'MODE','JOURNAL','BOOT-CARRY-PLATFORM'}) do
    local c=world();put_cache();boot_world(c,reason)
    eq(pair.own_boot_start(c.env),reason);eq(hosts(),nil)
  end
end)
test('a1231 own_boot_start under Stop without a cache or after the window does nothing',function()
  local c=world();boot_world(c,'BOOT-CARRY-NOT-WANTED')
  eq(pair.own_boot_start(c.env),'BOOT-CARRY-NOT-WANTED');eq(hosts(),nil)
  put_cache();c.t=w.WG_SEED_WINDOW+5
  eq(pair.own_boot_start(c.env),'BOOT-CARRY-NOT-WANTED');eq(hosts(),nil)
end)
test('wg_side refreshes with the gate open and stops when closed',function()
  local c=world();local calls={}
  local o={seed_tick=w.seed_tick,refresh=w.refresh,stop=w.stop,present=w.present}
  w.seed_tick=function() calls[#calls+1]='tick';return 'NONE' end
  w.refresh=function() calls[#calls+1]='refresh';return 'EARLY' end
  w.stop=function(_,owner) calls[#calls+1]=owner and 'stop-owner' or 'stop';return 'STOPPED' end
  w.present=function() return true end
  pair.wg_side_reset()
  pair.own_gate=function() return 'JOURNAL' end
  c.t=100.0;eq(pair.wg_side(c.env),'EARLY')
  c.t=102.0;eq(pair.wg_side(c.env),'NONE')
  pair.own_gate=function() return 'BOOT-CARRY-NOT-WANTED' end
  c.t=105.0;eq(pair.wg_side(c.env),'STOPPED')
  pair.own_gate=function() error('policy',0) end
  c.t=111.0;eq(pair.wg_side(c.env),'NONE')
  for k,v in pairs(o) do w[k]=v end
  pair.wg_side_reset()
  eq(table.concat(calls,','),'tick,refresh,tick,tick,stop-owner,tick')
end)
test('fast_carry_tick runs the seed side first and never fails on it',function()
  local c=world();local order={}
  local o_side=pair.wg_side
  pair.wg_side=function() error('x',0) end
  pair.carry_marker=function() return {done=true} end
  eq(pair.fast_carry_tick(c.env),'DONE')
  pair.wg_side=function() order[#order+1]='side' end
  pair.carry_marker=function() order[#order+1]='marker';return {done=true} end
  pair.fast_carry_tick(c.env)
  pair.wg_side=o_side
  eq(order[1],'side');eq(order[2],'marker')
end)

-- a12-36: the early seed (a12-34/-35) is gone; the KEPT-STOP seed (VPN-SET-102) keeps its a12-34 release: the hotplug's own process
-- waits for netifd's UP or the bounded hold, no kick, no restart. Python: A1236KeptStopHotplugTests
local function kicked_or_restarted(c)
  local n=0 -- a12-41: at most the one Stop re-kick (a restart)
  for _,x in ipairs(c.calls) do if string.sub(x,1,4)=='kick' then return true end;if string.sub(x,1,7)=='restart' then n=n+1 end end
  return n>1
end
local function kept(c)
  put_cache();c.t=51.0
  eq(w.seed_boot(c.env,{WG,OV},true),'SEEDED','kept');eq(hosts(),IP..' '..HOST..'\n')
  eq(canon.decode(read(w.WG_SEED_STATE)).stop,true)
  c.b.peer={pub=PUB,ip=IP,port=51820,handshake=0}
  c.calls={};c.logs={}
end
test('a1236 KEPT-STOP seed is released at netifd up with the use reset and nothing kicked',function()
  local c=world();kept(c);c.t=70.0;c.b.wan=true
  eq(w.seed_wan_up(c.env,false),'WAIT')
  c.b.up[WG.id]=true;c.b.peer.handshake=WALL-1
  eq(w.seed_tick(c.env),'UP')
  eq(hosts(),nil);eq(entry().uses,0)
  local found=false
  for _,line in ipairs(c.logs) do if string.find(line,'WG-SEED-KEPT-STOP: wireguard:peer_2009 released (UP)',1,true) and string.find(line,'uses reset',1,true) then found=true end end
  ok(found,'released line');ok(not kicked_or_restarted(c),'nothing kicked')
end)
test('a1236 the KEPT-STOP hotplug process itself waits for netifd up past the short hold',function()
  local c=world();kept(c);c.t=70.0;c.b.wan=true;c.b.up_at=70.0+w.WG_SEED_HOLD+10
  eq(w.seed_wan_up(c.env,true),'UP');eq(hosts(),nil)
  ok(c.t<70.0+w.WG_SEED_HOLD+12,'clock '..c.t);ok(not kicked_or_restarted(c),'nothing kicked')
end)
test('a1236 the KEPT-STOP hotplug process releases at the bounded hold without netifd up',function()
  local c=world();kept(c);c.t=70.0;c.b.wan=true
  eq(w.seed_wan_up(c.env,true),'RELEASED');eq(hosts(),nil);eq(entry().uses,1)
  ok(c.t<=70.0+w.WG_SEED_UP_HOLD+1,'clock '..c.t);ok(not kicked_or_restarted(c),'nothing kicked')
end)
test('a1236 the normal seed hotplug still decides at the short hold',function()
  local c=world();seeded(c)
  eq(w.seed_wan_up(c.env,true),'WG-SEED-NO-HANDSHAKE')
  ok(c.t<=67.0+w.WG_SEED_HOLD+0.5,'clock '..c.t)
end)
test('a1236 the twin has no early seed',function()
  for _,k in ipairs({'seed_early','autostart_on','WG_SEED_DEFERRED'}) do eq(w[k],nil,k) end
end)

-- a12-35 (plug a1233 nt10-plugp43201, the second P4 19:43:37: WG-SEED-KEPT-STOP-SKIP: ALREADY, VPN-SET-101 / 005-005-101, at 73 s although
-- the owner's Start and a working WireGuard lay between the two P4). Stop seed -> owner Start -> handshake on the seeded address -> Stop
-- -> power cut: the use count is reset, the second P4 seeds again; ALREADY = the second own_boot_start of the same boot. a12-35: ALREADY
-- names this boot's seed (held / released / gone), the Stop seed names an up member (UP). Python: A1235AlreadyTests
local function power_cut(c)
  for _,path in ipairs({w.WG_SEED_HOSTS,w.WG_SEED_TMP,w.WG_SEED_STATE}) do os.remove(path) end
  sh("rm -rf '"..w.WG_SEED_CLAIMS.."'")
  c.b.wan=false;c.b.peer=nil;c.b.up={};c.b.up_at=nil;c.calls={};c.logs={}
end
local function boot35(c,reason)
  if reason=='AUTO' then reason=nil elseif reason==nil then reason='BOOT-CARRY-NOT-WANTED' end
  boot_world(c,reason)
  return pair.own_boot_start(c.env)
end
local function side35(c,reason)
  pair.wg_side_reset();pair.own_gate=function() return reason,nil end
  local status=pair.wg_side(c.env);pair.wg_side_reset();return status
end
local function state35(extra)
  local st=canon.object({seeded=canon.object({[WG.id]=canon.object({host=HOST,port=51820,pub=PUB,ip=IP,interface='wgclient1'})}),
    seeded_at=canon.float(51.0),stop=true,wan_up_at=canon.float(69.0)})
  for k,v in pairs(extra or {}) do st[k]=v end
  write(w.WG_SEED_STATE,canon.encode(st))
end
local function p4_pending(c)
  power_cut(c)
  c.t=51.0;eq(boot35(c),'BOOT-CARRY-NOT-WANTED');eq(entry().uses,1,'use 1');eq(hosts(),IP..' '..HOST..'\n')
  c.b.peer={pub=PUB,ip=IP,port=51820,handshake=0}
  c.t=69.0;c.b.wan=true;eq(w.seed_wan_up(c.env,false),'WAIT')
  c.t=73.0;eq(boot35(c),'BOOT-CARRY-NOT-WANTED');eq(entry().uses,1,'no second use')
  local already=skip_lines(c)
  c.t=75.0;c.b.peer.handshake=WALL-1;c.b.up[WG.id]=true
  eq(w.seed_tick(c.env),'UP');eq(entry().uses,0,'reset');eq(hosts(),nil)
  c.t=80.0;eq(side35(c,'BOOT-CARRY-NOT-WANTED'),'STOPPED');ok(entry()~=nil,'the owner Stop keeps the cache')
  return already
end
test('a1235 P4, Start, Stop, P4: seeded again, the uses reset',function()
  local c=world();put_cache()
  p4_pending(c)
  c.t=400.0;c.b.wan=true;c.b.up[WG.id]=true;c.b.peer={pub=PUB,ip=IP,port=51820,handshake=WALL-1}
  local r=side35(c,nil);ok(r=='FRESH' or r=='REFRESHED',tostring(r));eq(entry().uses,0)
  c.t=900.0;eq(side35(c,'BOOT-CARRY-NOT-WANTED'),'STOPPED');eq(entry().uses,0)
  p4_pending(c)
  for _,x in ipairs(skip_lines(c)) do ok(not x:find('uses)',1,true) and not x:find('missing)',1,true),x) end
end)
test('a1236 P4 after a finished Stop is the a1233 boot: nothing of ours before the service',function()
  local c=world();put_cache();p4_pending(c)
  power_cut(c)
  c.t=67.0;c.b.wan=true
  eq(w.seed_wan_up(c.env,false),'NONE');eq(hosts(),nil);eq(read(w.WG_SEED_STATE),nil)
  c.b.peer={pub=PUB,ip=IP,port=51820,handshake=WALL-1};c.b.up[WG.id]=true  -- GL alone, as on -33
  c.t=141.0;eq(boot35(c),'BOOT-CARRY-NOT-WANTED')
  one(skip_lines(c),'WG-SEED-KEPT-STOP-SKIP: LATE at 141 s')  -- a12-43: no KEPT-STOP seed in GL's own start window
  eq(hosts(),nil);eq(entry().uses,0)
  for _,line in ipairs(c.logs) do ok(not string.find(line,'WG-SEED-EARLY',1,true),line) end
  ok(not kicked_or_restarted(c),'nothing kicked')
end)
test('a1235 ALREADY names the seed of this boot',function()
  local c=world();put_cache()
  local lines=p4_pending(c)
  one(lines,'WG-SEED-KEPT-STOP-SKIP: ALREADY ('..WG.id..' seeded 51 s held) at 73 s')
end)
test('a1235 ALREADY after the release and with the line gone',function()
  local c=world();put_cache(3600,1)
  state35()  -- our line removed by someone else before its release (a1233 43201: between ~80 and ~87 s)
  c.logs={};c.t=73.0
  eq(w.seed_boot(c.env,{WG,OV},true),'ALREADY')
  one(skip_lines(c),'WG-SEED-KEPT-STOP-SKIP: ALREADY ('..WG.id..' seeded 51 s gone) at 73 s')
  state35({done=true})
  c.logs={};c.t=90.0
  eq(w.seed_boot(c.env,{WG,OV},true),'ALREADY')
  one(skip_lines(c),'WG-SEED-KEPT-STOP-SKIP: ALREADY ('..WG.id..' seeded 51 s released) at 90 s')
  eq(entry().uses,1)
end)
test('a1235 the Stop seed names an up member',function()
  local c=world();put_cache();c.b.up[WG.id]=true;c.t=73.0
  eq(boot35(c),'BOOT-CARRY-NOT-WANTED')
  one(skip_lines(c),'WG-SEED-KEPT-STOP-SKIP: WG-SEED-NO-CACHE ('..WG.id..' UP) at 73 s')
  eq(hosts(),nil);eq(entry().uses,0)
end)
test('a1235 the Auto boot start still seeds only the down members',function()
  local c=world();put_cache();c.t=51.0
  eq(boot35(c,'AUTO'),'STARTED')
  eq(hosts(),IP..' '..HOST..'\n');eq(#skip_lines(c),0)
end)

for _,k in ipairs(keys) do pair[k]=orig[k] end
for k,v in pairs(ORIG) do w[k]=v end
sh("rm -rf '"..DIR.."'")
print('test_wg_seed.lua: '..count..' tests OK')
