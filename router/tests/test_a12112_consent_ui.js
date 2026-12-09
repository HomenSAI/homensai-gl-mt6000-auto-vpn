// HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
// a12-112 (owner 02.12 13:30 / 13:31, seen on MT3000 and MT6000): the «Свой VPN» consent window.
//   - the box «Разрешить «Свой VPN»» is drawn by the page (visible square, border, check mark, focus ring) in light and dark;
//   - the whole path is open at once in ONE framed card «Шаг: включение «Своего VPN»» with the numbered steps 1-2-3: the box, the warning
//     with «Я прочитал и подтверждаю», «Включить «Свой VPN»»; a step not reachable yet shows its button disabled with a hint, sends nothing;
//   - the two actions are large GREEN buttons (own contrast tokens), «Отмена» / «Закрыть» stay neutral; RU and EN;
//   - nothing is ticked or confirmed for the owner (the box starts unticked, only the press of step 2 confirms, only step 3 enables).
'use strict';
const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert');
const ROOT=path.join(__dirname,'..','..');
const UI=f=>fs.readFileSync(path.join(ROOT,'router/ui',f),'utf8');
const esc=v=>String(v).replace(/[&<>"']/g,x=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[x]));
const box={};vm.createContext(box);
vm.runInContext(UI('ownvpn_data.js')+'\n'+UI('ownvpn.js')+'\nthis.OV_WARNING=OV_WARNING;this.ovCreate=ovCreate;',box);
const V=box.OV_WARNING.version;
const FC0={setting:false,consent:0,warning_version:V,allowed:false,code:'VPN-OWN-129'};
const FC1={setting:true,consent:V,warning_version:V,allowed:true,code:null};
const flush=()=>new Promise(r=>setImmediate(r));

for(const lang of ['ru','en']){
  const t=(ru,en)=>lang==='ru'?ru:en;
  for(const auto of [false,true]){
    const ov=box.ovCreate({t,esc,autoRunning:()=>auto});
    const enLabel=auto?t('Остановить Auto и включить «Свой VPN»…','Stop Auto and enable «Own VPN»…'):t('Включить «Свой VPN»','Enable «Own VPN»');
    // 1. opened, nothing ticked: the card with all three steps, the warning visible, both green buttons visible but disabled
    let h=ov.html({full_control:FC0,mode:'off'});
    assert(/<section class="ov-steps" data-ov-steps="1"/.test(h),lang+' the framed card, step 1 current');
    assert(h.includes(t('Шаг: включение «Своего VPN»','Step: enabling «Own VPN»')),lang+' the heading of the card');
    for(const n of [1,2,3])assert(h.includes('data-ov-step="'+n+'"'),lang+' step '+n+' shown at once');
    assert(h.includes('data-ov="full_control">'),lang+' the box is NOT ticked for the owner');
    assert(h.includes(esc(t(box.OV_WARNING.ru,box.OV_WARNING.en))),lang+' the warning text is open at once');
    assert(/<button type="button" class="btn ov-go" disabled[^>]*data-ov-wait="confirm">/.test(h),lang+' confirm visible, disabled');
    assert(h.includes(t('Я прочитал и подтверждаю','I have read it and confirm')),lang+' the confirm label');
    assert(h.includes(t('Поставьте галочку выше','Tick the box above')),lang+' the hint under the disabled confirm');
    assert(/<button type="button" class="btn ov-go" disabled[^>]*data-ov-wait="enable">/.test(h)&&h.includes(enLabel),lang+' enable visible, disabled');
    assert(!h.includes('data-ov="confirm"')&&!h.includes('data-ov="enable"'),lang+' no ACTIVE confirm / enable before the tick');
    assert(h.includes(t('По умолчанию выключено.','Off by default.')),lang+' the default line kept');
    // 2. ticked in the view: confirm active (green), enable still disabled with its hint, the cancel stays neutral
    h=ov.html({full_control:FC0,mode:'off'},{ticked:true});
    assert(/data-ov-steps="2"/.test(h)&&h.includes('data-ov="full_control" checked'),lang+' step 2 current after the tick');
    assert(/<button type="button" class="btn ov-go" data-ov="confirm" data-ov-version="\d+">/.test(h),lang+' confirm active and green');
    assert(h.includes('<button type="button" class="btn sm" data-ov="cancel">'),lang+' the cancel stays neutral');
    assert(!h.includes('data-ov="enable"')&&/data-ov-wait="enable"/.test(h),lang+' enable still only after the confirmation');
    // 3. confirmed, mode off: step 3 current, the green enable button active, the refresh outside the card
    h=ov.html({full_control:FC1,mode:'off'});
    assert(/data-ov-steps="3"/.test(h)&&/<button type="button" class="btn ov-go" data-ov="enable">/.test(h),lang+' enable active and green');
    assert(h.includes('data-ov-allowed="1"')&&h.includes(t('Предупреждение подтверждено.','The warning is confirmed.')),lang+' the confirmation is said');
    assert(!h.includes('data-ov="confirm"')&&h.includes('data-ov="refresh"'),lang+' no second confirmation; refresh kept');
    // 4. a stale confirmation (older warning): the card again, box ticked (saved setting), confirm active + 130
    h=ov.html({full_control:{setting:true,consent:0,warning_version:V,allowed:false,code:'VPN-OWN-130'},mode:'off'});
    assert(/data-ov-steps="2"/.test(h)&&h.includes('data-ov="confirm"')&&h.includes('005-015-130'),lang+' stale consent asks again');
    // 5. the mode runs: no step card, the return button
    h=ov.html({full_control:FC1,mode:'on'});
    assert(!h.includes('ov-steps')&&h.includes('data-ov="restore"')&&!h.includes('data-ov="enable"'),lang+' mode on: no card, no enable');
  }
}

// 6. the window: a press on a disabled step sends nothing; the tick sends nothing; confirm sends only {confirm, version}
(async()=>{
  const t=(ru,en)=>ru,calls=[];let saved={full_control:FC0,mode:'off'},mb=null;
  const rpcCall=(m)=>(...a)=>{calls.push([m,a]);if(m==='ownvpn_status')return Promise.resolve(saved);
    if(a[0]==='confirm'){saved={full_control:FC1,mode:'off'};return Promise.resolve({done:true,code:'VPN-OWN-133',status:saved});}
    return Promise.resolve({done:false,code:'VPN-OWN-130',status:saved});};
  const fake=()=>{const b={html:'',querySelector:()=>s,addEventListener:()=>{}},s={set innerHTML(v){b.html=v;},get innerHTML(){return b.html;}};return b;};
  const ov=box.ovCreate({t,esc,rpcCall,ownStatus:()=>rpcCall('ownvpn_status')(),modal:()=>(mb=fake()),later:()=>{}});
  const m=ov.open(null,{fromToggle:true});await flush();
  assert(mb.html.includes('data-ov-from-toggle="1"')&&mb.html.includes('data-ov-step="3"'),'from the switch: the whole path open + the hint');
  const press=(k,checked,disabled)=>m.click({target:{closest:()=>({checked,disabled,getAttribute:()=>k})}});
  press('confirm',undefined,true);press('enable',undefined,true);await flush();
  assert.deepStrictEqual(calls.map(c=>c[0]),['ownvpn_status'],'a disabled step sends nothing');
  press('full_control',true);await flush();
  assert.strictEqual(calls.length,1,'the tick writes nothing');
  press('confirm');await flush();await flush();
  assert.deepStrictEqual(JSON.parse(JSON.stringify(calls[1])),['ownvpn',['confirm',V]],'only the confirm press confirms');
  assert(/<button type="button" class="btn ov-go" data-ov="enable">/.test(mb.html),'after the confirmation the green enable is active');
  assert.strictEqual(calls.length,2,'the confirmation enabled nothing');

  // 7. CSS (sources and the shipped stylesheet): visible box, green buttons with contrast tokens in light + dark, full width on a phone
  const shipped=fs.readFileSync(path.join(ROOT,'router/files/www/luci-static/resources/view/homensai-vpn',
    /STYLESHEET='([^']+)'/.exec(fs.readFileSync(path.join(ROOT,'router/build_sidebar_ui.py'),'utf8'))[1]),'utf8');
  for(const [name,css] of [['app.css',UI('app.css')],['shipped',shipped]]){
    assert(/label\.ov-switch\.ov-check>input\[type=checkbox\]\{[^}]*appearance:none[^}]*opacity:1!important[^}]*border:2px solid/.test(css),name+': the box is drawn visibly');
    assert(/ov-check>input\[type=checkbox\]:checked\{[^}]*background-image:url/.test(css),name+': the check mark');
    assert(/ov-check>input\[type=checkbox\]:focus-visible\{[^}]*outline:3px/.test(css),name+': the focus ring');
    assert(/\.hvx\{--ov-go:#157a3c;[^}]*--ov-go-ink:#fff/.test(css),name+': light green token (5.4:1)');
    assert(/prefers-color-scheme:dark\)\{\.hvx:not\(\[data-theme="light"\]\)\{--ov-go:#43c873/.test(css)&&/\.hvx\[data-theme="dark"\]\{--ov-go:#43c873/.test(css),name+': dark green token');
    assert(/\.modal \.mb button\.ov-go\{background:var\(--ov-go\)/.test(css),name+': green wins over the neutral modal button rule');
    assert(/\.ov-steps\{border:2px solid var\(--ov-go\)/.test(css),name+': the framed card');
    assert(/max-width:600px\)\{[^}]*button\.ov-go\{width:100%/.test(css),name+': full width on a narrow screen');
  }
  // the shipped module carries the same window
  const mod=fs.readdirSync(path.join(ROOT,'router/files/www/luci-static/resources/homensai-vpn')).filter(f=>/^ownvpn\d+\.js$/.test(f))
    .sort((a,b)=>parseInt(a.slice(6))-parseInt(b.slice(6))).pop();
  const src=fs.readFileSync(path.join(ROOT,'router/files/www/luci-static/resources/homensai-vpn',mod),'utf8');
  assert(src.includes('ov-steps')&&src.includes('data-ov-wait="confirm"'),mod+' is regenerated');
  console.log('PASS a12-112 «Свой VPN» consent: visible box, one framed card with steps 1-2-3 open at once, green actions, nothing for the owner');
})().catch(e=>{console.error(e);process.exit(1);});
