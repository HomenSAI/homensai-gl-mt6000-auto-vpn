// a12-18 parts B/C/D (owner 12.11.2026): the wizard «Архитектура полос», the page «Многополосный режим» and the invitation, all in
// the optional module lanes<N>.js (router/ui/lanewiz.js), and the printable report with «Загрузка по секундам» in restore<N>.js
// (router/ui/report.js). The main page carries only the hooks (LNM object, invitation slot, statistics button, report stub).
'use strict';
const fs=require('fs'),vm=require('vm'),assert=require('assert'),path=require('path');
const {load:loadPage,ROOT,app}=require('./approved_page');
const number=app.ui_module.replace('dashboard','');
const main=fs.readFileSync(path.join(ROOT,'router/files/www/luci-static/resources/view/homensai-vpn/'+app.ui_module+'.js'),'utf8');
const lanesSrc=fs.readFileSync(path.join(ROOT,'router/files/www/luci-static/resources/homensai-vpn/lanes'+number+'.js'),'utf8');
const restoreSrc=fs.readFileSync(path.join(ROOT,'router/files/www/luci-static/resources/homensai-vpn/restore'+number+'.js'),'utf8');
const lanesCases=JSON.parse(fs.readFileSync(path.join(ROOT,'router/tests/lanes_cases.json'),'utf8'));
const statsCases=JSON.parse(fs.readFileSync(path.join(ROOT,'router/tests/lane_stats_cases.json'),'utf8'));
const esc=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const flush=()=>new Promise(r=>setTimeout(r,20));

// ---------- the hooks of the main page ----------
assert(main.includes("LNM={n:'homensai-vpn.lanes"+number+"'")&&main.includes('lazyOpen(LNM,'),'one module object for the action and the invitation');
assert(main.includes('<div data-lwi></div>')&&main.includes('m.invite(HV,n)'),'invitation slot filled by the module');
assert(main.includes('data-act="lanes" data-v="s"'),'statistics button «Многополосный режим»');
assert(!main.includes('function lwCreate(')&&!main.includes('incidentHTML'),'wizard and report HTML live in the optional modules');
assert(Buffer.byteLength(main)<=2000000,/* owner 18.11.2026: size bans lifted - only a runaway ceiling */ 'main page bound: '+Buffer.byteLength(main));
console.log('PASS: main page hooks only ('+Buffer.byteLength(main)+' B)');

function module(src,lang,ctx,extra){
  const sandbox=Object.assign({baseclass:{extend:o=>o},Date,Number,Math,Array,String,JSON,Object,Promise,setInterval:()=>1,clearInterval(){},URL,Blob:function(p){this.p=p;}},extra||{});
  vm.createContext(sandbox);
  const f=vm.runInContext('(function(){'+src.replace(/^\/\/.*\n'use strict';\n'require baseclass';\n/m,'')+'})()',sandbox);
  return f.create(Object.assign({t:(ru,en)=>lang==='ru'?ru:en,esc,autoStatus:()=>ctx.rpcCall('status')()},ctx));  // a12-82: the status through the page's information module
}
function fakeHost(){
  const dia={innerHTML:'',isConnected:true,querySelector:s=>s==='[data-lw-m]'?{set outerHTML(v){dia.innerHTML=v;}}:null};
  const msg={innerHTML:''};
  const host={innerHTML:'',h:{},addEventListener(t,f){this.h[t]=f;},querySelector:s=>s==='[data-lw-dia]'?dia:s==='[data-lw-msg]'?msg:null,dia,msg};
  return host;
}
function target(attrs){return {getAttribute:k=>k in attrs?attrs[k]:null,closest:sel=>{const m=/^\[([a-z-]+)\]$/.exec(sel);return m&&m[1] in attrs?{getAttribute:k=>attrs[k]}:null;},value:attrs.value,checked:attrs.checked};}

const multi=lanesCases.view.find(c=>c.name.startsWith('multi lanes')).expect;
const view=JSON.parse(JSON.stringify(multi));
const ids=view.lanes.map(l=>l.lane_id);
view.audit=[{lane:ids[0],purpose:'',code:'LANE-COUNTRY-ONE-PROTOCOL',severity:'red',country:'UA',protocol:'openvpn',detail_ru:'Серверы Украины есть только на WireGuard: при отказе WireGuard выход уйдёт в другую страну.',detail_en:'Ukraine servers exist only on WireGuard.',fix_ru:'В панели GL добавьте серверы Украины на OpenVPN, лучше несколько, затем «Проверить снова».',fix_en:'Add Ukraine servers on OpenVPN.'},
  {lane:ids[0],purpose:'',code:'LANE-NO-SPARE-SERVER',severity:'yellow',country:'UA',protocol:'wireguard',detail_ru:'<b>один</b>',detail_en:'<b>one</b>',fix_ru:'ещё',fix_en:'more'}];
view.invite={lanes:ids.length,signature:'1,2,3'};
const inv={settings:{lanes_character:ids[0]+':stable',lanes_config:[{lane_id:ids[0],purpose:'Банк',free_route:0,check_url:'',priority:1}]}};

(async()=>{
  for(const lang of ['ru','en']){
    const calls=[],modals=[],toasts=[],host=fakeHost();
    const rpc=(m,p)=>(...args)=>{calls.push({m,p,args});return Promise.resolve(m==='setup_lanes'||m==='setup_batch'?{saved:true}:m==='status'?{lanes:view}:{});};
    const api=module(lanesSrc,lang,{rpcCall:rpc,toast:x=>toasts.push(x),modal:o=>{modals.push(o);return {querySelector:s=>s==='[data-lw-host]'?host:null};}});
    // ---------- the wizard ----------
    const a={st:{lanes:view},inv,lv:'w'};api.open(a);
    assert.strictEqual(a.lv,'','the button value is used once');
    const W=api.lw.state;assert.strictEqual(W.k,1);assert.strictEqual(modals[0].title,lang==='ru'?'Архитектура полос':'Lane architecture');
    for(let k=1;k<=5;k++){
      assert(host.innerHTML.includes('lw-steps')&&host.innerHTML.includes('lw-cur'),'step '+k+' header');
      const svg=host.dia.innerHTML;
      assert(/<svg[^>]+role="img"/.test(svg)&&/data-lw-play/.test(svg)&&/data-lw-stop/.test(svg)&&/class="lw-sp"/.test(svg),'step '+k+': metro diagram with ▶/■ and the stepper');
      assert(/<g class="lw-st" role="button" tabindex="0" data-lw-st="0"/.test(svg),'step '+k+': numbered clickable stations');
      if(k===3){
        assert(host.innerHTML.includes('lw-f lw-red')&&host.innerHTML.includes('data-code="LANE-COUNTRY-ONE-PROTOCOL"'),'step 3: red finding with the code link');
        assert(host.innerHTML.includes('lw-f lw-yel')&&host.innerHTML.includes('&lt;b&gt;'),'step 3: yellow finding, texts escaped');
        assert(/stroke-dasharray="8 6"/.test(svg)&&svg.includes(lang==='ru'?'здесь нет UA':'UA is missing here'),'step 3: the missing branch dashed red');
        assert(host.innerHTML.includes('data-lw-recheck'),'step 3: Check again');
        host.h.click({target:target({'data-lw-recheck':''})});await flush();
        assert(calls.some(c=>c.m==='status'),'Check again re-reads the router');
      }
      if(k===4){
        assert(/name="lw-fr-[0-9]+"[^>]*value="1"[^>]* disabled/.test(host.innerHTML),'step 4: a Stable lane has free route closed');
        host.h.change({type:'change',target:target({'data-lw-f':'confirm','data-lw-id':String(ids[0]),checked:true})});
        assert(!/name="lw-fr-[0-9]+"[^>]*value="1"[^>]* disabled/.test(host.innerHTML.split('lw-lane')[1]),'after the confirmation it opens');
        host.h.change({type:'change',target:target({'data-lw-f':'free_route','data-lw-id':String(ids[0]),value:'1'})});
        host.h.input({type:'input',target:target({'data-lw-f':'check_url','data-lw-id':String(ids[0]),value:'https://bank.example'})});
        assert(host.dia.innerHTML.includes(lang==='ru'?'Любая страна: выход сменился DE → NL':'Any country: the exit changed DE → NL'),'step 4 diagram follows the level');
      }
      // a click on a stepper chip = that step and pause
      host.h.click({target:target({'data-lw-st':'1','data-lw-dia':''})});
      assert(/<li tabindex="0" data-lw-st="1" class="lw-on/.test(host.dia.innerHTML)&&/data-lw-stop[^>]*aria-pressed="true"/.test(host.dia.innerHTML),'step '+k+': chip click jumps and pauses');
      if(k<5)host.h.click({target:target({'data-lw-go':'1'})});
    }
    assert.strictEqual(W.k,5);
    host.h.change({type:'change',target:target({'data-lw-f':'priority','data-lw-id':String(ids[1]),value:'0'})});
    assert(host.dia.innerHTML.includes(lang==='ru'?'Упали все полосы = это интернет':'All lanes down = it is the internet'),'step 5: dispatcher diagram');
    host.h.click({target:target({'data-lw-save':''})});await flush();await flush();
    // O8 (settings audit 16.11.2026): every lane in ONE call (setup_batch): all lanes or none
    assert.strictEqual(calls.filter(c=>c.m==='setup_lanes').length,0,'no call per lane');
    const batch=calls.filter(c=>c.m==='setup_batch');assert.strictEqual(batch.length,1,'one setup_batch');
    const parts=batch[0].args[0];assert.strictEqual(parts.length,ids.length,'one part per lane');
    assert(parts.every(x=>x.method==='setup_lanes'));
    assert.strictEqual(JSON.stringify(parts[0].args),JSON.stringify({lane_id:ids[0],purpose:'Банк',character:'stable',free_route:1,check_url:'https://bank.example',priority:1,confirm_stable:true}),'the Stable lane: free route 1 with the confirmation');
    assert.strictEqual(parts[1].args.priority,0,'priority chosen');
    assert(toasts.length===1,'saved toast');
    // ---------- the invitation ----------
    const node={innerHTML:'',a:{},getAttribute(k){return this.a[k]||null;},setAttribute(k,v){this.a[k]=v;},addEventListener(){}};
    api.invite({st:{lanes:view}},node);
    assert(node.innerHTML.includes('data-act="lanes" data-v="w"')&&node.innerHTML.includes('data-lw-later'),'invitation: open the wizard / later');
    api.invite({st:{lanes:Object.assign({},view,{invite:null})}},node);assert.strictEqual(node.innerHTML,'','no material for several lanes: nothing');
    // ---------- «Многополосный режим» ----------
    const sc=statsCases.stats.reduce((b,x)=>((x.expect||{}).summary||[]).length>((b.expect||{}).summary||[]).length?x:b);
    const r=Object.assign({},sc.expect,{audit:view.audit});
    const h=api.lw.statsHTML({st:{lanes:Object.assign({},sc.view,{audit:view.audit})},inv},r);
    if(r.summary&&r.summary.length){
      assert(h.includes('<table class="tbl lw-tbl">')&&h.includes(lang==='ru'?'Текущий выход':'Current exit'),'summary table');
      assert((h.match(/<section class="lw-lane">/g)||[]).length===r.summary.length,'one card per lane');
    }
    const empty=api.lw.statsHTML({st:{}},{summary:[]});assert(empty.includes(lang==='ru'?'Данных о полосах ещё нет.':'No lane data yet.'));
    api.open({st:{lanes:view},inv,lv:'s'});await flush();
    assert(calls.some(c=>c.m==='lane_stats'),'the statistics page asks lane_stats');
  }
  console.log('PASS: wizard (5 steps, metro diagram each, findings red/yellow + dashed branch, Check again, Stable confirmation, all lanes in one setup_batch), invitation, statistics (RU/EN)');

  // ---------- the printable report: restore<N>.js, with «Загрузка по секундам» ----------
  for(const lang of ['ru','en']){
    let saved=null;const toasts=[];
    const doc={createElement:()=>({click(){}})};
    const api=module(restoreSrc,lang,{rpcCall:m=>()=>Promise.resolve(m==='boot_timeline'?{lines:{ru:['+070 с  Auto   клиенты <x>'],en:['+070 s  Auto   clients <x>']}}:{}),toast:x=>toasts.push(x),modal:()=>({})},
      {document:doc,URL:{createObjectURL:b=>{saved={blob:b};return 'blob:x';},revokeObjectURL(){}},setTimeout:()=>0});
    await api.report([{id:'1',source:'a',target:'b',outcome:'COMMITTED',codes:['X'],phases:[{state:'COMMITTED',time:1}]}]);
    assert(toasts.length===1,'report saved toast');
    const html=saved&&saved.blob&&saved.blob.p&&saved.blob.p[0];
    assert(html&&html.includes('Content-Security-Policy'),'incidentHTML (one source: incident_panel.inc.js) inside the module');
    assert(html.includes(lang==='ru'?'Загрузка по секундам':'Boot by seconds')&&html.includes(lang==='ru'?'клиенты &lt;x&gt;':'clients &lt;x&gt;'),'boot timeline section, page language, escaped');
    const empty=module(restoreSrc,lang,{rpcCall:()=>()=>Promise.reject(new Error('x')),toast:x=>toasts.push(x),modal:()=>({})},{document:doc});
    await empty.report([]);assert(toasts.length===2&&/нет|No switches/.test(toasts[1]),'nothing to report');
  }
  console.log('PASS: printable report from the optional module, with the boot timeline section, escaped; nothing to report says so');
})().catch(e=>{console.error(e);process.exitCode=1;});
