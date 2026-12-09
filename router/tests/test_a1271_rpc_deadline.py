"""a12-71 pairret (stand 71e 23.11.2026): `/usr/bin/python3 agent.py call status`, parent `rpcd -s ... -t 30`, stayed 5.7 h in state S holding 43 MB (MemAvailable
fell to 55 MB; stdin/stdout/stderr were pipes). rpcd drops a call after 30 s but does not kill the process, and rpc() read its request from stdin until EOF -
a write end that is never closed blocked it for ever. Now: the request is read with a deadline (every method) and the read methods end by SIGALRM
(HARD_READ_METHODS); the wizard's background save (~72 s by design) is never cut."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import unittest

HERE=Path(__file__).resolve().parent
LIB=HERE.parent/'files/usr/lib/homensai-vpn'
sys.path.insert(0,str(LIB))
import agent  # noqa: E402


class RequestRead(unittest.TestCase):
    def test_a_pipe_that_is_never_closed_ends_the_read(self):
        r,w=os.pipe()
        try:
            with os.fdopen(r,'rb',buffering=0) as stream:
                began=time.monotonic()
                with self.assertRaises(OSError):agent.read_request(65536,seconds=1,stream=stream)
                self.assertLess(time.monotonic()-began,4.0)
        finally:os.close(w)

    def test_a_request_with_an_end_is_read_whole(self):
        r,w=os.pipe()
        os.write(w,b'{"a":1}');os.close(w)
        with os.fdopen(r,'rb',buffering=0) as stream:
            self.assertEqual(agent.read_request(65536,seconds=5,stream=stream),b'{"a":1}')

    def test_the_limit_is_kept(self):
        r,w=os.pipe()
        os.write(w,b'x'*100);os.close(w)
        with os.fdopen(r,'rb',buffering=0) as stream:
            self.assertEqual(len(agent.read_request(10,seconds=5,stream=stream)),11)

    def test_a_request_file_and_an_empty_stdin_end_at_once(self):
        with open(os.devnull,'rb',buffering=0) as stream:
            self.assertEqual(agent.read_request(65536,seconds=5,stream=stream),b'')

    def test_an_in_memory_stream_is_read_as_before(self):
        import io
        self.assertEqual(agent.read_request(65536,stream=io.BytesIO(b'{}')),b'{}')

    def test_call_answers_system_001_for_a_request_that_never_ends(self):
        """the whole path: call('status') with a stdin that stays open ends with the JSON line, not a hang"""
        code=("import sys;sys.path.insert(0,%r);import agent;agent.RPC_DEADLINE=1;"
              "agent.read_request.__defaults__=(1,None);"
              "sys.exit(agent.call('status'))")%str(LIB)
        r,w=os.pipe()
        try:
            began=time.monotonic()
            done=subprocess.run([sys.executable,'-c',code],stdin=r,capture_output=True,timeout=20)
            self.assertLess(time.monotonic()-began,15.0)
        finally:
            os.close(r);os.close(w)
        self.assertEqual(done.returncode,1)
        self.assertEqual(json.loads(done.stdout.decode().strip().splitlines()[-1]),{'error':'SYSTEM-001'})
        self.assertIn(b'RPC-DEADLINE',done.stderr)


class HardDeadline(unittest.TestCase):
    def run_child(self,body):
        code="import sys;sys.path.insert(0,%r);import agent,time,os\n%s"%(str(LIB),body)
        r,w=os.pipe()
        try:
            began=time.monotonic()
            done=subprocess.run([sys.executable,'-c',code],stdin=r,capture_output=True,timeout=20)
            took=time.monotonic()-began
        finally:
            os.close(r);os.close(w)
        return done,took

    def test_a_process_that_waits_for_anything_ends_with_the_json_line(self):
        done,took=self.run_child("agent.arm_rpc_deadline(1,'status')\ntime.sleep(60)")
        self.assertLess(took,10.0);self.assertEqual(done.returncode,1)
        self.assertEqual(json.loads(done.stdout.decode().strip()),{'error':'SYSTEM-001'});self.assertIn(b'RPC-DEADLINE: status',done.stderr)

    def test_a_blocking_stdin_read_ends_too(self):
        done,took=self.run_child("agent.arm_rpc_deadline(1,'status')\nsys.stdin.buffer.read()")
        self.assertLess(took,10.0);self.assertEqual(done.returncode,1)

    def test_a_blocking_lock_ends_too(self):
        body=("import fcntl,tempfile\nf=open(os.path.join(tempfile.mkdtemp(),'l'),'w')\nfcntl.flock(f,fcntl.LOCK_EX)\n"
              "g=open(f.name,'w')\nagent.arm_rpc_deadline(1,'status')\nfcntl.flock(g,fcntl.LOCK_EX)\n")
        done,took=self.run_child(body)
        # flock on the same process's second descriptor blocks (different open file description)
        self.assertLess(took,10.0);self.assertEqual(done.returncode,1)

    def test_a_call_that_finishes_in_time_is_not_touched(self):
        done,took=self.run_child("agent.arm_rpc_deadline(5,'status')\nprint('ok');signal=agent.signal;signal.alarm(0)")
        self.assertEqual(done.returncode,0);self.assertEqual(done.stdout.decode().strip(),'ok')


class WhichMethods(unittest.TestCase):
    def test_the_bound_is_below_rpcd_and_the_read_methods_have_it(self):
        self.assertLess(agent.RPC_DEADLINE,30,'rpcd -t 30 drops the call after 30 s')
        for method in ('status','events','history','inventory','auto_live','speed_live','scan','list'):
            self.assertIn(method,agent.HARD_READ_METHODS)

    def test_the_long_methods_are_never_cut(self):
        """the wizard's background save runs ~72 s by design (rpcd script, E-2); restores, speed tests and setup saves are not read methods"""
        for method in ('setup_onboarding','setup_onboarding_skip','restore_apply','speed_start','setup_system','native_start','channel_import'):
            self.assertNotIn(method,agent.HARD_READ_METHODS)

    def test_main_arms_the_deadline_for_exactly_these(self):
        text=(LIB/'agent.py').read_text(encoding='utf-8')
        self.assertIn("if args.action == 'list' or args.method in HARD_READ_METHODS:arm_rpc_deadline(",text)
        self.assertIn('request = read_request(limit)',text)
        self.assertEqual(text.count('sys.stdin.buffer.read(limit+1)'),0,'no unbounded stdin read is left in rpc()')


if __name__=='__main__':unittest.main()
