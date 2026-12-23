/* a12-112 stats (owner 02.12 14:04 «раньше можно было посмотреть статистику работы за сутки: на каком канале работало, сколько
   времени, какие были разрывы связи ... график-гистограмма: на каком канале, на каком провайдере, сколько времени, сколько перерывов —
   всё в кучу»): the page «Статистика». Only fields of the own-VPN status: timeline (ov_tline: 5-minute buckets [idx, d, n, m, {key: s}],
   key = provider|wg/ovpn|bridge|reserve, d = seconds without internet, n = losses begun, m = the longest loss; the Lua twin sends an empty
   list / map as {} and omits null) and transitions (ov_trans: the switches per kind). Never an invented value: no timeline = «нет данных».
   The histogram: one column per hour of the last 24 h of the router clock, stacked minutes per carrier (green family: WireGuard full,
   OpenVPN lighter, bridge lighter still, reserve the palest with an edge), red = minutes without internet; the empty part = not observed
   (the module was off / the clock was not synchronised). Colours = theme tokens of core.css (light and dark). Every value is escaped. */
var S24_PROTO={wg:'WireGuard',ovpn:'OpenVPN'},S24_PROV={nordvpn:'NordVPN',proton:'Proton',mullvad:'Mullvad'};
/* a13-149: the decimal comma in Russian everywhere on the page (it was 91,4 % beside 0.07 Мбит/с) */
function s24Dec(s){return typeof locale!=='undefined'&&locale==='en'?String(s):String(s).replace('.',',');}
function s24Obj(x){return x&&typeof x==='object'&&!Array.isArray(x)?x:{};}
function s24Arr(x){return Array.isArray(x)?x:[];}
function s24Num(x){return typeof x==='number'&&isFinite(x)&&x>=0?x:0;}
function s24Parts(k){var p=String(k).split('|');return {prov:p[0]&&p[0]!=='?'?p[0]:null,proto:p[1],br:p[2]==='1',res:p[3]==='1'};}
function s24Cls(k){var x=s24Parts(k);return x.br?'b':x.res?'r':x.proto==='ovpn'?'o':x.proto==='wg'?'w':'u';}
function s24Label(k){var x=s24Parts(k);
  return (x.prov?S24_PROV[x.prov.toLowerCase()]||x.prov:t('провайдер не известен','unknown provider'))+' · '+(S24_PROTO[x.proto]||t('протокол не известен','unknown protocol'))+
    (x.br?' · '+t('мост','bridge'):'')+(x.res?' · '+t('резервный провайдер','reserve provider'):'');}
var S24_ORDER={w:0,o:1,b:2,r:3,u:4};
function s24Keys(o){return Object.keys(o).sort(function(a,b){var d=S24_ORDER[s24Cls(a)]-S24_ORDER[s24Cls(b)];return d||(o[b]-o[a])||(a<b?-1:1);});}
function s24Dur(s){s=Math.round(s24Num(s));if(s<60)return s+t(' с',' s');if(s<600&&s%60)return Math.floor(s/60)+t(' мин ',' min ')+(s%60)+t(' с',' s');var m=Math.round(s/60);if(m<60)return m+t(' мин',' min');
  return Math.floor(m/60)+t(' ч',' h')+(m%60?' '+(m%60)+t(' мин',' min'):'');}
/* the exact time of a 10-minute bar (Codex r6 #16: every bar said the full hour) */
function s24Min(w){var d=new Date(w*1000);if(isNaN(d.getTime()))return '';var h=d.getHours(),m=d.getMinutes();return (h<10?'0':'')+h+':'+(m<10?'0':'')+m;}
function s24Hour(w){var d=new Date(w*1000);if(isNaN(d.getTime()))return '';var h=d.getHours();return (h<10?'0':'')+h+':00';}
/* the timeline -> 24 hourly columns + the day totals (pure: the status object in, numbers out); null = no timeline */
function s24Data(st){
  var tl=s24Obj(s24Obj(st).timeline);
  if(typeof tl.now!=='number'||!(tl.now>0))return null;
  var B=typeof tl.bucket==='number'&&tl.bucket>0?tl.bucket:300,per=Math.max(1,Math.round(3600/B)),first=tl.now-24*per+1,hours=[],i;
  for(i=0;i<24;i++)hours.push({w:(first+i*per)*B,keys:{},d:0,n:0,m:0});
  var tot={keys:{},d:0,n:0,m:0,obs:0};
  s24Arr(tl.b).forEach(function(r){
    if(!Array.isArray(r)||r.length<5||typeof r[0]!=='number'||r[0]<first||r[0]>tl.now)return;
    var h=hours[Math.floor((r[0]-first)/per)],k=s24Obj(r[4]);
    h.d+=s24Num(r[1]);h.n+=s24Num(r[2]);h.m=Math.max(h.m,s24Num(r[3]));tot.d+=s24Num(r[1]);tot.n+=s24Num(r[2]);tot.m=Math.max(tot.m,s24Num(r[3]));tot.obs+=s24Num(r[1]);
    Object.keys(k).forEach(function(x){var s=s24Num(k[x]);h.keys[x]=(h.keys[x]||0)+s;tot.keys[x]=(tot.keys[x]||0)+s;tot.obs+=s;});
  });
  return {hours:hours,tot:tot,span:per*B,cur:typeof tl.dn==='number'&&tl.dn>0?tl.dn:null};
}
/* a13-137 «единое ядро данных»: the state's stats24 (the router counted it: hours aligned to the clock hour, vpn_pct, gaps, traffic bins with their
   own times) -> the same shape as s24Data; the page adds nothing up for the percent (D.pct = stats24.vpn_pct, the SAME number as the main tile) */
function s24FromState(x){var s=s24Obj(x&&x.stats24);if(!Array.isArray(s.hours)||!s.hours.length||!(s.observed_s>=0))return null;
  var tot={keys:{},d:s24Num(s.down_s),n:s24Num(s24Obj(s.gaps).n),m:s24Num(s24Obj(s.gaps).longest_s),obs:s24Num(s.observed_s),
    short:typeof s24Obj(s.gaps).short==='number'?s.gaps.short:null,lanes:s24Num(s24Obj(s.gaps).lanes),min:s24Num(s24Obj(s.gaps).min_s)};
  var hours=s.hours.map(function(h){h=s24Obj(h);var k=s24Obj(h.by_path),o={};Object.keys(k).forEach(function(q){o[q]=s24Num(k[q]);tot.keys[q]=(tot.keys[q]||0)+o[q];});
    return {w:s24Num(h.from),keys:o,d:s24Num(h.down_s),n:0,m:0};});
  var ds=s24Obj(s.gaps).now_down_since,at=x&&x.meta?x.meta.made_at:null;
  return {hours:hours,tot:tot,span:3600,cur:typeof ds==='number'&&typeof at==='number'&&at>ds?at-ds:null,pct:typeof s.vpn_pct==='number'?s.vpn_pct:null};}
function s24Svg(D){
  var W=D.hours.length*20,H=120,top=8,bot=22,y0=top+H,sc=H/D.span,out=[];
  out.push('<line class="s24g" x1="0" x2="'+W+'" y1="'+y0+'" y2="'+y0+'"/><line class="s24g s24gd" x1="0" x2="'+W+'" y1="'+(top+H/2)+'" y2="'+(top+H/2)+'"/><line class="s24g s24gd" x1="0" x2="'+W+'" y1="'+top+'" y2="'+top+'"/>');
  D.hours.forEach(function(h,i){
    var x=i*20+2,y=y0,tip=s24Hour(h.w)+' — ';
    var seg=function(cls,s,txt){if(!(s>0))return;var hh=Math.max(1,Math.min(y-top,s*sc));y-=hh;
      out.push('<rect class="s24'+cls+'" x="'+x+'" y="'+y.toFixed(1)+'" width="16" height="'+hh.toFixed(1)+'"><title>'+esc(tip+txt+': '+s24Dur(s))+'</title></rect>');};
    s24Keys(h.keys).forEach(function(k){seg(s24Cls(k),h.keys[k],s24Label(k));});
    seg('d',h.d,t('без интернета','without internet')+(h.n?' · '+t('перерывов ','breaks ')+h.n:''));
    if(i%3===0)out.push('<text class="s24t" x="'+(x+8)+'" y="'+(y0+15)+'" text-anchor="middle">'+esc(s24Hour(h.w))+'</text>');
  });
  return '<svg class="s24svg" viewBox="0 0 '+W+' '+(top+H+bot)+'" role="img" aria-label="'+esc(t('Гистограмма за 24 часа: минуты по каналам и без интернета по часам','24-hour histogram: minutes per channel and without internet per hour'))+'">'+out.join('')+'</svg>'+
    '<div class="tiny mute s24axis">'+t('высота столбца = 60 мин; пустая часть = модуль не наблюдал (выключен или часы не синхронизированы)','column height = 60 min; the empty part = not observed (the module was off or the clock was not synchronised)')+'</div>';
}
/* a12-117 (owner 03.12 «трафик за сутки и скорость в минуту: средняя и максимальная, гистограммой»): status.traffic of ov_traffic - the bytes of all
   tunnels counted per minute of the router clock (rx = download of the LAN, tx = upload). bins = 144 bars of 10 minutes [download, upload] Mbit/s
   (the average over the bar), avg_* = the day's total / the observed minutes, max_* = the fastest minute. No traffic record = «нет данных». */
function s24Bytes(n){n=s24Num(n);if(n>=1e9)return s24Dec((n/1e9).toFixed(2))+t(' ГБ',' GB');if(n>=1e6)return s24Dec((n/1e6).toFixed(1))+t(' МБ',' MB');return Math.round(n/1e3)+t(' КБ',' KB');}
function s24Mbit(x){x=s24Num(x);return s24Dec(x>=100?x.toFixed(0):x>=10?x.toFixed(1):x.toFixed(2))+' '+t('Мбит/с','Mbit/s');}
function s24Traffic(st,x){
  var xt=x?s24Obj(s24Obj(x.stats24).traffic):null;
  if(xt&&Array.isArray(xt.bins))return s24TrafficState(xt);
  var tr=x?{}:s24Obj(s24Obj(st).traffic),bins=s24Arr(tr.bins),h='<h3 class="mt13">'+t('Трафик и скорость за 24 часа','Traffic and speed in the last 24 hours')+'</h3>';
  if(typeof tr.now!=='number'||!(tr.minutes>0)||bins.length<2)return h+'<p class="small mute" data-s24-tr="none">'+t('Нет данных о трафике: модуль считает его по счётчикам туннелей, пока ведёт туннели; первые цифры — через несколько минут.','No traffic data: the module counts it from the tunnel counters while it runs the tunnels; the first figures appear in a few minutes.')+'</p>';
  var W=bins.length*5,H=110,top=8,bot=22,y0=top+H,mx=0,out=[];
  bins.forEach(function(b){mx=Math.max(mx,s24Num(b[0]),s24Num(b[1]));});
  mx=mx>0?mx:1;var sc=H/mx;
  out.push('<line class="s24g" x1="0" x2="'+W+'" y1="'+y0+'" y2="'+y0+'"/><line class="s24g s24gd" x1="0" x2="'+W+'" y1="'+(top+H/2)+'" y2="'+(top+H/2)+'"/><line class="s24g s24gd" x1="0" x2="'+W+'" y1="'+top+'" y2="'+top+'"/>');
  bins.forEach(function(b,i){var x=i*5,hd=Math.max(0,Math.min(H,s24Num(b[0])*sc)),hu=Math.max(0,Math.min(H,s24Num(b[1])*sc)),per=Math.round(1440/bins.length),w=typeof b[2]==='number'&&b[2]>0?b[2]:(tr.now-bins.length*per+1+i*per)*60;  // a13-137: tr.now = the router minute (was (now-143+i)*600)
    var tip=s24Min(w)+'–'+s24Min(w+per*60)+' — ↓ '+s24Mbit(b[0])+' · ↑ '+s24Mbit(b[1]);
    if(hd>0)out.push('<rect class="s24w" x="'+(x+0.5)+'" y="'+(y0-hd).toFixed(1)+'" width="2.2" height="'+hd.toFixed(1)+'"><title>'+esc(tip)+'</title></rect>');
    if(hu>0)out.push('<rect class="s24o" x="'+(x+2.7)+'" y="'+(y0-hu).toFixed(1)+'" width="1.8" height="'+hu.toFixed(1)+'"><title>'+esc(tip)+'</title></rect>');
    if(i%18===0)out.push('<text class="s24t" x="'+(x+2)+'" y="'+(y0+15)+'" text-anchor="middle">'+esc(s24Hour(w))+'</text>');});
  out.push('<text class="s24t" x="2" y="'+(top-1)+'">'+esc(s24Mbit(mx))+'</text>');
  var row=function(a,b,attr){return '<tr'+(attr||'')+'><td data-l="'+t('Что','What')+'">'+a+'</td><td data-l="'+t('Значение','Value')+'">'+b+'</td></tr>';};
  return h+'<div class="s24chart" data-s24="traffic"><svg class="s24svg" viewBox="0 0 '+W+' '+(top+H+bot)+'" role="img" aria-label="'+esc(t('Скорость по 10 минутам за 24 часа: скачивание и отправка, Мбит/с','Speed per 10 minutes over 24 hours: download and upload, Mbit/s'))+'">'+out.join('')+'</svg>'+
    '<div class="tiny mute s24axis"><i class="s24sw s24w"></i>'+t('скачивание ↓','download ↓')+' · <i class="s24sw s24o"></i>'+t('отправка ↑','upload ↑')+' · '+t('столбец = 10 минут, высота = средняя скорость в нём','a bar = 10 minutes, its height = the average speed in it')+'</div></div>'+
    '<table class="shtab shcards" data-s24-trtab><thead><tr><th>'+t('Показатель','Figure')+'</th><th>'+t('Значение','Value')+'</th></tr></thead><tbody>'+
    row(t('Скачано за сутки ↓','Downloaded in 24 h ↓'),esc(s24Bytes(tr.dl)),' data-s24-tr="dl"')+row(t('Отправлено за сутки ↑','Uploaded in 24 h ↑'),esc(s24Bytes(tr.ul)),' data-s24-tr="ul"')+
    row(t('Средняя скорость в минуту ↓ / ↑','Average speed per minute ↓ / ↑'),esc(s24Mbit(tr.avg_dl)+' / '+s24Mbit(tr.avg_ul)),' data-s24-tr="avg"')+
    row(t('Максимальная скорость в минуту ↓ / ↑','Maximum speed per minute ↓ / ↑'),esc(s24Mbit(tr.max_dl)+' / '+s24Mbit(tr.max_ul)),' data-s24-tr="max"')+
    row(t('Учтено минут','Minutes counted'),esc(String(tr.minutes)),' data-s24-tr="minutes"')+'</tbody></table>';
}
/* a13-137: the traffic of the state - every bar carries its own from/to (the router's minutes), the page computes no time */
function s24TrafficState(tr){var bins=tr.bins.map(function(b){b=s24Obj(b);return [s24Num(b.dl),s24Num(b.ul),s24Num(b.from)];});
  return s24Traffic({traffic:{now:1,minutes:s24Num(tr.observed_min),bins:bins,dl:tr.dl,ul:tr.ul,avg_dl:s24Arr(tr.avg)[0],avg_ul:s24Arr(tr.avg)[1],max_dl:s24Arr(tr.max)[0],max_ul:s24Arr(tr.max)[1]}},null);}
/* a13-149 (owner 22.12): the page «Статистика за 24 часа» lists the switches of the LAST 24 HOURS (stats24.transitions.kinds, counted by the router
   from every transition of the day), not the totals since the last reset (they stay in «Журнал» → «Переходы»); a router without them: the totals, said so */
function s24Switches(st,x){
  var s=s24Obj(x&&x.stats24),dc=s24Obj(s.transitions),daily=!!x&&!!dc.kinds&&typeof dc.kinds==='object'&&(s24Arr(dc.kinds).length>0||dc.n===0);  /* an empty list comes from the Lua core as {} (Codex r7 #4) */
  var tr=x?{day:{n:dc.n,partial:dc.complete===false},kinds:daily?s24Arr(dc.kinds):s.switch_kinds}:s24Obj(s24Obj(st).transitions),k=s24Arr(tr.kinds).filter(function(r){return r&&typeof r==='object'&&typeof r.n==='number'&&r.n>0;}),day=s24Obj(tr.day);
  var name=function(kind){return typeof TRANS_KIND!=='undefined'&&TRANS_KIND[kind]?t(TRANS_KIND[kind][0],TRANS_KIND[kind][1]):String(kind||'');};
  var least=function(p){return p===true?t('не меньше ','at least '):'';},td=function(l,v){return '<td data-l="'+l+'">'+v+'</td>';},sec=function(v){return typeof v==='number'?esc(secs(Math.round(v*10))):'—';};
  var cK=t('Вид','Kind'),cN=t('Сколько раз','Times'),cA=t('В среднем','On average'),cM=t('Самое долгое','Longest');
  var foot=(typeof day.n==='number'?t('Всего за 24 часа: ','In 24 hours: ')+least(day.partial)+esc(String(day.n))+'. ':'')+
    (daily?t('«Ни один сервер не ответил» и «Тот же сервер ответил» — не переключения, в общее число не входят. ','«No server answered» and «The same server answered» are no switches and are not in the total. ')+(dc.lanes>0?t('Линии посчитаны отдельно: ','The lines are counted apart: ')+esc(String(dc.lanes))+'. ':''):t('Числа по видам — с последнего сброса. ','The numbers per kind count since the last reset. '))+codeFull('VPN-OWN-203');
  /* a13-124 (owner 05.12 «кнопку сброса этой статистики, чтобы она начала обновляться»): the same «Сбросить» as the transitions section (RPC trans_reset,
     the router archives the old summary) */
  return '<div class="row sb"><h3 class="mt13">'+(daily?t('Переключения за 24 часа','Switches in the last 24 hours'):t('Переключения','Switches'))+'</h3><button type="button" class="btn sm" data-act="transreset" data-s24-reset>'+t('Сбросить','Reset')+'</button></div>'+(k.length?
    '<table class="shtab shcards" data-s24-sw><thead><tr><th>'+cK+'</th><th>'+cN+'</th>'+(daily?'<th>'+cA+'</th><th>'+cM+'</th>':'')+'</tr></thead><tbody>'+
    k.map(function(r){return '<tr data-s24-kind="'+esc(String(r.kind||''))+'">'+td(cK,esc(name(r.kind)))+td(cN,esc(String(r.n)))+(daily?td(cA,sec(r.avg_s))+td(cM,sec(r.max_s)):'')+'</tr>';}).join('')+'</tbody></table><div class="tiny mute">'+foot+'</div>':
    '<p class="small mute" data-s24-sw="none">'+(typeof day.n==='number'?t('Всего за 24 часа: ','In 24 hours: ')+least(day.partial)+esc(String(day.n)):
      x&&typeof dc.lanes==='number'&&dc.lanes>0?'':x?t('Нет данных о переключениях.','No switch data.'):t('Переключений ещё не было.','No switches yet.'))+(dc.lanes>0?' '+t('Линии посчитаны отдельно: ','The lines are counted apart: ')+esc(String(dc.lanes))+'.':'')+'</p>');
}
function stats24HTML(){
  var x=typeof ovState==='function'?ovState():null,st=x?null:(typeof ovSt==='function'&&ovSt())||null,D=x?s24FromState(x):s24Data(st);
  var asof=x&&typeof ovStale==='function'&&ovStale()&&typeof infoAsOf==='function'?infoAsOf(x):'';
  var h='<div class="lbl">'+t('Статистика за 24 часа','Statistics of the last 24 hours')+(asof?'<span class="tiny mute" data-s24-asof>'+esc(asof)+'</span>':'')+'</div>';
  if(!D)return h+'<p class="small mute" data-s24="none">'+t('Нет данных: статистику собирает модуль «Свой VPN», пока он ведёт туннели (каждые 5 минут, хранится сутки).','No data: the «Own VPN» module collects the statistics while it runs the tunnels (every 5 minutes, kept for a day).')+'</p>'+s24Traffic(st,x)+s24Switches(st,x);
  var T=D.tot,keys=s24Keys(T.keys),up=0;keys.forEach(function(k){up+=T.keys[k];});
  if(x)up=s24Num(x.stats24.vpn_s);
  var leg='<ul class="s24leg">'+keys.map(function(k){return '<li data-s24-key="'+esc(k)+'"><i class="s24sw s24'+s24Cls(k)+'"></i>'+esc(s24Label(k))+'</li>';}).join('')+
    '<li data-s24-key="down"><i class="s24sw s24d"></i>'+t('без интернета','without internet')+'</li></ul>';
  var row=function(a,b,attr){return '<tr'+(attr||'')+'><td data-l="'+t('Что','What')+'">'+a+'</td><td data-l="'+t('Значение','Value')+'">'+b+'</td></tr>';};
  var pct=function(s){return T.obs>0?' · '+(Math.round(s*1000/T.obs)/10).toString().replace('.',locale==='en'?'.':',')+' %':'';};
  var upPct=D.pct!=null?' · '+String(D.pct).replace('.',locale==='en'?'.':',')+' %':null;  // a13-137: the router's vpn_pct (the main tile shows the same)
  var tab='<table class="shtab shcards" data-s24-tot><thead><tr><th>'+t('Канал / провайдер / протокол','Channel / provider / protocol')+'</th><th>'+t('Время','Time')+'</th></tr></thead><tbody>'+
    keys.map(function(k){return row('<i class="s24sw s24'+s24Cls(k)+'"></i>'+esc(s24Label(k)),esc(s24Dur(T.keys[k])+pct(T.keys[k])),' data-s24-row="'+esc(k)+'"');}).join('')+
    row('<b>'+t('Интернет через VPN, всего','Internet through VPN, total')+'</b>','<b>'+esc(s24Dur(up)+(upPct!=null?upPct:x?'':pct(up)))+'</b>',' data-s24-row="up"'+(D.pct!=null?' data-s24-pct="'+esc(String(D.pct))+'"':''))+
    row('<i class="s24sw s24d"></i>'+t('Без интернета, всего','Without internet, total'),esc(s24Dur(T.d)+pct(T.d)),' data-s24-row="down"')+
    row(T.short!=null&&T.min?t('Перерывов связи от '+T.min+' с','Connection breaks of '+T.min+' s and longer'):t('Перерывов связи','Connection breaks'),esc(String(T.n)),' data-s24-row="breaks"')+
    (T.short!=null&&T.min?row(t('Коротких пропаданий, меньше '+T.min+' с','Short drops, under '+T.min+' s'),esc(String(T.short)),' data-s24-row="short"'):'')+
    (T.lanes>0?row(t('Перерывы на линиях (считаются отдельно)','Breaks of the lines (counted apart)'),esc(String(T.lanes)),' data-s24-row="lanes"'):'')+
    row(t('Самый долгий перерыв','Longest break'),T.m>0?esc(s24Dur(T.m)):'—',' data-s24-row="longest"')+
    (D.cur?row('<b class="bad">'+t('Сейчас нет интернета','No internet now')+'</b>',esc(t('уже ','for ')+s24Dur(D.cur)),' data-s24-row="now"'):'')+
    row(t('Не наблюдалось','Not observed'),esc(s24Dur(Math.max(0,24*3600-T.obs))),' data-s24-row="unobserved"')+'</tbody></table>';
  return h+'<div class="s24chart" data-s24="chart">'+s24Svg(D)+'</div>'+leg+tab+s24Traffic(st,x)+s24Switches(st,x);
}
function pageStats(){
  return '<div data-b="sh.nodata"></div>'+screenTitle('Статистика','Statistics')+'<h1 tabindex="-1" class="vh">'+t('Статистика','Statistics')+'</h1>'+
    '<section class="card s24card" data-g="stats24" aria-live="polite"><div data-b="sh.stats24"></div></section>'+
    '<p class="small"><button type="button" class="btn sm" data-act="page" data-p="panel">'+t('Панель состояния →','Status panel →')+'</button></p>';
}
B['sh.stats24']=stats24HTML;
