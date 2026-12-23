/* a12-111 rc2 (owner 01.12 ~17:15: «В интерфейсе это всё должно отображаться ... чтобы всё отображалось на главной странице: все включённые
   настройки — в виде индикаций»): the card «Режимы и настройки» of «Главная», right under the state band (Ф-5) / under the state card in the
   left column (Ф-1). One chip per mode / setting: a lamp + the name + the value. on = coloured lamp (green), off = grey, a problem = red
   (or amber for a warning), «нет данных» = grey with a dashed edge; every lamp blinks like the other status lamps (core.css hv-blink).
   Problems come first, the rest keep their fixed order. A click (Enter / Space too - the chip is a button) opens the place of the setting
   (Настройки › its sub-page, the row with its «?» help opened and marked; the help row links «Подробнее в помощи ›») or the code card /
   the Help topic when the item has no setting row. The tooltip (title) says the full value, the code with its numeric code and decoding
   and where the setting lives. One source: the snapshot of the information module (ovSt() = ownvpn_status, HV.inv = the product
   inventory, S0() = infoSnap) - nothing is read twice, nothing is invented: a value the router does not report is «нет данных».
   Keys still wired by parallel branches (read only when present): status.autopool / settings.nord_keys (fix/a12-111-nordkeys),
   status.netloss (feat/a12-111-stick-week), inventory telegram_what (feat/a12-111-tg-loss), ERRDB_DONE (feat/a12-111-errdb-final).
   The CSS is ui/indicators.css (its own file: easy merges). */
var IND={edbDone:false,edbHook:false};
/* ---------------- a12-112 (owner 02.12 13:50): ONE colour rule of the status + the icons of HOW the network goes ----------------
   «Всё, что работает, — зелёное; иконки показывают, что именно: мост, без моста (зачёркнутый мост) и т. д. Красный/жёлтый — только когда
   НЕ работает». The colour rule (the state band, the header lamps «Интернет» / «Свой VPN», the lamp of «Панель состояния», the cards):
     green = the LAN has the internet through a tunnel of the module - any carrier: the pair, the bridge, the reserve provider, a lane, during
             and after a transition (a server switch, the bridge start / way back, the move to the reserve and the return);
     amber = the internet is not confirmed yet in a short switch (connecting, the carrier silent with a ready reserve, the mode switching) OR
             the internet works but the owner should look soon: ST_ATTN below;
     red   = no internet: all servers dead / the held country / the return block / no WAN / the mode unknown (the kill switch holds), or an
             error that needs an action;
     grey  = off / no data.
   Never the colour alone: every lamp has its words, the icons have an aria-label and a title. */
var ST_ATTN=[['VPN-OWN-255','мост работает, но бюджет мостов исчерпан — линия мигает','the bridge works, but the bridge budget is spent - the line flaps'],
  ['VPN-OWN-565','резервный провайдер выбран, но не отвечает','the reserve provider is chosen but does not answer'],
  ['VPN-OWN-571','резервный провайдер выбран, но запускать нечего','the reserve provider is chosen, but there is nothing to run'],
  ['VPN-OWN-587','сессий OpenVPN нужно больше, чем разрешено — линии ждут','more OpenVPN sessions are needed than allowed - lines wait']];
var ST_ICON={
  bridge:['мост несёт трафик','the bridge carries the traffic','<path d="M2 15h20M3 15q9-11 18 0M7 15v5M17 15v5M12 9.6V15"/>'],
  nobridge:['мост выключен — строгий режим','the bridge is off - the strict mode','<path d="M2 15h20M3 15q9-11 18 0M7 15v5M17 15v5"/><path d="M3 3l18 18"/>'],
  reserve:['резервный провайдер несёт трафик','the reserve provider carries the traffic','<path d="M12 3l7 3v5c0 4.6-3 8-7 10-4-2-7-5.4-7-10V6z"/><path d="M9 12l2 2 4-4"/>'],
  'switch':['идёт переход','a transition is in progress','<path d="M4 8h15M16 5l3 3-3 3M20 16H5M8 13l-3 3 3 3"/>'],
  lane:['линии несут трафик','the lanes carry the traffic','<path d="M5 3v18M19 3v18M12 4v3M12 10.5v3M12 17v3"/>'],
  lock:['защита держит: наружу мимо VPN ничего не выходит','the protection holds: nothing leaves outside the VPN','<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>'],
  wg:['протокол WireGuard','the WireGuard protocol','WG'],
  ovpn:['протокол OpenVPN','the OpenVPN protocol','OVPN']};
/* one icon: k = 'bridge' | … | ['lane', count]; the protocols are short words, the others line drawings in currentColor */
function stIcon(k){var n=null;if(Array.isArray(k)){n=k[1];k=k[0];}var x=ST_ICON[k];if(!x)return '';
  var lab=t(x[0],x[1])+(n!=null?': '+n:''),txt=k==='wg'||k==='ovpn';
  return '<span class="sti sti-'+k+'" role="img" aria-label="'+esc(lab)+'" title="'+esc(lab)+'" data-sti="'+k+'">'+(txt?x[2]:'<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false">'+x[2]+'</svg>')+(n!=null?'<b>'+esc(String(n))+'</b>':'')+'</span>';}
function stIcons(list,cls){return Array.isArray(list)&&list.length?'<span class="stis'+(cls?' '+cls:'')+'" data-stis>'+list.map(stIcon).join('')+'</span>':'';}
var ST_RANK={n:0,g:1,y:2,r:3};

/* the settings sub-page of every data-table section (shell.js ssetMode: 1, 2, 3, 5; ssetStops: 4; ssetTg: 6; ssetSystem: 7) */
var IND_SSET={1:'mode',2:'mode',3:'mode',4:'stops',5:'mode',6:'tg',7:'system'};
var IND_RANK={bad:0,warn:1};
var IND_LAMP={on:'g',off:'n',warn:'y',bad:'r',nd:'n'};
function indObj(v){return v&&typeof v==='object'&&!Array.isArray(v)?v:null;}
function indNum(v){return typeof v==='number'&&isFinite(v)?v:null;}
function indOn(v){return v===true||v===1||v==='1'||v==='on'?true:v===false||v===0||v==='0'||v==='off'?false:null;}
function indSec(n){n=Math.round(n);return n%60===0&&n>=600?n/60+t(' мин',' min'):n+t(' с',' s');}
function indRow(id){return typeof SETTINGS_TABLE!=='undefined'?SETTINGS_TABLE.filter(function(r){return r.id===id;})[0]||null:null;}
function indWhere(go){
  if(!go)return '';
  if(go.code)return t('Код: ','Code: ')+codeText(go.code);
  if(go.help||go.route)return t('Помощь','Help')+(go.route==='codes'?' › '+t('Коды ошибок','Error codes'):'');
  var row=go.row?indRow(go.row):null,sset=go.sset||(row?IND_SSET[row.sec]:null);if(!sset)return '';
  return t('Настройки','Settings')+' › '+(typeof ssetName==='function'?ssetName(sset):sset)+(row?' › «'+t(row.label[0],row.label[1])+'»':'');
}
/* a code is shown only when this build knows it (a code of a branch not merged yet - e.g. VPN-OWN-670 / 677 - is left out, never a bare number) */
function indCode(c){return codeOk(c)&&(!/^VPN-OWN-\d{3}$/.test(c)||(typeof OV_TITLES!=='undefined'&&!!OV_TITLES[c]))?c:null;}
var IND_LIVE=['own','bridge','sessions','lanes','provider','offload','probe','netloss'];
function indMk(id,label,st,val,o){o=o||{};return {id:id,label:label,st:st,val:val,code:o.code?indCode(o.code):null,tip:o.tip||'',go:o.go&&o.go.code&&!indCode(o.go.code)?null:o.go||null,icon:o.icon||null};}
/* ---------- the items (each reads the one snapshot; unknown = 'nd') ---------- */
function indItems(){
  var s=(typeof ovSt==='function'&&ovSt())||null,set=indObj(s&&s.settings)||{},inv=indObj((HV.inv||{}).settings)||{},snap=S0(),nd=t('нет данных','no data'),out=[],I=function(x){out.push(x);};
  var has=function(k){return Object.prototype.hasOwnProperty.call(set,k);};
  var core=typeof ovState==='function'?ovState():null,bridge=core&&core.pair&&core.pair.bridge;
  var bridgeOn=core?(bridge&&bridge.on):indOn(set.bridge),carrying=core?(!ovStale()&&bridge&&bridge.active&&core.internet&&core.internet.lan==='up'):s&&s.bridge;
  var stops=indObj(s&&s.stops),ruleOn=function(id){if(!stops)return null;if(Array.isArray(stops.off)&&stops.off.indexOf(id)>=0)return false;if(Array.isArray(stops.on)&&stops.on.indexOf(id)>=0)return true;return null;};
  var evs=core?ovEvents(false):s&&Array.isArray(s.events)?s.events:[],lastEv=function(code){for(var i=evs.length-1;i>=0;i--)if(Array.isArray(evs[i])&&evs[i][1]===code)return evs[i];return null;};
  /* 1. «Свой VPN» */
  var mode=core?(ovStale()?null:(core.mode||{}).raw):s?s.mode:null;
  I(indMk('own',[t('Свой VPN','Own VPN')],mode==='on'?'on':mode==='off'?'off':mode==='enabling'||mode==='restoring'?'warn':'nd',
    mode==='on'?t('вкл — туннели ведёт модуль','on - the module runs the tunnels'):mode==='off'?t('выкл — VPN ведёт GL','off - GL runs VPN'):mode==='enabling'?t('включается','switching on'):mode==='restoring'?t('возврат к GL','back to GL'):nd,
    {go:{row:'mode'},code:mode==='enabling'?'VPN-OWN-135':mode==='restoring'?'VPN-OWN-163':null}));
  /* 2. the bridge: on = the usual mode, off = the maximum protection (strict) */
  I(indMk('bridge',[t('Мост','Bridge')],bridgeOn===true?'on':bridgeOn===false?'off':'nd',
    bridgeOn===true?t('вкл — обычный режим','on - the usual mode')+(carrying?t(' · сейчас несёт трафик',' · carrying now'):''):bridgeOn===false?t('выкл — максимальная защита','off - the maximum protection'):nd,
    {go:{row:'bridge'},code:carrying?'VPN-OWN-175':null,icon:bridgeOn===false?'nobridge':carrying?'bridge':null,tip:t('Вкл: в паузах OpenVPN интернет идёт через WireGuard. Выкл: строго, сеть ждёт без интернета, пока не поднимется свой протокол.','On: in the OpenVPN gaps the internet goes through WireGuard. Off: strict, the network waits without internet until its own protocol is up.')}));
  /* 3. the OpenVPN probe without a login (every N s, the calibration per profile) */
  var pr=indObj(s&&s.ovprobe),prOn=indOn(set.ovpn_probe),cal=indObj(pr&&pr.cal)||{},cv=Object.keys(cal).map(function(k){return cal[k];}),cOk=cv.filter(function(x){return x==='ok';}).length,cBad=cv.filter(function(x){return x==='bad';}).length;
  var every=indNum(set.ovpn_probe_every);
  I(indMk('probe',[t('Проба OpenVPN без входа','OpenVPN probe without a login')],prOn===false?'off':prOn===true?(cBad?'warn':'on'):'nd',
    prOn===false?t('выкл','off'):prOn===true?t('вкл','on')+(every?t(' · каждые ',' · every ')+indSec(every):'')+' · '+t('калибровка: ','calibration: ')+(cv.length?(cOk?'ok '+cOk:'')+(cOk&&cBad?' / ':'')+(cBad?t('не прошла ','failed ')+cBad:''):t('ещё нет','not yet')):nd,
    {go:{row:'ovpn_probe'},tip:cBad?t('Профили с неудачной калибровкой перебираются как раньше, входом в аккаунт.','The profiles whose calibration failed are walked as before, by a login.'):''}));
  /* 4. the OpenVPN sessions of an account: need N / allowed M (VPN-OWN-587) - status.ovpn_need (a12-111 indicators: + the status field) */
  var need=s&&Object.prototype.hasOwnProperty.call(s,'ovpn_need')?s.ovpn_need:undefined,sdef=indNum(set.ovpn_sessions_default),acc={},worst=null;
  if(indObj(need))Object.keys(need).forEach(function(k){var x=indObj(need[k]);if(!x||indNum(x.need)==null||indNum(x.allowed)==null)return;var key=x.need+'/'+x.allowed+'/'+(Array.isArray(x.wait)?x.wait.join(','):'');acc[key]=x;
    if(!worst||x.need-x.allowed>worst.need-worst.allowed)worst=x;});
  /* the waiting lines by their names (the lanes card names; the pair = «Основная пара»), the channel id when the name is not known */
  var lnm={};if(snap&&snap.lanes&&Array.isArray(snap.lanes.list))snap.lanes.list.forEach(function(l){lnm[l.id]=l.name;});
  if(s&&Array.isArray(s.channels))s.channels.forEach(function(c){if(c&&c.role==='pair'&&c.channel)lnm[c.channel]=t('Основная пара','Main pair');});
  var over=worst&&worst.need>worst.allowed,wl=over&&Array.isArray(worst.wait)?worst.wait.filter(function(w){return typeof w==='string';}).map(function(w){return lnm[w]||w;}):[];
  I(indMk('sessions',[t('Сессии OpenVPN','OpenVPN sessions')],worst?(over?'warn':'on'):!indObj(need)?'nd':'off',
    worst?t('нужно ','need ')+worst.need+t(' / разрешено ',' / allowed ')+worst.allowed+(over&&wl.length?t(' · ждут: ',' · waiting: ')+wl.join(', '):'')+(Object.keys(acc).length>1?t(' (худший из аккаунтов)',' (the worst account)'):''):
      !indObj(need)?nd+(sdef?t(' · по умолчанию ',' · default ')+sdef:''):t('OpenVPN не несёт ни одной линии','OpenVPN carries no line')+(sdef?t(' · по умолчанию ',' · default ')+sdef:''),
    {go:{row:'ovpn_sess'},code:over?'VPN-OWN-587':null}));
  /* 5. the pause after the close of a session (VPN-OWN-586) */
  var sg=indNum(set.ovpn_session_gap);
  I(indMk('sessgap',[t('Пауза сеанса OpenVPN','OpenVPN session pause')],sg==null?'nd':sg>0?'on':'off',sg==null?nd:sg>0?indSec(sg)+t(' после закрытия',' after the close'):t('выкл (0 с)','off (0 s)'),
    {go:{row:'ovpn_session_gap'},tip:codeText('VPN-OWN-586')}));
  /* 6. the later round of OpenVPN logins */
  var lr=indNum(set.ovpn_later_round);
  I(indMk('later',[t('Поздний круг OpenVPN','OpenVPN later round')],lr==null?'nd':lr>0?'on':'off',lr==null?nd:lr>0?t('не чаще 1 входа за ','at most 1 login per ')+indSec(lr):t('выкл','off'),{go:{row:'ovpn_later'}}));
  /* 7. the repair of a dead spare OpenVPN member of a healthy lane (always on since -111, paced by the rule ovpn_self_retry) */
  var sr=ruleOn('ovpn_self_retry');
  I(indMk('spare',[t('Ремонт запасного линии','Lane spare repair')],sr==null?'nd':'on',sr==null?nd:sr?t('вкл · по шагам правила ovpn_self_retry','on · by the steps of the rule ovpn_self_retry'):t('вкл · сразу (правило ovpn_self_retry выкл)','on · at once (the rule ovpn_self_retry off)'),
    {go:{sset:'stops',sel:'[data-stop="ovpn_self_retry"]'},tip:t('Мёртвый запасной OpenVPN у работающей линии поднимается снова (VPN-OWN-585 — последние строки процесса в журнале).','A dead spare OpenVPN of a working lane is brought up again (VPN-OWN-585 - the last lines of the process in the journal).')}));
  /* 8. the lanes: how many, how many on OpenVPN */
  var ln=snap&&snap.lanes&&Array.isArray(snap.lanes.list)?snap.lanes:null;
  if(ln){var tot=ln.list.length,lo=ln.list.filter(function(l){return l.proto==='OpenVPN';}).length,c=ln.cnt||{};
    I(indMk('lanes',[t('Линии','Lanes')],!tot?'off':c.dead?'bad':c.sw?'warn':'on',!tot?t('нет линий','no lanes'):tot+t(' · с OpenVPN ',' · on OpenVPN ')+lo+(c.off?t(' · выкл ',' · off ')+c.off:'')+(c.dead?t(' · блокировка ',' · blocked ')+c.dead:''),
      {go:{sset:'rules'},code:c.dead?'VPN-OWN-073':null}));}
  else I(indMk('lanes',[t('Линии','Lanes')],'nd',nd,{go:{sset:'rules'}}));
  /* 9. the reserve provider (status.providers: ov_servers.providers_view) */
  var pv=indObj(s&&s.providers),pst=pv?pv.state:null,pname=pv&&pv.reserve?((Array.isArray(pv.list)?pv.list:[]).filter(function(x){return x&&x.name===pv.reserve;}).map(function(x){return x.title;})[0]||pv.reserve):null;
  var PST={none:['off','не выбран','not chosen'],empty:['warn','выбран, но запускать нечего','chosen, nothing to run'],off:['off','выкл','off'],ready:['on','готов','ready'],
    starting:['warn','поднимается','starting'],kept:['on','готов, поднят и отвечает','ready, up and answering'],down:['warn','не отвечает','does not answer'],carrying:['on','несёт трафик','carries the traffic']};
  /* a12-112 (owner 02.12): the reserve carrying the network WORKS = green (the shield icon on the band); a chosen reserve that does not answer is
     amber (attention: the pair still carries) - red stays for «no internet» (the band: VPN-OWN-055 / 566) */
  var pb=pst&&PST[pst]?PST[pst]:null,pbr=indOn(set.provider_bridge),pba=indNum(set.provider_bridge_after);
  I(indMk('provider',[t('Резервный провайдер','Reserve provider')],pb?pb[0]:'nd',pb?(pname?pname+': ':'')+t(pb[1],pb[2])+(pst==='carrying'&&pv.bridge?t(' (как мост)',' (as a bridge)'):'')+
      (pst!=='none'&&pst!=='off'&&pbr===true&&bridgeOn===true&&pba?t(' · резерв как мост через ',' · reserve as a bridge after ')+indSec(pba):''):nd,
    {go:{row:'provider_failover'},code:pv&&codeOk(pv.code)?pv.code:null,icon:pst==='carrying'?'reserve':null}));
  /* 10. the outage guard (bridge on, the rule outage_max) */
  var om=indNum(set.outage_max),og=ruleOn('outage_max');
  I(indMk('outage',[t('Защита от простоя','Outage guard')],om==null||bridgeOn==null||og==null?'nd':bridgeOn&&og?'on':'off',
    om==null||bridgeOn==null||og==null?nd:!bridgeOn?t('выкл — мост выключен','off - the bridge is off'):!og?t('выкл (правило выключено)','off (the rule is off)'):t('без интернета не дольше ',' no internet longer than ')+indSec(om),{go:{row:'outage_max'}}));
  /* 11. GL acceleration (flow offload / MediaTek HNAT) - the module gate refuses it (VPN-OWN-049); checked every 30 s while the mode is on */
  var en=indObj(s&&s.enable),e49=lastEv('VPN-OWN-049'),clk=typeof ovState==='function'&&ovState()?indNum(ovState().meta.made_at):indNum(s&&s.clock),fresh49=!!e49&&clk!=null&&indNum(e49[0])!=null&&clk-e49[0]>=0&&clk-e49[0]<=120;
  var bad49=mode==='on'?fresh49:(en&&en.code==='VPN-OWN-049')||!!e49;
  I(indMk('offload',[t('Ускорение GL (offload / HNAT)','GL acceleration (offload / HNAT)')],bad49?'bad':mode==='on'?'on':'nd',
    bad49?(mode==='on'?t('вкл — модуль возвращает управление GL','on - the module hands control back to GL'):t('было вкл при последней проверке — «Свой VPN» не включится','on at the last check - «Own VPN» will not start')):
      mode==='on'?t('выкл — проверено (каждые 30 с)','off - checked (every 30 s)'):nd+t(' — проверяется при включении «Свой VPN»',' - checked when «Own VPN» starts'),
    {go:{code:'VPN-OWN-049'},code:bad49?'VPN-OWN-049':null,tip:t('Должно быть выключено: flow offloading и аппаратное ускорение MediaTek HNAT обходят правила модуля. shortcut-fe модуль сейчас не проверяет.','Must be off: flow offloading and MediaTek hardware acceleration (HNAT) bypass the module rules. shortcut-fe is not checked by the module now.')}));
  /* 12. the router model / firmware in the verified list (status.fwcompat) */
  var fw=indObj(s&&s.fwcompat),fp=indObj(fw&&fw.facts)||{},fwd=[fp.board,fp.firmware].filter(function(x){return typeof x==='string'&&x;}).join(' · ');
  I(indMk('fw',[t('Роутер и прошивка','Router and firmware')],!fw?'nd':fw.state==='incompatible'?(fw.banner?'bad':'warn'):'on',
    !fw?nd:(fwd?fwd+t(' — ',' - '):'')+(fw.state==='incompatible'?t('нет в списке проверенных','not in the verified list'):fw.state==='changed-ok'?t('прошивка сменилась, в списке','the firmware changed, in the list'):t('в списке проверенных','in the verified list')),
    {go:{help:'own-firmware-upgrade'},code:fw&&fw.state==='incompatible'?(codeOk(fw.code)?fw.code:'VPN-OWN-466'):null}));
  /* 13. the note in the GL admin pages */
  var gu=indOn(set.gl_ui);
  I(indMk('glui',[t('Вставка в админку GL','The note in the GL admin')],gu==null?'nd':gu?'on':'off',gu==null?nd:gu?t('вкл — плашка и перехват кнопок VPN','on - the note and the VPN buttons caught'):t('выкл','off'),{go:{row:'gl_ui'}}));
  /* 14. the USB stick: plugged in / writes / trust / PIN */
  var ul=s&&has('usb_logs')?String(set.usb_logs):null,stk=indObj(s&&s.stick)||{},ux=typeof usbLamp==='function'&&s?usbLamp():null;
  I(indMk('stick',[t('Флешка','USB stick')],ul==null?'nd':ul==='0'?'off':ux?{g:'on',y:'warn',r:'bad'}[ux[0]]||'off':'nd',
    ul==null?nd:ul==='0'?t('выкл — журналы во внутренней памяти','off - logs in the internal memory'):(ux?ux[1]:nd)+(stk.mode?t(' · доверие ',' · trust ')+stk.mode:'')+(stk.pin===1?t(' · PIN задан',' · PIN set'):stk.pin===0?t(' · без PIN',' · no PIN'):''),
    {go:{sset:'stick'}}));
  /* 15. the state journal glog */
  var gl=indOn(set.glog),gv=indObj(s&&s.glog),gf=indObj(gv&&gv.flash),gfm=indNum(set.glog_flash);
  I(indMk('glog',[t('Журнал состояний','State journal')],gl==null?'nd':!gl?'off':gfm&&gf&&gf.fresh===false?'warn':'on',
    gl==null?nd:!gl?t('выкл','off'):t('вкл','on')+(gfm===0?t(' · только RAM',' · RAM only'):indNum(set.glog_flash_hours)?t(' · флеш ',' · flash ')+set.glog_flash_hours+t(' ч',' h'):'')+(gfm&&gf&&gf.fresh===false?t(' · запись на флеш стоит',' · the flash writer stalls'):''),
    {go:{row:'glog'}}));
  /* 16. the detector science shadow */
  var sh=indObj(s&&s.shadow),shOn=sh?indOn(sh.on):indOn(set.shadow);
  I(indMk('shadow',[t('Научная тень','Science shadow')],shOn==null?'nd':!shOn?'off':sh&&sh.paused?'warn':'on',
    shOn==null?nd:!shOn?t('выкл','off'):sh&&sh.paused?t('вкл · сама замолчала на час','on · paused itself for an hour'):t('вкл · хранить ','on · keep ')+(indNum(set.shadow_days)||7)+t(' дн.',' d'),{go:{row:'shadow'},code:sh&&sh.paused?'VPN-OWN-642':null}));
  /* 17. the news line and the update check */
  var nw=indObj(s&&s.news),nOn=nw?indOn(nw.on):indOn(set.news),nch=indNum(set.news_channel);
  I(indMk('news',[t('Новости и обновления','News and updates')],nOn==null?'nd':nOn?'on':'off',nOn==null?nd:nOn?t('вкл','on')+(nch===1?t(' · стабильные + альфа',' · stable + alpha'):nch===0?t(' · стабильные',' · stable'):''):t('выкл','off'),{go:{row:'news'}}));
  /* 18. Telegram (the product inventory: enabled, configured, what = all | loss) */
  var tgOn=typeof inv.telegram_enabled==='boolean'?inv.telegram_enabled:null,tw=inv.telegram_what;
  I(indMk('telegram',['Telegram'],tgOn==null?'nd':!tgOn?'off':inv.telegram_configured===false?'warn':'on',
    tgOn==null?nd:!tgOn?t('выкл','off'):inv.telegram_configured===false?t('вкл, но бот не настроен','on, but the bot is not set up'):tw==='loss'?t('только пропажа интернета','only the internet losses'):tw==='errors'?t('только ошибки','only errors'):tw==='reliability'?t('надёжность (кратко)','reliability (brief)'):tw==='normal'?t('обычный','normal'):tw==='all'?t('все сообщения','all messages'):t('вкл · что присылать: нет данных','on · what to send: no data'),
    {go:{sset:'tg'}}));
  /* 19. the internet losses recorded (status.netloss - the module side of feat/a12-111-stick-week) */
  var nl=indObj(s&&s.netloss),nday=nl?indNum(nl.day):null,nwk=nl?indNum(nl.week):null;
  I(indMk('netloss',[t('Пропажи интернета: запись','Internet losses: recording')],!nl?'nd':nday?'warn':'on',
    !nl?nd:t('записываются','recorded')+(nday!=null?t(' · за 24 часа ',' · in 24 hours ')+nday:'')+(nwk!=null?t(' · за 7 дней ',' · in 7 days ')+(nl.week_part===true?t('не меньше ','at least '):'')+nwk:''),{go:{sset:'stick'},code:nday?'VPN-OWN-670':null}));
  /* 20. the provider autopool (integ -111: fix/a12-111-nordpool status.autopool {on, max, last_refresh_ago, ...} + the setting autopool;
     the older shape {per, t} and settings.nord_keys stay the fallbacks) */
  var ap=indObj(s&&s.autopool),apSet=indOn(set.autopool)!=null?indOn(set.autopool):indOn(set.nord_keys),apOn=ap&&indOn(ap.on)!=null?indOn(ap.on):apSet;
  var apPer=ap?(indNum(ap.per)!=null?indNum(ap.per):indNum(ap.max)):null,apAgo=ap?indNum(ap.last_refresh_ago):null,apClk=indNum(s&&s.clock);
  var apT=ap?(indNum(ap.t)!=null?indNum(ap.t):apAgo!=null&&apClk!=null?apClk-apAgo:null):null;
  I(indMk('autopool',[t('Автопул провайдера','Provider autopool')],apOn==null?'nd':apOn?'on':'off',
    apOn==null?nd:!apOn?t('выкл','off'):t('вкл','on')+(apPer!=null?' · '+apPer+t(' на город/протокол',' per city/protocol'):'')+(apAgo!=null?t(' · обновлён ',' · updated ')+secs(apAgo*10)+t(' назад',' ago'):apT?t(' · обновлён ',' · updated ')+fmtTime(apT):''),
    {go:indRow('autopool')?{row:'autopool'}:indRow('nord_keys')?{row:'nord_keys'}:{sset:'servers'}}));
  /* 21. the error database: read on demand (feat/a12-111-errdb-final) or at the page start */
  var dem=typeof ERRDB_DONE!=='undefined',db=typeof ERRDB!=='undefined'?ERRDB:null,dbn=db&&db.x?Object.keys(db.x).length:0,ld=typeof ERRDB_LOAD!=='undefined'?ERRDB_LOAD:null;
  if(ld&&!IND.edbHook&&typeof ld.then==='function'){IND.edbHook=true;ld.then(function(){IND.edbDone=true;},function(){IND.edbDone=true;});}
  I(indMk('errdb',[t('База ошибок','Error database')],dbn?'on':db||(ld&&IND.edbDone)?'bad':ld?'warn':dem?'on':'nd',
    dbn?t('прочитана · ','read · ')+dbn+t(' кодов',' codes'):db||(ld&&IND.edbDone)?t('файл не прочитан — коды без цифр','the file is not read - codes without numbers'):ld?t('читается…','reading…'):dem?t('по запросу — ещё не понадобилась','on demand - not needed yet'):nd,
    {go:{route:'codes'},code:(db&&!dbn)||(ld&&IND.edbDone&&!db)?'VPN-OWN-677':null}));
  /* 22-25: the other switches of the golden rule that change the behaviour */
  var hg=indOn(set.hold_gl);
  I(indMk('holdgl',[t('Блокировка до VPN GL','Block until GL\'s VPN')],hg==null?'nd':hg?'on':'off',hg==null?nd:hg?t('вкл — при возврате сеть ждёт VPN GL','on - on the return the network waits for GL\'s VPN'):t('выкл','off'),{go:{row:'hold_gl'}}));
  var ts=indOn(set.test);
  I(indMk('test',[t('Непрерывная проверка','Continuous check')],ts==null?'nd':ts?'on':'off',ts==null?nd:ts?t('вкл — когда все серверы молчат','on - when no server answers'):t('выкл','off'),{go:{row:'test'}}));
  var qs=indOn(set.q_switch);
  I(indMk('quality',[t('Смена сервера по качеству','Server change by quality')],qs==null?'nd':qs?'on':'off',qs==null?nd:qs?t('вкл','on'):t('выкл','off'),{go:{row:'q_switch'}}));
  var nf=typeof inv.net_freeze_reboot==='boolean'?inv.net_freeze_reboot:null;
  I(indMk('freeze',[t('Перезагрузка при зависании','Reboot on a hang')],nf==null?'nd':nf?'on':'off',nf==null?nd:nf?t('вкл','on'):t('выкл','off'),{go:{row:'net_freeze'}}));
  /* a13-152 «единое ядро»: the core itself - how old it is, its number, its self-check */
  if(core){var cb=ovCoreBad();I(indMk('core',[t('Ядро данных','Data core')],ovStale()?'bad':cb.length?'warn':'on',ovCoreLine(),{go:{row:'mode'},code:cb.length?'VPN-OWN-716':null,
    tip:t('Все страницы, плашки и Telegram читают одно состояние, которое роутер собирает раз в 10 секунд.','Every page, tile and Telegram read one state the router builds every 10 seconds.')}));}
  /* ... and a tile that says what WORKS now is never green on an old state */
  if(core&&ovStale())out.forEach(function(x){if(IND_LIVE.indexOf(x.id)>=0&&x.st!=='off'){x.st='nd';x.code=null;x.icon=null;x.val=nd+t(' — состояние старое',' - the state is old');}});
  /* problems first (owner 29.11), the rest in the fixed order */
  return out.map(function(x,i){x.i=i;return x;}).sort(function(a,b){var ra=IND_RANK[a.st]!=null?IND_RANK[a.st]:2,rb=IND_RANK[b.st]!=null?IND_RANK[b.st]:2;return ra-rb||a.i-b.i;});
}
var IND_WORD={on:['вкл','on'],off:['выкл','off'],warn:['внимание','attention'],bad:['проблема','problem'],nd:['нет данных','no data']};
function indChip(x){
  var lab=x.label[0],w=IND_WORD[x.st],where=indWhere(x.go);
  var tip=[lab+': '+x.val,x.code?codeText(x.code):'',x.tip,where?t('Где: ','Where: ')+where:''].filter(Boolean).join('\n');
  return '<button type="button" class="indc ind-'+x.st+'" data-act="indgo" data-i="'+esc(x.id)+'" data-ind="'+esc(x.id)+'" data-ind-st="'+x.st+'" title="'+esc(tip)+'" aria-label="'+esc(lab+': '+x.val+' ('+t(w[0],w[1])+')'+(where?'. '+where:''))+'">'+
    lampI(IND_LAMP[x.st])+'<span class="indt"><b>'+esc(lab)+(x.icon?' '+stIcons([x.icon]):'')+'</b><span class="indv">'+esc(x.val)+'</span>'+(x.code&&(x.st==='bad'||x.st==='warn')?'<span class="indcode mono">'+esc(x.code)+(codeNum(x.code)?' ('+esc(codeNum(x.code))+')':'')+'</span>':'')+'</span></button>';
}
function indHTML(){
  var items=indItems(),n=indCount(items);
  var sum=[n.bad?lhPl(n.bad,'проблема','проблемы','проблем','problem','problems'):'',n.warn?n.warn+' '+t('внимание','attention'):'',n.on+' '+t('вкл','on'),n.off+' '+t('выкл','off'),n.nd?n.nd+' '+t('нет данных','no data'):''].filter(Boolean).join(' · ');
  return '<div class="indhead"><div class="lbl">'+t('Режимы и настройки','Modes and settings')+' '+hq('own-indicators',t('Режимы и настройки','Modes and settings'))+'</div><span class="tiny mute" data-ind-sum>'+esc(sum)+'</span></div>'+
    '<div class="indgrid" role="list" aria-label="'+esc(t('Режимы и настройки','Modes and settings'))+'">'+items.map(function(x){return '<div role="listitem" class="indcell">'+indChip(x)+'</div>';}).join('')+'</div>'+
    '<p class="tiny mute indnote">'+t('Нажмите индикатор — откроется место этой настройки с её пояснением. Зелёный — работает или включено (мост, резерв, переходы и возвраты тоже зелёные, пока интернет есть), жёлтый — интернет есть, но скоро нужно ваше внимание, красный — нет интернета или ошибка, нужна ваша помощь, серый — выключено, пунктир — роутер не сообщил. Значки: ','Press an indicator to open the place of the setting with its explanation. Green - works or on (the bridge, the reserve, transitions and returns are green too while the internet works), amber - the internet works but needs your attention soon, red - no internet or an error that needs your action, grey - off, dashed - the router did not report it. Icons: ')+
      stIcons(['bridge'])+' '+t('мост','bridge')+', '+stIcons(['nobridge'])+' '+t('мост выключен (строгий режим)','bridge off (strict)')+', '+stIcons(['reserve'])+' '+t('резервный провайдер','reserve provider')+', '+stIcons(['switch'])+' '+t('переход','transition')+', '+stIcons(['lane'])+' '+t('линии','lanes')+', '+stIcons(['lock'])+' '+t('защита держит','the protection holds')+', '+stIcons(['wg'])+' / '+stIcons(['ovpn'])+' '+t('протокол.','protocol.')+'</p>';
}
/* the click: the setting's row (its help opened, the row marked), the code card or the Help topic */
function indGo(id){
  var x=indItems().filter(function(i){return i.id===id;})[0],g=x&&x.go;if(!g)return;
  if(g.code){showCode(g.code,null);return;}
  if(g.help){helpDo('topic',g.help,null);return;}
  if(g.route){openHelp(g.route);return;}
  var row=g.row?indRow(g.row):null,sset=g.sset||(row?IND_SSET[row.sec]:null);if(!sset)return;
  go(function(){HV.page='settings';HV.sset=sset;if(row)HV.open['sh-'+row.id]=true;});setHash();
  var sel=row?'[data-row="'+row.id+'"]':g.sel;if(!sel||typeof setTimeout!=='function')return;
  setTimeout(function(){var el=HV.root&&$(sel,HV.root);if(!el)return;if(el.scrollIntoView)el.scrollIntoView({block:'center'});if(el.classList)el.classList.add('indhit');},0);
}
B['sh.ind']=indHTML;

/* ---------------- the page «Панель состояния» (owner 01.12 ~18:00, after the screenshots of the card: «нормально» + a menu item) ----------------
   The menu item right after «Главная» (with the lamp of the worst indicator) opens one full-width page: the summary of the whole system
   (the state band, the counts of problems / attention / on / off / no data), the lamps of the channels (the pair: carrier and reserve; each
   lane: one lamp with its current server and protocol), the card «Режимы и настройки», the last problem codes with their decoding and the
   link into the error database (#err-<code>, offline Help), the last internet loss (status.netloss.last {w0, ds, cause} of
   feat/a12-111-stick-week: «нет данных» until then). One source: S0() / ovSt() / HV.inv like «Главная»; nothing is saved here. */
function indCount(items){var n={on:0,off:0,warn:0,bad:0,nd:0};items.forEach(function(x){n[x.st]++;});return n;}
function indWorst(n){return n.bad?'r':n.warn?'y':n.on?'g':'n';}
/* the lamp inside the menu item (a live part: data-b="sh.pmenu") */
function indMenuLamp(){var n,s;try{n=indCount(indItems());s=S0();}catch(e){return '';}if(s&&s.nodata&&s.nodata.reason==='stale')return lampI('n');
  var l=indWorst(n),b=s&&s.src==='own'&&!s.nodata&&s.band?s.band:null;
  /* a12-112 (owner 02.12): the dot follows the ONE colour rule - the state band of «Свой VPN» counts too (no internet = red even with calm
     settings; the bridge / the reserve / a transition with the internet = green), the settings add their attention; the band's icons go with it */
  var bl=b&&ST_RANK[b.lamp]!=null?b.lamp:'n';if(ST_RANK[bl]>ST_RANK[l]||(bl==='g'&&l!=='r'))l=bl;
  /* a13-126 (owner 05.12 «VPN работает — лампочка панели состояния зелёная, не жёлтая»): a working VPN makes the dot green; a settings «attention»
     (amber) stays on the panel itself, only a red problem of the settings keeps the dot red */
  var why=bl==='r'||bl==='y'?b.title:n.bad?lhPl(n.bad,'проблема','проблемы','проблем','problem','problems'):n.warn?n.warn+' '+t('внимание','attention'):t('без проблем','no problems');
  return '<i class="lamp '+l+' indml" role="img" aria-label="'+esc(why)+'" data-ind-menu="'+l+'"></i>'+(b?stIcons((b.icons||[]).filter(function(k){return k==='bridge'||k==='nobridge'||k==='reserve'||k==='switch'||k==='lock';}),'sm'):'');}
function pSum(){
  var s=S0(),b=s.band||{},nd=s.src==='none'||(s.nodata&&s.nodata.reason!=='stale'),n=indCount(indItems());
  var tile=function(k,v,ru,en){return '<div class="psum-t psum-'+k+'" data-psum="'+k+'"><div class="big">'+v+'</div><div class="small mute">'+t(ru,en)+'</div></div>';};
  return '<div class="psum-h">'+lampI(nd?'n':b.lamp,true)+'<div><div class="lbl">'+t('Состояние системы','System state')+'</div><h2 data-psum-state="'+esc(nd?'nodata':b.key||'')+'">'+esc(nd?t('Состояние неизвестно','State unknown'):b.title||'—')+'</h2>'+(nd?'':stIcons(b.icons))+
    (b.code&&!nd?'<div class="small">'+codeFull(b.code)+'</div>':'')+'</div></div>'+
    '<div class="psum-g">'+tile('bad',n.bad,'проблем','problems')+tile('warn',n.warn,'внимание','attention')+tile('on',n.on,'включено','on')+tile('off',n.off,'выключено','off')+tile('nd',n.nd,'нет данных','no data')+'</div>';
}
function pChRow(lamp,role,name,proto,server,extra,attr,icons){
  return '<li class="pch" '+attr+'>'+lampI(lamp)+'<span class="pch-t"><b>'+esc(name)+(icons?' '+stIcons(icons):'')+'</b><span class="small mute">'+esc(role)+'</span></span><span class="pch-v"><span>'+esc(proto||'—')+'</span><span class="mono small">'+esc(server||'—')+'</span>'+(extra||'')+'</span></li>';
}
function pChannels(){
  var s=S0(),out=[],src=s.src;
  if(src==='none')return '<div class="lbl">'+t('Каналы','Channels')+'</div><p class="small mute" data-pch-nodata>'+t('нет данных','no data')+'</p>';
  [['primary',s.primary],['reserve',s.reserve]].forEach(function(x){var c=x[1];if(!c||c.none)return;
    /* a13-122 (owner 04.12): a pair has ONE main channel and ONE reserve channel, never «two main pairs» */
    out.push(pChRow(c.lamp,c.label,x[0]==='primary'?t('Основной канал','Main channel'):t('Резервный канал','Reserve channel'),c.title,c.host,c.code?'<span class="small">'+codeFull(c.code)+'</span>':'','data-pch="pair-'+x[0]+'"',c.icons));});
  var ln=s.lanes&&Array.isArray(s.lanes.list)?s.lanes.list:[];
  ln.forEach(function(l){var st=typeof LH_ST!=='undefined'&&LH_ST[l.st]?LH_ST[l.st]:null;
    out.push(pChRow(st?st[3]:'n',t('Линия','Lane')+(st?' · '+t(st[0],st[1]):''),l.name,l.proto,l.server,l.code&&l.st!=='ok'?'<span class="small">'+codeFull(l.code)+'</span>':'','data-pch="lane-'+esc(l.id)+'"',['lane']));});
  return '<div class="lbl">'+t('Каналы: основной, резервный и линии','Channels: main, reserve and lanes')+'</div>'+
    (out.length?'<ul class="pchl">'+out.join('')+'</ul>':'<p class="small mute">'+t('Каналов нет.','No channels.')+'</p>')+
    (ln.length?'':'<p class="tiny mute">'+(src==='own'?t('Линий нет.','No lanes.'):t('Линии — у модуля «Свой VPN».','The lanes belong to the «Own VPN» module.'))+'</p>');
}
function pCodes(){
  var s=S0(),ev=(s.events||[]).filter(function(e){return e.problem&&e.code;}).slice(0,8);
  return '<div class="lbl">'+t('Последние коды проблем','The last problem codes')+'</div>'+(ev.length?'<ul class="pcodes">'+ev.map(function(e){var db=codeDb(e.code)||e.code;
    return '<li data-pcode="'+esc(e.code)+'"><span class="mono mute tm">'+(e.time!=null?esc(fmtTime(e.time)):'—')+'</span>'+lampI(e.lamp)+'<span>'+codeFull(e.code,true)+
      ' · <a href="#err-'+esc(db)+'" class="small" data-pcode-db>'+t('в базе ошибок','in the error database')+'</a></span></li>';}).join('')+'</ul>':
    '<p class="small mute" data-pcodes-none>'+(s.src==='none'||s.nodata?t('нет данных','no data'):t('Проблем в журнале нет.','No problems in the journal.'))+'</p>');
}
var PLOSS_CAUSE={wan:['нет интернета у провайдера','no internet from the provider'],server:['VPN-сервер перестал отвечать','the VPN server stopped answering'],'all-dead':['не отвечал ни один VPN-сервер','no VPN server answered'],
  provider:['не отвечали серверы VPN-провайдера','the servers of the VPN provider did not answer'],auth:['провайдер не пустил вход OpenVPN','the provider refused the OpenVPN login'],gl:['управление передано GL','the control went to GL'],restart:['модуль перезапускался','the module was restarting'],
  kernel:['сбой в ядре роутера','a fault in the router kernel'],dns:['не отвечал DNS','DNS did not answer'],reboot:['роутер перезагружался','the router was rebooting'],power:['роутер был без питания','the router had no power'],
  user:['переключение по вашей команде','a switch at your command'],unknown:['причина не определена','the cause was not found']};
function pLoss(){
  var o=(typeof ovSt==='function'&&ovSt())||null,nl=o&&o.netloss&&typeof o.netloss==='object'?o.netloss:null,l=nl&&nl.last&&typeof nl.last==='object'?nl.last:null;
  var head='<div class="lbl">'+t('Последняя пропажа интернета','The last internet loss')+'</div>';
  if(!nl)return head+'<p class="small mute ind-ndtext" data-ploss="nd">'+t('нет данных — запись пропаж появится с обновлением модуля','no data - the loss recording comes with a module update')+'</p>';
  if(!l)return head+'<p class="small" data-ploss="none">'+t('Пропаж не записано.','No loss recorded.')+'</p>';
  var w=typeof l.w0==='number'&&l.w0>0?fmtTime(l.w0):t('время не известно (часы не синхронизированы)','time not known (the clock was not synced)'),d=typeof l.ds==='number'?secs(l.ds):'—',c=PLOSS_CAUSE[l.cause]||null;
  return head+'<p data-ploss="last"><b>'+esc(w)+'</b> · '+esc(d)+(c?' · '+esc(t(c[0],c[1])):'')+(l.code?'<br><span class="small">'+codeFull(l.code)+'</span>':'')+'</p>'+
    (typeof nl.day==='number'?'<p class="tiny mute">'+t('за 24 часа: ','in 24 hours: ')+nl.day+(typeof nl.week==='number'?t(' · за 7 дней: ',' · in 7 days: ')+(nl.week_part===true?t('не меньше ','at least '):'')+nl.week:'')+'</p>':'');
}
function pagePanel(){
  return '<div data-b="sh.nodata"></div>'+screenTitle('Панель состояния','Status panel')+'<h1 tabindex="-1" class="vh">'+t('Панель состояния','Status panel')+'</h1>'+
    '<section class="card ppanel" data-g="psum" aria-live="polite"><div data-b="sh.psum"></div></section>'+
    '<div class="ptwo"><section class="card" data-g="pch"><div data-b="sh.pch"></div></section>'+
    '<div class="pcol"><section class="card" data-g="pcodes"><div data-b="sh.pcodes"></div></section><section class="card" data-g="ploss"><div data-b="sh.ploss"></div></section></div></div>'+
    '<section class="card shind" data-g="ind"><div data-b="sh.ind"></div></section>'+
    '<p class="small"><button type="button" class="btn sm" data-act="page" data-p="home">'+t('Главная →','Home →')+'</button> '+hq('own-indicators',t('Панель состояния','Status panel'))+'</p>';
}
B['sh.psum']=pSum;B['sh.pch']=pChannels;B['sh.pcodes']=pCodes;B['sh.ploss']=pLoss;B['sh.pmenu']=indMenuLamp;
