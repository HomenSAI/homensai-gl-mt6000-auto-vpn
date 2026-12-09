/* a12-110 news (owner 30.11.2026 «Макет подходит», private/fix-a1270/news-ticker/news-ticker-mock.png + mock.html): the news line right under
   the header and the panel «Новости и обновления». The router module fetches the files (ONLY through a VPN, ov_news) and serves them checked:
   RPC ownvpn_view {action:'news_get'} -> {news: {on, channel, items, update, installed, t, via, why, where, try, due, running, wait, src, n}};
   the status of the module carries news {on, n, due}: the page reads news_get when n moved (a fetch ended) and asks for ONE fetch per page open
   when due (ownvpn {action:'news_check', by:'page'}); «Проверить сейчас» = news_check by owner (the module limits it).
   Desktop: the text runs right to left (CSS animation ~40 px/s, the edges fade), hover / keyboard focus / ❚❚ stop it; prefers-reduced-motion
   and the phone width: no run - one item, ‹ › and a turn every 8 s. ✕ hides the item for good in this browser (localStorage by id, try/catch);
   an «ВАЖНО» item only until the next open of the page. No items (or the setting off) = no line at all.
   «Обновить до X» opens the window «Обновление»: version, changes, link, SHA-256, signature state; nothing is installed from the page - the
   link opens only after «Я понимаю риски» while the package is not signed (owner rule: nothing is accepted for the owner). */
var NEWS={v:null,n:null,busy:false,fail:false,asked:false,t:0,i:0,paused:false,panel:false,gone:{},chk:false,ack:false,timer:0};
var NEWS_KEY='homensai-vpn-news-hidden';
var NEWS_KIND={work:['В РАБОТЕ','IN PROGRESS','warn'],ready:['ГОТОВО','READY','ok'],important:['ВАЖНО','IMPORTANT','bad'],info:['ИНФО','INFO','acc']};
var NEWS_WHY={'no-vpn':['нет живого VPN — запрос не отправлялся','no live VPN - nothing was sent'],net:['сеть через VPN не ответила','the network through the VPN did not answer'],
  size:['файл больше 32 КБ','the file is over 32 KB'],format:['файл не прошёл проверку','the file failed the check'],http:['GitHub ответил ошибкой','GitHub answered with an error']};
function newsArr(x){return Array.isArray(x)?x:[];}  // the Lua twin writes an empty list as {}
function newsHidden(){try{var x=JSON.parse(store.get(NEWS_KEY,'[]'));return Array.isArray(x)?x.filter(function(s){return typeof s==='string';}):[];}catch(e){return [];}}
function newsHide(id){var l=newsHidden().filter(function(x){return x!==id;});l.push(id);store.set(NEWS_KEY,JSON.stringify(l.slice(-50)));}
function newsItems(){var v=NEWS.v,h=newsHidden();if(!v||v.on!==true)return [];
  return newsArr(v.items).filter(function(x){return x&&typeof x==='object'&&NEWS_KIND[x.kind]&&typeof x.id==='string'&&!NEWS.gone[x.id]&&(x.kind==='important'||h.indexOf(x.id)<0);});}
function newsText(x){var tx=x&&x.text&&typeof x.text==='object'?x.text:{};var ru=typeof tx.ru==='string'?tx.ru:'',en=typeof tx.en==='string'?tx.en:'';return t(ru||en,en||ru);}
function newsShort(v){var m=/-(\d{1,5})$/.exec(String(v||''));return m?'-'+m[1]:String(v||'');}
function newsUpd(){var v=NEWS.v;return v&&v.on===true&&v.update&&typeof v.update==='object'&&typeof v.update.version==='string'?v.update:null;}
function newsLink(u){return typeof u==='string'&&/^https:\/\/(github\.com\/HomenSAI|homensai\.github\.io)(\/[A-Za-z0-9._~\/#?=&+-]*)?$/.test(u)&&u.indexOf('..')<0?u:'';}
function newsPad(n){return (n<10?'0':'')+n;}
function newsWhen(iso){var d=new Date(typeof iso==='string'?iso:NaN);return isNaN(d.getTime())?'—':newsPad(d.getDate())+'.'+newsPad(d.getMonth()+1)+' '+newsPad(d.getHours())+':'+newsPad(d.getMinutes());}
function newsHM(sec){var d=new Date(sec*1000);return isNaN(d.getTime())?'—':newsPad(d.getHours())+':'+newsPad(d.getMinutes());}
function newsMQ(q){try{return typeof window.matchMedia==='function'&&window.matchMedia(q).matches;}catch(e){return false;}}
function newsMode(){if(newsMQ('(max-width: 640px)'))return 'phone';if(NEWS.paused||newsMQ('(prefers-reduced-motion: reduce)'))return 'still';return 'run';}
/* the module status (news.n moved / due) -> one news_get at a time; the page asks for a fetch once per open when due */
function newsPoll(){var s=(typeof ovSt==='function'&&ovSt())||{},b=s.news&&typeof s.news==='object'?s.news:null;
  if(!b||NEWS.busy||(NEWS.fail&&Date.now()-NEWS.t<60000))return;  // a failed read is retried at most once a minute
  if(b.on!==true){if(NEWS.v&&NEWS.v.on!==false)NEWS.v={on:false,items:[]};return;}
  if(b.due===true&&!NEWS.asked){NEWS.asked=true;newsCheck('page');return;}
  if(NEWS.n!==b.n||(Date.now()-NEWS.t>1800000))newsGet();}
function newsTake(v){var ok=!!v&&typeof v==='object'&&!Array.isArray(v);if(ok){NEWS.v=v;NEWS.n=v.n;}NEWS.fail=!ok;NEWS.t=Date.now()||1;}
function newsGet(){NEWS.busy=true;
  var done=function(r){NEWS.busy=false;newsTake(r&&r.news);newsTimer();if(typeof paintLive==='function')paintLive();};
  try{rpcCall('ownvpn_view',['action'])('news_get').then(done,function(){done(null);});}catch(e){done(null);}}
function newsCheck(by){if(NEWS.chk)return;NEWS.chk=true;
  var done=function(r){NEWS.chk=false;if(r&&r.news)newsTake(r.news);
    if(by==='owner'){if(r&&r.done===true)toast(t('Проверка запущена — ответ через VPN появится здесь','The check started - the answer through the VPN appears here'));
      else if(r&&r.why==='rate')toast(t('Слишком часто: повторите через ','Too often: try again in ')+(Number(r.wait)||60)+t(' с',' s'));
      else if(r&&r.why==='running')toast(t('Проверка уже идёт','A check is already running'));
      else if(r&&r.why==='off')toast(t('Новости выключены в настройках','The news are off in the settings'));
      else toast(t('Проверку не удалось запустить','The check could not start'));}
    if(typeof paintLive==='function')paintLive();};
  try{rpcCall('ownvpn',['action','by'])('news_check',by).then(done,function(){done(null);});}catch(e){done(null);}}
/* the turn every 8 s (phone, reduced motion, ❚❚ - not while the desktop line runs) */
function newsTimer(){if(NEWS.timer)return;NEWS.timer=setTimeout(function(){NEWS.timer=0;var n=newsItems().length;
  if(n>1&&!NEWS.paused&&newsMode()!=='run'){NEWS.i=(NEWS.i+1)%n;if(typeof paintLive==='function')paintLive();}if(n>0)newsTimer();},8000)||0;}
function newsPill(x,small){var k=NEWS_KIND[x.kind];return '<span class="hvn-pill '+k[2]+(small?' sm':'')+'" data-kind="'+esc(x.kind)+'">'+esc(t(k[0],k[1]))+'</span>';}
function newsDur(chars){var s=Math.ceil((chars*7+900)/40/10)*10;return Math.max(20,Math.min(120,s));}
function newsBtn(n,label,title,extra){return '<button type="button" class="hvn-ico" data-act="news" data-n="'+n+'" title="'+esc(title)+'" aria-label="'+esc(title)+'"'+(extra||'')+'>'+label+'</button>';}
function newsLineHTML(){
  newsPoll();
  var items=newsItems(),n=items.length;if(!n)return '';
  if(NEWS.i>=n)NEWS.i=0;
  var cur=items[NEWS.i],mode=newsMode(),up=newsUpd();
  var act=cur.kind==='ready'&&up&&cur.version===up.version?'<button type="button" class="hvn-act" data-act="news" data-n="upd">'+esc(t('Обновить до ','Update to ')+newsShort(up.version))+'</button>':'';
  var cnt='<span class="hvn-cnt" data-news-count>'+(NEWS.i+1)+' / '+n+'</span>';
  var lane;
  if(mode==='run'){var order=items.slice(NEWS.i).concat(items.slice(0,NEWS.i)),chars=0;
    var run=order.map(function(x,k){var s=newsText(x);chars+=s.length+4;return (k?'<span class="hvn-sep" aria-hidden="true">◆</span>'+newsPill(x,true)+' ':'')+(x.kind==='ready'?'<b>'+esc(s)+'</b>':esc(s));}).join('');
    lane='<div class="hvn-lane run"><span class="hvn-run hvn-d'+newsDur(chars)+'">'+run+'</span></div>';}
  else lane='<div class="hvn-lane"><span class="hvn-one" aria-live="polite">'+(cur.kind==='ready'?'<b>'+esc(newsText(cur))+'</b>':esc(newsText(cur)))+'</span></div>';
  // a12-110 integ: the phone form has ☰ too - without it the panel «Новости и обновления» and «Проверить сейчас» were unreachable on a phone
  var tools=(mode==='phone'?newsBtn('prev','‹',t('Предыдущая новость','Previous news'))+newsBtn('next','›',t('Следующая новость','Next news'))+
      newsBtn('panel','☰',t('Все новости','All news'),' aria-expanded="'+NEWS.panel+'"'):
      newsBtn('pause',NEWS.paused?'▶':'❚❚',NEWS.paused?t('Продолжить','Resume'):t('Пауза','Pause'),' aria-pressed="'+NEWS.paused+'"')+newsBtn('panel','☰',t('Все новости','All news'),' aria-expanded="'+NEWS.panel+'"'))+
    newsBtn('close','✕',cur.kind==='important'?t('Скрыть до следующего открытия страницы','Hide until the next page open'):t('Скрыть эту новость','Hide this news'));
  var line=mode==='phone'?'<div class="hvn phone'+(NEWS.paused?' paused':'')+'" role="region" aria-label="'+esc(t('Новости и обновления','News and updates'))+'" data-news-mode="phone">'+newsPill(cur)+cnt+'<span class="fx1"></span>'+tools+lane+act+'</div>':
    '<div class="hvn'+(NEWS.paused?' paused':'')+'" role="region" aria-label="'+esc(t('Новости и обновления','News and updates'))+'" data-news-mode="'+mode+'">'+newsPill(cur)+lane+act+cnt+tools+'</div>';
  return line+(NEWS.panel?newsPanelHTML():'');
}
function newsPanelHTML(){var v=NEWS.v||{},items=newsArr(v.items),up=newsUpd();
  var via=v.via==='gl'?t('через VPN GL','through GL\'s VPN'):t('через VPN','through the VPN');
  var head='<h3>'+t('Новости и обновления','News and updates')+' <span class="tiny mute" data-news-checked>· '+(typeof v.t==='number'?t('проверено ','checked ')+newsHM(v.t)+' '+via:t('ещё не проверено','not checked yet'))+
    ' · '+t('источник GitHub ','source GitHub ')+'<span class="mono">'+esc(String(v.src||''))+'</span></span></h3>';
  var fail=v.why&&NEWS_WHY[v.why]?'<p class="small" data-news-why="'+esc(v.why)+'">'+codeFull('VPN-OWN-496')+' — '+esc(t(NEWS_WHY[v.why][0],NEWS_WHY[v.why][1]))+(typeof v['try']==='number'?' ('+newsHM(v['try'])+')':'')+'</p>':'';
  var rows=items.filter(function(x){return x&&NEWS_KIND[x.kind];}).map(function(x){var l=newsLink(x.link);
    var right=x.kind==='ready'&&up&&x.version===up.version?'<button type="button" class="hvn-act" data-act="news" data-n="upd">'+t('Обновить','Update')+'</button>':l?'<a class="hvn-more" href="'+esc(l)+'" target="_blank" rel="noopener noreferrer">'+t('подробнее ›','more ›')+'</a>':'';
    return '<div class="hvn-row" data-news-id="'+esc(x.id)+'">'+newsPill(x)+'<span class="tiny mute">'+esc(newsWhen(x.date))+'</span><span>'+(x.version?'<b>'+esc(newsShort(x.version))+'</b> — ':'')+esc(newsText(x))+'</span>'+right+'</div>';}).join('');
  var dis=NEWS.chk||v.running===true||(Number(v.wait)>0);
  return '<section class="card hvn-panel" data-news-panel>'+head+fail+(rows||'<p class="small mute">'+t('Новостей нет.','No news.')+'</p>')+
    '<p class="mt8"><button type="button" class="btn sm" data-act="news" data-n="check"'+(dis?' disabled':'')+'>↻ '+t('Проверить сейчас','Check now')+'</button>'+
    (v.running===true?' <span class="tiny mute">'+t('проверка идёт…','checking…')+'</span>':'')+'</p></section>';}
/* the window «Обновление»: never installs; the link only after «Я понимаю риски» while the package is not signed */
function newsUpdateHTML(up){var ch=up.channel==='alpha'?t('альфа (тестовые версии)','alpha (test versions)'):t('стабильный','stable');
  var text=newsText(up),l=newsLink(up.link),sha=typeof up.sha256==='string'&&/^[0-9a-f]{64}$/.test(up.sha256)?up.sha256:'',signed=typeof up.sig==='string'&&up.sig!=='';
  return '<dl class="kv small"><dt>'+t('Версия','Version')+'</dt><dd class="mono" data-upd-version>'+esc(up.version)+'</dd><dt>'+t('Канал','Channel')+'</dt><dd>'+esc(ch)+'</dd>'+
    '<dt>'+t('Установлена','Installed')+'</dt><dd class="mono">'+esc(String((NEWS.v||{}).installed||'—'))+'</dd><dt>'+t('Дата','Date')+'</dt><dd>'+esc(String(up.date||'—'))+'</dd>'+
    '<dt>SHA-256</dt><dd class="mono" data-upd-sha>'+(sha?esc(sha):t('не указан','not given'))+'</dd>'+
    '<dt>'+t('Подпись','Signature')+'</dt><dd data-upd-sig="'+(signed?'unverified':'none')+'">'+(signed?t('есть, но не проверена: ключа проверки в этой версии нет','present but not verified: this version has no key to check it'):t('отсутствует: ключи подписи ещё не выпущены','missing: the signing keys are not issued yet'))+'</dd></dl>'+
    (text?'<p><b>'+t('Что изменилось','What changed')+':</b> '+esc(text)+'</p>':'')+
    '<p class="note warn small" data-upd-risk>'+t('Пакет не подписан ключом владельца: страница не может доказать, что файл по ссылке — подлинный. Ничего не устанавливается само. Перед установкой сверьте SHA-256 файла, сохраните резервную копию настроек; совместимость прошивки, место и копия проверяются при установке как обычно.',
      'The package is not signed with the owner\'s key: the page cannot prove the file behind the link is genuine. Nothing is installed by itself. Before installing compare the SHA-256 of the file and keep a backup of the settings; the firmware compatibility, the free room and the backup are checked at the install as usual.')+'</p>'+
    '<label class="small"><input type="checkbox" data-act="news" data-n="ack"'+(NEWS.ack?' checked':'')+'> '+t('Я понимаю риски','I understand the risks')+'</label>'+
    '<p class="mt8"><a class="btn sm" data-news-link data-act="news" data-n="link" target="_blank" rel="noopener noreferrer"'+(NEWS.ack&&l?' href="'+esc(l)+'"':' aria-disabled="true"')+'>'+t('Открыть страницу выпуска','Open the release page')+'</a></p>';}
function newsUpdate(){var up=newsUpd();if(!up)return;NEWS.ack=false;
  modal({title:t('Обновление','Update')+' · '+esc(newsShort(up.version)),body:'<div data-news-upd>'+newsUpdateHTML(up)+'</div>',buttons:[{t:t('Закрыть','Close')}]});}
function newsAck(on){NEWS.ack=!!on;var up=newsUpd(),l=up&&newsLink(up.link),a=HV.root&&$('[data-news-link]',HV.root);if(!a)return;
  if(NEWS.ack&&l){a.setAttribute('href',l);a.removeAttribute('aria-disabled');}else{a.removeAttribute('href');a.setAttribute('aria-disabled','true');}}
function newsAct(a,e){var n=a.getAttribute('data-n'),items=newsItems(),cur=items[NEWS.i];
  if(n==='ack'){newsAck(a.checked);return;}
  if(n==='link'){if(a.getAttribute('aria-disabled')==='true'&&e&&e.preventDefault)e.preventDefault();return;}
  if(e&&e.preventDefault)e.preventDefault();
  if(n==='pause')NEWS.paused=!NEWS.paused;
  else if(n==='panel')NEWS.panel=!NEWS.panel;
  else if(n==='prev'&&items.length)NEWS.i=(NEWS.i-1+items.length)%items.length;
  else if(n==='next'&&items.length)NEWS.i=(NEWS.i+1)%items.length;
  else if(n==='close'&&cur){if(cur.kind==='important')NEWS.gone[cur.id]=true;else newsHide(cur.id);NEWS.i=0;}
  else if(n==='check'){newsCheck('owner');return;}
  else if(n==='upd'){newsUpdate();return;}
  if(typeof paintLive==='function')paintLive();}
B['news.line']=newsLineHTML;
