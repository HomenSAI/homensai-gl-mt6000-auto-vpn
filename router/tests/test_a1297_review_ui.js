// a12-97: findings of the -96 reviews in the page, on the SHIPPED page in a vm:
//  W-01 (HELP-WIZ-96) a fresh router: «Свой VPN» on the switch opens the consent window (VPN-OWN-129 / 130 = the owner's permission or the
//       confirmed warning is missing), never «здесь не включается»; that refusal stays for real refusals (044, unreadable settings);
//  W-08 the «Свой VPN» branch of the wizard shows no Auto readiness rows (the Auto preparation, the continuous Auto acceptance);
//  W-14 «Старт» of the lanes Auto (vpnadd<N>.js) is kept but disabled with the stub code VPN-INST-187; nothing is sent;
//  E-20 (ERRDB-96) an out-of-range setting says SETUP-RANGE (VPN-SET-074) with its numeric code and decoding, never a bare UI code;
//  E-21 every own VPN code line of the page = code + numeric code (005-015-NNN) + the database decoding (ovCodeLine = codeFull).
'use strict';
const fs=require('fs'),vm=require('vm'),path=require('path'),assert=require('assert');
const {load,ROOT}=require('./approved_page');
const ERRDB=fs.readFileSync(path.join(ROOT,'router/files/www/luci-static/resources/homensai-vpn/errdb.txt'),'utf8');
const strip=h=>String(h).replace(/<[^>]*>/g,'').replace(/\s+/g,' ');
const flush=()=>new Promise(r=>setTimeout(r,30));
const ROOTN={contains:()=>true,querySelector:()=>null,querySelectorAll:()=>[],appendChild(){}};
const click=(P,act,v)=>(P.T.HV.root=P.T.HV.root||ROOTN,P.T.onClick({target:{closest:()=>({dataset:{act,v},getAttribute:k=>k==='data-v'?v:null})},preventDefault(){}}));

async function own(lang,fc,extra){
  const P=load({lang,answers:{ownvpn_status:()=>Object.assign({mode:'off',settings:{},full_control:fc},extra||{})}});
  P.T.ERRDB(ERRDB);const opened=[];
  P.c.L.require=()=>Promise.resolve({create:()=>({open:(a,b)=>opened.push(b||{})})});
  P.T.OVS.t=0;P.T.B.ovcard();await flush();P.T.snap();
  return Object.assign(P,{opened});
}

(async()=>{
  for(const lang of ['ru','en']){
    // ---------- W-01 ----------
    for(const code of ['VPN-OWN-129','VPN-OWN-130']){
      const P=await own(lang,{setting:code==='VPN-OWN-130',consent:null,allowed:false,code});
      P.T.ovModeSwitch('own');await flush();
      assert(P.opened.length===1&&P.opened[0].fromToggle===true,lang+' W-01 '+code+': the switch opens the consent window');
      assert(!P.modals.some(m=>/не включается|cannot run here/.test(m.title||'')),lang+' W-01 '+code+': never «здесь не включается»');
      assert(!P.calls.some(c=>c.method==='ownvpn'),lang+' W-01: nothing is sent for the owner');
    }
    for(const [fc,extra,why] of [[{allowed:false,code:'VPN-OWN-044'},{},'another board'],[{allowed:false,code:'VPN-OWN-129'},{settings_bad:true},'unreadable settings']]){
      const P=await own(lang,fc,extra);
      P.T.ovModeSwitch('own');await flush();
      const m=P.modals[P.modals.length-1]||{};
      assert(P.opened.length===0&&/не включается|cannot run here/.test(m.title||'')&&(m.body||'').includes(fc.code),lang+' W-01 '+why+': the real refusal stays, with its code');
    }
    // ---------- W-08 ----------
    {
      const P=load({lang,mutate:({status,settings})=>{status.system_readiness=Object.assign({},status.system_readiness,{preparation:{state:'pending',ready:false}});settings.detected_router_model='mt6000';}});
      const T=P.T;T.HV.wiz=true;T.HV.wmode='own';T.HV.step=1;T.snap();
      const o=strip(T.B.ready());
      assert(!/Подготовка роутера|Router preparation|Непрерывный режим|Continuous mode/.test(o),lang+' W-08: no Auto rows in the «Свой VPN» wizard: '+o);
      T.HV.wmode='gl';T.snap();
      const g=strip(T.B.ready());
      assert(/Подготовка роутера|Router preparation/.test(g)&&/Непрерывный режим|Continuous mode/.test(g),lang+' W-08: the GL branch keeps them');
    }
    // ---------- E-20 ----------
    {
      const P=load({lang});P.T.ERRDB(ERRDB);P.T.snap();
      const row=P.T.SETTINGS_TABLE.find(r=>r.ctl==='number'&&r.save&&r.save.kind!=='ui'&&r.min!=null);
      assert(row,'a number row with bounds');
      P.T.setInput({dataset:{setrow:row.id},value:String(Number(row.min)-1000000)});
      const h=P.T.setRowHTML(row);
      assert(h.includes('data-cfull="SETUP-RANGE"')&&/VPN-SET-074 \(005-005-074\) SETUP-RANGE — \S/.test(strip(h))&&!h.includes('UI-SETTING-RANGE'),lang+' E-20: '+strip(h).slice(-200));
    }
    // ---------- E-21 ----------
    {
      const P=load({lang,answers:{ownvpn_status:()=>({mode:'on',settings:{},code:'VPN-OWN-051',events:[[1,'VPN-OWN-163'],[2,'VPN-OWN-139'],[3,'VPN-OWN-047']],channels:[],tunnels:[]})}});
      P.T.ERRDB(ERRDB);P.T.OVS.t=0;P.T.B.ovcard();await flush();P.T.snap();
      const titles=JSON.parse(fs.readFileSync(path.join(ROOT,'router/ui/ownvpn_data.js'),'utf8').match(/^var OV_CODES=(\{.*\});\s*$/m)[1]);
      for(const code of ['VPN-OWN-129','VPN-OWN-047','VPN-OWN-163','VPN-OWN-139','VPN-OWN-333']){
        const n=code.replace('VPN-OWN-','005-015-'),dec=lang==='ru'?titles[code][2]:titles[code][3];
        const s=strip(P.T.codeFull(code));
        assert.strictEqual(s,code+' ('+n+') — '+dec,lang+' E-21 '+code+': code + numeric code + the database decoding');
      }
      P.T.HV.ovlogAll=true;const log=P.T.B.ovlog();
      assert(/VPN-OWN-163 \(005-015-163\) — /.test(strip(log)),lang+' E-21: the journal line carries the numeric code: '+strip(log).slice(0,300));
      assert(!/VPN-OWN-\d{3} \((switch|service|state)\)/.test(strip(log)),lang+' E-21: never a group name in place of the numeric code');
    }
  }
  // ---------- W-14: the lanes Auto of vpnadd<N>.js ----------
  {
    const menu=JSON.parse(fs.readFileSync(path.join(ROOT,'router/files/usr/share/luci/menu.d/luci-app-homensai-vpn.json'),'utf8'));
    const number=menu['admin/services/homensai-vpn'].action.path.split('/').pop().replace('dashboard','');
    const src=fs.readFileSync(path.join(ROOT,'router/files/www/luci-static/resources/homensai-vpn/vpnadd'+number+'.js'),'utf8');
    const calls=[],modals=[];
    const el=()=>({value:'',innerHTML:'',listeners:{},addEventListener(n,f){this.listeners[n]=f;}});
    const ctx={t:(ru,en)=>ru,esc:s=>String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c])),codeOk:c=>/^[A-Z][A-Z0-9_-]{0,95}$/.test(c||''),
      rpcCall:(m,p)=>(...a)=>{calls.push([m,a]);return Promise.resolve({done:true,platform:'plain-openwrt',enabled:true,auto:false,lanes:[],records:[],servers:[]});},
      toast(){},reload(){},autoRetired:()=>true,autoRetiredHTML:()=>'<p data-auto-retired="VPN-INST-187">VPN-INST-187 (005-003-187) — Auto отключён в этой версии</p>'};
    ctx.modal=o=>{const f={};const box={o,f,listeners:{},addEventListener(n,fn){this.listeners[n]=fn;},querySelector:s=>{const m=/data-vad="([a-z]+)"/.exec(s)||/(data-vln-[a-z]+)/.exec(s);return m?(f[m[1]]||(f[m[1]]=el())):null;}};modals.push(box);return box;};
    const sb={baseclass:{extend:o=>o},window:{},FileReader:class{}};vm.createContext(sb);
    const api=vm.runInContext('(function(){'+src.replace(/^'use strict';\n'require baseclass';\n/m,'')+'})()',sb).create(ctx);
    const panel=api.open({ch:[{id:'wireguard:hw1',protocol:'wireguard',name:'NL',interface:'hw1'}],st:[]});
    panel.listeners.click({target:{closest:s=>/data-vln-open/.test(s)?{getAttribute:()=>'',disabled:false}:null}});
    await flush();await flush();
    const w=modals[1],html=w.f.lanes.innerHTML;
    assert(/data-vln="start" disabled data-auto-retired-btn/.test(html)&&html.includes('VPN-INST-187 (005-003-187)'),'W-14: «Старт» kept, disabled, with the stub code: '+html);
    const before=calls.length;
    w.listeners.click({target:{closest:s=>/data-vln\]/.test(s)?{getAttribute:a=>a==='data-vln'?'start':null,disabled:false}:null}});await flush();
    assert.strictEqual(calls.length,before,'W-14: nothing is sent');
    assert(w.f.result.innerHTML.includes('VPN-INST-187'),'W-14: the press says why');
  }
  // ---------- U-01: a click on any VPN-OWN code opens its card (the help module carries OV_CODES) ----------
  {
    const {page}=require('./help_page_harness');
    const titles=JSON.parse(fs.readFileSync(path.join(ROOT,'router/ui/ownvpn_data.js'),'utf8').match(/^var OV_CODES=(\{.*\});\s*$/m)[1]);
    for(const code of ['VPN-OWN-328','VPN-OWN-015','VPN-OWN-170','AUTO-RETIRED']){
      const p=await page({hash:'#help/code/'+code});await flush();
      const h=strip(p.q('#hp-main')?p.q('#hp-main').innerHTML:p.root.innerHTML);
      assert(!/не найден|not found/.test(h),'U-01 '+code+': the card opens, never «не найден»: '+h.slice(0,200));
      const want=code==='AUTO-RETIRED'?'Auto отключён в этой версии':titles[code][2];
      assert(h.includes(want),'U-01 '+code+': the card carries the decoding «'+want+'»');
    }
  }
  // ---------- U-02: the raw tail of a module event in plain words, the raw line folded for developers ----------
  {
    const P=load({lang:'ru',answers:{ownvpn_status:()=>({mode:'on',settings:{},events:[[1,'VPN-OWN-150','setting=set:fails_needed value=4 applies=now'],[2,'VPN-OWN-203','kind=protocol-change channel=c1 from=t1 to=t2 tried=0 bridge=0 wan=0']],channels:[],tunnels:[]})}});
    P.T.ERRDB(ERRDB);P.T.OVS.t=0;P.T.B.ovcard();await flush();P.T.snap();P.T.HV.ovlogAll=true;
    const log=P.T.B.ovlog();
    assert(/<details class="evdev small"><summary>★ для разработчиков<\/summary><span class="mono tiny mute" data-ev-raw>setting=set:fails_needed value=4 applies=now/.test(log),'U-02: the raw line is folded, not lost');
    assert(strip(log).includes('настройка fails_needed = 4, действует сразу'),'U-02: the setting said in words');
    assert(strip(log).includes('основной VPN')&&strip(log).includes('с WireGuard · туннель t1 → на WireGuard · туннель t2'),'U-02: the transition said in words (a13-122: both ends with protocol and tunnel; a13-149: c1 = the main VPN)');
    const ev=P.T.B['sh.events']();
    assert(/data-ev-raw>kind=protocol-change/.test(ev)&&!/<br><span class="small mute">kind=/.test(ev),'U-02: «События и причины» folds the raw tail too: '+ev.slice(0,400));
  }
  // ---------- U-04: the fields follow the dark theme ----------
  {
    const css=fs.readFileSync(path.join(ROOT,'router/files/www/luci-static/resources/view/homensai-vpn/'+require('./approved_page').app.ui_stylesheet),'utf8');
    assert(/\.hvx input\[type=number\][^{]*\.hvx select[^{]*\{background:var\(--card2\);color:var\(--ink\)\}/.test(css),'U-04: inputs and lists take the theme colours');
  }
  // ---------- META-CRITIC-96: W-05 the «Свой VPN» branch of «У меня пропал интернет», U-08 the advisor hidden, W-11 the quiz ----------
  {
    const help=fs.readFileSync(path.join(ROOT,'router/help_panel.inc.js'),'utf8');
    const i=help.indexOf('"id": "no-internet"'),topic=help.slice(i,help.indexOf('"id": "ssh"'));
    for(const w of ['VPN-OWN-055 (005-015-055)','VPN-OWN-194 (005-015-194)','Вернуть управление GL','Снять блокировку','homensai-vpn-emergency «Своим VPN» не управляет',
      'Give control back to GL','Remove the block','homensai-vpn-emergency does not manage «Own VPN»'])assert(topic.includes(w),'W-05: the topic says '+w);
    const ovm=fs.readFileSync(path.join(ROOT,'router/files/usr/lib/homensai-ov/lua/ov_main.lua'),'utf8');
    for(const cmd of ['restore','hold-release']){
      assert(topic.includes('lua /usr/lib/homensai-ov/lua/ov_main.lua --conf /etc/homensai-ov --ram /var/run/homensai-ov '+cmd),'W-05: the SSH command '+cmd);
      assert(ovm.includes("['"+cmd+"']=function(self")||ovm.includes(' '+cmd+'=function(self'),'W-05: ov_main.lua has the command '+cmd);
    }
    const doc=fs.readFileSync(path.join(ROOT,'docs/BUILTIN-HELP.ru.md'),'utf8');
    assert(doc.includes('homensai-vpn-emergency «Своим VPN» не управляет'),'W-05: docs/BUILTIN-HELP.ru.md regenerated');
    for(const lang of ['ru','en']){
      const P=load({lang,autoRetired:true});P.T.ERRDB(ERRDB);P.T.snap();
      const c=P.T.advCardHTML();
      assert(c.includes('data-adv-retired')&&c.includes('data-auto-retired="VPN-INST-187"')&&!/data-act="adv(rec|apply|rebind|mode|win)"/.test(c),lang+' U-08: the advisor shows the stub, no «Совет» / «Применить»');
    }
    const learn=fs.readFileSync(path.join(ROOT,'router/learn_panel.inc.js'),'utf8');
    const quiz=learn.slice(learn.indexOf('var LEARN_QUIZ='));
    assert(!/затем включить Auto|then turn on Auto/.test(quiz)&&quiz.includes('затем включить «Свой VPN» переключателем режима'),'W-11: the quiz order is the «Свой VPN» path');
  }
  console.log('test_a1297_review_ui OK');
})().catch(e=>{console.error(e);process.exit(1);});
