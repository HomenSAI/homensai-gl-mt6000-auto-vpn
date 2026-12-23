// a12-111 rc2 (owner 01.12 ~17:15 «все включённые настройки — в виде индикаций» на главной): the card «Режимы и настройки» of «Главная»
// (ui/indicators.js + ui/indicators.css) on the SHIPPED page with the own-VPN fixture of the preview (qa/ui-preview/fixture-own.js):
//   - the card stands right under the state band (Ф-5) / under the state card (Ф-1); every former binding of «Главная» stays, in its order
//   - every item renders each of its states: on (green lamp) / off (grey) / warn (amber) or bad (red) / nd «нет данных» (grey, dashed) -
//     never an invented value; problems first, the rest in the fixed order; RU and EN (no Cyrillic in the EN chips)
//   - the tooltip names the code with its numeric code and decoding and the place of the setting; the status twin field ovpn_need is read
//   - a click opens «Настройки», the sub-page of the row and its «?» help (or the code card / Help); nothing is saved, Auto never starts
//   - narrow screens: the grid wraps (auto-fill, min(100%, …)), two columns below 600 px, one below 300 px, min-width 0, no fixed width over 390 px
'use strict';
const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert');
const {load,ROOT,CSS}=require('./approved_page');
const strip=h=>String(h).replace(/<[^>]*>/g,' ').replace(/&nbsp;|&#39;|&quot;|&amp;/g,' ').replace(/\s+/g,' ').trim();
const unq=h=>String(h).replace(/&quot;/g,'"').replace(/&#39;/g,"'").replace(/&lt;/g,'<').replace(/&gt;/g,'>').replace(/&amp;/g,'&');

function fixture(sc){
  const c={location:{search:'?sc='+(sc||'own')},localStorage:{getItem:()=>null,setItem(){}},document:{querySelectorAll:()=>[]},setTimeout(){},Date,Math,Object,Array,URLSearchParams,JSON};
  c.window=c;vm.createContext(c);
  vm.runInContext(fs.readFileSync(path.join(ROOT,'qa/ui-preview/fixture-own.js'),'utf8'),c);
  return JSON.parse(JSON.stringify(c.fixtureOwn()));
}
const F=fixture('own'),F8=fixture('lanes8');
function page(lang,ms,mi,base){
  const P=load({lang});
  const s=JSON.parse(JSON.stringify(base||F));if(ms)ms(s);if(mi)mi(P.settings);
  P.T.ovTake(s);P.T.HV.page='home';P.T.snap();
  return P;
}
function chips(html){const out={},order=[];
  for(const m of html.matchAll(/data-ind="([^"]+)" data-ind-st="([^"]+)" title="([^"]*)" aria-label="([^"]*)">([\s\S]*?)<\/button>/g)){out[m[1]]={st:m[2],tip:unq(m[3]),aria:unq(m[4]),text:strip(m[5]),html:m[5]};order.push(m[1]);}
  return {out,order};}
function item(lang,id,ms,mi,base){const P=page(lang,ms,mi,base);const h=P.T.B['sh.ind']();const c=chips(h).out[id];assert(c,lang+' '+id+': the chip is drawn');return Object.assign(c,{P,h});}
const ST=(s,k)=>{s.settings=s.settings||{};return s.settings;};
const STOPS={master:'on',on:['ovpn_self_retry','outage_max'],off:[],rules:97,safety:[]};
const LAMP={on:'g',off:'n',warn:'y',bad:'r',nd:'n'};

// id -> {state: [mutate status, mutate inventory settings, RU text part, EN text part, code in the tooltip, base fixture]}
const CASES={
  own:{on:[null,null,'вкл — туннели ведёт модуль','on - the module runs'],off:[s=>{s.mode='off';},null,'выкл — VPN ведёт GL','off - GL runs VPN'],warn:[s=>{s.mode='enabling';},null,'включается','switching on','VPN-OWN-135'],nd:[s=>{delete s.mode;},null,'нет данных','no data']},
  bridge:{on:[null,null,'вкл — обычный режим','on - the usual mode'],off:[s=>{ST(s).bridge='off';},null,'выкл — максимальная защита','off - the maximum protection'],nd:[s=>{delete ST(s).bridge;},null,'нет данных','no data']},
  probe:{on:[s=>{ST(s).ovpn_probe=1;s.ovprobe={on:true,enabled:true,cal:{v1:'ok'},hosts:[]};},null,'каждые 60 с · калибровка: ok 1','every 60 s · calibration: ok 1'],
    off:[s=>{ST(s).ovpn_probe=0;},null,'выкл','off'],warn:[s=>{s.ovprobe={on:false,enabled:true,cal:{v1:'bad'},hosts:[]};},null,'калибровка: не прошла 1','calibration: failed 1'],nd:[s=>{delete ST(s).ovpn_probe;},null,'нет данных','no data']},
  sessions:{on:[s=>{s.ovpn_need={v1:{need:1,allowed:1,wait:[]},v2:{need:1,allowed:1,wait:[]}};},null,'нужно 1 / разрешено 1','need 1 / allowed 1'],
    warn:[s=>{s.ovpn_need={v1:{need:3,allowed:2,wait:['c2','c9']},v2:{need:3,allowed:2,wait:['c2','c9']}};},null,'нужно 3 / разрешено 2 · ждут: YouTube, c9','need 3 / allowed 2 · waiting: YouTube, c9','VPN-OWN-587'],
    off:[s=>{s.ovpn_need={};},null,'OpenVPN не несёт ни одной линии','OpenVPN carries no line'],nd:[null,null,'нет данных · по умолчанию 2','no data · default 2']},
  sessgap:{on:[s=>{ST(s).ovpn_session_gap=30;},null,'30 с после закрытия','30 s after the close','VPN-OWN-586'],off:[null,null,'выкл (0 с)','off (0 s)'],nd:[s=>{delete ST(s).ovpn_session_gap;},null,'нет данных','no data']},
  later:{on:[s=>{ST(s).ovpn_later_round=180;},null,'не чаще 1 входа за 180 с','at most 1 login per 180 s'],off:[null,null,'выкл','off'],nd:[s=>{delete ST(s).ovpn_later_round;},null,'нет данных','no data']},
  spare:{on:[s=>{s.stops=STOPS;},null,'вкл · по шагам правила ovpn_self_retry','on · by the steps of the rule ovpn_self_retry'],
    off:[s=>{s.stops={master:'on',on:[],off:['ovpn_self_retry']};},null,'вкл · сразу','on · at once',null,null,'on'],nd:[null,null,'нет данных','no data']},
  lanes:{on:[null,null,'2 · с OpenVPN 1','2 · on OpenVPN 1'],bad:[null,null,'· блокировка 1','· blocked 1','VPN-OWN-073',F8],off:[s=>{s.lanes=[];},null,'нет линий','no lanes'],nd:[s=>{s.mode='off';},null,'нет данных','no data']},
  provider:{on:[s=>{s.providers={primary:'nordvpn',reserve:'proton',state:'kept',code:'VPN-OWN-567',list:[{name:'proton',title:'Proton'}]};ST(s).provider_bridge=1;ST(s).provider_bridge_after=180;},null,'Proton: готов, поднят и отвечает · резерв как мост через 180 с','Proton: ready, up and answering · reserve as a bridge after 180 s'],
    off:[s=>{s.providers={primary:'nordvpn',reserve:null,state:'none',list:[]};},null,'не выбран','not chosen'],
    bad:[s=>{s.providers={primary:'nordvpn',reserve:'proton',state:'down',code:'VPN-OWN-565',list:[{name:'proton',title:'Proton'}]};},null,'Proton: не отвечает','Proton: does not answer','VPN-OWN-565',null,'warn'],  // a12-112 (owner 02.12): a chosen reserve that does not answer = amber (attention, the pair carries)
    warn:[s=>{s.providers={primary:'nordvpn',reserve:'proton',state:'carrying',bridge:true,code:'VPN-OWN-562',list:[{name:'proton',title:'Proton'}]};},null,'Proton: несёт трафик (как мост)','Proton: carries the traffic (as a bridge)','VPN-OWN-562',null,'on'],  // a12-112: the reserve carrying WORKS = green (+ the shield icon)
    nd:[null,null,'нет данных','no data']},
  outage:{on:[s=>{s.stops=STOPS;},null,'без интернета не дольше 180 с','no internet longer than 180 s'],off:[s=>{s.stops=STOPS;ST(s).bridge='off';},null,'выкл — мост выключен','off - the bridge is off'],nd:[null,null,'нет данных','no data']},
  offload:{on:[null,null,'выкл — проверено (каждые 30 с)','off - checked (every 30 s)'],bad:[s=>{s.mode='off';s.enable={code:'VPN-OWN-049'};},null,'было вкл при последней проверке — «Свой VPN» не включится','on at the last check - «Own VPN» will not start','VPN-OWN-049'],
    nd:[s=>{s.mode='off';},null,'нет данных — проверяется при включении','no data - checked when']},
  offload_on:{bad:[s=>{s.events.push([s.clock-30,'VPN-OWN-049','offload=1 when=tick confirm=1/3']);},null,'вкл — модуль возвращает управление GL','on - the module hands control back to GL','VPN-OWN-049'],
    on:[s=>{s.events.push([s.clock-900,'VPN-OWN-049','offload=1 when=tick confirm=1/3']);},null,'выкл — проверено','off - checked']},
  sessions_bad:{nd:[s=>{s.ovpn_need='x';},null,'нет данных','no data']},
  fw:{on:[s=>{s.fwcompat={state:'ok',relevant:true,banner:false,facts:{board:'glinet,mt3000-snand',firmware:'4.8.1'}};},null,'glinet,mt3000-snand · 4.8.1 — в списке проверенных','glinet,mt3000-snand · 4.8.1 - in the verified list'],
    bad:[s=>{s.fwcompat={state:'incompatible',code:'VPN-OWN-466',relevant:true,banner:true,facts:{board:'glinet,mt3000-snand',firmware:'4.13.0'}};},null,'нет в списке проверенных','not in the verified list','VPN-OWN-466'],
    warn:[s=>{s.fwcompat={state:'incompatible',relevant:false,banner:false,facts:{}};},null,'нет в списке проверенных','not in the verified list'],nd:[null,null,'нет данных','no data']},
  glui:{on:[null,null,'вкл — плашка и перехват кнопок VPN','on - the note and the VPN buttons caught'],off:[s=>{ST(s).gl_ui=0;},null,'выкл','off'],nd:[s=>{delete ST(s).gl_ui;},null,'нет данных','no data']},
  stick:{on:[s=>{ST(s).usb_logs=1;s.logs={setting:1,target:'usb',seen:5,pwr:'on'};s.stick={mode:'A',pin:1};},null,'проверена 5 с назад, автосон отключён · доверие A · PIN задан','checked 5 s ago, autosuspend off · trust A · PIN set'],
    off:[s=>{ST(s).usb_logs=0;},null,'выкл — журналы во внутренней памяти','off - logs in the internal memory'],
    bad:[s=>{ST(s).usb_logs=1;s.logs={setting:1,target:'usb',seen:200};},null,'флешка не отвечает 200 с','the stick does not answer for 200 s'],nd:[null,null,'нет данных','no data']},
  glog:{on:[null,null,'вкл · флеш 2 ч','on · flash 2 h'],off:[s=>{ST(s).glog=0;},null,'выкл','off'],warn:[s=>{s.glog={on:1,flash:{fresh:false}};},null,'запись на флеш стоит','the flash writer stalls'],nd:[s=>{delete ST(s).glog;},null,'нет данных','no data']},
  shadow:{on:[null,null,'вкл · хранить 7 дн.','on · keep 7 d'],off:[s=>{ST(s).shadow=0;},null,'выкл','off'],warn:[s=>{s.shadow={on:true,paused:3600};},null,'сама замолчала на час','paused itself for an hour','VPN-OWN-642'],nd:[s=>{delete ST(s).shadow;},null,'нет данных','no data']},
  news:{on:[s=>{s.news={on:true,n:0,due:false};ST(s).news_channel=0;},null,'вкл · стабильные','on · stable'],off:[s=>{s.news={on:false,n:0,due:false};},null,'выкл','off'],nd:[null,null,'нет данных','no data']},
  telegram:{on:[null,i=>{i.telegram_enabled=true;i.telegram_configured=true;i.telegram_what='loss';},'только пропажа интернета','only the internet losses'],
    off:[null,i=>{i.telegram_enabled=false;},'выкл','off'],warn:[null,i=>{i.telegram_enabled=true;i.telegram_configured=false;},'вкл, но бот не настроен','on, but the bot is not set up'],
    nd:[null,i=>{delete i.telegram_enabled;},'нет данных','no data']},
  netloss:{on:[s=>{s.netloss={day:0,week:2};},null,'записываются · за 24 часа 0 · за 7 дней 2','recorded · in 24 hours 0 · in 7 days 2'],warn:[s=>{s.netloss={day:1,week:3};},null,'за 24 часа 1','in 24 hours 1'],nd:[null,null,'нет данных','no data']},
  autopool:{on:[s=>{ST(s).autopool=1;s.clock=1000;s.autopool={on:1,max:3,last_refresh_ago:7200};},null,'вкл · 3 на город/протокол · обновлён 2 ч 0 мин назад','on · 3 per city/protocol · updated 2 h 0 min ago'],off:[s=>{ST(s).autopool=0;ST(s).nord_keys=0;},null,'выкл','off'],nd:[s=>{delete ST(s).autopool;delete ST(s).nord_keys;},null,'нет данных','no data']},  // integ -111: nordpool's status.autopool {on, max, ...} and the setting autopool
  errdb:{on:[null,null,'по запросу — ещё не понадобилась','on demand - not needed yet']},  // integ -111: errdb-final is in (ERRDB_DONE): on demand; the read states are page-side
  holdgl:{on:[s=>{ST(s).hold_gl=true;},null,'вкл — при возврате сеть ждёт VPN GL','on - on the return'],off:[null,null,'выкл','off'],nd:[s=>{delete ST(s).hold_gl;},null,'нет данных','no data']},
  test:{on:[null,null,'вкл — когда все серверы молчат','on - when no server answers'],off:[s=>{ST(s).test='off';},null,'выкл','off'],nd:[s=>{delete ST(s).test;},null,'нет данных','no data']},
  quality:{on:[s=>{ST(s).q_switch=1;},null,'вкл','on'],off:[null,null,'выкл','off'],nd:[s=>{delete ST(s).q_switch;},null,'нет данных','no data']},
  freeze:{on:[null,i=>{i.net_freeze_reboot=true;},'вкл','on'],off:[null,i=>{i.net_freeze_reboot=false;},'выкл','off'],nd:[null,i=>{delete i.net_freeze_reboot;},'нет данных','no data']},
};
const IDS=['own','bridge','probe','sessions','sessgap','later','spare','lanes','provider','outage','offload','fw','glui','stick','glog','shadow','news','telegram','netloss','autopool','errdb','holdgl','test','quality','freeze'];

(async()=>{
  // ---------- the source wiring ----------
  const shell=fs.readFileSync(path.join(ROOT,'router/ui/shell.js'),'utf8');
  assert((shell.match(/<div data-b="sh\.ind"><\/div>/g)||[]).length===2,'both views (Ф-5, Ф-1) carry the card');
  assert(/data-b="sh\.state"><\/div><div data-b="sh\.bandr"><\/div><\/section><div data-b="sh\.pair"><\/div>[\s\S]{0,120}<section class="card shind" data-g="ind"><div data-b="sh\.ind"><\/div><\/section>/.test(shell),'Ф-5 (a12-114 owner 03.12): the channel cards right under the state band, the indicators after them');
  assert(/<section class="card shgold" data-g="status" aria-live="polite"><div data-b="sh\.state"><\/div><\/section><section class="card shind"/.test(shell),'Ф-1: right under the state card');
  const build=fs.readFileSync(path.join(ROOT,'router/build_sidebar_ui.py'),'utf8');
  assert(/'indicators\.js'/.test(build)&&/indicators\.css/.test(build),'the generator ships the card and its stylesheet');
  const views=fs.readFileSync(path.join(ROOT,'router/ui/views.js'),'utf8');
  assert(/act==='indgo'\)\{e\.preventDefault\(\);indGo\(a\.dataset\.i\);return;\}/.test(views),'the click is wired');
  // the status twin field (the sessions «нужно N / разрешено M»)
  const py=fs.readFileSync(path.join(ROOT,'router/files/usr/lib/homensai-ov/py/ov_main.py'),'utf8'),lua=fs.readFileSync(path.join(ROOT,'router/files/usr/lib/homensai-ov/lua/ov_main.lua'),'utf8');
  assert(py.includes("'ovpn_need': _dict_or_none(ov_exec.read_json(self.r('ovpn-need.json')))")&&lua.includes("st.ovpn_need=type(ovneed)=='table' and ovneed[1]==nil and ovneed or json.null"),'status.ovpn_need in both twins');

  for(const lang of ['ru','en']){
    const ru=lang==='ru';
    // ---------- the home page keeps every former binding, in order ----------
    for(const view of ['f5','f1']){
      const P=page(lang);P.T.HV.view=view;const home=P.T.pages.home();
      for(const b of ['sh.nodata','banner','sh.state','sh.pair','sh.lanes','sh.events','sh.day','sh.trans','sh.lines','sh.ind'])assert(home.includes('data-b="'+b+'"'),lang+' '+view+' home binding '+b);
      if(view==='f5'){assert(home.includes('data-b="sh.bandr"'),lang+' f5 keeps the band right side');
        const at=k=>home.indexOf('data-b="'+k+'"');
        assert(at('sh.bandr')<at('sh.pair')&&at('sh.pair')<at('sh.ind')&&at('sh.ind')<at('sh.lanes')&&at('sh.lanes')<at('sh.day'),lang+' f5 order (a12-114 owner 03.12): band, pair, indicators, lanes, day');}
      else assert(home.indexOf('data-b="sh.state"')<home.indexOf('data-b="sh.ind"')&&home.indexOf('data-b="sh.ind"')<home.indexOf('data-b="sh.day"'),lang+' f1: under the state card');
    }
    // the other cards of «Главная» render the same as without the card (nothing moved into it, nothing lost)
    const P0=page(lang);
    for(const b of ['sh.state','sh.bandr','sh.pair','sh.lanes','sh.events','sh.day','sh.trans','sh.lines','sh.hlamps'])assert(P0.T.B[b]().length>20,lang+' '+b+' still renders');

    // ---------- the card: all items, the head, the summary, the note ----------
    const h=P0.T.B['sh.ind'](),c=chips(h);
    assert.deepStrictEqual([...c.order].sort(),[...IDS].sort(),lang+' every indicator is drawn once');
    assert(h.includes(ru?'Режимы и настройки':'Modes and settings'),lang+' the title');
    assert(/data-act="hq" data-h="own-indicators"/.test(h),lang+' the «?» of the card opens the Help topic own-indicators');
    assert(/data-ind-sum>[^<]*\d+ (вкл|on) · \d+ (выкл|off)/.test(h),lang+' the summary counts');
    assert(/role="list"/.test(h)&&(h.match(/role="listitem"/g)||[]).length===IDS.length,lang+' a list for the screen readers');
    if(!ru)for(const id of IDS)assert(!/[А-Яа-яЁё]/.test(c.out[id].text.replace(/«[^»]*»/g,'')),'en '+id+': no Cyrillic in the chip: '+c.out[id].text);
    else for(const id of IDS)assert(/[А-Яа-яЁё]/.test(c.out[id].text),'ru '+id+': Russian text');

    // ---------- every item: each state ----------
    let n=0;
    for(const key of Object.keys(CASES))for(const [st,cs] of Object.entries(CASES[key])){
      const id=key.split('_')[0],[ms,mi,tru,ten,code,base]=cs,want=cs[6]||st;
      const x=item(lang,id,ms,mi,base);
      assert.strictEqual(x.st,want,lang+' '+id+' '+st+': state '+x.st+' «'+x.text+'»');
      assert(new RegExp('data-lamp-state="'+LAMP[want]+'"').test(x.html),lang+' '+id+' '+st+': the lamp '+LAMP[want]);
      assert(x.text.includes(ru?tru:ten),lang+' '+id+' '+st+': «'+(ru?tru:ten)+'» in «'+x.text+'»');
      if(code){assert(new RegExp(code+' \\(005-015-\\d{3}\\) — .+').test(x.tip),lang+' '+id+' '+st+': the tooltip has the code with its numeric code and decoding: '+x.tip);
        if(want==='bad'||want==='warn')assert(x.text.includes(code+' (005-015-'),lang+' '+id+' '+st+': the problem chip shows its code');}
      if(want==='nd')assert(/ind-nd/.test(x.h.match(new RegExp('class="indc ind-\\w+" data-act="indgo" data-i="'+id+'"'))[0]),lang+' '+id+': dashed «no data» chip');
      assert(/\n(Где|Where): /.test(x.tip)||id==='errdb'||id==='offload'||id==='fw',lang+' '+id+' '+st+': the tooltip names the place');
      n++;
    }
    assert(n>=80,lang+' state cases '+n);
    // a code this build does not know yet (VPN-OWN-670 of feat/a12-111-stick-week) is never shown bare
    const nl=item(lang,'netloss',s=>{s.netloss={day:1,week:3};});
    assert(!/VPN-OWN-670/.test(nl.tip+nl.text)||/VPN-OWN-670 \(005-015-670\) — /.test(nl.tip),lang+' netloss: no bare code');

    // ---------- problems first, then the fixed order ----------
    // a12-112: a reserve that does not answer is amber now (the pair carries) - the red one here is the firmware not in the verified list
    const Pp=page(lang,s=>{s.fwcompat={state:'incompatible',code:'VPN-OWN-466',relevant:true,banner:true,facts:{}};s.ovpn_need={v1:{need:2,allowed:1,wait:['c3']}};});
    const ord=chips(Pp.T.B['sh.ind']()).order;
    assert.deepStrictEqual(ord.slice(0,2),['fw','sessions'],lang+' red first, then amber');
    assert.deepStrictEqual(ord.slice(2,5),['own','bridge','probe'],lang+' then the fixed order');
    // the summary names the problem
    assert(new RegExp('1 '+(ru?'проблема':'problem')+' · 1 '+(ru?'внимание':'attention')).test(Pp.T.B['sh.ind']()),lang+' summary with the problems');

    // ---------- no answer from the module: no invented value ----------
    const Pn=load({lang,ownUnread:true});Pn.T.HV.page='home';Pn.T.snap();
    const cn=chips(Pn.T.B['sh.ind']()).out;
    for(const id of ['own','bridge','probe','sessions','provider','fw','stick','glog','shadow','netloss','autopool'])assert.strictEqual(cn[id].st,'nd',lang+' no module answer: '+id+' = no data');

    // ---------- the click: the row of the setting, its help open; the code card; nothing is saved ----------
    for(const [id,sset,row] of [['bridge','mode','bridge'],['sessions','stops','ovpn_sess'],['glui','system','gl_ui'],['telegram','tg',null],['lanes','rules',null],['stick','stick',null],['spare','stops',null]]){
      const P=page(lang);const before=P.methods().length;
      P.T.HV.root={contains:()=>true,querySelectorAll:()=>[],querySelector:()=>null};
      try{P.T.onClick({target:{closest:()=>({dataset:{act:'indgo',i:id},tagName:'BUTTON',getAttribute(){return null;},setAttribute(){}})},preventDefault(){},stopPropagation(){}});}catch(e){/* the vm has no DOM for render(); the state below is what counts */}
      P.T.HV.root=null;
      assert.strictEqual(P.T.HV.page,'settings',lang+' '+id+': opens «Настройки»');
      assert.strictEqual(P.T.HV.sset,sset,lang+' '+id+': the sub-page '+sset);
      if(row){assert.strictEqual(P.T.HV.open['sh-'+row],true,lang+' '+id+': the row help is open');
        P.T.HV.page='settings';const html=P.T.pages.settings();assert(html.includes('data-row="'+row+'"'),lang+' '+id+': the row is on that sub-page');}
      await P.flush();
      assert.deepStrictEqual(P.methods().slice(before).filter(m=>!/^(ownvpn_status|ownvpn_view|ownvpn_state)$/.test(m)),[],lang+' '+id+': no write: '+P.methods().slice(before).join(','));
    }
  }

  // ---------- narrow screens: the CSS ----------
  const css=fs.readFileSync(CSS,'utf8'),own=fs.readFileSync(path.join(ROOT,'router/ui/indicators.css'),'utf8');
  assert(css.includes(own.split(/\r?\n/).filter(l=>l.startsWith('.hvx .indgrid'))[0]),'the shipped stylesheet carries indicators.css');
  assert(/\.hvx \.indgrid\{display:grid;grid-template-columns:repeat\(auto-fill,minmax\(min\(100%,233px\),1fr\)\)/.test(own),'auto-fill grid, never wider than the card');
  assert(/@media \(max-width:599px\)\{\.hvx \.indgrid\{grid-template-columns:repeat\(2,minmax\(0,1fr\)\)/.test(own),'two compact columns on a phone');
  assert(/@media \(max-width:299px\)\{\.hvx \.indgrid\{grid-template-columns:1fr\}\}/.test(own),'one column on a very narrow screen');
  assert(/\.hvx \.indc\{[^}]*min-width:0/.test(own)&&/\.hvx \.indcell\{min-width:0/.test(own)&&/overflow-wrap:anywhere/.test(own),'the chips shrink and wrap');
  for(const m of own.matchAll(/(?:^|[;{])(?:min-)?width:(\d+)px/g))assert(+m[1]<=390,'no fixed width over 390 px: '+m[0]);
  assert(!/white-space:nowrap/.test(own),'no nowrap text');
  console.log('test_a12111_indicators_ui OK');
})().catch(e=>{console.error(e);process.exit(1);});
