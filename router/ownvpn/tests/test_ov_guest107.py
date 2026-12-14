# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-107 guest (stand MT3000 on -106, 29.11 13:10, own mode on): the owner's phone joined GL's guest Wi-Fi
(GL-MT3000-c3f-Guest, br-guest 192.168.9.1/24, zone guest with forwarding guest -> wan) and had NO internet: only br-lan had the pair rule,
the DNS redirect and the forward accept; every other network was blocked by hv_ov_out (no leak, but no service). Now:
  1  every LAN-side network of GL (a firewall zone with an enabled forwarding to the WAN zone: lan, guest, iot, the router's VPN server
     clients) is read from /etc/config/network + /etc/config/firewall (ov_uci.parse_file, ov_model.lan_nets) and carried through the pair
     channel like br-lan (ov_model.net_plan carry): the pair rule + the suppress rule per device, the forward accept into our tunnels
     (hv_ov_carry), the answers among the exits of hv_ov_out, the lane marks, the DNS redirect + the module dnsmasq listening on it, the
     iptables part (HV_OV_FWD / HV_OV_DNS / HV_OV_RAW), the routing kill switch; the IPv6 drop and the DNS deny cover it as before;
  2  the owner's path per network (settings net_mode, RPC ownvpn net:<device> 0 vpn / 1 direct with ack:'risk' / 2 block), live (reload);
  3  a network that appears while the mode is on is carried at the next read (one tick); unknown = blocked, never direct;
  4  the return leaves nothing: the teardown plan removes every rule of these networks, the blind return names them too.
Both twins: Python is the reference, the Lua twin runs the pure calls (ov_driver_srv.lua) and the App steps (ov_driver_guest107.lua)."""
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
LIBLUA = (PKG / 'lua').resolve()
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(HERE))
import gen_ov_cases as G  # noqa: E402
import ov_codes  # noqa: E402
import ov_dns  # noqa: E402
import ov_emu  # noqa: E402
import ov_kernel  # noqa: E402
import ov_main  # noqa: E402
import ov_model  # noqa: E402
import ov_plan  # noqa: E402
import ov_uci  # noqa: E402
import test_ov_core as core  # noqa: E402
from test_ov_srv import LUA, Twin  # noqa: E402

C = ov_codes.code

# the stand's GL files (29.11, -106), in the uci file syntax (secrets never were in these two files)
NET = """config interface 'loopback'
	option device 'lo'
	option proto 'static'

config device
	option name 'br-lan'
	option type 'bridge'
	list ports 'eth1'

config interface 'lan'
	option device 'br-lan'
	option proto 'static'
	option ipaddr '192.168.12.1'

config interface 'wan'
	option device 'eth0'
	option proto 'dhcp'

config interface 'wan6'
	option device '@wan'
	option proto 'dhcpv6'

config interface 'guest'
	option proto 'static'
	option ipaddr '192.168.9.1'
	option device 'br-guest'
	option disabled '0'

config device
	option name 'br-guest'
	option type 'bridge'

config interface 'iot'
	option device 'br-iot'
	option proto 'static'
	option disabled '1'

config interface 'wwan'
	option proto 'dhcp'
"""
FW = """config zone
	option name 'lan'
	option network 'lan'
	option forward 'ACCEPT'

config zone
	option name 'wan'
	list network 'wan'
	list network 'wan6'
	list network 'wwan'
	option masq '1'

config forwarding
	option src 'lan'
	option dest 'wan'
	option enabled '1'

config zone
	option name 'guest'
	option network 'guest'

config forwarding
	option src 'guest'
	option dest 'wan'
	option enabled '1'

config zone
	option name 'iot'
	option network 'iot'

config forwarding
	option src 'iot'
	option dest 'wan'
	option enabled '1'
"""
FW_LAN_ONLY = FW.split("config zone\n\toption name 'guest'")[0]
NET_LAN_ONLY = NET.split("config interface 'guest'")[0]
MODEL = G.model_of(0)  # pair c1 (table 5201, prio 5290), lane c2 (mark 0x00020000), tunnels ovw1 / ovw2


def secs(text):
    return ov_uci.parse_file(text)[0]


def listing(text):
    """Our nft text -> the plain `nft list table` form (one chain block per chain, `counter` printed with numbers)."""
    chains, order, sets = {}, [], []
    for line in text.split('\n'):
        if line.startswith('add set inet homensai_ov '):
            sets.append(line.split()[4])
        if line.startswith('add rule inet homensai_ov '):
            ch, _, rest = line[len('add rule inet homensai_ov '):].partition(' ')
            if ch not in chains:
                chains[ch] = []
                order.append(ch)
            chains[ch].append(re.sub(r'counter', 'counter packets 0 bytes 0', rest))
    out = ['table inet homensai_ov {']
    for x in sets:
        out += ['\tset %s {' % x, '\t\ttype ipv4_addr', '\t}', '']
    for ch in order:
        # a13-137 F1: the forward chain is printed with its real hook (a chain without it is a BROKEN table, never recognised)
        hook = 'forward priority -5' if ch == 'forward' else 'x priority 0'
        out += ['\tchain %s {' % ch, '\t\ttype filter hook %s; policy accept;' % hook] + ['\t\t' + r for r in chains[ch]] + ['\t}']
    return '\n'.join(out + ['}', ''])


# ------------------------------------------------------------------------------------------------------------------- the pure parts
class Detect(Twin):
    def test_the_uci_file_reader(self):
        s = self.call('ov_uci.parse_file', "config zone\n\toption name 'g'  # c\n\tlist network \"a b\"\n\tlist network c\nconfig x 'n'\n"
                                           "\toption k 'it''s'\nbroken 'line\n")
        self.assertEqual(s[0][0], {'.name': 'anon_zone_0', '.type': 'zone', 'name': 'g', 'network': ['a b', 'c']})
        self.assertEqual(s[0][1], {'.name': 'n', '.type': 'x', 'k': 'its'})
        self.assertEqual(s[1], 1)  # the open quote: counted, never guessed
        self.call('ov_uci.parse_file', NET)
        self.call('ov_uci.parse_file', None)

    def test_every_lan_side_network_of_the_stand(self):
        n = self.call('ov_model.lan_nets', secs(NET), secs(FW), [])
        self.assertEqual([(x['name'], x['dev'], x['zone'], x['off']) for x in n],
                         [('lan', 'br-lan', 'lan', False), ('guest', 'br-guest', 'guest', False), ('iot', 'br-iot', 'iot', True)])
        # the WAN side never: wan / wan6 (@wan alias) / wwan are in the wan zone; a WAN device is never listed
        self.assertEqual([x['dev'] for x in self.call('ov_model.lan_nets', secs(NET), secs(FW), ['br-guest'])], ['br-lan', 'br-iot'])
        # a forwarding switched off = not LAN-side (stays blocked); only br-lan without any file
        off = FW.replace("option src 'iot'\n\toption dest 'wan'\n\toption enabled '1'", "option src 'iot'\n\toption dest 'wan'\n\toption enabled '0'")
        self.assertEqual([x['dev'] for x in self.call('ov_model.lan_nets', secs(NET), secs(off), [])], ['br-lan', 'br-guest'])
        self.assertEqual(self.call('ov_model.lan_nets', [], [], []), [{'name': 'lan', 'dev': 'br-lan', 'zone': 'lan', 'off': False}])
        # the older bridge syntax, GL's WireGuard server, a device of ours / lo are never taken
        net2 = (NET + "config interface 'old'\n\toption type 'bridge'\n\toption ifname 'eth2'\n"
                "config interface 'wgserver'\n\toption proto 'wgserver'\n"
                "config interface 'bad'\n\toption device 'ovw3'\n")
        fw2 = FW + "".join("config zone\n\toption name '%s'\n\toption network '%s'\nconfig forwarding\n\toption src '%s'\n\toption dest 'wan'\n"
                           % (z, z, z) for z in ('old', 'wgserver', 'bad'))
        n2 = self.call('ov_model.lan_nets', secs(net2), secs(fw2), [])
        self.assertEqual([x['dev'] for x in n2], ['br-lan', 'br-guest', 'br-iot', 'br-old', 'wgserver'])

    def test_the_path_of_every_network(self):
        n = ov_model.lan_nets(secs(NET), secs(FW), [])
        p = self.call('ov_model.net_plan', n, {}, [], [])
        self.assertEqual((p['carry'], p['direct'], p['block']), (['br-guest', 'br-iot'], [], []))  # the default: through the VPN
        self.assertEqual([(x['dev'], x['mode'], x['fixed']) for x in p['nets']],
                         [('br-lan', 'vpn', True), ('br-guest', 'vpn', False), ('br-iot', 'vpn', False)])
        p = self.call('ov_model.net_plan', n, {'br-guest': 'direct', 'br-iot': 'block', 'br-lan': 'direct'}, [], [])
        self.assertEqual((p['carry'], p['direct'], p['block']), ([], ['br-guest'], ['br-iot']))
        self.assertEqual(p['nets'][0]['mode'], 'vpn')  # br-lan is never direct
        # the older list direct_ifaces still counts, the page's choice wins; a WAN device is never direct; garbage = the default
        p = self.call('ov_model.net_plan', n, {'br-iot': 'vpn', 'br-guest': 7}, ['br-iot', 'br-guest', 'eth0', 'br-x'], ['eth0'])
        self.assertEqual((p['carry'], p['direct'], p['block']), (['br-iot'], ['br-guest', 'br-x'], []))
        self.call('ov_model.net_plan', None, None, None, None)

    def test_the_desired_state_carries_the_guest(self):
        d = self.call('ov_model.desired', MODEL, None, {'carry': ['br-guest', 'br-guest', 'br-lan', 'ovw9', 'eth0', 'br-d'],
                                                         'direct': ['br-d'], 'wan': ['eth0'], 'dns': 5358})
        self.assertEqual(d['carry'], ['br-guest'])
        rules = [(r['prio'], r.get('iif'), r.get('mark'), r['table'], r.get('suppress')) for r in d['rules']]
        self.assertIn((5290, 'br-guest', None, 5201, None), rules)
        self.assertIn((5200, 'br-guest', None, 'main', 0), rules)
        self.assertIn((5290, 'br-lan', None, 5201, None), rules)
        self.assertEqual(len([r for r in rules if r[1] == 'br-guest']), 2)  # a lane rule is by mark: no device
        self.assertNotIn('carry', ov_model.desired(MODEL, None, {}))  # no carried network: the state of every earlier build
        # the boot path (only the pair first): the guest's pair rule is there from the first plan
        d1 = self.call('ov_model.desired', MODEL, ['c1'], {'carry': ['br-guest']})
        self.assertIn({'prio': 5290, 'table': 5201, 'iif': 'br-guest'}, d1['rules'])


class Firewall(Twin):
    def text(self, carry, dns=5358, lanes=None):
        lanes = [{'set': 'dst_net676', 'mark': '0x00020000', 'sport': 5362}] if lanes is None else lanes
        return ov_plan.nft_text(['ovw1', 'ovw2'], lanes, None, dns, None, None, False, False, carry)

    def test_the_nft_text_of_a_carried_network(self):
        t = self.call('ov_plan.nft_text', ['ovw1', 'ovw2'], [{'set': 'dst_net676', 'mark': '0x00020000', 'sport': 5362}], None, 5358,
                      None, ['br-d'], False, False, ['br-guest'])
        lines = t.split('\n')
        self.assertIn('add rule inet homensai_ov forward iifname "br-guest" oifname { "ovw1", "ovw2" } accept comment "hv_ov_carry"', lines)
        self.assertIn('add rule inet homensai_ov forward iifname != { "br-d" } oifname != { "br-lan", "ovw1", "ovw2", "br-d", "br-guest" } '
                      'counter drop comment "hv_ov_out"', lines)
        self.assertIn('add rule inet homensai_ov dstnat iifname "br-guest" udp dport 53 counter redirect to :5358', lines)
        self.assertIn('add rule inet homensai_ov dstnat iifname "br-guest" tcp dport 53 counter redirect to :5358', lines)
        self.assertEqual(len([x for x in lines if x.startswith('add rule inet homensai_ov prerouting iifname "br-guest" ')]), 2)  # the lane
        # the IPv6 drop and the DNS deny are not exempt for a carried network (only «direct» is)
        self.assertIn('add rule inet homensai_ov forward iifname != { "br-d" } oifname != { "br-d" } meta nfproto ipv6 counter drop comment '
                      '"hv_ov_leak6"', lines)
        self.assertTrue(any(x.startswith('add rule inet homensai_ov input iifname != { "lo", "br-d" } udp dport 53 ') for x in lines))
        # without a carried network the text is exactly the earlier one
        self.assertEqual(self.text(None), self.text([]))
        self.assertNotIn('br-guest', self.text(None))
        self.call('ov_plan.nft_text', [], [], None, None, None, None, False, False, ['br-guest'])  # no tunnel: no accept, still in hv_ov_out

    def test_the_iptables_part_of_a_carried_network(self):
        ipt = self.call('ov_plan.ipt_text', self.text(['br-guest']))
        for line in ('-A HV_OV_DNS -i br-guest -p udp -m udp --dport 53 -j REDIRECT --to-ports 5358',
                     '-A HV_OV_DNS -i br-guest -p tcp -m tcp --dport 53 -j REDIRECT --to-ports 5358',
                     '-A HV_OV_FWD -i br-guest -o ovw1 -j ACCEPT',
                     '-A HV_OV_FWD -i ovw2 -o br-guest -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT',
                     '-A HV_OV_RAW -i br-guest -p udp -m udp --dport 53 -j ACCEPT',
                     # critic 107 HIGH-2: the redirected DNS is accepted at the resolver's port (filter INPUT, before GL's zone reject)
                     '-A HV_OV_IN -i br-guest -p udp -m udp --dport 5358 -j ACCEPT',
                     '-A HV_OV_IN -i br-guest -p tcp -m tcp --dport 5358 -j ACCEPT'):
            self.assertIn(line, ipt.split('\n'))
        self.assertNotIn('-A HV_OV_IN -i br-lan', ipt)  # only the carried devices (br-lan's zone accepts its input)
        self.assertIn(':HV_OV_IN - [0:0]\n-F HV_OV_FWD\n-F HV_OV_IN', self.call('ov_plan.ipt_text', self.text(None)))  # always declared
        self.assertEqual(self.call('ov_plan.ipt_text', self.text(None)), ov_plan.ipt_text(self.text([])))
        nd = self.call('ov_plan.ipt_text', self.text(['br-guest'], dns=None))  # the module DNS off: no redirect, the forward accept stays
        self.assertNotIn('-A HV_OV_DNS -i br-guest', nd)
        self.assertNotIn('-A HV_OV_IN', nd)
        self.assertIn('-A HV_OV_FWD -i br-guest -o ovw1 -j ACCEPT', nd)

    def test_the_kernel_reader_knows_the_carried_network(self):
        t = self.text(['br-guest'])
        mt = self.call('ov_kernel.nft_meta_text', t)
        self.assertEqual((mt['carry'], mt['carry_dns']), (['br-guest'], ['br-guest']))
        ml = self.call('ov_kernel.nft_meta_list', listing(t))
        for k in ('owned', 'local', 'dns', 'marked', 'carry', 'carry_dns', 'deny'):
            self.assertEqual(ml[k], mt[k], k)
        # a listing that lost the guest's accept or its DNS redirect is a drift (the next plan writes the table again)
        cut = listing(t).replace('\t\tiifname "br-guest" oifname { "ovw1", "ovw2" } accept comment "hv_ov_carry"\n', '')
        self.assertEqual(self.call('ov_kernel.nft_meta_list', cut)['carry'], [])
        cut = '\n'.join(x for x in listing(t).split('\n') if 'iifname "br-guest" udp dport 53' not in x)
        self.assertEqual(self.call('ov_kernel.nft_meta_list', cut)['carry_dns'], [])
        self.assertEqual(self.call('ov_kernel.nft_meta_text', self.text(None))['carry'], [])

    def test_the_iptables_reader_and_the_observer(self):
        t = self.text(['br-guest'])
        save = ov_plan.ipt_text(t).replace('COMMIT\n*', 'COMMIT\n\n*') + ''.join(
            '-A %s -j %s\n' % x for x in (('PREROUTING', 'HV_OV_DNS'), ('POSTROUTING', 'HV_OV_POST'), ('FORWARD', 'HV_OV_FWD'),
                                          ('PREROUTING', 'HV_OV_RAW'), ('INPUT', 'HV_OV_IN')))
        im = self.call('ov_kernel.ipt_meta', save)
        self.assertTrue(im['hooked'])
        self.assertEqual(im['carry_in'], ['br-guest'])  # critic 107 HIGH-2
        self.assertFalse(self.call('ov_kernel.ipt_meta', save.replace('-A INPUT -j HV_OV_IN\n', ''))['hooked'])
        self.assertEqual((im['carry_dns'], im['carry_raw']), (['br-guest'], ['br-guest']))
        self.assertEqual(im['carry_fwd'], ['br-guest>ovw1', 'br-guest>ovw2'])
        raw = {'wg': '', 'addr': '[]', 'routes': '[]', 'rules': '[]', 'nft': listing(ov_plan.fw_nft_text(t)), 'ipt': save}
        o = self.call('ov_kernel.observe', raw, MODEL, {}, {'nft_texts': [t]})
        self.assertEqual(o['observed']['nft'], t)  # recognised: the kernel holds exactly this state
        self.assertTrue(o['observed']['ipt_hooked'])
        # the iptables part without the guest's forward accept is a drift
        bad = save.replace('-A HV_OV_FWD -i br-guest -o ovw2 -j ACCEPT\n', '')
        o = self.call('ov_kernel.observe', dict(raw, ipt=bad), MODEL, {}, {'nft_texts': [t]})
        self.assertIsNone(o['observed']['nft'])
        self.assertFalse(o['observed']['ipt_hooked'])
        # critic 107 HIGH-2: without the guest's DNS accept at the resolver's port (or with it at another port) - a drift too
        for cut in (save.replace('-A HV_OV_IN -i br-guest -p tcp -m tcp --dport 5358 -j ACCEPT\n', ''),
                    save.replace('--dport 5358 -j ACCEPT', '--dport 5359 -j ACCEPT')):
            o = self.call('ov_kernel.observe', dict(raw, ipt=cut), MODEL, {}, {'nft_texts': [t]})
            self.assertEqual((o['observed']['nft'], o['observed']['ipt_hooked']), (None, False))
        # the earlier text (no guest) is not the kernel's state any more
        o = self.call('ov_kernel.observe', raw, MODEL, {}, {'nft_texts': [self.text(None)]})
        self.assertIsNone(o['observed']['nft'])

    def test_the_module_dns_answers_on_the_carried_network(self):
        c = self.call('ov_dns.conf_text', 5358, '/tmp/x/servers', ['br-guest', 'br-iot'])
        self.assertIn('interface=br-lan\ninterface=br-guest\ninterface=br-iot\nbind-dynamic\n', c)
        self.assertEqual(self.call('ov_dns.conf_text', 5358, '/tmp/x/servers'), ov_dns.conf_text(5358, '/tmp/x/servers', []))


# critic 107 HIGH-2: GL's guest zone as fw3 builds it when the zone has input REJECT and NO redirect of its own - so no
# conntrack DNAT accept («Accept port redirections»); Allow-DNS names port 53 only. The module redirects the guest's :53 to :5358 (a DNAT):
# the INPUT verdict is taken on the port after the DNAT.
FW3_GUEST = """*filter
:INPUT ACCEPT [0:0]
:FORWARD DROP [0:0]
:OUTPUT ACCEPT [0:0]
:input_rule - [0:0]
:reject - [0:0]
:zone_guest_input - [0:0]
:zone_guest_src_REJECT - [0:0]
:zone_lan_input - [0:0]
-A INPUT -i lo -j ACCEPT
-A INPUT -j input_rule
-A INPUT -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT
-A INPUT -i br-lan -j zone_lan_input
-A INPUT -i br-guest -j zone_guest_input
-A zone_guest_input -p udp -m udp --dport 67:68 -j ACCEPT
-A zone_guest_input -p udp -m udp --dport 53 -j ACCEPT
-A zone_guest_input -p tcp -m tcp --dport 53 -j ACCEPT
-A zone_guest_input -j zone_guest_src_REJECT
-A zone_guest_src_REJECT -i br-guest -j reject
-A zone_lan_input -j ACCEPT
-A reject -p tcp -j REJECT --reject-with tcp-reset
-A reject -j REJECT --reject-with icmp-port-unreachable
COMMIT
"""


def ipt_verdict(chains, iif, proto, dport, chain='INPUT', depth=0):
    """A small fw3 filter walker: the verdict of a NEW packet (no conntrack state, no DNAT accept) in `chain` -> 'ACCEPT' | 'REJECT' |
    'DROP' | None (fell through: the caller's next rule / the policy)."""
    assert depth < 10
    for rule in chains.get(chain, []):
        f = rule.split()
        if '-m' in f and 'conntrack' in f:
            continue  # RELATED,ESTABLISHED / DNAT: not a NEW packet of a zone without a redirect
        if '-i' in f and f[f.index('-i') + 1] != iif:
            continue
        if '-p' in f and f[f.index('-p') + 1] != proto:
            continue
        if '--dport' in f:
            lo, _, hi = f[f.index('--dport') + 1].partition(':')
            if not int(lo) <= dport <= int(hi or lo):
                continue
        target = f[f.index('-j') + 1]
        if target in ('ACCEPT', 'REJECT', 'DROP'):
            return target
        v = ipt_verdict(chains, iif, proto, dport, target, depth + 1)
        if v is not None:
            return v
    return None


def ipt_chains(save, restore=None, hooks=False):
    """iptables-save text (+ the module's iptables-restore --noflush text, its filter table + its hook: the jump at INPUT 1) ->
    {chain: [rule]}."""
    chains, table = {}, None
    for text in (save, restore or ''):
        for line in text.split('\n'):
            if line.startswith('*'):
                table = line[1:]
            elif table != 'filter':
                continue
            elif line.startswith(':'):
                chains.setdefault(line[1:].split()[0], [])
            elif line.startswith('-F '):
                chains[line[3:]] = []
            elif line.startswith('-A '):
                c, _, r = line[3:].partition(' ')
                chains.setdefault(c, []).append(r)
    if hooks:
        assert 'f filter INPUT %s' % ov_plan.IPT_IN in ov_plan.IPT_HOOKS[2]  # f(): `-I INPUT 1` = the first rule of INPUT
        chains['INPUT'].insert(0, '-j ' + ov_plan.IPT_IN)
    return chains


class GuestDnsInput(unittest.TestCase):
    def test_the_redirected_guest_dns_passes_a_rejecting_guest_zone(self):
        t = ov_plan.nft_text(['ovw1', 'ovw2'], [], None, 5358, None, None, False, False, ['br-guest'])
        gl = ipt_chains(FW3_GUEST)
        self.assertEqual(ipt_verdict(gl, 'br-guest', 'udp', 5358), 'REJECT')  # without the module's chain: rejected
        ours = ipt_chains(FW3_GUEST, ov_plan.ipt_text(t), hooks=True)
        for proto in ('udp', 'tcp'):
            self.assertEqual(ipt_verdict(ours, 'br-guest', proto, 5358), 'ACCEPT', proto)
        # nothing else of the router opens to the guest: another port, the lane resolver's port, a network that is not carried
        self.assertEqual([ipt_verdict(ours, 'br-guest', 'tcp', 22), ipt_verdict(ours, 'br-guest', 'udp', 5362),
                          ipt_verdict(ours, 'br-iot', 'udp', 5358)], ['REJECT', 'REJECT', None])
        self.assertEqual(ipt_verdict(ours, 'br-lan', 'udp', 5358), 'ACCEPT')  # the LAN's zone accepts as before
        # the module DNS off: no accept at all
        off = ipt_chains(FW3_GUEST, ov_plan.ipt_text(ov_plan.nft_text(['ovw1'], [], None, None, None, None, False, False, ['br-guest'])),
                         hooks=True)
        self.assertEqual(ipt_verdict(off, 'br-guest', 'udp', 5358), 'REJECT')

    def test_the_input_chain_goes_with_the_return(self):
        for argv in (ov_plan.IPT_UNHOOK, ov_plan.IPT_REMOVE):
            self.assertIn('-t filter -D INPUT -j HV_OV_IN', argv[2])
        for argv in (ov_plan.IPT_DELETE, ov_plan.IPT_REMOVE):
            self.assertIn('iptables -w 5 -t filter -F HV_OV_IN 2>/dev/null; iptables -w 5 -t filter -X HV_OV_IN 2>/dev/null', argv[2])
            self.assertIn('! iptables -w 5 -t filter -S HV_OV_IN >/dev/null 2>&1', argv[2])
        if LUA:
            r = subprocess.run([LUA, '-e', 'package.path=%s.."/?.lua;"..package.path;local P=require("ov_plan");local j=require("cjson");'
                                'io.write(j.encode({P.IPT_HOOKS,P.IPT_UNHOOK,P.IPT_DELETE,P.IPT_REMOVE}))' % json.dumps(str(LIBLUA))],
                               capture_output=True, text=True, timeout=60)
            self.assertEqual(json.loads(r.stdout), [ov_plan.IPT_HOOKS, ov_plan.IPT_UNHOOK, ov_plan.IPT_DELETE, ov_plan.IPT_REMOVE], r.stderr)
        k = ov_emu.Kernel()
        d = ov_model.desired(MODEL, None, {'carry': ['br-guest'], 'dns': 5358, 'fw': 'ipt'})
        plan = ov_plan.build(d, None, True)
        for s in plan['steps']:
            core._run_step(k, plan, s)
        self.assertEqual(k.ipt['chains'][ov_plan.IPT_IN], ['-i br-guest -p udp -m udp --dport 5358 -j ACCEPT',
                                                           '-i br-guest -p tcp -m tcp --dport 5358 -j ACCEPT'])
        self.assertIn(('INPUT', ov_plan.IPT_IN), k.ipt['jumps'])


class KillSwitchAndReturn(unittest.TestCase):
    """The emulated kernel: the plan carries the guest safely at every step; the teardown (the return to GL) leaves nothing of it."""

    def test_the_guest_is_carried_and_the_return_leaves_nothing(self):
        d = ov_model.desired(MODEL, None, {'carry': ['br-guest'], 'dns': 5358, 'fw': 'ipt'})
        k = ov_emu.Kernel()
        plan = ov_plan.build(d, None, True)
        for s in plan['steps']:
            core._run_step(k, plan, s)
            self.assertEqual(k.check(), [], s.get('argv'))
        self.assertIn((5290, ('iif', 'br-guest', 'lookup', '5201')), k.rules)
        self.assertIn((5200, ('iif', 'br-guest', 'lookup', 'main', 'suppress_prefixlength', '0')), k.rules)
        self.assertIn('-i br-guest -o ovw1 -j ACCEPT', k.ipt['chains'][ov_plan.IPT_FWD])
        self.assertIn('-i br-guest -p udp -m udp --dport 53 -j REDIRECT --to-ports 5358', k.ipt['chains'][ov_plan.IPT_DNS])
        self.assertEqual(core._kernel_obs(k)['rules'], core._norm_after(ov_plan.after(d))['rules'])
        self.assertEqual(ov_plan.build(d, ov_plan.after(d))['steps'], [], 'idempotent')
        # the kill-switch-only state keeps the guest's rule and its blackhole (no route to the WAN for the guest)
        cl = ov_plan.after(__import__('ov_exec').closed(d))
        self.assertIn('br-guest', cl['nft'])
        # the guest switched to «block» while the mode runs: one diff plan removes its rules, the table loses its accept
        d2 = ov_model.desired(MODEL, None, {'dns': 5358, 'fw': 'ipt'})
        p2 = ov_plan.build(d2, ov_plan.after(d), True)
        for s in p2['steps']:
            core._run_step(k, p2, s)
            self.assertEqual(k.check(), [])
        self.assertFalse([r for r in k.rules if 'br-guest' in r[1]])
        self.assertNotIn('br-guest', k.nft)
        self.assertFalse([x for c in k.ipt['chains'].values() for x in c if 'br-guest' in x])
        # carried again, then the return to GL: the teardown removes every rule, the table and the iptables part
        p3 = ov_plan.build(d, ov_plan.after(d2), True)
        for s in p3['steps']:
            core._run_step(k, p3, s)
        obs = dict(ov_plan.after(d), ipt_present=True)
        empty = {'links': [], 'peers': [], 'routes': [], 'rules': [], 'owned': [], 'lanes': []}
        p4 = ov_plan.build(empty, obs, False)
        for s in p4['steps']:
            core._run_step(k, p4, s)
        self.assertEqual(k.rules, [])
        self.assertIsNone(k.nft)
        self.assertEqual(k.ipt, {'chains': {}, 'jumps': set()})

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_the_lua_plan_is_the_same(self):
        d = ov_model.desired(MODEL, None, {'carry': ['br-guest'], 'dns': 5358, 'fw': 'ipt'})
        t = Twin('setUp')
        t.setUp()
        t.call('ov_plan.build', d, None, True)
        t.call('ov_plan.after', d)
        t.call('ov_exec.closed', d)
        t.call('ov_plan.rearm_steps', d)
        t.tearDown()


# ------------------------------------------------------------------------------------------------------------------- the App (both twins)
def run_py(case):
    out = {'said': [], 'runs': []}
    app = ov_main.App(case['conf'], case['ram'], out=lambda line: out['said'].append(line.split()[0] if line.strip() else ''))
    app.NET_FILES = tuple(case['files'])
    app.ctx.clock = lambda: 5000.0
    app.ctx.sleep = lambda s: None

    def run(argv, *a, **k):
        out['runs'].append(' '.join(argv))
        return 1, '', ''
    app.ctx.run = run
    app.fw_backend = lambda: 'nft'
    app.fw_noct = lambda: False
    app.ovpn_addr = lambda m: {}
    app.lanes_read = lambda m: {}
    res = []
    for c in case['calls']:
        op = c[0]
        if op == 'files':
            for path, text in zip(case['files'], c[1:]):
                if text is None:
                    if os.path.exists(path):
                        os.remove(path)
                else:
                    with open(path, 'w', encoding='utf-8') as f:
                        f.write(text)
            res.append(True)
        elif op == 'plan':
            res.append(app.net_plan())
        elif op == 'note':
            n = len(out['said'])
            app.nets_note()
            res.append(out['said'][n:])
        elif op == 'want':
            d = app.want(case['model'])
            res.append({'carry': d.get('carry') or [], 'direct': d.get('direct') or [],
                        'rules': [[r['prio'], r.get('iif') or '', r.get('suppress', -1)] for r in d['rules'] if r.get('iif')]})
        elif op == 'setting':
            res.append(app.cmd_setting(c[1], c[2]))
        elif op == 'rpc':
            r = app.rpc('ownvpn', json.dumps(c[1]))
            res.append([r.get('done'), r.get('code')])
        elif op == 'reload':
            res.append(app.settings_reload())
        elif op == 'settings':
            res.append(ov_main.ov_exec.read_json(app.p('settings.json')))
        elif op == 'killswitch':
            n = len(out['runs'])
            app.killswitch_routes(case['model'])
            res.append([x for x in out['runs'][n:] if x.startswith('ip rule add')])
        elif op == 'commit':
            app._commit_state(c[1])
            res.append(True)
        elif op == 'remove':
            n = len(out['runs'])
            app._remove_ours(case['model'])
            res.append([x for x in out['runs'][n:] if x.startswith('ip rule del')])
    return res, out['said']


def run_lua(case):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_guest107.lua'), str(LIBLUA)], input=json.dumps(case), capture_output=True, text=True,
                       encoding='utf-8', env=dict(os.environ, OV_MAIN_LIB='1'), timeout=120)
    if r.returncode or not r.stdout.strip():
        raise AssertionError('lua driver: rc=%d %s' % (r.returncode, r.stderr[-2000:]))
    o = json.loads(r.stdout.strip().splitlines()[-1])
    return core.norm(o['res']), o['said'] if o['said'] != {} else []


class App(unittest.TestCase):
    def both(self, calls, settings=None):
        out = []
        for twin, fn in (('py', run_py), ('lua', run_lua)):
            if twin == 'lua' and not LUA:
                continue
            d = tempfile.mkdtemp()
            self.addCleanup(shutil.rmtree, d, True)
            conf, ram = os.path.join(d, 'conf'), os.path.join(d, 'ram')
            os.makedirs(conf)
            os.makedirs(ram)
            with open(os.path.join(conf, 'settings.json'), 'w') as f:
                json.dump(dict({'full_control': True, 'full_control_consent': ov_main.ov_mode.WARNING_VERSION}, **(settings or {})), f)
            with open(os.path.join(conf, 'mode.json'), 'w') as f:
                json.dump({'mode': 'on'}, f)
            case = {'conf': conf, 'ram': ram, 'files': [os.path.join(d, 'network'), os.path.join(d, 'firewall')], 'model': MODEL,
                    'calls': calls}
            res, said = fn(case)
            out.append((twin, core.norm(res), said))
        if len(out) == 2:
            self.assertEqual(out[0][1], out[1][1], 'Lua twin differs')
            self.assertEqual(out[0][2], out[1][2], 'Lua twin says other codes')
        return out[0][1], out[0][2]

    def test_a_guest_network_switched_on_later_is_carried_at_the_next_read(self):
        calls = [['files', NET_LAN_ONLY, FW_LAN_ONLY], ['want'], ['note'],
                 ['files', NET, FW], ['want'], ['note'], ['note'], ['killswitch'],
                 ['files', None, FW], ['want'], ['note']]  # a file read before is unreadable now: the last list stays
        r, said = self.both(calls)
        self.assertEqual(r[1], {'carry': [], 'direct': [], 'rules': [[5200, 'br-lan', 0], [5290, 'br-lan', -1]]})
        self.assertEqual(r[2], [], 'silent while the router has only br-lan')
        self.assertEqual(r[4]['carry'], ['br-guest', 'br-iot'])
        self.assertIn([5290, 'br-guest', -1], r[4]['rules'])
        self.assertIn([5200, 'br-guest', 0], r[4]['rules'])
        self.assertEqual(r[5], [C('OWN-NETS')])
        self.assertEqual(r[6], [], 'once per change')
        self.assertEqual(r[7], ['ip rule add priority 5290 iif br-lan lookup 5201', 'ip rule add priority 5290 iif br-guest lookup 5201',
                                'ip rule add priority 5290 iif br-iot lookup 5201'])
        self.assertEqual(r[9]['carry'], ['br-guest', 'br-iot'])
        self.assertIn(C('OWN-NETS-UNREAD'), said)

    def test_the_owner_chooses_the_path_of_each_network(self):
        calls = [['files', NET, FW],
                 ['setting', 'net:br-guest', '2'], ['reload'], ['want'],                      # block
                 ['rpc', {'action': 'net:br-guest', 'version': 1}],                           # direct without the page's risk ack: refused
                 ['rpc', {'action': 'net:br-guest', 'version': 1, 'ack': 'risk'}], ['reload'], ['want'],
                 ['setting', 'net:br-lan', '1'], ['setting', 'net:br-nope', '0'], ['setting', 'net:br-iot', '3'],  # refused
                 ['setting', 'net:br-guest', '0'], ['reload'], ['want'], ['settings']]
        r, said = self.both(calls, {'direct_ifaces': ['br-guest']})
        self.assertEqual(r[1], C('OWN-SETTING-SAVED'))
        self.assertEqual(sorted(r[2]), ['direct_ifaces', 'net_mode'])
        self.assertEqual((r[3]['carry'], r[3]['direct']), (['br-iot'], []))
        self.assertFalse([x for x in r[3]['rules'] if x[1] == 'br-guest'])
        self.assertEqual(r[4], [False, C('OWN-NET-DIRECT-ACK')])
        self.assertEqual(r[5], [True, C('OWN-SETTING-SAVED')])
        self.assertEqual((r[7]['carry'], r[7]['direct']), (['br-iot'], ['br-guest']))
        self.assertEqual(r[8:11], [C('OWN-SETTING-REFUSED')] * 3)
        self.assertEqual((r[13]['carry'], r[13]['direct']), (['br-guest', 'br-iot'], []))
        self.assertEqual(r[14]['net_mode'], {'br-guest': 'vpn'})
        self.assertEqual(r[14]['direct_ifaces'], [], 'the device left the older list')

    def test_the_blind_return_names_the_rules_of_the_carried_networks(self):
        d = ov_model.desired(MODEL, None, {'carry': ['br-guest']})
        calls = [['files', NET_LAN_ONLY, FW_LAN_ONLY], ['commit', d], ['remove']]
        r, _ = self.both(calls)
        for line in ('ip rule del priority 5290 iif br-guest lookup 5201',
                     'ip rule del priority 5200 iif br-guest lookup main suppress_prefixlength 0',
                     'ip rule del priority 5290 iif br-lan lookup 5201'):
            self.assertIn(line, r[2])
        self.assertEqual(len(r[2]), len(set(r[2])), 'each rule once')


class Texts(unittest.TestCase):
    def test_the_codes(self):
        self.assertEqual((C('OWN-NETS'), C('OWN-NET-DIRECT-ACK'), C('OWN-NETS-UNREAD')), ('VPN-OWN-410', 'VPN-OWN-411', 'VPN-OWN-412'))
        for k in ('VPN-OWN-215', 'VPN-OWN-328'):
            self.assertNotIn('гостевая сеть и клиенты VPN-сервера защищены блокировкой', ov_codes.CODES[k]['ru'])

    def test_the_page_rows_are_live(self):
        t = (HERE.parent.parent / 'ui' / 'settings_table.js').read_text(encoding='utf-8')
        for row in ('net_guest', 'net_vpns'):
            line = [x for x in t.split('\n') if x.startswith(" {id:'%s'" % row)][0]
            self.assertIn("save:{kind:'ownvpn',action:'net:'}", line)
            self.assertNotIn("kind:'pending'", line)


if __name__ == '__main__':
    unittest.main()
