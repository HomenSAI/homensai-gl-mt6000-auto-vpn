// a12-111 (Nano UI review, verified: private/fix-a1270/nano-max/HIGH-VERIFIED-UI-LOGS.ru.md part C, U1-U9): the texts of the page / Help
//  U1 MANUAL-STOP-AUTO-FIRST / MANUAL-REQUEST-PENDING (RU) name the Auto power button, not the emergency stop (EN already did)
//  U2 WEBSITE-NOT-SELECTED has ONE row and ONE meaning covering both cases the agent emits it for (ping chosen / VPN outside the pair)
//  U3 WAN-001, DNS-001, VPN-001, SWITCH-002, CONFIG-001: the concrete steps of main are back (cable / modem, DNS 1.1.1.1, profile off-on,
//     another server, subscription, LAN helper / LAN trial) next to the later safety caveats
//  U4 the LAN-helper prompt has no literal placeholders and tells the agent to ask the owner; mode 1 before mode 3, TEST by the owner
//  U5 Help own-usb-setup: never run hs-crypt.sh from the stick as it is - the package copy or a checksum compare first, then the phrase
//  U6 incidentText: redact the whole value before cutting it; prefixed key names, Bearer
//  U7 restore-as-it-was by hand: Auto off, no installation, the checksum compare before sysupgrade -r
//  U8 no-internet: the emergency service steps are marked «GL with Auto only»;  U9 auto-two-channels: the external LAN caveat of main
'use strict';
const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert');
const ROOT=path.join(__dirname,'..','..');
const rd=f=>fs.readFileSync(path.join(ROOT,'router',f),'utf8');
function ctx(files,extra){const c=Object.assign({HELP_TOPICS:[],ERROR_ROWS:[]},extra||{});vm.createContext(c);files.forEach(f=>vm.runInContext(rd(f),c));return c;}
// U1 + U2: the extra rows
const ex=ctx(['error_rows_extra.inc.js']).ERROR_EXTRA_ROWS;
const row=k=>ex.filter(r=>r[0]===k);
for(const k of ['MANUAL-STOP-AUTO-FIRST','MANUAL-REQUEST-PENDING']){const r=row(k)[0];
  assert(/power button/.test(r[6])&&/кнопкой питания Auto/.test(r[7])&&!/используйте аварийную остановку|Нажмите аварийную остановку/.test(r[7]),k+': RU = the Auto power button');}
assert.equal(row('WEBSITE-NOT-SELECTED').length,1,'WEBSITE-NOT-SELECTED: one row');
const w=row('WEBSITE-NOT-SELECTED')[0];
assert(/пинг/.test(w[5])&&/не входит в измеряемую пару/.test(w[5])&&/ping/.test(w[4])&&/not in the measured pair/.test(w[4]),'WEBSITE-NOT-SELECTED: both cases in one meaning');
assert(/Три сайта по HTTPS/.test(w[7])&&/в паре каналов/.test(w[7]),'WEBSITE-NOT-SELECTED: what to do in each case');
// U3: the concrete steps of main
const tb=rd('error_table.inc.js'),line=k=>tb.split('\n').find(l=>l.trimStart().startsWith('["'+k+'"'));
const NEED={'WAN-001':[/кабель к провайдеру/,/модем/,/cable to the provider/],'DNS-001':[/1\.1\.1\.1/,/программа VPN/,/кнопкой питания/],
  'VPN-001':[/VPN Dashboard/,/другой сервер того же провайдера/,/подписку/,/subscription/],'SWITCH-002':[/LAN-помощник снова/,/подтверждён/],'CONFIG-001':[/порядок правил VPN в GL\.iNet/,/LAN-тест заново/,/проверки роутером/]};
for(const [k,res] of Object.entries(NEED)){const l=line(k);assert(l,k+' row');res.forEach(re=>assert(re.test(l),k+': '+re));}
// U4: the LAN prompt
const ai=ctx(['ai_prompt.inc.js']);
for(const [p,ask,m1,m3] of [[ai.AI_LAN_PROMPT_EN,/Ask me \(the owner\)/,/choose mode 1 \(check only\)/,/mode3 only after mode 1 passed/],[ai.AI_LAN_PROMPT_RU,/Сначала спроси у меня/,/режим 1 \(только проверка\)/,/режим3 только после того, как прошёл режим 1/]]){
  assert(!/\[verified|\[проверенное|\[SelfTest|\[fill only|\[только для/.test(p),'no literal placeholders');assert(ask.test(p)&&m1.test(p)&&m3.test(p),'ask the owner, mode 1 then 3');
  assert(/pwsh -v/.test(p)&&/winget install/.test(p)&&/TEST/.test(p),'PowerShell 7 and TEST by the owner stay');}
// U5, U7, U8, U9: Help
const H=ctx(['help_panel.inc.js']).HELP_TOPICS,topic=id=>H.find(t=>t.id===id),all=t=>JSON.stringify(t);
const usb=all(topic('own-usb-setup'));
assert(/Never run hs-crypt\.sh from the stick as it is/.test(usb)&&/Не запускайте hs-crypt\.sh с флешки как есть/.test(usb),'U5: never the stick copy as it is');
assert(/scp root@192\.168\.8\.1:\/usr\/lib\/homensai-ov\/recovery\/hs-crypt\.sh/.test(usb)&&/hs-recover\.sha256/.test(usb),'U5: the package copy or the checksum compare');
assert(usb.indexOf('hs-recover.sha256')<usb.indexOf('sh hs-crypt.sh dec'),'U5: the check comes before the phrase');
const rs=topic('restore-as-it-was').steps,cmd=rs.map(s=>s.c||'').join('\n');
assert(cmd.indexOf('sha256sum backup-DATE.tar.gz')>=0&&cmd.indexOf('sha256sum')<cmd.indexOf('sysupgrade -r'),'U7: the checksum before sysupgrade -r');
assert(/switch Auto off with its power button/.test(all(rs))&&/no installation or update is running/.test(all(rs)),'U7: Auto off, no installation');
const ni=topic('no-internet').steps;
assert(/for the «GL» mode with Auto only/.test(ni[4].t[0])&&/только для режима «GL» с Auto/.test(ni[4].t[1]),'U8: the emergency steps are GL + Auto only');
const a2=topic('auto-two-channels').steps[1].t;
assert(/not independently verified/.test(a2[0])&&/независимо не проверяется/.test(a2[1]),'U9: the external LAN caveat');
// U6: incidentText
const inc=rd('incident_panel.inc.js'),fn=inc.slice(inc.indexOf('function incidentText'),inc.indexOf('function incidentFields'));
const c6={};vm.createContext(c6);vm.runInContext(fn+';this.f=incidentText;',c6);
assert(!/AAAA|BBBB/.test(c6.f('x'.repeat(990)+'-----BEGIN '+'PRIV'+'ATE KEY-----\nAAAA'+'B'.repeat(50))),'U6: a PEM cut before its END is redacted');
const r6=c6.f('access_token=t1 client_secret=s2 Authorization: Bearer b3.c4 api_key=k5 passphrase=p6 ping=30');
assert(!/t1|s2|b3|k5|p6/.test(r6)&&/ping=30/.test(r6),'U6: prefixed names, Bearer, api_key, passphrase redacted; ordinary fields stay');
assert(c6.f('y'.repeat(5000)).length===1000,'U6: still cut to 1000');
console.log('PASS: a12-111 Nano UI U1-U9 - power button, WEBSITE-NOT-SELECTED one meaning, main steps back, LAN prompt asks, hs-crypt verified, redaction, manual restore checks, GL-only steps, LAN caveat');
