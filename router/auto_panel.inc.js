function autoRequestAcknowledged(result,stop){return !!result&&typeof result==='object'&&result.queued===true&&result.accepted!==false&&(stop||result.accepted===true);}
// Display-only parsing; the controller separately enforces bounded deadlines.
function autoWindowDeadline(intent,settings){
  function positive(raw){
    if(typeof raw==='number')return Number.isFinite(raw)&&raw>0?raw:0;
    if(typeof raw!=='string')return 0;
    raw=raw.trim();if(!raw)return 0;
    if(/^[+-]?(?:\d+\.?\d*|\.\d+)(?:e[+-]?\d+)?$/i.test(raw)){var n=Number(raw);return Number.isFinite(n)&&n>0?n:0;}
    if(!/T.*(?:Z|[+-]\d{2}:\d{2})$/i.test(raw))return 0;
    var parsed=Date.parse(raw)/1000;return Number.isFinite(parsed)&&parsed>0?parsed:0;
  }
  return positive((intent||{}).until)||positive((settings||{}).native_until);
}
function autoControlModel(status,now){
  var ns=status.native_failover||{}, intent=status.auto_control||{};
  var paused=!!status.speed_pause&&status.speed_pause.active===true&&status.speed_pause.auto_paused===true;
  var monitorFresh=typeof observationFresh==='function'?observationFresh(status,now):Number.isFinite(status.time)&&now-status.time>=-5&&now-status.time<=90;
  // The controller does not republish while it waits for its worker; its transition phase stays current until the bounded deadline.
  var live=typeof uiTransitionModel==='function'&&uiTransitionModel(status,now).live;
  var servedAt=typeof statusServedAt==='function'?statusServedAt(status,now):now;
  var fresh=!status.rpc_error&&!status.error&&monitorFresh&&Number.isFinite(ns.time)&&servedAt-ns.time>=-5&&(servedAt-ns.time<=30||live);
  var pairScope=ns.mode==='continuous-pair'||ns.proof_scope==='router-probed-ipv4'||(status.channel_path||{}).mode==='continuous-pair';
  var pairPermitsOn=intent.requested==='on'&&['RUNNING','HELD'].indexOf(intent.pair_phase)>=0,runningPair=pairScope&&pairPermitsOn;
  var on=!paused&&fresh&&(!pairScope||pairPermitsOn)&&((ns.state==='OBSERVING'&&(ns.certified===true||ns.mode==='continuous-pair'&&ns.readiness_verified===true))||ns.state==='COMMITTED'||ns.state==='ROLLED-BACK'&&runningPair);
  var transitioning=fresh&&['ARMED','APPLYING','WAIT-CLIENT','RESTORING'].indexOf(ns.state)>=0;
  var off=fresh&&!on&&(['DISABLED','STOPPED','EXPIRED','ROLLED-BACK'].indexOf(ns.state)>=0||pairScope&&intent.requested==='off'&&intent.pair_phase==='STOPPED');
  var awaiting=fresh&&intent.requested_at>ns.time&&!(pairScope&&(pairPermitsOn||intent.requested==='off'&&intent.pair_phase==='STOPPED'));
  // a12-71 (stand -69 22.11.2026): after a hang and a power cut the journal stayed HELD-ON-RESERVE with Auto already off: the switch
  // read "off", so its only press was Start, which the router refuses until the recovery ends. A held journal (HELD-ON-RESERVE, or
  // BLOCKED with the original route not restored) is released by Stop (native_stop, request_source manual: the router returns the
  // original route and finishes the recovery), so the press is Stop there.
  var held=fresh&&!on&&intent.requested!=='on'&&(ns.state==='HELD-ON-RESERVE'||ns.state==='BLOCKED'&&ns.original_restored===false);
  return {fresh:fresh,on:on,paused:paused,transitioning:transitioning,off:off,awaiting:awaiting,held:held,
    stop:on||held||transitioning||intent.requested==='on'||['DEGRADED-ON-RESERVE','COMMITTED','ARMED','APPLYING','WAIT-CLIENT','RESTORING','STOPPED-ON-RESERVE'].indexOf(ns.state)>=0,
    returned:off&&ns.original_restored===true,
    color:paused?'pending':!fresh?'unknown':awaiting||transitioning?'pending':on?'on':off?'off':'error'};
}
function autoPathModel(status,source,target,now){
  var model=autoControlModel(status,now),ns=status.native_failover||{};
  var neutral={source:'neutral',target:'neutral',direction:'none',moving:false,selected:null};
  var proof=channelPathSelection(status,now,source&&source.id,target&&target.id);
  if(proof.authoritative){
    var picked=source&&proof.selected===source.id?'source':target&&proof.selected===target.id?'target':null;
    function tone(p,key){var h=p?profileHealth(p,now).state:'unknown';return h==='failed'?'failed':h==='inactive'?'inactive':h==='unknown'?'neutral':proof.moving||h==='checking'?'checking':picked===key?'healthy':picked?'ready':'neutral';}
    return {source:tone(source,'source'),target:tone(target,'target'),direction:proof.moving?'forward':picked==='target'?'forward':'none',moving:proof.moving,selected:picked,code:proof.code};
  }
  if(!model.fresh||model.off||model.awaiting)return neutral;
  if(source&&target&&source.id&&source.id===target.id)return neutral;
  var selected=ns.state==='COMMITTED'||ns.state==='DEGRADED-ON-RESERVE'?'target':ns.state==='OBSERVING'&&ns.certified===true?'source':null;
  if(!selected&&!model.transitioning)return neutral;
  var destination=model.transitioning?(ns.state==='RESTORING'?'source':'target'):null;
  function color(p,key){
    var state=p?profileHealth(p,now).state:'unknown';
    if(state==='failed')return 'failed';
    if(state==='inactive')return 'inactive';
    if(state==='unknown')return 'neutral';
    if(destination===key)return 'checking';
    if(state==='checking')return 'checking';
    return selected===key?'healthy':'ready';
  }
  return {source:color(source,'source'),target:color(target,'target'),direction:destination?(ns.state==='RESTORING'?'back':'forward'):selected==='target'?'forward':'none',moving:!!destination,selected:selected};
}

function autoNoInternetLink(){
  return E('a',{'href':'#help','click':function(ev){if(typeof openHelpTopic==='function'){ev.preventDefault();openHelpTopic('no-internet');}}},bi('Help: no internet?','Справка: нет интернета?'));
}
var AUTO_BLOCKERS={
  'GUARD-DEVICE-UNVERIFIED':['An enabled VPN interface has no readable live state. Check Network → Interfaces for the selected clients; deleted or disabled profiles are excluded.','Не удалось прочитать рабочее состояние включённого VPN-интерфейса. Проверьте выбранные клиенты в «Сеть → Интерфейсы»; удалённые и отключённые профили исключаются.'],
  'EXISTING-TUNNEL-BINDING-UNVERIFIED':['The two selected VPN clients need distinct, confirmed live interfaces, routing tables and marks. Check the selected pair and current tunnel state.','У двух выбранных VPN-клиентов должны быть разные подтверждённые интерфейсы, таблицы маршрутизации и метки. Проверьте выбранную пару и текущее состояние туннелей.'],
  'MT3000-FIRMWARE-UNVERIFIED':['The actual MT3000 firmware, kernel or architecture does not match the verified profile. Keep monitoring and check the router facts.','Фактическая прошивка, ядро или архитектура MT3000 не совпадает с проверенным профилем. Оставьте мониторинг и проверьте данные роутера.'],
  'MT3000-FIREWALL-UNVERIFIED':['This MT3000 firewall arrangement is not verified. Native switching remains blocked.','Этот вариант firewall MT3000 не проверен. Нативное переключение остаётся заблокировано.'],
  'FW3-INCLUDE-CONTRACT-UNVERIFIED':['The stock FW3 VPN include differs from the verified configuration. Review it before switching.','VPN include штатного FW3 отличается от проверенной конфигурации. Проверьте его перед переключением.'],
  'FW3-RUNTIME-STATE-UNVERIFIED':['The running FW3 state cannot be verified. A connected VPN alone is insufficient.','Не удалось проверить рабочее состояние FW3. Одного подключённого VPN недостаточно.'],
  'FW3-SELECTED-ZONE-UNVERIFIED':['The running firewall does not contain both verified VPN zones.','Рабочий firewall не содержит обе проверенные VPN-зоны.'],
  'FW3-TUNNEL-ZONE-MISSING':['The GL firewall settings have no zone for a tunnel of the pair. Re-create the line in GL, or allow the zone restore in the settings.','В настройках брандмауэра GL нет зоны для туннеля пары. Пересоздайте линию в GL или разрешите восстановление зоны в настройках.'],
  'VENDOR-WORKER-QUIET-UNVERIFIED':['Completion of the router background work is unconfirmed. New switching stays blocked.','Завершение фоновой работы роутера не подтверждено. Новое переключение заблокировано.'],
  'MONITOR-ONLY-DEPLOYMENT':['This installation is limited to monitoring. Native switching is disabled; monitoring does not certify router firmware coordination or the LAN path.','Эта установка ограничена мониторингом. Нативное переключение выключено; мониторинг не подтверждает координацию с прошивкой роутера и путь LAN.'],
  'MONITOR-ONLY-INVALID':['The deployment mode could not be verified. Native actions remain blocked until the deployment settings are checked.','Не удалось проверить режим установки. Нативные действия остаются заблокированы до проверки параметров установки.'],
  'NATIVE-PROGRESS-UNVERIFIED':['Controller progress records cannot be trusted. New actions are blocked; Stop and recovery from a trusted journal remain available. Review the diagnostics before retrying.','Записям состояния контроллера нельзя доверять. Новые действия заблокированы; остановка и восстановление по доверенному журналу остаются доступны. Перед повтором проверьте диагностику.'],
  'RESERVE-IDENTITY-UNKNOWN':['Current reserve identity could not be matched to comparable observations. Its health and any automatic return remain unconfirmed.','Не удалось сопоставить текущий резерв с подходящими наблюдениями. Его здоровье и автоматический возврат остаются неподтверждёнными.'],
  'OBSERVATION-STALE':['Current tunnel or probe observations are missing or stale. Wait for fresh matching observations; old measurements cannot authorize a change.','Текущие наблюдения туннеля или проверок отсутствуют либо устарели. Дождитесь свежих согласованных данных; старые измерения не разрешают изменение.'],
  'VENDOR-IDENTITY-UNKNOWN':['The router tunnel binding is unknown or ambiguous. Save an active source and reserve in Settings after their exact bindings are observed.','Привязка туннеля роутера неизвестна или неоднозначна. Сохраните активный основной и резервный профили в настройках после наблюдения точных привязок.'],
  'VENDOR-SAME-TUNNEL':['Both profiles belong to one router tunnel. Server selection inside it belongs to the router firmware; this app does not switch that pair.','Оба профиля относятся к одному туннелю роутера. Выбор серверов внутри него относится к штатной прошивке; приложение не переключает такую пару.'],
  'RESERVE-NOT-CONNECTED':['The reserve channel is enabled but not connected. Auto tries to start it by itself (at most every two minutes); the primary keeps working meanwhile. If it stays down, check or replace the reserve server.','Резервный канал включён, но не подключён. Auto сам пытается его запустить (не чаще раза в две минуты); основной канал пока работает. Если резерв не поднимается, проверьте или замените сервер резерва.'],
  'PROFILE-IDENTITY-CHANGED':['The configured profile or tunnel binding changed. Old checks no longer describe the current member; wait for fresh observations and repeat validation.','Профиль или привязка туннеля изменились. Старые проверки больше не описывают текущий сервер; дождитесь свежих наблюдений и повторите проверку.'],
  'VENDOR-SETTLING':['The configured tunnel identity observation window is still pending. This does not establish whether firmware retries have finished.','Окно наблюдения за конфигурацией туннеля ещё не завершено. Это не устанавливает, закончились ли повторные попытки прошивки.'],
  'CONTROL-REVISION-STALE':['Auto controls changed. Refresh the current state before starting again.','Состояние управления Auto изменилось. Обновите данные перед новым запуском.'],
  'START-STATE-UNVERIFIED':['Saved Auto state could not be verified. Stop Auto, review the settings, then try again.','Не удалось проверить сохранённое состояние Auto. Остановите Auto, проверьте настройки и повторите попытку.'],
  'STOP-SUPERSEDED-START':['Turning Auto off cancelled this pending start. Turn the Auto switch on again when ready.','Выключение Auto отменило ожидающий запуск. При необходимости снова включите переключатель Auto.'],
  'START-CONFIG-CHANGED':['Settings changed while checking. Review them and try Start again.','Настройки изменились во время проверки. Проверьте их и повторите запуск.'],
  "LAN-TRIAL-REQUIRED":["This selected client-confirmed mode requires its matching LAN trial. Prepared continuous router-probed mode does not use this certificate.", "Выбранному клиентскому режиму нужен соответствующий LAN-тест. Подготовленный непрерывный router-probed режим этот сертификат не использует."],
  "BOUNDED-DEADLINE-REQUIRED":["A bounded window is missing/expired for the selected trial. Verify actual recovery and time before a new authorized run.", "Для выбранного теста нет действующего ограниченного окна. До нового разрешённого запуска проверьте фактическое восстановление и время."],
  'SESSION-LOSS-NOT-ACCEPTED':['Confirm in Settings that a short reconnection of calls and sessions is acceptable.','Подтвердите в настройках, что кратковременный разрыв звонков и сессий допустим.'],
  'TRANSACTION-IN-PROGRESS':['An unfinished switch record is open on the router. If a switch is running, wait for it or turn Auto off with its switch; without a running switch, recovery is needed.','На роутере открыта запись незавершённого переключения. Если переключение выполняется, дождитесь его или выключите Auto переключателем; без выполняющегося переключения нужно восстановление.'],
  "TRIAL-ATTEMPT-LIMIT":["The trial attempt budget is exhausted. Preserve failures and respect the budget/cooldown; never reset a nonce or ledger to bypass it.", "Бюджет попыток теста исчерпан. Сохраните отказы и соблюдайте бюджет/паузу; не сбрасывайте nonce или журнал ради обхода."],
  'UNSUPPORTED-BOARD':['Native switching requires a verified GL-MT6000 or GL-MT3000 firmware profile. Choosing a model does not bypass these checks.','Нативное переключение требует проверенного профиля прошивки GL-MT6000 или GL-MT3000. Выбор модели не отменяет эти проверки.'],
  'UNSUPPORTED-FIRMWARE':['Switching is verified only for GL.iNet firmware 4.11.0.','Переключение проверено только для прошивки GL.iNet 4.11.0.'],
  'FIRMWARE-UNKNOWN':['The router model or firmware could not be read.','Не удалось определить модель или прошивку роутера.'],
  'VENDOR-CODE-CHANGED':['GL.iNet system scripts differ from the audited ones. Switching stays blocked.','Системные скрипты GL.iNet отличаются от проверенных. Переключение заблокировано.'],
  'VENDOR-CODE-UNVERIFIED':['GL.iNet system scripts could not be verified.','Не удалось проверить системные скрипты GL.iNet.'],
  'VENDOR-WORKER-BUSY':['The router is applying its own VPN change right now. Try again in a minute.','Роутер сейчас сам применяет изменение VPN. Повторите через минуту.'],
  'HARDWARE-ACCELERATOR-UNVERIFIED':['Hardware acceleration (HNAT) is not confirmed disabled. It must be off for the LAN check to be trustworthy.','Аппаратное ускорение (HNAT) не подтверждено как выключенное. Для достоверной проверки оно должно быть выключено.'],
  'SOFTWARE-ACCELERATOR-UNVERIFIED':['A software acceleration module is loaded and not confirmed disabled.','Загружен модуль программного ускорения, его отключение не подтверждено.'],
  'FLOW-OFFLOAD-ENABLED':['Firewall flow offloading is on. Turn it off in the router firewall settings.','Включён flow offloading в firewall. Выключите его в настройках firewall роутера.'],
  'IPV6-NOT-EXPLICITLY-DISABLED':['IPv6 must be explicitly turned off on the router (IPv6 leaks are not covered).','IPv6 на роутере должен быть явно выключен (утечки IPv6 не контролируются).'],
  'KILLSWITCH-NOT-ENABLED':['Kill Switch must be on for every active VPN rule.','Kill Switch должен быть включён для каждого активного VPN-правила.'],
  'DIRECT-WAN-FALLBACK':['The router is allowed to bypass the VPN. Disable the direct-internet fallback in GL.iNet VPN settings.','Роутеру разрешён выход мимо VPN. Отключите прямой выход в интернет в настройках VPN GL.iNet.'],
  'VPN-POLICY-DISABLED':['The global VPN policy is off in the router settings.','Глобальная VPN-политика выключена в настройках роутера.'],
  'TWO-TO-SIXTEEN-GENERIC-RULES-REQUIRED':['Two or more general (all-traffic) VPN rules are required.','Нужно два или больше общих VPN-правил (для всего трафика).'],
  'GENERIC-RULES-NOT-ADJACENT':['The general VPN rules must follow one another without special rules between them.','Общие VPN-правила должны идти подряд, без специальных правил между ними.'],
  'GENERIC-DUPLICATE-INTERFACE':['Two general rules use the same VPN interface.','Два общих правила используют один и тот же VPN-интерфейс.'],
  'SPECIAL-RULES-MUST-PRECEDE-GENERIC':['Special rules (by device or destination) must be placed before the general rules.','Специальные правила (по устройствам или назначениям) должны стоять до общих.'],
  'SOURCE-RESERVE-NOT-CONFIGURED':['Choose a primary and a different reserve profile in Settings.','Выберите в настройках основной и другой, резервный профиль.'],
  'PROFILE-INACTIVE':['The primary or the reserve tunnel is not connected. Connect both in GL.iNet VPN Dashboard.','Основной или резервный туннель не подключён. Подключите оба в VPN Dashboard GL.iNet.'],
  'PROFILES-NOT-GENERIC-RULES':['The chosen profiles are not general VPN rules in the router policy.','Выбранные профили не являются общими VPN-правилами в политике роутера.'],
  'SAME-INTERFACE':['Primary and reserve use the same interface.','Основной и резервный профили используют один интерфейс.'],
  "POLICY-ORDER-DIRECTION-UNVERIFIED":["Policy-order direction has not been established for this mode. The client-confirmed helper and prepared continuous workflow have different setup evidence.", "Направление политики для этого режима ещё не установлено. У клиентского помощника и подготовленного непрерывного режима разные данные настройки."],
  'LAN-LAYOUT-UNSUPPORTED':['The LAN is not on the standard br-lan bridge.','Локальная сеть не на стандартном мосту br-lan.'],
  'PROFILE-NOT-MONITORED':['Enable monitoring for both chosen profiles in Settings.','Включите наблюдение для обоих выбранных профилей в настройках.'],
  'NFT-GUARD-UNAVAILABLE':['The router firewall tool (nft) is unavailable.','Недоступен инструмент firewall роутера (nft).'],
  'POLICY-READ-FAILED':['The router VPN policy could not be read.','Не удалось прочитать VPN-политику роутера.'],
  'UPLINK-LINK-DOWN':['The internet cable/uplink is down; changing VPN would not help.','Нет связи с интернет-провайдером; смена VPN не поможет.'],
  "LEASE-INTEGRITY-FAILED":["The bounded lease record failed integrity checks. Preserve it and inspect recovery/storage; do not delete it or create another lease as a bypass.", "Запись ограниченного окна не прошла проверку целостности. Сохраните её и проверьте восстановление/хранилище; не удаляйте и не создавайте другое окно как обход."],
  'LEASE-STORAGE-FAILED':['The test window could not be stored on the router.','Не удалось сохранить окно теста на роутере.'],
  'LEGACY-LEASE-RECOVERY':['An old transaction needs recovery; wait or turn Auto off with its switch.','Старая транзакция требует восстановления; подождите или выключите Auto переключателем.'],
  'JOURNAL-INTEGRITY-FAILED':['The transaction journal is damaged. Switching is blocked and LAN traffic may be held; see the emergency steps in router-test-kit/EMERGENCY.md.','Журнал транзакций повреждён. Переключение заблокировано, трафик LAN может удерживаться; см. аварийные шаги в router-test-kit/EMERGENCY.md.'],
  'HISTORY-001':['The history file is damaged or the router clock went backwards.','Файл истории повреждён или часы роутера пошли назад.'],
  'EXTERNAL-POLICY-CHANGE-GUARD-RETAINED':['The router VPN policy was changed by someone else during a switch; LAN traffic is held. Check the rule order and see router-test-kit/EMERGENCY.md.','Политику VPN роутера изменили во время переключения; трафик LAN удерживается. Проверьте порядок правил, см. router-test-kit/EMERGENCY.md.'],
  'ROLLBACK-UNVERIFIED-GUARD-RETAINED':['The rollback could not be verified; LAN traffic is held. See router-test-kit/EMERGENCY.md.','Откат не удалось подтвердить; трафик LAN удерживается. См. router-test-kit/EMERGENCY.md.'],
  "CLIENT-CONFIRMATION-TIMEOUT":["Required client confirmation did not arrive in time. Recovery was requested; verify whether the original route returned or reserve was retained.", "Нужное подтверждение клиента не пришло вовремя. Восстановление запрошено; проверьте, вернулся ли исходный маршрут или сохранён резерв."],
  'CLIENT-STOP':['Stopped by request.','Остановлено по запросу.'],
  'TARGET-HTTPS-DNS-FAILED':['The reserve did not pass the DNS/HTTPS check.','Резерв не прошёл проверку DNS/HTTPS.'],
  'LAN-BASELINE-NOT-SOURCE':['The LAN computer is not currently using the primary route.','Компьютер в LAN сейчас не использует основной маршрут.'],
  'RESERVE-EXIT-NOT-DISTINCT':['Primary and reserve have the same external IP; the switch could not be proven.','У основного и резервного одинаковый внешний IP; переключение невозможно доказать.'],
  'VENDOR-APPLY-FAILED':['The router failed to apply the change; it was rolled back.','Роутер не смог применить изменение; выполнен откат.'],
  'POLICY-CHANGED-DURING-APPLY':['The policy changed while switching; it was rolled back.','Политика изменилась во время переключения; выполнен откат.'],
  'NATIVE-SYSTEM-001':['Internal controller error. See the Service monitor.','Внутренняя ошибка контроллера. См. «Службу мониторинга».'],
  'TERMS-NOT-ACCEPTED':['The terms of use are not accepted yet. Open this page in LuCI and accept them on the first screen.','Условия использования ещё не приняты. Откройте эту страницу в LuCI и примите их на первом экране.'],
  'RETURN-NOT-APPLICABLE':['There is nothing to return from: Auto is not holding the reserve.','Возвращаться не откуда: Auto не удерживает резерв.'],
  'SOURCE-NOT-HEALTHY':['The primary does not pass its check right now, so the router stays on the reserve. Try again when the primary works.','Основной VPN сейчас не проходит проверку, роутер остаётся на резерве. Повторите, когда основной заработает.'],
  'JOURNAL-UNVERIFIED':['The transaction journal could not be verified. Use the emergency steps in router-test-kit/EMERGENCY.md.','Журнал транзакций не удалось проверить. Используйте аварийные шаги из router-test-kit/EMERGENCY.md.'],
  'EXTERNAL-POLICY-CHANGE':['The router VPN rules were changed by someone else. Auto stopped and released its traffic block; check the VPN rules in GL.iNet.','Правила VPN на роутере изменил кто-то другой. Auto остановлен и снял свою блокировку трафика; проверьте правила VPN в GL.iNet.'],
  'EXTERNAL-POLICY-CHANGE-RELEASED':['The router VPN rules were changed by someone else. Auto stopped and released its traffic block; check the VPN rules in GL.iNet.','Правила VPN на роутере изменил кто-то другой. Auto остановлен и снял свою блокировку трафика; проверьте правила VPN в GL.iNet.'],
  'ROLLBACK-UNVERIFIED':['The return to the previous route could not be verified. Traffic is allowed only through VPN tunnels; check the VPN rule order in GL.iNet.','Возврат на прежний маршрут не удалось подтвердить. Трафик разрешён только через VPN-туннели; проверьте порядок правил VPN в GL.iNet.'],
  'ENVIRONMENT-EVIDENCE-UNAVAILABLE':['The router has not yet reported what it is made of (model, firmware, installed tools). Monitoring starts by itself: wait a minute and reload the page.','Роутер ещё не сообщил, из чего он состоит (модель, прошивка, установленные программы). Мониторинг запускается сам: подождите минуту и обновите страницу.'],
  'MONITOR-EVIDENCE-STALE':['There is no fresh data from the monitor. Monitoring starts by itself; wait a minute and reload. If it stays, press Restore monitoring in Monitoring service (Settings → System and diagnostics; Console: System tab) or see Help → “The page is old, empty or says the monitor is not running”.','Нет свежих данных от мониторинга. Мониторинг запускается сам; подождите минуту и обновите страницу. Если не помогло, нажмите «Восстановить мониторинг» в «Служба мониторинга» («Настройки → Система и диагностика»; в «Пульте» — вкладка «Система») или см. «Помощь» → «Страница старая, пустая или пишет, что мониторинг не работает». Без мониторинга Auto использовать нельзя.'],
  'NATIVE-START-CERTIFICATION-REQUIRED':['Nothing blocks you here, but the router itself still checks everything again at the moment you turn Auto on (current device, time window, your computer’s confirmation, safe return).','Здесь ничто не мешает, но роутер всё равно перепроверит всё в момент включения Auto (текущее устройство, окно времени, подтверждение вашего компьютера, безопасный возврат).'],
  'OPERATOR-RETURN':['Returned to the primary on your request.','Возврат на основной выполнен по вашему запросу.'],
  'PRIMARY-RECOVERED':['The primary recovered and Auto returned to it.','Основной восстановился, Auto вернулся на него.']
};
function autoBlockerText(code){
  if(code==='RESERVE-NOT-CONNECTED'&&UI_AUTO_LAST_ON===null)return bi('The reserve is not connected; Auto is off.','Резерв не подключён; Auto выключен.');
  var row=Object.prototype.hasOwnProperty.call(AUTO_BLOCKERS,code)?AUTO_BLOCKERS[code]:null;
  var guide=typeof AUTO_REMEDIES!=='undefined'&&AUTO_REMEDIES[autoRemedyKey(code)];
  if(!row&&!/^[A-Z][A-Z0-9-]{1,95}$/.test(String(code)))return bi('Unrecognised controller code; see the Service monitor.','Неизвестный код контроллера; см. «Службу мониторинга».');
  var table=!row&&!guide&&typeof ERROR_ROWS!=='undefined'?ERROR_ROWS.filter(function(r){return r[0]===code;})[0]:null;
  return row?bi(row[0],row[1]):guide?bi(guide.title[0],guide.title[1]):table?bi(table[2],table[3]):bi('Code '+code+': see its row in Events and errors.','Код '+code+': описание в «События и ошибки».');
}
var AUTO_REMEDIES={
  'acceleration':{
    title:['Disable network acceleration','Отключите сетевое ускорение'],path:['GL.iNet → NETWORK → Network Acceleration','GL.iNet → Сеть → Сетевое ускорение (Network Acceleration)'],
    text:['Turn Enable off and click Apply. Selecting Auto, Hardware or Software mode does not disable acceleration. Return here and check readiness again; Auto VPN needs a separate Start. Older firmware calls this menu Hardware Acceleration.','Выключите переключатель Enable («Включить») и нажмите Apply («Применить»). Выбор режима Auto, Hardware или Software не отключает ускорение. Вернитесь сюда и обновите готовность; Auto VPN запускается отдельно. В старых прошивках пункт называется Hardware Acceleration.'],
    route:'/#/netnat',docs:'https://docs.gl-inet.com/router/en/4/interface_guide/network_acceleration/'},
  'offload':{
    title:['Disable firewall flow offloading','Отключите flow offloading в firewall'],path:['LuCI → Network → Firewall → General Settings → Routing/NAT Offloading','LuCI → Сеть → Межсетевой экран → Общие настройки → Routing/NAT Offloading'],
    text:['Clear Software flow offloading and Hardware flow offloading, then Save & Apply. Return here and check readiness again.','Снимите Software flow offloading и Hardware flow offloading, затем нажмите Save & Apply («Сохранить и применить»). Вернитесь сюда и обновите готовность.'],route:'/cgi-bin/luci/admin/network/firewall'},
  'pair':{
    title:['Review the current VPN pair','Проверьте текущую пару VPN'],path:['Settings → Channels: primary and reserve (Console: Channels → Change the channel pair)','Настройки → Каналы: основной и резерв (в «Пульте» — Каналы → Изменить пару каналов)'],
    text:['The selected channel was removed, rebound or is not supported by this controller. Review the actual tunnel bindings in GL.iNet → VPN → VPN Dashboard, then explicitly save a supported pair here. On the prepared MT3000 mode these are wgclient1 and ovpnclient1; a server catalogue entry is not a second tunnel.','Выбранный канал удалён, перепривязан или не поддерживается этим контроллером. Проверьте привязки в GL.iNet → VPN → VPN Dashboard, затем явно сохраните здесь поддерживаемую пару. Для подготовленного режима MT3000 это wgclient1 и ovpnclient1; запись каталога серверов не является вторым туннелем.'],route:'#settings'},
  'recovery':{
    title:['Router configuration differs from the saved session','Конфигурация роутера отличается от сохранённой сессии'],path:['Home → Auto switch (Console: the top strip)','Главная → переключатель Auto (в «Пульте» — верхняя полоса)'],
    text:['A protected router setting no longer matches the saved Auto session. Who or what changed it is not established: an edit in the stock panel and the stock router services can both change it. When you turn Auto on, it archives the old session and adopts the current settings by itself. If it refuses again within 15 minutes, the settings are still changing: wait and turn the Auto switch on once more.','Защищённая настройка роутера не совпадает с сохранённой сессией Auto. Кто или что её изменил, не установлено: её могут менять и правка в штатной панели, и штатные службы роутера. При включении Auto сам архивирует старую сессию и примет текущие настройки. Если в течение 15 минут отказ повторяется, настройки ещё меняются: подождите и включите переключатель Auto ещё раз.'],route:'#settings'},
  'unfinished':{
    title:['Unfinished switch needs recovery','Незавершённое переключение требует восстановления'],path:['Home → Events and reasons → this code (Console: Log tab)','Главная → События и причины → этот код (в «Пульте» — вкладка «Журнал»)'],
    text:['A previous switch or Auto session did not finish and is not running. Its journal and safety guard are kept; the traffic channel is not verified. Start and manual switching are refused until recovery completes, so repeated presses do not help. If Auto is already off, press Stop (the switch offers it): the program returns the original route and finishes the recovery. This is not a sign that you changed settings.','Предыдущее переключение или сессия Auto не завершились и не выполняются. Журнал и защита сохранены; канал трафика не подтверждён. Start и ручное переключение отклоняются до завершения восстановления, поэтому повторные нажатия не помогут. Если Auto уже выключен, нажмите Stop (переключатель предлагает его): программа вернёт исходный маршрут и завершит восстановление. Это не признак того, что вы меняли настройки.'],route:'#events',label:['Open events','Открыть события']}
};
AUTO_REMEDIES.preparation={title:['Complete router preparation','Завершите подготовку роутера'],path:['Settings → System and diagnostics → Router readiness (Console: System tab)','Настройки → Система и диагностика → Готовность роутера (в «Пульте» — вкладка «Система»)'],text:['Open Router readiness: the row Router preparation (acceleration) says whether preparation is needed. Turning Auto on performs what can be repaired without a restart; a refusal names its code, press it for the exact step. A failed boot or runtime check remains separate from the hardware acceleration switch.','Откройте «Готовность роутера»: строка «Подготовка роутера (ускорение)» показывает, нужна ли подготовка. Включение Auto выполняет то, что можно исправить без перезагрузки; отказ называет свой код — нажмите его, чтобы увидеть точный шаг. Ошибки автозапуска и работающих модулей проверяются отдельно от переключателя аппаратного ускорения.'],route:'#readiness'};
['wgclient1','ovpnclient1'].forEach(function(name){AUTO_REMEDIES['autostart-'+name]={title:['Review '+name+' startup','Проверьте автозапуск '+name],path:['LuCI → Network → Interfaces → '+name+' → Edit → General Setup','LuCI → Сеть → Интерфейсы → '+name+' → Изменить → Основные настройки'],text:['After stopping Auto and verifying completed recovery, clear Bring up on boot for this interface, then Save & Apply. Auto manages its startup separately. This is a startup check, not a hardware acceleration failure.','После остановки Auto и подтверждённого завершения восстановления снимите Bring up on boot («Поднимать при загрузке») у этого интерфейса, затем Save & Apply («Сохранить и применить»). Auto управляет запуском отдельно. Это проверка автозапуска, а не ошибка аппаратного ускорения.'],route:'/cgi-bin/luci/admin/network/network'};});
AUTO_REMEDIES.stockboot={title:['Disable competing VPN startup','Отключите конкурирующий автозапуск VPN'],path:['LuCI → System → Startup → vpn-client','LuCI → Система → Автозагрузка → vpn-client'],text:['After stopping Auto and verifying completed recovery, use Disable for vpn-client in the startup list. Disable changes startup; Stop is a different action and disconnects the running service. Return here and check preparation again.','После остановки Auto и подтверждённого завершения восстановления нажмите Disable («Отключить») у vpn-client в списке автозапуска. Это отключает запуск при загрузке. Кнопка Stop («Остановить») выполняет другое действие и останавливает работающую службу. Вернитесь сюда и повторите проверку подготовки.'],route:'/cgi-bin/luci/admin/system/startup'};
function autoRemedyKey(code){
  if(code==='PREP-SOURCE-AUTOSTART')return 'sourceboot';
  if(code==='PREP-TARGET-AUTOSTART')return 'targetboot';
  if(code==='PREPARATION-RESTART-REQUIRED')return 'restart';
  if(/^PREPARATION-/.test(code||''))return 'preparation';
  if(code==='PREP-WGCLIENT1-AUTOSTART')return 'autostart-wgclient1';
  if(code==='PREP-OVPNCLIENT1-AUTOSTART')return 'autostart-ovpnclient1';
  if(code==='PREP-STOCK-VPN-BOOT')return 'stockboot';
  if(['HARDWARE-ACCELERATOR-UNVERIFIED','SOFTWARE-ACCELERATOR-UNVERIFIED','PREP-HNAT-CONFIG','PREP-SFE-BOOT','PREP-SFE-AUTOLOAD','PREP-SFE-RUNTIME'].indexOf(code)>=0)return 'acceleration';
  if(code==='FLOW-OFFLOAD-ENABLED')return 'offload';
  if(code==='PAIR-PREPARATION-REQUIRED'||/^PREP-/.test(code||''))return 'preparation';
  if(['SOURCE-RESERVE-NOT-CONFIGURED','VENDOR-IDENTITY-UNKNOWN','PROFILE-IDENTITY-CHANGED','RESERVE-NOT-CONNECTED','EXISTING-TUNNEL-BINDING-UNVERIFIED','PAIR-PROFILES-UNVERIFIED'].indexOf(code)>=0)return 'pair';
  if(/^PAIR-(RECOVERY-REQUIRED|STATE-UNVERIFIED)$/.test(code||'')||code==='JOURNAL-INTEGRITY-FAILED'||code==='SWITCH-RESULT-UNCONFIRMED')return 'unfinished';
  if(/^PAIR-EXTERNAL-/.test(code||''))return 'recovery';
  return null;
}
function autoRemedyHref(guide){
  if(guide.route==='/#/netnat'){
    var loc=typeof window!=='undefined'&&window.location;
    return loc&&loc.hostname?(loc.protocol==='https:'?'https:':'http:')+'//'+loc.hostname+guide.route:guide.docs;
  }
  return guide.route;
}
function renderAutoRemedy(code){
  var g=AUTO_REMEDIES[autoRemedyKey(code)];if(!g)return null;
  var nodes=[E('strong',{},bi(g.title[0],g.title[1])),E('p',{},bi(g.path[0],g.path[1])),E('p',{},bi(g.text[0],g.text[1])),E('a',{'href':autoRemedyHref(g),'class':'cbi-button','target':g.route.charAt(0)==='#'?null:'_blank','rel':'noopener noreferrer','click':function(event){if(g.route.charAt(0)==='#'&&typeof minimumNavigate==='function'&&minimumNavigate){event.preventDefault();minimumNavigate(g.route.slice(1));}}},bi((g.label||['Open settings'])[0],(g.label||[0,'Открыть настройки'])[1]))];
  if(g.docs)nodes.push(E('p',{},E('a',{'href':g.docs,'target':'_blank','rel':'noopener noreferrer'},bi('GL.iNet instructions','Инструкция GL.iNet'))));
  if(typeof renderPreparationButtons==='function'){var preparationButtons=renderPreparationButtons(code);if(preparationButtons)nodes.splice(1,0,preparationButtons);}
  if(autoRemedyKey(code)==='acceleration')nodes.push(E('p',{},bi('If it is already off but the check still fails, open Router readiness (Settings → System and diagnostics; Console: System tab) and the code of the refusal for the exact failed check. Saved configuration and loaded runtime acceleration are checked separately.','Если уже выключено, а ошибка остаётся, откройте «Готовность роутера» («Настройки → Система и диагностика»; в «Пульте» — вкладка «Система») и код отказа: там указан конкретный непрошедший пункт. Сохранённые настройки и фактически работающее ускорение проверяются отдельно.')));
  return E('div',{'class':'hv-chart-card hv-auto-remedy','data-auto-remedy':code},nodes);
}
['PAIR-EXTERNAL-POLICY-CHANGE','PAIR-EXTERNAL-NETWORK-CHANGE','PAIR-EXTERNAL-CONFIG-CHANGE','PAIR-RECOVERY-REQUIRED','PAIR-STATE-UNVERIFIED','PAIR-PROFILES-UNVERIFIED','EXISTING-TUNNEL-BINDING-UNVERIFIED','PAIR-PREPARATION-REQUIRED','PREP-HNAT-CONFIG','PREP-WGCLIENT1-AUTOSTART','PREP-OVPNCLIENT1-AUTOSTART','PREP-STOCK-VPN-BOOT','PREP-SFE-BOOT','PREP-SFE-AUTOLOAD','PREP-SFE-RUNTIME'].forEach(function(code){
  if(!Object.prototype.hasOwnProperty.call(AUTO_BLOCKERS,code)){var guide=AUTO_REMEDIES[autoRemedyKey(code)];AUTO_BLOCKERS[code]=guide.title.slice();}
});
AUTO_REMEDIES.restart={title:['Router restart required','Нужна перезагрузка роутера'],path:['LuCI → System → Reboot','LuCI → Система → Перезагрузка'],text:['The boot/acceleration setting is saved and verified. Restart this router deliberately, then wait for fresh preparation checks before a separate Auto Start. The preparation button never reboots the router itself.','Настройка автозапуска/ускорения сохранена и проверена. Отдельно перезагрузите этот роутер, дождитесь новых проверок подготовки и затем явно запустите Auto. Кнопка подготовки сама роутер не перезагружает.'],route:'/cgi-bin/luci/admin/system/reboot'};
AUTO_BLOCKERS['PREPARATION-RESTART-REQUIRED']=AUTO_REMEDIES.restart.title.slice();
AUTO_BLOCKERS['PREPARATION-RECOVERY-REQUIRED']=['A preparation change needs recovery','Изменение подготовки требует восстановления'];
['source','target'].forEach(function(role){
 var primary=role==='source',key=primary?'sourceboot':'targetboot';
 AUTO_REMEDIES[key]={title:primary?['Disable primary VPN boot startup','Отключите автозапуск основного VPN']:['Disable reserve VPN boot startup','Отключите автозапуск резервного VPN'],path:['LuCI → Network → Interfaces → selected '+(primary?'primary':'reserve')+' VPN → Edit → General Setup','LuCI → Сеть → Интерфейсы → выбранный '+(primary?'основной':'резервный')+' VPN → Изменить → Основные настройки'],text:['Disable Bring up on boot for the selected client. Auto manages startup separately; the current connection is preserved.','Выключите «Поднимать при загрузке» для выбранного клиента. Auto управляет запуском отдельно; текущее подключение сохраняется.'],route:'/cgi-bin/luci/admin/network/network'};
 AUTO_BLOCKERS['PREP-'+role.toUpperCase()+'-AUTOSTART']=AUTO_REMEDIES[key].title.slice();
});
// What must be true before Start can be accepted, in the order the owner can fix it.
var AUTO_LAN_ONLY=['LAN-TRIAL-REQUIRED','BOUNDED-DEADLINE-REQUIRED','SESSION-LOSS-NOT-ACCEPTED'];
function autoReadiness(status,inventory,now){
  var ns=status.native_failover||{},settings=(inventory&&inventory.settings)||{},rows=status.profiles||[];
  var monitorFresh=!status.rpc_error&&Number.isFinite(status.time)&&now-status.time>=-5&&now-status.time<=90;
  var controllerFresh=monitorFresh&&Number.isFinite(ns.time)&&now-ns.time>=-5&&now-ns.time<=30;
  function find(id){return rows.filter(function(p){return p.id===id;})[0];}
  var source=typeof vendorDisplayMember==='function'?vendorDisplayMember(status,inventory,'source',now):find(settings.plan_source),target=typeof vendorDisplayMember==='function'?vendorDisplayMember(status,inventory,'target',now):find(settings.plan_target);
  var configured=!!(settings.setup_complete&&source&&target&&source.id!==target.id);
  var bothHealthy=configured&&profileHealth(source,now).state==='healthy'&&profileHealth(target,now).state==='healthy';
  var technical=(Array.isArray(ns.blockers)?ns.blockers:[]).filter(function(code){return AUTO_LAN_ONLY.indexOf(code)<0;});
  var certified=controllerFresh&&(ns.certified===true||ns.state==='COMMITTED'||ns.state==='DEGRADED-ON-RESERVE');
  var steps=[
    {key:'monitor',done:monitorFresh,
     title:bi('Monitor is running','Мониторинг работает'),
     hint:bi('The router status is missing or stale. Monitoring starts by itself; wait a minute and reload the page.','Статус роутера отсутствует или устарел. Мониторинг запускается сам: подождите минуту и обновите страницу.')},
    {key:'profiles',done:bothHealthy,
     title:bi('Primary and reserve are chosen and healthy','Основной и резервный профили выбраны и работают'),
     hint:!configured?bi('Choose a primary and a different reserve in Settings → Channels: primary and reserve (Console: Channels → Change the channel pair).','Выберите основной и другой, резервный профиль: «Настройки → Каналы: основной и резерв» (в «Пульте» — «Каналы» → «Изменить пару каналов»).'):bi('Both tunnels must be connected and pass the DNS/HTTPS check. Connect them in GL.iNet VPN Dashboard.','Оба туннеля должны быть подключены и проходить проверку DNS/HTTPS. Подключите их в VPN Dashboard GL.iNet.')},
    {key:'session',done:settings.native_session_loss===true,
     title:bi('You accepted a brief call drop when switching','Вы согласились на короткий обрыв звонков при переключении'),
     hint:bi('A switch can interrupt calls and downloads for a few seconds. Confirm this in Settings (System setup).','Переключение может на несколько секунд прервать звонки и загрузки. Подтвердите это в «Настройках» (мастер системы).')},
    {key:'router',done:controllerFresh&&technical.length===0,codes:technical,
     title:bi('Router is ready for switching','Роутер готов к переключению'),
     hint:!controllerFresh?bi('The switching controller is not reporting. Check the Live log (Advanced menu).','Контроллер переключения не отвечает. Проверьте «Живой журнал» (меню «Расширенные настройки»).'):bi('The router reports conditions that block switching (listed below).','Роутер сообщает условия, блокирующие переключение (перечислены ниже).')},
    {key:'trial',done:certified,
     title:bi('LAN trial passed for this pair','LAN-тест для этой пары пройден'),
     hint:bi('On a computer connected by cable run the LAN helper: it briefly switches to the reserve and back and proves DNS, HTTPS and the exit IP from the LAN. Only then Start is accepted.','На компьютере, подключённом кабелем, запустите LAN-помощник: он кратко переключит на резерв и обратно и докажет работу DNS, HTTPS и внешнего IP из LAN. Только после этого «Старт» будет принят.')}
  ];
  var next=steps.filter(function(step){return !step.done;})[0]||null;
  return {steps:steps,next:next,ready:!next};
}

// One display contract for every Auto lamp, status text and switch. Enabled is the confirmed session,
// independent of its current health: a failed channel does not mean the owner turned Auto off.
var AUTO_SIGNAL_TABLE={
  working:{lamp:'green',enabled:true,working:true,text:['Auto works','Auto работает']},
  checking:{lamp:'yellow',enabled:true,working:false,text:['Auto is on · waiting or checking','Auto включён · ожидание или проверка']},
  pending:{lamp:'yellow',enabled:false,working:false,text:['Auto state is being confirmed','Состояние Auto подтверждается']},
  failure:{lamp:'red',enabled:true,working:false,text:['Auto is on · needs attention','Auto включён · требует внимания']},
  refused:{lamp:'red',enabled:false,working:false,text:['Auto needs attention','Auto требует внимания']},
  off:{lamp:'off',enabled:false,working:false,text:['Auto is off','Auto выключен']}
};
function autoPresentation(light){
  if(!light)return AUTO_SIGNAL_TABLE.pending;
  var enabled=light.enabled===true||light.enabled===undefined&&(light.running===true||light.hold===true||light.key==='ok'||light.key==='reserve');
  return AUTO_SIGNAL_TABLE[light.key==='off'?'off':light.key==='problem'?(enabled?'failure':'refused'):light.key==='ok'||light.key==='reserve'?(enabled?'working':'pending'):enabled?'checking':'pending'];
}
function autoEnabled(light){return autoPresentation(light).enabled;}
function autoStateText(light){var words=autoPresentation(light).text;return bi(words[0],words[1]);}
// Checks/waits are yellow. Only proven failures or 90 s without fresh data are red.
var AUTO_RPC_GRACE=90,UI_AUTO_LAST_ON=null,UI_RPC_LOST_SINCE=null,UI_DATA_LATE_SINCE=null,UI_TRANSIENT_SINCE=null,AUTO_TRANSIENT_GRACE=180;
// Waiting conditions the controller clears by itself on the next fresh pass; anything else is critical.
// PAIR-READINESS-CHANGED (alpha12, night 07-08.11.2026): a running session re-checks readiness right before a switch; a blocker
// there holds the session for one pass (HELD, 2-4 s on the MT3000) and resume_running() returns it to RUNNING. If it lasts beyond
// AUTO_TRANSIENT_GRACE the lamp turns grey stale with the code, like every other wait.
var AUTO_TRANSIENT=['OBSERVATION-STALE','VENDOR-SETTLING','VENDOR-WORKER-BUSY','VENDOR-WORKER-QUIET-UNVERIFIED','PROFILE-IDENTITY-CHANGED','VENDOR-IDENTITY-UNKNOWN','KERNEL-POLICY-UNVERIFIED','STATUS-STALE','MONITOR-DATA-STALE','PAIR-READINESS-CHANGED'];
function autoCheckDue(status,now){var p=(status||{}).probe_policy||{},interval=p.effective_interval;return Number.isFinite(interval)&&interval>0&&Number.isFinite(status.time)&&now>=status.time+interval;}
function autoLightModel(status,inventory,now){
  var model=autoControlModel(status,now),ns=status.native_failover||{},intent=status.auto_control||{},state=ns.state;
  var blockers=(Array.isArray(ns.blockers)?ns.blockers:[]).filter(function(code){return AUTO_LAN_ONLY.indexOf(code)<0;});
  var sessionRuns=intent.requested==='on'&&['RUNNING','HELD'].indexOf(intent.pair_phase)>=0&&!model.awaiting;
  var confirmedOn=intent.requested==='on'&&['RUNNING','HELD'].indexOf(intent.pair_phase)>=0||intent.pair_phase==='STOPPING'&&UI_AUTO_LAST_ON!==null||model.on||(status.rpc_error||status.error)&&UI_AUTO_LAST_ON!==null;
  // alpha12: Auto working again (or off) ends a wait, so the next wait starts its own AUTO_TRANSIENT_GRACE
  function out(key,title,hint,code,running){if(key==='ok'||key==='reserve'||key==='off')UI_TRANSIENT_SINCE=null;var light={enabled:key!=='off'&&(confirmedOn||!intent.pair_phase&&running===true),running:running===true,key:key,
    icon:key==='off'?'○':key==='problem'?'!':key==='ok'?'✓':'⟳',title:title,hint:hint,code:code||null};
    light.lamp=autoSignal(light)==='off'?null:autoSignal(light);
    if(autoEnabled(light)&&typeof channelLampTone==='function'&&typeof manualConfirmedPath==='function')light.tunnels=['source','target'].map(function(role){var tone=channelLampTone(status,inventory,role,now,light);return {color:tone.color,carrier:tone.carrier};});
    return light;}
  if(!status.rpc_error&&!status.error){UI_RPC_LOST_SINCE=null;
    if(confirmedOn)UI_AUTO_LAST_ON=now;else UI_AUTO_LAST_ON=null;}
  else if(UI_RPC_LOST_SINCE===null)UI_RPC_LOST_SINCE=now;
  if(model.fresh)UI_DATA_LATE_SINCE=null;else if(UI_DATA_LATE_SINCE===null)UI_DATA_LATE_SINCE=now;
  // A stopped monitor is a failure; a missed RPC waits out its 90-second grace below.
  var monitorLamp=typeof monitorLightModel==='function'?monitorLightModel(status,inventory,now,false):null;
  if(monitorLamp&&monitorLamp.lamp==='red'&&!model.fresh&&!status.rpc_error&&!status.error)return out('problem',bi('No connection to the router program','Нет связи с программой роутера'),bi('Monitoring cannot be read, so the page cannot see Auto. If the router is running, Auto keeps working on it by itself; after a power cut it comes back by itself.','Мониторинг не читается, поэтому страница не видит Auto. Если роутер работает, Auto продолжает работать на нём сам; после отключения питания он возвращается сам.'),monitorLamp.code||'STATUS-STALE');
  if(typeof uiBootResuming==='function'&&uiBootResuming(status,now))return out('switching',bi('Restoring after a router restart','Восстановление после перезапуска роутера'),bi('The router was restarted. Auto finishes the interrupted switch, waits for the VPN channels and turns itself back on. Nothing needs to be pressed; this usually takes 3–4 minutes after power-on.','Роутер перезапускался. Auto завершает прерванное переключение, ждёт VPN-каналы и включится сам. Нажимать ничего не нужно; обычно это 3–4 минуты после включения питания.'),'AUTO-RESUME-PENDING',false);
  var br=status.boot_resume;if(br&&br.state==='FAILED'&&br.trigger==='boot'&&intent.requested!=='on'&&!/^AUTO-RESUME-/.test(br.code||'A'))return out('problem',bi('Auto did not resume','Auto не вернулся'),bi('The router keeps trying every 10 min; tunnels keep working. Start, or Stop to cancel.','Роутер пробует каждые 10 мин; туннели работают. Start или Stop для отмены.'),br.code);
  var command=typeof autoCommandOperation==='function'?autoCommandOperation(status,now):null;
  // Pending commands expire with the transport grace.
  var silent=!model.fresh&&Math.max(UI_RPC_LOST_SINCE===null?0:now-UI_RPC_LOST_SINCE,UI_DATA_LATE_SINCE===null?0:now-UI_DATA_LATE_SINCE)>AUTO_RPC_GRACE;
  if((command==='starting'||command==='stopping')&&!silent)return out('switching',command==='starting'?bi('Turning Auto on…','Включение Auto…'):bi('Turning Auto off…','Выключение Auto…'),bi('Waiting for the router to confirm the command.','Ждём подтверждения команды роутером.'));
  if(command==='unconfirmed')return out('unknown',bi('Auto command is not confirmed','Команда Auto не подтверждена'),bi('The router has not confirmed completion. Refreshing its state; Stop remains available.','Роутер не подтвердил завершение. Обновляем его состояние; Stop остаётся доступен.'),'AUTO-CONTROL-UNCONFIRMED');
  if(model.paused)return out('switching',bi('Auto paused for speed test','Auto на паузе для теста скорости'),bi('Background checks are paused. They resume before Auto; a manual Stop stays in force.','Фоновые проверки приостановлены. Они возобновятся перед Auto; ручной Stop сохраняет силу.'));
  var manual=typeof manualOperationModel==='function'?manualOperationModel(status,now):null,recovery=typeof uiRecoveryModel==='function'&&!(manual&&manual.busy&&!manual.uncertain)?uiRecoveryModel(status,now):null;
  if(recovery)return out('problem',recovery.code==='SWITCH-RESULT-UNCONFIRMED'?bi('Switch result not confirmed','Результат переключения не подтверждён'):bi('Recovery needed','Нужно восстановление'),uiRecoveryText(recovery),recovery.code);
  var lostFor=Math.max(UI_RPC_LOST_SINCE===null?0:now-UI_RPC_LOST_SINCE,UI_DATA_LATE_SINCE===null?0:now-UI_DATA_LATE_SINCE),turnedOn=confirmedOn;
  var onlyTransient=blockers.every(function(code){return AUTO_TRANSIENT.indexOf(code)>=0;});
  if(!model.fresh&&state==='BLOCKED'&&!onlyTransient)return out('problem',autoStateText({key:'problem',enabled:confirmedOn}),autoBlockerText(blockers[0]),blockers[0]);
  if(!model.fresh&&turnedOn&&onlyTransient&&lostFor<=AUTO_RPC_GRACE){var late=out('unknown',status.rpc_error||status.error?bi('No answer, retrying','Нет ответа, повтор'):bi('Updating data','Обновление данных'),bi('Auto stays on. Fresh data from the router has not arrived yet; this is not an error. Red is shown only if the router stays silent for 90 s.','Auto остаётся включённым. Свежие данные роутера ещё не пришли; это не ошибка. Красный будет, только если роутер молчит дольше 90 с.'),null,true);late.stale=true;return late;}
  // Confirmed OFF stays dark during a short data delay.
  if(!model.fresh&&intent.requested==='off'&&intent.pair_phase==='STOPPED'&&onlyTransient&&lostFor<=AUTO_RPC_GRACE)return out('off',bi('Auto is off · updating data','Auto выключен · обновление данных'),bi('Auto was off in the last router answer. Fresh data has not arrived yet; red is shown only if the router stays silent for 90 s.','В последнем ответе роутера Auto был выключен. Свежие данные ещё не пришли; красный будет, только если роутер молчит дольше 90 с.'));
  if(!model.fresh)return out(silent?'problem':'unknown',status.rpc_error||status.error?bi('No connection to the router program','Нет связи с программой роутера'):bi('Controller state is out of date','Состояние контроллера устарело'),status.rpc_error||status.error?bi('The page gets no answer from the router program.','Страница не получает ответ от программы роутера.'):bi('The router answers, but the Auto controller has not reported a current state. Check Monitoring service in Settings → System and diagnostics (Console: System tab) and make sure the monitor is running.','Роутер отвечает, но контроллер Auto не сообщил актуальное состояние. Проверьте «Служба мониторинга» в «Настройки → Система и диагностика» (в «Пульте» — вкладка «Система»): мониторинг должен работать.'));
  if(ns.proof_scope==='router-probed-ipv4'&&ns.mode==='continuous-pair'){
    var scopeHint='';
    if(model.awaiting)return out('switching',bi('Starting or stopping Auto','Запуск или остановка Auto'),scopeHint);
    if(model.transitioning&&typeof uiTransitionModel==='function'&&uiTransitionModel(status,now).state==='RECOVERING')return out('switching',bi('Recovery after an interrupted switch','Восстановление после прерванного переключения'),bi('The previous route is being restored; the channel is not verified yet.','Возвращается прежний маршрут; канал ещё не подтверждён.'),'TRANSACTION-IN-PROGRESS');
    if(manual&&manual.busy)return out(manual.uncertain?'unknown':'switching',manual.uncertain?bi('Manual request is not confirmed','Ручной запрос не подтверждён'):manual.direction==='resume'?bi('Resuming Auto','Возобновление Auto'):bi('Switching channel','Переключение канала'),manual.uncertain?bi('Waiting for the result from the router. Stop remains available.','Ждём результат от роутера. Stop остаётся доступен.'):bi('Waiting for the router to confirm the manual request.','Ждём подтверждения ручного запроса роутером.'),manual.uncertain?'MANUAL-REQUEST-UNCONFIRMED':null,sessionRuns&&!manual.uncertain&&manual.direction!=='resume');
    if(model.transitioning)return out('switching',bi('Switching the route','Переключение маршрута'),scopeHint,null,sessionRuns);
    var route=channelPathSelection(status,now,ns.source,ns.target),active=(status.profiles||[]).filter(function(p){return p.id===route.selected;})[0],health=active&&profileHealth(active,now).state;
    if((model.on||sessionRuns)&&route.selected&&(health==='failed'||health==='inactive'))return out('problem',bi('The selected VPN channel has failed','Выбранный VPN-канал не работает'),bi('Auto is watching the route, but the selected channel has failed its connection check.','Auto следит за маршрутом, но выбранный канал не прошёл проверку соединения.'),active&&active.code);
    if((model.on||sessionRuns)&&['OBSERVING','COMMITTED','DEGRADED-ON-RESERVE','ROLLED-BACK'].indexOf(state)>=0){
      if(!route.selected)return out('unknown',bi('Route check','Проверка маршрута'),bi('The router is confirming its VPN rules again. Auto keeps working.','Роутер заново подтверждает действующие правила VPN. Auto продолжает работать.'),route.code||'KERNEL-POLICY-UNVERIFIED',true);
      if(!active||health!=='healthy')return out('unknown',bi('Waiting for a current channel check','Ждём актуальную проверку канала'),bi('The selected route is verified, but current channel health has not been confirmed.','Выбранный маршрут проверен, но актуальная доступность канала не подтверждена.'),null,true);
      // A recovered channel still needs controller confirmation.
      if(state==='DEGRADED-ON-RESERVE')return out('unknown',bi('Recovery is being confirmed','Восстановление подтверждается'),bi('The latest channel check passed after a controller failure. Waiting for Auto to confirm recovery.','Последняя проверка канала прошла после сбоя контроллера. Ждём подтверждения восстановления от Auto.'));
      if(route.selected===ns.target)return out('reserve',bi('Working on the reserve','Работаю на резерве'),scopeHint);
      return out('ok',bi('Two-channel Auto is on','Авторежим двух каналов включён'),scopeHint);
    }
    var failedCode=blockers.filter(function(code){return AUTO_TRANSIENT.indexOf(code)<0;})[0]||ns.busy_seconds&&ns.reason||blockers[0]||(intent.failure&&intent.failure.code&&intent.requested!=='on'?intent.failure.code:null);
    // Auto requested ON while the controller reports itself stopped (alpha12, owner rule 07.11.2026): this is not "Auto is off".
    // A short mismatch (the session republishing its state) waits like a transient; beyond AUTO_TRANSIENT_GRACE it is stuck.
    var onButStopped=model.off&&intent.requested==='on'&&!intent.failure&&(!failedCode||onlyTransient)&&['STARTING','STOPPING'].indexOf(intent.pair_phase)<0;
    // A transient wait keeps confirmed Auto enabled; beyond AUTO_TRANSIENT_GRACE it is marked stuck (owner rule 07.11.2026: the
    // main lamp turns grey "Auto is not working" with the code while the internet still works).
    var waitingNow=sessionRuns&&blockers.length&&blockers.every(function(code){return AUTO_TRANSIENT.indexOf(code)>=0;})||onButStopped;
    if(!waitingNow)UI_TRANSIENT_SINCE=null;
    if(waitingNow){if(UI_TRANSIENT_SINCE===null)UI_TRANSIENT_SINCE=now;var vendorWait=blockers.some(function(code){return code.indexOf('VENDOR-')===0;}),waitCode=failedCode||blockers[0]||null;
      var waited=out('unknown',vendorWait?bi('Auto is on, waiting for the router','Auto включён, ждёт прошивку'):bi('Updating data','Обновление данных'),
        waitCode?autoBlockerText(waitCode):bi('Auto is on, but the controller reported a stop; waiting for its next pass.','Auto включён, но контроллер сообщил об остановке; ждём его следующего прохода.'),waitCode,true);
      waited.stuck=now-UI_TRANSIENT_SINCE>AUTO_TRANSIENT_GRACE;waited.stale=vendorWait||waited.stuck;return waited;}
    // Owner Stop (alpha12, night 07-08.11.2026): a clean stop is "Auto is off" even while the router names what the next Start
    // would wait for (RESERVE-NOT-CONNECTED, SOURCE-NOT-VERIFIED...); that code stays in the line. Recovery codes returned above;
    // RELEASE-PENDING / STOPPED-ON-RESERVE / BLOCKED are other controller states and stay errors below.
    var ownerStopped=intent.requested==='off'&&intent.pair_phase==='STOPPED'&&state==='STOPPED'&&blockers.indexOf('GUARD-RELEASE-UNCONFIRMED')<0;
    if(model.off&&!intent.failure&&(!failedCode||onlyTransient||ownerStopped)){
      var nextStart=failedCode&&!onlyTransient?failedCode:null;
      // Option A (07.11.2026): Stop keeps the VPN; with no pair tunnel up the Kill Switch leaves the LAN without internet
      var s0=(inventory&&inventory.settings)||{},pp=(status.profiles||[]).filter(function(p){return (p.id===s0.plan_source||p.id===s0.plan_target)&&p.interface;}),up=pp.filter(function(p){return p.administrative_state!=='disabled'&&p.code!=='VPN-001';});
      if(pp.length?!up.length:ns.vpn_up===false)return out('problem',bi('No working VPN tunnel','Нет работающего VPN-туннеля'),bi('Kill Switch is on — devices have no internet. Press Start or turn a tunnel on in GL.','Kill Switch включён — устройства без интернета. Нажмите Start или включите туннель в GL.'),'TUNNEL-DISCONNECTED');
      var offHint=state==='STOPPED'&&up.length?bi('VPN keeps working through the ','VPN продолжает работать через ')+(up[0].id===s0.plan_source?bi('primary','основной канал'):bi('reserve','резерв')):scopeHint;
      if(nextStart)offHint=(offHint?offHint+' · ':'')+bi('Before the next Start: ','Перед следующим запуском: ')+autoBlockerText(nextStart);
      return out('off',bi('Auto is off','Auto выключен'),offHint,nextStart);
    }
    if(!failedCode&&['BLOCKED','RELEASE-PENDING','STOPPED-ON-RESERVE','TRIAL-REQUIRED','DEGRADED-ON-RESERVE'].indexOf(state)<0)return out('unknown',autoStateText({key:'unknown',enabled:confirmedOn}),scopeHint);
    return out('problem',bi('Auto needs attention','Auto требует внимания'),failedCode?autoBlockerText(failedCode):scopeHint,failedCode);
  }
  if(ns.proof_scope==='router-hosted-ipv4')return out('problem',bi('Checked by the router itself','Проверку делает сам роутер'),bi('This trial checks IPv4 forwarding with a client inside the router. It does not certify traffic from a separate LAN computer.','Этот тест проверяет пересылку IPv4 клиентом внутри роутера. Трафик отдельного компьютера LAN им не подтверждён.'));
  if(model.awaiting)return out('switching',intent.requested==='off'?bi('Stopping Auto','Auto останавливается'):bi('Starting Auto','Auto запускается'),bi('Waiting for the router to confirm. The lamp changes when it does.','Ожидается подтверждение роутера. Лампа изменится, когда оно придёт.'));
  if(state==='RESTORING')return out('switching',bi('Returning to the previous route','Возврат на прежний маршрут'),bi('The router is putting the original route back and checking it.','Роутер возвращает исходный маршрут и проверяет его.'));
  if(model.transitioning)return out('switching',bi('Switching the route','Переключение маршрута'),bi('The router is changing the route and waits for a LAN computer to confirm it. This takes up to 2 minutes.','Роутер меняет маршрут и ждёт подтверждения от компьютера в LAN. Это занимает до 2 минут.'));
  if(state==='OBSERVING'&&ns.certified===true)return out('ok',bi('Auto is on','Auto включён'),bi('Watching the primary. If it fails, the router switches to the reserve after a LAN computer confirms the new route.','Следит за основным. При его отказе роутер переключится на резерв после подтверждения нового маршрута компьютером в LAN.'));
  if(state==='COMMITTED')return out('reserve',bi('Working on the reserve','Работаю на резерве'),bi('The reserve route is selected. Primary health is shown separately; return depends on policy, fresh evidence and operator hold.','Выбран резервный маршрут. Исправность основного показана отдельно; возврат зависит от политики, свежих данных и ручного удержания.'));
  if(state==='DEGRADED-ON-RESERVE')return out('problem',bi('The reserve is failing too','Резерв тоже не работает'),bi('The selected reserve has problems. Check both VPNs; any return must satisfy the current mode, saved policy and fresh primary readiness.','На выбранном резерве есть проблемы. Проверьте оба VPN; возврат должен соответствовать текущему режиму, политике и свежей готовности основного.'));
  if(state==='STOPPED-ON-RESERVE')return out('problem',bi('Stopped, but still on the reserve','Остановлен, но роутер всё ещё на резерве'),bi('The original route is not restored. Press Switch here on the Primary card when the primary works.','Исходный маршрут не восстановлен. Нажмите «Переключить сюда» на карточке «Основной», когда основной заработает.'));
  if(state==='RELEASE-PENDING'||blockers.indexOf('GUARD-RELEASE-UNCONFIRMED')>=0)return out('problem',bi('Internet may be blocked: the return has not finished','Интернет может быть заблокирован: возврат не закончился'),bi('Recovery is still pending. See Help → “I have no internet” (emergency return); turning Auto off has not completed.','Восстановление ещё не завершено. См. «Помощь» → «У меня пропал интернет» (аварийный возврат); выключение Auto не завершено.'),'GUARD-RELEASE-UNCONFIRMED');
  if(state==='BLOCKED'&&intent.requested==='on'&&blockers.length===1&&blockers[0]==='VENDOR-WORKER-BUSY')return out('switching',bi('The router is busy; Auto will continue by itself','Роутер занят, Auto продолжит сам'),bi('A stock network worker or lock is busy. Auto continues after it clears.','Штатный сетевой обработчик или блокировка заняты. Auto продолжит работу после их завершения.'));
  if(state==='BLOCKED'&&intent.requested==='on')return out('problem',bi('Auto is blocked','Auto заблокирован'),blockers.length?autoBlockerText(blockers[0]):bi('The router reports a condition that blocks Auto. See the list below.','Роутер сообщает условие, блокирующее Auto. См. список ниже.'),blockers[0]);
  if(state==='TRIAL-REQUIRED')return out('problem',bi('A LAN trial is required','Нужен LAN-тест'),autoBlockerText('LAN-TRIAL-REQUIRED'),'LAN-TRIAL-REQUIRED');
  if(state==='EXPIRED')return out('off',bi('Auto is off: the test window ended','Auto выключен: окно теста закончилось'),autoBlockerText('BOUNDED-DEADLINE-REQUIRED'));
  if(state==='STOPPED'&&ns.original_restored===true&&ns.vpn_up!==false)return out('off',bi('Auto is off','Auto выключен'),bi('Control is back with the router; the original route is verified.','Управление вернулось роутеру; исходный маршрут проверен.'));
  return out('off',bi('Auto is off','Auto выключен'),bi('Monitoring continues; nothing is switched while Auto is off.','Мониторинг продолжается; пока Auto выключен, ничего не переключается.'));
}
function autoWorking(light){return autoPresentation(light).working;}
function autoSignal(light){return autoPresentation(light).lamp;}
function autoRuns(light){return autoEnabled(light)&&autoSignal(light)!=='red';}
function techCodeNodes(text){
  return String(text).split(' · ').reduce(function(nodes,part,index){
    if(index)nodes.push(' · ');
    var known=typeof findErrorCodes==='function'&&findErrorCodes(part).length===1&&findErrorCodes(part)[0].code===part;
    nodes.push(known&&typeof errorCodeLink==='function'?errorCodeLink(part):part);return nodes;},[]);
}
function renderAutoLight(light,technicalCode,countdown){
  var working=autoWorking(light),signal=autoSignal(light);
  var lamps=['red','yellow','green'].map(function(color){return E('span',{'class':'hv-lamp hv-lamp-'+color+(signal===color?' hv-lamp-lit':''),'aria-hidden':'true'});});
  var housing=E('div',{'class':'hv-light hv-light-two hv-light-three hv-light-'+(signal==='off'?'dark':working?'on':'off'),'data-signal':signal,'role':'img','aria-label':autoStateText(light)},lamps);
  var legend=E('ul',{'class':'hv-light-legend','aria-label':bi('What the lamps mean','Что означают лампы')},[
    E('li',{'class':signal==='yellow'?'hv-legend-current':''},[E('span',{'class':'hv-dot hv-dot-yellow','aria-hidden':'true'}),bi('Yellow: the router is checking the channels or switching. Auto keeps working; nothing is wrong yet.','Жёлтый: роутер проверяет каналы или переключает маршрут. Auto продолжает работать; сбоя нет.')]),
    E('li',{'class':signal==='green'?'hv-legend-current':''},[E('span',{'class':'hv-dot hv-dot-green','aria-hidden':'true'}),bi('Green: automatic switching works. It watches the primary and moves traffic to the reserve if the primary fails.','Зелёный: автопереключение работает. Оно следит за основным и при его отказе переводит трафик на резерв.')]),
    E('li',{'class':signal==='red'?'hv-legend-current':''},[E('span',{'class':'hv-dot hv-dot-red','aria-hidden':'true'}),light.hold?manualHoldText():bi('Red: a real failure: the selected channel failed its check, the controller raised an alarm, or the router has not answered for 90 s. All lamps dark: you turned Auto off.','Красный: настоящий сбой: выбранный канал не прошёл проверку, служба сообщила об аварии или роутер не отвечает 90 с. Все лампы погашены: вы выключили Auto.')]),
    E('li',{},[E('span',{'class':'hv-dot hv-dot-green','aria-hidden':'true'}),' / ',E('span',{'class':'hv-dot hv-dot-red','aria-hidden':'true'}),bi(' Primary and Reserve: green works in Auto, yellow is alive; the button shows whether switching is available, grey is waiting for the router answer, red is an error.',' Основной и Резерв: зелёный — работает в автомате, жёлтый — живой, доступность переключения показана на кнопке, серый — ждём ответа роутера, красный — ошибка.')])]);
  return E('div',{'class':'hv-light-block'},[countdown?E('div',{'class':'hv-light-column'},[housing,countdown]):housing,E('div',{'class':'hv-light-text'},[E('strong',{'class':'hv-auto-label hv-light-title'},light.title),E('p',autoHintLive(light.hint),light.hint),light.tunnels?E('div',{'class':'hv-ts'},light.tunnels.map(function(t,i){return E('span',{'class':'hv-tn'+(t.carrier?' hv-tc':'')},[E('span',{'class':'hv-dot hv-dot-'+t.color}),i?bi('Reserve','Резерв'):bi('Primary','Основной')]);})):null,E('small',{'class':'hv-auto-tech'},[bi('Technical state: ','Техническое состояние: ')].concat(techCodeNodes(technicalCode)).concat([light.code&&typeof errorCodeLink==='function'?' · ':null,light.code&&typeof errorCodeLink==='function'?errorCodeLink(light.code):null]).filter(Boolean)),E('details',{'class':'hv-light-help'},[E('summary',{},bi('What do the colours mean?','Что означают цвета?')),legend])])]);
}

// Reply of the Auto button: the code of the answer is shown as a link to its row in the error table, with its short meaning.
function autoCodeNotice(code,extra){
  var row=(typeof ERROR_ROWS!=='undefined'?ERROR_ROWS:[]).filter(function(r){return r[0]===code;})[0];
  return E('div',{},[E('p',{},[errorCodeLink(code),row?' · '+bi(row[2],row[3]):' · '+autoBlockerText(code),extra?' · '+extra:'']),renderAutoRemedy(code)].filter(Boolean));
}
var AUTO_FAILURE_SHOWN=null;
/* A rebuilt live region is read again by screen readers; only a changed hint is marked live. */
var AUTO_HINT_LAST=null;
function autoHintLive(text){var changed=text!==AUTO_HINT_LAST;AUTO_HINT_LAST=text;return changed?{'role':'status','aria-live':'polite'}:{'aria-live':'off'};}
function autoShowError(title,node){
  if(typeof ui!=='undefined'&&ui&&typeof ui.showModal==='function')ui.showModal(title,[node,E('div',{'class':'right'},E('button',{'type':'button','class':'cbi-button','click':function(){ui.hideModal();}},bi('Close','Закрыть')))]);
  else if(typeof ui!=='undefined'&&ui&&typeof ui.addNotification==='function')ui.addNotification(null,node);
}
var autoRequestBusy=false,autoStopBusy=false,autoStartPending=false;
var autoCommandPending=null,autoCommandUnconfirmed=null,autoCommandSequence=0,autoObservedOperation=null,autoControlRefresh=function(){};
/* Countdown on the Auto button: the expected time is the median of the last measured starts/stops in this browser. */
var AUTO_COUNTDOWN=null,AUTO_COUNTDOWN_TIMER=null,AUTO_COUNTDOWN_NODES=null,AUTO_DURATION_KEY='hv-auto-durations';
function autoClockTick(){return typeof performance!=='undefined'&&typeof performance.now==='function'?performance.now():Date.now();}
function autoElapsedMs(value){return Math.max(0,Number.isFinite(value.tick)?autoClockTick()-value.tick:Date.now()-value.t0);}
function autoDurations(){try{var v=JSON.parse(window.localStorage.getItem(AUTO_DURATION_KEY)||'{}');return v&&typeof v==='object'?v:{};}catch(error){return {};}}
function autoDurationEstimate(kind){
  var rows=(autoDurations()[kind]||[]).filter(function(n){return Number.isFinite(n)&&n>0&&n<600;}).sort(function(a,b){return a-b;});
  if(!rows.length)return kind==='stop'?10:30;
  var mid=Math.floor(rows.length/2),median=rows.length%2?rows[mid]:(rows[mid-1]+rows[mid])/2;
  return Math.max(3,Math.ceil(median));
}
function autoDurationRecord(kind,seconds){
  if(!(Number.isFinite(seconds)&&seconds>0&&seconds<600))return;
  var all=autoDurations();all[kind]=(Array.isArray(all[kind])?all[kind]:[]).concat([Math.round(seconds*10)/10]).slice(-5);
  try{window.localStorage.setItem(AUTO_DURATION_KEY,JSON.stringify(all));}catch(error){}
}
// The ring shows measured elapsed time only; an estimate is never presented as the router's deadline.
var AUTO_CONFIRM_SECONDS=120;
function autoCountdownText(){
  if(!AUTO_COUNTDOWN)return '';
  var seconds=Math.floor(autoElapsedMs(AUTO_COUNTDOWN)/1000);return Math.floor(seconds/60)+':'+('0'+seconds%60).slice(-2);
}
function autoCountdownTick(){
  var n=AUTO_COUNTDOWN_NODES;if(!n)return;
  function hide(on){if(on){if(n.root.setAttribute)n.root.setAttribute('hidden','');}else if(n.root.removeAttribute)n.root.removeAttribute('hidden');}
  if(!AUTO_COUNTDOWN){hide(true);return;}
  var left=AUTO_CONFIRM_SECONDS-autoElapsedMs(AUTO_COUNTDOWN)/1000,part=Math.max(0,Math.min(1,left/AUTO_CONFIRM_SECONDS));
  hide(false);n.text.textContent=autoCountdownText();
  if(n.root.style&&n.root.style.setProperty)n.root.style.setProperty('--hv-countdown',String(part));
  if(n.root.classList&&n.root.classList.toggle)n.root.classList.toggle('hv-auto-countdown-over',left<=0);
}
function autoCountdownBegin(kind){
  if(AUTO_COUNTDOWN&&AUTO_COUNTDOWN.kind===kind)return;
  AUTO_COUNTDOWN={kind:kind,t0:Date.now(),tick:autoClockTick(),estimate:autoDurationEstimate(kind)};
  autoCountdownTick();
}
function autoCountdownEnd(success){
  if(!AUTO_COUNTDOWN)return;
  if(success)autoDurationRecord(AUTO_COUNTDOWN.kind,autoElapsedMs(AUTO_COUNTDOWN)/1000);
  AUTO_COUNTDOWN=null;if(AUTO_COUNTDOWN_TIMER&&typeof clearInterval==='function'){clearInterval(AUTO_COUNTDOWN_TIMER);AUTO_COUNTDOWN_TIMER=null;}
  autoCountdownTick();
}
function autoCommandOperation(status,now){
  var model=autoControlModel(status,now),intent=status.auto_control||{},phase=intent.pair_phase;
  // A start waiting on blockers the controller clears by itself (AUTO_TRANSIENT) is still starting, not a failed start.
  var startBlockers=Array.isArray((status.native_failover||{}).blockers)?status.native_failover.blockers:[];
  var failedStart=model.fresh&&(status.native_failover||{}).state==='BLOCKED'&&!model.awaiting&&!model.on&&!model.transitioning&&!(startBlockers.length&&startBlockers.every(function(code){return AUTO_TRANSIENT.indexOf(code)>=0;}));
  if(autoCommandPending&&autoCommandPending.acknowledged&&model.fresh&&intent.requested_at>autoCommandPending.baseline){
    var terminal=['FAILED','STOPPED','HELD'].indexOf(phase)>=0||!autoCommandPending.stop&&failedStart;
    var done=autoCommandPending.stop?terminal:terminal||phase==='RUNNING'&&model.on&&!model.awaiting&&!model.transitioning;
    var legacyDone=!phase&&!model.awaiting&&!model.transitioning&&
      (autoCommandPending.stop?model.off:model.on||model.off||model.color==='error');
    if(done||legacyDone){autoCommandPending=null;autoCommandUnconfirmed=null;}
  }
  if(autoCommandPending&&Number.isFinite(autoCommandPending.t0)&&autoElapsedMs(autoCommandPending)>Math.max(120000,2000*autoDurationEstimate(autoCommandPending.stop?'stop':'start'))){
    autoCommandUnconfirmed=autoCommandPending;autoCommandUnconfirmed.observed=model.fresh&&autoCommandPending.acknowledged&&intent.requested_at>autoCommandPending.baseline;autoCommandUnconfirmed.baseline=Math.max(autoCommandUnconfirmed.baseline||0,intent.requested_at||0);autoCommandPending=null;autoStopBusy=false;autoRequestBusy=false;autoStartPending=false;
  }
  if(autoCommandUnconfirmed&&model.fresh&&(intent.requested_at>autoCommandUnconfirmed.baseline||autoCommandUnconfirmed.observed&&intent.requested_at===autoCommandUnconfirmed.baseline&&!model.awaiting&&!model.transitioning&&['FAILED','STOPPED','HELD','RUNNING'].indexOf(phase)>=0))autoCommandUnconfirmed=null;
  if(autoCommandPending)return autoCommandPending.stop?'stopping':'starting';
  if(autoCommandUnconfirmed)return 'unconfirmed';
  var observed=phase==='STARTING'&&!failedStart?'starting':phase==='STOPPING'?'stopping':null;
  if(observed){
    var observedKey=observed+':'+intent.requested_at;
    if(!autoObservedOperation||autoObservedOperation.key!==observedKey)autoObservedOperation={key:observedKey,t0:Date.now(),tick:autoClockTick()};
    if(autoElapsedMs(autoObservedOperation)>120000)return 'unconfirmed';
  }else autoObservedOperation=null;
  if(phase==='STARTING')return failedStart?null:'starting';
  if(phase==='STOPPING')return 'stopping';
  if(phase==='UNKNOWN')return 'unknown';
  if(model.awaiting)return intent.requested==='off'?'stopping':'starting';
  if(model.transitioning)return intent.requested==='off'?'stopping':['RUNNING','HELD'].indexOf(phase)>=0?null:'starting';
  return null;
}
function renderAutoPowerControl(status,inventory){
  var ns=status.native_failover||{},intent=status.auto_control||{},model=autoControlModel(status,(typeof statusNow==='function'?statusNow(status):Date.now()/1000));
  var light=autoLightModel(status,inventory,(typeof statusNow==='function'?statusNow(status):Date.now()/1000)),controlRevision=intent.control_revision;
  var monitorReady=typeof monitorLightModel!=='function'||monitorLightModel(status,inventory,(typeof statusNow==='function'?statusNow(status):Date.now()/1000),false).key==='ok';
  var actionLabel=E('span',{'class':'hv-auto-action'},'');
  var countdownText=E('span',{'class':'hv-auto-countdown-text'},''),countdown=E('span',{'class':'hv-auto-countdown','aria-hidden':'true','hidden':''},[E('span',{'class':'hv-auto-countdown-ring'}),countdownText]);
  var countdownNodes={root:countdown,text:countdownText};
  function currentControl(){
    var now=typeof statusNow==='function'?statusNow(status):Date.now()/1000;
    model=autoControlModel(status,now);
    monitorReady=typeof monitorLightModel!=='function'||monitorLightModel(status,inventory,now,false).key==='ok';
  }
  function syncButton(){
    currentControl();
    var operation=autoCommandOperation(status,(typeof statusNow==='function'?statusNow(status):Date.now()/1000)),stop=model.stop||autoStartPending||operation==='starting'||operation==='unconfirmed'||!model.fresh;
    button.disabled=!!(autoStopBusy||operation==='stopping'||!stop&&(operation||autoRequestBusy||inventory.error||!model.fresh||!monitorReady));
    if(button.classList&&button.classList.toggle){button.classList.toggle('hv-auto-stop-requested',operation==='stopping');
      // The switch retains the last confirmed session while its health or Stop is being checked.
      var litOn=autoEnabled(autoLightModel(status,inventory,(typeof statusNow==='function'?statusNow(status):Date.now()/1000)));
      button.classList.toggle('hv-auto-lit-on',litOn);button.classList.toggle('hv-auto-lit-off',!litOn);}
    AUTO_COUNTDOWN_NODES=countdownNodes;
    if(operation==='starting'||operation==='stopping')autoCountdownBegin(operation==='starting'?'start':'stop');
    else if(AUTO_COUNTDOWN){var nowOn=autoWorking(autoLightModel(status,inventory,(typeof statusNow==='function'?statusNow(status):Date.now()/1000)));autoCountdownEnd(AUTO_COUNTDOWN.kind==='start'?nowOn&&model.fresh&&!model.awaiting:model.fresh&&model.off&&!model.awaiting&&!intent.failure&&(intent.pair_phase==='STOPPED'||!intent.pair_phase&&ns.original_restored===true));}
    button.setAttribute('data-auto-operation',operation||'idle');
    button.setAttribute('aria-pressed',String(autoEnabled(autoLightModel(status,inventory,(typeof statusNow==='function'?statusNow(status):Date.now()/1000)))));
    var label=operation==='starting'?bi('Turning Auto on…','Включение Auto…'):operation==='stopping'?bi('Turning Auto off…','Выключение Auto…'):operation==='unconfirmed'?bi('Command not confirmed · press to stop','Команда не подтверждена · нажмите для остановки'):operation==='unknown'?bi('Awaiting controller state…','Ожидание состояния контроллера…'):stop?bi('Stop auto mode','Выключить авторежим'):bi('Start auto mode','Включить авторежим');
    button.setAttribute('aria-label',label);button.setAttribute('aria-busy',operation?'true':'false');
    var recovery=!operation&&(!stop||model.held)&&typeof uiRecoveryModel==='function'?uiRecoveryModel(status,typeof statusNow==='function'?statusNow(status):Date.now()/1000):null;
    actionLabel.textContent=operation?label+' ':recovery&&model.held?bi('Auto is off but the recovery is unfinished · press Stop: the program returns the original route and finishes it · ','Auto выключен, но восстановление не завершено · нажмите Stop: программа вернёт исходный маршрут и завершит восстановление · ')+recovery.code:recovery&&!stop?bi('Start is refused until recovery completes · ','Start отклоняется до завершения восстановления · ')+recovery.code:stop?(model.held?bi('Auto is off but a recovery is unfinished · press Stop: the program returns the original route and finishes the recovery','Auto выключен, но восстановление не завершено · нажмите Stop: программа вернёт исходный маршрут и завершит восстановление'):bi('Press to turn Auto off','Нажмите, чтобы выключить Auto')):bi('Press to turn Auto on','Нажмите, чтобы включить Auto');
    // Manual and automatic switches use the same live stage/timer as Start and Stop.
    var timed=operation==='starting'||operation==='stopping';  // switch timers live in the manual card, never under the button
    if(timed&&typeof uiTimerNode==='function'&&actionLabel.appendChild){if(!operation)actionLabel.textContent+=' · ';actionLabel.appendChild(uiTimerNode(status,typeof statusNow==='function'?statusNow(status):Date.now()/1000));}
  }
  var button=E('button',{'type':'button','class':'hv-auto-power hv-auto-neutral'+(autoEnabled(light)?' hv-auto-lit-on':' hv-auto-lit-off')+(model.stop?' hv-auto-armed':''),'aria-label':model.stop?bi('Stop auto mode','Выключить авторежим'):bi('Start auto mode','Включить авторежим'),'aria-pressed':String(autoEnabled(light)),'disabled':(model.stop?autoStopBusy:autoRequestBusy||autoStopBusy||(inventory.error||!model.fresh))?'':null,'click':function(){
    currentControl();
    var operation=autoCommandOperation(status,(typeof statusNow==='function'?statusNow(status):Date.now()/1000)),stop=model.stop||autoStartPending||operation==='starting'||operation==='unconfirmed'||!model.fresh;if(autoStopBusy||operation==='stopping'||!stop&&(operation||autoRequestBusy||!monitorReady))return;
    if(!stop&&(typeof controlRevision!=='string'||!/^[0-9a-f]{32}$/.test(controlRevision))){ui.addNotification(null,autoCodeNotice('CONTROL-REVISION-STALE'));window.location.reload();return;}
    var command={sequence:++autoCommandSequence,stop:stop,baseline:intent.requested_at||0,acknowledged:false,t0:Date.now(),tick:autoClockTick()};autoCommandPending=command;autoCommandUnconfirmed=null;autoObservedOperation=null;autoCountdownBegin(stop?'stop':'start');
    if(stop){autoStopBusy=true;autoRequestBusy=false;autoStartPending=false;}else{autoRequestBusy=true;autoStartPending=true;}autoControlRefresh();if(typeof uiOperationRefresh==='function')uiOperationRefresh(false);
    var call=rpc.declare({object:'homensai-vpn',method:stop?'native_stop':'native_start',params:stop?['request_source']:['control_revision','request_source'],expect:{}});
    return (stop?call('manual'):call(controlRevision,'manual')).then(function(result){
      if(autoCommandSequence!==command.sequence)return;if(autoCommandPending===command){if(autoRequestAcknowledged(result,stop))command.acknowledged=true;else autoCommandPending=null;}
      if(!stop&&result&&result.accepted===false&&(result.code==='CONTROL-REVISION-STALE'||Array.isArray(result.blockers)&&result.blockers.indexOf('CONTROL-REVISION-STALE')>=0)){ui.addNotification(null,autoCodeNotice('CONTROL-REVISION-STALE'));window.location.reload();return;}
      if(result&&typeof result.code==='string'&&/^[A-Z][A-Z0-9-]{2,95}$/.test(result.code)&&(result.accepted===false||result.queued===false))ui.addNotification(null,autoCodeNotice(result.code,result.settings_unverified?bi('router settings could not be read','настройки роутера не прочитаны'):''));
      else if(result&&result.accepted===false){autoShowError(bi('Auto did not start','Auto не запустился'),E('div',{},[autoCodeNotice('AUTO-START-REFUSED'),E('ul',{},(result.blockers||[]).map(function(code){return E('li',{},[code+' · '+autoBlockerText(code),renderAutoRemedy(code)].filter(Boolean));}))]));}
      else if(!autoRequestAcknowledged(result,stop))ui.addNotification(null,autoCodeNotice('AUTO-CONTROL-UNVERIFIED'));
    }).catch(function(){if(autoCommandSequence!==command.sequence)return;if(autoCommandPending===command){if(stop){autoCommandPending=null;autoCommandUnconfirmed=command;}else command.acknowledged=true;}ui.addNotification(null,autoCodeNotice('AUTO-CONTROL-FAILED'));}).finally(function(){if(autoCommandSequence!==command.sequence)return;if(stop)autoStopBusy=false;else{autoRequestBusy=false;autoStartPending=false;}autoControlRefresh();if(typeof uiOperationRefresh==='function')uiOperationRefresh();});
  }},[E('span',{'class':'hv-power-symbol','aria-hidden':'true'}),countdown]);
  autoControlRefresh=syncButton;syncButton();
  return {button:button,actionLabel:actionLabel,model:model,light:light};
}
function renderAutoControl(status,inventory,refresh){
  var power=renderAutoPowerControl(status,inventory),button=power.button,actionLabel=power.actionLabel,model=power.model,light=power.light;
  var ns=status.native_failover||{},intent=status.auto_control||{};
  var rows=status.profiles||[],settings=inventory.settings||{};
  function profile(id){return rows.filter(function(p){return p.id===id;})[0];}
  var source=typeof vendorDisplayMember==='function'?vendorDisplayMember(status,inventory,'source',(typeof statusNow==='function'?statusNow(status):Date.now()/1000),ns.source):profile(ns.source||settings.plan_source),target=typeof vendorDisplayMember==='function'?vendorDisplayMember(status,inventory,'target',(typeof statusNow==='function'?statusNow(status):Date.now()/1000),ns.target):profile(ns.target||settings.plan_target);
  var path=typeof heldConfirmedPath==='function'?heldConfirmedPath(status,source,target,(typeof statusNow==='function'?statusNow(status):Date.now()/1000)):autoPathModel(status,source,target,(typeof statusNow==='function'?statusNow(status):Date.now()/1000));
  var pathLabels={neutral:bi('No recent check','Нет свежей проверки'),healthy:bi('Active traffic path','Активный путь трафика'),ready:bi('Ready for automatic mode','Готов к работе в автомате'),inactive:bi('Tunnel not connected','Туннель не подключён'),failed:bi('Connectivity failed','Ошибка доступности'),checking:bi('Checking…','Идёт проверка…')};
  // Channel selection is separate from probe health: an idle healthy reserve is not a failure.
  function nodeTone(p,key){
    if(typeof manualChannelTone==='function')return manualChannelTone(p,key,path,(typeof statusNow==='function'?statusNow(status):Date.now()/1000),autoWorking(light),status);
    return {color:'grey',text:bi('No recent check','Нет свежей проверки'),carrier:false};
  }
  function box(p,label,key){var state=path[key],tone=nodeTone(p,key);var attributes={'class':'hv-auto-node hv-node-two hv-node-'+tone.color+(tone.carrier?' hv-node-carrier':''),'data-path-node':key,'data-path-state':state,'data-node-tone':tone.color};
    // The address the internet sees is not printed on screen; it is available as a tooltip only.
    if(p&&p.exit_ip&&profileHealth(p,(typeof statusNow==='function'?statusNow(status):Date.now()/1000)).state==='healthy')attributes.title=bi('Exit IP: ','Внешний IP: ')+p.exit_ip;
    return E('div',attributes,[E('small',{},label),E('strong',{'class':'hv-node-protocol'},p?protocolLabel(p):'—'),E('b',{},p?countryLabel(p):bi('Choose in Settings','Выберите в настройках')),p?E('span',{'title':bi('Group: a label you can set in Settings → All application settings → 3 · Existing VPNs. It does not change how the VPN works.','Группа: метка, которую можно задать в «Настройки → Все настройки приложения → 3 · Существующие VPN». Она не влияет на работу VPN.')},(customName(p)?customName(p)+' · ':'')+bi('Group: ','Группа: ')+(p.channel||'default')):null,E('span',{'class':'hv-path-label','title':pathLabels[state]},[E('span',{'class':'hv-node-dot','aria-hidden':'true'}),tone.text])].filter(Boolean));}
  var diagram=E('div',{'class':'hv-auto-diagram hv-path-diagram'+(path.moving?' hv-path-moving':'')+(path.direction==='back'?' hv-path-back':''),'aria-label':bi('Configured failover path','Настроенная схема переключения')},[box(source,bi('Primary','Основной'),'source'),E('span',{'class':'hv-auto-arrow '+(path.direction!=='none'?'hv-arrow-on':''),'aria-label':path.moving?bi('Switching in progress','Выполняется переключение'):path.direction!=='none'?bi('Reserve selected','Выбран резерв'):bi('Automatic transition inactive','Автопереход неактивен')},path.direction==='back'?'←':path.direction==='forward'?'→':'⋯'),box(target,bi('Reserve','Резерв'),'target')]);
  var pairMode=settings.pair_auto_mode==='router-probed-ipv4';
  var until=pairMode?0:autoWindowDeadline(intent,settings);
  var readiness=autoReadiness(status,inventory,(typeof statusNow==='function'?statusNow(status):Date.now()/1000));
  var checklist=null;
  if(pairMode){
    checklist=null&&E('details',{'class':'hv-auto-readiness','data-auto-explanation':'mode'},[E('summary',{},bi('How two-channel Auto works','Как работает Auto двух каналов')),E('p',{'class':'hv-step-note'},bi('Auto starts the saved primary and reserve, checks IPv4 DNS/HTTPS, switches after repeated failures and returns after stable recovery according to your settings. Stop remains available during startup. Auto needs an explicit Start after restart.','Auto запускает сохранённые основной и резервный VPN, проверяет IPv4 DNS/HTTPS, переключается после повторных отказов и возвращается после устойчивого восстановления по вашим настройкам. Stop доступен при запуске. После перезапуска нужен явный Start.'))]);
  }else if(!model.on&&!model.transitioning&&!model.stop){
    checklist=E('div',{'class':'hv-auto-readiness'},[E('p',{'class':'hv-step-note'},bi('Step 2 · Turn on Auto. Do it after step 1 (“Check the VPNs now”, at the top of this page) shows that your VPNs work and the list below is complete.','Шаг 2 · Включите Auto. Делайте это после шага 1 («Проверить VPN сейчас», вверху страницы), когда проверка показала, что ваши VPN работают, и список ниже выполнен.')),E('h3',{},readiness.ready?bi('Ready to start','Готово к запуску'):bi('Before you can start Auto','Что нужно перед запуском Auto')),E('ol',{'class':'hv-req-list'},readiness.steps.map(function(step){
      var isNext=readiness.next&&readiness.next.key===step.key;
      var extra=step.key==='router'&&!step.done&&step.codes&&step.codes.length?E('ul',{'class':'hv-req-codes'},step.codes.map(function(code){return E('li',{},[safeCode(code)?errorCodeLink(code):E('code',{},code),' · '+autoBlockerText(code),renderAutoRemedy(code)].filter(Boolean));})):null;
      return E('li',{'class':'hv-req hv-req-'+(step.done?'done':isNext?'next':'todo')},[E('span',{'class':'hv-req-mark','aria-hidden':'true'},step.done?'✓':isNext?'→':'·'),E('div',{},[E('strong',{},step.title),step.done?null:E('p',{},step.hint),extra].filter(Boolean)),E('span',{'class':'hv-visually-hidden'},step.done?bi('done','выполнено'):bi('not done','не выполнено'))]);
    })),E('p',{'class':'hv-req-actions'},[E('a',{'class':'cbi-button','href':'#settings'},bi('Open Settings','Открыть настройки')),' ',E('a',{'class':'cbi-button','href':L.resource('view/homensai-vpn/client-test.ps1'),'download':'homensai-vpn-client-test.ps1'},bi('Download LAN helper','Скачать LAN-помощник')),' ',E('a',{'class':'cbi-button','href':L.resource('view/homensai-vpn/start-lan-helper.ps1'),'download':'start-lan-helper.ps1'},bi('Download launcher','Скачать запуск'))])]);
  }
  var holdReturn=null;
  // Return to the primary belongs to this card: it is offered whenever traffic is on the reserve (also while Auto is on).
  if(!pairMode&&model.fresh&&['STOPPED-ON-RESERVE','DEGRADED-ON-RESERVE','COMMITTED'].indexOf(ns.state)>=0){
    var answer=intent.return_result,answerText=answer&&Number.isFinite(answer.time)&&(typeof statusNow==='function'?statusNow(status):Date.now()/1000)-answer.time<600?(answer.ok?autoBlockerText('OPERATOR-RETURN'):autoBlockerText(answer.code)):'';
    var returnButton=guardResume(E('button',{'type':'button','class':'cbi-button cbi-button-action','disabled':autoRequestBusy||autoStopBusy?'':null,'click':function(){
      if(autoRequestBusy||autoStopBusy)return;return guardedAction(returnButton,function(){autoRequestBusy=true;
      return rpc.declare({object:'homensai-vpn',method:'native_return',expect:{}})().then(function(result){
        if(result&&result.accepted===false)ui.addNotification(null,E('p',{},(result.code||'RETURN-REFUSED')+' · '+autoBlockerText(result.code)));
        else if(!autoRequestAcknowledged(result,false))ui.addNotification(null,autoCodeNotice('AUTO-CONTROL-UNVERIFIED'));
        else ui.addNotification(null,E('p',{},bi('Return requested. The router checks the primary first and reports the result here.','Возврат запрошен. Роутер сначала проверит основной и покажет результат здесь.')));
      }).catch(function(){ui.addNotification(null,autoCodeNotice('AUTO-CONTROL-FAILED'));}).finally(function(){autoRequestBusy=false;});},{key:'auto-return'});
    }},bi('Return to primary','Вернуться на основной')),'auto-return');
    holdReturn=E('details',{'class':'hv-auto-hold'},[E('summary',{},bi('Legacy-mode recovery','Восстановление прежнего режима')),returnButton,autoNoInternetLink(),answerText?E('p',{'role':'status'},answerText):null].filter(Boolean));
  }
  var technicalCode=ns.state?ns.state+(ns.reason?' · '+ns.reason:'')+(model.fresh?'':' · STATUS-STALE'):'UNKNOWN';
  var liveChart=typeof renderAutoLive==='function'?renderAutoLive(status,inventory):null;
  var dayChart=typeof renderAutoDay==='function'?renderAutoDay(status):null;
  var statistics=(liveChart||dayChart)?E('details',{'class':'hv-chart-card hv-auto-details hv-auto-statistics','data-auto-disclosure':'live-statistics','data-stats-reset':'auto'},[E('summary',{},bi('Real-time channel switching','Переключение каналов в реальном времени')),liveChart,dayChart].filter(Boolean)):null;
  if(statistics&&typeof rememberDisclosure==='function')rememberDisclosure(statistics,'auto-live-statistics');
  var header=E('div',{'class':'hv-auto-header','id':'hv-auto-vpn'},[E('h2',{},bi('Automatic VPN failover','Автоматическое переключение VPN'))]);
  var failureInfo=intent.failure&&intent.failure.code&&!model.on?intent.failure.code:null;
  // A failed Start is shown once per failure in its own window, so the card layout never changes.
  if(failureInfo&&typeof ui!=='undefined'&&ui&&typeof ui.showModal==='function'){
    var failureKey=failureInfo+'@'+(intent.failure.time||0),shownKey=null;
    try{shownKey=window.sessionStorage.getItem('homensai-vpn-auto-failure');}catch(e){shownKey=AUTO_FAILURE_SHOWN;}
    if(shownKey!==failureKey&&AUTO_FAILURE_SHOWN!==failureKey){
      AUTO_FAILURE_SHOWN=failureKey;try{window.sessionStorage.setItem('homensai-vpn-auto-failure',failureKey);}catch(e){}
      ui.showModal(typeof UI_RECOVERY_CODES!=='undefined'&&UI_RECOVERY_CODES.indexOf(failureInfo)>=0?bi('Recovery needed','Нужно восстановление'):bi('Auto did not start','Auto не запустился'),[E('p',{},bi('Reason:','Причина:')),autoCodeNotice(failureInfo),E('div',{'class':'right'},E('button',{'type':'button','class':'cbi-button','click':function(){ui.hideModal();}},bi('Close','Закрыть')))]);
    }
  }
  var automatic=E('section',{'class':'hv-chart-card hv-auto-control'},[header,E('div',{'class':'hv-auto-controls'},[E('div',{'class':'hv-auto-switch'},[E('div',{'class':'hv-auto-power-unit'},[E('strong',{'class':'hv-auto-state hv-auto-state-'+autoSignal(light),'role':'status'},autoStateText(light)),button,actionLabel]),renderAutoLight(light,technicalCode,typeof probeCountdown==='function'&&autoRuns(light)&&!status.rpc_error&&!status.error?probeCountdown(status):null)]),typeof renderMonitorBlock==='function'&&typeof monitorLightModel==='function'&&monitorLightModel(status,inventory,typeof statusNow==='function'?statusNow(status):Date.now()/1000,false).key!=='ok'?renderMonitorBlock(status,inventory):null].filter(Boolean)),typeof renderConnectivityCheck==='function'&&typeof refresh==='function'?E('div',{'class':'hv-auto-step-row'},[renderConnectivityCheck(status,refresh,inventory)]):null,holdReturn,checklist,pairMode?null:E('details',{'class':'hv-auto-scope','data-auto-explanation':'scope'},[E('summary',{},bi('About these checks','Об этих проверках')),E('p',{'class':'hv-auto-limit'},(pairMode?bi('Two selected VPN channels. The router checks it itself.','Два выбранных VPN-канала. Проверку делает сам роутер.'):bi('Experimental: every automatic switch must be confirmed by the LAN helper running on a computer, otherwise the router rolls back.','Экспериментально: каждое автоматическое переключение должно подтверждаться LAN-помощником на компьютере, иначе роутер откатится.'))+(Number.isFinite(until)&&until>0?' '+bi('Window ends: ','Окно действует до: ')+new Date(until*1000).toLocaleString(locale==='ru'?'ru-RU':'en-GB')+'.':''))])].filter(Boolean));
  // The colour legend opens across the whole card (lamp left, text right) instead of a narrow column.
  var lightHelp=automatic&&automatic.querySelector?automatic.querySelector('.hv-light-help'):null;
  if(lightHelp){lightHelp.classList.add('hv-light-help-wide');automatic.appendChild(lightHelp);}
  return E('div',{'class':'hv-auto-sections'},[automatic,typeof renderProbeControl==='function'?renderProbeControl(status,inventory):null,statistics,typeof renderManualSwitch==='function'?renderManualSwitch(status,inventory):null].filter(Boolean));
}
