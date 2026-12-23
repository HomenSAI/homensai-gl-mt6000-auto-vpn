# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a12-103 (owner 28.11.2026 23:00 «Telegram по режиму»): every Telegram message says which mode runs NOW and its notices fit that mode.
Lua twin: lua/tg_mode.lua (the same constants, texts and decisions; shared cases router/tests/tg_mode_cases.json).

gather(read, status, up) -> facts (pure: read(path) -> text | None is the only input besides the product status and /proc/uptime):
  mode      'gl' (mode.json off / missing without a takeover mark) | 'own' (on) | 'enabling' | 'restoring' |
            'hold' (restoring + <conf>/gl-hold.json, or off + <conf>/orphan-hold: the module block waits for GL's VPN) |
            'unknown' (damaged mode file, or missing with a takeover mark: the module's side, its kill switch stays)
  test      the stand's test marker /tmp/homensai-ov-test exists (module notices already carry «[тест]», a12-100)
  auto      'off' when the package's AUTO-RETIRED flag exists (VPN-INST-187), else None (unknown)
  gl        GL mode: the interfaces of the active GL profiles of the product status ([] = none up, None = unknown)
  proto / server / internet / lines   own mode: the module's carrier from <ram>/egress.json (WireGuard ovwN / OpenVPN ovoN), its server
            from <conf>/model.json (+ <ram>/ovpn.json for OpenVPN), internet = a pair device answered within 90 s, lines = the enabled
            channels of the model. Unknown -> None («неизвестно»).
Only files the module and the product already keep are read: no command, no network probe in the send path, never raises.
mode_line(facts, lang) -> «Режим: …» / «Mode: …»; frame(text, facts, report) -> the text with the mode line in every language block
right after the code line (owner rule 18.11: code + numeric code + decoding first), «[тест]» in front while the test marker exists and,
for a periodic report outside GL mode, a note that its GL lines do not describe the current VPN. mode_class(facts) -> 'gl' | 'own' |
'transition' | None (facts unknown: nothing is suppressed)."""
import json
import re
import time

CONF = '/etc/homensai-ov'
RAM = '/var/run/homensai-ov'
TEST_MARK = '/tmp/homensai-ov-test'
AUTO_RETIRED_FLAG = '/usr/share/homensai-vpn/auto-retired'
TAKEOVER_MARKS = ('gl-backup.json', 'gl-backup.2.json', 'gl-neutral/99-vpn-client-tunnel-switch', 'gl-neutral/network-rules')
FRESH = 90
MODES = ('gl', 'own', 'enabling', 'restoring', 'hold', 'unknown')
KEYS = ('mode', 'test', 'auto', 'gl', 'proto', 'server', 'internet', 'lines', 'speed')
# a12-112 (owner 02.12.2026 13:58): the LAST KNOWN internet speed in the mode line - read from the product's speed history only (the
# file the speed test already keeps); no measurement is ever started for a message. None = «ещё не измерялась».
SPEED_FILE = '/etc/homensai-vpn/speed-history.json'
SPEED = {'ru': ('скорость', 'Мбит/с', 'замер', 'ещё не измерялась'), 'en': ('speed', 'Mbit/s', 'measured', 'not measured yet')}
TEST = {'en': '[test] ', 'ru': '[тест] '}
UNKNOWN = {'en': 'unknown', 'ru': 'неизвестно'}
_DEV = re.compile(r'ov[wo][0-9]{1,2}\Z')
_TID = re.compile(r'[A-Za-z0-9_.-]{1,31}\Z')
_IFACE = re.compile(r'[A-Za-z0-9_.-]{1,15}\Z')
_CC = re.compile(r'[A-Za-z]{2}\Z')
_NUM = re.compile(r'\([0-9]{3}-[0-9]{3}-[0-9]{3}\)')
_CODE = re.compile(r'[A-Z][A-Z0-9]*-[A-Z0-9]')
_CYR = re.compile('[Ѐ-ӿ]')


def empty():
    return {k: (False if k == 'test' else None) for k in KEYS}


def _json(read, path):
    try:
        text = read(path)
        return json.loads(text) if isinstance(text, (str, bytes)) and text else None
    except Exception:  # noqa: BLE001 - a damaged file is only unknown
        return None


def _exists(read, path):
    try:
        return read(path) is not None
    except Exception:  # noqa: BLE001
        return False


def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v else None


def _mbps(v):
    v = _num(v)
    if v is None or v < 0 or v > 100000:
        return None
    return '%.1f' % v if v < 10 else '%.0f' % v


def speed_of(read):
    """-> {'down': '45', 'up': '9.5', 'at': 'DD.MM HH:MM'} of the newest speed-history row with a speed (a missing direction = None), or
    None. The router's local time. Lua twin: tg_mode.speed_of."""
    d = _json(read, SPEED_FILE)
    data = d.get('data') if isinstance(d, dict) else None
    rows = data.get('results') if isinstance(data, dict) else None
    if not isinstance(rows, list):
        return None
    best = None
    for r in rows:
        if not isinstance(r, dict):
            continue
        t = _num(r.get('time'))
        down, up = _mbps(r.get('download_mbps')), _mbps(r.get('upload_mbps'))
        if t is None or t < 0 or t > 4e9 or (down is None and up is None):
            continue
        if best is None or t >= best[0]:
            best = (t, down, up)
    if best is None:
        return None
    return {'down': best[1], 'up': best[2], 'at': time.strftime('%d.%m %H:%M', time.localtime(int(best[0])))}


NAMECAP = {'ru': 'Скорость', 'en': 'Speed'}  # a13-119: the speed line of the bulleted mode block


def speed_part(f, lang, bullet=False):
    """« · скорость: ↓ 45 Мбит/с ↑ 9,5 Мбит/с (замер 02.12 13:40)» / « · скорость: ещё не измерялась». Lua twin: tg_mode.speed_part."""
    lang = 'ru' if lang == 'ru' else 'en'
    name, unit, at, never = SPEED[lang]
    s = f.get('speed') if isinstance(f, dict) else None
    head = ('\n• %s: ' % NAMECAP[lang]) if bullet else (' · %s: ' % name)  # a13-119: bullet = one line of the block, else the old « · name: » tail
    if not isinstance(s, dict) or not isinstance(s.get('at'), str):
        return '%s%s' % (head, never)

    def v(x):
        if not isinstance(x, str):
            return UNKNOWN[lang]
        return (x.replace('.', ',') if lang == 'ru' else x) + ' ' + unit
    return '%s↓ %s ↑ %s (%s %s)' % (head, v(s.get('down')), v(s.get('up')), at, s['at'])


def _list(v):
    return v if isinstance(v, list) else []


def clean(v):
    """A name for the message: a small whitelist (printable ASCII, Cyrillic letters), at most 40 characters (byte-equal in both twins)."""
    if not isinstance(v, str):
        return None
    # a13-152: Cyrillic letters stay (a line called «Украина: банки» became «:»)
    s = re.sub('[^A-Za-z0-9 ._:#()+/,\\-\u0400-\u047f\u0490\u0491]', '', v).strip(' ')[:40].strip(' ')
    return s or None


def place(s, host=None):
    """«name (CC, City)» of a server record; the host when the record has no name; None when nothing is known."""
    s = s if isinstance(s, dict) else {}
    name = clean(s.get('name')) or clean(s.get('host')) or clean(host)
    cc = s.get('country').upper() if isinstance(s.get('country'), str) and _CC.match(s['country']) else None
    where = ', '.join(x for x in (cc, clean(s.get('city'))) if x)
    if name is None:
        return where or None
    return '%s (%s)' % (name, where) if where else name


def _by(items, key, value):
    for x in _list(items):
        if isinstance(x, dict) and x.get(key) == value:
            return x
    return None


def mode_of(read):
    m = _json(read, CONF + '/mode.json')
    if m is None:
        try:
            raw = read(CONF + '/mode.json')
        except Exception:  # noqa: BLE001
            raw = None
        if raw is not None:
            return 'unknown'  # present but damaged / empty
        if any(_exists(read, CONF + '/' + x) for x in TAKEOVER_MARKS):
            return 'unknown'
        return 'hold' if _exists(read, CONF + '/orphan-hold') else 'gl'
    v = m.get('mode') if isinstance(m, dict) else None
    if v == 'off':
        return 'hold' if _exists(read, CONF + '/orphan-hold') else 'gl'
    if v == 'on':
        return 'own'
    if v == 'enabling':
        return 'enabling'
    if v == 'restoring':
        return 'hold' if _exists(read, CONF + '/gl-hold.json') else 'restoring'
    return 'unknown'


def _own(read, up, f):
    eg = _json(read, RAM + '/egress.json')
    devs = [e for e in _list(eg.get('devs') if isinstance(eg, dict) else None)
            if isinstance(e, dict) and isinstance(e.get('dev'), str) and _DEV.match(e['dev'])]

    def fresh(v):
        v = _num(v)
        return v is not None and up is not None and v <= up + 5 and up - v <= FRESH
    live = isinstance(eg, dict) and fresh(eg.get('up'))
    ok = [e for e in devs if live and fresh(e.get('ok'))]
    pair = [e for e in devs if e.get('role') == 'pair']
    if live:
        f['internet'] = any(e.get('role') == 'pair' for e in ok) if pair else bool(ok)
    # the pair's device that answered, else the pair's first device (a silent pair is shown as it is, never a lane in its place)
    carrier = next((e for e in ok if e.get('role') == 'pair'), None) or (pair[0] if pair else None) or (ok[0] if ok else None) \
        or (devs[0] if devs else None)
    model = _json(read, CONF + '/model.json')
    model = model if isinstance(model, dict) else None
    if model is not None:
        f['lines'] = sum(1 for c in _list(model.get('channels')) if isinstance(c, dict) and c.get('enabled') is not False)
    if carrier is None:
        return
    f['proto'] = 'WireGuard' if carrier['dev'].startswith('ovw') else 'OpenVPN'
    tid = carrier.get('tunnel') if isinstance(carrier.get('tunnel'), str) and _TID.match(carrier['tunnel']) else None
    if tid is None or model is None:
        return
    if f['proto'] == 'WireGuard':
        t = _by(model.get('tunnels'), 'id', tid)
        s = _by(model.get('servers'), 'id', t.get('active')) if t is not None and t.get('active') is not None else None
        f['server'] = place(s) if s is not None else None
    else:
        ov = _json(read, RAM + '/ovpn.json')
        x = ov.get(tid) if isinstance(ov, dict) else None
        host = x.get('host') if isinstance(x, dict) and isinstance(x.get('host'), str) else None
        e = _by(model.get('openvpn'), 'id', tid)
        s = _by(e.get('servers'), 'host', host) if e is not None and host is not None else None
        f['server'] = place(s, host) if (s is not None or host is not None) else None


def gather(read, status=None, up=None):
    """-> facts (see the module text). Never raises: a failure gives the facts known so far."""
    f = empty()
    try:
        f['test'] = _exists(read, TEST_MARK)
        f['auto'] = 'off' if _exists(read, AUTO_RETIRED_FLAG) else None
        f['mode'] = mode_of(read)
        if f['mode'] == 'gl':
            profiles = status.get('profiles') if isinstance(status, dict) else None
            if isinstance(profiles, list):
                gl = []
                for p in profiles:
                    i = p.get('interface') if isinstance(p, dict) else None
                    if isinstance(i, str) and _IFACE.match(i) and i not in gl:
                        gl.append(i)
                f['gl'] = gl
        elif f['mode'] == 'own':
            _own(read, _num(up), f)
    except Exception:  # noqa: BLE001 - the send never fails on the mode line
        pass
    try:
        f['speed'] = speed_of(read)
    except Exception:  # noqa: BLE001
        pass
    return f


def mode_class(f):
    m = f.get('mode') if isinstance(f, dict) else None
    if m == 'gl':
        return 'gl'
    if m == 'own':
        return 'own'
    if m in ('enabling', 'restoring', 'hold', 'unknown'):
        return 'transition'
    return None


def _yes(v, lang):
    if v is True:
        return 'да' if lang == 'ru' else 'yes'
    if v is False:
        return 'нет' if lang == 'ru' else 'no'
    return UNKNOWN[lang]


def mode_line(f, lang):
    lang = 'ru' if lang == 'ru' else 'en'
    f = f if isinstance(f, dict) else empty()
    u = UNKNOWN[lang]
    m = f.get('mode')
    if m == 'own':
        lines = f.get('lines')
        lines = str(lines) if isinstance(lines, int) and not isinstance(lines, bool) else u
        if lang == 'ru':
            return 'Режим: Свой VPN\n• Протокол: %s\n• Сервер: %s\n• Интернет через VPN: %s\n• Линий: %s' % (
                f.get('proto') or u, f.get('server') or u, _yes(f.get('internet'), lang), lines) + speed_part(f, lang, True)
        return 'Mode: Own VPN\n• Protocol: %s\n• Server: %s\n• Internet via VPN: %s\n• Lines: %s' % (
            f.get('proto') or u, f.get('server') or u, _yes(f.get('internet'), lang), lines) + speed_part(f, lang, True)
    if m == 'gl':
        gl = f.get('gl')
        if isinstance(gl, list):
            vpn = ', '.join(gl) if gl else ('не поднят' if lang == 'ru' else 'not up')
        else:
            vpn = u
        auto = ('выключен' if lang == 'ru' else 'off') if f.get('auto') == 'off' else u
        return ('Режим: GL\n• VPN GL: %s\n• Auto: %s' if lang == 'ru' else 'Mode: GL\n• GL VPN: %s\n• Auto: %s') % (vpn, auto) + speed_part(f, lang, True)
    if m == 'enabling':
        return 'Режим: переход — включается «Свой VPN»' if lang == 'ru' else 'Mode: transition — «Own VPN» is being enabled'
    if m == 'restoring':
        return 'Режим: переход — возврат на GL' if lang == 'ru' else 'Mode: transition — returning to GL'
    if m == 'hold':
        return ('Режим: переход — возврат на GL, блокировка держится (ждём VPN GL)' if lang == 'ru'
                else "Mode: transition — returning to GL, the block holds (waiting for GL's VPN)")
    if m == 'unknown':
        return ('Режим: неизвестно — файл режима «Свой VPN» не читается, блокировка модуля остаётся' if lang == 'ru'
                else 'Mode: unknown — the «Own VPN» mode file does not read, the module block stays')
    return 'Режим: неизвестно' if lang == 'ru' else 'Mode: unknown'


REPORT_NOTE = {
    'own': {'ru': 'Сейчас VPN ведёт «Свой VPN»: раздел «Свой VPN» — текущий VPN; строки о контроллере GL и Auto ниже описывают GL, а не текущий VPN.',
            'en': 'Now «Own VPN» runs the VPN: the «Own VPN» section is the current VPN; the lines below about the GL controller and Auto describe GL, not the current VPN.'},
    'transition': {'ru': 'Идёт смена режима: строки ниже о каналах GL могут быть неполными.',
                   'en': 'The mode is changing: the lines below about GL channels may be incomplete.'}}


def _has_mode(lines):
    return any(x.startswith('Режим: ') or x.startswith('Mode: ') for x in lines)


def frame_block(block, f, report=False):
    if not block.strip():
        return block
    lines = block.split('\n')
    if _has_mode(lines):
        return block
    lang = 'ru' if _CYR.search(block) else 'en'
    if lines[0].rstrip().endswith(':'):
        at = 1
    else:
        at = next((i + 1 for i, x in enumerate(lines) if _NUM.search(x)), None)
        if at is None:
            at = next((i + 1 for i, x in enumerate(lines) if _CODE.search(x)), 1)
    add = [mode_line(f, lang)]
    cls = mode_class(f)
    if report and cls in REPORT_NOTE:
        add.append(REPORT_NOTE[cls][lang])
    lines[at:at] = add
    if isinstance(f, dict) and f.get('test') is True and not (lines[0].startswith(TEST['en']) or lines[0].startswith(TEST['ru'])):
        lines[0] = TEST[lang] + lines[0]
    return '\n'.join(lines)


def frame(text, f, report=False):
    """The text with the mode line in every block (blocks = parts between blank lines); never raises (the text unchanged then)."""
    try:
        if not isinstance(text, str):
            return text
        return '\n\n'.join(frame_block(b, f, report) for b in text.split('\n\n'))
    except Exception:  # noqa: BLE001
        return text


def _read_file(path):
    try:
        with open(path, 'rb') as handle:
            return handle.read(1048577).decode('utf-8', 'replace')
    except OSError:
        return None


def current(status=None, read=None):
    """The facts of this router now (the product status of the round when given, else <runtime>/status.json)."""
    read = read or _read_file
    try:
        if not isinstance(status, dict):
            from agent import RUNTIME
            status = _json(read, str(RUNTIME / 'status.json'))
    except Exception:  # noqa: BLE001
        status = None
    try:
        up = float((read('/proc/uptime') or '').split()[0])
    except (ValueError, IndexError, TypeError):
        up = None
    return gather(read, status, up)
