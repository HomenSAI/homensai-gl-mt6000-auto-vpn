# HomenS.AI Auto VPN · © 2026 Serhii Khomenko · https://homensai.com/ · https://github.com/HomenSAI
"""a12-71 (MISC-71 item 4): the experiment Telegram text names EVERY method of a multi-method shadow experiment
(fix/a12-70-provider 8fee5c39: spec 'methods', state 'extra', extra_view()), and one line per extra method with its own
advantage. The adapter (experiment.method_names / extra_lines) works on a base without the multi-method runner too:
there the names come from spec 'methods' and the per-method lines are simply absent."""
import sys
import unittest
from unittest import mock
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'files/usr/lib/homensai-vpn'))
sys.path.insert(0, str(HERE))
import experiment as X  # noqa: E402
from test_experiment import BASE_SETTINGS, CAT, T0  # noqa: E402

REP = {'metrics': {'delay': {'adv': 10.0, 'lo': 1.0, 'hi': 19.0}}, 'primary': 'delay', 'recommend': 'wait'}


def single(method='hmm-fast'):
    return X.new_state('f' * 32, {'method': method}, X.arms(CAT, {'method': method}, BASE_SETTINGS), CAT, 86400, 3600, 3600, False, T0, BASE_SETTINGS)


class MethodNames(unittest.TestCase):
    def test_single_method_unchanged(self):
        st = single()
        self.assertEqual(X.method_names(st), ['hmm-fast'])
        text = X.telegram_text(st, REP, T0 + 3600, CAT)
        self.assertIn('experiment: hmm-fast', text);self.assertNotIn('Methods (', text);self.assertNotIn('Методы (', text)

    def test_multi_method_spec_names_all(self):
        st = single();st['spec'] = {'method': 'hmm-fast', 'methods': ['hmm-fast', 'consecutive', 'hmm-or-2']}
        self.assertEqual(X.method_names(st), ['hmm-fast', 'consecutive', 'hmm-or-2'])
        text = X.telegram_text(st, REP, T0 + 3600, CAT)
        self.assertIn('experiment: hmm-fast + consecutive + hmm-or-2', text)
        self.assertIn('Methods (the same probes; above: the first one, hmm-fast): hmm-fast, consecutive, hmm-or-2', text)
        self.assertIn('Методы (одни и те же пробы, выше — по первому, hmm-fast): hmm-fast, consecutive, hmm-or-2', text)

    def test_curve_experiment_has_no_method(self):
        self.assertEqual(X.method_names({'spec': {'curve': 0.5}}), [])

    def test_extra_lines_with_a_multi_method_runner(self):
        st = single();st['spec'] = {'method': 'hmm-fast', 'methods': ['hmm-fast', 'consecutive']}
        st['extra'] = [{'method': 'consecutive', 'buckets': []}]
        seen = []

        def view(state, e):
            seen.append(e['method']);return state
        with mock.patch.object(X, 'extra_view', view, create=True):text = X.telegram_text(st, X.report(st, T0 + 3600), T0 + 3600, CAT)
        self.assertEqual(seen, ['consecutive', 'consecutive'])  # RU and EN blocks
        self.assertIn('· consecutive: ', text);self.assertIn(' — advantage: ', text);self.assertIn(' — преимущество: ', text)

    def test_extra_lines_absent_without_the_runner(self):
        st = single();st['extra'] = [{'method': 'consecutive', 'buckets': []}]
        with mock.patch.object(X, 'extra_view', None, create=True):self.assertEqual(X.extra_lines(st, T0, CAT, True), [])

    def test_a_broken_extra_never_breaks_the_message(self):
        st = single();st['spec'] = {'method': 'hmm-fast', 'methods': ['hmm-fast', 'consecutive']};st['extra'] = [{'method': 'consecutive'}]

        def view(state, e):
            raise KeyError('buckets')
        with mock.patch.object(X, 'extra_view', view, create=True):text = X.telegram_text(st, REP, T0 + 3600, CAT)
        self.assertIn('· consecutive: no data', text);self.assertIn('· consecutive: нет данных', text)


if __name__ == '__main__':
    unittest.main()
