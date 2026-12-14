// HomenS.AI VPN · © 2026 Serhii Khomenko · https://homensai.com/
'use strict';
'require baseclass';
return baseclass.extend({create:function(ctx){
var SRV_PLACES={"c":{"ad":["Andorra","Андорра"],"ae":["United Arab Emirates","ОАЭ"],"af":["Afghanistan","Афганистан"],"ag":["Antigua and Barbuda","Антигуа и Барбуда"],"ai":["Anguilla","Ангилья"],"al":["Albania","Албания"],"am":["Armenia","Армения"],"ao":["Angola","Ангола"],"aq":["Antarctica","Антарктида"],"ar":["Argentina","Аргентина"],"as":["American Samoa","Американское Самоа"],"at":["Austria","Австрия"],"au":["Australia","Австралия"],"aw":["Aruba","Аруба"],"ax":["Aland Islands","Аландские острова"],"az":["Azerbaijan","Азербайджан"],"ba":["Bosnia and Herzegovina","Босния и Герцеговина"],"bb":["Barbados","Барбадос"],"bd":["Bangladesh","Бангладеш"],"be":["Belgium","Бельгия"],"bf":["Burkina Faso","Буркина-Фасо"],"bg":["Bulgaria","Болгария"],"bh":["Bahrain","Бахрейн"],"bi":["Burundi","Бурунди"],"bj":["Benin","Бенин"],"bl":["Saint Barthelemy","Сен-Бартелеми"],"bm":["Bermuda","Бермуды"],"bn":["Brunei","Бруней"],"bo":["Bolivia","Боливия"],"bq":["Caribbean Netherlands","Бонайре, Синт-Эстатиус и Саба"],"br":["Brazil","Бразилия"],"bs":["Bahamas","Багамы"],"bt":["Bhutan","Бутан"],"bv":["Bouvet Island","Остров Буве"],"bw":["Botswana","Ботсвана"],"by":["Belarus","Беларусь"],"bz":["Belize","Белиз"],"ca":["Canada","Канада"],"cc":["Cocos (Keeling) Islands","Кокосовые острова"],"cd":["DR Congo","ДР Конго"],"cf":["Central African Republic","ЦАР"],"cg":["Republic of the Congo","Республика Конго"],"ch":["Switzerland","Швейцария"],"ci":["Cote d'Ivoire","Кот-д'Ивуар"],"ck":["Cook Islands","Острова Кука"],"cl":["Chile","Чили"],"cm":["Cameroon","Камерун"],"cn":["China","Китай"],"co":["Colombia","Колумбия"],"cr":["Costa Rica","Коста-Рика"],"cu":["Cuba","Куба"],"cv":["Cabo Verde","Кабо-Верде"],"cw":["Curacao","Кюрасао"],"cx":["Christmas Island","Остров Рождества"],"cy":["Cyprus","Кипр"],"cz":["Czechia","Чехия"],"de":["Germany","Германия"],"dj":["Djibouti","Джибути"],"dk":["Denmark","Дания"],"dm":["Dominica","Доминика"],"do":["Dominican Republic","Доминиканская Республика"],"dz":["Algeria","Алжир"],"ec":["Ecuador","Эквадор"],"ee":["Estonia","Эстония"],"eg":["Egypt","Египет"],"eh":["Western Sahara","Западная Сахара"],"er":["Eritrea","Эритрея"],"es":["Spain","Испания"],"et":["Ethiopia","Эфиопия"],"eu":["European Union","Евросоюз"],"fi":["Finland","Финляндия"],"fj":["Fiji","Фиджи"],"fk":["Falkland Islands","Фолклендские острова"],"fm":["Micronesia","Микронезия"],"fo":["Faroe Islands","Фарерские острова"],"fr":["France","Франция"],"ga":["Gabon","Габон"],"gb":["United Kingdom","Великобритания"],"gd":["Grenada","Гренада"],"ge":["Georgia","Грузия"],"gf":["French Guiana","Французская Гвиана"],"gg":["Guernsey","Гернси"],"gh":["Ghana","Гана"],"gi":["Gibraltar","Гибралтар"],"gl":["Greenland","Гренландия"],"gm":["Gambia","Гамбия"],"gn":["Guinea","Гвинея"],"gp":["Guadeloupe","Гваделупа"],"gq":["Equatorial Guinea","Экваториальная Гвинея"],"gr":["Greece","Греция"],"gs":["South Georgia and the South Sandwich Islands","Южная Георгия и Южные Сандвичевы острова"],"gt":["Guatemala","Гватемала"],"gu":["Guam","Гуам"],"gw":["Guinea-Bissau","Гвинея-Бисау"],"gy":["Guyana","Гайана"],"hk":["Hong Kong","Гонконг"],"hm":["Heard Island and McDonald Islands","Остров Херд и острова Макдональд"],"hn":["Honduras","Гондурас"],"hr":["Croatia","Хорватия"],"ht":["Haiti","Гаити"],"hu":["Hungary","Венгрия"],"id":["Indonesia","Индонезия"],"ie":["Ireland","Ирландия"],"il":["Israel","Израиль"],"im":["Isle of Man","Остров Мэн"],"in":["India","Индия"],"io":["British Indian Ocean Territory","Британская территория в Индийском океане"],"iq":["Iraq","Ирак"],"ir":["Iran","Иран"],"is":["Iceland","Исландия"],"it":["Italy","Италия"],"je":["Jersey","Джерси"],"jm":["Jamaica","Ямайка"],"jo":["Jordan","Иордания"],"jp":["Japan","Япония"],"ke":["Kenya","Кения"],"kg":["Kyrgyzstan","Киргизия"],"kh":["Cambodia","Камбоджа"],"ki":["Kiribati","Кирибати"],"km":["Comoros","Коморы"],"kn":["Saint Kitts and Nevis","Сент-Китс и Невис"],"kp":["North Korea","КНДР"],"kr":["South Korea","Южная Корея"],"kw":["Kuwait","Кувейт"],"ky":["Cayman Islands","Каймановы острова"],"kz":["Kazakhstan","Казахстан"],"la":["Laos","Лаос"],"lb":["Lebanon","Ливан"],"lc":["Saint Lucia","Сент-Люсия"],"li":["Liechtenstein","Лихтенштейн"],"lk":["Sri Lanka","Шри-Ланка"],"lr":["Liberia","Либерия"],"ls":["Lesotho","Лесото"],"lt":["Lithuania","Литва"],"lu":["Luxembourg","Люксембург"],"lv":["Latvia","Латвия"],"ly":["Libya","Ливия"],"ma":["Morocco","Марокко"],"mc":["Monaco","Монако"],"md":["Moldova","Молдова"],"me":["Montenegro","Черногория"],"mf":["Saint Martin","Сен-Мартен"],"mg":["Madagascar","Мадагаскар"],"mh":["Marshall Islands","Маршалловы Острова"],"mk":["North Macedonia","Северная Македония"],"ml":["Mali","Мали"],"mm":["Myanmar","Мьянма"],"mn":["Mongolia","Монголия"],"mo":["Macao","Макао"],"mp":["Northern Mariana Islands","Северные Марианские острова"],"mq":["Martinique","Мартиника"],"mr":["Mauritania","Мавритания"],"ms":["Montserrat","Монтсеррат"],"mt":["Malta","Мальта"],"mu":["Mauritius","Маврикий"],"mv":["Maldives","Мальдивы"],"mw":["Malawi","Малави"],"mx":["Mexico","Мексика"],"my":["Malaysia","Малайзия"],"mz":["Mozambique","Мозамбик"],"na":["Namibia","Намибия"],"nc":["New Caledonia","Новая Каледония"],"ne":["Niger","Нигер"],"nf":["Norfolk Island","Остров Норфолк"],"ng":["Nigeria","Нигерия"],"ni":["Nicaragua","Никарагуа"],"nl":["Netherlands","Нидерланды"],"no":["Norway","Норвегия"],"np":["Nepal","Непал"],"nr":["Nauru","Науру"],"nu":["Niue","Ниуэ"],"nz":["New Zealand","Новая Зеландия"],"om":["Oman","Оман"],"pa":["Panama","Панама"],"pe":["Peru","Перу"],"pf":["French Polynesia","Французская Полинезия"],"pg":["Papua New Guinea","Папуа — Новая Гвинея"],"ph":["Philippines","Филиппины"],"pk":["Pakistan","Пакистан"],"pl":["Poland","Польша"],"pm":["Saint Pierre and Miquelon","Сен-Пьер и Микелон"],"pn":["Pitcairn Islands","Острова Питкэрн"],"pr":["Puerto Rico","Пуэрто-Рико"],"ps":["Palestine","Палестина"],"pt":["Portugal","Португалия"],"pw":["Palau","Палау"],"py":["Paraguay","Парагвай"],"qa":["Qatar","Катар"],"re":["Reunion","Реюньон"],"ro":["Romania","Румыния"],"rs":["Serbia","Сербия"],"ru":["Russia","Россия"],"rw":["Rwanda","Руанда"],"sa":["Saudi Arabia","Саудовская Аравия"],"sb":["Solomon Islands","Соломоновы Острова"],"sc":["Seychelles","Сейшельские Острова"],"sd":["Sudan","Судан"],"se":["Sweden","Швеция"],"sg":["Singapore","Сингапур"],"sh":["Saint Helena","Остров Святой Елены"],"si":["Slovenia","Словения"],"sj":["Svalbard and Jan Mayen","Шпицберген и Ян-Майен"],"sk":["Slovakia","Словакия"],"sl":["Sierra Leone","Сьерра-Леоне"],"sm":["San Marino","Сан-Марино"],"sn":["Senegal","Сенегал"],"so":["Somalia","Сомали"],"sr":["Suriname","Суринам"],"ss":["South Sudan","Южный Судан"],"st":["Sao Tome and Principe","Сан-Томе и Принсипи"],"sv":["El Salvador","Сальвадор"],"sx":["Sint Maarten","Синт-Мартен"],"sy":["Syria","Сирия"],"sz":["Eswatini","Эсватини"],"tc":["Turks and Caicos Islands","Теркс и Кайкос"],"td":["Chad","Чад"],"tf":["French Southern Territories","Французские Южные территории"],"tg":["Togo","Того"],"th":["Thailand","Таиланд"],"tj":["Tajikistan","Таджикистан"],"tk":["Tokelau","Токелау"],"tl":["Timor-Leste","Восточный Тимор"],"tm":["Turkmenistan","Туркмения"],"tn":["Tunisia","Тунис"],"to":["Tonga","Тонга"],"tr":["Turkey","Турция"],"tt":["Trinidad and Tobago","Тринидад и Тобаго"],"tv":["Tuvalu","Тувалу"],"tw":["Taiwan","Тайвань"],"tz":["Tanzania","Танзания"],"ua":["Ukraine","Украина"],"ug":["Uganda","Уганда"],"um":["U.S. Minor Outlying Islands","Внешние малые острова США"],"us":["United States","США"],"uy":["Uruguay","Уругвай"],"uz":["Uzbekistan","Узбекистан"],"va":["Vatican City","Ватикан"],"vc":["Saint Vincent and the Grenadines","Сент-Винсент и Гренадины"],"ve":["Venezuela","Венесуэла"],"vg":["British Virgin Islands","Британские Виргинские острова"],"vi":["U.S. Virgin Islands","Виргинские Острова (США)"],"vn":["Vietnam","Вьетнам"],"vu":["Vanuatu","Вануату"],"wf":["Wallis and Futuna","Уоллис и Футуна"],"ws":["Samoa","Самоа"],"ye":["Yemen","Йемен"],"yt":["Mayotte","Майотта"],"za":["South Africa","Южная Африка"],"zm":["Zambia","Замбия"],"zw":["Zimbabwe","Зимбабве"]},"y":{"adl":["au","Adelaide","Аделаида"],"akl":["nz","Auckland","Окленд"],"ams":["nl","Amsterdam","Амстердам"],"ath":["gr","Athens","Афины"],"atl":["us","Atlanta","Атланта"],"bcn":["es","Barcelona","Барселона"],"beg":["rs","Belgrade","Белград"],"ber":["de","Berlin","Берлин"],"bne":["au","Brisbane","Брисбен"],"bog":["co","Bogota","Богота"],"bos":["us","Boston","Бостон"],"bru":["be","Brussels","Брюссель"],"bud":["hu","Budapest","Будапешт"],"bue":["ar","Buenos Aires","Буэнос-Айрес"],"buh":["ro","Bucharest","Бухарест"],"chi":["us","Chicago","Чикаго"],"cph":["dk","Copenhagen","Копенгаген"],"dal":["us","Dallas","Даллас"],"den":["us","Denver","Денвер"],"dub":["ie","Dublin","Дублин"],"dus":["de","Dusseldorf","Дюссельдорф"],"dxb":["ae","Dubai","Дубай"],"edi":["gb","Edinburgh","Эдинбург"],"fra":["de","Frankfurt","Франкфурт"],"gla":["gb","Glasgow","Глазго"],"got":["se","Gothenburg","Гётеборг"],"gva":["ch","Geneva","Женева"],"ham":["de","Hamburg","Гамбург"],"hel":["fi","Helsinki","Хельсинки"],"hkg":["hk","Hong Kong","Гонконг"],"hou":["us","Houston","Хьюстон"],"iev":["ua","Kyiv","Киев"],"ist":["tr","Istanbul","Стамбул"],"jnb":["za","Johannesburg","Йоханнесбург"],"las":["us","Las Vegas","Лас-Вегас"],"lax":["us","Los Angeles","Лос-Анджелес"],"lis":["pt","Lisbon","Лиссабон"],"lju":["si","Ljubljana","Любляна"],"lon":["gb","London","Лондон"],"lux":["lu","Luxembourg","Люксембург"],"mad":["es","Madrid","Мадрид"],"man":["gb","Manchester","Манчестер"],"mel":["au","Melbourne","Мельбурн"],"mex":["mx","Mexico City","Мехико"],"mia":["us","Miami","Майами"],"mil":["it","Milan","Милан"],"mma":["se","Malmo","Мальмё"],"mrs":["fr","Marseille","Марсель"],"mtr":["ca","Montreal","Монреаль"],"muc":["de","Munich","Мюнхен"],"nue":["de","Nuremberg","Нюрнберг"],"nyc":["us","New York","Нью-Йорк"],"osa":["jp","Osaka","Осака"],"osl":["no","Oslo","Осло"],"par":["fr","Paris","Париж"],"per":["au","Perth","Перт"],"phx":["us","Phoenix","Финикс"],"prg":["cz","Prague","Прага"],"rix":["lv","Riga","Рига"],"rom":["it","Rome","Рим"],"rtm":["nl","Rotterdam","Роттердам"],"sao":["br","Sao Paulo","Сан-Паулу"],"scl":["cl","Santiago","Сантьяго"],"sea":["us","Seattle","Сиэтл"],"seo":["kr","Seoul","Сеул"],"sfo":["us","San Francisco","Сан-Франциско"],"sin":["sg","Singapore","Сингапур"],"sjc":["us","San Jose","Сан-Хосе"],"slc":["us","Salt Lake City","Солт-Лейк-Сити"],"sof":["bg","Sofia","София"],"sto":["se","Stockholm","Стокгольм"],"syd":["au","Sydney","Сидней"],"tll":["ee","Tallinn","Таллин"],"tlv":["il","Tel Aviv","Тель-Авив"],"tor":["ca","Toronto","Торонто"],"tyo":["jp","Tokyo","Токио"],"van":["ca","Vancouver","Ванкувер"],"vie":["at","Vienna","Вена"],"vlc":["es","Valencia","Валенсия"],"vno":["lt","Vilnius","Вильнюс"],"was":["us","Washington","Вашингтон"],"waw":["pl","Warsaw","Варшава"],"zag":["hr","Zagreb","Загреб"],"zrh":["ch","Zurich","Цюрих"]}};
function srvLine(t,esc,P){
var ru=t(1,0)===1,i=ru?1:0;
var W=ru?{rdap:'по реестру',more:'и ещё ',no_ip:'IP не получен',no_country:'страна не определена'}:{rdap:'by registry',more:'and ',no_ip:'IP not resolved',no_country:'country unknown'};
var PR={openvpn:'OpenVPN',wireguard:'WireGuard'};
function v4(s){return typeof s==='string'&&/^(25[0-5]|2[0-4][0-9]|1[0-9][0-9]|[1-9]?[0-9])(\.(25[0-5]|2[0-4][0-9]|1[0-9][0-9]|[1-9]?[0-9])){3}$/.test(s)?s:null;}
function v6(s){if(typeof s!=='string')return null;var l=s.toLowerCase();return /^[0-9a-f:]{2,39}$/.test(l)&&l.split(':').length>=3&&l.indexOf(':::')<0?l:null;}
function sv(v){return typeof v==='string'&&v!==''?v:null;}
function parts(c,proto){
c=c&&typeof c==='object'?c:{};
var ip=v4(c.endpoint_ip)||v6(c.endpoint_ip),m=c.endpoint_more,src=c.place,cc=c.country,ok=/^[a-z]{2}$/.test(cc||'')&&['host','provider','rdap'].indexOf(src)>=0;
var more=ip&&typeof m==='number'&&m%1===0&&m>=0&&m<=64?m:0,city=ok&&/^[a-z]{3}$/.test(c.city||'')?c.city:null;
var name=sv(c.endpoint),loc=sv(c.location),gid=sv(c.profile),place=null,addr=null;
if(!ip&&name&&(v4(name)||v6(name))){ip=v4(name)||v6(name);more=0;}  // an older block: the endpoint is the address
if(ok&&P.c[cc])place=P.c[cc][i]+(src==='rdap'?' ('+W.rdap+')':city&&P.y[city]?', '+P.y[city][i+1]:'');
else if(name||ip)place=loc||W.no_country;  // GL's own text, else unknown
else if(loc)place=loc;
if(ip)addr=ip+(more?' '+W.more+more+(ru?'':' more'):'');else if(name)addr=W.no_ip;
return {proto:PR[proto]||null,place:place,addr:addr,gid:gid,host:name&&name!==ip?name:null};
}
function text(c,proto,host){
var p=parts(c,proto),out=[];
if(p.proto)out.push(p.proto);if(p.place)out.push(p.place);
if(p.addr)out.push(p.addr+(p.gid?' ('+p.gid+')':''));
else if(p.gid){if(out.length)out[out.length-1]+=' ('+p.gid+')';else out.push(p.gid);}
if(host&&p.host)out.push(p.host);
return out.length?out.join(' · '):'?';
}
function html(c,proto){
var p=parts(c,proto),out=[];
if(p.proto)out.push(esc(p.proto));if(p.place)out.push('<b>'+esc(p.place)+'</b>');
if(p.addr)out.push('<span class="mono">'+esc(p.addr)+'</span>');
var id=p.gid?' <span class="tiny mute mono" title="'+esc(t('внутренний номер GL, для диагностики','GL internal id, for diagnostics'))+'">('+esc(p.gid)+')</span>':'';
return out.join(' · ')+id+(p.host?' <span class="tiny mute">'+esc(p.host)+'</span>':'');
}
return {text:text,html:html,rdap:function(c){c=c||{};return c.place==='rdap'&&/^[a-z]{2}$/.test(c.country||'');}};
}

function lnCreate(c){
/* a12-108 UI audit: a code = code + numeric code + decoding (the page's codeFull); the bare link only when the page gives none */
function lcf(k){return (c.codeFull&&c.codeFull(k))||'<a class="code" href="#" data-act="code" data-code="'+esc(k)+'">'+esc(k)+'</a>';}
var t=c.t,esc=c.esc,SL=srvLine(t,esc,SRV_PLACES);  // the server display standard (ui/srvline.js, names of places.json)
var KIND={all:['весь трафик','all traffic'],targets:['только адреса и домены','only addresses and domains'],devices:['только устройства','only devices'],
vlan:['только VLAN (гостевая или другая сеть)','only a VLAN (guest or another network)'],mixed:['устройства и адреса','devices and addresses']};
var STATE={up:['работает','working'],down:['не работает','failed'],idle:['не подключён','not connected'],unknown:['нет свежих данных','no fresh data']};
function tr(p){return t(p[0],p[1]);}
function proto(p){return p==='wireguard'?'WireGuard':p==='openvpn'?'OpenVPN':esc(p||'?');}
function pct(pm){return pm==null?'—':(pm/10).toFixed(1).replace(/\.0$/,'')+' %';}
function ago(now,ts){var s=Math.max(0,Math.round(now-ts));return s<90?t(s+' с назад',s+' s ago'):s<5400?t(Math.round(s/60)+' мин назад',Math.round(s/60)+' min ago'):s<172800?t(Math.round(s/3600)+' ч назад',Math.round(s/3600)+' h ago'):t(Math.round(s/86400)+' дн. назад',Math.round(s/86400)+' days ago');}
function rule(l){
var r=l.rule;if(!r)return t('правило не прочитано (старая версия данных)','rule not read (older data)');
var w=tr(KIND[r.kind]||KIND.all);
if(r.kind==='targets')w+=' ('+r.to_count+')';else if(r.kind==='devices')w+=' ('+r.from_count+')';else if(r.kind==='mixed')w+=' ('+r.from_count+' / '+r.to_count+')';
return w;
}
function name(l){return l.purpose?esc(l.purpose):l.standard?t('Весь трафик (стандартная пара)','All traffic (standard pair)'):tr(KIND[(l.rule||{}).kind]||KIND.all).replace(/^./,function(x){return x.toUpperCase();});}
/* every server by the standard line (ui/srvline.js, owner 12.11.2026): protocol · country, city · real IP (GL id) */
function server(s,p){
var m=s.alive===true?(s.latency_ms!=null?s.latency_ms+' '+t('мс','ms')+' · ':'')+t('отвечает','answers'):s.alive===false?t('не отвечает','no answer'):t('не измерен','not measured');
if(s.stats&&s.stats.availability_pm!=null)m+=' · '+pct(s.stats.availability_pm);
return '<div class="ln-step'+(s.current?' cur':'')+'"><span class="n mono">'+s.order+'</span><span>'+SL.html(s,p.protocol)+(s.current?' · <b>'+t('текущий','current')+'</b>':'')+'</span><span class="m tiny mute">'+m+'</span></div>';
}
function step(p){
var role=p.role==='source'?t('основной пары','primary of the pair'):p.role==='target'?t('резерв пары','reserve of the pair'):'';
var head='<div class="small"><b>'+t('Протокол','Protocol')+' '+p.position+' · '+proto(p.protocol)+'</b> · '+t('туннель','tunnel')+' '+esc(String(p.tunnel_id))+
(p.interface?' <span class="mono tiny">'+esc(p.interface)+'</span>':'')+(role?' · '+role:'')+(p.provider?' · '+esc(p.provider):'')+' · '+tr(STATE[p.state]||STATE.unknown)+
(p.rule_enabled===false?' · '+t('правило выключено в GL','rule off in GL'):'')+(p.killswitch===false?' · '+t('без блокировки трафика без VPN','no block without VPN'):'')+'</div>';
var list=(p.servers||[]).map(function(x){return server(x,p);}).join('')||'<p class="tiny mute">'+t('Список серверов туннеля пуст.','The tunnel server list is empty.')+'</p>';
return head+list;
}
/* step 2: the reason line of each advice item (lanes.py advise / lanes.lua M.advise), one RU/EN source */
var LANE=null;  // the lane of the advice being written (advices): its servers give the standard line of a.to / a.from
function find(id,pos,lane){var out=null;((lane||LANE||{}).protocols||[]).forEach(function(p){if(pos==null||p.position===pos)(p.servers||[]).forEach(function(s){if(s.profile===id)out=SL.text(s,p.protocol);});});return out;}
function srv(a){var s=find(a.to,a.position);return '<b>'+esc(s||(a.to_location?a.to_location+' · '+a.to:a.to))+'</b>';}
function ms(v){return v==null?'?':v+' '+t('мс','ms');}
function pname(n,p){return t('протокол','protocol')+' '+n+' ('+proto(p)+')';}
function advice(a){
var r=a.reason,w;
if(r==='faster')w=t('перейти на сервер ','move to server ')+srv(a)+t(': он быстрее на 20 % и больше — ',': it is at least 20 % faster — ')+ms(a.to_ms)+t(' против ',' against ')+ms(a.from_ms)+t(' у текущего',' of the current one');
else if(r==='current-dead')w=t('перейти на сервер ','move to server ')+srv(a)+t(': текущий ',': the current ')+'<span class="mono">'+esc(find(a.from,a.position)||a.from||'?')+'</span>'+t(' не отвечает, этот отвечает (',' does not answer, this one answers (')+ms(a.to_ms)+')';
else if(r==='current-unmeasured')w=t('перейти на сервер ','move to server ')+srv(a)+t(': текущий в последнем раунде не измерен, этот отвечает (',': the current one was not measured in the last round, this one answers (')+ms(a.to_ms)+')';
else if(r==='no-current')w=t('перейти на сервер ','move to server ')+srv(a)+t(': текущего сервера туннеля нет в его списке GL, этот отвечает (',': the tunnel current server is not in its GL list, this one answers (')+ms(a.to_ms)+')';
else if(r==='protocol-blocked')w=pname(a.position,a.protocol)+t(' похоже заблокирован: не ответили '+a.dead+' сервера, ни один не отвечает; ',' looks blocked: '+a.dead+' servers did not answer, none answers; ')+pname(a.to_position,a.to_protocol)+t(' работает — помог бы переход на него',' works — moving to it would help');
else if(r==='protocol-failing')w=pname(a.position,a.protocol)+t(' сейчас не работает, ',' is failing now, ')+pname(a.to_position,a.to_protocol)+t(' работает — помог бы переход на него',' works — moving to it would help');
else if(r==='all-down')w=t('не работают все протоколы и ни один сервер не отвечает — скорее всего, нет интернета (WAN): ничего не менять, ждать','every protocol fails and no server answers — most likely no internet (WAN): change nothing, wait');
else w=esc(r||'?');
return '<p class="small"><span class="chip warn">'+t('Совет','Advice')+'</span> '+(a.level==='server'?pname(a.position,a.protocol)+': ':'')+w+'</p>';
}
function advices(l){
var list=Array.isArray(l.advice)?l.advice:[];
if(!list.length)return '<p class="tiny mute">'+t('Советов нет: текущие серверы в порядке.','No advice: the current servers are fine.')+'</p>';
LANE=l;var out=list.map(advice).join('');LANE=null;
return out+'<p class="tiny mute">'+(l.mode==='pair'?t('Эту полосу ведёт Auto сам; совет — только для сведения, ничего не выполняется.','Auto manages this lane itself; the advice is for information only, nothing is done.'):t('Только совет: эту полосу программа не ведёт (Auto ведёт только полосы из option lanes_auto).','Advice only: the program does not manage this lane (Auto manages only the lanes of option lanes_auto).'))+'</p>';
}
/* step 3: the dispatcher's decision for the ONE chosen lane (lane_dispatch.py / .lua); step 3b: Auto applies an
executable one inside its lock (pair_auto.lane_start), the last apply is status.lanes.apply */
var WHY={healthy:['протокол, который везёт трафик, работает','the carrying protocol works'],
wan:['упали все полосы или есть свежее событие интернета — это интернет (WAN), ничего не переключается','every lane is down or a fresh internet event — this is the internet (WAN), nothing is switched'],
'pair-busy':['ждёт очереди: сейчас переключает пара','waits its turn: the pair is switching now'],
'vendor-busy':['ждёт очереди: прошивка GL сама меняет туннель','waits its turn: the GL firmware is changing a tunnel'],
budget:['ждёт: общий лимит переключений роутера (3 за 15 минут) исчерпан','waits: the shared switch budget of the router (3 per 15 minutes) is used up'],
backoff:['ждёт паузы: прошлое изменение нельзя было проверить','waits for a pause: the last change could not be checked'],
blocked:['лучшего сервера нет: трафик полосы заблокирован правилом «без VPN — блок», мимо VPN он не идёт','no better server: the lane traffic is blocked by its kill switch, it does not go around the VPN'],
'no-killswitch':['не ведётся: у туннеля полосы нет блокировки трафика без VPN в GL','not managed: a tunnel of the lane has no GL kill switch'],
standard:['это полоса пары, её ведёт Auto','this is the pair lane, Auto manages it'],'not-found':['выбранная полоса не найдена','the chosen lane was not found'],
server:['меняет сервер внутри того же туннеля','changes the server inside the same tunnel'],
protocol:['переходит на протокол 2: меняется только порядок двух правил полосы, не фильтр','moves to protocol 2: only the order of the two lane rules changes, not the filter'],
'return':['возвращается на протокол 1: он стабильно работает (стабильная полоса — 15 минут, обычная — 5, быстрая — 2)','returns to protocol 1: it works stably (stable lane 15 minutes, normal 5, fast 2)'],
faster:['быстрая полоса: переходит на сервер быстрее на 20 % и больше, хотя текущий работает','fast lane: moves to a server at least 20 % faster although the current one works'],
confirming:['отказ подтверждается ещё на одном проходе','the failure is confirmed on one more pass'],
/* a12-65 (owner 21.11.2026): the dead-server repair of a lane (lane_dispatch.decide_repair), option lane_server_repair */
repair:['текущий сервер полосы мёртв (её проверка через туннель не проходит): ставит другой живой сервер того же туннеля и проверяет его','the current server of the lane is dead (its check through the tunnel fails): puts another live server of the same tunnel in and checks it'],
measuring:['ждёт свежего замера серверов этого туннеля (после начала отказа)','waits for a fresh measurement of this tunnel\'s servers (after the failure began)'],
'no-server':['живого сервера на замену нет (другие не отвечают, отвергнуты или в другой стране для «Строгой»)','no live server to replace it (the others do not answer, were rejected or are in another country for a Stable lane)'],
'no-spare':['в списке туннеля в GL один сервер — заменить нечем','the tunnel\'s GL list has one server only — nothing to replace it with'],
exhausted:['три сервера этого туннеля за час не заработали — замены остановлены на 1 ч или до восстановления полосы','three servers of this tunnel failed within an hour — replacements stop for 1 h or until the lane recovers'],
dwell:['сервер этого туннеля менялся меньше 2 минут назад — ждёт','this tunnel\'s server changed less than 2 minutes ago — waits'],
limit:['предел 4 смены сервера в час для туннеля исчерпан','the limit of 4 server changes per hour of the tunnel is used up'],
country:['стабильная полоса: у протокола 2 сервер другой страны — переход не выполняется','stable lane: protocol 2 has a server in another country — no jump'],
'lane-queued':['ждёт очереди: сейчас применяется другая полоса (по одной за раз: стабильные первыми)','waits its turn: another lane applies now (one at a time, stable lanes first)'],
'apply-pending':['ждёт: предыдущее изменение полосы ещё проверяется или требует владельца','waits: the previous lane change is still being checked or needs the owner'],
'free-route':['свободный маршрут: свои серверы недоступны — сервер из общего списка протокола, внутри туннеля полосы','free route: own servers unavailable — a server of the shared list of the protocol, inside the lane tunnel']};
/* a12-19: the free route level 2 decision (lane_free.borrow, status.lanes.borrow) is shown only: FREE-ROUTE-L2-PENDING */
function borrowLine(B,id){if(!B||typeof B!=='object')return '';var b=B.borrow;
if(b&&b.lane===id)return '<p class="small"><span class="chip">'+t('Свободный маршрут 2','Free route 2')+'</span> '+t('взял бы туннель ','would borrow the tunnel ')+esc(String(b.donor_tunnel))+t(' полосы ',' of lane ')+esc(String(b.donor))+' · <a class="code" href="#" data-act="code" data-code="'+esc(B.applied||'FREE-ROUTE-L2-PENDING')+'">'+esc((c.codeText?c.codeText(B.applied||'FREE-ROUTE-L2-PENDING'):'')||B.applied||'FREE-ROUTE-L2-PENDING')+'</a> '+t('(в этой версии не выполняется)','(not applied in this version)')+'</p>';
var w=(B.blocked||[]).filter(function(x){return x&&x.lane===id;})[0];
return w?'<p class="small"><span class="chip">'+t('Свободный маршрут 2','Free route 2')+'</span> <a class="code" href="#" data-act="code" data-code="'+esc(w.code)+'">'+esc((c.codeText?c.codeText(w.code):'')||w.code)+'</a></p>':'';}
var PHASE={DONE:['выполнено и проверено','done and verified'],'ROLLED-BACK':['не прошло проверку — возвращено как было','failed its check — put back as it was'],
FAILED:['откат не удался — нужен владелец','the rollback failed — the owner is needed'],REFUSED:['отказ: правила GL уже другие','refused: the GL rules changed meanwhile'],
APPLYING:['применяется','applying'],VERIFYING:['проверяется через туннель','being checked through the tunnel'],'ROLLING-BACK':['возвращается','being put back']};
var NOTE={'PAIR-LANE-ABORTED-BY-OWNER':['проверку прервала команда владельца (например, Stop), изменение возвращено за несколько секунд','an owner command (e.g. Stop) interrupted the check, the change was put back within seconds'],
'PAIR-LANE-PROFILE-UNKNOWN':['туннеля полосы нет в списке профилей Auto, проверить его нельзя — повтор с паузой','the lane tunnel is not in the profile list of Auto, it cannot be checked — retried after a pause'],
'PAIR-LANE-NOT-ONE-LANE':['у двух туннелей разные правила маршрута','the two tunnels have different routing rules'],'PAIR-LANE-STALE':['сервер уже сменился, решение устарело','the server changed meanwhile, the decision is out of date'],
'PAIR-LANE-REBIND-FAILED':['в это время была чужая правка, она не принята','an outside edit happened meanwhile, it is not adopted'],
'LANE-SERVER-REPAIR-FAILED':['новый сервер не прошёл проверку полосы за 60 с — прежний возвращается, этот 30 мин не выбирается','the new server did not pass the lane check within 60 s — the previous one comes back, this one is skipped for 30 min'],
'WG-SERVER-NO-HANDSHAKE':['новый сервер WireGuard не ответил за 20 с — прежний возвращается, этот 30 мин не выбирается','the new WireGuard server did not answer within 20 s — the previous one comes back, this one is skipped for 30 min']};
var CHAR={stable:['стабильная','stable'],normal:['обычная','normal'],fast:['быстрая','fast']};
function dispatchLine(l,d){
if(Array.isArray(DISPATCHES))d=DISPATCHES.filter(function(x){return x&&x.lane_id===l.lane_id;})[0]||d;
if(!d||d.lane_id!==l.lane_id)return '';
var w=WHY[d.reason]||[d.reason||'?',d.reason||'?'];
var to=d.action==='server'&&d.to?' → <span class="mono">'+esc(find(d.to,null,l)||d.to)+'</span>':'';
var why=APPLY&&NOTE[APPLY.note]?' — '+tr(NOTE[APPLY.note]):'',again=APPLY&&typeof APPLY.retry_after==='number'?' '+t('Следующая попытка не раньше чем через','Next try in no less than')+' '+Math.max(1,Math.ceil((APPLY.retry_after-Date.now()/1000)/60))+' '+t('мин','min')+'.':'';
var code=APPLY&&typeof APPLY.code==='string'&&/^[A-Z0-9-]{3,48}$/.test(APPLY.code)?' <a class="code" href="#" data-act="code" data-code="'+esc(APPLY.code)+'">'+esc(APPLY.code)+'</a>':'';
var ap=APPLY&&APPLY.lane_id===l.lane_id&&PHASE[APPLY.phase]?'<p class="tiny mute">'+t('Последнее изменение','Last change')+': '+tr(PHASE[APPLY.phase])+why+(APPLY.note&&/^PAIR-LANE-/.test(APPLY.note)?' (<span class="mono">'+esc(APPLY.note)+'</span>)':'')+code+again+'</p>':'';
var ch=d.character&&CHAR[d.character]?' <span class="chip">'+tr(CHAR[d.character])+'</span>':'';
var cc=d.country_change&&d.country_change.from&&d.country_change.to?' · <b>'+esc(d.country_change.from+' → '+d.country_change.to)+'</b> <a class="code" href="#" data-act="code" data-code="LANE-COUNTRY-CHANGED">LANE-COUNTRY-CHANGED</a>':'';
var rc=d.reason==='repair'?' <a class="code" href="#" data-act="code" data-code="LANE-SERVER-REPAIR">LANE-SERVER-REPAIR</a>':'';
return '<p class="small"><span class="chip acc">'+t('Диспетчер','Dispatcher')+'</span>'+ch+' '+tr(w)+to+cc+rc+(d.queued?' ('+esc(d.queued)+')':'')+'</p>'+ap+borrowLine(BORROW,l.lane_id);
}
/* a12-65: the dead-server repair is off, the lane's current server is dead and another one answers: advice only, with its code */
function repairOff(l){
if(REPAIR_ON||!Array.isArray(l.advice)||l.mode==='pair')return '';
var dead=l.advice.some(function(a){return a&&a.level==='server'&&a.reason==='current-dead';});
return dead?'<p class="tiny mute">'+t('Замена сервера полосы, не проходящего проверку, выключена — показан только совет','Replacing a lane server that fails its checks is off — advice only')+' · <a class="code" href="#" data-act="code" data-code="LANE-SERVER-REPAIR-OFF">LANE-SERVER-REPAIR-OFF</a></p>':'';
}
function stats(l){
var s=l.stats||{},e=s.errors||{},out=[t('Доступность','Availability')+': '+pct(s.availability_pm),t('смен сервера','server changes')+': '+(s.server_changes||0)];
if(s.switches)out.push(t('переключения за 7 дней','switches, 7 days')+': '+t('сервер','server')+' '+s.switches.server+', '+t('протокол','protocol')+' '+s.switches.protocol);
if(s.minutes_without_vpn!=null)out.push(t('за 24 ч без VPN','24 h without VPN')+': '+s.minutes_without_vpn+' '+t('мин','min')+', '+t('на резерве','on the reserve')+': '+s.minutes_on_reserve+' '+t('мин','min'));
out.push(t('ошибки по ступеням','errors by level')+': '+t('сервер','server')+' '+(e.server||0)+(e.protocol!=null?', '+t('протокол','protocol')+' '+e.protocol:'')+(e.lane!=null?', '+t('вся полоса','whole lane')+' '+e.lane:''));
return '<p class="tiny mute">'+out.join(' · ')+'</p>';
}
function card(l,now){
var cur=null;(l.protocols||[]).some(function(p){return (p.servers||[]).some(function(s){if(s.current&&p.state==='up'){cur=[p,s];return true;}return false;});});
var tag=l.mode==='pair'?'<span class="chip acc">'+t('ведёт Auto (пара)','managed by Auto (pair)')+'</span>':'<span class="chip">'+t('только наблюдение','observe only')+'</span>';
var ev=l.last_event?t('Последнее событие','Last event')+': <span class="mono">'+esc(l.last_event.code)+'</span>, '+ago(now,l.last_event.time):t('Событий по этой полосе нет.','No events for this lane.');
var id='<div class="ln-id"><div class="row"><i class="lamp '+(({g:1,y:1,r:1,n:1})[l.lamp]?l.lamp:'n')+'" role="img" aria-label="'+esc(t('лампа полосы','lane lamp'))+'"></i><h3>'+name(l)+'</h3>'+tag+'</div>'+
'<p class="small">'+t('Полоса','Lane')+' '+esc(String(l.lane_id))+' · <b>'+rule(l)+'</b></p>'+
'<p class="small">'+t('Сейчас','Now')+': '+(cur?esc(SL.text(cur[1],cur[0].protocol)):t('нет работающего сервера','no working server'))+'</p>'+
'<p class="tiny mute">'+ev+'</p>'+stats(l)+advices(l)+dispatchLine(l,DISPATCH)+repairOff(l)+'</div>';
return '<article class="card ln-lane">'+id+'<div class="ln-chain">'+(l.protocols||[]).map(step).join('')+'</div></article>';
}
var DISPATCH=null,APPLY=null,DISPATCHES=null,BORROW=null,REPAIR_ON=true;
/* a12-65 (owner 21.11.2026): the switch «Заменять мёртвый сервер внутри полосы» (option lane_server_repair, absent = on), saved
at once by setup_response {metric, lane_server_repair} (the same write as the Settings switch) */
function repairBlock(a){
var s=((a&&a.inv)||{}).settings||{};REPAIR_ON=s.lane_server_repair!==false;
return '<div class="card"><p class="row"><b>'+t('Заменять сервер полосы, который не проходит проверку','Replace a lane server that fails its checks')+'</b> <span class="chip'+(REPAIR_ON?' acc':'')+'">'+(REPAIR_ON?t('вкл.','on'):t('выкл.','off'))+'</span> '+
'<button class="btn sm" data-act="lanes" data-v="'+(REPAIR_ON?'rep0':'rep1')+'">'+(REPAIR_ON?t('Выключить','Turn off'):t('Включить','Turn on'))+'</button></p>'+
'<p class="tiny mute">'+t('Если собственная проверка полосы (DNS и HTTPS через её туннель) дважды подряд не проходит на текущем сервере, Auto ставит в этот же туннель другой живой сервер из его списка в GL (тот же протокол; сначала та же страна; для полосы «Строгая» — только та же страна) и проверяет его. То же делается с запасным протоколом полосы, который сейчас не везёт трафик (например, OpenVPN-член полосы, пока её везёт WireGuard): если его проверка не проходит или он шлёт, но ничего не получает (TUNNEL-DATA-SILENT), Auto меняет сервер внутри ЕГО туннеля по тем же правилам, не трогая несущий протокол и пару; если несущий протокол тоже упал, первым чинится он. Не заработал за 60 с — возвращает прежний и 30 мин этот сервер не берёт. Порядок перебора (золотое правило): СНАЧАЛА все серверы этого же туннеля по очереди, ТОЛЬКО ПОТОМ другой протокол или канал. Какой сервер следующий, решает настройка «Порядок серверов при отказе» (server_order; Настройки › Система › Экспертные настройки продукта › Детектор и датчики, рядом с «Отказал сервер: сначала все серверы канала»): «самые быстрые» (по умолчанию) — следующий ЖИВОЙ сервер с наименьшей задержкой; «по списку GL» — сервер ПОСЛЕ отказавшего в списке GL (№1, №2, №3 ...), в конце списка по кругу, задержка порядок не меняет. Настройка действует одинаково в ремонте полосы, у полос «Auto для полос» (при «по списку» их собственный совет по задержке при отказе сервера не используется) и в паре (основной и резерв). При «по списку» Auto не пересортировывает список GL туннелей по задержке. Признак «жив» у кандидата WireGuard — ответ на ping, а не рукопожатие (на стенде все 10 серверов полосы были «живы», а 5 из 7 при прямой проверке не отвечали рукопожатием), поэтому он пробу НЕ заменяет: каждый сервер WireGuard перед сменой проверяется пробным рукопожатием (отдельный временный интерфейс без маршрутов, трафик полосы не затрагивается; нет ответа — сервер отвергается и берётся следующий), без пробы ставится только сервер с подтверждённым рукопожатием не старше 3 мин; порядок перебора от признака «жив» не зависит (при «самых быстрых» живые идут раньше непроверенных, при «по списку» — по списку); заведомо мёртвый, отвергнутый и сервер того же хоста пропускаются. Неудачный сервер не задерживает следующий. Когда живых и непроверенных серверов не осталось, полоса показывает код SERVER-DEAD-NO-ALTERNATIVE (VPN-SRV-059, 005-010-059: «в канале нет живых серверов»), один раз за период пишет строку в журнал и ждёт; переход на протокол 2 происходит только у полосы «Auto для полос», если её характер это разрешает (стабильная — только при той же стране). У OpenVPN пробного сеанса нет (лимит провайдера на сеансы). Устаревший номер в lanes_auto (такой полосы больше нет) игнорируется и показывается кодом LANE-AUTO-NOT-FOUND. Не больше 4 смен в час на туннель — только для смены на лучший сервер; ремонт ОТКАЗАВШЕЙ полосы перебирает все серверы канала без ограничений, как GL. Каналы «основной/резерв», которые везут весь трафик, не трогаются никогда. Работает, пока включены Auto и полосы.',
'If a lane\'s own check (DNS and HTTPS through its tunnel) fails twice in a row on its current server, Auto puts another live server from the same GL tunnel list into that tunnel (same protocol; same country first; a "Stable" lane: same country only) and checks it. The same is done for the standby protocol of the lane that does not carry the traffic now (for example the OpenVPN member of a lane carried by WireGuard): if its check fails or it sends but receives nothing (TUNNEL-DATA-SILENT), Auto changes the server inside ITS own tunnel by the same rules without touching the carrying protocol or the pair; if the carrying protocol has failed too, it is repaired first. If it does not work within 60 s the previous server comes back and the failed one is skipped for 30 min. Order (the golden rule): FIRST every server of the same tunnel in turn, ONLY THEN another protocol or channel. Which server is next is set by the setting «Order of servers when one fails» (server_order; Settings › System › Expert settings of the product › Detector and sensors, next to «A failed server: first all servers of the channel»): «fastest» (default) - the next LIVE server with the lowest latency; «by the GL list» - the server AFTER the failed one in the GL list (No.1, No.2, No.3 ...), wrapping round at the end, latency never changes the order. The setting works the same in the repair of a lane, in the lanes of Auto for lanes (with «by the GL list» their own latency advice is not used when a server fails) and in the pair (primary and reserve). With «by the GL list» Auto does not re-sort the GL list of the tunnels by latency. The «alive» mark of a WireGuard candidate is the answer to a ping, not a handshake (on the stand all 10 servers of a lane were «alive» while 5 of 7 gave no handshake in a direct test), so it does NOT replace the probe: every WireGuard server is probed with a test handshake before the move (a separate temporary interface without routes, the lane traffic is not touched; no answer - the server is rejected and the next one is taken); only a server with a confirmed handshake not older than 3 min is applied without a probe; the order of the walk does not depend on «alive» (with «fastest» live ones go before unchecked ones, with «by the GL list» the list order); a known-dead one, a rejected one and a server of the same host are skipped. A failed server does not delay the next one. When no live or unchecked server is left the lane shows the code SERVER-DEAD-NO-ALTERNATIVE (VPN-SRV-059, 005-010-059: no live server in the channel), writes one line to the log per episode, and waits; the jump to protocol 2 happens only for a lane in «Auto for lanes» and only if its character allows it (Stable: the same country only). OpenVPN has no probe session (the provider limits sessions). A stale number in lanes_auto (no such lane any more) is ignored and shown with the code LANE-AUTO-NOT-FOUND. At most 4 changes per hour per tunnel. The primary/reserve channels that carry all traffic are never touched. Works while Auto and lanes are on.')+'</p></div>';
}
function saveRepair(a,on){
var s=((a&&a.inv)||{}).settings||{};
return c.rpcCall('setup_response',['metric','lane_server_repair'])(s.response_metric||'icmp-1.1.1.1',on).then(function(r){
if(r&&r.saved===true){s.lane_server_repair=on;return true;}
c.modal({title:t('Полосы','Lanes'),body:'<p>'+lcf((r&&r.code)||'SETUP-SAVE-FAILED')+'</p>'});return false;
},function(){c.modal({title:t('Полосы','Lanes'),body:'<p>'+lcf('SETUP-SAVE-UNCONFIRMED')+'</p>'});return false;});
}
function html(a){
var st=(a&&a.st)||{},L=st.lanes,now=Number(st.server_time||st.time||Date.now()/1000);
var head='<p class="small">'+t('Просмотр и советы. Программа сама собрала лестницы из туннелей GL: туннели с одинаковым правилом маршрута — одна полоса, WireGuard — протокол 1, OpenVPN — протокол 2, серверы — по замеру. Auto ведёт стандартную пару и, только по настройке эксперта, одну выбранную дополнительную полосу; остальные полосы показаны и ничего не переключают. Советы («лучше перейти на сервер X», «протокол 1 похоже заблокирован») показываются. Фильтр правила маршрута программа никогда не меняет.',
'View and advice. The program built the ladders from the GL tunnels itself: tunnels with the same routing rule form one lane, WireGuard is protocol 1, OpenVPN protocol 2, servers by measurement. Auto manages the standard pair and, only with the expert setting, one chosen extra lane; the other lanes are shown and switch nothing. Advice ("better move to server X", "protocol 1 looks blocked") is shown. The program never changes the filter of a routing rule.')+'</p>';
if(!L||!Array.isArray(L.lanes))return head+'<p role="status">'+t('Данных о полосах ещё нет: роутер читает туннели GL при проверке серверов (до 10 минут после запуска мониторинга).','No lane data yet: the router reads the GL tunnels at its server check (up to 10 minutes after the monitor starts).')+'</p>';
var exp='<p class="tiny mute">'+t('Расширенный режим «Полосы» (настройка эксперта): ','Advanced "Lanes" mode (expert setting): ')+(L.enabled?t('включён — Auto ведёт выбранные полосы (option lanes_auto, характер — option lanes_character)','on — Auto manages the chosen lanes (option lanes_auto, character: option lanes_character)'):t('выключен','off'))+
' · '+t('наблюдаемых полос','observed lanes')+': '+(L.observed||0)+' · '+t('советов','advice')+': '+(L.advice||0)+(L.internet_events?' · '+t('событий интернета (WAN)','internet (WAN) events')+': '+L.internet_events:'')+'</p>';
DISPATCH=L.dispatch||null;APPLY=L.apply||null;DISPATCHES=Array.isArray(L.dispatches)?L.dispatches:null;BORROW=L.borrow||null;
if(DISPATCH&&DISPATCH.reason!=='off')exp+='<p class="tiny mute">'+t('Auto для дополнительных полос, сейчас первая в очереди ','Auto for the extra lanes, first in turn now ')+esc(String(DISPATCH.lane_id))+t(': решение выполняет Auto внутри своего замка, с проверкой через туннель и откатом; фильтр правил не меняется.',': Auto applies the decision inside its lock, checked through the tunnel, rolled back on failure; the rule filter never changes.')+'</p>';
return head+exp+repairBlock(a)+(L.lanes.map(function(l){return card(l,now);}).join('')||'<p>'+t('Туннели GL не найдены.','No GL tunnels found.')+'</p>');
}
/* a12-18: the wizard «Архитектура полос» and the page «Многополосный режим» (ui/lanewiz.js, the same module); a.lv is the
button's data-v (w = wizard, s = statistics), set by the main page's action «lanes» */
var LW=lwCreate(c,SL,{rule:rule,name:name,proto:proto,tr:tr,borrow:function(B,id){return borrowLine(B,id);}});
function open(a){var v=a&&a.lv;if(a)a.lv='';
if(v==='w')return LW.wizard(a);if(v==='s')return LW.stats(a);
if(v==='rep0'||v==='rep1')return saveRepair(a,v==='rep1').then(function(){return open(a);});
c.modal({title:t('Полосы','Lanes'),wide:true,body:'<p class="row"><button class="btn sm acc" data-act="lanes" data-v="w">'+t('Мастер «Архитектура полос»','Wizard «Lane architecture»')+'</button> <button class="btn sm" data-act="lanes" data-v="s">'+t('Многополосный режим: статистика','Multi-lane mode: statistics')+'</button></p>'+html(a)});}
return {open:open,html:html,invite:LW.invite,wizard:LW.wizard,stats:LW.stats,lw:LW,borrowLine:borrowLine};
}

function lwCreate(c,SL,K){
/* a12-108 UI audit: a code = code + numeric code + decoding (the page's codeFull); the bare link only when the page gives none */
function lcf(k){return (c.codeFull&&c.codeFull(k))||'<a class="code" href="#" data-act="code" data-code="'+esc(k)+'">'+esc(k)+'</a>';}
var t=c.t,esc=c.esc,tr=K.tr;
var CH=[['stable','Стабильный','Stable','банк, госуслуги: держит свою страну','bank, state services: keeps its country'],
['normal','Обычный','Normal','обычные сайты','ordinary sites'],['fast','Быстрый','Fast','видео, игры: быстрее важнее страны','video, games: speed over the country']];
var FR=[['По правилам','By the rules','серверы цепочки полосы, та же страна','the servers of the lane chain, the same country'],
['Любая страна','Any country','любой сервер того же протокола из всех профилей GL (только сервер внутри туннеля)','any server of the same protocol from all GL profiles (only the server inside the tunnel)'],
['Любой туннель','Any tunnel','если оба протокола полосы мертвы — временно через рабочий туннель другой полосы (фильтр правила не меняется)','if both protocols of the lane are dead — temporarily through a working tunnel of another lane (the rule filter never changes)']];
var LAMP={g:'var(--ok,#22a34a)',y:'#e3a50b',r:'var(--bad,#d23b3b)',n:'var(--muted,#8a95a1)'};
var KEY='homensai-vpn-lanes-invite';
function store(k,v){try{if(v===undefined)return window.localStorage.getItem(k);window.localStorage.setItem(k,v);}catch(e){}return null;}
function lanesOf(a){var L=((a&&a.st)||{}).lanes;return L&&Array.isArray(L.lanes)?L:null;}
function cfgOf(a,id){var s=((a&&a.inv)||{}).settings||{},list=Array.isArray(s.lanes_config)?s.lanes_config:[],x=list.filter(function(r){return r&&r.lane_id===id;})[0]||{};
var ch='normal';String(s.lanes_character||'').split(' ').forEach(function(w){var p=w.split(':');if(+p[0]===id&&CH.some(function(c){return c[0]===p[1];}))ch=p[1];});
return {purpose:typeof x.purpose==='string'?x.purpose:'',character:ch,free_route:[0,1,2].indexOf(x.free_route)>=0?x.free_route:0,check_url:typeof x.check_url==='string'?x.check_url:'',priority:Number.isInteger(x.priority)?x.priority:5,confirm:false};}
function glUrl(){var a=typeof document!=='undefined'&&document.querySelector&&document.querySelector('a[data-act=glvpn]');
if(a&&a.href&&!/#$/.test(a.href))return a.href;try{var u=new URL(window.location.href);return /^(localhost|127\.0\.0\.1|\[::1\])$/.test(u.hostname)?'':u.origin+'/#/vpndashboard';}catch(e){return '';}}
function fsOf(a,id){var L=lanesOf(a);return L&&Array.isArray(L.audit)?L.audit.filter(function(f){return f&&f.lane===id;}):[];}
function finding(f){var red=f.severity==='red';
return '<div class="lw-f '+(red?'lw-red':'lw-yel')+'" role="note"><b>'+(red?t('Красный','Red'):t('Жёлтый','Yellow'))+'</b> · <a class="code" href="#" data-act="code" data-code="'+esc(f.code)+'">'+esc(f.code)+'</a><br>'+
esc(t(f.detail_ru,f.detail_en))+'<br><span class="small">'+esc(t('Как устранить: ','How to fix: ')+t(f.fix_ru,f.fix_en))+'</span></div>';}

/* ---------------- the metro diagram ----------------
d={line:[[ru,en,sub]...] main stations, branch:{from:i,st:[[ru,en,sub]...],bad:bool,label:[ru,en]}|null,
steps:[[station ('m3' | 'b1'), lamp g|y|r, ru, en]...]} -> an SVG + stepper; one player per diagram. */
var CSS='.lw-m{display:grid;gap:8px;margin:8px 0}.lw-m svg{width:100%;height:auto;display:block}.lw-m text{font-family:inherit}'+
'.lw-st{cursor:pointer}.lw-st:focus-visible,.lw-sp li:focus-visible,.lw-pp button:focus-visible{outline:2px solid var(--accent,#0b63c8);outline-offset:2px}'+
'.lw-hd{display:flex;gap:8px;align-items:center;flex-wrap:wrap}.lw-now{font-size:13px;font-weight:600;border-radius:999px;padding:2px 12px;background:var(--pill,#f1f4f8)}'+
'.lw-pp{display:inline-flex;gap:4px;margin-left:auto}.lw-pp button{width:30px;height:30px;border-radius:8px;border:1px solid var(--line,#e3e7ec);background:var(--card,#fff);color:var(--fg,#17202b);cursor:pointer}'+
'.lw-pp button[aria-pressed=true]{background:var(--accent,#0b63c8);color:#fff}'+
'.lw-sp{display:flex;flex-wrap:wrap;gap:6px;margin:0;padding:0;list-style:none}.lw-sp li{font-size:12px;border:1px solid var(--line,#e3e7ec);border-radius:999px;padding:2px 10px;cursor:pointer}'+
'.lw-sp li.lw-on,.lw-now.lw-g,.lw-now.lw-y,.lw-now.lw-r{color:#fff;border-color:transparent}.lw-g{background:#22a34a}.lw-y{background:#e3a50b}.lw-r{background:#d23b3b}'+
'.lw-f{border-radius:8px;padding:8px 10px;margin:6px 0;border:1px solid}.lw-red{border-color:#d23b3b;background:rgba(210,59,59,.10)}.lw-yel{border-color:#e3a50b;background:rgba(227,165,11,.12)}'+
'.lw-nav{display:flex;gap:8px;flex-wrap:wrap;margin-top:10px}.lw-steps{display:flex;gap:6px;flex-wrap:wrap;margin-bottom:8px}.lw-steps span{font-size:12px;border-radius:999px;padding:2px 10px;border:1px solid var(--line,#e3e7ec)}'+
'.lw-steps span.lw-cur{background:var(--accent,#0b63c8);color:#fff;border-color:transparent}.lw-lane{border:1px solid var(--line,#e3e7ec);border-radius:12px;padding:10px 12px;margin:8px 0}'+
'.lw-inv{display:flex;gap:8px;align-items:center;flex-wrap:wrap}.lw-tbl td,.lw-tbl th{padding:3px 8px;text-align:left}'+
'@media (prefers-reduced-motion:reduce){.lw-m *{transition:none!important}}';
function install(){if(typeof document==='undefined'||!document.getElementById||document.getElementById('lw-css'))return;var s=document.createElement('style');s.id='lw-css';s.appendChild(document.createTextNode(CSS));(document.head||document.body).appendChild(s);}
var X0=40,W=700,YM=46,YB=112;
function pos(d,id){var b=id.charAt(0)==='b',i=+id.slice(1),n=d.line.length,dx=n>1?W/(n-1):0;
if(!b)return {x:X0+i*dx,y:YM};var bs=d.branch,bn=bs.st.length,x0=X0+bs.from*dx,step=bn>0?Math.max(60,(X0+W-x0)/(bn+0.001)):60;return {x:Math.min(X0+W,x0+(i+0.6)*step),y:YB};}
function tx(x,y,s,a){return '<text x="'+Math.round(x)+'" y="'+Math.round(y)+'" font-size="'+((a&&a.fs)||11)+'" text-anchor="middle" fill="'+((a&&a.fill)||'var(--muted,#5b6672)')+'"'+(a&&a.b?' font-weight="700"':'')+'>'+esc(s)+'</text>';}
function svg(d,k){
var h='<svg viewBox="0 0 780 '+(d.branch?170:100)+'" role="img" aria-label="'+esc(tr(d.title))+'">',i,p,q,n=d.line.length;
h+='<line x1="'+X0+'" y1="'+YM+'" x2="'+(X0+(n>1?W:0))+'" y2="'+YM+'" stroke="var(--pri,#0b63c8)" stroke-width="8" stroke-linecap="round"/>';
if(d.branch){var b=d.branch,o=pos(d,'m'+b.from),e=pos(d,'b'+(b.st.length-1));
h+='<path d="M'+Math.round(o.x)+' '+YM+' C'+Math.round(o.x+30)+' '+YM+' '+Math.round(o.x+10)+' '+YB+' '+Math.round(o.x+50)+' '+YB+' H'+Math.round(e.x)+'" fill="none" stroke="'+(b.bad?'#d23b3b':'var(--res,#d98a0b)')+'" stroke-width="'+(b.bad?4:8)+'"'+(b.bad?' stroke-dasharray="8 6"':'')+' stroke-linecap="round"/>';
if(b.label)h+=tx(e.x-40,YB+34,tr(b.label),{fill:b.bad?'#d23b3b':'var(--muted,#5b6672)'});}
var all=d.line.map(function(s,i){return ['m'+i,s];}).concat(d.branch?d.branch.st.map(function(s,i){return ['b'+i,s];}):[]);
var idx={};d.steps.forEach(function(s,j){if(idx[s[0]]===undefined)idx[s[0]]=j;});
all.forEach(function(a){p=pos(d,a[0]);var j=idx[a[0]],on=j!==undefined&&j<=k,cur=j!==undefined&&d.steps[k][0]===a[0],col=cur?LAMP[d.steps[k][1]]:on?'var(--fg,#17202b)':'var(--card,#fff)';
h+='<g class="lw-st" role="button" tabindex="0" data-lw-st="'+(j===undefined?-1:j)+'" aria-label="'+esc(tr(a[1]))+'"><circle cx="'+Math.round(p.x)+'" cy="'+p.y+'" r="'+(cur?13:11)+'" fill="'+col+'" stroke="var(--fg,#17202b)" stroke-width="3"'+(a[1][3]?' stroke-dasharray="4 3"':'')+'/>'+
(j!==undefined?tx(p.x,p.y+4,String(j+1),{fill:on?'var(--card,#fff)':'var(--fg,#17202b)',b:1}):'')+'</g>'+tx(p.x,p.y+(a[0].charAt(0)==='b'?32:-20),tr(a[1]),{fill:a[1][3]?'#d23b3b':'var(--fg,#17202b)',fs:11})+(a[1][2]?tx(p.x,p.y+(a[0].charAt(0)==='b'?45:30),a[1][2],{fs:10}):'');});
q=pos(d,d.steps[k][0]);h+='<circle class="lw-dot" r="7" cx="'+Math.round(q.x)+'" cy="'+q.y+'" fill="'+LAMP[d.steps[k][1]]+'" stroke="#fff" stroke-width="2.5"/>';
return h+'</svg>';}
function metro(d,k,playing){
var s=d.steps[k],lc='lw-'+s[1];
return '<div class="lw-m" data-lw-m><div class="lw-hd"><b>'+esc(tr(d.title))+'</b><span class="lw-now '+lc+'">'+esc((k+1)+' · '+t(s[2],s[3]))+'</span>'+
'<span class="lw-pp"><button type="button" data-lw-play aria-label="'+esc(t('Старт','Start'))+'" aria-pressed="'+(playing?'true':'false')+'">▶</button><button type="button" data-lw-stop aria-label="'+esc(t('Стоп','Stop'))+'" aria-pressed="'+(playing?'false':'true')+'">■</button></span></div>'+
svg(d,k)+'<ol class="lw-sp">'+d.steps.map(function(x,j){return '<li tabindex="0" data-lw-st="'+j+'"'+(j===k?' class="lw-on lw-'+x[1]+'"':'')+'>'+esc((j+1)+' · '+t(x[2],x[3]))+'</li>';}).join('')+'</ol></div>';}
function reduced(){try{return !!(window.matchMedia&&window.matchMedia('(prefers-reduced-motion: reduce)').matches);}catch(e){return false;}}
/* one player for the diagram of the open step: ▶ runs the steps (1.6 s each, a pause at the end), ■ or a click stops */
function player(host,d){
var st={k:reduced()?d.steps.length-1:0,on:!reduced()},timer=null;
function paint(){var m=host.querySelector('[data-lw-m]');if(!m)return stop();m.outerHTML=metro(d,st.k,st.on);}
function stop(){if(timer){clearInterval(timer);timer=null;}}
function run(){stop();if(!st.on)return;timer=setInterval(function(){if(!host.isConnected){stop();return;}st.k=(st.k+1)%d.steps.length;paint();},1600);}
host.innerHTML=metro(d,st.k,st.on);run();
return {click:function(el){var a;
if(el.closest('[data-lw-play]')){if(reduced()){st.k=d.steps.length-1;st.on=false;}else st.on=true;paint();run();return true;}
if(el.closest('[data-lw-stop]')){st.on=false;stop();paint();return true;}
if((a=el.closest('[data-lw-st]'))&&+a.getAttribute('data-lw-st')>=0){st.k=+a.getAttribute('data-lw-st');st.on=false;stop();paint();return true;}
return false;},stop:stop};}

/* ---------------- the diagrams of the steps ---------------- */
function words(l){return K.rule(l);}
function ladder(l){var ps=(l.protocols||[]).slice().sort(function(a,b){return a.position-b.position;});return {p1:ps[0]||null,p2:ps.filter(function(p){return ps[0]&&p.protocol!==ps[0].protocol;})[0]||null};}
function country(s){return s&&typeof s.country==='string'&&/^[a-z]{2}$/i.test(s.country)?s.country.toUpperCase():'?';}
function dLine(l){var L=ladder(l),p1=L.p1,s1=p1&&(p1.servers||[]).filter(function(s){return s.current;})[0]||(p1&&(p1.servers||[])[0]);
var d={title:['Полоса как линия метро','The lane as a metro line'],line:[['Устройства / адреса','Devices / addresses',words(l)],['Правило GL','GL rule',''],
['Протокол 1','Protocol 1',p1?K.proto(p1.protocol).replace(/<[^>]*>/g,''):''],['Серверы','Servers',p1?String((p1.servers||[]).length):'0'],['Выход','Exit',country(s1)]],
branch:{from:2,st:[[L.p2?'Протокол 2':'Нет протокола 2',L.p2?'Protocol 2':'No protocol 2',L.p2?K.proto(L.p2.protocol).replace(/<[^>]*>/g,''):'',!L.p2]],bad:!L.p2,label:L.p2?null:['пунктир: запасного протокола нет','dashed: no spare protocol']},
steps:[['m0','g','Трафик устройств входит в полосу','Device traffic enters the lane'],['m1','g','Правило GL выбирает туннель','The GL rule picks the tunnel'],['m2','g','Туннель протокола 1','The protocol 1 tunnel'],
['m3','g','Один из серверов цепочки','One server of the chain'],['m4','g','Выход в интернет в стране сервера','Exit to the internet in the server country'],['b0',L.p2?'y':'r',L.p2?'При отказе — протокол 2':'При отказе — блок «без VPN»',L.p2?'On a failure — protocol 2':'On a failure — the «no VPN» block']]};
return d;}
function dFail(){return {title:['Отказ сервера, протокола, всего','Failure of a server, a protocol, everything'],
line:[['Сервер 1','Server 1',''],['Сервер 2','Server 2',''],['Протокол 2','Protocol 2',''],['Блок «без VPN»','«No VPN» block','']],branch:null,
steps:[['m0','g','Сервер 1 работает','Server 1 works'],['m0','r','Сервер 1 отказал','Server 1 failed'],['m1','y','Следующий сервер цепочки','The next server of the chain'],['m1','r','Весь протокол 1 отказал','All of protocol 1 failed'],
['m2','y','Переход на протокол 2','Moving to protocol 2'],['m3','r','Упали оба: трафик полосы заблокирован, мимо VPN — никогда','Both failed: the lane traffic is blocked, never around the VPN'],['m0','g','Цепочка снова здорова — возврат','The chain is healthy again — back']]};}
function dChains(a,l){var L=ladder(l),fs=fsOf(a,l.lane_id),miss=fs.filter(function(f){return f.severity==='red';})[0],s1=((L.p1||{}).servers||[]).slice(0,4),s2=((L.p2||{}).servers||[]).slice(0,4);
var line=s1.length?s1.map(function(s,i){return [t('Сервер ','Server ')+(i+1),'Server '+(i+1),country(s)];}):[['Нет серверов','No servers','']];
var br=s2.length?s2.map(function(s,i){return [t('Сервер ','Server ')+(i+1),'Server '+(i+1),country(s)];}):[];
if(miss&&miss.country)br.push(['Нет '+miss.country,'No '+miss.country,'',true]);if(!br.length)br.push(['Нет протокола 2','No protocol 2','',true]);
var steps=line.map(function(x,i){return ['m'+i,'g','Протокол 1, '+x[0]+(x[2]?' · '+x[2]:''),'Protocol 1, '+x[1]+(x[2]?' · '+x[2]:'')];});
br.forEach(function(x,i){steps.push(['b'+i,x[3]?'r':'y',(x[3]?'Здесь нет нужной страны: выход уйдёт в другую':'Протокол 2, '+x[0]+(x[2]?' · '+x[2]:'')),(x[3]?'The country is missing here: the exit moves to another one':'Protocol 2, '+x[1]+(x[2]?' · '+x[2]:''))]);});
return {title:['Цепочки серверов по протоколам','Server chains per protocol'],line:line,branch:{from:0,st:br,bad:!!miss||!s2.length,label:miss?['пунктир красный: здесь нет '+(miss.country||'страны'),'red dashed: '+(miss.country||'the country')+' is missing here']:null},steps:steps};}
function dFree(level){
var line=[['Свой сервер','Own server',''],['Цепочка','Chain',''],['Протокол 2','Protocol 2',''],['Любая страна','Any country',level>=1?'DE → NL':'—',level<1],['Чужой туннель','Another tunnel',level>=2?t('заём','borrow'):'—',level<2]];
var steps=[['m0','g','Свой сервер','Own server'],['m1','y','Серверы цепочки (уровень 0)','Chain servers (level 0)'],['m2','y','Свой протокол 2','Own protocol 2']];
if(level>=1)steps.push(['m3','y','Любая страна: выход сменился DE → NL','Any country: the exit changed DE → NL']);
if(level>=2)steps.push(['m4','y','Временно через туннель другой полосы','Temporarily through another lane\'s tunnel']);
steps.push([level>=1?'m3':'m2',level>=1?'g':'r',level>=1?'Работает; возврат «по правилам», когда своя цепочка здорова':'Дальше не идём: полоса ждёт (блок «без VPN»)',level>=1?'Works; back «by the rules» when the own chain is healthy':'No further: the lane waits («no VPN» block)']);
return {title:['Свободный маршрут: уровень '+level,'Free route: level '+level],line:line,branch:null,steps:steps};}
function dQueue(rows){var line=rows.slice(0,5).map(function(r,i){return [r.name,r.name,t('приоритет ','priority ')+r.priority];});if(!line.length)line=[['—','—','']];
var steps=line.map(function(x,i){return ['m'+i,'y',(i+1)+'-я в очереди: '+x[0],'#'+(i+1)+' in the queue: '+x[1]];});
steps.push(['m0','r','Упали все полосы = это интернет: ничего не перебираем, ждём','All lanes down = it is the internet: nothing is tried, we wait']);
return {title:['Диспетчер: очередь применений','Dispatcher: the apply queue'],line:line,branch:null,steps:steps};}

/* ---------------- the wizard ---------------- */
var W={k:1,lanes:[],draft:{},a:null,host:null,pl:null};
var TITLES=[['Туннели и правила','Tunnels and rules'],['Цель и характер','Purpose and character'],['Цепочки серверов','Server chains'],['Свободный маршрут','Free route'],['Очередь и итог','Queue and summary']];
function laneName(l){var d=W.draft[l.lane_id];return d&&d.purpose?esc(d.purpose):K.name(l);}
function step1(){return '<p>'+t('Роутер нашёл туннели GL с правилами маршрута. Туннели с одинаковым правилом — одна полоса; лестница собрана сама: протокол 1 → протокол 2. Изменить состав полос можно в панели GL (правила маршрута).','The router found GL tunnels with routing rules. Tunnels with the same rule form one lane; the ladder is built by itself: protocol 1 → protocol 2. The lanes themselves are changed in the GL panel (routing rules).')+'</p>'+
W.lanes.map(function(l){var L=ladder(l);return '<div class="lw-lane"><b>'+laneName(l)+'</b> · '+t('полоса','lane')+' '+esc(String(l.lane_id))+'<br>'+t('Правило: ','Rule: ')+words(l)+'<br>'+t('Лестница: ','Ladder: ')+(L.p1?K.proto(L.p1.protocol)+' ('+t('туннель','tunnel')+' '+esc(String(L.p1.tunnel_id))+')':'—')+' → '+(L.p2?K.proto(L.p2.protocol)+' ('+t('туннель','tunnel')+' '+esc(String(L.p2.tunnel_id))+')':'<b>'+t('нет второго протокола','no second protocol')+'</b>')+'</div>';}).join('');}
function step2(){return '<p>'+t('Цель — как вы называете полосу («Банк», «Видео»). Характер решает, что важнее при отказе: страна или скорость.','The purpose is your name for the lane ("Bank", "Video"). The character decides what matters on a failure: the country or the speed.')+'</p>'+
W.lanes.map(function(l){var d=W.draft[l.lane_id];return '<div class="lw-lane"><b>'+K.name(l)+'</b> · '+esc(String(l.lane_id))+'<div class="f"><label>'+t('Цель','Purpose')+' <input type="text" maxlength="40" data-lw-f="purpose" data-lw-id="'+l.lane_id+'" value="'+esc(d.purpose)+'"></label></div>'+
'<div class="f" role="radiogroup">'+CH.map(function(c){return '<label><input type="radio" name="lw-ch-'+l.lane_id+'" data-lw-f="character" data-lw-id="'+l.lane_id+'" value="'+c[0]+'"'+(d.character===c[0]?' checked':'')+'> <b>'+t(c[1],c[2])+'</b> <span class="small mute">'+t(c[3],c[4])+'</span></label>';}).join('<br>')+'</div></div>';}).join('');}
function step3(){var gl=glUrl();return '<p>'+t('Серверы каждой полосы по протоколам. Чтобы при отказе протокола не менялась страна, добавьте серверы нужной страны в оба протокола.','The servers of each lane per protocol. So that a protocol failure does not change the country, add servers of the needed country to both protocols.')+'</p>'+
W.lanes.map(function(l){var L=ladder(l),fs=fsOf(W.a,l.lane_id);return '<div class="lw-lane"><b>'+laneName(l)+'</b>'+[L.p1,L.p2].filter(Boolean).map(function(p){return '<div class="small">'+K.proto(p.protocol)+': '+((p.servers||[]).map(function(s){return SL.html(s,p.protocol);}).join('<br>')||'—')+'</div>';}).join('')+
(fs.length?fs.map(finding).join(''):'<p class="small">'+t('Лестница полная: страна есть в обоих протоколах, запас серверов есть.','The ladder is complete: the country is on both protocols, there are spare servers.')+'</p>')+'</div>';}).join('')+
'<p class="lw-nav">'+(gl?'<a class="btn sm" href="'+esc(gl)+'" target="_blank" rel="noopener noreferrer">'+t('Панель GL.iNet → VPN-клиент ↗','GL.iNet panel → VPN client ↗')+'</a>':'<span class="small">'+t('Откройте панель GL.iNet → VPN → VPN-клиент','Open the GL.iNet panel → VPN → VPN client')+'</span>')+' <button type="button" class="btn sm" data-lw-recheck>'+t('Проверить снова','Check again')+'</button></p>';}
function step4(){return '<p>'+t('Что делать, если вся цепочка полосы отказала. Уровни 1 и 2 в этой версии только сохраняются, маршрутизация по ним придёт в следующей. Мимо VPN — никогда, фильтр правила GL не меняется.','What to do when the whole chain of the lane failed. Levels 1 and 2 are only stored in this version, routing by them comes in the next one. Never around the VPN, the GL rule filter never changes.')+'</p>'+
W.lanes.map(function(l){var d=W.draft[l.lane_id],stable=d.character==='stable',closed=stable&&!d.confirm;
return '<div class="lw-lane"><b>'+laneName(l)+'</b>'+(stable?'<div class="lw-f lw-yel">'+t('«Стабильная» полоса: сайты банка могут заблокировать вход из другой страны. Свободный маршрут закрыт.','A Stable lane: bank sites may block a login from another country. Free route is closed.')+'<br><label><input type="checkbox" data-lw-f="confirm" data-lw-id="'+l.lane_id+'"'+(d.confirm?' checked':'')+'> '+t('Понимаю и всё равно хочу открыть','I understand and want to open it anyway')+'</label></div>':'')+
FR.map(function(f,i){return '<label><input type="radio" name="lw-fr-'+l.lane_id+'" data-lw-f="free_route" data-lw-id="'+l.lane_id+'" value="'+i+'"'+(d.free_route===i?' checked':'')+(closed&&i>0?' disabled':'')+'> <b>'+i+' · '+t(f[0],f[1])+'</b> <span class="small mute">'+t(f[2],f[3])+'</span></label>';}).join('<br>')+
'<div class="f"><label>'+t('Проверочный адрес (необязательно)','Check address (optional)')+' <input type="url" maxlength="200" placeholder="https://" data-lw-f="check_url" data-lw-id="'+l.lane_id+'" value="'+esc(d.check_url)+'"></label></div></div>';}).join('');}
function queue(){return W.lanes.map(function(l){var d=W.draft[l.lane_id];return {id:l.lane_id,name:d.purpose||K.name(l).replace(/<[^>]*>/g,''),priority:d.priority};}).sort(function(a,b){return a.priority-b.priority||a.id-b.id;});}
function step5(){return '<p>'+t('Диспетчер применяет изменения полос по одному, с общим лимитом переключений; меньший номер — раньше в очереди. Включение Auto для полосы — отдельно для каждой полосы, по умолчанию только показ.','The dispatcher applies lane changes one at a time, with a shared switch limit; a lower number is earlier in the queue. Enabling Auto is separate for each lane, by default only show.')+'</p>'+
'<table class="tbl lw-tbl"><tr><th>'+t('Полоса','Lane')+'</th><th>'+t('Характер','Character')+'</th><th>'+t('Свободный маршрут','Free route')+'</th><th>'+t('Приоритет','Priority')+'</th></tr>'+
W.lanes.map(function(l){var d=W.draft[l.lane_id],c=CH.filter(function(x){return x[0]===d.character;})[0];return '<tr><td>'+laneName(l)+'</td><td>'+t(c[1],c[2])+'</td><td>'+d.free_route+' · '+t(FR[d.free_route][0],FR[d.free_route][1])+(d.check_url?'<br><span class="small mono">'+esc(d.check_url)+'</span>':'')+'</td><td><select data-lw-f="priority" data-lw-id="'+l.lane_id+'">'+[0,1,2,3,4,5,6,7,8,9].map(function(n){return '<option value="'+n+'"'+(n===d.priority?' selected':'')+'>'+n+'</option>';}).join('')+'</select></td></tr>';}).join('')+'</table>';}
function diagram(){var l=W.lanes[0];if(W.k===1)return dLine(l);if(W.k===2)return dFail();if(W.k===3)return dChains(W.a,l);if(W.k===4)return dFree(W.draft[l.lane_id].free_route);return dQueue(queue());}
function paint(){
if(!W.host)return;if(W.pl)W.pl.stop();
var body=[step1,step2,step3,step4,step5][W.k-1]();
W.host.innerHTML='<div class="lw-steps">'+TITLES.map(function(x,i){return '<span'+(i+1===W.k?' class="lw-cur"':'')+'>'+(i+1)+' · '+esc(tr(x))+'</span>';}).join('')+'</div><div data-lw-dia></div>'+body+
'<div class="lw-nav">'+(W.k>1?'<button type="button" class="btn sm" data-lw-go="-1">'+t('Назад','Back')+'</button>':'')+(W.k<5?'<button type="button" class="btn sm acc" data-lw-go="1">'+t('Далее','Next')+'</button>':'<button type="button" class="btn sm acc" data-lw-save>'+t('Сохранить настройки полос','Save the lane settings')+'</button>')+'</div><p class="small" role="status" data-lw-msg></p>';
W.pl=player(W.host.querySelector('[data-lw-dia]'),diagram());}
function msg(h){var m=W.host&&W.host.querySelector('[data-lw-msg]');if(m)m.innerHTML=h;}
function save(){
var ids=W.lanes.map(function(l){return l.lane_id;}),call=c.rpcCall('setup_lanes',['lane_id','purpose','character','free_route','check_url','priority','confirm_stable']),done=0;
msg(esc(t('Сохраняю…','Saving…')));
// O8 (settings audit 16.11.2026): several lanes are saved by ONE call (setup_batch): all lanes or none
if(ids.length>1&&ids.length<=12){var parts=ids.map(function(id){var d=W.draft[id];return {method:'setup_lanes',args:{lane_id:id,purpose:d.purpose,character:d.character,free_route:d.free_route,check_url:d.check_url,priority:d.priority,confirm_stable:d.confirm===true}};});
c.rpcCall('setup_batch',['parts'])(parts).then(function(r){if(r&&r.saved===true){done=ids.length;next();}else msg('<span class="lw-f lw-red">'+lcf((r&&r.code)||'SETUP-SAVE-FAILED')+'</span>');},
function(){msg(lcf('SETUP-SAVE-UNCONFIRMED'));});}
function next(){if(done>=ids.length){if(c.reloadInventory)c.reloadInventory();msg(esc(t('Сохранено. Уровни свободного маршрута 1/2 пока только записаны; Auto для полос включается отдельно.','Saved. Free route levels 1/2 are only stored for now; Auto for lanes is enabled separately.')));if(c.toast)c.toast(t('Настройки полос сохранены','Lane settings saved'));return;}
var id=ids[done],d=W.draft[id];
call(id,d.purpose,d.character,d.free_route,d.check_url,d.priority,d.confirm===true).then(function(r){
if(r&&r.saved===true){done++;next();}else{if(done&&c.reloadInventory)c.reloadInventory();msg('<span class="lw-f lw-red">'+(done?esc(t('Сохранено полос: ','Lanes saved: ')+done+t(' из ',' of ')+ids.length+'. '):'')+esc(t('Полоса ','Lane ')+id+': ')+lcf((r&&r.code)||'SETUP-SAVE-FAILED')+'</span>');}
},function(){msg(lcf('SETUP-SAVE-UNCONFIRMED'));});}
if(!(ids.length>1&&ids.length<=12))next();}
function onClick(e){var el=e.target,g;if(!el||!el.closest)return;
if(W.pl&&el.closest('[data-lw-dia]')&&W.pl.click(el))return;
if((g=el.closest('[data-lw-go]'))){W.k=Math.max(1,Math.min(5,W.k+(+g.getAttribute('data-lw-go'))));paint();return;}
if(el.closest('[data-lw-save]')){save();return;}
if(el.closest('[data-lw-recheck]')){msg(esc(t('Перечитываю настройки роутера…','Re-reading the router settings…')));c.autoStatus().then(function(st){if(st&&st.lanes){W.a={st:st,inv:W.a.inv};W.lanes=st.lanes.lanes||W.lanes;}paint();},function(){msg(esc(t('Роутер не ответил.','The router did not answer.')));});}}
function onInput(e){var el=e.target,f=el&&el.getAttribute&&el.getAttribute('data-lw-f');if(!f)return;var d=W.draft[+el.getAttribute('data-lw-id')];if(!d)return;
if(f==='purpose'||f==='check_url')d[f]=String(el.value).slice(0,f==='purpose'?40:200);else if(f==='character'){d.character=el.value;if(d.character!=='stable')d.confirm=false;}
else if(f==='free_route')d.free_route=+el.value;else if(f==='priority')d.priority=+el.value;else if(f==='confirm'){d.confirm=!!el.checked;if(!d.confirm&&d.character==='stable')d.free_route=0;}
if(e.type==='change'&&f!=='purpose'&&f!=='check_url')paint();}
function wizard(a){
install();var L=lanesOf(a);W.a=a;W.k=1;W.lanes=L?L.lanes.filter(function(l){return l&&Number.isInteger(l.lane_id);}):[];W.draft={};
W.lanes.forEach(function(l){W.draft[l.lane_id]=cfgOf(a,l.lane_id);});
if(!W.lanes.length){c.modal({title:t('Архитектура полос','Lane architecture'),body:'<p>'+t('Данных о полосах ещё нет: роутер читает туннели GL при проверке серверов.','No lane data yet: the router reads the GL tunnels at its server check.')+'</p>'});return;}
var m=c.modal({title:t('Архитектура полос','Lane architecture'),wide:true,body:'<div data-lw-host></div>'});
W.host=m&&m.querySelector?m.querySelector('[data-lw-host]'):null;
if(W.host){W.host.addEventListener('click',onClick);W.host.addEventListener('change',onInput);W.host.addEventListener('input',onInput);
W.host.addEventListener('keydown',function(e){if((e.key==='Enter'||e.key===' ')&&e.target.closest&&e.target.closest('[data-lw-st]')){e.preventDefault();onClick(e);}});}
paint();return W;}

/* ---------------- the invitation (main page slot data-lwi) ---------------- */
function invite(a,node){var L=lanesOf(a),inv=L&&L.invite;
if(!node)return '';if(!inv||store(KEY)===inv.signature){if(node.innerHTML)node.innerHTML='';return '';}
var h='<div class="card lw-inv" role="note"><b>'+t('Настроить полосы','Set up the lanes')+'</b><span class="small">'+t('На роутере '+inv.lanes+' полос(ы) из туннелей GL с разными правилами.','The router has '+inv.lanes+' lanes from GL tunnels with different rules.')+'</span>'+
'<button type="button" class="btn sm acc" data-act="lanes" data-v="w">'+t('Открыть мастер','Open the wizard')+'</button><button type="button" class="btn sm" data-lw-later>'+t('Позже','Later')+'</button></div>';
if(node.getAttribute('data-lwi-sig')!==inv.signature||!node.innerHTML){node.innerHTML=h;node.setAttribute('data-lwi-sig',inv.signature);
if(!node.getAttribute('data-lwi-on')){node.setAttribute('data-lwi-on','1');node.addEventListener('click',function(e){if(e.target.closest&&e.target.closest('[data-lw-later]')){store(KEY,node.getAttribute('data-lwi-sig'));node.innerHTML='';}});}}
return h;}

/* ---------------- «Многополосный режим» (statistics) ---------------- */
var REASON={server:['сервер','server'],protocol:['протокол','protocol'],country:['страна','country'],other:['другое','other']};
function fmt(s){return typeof c.fmtTime==='function'?c.fmtTime(s,true):new Date(s*1000).toISOString().slice(0,16).replace('T',' ');}
function lineOf(card,id){var out=null;(card.ladder||[]).forEach(function(p){(p.servers||[]).forEach(function(s){if(s.profile_id===id||s.profile===id)out=SL.text(s,p.protocol);});});return out||id||'—';}
function statsHTML(a,r){
var L=lanesOf(a)||{},view={},cfg=function(id){return cfgOf(a,id);};(L.lanes||[]).forEach(function(l){view[l.lane_id]=l;});
var sum=(r&&Array.isArray(r.summary))?r.summary:[],cards=(r&&r.lanes)||{},audit=Array.isArray(r&&r.audit)?r.audit:[];
if(!sum.length)return '<p>'+t('Данных о полосах ещё нет.','No lane data yet.')+'</p>';
var h='<p class="small mute">'+t('Окно: ','Window: ')+(r.window&&r.window.days?r.window.days+' '+t('дн.','days'):t('вся сохранённая история','the whole kept history'))+' · '+t('событий','events')+': '+(r.events||0)+(r.events_truncated?' · '+t('история укорочена','history truncated'):'')+'</p>';
h+='<div class="scrollx" tabindex="0" role="region" aria-label="'+t('Таблица (прокручивается вбок)','Table (scrolls sideways)')+'"><table class="tbl lw-tbl"><tr><th></th><th>'+t('Полоса','Lane')+'</th><th>'+t('Текущий выход','Current exit')+'</th><th>'+t('Последнее событие','Last event')+'</th><th>'+t('Переключений','Switches')+'</th><th>'+t('Без VPN, мин','Without VPN, min')+'</th></tr>'+
sum.map(function(s){var card=cards[String(s.lane_id)]||{},nm=cfg(s.lane_id).purpose||(view[s.lane_id]?K.name(view[s.lane_id]).replace(/<[^>]*>/g,''):String(s.lane_id));
return '<tr><td><i class="lamp '+(({g:1,y:1,r:1})[s.lamp]?s.lamp:'n')+'"></i></td><td>'+esc(nm)+'</td><td>'+esc(s.current?lineOf(card,s.current):'—')+'</td><td>'+(s.last_event_time?esc(fmt(s.last_event_time)):'—')+'</td><td class="num">'+(s.switches||0)+'</td><td class="num">'+(s.minutes_without_vpn||0)+'</td></tr>';}).join('')+'</table></div>';
var q=(L.dispatches||[]).filter(function(d){return d&&d.lane_id!=null;});
if(q.length)h+='<p class="small">'+t('Очередь диспетчера: ','Dispatcher queue: ')+q.map(function(d){return esc(String(d.lane_id))+(d.queued?' ('+esc(d.queued)+')':'');}).join(' → ')+'</p>';
sum.forEach(function(s){var card=cards[String(s.lane_id)]||{},cf=cfg(s.lane_id),l=view[s.lane_id],sw=card.switches||{},lat=card.latency||{},fs=audit.filter(function(f){return f&&f.lane===s.lane_id;});
var c1=CH.filter(function(x){return x[0]===(card.character||cf.character);})[0]||CH[1];
h+='<section class="lw-lane"><h3>'+esc(cf.purpose||(l?K.name(l).replace(/<[^>]*>/g,''):String(s.lane_id)))+' <span class="small mute">· '+t('полоса','lane')+' '+esc(String(s.lane_id))+'</span></h3>'+
'<p class="small">'+t('Характер','Character')+': <b>'+t(c1[1],c1[2])+'</b> · '+t('правило','rule')+': '+(l?words(l):'—')+' · '+t('свободный маршрут','free route')+': '+cf.free_route+' · '+t(FR[cf.free_route][0],FR[cf.free_route][1])+'</p>'+
'<p class="small">'+t('Лестница','Ladder')+': '+(card.ladder||[]).map(function(p){return K.proto(p.protocol)+' ('+(p.servers||[]).length+')';}).join(' → ')+'</p>'+
'<p class="small">'+t('Переключений','Switches')+': '+(sw.count||0)+' ('+Object.keys(REASON).map(function(k){return t(REASON[k][0],REASON[k][1])+' '+((sw.by_reason||{})[k]||0);}).join(', ')+') · '+
t('время на резерве','time on the reserve')+': '+Math.round((card.reserve_s||0)/60)+' '+t('мин','min')+' · '+t('без VPN','without VPN')+': '+(card.minutes_without_vpn||0)+' '+t('мин','min')+' · '+
t('задержка p50/p95','latency p50/p95')+': '+(lat.count?lat.p50_ms+' / '+lat.p95_ms+' '+t('мс','ms'):'—')+'</p>'+
(Object.keys(card.failures||{}).length?'<p class="small">'+t('Сбои по видам','Failures by kind')+': '+Object.keys(card.failures).sort().map(function(k){return esc(k)+' '+card.failures[k];}).join(', ')+'</p>':'')+
fs.map(finding).join('')+(K.borrow?K.borrow(L.borrow,s.lane_id):'')+(L.apply&&L.apply.lane_id===s.lane_id&&L.apply.country_change&&L.apply.phase==='DONE'?
'<p class="small">'+t('Последняя смена страны выхода: ','Last exit country change: ')+'<b>'+esc((L.apply.country_change.from||'?')+' → '+(L.apply.country_change.to||'?'))+'</b>'+(L.apply.server_line?' · '+esc(L.apply.server_line):'')+
(L.apply.check&&L.apply.check.state==='blocked'?' · <a class="code" href="#" data-act="code" data-code="LANE-CHECK-BLOCKED">LANE-CHECK-BLOCKED</a>':L.apply.check&&L.apply.check.state==='ok'?' · '+t('проверочный адрес открылся','the check address opened'):'')+'</p>':'')+
((sw.last||[]).length?'<div class="scrollx" tabindex="0" role="region" aria-label="'+t('Таблица (прокручивается вбок)','Table (scrolls sideways)')+'"><table class="tbl lw-tbl"><tr><th>'+t('Когда','When')+'</th><th>'+t('Откуда → куда','From → to')+'</th><th>'+t('Причина','Reason')+'</th></tr>'+sw.last.slice().reverse().map(function(x){
return '<tr><td>'+esc(fmt(x.time))+'</td><td>'+esc(lineOf(card,x.from))+' → '+esc(lineOf(card,x.to))+(x.from_country&&x.to_country&&x.from_country!==x.to_country?' <b>'+esc(x.from_country+' → '+x.to_country)+'</b>':'')+'</td><td>'+esc(tr(REASON[x.reason]||REASON.other))+'</td></tr>';}).join('')+'</table></div>':'<p class="small mute">'+t('Переключений этой полосы в истории нет.','No switches of this lane in the history.')+'</p>')+'</section>';});
return h;}
function stats(a){install();
var m=c.modal({title:t('Многополосный режим','Multi-lane mode'),wide:true,body:'<p class="small mute">'+t('Загрузка…','Loading…')+'</p>'}),mb=m&&m.querySelector?m.querySelector('.mb'):null;
return c.rpcCall('lane_stats')().then(function(r){if(mb)mb.innerHTML=statsHTML(a,r);return r;},function(){if(mb)mb.innerHTML='<p>'+t('Роутер не ответил.','The router did not answer.')+'</p>';});}
return {wizard:wizard,stats:stats,statsHTML:statsHTML,invite:invite,diagrams:{line:dLine,fail:dFail,chains:dChains,free:dFree,queue:dQueue},metro:metro,draft:function(){return W.draft;},state:W};
}

return lnCreate(ctx);
}});
