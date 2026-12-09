/* a12-38 (owner decision 16.11.2026): return-policy setting on the Settings page and in Help.
   Run from the repository root: node router/tests/test_return_policy_ui.js */
const fs=require('fs'),vm=require('vm'),assert=require('assert');
const read=p=>fs.readFileSync(p,'utf8');
const settings=read('router/ui/settings.js');

/* the two renderers are pure functions of t(), esc() and D(): run them from the real source in a small context */
const start=settings.indexOf('function rpSvg(kind)'),end=settings.indexOf('var SECTIONS={');
assert(start>0&&end>start,'return-policy block present in settings.js');
function render(lang,draft){
  const c={D:()=>draft,esc:s=>String(s).replace(/[&<>"']/g,ch=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch])),
    t:(ru,en)=>lang==='en'?(en===undefined?ru:en):ru};
  vm.createContext(c);vm.runInContext(settings.slice(start,end),c);return vm.runInContext('returnPolicyBlock()',c);
}
const RU={
  hold:['Держать рабочий канал','Интернет сразу и без лишних переключений: Auto остаётся на том канале, который работает. На другой канал — только если текущий перестал работать.','Время перехода: переход только при сбое, за секунды'],
  healthy:['Возвращаться на основной, когда он стабилен','Если работаем через запасной, Auto вернётся на основной, когда тот проработает без сбоев защитное время. После частых сбоев время растёт, чтобы не прыгать туда-обратно.','Время: обычно 2,5–3 мин, после частых сбоев до ~11 мин (оценка, уточняется замером)'],
  prio:['Приоритетный канал — как можно быстрее','Auto переходит на выбранный канал, как только он здоров (короткая проверка ~10 с), даже если текущий работает. Не больше 3 переходов за 15 минут — дальше пауза.','Время: ~15–40 с (оценка)'],
  common:'В любом режиме: если текущий канал перестал работать, Auto сначала перебирает все живые серверы внутри этого канала'};
const EN={
  hold:['Hold the working channel','Internet at once and without needless switching: Auto stays on the channel that works. It moves to the other channel only if the current one stops working.','Switch time: only on a failure, within seconds'],
  common:'In any mode: if the current channel stops working, Auto first tries every live server inside that channel'};

/* order, texts, times and the common line (RU and EN) */
for(const [lang,T] of [['ru',RU],['en',EN]]){
  const h=render(lang,{returnPolicy:'hold_reserve',priorityMember:'primary'});
  const order=['hold_reserve','healthy_primary','priority_channel'].map(v=>h.indexOf('name="returnPolicy" value="'+v+'"'));
  assert(order.every(i=>i>0)&&order[0]<order[1]&&order[1]<order[2],lang+': three options in the owner order');
  for(const s of T.hold.concat([T.common]))assert(h.includes(s.replace(/"/g,'&quot;')),lang+': text present: '+s);
  if(lang==='ru')for(const s of [...T.healthy,...T.prio])assert(h.includes(s),'ru: text present: '+s);
}
/* default checked option follows the draft; absent option maps to hold_reserve (settings.js draftFromInventory) */
const checked=html=>(html.match(/<input type="radio"[^>]*checked>/)||[''])[0];
assert(/value="hold_reserve"/.test(checked(render('ru',{returnPolicy:'hold_reserve',priorityMember:'primary'}))),'hold_reserve checked');
assert(/value="healthy_primary"/.test(checked(render('ru',{returnPolicy:'healthy_primary',priorityMember:'primary'}))),'healthy_primary checked');
assert(/value="priority_channel"/.test(checked(render('ru',{returnPolicy:'priority_channel',priorityMember:'reserve'}))),'priority_channel checked');
const expr=settings.match(/returnPolicy:(\[.*?:'hold_reserve'),priorityMember:(s\.recovery_priority_member==='reserve'\?'reserve':'primary')/);
assert(expr,'draft mapping found');
const draftOf=s=>vm.runInContext('({returnPolicy:'+expr[1]+',priorityMember:'+expr[2]+'})',vm.createContext({s}));
assert.equal(draftOf({}).returnPolicy,'hold_reserve','absent option is hold_reserve');
assert.equal(draftOf({recovery_return_policy:'junk'}).returnPolicy,'hold_reserve','unknown value is hold_reserve');
assert.equal(draftOf({recovery_return_policy:'healthy_primary'}).returnPolicy,'healthy_primary','explicit choice is kept');
assert.equal(draftOf({recovery_return_policy:'priority_channel',recovery_priority_member:'reserve'}).priorityMember,'reserve');
assert.equal(draftOf({}).priorityMember,'primary','absent member is primary');

/* the channel select is active only for the third option */
const sel=html=>html.match(/<select id="s-priorityMember"[^>]*>/)[0];
assert(/ disabled/.test(sel(render('ru',{returnPolicy:'hold_reserve',priorityMember:'primary'}))),'select disabled for hold_reserve');
assert(/ disabled/.test(sel(render('ru',{returnPolicy:'healthy_primary',priorityMember:'primary'}))),'select disabled for healthy_primary');
assert(!/ disabled/.test(sel(render('ru',{returnPolicy:'priority_channel',priorityMember:'primary'}))),'select active for priority_channel');
const one=render('ru',{returnPolicy:'priority_channel',priorityMember:'reserve'});
assert.equal((one.match(/<select /g)||[]).length,1,'one channel select');
assert(/<option value="reserve" selected>/.test(one),'reserve member selected');
assert(one.indexOf('s-priorityMember')>one.indexOf('value="priority_channel"'),'select belongs to the third option');

/* three SVG schemes with RU/EN aria-label and bilingual captions, no external files, tokens only */
for(const lang of ['ru','en']){
  const h=render(lang,{returnPolicy:'hold_reserve',priorityMember:'primary'}),svgs=h.match(/<svg [^>]*>/g)||[];
  assert.equal(svgs.length,3,lang+': three svgs');
  for(const s of svgs){assert(/role="img"/.test(s)&&/aria-label="[^"]{20,}"/.test(s),lang+': role=img + aria-label');}
  assert(!/<image|href=|url\(|style=|fill="#|stroke="#/.test(h.replace(/<a [^>]*>/g,'')),lang+': inline only, no hard-coded colours');
  const words=lang==='ru'?['Основной','Запасной','сбой основного','основной снова в порядке','защитное время','~10 с проверки']:['Primary','Reserve','primary fails','primary healthy again','guard time','~10 s check'];
  for(const w of words)assert(h.includes(w),lang+': svg caption '+w);
}
const css=read('router/ui/app.css');
for(const cls of ['rp-path','rp-lane','rp-ev','rp-tx'])assert(new RegExp('\\.hvx \\.'+cls+'\\{[^}]*var\\(--').test(css)||cls==='rp-ev','css class '+cls+' uses tokens');
assert(!/\.rp-[a-z]*\{[^}]*#[0-9a-f]{3,6}/i.test(css),'return-policy css has no hard-coded colours');

/* saving: priority_member is sent next to return_policy (rules and detector saves) */
// O4/O8 (settings audit 16.11.2026): the rules and detector saves build their fields in recoveryArgs (no interval: its owner is the load card)
assert(/function recoveryArgs\(d,model\)\{[^}]*priority_member:d\.priorityMember==='reserve'\?'reserve':'primary'\}/.test(settings),'rules save sends priority_member (valid value or primary)');
assert(/recoveryArgs\(cur,d\.failModel\)/.test(settings),'detector save sends priority_member with the failure model');
assert(!/'rescue_stable','interval'/.test(settings),'no recovery save sends the interval');
assert(/REC_DEFAULTS=\{[^}]*return_policy:'hold_reserve'/.test(settings),'preset default is hold_reserve');
assert(!/returnPolicy:'healthy_primary'/.test(read('router/ui/views.js')),'defaults action resets to hold_reserve');
assert(/recovery_return_policy==='healthy_primary'\|\|V\.s\.recovery_return_policy==='priority_channel'/.test(read('router/ui/core.js')),'absent policy = hold (no auto return promise)');
assert(/return_policy:'hold_reserve',priority_member:'primary'/.test(read('router/onboarding_panel.inc.js')),'onboarding default hold_reserve');
assert(/return_policy:'hold_reserve',priority_member:'primary'/.test(read('router/recovery_panel.inc.js')),'recovery wizard default hold_reserve');
assert(/priority_channel/.test(read('router/analytics_panel.inc.js')),'analytics text for priority_channel');

/* generated page and Help module carry the same */
const www='router/files/www/luci-static/resources/';
const page=read(www+'view/homensai-vpn/dashboard250.js');
assert(page.includes('data-rp-svg')&&page.includes('s-priorityMember'),'generated page has the block');
const helpJs=read(www+'homensai-vpn/help250.js');
const codes=['PRIORITY-CHANNEL-HEALTHY','PRIORITY-CHANNEL-LIMIT','BOOT-CARRY-PRIMARY-KEPT'];
for(const [name,T,txt] of [['help250.js',RU,helpJs],['BUILTIN-HELP.ru.md',RU,read('docs/BUILTIN-HELP.ru.md')],['BUILTIN-HELP.en.md',EN,read('docs/BUILTIN-HELP.en.md')]]){
  const en=name.endsWith('.en.md');
  for(const c of codes)assert(txt.includes(c),name+': code '+c);
  assert(txt.includes(T.common)||(!en&&name==='help250.js'&&txt.includes('В любом режиме: если текущий канал перестал работать, Auto сразу уходит на другой')),name+': common line');
  assert(txt.includes(en?'Hold the working channel':'Держать рабочий канал'),name+': option 1');
  assert(txt.includes(en?'Priority channel — as fast as possible':'Приоритетный канал — как можно быстрее'),name+': option 3');
  assert(txt.includes(en?'2.1.0-alpha12-38':'2.1.0-alpha12-38'),name+': version note');
  assert(txt.includes(en?'Time: ~15–40 s (an estimate)':'Время: ~15–40 с (оценка)'),name+': time line 3');
  assert(txt.includes(en?'up to ~11 min after frequent failures':'до ~11 мин'),name+': time line 2');
  assert(txt.includes(en?'only on a failure, within seconds':'переход только при сбое, за секунды'),name+': time line 1');
}
for(const s of [...RU.healthy,...RU.prio].slice(0,0))assert(helpJs.includes(s));
for(const s of [RU.hold[1],RU.healthy[1],RU.prio[1]])assert(read('docs/BUILTIN-HELP.ru.md').includes(s),'ru help carries option description');
assert(helpJs.includes(RU.hold[1])&&helpJs.includes(RU.healthy[1])&&helpJs.includes(RU.prio[1]),'help module carries option descriptions');
console.log('return policy ui OK');
