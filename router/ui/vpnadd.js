/* «Добавить VPN-канал» / "Add a VPN channel" (R18, owner decision 08.11.2026): an optional module vpnadd<N>.js
   (router/build_sidebar_ui.py), loaded only when the owner presses the button in Settings → System and diagnostics
   (ui/restore_hook.js vpnAddOpen), so the main page grows by the hook only. The provider file (.conf WireGuard, .ovpn OpenVPN
   with inline certificates, optional user name and password) is read in the browser and sent once to channel_import (write
   ACL): «Проверить» = check_only (nothing is written, works on GL.iNet too), «Добавить» = the router checks it again and, on
   plain OpenWrt, creates the channel under the control lock. A refusal names its code, the line and the directive, never a
   value. The key, the certificates and the password never appear on the page: the summary shows endpoints and counts only, and
   the fields are cleared after every send. On GL.iNet firmware adding is refused (VPN-IMPORT-GL-USE-PANEL): the GL.iNet panel
   uploads such files itself and the program reads its profiles.
   R14: open({ch:inventory profiles, st:status rows}) shows the plain-OpenWrt channel panel instead (Up / Down / Bring up;
   the page button «Каналы OpenWrt» exists on platform plain-openwrt only). */
function vadCreate(c){
  /* a12-108 UI audit: a code shown with its numeric code (005-0NN-NNN) */
  function cb(k){var n=c.codeNum?c.codeNum(k):'';return '<b>'+esc(k)+'</b>'+(n?' <span class="mono cnum">('+esc(n)+')</span>':'');}
  var t=c.t,esc=c.esc,reload=c.reload||function(){window.location.reload();};
  var TITLE=t('Добавить VPN-канал','Add a VPN channel');
  var WHY={
    'VPN-IMPORT-EMPTY':['Файл пустой.','The file is empty.'],
    'VPN-IMPORT-TOO-LARGE':['Файл больше 48 КиБ — это не файл настроек VPN.','The file is larger than 48 KiB: not a VPN settings file.'],
    'VPN-IMPORT-NOT-TEXT':['Это не текстовый файл настроек (нулевые байты или слишком длинная строка).','Not a text settings file (zero bytes or an overlong line).'],
    'VPN-IMPORT-REQUEST':['Запрос неполный: выберите тип и файл.','Incomplete request: choose the type and the file.'],
    'VPN-IMPORT-NAME':['Имя: латинская буква, затем буквы, цифры или _, всего до 11 знаков.','Name: a Latin letter, then letters, digits or _, 11 characters at most.'],
    'VPN-IMPORT-NAME-EXISTS':['Такое имя уже есть в настройках сети или OpenVPN. Выберите другое.','This name already exists in the network or OpenVPN settings. Choose another.'],
    'VPN-IMPORT-GL-USE-PANEL':['На прошивке GL.iNet добавьте файл в панели GL.iNet: VPN → WireGuard / OpenVPN Client → загрузить. Программа сама увидит этот профиль.','On GL.iNet firmware add the file in the GL.iNet panel: VPN → WireGuard / OpenVPN Client → upload. The program sees that profile by itself.'],
    'VPN-IMPORT-PLATFORM-UNKNOWN':['Прошивка не распознана как OpenWrt — канал не записан.','The firmware is not recognised as OpenWrt: nothing was written.'],
    'VPN-IMPORT-WRITE-FAILED':['Запись не удалась; изменения отменены, файлы удалены.','Writing failed; the changes were reverted and the files removed.'],
    'VPN-IMPORT-ROLLBACK-INCOMPLETE':['Запись не удалась, и откат тоже: на роутере мог остаться новый неактивный интерфейс и файлы канала. Удалите канал вручную (раздел ошибок, код VPN-IMPORT-*).','Writing failed and undoing it failed too: a new inactive interface and the channel files may stay on the router. Remove the channel by hand (error list, code VPN-IMPORT-*).'],
    'VPN-IMPORT-BAD-CREDENTIALS':['Логин и пароль: от 1 до 256 знаков, без переводов строки.','User name and password: 1 to 256 characters, no line breaks.'],
    'WG-IMPORT-SCRIPT-HOOK':['В файле команда оболочки (PreUp/PostUp/PreDown/PostDown). Такие файлы не принимаются: удалите строку.','The file carries a shell command (PreUp/PostUp/PreDown/PostDown). Such files are refused: remove the line.'],
    'WG-IMPORT-UNSUPPORTED-KEY':['Параметр wg-quick (Table, SaveConfig, FwMark) здесь не поддерживается: удалите строку.','A wg-quick option (Table, SaveConfig, FwMark) is not supported here: remove the line.'],
    'WG-IMPORT-UNKNOWN-KEY':['Неизвестный параметр WireGuard.','Unknown WireGuard option.'],
    'WG-IMPORT-SYNTAX':['Строка не по формату WireGuard (или параметр повторён).','A line is not WireGuard syntax (or an option is repeated).'],
    'WG-IMPORT-DUPLICATE-INTERFACE':['Две секции [Interface] — нужна одна.','Two [Interface] sections: one is needed.'],
    'WG-IMPORT-BAD-VALUE':['Неверное значение (ключ не 32 байта base64, адрес, порт, MTU или слишком длинный список).','Bad value (a key that is not 32-byte base64, an address, port, MTU or an overlong list).'],
    'WG-IMPORT-MISSING':['Не хватает обязательного параметра.','A required option is missing.'],
    'OVPN-IMPORT-SCRIPT':['В файле запуск программы (up/down/route-up/plugin/script-security…). Такие файлы не принимаются.','The file runs a program (up/down/route-up/plugin/script-security…). Such files are refused.'],
    'OVPN-IMPORT-FORBIDDEN':['Директива управления или файлов (management, config, log, status, cd, chroot…) не принимается.','A control or file directive (management, config, log, status, cd, chroot…) is refused.'],
    'OVPN-IMPORT-FILE-REFERENCE':['Ссылка на отдельный файл. Нужен один .ovpn со встроенными <ca>/<cert>/<key>; логин и пароль введите ниже.','A reference to a separate file. One .ovpn with inline <ca>/<cert>/<key> is needed; type the user name and password below.'],
    'OVPN-IMPORT-SERVER':['Это настройки сервера, а нужен клиент.','These are server settings; a client file is needed.'],
    'OVPN-IMPORT-UNKNOWN-DIRECTIVE':['Неизвестная директива — файл не принят целиком.','Unknown directive: the whole file is refused.'],
    'OVPN-IMPORT-UNKNOWN-BLOCK':['Неизвестный встроенный блок <…>.','Unknown inline block <…>.'],
    'OVPN-IMPORT-INLINE-UNCLOSED':['Встроенный блок не закрыт (нет </…>).','An inline block is not closed (no </…>).'],
    'OVPN-IMPORT-SYNTAX':['Строка не по формату OpenVPN.','A line is not OpenVPN syntax.'],
    'OVPN-IMPORT-BAD-VALUE':['Неверное значение директивы.','Bad directive value.'],
    'OVPN-IMPORT-MISSING':['Не хватает обязательного: client, remote, <ca> или сертификата/логина.','Something required is missing: client, remote, <ca> or a certificate/login.'],
    'WIREGUARD-NETIFD-RESTART-NEEDED':['Канал сохранён, но netifd ещё не знает WireGuard (его поставили после запуска сети): перезагрузите роутер один раз, и канал поднимется.','The channel is saved, but netifd does not know WireGuard yet (it was installed after the network started): reboot the router once and the channel comes up.'],
    'OVPN-IMPORT-CREDENTIALS-NEEDED':['Провайдер требует логин и пароль: введите их ниже.','The provider needs a user name and password: type them below.']};
  function why(r){var w=WHY[r&&r.code]||WHY['VPN-IMPORT-WRITE-FAILED'];
    return t(w[0],w[1])+(r&&r.line?' '+t('Строка ','Line ')+esc(r.line):'')+(r&&r.detail?' · '+esc(r.detail):'');}
  function code(r){return r&&c.codeOk(r.code)?r.code:'VPN-IMPORT-WRITE-FAILED';}
  function summaryHTML(s){
    if(!s)return '';
    if(s.kind==='wireguard')return '<ul class="small" data-vad-summary><li>WireGuard · '+esc((s.addresses||[]).join(', '))+'</li>'+(s.peers||[]).map(function(p){
      return '<li>'+t('Сервер ','Server ')+esc(p.endpoint_host+':'+p.endpoint_port)+' · AllowedIPs: '+esc(p.allowed_ips)+(p.preshared_key?' · PSK':'')+'</li>';}).join('')+'</ul>';
    return '<ul class="small" data-vad-summary><li>OpenVPN · '+esc((s.blocks||[]).join(', '))+(s.credentials?' · '+t('логин и пароль','user name and password'):'')+'</li>'+(s.remotes||[]).map(function(r){
      return '<li>'+t('Сервер ','Server ')+esc(r.host+':'+r.port+(r.proto?' '+r.proto:''))+'</li>';}).join('')+
      ((s.dropped||[]).length?'<li>'+t('Пропущено (только для Windows): ','Left out (Windows only): ')+esc(s.dropped.join(', '))+'</li>':'')+'</ul>';}
  function field(box,name){return box&&box.querySelector?box.querySelector('[data-vad="'+name+'"]'):null;}
  /* R14 (plain OpenWrt only): «Поднять / Опустить / Переподнять» one channel through the plain_channel RPC (write ACL; Lua
     plain_channel.lua first, agent.py plain_openwrt.run as the Python fallback). Every press asks for a confirmation first;
     the answer is told with its code; a lost answer is never shown as success. GL.iNet firmware never shows this panel
     (the page offers it on platform plain-openwrt only, and the router refuses with PLAIN-CHANNEL-GL-FIRMWARE anyway). */
  var CH_WHY={
    'PLAIN-CHANNEL-ACTION':['Неизвестное действие.','Unknown action.'],
    'PLAIN-CHANNEL-REQUEST':['Неверный запрос.','Malformed request.'],
    'PLAIN-CHANNEL-UNKNOWN-PROFILE':['Такого канала больше нет в настройках роутера — обновите страницу.','The router has no such channel any more: reload the page.'],
    'PLAIN-CHANNEL-DISABLED':['Канал выключен в своих настройках (LuCI → Сеть → Интерфейсы или OpenVPN). Сначала включите его там.','The channel is switched off in its settings (LuCI → Network → Interfaces or OpenVPN). Enable it there first.'],
    'PLAIN-CHANNEL-NO-INTERFACE':['У канала нет интерфейса netifd.','The channel has no netifd interface.'],
    'PLAIN-CHANNEL-GL-FIRMWARE':['Прошивка GL.iNet: управляйте каналом в панели GL.iNet.','GL.iNet firmware: control the channel in the GL.iNet panel.'],
    'PLAIN-CHANNEL-PLATFORM-UNKNOWN':['Прошивка не распознана как OpenWrt — ничего не сделано.','The firmware is not recognised as OpenWrt: nothing was done.'],
    'PLAIN-CHANNEL-BUSY':['Выполняется другое нажатие. Повторите через несколько секунд.','Another press is running. Try again in a few seconds.'],
    'PLAIN-CHANNEL-COMMAND-FAILED':['netifd или init-скрипт OpenVPN вернули ошибку; остальные шаги не выполнялись.','netifd or the OpenVPN init script returned an error; the remaining steps did not run.']};
  var CH_ACT={up:[['Поднять','Up'],['Канал включится и начнёт устанавливать соединение с сервером VPN.','The channel is switched on and starts connecting to the VPN server.']],
    down:[['Опустить','Down'],['Канал выключится: пока он выключен, трафик через него не идёт, и мониторинг покажет VPN-001.','The channel is switched off: while it is down no traffic goes through it and monitoring shows VPN-001.']],
    'bring-up':[['Переподнять','Bring up'],['Канал выключится и сразу включится снова (новое соединение с сервером; несколько секунд без связи через него).','The channel goes down and comes straight back up (a new connection to the server; a few seconds without traffic through it).']],
    remove:[['Удалить','Remove'],['Канал, добавленный кнопкой «Добавить VPN-канал», будет удалён с роутера: его интерфейс, серверы (пиры) и файл провайдера с ключами. Монитор перестанет его видеть. Вернуть можно, снова загрузив файл провайдера.','The channel added with «Add a VPN channel» is removed from the router: its interface, servers (peers) and the provider file with its keys. Monitoring stops seeing it. To get it back, upload the provider file again.']]};
  function chWhy(r){var k=r&&c.codeOk(r.code)?r.code:'PLAIN-CHANNEL-COMMAND-FAILED',w=CH_WHY[k]||CH_WHY['PLAIN-CHANNEL-COMMAND-FAILED'];
    return '<b>'+esc(k)+'</b> — '+t(w[0],w[1])+(r&&r.failed?' ('+esc(r.failed)+')':'');}
  function chState(p,st){
    if(p.administrative_state==='disabled')return t('выключен в настройках','disabled in its settings');
    var row=(st||[]).filter(function(x){return x&&x.id===p.id;})[0];
    if(!row)return t('ещё не проверен','not checked yet');
    return !row.code?t('работает','up'):row.code==='VPN-001'?t('опущен (VPN-001)','down (VPN-001)'):esc(c.codeOk(row.code)?row.code:'?');}
  function channels(a){
    var list=(a.ch||[]).filter(function(p){return p&&typeof p.id==='string'&&(p.protocol==='wireguard'||p.protocol==='openvpn');}),busy=false;
    var title=t('Каналы обычного OpenWrt','Plain OpenWrt channels');
    var body='<p class="small">'+esc(t('Поднять, опустить или переподнять один канал этого роутера. Команда идёт через netifd (WireGuard) или init-скрипт OpenVPN; блокировки GL.iNet не используются. Каждое нажатие сначала спрашивает подтверждение.',
      'Bring one channel of this router up, down or up again. The command goes through netifd (WireGuard) or the OpenVPN init script; no GL.iNet lock is used. Every press asks for a confirmation first.'))+'</p>'+
      (list.length?'<ul data-vch-list>'+list.map(function(p,i){var off=p.administrative_state==='disabled';
        return '<li class="small"><b>'+esc(p.name||p.id)+'</b> · '+esc(p.protocol==='wireguard'?'WireGuard':'OpenVPN')+(p.interface?' · '+esc(p.interface):'')+' · '+chState(p,a.st)+'<br>'+
          ['up','down','bring-up'].concat(p.imported===true?['remove']:[]).map(function(k){return '<button class="btn sm" data-vch="'+k+'" data-i="'+i+'"'+(off&&k!=='down'&&k!=='remove'?' disabled':'')+'>'+t(CH_ACT[k][0][0],CH_ACT[k][0][1])+'</button>';}).join(' ')+'</li>';}).join('')+'</ul>'
        :'<p class="small">'+esc(t('Каналов WireGuard или OpenVPN на роутере нет. Добавьте канал кнопкой «Добавить VPN-канал».','The router has no WireGuard or OpenVPN channel. Add one with «Add a VPN channel».'))+'</p>')+
      '<p class="small"><button class="btn sm" data-vln-open>'+esc(PLN_TITLE)+'</button> '+esc(t(PLN_LABEL[0],PLN_LABEL[1]))+'</p>'+
      '<div role="status" data-vad="result"></div>';
    var box=c.modal({title:title,body:body});
    function run(p,k){
      var out=field(box,'result');busy=true;if(out)out.innerHTML='<p class="small">'+esc(t('Выполняется…','Running…'))+'</p>';
      return c.rpcCall('plain_channel',['profile','action'])(p.id,k).then(function(r){busy=false;
        if(r&&r.done===true){var m=t(CH_ACT[k][0][0],CH_ACT[k][0][1])+': '+(p.name||p.id);c.toast(esc(m));if(c.reloadInventory)c.reloadInventory();
          if(out)out.innerHTML='<p class="small" data-vch-done>'+esc(m)+' — '+esc(t('готово. Состояние обновится после следующей проверки.','done. The state updates after the next check.'))+'</p>';return r;}
        if(out)out.innerHTML='<p class="small" data-vch-refusal>'+chWhy(r)+'</p>';return r;},
        function(){busy=false;if(out)out.innerHTML='<p class="small"><b>PLAIN-CHANNEL-COMMAND-FAILED</b> — '+esc(t('нет ответа роутера: результат неизвестен. Обновите страницу и посмотрите состояние канала.','no answer from the router: the result is unknown. Reload the page and check the channel state.'))+'</p>';return null;});}
    function press(e){
      var b=e&&e.target&&e.target.closest?e.target.closest('[data-vch]'):null;
      if(!b&&e&&e.target&&e.target.closest&&e.target.closest('[data-vln-open]'))return plainLanes();
      if(!b||b.disabled)return;
      var p=list[+b.getAttribute('data-i')],k=b.getAttribute('data-vch');if(!p||!CH_ACT[k])return;
      if(busy){var out=field(box,'result');if(out)out.innerHTML='<p class="small">'+chWhy({code:'PLAIN-CHANNEL-BUSY'})+'</p>';return;}
      c.modal({title:t(CH_ACT[k][0][0],CH_ACT[k][0][1])+': '+esc(p.name||p.id),body:'<p>'+esc(t(CH_ACT[k][1][0],CH_ACT[k][1][1]))+'</p>',
        buttons:[{t:t('Отмена','Cancel')},{t:t(CH_ACT[k][0][0],CH_ACT[k][0][1]),cls:k==='down'||k==='remove'?'danger':'primary',fn:function(){return run(p,k);}}]});}
    if(box&&box.addEventListener)box.addEventListener('click',press);
    return box;}
  /* R31 (owner 09.11.2026): lanes on plain Linux/OpenWrt. The user picks the servers of the channels added here and the
     devices, destinations or interfaces of a lane; the router builds the kill switch, the lane routing, the lane DNS and the
     server ladder itself (plain_lanes RPC, write ACL). OFF by default; offered only inside the plain-OpenWrt channel panel
     (never on GL.iNet firmware, where the router refuses with PLAIN-OWNED-GL-FIRMWARE anyway). Every change asks for a
     confirmation. Developed and verified only in emulation; not tested on a real router (label below, Help «plain-lanes»). */
  var PLN_LABEL=['Разработано, проверено только в эмуляции, на реальном роутере не проверено; проверяется по запросу клиента.',
    'Developed, verified only in emulation; not tested on a real router; tested on a customer\'s request.'];
  var PLN_TITLE=t('Полосы обычного OpenWrt','Plain OpenWrt lanes');
  var PLN_WHY={
    'PLAIN-OWNED-OFF':['Режим полос выключен (по умолчанию). Включите его кнопкой «Включить режим полос».','The lanes mode is off (the default). Turn it on with «Turn the lanes mode on».'],
    'PLAIN-OWNED-GL-FIRMWARE':['Прошивка GL.iNet: здесь полосы строятся из туннелей GL (Пульт → Серверы → Полосы).','GL.iNet firmware: here the lanes are built from the GL tunnels (Console → Servers → Lanes).'],
    'PLAIN-OWNED-PLATFORM-UNKNOWN':['Прошивка не распознана как OpenWrt — ничего не сделано.','The firmware is not recognised as OpenWrt: nothing was done.'],
    'PLAIN-LANE-INVALID':['Поле полосы не принято (в скобках — какое).','A lane field was not accepted (which one: in brackets).'],
    'PLAIN-LANE-LIMIT':['Не больше 32 полос.','32 lanes at most.'],
    'PLAIN-LANE-NO-SERVER':['В лестнице полосы нет ни одного подходящего сервера.','The lane ladder has no usable server.'],
    'PLAIN-LANE-V6-UNSAFE':['Устройство задано только IP-адресом: добавьте его MAC, иначе другой протокол (IPv4/IPv6) уйдёт мимо полосы.','The device is named by an IP address only: add its MAC, otherwise its other protocol (IPv4/IPv6) would bypass the lane.'],
    'PLAIN-LANE-CONFIRM':['Изменение не подтверждено.','The change was not confirmed.'],
    'PLAIN-LANE-UNKNOWN':['Такой полосы нет — обновите окно.','No such lane: reopen the window.'],
    'PLAIN-LANE-BUSY':['Выполняется другое изменение полос. Повторите через несколько секунд.','Another lane change is running. Try again in a few seconds.'],
    'PLAIN-LANE-NO-CONNTRACK':['На роутере нет программы conntrack (пакет conntrack): без неё соединения, открытые до выключателя (flow offloading), шли бы мимо полосы. Поставьте: opkg install conntrack.','The router has no conntrack program (package conntrack): without it the connections opened before the kill switch (flow offloading) would bypass the lane. Install it: opkg install conntrack.'],
    'PLAIN-DNS-UNAVAILABLE':['DNS полосы невозможен: нет нужной возможности роутера (dnsmasq-full с nftset, nftables, зона lan) или DNS-сервер уже занят другой полосой или основным DNS.','The lane DNS is not possible: a router capability is missing (dnsmasq-full with nftset, nftables, zone lan) or the DNS server is used by another lane or the main DNS.'],
    'PLAIN-DOH-BESTEFFORT':['Для полосы по доменам подтвердите остаток: приложение со своим DNS-over-HTTPS на неизвестный адрес может обойти доменный список.','For a lane by domains confirm the residual: an app with its own DNS-over-HTTPS to an unknown address can bypass the domain list.'],
    'PLAIN-TABLE-CONFLICT':['На роутере уже есть чужие правила в номерах полос (mwan3, pbr или ручные ip rule) — ничего не записано.','The router already has foreign rules in the lane numbers (mwan3, pbr or manual ip rules): nothing was written.'],
    'PLAIN-KS-MISSING':['Аварийный выключатель полос на роутере неполный — полоса заблокирована (без интернета, никогда не через провайдера).','The lanes kill switch on the router is incomplete: the lane is blocked (no internet, never through the provider).'],
    'PLAIN-KS-STALE':['Аварийный выключатель полос отличается от записанного — полоса заблокирована.','The lanes kill switch differs from the saved one: the lane is blocked.'],
    'PLAIN-APPLY-FAILED':['Команда роутера вернула ошибку; полоса заблокирована, её клиенты без интернета до удаления полосы.','A router command failed; the lane is blocked, its clients have no internet until the lane is removed.'],
    'PLAIN-NFT-CHECK-FAILED':['nftables не принял файл правил — он не записан; полоса заблокирована.','nftables refused the rule file: it was not saved; the lane is blocked.'],
    'PLAIN-SERVER-IN-LANE':['Сервер ещё в лестнице полосы: сначала уберите полосу.','The server is still in a lane ladder: remove the lane first.']};
  var PLN_KIND={all:['Вся сеть интерфейса','A whole interface network'],devices:['Устройства (MAC, IP)','Devices (MAC, IP)'],
    dest:['Адреса назначения (IP, сети, домены)','Destinations (IP, networks, domains)'],vlan:['VLAN / гостевая сеть','VLAN / guest network']};
  var PLN_STATE={active:['работает','active'],pending:['создаётся','being created'],blocked:['заблокирована','blocked'],removing:['удаляется','being removed']};
  function plnWhy(r){var k=r&&c.codeOk(r.code)?r.code:'PLAIN-APPLY-FAILED',w=PLN_WHY[k]||PLN_WHY['PLAIN-APPLY-FAILED'];
    return cb(k)+' — '+t(w[0],w[1])+(r&&r.part?' ('+esc((r.lane?r.lane+' · ':'')+r.part)+')':'');}
  function plnRpc(action,lane,id,confirm){return c.rpcCall('plain_lanes',['action','lane','lane_id','confirm'])(action,lane||{},id||'',!!confirm);}
  function words(v){return String(v||'').split(/[\s,;]+/).filter(Boolean);}
  function plnLane(f,v){
    var kind=f.kind,items=words(f.sel),sel={kind:kind};
    if(kind==='devices'){sel.macs=items.filter(function(x){return /^[0-9a-f]{2}([:-][0-9a-f]{2}){5}$/i.test(x);}).map(function(x){return x.replace(/-/g,':');});
      var rest=items.filter(function(x){return sel.macs.indexOf(x.replace(/-/g,':'))<0;});sel.ips=rest.filter(function(x){return x.indexOf('/')<0;});sel.cidrs=rest.filter(function(x){return x.indexOf('/')>=0;});}
    else if(kind==='dest'){var ip=function(x){return /^[0-9.]+(\/\d+)?$/.test(x)||x.indexOf(':')>=0;};
      sel.ips=items.filter(function(x){return ip(x)&&x.indexOf('/')<0;});sel.cidrs=items.filter(function(x){return ip(x)&&x.indexOf('/')>=0;});sel.domainsets=items.filter(function(x){return !ip(x);});}
    else if(items.length||kind==='vlan')sel.ifaces=items;
    var wg=[],ov=[];(v.servers||[]).forEach(function(s,i){if(f.srv[i]){(s.protocol==='wireguard'?wg:ov).push(s.id);}});
    var chain={};if(wg.length)chain.p1={protocol:'wireguard',servers:wg};if(ov.length)chain[wg.length?'p2':'p1']={protocol:'openvpn',servers:ov};
    var lane={lane_id:f.lid,purpose:f.purpose,character:f.character,dns_mode:f.mode,selector:sel,dns:{resolvers:words(f.res)},chain:chain};
    if(f.residual)lane.accept_residual=true;
    return lane;}
  function plnForm(v,reopen){
    var used=(v.records||[]).map(function(r){return r.lane_id;}),lid='';
    for(var n=1;n<=32&&!lid;n++)if(used.indexOf('L'+n)<0)lid='L'+n;
    if(!lid){c.modal({title:PLN_TITLE,body:'<p>'+plnWhy({code:'PLAIN-LANE-LIMIT'})+'</p>'});return null;}
    var body='<p class="note"><b>'+esc(t(PLN_LABEL[0],PLN_LABEL[1]))+'</b></p>'+
      '<label class="small">'+t('Назначение','Purpose')+' <input type="text" maxlength="64" data-vad="purpose" placeholder="'+esc(t('Банк','Bank'))+'"></label> '+
      '<label class="small">'+t('Что идёт в полосу','What goes into the lane')+' <select data-vad="kind">'+['devices','dest','vlan','all'].map(function(k){return '<option value="'+k+'">'+esc(t(PLN_KIND[k][0],PLN_KIND[k][1]))+'</option>';}).join('')+'</select></label><br>'+
      '<label class="small">'+t('Список (MAC и IP устройств; IP, сети и домены назначения; интерфейсы VLAN — через пробел)','List (device MACs and IPs; destination IPs, networks and domains; VLAN interfaces - separated by spaces)')+' <input type="text" data-vad="sel"></label><br>'+
      '<label class="small">'+t('DNS-серверы полосы (через туннель)','Lane DNS servers (through the tunnel)')+' <input type="text" data-vad="res" placeholder="9.9.9.9"></label> '+
      '<label class="small">DNS <select data-vad="mode"><option value="strict">'+esc(t('строгий (по умолчанию)','strict (default)'))+'</option><option value="relaxed">'+esc(t('мягкий','relaxed'))+'</option></select></label> '+
      '<label class="small">'+t('Характер','Character')+' <select data-vad="character"><option value="normal">'+esc(t('обычная','normal'))+'</option><option value="stable">'+esc(t('стабильная (сама не возвращается)','stable (never returns by itself)'))+'</option><option value="fast">'+esc(t('быстрая','fast'))+'</option></select></label><br>'+
      '<p class="small">'+esc(t('Лестница серверов в порядке списка: сначала WireGuard (протокол 1), затем OpenVPN (протокол 2).','Server ladder in list order: WireGuard first (protocol 1), then OpenVPN (protocol 2).'))+'</p>'+
      ((v.servers||[]).length?(v.servers||[]).map(function(s,i){return '<label class="small"><input type="checkbox" data-vln-srv="'+i+'"> '+esc(s.name||s.id)+' · '+esc(s.protocol==='wireguard'?'WireGuard':'OpenVPN')+'</label>';}).join('<br>')
        :'<p class="small">'+esc(t('Каналов нет: сначала «Добавить VPN-канал».','No channels: use «Add a VPN channel» first.'))+'</p>')+
      '<p class="small"><label><input type="checkbox" data-vln-residual> '+esc(t('Понимаю остаток для доменов: строгий DNS закрывает DNS-over-TLS и известные DNS-over-HTTPS, но приложение со своим DoH на неизвестный адрес может обойти доменный список (только для полосы по доменам).',
        'I understand the residual for domains: strict DNS closes DNS-over-TLS and known DNS-over-HTTPS, but an app with its own DoH to an unknown address can bypass the domain list (domain lanes only).'))+'</label></p>'+
      '<div role="status" data-vad="result"></div>';
    var box=null;
    function read(){
      var g=function(n){var e=field(box,n);return e?e.value:'';},srv=[],res=box&&box.querySelector?box.querySelector('[data-vln-residual]'):null;
      (v.servers||[]).forEach(function(s,i){var e=box&&box.querySelector?box.querySelector('[data-vln-srv="'+i+'"]'):null;srv[i]=!!(e&&e.checked);});
      return plnLane({lid:lid,purpose:g('purpose').trim(),kind:g('kind')||'devices',sel:g('sel'),res:g('res'),mode:g('mode')||'strict',character:g('character')||'normal',srv:srv,residual:!!(res&&res.checked)},v);}
    function out(html){var o=field(box,'result');if(o)o.innerHTML=html;}
    function preview(){var lane=read();
      return plnRpc('preview',lane,'',true).then(function(r){
        if(r&&r.done===true){var l=r.lane||{},rule=l.rule||{};
          out('<p class="small" data-vln-preview>'+esc(t('Проверено, можно создавать: ','Checked, can be created: '))+esc(lane.lane_id)+' · '+esc(rule.kind||'')+' · '+esc(t('источников ','sources '))+esc(rule.from_count)+' · '+esc(t('назначений ','destinations '))+esc(rule.to_count)+
            ((l.notices||[]).length?' · '+esc(l.notices.join(', ')):'')+'</p><details><summary class="small">'+esc(t('Что будет записано (nftables)','What will be written (nftables)'))+'</summary><pre class="small">'+esc(r.ks||'')+esc(r.sel||'')+'</pre></details>');return r;}
        out('<p class="small" data-vln-refusal>'+plnWhy(r&&r.error?r.error:r)+'</p>');return r;},
        function(){out('<p class="small">'+plnWhy({code:'PLAIN-APPLY-FAILED'})+' '+esc(t('Нет ответа роутера.','No answer from the router.'))+'</p>');return null;});}
    function create(){var lane=read();
      return new Promise(function(resolve){
        c.modal({title:t('Создать полосу ','Create lane ')+esc(lane.lane_id),body:'<p>'+esc(t('Роутер запишет аварийный выключатель, маршрут и DNS полосы. Пока сервер не выбран, клиенты полосы без интернета (никогда не через провайдера).',
          'The router writes the lane kill switch, routing and DNS. Until a server is chosen the lane clients have no internet (never through the provider).'))+'</p><p class="note"><b>'+esc(t(PLN_LABEL[0],PLN_LABEL[1]))+'</b></p>',
          buttons:[{t:t('Отмена','Cancel'),fn:function(){resolve(null);}},{t:t('Создать','Create'),cls:'primary',fn:function(){
            return plnRpc('add',lane,'',true).then(function(r){
              if(r&&r.done===true){c.toast(esc(t('Полоса создана: ','Lane created: ')+lane.lane_id));reopen();resolve(r);return r;}
              out('<p class="small" data-vln-refusal>'+plnWhy(r)+'</p>');resolve(r);return r;},
              function(){out('<p class="small">'+plnWhy({code:'PLAIN-APPLY-FAILED'})+' '+esc(t('Нет ответа роутера: результат неизвестен, откройте окно заново.','No answer from the router: the result is unknown, reopen the window.'))+'</p>');resolve(null);return null;});}}]});});}
    box=c.modal({title:PLN_TITLE+' · '+lid,body:body,buttons:[{t:t('Отмена','Cancel')},{t:t('Проверить','Check'),keep:true,fn:preview},{t:t('Создать','Create'),cls:'primary',keep:true,fn:create}]});
    return box;}
  function plainLanes(){
    var box=c.modal({title:PLN_TITLE,body:'<p class="note" data-vln-label><b>'+esc(t(PLN_LABEL[0],PLN_LABEL[1]))+'</b></p><div data-vad="lanes"><p class="small">'+esc(t('Загрузка…','Loading…'))+'</p></div><div role="status" data-vad="result"></div>'});
    var view=null;
    function out(html){var o=field(box,'result');if(o)o.innerHTML=html;}
    function retired(){return typeof c.autoRetired==='function'&&c.autoRetired()===true&&typeof c.autoRetiredHTML==='function';}
    function draw(v){
      var el=field(box,'lanes');if(!el)return;
      if(!v||v.done!==true){el.innerHTML='<p class="small" data-vln-refusal>'+plnWhy(v)+'</p>';return;}
      var on=v.enabled===true;
      el.innerHTML='<p class="small">'+esc(t('Режим полос: ','Lanes mode: '))+'<b>'+esc(on?t('включён','on'):t('выключен (по умолчанию)','off (the default)'))+'</b> '+
        '<button class="btn sm" data-vln="'+(on?'disable':'enable')+'">'+esc(on?t('Выключить режим полос','Turn the lanes mode off'):t('Включить режим полос','Turn the lanes mode on'))+'</button></p>'+
        (on?'<p class="small" data-vln-auto>'+esc(t('Auto полос: ','Lanes Auto: '))+'<b>'+esc(v.auto===true?t('работает','running'):t('остановлен (запускаете только вы)','stopped (only you start it)'))+'</b> '+
          // a12-97 (review HELP-WIZ-96 W-14, owner 27.11 Auto stub): «Старт» of lanes Auto is kept but disabled with the stub code; Stop stays
          (v.auto!==true&&retired()?'<button class="btn sm" data-vln="start" disabled data-auto-retired-btn>'+esc(t('Старт','Start'))+'</button></p>'+c.autoRetiredHTML():
          '<button class="btn sm" data-vln="'+(v.auto===true?'stop':'start')+'">'+esc(v.auto===true?t('Стоп','Stop'):t('Старт','Start'))+'</button></p>'):'')+
        ((v.lanes||[]).length?'<ul data-vln-list>'+v.lanes.map(function(l,i){var st=PLN_STATE[l.state]||PLN_STATE.blocked,ch=(l.chain||[]).map(function(r){return (r.protocol==='wireguard'?'WireGuard':'OpenVPN')+': '+(r.servers||[]).join(' → ');}).join(' · ');
          return '<li class="small"><b>'+esc(l.lane_id)+'</b>'+(l.purpose?' «'+esc(l.purpose)+'»':'')+' · '+esc(t(st[0],st[1]))+' · '+esc((l.rule||{}).kind||'')+' · DNS '+esc(l.dns_mode||'')+' · '+esc(ch)+
            ((l.notices||[]).length?' · '+esc(l.notices.join(', ')):'')+' <button class="btn sm" data-vln="remove" data-i="'+i+'">'+esc(t('Удалить','Remove'))+'</button></li>';}).join('')+'</ul>'
          :'<p class="small">'+esc(t('Полос пока нет.','No lanes yet.'))+'</p>')+
        (on?'<button class="btn" data-vln="add">+ '+esc(t('Новая полоса','New lane'))+'</button>':'')+
        (v.error?'<p class="small">'+plnWhy(v.error)+'</p>':'');}
    function load(){return plnRpc('view').then(function(v){view=v;draw(v);return v;},function(){draw({code:'PLAIN-APPLY-FAILED'});return null;});}
    function confirmRun(title,text,action,id){
      c.modal({title:title,body:'<p>'+esc(text)+'</p>',buttons:[{t:t('Отмена','Cancel')},{t:title,cls:action==='enable'||action==='start'?'primary':'danger',fn:function(){
        return plnRpc(action,{},id,true).then(function(r){if(r&&r.done===true){c.toast(esc(title));return load();}out('<p class="small" data-vln-refusal>'+plnWhy(r)+'</p>');return r;},
          function(){out('<p class="small">'+plnWhy({code:'PLAIN-APPLY-FAILED'})+'</p>');return null;});}}]});}
    function press(e){
      var b=e&&e.target&&e.target.closest?e.target.closest('[data-vln]'):null;if(!b||!view)return;
      var k=b.getAttribute('data-vln');
      if(k==='add')return plnForm(view,load);
      if(k==='enable')return confirmRun(t('Включить режим полос','Turn the lanes mode on'),t('Программа сможет сама строить полосы на этом роутере. ','The program may build lanes on this router by itself. ')+t(PLN_LABEL[0],PLN_LABEL[1]),'enable','');
      if(k==='start'&&retired())return out(c.autoRetiredHTML());  // a12-97 W-14: Auto is off in this release - nothing is sent
      if(k==='start')return confirmRun(t('Старт Auto полос','Start lanes Auto'),t('Auto будет само выбирать сервер каждой полосы по её лестнице и переключать при отказе. Без сервера полоса без интернета, никогда не через провайдера. ','Auto picks the server of every lane by its ladder and switches on a failure. Without a server a lane has no internet, never the provider line. ')+t(PLN_LABEL[0],PLN_LABEL[1]),'start','');
      if(k==='stop')return confirmRun(t('Стоп Auto полос','Stop lanes Auto'),t('Auto полос больше ничего не переключает; текущие маршруты и аварийный выключатель остаются.','Lanes Auto switches nothing any more; the current routes and the kill switch stay.'),'stop','');
      if(k==='disable')return confirmRun(t('Выключить режим полос','Turn the lanes mode off'),t('Сначала удалите все полосы.','Remove every lane first.'),'disable','');
      if(k==='remove'){var l=(view.lanes||[])[+b.getAttribute('data-i')];if(!l)return;
        return confirmRun(t('Удалить полосу ','Remove lane ')+l.lane_id,t('Клиенты полосы снова пойдут в интернет обычным путём, без VPN этой полосы.','The lane clients go to the internet the usual way again, without this lane VPN.'),'remove',l.lane_id);}}
    if(box&&box.addEventListener)box.addEventListener('click',press);
    load();
    return box;}
  function open(a){
    if(a&&a.ch)return channels(a);
    var text=null,box=null,tok=0;
    var body='<p class="small">'+esc(t('Файл настроек от провайдера VPN: WireGuard (.conf) или OpenVPN (.ovpn со встроенными сертификатами). Программа принимает файл, только если понимает каждую строку; команды и ссылки на другие файлы не принимаются. Ключи и пароль не показываются и не попадают в журналы.',
      'The settings file from your VPN provider: WireGuard (.conf) or OpenVPN (.ovpn with inline certificates). The program accepts it only when it understands every line; commands and references to other files are refused. Keys and the password are never shown or logged.'))+'</p>'+
      '<label class="small">'+t('Тип','Type')+' <select data-vad="kind"><option value="wireguard">WireGuard (.conf)</option><option value="openvpn">OpenVPN (.ovpn)</option></select></label> '+
      '<label class="small">'+t('Файл','File')+' <input type="file" accept=".conf,.ovpn,.txt" data-vad="file"></label><br>'+
      '<label class="small">'+t('Имя канала','Channel name')+' <input type="text" maxlength="11" autocomplete="off" spellcheck="false" data-vad="name" placeholder="vpn1"></label> '+
      '<label class="small">'+t('Логин (OpenVPN)','User name (OpenVPN)')+' <input type="text" maxlength="256" autocomplete="off" data-vad="user"></label> '+
      '<label class="small">'+t('Пароль (OpenVPN)','Password (OpenVPN)')+' <input type="password" maxlength="256" autocomplete="new-password" data-vad="pass"></label>'+
      '<div role="status" data-vad="result"></div>';
    function clear(){var u=field(box,'user'),p=field(box,'pass');if(p)p.value='';if(u)u.value='';}
    function request(checkOnly){
      var kind=field(box,'kind'),name=field(box,'name'),user=field(box,'user'),pass=field(box,'pass'),out=field(box,'result');
      if(text===null){if(out)out.innerHTML='<p class="small">'+esc(t('Выберите файл.','Choose the file.'))+'</p>';return Promise.resolve(null);}
      var args=[kind?kind.value:'',name?name.value.trim():'',text,user?user.value:'',pass?pass.value:'',!!checkOnly];
      if(!checkOnly)clear();
      return c.rpcCall('channel_import',['kind','name','file','username','password','check_only']).apply(null,args).then(function(r){
        if(r&&r.saved===true){text=null;if(c.reloadInventory)c.reloadInventory();c.toast(t('Канал добавлен: ','Channel added: ')+esc(r.name||''));
          c.modal({title:TITLE,body:(r.notice&&WHY[r.notice]?'<p data-vad-notice>'+cb(r.notice)+' — '+why({code:r.notice})+'</p>':'')+'<p>'+esc(t('Канал создан. Страница перезагрузится; затем выберите его основным или резервным в мастере настройки (Настройки → Режим и Auto → пара).',
            'The channel is created. The page reloads; then choose it as primary or reserve in the setup wizard (Settings → Mode and Auto → pair).'))+'</p>'+summaryHTML(r.summary),
            buttons:[{t:t('Перезагрузить страницу','Reload the page'),fn:function(){reload();}}]});return r;}
        if(r&&r.checked===true){if(out)out.innerHTML='<p class="small">'+esc(t('Файл проверен, можно добавлять:','The file is checked and can be added:'))+'</p>'+summaryHTML(r.summary);return r;}
        if(out)out.innerHTML='<p class="small" data-vad-refusal>'+cb(code(r))+' — '+why(r)+'</p>';return r;},
        function(){if(out)out.innerHTML='<p class="small" data-vad-unknown>'+cb('RPC-BRIDGE-UNCONFIRMED')+' — '+esc(t('нет ответа роутера: результат неизвестен, канал мог добавиться. Обновите страницу и проверьте список каналов.','no answer from the router: the result is unknown, the channel may have been added. Reload the page and check the channel list.'))+'</p>';return null;});}
    box=c.modal({title:TITLE,body:body,buttons:[{t:t('Отмена','Cancel'),fn:function(){clear();text=null;}},
      {t:t('Проверить','Check'),keep:true,fn:function(){return request(true);}},{t:t('Добавить','Add'),cls:'primary',keep:true,fn:function(){return request(false);}}]});
    var input=field(box,'file');
    if(input&&input.addEventListener)input.addEventListener('change',function(){
      var f=input.files&&input.files[0],kind=field(box,'kind'),name=field(box,'name');
      text=null;var mine=++tok;
      if(!f)return;
      if(kind&&/\.ovpn$/i.test(f.name))kind.value='openvpn';
      if(kind&&/\.conf$/i.test(f.name))kind.value='wireguard';
      if(name&&!name.value){var n=f.name.replace(/\.[^.]*$/,'').replace(/[^A-Za-z0-9_]/g,'_').replace(/^[^A-Za-z]+/,'');name.value=n.slice(0,11);}
      if(f.size>49152){text=null;var out=field(box,'result');if(out)out.innerHTML='<p class="small"><b>VPN-IMPORT-TOO-LARGE</b> — '+why({code:'VPN-IMPORT-TOO-LARGE'})+'</p>';return;}
      var reader=new FileReader();reader.onload=function(){if(mine===tok)text=String(reader.result||'');};
      reader.onerror=function(){if(mine!==tok)return;text=null;var o=field(box,'result');if(o)o.innerHTML='<p class="small"><b>VPN-IMPORT-NOT-TEXT</b> — '+why({code:'VPN-IMPORT-NOT-TEXT'})+'</p>';};reader.readAsText(f);});
    return box;}
  /* Recommendation block for people without a VPN provider (owner 09.11.2026): plain text and one link, no network request,
     no tracking. The referral disclosure sits right after the link in normal text size. Text source: router/vpn_reco.json. */
  var RECO=__VPN_RECO__;
  function reco(){
    var r=RECO[t('ru','en')];
    return '<button class="btn" data-act="vpnadd">+ '+esc(TITLE)+'</button><div class="note" data-reco-box><p><b>'+esc(r.lead)+'</b> '+esc(r.body)+'</p><p><a href="'+esc(RECO.url)+'" target="_blank" rel="noopener noreferrer sponsored">'+esc(r.link)+'</a></p><p>'+esc(r.disclosure)+'</p></div>';
  }
  return {open:open,why:why,summaryHTML:summaryHTML,chWhy:chWhy,reco:reco,plainLanes:plainLanes,plnLane:plnLane,plnWhy:plnWhy};
}
