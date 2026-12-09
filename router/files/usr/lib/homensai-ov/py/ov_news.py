# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-110 news (owner 30.11.2026 «Макет подходит», the internal design notes): the news line
and the update check - pure functions, no I/O. Lua twin: lua/ov_news.lua (shared cases tests/test_ov_news110.py + ov_driver_news110.lua).

The files (format v1, news/README.md of the public repository): news.json {v, updated, items: [{id, kind work|ready|important|info, date
(UTC ISO), version, for (<X | >=X | X..Y | ''), channel stable|alpha|'', text {ru, en}, link, until (YYYY-MM-DD)}]} and latest.json {v,
updated, channels {stable|alpha: {version, tag, date, link, sha256, sig}}}. The reader is strict: a file over MAX_BYTES, not UTF-8, deeper
than MAX_DEPTH, not JSON, not v=1 is refused whole (the last good copy stays); an item that breaks one rule is dropped (text <= MAX_TEXT
characters of plain text - no HTML, no control character -, links only https://github.com/HomenSAI[/...] and
https://homensai.github.io[/...] without '..' or '%', a real date, a valid version range); at most MAX_ITEMS entries are read.
Who fetches: the module process `news-fetch` (ov_main.cmd_news_fetch) ONLY through a VPN: the carrier of «Свой VPN» (<ram>/egress.json,
the same rule as the product's Telegram) or, with the mode off, a GL VPN client that is up; no carrier = no request at all. The name is
resolved by DNS over HTTPS through the same tunnel (never the router's resolver), curl is bound to the tunnel device, a generic
User-Agent, no router id / version / MAC in the request, If-None-Match (ETag), 15 s, MAX_BYTES.
     version_key(v) version_cmp(a, b) range_parse(spec) in_range(spec, installed) date_ok(s) day_ok(s) link_ok(s) text_ok(s)
     clean_item(x) parse_news(body) clean_channel(x) parse_latest(body) update_for(latest, installed, setting)
     show_items(news, installed, setting, today) http_split(out) etag_ok(s) public_ipv4(s) doh_address(body) egress_pick(data, now)
     gl_dev(text) fetch_argv(dev, url, ip, etag) doh_url(name) doh_argv(dev, name) due(st, now, by) today(wall) allowed(setting)
Critic -110 H-1 / L-1: every request names its device as `--interface if!<dev>` (curl never takes a vanished device's name for a host
name to look up) and is IPv4 only (-4); doh_argv(dev, name) is the one DNS-over-the-tunnel helper of the module (the news host here, the
throughput probe's host in ov_main.cmd_tput_fetch) - a name is never looked up by the router's own resolver (GL's dnsmasq -> the WAN)."""
import json
import re
import time

VERSION = 1
FILE = 'news.json'  # <ram> (the current copy) and <conf> (the flash copy, at most once a day)
STATE_FILE = 'news-state.json'  # <ram>: the fetch state {v, n, u, run, own, why, where, try, ok, via, by}
TOLD_FILE = 'news-told.json'  # <conf>: the last version told as «update available» (Telegram once per version)
EVERY = 1800  # a13-122 (owner 04.12: every half hour; was 3600) s between two fetches (a fetch that reached the network, good or bad)
RETRY_NOVPN = 600  # s: no VPN carried at the last try - nothing was sent; look again after this
CHECK_GAP = 60  # s between two «Проверить сейчас» of the owner
RUN_STALE = 120  # s: a fetch process older than this is gone (15 + 15 + 8 s of requests at most)
FLASH_EVERY = 86400  # s: the flash copy is written at most once a day (and only when the content changed)
MAX_BYTES = 32768
HDR_MAX = 16384  # the response headers (curl -D -) before the body
MAX_ITEMS = 20
MAX_TEXT = 240
MAX_DEPTH = 16
TIMEOUT = 15
HOST = 'raw.githubusercontent.com'
BASE = 'https://' + HOST + '/HomenSAI/homensai-gl-mt6000-auto-vpn/main/news/'
NEWS_URL = BASE + 'news.json'
LATEST_URL = BASE + 'latest.json'
SOURCE = 'github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/news'
UA = 'Mozilla/5.0'  # generic: no product name, no version, no router id
DOH_HOST = 'dns.google'
DOH_ADDRESS = '8.8.8.8'
_NAME = re.compile(r'(?=.{1,100}\Z)[A-Za-z0-9](?:[A-Za-z0-9-]{0,62}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,62}[A-Za-z0-9])?)*\Z')


def doh_url(name):
    """The DNS-over-HTTPS question for the A record of a host name (a plain DNS name only) -> URL | None."""
    if not isinstance(name, str) or _NAME.match(name) is None:
        return None
    return 'https://' + DOH_HOST + '/resolve?name=' + name + '&type=A'


DOH_URL = doh_url(HOST)
EGRESS_FRESH = 90  # s: the product's Telegram rule for <ram>/egress.json (telegram_report.EGRESS_FRESH)
KINDS = ('work', 'ready', 'important', 'info')
CHANNELS = ('stable', 'alpha')
BYS = ('tick', 'page', 'owner')
WHYS = ('no-vpn', 'net', 'size', 'format', 'http')
LINK_PREFIX = ('https://github.com/HomenSAI', 'https://homensai.github.io')
STAGE = {'alpha': 0, 'beta': 1, 'rc': 2}
_VER = re.compile(r'([0-9]{1,4})\.([0-9]{1,4})\.([0-9]{1,4})(?:-(alpha|beta|rc)([0-9]{1,4}))?(?:-([0-9]{1,5}))?\Z')
_ISO = re.compile(r'([0-9]{4})-([0-9]{2})-([0-9]{2})T([0-9]{2}):([0-9]{2}):([0-9]{2})Z\Z')
_DAY = re.compile(r'([0-9]{4})-([0-9]{2})-([0-9]{2})\Z')
_ID = re.compile(r'[A-Za-z0-9._-]{1,64}\Z')
_TAG = re.compile(r'[A-Za-z0-9._-]{1,64}\Z')
_HEX = re.compile(r'[0-9a-fA-F]{64}\Z')
_SIG = re.compile(r'[A-Za-z0-9+/=._:-]{1,4096}\Z')
_REST = re.compile(r'[A-Za-z0-9._~/#?=&+-]*\Z')
_ETAG = re.compile(r'(?:W/)?"[A-Za-z0-9._:+/=-]{1,128}"\Z')
_DEV = re.compile(r'[A-Za-z0-9_.-]{1,15}\Z')
_EGRESS = re.compile(r'ov[wo][0-9]{1,2}\Z')
_BAD_TEXT = re.compile('[\x00-\x1f\x7f<>�\ud800-\udfff]')


def _str(v):
    return v if isinstance(v, str) else None


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def version_key(v):
    """'2.1.0-alpha12-110' -> [2, 1, 0, 0, 12, 110] (major, minor, patch, stage alpha 0 / beta 1 / rc 2 / release 3, stage number, package
    revision); anything else -> None."""
    if not isinstance(v, str) or len(v) > 40:
        return None
    m = _VER.match(v)
    if m is None:
        return None
    return [int(m.group(1)), int(m.group(2)), int(m.group(3)), STAGE[m.group(4)] if m.group(4) else 3, int(m.group(5) or 0),
            int(m.group(6) or 0)]


def version_cmp(a, b):
    """-1 / 0 / 1, None when one is no version."""
    ka, kb = version_key(a), version_key(b)
    if ka is None or kb is None:
        return None
    return (ka > kb) - (ka < kb)


def range_parse(spec):
    """'' -> ['all']; '<X' -> ['lt', X]; '>=X' -> ['ge', X]; 'X..Y' (X <= Y, both inclusive) -> ['in', X, Y]; else None."""
    if spec is None or spec == '':
        return ['all']
    if not isinstance(spec, str) or len(spec) > 90:
        return None
    if spec[:2] == '>=':
        return ['ge', spec[2:]] if version_key(spec[2:]) is not None else None
    if spec[:1] == '<':
        return ['lt', spec[1:]] if version_key(spec[1:]) is not None else None
    a, sep, b = spec.partition('..')
    if sep and version_key(a) is not None and version_key(b) is not None and version_cmp(a, b) <= 0:
        return ['in', a, b]
    return None


def in_range(spec, installed):
    """The item is for this installed version (an unknown installed version sees only the items for everyone)."""
    r = range_parse(spec)
    if r is None:
        return False
    if r[0] == 'all':
        return True
    if version_key(installed) is None:
        return False
    if r[0] == 'lt':
        return version_cmp(installed, r[1]) < 0
    if r[0] == 'ge':
        return version_cmp(installed, r[1]) >= 0
    return version_cmp(installed, r[1]) >= 0 and version_cmp(installed, r[2]) <= 0


def _dim(y, m):
    if m == 2:
        return 29 if y % 4 == 0 and (y % 100 != 0 or y % 400 == 0) else 28
    return 30 if m in (4, 6, 9, 11) else 31


def _ymd_ok(y, m, d):
    return 1970 <= y <= 2999 and 1 <= m <= 12 and 1 <= d <= _dim(y, m)


def date_ok(s):
    """'YYYY-MM-DDTHH:MM:SSZ', a real date and time."""
    m = _ISO.match(s) if isinstance(s, str) else None
    if m is None:
        return False
    y, mo, d, h, mi, se = (int(x) for x in m.groups())
    return _ymd_ok(y, mo, d) and h <= 23 and mi <= 59 and se <= 59


def day_ok(s):
    """'YYYY-MM-DD', a real date."""
    m = _DAY.match(s) if isinstance(s, str) else None
    return m is not None and _ymd_ok(int(m.group(1)), int(m.group(2)), int(m.group(3)))


def link_ok(s):
    """Only https://github.com/HomenSAI[/...] and https://homensai.github.io[/...]; the rest of the path from a plain set (no '%', no '..',
    no '@', no space, no quote)."""
    if not isinstance(s, str) or len(s) > 300:
        return False
    for p in LINK_PREFIX:
        if s == p:
            return True
        if s.startswith(p + '/'):
            rest = s[len(p) + 1:]
            return '..' not in rest and _REST.match(rest) is not None
    return False


def text_ok(s):
    """Plain text: 1..MAX_TEXT characters, not only spaces, no control character, no '<' / '>' (no HTML), no replacement character."""
    return isinstance(s, str) and 0 < len(s) <= MAX_TEXT and s.strip(' ') != '' and _BAD_TEXT.search(s) is None


def clean_item(x):
    """One news item -> the stored form (every value a string) or None (dropped)."""
    if not isinstance(x, dict):
        return None
    iid, kind, date = x.get('id'), x.get('kind'), x.get('date')
    if not isinstance(iid, str) or _ID.match(iid) is None or kind not in KINDS or not date_ok(date):
        return None
    ver = x.get('version')
    ver = '' if ver is None else ver
    if not isinstance(ver, str) or (ver != '' and version_key(ver) is None):
        return None
    rng = x.get('for')
    rng = '' if rng is None else rng
    if not isinstance(rng, str) or range_parse(rng) is None:
        return None
    ch = x.get('channel')
    ch = '' if ch is None else ch
    if ch not in ('',) + CHANNELS:
        return None
    link = x.get('link')
    link = '' if link is None else link
    if not isinstance(link, str) or (link != '' and not link_ok(link)):
        return None
    until = x.get('until')
    until = '' if until is None else until
    if not isinstance(until, str) or (until != '' and not day_ok(until)):
        return None
    tx = x.get('text')
    if tx == []:
        tx = {}
    if not isinstance(tx, dict):
        return None
    text = {}
    for lang in ('ru', 'en'):
        v = tx.get(lang)
        if v is None or v == '':
            text[lang] = ''
        elif text_ok(v):
            text[lang] = v
        else:
            return None
    if text['ru'] == '' and text['en'] == '':
        return None
    return {'id': iid, 'kind': kind, 'date': date, 'version': ver, 'for': rng, 'channel': ch, 'text': text, 'link': link, 'until': until}


def _depth_ok(body):
    """The nesting of [ and { outside the strings is at most MAX_DEPTH (the twins' decoders give up at different depths)."""
    depth, instr, esc = 0, False, False
    for c in body:
        if instr:
            if esc:
                esc = False
            elif c == '\\':
                esc = True
            elif c == '"':
                instr = False
        elif c == '"':
            instr = True
        elif c in '[{':
            depth += 1
            if depth > MAX_DEPTH:
                return False
        elif c in ']}':
            depth -= 1
    return True


def _surrogate(x):
    """A lone UTF-16 surrogate anywhere (\\ud800 escapes): the Lua decoder refuses such a file, so the reference does too."""
    if isinstance(x, str):
        return re.search('[\ud800-\udfff]', x) is not None
    if isinstance(x, list):
        return any(_surrogate(v) for v in x)
    if isinstance(x, dict):
        return any(_surrogate(k) or _surrogate(v) for k, v in x.items())
    return False


def _decode(body):
    """body -> (object, None) | (None, 'size' | 'format')."""
    if not isinstance(body, str):
        return None, 'format'
    if len(body.encode('utf-8', 'replace')) > MAX_BYTES:
        return None, 'size'
    if '�' in body or not _depth_ok(body):
        return None, 'format'
    try:
        x = json.loads(body)
    except (ValueError, RecursionError):
        return None, 'format'
    if not isinstance(x, dict) or _surrogate(x):
        return None, 'format'
    v = x.get('v')
    if not _num(v) or v != VERSION:
        return None, 'format'
    return x, None


def parse_news(body):
    """news.json text -> ({v, updated, items}, None, entries read) | (None, why, 0)."""
    x, why = _decode(body)
    if x is None:
        return None, why, 0
    items = x.get('items')
    if items == {}:
        items = []
    if not isinstance(items, list):
        return None, 'format', 0
    out, seen = [], set()
    for it in items[:MAX_ITEMS]:
        c = clean_item(it)
        if c is not None and c['id'] not in seen:
            seen.add(c['id'])
            out.append(c)
    upd = x.get('updated')
    return {'v': VERSION, 'updated': upd if date_ok(upd) else '', 'items': out}, None, min(len(items), MAX_ITEMS)


def clean_channel(x):
    """One channel of latest.json -> {version, tag, date, link, sha256 ('' = none), sig ('' = none)} or None (the channel is dropped)."""
    if not isinstance(x, dict):
        return None
    ver, tag, date, link = x.get('version'), x.get('tag'), x.get('date'), x.get('link')
    if version_key(ver) is None or not isinstance(tag, str) or _TAG.match(tag) is None or not (day_ok(date) or date_ok(date)) \
            or not link_ok(link):
        return None
    sha, sig = x.get('sha256'), x.get('sig')
    sha, sig = (None if sha == '' else sha), (None if sig == '' else sig)  # the stored form: '' = none
    if sha is not None and (not isinstance(sha, str) or _HEX.match(sha) is None):
        return None
    if sig is not None and (not isinstance(sig, str) or _SIG.match(sig) is None):
        return None
    return {'version': ver, 'tag': tag, 'date': date, 'link': link, 'sha256': (sha or '').lower(), 'sig': sig or ''}


def parse_latest(body):
    """latest.json text -> ({v, updated, channels}, None) | (None, why)."""
    x, why = _decode(body)
    if x is None:
        return None, why
    ch = x.get('channels')
    if ch == []:
        ch = {}
    if not isinstance(ch, dict):
        return None, 'format'
    out = {}
    for name in CHANNELS:
        c = clean_channel(ch.get(name))
        if c is not None:
            out[name] = c
    upd = x.get('updated')
    return {'v': VERSION, 'updated': upd if date_ok(upd) else '', 'channels': out}, None


def allowed(setting):
    """The channels offered as an update: 0 = stable only (the default), 1 = stable and alpha."""
    return ['stable', 'alpha'] if setting == 1 else ['stable']


def update_for(latest, installed, setting):
    """The newest version of an allowed channel above the installed one -> dict(channel, version, tag, date, link, sha256, sig) or None
    (an unknown installed version is offered nothing)."""
    ik = version_key(installed)
    chans = latest.get('channels') if isinstance(latest, dict) else None
    if ik is None or not isinstance(chans, dict):
        return None
    best, bk = None, None
    for name in allowed(setting):
        c = chans.get(name)
        k = version_key(c.get('version')) if isinstance(c, dict) else None
        if k is None or k <= ik or (bk is not None and k <= bk):
            continue
        best, bk = dict(c, channel=name), k
    return best


def show_items(news, installed, setting, day):
    """The items the page shows now: not past `until` (day = today 'YYYY-MM-DD' UTC, None = unknown), `for` matches the installed version,
    a `ready` item only of an allowed channel and only above the installed version."""
    items = news.get('items') if isinstance(news, dict) else None
    out = []
    for it in items if isinstance(items, list) else []:
        if not isinstance(it, dict):
            continue
        if it.get('until') and isinstance(day, str) and day > it['until']:
            continue
        if not in_range(it.get('for') or '', installed):
            continue
        if it.get('kind') == 'ready':
            if it.get('channel') and it['channel'] not in allowed(setting):
                continue
            c = version_cmp(it.get('version'), installed)
            if c is not None and c <= 0:
                continue
        out.append(it)
    return out


def etag_ok(s):
    return isinstance(s, str) and _ETAG.match(s) is not None


def http_split(out):
    """curl -D - output -> (status, etag | None, body) or (None, None, None) (no complete header block)."""
    if not isinstance(out, str):
        return None, None, None
    i = out.find('\r\n\r\n')
    if i < 0 or i > HDR_MAX:
        return None, None, None
    lines = out[:i].split('\r\n')
    m = re.match(r'HTTP/[0-9.]{1,3} ([0-9]{3})(?: |\Z)', lines[0])
    if m is None:
        return None, None, None
    etag = None
    for ln in lines[1:]:
        k, sep, v = ln.partition(':')
        if sep and k.strip(' \t').lower() == 'etag':
            v = v.strip(' \t')
            etag = v if etag_ok(v) else None
    return int(m.group(1)), etag, out[i + 4:]


def public_ipv4(s):
    """A dotted IPv4 of the public internet (no private, loopback, link-local, CGNAT, test, multicast or reserved range)."""
    m = re.match(r'(0|[1-9][0-9]{0,2})\.(0|[1-9][0-9]{0,2})\.(0|[1-9][0-9]{0,2})\.(0|[1-9][0-9]{0,2})\Z', s) if isinstance(s, str) else None
    if m is None:
        return False
    a, b, c, d = (int(x) for x in m.groups())
    if max(a, b, c, d) > 255:
        return False
    if a in (0, 10, 127) or a >= 224:
        return False
    if (a == 100 and 64 <= b <= 127) or (a == 169 and b == 254) or (a == 172 and 16 <= b <= 31) or (a == 192 and b == 168):
        return False
    if (a == 192 and b == 0 and c in (0, 2)) or (a == 198 and b in (18, 19)) or (a == 198 and b == 51 and c == 100) \
            or (a == 203 and b == 0 and c == 113):
        return False
    return True


def doh_address(body):
    """The first public A record of a dns.google JSON answer, or None (the product's Telegram rule, telegram_report.doh_address)."""
    if not isinstance(body, str) or len(body) > MAX_BYTES or not _depth_ok(body):
        return None
    try:
        x = json.loads(body)
    except (ValueError, RecursionError):
        return None
    if not isinstance(x, dict) or not _num(x.get('Status')) or x['Status'] != 0 or not isinstance(x.get('Answer'), list):
        return None
    for a in x['Answer']:
        if isinstance(a, dict) and _num(a.get('type')) and a['type'] == 1 and public_ipv4(a.get('data')):
            return a['data']
    return None


def egress_pick(data, now):
    """<ram>/egress.json of «Свой VPN» -> the device of a live module tunnel (ovwN / ovoN, its answer and the file at most EGRESS_FRESH s
    old by the module's clock, never from the future by more than 5 s) or None. The rule of the product's Telegram (egress_carrier)."""
    def fresh(v):
        return _num(v) and v == v and v <= now + 5 and now - v <= EGRESS_FRESH
    if not isinstance(data, dict) or not isinstance(data.get('devs'), list) or not fresh(data.get('up')):
        return None
    for e in data['devs']:
        if isinstance(e, dict) and isinstance(e.get('dev'), str) and _EGRESS.match(e['dev']) and fresh(e.get('ok')):
            return e['dev']
    return None


def gl_dev(text):
    """`ubus call network.interface.<GL client> status` -> its tunnel device when the client is up, else None."""
    if not isinstance(text, str) or len(text) > 65536:
        return None
    try:
        x = json.loads(text)
    except (ValueError, RecursionError):
        return None
    if not isinstance(x, dict) or x.get('up') is not True:
        return None
    d = x.get('l3_device') if isinstance(x.get('l3_device'), str) else x.get('device')
    return d if isinstance(d, str) and _DEV.match(d) else None


def fetch_argv(dev, url, ip, etag):
    """One HTTPS GET of a news file bound to the tunnel device, the name pinned to the address resolved through the tunnel; the headers
    come first on stdout (-D -)."""
    argv = ['curl', '-q', '-sS', '--http1.1', '--proto', '=https', '--max-redirs', '0', '--connect-timeout', '8', '-m', str(TIMEOUT),
            '--max-filesize', str(MAX_BYTES), '-4', '--interface', 'if!' + dev, '--resolve', HOST + ':443:' + ip, '-A', UA, '-D', '-']
    if etag_ok(etag):
        argv += ['-H', 'If-None-Match: ' + etag]
    return argv + [url]


def doh_argv(dev, name=None):
    """The A record of a name (default: the news host) through the tunnel: DNS over HTTPS to dns.google pinned to 8.8.8.8, bound to the
    device -> argv | None (not a plain host name)."""
    url = doh_url(HOST if name is None else name)
    if url is None:
        return None
    return ['curl', '-q', '-sS', '--http1.1', '--proto', '=https', '--max-redirs', '0', '--connect-timeout', '5', '-m', '8',
            '--max-filesize', str(MAX_BYTES), '-4', '--interface', 'if!' + dev, '--resolve', DOH_HOST + ':443:' + DOH_ADDRESS, '-A', UA,
            '-H', 'Accept: application/dns-json', url]


def due(st, now, by):
    """-> (allowed, wait s). tick / page: not while a fetch runs (RUN_STALE), else EVERY s after the last try (RETRY_NOVPN when it found
    no VPN); owner: not while a fetch runs, else CHECK_GAP s after the last owner check."""
    st = st if isinstance(st, dict) else {}
    run = st.get('run')
    if _num(run) and 0 <= now - run < RUN_STALE:
        return False, int(RUN_STALE - (now - run)) + 1
    if by == 'owner':
        own = st.get('own')
        if _num(own) and 0 <= now - own < CHECK_GAP:
            return False, int(CHECK_GAP - (now - own)) + 1
        return True, 0
    last = st.get('u')
    if not _num(last) or now < last:
        return True, 0
    gap = RETRY_NOVPN if st.get('why') == 'no-vpn' else EVERY
    if now - last >= gap:
        return True, 0
    return False, int(gap - (now - last)) + 1


def today(wall):
    """The UTC day of a wall clock ('YYYY-MM-DD'), None for a clock before 2020 (not synchronised)."""
    if not _num(wall) or wall < 1577836800:
        return None
    return time.strftime('%Y-%m-%d', time.gmtime(int(wall)))
