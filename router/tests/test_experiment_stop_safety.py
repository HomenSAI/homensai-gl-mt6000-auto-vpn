"""2.1.0-alpha12-5: the owner's experiment Stop always wins (experiment_control.py). Real engine, fake router.

(a) a Stop on flash ('stopping') is finished at boot (restore, interrupted at the Stop time), never resumed;
(b) Stop against the runner's in-flight period switch: the runner holds APPLY_LOCK around apply(); Stop never restores
    beside it (the detached step waits for the lock), the runner re-reads the flash state before a change and never
    writes 'running' over the owner's Stop;
(c) order: the durable 'stopping' before every step that can fail; a failed durable write acknowledges nothing.
A power cut (an exception that is not an Exception) is injected before and after every settings save and file write,
then RAM is wiped and boot runs.
"""
import json
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import test_experiment as TE  # noqa: E402
C=TE.C;X=TE.X;T0=TE.T0


class PowerCut(BaseException):
    pass


class CutRouter(TE.FakeRouter):
    def __init__(self,tmp,cut_at=None,**kw):
        super().__init__(tmp,**kw)
        self.cut_at=cut_at;self.events=0;self.on_save=None;self.fail_write=False

    def hit(self):
        self.events+=1
        if self.cut_at is not None and self.events==self.cut_at:raise PowerCut()

    def write(self,path,value):
        if self.fail_write:raise OSError('disk full')
        self.hit();super().write(path,value);self.hit()

    def save(self,kind,arguments):
        self.hit()
        if self.on_save:
            hook,self.on_save=self.on_save,None
            hook()
        out=super().save(kind,arguments);self.hit()
        return out


def reboot(r):
    """RAM is gone: the runtime dir (command file, live aggregates, lock files) is emptied."""
    for f in (r.tmp/'run').iterdir():f.unlink()


class StopSafety(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)

    def fresh(self,**kw):
        return CutRouter(tempfile.mkdtemp(dir=self.tmp.name),**kw)

    def running_in_method_period(self,r):
        """A live experiment whose method period is open (the owner's settings changed): Stop needs a restore."""
        res=C.start_reply({'method':'reserve-probe-60','duration':86400,'report':3600,'telegram':0},r,now=T0)
        self.assertTrue(res['started'],res)
        st=C.load_state(r);C.apply(r,st['science']);st['arm']='s';C.save_state(r,st,T0+60)
        self.assertNotEqual(r.s['reserve_probe_interval'],0)
        return st

    def owner_settings_back(self,r,st):
        for k,v in st['ours'].items():self.assertEqual(r.s.get(X.OPTION_INVENTORY.get(k,k)),v,k)

    def test_boot_finishes_a_stopping_experiment_and_never_resumes_it(self):
        r=self.fresh();st=self.running_in_method_period(r)
        res=C.stop_reply({},r,now=T0+100)
        self.assertTrue(res['pending']);self.assertEqual(C.load_state(r)['status'],'stopping')
        reboot(r);r.calls.clear()   # the cut hits before the detached stop-finish ran
        self.assertEqual(C.boot(r,now=T0+500),'EXPERIMENT-STOPPED-AT-BOOT')
        final=C.load_state(r)
        self.assertEqual(final['status'],'interrupted');self.assertEqual(final['ended'],T0+100)
        self.owner_settings_back(r,st)
        self.assertNotIn(('spawn','run'),r.calls);self.assertIn(('spawn','telegram-final'),r.calls)
        self.assertEqual(C.boot(r,now=T0+600),'EXPERIMENT-NONE')

    def test_power_cut_at_every_step_of_stop(self):
        for quick in (False,True):
            n=0;cuts=0
            while True:
                n+=1;self.assertLess(n,200,'the sweep did not end')
                r=self.fresh();st=self.running_in_method_period(r)
                if quick:C.apply(r,st['ours'])   # the owner's settings already in place: the inline finish
                r.events=0;r.cut_at=n
                acked=None
                try:acked=C.stop_reply({},r,now=T0+100)
                except PowerCut:pass
                if acked and acked.get('pending'):
                    try:C.stop_finish(r,now=T0+101)
                    except PowerCut:pass
                durable=C.load_state(r)['status']
                reboot(r);r.cut_at=None;r.calls.clear()
                C.boot(r,now=T0+900)
                final=C.load_state(r)
                if durable!='running':
                    self.assertEqual(final['status'],'interrupted',(quick,n))
                    self.owner_settings_back(r,st)
                    self.assertNotIn(('spawn','run'),r.calls,(quick,n))
                else:
                    self.assertIsNone(acked,(quick,n))   # never acknowledged without the flash record
                if r.events<n:break   # no cut point left: the whole Stop ran
                cuts+=1
            self.assertGreaterEqual(cuts,3,quick)

    def test_failed_durable_write_acknowledges_nothing(self):
        r=self.fresh();self.running_in_method_period(r);r.calls.clear()
        r.fail_write=True
        with self.assertRaises(OSError):C.stop_reply({},r,now=T0+100)
        r.fail_write=False
        self.assertEqual(C.load_state(r)['status'],'running')
        self.assertFalse((r.tmp/'run'/'experiment-cmd.json').exists())
        self.assertEqual([c for c in r.calls if c[0]=='spawn'],[])

    def test_repeated_stop_while_stopping_starts_the_finish_step_again(self):
        r=self.fresh();self.running_in_method_period(r)
        self.assertTrue(C.stop_reply({},r,now=T0+100)['pending'])
        r.calls.clear()
        self.assertTrue(C.stop_reply({},r,now=T0+101)['pending'])
        self.assertEqual(r.calls,[('spawn','stop-finish')])

    def test_a_failing_apply_lock_leaves_stopping_and_starts_the_finish_step(self):
        """review a12-5: opening APPLY_LOCK fails after the durable 'stopping': no error escapes, the detached step is started."""
        r=self.fresh();st=self.running_in_method_period(r)
        real=C.file_lock
        def lock(path,blocking=True):
            if str(path).endswith(C.APPLY_LOCK) and not blocking:raise OSError('no lock file')
            return real(path,blocking)
        r.calls.clear()
        with unittest.mock.patch.object(C,'file_lock',lock):res=C.stop_reply({},r,now=T0+100)
        self.assertTrue(res['stopped'] and res['pending'])
        self.assertEqual(C.load_state(r)['status'],'stopping');self.assertIn(('spawn','stop-finish'),r.calls)
        self.assertIsNone(C.stop_finish(r,now=T0+101))
        self.assertEqual(C.load_state(r)['status'],'interrupted');self.owner_settings_back(r,st)

    def test_stop_on_flash_blocks_the_runners_next_change(self):
        r=self.fresh()
        C.start_reply({'method':'reserve-probe-60','duration':86400,'report':3600,'telegram':0},r,now=T0)
        st=C.load_state(r);runner=C.Runner(r,dict(st),clock=lambda:T0+10,wait=lambda s:None)
        disk=C.load_state(r);disk['status']='stopping';disk['stop_requested']=T0+5;C.save_state(r,disk,T0+5)   # no RAM hint
        saves=len([c for c in r.calls if c[0]=='save'])
        self.assertFalse(runner.switch('s',T0+10,r.st,1))
        self.assertEqual(len([c for c in r.calls if c[0]=='save']),saves);self.assertEqual(r.s['reserve_probe_interval'],0)
        self.assertTrue(runner.halt);self.assertFalse(runner.tick())
        self.assertEqual(C.load_state(r)['status'],'stopping')

    def test_stop_during_the_runners_change_waits_and_wins(self):
        r=self.fresh()
        C.start_reply({'method':'reserve-probe-60','duration':86400,'report':3600,'telegram':0},r,now=T0)
        st=C.load_state(r);runner=C.Runner(r,st,clock=lambda:T0+10,wait=lambda s:None)
        seen=[]
        r.on_save=lambda:seen.append(C.stop_reply({},r,now=T0+10))   # the owner presses Stop while the change is written
        runner.switch('s',T0+10,r.st,1)
        self.assertEqual(len(seen),1);self.assertTrue(seen[0]['stopped']);self.assertTrue(seen[0]['pending'])
        self.assertIn(('spawn','stop-finish'),r.calls)   # never restored beside the in-flight change
        self.assertEqual(C.load_state(r)['status'],'stopping')
        runner.flash(T0+11)   # the runner never writes 'running' over the owner's Stop
        self.assertEqual(C.load_state(r)['status'],'stopping');self.assertFalse(runner.tick())
        self.assertIsNone(C.stop_finish(r,now=T0+12))
        final=C.load_state(r)
        self.assertEqual(final['status'],'interrupted');self.assertEqual(r.s['reserve_probe_interval'],0)

    def test_runner_never_completes_over_a_stopping_state(self):
        r=self.fresh()
        C.start_reply({'method':'reserve-probe-60','duration':3600,'report':3600,'telegram':0},r,now=T0)
        st=C.load_state(r);runner=C.Runner(r,dict(st),clock=lambda:T0+4000,wait=lambda s:None)
        disk=C.load_state(r);disk['status']='stopping';C.save_state(r,disk,T0+3990)
        self.assertFalse(runner.tick())
        self.assertEqual(C.load_state(r)['status'],'stopping')

    def test_unreadable_state_skips_the_change_but_keeps_the_runner(self):
        r=self.fresh()
        C.start_reply({'method':'reserve-probe-60','duration':86400,'report':3600,'telegram':0},r,now=T0)
        st=C.load_state(r);runner=C.Runner(r,st,clock=lambda:T0+10,wait=lambda s:None)
        C.state_path(r).write_text('{broken',encoding='utf-8')
        self.assertFalse(runner.switch('s',T0+10,r.st,1));self.assertEqual(r.s['reserve_probe_interval'],0)
        self.assertFalse(runner.halt)
        self.assertTrue(runner.tick())   # a transient read error does not end the runner


if __name__=='__main__':
    unittest.main()
