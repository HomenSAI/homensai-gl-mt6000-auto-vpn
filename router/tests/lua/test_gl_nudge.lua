-- a12-40 GL KEYPAIR NUDGE (Python twin: tests/test_gl_nudge.py): gl_nudge.parse / decide / watch / spawn and pair.carry_watch under Stop.
local here=(arg and arg[0] and arg[0]:match('^(.*)/[^/]*$')) or '.'
package.path=here..'/../../files/usr/lib/homensai-vpn/lua/?.lua;'..here..'/stubs/?.lua;'..package.path
pcall(require('canon').configure,{runtime=os.getenv('HOMENSAI_TEST_RUNTIME') or os.getenv('TMPDIR') or '/tmp'})
local g=require('gl_nudge')
local pair=require('pair')
local count=0
local function eq(a,b,msg) if a~=b then error((msg or 'eq')..': expected '..tostring(b)..' got '..tostring(a),2) end end
local function test(name,fn)
  local ok,err=pcall(fn)
  if not ok then error('FAIL '..name..': '..tostring(err),0) end
  count=count+1
end
local HS='kU4lEcFq5Yh3oK0tZBf6VmS1o0q1Hq9mR8Kx7wLcN2s=\t1794829812\n'
local HS0='kU4lEcFq5Yh3oK0tZBf6VmS1o0q1Hq9mR8Kx7wLcN2s=\t0\n'
local DOWN='{\n\t"up": false,\n\t"pending": true\n}'
local UPST='{\n\t"up": true,\n\t"pending": false\n}'
local PS_K='  1 root /sbin/procd\n 4121 root /bin/sh /sbin/hotplug-call kmwan\n 4122 root /bin/sh /sbin/hotplug-call kmwan\n'
local PS_G='  1 root /sbin/procd\n 4130 root /bin/sh /sbin/hotplug-call wireguard\n'
local PS_KG=PS_K..' 4131 root /bin/sh /sbin/hotplug-call wireguard\n'

test('slow 7811 nudges',function()
  local o=g.parse('connecting\n',true,HS,DOWN,PS_K)
  eq(o.state,'connecting');eq(o.boot,true);eq(o.handshake,true);eq(o.up,false);eq(o.kmwan,true);eq(o.wg_hotplug,false)
  eq(g.decide(o),'NUDGE')
end)
test('fast 7809: GL handler running waits',function()
  eq(g.decide(g.parse('connecting\n',true,HS,DOWN,PS_G)),'WAIT')
  eq(g.decide(g.parse('connecting\n',true,HS,DOWN,PS_KG)),'WAIT')
end)
test('up is up',function() eq(g.decide(g.parse('connecting\n',true,HS,UPST,PS_K)),'UP') end)
test('each missing condition waits',function()
  local cases={{'connected\n',true,HS,DOWN,PS_K},{'connecting\n',false,HS,DOWN,PS_K},{'connecting\n',true,HS0,DOWN,PS_K},
    {'connecting\n',true,'',DOWN,PS_K},{'connecting\n',true,HS,DOWN,'  1 root /sbin/procd\n'},{nil,true,HS,DOWN,PS_K},
    {'connecting\n',true,nil,nil,nil}}
  for i,c in ipairs(cases) do eq(g.decide(g.parse(c[1],c[2],c[3],c[4],c[5])),'WAIT','case '..i) end
end)
test('garbage is wait',function()
  eq(g.decide(nil),'WAIT')
  eq(g.decide(g.parse(string.rep('x',5000),true,HS,DOWN,PS_K)),'WAIT')
  eq(g.parse('connecting',true,'key\tabc\n',DOWN,PS_K).handshake,false)
end)
test('spawn: event variables and GL handler, names checked',function()
  local orig=os.execute
  local cmds={}
  os.execute=function(c) cmds[#cmds+1]=c;return 0 end
  local ok1=g.spawn('wgclient1')
  local bad={'ovpnclient1','wgclient0','wgclient1;reboot','wan','wgclient12345'}
  local okbad=false
  for _,b in ipairs(bad) do if g.spawn(b) then okbad=true end end
  if g.spawn(nil) then okbad=true end
  os.execute=orig
  eq(ok1,true);eq(okbad,false);eq(#cmds,1)
  eq(cmds[1],'ACTION=KEYPAIR-CREATED ifname=wgclient1 /bin/sh /etc/hotplug.d/wireguard/ifup.sh </dev/null >/dev/null 2>&1 &')
end)

local function harness(seq,opts)
  opts=opts or {}
  local h={clock=66,logs={},spawned={},claims=opts.claims or 0,allowed=opts.allowed~=false,released=0}
  local saved={observe=g.observe,claim=g.claim,spawn=g.spawn,exists=g.exists,release=g.release,switching=g.switching,
    rotation_claim=g.rotation_claim}
  g.switching=opts.switching_fn or function() return opts.switching==true end
  g.rotation_claim=function() return opts.rotation_claimed~=true end
  g.release=function() h.released=h.released+1 end
  g.observe=function() if #seq>1 then return table.remove(seq,1) end;return seq[1] end
  g.claim=function() h.claims=h.claims+1;return h.claims==1 end
  g.spawn=function(i) h.spawned[#h.spawned+1]=i;return opts.spawn_fails~=true end
  local looks=0
  g.exists=function(p) looks=looks+1;if opts.nogl then return false end;if opts.gl_after and looks<=opts.gl_after then return false end
    return p==g.STATE_DIR end
  h.restore=function() for k,v in pairs(saved) do g[k]=v end end
  local pairm=opts.pair or {{id='wireguard:peer_2006',interface='wgclient1'},{id='openvpn:1',interface='ovpnclient1'}}
  h.env={backend={carry_pair=function() return pairm end}}
  h.run=function(clock)
    local reads=0
    local gate=opts.gate_limit and function() reads=reads+1;return reads<=opts.gate_limit end or function() return h.allowed end
    local st=g.watch(h.env,gate,function(t) h.logs[#h.logs+1]=t end,clock or function() return h.clock end,
      function(s) h.clock=h.clock+s end)
    h.restore();return st
  end
  return h
end
test('slow cycle: one nudge, result line UP',function()
  local wait=g.parse('connecting\n',true,HS0,DOWN,PS_K)
  local slow=g.parse('connecting\n',true,HS,DOWN,PS_K)
  local up=g.parse('connected\n',false,HS,UPST,PS_K)
  local h=harness({wait,wait,wait,slow,slow,up})
  eq(h.run(),'nudged-up');eq(#h.spawned,1);eq(h.spawned[1],'wgclient1');eq(#h.logs,2)
  eq(h.logs[1],'GL-KEYPAIR-NUDGE: wgclient1 handshake, GL state connecting, _boot, netifd not up, kmwan hotplug running: GL handler ifup.sh '
    ..'KEYPAIR-CREATED started at 72 s (wireguard:peer_2006)')
  eq(h.logs[2],'GL-KEYPAIR-NUDGE: wgclient1 UP at 74 s (GL state connected)')
end)
test('second watch in the boot is claimed',function()
  local h=harness({g.parse('connecting\n',true,HS,DOWN,PS_K)},{claims=1})
  eq(h.run(),'claimed');eq(#h.spawned,0)
end)
-- a12-41 (Nano round 9, E nudge-gate-before-spawn / -after-spawn, claim-before-spawn). Python: test_gl_nudge.Watch.test_a1241_*
test('a12-41 gate: a Start during observe spawns nothing; a Start after the spawn ends the observation',function()
  local slow=g.parse('connecting\n',true,HS,DOWN,PS_K)
  local h=harness({slow},{gate_limit=1})
  eq(h.run(),'stop');eq(#h.spawned,0);eq(h.claims,0);eq(#h.logs,0)
  h=harness({slow},{gate_limit=3})
  eq(h.run(),'stop');eq(#h.spawned,1);eq(#h.logs,1)
end)
test('a12-41 spawn: a failed spawn gives the claim back',function()
  local h=harness({g.parse('connecting\n',true,HS,DOWN,PS_K)},{spawn_fails=true})
  eq(h.run(),'spawn-failed');eq(h.released,1);eq(h.logs[1],'GL-KEYPAIR-NUDGE: wgclient1 SPAWN-FAILED at 66 s')
end)
-- a12-41 (plug -40 8365/8366). Python: test_gl_nudge.Watch.test_a1241_never_into_gl_rotation
test('a12-41 never into GL rotation',function()
  local rot=g.parse('connecting\n',true,HS,DOWN,PS_K..' 4200 root /bin/sh /usr/bin/tunnel-switch.sh 5841\n')
  eq(rot.switching,true);eq(g.decide(rot),'SWITCHING')
  eq(g.decide(g.parse('connecting\n',true,HS,DOWN,PS_K,true)),'SWITCHING')
  eq(g.decide(g.parse('connected\n',false,HS,UPST,PS_K,true)),'SWITCHING')
  local h=harness({g.parse('connecting\n',true,HS0,DOWN,PS_K),rot})
  eq(h.run(),'switching');eq(#h.spawned,0);eq(h.claims,0)
  eq(h.logs[1],'GL-KEYPAIR-NUDGE: wgclient1 SKIPPED: GL tunnel-switch or its route-policy reload is running at 68 s; GL finishes it untouched, the devices have no VPN internet until it ends')
  eq(h.logs[2],'GL-KEYPAIR-NUDGE: wgclient1 GL tunnel-switch ended at 70 s (netifd not up, GL state connecting)')
  h=harness({g.parse('connecting\n',true,HS,DOWN,PS_K)},{switching=true,rotation_claimed=true})
  eq(h.run(),'switching');eq(#h.spawned,0);eq(#h.logs,0)
end)
-- a12-45 (Nano round 12 finding 7): the rotation claim covers ONE rotation: released at its end, so a repeated one is logged again.
-- Python: test_gl_nudge.Watch.test_a1241_never_into_gl_rotation
test('a12-45 the rotation claim ends with the rotation',function()
  local saved,saved_sw=g.ROTATION_SEEN,g.switching
  local dir=os.tmpname();os.remove(dir)
  g.ROTATION_SEEN=dir
  local ends={true,false}
  g.switching=function() if #ends>1 then return table.remove(ends,1) end;return ends[1] end
  local logs={}
  local ok,st=pcall(g.rotation,'wgclient1',80,function() return true end,function(t) logs[#logs+1]=t end,function() return 82 end,function() end)
  local f=io.open(dir..'/.','r');local held=f~=nil;if f then f:close() end
  g.ROTATION_SEEN,g.switching=saved,saved_sw
  os.execute("rmdir '"..dir.."' 2>/dev/null")
  eq(ok,true);eq(st,'switching');eq(#logs,2);eq(held,false,'the claim is gone after the end line')
end)
-- a12-43. Python: test_gl_nudge.Watch.test_a1243_no_nudge_from_the_gl_window / _probes_into_the_window_spawn_nothing
test('a12-43 quiet',function()
  local h=harness({g.parse('connecting\n',true,HS,DOWN,PS_K)})
  h.clock=76
  eq(h.run(),'quiet');eq(#h.spawned,0);eq(h.claims,0)
  eq(h.logs[1],'GL-KEYPAIR-NUDGE: wgclient1 not nudged at 76 s: the GL start window runs from 75 s; GL finishes its start untouched')
  eq(#h.logs,1)
  local slow=g.parse('connecting\n',true,HS,DOWN,PS_K)
  h=harness({slow})
  h.clock=74
  local observe=g.observe
  g.observe=function() h.clock=h.clock+2;return slow end
  local st=h.run()
  g.observe=observe
  eq(st,'quiet');eq(#h.spawned,0);eq(#h.logs,1)
end)
-- a12-43. Python: test_gl_nudge.Watch.test_a1243_rotation_after_up_is_observed
test('a12-43 rotation after up',function()
  local up=g.parse('connecting\n',true,HS,UPST,PS_K)
  local rot=g.parse('connecting\n',true,HS,DOWN,PS_K,true)
  local seq={up,up,up,up,up,up,up,up,rot}
  local ends={true,true,false}
  local h=harness(seq,{switching_fn=function() if #ends>1 then return table.remove(ends,1) end;return ends[1] end})
  h.clock=70
  eq(h.run(),'switching');eq(#h.spawned,0);eq(#h.logs,2)
  eq(string.find(h.logs[1],'SKIPPED: GL tunnel-switch or its route-policy reload is running at 86 s',1,true)~=nil,true)
  eq(string.find(h.logs[2],'ended at 92 s',1,true)~=nil,true)
  h=harness({up})
  h.clock=70
  eq(h.run(),'up');eq(h.clock>=g.ROTATION_WATCH,true);eq(#h.logs,0)
end)
test('fast cycle never nudges',function()
  local h=harness({g.parse('connecting\n',true,HS,DOWN,PS_G),g.parse('connected\n',false,HS,UPST,PS_G)})
  eq(h.run(),'up');eq(#h.spawned,0);eq(#h.logs,0)
end)
test('owner Start ends the loop',function()
  local h=harness({g.parse('connecting\n',true,HS0,DOWN,PS_K)},{allowed=false})
  eq(h.run(),'stop');eq(#h.spawned,0)
end)
test('window',function()
  local h=harness({g.parse('connecting\n',true,HS0,DOWN,PS_K)})
  eq(h.run(),'window');eq(#h.spawned,0)
end)
test('frozen clock is bounded',function()
  local h=harness({g.parse('connecting\n',true,HS0,DOWN,PS_K)})
  eq(h.run(function() return 70 end),'window')
end)
test('not up after the nudge',function()
  local h=harness({g.parse('connecting\n',true,HS,DOWN,PS_K)})
  eq(h.run(),'nudged-not-up');eq(h.logs[#h.logs],'GL-KEYPAIR-NUDGE: wgclient1 NOT-UP after 20 s (GL state connecting)')
end)
test('no wireguard member / no GL dir',function()
  local h=harness({g.parse('connecting\n',true,HS,DOWN,PS_K)},{pair={{id='o1',interface='ovpnclient1'},{id='o2',interface='ovpnclient2'}}})
  eq(h.run(),'no-wg')
  h=harness({g.parse('connecting\n',true,HS,DOWN,PS_K)},{nogl=true})
  eq(h.run(),'no-gl');eq(#h.spawned,0)
  if not (h.clock>g.WINDOW) then error('no-gl must watch the whole window, clock '..tostring(h.clock)) end
end)
test('GL state dir created later is seen (Nano round 9 E)',function()
  local h=harness({g.parse('connecting\n',true,HS,DOWN,PS_K),g.parse('connected\n',false,HS,UPST,PS_K)},{gl_after=3})
  eq(h.run(),'nudged-up');eq(#h.spawned,1)
end)

-- pair.carry_watch: the nudge only on BOOT-CARRY-NOT-WANTED
local function run_watch(status)
  local saved={carry_lock=pair.carry_lock,carry_unlock=pair.carry_unlock,own_boot_start=pair.own_boot_start,own_then_early=pair.own_then_early,
    stop_nudge=pair.stop_nudge,stop_restore=pair.stop_restore}
  local calls={}
  pair.carry_lock=function() return 'tok' end
  pair.carry_unlock=function() end
  pair.own_boot_start=function() end
  pair.own_then_early=function() return status end
  pair.stop_nudge=function() calls[#calls+1]='nudge' end
  pair.stop_restore=function() calls[#calls+1]='restore' end
  local st=pair.carry_watch({},'wwan',function() end)
  for k,v in pairs(saved) do pair[k]=v end
  return st,calls
end
test('carry_watch: Stop runs the nudge',function()
  local st,calls=run_watch('BOOT-CARRY-NOT-WANTED');eq(st,'BOOT-CARRY-NOT-WANTED');eq(#calls,2)
  eq(calls[1],'restore');eq(calls[2],'nudge')  -- a12-43: the after-Stop restore first
end)
test('a12-43 stop_restore calls the backend and never raises',function()
  local n=0
  eq(pair.stop_restore({backend={autostart_after_stop=function() n=n+1;return {restored={'wgclient1'}} end}}).restored[1],'wgclient1')
  eq(n,1)
  eq(pair.stop_restore({backend={autostart_after_stop=function() error('x') end}}),nil)
  eq(pair.stop_restore({}),nil)
end)
test('carry_watch: other ends do not',function()
  for _,s in ipairs({'HANDED','CARRY','MODE','BOOT-CARRY-PLATFORM','SESSION','WINDOW'}) do
    local st,calls=run_watch(s);eq(st,s);eq(#calls,0,s)
  end
end)
test('stop_nudge reads the gate',function()
  local seen={}
  local saved_watch,saved_gate=g.watch,pair.own_gate
  g.watch=function(env,allowed) seen[#seen+1]=allowed();return 'UP' end
  pair.own_gate=function() return 'BOOT-CARRY-NOT-WANTED',nil end
  local st=pair.stop_nudge({run={clock=function() return 70 end}})
  pair.own_gate=function() return nil,nil end
  pair.stop_nudge({run={clock=function() return 70 end}})
  g.watch,pair.own_gate=saved_watch,saved_gate
  eq(st,'UP');eq(seen[1],true);eq(seen[2],false)
end)
print('test_gl_nudge.lua: '..count..' tests OK')
