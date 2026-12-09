-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-48 EXPERIMENT SWITCHES (Python twin: tests/test_a1248_lab_switches.py): lab_switch parse/check/lines, the own carry DNS cache
-- defaults (H1/H4), the DNS hand-back at GL's dnsmasq stop (H3), gl_nudge poll (H5), the pair switches H5/H8/H9/H11/H12.
-- Every default = -47.
local here=(arg and arg[0] and arg[0]:match('^(.*)/[^/]*$')) or '.'
package.path=here..'/../../files/usr/lib/homensai-vpn/lua/?.lua;'..here..'/stubs/?.lua;'..package.path
pcall(require('canon').configure,{runtime=os.getenv('HOMENSAI_TEST_RUNTIME') or os.getenv('TMPDIR') or '/tmp'})
local lab=require('lab_switch')
local count=0
local function eq(a,b,msg) if a~=b then error((msg or 'eq')..': expected '..tostring(b)..' got '..tostring(a),2) end end
local function test(name,fn)
  local ok,err=pcall(fn)
  if not ok then error('FAIL '..name..': '..tostring(err),0) end
  count=count+1
end
local tmp=os.tmpname()
local real_getenv=os.getenv
os.getenv=function(k) if k=='HOMENSAI_LAB_CONFIG' then return tmp end return real_getenv(k) end
local logged={}
lab.log=function(line) logged[#logged+1]=line end
local function write(options)
  local f=io.open(tmp,'w')
  f:write("config main 'main'\n\toption enabled '1'\n")
  if options then
    f:write("\nconfig lab 'lab'\n")
    local names={}
    for k in pairs(options) do names[#names+1]=k end
    table.sort(names)
    for _,k in ipairs(names) do f:write("\toption "..k.." '"..options[k].."'\n") end
  end
  f:close()
  lab.reset()
end
local UCI="config main 'main'\n\toption enabled '1'\n\nconfig lab 'lab'\n\toption gl_nudge '0'\n\toption dns_cache_port '5353'\n"
  .."\toption kpu_retry '999'\n\toption dns_handback 'stop-server'\n\toption bogus 'x'\n"

write(nil)
-- modules that read switches at load see the defaults
local own=require('own_carry')
local pair=require('pair')
local g=require('gl_nudge')

test('parse only the lab section',function()
  local r=lab.parse(UCI)
  eq(r.gl_nudge,'0');eq(r.dns_cache_port,'5353');eq(r.kpu_retry,'999');eq(r.dns_handback,'stop-server');eq(r.bogus,'x');eq(r.enabled,nil)
  eq(next(lab.parse("config main 'main'\n\toption gl_nudge '0'\n")),nil)
  eq(lab.parse('config lab lab\n\toption gl_nudge 0\n').gl_nudge,'0')
  eq(next(lab.parse(nil)),nil)
end)
test('check types and bounds',function()
  local v,ok=lab.check('gl_nudge','0');eq(v,false);eq(ok,true)
  v,ok=lab.check('gl_nudge','off');eq(v,true);eq(ok,false)
  v,ok=lab.check('dns_cache_port','5353');eq(v,5353);eq(ok,true)
  v,ok=lab.check('dns_cache_port','53');eq(v,5354);eq(ok,false)
  v,ok=lab.check('kpu_retry','120');eq(v,120);eq(ok,true)
  v,ok=lab.check('kpu_retry','121');eq(v,0);eq(ok,false)
  v,ok=lab.check('dns_handback','stop-router');eq(v,'stop-router');eq(ok,true)
  v,ok=lab.check('dns_handback','later');eq(v,'start');eq(ok,false)
  v,ok=lab.check('nope','1');eq(v,nil);eq(ok,false)
end)
test('no section: every default, no line',function()
  for _,row in ipairs(lab.SPEC) do eq(lab.get(row[1]),row[3],row[1]);eq(lab.is_default(row[1]),true) end
  eq(#lab.lines(),0)
end)
test('journal lines as Python',function()
  local f=io.open(tmp,'w');f:write(UCI);f:close();lab.reset()
  local out=lab.lines()
  eq(#out,5)
  eq(out[1],'LAB-SWITCH-ON: dns_cache_port 5353 (default 5354; H4 own carry DNS cache port)')
  eq(out[2],'LAB-SWITCH-ON: dns_handback stop-server (default start; H3 DNS hand-back trigger)')
  eq(out[3],'LAB-SWITCH-ON: gl_nudge 0 (default 1; H5 gl_nudge watch under Stop)')
  eq(out[4],'LAB-SWITCH-INVALID: kpu_retry 999 ignored, default 0 used (H11 KERNEL-POLICY-UNVERIFIED re-verified s before BLOCKED)')
  eq(out[5],'LAB-SWITCH-INVALID: bogus unknown option ignored')
  eq(lab.get('kpu_retry'),0);eq(lab.get('gl_nudge'),false)
  write({gl_nudge='1',dns_cache_port='5354'});eq(#lab.lines(),0)
end)
test('action rate limit',function()
  logged={}
  eq(lab.action('x_once','a',0),true);eq(lab.action('x_once','b',0),false);eq(lab.action('x_free','c'),true);eq(lab.action('x_free','d'),true)
  eq(#logged,3);eq(string.sub(logged[1],1,26),'LAB-SWITCH-ACTION: x_once ')
end)
test('H1/H4 defaults are the -47 cache',function()
  write(nil)
  eq(own.DNS_PORT,'5354');eq(own.DNS_CACHE_MODE,'dnsmasq')
  local argv=own.cache_start_argv('/r/carry-dns.conf','/var/run/homensai-vpn')
  eq(#argv,5);eq(argv[3],'exec dnsmasq -C "$1" </dev/null >/dev/null 2>&1');eq(argv[5],'/r/carry-dns.conf')
  local devs={{dev='wgclient1',ifindex='7'}}
  eq(string.find(own.dns_conf('192.168.8.1','/var/run/homensai-vpn',devs),'use-stale-cache',1,true),nil)
  write({dns_stale_cache='1'})
  local found=string.find(own.dns_conf('192.168.8.1','/var/run/homensai-vpn',devs),'\nuse-stale-cache\n',1,true)
  eq(found~=nil,true)
  local link=own.cache_start_argv('/r/c.conf','/var/run/homensai-vpn','link')
  eq(link[6],'/var/run/homensai-vpn-dns/hv-dnscache');eq(string.find(link[3],'ln -sfn',1,true)~=nil,true)
  local copy=own.cache_start_argv('/r/c.conf','/var/run/homensai-vpn','copy')
  eq(string.find(copy[3],'cp "$b" "$2.tmp"',1,true)~=nil,true)
end)
test('H3 stall switches and hand-back at the stop',function()
  write(nil)
  local stores={}
  local saved_store=pair.carry_store
  pair.carry_store=function(env,row) stores[#stores+1]=row;return row end
  local function run(mode,lives)
    write(mode and {dns_handback=mode} or nil)
    local i=0
    local calls={server=0,release=0,live=0}
    local env={run={clock=function() return 90 end},backend={
      gl_dns_live=function() calls.live=calls.live+1;i=i+1;return lives[i] end,
      own_dns_server=function() calls.server=calls.server+1;return true end,
      own_dns_release=function() calls.release=calls.release+1;return true end}}
    local marker={own=true,dev='wgclient1',own_at=70}
    for _=1,#lives do marker=pair.dns_handback_stop(env,marker,90) end
    return calls,marker
  end
  local c,m=run(nil,{3,0});eq(c.live,0);eq(c.server,0);eq(c.release,0);eq(m.dns_live_peak,nil)
  c,m=run('stop-server',{3,3,1});eq(c.server,1);eq(c.release,0);eq(m.dns_server~=nil,true);eq(m.dns_live_peak,1)
  c,m=run('stop-router',{3,0});eq(c.release,1);eq(c.server,0);eq(m.dns_handed~=nil,true)
  c,m=run('stop-server',{3,3,3});eq(c.server,0);eq(m.dns_live_peak,3)
  pair.carry_store=saved_store
end)
test('H5 gl_nudge poll and off',function()
  write(nil)
  local p,n=g.poll_passes();eq(p,g.POLL);eq(n,g.PASSES)
  write({gl_nudge_poll='5'})
  p,n=g.poll_passes();eq(p,5);eq(n,math.floor(g.WINDOW/5))
  write({gl_nudge='0'})
  local saved=g.watch;local called=0
  g.watch=function() called=called+1;return 'up' end
  eq(pair.stop_nudge({run={clock=function() return 66 end}}),'OFF');eq(called,0)
  write(nil)
  eq(pair.stop_nudge({run={clock=function() return 66 end},backend={}}),'up');eq(called,1)
  g.watch=saved
end)
test('H8 prep_early and boot_keep_primary',function()
  local n=0
  local env={run={clock=function() return 60 end},backend={autostart_after_stop=function() n=n+1;return 'R' end}}
  write(nil);eq(pair.stop_restore(env),'R');eq(n,1)
  write({prep_early='0'});eq(pair.stop_restore(env),nil);eq(n,1)
  local saved=pair.priority_role
  pair.priority_role=function() return 'source' end
  write(nil);eq(pair.boot_keeps_primary({}),true)
  write({boot_keep_primary='0'});eq(pair.boot_keeps_primary({}),false)
  pair.priority_role=saved
end)
test('H9 stop_quick',function()
  local so,si=pair.owner_stop,pair.intent
  pair.owner_stop=function() return true end
  pair.intent=function() return require('canon').object({mode='off'}) end
  write(nil);eq(pair.stop_quick({},{}),true)
  write({stop_quick='0'});eq(pair.stop_quick({},{}),false)
  pair.owner_stop,pair.intent=so,si
end)
test('H11 kpu_retry',function()
  local bad={verified=false,repairable_missing=false,code='KERNEL-POLICY-UNVERIFIED'}
  local good={verified=true,role='source'}
  local t=0
  local seq,asked={bad,good},0
  local env={sleep=function(s) t=t+s end,run={clock=function() return t end},backend={attest_policy=function() asked=asked+1;return seq[asked] end}}
  write(nil);eq(pair.kpu_tolerate(env,{},bad),bad);eq(asked,0)
  write({kpu_retry='5'});eq(pair.kpu_tolerate(env,{},bad),good);eq(asked,2)
  t=0;asked=0;env.backend.attest_policy=function() asked=asked+1;return bad end
  eq(pair.kpu_tolerate(env,{},bad),bad);eq(asked,5)
  asked=0;eq(pair.kpu_tolerate(env,{},{verified=false,repairable_missing=true}).repairable_missing,true);eq(asked,0)
end)
test('H12 adopt firewall flag',function()
  write(nil);eq(pair.lab_adopt_firewall(),false)
  write({adopt_firewall='1'});eq(pair.lab_adopt_firewall(),true)
end)
test('H6 stop_seed early hook',function()
  local so,sg=pair.stop_seed,pair.own_gate
  local n,by=0,nil
  pair.stop_seed=function(_,b) n=n+1;by=b;return 'SEEDED' end
  pair.own_gate=function() return 'BOOT-CARRY-NOT-WANTED' end
  local env={run={clock=function() return 28 end}}
  write(nil);eq(pair.lab_seed_early(env,'lan'),'OFF');eq(n,0)
  write({stop_seed='off'});eq(pair.lab_seed_early(env,'lan'),'OFF');eq(n,0)
  write({stop_seed='early'})
  eq(pair.lab_seed_early(env,'lan'),'SEEDED');eq(n,1);eq(by,'lan ifup')
  pair.own_gate=function() return nil end
  eq(pair.lab_seed_early(env,'lan'),'WANTED');eq(n,1)
  pair.own_gate=function() return 'BOOT-CARRY-NOT-WANTED' end
  eq(pair.lab_seed_early({run={clock=function() return 80 end}},'lan'),'LATE');eq(n,1)
  pair.stop_seed,pair.own_gate=so,sg
end)
test('H6 stop_seed modes',function()
  local wgs=require('wg_seed')
  local saved=wgs.seed_boot
  local calls=0
  wgs.seed_boot=function(_,pairs,stop) calls=calls+1;eq(stop,true);return 'SEEDED' end
  local env={run={clock=function() return 66 end},backend={carry_pair=function() return {{id='wg1'}} end}}
  os.remove(tmp);lab.reset();logged={}
  eq(pair.stop_seed(env),'SEEDED');eq(calls,1);eq(#logged,0)
  write({stop_seed='late'});logged={}
  eq(pair.stop_seed(env),'SEEDED');eq(calls,2)
  eq(string.find(logged[1],'stop_seed late: KEPT-STOP seed at 66 s by the WAN watcher: SEEDED',1,true)~=nil,true)
  write({stop_seed='off'});logged={}
  eq(pair.stop_seed(env),'LAB-OFF');eq(calls,2)
  eq(string.find(logged[1],'stop_seed off: no WG seed under Stop at 66 s',1,true)~=nil,true)
  wgs.seed_boot=saved
end)
test('H6/H7 lab_boot_start',function()
  write(nil);eq(pair.lab_boot_start({run={clock=function() return 60 end}},'wwan'),'OFF')
  write({boot_hook='lan'});logged={}
  eq(pair.lab_boot_start({run={clock=function() return 31 end}},'lan'),'OFF')
  eq(string.find(logged[1],'boot watcher started by lan at 31 s',1,true)~=nil,true)
  local up,wall=60,1000
  write({ntp_wait='10'})
  local env={run={clock=function() return up end,wall=function() return wall end},carry_nap=function(s) up=up+s;wall=wall+s;if up>=63 and wall<2000 then wall=wall+1000 end end}
  eq(pair.lab_boot_start(env,'wwan'),'STEP')
  up,wall=60,1000
  env.carry_nap=function(s) up=up+s;wall=wall+s end
  eq(pair.lab_boot_start(env,'wwan'),'TIMEOUT');eq(up>=70 and up<71.5,true)
end)
os.remove(tmp)
os.getenv=real_getenv
print('test_a1248_lab_switches.lua: '..count..' tests OK')
