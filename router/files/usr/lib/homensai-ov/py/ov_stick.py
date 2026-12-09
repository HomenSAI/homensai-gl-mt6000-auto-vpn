# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-111 stick TRUST (owner 29.11 21:45 «-109 stick scope KEEPS all three: INDEX.html + AI-recovery section, PIN with
Telegram recovery, «Флешка» page»; owner 29.11 14:38 «PIN: 4-digit action gate with lockout, recovery ONLY via Telegram, PIN setup requires
Telegram»; owner 30.11 «-111 keeps stick trust A/C, PIN, «Флешка» page, INDEX.html»; BACKLOG-110 item 3). Lua twin: lua/ov_stick.lua.

The stick identity of -110 (ov_usb ident_*, codes 413-415) gets TRUST:
  * trust modes (owner 29.11 21:37 «A: verified -> nothing asked; C: anything unverified -> warning, the owner decides»), applied to the
    stick: A (the default) = a stick this router marked as trusted before (STICK-ID.json in its host folder, a keyed digest with the
    router key <conf>/usb-stick-key.json that never leaves the router) is trusted again silently (VPN-OWN-620); any other new or changed
    stick waits for the owner. C = every new or changed stick waits for the owner, the mark is not looked at. In both modes: the very
    first stick and the stick «Подготовить флешку» just prepared (the owner typed the word) are taken as in -110, the same stick is the
    same stick; a waiting stick is never written, never checked (fsck), never read beyond its small mark file.
  * the PIN (4 digits, <conf>/usb-pin.json: an HMAC-SHA256 of the PIN with a random salt - the PIN itself is never stored, logged, echoed,
    put on the stick or into Telegram): when it is set, «use this stick», «forget the stick», the trust mode, «Подготовить флешку» and
    «Безопасно извлечь» need it. 5 wrong PINs (page and Telegram together) -> a pause of 15 min, every next pause twice as long up to 6 h;
    the pause survives a reboot (a new boot starts the pause again in full). Setting a PIN needs Telegram configured (the only recovery).
  * Telegram (owner 30.11 «Telegram: read commands + actions with PIN and confirmation»): with a PIN set, an unknown stick makes the bot ask
    «новая флешка … использовать? ответьте PIN» (VPN-OWN-621); the product's Telegram round reads the answers of the OWNER chat only
    (<ram>/tg-in.json, written by telegram_report / telegram.lua; the PIN message is deleted from the chat), the daemon checks the PIN
    and applies the answer to the stick that waits NOW (a stale answer is refused). A forgotten PIN: a one-time code of 8 characters sent to
    the owner chat (VPN-OWN-627, 15 min, once, burnt after 5 errors, at most 3 an hour and 10 a day), typed on the page with the new PIN.
  * a stick swapped while it is in use: the writer compares the USB device of the disk (sysfs path + serial) before EVERY step's batches;
    another serial = VPN-OWN-622, nothing more is written to it, the next look decides about the new stick (the LAN is never touched).
  * INDEX.html (HomenSAI/INDEX.html on the stick, static, readable on a PC without the router): what the module keeps there and how to
    restore, with the ready prompt for a neural network; written when its text changes (at most once an hour: the time is to the hour).
  * the history of the sticks seen (<conf>/usb-stick-hist.json, at most 12, only the LAST 4 characters of a serial), the page view.
  * «Безопасно извлечь» (eject): the writer writes this step's batches, gives the USB power control back and unmounts the partitions of
    the disk in use (VPN-OWN-631).
Codes VPN-OWN-620..632."""
import hashlib
import hmac
import json
import os
import re
import time

import ov_codes
import ov_exec
import ov_usb as U

C = ov_codes.code

TRUST_FILE = 'usb-trust.json'  # <conf> {v, mode: 'A' | 'C'}
PIN_FILE = 'usb-pin.json'  # <conf> {v, salt, hash, t, fails, locks, lock_len, lock_b, lock_until}
RESET_FILE = 'usb-pin-reset.json'  # <ram> {v, salt, hash, until, tries, times: [wall ...]}
KEY_FILE = 'usb-stick-key.json'  # <conf> {v, k}: the router key of the stick marks (never on the stick)
HIST_FILE = 'usb-stick-hist.json'  # <conf> {v, items: [...]}
ASK_FILE = 'tg-ask.json'  # <ram> {v, token, t, c, e}: a Telegram question about the waiting stick is open (the Telegram round reads it);
#   c / e = the monotonic clock (uptime s) of its start / end: never the wall clock (security review 111 L-1: before NTP the wall clock
#   of the router may be days behind, an old message would look newer than the question)
IN_FILE = 'tg-in.json'  # <ram> {v, items: [{u, t, cmd, pin, k}], foreign, unbound}: the owner's answers (the Telegram round writes it);
#   k = the token of the question the answer REPLIED to (security review 111 L-1), unbound = PIN-like messages that replied to nothing
PIN_LOCK = 'usb-pin.lock'  # <ram> a directory (mkdir, pid inside, like the module lock): ONE PIN check at a time (security review 111 M-1)
PIN_WAIT = 10  # s a PIN check waits for another one; then VPN-OWN-633 and the attempt is neither checked nor counted
EJECT_FILE = 'usb-eject.json'  # <ram> {t}: «Безопасно извлечь» for the writer
MARK = 'STICK-ID.json'  # on the stick: HomenSAI/<host>/STICK-ID.json (no secret: an id and a keyed digest)
INDEX = 'INDEX.html'  # on the stick: HomenSAI/INDEX.html
V = 1
MODES = ('A', 'C')
PIN_FAILS = 5
LOCK_FIRST = 900  # s
LOCK_MAX = 6 * 3600  # s
RESET_LEN = 8
RESET_ALPHA = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'  # 32 characters: a byte % 32 is unbiased
RESET_TTL = 900  # s (15 min)
RESET_TRIES = 5
RESET_HOUR, RESET_DAY = 3, 10
ASK_TTL = 3600  # s: a Telegram question stays open this long (the monotonic clock; the answer must be a reply to the question)
IN_MAX = 8  # answers taken from one tg-in.json
EJECT_FRESH = 120  # s
HIST_MAX = 12
STATES = ('trusted', 'refused', 'unknown', 'forgotten', 'swapped', 'ejected')
HOWS = ('first', 'prepared', 'auto', 'page', 'telegram', 'setting', 'seen', 'swap', 'eject')
MARK_MAX = 1024
_HEX = re.compile(r'[0-9a-f]+\Z')
NOTE_CODES = frozenset(('VPN-OWN-620', 'VPN-OWN-621', 'VPN-OWN-622', 'VPN-OWN-630', 'VPN-OWN-631'))  # the writer's codes (ov_usb.NOTE_CODES)


# ---------------------------------------------------------------------------------------------------------------- hashes (Lua: pure)
def sha256_hex(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def hmac_hex(key, msg):
    """HMAC-SHA256 of two texts (the Lua twin computes it in pure Lua: the same bytes)."""
    return hmac.new(key.encode('utf-8'), msg.encode('utf-8'), hashlib.sha256).hexdigest()


def same(a, b):
    return isinstance(a, str) and isinstance(b, str) and hmac.compare_digest(a, b)


def _hexok(v, n):
    return isinstance(v, str) and len(v) == n and _HEX.match(v) is not None


def _int(v, lo, hi, dflt=0):
    return int(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and v == int(v) and lo <= v <= hi else dflt


# ---------------------------------------------------------------------------------------------------------------- the trust mode
def trust_mode(x):
    """<conf>/usb-trust.json -> 'A' (the default) | 'C'."""
    return 'C' if isinstance(x, dict) and x.get('v') == V and x.get('mode') == 'C' else 'A'


def decide(known, idn, mode, warn, pin_set, prepared, marked):
    """-> 'adopt' (no identity yet / taken silently) | 'adopt-said' (after «Забыть флешку») | 'same' | 'trust-a' (mode A: our mark is
    valid, VPN-OWN-620) | 'unknown' (waits for the owner). The setting usb_warn_new 0 (adopt any stick) counts only without a PIN."""
    if known is None:
        return 'adopt'
    if known.get('forgot') == 1:
        return 'adopt-said'
    if U.ident_same(known, idn):
        return 'same'
    if prepared:
        return 'adopt'
    if not warn and not pin_set:
        return 'adopt'
    if mode == 'A' and marked:
        return 'trust-a'
    return 'unknown'


# ---------------------------------------------------------------------------------------------------------------- the PIN
def pin_ok(pin):
    return isinstance(pin, str) and re.match(r'[0-9]{4}\Z', pin) is not None


def pin_hash(salt, pin):
    return hmac_hex(salt, 'pin:' + pin)


def pin_make(salt, pin, wall):
    return {'v': V, 'salt': salt, 'hash': pin_hash(salt, pin), 't': _int(wall, 0, 10 ** 12), 'fails': 0, 'locks': 0, 'lock_len': 0,
            'lock_b': '', 'lock_until': 0}


def pin_clean(x):
    """<conf>/usb-pin.json -> the record or None (no PIN)."""
    if not isinstance(x, dict) or x.get('v') != V or not _hexok(x.get('salt'), 32) or not _hexok(x.get('hash'), 64):
        return None
    b = x.get('lock_b')
    return {'v': V, 'salt': x['salt'], 'hash': x['hash'], 't': _int(x.get('t'), 0, 10 ** 12), 'fails': _int(x.get('fails'), 0, 99),
            'locks': _int(x.get('locks'), 0, 99), 'lock_len': _int(x.get('lock_len'), 0, LOCK_MAX),
            'lock_b': b if isinstance(b, str) and re.match(r'[A-Za-z0-9-]{0,64}\Z', b) else '',
            'lock_until': _int(x.get('lock_until'), 0, 10 ** 12)}


def lock_for(locks):
    """The pause after the n-th lock in a row (0 = the first): 15 min, 30, 60, 120, 240, 360 (6 h)."""
    n = LOCK_FIRST
    for _ in range(max(0, locks)):
        n *= 2
        if n >= LOCK_MAX:
            return LOCK_MAX
    return min(n, LOCK_MAX)


def lock_rebase(rec, boot, now):
    """A pause of another boot (a reboot) starts again in full in this boot (the monotonic clock starts anew) -> the record."""
    rec = dict(rec)
    if rec['lock_len'] > 0 and rec['lock_b'] != (boot or ''):
        rec['lock_b'] = boot or ''
        rec['lock_until'] = int(now) + rec['lock_len']
    return rec


def lock_left(rec, now):
    return max(0, rec['lock_until'] - int(now)) if rec['lock_len'] > 0 else 0


def pin_try(rec, pin, boot, now):
    """One PIN attempt -> (result, the record to save, n). result 'ok' (n 0) | 'wrong' (n = attempts left) | 'lock' (this attempt started
    a pause of n s) | 'locked' (a pause runs: n s left; the attempt is not counted)."""
    rec = lock_rebase(rec, boot, now)
    left = lock_left(rec, now)
    if left > 0:
        return 'locked', rec, left
    if rec['lock_len'] > 0:  # the pause is over
        rec['lock_len'], rec['lock_until'], rec['lock_b'] = 0, 0, ''
    if pin_ok(pin) and same(pin_hash(rec['salt'], pin), rec['hash']):
        rec['fails'], rec['locks'] = 0, 0
        return 'ok', rec, 0
    rec['fails'] += 1
    if rec['fails'] >= PIN_FAILS:
        n = lock_for(rec['locks'])
        rec['locks'] = min(99, rec['locks'] + 1)
        rec['fails'], rec['lock_len'], rec['lock_b'], rec['lock_until'] = 0, n, boot or '', int(now) + n
        return 'lock', rec, n
    return 'wrong', rec, PIN_FAILS - rec['fails']


# ---------------------------------------------------------------------------------------------------------------- the reset code
def reset_code(raw):
    """8 random bytes -> the one-time code (RESET_ALPHA, no 0 O 1 I)."""
    return ''.join(RESET_ALPHA[b % 32] for b in bytearray(raw[:RESET_LEN])) if raw and len(raw) >= RESET_LEN else None


def reset_norm(text):
    """What the owner typed (any case, spaces, a dash) -> the code or None."""
    if not isinstance(text, str) or len(text) > 32:
        return None
    s = text.upper().replace(' ', '').replace('-', '')
    return s if re.match(r'[A-HJ-NP-Z2-9]{8}\Z', s) else None


def reset_clean(x):
    """<ram>/usb-pin-reset.json -> {'times': [...], 'code': {salt, hash, until, tries} | None}."""
    out = {'times': [], 'code': None}
    if not isinstance(x, dict) or x.get('v') != V:
        return out
    out['times'] = [int(t) for t in (x.get('times') if isinstance(x.get('times'), list) else []) if _int(t, 1, 10 ** 12)][-RESET_DAY:]
    if _hexok(x.get('salt'), 32) and _hexok(x.get('hash'), 64) and _int(x.get('until'), 1, 10 ** 12):
        out['code'] = {'salt': x['salt'], 'hash': x['hash'], 'until': int(x['until']), 'tries': _int(x.get('tries'), 0, 99)}
    return out


def reset_store(r):
    out = {'v': V, 'times': list(r['times'])}
    if r['code'] is not None:
        out.update(r['code'])
    return out


def reset_rate(times, wall):
    """-> (allowed, the times kept): at most RESET_HOUR codes an hour and RESET_DAY a day."""
    w = int(wall)
    kept = [t for t in times if 0 <= w - t < 86400]
    return len([t for t in kept if w - t < 3600]) < RESET_HOUR and len(kept) < RESET_DAY, kept


def reset_try(r, text, now):
    """-> (result, r): 'ok' (the code is used up) | 'none' | 'expired' | 'format' | 'wrong' | 'burnt' (5 errors: the code is gone)."""
    r = {'times': list(r['times']), 'code': dict(r['code']) if r['code'] else None}
    c = r['code']
    if c is None:
        return 'none', r
    if int(now) > c['until']:
        r['code'] = None
        return 'expired', r
    code = reset_norm(text)
    if code is not None and same(hmac_hex(c['salt'], 'reset:' + code), c['hash']):
        r['code'] = None
        return 'ok', r
    c['tries'] += 1
    if c['tries'] >= RESET_TRIES:
        r['code'] = None
        return 'burnt', r
    return ('format' if code is None else 'wrong'), r


# ---------------------------------------------------------------------------------------------------------------- the stick mark
def mark_msg(idn, mid):
    parts = idn.get('parts') or {}
    uu = ','.join(parts[k] for k in sorted(parts, key=int)) if parts else idn.get('uuid', '')
    return 'hs-stick-v1|%s|%d|%s|%s|%s' % (idn.get('serial', ''), idn.get('size_mb', 0), idn.get('model', ''), uu, mid)


def mark_text(key, idn, mid):
    """The text of HomenSAI/<host>/STICK-ID.json (no secret: an id and a keyed digest bound to this stick's serial, size, model and UUIDs)."""
    return '{"id":"%s","mac":"%s","v":1}\n' % (mid, hmac_hex(key, mark_msg(idn, mid)))


def mark_ok(key, idn, text):
    """The stick's mark was made by THIS router for THIS stick."""
    if not _hexok(key, 64) or not isinstance(text, str) or len(text) > MARK_MAX or not isinstance(idn, dict):
        return False
    try:
        x = json.loads(text)
    except ValueError:
        return False
    if not isinstance(x, dict) or x.get('v') != 1 or not _hexok(x.get('id'), 16) or not _hexok(x.get('mac'), 64):
        return False
    return same(hmac_hex(key, mark_msg(idn, x['id'])), x['mac'])


def key_clean(x):
    return x['k'] if isinstance(x, dict) and x.get('v') == V and _hexok(x.get('k'), 64) else None


# ---------------------------------------------------------------------------------------------------------------- the history
def _hent(x):
    if not isinstance(x, dict) or x.get('state') not in STATES or x.get('how') not in HOWS:
        return None
    out = {'state': x['state'], 'how': x['how']}
    for k, n in (('sn', 4), ('vendor', 32), ('model', 32), ('label', 32)):
        out[k] = U._idtext(x.get(k), n)
    out['size_mb'] = _int(x.get('size_mb'), 0, 10 ** 9)
    out['weak'] = 1 if x.get('weak') == 1 else 0
    for k in ('first', 'last'):
        v = x.get(k)
        out[k] = v if isinstance(v, str) and re.match(r'[0-9]{4}-[0-9]{2}-[0-9]{2}\Z', v) else ''
    return out


def hist_clean(x):
    items = x.get('items') if isinstance(x, dict) and x.get('v') == V and isinstance(x.get('items'), list) else []
    return [e for e in (_hent(i) for i in items) if e is not None][:HIST_MAX]


def hist_add(items, idn, state, how, day):
    """The stick seen now -> the history (the newest first, one row per stick, at most HIST_MAX). -> the new list."""
    s = U.ident_short(idn)
    if s is None or state not in STATES or how not in HOWS:
        return list(items)
    key = (s['sn'], s['vendor'], s['model'], s['size_mb'])
    row, rest = None, []
    for e in items:
        if row is None and (e['sn'], e['vendor'], e['model'], e['size_mb']) == key:
            row = dict(e)
        else:
            rest.append(e)
    d = day if isinstance(day, str) and re.match(r'[0-9]{4}-[0-9]{2}-[0-9]{2}\Z', day) else ''
    if row is None:
        row = {'sn': s['sn'], 'vendor': s['vendor'], 'model': s['model'], 'size_mb': s['size_mb'], 'label': s['label'], 'weak': s['weak'],
               'first': d, 'last': d, 'state': state, 'how': how}
    else:
        row.update(state=state, how=how, label=s['label'])
        if d:
            row['last'] = d
            row['first'] = row['first'] or d
    return [row] + rest[:HIST_MAX - 1]


# ---------------------------------------------------------------------------------------------------------------- the Telegram answers
def _token_ok(v):
    return isinstance(v, str) and re.match(r'[A-Za-z0-9]{1,24}\Z', v) is not None


def in_clean(x):
    """<ram>/tg-in.json -> ([{u, t, cmd: 'pin' | 'no', pin, k}], foreign, unbound). Security review 111 L-1: an answer carries k = the
    token of the question it REPLIED to (the Telegram round binds it to the question message); one without k is never used. The wall
    time t is only kept for the record: the binding, not the clock, decides."""
    if not isinstance(x, dict) or x.get('v') != V:
        return [], 0, 0
    out = []
    for i in (x.get('items') if isinstance(x.get('items'), list) else [])[:IN_MAX * 4]:
        if not isinstance(i, dict) or i.get('cmd') not in ('pin', 'no') or not _token_ok(i.get('k')):
            continue
        e = {'u': _int(i.get('u'), 0, 2 ** 53), 't': _int(i.get('t'), 0, 10 ** 12), 'cmd': i['cmd'], 'k': i['k']}
        if i['cmd'] == 'pin':
            if not pin_ok(i.get('pin')):
                continue
            e['pin'] = i['pin']
        out.append(e)
    return out[:IN_MAX], _int(x.get('foreign'), 0, 10 ** 6), _int(x.get('unbound'), 0, 10 ** 6)


def ask_clean(x, clock):
    """<ram>/tg-ask.json -> {token, c, e} while it is open by the MONOTONIC clock (c <= clock <= e), else None (security review 111 L-1:
    the wall clock is never used: before NTP it can be far off; the file is in RAM, so the uptime of one boot compares)."""
    if not isinstance(x, dict) or x.get('v') != V or not _token_ok(x.get('token')):
        return None
    c, e = _int(x.get('c'), 0, 10 ** 12, -1), _int(x.get('e'), 1, 10 ** 12)
    if c < 0 or not e or not c <= int(clock) <= e:
        return None
    return {'token': x['token'], 'c': c, 'e': e}


def stick_words(idn):
    """The stick for the Telegram question: vendor model size label ..last4 (plain characters only, <= 60)."""
    s = U.ident_short(idn)
    if s is None:
        return ''
    w = ' '.join(p for p in (s['vendor'], s['model'], ('%d MB' % s['size_mb']) if s['size_mb'] else '', s['label'],
                             ('..' + s['sn']) if s['sn'] else '') if p)
    return U._idtext(w, 60)


# ---------------------------------------------------------------------------------------------------------------- the page view
def view(mode, pin, reset, hist, known, boot, now, ask):
    """status.stick for the page «Флешка» (never a hash, a salt, a code or a whole serial)."""
    out = {'mode': mode, 'pin': 1 if pin is not None else 0, 'hist': hist}
    if pin is not None:
        rec = lock_rebase(pin, boot, now)
        out['pin_t'] = pin['t']
        left = lock_left(rec, now)
        if left > 0:
            out['locked'] = left
        else:
            out['tries'] = PIN_FAILS - (pin['fails'] if pin['lock_len'] == 0 else 0)
    if reset is not None and reset.get('code') is not None and reset['code']['until'] > int(now):
        out['reset'] = reset['code']['until'] - int(now)
    k = U.ident_view(known) if isinstance(known, dict) and known.get('forgot') != 1 else None
    if k is not None:
        out['known'] = k
    if ask:
        out['ask'] = 1
    return out


# ---------------------------------------------------------------------------------------------------------------- INDEX.html
def esc(s):
    return str(s).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('"', '&quot;').replace("'", '&#39;')


KEPT_FILES = (
    ('&lt;host&gt;/events.log, events.log.1 … .4', 'журнал событий модуля (коды VPN-OWN с расшифровкой в базе ошибок)',
     'the event journal of the module (VPN-OWN codes, decoded in the error database)'),
    ('&lt;host&gt;/transitions-history.jsonl', 'история переходов: каналы, серверы, время без интернета', 'the transition history: channels, servers, time without internet'),
    ('&lt;host&gt;/trans-log.json, transitions.json, diag-ctl.json', 'копии состояния переходов и диагностики', 'copies of the transition state and the diagnostics'),
    ('&lt;host&gt;/mirror/ (+ history/)', 'настройки модуля, очищенные от секретов, и их прежние версии (список серверов model.json - только текущий + один дубль model-prev.json)', 'the module settings cleaned of secrets and their older versions (the server list model.json - only the current + one duplicate model-prev.json)'),
    ('&lt;host&gt;/days/ГГГГ-ММ-ДД/state-1s/ЧЧ.jsonl', 'посекундный регистратор состояния', 'the 1-second state recorder'),
    ('&lt;host&gt;/glog/', 'журнал состояний золотого правила (до мс)', 'the state journal of the golden rule (to the ms)'),
    ('&lt;host&gt;/recovery/ (раздел HSKIT)', 'аварийный комплект: программа восстановления, пакет, зашифрованные настройки, README-RECOVERY.txt',
     'the recovery kit: the recovery program, the package, the encrypted settings, README-RECOVERY.txt'),
    ('&lt;host&gt;/STICK-ID.json', 'метка доверия этой флешки (не секрет: число и цифровая подпись роутера)',
     'the trust mark of this stick (no secret: an id and the digest of the router)'))
AI_PROMPT_RU = ('Ты помогаешь восстановить домашний роутер GL.iNet с модулем HomenS.AI «Свой VPN». Я прикладываю содержимое папки HomenSAI '
                'с его USB-флешки. 1) Сначала прочитай INDEX.html и README-RECOVERY.txt. 2) Восстанови картину: модель, прошивка, версия '
                'пакета, что происходило в последние дни, когда и почему был последний сбой (events.log, transitions-history.jsonl, '
                'state-1s), ссылайся на файлы и время. 3) Предложи диагноз и режим восстановления (только пакет / пакет + настройки / '
                'полное). 4) Дай план по шагам: каждая команда отдельно, что она делает и как проверить. Всегда сначала hs-recover.sh '
                '--check. Ничего не меняй без моего подтверждения; никогда не делай сброс к заводским настройкам и не меняй адрес LAN; '
                'не проси у меня пароли и ключи в чат.')
AI_PROMPT_EN = ('You help restore a home GL.iNet router with the HomenS.AI «Own VPN» module. I attach the folder HomenSAI of its USB stick. '
                '1) First read INDEX.html and README-RECOVERY.txt. 2) Rebuild the picture: model, firmware, package version, what happened '
                'in the last days, when and why the last failure was (events.log, transitions-history.jsonl, state-1s), citing files and '
                'times. 3) Propose a diagnosis and a recovery mode (package only / package + settings / full). 4) Give a step-by-step plan: '
                'one command at a time, what it does and how to check it. Always run hs-recover.sh --check first. Change nothing without '
                'my confirmation; never factory-reset and never change the LAN address; never ask me for passwords or keys in the chat.')
TRUST_WORDS = {'trusted': ('доверенная', 'trusted'), 'unknown': ('ждёт решения владельца', 'waits for the owner'),
               'refused': ('не используется', 'not used')}


def index_html(info):
    """The static offline page HomenSAI/INDEX.html (RU + EN, no script, no secret, every value escaped). info: {host, version, hour
    (YYYY-MM-DD HH:00 UTC or ''), stick (ident_short or None), trust ('trusted' | ...), mode ('A' | 'C')}."""
    host = esc(U._idtext(info.get('host'), 64) or '-')
    ver = esc(U._idtext(info.get('version'), 64) or '-')
    hour = esc(info.get('hour') or '-')
    s = info.get('stick') if isinstance(info.get('stick'), dict) else {}
    stick = esc(' '.join(p for p in (s.get('vendor', ''), s.get('model', ''), ('%d MB' % s['size_mb']) if s.get('size_mb') else '',
                                     s.get('label', ''), ('..' + s['sn']) if s.get('sn') else '') if p) or '-')
    tw = TRUST_WORDS.get(info.get('trust'), ('-', '-'))
    mode = 'A' if info.get('mode') != 'C' else 'C'
    rows = ''.join('<tr><td><code>%s</code></td><td>%s<br><i>%s</i></td></tr>\n' % (a, b, c) for a, b, c in KEPT_FILES)
    return ('<!doctype html>\n<html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">\n'
            '<title>HomenS.AI - флешка роутера / router stick</title>\n'
            '<style>body{font:15px/1.5 system-ui,sans-serif;max-width:56rem;margin:1rem auto;padding:0 1rem;color:#1d2433;background:#fff}'
            'table{border-collapse:collapse;width:100%%}td,th{border:1px solid #c9d1dc;padding:.35rem .5rem;vertical-align:top;text-align:left}'
            'code,pre{background:#f1f4f8;padding:0 .2rem}pre{white-space:pre-wrap;padding:.6rem}i{color:#4a5568}'
            '@media (prefers-color-scheme:dark){body{background:#111722;color:#e3e8f0}td,th{border-color:#3a4558}code,pre{background:#1c2433}i{color:#a7b2c3}}'
            '</style></head><body>\n'
            '<h1>HomenS.AI Auto VPN - флешка роутера <span lang="en">/ the router stick</span></h1>\n'
            '<p>Эта страница открывается с флешки на любом компьютере без роутера и без сети. '
            '<i lang="en">This page opens from the stick on any computer, without the router and without a network.</i></p>\n'
            '<h2>Паспорт <span lang="en">/ Passport</span></h2>\n<table>\n'
            '<tr><th>Роутер <i>router</i></th><td><code>%s</code></td></tr>\n'
            '<tr><th>Версия пакета <i>package</i></th><td><code>%s</code></td></tr>\n'
            '<tr><th>Страница обновлена <i>updated</i></th><td>%s</td></tr>\n'
            '<tr><th>Флешка <i>stick</i></th><td>%s</td></tr>\n'
            '<tr><th>Доверие <i>trust</i></th><td>%s <i>%s</i> · режим <i>mode</i> %s</td></tr>\n</table>\n'
            '<h2>Что модуль хранит здесь <span lang="en">/ What the module keeps here</span></h2>\n'
            '<p>Папка <code>HomenSAI/%s/</code> (&lt;host&gt;). <i>The folder of this router.</i></p>\n<table>\n%s</table>\n'
            '<h2>Безопасность <span lang="en">/ Security</span></h2>\n'
            '<p>Секретов в открытом виде на флешке нет: ключи VPN, пароли, токен Telegram и PIN-код сюда не пишутся; копия настроек '
            'с секретами только зашифрована фразой восстановления владельца. PIN-код защищает действия на роутере, а не файлы на флешке. '
            '<i>No secret is kept here in clear: VPN keys, passwords, the Telegram token and the PIN are never written here; the settings copy '
            'with secrets is only encrypted with the owner\'s recovery phrase. The PIN guards the actions on the router, not the files.</i></p>\n'
            '<h2>Восстановление <span lang="en">/ Recovery</span></h2>\n<ol>\n'
            '<li>Перепрошить ту же прошивку GL с сохранением настроек, без сброса к заводским. <i>Reflash the same GL firmware keeping the '
            'settings, never a factory reset.</i></li>\n'
            '<li>Вставить флешку, по ssh: <code>sh hs-recover.sh --check</code> из папки recovery (раздел HSKIT). <i>Plug the stick in; over '
            'ssh run the check first.</i></li>\n'
            '<li>Режимы: только пакет · пакет + настройки (нужна фраза владельца) · полное. Подробно: README-RECOVERY.txt. <i>Modes: package '
            'only · package + settings (the owner phrase) · full; details in README-RECOVERY.txt.</i></li>\n</ol>\n'
            '<h2>Восстановление с помощью нейросети <span lang="en">/ Recovery with a neural network</span></h2>\n'
            '<p>Приложите папку HomenSAI к чату нейросети и вставьте промпт. Не отправляйте в чат пароли, ключи и фразу восстановления. '
            '<i>Attach the folder HomenSAI to the chat of a neural network and paste the prompt. Never send passwords, keys or the recovery '
            'phrase to the chat.</i></p>\n<pre lang="ru">%s</pre>\n<pre lang="en">%s</pre>\n'
            '<p><a href="https://homensai.com">homensai.com</a> · Serhii Khomenko · HomenS.AI</p>\n</body></html>\n'
            % (host, ver, hour, stick, esc(tw[0]), esc(tw[1]), mode, host, rows, esc(AI_PROMPT_RU), esc(AI_PROMPT_EN)))


# ================================================================================================================ the App side
# Called from ov_main (both twins): app = the App (daemon, writer or the RPC process). Never raises into the caller's tick beyond what
# the caller already guards (the writer step / usb_tick catch and count every error, M-032).
def _rj(app, name, ram=False):
    return ov_exec.read_json(app.r(name) if ram else app.p(name))


def _boot(app):
    try:
        b = app.ctx.boot_id()
    except (OSError, AttributeError):
        b = None
    return b if isinstance(b, str) and re.match(r'[A-Za-z0-9-]{1,64}\Z', b) else ''


def _rand_hex(n):
    return os.urandom(n).hex()


def tg_ready(app):
    """Telegram configured for the inbound answers: enabled and the owner's own PRIVATE chat - a positive numeric id (a channel name never
    answers; security review 111 L-2: a group id (negative) is refused - every member could answer or read the reset code there; an
    answer is taken only when the sender id equals the chat id, i.e. the owner himself). Tests: STICK_TG."""
    forced = getattr(app, 'STICK_TG', None)
    if forced is not None:
        return bool(forced)
    vals = []
    for k in ('homensai_vpn.main.telegram_enabled', 'homensai_vpn.main.telegram_chat'):
        try:
            rc, out, _ = app.ctx.run(['uci', '-q', 'get', k])
        except Exception:  # noqa: BLE001 - no uci = no Telegram
            return False
        vals.append(out.strip() if rc == 0 and isinstance(out, str) else '')
    return vals[0] == '1' and re.match(r'[1-9][0-9]{0,19}\Z', vals[1]) is not None


def hist_note(app, idn, state, how):
    """One history row (flash, written only when the list changes)."""
    try:
        items = hist_clean(_rj(app, HIST_FILE))
        new = hist_add(items, idn, state, how, app.usb_day())
        if new != items:
            ov_exec.write_json(app.p(HIST_FILE), {'v': V, 'items': new}, sync=True)
    except (OSError, ValueError, TypeError):
        pass


def _host(app):
    try:
        with open(app.USB_HOST, 'r') as f:
            return f.read()
    except (OSError, UnicodeDecodeError):
        return ''


def mark_read(app, picked):
    """The writer: the mark file of a stick NOT used yet - read only (no folder made, never through a link, <= MARK_MAX) -> text | None."""
    flags = os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0) | getattr(os, 'O_NOFOLLOW', 0)
    try:
        dfd = os.open(picked['dir'], flags)
    except OSError:
        return None
    try:
        dev = os.fstat(dfd).st_dev
        for part in (U.TOP, U.host_dir(_host(app))):
            st = app.usb_lstat(part, dfd)
            if st is None or st['type'] != 'dir' or st['dev'] != dev:
                return None
            nfd = os.open(part, flags, dir_fd=dfd)
            os.close(dfd)
            dfd = nfd
        return app._usb_read_small(dfd, dev, MARK, MARK_MAX)
    except (OSError, U.Unsafe):
        return None
    finally:
        os.close(dfd)


def check(app, picked, now):
    """The writer's look at a picked stick it does not use yet (replaces the -110 usb_stick_check body) -> None (taken as usual) or the
    state of a stick NOT used (why unknown / refused)."""
    idn = app.usb_stick_ident(picked)
    known = U.stick_clean(ov_exec.read_json(app.p(U.STICK_FILE)))
    prep = U.prepared_same(app._usb_prepared, idn, U.disk_of(picked['dev']))
    pin = pin_clean(_rj(app, PIN_FILE))
    mode = trust_mode(_rj(app, TRUST_FILE))
    marked = False
    if mode == 'A' and known is not None and known.get('forgot') != 1 and not prep and not U.ident_same(known, idn):
        key = key_clean(_rj(app, KEY_FILE))
        marked = key is not None and mark_ok(key, idn, mark_read(app, picked))
    dec = decide(known, idn, mode, U.warn_setting(app.settings.get('usb_warn_new')), pin is not None, prep, marked)
    day = app.usb_day()
    if dec == 'same':
        rec = dict(known, v=U.STICK_V)
        if known.get('seen') != day and day is not None:
            rec['seen'] = day
            hist_note(app, idn, 'trusted', 'seen')  # at most once a day
        if not known.get('parts') and idn.get('parts'):
            rec['parts'] = idn['parts']  # critic -110 M-1
        if rec != dict(known, v=U.STICK_V):
            app.usb_stick_save(rec)
        return None
    if prep:
        app._usb_prepared = None
    if dec in ('adopt', 'adopt-said', 'trust-a'):
        app.usb_stick_save(dict(idn, v=U.STICK_V, **({'seen': day} if day else {})))
        if dec == 'adopt-said':
            app.usb_say(C('OWN-USB-STICK-SAVED'), [['do', 'adopt'], ['new', U.ident_text(idn)], ['dev', picked['dev']]])
        if dec == 'trust-a':
            app.usb_say(C('OWN-USB-TRUST-AUTO'), [['dev', picked['dev']], ['new', U.ident_text(idn)], ['was', U.ident_text(known)]])
        hist_note(app, idn, 'trusted', 'prepared' if prep else 'auto' if dec == 'trust-a' else 'first' if known is None or dec == 'adopt-said'
                  else 'setting')
        app._usb_unk = None
        ask_close(app)
        return None
    key = U.ident_key(idn)
    sett = U.setting(app.settings.get('usb_logs'))
    ref = ov_exec.read_json(app.r(U.REFUSED_FILE))
    unk = {'token': 'u%d' % int(now), 'dev': picked['dev'], 'new': U.ident_short(idn), 'was': U.ident_short(known)}
    if isinstance(ref, dict) and ref.get(picked['dev']) == key:
        return app._usb_state({'target': 'ram' if sett == 2 else 'internal', 'why': 'refused', 'unk': dict(unk, refused=1)})
    code = None
    if app._usb_unk != (picked['dev'], key):  # once per inserted stick
        app._usb_unk = (picked['dev'], key)
        ov_exec.write_json(app.r(U.UNKNOWN_FILE), dict(unk, key=key, ident=idn), sync=False)
        code = app.usb_say(C('OWN-USB-UNKNOWN'), [['dev', picked['dev']], ['new', U.ident_text(idn)], ['was', U.ident_text(known)],
                                                  ['seen', known.get('seen')], ['weak', idn['weak']], ['mode', mode]])
        hist_note(app, idn, 'unknown', 'seen')
        tg = pin is not None and tg_ready(app)
        if tg:
            w = app.ctx.wall()
            w = int(w) if isinstance(w, (int, float)) and not isinstance(w, bool) else 0
            c = int(app.ctx.clock())  # security review 111 L-1: the window by the monotonic clock, never the wall clock
            ov_exec.write_json(app.r(ASK_FILE), {'v': V, 'token': unk['token'], 't': w, 'c': c, 'e': c + ASK_TTL}, sync=False)
        if tg:  # the Telegram question (the page question is VPN-OWN-413 itself); q = the question the answer must reply to (L-1)
            app.usb_say(C('OWN-USB-TRUST-ASK'), [['dev', picked['dev']], ['mode', mode], ['tg', 1], ['pin', 1], ['stick', stick_words(idn)],
                                                 ['q', unk['token']]])
    else:
        pend = ov_exec.read_json(app.r(U.UNKNOWN_FILE))
        if isinstance(pend, dict) and isinstance(pend.get('token'), str):
            unk['token'] = pend['token']
    return app._usb_state({'target': 'ram' if sett == 2 else 'internal', 'why': 'unknown', 'unk': unk}, code)


def ask_close(app):
    try:
        os.remove(app.r(ASK_FILE))
    except OSError:
        pass


def pin_lock(app, wait=None):
    """Security review 111 M-1: ONE PIN check at a time across every process (each rpcd call is its own process; the daemon reads the
    Telegram answers): a directory <ram>/usb-pin.lock made by mkdir with the holder's pid inside, like the module lock; a dead holder's
    lock is taken over atomically (App.lock_break). Re-entrant in one process (set_pin -> pin_gate). The wait runs on the real
    monotonic clock (never the test's frozen ctx clock). -> True when held."""
    depth = getattr(app, '_pin_depth', 0)
    if depth > 0:
        app._pin_depth = depth + 1
        return True
    wait = PIN_WAIT if wait is None else wait
    path = app.r(PIN_LOCK)
    t0 = time.monotonic()
    while True:
        try:
            os.mkdir(path, 0o700)
        except FileExistsError:
            try:
                with open(os.path.join(path, 'pid')) as f:
                    pid = f.read().strip()
            except OSError:
                pid = ''
            if (pid and not os.path.exists('/proc/' + pid)) or (not pid and app._age(path) > 10):
                app.lock_break(path, pid)  # the holder is dead: a stale lock never blocks the PIN for good
                continue
            if time.monotonic() - t0 >= wait:
                return False
            time.sleep(0.02)
            continue
        except OSError:
            return False  # no RAM directory: nothing is checked (never an unserialized check)
        try:
            with open(os.path.join(path, 'pid'), 'w') as f:
                f.write(str(os.getpid()))
        except OSError:
            pass
        app._pin_depth = 1
        return True


def pin_unlock(app):
    depth = getattr(app, '_pin_depth', 0)
    if depth > 1:
        app._pin_depth = depth - 1
        return
    if depth == 1:
        for fn in (lambda: os.remove(os.path.join(app.r(PIN_LOCK), 'pid')), lambda: os.rmdir(app.r(PIN_LOCK))):
            try:
                fn()
            except OSError:
                pass
    app._pin_depth = 0


def pin_busy(app, where):
    """VPN-OWN-633: another PIN check holds the lock - this attempt was neither checked nor counted (security review 111 M-1)."""
    return app.say(C('OWN-USB-PIN-BUSY'), [['where', where]])


def pin_gate(app, pin, where):
    """A trust-changing action: no PIN set -> None (allowed: the page confirmation is the confirmation); a PIN set -> None when it is right,
    else the refusal code said (VPN-OWN-632 needed / 624 wrong / 625 locked / 633 busy). The PIN is never a field of any line.
    Security review 111 M-1: the read, the check and the write of usb-pin.json are ONE step under the PIN lock (pin_lock): parallel
    requests are checked one after another, every wrong one is counted on flash BEFORE its answer goes out, so the 5-try limit and the
    pause hold against any number of simultaneous attempts."""
    if pin_clean(_rj(app, PIN_FILE)) is None:
        return None
    if pin is None or pin == '':
        return app.say(C('OWN-USB-PIN-NEEDED'), [['where', where]])
    if not pin_lock(app):
        return pin_busy(app, where)
    try:
        rec = pin_clean(_rj(app, PIN_FILE))  # read again under the lock: the record another check just wrote
        if rec is None:
            return None
        res, rec2, n = pin_try(rec, pin if isinstance(pin, str) else '', _boot(app), app.ctx.clock())
        if rec2 != rec:
            refusal = app.owner_write_refused('setting')
            if refusal:
                return refusal
            ov_exec.write_json(app.p(PIN_FILE), rec2, sync=True)  # the pause survives a reboot; counted before the answer
    finally:
        pin_unlock(app)
    if res == 'ok':
        return None
    if res == 'wrong':
        return app.say(C('OWN-USB-PIN-WRONG'), [['where', where], ['left', n]])
    return app.say(C('OWN-USB-PIN-LOCKED'), [['where', where], ['minutes', (n + 59) // 60], ['new', 1 if res == 'lock' else 0]])


def ask(app, do, token, pin=None, via='page'):
    """«Использовать эту флешку» (accept) / «Не использовать» (refuse) / «Забыть флешку» (forget): -110 usb_stick_ask + the PIN of
    accept and forget (refuse only lowers the trust: no PIN) + the history; via = page | telegram."""
    def refused(why):
        return app.say(C('OWN-USB-STICK-REFUSED'), [['do', do if do in U.STICK_DO else None], ['why', why], ['via', via]])
    if do not in U.STICK_DO:
        return refused('do')
    if U.setting(app.settings.get('usb_logs')) == 0:
        return refused('off')
    refusal = app.owner_write_refused('setting')
    if refusal:
        return refusal
    pend = ov_exec.read_json(app.r(U.UNKNOWN_FILE))
    if do != 'forget':
        if not isinstance(pend, dict) or U.ident_clean(pend.get('ident')) is None or not isinstance(pend.get('dev'), str):
            return refused('none')
        if not isinstance(token, str) or token != pend.get('token'):
            return refused('key')
    if do in ('accept', 'forget'):
        gate = pin_gate(app, pin, via)
        if gate is not None:
            return gate
    if do == 'forget':
        known = U.stick_clean(ov_exec.read_json(app.p(U.STICK_FILE)))
        app.usb_stick_save({'v': U.STICK_V, 'forgot': 1})
        if isinstance(known, dict) and known.get('forgot') != 1:
            hist_note(app, known, 'forgotten', via)
        new = None
    else:
        idn = U.ident_clean(pend['ident'])
        new = U.ident_text(idn)
        if do == 'accept':
            day = app.usb_day()
            app.usb_stick_save(dict(idn, v=U.STICK_V, **({'seen': day} if day else {})))
            hist_note(app, idn, 'trusted', via)
        else:
            ref = ov_exec.read_json(app.r(U.REFUSED_FILE))
            ref = dict(ref) if isinstance(ref, dict) else {}
            ref[pend['dev']] = pend.get('key') if isinstance(pend.get('key'), str) else U.ident_key(idn)
            ov_exec.write_json(app.r(U.REFUSED_FILE), ref, sync=False)
            hist_note(app, idn, 'refused', via)
    try:
        os.remove(app.r(U.UNKNOWN_FILE))
    except OSError:
        pass
    ask_close(app)
    ov_exec.write_json(app.r(U.STICK_POKE), {'do': do, 't': app.ctx.clock()}, sync=False)
    return app.say(C('OWN-USB-STICK-SAVED'), [['do', do], ['new', new], ['via', via]])


def answers(app):
    """The daemon, every loop: the owner's Telegram answers (<ram>/tg-in.json, removed at once) -> the waiting stick. A question past its
    time is closed. -> the codes said."""
    said = []
    path = app.r(IN_FILE)
    x = ov_exec.read_json(path) if os.path.exists(path) else None
    if x is not None or os.path.exists(path):
        try:
            os.remove(path)
        except OSError:
            pass
    clock = app.ctx.clock()  # security review 111 L-1: the question's window by the monotonic clock
    q = ask_clean(ov_exec.read_json(app.r(ASK_FILE)), clock)
    if q is None and os.path.exists(app.r(ASK_FILE)):
        ask_close(app)
    if x is None:
        return said
    items, foreign, unbound = in_clean(x)
    if q is not None:  # an answer bound to an older question (closed since): never applied to the stick that waits now
        unbound += len([i for i in items if i['k'] != q['token']])
        items = [i for i in items if i['k'] == q['token']]
    if foreign:
        said.append(app.say(C('OWN-USB-TG-FOREIGN'), [['n', foreign]]))
    if unbound:  # L-1 / L-3: PIN-like messages that did not reply to the open question: deleted from the chat, never used
        said.append(app.say(C('OWN-USB-TG-UNBOUND'), [['n', unbound], ['open', 1 if q else 0]]))
    for i in items:
        if q is None:  # an answer to a question that is closed now: never applied
            said.append(app.say(C('OWN-USB-STICK-REFUSED'), [['do', 'accept' if i['cmd'] == 'pin' else 'refuse'], ['why', 'none'],
                                                             ['via', 'telegram']]))
            break
        if i['cmd'] == 'no':
            said.append(ask(app, 'refuse', q['token'], None, 'telegram'))
        else:
            said.append(ask(app, 'accept', q['token'], i['pin'], 'telegram'))
        q = ask_clean(ov_exec.read_json(app.r(ASK_FILE)), clock)
        if q is None:
            break  # answered (or no stick waits any more): the rest of the answers are not used
    return said


def set_pin(app, req):
    """RPC ownvpn usb_pin {text: set | clear | reset-ask | reset, token: the current PIN (set over a PIN, clear) or the reset code, name:
    the new PIN} -> {done, code}. Setting a PIN needs Telegram configured (owner 29.11 14:38: the only recovery)."""
    what, cur, new = req.get('text'), req.get('token'), req.get('name')
    def no(why):
        return {'done': False, 'code': app.say(C('OWN-USB-PIN-REFUSED'), [['do', what if what in ('set', 'clear', 'reset-ask', 'reset') else None],
                                                                          ['why', why]])}
    if what not in ('set', 'clear', 'reset-ask', 'reset'):
        return no('do')
    refusal = app.owner_write_refused('setting')
    if refusal:
        return {'done': False, 'code': refusal}
    if not pin_lock(app):  # security review 111 M-1: the PIN record and the reset code change one request at a time
        return {'done': False, 'code': pin_busy(app, 'page')}
    try:
        return _set_pin_locked(app, what, cur, new, no)
    finally:
        pin_unlock(app)


def _set_pin_locked(app, what, cur, new, no):
    rec = pin_clean(_rj(app, PIN_FILE))
    w = app.ctx.wall()
    w = int(w) if isinstance(w, (int, float)) and not isinstance(w, bool) else 0
    now = app.ctx.clock()
    if what == 'reset-ask':
        if rec is None:
            return no('none')
        if not tg_ready(app):
            return no('telegram')
        r = reset_clean(_rj(app, RESET_FILE, True))
        ok, kept = reset_rate(r['times'], w)
        if not ok:
            return no('rate')
        code = reset_code(os.urandom(RESET_LEN))
        salt = _rand_hex(16)
        r = {'times': kept + [w], 'code': {'salt': salt, 'hash': hmac_hex(salt, 'reset:' + code), 'until': int(now) + RESET_TTL, 'tries': 0}}
        ov_exec.write_json(app.r(RESET_FILE), reset_store(r), sync=False)
        app._stick_secret = code[:4] + '-' + code[4:]  # the Telegram ring item only (notice); never a journal field
        try:
            said = app.say(C('OWN-USB-PIN-RESET-SENT'), [['minutes', RESET_TTL // 60]])
        finally:
            app._stick_secret = None
        return {'done': True, 'code': said}
    if not pin_ok(new) and what != 'clear':
        return no('format')
    if what == 'reset':
        r = reset_clean(_rj(app, RESET_FILE, True))
        res, r2 = reset_try(r, cur, now)
        ov_exec.write_json(app.r(RESET_FILE), reset_store(r2), sync=False)
        if res != 'ok':
            return no('code-' + res)
        old = rec
    elif rec is not None:
        gate = pin_gate(app, cur if isinstance(cur, str) else '', 'page')
        if gate is not None:
            return {'done': False, 'code': gate}
        old = rec
    else:
        if what == 'clear':
            return no('none')
        if not tg_ready(app):
            return no('telegram')
        old = None
    if what == 'clear':
        try:
            os.remove(app.p(PIN_FILE))
        except OSError:
            pass
        ask_close(app)
        return {'done': True, 'code': app.say(C('OWN-USB-PIN-SET'), [['do', 'clear']])}
    ov_exec.write_json(app.p(PIN_FILE), pin_make(_rand_hex(16), new, w), sync=True)
    return {'done': True, 'code': app.say(C('OWN-USB-PIN-SET'), [['do', 'reset' if what == 'reset' else 'change' if old else 'set']])}


def set_mode(app, mode, pin):
    """RPC ownvpn usb_trust {text: A | C, token: the PIN} -> {done, code}."""
    if mode not in MODES:
        return {'done': False, 'code': app.say(C('OWN-USB-PIN-REFUSED'), [['do', 'mode'], ['why', 'do']])}
    refusal = app.owner_write_refused('setting')
    if refusal:
        return {'done': False, 'code': refusal}
    gate = pin_gate(app, pin, 'page')
    if gate is not None:
        return {'done': False, 'code': gate}
    ov_exec.write_json(app.p(TRUST_FILE), {'v': V, 'mode': mode}, sync=True)
    return {'done': True, 'code': app.say(C('OWN-USB-TRUST-MODE'), [['mode', mode]])}


def eject_ask(app, pin):
    """RPC ownvpn usb_eject {token: the PIN} -> {done, code}: the request for the writer (RAM)."""
    if U.setting(app.settings.get('usb_logs')) == 0:
        return {'done': False, 'code': app.say(C('OWN-USB-EJECTED'), [['ok', 0], ['why', 'off']])}
    gate = pin_gate(app, pin, 'page')
    if gate is not None:
        return {'done': False, 'code': gate}
    ov_exec.write_json(app.r(EJECT_FILE), {'t': app.ctx.clock()}, sync=False)
    return {'done': True, 'code': None}


def status(app):
    """status.stick (the RPC process / the daemon: reads the flash and RAM files of this module, writes nothing)."""
    clock = app.ctx.clock()
    return view(trust_mode(_rj(app, TRUST_FILE)), pin_clean(_rj(app, PIN_FILE)), reset_clean(_rj(app, RESET_FILE, True)),
                hist_clean(_rj(app, HIST_FILE)), U.stick_clean(ov_exec.read_json(app.p(U.STICK_FILE))), _boot(app), clock,
                ask_clean(_rj(app, ASK_FILE, True), clock) is not None)


# ---------------------------------------------------------------------------------------------------------------- the writer
def _sysfp(app, dev):
    """(the disk is in sysfs, [the real path of its SCSI device, the USB serial]) or (None, None) without a sysfs block list."""
    disk = U.disk_of(dev)
    if not disk or not os.path.isdir(app.USB_SYSDIR + '/block'):
        return None, None
    base = '%s/block/%s' % (app.USB_SYSDIR, disk)
    if not os.path.isdir(base):
        return False, None
    return True, [os.path.realpath(base + '/device'), app.usb_sys_ident(disk)[2]]


def swap(app, now):
    """The writer, every step BEFORE the batches: the stick in use is still the same USB device. Another serial = VPN-OWN-622 and the
    stick is left at once (nothing more is written); the same serial on another USB path (plugged out and in) or a stick without a serial
    = left silently; the next step looks again (the identity check decides). The disk gone from sysfs = the watchdog's loss at once.
    -> True when the stick was left."""
    cur = app._usb if isinstance(app._usb, dict) else {}
    if cur.get('target') != 'usb' or not cur.get('dev'):
        app._stick_fp = None
        return False
    here, fp = _sysfp(app, cur['dev'])
    if here is None:
        return False
    if here is False:
        app._stick_fp = None
        app.usb_watch_lost('gone', None, now)
        return True
    take = app._usb_take
    if getattr(app, '_stick_fp', None) is None or app._stick_fp[0] != take:
        app._stick_fp = [take, fp]
        return False
    old = app._stick_fp[1]
    if old == fp:
        return False
    app._stick_fp = None
    sett = U.setting(app.settings.get('usb_logs'))
    code = None
    if old[1] and fp[1] and old[1] != fp[1]:
        code = app.usb_say(C('OWN-USB-SWAPPED'), [['dev', cur['dev']], ['was', '..' + old[1][-4:]], ['new', '..' + fp[1][-4:]]])
    app.usb_pwr_release()
    if app._usb_lost_t is None and code is not None:
        app._usb_lost_t = now
    app._usb_next = now  # the next step looks (the identity check of the stick there now)
    app._usb_retry = 0
    app._usb_state({'target': 'ram' if sett == 2 else 'internal', 'why': 'swapped' if code else 'replug'}, code)
    return True


def _mkey(app):
    k = key_clean(_rj(app, KEY_FILE))
    if k is None:
        k = _rand_hex(32)
        ov_exec.write_json(app.p(KEY_FILE), {'v': V, 'k': k}, sync=True)
    return k


def index_info(app, cur):
    w = app.ctx.wall()
    hour = time.strftime('%Y-%m-%d %H:00 UTC', time.gmtime(int(w))) if isinstance(w, (int, float)) and not isinstance(w, bool) and w > 1.6e9 else ''
    known = U.stick_clean(ov_exec.read_json(app.p(U.STICK_FILE)))
    try:
        with open(app.OPKG_CONTROL, 'r') as f:
            ver = U.control_version(f.read()) or ''
    except (OSError, UnicodeDecodeError):
        ver = ''
    return {'host': U.host_dir(_host(app)), 'version': ver, 'hour': hour,
            'stick': U.ident_short(known) if isinstance(known, dict) and known.get('forgot') != 1 else None,
            'trust': 'trusted', 'mode': trust_mode(_rj(app, TRUST_FILE))}


def files(app, now):
    """The writer, after the kit: the trust mark of the stick in use (once per take, when missing or not ours) and INDEX.html (when its
    text changed). Any error = VPN-OWN-630 once per take (the logs go on)."""
    cur = app._usb if isinstance(app._usb, dict) else {}
    if cur.get('target') != 'usb' or not cur.get('dir') or not cur.get('sub'):
        return
    take = app._usb_take
    try:
        if getattr(app, '_stick_mtake', None) != take:
            app._stick_mtake = take
            idn = app.usb_stick_ident({'dev': cur['dev'], 'dir': cur['dir']})
            known = U.stick_clean(ov_exec.read_json(app.p(U.STICK_FILE)))
            if isinstance(known, dict) and known.get('forgot') != 1 and U.ident_same(known, idn):
                key = _mkey(app)
                dfd, dev = app.usb_base(cur['dir'], cur['sub'])
                try:
                    if not mark_ok(key, idn, app._usb_read_small(dfd, dev, MARK, MARK_MAX)):
                        app._usb_copy(dfd, dev, MARK, mark_text(key, idn, _rand_hex(8)), lambda n: n == MARK)
                finally:
                    os.close(dfd)
        text = index_html(index_info(app, cur))
        if getattr(app, '_stick_itext', None) != (take, text):
            dfd, dev = app.usb_base(cur['dir'], U.TOP)
            try:
                app._usb_copy(dfd, dev, INDEX, text, lambda n: n == INDEX)
            finally:
                os.close(dfd)
            app._stick_itext = (take, text)
    except (OSError, U.Unsafe, ValueError, TypeError) as e:
        if getattr(app, '_stick_ftake', None) != take:
            app._stick_ftake = take
            app.usb_say(C('OWN-USB-INDEX-FAILED'), [['error', type(e).__name__], ['dev', cur.get('dev')]])
        app._stick_itext = (take, None)


def eject(app, now):
    """The writer: «Безопасно извлечь» (fresh request only): the batches of this step are already written; the power control given back,
    every mounted partition of the disk in use unmounted (sync first); the stick is not taken again until it is plugged in again.
    -> True when a request was handled."""
    req = ov_exec.read_json(app.r(EJECT_FILE))
    if req is None:
        return False
    try:
        os.remove(app.r(EJECT_FILE))
    except OSError:
        pass
    t = req.get('t') if isinstance(req, dict) else None
    if not isinstance(t, (int, float)) or isinstance(t, bool) or abs(now - t) > EJECT_FRESH:
        return False
    cur = app._usb if isinstance(app._usb, dict) else {}
    disk = U.disk_of(cur.get('dev')) if cur.get('target') == 'usb' else None
    if not disk:
        app.usb_say(C('OWN-USB-EJECTED'), [['ok', 0], ['why', 'none']])
        return True
    app.usb_pwr_release()
    try:
        with open(app.USB_MOUNTS, 'r') as f:
            mtext = f.read()
    except (OSError, UnicodeDecodeError):
        mtext = ''
    dirs = [c['dir'] for c in U.mounts(mtext, app.USB_ROOTS) if U.disk_of(c['dev']) == disk]
    app.ctx.run(['sync'])
    bad = [d for d in dirs if app.ctx.run(['umount', d])[0] != 0]
    sett = U.setting(app.settings.get('usb_logs'))
    code = app.usb_say(C('OWN-USB-EJECTED'), [['ok', 0 if bad else 1], ['dev', cur.get('dev')], ['n', len(dirs) - len(bad)],
                                              ['why', 'busy' if bad else None]])
    app._usb_next = now + U.DETECT_EVERY
    app._usb_state({'target': 'ram' if sett == 2 else 'internal', 'why': 'ejected' if not bad else 'eject-busy'}, code)
    return True
