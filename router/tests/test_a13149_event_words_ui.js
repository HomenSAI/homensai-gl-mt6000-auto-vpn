// a13-149 (owner 22.12 «чтобы человек мог понимать, что там написано»): the journal lines are said in words - the line and the server by name, the
// router uptime of retry_at as the clock time, the outcome and the reason of a code; the raw line stays under «★ для разработчиков». RU / EN.
'use strict';
const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert');
const {load,ROOT}=require('./approved_page');
function fixture(sc){
  const c={location:{search:'?sc='+sc},localStorage:{getItem:()=>null,setItem(){}},document:{querySelectorAll:()=>[]},setTimeout(){},Date,Math,Object,Array,URLSearchParams,console};
  c.window=c;vm.createContext(c);vm.runInContext(fs.readFileSync(path.join(ROOT,'qa/ui-preview/fixture-own.js'),'utf8'),c);
  return JSON.parse(JSON.stringify(c.fixtureOwn()));
}
const F=fixture('own');
const strip=h=>String(h).replace(/<details class="evdev[\s\S]*?<\/details>/g,'').replace(/<[^>]+>/g,' ').replace(/&nbsp;/g,' ').replace(/\s+/g,' ');
for(const lang of ['ru','en']){
  const W=(ru,en)=>lang==='ru'?ru:en;
  const say=(rows)=>{const P=load({lang}),s=JSON.parse(JSON.stringify(F)),clock=Number(s.clock)||0;s.events=rows.map(([ago,code,f])=>[clock-ago,code,f]);
    P.T.ovTake(s);P.T.HV.page='home';P.T.snap();const raw=P.T.B['sh.events']();return {P,s,raw,text:strip(raw)};};
  const clock=Number(F.clock)||0,lane=(F.lanes||[])[0],srv=(F.servers||[]).filter(x=>x.name&&x.host)[0];
  assert(lane&&lane.channel&&srv,'the fixture has a line and a server');
  let r=say([[60,'VPN-OWN-113','lane='+lane.channel+' tunnel=v2 retry_at='+(clock+600)+' rule=ovpn_auth_pause']]);
  const nm=(r.P.T.B['sh.lines']().match(new RegExp('data-line="'+lane.channel+'"><td[^>]*>([^<]+)'))||[])[1];assert(nm&&nm!==lane.channel,'the line has a name on the page');
  assert(r.text.includes(nm.trim())&&!new RegExp('(линия|линия|lane|line) '+lane.channel+'\\b').test(r.text),lang+' the line by its name: '+r.text);
  assert(/(следующая попытка в|next attempt at) \d\d:\d\d:\d\d/.test(r.text),lang+' retry_at is a clock time: '+r.text);
  assert(!r.text.includes('retry_at')&&r.raw.includes('retry_at='+(clock+600)),lang+' the raw field only for the developers');
  // a retry_at far from the line itself (an earlier boot) is never turned into a wrong clock time
  r=say([[60,'VPN-OWN-113','lane=c1 tunnel=v2 retry_at='+(clock+99999999)]]);
  assert(r.text.includes(W('следующая попытка позже','next attempt later'))&&r.text.includes(W('основной VPN','the main VPN')),lang+' an impossible time is «later», c1 is the main VPN: '+r.text);
  // an id the state does not know stays with the word before it
  r=say([[60,'VPN-OWN-073','lane=c77 tunnel=v3 server=s999']]);
  assert(r.text.includes(W('линия c77','line c77'))&&r.text.includes(W('сервер s999','server s999')),lang+' an unknown id stays: '+r.text);
  // the server by its name (or address)
  r=say([[60,'VPN-OWN-076','tunnel='+srv.tunnel+' server='+srv.id]]);
  assert(!new RegExp(W('сервер ','server ')+srv.id+'\\b').test(r.text),lang+' the server by its name: '+r.text);
  // the outcome and the reason
  r=say([[90,'VPN-OWN-290','addr=192.0.2.1:1/udp n=1 ok=false server=h1 tunnel=v1 why=auth'],[60,'VPN-OWN-670','channel=c1 id=1 seconds=38.0 cause=server end=answer'],
    [50,'VPN-OWN-159','tunnel=v1 why=tried'],[40,'VPN-OWN-707','tunnel=t2 answered=0 asked=6'],[30,'VPN-OWN-159','tunnel=v1 why=VPN-OWN-111']]);
  for(const w of [W('подключиться не удалось (провайдер отказал во входе)','not connected (the provider refused the login)'),W('без интернета 38 с','without internet 38 s'),
    W('причина: сервер перестал отвечать','reason: the server stopped answering'),W('испробован каждый сервер','every server was tried'),W('открылось сайтов: 0 из 6','sites opened: 0 of 6'),
    W('остальные серверы пока на паузе','the other servers are paused for now')])assert(r.text.includes(w),lang+' «'+w+'»: '+r.text);
}
console.log('PASS: the journal lines name the line, the server, the clock time, the outcome and the reason in words; an unknown id and an impossible time are never guessed (RU / EN)');
process.exit(0);
