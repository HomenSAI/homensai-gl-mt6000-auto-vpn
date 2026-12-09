"""TODO-PERF 3.2 / R12: the C history journal (c/src/history.c) against native_history.py (the reference) and
lua/history.lua on the same inputs - every record byte for byte (state, backup, archive, v1 copy), load() and
load_state(), store() (statistics reset), recovery after damage and after a power cut at every durable step, and
random damaged files / hostile values (C never crashes and never writes what Python would not).

The C side is c/build/hv-history (HOMENSAI_HV_HISTORY overrides), built by `make -C c` (gcc); Lua 5.1 where it
exists. Runs in homensai-vpn-python311:local with the binary built in homensai-vpn-sdk:20261020 (c/README.ru.md).
Python raises plain exceptions (TypeError, OSError) on some hand-made inputs where C refuses with HISTORY-VALUE or
HISTORY-IO: both count as the same class EXCEPTION here; every HISTORY-* code must be identical.
"""
import copy
import hashlib
import json
import os
from pathlib import Path
import random
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
LIB = HERE.parent/'files/usr/lib/homensai-vpn'
sys.path.insert(0, str(LIB))
sys.path.insert(0, str(HERE))
TZ = 'CET-1CEST,M3.5.0,M10.5.0/3'
os.environ['TZ'] = TZ
import time  # noqa: E402
time.tzset()

C_TOOL = Path(os.environ.get('HOMENSAI_HV_HISTORY', str(HERE.parent.parent/'c/build/hv-history')))
LUA = shutil.which('lua5.1')
LUA_DRIVER = HERE/'lua/history_differential.lua'
FILES = ('native-history.json', 'native-history.backup.json', 'native-history.events.jsonl', 'native-history.v1.json')
WALL = 1761900000.25
C_ONLY_CODES = ('error:HISTORY-VALUE', 'error:HISTORY-IO')


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True, allow_nan=False)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() and not path.is_symlink() else None


def record_ops(values):
    return [{'op': 'record', 'value': value, 'now': now} for value, now in values]


def python_side(case, folder):
    """The reference on the same ops (record/load/state/store/public) with the same bound patches."""
    import native_history as nh
    steps = []
    with patch('time.time', return_value=case['wall']), patch.object(nh, 'TAIL', case.get('tail', 100)), \
            patch.object(nh.History, 'RETENTION_BYTES', case.get('retention_bytes', 2*1024*1024)), \
            patch.object(nh.History, 'COMPACT_BYTES', case.get('compact_bytes', 2*1024*1024 + 512*1024)):
        days = case.get('days', 7)
        history = nh.History(folder, limit=case.get('limit', 10000), detail_days=days)
        for op in case['ops']:
            row = {}
            kind = op['op']
            try:
                if kind == 'record':
                    row['result'] = history.record(copy.deepcopy(op['value']), op.get('now'))
                elif kind == 'load':
                    row['load'] = canonical(nh.History(folder, detail_days=days).load())
                elif kind == 'state':
                    row['state'] = canonical(nh.History(folder, detail_days=days).load_state())
                elif kind == 'store':
                    nh.History(folder, detail_days=days).store(copy.deepcopy(op['data']))
                    row['result'] = True
                elif kind == 'public':
                    row['public'] = canonical(nh.History(folder, detail_days=op.get('days', days)).public(now=op['now']))
            except Exception as error:  # noqa: BLE001 - compared with the other lines' codes
                key = 'result' if kind in ('record', 'store') else kind
                row[key] = 'error:' + str(error)
            if kind == 'record' and case.get('trace'):
                row.update(main=sha(folder/FILES[0]), backup=sha(folder/FILES[1]), archive=sha(folder/FILES[2]))
            steps.append(row)
    return steps


def run_tool(command, cases):
    with tempfile.TemporaryDirectory() as folder:
        source, target = Path(folder)/'cases.json', Path(folder)/'results.json'
        source.write_text(json.dumps(cases))
        env = dict(os.environ, TZ=TZ, HOMENSAI_TEST_RUNTIME=folder)
        done = subprocess.run(command + [str(source), str(target)], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=900)
        if done.returncode:
            raise AssertionError('%s exited %d: %s' % (command[-1], done.returncode, done.stderr.decode(errors='replace')[-2000:]))
        return json.loads(target.read_text())['journal']


def c_side(case, folder):
    result = run_tool([str(C_TOOL)], {'journal': [dict(case, persist=str(folder))]})[0]
    if 'error' in result:
        raise AssertionError('hv-history: %s' % result['error'])
    return result['steps']


def lua_side(case, folder):
    result = run_tool([LUA, str(LUA_DRIVER)], {'journal': [dict(case, persist=str(folder))]})[0]
    if 'error' in result:
        raise AssertionError('lua: %s' % result['error'])
    return result['steps']


def normal(steps):
    """Plain exceptions (Python TypeError/OSError, C HISTORY-VALUE/HISTORY-IO) are one class."""
    out = []
    for row in steps:
        clean = {}
        for key, value in row.items():
            if isinstance(value, str) and value.startswith('error:') and (not value.startswith('error:HISTORY-') or value in C_ONLY_CODES):
                value = 'error:EXCEPTION'
            clean[key] = value
        out.append(clean)
    return out


def first_difference(a, b, path='$'):
    if type(a) is not type(b):
        return '%s: %r != %r' % (path, a, b)
    if isinstance(a, dict):
        for key in sorted(set(a) | set(b)):
            if key not in a or key not in b:
                return '%s.%s missing on one side' % (path, key)
            found = first_difference(a[key], b[key], path + '.' + key)
            if found:
                return found
        return None
    if isinstance(a, list):
        if len(a) != len(b):
            return '%s: length %d != %d' % (path, len(a), len(b))
        for index, (x, y) in enumerate(zip(a, b)):
            found = first_difference(x, y, '%s[%d]' % (path, index))
            if found:
                return found
        return None
    if isinstance(a, str) and isinstance(b, str) and a != b and a[:1] in '{[' and b[:1] in '{[':
        try:
            return first_difference(json.loads(a), json.loads(b), path + '<json>')
        except ValueError:
            pass
    return None if a == b else '%s: %r != %r' % (path, a, b)


@unittest.skipUnless(C_TOOL.exists(), 'c/build/hv-history absent (make -C c)')
class CHistoryParity(unittest.TestCase):

    def folder(self):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, str(folder), True)
        return folder

    def compare(self, case, folder, label='', lua=True, seed=None):
        """Python, C (and Lua when present and the ops are Lua's) from copies of seed (or empty directories)."""
        sides = {'python': python_side, 'c': c_side}
        if lua and LUA and all(op['op'] in ('record', 'load', 'public') for op in case['ops']):
            sides['lua'] = lua_side
        results = {}
        for name, run in sides.items():
            target = folder/name
            if seed is not None:
                shutil.copytree(seed, target, symlinks=True)
            results[name] = normal(run(case, target))
        expected = results['python']
        for name, steps in results.items():
            if name == 'python':
                continue
            self.assertEqual(len(steps), len(expected), '%s %s: steps' % (label, name))
            for index, (mine, theirs) in enumerate(zip(steps, expected)):
                self.assertEqual(mine, theirs, '%s %s step %d: %s' % (label, name, index, first_difference(mine, theirs)))
            for file in FILES:
                self.assertEqual(sha(folder/name/file), sha(folder/'python'/file), '%s %s %s' % (label, name, file))
        return results

    # ------------------------------------------------------------------------------------------ shared cases
    def test_every_record_small_bounds_prune_budget_compaction(self):
        from history_journal_cases import events
        values = events(11, 300, 1761800000.5, spacing=465.0)
        ops = record_ops(values)
        for index in (40, 150, len(ops)):
            ops.insert(index, {'op': 'load'})
            ops.insert(index, {'op': 'public', 'now': values[min(index, len(values)) - 1][1] + 7.5})
        case = {'wall': WALL, 'days': 1, 'tail': 5, 'retention_bytes': 60000, 'compact_bytes': 70000, 'trace': True, 'ops': ops}
        folder = self.folder()
        self.compare(case, folder, 'small bounds')
        state = json.loads((folder/'c'/'native-history.json').read_text())['data']
        self.assertGreater(state['detail_budget_dropped'], 0)
        self.assertEqual((folder/'c'/FILES[2]).stat().st_size, state['archive_bytes'])

    def test_page_projection_public(self):
        """History.public (the page, Python) = monitor_status.history_public (Lua) = hv_history_public (C)."""
        from history_journal_cases import events
        values = events(41, 120, 1761800000.5, spacing=600.0)
        folder = self.folder()
        python_side({'wall': WALL, 'tail': 7, 'ops': record_ops(values)}, folder/'seed')
        now = values[-1][1] + 60.0
        ops = [{'op': 'public', 'now': now}, {'op': 'public', 'now': now + 3*86400, 'days': 2}, {'op': 'public', 'now': now - 86400}]
        self.compare({'wall': WALL, 'tail': 7, 'ops': ops}, folder, 'public', seed=folder/'seed')
        v1 = self.v1_directory(values[:50])
        self.compare({'wall': WALL, 'ops': ops[:2]}, v1, 'public v1', seed=v1/'seed')

    def test_every_record_shipped_bounds_and_limit(self):
        from history_journal_cases import events
        values = events(12, 160, 1761800000.5, spacing=900.0)
        folder = self.folder()
        self.compare({'wall': WALL, 'trace': True, 'ops': record_ops(values) + [{'op': 'load'}]}, folder/'a', 'shipped bounds')
        self.compare({'wall': WALL, 'limit': 25, 'trace': True, 'ops': record_ops(values[:80]) + [{'op': 'load'}]}, folder/'b', 'limit 25')

    def seeded(self, count=40, tail=5, seed=21):
        from history_journal_cases import events
        values = events(seed, count + 6, 1761800000.5, spacing=300.0)
        folder = self.folder()
        python_side({'wall': WALL, 'tail': tail, 'ops': record_ops(values[:count])}, folder/'seed')
        return folder, values[count:]

    def test_damaged_directories_recover_the_same_way(self):
        def lines(path):
            return (path/FILES[2]).read_bytes().split(b'\n')[:-1]

        def keep(path, rows):
            (path/FILES[2]).write_bytes(b''.join(row + b'\n' for row in rows))

        def flip(name, at):
            def damage(path):
                raw = bytearray((path/name).read_bytes())
                raw[at] ^= 0x20
                (path/name).write_bytes(bytes(raw))
            return damage

        def ahead(path):
            rows = lines(path)
            keep(path, rows + [rows[-1]])

        def oversize(path):
            (path/FILES[0]).write_bytes(b' ' * (4*1024*1024 + 1))

        cases = {'torn last line': lambda path: (path/FILES[2]).write_bytes((path/FILES[2]).read_bytes()[:-37]),
                 'archive behind by one': lambda path: keep(path, lines(path)[:-1]),
                 'archive behind by more than the tail': lambda path: keep(path, lines(path)[:-8]),
                 'archive missing': lambda path: (path/FILES[2]).unlink(),
                 'archive empty': lambda path: (path/FILES[2]).write_bytes(b''),
                 'archive ahead (repeated line)': ahead,
                 'damaged middle line': lambda path: keep(path, [row if i != 3 else row[:70] + b'X' + row[71:] for i, row in enumerate(lines(path))]),
                 'old state with a newer archive': lambda path: shutil.copyfile(path/FILES[1], path/FILES[0]),
                 'main state lost (backup only)': lambda path: (path/FILES[0]).unlink(),
                 'main state damaged (backup used)': flip(FILES[0], 200),
                 'main state oversize (backup used)': oversize,
                 'both states damaged (HISTORY-CORRUPT)': lambda path: (flip(FILES[0], 200)(path), flip(FILES[1], 200)(path)),
                 'archive is a directory': lambda path: ((path/FILES[2]).unlink(), (path/FILES[2]).mkdir())}
        for label, damage in cases.items():
            with self.subTest(case=label):
                folder, more = self.seeded()
                damage(folder/'seed')
                case = {'wall': WALL, 'tail': 5, 'trace': True, 'ops': [{'op': 'load'}] + record_ops(more) + [{'op': 'load'}]}
                # the Lua driver does not catch a refused load (HISTORY-CORRUPT ends its case): Python/C only there
                self.compare(case, folder, label, seed=folder/'seed', lua='CORRUPT' not in label)

    def test_symlinked_files_are_refused_like_python(self):
        for name in (FILES[0], FILES[2]):
            with self.subTest(file=name):
                folder, more = self.seeded()
                target = folder/'elsewhere'
                target.write_bytes((folder/'seed'/name).read_bytes())
                (folder/'seed'/name).unlink()
                os.symlink(str(target), str(folder/'seed'/name))
                case = {'wall': WALL, 'tail': 5, 'trace': True, 'ops': [{'op': 'load'}] + record_ops(more[:2]) + [{'op': 'load'}]}
                self.compare(case, folder, 'symlink ' + name, lua=False, seed=folder/'seed')

    def v1_directory(self, values):
        import native_history_v1_reference as v1
        folder = self.folder()
        with patch('time.time', return_value=WALL):
            history = v1.History(folder/'seed', detail_days=7)
            for value, now in values:
                history.record(copy.deepcopy(value), now)
        return folder

    def test_migration_from_schema_1(self):
        from history_journal_cases import events
        values = events(31, 64, 1761800000.5, spacing=300.0)
        folder = self.v1_directory(values[:60])
        case = {'wall': WALL, 'trace': True, 'ops': [{'op': 'load'}] + record_ops(values[60:63]) + [{'op': 'load'}]}
        self.compare(case, folder, 'migration', seed=folder/'seed')
        self.assertEqual(json.loads((folder/'c'/FILES[3]).read_text())['schema'], 1)
        # the page/export view of an unmigrated schema-1 directory (converted in memory only)
        fresh = self.v1_directory(values[:30])
        self.compare({'wall': WALL, 'ops': [{'op': 'state'}, {'op': 'load'}]}, fresh, 'v1 state', seed=fresh/'seed')

    def test_power_cut_at_every_durable_step(self):
        """C stops before its k-th durable step (an append leaves half a line); Python and C then go on from the
        same damaged directory and must agree byte for byte. Covers a plain record, a compacting record (small
        bounds) and the schema-1 migration."""
        from history_journal_cases import events
        scenarios = []
        folder, more = self.seeded(count=40, tail=5)
        scenarios.append(('record', folder/'seed', more, {'tail': 5}))
        folder2, more2 = self.seeded(count=60, tail=5, seed=22)
        scenarios.append(('compaction', folder2/'seed', more2, {'tail': 5, 'retention_bytes': 20000, 'compact_bytes': 22000}))
        values = events(31, 64, 1761800000.5, spacing=300.0)
        v1 = self.v1_directory(values[:50])
        scenarios.append(('migration', v1/'seed', values[50:54], {}))
        for label, seed, nxt, bounds in scenarios:
            crashed_steps = 0
            for k in range(1, 12):
                work = self.folder()
                shutil.copytree(seed, work/'crashed')
                first = dict({'wall': WALL, 'trace': True, 'ops': [dict(record_ops(nxt[:1])[0], crash_at=k)]}, **bounds)
                row = c_side(first, work/'crashed')[0]
                if row['result'] != 'error:HISTORY-CRASH':
                    break
                crashed_steps += 1
                with self.subTest(case=label, crash_at=k):
                    rest = dict({'wall': WALL, 'trace': True, 'ops': [{'op': 'load'}] + record_ops(nxt[:3]) + [{'op': 'load'}, {'op': 'state'}]}, **bounds)
                    self.compare(rest, work, '%s crash %d' % (label, k), seed=work/'crashed')
            self.assertGreaterEqual(crashed_steps, 3, label)

    def test_state_and_store_statistics_reset(self):
        folder, more = self.seeded(count=40, tail=5)
        import native_history as nh
        with patch.object(nh, 'TAIL', 5):
            data = nh.History(folder/'seed', detail_days=7).load()
        reset = copy.deepcopy(data)
        reset['events'] = reset['events'][::2]
        reset['totals'] = {}
        case = {'wall': WALL, 'tail': 5, 'trace': True,
                'ops': [{'op': 'state'}, {'op': 'store', 'data': reset}, {'op': 'state'}, {'op': 'load'}] + record_ops(more[:3]) + [{'op': 'load'}]}
        self.compare(case, folder, 'store', seed=folder/'seed')
        empty = self.folder()
        self.compare({'wall': WALL, 'ops': [{'op': 'state'}, {'op': 'load'}]}, empty, 'new directory')

    def test_website_response_and_latency_samples(self):
        """Python keeps the saved website sample (website_response.clean); C does the same (Lua does not port it:
        the Lua monitor measures no websites - documented, so this case is Python/C only)."""
        from history_journal_cases import events
        values = events(5, 40, 1761800000.5, spacing=300.0)
        rng = random.Random(5)
        out = []
        for value, now in values:
            value = copy.deepcopy(value)
            if value.get('state') == 'COMMITTED':
                target = value['target']
                interface = 'wgclient1' if target.startswith('wireguard:') else 'ovpnclient2'
                sites = [round(rng.uniform(10, 900), 2) for _ in range(3)]
                if rng.random() < 0.3:
                    sites[rng.randrange(3)] = None
                present = [x for x in sites if x is not None]
                import website_response as wr
                sample = {'profile': target, 'metric': wr.METRIC, 'target_set': wr.TARGET_SET, 'time': now - rng.choice([0.0, 3.5, 44.0, 46.0]),
                          'avg_ms': wr.mean_ms(present) if len(present) == 3 else None, 'successes': len(present), 'attempted': 3,
                          'state': 'ok' if len(present) == 3 else 'partial', 'interface': interface,
                          'generation': '%032x' % rng.getrandbits(128),
                          'vendor_tunnel_id': ('wireguard:' if interface.startswith('wg') else 'openvpn:') + interface, 'site_ms': sites}
                if rng.random() < 0.2:
                    sample['avg_ms'] = (sample['avg_ms'] or 0) + 0.1
                value['website_response'] = sample
            out.append((value, now))
        folder = self.folder()
        self.compare({'wall': WALL, 'trace': True, 'ops': record_ops(out) + [{'op': 'load'}]}, folder, 'website', lua=False)
        state = json.loads((folder/'c'/FILES[0]).read_text())['data']
        self.assertTrue(any('website_response' in row for row in state['tail']), 'some samples kept')

    # ------------------------------------------------------------------------------------ fuzz and edges
    def test_fuzz_damaged_files(self):
        """Random truncation, bit flips, inserted bytes, swapped/duplicated archive lines and foreign JSON in the
        three files: Python and C give the same answers and files; C never crashes (any abort fails the run)."""
        rng = random.Random(int(os.environ.get('HOMENSAI_C_FUZZ_SEED', '20261108')))
        rounds = int(os.environ.get('HOMENSAI_C_FUZZ_ROUNDS', '120'))
        folder, more = self.seeded(count=30, tail=5)
        base = folder/'seed'
        cases = []
        for round_ in range(rounds):
            work = folder/('w%03d' % round_)
            shutil.copytree(base, work/'seed')
            for _ in range(rng.choice([1, 1, 2, 3])):
                name = rng.choice(FILES[:3])
                path = work/'seed'/name
                raw = bytearray(path.read_bytes()) if path.exists() else bytearray()
                action = rng.choice(['truncate', 'flip', 'insert', 'swap', 'dup', 'json', 'empty', 'delete', 'nul'])
                if action == 'truncate' and raw:
                    raw = raw[:rng.randrange(len(raw))]
                elif action == 'flip' and raw:
                    at = rng.randrange(len(raw))
                    raw[at] ^= 1 << rng.randrange(8)
                elif action == 'insert':
                    at = rng.randrange(len(raw) + 1)
                    raw[at:at] = bytes(rng.choice(b'{}[],:"\\\n 0123456789aeflnrstu\x00\xff') for _ in range(rng.randrange(1, 9)))
                elif action in ('swap', 'dup') and raw.count(b'\n') > 2:
                    rows = bytes(raw).split(b'\n')
                    i, j = rng.randrange(len(rows) - 1), rng.randrange(len(rows) - 1)
                    if action == 'swap':
                        rows[i], rows[j] = rows[j], rows[i]
                    else:
                        rows.insert(i, rows[j])
                    raw = bytearray(b'\n'.join(rows))
                elif action == 'json':
                    raw = bytearray(rng.choice([b'{}', b'[]', b'null', b'{"data":{},"schema":2,"sha256":""}', b'{"schema":1}',
                                                b'{"data":{"events":[]},"schema":1,"sha256":"x"}', b'"' + b'a' * 100 + b'"',
                                                b'[' * 200 + b']' * 200, b'{"a":' * 70 + b'1' + b'}' * 70]))
                elif action == 'empty':
                    raw = bytearray()
                elif action == 'nul' and raw:
                    raw[rng.randrange(len(raw))] = 0
                if action == 'delete':
                    if path.exists():
                        path.unlink()
                else:
                    path.write_bytes(bytes(raw))
            cases.append(work)
        ops = [{'op': 'load'}, {'op': 'state'}] + record_ops(more[:2]) + [{'op': 'load'}, {'op': 'public', 'now': more[1][1] + 1.0}]
        outcomes = set()
        for work in cases:
            with self.subTest(case=work.name):
                results = self.compare({'wall': WALL, 'tail': 5, 'trace': True, 'ops': ops}, work, work.name, lua=False, seed=work/'seed')
                outcomes.add(str(results['python'][2]['result']))
        self.assertIn('True', outcomes, 'some damaged directories still record')
        self.assertTrue(any(item.startswith('error:') for item in outcomes), 'some are refused: %s' % outcomes)

    def test_hostile_values(self):
        """Values with wrong types and odd shapes (what a bug in a caller could pass): same result class, same files."""
        from history_journal_cases import events
        rng = random.Random(77)
        values = events(9, 120, 1761800000.5, spacing=200.0)
        junk = [None, True, False, 0, 1, -3, 2.5, 1e300, '', 'X', 'VPN-003', 'source', 'target', 'wireguard:peer_7', [], ['A', 'B'],
                ['vpn_rule_1', 'vpn_rule_1'], {}, {'a': 1}, 'é', 'TRIAL-PASSED', 'PAIR-RATE-LIMIT', 'OPERATOR-MANUAL', '\ud800']
        keys = ['state', 'blockers', 'reason', 'trial', 'transition_source', 'control_action', 'control_source', 'control_time', 'manual',
                'original_restored', 'proof_scope', 'source', 'target', 'from_role', 'destination_role', 'from_profile_id',
                'destination_profile_id', 'route_changed', 'transition_completed', 'activation_reapply', 'transition_metadata_present',
                'transition_outcome', 'before_order', 'after_order', 'latency', 'transition_kind', 'probe_evidence', 'phase_evidence',
                'website_response', 'before_policy_role', 'session_order', 'restored_order']
        out = []
        for value, now in values:
            value = copy.deepcopy(value)
            for _ in range(rng.choice([0, 1, 2, 4])):
                key = rng.choice(keys)
                choice = rng.random()
                if choice < 0.15:
                    value.pop(key, None)
                elif key == 'blockers' and choice < 0.3:
                    value[key] = rng.choice(['VPN-003', 'abc', 'A-B', 'é1', ['X'] * 20, [None, 3, 'OK', 'ok']])
                elif key == 'phase_evidence' and choice < 0.4:
                    value[key] = [{'phase': rng.choice(['A', 'b', 'C']), 'time': rng.choice([now, now + 1, -1, 'x', None, now - 5])} for _ in range(rng.randrange(40))]
                elif key == 'probe_evidence' and choice < 0.4:
                    value[key] = {'source_streak_met': rng.choice([True, 1]), 'required_failures': rng.choice([1, 2, 10, 11, True, 3.0]),
                                  'failure_rule': rng.choice(['model', 'x'])}
                else:
                    value[key] = copy.deepcopy(rng.choice(junk))
            if rng.random() < 0.03:
                value = rng.choice([[], 'x', None, 5])
            out.append((value, now if rng.random() > 0.05 else now - 400.0))
        folder = self.folder()
        results = self.compare({'wall': WALL, 'trace': True, 'ops': record_ops(out) + [{'op': 'load'}, {'op': 'state'}]}, folder, 'hostile', lua=False)
        seen = {str(row.get('result')) for row in results['python']}
        self.assertTrue({'True', 'False', 'error:HISTORY-STATE', 'error:HISTORY-SCOPE', 'error:EXCEPTION'} <= seen, seen)

    def test_bad_clock_values(self):
        folder = self.folder()
        value = {'state': 'BLOCKED', 'blockers': ['X'], 'proof_scope': 'router-probed-ipv4'}
        ops = [{'op': 'record', 'value': value, 'now': now} for now in (-1, 'x', None, True, 1761800000.5, 1761800001, 1761700000.0)]
        ops.append({'op': 'load'})
        self.compare({'wall': WALL, 'trace': True, 'ops': ops}, folder, 'clock', lua=False)

    def test_realistic_week_1300_events_and_timing(self):
        from history_journal_cases import events
        values = events(7, 1450, 1761300000.5, spacing=465.0)
        folder = self.folder()
        case = {'wall': WALL, 'ops': record_ops(values)}
        started = time.perf_counter()
        python_side(case, folder/'python')
        python_s = (time.perf_counter() - started)/len(values)
        started = time.perf_counter()
        result = run_tool([str(C_TOOL)], {'journal': [dict(case, persist=str(folder/'c'))]})[0]
        c_wall = (time.perf_counter() - started)/len(values)
        for name in FILES:
            self.assertEqual(sha(folder/'c'/name), sha(folder/'python'/name), name)
        state = json.loads((folder/'c'/FILES[0]).read_text())['data']
        self.assertGreater(len(state['index']), 1200)
        report = {'values': len(values), 'events': state['sequence'], 'python_s_per_record': round(python_s, 5),
                  'c_cpu_s_per_record': round(result['cpu']/len(values), 5), 'c_wall_s_per_record': round(c_wall, 5)}
        sys.stderr.write('\nHISTORY-JOURNAL-BENCH-C ' + json.dumps(report, sort_keys=True) + '\n')


@unittest.skipUnless(C_TOOL.exists() and LUA, 'c/build/hv-history or lua5.1 absent')
class CJournalInThePackage(unittest.TestCase):
    """The optional C journal as shipped (owner decision 08.11.2026: in the package, OFF by default): lua/history.lua
    hands each record to `hv-history record` through lua/c_journal.lua only with option c_history '1'; with the option
    off, or on any C failure, the Lua writer writes the event itself and the files are the same bytes."""

    ON = "config main 'main'\n    option enabled '1'\n    option c_history '1'\n"

    def folder(self):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, str(folder), True)
        return folder

    def script(self, folder, body):
        path = folder/'fake-hv-history'
        path.write_text('#!/bin/sh\n' + body + '\n')
        path.chmod(0o755)
        return str(path)

    def run_pair(self, case, folder, c_history, seed=None):
        """Lua alone and Lua + C journal from the same start: (rows of Lua alone, C statuses); asserts same rows+bytes."""
        for name in ('lua', 'luac'):
            if seed is not None:
                shutil.copytree(seed, folder/name, symlinks=True)
        alone = lua_side(case, folder/'lua')
        with_c = lua_side(dict(case, c_history=c_history), folder/'luac')
        statuses = [row.pop('c') for row in with_c if 'c' in row]
        self.assertEqual(with_c, alone)
        for file in FILES:
            self.assertEqual(sha(folder/'luac'/file), sha(folder/'lua'/file), file)
        return alone, statuses

    def test_option_on_c_writes_every_record_same_bytes_as_lua(self):
        from history_journal_cases import events
        values = events(51, 160, 1761800000.5, spacing=465.0)
        case = {'wall': WALL, 'trace': True, 'ops': record_ops(values) + [{'op': 'load'}]}   # shipped bounds
        _, statuses = self.run_pair(case, self.folder(), {'program': str(C_TOOL), 'config': self.ON})
        self.assertEqual(set(statuses), {'recorded', 'same'}, statuses)
        self.assertGreater(statuses.count('recorded'), 50)

    def test_option_on_continues_a_python_journal_and_python_reads_it(self):
        from history_journal_cases import events
        import native_history as nh
        values = events(31, 64, 1761800000.5, spacing=300.0)
        folder = self.folder()
        python_side({'wall': WALL, 'ops': record_ops(values[:40])}, folder/'seed')
        case = {'wall': WALL, 'trace': True, 'ops': [{'op': 'load'}] + record_ops(values[40:50]) + [{'op': 'load'}]}
        alone, statuses = self.run_pair(case, folder, {'program': str(C_TOOL), 'config': self.ON}, seed=folder/'seed')
        self.assertIn('recorded', statuses)
        self.assertEqual(canonical(nh.History(folder/'luac', detail_days=7).load()), alone[-1]['load'])

    def test_option_off_or_absent_never_runs_c(self):
        from history_journal_cases import events
        values = events(52, 12, 1761800000.5, spacing=300.0)
        never = self.script(self.folder(), 'echo HISTORY-C-RECORDED; exit 0')   # would lie: must never be asked
        case = {'wall': WALL, 'trace': True, 'ops': record_ops(values)}
        for label, config in (('absent', None), ('zero', "config main 'main'\n    option c_history '0'\n"),
                              ('other value', "config main 'main'\n    option c_history 'yes'\n"),
                              ('last line wins', self.ON + "    option c_history '0'\n")):
            with self.subTest(config=label):
                _, statuses = self.run_pair(case, self.folder(), {'program': never, 'config': config})
                self.assertEqual(set(statuses), {'off'})

    def test_every_c_failure_falls_back_to_lua_with_an_honest_code(self):
        from history_journal_cases import events
        values = events(53, 6, 1761800000.5, spacing=300.0)
        work = self.folder()
        case = {'wall': WALL, 'trace': True, 'ops': record_ops(values)}
        cases = {'HISTORY-C-MISSING': {'program': str(work/'absent-hv-history')},
                 'HISTORY-C-FAILED': {'program': self.script(work, 'echo something else; exit 0')},
                 'HISTORY-C-REFUSED:HISTORY-IO': {'program': self.script(self.folder(), 'echo HISTORY-C-REFUSED HISTORY-IO; exit 3')},
                 'HISTORY-C-TIMEOUT': {'program': self.script(self.folder(), 'sleep 5'), 'timeout': 1}}
        for code, spec in cases.items():
            with self.subTest(code=code):
                _, statuses = self.run_pair(case, self.folder(), dict(spec, config=self.ON))
                self.assertEqual(set(statuses), {'failed:' + code}, statuses)

    def test_lock_held_c_gives_up_and_lua_writes(self):
        """hv-history waits for native-history.lock at most 3 s (never blocks the Lua daemon for long): HISTORY-LOCK-BUSY,
        then the Lua writer (the differential driver's env takes no Lua lock)."""
        import fcntl
        from history_journal_cases import events
        values = events(54, 2, 1761800000.5, spacing=300.0)
        folder = self.folder()
        (folder/'luac').mkdir()
        (folder/'lua').mkdir()
        with open(folder/'luac'/'native-history.lock', 'a') as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            started = time.monotonic()
            _, statuses = self.run_pair({'wall': WALL, 'trace': True, 'ops': record_ops(values[:1])}, folder,
                                        {'program': str(C_TOOL), 'config': self.ON})
            waited = time.monotonic() - started
        self.assertEqual(statuses, ['failed:HISTORY-C-REFUSED:HISTORY-LOCK-BUSY'])
        self.assertLess(waited, 9)

    def test_power_cut_inside_c_then_lua_fallback_keeps_one_event(self):
        """C stops before its k-th durable step (HV_HISTORY_CRASH_AT, tests only) and refuses; Lua then writes the same
        event: the journal holds it exactly once and later records agree with Lua alone (load views equal)."""
        from history_journal_cases import events
        values = events(55, 50, 1761800000.5, spacing=300.0)
        seed = self.folder()
        python_side({'wall': WALL, 'ops': record_ops(values[:40])}, seed/'seed')
        nxt = values[40:44]
        crashed = 0
        for k in range(1, 12):
            folder = self.folder()
            for name in ('lua', 'luac'):
                shutil.copytree(seed/'seed', folder/name)
            spec = {'program': str(C_TOOL), 'config': self.ON, 'env': 'HV_HISTORY_CRASH_AT=%d' % k}
            row = lua_side(dict({'wall': WALL, 'ops': record_ops(nxt[:1])}, c_history=spec), folder/'luac')[0]
            if row['c'] != 'failed:HISTORY-C-REFUSED:HISTORY-CRASH':
                self.assertEqual(row['c'], 'recorded')
                break
            crashed += 1
            with self.subTest(crash_at=k):
                lua_side({'wall': WALL, 'ops': record_ops(nxt[:1])}, folder/'lua')
                rest = {'wall': WALL, 'ops': [{'op': 'load'}] + record_ops(nxt[1:]) + [{'op': 'load'}]}
                self.assertEqual(lua_side(rest, folder/'luac'), lua_side(rest, folder/'lua'))
        self.assertGreaterEqual(crashed, 3)


if __name__ == '__main__':
    unittest.main()
