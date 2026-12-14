import hashlib,importlib.util,os,tempfile
from pathlib import Path
import unittest
p=Path(__file__).resolve().parents[1]/'scripts/publish-reviewed.py'
spec=importlib.util.spec_from_file_location('publish_reviewed',p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class PublicationGuards(unittest.TestCase):
    def test_snapshot_must_keep_public_news(self):
        trees={'P':'100644 blob '+'1'*40+'\tnews/news.json\n100644 blob '+'2'*40+'\tnews/latest.json',
               'same':'100644 blob '+'1'*40+'\tnews/news.json\n100644 blob '+'2'*40+'\tnews/latest.json',
               'old':'100644 blob '+'9'*40+'\tnews/news.json\n100644 blob '+'2'*40+'\tnews/latest.json','none':''}
        read=lambda *args:trees[args[4]]
        self.assertEqual(m.preserved_public_mismatch('P','same',read),[])
        m.checked_preserved_public('P','same',read)
        self.assertEqual(m.preserved_public_mismatch('P','old',read),['news/news.json'])
        self.assertEqual(m.preserved_public_mismatch('P','none',read),['news/latest.json','news/news.json'])
        for source in ('old','none'):
            with self.subTest(source=source),self.assertRaisesRegex(ValueError,'PUBLICATION-NEWS-MISMATCH'):
                m.checked_preserved_public('P',source,read)
    def test_package_revision_tag_accepted(self):
        app={'sha256':'b'*64,'version':'2.1.0-alpha13','release_tag':'v2.1.0-alpha13','package_version':'2.1.0-alpha13-136'}
        for tag in ('v2.1.0-alpha13','v2.1.0-alpha13-136'):m.checked_manifest({'application':app},'b'*64,tag)
        with self.assertRaises(ValueError):m.checked_manifest({'application':app},'b'*64,'v2.1.0-alpha13-135')
    def test_n2_release_tag_must_name_the_version(self):
        # -137 N2: the exact-source path never ran checked_record_commit: v<package_version> must not hide a wrong release_tag
        base={'sha256':'b'*64,'version':'2.1.0-alpha13','release_tag':'v2.1.0-alpha13','package_version':'2.1.0-alpha13-137'}
        m.checked_manifest({'application':base},'b'*64,'v2.1.0-alpha13-137')
        m.checked_manifest({'application':base},'b'*64)  # no release: the tag is not looked at
        for label,change in [('stale release_tag',{'release_tag':'v2.1.0-alpha12'}),('no version',{'version':None}),
                             ('package of another version',{'package_version':'2.1.0-alpha12-137'}),
                             ('package without a revision',{'package_version':'2.1.0-alpha13-x'})]:
            app=dict(base,**change)
            with self.subTest(label),self.assertRaisesRegex(ValueError,'PUBLICATION-MANIFEST-TAG-MISMATCH'):
                m.checked_manifest({'application':app},'b'*64,'v'+str(app['package_version']))
    def test_n1_resume_checks_news_against_parent_and_moved_main(self):
        P,Q,PUB,MOVED='1'*40,'2'*40,'3'*40,'4'*40
        news=lambda b:'100644 blob '+b*40+'\tnews/news.json'
        trees={P:news('a'),'same':news('a'),MOVED:news('c'),PUB:news('a')}
        read=lambda *args:trees[args[4]]
        fetched=[]
        ledger={'parent':P,'public':PUB}
        for main in (None,P,PUB):
            m.checked_resume_preserved(ledger,'same',main,fetched.append,read,contains=lambda a,b:False)
        self.assertEqual(fetched,[])
        with self.assertRaisesRegex(ValueError,'PUBLICATION-NEWS-MISMATCH'):  # the ledger's parent is checked again
            m.checked_resume_preserved(dict(ledger,parent=MOVED),'same',MOVED,fetched.append,read)
        with self.assertRaisesRegex(ValueError,'PUBLICATION-NEWS-MISMATCH'):  # main moved with other news meanwhile
            m.checked_resume_preserved(ledger,'same',MOVED,fetched.append,read,contains=lambda a,b:False)
        self.assertEqual(fetched,[MOVED])
        m.checked_resume_preserved(ledger,'same',MOVED,fetched.append,read,contains=lambda a,b:True)  # pushed already: later commits ok
        with self.assertRaisesRegex(ValueError,'PUBLICATION-PARENT-SHA'):
            m.checked_resume_preserved(ledger,'same','main',fetched.append,read)
        src=Path(p).read_text(encoding='utf-8')
        self.assertIn('checked_resume_preserved(ledger,a.source,',src)
    def test_n4_warns_about_other_public_files_the_snapshot_deletes(self):
        trees={'P':'README.md\nnews/news.json\ndocs/old.md\nsite/a.html','S':'README.md\nnews/news.json','T':'README.md\ndocs/old.md\nsite/a.html'}
        read=lambda *args:trees[args[-1]]
        said=[]
        self.assertEqual(m.warn_public_deletions('P','S',read,said.append),['docs/old.md','site/a.html'])
        self.assertEqual(said,['WARNING: PUBLICATION-DELETES-PUBLIC: the snapshot removes 2 file(s) from GitHub main: docs/old.md, site/a.html'])
        said.clear()
        self.assertEqual(m.warn_public_deletions('P','T',read,said.append),[])  # news/ is the separate refusal, not a warning
        self.assertEqual(said,[])
        self.assertIn('warn_public_deletions(parent,a.source)',Path(p).read_text(encoding='utf-8'))
    def test_n3_a_revoked_key_never_trusts_the_kit_list(self):
        import subprocess,usign_format,kit_sums
        from unittest import mock
        key=usign_format.SecretKey(bytes(range(32)),bytes.fromhex('1111111111111111'))
        sums=b'0'*64+b'  router-test-kit/install-all.sh\n'
        version='2.1.0-alpha13-137';name='releases/'+kit_sums.asset_name(version)
        K=m.SIGNING_KEYS+'/'
        def run_case(revoked):
            blobs={K+'1111111111111111':key.public_file('t'),name:sums,name+'.sig':key.sign_file(sums)}
            keys=[K+'1111111111111111']
            if revoked is not None:blobs[K+'revoked']=revoked;keys.append(K+'revoked')
            def blob(commit,path):
                if path not in blobs:raise subprocess.CalledProcessError(128,'git')
                return blobs[path]
            with mock.patch.object(m,'git_blob',blob),mock.patch.object(m.subprocess,'run',return_value=mock.Mock(stdout=b'')),\
                 mock.patch.object(kit_sums,'files_of_archive',return_value=[]),mock.patch.object(kit_sums,'build',return_value=sums):
                return m.checked_kit_sums('S',version,keys)
        self.assertTrue(run_case(None))
        self.assertTrue(run_case(b'# comment only\n'))
        self.assertTrue(run_case(b'2222222222222222:5\n'))
        with self.assertRaisesRegex(ValueError,'SIGNATURE-KEY-REVOKED'):
            run_case(b'# revoked\n1111111111111111:40\n')
        with self.assertRaisesRegex(ValueError,'PUBLICATION-KIT-SUMS-REVOKED-FORMAT'):
            run_case(b'1111111111111111\n')
    def matrix(self):return [dict(result='PASS',source='a'*40,sha256='b'*64,runtime_only=x,lua_available=True,lua_tests=13) for x in (True,False)]
    def test_exact_matrix(self):self.assertEqual(m.checked_receipt(self.matrix(),'a'*40),'b'*64)
    def test_numeric_runtime_markers_do_not_bypass_lua(self):
        rows=self.matrix()
        for row in rows:row['runtime_only']=int(row['runtime_only']);row.pop('lua_tests');row.pop('lua_available')
        with self.assertRaisesRegex(ValueError,'PUBLICATION-CI-RUNTIMES'):m.checked_receipt(rows,'a'*40)
    def test_non_dictionary_receipt_rows_refused(self):
        for row in [None,False,1,'row',[]]:
            for index in (0,1):
                rows=self.matrix();rows[index]=row
                with self.subTest(row=row,index=index),self.assertRaisesRegex(ValueError,'PUBLICATION-CI-ROW'):
                    m.checked_receipt(rows,'a'*40)
    def test_requires_actual_lua_tests_on_full_runtime(self):
        for key,value in [('lua_available',False),('lua_available',None),('lua_tests',0),('lua_tests',None),('lua_tests',True),('lua_tests',-1)]:
            rows=self.matrix();rows[1][key]=value
            with self.subTest(key=key,value=value),self.assertRaisesRegex(ValueError,'PUBLICATION-CI-LUA'):
                m.checked_receipt(rows,'a'*40)
    def test_manifest_cannot_publish_placeholder_wrong_hash_or_tag(self):
        data={'application':{'sha256':'b'*64,'version':'0.9.0-alpha9','release_tag':'v0.9.0-alpha9'}}
        self.assertEqual(m.checked_manifest(data,'b'*64,'v0.9.0-alpha9'),data['application'])
        for actual,wanted,tag in [('0'*64,'b'*64,None),('b'*64,'c'*64,None),('0'*64,'0'*64,None),('b'*64,'b'*64,'v0.9.0-alpha8')]:
            with self.subTest(actual=actual,wanted=wanted,tag=tag),self.assertRaises(ValueError):
                m.checked_manifest({'application':{'sha256':actual,'version':'0.9.0-alpha9','release_tag':'v0.9.0-alpha9'}},wanted,tag)
    def test_refuses_partial_failure_mixed_hash_wrong_source(self):
        for key,value in [('result','FAIL'),('source','c'*40),('sha256','c'*64),('runtime_only',True)]:
            rows=self.matrix();rows[1][key]=value
            with self.assertRaises(ValueError):m.checked_receipt(rows,'a'*40)
        with self.assertRaises(ValueError):m.checked_receipt(self.matrix()[:1],'a'*40)
    def test_push_sends_the_verified_commit_not_a_movable_branch(self):
        # F-02: the old code pushed refs/heads/feature/github-publication-*; moving that branch changed what was published.
        public='a1'*20
        argv=m.push_arguments(public)
        self.assertEqual(argv[-1],public+':refs/heads/main')
        self.assertFalse(any('github-publication' in item for item in argv))
        for bad in ['feature/github-publication-'+public[:12],public[:12],'HEAD',None]:
            with self.subTest(bad=bad),self.assertRaisesRegex(ValueError,'PUBLICATION-LEDGER-SHA'):m.push_arguments(bad)
        source=Path(m.__file__).read_text(encoding='utf-8')
        self.assertNotIn("'refs/heads/feature/github-publication-'+public[:12]+':refs/heads/main'",source)
        self.assertIn('def push(self):run(*push_arguments(public))',source)
    def test_resume_validates_full_shas_parent_and_tree(self):
        public,parent,tree='a'*40,'b'*40,'c'*40
        def fake(answers):
            return lambda *args:answers[args[-1]]
        good={public+'^{commit}':public,public:public+' '+parent,public+'^{tree}':tree}
        self.assertEqual(m.checked_public_commit(public,parent,tree,fake(good)),public)
        for key,value in [(public+'^{commit}','d'*40),(public,public+' '+'d'*40),(public,public+' '+parent+' '+'d'*40),(public+'^{tree}','d'*40)]:
            with self.subTest(key=key),self.assertRaisesRegex(ValueError,'PUBLICATION-RESUME-TREE'):
                m.checked_public_commit(public,parent,tree,fake(dict(good,**{key:value})))
        for bad in [('feature/x',parent),(public[:12],parent),(public,'main')]:
            with self.subTest(bad=bad),self.assertRaisesRegex(ValueError,'PUBLICATION-LEDGER-SHA'):
                m.checked_public_commit(bad[0],bad[1],tree,fake(good))
    def test_artifact_and_notes_are_snapshotted_after_validation(self):
        # F-03: replacing the original file after its hash was checked must not change the uploaded bytes.
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);source=root/'pkg_1_all.ipk';source.write_bytes(b'reviewed bytes')
            wanted=hashlib.sha256(b'reviewed bytes').hexdigest()
            copy,digest=m.snapshot_file(source,root/'snap',wanted)
            self.assertEqual(digest,wanted);self.assertEqual(copy.name,source.name);self.assertNotEqual(copy,source)
            source.write_bytes(b'swapped after the check')
            self.assertEqual(copy.read_bytes(),b'reviewed bytes')
            with self.assertRaisesRegex(ValueError,'RELEASE-ARTIFACT-HASH'):m.snapshot_file(source,root/'snap2',wanted)
            with self.assertRaises(FileExistsError):m.snapshot_file(root/'snap'/source.name,root/'snap',None)
            os.chmod(copy,0o600)
        text=Path(m.__file__).read_text(encoding='utf-8')
        body=text[text.index('def publish(a,signing_directory):'):]
        self.assertLess(body.index("a.artifact,_=snapshot_file("),body.index('scan_publication(a.source'))
        self.assertLess(body.index("a.notes,_=snapshot_file("),body.index('scan_publication(a.source'))
