/* a13-158 «Нейро» (owner 27.12.2026: «кнопочка мозг нарисован, клацаю, то разворачивается и показано, как идет обучение, и табличка»; the
   mockup private/neuro-158/design/index.html): the brain in the header opens the panel under it. Main view = «Мозг и серверы», beside it
   «Живая сеть» and «Самописец». Data: RPC ownvpn_state {part:'neuro'} -> {neuro:{w: the 61 numbers of the net in use, log: the last checks it
   learned from {t,s,y,by,p:[rule,counter,net,student],h: the outputs of the 6 neurons,x: the 8 signs,ev}, learned, start, gen, champ, duel,
   saved, now, lab}} (py/ov_neurod.py view). It is read only while the panel is open. The picture replays the last REAL check: nothing is
   invented; the sentence under it says when it was. This net decides nothing. a13-161: neuro.council = the two teams of nets whose neurons are
   the scientific methods (py/ov_councild.py view): team A orders the equal spare servers, team B tunes its parameters and takes over by its judge. */
var NR={open:null,view:null,v:null,t:0,busy:false,fail:false,ph:0,was:0,raf:0,pause:false,g:null,last:null,rest:0,hgt:{},cells:null};
var NR_OPEN='homensai-vpn-neuro-open',NR_VIEW='homensai-vpn-neuro-view',NR_EVERY=20000;
var NR_VIEWS=[['b','Мозг и серверы','Brain and servers'],['a','Живая сеть','Live net'],['c','Самописец','Recorder']];
var NR_SIGN=[['Ответы за 6 часов','Answers in 6 hours'],['Ответы за сутки','Answers in a day'],['Давность ответа','Time since an answer'],['Давность отказа','Time since a refusal'],
  ['Потери сейчас','Losses now'],['Потери раньше','Losses before'],['Отказы у соседей','Refusals nearby'],['Мало данных','Little data']];
var NR_C={yes:'#62b5ff',no:'#ff9a4d',gold:'#ffe08a',good:'#4fd483',red:'#ff7b72'};
function nrClamp(v,a,b){return v<a?a:v>b?b:v;}
function nrPc(v){return Math.round(v*100)+' %';}
function nrArr(x){return Array.isArray(x)?x:[];}  // the Lua twin writes an empty list as {}
function nrNum(v){return typeof v==='number'&&isFinite(v);}
function nrIsOpen(){if(NR.open===null)NR.open=store.get(NR_OPEN,'0')==='1';return NR.open;}
function nrView(){if(NR.view===null){var k=store.get(NR_VIEW,'b');NR.view=k==='a'||k==='c'?k:'b';}return NR.view;}
function nrCalm(){try{return typeof window.matchMedia==='function'&&window.matchMedia('(prefers-reduced-motion: reduce)').matches;}catch(e){return false;}}
/* ---- the net: the formulas of ov_neuro ---- */
function nrT(z){return z<=-3?-1:z>=3?1:z*(27+z*z)/(27+9*z*z);}
function nrFwd(w,x){var j,i,s,hs=[],z=w[60]/4096;for(j=0;j<6;j++){s=w[j*9+8]/4096;for(i=0;i<8;i++)s+=w[j*9+i]/4096*x[i];hs.push(nrT(s));z+=w[54+j]/4096*hs[j];}
  return {hs:hs,p:nrClamp(0.5+0.5*nrT(z/2),0.02,0.98)};}
/* ---- the data ---- */
function nrRow(r){return !!r&&typeof r==='object'&&nrNum(r.t)&&typeof r.s==='string'&&(r.y===0||r.y===1)&&nrArr(r.p).length===4&&r.p.every(nrNum)&&nrArr(r.h).length===6&&r.h.every(nrNum)&&nrArr(r.x).length===8&&r.x.every(nrNum);}
function nrIs(a,b){return a.t===b.t&&a.s===b.s;}  // the same check in another answer of the router
function nrMade(w,r){var f=nrFwd(w,r.x);return Math.abs(f.p-r.p[2])<0.05&&f.hs.every(function(v,i){return Math.abs(v-r.h[i])<0.05;});}  // did THESE weights make the forecast? (a replaced net did not)
function nrTake(v){var ok=!!v&&typeof v==='object'&&nrArr(v.w).length===61&&v.w.every(nrNum)&&nrNum(v.learned);
  if(ok){v.log=nrArr(v.log).filter(nrRow);NR.v=v;var n=v.log[v.log.length-1]||null;
    if(!n||!NR.last||nrCalm()){NR.last=n;NR.next=null;}else if(!nrIs(n,NR.last))NR.next=n;}  // a new check starts with the next turn of the picture (without motion: at once)
  NR.fail=!ok;NR.t=Date.now()||1;}
function nrPoll(){if(!nrIsOpen()||NR.busy||NR.t&&Math.abs(Date.now()-NR.t)<NR_EVERY||typeof document!=='undefined'&&document.hidden)return;
  NR.busy=true;var done=function(r){NR.busy=false;nrTake(r&&r.neuro);if(typeof paintLive==='function')paintLive();};
  try{rpcCall('ownvpn_state',['part'])('neuro').then(done,function(){done(null);});}catch(e){done(null);}}
function nrName(s){var x=INFO_SRV[s],n=String(x&&(x.name||x.host)||s);return /^[\d.:]+$/.test(n)?n:n.split('.')[0];}  // the picture: de1502, not de1502.nordvpn.com (the tables say it whole)
function nrWhen(sec){var d=new Date(sec*1000),p=function(n){return (n<10?'0':'')+n;};return isNaN(d.getTime())?'—':p(d.getHours())+':'+p(d.getMinutes());}
function nrServers(){var o=[],seen={},l=NR.v?NR.v.log:[],i;for(i=l.length-1;i>=0&&o.length<8;i--)if(!seen[l[i].s]){seen[l[i].s]=1;o.push(l[i]);}
  return o.sort(function(a,b){return a.s<b.s?-1:a.s>b.s?1:0;});}
/* ---- the texts (each part is written only when it changed: the canvas stays) ---- */
function nrAgo(sec){return sec<90?t('только что','just now'):sec<5400?Math.round(sec/60)+t(' мин',' min'):sec<129600?Math.round(sec/3600)+t(' ч',' h'):Math.round(sec/86400)+t(' дн',' d');}
function nrFactsHTML(v){var f=[['6',t('нейронов работает','neurons at work')],['54',t('связи между ними','links between them')],['61',t('число сеть меняет, когда учится','numbers change as it learns')],
    [Number(v.learned).toLocaleString(locale==='en'?'en':'ru'),v.start>0&&v.learned>=v.start?t('проверок пройдено, здесь: ','checks learned, here: ')+(v.learned-v.start):t('проверок пройдено','checks learned')],
    [String(v.gen),t('поколение сети','generation of the net')],
    [nrNum(v.saved)&&nrNum(v.now)?nrAgo(Math.max(0,v.now-v.saved)):'—',t('с последней записи в память роутера','since it was saved in the router')]];
  return f.map(function(a){return '<div><b>'+esc(a[0])+'</b><span>'+esc(a[1])+'</span></div>';}).join('');}
var NR_FEW=10;  // fewer refusals among the kept checks: nothing can be judged, «always yes» guesses as well as anybody
function nrScore(v){var who=[[t('Обычное правило','The plain rule'),0],[t('Счётчик ответов','Answer counter'),1],[t('Нейросеть','Neural net'),2]];if(v.champ)who.push([t('Ученик (новая сеть)','Student (the next net)'),3]);who.push([t('Всегда «ответит»','Always «it answers»'),-1]);
  var l=v.log;return who.map(function(w){var h=0,e=0,q=0;l.forEach(function(r){var p=w[1]<0?0.98:r.p[w[1]];if((p>0.5?1:0)===r.y)h++;e+=Math.abs(p-r.y);q+=(p-r.y)*(p-r.y);});
    return {n:w[0],h:l.length?h/l.length:null,e:l.length?e/l.length:null,q:l.length?q/l.length:null};});}
function nrRefused(v){return v.log.filter(function(r){return r.y===0;}).length;}
/* does the net help: its squared errors against the two forecasters that need no net (the counter of answers and «always yes»), on the same
   checks, each forecast made before the answer was known */
function nrVerdict(R,n,no){if(n<20)return t('Пока '+n+' проверок: для вывода нужно хотя бы 20.',n+' checks so far: at least 20 are needed to judge.');
  var head=t('Последние '+n+' проверок, отказов среди них: '+no+'. ','The last '+n+' checks, refusals among them: '+no+'. ');
  if(no<NR_FEW||n-no<NR_FEW)return head+t('Судить о пользе сети рано: пока почти все проверки кончаются одинаково, угадать их можно без всякой сети. Нужно хотя бы '+NR_FEW+' отказов и '+NR_FEW+' ответов.','Too early to judge the net: nearly all checks end the same way, no net is needed to guess them. At least '+NR_FEW+' refusals and '+NR_FEW+' answers are needed.');
  var base=Math.min(R[1].q,R[R.length-1].q),gain=base>0?Math.round((1-R[2].q/base)*100):0;
  return head+(gain>=5?t('Польза есть: промахи нейросети на '+gain+' % меньше, чем у лучшего из простых способов.','It helps: the net misses '+gain+' % less than the best simple method.'):
    t('Пользы пока не видно: нейросеть не точнее простого счётчика ответов.','No use seen yet: the net is no more exact than a plain counter of answers.'));}
function nrDuelHTML(v){var R=nrScore(v),n=v.log.length,no=nrRefused(v),best=null;if(n>=20&&no>=NR_FEW&&n-no>=NR_FEW)R.forEach(function(r){if(!best||r.q<best.q)best=r;});
  var h='<table><thead><tr><th>'+t('Кто','Who')+'</th><th class="n">'+t('Верно','Right')+'</th><th class="n">'+t('Средняя ошибка','Mean error')+'</th></tr></thead><tbody>'+R.map(function(r){
    return '<tr'+(r===best?' class="nr-win"':'')+'><td>'+esc(r.n)+(r===best?'<small>'+t('точнее всех','the most exact')+'</small>':'')+'</td><td class="n">'+(r.h===null?'—':nrPc(r.h))+'</td><td class="n">'+(r.e===null?'—':(r.e*100).toFixed(1).replace('.',locale==='en'?'.':',')+' %')+'</td></tr>';}).join('')+'</tbody></table>';
  var q=nrArr(v.duel),need=q[2]||20;
  h+='<p class="small mute mt8">'+nrVerdict(R,n,no)+(best?' '+t('«Точнее всех» считается так, что большие промахи весят больше.','«The most exact» is counted so that large misses weigh more.'):'')+'</p>';
  if(nrNum(q[0])&&nrNum(q[1]))h+='<p class="small mute">'+t('Ученик сменит сеть, если его ошибки в квадрате хотя бы на 5 % меньше, чем у правила, нынешней и прежней сети (большие промахи весят больше). До сравнения: ответов ','The student replaces the net if its squared errors are at least 5 % smaller than those of the rule, the present and the former net (large misses weigh more). Until the comparison: answers ')+Math.min(q[1],need)+t(' из ',' of ')+need+t(', отказов ',', refusals ')+Math.min(q[0],need)+t(' из ',' of ')+need+'.</p>';
  return h;}
function nrSigns(v){var rows=v.log.slice(-60);return NR_SIGN.map(function(n,i){var s=0;rows.forEach(function(r){var a=r.x.slice(),b=r.x.slice();a[i]=0.8;b[i]=-0.8;s+=nrFwd(v.w,a).p-nrFwd(v.w,b).p;});return rows.length?s/rows.length:null;});}
function nrSigHTML(v){var S=nrSigns(v);if(S[0]===null)return '<p class="small mute">'+t('Появится после первой проверки.','Appears after the first check.')+'</p>';
  return '<div class="nr-sig">'+NR_SIGN.map(function(n,i){var e=S[i],k=Math.round(e*100);return '<span>'+t(n[0],n[1])+'</span><span class="nr-bar" aria-hidden="true"><i class="'+(e<0?'nr-no':'nr-yes')+'" data-nr-e="'+e.toFixed(3)+'"></i></span><span class="n">'+(k>0?'+':k<0?'−':'')+Math.abs(k)+' %</span>';}).join('')+'</div>'+
    '<div class="nr-key"><span><i class="nr-no"></i>'+t('чем больше, тем вернее отказ','the more, the likelier a refusal')+'</span><span><i class="nr-yes"></i>'+t('чем больше, тем вернее ответ','the more, the likelier an answer')+'</span></div>';}
function nrRecHTML(v){var l=v.log.slice(-6).reverse();if(!l.length)return '<p class="small mute">'+t('Проверок ещё не было.','No checks yet.')+'</p>';
  return '<table><thead><tr><th class="nr-time">'+t('Время','Time')+'</th><th>'+t('Сервер','Server')+'</th><th class="n">'+t('Правило','Rule')+'</th><th class="n">'+t('Сеть','Net')+'</th><th>'+t('На деле','In fact')+'</th><th>'+t('Точнее','Closer')+'</th></tr></thead><tbody>'+l.map(function(r){
    var d=Math.abs(r.p[2]-r.y)-Math.abs(r.p[0]-r.y);return '<tr><td class="nr-time">'+nrWhen(r.t)+'</td><td>'+esc(evSrvName(r.s))+'</td><td class="n">'+nrPc(r.p[0])+'</td><td class="n">'+nrPc(r.p[2])+'</td><td class="'+(r.y?'nr-y':'nr-x')+'">'+(r.y?t('ответил','answered'):t('нет ответа','no answer'))+'</td><td class="nr-nw">'+(d<-0.005?t('сеть','net'):d>0.005?t('правило','rule'):t('поровну','level'))+'</td></tr>';}).join('')+'</tbody></table>';}
/* a13-161: the two teams. A judge j = {n events, d the lead of B, v its spread, on}: B gets the word at d > 3 sqrt(v) */
var NR_METH=[['Возраст линии','Age of the line'],['Память сервера','Memory of the server'],['Память туннеля','Memory of the tunnel'],['Потери за час','Losses in an hour'],['Повторный толчок','Aftershock'],['Доля потерь','Share of losses'],
  ['Рост отклика','Rise of the delay'],['Молчат соседи','Silent neighbours'],['Час суток','Hour of the day'],['Протокол','Protocol'],['Две прошлые тревоги','The last two alarms'],['Обычный отклик','Usual delay']];
function nrDec(x,n){return x.toFixed(n).replace('.',locale==='en'?'.':',').replace('-','−');}
function nrCouncil(v){var c=v&&v.council,b=c&&c.rival,j=function(x){return !!x&&nrNum(x.n)&&nrNum(x.d)&&nrNum(x.v);},l=function(x,n){return nrArr(x).length===n&&x.every(nrNum);};
  return c&&b&&l(c.w,12)&&nrNum(c.n)&&nrNum(c.hit)&&j(b.jc)&&j(b.ja)&&l(b.mem,2)&&l(b.elo,2)&&nrArr(b.al).length===12&&b.al.every(function(x){return l(x,3);})?c:null;}
function nrJudge(name,j,acts){var z=j.v>0?j.d/Math.sqrt(j.v):0,lead=j.n<20?t('мало событий','few events'):Math.abs(z)<1?t('поровну','even'):z>0?t('впереди Б','B leads'):t('впереди А','A leads');
  return '<tr><td>'+name+'</td><td class="n">'+j.n+'</td><td class="n">'+nrDec(z,1)+'<small>'+lead+'</small></td><td><b>'+(!acts?'—':j.on?t('Б','B'):t('А','A'))+'</b></td></tr>';}
function nrTeamHTML(v){var c=nrCouncil(v);if(!c)return '<p class="small mute">'+t('Данных ещё нет.','No data yet.')+'</p>';var b=c.rival;
  return '<table><thead><tr><th>'+t('Вопрос','Question')+'</th><th class="n">'+t('Событий','Events')+'</th><th class="n">'+t('Перевес Б','Lead of B')+'</th><th>'+t('Решает','Decides')+'</th></tr></thead><tbody>'+
    nrJudge(t('Какой сервер ответит','Which server answers'),b.jc,true)+nrJudge(t('Начинается ли сбой','Does an outage begin'),b.ja,false)+'</tbody></table>'+
    '<p class="small mute mt8">'+t('А: настройки методов постоянные. Б: подбирает их сама. Б начнёт выбирать порядок серверов при перевесе больше 3 и не раньше 100 событий.','A: the parameters of the methods are constant. B tunes them itself. B starts to order the servers at a lead above 3 and not before 100 events.')+'</p>'+
    '<p class="small mute">'+(c.on?t('Порядок запасных серверов: по оценке совета.','The order of the spare servers: by the score of the council.'):t('Совет выключен в настройках: порядок по скорости ответа, сети только учатся.','The council is off in the settings: the order by the speed of the answer, the nets only learn.'))+
    ' '+t('Прогноз сбоя ничего не переключает.','The outage forecast switches nothing.')+'</p>'+nrSkillHTML(c)+nrAlarmHTML(c);}
/* does the outage forecast of team A help: its squared errors against the plain share of outages (err / plain = means over all events) */
function nrSkillHTML(c){if(!nrNum(c.n)||!nrNum(c.hit)||c.n<20||c.hit<5||c.n-c.hit<5||!nrNum(c.err)||!nrNum(c.plain)||c.plain<=0)
    return '<p class="small mute">'+t('Польза прогноза сбоя: судить рано (нужно хотя бы 20 событий, из них 5 сбоев и 5 ложных тревог).','Use of the outage forecast: too early (at least 20 events, 5 of them outages and 5 false alarms).')+'</p>';
  var g=Math.round((1-c.err/c.plain)*100),head=t('Прогноз сбоя: событий '+c.n+', из них настоящих сбоев '+c.hit+'. ','Outage forecast: '+c.n+' events, '+c.hit+' of them real outages. ');
  return '<p class="small mute">'+head+(g>=5?t('Польза есть: промахи на '+g+' % меньше, чем у простой доли сбоев.','It helps: it misses '+g+' % less than the plain share of outages.'):
    t('Пользы пока не видно: прогноз не точнее простой доли сбоев.','No use seen yet: no more exact than the plain share of outages.'))+'</p>';}
function nrAlarmHTML(c){var l=nrArr(c.log).filter(function(r){return !!r&&nrNum(r.t)&&typeof r.s==='string'&&nrNum(r.p)&&nrNum(r.r)&&(r.y===0||r.y===1);}).slice(-5).reverse();
  if(!l.length)return '<p class="small mute">'+t('Потерянных проб на рабочих линиях ещё не было.','No lost probes on the working lines yet.')+'</p>';
  return '<table><thead><tr><th>'+t('Потеряна проба','A lost probe')+'</th><th class="n">'+t('А: сбой','A: outage')+'</th><th class="n">'+t('Б: сбой','B: outage')+'</th><th>'+t('На деле','In fact')+'</th></tr></thead><tbody>'+l.map(function(r){
    return '<tr><td>'+nrWhen(r.t)+' '+esc(evSrvName(r.s))+'</td><td class="n">'+nrPc(r.p)+'</td><td class="n">'+nrPc(r.r)+'</td><td class="'+(r.y?'nr-x':'nr-y')+'">'+(r.y?t('сбой','outage'):t('нет сбоя','no outage'))+'</td></tr>';}).join('')+'</tbody></table>';}
function nrMethHTML(v){var c=nrCouncil(v);if(!c)return '<p class="small mute">'+t('Данных ещё нет.','No data yet.')+'</p>';var b=c.rival,row=function(n,w,m,k,mv){return '<tr><td>'+n+'</td><td class="n">'+w+'</td><td class="n">'+m+'</td><td class="n">'+k+'</td><td class="n nr-time">'+mv+'</td></tr>';};
  return '<table><thead><tr><th>'+t('Метод = нейрон','Method = neuron')+'</th><th class="n">'+t('Вес А','Weight, A')+'</th><th class="n">'+t('Память Б','Memory, B')+'</th><th class="n">'+t('Доверие Б','Trust, B')+'</th><th class="n nr-time">'+t('Смен','Moves')+'</th></tr></thead><tbody>'+
    NR_METH.map(function(n,i){var x=b.al[i];return row(t(n[0],n[1]),nrDec(c.w[i],2),nrDec(x[0],0)+t(' сл.',' ev.'),nrDec(x[1],1),x[2]);}).join('')+
    '</tbody></table><p class="small mt8">'+t('Выбор сервера: помнит ответы около ','The choice of a server: remembers the answers for about ')+nrDec(b.mem[0],0)+t(' ч, шаг рейтинга Эло ',' h, the step of the Elo rating is ')+nrDec(b.elo[0],3)+t('. Настройки менялись ','. The parameters moved ')+(b.mem[1]+b.elo[1])+t(' раз.',' times.')+'</p>'+
    '<p class="small mute">'+t('Память: на сколько прошлых случаев метод опирается. Доверие: сколько случаев нужно, чтобы метод поверил себе.','Memory: how many past events the method relies on. Trust: how many events it needs before it believes itself.')+'</p>';}
function nrNoteHTML(v){var s=typeof ovSt==='function'&&ovSt()||{},off=s.mode&&s.mode!=='on',o=[t('Сеть из 6 нейронов только учится. Порядок запасных серверов задаёт совет методов.','The net of 6 neurons only learns. The council of methods sets the order of the spare servers.')];
  if(off)o.push(t('Сейчас «Свой VPN» не включён, поэтому сеть не учится.','«Own VPN» is not on now, so the net does not learn.'));
  if(v&&v.lab)o.push(t('Идёт испытание со сбоями: такие проверки в обучение не идут.','A fault test is running: such checks teach nothing.'));
  if(NR.fail)o.push(t('Роутер не ответил, повтор через 20 секунд.','The router did not answer, trying again in 20 seconds.'));return o.join(' ');}
function nrSum(r){return nrWhen(r.t)+' · '+evSrvName(r.s)+': '+t('сеть ждала ответ на ','the net expected an answer at ')+nrPc(r.p[2])+t(', правило на ',', the rule at ')+nrPc(r.p[0])+'. '+(r.y?t('Сервер ответил.','It answered.'):t('Сервер не ответил.','It did not answer.'));}
function nrNow(){var r=NR.last,ph=NR.ph;if(!NR.v)return NR.fail?t('Данных нет: роутер не ответил.','No data: the router did not answer.'):t('Загрузка…','Loading…');
  if(!r)return t('Проверок ещё не было. Роутер сам проверяет запасные серверы раз в несколько минут.','No checks yet. The router checks the spare servers by itself every few minutes.');
  var n=evSrvName(r.s),w=nrWhen(r.t)+' · ';
  if(nrCalm())return nrSum(r);
  return w+(ph<0.28?t('Берёт 8 признаков сервера ','Takes 8 signs of the server ')+n+'.':ph<0.62?t('Прогноз: ответит с вероятностью ','Forecast: it answers with probability ')+nrPc(r.p[2])+t('. Правило считает ','. The rule says ')+nrPc(r.p[0])+'.':
    ph<0.72?n+(r.y?t(' ответил.',' answered.'):t(' не ответил.',' did not answer.')):r.ev==='promote'?t('Ученик оказался точнее и стал новой сетью.','The student proved more exact and became the new net.'):r.ev==='drop'||r.ev==='back'?t('Сеть уступила в сравнении, её заменили.','The net lost the comparison and was replaced.'):t('Учится: поправляет свои 61 число по этому ответу.','Learns: corrects its 61 numbers by this answer.'));}
function nrParts(){var v=NR.v,o={note:nrNoteHTML(v)};if(v){o.facts=nrFactsHTML(v);o.duel=nrDuelHTML(v);o.sig=nrSigHTML(v);o.rec=nrRecHTML(v);o.team=nrTeamHTML(v);o.meth=nrMethHTML(v);}return o;}
function nrSec(k,ru,en,wide){return '<section'+(wide?' class="nr-wide"':'')+'><h3>'+t(ru,en)+'</h3><div data-nr="'+k+'"></div></section>';}
function nrPanelHTML(){nrPoll();if(!nrIsOpen())return '';var k=nrView(),facts='<div class="nr-facts" data-nr="facts"></div>',
    duel=nrSec('duel','Кто угадывает лучше','Who guesses better'),sig=nrSec('sig','Чему научилась','What it has learned'),rec=nrSec('rec','Последние проверки','The last checks',k!=='b'),
    name=NR_VIEWS.filter(function(x){return x[0]===k;})[0],
    pic='<div><div class="nr-pic" data-nr-pic><canvas role="img" aria-label="'+esc(t('Картинка: ','Picture: ')+t(name[1],name[2]))+'"></canvas></div><p class="nr-now" data-nr-now></p><p class="vh" aria-live="polite" data-nr-say></p></div>';
  return '<section class="card nr-panel" data-nr-panel="'+k+'" aria-label="'+t('Нейро','Neuro')+'"><div class="nr-top"><h2>'+t('Нейро','Neuro')+'</h2><span class="seg" role="group" aria-label="'+t('Картинка','Picture')+'">'+
    NR_VIEWS.map(function(x){return '<button type="button" data-act="neuro" data-n="'+x[0]+'" aria-pressed="'+(x[0]===k)+'">'+t(x[1],x[2])+'</button>';}).join('')+'</span>'+
    '<button type="button" class="iconbtn" data-act="neuro" data-n="pause" aria-pressed="'+NR.pause+'">'+(NR.pause?t('Продолжить','Resume'):t('Пауза','Pause'))+'</button></div>'+
    (k==='b'?'<div class="nr-side">'+pic+'<div>'+facts+duel+'</div></div><div class="nr-grid">'+sig+rec+'</div>':(k==='c'?facts+pic:pic+facts)+'<div class="nr-grid">'+duel+sig+rec+'</div>')+
    '<div class="nr-grid">'+nrSec('team','Две команды сетей','Two teams of nets')+nrSec('meth','Что подобрала команда Б','What team B has tuned')+'</div><p class="small mute mt13" data-nr="note"></p>'+nrCopyHTML()+'</section>';}
var NR_COPY='homensai-neuro';
function nrCopyHTML(){return '<p class="small"><button type="button" class="btn sm" data-act="neuro" data-n="get">'+t('Скачать копию сети','Download a copy of the net')+'</button> <button type="button" class="btn sm" data-act="neuro" data-n="put">'+t('Загрузить копию','Load a copy')+'</button> <span class="mute">'+
  t('В файле только числа сети, без серверов и ключей.','The file holds only the numbers of the net, no servers, no keys.')+'</span></p>';}
function nrGet(){var no=function(){toast(t('Копия не получена: роутер не ответил','No copy: the router did not answer'));};
  rpcCall('ownvpn_state',['part'])('neuro-copy').then(function(r){if(!r||!r.copy||!r.copy.brain){no();return;}
    try{var url=URL.createObjectURL(new Blob([JSON.stringify({file:NR_COPY,v:1,doc:r.copy})+'\n'],{type:'application/json'})),l=document.createElement('a');l.href=url;l.download=NR_COPY+'-'+new Date().toISOString().slice(0,10)+'.json';
      document.body.appendChild(l);l.click();setTimeout(function(){URL.revokeObjectURL(url);if(l.parentNode)l.parentNode.removeChild(l);},1000);}catch(e){toast(t('Файл не сохранён','The file was not saved'));}},no);}
function nrPutSay(r){if(r&&r.done){NR.t=0;return t('Копия принята: сеть знает ','The copy is taken: the net knows ')+r.learned+t(' проверок',' checks');}
  var w=r&&r.why;return w==='less'?t('Копия не нужна: сеть в роутере научилась не меньше','Not needed: the net in the router has learned as much or more'):w==='off'?t('Сначала включите «Свой VPN»: без него сеть не работает','Switch «Own VPN» on first: the net works only with it'):
    w==='bad'?t('Это не копия сети или файл повреждён','This is not a copy of the net, or the file is damaged'):t('Роутер не ответил, копия не загружена','The router did not answer, nothing was loaded');}
function nrPutText(s){var d=null;try{d=JSON.parse(s);}catch(e){}
  if(!d||d.file!==NR_COPY||!d.doc||typeof d.doc!=='object')return Promise.resolve(nrPutSay({why:'bad'}));
  return rpcCall('ownvpn',['action','doc'])('neuro_put',d.doc).then(nrPutSay,function(){return nrPutSay(null);});}
function nrPut(){var i=document.createElement('input');i.type='file';i.accept='.json,application/json';
  i.onchange=function(){var f=i.files&&i.files[0];if(!f)return;if(f.size>60000){toast(nrPutSay({why:'bad'}));return;}var rd=new FileReader();rd.onload=function(){nrPutText(String(rd.result||'')).then(toast);};rd.onerror=function(){toast(nrPutSay({why:'bad'}));};rd.readAsText(f);};i.click();}
function nrButtonHTML(){return '<button type="button" class="nr-btn" data-act="neuro" data-n="open" aria-expanded="'+nrIsOpen()+'" aria-controls="nrpanel" title="'+t('Нейро: как учится сеть роутера','Neuro: how the router\'s net learns')+'" aria-label="'+t('Нейро','Neuro')+'"><canvas data-nr-mini aria-hidden="true"></canvas><span>'+t('Нейро','Neuro')+'</span></button><span data-b="neuro.tick" hidden></span>';}
function nrAct(a){var n=a.getAttribute('data-n');
  if(n==='open'){NR.open=!nrIsOpen();store.set(NR_OPEN,NR.open?'1':'0');a.setAttribute('aria-expanded',String(NR.open));if(NR.open){NR.t=0;NR.ph=0;window.scrollTo(0,0);}}
  else if(n==='get'){nrGet();return;}
  else if(n==='put'){nrPut();return;}
  else if(n==='pause')NR.pause=!NR.pause;
  else if(n==='a'||n==='b'||n==='c'){NR.view=n;store.set(NR_VIEW,n);}
  if(typeof paintLive==='function')paintLive();
  var b=HV.root&&n!=='open'&&$('#nrpanel [data-n="'+n+'"]',HV.root);if(b&&b.focus)b.focus();}  // the pressed button was written anew
function nrFill(){var p=HV.root&&$('#nrpanel',HV.root);if(!p||!nrIsOpen())return;var o=nrParts();
  $$('[data-nr]',p).forEach(function(el){var h=o[el.getAttribute('data-nr')];if(h===undefined||el.__nr===h)return;el.__nr=h;el.innerHTML=h;
    $$('[data-nr-e]',el).forEach(function(i){var e=Number(i.getAttribute('data-nr-e')),w=nrClamp(Math.abs(e)*50/0.6,1,50);i.style.left=(e<0?50-w:50)+'%';i.style.width=w+'%';});});}  // through the CSSOM: no inline style (CSP)
/* ---- the drawing (canvas; NR.g = its context, NR.ph = 0..1 of one check: signs in, answer of the net, the real answer, learning) ---- */
function nrText(s,x,y,z,c,a,b){var g=NR.g;g.font=(b||400)+' '+(z||13)+'px "IBM Plex Sans",system-ui,"Segoe UI",Roboto,Arial,sans-serif';g.fillStyle=c||'#dfeaf5';g.textAlign=a||'left';g.fillText(s,x,y);}
function nrFit(s,z,w,b){var g=NR.g;g.font=(b||400)+' '+z+'px "IBM Plex Sans",system-ui,"Segoe UI",Roboto,Arial,sans-serif';if(g.measureText(s).width<=w)return s;while(s.length>1&&g.measureText(s+'…').width>w)s=s.slice(0,-1);return s+'…';}
function nrDisc(x,y,r,c){var g=NR.g;g.beginPath();g.arc(x,y,Math.max(0,r),0,7);if(c){g.fillStyle=c;g.fill();}}
function nrCol(v){return v>=0?NR_C.yes:NR_C.no;}
function nrSeg(a,b){return nrClamp((NR.ph-a)/(b-a),0,1);}
function nrBez(a,b,c,d,k){var m=(a+c)/2,u=1-k;return [u*u*u*a+3*u*u*k*m+3*u*k*k*m+k*k*k*c,u*u*u*b+3*u*u*k*b+3*u*k*k*d+k*k*k*d];}
function nrEdge(a,b,c,d,v,k,back){var g=NR.g,m=(a+c)/2,s=nrClamp(Math.abs(v),0,1);g.globalAlpha=v===null?0.3:0.1+s*0.6;g.strokeStyle=v===null?'#5b84a8':nrCol(v);g.lineWidth=0.7+s*5;g.beginPath();g.moveTo(a,b);g.bezierCurveTo(m,b,m,d,c,d);g.stroke();g.globalAlpha=1;
  if(k>0&&k<1&&s>0.05)[0,0.05,0.1].forEach(function(e){var q=k-e;if(q<=0)return;var p=nrBez(a,b,c,d,back?1-q:q);g.globalAlpha=1-e*7;nrDisc(p[0],p[1],(1.6+s*3)*(1-e*4),back?NR_C.gold:'#fff');g.globalAlpha=1;});}
function nrRing(x,y,r,p,c,w){var g=NR.g;g.lineWidth=w;g.strokeStyle='#26405a';nrDisc(x,y,r);g.stroke();g.strokeStyle=c;g.beginPath();g.arc(x,y,r,-Math.PI/2,-Math.PI/2+p*6.283);g.stroke();}
function nrSaid(r){return NR.ph>0.62?(r.y?t('ответил','answered'):t('не ответил','no answer')):t('проверяем…','checking…');}
function nrSaidC(r){return NR.ph>0.62?(r.y?NR_C.good:NR_C.red):'#9fb6cb';}
function nrDrawNet(W,now,r,w){if(w&&!nrMade(w,r))w=null;  // the net was replaced since: its links are drawn without strength, never another net's
  var g=NR.g,big=W>720,H=big?430:470,L=big?200:138,X=big?W*0.52:W*0.6,R=W-(big?120:46),oy=(big?H/2:(H-64)/2)-4,i,j,a=nrSeg(0,0.28),b=nrSeg(0.28,0.48),b2=nrSeg(0.7,0.84),a2=nrSeg(0.84,0.98);
  function yi(i){return 34+i*(H-(big?66:130))/7;}function yh(j){return 54+j*(H-(big?106:170))/5;}
  for(j=0;j<6;j++)for(i=0;i<8;i++)nrEdge(L,yi(i),X,yh(j),w?w[j*9+i]/4096*r.x[i]*0.6:null,a2>0?a2:a,a2>0);
  for(j=0;j<6;j++)nrEdge(X,yh(j),R,oy,w?w[54+j]/4096*r.h[j]*0.7:null,b2>0?b2:b,b2>0);
  r.x.forEach(function(v,i){nrDisc(L,yi(i),8,'#12283c');g.strokeStyle=nrCol(v);g.lineWidth=2;g.stroke();nrDisc(L,yi(i),6*Math.abs(v),nrCol(v));nrText(t(NR_SIGN[i][0],NR_SIGN[i][1]),L-15,yi(i)+5,big?15:13,'#dfeaf5','right');});
  var lit=NR.ph<0.28?a:1;r.h.forEach(function(v,j){var q=big?24:19,h=Math.abs(v)*lit*2*q;if(b2>0&&b2<1||a2>0&&a2<1){g.globalAlpha=0.35;nrDisc(X,yh(j),q+7,NR_C.gold);g.globalAlpha=1;}
    nrDisc(X,yh(j),q,'#12283c');g.save();nrDisc(X,yh(j),q-3);g.clip();g.globalAlpha=0.65;g.fillStyle=nrCol(v);g.fillRect(X-q,yh(j)+q-h,2*q,h);g.restore();nrDisc(X,yh(j),q);g.strokeStyle=nrCol(v);g.lineWidth=2;g.stroke();nrText(String(j+1),X,yh(j)+6,big?17:15,'#fff','center',700);});
  var o=big?56:36,n=nrName(r.s);nrDisc(R,oy,o,'#12283c');nrRing(R,oy,o,r.p[2]*(NR.ph<0.48?b:1),NR_C.yes,big?8:6);if(NR.ph>0.45)nrText(nrPc(r.p[2]),R,oy+(big?10:6),big?30:18,'#fff','center',700);
  if(big){nrText(t('Сеть: ответит','Net: it answers'),R,oy-o-16,14,'#b9cde0','center');nrText(t('Правило: ','Rule: ')+nrPc(r.p[0]),R,oy+o+26,15,'#b9cde0','center');nrText(nrFit(n,17,220,700),R,oy+o+54,17,'#fff','center',700);nrText(nrSaid(r),R,oy+o+78,16,nrSaidC(r),'center',700);}
  else{nrText(nrFit(n,16,W-130,700)+': '+nrSaid(r),12,H-36,16,nrSaidC(r),'left',700);nrText(t('Сеть ','Net ')+nrPc(r.p[2])+t(', правило ',', rule ')+nrPc(r.p[0]),12,H-13,14);}
  return H;}
/* the brain of little squares, as in the video player: each of the 6 areas is one neuron */
var NR_SEED=[[4.5,10.5],[10.5,5],[17.5,4.8],[24,9.5],[12.5,12.3],[21.5,17.2]];
function nrCells(){if(NR.cells)return NR.cells;var A=[[9,10,7.2],[14,7.5,7],[20,9,7],[23,12.5,5.2],[8,13,4.6],[15,12,6]],D=[[5,10],[11,5],[17.5,4.5],[24,9],[12,12],[21.5,16]],o=[],x,y;
  function ins(x,y,l){return l.some(function(c){return Math.sqrt((x-c[0])*(x-c[0])+(y-c[1])*(y-c[1])*1.1664)<c[2];});}
  for(y=0;y<22;y++)for(x=0;x<30;x++){if(!(ins(x,y,A)&&y<16.2)&&!ins(x,y,[[21.5,17.6,3.5]])&&!(x>=17&&x<=19&&y>=16))continue;
    var n=D.map(function(p,i){return [Math.sqrt((x-p[0])*(x-p[0])+(y-p[1])*(y-p[1]))+Math.sin(x*1.3+y*0.9+i)*0.7,i];}).sort(function(p,q){return p[0]-q[0];}),v=Math.sin((x+y*30)*127.1)*43758.5453;
    o.push({x:x,y:y,j:n[0][1],e:n[1][0]-n[0][0]<0.7,a:v-Math.floor(v)});}
  NR.cells=o;return o;}
function nrBrain(x0,y0,z,now,h,num){var g=NR.g,on=num===null?1:nrSeg(0.25,0.5),le=num!==null&&NR.ph>0.72&&NR.ph<0.97,q=z<3?0:1,calm=nrCalm();
  nrCells().forEach(function(c){var v=h[c.j],f=calm?0.6:0.5+0.5*Math.sin(now/(420-Math.abs(v)*250)+c.a*6.3);g.fillStyle='#1b3348';g.fillRect(x0+c.x*z,y0+c.y*z,z-q,z-q);
    g.globalAlpha=nrClamp((q?0:0.35)+(c.e?0.12:0.22)+Math.abs(v)*(0.35+0.65*f)*(0.35+0.65*on)*(c.e?0.5:1),0,1);g.fillStyle=le&&c.a>0.62?NR_C.gold:nrCol(v);g.fillRect(x0+c.x*z,y0+c.y*z,z-q,z-q);g.globalAlpha=1;});
  if(num)NR_SEED.forEach(function(s,j){var x=x0+s[0]*z+z/2,y=y0+s[1]*z+z/2;nrDisc(x,y,13,'rgba(9,20,32,.85)');nrText(String(j+1),x,y+5,15,'#fff','center',700);});}
function nrDrawBrain(W,now,r){var g=NR.g,big=W>520,H=big?430:440,cx=W/2,cy=H/2-6,z=nrClamp(Math.floor(Math.min(W*0.42/30,H*0.46/22)),5,11),rx=W/2-(big?62:38),ry=H/2-(big?56:50),S=nrServers(),n=S.length;
  var pos=S.map(function(s,i){var a=-Math.PI/2+(i+0.5)*2*Math.PI/n,c=Math.cos(a);return [cx+(c<0?-1:1)*rx*Math.min(1,Math.abs(c)*1.12),cy+Math.sin(a)*ry*1.06];});
  pos.forEach(function(p,i){var x=p[0],y=p[1],me=S[i].s===r.s,ex=cx+(x-cx)*0.3,ey=cy+(y-cy)*0.35;g.globalAlpha=me?0.95:0.28;g.strokeStyle=me?'#fff':'#5b84a8';g.lineWidth=me?2.5:1.2;g.beginPath();g.moveTo(x,y);g.quadraticCurveTo((x+ex)/2,ey,ex,ey);g.stroke();g.globalAlpha=1;
    if(me)[[0,0.25,0,'#fff'],[0.5,0.62,1,NR_C.yes],[0.64,0.74,0,r.y?NR_C.good:NR_C.red]].forEach(function(m){var q=nrSeg(m[0],m[1]),e,k,u;if(q<=0||q>=1)return;
      for(e=0;e<5;e++){k=nrClamp((m[2]?1-q:q)-(m[2]?-e:e)*0.05,0,1);u=1-k;g.globalAlpha=1-e*0.18;nrDisc(u*u*x+2*u*k*(x+ex)/2+k*k*ex,u*u*y+2*u*k*ey+k*k*ey,6-e,m[3]);g.globalAlpha=1;}});});
  nrBrain(cx-15*z,cy-11*z,z,now,r.h,z>5);
  pos.forEach(function(p,i){var x=p[0],y=p[1],s=S[i],me=s.s===r.s,q=big?22:17,hide=me&&NR.ph<0.55,known=me&&NR.ph<0.62?null:(me?r:s).y,pr=(me?r:s).p[2],lim=Math.min(big?150:96,2*Math.min(x,W-x)-4);
    nrDisc(x,y,q+3,'#0d1a28');nrDisc(x,y,q,me?'#1d3c59':'#12283c');nrRing(x,y,q,hide?0:pr,NR_C.yes,4);nrText(hide?'?':String(Math.round(pr*100)),x,y+5,big?15:13,'#fff','center',700);
    nrDisc(x+q*0.8,y-q*0.8,5,known===null?'#8399ad':known?NR_C.good:NR_C.red);nrText(nrFit(nrName(s.s),13,lim,me?700:400),x,y+q+17,13,me?'#fff':'#b9cde0','center',me?700:400);});
  return H;}
function nrAvg(l,k,at){var a=Math.max(0,at-39),s=0,i;for(i=a;i<=at;i++)s+=Math.abs(l[i].p[k]-l[i].y);return s/(at-a+1);}
function nrAt(l,r){for(var i=l.length-1;i>=0;i--)if(nrIs(l[i],r))return i;return -1;}
function nrDrawTape(W,now,r){var g=NR.g,l=NR.v.log,at=nrAt(l,r),big=W>720,L=big?118:74,R=W-(big?120:14),n=big?72:36,dx=(R-L)/n,rh=big?30:28,H=6*rh+(big?250:262),sl=nrCalm()||at<=0?0:(1-nrSeg(0,0.16))*dx,top=30,j,k;if(at<0)at=l.length-1;var from=at-n+1,ty=top+6*rh;
  nrText(t('Нейроны, проверка за проверкой','The neurons, check by check'),L,19,14,'#b9cde0');for(j=0;j<6;j++)nrText(t('Нейрон ','Neuron ')+(j+1),L-10,top+j*rh+rh/2+5,big?14:12,'#dfeaf5','right');
  g.save();g.beginPath();g.rect(L,0,R-L,H);g.clip();
  for(k=0;k<n;k++){var q=l[from+k],x=L+k*dx+sl;if(!q)continue;for(j=0;j<6;j++){g.globalAlpha=(0.08+Math.abs(q.h[j])*0.9)*(k===n-1?0.3+0.7*nrSeg(0.1,0.4):1);g.fillStyle=nrCol(q.h[j]);g.fillRect(x+0.5,top+j*rh+1,dx-1.5,rh-2);}
    g.globalAlpha=1;g.fillStyle=k===n-1&&NR.ph<0.62?'#5c7389':q.y?NR_C.good:NR_C.red;g.fillRect(x+0.5,q.y?ty+17:ty+8,dx-1.5,q.y?9:18);}
  g.restore();nrText(t('Сервер','Server'),L-10,ty+22,big?14:12,'#dfeaf5','right');
  var y0=ty+66,y1=H-(big?20:38);var mx=0.5;for(k=0;k<n;k++)if(from+k>=0&&Math.max(nrAvg(l,0,from+k),nrAvg(l,2,from+k))>0.5)mx=1;  // the whole scale when a line needs it
  function Y(v){return y1-nrClamp(v,0,mx)/mx*(y1-y0);}
  nrText(t('Средняя ошибка прогноза: ниже лучше','Mean error of the forecast: lower is better'),big?L:12,ty+50,14,'#b9cde0');
  [0,mx/2,mx].forEach(function(v){g.strokeStyle='#24384c';g.lineWidth=1;g.beginPath();g.moveTo(L,Y(v));g.lineTo(R,Y(v));g.stroke();nrText(nrPc(v),L-10,Y(v)+5,13,'#9fb6cb','right');});
  var ends=[[0,'#c3ced9',2.2,[6,5],t('Правило','Rule')],[2,NR_C.yes,3.2,[],t('Сеть','Net')]].map(function(m){var a=true;g.strokeStyle=m[1];g.lineWidth=m[2];g.lineJoin='round';g.save();g.setLineDash(m[3]);g.beginPath();g.rect(L,0,R-L,H);g.clip();g.beginPath();
    for(k=0;k<n;k++)if(from+k>=0){var x=L+(k+0.5)*dx+sl,y=Y(nrAvg(l,m[0],from+k));if(a)g.moveTo(x,y);else g.lineTo(x,y);a=false;}
    g.stroke();g.restore();var v=nrAvg(l,m[0],at);return [Y(v),m[4]+' '+nrPc(v),m[1]];});
  if(big){ends.sort(function(a,b){return a[0]-b[0];});if(ends[1][0]-ends[0][0]<20){var c=(ends[0][0]+ends[1][0])/2;ends[0][0]=c-10;ends[1][0]=c+10;}ends.forEach(function(e){nrText(e[1],R+10,e[0]+5,15,e[2],'left',700);});}
  else ends.forEach(function(e,i){nrText(e[1],L+i*130,H-12,14,e[2],'left',700);});
  return H;}
function nrSize(c,W,H,tall){var d=Math.min(2,window.devicePixelRatio||1),w=Math.round(W*d),h=Math.round(H*d);if(c.width!==w||c.height!==h){c.width=w;c.height=h;if(tall)c.style.height=H+'px';}NR.g=c.getContext('2d');NR.g.setTransform(d,0,0,d,0,0);NR.g.clearRect(0,0,W,H);}
var NR_IDLE=[0.5,-0.4,0.6,0.35,-0.5,0.45];
function nrMini(now){var c=HV.root&&$('[data-nr-mini]',HV.root);if(!c||!c.getContext)return;nrSize(c,42,31,false);nrBrain(0,0,1.4,now,NR.last?NR.last.h:NR_IDLE,null);}
function nrPaint(now){var p=HV.root&&$('#nrpanel',HV.root),box=p&&$('[data-nr-pic]',p);if(!box||!NR.v&&!NR.fail){nrNowFill(p);return;}
  var c=$('canvas',box),W=box.clientWidth,k=nrView(),key=k+W,real=NR.ph,r=NR.last,H;nrNowFill(p);if(!c||!c.getContext||W<50)return;
  if(!r){nrSize(c,W,300,true);var z=nrClamp(Math.floor(W*0.5/30),5,10);nrBrain(W/2-15*z,150-11*z,z,now,NR_IDLE.map(function(v){return v*0.3;}),null);return;}
  if(nrCalm())NR.ph=0.66;var draw=k==='a'?nrDrawNet:k==='c'?nrDrawTape:nrDrawBrain;
  nrSize(c,W,NR.hgt[key]||430,true);H=draw(W,now,r,NR.v.w);if(H!==(NR.hgt[key]||430)){NR.hgt[key]=H;nrSize(c,W,H,true);draw(W,now,r,NR.v.w);}NR.ph=real;}
function nrSay(p){var r=NR.last,c=p&&$('[data-nr-pic] canvas',p),el=p&&$('[data-nr-say]',p);if(!r||!c||!el)return;var s=nrSum(r);if(el.__nr===s)return;  // once per check, never per frame
  el.__nr=s;el.textContent=s;NR_VIEWS.forEach(function(x){if(x[0]===nrView())c.setAttribute('aria-label',t('Картинка: ','Picture: ')+t(x[1],x[2])+'. '+s);});}
function nrNowFill(p){nrSay(p);var el=p&&$('[data-nr-now]',p);if(!el)return;var s=nrNow();if(el.__nr!==s){el.__nr=s;el.textContent=s;}}
function nrStep(dt){if(NR.pause||!NR.last)return;if(NR.ph>=1){NR.rest+=dt;if(NR.next||NR.rest>2500){NR.ph=0;NR.rest=0;if(NR.next){NR.last=NR.next;NR.next=null;}}return;}NR.ph=Math.min(1,NR.ph+dt/5200);}  // between two checks the picture calmly repeats the last one
function nrLoop(now){NR.raf=0;if(!nrIsOpen()||!HV.root||HV.root.isConnected===false||HV.wiz)return;var dt=nrClamp(now-NR.was,0,100);NR.was=now;nrStep(dt);nrPaint(now);nrMini(now);if(!nrCalm()&&!NR.pause)nrRun();}
function nrRun(){if(!NR.raf&&typeof window.requestAnimationFrame==='function')NR.raf=window.requestAnimationFrame(nrLoop);}
/* once a second with the page: closed = the little brain only; open = the texts and the picture (it runs by itself between two seconds) */
B['neuro.panel']=nrPanelHTML;
B['neuro.tick']=function(){setTimeout(function(){nrFill();if(nrIsOpen())nrRun();else nrMini(Date.now());},0);return '';};
