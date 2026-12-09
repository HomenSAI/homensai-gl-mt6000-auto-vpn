// alpha11 (owner decision 07.11.2026): real full-text Help search, offline in the browser. Scope: every Help topic in full
// (steps, commands, explanations, RU+EN), every error code (code, title, meaning, what to do), names of settings and buttons
// (a result jumps to the control), the shipped version-history index. Word forms, typos, wrong keyboard layout, synonyms,
// cross-language. Results ONLY on Enter, as a full page with highlighted snippets and links straight to the matching step.
// Each feature is tested with concrete queries on the shipped page + shipped help module (router/tests/mini_dom.js).
'use strict';
const fs=require('fs'),path=require('path'),assert=require('assert');
const {strip,ROOT}=require('./approved_page');
const {page,moduleSource,flush}=require('./help_page_harness');

(async()=>{
const ru=await page({}),en=await page({lang:'en'});en.T.setLocale('en');
await ru.click('[data-act="helpall"]');await flush();
async function search(p,q){
  if(!p.HV.help){await p.click('[data-act="helpall"]');await flush();}
  const input=p.q('#hp-q');input.value=q;const e=p.q('form[data-hp-search]').dispatch('submit');await flush();
  assert(e.defaultPrevented,'the form never reloads the page');
  return p.qa('.hp-results>li').map(li=>({html:li.innerHTML,text:strip(li.innerHTML),link:(li.querySelector('[data-r]')||li.querySelector('[data-j]')||{getAttribute:()=>null}),r:(li.querySelector('[data-r]')||{getAttribute:()=>null}).getAttribute('data-r'),j:(li.querySelector('[data-j]')||{getAttribute:()=>null}).getAttribute('data-j')}));
}
const top=(rows,n)=>rows.slice(0,n||3);
const has=(rows,pred,n)=>top(rows,n).some(pred);

// ---------- results only on Enter (no as-you-type list); "/" still focuses ----------
{
  const input=ru.q('#hp-q');input.value='резерв';input.dispatch('input');await flush();
  assert(!ru.q('[role="listbox"]')&&!ru.q('.hp-results'),'typing shows no dropdown and no results');
  assert(/^$/.test(ru.HV.help.r),'typing does not navigate');
  assert(!/addEventListener\('input'/.test(fs.readFileSync(path.join(ROOT,'router/ui/help_search.js'),'utf8')+fs.readFileSync(path.join(ROOT,'router/ui/help_page.js'),'utf8')),'no input listener in the help module');
  const rows=await search(ru,'резерв');assert(rows.length>0&&/^search\//.test(ru.HV.help.r),'Enter opens the results page');
  assert(ru.c.location.hash.indexOf('#help/search/')===0,'the results page has its own address');
}
console.log('PASS: results only on Enter (no as-you-type list); the results page has an address');

// ---------- full topics: steps, commands, link straight to the step; highlighted snippets ----------
{
  let rows=await search(ru,'opkg remove');
  assert(has(rows,x=>/^t\/remove\/\d+$/.test(x.r)),'a command inside a step: '+rows.slice(0,3).map(x=>x.r));
  assert(rows[0].html.includes('<mark>opkg</mark>')&&rows[0].html.includes('<mark>remove</mark>'),'highlighted words in the snippet');
  rows=await search(ru,'homensai-vpn-emergency stop-auto');
  assert(has(rows,x=>/^t\/no-internet\/\d+$/.test(x.r)),'the emergency command finds its step of "no internet"');
  const step=rows.find(x=>/^t\/no-internet\/\d+$/.test(x.r));
  await ru.click(step.link);assert(/^t\/no-internet\/\d+$/.test(ru.HV.help.r),'the link opens the matching step');
  rows=await search(ru,'BotFather');assert(has(rows,x=>/^t\/telegram\/\d+$/.test(x.r),1),'a word deep in the Telegram steps');
  rows=await search(ru,'02-install.sh');assert(has(rows,x=>/^t\/install-guide\/\d+$/.test(x.r)),'the install guide sections are searched');
  rows=await search(ru,'native_enabled');assert(has(rows,x=>x.r==='t/ai-prompt',6),'the AI prompt text is searched');
}
console.log('PASS: every step, command and explanation of every topic is searched; links go to the step; snippets are highlighted');

// ---------- error codes: code, title, meaning, what to do ----------
{
  for(const q of ['VPN-003','vpn003','vpn 003','Vpn-003']){const rows=await search(ru,q);assert.equal(rows[0].r,'code/VPN-003',q+' → the code first');}
  let rows=await search(ru,'менее двух из трёх HTTPS-проверок');assert(has(rows,x=>x.r==='code/VPN-003'),'words of the meaning find the code');
  rows=await search(en,'uplink proven down');assert(rows.length>0,'English words of codes and topics');
  assert(/HS_CONTROLS/.test(moduleSource)&&/ERROR_ROWS\.forEach\(function\(r\)\{if\(!r\|\|typeof r\[0\]!=='string'\)return;\s*docs\.push\(\{type:'code'/.test(moduleSource),'every catalogue row is a search document');
}
console.log('PASS: error codes by code (any spelling), title, meaning and action');

// ---------- word forms (light stemming) ----------
{
  for(const q of ['резервом','резерва','резервный']){const rows=await search(ru,q);assert(has(rows,x=>/^t\/reserve(\/|$)/.test(x.r)),q+' finds the reserve topic: '+rows.slice(0,3).map(x=>x.r||x.j));}
  let rows=await search(en,'switching');assert(rows.some(x=>/switch/i.test(x.text)),'switching ~ switch/switches');
  rows=await search(ru,'переключения');assert(rows.slice(0,6).some(x=>/переключ/i.test(x.text)),'переключения ~ переключение');
}
console.log('PASS: word forms: резервом/резерва/резервный → резерв; switching → switch; переключения → переключение');

// ---------- typos (edit distance, transpositions) ----------
{
  let rows=await search(ru,'интренет');assert(has(rows,x=>/^t\/no-internet/.test(x.r)),'интренет → интернет');
  rows=await search(ru,'резрев');assert(has(rows,x=>/^t\/reserve/.test(x.r)),'резрев → резерв');
  rows=await search(ru,'telegarm');assert(has(rows,x=>/^t\/telegram/.test(x.r),2),'telegarm → telegram');
  rows=await search(ru,'телеграмм');assert(has(rows,x=>/^t\/telegram/.test(x.r),2),'телеграмм → Telegram');
  rows=await search(en,'swich');assert(rows.some(x=>/switch/i.test(x.text)),'swich → switch');
}
console.log('PASS: typos: интренет, резрев, telegarm, телеграмм, swich');

// ---------- wrong keyboard layout ----------
{
  let rows=await search(ru,'htpthd');assert(has(rows,x=>/^t\/reserve/.test(x.r)),'htpthd → резерв');
  assert(strip(ru.q('#hp-main [role="status"]').innerHTML).includes('резерв'),'the page says the layout was corrected');
  rows=await search(ru,'ntktuhfv');assert(has(rows,x=>/^t\/telegram/.test(x.r),2),'ntktuhfv → телеграм');
  rows=await search(en,'еудупкфь');assert(has(rows,x=>/^t\/telegram/.test(x.r),2),'еудупкфь → telegram');
}
console.log('PASS: wrong keyboard layout: htpthd → резерв, ntktuhfv → телеграм, еудупкфь → telegram');

// ---------- synonyms ----------
{
  for(const q of ['нет инета','пропал интернет','не грузится','ничего не грузится','internet down']){const rows=await search(ru,q);assert(/^t\/no-internet/.test(rows[0].r),q+' → the no-internet topic first: '+rows[0].r);}
  let rows=await search(ru,'впн');assert(rows.length>3&&rows.slice(0,5).some(x=>/VPN/.test(x.text)),'впн → VPN');
  rows=await search(ru,'запасной канал');assert(has(rows,x=>/^t\/reserve/.test(x.r)),'запасной канал → резерв');
}
console.log('PASS: synonyms: нет инета / пропал интернет / не грузится / internet down → no internet; впн → VPN; запасной → резерв');

// ---------- cross-language ----------
{
  let rows=await search(ru,'reserve');const r=rows.find(x=>/^t\/reserve/.test(x.r));assert(r&&r.text.includes('Роутер остаётся на резервном VPN'),'an English word finds the Russian topic (title in the page language)');
  rows=await search(en,'резерв');const e=rows.find(x=>/^t\/reserve/.test(x.r));assert(e&&e.text.includes('The router stays on the reserve VPN'),'a Russian word finds the English topic');
  rows=await search(ru,'no internet');assert(/^t\/no-internet/.test(rows[0].r),'English phrase in the Russian page');
}
console.log('PASS: cross-language: reserve ↔ резерв, no internet in the Russian page');

// ---------- settings and buttons: a result jumps to the control ----------
{
  let rows=await search(ru,'уровень опроса');const c=rows.find(x=>x.j==='load');assert(c,'the setting is a result');
  await ru.click(c.link);await flush();
  assert(!ru.HV.help&&ru.HV.page==='settings'&&ru.HV.open['sec-load']===true,'jump: Settings, the section opened');
  assert.equal(ru.doc.activeElement,ru.q('#sec-load summary'),'focus on the setting');assert(ru.q('#sec-load summary').scrolled,'scrolled to it');
  rows=await search(ru,'проверить сейчас');const b=rows.find(x=>x.j==='check');assert(b,'a button is a result');await ru.click(b.link);await flush();
  assert(!ru.HV.help&&ru.HV.page==='home'&&ru.doc.activeElement&&ru.doc.activeElement.getAttribute('data-act')==='check','jump to the Check now button on Home');
  // a12-82 (rewritten): the view Ф-1 (the console view is gone): the same jump to Settings -> 6 Telegram
  const k=await page({storage:{'homensai-vpn-view':'f1'}});
  rows=await search(k,'telegram token');const t=rows.find(x=>x.j==='tg');assert(t,'Telegram settings');await k.click(t.link);await flush();
  assert(k.HV.view==='f1'&&k.HV.page==='settings'&&k.doc.activeElement===k.q('#sec-tg summary'),'Ф-1: Settings, the Telegram section focused');
}
console.log('PASS: settings and buttons: "уровень опроса" and "проверить сейчас" jump to the control (Simple and Console)');

// ---------- version history ----------
{
  // newest first = the newest releases/v2.*.md (2.1.0-alpha10 since its release record), not a fixed version
  const relKey=v=>{const m=/^(\d+)\.(\d+)\.(\d+)-(alpha|beta|rc)(\d+)$/.exec(v);return [+m[1],+m[2],+m[3],{alpha:0,beta:1,rc:2}[m[4]],+m[5]];};
  const rels=fs.readdirSync(path.join(ROOT,'releases')).map(f=>/^v(2\.\d+\.\d+-(?:alpha|beta|rc)\d+)\.md$/.exec(f)).filter(Boolean).map(m=>m[1])
    .sort((a,b)=>{const x=relKey(a),y=relKey(b);for(let i=0;i<5;i++)if(x[i]!==y[i])return y[i]-x[i];return 0;});
  assert(moduleSource.includes('var HELP_VERSIONS=[["'+rels[0]+'"'),'the compact version index ships, newest first ('+rels[0]+')');
  let rows=await search(en,'network journal');const v=rows.find(x=>x.r&&x.r.indexOf('news/')===0);assert(v&&rows.some(x=>x.r==='news/2.1.0-alpha9'),'"network journal" finds 2.1.0-alpha9 (2.1.0-alpha10 carries the same title words): '+rows.slice(0,4).map(x=>x.r));
  rows=await search(ru,'детектор сбоя HMM');assert(rows.some(x=>x.r==='news/2.1.0-alpha8'),'Russian release leads are searched too');
  en.c.HVX.help.open('news/2.1.0-alpha9');await flush();
  assert(en.q('#hp-v-2-1-0-alpha9')&&en.doc.activeElement===en.q('#hp-v-2-1-0-alpha9'),'the version entry is focused on the history page');
}
console.log('PASS: version history: shipped index searched (EN and RU leads); results open the version entry');

// ---------- the index stays in the optional module; speed ----------
{
  const main=fs.readFileSync(path.join(ROOT,'router/files/www/luci-static/resources/view/homensai-vpn/'+require('./approved_page').app.ui_module+'.js'),'utf8');
  assert(!/hsSearch|HS_SYN|HELP_VERSIONS/.test(main),'no search code in the main page');
  const t0=Date.now();await search(ru,'сертификат');const t1=Date.now()-t0;assert(t1<1500,'a search takes '+t1+' ms');
}
console.log('PASS: search code and index live only in the lazily loaded help module');
})().catch(e=>{console.error(e);process.exit(1);});
