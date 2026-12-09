"""alpha12-25 GREEN matrix for «Вернуть как было» (PLAN-REVIEW X01-X17 subset that runs offline): ownership and liveness,
phase record and fences, staging, outcomes, Start blocker, package-guard twin parity, member policy and sidecar grammar with
the REAL Lua verifier, Lua deferral. Fixtures are real tar/gzip/sha256 files with valid backup names; flock/fd inheritance
uses real processes (Linux). NanoGPT corpus (restore_policy_nano_corpus.json) is used ONLY for Python/Lua parity, never as
expected verdicts (its expectations are unverified model output)."""
import contextlib
import fcntl
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from test_restore_recovery import (A,BOOT,GOOD,LUA,Root,archive,lua_verify,prepare,put,py_verify,run_prepared,rp,  # noqa: E402
                                   lifecycle)

OTHER_BOOT='11111111-2222-4333-8444-555555555555'


def current_boot():
    try:return Path('/proc/sys/kernel/random/boot_id').read_text().strip()
    except OSError:return None


def state(r,phase,boot=None,**extra):
    row={'schema':1,'op':'a'*32,'file':A,'sha256':hashlib.sha256(GOOD).hexdigest(),'phase':phase,'time':1.0}
    if boot:row['boot']=boot
    row.update(extra)
    (r.directory/rp.STATE).write_text(json.dumps(row))


def hold(r):
    fd=os.open(str(r.runtime/rp.OWNER_LOCK),os.O_RDWR|os.O_CREAT,0o600)
    fcntl.flock(fd,fcntl.LOCK_EX)
    return fd


class Ownership(unittest.TestCase):
    def setUp(self):
        self.r=Root();self.addCleanup(self.r.close);put(self.r.directory,A)
        (self.r.root/'proc').mkdir(exist_ok=True)

    def both(self):
        py=rp.owner_state(self.r.runtime,self.r.root/'proc');guard=lifecycle.restore_owner_state(self.r.root)
        self.assertEqual(py,guard,'restore_point and the embedded package guard agree')
        return py

    def test_live_lock_refuses_everything_destructive(self):
        (self.r.runtime/rp.RUNNING).write_text('{}');fd=hold(self.r);self.addCleanup(os.close,fd)
        self.assertEqual(self.both(),'live')
        self.assertEqual(prepare(self.r)[0],{'started':False,'code':'PREINSTALL-RESTORE-ALREADY-RUNNING'})
        self.assertTrue(rp.info({},self.r.directory,str(self.r.sysupgrade),self.r.runtime,self.r.root/'proc')['running'])
        self.assertEqual(rp.control_blocker(self.r.directory,self.r.runtime,self.r.root/'proc'),'PREINSTALL-RESTORE-ALREADY-RUNNING')

    def test_lock_held_without_marker_is_live(self):
        fd=hold(self.r);self.addCleanup(os.close,fd)
        self.assertEqual(self.both(),'live')

    def test_no_marker_no_lock_is_none_and_orphan_without_holder(self):
        self.assertEqual(self.both(),'none')
        (self.r.runtime/rp.RUNNING).write_text('{}')
        self.assertEqual(self.both(),'orphan')

    def test_legacy_run_and_left_sysupgrade_are_live(self):
        (self.r.runtime/rp.RUNNING).write_text('{}')
        for argv in (b'/usr/bin/python3\0/usr/lib/homensai-vpn/restore_point.py\0run\0'+A.encode()+b'\0',
                     b'/bin/sh\0/sbin/sysupgrade\0-r\0/var/run/homensai-vpn/restore-x.tar.gz\0'):
            with self.subTest(argv=argv[:30]):
                entry=self.r.root/'proc/77';entry.mkdir(exist_ok=True);(entry/'cmdline').write_bytes(argv)
                self.assertEqual(self.both(),'live')
                shutil.rmtree(entry)

    def test_unknown_owner(self):
        (self.r.runtime/rp.RUNNING).write_text('{}');(self.r.runtime/rp.OWNER_LOCK).mkdir()
        self.assertEqual(self.both(),'unknown')
        self.assertEqual(prepare(self.r,proc=self.r.root/'proc')[0]['code'],'PREINSTALL-RESTORE-ALREADY-RUNNING')
        self.assertIsNone(rp.control_blocker(self.r.directory,self.r.runtime,self.r.root/'proc'),'unknown does not block Start')

    def test_real_child_inherits_the_lock_without_a_gap(self):
        fd=rp._take_owner(self.r.runtime)
        child=subprocess.Popen([sys.executable,'-c','import time;time.sleep(30)'],pass_fds=(fd,),close_fds=True)
        try:
            os.close(fd)   # the parent's copy goes; the child keeps the same open file
            (self.r.runtime/rp.RUNNING).write_text('{}')
            self.assertEqual(self.both(),'live')
        finally:
            child.kill();child.wait()
        self.assertEqual(self.both(),'orphan','the kernel drops the lock with its last holder')

    def test_timeout_kills_the_whole_process_group(self):
        with tempfile.TemporaryDirectory() as temp:
            pidfile=Path(temp)/'pid'
            with self.assertRaises(subprocess.TimeoutExpired):
                rp._default_execute(['/bin/sh','-c','sleep 30 & echo $! > %s; wait'%pidfile],1)
            pid=int(pidfile.read_text())
            time.sleep(0.2)
            alive=True
            try:
                status=Path('/proc/%d/status'%pid).read_text()
                alive='State:\tZ' not in status
            except OSError:alive=False
            self.assertFalse(alive,'the grandchild (tar under sysupgrade) must not keep running')


class PhasesAndFences(unittest.TestCase):
    def setUp(self):
        self.r=Root();self.addCleanup(self.r.close);put(self.r.directory,A)
        self.proc=self.r.root/'proc';self.proc.mkdir(exist_ok=True)
        (self.proc/'sys/kernel/random').mkdir(parents=True);(self.proc/'sys/kernel/random/boot_id').write_text(BOOT+'\n')

    def apply(self,arguments=None,held=None):
        return prepare(self.r,arguments,held,proc=self.proc)

    def test_orphan_before_applying_is_reclaimed(self):
        reply,_op=self.apply();self.assertTrue(reply['started'])   # no child holds the lock: an orphan in PREPARING
        reply,_op=self.apply();self.assertTrue(reply['started'],reply)
        journal=(self.r.directory/rp.JOURNAL).read_text()
        self.assertIn('"reason":"orphan"',journal)

    def test_orphan_after_applying_needs_reconcile(self):
        state(self.r,'APPLYING',BOOT);(self.r.runtime/rp.RUNNING).write_text('{}')
        self.assertEqual(self.apply()[0]['code'],'PREINSTALL-RESTORE-RECONCILE-REQUIRED')
        info=rp.info({},self.r.directory,str(self.r.sysupgrade),self.r.runtime,self.proc)
        self.assertEqual((info['reconcile'],info['previous']['phase'],info['running']),(True,'APPLYING',False))
        reply,_op=self.apply({'confirm':True,'file':A,'reconcile':True});self.assertTrue(reply['started'],reply)
        self.assertIn('PREINSTALL-RESTORE-RECONCILED',(self.r.directory/rp.JOURNAL).read_text())

    def test_partial_survives_a_reboot_as_a_fence(self):
        for phase in ('APPLYING','FAILED_POSSIBLY_PARTIAL'):
            with self.subTest(phase=phase):
                state(self.r,phase,OTHER_BOOT)
                self.assertEqual(self.apply()[0]['code'],'PREINSTALL-RESTORE-RECONCILE-REQUIRED')

    def test_unreadable_record_is_a_fence(self):
        (self.r.directory/rp.STATE).write_text('{"schema":1,')
        self.assertEqual(self.apply()[0]['code'],'PREINSTALL-RESTORE-RECONCILE-REQUIRED')
        self.assertEqual(rp.info({},self.r.directory,str(self.r.sysupgrade),self.r.runtime,self.proc)['previous'],{'phase':'UNREADABLE'})

    def test_reboot_states(self):
        for phase in ('APPLIED','REBOOT_REQUESTED','APPLIED_REBOOT_FAILED'):
            with self.subTest(phase=phase):
                state(self.r,phase,BOOT)    # same boot: the reboot was not seen
                self.assertEqual(rp.control_blocker(self.r.directory,self.r.runtime,self.proc),'PREINSTALL-RESTORE-REBOOT-REQUIRED')
                self.assertEqual(self.apply()[0]['code'],'PREINSTALL-RESTORE-RECONCILE-REQUIRED')
                state(self.r,phase,OTHER_BOOT)   # booted since: complete
                self.assertIsNone(rp.control_blocker(self.r.directory,self.r.runtime,self.proc))
                self.assertNotIn('reconcile',rp.info({},self.r.directory,str(self.r.sysupgrade),self.r.runtime,self.proc))

    def test_failed_no_apply_and_pre_apply_other_boot_do_not_fence(self):
        for phase,boot in (('FAILED_NO_APPLY',BOOT),('WAITING',OTHER_BOOT),('VERIFYING',OTHER_BOOT)):
            with self.subTest(phase=phase):
                state(self.r,phase,boot)
                self.assertEqual(rp.classify(rp.read_state(self.r.directory),BOOT,'none'),'none')

    def test_failed_reconcile_puts_the_unresolved_record_back(self):
        # G12 P2-1: a reconcile attempt that fails before APPLYING replaced nothing: the fence / reboot block stays
        for phase,blocker in (('APPLIED_REBOOT_FAILED','PREINSTALL-RESTORE-REBOOT-REQUIRED'),('FAILED_POSSIBLY_PARTIAL',None)):
            with self.subTest(phase=phase):
                state(self.r,phase,BOOT)
                def stop(request_source):raise OSError('lock')
                reply=rp.apply({'confirm':True,'file':A,'reconcile':True},self.r.directory,self.r.runtime,self.r.persist,
                               lock=contextlib.nullcontext(),stop=stop,spawn=lambda *a:None,maintenance=lambda:None,
                               sysupgrade=str(self.r.sysupgrade),now=1.0,proc=self.proc)
                self.assertEqual(reply['code'],'PREINSTALL-RESTORE-STOP-FAILED')
                self.assertEqual(rp.read_state(self.r.directory)['phase'],phase)
                self.assertEqual(rp.control_blocker(self.r.directory,self.r.runtime,self.proc),blocker)
                self.assertEqual(self.apply()[0]['code'],'PREINSTALL-RESTORE-RECONCILE-REQUIRED')

    def test_orphan_reconcile_run_keeps_the_previous_record_visible(self):
        state(self.r,'FAILED_POSSIBLY_PARTIAL',BOOT)
        reply,_op=self.apply({'confirm':True,'file':A,'reconcile':True});self.assertTrue(reply['started'])
        # the run died in PREPARING (no owner): the earlier partial state is still the truth
        self.assertEqual(rp.classify(rp.read_state(self.r.directory),BOOT,'none'),'fence')
        journal=(self.r.directory/rp.JOURNAL).read_text().splitlines()
        self.assertIn('PREINSTALL-RESTORE-RECONCILED',journal[-2]+journal[-1])

    def test_unicode_digit_names_are_not_copies(self):
        (self.r.directory/'backup-٢٠٢٦١١١٤-101500.tar.gz').write_bytes(GOOD)
        self.assertEqual(rp.inspect(self.r.directory)['file'],A)

    def test_failed_stop_leaves_nothing_behind(self):
        def stop(request_source):raise OSError('lock')
        reply=rp.apply({'confirm':True,'file':A},self.r.directory,self.r.runtime,self.r.persist,lock=contextlib.nullcontext(),stop=stop,
                       spawn=lambda *a:None,maintenance=lambda:None,sysupgrade=str(self.r.sysupgrade),now=1.0,proc=self.proc)
        self.assertEqual(reply['code'],'PREINSTALL-RESTORE-STOP-FAILED')
        self.assertEqual(rp.read_state(self.r.directory)['phase'],'FAILED_NO_APPLY')
        self.assertFalse((self.r.runtime/rp.RUNNING).exists())
        self.assertEqual([n for n in os.listdir(self.r.runtime) if n.endswith('.tar.gz')],[])
        self.assertEqual(rp.owner_state(self.r.runtime,self.proc),'none')

    def test_no_sysupgrade_without_a_durable_applying_record(self):
        reply,op=self.apply();calls=[]
        real=rp.write_state
        def write_state(row,directory=None):
            if row.get('phase')=='APPLYING':raise OSError('ENOSPC')
            return real(row,directory)
        with patch.object(rp,'write_state',side_effect=write_state):
            code=run_prepared(self.r,op,lambda argv,timeout,**_:calls.append(argv) or 0)
        self.assertEqual(code,'PREINSTALL-RESTORE-FAILED');self.assertEqual(calls,[])

    def test_a1227_failed_applying_write_puts_the_earlier_unresolved_record_back(self):
        # a12-27 finding 2: the earlier record ('previous') was dropped from the in-memory state BEFORE the APPLYING write; when that write
        # failed, FAILED_NO_APPLY was built from the stripped state and the earlier fence / reboot record was lost
        state(self.r,'FAILED_POSSIBLY_PARTIAL',BOOT)
        reply,op=self.apply({'confirm':True,'file':A,'reconcile':True});self.assertTrue(reply['started'],reply)
        calls=[];real=rp.write_state
        def write_state(row,directory=None):
            if row.get('phase')=='APPLYING':raise OSError('ENOSPC')
            return real(row,directory)
        with patch.object(rp,'write_state',side_effect=write_state):
            run_prepared(self.r,op,lambda argv,timeout,**_:calls.append(argv) or 0)
        self.assertEqual(calls,[])
        self.assertEqual(rp.read_state(self.r.directory)['phase'],'FAILED_POSSIBLY_PARTIAL')

    def test_sysupgrade_timeout_is_possibly_partial(self):
        reply,op=self.apply()
        def execute(argv,timeout,**_):
            if argv[0]==str(self.r.sysupgrade):raise subprocess.TimeoutExpired(argv,timeout)
            return 0
        self.assertEqual(run_prepared(self.r,op,execute),'PREINSTALL-RESTORE-POSSIBLY-PARTIAL')
        self.assertEqual(rp.read_state(self.r.directory)['reason'],'sysupgrade-r rc=timeout')

    def test_sync_failure_still_reboots_and_is_recorded(self):
        reply,op=self.apply();calls=[]
        def execute(argv,timeout,**_):
            calls.append(argv[0])
            return 1 if argv[0]=='sync' else 0
        self.assertEqual(run_prepared(self.r,op,execute),'PREINSTALL-RESTORE-REBOOTING')
        self.assertEqual(calls[-2:],['sync','reboot'])
        self.assertEqual(rp.read_state(self.r.directory)['sync'],1)

    def test_excluded_members_are_left_out_of_the_staged_archive(self):
        body=archive(['etc/config/network','root/homensai-preinstall/restore-journal.log'])
        put(self.r.directory,A,body)
        reply,op=self.apply();self.assertTrue(reply['started'],reply)
        row=rp.read_state(self.r.directory);self.assertEqual(row['excluded'],1)
        import gzip
        with tarfile.open(fileobj=io.BytesIO(gzip.decompress(rp.stage_path(self.r.runtime,op).read_bytes()))) as tar:
            self.assertEqual(tar.getnames(),['etc/config/network'])

    def test_symlinked_sidecar_is_refused(self):
        side=self.r.directory/(A+'.sha256');side.unlink();side.symlink_to(self.r.root/'elsewhere')
        self.assertEqual(py_verify(self.r.directory,A)['reason'],'sidecar')


class PackageGuard(unittest.TestCase):
    """X01/X15: the real lifecycle_guard.main refuses over a live/unknown restore and passes over an orphan."""
    def setUp(self):
        self.r=Root();self.addCleanup(self.r.close)
        (self.r.root/'proc/sys/kernel/random').mkdir(parents=True)
        (self.r.root/'proc/sys/kernel/random/boot_id').write_text(BOOT+'\n');(self.r.root/'proc/uptime').write_text('321.5 100.0\n')
        for target in (patch.object(lifecycle,'ROOT',self.r.root),patch.object(lifecycle,'control_lock',return_value=contextlib.nullcontext())):
            target.start();self.addCleanup(target.stop)

    def guard(self,action='upgrade'):
        with patch.object(lifecycle,'snapshot',return_value=({},{},{},{},{},False)),patch.object(lifecycle,'assess',return_value=None),\
                patch.object(lifecycle.subprocess,'run') as run,patch('sys.stderr',new_callable=io.StringIO) as err,\
                patch('sys.stdout',new_callable=io.StringIO):
            run.return_value.returncode=0
            try:lifecycle.main(action);code=0
            except SystemExit as exit_:code=exit_.code
        return code,err.getvalue()

    def test_orphan_does_not_block_and_lock_does(self):
        (self.r.runtime/rp.RUNNING).write_text('{}')
        self.assertEqual(self.guard()[0],0,'an orphan marker never locks package operations out')
        fd=hold(self.r);self.addCleanup(os.close,fd)
        code,err=self.guard();self.assertEqual(code,1);self.assertIn('LIFECYCLE-RESTORE-IN-PROGRESS',err)

    def test_hooks_embed_the_restore_rule(self):
        mk=(HERE.parent/'package-hooks.mk').read_text(encoding='utf-8')
        self.assertIn('LIFECYCLE-RESTORE-IN-PROGRESS',mk)


SIDECARS=[  # (text, verdict) - my own corpus of the F06 grammar
    ('{d}','ok'),('{d}\n','ok'),('{d}\r\n','ok'),('{d}  {n}\n','ok'),('{d} *{n}\n','ok'),('{d}  /root/homensai-preinstall/{n}\n','ok'),
    ('{d}\t{n}\n','ok'),('{d}  {n}   \n','ok'),('{d}   \n','ok'),('{d}  other.tar.gz\n','sidecar'),('{D}\n','sidecar'),
    ('{d63}\n','sidecar'),('{d}0\n','sidecar'),('{d}  {n}\n# comment one\n# comment two\n','sidecar'),('{d}\n\n','sidecar'),
    ('{d}  {n}\n# one comment\n','sidecar'),('','sidecar'),('﻿{d}\n','sidecar'),('{d}\x00\n','sidecar'),('{d}  {n}x\n','sidecar'),
    ('{d}  é{n}\n','sidecar'),('{d}  {pad}\n','sidecar'),('{d}  {n}\r\n\r\n','sidecar')]


@unittest.skipUnless(LUA,'lua5.1 required')
class SidecarParity(unittest.TestCase):
    def test_grammar_both_twins(self):
        digest=hashlib.sha256(GOOD).hexdigest()
        for template,verdict in SIDECARS:
            text=template.format(d=digest,D=digest.upper(),d63=digest[:63],n=A,pad='x'*4100)
            with self.subTest(text=text[:90]):
                with tempfile.TemporaryDirectory() as temp:
                    path=Path(temp)/A;path.write_bytes(GOOD);Path(str(path)+'.sha256').write_bytes(text.encode('utf-8'))
                    py=py_verify(Path(temp),A);lua=lua_verify(Path(temp),A)
                    self.assertEqual(py['code'] is None,verdict=='ok',(verdict,py))
                    if verdict!='ok':self.assertEqual(py['reason'],'sidecar')
                    self.assertEqual((py['code'],py['reason']),(lua.get('code'),lua.get('reason')),('twins differ',py,lua))
                    self.assertEqual(rp.sidecar_digest(text.encode('utf-8'),A) is not None,verdict=='ok')

    def test_wrong_digest_is_checksum_in_both(self):
        with tempfile.TemporaryDirectory() as temp:
            put(temp,A,GOOD,'0'*64+'\n')
            py=py_verify(Path(temp),A);lua=lua_verify(Path(temp),A)
            self.assertEqual((py['reason'],lua.get('reason')),('checksum','checksum'))


MEMBERS=[  # (members, python verdict: None or reason)
    (['etc/config/network'],None),(['./etc/config/network'],None),
    ([('etc','dir'),('etc/config','dir'),'etc/config/network'],None),([('.','dir'),'etc/config/network'],None),
    (['etc/config/network',('etc/localtime','symlink','','/tmp/localtime')],None),
    (['etc/config/a',('etc/b','hardlink','','etc/config/a')],None),
    (['etc/config/network','root/homensai-preinstall/restore-journal.log'],None),
    (['../etc/config/network'],'member'),(['././etc/config/network'],'member'),(['/etc/config/network'],'member'),
    (['etc//config/network'],'member'),(['etc/./config/network'],'member'),(['etc/config/a','etc/config/a'],None),(['etc/config/n','etc/uhttpd.crt','etc/uhttpd.key','etc/uhttpd.crt','etc/uhttpd.key'],None),
    ([('etc/config','dir'),'etc/config/a',('etc/config','dir')],'member'),(['etc/config/n','etc/x',('etc/x','symlink','','passwd')],'member'),
    (['etc/config/a','./etc/config/a'],None),([('etc/config/a','symlink','','/tmp/x')],'member'),
    (['etc/config/n',('etc/lnk','symlink','','/root'),'etc/lnk/pwned'],'member'),(['etc/config/n',('etc/fifo','fifo')],'member'),
    (['etc/config/n',('etc/h','hardlink','','etc/missing')],'member'),(['etc/config/n',('etc/h','hardlink','','../etc/shadow')],'member'),
    (['etc/config/a\\b'],'member'),(['etc/config/a\nb'],'member'),(['etc/config/n','etc/rc.d/../../tmp/x'],'member'),
    (['etc/config/n','tmp/x'],'protected'),(['etc/config/n','var/run/homensai-vpn/restore-state.json'],'protected'),
    (['etc/config/n','usr/lib/homensai-vpn/agent.py'],'protected'),(['etc/config/n','etc/init.d/homensai-vpn'],'protected'),
    (['etc/config/n','varx/ok'],None),(['etc/config/a',('etc/x','hardlink','','etc/config')],'member'),
    ([('etc/config','dir'),('etc/config/sub','dir')],'archive'),(['etc/config/n',('usr/bin/x','suid')],'member'),
    (['etc/config/n','etc/homensai-vpn/keys.local/k1','etc/homensai-vpn/chain.jsonl'],None),
    (['etc/config/n','etc/homensai-vpn/keys/701cdf098a0f849f'],'protected'),(['etc/config/n','usr/sbin/homensai-vpn-diag'],'protected'),
    (['etc/config/n','www/luci-static/resources/view/homensai-vpn/dashboard237.js'],'protected'),
    (['etc/config/homensai_vpn','etc/homensai-vpn/native-history.json'],None),([('etc/config','dir')],'archive'),(['etc/passwd'],'archive'),
    ([('./','dir')],'archive')]


def spec(item):
    if isinstance(item,str):return (item,)
    name,kind=item[0],item[1]
    if kind in ('symlink','hardlink'):return (name,kind,None,item[3])
    return (name,kind)


@unittest.skipUnless(LUA,'lua5.1 required')
class MemberPolicy(unittest.TestCase):
    def verdicts(self,members):
        with tempfile.TemporaryDirectory() as temp:
            put(temp,A,archive([spec(m) for m in members]))
            return py_verify(Path(temp),A),lua_verify(Path(temp),A)

    def test_shared_policy(self):
        for members,want in MEMBERS:
            with self.subTest(members=members):
                py,lua=self.verdicts(members)
                self.assertEqual(py['reason'] if py['code'] else None,want,py)
                kinds={m[1] for m in members if not isinstance(m,str)}-{'file','dir'}
                if lua.get('deferred'):
                    # Lua answers READY itself; links/special members and every member-policy refusal go to Python
                    self.assertTrue(kinds or py['code'],'Lua deferred a plain archive Python accepts: %r'%(members,))
                else:
                    self.assertEqual((py['code'],py['reason']),(lua.get('code'),lua.get('reason')),('twins differ',members,py,lua))

    def test_member_count_bound(self):
        names=['etc/config/n']+['etc/f%05d'%i for i in range(rp.MAX_MEMBERS)]
        with tempfile.TemporaryDirectory() as temp:
            put(temp,A,archive(names))
            self.assertEqual(py_verify(Path(temp),A)['reason'],'size')

    def test_nano_corpus_parity_only(self):
        corpus=json.loads((HERE/'restore_policy_nano_corpus.json').read_text(encoding='utf-8'))
        compared=0
        for case in corpus['members']:
            members=[]
            for m in case['names']:
                kind=m.get('type','file')
                if kind not in ('file','dir','symlink','hardlink','fifo'):kind='file'
                members.append((m['name'],kind,None,m.get('link') or '') if kind in ('symlink','hardlink') else (m['name'],kind))
            try:body=archive(members)
            except (ValueError,UnicodeError,tarfile.TarError):continue
            with self.subTest(case=case['id']):
                with tempfile.TemporaryDirectory() as temp:
                    put(temp,A,body)
                    py=py_verify(Path(temp),A);lua=lua_verify(Path(temp),A)
                    if not lua.get('deferred'):
                        self.assertEqual((py['code'],py['reason']),(lua.get('code'),lua.get('reason')),('twins differ',case,py,lua))
                    compared+=1
        self.assertGreater(compared,30)


@unittest.skipUnless(LUA,'lua5.1 required')
class LuaDeferral(unittest.TestCase):
    """N7: Lua answers restore_info only when it can decide exactly like Python."""
    def info(self,r):
        out=subprocess.run([LUA,str(HERE/'lua/restore_verify_cli.lua'),'info',str(r.directory),str(r.runtime),str(r.sysupgrade)],
                           stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=60,env=dict(os.environ,TMPDIR=str(r.root)))
        self.assertEqual(out.returncode,0,out.stderr[-300:])
        return json.loads(out.stdout.decode())

    def test_defer_and_answer(self):
        r=Root();self.addCleanup(r.close);put(r.directory,A)
        reply=self.info(r);self.assertEqual(reply['code'],'PREINSTALL-RESTORE-READY')
        py=rp.info({},r.directory,str(r.sysupgrade),r.runtime)
        for key in ('code','available','file','checksum','sha256','running','count'):self.assertEqual(reply.get(key),py.get(key),key)
        (r.runtime/rp.RUNNING).write_text('{}');self.assertTrue(self.info(r).get('deferred'));(r.runtime/rp.RUNNING).unlink()
        boot=current_boot()
        for phase,b,deferred in (('APPLYING',OTHER_BOOT,True),('FAILED_POSSIBLY_PARTIAL',OTHER_BOOT,True),('FAILED_NO_APPLY',None,False),
                                 ('REBOOT_REQUESTED',OTHER_BOOT,False),('REBOOT_REQUESTED',boot,True),('WAITING',None,False)):
            with self.subTest(phase=phase,boot=b):
                state(r,phase,b)
                self.assertEqual(bool(self.info(r).get('deferred')),deferred)
                pykind=rp.classify(rp.read_state(r.directory),boot,'none')
                self.assertEqual(pykind=='fence',deferred,'Lua defers exactly when Python fences')
        (r.directory/rp.STATE).write_text('not json');self.assertTrue(self.info(r).get('deferred'))


if __name__=='__main__':
    unittest.main()
