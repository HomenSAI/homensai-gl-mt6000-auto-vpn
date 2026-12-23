# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-85 R1 (private/fix-a1270/BOOT-DNS-84.ru.md): the DNS deny that does not depend on the NAT order.
hv_ov_dns53 / hv_ov_dns_adg match the destination port AFTER NAT: GL's dns_dispatcher (AdGuard 3053, GL's secure DNS dnsproxy :5453, Tor,
a VPN DNS policy) can send the LAN's :53 to ANOTHER port of the router while our redirect is missing or below GL's - that resolver asks
through the WAN. The new rules drop by the ORIGINAL destination port (conntrack: 53 / 853) unless the packet is delivered to the module
resolver, in the original direction only (the router's own lookups are connections it opened: their answers pass). One rule per protocol.
  RuleText      the rules in every DNS state (module DNS / the hold's deny / GL's DNS = IPv6 only), the «direct» networks, both twins
  Mt3000Form    the form the MT3000's nft 0.9.6 accepts: ONE protocol per rule, `<p> dport` (a set / `th` were refused on the stand)
  Backends      the iptables backend's nft side keeps them; the backend probe (detect_fw) carries them: an nft without ct = no mode (closed)
  Reader        the kernel listing (nft 0.9.8 print form, and the form as written) is recognised only with both rules, both twins
  InitGuard     the init's independent boot block: a third transaction with the same deny (any NAT, no module resolver), refused alone
  Fallback      a12-86 (Nano n85dnsct X1): an nft without the ct match - the mode still gets its backend, the rules are left out, the
                post-NAT denies stay, VPN-OWN-300 once per boot, status dns_ct=false (both twins: ov_driver_dnsct86.lua)
The behaviour in a real kernel: tests/kernel/kernel_suite.py scenario a85-dns-foreign-redirect (profile gl21)."""
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(HERE))
import gen_ov_cases as G  # noqa: E402
import ov_codes  # noqa: E402
import ov_exec  # noqa: E402
import ov_kernel  # noqa: E402
import ov_main  # noqa: E402
import ov_plan  # noqa: E402
from test_ov_srv import Twin  # noqa: E402
import test_ov_c72 as C72  # noqa: E402 (module imports: their TestCase classes are not collected twice)
import test_ov_core83 as C83  # noqa: E402

C = ov_codes.code

SH = shutil.which('sh')
T = 'inet homensai_ov'
PROTOS = ('udp', 'tcp')


def orig(p):
    """One rule per protocol: the nft 0.9.6 of the MT3000 refuses `ct original proto-dst` without ONE `meta l4proto` (stand, nft -c, 26.11)."""
    return 'meta l4proto %s ct direction original ct original proto-dst { 53, 853 } ' % p


def on(p, port=5358, src='"lo"'):
    return 'add rule inet homensai_ov input iifname != %s %s%s dport != %d counter drop comment "hv_ov_dns53o"' % (src, orig(p), p, port)


def hold(p):
    return 'add rule inet homensai_ov input iifname != "lo" ' + orig(p) + 'counter drop comment "hv_ov_dns53o"'


def gldns(p):
    return 'add rule inet homensai_ov input iifname != "lo" meta nfproto ipv6 ' + orig(p) + 'counter drop comment "hv_ov_dns6o"'


def inputs(text):
    return [x for x in text.split('\n') if x.startswith('add rule inet homensai_ov input ')]


def texts():
    """Every nft text with the rules the module can load: the states, the iptables backend's nft side, the ct probe (a12-86)."""
    out = [ov_plan.nft_text(['ovw1'], [], None, dns, None, direct, deny)
           for dns in (5358, None) for deny in (False, True) for direct in (None, ['br-guest'])]
    return out + [ov_plan.fw_nft_text(t) for t in out] + [ov_exec.ct_probe_text()]


class RuleText(Twin):
    def test_module_dns_on(self):
        lines = inputs(self.call('ov_plan.nft_text', ['ovw1'], [], None, 5358, None, None, False))
        self.assertEqual(lines[-2:], [on(p) for p in PROTOS])  # after the post-NAT denies: their counters keep their meaning
        self.assertEqual(sum(1 for x in lines if 'ct original' in x), 2)

    def test_the_hold_deny_without_the_module_dns_drops_every_delivery(self):
        lines = inputs(self.call('ov_plan.nft_text', ['ovw1'], [], None, None, None, None, True))
        self.assertEqual(lines[-2:], [hold(p) for p in PROTOS])  # no module resolver: no exception by port
        self.assertFalse(any(' dport != ' in x for x in lines))

    def test_gl_dns_keeps_ipv4_and_denies_ipv6(self):
        lines = inputs(self.call('ov_plan.nft_text', ['ovw1'], [], None, None, None, None, False))
        self.assertEqual(lines[-2:], [gldns(p) for p in PROTOS])
        self.assertFalse(any('hv_ov_dns53' in x for x in lines))

    def test_direct_networks_are_exempt(self):
        lines = inputs(self.call('ov_plan.nft_text', ['ovw1'], [], None, 5358, None, ['br-guest'], False))
        self.assertEqual(lines[-2:], [on(p, src='{ "lo", "br-guest" }') for p in PROTOS])

    def test_the_rule_helper(self):
        for p in PROTOS:
            self.assertEqual(self.call('ov_plan.deny_orig_rule', T, [], 5358, True, p), on(p))
            self.assertEqual(self.call('ov_plan.deny_orig_rule', T, [], None, True, p), hold(p))
            self.assertEqual(self.call('ov_plan.deny_orig_rule', T, [], None, False, p), gldns(p))
            self.assertEqual(self.call('ov_plan.deny_orig_rule', T, ['br-guest', 'wgserver'], 5400, True, p),
                             on(p, 5400, '{ "lo", "br-guest", "wgserver" }'))

    def test_only_the_original_direction(self):
        # the router's own lookups (GL's dnsmasq, the module resolver, the lane resolver upstream) have original destination port 53 too:
        # their answers come in the REPLY direction and must never match
        for p in PROTOS:
            for line in (on(p), hold(p), gldns(p)):
                self.assertIn(' ct direction original ct original proto-dst ', line)
                self.assertIn('iifname != ', line)


class Mt3000Form(unittest.TestCase):
    """The stand (MT3000, GL 4.11, nft 0.9.6, `nft -c`, 26.11) refused the first form `meta l4proto { tcp, udp } ... th dport`
    («Can't parse symbolic invalid expressions» at the proto-dst value): with a protocol SET or without `meta l4proto`. detect_fw would
    have refused the mode (VPN-OWN-154). Every text the module loads uses the accepted form: ONE protocol, `<p> dport`."""
    FORM = re.compile(r' meta l4proto (udp|tcp) ct direction original ct original proto-dst \{ 53, 853 \} (?:(udp|tcp) dport != [0-9]+ )?'
                      r'counter drop comment "hv_ov_dns(?:53|6)o"$')

    def test_no_text_carries_a_refused_form(self):
        for t in texts():
            for line in t.split('\n'):
                if 'ct original' not in line:
                    continue
                self.assertNotIn('l4proto {', line)
                self.assertNotIn(' th ', line)
                m = self.FORM.search(line)
                self.assertIsNotNone(m, line)
                self.assertIn(m.group(2), (None, m.group(1)), line)  # the port after NAT of the SAME protocol

    def test_both_protocols_everywhere(self):
        for t in texts():
            rules = [x for x in t.split('\n') if 'ct original' in x]
            self.assertEqual(sorted(set(re.search(r'l4proto (udp|tcp)', x).group(1) for x in rules)), ['tcp', 'udp'])


class Backends(unittest.TestCase):
    def test_the_iptables_backend_keeps_the_rules(self):
        t = ov_plan.fw_nft_text(ov_plan.nft_text(['ovw1'], [], None, 5358, None)).split('\n')
        for p in PROTOS:
            self.assertIn(on(p), t)

    def test_the_backend_probe_does_not_depend_on_ct(self):
        # a12-86 (Nano n85dnsct X1): the backend probe carries NO ct rule (an nft without the ct match still gets a backend); the ct
        # match is probed apart (detect_ct) with every form the plans can load
        p = ov_exec._probe_text()
        for t in (p, ov_plan.fw_nft_text(p)):
            self.assertNotIn('ct original', t)
        c = ov_exec.ct_probe_text().split('\n')
        for pr in PROTOS:
            for line in (on(pr, 5399, '{ "lo", "br-guest" }'), hold(pr), gldns(pr)):
                self.assertIn(line.replace('inet homensai_ov ', 'inet homensai_ov_ctprobe '), c)

    def test_every_applied_state_has_both(self):
        for dns, deny, want in ((5358, False, 'ct/hv_ov_dns53o'), (None, True, 'ct/hv_ov_dns53o'), (None, False, 'ct/hv_ov_dns6o')):
            meta = ov_kernel.nft_meta_text(ov_plan.nft_text(['ovw1'], [], None, dns, None, None, deny))
            self.assertEqual(meta['deny'].count(want), 2)


_HEAD = ('table inet homensai_ov {\n\tchain forward {\n\t\ttype filter hook forward priority -5; policy accept;\n'
         '\t\tmeta nfproto ipv6 counter packets 0 bytes 0 drop comment "hv_ov_leak6"\n'
         '\t\tiifname "br-lan" oifname { "ovw1" } accept\n'
         '\t\tiifname "br-lan" counter packets 0 bytes 0 drop comment "hv_ov_leak"\n'
         '\t\toifname != { "br-lan", "ovw1" } counter packets 0 bytes 0 drop comment "hv_ov_out"\n\t}\n\n'
         '\tchain input {\n\t\ttype filter hook input priority filter; policy accept;\n'
         '\t\tiifname != "lo" udp dport 53 counter packets 0 bytes 0 drop comment "hv_ov_dns53"\n'
         '\t\tiifname != "lo" tcp dport 53 counter packets 0 bytes 0 drop comment "hv_ov_dns53"\n'
         '\t\tiifname != "lo" udp dport 3053 counter packets 0 bytes 0 drop comment "hv_ov_dns_adg"\n'
         '\t\tiifname != "lo" tcp dport 3053 counter packets 0 bytes 0 drop comment "hv_ov_dns_adg"\n')
# the nft 0.9.8 print form (Debian 11 = the kernel lab image; `nft -f` + `nft list` there, 26.11): the `meta l4proto <p>` that `<p> dport`
# implies is not printed
LISTING = _HEAD + ''.join('\t\tiifname != "lo" ct direction original ct original proto-dst { 53, 853 } %s dport != 5358 '
                          'counter packets 7 bytes 420 drop comment "hv_ov_dns53o"\n' % p for p in PROTOS) + '\t}\n}\n'
# an nft that prints the rule as written (the 0.9.6 print form of the MT3000 is not known yet: the stand only ran `nft -c`)
LISTING_ASIS = _HEAD + ''.join('\t\tiifname != "lo" meta l4proto %s ct direction original ct original proto-dst { 53, 853 } %s dport != 5358 '
                               'counter packets 0 bytes 0 drop comment "hv_ov_dns53o"\n' % (p, p) for p in PROTOS) + '\t}\n}\n'
DENY = ['ct/hv_ov_dns53o', 'ct/hv_ov_dns53o', 'fwd/hv_ov_leak6', 'fwd/hv_ov_out', 'tcp/hv_ov_dns53', 'udp/hv_ov_dns53']


class Reader(Twin):
    def test_the_listing_shows_both_rules(self):
        self.assertEqual(self.call('ov_kernel.nft_meta_list', LISTING)['deny'], DENY)
        self.assertEqual(self.call('ov_kernel.nft_meta_list', LISTING_ASIS)['deny'], DENY)

    def test_the_text_and_the_listing_agree(self):
        text = ov_plan.nft_text(['ovw1'], [], None, 5358, None)
        self.assertEqual(self.call('ov_kernel.nft_meta_text', text)['deny'], DENY)

    def test_a_listing_without_a_rule_is_a_drift(self):
        for drop in ('tcp dport != 5358', 'udp dport != 5358', 'hv_ov_dns53o'):
            cut = '\n'.join(x for x in LISTING.split('\n') if drop not in x)
            self.assertNotEqual(self.call('ov_kernel.nft_meta_list', cut)['deny'], DENY, drop)

    def test_the_ipv6_form(self):
        six = LISTING_ASIS.replace('iifname != "lo" meta l4proto', 'iifname != "lo" meta nfproto ipv6 meta l4proto').replace(
            ' udp dport != 5358', '').replace(' tcp dport != 5358', '').replace('hv_ov_dns53o', 'hv_ov_dns6o')
        self.assertEqual(self.call('ov_kernel.nft_meta_list', six)['deny'].count('ct/hv_ov_dns6o'), 2)

    def test_a_foreign_comment_is_not_ours(self):
        other = LISTING.replace('"hv_ov_dns53o"', '"hv_ov_dns53x"')
        self.assertNotIn('ct/hv_ov_dns53o', self.call('ov_kernel.nft_meta_list', other)['deny'])


REFUSE_CT = ('#!/bin/sh\necho "nft $*" >>"$LOG"\nif [ "$1" = "-f" ]; then x=$(cat "$2"); case "$x" in *"ct original"*) exit 1 ;; esac; '
             'printf "%s\\n" "$x" >>"$NFT_IN"; fi\nexit 0\n')


def guard_ct(p):
    return 'add rule inet homensai_ov_guard input iifname != "lo" ' + orig(p) + 'counter drop comment "hv_ov_guard_dnso"'


@unittest.skipUnless(SH, 'sh not installed')
class InitGuard(unittest.TestCase):
    run_init = C83.InitGuardDns.run_init  # the fake nft / sysctl harness of the -83 guard tests

    def test_the_guard_drops_by_the_original_port_too(self):
        o = self.run_init('ov_guard early-restoring')
        lines = o['nft.in'].split('\n')
        for p in PROTOS:  # no module resolver in the guard: every delivery of an original :53 / :853 is dropped
            self.assertIn(guard_ct(p), lines)
        self.assertNotIn('l4proto {', o['nft.in'])  # the form the MT3000 refuses
        self.assertIn('iifname != "lo" udp dport { 53, 853, 3053 } counter drop', o['nft.in'])  # the post-NAT denies stay
        self.assertEqual(o['log'].count('nft -f '), 3)
        self.assertIn('logger VPN-OWN-136 early=guard why=early-restoring nft=forward:0,input:0,ct:0', o['log'])

    def test_an_nft_that_refuses_the_ct_match_keeps_the_rest(self):
        o = self.run_init('ov_guard early-on', REFUSE_CT)
        t = o['nft.in']
        self.assertIn('type filter hook forward priority -400; policy drop;', t)
        self.assertIn('iifname != "lo" tcp dport { 53, 853, 3053 } counter drop', t)
        self.assertNotIn('ct original', t)
        self.assertIn('logger VPN-OWN-136 early=guard why=early-on nft=forward:0,input:0,ct:1', o['log'])
        self.assertIn('sysctl -w net.ipv4.ip_forward=0', o['log'])


# ---------------------------------------------------------------------------------------------------------------------- a12-86
# Nano n85dnsct X1: the original-port deny was part of the main kill-switch transaction AND of the backend probe - an nft without the ct
# match (another firmware: the owner's GL-MT6000) would have refused the whole mode (VPN-OWN-154). Now optional with a fallback.
CT_REFUSED = [{'argv0': 'nft', 'has': ['-c'], 'stdin_has': ['ct original'], 'rc': 1,
               'err': "Error: Can't parse symbolic invalid expressions\nadd rule inet homensai_ov_ctprobe input"}]


def process_py(case):
    """One App process (the RAM dir kept between the calls of a test): fw_backend, fw_noct, the backend record, optionally the status."""
    said, lines, calls = [], [], []
    app = ov_main.App(case['conf'], case['ram'], out=lambda line: (lines.append(line), said.append(line.split()[0] if line else None)))
    app.ctx.run = C72.fake_run(case.get('rules'), calls)
    app.ctx.sleep = lambda s: None
    app.ctx.boot_id = lambda: 'boot-1'
    app.wan_mtu_read = lambda: None
    out = {}
    if case.get('times'):  # Nano n86dnsct X1: the clock of every fw_noct call of this process -> the nft -c count after each
        out['after'] = []
        for t in case['times']:
            app.ctx.clock = lambda t=t: t
            app.fw_noct()
            out['after'].append(sum(1 for a in calls if a[:2] == ['nft', '-c']))
    out.update({'fw': app.fw_backend(), 'noct': app.fw_noct(), 'checks': sum(1 for a in calls if a[:2] == ['nft', '-c']),
                'said': [s for s in said if s and s.startswith('VPN-OWN-')]})
    rec = ov_exec.read_json(app.r(app.FW_FILE))
    out['rec_ct'] = rec.get('ct') if isinstance(rec, dict) else None
    if case.get('status'):
        app.cmd_status()
        out['dns_ct'] = json.loads(lines[-1]).get('dns_ct')
    return out


class Fallback(Twin):
    def dirs(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        conf, ram = os.path.join(d.name, 'conf'), os.path.join(d.name, 'ram')
        os.makedirs(conf)
        os.makedirs(ram)
        return {'conf': conf, 'ram': ram}

    def both(self, case):
        snap = case['ram'] + '.snap'  # both twins start from the same RAM dir (the backend record)
        shutil.rmtree(snap, True)
        shutil.copytree(case['ram'], snap)
        py = json.loads(json.dumps(process_py(case)))
        if C72.LUA:
            after = case['ram'] + '.py'
            shutil.rmtree(after, True)
            shutil.copytree(case['ram'], after)
            shutil.rmtree(case['ram'])
            shutil.copytree(snap, case['ram'])
            lua = C72.lua_run('ov_driver_dnsct86.lua', PKG / 'lua', stdin=json.dumps(dict(case, cmd='process')), env={'OV_MAIN_LIB': '1'})
            for k in py:
                self.assertEqual([] if lua.get(k) == {} else lua.get(k), py[k], k)  # cjson writes an empty list as {}
            shutil.rmtree(case['ram'])
            shutil.copytree(after, case['ram'])  # the next call of the test continues from the Python state
        return py

    def test_the_rules_are_left_out_and_the_post_nat_denies_stay(self):
        for dns, deny in ((5358, False), (None, True), (None, False)):
            full = inputs(self.call('ov_plan.nft_text', ['ovw1'], [], None, dns, None, None, deny, False))
            lean = inputs(self.call('ov_plan.nft_text', ['ovw1'], [], None, dns, None, None, deny, True))
            self.assertEqual(lean, [x for x in full if 'ct original' not in x])
            self.assertFalse(any('ct original' in x for x in lean))
            self.assertEqual(len(full) - len(lean), 2)
        lean = inputs(ov_plan.nft_text(['ovw1'], [], None, 5358, None, None, False, True))
        self.assertIn('add rule inet homensai_ov input iifname != "lo" udp dport 53 counter drop comment "hv_ov_dns53"', lean)
        self.assertIn('add rule inet homensai_ov input iifname != "lo" tcp dport 3053 counter drop comment "hv_ov_dns_adg"', lean)

    def test_the_state_carries_noct_to_every_text(self):
        m = G.model_of(0)
        d = self.call('ov_model.desired', m, None, {'dns': 5358, 'noct': True})
        self.assertIs(d.get('noct'), True)
        self.assertNotIn('noct', self.call('ov_model.desired', m, None, {'dns': 5358, 'noct': False}))
        c = self.call('ov_exec.closed', d)
        self.assertIs(c.get('noct'), True)
        for st in (d, c, dict(d, fw='ipt')):
            t = ov_plan.after(st)['nft']
            self.assertNotIn('ct original', t)
            self.assertNotIn('ct/hv_ov_dns53o', ov_kernel.nft_meta_text(t)['deny'])
        plan = ov_plan.build(d, {'links': [], 'peers': [], 'routes': [], 'blackholes': [], 'rules': [], 'nft': None, 'nft_present': False})
        self.assertFalse(any('ct original' in v for k, v in plan['texts'].items() if k.startswith('nft')))
        full = ov_plan.build(dict(d, noct=False), {'links': [], 'peers': [], 'routes': [], 'blackholes': [], 'rules': [], 'nft': None,
                                                   'nft_present': False})
        self.assertTrue(any('ct original' in v for k, v in full['texts'].items() if k.startswith('nft')))

    def test_detect_ct(self):
        for rules, want in (([], True), (CT_REFUSED, False)):
            ctx = C72.FakeCtx(rules)
            r = ov_exec.detect_ct(ctx)
            self.assertIs(r['ct'], want)
            self.assertEqual(sum(1 for a in ctx.calls if a[:2] == ['nft', '-c']), 1)  # one tiny check
            if not want:
                self.assertTrue(r['why'].startswith("ct: Error: Can't parse"), r['why'])
            if C72.LUA:
                lua = C72.lua_run('ov_driver_dnsct86.lua', PKG / 'lua', stdin=json.dumps({'cmd': 'detect_ct', 'rules': rules}))
                self.assertEqual((lua['ct'], lua['why'], lua['checks']), (r['ct'], r['why'], 1))

    def test_an_nft_without_ct_still_gets_a_backend_and_says_300_once(self):
        d = self.dirs()
        first = self.both(dict(d, rules=CT_REFUSED + C72.NAT_REFUSED))
        self.assertEqual(first['fw'], 'ipt')  # never VPN-OWN-154 for the ct match
        self.assertIs(first['noct'], True)
        self.assertIs(first['rec_ct'], False)
        self.assertIn(C('OWN-DNS-CT-NONE'), first['said'])
        self.assertNotIn(C('OWN-GATE-NO-FW'), first['said'])
        self.assertEqual(first['checks'], 3)  # full text, the text without nat/fib, the ct probe
        again = self.both(dict(d, rules=CT_REFUSED + C72.NAT_REFUSED, status=True))  # another process of the same boot
        self.assertEqual((again['fw'], again['noct'], again['checks'], again['said']), ('ipt', True, 0, []))
        self.assertIs(again['dns_ct'], False)

    def test_an_nft_with_ct_keeps_the_rules(self):
        d = self.dirs()
        p = self.both(dict(d, rules=[], status=True))
        self.assertEqual((p['fw'], p['noct'], p['rec_ct'], p['checks'], p['dns_ct']), ('nft', False, True, 2, True))
        self.assertNotIn(C('OWN-DNS-CT-NONE'), p['said'])

    def test_a_record_of_an_older_package_asks_only_the_ct_probe(self):
        d = self.dirs()
        ov_exec.write_json(os.path.join(d['ram'], ov_main.App.FW_FILE), {'fw': 'ipt', 'boot': 'boot-1', 'why': 'old'}, sync=False)
        p = self.both(dict(d, rules=CT_REFUSED))
        self.assertEqual((p['fw'], p['noct'], p['rec_ct'], p['checks']), ('ipt', True, False, 1))
        self.assertEqual(p['said'], [C('OWN-DNS-CT-NONE')])

    # Nano n86dnsct X1: only a clear refusal is kept for the boot; a probe that could not tell is asked again (like the backend, 30 s)
    def test_detect_ct_tells_a_refusal_from_a_failure(self):
        cases = [(127, '', None), (124, 'Terminated', None), (1, 'Error: Could not process rule: Device or resource busy', None),
                 (1, 'Error: cache initialization failed: Interrupted system call', None), (1, 'netlink: Error: Operation timed out', None),
                 (1, "Error: Can't parse symbolic invalid expressions\nadd rule ...\n      ^^", False),
                 (1, 'Error: Could not process rule: No such file or directory', False),
                 (1, 'Error: syntax error, unexpected original', False)]
        for rc, err, want in cases:
            rules = [{'argv0': 'nft', 'has': ['-c'], 'stdin_has': ['ct original'], 'rc': rc, 'err': err}]
            r = ov_exec.detect_ct(C72.FakeCtx(rules))
            self.assertIs(r['ct'], want, (rc, err))
            if C72.LUA:
                lua = C72.lua_run('ov_driver_dnsct86.lua', PKG / 'lua', stdin=json.dumps({'cmd': 'detect_ct', 'rules': rules}))
                self.assertEqual((lua.get('ct'), lua['why']), (r['ct'], r['why']), (rc, err))

    def test_a_probe_that_cannot_tell_is_not_kept_and_asked_again(self):
        d = self.dirs()
        timeout = [{'argv0': 'nft', 'has': ['-c'], 'stdin_has': ['ct original'], 'rc': 127, 'err': ''}] + C72.NAT_REFUSED
        first = self.both(dict(d, rules=timeout, times=[0, 10, 29, 31, 45, 62]))
        self.assertEqual(first['fw'], 'ipt')
        self.assertEqual(first['after'], [3, 3, 3, 4, 4, 5])  # the backend (2) + the ct probe; again only after 30 s
        self.assertIs(first['noct'], True)  # the rules stay out while not known
        self.assertIsNone(first['rec_ct'])  # never kept
        self.assertNotIn(C('OWN-DNS-CT-NONE'), first['said'])  # not a refusal
        later = self.both(dict(d, rules=C72.NAT_REFUSED, status=True))  # the next process: nft answers now
        self.assertEqual((later['noct'], later['rec_ct'], later['checks'], later['said'], later['dns_ct']), (False, True, 1, [], True))
        last = self.both(dict(d, rules=timeout))  # kept now: a later failure changes nothing
        self.assertEqual((last['noct'], last['checks']), (False, 0))

    def test_the_code(self):
        c = C('OWN-DNS-CT-NONE')
        self.assertEqual((c, ov_codes.CODES[c]['number']), ('VPN-OWN-300', '005-015-300'))
        self.assertIn('fallback', ov_codes.CODES[c]['en'])
        self.assertIn('запасной вариант', ov_codes.CODES[c]['ru'])


if __name__ == '__main__':
    unittest.main()
