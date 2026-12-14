# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, stage Ф3: the LANE RESOLVER (W7, C-2). Lua twin: lua/ov_lanedns.lua (the router runs the Lua twin).

usage: ov_lanedns.py --ram DIR        (started and stopped by ov_main; one process; pid file <ram>/lanedns.pid)

The module dnsmasq (LAN DNS) sends ONLY the lane domains here (servers-file `server=/<domain>/127.0.0.1#<port>`). For each
query this resolver:
  1. finds the lane (longest domain suffix), sends the query upstream from the lane's own source port
     (5360 + lane number): the nft output chain marks that port into the lane table, so the query goes ONLY through the
     lane tunnel (C-2: a geo answer for the lane's exit; never the pair, never the WAN - the outfilter chain drops it,
     counted «hv_ov_leak_lanedns», if the lane tunnel is missing);
  2. puts every A answer into the lane set `lane_<set>` with timeout max(TTL, ttl_min) + grace in ONE nft transaction
     BEFORE the answer goes back (the client's first connection already finds its address in the set);
  3. nft failed -> SERVFAIL (fail closed: the site does not open rather than going through the wrong channel).
The configuration <ram>/lanedns.json (ov_lanes.resolver_conf) is re-read when its text changes: new domains, servers
or lanes take effect without any restart (W7). Counters every 5 s in <ram>/lanedns.stat (status, lab).
TCP is not served (dnsmasq retries a truncated answer over TCP -> SERVFAIL; A answers of lane domains fit UDP).
a12-97 SEC-01 (security review of -96: a LAN device could forge answers - fixed source port, ids 1, 2, 3..., socket on 0.0.0.0, only
server address + port 53 + id were checked): every upstream query gets a RANDOM 16-bit id (/dev/urandom); an answer is taken only
when it carries exactly the question of the pending query (name, type, class) and only the A records of the question name or its
CNAME chain go into the set (ov_lanes.answers); a forged or foreign answer is dropped and counted ('mismatch'), the query keeps
waiting for the real one. The kill switch drops every packet to the resolver's lane ports that did not come out of our tunnels
(ov_plan, hv_ov_lanedns_in). The source port stays fixed: the nft output chain marks the lane query into the lane by it."""
import json
import os
import select
import socket
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ov_exec  # noqa: E402
import ov_lanes  # noqa: E402

PENDING_S = 4.0


def new_id(pending):
    """a12-97 SEC-01: a random upstream id 1..65535 that no pending query holds (/dev/urandom; never sequential)."""
    for _ in range(64):
        n = int.from_bytes(os.urandom(2), 'big')
        if n and n not in pending:
            return n
    n = 1
    while n in pending and n < 65535:
        n += 1
    return n


def read_text(path):
    try:
        with open(path, encoding='utf-8', errors='replace') as f:  # Nano a72b-7: a cut multibyte character is just a damaged file
            return f.read()
    except OSError:
        return None


class Resolver:
    def __init__(self, ram):
        self.ram = ram
        self.ctx = ov_exec.Ctx(ram, ram, {}, None)
        self.text = None
        self.conf = None
        self.listen = None
        self.ups = {}       # set name -> socket
        self.pending = {}   # new id -> [client addr, old id, set, t, query]
        self.stat = {'queries': 0, 'answers': 0, 'filled': 0, 'nft_fail': 0, 'refused': 0, 'expired': 0, 'mismatch': 0}

    def close(self):
        for s in list(self.ups.values()) + ([self.listen] if self.listen else []):
            try:
                s.close()
            except OSError:
                pass
        self.ups, self.listen = {}, None

    def load(self):
        """-> False when the configuration is gone (exit). Sockets are rebuilt only when the configuration changed."""
        text = read_text(os.path.join(self.ram, 'lanedns.json'))
        if text is None:
            return False
        if text == self.text:
            return True
        try:
            conf = json.loads(text)
            port = int(conf['port'])
            want = {l['set']: int(l['sport']) for l in conf.get('lanes') or []}
            for l in conf.get('lanes') or []:
                if not isinstance(l['set'], str) or not isinstance(l.get('servers', []), list)                         or any(not isinstance(sv, str) for sv in l.get('servers', [])):  # an address is a string
                    raise ValueError('lane')
            if not 0 <= port <= 65535 or any(not 0 <= v <= 65535 for v in want.values()):
                raise ValueError('port')
        except (ValueError, TypeError, KeyError, AttributeError, OverflowError):
            return True  # a half-written / damaged file (Nano a72b-7): keep the old configuration, never crash on it
        self.text = text
        old = self.conf
        self.conf = conf
        try:
            if old is None or old.get('port') != conf.get('port') or self.listen is None:
                if self.listen:
                    self.listen.close()
                    self.listen = None
                listen = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                listen.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                listen.bind(('127.0.0.1', port))
                self.listen = listen
            for name in list(self.ups):
                if want.get(name) != self.ups[name].getsockname()[1]:
                    self.ups.pop(name).close()
            for name, sport in sorted(want.items()):
                if name not in self.ups:
                    u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                    u.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                    u.bind(('0.0.0.0', sport))
                    self.ups[name] = u
        except OSError:
            self.text = None  # a port that could not be bound: the same file is tried again on the next pass
        return True

    def lane(self, name):
        for l in self.conf.get('lanes') or []:
            if l['set'] == name:
                return l
        return None

    def on_query(self, data, addr):
        q = ov_lanes.parse_query(data)
        if q is None:
            return
        self.stat['queries'] += 1
        name = ov_lanes.match_lane(q['qname'], self.conf.get('lanes') or [])
        lane = self.lane(name) if name else None
        if lane is None or name not in self.ups or not lane.get('servers'):
            self.stat['refused'] += 1
            r = ov_lanes.error_reply(data, 5)
            if r:
                self.listen.sendto(r, addr)
            return
        nid = new_id(self.pending)
        self.pending[nid] = [addr, q['id'], name, time.monotonic(), data]
        out = ov_lanes.with_id(data, nid)
        for ip in lane['servers']:
            try:
                self.ups[name].sendto(out, (ip, 53))
            except OSError:
                pass

    def on_answer(self, name, data, src):
        lane = self.lane(name)
        if lane is None or src[0] not in lane['servers'] or src[1] != 53:
            return
        if len(data) < 12:
            return
        p = self.pending.get(data[0] * 256 + data[1])
        if p is None or p[2] != name:
            return
        a = ov_lanes.answers(data, p[4])  # a12-97 SEC-01: exactly the pending question, A records of its name / CNAME chain only
        if a is None:
            self.stat['mismatch'] = self.stat.get('mismatch', 0) + 1
            return
        if data[3] & 0x0F not in (0, 3):
            # a13-137 C12 (Codex 12.12): a server failure (SERVFAIL, REFUSED, ...) of ONE server never ends the query - the first
            # good answer of another server is taken; the failure goes to the client only when every server of the lane failed (or
            # at the deadline, expire)
            self.stat['upfail'] = self.stat.get('upfail', 0) + 1
            failed = p[6] if len(p) > 6 else set()
            failed.add(src[0])
            p[5:7] = [data, failed]
            if len(failed) < len(set(lane['servers'])):
                return
            self.pending.pop(a['id'])
            self.listen.sendto(ov_lanes.with_id(data, p[1]), p[0])
            return
        p = self.pending.pop(a['id'])
        addr, old_id, query = p[0], p[1], p[4]
        self.stat['answers'] += 1
        items = [[ip, ov_lanes.element_timeout(ttl, self.conf.get('ttl_min'), self.conf.get('grace'))]
                 for ip, ttl in a['a']]
        text = ov_lanes.addr_fill_text(name, items)
        if text:
            rc, _o, _e = self.ctx.run(['nft', '-f', '/dev/stdin'], text)
            if rc != 0:
                self.stat['nft_fail'] += 1
                r = ov_lanes.error_reply(query, 2)
                if r:
                    self.listen.sendto(r, addr)
                return
            self.stat['filled'] += 1
        self.listen.sendto(ov_lanes.with_id(data, old_id), addr)

    def expire(self, now):
        """the queries older than PENDING_S end; a13-137 C12: one whose server failed (and no other answered) gets that failure"""
        for nid in [k for k, v in self.pending.items() if now - v[3] > PENDING_S]:
            p = self.pending.pop(nid)
            self.stat['expired'] += 1
            if len(p) > 5 and p[5] is not None and self.listen is not None:
                try:
                    self.listen.sendto(ov_lanes.with_id(p[5], p[1]), p[0])
                except OSError:
                    pass

    def write_stat(self):
        ov_exec.write_json(os.path.join(self.ram, 'lanedns.stat'), dict(self.stat, t=time.monotonic(), pid=os.getpid()),
                           sync=False, mode=0o644)

    def run(self):
        t_conf = t_stat = 0
        while True:
            now = time.monotonic()
            if now - t_conf >= 1:
                t_conf = now
                if not self.load():
                    return 0
            if now - t_stat >= 5:
                t_stat = now
                self.write_stat()
            self.expire(now)
            if self.listen is None:  # no listening socket yet (nothing usable in the file / the bind failed): wait, never crash
                time.sleep(0.5)
                continue
            socks = [self.listen] + list(self.ups.values())
            try:
                ready, _w, _x = select.select(socks, [], [], 0.5)
            except (OSError, ValueError):
                time.sleep(0.2)
                continue
            for s in ready:
                try:
                    data, src = s.recvfrom(4096)
                except OSError:
                    continue
                if s is self.listen:
                    self.on_query(data, src)
                else:
                    name = next((k for k, v in self.ups.items() if v is s), None)
                    if name:
                        self.on_answer(name, data, src)


def main(argv):
    ram = '/var/run/homensai-ov'
    if len(argv) >= 2 and argv[0] == '--ram':
        ram = argv[1]
    with open(os.path.join(ram, 'lanedns.pid'), 'w') as f:
        f.write(str(os.getpid()))
    r = Resolver(ram)
    try:
        return r.run()
    finally:
        r.close()


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
