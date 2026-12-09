/* Explicit one-shot manual intent. Queue acknowledgements never select a route or enable Auto. */
var MANUAL_SWITCH_PENDING=false,MANUAL_SWITCH_DIRECTION=null,MANUAL_SWITCH_OPERATION=null,MANUAL_SWITCH_FEEDBACK=null;
var MANUAL_RESULT_SEEN=new Map();
var MANUAL_TERMINAL_STATES=['COMPLETED','REFUSED','CANCELLED','UNCONFIRMED'];
function manualClockTick(){return typeof performance!=='undefined'&&typeof performance.now==='function'?performance.now():Date.now();}
function manualOperationModel(status,now){
  var row=status.manual_switch||{},op=MANUAL_SWITCH_OPERATION,valid=!status.rpc_error&&!status.error&&observationFresh(status,now);
  var same=op&&typeof row.request_id==='string'&&(op.request_id?row.request_id===op.request_id:row.request_id!==op.previous&&row.direction===op.direction&&Number.isFinite(row.requested_at)&&row.requested_at>=op.baseline-5);
  // An acknowledged request ID survives router clock corrections; an uncorrelated reply still needs the original time fence.
  var terminal=MANUAL_TERMINAL_STATES.indexOf(row.state)>=0,typedTerminal=terminal&&row.completed===(row.state==='COMPLETED')&&Number.isFinite(row.updated_at)&&row.updated_at>=0&&(op&&op.request_id&&row.request_id===op.request_id||row.updated_at>=(op?op.baseline:0)-5&&row.updated_at<=now+5);
  if(op&&valid&&same&&typedTerminal){
    MANUAL_SWITCH_FEEDBACK=row;MANUAL_SWITCH_OPERATION=op=null;MANUAL_SWITCH_PENDING=false;MANUAL_SWITCH_DIRECTION=null;
  }else if(op&&valid&&same){op.request_id=row.request_id;op.acknowledged=true;if(terminal)op.uncertain=true;}
  var backendPending=['QUEUED','CLAIMED','APPLYING','WAIT-CLIENT'].indexOf(row.state)>=0,ours=backendPending&&(!op||same);
  // Real bounds: an unclaimed request expires after 60 s; a claimed one runs one transaction (<= 120 s, parent finishes <= 125 s).
  var transition=typeof uiTransitionModel==='function'?uiTransitionModel(status,now):{live:false},stage=op&&!op.acknowledged?'SENT':null,deadline=null;
  if(ours&&valid){stage=row.state;deadline=row.state==='QUEUED'&&Number.isFinite(row.requested_at)?row.requested_at+60:Number.isFinite(row.updated_at)?row.updated_at+125:null;}
  if((op||backendPending)&&transition.live){stage=transition.state;deadline=transition.deadline;}
  var elapsed=op&&Number.isFinite(op.tick)?(manualClockTick()-op.tick)/1000:op?(Date.now()-op.t0)/1000:backendPending&&Number.isFinite(row.requested_at)?now-row.requested_at:null;
  var late=Number.isFinite(deadline)?now>deadline+15:Number.isFinite(elapsed)&&elapsed>120;
  if(op&&late)op.uncertain=true;
  return {busy:!!op||backendPending,direction:op?op.direction:backendPending?row.direction:null,
    uncertain:!!(op&&op.uncertain)||backendPending&&(!valid||late),request:op||row,
    stage:stage,deadline:deadline,elapsed:elapsed,checking:transition.live&&transition.phase==='checking'||Number.isFinite(deadline)&&now>deadline};
}
// The one shared operation timer (Auto, manual, observed automatic switch). Nodes are refreshed by the page heartbeat.
var UI_TIMER_NODES=[];
function uiOperationTimerText(status,now){
  status=status||{};var timing=status.switch_timing;UI_SWITCH_AVG=timing&&Number.isFinite(timing.avg_seconds)&&timing.avg_seconds>0&&timing.avg_seconds<=600?timing.avg_seconds:null;var manual=manualOperationModel(status,now),transition=typeof uiTransitionModel==='function'?uiTransitionModel(status,now):{live:false};
  if(manual.busy)return manual.uncertain?bi('Result not confirmed','Результат не подтверждён')+(Number.isFinite(manual.elapsed)?' · '+uiClock(manual.elapsed)+bi(' elapsed',' прошло'):''):uiOperationTimer(manual.stage,manual.elapsed,Number.isFinite(manual.deadline)?manual.deadline-now:null,manual.checking,!!(status.manual_switch_control&&status.manual_switch_control.instant===true));
  var command=typeof autoCommandPending!=='undefined'&&(autoCommandPending||autoObservedOperation),elapsed=command?autoElapsedMs(command)/1000:transition.started?now-transition.started:null;
  if(transition.live)return uiTransitionText(transition,elapsed,now);
  if(command)return uiOperationTimer(null,elapsed,null,false);
  return '';
}
function uiTransitionText(transition,elapsed,now){return uiOperationTimer(transition.state,elapsed,transition.deadline-now,transition.phase==='checking');}
function uiTimerNode(status,now){var node=E('span',{'class':'hv-op-timer','data-op-timer':'1'},uiOperationTimerText(status,now));node.hvStatus=status;UI_TIMER_NODES.push(node);return node;}
function uiTimerTick(){
  if(typeof autoCountdownTick==='function')autoCountdownTick();
  UI_TIMER_NODES=UI_TIMER_NODES.filter(function(node){return node.isConnected!==false;}).slice(-40);
  UI_TIMER_NODES.forEach(function(node){var status=node.hvStatus,text=uiOperationTimerText(status,typeof statusNow==='function'?statusNow(status):Date.now()/1000);if(node.textContent!==text)node.textContent=text;});
}
function manualFresh(time,now,limit){return Number.isFinite(time)&&now-time>=-5&&now-time<=limit;}
function manualResultFresh(row,now){
  var stamp=row.updated_at,id=row.request_id,tick=manualClockTick();
  if(!Number.isFinite(stamp)||stamp<0)return false;
  var known=typeof id==='string'&&/^[a-f0-9]{32}$/.test(id),first=known?MANUAL_RESULT_SEEN.get(id):undefined;
  if(known&&first===undefined){first=tick;MANUAL_RESULT_SEEN.set(id,first);}
  return (!known||tick-first>=0&&tick-first<=300000)&&(manualFresh(stamp,now,300)||known&&stamp>now+5);
}
function manualHoldText(){return bi('Channel selected manually and held. Resume Auto restores normal selection; failover protection remains active.','Канал выбран вручную и удерживается. «Возобновить Auto» возвращает обычный автовыбор; защита при отказе сохраняется.');}
var UI_PATH_MEMORY=null,UI_PATH_MEMORY_SECONDS=120;
// Display only (sidebar and Auto card lamps): a route confirmed within the last 2 minutes stays the carrier while
// its proof is only transiently missing and Auto keeps running. Manual-control decisions never use this.
function heldConfirmedPath(status,source,target,now){
  var proof=manualConfirmedPath(status,source,target,now),ns=(status||{}).native_failover||{},sid=source&&source.id,tid=target&&target.id;
  if(proof.selected){UI_PATH_MEMORY={selected:proof.selected,source:sid,target:tid,at:now};return proof;}
  var blockers=Array.isArray(ns.blockers)?ns.blockers:[];
  if(!proof.moving&&!proof.pending&&UI_PATH_MEMORY&&UI_PATH_MEMORY.source===sid&&UI_PATH_MEMORY.target===tid&&now-UI_PATH_MEMORY.at>=-5&&now-UI_PATH_MEMORY.at<=UI_PATH_MEMORY_SECONDS
     &&((status||{}).auto_control||{}).requested==='on'&&['OBSERVING','COMMITTED','DEGRADED-ON-RESERVE','BLOCKED'].indexOf(ns.state)>=0
     &&(typeof AUTO_TRANSIENT==='undefined'||blockers.every(function(c){return AUTO_TRANSIENT.indexOf(c)>=0;})))
    return Object.assign({},proof,{selected:UI_PATH_MEMORY.selected,code:null,held:true});
  return proof;
}
function manualConfirmedPath(status,source,target,now){
  var neutral={source:'neutral',target:'neutral',direction:'none',moving:false,selected:null};
  var proof=channelPathSelection(status,now,source&&source.id,target&&target.id);
  if(proof.authoritative){
    if(proof.moving)return {source:'checking',target:'checking',direction:'forward',moving:true,selected:null};
    if(!proof.selected)return Object.assign({},neutral,{code:proof.code});
    var selected=source&&proof.selected===source.id?'source':target&&proof.selected===target.id?'target':null;
    var operation=manualOperationModel(status,now),autoOperation=typeof autoCommandOperation==='function'?autoCommandOperation(status,now):null;return {source:selected?'ready':'neutral',target:selected?'ready':'neutral',direction:operation.busy?(operation.direction==='primary'?'back':operation.direction==='reserve'?'forward':'none'):selected==='target'?'forward':'none',moving:false,pending:operation.busy||!!autoOperation,uncertain:operation.uncertain||autoOperation==='unconfirmed',selected:selected,code:proof.code};
  }
  if(status.rpc_error||status.error||!observationFresh(status,now))return neutral;
  // Legacy native confirmation remains usable only with fresh monitor/controller evidence.
  var ns=status.native_failover||{};
  if(!source||!target||ns.source&&ns.source!==source.id||ns.target&&ns.target!==target.id)return neutral;
  var path=autoPathModel(status,source,target,now),model=autoControlModel(status,now);
  if(model.fresh&&model.off&&ns.original_restored===true&&source&&target&&source.id!==target.id)path.selected='source';
  if(model.fresh&&ns.state==='STOPPED-ON-RESERVE'&&source&&target&&source.id!==target.id&&ns.original_restored===false)path.selected='target';
  return path;
}
function manualChannelTone(profile,key,path,now,autoRuns,status){
  var health=profile?profileHealth(profile,now).state:'unknown',selected=path.selected===key;
  var waitText=channelAliveText(key==='target'||key==='reserve'?'reserve':'primary',status,now);
  if(!profile)return {color:'grey',text:bi('Not chosen','Не выбран'),carrier:false};
  // A failed or disconnected channel stays red during a switch: the failure is fresh evidence, not a wait for the router.
  if((path.moving||path.pending)&&(health==='failed'||health==='inactive'))return {color:'red',text:health==='failed'?bi('Connectivity failed','Ошибка доступности'):bi('Tunnel not connected','Туннель не подключён'),carrier:false};
  if(path.moving||path.pending)return {color:'yellow',switching:true,text:path.uncertain?bi('Request not confirmed · waiting for fresh router state','Запрос не подтверждён · ждём актуального состояния роутера'):bi('Switching · waiting for the router','Переключение · ждём роутер'),carrier:false};
  // Owner colour rule: green works in Auto, yellow alive and available for manual switching, grey waiting for the router, red error.
  if(!path.selected&&(health==='failed'||health==='inactive'))return {color:'red',text:health==='failed'?bi('Connectivity failed','Ошибка доступности'):bi('Tunnel not connected','Туннель не подключён'),carrier:false};
  // While Auto runs, an unconfirmed carrier means the router is re-checking or switching: blinking yellow, not grey (owner rule).
  if(path.code&&!path.selected)return {color:autoRuns===false||(health!=='healthy'&&health!=='checking')||!(status&&!status.rpc_error&&!status.error&&observationFresh(status,now))?'grey':'yellow',switching:autoRuns!==false,text:bi('Router is confirming the route','Роутер подтверждает маршрут')+' · '+path.code,carrier:false};
  // The channel already in use never offers a switch to itself.
  if(health==='healthy'&&autoRuns===false)return {color:'yellow',text:selected?bi('Live · carries your traffic; Auto is not running','Живой · несёт трафик; Auto не работает'):waitText,carrier:selected};
  var answered=!!status&&!status.rpc_error&&!status.error&&observationFresh(status,now);
  if(!path.selected&&answered&&autoRuns!==false&&(health==='healthy'||health==='checking'))return {color:'yellow',switching:true,text:bi('Router is confirming the route','Роутер подтверждает маршрут'),carrier:false};
  if(!path.selected||health==='unknown'||health==='checking')return {color:'grey',text:bi('Waiting for the router\'s answer','Ждём ответа роутера'),carrier:false};
  if(selected&&health==='healthy')return {color:'green',text:bi('Works in Auto · carries your traffic','Работает в автомате · несёт трафик'),carrier:true};
  if(selected)return {color:'red',text:health==='failed'?bi('In use · connectivity failed','Используется · ошибка доступности'):bi('Selected tunnel is not connected','Выбранный туннель не подключён'),carrier:true};
  if(health==='healthy')return {color:'yellow',text:waitText,carrier:false};
  return {color:'red',text:health==='failed'?bi('Not in use · connectivity failed','Не используется · ошибка доступности'):health==='inactive'?bi('Not in use · not connected','Не используется · не подключён'):bi('Not in use · available','Не используется · доступен'),carrier:false};
}
function manualControlModel(status,now){
  var control=status.manual_switch_control||{},request=status.manual_switch||{},revision=control.control_revision;
  var fresh=!status.rpc_error&&!status.error&&observationFresh(status,now)&&manualFresh(control.time,now,30);
  var operation=manualOperationModel(status,now),autoOperation=typeof autoCommandOperation==='function'?autoCommandOperation(status,now):null,busy=operation.busy||!!autoOperation;
  function direction(key){var row=control[key]||{},codes=Array.isArray(row.blockers)?row.blockers:Array.isArray(control.blockers)?control.blockers:[];
    return {allowed:fresh&&!busy&&control.available===true&&row.allowed===true&&typeof revision==='string'&&/^[a-f0-9]{32}$/.test(revision),blockers:codes.filter(function(c){return typeof c==='string'&&/^[A-Z][A-Z0-9_-]{0,95}$/.test(c);})};}
  return {fresh:fresh,busy:busy,uncertain:operation.uncertain,direction:operation.direction,revision:revision,mode:control.mode||'legacy',hold:control.hold||null,reserve:direction('reserve'),primary:direction('primary'),resume:direction('resume')};
}
function manualReason(codes){
  if(!codes.length)return bi('Manual switching is unavailable until the router confirms that it is ready.','Ручное переключение недоступно, пока роутер не подтвердит готовность.');
  return codes.map(function(code){
    var pairNotes={
      'PAIR-MANUAL-COOLDOWN':['Wait for the minimum dwell/cooldown interval before another forward switch.','Дождитесь окончания минимального интервала между переключениями.'],
      'PAIR-RATE-LIMIT':['The configured number of forward attempts has been used for the selected period. Wait; Stop and return remain available.','Достигнут заданный лимит попыток за выбранный период. Подождите; Stop и возврат остаются доступны.'],
      'PAIR-MANUAL-TARGET-UNHEALTHY':['The reserve has no fresh successful DNS/HTTPS confirmation. It will not be selected.','У резерва нет свежего успешного подтверждения DNS/HTTPS. Он не будет выбран.'],
      'PAIR-MANUAL-BUSY':['A transition or request is already in progress. The Auto switch remains available to turn Auto off or cancel startup.','Переключение или запрос уже выполняется. Переключатель Auto остаётся доступным, чтобы выключить Auto или отменить запуск.']};
    if(Object.prototype.hasOwnProperty.call(pairNotes,code))return bi(pairNotes[code][0],pairNotes[code][1]);
    // a12-70 (private/fix-a1270/A70-MANUAL.ru.md): a manual switch refused by the instant path (FAST-RULES on -68/-69 with lane rules
    // above the pair) has no standard-way fallback; the FAST-* family text ("nothing to do, the standard way works") would mislead here.
    if(/^FAST-/.test(code))return bi('The instant switch could not write the channel order for the current routing rules, so nothing was switched: the channels stay as they were. Auto keeps running. If it repeats, send the code via Help.','Мгновенное переключение не смогло записать порядок каналов для текущих правил маршрутизации, поэтому ничего не переключено: каналы остались прежними. Auto продолжает работать. Если повторяется, отправьте код через «Помощь».');
    var row=typeof ERROR_EXTRA_ROWS!=='undefined'?ERROR_EXTRA_ROWS.filter(function(item){return item[0]===code;})[0]:null;
    if(!row&&typeof ERROR_ROWS!=='undefined')row=ERROR_ROWS.filter(function(item){return item[0]===code;})[0];
    if(row)return row.length>=8?bi(row[4],row[5])+(row[6]?' '+bi(row[6],row[7]):''):code+' · '+bi(row[2],row[3]);
    return typeof AUTO_BLOCKERS!=='undefined'&&Object.prototype.hasOwnProperty.call(AUTO_BLOCKERS,code)?autoBlockerText(code):bi('Switching is currently unavailable.','Переключение сейчас недоступно.');}).filter(function(text,index,all){return all.indexOf(text)===index;}).join(' ');
}
function manualSelectionModel(status,source,target,now){
  var proof=channelPathSelection(status,now,source&&source.id,target&&target.id);
  if(proof.authoritative)return {selected:source&&proof.selected===source.id?'primary':target&&proof.selected===target.id?'reserve':null,moving:proof.moving,code:proof.code};
  var native=status.native_failover||{};
  if(!status.rpc_error&&observationFresh(status,now)&&manualFresh(native.time,now,30)&&['STOPPED','DISABLED','EXPIRED'].indexOf(native.state)>=0&&source&&target&&profileHealth(source,now).state==='inactive'&&profileHealth(target,now).state==='inactive')return {selected:null,moving:false,off:true};
  var path=manualConfirmedPath(status,source,target,now);
  return {selected:path.selected==='source'?'primary':path.selected==='target'?'reserve':null,moving:path.moving};
}
function manualRecordedResult(status,now){
  var request=status.manual_switch||{};
  if(status.rpc_error||status.error||!observationFresh(status,now)||!manualFresh(request.updated_at,now,300)||request.state!=='COMPLETED'||request.completed!==true||request.code!=='MANUAL-ALREADY-SELECTED')return null;
  return E('p',{'data-manual-result':'already-selected'},[typeof errorCodeLink==='function'?errorCodeLink(request.code):request.code,' · ',bi('Last manual request: the channel was already selected and verified; no additional switch was needed.','Последний ручной запрос: канал уже был выбран и проверен; повторное переключение не потребовалось.')]);
}
function manualFailureResult(status,now){
  var saved=MANUAL_SWITCH_FEEDBACK,current=status.manual_switch||{},row=saved&&(!/^[a-f0-9]{32}$/.test(saved.request_id)||!/^[a-f0-9]{32}$/.test(current.request_id)||saved.request_id===current.request_id)&&(!Number.isFinite(current.updated_at)||current.updated_at<saved.updated_at)?saved:current;
  if(['REFUSED','CANCELLED','UNCONFIRMED'].indexOf(row.state)<0||row.completed!==false||!manualResultFresh(row,now))return null;
  var code=typeof row.code==='string'&&/^[A-Z][A-Z0-9_-]{0,95}$/.test(row.code)?row.code:'MANUAL-REQUEST-UNCONFIRMED';
  var label=row.state==='CANCELLED'?bi('Switch cancelled: ','Переключение отменено: '):row.state==='UNCONFIRMED'?bi('Switch result not confirmed: ','Результат переключения не подтверждён: '):bi('Switch refused: ','Переключение отклонено: ');
  return E('div',{'class':'hv-manual-error','data-manual-diagnostic':'last-request','role':'status'},[E('strong',{},label+code),E('p',{},manualReason([code]))]);
}
function renderManualSwitch(status,inventory){
  var now=(typeof statusNow==='function'?statusNow(status):Date.now()/1000),model=manualControlModel(status,now),buttons=[],labels={},actionMarks={},signals={},settings=(inventory||{}).settings||{},ns=status.native_failover||{},route=status.channel_path||{},profiles=status.profiles||[];
  var source=profiles.filter(function(p){return p.id===(settings.plan_source||route.source_profile_id||ns.source);})[0],target=profiles.filter(function(p){return p.id===(settings.plan_target||route.target_profile_id||ns.target);})[0];
  var selection=manualSelectionModel(status,source,target,now),recovery=typeof uiRecoveryModel==='function'?uiRecoveryModel(status,now):null,liveTransition=typeof uiTransitionModel==='function'&&uiTransitionModel(status,now).live;
  var held=model.mode==='continuous-pair'&&['source','target'].indexOf(model.hold)>=0;
  var pendingDirection=model.busy?model.direction:selection.moving?(ns.state==='RESTORING'||ns.reason==='PAIR-CONNECTING'||ns.reason==='PAIR-WAITING-PROBES'?'primary':'reserve'):null;
  function notice(text){ui.addNotification(null,E('p',{},text));}
  function button(direction,label){
    var resume=direction==='resume',profile=direction==='primary'?source:target,enabled=model[direction].allowed&&(resume?held:!!profile&&!!selection.selected&&selection.selected!==direction&&!selection.code&&!selection.moving&&profileHealth(profile,now).state==='healthy'),n=E('button',{'type':'button','class':'cbi-button cbi-button-action','data-manual-direction':direction,'disabled':enabled?null:'','click':function(){
      var at=typeof statusNow==='function'?statusNow(status):Date.now()/1000,live=manualSelectionModel(status,source,target,at);
      if(MANUAL_SWITCH_PENDING||!enabled||!manualControlModel(status,at)[direction].allowed||!resume&&(!live.selected||live.selected===direction||live.code||live.moving))return;
      var operation={direction:direction,request_id:null,previous:(status.manual_switch||{}).request_id,baseline:Number.isFinite(status.server_time)?status.server_time:(status.manual_switch_control||{}).time||status.time,t0:Date.now(),tick:manualClockTick(),acknowledged:false,uncertain:false};
      MANUAL_SWITCH_OPERATION=operation;MANUAL_SWITCH_FEEDBACK=null;MANUAL_SWITCH_PENDING=true;MANUAL_SWITCH_DIRECTION=direction;
      buttons.forEach(function(node){node.disabled=true;var key=node.hvManualDirection;if(key==='primary'||key==='reserve'){node.setAttribute('class','hv-manual-channel hv-manual-'+(node.hvTone==='red'?'red':key===direction?'switching':'yellow'));if(labels[key])labels[key].textContent=bi('Waiting for the router','Ждём роутер');if(actionMarks[key])actionMarks[key].textContent=key===direction?bi('Switching…','Переключение…'):bi('Wait','Подождите');if(signals[key])signals[key].setAttribute('data-active','false');}});
      if(typeof uiOperationRefresh==='function')uiOperationRefresh(false);var request;
      try{var call=model.mode==='continuous-pair'?rpc.declare({object:'homensai-vpn',reject:true,method:'pair_manual',params:['direction','control_revision','request_source'],expect:{}}):rpc.declare({object:'homensai-vpn',reject:true,method:'manual_switch',params:['direction','control_revision','request_source'],expect:{}});request=call(direction,model.revision,'manual');}catch(e){request=Promise.reject(e);}
      return Promise.resolve(request).then(function(result){
        if(MANUAL_SWITCH_OPERATION!==operation)return;
        if(result&&result.accepted===true&&result.queued===true&&result.completed===false&&typeof result.request_id==='string'&&/^[a-f0-9]{32}$/.test(result.request_id)){operation.request_id=result.request_id;operation.acknowledged=true;}
        else if(result&&result.accepted===false&&result.queued!==true){
          var codes=Array.isArray(result.blockers)?result.blockers.filter(function(c){return typeof c==='string'&&/^[A-Z][A-Z0-9_-]{0,95}$/.test(c);}):[];
          var running=['PAIR-MANUAL-BUSY','TRANSACTION-IN-PROGRESS'].indexOf(codes[0])>=0;
          // A duplicate during a live operation is not a refusal of that operation; without proof of one the next status names the recovery.
          MANUAL_SWITCH_FEEDBACK=running?null:{state:'REFUSED',completed:false,updated_at:typeof statusNow==='function'?statusNow(status):Date.now()/1000,code:codes[0]||'MANUAL-REQUEST-UNCONFIRMED'};
          MANUAL_SWITCH_OPERATION=null;MANUAL_SWITCH_PENDING=false;MANUAL_SWITCH_DIRECTION=null;
          var timer=running?uiOperationTimerText(status,typeof statusNow==='function'?statusNow(status):Date.now()/1000):'';
          notice(running?bi('Not sent again: an operation is already running','Повторно не отправлено: операция уже выполняется')+(timer?' · '+timer:''):manualReason(codes));
        }else operation.uncertain=true;
      }).catch(function(){if(MANUAL_SWITCH_OPERATION===operation)operation.uncertain=true;}).finally(function(){buttons.forEach(function(node){node.disabled=true;});if(typeof uiOperationRefresh==='function')uiOperationRefresh();});
    }},label);n.hvManualDirection=direction;buttons.push(n);return n;
  }
  function signal(direction,active){
    var icons=[
      '<rect x="2" y="3" width="20" height="14" rx="2"/><path d="M8 21h8M12 17v4"/>',
      '<rect x="2" y="14" width="20" height="8" rx="2"/><path d="M6 18h.01M10 18h.01M17 14V2M2 6a16 16 0 0 1 20 0M5 9a11 11 0 0 1 9-1"/>',
      '<rect x="2" y="2" width="20" height="8" rx="2"/><rect x="2" y="14" width="20" height="8" rx="2"/><path d="M6 6h.01M6 18h.01"/>'
    ];
    var names=[bi('Computer','Компьютер'),bi('Router','Роутер'),bi('VPN server','VPN-сервер')],parts=[];
    icons.forEach(function(paths,index){
      if(index)parts.push(E('span',{'class':'hv-signal-wire','aria-hidden':'true'},[E('i',{}),E('i',{}),E('i',{})]));
      var icon=E('span',{'class':'hv-signal-device','aria-hidden':'true'});
      icon.innerHTML='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">'+paths+'</svg>';
      parts.push(E('span',{'class':'hv-signal-node'},[icon,E('span',{},names[index])]));
    });
    var diagram=E('span',{'class':'hv-channel-signal','data-active':active?'true':'false','role':'img','aria-label':bi('Computer connected through the router to the VPN server','Компьютер подключён через роутер к VPN-серверу')},parts);
    signals[direction]=diagram;return diagram;
  }
  function choice(direction,profile,role){
    var selected=selection.selected===direction,pending=model.busy||selection.moving;
    var health=profile?profileHealth(profile,now).state:'unknown';
    var stale=!!status.rpc_error||!!status.error||!observationFresh(status,now);
    if(stale||selection.code&&health==='healthy')health='unknown';
    var tone=channelLampTone(status,inventory,direction==='primary'?'source':'target',now);
    if(!pending&&tone.carrier&&tone.color==='green')selected=true;
    var waiting=!pending&&health==='healthy'&&!selected;
    // The channel being switched to blinks green (it is trying to connect); the other waits in grey.
    var color=pending?(tone.color==='red'||tone.color==='grey'?tone.color:pendingDirection===direction?'switching':'yellow'):tone.color;
    var protocol=profile?(typeof protocolLabel==='function'?protocolLabel(profile):profile.protocol==='wireguard'?'WireGuard':'OpenVPN'):bi('Profile not chosen','Профиль не выбран');
    var healthText=selection.code?bi('Traffic selection is not verified','Выбор канала трафика не подтверждён')+' · '+selection.code:waiting?channelAliveText(direction,status,now):pending?(model.uncertain?bi('Request not confirmed','Запрос не подтверждён'):pendingDirection===direction?bi('Switching','Переключение'):bi('Waiting for the router','Ждём роутер')):!selected?(health==='healthy'?channelAliveText(direction,status,now):bi('Internet channel not in use','Интернет-канал не задействован')):health==='healthy'?(direction==='primary'?bi('Internet: primary channel in use','Интернет: задействован основной канал'):bi('Internet: reserve in use','Интернет: задействован резерв')):health==='failed'?bi('Internet: connection check failed','Интернет: ошибка проверки соединения')+(profile&&profile.code?' · '+profile.code:''):health==='inactive'?bi('Internet: VPN tunnel disconnected','Интернет: VPN-туннель отключён'):bi('Internet: checking the connection','Интернет: выполняется проверка соединения');
    var country=profile&&typeof countryLabel==='function'?countryLabel(profile):null;
    var indicator=E('strong',{'class':'hv-manual-health hv-health-'+health},healthText);labels[direction]=indicator;
    var action=E('b',{'class':'hv-manual-enable'},pending?bi('Wait','Подождите'):selected?bi('In use','Используется'):bi('Switch to this channel','Переключиться на канал'));actionMarks[direction]=action;
    var card=button(direction,[E('small',{},role),E('strong',{'class':'hv-manual-protocol'},protocol),country?E('span',{},country):null,typeof endpointText==='function'?E('small',{},endpointText(profile,now)):null,typeof renderChannelPing==='function'?renderChannelPing(profile,status,now):null,signal(direction,selected&&health==='healthy'&&!pending),indicator,
      action,pending&&pendingDirection===direction?uiTimerNode(status,now):null].filter(Boolean));
    card.setAttribute('class','hv-manual-channel hv-manual-'+color);card.hvTone=tone.color;card.setAttribute('aria-pressed',selected?'true':'false');card.setAttribute('data-selected',selected?'true':'false');
    if(selected&&!pending)card.disabled=true;
    if(!selected&&!pending&&card.disabled)action.textContent=bi('Switch unavailable','Переключение недоступно');
    var reasonBody=!selected&&card.disabled?(pending?(model.uncertain?bi('The result is not confirmed. Refreshing the router state; Stop remains available.','Результат не подтверждён. Обновляем состояние роутера; Stop остаётся доступен.'):bi('A switch is running: wait for its result.','Идёт переключение: дождитесь результата.')):recovery?[E('strong',{},(recovery.code==='SWITCH-RESULT-UNCONFIRMED'?bi('Switch result not confirmed','Результат переключения не подтверждён'):bi('Recovery needed','Нужно восстановление'))+' · '),typeof errorCodeLink==='function'?errorCodeLink(recovery.code):recovery.code]:selection.code?manualReason([selection.code]):!selection.selected?bi('Channel selection is not verified.','Выбор канала не подтверждён.'):manualReason(model[direction].blockers)):null;
    var reason=reasonBody?E('p',{'class':'hv-manual-diagnostic','id':'hv-manual-reason-'+direction,'data-manual-diagnostic':direction,'role':'status'},reasonBody):null;
    if(reason)card.setAttribute('aria-describedby','hv-manual-reason-'+direction);
    // Both cards keep the same height: a card without a reason line reserves the same space.
    return E('div',{'class':'hv-manual-choice'},[card,reason||E('p',{'class':'hv-manual-diagnostic hv-manual-diagnostic-empty','aria-hidden':'true'},'')]);
  }
  return E('section',{'class':'hv-chart-card hv-manual-switch','data-manual-controls':'1'},[
    E('h3',{},bi('Manual channel switch','Ручное переключение канала')),
    recovery&&!model.busy?E('div',{'class':'hv-manual-error','data-manual-recovery':recovery.code,'role':'status'},[E('strong',{},(recovery.code==='SWITCH-RESULT-UNCONFIRMED'?bi('Switch result not confirmed: ','Результат переключения не подтверждён: '):bi('Recovery needed: ','Нужно восстановление: '))+recovery.code),E('p',{},uiRecoveryText(recovery))]):null,
    typeof renderLatencyRecommendation==='function'?renderLatencyRecommendation(status,inventory,'manual'):null,
    E('div',{'class':'hv-manual-channel-grid'},[choice('primary',source,bi('Primary channel','Основной канал')),choice('reserve',target,bi('Reserve channel','Резервный канал'))]),
    manualRecordedResult(status,now),
    E('p',{},bi('Green: carries your traffic; Auto keeps watching it. Yellow: alive, you can switch to it. Grey: waiting for the router. Red: error. A manual switch never turns Auto off: if the chosen channel fails, Auto moves traffic to the other one.','Зелёный — несёт ваш трафик, Auto следит за ним. Жёлтый — живой, на него можно переключиться. Серый — ждём роутер. Красный — ошибка. Ручное переключение не выключает Auto: если выбранный канал откажет, Auto переведёт трафик на другой.')),
    false&&!selection.selected&&!selection.moving&&!selection.off?E('p',{'role':'status'},bi('The router has not returned a verified channel selection yet. Updating its policy state; no channel is assumed active from a button press.','Роутер ещё не передал проверенный выбор канала. Обновляем состояние маршрутизации; нажатие кнопки само по себе не означает, что канал выбран.')):null,
    !model.busy?manualFailureResult(status,now):null,
    model.busy||liveTransition?E('p',{'class':'hv-op-line','data-manual-timer':'1'},uiTimerNode(status,now)):null,
    model.busy?E('p',{'role':'status','data-manual-operation':model.uncertain?'unconfirmed':'pending'},model.uncertain?bi('The switch result is not confirmed. Waiting for a fresh result from the router; you can press Auto to stop.','Результат переключения не подтверждён. Ждём актуальный ответ роутера; можно нажать Auto для остановки.'):bi('A switch request is pending. Wait for confirmation or press the Auto power button to stop.','Запрос переключения ожидает подтверждения. Дождитесь результата или нажмите кнопку Auto для остановки.')):null
  ].filter(Boolean));
}
