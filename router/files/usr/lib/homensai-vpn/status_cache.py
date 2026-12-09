# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""The cached 'status' answer (a12-67, private/fix-a1266/STATUS-CACHE.ru.md). Twin of lua/status_cache.lua.

rpcd is one process for the whole router (GL's own page too). A 'status' call that waits for the monitor to build the
full answer, or starts python3 agent.py, stalls rpcd once several pollers stack such calls (21.11.2026, MT3000 stand,
alpha12-66: the object homensai-vpn vanished from ubus three times). The Lua monitor therefore writes the finished
answer to RAM (PART: a stamp line "<uptime s> <wall s>", then the answer without its closing brace;
atomic rename) while somebody asks (the WANT marker), and the rpcd plugin only reads it and
appends the reading's facts: server_time (router clock now), served_from "snapshot", served_age (whole seconds since
PART was written) and served_code (null, STATUS-SNAPSHOT-OLD or STATUS-SNAPSHOT-BUSY).
Same rules and constants as the Lua twin; shared cases router/tests/status_cache_cases.json.
"""
import json
import math

PART = 'status-reply.part'
WANT = 'status.want'
LOCK = 'status-slow.lock'
REFRESH_EVERY = 1
WANT_AGE = 1
WAIT_AGE = 3
WAIT_LIMIT = 1
OLD_AGE = 30
LOCK_STALE = 40
CODE_OLD = 'STATUS-SNAPSHOT-OLD'
CODE_BUSY = 'STATUS-SNAPSHOT-BUSY'


def part(text):
    """The encoded object without its closing brace, ending with '{' or ','; None for anything that is not an object."""
    if not isinstance(text, str) or not text.startswith('{') or not text.endswith('}'):
        return None
    if text == '{}':
        return '{'
    return text[:-1] + ','


def file(part_text, uptime, wall):
    """The PART file's content: one stamp line "<uptime s> <wall s>" (whole seconds), then the part."""
    return '%d %d\n' % (math.floor(uptime), math.floor(wall)) + part_text


def due(now, last, want, has_part, published):
    """The monitor builds a snapshot now? (lua/status_cache.due)"""
    if not published:
        return False
    if has_part and not want:
        return False
    if last is None or now < last:
        return True
    return now - last >= REFRESH_EVERY


def code(age):
    if isinstance(age, (int, float)) and not isinstance(age, bool) and age >= OLD_AGE:
        return CODE_OLD
    return None


def tail(server_time, age, served_code):
    return ('"server_time":%d,"served_from":"snapshot","served_age":%d,"served_code":%s}'
            % (math.floor(server_time), math.floor(age), json.dumps(served_code)))


def serve(part_text, server_time, age):
    if age < 0:
        age = 0
    return part_text + tail(server_time, age, code(age))


BUSY_STUB = '{"mode":"monitor","error":"STATUS-SNAPSHOT-BUSY",'


def busy(published, server_time):
    """No snapshot yet and another call holds the slow path: the last published pass (status.json) or a stub."""
    head = part(published) if published is not None and published != '{}' else None
    return ((head or BUSY_STUB) + '"server_time":%d,"served_from":"status.json","served_age":null,"served_code":"%s"}'
            % (math.floor(server_time), CODE_BUSY))


def snapshot(reply, cost_ms=0):
    """PART for a finished status reply (canonical encoding like lua/canon.lua: sorted keys, no spaces, ASCII)."""
    reply = dict(reply)
    reply.pop('server_time', None)
    reply['snapshot_ms'] = int(math.floor((cost_ms or 0) + 0.5))
    return part(json.dumps(reply, sort_keys=True, separators=(',', ':'), ensure_ascii=True, allow_nan=False))
