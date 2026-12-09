// Item 159 F-05/F-11/F-14 (VM OpenWrt 24.10.8): a monitor-only router has no Auto controller. With the old timeless
// {state:'SERVICE-STOPPED'} the page models said "controller out of date" (simple home), Auto running / needs Stop
// (actionStop -> wizard step 4 "Auto is running", pair save CONFIG-STOP-AUTO-FIRST). The router now answers DISABLED,
// fresh, monitor_only (agent.native_public / monitor_status.native_public, test_native_public.py); here the page models.
// Also F-12: until the router answers, a plain OpenWrt router is never called "GL.iNet GL-MT6000 / GL-MT3000", and the
// wizard offers no Auto Start button on plain OpenWrt (monitoring only).
const fs=require('fs'),vm=require('vm'),assert=require('assert');
const c={Date,WeakMap,statusNow:()=>1000,E:()=>({}),bi:(en)=>en,window:{location:{reload(){}}},ui:{addNotification(){}},
  errorCodeLink:code=>code,rpc:{declare:()=>()=>new Promise(()=>{})},vendorDisplayMember:()=>null,countryName:()=>'',
  protocolLabel:p=>p&&p.protocol||'',endpointText:()=>''};
vm.createContext(c);
for(const f of ['ui_logic','auto_panel','manual_panel','simple_home_policy','simple_home_panel'])vm.runInContext(fs.readFileSync('router/'+f+'.inc.js','utf8'),c);
const inventory={settings:{platform:'plain-openwrt',monitor_only:true,onboarding_complete:true,onboarding_version:1}};
const base={time:1000,server_time:1000,profiles:[{id:'wireguard:wgtest',time:1000,code:'VPN-003'},{id:'openvpn:ovtest',time:1000,code:'VPN-003'}],
  auto_control:{requested:'off',pair_phase:null,requested_at:0}};
// before the fix: the timeless SERVICE-STOPPED
const old=JSON.parse(JSON.stringify(base));old.native_failover={state:'SERVICE-STOPPED'};
const oldModel=c.autoControlModel(old,1000);
assert.equal(oldModel.fresh,false,'the old answer is not a fresh controller (this is what the VM showed)');
assert.equal(c.simpleHomeModel(old,inventory,1000).actionStop,true,'old: page asked to stop Auto first');
// after: DISABLED, fresh, monitor_only
const now=JSON.parse(JSON.stringify(base));now.native_failover={state:'DISABLED',monitor_only:true,time:1000,code:'PLAIN-OPENWRT-MONITOR-ONLY'};
const m=c.autoControlModel(now,1000);
assert.equal(m.fresh,true,'monitor-only controller is fresh');assert.equal(m.off,true,'and off');
assert.equal(m.on,false);assert.equal(m.stop,false,'no Stop is needed');assert.equal(m.color,'off');
const home=c.simpleHomeModel(now,inventory,1000);
assert.equal(home.actionStop,false,'no CONFIG-STOP-AUTO-FIRST, no "Auto is running"');
assert.notEqual(home.state,'unknown','no "controller state out of date"');
// a later answer keeps it fresh (time is stamped at each answer, so 30 s later it is fresh again)
now.time=1030;now.server_time=1030;now.native_failover.time=1030;now.profiles.forEach(p=>p.time=1030);
assert.equal(c.autoControlModel(now,1030).fresh,true);
// GL path unchanged: a running GL controller is still a Stop-first state
const gl=JSON.parse(JSON.stringify(base));gl.native_failover={time:1000,state:'OBSERVING',certified:true};gl.auto_control.requested='on';
assert.equal(c.autoControlModel(gl,1000).stop,true,'GL: Auto running still needs Stop');
// F-12 + wizard: source checks on the page module (the built page is what LuCI serves)
const page=fs.readFileSync('router/files/www/luci-static/resources/view/homensai-vpn/dashboard212.js','utf8');
assert(page.includes("gl=s.platform!=='plain-openwrt'&&!(b.firmware==='unknown'"),'plain OpenWrt is never named as a GL model');
assert(page.includes("'OpenWrt · '+(b.board_name||'…')"),'no "undefined" board name while the router has not answered');
assert(page.includes("(VER().plain?'':'<button class=\"btn ok\" data-act=\"wstart\""),'no Auto Start in the wizard on plain OpenWrt');
assert(page.includes("(VER().plain?'':'<p class=\"tiny mute\">'+t('Auto включится только по кнопке ниже."),'no "the button below" note without a button');
// F-06: with no channel the wizard's step 2 shows the same "Add a VPN channel" box (+ recommendation) as the home page
assert(page.includes("'No VPN clients found.'))+'</p>'+recoIf()+'<div class=\"prof\">'"),'wizard step 2 leads to "Add a VPN channel"');
assert(Buffer.byteLength(page)<=2000000,/* owner 18.11.2026: size bans lifted - only a runaway ceiling */ 'main page size bound: '+Buffer.byteLength(page));
console.log('test_monitor_only_page_ui OK');
