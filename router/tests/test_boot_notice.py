# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""ROADMAP 21 (owner decision 09.11.2026): ONE Telegram notice "Auto did not resume" per give-up episode.

The boot resume only RECORDS the episode (boot_resume: a hex32 `notice` id in the RAM row boot-resume.json, made when the
hour is over, kept by the slow 10-min retries, gone after RUNNING / RESUMED / SKIPPED); the Telegram sender TELLS it
(telegram_report.boot_notice) once, only while Telegram is on, with the owner's Stop re-checked right before the send.
The cases of the sender are shared with the Lua twin: tests/boot_notice_cases.json, tests/lua/test_boot_notice.lua.
Fake sender only: no network, no real token."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'files/usr/lib/homensai-vpn'))
sys.path.insert(0, str(HERE))
import agent  # noqa: E402
import auto_control  # noqa: E402
import boot_resume as br  # noqa: E402
import telegram_report as tr  # noqa: E402
import test_boot_resume as tbr  # noqa: E402  (module import: its TestCases are not collected here)

CASES = json.loads((HERE / 'boot_notice_cases.json').read_text(encoding='utf-8'))
A = CASES['ids']['A']
NOW = 5000.0
CONFIG = {'telegram_enabled': '1', 'telegram_chat': '-100123', 'telegram_token': '123456:SYNTHETICtokenNOTREAL'}


def none(value):
    return 'none' if value is None else value


class SharedCases(unittest.TestCase):
    def test_key(self):
        for case in CASES['key']:
            with self.subTest(case=case['name']):
                self.assertEqual(none(tr.boot_notice_key(case['row'])), case['expect'])

    def test_text_is_byte_identical_in_both_runtimes(self):
        for case in CASES['text']:
            with self.subTest(case=case['name']):
                lang = case['lang'] if case['lang'] in ('en', 'ru') else None
                self.assertEqual(tr.boot_notice_text(case['code'], lang), case['expect'])

    def test_text_carries_only_the_code_word(self):
        text = tr.boot_notice_text('AUTH-FAILED', None)
        for secret in ('123456', 'SYNTHETIC', 'token', '-100123'):
            self.assertNotIn(secret, text)


class Sender(unittest.TestCase):
    """telegram_report.boot_notice on RAM files in a temporary RUNTIME / PERSIST."""
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.runtime = Path(temp.name) / 'run'
        self.persist = Path(temp.name) / 'etc'
        self.runtime.mkdir()
        self.persist.mkdir()
        for module in (agent, auto_control):
            patcher = patch.object(module, 'RUNTIME', self.runtime)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = patch.object(agent, 'PERSIST', self.persist)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.sent = []
        self.mode = ['ok']
        self.lang = ['en']

        def send(config, text):
            mode = self.mode[0]
            if mode == 'known':
                raise tr.DeliveryError('TELEGRAM-DNS')
            if mode == 'uncertain':
                raise tr.DeliveryError('TELEGRAM-TIMEOUT', True)
            if mode == 'other':
                raise RuntimeError('boom')
            self.sent.append(text)
        for target, value in ((tr, 'send_message'), ):
            patcher = patch.object(target, value, side_effect=send)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = patch.object(tr, 'option', side_effect=lambda name: self.lang[0] if name == 'appearance_language' else '')
        patcher.start()
        self.addCleanup(patcher.stop)

    def told(self):
        path = self.runtime / tr.BOOT_NOTICE_FILE
        return json.loads(path.read_text())['key'] if path.exists() else 'none'

    def snapshot(self):
        """Everything the sender must never change: the marker, the stop latch and the resume row."""
        names = ('auto-resume.json', 'native-stop.json')
        out = {n: (self.persist / n).read_bytes() if (self.persist / n).exists() else None for n in names}
        out['row'] = (self.runtime / tr.BOOT_STATE).read_bytes() if (self.runtime / tr.BOOT_STATE).exists() else None
        return out

    def put_row(self, row):
        path = self.runtime / tr.BOOT_STATE
        if row == 'garbage':
            path.write_text('{not json')
        else:
            path.write_text(json.dumps(row))

    def test_shared_sender_cases(self):
        texts = {c['name']: c['expect'] for c in CASES['text']}
        for case in CASES['sender']:
            with self.subTest(case=case['name']):
                self.setUp()
                self.lang[0] = case['lang']
                if case['marker'] == 'garbage':
                    (self.persist / br.MARKER).write_text('{not json')
                elif case['marker'] != 'none':
                    br.remember(self.persist, now=case['marker'])
                state = {}
                for index, step in enumerate(case['steps']):
                    label = '%s step %d' % (case['name'], index)
                    if step.get('reboot'):  # a power cut: every RAM file is gone
                        for path in self.runtime.iterdir():
                            if path.is_file():
                                path.unlink()
                    if 'row' in step:
                        self.put_row(step['row'])
                    if 'latch' in step:
                        agent.atomic_json(self.persist / 'native-stop.json', {'requested': float(step['latch']), 'trial': None})
                    self.mode[0] = step['send']
                    before = self.snapshot()
                    if step.get('write_fails'):
                        with patch('agent.atomic_json', side_effect=OSError('read-only')):
                            state = tr.boot_notice(CONFIG, state, NOW)
                    else:
                        state = tr.boot_notice(CONFIG, state, NOW)
                    expect = step['expect']
                    self.assertEqual(len(self.sent), expect['sent'], label)
                    self.assertEqual(self.told(), expect['told'], label)
                    self.assertEqual(state.get('last_code', 'none'), expect['last_code'], label)
                    if step.get('attempt'):
                        self.assertEqual(state.get('attempt'), NOW, label)
                    if 'known' in step:
                        self.assertEqual(state.get('known_failures', 0), step['known'], label)
                        self.assertEqual(state.get('unknown_deliveries', 0), step['unknown'], label)
                    if 'text' in step:
                        wanted = texts.get(step['text'])
                        if wanted is None:
                            wanted = tr.boot_notice_text(json.loads((self.runtime / tr.BOOT_STATE).read_text())['code'], step['text'])
                        self.assertEqual(self.sent[-1], wanted, label)
                    after = self.snapshot()
                    self.assertEqual(after['auto-resume.json'], before['auto-resume.json'], label + ': marker untouched')
                    self.assertEqual(after['native-stop.json'], before['native-stop.json'], label + ': stop latch untouched')
                    self.assertEqual(after['row'], before['row'], label + ': resume row untouched')

    def test_no_secret_in_the_message_or_the_told_file(self):
        br.remember(self.persist, now=500)
        self.put_row({'state': 'FAILED', 'trigger': 'boot', 'code': 'AUTH-FAILED', 'notice': A})
        tr.boot_notice(CONFIG, {}, NOW)
        blob = self.sent[0] + (self.runtime / tr.BOOT_NOTICE_FILE).read_text()
        for secret in ('123456:', 'SYNTHETIC', '-100123'):
            self.assertNotIn(secret, blob)

    def test_the_owner_stop_during_the_send_round_is_checked_inside_the_lock(self):
        """The Stop is read again right before the send (not only at the start of the round)."""
        br.remember(self.persist, now=500)
        self.put_row({'state': 'FAILED', 'trigger': 'boot', 'code': 'AUTH-FAILED', 'notice': A})
        real = br.wanted
        calls = []

        def spy(persist=None):
            calls.append(1)
            agent.atomic_json(self.persist / 'native-stop.json', {'requested': 900.0, 'trial': None})  # the Stop lands just before
            return real(persist)
        with patch.object(br, 'wanted', side_effect=spy):
            tr.boot_notice(CONFIG, {}, NOW)
        self.assertEqual(calls, [1])
        self.assertEqual(self.sent, [])

    def test_a_broken_language_option_is_both_languages(self):
        br.remember(self.persist, now=500)
        self.put_row({'state': 'FAILED', 'trigger': 'boot', 'code': 'AUTH-FAILED', 'notice': A})
        self.lang[0] = 'EN; rm -rf /'
        tr.boot_notice(CONFIG, {}, NOW)
        self.assertIn('\n\nHomenSAI Auto VPN: Auto не вернулся', self.sent[0])

    def test_deliver_runs_the_notice_only_when_telegram_is_on(self):
        """The call site: deliver() asks boot_notice only after the Telegram gate (enabled, valid chat and token)."""
        import inspect
        source = inspect.getsource(tr.deliver)
        self.assertLess(source.index("config.get('telegram_enabled')!='1'"), source.index('boot_notice(config,state,now)'))
        # a12-103: and only while Auto advice fits the mode (GL mode, Auto not retired)
        self.assertIn("if state.get('attempt')!=now and auto_advice(facts):state=boot_notice(config,state,now)", source)


class Episode(unittest.TestCase):
    """boot_resume._resume: the episode id (the Lua twin: tests/lua/test_boot_notice.lua)."""
    setUp = tbr.BootResume.setUp
    failing = tbr.BootResume.failing
    run_failing = tbr.BootResume.run_failing
    state = tbr.BootResume.state
    begun = tbr.BootResume.begun  # P5: the proof of a begun pair session (the merged boot resume needs it for RESUMED)

    def spy(self):
        rows = []
        real = br._publish

        def publish(runtime, state, code, attempts, trigger='boot', supervisor=None, notice=None):
            rows.append((state, notice))
            return real(runtime, state, code, attempts, trigger, supervisor, notice)
        patcher = patch.object(br, '_publish', side_effect=publish)
        patcher.start()
        self.addCleanup(patcher.stop)
        return rows

    def count_ids(self):
        made = []
        real = br.new_id
        patcher = patch.object(br, 'new_id', side_effect=lambda: made.append(real()) or made[-1])
        patcher.start()
        self.addCleanup(patcher.stop)
        return made

    def test_one_id_for_the_whole_episode_none_before_the_hour_gone_after_the_owner_stop(self):
        rows = self.spy()
        made = self.count_ids()
        result, _, states, _ = self.run_failing(lambda now: True, stop_at=br.HOUR + 3 * br.SLOW_EVERY, slow=True)
        self.assertEqual(result, 'SKIPPED')
        self.assertEqual(len(made), 1, 'one id per episode, not one per slow retry')
        failed = [notice for state, notice in rows if state == 'FAILED']
        self.assertGreaterEqual(len(failed), 3)
        self.assertEqual(set(failed), {made[0]})
        self.assertTrue(all(notice is None for state, notice in rows if state == 'WAITING'))
        first_failed = next(i for i, (state, _) in enumerate(rows) if state == 'FAILED')
        self.assertTrue(all(notice is None for _, notice in rows[:first_failed]), 'no id before the hour is over')
        self.assertNotIn('notice', self.state(), 'the owner Stop ends the episode')
        self.assertEqual(self.state()['code'], 'AUTO-RESUME-STOPPED')

    def test_the_slow_retries_that_start_and_fail_again_keep_the_same_id(self):
        made = self.count_ids()
        rows = self.spy()
        self.run_failing(lambda now: True, stop_at=br.HOUR + 4 * br.SLOW_EVERY, slow=True)
        self.assertEqual(len(made), 1)
        self.assertGreaterEqual(len([1 for state, notice in rows if state == 'RESUMED' and notice == made[0]]), 1,
                                'the accepted slow Start publishes RESUMED inside the episode, still the same id')

    def test_the_resume_after_the_give_up_ends_the_episode(self):
        made = self.count_ids()
        result, _, _, _ = self.run_failing(lambda now: now < br.HOUR + 700, slow=True)
        self.assertEqual(result, 'RESUMED')
        self.assertEqual(len(made), 1)
        self.assertNotIn('notice', self.state())

    def test_no_episode_without_slow_mode_or_before_the_hour(self):
        made = self.count_ids()
        result, _, _, _ = self.run_failing(lambda now: True)  # run(): FAILED at the hour, no slow retries
        self.assertEqual(result, 'FAILED')
        self.assertEqual(made, [])
        self.assertNotIn('notice', self.state())

    def test_a_final_code_before_the_hour_is_no_give_up(self):
        made = self.count_ids()
        br.remember(self.persist, now=500)
        self.replies = [{'accepted': False, 'blockers': ['JOURNAL-INTEGRITY-FAILED']}]
        self.assertEqual(br.run(self.runtime, self.persist, sleep=lambda s: None, uptime=60), 'FAILED')
        self.assertEqual(made, [])
        self.assertNotIn('notice', self.state())

    def test_a_supervisor_restart_resume_never_makes_an_id(self):
        made = self.count_ids()
        br.remember(self.persist, now=500)
        self.replies = [{'accepted': False, 'blockers': ['TRANSACTION-IN-PROGRESS']}]
        clock = [0.0]

        def sleep(seconds):
            clock[0] += seconds
        result = br._resume(self.runtime, self.persist, sleep, lambda: clock[0], br.WINDOW, 'supervisor-restart', False)[0]
        self.assertEqual(result, 'FAILED')
        self.assertEqual(made, [])
        self.assertNotIn('notice', self.state())

    def test_an_id_that_cannot_be_made_never_breaks_the_resume(self):
        with patch.object(br, 'new_id', side_effect=OSError('no entropy')):
            result, _, states, _ = self.run_failing(lambda now: True, stop_at=br.HOUR + 2 * br.SLOW_EVERY, slow=True)
        self.assertEqual(result, 'SKIPPED')
        self.assertIn('FAILED', [st for _, st in states])
        self.assertNotIn('notice', self.state())
        for bad in ('xyz', 'A' * 32, 5, None):
            (self.runtime / br.STATE).unlink()
            (self.persist / 'native-stop.json').unlink()  # else the next Start stamp stands above the next Stop
            with patch.object(br, 'new_id', return_value=bad):
                self.run_failing(lambda now: True, stop_at=br.HOUR + 2 * br.SLOW_EVERY, slow=True)
            self.assertNotIn('notice', self.state(), repr(bad))

    def test_the_old_rows_stay_byte_identical(self):
        br.remember(self.persist, now=500)
        self.assertEqual(br.run(self.runtime, self.persist, sleep=lambda s: None, uptime=60), 'RESUMED')
        self.assertEqual(sorted(self.state()), ['attempts', 'code', 'state', 'supervisor', 'time', 'trigger'])


class Together(unittest.TestCase):
    """P5 + ROADMAP 21 together (alpha12-2 integration, 09/10.11.2026): boot_resume._resume (boot thread) and
    telegram_report.boot_notice on the same RAM / flash files. The notice is made only by give_up(): also when the hour ends
    with the last Start of the hour failing (P5 path: a failed Start settled after the window -> give_up) or still on without
    proof (AUTO-RESUME-UNCONFIRMED); it is told once per episode, never on the 10-min retries; the owner's Stop, a final
    RESUMED (proof) and an owner Start that runs end it; a new boot is a new episode. Lua twin: tests/lua/test_boot_notice.lua."""
    setUp_resume = tbr.BootResume.setUp
    state = tbr.BootResume.state
    begun = tbr.BootResume.begun

    def setUp(self):
        self.setUp_resume()
        self.sent = []
        self.lang = ['en']
        for target, name, effect in ((tr, 'send_message', lambda config, text: self.sent.append(text)),
                                     (tr, 'option', lambda name: self.lang[0] if name == 'appearance_language' else '')):
            patcher = patch.object(target, name, side_effect=effect)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.made = []
        patcher = patch.object(br, 'new_id', side_effect=lambda: self.made.append('%032x' % (0xabc000 + len(self.made) + 1)) or self.made[-1])
        patcher.start()
        self.addCleanup(patcher.stop)

        def start(**kw):  # an accepted Start whose pair session has not begun (no proof until the plan says 'prove')
            self.calls.append(kw)
            self.mode = {'mode': 'on', 'id': '%032x' % len(self.calls), 'revision': 'a' * 32}
            return {'accepted': True}
        patcher = patch.object(auto_control, 'start', side_effect=start)
        patcher.start()
        self.addCleanup(patcher.stop)

    def fail(self):
        self.mode = {'mode': 'off', 'failed_request_id': self.mode['id'], 'failure_code': 'VENDOR-WORKER-QUIET-UNVERIFIED',
                     'revision': 'a' * 32}

    def told(self):
        path = self.runtime / tr.BOOT_NOTICE_FILE
        return json.loads(path.read_text())['key'] if path.exists() else 'none'

    def row(self):
        return json.loads((self.runtime / br.STATE).read_text())

    def boot(self, plan, events=None):
        """One boot: _resume in the boot thread; every sleep advances the clock, applies plan(now, age of the Start) ->
        'fail' | 'prove' | 'stop' | None and runs one Telegram round. -> (result, trace of (now, sent, row))."""
        clock = [0.0]
        accepted = [None, 0]
        trace = []
        tg = [{}]

        def sleep(seconds):
            clock[0] += seconds
            if len(self.calls) > accepted[1]:
                accepted[:] = [clock[0] - seconds, len(self.calls)]
            on = self.mode.get('mode') == 'on'
            action = plan(clock[0], clock[0] - accepted[0] if on and accepted[0] is not None else None)
            if action == 'fail' and on:
                self.fail()
            elif action == 'prove' and on:
                self.begun(self.mode['id'])
            elif action == 'stop':  # the owner's Stop: the latch and his own off row
                agent.atomic_json(self.persist / 'native-stop.json', {'requested': 900.0, 'trial': None})
                self.mode = {'mode': 'off', 'request_source': 'manual'}
            elif action == 'owner-start':
                self.calls.append({'owner': True})
                self.mode = {'mode': 'on', 'id': 'f' * 32, 'request_source': 'manual'}
                self.begun(self.mode['id'])
            tg[0] = tr.boot_notice(CONFIG, tg[0], NOW + clock[0])
            row = self.row() if (self.runtime / br.STATE).exists() else {}
            trace.append((clock[0], len(self.sent), row))
            if clock[0] > 20 * br.HOUR:
                raise AssertionError('the resume never ended')
        result = br._resume(self.runtime, self.persist, sleep, lambda: clock[0], br.HOUR, 'boot', True)[0]
        tr.boot_notice(CONFIG, tg[0], NOW + clock[0] + 1)  # the round after the last state
        return result, trace

    @staticmethod
    def first_failed(trace):
        return next(i for i, (_, _, row) in enumerate(trace) if row.get('state') == 'FAILED')

    def test_the_last_start_of_the_hour_failing_as_the_hour_ends_gives_up_once_told_once_stop_resets_new_boot_new_episode(self):
        br.remember(self.persist, now=500)
        end = br.HOUR + 4 * br.SLOW_EVERY

        def plan(now, age):
            if now >= end:
                return 'stop'                                    # the owner's Stop
            if now < br.HOUR - 200:
                return 'fail' if age is not None and age >= 20 else None  # an hour of failed Starts, no session ever begins
            if br.HOUR < now <= br.HOUR + 5:
                return 'fail'                                    # the Start accepted near the end fails as the hour ends
            if now > br.HOUR + 5:
                return 'fail' if age is not None and age >= 20 else None  # every slow retry fails again
            return None
        result, trace = self.boot(plan)
        self.assertEqual(result, 'SKIPPED')
        i = self.first_failed(trace)
        self.assertGreater(trace[i - 1][0], br.HOUR, 'the Start failed in the nap that crossed the end of the hour')
        self.assertLessEqual(trace[i - 1][0], br.HOUR + 5)
        self.assertEqual(trace[i - 1][2]['code'], 'AUTO-RESUME-STARTING', 'that Start was being watched (P5 path)')
        self.assertEqual(trace[i][2]['code'], 'VENDOR-WORKER-QUIET-UNVERIFIED', 'give_up() with the failure code of that Start')
        self.assertEqual(trace[i][2]['notice'], self.made[0])
        self.assertEqual(trace[i - 1][1], 0, 'nothing told during the hour')
        self.assertEqual(trace[i][1], 1, 'told in the round right after the give-up')
        self.assertIn('Last code: VENDOR-WORKER-QUIET-UNVERIFIED', self.sent[0])
        slow = [row for now, _, row in trace if br.HOUR + 10 < now < end and row.get('state') == 'FAILED']
        self.assertGreaterEqual(len(slow), 3)
        self.assertEqual({row['notice'] for row in slow}, {self.made[0]}, 'the 10-min retries keep the id')
        self.assertEqual(len(self.made), 1)
        self.assertEqual(len(self.sent), 1, 'never again on the 10-min retries')
        self.assertNotIn('notice', self.row(), 'the owner Stop ends the episode')
        self.assertEqual(self.told(), 'none', 'the told key is forgotten')
        # a power cut and a new boot with the owner's Auto on: RAM is gone, flash stays -> a new episode, told once again
        for path in self.runtime.iterdir():
            if path.is_file():
                path.unlink()
        br.remember(self.persist, now=1000)

        def plan2(now, age):
            if now < br.HOUR + br.SLOW_EVERY + 60:
                return 'fail' if age is not None and age >= 20 else None
            return 'prove'                                       # a later slow retry runs: the final RESUMED
        result, trace = self.boot(plan2)
        self.assertEqual(result, 'RESUMED')
        j = self.first_failed(trace)
        self.assertEqual(trace[j][2]['notice'], self.made[1])
        self.assertEqual(len(self.made), 2)
        self.assertEqual(len(self.sent), 2, 'the new episode is told once')
        self.assertNotIn('notice', self.row(), 'the final RESUMED ends the episode')
        self.assertEqual(self.told(), 'none')
        self.assertEqual(len(self.sent), 2, 'nothing is sent for the resume')

    def test_a_start_still_on_without_proof_when_the_hour_ends_gives_up_once_and_keeps_the_id_an_owner_start_ends_it(self):
        br.remember(self.persist, now=500)
        self.lang[0] = 'ru'
        owner = br.HOUR + 3 * br.SLOW_EVERY
        pressed = []

        def plan(now, age):
            if now < br.HOUR - 200:
                return 'fail' if age is not None and age >= 20 else None
            if br.HOUR + 300 <= now < br.HOUR + 305:
                return 'fail'                                    # the unconfirmed Start fails 5 min after the give-up
            if now >= owner and not pressed:
                pressed.append(now)
                return 'owner-start'                             # the owner presses Start himself; his session runs
            if now > br.HOUR + 305 and now < owner:
                return 'fail' if age is not None and age >= 20 else None
            return None
        result, trace = self.boot(plan)
        i = self.first_failed(trace)
        self.assertEqual(trace[i][2]['code'], 'AUTO-RESUME-UNCONFIRMED')
        self.assertEqual(trace[i][2]['notice'], self.made[0])
        self.assertEqual(trace[i][1], 1)
        self.assertIn('AUTO-RESUME-UNCONFIRMED', self.sent[0])
        self.assertIn('Auto не вернулся', self.sent[0])
        later = [row for now, _, row in trace if br.HOUR + 300 <= now < owner and row.get('code') == 'VENDOR-WORKER-QUIET-UNVERIFIED']
        self.assertTrue(later, 'the later failure is recorded')
        self.assertEqual({row['notice'] for row in later}, {self.made[0]}, 'its failure and the slow retries keep the id')
        self.assertEqual(len(self.made), 1)
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(result, 'RESUMED', 'the owner Start that runs ends the resume')
        self.assertNotIn('notice', self.row())
        self.assertEqual(self.told(), 'none')
        self.assertEqual(len(self.sent), 1)


class Dead(BaseException):
    """The process dies at this exact point (not an Exception: nothing in the code under test may swallow it)."""


class Kill(unittest.TestCase):
    """Super-tester gap 2 (10.11.2026): a kill at each point of give_up -> the row with the notice id written -> the sender
    reads the row -> the Stop is checked (wanted) -> send -> the told key is written. The told key is written only AFTER a
    confirmed send = at-least-once: after the restart the notice was sent at least once and at most twice, never lost once it
    is recorded, and never after the owner's Stop. Which process dies: the resume points (id, row) are in the monitor's boot
    thread; the sender points run in the delivery child, so only the child dies and the resume goes on. A restarted monitor
    finds boot-resume.json in RAM and only watches supervisor restarts: a monitor death before the FAILED row exists records no
    episode, so nothing is told (a finding, not a sender fault). Lua twin: tests/lua/test_boot_notice.lua."""
    setUp_resume = tbr.BootResume.setUp
    state = tbr.BootResume.state
    begun = tbr.BootResume.begun
    setUp = Together.setUp
    fail = Together.fail
    told = Together.told
    row = Together.row

    POINTS = ('id_made', 'row_write', 'row_written', 'row_read', 'wanted', 'before_send', 'sent_not_returned', 'told_write', 'told_written')
    RESUME_SIDE = {'id_made', 'row_write', 'row_written'}
    LEFT_BEFORE_DEATH = {'sent_not_returned': 1, 'told_write': 1, 'told_written': 1}
    EXPECT = {'id_made': 0, 'row_write': 0, 'row_written': 1, 'row_read': 1, 'wanted': 1, 'before_send': 1,
              'sent_not_returned': 2, 'told_write': 2, 'told_written': 1}

    def arm(self, point, stop):
        """Install the kill hooks; -> K (shared flags). The hooks only fire in the armed state, once."""
        K = {'armed': True, 'phase': None, 'after_stop': 0, 'killed': False, 'at_death': None}
        real_atomic, real_read, real_publish, real_wanted, orig_new_id = agent.atomic_json, agent.read_json, br._publish, br.wanted, br.new_id

        def die():
            K['armed'] = False
            K['killed'] = True
            K['at_death'] = len(self.sent)
            if stop:  # the owner's Stop lands now (the latch and his own off row)
                real_atomic(self.persist / 'native-stop.json', {'requested': 900.0, 'trial': None})
                self.mode = {'mode': 'off', 'request_source': 'manual'}
            raise Dead()

        def new_id():
            value = orig_new_id()
            if K['armed'] and point == 'id_made':
                die()
            return value

        def publish(runtime, state, code, attempts, trigger='boot', supervisor=None, notice=None):
            if K['armed'] and notice is not None and point == 'row_write':
                die()
            real_publish(runtime, state, code, attempts, trigger, supervisor, notice)
            if K['armed'] and notice is not None and point == 'row_written':
                die()

        def read_json(path, default=None):
            if K['phase'] == 'sender' and K['armed'] and point == 'row_read' and Path(path).name == br.STATE:
                die()
            return real_read(path, default)

        def wanted(persist=None):
            if K['phase'] == 'sender' and K['armed'] and point == 'wanted':
                die()
            return real_wanted(persist)

        def atomic_json(path, value, *args, **kwargs):
            told = K['phase'] == 'sender' and Path(path).name == tr.BOOT_NOTICE_FILE
            if K['armed'] and told and point == 'told_write':
                die()
            real_atomic(path, value, *args, **kwargs)
            if K['armed'] and told and point == 'told_written':
                die()

        def send(config, text):
            if K['armed'] and point == 'before_send':
                die()
            stopped = (self.persist / 'native-stop.json').exists()
            self.sent.append(text)
            if stopped:
                K['after_stop'] += 1  # a message that left while the owner's Stop was already recorded
            if K['armed'] and point == 'sent_not_returned':
                die()
        for target, name, effect in ((br, 'new_id', new_id), (br, '_publish', publish), (agent, 'read_json', read_json),
                                     (br, 'wanted', wanted), (agent, 'atomic_json', atomic_json), (tr, 'send_message', send)):
            patcher = patch.object(target, name, side_effect=effect)
            patcher.start()
            self.addCleanup(patcher.stop)
        return K

    def boot(self, K, plan, halt=False):
        """One boot of the resume in the boot thread, a Telegram round (a new child) at every sleep. -> (result or 'DEAD', clock)."""
        clock = [0.0]
        accepted = [None, 0]

        def sleep(seconds):
            clock[0] += seconds
            if len(self.calls) > accepted[1]:
                accepted[:] = [clock[0] - seconds, len(self.calls)]
            on = self.mode.get('mode') == 'on'
            action = plan(clock[0], clock[0] - accepted[0] if on and accepted[0] is not None else None)
            if action == 'fail' and on:
                self.fail()
            elif action == 'stop':
                self.before_stop = len(self.sent)
                agent.atomic_json(self.persist / 'native-stop.json', {'requested': 900.0, 'trial': None})
                self.mode = {'mode': 'off', 'request_source': 'manual'}
            self.child(K, clock[0])
            if halt and K['killed']:  # the whole box dies at the kill point (the power cut follows)
                raise Dead()
            if clock[0] > 20 * br.HOUR:
                raise AssertionError('the resume never ended')
        try:
            result = br._resume(self.runtime, self.persist, sleep, lambda: clock[0], br.HOUR, 'boot', True)[0]
        except Dead:
            result = 'DEAD'
        else:
            self.child(K, clock[0] + 1)  # the delivery round after the last state of the resume
        return result, clock[0]

    def child(self, K, now):
        """One delivery child: no memory (a fresh sender state); it may die alone."""
        K['phase'] = 'sender'
        try:
            tr.boot_notice(CONFIG, {}, NOW + now)
        except Dead:
            pass
        finally:
            K['phase'] = None

    def restart_rounds(self, K, start, seconds):
        """The monitor restarted (a new boot thread finds boot-resume.json and only watches), the delivery rounds go on."""
        clock = start
        br._boot(self.runtime, self.persist, lambda s: None, 60, lambda: clock, slow=True)
        while clock < start + seconds:
            clock += 5
            self.child(K, clock)
        return clock

    @staticmethod
    def fail_all(end):
        def plan(now, age):
            if now >= end:
                return 'stop'
            return 'fail' if age is not None and age >= 20 else None
        return plan

    def test_a_kill_at_each_point_process_kill(self):
        for point in self.POINTS:
            with self.subTest(point=point):
                self.setUp()
                br.remember(self.persist, now=500)
                K = self.arm(point, False)
                end = br.HOUR + 6 * br.SLOW_EVERY
                self.before_stop = None
                result, clock = self.boot(K, self.fail_all(end))
                self.assertTrue(K['killed'], 'the kill point was reached')
                self.assertEqual(K['at_death'], self.LEFT_BEFORE_DEATH.get(point, 0), 'messages that left before the death')
                if point in self.RESUME_SIDE:  # the monitor died: it restarts, finds the RAM row and only watches
                    self.assertEqual(result, 'DEAD')
                    self.restart_rounds(K, clock, br.HOUR + 3 * br.SLOW_EVERY)
                    count = len(self.sent)
                else:
                    self.assertEqual(result, 'SKIPPED')
                    count = self.before_stop
                self.assertLessEqual(count, 2, 'at most twice')
                self.assertEqual(count, self.EXPECT[point], point)
                recorded = (self.runtime / br.STATE).exists() and 'notice' in self.row()
                if point in self.RESUME_SIDE and not recorded:
                    self.assertEqual(self.told(), 'none', 'no episode was recorded, nothing is told')
                else:
                    self.assertGreaterEqual(count, 1, 'a recorded notice is never lost')
                    if point in self.RESUME_SIDE:
                        self.assertEqual(self.told(), self.row()['notice'])
                self.assertEqual(K['after_stop'], 0, 'nothing after a Stop')

    def test_a_kill_at_each_point_with_the_owner_stop_landing_at_that_moment(self):
        for point in self.POINTS:
            with self.subTest(point=point):
                self.setUp()
                br.remember(self.persist, now=500)
                K = self.arm(point, True)
                result, clock = self.boot(K, self.fail_all(10 * br.HOUR))
                self.assertTrue(K['killed'], 'the kill point was reached')
                before = len(self.sent)
                self.assertLessEqual(before, 1)
                if point in self.RESUME_SIDE:
                    self.assertEqual(result, 'DEAD')
                    self.restart_rounds(K, clock, br.HOUR + 3 * br.SLOW_EVERY)
                else:  # the live resume sees the Stop: SKIPPED, the episode ends, the told key is forgotten
                    self.assertEqual(result, 'SKIPPED')
                    self.assertNotIn('notice', self.row())
                    self.assertEqual(self.told(), 'none')
                self.assertEqual(len(self.sent), before, 'not one message after the Stop')
                self.assertEqual(K['after_stop'], 0, 'no send while the Stop was recorded')

    def test_a_kill_and_a_power_cut_one_new_notice_so_at_most_twice_never_after_the_stop(self):
        for stop in (False, True):
            for point in self.POINTS:
                with self.subTest(point=point, stop=stop):
                    self.setUp()
                    br.remember(self.persist, now=500)
                    K = self.arm(point, stop)
                    self.before_stop = None
                    self.boot(K, self.fail_all(10 * br.HOUR), halt=True)
                    self.assertTrue(K['killed'])
                    before = len(self.sent)
                    # the power cut: every RAM file is gone, flash (the marker, the stop latch) stays; the boot starts a new hour
                    for path in self.runtime.iterdir():
                        if path.is_file():
                            path.unlink()
                    self.mode = {'mode': 'off'}
                    self.calls.clear()
                    ids = len(self.made)
                    result, _ = self.boot(K, self.fail_all(br.HOUR + 3 * br.SLOW_EVERY))
                    if stop:
                        self.assertEqual(result, 'SKIPPED')
                        self.assertEqual(len(self.sent), before, 'the Stop is on flash: the new boot sends nothing')
                    else:
                        self.assertEqual(self.before_stop, before + 1, 'one new notice for the new episode')
                        self.assertLessEqual(self.before_stop, 2, 'at most twice')
                        self.assertEqual(len(self.made) - ids, 1)
                    self.assertEqual(K['after_stop'], 0)


if __name__ == '__main__':
    unittest.main()
