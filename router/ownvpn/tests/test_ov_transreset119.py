# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-119 (owner 03.12: the button «Сбросить» in the transitions section): App.trans_reset_request / trans_reset_take.
- the request is a file in RAM (the RPC process never touches the summary: the daemon owns it);
- the daemon, at its tick: a fresh request -> the old summary into <conf>/archive/transitions-<time>.json, the summary starts anew (RAM + flash write
  asked), VPN-OWN-703 phase=DONE archive=flash; a stale request (> 300 s) is dropped without a reset; no request = nothing.
The App methods are called on a small stand-in object (no daemon, no router)."""
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
sys.path.insert(0, str(PKG / 'py'))
import ov_main  # noqa: E402
import ov_trans  # noqa: E402

App = ov_main.App
SUMMARY = {'v': ov_trans.SCHEMA, 'kinds': {'server-change': {'n': 9, 'sum_ds': 850, 'max_ds': 130, 'last_ds': 81, 'last_wall': 1796000000}}, 'recent': [{'k': 'server-change', 'ds': 81, 'w': 1795990000}]}


def fake(ram, conf, clock=1000.0, wall=1796000000.0, synced=True):
    said, flushed, writes = [], [], []
    f = types.SimpleNamespace(
        ctx=types.SimpleNamespace(clock=lambda: clock, wall=lambda: wall),
        r=lambda n: str(Path(ram) / n), p=lambda n: str(Path(conf) / n), clock_synced=lambda: synced,
        _trans_sm=json.loads(json.dumps(SUMMARY)), _trans_dirty=False,
        TRANS_FILE=App.TRANS_FILE, TRANS_RESET=App.TRANS_RESET)
    f.trans_read = lambda: json.loads(json.dumps(SUMMARY))
    f.trans_flush = lambda now, done: flushed.append((now, done))
    f.say = lambda code, fields: (said.append((code, fields)), code)[1]
    f.said, f.flushed = said, flushed
    return f


class TransReset(unittest.TestCase):
    def test_request_file_and_code(self):
        with tempfile.TemporaryDirectory() as ram, tempfile.TemporaryDirectory() as conf:
            f = fake(ram, conf)
            r = App.trans_reset_request(f)
            self.assertEqual(r['phase'], 'REQUESTED')
            self.assertTrue(r['done'])
            self.assertEqual(f.said[-1][0], 'VPN-OWN-703')
            self.assertEqual(json.loads((Path(ram) / 'trans-reset.json').read_text())['t'], 1000.0)

    def test_fresh_request_archives_and_clears(self):
        with tempfile.TemporaryDirectory() as ram, tempfile.TemporaryDirectory() as conf:
            f = fake(ram, conf)
            (Path(ram) / 'trans-reset.json').write_text(json.dumps({'t': 990.0}))
            App.trans_reset_take(f)
            arch = sorted((Path(conf) / 'archive').glob('transitions-*.json'))
            self.assertEqual(len(arch), 1)
            self.assertEqual(json.loads(arch[0].read_text())['kinds']['server-change']['n'], 9)
            self.assertEqual(f._trans_sm, dict(ov_trans.summary_new(), since=1796000000, recent=SUMMARY['recent'], d=[[1795990000, 'server-change', 81, 1, '']]))  # a13-125: the reset keeps its wall time and the last day (owner: the 24 h tiles are not reset)
            self.assertTrue(f._trans_dirty)
            self.assertEqual(f.flushed, [(1000.0, True)])
            self.assertEqual(f.said[-1], ('VPN-OWN-703', [['phase', 'DONE'], ['archive', 'flash']]))
            self.assertFalse((Path(ram) / 'trans-reset.json').exists())
            self.assertEqual(json.loads((Path(ram) / 'transitions.json').read_text()), dict(ov_trans.summary_new(), since=1796000000, recent=SUMMARY['recent'], d=[[1795990000, 'server-change', 81, 1, '']]))
            # a13-125 (owner 05.12): the flash journal's interrupted transitions before the reset are not shown any more, the newer ones are
            import ov_tlog
            lg = {'open': {}, 'done': [{'k': 'switch', 'i': 1, 'w': 1795000000, 'ch': 'c1'}, {'k': 'switch', 'i': 1, 'w': 1796000500, 'ch': 'c1'}]}
            rows = ov_tlog.merge({'kinds': [], 'recent': [], 'total': 0}, lg, None, 1796000000)
            self.assertEqual([k for k in rows['kinds'] if k['kind'] == 'power-cut'][0]['n'], 1)
            rows = ov_tlog.merge({'kinds': [], 'recent': [], 'total': 0}, {'open': {}, 'done': lg['done'][:1]}, None, 1796000000)
            self.assertFalse([k for k in rows['kinds'] if k['kind'] == 'power-cut'])
            self.assertEqual(ov_trans.summary_clean(dict(ov_trans.summary_new(), since=1796000000))['since'], 1796000000)

    def test_stale_and_absent_do_nothing(self):
        with tempfile.TemporaryDirectory() as ram, tempfile.TemporaryDirectory() as conf:
            f = fake(ram, conf)
            App.trans_reset_take(f)  # no file
            self.assertEqual(f.said, [])
            (Path(ram) / 'trans-reset.json').write_text(json.dumps({'t': 100.0}))  # 900 s old
            App.trans_reset_take(f)
            self.assertFalse((Path(ram) / 'trans-reset.json').exists())  # dropped
            self.assertFalse((Path(conf) / 'archive').exists())
            self.assertEqual(f._trans_sm, SUMMARY)
            for bad in ('not json', '{"t": "x"}', '[]', '{"t": 2000}'):
                (Path(ram) / 'trans-reset.json').write_text(bad)
                App.trans_reset_take(f)
                self.assertEqual(f._trans_sm, SUMMARY, bad)


if __name__ == '__main__':
    unittest.main()
