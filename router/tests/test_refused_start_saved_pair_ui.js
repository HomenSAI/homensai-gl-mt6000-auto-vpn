// Item 159 F-19 and F-20 (GL-like emulator, virtual user, 09.11.2026).
// F-19: "Accept terms and turn Auto on" lost its answer (slow router) and the page said only "The command did not reach the
// router (AUTO-CONTROL-FAILED)", while the router's status already named why Auto cannot start (native_failover.blockers:
// VENDOR-CODE-UNVERIFIED, MT3000-FIRMWARE-UNVERIFIED, FW3-...). Now the re-read state shows those reasons - the same
// catalogued list as a refused Start, every code opens its Help text and what to do.
// F-20: the pair was saved (plan_source/plan_target) but its GL tunnels gave no stable identity (inactive profiles), and Home
// said "Finish setup - choose a primary and a different reserve" and "not chosen". A saved pair is not unfinished setup.
const fs=require('fs'),vm=require('vm'),assert=require('assert');
const PAGE=process.env.QA_PAGE||'router/files/www/luci-static/resources/view/homensai-vpn/dashboard212.js';
const page=fs.readFileSync(PAGE,'utf8');
function fn(name){const m=page.match(new RegExp('function '+name+'\\(c?b?\\)\\{[\\s\\S]*?\\n\\}'));assert(m,name+' is in the page');return m[0];}
// ---- F-19 ----
const modals=[];
const ctx={t:(ru,en)=>en,esc:s=>String(s),codeOk:c=>typeof c==='string'&&/^[A-Z][A-Z0-9_-]{0,95}$/.test(c),
  codeNotice:c=>'<notice '+c+'>',autoBlockerText:c=>'text of '+c,modal:o=>{modals.push(o);return {};},toast:()=>{},paintLive:()=>{},
  HV:{st:{}},V:null,snap:()=>({now:1000}),autoCommandSequence:1,autoCommandPending:null,autoCommand:()=>{},
  autoControlModel:()=>({fresh:true,on:false,off:true})};
vm.createContext(ctx);
vm.runInContext(fn('startRefused')+'\n'+fn('autoLost'),ctx);
ctx.HV.st={auto_control:{requested:'off',requested_at:0},native_failover:{state:'DISABLED',time:1000,
  blockers:['VENDOR-CODE-UNVERIFIED','MT3000-FIRMWARE-UNVERIFIED','FW3-INCLUDE-CONTRACT-UNVERIFIED','<bad>']}};
ctx.autoLost({sequence:1,stop:false,baseline:0});
let m=modals.pop();
assert.equal(m.title,'Auto did not start','a lost answer with known reasons is a refused Start, not "did not reach the router"');
for(const c of ['VENDOR-CODE-UNVERIFIED','MT3000-FIRMWARE-UNVERIFIED','FW3-INCLUDE-CONTRACT-UNVERIFIED']){
  assert(m.body.includes('data-code="'+c+'"')&&m.body.includes('text of '+c),c+' listed with its catalogued text and a code link');}
assert(!m.body.includes('<bad>'),'only valid codes reach the page');
assert(m.body.includes('<notice AUTO-START-REFUSED>'));
// no reasons, or a lost Stop: the honest generic message stays
ctx.HV.st.native_failover={state:'DISABLED',time:1000};ctx.autoLost({sequence:1,stop:false,baseline:0});
assert.equal(modals.pop().title,'The command did not reach the router');
ctx.HV.st.native_failover={state:'OBSERVING',time:1000,blockers:['VENDOR-CODE-UNVERIFIED']};ctx.autoLost({sequence:1,stop:true,baseline:0});
assert.equal(modals.pop().title,'The command did not reach the router','a lost Stop never shows Start reasons');
// a refused Start answer uses the same list
ctx.startRefused(['VENDOR-CODE-CHANGED']);m=modals.pop();assert(m.body.includes('data-code="VENDOR-CODE-CHANGED"'));
// ---- F-20 ----
const q={E:()=>({}),bi:(en)=>en,Date,statusNow:()=>1000,countryName:()=>'',protocolLabel:p=>p.protocol,endpointText:()=>'',
  vendorDisplayMember:()=>null,rpc:{declare:()=>()=>new Promise(()=>{})},window:{}};
vm.createContext(q);
for(const f of ['ui_logic','auto_panel','manual_panel','simple_home_policy','simple_home_panel'])vm.runInContext(fs.readFileSync('router/'+f+'.inc.js','utf8'),q);
const off={time:1000,profiles:[],native_failover:{time:1000,state:'STOPPED'},auto_control:{requested:'off',pair_phase:'STOPPED'}};
const saved={settings:{plan_source:'wireguard:peer_1001',plan_target:'openvpn:200_2001',plan_source_tunnel:'wireguard:wgclient1',plan_target_tunnel:'openvpn:ovpnclient1'}};
assert.equal(q.simpleHomeModel(off,saved,1000).setupRequired,false,'saved pair whose tunnels have no stable identity is not "finish setup"');
assert.equal(q.simpleHomeModel(off,{settings:{}},1000).setupRequired,true,'nothing saved: finish setup');
assert.equal(q.simpleHomeModel(off,{settings:{plan_source:'a',plan_target:'a'}},1000).setupRequired,true,'the same channel twice is not a pair');
assert(page.includes("return p?profileName(p):V.s.plan_source?NODATA():t('не выбран','not chosen');"),'cards: a saved channel without data says "no data", not "not chosen"');
assert(page.includes("if(!p)return V.s.plan_source?{lamp:'n',state:'stale',text:NODATA()"),'reading of a saved channel without a live profile is "no data"');
// main page size: the decision log moved into the optional module (restore<N>.js), opened through a tiny hook
assert(page.includes("function decisionsModal(){lazyMod(RST).then(function(m){m.decisions();}")&&!page.includes("rpcCall('statistics',['kind','after','until'])('probe'"),'decision log is lazy');
assert(fs.readFileSync('router/files/www/luci-static/resources/homensai-vpn/restore212.js','utf8').includes("c.rpcCall('statistics',['kind','after','until'])('probe',0,0)"),'decision log in the optional module');
assert(Buffer.byteLength(page)<=2000000,/* owner 18.11.2026: size bans lifted - only a runaway ceiling */ 'main page size bound: '+Buffer.byteLength(page));
console.log('test_refused_start_saved_pair_ui OK');
