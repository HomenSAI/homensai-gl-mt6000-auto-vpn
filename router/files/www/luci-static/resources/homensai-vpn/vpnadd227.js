// HomenS.AI VPN · © 2026 Serhii Khomenko · https://homensai.com/
'use strict';
'require baseclass';
return baseclass.extend({create:function(ctx){
function vadCreate(c){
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
'<div role="status" data-vad="result"></div>';
var box=c.modal({title:title,body:body});
function run(p,k){
var out=field(box,'result');busy=true;if(out)out.innerHTML='<p class="small">'+esc(t('Выполняется…','Running…'))+'</p>';
return c.rpcCall('plain_channel',['profile','action'])(p.id,k).then(function(r){busy=false;
if(r&&r.done===true){var m=t(CH_ACT[k][0][0],CH_ACT[k][0][1])+': '+(p.name||p.id);c.toast(esc(m));
if(out)out.innerHTML='<p class="small" data-vch-done>'+esc(m)+' — '+esc(t('готово. Состояние обновится после следующей проверки.','done. The state updates after the next check.'))+'</p>';return r;}
if(out)out.innerHTML='<p class="small" data-vch-refusal>'+chWhy(r)+'</p>';return r;},
function(){busy=false;if(out)out.innerHTML='<p class="small"><b>PLAIN-CHANNEL-COMMAND-FAILED</b> — '+esc(t('нет ответа роутера: результат неизвестен. Обновите страницу и посмотрите состояние канала.','no answer from the router: the result is unknown. Reload the page and check the channel state.'))+'</p>';return null;});}
function press(e){
var b=e&&e.target&&e.target.closest?e.target.closest('[data-vch]'):null;if(!b||b.disabled)return;
var p=list[+b.getAttribute('data-i')],k=b.getAttribute('data-vch');if(!p||!CH_ACT[k])return;
if(busy){var out=field(box,'result');if(out)out.innerHTML='<p class="small">'+chWhy({code:'PLAIN-CHANNEL-BUSY'})+'</p>';return;}
c.modal({title:t(CH_ACT[k][0][0],CH_ACT[k][0][1])+': '+esc(p.name||p.id),body:'<p>'+esc(t(CH_ACT[k][1][0],CH_ACT[k][1][1]))+'</p>',
buttons:[{t:t('Отмена','Cancel')},{t:t(CH_ACT[k][0][0],CH_ACT[k][0][1]),cls:k==='down'||k==='remove'?'danger':'primary',fn:function(){return run(p,k);}}]});}
if(box&&box.addEventListener)box.addEventListener('click',press);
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
if(r&&r.saved===true){text=null;c.toast(t('Канал добавлен: ','Channel added: ')+esc(r.name||''));
c.modal({title:TITLE,body:(r.notice&&WHY[r.notice]?'<p data-vad-notice><b>'+esc(r.notice)+'</b> — '+why({code:r.notice})+'</p>':'')+'<p>'+esc(t('Канал создан. Страница перезагрузится; затем выберите его основным или резервным в мастере настройки (Настройки → Каналы).',
'The channel is created. The page reloads; then choose it as primary or reserve in the setup wizard (Settings → Channels).'))+'</p>'+summaryHTML(r.summary),
buttons:[{t:t('Перезагрузить страницу','Reload the page'),fn:function(){reload();}}]});return r;}
if(r&&r.checked===true){if(out)out.innerHTML='<p class="small">'+esc(t('Файл проверен, можно добавлять:','The file is checked and can be added:'))+'</p>'+summaryHTML(r.summary);return r;}
if(out)out.innerHTML='<p class="small" data-vad-refusal><b>'+esc(code(r))+'</b> — '+why(r)+'</p>';return r;},
function(){if(out)out.innerHTML='<p class="small"><b>VPN-IMPORT-WRITE-FAILED</b> — '+esc(t('нет ответа роутера; обновите страницу и проверьте список каналов.','no answer from the router; reload the page and check the channel list.'))+'</p>';return null;});}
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
var RECO={"url":"https://refer-nordvpn.com/liqTkpmetbE","ru":{"lead":"Нет VPN-провайдера? Рекомендую NordVPN.","body":"Зарегистрируйтесь по ссылке — в личном кабинете NordVPN есть всё, что нужно для работы с программой: файлы OpenVPN (.ovpn) и отдельные логин и пароль для ручной настройки (service credentials). На роутерах GL.iNet NordVPN также настраивается прямо в панели GL.iNet.","link":"Зарегистрироваться в NordVPN ↗","disclosure":"Реферальная ссылка: если вы оформите подписку по ней, автор программы может получить вознаграждение от NordVPN. Программа работает с любым провайдером WireGuard или OpenVPN."},"en":{"lead":"No VPN provider yet? I recommend NordVPN.","body":"Sign up through the link — your NordVPN account has everything this program needs: OpenVPN files (.ovpn) and a separate user name and password for manual setup (service credentials). On GL.iNet routers NordVPN can also be set up right in the GL.iNet panel.","link":"Sign up for NordVPN ↗","disclosure":"Referral link: if you subscribe through it, the author of the program may receive a reward from NordVPN. The program works with any WireGuard or OpenVPN provider."}};
function reco(){
var r=RECO[t('ru','en')];
return '<button class="btn" data-act="vpnadd">+ '+esc(TITLE)+'</button><div class="note" data-reco-box><p><b>'+esc(r.lead)+'</b> '+esc(r.body)+'</p><p><a href="'+esc(RECO.url)+'" target="_blank" rel="noopener noreferrer sponsored">'+esc(r.link)+'</a></p><p>'+esc(r.disclosure)+'</p></div>';
}
return {open:open,why:why,summaryHTML:summaryHTML,chWhy:chWhy,reco:reco};
}

return vadCreate(ctx);
}});
