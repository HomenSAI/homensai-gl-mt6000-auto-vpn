"""R3 (2.1.0-alpha12): the writer-ownership alarm, the owner's manual clear and the Telegram notice.

Shared cases: writer_alarm_cases.json, read by this file (writer_alarm.py) and by lua/test_writer_alarm.lua
(writer_alarm.lua, telegram.lua writer_notice); the Lua suite runs here when a lua interpreter is on PATH.
"""
import contextlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
LIB = HERE.parent / 'files/usr/lib/homensai-vpn'
sys.path.insert(0, str(LIB))
import writer_alarm  # noqa: E402

CASES = json.loads((HERE / 'writer_alarm_cases.json').read_text(encoding='utf-8'))
LUA = shutil.which('lua5.1') or shutil.which('lua')


def build(case, root):
    """Write the files of one case under root -> (persist, runtime, boot_path)."""
    persist, runtime = root / 'persist', root / 'runtime'
    persist.mkdir(); runtime.mkdir()
    fill = lambda text: text.replace('{runtime}', runtime.as_posix())
    record, marker = case.get('record'), case.get('marker')
    if record is not None:
        text = record if isinstance(record, str) else json.dumps(record)
        (persist / writer_alarm.RECORD).write_text(fill(text), encoding='utf-8')
    if marker is not None:
        (runtime / writer_alarm.MARKER).write_text(fill(marker), encoding='utf-8')
    if case.get('status'):
        named = fill(marker).strip() if marker else fill(record['status'])
        Path(named).write_text('0\n', encoding='utf-8')
    boot = root / 'boot_id'
    if case.get('boot') is not None:
        boot.write_text(case['boot'] + '\n', encoding='utf-8')
    return persist, runtime, boot


@contextlib.contextmanager
def case_dir():
    folder = tempfile.mkdtemp(prefix='writer-alarm-')
    try:
        yield Path(folder)
    finally:
        shutil.rmtree(folder, ignore_errors=True)


class AlarmCases(unittest.TestCase):
    def test_shared_cases(self):
        for case in CASES['cases']:
            with self.subTest(case['name']), case_dir() as root:
                persist, runtime, boot = build(case, root)
                got = writer_alarm.alarm(CASES['now'], persist, runtime, str(boot))
                expect = case['expect']
                if expect is None:
                    self.assertIsNone(got)
                    continue
                self.assertIsNotNone(got)
                for key, value in expect.items():
                    self.assertEqual(got[key], value, key)
                if 'since' not in expect:
                    self.assertIsInstance(got['since'], float)  # the file time of the damaged record

    def test_constants(self):
        self.assertEqual((writer_alarm.RECORD, writer_alarm.MARKER, writer_alarm.ALARM_AFTER, writer_alarm.CODE),
                         ('writer-pending.json', 'writer-unresolved', 300, 'WRITER-UNRESOLVED-ALARM'))

    @unittest.skipUnless(LUA, 'needs lua (router CI, python39 container)')
    def test_lua_twin_same_cases(self):
        result = subprocess.run([LUA, str(HERE / 'lua/test_writer_alarm.lua')], stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, timeout=120)
        self.assertEqual(result.returncode, 0, result.stdout.decode('utf-8', 'replace'))


class Clear(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp(prefix='writer-clear-')
        root = Path(self.folder)
        self.persist, self.runtime = root / 'persist', root / 'runtime'
        self.persist.mkdir(); self.runtime.mkdir()
        self.logged = []
        self.log, writer_alarm.log = writer_alarm.log, self.logged.append

    def tearDown(self):
        writer_alarm.log = self.log
        shutil.rmtree(self.folder, ignore_errors=True)

    def clear(self, arguments):
        return writer_alarm.clear(arguments, self.persist, self.runtime, lock=contextlib.nullcontext())

    def record(self, status_name='.spawn-c1.status'):
        status = (self.runtime / status_name).as_posix()
        (self.persist / writer_alarm.RECORD).write_text(json.dumps(
            {'argv': ['uci', 'commit'], 'status': status, 'boot_id': 'B1', 'time': 1.0}), encoding='utf-8')
        (self.runtime / writer_alarm.MARKER).write_text(status, encoding='utf-8')
        return status

    def test_needs_an_explicit_confirmation(self):
        self.record()
        for arguments in ({}, {'confirm': False}, {'confirm': 1}, {'confirm': True, 'x': 1}, None):
            self.assertEqual(self.clear(arguments), {'cleared': False, 'code': 'WRITER-CLEAR-FIELDS'})
        self.assertTrue((self.persist / writer_alarm.RECORD).exists())
        self.assertEqual(self.logged, [])

    def test_nothing_to_clear(self):
        self.assertEqual(self.clear({'confirm': True}), {'cleared': False, 'code': 'WRITER-NOT-PENDING'})

    def test_clears_record_and_marker_and_logs(self):
        self.record()
        self.assertEqual(self.clear({'confirm': True}), {'cleared': True, 'code': 'WRITER-CLEARED-BY-OWNER'})
        self.assertFalse((self.persist / writer_alarm.RECORD).exists())
        self.assertFalse((self.runtime / writer_alarm.MARKER).exists())
        self.assertEqual(len(self.logged), 1)
        self.assertTrue(self.logged[0].startswith('WRITER-CLEARED-BY-OWNER: ') and '(uci)' in self.logged[0])
        self.assertIsNone(writer_alarm.alarm(10**9, self.persist, self.runtime))

    def test_damaged_record_can_be_cleared(self):
        (self.persist / writer_alarm.RECORD).write_text('{broken', encoding='utf-8')
        self.assertEqual(self.clear({'confirm': True})['code'], 'WRITER-CLEARED-BY-OWNER')

    @unittest.skipUnless(os.path.exists('/proc/self/stat'), 'needs /proc (Linux)')
    def test_refused_while_the_recorded_process_runs(self):
        status = self.record()
        started = Path('/proc/self/stat').read_text().rsplit(')', 1)[-1].split()[19]
        Path(status + '.pid').write_text('%d %s\n' % (os.getpid(), started))
        self.assertEqual(self.clear({'confirm': True}), {'cleared': False, 'code': 'WRITER-STILL-RUNNING'})
        self.assertTrue((self.persist / writer_alarm.RECORD).exists())
        # a reused pid (another start time) is not the recorded writer
        Path(status + '.pid').write_text('%d 1\n' % os.getpid())
        self.assertEqual(self.clear({'confirm': True})['code'], 'WRITER-CLEARED-BY-OWNER')

    def test_a_dead_pid_does_not_block(self):
        status = self.record()
        Path(status + '.pid').write_text('999999999 5\n')
        self.assertEqual(self.clear({'confirm': True})['code'], 'WRITER-CLEARED-BY-OWNER')


class TelegramNotice(unittest.TestCase):
    """telegram_report.writer_notice_key / writer_notice_text (Lua: telegram.writer_notice_key / _text, same strings)."""

    def setUp(self):
        import telegram_report
        self.t = telegram_report

    def test_key(self):
        alarm = {'code': 'WRITER-UNRESOLVED-ALARM', 'since': 999600.7, 'age': 400, 'command': 'uci', 'damaged': False}
        self.assertEqual(self.t.writer_notice_key(alarm), 'WRITER:999600')
        self.assertEqual(self.t.writer_notice_key(dict(alarm, since=None)), 'WRITER:damaged')
        self.assertIsNone(self.t.writer_notice_key(None))
        self.assertIsNone(self.t.writer_notice_key({'code': 'OTHER'}))

    def test_text_is_bilingual_and_names_the_action(self):
        text = self.t.writer_notice_text({'code': 'WRITER-UNRESOLVED-ALARM', 'since': 1.0, 'age': 400, 'command': 'uci', 'damaged': True})
        self.assertTrue(text.startswith('HomenSAI Auto VPN notice: WRITER-UNRESOLVED-ALARM\n'))
        for part in ('(uci) has not confirmed its end for 400 s', 'cannot be read back', 'Clear the stuck writer record',
                     'Снять зависшую запись', 'не подтвердила завершение уже 400 с'):
            self.assertIn(part, text)
        unsafe = self.t.writer_notice_text({'code': 'WRITER-UNRESOLVED-ALARM', 'command': 'x;reboot', 'age': None})
        self.assertIn('(unknown)', unsafe); self.assertIn('for ? s', unsafe); self.assertNotIn('reboot;', unsafe)

    def test_text_matches_the_lua_twin_source(self):
        lua = (LIB / 'lua/telegram.lua').read_text(encoding='utf-8')
        for part in ("HomenSAI Auto VPN notice: '..code_line('WRITER-UNRESOLVED-ALARM','en')", 'Its ownership record cannot be read back. ',
                     'Recovery waits and changes nothing. What to do: reboot the router, or on the Overview check that no uci or rtp2 command runs and press "Clear the stuck writer record".',
                     'Восстановление ждёт и ничего не меняет. Что сделать: перезагрузите роутер или на «Обзоре» убедитесь, что не идёт команда uci или rtp2, и нажмите «Снять зависшую запись».',
                     "M.WRITER_NOTICE_FILE='telegram-writer-notice.json'"):
            self.assertIn(part, lua)
        self.assertEqual(self.t.WRITER_NOTICE_FILE, 'telegram-writer-notice.json')


class Wiring(unittest.TestCase):
    def test_status_field_in_python_and_lua(self):
        agent = (LIB / 'agent.py').read_text(encoding='utf-8')
        monitor = (LIB / 'lua/monitor.lua').read_text(encoding='utf-8')
        self.assertEqual(agent.count("status['writer_alarm']=writer_alarm_field()"), 2)
        self.assertEqual(monitor.count('status.writer_alarm=self:writer_alarm()'), 2)
        self.assertIn("if method=='writer_clear':", agent)
        acl = json.loads((HERE.parent / 'files/usr/share/rpcd/acl.d/luci-app-homensai-vpn.json').read_text(encoding='utf-8'))
        acl = acl['luci-app-homensai-vpn']
        self.assertIn('writer_clear', acl['write']['ubus']['homensai-vpn'])
        self.assertNotIn('writer_clear', acl['read']['ubus']['homensai-vpn'])

    def test_notice_runs_from_deliver_in_both(self):
        report = (LIB / 'telegram_report.py').read_text(encoding='utf-8')
        lua = (LIB / 'lua/telegram.lua').read_text(encoding='utf-8')
        self.assertIn('state=writer_notice(config,status,state,now)', report)
        self.assertIn('state=M.writer_notice(d,config,status,state,now)', lua)


if __name__ == '__main__':
    unittest.main()
