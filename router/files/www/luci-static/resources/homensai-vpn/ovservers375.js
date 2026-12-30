// HomenS.AI VPN · © 2026 Serhii Khomenko · https://homensai.com/
'use strict';
'require baseclass';
return baseclass.extend({create:function(ctx){
var SRV_PLACES={"c":{"ad":["Andorra","Андорра"],"ae":["United Arab Emirates","ОАЭ"],"af":["Afghanistan","Афганистан"],"ag":["Antigua and Barbuda","Антигуа и Барбуда"],"ai":["Anguilla","Ангилья"],"al":["Albania","Албания"],"am":["Armenia","Армения"],"ao":["Angola","Ангола"],"aq":["Antarctica","Антарктида"],"ar":["Argentina","Аргентина"],"as":["American Samoa","Американское Самоа"],"at":["Austria","Австрия"],"au":["Australia","Австралия"],"aw":["Aruba","Аруба"],"ax":["Aland Islands","Аландские острова"],"az":["Azerbaijan","Азербайджан"],"ba":["Bosnia and Herzegovina","Босния и Герцеговина"],"bb":["Barbados","Барбадос"],"bd":["Bangladesh","Бангладеш"],"be":["Belgium","Бельгия"],"bf":["Burkina Faso","Буркина-Фасо"],"bg":["Bulgaria","Болгария"],"bh":["Bahrain","Бахрейн"],"bi":["Burundi","Бурунди"],"bj":["Benin","Бенин"],"bl":["Saint Barthelemy","Сен-Бартелеми"],"bm":["Bermuda","Бермуды"],"bn":["Brunei","Бруней"],"bo":["Bolivia","Боливия"],"bq":["Caribbean Netherlands","Бонайре, Синт-Эстатиус и Саба"],"br":["Brazil","Бразилия"],"bs":["Bahamas","Багамы"],"bt":["Bhutan","Бутан"],"bv":["Bouvet Island","Остров Буве"],"bw":["Botswana","Ботсвана"],"by":["Belarus","Беларусь"],"bz":["Belize","Белиз"],"ca":["Canada","Канада"],"cc":["Cocos (Keeling) Islands","Кокосовые острова"],"cd":["DR Congo","ДР Конго"],"cf":["Central African Republic","ЦАР"],"cg":["Republic of the Congo","Республика Конго"],"ch":["Switzerland","Швейцария"],"ci":["Cote d'Ivoire","Кот-д'Ивуар"],"ck":["Cook Islands","Острова Кука"],"cl":["Chile","Чили"],"cm":["Cameroon","Камерун"],"cn":["China","Китай"],"co":["Colombia","Колумбия"],"cr":["Costa Rica","Коста-Рика"],"cu":["Cuba","Куба"],"cv":["Cabo Verde","Кабо-Верде"],"cw":["Curacao","Кюрасао"],"cx":["Christmas Island","Остров Рождества"],"cy":["Cyprus","Кипр"],"cz":["Czechia","Чехия"],"de":["Germany","Германия"],"dj":["Djibouti","Джибути"],"dk":["Denmark","Дания"],"dm":["Dominica","Доминика"],"do":["Dominican Republic","Доминиканская Республика"],"dz":["Algeria","Алжир"],"ec":["Ecuador","Эквадор"],"ee":["Estonia","Эстония"],"eg":["Egypt","Египет"],"eh":["Western Sahara","Западная Сахара"],"er":["Eritrea","Эритрея"],"es":["Spain","Испания"],"et":["Ethiopia","Эфиопия"],"eu":["European Union","Евросоюз"],"fi":["Finland","Финляндия"],"fj":["Fiji","Фиджи"],"fk":["Falkland Islands","Фолклендские острова"],"fm":["Micronesia","Микронезия"],"fo":["Faroe Islands","Фарерские острова"],"fr":["France","Франция"],"ga":["Gabon","Габон"],"gb":["United Kingdom","Великобритания"],"gd":["Grenada","Гренада"],"ge":["Georgia","Грузия"],"gf":["French Guiana","Французская Гвиана"],"gg":["Guernsey","Гернси"],"gh":["Ghana","Гана"],"gi":["Gibraltar","Гибралтар"],"gl":["Greenland","Гренландия"],"gm":["Gambia","Гамбия"],"gn":["Guinea","Гвинея"],"gp":["Guadeloupe","Гваделупа"],"gq":["Equatorial Guinea","Экваториальная Гвинея"],"gr":["Greece","Греция"],"gs":["South Georgia and the South Sandwich Islands","Южная Георгия и Южные Сандвичевы острова"],"gt":["Guatemala","Гватемала"],"gu":["Guam","Гуам"],"gw":["Guinea-Bissau","Гвинея-Бисау"],"gy":["Guyana","Гайана"],"hk":["Hong Kong","Гонконг"],"hm":["Heard Island and McDonald Islands","Остров Херд и острова Макдональд"],"hn":["Honduras","Гондурас"],"hr":["Croatia","Хорватия"],"ht":["Haiti","Гаити"],"hu":["Hungary","Венгрия"],"id":["Indonesia","Индонезия"],"ie":["Ireland","Ирландия"],"il":["Israel","Израиль"],"im":["Isle of Man","Остров Мэн"],"in":["India","Индия"],"io":["British Indian Ocean Territory","Британская территория в Индийском океане"],"iq":["Iraq","Ирак"],"ir":["Iran","Иран"],"is":["Iceland","Исландия"],"it":["Italy","Италия"],"je":["Jersey","Джерси"],"jm":["Jamaica","Ямайка"],"jo":["Jordan","Иордания"],"jp":["Japan","Япония"],"ke":["Kenya","Кения"],"kg":["Kyrgyzstan","Киргизия"],"kh":["Cambodia","Камбоджа"],"ki":["Kiribati","Кирибати"],"km":["Comoros","Коморы"],"kn":["Saint Kitts and Nevis","Сент-Китс и Невис"],"kp":["North Korea","КНДР"],"kr":["South Korea","Южная Корея"],"kw":["Kuwait","Кувейт"],"ky":["Cayman Islands","Каймановы острова"],"kz":["Kazakhstan","Казахстан"],"la":["Laos","Лаос"],"lb":["Lebanon","Ливан"],"lc":["Saint Lucia","Сент-Люсия"],"li":["Liechtenstein","Лихтенштейн"],"lk":["Sri Lanka","Шри-Ланка"],"lr":["Liberia","Либерия"],"ls":["Lesotho","Лесото"],"lt":["Lithuania","Литва"],"lu":["Luxembourg","Люксембург"],"lv":["Latvia","Латвия"],"ly":["Libya","Ливия"],"ma":["Morocco","Марокко"],"mc":["Monaco","Монако"],"md":["Moldova","Молдова"],"me":["Montenegro","Черногория"],"mf":["Saint Martin","Сен-Мартен"],"mg":["Madagascar","Мадагаскар"],"mh":["Marshall Islands","Маршалловы Острова"],"mk":["North Macedonia","Северная Македония"],"ml":["Mali","Мали"],"mm":["Myanmar","Мьянма"],"mn":["Mongolia","Монголия"],"mo":["Macao","Макао"],"mp":["Northern Mariana Islands","Северные Марианские острова"],"mq":["Martinique","Мартиника"],"mr":["Mauritania","Мавритания"],"ms":["Montserrat","Монтсеррат"],"mt":["Malta","Мальта"],"mu":["Mauritius","Маврикий"],"mv":["Maldives","Мальдивы"],"mw":["Malawi","Малави"],"mx":["Mexico","Мексика"],"my":["Malaysia","Малайзия"],"mz":["Mozambique","Мозамбик"],"na":["Namibia","Намибия"],"nc":["New Caledonia","Новая Каледония"],"ne":["Niger","Нигер"],"nf":["Norfolk Island","Остров Норфолк"],"ng":["Nigeria","Нигерия"],"ni":["Nicaragua","Никарагуа"],"nl":["Netherlands","Нидерланды"],"no":["Norway","Норвегия"],"np":["Nepal","Непал"],"nr":["Nauru","Науру"],"nu":["Niue","Ниуэ"],"nz":["New Zealand","Новая Зеландия"],"om":["Oman","Оман"],"pa":["Panama","Панама"],"pe":["Peru","Перу"],"pf":["French Polynesia","Французская Полинезия"],"pg":["Papua New Guinea","Папуа — Новая Гвинея"],"ph":["Philippines","Филиппины"],"pk":["Pakistan","Пакистан"],"pl":["Poland","Польша"],"pm":["Saint Pierre and Miquelon","Сен-Пьер и Микелон"],"pn":["Pitcairn Islands","Острова Питкэрн"],"pr":["Puerto Rico","Пуэрто-Рико"],"ps":["Palestine","Палестина"],"pt":["Portugal","Португалия"],"pw":["Palau","Палау"],"py":["Paraguay","Парагвай"],"qa":["Qatar","Катар"],"re":["Reunion","Реюньон"],"ro":["Romania","Румыния"],"rs":["Serbia","Сербия"],"ru":["Russia","Россия"],"rw":["Rwanda","Руанда"],"sa":["Saudi Arabia","Саудовская Аравия"],"sb":["Solomon Islands","Соломоновы Острова"],"sc":["Seychelles","Сейшельские Острова"],"sd":["Sudan","Судан"],"se":["Sweden","Швеция"],"sg":["Singapore","Сингапур"],"sh":["Saint Helena","Остров Святой Елены"],"si":["Slovenia","Словения"],"sj":["Svalbard and Jan Mayen","Шпицберген и Ян-Майен"],"sk":["Slovakia","Словакия"],"sl":["Sierra Leone","Сьерра-Леоне"],"sm":["San Marino","Сан-Марино"],"sn":["Senegal","Сенегал"],"so":["Somalia","Сомали"],"sr":["Suriname","Суринам"],"ss":["South Sudan","Южный Судан"],"st":["Sao Tome and Principe","Сан-Томе и Принсипи"],"sv":["El Salvador","Сальвадор"],"sx":["Sint Maarten","Синт-Мартен"],"sy":["Syria","Сирия"],"sz":["Eswatini","Эсватини"],"tc":["Turks and Caicos Islands","Теркс и Кайкос"],"td":["Chad","Чад"],"tf":["French Southern Territories","Французские Южные территории"],"tg":["Togo","Того"],"th":["Thailand","Таиланд"],"tj":["Tajikistan","Таджикистан"],"tk":["Tokelau","Токелау"],"tl":["Timor-Leste","Восточный Тимор"],"tm":["Turkmenistan","Туркмения"],"tn":["Tunisia","Тунис"],"to":["Tonga","Тонга"],"tr":["Turkey","Турция"],"tt":["Trinidad and Tobago","Тринидад и Тобаго"],"tv":["Tuvalu","Тувалу"],"tw":["Taiwan","Тайвань"],"tz":["Tanzania","Танзания"],"ua":["Ukraine","Украина"],"ug":["Uganda","Уганда"],"um":["U.S. Minor Outlying Islands","Внешние малые острова США"],"us":["United States","США"],"uy":["Uruguay","Уругвай"],"uz":["Uzbekistan","Узбекистан"],"va":["Vatican City","Ватикан"],"vc":["Saint Vincent and the Grenadines","Сент-Винсент и Гренадины"],"ve":["Venezuela","Венесуэла"],"vg":["British Virgin Islands","Британские Виргинские острова"],"vi":["U.S. Virgin Islands","Виргинские Острова (США)"],"vn":["Vietnam","Вьетнам"],"vu":["Vanuatu","Вануату"],"wf":["Wallis and Futuna","Уоллис и Футуна"],"ws":["Samoa","Самоа"],"ye":["Yemen","Йемен"],"yt":["Mayotte","Майотта"],"za":["South Africa","Южная Африка"],"zm":["Zambia","Замбия"],"zw":["Zimbabwe","Зимбабве"]}};
function svCreate(c){
var t=c.t,esc=function(v){return c.esc(String(v==null?'':v));},H={},ru=t(1,0)===1;
var PN={wg:'WireGuard',ovpn:'OpenVPN'},PS=['wg','ovpn'];
/* the codes of the contract the error table of an older page may not have yet; the table wins (a12-94 A-15: codeLn takes the table first) */
var CODES={'VPN-OWN-177':['Сервер добавлен в копию модуля.','The server was added to the module copy.'],'VPN-OWN-178':['Сервер удалён из копии модуля (в GL ничего не меняется).','The server was removed from the module copy (nothing changes in GL).'],
'VPN-OWN-179':['Несущий сервер уходит: сначала линия переходит на следующий живой сервер.','The carrying server leaves: the line first moves to the next live server.'],'VPN-OWN-180':['Отказ: линия осталась бы без единого включённого сервера.','Refused: the line would have no switched-on server left.'],
'VPN-OWN-181':['Такой сервер уже есть (тот же адрес, порт и ключ).','This server already exists (same address, port and key).'],'VPN-OWN-182':['Ключ не похож на ключ WireGuard.','Not a WireGuard key.'],
'VPN-OWN-183':['Файл не разобран.','The file was not parsed.'],'VPN-OWN-580':['Новый аккаунт OpenVPN создан из файла .ovpn.','A new OpenVPN account was created from the .ovpn file.'],'VPN-OWN-581':['Нужны логин и пароль OpenVPN нового аккаунта.','The OpenVPN login and password of the new account are needed.'],'VPN-OWN-582':['Этот поставщик больше не обслуживает OpenVPN.','This provider no longer serves OpenVPN.'],'VPN-OWN-583':['Предел одновременных сеансов аккаунта: новый сеанс ждёт.','The account\'s limit of simultaneous sessions: a new session waits.'],'VPN-OWN-584':['Поставщик аккаунта OpenVPN задан.','The provider of the OpenVPN account is set.'],'VPN-OWN-184':['Порядок серверов сохранён: действует со следующего перебора.','The order of servers is saved: it applies from the next walk.'],
'VPN-OWN-185':['Имя хоста переведено в IPv4.','The host name was resolved to IPv4.'],'VPN-OWN-193':['Правка отклонена: ничего не записано.','The edit was refused: nothing was written.'],'VPN-OWN-191':['Линия включена или выключена.','The lane was switched on or off.'],
'VPN-OWN-192':['Файлы разобраны.','The files were parsed.'],'VPN-OWN-170':['Модуль сохранил собственную копию данных VPN.','The module saved its own copy of the VPN data.'],'VPN-OWN-048':['Модуль занят, повторите.','The module is busy, repeat.'],
'VPN-OWN-011':['Сервер вне разрешённых стран линии.','The server is outside the countries of the line.'],'VPN-OWN-012':['Смена сервера внутри канала.','Change of the server inside the channel.'],'VPN-OWN-017':['Предел числа серверов или туннелей.','The limit of servers or tunnels.'],
'VPN-OWN-173':['Чтение данных GL идёт.','Reading the GL data.'],'VPN-OWN-171':['В GL нет данных VPN: копия не тронута.','GL has no VPN data: the copy is untouched.'],'VPN-OWN-034':['Канал переходит на другой протокол.','The channel moves to the other protocol.'],
'VPN-OWN-080':['Свой DNS линий работает: домены линии спрашиваются только через её туннель.','The lane DNS works: the domains of a lane are asked only through its tunnel.'],'VPN-OWN-082':['Устройство с DNS-over-HTTPS спрашивает имена мимо роутера: такие сайты идут через пару.','A device with DNS-over-HTTPS asks names past the router: such sites go through the pair.'],
'VPN-OWN-194':['Держим страну: ни один сервер страны не отвечает, линия ждёт без интернета (Kill Switch, мимо VPN и через другую страну — никогда).','Holding the country: no server of the country answers, the line waits without internet (kill switch; never outside the VPN nor through another country).'],
'VPN-OWN-195':['Линия ушла в другую страну по списку: прошло заданное время ожидания, уход разрешён настройкой.','The line left to another country of its list: the set waiting time passed, the setting allows leaving.'],
'VPN-OWN-196':['Линия снова идёт через сервер своей страны.','The line goes through a server of its own country again.'],
'VPN-OWN-320':['Линия из GL добавлена в копию модуля.','A GL lane was added to the module copy.'],'VPN-OWN-321':['Линия удалена из копии модуля: её трафик идёт через пару.','The lane was removed from the module copy: its traffic goes with the pair.'],
'VPN-OWN-322':['Замена копии из GL не выполнена: копия не тронута.','The copy was not replaced from GL: it is untouched.'],'VPN-OWN-323':['Прежняя копия модуля сохранена в резервный файл.','The copy before was saved to a backup file.'],
'VPN-OWN-016':['Копия модуля готова.','The module copy is ready.'],
'VPN-OWN-560':['Сеть перешла на резервного провайдера.','The network moved to the reserve provider.'],'VPN-OWN-562':['Резерв несёт сеть как мост после долгого простоя.','The reserve carries the network as a bridge after a long outage.'],
'VPN-OWN-565':['Поднятый туннель резервного провайдера не отвечает.','The kept-up tunnel of the reserve provider does not answer.'],'VPN-OWN-567':['Резервный провайдер поднят и отвечает.','The reserve provider is up and answers.'],
'VPN-OWN-571':['Резервный провайдер не выбран или не может работать (нет серверов).','No reserve provider is chosen or it cannot run (no servers).'],'VPN-OWN-572':['Резервный провайдер выбран: применён профиль его лимитов.','The reserve provider is chosen: its limit profile is applied.'],
'VPN-OWN-576':['Отказ: это тот же провайдер или аккаунт, что основной.','Refused: the same provider or account as the main one.'],
'VPN-OWN-660':['Аккаунт и его закрытый ключ удалены с роутера.','The account and its private key were removed from the router.'],'VPN-OWN-661':['Отказ: аккаунт ещё используется (серверы или туннели).','Refused: the account is still in use (servers or tunnels).'],
'VPN-OWN-662':['Линия создана.','The lane was created.'],'VPN-OWN-663':['Отказ: линия не создана, ничего не записано.','Refused: the lane was not created, nothing was written.']};
var WHY={op:['этой операции в бэкенде нет','the backend has no such operation'],unknown:['такого сервера или линии больше нет','no such server or line any more'],form:['неверный вид','wrong form'],name:['название не подходит','the name does not fit'],
host:['адрес не подходит: нужен IPv4 или имя хоста','the address does not fit: an IPv4 or a host name'],resolve:['имя хоста не разрешилось в IPv4','the host name has no IPv4'],port:['порт не подходит','the port does not fit'],key:['ключ не похож на ключ WireGuard','not a WireGuard key'],
psk:['предварительный ключ не подходит','the preshared key does not fit'],address:['адрес туннеля не подходит','the tunnel address does not fit'],country:['код страны не подходит','the country code does not fit'],account:['такого аккаунта нет','no such account'],
profile:['такого профиля нет','no such profile'],x509:['нужно имя сертификата сервера (verify-x509-name)','the server certificate name is needed (verify-x509-name)'],dup:['такой сервер уже есть','this server already exists'],limit:['больше предела','over the limit'],
empty_line:['линия осталась бы без серверов','the line would have no servers left'],carrying:['сервер несёт трафик или держит резерв: добавьте новый и удалите старый','the server carries traffic or the reserve: add a new one and remove the old one'],
lines:['такой линии нет','no such line'],pair:['у пары этого нет','the pair has no such setting'],stable:['линия «Стабильная» держит свою страну','a Stable lane keeps its country'],token:['разбор файлов истёк: загрузите файлы снова','the parsed files expired: load them again'],
pool:['городской пул без сервера','a city pool without a server'],revision:['копия на роутере изменилась','the copy on the router changed'],ops:['есть ошибки в изменениях','some changes have errors'],mode:['режим сейчас переключается','the mode is switching now'],
no_copy:['копии модуля ещё нет: нажмите «Обновить из GL»','there is no module copy yet: press «Update from GL»'],busy:['модуль занят','the module is busy'],write:['запись на флеш не удалась','writing to flash failed'],size:['файл слишком большой','the file is too big'],
zip:['архив не читается','the archive cannot be read'],zip_files:['в архиве слишком много файлов','too many files in the archive'],zip_bomb:['архив слишком велик после распаковки','the archive is too big unpacked'],zip_path:['в архиве недопустимые пути','the archive has forbidden paths'],
zip_encrypted:['архив под паролем','the archive has a password'],empty:['файл пустой','the file is empty'],type:['неизвестный вид файла','unknown file type'],missing:['файл не дошёл до роутера','the file did not reach the router'],client_cert:['нет сертификата клиента','no client certificate'],
profile_other:['другой поставщик (версии до -111; теперь такой файл создаёт новый аккаунт OpenVPN)','another provider (before -111; now such a file creates a new OpenVPN account)'],login:['нужны логин и пароль OpenVPN нового аккаунта','the OpenVPN login and password of the new account are needed'],login_bad:['логин или пароль не подходят (пусто, длиннее 256 байт или управляющие символы)','the login or the password does not fit (empty, longer than 256 bytes or control characters)'],provider:['такого поставщика или тарифа нет','no such provider or plan'],code:['сервер непригоден','the server is unusable'],off:['выключен','off'],unusable:['непригоден','unusable'],
hold:['в стране, которую держит линия, не осталось бы ни одного включённого сервера','the country the line holds would keep no switched-on server'],lane:['у линии порядок ухода — её «другая страна при отказе»','a lane leaves in the order of its «another country on failure»'],
after:['минуты: целое число от 1 до 1440','minutes: a whole number from 1 to 1440'],backup:['резервную копию записать не удалось (место или права на флеше)','the backup could not be written (space or rights on flash)'],
replace_mode:['режим «Свой VPN» не выключен: копия заменяется целиком только при выключенном режиме','«Own VPN» is not off: the copy is replaced as a whole only with the mode off'],
in_use:['аккаунт ещё используется: сначала удалите или перенесите его серверы','the account is still in use: first remove or move its servers'],list_form:['строки списка сайтов не подходят','lines of the site list do not fit'],
list_empty:['в списке нет ни одного сайта','the list has no site'],no_tunnel:['не выбран ни один туннель','no tunnel chosen'],proto:['два туннеля одного протокола: у линии не больше одного WireGuard и одного OpenVPN','two tunnels of one protocol: a lane has at most one WireGuard and one OpenVPN'],
unsupported:['этого бэкенд ещё не умеет','the backend cannot do this yet'],
same_account:['это основной провайдер или тот же аккаунт (общие лимиты и общий отказ)','this is the main provider or the same account (shared limits and shared failure)'],
no_servers:['у этого провайдера нет ни одного своего включённого сервера: сначала загрузите его файл','this provider has no switched-on server of its own: load its file first'],
not_reserve:['этот провайдер не резервный','this provider is not the reserve'],primary:['основной провайдер','the main provider'],tunnels:['больше туннелей не помещается','no room for one more tunnel']};
var NA={devices:['Позже: правил по устройствам и списка клиентов LAN в бэкенде этой версии нет.','Later: the backend of this version has no rules by device and no LAN client list.'],
create:['Позже: создания линии вручную в бэкенде этой версии нет (линии GL приходят через «Обновить из GL»).','Later: the backend of this version cannot create a lane by hand (the GL lanes come with «Update from GL»).'],gl:['Позже: импорта правил GL со страницы в бэкенде этой версии нет.','Later: the backend of this version has no import of GL rules from the page.'],
end:['Другого выбора («через пару») в этой версии нет.','There is no other choice («through the pair») in this version.'],auto:['Позже: линии «любой живой сервер страны» без списка в бэкенде этой версии нет.','Later: the backend of this version has no line «any live server of the country» without a list.'],
addr:['Окно адресов линии в этой сборке страницы не подключено.','The lane address window is not connected in this build of the page.'],profile:['Новый OpenVPN-профиль со страницы пока не создаётся.','A new OpenVPN profile cannot be created from the page yet.']};
function w2(o,k){return o[k]?t(o[k][0],o[k][1]):'';}
function why(k){return w2(WHY,k)||esc(k||'');}
function na(label,k,cls){return '<span class="na"><button type="button" class="btn sm '+(cls||'')+'" disabled>'+label+'</button> <span class="tiny mute">'+w2(NA,k)+'</span></span>';}
function arr(v){return Array.isArray(v)?v:[];}
function obj(v){return v&&typeof v==='object'&&!Array.isArray(v)?v:{};}
function num(v){return typeof v==='number'&&isFinite(v)?v:null;}
function str(v){return typeof v==='string'?v:'';}
function has(o,k){return Object.prototype.hasOwnProperty.call(o,k);}
function eq(a,b){return JSON.stringify(a)===JSON.stringify(b);}
function copy(x){return x===undefined?undefined:JSON.parse(JSON.stringify(x));}
function ids(v){return arr(v).filter(function(x,i,a){return typeof x==='string'&&a.indexOf(x)===i;});}
function pl(n,a,b,d,e1,e2){if(!ru)return n+' '+(n===1?e1:e2);var m=n%10,h=n%100;return n+' '+(m===1&&h!==11?a:m>=2&&m<=4&&(h<10||h>=20)?b:d);}
function nsrv(n){return pl(n,'сервер','сервера','серверов','server','servers');}
/* a12-98 U-12: the verb agrees with the number (RU 1 отвечает / 2 отвечают, EN 1 answers / 2 answer); the noun of a count is the same everywhere */
function nans(n){return ru?(n%10===1&&n%100!==11?'отвечает':'отвечают'):(n===1?'answers':'answer');}
function nsel(n){return nsrv(n).replace(/^[0-9]+ /,'')+t(' в составе',' in the line');}
function codeLn(k,extra,inl){
if(!/^[A-Z][A-Z0-9_-]{0,95}$/.test(k||''))return '';
var r=H.row?H.row(k):null,m=CODES[k],n=r&&r[1]!=null&&/^\d{3}-\d{3}-\d{3}$/.test(String(r[1]))?r[1]:/^VPN-OWN-\d{3}$/.test(k)?'005-015-'+k.slice(-3):H.num?H.num(k)||'':'';
/* a12-110 (final emulation report): a code the local table and the error rows do not know (the own VPN codes 175 / 055 / 073 / 079 / 056 …)
takes its decoding from the page's ONE code table (codeTitle: OV_TITLES + the error database) - never a bare code */
var ti=!m&&!r&&!extra&&H.title?H.title(k):'';
return '<span class="codeln"><a class="code" href="#" data-act="code" data-code="'+esc(k)+'">'+esc(k)+'</a>'+(n?' (<span class="mono">'+esc(n)+'</span>)':'')+(m||r||extra||ti?' — '+(extra||(r?esc(t(r[3],r[2])):m?t(m[0],m[1]):esc(ti))).replace(inl?/\.$/:/^$/,''):'')+'</span>';
}
/* ---------- countries: full names, an unknown code is shown as it is, never guessed ---------- */
var CN=typeof SRV_PLACES!=='undefined'&&SRV_PLACES.c?SRV_PLACES.c:{};
function known(k){return typeof k==='string'&&has(CN,k);}
function cn(k){return known(k)?CN[k][ru?1:0]+' ('+k+')':(k?k+' — ':'')+t('страна не определена','country unknown');}
function cnl(cs,any){return cs?cs.map(cn).join(', '):(any||t('любая страна','any country'));}
function inC(cs,k){return cs===null||cs===undefined||cs.indexOf(k)>=0;}
function ctySort(a){return a.sort(function(x,y){return cn(x).localeCompare(cn(y),ru?'ru':'en');});}
/* ---------- the reading (B) ---------- */
var B=null,E={},NEW=[],SEQ=0,ORD={wg:null,ovpn:null},F={wg:{c:'all',s:'all',q:''},ovpn:{c:'all',s:'all',q:''}};
var VIEW='srv',err=null,saving=false,loading=false,unknown=null,conf=[],msg='',errs=null;
function csOf(v){var a=ids(v);return v===null||v===undefined||(!Array.isArray(v))?null:a;}
function normServer(s){
s=obj(s);var p=s.proto==='ovpn'?'ovpn':s.proto==='wg'?'wg':null;if(!p||typeof s.id!=='string'||!s.id)return null;
return {id:s.id,proto:p,name:str(s.name)||str(s.host_name)||str(s.host)||s.id,rawname:str(s.name),host:str(s.host),host_name:str(s.host_name),port:num(s.port),transport:str(s.transport),country:str(s.country)||null,country_by:str(s.country_by)||null,
account:str(s.account),profiles:ids(s.profiles),psk:s.psk===true,origin:str(s.origin),enabled:s.enabled!==false,usable:s.usable!==false,code:str(s.code),leaving:s.leaving==='off'||s.leaving==='remove'?s.leaving:null,
state:['carrier','reserve','alive','pause','dead','checking','unknown','off'].indexOf(s.state)>=0?s.state:'unknown',pause_left:num(s.pause_left),checked_ago:num(s.checked_ago),n:num(s.n),
lines:arr(s.lines).map(obj).filter(function(x){return typeof x.tunnel==='string';}),carries:ids(s.carries),reserves:ids(s.reserves),answers:num(s.answers),failures:num(s.failures),first:num(s.first_answer_s),ping:num(s.ping_ms),pingAgo:num(s.ping_ago),
/* a12-112 loss: the background WAN loss check (ov_loss; absent = an older backend / never measured) */
loss:num(s.loss_pct),lossRtt:num(s.loss_rtt_ms),lossAgo:num(s.loss_ago),lossOld:s.loss_old===true,lossBad:s.loss_bad===true};
}
/* a12-82 «Держать страну»: absent = an older backend (nothing shown); Lua omits nulls, an empty list may come as {} */
function normHold(h,lane){
h=h&&typeof h==='object'&&!Array.isArray(h)?h:null;if(!h)return null;var a=num(h.after),to=Array.isArray(h.to)?ids(h.to):[];
return {on:h.on===true,country:typeof h.country==='string'&&h.country?h.country:null,leave:h.leave===true,after:a!==null&&a>=1&&a<=1440&&a===Math.floor(a)?a:30,to:!lane&&to.length?to:null,
state:['hold','wait','out','away'].indexOf(h.state)>=0?h.state:'off',code:/^VPN-OWN-\d{3}$/.test(str(h.code))?h.code:null,waited:num(h.waited),left:num(h.left)};
}
/* a13-152 «единое ядро»: the verdict of a line as the router's one state gives it (ov_state.overlay); absent = an older backend */
function normCore(c){c=c&&typeof c==='object'&&!Array.isArray(c)?c:null;if(!c)return null;var n=obj(c.servers);
return {state:str(c.state)||'unchecked',why:str(c.why),tunnel:str(c.tunnel),server:str(c.server),follow:c.follow===true,n:num(n.n),alive:num(n.alive),dead:num(n.dead)};}
function normLine(l){
l=obj(l);if(typeof l.line!=='string'||!l.line)return null;var f=l.fallback&&typeof l.fallback==='object'&&!Array.isArray(l.fallback)?l.fallback:null;
return {id:l.line,role:l.role==='lane'?'lane':'pair',set:str(l.set),name:str(l.name)||str(l.set)||l.line,enabled:l.enabled!==false,hasEnabled:typeof l.enabled==='boolean',order:num(l.order),active:str(l.active),primary:str(l.primary),end:str(l.end),off:str(l.off),
fallback:f?{on:f.on===true,countries:f.countries==null?null:csOf(f.countries)||[],locked:f.locked===true}:null,other_protocol:typeof l.other_protocol==='boolean'?l.other_protocol:null,reserve:typeof l.reserve==='boolean'?l.reserve:null,core:normCore(l.core),hold:normHold(l.hold,l.role==='lane'),
members:arr(l.members).map(obj).filter(function(m){return typeof m.tunnel==='string'&&(m.proto==='wg'||m.proto==='ovpn');}).map(function(m){var cs=m.countries;
return {tunnel:m.tunnel,proto:m.proto,dev:str(m.dev),server:str(m.server)||null,countries:Array.isArray(cs)&&cs.length?ids(cs):null,servers:ids(arr(m.servers).concat(arr(m.other))),walk:ids(m.walk),alive_n:num(m.alive_n),enabled_n:num(m.enabled_n),dormant:m.dormant===true};})};
}
/* a12-111 item 31: the block «Резервный провайдер» (servers_get 'providers' = ov_servers.providers_view; the op provider_reserve) */
function normProv(p){p=obj(p);if(typeof p.primary!=='string')return null;var st=obj(p.settings);
return {primary:p.primary,reserve:typeof p.reserve==='string'?p.reserve:'',state:str(p.state)||'none',code:str(p.code),bridge:p.bridge===true,for_s:num(p.for_s),keep_kind:ids(p.keep_kind),settings:st,
list:arr(p.list).map(obj).filter(function(x){return typeof x.name==='string';}).map(function(x){return {name:x.name,title:str(x.title)||x.name,role:x.role==='primary'||x.role==='reserve'?x.role:'none',wg:num(x.wg)||0,ovpn:num(x.ovpn)||0,ok:x.ok===true,why:str(x.why),code:str(x.code)};})};}
function norm(r){
r=obj(r);if(r.done!==true||num(r.rev)===null)return null;
var o=obj(r.order),sv=arr(r.servers).map(normServer).filter(Boolean),seen={};sv=sv.filter(function(s){if(has(seen,s.id))return false;seen[s.id]=1;return true;});
var ord={};PS.forEach(function(p){var x=obj(o[p]),a=ids(x.ids).filter(function(i){return has(seen,i);});sv.forEach(function(s){if(s.proto===p&&a.indexOf(s.id)<0)a.push(s.id);});ord[p]={mode:x.mode==='list'?'list':'fastest',own:x.mode_own===true,pin:typeof x.pin==='string'&&has(seen,x.pin)?x.pin:null,ids:a};});
return {rev:r.rev,mode:str(r.mode)||'unknown',limits:obj(r.limits),order:ord,servers:sv,lines:arr(r.lines).map(normLine).filter(Boolean),removed:arr(r.removed).map(obj).filter(function(x){return typeof x.key==='string';}),
accounts:arr(r.accounts).map(obj).filter(function(x){return typeof x.id==='string';}),profiles:arr(r.profiles).map(obj).filter(function(x){return typeof x.id==='string';}),last:obj(r.last_edit),unsupported:ids(r.unsupported),prov:normProv(r.providers),at:Date.now(),core:r.core&&typeof r.core==='object'&&!Array.isArray(r.core)?{fresh:r.core.fresh===true,age:num(r.core.age_s)||0,lim:num(r.core.stale_after_s)||30}:null};
}
/* a13-152 (Codex r2 14): the answer ages while the router does not answer - past the state's own limit nothing in it is called working */
function since(){return B?Math.max(0,(Date.now()-B.at)/1000):0;}
function oldCore(){return !!(B&&B.core&&(!B.core.fresh||B.core.age+since()>B.core.lim));}
function bs(id){return B.servers.filter(function(s){return s.id===id;})[0]||null;}
function bl(id){return B.lines.filter(function(l){return l.id===id;})[0]||null;}
function bm(tid){for(var i=0;i<B.lines.length;i++)for(var j=0;j<B.lines[i].members.length;j++)if(B.lines[i].members[j].tunnel===tid)return B.lines[i].members[j];return null;}
function bTun(s){var o=[];B.lines.forEach(function(l){l.members.forEach(function(m){if(m.proto===s.proto&&(m.servers.indexOf(s.id)>=0||s.lines.some(function(x){return x.tunnel===m.tunnel;})))o.push(m.tunnel);});});return o;}
function lanesOf(L){return L.filter(function(l){return l.role==='lane';}).sort(function(a,b){return (a.order==null?999:a.order)-(b.order==null?999:b.order);});}
/* ---------- the edits (E): kind|key -> {v, was}; base(kind,key) = the router's value, undefined = the target is gone ---------- */
/* a12-111 (owner 30.11, BACKLOG-110 items 28 + 30): the provider profile of an OpenVPN account - provider, pace, sessions, marks */
var PROV={nordvpn:'NordVPN',proton:'Proton VPN',mullvad:'Mullvad',other:['другой поставщик','another provider']};
function provName(id,plan){var n=PROV[id]||PROV.other;n=typeof n==='string'?n:t(n[0],n[1]);return n+(id==='proton'?' '+(plan==='plus'?'Plus':plan==='free'?'Free':t('(тариф не выбран — считается Free)','(no plan chosen — counted as Free)')):'');}
function provMin(s){return Math.round((num(s)||600)/60);}
function provTx(p){
p=obj(p);if(typeof p.provider!=='string')return '';
var pace=t('темп входов: ','login pace: ')+(num(p.pace_now)||'?')+t(' за ',' per ')+provMin(p.window_now)+t(' мин',' min')+(num(p.gap_now)?t(', промежуток ≥ ',', gap ≥ ')+p.gap_now+t(' с',' s'):'')+' ('+(p.pace_by==='provider'?t('профиль поставщика','provider profile'):t('настройки модуля','module settings'))+')';
var info=(num(p.info_pace)?p.info_pace+t(' входов за ',' logins per ')+provMin(p.info_window)+t(' мин',' min')+(num(p.info_gap)?t(', промежуток ≥ ',', gap ≥ ')+p.info_gap+t(' с',' s'):''):'');
var mark=p.pace_mark==='measured'?t('замерено: ','measured: ')+info+(p.info_src?' — '+esc(str(p.info_src)):''):p.pace_mark==='official'?t('официально: ','official: ')+info:t('не замерено','not measured')+(info?t(' (предложение: ',' (proposal: ')+info+')':'');
if(p.decided!==true)mark+=t(' — предложение, ждёт решения владельца',' — a proposal awaiting the owner\'s decision');
var ss=num(p.sessions)!==null?t('сеансов одновременно: не больше ','simultaneous sessions: at most ')+p.sessions+' ('+(p.sessions_mark==='official'?t('официально','official'):p.sessions_mark==='owner'?t('решение владельца 01.12','owner\'s decision 01.12'):t('не проверено — безопаснее одна','not checked — one is safest'))+')':t('сеансов одновременно: предел не известен','simultaneous sessions: no known limit');
return '<b>'+esc(provName(p.provider,p.plan))+'</b>'+(p.by==='user'?t(' (выбран вручную)',' (chosen by hand)'):'')+' · '+pace+' · '+mark+' · '+ss+(p.ovpn===false?' · '+codeLn('VPN-OWN-582'):'');
}
// a12-111 onesession (owner 01.12 ~12:40 / ~12:45): the account's simultaneous OpenVPN sessions (1..20) and «нужно N, разрешено M»
function needOf(a){var x=obj(obj(a).sessions_need);return num(x.need)!==null&&num(x.allowed)!==null?{need:x.need,allowed:x.allowed,wait:ids(x.wait)}:null;}
function needTx(a){var x=needOf(a);if(!x)return '';var over=x.need>x.allowed;
return ' · <span data-need'+(over?' class="badt"':'')+'>'+t('нужно ','needed ')+x.need+t(', разрешено ',', allowed ')+x.allowed+'</span>'+(over?' <span class="note warn small" data-need-warn>'+codeLn('VPN-OWN-587')+' '+t('Линии ждут: ','Lines wait: ')+esc(x.wait.map(function(c){var l=B.lines.filter(function(y){return y.id===c;})[0];return l?lname(l):c;}).join(', ')||'—')+'. '+t('Увеличьте «Одновременных сессий OpenVPN» у аккаунта (если тариф поставщика позволяет) или переведите линию на WireGuard.','Raise the account\'s «Simultaneous OpenVPN sessions» (when the provider plan allows it) or move the line to WireGuard.')+'</span>':'');}
function waitOf(l){for(var i=0;i<B.profiles.length;i++){var x=needOf(B.profiles[i]);if(x&&x.wait.indexOf(l.id)>=0)return x;}return null;}
function sessVal(v,a){return v===''||v==null?t('по умолчанию','default')+' ('+(num(obj(obj(a).provider).sessions)||2)+')':String(v);}
function sessDlg(id){
if(locked())return null;var pr=bp(id);if(!pr)return null;var p=obj(pr.provider),cur=val('sess',id),mx=num(p.sessions_max)||20;
var body='<p class="small">'+t('Профиль OpenVPN ','OpenVPN profile ')+'<b>'+esc(id)+'</b>: '+t('сейчас разрешено ','allowed now ')+(num(p.sessions)||2)+' ('+(p.sessions_by==='account'?t('ваше значение','your value'):p.sessions_by==='settings'?t('настройка по умолчанию','the default setting'):t('значение поставщика','the provider value'))+')'+needTx(pr)+'</p>'+
'<div class="f wide"><label class="lb" for="sv-sess">'+t('Одновременных сессий OpenVPN','Simultaneous OpenVPN sessions')+'</label><input id="sv-sess" type="number" min="1" max="'+mx+'" step="1" data-sn value="'+esc(cur===''||cur==null?'':cur)+'" placeholder="'+esc(t('по умолчанию','default'))+'"><span class="small badt" data-sn-bad></span></div>'+
'<p class="note small">'+t('1–'+mx+'; пусто — значение поставщика (NordVPN 2, Proton Free 1, Plus 10) или настройки по умолчанию (2) для неизвестного. Модуль сам предел не поднимает: поставщик может отказать во входе (01.12 у NordVPN вторая постоянная сессия однажды дала AUTH_FAILED — тогда поставьте 1). Каждая линия, которую несёт OpenVPN этого аккаунта, держит одну сессию; запасные — без сессии (проверка без входа).','1-'+mx+'; empty = the provider value (NordVPN 2, Proton Free 1, Plus 10) or the default setting (2) for an unknown one. The module never raises the limit by itself: the provider may refuse the login (on 01.12 a second persistent NordVPN session once got AUTH_FAILED - then set 1). Each line carried over OpenVPN of this account holds one session; the spares hold none (the probe without a login).')+'</p>';
return dlg({title:t('Одновременных сессий OpenVPN','Simultaneous OpenVPN sessions'),body:body,buttons:[{t:t('Отмена','Cancel'),cls:'ghost'},{t:t('В черновик','To the draft'),cls:'pri',fn:function(x){
var v=String(x.q('[data-sn]').value||'').trim();if(v!==''&&!(/^\d{1,2}$/.test(v)&&+v>=1&&+v<=mx)){var b=x.q('[data-sn-bad]');if(b)b.textContent=t('целое число 1–','a whole number 1-')+mx;return false;}
stage(function(){set('sess',id,v===''?'':+v);});return true;}}]});
}
function provVal(v){var q=String(v||'auto').split(':');return q[0]==='auto'?t('определять автоматически','detect automatically'):provName(q[0],q[1]);}
function bp(id){return B.profiles.filter(function(x){return x.id===id;})[0]||null;}
function base(kind,k){
var s,l,m,q;
if(kind==='sess'){var ps=bp(k);return ps?(num(obj(ps.provider).sessions_own)!==null?obj(ps.provider).sessions_own:''):undefined;}  // a12-111 onesession
if(kind==='prov'){var pr=bp(k),pp=pr?obj(pr.provider):null;return pr?(pp.by==='user'&&typeof pp.provider==='string'?pp.provider+(pp.plan?':'+pp.plan:''):'auto'):undefined;}
if(kind==='resv')return B.prov?B.prov.reserve:undefined;  // a12-111 item 31: the reserve provider ('' = none; op provider_reserve)
if(kind==='pin')return B.order[k].pin;
if(kind==='mode')return B.order[k].mode;
if(kind==='order')return B.order[k].ids;
if(kind==='lorder')return lanesOf(B.lines).map(function(x){return x.id;});
if(kind==='restore')return B.removed.some(function(x){return x.key===k;})?false:undefined;
if(kind==='enabled'||kind==='gone'){s=bs(k);return s?(kind==='gone'?s.leaving==='remove':s.enabled):undefined;}
if(kind==='f'){q=k.split('|');s=bs(q[0]);return s?(q[1]==='pub'||q[1]==='psk'||q[1]==='x509'?null:q[1]==='name'?s.rawname||null:q[1]==='host'?s.host_name||s.host:s[q[1]]):undefined;}
if(kind==='mem'){q=k.split('|');s=bs(q[1]);return s&&bm(q[0])?bTun(s).indexOf(q[0])>=0:undefined;}
if(kind==='acrm')return B.accounts.some(function(a){return a.id===k;})?false:undefined;  // a12-111: «Удалить аккаунт» (staged; op account_remove)
if(kind==='ctry'){m=bm(k);return m?m.countries:undefined;}
l=bl(k);if(!l)return undefined;
if(kind==='hold')return l.hold?{on:l.hold.on,country:l.hold.country,leave:l.hold.leave,after:l.hold.after,to:l.hold.to}:undefined;
return kind==='primary'?l.primary:kind==='fall'?(l.fallback?{on:l.fallback.on,countries:l.fallback.countries}:undefined):kind==='oproto'?l.other_protocol:kind==='lres'?l.reserve:kind==='lane'?l.enabled:kind==='lname'?l.name:
kind==='lrm'?(l.role==='lane'?false:undefined):undefined;  // a12-86: «Удалить полосу» (staged; op lane_remove)
}
function set(kind,k,v){var b=base(kind,k),key=kind+':'+k;if(b===undefined)return false;if(eq(b,v))delete E[key];else E[key]={kind:kind,k:k,v:copy(v),was:has(E,key)?E[key].was:copy(b)};return true;}
function val(kind,k){var key=kind+':'+k;return has(E,key)?E[key].v:base(kind,k);}
function count(){return Object.keys(E).length+NEW.length;}
function drop(){E={};NEW=[];conf=[];errs=null;}
/* a new reading under the edits: nothing of the owner is lost, except what has no target any more (named) */
function rebase(n){
var old=B;B=n;if(!old)return;
var gone=[];
Object.keys(E).forEach(function(key){
var e=E[key],b=base(e.kind,e.k);
if(b===undefined){gone.push({e:e,lost:true});delete E[key];return;}
if(e.kind==='order'){var w=e.was.filter(function(x){return b.indexOf(x)>=0;}),x=b.filter(function(y){return e.was.indexOf(y)>=0;});e.v=e.v.filter(function(y){return b.indexOf(y)>=0;}).concat(b.filter(function(y){return e.v.indexOf(y)<0;}));
if(!eq(w,x))gone.push({e:e,cur:b});e.was=copy(b);if(eq(e.v,b))delete E[key];return;}
if(e.kind==='lorder'){e.v=e.v.filter(function(y){return b.indexOf(y)>=0;}).concat(b.filter(function(y){return e.v.indexOf(y)<0;}));if(!eq(e.was,b))gone.push({e:e,cur:b});e.was=copy(b);if(eq(e.v,b))delete E[key];return;}
if(e.kind==='pin'&&e.v&&e.v.indexOf('new')!==0&&!bs(e.v)){gone.push({e:e,lost:true});delete E[key];return;}
if(eq(e.v,b)){delete E[key];return;}
if(!eq(e.was,b)){gone.push({e:e,cur:b});e.was=copy(b);}
});
NEW.forEach(function(a){a.lines=a.lines.filter(function(x){return !!bm(x);});});
// a newer reading replaces an older note about the same edit, the rest stays until the owner has seen it
conf=conf.filter(function(x){return !gone.some(function(y){return y.e.kind===x.e.kind&&y.e.k===x.e.k;})&&(x.lost||has(E,x.e.kind+':'+x.e.k));}).concat(gone);
}
/* ---------- the effective picture: the reading with the edits on top ---------- */
var S=null;
function eff(){
if(!B){S=null;return null;}
var T={};B.lines.forEach(function(l){l.members.forEach(function(m){T[m.tunnel]=1;});});
var sv=B.servers.map(function(s){var x=copy(s);x.real=s;x.enabled=val('enabled',s.id);x.gone=s.leaving!=='remove'&&val('gone',s.id)===true;
['name','country','host','port','transport'].forEach(function(f){var e=E['f:'+s.id+'|'+f];if(e)x[f]=e.v;});if(!x.name)x.name=x.host_name||x.host||x.id;
x.tun=Object.keys(T).filter(function(k){return bm(k).proto===s.proto&&val('mem',k+'|'+s.id)===true;});return x;});
NEW.forEach(function(a){sv.push({id:a.ref,fresh:true,proto:a.proto,name:a.name||a.host||t('новый сервер','new server'),rawname:a.name||'',host:a.host||'',host_name:'',port:a.port||null,transport:a.transport||'',country:a.country||null,account:typeof a.account==='string'?a.account:'',profiles:a.profile?[a.profile]:[],
enabled:true,usable:true,state:'unknown',tun:a.lines.slice(),lines:[],carries:[],reserves:[],n:null,ping:null,loss:null,first:null,answers:null,failures:null,origin:a.from?'file':'manual',real:null});});
var ln=B.lines.map(function(l){var x=copy(l);x.real=l;x.enabled=val('lane',l.id);x.name=val('lname',l.id);x.removing=l.role==='lane'&&val('lrm',l.id)===true;x.primary=val('primary',l.id);if(l.fallback){var f=val('fall',l.id);x.fallback.on=f.on;x.fallback.countries=f.countries;}x.other_protocol=val('oproto',l.id);x.reserve=val('lres',l.id);
if(l.hold){var hv=val('hold',l.id);x.hold.on=hv.on;x.hold.country=hv.country;x.hold.leave=hv.leave;x.hold.after=hv.after;x.hold.to=hv.to;}
x.members.forEach(function(m){m.countries=val('ctry',m.tunnel);m.servers=sv.filter(function(s){return !s.gone&&s.proto===m.proto&&s.tun.indexOf(m.tunnel)>=0;}).map(function(s){return s.id;});});return x;});
var lo=val('lorder','*');ln.sort(function(a,b){return (a.role==='lane'?1:0)-(b.role==='lane'?1:0)||lo.indexOf(a.id)-lo.indexOf(b.id);});
S={servers:sv,lines:ln,order:{}};
PS.forEach(function(p){S.order[p]={mode:val('mode',p),pin:val('pin',p),ids:val('order',p).concat(NEW.filter(function(a){return a.proto===p;}).map(function(a){return a.ref;}))};});
return S;
}
function srv(id){return S.servers.filter(function(s){return s.id===id;})[0]||null;}
function line(id){return S.lines.filter(function(l){return l.id===id;})[0]||null;}
function pair(){return S.lines.filter(function(l){return l.role==='pair';})[0]||null;}
function mem(l,p){return l.members.filter(function(m){return m.proto===p;})[0]||null;}
/* a12-98 U-03: human names - a lane whose name is only a technical id (dst_net676, copy83, t2...) is «Полоса N · Страна»; the id stays in the collapsed «★ для разработчиков» block */
function techName(n){return !n||/^(dst_net|copy|lane|line|ch|tun|tunnel|wg|ovo?|[tvsh])[_-]?[0-9]+$/i.test(String(n));}
function laneNo(l){var a=S?S.lines.filter(function(x){return x.role==='lane';}):[],i,k=0;for(i=0;i<a.length;i++)if(a[i].id===l.id)k=i+1;return k;}
function lcountry(l){var cs=(l.hold&&l.hold.on&&l.hold.country?[l.hold.country]:null)||((l.members||[])[0]||{}).countries||[];return known(cs[0])?CN[cs[0]][ru?1:0]:cs[0]?String(cs[0]).toUpperCase():'';}
function hname(l){if(l.role==='pair')return t('Пара','Pair');if(!techName(l.name))return l.name;var c=lcountry(l);return t('Линия ','Line ')+(laneNo(l)||'')+' · '+(c||t('любая страна','any country'));}  // a12-110: never a bare «Полоса 2» - no country set = any country
/* a server is shown by its short host name (the id stays in the tooltip and in the developer block) */
function shortSrv(s){var n=String(s.name&&s.name!==s.id?s.name:(s.host_name||s.host||s.name||s.id||''));return /^[0-9.:]+$/.test(n)||n.indexOf('.')<0?n:n.split('.')[0];}
function srvTag(s){return '<span title="'+esc(s.id)+'">'+esc(shortSrv(s))+'</span>';}
function devBlock(rows){return '<details class="evdev small"><summary>'+t('★ для разработчиков','★ for developers')+'</summary><span class="mono tiny mute" data-dev-raw>'+rows.filter(Boolean).map(esc).join(' · ')+'</span></details>';}
function lname(l){return l.role==='pair'?t('Пара — весь остальной трафик','Pair — all other traffic'):techName(l.name)?hname(l):t('Линия «','Lane «')+l.name+'»';}
function lshort(l){return l.role==='pair'?t('Пара','Pair'):hname(l);}
function first(){var l=pair();if(!l)return 'wg';var m=l.members.filter(function(x){return x.tunnel===l.primary;})[0];return m?m.proto:(l.members[0]||{proto:'wg'}).proto;}
function mList(m){return S.order[m.proto].ids.map(srv).filter(function(s){return s&&!s.gone&&s.tun.indexOf(m.tunnel)>=0;});}
function mins(x){return x==null?'':x<60?t('меньше минуты','less than a minute'):x<3600?Math.round(x/60)+t(' мин',' min'):Math.round(x/3600)+t(' ч',' h');}
function stateOf(s){
var r=s.real,k=r?coreState(s,r.state):'unknown',L=r?r.carries.concat(r.reserves).map(line).filter(Boolean):[],q;
if(s.fresh)return {k:'unknown',lamp:'n',tx:t('черновик: появится после «Сохранить»','draft: appears after «Save»'),chip:'acc'};
if(k==='off'||!r.enabled&&!r.leaving)q={k:'off',lamp:'n',tx:t('выключен вами','switched off by you')};
else if(k==='checking')q={k:k,lamp:'y',tx:t('проверяется','being checked')};
else if(k==='carrier-dead')q={k:'dead',lamp:'r',tx:t('ведёт трафик, но сейчас не отвечает','carries the traffic but does not answer now')};
else if(k==='carrier')q={k:k,lamp:'g',chip:'ok',tx:L[0]&&L[0].role==='lane'?t('несёт · ','carries · ')+hname(L[0]):t('несёт трафик','carries traffic')};
else if(k==='reserve')q={k:k,lamp:'g',chip:'acc',tx:t('горячий резерв: поднят','hot reserve: up')};
else if(k==='alive')q={k:k,lamp:'g',tx:t('проверен: отвечает','checked: answers')};
else if(k==='pause')q={k:k,lamp:'y',tx:t('пауза после отказа','paused after a failure')+(r.pause_left!=null?t(' · ещё ',' · ')+mins(r.pause_left)+(ru?'':' left'):'')};
else if(k==='dead')q={k:k,lamp:'r',tx:t('проверен: не отвечает','checked: no answer')};
/* a12-110 W1 (data accuracy): the module says «unknown» when no FRESH warm verdict exists - a server with a recent ping / answers is
not «не проверен»: the freshest fact is said instead (the state stays «unknown» for the order and the lamp) */
else if(r.ping!=null&&r.pingAgo!=null)q={k:'unknown',lamp:'n',tx:t('нет свежей проверки · последний пинг ','no fresh check · last ping ')+r.ping+t(' мс, ',' ms, ')+mins(r.pingAgo+since())+t(' назад',' ago')};
else if(r.answers>0)q={k:'unknown',lamp:'n',tx:t('нет свежей проверки · ответов раньше: ','no fresh check · earlier answers: ')+r.answers};
else q={k:'unknown',lamp:'n',tx:t('не проверен','not checked')};
if(!r.usable&&q.k==='unknown')q.tx=t('непригоден','unusable');
return q;
}
/* owner's rule for EVERY list: working -> not checked -> problem (pause, then no answer) -> switched off; lowest last ping first inside */
function cls(s){var k=stateOf(s).k;if(!s.enabled)return 4;return {carrier:0,reserve:0,alive:0,checking:1,unknown:1,pause:2,dead:3,off:4}[k];}
function isBad(s){var k=stateOf(s).k;return k==='pause'||k==='dead'||(s.real&&!s.real.usable);}
function byPing(a,b){var x=a.ping==null?1e9:a.ping,y=b.ping==null?1e9:b.ping;return x-y||a.name.localeCompare(b.name);}
/* a12-112 loss (owner 02.12 «тестировать на потери и выбирать лучший»): a FRESH measurement of >= loss_bad % is a problem - such a
server goes after the others of its group (the walk puts it below every server that loses less) */
function lossBad(s){return s.loss!=null&&s.lossBad&&!s.lossOld?1:0;}
function lossTx(s){return s.loss==null?'':'<span class="pg'+(lossBad(s)?' warn':'')+'">'+t('потери: ','loss: ')+Math.round(s.loss)+' %'+(s.lossRtt!=null?' · '+Math.round(s.lossRtt)+t(' мс',' ms'):'')+(s.lossAgo!=null?' · '+mins(s.lossAgo+since())+t(' назад',' ago'):'')+(s.lossOld?t(' (устарело, перебор не учитывает)',' (old, the walk ignores it)'):'')+'</span>';}
function pingTx(s){return s.ping==null?t('нет замера','no measurement'):Math.round(s.ping)+t(' мс',' ms')+(s.pingAgo!=null?' · '+mins(s.pingAgo+since())+t(' назад',' ago'):'');}
function liveN(a){return a.filter(function(s){return s.enabled&&cls(s)===0;}).length;}
function arrange(p){
var a=S.servers.filter(function(s){return s.proto===p&&!s.gone;}),o=S.order[p];
if(o.mode==='list'){a.sort(function(x,y){return o.ids.indexOf(x.id)-o.ids.indexOf(y.id);});
if(o.pin)a.sort(function(x,y){return (x.id===o.pin&&!isBad(x)?0:1)-(y.id===o.pin&&!isBad(y)?0:1);});}
else a.sort(function(x,y){return (x.id===o.pin&&cls(x)<2?0:1)-(y.id===o.pin&&cls(y)<2?0:1)||cls(x)-cls(y)||lossBad(x)-lossBad(y)||byPing(x,y);});
ORD[p]=a.map(function(s){return s.id;});
}
// the frozen order: gone rows leave, new ones are appended; the rest keeps its place until the owner asks
function shown(p){
if(!ORD[p])arrange(p);
var a=ORD[p].map(srv).filter(function(s){return s&&!s.gone;});
S.servers.forEach(function(s){if(s.proto===p&&!s.gone&&a.indexOf(s)<0){a.push(s);ORD[p].push(s.id);}});
return a;
}
/* the place in the walk: the router's number; with a staged order / pin / switch of the protocol - the draft's own */
function drafted(p){return Object.keys(E).some(function(k){var e=E[k],s;if((e.kind==='order'||e.kind==='pin'||e.kind==='mode')&&e.k===p)return true;if(e.kind!=='enabled'&&e.kind!=='gone')return false;s=bs(e.k);return s&&s.proto===p;});}
function numbers(p){
var o={},n=0;
if(S.order[p].mode!=='list'||!drafted(p)){S.servers.forEach(function(s){if(s.proto===p)o[s.id]=s.enabled&&s.n!=null?s.n:null;});return o;}
var a=S.order[p].ids.slice(),pin=S.order[p].pin;if(pin)a=[pin].concat(a.filter(function(x){return x!==pin;}));
a.forEach(function(id){var s=srv(id);if(s&&!s.gone&&s.enabled&&s.tun.length)o[id]=++n;});return o;
}
function inWalk(s,m){return !s.gone&&s.enabled&&(!s.real||s.real.usable)&&inC(m.countries,s.country)&&s.tun.indexOf(m.tunnel)>=0;}
/* lines which would lose their last switched-on server without s (VPN-OWN-180) */
function linesLeft(s){return S.lines.filter(function(l){return l.members.some(function(m){return s.tun.indexOf(m.tunnel)>=0;})&&!S.servers.some(function(x){return x.id!==s.id&&l.members.some(function(m){return inWalk(x,m);});});});}
/* a13-149 (Codex r6 #12): the verdict of a server is the ONE of the state (ownvpn_state), the same as on «Главная»: a server that stands on a
tunnel but is dead is not green; a host the background check heard is not «не проверен». The editable list stays the one of this page */
function coreState(s,k){if(oldCore()&&k!=='off')return 'unknown';return k==='dead'&&s.real&&s.real.carries.length?'carrier-dead':k;}  /* a13-152: the answer itself carries the one state */
function carrying(s){return !!(s.real&&(s.real.carries.length||s.real.reserves.length));}
function rmLeaving(s){return !!(s&&s.real&&s.real.leaving==='remove');} // contract v1.1: such a row accepts no operation (review 26.11)
function nextOf(s){ // the next candidate of the line this server carries: the router's own walk, then the order of the page
var id=(s.real.carries.concat(s.real.reserves))[0],l=line(id),m=l?mem(l,s.proto):null;if(!m)return null;
var ok=function(x){return x&&x.id!==s.id&&inWalk(x,m);};
return m.walk.map(srv).filter(ok)[0]||mList(m).filter(function(x){return ok(x)&&cls(x)===0;})[0]||null;
}
/* ---------- the edits in words and as operations ---------- */
function sname(id){var s=S&&srv(id)||B&&bs(id);return s?s.name+' ('+s.id+')':id;}
function yn(v){return v?t('вкл','on'):t('выкл','off');}
function tunName(tid){for(var i=0;i<S.lines.length;i++){var m=S.lines[i].members.filter(function(x){return x.tunnel===tid;})[0];if(m)return lshort(S.lines[i])+' · '+PN[m.proto];}return tid;}
function vtx(e,v){
if(e.kind==='enabled'||e.kind==='lane'||e.kind==='oproto'||e.kind==='lres')return yn(v);
if(e.kind==='resv')return v?provTitle(v):t('нет','none');
if(e.kind==='pin')return v?sname(v):t('никто','none');
if(e.kind==='mode')return v==='list'?t('по моему порядку','my order'):t('сначала самые быстрые','fastest first');
if(e.kind==='order')return v.slice(0,4).map(sname).join(', ')+(v.length>4?' …':'');
if(e.kind==='lorder')return v.map(function(x){var l=S.lines.filter(function(y){return y.id===x;})[0];return l?l.name:x;}).join(' → ');
if(e.kind==='ctry')return cnl(v);
if(e.kind==='fall')return v.on?(v.countries?v.countries.map(cn).join(' → '):t('любая','any')):t('нет','no');
if(e.kind==='primary')return tunName(v);
if(e.kind==='hold')return v.on?cn(v.country)+(v.leave?t(', уход через ',', leave after ')+v.after+t(' мин',' min')+(v.to?' → '+v.to.map(cn).join(' → '):''):t(', без ухода',', no leaving')):t('выкл','off');
if(e.kind==='mem')return v?t('входит','included'):t('не входит','not included');
if(e.kind==='gone')return v?t('удалить','remove'):t('оставить','keep');
if(e.kind==='f'){var f=e.k.split('|')[1];return f==='country'?cn(v):f==='pub'||f==='psk'?t('введён','entered'):v==null?t('нет','none'):String(v);}
return v===true?t('да','yes'):v===false?t('нет','no'):String(v==null?'—':v);
}
function tell(e){
var q=e.k.split('|'),l=B.lines.filter(function(x){return x.id===e.k;})[0],v=vtx(e,e.v);
if(e.kind==='enabled')return sname(e.k)+': '+v;
if(e.kind==='gone')return t('удалить ','remove ')+sname(e.k);
if(e.kind==='f')return sname(q[0])+': '+({name:t('название','name'),country:t('страна','country'),host:t('адрес','address'),port:t('порт','port'),pub:t('открытый ключ','public key'),psk:t('предварительный ключ','preshared key'),transport:'udp/tcp',x509:'x509'}[q[1]]||q[1])+' → '+v;
if(e.kind==='pin')return PN[e.k]+': '+t('закреплён первым — ','pinned first — ')+v;
if(e.kind==='order')return PN[e.k]+': '+t('свой порядок — ','own order — ')+v;
if(e.kind==='mode')return PN[e.k]+': '+t('порядок — ','order — ')+v;
if(e.kind==='lorder')return t('порядок правил: ','order of rules: ')+v;
if(e.kind==='restore')return t('снова разрешить из GL: ','allow from GL again: ')+q[0].slice(0,60);
if(e.kind==='acrm')return t('удалить аккаунт ','remove the account ')+e.k+t(' и его закрытый ключ с роутера',' and its private key from the router');
if(e.kind==='prov')return t('поставщик профиля OpenVPN ','the provider of the OpenVPN profile ')+e.k+': '+provVal(e.v);
if(e.kind==='resv')return e.v?t('резервный провайдер — ','reserve provider — ')+provTitle(e.v):t('убрать резервного провайдера','remove the reserve provider');
if(e.kind==='sess')return t('одновременных сессий OpenVPN профиля ','simultaneous OpenVPN sessions of the profile ')+e.k+': '+sessVal(e.v,bp(e.k));
if(e.kind==='lrm')return t('удалить линию «','delete the lane «')+(l&&l.name||e.k)+t('» (её трафик пойдёт через пару)','» (its traffic goes with the pair)');
if(e.kind==='mem')return sname(q[1])+(e.v?' → ':t(' убран из ',' removed from '))+tunName(q[0]);
if(e.kind==='ctry')return tunName(e.k)+': '+v;
if(e.kind==='primary')return t('1-й протокол пары: ','1st protocol of the pair: ')+v;
var n=l?lshort(l):e.k;
return n+': '+(e.kind==='hold'?t('держать страну — ','hold the country — '):e.kind==='fall'?t('другая страна при отказе — ','other country on failure — '):e.kind==='oproto'?t('другой протокол — ','other protocol — '):e.kind==='lres'?t('резервный провайдер — ','reserve provider — '):e.kind==='lname'?t('название — ','name — '):t('линия — ','lane — '))+v;
}
function holdOp(e){var v=e.v,o={op:'hold',line:e.k,on:v.on,leave:v.leave,after:v.after},l=bl(e.k);if(v.country)o.country=v.country;if(l&&l.role==='pair')o.countries=v.to;return o;}
function tellNew(a){return t('добавить ','add ')+PN[a.proto]+' '+(a.name||a.host||'')+(a.host?' · '+a.host+':'+a.port:'');}
var KO=['restore','f','ctry','mem','enabled+','mode','order','pin','primary','fall','oproto','lres','hold','lname','lorder','lane','enabled-','gone','acrm','lrm','prov','resv','sess'];
// -> {ops, src}: src[i] = what the operation i came from (words for the error list)
function build(){
var ops=[],src=[];
function put(o,s){ops.push(o);src.push(s);}
NEW.forEach(function(a){var o={op:'add',ref:a.ref,lines:a.lines.slice(),place:'last'};
if(a.from){o.proto=a.proto;o.from={token:a.from.token,n:a.from.n};if(a.name!==a.from.name)o.name=a.name||null;if(a.country!==a.from.country)o.country=a.country||null;
if(a.login)o.login={user:a.login.user,password:a.login.password};if(a.provider){o.provider=a.provider;o.plan=a.plan||'';}}  // a12-111: a new OpenVPN account (the login only in this request)
else{o.proto=a.proto;o.name=a.name||null;o.country=a.country||null;o.host=a.host;o.port=a.port;if(a.proto==='wg'){o.pub=a.pub;if(a.psk)o.psk=a.psk;o.account=copy(a.account);}else{o.transport=a.transport;o.profile=a.profile;if(a.x509)o.x509=a.x509;}}
put(o,{tx:tellNew(a),ref:a.ref});});
var L=Object.keys(E).map(function(k){return E[k];});
KO.forEach(function(kind){
var mine=L.filter(function(e){return e.kind==='enabled'?kind===(e.v?'enabled+':'enabled-'):e.kind===kind;});
if(kind==='mem'){var T={};mine.forEach(function(e){T[e.k.split('|')[0]]=1;});
Object.keys(T).forEach(function(tid){var m=null;S.lines.forEach(function(l){l.members.forEach(function(x){if(x.tunnel===tid)m=x;});});
put({op:'members',tunnel:tid,servers:S.servers.filter(function(s){return s.proto===m.proto&&s.tun.indexOf(tid)>=0&&!rmLeaving(s);}).map(function(s){return s.id;})},{tx:t('состав: ','members: ')+tunName(tid),keys:mine.filter(function(e){return e.k.split('|')[0]===tid;}).map(function(e){return 'mem:'+e.k;})});});return;}
if(kind==='f'){var by={};mine.forEach(function(e){var q=e.k.split('|');(by[q[0]]=by[q[0]]||{op:'edit',server:q[0]})[q[1]]=e.v;});
Object.keys(by).forEach(function(id){put(by[id],{tx:t('изменить ','edit ')+sname(id),keys:mine.filter(function(e){return e.k.indexOf(id+'|')===0;}).map(function(e){return 'f:'+e.k;})});});return;}
mine.forEach(function(e){var o=e.kind==='enabled'?{op:'enable',server:e.k,on:e.v}:e.kind==='gone'?{op:'remove',server:e.k}:e.kind==='restore'?{op:'restore',key:e.k}:e.kind==='pin'?{op:'pin',proto:e.k,server:e.v}:e.kind==='order'?{op:'order',proto:e.k,ids:e.v.filter(function(i){var s=bs(i);return !(s&&s.leaving==='remove');})}:
e.kind==='mode'?{op:'mode',proto:e.k,mode:e.v}:e.kind==='primary'?{op:'primary',line:e.k,tunnel:e.v}:e.kind==='ctry'?{op:'countries',tunnel:e.k,countries:e.v}:e.kind==='fall'?{op:'fallback',line:e.k,on:e.v.on,countries:e.v.countries}:
e.kind==='oproto'?{op:'other_protocol',line:e.k,on:e.v}:e.kind==='lres'?{op:'lane_reserve',line:e.k,on:e.v}:e.kind==='hold'?holdOp(e):e.kind==='lane'?{op:'lane',line:e.k,on:e.v}:e.kind==='lname'?{op:'lane_name',line:e.k,name:e.v}:
e.kind==='resv'?(e.v?{op:'provider_reserve',provider:e.v,on:true}:{op:'provider_reserve',on:false}):e.kind==='acrm'?{op:'account_remove',account:e.k}:e.kind==='lrm'?{op:'lane_remove',line:e.k}:e.kind==='prov'?{op:'provider',profile:e.k,provider:String(e.v).split(':')[0],plan:String(e.v).split(':')[1]||''}:e.kind==='sess'?{op:'sessions',profile:e.k,sessions:e.v}:{op:'lane_order',lines:e.v};
put(o,{tx:tell(e),keys:[e.kind+':'+e.k]});});
});
return {ops:copy(ops),src:src};
}
/* ---------- router calls ---------- */
function call(params){return c.rpcCall('ownvpn',params).apply(null,Array.prototype.slice.call(arguments,1));}
var loadP=null;
function read(){
if(loading)return loadP;
loading=true;
return loadP=c.rpcCall('ownvpn_state',['part'])('servers').then(function(r){loading=false;var n=norm(r);
if(!n){err={code:str(obj(r).code),why:str(obj(r).why)};paint();return null;}
err=null;var grew=B&&B.rev!==n.rev;rebase(n);eff();if(!ORD.wg||(grew&&!count()))PS.forEach(arrange);paint();return B;},
function(){loading=false;err={lost:true};paint();return null;});
}
function rid(){var a='abcdefghijklmnopqrstuvwxyz0123456789',s='sv';for(var i=0;i<22;i++)s+=a.charAt(Math.floor(Math.random()*36));return s;}
function later(f,ms){(c.later||setTimeout)(f,ms);}
function send(q,tries){
saving=true;paint();
return call(['action','base','rid','ops'],'edit',q.base,q.rid,q.ops).then(function(r){
r=obj(r);
if(r.done!==true&&(r.why==='busy'||r.code==='VPN-OWN-048')&&tries<5)return new Promise(function(ok){later(function(){ok(send(q,tries+1));},2000);});
saving=false;
if(r.done!==true&&r.done!==false){return lost(q);}  // an answer of no known shape is no answer
unknown=null;
if(r.done===true){
var L=arr(r.leaving).length,res=arr(r.results).map(obj),codes={};res.forEach(function(x){if(typeof x.code==='string'&&x.code!==r.code)codes[x.code]=(codes[x.code]||0)+1;});
if(q.sent){Object.keys(q.sent.E).forEach(function(k){if(has(E,k)&&eq(E[k].v,q.sent.E[k].v))delete E[k];});NEW=NEW.filter(function(a){return q.sent.refs.indexOf(a.ref)<0;});}
conf=[];errs=null;
msg='<div class="note ok" data-sv-msg="done"><p>'+codeLn(str(r.code)||'VPN-OWN-170')+' '+t('Сохранено, ничего не перезапущено.','Saved, nothing was restarted.')+'</p>'+Object.keys(codes).map(function(k){return '<p class="small">'+codeLn(k)+(codes[k]>1?' ×'+codes[k]:'')+'</p>';}).join('')+
arr(r.notes).map(obj).map(function(x){return '<p class="small">'+codeLn(str(x.code))+' <span class="mono">'+(x.server?esc(sname(str(x.server)))+' → '+esc(tunName(str(x.tunnel))):esc(x.host_name)+' → '+esc(x.host))+'</span></p>';}).join('')+
(L?'<p class="small">'+t('Ждут обычной смены сервера: ','Waiting for the ordinary server change: ')+ids(r.leaving).map(function(x){return '<span class="mono">'+esc(x)+'</span>';}).join(', ')+'</p>':'')+'</div>';
eff();return again(true);
}
if(r.why==='revision'){msg='<div class="note warn" data-sv-msg="conflict"><p>'+codeLn(str(r.code)||'VPN-OWN-193')+' '+t('Копия на роутере изменилась, пока вы правили. Ничего не записано, ваши правки на месте. Проверьте их и нажмите «Сохранить» снова.','The copy on the router changed while you were editing. Nothing was written, your edits are kept. Check them and press «Save» again.')+'</p></div>';return again(false);}
errs=arr(r.errors).map(obj).map(function(x){var s=q.src[x.i]||null;return {tx:s?s.tx:'#'+x.i,code:str(x.code),why:str(x.why),field:str(x.field),id:str(x.id)||ids(x.users).join(', '),line:str(x.line),keys:s&&s.keys||[],ref:s&&s.ref};});
msg='<div class="note bad" data-sv-msg="refused"><p>'+codeLn(str(r.code)||'VPN-OWN-193')+(r.why?' ('+why(str(r.why))+')':'')+' '+t('Ничего не записано, ваши правки на месте.','Nothing was written, your edits are kept.')+'</p></div>';
return again(false);
},function(){saving=false;return lost(q);});
}
function lost(q){unknown=q;msg='';paint();return again(false);}
function again(re){return (loading?loadP:Promise.resolve()).then(read).then(function(x){if(re&&S)PS.forEach(arrange);paint();return x;});}
function saveNow(){
if(saving||unknown||!B||!count())return null;
var b=build();if(!b.ops.length)return null;
if(b.ops.length>(num(B.limits.ops)||200)){msg='<div class="note bad">'+codeLn('VPN-OWN-017')+' '+t('За один раз — не больше ','At most ')+(num(B.limits.ops)||200)+t(' изменений.',' changes at a time.')+'</div>';paint();return null;}
return send({base:B.rev,rid:rid(),ops:b.ops,src:b.src,sent:{E:copy(E),refs:NEW.map(function(a){return a.ref;})}},0);
}
function repeat(){if(!unknown||saving)return null;return send(unknown,0);}
function locked(){if(saving)toast(t('Идёт сохранение: подождите.','Saving: please wait.'));else if(unknown)toast(t('Результат прошлого «Сохранить» неизвестен: сначала узнайте его (вверху страницы).','The result of the last «Save» is unknown: find it out first (top of the page).'));return saving||!!unknown;}
/* ---------- HTML: servers and lines ---------- */
function chip(x,cls_){return '<span class="chip '+(cls_||'')+'">'+x+'</span>';}
function tglHTML(l,k){
if(l.real.hasEnabled===false)return '';
return '<label class="ltg"><span>'+(l.enabled?t('Вкл','On'):t('Выкл','Off'))+'</span><input type="checkbox" role="switch" class="tg" data-sv="ltoggle" data-l="'+esc(l.id)+'" data-k="'+k+'"'+(l.enabled?' checked':'')+' aria-label="'+esc(lname(l))+': '+t('включена','on')+'"></label>';}
function pendL(l){return l.enabled===l.real.enabled?'':chip(l.enabled?t('будет включена','will be on'):t('будет выключена','will be off'),'warn');}
function offLine(l){return '<p class="tiny mute ofl">'+(l.role==='pair'?t('Отдельного выключателя нет: включается режимом «Свой VPN».','No own switch: it follows the mode «Own VPN».'):(l.enabled?t('Если выключить: ','If switched off: '):t('Выключена: ','Off: '))+t('трафик линии идёт через пару.','the traffic of the lane goes through the pair.'))+'</p>';}
function addrN(l){var x=arr(obj(H.status?H.status():null).lanes).map(obj).filter(function(y){return y.set===l.set;})[0];return x&&num(x.domains)!==null?{d:x.domains,n:num(x.nets)||0}:null;}
function addrBtn(l,long){
if(!H.laneAddr)return na(t('Адреса линии','Lane addresses'),'addr');
var n=addrN(l);return '<button type="button" class="btn sm addrb" data-sv="addr" data-l="'+esc(l.id)+'" title="'+t('Адреса линии: загрузить или изменить список доменов и IP','Lane addresses: load or change the list of domains and IPs')+'">'+t('Адреса линии','Lane addresses')+(n?' ('+(n.d+n.n)+')':'')+(long?t(': загрузить / изменить…',': load / change…'):'…')+'</button>';}
function ocText(l){return l.fallback&&l.fallback.countries&&l.fallback.countries.length?l.fallback.countries.map(cn).join(' → '):t('любая','any');}
/* a13-152: the active member of the line in the words of the one state («carries traffic» was said by the role alone, also of a dead server) */
function roleTx(l){var c=l.real&&l.real.core;return oldCore()||c&&c.why==='stale'?t('нет свежих данных','no fresh data'):c&&c.state==='dead'?t('не отвечает','does not answer'):c&&(c.state==='checking'||c.state==='wait_sites')?t('проверяется','being checked'):c&&c.state==='empty'?t('нет адресов','no addresses'):t('ещё не проверена','not checked yet');}
function roleChip(l,lamp){var c=l.real&&l.real.core,q=c?tileSt(l):lamp;if(q==='g'&&c&&c.follow)return chip(t('едет за парой: ','rides the pair: ')+tunName(c.tunnel),'ok');return q==='g'?chip(t('несёт трафик','carries traffic'),'ok'):q==='r'?chip(t('не отвечает','does not answer'),'bad'):q==='y'?chip(t('проверяется','being checked'),'warn'):chip(roleTx(l));}
function lineCard(l,p){
var m=mem(l,p);if(!m)return '';
var M=mList(m),on=M.filter(function(s){return s.enabled;}),cur=m.server?srv(m.server)||bs(m.server):null,off=!l.real.enabled,up=!off&&l.active===m.tunnel&&B.mode==='on',o=l.members.filter(function(x){return x.tunnel===l.active;})[0];
var lamp=off||m.dormant||B.mode!=='on'?'n':cur?stateOf(srv(cur.id)||cur).lamp:'r';
var role=off?chip(t('выключена','off')):m.dormant?chip(t('спит: нет включённых серверов','dormant: no server is on'),'warn'):B.mode!=='on'?chip(t('режим «Свой VPN» выключен','«Own VPN» is off')):up?roleChip(l,lamp):cur?lamp==='r'?chip(t('резерв не отвечает','the reserve does not answer'),'bad'):chip(t('горячий резерв','hot reserve'),'acc'):chip(t('нет живого сервера','no live server'),'bad');
var wt=p==='ovpn'?waitOf(l):null;  // a12-111 onesession: the line waits for a session of its OpenVPN account (VPN-OWN-583 / 587)
return '<div class="lcard'+(up?' on':'')+(off&&!l.enabled?' off':'')+'"><div class="lh"><i class="lamp l '+lamp+'"></i><b>'+esc(lname(l))+'</b>'+(l.role==='lane'?tglHTML(l,p):'')+'</div><div class="lchips">'+role+' '+pendL(l)+'</div>'+
(wt?'<p class="note warn small" data-line-wait>'+t('Линия «','The line «')+esc(lname(l))+t('» ждёт: у аккаунта разрешено ','» waits: the account is allowed ')+wt.allowed+t(' сес. OpenVPN, нужно ',' OpenVPN session(s), needed ')+wt.need+t('; увеличьте лимит в настройках аккаунта (кнопка «Сессий…» у профиля) или переведите линию на WireGuard.','; raise the limit in the account settings (the «Sessions…» button of the profile) or move the line to WireGuard.')+' '+codeLn('VPN-OWN-583')+'</p>':'')+
'<dl class="kv"><dt>'+t('Сервер сейчас','Server now')+'</dt><dd>'+(cur?srvTag(cur):'—')+'</dd>'+
'<dt>'+t('Серверов в составе','Servers in the line')+'</dt><dd>'+M.length+t(' · включено ',' · on ')+on.length+' · '+nans(liveN(M))+' '+liveN(M)+outCnt(m,M)+'</dd><dt>'+t('Страны','Countries')+'</dt><dd>'+(m.countries?m.countries.map(function(x){return chip(esc(cn(x)),'cw');}).join(' '):chip(t('любая страна','any country')))+
(l.fallback&&l.fallback.on?' <span class="small mute">'+t('при отказе: ','on failure: ')+esc(ocText(l))+'</span>':'')+'</dd></dl>'+devBlock([t('туннель ','tunnel ')+m.tunnel,m.dev,cur?t('сервер ','server ')+cur.id:null,l.set?t('набор ','set ')+l.set:null])+holdLine(l)+offLine(l)+'<div class="foot"><button type="button" class="btn sm" data-sv="line" data-l="'+esc(l.id)+'" data-p="'+p+'">'+t('Состав и страны…','Members and countries…')+'</button>'+
(l.role==='lane'?addrBtn(l):'')+(up||off||m.dormant||!cur||B.mode!=='on'?'':'<span class="small mute">'+t('поднят и проверяется','up and being checked')+(o&&o.proto!==p?t('; примет трафик, когда ','; takes the traffic when ')+PN[o.proto]+t(' исчерпан',' is exhausted'):'')+'</span>')+'</div></div>';
}
/* a13-126 (owner 05.12 «сделай вот такую панель в разделе «Серверы и линии»: в каждой ячейке переключить, выключить и настроить; при нажатии
«настроить» выпадают все серверы, и их можно прямо в этой карточке добавить, как в GL»; «дизайн — плитка оставляем»; «выбранные уходят вверх,
не выбранные — вниз; зелёные — используются, красные — не используются, серые — выключены»): the lanes as tiles above the protocol blocks.
Green = the lane carries its traffic now; red = switched on but not carrying (no live server: its sites are blocked, VPN-OWN-073); grey = off
(or the mode «Own VPN» is off). Order: green, red, grey; inside - the lane order. «Переключить» = the next live server of the lane now (the same
server_now as ⇢); «Выключить»/«Включить» = the lane switch (draft, «Сохранить»); «Настроить» opens the lane's servers in place: the same rows
as the protocol tables (switch, ⇢, ↑↓, 1-й, ✕), the carrying server first, switched off ones last, and «+ Сервер», «Загрузить», «Обновить из GL» */
var LOPEN=null;
/* a13-128 (Nano a127full X1): a lane that rides the pair's carrier (VPN-OWN-705, status lanes[].follow) works - green, «едет за парой», never the
red VPN-OWN-073 */
function followOf(l){if(l.real&&l.real.core)return l.real.core.follow?{via:l.real.core.tunnel}:null;var st=obj(H.status?H.status():null),x=arr(st.lanes).map(obj).filter(function(y){return y.set===l.set;})[0],f=x?obj(x.follow):null;
if(!(f&&str(f.via)))return null;
var v=arr(st.tunnels).map(obj).filter(function(y){return y.tunnel===f.via;})[0];return v&&num(v.fails)>0?null:f;}  /* Nano a128 X1: the carrier it rides must be alive */
/* a13-152: the colour of a line = its verdict in the router's one state, as on «Главная» and in Telegram (it was «stands on a server» = green) */
function tileSt(l){if(!l.enabled||!l.real.enabled||B.mode!=='on')return 'n';var c=l.real.core;
if(c&&oldCore())return 'n';
if(c)return c.state==='alive'?'g':c.state==='dead'?'r':c.state==='checking'||c.state==='wait_sites'?'y':'n';return carrierOf(l)||followOf(l)?'g':'r';}
function laneSrv(l){var o=[];protos(l).forEach(function(m){mList(m).forEach(function(s){if(o.indexOf(s)<0)o.push(s);});});return o;}
function tileRank(s){var k=stateOf(s).k;return !s.enabled?3:k==='carrier'?0:cls(s)===0?1:2;}
function tileHTML(l){
var st=tileSt(l),s=carrierOf(l),fo=s?null:followOf(l),M=laneSrv(l),live=M.filter(function(x){return x.enabled&&cls(x)===0;}).length,a=addrN(l),id='data-l="'+esc(l.id)+'"',op=LOPEN===l.id;
var ip=s?String(s.host||'').split(':')[0]:'',chp=st==='g'?chip(fo?t('едет за парой','rides the pair'):t('используется','in use'),'ok'):st==='r'?chip(carrierOf(l)?t('сервер не отвечает','the server does not answer'):t('не используется: нет живого сервера','not in use: no live server'),'bad'):st==='y'?chip(t('проверяется','being checked'),'warn'):l.enabled&&l.real.enabled&&B.mode==='on'?chip(oldCore()||l.real.core&&l.real.core.why==='stale'?t('нет свежих данных','no fresh data'):l.real.core&&l.real.core.state==='empty'?t('нет адресов','no addresses'):t('ещё не проверена','not checked yet')):chip(!l.enabled||!l.real.enabled?t('выключена','off'):t('режим «Свой VPN» выключен','«Own VPN» is off'));
return '<div class="ltile '+st+(op?' open':'')+'" data-ltile="'+esc(l.id)+'" data-lst="'+st+'"><div class="lth"><i class="lamp '+st+'"></i><b>'+esc(hname(l))+'</b></div><div class="ltc">'+chp+' '+pendL(l)+'</div>'+
'<div class="tiny mute">'+(a?t('адресов ','addresses ')+(a.d+a.n)+t(' · доменов ',' · domains ')+a.d:t('адреса: нет данных','addresses: no data'))+'</div>'+
(s&&st==='g'?'<div class="small"><b>'+PN[s.proto]+'</b> · '+srvTag(s)+(ip&&ip!==shortSrv(s)?' · <span class="mono">'+esc(ip)+'</span>':'')+(known(s.country)?' · '+esc(cn(s.country)):'')+'</div><div class="tiny">'+t('пинг: ','ping: ')+pingTx(s)+(s.loss!=null?' · '+t('потери ','loss ')+Math.round(s.loss)+' %':'')+'</div>':
fo&&st==='g'?'<div class="small" data-lfollow="'+esc(fo.via)+'">'+t('идёт через туннель пары: ','goes through the pair tunnel: ')+esc(tunName(fo.via))+'</div><div class="tiny mute">'+t('страна выхода — страна пары, пока свой туннель линии не поднят','the exit country is the pair\'s until the lane\'s own tunnel is up')+'</div>':
st==='r'?'<div class="small">'+codeLn('VPN-OWN-073')+'</div>':'')+
'<div class="tiny mute">'+t('серверов ','servers ')+M.length+' · '+nans(live)+' '+live+'</div>'+
'<div class="ltb">'+(st==='g'&&s?'<button type="button" class="btn sm" data-sv="tsw" '+id+'>'+t('Переключить','Switch')+'</button>':'')+
(l.enabled?'<button type="button" class="btn sm ghost" data-sv="ttg" '+id+'>'+t('Выключить','Switch off')+'</button>':'<button type="button" class="btn sm pri" data-sv="ttg" '+id+'>'+t('Включить','Switch on')+'</button>')+
'<button type="button" class="btn sm'+(op?' acc':'')+'" data-sv="topen" '+id+' aria-expanded="'+op+'">'+(op?t('Свернуть ▴','Close ▴'):t('Настроить ▾','Set up ▾'))+'</button></div></div>';
}
function tpanelHTML(l){
var P=protos(l),rows=function(m){var nn=numbers(m.proto),a=mList(m).slice();a.sort(function(x,y){return tileRank(x)-tileRank(y)||byPing(x,y);});return a.map(function(s){return rowHTML(s,nn);}).join('');};
return '<div class="lpanel" data-lpanel="'+esc(l.id)+'"><div class="lph"><h3>'+esc(hname(l))+t(' — серверы линии',' — servers of the lane')+'</h3><span class="small mute">'+t('несущий сервер первым, выключенные в конце','the carrying server first, switched off ones last')+'</span></div>'+
P.map(function(m){return '<div class="sech"><h3>'+PN[m.proto]+'</h3><span class="small mute">'+esc(cnl(m.countries))+'</span><span class="sp"></span><button type="button" class="btn sm" data-sv="line" data-l="'+esc(l.id)+'" data-p="'+m.proto+'">'+t('Состав и страны…','Members and countries…')+'</button></div>'+
'<table class="srvtbl"><thead><tr><th>№</th><th>'+t('Состояние','State')+'</th><th>'+t('Сервер','Server')+'</th><th>'+t('Адрес','Address')+'</th><th>'+t('Страна','Country')+'</th><th>'+t('Линии','Lines')+'</th><th class="ra">'+t('Скорость ответа · ответы / отказы','Answer speed · answers / failures')+'</th><th>'+t('Вкл','On')+'</th><th class="ra">'+t('Приоритет · удалить','Priority · remove')+'</th></tr></thead><tbody>'+
(rows(m)||'<tr><td colspan="9" class="small mute">'+t('В линии нет серверов этого протокола: добавьте ниже.','The lane has no servers of this protocol: add them below.')+'</td></tr>')+'</tbody></table>';}).join('')+
'<div class="lpadd">'+P.map(function(m){return '<button type="button" class="btn sm pri" data-sv="tadd" data-l="'+esc(l.id)+'" data-p="'+m.proto+'">+ '+t('Сервер ','Server ')+PN[m.proto]+'</button><button type="button" class="btn sm" data-sv="upload" data-p="'+m.proto+'">'+t('Загрузить ','Load ')+(m.proto==='wg'?'.conf / .zip':'.ovpn / .zip')+'</button>';}).join('')+
'<button type="button" class="btn sm" data-sv="gl">'+t('Обновить из GL','Update from GL')+'</button>'+addrBtn(l)+'<button type="button" class="btn sm ghost" data-sv="hold" data-l="'+esc(l.id)+'">'+t('Держать страну…','Hold the country…')+'</button></div>'+
'<p class="tiny mute">'+t('Изменения кладутся в черновик и применяются кнопкой «Сохранить» внизу; «Переключить» и ⇢ действуют сразу.','Changes go into the draft and apply with «Save» below; «Switch» and ⇢ act at once.')+'</p></div>';
}
function tilesHTML(){
var L=lanesOf(S.lines),R={g:0,r:1,n:2};if(!L.length)return '';
L=L.map(function(l,i){return {l:l,i:i,r:R[tileSt(l)]};}).sort(function(a,b){return a.r-b.r||a.i-b.i;}).map(function(x){return x.l;});
var n={g:0,r:0,n:0};L.forEach(function(l){n[tileSt(l)]++;});if(LOPEN&&!L.some(function(l){return l.id===LOPEN;}))LOPEN=null;
return '<section class="card ltiles-card" data-ltiles><div class="phead"><h2>'+t('Линии','Lanes')+'</h2><span class="small mute">'+pl(L.length,'линия','линии','линий','lane','lanes')+': '+
'<i class="lamp g"></i> '+t('используются ','in use ')+n.g+' · <i class="lamp r"></i> '+t('не используются ','not in use ')+n.r+' · <i class="lamp n"></i> '+t('выключены ','off ')+n.n+'</span></div>'+
'<div class="ltiles">'+L.map(function(l){return tileHTML(l)+(LOPEN===l.id?tpanelHTML(l):'');}).join('')+'</div></section>';
}
/* a12-110 W5: two different counts of one line were shown without a word (home «Серверов 5» = in the line's countries, here all members):
the card says both - «в странах линии N, вне стран M» (a server without a known country is outside) */
function outCnt(m,M){if(!m.countries||!m.countries.length)return '';var o=M.filter(function(s){return !inC(m.countries,s.country);}).length;
return o?t(' · в странах линии ',' · in the line countries ')+(M.length-o)+t(', вне стран ',', outside the countries ')+o:'';}
/* a12-83 (owner 26.11, decision 30): «Держать страну» on the card of the line too - its state in one line and the same dialog as in «Линии и правила» */
function holdLine(l){
var h=l.hold;if(!h)return '';var r=l.real.hold||h,pend=!eq(val('hold',l.id),base('hold',l.id)),st;
if(!h.on)st=chip(t('нет','no'));
else if(r.on&&B.mode==='on'&&r.state==='wait')st=chip(t('ждёт ','waits for ')+esc(cn(h.country)),'warn cw')+' '+codeLn('VPN-OWN-194');
else if(r.on&&B.mode==='on'&&r.state==='out')st=chip(t('ушла по списку','left per the list'),'warn')+' '+codeLn('VPN-OWN-195');
else st=chip(esc(cn(h.country)),'ok cw')+(h.leave?' <span class="small mute">'+t('уход через ','leave after ')+h.after+t(' мин',' min')+'</span>':'');
return '<div class="lhold small" data-hold-card="'+esc(l.id)+'"><b>'+t('Держать страну:','Hold the country:')+'</b> '+st+(pend?' '+chip(t('не сохранено','not saved'),'warn'):'')+
' <button type="button" class="btn sm ghost" data-sv="hold" data-l="'+esc(l.id)+'">'+t('Изменить…','Change…')+'</button></div>';
}
function acc(s){return s.proto==='wg'?s.account:s.profiles.join(', ');}
/* a12-110 W6: six servers called «copy83» could not be told apart - a technical name is shown by its host (the name stays beside it) */
function dispName(s){return techName(s.name)&&(s.host_name||s.host)?String(s.host_name||s.host):s.name;}
/* a12-110 T6: first_answer_s is the module's SPEED SCORE (py/ov_ctl.py RANK_FAIL_S, _rank_note): a moving average of the seconds to the
first answer where every failed attempt counts as 30 s - so 29.99 means «almost only failures», never «answers in 30 s». The value stays
(tooltip, data-score); the cell says what it is: seconds while answers dominate, «с отказами» once failures pull it past the 10 s window,
«нет ответа» at the failure value */
var SP_FAIL=29.5,SP_WIN=10;
function spScore(f){var raw=f.toFixed(2),n=ru?raw.replace('.',','):raw,tip=t('Оценка скорости: среднее время до первого ответа по последним попыткам; каждый отказ считается как 30 с. Сейчас ','Speed score: the average time to the first answer over the recent attempts; every failure counts as 30 s. Now ')+n+t(' с',' s');
if(f>=SP_FAIL)return '<b class="badt" data-score="'+raw+'" title="'+esc(tip)+'">'+t('нет ответа','no answer')+'</b>';
if(f>SP_WIN)return '<b class="warnt" data-score="'+raw+'" title="'+esc(tip)+'">'+t('с отказами','with failures')+'</b> <span class="tiny mute">'+t('оценка ','score ')+n+'</span>';
return '<b data-score="'+raw+'" title="'+esc(tip)+'">'+n+t(' с',' s')+'</b>';}
function rowHTML(s,nn){
var st=stateOf(s),p=s.proto,list=S.order[p].mode==='list',pin=S.order[p].pin===s.id,r=s.real,rm=rmLeaving(s),drag=list&&s.enabled&&!s.fresh&&!rm,ids_='data-id="'+esc(s.id)+'"',n=nn[s.id];
var no=st.k==='carrier'?'<span class="n now" title="'+t('Несёт трафик сейчас','Carries traffic now')+'">▶</span>':n!=null?'<span class="n'+(pin?' first':'')+'">'+n+'</span>':'<span class="n" title="'+(!s.enabled?t('Выключен','Off'):!s.tun.length?t('Не в линии: в перебор не входит','In no line: not walked'):t('Сейчас перебор его пропускает','The walk skips it now'))+'">–</span>';
var pend=r&&s.enabled!==r.enabled?' '+chip(s.enabled?t('будет включён','will be on'):t('будет выключен','will be off'),'warn'):'';
if(r&&r.leaving)pend+=' '+chip(r.leaving==='remove'?t('удаляется: сначала смена сервера','being removed: server change first'):t('выключается: сначала смена сервера','going off: server change first'),'warn cw');
var LS=[];S.lines.forEach(function(l){var m=mem(l,p);if(m&&s.tun.indexOf(m.tunnel)>=0)LS.push({l:l,out:!inC(m.countries,s.country)});});
var lines='<button type="button" class="lnbtn" data-sv="srvlines" '+ids_+(rm?' disabled':'')+' title="'+t('Каким линиям служит сервер: изменить','Which lines use the server: change')+'">'+(LS.length?LS.map(function(x){return '<span class="chip'+(x.l.role==='pair'?' acc':'')+(!x.l.enabled||x.out?' dim':'')+'">'+esc(lshort(x.l))+(x.out?t(' · вне стран',' · outside countries'):'')+'</span>';}).join(''):chip(t('не в линии','in no line'),'warn'))+'<span class="ed" aria-hidden="true">✎</span></button>';
var cnt=s.answers!=null?s.answers+' / '+(s.failures||0):'',sp=s.first!=null?spScore(s.first)+'<span class="sb"><i data-w="'+(s.first>=SP_FAIL?0:Math.max(8,Math.round(20/Math.max(s.first,.2))))+'"></i></span><small>'+cnt+'</small>':'<span class="mute">—</span><small>'+(cnt||t('нет попыток','no attempts'))+'</small>';
var chg=s.fresh||Object.keys(E).some(function(k){var e=E[k];return e.k===s.id||e.k.indexOf(s.id+'|')===0||e.kind==='mem'&&e.k.split('|')[1]===s.id;});
var dis=function(x){return x?'':' disabled';};
return '<tr '+ids_+' class="'+(s.enabled?'':'off ')+(st.k==='carrier'?'carry ':'')+(chg?'chg ':'')+(isBad(s)?'prob':'')+'"'+(drag?' draggable="true"':'')+'>'+
'<td class="c-no"><span class="hd'+(drag?'':' dis')+'" aria-hidden="true" title="'+(list?t('Перетащите, чтобы изменить порядок','Drag to change the order'):t('В режиме «сначала самые быстрые» порядок считает модуль','With «fastest first» the module works out the order'))+'">⋮⋮</span>'+no+'</td>'+
'<td class="c-st" data-l="'+t('Состояние','State')+'"><span class="stx"><i class="lamp '+st.lamp+'"></i>'+(st.chip?chip(esc(st.tx),st.chip+' cw'):esc(st.tx))+pend+'</span>'+(r&&!r.usable&&r.code?'<span class="pg">'+codeLn(r.code)+'</span>':'')+'<span class="pg">'+t('пинг: ','ping: ')+pingTx(s)+'</span>'+lossTx(s)+'</td>'+
'<td class="c-nm">'+(rm?'<span>'+esc(dispName(s))+'</span>':'<a href="#" data-sv="edit" '+ids_+(dispName(s)!==s.name?' title="'+esc(s.name)+'"':'')+'>'+esc(dispName(s))+'</a>')+'<span class="sub">'+(dispName(s)!==s.name?esc(dispName(s))+' · ':'')+'<span class="mono">'+(s.fresh?t('новый','new'):esc(s.id))+'</span>'+(acc(s)?' · '+esc(acc(s)):'')+(s.origin==='manual'||s.origin==='file'?' · '+(s.origin==='file'?t('из файла','from a file'):t('вручную','manual')):s.origin==='autopool'?' · <span title="'+esc(t('Сервер взят модулем из общедоступного списка NordVPN для города и протокола, которыми вы пользуетесь (настройка «Автопул провайдера»). Идёт в перебор после ваших серверов; мёртвый или выведенный NordVPN убирается и заменяется сам. GL не меняется.','The module took this server from the public NordVPN list for a city and protocol you use (setting «Provider auto-pool»). It is walked after your servers; a dead or retired one is removed and replaced by itself. GL is not changed.'))+'">'+t('из автопула провайдера','from the provider auto-pool')+'</span>':'')+(pin?' · <b>'+t('закреплён первым','pinned first')+'</b>':'')+'</span></td>'+
'<td class="c-ad" data-l="'+t('Адрес','Address')+'">'+(s.host?esc(s.host)+':'+esc(s.port):'—')+(p==='ovpn'&&s.transport?' '+esc(s.transport):'')+'</td><td class="c-cn" data-l="'+t('Страна','Country')+'">'+(known(s.country)?esc(cn(s.country)):'<span title="'+esc(t('Страна не определена: в данных GL и поставщика у этого сервера нет страны (часто у копий серверов). Такой сервер не входит ни в одну страну линии: перебор берёт его только как «вне стран». Страну можно задать в «Изменить».','Country unknown: the GL and provider data give no country for this server (often for server copies). Such a server is in none of the line countries: the walk takes it only as «outside the countries». The country can be set in «Change».'))+'">'+chip(esc(cn(s.country)),'warn cw')+'</span>')+'</td>'+
'<td class="c-ln" data-l="'+t('Линии','Lines')+'">'+lines+'</td><td class="c-sp" data-l="'+t('Скорость ответа','Answer speed')+'">'+sp+'</td><td class="c-tg"><input type="checkbox" class="tg" data-sv="toggle" '+ids_+(s.enabled?' checked':'')+dis(!s.fresh&&!(r&&r.leaving==='remove'))+' aria-label="'+esc(dispName(s))+': '+t('сервер включён','server on')+'"></td>'+
'<td class="c-ac">'+[['up','↑',t('Выше','Up'),drag],['down','↓',t('Ниже','Down'),drag]].map(function(b){return '<button type="button" class="ib" data-sv="'+b[0]+'" '+ids_+' title="'+b[2]+'" aria-label="'+b[2]+': '+esc(dispName(s))+'"'+dis(b[3])+'>'+b[1]+'</button> ';}).join('')+
'<button type="button" class="ib" data-sv="pin" '+ids_+' aria-pressed="'+(pin?'true':'false')+'" title="'+t('Закрепить первым','Pin first')+'" aria-label="'+t('Закрепить первым','Pin first')+': '+esc(dispName(s))+'"'+dis(s.enabled&&!rm)+'>'+t('1-й','1st')+'</button> '+
(p==='wg'||p==='ovpn'?'<button type="button" class="ib go" data-sv="gonow" '+ids_+' title="'+t('Перейти на этот сервер сейчас','Switch to this server now')+'" aria-label="'+t('Перейти сейчас','Switch now')+': '+esc(dispName(s))+'"'+dis(s.enabled&&!rm&&!s.fresh&&st.k!=='carrier'&&s.tun.length>0)+'>⇢</button> ':'')+
'<button type="button" class="ib del" data-sv="del" '+ids_+' title="'+t('Удалить','Remove')+'" aria-label="'+t('Удалить','Remove')+': '+esc(dispName(s))+'"'+dis(!(r&&r.leaving==='remove'))+'>✕</button></td></tr>';
}
function filt(p,s){
var f=F[p],k=cls(s);
if(f.c!=='all'&&(f.c==='none'?known(s.country):s.country!==f.c))return false;
if(f.s==='live'&&k!==0||f.s==='bad'&&!(k>0&&k<4)||f.s==='off'&&k!==4)return false;
return !f.q||(s.name+' '+s.host+' '+s.host_name+' '+s.id).toLowerCase().indexOf(f.q.toLowerCase())>=0;
}
function blockHTML(p){
var f=F[p],list=S.order[p].mode==='list',all=S.servers.filter(function(s){return s.proto===p&&!s.gone;}),nn=numbers(p),rows=shown(p).filter(function(s){return filt(p,s);}).map(function(s){return rowHTML(s,nn);}).join(''),cs={},pr=pair(),fm=pr&&mem(pr,p);
all.forEach(function(s){cs[known(s.country)?s.country:'none']=1;});
var fb=function(k,v,tx){return '<button type="button" data-sv="f" data-p="'+p+'" data-k="'+k+'" data-v="'+esc(v)+'" aria-pressed="'+(f[k]===v)+'">'+tx+'</button>';};
var ac=p==='wg'?B.accounts:B.profiles,cards=S.lines.map(function(l){return lineCard(l,p);}).join(''),gone=S.servers.filter(function(s){return s.proto===p&&s.gone&&s.real;}),rem=B.removed.filter(function(x){return x.proto===p;});
return '<section class="card pblock '+p+'"><div class="phead"><span class="ptag '+p+'">'+(p==='wg'?'WG':'OVPN')+'</span><h2>'+PN[p]+'</h2>'+(fm?chip(first()===p?t('1-й протокол пары','1st protocol of the pair'):t('2-й протокол пары','2nd protocol of the pair'),first()===p?'acc':''):'')+'<span class="sp"></span>'+
'<button type="button" class="btn sm" data-sv="upload" data-p="'+p+'">'+t('Загрузить ','Load ')+(p==='wg'?'.conf / .zip':'.ovpn / .zip')+'</button><button type="button" class="btn sm pri" data-sv="add" data-p="'+p+'">+ '+t('Сервер ','Server ')+PN[p]+'</button></div>'+
'<p class="small mute">'+(p==='wg'?t('Аккаунты (закрытый ключ хранится только на роутере): ','Accounts (the private key stays on the router only): '):t('Профили (сертификаты и вход хранятся только на роутере): ','Profiles (certificates and login stay on the router only): '))+
(p==='ovpn'?(ac.length?'</p><ul class="small mute" data-profiles>'+ac.map(function(a){var dr=has(E,'prov:'+a.id);return '<li data-profile="'+esc(a.id)+'"><b>'+esc(a.id)+'</b>'+(num(a.servers)!==null?' · '+nsrv(a.servers):'')+(a.login?t(' · вход сохранён',' · login saved'):'')+(a.origin==='file'?t(' · создан из файла .ovpn',' · made from an .ovpn file'):'')+' · '+provTx(a.provider)+(num(a.sessions_open)!==null?' · <b data-sess>'+t('сессий OpenVPN: ','OpenVPN sessions: ')+a.sessions_open+t(' из ',' of ')+(num(obj(a.provider).sessions)!==null?obj(a.provider).sessions:'—')+'</b>':'')+needTx(a)+(has(E,'sess:'+a.id)?' · '+chip(t('в черновике: ','in the draft: ')+esc(sessVal(E['sess:'+a.id].v,a)),'acc'):'')+' <button type="button" class="btn sm ghost" data-sv="sess" data-id="'+esc(a.id)+'">'+t('Сессий…','Sessions…')+'</button>'+(dr?' · '+chip(t('в черновике: ','in the draft: ')+esc(provVal(E['prov:'+a.id].v)),'acc'):'')+' <button type="button" class="btn sm ghost" data-sv="prov" data-id="'+esc(a.id)+'">'+t('Поставщик…','Provider…')+'</button></li>';}).join('')+'</ul><p class="small mute">':t('нет','none')):
(ac.length?ac.map(function(a){return '<b>'+esc(a.id)+'</b>'+(typeof a.provider==='string'?' '+esc(a.provider):'')+(num(a.servers)!==null?' · '+nsrv(a.servers):'')+(p==='wg'?' '+acBtn(a):'');}).join(p==='wg'?'<br>':'; '):t('нет','none')))+'</p>'+
'<div class="sech"><h3>'+t('Линии на ','Lines on ')+PN[p]+'</h3></div><div class="lines">'+(cards||'<p class="small mute">'+t('Линий на этом протоколе нет.','No lines on this protocol.')+'</p>')+'</div>'+
'<div class="sech"><h3>'+t('Серверы ','Servers ')+PN[p]+'</h3><span class="sp"></span><span class="small mute">'+t('Порядок:','Order:')+'</span><span class="seg" role="group" aria-label="'+t('Порядок серверов','Order of servers')+'">'+
[['fastest',t('Сначала самые быстрые','Fastest first')],['list',t('По моему порядку','My order')]].map(function(x){return '<button type="button" data-sv="mode" data-p="'+p+'" data-v="'+x[0]+'" aria-pressed="'+(S.order[p].mode===x[0])+'">'+x[1]+'</button>';}).join('')+'</span></div>'+
'<p class="hint">'+(list?t('Перебор идёт сверху вниз по вашему списку; после отказавшего сервера — следующий ниже, с переходом в начало. «1-й» ставит сервер первым.','The walk goes down your list; after a failed server comes the next one below, then from the top. «1st» puts a server first.'):t('Перебор идёт от самого быстрого живого сервера (меньше время первого ответа). «1-й» закрепляет сервер первым всегда.','The walk starts with the fastest live server (the shortest first answer). «1st» always pins a server first.'))+
(!B.order[p].own&&!list?t(' Действует общая настройка продукта, пока вы не выбрали своё.',' The common product setting applies until you choose.'):'')+'</p>'+
'<div class="row mv4">'+(list?'<button type="button" class="btn sm" data-sv="baddown" data-p="'+p+'">'+t('Проблемные вниз','Problem servers down')+'</button><span class="tiny mute">'+t('это ваш порядок перебора; проблемные строки помечены, сами не двигаются','this is your walk order; problem rows are marked and do not move by themselves')+'</span>':
'<button type="button" class="btn sm" data-sv="resort" data-p="'+p+'">'+t('Пересортировать','Sort again')+'</button><span class="tiny mute">'+t('Показ: работающие вверху, проблемные внизу, внутри — по последнему пингу. № — очередь перебора, показ её не меняет.','Shown: working on top, problem ones at the bottom, by the last ping inside. No. is the walk queue; the display does not change it.')+'</span>')+'</div>'+
'<div class="fbar"><div class="filters" role="group" aria-label="'+t('Страна','Country')+'">'+fb('c','all',t('Все страны','All countries'))+ctySort(Object.keys(cs).filter(function(x){return x!=='none';})).map(function(x){return fb('c',x,esc(cn(x)));}).join('')+(cs.none?fb('c','none',t('Страна не определена','Country unknown')):'')+'</div><div class="filters" role="group" aria-label="'+t('Состояние','State')+'">'+
fb('s','all',t('Все','All'))+fb('s','live',t('Отвечают','Answer'))+fb('s','bad',t('Пауза / нет ответа / не проверены','Paused / no answer / not checked'))+fb('s','off',t('Выключены','Off'))+'</div><input type="search" placeholder="'+t('Поиск: имя, адрес','Search: name, address')+'" data-sv="q" data-p="'+p+'" value="'+esc(f.q)+'" aria-label="'+t('Поиск ','Search ')+PN[p]+'"></div>'+
'<table class="srvtbl"><thead><tr><th>№</th><th>'+t('Состояние','State')+'</th><th>'+t('Сервер','Server')+'</th><th>'+t('Адрес','Address')+'</th><th>'+t('Страна','Country')+'</th><th>'+t('Линии','Lines')+'</th><th class="ra" title="'+t('Среднее время до первого ответа по последним попыткам; отказ считается как 30 с («нет ответа»)','The average time to the first answer over the recent attempts; a failure counts as 30 s («no answer»)')+'">'+t('Скорость ответа · ответы / отказы','Answer speed · answers / failures')+'</th><th>'+t('Вкл','On')+'</th><th class="ra">'+t('Приоритет · удалить','Priority · remove')+'</th></tr></thead><tbody>'+
(rows||'<tr><td colspan="9" class="small mute">'+(all.length?t('Нет серверов под фильтр.','No servers match the filter.'):t('Серверов нет: добавьте или загрузите файлы.','No servers: add one or load files.'))+'</td></tr>')+'</tbody></table>'+
'<div class="legend2"><span><i class="lamp g"></i>'+t('несёт трафик / резерв / отвечает','carries / reserve / answers')+'</span><span><i class="lamp y"></i>'+t('пауза после отказа','paused after a failure')+' (VPN-OWN-056)</span><span><i class="lamp r"></i>'+t('проверен: не отвечает','checked: no answer')+'</span><span><i class="lamp n"></i>'+t('не проверен / выключен','not checked / off')+'</span></div>'+
(gone.length?'<div class="wsec"><h3>'+t('Будут удалены после «Сохранить»','Will be removed after «Save»')+'</h3>'+gone.map(function(s){return '<div class="unk"><span><b>'+esc(dispName(s))+'</b> <span class="mono small mute">'+esc(s.host)+'</span></span><button type="button" class="btn sm" data-sv="undel" data-id="'+esc(s.id)+'">'+t('Вернуть','Put back')+'</button></div>';}).join('')+'</div>':'')+
(rem.length?'<details class="more"'+(openRem[p]?' open':'')+'><summary data-sv="rem" data-p="'+p+'">'+t('Удалённые вами: ','Removed by you: ')+rem.length+t(' — «Обновить из GL» их не возвращает',' — «Update from GL» does not bring them back')+'</summary>'+rem.map(function(x){var on=val('restore',x.key)===true;return '<div class="unk"><span><b>'+esc(x.name||x.host)+'</b> <span class="mono small mute">'+esc(x.host)+':'+esc(x.port)+'</span></span><button type="button" class="btn sm" data-sv="restore" data-id="'+esc(x.key)+'" aria-pressed="'+on+'">'+(on?t('Будет разрешён ✓','Will be allowed ✓'):t('Разрешить из GL','Allow from GL'))+'</button></div>';}).join('')+'</details>':'')+'</section>';
}
var openRem={};
function topHTML(){
var a=first(),b=a==='wg'?'ovpn':'wg',l=pair(),two=l&&l.members.length>1,st=obj(H.status?H.status():null),br=obj(st.settings).bridge,f=function(p){return S.servers.filter(function(s){return s.proto===p&&!s.gone;});},car=S.servers.filter(function(s){return s.real&&l&&s.real.carries.indexOf(l.id)>=0;})[0],nl=lanesOf(S.lines).length;
return '<div class="sv-top"><section class="card"><h2>'+t('Как идёт перебор','How the walk goes')+'</h2><p class="small">'+t('Золотое правило: при отказе линия сначала пробует <b>все живые серверы своего протокола</b>, и только потом переходит на другой протокол.','Golden rule: on a failure a line first tries <b>all live servers of its own protocol</b> and only then moves to the other protocol.')+'</p>'+
'<div class="porder"><span class="small mute">'+t('Порядок протоколов пары:','Protocol order of the pair:')+'</span><span class="pn"><i>1</i>'+PN[a]+'</span>'+(two?'<span class="arr">→</span><span class="pn"><i>2</i>'+PN[b]+'</span>':'')+'<button type="button" class="btn sm" data-sv="swap"'+(two&&l.primary?'':' disabled')+'>'+t('Поменять местами','Swap')+'</button>'+(two?'':'<span class="tiny mute">'+t('у пары один протокол','the pair has one protocol')+'</span>')+'</div>'+
'<p class="hint">'+t('Отказ сервера ','A server of ')+PN[a]+t(' → следующий живой сервер ',' fails → the next live server of ')+PN[a]+t(' (по порядку ниже) → … → все ',' (order below) → … → all ')+PN[a]+t(' исчерпаны (',' exhausted (')+codeLn('VPN-OWN-159',null,true)+')'+(two?t(' → канал переходит на ',' → the channel moves to ')+PN[b]+' ('+codeLn('VPN-OWN-034',null,true)+')':'')+'.</p>'+
(br!==undefined?'<p class="hint">'+(br!=='off'?t('Мост включён: пока перебираются серверы упавшего протокола, LAN идёт через живой туннель другого протокола (VPN-OWN-175).','The bridge is on: while the servers of the failed protocol are tried, the LAN goes through the live tunnel of the other protocol (VPN-OWN-175).'):t('Мост выключен в «Настройки › Свой VPN › Режим и мост».','The bridge is off in «Settings › Own VPN › Mode and bridge».'))+'</p>':'')+
'<div class="acts-row"><button type="button" class="btn pri" data-sv="add" data-p="wg">+ '+t('Добавить сервер','Add a server')+'</button><button type="button" class="btn" data-sv="upload">'+t('Загрузить файлы (.conf, .ovpn, .zip)','Load files (.conf, .ovpn, .zip)')+'</button><button type="button" class="btn" data-sv="gl">'+t('Обновить из GL','Update from GL')+'</button><button type="button" class="btn danger" data-sv="glrep"'+(B.mode==='off'?'':' disabled')+'>'+t('Заменить копию из GL…','Replace the copy from GL…')+'</button></div>'+
(B.mode==='off'?'':'<p class="tiny mute" data-sv-hint="glrep">'+t('«Заменить копию из GL» — только при выключенном режиме «Свой VPN».','«Replace the copy from GL» — only with «Own VPN» off.')+'</p>')+'</section>'+
'<section class="card"><h2>'+t('Сейчас','Now')+'</h2><div class="tiles">'+PS.map(function(p){var L=f(p);return '<div class="tile"><b>'+L.length+'</b><span>'+t('серверов в копии ','servers in the copy ')+PN[p]+' · '+nans(liveN(L))+' '+liveN(L)+'</span></div>';}).join('')+'<div class="tile"><b>'+S.lines.length+'</b><span>'+t('линий: пара + ','lines: the pair + ')+pl(nl,'линия','линии','линий','lane','lanes')+'</span></div></div>'+
'<dl class="kv small mt10"><dt>'+t('Несёт трафик','Carries traffic')+'</dt><dd>'+(B.mode!=='on'?t('режим «Свой VPN» выключен: VPN ведёт GL','«Own VPN» is off: GL runs VPN'):car?'<i class="lamp '+tileSt(l)+'"></i> '+PN[car.proto]+' · '+srvTag(car)+(tileSt(l)==='g'?'':' · '+roleTx(l)):'—')+'</dd><dt>'+t('Копия модуля','Module copy')+'</dt><dd>'+nsrv(B.servers.length)+t(' · ревизия ',' · revision ')+esc(B.rev)+'</dd>'+
(B.last.code?'<dt>'+t('Последнее','Last')+'</dt><dd>'+codeLn(str(B.last.code))+(num(B.last.t)&&c.fmtTime?' <span class="mute">'+esc(c.fmtTime(B.last.t))+'</span>':'')+'</dd>':'')+'</dl></section></div>';
}
/* a12-111 item 31 (blocker of -111: the reserve provider could not be chosen): «Резервный провайдер» - the main one, the reserve and its
state (не выбран / готов / держим WG поднятым / несёт сеть), «Сделать резервным» / «Убрать резерв» (staged; op provider_reserve), the
failover settings of «Настройки › Свой VPN › Режим и мост» as they run, how to add Proton (Help «Свой VPN: резервный провайдер») */
function provTitle(n){var r=B&&B.prov?B.prov.list.filter(function(x){return x.name===n;})[0]:null,p=PROV[n]||PROV.other;return r&&n!=='other'?r.title:typeof p==='string'?p:t(p[0],p[1]);}
function secTx(v){v=Math.max(0,Math.round(v));return v<120?v+t(' с',' s'):Math.floor(v/60)+t(' мин',' min');}
function resHTML(){
var P=B.prov;if(!P)return '';
var cur=val('resv','*'),moved=cur!==P.reserve,s=P.settings,kk=P.keep_kind.map(function(k){return PN[k]||k;}).join(' + ')||PN.wg;
var ST={none:['n',t('не выбран','not chosen')],empty:['r',t('выбран, но у него нет ни одного включённого сервера — работать не может','chosen, but it has no switched-on server — it cannot run')],
off:['n',t('выбран; переход на резерв выключен в настройках','chosen; the move to the reserve is off in the settings')],ready:['y',t('готов: поднимется, когда режим «Свой VPN» включён','ready: it comes up when «Own VPN» is on')],
starting:['y',t('поднимается: ','coming up: ')+kk],kept:['g',t('готов: держим ','ready: keeping ')+kk+t(' поднятым, сеть не несёт',' up, not carrying the network')],
down:['r',t('поднятый туннель резерва не отвечает — перебираются его серверы','the kept-up tunnel of the reserve does not answer — its servers are walked')],
carrying:['g',(P.bridge?t('несёт сеть как мост','carries the network as a bridge'):t('несёт сеть','carries the network'))+(P.for_s!=null?' — '+secTx(P.for_s):'')]};
var x=ST[P.state]||ST.none,rows=P.list.filter(function(r){return r.role!=='primary';});
var keepN=['WireGuard','OpenVPN',t('оба','both')][s.reserve_keep]||'WireGuard',num_=function(k){return num(s[k])!==null?s[k]:'—';};
return '<section class="card" data-sv-sec="reserve"><h2>'+t('Резервный провайдер','Reserve provider')+'</h2>'+
'<p class="small">'+t('Когда у основного провайдера перебраны <b>все живые серверы обоих протоколов</b>, сеть переходит на резервного провайдера (например Proton): ','When <b>every live server of both protocols</b> of the main provider was tried, the network moves to the reserve provider (for example Proton): ')+codeLn('VPN-OWN-561',null,true)+', '+codeLn('VPN-OWN-560',null,true)+'. '+t('Резерв держит поднятым один туннель без вашего трафика, поэтому переход — одна замена маршрута; обратно — сам, когда основной стабильно отвечает.','The reserve keeps one tunnel up without your traffic, so the move is one route replace; the way back is automatic once the main one answers steadily.')+'</p>'+
'<dl class="kv small"><dt>'+t('Основной','Main')+'</dt><dd>'+esc(provTitle(P.primary))+'</dd><dt>'+t('Резервный','Reserve')+'</dt><dd>'+(P.reserve?esc(provTitle(P.reserve)):t('не выбран','not chosen'))+(moved?' '+chip(t('после «Сохранить»: ','after «Save»: ')+(cur?esc(provTitle(cur)):t('нет','none')),'cw'):'')+'</dd>'+
'<dt>'+t('Состояние','State')+'</dt><dd><i class="lamp '+x[0]+'"></i> '+x[1]+(P.code?' · '+codeLn(P.code):'')+'</dd></dl>'+
(rows.length?rows.map(function(r){var on=r.name===cur;
return '<div class="wsec" data-resv="'+esc(r.name)+'"><h3>'+esc(r.title)+(on?' '+chip(t('резерв','reserve')):'')+'</h3><p class="small">WireGuard: '+nsrv(r.wg)+' · OpenVPN: '+pl(r.ovpn,'хост','хоста','хостов','host','hosts')+'</p><div class="acts-row">'+
(on?'<button type="button" class="btn sm" data-sv="resv" data-v="">'+t('Убрать резерв','Remove the reserve')+'</button>':r.ok?'<button type="button" class="btn sm pri" data-sv="resv" data-v="'+esc(r.name)+'">'+t('Сделать резервным','Make it the reserve')+'</button>':
'<button type="button" class="btn sm" disabled>'+t('Сделать резервным','Make it the reserve')+'</button> <span class="tiny mute">'+why(r.why)+(r.code?' · '+codeLn(r.code):'')+'</span>')+'</div></div>';}).join(''):
'<p class="small mute">'+t('Других провайдеров в копии нет.','The copy has no other provider.')+'</p>')+
'<p class="small">'+t('Как добавить Proton: загрузите его файл WireGuard <span class="mono">.conf</span> кнопкой «Загрузить файлы» (для OpenVPN — <span class="mono">.ovpn</span> и логин/пароль OpenVPN Proton), нажмите «Сохранить», затем здесь «Сделать резервным» и снова «Сохранить». У Proton Free одно подключение: не подключайте этот аккаунт с телефона или компьютера (','How to add Proton: load its WireGuard <span class="mono">.conf</span> file with «Load files» (for OpenVPN — the <span class="mono">.ovpn</span> and the Proton OpenVPN login/password), press «Save», then «Make it the reserve» here and «Save» again. Proton Free has one connection: do not connect this account from a phone or a computer (')+codeLn('VPN-OWN-569',null,true)+'). '+t('Линии резерв по умолчанию не используют (настройка в окне линии).','Lanes do not use the reserve by default (a setting in the lane window).')+'</p>'+
'<dl class="kv small mt10"><dt>'+t('Переходить на резерв, когда основной перебран весь','Move to the reserve when the main one is exhausted')+'</dt><dd>'+yn(s.provider_failover===1)+'</dd>'+
'<dt>'+t('Возврат на основного после стабильной работы','Back to the main one after stable answers')+'</dt><dd>'+num_('provider_return_after')+t(' с',' s')+'</dd>'+
'<dt>'+t('Резерв как мост при долгом простое','Reserve as a bridge on a long outage')+'</dt><dd>'+yn(s.provider_bridge===1)+(s.provider_bridge===1?t(', через ',', after ')+num_('provider_bridge_after')+t(' с без интернета',' s without internet'):'')+'</dd>'+
'<dt>'+t('Резерв как мост сразу, когда провайдер молчит','Reserve as a bridge at once when the provider is silent')+'</dt><dd>'+yn(s.provider_bridge_silent===1)+'</dd>'+
'<dt>'+t('Тариф резерва: подключений одновременно','Reserve plan: simultaneous connections')+'</dt><dd>'+num_('reserve_plan')+'</dd><dt>'+t('Держать поднятым у резерва','Keep up on the reserve')+'</dt><dd>'+keepN+'</dd></dl>'+
'<p class="tiny mute">'+t('Эти строки меняются в «Настройки › Свой VPN › Режим и мост».','These rows are changed in «Settings › Own VPN › Mode and bridge».')+'</p></section>';
}
/* ---------- HTML: lines and rules ---------- */
var ICOL={youtube:'#e23d35',bank:'#1f9e4f',tv:'#8e5bd8',netflix:'#14202c',google:'#0b63c5',telegram:'#16a3b8'};
function icon(l){var n=l.name.replace(/[^A-Za-zА-Яа-яЁё0-9]/g,'').slice(0,2).toUpperCase();return '<span class="ricon" data-bg="'+(ICOL[l.name.toLowerCase()]||'#5a6774')+'" aria-hidden="true">'+esc(n||'•')+'</span>';}
function protos(l){var a=l.members.slice();a.sort(function(x,y){var f=l.role==='pair'?l.primary:l.active;return (x.tunnel===f?0:1)-(y.tunnel===f?0:1);});return a;}
/* a13-152 (Codex r1 5): while the reserve provider carries, the server is no member of this line - the state names it (core.server) */
function carrierOf(l){var c=l.real&&l.real.core;return S.servers.filter(function(s){return s.real&&s.real.carries.indexOf(l.id)>=0;})[0]||
(c&&!c.follow&&c.server&&c.state==='alive'?S.servers.filter(function(s){return s.real&&s.id===c.server;})[0]:null)||null;}
function statusChip(l){var s=carrierOf(l),q=tileSt(l);
if(!l.real.enabled)return '<span class="chip cw"><i class="lamp n"></i>'+t('сейчас выключена: трафик идёт через пару','off now: the traffic goes through the pair')+'</span>';
if(B.mode!=='on')return '<span class="chip cw"><i class="lamp n"></i>'+t('режим «Свой VPN» выключен','«Own VPN» is off')+'</span>';
if(q==='y'||q==='n')return '<span class="chip cw'+(q==='y'?' warn':'')+'"><i class="lamp '+q+'"></i>'+roleTx(l)+(s?' · '+srvTag(s):'')+'</span>';
if(q==='g'&&!s)return '<span class="chip ok cw"><i class="lamp g"></i>'+(followOf(l)?t('едет за парой','rides the pair'):t('работает','works'))+'</span>';
if(q==='r'&&s)return '<span class="chip bad cw"><i class="lamp r"></i>'+t('не отвечает: ','no answer: ')+PN[s.proto]+' · '+srvTag(s)+'</span>';
return s?'<span class="chip ok cw"><i class="lamp g"></i>'+t('несёт: ','carries: ')+PN[s.proto]+' · '+srvTag(s)+'</span>':'<span class="chip bad cw"><i class="lamp r"></i>'+t('нет живого сервера','no live server')+'</span>';}
function whereHTML(l){var P=protos(l),s=carrierOf(l);
return '<h4>'+t('Куда','Where')+'</h4><div class="porder">'+P.map(function(m,i){return '<span class="pn"><i>'+(i+1)+'</i>'+PN[m.proto]+'</span>';}).join('<span class="arr">→</span>')+'</div>'+P.map(function(m){var M=mList(m);
return '<div class="small">'+PN[m.proto]+': <b>'+M.length+'</b> '+nsel(M.length)+' · '+esc(cnl(m.countries))+'</div>'+(M.length?'<div class="dlist">'+M.slice(0,4).map(function(x){return '<span class="chip"><i class="lamp '+stateOf(x).lamp+'"></i>'+esc(x.fresh?x.name:x.id)+'</span>';}).join('')+(M.length>4?chip('+'+(M.length-4)):'')+'</div>':'');}).join('')+
(s&&B.mode==='on'?'<div class="small mt4">'+t('Сейчас: ','Now: ')+'<i class="lamp '+tileSt(l)+'"></i> '+srvTag(s)+'</div>':'')+(P.length?'<div class="row mt8">'+P.map(function(m){return '<button type="button" class="btn sm" data-sv="line" data-l="'+esc(l.id)+'" data-p="'+m.proto+'">'+t('Серверы ','Servers ')+PN[m.proto]+'…</button>';}).join('')+'</div>':'');}
function chainHTML(l){
var P=protos(l),a=P[0],n=1,h='';if(!a)return '<h4>'+t('При отказе','On failure')+'</h4><p class="small mute">—</p>';
h+='<li><i>'+(n++)+'</i><span>'+t('Другой живой сервер ','Another live server of ')+PN[a.proto]+' ('+esc(cnl(a.countries))+')'+t(' — все по очереди',' — all in turn')+'</span></li>';
h+=!l.fallback?'':l.fallback.on?'<li><i>'+(n++)+'</i><span>'+t('Другая страна: ','Another country: ')+esc(ocText(l))+' (VPN-OWN-074)</span></li>':'<li class="no"><i>–</i><span>'+t('Другая страна','Another country')+'</span>&nbsp;— '+(l.fallback.locked?t('нет: линия «Стабильная»','no: a Stable lane'):t('нет','no'))+'</li>';
h+=P[1]?(l.role==='pair'||l.other_protocol?'<li><i>'+(n++)+'</i><span>'+t('Другой протокол: ','The other protocol: ')+PN[P[1].proto]+(l.role==='pair'?' (VPN-OWN-034)':t(' — те же шаги',' — the same steps'))+'</span></li>':'<li class="no"><i>–</i><span>'+t('Другой протокол','The other protocol')+'</span>&nbsp;— '+t('выключено','off')+'</li>'):'<li class="no"><i>–</i><span>'+t('Другой протокол','The other protocol')+'</span>&nbsp;— '+t('второго туннеля нет','there is no second tunnel')+'</li>';
h+=l.role==='pair'?'<li class="blk"><i>'+n+'</i><span>'+t('Не отвечает ничего: kill switch держит LAN, утечки нет (VPN-OWN-055)','Nothing answers: the kill switch holds the LAN, no leak (VPN-OWN-055)')+'</span></li>':'<li class="blk"><i>'+n+'</i><span>'+t('Всё исчерпано: сайты линии <b>блокируются</b>, утечки нет (VPN-OWN-073)','All exhausted: the sites of the lane are <b>blocked</b>, no leak (VPN-OWN-073)')+'</span></li>';
return '<h4>'+t('При отказе','On failure')+'</h4><ul class="chain">'+h+'</ul>'+(l.role==='lane'?'<p class="tiny mute mt4">'+w2(NA,'end')+'</p>':'')+holdHTML(l);
}
/* a12-82 «Держать страну»: the setting and the state of the wait on the card of the line */
function holdTo(l){return l.role==='lane'?(l.fallback&&l.fallback.countries&&l.fallback.countries.length?l.fallback.countries.map(cn).join(' → '):t('любая страна','any country')):(l.hold.to?l.hold.to.map(cn).join(' → '):t('любая страна','any country'));}
function holdHTML(l){
var h=l.hold;if(!h)return '';var r=l.real.hold||h,pend=!eq(val('hold',l.id),base('hold',l.id)),x='';
if(!h.on)x='<p class="small">'+t('Выключено: при отказе линия может уйти в другую страну по своим правилам.','Off: on a failure the line may go to another country by its own rules.')+'</p>';
else{x='<p class="small">'+chip(esc(cn(h.country)),'cw')+' '+t('только серверы этой страны, оба протокола; мост — только в эту страну.','only the servers of this country, both protocols; the bridge only into this country.')+'</p>'+
'<p class="small">'+(h.leave?t('Через ','After ')+h.after+t(' мин ожидания — уход по списку: ',' min of waiting — leave per the list: ')+esc(holdTo(l)):t('Уход в другие страны выключен: линия ждёт свою страну.','Leaving to other countries is off: the line waits for its country.'))+'</p>';}
if(r.on&&B.mode==='on'){
if(r.state==='wait')x+='<p class="small">'+codeLn('VPN-OWN-194')+'</p><p class="small"><b>'+t('Ждём ','Waiting ')+esc(mins(r.waited))+'</b>'+(r.left!=null?t(' · до ухода ',' · until leaving ')+esc(mins(r.left)):'')+'</p>';
else if(r.state==='out')x+='<p class="small">'+codeLn('VPN-OWN-195')+'</p>';
else if(r.state==='away')x+='<p class="small">'+chip(t('сейчас вне своей страны: вернётся обычной сменой сервера (VPN-OWN-196)','outside its country now: comes back by the normal server change (VPN-OWN-196)'),'warn cw')+'</p>';
}
return '<h4 class="mt8">'+t('Держать страну','Hold the country')+(pend?' '+chip(t('изменено, не сохранено','changed, not saved'),'warn'):'')+'</h4>'+x+'<div class="row mt4"><button type="button" class="btn sm" data-sv="hold" data-l="'+esc(l.id)+'">'+t('Держать страну…','Hold the country…')+'</button></div>';
}
function ruleCard(l,i,n){
var a=addrN(l),id='data-l="'+esc(l.id)+'"';
return '<section class="card rcard'+(!l.enabled&&!l.real.enabled?' off':'')+'" data-rid="'+esc(l.id)+'" draggable="true"><div class="rh"><span class="hd" aria-hidden="true">⋮⋮</span><span class="rno">'+(i+1)+'</span>'+icon(l)+'<div class="rt"><h3>'+esc(hname(l))+'</h3>'+devBlock([t('набор ','set ')+l.set,t('туннели ','tunnels ')+l.members.map(function(m){return m.tunnel;}).join(' / ')])+'</div>'+statusChip(l)+charChip(l)+'<span class="sp"></span>'+pendL(l)+tglHTML(l,'r')+
' <button type="button" class="ib" data-sv="rup" '+id+' aria-label="'+t('Выше','Up')+': '+esc(l.name)+'"'+(i?'':' disabled')+'>↑</button><button type="button" class="ib" data-sv="rdown" '+id+' aria-label="'+t('Ниже','Down')+': '+esc(l.name)+'"'+(i<n-1?'':' disabled')+'>↓</button></div>'+
'<div class="rgrid"><div class="rcol"><h4>'+t('Что идёт','What goes')+'</h4><div class="small">'+(a?'<b>'+t('Адреса: ','Addresses: ')+(a.d+a.n)+'</b> · '+t('доменов ','domains ')+a.d+t(', IP / подсетей ',', IPs / subnets ')+a.n:t('Число адресов: нет данных от модуля.','Number of addresses: no data from the module.'))+'</div><p class="tiny mute">'+t('Домен включает поддомены. Список открывается и сохраняется в своём окне.','A domain includes its subdomains. The list opens and saves in its own window.')+'</p><div class="row mt8">'+addrBtn(l,true)+'</div>'+
'<div class="small mt8"><b>'+t('Устройства: ','Devices: ')+'</b>'+chip(t('все устройства LAN','all LAN devices'))+'</div><div class="mt4">'+na(t('Устройства…','Devices…'),'devices')+'</div></div><div class="rcol">'+whereHTML(l)+'</div><div class="rcol">'+chainHTML(l)+'</div></div>'+
offLine(l)+'<div class="rfoot"><button type="button" class="btn sm" data-sv="redit" '+id+'>'+t('Изменить…','Change…')+'</button>'+
(l.removing?chip(t('будет удалена после «Сохранить»','will be deleted after «Save»'),'warn')+' <button type="button" class="btn sm" data-sv="lrmundo" '+id+'>'+t('Не удалять','Keep it')+'</button>':
'<button type="button" class="btn sm danger" data-sv="lrm" '+id+'>'+t('Удалить линию…','Delete the lane…')+'</button>')+'</div></section>';
}
function rulesHTML(){
var L=S.lines.filter(function(l){return l.role==='lane';}),p=pair(),on=L.filter(function(l){return l.real.enabled;});
return '<div class="sv-top"><section class="card"><h2>'+t('Как трафик выбирает линию','How traffic chooses a line')+'</h2><div class="flow"><span class="st"><b>'+t('Устройство LAN','LAN device')+'</b>'+t('шлёт запрос','sends a request')+'</span><span class="ar">→</span><span class="st"><b>'+t('Правила сверху вниз','Rules from the top')+'</b>'+(on.length?on.map(function(l,i){return (i+1)+' '+esc(hname(l));}).join(' · '):t('включённых линий нет','no lane is on'))+'</span><span class="ar">→</span><span class="st"><b>'+t('Первое совпавшее','The first match')+'</b>'+t('его линия и её серверы','its lane and its servers')+'</span></div>'+
'<div class="flow"><span class="st"><b>'+t('Не совпало ни одно','No match')+'</b>'+t('все остальные адреса','all other addresses')+'</span><span class="ar">→</span><span class="st"><b>'+t('Пара','Pair')+'</b>'+t('весь остальной трафик','all other traffic')+'</span></div>'+
'<p class="hint">'+t('Порядок правил действует для IP и подсетей. Домены пока выбирают линию по самому длинному совпадению, а не по порядку: переделки DNS линий в этой версии нет.','The order of rules applies to IPs and subnets. Domains still choose a lane by the longest match, not by the order: lane DNS is not reworked in this version.')+'</p><p class="hint">'+t('Локальные адреса (LAN, гостевая сеть, сеть модема) в линии не попадают никогда (VPN-OWN-079).','Local addresses (LAN, guest network, modem network) never get into lanes (VPN-OWN-079).')+'</p>'+
'<div class="acts-row">'+(B.unsupported.indexOf('lane_create')<0?'<button type="button" class="btn sm" data-sv="lnew">+ '+t('Новая линия…','New lane…')+'</button>':na('+ '+t('Новая линия','New lane'),'create'))+na(t('Взять правила из GL','Take the GL rules'),'gl')+'</div></section><section class="card"><h2>'+t('DNS для доменов','DNS for domains')+'</h2><p class="small">'+t('Домены линий разрешает свой DNS модуля — через туннель самой линии.','The module\'s own DNS resolves the domains of the lanes through the tunnel of the lane itself.')+'</p><p class="small">'+codeLn('VPN-OWN-080')+'</p><p class="small">'+codeLn('VPN-OWN-082')+'</p><p class="small mute">'+t('IP-адресам и подсетям DNS не нужен.','IPs and subnets need no DNS.')+'</p></section></div>'+
'<div class="sech"><h3>'+t('Правила (проверяются сверху вниз)','Rules (checked from the top)')+'</h3><span class="small mute">'+t('перетащите карточку или ↑ ↓','drag a card or use ↑ ↓')+'</span></div><div class="rlist">'+(L.length?L.map(function(l,i){return ruleCard(l,i,L.length);}).join(''):'<section class="card"><p class="small mute">'+t('Линий нет: весь трафик идёт через пару.','No lanes: all traffic goes through the pair.')+'</p></section>')+remLanes()+
(p?'<section class="card rcard pair"><div class="rh"><span class="rno last">'+(L.length+1)+'</span><span class="ricon" data-bg="#5a6774" aria-hidden="true">'+t('ВСЁ','ALL')+'</span><div class="rt"><h3>'+t('Весь остальной трафик → Пара','All other traffic → Pair')+'</h3><div class="tiny mute">'+t('всегда последнее правило · удалить нельзя · выключателя нет: включается режимом «Свой VPN»','always the last rule · cannot be deleted · no switch: it follows the mode «Own VPN»')+'</div></div>'+statusChip(p)+'</div><div class="rgrid"><div class="rcol"><h4>'+t('Что идёт','What goes')+'</h4><p class="small">'+t('Всё, что не совпало с правилами выше, со всех устройств LAN.','Everything that did not match the rules above, from all LAN devices.')+'</p><p class="tiny mute">'+t('Локальные адреса идут напрямую, не в VPN.','Local addresses go directly, not into VPN.')+'</p></div><div class="rcol">'+whereHTML(p)+'</div><div class="rcol">'+chainHTML(p)+'</div></div></section>':'')+'</div>';
}
/* ---------- the page frame ---------- */
function bannerHTML(){
var h='',btn=function(a,x,cl){return '<button type="button" class="btn sm '+(cl||'')+'" data-sv="'+a+'">'+x+'</button>';};
if(unknown)h+='<div class="note warn" role="alert" data-sv-msg="unknown"><p><b>'+t('Ответа роутера нет: результат неизвестен.','No answer from the router: the result is unknown.')+'</b> '+t('Состояние прочитано заново, ваши правки на месте. Повтор того же запроса безопасен: роутер применит его не больше одного раза.','The state was read again, your edits are kept. Repeating the same request is safe: the router applies it at most once.')+'</p><p class="row">'+btn('repeat',t('Узнать результат (повторить тот же запрос)','Find out (repeat the same request)'),'pri')+btn('forget',t('Не повторять, править дальше','Do not repeat, go on editing'))+'</p></div>';
if(err&&B)h+='<div class="note bad" role="alert"><p>'+(err.lost?t('Роутер не отвечает: показано последнее прочитанное состояние.','The router does not answer: the last reading is shown.'):codeLn(err.code)+' '+why(err.why))+'</p></div>';
if(B&&B.mode!=='on')h+='<div class="note" data-sv-msg="mode"><p>'+(B.mode==='off'?t('Сейчас серверы ведёт GL (режим «GL»). Здесь правится копия модуля; она начнёт работать, когда вы включите «Свой VPN».','GL runs the servers now (mode «GL»). Here you edit the module copy; it works when you switch «Own VPN» on.'):t('Режим сейчас переключается или неизвестен: сохранение может быть отклонено.','The mode is switching or unknown: saving may be refused.'))+'</p></div>';
h+=msg;
if(errs&&errs.length)h+='<div class="note bad" data-sv-msg="errors"><ul class="small">'+errs.map(function(x,i){return '<li>'+esc(x.tx)+' — '+(x.code?codeLn(x.code,why(x.why)||null):why(x.why))+(x.id?' <span class="mono">'+esc(x.id)+'</span>':'')+(x.keys.length||x.ref?' <button type="button" class="btn sm" data-sv="dropop" data-i="'+i+'">'+t('Убрать это изменение','Drop this change')+'</button>':'')+'</li>';}).join('')+'</ul></div>';
if(conf.length)h+='<div class="note warn" data-sv-msg="conflicts"><p><b>'+t('Изменилось на роутере, пока вы правили:','Changed on the router while you were editing:')+'</b></p><ul class="small">'+conf.map(function(x,i){return '<li>'+esc(tell(x.e))+(x.lost?' — '+t('этого больше нет на роутере, правка снята','it is no longer on the router, the edit was dropped'):' · '+t('на роутере теперь: ','on the router now: ')+esc(vtx(x.e,x.cur))+' <button type="button" class="btn sm" data-sv="cmine" data-i="'+i+'">'+t('Оставить моё','Keep mine')+'</button> <button type="button" class="btn sm" data-sv="ctheirs" data-i="'+i+'">'+t('Взять с роутера','Take the router\'s')+'</button>')+'</li>';}).join('')+'</ul>'+(conf.every(function(x){return x.lost;})?'<p>'+btn('cok',t('Понятно','OK'))+'</p>':'')+'</div>';
return h;
}
function barHTML(){
var n=count();
return '<div class="savebar2'+(n?' dirty':'')+'"><div class="t" role="status">'+(saving?'<b>'+t('Сохраняется…','Saving…')+'</b>':n?'<b class="dirty">'+t('Не сохранено: ','Not saved: ')+pl(n,'изменение','изменения','изменений','change','changes')+'.</b> <span class="mute">'+t('Ничего не применено и ничего не перезапущено, пока вы не нажмёте «Сохранить».','Nothing is applied and nothing is restarted until you press «Save».')+'</span>':
'<span class="mute">'+t('Несохранённых изменений нет. Изменения применяются только кнопкой «Сохранить» — без перезапуска туннелей.','No unsaved changes. Changes apply only with «Save», without restarting the tunnels.')+'</span>')+'</div><button type="button" class="btn" data-sv="undo"'+(n&&!saving&&!unknown?'':' disabled')+'>'+t('Отменить всё','Undo all')+'</button><button type="button" class="btn pri" data-sv="save"'+(n&&!saving&&!unknown?'':' disabled')+'>'+t('Сохранить','Save')+'</button></div>';
}
function bodyHTML(){
if(!B)return {main:'<section class="card">'+(err?'<p><b>'+t('Список серверов не прочитан.','The list of servers was not read.')+'</b></p><p>'+(err.lost?t('Нет ответа роутера.','No answer from the router.'):(err.code?codeLn(err.code)+' ':'')+(err.why?why(err.why):t('Бэкенд этой версии не отдаёт список серверов (servers_get).','The backend of this version does not give the list of servers (servers_get).')))+'</p><button type="button" class="btn" data-sv="reread">'+t('Прочитать ещё раз','Read again')+'</button>':'<p class="small">'+t('Загрузка…','Loading…')+'</p>')+'</section>',a:'',b:''};
eff();if(VIEW==='rules')return {main:rulesHTML(),a:'',b:''};
var p=first();return {main:tilesHTML()+topHTML()+resHTML(),a:blockHTML(p),b:blockHTML(p==='wg'?'ovpn':'wg')};
}
/* a12-83 (owner 26.11 decision 30): the page lives INSIDE «Настройки › Свой VPN» (the shell draws the crumb and the sub-tabs) */
function embHTML(){return '<div data-svb="banner"></div><div data-svb="main"></div><div data-svb="a"></div><div data-svb="b"></div><div class="sv-bar" data-svb="bar"></div>';}
function frameHTML(){
return '<div class="sv-hdr"><div class="wrap"><div class="sv-hl"><b class="sv-br">HomenS<span class="ai">.AI</span> Auto VPN</b><p class="crumb" id="sv-h" tabindex="-1">'+t('Настройки › Свой VPN › ','Settings › Own VPN › ')+'<b data-svb="crumb"></b></p></div><button type="button" class="btn sm" data-sv="close">'+t('Закрыть','Close')+' ✕</button></div></div>'+
'<div class="wrap"><div class="subtabs" data-svb="tabs"></div><div data-svb="banner"></div><div data-svb="main"></div><div data-svb="a"></div><div data-svb="b"></div><div class="sv-bar" data-svb="bar"></div></div><footer class="attr"><div class="wrap"><strong>HomenS<span class="ai">.AI</span></strong><span>© 2026 Serhii Khomenko · homensai.com</span></div></footer>';
}
var node=null,cache={},host=null,down=false,timer=null,obs=null,tmr=0,toastEl=null,EMB=false,keyed=false;
function qs(s){return node&&node.querySelector?node.querySelector(s):null;}
var KEY=['data-sv','data-id','data-p','data-k','data-v','data-l','data-i'];
function focusKey(){var a=typeof document!=='undefined'?document.activeElement:null;if(!node||!a||!node.contains||!node.contains(a)||!a.getAttribute||!a.getAttribute('data-sv'))return null;
return {k:KEY.map(function(x){return a.getAttribute(x);}),s:a.type==='search'?[a.selectionStart,a.selectionEnd]:null};}
function focusBack(f){if(!f)return;var L=node.querySelectorAll('[data-sv="'+f.k[0]+'"]');for(var i=0;i<L.length;i++){var n=L[i];if(KEY.every(function(x,j){return n.getAttribute(x)===f.k[j];})){n.focus({preventScroll:true});if(f.s)try{n.setSelectionRange(f.s[0],f.s[1]);}catch(e){}return;}}}
function codesIn(h){return String(h).replace(/\((VPN-OWN-\d{3})\)/g,function(_,k){return '— '+codeLn(k,null,true);});}  /* a12-98 U-13: no nested «(…).).» */
function put(k,h){h=codesIn(h);var n=qs('[data-svb="'+k+'"]');if(!n||cache[k]===h)return;n.innerHTML=h;cache[k]=h;var i,L=n.querySelectorAll('[data-w]');for(i=0;i<L.length;i++)L[i].style.setProperty('width',L[i].getAttribute('data-w')+'%');L=n.querySelectorAll('[data-bg]');for(i=0;i<L.length;i++)L[i].style.setProperty('background',L[i].getAttribute('data-bg'));}
function paint(){
if(B)eff();if(!node)return;
if(down){tmr=1;return;}  // a press or a drag in progress is never repainted away
var f=focusKey(),h=bodyHTML();
put('crumb',VIEW==='rules'?t('Линии и правила','Lines and rules'):t('Серверы и линии','Servers and lines'));
put('tabs',[['srv',t('Серверы и линии','Servers and lines')],['rules',t('Линии и правила','Lines and rules')]].map(function(x){return '<button type="button" data-sv="view" data-v="'+x[0]+'"'+(VIEW===x[0]?' aria-current="page"':'')+'>'+x[1]+'</button>';}).join(''));
put('banner',bannerHTML());put('main',h.main);put('a',h.a);put('b',h.b);put('bar',B?barHTML():'');focusBack(f);fitTables();
}
/* a12-110 T3: a server table wider than its card turns into the card (stacked) layout of the phone - MEASURED (the table's own minimum
width with the theme's real fonts and buttons), not a fixed 760 px: in LuCI the table needed ~1160 px and overflowed the card on 1920 */
function fitTables(){if(!node||!node.querySelectorAll)return;fitWatch();var L=node.querySelectorAll('table.srvtbl'),i,tb,box;
for(i=0;i<L.length;i++){tb=L[i];box=tb.parentNode;if(!box||!box.clientWidth||!tb.classList)continue;
tb.classList.remove('stack');
if(tb.offsetWidth>box.clientWidth+1)tb.classList.add('stack');}}
var fitOn=false;function fitWatch(){if(fitOn||typeof window==='undefined'||!window.addEventListener)return;fitOn=true;window.addEventListener('resize',function(){if(node&&node.isConnected)fitTables();});}
function toast(x){if(!node){if(c.toast)c.toast(x);return;}if(toastEl)toastEl.remove();toastEl=document.createElement('div');toastEl.className='toast';toastEl.setAttribute('role','status');toastEl.textContent=x;node.appendChild(toastEl);var me=toastEl;later(function(){me.remove();},6000);}
function plain(h){return String(h).replace(/<[^>]*>/g,'').replace(/&lt;/g,'<').replace(/&gt;/g,'>').replace(/&quot;/g,'"').replace(/&#39;/g,"'").replace(/&amp;/g,'&');}
/* ---------- dialogs: own layer inside the page (focus trap, Escape, focus back) ---------- */
var DL=[];
function dlg(o){
if(c.dlg)return c.dlg(o);
var bg=document.createElement('div'),from=document.activeElement,fk=focusKey(),warned=false,dirty=false;bg.className='modal-bg';
bg.innerHTML='<div class="modal'+(o.wide?' wide':'')+'" role="dialog" aria-modal="true" aria-labelledby="sv-dt"><h2 id="sv-dt" tabindex="-1">'+esc(o.title)+'</h2><div class="mbx">'+codesIn(o.body)+'</div><p class="small sv-dm" role="alert"></p><div class="acts">'+(o.buttons||[{t:t('Понятно','OK'),cls:'pri'}]).map(function(b,i){return '<button type="button" class="btn '+(b.cls||'')+'" data-mb="'+i+'"'+(b.dis?' disabled':'')+'>'+esc(b.t)+'</button>';}).join('')+'</div></div>';
var d={bg:bg,q:function(s){return bg.querySelector(s);},all:function(s){return [].slice.call(bg.querySelectorAll(s));},say:function(h){bg.querySelector('.sv-dm').innerHTML=h;},close:function(){var i=DL.indexOf(d);if(i<0)return;DL.splice(i,1);bg.remove();if(o.onClose)o.onClose();if(from&&from.isConnected)from.focus({preventScroll:true});else focusBack(fk);},
esc:function(){if(dirty&&o.guard&&!warned){warned=true;d.say(t('Введённое пропадёт. Нажмите Escape ещё раз, чтобы закрыть.','What you entered will be lost. Press Escape again to close.'));return;}d.close();}};
bg.addEventListener('click',function(e){var x=e.target.closest('[data-mb]');if(x){var b=(o.buttons||[{}])[+x.getAttribute('data-mb')];if(!b.fn||b.fn(d)!==false)d.close();}else if(e.target===bg&&!o.guard)d.close();});
bg.addEventListener('input',function(){dirty=true;});
DL.push(d);node.appendChild(bg);if(o.onOpen)o.onOpen(d);var f=bg.querySelector(o.focus||'input:not([disabled]):not([type=file]),select,.acts .btn');if(f)f.focus();return d;
}
function after(){eff();paint();}
function stage(f){if(locked())return;f();msg='';errs=null;after();}
function lockBtn(f){return function(d){if(locked())return false;return f(d);};}
function toggle(id,want){
var s=srv(id);if(!s||s.fresh||rmLeaving(s)||locked())return repaintAll();
if(want){stage(function(){set('enabled',id,true);});return;}
var bad=linesLeft(s);
if(bad.length){dlg({title:t('Выключить нельзя','It cannot be switched off'),body:'<p class="note bad">'+codeLn('VPN-OWN-180')+'<br>'+t('Линия «','The line «')+esc(lshort(bad[0]))+t('» осталась бы без серверов.','» would have no servers.')+'</p>'});return repaintAll();}
if(carrying(s)){var nx=nextOf(s);dlg({title:t('Выключить несущий сервер?','Switch the carrying server off?'),body:'<p class="note warn">'+codeLn('VPN-OWN-179')+'<br>'+t('После «Сохранить» линия сначала перейдёт на ','After «Save» the line first moves to ')+(nx?'<b>'+esc(nx.name)+'</b>':t('другой протокол (VPN-OWN-034)','the other protocol (VPN-OWN-034)'))+t(', затем сервер выйдет из перебора.',', then the server leaves the walk.')+'</p>',
buttons:[{t:t('Отмена','Cancel'),cls:'ghost'},{t:t('Выключить','Switch off'),cls:'danger',fn:lockBtn(function(){stage(function(){set('enabled',id,false);});})}],onClose:repaintAll});return repaintAll();}
stage(function(){set('enabled',id,false);if(S.order[s.proto].pin===id)set('pin',s.proto,null);});
var left=S.lines.filter(function(l){var m=mem(l,s.proto);return m&&s.tun.indexOf(m.tunnel)>=0&&!S.servers.some(function(x){return inWalk(x,m);});});
if(left.length)toast(t('В линии «','In the line «')+lshort(left[0])+t('» не осталось включённых серверов ','» no server is on for ')+PN[s.proto]+t(': при отказе она сразу пойдёт на другой протокол.',': on a failure it goes straight to the other protocol.'));
}
function delDlg(id){
var s=srv(id);if(!s||rmLeaving(s)||locked())return;
if(s.fresh){stage(function(){dropNew(id);});return;}
var bad=linesLeft(s),st=stateOf(s),car=carrying(s),nx=car?nextOf(s):null,l=car?line(s.real.carries.concat(s.real.reserves)[0]):null;
if(bad.length)return dlg({title:t('Удалить нельзя','It cannot be removed'),body:'<p class="note bad">'+codeLn('VPN-OWN-180')+'<br>'+t('У линии «','The line «')+esc(lshort(bad[0]))+t('» не останется ни одного включённого сервера. Сначала добавьте другой сервер в эту линию.','» would have no switched-on server. Add another server to this line first.')+'</p>'});
return dlg({title:t('Удалить сервер?','Remove the server?'),body:'<dl class="kv"><dt>'+t('Сервер','Server')+'</dt><dd><b>'+esc(dispName(s))+'</b> · <span class="mono">'+esc(s.id)+'</span></dd><dt>'+t('Адрес','Address')+'</dt><dd class="mono">'+esc(s.host)+':'+esc(s.port)+'</dd><dt>'+t('Протокол','Protocol')+'</dt><dd>'+PN[s.proto]+(acc(s)?' · '+esc(acc(s)):'')+'</dd><dt>'+t('Состояние','State')+'</dt><dd><i class="lamp '+st.lamp+'"></i> '+esc(st.tx)+'</dd></dl>'+
(car?'<p class="note bad mt10"><b>'+t('Этот сервер сейчас ','This server now ')+(s.real.carries.length?t('несёт трафик','carries the traffic'):t('держит горячий резерв','holds the hot reserve'))+t(' линии «',' of the line «')+esc(l?lshort(l):'')+'».</b><br>'+codeLn('VPN-OWN-179')+'<br>'+t('После «Сохранить» модуль сначала переведёт линию на ','After «Save» the module first moves the line to ')+(nx?'<b>'+esc(nx.name)+'</b> (<span class="mono">'+esc(nx.id)+'</span>, VPN-OWN-012)':t('другой протокол (VPN-OWN-034)','the other protocol (VPN-OWN-034)'))+t(', и только потом уберёт этот сервер. Короткий перерыв возможен.',', and only then removes this server. A short gap is possible.')+'</p><label class="ck"><input type="checkbox" data-dl-ok> '+t('Понимаю: линия переключится на другой сервер.','I understand: the line switches to another server.')+'</label>':'<p class="hint mt10">'+t('Сервер выходит из перебора. Остальные идут в прежнем порядке.','The server leaves the walk. The others keep their order.')+'</p>')+
'<p class="small mute">'+t('Удаляется только из копии модуля. В GL ничего не меняется; «Обновить из GL» удалённый сервер не возвращает.','It is removed only from the module copy. Nothing changes in GL; «Update from GL» does not bring it back.')+'</p>',
buttons:[{t:t('Отмена','Cancel'),cls:'ghost'},{t:t('Удалить','Remove'),cls:'danger',dis:car,fn:lockBtn(function(){stage(function(){set('gone',id,true);delete E['enabled:'+id];Object.keys(E).forEach(function(k){if(k.indexOf('f:'+id+'|')===0)delete E[k];});if(S.order[s.proto].pin===id)set('pin',s.proto,null);});})}],
onOpen:function(d){var k=d.q('[data-dl-ok]');if(k)k.addEventListener('change',function(){d.q('[data-mb="1"]').disabled=!k.checked;});}});
}
function dropNew(ref){var a=NEW.filter(function(x){return x.ref===ref;})[0];NEW=NEW.filter(function(x){return x.ref!==ref;});Object.keys(E).forEach(function(k){if(E[k].kind==='pin'&&E[k].v===ref)delete E[k];});if(a&&a.from&&!NEW.some(function(x){return x.from&&x.from.token===a.from.token;}))dropToken(a.from.token);}
var UPQ=Promise.resolve(); // a12-81 review: every file of every batch is uploaded + parsed in turn (the router has one upload place)
/* a12-113 (owner 02.12 21:30 «переключать сервера, выбрав сервер в канале»): the channel moves to the chosen WireGuard server at once
(the module's own server change: handshake proof, rollback to the old server when the new one is silent); unsaved drafts stay drafts */
function goNowDlg(id,tun){
var s=srv(id);if(!s||(s.proto!=='wg'&&s.proto!=='ovpn')||!s.tun.length)return;var tid=tun&&s.tun.indexOf(tun)>=0?tun:s.tun[0];  // a13-126: «Переключить» of a lane tile names the lane's tunnel
dlg({title:t('Перейти на сервер сейчас','Switch to the server now'),
body:'<p>'+esc(dispName(s))+' · <span class="mono">'+esc(s.id)+'</span>'+(s.host?' · '+esc(s.host):'')+'</p><p class="small">'+(s.proto==='ovpn'?t('OpenVPN подключится к этому серверу в ближайшие секунды (с учётом паузы входа аккаунта), канал перейдёт на OpenVPN и будет держаться на нём; WireGuard станет резервом.','OpenVPN connects to this server within seconds (within the account login gap); the channel moves to OpenVPN and holds it; WireGuard becomes the reserve.'):t('Туннель WireGuard переключится на этот сервер сразу, канал перейдёт на WireGuard и будет держаться на нём; OpenVPN станет резервом. Если сервер не ответит, модуль вернёт прежний сервер.','The WireGuard tunnel switches to this server now; the channel moves to WireGuard and holds it; OpenVPN becomes the reserve. If the server does not answer, the module returns to the previous one.'))+t(' Связь может прерваться на несколько секунд.',' The connection may drop for a few seconds.')+'</p>',
buttons:[{t:t('Отмена','Cancel'),cls:'ghost'},{t:t('Перейти','Switch'),cls:'pri',fn:function(dd){
dd.say(t('Переключаю… (до 30 с)','Switching… (up to 30 s)'));dd.all('.acts .btn').forEach(function(b){b.disabled=true;});
call(['action','tunnel','server'],'server_now',tid,s.id).then(function(r){
var code=r&&r.code?String(r.code):'';
dd.say((r&&r.done?t('Готово: канал на этом сервере. ','Done: the channel is on this server. '):t('Не переключено. ','Not switched. '))+(code?codeLn(code):''));
dd.all('.acts .btn').forEach(function(b){b.disabled=false;});read();
},function(){dd.say(t('Нет ответа роутера: результат неизвестен. Состояние прочитано заново.','No answer from the router: the result is unknown. The state was read again.'));dd.all('.acts .btn').forEach(function(b){b.disabled=false;});read();});
return false;}}]});
}
function dropToken(tk){try{call(['action','token'],'parse_drop',tk).then(function(){},function(){});}catch(e){}}
function undoAll(){var k={};NEW.forEach(function(a){if(a.from)k[a.from.token]=1;});Object.keys(k).forEach(dropToken);drop();msg='';ORD={wg:null,ovpn:null};after();}
function moveTo(id,target,afterIt){var s=srv(id),a=val('order',s.proto).slice(),i=a.indexOf(id);if(i<0||a.indexOf(target)<0)return;a.splice(i,1);i=a.indexOf(target);a.splice(afterIt?i+1:i,0,id);stage(function(){set('order',s.proto,a);});if(S)arrange(s.proto);paint();}
function move(id,dir){
var s=srv(id);if(!s||rmLeaving(s)||S.order[s.proto].mode!=='list')return;
var L=shown(s.proto).filter(function(x){return x.enabled&&!x.fresh;}),i=L.indexOf(s),o=L[i+dir];if(i<0||!o)return;
if(S.order[s.proto].pin===o.id)return toast(t('Выше стоит закреплённый первым сервер: снимите «1-й» с него.','The server above is pinned first: take its «1st» off.'));
moveTo(id,o.id,dir>0);
}
function badDown(p){var a=val('order',p).slice(),x=a.map(srv).filter(Boolean),k=function(s){var q=cls(s);return q<2?0:q;},n=x.map(function(s,i){return [s,i];}).sort(function(u,v){return k(u[0])-k(v[0])||u[1]-v[1];}).map(function(u){return u[0].id;}).filter(function(i){return a.indexOf(i)>=0;});if(eq(a,n))return toast(t('Проблемные уже внизу.','The problem servers are already at the bottom.'));stage(function(){set('order',p,n);});arrange(p);paint();}
function laneMove(id,dir,to){var a=val('lorder','*').slice(),i=a.indexOf(id),j=to!=null?a.indexOf(to):i+dir;if(i<0||j<0||j>=a.length||i===j)return;a.splice(i,1);a.splice(j,0,id);stage(function(){set('lorder','*',a);});}
/* ---------- add / edit a server ---------- */
var RX={ip:/^(25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)(\.(25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)){3}$/,host:/^(?=.{4,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{0,61}[a-z0-9]$/i,key:/^[A-Za-z0-9+/]{42}[AEIMQUYcgkosw048]=$/};
// v: the form as plain values -> {field: code/why}; s: the server being edited (null = new)
function check(p,v,s){
var bad={},port=/^\d{1,5}$/.test(v.port)?+v.port:0,lockd=s&&s.real&&carrying(s);
if((v.name||'').length>(num(B.limits.name)||64)||/[\x00-\x1f<>]/.test(v.name||''))bad.name='name';
if(!lockd){
if(!RX.ip.test(v.host)&&!RX.host.test(v.host))bad.host='host';
if(port<1||port>65535)bad.port='port';
if(!bad.host&&!bad.port&&p==='ovpn'&&S.servers.some(function(x){return x!==s&&!x.gone&&x.proto===p&&(x.host===v.host||x.host_name===v.host)&&x.port===port&&x.transport===v.transport;}))bad.host='dup';
if(p==='wg'){if((!s||v.pub)&&!RX.key.test(v.pub||''))bad.pub='key';if(v.psk&&!RX.key.test(v.psk))bad.psk='psk';}
}
if(!s){if(p==='wg'&&v.account==='new'){if(!RX.key.test(v.prv||''))bad.prv='key';if(!v.addr||!String(v.addr).split(/[\s,]+/).filter(Boolean).every(function(a){return /^[0-9a-f.:]+(\/\d{1,3})?$/i.test(a);}))bad.addr='address';if(v.mtu&&!(/^\d{3,4}$/.test(v.mtu)&&+v.mtu>=576&&+v.mtu<=1500))bad.mtu='form';}
else if(p==='wg'&&!B.accounts.some(function(a){return a.id===v.account;}))bad.account='account';
if(p==='ovpn'&&!B.profiles.some(function(a){return a.id===v.profile;}))bad.profile='profile';
var all=S.servers.filter(function(x){return !x.gone;}),lim=num(B.limits.servers_total),per=num(B.limits['servers_per_'+p]);
if(lim!==null&&all.length>=lim)bad.form='limit';
if(per!==null&&v.lines.some(function(tn){return all.filter(function(x){return x.tun.indexOf(tn)>=0;}).length>=per;}))bad.form='limit';}
return bad;
}
function addCommit(p,v){
if(Object.keys(check(p,v,null)).length||locked())return false;
var a={ref:'new'+(++SEQ),proto:p,name:v.name||'',host:v.host,port:+v.port,country:v.country||null,lines:v.lines.slice()};
if(p==='wg'){a.pub=v.pub;if(v.psk)a.psk=v.psk;a.account=v.account==='new'?{private_key:v.prv,address:String(v.addr).split(/[\s,]+/).filter(Boolean)}:v.account;if(v.account==='new'&&v.mtu)a.account.mtu=+v.mtu;}
else{a.transport=v.transport==='tcp'?'tcp':'udp';a.profile=v.profile;if(v.x509)a.x509=v.x509;}
stage(function(){NEW.push(a);if(v.pin)set('pin',p,a.ref);});return true;
}
function editCommit(s,v){
if(Object.keys(check(s.proto,v,s)).length||locked())return false;
stage(function(){
if(s.fresh){var a=NEW.filter(function(x){return x.ref===s.id;})[0];a.name=v.name;a.country=v.country||null;a.lines=v.lines.slice();if(!a.from){a.host=v.host;a.port=+v.port;if(s.proto==='ovpn'){a.transport=v.transport;if(v.x509)a.x509=v.x509;}if(v.pub)a.pub=v.pub;if(v.psk)a.psk=v.psk;}}
else{
set('f',s.id+'|name',v.name||null);set('f',s.id+'|country',v.country||null);
if(!carrying(s)){set('f',s.id+'|host',v.host);set('f',s.id+'|port',+v.port);if(s.proto==='ovpn')set('f',s.id+'|transport',v.transport);if(v.pub)set('f',s.id+'|pub',v.pub);if(v.pskoff)set('f',s.id+'|psk','');else if(v.psk)set('f',s.id+'|psk',v.psk);if(v.x509)set('f',s.id+'|x509',v.x509);}
memberSet(s,v.lines);
}
if(v.pin)set('pin',s.proto,s.id);else if(S.order[s.proto].pin===s.id)set('pin',s.proto,null);
});return true;
}
function memberSet(s,L){S.lines.forEach(function(l){var m=mem(l,s.proto);if(m)set('mem',m.tunnel+'|'+s.id,L.indexOf(m.tunnel)>=0);});}
function ctyStat(P){var m={};S.servers.forEach(function(s){if(P.indexOf(s.proto)<0||s.gone||!known(s.country))return;var x=m[s.country]=m[s.country]||{n:0,a:0};x.n++;if(s.enabled&&cls(s)===0)x.a++;});return m;}
function ctyOpts(sel,skip,empty){var m=ctyStat(PS),all=Object.keys(CN).filter(function(x){return !skip||skip.indexOf(x)<0;}),o=function(x){return '<option value="'+esc(x)+'"'+(sel===x?' selected':'')+'>'+esc(cn(x))+'</option>';};
return '<option value="'+esc(sel&&!known(sel)?sel:'')+'"'+(known(sel)?'':' selected')+'>'+(empty||esc(cn(sel&&!known(sel)?sel:'')))+'</option><optgroup label="'+t('Есть серверы','With servers')+'">'+ctySort(all.filter(function(x){return m[x];})).map(o).join('')+'</optgroup><optgroup label="'+t('Остальные','Others')+'">'+ctySort(all.filter(function(x){return !m[x];})).map(o).join('')+'</optgroup>';}
function frm(d){var v={lines:[]};d.all('[data-f]').forEach(function(n){var k=n.getAttribute('data-f');if(k==='line'){if(n.checked)v.lines.push(n.value);}else if(n.type==='checkbox')v[k]=n.checked;else if(n.type==='radio'){if(n.checked)v[k]=n.value;}else v[k]=n.value.trim();});return v;}
function serverDlg(p,id,lane){
var s=id?srv(id):null;if(id&&!s||rmLeaving(s)||locked())return null;p=s?s.proto:p;
var car=s&&!s.fresh&&carrying(s),file=s&&s.fresh&&s.origin==='file',ro=car||file?' disabled':'',e=s||{},pin=s&&S.order[p].pin===s.id,FN={};
function row(k,lab,inp,h){FN[k]=h;return '<div class="f"><label for="sv-'+k+'">'+lab+'</label>'+inp+'<span class="h" data-h="'+k+'">'+h+'</span></div>';}
function inp(k,type,v,x){return '<input type="'+type+'" id="sv-'+k+'" data-f="'+k+'" value="'+esc(v)+'" autocomplete="off" spellcheck="false" '+(x||'')+'>';}
var isNew=!s,L=S.lines.map(function(l){var m=mem(l,p);if(!m)return '';return '<label class="row"><input type="checkbox" data-f="line" value="'+esc(m.tunnel)+'"'+((s?s.tun.indexOf(m.tunnel)>=0:lane?l.id===lane:l.role==='pair')?' checked':'')+'> '+esc(lshort(l))+'</label>';}).join('');
var body=(isNew?'<div class="seg mb8" role="group" aria-label="'+t('Протокол','Protocol')+'">'+PS.map(function(x){return '<button type="button" data-dp="'+x+'" aria-pressed="'+(p===x)+'">'+PN[x]+'</button>';}).join('')+'</div>':'')+
(car?'<p class="note small">'+t('Сервер сейчас несёт трафик или держит резерв: адрес и ключи меняются только у свободного сервера. Добавьте новый и удалите этот.','The server carries traffic or the reserve: the address and the keys change only on a free server. Add a new one and remove this one.')+'</p>':'')+(file?'<p class="note small">'+t('Адрес и ключи взяты из файла на роутере.','The address and the keys come from the file on the router.')+'</p>':'')+
row('name',t('Название','Name'),inp('name','text',s?s.rawname:'','maxlength="'+(num(B.limits.name)||64)+'"'),t('Видно только на этой странице и в журнале.','Seen only on this page and in the log.'))+
row('host',t('Адрес сервера','Server address'),inp('host','text',e.host_name||e.host||'',ro),t('IPv4-адрес или имя хоста (переводится в IPv4 при сохранении, VPN-OWN-185).','An IPv4 or a host name (resolved to IPv4 on saving, VPN-OWN-185).'))+
row('port',t('Порт','Port'),inp('port','text',s?e.port:p==='wg'?51820:1194,'inputmode="numeric" '+ro),p==='wg'?t('Обычно 51820.','Usually 51820.'):t('Обычно 1194 (UDP) или 443 (TCP).','Usually 1194 (UDP) or 443 (TCP).'))+
(p==='wg'?row('pub',t('Открытый ключ сервера','Public key of the server'),inp('pub','text','',ro+(s?' placeholder="'+t('сохранён; введите, чтобы заменить','saved; type to replace')+'"':'')),t('44 знака base64 из [Peer] → PublicKey.','44 base64 characters from [Peer] → PublicKey.'))+
row('psk',t('Предварительный ключ','Preshared key'),inp('psk','password','',ro+' placeholder="'+(s&&s.real&&s.real.psk?t('сохранён; введите, чтобы заменить','saved; type to replace'):t('необязательно','optional'))+'"'),t('PresharedKey, если провайдер его выдал. После сохранения не показывается.','PresharedKey, if the provider gave one. It is not shown after saving.'))+(s&&s.real&&s.real.psk&&!car?'<label class="ck"><input type="checkbox" data-f="pskoff"> '+t('Убрать сохранённый предварительный ключ','Remove the saved preshared key')+'</label>':''):
row('transport',t('Протокол','Protocol'),'<select id="sv-transport" data-f="transport"'+ro+'>'+['udp','tcp'].map(function(x){return '<option'+(e.transport===x?' selected':'')+'>'+x+'</option>';}).join('')+'</select>',t('Как в строке «remote» файла .ovpn.','As in the «remote» line of the .ovpn file.'))+row('x509',t('Имя сертификата сервера','Server certificate name'),inp('x509','text','',ro+' placeholder="'+t('обычно не нужно','usually not needed')+'"'),'verify-x509-name'))+
row('country',t('Страна','Country'),'<select id="sv-country" data-f="country">'+ctyOpts(e.country||'')+'</select>',t('Линия с ограничением стран берёт только серверы своих стран (VPN-OWN-011).','A line limited to countries takes only servers of its countries (VPN-OWN-011).'))+
(isNew&&p==='wg'?row('account',t('Аккаунт (ключ клиента)','Account (client key)'),'<select id="sv-account" data-f="account">'+B.accounts.map(function(a){return '<option value="'+esc(a.id)+'">'+esc(a.id)+(a.provider?' '+esc(a.provider):'')+t(' — ключ сохранён',' — key saved')+'</option>';}).join('')+'<option value="new">'+t('Новый аккаунт (закрытый ключ ниже)','New account (private key below)')+'</option></select>',t('Новый сервер получает ключ выбранного аккаунта.','The new server gets the key of the chosen account.'))+
'<div data-newacc'+(B.accounts.length?' hidden':'')+'>'+row('prv',t('Закрытый ключ','Private key'),inp('prv','password',''),t('Хранится только на роутере, обратно на страницу не отдаётся никогда. Проще загрузить .conf.','Kept on the router only, never given back to the page. Loading a .conf is easier.'))+row('addr',t('Адрес туннеля','Tunnel address'),inp('addr','text','','placeholder="10.64.12.7/32"'),'Address')+row('mtu','MTU',inp('mtu','text','','placeholder="1420"'),t('необязательно','optional'))+'</div>':'')+
(isNew&&p==='ovpn'?row('profile',t('Профиль (сертификаты, вход)','Profile (certificates, login)'),'<select id="sv-profile" data-f="profile">'+B.profiles.map(function(a){return '<option value="'+esc(a.id)+'">'+esc(a.id)+(a.login?t(' — вход сохранён',' — login saved'):'')+'</option>';}).join('')+'</select>',t('Темп входов — не больше 6 за 10 мин (VPN-OWN-174). ','At most 6 logins in 10 min (VPN-OWN-174). ')+w2(NA,'profile')):'')+
'<div class="f wide"><span class="lb">'+t('Линии','Lines')+'</span><div class="row">'+(L||'—')+'</div><span class="h" data-h="form">'+t('Без линии сервер хранится, но в перебор не входит.','Without a line the server is stored but not walked.')+'</span></div><label class="ck"><input type="checkbox" data-f="pin"'+(pin?' checked':'')+'> '+t('Закрепить первым','Pin first')+'</label><p class="note small">'+t('Изменение кладётся в черновик. Туннели не трогаются, пока вы не нажмёте «Сохранить».','The change goes into the draft. The tunnels are not touched until you press «Save».')+'</p>';
return dlg({title:s?t('Изменить сервер ','Change the server ')+dispName(s):t('Добавить сервер','Add a server'),body:body,wide:true,guard:true,focus:'#sv-name',buttons:[{t:t('Отмена','Cancel'),cls:'ghost'},{t:t('В черновик','Into the draft'),cls:'pri',fn:function(d){
var v=frm(d),x=file?{}:check(p,v,s);show(d,x,true);if(Object.keys(x).length){d.say('<span class="badt">'+t('Не добавлено: исправьте поля, отмеченные красным.','Not added: correct the fields marked red.')+'</span>');return false;}
if(file){if(locked())return false;stage(function(){var a=NEW.filter(function(y){return y.ref===s.id;})[0];a.name=v.name;a.country=v.country||null;a.lines=v.lines.slice();if(v.pin)set('pin',p,s.id);else if(val('pin',p)===s.id)set('pin',p,null);});return true;}
return s?editCommit(s,v):addCommit(p,v);}}],
onOpen:function(d){d.all('[data-dp]').forEach(function(b){b.addEventListener('click',function(){if(b.getAttribute('data-dp')===p)return;d.close();serverDlg(b.getAttribute('data-dp'),null,lane);});});
d.bg.addEventListener('input',function(){show(d,file?{}:check(p,frm(d),s),false);});d.bg.addEventListener('change',function(){var n=d.q('[data-newacc]'),a=d.q('#sv-account');if(n&&a)n.hidden=a.value!=='new';});}});
function show(d,bad,all){d.all('[data-h]').forEach(function(n){var k=n.getAttribute('data-h'),f=d.q('#sv-'+k);var on=has(bad,k)&&(all||f&&f.value!=='');n.innerHTML=on?'<span class="badt">'+why(bad[k])+(bad[k]==='key'||bad[k]==='psk'?' (VPN-OWN-182)':bad[k]==='dup'?' (VPN-OWN-181)':bad[k]==='limit'?' (VPN-OWN-017)':'')+'</span>':FN[k]!=null?FN[k]:t('Без линии сервер хранится, но в перебор не входит.','Without a line the server is stored but not walked.');if(f)f.setAttribute('aria-invalid',on?'true':'false');});}
}
/* ---------- files ---------- */
function parseItems(r,tk){return arr(r.items).map(obj).filter(function(x){return num(x.n)!==null;}).map(function(x){var p=x.type==='ovpn'?'ovpn':'wg',ok=(x.result==='new'||x.result==='account')&&!!tk;return {n:x.n,token:tk,file:str(x.file),proto:p,ok:ok,pick:ok,result:str(x.result),code:str(x.code),why:str(x.why),dup:str(x.dup),name:str(x.name),host:str(x.host)||str(x.host_name),port:num(x.port),transport:str(x.transport),country:str(x.country)||null,account:str(x.account)||str(x.profile),accNew:x.account_new===true,
group:p==='ovpn'&&x.account_new===true&&tk?tk+':'+(str(x.group)||'p1'):'',login:str(x.login)==='file'?'file':'need',provider:str(x.provider)||'other',plan:str(x.plan),warn:str(x.warn)};});}  // a12-111: a new OpenVPN account
function upPut(f){ // a big file or a .zip: LuCI cgi-upload into the one place the contract names
var env=typeof L!=='undefined'&&L.env?L.env:{},fd=new FormData();fd.append('sessionid',env.sessionid||'');fd.append('filename','/tmp/homensai-ov-upload');fd.append('filemode','0600');fd.append('filedata',f);
return fetch((env.cgi_base||'/cgi-bin')+'/cgi-upload',{method:'POST',body:fd,credentials:'same-origin'}).then(function(r){if(!r.ok)throw new Error('upload');return r.json().catch(function(){return {};});}).then(function(r){if(r&&r.failure)throw new Error('upload');});
}
function parseFile(f){
var lim=num(B.limits.text_bytes)||48000,max=num(B.limits.upload_bytes)||2097152,zip=/\.zip$/i.test(f.name);
if(!/\.(conf|ovpn|zip)$/i.test(f.name))return Promise.resolve({done:false,code:'VPN-OWN-183',why:'type'});
if(f.size>max)return Promise.resolve({done:false,code:'VPN-OWN-183',why:'size'});
if(zip||f.size>lim)return upPut(f).then(function(){return call(['action','name'],'parse',f.name);});
return f.text().then(function(x){return call(['action','name','text'],'parse',f.name,x);});
}
// a12-111: lg {group: {user, pass, prov}} = the login form of each new OpenVPN account of the upload (its hosts join no existing line)
function addParsed(items,tunnels,lg){stage(function(){items.forEach(function(x){var g=x.group?obj(obj(lg)[x.group]):null,a={ref:'new'+(++SEQ),proto:x.proto,name:x.name,host:x.host,port:x.port,transport:x.transport,country:x.country,lines:g?[]:tunnels.filter(function(k){var m=bm(k);return m&&m.proto===x.proto;}),from:{token:x.token,n:x.n,name:x.name,country:x.country}};
if(g&&x.login==='need')a.login={user:String(g.user||''),password:String(g.pass||'')};if(g&&g.prov&&g.prov!=='auto'){a.provider=String(g.prov).split(':')[0];a.plan=String(g.prov).split(':')[1]||'';}NEW.push(a);});});}
function lgReady(items,lg){return items.every(function(x){var g=obj(obj(lg)[x.group]);return !x.group||x.login!=='need'||!!(g.user&&g.pass);});}
var PROVOPT=[['auto'],['nordvpn'],['proton:free'],['proton:plus'],['proton'],['mullvad'],['other']];
function provSel(attr,cur){return '<select '+attr+'>'+PROVOPT.map(function(o){return '<option value="'+o[0]+'"'+(o[0]===cur?' selected':'')+'>'+esc(provVal(o[0]))+'</option>';}).join('')+'</select>';}
function provDlg(id){
if(locked())return null;var pr=bp(id);if(!pr)return null;
var body='<p class="small">'+t('Профиль OpenVPN ','OpenVPN profile ')+'<b>'+esc(id)+'</b>: '+provTx(pr.provider)+'</p><div class="f wide"><label class="lb" for="sv-prov">'+t('Поставщик и тариф','Provider and plan')+'</label>'+provSel('id="sv-prov" data-pv',val('prov',id))+'</div>'+
'<p class="note small">'+t('От поставщика зависят предел одновременных сеансов аккаунта (Proton Free — 1: второй сеанс модуль не откроет, VPN-OWN-583) и показанный темп входов. Числа темпа для поставщиков — предложение, ждёт решения владельца: пока действует темп из настроек модуля. «Определять автоматически» — по сертификату, именам серверов и имени файла.','The provider sets the limit of simultaneous sessions of the account (Proton Free - 1: the module never opens a second one, VPN-OWN-583) and the login pace shown. The pace numbers of the providers are a proposal awaiting the owner\'s decision: until then the pace of the module settings applies. «Detect automatically» - by the certificate, the server names and the file name.')+'</p>';
return dlg({title:t('Поставщик аккаунта OpenVPN','Provider of the OpenVPN account'),body:body,buttons:[{t:t('Отмена','Cancel'),cls:'ghost'},{t:t('В черновик','To the draft'),cls:'pri',fn:function(x){var v=x.q('[data-pv]').value;stage(function(){set('prov',id,v);});return true;}}]});
}
function uploadDlg(p){
if(locked())return null;
var items=[],refs={},busy=0,done=false,fails=[],d,LG={},lgSig=null;
var body='<div class="drop"><b>'+t('Перетащите файлы сюда','Drop files here')+'</b><span class="small mute">WireGuard <span class="mono">.conf</span> · OpenVPN <span class="mono">.ovpn</span> · <span class="mono">.zip</span> ('+t('до ','up to ')+(num(B.limits.zip_files)||100)+t(' файлов, до ',' files, up to ')+Math.round((num(B.limits.upload_bytes)||2097152)/1048576)+t(' МБ',' MB')+')</span><div class="mt10"><label class="btn sm" tabindex="0">'+t('Выбрать файлы','Choose files')+'<input type="file" multiple accept=".conf,.ovpn,.zip" class="sr"></label></div></div><div data-up role="status"></div>'+
'<div class="f wide"><span class="lb">'+t('Добавить в линии','Add to lines')+'</span><div class="row">'+S.lines.map(function(l){return l.members.map(function(m){return '<label class="row"><input type="checkbox" data-ul value="'+esc(m.tunnel)+'"'+(l.role==='pair'?' checked':'')+'> '+esc(lshort(l))+' · '+PN[m.proto]+'</label>';}).join('');}).join('')+'</div></div><p class="note small">'+t('Файлы разбираются на роутере; ключи и пароли на страницу не возвращаются. Разбор хранится на роутере 15 минут: нажмите «Сохранить» за это время.','The files are parsed on the router; keys and passwords never come back to the page. The parsed files are kept for 15 minutes: press «Save» in that time.')+'</p><p class="note small" data-ovpn-hint>'+t('Файл .ovpn того же поставщика и аккаунта, что уже есть, добавляет серверы к нему. Файл нового поставщика (Proton и др.) или с другим логином создаёт НОВЫЙ аккаунт OpenVPN: ниже появится форма логина и пароля OpenVPN (они хранятся только на роутере и на страницу не возвращаются). Это служебные логин и пароль для ручной настройки, а не e-mail и пароль аккаунта: NordVPN — файлы .ovpn на nordvpn.com/ovpn, логин и пароль в личном кабинете, раздел «Ручная настройка»; Proton — в кабинете Proton, раздел OpenVPN / IKEv2 (к логину можно дописать суффикс, например +b:0).','An .ovpn file of the provider and account the module already has adds servers to it. A file of a new provider (Proton and others) or with another login creates a NEW OpenVPN account: a form for its OpenVPN login and password appears below (they are kept on the router only and never come back to the page). These are the service login and password for the manual setup, not the e-mail and password of the account: NordVPN - the .ovpn files are on nordvpn.com/ovpn, the login and password in the account under «Manual setup»; Proton - in the Proton account under OpenVPN / IKEv2 (a suffix like +b:0 may be added to the login).')+'</p><div data-lgbox></div>';
function picked(){return items.filter(function(x){return x.ok&&x.pick;});}
function draw(){
if(!d)return;
d.q('[data-up]').innerHTML=(busy?'<p class="small">'+t('Разбирается…','Parsing…')+'</p>':'')+fails.map(function(x){return '<p class="small badt">'+esc(x.f)+' — '+(x.lost?t('нет ответа роутера: загрузите файл ещё раз','no answer from the router: load the file again'):codeLn(x.code||'VPN-OWN-183',why(x.why)||null))+'</p>';}).join('')+(items.length?'<table class="ptbl"><thead><tr><th></th><th>'+t('Файл','File')+'</th><th class="hm">'+t('Тип','Type')+'</th><th>'+t('Найдено','Found')+'</th><th>'+t('Итог','Result')+'</th></tr></thead><tbody>'+items.map(function(x,i){return '<tr><td><input type="checkbox" data-ui="'+i+'"'+(x.ok&&x.pick?' checked':'')+(x.ok?'':' disabled')+' aria-label="'+esc(x.file)+'"></td><td class="mono">'+esc(x.file)+'</td><td class="hm">'+PN[x.proto]+'</td><td>'+(x.host?esc(x.name||'')+' <span class="mono">'+esc(x.host)+':'+esc(x.port)+'</span> · '+esc(cn(x.country)):'—')+'</td><td>'+(x.ok?chip(t('новый','new'),'ok')+' '+(x.group?t('новый аккаунт OpenVPN: ','a new OpenVPN account: ')+esc(provName(x.provider,x.plan))+(x.login==='file'?t(' (вход из файла)',' (login from the file)'):'')+(x.warn?' '+codeLn(x.warn):''):x.account?(x.accNew?t('новый аккаунт из файла','a new account from the file'):t('аккаунт ','account ')+esc(x.account)):''):codeLn(x.code||(x.result==='dup'?'VPN-OWN-181':'VPN-OWN-183'),x.result==='dup'?t('дубль ','duplicate of ')+esc(x.dup):why(x.why)||null))+'</td></tr>';}).join('')+'</tbody></table>':'');
lgDraw();
var b=d.q('[data-mb="1"]'),n=picked().length;b.disabled=!n||busy>0||!lgReady(picked(),LG);b.textContent=n?t('Добавить в черновик: ','Add to the draft: ')+n:t('Добавить в черновик','Add to the draft');
}
function lgDraw(){ // a12-111: one login form per new OpenVPN account of the picked rows; redrawn only when the accounts change (typed values stay)
var G={},L=[];picked().forEach(function(x){if(x.group&&!has(G,x.group)){G[x.group]=x;L.push(x);}});
var sig=L.map(function(x){return x.group+'|'+x.login;}).join(',');if(sig===lgSig)return;lgSig=sig;
var box=d.q('[data-lgbox]');if(!box)return;
box.innerHTML=L.map(function(x,i){var g=LG[x.group]=LG[x.group]||{user:'',pass:'',prov:'auto'};return '<fieldset class="f wide" data-lg="'+esc(x.group)+'"><legend>'+t('Новый аккаунт OpenVPN: ','New OpenVPN account: ')+esc(provName(x.provider,x.plan))+' — '+esc(x.file)+'</legend>'+
(x.login==='need'?'<label class="row">'+t('Логин OpenVPN','OpenVPN login')+' <input type="text" data-lgu autocomplete="off" autocapitalize="off" spellcheck="false" aria-label="'+t('Логин OpenVPN','OpenVPN login')+' '+(i+1)+'"></label>'+
'<label class="row">'+t('Пароль OpenVPN','OpenVPN password')+' <input type="password" data-lgp autocomplete="new-password" aria-label="'+t('Пароль OpenVPN','OpenVPN password')+' '+(i+1)+'"></label>':'<p class="small">'+t('Логин и пароль — из самого файла.','The login and the password come from the file itself.')+'</p>')+
'<label class="row">'+t('Поставщик','Provider')+' '+provSel('data-lgv',g.prov)+'</label><p class="small mute">'+t('Определён: ','Detected: ')+esc(provName(x.provider,x.plan))+'. '+t('Хранится только на роутере; на страницу не возвращается.','Kept on the router only; never comes back to the page.')+'</p></fieldset>';}).join('');
L.forEach(function(x){var f=box.querySelector('[data-lg="'+x.group+'"]'),g=LG[x.group],u=f.querySelector('[data-lgu]'),p=f.querySelector('[data-lgp]');if(u)u.value=g.user;if(p)p.value=g.pass;});
}
function take(files){ // one after another: the upload place is one file - also across batches (a12-81 review: one queue UPQ)
var L=[].slice.call(files);if(!L.length)return;busy++;draw();
UPQ=L.reduce(function(pr,f){return pr.then(function(){return parseFile(f).then(function(r){r=obj(r);var tk=typeof r.token==='string'?r.token:null;
if(r.done===true&&tk){if(done){dropToken(tk);return;}refs[tk]=1;items=items.concat(parseItems(r,tk));}else fails.push({f:f.name,code:str(r.code),why:str(r.why)});draw();},function(){fails.push({f:f.name,lost:true});draw();});});},UPQ).then(null,function(){});UPQ.then(function(){busy--;draw();});
}
d=dlg({title:t('Загрузить файлы конфигурации','Load configuration files'),body:body,wide:true,guard:true,focus:'.drop label',buttons:[{t:t('Отмена','Cancel'),cls:'ghost'},{t:t('Добавить в черновик','Add to the draft'),cls:'pri',dis:true,fn:function(x){
if(busy||locked()||!lgReady(picked(),LG))return false;var a=picked();addParsed(a,x.all('[data-ul]:checked').map(function(n){return n.value;}),LG);a.forEach(function(y){delete refs[y.token];});LG={};return true;}}],
onClose:function(){done=true;LG={};Object.keys(refs).forEach(dropToken);},
onOpen:function(x){var z=x.q('.drop'),i=x.q('input[type=file]');z.addEventListener('dragover',function(e){e.preventDefault();z.classList.add('over');});z.addEventListener('dragleave',function(){z.classList.remove('over');});z.addEventListener('drop',function(e){e.preventDefault();z.classList.remove('over');take(e.dataTransfer.files);});
i.addEventListener('change',function(){take(i.files);i.value='';});x.q('.drop label').addEventListener('keydown',function(e){if(e.key==='Enter'||e.key===' '){e.preventDefault();i.click();}});
x.bg.addEventListener('change',function(e){var k=e.target.getAttribute&&e.target.getAttribute('data-ui');if(k!=null){items[+k].pick=e.target.checked;draw();var n=x.q('[data-ui="'+k+'"]');if(n)n.focus();}});
x.bg.addEventListener('input',lgIn);x.bg.addEventListener('change',lgIn);}});  // a12-111: the login form keeps what is typed in LG
function lgIn(e){var f=e.target.closest&&e.target.closest('[data-lg]');if(!f)return;var g=LG[f.getAttribute('data-lg')];if(!g)return;
if(e.target.hasAttribute('data-lgu'))g.user=e.target.value;else if(e.target.hasAttribute('data-lgp'))g.pass=e.target.value;else if(e.target.hasAttribute('data-lgv'))g.prov=e.target.value;else return;
var b=d.q('[data-mb="1"]');if(b)b.disabled=!picked().length||busy>0||!lgReady(picked(),LG);}
return d;
}
/* ---------- the one server picker: the order is fixed at opening / by a button, never while ticking ---------- */
// o: {list(), pick{}, ctry(s), inc(s)} -> ids in the default order: working (ticked first) -> not checked -> problem -> off
function pickOrder(o,sort){
var nm=function(a,b){return a.name.localeCompare(b.name);};
return o.list().slice().sort(sort==='ping'?byPing:sort==='name'?nm:sort==='country'?function(a,b){return (known(o.ctry(a))?0:1)-(known(o.ctry(b))?0:1)||cn(o.ctry(a)).localeCompare(cn(o.ctry(b)),ru?'ru':'en')||byPing(a,b);}:function(a,b){return cls(a)-cls(b)||(o.pick[a.id]?0:1)-(o.pick[b.id]?0:1)||byPing(a,b);}).map(function(s){return s.id;});
}
function srvPick(box,o){
var sort='def',f='all',I=pickOrder(o,sort);
function vis(){return I.map(srv).filter(function(s){var k=s&&o.ctry(s);return s&&(f==='all'||(f==='none'?!known(k):k===f));});}
function draw(){
var m={};o.list().forEach(function(s){m[known(o.ctry(s))?o.ctry(s):'none']=1;});if(f!=='all'&&!m[f])f='all';
var V=vis(),n=V.filter(function(s){return o.pick[s.id];}).length,hb=function(k,x){return '<button type="button" data-so="'+k+'" aria-pressed="'+(sort===k)+'">'+x+'</button>';};
box.innerHTML='<div class="tbar"><select data-cf aria-label="'+t('Страна','Country')+'">'+[['all',t('Все страны','All countries')]].concat(ctySort(Object.keys(m).filter(function(x){return x!=='none';})).map(function(x){return [x,cn(x)];}),m.none?[['none',t('Страна не определена','Country unknown')]]:[]).map(function(x){return '<option value="'+esc(x[0])+'"'+(f===x[0]?' selected':'')+'>'+esc(x[1])+'</option>';}).join('')+'</select><label class="row small"><input type="checkbox" data-all'+(V.length&&n===V.length?' checked':'')+'> '+t('выбрать все','select all')+' ('+V.length+')</label><button type="button" class="btn sm" data-re>'+t('Пересортировать','Sort again')+'</button></div><div class="filters" role="group" aria-label="'+t('Сортировка','Sorting')+'">'+hb('def',t('По умолчанию','Default'))+hb('ping',t('Пинг','Ping'))+hb('name',t('Имя','Name'))+hb('country',t('Страна','Country'))+'</div>'+
'<p class="tiny mute">'+t('По умолчанию: работающие (отмеченные первыми) → не проверенные → проблемные → выключенные, внутри по пингу. Порядок показа не меняет порядок перебора.','Default: working (ticked first) → not checked → problem → off, by ping inside. The display order does not change the walk order.')+'</p><div class="splist">'+V.map(function(s){var st=stateOf(s),ok=o.inc(s),k=!!o.pick[s.id];
return '<label class="sprow'+(isBad(s)?' prob':'')+'" data-sid="'+esc(s.id)+'"><input type="checkbox" value="'+esc(s.id)+'"'+(k?' checked':'')+'><i class="lamp '+st.lamp+'"></i><span class="spn"><b>'+esc(dispName(s))+'</b> <span class="mono small mute">'+esc(s.host)+'</span><span class="sps">'+esc(st.tx)+(k&&cls(s)>1?' '+chip(s.enabled?t('отмечен, но сейчас не используется','ticked, but not used now'):t('отмечен, но выключен','ticked, but off'),'warn cw'):'')+(ok?'':' '+chip(known(o.ctry(s))?t('вне стран линии (VPN-OWN-011)','outside the countries (VPN-OWN-011)'):t('страна не определена (VPN-OWN-039)','country unknown (VPN-OWN-039)'),'warn cw'))+'</span></span><span class="spc">'+esc(cn(o.ctry(s)))+'</span><span class="spp">'+pingTx(s)+'</span></label>';}).join('')+'</div>';
var A=box.querySelector('[data-all]');if(A)A.indeterminate=n>0&&n<V.length;
}
box.addEventListener('change',function(e){var x=e.target;
if(x.hasAttribute('data-cf')){f=x.value;draw();box.querySelector('[data-cf]').focus();return;}
var all=x.hasAttribute('data-all'),sc=box.querySelector('.splist').scrollTop,id=x.value;
if(all)vis().forEach(function(s){if(x.checked)o.pick[s.id]=1;else delete o.pick[s.id];});else if(x.checked)o.pick[id]=1;else delete o.pick[id];
draw();box.querySelector('.splist').scrollTop=sc;var n=all?box.querySelector('[data-all]'):[].filter.call(box.querySelectorAll('.sprow input'),function(y){return y.value===id;})[0];if(n)n.focus({preventScroll:true});});
box.addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;var k=b.getAttribute('data-so');if(k)sort=k;else if(!b.hasAttribute('data-re'))return;I=pickOrder(o,sort);draw();var n=box.querySelector(k?'[data-so="'+k+'"]':'[data-re]');if(n)n.focus();});
draw();return {draw:draw};
}
function ctyPick(box,o){
var cs=o.cs?o.cs.slice():null,q='',m=ctyStat(o.protos);
box.innerHTML='<label class="row cany"><input type="checkbox" data-any> <b>'+t('Любая страна','Any country')+'</b></label><input type="search" class="cq" placeholder="'+t('Найти страну: название или код','Find a country: name or code')+'" aria-label="'+t('Найти страну','Find a country')+'"><div class="clist"></div><p class="tiny mute cs"></p>';
var Lb=box.querySelector('.clist'),A=box.querySelector('[data-any]');
function draw(){var f=function(x){return !q||cn(x).toLowerCase().indexOf(q)>=0;},have=ctySort(Object.keys(m)),rest=q?ctySort(Object.keys(CN).filter(function(x){return !m[x];})):(cs||[]).filter(function(x){return !m[x];});
Lb.innerHTML=have.concat(rest).filter(f).map(function(x){var y=m[x]||{n:0,a:0};return '<label><input type="checkbox" value="'+esc(x)+'"'+(cs&&cs.indexOf(x)>=0?' checked':'')+'> <span class="cnm">'+esc(cn(x))+'</span><span class="cct">'+(y.n?nsrv(y.n)+' · '+nans(y.a)+' '+y.a:t('серверов нет','no servers'))+'</span></label>';}).join('')||'<p class="small mute">'+t('Страна не найдена.','No such country.')+'</p>';
A.checked=cs===null;box.querySelector('.cs').innerHTML=t('Выбрано: ','Chosen: ')+'<b>'+esc(cs===null?t('любая страна','any country'):cs.length?cnl(cs):t('ничего — выберите страну','nothing — choose a country'))+'</b>';}
A.addEventListener('change',function(){cs=A.checked?null:[];draw();o.change(cs);});
Lb.addEventListener('change',function(e){var v=e.target.value;if(cs===null)cs=[];cs=e.target.checked?cs.concat(cs.indexOf(v)<0?[v]:[]):cs.filter(function(x){return x!==v;});draw();var n=[].filter.call(Lb.querySelectorAll('input'),function(y){return y.value===v;})[0];if(n)n.focus({preventScroll:true});o.change(cs);});
box.querySelector('.cq').addEventListener('input',function(e){q=e.target.value.trim().toLowerCase();draw();});draw();
}
function ocEd(box,o){
var v=o.ocl?o.ocl.slice():null,m=ctyStat(PS);
function draw(){
if(!o.on()){box.innerHTML='';return;}
box.innerHTML='<div class="row"><label class="row"><input type="radio" name="svoc" value="any"'+(v===null?' checked':'')+'> '+t('любая','any')+'</label><label class="row"><input type="radio" name="svoc" value="list"'+(v?' checked':'')+'> '+t('выбранные, по порядку','chosen, in order')+'</label></div>'+
(v?'<ol class="ocl">'+v.map(function(x,i){var y=m[x]||{n:0,a:0};return '<li><b>'+(i+1)+'.</b><span class="cnm">'+esc(cn(x))+'</span><span class="cct">'+(y.n?nsrv(y.n)+' · '+nans(y.a)+' '+y.a:t('серверов нет','no servers'))+'</span><button type="button" class="ib" data-u="'+i+'" aria-label="'+t('Выше','Up')+'"'+(i?'':' disabled')+'>↑</button><button type="button" class="ib" data-d="'+i+'" aria-label="'+t('Ниже','Down')+'"'+(i<v.length-1?'':' disabled')+'>↓</button><button type="button" class="ib del" data-x="'+i+'" aria-label="'+t('Убрать','Remove')+'">✕</button></li>';}).join('')+'</ol><select data-addc aria-label="'+t('Добавить страну','Add a country')+'">'+ctyOpts('',v.concat(o.own()||[]),t('+ Добавить страну…','+ Add a country…'))+'</select>':'<p class="tiny mute">'+t('Порядок — общий порядок серверов протокола; серверы без страны не берутся.','The order is the common order of the protocol; servers without a country are not taken.')+'</p>');
}
function upd(x){v=x;draw();o.change(v);}
box.addEventListener('change',function(e){if(e.target.type==='radio'){upd(e.target.value==='any'?null:(v||[]));var n=box.querySelector('input:checked');if(n)n.focus();}else if(e.target.hasAttribute('data-addc')&&e.target.value){upd(v.concat([e.target.value]));box.querySelector('[data-addc]').focus();}});
box.addEventListener('click',function(e){var b=e.target.closest('button');if(!b||b.disabled)return;if(b.hasAttribute('data-x'))return upd(v.filter(function(_,k){return k!==+b.getAttribute('data-x');}));var up=b.hasAttribute('data-u'),i=+b.getAttribute(up?'data-u':'data-d'),k=up?i-1:i+1,w=v.slice();w[i]=v[k];w[k]=v[i];upd(w);});
draw();return {draw:draw};
}
function lineCommit(lid,p,D){ // D: {cs, pick{}, set{id:country}, fall}
var l=line(lid),m=l&&mem(l,p);if(!m||locked())return false;
if(D.cs&&!D.cs.length)return t('Выберите страну или «Любая страна».','Choose a country or «Any country».');
if(D.fall&&D.fall.on&&D.fall.countries&&!D.fall.countries.length)return t('Добавьте страну для отказа или выберите «любая».','Add a country for a failure or choose «any».');
var k=function(s){return has(D.set,s.id)?D.set[s.id]:s.country;},any=S.servers.some(function(s){return s.proto===p&&!s.gone&&!rmLeaving(s)&&s.enabled&&(!s.real||s.real.usable)&&D.pick[s.id]&&inC(D.cs,k(s));});
if(!any&&!l.members.some(function(x){return x!==m&&S.servers.some(function(s){return inWalk(s,x);});}))return 'VPN-OWN-180';
stage(function(){
Object.keys(D.set).forEach(function(id){var s=srv(id);if(s&&!s.fresh)set('f',id+'|country',D.set[id]||null);else if(s)NEW.filter(function(a){return a.ref===id;})[0].country=D.set[id]||null;});
set('ctry',m.tunnel,D.cs);if(D.fall&&l.fallback&&!l.fallback.locked)set('fall',lid,{on:D.fall.on,countries:D.fall.countries});
S.servers.forEach(function(s){if(s.proto!==p||s.gone||rmLeaving(s))return;if(s.fresh){var a=NEW.filter(function(x){return x.ref===s.id;})[0];a.lines=a.lines.filter(function(x){return x!==m.tunnel;}).concat(D.pick[s.id]?[m.tunnel]:[]);}else set('mem',m.tunnel+'|'+s.id,!!D.pick[s.id]);});
});
var cur=m.server?srv(m.server):null;if(cur&&!inWalk(cur,mem(line(lid),p)))toast(plain(codeLn('VPN-OWN-179')));
return true;
}
function sayBad(d,r){if(r===true)return true;d.say('<span class="badt">'+(r==='VPN-OWN-180'?codeLn(r):esc(r||''))+'</span>');return false;}
function fallSec(l){return !l.fallback?'':'<div class="wsec"><h3><label class="row"><input type="checkbox" class="tg" role="switch" data-oc'+(l.fallback.on?' checked':'')+(l.fallback.locked?' disabled':'')+'> '+t('Другая страна при отказе','Another country on failure')+'</label></h3>'+(l.fallback.locked?'<p class="small mute">'+t('Характер «Стабильная» держит свою страну: другая страна не разрешена.','A Stable lane keeps its country: another country is not allowed.')+'</p>':'<p class="tiny mute">'+t('Когда все серверы своих стран исчерпаны (VPN-OWN-074).','When all servers of its countries are exhausted (VPN-OWN-074).')+'</p>')+'<div data-oce></div></div>';}
function fallWire(d,D,own){var b=d.q('[data-oce]'),k=d.q('[data-oc]');if(!b||!D.fall)return null;var ed=ocEd(b,{on:function(){return D.fall.on;},ocl:D.fall.countries,own:own,change:function(x){D.fall.countries=x;}});k.addEventListener('change',function(){D.fall.on=k.checked;ed.draw();});return ed;}
function lineDlg(lid,p){
var l=line(lid),m=l&&mem(l,p);if(!m||locked())return null;
var D={cs:m.countries?m.countries.slice():null,pick:{},set:{},fall:l.fallback?{on:l.fallback.on,countries:l.fallback.countries}:null},all=function(){return S.servers.filter(function(s){return s.proto===p&&!s.gone&&!rmLeaving(s);});};
all().forEach(function(s){if(s.tun.indexOf(m.tunnel)>=0)D.pick[s.id]=1;});
var ctry=function(s){return has(D.set,s.id)?D.set[s.id]:s.country;},un=all().filter(function(s){return !known(s.country);});
return dlg({title:lname(l)+' · '+PN[p],wide:true,guard:true,focus:'#sv-dt',body:'<p class="small">'+t('Туннель ','Tunnel ')+'<span class="mono">'+esc(m.tunnel)+(m.dev?' · '+esc(m.dev):'')+'</span>. '+t('Порядок перебора — общий порядок протокола.','The walk order is the common order of the protocol.')+'</p><div class="wsec"><h3>'+t('Страны линии','Countries of the line')+'</h3><div data-lc></div></div>'+
(un.length?'<div class="wsec"><h3>'+t('Серверы без страны','Servers without a country')+'</h3>'+un.map(function(s){return '<div class="unk"><span><b>'+esc(dispName(s))+'</b> <span class="mono small mute">'+esc(s.host)+'</span></span><select data-un="'+esc(s.id)+'" aria-label="'+t('Страна сервера ','Country of ')+esc(dispName(s))+'">'+ctyOpts(s.country||'')+'</select></div>';}).join('')+'<p class="tiny mute">'+t('Пока страна не указана, сервер идёт только в линию «Любая страна» (VPN-OWN-039).','Until a country is set, the server goes only to a line with «Any country» (VPN-OWN-039).')+'</p></div>':'')+fallSec(l)+
'<div class="wsec"><h3>'+t('Серверы ','Servers ')+PN[p]+'</h3><div class="row"><label class="row"><input type="radio" disabled> '+t('любой живой сервер стран линии','any live server of the countries')+'</label><label class="row"><input type="radio" checked disabled> '+t('только отмеченные','only the ticked ones')+'</label></div><p class="tiny mute">'+w2(NA,'auto')+'</p><div data-ls></div></div><p class="hint mt10">'+t('Убрать несущий сервер или его страну = как удалить: сначала переход на следующий живой (VPN-OWN-179).','Removing the carrying server or its country is like deleting it: first the move to the next live one (VPN-OWN-179).')+'</p><p class="small mute">'+t('Применится после «Сохранить».','Applies after «Save».')+'</p>',
buttons:[{t:t('Отмена','Cancel'),cls:'ghost'},{t:t('Готово','Done'),cls:'pri',fn:function(d){return sayBad(d,lineCommit(lid,p,D));}}],
onOpen:function(d){var SP=srvPick(d.q('[data-ls]'),{list:all,pick:D.pick,ctry:ctry,inc:function(s){return inC(D.cs,ctry(s));}}),oc=fallWire(d,D,function(){return D.cs;});
ctyPick(d.q('[data-lc]'),{cs:D.cs,protos:[p],change:function(x){D.cs=x;SP.draw();if(oc)oc.draw();}});
d.bg.addEventListener('change',function(e){var k=e.target.getAttribute&&e.target.getAttribute('data-un');if(k){D.set[k]=e.target.value||null;SP.draw();}});}});
}
/* A-11 (review -93): the lane character - shown on the card, chosen in «Изменить…» (saved at once: the product setting lanes_character through
the page hook H.laneChar, the module reads it within a minute); the module's own reading (status lanes[].character) is what the card says */
var LCH={stable:['Стабильная','Stable'],normal:['Обычная','Normal'],fast:['Быстрая','Fast']};
function charOf(l){var x=arr(obj(H.status?H.status():null).lanes).map(obj).filter(function(y){return y.set===l.set;})[0],v=x&&str(x.character);
if(!has(LCH,v||'')&&H.laneChar)v=H.laneChar.get(l.set);return has(LCH,v||'')?v:null;}
function charChip(l){var v=charOf(l);return v?' <span class="chip" data-lchar="'+esc(v)+'">'+t('характер: ','character: ')+t(LCH[v][0],LCH[v][1])+'</span>':'';}
function charSec(l){
if(!H.laneChar||!/^dst_net\d{1,9}$/.test(l.set||''))return '';var v=charOf(l)||'normal';
return '<div class="wsec" data-lchar-sec><h3>'+t('Характер линии','Lane character')+'</h3><div class="row"><select data-lchar-v aria-label="'+t('Характер линии','Lane character')+'">'+
['stable','normal','fast'].map(function(k){return '<option value="'+k+'"'+(k===v?' selected':'')+'>'+t(LCH[k][0],LCH[k][1])+'</option>';}).join('')+'</select> <button type="button" class="btn sm" data-lchar-save>'+t('Сохранить характер','Save the character')+'</button></div>'+
'<p class="tiny mute">'+t('Стабильная держит свою страну (другая страна при отказе недоступна), возврат домой через 15 минут; Обычная — 5 минут; Быстрая — 2 минуты. Сохраняется сразу, отдельно от «Готово»: это настройка продукта, модуль берёт её в течение минуты.',
'Stable holds its country (another country on failure is not available), the return home after 15 minutes; Normal - 5 minutes; Fast - 2 minutes. Saved at once, apart from «Done»: a product setting, the module takes it within a minute.')+'</p><p class="small" data-lchar-res></p></div>';
}
function charWire(d,l){var b=d.q('[data-lchar-save]');if(!b)return;b.addEventListener('click',function(){var v=d.q('[data-lchar-v]').value,o=d.q('[data-lchar-res]');b.disabled=true;
Promise.resolve(H.laneChar.save(l.set,v)).then(function(r){b.disabled=false;o.innerHTML=r&&r.done?t('Сохранено: ','Saved: ')+t(LCH[v][0],LCH[v][1])+'.':codeLn(str(r&&r.code)||'SETUP-SAVE-UNCONFIRMED');},
function(){b.disabled=false;o.innerHTML=codeLn('SETUP-SAVE-UNCONFIRMED');});});}
function laneDlg(lid){
var l=line(lid);if(!l||l.role!=='lane'||locked())return null;
var D={fall:l.fallback?{on:l.fallback.on,countries:l.fallback.countries}:null},two=l.members.length>1,op=l.other_protocol;
return dlg({title:lname(l),wide:true,guard:true,body:'<div class="f"><label for="sv-ln">'+t('Название линии','Lane name')+'</label><input type="text" id="sv-ln" maxlength="64" value="'+esc(l.name)+'" autocomplete="off"><span class="h">'+t('Имя набора не меняется: ','The set name does not change: ')+'<span class="mono">'+esc(l.set)+'</span></span></div>'+fallSec(l)+
charSec(l)+'<div class="wsec"><h3><label class="row"><input type="checkbox" class="tg" role="switch" data-op'+(op?' checked':'')+(op===null?' disabled':'')+'> '+t('Другой протокол при отказе','The other protocol on failure')+'</label></h3><p class="tiny mute">'+(two?t('Когда на своём протоколе серверов не осталось.','When no server is left on its own protocol.'):t('Второго туннеля у линии нет: разрешение вступит в силу, когда он появится.','The lane has no second tunnel: the permission works when one appears.'))+'</p></div><div class="wsec"><h3><label class="row"><input type="checkbox" class="tg" role="switch" data-lres'+(l.reserve?' checked':'')+(l.reserve===null?' disabled':'')+'> '+t('Использовать резервного провайдера','Use the reserve provider')+'</label></h3><p class="tiny mute">'+t('Когда перебраны все серверы линии: её сайты идут через поднятый туннель резервного провайдера, только в допустимой стране линии (VPN-OWN-574); домой — когда свой туннель стабильно ответил (VPN-OWN-575). По умолчанию выключено.','When every server of the lane was tried: its sites go through the kept-up tunnel of the reserve provider, only in a country the lane allows (VPN-OWN-574); home when its own tunnel answered steadily (VPN-OWN-575). Off by default.')+'</p></div><div class="wsec"><h3>'+t('Когда всё исчерпано','When all is exhausted')+'</h3><p class="small">'+t('Сайты линии блокируются, утечки нет (VPN-OWN-073).','The sites of the lane are blocked, no leak (VPN-OWN-073).')+'</p><p class="tiny mute">'+w2(NA,'end')+'</p></div><p class="small mute">'+t('Применится после «Сохранить».','Applies after «Save».')+'</p>',
buttons:[{t:t('Отмена','Cancel'),cls:'ghost'},{t:t('Готово','Done'),cls:'pri',fn:function(d){return sayBad(d,laneCommit(lid,{name:d.q('#sv-ln').value.trim(),fall:D.fall,op:d.q('[data-op]').disabled?null:d.q('[data-op]').checked,res:d.q('[data-lres]')&&!d.q('[data-lres]').disabled?d.q('[data-lres]').checked:null}));}}],
onOpen:function(d){fallWire(d,D,function(){var m=l.members[0];return m?m.countries:null;});charWire(d,l);}});
}
function holdDlg(lid){
var l=line(lid);if(!l||!l.hold||locked())return null;
var h=l.hold,car=carrierOf(l),lock=!!(l.fallback&&l.fallback.locked),D={on:h.on,country:h.country||(car&&known(car.country)?car.country:null),leave:h.leave,after:h.after,to:h.to};
return dlg({title:lname(l)+' · '+t('держать страну','hold the country'),wide:true,guard:true,body:
'<div class="wsec"><h3><label class="row"><input type="checkbox" class="tg" role="switch" data-hon'+(D.on?' checked':'')+'> '+t('Держать страну','Hold the country')+'</label></h3>'+
'<p class="tiny mute">'+t('При отказе перебираются только серверы этой страны (сначала все живые своего протокола, потом другого); мост — только к туннелю этой страны. Никто в стране не отвечает — трафик ждёт без интернета (Kill Switch), мимо VPN и через другую страну не идёт, серверы страны пробуются снова спокойно (VPN-OWN-194).','On a failure only the servers of this country are walked (first every live one of its protocol, then the other one); the bridge only to a tunnel of this country. Nobody in the country answers — the traffic waits without internet (kill switch), never outside the VPN nor through another country, and the servers of the country are tried again calmly (VPN-OWN-194).')+'</p>'+
'<div class="f"><label for="sv-hcc">'+t('Страна','Country')+'</label><select id="sv-hcc" data-hcc>'+ctyOpts(D.country||'',null,t('— выберите страну —','— choose a country —'))+'</select></div></div>'+
'<div class="wsec"><h3><label class="row"><input type="checkbox" class="tg" role="switch" data-hlv'+(D.leave?' checked':'')+(lock?' disabled':'')+'> '+t('Через N минут разрешить уход по списку','After N minutes allow leaving per the list')+'</label></h3>'+(lock?'<p class="small mute">'+w2(WHY,'stable')+'</p>':'')+
'<div class="f"><label for="sv-hmin">'+t('Минут ожидания (1–1440)','Minutes of waiting (1–1440)')+'</label><input type="number" id="sv-hmin" data-hmin min="1" max="1440" step="1" value="'+esc(D.after)+'"><span class="h">'+t('Время без интернета (WAN) не считается; после перезагрузки отсчёт начинается заново.','Time without the internet (WAN) does not count; after a reboot the count starts again.')+'</span></div>'+
(l.role==='lane'?'<p class="small">'+t('Порядок ухода — «другая страна при отказе» этой линии: ','The leave order is the «another country on failure» of this lane: ')+esc(holdTo(l))+'</p>':'<div data-hoe></div>')+
'<p class="tiny mute">'+t('Сервер своей страны снова ответил — линия возвращается сама (VPN-OWN-196). По умолчанию уход выключен.','A server of its own country answers again — the line comes back by itself (VPN-OWN-196). Leaving is off by default.')+'</p></div><p class="small mute">'+t('Применится после «Сохранить».','Applies after «Save».')+'</p>',
buttons:[{t:t('Отмена','Cancel'),cls:'ghost'},{t:t('Готово','Done'),cls:'pri',fn:function(d){D.on=d.q('[data-hon]').checked;D.country=d.q('[data-hcc]').value||null;D.leave=d.q('[data-hlv]').checked;D.after=+d.q('[data-hmin]').value;return sayBad(d,holdCommit(lid,D));}}],
onOpen:function(d){var b=d.q('[data-hoe]');if(b)ocEd(b,{on:function(){return true;},ocl:D.to,own:function(){return D.country?[D.country]:[];},change:function(x){D.to=x;}});}});
}
function holdCommit(lid,D){
var l=line(lid);if(!l||!l.hold||locked())return false;
if(D.on&&!D.country)return t('Выберите страну, которую держит линия.','Choose the country the line holds.');
if(!(D.after>=1&&D.after<=1440&&D.after===Math.floor(D.after)))return w2(WHY,'after');
if(l.role==='pair'&&D.to&&!D.to.length)return t('Добавьте страну ухода или выберите «любая».','Add a country to leave to or choose «any».');
if(D.leave&&l.fallback&&l.fallback.locked)return w2(WHY,'stable');
stage(function(){set('hold',lid,{on:D.on,country:D.country,leave:D.leave,after:D.after,to:l.role==='pair'?D.to:null});});return true;
}
function laneCommit(lid,D){
var l=line(lid);if(!l||locked())return false;
if(!D.name||D.name.length>64||/[\x00-\x1f<>]/.test(D.name))return t('Название: от 1 до 64 знаков, без < и >.','Name: 1 to 64 characters, without < and >.');
if(D.fall&&D.fall.on&&D.fall.countries&&!D.fall.countries.length)return t('Добавьте страну для отказа или выберите «любая».','Add a country for a failure or choose «any».');
stage(function(){set('lname',lid,D.name);if(D.fall&&l.fallback&&!l.fallback.locked)set('fall',lid,{on:D.fall.on,countries:D.fall.countries});if(typeof D.op==='boolean')set('oproto',lid,D.op);if(typeof D.res==='boolean')set('lres',lid,D.res);});return true;
}
function srvLinesDlg(id){
var s=srv(id);if(!s||rmLeaving(s)||locked())return null;
return dlg({title:t('Линии сервера ','Lines of the server ')+dispName(s),body:'<p class="small"><b>'+esc(dispName(s))+'</b> · '+PN[s.proto]+' · '+esc(cn(s.country))+'. '+t('Отметьте линии, которые перебирают этот сервер.','Tick the lines which walk this server.')+'</p><div class="cbl">'+S.lines.map(function(l){var m=mem(l,s.proto),car=s.real&&s.real.carries.indexOf(l.id)>=0;
if(!m)return '<label class="mute"><input type="checkbox" disabled> '+esc(lname(l))+' <span class="tiny">— '+t('нет туннеля ','no tunnel of ')+PN[s.proto]+'</span></label>';
return '<label><input type="checkbox" data-tn="'+esc(m.tunnel)+'"'+(s.tun.indexOf(m.tunnel)>=0?' checked':'')+'> <b>'+esc(lname(l))+'</b>'+(l.enabled?'':' '+chip(t('выключена','off')))+(car?' '+chip(t('несёт через этот сервер','carries through this server'),'ok'):'')+(inC(m.countries,s.country)?'':' <span class="tiny mute">— '+t('берёт только: ','takes only: ')+esc(cnl(m.countries))+'</span>')+'</label>';}).join('')+'</div><p class="hint mt10">'+t('Снять несущий сервер = сначала переход линии на следующий живой (VPN-OWN-179).','Taking the carrying server off = first the line moves to the next live one (VPN-OWN-179).')+'</p><p class="small mute">'+t('Применится после «Сохранить».','Applies after «Save».')+'</p>',
buttons:[{t:t('Отмена','Cancel'),cls:'ghost'},{t:t('Готово','Done'),cls:'pri',fn:function(d){return sayBad(d,linesCommit(id,d.all('[data-tn]:checked').map(function(n){return n.getAttribute('data-tn');})));}}]});
}
function linesCommit(id,T){
var s=srv(id);if(!s||locked())return false;
if(S.lines.some(function(l){var m=mem(l,s.proto);return m&&s.tun.indexOf(m.tunnel)>=0&&T.indexOf(m.tunnel)<0&&!S.servers.some(function(x){return l.members.some(function(y){return (x.id!==id||y!==m)&&inWalk(x,y);});});}))return 'VPN-OWN-180';
stage(function(){if(s.fresh)NEW.filter(function(a){return a.ref===id;})[0].lines=T.slice();else memberSet(s,T);});return true;
}
function saveDlg(){
if(locked()||!count())return null;
var L=NEW.map(tellNew).concat(Object.keys(E).map(function(k){return tell(E[k]);}));
return dlg({title:t('Сохранить изменения?','Save the changes?'),body:'<p>'+t('Будет сохранено в копию модуля:','This will be saved into the module copy:')+'</p><ul class="small">'+L.map(function(x){return '<li>'+esc(x)+'</li>';}).join('')+'</ul><p class="note small">'+t('Сохранение <b>ничего не перезапускает</b>. Новый порядок и состав действуют со следующего перебора. Несущий сервер убирается только после перехода линии на следующий живой (VPN-OWN-012). Запись — всё или ничего.','Saving <b>restarts nothing</b>. The new order and members apply from the next walk. A carrying server leaves only after the line has moved to the next live one (VPN-OWN-012). The write is all or nothing.')+'</p>',
buttons:[{t:t('Отмена','Cancel'),cls:'ghost'},{t:t('Сохранить','Save'),cls:'pri',fn:function(){saveNow();}}],focus:'[data-mb="1"]'});
}
function glDlg(){
if(locked())return null;
return dlg({title:t('Обновить из GL','Update from GL'),body:'<p>'+t('Модуль заново прочитает VPN в GL (только чтение) и добавит в свою копию новые серверы. Это отдельная команда: она выполняется сразу, без «Сохранить».','The module reads VPN in GL again (read only) and adds new servers to its copy. It is a separate command: it runs at once, without «Save».')+'</p><p class="small">'+t('Если в копии есть ваши правки, порядок, выключения, страны и удалённые вами серверы сохраняются. Черновик на этой странице не пропадает.','If the copy has your edits, the order, switches, countries and the servers you removed are kept. The draft on this page is not lost.')+'</p>',
buttons:[{t:t('Отмена','Cancel'),cls:'ghost'},{t:t('Обновить из GL','Update from GL'),cls:'pri',fn:function(){refreshGl();}}]});
}
/* a12-86: the lanes the owner removed (own.removed 'lane:<set>'): «Обновить из GL» does not bring them back; «Разрешить из GL» lifts it */
function remLanes(){
var R=B.removed.filter(function(x){return x.proto==='lane';});if(!R.length)return '';
return '<details class="more"'+(openRem.lane?' open':'')+'><summary data-sv="rem" data-p="lane">'+t('Удалённые вами линии: ','Lanes removed by you: ')+R.length+t(' — «Обновить из GL» их не возвращает',' — «Update from GL» does not bring them back')+'</summary>'+
R.map(function(x){var on=val('restore',x.key)===true;return '<div class="unk"><span><b>'+esc(x.name||x.key)+'</b> <span class="mono small mute">'+esc(x.key)+'</span></span><button type="button" class="btn sm" data-sv="restore" data-id="'+esc(x.key)+'" aria-pressed="'+on+'">'+(on?t('Будет разрешена ✓','Will be allowed ✓'):t('Разрешить из GL','Allow from GL'))+'</button></div>';}).join('')+
'<p class="tiny mute">'+t('После «Сохранить» нажмите «Обновить из GL»: линия вернётся из GL (VPN-OWN-320).','After «Save» press «Update from GL»: the lane comes back from GL (VPN-OWN-320).')+'</p></details>';
}
/* a12-111 (Proton lane test 30.11): «Удалить аккаунт» - staged, sent after the server removals (op account_remove); the router refuses
while a server or tunnel still uses the account (VPN-OWN-661) and removes its private key from secrets.json and secrets.prev.json */
function acBtn(a){
if(val('acrm',a.id)===true)return chip(t('будет удалён после «Сохранить»','will be removed after «Save»'),'warn')+' <button type="button" class="btn sm" data-sv="acrmundo" data-id="'+esc(a.id)+'">'+t('Не удалять','Keep it')+'</button>';
var busy=S.servers.filter(function(s){return s.proto==='wg'&&s.account===a.id&&!s.gone;}).length>0;  // (staged removals count as gone)
return '<button type="button" class="btn sm danger" data-sv="acrm" data-id="'+esc(a.id)+'"'+(busy?' disabled title="'+t('Сначала удалите серверы этого аккаунта','First remove the servers of this account')+'"':'')+'>'+t('Удалить аккаунт…','Remove the account…')+'</button>';
}
function acrmDlg(id){
var a=B.accounts.filter(function(x){return x.id===id;})[0];if(!a||locked())return null;
var left=S.servers.filter(function(s){return s.proto==='wg'&&s.account===id&&!s.gone;});
if(left.length)return dlg({title:t('Удалить аккаунт ','Remove the account ')+id,body:'<p class="note warn">'+codeLn('VPN-OWN-661')+'<br>'+t('Сначала удалите эти серверы (или нажмите «Удалить» у каждого): ','First remove these servers (or press «Remove» on each): ')+left.map(function(s){return '<b>'+esc(dispName(s))+'</b> <span class="mono">'+esc(s.id)+'</span>';}).join(', ')+'</p>'});
return dlg({title:t('Удалить аккаунт ','Remove the account ')+id+'?',body:'<p>'+t('Аккаунт уйдёт из копии модуля вместе с его <b>закрытым ключом</b>: ключ стирается на роутере из secrets.json и из предыдущей копии secrets.prev.json. В GL ничего не меняется.','The account leaves the module copy with its <b>private key</b>: the key is erased on the router from secrets.json and from the previous copy secrets.prev.json. Nothing changes in GL.')+'</p>'+
'<p class="small">'+t('Ключ не показывается и не пишется в журнал. Чтобы снова пользоваться этим аккаунтом, загрузите его .conf ещё раз.','The key is never shown or logged. To use this account again, load its .conf once more.')+'</p><p class="small mute">'+t('Применится после «Сохранить» (VPN-OWN-660).','Applies after «Save» (VPN-OWN-660).')+'</p>',
buttons:[{t:t('Отмена','Cancel'),cls:'ghost'},{t:t('Удалить аккаунт','Remove the account'),cls:'danger',fn:lockBtn(function(){stage(function(){set('acrm',id,true);});})}]});
}
/* a12-111: «Новая полоса…» - its own command (one batch {op:'lane_create'} at once, like «Обновить из GL»): a name, the sites, the tunnels
(one per protocol; or a new WireGuard tunnel from chosen servers, e.g. another provider), the place and the other protocol */
function lnewOp(d){
var g=function(k){var x=d.q('[data-ln="'+k+'"]');return x?x:{};},o={op:'lane_create',list:String(g('list').value||''),place:g('place').value==='first'?'first':'last',other_protocol:g('op').checked===true};if(g('res').checked===true)o.reserve=true;  /* a12-111 item 31 */
var n=String(g('name').value||'').trim();if(n)o.name=n;
o.members=d.all('[data-ln-t]').filter(function(x){return x.checked;}).map(function(x){return x.getAttribute('data-ln-t');});
var nw=d.all('[data-ln-s]').filter(function(x){return x.checked;}).map(function(x){return x.getAttribute('data-ln-s');});if(nw.length)o.new_wg=nw;
return o;
}
function lnewDlg(){
if(locked())return null;
var T=t('Новая линия','New lane');
if(count())return dlg({title:T,body:'<p class="note warn">'+t('На странице есть несохранённые правки: сначала сохраните их или отмените — линия создаётся отдельной командой.','The page has unsaved edits: first save or undo them — a lane is created by a separate command.')+'</p>'});
var tun=[];B.lines.forEach(function(l){l.members.forEach(function(m){if(!tun.some(function(x){return x.tunnel===m.tunnel;}))tun.push(m);});});
var wgs=S.servers.filter(function(s){return s.proto==='wg'&&s.real&&!s.gone&&s.enabled&&!s.real.leaving;});
return dlg({title:T,wide:true,guard:true,body:'<p class="small">'+t('Линия отправляет выбранные сайты через свои туннели; остальной трафик идёт через пару. Правила GL за ней нет: «Обновить из GL» её не трогает.','A lane sends the chosen sites through its own tunnels; the rest goes with the pair. No GL rule is behind it: «Update from GL» never touches it.')+'</p>'+
'<label class="lbl lnf">'+t('Название','Name')+' <input type="text" data-ln="name" maxlength="'+(num(B.limits.name)||64)+'"></label>'+
'<label class="lbl lnf">'+t('Сайты: домены, IPv4, подсети (по одному в строке)','Sites: domains, IPv4, subnets (one per line)')+'<textarea data-ln="list" rows="6" placeholder="example.com&#10;203.0.113.0/24"></textarea></label>'+
'<div class="wsec"><h3>'+t('Туннели линии (не больше одного на протокол)','Tunnels of the lane (at most one per protocol)')+'</h3>'+(tun.length?tun.map(function(m){return '<label class="ck"><input type="checkbox" data-ln-t="'+esc(m.tunnel)+'"> '+esc(tunName(m.tunnel))+' <span class="mono tiny">'+esc(m.tunnel)+'</span></label>';}).join(''):'<p class="small mute">'+t('Туннелей нет.','No tunnels.')+'</p>')+'</div>'+
'<details class="more"><summary>'+t('Или новый туннель WireGuard из серверов (например другого поставщика)','Or a new WireGuard tunnel from servers (e.g. another provider)')+'</summary>'+(wgs.length?wgs.map(function(s){return '<label class="ck"><input type="checkbox" data-ln-s="'+esc(s.id)+'"> '+esc(dispName(s))+' <span class="mono tiny">'+esc(s.id)+' · '+esc(s.host)+'</span></label>';}).join(''):'<p class="small mute">'+t('Включённых серверов WireGuard нет.','No switched-on WireGuard servers.')+'</p>')+'</details>'+
'<label class="ck"><input type="checkbox" data-ln="op"> '+t('При отказе переходить на другой протокол линии','On a failure move to the other protocol of the lane')+'</label>'+'<label class="ck"><input type="checkbox" data-ln="res"> '+t('Использовать резервного провайдера, когда серверы линии перебраны (по умолчанию выключено)','Use the reserve provider when the servers of the lane are exhausted (off by default)')+'</label>'+
'<label class="lbl lnf">'+t('Место среди линий','Place among the lanes')+' <select data-ln="place"><option value="last">'+t('последней','last')+'</option><option value="first">'+t('первой','first')+'</option></select></label>'+
'<p class="small mute">'+t('Каждый туннель линии — отдельное подключение вашего VPN-аккаунта. Создаётся сразу, без «Сохранить» (VPN-OWN-662).','Every tunnel of a lane is one connection of your VPN account. Created at once, without «Save» (VPN-OWN-662).')+'</p>',
buttons:[{t:t('Отмена','Cancel'),cls:'ghost'},{t:t('Создать линию','Create the lane'),cls:'pri',fn:function(d){
if(locked())return false;
if(count()){d.say(esc(t('Сначала сохраните или отмените правки страницы.','First save or undo the edits of the page.')));return false;}
var o=lnewOp(d);
if(!o.list.trim()){d.say(esc(why('list_empty')));return false;}
if(!o.members.length&&!o.new_wg){d.say(esc(why('no_tunnel')));return false;}
var pr=o.members.map(function(x){return (bm(x)||{}).proto;}).concat(o.new_wg?['wg']:[]);
if(pr.length!==pr.filter(function(x,i){return pr.indexOf(x)===i;}).length){d.say(esc(why('proto')));return false;}
send({base:B.rev,rid:rid(),ops:[o],src:[{tx:t('создать линию','create the lane')+(o.name?' «'+o.name+'»':''),keys:[]}]},0);
}}]});
}
function lrmDlg(id){
var l=line(id);if(!l||l.role!=='lane'||l.removing||locked())return null;
return dlg({title:t('Удалить линию «','Delete the lane «')+l.name+'»?',body:'<p>'+t('Линия уйдёт из копии модуля (в GL ничего не меняется). Её трафик пойдёт <b>через пару</b>, как у выключенной линии; при включённом режиме модуль уберёт её правило и таблицу следующим планом, пара не прерывается.','The lane leaves the module copy (nothing changes in GL). Its traffic goes <b>with the pair</b>, as for a lane switched off; with the mode on the module takes its rule and table away with its next plan, the pair is not interrupted.')+'</p>'+
'<p class="small">'+t('«Обновить из GL» её не вернёт. Вернуть: «Разрешить из GL» в списке удалённых линий, затем «Обновить из GL». Туннели линии и ваши правки серверов остаются в копии.','«Update from GL» does not bring it back. To bring it back: «Allow from GL» in the list of removed lanes, then «Update from GL». The tunnels of the lane and your server edits stay in the copy.')+'</p><p class="small mute">'+t('Применится после «Сохранить» (VPN-OWN-321).','Applies after «Save» (VPN-OWN-321).')+'</p>',
buttons:[{t:t('Отмена','Cancel'),cls:'ghost'},{t:t('Удалить линию','Delete the lane'),cls:'danger',fn:lockBtn(function(){stage(function(){['lane','lname','fall','oproto','hold'].forEach(function(k){delete E[k+':'+id];});set('lrm',id,true);});})}]});
}
function glRepDlg(){
if(locked())return null;
if(B.mode!=='off')return dlg({title:t('Заменить копию из GL','Replace the copy from GL'),body:'<p class="note warn">'+why('replace_mode')+'. '+t('Сначала «Вернуть управление GL».','First «Give control back to GL».')+'</p>'});
if(count())return dlg({title:t('Заменить копию из GL','Replace the copy from GL'),body:'<p class="note warn">'+t('На странице есть несохранённые правки: сначала сохраните их или отмените — замена копии их отбросит.','The page has unsaved edits: first save or undo them — replacing the copy drops them.')+'</p>'});
return dlg({title:t('Заменить копию из GL','Replace the copy from GL'),body:'<p>'+t('Модуль заново прочитает VPN в GL (только чтение) и <b>заменит свою копию целиком</b> — как первый импорт. Это отдельная команда, она выполняется сразу.','The module reads VPN in GL again (read only) and <b>replaces its copy as a whole</b> — like the first import. It is a separate command and runs at once.')+'</p>'+
'<p class="note warn small">'+t('Ваши правки в копии пропадут: названия и страны серверов, выключения, порядок, удалённые вами серверы и линии, добавленные вручную серверы. Номера тех же серверов сохраняются.','Your edits in the copy are lost: names and countries of servers, switches, the order, the servers and lanes you removed, servers added by hand. The same servers keep their ids.')+'</p>'+
'<p class="small">'+t('Прежняя копия сохраняется в резервный файл на роутере (/etc/homensai-ov/backup/, три последние; VPN-OWN-323). Режим не включается и не выключается.','The copy before is kept in a backup file on the router (/etc/homensai-ov/backup/, the three newest; VPN-OWN-323). The mode is neither switched on nor off.')+'</p>'+
'<label class="small"><input type="checkbox" data-sv-rep="1"> '+t('Да, заменить копию модуля целиком данными GL (ревизия ','Yes, replace the module copy as a whole with the GL data (revision ')+esc(B.rev)+')</label>',
buttons:[{t:t('Отмена','Cancel'),cls:'ghost'},{t:t('Заменить копию','Replace the copy'),cls:'danger',fn:function(d){var x=d.q('[data-sv-rep]');if(!x||!x.checked){d.say(t('Отметьте подтверждение.','Tick the confirmation.'));return false;}replaceGl();}}]});
}
/* a12-108 UI audit: the 40 reads (2 min) of a running «Обновить из GL» / «Заменить копию» end said, never silently on «173 started» */
function pollEnd(){msg='<div class="note warn" data-sv-msg="poll-stopped">'+codeLn('VPN-OWN-173')+' — '+t('страница перестала следить за обновлением: оно ещё может идти в фоне. Список прочитан заново; прочитайте его ещё раз через минуту.','the page stopped following the update: it may still run in the background. The list was read again; read it once more in a minute.')+'</div>';paint();read();}
function replaceGl(){
if(saving||!B||B.mode!=='off'||typeof B.rev!=='number')return null;saving=true;msg='';paint();
return call(['action','base'],'replace',B.rev).then(function(r){saving=false;r=obj(r);msg='<div class="note'+(r.done===true?'':' bad')+'" data-sv-msg="replace">'+(codeLn(str(r.code))||t('Ответ роутера не распознан.','The answer of the router is not recognised.'))+(r.why?' — '+why(r.why==='mode'?'replace_mode':str(r.why)):'')+'</div>';paint();
if(r.code!=='VPN-OWN-173')return again(false);
var n=0;(function go(){later(function(){c.ownStatus().then(function(s){var k=str(obj(obj(obj(s).store).refresh).code);if(k&&k!=='VPN-OWN-173'){msg='<div class="note" data-sv-msg="replace">'+codeLn(k)+'</div>';paint();read();}else if(++n<40)go();else pollEnd();},function(){if(++n<40)go();else pollEnd();});},3000);})();return r;},
function(){saving=false;msg='<div class="note warn" data-sv-msg="unknown">'+t('Нет ответа роутера: результат неизвестен. Состояние прочитано заново.','No answer from the router: the result is unknown. The state was read again.')+'</div>';return again(false);});
}
function refreshGl(){
if(saving)return null;saving=true;msg='';paint();
return call(['action','version'],'refresh',0).then(function(r){saving=false;r=obj(r);msg='<div class="note'+(r.done===true?'':' bad')+'">'+(codeLn(str(r.code))||t('Ответ роутера не распознан.','The answer of the router is not recognised.'))+'</div>';paint();
if(r.code!=='VPN-OWN-173')return again(false);
var n=0;(function go(){later(function(){c.ownStatus().then(function(s){var k=str(obj(obj(obj(s).store).refresh).code);if(k&&k!=='VPN-OWN-173'){msg='<div class="note">'+codeLn(k)+'</div>';paint();read();}else if(++n<40)go();else pollEnd();},function(){if(++n<40)go();else pollEnd();});},3000);})();return r;},
function(){saving=false;msg='<div class="note warn" data-sv-msg="unknown">'+t('Нет ответа роутера: результат неизвестен. Состояние прочитано заново.','No answer from the router: the result is unknown. The state was read again.')+'</div>';return again(false);});
}
/* ---------- actions ---------- */
var ACT={
view:function(d){VIEW=d.v==='rules'?'rules':'srv';if(S)PS.forEach(arrange);paint();if(node)node.scrollTop=0;if(EMB&&H.onView)H.onView(VIEW);},close:function(){close();},reread:function(){err=null;paint();read();},
save:function(){saveDlg();},undo:function(){if(!locked())undoAll();},repeat:function(){repeat();},forget:function(){if(saving)return;unknown=null;msg='';paint();},
add:function(d){serverDlg(d.p||'wg');},prov:function(d){provDlg(d.id);},sess:function(d){sessDlg(d.id);},edit:function(d){serverDlg(null,d.id);},upload:function(d){uploadDlg(d.p);},gl:function(){glDlg();},glrep:function(){glRepDlg();},
lrm:function(d){lrmDlg(d.l);},acrm:function(d){acrmDlg(d.id);},acrmundo:function(d){if(!locked())stage(function(){set('acrm',d.id,false);});},lnew:function(){lnewDlg();},lrmundo:function(d){if(!locked())stage(function(){set('lrm',d.l,false);});},
resv:function(d){if(!B||!B.prov)return;stage(function(){set('resv','*',d.v||'');});},  // a12-111 item 31: «Сделать резервным» / «Убрать резерв» (staged)
swap:function(){var l=pair();if(!l)return;var o=l.members.filter(function(m){return m.tunnel!==l.primary;})[0];if(o)stage(function(){set('primary',l.id,o.tunnel);});},
mode:function(d){if(S.order[d.p].mode===d.v)return;stage(function(){set('mode',d.p,d.v);});if(S)arrange(d.p);paint();},resort:function(d){arrange(d.p);paint();},baddown:function(d){if(!locked())badDown(d.p);},
f:function(d){F[d.p][d.k]=d.v;arrange(d.p);paint();},q:function(d){F[d.p].q=d.value||'';paint();},rem:function(d){openRem[d.p]=!openRem[d.p];},
toggle:function(d){toggle(d.id,d.checked);},ltoggle:function(d){var l=line(d.l);if(!l||l.role!=='lane')return;if(locked())return repaintAll();stage(function(){set('lane',d.l,!!d.checked);});},
up:function(d){if(!locked())move(d.id,-1);},down:function(d){if(!locked())move(d.id,1);},pin:function(d){var s=srv(d.id);if(!s||!s.enabled||rmLeaving(s))return;stage(function(){set('pin',s.proto,S.order[s.proto].pin===s.id?null:s.id);});},
gonow:function(d){goNowDlg(d.id);},
topen:function(d){LOPEN=LOPEN===d.l?null:d.l;paint();},tadd:function(d){serverDlg(d.p||'wg',null,d.l);},  // a13-126 lane tiles
ttg:function(d){var l=line(d.l);if(!l||l.role!=='lane')return;if(locked())return repaintAll();stage(function(){set('lane',d.l,!l.enabled);});},
tsw:function(d){var l=line(d.l),s=l&&carrierOf(l),n=s&&nextOf(s),m=n&&mem(l,n.proto);if(!n||!m){toast(t('Другого живого сервера у линии нет: откройте «Настроить».','The lane has no other live server: open «Set up».'));return;}goNowDlg(n.id,m.tunnel);},  // a12-113 (owner 02.12 21:30): «Перейти сейчас» - this WireGuard server, now (RPC server_now)
del:function(d){delDlg(d.id);},undel:function(d){if(rmLeaving(srv(d.id)))return;stage(function(){set('gone',d.id,false);});},restore:function(d){stage(function(){set('restore',d.id,val('restore',d.id)!==true);});},
line:function(d){lineDlg(d.l,d.p);},redit:function(d){laneDlg(d.l);},hold:function(d){holdDlg(d.l);},rup:function(d){if(!locked())laneMove(d.l,-1);},rdown:function(d){if(!locked())laneMove(d.l,1);},srvlines:function(d){srvLinesDlg(d.id);},
addr:function(d){var l=line(d.l);if(l&&H.laneAddr)H.laneAddr(l.set,function(){read();});},
dropop:function(d){var x=errs&&errs[+d.i];if(!x)return;stage2(function(){x.keys.forEach(function(k){delete E[k];});if(x.ref)dropNew(x.ref);});errs.splice(+d.i,1);paint();},
cmine:function(d){conf.splice(+d.i,1);paint();},ctheirs:function(d){var x=conf[+d.i];if(!x||locked())return;delete E[x.e.kind+':'+x.e.k];conf.splice(+d.i,1);after();},cok:function(){conf=[];paint();}
};
function stage2(f){if(locked())return;f();eff();}
function repaintAll(){cache={};paint();}
function run(name,d){if(!has(ACT,name))return;if(!S&&['close','reread','view'].indexOf(name)<0)return;return ACT[name](d||{});}
function dataOf(n){var d={};KEY.forEach(function(k){var v=n.getAttribute(k);if(v!=null)d[k.slice(5)]=v;});d.checked=n.checked;d.value=n.value;return d;}
function close(){
if(saving)return toast(t('Идёт сохранение: подождите.','Saving: please wait.'));
if(timer)clearInterval(timer);timer=null;if(obs)obs.disconnect();obs=null;DL.slice().forEach(function(d){d.close();});
if(node){node.remove();node=null;}cache={};if(typeof document!=='undefined'){document.removeEventListener('keydown',onKey,true);window.removeEventListener('beforeunload',onLeave);document.documentElement.classList.remove('sv-lock');}
if(back&&back.isConnected)back.focus();else if(host&&host.querySelector){var b=host.querySelector('[data-act="ovservers"]');if(b)b.focus();}
if(count()&&c.toast)c.toast(t('Черновик не сохранён и ждёт на этой странице до её перезагрузки.','The draft is not saved and waits on this page until it is reloaded.'));
}
var back=null;
function onLeave(e){if(count()){e.preventDefault();e.returnValue='';}}
function onKey(e){
if(!node||!node.isConnected)return;
var L=host.querySelectorAll(':scope>.modal-bg');if(L.length)return;  // a window of the page above (code card, lane addresses): its own keys
var top=DL[DL.length-1];
if(EMB&&!top)return;  // inside the page: the keys are the page's own, only an open dialog traps them
if(e.key==='Escape'){e.stopPropagation();if(top)top.esc();else if(DRAG||RDRAG)return;else close();return;}
if(e.key!=='Tab')return;
var box=top?top.bg:node,f=[].filter.call(box.querySelectorAll('a[href],button:not([disabled]),input:not([disabled]),select:not([disabled]),textarea,summary,[tabindex="0"]'),function(x){return x.offsetWidth||x.offsetHeight;});if(!f.length)return;
var a=document.activeElement,i=f.indexOf(a);
if(!box.contains(a)||e.shiftKey&&i<=0){e.preventDefault();(e.shiftKey?f[f.length-1]:f[0]).focus();}else if(!e.shiftKey&&i===f.length-1){e.preventDefault();f[0].focus();}
}
var DRAG=null,RDRAG=null;
function wire(n){
n.addEventListener('click',function(e){
var code=e.target.closest('[data-act="code"]');if(code)return;  // the code card of the page
e.stopPropagation();var b=e.target.closest('[data-sv]');if(!b||b.disabled)return;var k=b.getAttribute('data-sv');if(k==='q'||b.type==='checkbox')return;if(b.tagName==='A')e.preventDefault();run(k,dataOf(b));});
n.addEventListener('change',function(e){e.stopPropagation();var b=e.target.closest('[data-sv]');if(b&&b.type==='checkbox')run(b.getAttribute('data-sv'),dataOf(b));});
n.addEventListener('input',function(e){e.stopPropagation();var b=e.target.closest('[data-sv]');if(b&&b.getAttribute('data-sv')==='q')run('q',dataOf(b));});
n.addEventListener('submit',function(e){e.preventDefault();e.stopPropagation();});
n.addEventListener('pointerdown',function(){down=true;});
var upf=function(){setTimeout(function(){if(DRAG||RDRAG)return;down=false;if(tmr){tmr=0;paint();}},0);};
n.addEventListener('pointerup',upf);n.addEventListener('pointercancel',upf);n.addEventListener('pointerleave',upf);
function clear(){[].forEach.call(n.querySelectorAll('.dragging,.drop-over'),function(z){z.classList.remove('dragging','drop-over');});}
n.addEventListener('dragstart',function(e){var r=e.target.closest&&e.target.closest('tr[data-id],.rcard[data-rid]');if(!r||locked())return;if(r.hasAttribute('data-id'))DRAG=r.getAttribute('data-id');else RDRAG=r.getAttribute('data-rid');r.classList.add('dragging');try{e.dataTransfer.effectAllowed='move';e.dataTransfer.setData('text/plain','x');}catch(_){}});
n.addEventListener('dragover',function(e){var r=e.target.closest&&e.target.closest(DRAG?'tr[data-id]':'.rcard[data-rid]');if(!r||!(DRAG||RDRAG))return;if(DRAG){var a=srv(DRAG),b=srv(r.getAttribute('data-id'));if(!a||!b||a.proto!==b.proto||!b.enabled||b.fresh||rmLeaving(a)||rmLeaving(b))return;}e.preventDefault();[].forEach.call(n.querySelectorAll('.drop-over'),function(z){z.classList.remove('drop-over');});r.classList.add('drop-over');});
n.addEventListener('drop',function(e){if(!DRAG&&!RDRAG)return;var r=e.target.closest&&e.target.closest(DRAG?'tr[data-id]':'.rcard[data-rid]'),x=DRAG,y=RDRAG;e.preventDefault();DRAG=RDRAG=null;down=false;clear();if(!r)return;if(x){var to=r.getAttribute('data-id'),a=srv(x),b=srv(to);if(a&&b&&a!==b&&a.proto===b.proto&&!rmLeaving(a)&&!rmLeaving(b)){if(S.order[a.proto].pin===to)return toast(t('Выше стоит закреплённый первым сервер: снимите «1-й» с него.','The server above is pinned first: take its «1st» off.'));moveTo(x,to,false);}}else laneMove(y,0,r.getAttribute('data-rid'));});
n.addEventListener('dragend',function(){DRAG=RDRAG=null;down=false;clear();if(tmr){tmr=0;paint();}});
}
// hv: the page state (root); hooks: {row(code) -> error table row, status() -> ownvpn_status, laneAddr(set, done) | null}
function open(hv,hooks){
H=hooks||{};host=hv&&hv.root?hv.root:hv;
if(!host||typeof document==='undefined'||!host.appendChild)return read();
if(node&&node.isConnected)return null;
back=document.activeElement;node=document.createElement('div');node.className='svp';node.setAttribute('role','dialog');node.setAttribute('aria-modal','true');node.setAttribute('aria-labelledby','sv-h');node.innerHTML=frameHTML();cache={};down=false;wire(node);host.appendChild(node);
document.documentElement.classList.add('sv-lock');document.addEventListener('keydown',onKey,true);window.addEventListener('beforeunload',onLeave);
if(typeof MutationObserver!=='undefined'){obs=new MutationObserver(function(){if(node&&!node.isConnected){host.appendChild(node);}});obs.observe(host,{childList:true});}  // a redraw of the page below never destroys this one
ORD={wg:null,ovpn:null};paint();var f=qs('#sv-h');if(f)f.focus();
timer=setInterval(function(){if(!document.hidden&&!saving&&node)read();},8000);
return read();
}
/* a12-83: mount the page into `el` of «Настройки › Свой VPN › Серверы и линии / Линии и правила» (view 'srv' | 'rules'). A redraw of the
shell destroys `el`: the next mount re-creates the node and keeps the draft (E, NEW) and the reading - nothing is lost. The re-reading
every 8 s stops by itself when the page is left. hooks: as open() + onView(view) (a link inside the page switched the view). */
function mount(el,hv,hooks,view){
H=hooks||{};host=hv&&hv.root?hv.root:hv;EMB=true;VIEW=view==='rules'?'rules':'srv';
if(!el||typeof document==='undefined'||!el.appendChild)return read();
if(!node||node.parentNode!==el){
if(node&&node.isConnected)node.remove();
if(!ORD)ORD={wg:null,ovpn:null};
node=document.createElement('div');node.className='svp emb';node.setAttribute('data-sv-embed','1');node.innerHTML=embHTML();cache={};down=false;wire(node);while(el.firstChild)el.removeChild(el.firstChild);el.appendChild(node);
if(!keyed){keyed=true;document.addEventListener('keydown',onKey,true);window.addEventListener('beforeunload',onLeave);}
}
if(S)PS.forEach(arrange);paint();
if(!timer)timer=setInterval(function(){if(!node||!node.isConnected){clearInterval(timer);timer=null;return;}if(!document.hidden&&!saving)read();},8000);
return B?Promise.resolve(null):read();
}
function dirtyCount(){return count();}
return {open:open,close:close,mount:mount,dirty:dirtyCount,_t:{sessDlg:sessDlg,needTx:needTx,provTx:provTx,provDlg:provDlg,lgReady:lgReady,norm:norm,read:read,eff:eff,set:set,val:val,build:build,run:run,save:saveNow,repeat:repeat,rebase:rebase,arrange:arrange,shown:function(p){eff();return shown(p).map(function(s){return s.id;});},pickOrder:pickOrder,cls:function(id){eff();return cls(srv(id));},cn:cn,check:check,addCommit:addCommit,editCommit:editCommit,lineCommit:lineCommit,laneCommit:laneCommit,holdCommit:holdCommit,holdHTML:function(id){eff();var l=line(id);return l?holdHTML(l):'';},linesCommit:linesCommit,parseItems:parseItems,addParsed:addParsed,refreshGl:refreshGl,replaceGl:replaceGl,glRepDlg:glRepDlg,lrmDlg:lrmDlg,
html:function(){var h=bodyHTML();return bannerHTML()+h.main+h.a+h.b+(B?barHTML():'');},state:function(){return {B:B,E:E,NEW:NEW,S:S,saving:saving,unknown:unknown,conf:conf,errs:errs,msg:msg,err:err};}}};
}

return svCreate(ctx);
}});
