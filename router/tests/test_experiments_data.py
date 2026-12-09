"""Experimental settings (owner rule 07.11.2026): the simulation-vs-router data of the scientific methods.

One source of truth: the key experimental_settings of router/files/usr/lib/homensai-vpn/experiment_methods.json (the
Experiment page catalogue). It is valid, its links to the catalogue experiments match their settings, the generated outputs
(Help topic, docs) are current, every option an arm writes is one the backend accepts through the RPC named in the file and with the same
Auto-off rule, and the interval helpers of the night-report import are right. Format: router/tests/EXPERIMENTAL-NOTE.md."""
import copy
import json
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
LIB = ROOT/'router/files/usr/lib/homensai-vpn'
sys.path.insert(0, str(ROOT/'scripts'));sys.path.insert(0, str(LIB))
import experiments_lib as X  # noqa: E402


def source():
    return json.loads(X.SOURCE.read_text(encoding='utf-8'))[X.KEY]


class Data(unittest.TestCase):
    def test_source_is_valid_and_outputs_are_current(self):
        cat, data = X.load_catalogue()
        for path, text in X.outputs(data, cat).items():
            self.assertTrue(path.is_file(), path)
            self.assertEqual(path.read_text(encoding='utf-8').replace(chr(13)+chr(10), chr(10)), text, path.name+' is stale: run python scripts/build-experiments.py')
        self.assertFalse((ROOT/'router/files/usr/share/homensai-vpn/experiments.json').exists(), 'no second copy of the data')
        self.assertFalse((ROOT/'router/experiments').exists(), 'no second source')
        # writing the key back changes nothing else in the catalogue (the Experiment page part stays byte-identical)
        text = X.SOURCE.read_text(encoding='utf-8').replace(chr(13)+chr(10), chr(10))
        self.assertEqual(X.source_text(data), text)

    def test_twenty_catalogue_experiments(self):
        """R8: the Experiment page catalogue has the 20 methods; each runs (settings + a save path) or carries an honest
        refusal (code + RU/EN reason); a broken entry is refused by the generator."""
        cat, _ = X.load_catalogue()
        methods = X.validate_experiments(cat)
        self.assertEqual(len(methods), 19)   # a12-65: advisor-advice moved to 'removed' (documented reason)
        self.assertEqual([r['id'] for r in cat['removed']], ['advisor-advice'])
        self.assertEqual(sorted(m['id'] for m in methods if m.get('unavailable')), ['flow-reset', 'lua-fast-detect'])
        self.assertEqual([m['id'] for m in methods if m.get('requires')], ['turbo'])
        self.assertEqual(len(X.experiment_rows(cat, 'en')), 20)   # 19 methods + the removed one with its reason
        for mutate, code in ((lambda c: c['methods'].pop(), 'EXP-CATALOGUE-METHODS'),
                             (lambda c: next(m for m in c['methods'] if m['id'] == 'flow-reset')['unavailable'].update(why=['only english', 'x']), 'EXP-CATALOGUE-TEXT'),
                             (lambda c: next(m for m in c['methods'] if m['id'] == 'cusum-trigger').update(save='nowhere'), 'EXP-CATALOGUE-SAVE'),
                             (lambda c: next(m for m in c['methods'] if m['id'] == 'turbo')['requires'].pop('code'), 'EXP-CATALOGUE-REQUIRES'),
                             (lambda c: next(m for m in c['methods'] if m['id'] == 'rtt-watch').update(inverse={'rtt_watch': True}), 'EXP-CATALOGUE-INVERSE'),
                             (lambda c: c['removed'][0]['why'].__setitem__(0, 'english only'), 'EXP-CATALOGUE-TEXT'),
                             (lambda c: c['removed'].append({'id': 'turbo', 'since': 'x', 'settings': {}, 'why': ['а', 'b']}), 'EXP-CATALOGUE-REMOVED'),
                             (lambda c: next(m for m in c['methods'] if m['id'] == 'flow-reset').update(settings={'flow_reset': False}), 'EXP-CATALOGUE-UNAVAILABLE')):
            bad = copy.deepcopy(cat)
            mutate(bad)
            with self.assertRaises(X.SchemaError) as e:
                X.validate_experiments(bad)
            self.assertTrue(str(e.exception).startswith(code), str(e.exception))

    def test_links_to_the_experiment_catalogue(self):
        import experiment
        self.assertEqual(X.CATALOGUE_OPTION, experiment.OPTION_INVENTORY, 'the same option-name mapping as the engine')
        cat, data = X.load_catalogue()
        self.assertEqual(cat, experiment.load_catalogue(), 'the engine reads the same file')
        links = {m['id']: (m['experiment'], m['experiment_arm']) for m in data['methods'] if 'experiment' in m}
        self.assertEqual(links, {'failure_model': ('consecutive', 'ours'), 'retry_backoff': ('fixed-backoff', 'ours'), 'flap_model': ('flap-halflife', 'scientific'),
                                 'reserve_probe': ('reserve-probe-60', 'scientific'), 'heartbeat_quorum': ('heartbeat-quorum', 'scientific'),
                                 'parallel_recheck': ('parallel-recheck', 'scientific'),
                                 # R8 (alpha12): the further methods with an on-router experiment
                                 'primary_stable': ('primary-stable-30', 'ours'), 'return_policy': ('return-hold-reserve', 'scientific'),
                                 'probe_spread': ('probe-spread-off', 'ours'), 'cusum_trigger': ('cusum-trigger', 'scientific'),
                                 'rtt_watch': ('rtt-watch', 'scientific')})
        bad = copy.deepcopy(cat)
        next(m for m in bad[X.KEY]['methods'] if m['id'] == 'reserve_probe')['arms']['scientific']['value'] = {'reserve_probe_interval': 20}
        with self.assertRaises(X.SchemaError):X.validate(bad[X.KEY], bad)
        bad = copy.deepcopy(cat);bad[X.KEY]['methods'][0]['experiment'] = 'nope'
        with self.assertRaises(X.SchemaError):X.validate(bad[X.KEY], bad)

    def test_seeded_methods_and_their_options(self):
        data = X.load_source()
        ids = [m['id'] for m in data['methods']]
        for need in ('failure_model', 'primary_stable', 'rescue_stable', 'return_policy', 'flap_model', 'retry_backoff', 'probe_spread',
                     'reserve_probe', 'heartbeat_quorum', 'parallel_recheck', 'slider_fast', 'slider_turbo', 'advisor_mode', 'cusum_trigger',
                     'rtt_watch', 'server_pick_model', 'flow_reset'):
            self.assertIn(need, ids)
        self.assertTrue(any(m['status'] == 'rejected' for m in data['methods']), 'a rejected method shows the greyed form')
        by = {m['id']: m for m in data['methods']}
        # the product defaults (inventory.lua) are the default arm of each method
        defaults = {'failure_model': 'hmm', 'recovery_primary_stable': 120, 'recovery_rescue_stable': 10, 'recovery_return_policy': 'healthy_primary',
                    'recovery_flap_model': 'double', 'retry_backoff': 'fibonacci', 'probe_spread': True, 'reserve_probe_interval': 0,
                    'heartbeat_quorum': False, 'parallel_recheck': False, 'slider_fast': False, 'slider_turbo': False, 'advisor_mode': 'advice',
                    'cusum_trigger': False, 'rtt_watch': False, 'server_pick_model': 'simple', 'flow_reset': True}
        for m in data['methods']:
            for k, v in m['arms'][m['default_arm']]['value'].items():
                self.assertEqual(defaults[k], v, m['id']+': default arm is the product default')
        # turbo needs the typed consent: never saved from this list
        self.assertEqual(by['slider_turbo']['save']['rpc'], 'none')
        self.assertEqual(by['flow_reset']['save']['rpc'], 'none')

    def test_backend_accepts_every_arm_through_the_named_rpc(self):
        import recovery_settings, setup_config, advisor
        self.assertEqual(set(X.DETECTOR_STOP), set(setup_config.DETECTOR_STOP))
        self.assertTrue(set(X.RPC_OPTIONS['setup_detector']) <= set(setup_config.DETECTOR_BOOL)|set(setup_config.DETECTOR_ENUM)|set(setup_config.DETECTOR_INT))
        base = {'failures': 3, 'successes': 2, 'cooldown': 60, 'min_dwell': 60, 'return_policy': 'healthy_primary', 'primary_successes': 2, 'primary_stable': 120}
        for m in X.load_source()['methods']:
            rpc = m['save']['rpc']
            for arm in X.ARMS:
                value = m['arms'][arm]['value']
                if rpc == 'setup_recovery':
                    args = dict(base);args.update({(k if k == 'failure_model' else k[len('recovery_'):]): v for k, v in value.items()})
                    main = recovery_settings.payload(args)['main']
                    for k, v in value.items():
                        self.assertEqual(main[k], X.uci_text(v), m['id'])
                elif rpc == 'setup_detector':
                    self.assertEqual(setup_config.detector_payload(dict(value))['main'], {k: X.uci_text(v) for k, v in value.items()}, m['id'])
                    self.assertEqual(m['save']['stop'], bool(set(value) & set(setup_config.DETECTOR_STOP)), m['id'])
                elif rpc == 'setup_response':
                    main = setup_config.response_payload(dict({'metric': 'icmp-1.1.1.1'}, **value))['main']
                    for k, v in value.items():
                        self.assertEqual(main[k], X.uci_text(v), m['id'])
                elif rpc == 'advisor_settings':
                    for k, v in value.items():
                        if k == 'advisor_mode':
                            self.assertIn(v, advisor.MODES, m['id'])
                        else:
                            self.assertIs(type(v), bool, m['id'])
            if rpc == 'setup_recovery':
                self.assertTrue(m['save']['stop'], m['id']+': setup_recovery always needs Auto off (configuration_guard)')
            if rpc in ('setup_response', 'advisor_settings'):
                self.assertFalse(m['save']['stop'], m['id'])

    def test_every_saved_option_is_read_back_by_the_inventory(self):
        inventory = (LIB/'inventory.lua').read_text(encoding='utf-8')
        save = (LIB/'setup_save.lua').read_text(encoding='utf-8')
        for m in X.load_source()['methods']:
            if m['save']['rpc'] == 'none':
                continue
            for k in m['arms']['ours']['value']:
                self.assertIn('main.'+k+'=', inventory, k)
                self.assertIn(k+'=true', save, k+' is allow-listed in the single UCI writer')

    def test_schema_refuses_broken_data(self):
        good = source()
        def broken(fn):
            d = copy.deepcopy(good);fn(d);return d
        cases = {
            'top keys': lambda d: d.update(schema=2),
            'dup id': lambda d: d['methods'].append(copy.deepcopy(d['methods'][0])),
            'status': lambda d: d['methods'][0].update(status='maybe'),
            'shown missing': lambda d: d['methods'][0].pop('shown'),
            'shown enum': lambda d: d['methods'][0].update(shown='open'),
            'rejected shown used': lambda d: next(m for m in d['methods'] if m['status'] == 'rejected').update(shown='used'),
            'en cyrillic': lambda d: d['methods'][0]['title'].update(en='Детектор'),
            'ru missing': lambda d: d['methods'][0]['title'].update(ru='Detector'),
            'rpc option': lambda d: d['methods'][0]['arms']['ours']['value'].update(telegram_token='x'),
            'value domain': lambda d: d['methods'][0]['arms']['ours']['value'].update(failure_model='bayes'),
            'stop rule': lambda d: d['methods'][0]['save'].update(stop=False),
            'rejected saves': lambda d: next(m for m in d['methods'] if m['status'] == 'rejected')['save'].update(rpc='setup_detector'),
            'same arms': lambda d: d['methods'][0]['arms']['scientific'].update(value={'failure_model': 'consecutive'}),
            'ci order': lambda d: d['methods'][0]['metrics'][1]['simulation']['scientific'].update(ci=[2, 1]),
            'unknown run': lambda d: d['methods'][0]['metrics'][0]['router'].update(run='nope-run'),
            'agreement': lambda d: d['methods'][0]['metrics'][0].update(agreement='disagree'),
            'unit': lambda d: d['methods'][0]['metrics'][0].update(unit='parsecs'),
            'no card': lambda d: d['methods'][0].pop('card'),
            'unknown card': lambda d: d['methods'][0].update(card='nope'),
            'card twice': lambda d: d['methods'][1].update(card=d['methods'][0]['card']),
            'card without science': lambda d: d['cards'][0].pop('science'),
            'card en cyrillic': lambda d: d['cards'][0]['name'].update(en='Метод'),
            'linked card own changes': lambda d: next(c for c in d['cards'] if c['id'] == d['methods'][0]['card']).update(changes={'en': 'x', 'ru': 'х'}),
            'option twice': lambda d: d['methods'][1]['arms']['ours']['value'].update(failure_model='hmm') or d['methods'][1]['arms']['scientific']['value'].update(failure_model='hmm'),
        }
        for name, fn in cases.items():
            with self.assertRaises(X.SchemaError, msg=name):
                X.validate(broken(fn))
        X.validate(copy.deepcopy(good))
        cat = json.loads(X.SOURCE.read_text(encoding='utf-8'))
        bad = copy.deepcopy(cat);next(c for c in bad[X.KEY]['cards'] if c['experiments'])['experiments'].pop()
        with self.assertRaises(X.SchemaError, msg='catalogue experiment without a science card'):X.validate(bad[X.KEY], bad)


class Agreement(unittest.TestCase):
    def metric(self, so, ss, ro, rs, sim_ci=None):
        m = lambda v, ci=None: None if v is None else dict({'value': v}, **({'ci': ci, 'interval': 'ci95'} if ci else {}))
        return {'simulation': {'ours': m(so), 'scientific': m(ss, sim_ci)}, 'router': None if ro is None and rs is None else {'run': 'r', 'ours': m(ro), 'scientific': m(rs)}}

    def test_rule(self):
        A = X.agreement
        self.assertEqual(A(self.metric(20, 24, None, None), 'experimental'), 'pending')
        self.assertEqual(A(self.metric(20, 24, None, None), 'rejected'), 'n/a')
        self.assertEqual(A(self.metric(20, 24, 21, 25), 'experimental'), 'agree')          # both within +-20 %, same direction
        self.assertEqual(A(self.metric(20, 24, 21, 15), 'experimental'), 'partial')        # ours fits, scientific not, direction flipped
        self.assertEqual(A(self.metric(20, 24, 40, 10), 'experimental'), 'disagree')
        self.assertEqual(A(self.metric(20, None, 21, None), 'experimental'), 'agree')      # one arm, level only
        self.assertEqual(A(self.metric(None, None, 21, None), 'experimental'), 'n/a')
        self.assertEqual(A(self.metric(10, 10, 6, 14), "experimental"), "disagree")        # both levels off, and a difference the sim did not predict
        self.assertEqual(A(self.metric(10, 10, 10, 12), "experimental"), "partial")         # levels fit, but the router shows a difference the sim did not
        self.assertEqual(A(self.metric(0, 1.9, 0, 0.5, sim_ci=[0.1, 3.0]), 'experimental'), 'agree')


class Intervals(unittest.TestCase):
    def test_wilson(self):
        lo, hi = X.wilson(1, 300)
        self.assertAlmostEqual(lo, 0.0589, places=3);self.assertAlmostEqual(hi, 1.8637, places=3)
        self.assertEqual(X.wilson(0, 10)[0], 0.0)
        self.assertAlmostEqual(X.wilson(10, 10)[1], 100.0)
        for bad in ((1, 0), (-1, 3), (4, 3), (1.0, 3)):
            with self.assertRaises(ValueError):X.wilson(*bad)

    def test_poisson_garwood(self):
        lo, hi = X.poisson_rate(0, 1.0);self.assertEqual(lo, 0.0);self.assertAlmostEqual(hi, 3.6889, places=3)
        lo, hi = X.poisson_rate(5, 1.0);self.assertAlmostEqual(lo, 1.6235, places=3);self.assertAlmostEqual(hi, 11.6683, places=3)
        lo, hi = X.poisson_rate(2, 0.5);self.assertAlmostEqual(lo, 0.2422*2, places=3);self.assertAlmostEqual(hi, 7.2247*2, places=3)

    def test_median_order_statistics(self):
        self.assertEqual(X.median_interval([19, 28, 18]), (19, [18, 28], 'range'))
        med, ci, kind = X.median_interval(list(range(1, 11)))
        self.assertEqual((med, kind), (5.5, 'median-order95'));self.assertEqual(ci, [2, 9])
        with self.assertRaises(ValueError):X.median_interval([])


class NightImport(unittest.TestCase):
    """scripts/update-experiments.py: the night report (router/tests/fixtures/night-results.example.json shows the format)."""
    def report(self):
        return json.loads((HERE/'fixtures/night-results.example.json').read_text(encoding='utf-8'))

    def test_example_imports_with_computed_intervals(self):
        import experiments_night as N
        data = X.load_source()
        cat = X.load_catalogue()[0]
        new, lines = N.apply_night_report(data, self.report(), cat)
        X.validate(new, cat)
        self.assertEqual(new['updated'], '2026-11-08');self.assertIn('example-not-a-measurement', new['runs'])
        fm = {x['id']: x for x in next(m for m in new['methods'] if m['id'] == 'failure_model')['metrics']}
        r = fm['on_reserve_s']['router']
        self.assertEqual((r['ours']['value'], r['ours']['interval'], r['ours']['n']), (20.0, 'median-order95', 8))
        self.assertEqual(r['ours']['ci'], [18, 22]);self.assertEqual(r['scientific']['value'], 24.5)
        self.assertEqual(r['note']['en'], '4 cuts of 40 s per arm')
        self.assertEqual(fm['on_reserve_s']['agreement'], 'agree')        # 20 vs 20.1+-20 %, 24.5 vs 24.7+-20 %, same direction
        u = fm['unneeded_20s_pct']['router']
        self.assertEqual((u['ours']['value'], u['ours']['interval']), (100.0, 'wilson95'))
        self.assertAlmostEqual(u['ours']['ci'][0], 60.9666, places=3);self.assertEqual(u['scientific']['value'], 0.0)
        f = fm['false_leave_day']['router']['ours']
        self.assertEqual((f['value'], f['interval'], f['exposure']), (0.0, 'poisson95', 0.25));self.assertAlmostEqual(f['ci'][1], 3.6889*4, places=2)
        self.assertEqual(fm['cpu_pct']['router']['ours']['interval'], 'reported');self.assertEqual(fm['cpu_pct']['agreement'], 'n/a')
        self.assertEqual(fm['cost_j_day']['router'], None, 'metrics without a measurement stay as they were')
        self.assertEqual([h['run'] for h in fm['on_reserve_s']['history']], ['mt3000-alpha8-2026-11-07'], 'the earlier measurement is kept')
        self.assertEqual(fm['on_reserve_s']['history'][0]['scientific']['ci'], [23, 33])
        q = next(m for m in new['methods'] if m['id'] == 'heartbeat_quorum')['metrics'][0]['router']
        self.assertIsNone(q['ours']);self.assertEqual(q['scientific']['value'], 2.0)
        rb = next(m for m in new['methods'] if m['id'] == 'retry_backoff')
        self.assertTrue(all(x['router'] is None for x in rb['metrics']), 'a failed block imports nothing')
        self.assertTrue(any('retry_backoff: block failed' in line for line in lines))
        self.assertTrue(any(line.startswith('failure_model.on_reserve_s: agree · ours better on the router (earlier run mt3000-alpha8-2026-11-07 kept in history)') for line in lines), lines)
        self.assertEqual([m['status'] for m in new['methods']], [m['status'] for m in data['methods']], 'statuses stay the owner decision')
        for path, text in X.outputs(new, dict(cat, **{X.KEY: new})).items():
            self.assertTrue(text)  # the docs and the Help topic render the imported numbers
        self.assertIn('example-not-a-measurement', X.docs_markdown(new, 'en', cat))
        self.assertEqual(json.loads(X.source_text(new))[X.KEY], new, 'the import writes only experimental_settings')

    def test_refusals(self):
        import experiments_night as N
        cat, data = X.load_catalogue()
        def bad(fn):
            r = self.report();fn(r)
            with self.assertRaises(X.SchemaError):N.apply_night_report(data, r, cat)
        bad(lambda r: r.update(schema='other/1'))
        bad(lambda r: r.pop('run_id'))
        bad(lambda r: r['methods'][0]['arms']['ours'].update(uci={'failure_model': 'hmm-fast'}))   # measured other settings
        bad(lambda r: r['methods'][0]['metrics'].append({'id': 'on_reserve_s', 'arm': 'ours', 'samples': [1]}))  # duplicate
        bad(lambda r: r['methods'][0]['metrics'].append({'id': 'nope', 'arm': 'ours', 'value': 1}))
        bad(lambda r: r['methods'][0]['metrics'].append({'id': 'on_reserve_s', 'arm': 'ours', 'successes': 1, 'trials': 2}) or r['methods'][0]['metrics'].pop(0))  # % only
        bad(lambda r: r['methods'][1]['metrics'][0].update(exposure_unit='hour'))   # /day metric with an hourly exposure
        bad(lambda r: r['methods'].append({'id': 'golden_phases', 'arms': {}}))     # rejected: nothing to measure
        bad(lambda r: r['methods'].append({'id': 'nope'}))
        bad(lambda r: r['methods'][1]['metrics'].append({'id': 'false_susp_day', 'arm': 'ours', 'value': 1}))  # an arm without its settings
        self.assertEqual(X.load_source(), data, 'the source file is untouched')


if __name__ == '__main__':
    unittest.main()
