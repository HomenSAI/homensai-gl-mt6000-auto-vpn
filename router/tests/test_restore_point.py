"""R6 «Вернуть как было» (restore_point.py): the shared cases (restore_point_cases.json, also run by
lua/test_restore_point.lua), the restore_apply action (control lock, the owner's Stop, journal, detached run) and the run
(sysupgrade -r, no resume marker, reboot; honest failure), the RPC list and the ACL."""
import contextlib
import gzip
import hashlib
import io
import json
import os
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

HERE=Path(__file__).resolve().parent
LIB=HERE.parent/'files/usr/lib/homensai-vpn'
sys.path.insert(0,str(LIB))
import restore_point as rp  # noqa: E402

CASES=json.loads((HERE/'restore_point_cases.json').read_text(encoding='utf-8'))['cases']
DEFAULT_FILE='backup-20261107-101500.tar.gz'


def archive(names):
    raw=io.BytesIO()
    with tarfile.open(fileobj=raw,mode='w') as tar:
        for name in names:
            data=('config %s\n'%name).encode()
            item=tarfile.TarInfo(name);item.size=len(data);item.mtime=1700000000
            tar.addfile(item,io.BytesIO(data))
    return gzip.compress(raw.getvalue(),mtime=0)


def make(directory,name,kind):
    path=Path(directory)/name
    good=archive(['etc/config/network','etc/config/wireless'])
    body={'good':good,'good-nosum':good,'bad-sum':good,'bad-sidecar':good,'other-name':good,'not-gzip':b'not a gzip stream at all\n',
          'truncated':good[:len(good)//2],'gzip-junk':gzip.compress(b'this is not a tar archive at all\n'*40,mtime=0),'no-config':archive(['etc/passwd']),'empty':b''}[kind]
    path.write_bytes(body)
    if kind in ('good','no-config','other-name'):
        Path(str(path)+'.sha256').write_text(hashlib.sha256(body).hexdigest()+'  '+name+'\n')
    elif kind=='bad-sum':Path(str(path)+'.sha256').write_text(hashlib.sha256(b'other').hexdigest()+'\n')
    elif kind=='bad-sidecar':Path(str(path)+'.sha256').write_text('not a checksum\n')
    return path


class Fixture:
    def __init__(self,case=None):
        self.temp=tempfile.TemporaryDirectory()
        root=Path(self.temp.name)
        self.directory=root/'preinstall';self.runtime=root/'run';self.persist=root/'etc'
        self.runtime.mkdir();self.persist.mkdir()
        self.sysupgrade=root/'sysupgrade'
        case=case or {'files':[{'name':DEFAULT_FILE,'kind':'good'}]}
        if case.get('directory',True):
            self.directory.mkdir()
            for item in case['files']:make(self.directory,item['name'],item['kind'])
        if case.get('sysupgrade',True):self.sysupgrade.write_text('#!/bin/sh\n')
        if case.get('running'):(self.runtime/rp.RUNNING).write_text('{}')

    def close(self):self.temp.cleanup()


class SharedCases(unittest.TestCase):
    def test_info_and_refusal_match_the_shared_cases(self):
        for case in CASES:
            with self.subTest(case['name']):
                f=Fixture(case)
                try:
                    reply=rp.info({},f.directory,str(f.sysupgrade),f.runtime,own=bool(case.get('own_mode')))
                    for key,value in case['info'].items():self.assertEqual(reply.get(key),value,(case['name'],key,reply))
                    arguments=case.get('arguments',{'confirm':True,'file':DEFAULT_FILE})
                    code,_entry,_details=rp.refusal(arguments,f.directory,str(f.sysupgrade),bool(case.get('running')),
                                                    'MAINTENANCE-IN-PROGRESS' if case.get('maintenance') else None,bool(case.get('writer')),own=bool(case.get('own_mode')))
                    self.assertEqual(code,case['refusal'],case['name'])
                finally:f.close()

    def test_info_refuses_arguments(self):
        self.assertEqual(rp.info({'x':1})['code'],'PREINSTALL-RESTORE-FIELDS')


class OwnMode(unittest.TestCase):
    """a94 B8 (A-05): «Вернуть как было» knows the own VPN module: mode.json with a mode other than 'off' = refused (info reports it, apply refuses)."""
    def test_own_mode_on_reads_the_module_mode_file(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'mode.json'
            self.assertFalse(rp.own_mode_on(path),'a missing file: the module never ran')
            for text,want in (('{"mode":"off"}',False),('{"mode":"on"}',True),('{"mode":"restoring"}',True),('{"mode":"enabling"}',True),
                              ('not json',True),('[1]',True),('{}',True)):
                path.write_text(text);self.assertEqual(rp.own_mode_on(path),want,text)

    def test_apply_refuses_and_changes_nothing_while_the_module_is_on(self):
        f=Fixture();stops=[];spawned=[]
        try:
            args={'confirm':True,'file':DEFAULT_FILE}
            reply=rp.apply(args,f.directory,f.runtime,f.persist,lock=contextlib.nullcontext(),stop=lambda s:stops.append(s),
                           spawn=lambda *a:spawned.append(a),maintenance=lambda:None,sysupgrade=str(f.sysupgrade),now=1000.0,own=True)
            self.assertEqual(reply,{'started':False,'code':'PREINSTALL-RESTORE-OWN-MODE-ON'})
            self.assertEqual((stops,spawned),([],[]))
            self.assertFalse((f.runtime/rp.RUNNING).exists());self.assertFalse((f.directory/rp.JOURNAL).exists())
            info=rp.info({},f.directory,str(f.sysupgrade),f.runtime,own=True)
            self.assertEqual((info['available'],info['code'],info['own_mode']),(False,'PREINSTALL-RESTORE-OWN-MODE-ON',True))
        finally:f.close()


class Apply(unittest.TestCase):
    def setUp(self):
        self.f=Fixture();self.stops=[];self.spawned=[];self.held=[]
        self.journal_dir=self.f.directory

    def tearDown(self):
        for fd in self.held:os.close(fd)
        self.f.close()

    def child(self,name,op,fd):
        # the detached run inherits the owner lock: a dup of the same open file keeps it held after apply closes its copy
        self.spawned.append(name);self.held.append(os.dup(fd))

    def apply(self,arguments=None,stop=None,maintenance=None,spawn=None):
        return rp.apply({'confirm':True,'file':DEFAULT_FILE} if arguments is None else arguments,self.f.directory,self.f.runtime,
                        self.f.persist,lock=contextlib.nullcontext(),stop=stop or (lambda request_source:self.stops.append(request_source)),
                        spawn=spawn or self.child,maintenance=maintenance or (lambda:None),sysupgrade=str(self.f.sysupgrade),now=1000.0)

    def test_started_stops_auto_journals_and_spawns_the_run(self):
        reply=self.apply()
        self.assertEqual(reply,{'started':True,'code':'PREINSTALL-RESTORE-STARTED','file':DEFAULT_FILE,'reboot_after':rp.DELAY})
        self.assertEqual(self.stops,['manual'],'the owner Stop (cancels the resume after the reboot)')
        self.assertEqual(self.spawned,[DEFAULT_FILE])
        self.assertTrue((self.f.runtime/rp.RUNNING).exists())
        last=rp.journal_last(self.f.directory)
        self.assertEqual((last['code'],last['file']),('PREINSTALL-RESTORE-STARTED',DEFAULT_FILE))
        row=json.loads((self.f.directory/rp.JOURNAL).read_text().splitlines()[-1])
        self.assertEqual(row['checksum'],'sha256');self.assertEqual(len(row['sha256']),64)
        # a second press while it runs
        self.assertEqual(self.apply()['code'],'PREINSTALL-RESTORE-ALREADY-RUNNING');self.assertEqual(len(self.stops),1)
        self.assertTrue(rp.info({},self.f.directory,str(self.f.sysupgrade),self.f.runtime)['running'])

    def test_refusals_change_nothing(self):
        for kwargs,code in (({'maintenance':lambda:'MAINTENANCE-IN-PROGRESS'},'PREINSTALL-RESTORE-MAINTENANCE'),
                            ({'arguments':{'confirm':True}},'PREINSTALL-RESTORE-FIELDS'),
                            ({'arguments':{'confirm':True,'file':'backup-20261101-090000.tar.gz'}},'PREINSTALL-RESTORE-COPY-CHANGED')):
            self.assertEqual(self.apply(**kwargs),{'started':False,'code':code})
        self.assertEqual((self.stops,self.spawned),([],[]))
        self.assertFalse((self.f.runtime/rp.RUNNING).exists());self.assertFalse((self.f.directory/rp.JOURNAL).exists())

    def test_damaged_copy_is_refused(self):
        Path(str(self.f.directory/DEFAULT_FILE)+'.sha256').write_text('0'*64+'\n')
        self.assertEqual(self.apply()['code'],'PREINSTALL-RESTORE-COPY-DAMAGED');self.assertEqual(self.stops,[])

    def test_writer_record_is_refused(self):
        (self.f.persist/'writer-pending.json').write_text(json.dumps({'time':1.0,'argv':['uci','commit']}))
        self.assertEqual(self.apply()['code'],'PREINSTALL-RESTORE-WRITER-PENDING');self.assertEqual(self.stops,[])

    def test_failed_stop_releases_the_marker(self):
        def stop(request_source):raise OSError('lock')
        self.assertEqual(self.apply(stop=stop),{'started':False,'code':'PREINSTALL-RESTORE-STOP-FAILED'})
        self.assertFalse((self.f.runtime/rp.RUNNING).exists());self.assertEqual(self.spawned,[])

    def test_failed_spawn_is_journaled(self):
        def spawn(name,op,fd):raise OSError('fork')
        self.assertEqual(self.apply(spawn=spawn)['code'],'PREINSTALL-RESTORE-FAILED')
        self.assertEqual(rp.journal_last(self.f.directory)['code'],'PREINSTALL-RESTORE-FAILED')
        self.assertFalse((self.f.runtime/rp.RUNNING).exists())


class Run(unittest.TestCase):
    """The detached run of a prepared operation (apply -> run NAME OP FD)."""
    def setUp(self):
        self.f=Fixture();self.calls=[];self.slept=[]
        (self.f.persist/'auto-resume.json').write_text('{"enabled":true,"time":1}')
        prepared=[]
        reply=rp.apply({'confirm':True,'file':DEFAULT_FILE},self.f.directory,self.f.runtime,self.f.persist,lock=contextlib.nullcontext(),
                       stop=lambda request_source:None,spawn=lambda name,op,fd:prepared.append(op),maintenance=lambda:None,
                       sysupgrade=str(self.f.sysupgrade),now=1000.0)
        self.assertTrue(reply['started'],reply)
        self.op=prepared[0];self.staged=str(rp.stage_path(self.f.runtime,self.op))

    def tearDown(self):self.f.close()

    def run_restore(self,rc=0,sleep=None,op=None):
        def execute(argv,timeout,**_):
            self.calls.append(argv[0] if argv[0]!=str(self.f.sysupgrade) else 'sysupgrade '+' '.join(argv[1:]));return rc if argv[0]==str(self.f.sysupgrade) else 0
        self.pruned=[]
        return rp.run(DEFAULT_FILE,self.f.directory,self.f.runtime,self.f.persist,str(self.f.sysupgrade),
                      sleep=sleep or self.slept.append,execute=execute,notify_fn=lambda name,saved:'TELEGRAM-OFF',
                      prune=lambda:(self.pruned.append(self.calls[:]) or (['homensai_vpnA.ovpn'],[])),op=op or self.op)

    def test_restores_removes_the_resume_marker_and_reboots(self):
        self.assertEqual(self.run_restore(),'PREINSTALL-RESTORE-REBOOTING')
        self.assertEqual(self.slept,[rp.DELAY])
        self.assertEqual(self.calls,['sysupgrade -r '+self.staged,'sync','reboot'])
        self.assertFalse((self.f.persist/'auto-resume.json').exists(),'Auto never starts by itself after the restore')
        self.assertEqual(rp.journal_last(self.f.directory)['code'],'PREINSTALL-RESTORE-REBOOTING')
        self.assertEqual(rp.read_state(self.f.directory)['phase'],'REBOOT_REQUESTED')
        # F-16: the provider files are pruned after sysupgrade -r (against the restored settings), before the reboot
        self.assertEqual(self.pruned,[['sysupgrade -r '+self.staged]])

    def test_resume_marker_is_gone_before_the_extraction_and_never_staged(self):
        seen=[]
        def execute(argv,timeout,**_):
            if argv[0]==str(self.f.sysupgrade):seen.append((self.f.persist/'auto-resume.json').exists())
            return 0
        rp.run(DEFAULT_FILE,self.f.directory,self.f.runtime,self.f.persist,str(self.f.sysupgrade),sleep=self.slept.append,
               execute=execute,notify_fn=lambda n,s:'TELEGRAM-OFF',prune=lambda:([],[]),op=self.op)
        self.assertEqual(seen,[False],'a power cut during sysupgrade -r must not find the marker on flash')
        self.assertTrue(rp.excluded('etc/homensai-vpn/auto-resume.json'))

    def test_failed_sysupgrade_does_not_reboot(self):
        self.assertEqual(self.run_restore(rc=1),'PREINSTALL-RESTORE-POSSIBLY-PARTIAL')
        self.assertNotIn('reboot',self.calls)
        self.assertEqual(self.pruned,[],'nothing is deleted when the settings were not restored')
        self.assertEqual(rp.journal_last(self.f.directory)['code'],'PREINSTALL-RESTORE-POSSIBLY-PARTIAL')
        self.assertFalse((self.f.runtime/rp.RUNNING).exists())
        self.assertFalse((self.f.persist/'auto-resume.json').exists(),'from APPLYING on the resume marker goes')
        self.assertEqual(rp.read_state(self.f.directory)['phase'],'FAILED_POSSIBLY_PARTIAL')

    def test_staged_copy_damaged_during_the_wait_is_not_restored(self):
        def sleep(seconds):Path(self.staged).write_bytes(b'broken')
        self.assertEqual(self.run_restore(sleep=sleep),'PREINSTALL-RESTORE-FAILED')
        self.assertEqual(self.calls,[])
        self.assertEqual(rp.read_state(self.f.directory)['phase'],'FAILED_NO_APPLY')
        self.assertTrue((self.f.persist/'auto-resume.json').exists(),'nothing was applied')

    def test_original_replaced_after_confirmation_still_restores_the_confirmed_bytes(self):
        make(self.f.directory,'backup-20261108-000000.tar.gz','good')
        (self.f.directory/DEFAULT_FILE).write_bytes(b'gone')
        self.assertEqual(self.run_restore(),'PREINSTALL-RESTORE-REBOOTING')
        self.assertEqual(self.calls[0],'sysupgrade -r '+self.staged)

    def test_another_operation_id_is_refused(self):
        self.assertEqual(self.run_restore(op='0'*32),'PREINSTALL-RESTORE-FAILED');self.assertEqual(self.calls,[])


class PruneImportFiles(unittest.TestCase):
    """Item 159 F-16: after "Restore as it was" (VM OpenWrt 24.10.8) /etc/openvpn/homensai_ovtest.ovpn with the client key
    stayed although no restored channel used it. Only files of "Add a VPN channel" that no OpenVPN section names go."""
    def setUp(self):
        self.t=tempfile.TemporaryDirectory();root=Path(self.t.name)
        self.dir=root/'openvpn';self.dir.mkdir();self.conf=root/'openvpn.conf'

    def tearDown(self):self.t.cleanup()

    def put(self,*names):
        for n in names:(self.dir/n).write_text('secret\n')

    def test_unused_files_go_used_stay(self):
        self.put('homensai_old.ovpn','homensai_old.auth','homensai_live.ovpn','homensai_live.auth','homensai_lone.auth',
                 'provider.ovpn','homensai_bad-name.ovpn')
        self.conf.write_text("config openvpn 'live'\n\toption config '%s'\n" % (self.dir/'homensai_live.ovpn'))
        removed,kept=rp.prune_import_files(self.dir,self.conf)
        self.assertEqual(removed,['homensai_lone.auth','homensai_old.auth','homensai_old.ovpn'])
        self.assertEqual(kept,['homensai_live.auth','homensai_live.ovpn'])
        self.assertEqual(sorted(os.listdir(self.dir)),['homensai_bad-name.ovpn','homensai_live.auth','homensai_live.ovpn','provider.ovpn'])

    def test_no_config_means_no_channel_uses_them(self):
        self.put('homensai_a.ovpn')
        self.assertEqual(rp.prune_import_files(self.dir,self.conf),(['homensai_a.ovpn'],[]))

    def test_symlink_and_missing_directory_are_left_alone(self):
        target=self.dir/'provider.ovpn';target.write_text('x')
        try:(self.dir/'homensai_link.ovpn').symlink_to(target)
        except (OSError,NotImplementedError):self.skipTest('no symlinks here')
        self.assertEqual(rp.prune_import_files(self.dir,self.conf),([],[]))
        self.assertEqual(rp.prune_import_files(self.dir/'missing',self.conf),([],[]))


class Journal(unittest.TestCase):
    def test_keeps_the_newest_rows(self):
        with tempfile.TemporaryDirectory() as temp:
            for i in range(rp.JOURNAL_KEEP+5):rp.journal({'time':i,'code':'PREINSTALL-RESTORE-STARTED','file':DEFAULT_FILE},temp)
            lines=(Path(temp)/rp.JOURNAL).read_text().splitlines()
            self.assertEqual(len(lines),rp.JOURNAL_KEEP);self.assertEqual(rp.journal_last(temp)['time'],rp.JOURNAL_KEEP+4)

    def test_notice_is_bilingual(self):
        text=rp.notice_text(DEFAULT_FILE,'2026-11-07 10:15:00')
        self.assertIn('PREINSTALL-RESTORE-STARTED',text);self.assertIn('Restore as it was',text);self.assertIn('Вернуть как было',text)


class Wiring(unittest.TestCase):
    def test_rpc_list_and_acl(self):
        listed=json.loads((HERE.parent/'files/usr/share/homensai-vpn/rpc-list.json').read_text(encoding='utf-8'))
        self.assertEqual((listed['restore_info'],listed['restore_apply']),({},{'confirm':False,'file':'','sha256':'','reconcile':False}))
        acl=json.loads((HERE.parent/'files/usr/share/rpcd/acl.d/luci-app-homensai-vpn.json').read_text())['luci-app-homensai-vpn']
        self.assertIn('restore_info',acl['read']['ubus']['homensai-vpn']);self.assertNotIn('restore_apply',acl['read']['ubus']['homensai-vpn'])
        self.assertIn('restore_apply',acl['write']['ubus']['homensai-vpn'])
        dispatcher=(HERE.parent/'files/usr/libexec/rpcd/homensai-vpn').read_text(encoding='utf-8')
        self.assertIn('restore_point.lua call restore_info',dispatcher);self.assertNotIn('call:restore_apply',dispatcher)
        installer=(HERE.parent.parent/'router-test-kit/02-install.sh').read_text(encoding='utf-8')
        self.assertIn('"$file.sha256"',installer);self.assertIn('rm -f "$old" "$old.sha256"',installer)


if __name__=='__main__':
    unittest.main()
