#!/usr/bin/env python3
# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Lab stand-in for GL's `uci`, `ubus` and `/etc/init.d/vpn-client` (one file, dispatched by the name it is called by).
Only the calls the module makes: uci -q show <config> | uci -q get <key> | uci batch (set/delete/commit on stdin) | uci set <key>=<v> |
uci commit <config>; ubus call network.interface.<name> up|down|status; vpn-client enable|disable|enabled|start|stop; rtp2.sh. State:
$GLSTUB (JSON).
a12-72e: /usr/bin/rtp2.sh = GL's route policy. Like the firmware it does nothing without the marker /tmp/run/vpn-client-booted, removes its
own objects (do_clean) and builds them again only when route_policy.global.enabled is '1'. Its objects here are stand-ins: the ip rule
6000 fwmark 0x2000/0xf000 -> table 1002 (GL marks every LAN packet of a tunnel that way) and, in the gl21 profile, the mangle chain
ROUTE_POLICY hooked from PREROUTING (GL's VPN_PREROUTING_HOOK / ROUTE_POLICY); state 'rtp' = built | clean, 'rtp_runs' counts the runs.
`vpn-client start` = rtp2.sh (GL 4.11.0: the init's start() is `rtp2.sh`).
Not GL: it proves the hand-off contract (what the module writes and in which order), not GL's own behaviour.
Every call is appended to $GLSTUB.calls (the tests check the order: GL back FIRST, then ours removed)."""
import json
import os
import subprocess
import sys
import time

STORE = os.environ.get('GLSTUB', '/lab/gl/store.json')


def load():
    with open(STORE) as f:
        return json.load(f)


def save(s):
    tmp = STORE + '.tmp'
    with open(tmp, 'w') as f:
        json.dump(s, f, indent=1, sort_keys=True)
    os.replace(tmp, STORE)


def q(v):
    return "'" + v.replace("'", "'\\''") + "'"


def uci(args, s):
    args = [a for a in args if a != '-q']
    if args[:1] == ['show'] and len(args) == 2:
        cfg = s['uci'].get(args[1])
        if cfg is None:
            return 1
        out = []
        for name in cfg['.order']:
            sec = cfg[name]
            out.append('%s.%s=%s' % (args[1], name, sec['.type']))
            for k in sec['.opts']:
                v = sec[k]
                out.append('%s.%s.%s=%s' % (args[1], name, k, ' '.join(q(x) for x in v) if isinstance(v, list) else q(v)))
        sys.stdout.write('\n'.join(out) + '\n')
        return 0
    if args[:1] == ['get'] and len(args) == 2:
        parts = args[1].split('.')
        try:
            v = s['uci'][parts[0]][parts[1]][parts[2]]
        except (KeyError, IndexError):
            return 1
        sys.stdout.write((' '.join(v) if isinstance(v, list) else v) + '\n')
        return 0
    if args[:1] == ['set'] and len(args) == 2:  # a12-72e: `uci set route_policy.global.enabled=0` (RTP_OFF / rtp_on)
        key, _, val = args[1].partition('=')
        cfg, sec, opt = key.split('.')
        sect = s['uci'][cfg][sec]
        sect[opt] = val.strip("'")
        if opt not in sect['.opts']:
            sect['.opts'].append(opt)
        save(s)
        return 0
    if args[:1] == ['commit']:
        return 0
    if args[:1] == ['batch']:
        for line in sys.stdin.read().split('\n'):
            line = line.strip()
            if not line or line.startswith('commit'):
                continue
            op, rest = line.split(' ', 1)
            key, _, val = rest.partition('=')
            cfg, sec, opt = key.split('.')
            sect = s['uci'][cfg][sec]
            if op == 'set':
                sect[opt] = val.strip("'")
                if opt not in sect['.opts']:
                    sect['.opts'].append(opt)
            elif op == 'delete':
                sect.pop(opt, None)
                if opt in sect['.opts']:
                    sect['.opts'].remove(opt)
        save(s)
        return 0
    return 1


def ubus(args, s):
    if args[:1] == ['-t'] and len(args) > 2:  # `ubus -t <s> call ...` (a72c B0: the module asks the product with a timeout)
        args = args[2:]
    if args[:3] == ['call', 'homensai-vpn', 'auto_live']:  # a72c B0: the product's own view of its Auto (auto_live.snapshot)
        sys.stdout.write(json.dumps({'auto_control': {'requested': s.get('product_auto', 'off'), 'pair_phase': None}}) + '\n')
        return 0
    if args[:3] == ['call', 'network', 'reload']:  # -73 indep: the hand-off makes the kernel follow GL's config (netifd)
        s['net_reloads'] = s.get('net_reloads', 0) + 1
        save(s)
        return 0
    if len(args) < 3 or args[0] != 'call' or not args[1].startswith('network.interface.'):
        return 1
    name = args[1][len('network.interface.'):]
    if args[2] == 'status':
        sys.stdout.write(json.dumps({'up': _up_now(s, name)}) + '\n')
        return 0
    if args[2] in ('up', 'down'):
        if args[2] == 'up' and not s['up'].get(name):
            s.setdefault('up_t', {})[name] = time.time()
        s['up'][name] = args[2] == 'up'
        save(s)
        return 0
    return 1


def _up_now(s, name):
    """a12-72e FIX (stage V: GL's wgclient is «up» only after its handshake, tens of seconds or never): store 'slow' {client: seconds
    after its start | -1 = never}; a client without an entry is up at once (as before)."""
    up = bool(s['up'].get(name))
    d = (s.get('slow') or {}).get(name)
    if not up or d is None:
        return up
    t0 = (s.get('up_t') or {}).get(name)
    return d >= 0 and t0 is not None and time.time() - t0 >= d


BOOTED = '/tmp/run/vpn-client-booted'


def _rtp_objects(build):
    """The stand-ins of GL's route-policy objects in the router namespace: removed (do_clean) or built."""
    gl21 = os.path.isdir('/lab/gl21')
    for _ in range(8):  # do_clean: every copy goes
        if subprocess.run(['ip', 'rule', 'del', 'priority', '6000', 'fwmark', '0x2000/0xf000', 'table', '1002'],
                          stderr=subprocess.DEVNULL).returncode != 0:
            break
    if gl21:
        for _ in range(8):
            if subprocess.run(['iptables', '-w', '5', '-t', 'mangle', '-D', 'PREROUTING', '-j', 'ROUTE_POLICY'],
                              stderr=subprocess.DEVNULL).returncode != 0:
                break
        subprocess.run(['iptables', '-w', '5', '-t', 'mangle', '-F', 'ROUTE_POLICY'], stderr=subprocess.DEVNULL)
        subprocess.run(['iptables', '-w', '5', '-t', 'mangle', '-X', 'ROUTE_POLICY'], stderr=subprocess.DEVNULL)
    if not build:
        return
    subprocess.run(['ip', 'rule', 'add', 'priority', '6000', 'fwmark', '0x2000/0xf000', 'table', '1002'], check=False)
    if gl21:
        for argv in (['-N', 'ROUTE_POLICY'], ['-A', 'ROUTE_POLICY', '-j', 'RETURN'], ['-A', 'PREROUTING', '-j', 'ROUTE_POLICY']):
            subprocess.run(['iptables', '-w', '5', '-t', 'mangle'] + argv, check=False)


def rtp2(args, s):
    """GL's /usr/bin/rtp2.sh (any argument: the lab has no `network reload` to skip)."""
    if not os.path.exists(BOOTED):
        return 0  # the firmware: `[ -f /tmp/run/vpn-client-booted ] || exit 0`
    on = s['uci'].get('route_policy', {}).get('global', {}).get('enabled') == '1'
    _rtp_objects(on)
    s['rtp'] = 'built' if on else 'clean'
    s['rtp_runs'] = s.get('rtp_runs', 0) + 1
    save(s)
    return 0


def vpn_client(args, s):
    rc = s.setdefault('rc_dir', '/etc/rc.d')
    names = ('S99vpn-client', 'K10vpn-client')
    if args[:1] == ['enable']:
        for n in names:
            open(os.path.join(rc, n), 'w').close()
    elif args[:1] == ['disable']:
        for n in names:
            try:
                os.remove(os.path.join(rc, n))
            except OSError:
                pass
    elif args[:1] == ['start']:
        s['running'] = True
        for name, sec in s['uci']['network'].items():
            if name != '.order' and sec.get('proto') in ('wgclient', 'ovpnclient') and sec.get('auto') != '0':
                if not s['up'].get(name):
                    s.setdefault('up_t', {})[name] = time.time()
                s['up'][name] = True
    elif args[:1] == ['stop']:  # (GL 4.11.0 has no stop(): the lab keeps the -72d stand-in - clients down, GL's kill switch flushed)
        s['running'] = False
        for name in list(s['up']):
            s['up'][name] = False
    elif args[:1] == ['enabled']:  # rc.common: 0 when a start link exists (GL's failover trigger asks this first)
        return 0 if any(os.path.exists(os.path.join(rc, n)) for n in names) else 1
    else:
        return 1
    save(s)
    if args[:1] == ['start']:  # a12-72e: GL's start() IS rtp2.sh
        rtp2([], s)
    if args[:1] in (['start'], ['stop']):  # GL's own kill switch lives while its client runs (lab table inet lab_gl)
        import subprocess
        subprocess.run(['nft', 'flush', 'chain', 'inet', 'lab_gl', 'gl_ks'], check=False)
        if args[0] == 'start':
            subprocess.run(['nft', 'add', 'rule', 'inet', 'lab_gl', 'gl_ks', 'iifname', 'br-lan', 'oifname', 'wan0',
                            'drop'], check=False)
    return 0


def main():
    me = os.path.basename(sys.argv[0])
    s = load()
    with open(STORE + '.calls', 'a') as f:
        f.write(json.dumps([me] + sys.argv[1:]) + '\n')
    if me == 'uci':
        return uci(sys.argv[1:], s)
    if me == 'ubus':
        return ubus(sys.argv[1:], s)
    if me == 'rtp2.sh':
        return rtp2(sys.argv[1:], s)
    return vpn_client(sys.argv[1:], s)


if __name__ == '__main__':
    sys.exit(main())
