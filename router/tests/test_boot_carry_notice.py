# alpha12-8 fast boot: ONE Telegram message per power-cut boot (telegram_report.boot_carry_notice + boot_cause kinds).
# Lua twin: tests/lua/test_boot_carry_notice.lua (same texts and cases). Run: python3 -m unittest tests.test_boot_carry_notice
import contextlib
import json
import os
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0,os.path.join(os.path.dirname(os.path.abspath(__file__)),'..','files','usr','lib','homensai-vpn'))
import agent  # noqa: E402
import boot_cause  # noqa: E402
import telegram_report  # noqa: E402
import telegram_state  # noqa: E402

CONFIG={'telegram_token':'123456:SECRET-token_x','telegram_chat':'12345'}
EN=('HomenSAI Auto VPN: internet is back after a power cut\n'
    'Code: '+telegram_report._code_line('TELEGRAM-BOOT-CARRY','en')+'\n'
    'Time from power-on to internet through a VPN: 12 s\n'
    'Carrier channel (primary): Frankfurt-1\n'
    'A later return to the primary channel is not reported. This notice is sent once per boot.')
RU=('HomenSAI Auto VPN: интернет восстановлен после отключения питания\n'
    'Код: '+telegram_report._code_line('TELEGRAM-BOOT-CARRY','ru')+'\n'
    'Время от включения питания до интернета через VPN: 12 с\n'
    'Канал-носитель (основной): Frankfurt-1\n'
    'Последующий возврат на основной канал не сообщается. Это уведомление отправляется один раз за загрузку.')


@contextlib.contextmanager
def _no_lock(path):
    yield


class Base(unittest.TestCase):
    lang='en'

    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.runtime=pathlib.Path(tmp.name)/'run';self.persist=pathlib.Path(tmp.name)/'persist'
        self.runtime.mkdir();self.persist.mkdir()
        self.sent=[];self.failures=[]
        def send(config,text):
            if self.failures:raise self.failures.pop(0)
            self.sent.append(text)
        for patcher in (mock.patch('auto_control.control_lock',_no_lock),
                        mock.patch.object(telegram_report,'option',lambda name:self.lang if name=='appearance_language' else ''),
                        mock.patch.object(telegram_report,'send_message',send)):
            patcher.start();self.addCleanup(patcher.stop)
        self.kind('power-cut');self.marker()

    def row(self,**over):
        row={'profile':'p1','name':'Frankfurt-1','primary':True,'uptime_proven':12.4,'boot_id':'boot-0001'}
        row.update(over)
        return row

    def marker(self,raw=None,**over):
        (self.runtime/'boot-carry.json').write_text(raw if raw is not None else json.dumps(self.row(**over)),encoding='utf-8')

    def kind(self,kind):
        (self.runtime/'boot-kind.json').write_text(json.dumps({'kind':kind}),encoding='utf-8')

    def notice(self,state,now=1000.0):
        return telegram_report.boot_carry_notice(CONFIG,state,now,runtime=self.runtime,persist=self.persist)


class OncePerBoot(Base):
    def test_sends_once_and_survives_lost_memory(self):
        state=self.notice({})
        self.assertEqual(self.sent,[EN])
        self.assertEqual(state['boot_carry_id'],'boot-0001')
        self.assertEqual(state['last_code'],'TELEGRAM-DELIVERED')
        self.assertEqual(self.notice(state),state)          # the same round state: nothing
        self.notice({})                                      # a second notifier with a stale in-memory state
        self.assertEqual(len(self.sent),1)
        saved,code=telegram_state.load(self.persist)
        self.assertIsNone(code);self.assertEqual(saved['boot_carry_id'],'boot-0001')

    def test_a_new_boot_is_told_again(self):
        state=self.notice({})
        self.marker(boot_id='boot-0002')
        state=self.notice(state)
        self.assertEqual(len(self.sent),2);self.assertEqual(state['boot_carry_id'],'boot-0002')

    def test_changed_chat_is_told_again(self):
        self.notice({'config_fingerprint':'a'*32})
        self.notice({'config_fingerprint':'b'*32})
        self.assertEqual(len(self.sent),2)

    def test_texts(self):
        self.notice({});self.assertEqual(self.sent[-1],EN)
        self.assertNotIn('SECRET',self.sent[-1])
        self.lang='ru';self.marker(boot_id='b2');self.notice({});self.assertEqual(self.sent[-1],RU)
        self.lang='';self.marker(boot_id='b3');self.notice({});self.assertEqual(self.sent[-1],EN+'\n\n'+RU)
        self.lang='en';self.marker(boot_id='b4',primary=False,uptime_proven=12.5);self.notice({})
        self.assertIn('Carrier channel (not the primary): Frankfurt-1',self.sent[-1])
        self.assertIn('13 s',self.sent[-1])

    def test_carrier_by_the_server_display_standard(self):
        # owner 12.11.2026: the pair profile id of the carrier is shown as "<Protocol> · <Country>, <City> · <IP> (<GL id>)"
        self.marker(boot_id='s1',profile='openvpn:40354_2034',name='openvpn:40354_2034');self.lang='ru';self.notice({})
        self.assertIn('Канал-носитель (основной): OpenVPN (40354_2034)\n',self.sent[-1],'no server block yet: protocol and GL id')
        c={'profile':'40354_2034','endpoint':'de-fra.prod.surfshark.com','endpoint_ip':'185.12.34.56','endpoint_more':0,'country':'de','city':'fra','place':'host'}
        (self.runtime/'server-pick.json').write_text(json.dumps({'tunnels':[{'protocol':'openvpn','current':'40354_2034','candidates':[c]}]}),encoding='utf-8')
        self.marker(boot_id='s2',profile='openvpn:40354_2034',name='openvpn:40354_2034');self.lang='';self.notice({})
        self.assertIn('Канал-носитель (основной): OpenVPN · Германия, Франкфурт · 185.12.34.56 (40354_2034) · de-fra.prod.surfshark.com\n',self.sent[-1])
        self.assertIn('Carrier channel (primary): OpenVPN · Germany, Frankfurt · 185.12.34.56 (40354_2034) · de-fra.prod.surfshark.com\n',self.sent[-1])


class MarkerTests(Base):
    def test_missing_marker_is_not_yet(self):
        (self.runtime/'boot-carry.json').unlink()
        self.assertIsNone(telegram_report.boot_carry_marker(self.runtime))
        self.assertEqual(self.notice({}),{});self.assertEqual(self.sent,[])

    def test_corrupt_marker_is_not_yet(self):
        cases=['','{not json','[]','null','"x"','{"profile":"p1"}',
               json.dumps(self.row(primary='yes')),json.dumps(self.row(primary=1)),
               json.dumps(self.row(uptime_proven=True)),json.dumps(self.row(uptime_proven=-1)),
               json.dumps(self.row(uptime_proven=90000)),json.dumps(self.row(uptime_proven='12')),
               json.dumps(self.row(uptime_proven=float('nan'))),
               json.dumps(self.row(boot_id='bad id!')),json.dumps(self.row(boot_id='')),json.dumps(self.row(boot_id='x'*65)),
               json.dumps(self.row(name='')),json.dumps(self.row(name='   ')),json.dumps(self.row(name=5)),
               json.dumps(self.row(profile=None)),json.dumps(self.row(profile=True)),json.dumps(self.row(profile=1.5))]
        for raw in cases:
            with self.subTest(raw=raw):
                self.marker(raw=raw)
                self.assertIsNone(telegram_report.boot_carry_marker(self.runtime))
                self.assertEqual(self.notice({}),{})
        self.assertEqual(self.sent,[])

    def test_name_is_cleaned_and_capped(self):
        self.marker(name='A\nB'+'x'*100)
        self.assertEqual(telegram_report.boot_carry_marker(self.runtime)['name'],('A B'+'x'*100)[:64])

    def test_good_marker(self):
        self.assertEqual(telegram_report.boot_carry_marker(self.runtime),
                         {'name':'Frankfurt-1','primary':True,'uptime':12.4,'boot_id':'boot-0001','profile':'p1'})


class Gating(Base):
    def test_reboot_and_other_causes_send_nothing(self):
        for kind in ('reboot','crash','unknown'):
            with self.subTest(kind=kind):
                self.kind(kind)
                self.assertEqual(self.notice({}),{})
        (self.runtime/'boot-kind.json').unlink()
        self.assertEqual(self.notice({}),{})
        (self.runtime/'boot-kind.json').write_text('{bad')
        self.assertEqual(self.notice({}),{})
        self.assertEqual(self.sent,[])

    def _deliver(self,config,notice):
        with mock.patch.object(telegram_report,'config_snapshot',return_value=config), \
             mock.patch.object(agent,'read_json',return_value={}), \
             mock.patch('report_calendar.prepare',side_effect=lambda c,s,n:([],s,{})), \
             mock.patch.object(telegram_report,'vendor_notice',side_effect=lambda c,st,s,n:s), \
             mock.patch.object(telegram_report,'writer_notice',side_effect=lambda c,st,s,n:s), \
             mock.patch.object(telegram_report,'boot_notice',side_effect=lambda c,s,n:s), \
             mock.patch.object(telegram_report,'outside_notice',side_effect=lambda c,s,n:s), \
             mock.patch.object(telegram_report,'boot_carry_notice',side_effect=lambda c,s,n:s) as carry:
            result=telegram_report.deliver({},{},1000.0)
        return result,carry

    def test_telegram_disabled(self):
        (public,_,_),carry=self._deliver({'telegram_enabled':'0'},None)
        self.assertEqual(public,{'enabled':False});carry.assert_not_called()

    def test_telegram_not_configured(self):
        (public,_,_),carry=self._deliver({'telegram_enabled':'1','telegram_token':'bad','telegram_chat':'12345'},None)
        self.assertEqual(public['code'],'TELEGRAM-CONFIG');carry.assert_not_called()

    def test_enabled_and_configured_reaches_the_notice(self):
        _,carry=self._deliver({'telegram_enabled':'1','telegram_token':'123:abc','telegram_chat':'12345'},None)
        self.assertEqual(carry.call_count,1)


class FailureRetry(Base):
    def test_vpn_wait_then_retry(self):
        self.failures=[telegram_report.vpn_wait()]
        state=self.notice({},now=1000.0)
        self.assertEqual(self.sent,[])
        self.assertEqual(state['last_code'],'TELEGRAM-VPN-WAIT');self.assertEqual(state['attempt'],1000.0)
        self.assertEqual(state['retry_after'],60)
        for key in ('boot_carry_id','known_failures','unknown_deliveries'):self.assertNotIn(key,state)
        self.assertEqual(telegram_state.load(self.persist),({},None))   # nothing remembered: not told
        state=self.notice(state,now=1100.0)
        self.assertEqual(self.sent,[EN]);self.assertEqual(state['boot_carry_id'],'boot-0001')
        self.notice(state,now=1200.0);self.notice({},now=1300.0)
        self.assertEqual(len(self.sent),1)

    def test_known_rejection_counts_and_retries(self):
        self.failures=[telegram_report.rejection(429,10)]
        state=self.notice({},now=1000.0)
        self.assertEqual(state['last_code'],'TELEGRAM-RATE-LIMIT');self.assertEqual(state['known_failures'],1)
        self.assertEqual(state['retry_after'],300);self.assertNotIn('boot_carry_id',state)
        state=self.notice(state,now=1400.0)
        self.assertEqual(len(self.sent),1);self.assertEqual(state['boot_carry_id'],'boot-0001')

    def test_unexpected_exception_is_an_uncertain_delivery(self):
        self.failures=[RuntimeError('boom')]
        state=self.notice({},now=1000.0)
        self.assertEqual(state['last_code'],'TELEGRAM-DELIVERY-UNKNOWN');self.assertEqual(state['unknown_deliveries'],1)
        self.assertNotIn('boot_carry_id',state)
        state=self.notice(state,now=1400.0)
        self.assertEqual(len(self.sent),1)


class BootCauseKinds(Base):
    def test_boot_kind_table(self):
        for verdict in ('none','crash','unknown'):
            self.assertEqual(boot_cause.boot_kind(verdict,'planned-reboot'),'reboot')
            self.assertEqual(boot_cause.boot_kind(verdict,'reboot'),'reboot')
        self.assertEqual(boot_cause.boot_kind('none',None),'power-cut')
        self.assertEqual(boot_cause.boot_kind('none','garbage'),'power-cut')
        self.assertEqual(boot_cause.boot_kind('crash',None),'crash')
        self.assertEqual(boot_cause.boot_kind('unknown',None),'unknown')

    def test_record_kind_first_start_wins(self):
        (self.runtime/'boot-kind.json').unlink()
        def write(path,obj):pathlib.Path(path).write_text(json.dumps(obj))
        self.assertEqual(boot_cause.record_kind(self.runtime,'none',None,write),'power-cut')
        self.assertEqual(boot_cause.record_kind(self.runtime,'none','reboot',write),'power-cut')
        self.assertEqual(boot_cause.read_kind(self.runtime),'power-cut')
        self.assertIsNone(boot_cause.record_kind(self.runtime/'missing','none',None,None))

    def test_read_kind_rejects_garbage(self):
        for raw in ('{bad','[]','{"kind":"x"}','{"kind":5}',''):
            (self.runtime/'boot-kind.json').write_text(raw)
            self.assertIsNone(boot_cause.read_kind(self.runtime))


class StateValid(unittest.TestCase):
    def test_boot_carry_id(self):
        self.assertTrue(telegram_state.valid({'boot_carry_id':'boot-0001'}))
        for bad in (5,'bad id','','x'*65,None):
            self.assertFalse(telegram_state.valid({'boot_carry_id':bad}))


if __name__=='__main__':
    unittest.main()
