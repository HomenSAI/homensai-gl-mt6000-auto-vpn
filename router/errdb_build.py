# HomenS.AI Auto VPN · © 2026 Serhii Khomenko · https://homensai.com/ · https://github.com/HomenSAI
"""The compact error table of the router package, built from the pinned error database (vendor/errors, errors.lock).

Owner decision 15.11.2026 («как в Rent, вшить»): the router works offline, so the package carries a compact table
«former product code -> database code» (RU+EN only where texts are needed; UK/DE live on the database site). The
full description of every code is on https://homensai.github.io/ERROR-DATABASE/errors/<CODE>.

Format of TABLE (text, LF, UTF-8):
  # <comment>
  v <database version> <database commit> <sha256 of errors.VPN.json>
  n <namespace> <namespace number>                         (VPN 005)
  a <AREA> <area number> <entry 001>|<entry 002>|...        one line per area; an entry is the former codes of the record
                                                           with that number, comma separated (empty: no former code)
  t <former code> <RU short title>|<EN short title>        short titles for Telegram (TELEGRAM_TITLES only)
  s <former code> <former code of the replacement> <RU reason>|<EN reason>
                                                           a12-70 (owner 22.11.2026): the code is SUPERSEDED (record status
                                                           'superseded', superseded_by, superseded_reason): never deleted, old
                                                           journals still resolve; readers give superseded(code) and show the
                                                           code struck out with «code is invalid, replaced by X»
A former code ending in '*' is a family: it covers every code that starts with the part before the '*'; an exact
former code wins over a family, a longer family over a shorter one (errdb.py, lua/errdb.lua, error_db.inc.js).

The package build (build_ipk.selected_source_files) checks vendor/errors against errors.lock and refuses a TABLE that
differs from the one built here (PACKAGE-ERRDB-LOCK, PACKAGE-ERRDB-STALE). Regenerate: python router/errdb_build.py
(a12-71: it also rewrites the router/error_rows_extra.inc.js rows of the superseded codes from the database: superseded_rows;
a12-98: it also writes router/error_rows_db.inc.js, the titles / retired notes / missing rows of the page catalogue: db_rows_source).
"""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
VENDOR = ROOT.parent / 'vendor' / 'errors'
TABLE = 'www/luci-static/resources/homensai-vpn/errdb.txt'
NAMESPACE = 'VPN'
# Codes a Telegram report shows most often (monitor verdicts, switch results, service faults and the congestion lines):
# their short RU/EN title travels with the table so the message can say what the code means.
TELEGRAM_TITLES = ('CHECK-001', 'CLOCK-001', 'CONFIG-001', 'DNS-001', 'HISTORY-001', 'ROUTE-001', 'STORAGE-001',
                   'SWITCH-001', 'SWITCH-002', 'SWITCH-003', 'SYSTEM-001', 'TLS-001', 'VPN-001', 'VPN-002', 'VPN-003',
                   'VPN-004', 'VPN-MTU', 'WAN-001', 'CHANNEL-CONGESTED', 'CHANNEL-CONGESTED-ON', 'CHANNEL-CONGESTED-OFF',
                   # a12-54 (owner 18.11.2026): every Telegram message names its code with the title (errdb.code_line)
                   'PAIR-OUTSIDE-CHANGE-HELD', 'PAIR-OUTSIDE-CHANGE-ADOPTED', 'WRITER-UNRESOLVED-ALARM',
                   'VENDOR-BUSY-RTP-LOCK-DEAD', 'VENDOR-BUSY-RTP-LOCK-LIVE', 'VENDOR-BUSY-TUNNEL-SWITCH',
                   'VENDOR-BUSY-UNIDENTIFIED', 'VENDOR-BUSY-WORKERS', 'VENDOR-WORKER-BUSY', 'LANE-COUNTRY-CHANGED',
                   'LANE-COUNTRY-ONE-PROTOCOL', 'LANE-NO-SPARE-SERVER', 'LANE-PROTOCOLS-DIFFERENT-COUNTRIES',
                   'LANE-SECOND-PROTOCOL-MISSING', 'PREINSTALL-RESTORE-STARTED', 'TELEGRAM-TEST-DELIVERED',
                   'LANE-PROTOCOLS-DIFFERENT-TARGETS', 'LANE-TARGETS-UNREADABLE',
                   # a12-54 E1: the Telegram messages that printed no code and the released outside change
                   'PAIR-OUTSIDE-CHANGE-RELEASED', 'TELEGRAM-BOOT-CARRY', 'TELEGRAM-BOOT-ONLINE', 'TELEGRAM-REPORT-PERIOD',
                   'EXPERIMENT-PROGRESS', 'EXPERIMENT-FINISHED',
                   # a12-59: the WireGuard endpoint auto-correction notices
                   'WG-ENDPOINT-POOL-KEY-MISMATCH', 'WG-ENDPOINT-CORRECTED', 'WG-ENDPOINT-UNVERIFIED', 'WG-ENDPOINT-ROLLBACK',
                   # a12-63: the lost GL firewall zone notices
                   'FW3-TUNNEL-ZONE-MISSING', 'FW3-TUNNEL-ZONE-RESTORED',
                   # a12-65: the lane dead-server repair and the server change memory
                   'LANE-SERVER-REPAIR', 'LANE-SERVER-REPAIR-FAILED', 'LANE-SERVER-REPAIR-EXHAUSTED', 'WG-SERVER-NO-HANDSHAKE',
                   'SERVER-PICK-EXHAUSTED',
                   # a12-66 (SRV-NOHS): the WireGuard candidate refused by its probe handshake
                   'WG-SERVER-NO-ANSWER', 'WG-SERVER-HOST-SHARED', 'OVPN-SERVER-AUTH-FAILED', 'OVPN-SERVER-TLS-FAILED', 'OVPN-SERVER-NO-CONNECT', 'OVPN-SERVER-HOST-SHARED',
                   # a12-66 (owner 21.11.2026): dead servers - verdict and advice codes (server_health)
                   'ROLLBACK-GIVE-UP-AUTO-RESUME', 'PAIR-SAME-HOST',
                   'SERVER-DEAD', 'SERVER-DEAD-REPLACE', 'SERVER-DEAD-NO-ALTERNATIVE', 'SERVER-ALIVE-AGAIN',
                   'LANE-AUTO-NOT-FOUND', 'LANE-AUTO-REMAPPED', 'DNS-MARK-ON-LANE', 'NET-FREEZE-UNSUPPORTED',
                   # a12-70: the WireGuard probe verdicts, the account session limit, the dead data path, the pbr conflict
                   'WG-SERVER-SILENT', 'WG-SERVER-LOADED', 'SERVER-CHECK-CLOCK-UNSYNCED', 'ACCOUNT-SESSION-LIMIT-SUSPECTED',
                   'OVPN-AUTH-RETRY-PAUSED', 'TUNNEL-DATA-SILENT', 'LANES-PBR-CONFLICT', 'ACCOUNT-SESSION-BUDGET-FULL', 'OVPN-AUTH-CLIENT-HELD',
                   # a12-70 codes audit: SERVER-DEAD (VPN-SRV-057) is superseded by SERVER-FAILED-REPEATEDLY (VPN-SRV-070)
                   'SERVER-FAILED-REPEATEDLY',
                   # a12-70 (A70-DETECT): the data-plane verdict of Auto and its immediate full check
                   'DATAPLANE-SILENT', 'DATAPLANE-RECHECK',
                   # a12-70 (coordinator 22.11.2026): the stuck-after-hang fallback (VPN-PAIR-399/400) and the monitor self-restart (VPN-MON-080)
                   'PAIR-RECOVERY-FALLBACK', 'PAIR-RECOVERY-FALLBACK-NO-ROUTE', 'MONITOR-SELF-RESTART',
                   # a12-70 provider diagnosis (VPN-EXT, ext_detect.py / ext_provider.py)
                   'PROVIDER-LOGIN-RATE-LIMIT', 'PROVIDER-ACCOUNT-SESSION-LIMIT', 'PROVIDER-SERVER-SILENT-TO-KEY', 'PROVIDER-SERVER-OVERLOADED', 'PROVIDER-WIDE-OUTAGE', 'EXT-CHECK-STARTED', 'EXT-CHECK-FINISHED', 'EXT-CHECK-HOURLY-REVERTED',
                   # a12-70 external causes B / G / F (ext_isp.py, ext_devices.py, ext_sites.py)
                   'ISP-NO-INTERNET', 'ISP-CAPTIVE-PORTAL', 'ISP-BLOCKS-VPN-PROTOCOLS', 'ISP-DNS-BROKEN', 'ISP-LOSS-LATENCY', 'ISP-MTU-BLACK-HOLE', 'ISP-NTP-BLOCKED', 'ACCOUNT-BUSY-OTHER-DEVICES', 'SITE-BLOCKS-VPN', 'PROBE-TARGET-NOISY',
                   # a12-70 external causes G2 (ext_gl / ext_router / ext_uplink / ext_provider2)
                   'GL-WORKER-BUSY-LONG', 'GL-OVPN-LOGIN-STORM', 'GL-RULES-REWRITTEN', 'GL-SCRIPTS-CHANGED', 'GL-SETTINGS-CHANGED-OUTSIDE', 'GL-RPC-OVERLOADED', 'ROUTER-UNEXPLAINED-REBOOTS', 'ROUTER-MEMORY-FOREIGN', 'ROUTER-FLASH-FULL', 'ROUTER-OVERHEAT', 'UPLINK-WIFI-WEAK', 'UPLINK-WIFI-CHANGED', 'PROVIDER-API-BAD', 'PROVIDER-SERVER-RETIRED', 'PROVIDER-KEY-REJECTED', 'PROVIDER-TUNNEL-DNS', 'PROVIDER-ENDPOINT-MOVED',
                   # own VPN module (stage Б part 4, «Полное управление VPN»): the mode events the owner must see in
                   # Telegram (code + numeric code + decoding): setting saved, enabled, handed back to GL, return stuck,
                   # watchdog, all tunnels dead, account/proof suspicions, settings unreadable, orphans stopped
                   'OWN-MODE-CONFIRMED', 'OWN-MODE-OFF-SAVED', 'OWN-CONSENT-MISSING', 'OWN-ENABLED', 'OWN-RESTORED',
                   'OWN-GL-RESTORE-STUCK', 'OWN-GL-BACKUP-BAD', 'OWN-WATCHDOG', 'OWN-ALL-DEAD', 'OWN-CHANNEL-SWITCH',
                   'OWN-ACCOUNT-SUSPECT', 'OWN-OVPN-AUTH-ACCOUNT', 'OWN-PROOF-MISMATCH', 'OWN-SETTINGS-UNREADABLE',
                   'OWN-OVPN-ORPHAN',
                   # a12-97 T2: the codes of the new own-VPN Telegram notices carry their title too (code + numeric code + decoding)
                   'OWN-WALK-DONE', 'OWN-RECOVERED', 'OWN-RESTORE-ROLLED-BACK', 'OWN-RESTORE-GIVEN-UP', 'OWN-RETURN-NEEDS-OWNER',
                   'OWN-GL-HOLD', 'OWN-GL-HOLD-CONFIRMED', 'OWN-GL-HOLD-RELEASED', 'OWN-GL-RETAKEN', 'OWN-PERSIST-DAMAGED',
                   'OWN-PERSIST-WRITE-FAILED', 'OWN-DAEMON-CRASHLOOP', 'OWN-DAEMON-REARM', 'OWN-HOLD-WAIT', 'OWN-HOLD-LEFT',
                   'OWN-HOLD-BACK', 'OWN-GATE-BOARD', 'OWN-BOOT-KILLSWITCH')


def _vendor_module():
    sys.path.insert(0, str(ROOT.parent / 'scripts'))
    try:
        import vendor_errors
    finally:
        sys.path.pop(0)
    return vendor_errors


def _clean(text):
    text = ' '.join(str(text).split())
    if '|' in text:
        raise ValueError('ERRDB-TITLE-SEPARATOR')
    return text


def build(vendor=None):
    """Bytes of TABLE; ValueError('PACKAGE-ERRDB-LOCK: ...') when vendor/errors does not match errors.lock."""
    vendor = VENDOR if vendor is None else vendor
    v = _vendor_module()
    problems = v.check(Path(vendor))
    if problems:
        raise ValueError('PACKAGE-ERRDB-LOCK: ' + '; '.join(problems))
    lock = v.lock(Path(vendor))
    body = json.loads((Path(vendor) / ('errors.%s.json' % NAMESPACE)).read_text(encoding='utf-8'))
    space = body['namespaces'][NAMESPACE]
    areas = {}
    titles = {}
    superseded = []
    by_code = {raw['code']: raw for raw in body['codes']}
    for raw in body['codes']:
        ns, area, num = raw['code'].split('-')
        if ns != NAMESPACE or raw['number'] != '%s-%s-%s' % (space['number'], space['area_numbers'][area], num):
            raise ValueError('ERRDB-NUMBER-MISMATCH ' + raw['code'])
        areas.setdefault(area, {})[int(num)] = raw.get('aliases', [])
        for alias in raw.get('aliases', []):
            # a12-97 E-24: every own-VPN code too (its Telegram notices and summaries name any VPN-OWN code: code + numeric + decoding)
            if alias in TELEGRAM_TITLES or raw['code'].startswith('VPN-OWN-'):
                titles[alias] = (_clean(raw['title']['ru']), _clean(raw['title']['en']))
        if raw.get('status') == 'superseded':
            target = by_code.get(raw.get('superseded_by'))
            reason = raw.get('superseded_reason') or {}
            if not target or not target.get('aliases') or not raw.get('aliases') or not reason.get('ru') or not reason.get('en'):
                raise ValueError('ERRDB-SUPERSEDED-INCOMPLETE ' + raw['code'])
            # a12-71 (Nano b48aa0aa/d993c312 X1): the 's' row is keyed by an alias and the readers (errdb.py, lua/errdb.lua,
            # ui/error_db.js) match it exactly - a family alias 'X-*' would never resolve, so the first non-family alias is
            # taken (both for the former code and for the replacement) and a code without one stops the build
            former = next((a for a in raw['aliases'] if not a.endswith('*')), None)
            by = next((a for a in target['aliases'] if not a.endswith('*')), None)
            if former is None or by is None:
                raise ValueError('ERRDB-SUPERSEDED-FAMILY ' + raw['code'])
            superseded.append((former, by, _clean(reason['ru']), _clean(reason['en'])))
    lines = ['# HomenS.AI Auto VPN: former code -> %s code (HomenSAI/Error-database, vendor/errors). '
             'Generated by router/errdb_build.py, do not edit.' % NAMESPACE,
             'v %s %s %s' % (lock['version'], lock.get('commit', '-'), lock['files']['errors.%s.json' % NAMESPACE]),
             'n %s %s' % (NAMESPACE, space['number'])]
    for area, number in sorted(space['area_numbers'].items(), key=lambda kv: kv[1]):
        records = areas.get(area, {})
        top = max(records) if records else 0
        if any(n < 1 for n in records):
            raise ValueError('ERRDB-AREA-GAP ' + area)
        # a12-65 (STAGE2-COMMON: parallel branches take number ranges family max + offset): a number not in the database yet is an
        # empty entry (no former code) - the reader already treats an empty entry so; records are never renumbered here
        lines.append('a %s %s %s' % (area, number, '|'.join(','.join(records.get(i, [])) for i in range(1, top + 1))))
    for alias in TELEGRAM_TITLES:
        if alias in titles:
            lines.append('t %s %s|%s' % (alias, titles[alias][0], titles[alias][1]))
    for alias in titles:  # a12-97 E-24: the VPN-OWN titles not listed above, in database order
        if alias not in TELEGRAM_TITLES:
            lines.append('t %s %s|%s' % (alias, titles[alias][0], titles[alias][1]))
    for former, by, ru, en in superseded:
        lines.append('s %s %s %s|%s' % (former, by, ru, en))
    return ('\n'.join(lines) + '\n').encode('utf-8')


def sha256(data):
    return hashlib.sha256(data).hexdigest()


# a12-111 (owner 01.12.2026: «Базу ошибок интегрировать в пакет ... лежит файлом и к ней обращаются по мере работы; без интернета поиск
# по ключевым словам, по кодам ошибок; все ошибки со ссылками»): the WHOLE database as one static file of the package, one record per
# line. Nothing keeps it in memory: the page fetches it only when «База ошибок» is opened (ui/errdb_search.js, the Help module), the
# daemon reads one line on demand (errdb.record / lua errdb.record). Format (text, LF, UTF-8):
#   # <comment>
#   v <database version> <database commit> <sha256 of errors.VPN.json>
#   l ru en uk de                     the languages of the text fields, in field order
#   <22 TAB-separated fields>         one record per line, sorted by numeric code:
#     code, number, status (active|retired|superseded), level, aliases (former product codes, comma separated; 'X-*' a family),
#     superseded_by (database code or ''), since, status_since, title x4, cause x4, action x4, reason RU, reason EN
#   A text field: '\' is written '\\' and a line break '\n'; a UK/DE field equal to the EN one is left empty (the reader falls back to EN).
FULL = 'www/luci-static/resources/homensai-vpn/errdb-full.txt'
FULL_LANGS = ('ru', 'en', 'uk', 'de')
FULL_FIELDS = ('code', 'number', 'status', 'level', 'aliases', 'by', 'since', 'status_since') + tuple(
    '%s_%s' % (k, lang) for k in ('title', 'cause', 'action') for lang in FULL_LANGS) + ('reason_ru', 'reason_en')


def _field(text):
    text = str(text if text is not None else '')
    if '\t' in text or '\r' in text:
        raise ValueError('ERRDB-FULL-SEPARATOR')
    return text.replace('\\', '\\\\').replace('\n', '\\n')


def _unfield(text):
    """The inverse of _field in ONE pass left to right (Nano a12-111 D1; the same rule as errdb.unescape, lua and the page)."""
    return re.sub(r'\\(.)', lambda m: '\n' if m.group(1) == 'n' else m.group(1), text)


def build_full(vendor=None):
    """Bytes of FULL (the whole database, every record, RU/EN/UK/DE); ValueError('PACKAGE-ERRDB-LOCK: ...') like build()."""
    vendor = VENDOR if vendor is None else vendor
    v = _vendor_module()
    problems = v.check(Path(vendor))
    if problems:
        raise ValueError('PACKAGE-ERRDB-LOCK: ' + '; '.join(problems))
    lock = v.lock(Path(vendor))
    body = json.loads((Path(vendor) / ('errors.%s.json' % NAMESPACE)).read_text(encoding='utf-8'))
    lines = ['# HomenS.AI Auto VPN: the whole %s error database (HomenSAI/Error-database, vendor/errors), one record per line. '
             'Generated by router/errdb_build.py, do not edit. Fields: %s' % (NAMESPACE, ' '.join(FULL_FIELDS)),
             'v %s %s %s' % (lock['version'], lock.get('commit', '-'), lock['files']['errors.%s.json' % NAMESPACE]),
             'l ' + ' '.join(FULL_LANGS)]
    seen = set()
    for raw in sorted(body['codes'], key=lambda r: r['number']):
        if raw['code'] in seen:
            raise ValueError('ERRDB-FULL-DUPLICATE ' + raw['code'])
        seen.add(raw['code'])
        status = raw.get('status') or 'active'
        if status not in ('active', 'retired', 'superseded'):
            raise ValueError('ERRDB-FULL-STATUS ' + raw['code'])
        reason = raw.get('superseded_reason') if status == 'superseded' else raw.get('retired_reason') if status == 'retired' else None
        reason = reason or {}
        aliases = raw.get('aliases', [])
        if any((',' in a or ' ' in a) for a in aliases):
            raise ValueError('ERRDB-FULL-ALIAS ' + raw['code'])
        row = [raw['code'], raw['number'], status, raw.get('level', ''), ','.join(aliases), raw.get('superseded_by', '') or '',
               raw.get('since', ''), raw.get('superseded_since' if status == 'superseded' else 'retired_since', '') or '']
        for key in ('title', 'cause', 'action'):
            texts = raw[key]
            for lang in FULL_LANGS:
                text = texts.get(lang, '')
                if lang in ('uk', 'de') and text == texts.get('en'):
                    text = ''
                row.append(text)
        row += [reason.get('ru', ''), reason.get('en', '')]
        lines.append('\t'.join(_field(x) for x in row))
    return ('\n'.join(lines) + '\n').encode('utf-8')


def parse_full(text):
    """[{field: value}] of every record of FULL (tests and tools; the page and the daemon never parse all of it at once)."""
    out = []
    for line in text.splitlines():
        if not line.startswith(NAMESPACE + '-'):
            continue
        parts = line.split('\t')
        if len(parts) != len(FULL_FIELDS):
            raise ValueError('ERRDB-FULL-FIELDS ' + parts[0])
        out.append({k: _unfield(v) for k, v in zip(FULL_FIELDS, parts)})
    return out


ROWS = 'error_rows_extra.inc.js'
SITE = 'https://homensai.github.io/ERROR-DATABASE/errors/'


def superseded_rows(vendor=None):
    """a12-71 (owner 22.11.2026: a superseded code is never deleted, it is shown as «code is invalid, replaced by X» with the
    link and the reason): {former code: [name EN, name RU, meaning EN, meaning RU, fix EN, fix RU]} of the error table row
    (ERROR_EXTRA_ROWS fields 2..7), built from the record's status / superseded_by / superseded_reason only."""
    vendor = VENDOR if vendor is None else vendor
    body = json.loads((Path(vendor) / ('errors.%s.json' % NAMESPACE)).read_text(encoding='utf-8'))
    by_code = {raw['code']: raw for raw in body['codes']}
    out = {}
    for raw in body['codes']:
        # a12-111 errdb audit: an own VPN code (VPN-OWN-112) is served by the generated own-VPN table (ui/ownvpn_data.js), never by
        # the ERROR_EXTRA_ROWS of the page; its 's' row of the package table is written by build()
        if raw.get('status') != 'superseded' or raw['code'].split('-')[1] in SKIP_AREAS:
            continue
        target = by_code.get(raw.get('superseded_by')) or {}
        reason = raw.get('superseded_reason') or {}
        if not target.get('aliases') or not raw.get('aliases') or not reason.get('ru') or not reason.get('en'):
            raise ValueError('ERRDB-SUPERSEDED-INCOMPLETE ' + raw['code'])
        old, new = raw['aliases'][0], target['aliases'][0]
        ids = '%s, %s' % (raw['code'], raw['number'])
        to = '%s (%s, %s)' % (new, target['code'], target['number'])
        link = SITE + target['code']
        out[old] = [
            'The code is invalid - replaced by %s (%s)' % (new, target['code']),
            'Код недействителен — заменён на %s (%s)' % (new, target['code']),
            'The code %s (%s) is invalid, replaced by %s: %s. Reason: %s Former meaning: «%s». The code is not deleted: older '
            'journals may still show it.' % (old, ids, to, link, _clean(reason['en']), _clean(raw['title']['en'])),
            'Код %s (%s) недействителен, заменён на %s: %s. Причина: %s Прежнее значение: «%s». Код не удалён: он может '
            'встретиться в старых журналах.' % (old, ids, to, link, _clean(reason['ru']), _clean(raw['title']['ru'])),
            '1. See the code %s: it describes this case correctly.\n2. The product no longer writes %s; it stays only in older '
            'journals.' % (new, old),
            '1. Смотрите код %s: он описывает этот случай правильно.\n2. Продукт больше не пишет %s; код остаётся только в '
            'старых журналах.' % (new, old),
        ]
    return out


def sync_rows(text, rows):
    """The ERROR_EXTRA_ROWS source with the row of every superseded code replaced by superseded_rows() (its group kept).
    ValueError('ERRDB-SUPERSEDED-ROW <code>') when the table has no single row of that code."""
    lines = text.split('\n')
    for code, fields in sorted(rows.items()):
        head = ' [%s, ' % json.dumps(code)
        hits = [i for i, line in enumerate(lines) if line.startswith(head)]
        if len(hits) != 1:
            raise ValueError('ERRDB-SUPERSEDED-ROW ' + code)
        line = lines[hits[0]]
        row = json.loads(line.strip().rstrip(','))
        row[2:8] = fields
        lines[hits[0]] = ' ' + json.dumps(row, ensure_ascii=False) + (',' if line.rstrip().endswith(',') else '')
    return '\n'.join(lines)


DBROWS = 'error_rows_db.inc.js'
# a12-98 (review ERRDB-96 E-22/E-23): the page catalogue takes its names from the database, never from hand strings. The rows of the page
# (error_table.inc.js, error_rows_extra.inc.js, the Auto blockers, the journal types) keep their hand texts as a fallback; at load,
# errorDbSync (error_table.inc.js) sets the name of every row whose code is an alias of a database record to the record's title (RU/EN),
# adds a note «not emitted, kept for old journals» to the retired codes and appends the rows of the database records the page never had.
AREA_GROUP = {'PAIR': 'switch', 'MON': 'monitor', 'INST': 'service', 'INT': 'internal', 'SET': 'setup', 'RPC': 'service', 'SPEED': 'speed',
              'TG': 'telegram', 'ADV': 'setup', 'SRV': 'switch', 'FLT': 'service', 'EVT': 'state', 'CLI': 'helper', 'SYS': 'service',
              'EXT': 'switch'}
SKIP_AREAS = ('OWN',)  # the own VPN codes are served by the generated own-VPN table (ui/ownvpn_data.js, OV_TITLES / OV_CODES)


def _page_codes():
    """The codes of the page catalogue as the page builds it WITHOUT the generated file (node qa/export_documentation.js,
    HV_EXPORT_SKIP=error_rows_db): the rows of error_table / error_rows_extra, the Auto blockers, the journal types, the families."""
    env = dict(os.environ, HV_EXPORT_SKIP='error_rows_db')
    try:
        done = subprocess.run(['node', str(ROOT.parent / 'qa' / 'export_documentation.js')], cwd=str(ROOT.parent), env=env,
                              capture_output=True, text=True, encoding='utf-8', timeout=120)
    except FileNotFoundError:
        raise ValueError('ERRDB-NODE-MISSING: node is not installed; the page catalogue needs it (nothing was written)')
    except subprocess.TimeoutExpired:
        raise ValueError('ERRDB-NODE-TIMEOUT: node qa/export_documentation.js did not finish within 120 s (nothing was written)')
    if done.returncode:
        raise ValueError('ERRDB-PAGE-EXPORT: ' + done.stderr[-600:])
    return {row[0] for row in json.loads(done.stdout)['errorRows']}


def db_rows(vendor=None, page_codes=None):
    """(titles, retired, rows, lazy) of the page catalogue from the pinned database:
    titles  {code: [title EN, title RU]} of the page rows whose code is an alias of a record (superseded records are written by
            superseded_rows, not here);
    retired {code: [note EN, note RU]} of those rows of retired records (status 'retired': never emitted, kept for old journals);
    rows    [alias, group, name EN, name RU, meaning EN, meaning RU, fix EN, fix RU] for every alias of a record no page row covers
            (own VPN codes excepted), sorted by alias;
    lazy    the aliases of those rows that no router/ui/*.js names: they come with the optional help module only."""
    vendor = VENDOR if vendor is None else vendor
    body = json.loads((Path(vendor) / ('errors.%s.json' % NAMESPACE)).read_text(encoding='utf-8'))
    have = _page_codes() if page_codes is None else set(page_codes)
    ui = '\n'.join(p.read_text(encoding='utf-8') for p in sorted((ROOT / 'ui').glob('*.js')) if p.name != 'ownvpn_data.js')
    titles, retired, rows, lazy = {}, {}, [], []
    for raw in body['codes']:
        area = raw['code'].split('-')[1]
        on_page = [a for a in raw.get('aliases', []) if a in have]
        if raw.get('status') != 'superseded':
            for alias in on_page:
                titles[alias] = [_clean(raw['title']['en']), _clean(raw['title']['ru'])]
        if raw.get('status') == 'retired':
            reason = raw.get('retired_reason') or {}
            for alias in on_page:
                retired[alias] = [_clean(reason['en']), _clean(reason['ru'])]
        if area in SKIP_AREAS or on_page or raw.get('status') == 'superseded':
            continue
        for alias in raw.get('aliases', []):
            rows.append([alias, AREA_GROUP[area], ' '.join(raw['title']['en'].split()), ' '.join(raw['title']['ru'].split()),
                         ' '.join(raw['cause']['en'].split()), ' '.join(raw['cause']['ru'].split()),
                         raw['action']['en'].strip(), raw['action']['ru'].strip()])
            if alias.rstrip('*') not in ui:
                lazy.append(alias)
    rows.sort(key=lambda r: r[0])
    return dict(sorted(titles.items())), dict(sorted(retired.items())), rows, sorted(lazy)


def db_rows_source(vendor=None, page_codes=None):
    """The generated router/error_rows_db.inc.js (deterministic: sorted, no timestamps)."""
    titles, retired, rows, lazy = db_rows(vendor, page_codes)
    dump = lambda v: json.dumps(v, ensure_ascii=False, separators=(',', ':'))  # noqa: E731
    out = ['/* GENERATED by router/errdb_build.py from vendor/errors/errors.VPN.json (a12-98, review ERRDB-96 E-22/E-23): do not edit.',
           '   ERROR_DB_TITLES  {code: [title EN, title RU]}: the name of a page row = the database title (errorDbSync, error_table.inc.js)',
           '   ERROR_DB_RETIRED {code: [note EN, note RU]}: retired codes, never emitted, kept for old journals',
           '   ERROR_DB_ROWS    rows [code, group, name EN, name RU, meaning EN, meaning RU, fix EN, fix RU] of the database codes the page had no row for',
           '   ERROR_DB_LAZY    codes of those rows that the first screen never names: their rows come with the optional help module only */',
           'var ERROR_DB_TITLES=' + dump(titles) + ';',
           'var ERROR_DB_RETIRED=' + dump(retired) + ';',
           'var ERROR_DB_LAZY=' + dump(lazy) + ';',
           'var ERROR_DB_ROWS=[']
    out += [' ' + dump(r) + (',' if i < len(rows) - 1 else '') for i, r in enumerate(rows)]
    out.append('];')
    return '\n'.join(out) + '\n'


def main(argv=None):
    """Compute everything first, write only at the end: a failure (no node, a timeout, a bad export) leaves every file untouched.
    --check (a12-111): write nothing, exit 1 when any generated file differs from what the pinned database gives."""
    argv = sys.argv[1:] if argv is None else argv
    target = ROOT / 'files' / TABLE
    full_target = ROOT / 'files' / FULL  # a12-111: the whole database, read on demand
    rows_file = ROOT / ROWS  # a12-71: the error table rows of the superseded codes follow the database
    db_file = ROOT / DBROWS
    try:
        data = build()
        full = build_full()
        before = rows_file.read_text(encoding='utf-8')
        after = sync_rows(before, superseded_rows())
        generated = db_rows_source()  # a12-98: titles, retired notes and the missing rows of the page catalogue
        db_before = db_file.read_text(encoding='utf-8') if db_file.exists() else None
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    if '--check' in argv:
        stale = [name for name, ok in ((TABLE, target.is_file() and target.read_bytes() == data),
                                       (FULL, full_target.is_file() and full_target.read_bytes() == full),
                                       (ROWS, after == before), (DBROWS, db_before == generated)) if not ok]
        for name in stale:
            print('ERRDB-STALE %s: run python router/errdb_build.py' % name, file=sys.stderr)
        if not stale:
            print('ERRDB-CHECK-OK %s %s %s %s' % (TABLE, FULL, ROWS, DBROWS))
        return 1 if stale else 0
    target.write_bytes(data)
    full_target.write_bytes(full)
    print('ERRDB-FULL %s bytes %d sha256 %s' % (full_target.relative_to(ROOT.parent).as_posix(), len(full), sha256(full)[:16]))
    print('ERRDB-TABLE %s bytes %d sha256 %s' % (target.relative_to(ROOT.parent).as_posix(), len(data), sha256(data)[:16]))
    if after != before:
        rows_file.write_text(after, encoding='utf-8', newline='\n')
    print('ERRDB-SUPERSEDED-ROWS %s %s' % (ROWS, 'updated' if after != before else 'current'))
    if db_before != generated:
        db_file.write_text(generated, encoding='utf-8', newline='\n')
    print('ERRDB-PAGE-ROWS %s %s' % (DBROWS, 'updated' if db_before != generated else 'current'))
    return 0


if __name__ == '__main__':
    sys.exit(main())
