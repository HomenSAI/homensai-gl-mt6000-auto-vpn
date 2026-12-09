const fs=require('fs'),vm=require('vm'),assert=require('assert');
class Node{constructor(tag,attrs,children){this.tag=tag;this.attrs=attrs||{};this.children=[].concat(children===undefined?[]:children).flat();}}
const context={bi:(en)=>en,E:(t,a,c)=>new Node(t,a,c),window:{sessionStorage:{getItem:()=>null}}};
vm.createContext(context);
vm.runInContext(fs.readFileSync('router/monitor_panel.inc.js','utf8')+'\n'+fs.readFileSync('router/setup_guides.inc.js','utf8'),context);
const model=(s,i,n,r)=>context.monitorLightModel(s,i,n,r);
const now=1000;
assert.equal(model({time:now-5},{settings:{enabled:true}},now,false).lamp,'green');
assert.equal(model({rpc_error:true},{settings:{enabled:true}},now,false).lamp,'red');
assert.equal(model({time:now-200},{settings:{enabled:true}},now,false).lamp,'yellow');
assert.equal(model({time:now-200},{settings:{enabled:true}},now,true).lamp,'yellow');
assert.equal(model({time:now-4000},{settings:{enabled:true}},now,false).lamp,'red');
assert.equal(model({time:now-4000},{settings:{enabled:false}},now,false).lamp,'red');
// owner decision 07.11.2026 15:10: fresh data is a running monitor whatever the service option enabled says
assert.equal(model({time:now-5},{settings:{enabled:false}},now,false).key,'ok');
assert.equal(model({time:now-5},{settings:{enabled:false}},now,false).serviceOff,true);
assert.equal(model({time:now-5},{settings:{}},now,false).serviceOff,false);
assert.equal(model({time:now-200},{settings:{enabled:false}},now,false).lamp,'yellow');
assert.equal(model({},{settings:{enabled:true}},now,false).lamp,'red');
const cyrillic=/[А-Яа-я]/;
for(const key of ['system','recovery','monitoring','telegram','speed']){
  const g=context.SETUP_GUIDES[key];assert(g.fields.length>=3,key);
  for(const f of g.fields)for(const pair of f){assert.equal(pair.length,2);assert(cyrillic.test(pair[1])||/^[\d\s·—.()]+$/.test(pair[1])||pair[1]===pair[0],key+pair[0]);}
  assert(context.setupGuide(key));
}
assert(JSON.stringify(context.SETUP_GUIDES.telegram).includes('BotFather'));
console.log('monitor and guide tests OK');
{
  const ctx={bi:(en)=>en,E:(t,a,c)=>({t,a,c})};vm.createContext(ctx);
  vm.runInContext(fs.readFileSync('router/learn_panel.inc.js','utf8'),ctx);
  const quiz=ctx.LEARN_QUIZ,cy=/[А-Яа-я]/;
  assert(ctx.LEARN_LESSONS.length>=7&&quiz.length>=7);
  for(const l of ctx.LEARN_LESSONS){for(const pair of [l.title,l.example,l.tip,...l.body]){assert.equal(pair.length,2);assert(cy.test(pair[1]));}}
  for(const q of quiz){assert(cy.test(q.q[1])&&q.o.some(o=>o[2]===true)&&q.o.some(o=>o[2]===false));}
  const right=quiz.map(q=>q.o.map((o,i)=>o[2]?i:-1).filter(i=>i>=0));
  assert.equal(ctx.learnScore(quiz,right).percent,100);
  assert.equal(ctx.learnScore(quiz,[]).percent,0);
  const g=ctx.learnGrade(quiz[1],[0,2]);
  assert.equal(g.ok,false);assert.deepEqual(Array.from(g.marks),['right','missed','wrong','missed']);
  const wrong=right.map((r,i)=>i===0?[1]:r);assert.equal(ctx.learnScore(quiz,wrong).correct,quiz.length-1);
  console.log('learn tests OK');
}
{
  const ctx={bi:(en)=>en,E:(t,a,c)=>({t,a,c})};vm.createContext(ctx);
  vm.runInContext(fs.readFileSync('router/learn_panel.inc.js','utf8'),ctx);
  const commands=ctx.LEARN_LESSONS.filter(l=>l.cmds).flatMap(l=>l.cmds);
  assert(commands.length>=3);
  for(const [cmd,text] of commands){assert(/^(homensai-vpn-emergency [a-z-]+|winget install Microsoft\.PowerShell|pwsh -NoProfile -File \.\\start-lan-helper\.ps1)$/.test(cmd),cmd);assert(text.length===2&&cy2(text[1]));}
  // No lesson text may embed a bare helper command: commands live in command blocks.
  for(const l of ctx.LEARN_LESSONS)for(const p of l.body)assert(!/homensai-vpn-emergency/.test(p[0]));
  function cy2(t){return /[А-Яа-я]/.test(t);}
  console.log('command block tests OK');
}
{
  const ctx={bi:(en)=>en,E:(t,a,c)=>({t,a,c})};vm.createContext(ctx);
  vm.runInContext(fs.readFileSync('router/summary_panel.inc.js','utf8'),ctx);
  const plan=fs.readFileSync('router/files/usr/lib/homensai-vpn/failover_plan.py','utf8');
  const codes=[...plan.slice(plan.indexOf('BLOCKERS'),plan.indexOf(']',plan.indexOf('BLOCKERS'))).matchAll(/'([A-Z0-9-]+)'/g)].map(m=>m[1]);
  assert(codes.length>=8);
  for(const code of codes){const r=ctx.PLAN_BLOCKERS[code];assert(r&&r.length===4&&/[А-Яа-я]/.test(r[3]),'unexplained planning code '+code);}
  console.log('planning blocker table OK');
}
{
  const ctx={bi:(en)=>en,E:(t,a,c)=>({t,a,c}),window:{}};vm.createContext(ctx);
  for(const f of ['auto_panel.inc.js','summary_panel.inc.js','error_table.inc.js'])vm.runInContext(fs.readFileSync('router/'+f,'utf8'),ctx);
  const rows=ctx.ERROR_ROWS,byCode={};for(const r of rows){assert.equal(r.length,8,r[0]);assert(!byCode[r[0]],'duplicate code '+r[0]);byCode[r[0]]=r;}
  for(const r of rows){assert(r[2]&&r[4]&&r[5]&&/[А-Яа-я]/.test(r[5]),'row text '+r[0]);if(r[6])assert(/[А-Яа-я]/.test(r[7]),'fix ru '+r[0]);}
  for(const code of Object.keys(ctx.AUTO_BLOCKERS))assert(byCode[code]&&ctx.AUTO_NAMES[code]||byCode[code][1]!=='switch'||code==='HISTORY-001'||code==='JOURNAL-INTEGRITY-FAILED','no readable name for '+code);
  for(const [plan,failures] of Object.entries(ctx.PLAN_FAILURE_CODES)){assert(byCode[plan],'plan code missing in error table '+plan);for(const f of failures)assert(byCode[f],'failure code missing in error table '+f);}
  // Check states: pending while listed, verified when not listed, failed with the reported failure code.
  assert.equal(ctx.planCheckState('KILLSWITCH-UNVERIFIED',['KILLSWITCH-UNVERIFIED'],[]).state,'pending');
  assert.equal(ctx.planCheckState('KILLSWITCH-UNVERIFIED',[],[]).state,'verified');
  const failed=ctx.planCheckState('KILLSWITCH-UNVERIFIED',['KILLSWITCH-UNVERIFIED'],['KILLSWITCH-NOT-ENABLED']);
  assert.equal(failed.state,'failed');assert.equal(failed.failure,'KILLSWITCH-NOT-ENABLED');
  console.log('error table and planning check tests OK ('+rows.length+' codes)');
}
{
  const ctx={bi:(en)=>en,E:(t,a,c)=>({t,a,c}),navigator:{},window:{},document:{}};vm.createContext(ctx);
  vm.runInContext('var HELP_TOPICS=[];'+fs.readFileSync('router/ai_prompt.inc.js','utf8'),ctx);
  const en=ctx.AI_PROMPT_EN,ru=ctx.AI_PROMPT_RU;
  for(const section of ['1.','2.','3.','4.','5.','6.','7.','8.']){assert(en.includes(section),'EN section '+section);assert(ru.includes(section),'RU section '+section);}
  for(const text of [en,ru]){
    assert(/Auto/.test(text)&&/03-verify\.sh/.test(text)&&/sha256/i.test(text)&&/gl-mt6000/i.test(text));
    // Version-neutral since 07.11.2026: the agent takes size and sha256 from the .sha256 file of the release the owner chose,
    // never from a hash pinned in the prompt; signature and chain are checked by the same-tag 02-install.sh.
    assert(!/[0-9a-f]{64}/.test(text),'no pinned package hash');
    for(const need of ['.sha256','.ipk.sig','CHAIN.jsonl','02-install.sh','04-uninstall.sh','--allow-unsigned','--allow-downgrade','native_enabled','terms_version','ERROR_CODES.md'])assert(text.includes(need),'prompt names '+need);
    assert(!/\d{8,12}:[A-Za-z0-9_-]{30,}/.test(text),'token-like text in the prompt');
    assert(!text.includes('${')&&!text.includes('`'));
  }
  assert(en.includes('Default: monitor, Auto off.')&&ru.includes('По умолчанию — мониторинг, Auto выключен.'));
  assert(en.includes('never call terms_accept')&&ru.includes('не вызывай terms_accept'));
  assert(en.includes('actual device on that LAN')&&ru.includes('лишь с устройства этой LAN'));
  // Owner rules of 07.11.2026: ask first, show every command, yes before each change, never start Auto, stop at any refusal.
  assert(en.includes('FIRST ASK ME')&&ru.includes('СНАЧАЛА СПРОСИ МЕНЯ'));
  assert(en.includes('Show each command')&&ru.includes('Показывай каждую команду'));
  assert(en.includes('only after my explicit yes')&&ru.includes('только после моего явного «да»'));
  // Owner decision 07.11.2026 (alpha11): the agent MAY press Start only on the person's explicit request; otherwise never.
  // The terms are still accepted only by the person.
  assert(!en.includes('Never start Auto')&&!ru.includes('Никогда не включай Auto'),'the old absolute ban is replaced');
  assert(en.includes('Start Auto only when I explicitly ask')&&ru.includes('Включай Auto только по моей явной просьбе'));
  assert(en.includes('"start Auto"')&&en.includes('"turn Auto on"')&&ru.includes('«включи Auto»')&&ru.includes('"start Auto"'),'the explicit request examples (EN text stays Latin: test_english_ui.js)');
  assert(en.includes('Without such an explicit request never press Start')&&ru.includes('Без такой явной просьбы никогда не нажимай Start'));
  assert(en.includes('Never set native_enabled by hand')&&ru.includes('Никогда не устанавливай native_enabled вручную'));
  assert(en.includes('If the terms are not accepted yet, do not start')&&ru.includes('Если условия ещё не приняты, не запускай'));
  assert(en.includes('Never accept the terms for me')&&ru.includes('Никогда не принимай условия за меня'),'terms stay with the person');
  assert(en.includes('except Start when I explicitly asked you to start Auto')&&ru.includes('кроме Start, когда я прямо попросил включить Auto'));
  assert(en.includes('Stop and ask on any refusal')&&ru.includes('Остановись и спроси при любом отказе'));
  assert(en.includes('Backup before any change')&&ru.includes('Резервная копия до любых изменений'));
  assert(en.includes('Never change unrelated settings')&&ru.includes('Никогда не меняй посторонние настройки'));
  // The step-by-step install guide sits right after the prompt; every section has both languages and real kit scripts.
  assert.equal(ctx.HELP_TOPICS[1].id,'install-guide');ctx.richText=t=>[t];ctx.helpCommand=c=>({t:'pre',c});assert(ctx.renderInstallGuide().c.length===ctx.INSTALL_GUIDE.length);
  const guide=JSON.stringify(ctx.INSTALL_GUIDE);
  for(const script of ['01-preflight.sh','02-install.sh','03-verify.sh','04-uninstall.sh'])assert(guide.includes(script),'guide uses '+script);
  for(const section of ctx.INSTALL_GUIDE){assert(section.h.length===2&&/[А-Яа-я]/.test(section.h[1]));for(const item of section.items){assert(item.t.length===2&&!/[А-Яа-я]/.test(item.t[0])&&/[А-Яа-я]/.test(item.t[1]),section.id);if(item.c)assert(!/[А-Яа-я]/.test(item.c),'command '+item.c);}}
  assert(!/--force-(?!reinstall)/.test(guide.replace(/opkg --force-…/g,'')),'no force flags in guide commands');
  assert(ctx.renderAiPrompt());assert.equal(ctx.HELP_TOPICS[0].id,'ai-prompt');
  console.log('AI prompt tests OK ('+en.length+' / '+ru.length+' characters)');
}
{
  const ctx={bi:(en)=>en,E:(t,a,c)=>({t,a,c}),window:{sessionStorage:{getItem:()=>null}}};vm.createContext(ctx);
  vm.runInContext(fs.readFileSync('router/monitor_panel.inc.js','utf8')+'\n'+fs.readFileSync('router/traffic_chart.inc.js','utf8'),ctx);
  const now=1000,n=ctx.monitorNumbers({samples:[{time:now-10,code:null},{time:now-20,code:'DNS-001'},{time:now-4000,code:null},{time:now-30,code:null}]},now);
  assert.equal(n.checks,3);assert.equal(n.failed,1);assert.equal(n.percent,67);
  assert.equal(ctx.monitorNumbers({},now).percent,null);
  assert.equal(ctx.trafficUnit(5e9).name,'GB');assert.equal(ctx.trafficUnit(5e6).name,'MB');
  const cfg=fs.readFileSync('router/files/etc/config/homensai_vpn','utf8');assert(/option enabled '1'/.test(cfg),'monitoring must be on by default');
  console.log('monitor block numbers and traffic helpers OK');
}
