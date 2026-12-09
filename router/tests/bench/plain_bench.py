# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""R31 docker OpenWrt bench (owner 12.11.2026): the real executor plain_lane_apply with RealIO INSIDE an OpenWrt container.

Bench of 12.11.2026 (LAN runner, Docker Desktop): the official openwrt-23.05.5 and 24.10.4 x86-64 rootfs tarballs (sha256 checked against
downloads.openwrt.org) imported as an image (docker pull of openwrt/rootfs failed on the runner's credential helper over SSH),
container --privileged on its own network, /etc/config/network = plain_network.uci (wan static, empty bridge br-lan), packages
dnsmasq-full conntrack python3-light python3-codecs ip-full tcpdump-mini lua luci-lib-nixio (plain_bench.lua: the Lua twin); a dummy device hw1 stands for the tunnel (netifd
interface hw1, proto static). Copy plain_*.py modules + these files to /usr/lib/homensai-vpn, then:
  sh plain_reset.sh; python3 plain_bench.py setup; python3 plain_bench.py verify full
  sh plain_checks.sh fw4|netifd|nftset2|client <mac> <ip>|redirect|leak|client2|dot ; docker restart -> verify ks, boot
Results are in docs/ROADMAP.md item 20 and the Help topic plain-lanes (verified vs still assumed).
"""
import json
import subprocess
import sys
sys.path.insert(0, '/usr/lib/homensai-vpn')
import plain_lane_apply as X, plain_killswitch as KS, plain_lanes as PL

ROWS = [{'id': 'wireguard:hw1', 'protocol': 'wireguard', 'interface': 'hw1', 'name': 'hw1', 'administrative_state': 'enabled'}]
L1 = {'lane_id': 'L1', 'purpose': 'TV', 'selector': {'kind': 'devices', 'macs': ['aa:bb:cc:dd:ee:01'], 'ips': ['192.168.1.50']},
      'dns': {'resolvers': ['9.9.9.9']}, 'chain': {'p1': {'protocol': 'wireguard', 'servers': ['wireguard:hw1']}}}
L3 = {'lane_id': 'L3', 'purpose': 'Bank', 'selector': {'kind': 'dest', 'cidrs': ['203.0.113.0/24'], 'domainsets': ['example.com']},
      'dns': {'resolvers': ['149.112.112.10']}, 'accept_residual': True,
      'chain': {'p1': {'protocol': 'wireguard', 'servers': ['wireguard:hw1']}}}


def call(body):
    io = X.RealIO()
    return X.rpc(body, io=io, platform='plain-openwrt', rows=ROWS, texts=io.texts(), network=None)


def model():
    io = X.RealIO()
    t = io.texts()
    from plain_owned import servers_from_rows
    servers = servers_from_rows(ROWS, X._sections(t['network']))
    return X.model(X.load_doc(io), servers, X.ctx_from(t))[0], servers, X.ctx_from(t)


def verify(mode):
    m = model()[0]
    return KS.verify(*X.RealIO().snapshot(), m, mode)


if __name__ == '__main__':
    cmd = sys.argv[1]
    if cmd == 'ctx':
        print(json.dumps(X.ctx_from(X.RealIO().texts()), indent=1))
    elif cmd == 'setup':
        print(json.dumps(call({'action': 'enable', 'confirm': True})))
        print(json.dumps(call({'action': 'add', 'lane': L1, 'confirm': True})))
        print(json.dumps(call({'action': 'add', 'lane': L3, 'confirm': True})))
    elif cmd == 'verify':
        print(json.dumps(verify(sys.argv[2])))
    elif cmd == 'boot':
        m, servers, ctx = model()
        print(json.dumps(X.boot(X.RealIO(), servers, ctx)))
    elif cmd == 'tick':
        m, servers, ctx = model()
        print(json.dumps(X.tick(X.RealIO(), {'wireguard:hw1': sys.argv[2]}, servers, ctx, False)))
    elif cmd == 'remove':
        print(json.dumps(call({'action': 'remove', 'lane_id': sys.argv[2], 'confirm': True})))
    elif cmd == 'snap':
        print(json.dumps(X.RealIO().snapshot()[0], indent=1)[:4000])
    elif cmd == 'diff':
        m = model()[0]
        s = X.RealIO().snapshot()[0]
        for name, rules in KS.ks_rules(m) + KS.sel_rules(m):
            have = s['chains'].get(name, {}).get('rules', [])
            for i in range(max(len(rules), len(have))):
                w = rules[i][0] if i < len(rules) else None
                h = have[i] if i < len(have) else None
                if w != h:
                    print(name, i, 'WANT', w)
                    print(name, i, 'HAVE', h)
    elif cmd == 'json':
        print(subprocess.run(['nft', '-j', 'list', 'chain', 'inet', 'homensai', sys.argv[2]], stdout=subprocess.PIPE).stdout.decode()[:3000])
