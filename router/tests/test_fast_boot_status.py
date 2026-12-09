"""a12-9: fast-boot.json (pair_auto.fast_boot_write) and status.fast_boot (agent.fast_boot_field / status_reply)."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'files/usr/lib/homensai-vpn'))
import agent
import boot_resume
import native_switch as n
import pair_auto

BOOT_ID_FILE=Path('/proc/sys/kernel/random/boot_id')


class FastBootStatusFieldTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.dir=Path(self.tmp.name)
        for patcher in (mock.patch.object(agent,'RUNTIME',self.dir),
                        mock.patch.object(agent,'fast_boot_uptime',return_value=42.5)):
            patcher.start();self.addCleanup(patcher.stop)

    def put(self,text):
        (self.dir/'fast-boot.json').write_text(text)

    def row(self,**over):
        value={'state':'waiting-vpn','since':12.0,'boot_id':'b1','carrier':None};value.update(over)
        return value

    def test_missing_is_null(self):
        self.assertIsNone(agent.fast_boot_field())

    def test_waiting_is_exposed_with_uptime(self):
        self.put(json.dumps(self.row()))
        self.assertEqual(agent.fast_boot_field(),{'state':'waiting-vpn','since':12.0,'boot_id':'b1','carrier':None,'uptime':42.5})

    def test_carrying_with_carrier(self):
        self.put(json.dumps(self.row(state='carrying',carrier='wg_a')))
        got=agent.fast_boot_field()
        self.assertEqual((got['state'],got['carrier']),('carrying','wg_a'))

    def test_corrupt_or_wrong_shape_is_null(self):
        for text in ('{bad','[]','null','"x"',json.dumps(self.row(state='other')),json.dumps(self.row(since='1')),
                     json.dumps(self.row(since=-1)),json.dumps(self.row(since=True)),json.dumps(self.row(boot_id='')),
                     json.dumps(self.row(boot_id=5)),json.dumps(self.row(carrier=5)),
                     '{"state":"waiting-vpn","since":NaN,"boot_id":"b","carrier":null}'):
            with self.subTest(text=text):
                self.put(text)
                self.assertIsNone(agent.fast_boot_field())

    def test_status_reply_carries_the_field(self):
        self.put(json.dumps(self.row()))
        reply=agent.status_reply(load=lambda default:default)
        self.assertEqual(reply['fast_boot']['state'],'waiting-vpn')
        (self.dir/'fast-boot.json').unlink()
        reply=agent.status_reply(load=lambda default:default)
        self.assertIn('fast_boot',reply)
        self.assertIsNone(reply['fast_boot'])


class Backend:
    """a12-10 fake of the early carry: the stock graph is built (carry_build) on an unrouted kernel once a tunnel exists; the quick
    probe (recheck) decides the carrier. recheck False -> the page keeps 'waiting-vpn'."""
    def __init__(self,unrouted=True,error=None,probe=False):
        self.unrouted=unrouted;self.error=error;self.probe=probe;self.rebuilt=0

    def policy(self):
        return {'settings':{}}

    def carry_platform(self):
        return True

    def carry_pair(self):
        return [{'id':'A','interface':'wgclient1'},{'id':'B','interface':'wgclient2'}]

    def tunnel_up(self,profile):
        return True

    def carry_view(self):
        if self.unrouted:raise n.Refused('BOOT-CARRY-GRAPH')
        return {'profiles':['A','B'],'tunnels':['1','2'],'kernel_first':'1'}

    def carry_build(self):
        self.rebuilt+=1
        if self.error:raise self.error
        self.unrouted=False
        return True

    def recheck(self,identifier,seconds):
        return self.probe

    def carry_swap(self,first):
        pass


class FastBootWriteTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.dir=Path(self.tmp.name);self.file=self.dir/'fast-boot.json'
        self.boot=mock.patch.object(pair_auto,'_fast_boot_id',return_value='boot-A')
        for patcher in (mock.patch.object(agent,'RUNTIME',self.dir),mock.patch.object(pair_auto,'_uptime',return_value=12.0),
                        mock.patch.object(pair_auto,'boot_step'),self.boot):
            patcher.start();self.addCleanup(patcher.stop)

    def read(self):
        return json.loads(self.file.read_text())

    def test_waiting_file_content(self):
        self.assertTrue(pair_auto.fast_boot_write('waiting-vpn'))
        self.assertEqual(self.read(),{'state':'waiting-vpn','since':12.0,'boot_id':'boot-A','carrier':None})

    def test_unknown_state_writes_nothing(self):
        self.assertFalse(pair_auto.fast_boot_write('bogus'))
        self.assertFalse(self.file.exists())

    def test_waiting_never_overwrites_carrying_of_the_same_boot(self):
        self.assertTrue(pair_auto.fast_boot_write('carrying','wg_a'))
        self.assertFalse(pair_auto.fast_boot_write('waiting-vpn'))
        self.assertEqual((self.read()['state'],self.read()['carrier']),('carrying','wg_a'))

    def test_waiting_replaces_a_carrying_of_another_boot(self):
        pair_auto.fast_boot_write('carrying','wg_a')
        self.boot.target.__class__  # noqa: B018 -- keep the patcher object referenced
        with mock.patch.object(pair_auto,'_fast_boot_id',return_value='boot-B'):
            self.assertTrue(pair_auto.fast_boot_write('waiting-vpn'))
        self.assertEqual((self.read()['state'],self.read()['boot_id']),('waiting-vpn','boot-B'))

    def test_unreadable_boot_id_writes_nothing_and_never_raises(self):
        with mock.patch.object(pair_auto,'_fast_boot_id',side_effect=OSError('x')):
            self.assertFalse(pair_auto.fast_boot_write('waiting-vpn'))
        self.assertFalse(self.file.exists())

    def early(self):
        return [mock.patch.object(pair_auto,'carry_boot_id',return_value='boot-A'),mock.patch.object(pair_auto,'read_state',return_value={}),
                mock.patch.object(n,'journal_read',return_value={})]

    def test_boot_fast_carry_writes_waiting_after_the_rebuild(self):
        # a12-10: the early carry builds the graph (a tunnel exists), the quick probe fails -> WAIT, the page says waiting-vpn
        backend=Backend()
        patches=self.early()
        for p in patches:p.start();self.addCleanup(p.stop)
        with mock.patch.object(boot_resume,'wanted',return_value=True):
            self.assertFalse(pair_auto.boot_fast_carry(backend))
        self.assertEqual(backend.rebuilt,1)
        self.assertEqual(self.read()['state'],'waiting-vpn')

    def test_boot_fast_carry_writes_nothing_without_rebuild(self):
        patches=self.early()
        for p in patches:p.start();self.addCleanup(p.stop)
        with mock.patch.object(boot_resume,'wanted',return_value=False):
            self.assertFalse(pair_auto.boot_fast_carry(Backend()))
        self.assertFalse(self.file.exists())
        with mock.patch.object(boot_resume,'wanted',return_value=True):
            self.assertFalse(pair_auto.boot_fast_carry(Backend(unrouted=False)))
            self.assertFalse(pair_auto.boot_fast_carry(Backend(error=n.Refused('RTP-BOOT-PRECONDITION-UNVERIFIED'))))
        self.assertFalse(self.file.exists())

    @unittest.skipUnless(BOOT_ID_FILE.exists(),'needs /proc/sys/kernel/random/boot_id')
    def test_boot_carry_writes_carrying_once(self):
        with mock.patch.object(pair_auto,'_fast_boot_id',BOOT_ID_FILE.read_text().strip):
            pair_auto.fast_boot_write('waiting-vpn')
            self.assertTrue(pair_auto.boot_carry({'id':'wg_a','name':'WG A'},'source'))
            row=self.read()
            self.assertEqual((row['state'],row['carrier'],row['boot_id']),('carrying','wg_a',BOOT_ID_FILE.read_text().strip()))
            self.assertFalse(pair_auto.boot_carry({'id':'wg_b','name':'WG B'},'target'))
            self.assertEqual(self.read()['carrier'],'wg_a')


if __name__=='__main__':
    unittest.main()
