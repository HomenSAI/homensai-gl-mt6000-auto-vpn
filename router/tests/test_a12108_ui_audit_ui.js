// a12-108 UI audit (owner 29.11 18:15 «всё ли нажимается, все ли статусы срабатывают»): the wiring gaps the static audit of -107 found, on the
// SHIPPED page and its lazy modules:
//  1. «Вернуть как было» refused while «Свой VPN» leads (PREINSTALL-RESTORE-OWN-MODE-ON) said «result unknown» - now its own words;
//  2. a waiting enable (VPN-OWN-310) could not be cancelled from the page (the only promised way, «Вернуть управление GL», is hidden while the
//     mode is off; «GL» on the switch only showed a note) - now a button in the window and «GL» on the switch send ownvpn restore -> VPN-OWN-312;
//  3. the read-only flash (VPN-OWN-388) was said only inside the «Own VPN» window - now on the home band and every own-VPN settings page;
//  4. the lane switch of «Главная» showed a bare code on a refusal, never repeated a busy module, never re-read the state after a refusal;
//  5. an unconfirmed immediate save (SETUP-SAVE-UNCONFIRMED) rolled the switch back blindly - now the settings are read again;
//  6. «Отправить тестовое сообщение» with unsaved Telegram edits tested the OLD saved values silently - now the page says so first;
//  7. the advisor's apply changed recovery values without re-reading the settings (a later «Save» rolled them back);
//  8. the lazy modules (lanes, lane wizard, add channel, experiment) showed codes without the numeric code; a lost channel_import answer
//     was shown as VPN-IMPORT-WRITE-FAILED («changes undone») although the result is unknown; added channels did not re-read the inventory;
//  9. «Серверы и линии»: the 2-minute follow of «Обновить из GL» ended silently on «173 started».
// usage: node router/tests/test_a12108_ui_audit_ui.js
'use strict';
const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert');
const {load,strip,ROOT}=require('./approved_page');
const flush=()=>new Promise(r=>setTimeout(r,30));
const menu=JSON.parse(fs.readFileSync(path.join(ROOT,'router/files/usr/share/luci/menu.d/luci-app-homensai-vpn.json'),'utf8'));
const number=menu['admin/services/homensai-vpn'].action.path.split('/').pop().replace('dashboard','');
const LAZY=path.join(ROOT,'router/files/www/luci-static/resources/homensai-vpn');
const lazySrc=n=>fs.readFileSync(path.join(LAZY,n+number+'.js'),'utf8');
const esc=s=>String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
function lazyModule(name,ctx){
  const sb={baseclass:{extend:o=>o},window:{},setTimeout:()=>0,setInterval:()=>0,clearInterval(){},Date,Math,JSON,Promise};
  vm.createContext(sb);
  const f=vm.runInContext('(function(){'+lazySrc(name).replace(/^'use strict';\n'require baseclass';\n/m,'')+'})()',sb);
  return f.create(ctx);
}
const FC={setting:true,consent:1,warning_version:1,allowed:true,code:null};

(async()=>{
  for(const lang of ['ru','en']){
    const W=(a,b)=>lang==='ru'?a:b,t=W;
    // ---------- 1. restore refused in own mode: its own words, never «result unknown» ----------
    {
      const fails=[];
      const R=lazyModule('restore',{t,esc,codeOk:c=>typeof c==='string'&&/^[A-Z][A-Z0-9_-]{0,95}$/.test(c),
        rpcCall:m=>()=>Promise.resolve(m==='restore_info'?{available:false,code:'PREINSTALL-RESTORE-OWN-MODE-ON'}:{}),modal:()=>({querySelector:()=>null}),toast(){},
        failModal:(title,code,extra)=>fails.push({title,code,extra})});
      await R.open();await flush();
      assert.strictEqual(fails.length,1,lang+' restore: one refusal');
      assert.strictEqual(fails[0].code,'PREINSTALL-RESTORE-OWN-MODE-ON',lang+' restore: the router code');
      assert(fails[0].extra.includes(W('«GL + Авто»','«GL + Auto»'))&&!fails[0].extra.includes(W('Результат неизвестен','The result is unknown')),lang+' restore: says to give control back to GL first');
    }
    // ---------- 2a. the window: a waiting enable has its own cancel button -> ownvpn restore ----------
    {
      const calls=[];let st={mode:'off',full_control:FC,enable:{code:'VPN-OWN-310',t:1,wait:600}};
      const b={html:'',addEventListener(){}},slot={set innerHTML(v){b.html=v;},get innerHTML(){return b.html;}};b.querySelector=()=>slot;
      const ov=lazyModule('ownvpn',{t,esc,modal:()=>b,ownStatus:()=>Promise.resolve(st),later:()=>0,
        rpcCall:m=>(...a)=>{calls.push([m,a]);if(m==='ownvpn'&&a[0]==='restore'){st={mode:'off',full_control:FC,enable:{code:'VPN-OWN-312',t:2}};return Promise.resolve({done:true,code:'VPN-OWN-312',status:st});}return Promise.resolve({});}});
      const w=ov.open();await flush();
      assert(/data-ov="enable_cancel"/.test(b.html),lang+' window: the cancel button of the wait');
      assert(!/data-ov="restore"/.test(b.html),lang+' window: no «return» while GL leads (mode off)');
      w.click({target:{closest:sel=>sel==='[data-ov]'?{getAttribute:k=>k==='data-ov'?'enable_cancel':null}:null}});await flush();
      const sent=calls.filter(c=>c[0]==='ownvpn');
      assert.strictEqual(JSON.stringify(sent),JSON.stringify([['ownvpn',['restore',0]]]),lang+' window: RPC ownvpn restore (the backend cancels the wait with the mode off)');
      assert(/data-ov-answer="done"/.test(b.html)&&b.html.includes('005-015-312'),lang+' window: VPN-OWN-312 with its numeric code');
      assert(!/data-ov="enable_cancel"/.test(b.html),lang+' window: the wait line is gone');
      // Nano uiaudit X2: a stale page (the module enabled meanwhile) never sends restore (that would be a real return to GL)
      st={mode:'off',full_control:FC,enable:{code:'VPN-OWN-310',t:1,wait:600}};const w2=ov.open();await flush();
      st={mode:'on',full_control:FC,enable:{code:'VPN-OWN-135',t:3}};calls.length=0;
      w2.click({target:{closest:sel=>sel==='[data-ov]'?{getAttribute:k=>k==='data-ov'?'enable_cancel':null}:null}});await flush();
      assert.strictEqual(calls.filter(c=>c[0]==='ownvpn').length,0,lang+' window: stale wait - nothing sent');
      assert(/data-ov-answer="gone"/.test(b.html),lang+' window: stale wait - said');
    }
    // ---------- 2b. the switch «GL» during the wait asks, then cancels it ----------
    {
      const P=load({lang,answers:{ownvpn_status:()=>({mode:'off',full_control:FC,enable:{code:'VPN-OWN-310',t:1,wait:600}}),ownvpn:args=>args[0]==='restore'?{done:true,code:'VPN-OWN-312',status:{mode:'off',full_control:FC,enable:{code:'VPN-OWN-312'}}}:{}}});
      P.T.ovTake({mode:'off',full_control:FC,enable:{code:'VPN-OWN-310',t:1,wait:600}});
      P.T.ovModeSwitch('gl');
      assert.strictEqual(P.modals.length,1,lang+' switch: a question first');
      assert(strip(P.modals[0].body).includes(W('VPN продолжит вести GL','GL keeps running VPN')),lang+' switch: the question says what happens');
      assert.strictEqual(P.calls.filter(c=>c.method==='ownvpn').length,0,lang+' switch: nothing sent before the confirmation');
      P.modals[0].buttons[1].fn();await flush();await flush();
      const c=P.calls.filter(x=>x.method==='ownvpn');
      assert(c.length===1&&c[0].args[0]==='restore'&&c[0].args[1]===0,lang+' switch: RPC ownvpn restore');
      assert(P.toasts.some(m=>/VPN-OWN-312 \(005-015-312\)/.test(m)),lang+' switch: VPN-OWN-312 said with its numeric code');
      assert.strictEqual(P.T.OVT.busy,false,lang+' switch: busy cleared');
      // Nano uiaudit X2: the module enabled meanwhile - the confirmation sends nothing
      const Q=load({lang,answers:{ownvpn_status:()=>({mode:'on',full_control:FC,enable:{code:'VPN-OWN-135'}})}});
      Q.T.ovTake({mode:'off',full_control:FC,enable:{code:'VPN-OWN-310',t:1,wait:600}});
      Q.T.ovModeSwitch('gl');Q.modals[0].buttons[1].fn();await flush();await flush();
      assert.strictEqual(Q.calls.filter(x=>x.method==='ownvpn').length,0,lang+' switch: stale wait - nothing sent');
      assert.strictEqual(Q.T.OVT.busy,false,lang+' switch: stale wait - busy cleared');
    }
    // ---------- 3. the read-only flash on the home band and the own-VPN settings pages ----------
    {
      const P=load({lang});
      P.T.ovTake({mode:'on',full_control:FC,channels:[],flash_ro:{why:'mount',t:1}});P.T.snap();
      for(const [n,h] of [['band',P.T.shStateHTML()],['mode',P.T.ssetMode()],['servers',P.T.ssetSrv('srv')],['rules',P.T.ssetSrv('rules')]]){
        assert(/data-flash-ro="mount"/.test(h),lang+' flash ro: '+n+' says it');
        assert(/VPN-OWN-388 \(\s*005-015-388\s*\) — /.test(strip(h)),lang+' flash ro: '+n+' with the code, numeric code and decoding');
        assert(strip(h).includes(W('сохранение настроек и правок серверов на этих страницах отклоняется','saving settings and server edits on these pages is refused'))&&!strip(h).includes(W('только до перезагрузки','only until the reboot')),lang+' flash ro: '+n+' says a save is refused (a12-110: one true statement with VPN-OWN-389, never «lasts until the reboot»)');
      }
      P.T.ovTake({mode:'on',full_control:FC,channels:[]});P.T.snap();
      assert(!/data-flash-ro/.test(P.T.shStateHTML()+P.T.ssetMode()),lang+' flash ro: nothing on a writable flash');
    }
    // ---------- 4. the lane switch of «Главная»: reason, busy repeat, re-read ----------
    {
      let n=0;
      const P=load({lang,answers:{ownvpn_view:()=>({rev:5}),ownvpn:()=>(++n===1?{done:false,code:'VPN-OWN-048',why:'busy'}:{done:false,code:'VPN-OWN-193',why:'revision',rev:6,errors:[]})}});
      P.T.ovTake({mode:'on',full_control:FC,channels:[]});
      const x={id:'c4',name:'YouTube'};P.c.setTimeout=fn=>setTimeout(fn,0);  // the 2 s pause of the repeat runs at once here
      P.T.LH.write(x,false);
      for(let i=0;i<12;i++)await flush();
      const ed=P.calls.filter(c=>c.method==='ownvpn');
      assert.strictEqual(ed.length,2,lang+' lane: the busy module is asked again');
      assert.strictEqual(ed[0].args[2],ed[1].args[2],lang+' lane: the same request id on the repeat (no double write after a lost answer)');
      assert(P.toasts.some(m=>/1\/3/.test(m)),lang+' lane: the repeat is said');
      const m=P.modals[P.modals.length-1];
      assert(m&&/VPN-OWN-193/.test(strip(m.body))&&strip(m.body).includes(W('копия на роутере изменилась','the copy on the router changed')),lang+' lane: the refusal says its reason');
      assert.strictEqual(P.T.OVS.t,0,lang+' lane: the state is read again after the refusal');
      assert.strictEqual(P.T.LH.busy===undefined?false:P.T.LH.busy,false,lang+' lane: not left busy');
    }
    // ---------- 5. an unconfirmed immediate save shows what the router holds ----------
    {
      let inv=0,base=null;
      const P=load({lang,answers:{setup_response:()=>({saved:false,code:'SETUP-SAVE-UNCONFIRMED'}),
        inventory:()=>{inv++;return Object.assign({},base,{settings:Object.assign({},base.settings,{fast_switch:true})});}}});
      base=P.inventory;base.settings.fast_switch=false;inv=0;
      P.T.draft().fast=false;
      await P.T.saveImmediate('fast',true);for(let i=0;i<5;i++)await flush();
      assert(inv>=1,lang+' unconfirmed save: the settings are read again');
      assert.strictEqual(P.T.draft().fast,true,lang+' unconfirmed save: the switch shows the router value, not a blind roll-back');
      assert(P.modals.some(o=>/SETUP-SAVE-UNCONFIRMED/.test(strip(o.body))),lang+' unconfirmed save: said with its code');
    }
    // ---------- 6. Telegram test with unsaved edits ----------
    {
      const P=load({lang,answers:{telegram_test:()=>({code:'TELEGRAM-TEST-DELIVERED'})}});
      P.T.HV.dirty.tg=true;P.T.tgTest();await flush();
      assert.strictEqual(P.calls.filter(c=>c.method==='telegram_test').length,0,lang+' tg: nothing sent while the form is not saved');
      assert(strip(P.modals[0].body).includes(W('СОХРАНЁННЫМ','SAVED')),lang+' tg: says the test uses the saved values');
      P.modals[0].buttons[1].fn();await flush();
      assert.strictEqual(P.calls.filter(c=>c.method==='telegram_test').length,1,lang+' tg: sent after the owner chose so');
      P.T.HV.busy.tg=false;P.T.HV.dirty.tg=false;P.T.tgTest();await flush();
      assert.strictEqual(P.calls.filter(c=>c.method==='telegram_test').length,2,lang+' tg: a saved form tests at once');
    }
    // ---------- 7. advisor apply re-reads the settings ----------
    {
      const P=load({lang});
      const before=P.calls.filter(c=>c.method==='inventory').length;
      await P.T.advRpc(()=>Promise.resolve({saved:true}),'ok');await flush();
      assert(P.calls.filter(c=>c.method==='inventory').length>before,lang+' advisor: the settings are read again after an apply');
    }
  }
  // ---------- 8. lazy modules: codes with the numeric code; lost import answer = unknown; inventory re-read ----------
  const main=fs.readFileSync(path.join(ROOT,'router/files/www/luci-static/resources/view/homensai-vpn/dashboard'+number+'.js'),'utf8');
  assert(/codeFull:codeFull,codeNum:codeNum,reloadInventory:reloadInventory/.test(main),'the lazy modules get codeFull / codeNum / reloadInventory');
  assert(/m\.create\(\{t:t,esc:esc,rpcCall:rpcCall,toast:toast,modal:modal,codeFull:codeFull\}\)/.test(main),'the experiment module gets codeFull');
  const lanes=lazySrc('lanes'),vad=lazySrc('vpnadd'),exp=lazySrc('exp'),ovs=lazySrc('ovservers');
  assert(!/data-code="SETUP-SAVE-UNCONFIRMED">SETUP-SAVE-UNCONFIRMED<\/a>/.test(lanes),'lanes / lane wizard: no bare code link');
  assert(/function lcf\(k\)\{return \(c\.codeFull&&c\.codeFull\(k\)\)/.test(lanes),'lanes: codes through codeFull');
  assert(/if\(done>=ids\.length\)\{if\(c\.reloadInventory\)c\.reloadInventory\(\);/.test(lanes),'lane wizard: the settings are read again after the save');
  assert(/function codeLink\(c\)\{return \(ctx\.codeFull&&ctx\.codeFull\(c\)\)/.test(exp),'experiment: codes through codeFull');
  assert(!/<b>VPN-IMPORT-WRITE-FAILED<\/b>/.test(vad)&&/data-vad-unknown>'\+cb\('RPC-BRIDGE-UNCONFIRMED'\)/.test(vad),'add channel: a lost answer is «result unknown», never «write failed»');
  assert(/saved===true\)\{text=null;if\(c\.reloadInventory\)c\.reloadInventory\(\);/.test(vad),'add channel: the inventory is read again');
  assert(!/Settings → Channels|Настройки → Каналы/.test(vad),'add channel: no menu item that does not exist');
  {
    const V=lazyModule('vpnadd',{t:(r,e)=>e,esc,codeOk:c=>typeof c==='string'&&/^[A-Z][A-Z0-9_-]{0,95}$/.test(c),codeNum:c=>c==='PLAIN-APPLY-FAILED'?'005-099-001':'',rpcCall:()=>()=>Promise.resolve({}),modal:()=>({querySelector:()=>null}),toast(){}});
    assert(V,'add channel module loads');
  }
  // ---------- 9. «Серверы и линии»: the end of the follow is said ----------
  assert((ovs.match(/else pollEnd\(\);/g)||[]).length===4,'servers: both follows (refresh / replace) end said, on an answer and on a lost read');
  assert(/data-sv-msg="poll-stopped"/.test(ovs),'servers: the stopped follow has its line');
  console.log('test_a12108_ui_audit_ui: OK');
})().catch(e=>{console.error(e);process.exit(1);});
