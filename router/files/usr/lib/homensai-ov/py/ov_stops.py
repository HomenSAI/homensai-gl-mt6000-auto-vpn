# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-73 (owner 24.11 15:00: «все настройки, ограничения, которые останавливают процессы, в один единый модуль...
чтобы мы могли логику понятно и выключать в одном месте»): the ONE table of every rule that can refuse, skip, delay, pause or end a
server attempt, a protocol switch, a return, a restore or a heal, and the ONE decision every caller asks. Lua twin: lua/ov_stops.lua
(the same table and the same answers; tests/test_ov_stops.py compares both).

A rule: id, kind (time | ping | handshake | count | clock | account | storm | cooldown | restore | heal | wan | safety), value (the
default; a user setting of the same name in the module settings overrides it where the caller reads settings), switchable (the rule
can be switched off: «off» = it never refuses; a limit of ONE attempt is not switchable - without it the attempt would wait forever,
which itself would stop the walk), safety (never switched off, never overridden), golden_exempt (True = it may act while an untried
candidate of the current protocol remains, because it never stops the walk: it ends one attempt, orders the walk, or acts only after
everything failed / outside a failure walk; False = a stop that could hold the walk - the golden rule overrides it), code (the event
code a refusal by it carries), where (the caller), ru/en (the plain description).

THE GOLDEN RULE (owner, ~25 times): on a failure EVERY live server of the current protocol, one try each, cumulatively (a failed one
stays failed); then the other protocol, all of its servers; then the return per the user setting. While an untried candidate remains
nothing may stop, pause, delay beyond one step or end the walk. Enforced HERE: decide(rule, ctx) with ctx['untried'] True overrides a
refusal of every rule that is not golden_exempt and not safety (VPN-OWN-165 names the rule), and may_switch_protocol refuses while an
untried server of the current protocol is left.

Settings (module settings.json key 'stops', user-visible later): {'master': 'on' | 'off', 'rules': {rule id: true | false}}. master
'off' = every switchable non-safety rule is off (the owner's experiment «всё выкл»); a per-rule flag wins over the master (so «master
off + one rule on» is the matrix «по одному»). Safety rules ignore both.

API (Python = Lua):
  rule(id) -> row | None              val(id) -> the default value          ids() -> every id in table order
  conf(settings) -> {'master', 'rules'} (the 'stops' key of the settings or of an already merged cfg; bad values = defaults)
  active(id, cfg) -> bool             the rule is in force (safety / not switchable: always)
  decide(id, ctx, cfg) -> (allowed, id, wait_s, how)   the caller found that rule `id` WOULD refuse (ctx['wait'] = its retry time);
       how: 'stop' (refused) | 'off' (the rule is switched off) | 'golden' (overridden: an untried candidate remains) | 'safety'
  may_try(ctx, cfg) -> (allowed, id, wait_s)  the account guards before a server attempt; ctx {'untried', 'suspect_until', 'storm_until',
       'session_over', 'now', 'ev': [] (override / off events are appended here, once per call)}
  may_switch_protocol(ctx) -> (allowed, id, wait_s)  ctx {'untried_left': n}: only when nothing of the current protocol is untried
  may_pause(ctx, cfg) -> (allowed, id, wait_s)  the key/account check (VPN-OWN-094) after N silent servers: ctx {'untried_left', 'run'}
  next_wait(id, n, cfg) -> s          the n-th (1-based) step of a backoff rule (the last step repeats)
  event(id, how, extra) -> {'code', 'rule', 'how', ...}  summary(cfg) -> {'master', 'off': [ids], 'rules': n}"""
import ov_codes


def _r(rid, kind, value, code, where, ru, en, switchable=False, exempt=True, safety=False, unit=''):
    """unit: 's' = the value is seconds, '' = a count / a flag (a94 B5: the page shows it beside the value)."""
    return {'id': rid, 'kind': kind, 'value': value, 'code': code, 'where': where, 'ru': ru, 'en': en,
            'switchable': switchable, 'golden_exempt': exempt, 'safety': safety, 'unit': unit}


# ----------------------------------------------------------------------------------------------------------------------------------
# THE TABLE. Order = the report order (attempt limits, detection, walk memory, account / storm guards, switch / return, restore / heal,
# safety). Values in seconds unless the kind says otherwise.
RULES = [
    # -- limits of ONE attempt (the walk goes on to the next candidate when they expire): not switchable, exempt -------------------
    _r('handshake_wait', 'handshake', 10, 'OWN-HS-SILENT', 'ov_plan.HANDSHAKE_WAIT, settings handshake_wait',
       'Сколько ждать первое рукопожатие нового сервера WireGuard, прежде чем перевести трафик (быстрое окно попытки).',
       'How long to wait for the first handshake of a new WireGuard server before moving the traffic (the fast window).', unit='s'),
    _r('dead_wait', 'handshake', 11, 'OWN-SERVER-SLOW', 'ov_plan.DEAD_WAIT, ov_health.DEAD, ov_ctl dead_wait',
       'Сервер считается мёртвым только после 11 с без рукопожатия в сумме (3 попытки WireGuard); меньше - «медленный», не мёртвый.',
       'A server is dead only after 11 s without a handshake in total (3 WireGuard initiations); less = «slow», not dead.', unit='s'),
    _r('pending_wait', 'time', 11, 'OWN-SERVER-CHANGE', 'ov_ctl pending_wait',
       'Асинхронная попытка (смена сервера без ожидания) считается неудачной, если за 11 с не было ни одного ответа.',
       'An asynchronous attempt (a server change without waiting) fails when nothing answered within 11 s.', unit='s'),
    _r('hold_max', 'time', 45, 'OWN-SERVER-CHANGE', 'ov_ctl hold_max (hold_pending)',
       'Сколько максимум держать попытку, которую ещё подключает исполнитель OpenVPN (потом она считается неудачной).',
       'The longest hold of an attempt the OpenVPN executor still connects (then it is judged failed).', unit='s'),
    _r('ovpn_connect_wait', 'time', 30, 'OWN-OVPN-TLS-ERROR', 'ov_ovrun.CONNECT_WAIT',
       'Сколько исполнитель OpenVPN ждёт подключения к одному хосту.',
       'How long the OpenVPN executor waits for one host to connect.', unit='s'),
    _r('ovpn_probe_tries', 'count', 3, 'OWN-OVPN-TLS-ERROR', 'ov_ovrun.PROBE_TRIES',
       'Сколько проверок через новый туннель OpenVPN делается, прежде чем хост признан неработающим.',
       'How many probes through a new OpenVPN tunnel before the host is judged not working.', unit=''),
    _r('ovpn_dead_probes', 'ping', 3, 'OWN-OVPN-TLS-ERROR', 'ov_ovprof.DEAD_PROBES',
       'Сколько неудачных проверок подряд через работающий туннель OpenVPN = туннель мёртв.',
       'How many failed probes in a row through a working OpenVPN tunnel = the tunnel is dead.', unit=''),
    _r('ovpn_stop_wait', 'time', 3, 'OWN-OVPN-STOP-KILL', 'ov_ovpn stop_wait',
       'Сколько ждать штатного завершения процесса OpenVPN до SIGKILL.',
       'How long to wait for an OpenVPN process to end before SIGKILL.', unit='s'),
    _r('cmd_timeout', 'time', 10, 'OWN-STEP-FAILED', 'ov_exec.CMD_TIMEOUT',
       'Предел одной команды ip/wg/nft шага плана.',
       'The limit of one ip/wg/nft command of a plan step.', unit='s'),
    _r('gl_cmd_timeout', 'time', 120, 'OWN-STEP-FAILED', 'ov_exec.GL_CMD_TIMEOUT',
       'Предел одной служебной команды GL (vpn-client start/stop, ifup/ifdown) при передаче и возврате.',
       'The limit of one GL service command (vpn-client start/stop, ifup/ifdown) in the hand-off and the return.', unit='s'),
    _r('cmd_tries', 'count', 2, 'OWN-STEP-FAILED', 'ov_ovrun.CMD_TRIES',
       'Сколько раз повторяется неудачная команда маршрута шага плана, прежде чем план откатывается.',
       'How many times a failed route command of a plan step runs before the plan rolls back.', unit=''),
    _r('resolve_budget', 'time', 60, 'OWN-WG-ENDPOINT-BAD', 'ov_exec.RESOLVE_BUDGET',
       'Сколько всего секунд импорт тратит на разрешение имён серверов (мёртвый DNS не держит импорт).',
       'How many seconds the import spends on resolving server names in total (a dead DNS never holds the import).', unit='s'),
    # -73 indep: the daemon's comparison of GL with the module's own copy (rare, never a stop of the walk)
    _r('gl_sync_every', 'time', 3600, 'OWN-GL-DIFF', 'ov_main.gl_sync, settings gl_sync_every',
       'Как часто демон сравнивает данные VPN в GL с собственной копией модуля (новые серверы того же аккаунта берутся сами).',
       "How often the daemon compares the VPN data in GL with the module's own copy (new servers of the same account are taken by themselves).", unit='s'),
    _r('gl_sync_resolve', 'time', 5, 'OWN-GL-DIFF', 'ov_main.gl_sync (ov_exec.resolver budget)',
       'Сколько секунд сравнение с GL тратит на разрешение имён НОВЫХ серверов (известные берутся из копии): такт не ждёт DNS.',
       'How many seconds the comparison with GL spends on resolving the names of NEW servers (known ones come from the copy): the tick never waits on DNS.', unit='s'),
    _r('restart_wait', 'time', 6, 'OWN-TUNNEL-RESTART', 'settings restart_wait',
       'Сколько ждать рукопожатие после перезапуска пира на том же интерфейсе.',
       'How long to wait for a handshake after a restart of the peer on the same interface.', unit='s'),
    _r('wan_wait', 'wan', 60, 'OWN-WAN-DOWN', 'settings wan_wait',
       'Сколько ждать интернет (WAN) при включении режима.',
       'How long to wait for the internet (WAN) when the mode is enabled.', unit='s'),
    # -- detection: what makes a channel «failed» (the trigger of the walk, never a stop of it) ------------------------------------
    _r('fails_needed', 'ping', 2, 'OWN-PROBE-FAIL', 'ov_ctl fails_needed',
       'Сколько неудачных проверок связи подряд через туннель = туннель мёртв (начало перебора и моста; полоса «стабильная» +1, «быстрая» -1, но не меньше 2). По умолчанию 2 (решение владельца 02.12: отказ сервера замечается примерно за 15 с вместо 25 с; с 26.11 по 02.12 было 3).',
       'How many failed probes in a row through a tunnel = the tunnel is dead (the walk and the bridge start; a «stable» lane +1, a «fast» one -1, but at least 2). Default 2 (owner 02.12: a server failure is seen in about 15 s instead of 25 s; 3 from 26.11 to 02.12).', unit=''),
    _r('probe_timeout_max', 'ping', 3, 'OWN-PROBE-FAIL', 'ov_ctl.probe_timeout',
       'Предел ожидания ответа одной проверки (3 x средняя задержка + 0,2 с, от 1 до 3 с).',
       'The limit of one probe answer (3 x the mean RTT + 0.2 s, 1 to 3 s).', unit='s'),
    _r('hs_fresh', 'handshake', 180, 'OWN-HANDSHAKE-NO-TRAFFIC', 'ov_ctl.HS_FRESH',
       'Рукопожатие моложе 180 с при неудачной проверке = «туннель есть, трафика нет» (только название причины).',
       'A handshake younger than 180 s with a failed probe = «tunnel up, no traffic» (only the name of the cause).', unit='s'),
    _r('hs_aging', 'handshake', 150, 'OWN-PROBE-FAIL', 'ov_health.AGING',
       'Возраст рукопожатия, после которого оно считается стареющим.',
       'The handshake age after which it is aging.', unit='s'),
    _r('hs_stale', 'handshake', 180, 'OWN-PROBE-FAIL', 'ov_health.STALE',
       'Возраст рукопожатия, после которого сеанс WireGuard протух.',
       'The handshake age after which the WireGuard session is stale.', unit='s'),
    _r('txnorx', 'ping', 15, 'OWN-TX-NO-RX', 'ov_health.TXNORX',
       'Отправка без приёма через WireGuard 15 с = туннель мёртв сразу.',
       'Sending without receiving through WireGuard for 15 s = the tunnel is dead at once.', unit='s'),
    _r('ovpn_txnorx', 'ping', 20, 'OWN-OVPN-TX-NO-RX', 'ov_ovpn.TXNORX',
       'Отправка без приёма через OpenVPN 20 с = туннель мёртв сразу.',
       'Sending without receiving through OpenVPN for 20 s = the tunnel is dead at once.', unit='s'),
    _r('late_tick', 'clock', 6, 'OWN-TICK-LATE', 'ov_health.LATE, ov_ovpn.LATE, ov_ctl.decide',
       'Такт опоздал на 6 с и больше (роутер завис): счётчики сбрасываются, вердикта в этот такт нет. Выкл - не сбрасывать.',
       'The tick came 6 s or more late (the router stalled): the counters reset, no verdict this tick. Off = no reset.',
       switchable=True, unit='s'),
    _r('clock_jump', 'clock', 5, 'OWN-CLOCK-JUMP', 'ov_health.JUMP',
       'Скачок часов больше 5 с назад = часам не верим (ошибка рукопожатия не улика).',
       'A clock jump of more than 5 s back = the clock is not trusted (a failed handshake is no evidence).', unit='s'),
    _r('clock_jump_max', 'clock', 600, 'OWN-CLOCK-JUMP', 'ov_health.JUMP_MAX',
       'Скачок часов больше 600 с вперёд = часам не верим.',
       'A clock jump of more than 600 s forward = the clock is not trusted.', unit='s'),
    _r('clock_no_penalty', 'clock', 0, 'OWN-CLOCK-UNSYNCED', 'ov_ctl.after (nopen)',
       'Часы не синхронизированы: неудача сервера не наказывается блоком (только пропуск cool). Выкл - наказывать как обычно.',
       'The clock is not synchronised: a server failure is not punished by a block (only the cool skip). Off = punish as usual.',
       switchable=True, unit=''),
    _r('wan_down_no_verdict', 'wan', 0, 'OWN-WAN-DOWN', 'ov_ctl.decide (wan False)',
       'Нет интернета (WAN): туннели не признаются мёртвыми, серверы не перебираются (без WAN ни один сервер не проверить).',
       'No internet (WAN): no tunnel is judged dead, no server is walked (without the WAN no server can be checked).', unit=''),
    # a12-102 (stand -101 c3: the WAN came up at ~123 s, the 10-s handshake windows right after it called healthy servers dead)
    _r('wan_cold', 'wan', 180, 'OWN-WAN-COLD', 'ov_ctl.decide / after (a12-102), settings wan_cold',
       'Холодный WAN: первые 180 с после того, как интернет (WAN) появился (после обрыва или после загрузки), первое рукопожатие WireGuard может идти дольше 10 с. В это окно шаги серверов WireGuard идут без ожидания в такте (асинхронно, ответ ждётся до 30 с, правило wan_cold_wait), а молчание сервера не делает его мёртвым: нет блока, нет удара, в переборе он не считается опробованным (только короткий пропуск). Отметки, собранные пока WAN не было, снимаются. 0 = выкл.',
       'Cold WAN: for the first 180 s after the internet (WAN) came up (after an outage or after the boot) the first WireGuard handshake may take longer than 10 s. Within this window the WireGuard server steps run without waiting in the tick (asynchronously, the answer is awaited up to 30 s, the rule wan_cold_wait), and a silent server is not made dead: no block, no strike, it does not count as tried in the walk (only the short skip). The marks collected while the WAN was down are cleared. 0 = off.', unit='s'),
    _r('wan_cold_wait', 'handshake', 30, 'OWN-WAN-COLD', 'ov_ctl.decide pending (a12-102)',
       'Холодный WAN: сколько асинхронная попытка сервера WireGuard, начатая в окне wan_cold, ждёт ответа (вместо 11 с); не ответил - сервер только коротко пропускается.',
       'Cold WAN: how long an asynchronous WireGuard server attempt started within the wan_cold window waits for an answer (instead of 11 s); no answer - the server is only skipped for a short time.', unit='s'),
    # -- the walk memory: «a failed one stays failed» ------------------------------------------------------------------------------
    # a12-82 W1 (stand 26.11 walkstat80): the end of a failure episode
    _r('walk_fresh', 'time', 120, 'OWN-WALK-DONE', 'ov_ctl.decide (walk_ep), settings walk_fresh',
       'Один перебор = одна авария: после того как канал проработал без разрыва столько секунд, следующий отказ начинает НОВЫЙ перебор - снова все серверы протокола по разу (прошлые отказы только ставят сервер в конец очереди). Пока канал не простоял столько, отказы идут в одном переборе (каждый сервер один раз). Стенд 26.11: без этого второй и третий круг пропускали серверы.',
       'One walk = one failure: once the channel has worked this many seconds without a break, the next failure starts a NEW walk - every server of the protocol once again (earlier failures only put a server at the end of the queue). Until then the failures belong to one walk (every server once). Stand 26.11: without it the 2nd and 3rd round skipped servers.', unit='s'),
    _r('failed_memory', 'cooldown', 1800, 'OWN-WALK-DONE', 'ov_ctl failed_memory (walk_pick)',
       'Сервер, отказавший при попытке, 30 мин считается испробованным: перебор берёт сначала все остальные (сама память правила). Внутри одной аварии (эпизода) каждый сервер и каждый хост OpenVPN пробуется один раз до конца эпизода - это золотое правило, оно не меняется; по времени оно ничего не держит: вне эпизода оно только ставит сервер в конец очереди. Повтор хоста OpenVPN держит только ovpn_soft_backoff (180 с, решение владельца 30.11).',
       'A server that failed an attempt counts as tried for 30 min: the walk takes every other one first (the golden rule memory). Inside one failure (an episode) every server and every OpenVPN host is tried once until the episode ends - this is the golden rule and stays; it holds nothing by time: outside an episode it only puts the server at the end of the queue. A retry of an OpenVPN host is held only by ovpn_soft_backoff (180 s, owner 30.11).', unit='s'),
    _r('block_steps', 'cooldown', [1800], 'OWN-SERVER-BLOCKED', 'ov_ctl block_steps',
       'Блок отказавшего сервера WireGuard (как в продукте: 30 мин; в новом переборе он только ставит сервер в конец очереди, а непрерывная проверка находит ожившего сразу). Выкл - без блока (порядок перебора всё равно по памяти отказов). Только серверы WireGuard: хост OpenVPN держит правило ovpn_soft_backoff (настройка ovpn_fail_hold, 180 с).',
       'The block of a failed WireGuard server (like the product: 30 min; a new walk only puts the server at the end of the queue, and the continuous testing finds a server that is alive again at once). Off = no block (the walk order still follows the failure memory). WireGuard servers only: an OpenVPN host is held by the rule ovpn_soft_backoff (setting ovpn_fail_hold, 180 s).',
       switchable=True, unit='s'),
    _r('strike_forget', 'cooldown', 3600, 'OWN-SERVER-BLOCKED', 'ov_ctl strike_forget',
       'Через сколько забываются удары сервера (и вердикт «аккаунт под подозрением»).',
       'When the strikes of a server (and a suspect-account verdict) are forgotten.', unit='s'),
    _r('cool', 'cooldown', 10, 'OWN-SERVER-SLOW', 'ov_ctl cool',
       'Короткий пропуск сервера без блока (медленный, cookie, часы без синхронизации). Выкл - без пропуска.',
       'A short skip of a server without a block (slow, a cookie, an unsynchronised clock). Off = no skip.',
       switchable=True, unit='s'),
    _r('silent_forget', 'cooldown', 120, 'OWN-SERVER-SLOW', 'ov_ctl silent_forget',
       'Через сколько забываются «молчащие секунды» сервера, не набравшие 11 с.',
       'When the silent seconds of a server below 11 s are forgotten.', unit='s'),
    _r('ovpn_soft_backoff', 'cooldown', [180], 'OWN-OVPN-HOST-PAUSE', 'ov_ovpn soft_backoff (settings ovpn.soft_backoff = the page key ovpn_fail_hold)',
       'Хост OpenVPN, отказавший не по паролю (TLS, молчание), не пробуется снова 180 с (решение владельца 30.11: было 30 мин; настройка ovpn_fail_hold, 60..1800 с, «Настройки» › OpenVPN). В одном переборе каждый хост по-прежнему пробуется один раз (память эпизода), а новый круг или непрерывная проверка берут его снова через 180 с: за 10 минут можно проверить три хоста - значит, каждые 3 минуты. Темп входов, пауза после отказа поставщика, пауза после SIGKILL и бюджет сеансов не меняются. Выкл - без исключения.',
       'An OpenVPN host that failed not on the password (TLS, silence) is not tried again for 180 s (owner 30.11: was 30 min; setting ovpn_fail_hold, 60..1800 s, «Settings» › OpenVPN). Inside one walk every host is still tried once (the episode memory); a new round or the continuous testing takes it again after 180 s: three hosts can be checked in 10 minutes - so every 3 minutes. The login pace, the pause after a provider refusal, the pause after SIGKILL and the session budget are unchanged. Off = no hold.',
       switchable=True, unit='s'),
    _r('ovpn_soft_window', 'cooldown', 900, 'OWN-OVPN-HOST-PAUSE', 'ov_ovpn soft_window',
       'Окно, в котором повторные отказы хоста OpenVPN удлиняют его исключение.',
       'The window in which repeated failures of an OpenVPN host extend its hold.', unit='s'),
    _r('warm_dead_skip', 'cooldown', 300, 'OWN-SERVER-CHANGE', 'ov_ctl.walk_pick, ov_ctl._skip (decide_lanes)',
       'Перебор (пары и полосы) пропускает сервер, который фоновая проверка нашла мёртвым меньше walk_fresh (120 с) назад: он известно мёртв (правило владельца 23.11). Более старый вердикт (до 300 с) только ставит сервер последним среди непробованных. Выключено — фоновый вердикт никогда не пропускает сервер.',
       'The walk (of the pair and of a lane) skips a server the background check found dead less than walk_fresh (120 s) ago: it is known dead (the owner rule 23.11). An older verdict (up to 300 s) only puts the server last among the untried ones. Off = a background verdict never skips a server.',
       switchable=True, exempt=False, unit='s'),
    _r('ovpn_kill_pause', 'cooldown', 60, 'OWN-OVPN-STOP-KILL', 'ov_ovpn kill_pause',
       'Хост OpenVPN, процесс которого пришлось убить SIGKILL, ждёт 60 с до нового сеанса (у сервера мог остаться старый).',
       'An OpenVPN host whose process needed SIGKILL waits 60 s before a new session (the server may keep the old one).',
       switchable=True, exempt=False, unit='s'),
    # -- account / storm guards: the stops that held the -72d walk; overridden while an untried candidate remains --------------------
    _r('storm', 'storm', 6, 'OWN-ATTEMPT-STORM', 'ov_ctl.gate, ov_ovpn.may_try (attempts_per_min)',
       'Страж штурма: не больше 6 попыток (смен сервера/перезапусков) в минуту.',
       'The storm guard: at most 6 attempts (server changes / restarts) per minute.',
       switchable=True, exempt=False, unit=''),
    _r('account_check', 'account', 3, 'OWN-ACCOUNT-CHECK', 'ov_ctl.after (check_after)',
       'После 3 молчащих серверов подряд - проверка ключа/аккаунта/WAN на последнем рабочем сервере (VPN-OWN-094).',
       'After 3 silent servers in a row - the key/account/WAN check on the last good server (VPN-OWN-094).',
       switchable=True, exempt=False, unit=''),
    _r('account_pause', 'account', [30, 60, 120, 300], 'OWN-ACCOUNT-SUSPECT', 'ov_ctl.gate (account_backoff)',
       'Аккаунт под подозрением (проверка не прошла): пауза перед следующей попыткой 30 -> 60 -> 120 -> 300 с (VPN-OWN-095).',
       'The account is suspect (the check failed): the pause before the next attempt 30 -> 60 -> 120 -> 300 s (VPN-OWN-095).',
       switchable=True, exempt=False, unit='s'),
    _r('session_budget', 'account', 10, 'OWN-SESSION-BUDGET', 'ov_ctl.gate, ov_ovpn.may_try (account_sessions - sessions_others)',
       'Бюджет сеансов аккаунта (10 у поставщика минус занятые другими): смена сервера не открывает лишний сеанс (VPN-OWN-097).',
       'The account session budget (10 at the provider minus the ones used by others): a server change never opens one more.',
       switchable=True, exempt=False, unit=''),
    _r('ovpn_auth_pause', 'account', [300, 600, 1200, 1800], 'OWN-OVPN-AUTH-PAUSE', 'ov_ovpn.may_try (auth_backoff)',
       'Отказ пароля OpenVPN (AUTH_FAILED): новые входы всего аккаунта ждут 300 -> 600 -> 1200 -> 1800 с (VPN-OWN-111/113).',
       'An OpenVPN password refusal (AUTH_FAILED): new logins of the whole account wait 300 -> 600 -> 1200 -> 1800 s.',
       switchable=True, exempt=True, unit='s'),  # a12-73 stand: NordVPN AUTH_FAILED with the right password = an account refusal, never walked through
    _r('ovpn_login_pace', 'account', 6, 'OWN-OVPN-LOGIN-PACE', 'ov_ovpn.may_try (login_pace / login_window 600 s)',
       'Темп входов OpenVPN (решение владельца 25.11): не больше 6 входов аккаунта за 10 минут - следующий вход ждёт, а не получает отказ NordVPN AUTH_FAILED с паузой 5 минут (замер стенда 24.11: около 7 входов за 10 минут проходят, дальше отказ) (VPN-OWN-174).',
       'The OpenVPN login pace (owner 25.11): at most 6 account logins per 10 minutes - the next login waits instead of getting the NordVPN AUTH_FAILED refusal with a 5-minute pause (stand 24.11: about 7 logins per 10 minutes pass, then refusals) (VPN-OWN-174).',
       switchable=True, exempt=True, unit=''),  # owner 25.11: a provider refusal is never walked through
    # a12-82 (owner 26.11, Fable logic review -81 L4/L1, stand 26.11: NordVPN refused the 4th login within 70 s): one login of the account at
    # a time with a calm gap, a pause after an unclean end, and a single-host member that always comes back. Exempt: a provider limit is
    # never walked through
    _r('ovpn_login_gap', 'account', 120, 'OWN-OVPN-LOGIN-GAP', 'ov_ovpn.may_login (login_gap; settings ovpn.login_gap)',
       'Наименьший промежуток между двумя входами OpenVPN одного аккаунта (решение владельца 26.11, по умолчанию 120 с): следующий вход по любой причине (старт, смена хоста, перезапуск хоста, перезапуск модуля, правка владельца, мост, полоса) ждёт, пока с начала предыдущего не пройдёт это время (VPN-OWN-243). Стенд 26.11: NordVPN отказал четвёртому входу за 70 с. Настройка ovpn.login_gap (0 или выкл - без промежутка; темп 6 входов за 10 минут остаётся).',
       'The least gap between two OpenVPN logins of one account (owner 26.11, 120 s by default): the next login for any cause (a start, a host change, a restart of the host, a restart of the module, an owner edit, the bridge, a lane) waits until this time has passed since the previous one began (VPN-OWN-243). Stand 26.11: NordVPN refused the fourth login within 70 s. Setting ovpn.login_gap (0 or off = no gap; the pace of 6 logins per 10 minutes stays).',
       switchable=True, exempt=True, unit='s'),
    # a12-111 lateround (owner 01.12 ~07:00): a later round's login at most once per later_gap s of the account (0 = off)
    _r('ovpn_later_round', 'account', 0, 'OWN-OVPN-HOST-PAUSE', 'ov_ovpn.may_try (later_gap; settings ovpn.later_gap)',
       'Поздний круг OpenVPN (решение владельца 01.12): когда все хосты перебора уже пробовались (новый круг после паузы хоста ovpn_soft_backoff), вход по такому хосту - не чаще одного раза за столько секунд после последнего входа аккаунта (настройка ovpn.later_gap, «Настройки» › OpenVPN; по умолчанию 0 = выкл, как раньше: значение задаёт владелец после замеров, 01.12; стенд-модель: 180 с). Обслуживание мёртвого резерва и поздние круги не съедают весь темп входов, и следующая настоящая авария не ждёт темп. Перебор непробованных хостов (золотое правило) и непрерывная проверка (свой темп) этим правилом не держатся; промежуток и темп входов остаются.',
       'The OpenVPN later round (owner 01.12): when every host of the walk was tried already (a new round after the host hold ovpn_soft_backoff), a login to such a host comes at most once per this many seconds after the account\'s last login (setting ovpn.later_gap, «Settings» › OpenVPN; 0 = off by default, as before: the owner sets the value after the experiments, 01.12; the harness model: 180 s). The maintenance of a dead reserve and the later rounds never use up the whole login pace, so the next real outage does not wait for the pace. The walk of the untried hosts (the golden rule) and the continuous testing (its own spread) are not held by it; the login gap and pace stay.',
       switchable=True, exempt=True, unit='s'),
    _r('ovpn_session_linger', 'account', 600, 'OWN-OVPN-SESSION-LINGER', 'ov_ovpn.auth_failed (linger; a12-103)',
       'Загрузка прервала наш сеанс OpenVPN (питание пропало при работающем процессе): первый отказ входа в эти секунды после загрузки считается старым сеансом у провайдера - без паузы аккаунта, тот же хост ещё раз после промежутка между входами. Один раз; 0 = выкл.',
       'A boot interrupted our OpenVPN session (the power went while the process ran): the first refused login within this many seconds after the boot counts as the old session at the provider - no account pause, the same host once more after the login gap. Once; 0 = off.', unit='s'),
    _r('ovpn_unclean_pause', 'account', 60, 'OWN-OVPN-UNCLEAN', 'ov_ovpn.may_login (unclean_pause; settings ovpn.unclean_pause)',
       'Нечистый конец сеанса OpenVPN (процесс пришлось убить SIGKILL, туннель был мёртв или процесс умер сам, процесс прежнего запуска модуля остановлен): у поставщика мог остаться старый сеанс, поэтому новый вход всего аккаунта ждёт это время после конца - по умолчанию 60 с, но не меньше промежутка ovpn_login_gap (VPN-OWN-244). Настройка ovpn.unclean_pause (0 или выкл - без паузы).',
       'An unclean end of an OpenVPN session (the process needed SIGKILL, the tunnel was dead or the process died by itself, a process of an earlier run of the module was stopped): the provider may still hold the old session, so a new login of the whole account waits this long after the end - 60 s by default, never less than the gap ovpn_login_gap (VPN-OWN-244). Setting ovpn.unclean_pause (0 or off = no pause).',
       switchable=True, exempt=True, unit='s'),
    # a12-111 sessgap (owner 01.12, the NordVPN pace experiment: with the module on NordVPN refused ~1 login per series -
    # the new login came 0.1-0.2 s after the close of the old session; 20-40 s between sessions = no refusal): exempt, a provider limit
    _r('ovpn_session_gap', 'account', 0, 'OWN-OVPN-SESSION-GAP', 'ov_ovpn.may_login (session_gap; settings ovpn.session_gap)',
       'Пауза между закрытием сеанса OpenVPN и следующим входом того же аккаунта (решение владельца 01.12; настройка ovpn.session_gap, 0..120 с, по умолчанию 0 = как раньше): модуль сначала закрывает старый сеанс, потом входит (разрыв перед входом), и перед любым новым входом аккаунта (смена сервера туннеля, перезапуск, резервный OpenVPN, перебор) ждёт, пока с выхода последнего процесса OpenVPN этого аккаунта (чистого или убитого) не пройдёт это время, чтобы провайдер отпустил старый сеанс (VPN-OWN-586). Замер 01.12: 0 с - около одного отказа AUTH_FAILED на серию, 20-40 с - без отказов; значение выбирает владелец. Время выхода хранится только в RAM. Ожидание, не отказ: непробованный хост, который ждёт, перебор не заканчивает; мост держит LAN как при промежутке входов.',
       'The pause between the close of an OpenVPN session and the next login of the same account (owner 01.12; setting ovpn.session_gap, 0..120 s, 0 by default = as before): the module first closes the old session, then logs in (break before make), and before ANY new login of the account (a server change of a tunnel, a restart, the reserve OpenVPN, the walk) waits until this time has passed since the last OpenVPN process of this account exited (clean or killed), so the provider lets the old session go (VPN-OWN-586). Measured 01.12: 0 s - about one AUTH_FAILED refusal per series, 20-40 s - no refusal; the owner chooses the value. The exit time is kept in RAM only. A wait, not a refusal: an untried host that waits never ends the walk; the bridge holds the LAN as for the login gap.',
       switchable=True, exempt=True, unit='s'),
    _r('ovpn_self_retry', 'cooldown', [120, 300, 600, 1200, 1800], 'OWN-OVPN-HOST-PAUSE', 'ov_ovpn.may_try (self_retry; settings ovpn.self_retry)',
       'Участник OpenVPN с единственным хостом никогда не выключается навсегда: после отказа или смерти процесса этот хост пробуется снова через 120 -> 300 -> 600 -> 1200 -> 1800 с (но не дольше исключения ovpn_soft_backoff - настройка ovpn_fail_hold, 180 с, решение владельца 30.11: без 30-минутных пауз OpenVPN), всегда под промежутком и темпом входов (VPN-OWN-127 rule=ovpn_self_retry). У участника с несколькими хостами текущий хост снова в переборе, когда кончится его исключение. Выкл - снова сразу, как разрешат промежуток и темп.',
       'An OpenVPN member with a single host is never off for good: after a failure or the death of its process that host is tried again after 120 -> 300 -> 600 -> 1200 -> 1800 s (never longer than the hold ovpn_soft_backoff - setting ovpn_fail_hold, 180 s, owner 30.11: no 30-minute OpenVPN pauses), always under the login gap and pace (VPN-OWN-127 rule=ovpn_self_retry). A member with several hosts gets its current host back in the walk when its hold ends. Off = again at once, as soon as the gap and the pace allow.',
       switchable=True, exempt=True, unit='s'),
    _r('first_total', 'time', 0, 'OWN-CHANNEL-SWITCH', 'ov_ctl first_total',
       'Общий предел перебора внутри канала (0 = нет, по умолчанию). Пока есть непробованный сервер - не действует.',
       'A cap on the whole walk inside the channel (0 = none, the default). Never acts while an untried server is left.',
       switchable=True, exempt=False, unit='s'),
    _r('budget_lane', 'count', 10, 'OWN-BUDGET', 'ov_ctl.decide_lanes (budget_lane / budget_window)',
       'Бюджет починок одной полосы: 10 за 10 мин (VPN-OWN-064). Перебор непробованных серверов полосы не держит.',
       'The repair budget of one lane: 10 per 10 min (VPN-OWN-064). It never holds a walk of the lane\'s untried servers.',
       switchable=True, exempt=False, unit=''),
    _r('budget_optional', 'count', 6, 'OWN-BUDGET', 'ov_ctl.decide (budget_optional / budget_window)',
       'Бюджет необязательных починок (починка запасного члена пары, который не везёт): 6 за 10 мин на туннель. Перебор канала, '
       'который везёт, не ограничивает; возврат на основной идёт из своего бюджета budget_return (-73 indep).',
       'The budget of optional repairs (a repair of the pair member that does not carry): 6 per 10 min per tunnel. Never limits the walk '
       'of the carrying channel; the return to the primary has its own budget budget_return (-73 indep).',
       switchable=True, unit=''),
    # -73 indep (STOPS-73 §6.3: with storm off the repairs of the dead spare WG used up budget_optional and the return to WG came out of
    # the same budget - it waited up to 10 min): the return to the primary has its OWN budget; repairs can never starve it. Anti-flap
    # stays: at most budget_return returns per budget_window, plus return_after / return_flap (the doubled delay of a flapping primary)
    _r('budget_return', 'count', 3, 'OWN-BUDGET', 'ov_ctl.decide (budget_return / budget_window)',
       'Свой бюджет возврата на основной канал: не больше 3 возвратов за 10 мин (защита от «мигания» вместе с return_after и '
       'return_flap). Починки запасного его не тратят, поэтому возврат больше не ждёт 10 мин (VPN-OWN-064 rule=budget_return).',
       'The own budget of the return to the primary: at most 3 returns per 10 min (the anti-flap guard together with return_after and '
       'return_flap). Repairs of the spare never spend it, so the return never waits 10 min any more (VPN-OWN-064 rule=budget_return).',
       switchable=True, unit=''),
    _r('budget_window', 'time', 600, 'OWN-BUDGET', 'ov_ctl budget_window',
       'Окно бюджетов (10 мин).', 'The budget window (10 min).', unit='s'),
    _r('restart_every', 'time', 300, 'OWN-TUNNEL-RESTART', 'ov_ctl restart_every',
       'Перезапуск пира того же сервера - не чаще раза в 5 мин (в переборе не используется: там только серверы).',
       'A restart of the peer of the same server - at most once per 5 min (never in the walk: servers only).', unit='s'),
    _r('warm_gap', 'storm', 30, 'OWN-WARM-FAIL', 'ov_ctl.WARM_GAP',
       'Между двумя фоновыми проверками запасных серверов не меньше 30 с.',
       'At least 30 s between two background checks of the spare servers.', unit='s'),
    _r('warm_every', 'time', 240, 'OWN-WARM-FAIL', 'ov_ctl warm_every',
       'Период фоновой проверки одного запасного сервера.', 'The background check period of one spare server.', unit='s'),
    _r('warm_fresh', 'time', 300, 'OWN-WARM-FAIL', 'ov_ctl warm_fresh',
       'Сколько секунд действует ответ фоновой проверки.', 'How long the answer of a background check holds.', unit='s'),
    # -- switch / return ---------------------------------------------------------------------------------------------------------
    _r('switch_hold', 'time', 10, 'OWN-CHANNEL-SWITCH', 'ov_ctl hold (switch_ok)',
       'Неудавшийся переход на другого члена пары не повторяется 10 с (и возврат не раньше 10 с после перехода). Выкл - сразу.',
       'A failed move to another pair member is not repeated for 10 s (and a return not before 10 s after a move). Off = at once.',
       switchable=True, unit='s'),
    # a12-82 (Fable -81 R6/L13): the confirmation of the bridge's way back was the constant ov_ctl.BRIDGE_CONFIRM
    _r('bridge_confirm', 'time', 60, 'OWN-CHANNEL-SWITCH', 'ov_ctl.decide (bridge way back), settings bridge_confirm',
       'Мост: путь назад на упавший основной канал - только после стольких секунд его ответов без разрыва (после начала моста или последней смены его сервера). Не выключается: без подтверждения трафик уходил назад на старое рукопожатие мёртвого туннеля (F79-2).',
       'The bridge: the way back to the failed primary channel only after this many seconds of its unbroken answers (after the bridge started or its server last changed). Not switchable: without it the traffic went back on the old handshake of a dead tunnel (F79-2).', unit='s'),
    _r('bridge_flap', 'count', 2, 'OWN-BRIDGE-FLAP', 'ov_ctl.after (bridge start), settings bridge_flap',
       'Мост: столько мостов с ОДНОГО сервера основного канала за bridge_flap_window = сервер мигает: он получает обычный блок отказавшего, за мостом идёт смена сервера внутри канала, назад трафик вернётся уже на другой сервер (VPN-OWN-254). Выкл - назад на тот же сервер.',
       'The bridge: this many bridges from ONE server of the primary channel within bridge_flap_window = the server flaps: it gets the usual block of a failed one, the server changes inside the channel behind the bridge, the traffic comes back to another server (VPN-OWN-254). Off = back to the same server.',
       switchable=True, unit=''),
    _r('bridge_flap_window', 'time', 600, 'OWN-BRIDGE-FLAP', 'ov_ctl.after (bridge start), settings bridge_flap_window',
       'Окно, в котором считаются мосты с одного сервера (bridge_flap), секунды.',
       'The window in which the bridges from one server are counted (bridge_flap), seconds.', unit='s'),
    _r('bridge_budget', 'count', 3, 'OWN-BRIDGE-BUDGET', 'ov_ctl.after (bridge start), settings bridge_budget',
       'Бюджет моста: столько мостов за bridge_window; следующий мост тоже несёт LAN, но назад только после bridge_stable секунд без отказа основного (VPN-OWN-255). Выкл - всегда bridge_confirm.',
       'The bridge budget: this many bridges per bridge_window; the next bridge carries the LAN too, but goes back only after bridge_stable seconds without a failure of the primary (VPN-OWN-255). Off = always bridge_confirm.',
       switchable=True, unit=''),
    _r('bridge_window', 'time', 3600, 'OWN-BRIDGE-BUDGET', 'ov_ctl.after (bridge start), settings bridge_window',
       'Окно бюджета моста (bridge_budget), секунды.',
       'The window of the bridge budget (bridge_budget), seconds.', unit='s'),
    _r('bridge_stable', 'time', 300, 'OWN-BRIDGE-BUDGET', 'ov_ctl.decide (bridge way back), settings bridge_stable',
       'Бюджет моста исчерпан: путь назад на основной только после стольких секунд без его отказа (отказ = fails_needed пропусков подряд; одиночный пропуск отсчёт не сбрасывает) и последних bridge_confirm секунд ответов без разрыва.',
       'The bridge budget is spent: the way back to the primary only after this many seconds without its failure (a failure = fails_needed misses in a row; a single miss does not restart the count) and the last bridge_confirm seconds of unbroken answers.', unit='s'),
    # a12-112 outage (owner 30.11 ~18:55): the outage guard - bridge on, the LAN dark >= outage_max s while a server answered recently
    _r('outage_max', 'time', 180, 'OWN-OUTAGE-GUARD', 'ov_ctl.decide (the outage guard), settings outage_max',
       'Страж простоя (решение владельца 30.11: «не должно быть ситуации, когда больше 3 минут нет интернета при том, что реально серверы живые»; только при включённом мосте): если у LAN нет рабочего пути столько секунд (время без WAN не считается), а какой-то сервер любого члена пары недавно ответил (фоновая или непрерывная проверка за последние walk_fresh секунд, после его последнего отказа), LAN сразу переходит на этот сервер, как через мост: перебор упавшего члена идёт дальше за ним, назад - по обычному правилу моста (VPN-OWN-543). Пока LAN без пути, непрерывная проверка серверов WireGuard идёт и рядом с перебором. Никогда не напрямую в интернет. 60..1800 с, по умолчанию 180. Выкл - без стража. Мост выключен - строгое ожидание всех хостов OpenVPN остаётся.',
       'The outage guard (owner 30.11: «there must be no situation with more than 3 minutes without internet while servers are really alive»; only with the bridge on): when the LAN has had no working path for this many seconds (time without the WAN does not count) and some server of any member of the pair answered recently (the background or the continuous check within the last walk_fresh seconds, after its last failure), the LAN moves to that server at once, like a bridge: the walk of the failed member goes on behind it, the way back by the usual bridge rule (VPN-OWN-543). While the LAN has no path the continuous testing of the WireGuard servers runs beside the walk too. Never directly to the internet. 60..1800 s, default 180. Off = no guard. With the bridge off the strict wait for every OpenVPN host stays.',
       switchable=True, unit='s'),
    # a12-112 H1 (critic): a check's answer voided by a real failure
    _r('test_void', 'cooldown', [300, 600, 1800], 'OWN-TEST-ANSWER', 'ov_ctl._tvoid_note / answer_void (tested_live, guard_live)',
       "Ответ проверки (рукопожатие непрерывной или фоновой проверки) отменён настоящей неудачей: сервер, взятый по такому ответу (VPN-OWN-542 / 543), не дал трафика - его следующие ответы проверки не берутся столько секунд (300 -> 600 -> 1800 при повторах), будь у отказа блок или нет (подозрение аккаунта, часы без синхронизации, block_steps выкл). Так сервер «рукопожатие есть, трафика нет» не берётся каждые 12 с. Обычный перебор его не пропускает. Выкл - без отмены.",
       'A check\'s answer (the handshake of the continuous or the background check) voided by a real failure: a server taken on such an answer (VPN-OWN-542 / 543) passed no traffic - its next check answers are not taken for this many seconds (300 -> 600 -> 1800 on repeats), whether or not the failure left a block (a suspect account, an unsynchronised clock, block_steps off). So a «handshake yes, traffic no» server is not taken every 12 s. The usual walk does not skip it. Off = no void.',
       switchable=True, unit='s'),
    # a12-107 (stand -106 29.11, again82 --bridge on: «not back on WG within 780 s» - the walked t1 answered with an isolated miss about
    # every minute, every miss restarted the unbroken answer window): isolated misses keep the window, two in a row / too many restart it
    _r('steady_miss', 'ping', 2, 'OWN-CHANNEL-SWITCH', 'ov_ctl.decide (ok_since: bridge way back, return_after, lane home, walk_fresh), settings steady_miss',
       'Одиночный пропуск пробы не рвёт отсчёт ответов туннеля (путь назад с моста bridge_confirm, возврат на основной return_after, возврат полосы домой, конец эпизода отказа): отсчёт начинается заново только при двух пропусках подряд или если пропусков больше этого числа среди последних 20 проб. Выкл (или 0) - любой пропуск начинает отсчёт заново. Проба модуля теряет одиночные ответы и на живом туннеле (стенд -106: пропуск каждые ~62 с, а ПК через тот же туннель без потерь): без этого правила трафик не возвращался с моста на исправный туннель WireGuard.',
       "A single lost probe does not break the count of a tunnel's answers (the way back from the bridge bridge_confirm, the return to the primary return_after, a lane's return home, the end of a failure episode): the count starts anew only on two misses in a row or when more than this many of the last 20 probes were lost. Off (or 0) = any miss starts the count anew. The module's probe loses single answers on a live tunnel too (stand -106: a miss every ~62 s while the LAN had no loss through the same tunnel): without this rule the traffic never came back from the bridge to a working WireGuard tunnel.",
       switchable=True, unit=''),
    _r('return_after', 'time', 120, 'OWN-RETURN-PRIMARY', 'ov_ctl return_after',
       'Возврат на основной канал - после 120 с его безотказной работы (только если возврат разрешён настройкой).',
       'The return to the primary - after 120 s of its answers (only when the setting allows a return).', unit='s'),
    _r('return_max', 'time', 960, 'OWN-RETURN-PRIMARY', 'ov_ctl return_max',
       'Предел удвоения задержки возврата при «мигающем» основном канале.', 'The cap of the doubled return delay of a flapping primary.', unit='s'),
    _r('return_flap', 'time', 120, 'OWN-RETURN-PRIMARY', 'ov_ctl return_flap',
       'Основной снова упал за 120 с после возврата = мигает (задержка возврата удваивается).',
       'The primary failed again within 120 s after a return = it flaps (the return delay doubles).', unit='s'),
    _r('return_reset', 'time', 1800, 'OWN-RETURN-PRIMARY', 'ov_ctl return_reset',
       '30 мин на основном возвращают обычную задержку возврата.', '30 min on the primary bring the usual return delay back.', unit='s'),
    _r('lane_return', 'time', {'stable': 900, 'normal': 300, 'fast': 120}, 'OWN-LANE-HOME', 'ov_lanes.CHAR_RETURN',
       'Возврат полосы домой по характеру: стабильный 15 мин, обычный 5 мин, быстрый 2 мин.',
       'The return of a lane home by its character: stable 15 min, normal 5 min, fast 2 min.', unit='s'),
    _r('round_pause', 'time', 0, 'OWN-ALL-DEAD', 'ov_ctl.gate (later=True), settings round_pause',
       'Когда перебраны ВСЕ серверы обоих протоколов (159, другой протокол мёртв или не может работать) - следующий круг идёт под Kill '
       'Switch; это правило - наименьший промежуток между его попытками (VPN-OWN-055 rule=round_pause). 0 (по умолчанию) = без '
       'отдельной паузы: темп = сама попытка (11 с без рукопожатия у WireGuard, на стенде ~23 с) + страж штурма и пауза аккаунта.',
       'When EVERY server of both protocols was tried (159, the other protocol dead or unable to run) - the next round runs under the '
       'Kill Switch; this rule is the least gap between its attempts (VPN-OWN-055 rule=round_pause). 0 (the default) = no pause of its '
       'own: the pace is the attempt itself (11 s without a handshake for WireGuard, ~23 s on the stand) + the storm guard and the account pause.',
       switchable=True, unit='s'),
    _r('all_dead_gl_after', 'time', 300, 'OWN-ALL-DEAD', 'ov_ctl all_dead_gl_after',
       'Не используется в этой версии: когда не работает ни один туннель, всегда действует kill switch (сеть без интернета, мимо VPN ничего не идёт). Правило оставлено только для настроек, сохранённых старыми версиями: там через 300 с без работающих туннелей управление отдавалось GL.',
       'Not used in this version: when no tunnel works, the kill switch always acts (the network stays offline, nothing goes past the VPN). The rule is kept only for settings saved by older versions: there, after 300 s with no working tunnel, control went back to GL.', unit='s'),
    # -- restore / heal -------------------------------------------------------------------------------------------------------------
    _r('gl_route_all', 'restore', 60, 'OWN-GL-PARTIAL', 'ov_plan.GL_ROUTE_ALL',
       'Возврат GL: через 60 с достаточно одного поднятого клиента GL (остальные - VPN-OWN-162).',
       'The return to GL: after 60 s one GL client up is enough (the rest - VPN-OWN-162).', unit='s'),
    _r('gl_lan_watch', 'restore', 300, 'OWN-GL-LAN-RAISE', 'ov_main.lan_watch_start / cmd_gl_lan_watch (a12-103), settings gl_lan_watch',
       'После возврата в GL (после удержания или прерванного возврата при загрузке) модуль ещё столько секунд следит за клиентами GL, через которые идут правила LAN, и бережно поднимает включённый, но не поднятый клиент (как при удержании); раньше заканчивает, когда все поднялись. 0 = выкл.',
       'After the return to GL (after the hold or an interrupted return at the boot) the module watches the GL clients that the LAN rules go through for this many seconds more and gently raises a client that is enabled but not up (like the hold); it ends earlier when all are up. 0 = off.', unit='s'),
    _r('enable_wait', 'restore', 600, 'OWN-ENABLE-WAIT-EXPIRED', 'ov_main.enable_wait (a12-86)',
       'Включение по кнопке владельца ждёт, пока GL закончит переключение (VPN-OWN-048), не дольше 600 с; затем VPN-OWN-311, режим не включён (владелец нажимает снова).',
       'An enable pressed by the owner waits until GL has finished switching (VPN-OWN-048), at most 600 s; then VPN-OWN-311, the mode stays off (the owner presses again).', unit='s'),
    _r('enable_wait_step', 'restore', 5, 'OWN-ENABLE-WAITING', 'ov_main.enable_wait (a12-86)',
       'Пока включение ждёт GL: проверка готовности раз в 5 с, замок модуля между проверками свободен.',
       'While the enable waits for GL: the gate is read every 5 s, the module lock is free between the reads.', unit='s'),
    _r('enable_wait_beat', 'restore', 40, 'OWN-ENABLE-WAITING', 'ov_main.enable_check (a12-86 Nano n86enable X2)',
       'Ожидающее включение живо, пока его фоновый процесс отмечается (раз в шаг ожидания под замком); отметка старше 40 с = процесс пропал: ожидание снимается, новое нажатие запускает включение заново.',
       'A waiting enable is alive while its background worker checks in (every wait step, under the lock); a mark older than 40 s = the worker is gone: the wait is cleared, a new press starts the enable again.', unit='s'),
    # a12-102 (owner 28.11 ~21:20): the enable tries the pair's OpenVPN member when every WireGuard member stayed silent
    _r('enable_ovpn_wait', 'restore', 300, 'OWN-ENABLE-OVPN', 'ov_main.enable_ovpn_wait (a12-102), settings enable_ovpn_wait',
       'Включение «Свой VPN»: если ни один сервер WireGuard пары не ответил, модуль всё равно берёт VPN у GL (kill switch стоит, напрямую ничего не выходит) и пробует OpenVPN пары по золотому правилу, не дольше 300 с; не подключился - управление возвращается GL (VPN-OWN-366). 0 = OpenVPN при включении не пробовать (включение отменяется сразу, VPN остаётся у GL).',
       "Enabling «Own VPN»: when no WireGuard server of the pair answered, the module still takes VPN over from GL (the kill switch stands, nothing goes out directly) and tries the pair's OpenVPN by the golden rule for at most 300 s; not connected - control goes back to GL (VPN-OWN-366). 0 = OpenVPN is not tried at the enable (the enable is cancelled at once, VPN stays with GL).", unit='s'),
    _r('enable_ovpn_hosts', 'restore', 4, 'OWN-ENABLE-OVPN', 'ov_main.enable_ovpn_wait (a12-102), settings enable_ovpn_hosts',
       'Сколько входов OpenVPN (отдельных хостов, с паузами аккаунта: не больше 6 входов за 10 минут) допускает это окно включения; после последнего входа ждётся его ответ. 0 = без предела, только время.',
       "How many OpenVPN logins (distinct hosts, with the account's pauses: at most 6 logins in 10 minutes) this enable window allows; the answer of the last login is awaited. 0 = no limit, the time only.", unit=''),
    _r('gl_watch', 'heal', 60, 'OWN-GL-RETAKEN', 'settings gl_watch',
       'Как часто проверять, не вернул ли GL себе отключённое (лечение).', 'How often to check whether GL took a taken item back.', unit='s'),
    _r('heal_backoff', 'heal', 1800, 'OWN-GL-RETAKEN', 'ov_plan.HEAL_MAX (gl_heal_wait)',
       'Повторное лечение одного и того же: пауза растёт вдвое до 30 мин. Выкл - лечить каждую проверку.',
       'Healing the same item again: the pause doubles up to 30 min. Off = heal at every check.',
       switchable=True, unit='s'),
    _r('netwd_freeze', 'heal', 20, 'OWN-NETWD-HANG', 'ov_netwd freeze',
       'Сетевой сторож (по умолчанию выключен): зависание сети 20 с = перезагрузка.', 'The network watchdog (off by default): 20 s frozen = reboot.', unit='s'),
    _r('netwd_min_uptime', 'heal', 300, 'OWN-NETWD-HANG', 'ov_netwd min_uptime',
       'Сторож не перезагружает раньше 5 мин после загрузки.', 'The watchdog never reboots within 5 min of a boot.', unit='s'),
    _r('netwd_max_chain', 'heal', 2, 'OWN-NETWD-HANG', 'ov_netwd max_chain',
       'Не больше 2 перезагрузок сторожа подряд.', 'At most 2 watchdog reboots in a row.', unit=''),
    _r('netwd_stable_uptime', 'heal', 1800, 'OWN-NETWD-HANG', 'ov_netwd stable_uptime',
       '30 мин без зависания обнуляют цепочку перезагрузок.', '30 min without a hang reset the reboot chain.', unit='s'),
    _r('netwd_gap', 'heal', 10, 'OWN-NETWD-HANG', 'ov_netwd.GAP',
       'Перерыв замеров больше 10 с перезапускает счёт зависания.', 'A sample gap over 10 s restarts the freeze timer.', unit='s'),
    # -- SAFETY: never switched off, never overridden ---------------------------------------------------------------------------------
    _r('kill_switch', 'safety', 0, 'OWN-ALL-DEAD', 'ov_ctl.decide (all_dead killswitch), ov_plan blackhole',
       'Kill Switch: когда не работает ничего, LAN заблокирован (никогда не идёт в интернет мимо VPN).',
       'Kill Switch: when nothing works the LAN is blocked (never to the internet around the VPN).', safety=True, unit=''),
    _r('no_leak', 'safety', 0, 'OWN-BOOT-KILLSWITCH', 'ov_plan (nft forward drop, blackhole metric), ov_kernel',
       'Нет утечки: трафик LAN и DNS идут только через туннели модуля (и во время перебора, и при смене).',
       'No leak: the LAN traffic and DNS go only through the module tunnels (in the walk and in a change too).', safety=True, unit=''),
    _r('plan_lock', 'safety', 60, 'OWN-GATE-BUSY', 'ov_main.lock',
       'Замок: один план за раз (демон, команда, сторож не меняют сеть одновременно).',
       'The lock: one plan at a time (the daemon, a command and the watchdog never change the network at once).', safety=True, unit='s'),
    _r('restore_rollback', 'safety', 120, 'OWN-RESTORE-ROLLED-BACK', 'ov_plan.GL_ROUTE_WAIT',
       'Возврат GL откатывается, если за 120 с GL не поднял ни одного клиента: LAN не уходит с туннелей модуля.',
       'The return to GL rolls back when GL brought no client up within 120 s: the LAN never leaves the module tunnels.',
       safety=True, unit='s'),
    _r('gate_confirm', 'safety', 3, 'OWN-GATE-BOARD', 'ov_main.GATE_CONFIRM / GATE_CONFIRM_GAP',
       'Проверка платы/прошивки/готовности: 3 подтверждённых отказа подряд = возврат GL (модель не обходит проверки).',
       'The board/firmware/readiness gate: 3 confirmed refusals in a row = the return to GL (never bypassed).', safety=True, unit=''),
]
BY_ID = {r['id']: r for r in RULES}
# a94 B6 (owner decision: behaviour follows the settings, but the owner is told): the rules that hold back the account's logins and server
# changes. Switching one of them (or the master switch) off is allowed and saved, and says VPN-OWN-326 (the provider may block the account).
ACCOUNT_GUARDS = ('storm', 'account_check', 'account_pause', 'session_budget', 'ovpn_auth_pause', 'ovpn_login_pace', 'ovpn_login_gap',
                  'ovpn_unclean_pause')
assert all(g in BY_ID for g in ACCOUNT_GUARDS)
# the walk order of the golden rule itself is not a rule that may be switched off: its refusal names this id
GOLDEN = 'golden_walk'


def ids():
    return [r['id'] for r in RULES]


def rule(rid):
    return BY_ID.get(rid)


def val(rid):
    """The default value of rule `rid` (a list / dict is copied: a caller never changes the table)."""
    v = BY_ID[rid]['value']
    if isinstance(v, list):
        return list(v)
    if isinstance(v, dict):
        return dict(v)
    return v


# a12-82 (Fable -81 L7, owner 26.11): the PURE controller's own default of a rule whose product default changed after the shared cases
# (tests/ov_cases_*.json) were built on the old one. The product always passes the rule's value (ov_main.SETTINGS -> CTL_KEYS); only a
# caller without settings (the shared cases, the simulators) gets this. fails_needed: product 2 (owner 02.12; 3 from 26.11), the controller library 2.
LIB = {'fails_needed': 2, 'wan_cold': 0, 'steady_miss': 0, 'outage_max': 0}  # a12-112: + outage_max (0 = off here)  # a12-102: the cold WAN window is a product setting (ov_main.SETTINGS); the shared cases run without it
# a12-107: steady_miss too (the product value 2 comes from ov_main.SETTINGS; the pure controller and the shared cases keep «any miss restarts»)


def lib(rid):
    """The pure controller's own default of rule `rid` (LIB, else the rule's value)."""
    return LIB[rid] if rid in LIB else val(rid)


# a12-98 (owner 28.11 13:35, review ARCH-96 AR-07: the same knob had the default 2 in the controllers and 0 in product_map): the ONE
# default of an account knob that is no stop rule. Every twin and every reader takes it from here (ov_main.SETTINGS, product_map, ov_ctl.CFG,
# ov_ovpn.CFG; the page's settings_table.js and the product inventory carry the same number - test_ov_core98 compares them).
#   sessions_others = the account's connections taken by other devices (UCI account_sessions_other): 2 (owner 28.11)
KNOBS = {'sessions_others': 2}


def knob(key):
    """a12-98 AR-07: the one default of an account knob (KNOBS)."""
    return KNOBS[key]


def conf(settings):
    """-> {'master': 'on'|'off', 'rules': {id: bool}} from settings / a cfg ({'stops': {...}}) or the 'stops' value itself."""
    s = settings if isinstance(settings, dict) else {}
    x = s.get('stops') if isinstance(s.get('stops'), dict) else (s if 'master' in s or 'rules' in s else {})
    master = 'off' if x.get('master') in ('off', False) else 'on'
    rules = {}
    if isinstance(x.get('rules'), dict):
        for k, v in x['rules'].items():
            if k in BY_ID and isinstance(v, bool):
                rules[k] = v
    return {'master': master, 'rules': rules}


def active(rid, cfg=None):
    """Is rule `rid` in force? Safety / not switchable: always. Otherwise the per-rule flag, else the master switch."""
    r = BY_ID.get(rid)
    if r is None:
        raise KeyError(rid)
    if r['safety'] or not r['switchable']:
        return True
    c = conf(cfg)
    if rid in c['rules']:
        return c['rules'][rid]
    return c['master'] == 'on'


def event(rid, how, extra=None):
    """The log/status record of a stop decision: {'code', 'rule', 'how', ...}. how 'golden' -> VPN-OWN-165, 'off' -> VPN-OWN-166,
    'stop' / 'safety' -> the rule's own code."""
    r = BY_ID.get(rid)
    if how == 'golden':
        key = 'OWN-STOP-OVERRIDE'
    elif how == 'off':
        key = 'OWN-STOP-OFF'
    else:
        key = r['code'] if r is not None else 'OWN-STOP-OVERRIDE'
    out = {'code': ov_codes.code(key), 'rule': rid, 'how': how}
    if isinstance(extra, dict):
        for k, v in extra.items():
            if k not in out and v is not None:
                out[k] = v
    return out


def decide(rid, ctx=None, cfg=None):
    """The rule `rid` WOULD refuse now -> (allowed, rid, wait_s, how). ctx {'untried': True = an untried candidate of the current
    protocol remains (the golden rule), 'wait': s (the rule's own retry time, returned on a refusal), 'ev': list (an override /
    off record is appended), 'extra': fields for that record}."""
    x = ctx if isinstance(ctx, dict) else {}
    r = BY_ID.get(rid)
    if r is None:
        raise KeyError(rid)
    wait = x.get('wait')
    how = None
    if r['safety']:
        return False, rid, wait, 'safety'
    if not active(rid, cfg):
        how = 'off'
    elif x.get('untried') is True and not r['golden_exempt']:
        how = 'golden'
    if how is None:
        return False, rid, wait, 'stop'
    if isinstance(x.get('ev'), list):
        x['ev'].append(event(rid, how, x.get('extra')))
    return True, rid, None, how


def may_try(ctx, cfg=None):
    """The account guards before a server attempt (pair and lane, WireGuard and OpenVPN) -> (allowed, rule id | None, wait_s).
    ctx: {'untried': bool, 'now': t, 'suspect_until': t | None (VPN-OWN-095 pause), 'storm_until': t | None (the storm guard is
    full until then), 'session_over': bool (one more session would exceed the budget), 'ev': list, 'extra': {...}}."""
    x = ctx if isinstance(ctx, dict) else {}
    now = x.get('now')
    checks = []
    if isinstance(x.get('suspect_until'), (int, float)) and (now is None or now < x['suspect_until']):
        checks.append(('account_pause', x['suspect_until']))
    if isinstance(x.get('storm_until'), (int, float)):
        checks.append(('storm', x['storm_until']))
    if x.get('session_over') is True:
        checks.append(('session_budget', None))
    for rid, wait in checks:
        sub = {'untried': x.get('untried') is True, 'wait': wait, 'ev': x.get('ev'), 'extra': x.get('extra')}
        ok, _r2, w, _how = decide(rid, sub, cfg)
        if not ok:
            return False, rid, w
    return True, None, None


def may_switch_protocol(ctx):
    """The pair (or a lane) may move to its member of the other protocol only when NO server of the current protocol is untried
    (the golden rule itself - never switched off). ctx {'untried_left': n}."""
    x = ctx if isinstance(ctx, dict) else {}
    n = x.get('untried_left')
    if isinstance(n, (int, float)) and not isinstance(n, bool) and n > 0:
        return False, GOLDEN, None
    return True, None, None


def may_pause(ctx, cfg=None):
    """May the key/account check (VPN-OWN-094) open after `run` silent servers in a row? Never while an untried server of the
    channel is left (the golden rule overrides the rule), never when the rule is off. ctx {'untried_left', 'run', 'check_after'}."""
    x = ctx if isinstance(ctx, dict) else {}
    need = x.get('check_after') if isinstance(x.get('check_after'), (int, float)) else val('account_check')
    if not isinstance(x.get('run'), (int, float)) or x['run'] < need:
        return False, None, None
    if not active('account_check', cfg):
        return False, 'account_check', None
    n = x.get('untried_left')
    if isinstance(n, (int, float)) and not isinstance(n, bool) and n > 0:
        return False, 'account_check', None
    return True, 'account_check', None


def next_wait(rid, n, cfg=None, steps=None):
    """The n-th (1-based) step of backoff rule `rid` (steps = the user's list; the last step repeats); an inactive rule -> 0."""
    if not active(rid, cfg):
        return 0
    st = steps if isinstance(steps, list) and steps else val(rid)
    if not isinstance(st, list):
        return st
    i = max(1, int(n)) - 1
    return st[min(i, len(st) - 1)]


def summary(cfg=None):
    """-> {'master', 'off': [switchable rule ids not in force], 'on': [switchable ids in force], 'rules': n, 'safety': [ids]}."""
    c = conf(cfg)
    off = [r['id'] for r in RULES if r['switchable'] and not r['safety'] and not active(r['id'], cfg)]
    on = [r['id'] for r in RULES if r['switchable'] and not r['safety'] and active(r['id'], cfg)]
    return {'master': c['master'], 'off': off, 'on': on, 'rules': len(RULES),
            'safety': [r['id'] for r in RULES if r['safety']]}


def switchable():
    """The ids the master switch / the per-rule flags act on (the experiment matrix toggles these through the settings)."""
    return [r['id'] for r in RULES if r['switchable'] and not r['safety']]


if __name__ == '__main__':  # the matrix driver reads the switchable rules: python3 ov_stops.py --switchable
    import sys
    if sys.argv[1:2] == ['--switchable']:
        print('\n'.join(switchable()))
    else:
        import json
        print(json.dumps(RULES, ensure_ascii=False, indent=1))
