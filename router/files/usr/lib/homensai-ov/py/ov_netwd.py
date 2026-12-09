# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, lessons 22.11 №12 + №7: the network watchdog against the MT7981 frame-engine TX hang.
Lua twin: lua/ov_netwd.lua (tests/test_ov_l.py replays ov_cases_l.json on both).

Root cause (the internal design notes): the eth0 TX queue of the MT7981 stops («mtk_soc_eth ...
eth0: transmit timed out» every ~5 s), the MTK driver refuses the FE reset («No need to do FE reset !»), conntrack
freezes at an exact number, memory and processes pile up; the kernel never panics by itself and the router stays dead
until the HW watchdog or a power cut. The module therefore watches the network itself:

step(st, persist, sample, cfg) -> (st, persist, verdict|None)   (pure, no I/O)
  sample  = {'up': seconds since boot (/proc/uptime), 'boot': boot_id, 'carrier': bool|None, 'tx': int|None (TX packets
             of the eth device), 'ct': int|None (conntrack entries), 'klog': [kernel lines new since the last sample]}
  persist = {'chain': [boot_id of every boot the watchdog rebooted, in a row]} (kept on flash)
  verdict = {'code', 'reason': 'tx-timeout'|'frozen', 'reboot': bool, 'evidence': True, 'frozen_s', 'chain'}
- trigger A: a new kernel line with «transmit timed out» (the NETDEV WATCHDOG of the eth driver);
- trigger B: the carrier is up AND the eth TX counter AND the conntrack count stayed exactly the same for >= freeze s of
  uptime (the module's probes send every few seconds: a living TX never stands still for 20 s);
- Opus 22.11 OP-M5: a trigger is judged AT THE MOMENT of firing, never remembered from the first min_uptime seconds
  (an early trigger is dropped, a real hang shows again); trigger A counts only an ethN line («eth0: transmit timed
  out», not usb0 / wlan / a bridge); trigger B also needs a default route in main and a LAN neighbour, and the
  freeze timer starts again after a gap of more than GAP s between two samples (the daemon thread was busy in a
  restore / converge: two samples of one blocked thread prove nothing); `busy` (a mode transition or the module lock
  runs) postpones the verdict without latching it; a damaged netwd.json (`persist` is False) = unknown history = no
  reboot (VPN-OWN-140, history=unknown);
- never on a plain WAN-down: carrier down (cable, modem) restarts the freeze timer; an upstream outage keeps TX growing
  (our packets still leave) and conntrack moving (entries expire); an unreadable counter = no trigger B;
- one verdict per boot (latched). The evidence is always saved; a reboot only with the setting enabled (default OFF,
  VPN-OWN-140 otherwise) AND the boot-loop guard (VPN-OWN-142): no verdict before min_uptime s of this boot (a trigger
  waits, it is not lost) and at most max_chain watchdog reboots in a row; the chain is cleared after a boot that lived
  stable_uptime s without a trigger. Everything is counted by uptime and boot_id, never by the wall clock (lesson 7)."""
import re

import ov_codes
import ov_stops as S

C = ov_codes.code

# a12-73: the watchdog limits come from ov_stops (the ONE table)
CFG = {'enabled': False, 'freeze': S.val('netwd_freeze'), 'min_uptime': S.val('netwd_min_uptime'),
       'max_chain': S.val('netwd_max_chain'), 'stable_uptime': S.val('netwd_stable_uptime')}
NUMS = ('freeze', 'min_uptime', 'max_chain', 'stable_uptime')
PATTERN = 'transmit timed out'
ETH_LINE = re.compile(r'\beth[0-9]+: transmit timed out')  # Opus 22.11 OP-M5: an ethN line only
CHAIN_MAX = 8
GAP = S.val('netwd_gap')  # s: a longer silence between two samples restarts the freeze timer (see the header)


def _int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def cfg_of(cfg):
    out = dict(CFG)
    if isinstance(cfg, dict):
        if cfg.get('enabled') is True:
            out['enabled'] = True
        for k in NUMS:
            if _int(cfg.get(k)) and cfg[k] >= 1:
                out[k] = cfg[k]
    out['freeze'] = max(out['freeze'], 10)  # a TX stands still for a few seconds on a quiet line: never below 10 s
    return out


def _chain(persist):
    p = persist if isinstance(persist, dict) else {}
    c = p.get('chain') if isinstance(p.get('chain'), list) else []
    return [b for b in c if isinstance(b, str)][-CHAIN_MAX:]


def step(st, persist, sample, cfg=None):
    cfg = cfg_of(cfg)
    s = sample if isinstance(sample, dict) else {}
    up, boot = s.get('up'), s.get('boot')
    st = dict(st) if isinstance(st, dict) else {}
    unknown = persist is False  # Opus 22.11 OP-M7: a damaged netwd.json is an unknown history
    chain = _chain(persist)
    if not _num(up) or not isinstance(boot, str) or not boot:
        return st, (False if unknown else {'chain': chain}), None  # no uptime / boot id: no decision at all (never the wall clock)
    if st.get('boot') != boot:
        st = {'boot': boot}
    # the boot-loop chain ends after a boot that lived stable_uptime s without a trigger
    if chain and up >= cfg['stable_uptime'] and not st.get('fired') and not st.get('pending') and boot not in chain:
        chain = []
    if unknown and up >= cfg['stable_uptime'] and not st.get('fired'):
        unknown = False  # a boot that lived stable_uptime s without a trigger: the history starts again (the file is healed)
    persist = False if unknown else {'chain': chain}  # False = still unknown: the daemon leaves the damaged file alone
    if st.get('fired'):
        return st, persist, None
    st.pop('pending', None)  # Opus 22.11 OP-M5: nothing is remembered across the min_uptime guard
    reason = None
    klog = s.get('klog') if isinstance(s.get('klog'), list) else []
    if any(isinstance(x, str) and ETH_LINE.search(x) for x in klog):
        reason = 'tx-timeout'
    tx, ct, carrier = s.get('tx'), s.get('ct'), s.get('carrier')
    last = st.get('last')
    gap = _num(last) and (up - last > GAP or up < last)
    st['last'] = up
    frozen = 0
    if carrier is True and s.get('route') is True and s.get('lan') is True and _int(tx) and _int(ct):
        if st.get('tx') == tx and st.get('ct') == ct and _num(st.get('since')) and not gap:
            frozen = up - st['since']
        else:
            st['tx'], st['ct'], st['since'] = tx, ct, up
    else:
        st.pop('tx', None)
        st.pop('ct', None)
        st.pop('since', None)
    if reason is None and frozen >= cfg['freeze']:
        reason = 'frozen'
    if reason is None:
        return st, persist, None
    if up < cfg['min_uptime']:
        return st, persist, None  # the guard: too early in this boot - dropped, a real hang shows again later
    if s.get('busy') is True:
        return st, persist, None  # Opus 22.11 OP-M6: a transition / the module lock runs - postponed, not latched
    st['fired'] = True
    v = {'reason': reason, 'evidence': True, 'frozen_s': frozen, 'chain': len(chain)}
    if not cfg['enabled']:
        v.update(code=C('OWN-NETWD-HANG'), reboot=False)
    elif unknown:
        v.update(code=C('OWN-NETWD-HANG'), reboot=False, history='unknown')  # never a reboot on an unknown history
    elif len(chain) >= cfg['max_chain']:
        v.update(code=C('OWN-NETWD-LOOP-GUARD'), reboot=False)
    else:
        v.update(code=C('OWN-NETWD-REBOOT'), reboot=True)
        persist = {'chain': (chain if chain and chain[-1] == boot else chain + [boot])[-CHAIN_MAX:]}
    return st, persist, v


# I/O helpers (the router; tests replace them) -----------------------------------------------------------------------
def _read(path, limit=256):
    try:
        with open(path) as f:
            return f.read(limit)
    except (OSError, ValueError):
        return None


def _int_of(text):
    t = (text or '').strip()
    return int(t) if t.isdigit() else None


class Kmsg:
    """New kernel lines since the open (/dev/kmsg, non-blocking; reading it never writes to the kernel log)."""

    def __init__(self, path='/dev/kmsg'):
        import os
        self.os, self.fd = os, None
        try:
            self.fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
            os.lseek(self.fd, 0, os.SEEK_END)
        except OSError:
            self.fd = None

    def lines(self, cap=64):
        out = []
        while self.fd is not None and len(out) < cap:
            try:
                rec = self.os.read(self.fd, 8192)
            except BlockingIOError:
                break
            except OSError:  # EPIPE: records overwritten while we slept - continue from the next one
                continue
            if not rec:
                break
            out.append(rec.decode('utf-8', 'replace').split(';', 1)[-1].strip()[:200])
        return out


def _route_up():
    """A default route in the main table (/proc/net/route: destination and mask 00000000)."""
    for line in (_read('/proc/net/route', 8192) or '').splitlines()[1:]:
        f = line.split()
        if len(f) >= 8 and f[1] == '00000000' and f[7] == '00000000':
            return True
    return False


def _lan_neighbour(dev='br-lan'):
    """A reachable LAN client (/proc/net/arp: the LAN bridge, flags 0x2)."""
    for line in (_read('/proc/net/arp', 8192) or '').splitlines()[1:]:
        f = line.split()
        if len(f) >= 6 and f[5] == dev and f[2] == '0x2':
            return True
    return False


def sample(dev, kmsg=None):
    """One reading: only plain counters and sysfs/procfs values that never write to dmesg (lesson 14)."""
    up = (_read('/proc/uptime') or '').split()
    car = _read('/sys/class/net/%s/carrier' % dev)
    return {'up': float(up[0]) if up and up[0].replace('.', '', 1).isdigit() else None,
            'boot': (_read('/proc/sys/kernel/random/boot_id') or '').strip() or None,
            'carrier': None if car is None else car.strip() == '1',
            'tx': _int_of(_read('/sys/class/net/%s/statistics/tx_packets' % dev)),
            'ct': _int_of(_read('/proc/sys/net/netfilter/nf_conntrack_count')),
            'route': _route_up(), 'lan': _lan_neighbour(),
            'klog': kmsg.lines() if kmsg is not None else []}


def evidence(smp, verdict):
    """The evidence record saved before any reboot (small: the sample, the verdict, memory, load)."""
    mem = {}
    for line in (_read('/proc/meminfo', 4096) or '').splitlines():
        k, _, v = line.partition(':')
        if k in ('MemTotal', 'MemAvailable', 'Slab', 'SUnreclaim'):
            mem[k] = v.strip()
    return {'sample': smp, 'verdict': verdict, 'mem': mem, 'load': (_read('/proc/loadavg') or '').strip()}
