// R31 lanes on plain Linux/OpenWrt: the window inside the plain-OpenWrt channel panel of the optional module vpnadd<N>.js
// (router/ui/vpnadd.js). Off by default, never on GL.iNet firmware, every change confirmed, the emulation-only label shown.
const fs=require('fs'),vm=require('vm'),assert=require('assert'),path=require('path');
const ROOT=path.resolve(__dirname,'../..');
const menu=JSON.parse(fs.readFileSync(path.join(ROOT,'router/files/usr/share/luci/menu.d/luci-app-homensai-vpn.json'),'utf8'));
const page=menu['admin/services/homensai-vpn'].action.path.split('/').pop();
const number=page.replace('dashboard','');
const main=fs.readFileSync(path.join(ROOT,'router/files/www/luci-static/resources/view/homensai-vpn/'+page+'.js'),'utf8');
const moduleSource=fs.readFileSync(path.join(ROOT,'router/files/www/luci-static/resources/homensai-vpn/vpnadd'+number+'.js'),'utf8');

assert(!main.includes('PLAIN-OWNED-OFF')&&!main.includes('plain_lanes'),'the main page does not grow: the window comes with the optional module');
assert(Buffer.byteLength(main)<=2000000,/* owner 18.11.2026: size bans lifted - only a runaway ceiling */ 'main page size bound: '+Buffer.byteLength(main));
assert(!/new Function|\beval\(/.test(moduleSource)&&!/style="/.test(moduleSource),'module: no eval, no style attribute');

function element(){return {value:'',innerHTML:'',checked:false,listeners:{},addEventListener(n,f){this.listeners[n]=f;}};}
function load(replies,lang){
  const calls=[],modals=[],toasts=[];
  const ctx={t:(ru,en)=>lang==='ru'?ru:en,esc:s=>String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c])),
    codeOk:c=>typeof c==='string'&&/^[A-Z][A-Z0-9_-]{0,95}$/.test(c),
    rpcCall:(method,params)=>(...args)=>{calls.push([method,params,args]);const r=replies.shift();return r instanceof Error?Promise.reject(r):Promise.resolve(r);},
    toast:m=>toasts.push(m),reload:()=>{}};
  ctx.modal=o=>{const fields={};const box={o,fields,listeners:{},addEventListener(n,f){this.listeners[n]=f;},
    querySelector:sel=>{const m=/data-vad="([a-z]+)"/.exec(sel)||/(data-vln-[a-z]+(?:="\d+")?)/.exec(sel);if(!m)return null;return fields[m[1]]||(fields[m[1]]=element());}};
    modals.push(box);return box;};
  const sandbox={baseclass:{extend:o=>o},window:{},FileReader:class{}};
  vm.createContext(sandbox);
  const api=vm.runInContext('(function(){'+moduleSource.replace(/^'use strict';\n'require baseclass';\n/m,'')+'})()',sandbox).create(ctx);
  return {api,calls,modals,toasts};
}
const click=(box,attrs)=>box.listeners.click({target:{closest:sel=>{const key=/\[([a-z-]+)\]/.exec(sel)[1];return key in attrs?{getAttribute:a=>attrs[a],disabled:false}:null;}}});
const flush=()=>new Promise(r=>setImmediate(r));
const fld=(b,n)=>b.querySelector('[data-vad="'+n+'"]');
const same=(a,b,msg)=>assert.strictEqual(JSON.stringify(a),JSON.stringify(b),msg);
const SERVERS=[{id:'openvpn:nl1',name:'nl1',protocol:'openvpn'},{id:'wireguard:hw1',name:'NL',protocol:'wireguard'}];
const VIEW_OFF={done:true,code:null,platform:'plain-openwrt',enabled:false,gate:'PLAIN-OWNED-OFF',lanes:[],records:[],servers:SERVERS,error:null};

(async()=>{
  { // the channel panel offers the window with the label; the window loads the view: off by default
    const m=load([VIEW_OFF]);
    const panel=m.api.open({ch:[{id:'wireguard:hw1',protocol:'wireguard',name:'NL',interface:'hw1'}],st:[]});
    assert(panel.o.body.includes('data-vln-open')&&panel.o.body.includes('verified only in emulation'),'entry + label in the plain channel panel');
    click(panel,{'data-vln-open':''});await flush();
    const w=m.modals[1];
    assert.strictEqual(m.calls[0][0],'plain_lanes');same(m.calls[0][1],['action','lane','lane_id','confirm']);
    assert.strictEqual(m.calls[0][2][0],'view');
    assert(w.o.body.includes("not tested on a real router; tested on a customer's request".replace("'",'&#39;'))||w.o.body.includes('not tested on a real router'),'label');
    const html=fld(w,'lanes').innerHTML;
    assert(/off \(the default\)/.test(html)&&html.includes('data-vln="enable"')&&!html.includes('data-vln="add"'),'off by default, no add before enable: '+html);
  }
  { // Russian label word for word (owner 09.11.2026)
    const m=load([VIEW_OFF],'ru');m.api.plainLanes();await flush();
    assert(m.modals[0].o.body.includes('Разработано, проверено только в эмуляции, на реальном роутере не проверено; проверяется по запросу клиента.'));
  }
  { // GL.iNet firmware: the router refuses; the window says so with the code
    const m=load([{done:false,code:'PLAIN-OWNED-GL-FIRMWARE'}]);m.api.plainLanes();await flush();
    assert(m.modals[0].fields.lanes.innerHTML.includes('PLAIN-OWNED-GL-FIRMWARE'));
  }
  { // enable asks for a confirmation, then sends confirm=true and reloads the view
    const m=load([VIEW_OFF,{done:true,code:null,enabled:true},Object.assign({},VIEW_OFF,{enabled:true,gate:null})]);
    const w=m.api.plainLanes();await flush();
    click(w,{'data-vln':'enable'});
    const confirm=m.modals[1];assert.strictEqual(confirm.o.buttons.length,2);
    assert.strictEqual(m.calls.length,1,'nothing sent before the confirmation');
    await confirm.o.buttons[1].fn();await flush();
    same(m.calls[1][2],['enable',{},'',true]);
    assert(fld(w,'lanes').innerHTML.includes('data-vln="add"'),'add offered once the mode is on');
  }
  { // owner Start / Stop of lanes Auto: shown only with the mode on, stopped until the owner presses Start (confirmed)
    const on=Object.assign({},VIEW_OFF,{enabled:true,gate:null,auto:false});
    const m=load([on,{done:true,code:null,auto:true},Object.assign({},on,{auto:true}),{done:true,code:null,auto:false},on]);
    const w=m.api.plainLanes();await flush();
    assert(fld(w,'lanes').innerHTML.includes('stopped (only you start it)')&&fld(w,'lanes').innerHTML.includes('data-vln="start"'));
    click(w,{'data-vln':'start'});assert.strictEqual(m.calls.length,1,'nothing before the confirmation');
    await m.modals[1].o.buttons[1].fn();await flush();
    same(m.calls[1][2],['start',{},'',true]);
    assert(fld(w,'lanes').innerHTML.includes('data-vln="stop"'));
    click(w,{'data-vln':'stop'});await m.modals[2].o.buttons[1].fn();await flush();
    same(m.calls[3][2],['stop',{},'',true]);
    const off=load([VIEW_OFF]);const w2=off.api.plainLanes();await flush();
    assert(!fld(w2,'lanes').innerHTML.includes('data-vln-auto'),'no Auto control while the mode is off');
  }
  { // the form: devices lane from MACs and IPs, ladder WireGuard first; Check -> preview; a refusal names code and part
    const on=Object.assign({},VIEW_OFF,{enabled:true,gate:null});
    const m=load([on,{done:false,ok:false,code:'PLAIN-LANE-V6-UNSAFE',error:{code:'PLAIN-LANE-V6-UNSAFE',lane:'L1',part:'selector.macs'}}]);
    const w=m.api.plainLanes();await flush();
    click(w,{'data-vln':'add'});
    const f=m.modals[1];
    fld(f,'kind').value='devices';fld(f,'sel').value='AA-BB-CC-DD-EE-01 192.168.8.10, 192.168.9.0/24';fld(f,'res').value='9.9.9.9';
    fld(f,'purpose').value=' TV ';fld(f,'mode').value='strict';fld(f,'character').value='fast';
    f.querySelector('[data-vln-srv="0"]').checked=true;f.querySelector('[data-vln-srv="1"]').checked=true;
    await f.o.buttons[1].fn();await flush();
    const lane=m.calls[1][2][1];
    assert.strictEqual(m.calls[1][2][0],'preview');
    same(JSON.parse(JSON.stringify(lane)),{lane_id:'L1',purpose:'TV',character:'fast',dns_mode:'strict',
      selector:{kind:'devices',macs:['AA:BB:CC:DD:EE:01'],ips:['192.168.8.10'],cidrs:['192.168.9.0/24']},dns:{resolvers:['9.9.9.9']},
      chain:{p1:{protocol:'wireguard',servers:['wireguard:hw1']},p2:{protocol:'openvpn',servers:['openvpn:nl1']}}});
    assert(fld(f,'result').innerHTML.includes('PLAIN-LANE-V6-UNSAFE')&&fld(f,'result').innerHTML.includes('L1 · selector.macs'));
  }
  { // a domain lane carries accept_residual only when ticked; Create asks first, then add with confirm
    const on=Object.assign({},VIEW_OFF,{enabled:true,gate:null,records:[{lane_id:'L1'}]});
    const m=load([on,{done:true,code:null,lane:'L2'},on]);
    const w=m.api.plainLanes();await flush();click(w,{'data-vln':'add'});
    const f=m.modals[1];fld(f,'kind').value='dest';fld(f,'sel').value='bank.example.com 203.0.113.0/24 198.51.100.7 2001:db8::/32';fld(f,'res').value='10.9.0.6';
    f.querySelector('[data-vln-residual]').checked=true;f.querySelector('[data-vln-srv="1"]').checked=true;
    const pending=f.o.buttons[2].fn();
    const ask=m.modals[2];assert(ask.o.body.includes('never through the provider'));
    await ask.o.buttons[1].fn();await pending;await flush();
    const lane=m.calls[1][2][1];
    assert.strictEqual(lane.lane_id,'L2','the first free lane number');
    same(JSON.parse(JSON.stringify(lane.selector)),{kind:'dest',ips:['198.51.100.7'],cidrs:['203.0.113.0/24','2001:db8::/32'],domainsets:['bank.example.com']});
    assert.strictEqual(lane.accept_residual,true);assert.strictEqual(m.calls[1][2][3],true);
    same(m.toasts,['Lane created: L2']);
  }
  { // remove asks first; a lost answer is never shown as success
    const on=Object.assign({},VIEW_OFF,{enabled:true,gate:null,records:[{lane_id:'L3'}],lanes:[{lane_id:'L3',purpose:'Банк',state:'blocked',rule:{kind:'targets'},dns_mode:'strict',chain:[{protocol:'wireguard',servers:['wireguard:hw1']}],notices:['PLAIN-DOH-BESTEFFORT']}]});
    const m=load([on,new Error('timeout')]);
    const w=m.api.plainLanes();await flush();
    assert(fld(w,'lanes').innerHTML.includes('blocked')&&fld(w,'lanes').innerHTML.includes('PLAIN-DOH-BESTEFFORT'));
    click(w,{'data-vln':'remove','data-i':'0'});
    await m.modals[1].o.buttons[1].fn();await flush();
    same(m.calls[1][2],['remove',{},'L3',true]);
    assert(fld(w,'result').innerHTML.includes('PLAIN-APPLY-FAILED'),'lost answer told with a code');
    assert.strictEqual(m.toasts.length,0);
  }
  console.log('PASS: plain OpenWrt lanes window (off by default, GL refused, confirmations, form, label)');
})().catch(e=>{console.error(e);process.exit(1);});
