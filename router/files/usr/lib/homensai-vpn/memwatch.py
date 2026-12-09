# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""memwatch.py (a12-70 A70-LEAK): the Python monitor watches its own memory; the twin of lua/mem_watch.lua.

Stand 22.11.2026 (MT3000, -69): the Lua monitor grew 20 -> 80 MB RSS in ~2 h and the router hung at MemAvailable ~45 MB.
The same rules hold for agent.py's monitor loop (the fallback monitor):
* every CHECK_EVERY s the process RSS (/proc/self/status VmRSS) is read; on request (touch <runtime>/lua-monitor-mem.request,
  the same file the Lua monitor answers) <runtime>/lua-monitor-mem.json gets the RSS and the gc counts;
* self-watch (option monitor_self_watch, default '1'): an RSS above option monitor_rss_limit_mb (default 64) after a full
  gc.collect() for STRIKES checks in a row logs VPN-MON-080 MONITOR-SELF-RESTART and returns the reason; the loop then ends
  the process like a service stop of the monitor only (accounting saved); procd starts a fresh one. No tunnel, route,
  firewall or Auto action. (Python has no Lua heap: monitor_heap_limit_mb applies to the Lua monitor only.)
a12-71 OPA-4 (Opus review 22.11): above the limit is no leak by itself - the stand's monitor climbs to a BOUNDED shelf of 78-110 MB (time
windows, caches, allocator fragmentation) and would restart every hour for nothing. The restart now needs a sustained GROWTH above the
limit: the mean of the last WINDOW_S seconds against the mean of the WINDOW_S before it, per hour, at least option monitor_growth_mb_h
(default 16), and only after SETTLE_S seconds of process age (the ramp to the shelf is over). An RSS above the hard CEILING (option
monitor_rss_ceiling_mb, default 128) restarts at once as before.
"""
import gc
import json
import os
import re

CHECK_EVERY = 60
STRIKES = 3
HEAP_LIMIT_MB = 40
RSS_LIMIT_MB = 64
MIN_LIMIT_MB = 32  # Nano X3: above a fresh monitor's natural RSS
GROWTH_KB = 4096  # Nano 2cc5c06e X1: growth beyond the last self-restart that ends the hour's pause
WINDOW_S = 1800  # a12-71 OPA-4: the two mean windows of the growth slope (the last 30 min against the 30 min before)
SETTLE_S = 9000  # a12-71 OPA-4: process age before a growth restart (stand: the ramp to the shelf takes ~70 min, plus two windows)
GROWTH_MB_H = 16
MAX_GROWTH_MB_H = 512  # option monitor_growth_mb_h: growth per hour that is a leak, not a shelf
RSS_CEILING_MB = 128
HEAP_CEILING_MB = 80  # options monitor_rss_ceiling_mb / monitor_heap_ceiling_mb: restart at once above (the heap one: the Lua monitor)
MAX_CEILING_MB = 800
SAMPLES = 130  # the ring of checks kept in RAM (2 h of CHECK_EVERY)
RESTART_GAP = 3600  # Nano X3: at most one self-restart per hour
MAX_LIMIT_MB = 400
REQUEST = 'lua-monitor-mem.request'
REPORT = 'lua-monitor-mem.json'
RECORD = 'monitor-self-restart.json'
CODE_RESTART, NUMBER_RESTART = 'MONITOR-SELF-RESTART', 'VPN-MON-' + '080'
CODE_HIGH, NUMBER_HIGH = 'MONITOR-HEAP-HIGH', 'VPN-MON-' + '081'
TEXT = {
    CODE_RESTART: {'ru': 'монитор перезапускает сам себя: его память выше предела; туннели и Auto не затронуты',
                   'en': 'the monitor restarts itself: its memory is above the limit; tunnels and Auto are not touched'},
    CODE_HIGH: {'ru': 'память монитора выше 3/4 предела самоконтроля', 'en': 'the monitor memory is above 3/4 of the self-watch limit'},
}
_OPTION = re.compile(r"""^\s*option\s+(\w+)\s+(?:'([^']*)'|"([^"]*)"|(\S+))""")


def _option(config, name):
    if not isinstance(config, str):
        return None
    for line in config.splitlines():
        m = _OPTION.match(line)
        if m and m.group(1) == name:
            return next(v for v in m.groups()[1:] if v is not None)
    return None


def settings(config):
    def mb(name, default):
        try:
            v = int(_option(config, name))
        except (TypeError, ValueError):
            return default
        return v if MIN_LIMIT_MB <= v <= MAX_LIMIT_MB else default
    on = _option(config, 'monitor_self_watch')
    try:
        growth = int(_option(config, 'monitor_growth_mb_h'))
    except (TypeError, ValueError):
        growth = GROWTH_MB_H
    if not 1 <= growth <= MAX_GROWTH_MB_H:
        growth = GROWTH_MB_H

    def ceiling(name, default, limit):  # never below the limit of the same metric
        try:
            v = int(_option(config, name))
        except (TypeError, ValueError):
            v = default
        if not MIN_LIMIT_MB <= v <= MAX_CEILING_MB:
            v = default
        return max(v, limit)
    heap_mb, rss_mb = mb('monitor_heap_limit_mb', HEAP_LIMIT_MB), mb('monitor_rss_limit_mb', RSS_LIMIT_MB)
    return {'enabled': on not in ('0', 'off', 'false'), 'heap_mb': heap_mb, 'rss_mb': rss_mb, 'growth_kb_h': growth * 1024,
            'heap_ceiling_mb': ceiling('monitor_heap_ceiling_mb', HEAP_CEILING_MB, heap_mb),
            'rss_ceiling_mb': ceiling('monitor_rss_ceiling_mb', RSS_CEILING_MB, rss_mb)}


def growth(rows, now, index=1):
    """a12-71 OPA-4: growth per hour (KB/h) of a metric over the ring of checks (rows: (t, rss_kb)): the mean of the samples of the last
    WINDOW_S seconds against the mean of the WINDOW_S before them (centres WINDOW_S apart); None when either window holds fewer than
    2/3 of the checks it should (a gap, a young process)"""
    a = []
    b = []
    for r in rows:
        v = r[index]
        if v is None:
            continue
        age = now - r[0]
        if 0 <= age < WINDOW_S:
            a.append(v)
        elif WINDOW_S <= age < 2 * WINDOW_S:
            b.append(v)
    need = int(WINDOW_S / CHECK_EVERY * 2 / 3)
    if len(a) < need or len(b) < need:
        return None
    return (sum(a) / len(a) - sum(b) / len(b)) * 3600 / WINDOW_S


def rss_kb(read):
    text = read('/proc/self/status')
    if not isinstance(text, str):
        return None
    m = re.search(r'VmRSS:\s*(\d+)', text)
    return int(m.group(1)) if m else None


def _read(path):
    try:
        with open(path, 'r', encoding='utf-8', errors='replace') as f:
            return f.read(65536)
    except OSError:
        return None


class Watch:
    """tick(now) -> restart reason or None. d: runtime (str), read, exists, remove, write(path,text), log, wall, config."""

    def __init__(self, runtime, log=None, wall=None, config=None, read=_read, write=None):
        self.runtime = str(runtime)
        self.log = log
        self.wall = wall
        self.config = config
        self.read = read
        self.write = write
        self.next_at = None
        self.strikes = 0
        self.high_logged = False
        self.restart = None
        self.started = None
        self.ring = []
        self.shelf_logged = False

    def _path(self, name):
        return os.path.join(self.runtime, name)

    def _write(self, name, value):
        text = json.dumps(value, sort_keys=True)
        if self.write:
            self.write(self._path(name), text)
            return
        tmp = self._path(name) + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            f.write(text)
        os.replace(tmp, self._path(name))

    def tick(self, now):
        if self.next_at is not None and now < self.next_at:
            return None
        self.next_at = now + CHECK_EVERY
        s = settings(self.config() if self.config else None)
        rss = rss_kb(self.read)
        if os.path.exists(self._path(REQUEST)):
            try:
                os.remove(self._path(REQUEST))
            except OSError:
                pass
            gc.collect()
            rss = rss_kb(self.read)
            try:
                self._write(REPORT, {'time': self.wall() if self.wall else None, 'rss_kb': rss, 'gc_objects': len(gc.get_objects()),
                                     'gc_counts': list(gc.get_count())})
            except (OSError, ValueError) as err:
                if self.log:
                    self.log('mem watch report: %s' % err)
        limit = s['rss_mb'] * 1024
        over = rss is not None and rss > limit
        if over:
            gc.collect()
            rss = rss_kb(self.read)
            over = rss is not None and rss > limit
        if not self.high_logged and rss is not None and rss > limit * 3 / 4:
            self.high_logged = True
            if self.log:
                self.log('%s (%s): %s / %s; RSS %s KB, limit %d MB' % (CODE_HIGH, NUMBER_HIGH, TEXT[CODE_HIGH]['ru'],
                                                                    TEXT[CODE_HIGH]['en'], rss, s['rss_mb']))
        # a12-71 OPA-4: the ring of checks (after the full collection above)
        if self.started is None:
            self.started = now
        self.ring.append((now, rss))
        del self.ring[:-SAMPLES]
        if not over:
            self.strikes = 0
            return None
        self.strikes += 1
        if not s['enabled'] or self.strikes < STRIKES:
            return None
        # a12-71 OPA-4: only a hard ceiling or a sustained growth is a leak; a bounded shelf above the limit is left alone
        reason = slope = None
        if rss is not None and rss > s['rss_ceiling_mb'] * 1024:
            reason = 'ceiling'
        elif now - self.started >= SETTLE_S:
            slope = growth(self.ring, now)
            if slope is not None and slope >= s['growth_kb_h']:
                reason = 'growth'
        if reason is None:
            if not self.shelf_logged and self.log:
                self.shelf_logged = True
                self.log('%s (%s) not needed: the monitor is above its limit but not growing (a bounded working set; RSS %s KB, growth %s KB/h, '
                         'restart at %d KB/h or above RSS %d MB, after %d s of age)'
                         % (CODE_RESTART, NUMBER_RESTART, rss, 'unknown' if slope is None else int(slope), s['growth_kb_h'],
                            s['rss_ceiling_mb'], SETTLE_S))
            return None
        last = last_rss = None
        try:
            with open(self._path(RECORD), 'r', encoding='utf-8') as f:
                record = json.load(f)
            last = float(record.get('time'))
            last_rss = record.get('rss_kb') if isinstance(record.get('rss_kb'), (int, float)) else None
        except (OSError, ValueError, TypeError, AttributeError):
            last = None
        wall = self.wall() if self.wall else None
        # Nano 2cc5c06e X1: the pause holds only while the process is no bigger than at the last self-restart (+GROWTH_KB)
        grown = last_rss is not None and rss is not None and rss > last_rss + GROWTH_KB
        if last is not None and wall is not None and 0 <= wall - last < RESTART_GAP and not grown:
            if not getattr(self, 'deferred_logged', False) and self.log:
                self.deferred_logged = True
                self.log('%s (%s) deferred: the last self-restart was %d s ago (at most one per %d s); RSS %s KB'
                         % (CODE_RESTART, NUMBER_RESTART, wall - last, RESTART_GAP, rss))
            return None
        line = '%s (%s): %s / %s; RSS %s KB (limit %d MB), %s' % (
            CODE_RESTART, NUMBER_RESTART, TEXT[CODE_RESTART]['ru'], TEXT[CODE_RESTART]['en'], rss, s['rss_mb'],
            'above the ceiling (RSS %d MB)' % s['rss_ceiling_mb'] if reason == 'ceiling'
            else 'sustained growth %d KB/h (limit %d KB/h)' % (int(slope), s['growth_kb_h']))
        if self.log:
            try:
                self.log(line)
            except Exception:
                pass
        try:
            self._write(RECORD, {'time': self.wall() if self.wall else None, 'code': CODE_RESTART, 'number': NUMBER_RESTART,
                                 'rss_kb': rss, 'rss_limit_mb': s['rss_mb'], 'reason': reason,
                                 'growth_kb_h': None if slope is None else int(slope)})
        except (OSError, ValueError):
            pass
        self.restart = line
        return line
