"""alpha12-25 «Вернуть как было» recovery invariants (F01-F07 of the alpha12-24 security cross-review, PLAN-REVIEW.md).

Desired-behaviour regressions with valid fixtures: backup names in the real backup-YYYYMMDD-HHMMSS.tar.gz form, real
tar/gzip/sha256 files, the real lifecycle_guard.main with a fake root, and the REAL Lua verifier (lua5.1 subprocess,
tests/lua/restore_verify_cli.lua) for the twin verdicts. Every test fails on alpha12-24 because of the defect it names,
not because of an import or fixture error (G02 log: docs/handoff/ALPHA12-25-EVIDENCE/red-*.log)."""
import contextlib
import gzip
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
LIB=HERE.parent/'files/usr/lib/homensai-vpn'
sys.path.insert(0,str(LIB))
import restore_point as rp  # noqa: E402
import lifecycle_guard as lifecycle  # noqa: E402

A='backup-20261113-101500.tar.gz'
B='backup-20261114-101500.tar.gz'
BOOT='0f0e0d0c-0b0a-4908-8706-050403020100'
LUA=shutil.which('lua5.1') or shutil.which('lua')


def member(name,kind='file',data=None,link=''):
    item=tarfile.TarInfo(name);item.mtime=1700000000
    if kind=='dir':item.type=tarfile.DIRTYPE;return item,None
    if kind=='symlink':item.type=tarfile.SYMTYPE;item.linkname=link;return item,None
    if kind=='hardlink':item.type=tarfile.LNKTYPE;item.linkname=link;return item,None
    if kind=='fifo':item.type=tarfile.FIFOTYPE;return item,None
    if kind=='suid':item.mode=0o4755
    data=data if data is not None else ('config %s\n'%name).encode()
    item.size=len(data);return item,io.BytesIO(data)


def archive(members):
    raw=io.BytesIO()
    with tarfile.open(fileobj=raw,mode='w',format=tarfile.GNU_FORMAT) as tar:
        for spec in members:
            spec=(spec,) if isinstance(spec,str) else spec
            item,stream=member(*spec);tar.addfile(item,stream)
    return gzip.compress(raw.getvalue(),mtime=0)


GOOD=archive(['etc/config/network','etc/config/wireless'])


def put(directory,name,body=GOOD,sidecar='bare'):
    path=Path(directory)/name;path.write_bytes(body)
    digest=hashlib.sha256(body).hexdigest()
    text={'bare':digest+'\n','named':digest+'  '+name+'\n','none':None}.get(sidecar,sidecar)
    if text is not None:Path(str(path)+'.sha256').write_bytes(text.encode() if isinstance(text,str) else text)
    return path


class Root:
    """A temporary fake root: preinstall copies, runtime, persist."""
    def __init__(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.directory=self.root/'root/homensai-preinstall';self.directory.mkdir(parents=True)
        self.runtime=self.root/'var/run/homensai-vpn';self.runtime.mkdir(parents=True)
        self.persist=self.root/'etc/homensai-vpn';self.persist.mkdir(parents=True)
        self.sysupgrade=self.root/'sysupgrade';self.sysupgrade.write_text('#!/bin/sh\n')

    def close(self):self.temp.cleanup()


def lua_verify(directory,name):
    out=subprocess.run([LUA,str(HERE/'lua/restore_verify_cli.lua'),'verify',str(directory),name],stdout=subprocess.PIPE,
                       stderr=subprocess.PIPE,timeout=60,env=dict(os.environ,TMPDIR=str(directory)))
    if out.returncode:raise AssertionError('lua failed: %r'%out.stderr[-400:])
    return json.loads(out.stdout.decode())


def py_verify(directory,name):
    entry=rp.inspect(directory)
    if not entry or entry['file']!=name:return {'code':'NO-ENTRY'}
    code,details=rp.verify(entry,directory)
    return {'code':code,'reason':details.get('reason'),'checksum':details.get('checksum')}


class F01Exclusion(unittest.TestCase):
    """A package operation never starts while a restore owns the router (both orders; the restore side already refuses a
    live maintenance marker under the same control lock)."""
    def setUp(self):
        self.r=Root();self.addCleanup(self.r.close)
        (self.r.root/'proc/sys/kernel/random').mkdir(parents=True)
        (self.r.root/'proc/sys/kernel/random/boot_id').write_text(BOOT+'\n')
        (self.r.root/'proc/uptime').write_text('321.5 100.0\n')
        for target in (patch.object(lifecycle,'ROOT',self.r.root),patch.object(lifecycle,'control_lock',return_value=contextlib.nullcontext())):
            target.start();self.addCleanup(target.stop)

    def live_restore(self):
        (self.r.runtime/rp.RUNNING).write_text(json.dumps({'time':1.0,'file':A}))
        entry=self.r.root/'proc/4242';entry.mkdir()
        (entry/'cmdline').write_bytes(b'/usr/bin/python3\0/usr/lib/homensai-vpn/restore_point.py\0run\0'+A.encode()+b'\0')

    def guard(self,action):
        with patch.object(lifecycle,'snapshot',return_value=({},{},{},{},{},False) if action!='check' else ({},{},{},{},{})),\
                patch.object(lifecycle,'assess',return_value=None),patch.object(lifecycle.subprocess,'run') as run,\
                patch('sys.stderr',new_callable=io.StringIO) as err,patch('sys.stdout',new_callable=io.StringIO):
            run.return_value.returncode=0
            try:lifecycle.main(action);code=0
            except SystemExit as exit_:code=exit_.code
        return code,err.getvalue()

    def test_package_hooks_refuse_while_a_restore_runs(self):
        self.live_restore()
        for action in ('check','upgrade','prepare'):
            with self.subTest(action=action):
                code,err=self.guard(action)
                self.assertEqual(code,1,'a package operation must not start over a live restore')
                self.assertIn('LIFECYCLE-RESTORE-IN-PROGRESS',err)
                self.assertFalse((self.r.persist/'maintenance.json').exists(),'a refusal removes the maintenance mark')


def prepare(r,arguments=None,held=None,**kwargs):
    """restore_apply through the real code; the spawned run is captured as (name, op). held: a list that keeps a dup of the
    inherited owner lock open (the living child)."""
    spawned=[]
    def spawn(name,*rest):
        spawned.append((name,)+tuple(rest))
        if held is not None and len(rest)==2:held.append(os.dup(rest[1]))
    reply=rp.apply(arguments or {'confirm':True,'file':A},r.directory,r.runtime,r.persist,lock=contextlib.nullcontext(),
                   stop=lambda request_source:None,spawn=spawn,maintenance=lambda:None,sysupgrade=str(r.sysupgrade),now=1000.0,**kwargs)
    op=spawned[0][1] if spawned and len(spawned[0])>1 else None
    return reply,op


def run_prepared(r,op,execute,sleep=lambda s:None):
    extra={'op':op} if op else {}
    return rp.run(A,r.directory,r.runtime,r.persist,str(r.sysupgrade),sleep=sleep,execute=execute,
                  notify_fn=lambda name,saved:'TELEGRAM-OFF',prune=lambda:([],[]),**extra)


class F02ExactArchive(unittest.TestCase):
    """The copy the owner confirmed is the copy that is verified and restored."""
    def setUp(self):
        self.r=Root();self.addCleanup(self.r.close)
        put(self.r.directory,A)
        self.restored=[]

    def execute(self,argv,timeout,**_):
        if argv[0]==str(self.r.sysupgrade):self.restored.append(gzip.decompress(Path(argv[2]).read_bytes()))
        return 0

    def test_new_copy_b_during_the_wait_and_corrupt_a(self):
        reply,op=prepare(self.r)
        self.assertTrue(reply.get('started'),reply)
        def sleep(seconds):
            put(self.r.directory,B)                                     # a newer whole copy appears
            (self.r.directory/A).write_bytes(b'\x1f\x8b corrupted')      # the confirmed copy is damaged
        run_prepared(self.r,op,self.execute,sleep)
        for body in self.restored:
            with tarfile.open(fileobj=io.BytesIO(body)) as tar:
                self.assertEqual(sorted(tar.getnames()),['etc/config/network','etc/config/wireless'],
                                 'only the verified members of the confirmed copy may be restored')

    def test_confirmed_sha256_binding(self):
        reply,_op=prepare(self.r,{'confirm':True,'file':A,'sha256':'0'*64})
        self.assertEqual(reply,{'started':False,'code':'PREINSTALL-RESTORE-COPY-CHANGED'})
        info=rp.info({},self.r.directory,str(self.r.sysupgrade),self.r.runtime)
        reply,_op=prepare(self.r,{'confirm':True,'file':A,'sha256':info['sha256'],'reconcile':False})
        self.assertTrue(reply['started'],reply)


class F03Liveness(unittest.TestCase):
    """A marker without a living owner (crash before cleanup) does not block a restore for the rest of the boot. An
    alpha12-24 marker (no phase record) may have reached sysupgrade -r: the owner confirms reconcile, it is never replayed
    silently (refined contract, PLAN-REVIEW F03/F05)."""
    def test_orphan_marker_without_owner_does_not_block_apply(self):
        r=Root();self.addCleanup(r.close);put(r.directory,A)
        (r.runtime/rp.RUNNING).write_text(json.dumps({'time':1.0,'file':A}))   # its process died; nothing holds it
        reply,_op=prepare(r)
        self.assertEqual(reply.get('code'),'PREINSTALL-RESTORE-RECONCILE-REQUIRED',reply)
        reply,_op=prepare(r,{'confirm':True,'file':A,'reconcile':True})
        self.assertEqual(reply.get('code'),'PREINSTALL-RESTORE-STARTED',reply)


class RunOutcomes(unittest.TestCase):
    def setUp(self):
        self.r=Root();self.addCleanup(self.r.close);put(self.r.directory,A)
        (self.r.persist/'auto-resume.json').write_text('{"enabled":true,"time":1}')
        self.calls=[]

    def run_restore(self,rc):
        reply,op=prepare(self.r)
        self.assertTrue(reply.get('started'),reply)
        (self.r.persist/'auto-resume.json').write_text('{"enabled":true,"time":1}')
        def execute(argv,timeout,**_):
            name='sysupgrade' if argv[0]==str(self.r.sysupgrade) else argv[0]
            self.calls.append(name)
            if name=='sysupgrade':(self.r.persist/'partial.conf').write_text('half')  # extraction started
            value=rc.get(name,0)
            if isinstance(value,Exception):raise value
            return value
        return run_prepared(self.r,op,execute)

    def test_f04_failed_reboot_is_not_rebooting(self):
        for rc in ({'reboot':1},{'reboot':OSError('reboot')}):
            with self.subTest(rc=rc):
                self.setUp()
                code=self.run_restore(rc)
                self.assertEqual(code,'PREINSTALL-RESTORE-REBOOT-FAILED')
                self.assertEqual(rp.journal_last(self.r.directory)['code'],'PREINSTALL-RESTORE-REBOOT-FAILED')

    def test_f05_failed_sysupgrade_after_extraction_is_possibly_partial(self):
        code=self.run_restore({'sysupgrade':1})
        self.assertEqual(code,'PREINSTALL-RESTORE-POSSIBLY-PARTIAL')
        self.assertEqual(rp.journal_last(self.r.directory)['code'],'PREINSTALL-RESTORE-POSSIBLY-PARTIAL')
        self.assertFalse((self.r.persist/'auto-resume.json').exists(),'Auto never resumes by itself after a started restore')


@unittest.skipUnless(LUA,'lua5.1 required (both canonical images have it)')
class TwinVerdicts(unittest.TestCase):
    def verdicts(self,body,sidecar='bare'):
        with tempfile.TemporaryDirectory() as temp:
            put(temp,A,body,sidecar)
            return py_verify(Path(temp),A),lua_verify(Path(temp),A)

    def test_f06_two_comment_lines_sidecar_same_verdict(self):
        digest=hashlib.sha256(GOOD).hexdigest()
        py,lua=self.verdicts(GOOD,digest+'  '+A+'\n# comment one\n# comment two\n')
        self.assertEqual(py['code'],lua.get('code'),(py,lua))

    def test_f07_parent_traversal_member_is_refused_by_both(self):
        for names in (['../etc/config/network'],['././etc/config/network'],['etc/config/network','../../root/x']):
            with self.subTest(names=names):
                py,lua=self.verdicts(archive(names))
                self.assertEqual(py['code'],'PREINSTALL-RESTORE-COPY-DAMAGED',py)
                self.assertTrue(lua.get('deferred') or lua.get('code')==py['code'],(py,lua))


if __name__=='__main__':
    unittest.main()
