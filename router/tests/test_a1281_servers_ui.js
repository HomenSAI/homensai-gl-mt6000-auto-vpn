// «Свой VPN → Серверы и линии / Линии и правила» (owner 25.11.2026): the optional module ovservers<N>.js against the contract
// (private/ownvpn/ui-servers-mockup/API-CONTRACT.ru.md v1): hook in both designs, staged edits (one write behind «Сохранить»), conflict, lost
// answer, double click, partial / empty Lua lists, escaping, keys, order of lists, RU/EN. No browser, no router.
'use strict';
const fs=require('fs'),vm=require('vm'),path=require('path'),assert=require('assert');
const {load,ROOT,app,CSS}=require('./approved_page');
const number=app.ui_module.replace('dashboard','');
const main=fs.readFileSync(path.join(ROOT,'router/files/www/luci-static/resources/view/homensai-vpn/'+app.ui_module+'.js'),'utf8');
const src=fs.readFileSync(path.join(ROOT,'router/files/www/luci-static/resources/homensai-vpn/ovservers'+number+'.js'),'utf8');
const esc=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const flush=()=>new Promise(r=>setTimeout(r,10));
const plain=x=>JSON.parse(JSON.stringify(x));

// ---------- hook, CSP, writes ----------
assert(main.includes("var OSM={n:'homensai-vpn.ovservers"+number+"'"),'the hook names this module');
assert(!main.includes('function svCreate('),'the page itself does not carry the module');
assert(/function ovServersOpen\(\)/.test(main)&&main.split('function ovServersOpen(').length===2,'one function');
assert(/laneAddr:function\(set,done\)/.test(main),'one hook for the lane address window');
assert(!/style="/.test(src)&&!/<style/.test(src)&&!/new Function|\beval\(/.test(src)&&!/setAttribute\(\s*['"]style/.test(src)&&!/\.cssText/.test(src),'CSP');
assert(!/localStorage|sessionStorage/.test(src),'edits and keys are never stored');
const calls=[...src.matchAll(/call\((\[[^\]]*\]),'([a-z_]+)'/g)].map(m=>m[2]).sort();
assert.deepStrictEqual([...new Set(calls)],['edit','parse','parse_drop','refresh','replace','server_now'],'only the contract actions');  // a12-113: + server_now («Перейти сейчас»); a12-94 B-11: servers_get through the read method
assert(src.includes("c.rpcCall('ownvpn_state',['part'])('servers')"),'B-11 + a13-137: the list is read through the read ACL method ownvpn_state (part servers)');  // a12-86: + replace (test_a1286_lanes_ui.js)
assert(calls.filter(x=>x==='edit').length===1,'one place of writing the edits');
assert((src.match(/rpcCall\('([a-z_]+)'/g)||[]).every(x=>/'(ownvpn|ownvpn_status|ownvpn_view|ownvpn_state)'/.test(x)),'no other RPC (Auto, terms)');
assert(!/terms_accept|native_start|native_stop|setup_/.test(src),'terms and Auto are never touched');
assert(fs.readFileSync(CSS,'utf8').includes('.hvx .svp{position:fixed'),'styles shipped');
for(const lang of ['ru','en']){
  const p=load({lang});
  // a12-82 (owner 26.11 decision 26, rewritten): the menu item «Серверы и линии» is the page of the editor (one button, both views, both
  // modes); Settings -> 5 «Страны и линии» links to it
  // a12-83 (owner 26.11 decision 30): no button to a window any more - the menu item opens Настройки › Свой VPN › Серверы и линии with the page
  for(const view of ['f5','f1']){p.T.HV.view=view;const h=p.T.pages.servers();assert(h.includes('data-svhost="srv"')&&!h.includes('data-act="ovservers"'),lang+' '+view+': the page itself, not a button');}
  assert(/data-act="sset" data-v="servers"/.test(p.T.pages.settings())&&/data-act="sset" data-v="rules"/.test(p.T.pages.settings()),lang+' settings: the sub-pages «Серверы и линии» and «Линии и правила»');
}
console.log('PASS: hook in both designs, CSP, one write');

// ---------- the module ----------
function fixture(over){
  const S=(id,st,ping,x)=>Object.assign({id,proto:'wg',name:'n-'+id,host:'198.51.100.'+id.slice(1),host_name:null,port:51820,transport:'udp',country:'de',account:'i1',psk:false,origin:'gl',enabled:true,usable:true,code:null,leaving:null,state:st,pause_left:st==='pause'?360:null,n:1,lines:[],carries:[],reserves:[],answers:1,failures:0,first_answer_s:.3,ping_ms:ping,ping_ago:ping==null?null:60},x||{});
  return Object.assign({done:true,code:null,api:1,rev:7,mode:'on',limits:{servers_per_wg:32,servers_total:256,ops:200,name:64},
    order:{wg:{mode:'fastest',mode_own:false,pin:null,ids:['s1','s2','s3','s4','s5','s6']},ovpn:{mode:'list',mode_own:true,pin:null,ids:['h1','h2']}},
    accounts:[{id:'i1',provider:'fixture',servers:6}],profiles:[{id:'v1',servers:2,login:true}],
    servers:[S('s1','off',5,{enabled:false}),S('s2','dead',10),S('s3','pause',11),S('s4','unknown',null),S('s5','alive',50),S('s6','carrier',60,{carries:['c1']}),S('h1','reserve',30,{proto:'ovpn',profiles:['v1'],reserves:['c1']}),S('h2','alive',20,{proto:'ovpn',profiles:['v1'],transport:'tcp',port:443,country:'qx'})],
    lines:[{line:'c1',role:'pair',set:null,name:null,enabled:true,order:0,active:'t1',primary:'t1',end:'block',off:'pair',fallback:null,other_protocol:true,members:[{tunnel:'t1',proto:'wg',dev:'ovw1',server:'s6',countries:['de'],servers:['s1','s2','s3','s4','s5','s6'],other:[],walk:['s5']},{tunnel:'v1',proto:'ovpn',dev:'ovo1',server:'h1',countries:null,servers:['h1','h2'],other:[],walk:['h2']}]},
      {line:'c2',role:'lane',set:'youtube',name:'YouTube',enabled:true,order:1,active:'t2',primary:null,end:'block',off:'pair',fallback:{on:true,countries:['nl','pl'],locked:false},other_protocol:false,members:[{tunnel:'t2',proto:'wg',dev:'ovw2',server:'s5',countries:['de'],servers:['s5'],other:[],walk:[]}]},
      {line:'c3',role:'lane',set:'bank',name:'Bank',enabled:false,order:2,active:'t3',primary:null,end:'block',off:'pair',fallback:{on:false,countries:null,locked:true},other_protocol:false,members:[{tunnel:'t3',proto:'wg',dev:'ovw3',server:null,countries:['de'],servers:['s5'],other:[],walk:[]}]}],
    removed:[{key:'wg:203.0.113.9:51820:k',proto:'wg',name:'old',host:'203.0.113.9',port:51820}],last_edit:null,unsupported:['devices','dns_rework','lane_create']},over||{});
}
function mod(lang,answer,hooks,extra){
  const log=[],toasts=[],dlgs=[];
  const ctx={t:(ru,en)=>lang==='ru'?ru:en,esc,fmtTime:()=>'12:00',toast:x=>toasts.push(x),later:f=>setTimeout(f,0),dlg:o=>{dlgs.push(o);return extra&&extra.dlg?extra.dlg(o):o;},
    rpcCall:(method,params)=>(...args)=>{const q={method};(params||[]).forEach((k,i)=>{q[k]=args[i];});log.push(plain(q));try{return Promise.resolve(answer(q,log));}catch(e){return Promise.reject(e);}}};
  const box=Object.assign({baseclass:{extend:o=>o},setTimeout,Promise},extra&&extra.box);vm.createContext(box);
  const api=vm.runInContext('(function(){'+src.replace(/^\/\/.*\n'use strict';\n'require baseclass';\n/m,'')+'})()',box).create(Object.assign(ctx,{ownStatus:()=>ctx.rpcCall('ownvpn_status',[])()}));
  return {api,T:api._t,log,toasts,dlgs,open:()=>api.open(null,hooks||{}),edits:()=>log.filter(x=>x.action==='edit')};
}
const ok=r=>q=>(q.action==='servers_get'||q.part==='servers')?fixture(r):{done:true,code:'VPN-OWN-170',rev:8,results:[],leaving:[],notes:[]};
(async()=>{
  for(const lang of ['ru','en']){
    const ru=lang==='ru';
    // reading, full country names, no invented ping, absent features switched off with the reason
    let m=mod(lang,ok());await m.open();let h=m.T.html();
    assert(h.includes(ru?'Германия (de)':'Germany (de)')&&h.includes(ru?'qx — страна не определена':'qx — country unknown'),lang+' countries');
    assert(h.includes(ru?'нет замера':'no measurement')&&!/\bde-fra|sample/i.test(h),lang+' no invented ping');
    m.T.run('view',{v:'rules'});const rules=m.T.html();
    for(const x of ru?['Новая полоса','Устройства…','Взять правила из GL']:['New lane','Devices…','Take the GL rules'])assert(new RegExp('<button[^>]* disabled>[+ ]*'+x).test(rules),lang+' absent: '+x);
    assert((rules.match(/data-sv="lrm"/g)||[]).length===2,lang+' a12-86: «Удалить полосу…» on every lane (test_a1286_lanes_ui.js)');
    assert(rules.includes(ru?'в бэкенде этой версии нет':'backend of this version'),lang+' reason');
    assert((rules.match(/role="switch"/g)||[]).length===2,lang+' a switch on every lane, none on the pair');
    if(!ru)assert(!/[А-Яа-яЁё]/.test(h+rules),'EN has no Russian: '+((h+rules).match(/.{20}[А-Яа-яЁё]+.{20}/)||[])[0]);
    // no lane window: a reason; with the hook: called with the set
    assert(/disabled>(Адреса полосы|Lane addresses)/.test(rules),lang+' no hook -> reason');
    const got=[],hk=mod(lang,ok(),{laneAddr:s=>got.push(s)});await hk.open();hk.T.run('addr',{l:'c2'});assert.deepStrictEqual(got,['youtube'],lang+' lane hook');
    m.T.run('view',{v:'srv'});
    // default order of the list and of the picker; frozen while editing
    assert.deepStrictEqual(plain(m.T.shown('wg')),['s6','s5','s4','s3','s2','s1'].sort((a,b)=>['s5','s6','s4','s3','s2','s1'].indexOf(a)-['s5','s6','s4','s3','s2','s1'].indexOf(b)),lang+' working by ping, unchecked, pause, dead, off');
    const S=m.T.eff(),wg=()=>S.servers.filter(s=>s.proto==='wg');
    assert.deepStrictEqual(plain(m.T.pickOrder({list:wg,pick:{s6:1,s2:1},ctry:s=>s.country,inc:()=>true},'def')),['s6','s5','s4','s3','s2','s1'],lang+' ticked first only inside the group');
    m.T.run('toggle',{id:'s4',checked:false});
    assert.deepStrictEqual(plain(m.T.shown('wg')),['s5','s6','s4','s3','s2','s1'],lang+' no jump');
    m.T.run('resort',{p:'wg'});assert(m.T.shown('wg').indexOf('s4')>m.T.shown('wg').indexOf('s2'),lang+' sorted on demand');
    // staged only; an edit back to the router's value disappears
    assert(m.edits().length===0&&m.T.state().E['enabled:s4'].v===false,lang+' staged');
    m.T.run('toggle',{id:'s4',checked:true});assert.deepStrictEqual(Object.keys(m.T.state().E),[],lang+' back to clean');
    // the carrier asks; the last server of a line is refused (180)
    m.T.run('toggle',{id:'s6',checked:false});assert(/VPN-OWN-179/.test(m.dlgs[0].body)&&!m.T.state().E['enabled:s6'],lang+' carrier asks');
    m.T.run('toggle',{id:'s5',checked:false});assert(/VPN-OWN-180/.test(m.dlgs[1].body),lang+' last server refused');
    // all kinds of operations in one batch, double click = one write
    m.T.run('mode',{p:'wg',v:'list'});m.T.run('up',{id:'s3'});m.T.run('pin',{id:'h2'});m.T.run('swap');m.T.run('ltoggle',{l:'c2',checked:false});m.T.run('rdown',{l:'c2'});m.T.run('restore',{id:'wg:203.0.113.9:51820:k'});m.T.run('toggle',{id:'s1',checked:true});
    assert.strictEqual(m.T.addCommit('wg',{name:'x',host:'203.0.113.7',port:'51820',pub:'A'.repeat(43)+'=',psk:'',country:'nl',account:'i1',lines:['t1'],pin:true}),true);
    assert.strictEqual(m.T.lineCommit('c2','wg',{cs:['de','nl'],pick:{s5:1,s2:1},set:{},fall:{on:true,countries:null}}),true);
    assert.strictEqual(m.T.laneCommit('c2',{name:'YT',fall:{on:true,countries:['pl']},op:true}),true);
    m.T.save();m.T.save();await flush();await flush();
    assert.strictEqual(m.edits().length,1,lang+' double click');
    const e=m.edits()[0],by=o=>e.ops.filter(x=>x.op===o)[0];
    assert(e.base===7&&/^[A-Za-z0-9-]{8,40}$/.test(e.rid),lang+' base + rid');
    assert.deepStrictEqual(by('add').lines,['t1']);assert(by('add').ref&&by('pin')&&e.ops.some(x=>x.op==='pin'&&x.proto==='wg'&&x.server===by('add').ref),'pin by ref');
    assert.deepStrictEqual(by('members'),{op:'members',tunnel:'t2',servers:['s2','s5']});assert.deepStrictEqual(by('countries'),{op:'countries',tunnel:'t2',countries:['de','nl']});
    assert.deepStrictEqual(by('fallback'),{op:'fallback',line:'c2',on:true,countries:['pl']});assert.deepStrictEqual(by('other_protocol'),{op:'other_protocol',line:'c2',on:true});
    assert.deepStrictEqual(by('lane'),{op:'lane',line:'c2',on:false});assert.deepStrictEqual(by('lane_order'),{op:'lane_order',lines:['c3','c2']});assert.deepStrictEqual(by('lane_name'),{op:'lane_name',line:'c2',name:'YT'});
    assert.deepStrictEqual(by('primary'),{op:'primary',line:'c1',tunnel:'v1'});assert.deepStrictEqual(by('enable'),{op:'enable',server:'s1',on:true});assert(by('restore')&&by('mode')&&by('order').ids.length===6);
    assert(m.T.state().NEW.length===0&&!m.T.state().saving,lang+' nothing left to send');
    assert(!m.T.html().includes('A'.repeat(43)),lang+' a key is never displayed');
    // the form
    assert.deepStrictEqual(plain(m.T.check('wg',{name:'',host:'300.1.1.1',port:'0',pub:'x',account:'i9',lines:[]},null)),{host:'host',port:'port',pub:'key',account:'account'});
    assert.deepStrictEqual(plain(m.T.check('ovpn',{name:'',host:'198.51.100.2',port:'443',transport:'tcp',profile:'v1',lines:[]},null)),{host:'dup'});
    assert.strictEqual(m.T.lineCommit('c2','wg',{cs:['se'],pick:{s5:1},set:{},fall:null}),'VPN-OWN-180');
    assert(typeof m.T.lineCommit('c2','wg',{cs:[],pick:{s5:1},set:{},fall:null})==='string');
    assert.strictEqual(m.T.linesCommit('s5',['t1','t2']),'VPN-OWN-180');
    // conflict: nothing lost, the collision is named, the next save uses the new revision
    let n=0;const c=mod(lang,q=>{if((q.action==='servers_get'||q.part==='servers'))return n?fixture({rev:9,order:{wg:{mode:'fastest',pin:'s5',ids:['s1','s2','s3','s4','s5','s6']},ovpn:{mode:'list',pin:null,ids:['h1','h2']}},servers:fixture().servers.filter(s=>s.id!=='s4')}):fixture();
      if(!n++)return {done:false,code:'VPN-OWN-193',why:'revision',rev:9,errors:[]};return {done:true,code:'VPN-OWN-170',rev:10};});
    await c.open();c.T.run('toggle',{id:'s4',checked:false});c.T.run('pin',{id:'s6'});c.T.run('ltoggle',{l:'c2',checked:false});c.T.save();await flush();await flush();
    assert.deepStrictEqual(Object.keys(c.T.state().E).sort(),['lane:c2','pin:wg'],lang+' edits kept, the one without a target named');
    h=c.T.html();assert(h.includes('data-sv-msg="conflict"')&&h.includes('data-sv="ctheirs"')&&c.T.state().conf.length===2,lang+' conflict shown');
    c.T.run('ctheirs',{i:String(c.T.state().conf.findIndex(x=>!x.lost))});assert.deepStrictEqual(Object.keys(c.T.state().E),['lane:c2'],lang+' take the router value');
    c.T.save();await flush();await flush();assert(c.edits()[1].base===9&&c.edits()[0].rid!==c.edits()[1].rid,lang+' new base, new rid');
    // lost answer: unknown, re-read, the same rid on repeat, no other save meanwhile
    let k=0;const l=mod(lang,q=>{if((q.action==='servers_get'||q.part==='servers'))return fixture();if(!k++)throw new Error('lost');return {done:true,code:'VPN-OWN-170',rev:8};});
    await l.open();l.T.run('ltoggle',{l:'c2',checked:false});const before=l.log.length;l.T.save();await flush();await flush();
    assert(l.T.state().unknown&&l.T.html().includes('data-sv-msg="unknown"')&&l.log.slice(before).filter(x=>(x.action==='servers_get'||x.part==='servers')).length===1,lang+' unknown + re-read');
    l.T.run('toggle',{id:'s1',checked:true});assert(!l.T.state().E['enabled:s1']);l.T.save();assert.strictEqual(l.edits().length,1,lang+' locked until known');
    l.T.run('repeat');l.T.run('repeat');await flush();await flush();assert(l.edits().length===2&&l.edits()[0].rid===l.edits()[1].rid&&!l.T.state().unknown&&!Object.keys(l.T.state().E).length,lang+' same rid once');
    // busy: the same rid again; refused operations named and kept; an unknown shape is no answer
    let u=0;const b=mod(lang,q=>(q.action==='servers_get'||q.part==='servers')?fixture():u++<2?{done:false,code:'VPN-OWN-048',why:'busy'}:{done:false,code:'VPN-OWN-193',why:'ops',errors:[{i:0,code:'VPN-OWN-182',why:'key',field:'pub'}]});
    await b.open();b.T.run('ltoggle',{l:'c2',checked:false});b.T.save();for(let i=0;i<6;i++)await flush();
    assert(b.edits().length===3&&new Set(b.edits().map(x=>x.rid)).size===1,lang+' busy retried');
    h=b.T.html();assert(h.includes('data-sv-msg="errors"')&&h.includes('VPN-OWN-182')&&b.T.state().E['lane:c2'],lang+' refused kept');b.T.run('dropop',{i:'0'});assert(!b.T.state().E['lane:c2']);
    const z=mod(lang,q=>(q.action==='servers_get'||q.part==='servers')?fixture():[]);await z.open();z.T.run('ltoggle',{l:'c2',checked:false});z.T.save();await flush();await flush();assert(z.T.state().unknown,lang+' no known shape');
    // partial / empty Lua lists, an older backend, no answer
    for(const r of [{servers:{},lines:{},removed:{},accounts:{},profiles:{},order:{},limits:{},unsupported:{},last_edit:null},{servers:undefined,lines:undefined,order:undefined,removed:null},{lines:[{line:'c1',role:'pair',members:{}},null,7],servers:[null,{},{id:'s1',proto:'wg'},{id:'s1',proto:'wg'}]}]){
      const x=mod(lang,ok(r));await x.open();assert(x.T.html().length>500,lang+' partial');x.T.run('view',{v:'rules'});assert(x.T.html().length>300);x.T.save();assert(!x.edits().length);}
    for(const a of [()=>({done:false,code:'VPN-OWN-129'}),()=>({}),()=>[],()=>null,()=>{throw new Error('x');}]){const x=mod(lang,a);await x.open();assert(x.T.html().includes('data-sv="reread"'),lang+' nothing read');['toggle','save','add','line','rup','zzz','__proto__'].forEach(y=>x.T.run(y,{id:'s1'}));}
    // escaping: hostile values in every text field, also as ids and codes
    const evil='"><img src=x onerror=1>\'',f=fixture();f.servers.forEach(s=>{s.name=evil;s.host=evil;s.account=evil;s.code=evil;s.usable=false;s.country=evil;s.transport=evil;});f.servers[0].id=evil;f.lines.forEach(x=>{x.name=evil;x.members.forEach(y=>{y.dev=evil;});});f.lines[1].set=evil;f.lines[1].line=evil;f.lines[1].members[0].tunnel=evil;f.accounts[0].provider=evil;f.accounts[0].id=evil;f.profiles[0].id=evil;f.removed[0].name=evil;f.removed[0].key=evil;f.last_edit={code:evil,t:1};
    const x=mod(lang,q=>(q.action==='servers_get'||q.part==='servers')?f:{done:false,code:evil,why:evil,errors:[{i:evil,code:evil,why:evil,id:evil}]},{laneAddr(){}});await x.open();h=x.T.html();x.T.run('view',{v:'rules'});h+=x.T.html();
    x.T.run('view',{v:'srv'});x.T.run('line',{l:'c1',p:'wg'});x.T.run('redit',{l:evil});x.T.run('srvlines',{id:evil});x.T.run('del',{id:'s2'});x.T.run('edit',{id:'s2'});x.T.run('add',{p:'ovpn'});x.T.run('restore',{id:evil});x.T.run('ltoggle',{l:evil,checked:false});x.T.save();await flush();await flush();h+=x.T.html();x.T.run('save');
    x.dlgs.forEach(d=>{h+=d.body;});assert(x.dlgs.length>=6&&!/<img/.test(h)&&!/"><img/.test(h),lang+' escaped');
    assert(!/data-act="code" data-code="[^"]*[^A-Z0-9_"-]/.test(h),lang+' only real codes become links');
    // files: no token -> nothing to add; the add goes by reference, the token is dropped with its last server
    const p=mod(lang,ok());await p.open();const it=p.T.parseItems({items:[{n:0,file:'a.conf',type:'wg',result:'account',name:'a',host:'203.0.113.5',port:51820,country:'nl'},{n:1,type:'wg',result:'dup',dup:'s3'},{n:2,type:'ovpn',result:'bad',why:'client_cert'}]},'tok');
    assert.deepStrictEqual(plain(it.map(y=>y.ok)),[true,false,false]);assert(p.T.parseItems({items:{}},'tok').length===0&&!p.T.parseItems({items:[{n:0,result:'new'}]},null)[0].ok);
    p.T.addParsed([it[0]],['t1','v1']);const op=p.T.build().ops[0];assert.deepStrictEqual(plain(op),{op:'add',ref:op.ref,lines:['t1'],place:'last',proto:'wg',from:{token:'tok',n:0}});
    p.T.run('undo');await flush();assert(p.log.some(y=>y.action==='parse_drop'&&y.token==='tok'),lang+' token dropped');
    // a carrying server: the address is not editable
    const s6=p.T.eff().servers.find(s=>s.id==='s6');p.T.editCommit(s6,{name:'zz',country:'de',host:'203.0.113.200',port:'1',pub:'',lines:['t1'],pin:false});assert.deepStrictEqual(Object.keys(p.T.state().E),['f:s6|name'],lang+' carrier: name only');
    // leaving is shown, not offered again; mode off is said
    const lv=mod(lang,ok({mode:'off',servers:fixture().servers.map(s=>s.id==='s6'?Object.assign(s,{leaving:'remove'}):s)}));await lv.open();h=lv.T.html();
    assert(h.includes(ru?'удаляется: сначала смена сервера':'being removed: server change first')&&h.includes('data-sv-msg="mode"')&&!lv.T.build().ops.length,lang+' leaving + mode off');
    // merge a12-81 (contract v1.1: a row with leaving:"remove" accepts no operation; the backend's order ids leave out a removed server - an
    // id of it in «order» refuses the whole batch as unknown): a new order never names the server being removed
    const lo=mod(lang,ok({servers:fixture().servers.map(s=>s.id==='s6'?Object.assign(s,{leaving:'remove',enabled:false}):s)}));await lo.open();
    lo.T.run('mode',{p:'wg',v:'list'});lo.T.run('up',{id:'s3'});const oo=lo.T.build().ops.filter(x=>x.op==='order')[0];
    assert(oo&&oo.ids.length===5&&oo.ids.indexOf('s6')<0&&oo.ids.indexOf('s3')>=0,lang+' order without the removed server: '+JSON.stringify(oo));
    // review 26.11: on a row with leaving:"remove" (still switched on, list mode) every operation control is off - «Lines of the server»,
    // the name (edit), 1st, up / down, drag, the switch, remove - and none of them stages anything when called anyway
    const rmv=mod(lang,ok({order:{wg:{mode:'list',mode_own:true,pin:null,ids:['s1','s2','s3','s4','s5','s6']},ovpn:{mode:'list',mode_own:true,pin:null,ids:['h1','h2']}},
      servers:fixture().servers.map(s=>s.id==='s6'?Object.assign(s,{leaving:'remove'}):s)}));await rmv.open();h=rmv.T.html();
    const row=id=>(h.match(new RegExp('<tr data-id="'+id+'"[^>]*>[\\s\\S]*?</tr>'))||[''])[0],ctl=(r,k)=>(r.match(new RegExp('<(?:button|input)[^>]*data-sv="'+k+'"[^>]*>'))||[''])[0];
    const r6=row('s6'),r5=row('s5');
    for(const k of ['srvlines','pin','up','down','toggle','del'])assert(/ disabled/.test(ctl(r6,k))&&ctl(r6,k),lang+' removed row: '+k+' off: '+ctl(r6,k));
    assert(!/data-sv="edit"/.test(r6)&&r6.includes('n-s6')&&!/draggable/.test(r6.slice(0,r6.indexOf('>'))),lang+' removed row: no edit link, not draggable');
    assert(!/ disabled/.test(ctl(r5,'srvlines'))&&/data-sv="edit"/.test(r5)&&/draggable/.test(r5.slice(0,r5.indexOf('>'))),lang+' a normal row keeps its controls');
    const nd=rmv.dlgs.length;
    for(const k of ['srvlines','edit','pin','up','down','del','undel'])rmv.T.run(k,{id:'s6'});rmv.T.run('toggle',{id:'s6',checked:false});
    assert(rmv.dlgs.length===nd&&!Object.keys(rmv.T.state().E).length&&!rmv.T.build().ops.length,lang+' removed row: nothing staged '+JSON.stringify(rmv.T.state().E));
    // review 26.11: the line dialog («Members and countries…») neither counts nor sends a server with leaving:"remove" - its members
    // operation names only the line's other servers (the backend refuses a removed id as unknown, and the whole batch with it)
    const ld=mod(lang,ok({servers:fixture().servers.map(s=>s.id==='s6'?Object.assign(s,{leaving:'remove'}):s)}));await ld.open();
    assert.strictEqual(ld.T.lineCommit('c2','wg',{cs:['de'],pick:{s6:1},set:{},fall:{on:true,countries:null}}),'VPN-OWN-180',lang+' a removed server is no live server of a line');
    assert.strictEqual(ld.T.lineCommit('c1','wg',{cs:['de'],pick:{s2:1,s3:1,s4:1,s5:1,s6:1},set:{},fall:null}),true);
    const mo=ld.T.build().ops.filter(x=>x.op==='members');
    assert(mo.length===1&&mo[0].tunnel==='t1'&&JSON.stringify(mo[0].servers)===JSON.stringify(['s2','s3','s4','s5']),lang+' members without the removed server: '+JSON.stringify(mo));
    assert(!Object.keys(ld.T.state().E).some(k=>/\|s6$/.test(k)),lang+' nothing staged for the removed server '+JSON.stringify(Object.keys(ld.T.state().E)));
  }
  // a12-81 review: two overlapping batches (a second drop while the first is still parsed) share the one router upload place:
  // every take() goes through one queue, so each parse reads its own file and nothing dropped is lost
  {
    let slot=null,inFlight=0,maxFlight=0;
    const el=()=>{const h={};return {h,innerHTML:'',textContent:'',disabled:false,value:'',files:[],classList:{add(){},remove(){}},addEventListener:(k,f)=>{h[k]=f;},focus(){}};};
    const E={'.drop':el(),'input[type=file]':el(),'.drop label':el(),'[data-up]':el(),'[data-mb="1"]':el()},bg=el();
    const D={bg,q:s=>E[s]||null,all:()=>[],say(){}};
    class FormData{constructor(){this.m={};}append(k,v){this.m[k]=v;}}
    const fetch=(url,o)=>{inFlight++;maxFlight=Math.max(maxFlight,inFlight);slot=o.body.m.filedata.body;
      return new Promise(r=>setTimeout(()=>{inFlight--;r({ok:true,json:()=>Promise.resolve({})});},30));};
    const parse=q=>(q.action==='servers_get'||q.part==='servers')?fixture():q.action==='parse'&&q.text===undefined?
      new Promise(r=>setTimeout(()=>r({done:true,token:'tk-'+q.name,items:[{n:0,file:q.name,type:'wg',result:'new',name:'x',host:slot,port:1}]}),20)):{done:true};
    const u=mod('en',parse,{},{box:{fetch,FormData},dlg:()=>D});await u.open();u.T.run('upload',{p:'wg'});
    u.dlgs[u.dlgs.length-1].onOpen(D);
    const f=(n,b)=>({name:n,size:100,body:b,text:()=>Promise.resolve(b)});
    E['.drop'].h.drop({preventDefault(){},dataTransfer:{files:[f('a.zip','host-a'),f('b.zip','host-b')]}});
    await new Promise(r=>setTimeout(r,5));
    E['input[type=file]'].files=[f('c.zip','host-c')];E['input[type=file]'].h.change();
    E['.drop'].h.drop({preventDefault(){},dataTransfer:{files:[f('d.zip','host-d')]}});
    for(let i=0;i<40&&!/d\.zip/.test(E['[data-up]'].innerHTML);i++)await new Promise(r=>setTimeout(r,20));
    const h=E['[data-up]'].innerHTML;
    for(const n of ['a','b','c','d'])assert(new RegExp(n+'\\.zip</td><td class="hm">[^<]*</td><td>x <span class="mono">host-'+n+':1<').test(h),'own file parsed: '+n+' in '+h);
    assert.strictEqual(maxFlight,1,'one upload at a time');assert(!/Parsing/.test(h)&&!E['[data-mb="1"]'].disabled,'idle again');
  }
  console.log('PASS a12-81 servers and lines');
})().catch(e=>{console.error(e);process.exit(1);});
