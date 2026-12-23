# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a12-108 tg (owner 29.11.2026 22:00 «Почему тут нет данных по времени включения инета? Это нужно сделать.»; 22:05 «Главное в статистике:
когда поднялся канал, какой и за сколько + информация по ошибкам»; 22:23 three layouts A «Компактный» / B «Лампы и блоки» / D «Хронология»,
the owner's setting telegram_layout): the «Own VPN» part of the Telegram messages. Lua twin: lua/tg_own.lua (the same constants, texts and
decisions; shared cases router/tests/tg_own_cases.json written by router/tests/gen_tg_own_cases.py).

Only files the module already keeps are read (one data core, owner 29.11 13:48; a13-137 F13: every verdict - fresh, the carriers, their lamps,
RTT / loss - from the page's core state <ram>/core-state.json and its own freshness bound): the module's published snapshot <ram>/core.json ('bt' = the
boot timeline of this boot, ov_boottl; 'q' = the probe RTT / loss of every tunnel; 'channels' = the carriers now; 'synced' = the clock), the
transition statistics <ram>/transitions.json (else the flash copy), the transition journal on flash <conf>/trans-log.json (the transitions a
power cut interrupted), the module's journal <ram>/events.log(.1) (the codes) and its code table (/usr/lib/homensai-ov/lua/ov_codes.lua: the
key and the class of every VPN-OWN code), the names from <conf>/model.json, <ram>/ovpn.json, the country names from places.json and the
board name. No command, no network, never raises.

  notice_lines(read, d, lang, layout, line, code_key, extra)   the power-cut / boot notice body (owner order: every channel - when, which,
                                                                how fast after the power-on; then the codes; then the rest)
  report_lines(read, d, lang, layout, line, minutes)           the «Own VPN» section of the periodic report (instead of the GL channels)
  waits(read, d, item) / timeline_item(item, d)                which notices carry the timeline and when one of this boot waits
d = {'now': wall s, 'up': uptime s, 'boot': kernel boot id, 'tz': local offset s, 'kind': boot_cause kind or None, 'internet': True |
False | None}; line(key, lang) -> «VPN-OWN-NNN (005-015-NNN) OWN-KEY — title» (errdb.code_line). Every unknown value is said as «нет данных»
(with its reason where there is room), never dropped. Times are local (now + tz) and formatted here: the twins are byte-equal."""
import json
import math
import re

import tg_mode

CONF, RAM = tg_mode.CONF, tg_mode.RAM
CODES_LUA = '/usr/lib/homensai-ov/lua/ov_codes.lua'
PLACES = '/usr/lib/homensai-vpn/places.json'
BOARD = '/tmp/sysinfo/board_name'
LAYOUTS = ('compact', 'lamps', 'timeline')
RECENT = 50  # a13-152: how many transitions the recorder keeps (ov_trans)
CORE_FRESH = 30  # s: an older snapshot is not the current state (the daemon does not run)
# a13-137 F13 (review N-3, owner rule «one core state for every reading»): the verdicts (fresh, carriers, their lamps) come from the
# page's own core state <ram>/core-state.json (ov_state.build) with ITS freshness bound meta.stale_after_s (= ov_state.stale_after_s);
# core.json stays only for the boot timeline 'bt' and the clock 'synced' (history, no verdict)
STATE_FILE = '/core-state.json'
BOOT_WAIT = 600  # s of uptime: a timeline notice of this boot waits at most this long for the internet milestone
WINDOW = 600  # = ov_boottl.WINDOW: a daemon first started later than this after the power-on is no boot
ERR_SHOW = 6
TRANS_SHOW = 8
NO_GAP = ('bridge-back', 'return-primary')  # = ov_trans.NO_GAP: the traffic flowed during these
TIMELINE = ('power-cut', 'boot', 'gl-hold', 'gl-hold-end', 'auto-return')
KINDS = ('power-cut', 'reboot', 'crash')
_EV = re.compile(r'^(\d+(?:\.\d+)?) (VPN-OWN-\d{3})(?: |$)')
_ROW = re.compile(r'\{"(VPN-OWN-\d{3})","(OWN-[A-Z0-9-]+)","([a-z]+)"')
_BOOT = re.compile(r'[A-Za-z0-9-]{1,64}\Z')
_BOARD = re.compile(r'[a-z0-9-]+,([a-z0-9-]{2,24})\s*\Z')
PS = {'wg': 'WG', 'ovpn': 'OVPN'}
PL = {'wg': 'WireGuard', 'ovpn': 'OpenVPN'}
SEV = {'perm': 0, 'temp': 1}
LAMP = {'g': '🟢', 'y': '🟡', 'r': '🔴'}
MARK = {'g': '✅', 'y': '⚠', 'r': '❌'}
# [en, ru]
T = {
    'own': ('Own VPN', 'Свой VPN'),
    'ev': {'power-cut': ('⚡', 'Power was lost', 'Питание пропадало'), 'reboot': ('🔄', 'Reboot', 'Перезагрузка'),
           'crash': ('⚠', 'Crash and reboot', 'Сбой и перезагрузка'), None: ('⚡', 'The router booted', 'Роутер загрузился')},
    'pair': ('Main VPN', 'Основной VPN'), 'lane': ('Line %s', 'Линия %s'), 'pair_d': ('main VPN', 'основной VPN'),
    'nodata': ('no data', 'нет данных'), 'noclock': ('no data (clock not synchronised)', 'нет данных (часы не сверены)'),
    'on': ('%s → %s power on', '%s → %s включено'),
    'in_s': ('%s · in %s', '%s · за %s'), 'not_up': ('not up yet', 'ещё не поднялась'),
    'no_bt': ('no data — «Own VPN» published no timeline of this boot', 'нет данных — «Свой VPN» не публиковал хронологию этой загрузки'),
    'late': ('no data — «Own VPN» was started %s after the power-on, not by the boot',
             'нет данных — «Свой VPN» запущен через %s после включения, не загрузкой'),
    'gap': ('🌐 Without internet: %s', '🌐 Без интернета: %s'),
    'upto': ('up to %s', 'до %s'),
    'atleast': ('at least %s (no sign of life before the cut)', 'не меньше %s (нет признака жизни до обрыва)'),
    'atleast_c': ('at least %s (the clock is not synchronised)', 'не меньше %s (часы не сверены)'),
    'gap_none': ('no data — the internet through the VPN is not confirmed yet', 'нет данных — интернет через VPN ещё не подтверждён'),
    'errs': ('⚠ Errors', '⚠ Ошибки'), 'errs_p': ('⚠ Errors in the period', '⚠ Ошибки за период'),
    'no_errs': ('✅ No errors', '✅ Ошибок нет'), 'no_errs_p': ('✅ No errors in the period', '✅ Ошибок за период нет'),
    'since_j': (' (the journal holds them since %s)', ' (журнал хранит их с %s)'),
    'more': ('… and %d more codes (the journal on the page)', '… и ещё кодов: %d (журнал на странице)'),
    'inet': {True: ('internet up', 'интернет есть'), False: ('no internet', 'интернета нет'), None: ('internet: no data', 'интернет: нет данных')},
    'sec_ch': ('━━━━━ Channels ━━━━━', '━━━━━ Каналы ━━━━━'), 'sec_err': ('━━━━━ Errors ━━━━━', '━━━━━ Ошибки ━━━━━'),
    'sec_sum': ('━━━━━ Summary ━━━━━', '━━━━━ Итог ━━━━━'), 'none': ('none', 'нет'),
    'up_b': ('up %s · in %s', 'поднялся %s · за %s'), 'not_up_b': ('not up yet', 'ещё не поднялся'),
    'foot': ('Without internet %s · power %s', 'Без интернета %s · питание %s'),
    'router': ('Router', 'Роутер'), 'tl': ('⚡ %s · Own VPN · timeline', '⚡ %s · Свой VPN · хронология'),
    'd_alive': ('last sign of life', 'последний признак жизни'), 'd_alive_none': ('last sign of life: no data', 'последний признак жизни: нет данных'),
    'd_nonet': (' (no internet already)', ' (интернета уже не было)'),
    'd_power': ('power back', 'питание вернулось'), 'd_tun': ('«Own VPN» tunnels up', 'туннели «Свой VPN» подняты'),
    'd_net': ('🌐 internet through the VPN', '🌐 интернет через VPN'), 'in': ('in %s', 'за %s'),
    'd_total': ('Total: without internet %s', 'Итог: без интернета %s'),
    'quiet': ('the whole period without a transition', 'весь период без переходов'),
    'since': ('since %s', 'с %s'), 'boot_how': ('power-on, in %s', 'включение питания, за %s'),
    'kind_in': ('%s in %s', '%s за %s'), 'q': (' · %s · loss %s', ' · %s · потери %s'), 'ms': ('%d ms', '%d мс'),
    'uptime': ('🌐 Internet (main VPN): %s · outages: %d', '🌐 Интернет (основной VPN): %s · отключений: %d'),
    'uptime_b': ('Internet (main VPN) %s · outages %d', 'Интернет (основной VPN) %s · отключений %d'),
    'gaps': (' · %s in total · the longest %s', ' · всего %s · самое долгое %s'),
    'part': (' · counted for %s only', ' · данные только за %s'),
    'no_wall': (' · not counted (no time): %d', ' · не учтено (нет времени): %d'),
    'off_unk': (' · the time without power is unknown', ' · время без питания неизвестно'),
    'tr': ('🔀 Transitions (%d):', '🔀 Переходы (%d):'), 'tr_b': ('Transitions (%d):', 'Переходы (%d):'),
    'tr_none': ('🔀 No transitions', '🔀 Переходов нет'),
    'cut': ('cut by a power loss (%s)', 'прерван отключением питания (%s)'),
    'boot_row': ('power-on: without internet %s', 'включение питания: без интернета %s'),
    'now': ('📶 Now: %s', '📶 Сейчас: %s'),
    'd_sum': ('Total: internet (main VPN) %s · outages %d', 'Итог: интернет (основной VPN) %s · отключений %d'),
    'stale': ('no data — the module does not answer (its last data came %s ago)',
              'нет данных — модуль не отвечает (последние данные были %s назад)'),
    'nocore': ('no data — the module published no state in this boot', 'нет данных — модуль не публиковал состояние в этой загрузке'),
    'tk': {'server-change': ('server change', 'смена сервера'), 'protocol-change': ('protocol switch', 'смена протокола'),
           'bridge-start': ('bridge on', 'мост включён'), 'bridge-back': ('back from the bridge', 'возврат с моста'),
           'bridge-end': ('bridge: nobody answered', 'мост: никто не ответил'), 'return-primary': ('back to the primary', 'возврат на основной'),
           'walk-exhausted': ('no server answered', 'ни один сервер не ответил'), 'recovered': ('recovered on the same server', 'восстановился сам'),
           'switch': ('a switch', 'переход'), 'server': ("your server change", "ваша смена сервера"),
           None: ('transition', 'переход')},
}
_CODES = {}


def _i(lang):
    return 1 if lang == 'ru' else 0


def t(key, lang):
    return T[key][_i(lang)]


def layout_of(v):
    return v if v in LAYOUTS else 'compact'


def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v else None


def _int(v):
    v = _num(v)
    return int(math.floor(v)) if v is not None else None


def _dict(v):
    return v if isinstance(v, dict) else None


def _list(v):
    return v if isinstance(v, list) else []


def _text(read, path):
    try:
        x = read(path)
        if isinstance(x, bytes):
            x = x.decode('utf-8', 'replace')
        return x if isinstance(x, str) else None
    except Exception:  # noqa: BLE001
        return None


def _json(read, path):
    x = _text(read, path)
    try:
        return json.loads(x) if x else None
    except ValueError:
        return None


# -- formatting (the twins byte-equal: no locale, no strftime) ------------------------------------------------------------------------
def _civil(z):
    z += 719468
    era = (z if z >= 0 else z - 146096) // 146097
    doe = z - era * 146097
    yoe = (doe - doe // 1460 + doe // 36524 - doe // 146096) // 365
    doy = doe - (365 * yoe + yoe // 4 - yoe // 100)
    mp = (5 * doy + 2) // 153
    return (mp + 3 if mp < 10 else mp - 9), doy - (153 * mp + 2) // 5 + 1


def hms(x, d, short=False):
    """local «HH:MM:SS» («HH:MM» short) of the wall time x; «DD.MM » in front when it is another day than now."""
    x, tz, now = int(math.floor(x)), int(d.get('tz') or 0), int(math.floor(d['now']))
    loc = x + tz
    day, sod = loc // 86400, loc % 86400
    s = '%02d:%02d' % (sod // 3600, sod % 3600 // 60) if short else '%02d:%02d:%02d' % (sod // 3600, sod % 3600 // 60, sod % 60)
    if day != (now + tz) // 86400:
        m, dd = _civil(day)
        s = '%02d.%02d %s' % (dd, m, s)
    return s


def dur(sec, lang, short=False):
    """«1 мин 52 с» / «1 min 52 s» (short: «1 м 52 с» / «1 m 52 s»); «N ч M мин» from an hour."""
    sec = max(0, int(sec))
    ru = lang == 'ru'
    s_, m_, h_ = ('с' if ru else 's'), ('м' if ru else 'm') if short else ('мин' if ru else 'min'), ('ч' if ru else 'h')
    if sec < 60:
        return '%d %s' % (sec, s_)
    if sec < 3600:
        return '%d %s %d %s' % (sec // 60, m_, sec % 60, s_)
    return '%d %s %d %s' % (sec // 3600, h_, sec % 3600 // 60, m_)


def dsec(ds, lang, short=False):
    """tenths of a second: «12,4 с» / «12.4 s» below a minute, else dur."""
    ds = max(0, int(ds))
    if ds < 600:
        return '%d%s%d %s' % (ds // 10, ',' if lang == 'ru' else '.', ds % 10, 'с' if lang == 'ru' else 's')
    return dur(ds // 10, lang, short)


def pct(pm, lang):
    if pm >= 1000:
        return '100 %'
    return '%d%s%d %%' % (pm // 10, ',' if lang == 'ru' else '.', pm % 10)


def split_line(text):
    """«VPN-OWN-380 (005-015-380) OWN-KEY — title» -> («VPN-OWN-380 (005-015-380)», «title»); a bare code -> (code, '')."""
    head, _, title = text.partition(' — ')
    parts = head.split(' ')
    if len(parts) >= 2 and parts[1].startswith('('):
        head = parts[0] + ' ' + parts[1]
    return head, title


# -- the data -----------------------------------------------------------------------------------------------------------------------
def codes(read):
    text = _text(read, CODES_LUA)
    if text is None:
        return {}
    k = len(text)
    if k not in _CODES:
        _CODES.clear()
        _CODES[k] = {m.group(1): (m.group(2), m.group(3)) for m in _ROW.finditer(text)}
    return _CODES[k]


def events(read):
    out = []
    for name in ('events.log.1', 'events.log'):
        text = _text(read, RAM + '/' + name)
        for ln in (text or '').split('\n'):
            m = _EV.match(ln)
            if m:
                out.append((float(m.group(1)), m.group(2)))
    return out


def host(read):
    m = _BOARD.match(_text(read, BOARD) or '')
    return m.group(1).upper() if m else None


def state(read, d):
    boot = d.get('boot') if isinstance(d.get('boot'), str) and _BOOT.match(d['boot']) else None
    up = _num(d.get('up'))
    core = _dict(_json(read, RAM + '/core.json'))
    if core is not None and (boot is None or core.get('boot') != boot):
        core = None
    bt = _dict(core.get('bt')) if core is not None else None
    if bt is not None and (bt.get('b') != boot or _int(bt.get('start')) is None):
        bt = None
    bw = int(math.floor(d['now'] - up)) if core is not None and core.get('synced') is True and up is not None else None
    cs = _dict(_json(read, RAM + STATE_FILE))
    cm = _dict(cs.get('meta')) if cs is not None else None
    if cm is None or boot is None or cm.get('boot') != boot or _num(cm.get('up')) is None:
        cs = cm = None
    lim = _num(cm.get('stale_after_s')) if cm is not None else None
    fresh = cs is not None and up is not None and -5 <= up - cm['up'] <= (lim if lim is not None else CORE_FRESH)
    if fresh and cm.get('source') != 'rpc' and daemon_gone(read):
        fresh = False  # a13-137 R2-7 (Codex 6.3 re-review №7): the rpc's rule - a daemon state is never fresh without the daemon
    trans = _dict(_json(read, RAM + '/transitions.json')) or _dict(_json(read, CONF + '/transitions.json')) or {}
    tlog = _dict(_json(read, CONF + '/trans-log.json')) or {}
    places = _dict((_dict(_json(read, PLACES)) or {}).get('countries')) or {}
    lives = live(cs)
    return {'core': core, 'cs': cs, 'lives': lives, 'live': {c['id']: c for c in lives}, 'fresh': fresh, 'bt': bt, 'bw': bw, 'up': up, 'model': _dict(_json(read, CONF + '/model.json')) or {},
            'ovpn': _dict(_json(read, RAM + '/ovpn.json')) or {}, 'places': places, 'host': host(read),
            'recent': [r for r in _list(trans.get('recent')) if isinstance(r, dict)],
            'cuts': [r for r in _list(tlog.get('done')) if isinstance(r, dict) and r.get('i') == 1 and r.get('k') == 'switch'],
            'ev': events(read), 'codes': codes(read)}


def daemon_gone(read):
    """a13-137 R2-7: the daemon that wrote the core state is known gone - its pid file names a process that is not a module daemon
    (ov_main daemon_alive: the cmdline names ov_main and daemon). No / a broken pid file = gone (R3-7: the rpc's rule)."""
    pid = _json(read, RAM + '/daemon.pid')
    if not isinstance(pid, int) or isinstance(pid, bool):
        return True  # R3-7 (Codex 6.3 r3 №7): a missing / broken pid file is gone too - exactly the rpc's rule (daemon_alive(None) False)
    cmd = _text(read, '/proc/%d/cmdline' % pid)
    return not (isinstance(cmd, str) and 'ov_main' in cmd and 'daemon' in cmd)


def live(cs):
    """a13-137 F13: the carriers now by the core state -> [{id, carrier, server, state, rtt, loss}] (the pair first, then every lane)"""
    out = []
    if cs is None:
        return out
    pair = _dict(cs.get('pair'))
    if pair is not None and isinstance(pair.get('channel'), str):
        c = _dict(pair.get('carrier')) or {}
        out.append(_live_row(pair['channel'], c.get('tunnel'), c.get('server'), c.get('state'), c.get('facts')))
    for ln in _list(cs.get('lanes')):
        if isinstance(ln, dict) and isinstance(ln.get('id'), str):
            v = _dict(ln.get('via')) or {}
            out.append(_live_row(ln['id'], v.get('tunnel'), v.get('server'), ln.get('state'), ln.get('facts')))
    return out


def _live_row(cid, tid, sid, state, facts):
    f = _dict((_dict(facts) or {}).get('tunnel')) or {}
    ms, loss = _num(f.get('ms')), _num(f.get('loss'))
    return {'id': cid, 'carrier': tid if isinstance(tid, str) else None, 'server': sid if isinstance(sid, str) else None,
            'state': state if isinstance(state, str) else None,
            'rtt': int(math.floor(ms + 0.5)) if ms is not None else None, 'loss': int(math.floor(loss + 0.5)) if loss is not None else None}


def _by(items, key, value):
    for x in _list(items):
        if isinstance(x, dict) and x.get(key) == value:
            return x
    return None


def proto(s, tid, p=None):
    if p in PS:
        return p
    if tid is not None and _by(s['model'].get('tunnels'), 'id', tid) is not None:
        return 'wg'
    if tid is not None and _by(s['model'].get('openvpn'), 'id', tid) is not None:
        return 'ovpn'
    return None


def server(s, tid, sid, p=None):
    """-> (short name | None, country code | None) of server sid of tunnel tid (an OpenVPN member without sid: the executor's host)."""
    p = proto(s, tid, p)
    rec, hostname = None, None
    if p == 'ovpn':
        e = _by(s['model'].get('openvpn'), 'id', tid)
        rec = _by(e.get('servers'), 'id', sid) if e is not None and sid is not None else None
        if rec is None and sid is None:
            o = _dict(s['ovpn'].get(tid)) if isinstance(tid, str) else None
            hostname = o.get('host') if o is not None else None
            if e is not None and isinstance(hostname, str):
                rec = _by(e.get('servers'), 'host', hostname)
    elif sid is not None:
        rec = _by(s['model'].get('servers'), 'id', sid)
    rec = rec or {}
    name = tg_mode.clean(rec.get('name')) or tg_mode.clean(rec.get('host')) or tg_mode.clean(hostname) or tg_mode.clean(sid)
    if name and '.' in name and not re.match(r'^[0-9.]+$', name):
        name = name.split('.')[0] or name
    cc = rec.get('country').upper() if isinstance(rec.get('country'), str) and re.match(r'^[A-Za-z]{2}$', rec['country']) else None
    return name, cc


def country(s, cc, lang):
    x = s['places'].get(cc.lower()) if cc else None
    if isinstance(x, list) and len(x) == 2 and all(isinstance(v, str) for v in x):
        return tg_mode.clean(x[0]) if lang != 'ru' else x[1]
    return cc


def label(s, cid, lang, tl=False):
    c = _by(s['model'].get('channels'), 'id', cid)
    if c is not None and c.get('role') == 'pair':
        return t('pair_d' if tl else 'pair', lang)
    tg = _dict(c.get('targets')) if c is not None else None
    name = (tg_mode.clean(c.get('label')) if c is not None else None) or (tg_mode.clean(tg.get('set')) if tg is not None else None) \
        or tg_mode.clean(cid) or '?'
    return name if tl else t('lane', lang) % name


def chan_order(s):
    out = [(c['id'], 'pair' if c.get('role') == 'pair' else 'lane') for c in _list(s['model'].get('channels'))
           if isinstance(c, dict) and isinstance(c.get('id'), str) and c.get('enabled') is not False]
    return [x for x in out if x[1] == 'pair'] + [x for x in out if x[1] != 'pair']


def short_which(s, tid, sid, p):
    """«WG de1538 DE» (unknown parts left out; nothing known = «нет данных» is added by the caller)."""
    p = proto(s, tid, p)
    name, cc = server(s, tid, sid, p)
    return ' '.join(x for x in (PS.get(p), name, cc) if x)


def quality(s, cid):
    """-> (lamp, rtt | None, loss | None) of a carrier by the core state's verdict (a13-137 F13: the page's verdict, not a lamp of its own):
    alive = g; checking / waiting for the sites / not checked yet / paused = y;
    dead / no data = r."""
    x = {}
    for c in s['lives']:  # a13-137 R2-6 (Codex 6.3 re-review №6): the row of THIS channel (a lane through the pair's tunnel has its own)
        if cid is not None and c['id'] == cid:
            x = c
            break
    rtt, loss, st = x.get('rtt'), x.get('loss'), x.get('state')
    if st == 'alive':
        lamp = 'g'  # a13-152: the core's verdict alone; its own limits (20 %, 300 ms) made it amber where the page is green
    elif st in ('checking', 'wait_sites', 'unchecked', 'paused'):
        lamp = 'y'
    else:
        lamp = 'r'
    return lamp, rtt, loss


def errors(s, lo, hi):
    """the perm / temp codes of the journal between the uptimes lo and hi -> ([{code, key, sev, n, first, last}] most important first:
    perm, then temp, then by count and the last time), the first uptime the journal holds."""
    seen, first = {}, None
    for u, code in s['ev']:
        first = u if first is None or u < first else first
        row = s['codes'].get(code)
        if row is None or row[1] not in SEV or u < lo or u > hi:
            continue
        e = seen.get(code)
        if e is None:
            seen[code] = {'code': code, 'key': row[0], 'sev': row[1], 'n': 1, 'first': u, 'last': u}
        else:
            e['n'] += 1
            e['last'] = max(e['last'], u)
            e['first'] = min(e['first'], u)
    out = sorted(seen.values(), key=lambda e: (SEV[e['sev']], -e['n'], -e['last'], e['code']))
    return out, first


def boot_total(s):
    """-> (total s | None, off s | None, exact) of the boot's time without internet; exact = the time without power is known (an upper bound:
    the alive stamp is written every 10 minutes)."""
    bt = s['bt']
    net = _int(bt.get('net')) if bt is not None and bt['start'] <= WINDOW else None
    if net is None:
        return None, None, False
    prev = _dict(bt.get('prev'))
    if prev is not None and s['bw'] is not None and _int(prev.get('w')) is not None and s['bw'] >= prev['w']:
        off = s['bw'] - prev['w']
        return off + net, off, True
    return net, None, False


def _at(s, d, u, short=False):
    return hms(s['bw'] + u, d, short) if s['bw'] is not None and u is not None else None


def _gap_text(s, lang, short):
    total, _off, exact = boot_total(s)
    if total is None:
        return t('gap_none', lang)
    if exact:
        return t('upto', lang) % dur(total, lang, short)
    prev = _dict(s['bt'].get('prev')) if s['bt'] is not None else None
    return t('atleast_c' if prev is not None and s['bw'] is None else 'atleast', lang) % dur(total, lang, short)


def _err_rows(s, d, lang, line, errs, layout):
    out = []
    for e in errs[:ERR_SHOW]:
        head, title = split_line(line(e['key'], lang))
        title = title or e['key']
        when = _at(s, d, e['last'], True) or '+' + dur(e['last'], lang, True)
        if layout == 'lamps':
            out += ['%s %s' % (LAMP['r' if e['sev'] == 'perm' else 'y'], head), '%s · %d× · %s' % (title, e['n'], when)]
        else:
            out += [head, '%s — %d×' % (title, e['n'])]
    if len(errs) > ERR_SHOW:
        out.append(t('more', lang) % (len(errs) - ERR_SHOW))
    return out


def _code_head(errs, code_key, line, lang):
    """the notice's own code line when its code is not in the codes list (every notice names its code, owner rule 18.11)."""
    if not code_key or any(e['key'] == code_key for e in errs):
        return []
    head, title = split_line(line(code_key, lang))
    return [head + (' — ' + title if title else '')]


# -- the notice ---------------------------------------------------------------------------------------------------------------------
def notice_lines(read, d, lang, layout, line, code_key=None, extra=()):
    try:
        return _notice(state(read, d), d, lang, layout_of(layout), line, code_key, list(extra))
    except Exception:  # noqa: BLE001 - the notice itself never fails on its timeline
        return list(extra)


def _chan_rows(s):
    """[(id, role, rec | None)] of the channels with their first answer in this boot."""
    ch = _dict(s['bt'].get('ch')) or {}
    order = chan_order(s) or [(k, (_dict(ch[k]) or {}).get('r') or 'lane') for k in sorted(ch)]
    return [(cid, role, _dict(ch.get(cid)) if _int((_dict(ch.get(cid)) or {}).get('u')) is not None else None) for cid, role in order]


def _notice(s, d, lang, layout, line, code_key, extra):
    i = _i(lang)
    ev = T['ev'].get(d.get('kind') if d.get('kind') in KINDS else None)
    bt = s['bt']
    prev = _dict(bt.get('prev')) if bt is not None else None
    alive = hms(prev['w'], d) if prev is not None and _int(prev.get('w')) is not None else t('nodata', lang)
    power = hms(s['bw'], d) if s['bw'] is not None else t('noclock', lang)
    errs, _first = errors(s, 0, s['up'] if s['up'] is not None else 0)
    bad = None
    if bt is None:
        bad = t('no_bt', lang)
    elif bt['start'] > WINDOW:
        bad = t('late', lang) % dur(bt['start'], lang)
    rows = _chan_rows(s) if bad is None else []
    hostname = s['host'] or t('router', lang)
    out = []
    if layout == 'compact':
        out += ['%s %s · %s' % (ev[0], ev[1 + i], t('own', lang)), t('on', lang) % (alive, power)]
        out += _code_head(errs, code_key, line, lang)
        if bad is not None:
            out.append('❔ ' + bad)
        for cid, role, r in rows:
            if r is None:
                out += ['%s %s' % (MARK['r'], label(s, cid, lang)), t('not_up', lang)]
                continue
            which = short_which(s, r.get('t'), r.get('s'), r.get('p')) or t('nodata', lang)
            out += ['%s %s · %s' % (MARK['g'], label(s, cid, lang), which),
                    t('in_s', lang) % (_at(s, d, r['u']) or t('noclock', lang), dur(r['u'], lang, True))]
        out.append(t('gap', lang) % _gap_text(s, lang, True))
        out += ([t('errs', lang)] + _err_rows(s, d, lang, line, errs, layout)) if errs else [t('no_errs', lang)]
        return out + extra
    if layout == 'lamps':
        net = d.get('internet') if d.get('internet') in (True, False) else None
        out += ['%s %s · %s · %s' % (LAMP['g' if net is True else 'r' if net is False else 'y'], hostname, t('own', lang),
                                     T['inet'][net][i]),
                '%s %s: %s' % (ev[0], ev[1 + i], t('on', lang) % (alive, power))]
        out += _code_head(errs, code_key, line, lang)
        out.append(t('sec_ch', lang))
        if bad is not None:
            out.append('❔ ' + bad)
        for cid, role, r in rows:
            c = _by(s['model'].get('channels'), 'id', cid) or {}
            tid = r.get('t') if r is not None else c.get('active')
            p = proto(s, tid, r.get('p') if r is not None else None)
            name, cc = server(s, tid, r.get('s') if r is not None else None, p)
            head = label(s, cid, lang) + (' (%s)' % PL[p] if p in PL else '')
            where = ' · '.join(x for x in (name, country(s, cc, lang)) if x) or t('nodata', lang)
            if r is None:
                out += ['%s %s' % (LAMP['r'], head), where, t('not_up_b', lang)]
                continue
            lamp = quality(s, cid)[0] if s['fresh'] else 'g'
            out += ['%s %s' % (LAMP['g' if lamp == 'g' else 'y'], head), where,
                    t('up_b', lang) % (_at(s, d, r['u']) or t('noclock', lang), dur(r['u'], lang))]
        out.append(t('sec_err', lang))
        out += _err_rows(s, d, lang, line, errs, layout) if errs else [t('none', lang)]
        out.append(t('foot', lang) % (_gap_text(s, lang, False), power))
        return out + extra
    # timeline (D)
    out.append(t('tl', lang) % hostname)
    out += _code_head(errs, code_key, line, lang)
    items = []  # (key s after the power-on | None, seq, [lines])

    def when(u):
        return _at(s, d, u) or '+' + dur(u, lang, True)
    if prev is not None and _int(prev.get('w')) is not None:
        k = prev['w'] - s['bw'] if s['bw'] is not None else None
        items.append((k, 0, ['%s %s%s' % (hms(prev['w'], d), t('d_alive', lang), t('d_nonet', lang) if prev.get('net') == 0 else '')]))
    else:
        items.append((None, 0, ['—:—:— ' + t('d_alive_none', lang)]))
    items.append((0, 1, ['%s %s' % (power if s['bw'] is not None else '+0 ' + ('с' if lang == 'ru' else 's'), t('d_power', lang))]))
    if bad is not None:
        items.append((0, 2, ['❔ ' + bad]))
    if bt is not None and _int(bt.get('tun')) is not None and bad is None:
        items.append((bt['tun'], 3, ['%s %s' % (when(bt['tun']), t('d_tun', lang))]))
    for e in errs[:ERR_SHOW]:
        head, title = split_line(line(e['key'], lang))
        items.append((e['first'], 4, ['%s %s' % (when(e['first']), head), (title or e['key']) + (' ×%d' % e['n'] if e['n'] > 1 else '')]))
    for cid, role, r in rows:
        if r is None:
            items.append((10 ** 9, 6, ['—:—:— %s %s: %s' % (MARK['r'], label(s, cid, lang, True), t('not_up', lang))]))
            continue
        which = short_which(s, r.get('t'), r.get('s'), r.get('p'))
        txt = '%s %s %s' % (when(r['u']), MARK['g'], label(s, cid, lang, True)) + (' ' + which if which else '')
        items.append((r['u'], 5, [txt, t('in', lang) % dur(r['u'], lang, True)] if role == 'pair'
                      else [txt + ' · ' + t('in', lang) % dur(r['u'], lang, True)]))
    if bt is not None and _int(bt.get('net')) is not None and bad is None:
        items.append((bt['net'], 5, ['%s %s' % (when(bt['net']), t('d_net', lang))]))
    items.sort(key=lambda x: (-10 ** 10 if x[0] is None else x[0], x[1]))
    for x in items:
        out += x[2]
    if len(errs) > ERR_SHOW:
        out.append(t('more', lang) % (len(errs) - ERR_SHOW))
    out.append(t('d_total', lang) % _gap_text(s, lang, True))
    return out + extra


def waits(read, d, item):
    """True = a timeline notice of THIS boot waits: the mode is «Own VPN», the boot timeline has no internet milestone yet and the uptime is
    below BOOT_WAIT. Anything unknown sends (never a notice held for good)."""
    try:
        if not isinstance(item, dict) or item.get('kind') not in TIMELINE or item.get('b') != d.get('boot'):
            return False
        up = _num(d.get('up'))
        if up is None or up >= BOOT_WAIT:
            return False
        m = _dict(_json(read, CONF + '/mode.json'))
        if m is None or m.get('mode') != 'on':
            return False
        s = state(read, d)
        return s['bt'] is None or _int(s['bt'].get('net')) is None
    except Exception:  # noqa: BLE001
        return False


def timeline_item(item, d):
    """The notice carries the timeline: a power-cut / boot notice of this boot, or a return notice told within WINDOW s of its power-on."""
    if not isinstance(item, dict) or item.get('kind') not in TIMELINE or item.get('b') != d.get('boot') or item.get('b') is None:
        return False
    if item['kind'] in ('power-cut', 'boot'):
        return True
    up, at = _num(d.get('up')), _num(item.get('t'))
    return up is not None and at is not None and at - (d['now'] - up) <= WINDOW


# -- the periodic report ------------------------------------------------------------------------------------------------------------
def report_lines(read, d, lang, layout, line, minutes):
    try:
        return _report(state(read, d), d, lang, layout_of(layout), line, minutes)
    except Exception:  # noqa: BLE001 - the report never fails on its «Own VPN» section
        return [t('nocore', lang)]


def _merge(iv):
    out = []
    for a, b in sorted(iv):
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def day_core(s, span):
    """a13-152 «единое ядро»: the last 24 hours of the report are the numbers of the page «Статистика» (stats24 of the one state) -> (per mille
    with VPN, losses, down ds, longest ds) | None (another period, no fresh state). It counted them from the last 50 transitions by itself:
    «100 %, 4 outages» while the page said 97.5 % and 32."""
    x = _dict((_dict(s.get('cs')) or {}).get('stats24')) or {}
    g = _dict(x.get('gaps')) or {}
    if span != 86400 or not s['fresh'] or _num(x.get('vpn_pct')) is None or _num(x.get('down_s')) is None or _int(g.get('n')) is None:
        return None
    return int(math.floor(x['vpn_pct'] * 10 + 0.5)), _int(g['n']), int(x['down_s']) * 10, int(_num(g.get('longest_s')) or 0) * 10


def _report(s, d, lang, layout, line, minutes):
    i = _i(lang)
    now = int(math.floor(d['now']))
    span = max(60, int(minutes) * 60)
    lo = now - span
    core = s['core']
    pairs = [cid for cid, role in chan_order(s) if role == 'pair']
    recs = [r for r in s['recent'] if _int(r.get('w')) is not None and lo <= r['w'] <= now + 5 and _int(r.get('ds')) is not None]
    no_wall = len([r for r in s['recent'] if _int(r.get('w')) is None])
    boot_in = s['bt'] is not None and s['bt']['start'] <= WINDOW and s['bw'] is not None and s['bw'] >= lo
    total, off, exact = boot_total(s) if boot_in else (None, None, False)
    # the channels: when each came up, which, how fast (owner 29.11 22:05)
    chans = []  # {cid, role, tid, p, name, cc, lamp, rtt, loss, how, at}
    if s['fresh']:
        cur = s['live']
        for cid, role in chan_order(s):
            c = _dict(cur.get(cid)) or {}
            tid = c.get('carrier') if isinstance(c.get('carrier'), str) else None
            p = proto(s, tid)
            # R2-7: the server of the core state (an OpenVPN carrier's host id too), never ovpn.json beside it
            name, cc = server(s, tid, c.get('server'), p) if isinstance(c.get('server'), str) else (None, None)
            lamp, rtt, loss = quality(s, cid)
            last = None
            for r in recs:
                if r.get('ch') == cid and (last is None or r['w'] >= last['w']):
                    last = r
            bc = _dict((_dict(s['bt'].get('ch')) or {}).get(cid)) if boot_in else None
            if bc is not None and _int(bc.get('u')) is not None and (last is None or s['bw'] + bc['u'] >= last['w']):
                at, how, boot = s['bw'] + bc['u'], t('boot_how', lang) % dur(bc['u'], lang, layout != 'lamps'), True
            elif last is not None:
                at, boot = last['w'], False
                how = t('kind_in', lang) % ((T['tk'].get(last.get('k')) or T['tk'][None])[i], dsec(last['ds'], lang, layout != 'lamps'))
            else:
                at, how, boot = None, None, False
            chans.append({'cid': cid, 'role': role, 'tid': tid, 'p': p, 'name': name, 'cc': cc, 'lamp': lamp, 'rtt': rtt, 'loss': loss,
                          'at': at, 'how': how, 'boot': boot})
    up = s['up'] if s['up'] is not None else 0
    errs, first = errors(s, max(0, up - span), up)
    since = t('since_j', lang) % (_at(s, d, first) or '+' + dur(first, lang, True)) if first is not None and first > up - span + 1 else ''
    # the internet of the period (the pair carries the LAN), every outage merged
    iv = []
    for r in recs:
        if r.get('ch') in pairs and r.get('b') != 1 and r.get('k') not in NO_GAP:
            iv.append([max(r['w'] * 10 - r['ds'], lo * 10), min(r['w'] * 10, now * 10)])
    if boot_in and total is not None:
        a = (s['bw'] - off) * 10 if exact else s['bw'] * 10
        iv.append([max(a, lo * 10), min((s['bw'] + _int(s['bt']['net'])) * 10, now * 10)])
    iv = [x for x in iv if x[1] > x[0]]
    # a13-152: the recorder keeps the last RECENT transitions; when they start later than the period, only what they cover is counted
    walls = [_int(r.get('w')) for r in s['recent'] if _int(r.get('w')) is not None]
    part = len(s['recent']) >= RECENT and bool(walls) and min(walls) > lo and min(walls) < now
    known = now - min(walls) if part else span
    if part:  # an interval that ended before the first kept transition lies outside of what is counted
        iv = [[max(a, min(walls) * 10), b] for a, b in iv if b > min(walls) * 10]
    gap = min(sum(b - a for a, b in _merge(iv)), known * 10)
    longest = max([b - a for a, b in iv] or [0])
    pm = ((known * 10 - gap) * 2000 + known * 10) // (known * 20)
    n24 = day_core(s, span)
    n = len(iv)
    if n24 is not None:
        pm, n, gap, longest = n24
    short = layout != 'lamps'
    up_txt = t('uptime_b' if layout == 'lamps' else 'uptime', lang) % (pct(pm, lang), n)
    if n or gap:
        up_txt += t('gaps', lang) % (dsec(gap, lang, short), dsec(longest, lang, short))
    if n24 is None and part:
        up_txt += t('part', lang) % dur(known, lang, short)
    if n24 is None and no_wall:
        up_txt += t('no_wall', lang) % no_wall
    if n24 is None and boot_in and total is not None and not exact:
        up_txt += t('off_unk', lang)
    # the transitions of the period, newest first
    rows = []  # (wall, seq, text, icon of the timeline layout)
    for r in recs:
        kw = (T['tk'].get(r.get('k')) or T['tk'][None])[i]
        fp, tp = r.get('fp') if r.get('fp') in PS else None, r.get('tp') if r.get('tp') in PS else None
        a, b = server(s, r.get('f'), r.get('fs'), fp)[0], server(s, r.get('t'), r.get('ts'), tp)[0]
        pr = PS.get(tp) or PS.get(fp)
        if fp and tp and fp != tp:
            pr = '%s → %s' % (PS[fp], PS[tp])
        moved = (' %s → %s' % (a or '?', b or '?')) if (a or b) and a != b else (' ' + a if a else '')
        rows.append((r['w'], len(rows), '%s: %s%s%s, %s' % (label(s, r.get('ch'), lang, True), kw, moved, ' (%s)' % pr if pr else '',
                                                            dsec(r['ds'], lang, short)), '🔀'))
    for r in s['cuts']:
        if _int(r.get('w')) is not None and lo <= r['w'] <= now + 5:
            kw = T['tk'][r['tk'] if isinstance(r.get('tk'), str) and r['tk'] in T['tk'] else r['k'] if isinstance(r.get('k'), str) and r['k'] in T['tk'] else None][i]
            rows.append((r['w'], len(rows), '%s: %s' % (label(s, r.get('ch'), lang, True), t('cut', lang) % kw), '⚡'))
    if boot_in:
        rows.append((s['bw'], len(rows), t('boot_row', lang) % _gap_text(s, lang, short), '⚡'))
    rows.sort(key=lambda x: (-x[0], x[1]))
    out = []
    if s['cs'] is None:
        bad = t('nocore', lang)
    elif not s['fresh']:
        bad = t('stale', lang) % dur(max(0, up - (_num(s['cs']['meta'].get('up')) or 0)), lang, short)
    else:
        bad = None
    if layout == 'compact':
        if bad is not None:
            out.append('❔ ' + bad)
        for c in chans:
            q = t('q', lang) % (t('ms', lang) % c['rtt'] if c['rtt'] is not None else t('nodata', lang),
                                '%d %%' % c['loss'] if c['loss'] is not None else t('nodata', lang))
            which = ' '.join(x for x in (PS.get(c['p']), c['name'], c['cc']) if x) or t('nodata', lang)
            out += ['%s %s · %s' % (MARK[c['lamp']], label(s, c['cid'], lang), which),
                    ('%s · %s' % (hms(c['at'], d), c['how']) if c['how'] else t('quiet', lang)) + q]
        out += ([t('errs_p', lang) + since] + _err_rows(s, d, lang, line, errs, layout)) if errs else [t('no_errs_p', lang) + since]
        out.append(up_txt)
        out += ([t('tr', lang) % len(rows)] + ['%s %s' % (hms(x[0], d), x[2]) for x in rows[:TRANS_SHOW]]) if rows else [t('tr_none', lang)]
        return out
    if layout == 'lamps':
        out.append(t('sec_ch', lang))
        if bad is not None:
            out.append('❔ ' + bad)
        for c in chans:
            q = t('q', lang) % (t('ms', lang) % c['rtt'] if c['rtt'] is not None else t('nodata', lang),
                                '%d %%' % c['loss'] if c['loss'] is not None else t('nodata', lang))
            out += ['%s %s%s' % (LAMP[c['lamp']], label(s, c['cid'], lang), ' (%s)' % PL[c['p']] if c['p'] in PL else ''),
                    ' · '.join(x for x in (c['name'], country(s, c['cc'], lang)) if x) or t('nodata', lang),
                    ('%s · %s' % (t('since', lang) % hms(c['at'], d), c['how']) if c['how'] else t('quiet', lang)) + q]
        out.append(t('sec_err', lang) + since)
        out += _err_rows(s, d, lang, line, errs, layout) if errs else [t('none', lang)]
        out += [t('sec_sum', lang), up_txt]
        if rows:
            out += [t('tr_b', lang) % len(rows)] + ['%s %s' % (hms(x[0], d), x[2]) for x in rows[:TRANS_SHOW]]
        return out
    # timeline (D): the period's events in time order, then the totals and the quality now
    items = [(x[0], x[1], ['%s %s %s' % (hms(x[0], d), x[3], x[2])]) for x in rows[:TRANS_SHOW]]
    for e in errs[:ERR_SHOW]:
        head, title = split_line(line(e['key'], lang))
        k = s['bw'] + e['first'] if s['bw'] is not None else None
        items.append((k if k is not None else now, 100 + len(items),
                      ['%s %s' % (hms(k, d) if k is not None else '+' + dur(e['first'], lang, True), head),
                       (title or e['key']) + (' ×%d' % e['n'] if e['n'] > 1 else '')]))
    for c in chans:
        if c['boot'] and c['at'] >= lo:
            which = ' '.join(x for x in (PS.get(c['p']), c['name'], c['cc']) if x)
            items.append((c['at'], 200 + len(items), ['%s %s %s%s · %s' % (hms(c['at'], d), MARK[c['lamp']], label(s, c['cid'], lang, True),
                                                                          ' ' + which if which else '', c['how'])]))
    items.sort(key=lambda x: (x[0], x[1]))
    if bad is not None:
        out.append('❔ ' + bad)
    for x in items:
        out += x[2]
    if len(errs) > ERR_SHOW:
        out.append(t('more', lang) % (len(errs) - ERR_SHOW))
    if not errs:
        out.append(t('no_errs_p', lang) + since)
    tail = t('d_sum', lang) % (pct(pm, lang), n)
    if n or gap:
        tail += t('gaps', lang) % (dsec(gap, lang, True), dsec(longest, lang, True))
    if n24 is None and part:
        tail += t('part', lang) % dur(known, lang, True)
    out.append(tail)
    parts = []
    for c in chans:
        parts.append('%s %s%s' % (label(s, c['cid'], lang, True), t('ms', lang) % c['rtt'] if c['rtt'] is not None else t('nodata', lang),
                                  ' · %d %%' % c['loss'] if c['loss'] is not None else ''))
    if parts:
        out.append(t('now', lang) % '; '.join(parts))
    return out


# -- a12-111 rc2 (owner 01.12.2026 ~16:15 «В Telegram — вариант выбора, что присылать: ТОЛЬКО когда исчезает интернет ... сколько раз пропадал
# интернет, как вела себя система, как переключала, через какое время он появился и какие шаги были выполнены») ---------------------------
# The notice kind `net-loss` of the module (the net-loss contract of the stick week): one finished episode (reason
# «<id>») or a fold of several (reason «<first>-<last>», VPN-OWN-672). The facts are the module's own files: <ram>/netloss.json (the last 30
# finished episodes with their steps, the last 50 short blips) and <conf>/netloss-hist.json (the counters of the day and the week); the
# names from <conf>/model.json and <ram>/ovpn.json. Nothing is read from the network, a missing or damaged file is «нет данных» and never a
# crash. Lua twin: lua/tg_own.lua netloss_lines (the shared cases router/tests/tg_netloss_cases.json).
NETLOSS = RAM + '/netloss.json'
NETLOSS_HIST = CONF + '/netloss-hist.json'
NL_FIT = 3500  # code points: a longer message is made shorter step by step (fewer steps, then one line per episode), never cut
NL_CAPS = (24, 12, 6, 3, 0)  # the steps shown per episode at each level; after the last one a fold goes to one line per episode
NL_DAY = 86400
NL_WEEK = 604800
NL_LANES = 6  # the lane episodes shown inside one pair message; the steps of each: at most NL_LANE_STEPS
NL_LANE_STEPS = 6
_NL_ID = re.compile(r'([0-9]{1,9})(?:-([0-9]{1,9}))?\Z')
_NL_CODE = re.compile(r'VPN-OWN-([0-9]{3})\Z')
_NL_TOK = re.compile(r'[^ \t\n\r\f\v]+')
_NL_KEY = re.compile(r'[a-z_]{1,16}\Z')
_NL_VAL = re.compile(r'[A-Za-z0-9_.:-]{1,40}\Z')
NL = {
    'hdr': ('🌐 Internet was lost — No. %d in 24 hours (%d in 7 days)', '🌐 Интернет пропадал — №%d за 24 часа (%d за 7 дней)'),
    'hdr_nd': ('🌐 Internet was lost — the counters of the day and the week: no data',
               '🌐 Интернет пропадал — счётчик за сутки и неделю: нет данных'),
    'fold': ('🌐 %d internet losses within the hour — summary', '🌐 %d пропаж интернета за час — сводка'),
    'time': ('Time: %s – %s · lasted %s', 'Время: %s – %s · длилось %s'),
    'chan': ('Where: %s%s', 'Где: %s%s'), 'was': (' · was %s', ' · был %s'),
    'cause': ('Cause: %s', 'Причина: %s'), 'cause_nocode': ('Cause code: no data', 'Код причины: нет данных'),
    'tried': ('Servers tried: %s · bridge: %s', 'Серверов перебрано: %s · мост: %s'), 'yes': ('yes', 'да'), 'no': ('no', 'нет'),
    'wan_in': ('The router itself had no internet for %s of it', 'Сам роутер был без интернета %s из этого времени'),
    'gap_in': ('Not observed by the module: %s', 'Модуль не наблюдал: %s'),
    'steps': ('Steps:', 'Шаги:'), 'steps_none': ('Steps: none (the system switched nothing)', 'Шаги: нет (система ничего не переключала)'),
    'steps_nd': ('Steps: no data', 'Шаги: нет данных'),
    'hidden': ('Steps not shown: %d (the journal on the page holds them)', 'Шагов не показано: %d (они в журнале на странице)'),
    'res': ('Result: %s', 'Итог: %s'), 'res_chan': ('works again through %s', 'снова работает через %s'),
    'res_gl': ('handed to GL', 'передано GL'),
    'res_off': ('handed to GL (the «Own VPN» mode was switched off)', 'передано GL (режим «Свой VPN» выключен)'),
    'blips': ('Short drops since the last message: %d (%s in total)', 'Короткие провалы с прошлого сообщения: %d (всего %s)'),
    'blips_nd': ('Short drops since the last message: no data', 'Короткие провалы с прошлого сообщения: нет данных'),
    'miss': ('No data for %d more episodes (the journal on the page holds them)', 'Нет данных по эпизодам: %d (они в журнале на странице)'),
    'none_all': ('no data — the module kept no record of this internet loss (the journal on the page holds the facts)',
                 'нет данных — модуль не сохранил запись об этой пропаже интернета (факты в журнале на странице)'),
    'one': ('No. %s · %s – %s · %s · %s · %s', '№%s · %s – %s · %s · %s · %s'),
    'one_steps': (' · steps: %d', ' · шагов: %d'),
    'lanes': ('Lines that lost their internet meanwhile:', 'Линии, потерявшие интернет в это время:'),
    'lane_row': ('• %s: from %s, lasted %s · %s', '• %s: с %s, длилось %s · %s'),
    'lanes_more': ('Lines not shown: %d (the journal on the page holds them)', 'Линий не показано: %d (они в журнале на странице)'),
    'lane_loss': ('Losses on the lines since the last message: %d (%s in total)', 'Пропажи на линиях с прошлого сообщения: %d (всего %s)'),
}
NL_CAUSE = {
    'wan': ('the router itself lost the internet, before the VPN', 'пропал интернет у самого роутера, ещё до VPN'),
    'server': ('the VPN server stopped answering', 'VPN-сервер перестал отвечать'),
    'all-dead': ('no server answered', 'не отвечал ни один сервер'),
    'provider': ('the VPN provider did not answer', 'провайдер VPN не отвечал'),
    'auth': ('the VPN provider refused the login', 'провайдер VPN отклонил вход'),
    'gl': ('the VPN control passed to GL', 'управление VPN перешло к GL'),
    'restart': ('the module or the router restarted', 'перезапуск модуля или роутера'),
    'power': ('the router lost power or hung (no clean stop before the reboot)', 'роутер терял питание или зависал (без штатной остановки)'),
    'reboot': ('the router was rebooted', 'перезагрузка роутера'),
    'user': ('the owner changed the settings meanwhile', 'в это время менялись настройки'),
    'kernel': ('a fault in the router system (network, memory or USB)', 'сбой в системе роутера (сеть, память или USB)'),
    'dns': ('DNS did not answer', 'не отвечал DNS'),
    'unknown': ('the cause is not determined', 'причина не определена'),
}
# step code number -> (EN, RU, the line names the server it moved to)
NL_STEP = {
    '012': ('server change', 'смена сервера', True),
    '074': ('line server change (another country)', 'смена сервера линии (другая страна)', True),
    '290': ('OpenVPN server attempt', 'попытка подключиться к серверу OpenVPN', True),
    '034': ('move to another tunnel', 'переход на другой туннель', True),
    '124': ('OpenVPN server change', 'смена сервера OpenVPN', True),
    '159': ('the search in the failed tunnel is over', 'поиск в упавшем туннеле закончен', False),
    '175': ('bridge on', 'мост включён', False),
    '712': ('move to a tunnel where sites open', 'переход на туннель, где открываются сайты', False),  # a13-137 F11
    '055': ('neither the main nor the reserve tunnel answers', 'не отвечает ни основной, ни резервный туннель', False),
    '060': ('the router itself lost the internet', 'пропал интернет у самого роутера', False),
    '061': ('the router has internet again', 'интернет у роутера вернулся', False),
    '063': ('back to the primary tunnel', 'возврат на основной туннель', False),
    '229': ('return to GL (waiting for its VPN)', 'возврат к GL (ждём его VPN)', False),
    '560': ('move to the reserve provider', 'переход на резервного провайдера', False),
    '561': ('no server of the main provider answered', 'у основного провайдера не ответил ни один сервер', False),
    '562': ('bridge through the reserve provider', 'мост через резервного провайдера', False),
    '563': ('back to the main provider', 'возврат на основного провайдера', False),
    '564': ('the main provider failed again right after the return', 'основной провайдер снова пропал сразу после возврата', False),
    '565': ('the reserve provider does not answer', 'резервный провайдер не отвечает', False),
    '566': ('neither the main nor the reserve provider answers', 'не отвечает ни основной, ни резервный провайдер', False),
}
NL_STEP_PROV = ('a step of the provider failover', 'шаг перехода между провайдерами', False)


def nl(key, lang):
    return NL[key][_i(lang)]


def _nl_ids(reason):
    m = _NL_ID.match(reason) if isinstance(reason, str) else None
    if m is None:
        return None
    a = int(m.group(1))
    b = int(m.group(2)) if m.group(2) is not None else a
    return (a, b) if 1 <= a <= b else None


def _nl_lane_chs(model):
    """the ids of the lane channels of the model (a hist row carries only the channel id)."""
    return set(c['id'] for c in _list(model.get('channels')) if isinstance(c, dict) and c.get('role') != 'pair' and isinstance(c.get('id'), str))


def _nl_is_lane(ep):
    return isinstance(ep, dict) and ep.get('role') == 'lane'


def _nl_load(read, lane_chs):
    """-> (the record, {id: episode} of the ring, {id: start wall s}, {id: end wall s}, {id: channel} of the flash rows, the lane ids of the
    flash rows). starts / ends hold the LAN's (pair) losses only: owner 01.12 «одно сообщение на пропажу интернета у LAN»; a lane's loss
    is told inside the pair's message (its overlap) or as a count (the lane losses since the last message)."""
    nlj = _dict(_json(read, NETLOSS)) or {}
    hist = _dict(_json(read, NETLOSS_HIST)) or {}
    eps = {}
    for x in _list(nlj.get('items')):
        i = _int(x.get('id')) if isinstance(x, dict) else None
        if i is not None and i >= 1:
            eps[i] = x
    starts, ends, hch, hlane = {}, {}, {}, set()
    for r in _list(hist.get('e')):
        if isinstance(r, list) and len(r) >= 5 and r[2] == 'loss':
            w, ds, i = _int(r[0]), _int(r[1]), _int(r[4])
            if w is not None and w > 0 and i is not None and i >= 1:
                hch[i] = r[3]
                if isinstance(r[3], str) and r[3] in lane_chs:
                    hlane.add(i)
                    continue
                starts[i] = w
                if ds is not None and ds >= 0:
                    ends[i] = w + ds // 10
    for i, x in eps.items():
        if _nl_is_lane(x):
            starts.pop(i, None)
            ends.pop(i, None)
            hlane.add(i)
            continue
        w0, w1 = _int(x.get('w0')), _int(x.get('w1'))
        if w0 is not None and w0 > 0:
            starts[i] = w0
        if w1 is not None and w1 > 0:
            ends[i] = w1
    return nlj, eps, starts, ends, hlane


def _nl_span(x):
    """(uptime start, uptime end, boot, wall start, wall end) of an episode; None where a value is missing or not a number."""
    u0, u1 = _num(x.get('u0')), _num(x.get('u1'))
    w0, w1 = _int(x.get('w0')), _int(x.get('w1'))
    b = x.get('b') if isinstance(x.get('b'), str) and x.get('b') else None
    return u0, u1, b, (w0 if w0 is not None and w0 > 0 else None), (w1 if w1 is not None and w1 > 0 else None)


def _nl_overlap(a, b):
    """two episodes overlap in time: in the same boot by their uptimes, else by their wall times when both have them."""
    au0, au1, ab, aw0, aw1 = _nl_span(a)
    bu0, bu1, bb, bw0, bw1 = _nl_span(b)
    if ab is not None and ab == bb and None not in (au0, au1, bu0, bu1):
        return au0 <= bu1 and bu0 <= au1
    if None not in (aw0, aw1, bw0, bw1):
        return aw0 <= bw1 and bw0 <= aw1
    return False


def _nl_offset(a, b):
    """seconds from the start of episode a to the start of episode b (uptime in the same boot, else wall); None = no data."""
    au0, au1, ab, aw0, aw1 = _nl_span(a)
    bu0, bu1, bb, bw0, bw1 = _nl_span(b)
    if ab is not None and ab == bb and au0 is not None and bu0 is not None:
        return int(math.floor(bu0 - au0))
    if aw0 is not None and bw0 is not None:
        return bw0 - aw0
    return None


def _nl_counts(starts, i, w0, tz):
    """(No. of the day, No. of the week) of the loss episode i that began at wall w0 (counted up to it); None without a clock."""
    if w0 is None or w0 <= 0:
        return None
    n = len([1 for k, w in starts.items() if k <= i and w > w0 - NL_DAY])  # a13-152: 24 hours like the page (it was the calendar day)
    m = len([1 for k, w in starts.items() if k <= i and w > w0 - NL_WEEK])
    return n, m


def _nl_blips(nlj, ends, i, w0):
    """(K, S tenths of a second) of the short blips between the end of the previous loss episode and the start of this one; None = no data."""
    if w0 is None or w0 <= 0:
        return None
    before = [k for k in ends if k < i]
    lo = ends[max(before)] if before else 0
    k = s = 0
    for b in _list(nlj.get('blips')):
        if isinstance(b, list) and len(b) >= 2:
            w, ds = _int(b[0]), _int(b[1])
            if w is not None and ds is not None and w > 0 and ds >= 0 and lo <= w < w0:
                k += 1
                s += ds
    return k, s


def _nl_kv(text):
    out = {}
    for tok in _NL_TOK.findall(text if isinstance(text, str) else '')[:16]:
        k, eq, v = tok.partition('=')
        if eq and _NL_KEY.match(k) and _NL_VAL.match(v) and k not in out:
            out[k] = v
    return out


def _nl_s(v):
    return v if isinstance(v, str) and v else None


def _nl_target(s, ep, kv):
    sid = kv.get('to_server') or kv.get('server') or kv.get('s')
    if sid is None:
        return None
    to, fr = _dict(ep.get('to')) or {}, _dict(ep.get('from')) or {}
    tid = kv.get('tunnel') or kv.get('t') or _nl_s(to.get('t')) or _nl_s(fr.get('t'))
    own = kv.get('tunnel') or kv.get('t')  # a tunnel named by the step decides its protocol by itself (the model); else the episode's ends
    name, cc = server(s, tid, sid, None if own else (_nl_s(to.get('p')) or _nl_s(fr.get('p'))))
    return ' '.join(x for x in (name, cc) if x) or None


def _nl_step(s, ep, code, kv, lang, cmap, line):
    num = _NL_CODE.match(code).group(1)
    key = cmap.get(code, (None,))[0]
    row = NL_STEP.get(num)
    if row is None and '560' <= num <= '577':
        row = NL_STEP_PROV
    if row is None:
        return line(key, lang) if key else code
    words = row[_i(lang)]
    if row[2]:
        name = _nl_target(s, ep, _nl_kv(kv))
        if name:
            words += ' → ' + name
    return words + ' · ' + (split_line(line(key, lang))[0] if key else code)


def _nl_which(s, x):
    """«WG de1538 DE (WireGuard)» of a {t, s, p} channel end; None when nothing is known."""
    x = _dict(x)
    if x is None:
        return None
    tid, sid, p = _nl_s(x.get('t')), _nl_s(x.get('s')), _nl_s(x.get('p'))
    w = short_which(s, tid, sid, p)
    if not w:
        return None
    pr = proto(s, tid, p)
    return w + (' (%s)' % PL[pr] if pr in PL else '')


def _nl_chan(s, ep, lang):
    ch = _nl_s(ep.get('ch'))
    if ch is not None and _by(s['model'].get('channels'), 'id', ch) is not None:
        return label(s, ch, lang)
    if ep.get('role') == 'pair':
        return t('pair', lang)
    if ep.get('role') == 'lane' and tg_mode.clean(ch):
        return t('lane', lang) % tg_mode.clean(ch)
    return t('nodata', lang)


def _nl_block(c, i, ep, lang, cap, one):
    s, d, line, cmap = c['s'], c['d'], c['line'], c['cmap']
    tz = int(d.get('tz') or 0)
    w0, w1, ds = _int(ep.get('w0')), _int(ep.get('w1')), _int(ep.get('ds'))
    counts = _nl_counts(c['starts'], i, w0, tz)
    cause = ep.get('cause') if isinstance(ep.get('cause'), str) and ep['cause'] in NL_CAUSE else None
    why = NL_CAUSE[cause][_i(lang)] if cause else t('nodata', lang)
    code = ep.get('code') if isinstance(ep.get('code'), str) and _NL_CODE.match(ep['code']) else None
    t0 = hms(w0, d) if w0 is not None and w0 > 0 else t('noclock', lang)
    t1 = hms(w1, d) if w1 is not None and w1 > 0 else t('noclock', lang)
    how = dsec(ds, lang) if ds is not None and ds >= 0 else t('nodata', lang)
    raw = _list(ep.get('steps'))
    steps = [x for x in raw if isinstance(x, list) and len(x) >= 2 and _int(x[0]) is not None and _int(x[0]) >= 0
             and isinstance(x[1], str) and _NL_CODE.match(x[1])]
    bad = len(raw) - len(steps)
    more = _int(ep.get('more'))
    more = more if more is not None and more > 0 else 0
    if one:
        head = (split_line(line(cmap[code][0], lang))[0] if code in cmap else code) if code else '—'
        out = nl('one', lang) % (str(counts[0]) if counts else t('nodata', lang), t0, t1, how, why, head)
        return [out + (nl('one_steps', lang) % (len(steps) + bad + more) if steps or bad or more else '')]
    out = [nl('hdr', lang) % counts if counts else nl('hdr_nd', lang), nl('time', lang) % (t0, t1, how)]
    fr = _nl_which(s, ep.get('from'))
    out.append(nl('chan', lang) % (_nl_chan(s, ep, lang), nl('was', lang) % fr if fr else ''))
    out.append(nl('cause', lang) % why)
    if code is not None:
        out.append(line(cmap[code][0], lang) if code in cmap else code)
    else:
        out.append(nl('cause_nocode', lang))
    tried, bridge = _int(ep.get('tried')), ep.get('bridge')
    out.append(nl('tried', lang) % (str(tried) if tried is not None and tried >= 0 else t('nodata', lang),
                                    nl('yes' if bridge == 1 else 'no', lang) if bridge in (0, 1) and not isinstance(bridge, bool)
                                    else t('nodata', lang)))
    wan_s, gap_s = _int(ep.get('wan_s')), _int(ep.get('gap_s'))
    if wan_s is not None and wan_s > 0:
        out.append(nl('wan_in', lang) % dur(wan_s, lang))
    if gap_s is not None and gap_s > 0:
        out.append(nl('gap_in', lang) % dur(gap_s, lang))
    if not isinstance(ep.get('steps'), list):
        out.append(nl('steps_nd', lang))
    elif not steps and not bad and not more:
        out.append(nl('steps_none', lang))
    else:
        if len(steps) > cap:
            shown = steps[:cap - cap // 2] + (steps[len(steps) - cap // 2:] if cap // 2 > 0 else [])
        else:
            shown = steps
        if shown:
            out.append(nl('steps', lang))
        for x in shown:
            off = _int(x[0]) // 10
            out.append('+%02d:%02d %s' % (off // 60, off % 60, _nl_step(s, ep, x[1], x[2] if len(x) > 2 else '', lang, cmap, line)))
        hidden = bad + more + len(steps) - len(shown)
        if hidden > 0:
            out.append(nl('hidden', lang) % hidden)
    if ep.get('end') == 'gl':
        res = nl('res_gl', lang)
    elif ep.get('end') == 'off':
        res = nl('res_off', lang)
    else:
        to = _nl_which(s, ep.get('to'))
        res = nl('res_chan', lang) % to if to else t('nodata', lang)
    out.append(nl('res', lang) % res)
    if not _nl_is_lane(ep):  # the lanes that lost their internet while the LAN did (owner 01.12: ONE message per loss of the LAN's internet)
        lanes = sorted(k for k, x in c['eps'].items() if _nl_is_lane(x) and k != i and _nl_overlap(ep, x))
        if lanes:
            out.append(nl('lanes', lang))
            for k in lanes[:NL_LANES]:
                out += _nl_lane(c, ep, c['eps'][k], lang, min(cap, NL_LANE_STEPS))
            if len(lanes) > NL_LANES:
                out.append(nl('lanes_more', lang) % (len(lanes) - NL_LANES))
        ll = _nl_lane_loss(c, i, ep)
        if ll is not None and ll[0] > 0:
            out.append(nl('lane_loss', lang) % (ll[0], dsec(ll[1], lang)))
    b = _nl_blips(c['nl'], c['ends'], i, w0)
    out.append(nl('blips', lang) % (b[0], dsec(b[1], lang)) if b else nl('blips_nd', lang))
    return out


def _nl_lane(c, pair, ep, lang, cap):
    """one lane episode inside the message of a pair loss: the lane, when it began (against the pair's start), how long, the cause, its code
    line and a few steps (indented)."""
    s, line, cmap = c['s'], c['line'], c['cmap']
    off, ds = _nl_offset(pair, ep), _int(ep.get('ds'))
    when = ('%s%02d:%02d' % ('+' if off >= 0 else '-', abs(off) // 60, abs(off) % 60)) if off is not None else t('nodata', lang)
    cause = ep.get('cause') if isinstance(ep.get('cause'), str) and ep['cause'] in NL_CAUSE else None
    out = [nl('lane_row', lang) % (_nl_chan(s, ep, lang), when, dsec(ds, lang) if ds is not None and ds >= 0 else t('nodata', lang),
                                   NL_CAUSE[cause][_i(lang)] if cause else t('nodata', lang))]
    code = ep.get('code') if isinstance(ep.get('code'), str) and _NL_CODE.match(ep['code']) else None
    if code:
        out.append('  ' + (line(cmap[code][0], lang) if code in cmap else code))
    raw = _list(ep.get('steps'))
    steps = [x for x in raw if isinstance(x, list) and len(x) >= 2 and _int(x[0]) is not None and _int(x[0]) >= 0
             and isinstance(x[1], str) and _NL_CODE.match(x[1])]
    more = _int(ep.get('more'))
    hidden = len(raw) - len(steps) + (more if more is not None and more > 0 else 0)
    shown = steps if len(steps) <= cap else steps[:cap - cap // 2] + (steps[len(steps) - cap // 2:] if cap // 2 > 0 else [])
    for x in shown:
        o = _int(x[0]) // 10
        out.append('  +%02d:%02d %s' % (o // 60, o % 60, _nl_step(s, ep, x[1], x[2] if len(x) > 2 else '', lang, cmap, line)))
    hidden += len(steps) - len(shown)
    if hidden > 0:
        out.append('  ' + nl('hidden', lang) % hidden)
    return out


def _nl_lane_loss(c, i, ep):
    """(N, tenths) of the lane losses between the previous told pair loss and this one that overlap neither of them; None = no data."""
    before = [k for k in c['ends'] if k < i]
    pid = max(before) if before else 0
    prev = c['eps'].get(pid)
    if prev is None and pid in c['starts'] and pid in c['ends']:
        prev = {'w0': c['starts'][pid], 'w1': c['ends'][pid]}
    n = s = 0
    for k, x in c['eps'].items():
        if _nl_is_lane(x) and pid < k < i and not _nl_overlap(ep, x) and not (prev is not None and _nl_overlap(prev, x)):
            ds = _int(x.get('ds'))
            n += 1
            s += ds if ds is not None and ds > 0 else 0
    return n, s


def _netloss(read, d, lang, reason, line, code_key, fit):
    model = _dict(_json(read, CONF + '/model.json')) or {}
    nlj, eps, starts, ends, hlane = _nl_load(read, _nl_lane_chs(model))
    s = {'model': model, 'ovpn': _dict(_json(read, RAM + '/ovpn.json')) or {}, 'places': {}}
    head = [line(code_key, lang)] if isinstance(code_key, str) and code_key else []
    rng = _nl_ids(reason)
    inr = sorted(k for k in eps if rng is not None and rng[0] <= k <= rng[1])
    ids = [k for k in inr if not _nl_is_lane(eps[k])] or inr  # only lanes asked for (a module that tells them): their own blocks
    if not ids:
        return head + [nl('hdr_nd', lang), nl('none_all', lang)]
    total = rng[1] - rng[0] + 1
    total = total - len([k for k in hlane if rng[0] <= k <= rng[1] and k not in ids]) if total <= 1000000 else len(ids)
    total = max(total, len(ids))
    c = {'s': s, 'd': d, 'line': line, 'cmap': codes(read), 'nl': nlj, 'starts': starts, 'ends': ends, 'eps': eps}
    levels = [(cap, False) for cap in NL_CAPS] + ([(0, True)] if total > 1 else [])
    out = []
    for cap, one in levels:
        out = list(head)
        if total > 1:
            out.append(nl('fold', lang) % total)
        for i in ids:
            if total > 1 and not one:
                out.append('')
            out += _nl_block(c, i, eps[i], lang, cap, one)
        if total > len(ids):
            out += ([] if one else ['']) + [nl('miss', lang) % (total - len(ids))]
        if len('\n'.join(out)) <= fit:
            break
    return out


def netloss_lines(read, d, lang, reason, line, code_key=None, fit=None):
    """the lines of the `net-loss` Telegram notice (reason «<id>» or «<first>-<last>»): the code line of code_key, the header with the counters
    of the day and the week, the time, the duration, the cause with its code line, the steps with +mm:ss offsets, the final channel, the
    short drops since the last message; a fold: one block per episode under «N пропаж за час — сводка». fit = the code points the lines may
    take (NL_FIT; half of it when the message carries both languages). Never raises: unknown = «нет данных»."""
    try:
        return _netloss(read, d, lang, reason, line, code_key, fit if isinstance(fit, int) and fit > 0 else NL_FIT)
    except Exception:  # noqa: BLE001
        try:
            head = [line(code_key, lang)] if isinstance(code_key, str) and code_key else []
        except Exception:  # noqa: BLE001
            head = []
        return head + [nl('hdr_nd', lang), nl('none_all', lang)]
