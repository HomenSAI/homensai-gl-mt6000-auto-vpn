// a12-112 stats (owner 02.12 14:04: «статистика работы за сутки: на каком канале, на каком провайдере, сколько времени, сколько перерывов»):
// the page «Статистика» (ui/stats24.js + ui/stats24.css) on the SHIPPED page with the own-VPN fixture of the preview:
//   - the menu item after «Панель состояния», the route #stats, the page with its binding
//   - the histogram: 24 hourly columns of the router clock, stacked seconds per carrier (green family class per WireGuard / OpenVPN / bridge /
//     reserve), red = without internet, a tooltip per segment; the empty part = not observed
//   - the totals: time per provider / protocol / bridge / reserve with the share, internet total, without internet, breaks, the longest, the
//     ongoing loss, not observed; the switches per kind (status.transitions) with VPN-OWN-203 decoded
//   - no timeline = «нет данных» (never an invented value); the Lua twin's {} for an empty list; RU / EN (no Cyrillic in EN); escaping;
//     the CSS: theme tokens (no fixed colour), the chart scales (no sideways scroll)
'use strict';
const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert');
const {load,ROOT,CSS}=require('./approved_page');
const strip=h=>String(h).replace(/<[^>]*>/g,' ').replace(/&nbsp;|&#39;|&quot;|&amp;/g,' ').replace(/\s+/g,' ').trim();
function fixture(sc){
  const c={location:{search:'?sc='+sc},localStorage:{getItem:()=>null,setItem(){}},document:{querySelectorAll:()=>[]},setTimeout(){},Date,Math,Object,Array,URLSearchParams,JSON};
  c.window=c;vm.createContext(c);vm.runInContext(fs.readFileSync(path.join(ROOT,'qa/ui-preview/fixture-own.js'),'utf8'),c);
  return JSON.parse(JSON.stringify(c.fixtureOwn()));
}
const F=fixture('own');
const NOW=Math.floor(Date.now()/1000/300);  // the bucket index of «now»
const K1='NordVPN|wg|0|0',K2='NordVPN|ovpn|1|0',K3='Proton|wg|0|1';
function timeline(){
  const b=[];
  for(let i=NOW-287;i<=NOW;i++){
    const age=NOW-i;
    if(age>200)continue;  // the first ~7 h: not observed (the module was off)
    if(age===100)b.push([i,120,1,120,{[K1]:180}]);        // a 2-minute loss
    else if(age===50||age===51)b.push([i,0,0,0,{[K2]:300}]);  // the bridge on OpenVPN
    else if(age<20)b.push([i,0,0,0,{[K3]:300}]);           // on the reserve provider now
    else b.push([i,0,0,0,{[K1]:300}]);
  }
  b.push([NOW-400,0,0,0,{[K1]:300}]);  // older than 24 h: never counted
  return {v:1,bucket:300,now:NOW,b,dn:null};
}
function page(lang,ms){const P=load({lang});const s=JSON.parse(JSON.stringify(F));if(ms)ms(s);P.T.ovTake(s);P.T.HV.page='stats';P.T.snap();return P;}

(async()=>{
  const shell=fs.readFileSync(path.join(ROOT,'router/ui/shell.js'),'utf8'),views=fs.readFileSync(path.join(ROOT,'router/ui/views.js'),'utf8');
  assert(shell.includes("['panel','Панель состояния','Status panel'],['stats','Статистика','Statistics'],")&&shell.includes('stats:pageStats'),'the menu item and the page');
  assert(views.includes("'panel','stats','servers'")&&views.includes("['servers','log','panel','stats']"),'the route #stats');
  const shipped=fs.readFileSync(path.join(ROOT,'router/files/www/luci-static/resources/view/homensai-vpn/'+path.basename(require('./approved_page').PAGE)),'utf8');
  assert(shipped.includes("B['sh.stats24']=stats24HTML"),'the shipped page carries ui/stats24.js (regenerated)');
  for(const lang of ['ru','en']){
    const ru=lang==='ru',W=(a,b)=>ru?a:b;
    // ---------- the menu ----------
    const P=page(lang,s=>{s.timeline=timeline();s.transitions={kinds:[{kind:'server-change',n:3,avg_ds:40,max_ds:90},{kind:'bridge-start',n:1,avg_ds:12,max_ds:12},{kind:'recovered',n:0}],day:{n:4}};});
    const hdr=P.T.shellHeader();
    const items=(hdr.match(/data-act="(?:page|helpall)" data-p="(\w+)"/g)||[]).map(x=>x.replace(/.*data-p="(\w+)"/,'$1'));
    assert.deepStrictEqual(items,['home','panel','stats','servers','settings','log','help'],lang+' the menu: «Статистика» after the panel');
    assert(new RegExp('data-p="stats" aria-current="page">'+W('Статистика','Statistics')+'<').test(hdr),lang+' the item is current on its page');
    // ---------- the histogram ----------
    const h=P.T.B['sh.stats24']();
    const svg=(h.match(/<svg class="s24svg"[\s\S]*?<\/svg>/)||[''])[0];
    assert(svg,lang+' the chart');
    assert.strictEqual((svg.match(/<text class="s24t"/g)||[]).length,8,lang+' an hour label every 3 hours');
    for(const c of ['w','b','r','d'])assert(svg.includes('class="s24'+c+'"'),lang+' segment class '+c);
    assert(!svg.includes('class="s24o"'),lang+' no plain OpenVPN time in this day (the OpenVPN key is the bridge)');
    assert((svg.match(/<rect /g)||[]).length>=17,lang+' one segment per observed hour at least');
    assert(new RegExp(W('без интернета · перерывов 1: 2 мин','without internet · breaks 1: 2 min')).test(svg),lang+' the tooltip of the red segment');
    assert(svg.includes('NordVPN · WireGuard: 1'+W(' ч',' h')),lang+' the tooltip of a full green hour');
    // ---------- the legend and the totals ----------
    const leg=strip((h.match(/<ul class="s24leg">[\s\S]*?<\/ul>/)||[''])[0]);
    assert.strictEqual(leg,'NordVPN · WireGuard NordVPN · OpenVPN · '+W('мост','bridge')+' Proton · WireGuard · '+W('резервный провайдер','reserve provider')+' '+W('без интернета','without internet'),lang+' legend: working first by class, red last');
    const row=k=>strip((h.match(new RegExp('<tr data-s24-row="'+k.replace(/[|]/g,'\\|')+'">[\\s\\S]*?</tr>'))||[''])[0]);
    const pc=x=>ru?x.replace('.',','):x;
    assert.strictEqual(row(K1),'NordVPN · WireGuard 14'+W(' ч',' h')+' 53'+W(' мин',' min')+' · '+pc('88.9')+' %',lang+' K1 total');
    assert.strictEqual(row(K2),'NordVPN · OpenVPN · '+W('мост','bridge')+' 10'+W(' мин',' min')+' · 1 %',lang+' K2 total');
    assert.strictEqual(row(K3),'Proton · WireGuard · '+W('резервный провайдер','reserve provider')+' 1'+W(' ч',' h')+' 40'+W(' мин',' min')+' · 10 %',lang+' K3 total');
    assert.strictEqual(row('up'),W('Интернет через VPN, всего','Internet through VPN, total')+' 16'+W(' ч',' h')+' 43'+W(' мин',' min')+' · '+pc('99.8')+' %',lang+' internet total');
    assert.strictEqual(row('down'),W('Без интернета, всего','Without internet, total')+' 2'+W(' мин',' min')+' · '+pc('0.2')+' %',lang+' without internet');
    assert.strictEqual(row('breaks'),W('Перерывов связи','Connection breaks')+' 1',lang+' breaks');
    assert.strictEqual(row('longest'),W('Самый долгий перерыв','Longest break')+' 2'+W(' мин',' min'),lang+' the longest');
    assert.strictEqual(row('unobserved'),W('Не наблюдалось','Not observed')+' 7'+W(' ч',' h')+' 15'+W(' мин',' min'),lang+' not observed (older than 24 h never counted)');
    assert(!h.includes('data-s24-row="now"'),lang+' no ongoing loss');
    // ---------- the switches ----------
    const sw=strip((h.match(/<table class="shtab shcards" data-s24-sw>[\s\S]*?<\/table>/)||[''])[0]);
    assert(sw.includes(W('Смена сервера 3','Server change 3'))&&sw.includes(W('Уход на мост 1','To the bridge 1'))&&!sw.includes(W('Тот же сервер','The same server')),lang+' switches per kind, zero counts left out');
    assert(h.includes('VPN-OWN-203')&&strip(h).includes(W('Всего за 24 часа: 4','In 24 hours: 4')),lang+' the 24 h count and the code');
    if(!ru)assert(!/[А-Яа-яЁё]/.test(strip(h)),'EN: no Cyrillic: '+strip(h).match(/.{0,40}[А-Яа-яЁё].{0,40}/));
    // ---------- the ongoing loss, escaping, the Lua twin's {} ----------
    const P2=page(lang,s=>{const tl=timeline();tl.dn=75;tl.b=tl.b.filter(r=>r[0]!==NOW);tl.b.push([NOW,30,1,75,{'<x>|wg|0|0':5}]);s.timeline=tl;s.transitions={};});
    const h2=P2.T.B['sh.stats24']();
    assert(strip(h2).includes(W('Сейчас нет интернета уже 1 мин','No internet now for 1 min')),lang+' the ongoing loss');
    assert(!h2.includes('<x>')&&h2.includes('&lt;x&gt;'),lang+' every value escaped');
    assert(h2.includes('data-s24-sw="none"'),lang+' no switches: said so');
  // a13-124 (owner 05.12): «Сбросить» next to «Переключения» - the same action as the transitions section (RPC trans_reset after a confirmation)
  assert(h.includes('data-s24-reset')&&/data-act="transreset"[^>]*data-s24-reset/.test(h),lang+' the switches have «Reset»');
  assert(h2.includes('data-s24-reset'),lang+' «Reset» is there with no switches too');
    const P3=page(lang,s=>{s.timeline={v:1,bucket:300,now:NOW,b:{}};});
    const h3=strip(P3.T.B['sh.stats24']());
    assert(h3.includes(W('Не наблюдалось 24 ч','Not observed 24 h'))&&h3.includes(W('Перерывов связи 0','Connection breaks 0')),lang+' an empty Lua list {}: nothing observed, never an invented value');
    for(const tl of [undefined,null,{},{now:'x'},[]]){
      const P4=page(lang,s=>{if(tl===undefined)delete s.timeline;else s.timeline=tl;});
      const h4=P4.T.B['sh.stats24']();
      assert(h4.includes('data-s24="none"')&&!h4.includes('<svg'),lang+' no timeline -> «нет данных» '+JSON.stringify(tl));
    }
  }
  // ---------- the CSS: in the shipped stylesheet, theme tokens only, the chart scales ----------
  const css=fs.readFileSync(CSS,'utf8'),own=fs.readFileSync(path.join(ROOT,'router/ui/stats24.css'),'utf8');
  assert(css.includes('.hvx .s24svg{display:block;width:100%;height:auto'),'the shipped stylesheet carries stats24.css');
  assert(!/#[0-9a-fA-F]{3,6}\b|rgb\(/.test(own.replace(/\/\*[\s\S]*?\*\//g,'')),'colours are theme tokens only (light and dark from core.css)');
  assert(/\.s24d\{fill:var\(--bad\)/.test(own)&&/\.s24w\{fill:var\(--ok\)/.test(own),'outage red, working green');
  console.log('test_a12112_stats_ui OK');
})().catch(e=>{console.error(e);process.exit(1);});
