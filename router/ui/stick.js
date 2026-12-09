/* a12-111 the page «Настройки › Флешка» (owner 29.11 13:48: the mockup fix-a1270/usb-page-design accepted; owner 29.11 21:45 / 30.11: stick
   trust A/C, the PIN with the Telegram recovery, INDEX.html). One source: status.logs (the writer: where the logs go, the waiting stick, the
   check), status.stick (ov_stick: the trust mode, the PIN state, the history - never a hash, a code or a whole serial), status.glog (the
   stick copy of the state journal), status.flash_wear (the router flash). RPC ownvpn: usb_stick (text accept|refuse|forget, name the
   token, token the PIN), usb_pin (text set|clear|reset-ask|reset, name the new PIN, token the current PIN or the reset code), usb_trust
   (text A|C, token the PIN), usb_eject (token the PIN). The PIN is typed only into a password field and goes only into the request. */
function stkSt(){var s=(typeof ovSt==='function'&&ovSt())||{};
  return {s:s,l:s.logs&&typeof s.logs==='object'?s.logs:{},k:s.stick&&typeof s.stick==='object'?s.stick:{},g:s.glog&&typeof s.glog==='object'?s.glog:null,
    w:s.flash_wear&&typeof s.flash_wear==='object'?s.flash_wear:null};}
/* a12-111 UI walk: a dialog with a typed value stays open on a wrong value (a short PIN, PINs that differ) - the button keeps the modal
   (keep) and closes it only when the value is good; before, the window closed first and the owner had to start again after the toast */
function stkShut(bg){if(bg&&typeof bg._drop==='function')bg._drop();}
function stkMin(sec){return Math.max(1,Math.ceil(Number(sec)/60));}
function stkWhen(ms){if(typeof ms!=='number'||!(ms>0))return '—';var d=new Date(ms>1e12?ms:ms*1000);function p(n){return (n<10?'0':'')+n;}
  return p(d.getDate())+'.'+p(d.getMonth()+1)+' '+p(d.getHours())+':'+p(d.getMinutes());}
var STK_STATE={trusted:['доверенная','trusted'],refused:['не использовать','do not use'],unknown:['ждёт решения','waits'],forgotten:['забыта','forgotten'],
  swapped:['заменена во время работы','swapped in use'],ejected:['извлечена','removed']};
var STK_HOW={first:['первая флешка','the first stick'],prepared:['подготовлена здесь','prepared here'],auto:['метка этого роутера (A)','this router\'s mark (A)'],
  page:['на странице','on the page'],telegram:['в Telegram','in Telegram'],setting:['без предупреждения (настройка)','without a warning (setting)'],seen:['увидена','seen'],
  swap:['замена','swap'],eject:['извлечение','removal']};
/* the PIN gate of a trust-changing action: no PIN set -> at once; else a password field (4 digits) */
function stkGate(cb,title){var k=stkSt().k;if(k.pin!==1){cb('');return;}
  modal({title:title||t('Введите PIN-код флешки','Enter the stick PIN'),body:(typeof k.locked==='number'?'<p class="note warn small" data-stk-locked>'+codeFull('VPN-OWN-625')+' — '+
      t('пауза ещё ','the pause lasts ')+stkMin(k.locked)+t(' мин',' min')+'</p>':'')+
    '<p class="small">'+t('Действие меняет доверие к флешке, поэтому нужен PIN-код. ','This action changes the trust of the stick, so the PIN is needed. ')+
    (typeof k.tries==='number'?t('Попыток до паузы: ','Attempts before a pause: ')+k.tries:'')+'</p>'+
    '<input type="password" inputmode="numeric" maxlength="4" class="shtxt" data-stk-pin autocomplete="off" aria-label="'+esc(t('PIN-код','PIN'))+'">'+
    ' <button type="button" class="btn sm ghost" data-act="stick" data-k="forgot">'+t('Забыли PIN?','Forgot the PIN?')+'</button>',
    buttons:[{t:t('Отмена','Cancel'),cls:'ghost'},{t:t('Продолжить','Continue'),keep:true,fn:function(bg){var i=bg&&bg.querySelector('[data-stk-pin]'),v=i?String(i.value||'').trim():'';
      if(!/^[0-9]{4}$/.test(v)){toast(t('PIN-код — 4 цифры','The PIN is 4 digits'));return;}stkShut(bg);cb(v);}}]});}
function stkDone(r,fail){if(r&&r.status&&typeof r.status==='object'&&typeof ovTake==='function')ovTake(r.status);
  if(!r||r.done!==true)failModal(fail,(r&&codeOk(r.code)&&r.code)||'AUTO-CONTROL-UNVERIFIED');else{toast(r.code?codeText(r.code):t('Готово','Done'));}
  if(typeof render==='function'&&HV.root)render();}
function stkRpc(action,text,name,token,fail){
  return rpcCall('ownvpn',['action','version','text','name','token'])(action,0,text||'',name||'',token||'').then(function(r){stkDone(r,fail);return r;},
    function(){failModal(fail,'AUTO-CONTROL-UNVERIFIED');});}
function stickAsk(what,token){  // the card of the waiting stick: accept needs the PIN (when set), «do not use» never does
  if(what==='accept')stkGate(function(pin){usbStick('accept',token,pin);},t('Использовать эту флешку','Use this stick'));else usbStick(what,token,'');}
function stkPinPair(){return '<input type="password" inputmode="numeric" maxlength="4" class="shtxt" data-stk-new1 autocomplete="new-password" placeholder="'+esc(t('Новый PIN','New PIN'))+'"> '+
  '<input type="password" inputmode="numeric" maxlength="4" class="shtxt" data-stk-new2 autocomplete="new-password" placeholder="'+esc(t('Ещё раз','Again'))+'">';}
function stkNew(bg){var a=bg&&bg.querySelector('[data-stk-new1]'),b=bg&&bg.querySelector('[data-stk-new2]'),x=a?String(a.value||'').trim():'',y=b?String(b.value||'').trim():'';
  if(!/^[0-9]{4}$/.test(x)){toast(t('PIN-код — 4 цифры','The PIN is 4 digits'));return null;}
  if(x!==y){toast(t('PIN-коды не совпадают','The PINs differ'));return null;}return x;}
function stkPinSet(){var k=stkSt().k,has=k.pin===1;
  modal({title:has?t('Сменить PIN-код','Change the PIN'):t('Задать PIN-код','Set the PIN'),body:'<p class="small">'+
      t('PIN-код (4 цифры) защищает действия с флешкой: «использовать эту флешку», «забыть», режим доверия, «подготовить», «безопасно извлечь». Он хранится на роутере только в виде хеша; на флешку, в журнал и в Telegram не попадает. Забытый PIN восстанавливается только через Telegram, поэтому без настроенного Telegram задать PIN нельзя (VPN-OWN-626).',
        'The PIN (4 digits) guards the stick actions: «use this stick», «forget», the trust mode, «prepare», «safely remove». The router keeps only its hash; it never goes to the stick, the journal or Telegram. A forgotten PIN is recovered only through Telegram, so it cannot be set without Telegram (VPN-OWN-626).')+'</p>'+
      (has?'<input type="password" inputmode="numeric" maxlength="4" class="shtxt" data-stk-cur autocomplete="off" placeholder="'+esc(t('Текущий PIN','Current PIN'))+'"> ':'')+stkPinPair(),
    buttons:[{t:t('Отмена','Cancel'),cls:'ghost'},{t:t('Сохранить PIN','Save the PIN'),keep:true,fn:function(bg){var n=stkNew(bg);if(n===null)return;stkShut(bg);
      var c=bg&&bg.querySelector('[data-stk-cur]');stkRpc('usb_pin','set',n,c?String(c.value||'').trim():'',t('PIN-код не сохранён','The PIN was not saved'));}}]});}
function stkPinClear(){stkGate(function(pin){stkRpc('usb_pin','clear','',pin,t('PIN-код не снят','The PIN was not removed'));},t('Снять PIN-код','Remove the PIN'));}
function stkForgot(){
  modal({title:t('Забыли PIN? · шаг 1','Forgot the PIN? · step 1'),body:'<p class="small">'+t('Отправим одноразовый код из 8 знаков в ваш чат Telegram. Действует 15 минут, один раз; не больше 3 кодов в час и 10 в сутки. В сообщении нет PIN-кода и секретов.',
      'A one-time code of 8 characters goes to your Telegram chat. Valid for 15 minutes, once; at most 3 codes an hour and 10 a day. The message carries no PIN and no secret.')+'</p>',
    buttons:[{t:t('Отмена','Cancel'),cls:'ghost'},{t:t('Отправить код в Telegram','Send the code to Telegram'),fn:function(){
      stkRpc('usb_pin','reset-ask','','',t('Код не отправлен','The code was not sent')).then(function(r){if(r&&r.done===true)stkForgot2();});}}]});}
function stkForgot2(){
  modal({title:t('Забыли PIN? · шаг 2','Forgot the PIN? · step 2'),body:'<p class="small">'+t('Введите код из Telegram и новый PIN-код. Код сгорает после 5 ошибок.','Type the code from Telegram and the new PIN. The code burns after 5 errors.')+'</p>'+
      '<input type="text" class="shtxt mono" maxlength="9" data-stk-code autocomplete="off" placeholder="XXXX-XXXX"> '+stkPinPair(),
    buttons:[{t:t('Отмена','Cancel'),cls:'ghost'},{t:t('Сохранить PIN','Save the PIN'),keep:true,fn:function(bg){var n=stkNew(bg);if(n===null)return;stkShut(bg);
      var c=bg&&bg.querySelector('[data-stk-code]');stkRpc('usb_pin','reset',n,c?String(c.value||'').trim():'',t('PIN-код не сохранён','The PIN was not saved'));}}]});}
function stkTrust(mode){stkGate(function(pin){stkRpc('usb_trust',mode,'',pin,t('Режим доверия не сохранён','The trust mode was not saved'));},t('Режим доверия → ','The trust mode → ')+mode);}
function stkEject(){
  modal({title:t('Безопасно извлечь флешку?','Safely remove the stick?'),body:'<p class="small">'+t('Модуль допишет текущие данные, отключит разделы флешки и перестанет её использовать до следующей вставки; журналы пойдут в роутер (VPN-OWN-631). VPN и сеть не затрагиваются.',
      'The module finishes the current writes, unmounts the stick partitions and stops using it until it is plugged in again; the logs go to the router (VPN-OWN-631). VPN and the network are not touched.')+'</p>',
    buttons:[{t:t('Отмена','Cancel'),cls:'ghost'},{t:t('Извлечь','Remove'),fn:function(){stkGate(function(pin){stkRpc('usb_eject','','',pin,t('Флешка не отключена','The stick was not removed'));},t('Безопасно извлечь','Safely remove'));}}]});}
function stkAct(a,e){if(e&&e.preventDefault)e.preventDefault();var k=a.getAttribute('data-k');
  if(k==='trust'){var v=a.getAttribute('data-v');if(v==='A'||v==='C')stkTrust(v);}
  else if(k==='pinset')stkPinSet();else if(k==='pinclear')stkPinClear();else if(k==='forgot')stkForgot();else if(k==='eject')stkEject();
  else if(k==='prepare'){if(typeof usbPrepare==='function')usbPrepare();}else if(k==='forget'){if(typeof usbForget==='function')usbForget();}}
function stkRow(dt,dd,attr){return '<dt>'+dt+'</dt><dd'+(attr?' '+attr:'')+'>'+dd+'</dd>';}
function ssetStick(){var x=stkSt(),l=x.l,k=x.k,on=l.setting>0,lamp=typeof usbLampHTML==='function'?usbLampHTML():'';
  var head='<section class="card" data-stick-page><h2>'+lamp+t('Флешка','USB stick')+'</h2><p class="small" data-stick-where>'+esc(typeof logsWhere==='function'?logsWhere():'')+'</p>'+
    (!on?'<p class="note small" data-stick-off>'+t('Журналы на USB-флешку выключены — модуль флешку не использует. Включить: «Настройки › Система › Журналы на USB-флешку».','The logs on a USB stick are off - the module does not use a stick. Switch on: «Settings › System › Logs on a USB stick».')+'</p>':'')+
    (typeof usbUnknownHTML==='function'?usbUnknownHTML():'')+'</section>';
  var kn=k.known,why=l.why==='checking'?'<span class="warn">'+t('идёт проверка после неправильного отключения (fsck, VPN-OWN-431)','a check after an improper unmount runs (fsck, VPN-OWN-431)')+'</span>':
    (l.code?esc(codeText(l.code)):'—');
  var pass='<section class="card" data-stick-passport><h3>'+t('Паспорт текущей флешки','The current stick')+'</h3><dl class="kv small">'+
    stkRow(t('Флешка','Stick'),kn?(typeof usbStickDesc==='function'?usbStickDesc(kn):esc(kn.model||'')):t('не запомнена','none saved'),'data-stick-known')+
    stkRow(t('Запись','Writing'),l.target==='usb'?t('идёт на флешку','to the stick')+(l.fs?' · '+esc(l.fs):'')+(l.dir?' · <span class="mono">'+esc(l.dir)+'</span>':''):t('в роутер','to the router'))+
    stkRow(t('Свободно','Free'),typeof l.free_mb==='number'?l.free_mb+t(' МБ',' MB'):'—','data-stick-free')+
    stkRow(t('Проверка (fsck)','Check (fsck)'),why,'data-stick-fsck')+
    stkRow(t('Журнал состояний на флешке','State journal on the stick'),x.g&&x.g.usb&&typeof x.g.usb==='object'?
      t('копия ведётся','copied')+(typeof x.g.usb.oldest==='number'?t(', с ',', since ')+stkWhen(x.g.usb.oldest):'')+(typeof x.g.usb_days==='number'?t(' · хранится ',' · kept ')+x.g.usb_days+t(' дн.',' days'):''):
      (x.g&&x.g.on===false?t('журнал выключен','the journal is off'):t('копии нет (нет флешки)','no copy (no stick)')),'data-stick-glog')+
    stkRow(t('Износ флеш-памяти роутера','Router flash wear'),(x.w&&typeof x.w.pct_max==='number'?'~'+(typeof wearNum==='function'?wearNum(x.w.pct_max):x.w.pct_max)+' % ':'')+
      '<button type="button" class="btn sm ghost" data-act="sset" data-v="system">'+t('Индикатор износа ›','The wear indicator ›')+'</button>','data-stick-wear')+
    stkRow('INDEX.html',t('на флешке: HomenSAI/INDEX.html — откройте на компьютере (работает без роутера; что хранится, восстановление, раздел для нейросети)',
      'on the stick: HomenSAI/INDEX.html - open it on a computer (works without the router; what is kept, recovery, the neural-network section)'))+'</dl>'+
    '<p class="mt8">'+(on&&l.target==='usb'?'<button type="button" class="btn sm" data-act="stick" data-k="eject">'+t('Безопасно извлечь…','Safely remove…')+'</button> ':'')+
    (on&&typeof usbDisks==='function'&&usbDisks().length?'<button type="button" class="btn sm" data-act="stick" data-k="prepare">'+t('Подготовить флешку…','Prepare the stick…')+'</button> ':'')+
    (on?'<button type="button" class="btn sm ghost" data-act="stick" data-k="forget">'+t('Забыть флешку…','Forget the stick…')+'</button>':'')+'</p></section>';
  var mode=k.mode==='C'?'C':'A';
  var trust='<section class="card" data-stick-trust><h3>'+t('Доверие к флешкам','Stick trust')+'</h3>'+
    [['A',t('A — флешка с меткой этого роутера (была доверенной здесь) принимается сама; любая другая ждёт вашего решения. Рекомендуется.','A - a stick with the mark of this router (trusted here before) is taken by itself; any other waits for you. Recommended.')],
     ['C',t('C — каждая новая или другая флешка ждёт вашего решения, метка не учитывается.','C - every new or other stick waits for your decision, the mark is not used.')]].map(function(o){
      return '<p class="small"><button type="button" class="btn sm'+(o[0]===mode?'':' ghost')+'" data-act="stick" data-k="trust" data-v="'+o[0]+'" aria-pressed="'+(o[0]===mode)+'">'+o[0]+'</button> '+esc(o[1])+'</p>';}).join('')+
    '<p class="tiny mute">'+t('Ждущая флешка не используется: на неё ничего не пишется и она не проверяется. Решение — здесь или ответом боту Telegram (при заданном PIN-коде). Первая флешка и флешка, подготовленная здесь, принимаются сразу. Коды VPN-OWN-620…632 (005-015-620…632) — в «Помощи».',
      'A waiting stick is not used: nothing is written to it and it is not checked. Decide here or by answering the Telegram bot (with a PIN set). The first stick and a stick prepared here are taken at once. Codes VPN-OWN-620…632 (005-015-620…632) - in «Help».')+'</p></section>';
  var pin='<section class="card" data-stick-pin><h3>'+t('PIN-код флешки','The stick PIN')+'</h3><p class="small" data-stick-pin-state>'+
    (k.pin===1?t('PIN-код задан','The PIN is set')+(typeof k.pin_t==='number'&&k.pin_t>0?' · '+stkWhen(k.pin_t):'')+
      (typeof k.locked==='number'?' · <span class="bad">'+t('пауза ','paused ')+stkMin(k.locked)+t(' мин',' min')+'</span>':typeof k.tries==='number'?' · '+t('попыток до паузы: ','attempts before a pause: ')+k.tries:''):
      t('PIN-код не задан: действия подтверждаются только окном на странице. Рекомендуем задать PIN — тогда и Telegram сможет спросить о новой флешке.','No PIN: the actions are confirmed by the page window only. A PIN is recommended - then Telegram can ask about a new stick too.'))+
    (typeof k.reset==='number'?' · '+t('код сброса действует ещё ','the reset code is valid for ')+stkMin(k.reset)+t(' мин',' min'):'')+'</p>'+
    '<p class="tiny mute">'+t('5 неверных PIN-кодов → пауза 15 мин, каждая следующая вдвое дольше, до 6 ч; пауза переживает перезагрузку. VPN при этом работает. PIN защищает действия на роутере, а не файлы на флешке.',
      '5 wrong PINs -> a pause of 15 min, every next twice as long, up to 6 h; the pause survives a reboot. VPN keeps working. The PIN guards the actions on the router, not the files on the stick.')+'</p>'+
    '<p><button type="button" class="btn sm" data-act="stick" data-k="pinset">'+(k.pin===1?t('Сменить PIN…','Change the PIN…'):t('Задать PIN…','Set the PIN…'))+'</button>'+
    (k.pin===1?' <button type="button" class="btn sm ghost" data-act="stick" data-k="pinclear">'+t('Снять PIN…','Remove the PIN…')+'</button> <button type="button" class="btn sm ghost" data-act="stick" data-k="forgot">'+t('Забыли PIN?','Forgot the PIN?')+'</button>':'')+'</p></section>';
  var hist=Array.isArray(k.hist)?k.hist:[];
  var rows=hist.map(function(h){var st=STK_STATE[h.state]||[h.state,h.state],hw=STK_HOW[h.how]||[h.how,h.how];
    return '<tr data-stick-hist="'+esc(h.state)+'"><td data-l="'+t('Флешка','Stick')+'">'+(typeof usbStickDesc==='function'?usbStickDesc(h):esc(h.model||''))+'</td><td data-l="'+t('Решение','Decision')+'">'+esc(t(st[0],st[1]))+'</td><td class="small" data-l="'+t('Как','How')+'">'+esc(t(hw[0],hw[1]))+'</td><td class="small mono" data-l="'+t('Даты','Dates')+'">'+esc(h.first||'—')+' … '+esc(h.last||'—')+'</td></tr>';}).join('');
  var histHTML='<section class="card" data-stick-history><h3>'+t('Флешки, которые видел роутер','Sticks this router saw')+'</h3>'+(rows?'<div class="tblwrap"><table class="tbl shtab shcards small" data-stick-histtab><thead><tr><th>'+t('Флешка','Stick')+'</th><th>'+t('Решение','Decision')+'</th><th>'+t('Как','How')+'</th><th>'+t('Даты','Dates')+'</th></tr></thead><tbody>'+rows+'</tbody></table></div>':
    '<p class="small mute">'+t('Пока ни одной.','None yet.')+'</p>')+'<p class="tiny mute">'+t('От серийного номера показываются только 4 последних знака.','Only the last 4 characters of a serial are shown.')+'</p></section>';
  return head+pass+trust+pin+histHTML;}
B['stick.page']=ssetStick;B['stick.act']=stkAct;B['stick.gate']=stkGate;
