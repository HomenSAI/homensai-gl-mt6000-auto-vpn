# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a13-158 neuro, the USB stick (ov_neurostick): one batch at a time, only a confirmed one leaves the daemon, a full / pulled / other stick
or a link never gives a false «ok», the newest brain of the stick is never overwritten and comes back after a router reset; no address in
the files. The real App of both twins on a folder that plays the stick."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
sys.path.insert(0, str(PKG / 'py'))
import ov_main  # noqa: E402
import ov_neurod as D  # noqa: E402
import ov_neurostick as S  # noqa: E402
import ov_usb  # noqa: E402

LUA = shutil.which('lua5.1')
D.START = None  # a net that knows nothing: the counts below are its own checks
DIR = 'stick/HomenSAI/r1/neuro'
WHO = 'PUBKEYsecret=@203.0.113.9'


def play(steps, w):
    env = {'clock': 0, 'free': 5000}

    def new():
        app = ov_main.App(w + '/conf', w + '/ram', out=lambda line: None)
        app.root, app._daemon, app.USB_MOUNTS = w, True, w + '/mounts'
        app.ctx.boot_id, app.ctx.wall, app.ctx.clock = lambda: 'abcdef12-3456', lambda: 1798000000, lambda: env['clock']
        app.usb_free = lambda d: env['free']
        return app
    app, out, mark = new(), [], w + '/neuro-spawned.json'
    for s in steps:
        if s[0] == 'check':
            env['clock'] = s[1]
            D.probe_start(app, {}, s[2], s[1], s[3])
            D.heard(app, 1700000000, s[1] + 1)
            D.probe_end(app, s[1] + 1, False)
            S.step(app, s[1])  # the daemon ticks
        elif s[0] == 'tick':
            if os.path.exists(mark):
                os.remove(mark)
            env['clock'] = s[1]
            S.step(app, s[1])
        elif s[0] == 'put':
            S.put(app)
        elif s[0] == 'free':
            env['free'] = s[1]
        elif s[0] == 'fresh':
            app = new()
        elif s[0] == 'open':  # a check begins and is not over yet
            D.probe_start(app, {}, 's1', s[1], WHO)
        elif s[0] == 'close':
            D.heard(app, 1700000000, s[1])
            D.probe_end(app, s[1], False)
            S.step(app, s[1])
        elif s[0] == 'pad':
            for _ in range(s[1]):
                D.queue(app._neuro, {'k': 'pad', 's': 'x' * 1000})
        m = getattr(app, '_neuro', None)
        p = (m or {}).get('put') or {}
        out.append({'spawned': os.path.exists(mark), 'learned': m['brain']['learned'] if m else 0, 'q': len(m['q']) if m else 0, 'n': p.get('n', 0),
                    'err': p.get('err'), 'wait': p.get('wait', False), 'fly': p.get('fly') is not None})
        if s[0] == 'sh':
            subprocess.run(['sh', '-c', s[1]], cwd=w, check=True)
    return out


def usb(hb, target='usb', take=1):
    return ['sh', "printf '%s' '{}' > ram/usb.json".format(json.dumps({'target': target, 'take': take, 'hb': hb}))]


def check(t, sid='s1', who=WHO):
    return ['check', t, sid, who]


OUT = ['sh', ': > mounts']  # the stick is pulled


class Stick(unittest.TestCase):
    def both(self, *steps):
        """-> (the state after each step, the lines of the stick, {brain file: learned}) - the same in both twins"""
        res = []
        for lua in (False, True) if LUA else (False,):
            with tempfile.TemporaryDirectory() as w:
                for d in ('conf', 'ram', 'stick/HomenSAI/r1'):
                    os.makedirs(os.path.join(w, d))
                Path(w, 'mounts').write_text('tmpfs / tmpfs rw 0 0\n/dev/sda1 %s/stick exfat rw 0 0\n' % w)
                Path(w, 'ram', 'usb-mirror.json').write_text(json.dumps({'base': w + '/stick/HomenSAI/r1'}))
                if lua:
                    x = subprocess.run([LUA, str(HERE / 'ov_driver_neurostick.lua'), str(PKG / 'lua'), str(HERE), w], input=json.dumps(steps),
                                       capture_output=True, text=True, encoding='utf-8', timeout=100, env=dict(os.environ, OV_MAIN_LIB='1'))
                    self.assertEqual(x.returncode, 0, x.stderr[-3000:])
                    st = json.loads(x.stdout)
                else:
                    st = play(steps, w)
                d = Path(w, DIR)
                names = sorted(os.listdir(d)) if d.is_dir() else []
                rows, bad = [], 0
                for n in names:
                    if n.startswith('neuro.jsonl') and not (d / n).is_symlink():
                        for x in (d / n).read_text().split('\n'):
                            try:
                                rows.append(json.loads(x))
                            except ValueError:
                                bad += x != ''
                raw = ''.join((d / n).read_text() for n in names if (d / n).is_file())
                self.assertNotIn('203.0.113.9', raw)
                self.assertNotIn('PUBKEY', raw)
                for r in rows:
                    if r['k'] == 'ids':
                        self.assertEqual((r['v'], r['t'], r['run'] in ('abcdef12-1000', 'abcdef12-1080')), (1, 1798000000, True))
                        r['s'] = {k: len(v) for k, v in (r['s'] or {}).items()}  # each router has its own salt
                brains = {n: json.loads((d / n).read_text())['brain']['learned'] for n in names if n.startswith('brain-')}
                res.append((st, [(r['k'], r.get('id'), r.get('n'), r.get('s')) for r in rows if r['k'] != 'pad'], brains, names, bad,
                            sum(r['k'] == 'pad' for r in rows)))
        for x in res[1:]:
            self.assertEqual(x, res[0])
        return res[0]

    def test_a_batch_there_and_the_answer_back(self):
        st, rows, brains, names, _b, _p = self.both(check(1000), usb(1069), ['tick', 1005], ['tick', 1070], ['put'], ['tick', 1071], usb(1700),
                                                    ['tick', 1700], check(1701, 's2'), usb(2300), ['tick', 2301], ['put'], ['tick', 2302])
        self.assertEqual([st[i]['spawned'] for i in (2, 3, 7, 10)], [False, True, False, True])  # not before a minute; nothing new = no process
        self.assertEqual((st[3]['q'], st[3]['fly'], st[5]['fly'], st[5]['n'], st[7]['err'], st[12]['n']), (0, True, False, 1, None, 2))
        self.assertEqual([(k, n) for k, _i, n, _s in rows], [('ids', 0), ('probe', 0), ('ids', 1), ('probe', 1)])
        self.assertEqual([r[1] for r in rows if r[0] == 'probe'], ['abcdef12-1000-1', 'abcdef12-1000-2'])
        self.assertEqual(rows[2][3], {'s1': 10, 's2': 10})
        self.assertEqual((brains, names), ({'brain-a.json': 1, 'brain-b.json': 2}, ['brain-a.json', 'brain-b.json', 'neuro.jsonl']))

    def test_no_false_ok(self):
        for how, err in (([['free', 100]], 'full'), ([OUT], 'gone'), ([usb(1069, take=2)], 'gone'),
                         ([['sh', 'mkdir -p %s && ln -s /tmp/elsewhere %s/neuro.jsonl' % (DIR, DIR)]], 'gone')):
            st, rows, _b, _n, _x, _p = self.both(check(1000), usb(1069), ['tick', 1070], *how, ['put'], ['tick', 1071])
            self.assertEqual((st[-1]['err'], st[-1]['fly'], st[-1]['n'], rows), (err, True, 0, []), how)
        st = self.both(check(1000), ['tick', 1070], usb(1100), ['tick', 1400], usb(1000), ['tick', 1700], usb(1700, 'internal'), ['tick', 2320])[0]
        self.assertEqual([(st[i]['spawned'], st[i]['err'], st[i]['q']) for i in (1, 3, 5, 7)],
                         [(False, 'none', 1), (False, 'none', 1), (False, 'none', 1), (False, 'none', 1)])  # no writer, not yet due, stale, not chosen

    def test_the_failed_batch_goes_again_and_a_lost_answer_repeats_it(self):
        st, rows, _b, _n, _x, _p = self.both(check(1000), usb(1069), ['tick', 1070], ['free', 100], ['put'], ['tick', 1071], check(1200), ['tick', 1300],
                                             ['free', 5000], usb(1670), ['tick', 1670], ['put'], ['tick', 1671])
        self.assertEqual((st[7]['spawned'], st[10]['spawned'], st[12]['n'], st[12]['q'], st[12]['err']), (False, True, 1, 1, None))
        self.assertEqual([r[0] for r in rows], ['ids', 'probe'])
        st, rows, _b, _n, _x, _p = self.both(check(1000), usb(1069), ['tick', 1070], ['put'], ['sh', 'rm ram/neuro/ack.json'], ['tick', 1100], usb(1670),
                                             ['tick', 1670], ['put'], ['put'], ['tick', 1671])
        self.assertEqual((st[5]['wait'], st[-1]['n']), (True, 1))
        self.assertEqual([r[1] for r in rows if r[0] == 'probe'], ['abcdef12-1000-1'] * 2)             # the reader drops the second by its id

    def test_a_torn_line_and_the_file_limit(self):
        torn = ['sh', "mkdir -p %s && printf '{\"k\":\"pro' > %s/neuro.jsonl" % (DIR, DIR)]
        _s, rows, _b, _n, bad, _p = self.both(check(1000), usb(1069), torn, ['tick', 1070], ['put'])
        self.assertEqual(([r[0] for r in rows], bad), (['ids', 'probe'], 1))
        big = ['sh', 'mkdir -p %s && for i in "" .1 .10 .11; do echo "" > %s/neuro.jsonl$i; done; truncate -s 8388600 %s/neuro.jsonl' % ((DIR,) * 3)]
        with_size = self.both(check(1000), usb(1069), big, ['tick', 1070], ['put'], ['sh', 'rm %s/neuro.jsonl.1' % DIR], ['tick', 1071])
        self.assertEqual(with_size[0][-1]['n'], 1)
        self.assertEqual([n for n in with_size[3] if n.startswith('neuro')], ['neuro.jsonl', 'neuro.jsonl.11', 'neuro.jsonl.2'])

    def test_a_large_queue_goes_in_parts(self):
        st, _r, _b, _n, _x, pads = self.both(check(1000), ['pad', 70], usb(1069), ['tick', 1070], ['put'], ['tick', 1071], usb(1130), ['tick', 1131],
                                             ['put'], ['tick', 1132], ['tick', 1192])
        self.assertTrue(st[7]['spawned'])                                                              # 32 KB wait: in a minute, not in ten
        self.assertFalse(st[10]['spawned'])
        self.assertEqual(pads + st[-1]['q'], 70)
        self.assertLess(st[-1]['q'], 12)

    def test_a_reset_router_gets_its_learning_back(self):
        reset = [['sh', 'rm -rf conf/* ram/neuro ram/neuro-brain.json'], ['fresh']]
        many = [check(1000 + i) for i in range(0, 40, 4)]
        st, rows, brains, _n, _x, _p = self.both(*many, usb(1069), ['tick', 1070], ['put'], ['tick', 1071], *reset, check(1000), ['tick', 1001], usb(1099),
                                                 ['tick', 1100], ['put'], ['tick', 1101], usb(1700), ['tick', 1702], ['put'], ['tick', 1703])
        self.assertEqual((st[13]['learned'], st[16]['learned'], st[21]['learned']), (10, 1, 10))
        self.assertEqual(brains, {'brain-a.json': 10})                                                 # the poorer one never went over it
        self.assertEqual([r[2] for r in rows if r[0] == 'restored'], [10])

    def test_the_learning_never_comes_back_inside_a_check(self):
        reset = [['sh', 'rm -rf conf/* ram/neuro ram/neuro-brain.json'], ['fresh']]
        many = [check(1000 + i) for i in range(0, 40, 4)]
        st = self.both(*many, usb(1069), ['tick', 1070], ['put'], ['tick', 1071], *reset, check(1000), ['tick', 1001], usb(1099),
                       ['tick', 1100], ['put'], ['open', 1100], ['tick', 1101], ['close', 1102])[0]
        self.assertEqual([x['learned'] for x in st[-3:]], [1, 1, 10])                                  # its answer went to the net that was asked

    def test_the_learning_outlives_a_restart_inside_a_check(self):
        reset = [['sh', 'rm -rf conf/* ram/neuro ram/neuro-brain.json'], ['fresh']]
        many = [check(1000 + i) for i in range(0, 40, 4)]
        st = self.both(*many, usb(1069), ['tick', 1070], ['put'], ['tick', 1071], *reset, check(1000), ['tick', 1001], usb(1099),
                       ['tick', 1100], ['put'], ['open', 1100], ['tick', 1101], ['fresh'], OUT, check(1103), ['tick', 1104])[0]
        self.assertEqual(st[-1]['learned'], 10)

    def test_a_batch_outlives_the_daemon(self):
        st, rows, _b, _n, _x, _p = self.both(check(1000), usb(1069), ['tick', 1070], ['fresh'], check(1080, 's2'), usb(1139), ['tick', 1140], ['put'],
                                             ['tick', 1141], usb(1740), ['tick', 1741], ['put'], ['tick', 1742])
        self.assertEqual([r[1] for r in rows if r[0] == 'probe'], ['abcdef12-1000-1', 'abcdef12-1080-1'])
        self.assertEqual((st[6]['spawned'], st[-1]['q'], st[-1]['fly']), (True, 0, False))

    def test_a_damaged_brain_on_the_stick(self):
        bad = ['sh', "mkdir -p %s && for i in a b; do printf '{\"check\":1,\"brain\":{\"learned\":99}}' > %s/brain-$i.json; done" % (DIR, DIR)]
        st, _r, brains, _n, _x, _p = self.both(check(1000), usb(1069), bad, ['tick', 1070], ['put'], ['tick', 1071])
        self.assertEqual((st[-1]['learned'], st[-1]['n'], brains['brain-a.json']), (1, 1, 1))

    def test_pure_and_wiring(self):
        text = '/dev/sda1 /tmp/mountd/disk1_part1 exfat rw 0 0\ntmpfs /tmp tmpfs rw 0 0\n'
        self.assertEqual(S.mount_of(text, '/tmp/mountd/disk1_part1/HomenSAI/r1'), '/tmp/mountd/disk1_part1')
        self.assertIsNone(S.mount_of('tmpfs /tmp tmpfs rw 0 0\n', '/tmp/mountd/disk1_part1/HomenSAI/r1'))   # pulled: never into /tmp
        self.assertIn(S.SALT, ov_usb.MIRROR_DENY)
        py = (PKG / 'py' / 'ov_main.py').read_text(encoding='utf-8')
        lua = (PKG / 'lua' / 'ov_main.lua').read_text(encoding='utf-8')
        for x in ("'neuro-put': lambda", 'ov_neurostick.step(self, now)', "'neuro-save': lambda", "cmd in ('tput-fetch', 'loss-probe', 'neuro-put', 'neuro-save')"):
            self.assertEqual(py.count(x), 1, x)
        for x in ("['neuro-put']=function", "require('ov_neurostick').step(self,(select(7,...)))", "['neuro-save']=function", "cmd=='neuro-put' or cmd=='neuro-save' then"):
            self.assertEqual(lua.count(x), 1, x)


if __name__ == '__main__':
    unittest.main()
