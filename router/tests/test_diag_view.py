"""Idle view of the Auto diagnostic (R10 = TODO-PERF 4.2, R11 = TODO-PERF 4.3; owner decision 08.11.2026), Python half.

Only an idle diagnostic (pair_auto.tick, the page) may answer the route/rule tables and a quiet /proc walk from the idle
view: at most VIEW_MAX_AGE (50) s old, refreshed on every hotplug event (view-events file), every own write and on any
negative finding. Every diagnostic that may be followed by a write stays fresh. Lua twin: tests/lua/test_diag_cache.lua;
the shared decisions: test_lua_backend.view_cache_cases.
"""
import json
from contextlib import contextmanager, ExitStack
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'files/usr/lib/homensai-vpn'))
sys.path.insert(0,str(HERE))
import agent  # noqa: E402
import mt3000_manual_platform as platform  # noqa: E402
import native_platform  # noqa: E402
import native_switch as n  # noqa: E402
from test_lua_backend import PythonRouter, base_world, profiles, NOW  # noqa: E402
from vendor_fixture import attach  # noqa: E402


class Clock:
    def __init__(self,start=1000.0):self.now=start
    def __call__(self):return self.now
    def advance(self,seconds):self.now+=seconds


class Workers(unittest.TestCase):
    """R11: the /proc walk of _workers in the idle mode; locks always live; a busy walk is never kept."""
    @contextmanager
    def environment(self):
        native_platform.forget_view()
        with tempfile.TemporaryDirectory() as name:
            root=Path(name);proc=root/'proc';proc.mkdir();run=root/'run';run.mkdir();(proc/'locks').write_text('')
            clock=Clock()
            with patch.object(platform,'PROC_ROOT',proc),patch.object(platform,'RUN_ROOT',run),\
                    patch.object(platform,'RTP_LOCK',root/'rtp2.lock'),patch.object(platform,'FIREWALL_LOCKS',()),\
                    patch.object(native_platform,'VIEW_EVENTS',run/'view-events'),patch('time.monotonic',clock):
                yield root,proc,clock
        native_platform.forget_view()

    def process(self,proc,pid,name):
        path=proc/str(pid);path.mkdir()
        tail=['0']*20;tail[0]='S';tail[1]='1';tail[2]=str(pid);tail[6]='0';tail[19]='123'
        (path/'stat').write_text('%d (fixture) %s\n'%(pid,' '.join(tail)))
        (path/'cmdline').write_bytes(('/bin/sh\0/usr/bin/'+name+'\0').encode())
        (path/'wchan').write_text('do_wait')

    def reads(self):return native_platform.VIEW_READS.get('proc',0)

    def test_idle_reuses_a_quiet_walk_and_fresh_always_walks(self):
        with self.environment() as (root,proc,clock):
            self.process(proc,101,'procd')
            self.assertEqual(platform._workers(mode='idle')['busy'],0);first=self.reads()
            for _ in range(5):clock.advance(5);self.assertEqual(platform._workers(mode='idle')['busy'],0)
            self.assertEqual(self.reads(),first,'no walk for 25 s of idle passes')
            platform._workers();self.assertEqual(self.reads(),first+1,'a fresh call always walks')

    def test_a_worker_is_seen_by_every_fresh_call_at_once_and_by_idle_within_60_s(self):
        with self.environment() as (root,proc,clock):
            self.process(proc,101,'procd')
            platform._workers(mode='idle')
            clock.advance(1);self.process(proc,555,'rtp2.sh');started=clock.now
            self.assertEqual(platform._workers(mode='idle')['busy'],0,'hidden from the idle pass (at most 50 s)')
            self.assertEqual(platform._workers()['busy'],1,'the walk before a write sees it at once')
            self.assertEqual(platform._workers(mode='idle')['busy'],1,'a busy walk is never kept')
            (proc/'555'/'stat').unlink();(proc/'555'/'cmdline').unlink();(proc/'555'/'wchan').unlink();(proc/'555').rmdir()
            self.assertEqual(platform._workers(mode='idle')['busy'],0)
            clock.advance(1);self.process(proc,556,'rtp2.sh');started=clock.now;seen=None
            for _ in range(40):
                clock.advance(2)
                if platform._workers(mode='idle')['busy']:seen=clock.now-started;break
            self.assertIsNotNone(seen);self.assertLessEqual(seen,60);self.assertGreaterEqual(seen,native_platform.VIEW_MAX_AGE-2)

    def test_locks_are_live_and_an_event_or_own_write_walks_again(self):
        with self.environment() as (root,proc,clock):
            platform._workers(mode='idle');first=self.reads()
            clock.advance(2);(root/'rtp2.lock').symlink_to(root/'missing')
            self.assertEqual(platform._workers(mode='idle')['busy'],1,'the RTP lock is read live');self.assertEqual(self.reads(),first)
            (root/'rtp2.lock').unlink()
            events=root/'run'/'view-events';events.write_text('x')
            import time;later=time.time()+10  # the event key is trusted once it is older than CACHE_RACY (mtime and ctime)
            with patch('time.time',return_value=later):
                clock.advance(2);platform._workers(mode='idle');self.assertEqual(self.reads(),first+1,'an event: walk again')
                clock.advance(2);platform._workers(mode='idle');self.assertEqual(self.reads(),first+1)
                n.drops_view(lambda:None)()
                clock.advance(2);platform._workers(mode='idle');self.assertEqual(self.reads(),first+2,'an own write: walk again')


class Diagnostic(unittest.TestCase):
    """R10: Linux.diagnostic('idle') reuses the route/rule tables; diagnostic() and assert_selection never do."""
    @contextmanager
    def router(self,world=None):
        native_platform.forget_view()
        world=world or base_world()
        clock=Clock()
        with ExitStack() as stack:
            ctx=stack.enter_context(PythonRouter(world))
            stack.enter_context(patch('native_platform.assess',side_effect=lambda board,data,mode='fresh':list(world['assess'])))
            stack.enter_context(patch('time.monotonic',clock))
            stack.enter_context(patch.object(native_platform,'VIEW_EVENTS',ctx.root/'run'/'view-events'))
            real=agent.command;calls=[]
            def counting(args,timeout=5):
                if args[:1]==['ip']:calls.append(args)
                return real(args,timeout)
            stack.enter_context(patch.object(agent,'command',counting))
            yield world,ctx,clock,calls
        native_platform.forget_view()

    @staticmethod
    def move_reserve(world):
        world['routes'][1]['table']='1013'

    def test_idle_passes_reuse_the_tables_fresh_ones_read(self):
        with self.router() as (world,ctx,clock,calls):
            backend=n.Linux()
            self.assertEqual(backend.diagnostic_idle()[0],[]);self.assertFalse(backend.view_reused())
            before=len(calls)
            for _ in range(5):
                clock.advance(5);self.assertEqual(backend.diagnostic_idle()[0],[]);self.assertTrue(backend.view_reused())
            self.assertEqual(len(calls),before,'no ip call in 25 s of idle passes')
            self.assertEqual(backend.diagnostic()[0],[]);self.assertFalse(backend.view_reused())
            self.assertGreater(len(calls),before,'a fresh diagnostic reads the tables')

    def test_a_foreign_route_change_is_seen_within_60_s(self):
        with self.router() as (world,ctx,clock,calls):
            backend=n.Linux()
            self.assertEqual(backend.diagnostic_idle()[0],[])
            clock.advance(1);self.move_reserve(world);changed=clock.now;seen=None
            for _ in range(40):
                clock.advance(2)
                blockers=backend.diagnostic_idle()[0]
                if blockers==['PROFILE-IDENTITY-CHANGED']:seen=clock.now-changed;break
                self.assertEqual(blockers,[],'a cached view only confirms what it read')
            self.assertIsNotNone(seen);self.assertLessEqual(seen,60);self.assertGreaterEqual(seen,native_platform.VIEW_MAX_AGE-2)

    def test_a_kernel_write_never_uses_a_stale_view(self):
        with self.router() as (world,ctx,clock,calls):
            backend=n.Linux()
            blockers,selection=backend.diagnostic_idle();self.assertEqual(blockers,[])
            clock.advance(2);self.move_reserve(world)
            self.assertEqual(backend.diagnostic_idle()[0],[],'hidden from the idle pass')
            with self.assertRaises(n.Refused) as caught:n.assert_selection(backend,selection)
            self.assertEqual(str(caught.exception),'PROFILE-IDENTITY-CHANGED')

    def test_a_hotplug_event_reads_again(self):
        with self.router() as (world,ctx,clock,calls):
            backend=n.Linux();events=ctx.root/'run'/'view-events'
            backend.diagnostic_idle();clock.advance(2);backend.diagnostic_idle();self.assertTrue(backend.view_reused())
            self.move_reserve(world);events.write_text('x')
            import os;os.utime(events,(NOW-100,NOW-100))
            self.assertEqual(backend.diagnostic_idle()[0],['PROFILE-IDENTITY-CHANGED'],'seen at once')

    def test_a_negative_finding_of_the_cached_view_is_read_again(self):
        with self.router() as (world,ctx,clock,calls):
            backend=n.Linux()
            self.assertEqual(backend.diagnostic_idle()[0],[])
            # the monitor already measured the moved reserve (table 1013) while the idle view still has 1012
            clock.advance(2)
            world['routes'][1]['table']='1013';world['rules'][2]['table']='1013'
            status={'profiles':profiles(NOW)}
            for row,(device,mark,table,ifindex) in zip(status['profiles'],(('wgclient1',4096,'1001',10),('ovpnclient2',45056,'1013',11))):
                row.update(device=device,mark=mark,table=table,ifindex=ifindex)
            attach(status,NOW)
            (ctx.root/'run'/'status.json').write_text(json.dumps(status))
            self.assertEqual(backend.diagnostic_idle()[0],[],'read again, confirmed by the kernel')


class WriteFunctionsDropTheView(unittest.TestCase):
    def test_every_own_write_is_wrapped(self):
        for name in ('reorder','apply','apply_fast','guard','unguard','dns_mark_sync','dns_dual_follow','dns_dual_off'):
            self.assertTrue(hasattr(getattr(n.Linux,name),'__wrapped__'),name)
        for name in ('rollback','child','forward_dispatch','instant_manual'):
            self.assertTrue(hasattr(getattr(n,name),'__wrapped__'),name)

    def test_drops_view_before_and_after(self):
        native_platform.forget_view()
        native_platform.view('x','idle',lambda:0)
        seen=[]
        def write():seen.append(native_platform.view('x','idle',lambda:1)[1])
        n.drops_view(write)()
        self.assertEqual(seen,[True],'dropped before the write')
        self.assertTrue(native_platform.view('x','idle',lambda:2)[1],'dropped after the write')
        native_platform.forget_view()


if __name__=='__main__':
    unittest.main()
