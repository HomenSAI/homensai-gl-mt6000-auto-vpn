# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""A small kernel emulator for the own VPN plans (tests only): links, WireGuard peers (cryptokey routing: allowed-ips on one
peer moves away from the others), addresses, per-table default/blackhole routes, ip rules and the nft table text.
It understands exactly the argv forms ov_plan emits; anything else raises EmuError (so a new command form cannot pass
unnoticed). stdin is given as the plan's reference ('key:i1', 'psk:s7', 'nft:union'); texts are resolved by the caller."""
import copy
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '../../files/usr/lib/homensai-ov/py'))
import ov_plan  # noqa: E402  (a72c B7: the iptables scripts of the plan are recognised by their text)


class EmuError(Exception):
    pass


class Kernel:
    def __init__(self):
        self.links = {}       # dev -> {'identity', 'address': [..], 'mtu', 'up'}
        self.peers = {}       # dev -> {pub: {'host', 'port', 'keepalive', 'psk', 'allowed'}}
        self.routes = {}      # table -> dev
        self.blackholes = set()
        self.rules = []       # (prio, tuple(spec))
        self.nft = None
        self.ipt = {'chains': {}, 'jumps': set()}  # a72c B7: the iptables nat part {chain: [rule text]}, {(builtin, chain)}
        self.lanes = {}       # set name -> elements (a re-apply must keep them)
        self.ct_deleted = []  # Ф2: targeted conntrack deletions (reply-dst addresses)

    @classmethod
    def from_observed(cls, o, servers=None):
        k = cls()
        if not o:
            return k
        for l in o['links']:
            k.links[l['dev']] = {'identity': l['identity'], 'address': list(l['address']), 'mtu': l['mtu'], 'up': True}
            k.peers[l['dev']] = {}
        for p in o['peers']:
            k.peers.setdefault(p['dev'], {})[p['pub']] = {'host': p['host'], 'port': p['port'], 'keepalive': p['keepalive'],
                                                          'psk': 'psk:' + p['server'] if p.get('psk') else None,
                                                          'allowed': bool(p.get('allowed'))}
        for r in o['routes']:
            k.routes[r['table']] = r['dev']
        k.blackholes = set(o['blackholes'])
        for r in o['rules']:
            spec = ('iif', r['iif'], 'lookup', str(r['table'])) if r.get('iif') else (
                'fwmark', '%s/%s' % (r['mark'], r['mask']), 'lookup', str(r['table']))
            if r.get('suppress') is not None:
                spec = spec + ('suppress_prefixlength', str(r['suppress']))
            k.rules.append((r['prio'], spec))
        k.nft = o['nft']
        if o.get('ipt_present') and o['nft'] is not None:  # a72c B7: the kernel holds the nat part of that text, hooked
            k.nft = ov_plan.fw_nft_text(o['nft'])
            k.run(list(ov_plan.IPT_RESTORE), None, ov_plan.ipt_text(o['nft']))
            k.run(list(ov_plan.IPT_HOOKS))
        return k

    def snapshot(self):
        return copy.deepcopy({'links': self.links, 'peers': self.peers, 'routes': self.routes,
                              'blackholes': sorted(self.blackholes), 'rules': sorted(self.rules), 'nft': self.nft,
                              'ipt': {'chains': self.ipt['chains'], 'jumps': sorted(self.ipt['jumps'])}})

    # ------------------------------------------------------------------------------------------------------------------
    def run(self, argv, stdin=None, text=None):
        a = list(argv)
        if a[:2] == ['nft', '-f']:
            if a != ['nft', '-f', '/dev/stdin'] or text is None:
                raise EmuError(a)
            self.nft = text
            for line in text.split('\n'):
                if line.startswith('add set inet homensai_ov lane_'):
                    self.lanes.setdefault(line.split()[4], ['kept'])
            return
        if a == ov_plan.IPT_RESTORE:  # a72c B7: `iptables-restore -w 5 --noflush` of ONE table: our two chains, rewritten atomically
            return self._ipt_restore(text)
        if a == ov_plan.IPT_HOOKS:
            for chain in self.IPT_ALL:
                if chain not in self.ipt['chains']:
                    raise EmuError('hook of a missing chain ' + chain)
            self.ipt['jumps'] |= {('PREROUTING', ov_plan.IPT_DNS), ('POSTROUTING', ov_plan.IPT_POST), ('FORWARD', ov_plan.IPT_FWD),
                                  ('PREROUTING', ov_plan.IPT_RAW), ('INPUT', ov_plan.IPT_IN)}  # a72d: four jumps in three tables; a12-107: + INPUT
            return
        if a == ov_plan.IPT_REMOVE:
            self.ipt = {'chains': {}, 'jumps': set()}
            return
        if a == ov_plan.IPT_UNHOOK:
            self.ipt['jumps'] = set()
            return
        if a == ov_plan.IPT_DELETE:
            if self.ipt['jumps']:
                raise EmuError('chains still referenced')
            self.ipt['chains'] = {}
            return
        if a == ['nft', 'delete', 'table', 'inet', 'homensai_ov']:
            if self.nft is None:
                raise EmuError('no table')
            self.nft = None
            self.lanes = {}
            return
        if a[:3] == ['ip', 'link', 'add']:
            if len(a) != 7 or a[3] != 'dev' or a[5:] != ['type', 'wireguard'] or a[4] in self.links:
                raise EmuError(a)
            self.links[a[4]] = {'identity': None, 'address': [], 'mtu': 1420, 'up': False}
            self.peers[a[4]] = {}
            return
        if a[:3] == ['ip', 'link', 'del']:
            if len(a) != 5 or a[4] not in self.links:
                raise EmuError(a)
            dev = a[4]
            del self.links[dev]
            del self.peers[dev]
            for t in [t for t, d in self.routes.items() if d == dev]:
                del self.routes[t]
            return
        if a[:4] == ['ip', 'link', 'set', 'dev']:
            dev = a[4]
            if dev not in self.links or a[5] != 'mtu' or len(a) not in (7, 8) or (len(a) == 8 and a[7] != 'up'):
                raise EmuError(a)
            self.links[dev]['mtu'] = int(a[6])
            if len(a) == 8:
                self.links[dev]['up'] = True
            return
        if a[:2] == ['ip', 'address']:
            if len(a) != 6 or a[4] != 'dev' or a[5] not in self.links:
                raise EmuError(a)
            addrs = self.links[a[5]]['address']
            if a[2] == 'add':
                if a[3] in addrs:
                    raise EmuError('exists')
                addrs.append(a[3])
            elif a[2] == 'del':
                if a[3] not in addrs:
                    raise EmuError('absent')
                addrs.remove(a[3])
            else:
                raise EmuError(a)
            return
        if a[:2] == ['ip', 'route']:
            return self._route(a)
        if a[:2] == ['ip', 'rule']:
            if a[3] != 'priority' or len(a) not in (9, 11) or (len(a) == 11 and a[9] != 'suppress_prefixlength'):
                raise EmuError(a)
            entry = (int(a[4]), tuple(a[5:]))
            if a[2] == 'add':
                self.rules.append(entry)
            elif a[2] == 'del':
                if entry not in self.rules:
                    raise EmuError('no rule')
                self.rules.remove(entry)
            else:
                raise EmuError(a)
            return
        if a[:2] == ['wg', 'set']:
            return self._wg(a, stdin)
        if a[:5] == ['conntrack', '-D', '-f', 'ipv4', '--reply-dst'] and len(a) == 6:  # Ф2: only targeted, never -F
            self.ct_deleted.append(a[5])
            return
        raise EmuError(a)

    IPT_ALL = (ov_plan.IPT_DNS, ov_plan.IPT_POST, ov_plan.IPT_FWD, ov_plan.IPT_RAW, ov_plan.IPT_IN)
    IPT_TABLES = {'nat': (ov_plan.IPT_DNS, ov_plan.IPT_POST), 'filter': (ov_plan.IPT_FWD, ov_plan.IPT_IN), 'raw': (ov_plan.IPT_RAW,)}

    def _ipt_restore(self, text):
        """a72d: `iptables-restore -w 5 --noflush` of the three tables (nat, filter, raw), each `*table ... COMMIT`; only our own chains
        may be declared, flushed or written; every table is a unit (a bad line anywhere = nothing applied)."""
        if not isinstance(text, str) or not text.startswith('*') or not text.endswith('COMMIT\n'):
            raise EmuError('iptables-restore text')
        new = {}
        table = None
        for line in text.split('\n')[:-1]:
            if line.startswith('*'):
                table = line[1:]
                if table not in self.IPT_TABLES:
                    raise EmuError('foreign table ' + table)
                continue
            if line == 'COMMIT':
                table = None
                continue
            if table is None:
                raise EmuError('line outside a table ' + line)
            if line.startswith(':'):
                name = line[1:].split(' ')[0]
                if name not in self.IPT_TABLES[table]:
                    raise EmuError('foreign chain ' + name)
                new.setdefault(name, self.ipt['chains'].get(name, []))
            elif line.startswith('-F '):
                if line[3:] not in new:
                    raise EmuError('flush of an undeclared chain')
                new[line[3:]] = []
            elif line.startswith('-A '):
                chain, _, rule = line[3:].partition(' ')
                if chain not in new:
                    raise EmuError('rule in an undeclared chain')
                new[chain] = new[chain] + [rule]
            else:
                raise EmuError('iptables-restore line ' + line)
        self.ipt['chains'].update(new)

    def _route(self, a):
        if a[-2:] == ['proto', '199']:  # stage A: our routes carry proto 199 (only on replace: a del matches any proto)
            if a[2] != 'replace':
                raise EmuError(a)
            a = a[:-2]
        elif a[2] == 'replace':
            raise EmuError(('stage A: a route replace without proto 199', a))
        t = int(a[-1])
        if a[-2] != 'table':
            raise EmuError(a)
        if a[2:5] == ['replace', 'blackhole', 'default'] and a[5:7] == ['metric', '65535'] and len(a) == 9:
            self.blackholes.add(t)
        elif a[2:5] == ['del', 'blackhole', 'default'] and a[5:7] == ['metric', '65535'] and len(a) == 9:
            if t not in self.blackholes:
                raise EmuError('no blackhole')
            self.blackholes.discard(t)
        elif a[2:5] == ['replace', 'default', 'dev'] and len(a) == 8:
            if a[5] not in self.links:
                raise EmuError('no device')
            self.routes[t] = a[5]
        elif a[2:5] == ['del', 'default', 'dev'] and len(a) == 8:
            if self.routes.get(t) != a[5]:
                raise EmuError('no route')
            del self.routes[t]
        else:
            raise EmuError(a)

    def _wg(self, a, stdin):
        dev = a[2]
        if dev not in self.links:
            raise EmuError('no device')
        if a[3] == 'private-key':
            if a[4:] != ['/dev/stdin'] or not isinstance(stdin, str) or not stdin.startswith('key:'):
                raise EmuError(a)
            self.links[dev]['identity'] = stdin[4:]
            for p in self.peers[dev].values():
                p['session'] = False
            return
        if a[3] != 'peer':
            raise EmuError(a)
        pub = a[4]
        rest = a[5:]
        peers = self.peers[dev]
        if rest == ['remove']:
            if pub not in peers:
                raise EmuError('no peer')
            del peers[pub]
            return
        p = peers.setdefault(pub, {'host': None, 'port': None, 'keepalive': 0, 'psk': None, 'allowed': False})
        i = 0
        while i < len(rest):
            k = rest[i]
            v = rest[i + 1] if i + 1 < len(rest) else None
            if k == 'preshared-key' and v == '/dev/stdin' and isinstance(stdin, str) and stdin.startswith('psk:'):
                p['psk'] = stdin
            elif k == 'endpoint' and v and v.count(':') == 1:
                p['host'], port = v.split(':')
                p['port'] = int(port)
            elif k == 'persistent-keepalive' and v and v.isdigit():
                p['keepalive'] = int(v)
            elif k == 'allowed-ips' and v == '0.0.0.0/0':
                for other in peers.values():
                    other['allowed'] = False
                p['allowed'] = True
            else:
                raise EmuError(a)
            i += 2

    # ------------------------------------------------------------------------------------------------------------------
    def observed(self, identities_by_dev=None):
        """The kernel in the ov_plan observed form (for comparison with ov_plan.after)."""
        links = [{'dev': d, 'identity': v['identity'], 'address': list(v['address']), 'mtu': v['mtu']}
                 for d, v in sorted(self.links.items())]
        peers = []
        for d in sorted(self.peers):
            for pub, p in sorted(self.peers[d].items()):
                peers.append({'dev': d, 'pub': pub, 'host': p['host'], 'port': p['port'], 'keepalive': p['keepalive'],
                              'psk': p['psk'] is not None, 'allowed': p['allowed']})
        return {'links': links, 'peers': peers, 'routes': [{'table': t, 'dev': d} for t, d in sorted(self.routes.items())],
                'blackholes': sorted(self.blackholes), 'rules': sorted(self.rules), 'nft': self.nft}

    def check(self):
        """Safety invariants after every step; returns a list of violations."""
        bad = []
        for prio, spec in self.rules:
            if 'suppress_prefixlength' in spec:  # Ф2: main without its default route (local subnets only)
                continue
            t = int(spec[-1])
            if t not in self.blackholes:
                bad.append('rule %d -> table %d without blackhole (LAN would fall through to WAN)' % (prio, t))
        if self.nft is not None:
            allowed = ''
            for line in self.nft.split('\n'):
                if ' oifname {' in line and line.endswith(' accept'):
                    allowed = line
            for t, dev in self.routes.items():
                if any(r[1][-1] == str(t) for r in self.rules) and '"%s"' % dev not in allowed:
                    bad.append('active route via %s (table %d) is not allowed by the kill switch' % (dev, t))
        for dev, ps in self.peers.items():
            if sum(1 for p in ps.values() if p['allowed']) > 1:
                bad.append('two peers carry allowed-ips on ' + dev)
        return bad
