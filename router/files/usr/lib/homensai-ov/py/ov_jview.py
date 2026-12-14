# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-119 (owner 03.12 «журнал должен быть за период: несколько часов, сутки, 3 дня, неделя, 10 дней; ссылка на полный журнал, который
пишется и хранится на флешке»): the FULL journal by time. Pure (no file, no clock): the daemon / RPC side reads the files of the stick
(events.log and its rotated copies, lines `<wall s> <uptime s> VPN-OWN-NNN <fields>`) and gives the lines to select().
Lua twin: lua/ov_jview.lua (shared cases tests/test_ov_journal119.py).

  select(lines, since, until, limit) -> {'rows': [[wall, code, fields, n]] NEWEST FIRST, 'oldest': wall of the oldest line given (the depth that
                                         is stored), 'more_before': the wall to ask `until` with for the next page, or None when this was all}
A run of the same background probe line (VPN-OWN-664 / 673 / 665 / 290 ... every 7-20 s) is ONE row: its last line and n = how many lines the run had;
every other line is a row of its own (n = 1).

a13-137 (O7 / C15 / S3, the single data core): every row carries a STABLE ID as its 5th element and the answer a `cursor` (the id of the oldest line
shown, or None when nothing older is left in the window). The id of a line = `<wall>|<uptime as written>#<k>` (key 'wup', the stick: the lines
span boots) or `<uptime as written>#<k>` (key 'up', the RAM of this boot: its wall time is derived from the clock at the read and may move by a
second), k = how many EARLIER lines had the same key. select(..., before=<cursor>) gives the lines strictly OLDER than that line in the file
order - several lines of one wall second are never lost and never given twice. A cursor that is not found any more (the line rotated away) falls
back to the wall second of the cursor (`w` of `<w>|...`: lines of that second and later are skipped). `more_before` (a wall second) stays
for the older pages."""
import re

LINE = re.compile(r'^(\d{9,11}) (\d+(?:\.\d+)?) (VPN-[A-Z]+-\d+)(?: (.*))?$')
PROBES = frozenset(('VPN-OWN-664', 'VPN-OWN-673', 'VPN-OWN-665', 'VPN-OWN-290', 'VPN-OWN-109', 'VPN-OWN-114', 'VPN-OWN-124'))
MAX_LIMIT = 2000
FIELDS_MAX = 240
PERIODS = {'6h': 6 * 3600, '1d': 86400, '3d': 3 * 86400, '7d': 7 * 86400, '10d': 10 * 86400}


def parse(line):
    """One stick line -> (wall, code, fields) | None (a line that is no event is skipped)."""
    m = LINE.match(line.rstrip('\r\n')) if isinstance(line, str) else None
    if not m:
        return None
    return int(m.group(1)), m.group(3), (m.group(4) or '')[:FIELDS_MAX]


def line_key(raw, key):
    """The key of a raw event line (`<wall> <uptime> CODE ...`) -> '<wall>|<uptime>' ('wup') | '<uptime>' ('up') | None."""
    m = LINE.match(raw.rstrip('\r\n')) if isinstance(raw, str) else None
    if not m:
        return None
    return m.group(2) if key == 'up' else m.group(1) + '|' + m.group(2)


def cursor_wall(before):
    """The wall second a cursor `<w>|<id>` carries (the fallback when its line is gone) -> int | None."""
    m = re.match(r'^(\d{9,11})\|', before) if isinstance(before, str) else None
    return int(m.group(1)) if m else None


def select(lines, since, until, limit, before=None, key='wup'):
    """`lines` ascending by time (oldest first, files already joined). Window since <= wall <= until, at most `limit` ROWS (probe runs collapsed),
    newest first. before = a cursor of an earlier answer (only lines older than its line); key = 'wup' (the stick) | 'up' (RAM, this boot)."""
    try:
        limit = int(limit)
    except (TypeError, ValueError):
        limit = 200
    limit = max(1, min(MAX_LIMIT, limit))
    key = 'up' if key == 'up' else 'wup'
    bid = None
    bw = None
    if isinstance(before, str) and '|' in before:
        bid = before.split('|', 1)[1]
        bw = cursor_wall(before)
    parsed = []  # [wall, code, fields, id]
    oldest = None
    seen = {}
    cut = None
    for ln in lines:
        p = parse(ln)
        if p is None:
            continue
        k = line_key(ln, key)
        seen[k] = seen.get(k, -1) + 1
        lid = '%s#%d' % (k, seen[k])
        if oldest is None or p[0] < oldest:
            oldest = p[0]
        if bid is not None and lid == bid:
            cut = len(parsed)  # this line and every later one are on the earlier pages
        parsed.append([p[0], p[1], p[2], lid])
    if bid is not None:
        if cut is not None:
            parsed = parsed[:cut]
        elif bw is not None:
            parsed = [r for r in parsed if r[0] < bw]
    parsed = [r for r in parsed if (since is None or r[0] >= since) and (until is None or r[0] <= until)]
    rows = []  # [newest wall, code, fields, n, oldest wall, id of the newest line, index of the oldest line]
    run = None  # the open probe run walked from the newest line backwards
    stop = False
    for i in range(len(parsed) - 1, -1, -1):
        w, code, fields, lid = parsed[i]
        if code in PROBES:
            if run is not None and run[1] == code:
                run[3] += 1
                run[4] = w
                run[6] = i
                continue
            if run is not None:
                rows.append(run)
                if len(rows) >= limit:
                    stop = True
                    run = None
                    break
            run = [w, code, fields, 1, w, lid, i]
        else:
            if run is not None:
                rows.append(run)
                run = None
                if len(rows) >= limit:
                    stop = True
                    break
            rows.append([w, code, fields, 1, w, lid, i])
            if len(rows) >= limit:
                stop = True
                break
    if run is not None:
        rows.append(run)
    if len(rows) > limit:
        rows = rows[:limit]
        stop = True
    more = None
    cur = None
    if stop and rows:
        older = [r for r in parsed if r[0] < rows[-1][4]]
        if older:
            more = rows[-1][4] - 1
        last = rows[-1][6]
        if last > 0:
            cur = '%d|%s' % (parsed[last][0], parsed[last][3])
    return {'rows': [r[:4] + [r[5]] for r in rows], 'oldest': oldest, 'more_before': more, 'cursor': cur}


def period_s(name):
    return PERIODS.get(name, PERIODS['6h'])
