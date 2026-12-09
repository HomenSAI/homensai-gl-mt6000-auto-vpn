# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-119 (owner 03.12 «журнал должен быть за период: несколько часов, сутки, 3 дня, неделя, 10 дней; ссылка на полный журнал, который
пишется и хранится на флешке»): the FULL journal by time. Pure (no file, no clock): the daemon / RPC side reads the files of the stick
(events.log and its rotated copies, lines `<wall s> <uptime s> VPN-OWN-NNN <fields>`) and gives the lines to select().
Lua twin: lua/ov_jview.lua (shared cases tests/test_ov_journal119.py).

  select(lines, since, until, limit) -> {'rows': [[wall, code, fields, n]] NEWEST FIRST, 'oldest': wall of the oldest line given (the depth that
                                         is stored), 'more_before': the wall to ask `until` with for the next page, or None when this was all}
A run of the same background probe line (VPN-OWN-664 / 673 / 665 / 290 ... every 7-20 s) is ONE row: its last line and n = how many lines the run had;
every other line is a row of its own (n = 1)."""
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


def select(lines, since, until, limit):
    """`lines` ascending by time (oldest first, files already joined). Window since <= wall <= until, at most `limit` ROWS (probe runs collapsed),
    newest first."""
    try:
        limit = int(limit)
    except (TypeError, ValueError):
        limit = 200
    limit = max(1, min(MAX_LIMIT, limit))
    parsed = []
    oldest = None
    for ln in lines:
        p = parse(ln)
        if p is None:
            continue
        if oldest is None or p[0] < oldest:
            oldest = p[0]
        if (since is None or p[0] >= since) and (until is None or p[0] <= until):
            parsed.append(p)
    rows = []  # [newest wall, code, fields, n, oldest wall]
    run = None  # the open probe run walked from the newest line backwards
    stop = False
    for w, code, fields in reversed(parsed):
        if code in PROBES:
            if run is not None and run[1] == code:
                run[3] += 1
                run[4] = w
                continue
            if run is not None:
                rows.append(run)
                if len(rows) >= limit:
                    stop = True
                    run = None
                    break
            run = [w, code, fields, 1, w]
        else:
            if run is not None:
                rows.append(run)
                run = None
                if len(rows) >= limit:
                    stop = True
                    break
            rows.append([w, code, fields, 1, w])
            if len(rows) >= limit:
                stop = True
                break
    if run is not None:
        rows.append(run)
    if len(rows) > limit:
        rows = rows[:limit]
        stop = True
    more = None
    if stop and rows:
        older = [r for r in parsed if r[0] < rows[-1][4]]
        if older:
            more = rows[-1][4] - 1
    return {'rows': [r[:4] for r in rows], 'oldest': oldest, 'more_before': more}


def period_s(name):
    return PERIODS.get(name, PERIODS['6h'])
