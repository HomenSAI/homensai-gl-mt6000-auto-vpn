"""Explicit reviewed snapshot publication. No force, mirror, bulk tags or history merge."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import os
import sys
import tempfile

REPOSITORY='HomenSAI/homensai-gl-mt6000-auto-vpn'
URL='https://github.com/'+REPOSITORY+'.git'
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts/signing'))
import lab_mode  # noqa: E402


def capture_text(*args,input=None,timeout=180,check=False,env=None):
    """Git, gh and PowerShell 7 emit UTF-8; never use the Windows locale codec."""
    reply=subprocess.run(args,cwd=ROOT,input=input,capture_output=True,text=True,
                         encoding='utf-8',errors='strict',check=check,timeout=timeout,env=env)
    if reply.stdout is None or reply.stderr is None:
        raise ValueError('PUBLICATION-TOOL-OUTPUT-UNAVAILABLE')
    return reply


def run(*args,input=None,timeout=180):
    reply=capture_text(*args,input=input,check=True,timeout=timeout)
    return reply.stdout.strip()


def handoff_dir():
    """Private ledger directory shared by every checkout of this repository: <git common dir>/handoff.
    A linked worktree has a `.git` FILE (a pointer), never a directory, so ROOT/.git/handoff would be wrong there;
    `git rev-parse --git-common-dir` names the main checkout's .git (relative to ROOT in the main checkout)."""
    common=Path(run('git','rev-parse','--git-common-dir'))
    if not common.is_absolute():common=ROOT/common
    common=common.resolve()
    if not (common/'objects').is_dir():raise ValueError('PUBLICATION-GIT-DIR')
    return common/'handoff'


def lookup_json(endpoint):
    reply=capture_text('gh','api','repos/'+REPOSITORY+'/'+endpoint,timeout=60)
    if reply.returncode==0:return json.loads(reply.stdout)
    if '404' in reply.stderr:return None
    raise RuntimeError('PUBLICATION-REMOTE-LOOKUP-UNCONFIRMED')


def checked_receipt(value,source):
    if not isinstance(value,list) or len(value)!=2:raise ValueError('PUBLICATION-CI-MATRIX')
    for row in value:
        if not isinstance(row,dict):raise ValueError('PUBLICATION-CI-ROW')
        if row.get('result')!='PASS' or row.get('source')!=source:raise ValueError('PUBLICATION-CI-SOURCE')
        if not re.fullmatch('[a-f0-9]{64}',row.get('sha256','')):raise ValueError('PUBLICATION-CI-HASH')
        if type(row.get('runtime_only')) is not bool:raise ValueError('PUBLICATION-CI-RUNTIMES')
    if value[0]['sha256']!=value[1]['sha256']:raise ValueError('PUBLICATION-CI-PACKAGE-MISMATCH')
    # The uncompressed tar streams (older receipts have none) must agree across runtimes even when the zlib builds differ.
    for key in ('data_tar_sha256','control_tar_sha256'):
        if value[0].get(key)!=value[1].get(key):raise ValueError('PUBLICATION-CI-PACKAGE-MISMATCH')
    if {row.get('runtime_only') for row in value}!={True,False}:raise ValueError('PUBLICATION-CI-RUNTIMES')
    for row in value:
        if row.get('runtime_only') is False:
            count=row.get('lua_tests')
            if row.get('lua_available') is not True or type(count) is not int or count<=0:
                raise ValueError('PUBLICATION-CI-LUA')
    return value[0]['sha256']


def scan_secrets(*args, repo=None):
    """Run the offline secret scanner (values are never printed); any finding or error refuses the publication."""
    # An old reviewed source may predate the scanner; execute this publisher's
    # reviewed scanner, while Git reads still target the selected source repo.
    scanner=Path(__file__).resolve().with_name('secret_scan.py')
    reply = capture_text(sys.executable,str(scanner),'--repo',str(ROOT if repo is None else repo),*args,
                         timeout=3600,env=dict(os.environ,PYTHONIOENCODING='utf-8'))
    if reply.returncode:
        sys.stderr.write(reply.stdout + reply.stderr)
        raise ValueError('PUBLICATION-SECRET-SCAN')


def scan_publication(source, files=(), repo=None):
    """The whole tree that will be published, plus release files that are not in it (package, notes, signed assets)."""
    scan_secrets('--tree', source, repo=repo)
    # Files are exported under their basenames, not their local staging directory.
    # The complete source tree above still rejects private/memory/backup paths.
    folders={}
    for file in files:
        path=Path(file).resolve()
        folders.setdefault(path.parent,[]).append(path.name)
    for folder,names in folders.items():
        scan_secrets('--root',str(folder),'--paths',*names)


def scan_new_commit(public, parent, repo=None):
    """Objects of the new public commit that the public parent does not already hold."""
    scan_secrets('--range', public, '--not', parent, repo=repo)


def save(branch):
    run('C:/Program Files/PowerShell/7/pwsh.exe','-NoProfile','-File',str(ROOT/'scripts/save-gitea.ps1'),'-Branch',branch,timeout=1800)


def git_blob(commit,path):
    return subprocess.run(['git','show',commit+':'+path],cwd=ROOT,capture_output=True,
                          check=True,timeout=180).stdout


def checked_record_commit(parent,source,package_hash):
    """Prove that a direct child only records the package already tested in parent."""
    def refuse():raise ValueError('PUBLICATION-RECORD-SCOPE')
    try:
        if run('git','rev-list','--parents','-n','1',source).split()!=[source,parent]:refuse()
        # main() requires source == HEAD; still prove the CI source belongs to that branch.
        run('git','merge-base','--is-ancestor',parent,'HEAD')
        before=json.loads(git_blob(parent,'VERSION.json').decode('utf-8-sig'))
        after=json.loads(git_blob(source,'VERSION.json').decode('utf-8-sig'))
        app=checked_manifest(after,package_hash)
        artifact=app.get('artifact','')
        version=app.get('version','')
        if (not re.fullmatch(r'homensai-auto-vpn_[0-9]+\.[0-9]+\.[0-9]+-(?:alpha|beta|rc)[0-9]+-[0-9]+_all\.ipk',artifact)
                or app.get('package_version')!=artifact[len('homensai-auto-vpn_'):-len('_all.ipk')]
                or app.get('release_tag')!='v'+version):refuse()
        old_app=before.get('application')
        if not isinstance(old_app,dict) or 'sha256' not in old_app or old_app['sha256']==package_hash:refuse()
        old_app['sha256']=package_hash
        if before!=after:refuse()
        package_path='releases/'+artifact
        notes_path='releases/'+app['release_tag']+'.md'
        expected={'VERSION.json':'M','router-test-kit/02-install.sh':'M',package_path:'A',
                  package_path+'.sha256':'A',notes_path:'A'}
        fields=run('git','diff','--name-status','--no-renames','-z',parent,source).split('\0')
        if fields[-1:]==['']:fields.pop()
        if len(fields)%2:refuse()
        changes={fields[index+1]:fields[index] for index in range(0,len(fields),2)}
        # Notes may have been reviewed with the tested source already. Only append
        # to those exact bytes, for this release; never rewrite existing notes.
        if changes.get(notes_path)=='M':
            old_notes=git_blob(parent,notes_path)
            new_notes=git_blob(source,notes_path)
            old_notes.decode('utf-8');new_notes.decode('utf-8')
            if (not old_notes or not old_notes.endswith(b'\n') or not new_notes.startswith(old_notes)
                    or not new_notes[len(old_notes):].strip()):refuse()
            expected[notes_path]='M'
        if len(changes)*2!=len(fields) or {name:changes.get(name) for name in expected}!=expected:refuse()
        # Optional signed record (docs/architecture/SIGNING-2026-11-03.ru.md): <ipk>.sig, the extended release chain and
        # the OpenTimestamps proof of its new head. Chain or proof without the package signature is not a record.
        import kit_sums
        sums_path='releases/'+kit_sums.asset_name(app['package_version'])
        optional={package_path+'.sig':('A',),'releases/CHAIN.jsonl':('A','M'),'releases/ots/'+app['package_version']+'.ots':('A',),
                  '.gitattributes':('M',),sums_path:('A',),sums_path+'.sig':('A',)}
        extra={name:status for name,status in changes.items() if name not in expected}
        # R9 (2.1.0-alpha12): the signed test-evidence folder of this release (report_manifest.py build/sign-release
        # --evidence) may come with the signed record: only added files, only with the package signature; checked_signatures
        # verifies the manifest, its signature and its link from the new chain head.
        evidence_dir=EVIDENCE_DIR+app['package_version']+'/'
        def allowed(name,status):
            return status in optional.get(name,()) or (name.startswith(evidence_dir) and status=='A')
        if any(not allowed(name,status) for name,status in extra.items()):refuse()
        if any(name.startswith(evidence_dir) for name in extra) and extra.get(package_path+'.sig')!='A':refuse()
        if '.gitattributes' in extra:
            # A Windows clone must preserve the exact signature bytes. This one
            # final rule affects signatures only; no filters or other rules change.
            old_attributes=git_blob(parent,'.gitattributes')
            if (extra.get(package_path+'.sig')!='A' or not old_attributes.endswith(b'\n')
                    or b'*.sig' in old_attributes
                    or git_blob(source,'.gitattributes')!=old_attributes+b'*.sig -text\n'):refuse()
        if extra:checked_signatures(parent,source,package_path,app['package_version'])
        package=git_blob(source,package_path)
        if hashlib.sha256(package).hexdigest()!=package_hash:refuse()
        checksum=git_blob(source,package_path+'.sha256').decode('utf-8')
        if not re.fullmatch(re.escape(package_hash)+r' [ *]'+re.escape(artifact)+r'\r?\n?',checksum):refuse()
        scripts=[git_blob(commit,'router-test-kit/02-install.sh').decode('utf-8')
                 for commit in (parent,source)]
        wanted={'EXPECTED_SHA':package_hash,'EXPECTED_SIZE':str(len(package))}
        for key,value in wanted.items():
            pattern=r'^'+key+r'=([^\n]*)$'
            matches=[re.findall(pattern,script,re.MULTILINE) for script in scripts]
            if any(len(items)!=1 for items in matches) or matches[1][0]!=value:refuse()
            scripts=[re.sub(pattern,key+'=<recorded>',script,flags=re.MULTILINE) for script in scripts]
        if scripts[0]!=scripts[1]:refuse()
    except lab_mode.LabRefused:
        raise
    except (KeyError,TypeError,ValueError,UnicodeError,subprocess.CalledProcessError):
        raise ValueError('PUBLICATION-RECORD-SCOPE') from None


SIGNING_KEYS='router/files/etc/homensai-vpn/keys'
EVIDENCE_DIR='releases/evidence/'
EVIDENCE_MANIFEST='EVIDENCE-MANIFEST.json'


def checked_signatures(parent,source,package_path,package_version):
    """The record's package signature and its new chain head verify with the keys of the source tree, and the chain
    only extends the parent's history (no rewritten past)."""
    import chain,keytool,usign_format
    with tempfile.TemporaryDirectory() as directory:
        root=Path(directory)
        keys=[name for name in run('git','ls-tree','--name-only',source,SIGNING_KEYS+'/').split('\n') if name]
        lab_mode.refuse_in_publication(keys,git_blob(source,'releases/CHAIN.jsonl'),
                                       usign_format.signature_key_id(git_blob(source,package_path+'.sig')).hex())
        for name in keys+[package_path,package_path+'.sig','releases/CHAIN.jsonl']:
            target=root/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(git_blob(source,name))
        report=keytool.verify_release(root,package_path)
        if report['head']!=package_version:raise ValueError('PUBLICATION-SIGNED-HEAD')
        checked_kit_sums(source,package_version,keys)
        try:previous=git_blob(parent,'releases/CHAIN.jsonl') if parent else b''
        except subprocess.CalledProcessError:previous=b''
        if previous and chain.check_extends(previous,(root/'releases/CHAIN.jsonl').read_bytes())!='extends':raise ValueError('PUBLICATION-CHAIN-NOT-EXTENDED')
        head=json.loads((root/'releases/CHAIN.jsonl').read_bytes().splitlines()[-1])['entry']
        evidence=checked_evidence(source,package_version,head,root)
        if evidence:report['evidence']=evidence
    return report


def checked_evidence(source,package_version,head,root):
    """R9: the signed test-evidence manifest of this release in the source tree (releases/evidence/<package version>/:
    EVIDENCE-MANIFEST.json + .sig, optionally the copied reports in files/). A head entry that links evidence
    (evidence_sha256) needs it; when present it must be exactly the linked manifest and pass report_manifest.verify_dir
    with the keys and chain of the source tree, the reports taken from the same commit. -> verify report or None."""
    import report_manifest
    folder=EVIDENCE_DIR+package_version
    names=[name for name in run('git','ls-tree','-r','--name-only',source,folder+'/').split('\n') if name]
    link=head.get('evidence_sha256')
    if not names:
        if link:raise ValueError('PUBLICATION-EVIDENCE-MISSING: the release links evidence %s... but %s/ is not in the source'%(link[:16],folder))
        return None
    manifest_path=folder+'/'+EVIDENCE_MANIFEST
    if manifest_path not in names or manifest_path+'.sig' not in names:raise ValueError('PUBLICATION-EVIDENCE-INCOMPLETE')
    if any(name not in (manifest_path,manifest_path+'.sig') and not name.startswith(folder+'/files/') for name in names):
        raise ValueError('PUBLICATION-EVIDENCE-SCOPE')
    data=git_blob(source,manifest_path)
    if not link or hashlib.sha256(data).hexdigest()!=link:raise ValueError('PUBLICATION-EVIDENCE-NOT-LINKED')
    for name in names:
        target=root/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(git_blob(source,name))
    try:manifest=report_manifest.parse_manifest(data)
    except report_manifest.ReportError as error:raise ValueError('PUBLICATION-EVIDENCE-UNVERIFIED: %s'%error) from None
    base=report_manifest.base_directory(root/folder,manifest)
    top=root.resolve()
    for row in manifest['files']:
        try:relative=(base/row['path']).resolve().relative_to(top).as_posix()
        except ValueError:continue
        target=root/relative
        if target.exists():continue
        try:blob=git_blob(source,relative)
        except subprocess.CalledProcessError:continue  # reported below as EVIDENCE-FILE-MISSING
        target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(blob)
    report=report_manifest.verify_dir(root/folder,root)
    if report['result']!='PASS':
        raise ValueError('PUBLICATION-EVIDENCE-UNVERIFIED: '+'; '.join(row['code']+' '+row['path'] for row in report['problems'])[:600])
    if report.get('chain_seq')!=head['seq']:raise ValueError('PUBLICATION-EVIDENCE-NOT-LINKED')
    return {'manifest_sha256':report['manifest_sha256'],'files':report.get('files'),'signer':report.get('signer'),'chain_seq':report['chain_seq']}


def checked_kit_sums(source,package_version,keys):
    """The signed kit list (scripts/signing/kit_sums.py), when the record carries it: both files or none, signed by a
    release key of the source tree, and equal to the list of the source archive itself (02-install.sh already filled)."""
    import kit_sums,usign_format
    path='releases/'+kit_sums.asset_name(package_version)
    present=[]
    for name in (path,path+'.sig'):
        try:present.append(git_blob(source,name))
        except subprocess.CalledProcessError:present.append(None)
    if present==[None,None]:
        # A source with the one-command kit must carry its signed list (REVIEW-2 N-13): without it no user could install.
        try:git_blob(source,'router-test-kit/install-all.sh')
        except subprocess.CalledProcessError:return False
        raise ValueError('PUBLICATION-KIT-SUMS-MISSING')
    if None in present:raise ValueError('PUBLICATION-KIT-SUMS-INCOMPLETE')
    revoked=revoked_key_ids(source,keys)
    trusted={}
    for name in keys:
        # keys/ also holds the text list `revoked`: only 16-hex key ids are public keys (-136 publication failed on it)
        if not re.fullmatch(r'[0-9a-f]{16}',name.rsplit('/',1)[-1]):continue
        key=usign_format.PublicKey.from_file(git_blob(source,name))
        trusted[key.key_id.hex()]=key
    # -137 N3: a key listed in keys/revoked never signs a new kit list, even while its file is still in keys/ (SIGNATURE-KEY-REVOKED)
    usign_format.verify_file(trusted,present[0],present[1],revoked=revoked)
    # LF exactly as GitHub serves the source archive, whatever the eol settings of this (Windows) clone (REVIEW-2 N-1)
    archive=subprocess.run(['git','-c','core.autocrlf=false','-c','core.eol=lf','archive','--format=tar',source],cwd=ROOT,
                           capture_output=True,check=True,timeout=600).stdout
    if kit_sums.build(kit_sums.files_of_archive(archive))!=present[0]:raise ValueError('PUBLICATION-KIT-SUMS-MISMATCH')
    return True


def revoked_key_ids(source,keys):
    """-137 N3: the key ids of keys/revoked of the source tree ('<key id>:<first seq>' lines, parsed by chain.parse_revocations
    like keytool.revocations). Any listed id counts: a kit list is signed now, after the revocation. A malformed list refuses."""
    import chain
    name=next((n for n in keys if n.rsplit('/',1)[-1]=='revoked'),None)
    if name is None:return set()
    try:return {key_id for key_id,_first in chain.parse_revocations(git_blob(source,name).decode('utf-8'))}
    except (chain.ChainError,UnicodeError):raise ValueError('PUBLICATION-KIT-SUMS-REVOKED-FORMAT') from None


def notes_name_the_kit_key(source,package_version,notes):
    """REVIEW-2 N-2: the release notes must show the full fingerprint of the key that signed the kit list, so the person
    can compare it with a second, independent source (Help of an installed version, the Gitea mirror, the author)."""
    import kit_sums,usign_format
    path='releases/'+kit_sums.asset_name(package_version)
    try:signature=git_blob(source,path+'.sig')
    except subprocess.CalledProcessError:return None
    key_id=usign_format.signature_key_id(signature).hex()
    text=git_blob(source,SIGNING_KEYS+'/'+key_id).decode('ascii').splitlines()[1].strip()
    fingerprint=hashlib.sha256(text.encode('ascii')).hexdigest()
    if fingerprint not in notes.decode('utf-8'):raise ValueError('PUBLICATION-NOTES-FINGERPRINT: %s'%fingerprint)
    return fingerprint


def signed_assets(artifact,package_version):
    """Signature, chain, proof, signed kit list and signed evidence manifest published next to the package when the record
    carries them."""
    import kit_sums
    sums=kit_sums.asset_name(package_version)
    evidence=ROOT/EVIDENCE_DIR/package_version/EVIDENCE_MANIFEST
    paths={artifact.name+'.sig':ROOT/'releases'/(artifact.name+'.sig'),'CHAIN.jsonl':ROOT/'releases/CHAIN.jsonl',
           package_version+'.ots':ROOT/'releases/ots'/(package_version+'.ots'),
           sums:ROOT/'releases'/sums,sums+'.sig':ROOT/'releases'/(sums+'.sig'),
           # R9: the signed evidence manifest under the name 02-install.sh looks for next to the package
           EVIDENCE_MANIFEST:evidence,EVIDENCE_MANIFEST+'.sig':Path(str(evidence)+'.sig')}
    if not paths[artifact.name+'.sig'].is_file():return {}
    return {name:path for name,path in paths.items() if path.is_file()}


def checked_signed_assets(source,artifact,package_version,directory=None):
    """Bind every uploaded signed asset to the reviewed commit, including exact-CI releases. With a directory, the
    returned paths are private copies of the committed bytes, so the uploaded files cannot change after the check."""
    paths=signed_assets(artifact,package_version)
    if not paths:return paths
    copies={}
    for asset,path in paths.items():
        name=path.relative_to(ROOT).as_posix()
        try:committed=git_blob(source,name)
        except subprocess.CalledProcessError:raise ValueError('PUBLICATION-SIGNED-ASSET-UNCOMMITTED') from None
        if path.is_symlink() or path.read_bytes()!=committed:
            raise ValueError('PUBLICATION-SIGNED-ASSET-MISMATCH')
        if directory is not None:
            target=Path(directory)/asset;target.parent.mkdir(parents=True,exist_ok=True)
            with open(target,'xb') as stream:stream.write(committed)
            os.chmod(target,0o400);copies[asset]=target
    checked_signatures(None,source,'releases/'+artifact.name,package_version)
    return copies if directory is not None else paths


# Alpha8 predates the signing tooling and public keys. Only this reviewed,
# immutable later snapshot may supply its detached public signing metadata.
# Its product tree and history are never selected for publication.
EXTERNAL_SIGNING_SOURCES={
    '37b2033b58ea8f60165ae85aecedc46c5a04434c':(
        '5bf54807c50ec7f3a19c1e9d89ae2a477c8302fd',
        '98bec145d06d2473ce4b343250009d59d6113a50'),
}


def external_signed_assets(source,ci_source,signing_source,artifact,package_version,package_hash,directory):
    """Verified public metadata from the one approved historical signing snapshot."""
    if EXTERNAL_SIGNING_SOURCES.get(signing_source)!=(source,ci_source):
        raise ValueError('PUBLICATION-SIGNING-SOURCE-SCOPE')
    package_path='releases/'+artifact.name
    payload=git_blob(signing_source,package_path)
    if payload!=artifact.read_bytes() or hashlib.sha256(payload).hexdigest()!=package_hash:
        raise ValueError('PUBLICATION-SIGNING-PACKAGE-MISMATCH')
    checked_signatures(None,signing_source,package_path,package_version)
    import chain,ots
    head=json.loads(git_blob(signing_source,'releases/CHAIN.jsonl').splitlines()[-1])['entry']
    if head['source_commit'] not in (source,ci_source) or head['origin']!='release':
        raise ValueError('PUBLICATION-SIGNING-PROVENANCE')
    proof=ots.parse(git_blob(signing_source,'releases/ots/'+package_version+'.ots'))
    if proof.hash_tag!=ots.OP_SHA256 or proof.digest!=hashlib.sha256(chain.canonical(head)).digest():
        raise ValueError('PUBLICATION-SIGNING-OTS-MISMATCH')
    names={artifact.name+'.sig':package_path+'.sig','CHAIN.jsonl':'releases/CHAIN.jsonl',
           package_version+'.ots':'releases/ots/'+package_version+'.ots'}
    keys=run('git','ls-tree','--name-only',signing_source,SIGNING_KEYS+'/').splitlines()
    for path in keys:
        name=Path(path).name
        if re.fullmatch('[0-9a-f]{16}',name):names[name+'.pub']=path
    assets={}
    for name,path in names.items():
        target=Path(directory)/name
        target.write_bytes(git_blob(signing_source,path))
        assets[name]=target
    return assets


def checked_source_receipt(value,source):
    """Accept exact-source CI, or its narrowly verified package-record child."""
    if not isinstance(value,list) or len(value)!=2:raise ValueError('PUBLICATION-CI-MATRIX')
    ci_source=value[0].get('source') if isinstance(value[0],dict) else None
    if ci_source==source:return checked_receipt(value,source),source
    if not isinstance(ci_source,str) or not re.fullmatch('[a-f0-9]{40}',ci_source):
        raise ValueError('PUBLICATION-CI-SOURCE')
    package_hash=checked_receipt(value,ci_source)
    checked_record_commit(ci_source,source,package_hash)
    return package_hash,ci_source


def checked_manifest(data,package_hash,release=None):
    app=data.get('application',{}) if isinstance(data,dict) else {}
    if not isinstance(app,dict) or app.get('sha256')!=package_hash or package_hash=='0'*64:
        raise ValueError('PUBLICATION-MANIFEST-PACKAGE-MISMATCH')
    # A test release of one package revision is tagged v<package_version> (v2.1.0-alpha13-136), next to the series tag.
    # -137 N2: the manifest's own release_tag must still be v<version> (the record path checked it, the exact-source path did not),
    # and v<package_version> only names a revision of that version (<version>-<number>).
    if release:
        version,tag,package=app.get('version'),app.get('release_tag'),app.get('package_version')
        if (not isinstance(version,str) or not version or tag!='v'+version
                or release not in (tag,'v'+str(package or ''))
                or (release!=tag and not re.fullmatch(re.escape(version)+r'-[0-9]+',str(package or '')))):
            raise ValueError('PUBLICATION-MANIFEST-TAG-MISMATCH')
    return app


def push_arguments(public):
    """Push the exact reviewed public commit, never a branch name that could have moved after review (F-02)."""
    if not isinstance(public,str) or not re.fullmatch('[a-f0-9]{40}',public):raise ValueError('PUBLICATION-LEDGER-SHA')
    return ['git','-c','credential.helper=','-c','credential.helper=!gh auth git-credential','-c','push.followTags=false',
            'push',URL,public+':refs/heads/main']


def checked_public_commit(public,parent,tree,read=None):
    """The public commit is a full SHA whose only parent and tree are the recorded ones (new and resumed runs)."""
    read=read or run
    for value in (public,parent):
        if not isinstance(value,str) or not re.fullmatch('[a-f0-9]{40}',value):raise ValueError('PUBLICATION-LEDGER-SHA')
    if (read('git','rev-parse','--verify',public+'^{commit}')!=public
            or read('git','rev-list','--parents','-n','1',public).split()!=[public,parent]
            or read('git','rev-parse',public+'^{tree}')!=tree):raise ValueError('PUBLICATION-RESUME-TREE')
    return public


# Folders that other tools update on GitHub between releases (news_release.py writes news/ locally AND on GitHub).
# A snapshot replaces the whole public tree, so a source whose copy differs would silently roll them back (12.12: -136
# removed news/ from GitHub and every router got 404 for the news). The owner's rule: keep them in the source, never lose them.
PRESERVED_PUBLIC=('news/',)


def preserved_public_mismatch(parent,source,read=None):
    """Paths under PRESERVED_PUBLIC whose blob differs between the public parent and the source (missing counts).
    -> sorted list, empty when the snapshot keeps them byte for byte."""
    read=read or run
    def listing(commit):
        rows={}
        for line in read('git','ls-tree','-r','--full-tree',commit,'--',*PRESERVED_PUBLIC).splitlines():
            meta,_,path=line.partition('\t')
            if path:rows[path]=meta.split()[-1]
        return rows
    public,local=listing(parent),listing(source)
    return sorted(path for path in set(public)|set(local) if public.get(path)!=local.get(path))


def checked_preserved_public(parent,source,read=None):
    wrong=preserved_public_mismatch(parent,source,read)
    if wrong:raise ValueError('PUBLICATION-NEWS-MISMATCH: the source differs from GitHub in '+', '.join(wrong[:8])+
                              ' - run news_release.py --sync into the source branch and commit first')


def public_deletions(parent,source,read=None):
    """-137 N4: files of the public parent that the snapshot would delete, outside PRESERVED_PUBLIC (checked separately)."""
    read=read or run
    def names(commit):return {n for n in read('git','ls-tree','-r','--name-only','--full-tree',commit).splitlines() if n}
    return sorted(n for n in names(parent)-names(source) if not n.startswith(PRESERVED_PUBLIC))


def warn_public_deletions(parent,source,read=None,say=None):
    """A warning only (the owner decides): print what would disappear from GitHub main. -> the list."""
    gone=public_deletions(parent,source,read)
    if gone:
        (say or (lambda text:print(text,file=sys.stderr)))('WARNING: PUBLICATION-DELETES-PUBLIC: the snapshot removes %d file(s) from GitHub main: %s%s'
                                                       %(len(gone),', '.join(gone[:12]),' ...' if len(gone)>12 else ''))
    return gone


def checked_resume_preserved(ledger,source,main_sha,fetch,read=None,contains=None):
    """-137 N1: a resumed run never skips the news/ guard: news/ of the source against the ledger's parent and, when GitHub main
    moved meanwhile (not the parent, not our public commit or a descendant of it = already pushed), against that current main too
    (fetched first). main_sha None (no --publish: nothing is pushed) = the parent only, offline."""
    parent,public=ledger.get('parent'),ledger.get('public')
    checked_preserved_public(parent,source,read)
    if main_sha is None or main_sha in (parent,public):return
    if not isinstance(main_sha,str) or not re.fullmatch('[a-f0-9]{40}',main_sha):raise ValueError('PUBLICATION-PARENT-SHA')
    fetch(main_sha)
    contains=contains or (lambda old,new:capture_text('git','merge-base','--is-ancestor',old,new).returncode==0)
    if contains(public,main_sha):return  # pushed already; later commits on main are not this snapshot's business
    checked_preserved_public(main_sha,source,read)


def snapshot_file(path,directory,expected_sha=None):
    """Read the file once, check those bytes, and keep a private read-only copy: later steps (scan, upload,
    release notes) use the copy, so replacing the original after validation cannot change what is published (F-03)."""
    path=Path(path)
    if path.is_symlink() or not path.is_file():raise ValueError('RELEASE-INPUT-FILE')
    data=path.read_bytes()
    digest=hashlib.sha256(data).hexdigest()
    if expected_sha is not None and digest!=expected_sha:raise ValueError('RELEASE-ARTIFACT-HASH')
    directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
    target=directory/path.name
    with open(target,'xb') as stream:
        stream.write(data);stream.flush();os.fsync(stream.fileno())
    os.chmod(target,0o400)
    if hashlib.sha256(target.read_bytes()).hexdigest()!=digest:raise ValueError('RELEASE-INPUT-SNAPSHOT')
    return target,digest


HELP_EPILOG="""
Release flow (CI source C, then the record as its direct child R):
  C  = the source commit. CI (scripts/offline-ci.ps1 -SourceCommit C) runs on C WITHOUT the package record: the record
       (package .ipk, .sha256, VERSION.json sha256, 02-install.sh EXPECTED_SHA/SIZE, signature, chain, OTS proof) cannot
       be inside the commit that CI tests, because the package is built from C. An exact-source CI run on a commit that
       already holds the record fails by design.
  R  = the record: ONE direct child commit of C that adds only those files (plus the notes). Check out R, then run
       this script with --source R and the receipt of C. It accepts R only if the receipt matches C and the diff C..R is
       exactly the allowed record scope (PUBLICATION-RECORD-SCOPE otherwise). Exact-source receipts (source == HEAD)
       are accepted too.
  Order: sign (keytool.py sign-release) -> commit the record as R -> --check-only -> --publish --release vX.Y.Z-alphaN.
Safety: HEAD must equal --source and be clean; no force push, only the exact reviewed commit is pushed to main as a
fast-forward; an existing tag is refused (RELEASE-TAG-EXISTS); secrets are scanned before anything is published.
Worktrees: the script may run from a linked git worktree. Ledgers (publication-<sha>.json, resume receipts) live in
<git common dir>/handoff, i.e. the main checkout's .git/handoff, never inside the worktree.
"""


def main():
    p=argparse.ArgumentParser(description=__doc__,epilog=HELP_EPILOG,formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--source',required=True);p.add_argument('--receipt',type=Path,required=True)
    p.add_argument('--resume',type=Path);p.add_argument('--publish',action='store_true');p.add_argument('--release');p.add_argument('--artifact',type=Path);p.add_argument('--notes',type=Path)
    p.add_argument('--check-only',action='store_true',help='offline validation only: no save, fetch, refs, ledger or publication')
    p.add_argument('--signing-source',help='exact approved historical commit supplying detached public signing assets')
    lab_mode.refuse_lab_environment()
    a=p.parse_args()
    with tempfile.TemporaryDirectory(prefix='reviewed-signing-') as directory:
        return publish(a,Path(directory))


def publish(a,signing_directory):
    if a.check_only and (a.publish or a.resume):raise ValueError('PUBLICATION-CHECK-ONLY-SCOPE')
    if not re.fullmatch('[a-f0-9]{40}',a.source):raise ValueError('SOURCE-SHA')
    if a.signing_source and not a.release:raise ValueError('PUBLICATION-SIGNING-SOURCE-SCOPE')
    if run('git','status','--porcelain'):raise ValueError('PUBLICATION-DIRTY')
    if run('git','rev-parse','HEAD')!=a.source:raise ValueError('PUBLICATION-NONCURRENT-SOURCE')
    package_hash,ci_source=checked_source_receipt(json.loads(a.receipt.read_text(encoding='utf-8-sig')),a.source)
    checked_manifest(json.loads((ROOT/'VERSION.json').read_text(encoding='utf-8-sig')),package_hash,a.release)
    if a.release:
        # Alpha, beta and release-candidate tags; a plain version tag (final release) stays a separate owner decision.
        if not (a.publish or a.check_only) or not re.fullmatch(r'v[0-9]+\.[0-9]+\.[0-9]+-(?:alpha|beta|rc)[0-9]+(?:-[0-9]+)?',a.release):raise ValueError('RELEASE-SCOPE')
        if not a.artifact or not a.notes or not a.notes.is_file():raise ValueError('RELEASE-ARTIFACT-HASH')
        # Everything after this point reads the validated private copies, never the caller's mutable paths (F-03).
        a.artifact,_=snapshot_file(a.artifact,signing_directory/'reviewed-artifact',package_hash)
        a.notes,_=snapshot_file(a.notes,signing_directory/'reviewed-notes')
        if not a.check_only:
            probe=capture_text('gh','api','repos/'+REPOSITORY+'/git/ref/tags/'+a.release,timeout=60)
            if probe.returncode==0 and not a.resume:raise ValueError('RELEASE-TAG-EXISTS')
            if probe.returncode!=0 and '404' not in probe.stderr:raise ValueError('RELEASE-TAG-LOOKUP-UNCONFIRMED')
    version=json.loads((ROOT/'VERSION.json').read_text(encoding='utf-8-sig'))['application']['package_version']
    signed=(external_signed_assets(a.source,ci_source,a.signing_source,a.artifact,version,package_hash,signing_directory)
            if a.signing_source else checked_signed_assets(a.source,a.artifact,version,signing_directory/'reviewed-signed')) if a.release else {}
    if a.release:notes_name_the_kit_key(a.source,version,a.notes.read_bytes())
    scan_publication(a.source,[f for f in (a.artifact,a.notes) if f]+list(signed.values()))
    if a.check_only:
        print(json.dumps(dict(result='PASS',check_only=True,source=a.source,ci_source=ci_source,
                              package_sha256=package_hash,signing_source=a.signing_source,signed_assets=sorted(signed)),sort_keys=True))
        return
    private=handoff_dir();private.mkdir(parents=True,exist_ok=True)
    tree=run('git','rev-parse',a.source+'^{tree}')
    if a.resume:
        receipt=a.resume.resolve()
        if receipt.parent!=private.resolve() or receipt.is_symlink() or not receipt.name.startswith('publication-'):raise ValueError('PUBLICATION-RESUME-PATH')
        ledger=json.loads(receipt.read_text(encoding='utf-8'))
        if any(ledger.get(key)!=value for key,value in [('source',a.source),('tree',tree),('package_sha256',package_hash),('planned_release',a.release),('signing_source',a.signing_source)]):raise ValueError('PUBLICATION-RESUME-IDENTITY')
        public=checked_public_commit(ledger.get('public'),ledger.get('parent'),tree)
        def fetch_main(sha):
            run('git','-c','gc.auto=0','fetch','--no-tags',URL,'refs/heads/main:refs/remotes/origin/main')
            if run('git','rev-parse','refs/remotes/origin/main')!=sha:raise ValueError('PUBLICATION-PARENT-MOVED')
        checked_resume_preserved(ledger,a.source,run('gh','api','repos/'+REPOSITORY+'/git/ref/heads/main','--jq','.object.sha')
                                 if a.publish else None,fetch_main)
    else:
        canonical=run('git','branch','--show-current');save(canonical)
        parent=run('gh','api','repos/'+REPOSITORY+'/git/ref/heads/main','--jq','.object.sha')
        run('git','-c','gc.auto=0','fetch','--no-tags',URL,'refs/heads/main:refs/remotes/origin/main')
        if run('git','rev-parse','refs/remotes/origin/main')!=parent:raise ValueError('PUBLICATION-PARENT-MOVED')
        if not re.fullmatch('[a-f0-9]{40}',parent):raise ValueError('PUBLICATION-PARENT-SHA')
        checked_preserved_public(parent,a.source)
        warn_public_deletions(parent,a.source)
        public=run('git','commit-tree',tree,'-p',parent,input='Reviewed local snapshot '+a.source+'\n\nDual-runtime CI package SHA256 '+package_hash+'\n')
        checked_public_commit(public,parent,tree)
        scan_new_commit(public,parent)
        branch='feature/github-publication-'+public[:12]
        run('git','update-ref','refs/heads/'+branch,public,'0'*40);save(branch)
        ledger={'source':a.source,'ci_source':ci_source,'record_commit_verified':ci_source!=a.source,'public':public,'parent':parent,'tree':tree,'package_sha256':package_hash,'gitea_saved':True,'github_published':False,'planned_release':a.release,'notes_sha256':hashlib.sha256(a.notes.read_bytes()).hexdigest() if a.release else None}
        ledger['signing_source']=a.signing_source
        receipt=private/('publication-'+public+'.json')
    def persist(value):
        pending=receipt.with_suffix('.pending')
        with pending.open('w',encoding='utf-8') as stream:
            json.dump(value,stream,indent=2);stream.flush();os.fsync(stream.fileno())
        os.replace(pending,receipt)
    persist(ledger)
    class Remote:
        def main(self):return run('gh','api','repos/'+REPOSITORY+'/git/ref/heads/main','--jq','.object.sha')
        def push(self):run(*push_arguments(public))
        def lookup(self,endpoint):
            return lookup_json(endpoint)
        def tag(self):
            row=self.lookup('git/ref/tags/'+a.release)
            return None if row is None else row['object']['sha']
        def create_tag(self):run('gh','api','repos/'+REPOSITORY+'/git/refs','-f','ref=refs/tags/'+a.release,'-f','sha='+public)
        def release(self):return self.lookup('releases/tags/'+a.release)
        def create_release(self):run('gh','release','create',a.release,'--repo',REPOSITORY,'--verify-tag','--prerelease','--notes-file',str(a.notes))
        def expected_assets(self):
            return [(a.artifact.name,package_hash),(a.artifact.name+'.sha256',checksum_sha)]+[
                (name,hashlib.sha256(path.read_bytes()).hexdigest()) for name,path in sorted(signed.items())]
        def asset_hash(self,name):
            release=self.release()
            if release is None or not any(item.get('name')==name for item in release.get('assets',[])):return None
            with tempfile.TemporaryDirectory(prefix='download-',dir=private) as directory:
                run('gh','release','download',a.release,'--repo',REPOSITORY,'--pattern',name,'--dir',directory)
                return hashlib.sha256((Path(directory)/name).read_bytes()).hexdigest()
        def upload(self,name):
            asset=a.artifact if name==a.artifact.name else signed[name] if name in signed else checksum_path
            run('gh','release','upload',a.release,str(asset),'--repo',REPOSITORY)
    if a.release:
        checksum_dir=private/('checksum-'+public);checksum_dir.mkdir(exist_ok=True)
        checksum_path=checksum_dir/(a.artifact.name+'.sha256')
        checksum_path.write_text(package_hash+'  '+a.artifact.name+'\n',encoding='utf-8')
        checksum_sha=hashlib.sha256(checksum_path.read_bytes()).hexdigest()
        notes_sha=hashlib.sha256(a.notes.read_bytes()).hexdigest()
        if a.resume and ledger.get('notes_sha256')!=notes_sha:raise ValueError('RELEASE-NOTES-MISMATCH')
        ledger['notes_sha256']=notes_sha;persist(ledger)
    if a.publish:
        sys.path.insert(0,str(ROOT/'scripts'))
        from publication_resume import finish
        finish(ledger,Remote(),persist)
    print(json.dumps(ledger,sort_keys=True))

if __name__=='__main__':main()
