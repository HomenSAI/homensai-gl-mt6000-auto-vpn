#!/usr/bin/env python3
# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""100 ms LAN probe of the lab (owner rule 19.11: every open problem is measured with 100 ms probes).
  probe.py echo <ip:port>                    UDP echo server bound to the target address (netns `net`, 198.51.100.1;
                                             bound to 0.0.0.0 the reply would leave with another source address)
  probe.py send <ip:port> <log> [interval]   one datagram every interval (0.1 s) from the LAN client; a reply within
                                             0.5 s = ok. Log line: '<monotonic send time> <seq> <1|0> <rtt ms>'.
  probe.py dnssend <ip:port> <name> <log> [interval]  Ф2: a DNS query every interval (new socket each), same log format
  probe.py gaps <log> <t_from> <t_to>        JSON: sent, lost, the longest run of lost probes in ms (= the gap)
CLOCK_MONOTONIC is one clock for every process of the container, so the test compares it with its own time.monotonic()."""
import json
import socket
import struct
import sys
import time


def echo(addr):
    host, port = addr.rsplit(':', 1)
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind((host, int(port)))
    while True:
        data, addr = s.recvfrom(256)
        s.sendto(data, addr)


def send(target, log, interval):
    host, port = target.rsplit(':', 1)
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(0.02)
    pending = {}
    seq = 0
    nxt = time.monotonic()
    with open(log, 'a', buffering=1) as f:
        while True:
            now = time.monotonic()
            if now >= nxt:
                seq += 1
                pending[seq] = now
                try:
                    s.sendto(str(seq).encode(), (host, int(port)))
                except OSError:
                    pass
                nxt += interval
                if nxt < now:
                    nxt = now + interval
            try:
                data, _ = s.recvfrom(64)
                k = int(data)
                if k in pending:
                    t = pending.pop(k)
                    f.write('%.3f %d 1 %.1f\n' % (t, k, (time.monotonic() - t) * 1000))
            except (socket.timeout, ValueError, OSError):
                pass
            for k in [k for k, t in pending.items() if time.monotonic() - t > 0.5]:
                f.write('%.3f %d 0 -\n' % (pending.pop(k), k))


def dns_query(qid, name):
    q = b''.join(bytes([len(p)]) + p.encode() for p in name.split('.')) + b'\x00'
    return struct.pack('>HHHHHH', qid, 0x0100, 1, 0, 0, 0) + q + struct.pack('>HH', 1, 1)


def dnssend(server, name, log, interval):
    """Ф2: one DNS query (A <name>) every interval from the LAN client, a NEW socket (new source port) each time like a
    stub resolver; an answer FROM the queried address (a72d: like glibc, an answer from another address is ignored) with the same id and rcode 0 within 0.5 s = ok. Same log format as send()."""
    host, port = server.rsplit(':', 1)
    seq = 0
    nxt = time.monotonic()
    with open(log, 'a', buffering=1) as f:
        while True:
            now = time.monotonic()
            if now < nxt:
                time.sleep(nxt - now)
                continue
            seq += 1
            nxt += interval
            if nxt < now:
                nxt = now + interval
            t = time.monotonic()
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.settimeout(0.5)
            ok = False
            try:
                s.sendto(dns_query(seq & 0xffff, name), (host, int(port)))
                while time.monotonic() - t < 0.5:
                    data, src = s.recvfrom(512)
                    if src != (host, int(port)):  # a stub resolver (glibc) ignores an answer from another address: the NAT must undo the redirect
                        continue
                    if len(data) >= 12 and struct.unpack('>H', data[:2])[0] == seq & 0xffff:
                        ok = (data[3] & 0x0f) == 0 and struct.unpack('>H', data[6:8])[0] > 0
                        break
            except (socket.timeout, OSError):
                pass
            finally:
                s.close()
            f.write('%.3f %d %d %s\n' % (t, seq, 1 if ok else 0, '%.1f' % ((time.monotonic() - t) * 1000) if ok else '-'))


def gaps(log, t_from, t_to, interval=0.1):
    rows = []
    with open(log) as f:
        for line in f:
            p = line.split()
            if len(p) == 4 and t_from <= float(p[0]) <= t_to:
                rows.append((float(p[0]), int(p[1]), p[2] == '1'))
    rows.sort(key=lambda r: r[1])
    worst = run = 0
    worst_t = 0.0  # Ф2: the longest run measured in TIME (a DNS query that times out takes 0.5 s, not one interval)
    run_t0 = None
    lost = 0
    first_lost = last_lost = None
    for t, _, ok in rows:
        if ok:
            run = 0
            run_t0 = None
        else:
            lost += 1
            run += 1
            worst = max(worst, run)
            run_t0 = t if run_t0 is None else run_t0
            worst_t = max(worst_t, t - run_t0 + interval)
            first_lost = t if first_lost is None else first_lost
            last_lost = t
    return {'sent': len(rows), 'lost': lost, 'gap_ms': int(round(max(worst * interval, worst_t) * 1000)),
            'first_lost': first_lost, 'last_lost': last_lost}


if __name__ == '__main__':
    if sys.argv[1] == 'echo':
        echo(sys.argv[2])
    elif sys.argv[1] == 'send':
        send(sys.argv[2], sys.argv[3], float(sys.argv[4]) if len(sys.argv) > 4 else 0.1)
    elif sys.argv[1] == 'dnssend':
        dnssend(sys.argv[2], sys.argv[3], sys.argv[4], float(sys.argv[5]) if len(sys.argv) > 5 else 0.1)
    else:
        print(json.dumps(gaps(sys.argv[2], float(sys.argv[3]), float(sys.argv[4]))))
