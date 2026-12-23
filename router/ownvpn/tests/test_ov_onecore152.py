# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a13-152 «единое ядро» (owner 23.12.2026: «веб-интерфейс наш соответствовал реальности, чтобы в нём данные брались из единого ядра»): what the
state says, what «Серверы и линии» shows and what the self-check finds, both twins.
  G-1  a server that STANDS on a tunnel has that tunnel's verdict (it was «paused» while it carried a line)
  G-2  one count of a tunnel's servers, a server on several tunnels included, switched off ones apart
  G-3  the reserve provider carries: the main one is «unavailable» only when none of its tunnels answers
  G-4  «the longest break» is never longer than «without internet in all»; a time nobody watched is no break
  G-5  overlay(): the page of the servers says the state's verdict; dead = never green; a state that is not fresh = nothing works
  G-6  audit(): two contradicting fields are named; a sound state has none
  G-7  serve(): an old state has no «alive» anywhere
  G-8  the sources of the page / Telegram: the verdict is read from the state only (a new second way of counting fails here)"""
import copy
import re
import unittest

from test_ov_core137 import LUA, S, norm, rich, run_lua  # noqa: E402
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class Core(unittest.TestCase):
    maxDiff = None

    def build(self, inp):
        want = S.build(copy.deepcopy(inp))
        if LUA:
            self.assertEqual(norm(run_lua({'op': 'build', 'inp': inp})), norm(want))
        return want

    def overlay(self, view, state):
        want = S.overlay(copy.deepcopy(view), state)
        if LUA:
            self.assertEqual(norm(run_lua({'op': 'overlay', 'view': view, 'state': state})), norm(want))
        return want

    def test_g1_g2_the_carrying_server_and_the_count(self):
        inp = rich()
        st = inp['st']
        st['tunnels'][1].update(fails=0, ok_since=950.0)
        st['ctl']['fails']['t2'] = 0
        st['ctl']['good']['t2'] = 's3'
        st['blocked'] = {'s3': 5000.0, 's5': 5000.0}
        st['servers'][1]['tunnels'] = ['t1', 't2']
        s = self.build(inp)
        rows = {r['id']: r for r in s['servers']}
        self.assertEqual((rows['s3']['state'], rows['s5']['state']), ('alive', 'paused'))
        ln = next(x for x in s['lanes'] if x['id'] == 'c3')
        self.assertEqual(ln['state'], 'alive')
        self.assertEqual(ln['servers'], {'n': 3, 'alive': 2, 'unchecked': 0, 'dead': 0, 'off': 1})  # s3, s5, s2 on; s4 off
        self.assertEqual(s['meta']['check'], {'ok': True, 'bad': []})

    def test_g3_the_main_provider_answers_by_its_wireguard(self):
        inp = rich()
        st = inp['st']
        inp['chans'][0].update(active='t9', members=['t1', 'v1', 't9'])
        inp['prov'] = {'t1': 'nordvpn', 'v1': 'nordvpn', 't9': 'proton'}
        st['providers'] = {'state': 'carrying', 'list': []}
        st['tunnels'].append({'tunnel': 't9', 'dev': 'ovw9', 'server': 'p1', 'fails': 0, 'ok_since': 900.0})
        st['ctl']['good']['t9'] = 'p1'
        st['ovpn']['v1']['verdict'] = 'dead'
        s = self.build(inp)
        self.assertEqual((s['pair']['reserve']['tunnel'], s['pair']['reserve']['state']), ('t1', 'alive'))
        self.assertNotIn('недоступен', s['headline']['text'])
        st['tunnels'][0]['fails'] = 5
        s = self.build(inp)
        self.assertEqual(s['pair']['reserve']['state'], 'dead')
        self.assertIn('основной недоступен', s['headline']['text'])

    def test_g4_one_account_of_the_breaks(self):
        for longest_ds, down, want in ((366000, 1200, (300, 1200)), (3100, 1200, (310, 1200)), (45, 0, (5, 5))):
            inp = rich()
            n = int(inp['wall']) // 300
            inp['st']['timeline'] = {'bucket': 300, 'now': n, 'b': [[n - 4, down // 4, 1, 300 if down else 0, {'nordvpn|wg|0|0': 200}]] + [
                [n - i, down // 4, 1, 0, {'nordvpn|wg|0|0': 200}] for i in (3, 2, 1)]}
            inp['st']['netloss'] = {'day': 3, 'short': 1, 'longest_ds': longest_ds, 'min_s': 10, 'lanes': 0, 'week': 3}
            d = self.build(inp)['stats24']
            self.assertEqual((d['gaps']['longest_s'], d['down_s']), want)
            self.assertEqual(d['observed_s'], d['vpn_s'] + d['down_s'])
            self.assertEqual(d['unobserved_s'], 86400 - d['observed_s'])

    def test_g5_the_servers_page(self):
        view = {'servers': [{'id': 's1', 'state': 'carrier', 'carries': ['c1']}, {'id': 's3', 'state': 'carrier', 'carries': ['c3']},
                            {'id': 's2', 'state': 'unknown'}, {'id': 's4', 'state': 'off'}, {'id': 'zz', 'state': 'alive'},
                            {'id': 's5', 'state': 'carrier', 'carries': ['c3']}],
                'lines': [{'line': 'c1', 'role': 'pair'}, {'line': 'c3', 'role': 'lane'}, {'line': 'new', 'role': 'lane'}]}
        inp = rich()
        inp['st']['tunnels'][1]['fails'] = 7
        s = self.build(inp)
        v = self.overlay(view, S.serve(s, inp['now'] + 3, s['meta']['boot'], True, 'on'))
        self.assertEqual([r['state'] for r in v['servers']], ['carrier', 'dead', 'alive', 'off', 'alive', 'checking'])
        self.assertEqual([x['core']['state'] for x in v['lines']], ['alive', 'dead', 'unchecked'])
        self.assertEqual(v['lines'][1]['core']['servers'], next(x for x in s['lanes'] if x['id'] == 'c3')['servers'])
        for served in (S.serve(s, inp['now'] + 90, s['meta']['boot'], True, 'on'), S.serve(s, inp['now'] + 1, s['meta']['boot'], False, 'on'),
                       S.serve(None, 5.0, 'b', False, 'on')):
            v = self.overlay(view, served)
            self.assertEqual({r['state'] for r in v['servers']}, {'unknown', 'off'})
            self.assertEqual({x['core']['state'] for x in v['lines']}, {'unchecked'})
            self.assertFalse(v['core']['fresh'])

    def test_g5b_one_address_in_two_profiles_and_a_member_without_a_role(self):
        """Codex r1 3, 4: both read «being checked» for as long as they stood there"""
        inp = rich()
        st = inp['st']
        inp['ovh'][0].update(entry='v0', entries=['v0', 'v1'])
        st['tunnels'].append({'tunnel': 't8', 'dev': 'ovw8', 'server': 's5', 'fails': 0, 'ok_since': 900.0})  # up, neither the carrier nor «the other one»
        st['ctl']['good']['t8'] = 's5'
        s = self.build(inp)
        rows = {r['id']: r for r in s['servers']}
        self.assertEqual((rows['h1']['tunnel'], rows['h1']['state'], rows['h1']['role']), ('v1', 'alive', 'reserve'))
        self.assertEqual((rows['s5']['role'], rows['s5']['stands']), ('spare', True))
        v = self.overlay({'servers': [{'id': 'h1', 'state': 'reserve', 'reserves': ['c1']}, {'id': 's5', 'state': 'reserve', 'reserves': ['c1']}], 'lines': []},
                         S.serve(s, inp['now'], s['meta']['boot'], True, 'on'))
        self.assertEqual([r['state'] for r in v['servers']], ['reserve', 'reserve'])

    def test_g5c_two_ports_a_riding_line_and_the_mode_off(self):
        """Codex r2 10-12"""
        inp = rich()
        inp['ovh'].append(dict(inp['ovh'][0], id='h9', port=443, proto='tcp'))
        s = self.build(inp)
        rows = {r['id']: r for r in s['servers']}
        self.assertEqual((rows['h1']['stands'], rows['h9']['stands']), (True, False))
        self.assertEqual(s['pair']['reserve']['server'], 'h1')
        inp = rich()
        ln = next(x for x in inp['st']['lanes'] if x['channel'] == 'c3')
        inp['st']['tunnels'][1]['fails'] = 9
        ln['follow'] = {'via': 't1', 'dev': 'ovw1'}
        s = self.build(inp)
        self.assertEqual(next(x for x in s['lanes'] if x['id'] == 'c3')['state'], 'alive')
        self.assertEqual(s['meta']['check'], {'ok': True, 'bad': []})
        inp = rich()
        inp['st']['mode'] = 'off'
        self.assertEqual([r['id'] for r in self.build(inp)['servers'] if r['proto'] == 'ovpn' and r['stands']], [])

    def test_g6_the_self_check(self):
        s = self.build(rich())
        self.assertEqual(S.audit(s), [])
        bad = copy.deepcopy(s)
        bad['pair']['carrier']['state'] = 'dead'
        self.assertEqual(S.audit(bad), ['headline', 'internet'])
        bad = copy.deepcopy(s)
        next(r for r in bad['servers'] if r['id'] == 's1')['state'] = 'paused'
        self.assertEqual(S.audit(bad), ['server:carrier'])
        bad = copy.deepcopy(s)
        bad['pair']['carrier']['servers']['n'] = 0
        self.assertEqual(S.audit(bad), ['count:carrier'])

    def test_g7_an_old_state_is_green_nowhere(self):
        s = self.build(rich())
        for now_up, alive in ((s['meta']['up'] + 99, True), (s['meta']['up'], False)):
            case = {'op': 'serve', 'state': s, 'now_up': now_up, 'boot': s['meta']['boot'], 'alive': alive, 'mode': 'on'}
            x = S.serve(s, now_up, s['meta']['boot'], alive, 'on')
            if LUA:
                self.assertEqual(norm(run_lua(case)), norm(x))
            self.assertNotIn('alive', [r['state'] for r in x['servers'] + x['lanes'] + [x['pair']['carrier'], x['pair']['reserve']]])
            self.assertEqual(x['pair']['carrier']['was'], 'alive')
        self.assertEqual(s['pair']['carrier']['state'], 'alive')  # the written state itself is untouched

    def test_g8_no_second_way(self):
        """what the page and Telegram may not decide by themselves: a failure counter, an own limit of loss / time, a count of servers by tunnel"""
        ui = ROOT / 'ui'
        allowed = {'info.js', 'restore_hook.js'}  # the reader of the state and its fallback for a module older than the state (-136)
        for p in sorted(ui.glob('*.js')):
            text = p.read_text(encoding='utf-8')
            if p.name not in allowed and p.name != 'ovservers.js':
                self.assertIsNone(re.search(r'\.ok_since\b|num\(\w+\.fails\)|loss\s*>=\s*\d+\s*\?', text), p.name)
            self.assertIsNone(re.search(r'codeLine\(st\.code\)|codeFull\(st\.code\)', text), p.name)  # a constant, never the last event
        own = (ROOT / 'ui/ovservers.js').read_text(encoding='utf-8')
        self.assertIn("var c=l.real.core;", own)
        info = (ROOT / 'ui/info.js').read_text(encoding='utf-8')
        self.assertNotIn('s.tunnel===v.tunnel', info)
        for p in ('tg_own.py', 'lua/tg_own.lua'):
            text = (ROOT / 'files/usr/lib/homensai-vpn' / p).read_text(encoding='utf-8')
            self.assertIn('day_core(s', text)
            self.assertIsNone(re.search(r'rtt\s*>=\s*300|loss\s*>=\s*20', text), p)


if __name__ == '__main__':
    unittest.main()
