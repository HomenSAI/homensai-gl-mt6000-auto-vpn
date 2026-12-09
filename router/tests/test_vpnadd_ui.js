// R18 «Добавить VPN-канал»: the optional module vpnadd<N>.js (router/ui/vpnadd.js) and its tiny hook in the main page.
const fs=require('fs'),vm=require('vm'),assert=require('assert'),path=require('path');
const ROOT=path.resolve(__dirname,'../..');
const menu=JSON.parse(fs.readFileSync(path.join(ROOT,'router/files/usr/share/luci/menu.d/luci-app-homensai-vpn.json'),'utf8'));
const page=menu['admin/services/homensai-vpn'].action.path.split('/').pop();
const number=page.replace('dashboard','');
const main=fs.readFileSync(path.join(ROOT,'router/files/www/luci-static/resources/view/homensai-vpn/'+page+'.js'),'utf8');
const moduleSource=fs.readFileSync(path.join(ROOT,'router/files/www/luci-static/resources/homensai-vpn/vpnadd'+number+'.js'),'utf8');
const app=JSON.parse(fs.readFileSync(path.join(ROOT,'VERSION.json'),'utf8')).application;

// ---------- the hook ----------
assert(main.includes("var VAD={n:'homensai-vpn.vpnadd"+number+"',p:0};"),'hook names this release\'s module');
assert(main.includes('data-act="vpnadd"')&&main.includes('vpnadd:vpnAddOpen'),'button and action are wired');
assert(main.includes("'VPN-IMPORT-LOAD-FAILED'"),'a module that does not load is told with its code');
assert(!main.includes('WG-IMPORT-SCRIPT-HOOK'),'the reasons come with the module, not the main page');
assert(Buffer.byteLength(main)<=2000000,/* owner 18.11.2026: size bans lifted - only a runaway ceiling */ 'main page size bound: '+Buffer.byteLength(main));
assert(app.ui_lazy_modules.indexOf('homensai-vpn/vpnadd'+number+'.js')>=0,'vpnadd module declared in VERSION.json');
assert(!/new Function|\beval\(/.test(moduleSource)&&!/style="/.test(moduleSource),'module: no eval, no style attribute');

// ---------- the module ----------
function element(){const e={value:'',innerHTML:'',files:null,listeners:{},addEventListener(n,f){this.listeners[n]=f;}};return e;}
function load(replies){
  const calls=[],modals=[],toasts=[];let reloaded=0;
  const fields={kind:element(),file:element(),name:element(),user:element(),pass:element(),result:element()};
  fields.kind.value='wireguard';
  const box={querySelector:sel=>{const m=/data-vad="([a-z]+)"/.exec(sel);return m?fields[m[1]]:null;}};
  const ctx={t:(ru,en)=>en,esc:s=>String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c])),
    codeOk:c=>typeof c==='string'&&/^[A-Z][A-Z0-9_-]{0,95}$/.test(c),
    rpcCall:(method,params)=>(...args)=>{calls.push([method,params,args]);const r=replies.shift();return r instanceof Error?Promise.reject(r):Promise.resolve(r);},
    modal:o=>{modals.push(o);return box;},toast:m=>toasts.push(m),reload:()=>{reloaded++;}};
  const readers=[];let defer=false;
  class FileReader{readAsText(f){this.result=f.text;if(defer)readers.push(this);else this.onload();}}
  const sandbox={baseclass:{extend:o=>o},window:{},FileReader};
  vm.createContext(sandbox);
  const api=vm.runInContext('(function(){'+moduleSource.replace(/^'use strict';\n'require baseclass';\n/m,'')+'})()',sandbox).create(ctx);
  return {api,calls,modals,toasts,fields,readers,defer:v=>{defer=v;},reloaded:()=>reloaded};
}
const flush=()=>new Promise(r=>setImmediate(r));
const SUMMARY={kind:'wireguard',addresses:['10.9.0.2/32'],dns:[],peers:[{endpoint_host:'vpn.example',endpoint_port:51820,allowed_ips:2,preshared_key:true}]};
(async()=>{
  { // choose a file: kind and name follow the file name; Check sends check_only and shows the masked summary
    const m=load([{saved:false,checked:true,code:null,summary:SUMMARY}]);
    m.api.open();
    const o=m.modals[0];assert.strictEqual(o.title,'Add a VPN channel');
    assert.strictEqual(JSON.stringify(o.buttons.map(b=>b.t)),'["Cancel","Check","Add"]');
    assert(/never shown or logged/.test(o.body)&&/type="password"/.test(o.body),'explains secrecy; password field');
    m.fields.file.files=[{name:'My-Provider.conf',size:300,text:'[Interface]\nPrivateKey = SECRET\n'}];
    m.fields.file.listeners.change();
    assert.strictEqual(m.fields.kind.value,'wireguard');assert.strictEqual(m.fields.name.value,'My_Provider');
    await o.buttons[1].fn();await flush();
    assert.strictEqual(JSON.stringify(m.calls[0][1]),'["kind","name","file","username","password","check_only"]');
    assert.strictEqual(m.calls[0][2][5],true,'check_only');
    assert(m.fields.result.innerHTML.includes('vpn.example:51820')&&m.fields.result.innerHTML.includes('PSK'),'summary shown');
    assert(!m.fields.result.innerHTML.includes('SECRET'),'no key on the page');
  }
  { // Add: a refusal names code, line and directive; the password field is cleared after the send
    const m=load([{saved:false,code:'OVPN-IMPORT-SCRIPT',line:13,detail:'up'}]);
    m.api.open();const o=m.modals[0];
    m.fields.file.files=[{name:'office.ovpn',size:300,text:'client\nup /x\n'}];m.fields.file.listeners.change();
    assert.strictEqual(m.fields.kind.value,'openvpn');
    m.fields.user.value='u';m.fields.pass.value='p';
    await o.buttons[2].fn();await flush();
    assert.strictEqual(m.calls[0][2][5],false);assert.strictEqual(m.calls[0][2][3],'u');assert.strictEqual(m.calls[0][2][4],'p');
    assert.strictEqual(m.fields.pass.value,'','password cleared after the send');
    const html=m.fields.result.innerHTML;
    assert(html.includes('OVPN-IMPORT-SCRIPT')&&html.includes('Line 13')&&html.includes('· up')&&/runs a program/.test(html),html);
  }
  { // saved: toast, the next step (choose primary/reserve), reload
    const m=load([{saved:true,code:null,name:'vpn1',summary:SUMMARY,notice:'WIREGUARD-NETIFD-RESTART-NEEDED'}]);
    m.api.open();m.fields.file.files=[{name:'a.conf',size:10,text:'x'}];m.fields.file.listeners.change();
    await m.modals[0].buttons[2].fn();await flush();
    assert.deepStrictEqual(m.toasts,['Channel added: vpn1']);
    assert(/primary or reserve/.test(m.modals[1].body));assert(/WIREGUARD-NETIFD-RESTART-NEEDED.*reboot the router once/.test(m.modals[1].body),'netifd notice shown');m.modals[1].buttons[0].fn();assert.strictEqual(m.reloaded(),1);
  }
  { // GL.iNet: honest refusal with the panel path; no file chosen: nothing is sent; oversize file refused in the browser
    const m=load([{saved:false,code:'VPN-IMPORT-GL-USE-PANEL',line:0,detail:''}]);
    m.api.open();await m.modals[0].buttons[1].fn();assert.strictEqual(m.calls.length,0,'no file: nothing sent');
    m.fields.file.files=[{name:'big.conf',size:60000,text:'x'}];m.fields.file.listeners.change();
    assert(m.fields.result.innerHTML.includes('VPN-IMPORT-TOO-LARGE'));
    m.fields.file.files=[{name:'a.conf',size:10,text:'x'}];m.fields.file.listeners.change();
    await m.modals[0].buttons[2].fn();await flush();
    assert(m.fields.result.innerHTML.includes('GL.iNet panel'));
  }
  { // a lost answer is told, never a silent success
    const m=load([new Error('timeout')]);m.api.open();m.fields.file.files=[{name:'a.conf',size:10,text:'x'}];m.fields.file.listeners.change();
    await m.modals[0].buttons[2].fn();await flush();assert(m.fields.result.innerHTML.includes('no answer from the router'));
  }
  { // FileReader race: a late load of an older file never replaces a newer choice; read error and cleared choice leave no text
    const m=load([{saved:false,checked:true,code:null,summary:SUMMARY}]);m.defer(true);m.api.open();
    m.fields.file.files=[{name:'a.conf',size:10,text:'OLD'}];m.fields.file.listeners.change();
    m.fields.file.files=[{name:'b.conf',size:10,text:'NEW'}];m.fields.file.listeners.change();
    m.readers[1].onload();m.readers[0].onload();
    await m.modals[0].buttons[1].fn();await flush();
    assert.strictEqual(m.calls[0][2][2],'NEW','the late older read does not win');
    const n=load([]);n.defer(true);n.api.open();
    n.fields.file.files=[{name:'a.conf',size:10,text:'OLD'}];n.fields.file.listeners.change();n.readers[0].onload();
    n.fields.file.files=[];n.fields.file.listeners.change();
    await n.modals[0].buttons[1].fn();assert.strictEqual(n.calls.length,0,'no file selected: nothing sent');
    const e=load([]);e.defer(true);e.api.open();
    e.fields.file.files=[{name:'a.conf',size:10,text:'OLD'}];e.fields.file.listeners.change();e.readers[0].onload();
    e.fields.file.files=[{name:'b.conf',size:10,text:'X'}];e.fields.file.listeners.change();e.readers[1].onerror();
    assert(e.fields.result.innerHTML.includes('VPN-IMPORT-NOT-TEXT'),'read error shown');
    await e.modals[0].buttons[1].fn();assert.strictEqual(e.calls.length,0,'read error: previous text is not sent');
  }
  console.log('PASS: vpnadd module (hook, check, add, refusal with line, GL, lost answer, secrets cleared)');

  // ---------- R14: the plain-OpenWrt channel panel (same lazy module, open({ch,st})) ----------
  { // the page: the button exists on platform plain-openwrt only; GL.iNet keeps its page unchanged
    const A=require('./approved_page');
    for(const plat of ['plain-openwrt',undefined]){
      const p=A.load({mutate:x=>{if(plat)x.settings.platform=plat;}});
      const html=String(p.T.settingsA());
      assert.strictEqual(html.includes('data-act="vpnch"'),!!plat,'channel button only on plain OpenWrt ('+plat+')');
      assert(html.includes('data-act="vpnadd"'),'the add wizard stays on both');
      if(plat){ // the press loads the lazy module and hands it the inventory channels and the status rows
        const opened=[];p.c.L.require=name=>Promise.resolve({create:()=>({open:a=>opened.push([name,a])})});
        p.T.HV.root={contains:()=>true};
        const btn={dataset:{act:'vpnch'},tagName:'BUTTON',getAttribute:()=>null,closest:()=>btn};
        p.T.onClick({target:btn,preventDefault(){}});p.T.HV.root=null;await flush();await flush();
        assert.strictEqual(opened.length,1,'module opened once');assert(/vpnadd[0-9]+$/.test(opened[0][0]),opened[0][0]);
        assert(Array.isArray(opened[0][1].ch)&&Array.isArray(opened[0][1].st),'channels and status rows passed');
      }
    }
  }
  const CH=[{id:'wireguard:vpnA',name:'vpnA',protocol:'wireguard',interface:'vpnA',administrative_state:'enabled'},
            {id:'openvpn:vpnB',name:'vpnB',protocol:'openvpn',interface:'vpnB',administrative_state:'disabled'},
            {id:'x',protocol:'other'}];
  const ST=[{id:'wireguard:vpnA',code:'VPN-001'}];
  function openPanel(replies){
    const calls=[],modals=[],toasts=[];let click=null;const out=element();
    const box={querySelector:sel=>sel==='[data-vad="result"]'?out:null,addEventListener:(n,f)=>{if(n==='click')click=f;}};
    const ctx={t:(ru,en)=>en,esc:s=>String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c])),
      codeOk:c=>typeof c==='string'&&/^[A-Z][A-Z0-9_-]{0,95}$/.test(c),
      rpcCall:(method,params)=>(...args)=>{calls.push([method,params,args]);const r=replies.shift();return r instanceof Error?Promise.reject(r):Promise.resolve(r);},
      modal:o=>{modals.push(o);return box;},toast:m=>toasts.push(m)};
    const sandbox={baseclass:{extend:o=>o},window:{},FileReader:class{}};vm.createContext(sandbox);
    const api=vm.runInContext('(function(){'+moduleSource.replace(/^'use strict';\n'require baseclass';\n/m,'')+'})()',sandbox).create(ctx);
    api.open({ch:CH,st:ST});
    const press=(k,i,disabled)=>click({target:{closest:()=>({disabled:!!disabled,getAttribute:a=>a==='data-i'?String(i):k})}});
    return {calls,modals,toasts,out,press};
  }
  { // list: the two VPN channels with state and three buttons; a disabled channel offers Down only
    const p=openPanel([]);const b=p.modals[0].body;
    assert.strictEqual(p.modals[0].title,'Plain OpenWrt channels');
    assert(b.includes('vpnA')&&b.includes('WireGuard')&&b.includes('down (VPN-001)'),'state from the status row');
    assert(b.includes('vpnB')&&b.includes('disabled in its settings'),'disabled channel told');
    assert(!b.includes('data-i="2"'),'a non-VPN row is not offered');
    assert.strictEqual((b.match(/data-vch="/g)||[]).length,6,'three buttons per channel');
    assert(/data-vch="up" data-i="1" disabled/.test(b)&&/data-vch="bring-up" data-i="1" disabled/.test(b)&&!/data-vch="down" data-i="1" disabled/.test(b),'disabled: Down only');
    assert(/Every press asks for a confirmation/.test(b));
  }
  { // a press asks first; Cancel sends nothing; confirm sends {profile, action}; done is told and toasted
    const p=openPanel([{done:true,profile:'wireguard:vpnA',action:'bring-up',steps:2}]);
    p.press('bring-up',0);const c=p.modals[1];
    assert.strictEqual(c.title,'Bring up: vpnA');assert(/comes straight back up/.test(c.body));
    assert.strictEqual(JSON.stringify(c.buttons.map(x=>x.t)),'["Cancel","Bring up"]');assert.strictEqual(p.calls.length,0,'nothing before the confirmation');
    await c.buttons[1].fn();await flush();
    assert.strictEqual(JSON.stringify(p.calls[0].slice(0,2)),'["plain_channel",["profile","action"]]');
    assert.deepStrictEqual(p.calls[0][2],['wireguard:vpnA','bring-up']);
    assert.deepStrictEqual(p.toasts,['Bring up: vpnA']);assert(p.out.innerHTML.includes('done'),p.out.innerHTML);
  }
  { // Down is a danger confirmation; a refusal names its code and reason
    const p=openPanel([{done:false,code:'PLAIN-CHANNEL-COMMAND-FAILED',failed:'ubus down'}]);
    p.press('down',0);assert.strictEqual(p.modals[1].buttons[1].cls,'danger');assert(/VPN-001/.test(p.modals[1].body));
    await p.modals[1].buttons[1].fn();await flush();
    assert(p.out.innerHTML.includes('PLAIN-CHANNEL-COMMAND-FAILED')&&/init script returned an error/.test(p.out.innerHTML)&&p.out.innerHTML.includes('(ubus down)'));
  }
  { // item 159 F-15: Remove is offered only for a channel "Add a VPN channel" created (imported), as a danger confirmation
    const saved=CH[0].imported;CH[0].imported=true;
    const p=openPanel([{done:true,profile:'wireguard:vpnA',action:'remove',steps:5}]);const b=p.modals[0].body;
    assert(/data-vch="remove" data-i="0"/.test(b)&&!/data-vch="remove" data-i="1"/.test(b),'Remove only on the imported channel');
    p.press('remove',0);const c=p.modals[1];
    assert.strictEqual(c.title,'Remove: vpnA');assert.strictEqual(c.buttons[1].cls,'danger');assert(/provider file\s+with its keys/.test(c.body));
    assert.strictEqual(p.calls.length,0,'nothing before the confirmation');
    await c.buttons[1].fn();await flush();
    assert.deepStrictEqual(p.calls[0][2],['wireguard:vpnA','remove']);
    CH[0].imported=saved;
  }
  { // a lost answer is unknown, never success; while a press runs, another is told BUSY and not sent
    let resolve;const p=openPanel([new Error('timeout')]);
    p.press('up',0);const pending=p.modals[1].buttons[1].fn();
    await pending.catch(()=>{});await flush();
    assert(p.calls.length===1);assert(/result is unknown/.test(p.out.innerHTML)&&!/done/.test(p.out.innerHTML),p.out.innerHTML);
    const q=openPanel([new Promise(r=>{resolve=r;})]);
    q.press('up',0);const running=q.modals[1].buttons[1].fn();
    q.press('down',0);assert.strictEqual(q.modals.length,2,'no second confirmation while busy');assert(q.out.innerHTML.includes('PLAIN-CHANNEL-BUSY'));
    resolve({done:false,code:'PLAIN-CHANNEL-DISABLED'});await running;await flush();
    assert(/Enable it there first/.test(q.out.innerHTML));
    q.press('up',1,true);assert.strictEqual(q.modals.length,2,'a disabled button does nothing');
  }
  { // no channel: the panel says so and points to the add wizard; a forged code is never shown
    const calls=[],modals=[];const ctx={t:(ru,en)=>en,esc:s=>String(s),codeOk:c=>typeof c==='string'&&/^[A-Z][A-Z0-9_-]{0,95}$/.test(c),
      rpcCall:()=>()=>Promise.resolve({}),modal:o=>{modals.push(o);return {};},toast(){}};
    const sandbox={baseclass:{extend:o=>o},window:{},FileReader:class{}};vm.createContext(sandbox);
    const api=vm.runInContext('(function(){'+moduleSource.replace(/^'use strict';\n'require baseclass';\n/m,'')+'})()',sandbox).create(ctx);
    api.open({ch:[],st:[]});assert(/no WireGuard or OpenVPN channel/.test(modals[0].body)&&/Add a VPN channel/.test(modals[0].body));
    assert(api.chWhy({code:'<script>'}).includes('PLAIN-CHANNEL-COMMAND-FAILED'),'a forged code falls back');
  }
  assert(!main.includes("'PLAIN-CHANNEL-BUSY'"),'the panel texts come with the module, not the main page');
  console.log('PASS: R14 channel panel (plain only button, confirm, done, refusal, lost answer, busy, disabled, empty)');
})().catch(e=>{console.error(e);process.exit(1);});
