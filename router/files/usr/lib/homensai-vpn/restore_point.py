# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""«Вернуть как было» / "Restore as it was" from the page (R6, 2.1.0-alpha12). Lua twin of the checks: lua/restore_point.lua.

Owner decision 07.11.2026: before every install router-test-kit/02-install.sh keeps a copy of the router settings ON the
router (sysupgrade -b) in DIRECTORY (/root/homensai-preinstall, mode 0700/0600, the last two copies, outside the package),
since this release with a sidecar BACKUP.sha256; the encrypted copy on the computer is the second copy.

  restore_info  {}                          read ACL. The newest copy and its check: PREINSTALL-RESTORE-READY,
                                            PREINSTALL-RESTORE-NO-COPY, PREINSTALL-RESTORE-COPY-DAMAGED (checksum, sidecar,
                                            gzip, archive member, protected path, size), PREINSTALL-RESTORE-NO-SYSUPGRADE;
                                            sha256 of the checked copy; running (a living restore owns the router);
                                            reconcile + previous when an earlier restore may have been applied partly or
                                            its reboot was not seen; the last journal row.
  restore_apply {confirm:true, file:NAME[, sha256:HEX][, reconcile:true]}
                                            write ACL. Under the control lock, in this order: refused while a restore lives
                                            (PREINSTALL-RESTORE-ALREADY-RUNNING), during a package operation
                                            (PREINSTALL-RESTORE-MAINTENANCE), while a policy writer is recorded
                                            (PREINSTALL-RESTORE-WRITER-PENDING), while an earlier restore is unresolved and
                                            the owner did not confirm reconcile (PREINSTALL-RESTORE-RECONCILE-REQUIRED),
                                            without a copy, when the newest copy is not the confirmed one or its sha256
                                            differs from the confirmed one (PREINSTALL-RESTORE-COPY-CHANGED), with a damaged
                                            copy. Then the restore OWNS the router (alpha12-25, PLAN-REVIEW F01/F02/F03/F05):
                                            an exclusive flock on RUNTIME/restore-owner.lock, held by this process, inherited
                                            by the detached run and by sysupgrade -r itself (the kernel drops it only when
                                            the last of them ends: no age, no PID guess); the VERIFIED bytes are written to a
                                            private staging file in RAM (the copy restored later is exactly the confirmed
                                            one, whatever happens to the originals); the durable phase record
                                            DIRECTORY/restore-state.json says PREPARING; the marker restore-running.json is
                                            written. The owner's Stop (auto_control.stop: the Stop latch also cancels the
                                            resume after the reboot), PREINSTALL-RESTORE-STARTED in the journal and the
                                            system log, the detached run.

The run: WAITING (Telegram, DELAY s) -> VERIFYING (the staged bytes against the confirmed sha256 and the archive rules) ->
APPLYING (written and fsynced BEFORE sysupgrade -r STAGED) -> APPLIED -> REBOOT_REQUESTED (written before the reboot
command). Outcomes: FAILED_NO_APPLY (PREINSTALL-RESTORE-FAILED: nothing was replaced), FAILED_POSSIBLY_PARTIAL
(PREINSTALL-RESTORE-POSSIBLY-PARTIAL: sysupgrade began and failed - settings may be partly replaced), APPLIED_REBOOT_FAILED
(PREINSTALL-RESTORE-REBOOT-FAILED: settings restored, the reboot did not happen), REBOOTING (the reboot was requested; the
record says REBOOT_REQUESTED until another boot id is seen). From APPLYING on, an auto-resume.json the old copy may bring
back is removed: Auto never starts by itself after this restore. Nothing is ever replayed automatically: an unresolved
record (APPLYING without a living owner, POSSIBLY_PARTIAL, APPLIED or REBOOT_REQUESTED in the same boot, REBOOT_FAILED, an
unreadable record) needs the owner's explicit reconcile:true for the next restore.

The journal (JOURNAL, JSON lines, the newest JOURNAL_KEEP) and the phase record live next to the copies, outside the tree a
restore replaces; archive members under that directory are refused (member policy). Checks are the same in Lua (shared
cases router/tests/restore_point_cases.json); Lua gives no answer (agent.py answers) while a restore marker exists or the
record is unresolved, because only this side can test the owner lock. lifecycle_guard.py keeps a dependency-free copy of
owner_state() for the package hooks.
"""
import fcntl
import hashlib
import io
import json
import os
import re
import stat
import time
from pathlib import Path

DIRECTORY=Path('/root/homensai-preinstall')
RUNTIME=Path('/var/run/homensai-vpn')
PERSIST=Path('/etc/homensai-vpn')
PROC=Path('/proc')
SYSUPGRADE='/sbin/sysupgrade'
NAME=re.compile(r'backup-([0-9]{4})([0-9]{2})([0-9]{2})-([0-9]{2})([0-9]{2})([0-9]{2})\.tar\.gz')
HEX64=re.compile(r'[0-9a-f]{64}')
OP_RX=re.compile(r'[0-9a-f]{32}')
BOOT_RX=re.compile(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}')
SIDECAR_MAX=4096
MAX_SIZE=32*1024*1024        # alpha12-25: real copies are KiB..1 MiB; the check, the repack and the RAM staging stay bounded
MAX_UNPACKED=64*1024*1024
MAX_MEMBERS=10000
RUNNING='restore-running.json'
OWNER_LOCK='restore-owner.lock'
STATE='restore-state.json'
JOURNAL='restore-journal.log'
JOURNAL_KEEP=20
DELAY=8
RUN_ARGV=b'restore_point.py\x00run\x00'
SYSUPGRADE_RESTORE=b'sysupgrade\x00-r\x00'   # a sysupgrade -r left by a killed run (an alpha12-24 run holds no owner lock)
READY='PREINSTALL-RESTORE-READY'
NO_COPY='PREINSTALL-RESTORE-NO-COPY'
DAMAGED='PREINSTALL-RESTORE-COPY-DAMAGED'
NO_SYSUPGRADE='PREINSTALL-RESTORE-NO-SYSUPGRADE'
FAILED='PREINSTALL-RESTORE-FAILED'
PARTIAL='PREINSTALL-RESTORE-POSSIBLY-PARTIAL'
REBOOT_FAILED='PREINSTALL-RESTORE-REBOOT-FAILED'
REBOOTING='PREINSTALL-RESTORE-REBOOTING'
RECONCILE='PREINSTALL-RESTORE-RECONCILE-REQUIRED'
ALREADY='PREINSTALL-RESTORE-ALREADY-RUNNING'
OWN_ON='PREINSTALL-RESTORE-OWN-MODE-ON'   # a94 B8: the own VPN module mode is not off (VPN-INST-186)
OWN_MODE_FILE='/etc/homensai-ov/mode.json'
PRE_APPLY=('PREPARING','WAITING','VERIFYING')
PHASES=PRE_APPLY+('APPLYING','APPLIED','REBOOT_REQUESTED','FAILED_NO_APPLY','FAILED_POSSIBLY_PARTIAL','APPLIED_REBOOT_FAILED')
# Archive members a restore must never write: RAM and pseudo file systems, the package code (refused: COPY-DAMAGED protected).
# Members under EXCLUDED are accepted but left out of the staged archive: the copies, the journal and the phase record
# (present when an owner keeps /root in /etc/sysupgrade.conf: a restore never rewinds its own records) and the install trust
# state of keep.d (the verified release chain and the owner's local keys: a restore never lowers the downgrade floor).
EXCLUDED=('root/homensai-preinstall','etc/homensai-vpn/chain.jsonl','etc/homensai-vpn/keys.local',
          'etc/homensai-vpn/auto-resume.json')   # a12-40: the owner-start marker of the old copy never reaches the flash (no power-cut window)
# PROTECTED: every file the package owns except its conffile etc/config/homensai_vpn (refused: a restore never replaces
# program code, its trusted release keys or hooks), and RAM/pseudo file systems. a12-36: etc/init.d/homensai-wgseed (the early WG
# seed of -34/-35, no longer shipped; postinst removes it) STAYS here: a restore never writes that old boot script back.
PROTECTED=('var','tmp','proc','sys','dev','overlay','rom','usr/lib/homensai-vpn','usr/libexec/rpcd/homensai-vpn',
           'www/luci-static/resources/homensai-vpn','www/luci-static/resources/view/homensai-vpn','usr/share/homensai-vpn',
           'etc/init.d/homensai-vpn','etc/init.d/homensai-wgseed','etc/homensai-vpn/keys','usr/share/rpcd/acl.d/luci-app-homensai-vpn.json',
           'lib/upgrade/keep.d/homensai-vpn','usr/lib/lua/canon_c.so','usr/lib/lua/luci/controller/homensai_vpn.lua',
           'usr/sbin/homensai-vpn-diag','usr/sbin/homensai-vpn-emergency','usr/sbin/homensai-vpn-integrity',
           'usr/sbin/homensai-vpn-server-key','usr/sbin/homensai-vpn-trust-key','usr/share/gl-download.d/homensai-vpn',
           'usr/share/licenses/homensai-auto-vpn','usr/share/luci/menu.d/luci-app-homensai-vpn.json',
           'etc/hotplug.d/iface/15-homensai-wgseed','etc/hotplug.d/iface/60-homensai-view','etc/hotplug.d/iface/61-homensai-carry',
           'etc/hotplug.d/net/60-homensai-view','etc/hotplug.d/wireguard/60-homensai')
OPENVPN_DIR=Path('/etc/openvpn')
OPENVPN_CONFIG=Path('/etc/config/openvpn')
IMPORT_FILE=re.compile(r'homensai_[A-Za-z][A-Za-z0-9_]{0,10}\.(ovpn|auth)')


def prune_import_files(openvpn_dir=None,config=None):
    """Item 159 F-16: files written by "Add a VPN channel" (/etc/openvpn/homensai_NAME.ovpn and .auth) hold VPN keys.
    sysupgrade -r restores the settings but never deletes a file the copy does not contain, so after "Restore as it
    was" such a file stays with no channel using it. A file whose NAME.ovpn no OpenVPN section names any more is
    deleted (with its .auth); one a section still names stays (its channel works). -> (removed, kept) name lists."""
    openvpn_dir=OPENVPN_DIR if openvpn_dir is None else Path(openvpn_dir)
    config=OPENVPN_CONFIG if config is None else Path(config)
    try:text=config.read_text(encoding='utf-8',errors='replace')
    except OSError:text=''
    removed,kept=[],[]
    try:names=sorted(os.listdir(str(openvpn_dir)))
    except OSError:return removed,kept
    for name in names:
        path=openvpn_dir/name
        if not IMPORT_FILE.fullmatch(name) or path.is_symlink() or not path.is_file():continue
        if str(openvpn_dir/(name.rsplit('.',1)[0]+'.ovpn')) in text:kept.append(name);continue
        try:path.unlink();removed.append(name)
        except OSError:kept.append(name)
    return removed,kept


def _regular(path):
    try:st=os.lstat(str(path))
    except OSError:return None
    return st if stat.S_ISREG(st.st_mode) else None


def inspect(directory=None):
    """-> None (no copy) or {file, size, saved, sidecar, count}: the newest copy by its name (the date stamp sorts).
    sidecar: True (a regular .sha256), False (none), 'other' (something that is not a regular file: refused by verify)."""
    directory=DIRECTORY if directory is None else Path(directory)
    try:
        if directory.is_symlink():return None
        names=sorted(name for name in os.listdir(str(directory)) if NAME.fullmatch(name) and _regular(directory/name))
    except OSError:return None
    if not names:return None
    name=names[-1];st=_regular(directory/name)
    if st is None:return None
    y,mo,d,h,mi,s=NAME.fullmatch(name).groups()
    side=directory/(name+'.sha256')
    sidecar=True if _regular(side) is not None else ('other' if os.path.lexists(str(side)) else False)
    return {'file':name,'size':st.st_size,'saved':'%s-%s-%s %s:%s:%s'%(y,mo,d,h,mi,s),'sidecar':sidecar,'count':len(names)}


def sidecar_digest(raw,name):
    """F06 (alpha12-25), the one sidecar grammar of both twins: at most SIDECAR_MAX bytes of ASCII, ONE line
    `<64 lowercase hex>[<blanks>[*]NAME]<blanks>` with an optional final LF or CRLF, NAME = the copy's basename or a path
    ending in /basename. The install kit writes the bare digest; `sha256sum FILE > FILE.sha256` is accepted too.
    -> the digest or None."""
    if not isinstance(raw,bytes) or len(raw)>SIDECAR_MAX:return None
    try:text=raw.decode('ascii')
    except UnicodeDecodeError:return None
    if text.endswith('\r\n'):text=text[:-2]
    elif text.endswith('\n'):text=text[:-1]
    if any(ord(c)<32 and c!='\t' or ord(c)==127 for c in text):return None
    match=re.fullmatch(r'([0-9a-f]{64})(?:[ \t]+\*?([^ \t].*?))?[ \t]*',text)
    if not match:return None
    tail=match.group(2)
    if tail is not None and tail!=name and not tail.endswith('/'+name):return None
    return match.group(1)


def member_path(name,is_dir):
    """F07 (alpha12-25), the shared archive member path rule. -> (normalized, None) | ('', None) for the root entry of a
    directory | (None, reason). The raw POSIX components are checked; nothing is normalized into an allowed path."""
    if not isinstance(name,str) or not name or '\\' in name or any(ord(c)<32 or ord(c)==127 for c in name):return None,'member'
    n=name[2:] if name.startswith('./') else name
    if is_dir and n.endswith('/'):n=n[:-1]
    if n in ('','.'):return ('',None) if is_dir else (None,'member')
    if n.startswith('/'):return None,'member'
    parts=n.split('/')
    if any(part in ('','.','..') for part in parts):return None,'member'
    if excluded(n):return n,None
    for protected in PROTECTED:
        head=protected.split('/')
        if parts[:len(head)]==head:return None,'protected'
    return n,None


def excluded(n):
    return any(n==prefix or n.startswith(prefix+'/') for prefix in EXCLUDED)


def check_members(members):
    """members: iterable of (name, kind in file|dir|symlink|hardlink|other, linkname) in archive order -> reason or None."""
    seen=set();files=set();links=[];config=False;count=0
    for name,kind,linkname,*mode in members:
        count+=1
        if count>MAX_MEMBERS:return 'size'
        if kind=='other' or mode and kind!='dir' and mode[0]&0o6000:return 'member'   # devices, FIFOs, sparse, setuid/setgid
        n,why=member_path(name,kind=='dir')
        if why:return why
        if n=='':continue
        if n in seen:
            # a real OpenWrt 21.02 sysupgrade -b lists etc/uhttpd.crt and .key twice (VM evidence lab/a1225-vm): two regular
            # files of one name are harmless (tar keeps the last); any other duplicate (dir, link, a type change) is refused
            if kind=='file' and n in files:continue
            return 'member'
        seen.add(n)
        if kind=='symlink':
            if n.startswith('etc/config/'):return 'member'   # UCI files are regular files: never a link out of /etc/config
            links.append(n)
        elif kind=='hardlink':
            target,why=member_path(linkname,False)
            if why or not target or target not in files or excluded(target)!=excluded(n):return why or 'member'
        if kind=='file':files.add(n)
        if kind!='dir' and n.startswith('etc/config/'):config=True
    for link in links:
        prefix=link+'/'
        if any(other.startswith(prefix) for other in seen):return 'member'
    return None if config else 'archive'


def _tar_members(unpacked):
    import tarfile
    with tarfile.open(fileobj=io.BytesIO(unpacked),mode='r:') as archive:
        count=0
        while True:
            item=archive.next()
            if item is None:return
            count+=1
            if count>MAX_MEMBERS+1:return
            kind=('other' if item.issparse() else 'dir' if item.isdir() else 'file' if item.isreg() else 'symlink' if item.issym()
                  else 'hardlink' if item.islnk() else 'other')
            yield item.name,kind,item.linkname,item.mode


def check_bytes(raw,sidecar,name):
    """-> (code or None, details) for the copy bytes; sidecar: None (no sidecar), bytes (its content) or False (present but
    not a regular/readable file)."""
    import gzip,tarfile,zlib   # lazy: control RPCs import this module for control_blocker only
    if not raw or len(raw)>MAX_SIZE:return DAMAGED,{'reason':'size'}
    digest=hashlib.sha256(raw).hexdigest()
    details={'checksum':'gzip','sha256':digest}
    if sidecar is not None:
        expected=sidecar_digest(sidecar,name) if sidecar is not False else None
        if expected is None:return DAMAGED,dict(details,reason='sidecar')
        if expected!=digest:return DAMAGED,dict(details,reason='checksum')
        details['checksum']='sha256'
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:unpacked=stream.read(MAX_UNPACKED+1)
    except (OSError,EOFError,ValueError,zlib.error):
        return DAMAGED,dict(details,reason='gzip')
    if len(unpacked)>MAX_UNPACKED:return DAMAGED,dict(details,reason='size')
    try:reason=check_members(_tar_members(unpacked))
    except (tarfile.TarError,OSError,ValueError,EOFError,UnicodeError):return DAMAGED,dict(details,reason='archive')
    if reason:return DAMAGED,dict(details,reason=reason)
    return None,details


def read_copy(entry,directory=None):
    """-> (code or None, details, raw bytes or None)."""
    directory=DIRECTORY if directory is None else Path(directory)
    path=directory/entry['file']
    try:
        with open(str(path),'rb') as handle:raw=handle.read(MAX_SIZE+1)
    except OSError:return DAMAGED,{'reason':'unreadable'},None
    sidecar=None
    if entry.get('sidecar')=='other':sidecar=False
    elif entry.get('sidecar'):
        try:
            fd=os.open(str(path)+'.sha256',os.O_RDONLY|getattr(os,'O_NOFOLLOW',0))
            with os.fdopen(fd,'rb') as handle:sidecar=handle.read(SIDECAR_MAX+1)
        except OSError:sidecar=False
    code,details=check_bytes(raw,sidecar,entry['file'])
    return code,details,(None if code else raw)


def verify(entry,directory=None):
    """-> (code or None, details): None when the copy is whole. details: {checksum: sha256|gzip, sha256[, reason]}."""
    code,details,_raw=read_copy(entry,directory)
    return code,details


def journal_last(directory=None):
    """The newest journal row (dict) or None."""
    directory=DIRECTORY if directory is None else Path(directory)
    try:
        with open(str(directory/JOURNAL),'rb') as handle:lines=handle.read(262144).decode('utf-8','replace').splitlines()
    except OSError:return None
    for line in reversed(lines):
        try:row=json.loads(line)
        except ValueError:continue
        if isinstance(row,dict) and isinstance(row.get('code'),str):
            return {key:row.get(key) for key in ('time','code','file') if key in row}
    return None


def _durable_replace(directory,name,text):
    """Atomic durable write: temporary file fsynced, renamed, directory fsynced. Raises OSError."""
    directory=Path(directory)
    if directory.is_symlink():raise OSError('symlinked directory')
    pending=directory/('.%s.%d.%s.pending'%(name,os.getpid(),os.urandom(4).hex()))
    fd=os.open(str(pending),os.O_WRONLY|os.O_CREAT|os.O_TRUNC|getattr(os,'O_NOFOLLOW',0),0o600)
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as stream:
            stream.write(text);stream.flush();os.fsync(stream.fileno())
        os.replace(str(pending),str(directory/name))
    except BaseException:
        _unlink(pending);raise
    dfd=os.open(str(directory),os.O_RDONLY)
    try:os.fsync(dfd)
    finally:os.close(dfd)


def journal(row,directory=None):
    """Append one row (keeps the newest JOURNAL_KEEP). Never raises: the system log has the same line."""
    directory=DIRECTORY if directory is None else Path(directory)
    path=directory/JOURNAL
    try:
        if directory.is_symlink() or path.is_symlink():return False
        try:
            with open(str(path),'rb') as handle:old=handle.read(262144).decode('utf-8','replace').splitlines()
        except FileNotFoundError:old=[]
        lines=[line for line in old if line.strip()][-(JOURNAL_KEEP-1):]+[json.dumps(row,ensure_ascii=True,sort_keys=True,separators=(',',':'))]
        _durable_replace(directory,JOURNAL,'\n'.join(lines)+'\n')
        return True
    except OSError:return False


def log(line):
    import subprocess
    try:subprocess.run(['logger','-t','homensai-vpn',line],timeout=5,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    except (OSError,subprocess.SubprocessError):pass


# ---- ownership, phase record, classification (PLAN-REVIEW F01/F03/F05) ----------------------------------------------

def boot_identity(proc=None):
    try:value=(Path(proc or PROC)/'sys/kernel/random/boot_id').read_text(encoding='ascii').strip()
    except (OSError,ValueError,UnicodeDecodeError):return None
    return value if BOOT_RX.fullmatch(value) else None


def restore_process(proc=None):
    """True when a `restore_point.py run` or a `sysupgrade -r` process exists (also an alpha12-24 run, which holds no owner
    lock, and a sysupgrade it left behind), False when none, None when /proc cannot be read."""
    try:entries=list(Path(proc or PROC).iterdir())
    except OSError:return None
    for entry in entries:
        if not entry.name.isdigit():continue
        try:command=(entry/'cmdline').read_bytes()
        except (FileNotFoundError,ProcessLookupError):continue
        except OSError:return None
        if RUN_ARGV in command or SYSUPGRADE_RESTORE in command:return True
    return False


def owner_state(runtime=None,proc=None):
    """'none' (no restore marker), 'live' (the owner lock is held or a run process exists), 'orphan' (a marker nobody
    holds), 'unknown' (cannot tell: counts as live). Same rules in lifecycle_guard.restore_owner_state."""
    runtime=RUNTIME if runtime is None else Path(runtime)
    marked=os.path.lexists(str(runtime/RUNNING))
    try:fd=os.open(str(runtime/OWNER_LOCK),os.O_RDWR|getattr(os,'O_NOFOLLOW',0))
    except FileNotFoundError:fd=None
    except OSError:return 'unknown' if marked else 'none'
    if fd is not None:
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):return 'unknown'
            fcntl.flock(fd,fcntl.LOCK_SH|fcntl.LOCK_NB)   # a probe conflicts only with the owner's exclusive lock
        except BlockingIOError:return 'live'   # also without a marker: e.g. a sysupgrade still extracting after its run ended
        except OSError:return 'unknown' if marked else 'none'
        finally:os.close(fd)
    if not marked:return 'none'
    alive=restore_process(proc)
    if alive is None:return 'unknown'
    return 'live' if alive else 'orphan'


def read_state(directory=None):
    """The phase record: None (absent), False (unreadable/invalid: treated as unresolved), else the dict."""
    path=(DIRECTORY if directory is None else Path(directory))/STATE
    try:
        if not os.path.lexists(str(path)):return None
        if _regular(path) is None:return False
        with open(str(path),'rb') as handle:raw=handle.read(4097)
        if len(raw)>4096:return False
        row=json.loads(raw.decode('utf-8'))
    except (OSError,ValueError,UnicodeDecodeError,RecursionError):return False
    if (not isinstance(row,dict) or row.get('schema')!=1 or not isinstance(row.get('op'),str) or not OP_RX.fullmatch(row['op'])
            or row.get('phase') not in PHASES or not isinstance(row.get('file'),str) or not NAME.fullmatch(row['file'])
            or not isinstance(row.get('sha256'),str) or not HEX64.fullmatch(row['sha256'])
            or 'stage_sha256' in row and (not isinstance(row['stage_sha256'],str) or not HEX64.fullmatch(row['stage_sha256']))):return False
    return row


def write_state(row,directory=None):
    _durable_replace(DIRECTORY if directory is None else directory,STATE,json.dumps(row,sort_keys=True,separators=(',',':')))


def _valid_previous(state):
    previous=state.get('previous') if isinstance(state,dict) else None
    if not isinstance(previous,dict) or previous.get('phase') not in PHASES or previous.get('phase') in PRE_APPLY:return None
    return previous


def classify(state,boot,owner):
    """-> 'none' (nothing unresolved), 'done' (the requested reboot happened), 'running' (the living owner's restore) or
    'fence' (unresolved: a new restore needs the owner's reconcile:true). Lua twin: lua/restore_point.lua M.settled (the
    cases without a marker)."""
    live=owner in ('live','unknown')
    if state is None:
        # a marker of an alpha12-24 restore (no phase record) whose run is gone: it may have reached sysupgrade -r
        return 'fence' if owner=='orphan' else 'running' if live else 'none'
    if state is False:return 'running' if live else 'fence'
    phase=state['phase'];marked=state.get('boot')
    other_boot=isinstance(marked,str) and BOOT_RX.fullmatch(marked) is not None and boot is not None and marked!=boot
    if phase=='FAILED_NO_APPLY':return 'none'
    if phase in PRE_APPLY:
        if live and not other_boot:return 'running'
        # a restore that died before APPLYING replaced nothing: an unresolved record it replaced is still the truth
        previous=state.get('previous')
        if isinstance(previous,dict) and previous.get('phase')=='UNREADABLE':return 'fence'
        return classify(_valid_previous(state),boot,'none') if _valid_previous(state) else 'none'
    # the settings were applied and the router has booted since: the restore is complete
    if phase in ('APPLIED','REBOOT_REQUESTED','APPLIED_REBOOT_FAILED') and other_boot:return 'done'
    if phase in ('APPLYING','APPLIED','REBOOT_REQUESTED') and live and not other_boot:return 'running'
    return 'fence'


def reboot_required(state,boot):
    """True while restored settings wait for the reboot (APPLIED, REBOOT_REQUESTED, APPLIED_REBOOT_FAILED in this boot)."""
    if isinstance(state,dict) and state.get('phase') in PRE_APPLY and _valid_previous(state):state=_valid_previous(state)
    if not isinstance(state,dict) or state.get('phase') not in ('APPLIED','REBOOT_REQUESTED','APPLIED_REBOOT_FAILED'):return False
    marked=state.get('boot')
    if not (isinstance(marked,str) and BOOT_RX.fullmatch(marked)) or boot is None:return False   # cannot tell: never a lasting block
    return marked==boot


def control_blocker(directory=None,runtime=None,proc=None):
    """N1 (alpha12-25) for auto_control.maintenance_blocker: Start, manual switch, return, the failure and speed tests and
    the supervisor's new sessions wait while a restore lives (PREINSTALL-RESTORE-ALREADY-RUNNING) or its restored
    settings wait for the reboot (PREINSTALL-RESTORE-REBOOT-REQUIRED). Stop is never refused. An unknown owner does not
    block these (only a restore and the package hooks treat unknown as alive). Never raises."""
    try:
        if owner_state(runtime,proc)=='live':return ALREADY
        if reboot_required(read_state(directory),boot_identity(proc)):return 'PREINSTALL-RESTORE-REBOOT-REQUIRED'
    except Exception:return None
    return None


def _public_previous(state):
    if state is None:return {'phase':'LEGACY'}   # an alpha12-24 restore marker without a phase record
    if not isinstance(state,dict):return {'phase':'UNREADABLE'}
    return {key:state.get(key) for key in ('phase','file','time','reason') if state.get(key) is not None}


def own_mode_on(path=None):
    """a94 B8 (A-05): the own VPN module is not off: its mode.json exists and its 'mode' is anything but 'off' (an unreadable file counts as on:
    the restore is refused, never risked). A missing file = the module never ran = off. Lua twin: M.own_mode_on."""
    try:raw=Path(OWN_MODE_FILE if path is None else path).read_bytes()
    except FileNotFoundError:return False
    except OSError:return True
    try:mode=json.loads(raw.decode('utf-8')).get('mode')
    except (ValueError,AttributeError):return True
    return mode!='off'


def info(arguments,directory=None,sysupgrade=SYSUPGRADE,runtime=None,proc=None,own=None):
    """RPC restore_info {} -> {available, code, file, size, saved, checksum, sha256, count, running, own_mode, last[, reconcile,
    previous]}. own_mode (a94 B8): the own VPN module is on - the copy is shown but never READY (code PREINSTALL-RESTORE-OWN-MODE-ON)."""
    if arguments not in ({},None):return {'available':False,'code':'PREINSTALL-RESTORE-FIELDS'}
    runtime=RUNTIME if runtime is None else Path(runtime)
    owner=owner_state(runtime,proc)
    state=read_state(directory)
    kind=classify(state,boot_identity(proc),owner)
    own=own_mode_on() if own is None else bool(own)
    reply={'available':False,'running':owner in ('live','unknown'),'own_mode':own,'last':journal_last(directory)}
    if kind=='fence':reply.update(reconcile=True,previous=_public_previous(state))
    entry=inspect(directory)
    if entry is None:return dict(reply,code=NO_COPY)
    reply.update(file=entry['file'],size=entry['size'],saved=entry['saved'],count=entry['count'])
    code,details=verify(entry,directory)
    reply['checksum']=details.get('checksum')
    if code:return dict(reply,code=code,reason=details.get('reason'))
    reply['sha256']=details.get('sha256')
    if not os.path.exists(sysupgrade):return dict(reply,code=NO_SYSUPGRADE)
    if own:return dict(reply,code=OWN_ON)
    return dict(reply,available=True,code=READY)


def fields_ok(arguments):
    if not isinstance(arguments,dict) or not {'confirm','file'}<=set(arguments)<={'confirm','file','sha256','reconcile'}:return False
    if arguments['confirm'] is not True or not isinstance(arguments['file'],str) or not NAME.fullmatch(arguments['file']):return False
    if 'sha256' in arguments and (not isinstance(arguments['sha256'],str) or not HEX64.fullmatch(arguments['sha256'])):return False
    if 'reconcile' in arguments and type(arguments['reconcile']) is not bool:return False
    return True


def refusal(arguments,directory=None,sysupgrade=SYSUPGRADE,running=False,maintenance=None,writer=False,fence=False,keep=False,own=False):
    """The checks of restore_apply in their order -> (code or None, entry, details). Same order in Lua (M.refusal).
    keep=True adds the verified bytes as details['raw']."""
    if not fields_ok(arguments):return 'PREINSTALL-RESTORE-FIELDS',None,{}
    if own:return OWN_ON,None,{}   # a94 B8: the module would take the VPN from the restored GL after the reboot
    if running:return ALREADY,None,{}
    if maintenance:return 'PREINSTALL-RESTORE-MAINTENANCE',None,{}
    if writer:return 'PREINSTALL-RESTORE-WRITER-PENDING',None,{}
    if fence and arguments.get('reconcile') is not True:return RECONCILE,None,{}
    entry=inspect(directory)
    if entry is None:return NO_COPY,None,{}
    if entry['file']!=arguments['file']:return 'PREINSTALL-RESTORE-COPY-CHANGED',entry,{}
    code,details,raw=read_copy(entry,directory)
    if code:return code,entry,details
    if 'sha256' in arguments and arguments['sha256']!=details['sha256']:return 'PREINSTALL-RESTORE-COPY-CHANGED',entry,details
    if not os.path.exists(sysupgrade):return NO_SYSUPGRADE,entry,details
    if keep:details=dict(details,raw=raw)
    return None,entry,details


PREVIOUS_KEYS=('schema','op','file','sha256','stage_sha256','phase','time','updated','boot','reason','sync','excluded')


def _previous_of(state):
    """The unresolved record a new restore replaces (kept so that a failure before APPLYING puts it back)."""
    return {key:state[key] for key in PREVIOUS_KEYS if key in state} if isinstance(state,dict) else None


def no_apply_row(row,reason,now):
    """G12 P2-1: a restore that ends before APPLYING replaced nothing: an unresolved earlier record (fence, restored
    settings waiting for the reboot) comes back unchanged instead of being hidden by FAILED_NO_APPLY."""
    previous=row.get('previous')
    if isinstance(previous,dict) and (previous.get('phase') in PHASES or previous.get('phase')=='UNREADABLE'):return previous
    return dict({key:value for key,value in row.items() if key!='previous'},phase='FAILED_NO_APPLY',reason=reason,updated=now)


def _writer_recorded(persist,runtime):
    try:
        from writer_alarm import inspect as writer_inspect
        return writer_inspect(persist,runtime) is not None
    except Exception:return True  # cannot tell: do not replace the settings under a possible writer


def _spawn(name,op,fd):
    import subprocess,sys
    subprocess.Popen([sys.executable or '/usr/bin/python3',os.path.abspath(__file__),'run',name,op,str(fd)],
                     stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True,
                     close_fds=True,pass_fds=(fd,))


def _take_owner(runtime,tries=20):
    """The exclusive owner lock (non-blocking, a short retry against a concurrent liveness probe) -> fd or None (held)."""
    runtime.mkdir(mode=0o700,parents=True,exist_ok=True)
    if runtime.is_symlink():raise OSError('symlinked runtime')
    fd=os.open(str(runtime/OWNER_LOCK),os.O_RDWR|os.O_CREAT|getattr(os,'O_NOFOLLOW',0),0o600)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):raise OSError('owner lock is not a regular file')
        for attempt in range(tries):
            try:
                fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
                return fd
            except BlockingIOError:
                if attempt+1<tries:time.sleep(0.05)
    except BaseException:
        os.close(fd);raise
    os.close(fd)
    return None


def filtered_archive(raw):
    """The verified archive rewritten for sysupgrade -r -> (bytes, excluded count): every member exactly as Python read and
    checked it (GNU format, no pax headers, so busybox tar never sees a name the check did not see), without the EXCLUDED
    members. Called only after check_bytes accepted the same bytes."""
    import gzip,tarfile
    unpacked=gzip.decompress(raw)
    with tarfile.open(fileobj=io.BytesIO(unpacked),mode='r:') as archive:
        members=archive.getmembers()
        out=io.BytesIO();left=0
        with tarfile.open(fileobj=out,mode='w',format=tarfile.GNU_FORMAT) as target:
            for m in members:
                n=member_path(m.name,m.isdir())[0] or ''
                if excluded(n):left+=1;continue
                m.pax_headers={}
                target.addfile(m,archive.extractfile(m) if m.isreg() else None)
    return gzip.compress(out.getvalue(),mtime=0),left


def stage_path(runtime,op):
    return Path(runtime)/('restore-%s.tar.gz'%op)


def _stage(runtime,op,raw):
    path=stage_path(runtime,op)
    fd=os.open(str(path),os.O_WRONLY|os.O_CREAT|os.O_EXCL|getattr(os,'O_NOFOLLOW',0),0o600)
    try:
        with os.fdopen(fd,'wb') as stream:
            stream.write(raw);stream.flush();os.fsync(stream.fileno())
    except BaseException:
        _unlink(path);raise
    return path


def _unlink(path):
    try:os.unlink(str(path))
    except OSError:pass


def _sweep_stages(runtime):
    """Staging files of operations that no longer live (called with the owner lock held, so none of them is in use)."""
    try:names=os.listdir(str(runtime))
    except OSError:return
    for name in names:
        if re.fullmatch(r'restore-[0-9a-f]{32}\.tar\.gz',name):_unlink(Path(runtime)/name)


def _marker_row(runtime):
    try:
        with open(str(Path(runtime)/RUNNING),'rb') as handle:row=json.loads(handle.read(4096).decode('utf-8'))
        return row if isinstance(row,dict) else {}
    except (OSError,ValueError,UnicodeDecodeError):return {}


def apply(arguments,directory=None,runtime=None,persist=None,lock=None,stop=None,spawn=None,maintenance=None,
          sysupgrade=SYSUPGRADE,now=None,proc=None,own=None):
    """RPC restore_apply {confirm:true, file[, sha256][, reconcile]} -> {started, code[, file, reboot_after]}."""
    directory=DIRECTORY if directory is None else Path(directory)
    runtime=RUNTIME if runtime is None else Path(runtime);persist=PERSIST if persist is None else Path(persist)
    if lock is None:
        from auto_control import control_lock
        lock=control_lock(runtime)
    if maintenance is None:
        def maintenance():
            from maintenance import blocker
            return blocker(persist)
    marker=runtime/RUNNING
    stamp=time.time() if now is None else now
    fd=None
    with lock:
        owner=owner_state(runtime,proc)
        state=read_state(directory)
        boot=boot_identity(proc)
        kind=classify(state,boot,owner)
        try:
            code,entry,details=refusal(arguments,directory,sysupgrade,owner in ('live','unknown') or kind=='running',maintenance(),
                                       _writer_recorded(persist,runtime),kind=='fence',keep=True,
                                       own=own_mode_on() if own is None else bool(own))
        except Exception:return {'started':False,'code':FAILED}   # G12 P3-8: never a traceback, nothing written yet
        if code:return {'started':False,'code':code}
        try:
            fd=_take_owner(runtime)
            if fd is None:return {'started':False,'code':ALREADY}
            if owner=='orphan':
                # F03: a marker whose owner died. Before APPLYING nothing was replaced (FAILED_NO_APPLY); from APPLYING on
                # the record is a fence and this request carries the owner's reconcile:true (checked by refusal).
                old=_marker_row(runtime)
                _unlink(marker)   # NanoGPT DS review: never left behind when the record write below fails
                if isinstance(state,dict) and state['phase'] in PRE_APPLY:
                    # G12 P2-2: only a run that died before APPLYING is "nothing was replaced"
                    write_state(no_apply_row(state,'orphan',stamp),directory)
                    journal({'time':stamp,'code':FAILED,'file':old.get('file') if isinstance(old.get('file'),str) else None,
                             'reason':'orphan'},directory)
                    state=read_state(directory);kind=classify(state,boot,'none')
            _sweep_stages(runtime)
            op=os.urandom(16).hex()
            payload,left=filtered_archive(details['raw'])
            staged=_stage(runtime,op,payload)
            row={'schema':1,'op':op,'file':entry['file'],'sha256':details['sha256'],'stage_sha256':hashlib.sha256(payload).hexdigest(),
                 'excluded':left,'phase':'PREPARING','time':stamp,'updated':stamp}
            if boot:row['boot']=boot
            if kind=='fence' or reboot_required(state,boot):row['previous']=_previous_of(state) or {'phase':'UNREADABLE'}
            try:write_state(row,directory)
            except OSError:
                _unlink(staged);raise
            if kind=='fence':   # G12 P2-2: journaled only once the new record is durable
                journal({'time':stamp,'code':'PREINSTALL-RESTORE-RECONCILED','file':entry['file'],
                         'previous':_public_previous(state).get('phase')},directory)
            try:
                mfd=os.open(str(marker),os.O_WRONLY|os.O_CREAT|os.O_EXCL|getattr(os,'O_NOFOLLOW',0),0o600)
                with os.fdopen(mfd,'w') as stream:
                    json.dump({'schema':2,'op':op,'file':entry['file'],'sha256':details['sha256'],'boot':boot,'pid':os.getpid(),
                               'time':stamp},stream)
            except OSError as error:
                _unlink(staged)
                try:write_state(no_apply_row(row,'marker',time.time()),directory)
                except OSError:pass
                journal({'time':time.time(),'code':FAILED,'file':entry['file'],'reason':'marker'},directory)
                os.close(fd);fd=None
                return {'started':False,'code':ALREADY if isinstance(error,FileExistsError) else FAILED}
        except Exception:
            if fd is not None:os.close(fd)
            journal({'time':time.time(),'code':FAILED,'file':entry['file'] if entry else None,'reason':'prepare'},directory)
            return {'started':False,'code':FAILED}
    try:
        def abort(reason,code):
            try:write_state(no_apply_row(row,reason,time.time()),directory)
            except OSError:pass
            journal({'time':time.time(),'code':FAILED,'file':entry['file'],'reason':reason},directory)
            log('PREINSTALL-RESTORE-FAILED: %s: nothing was replaced; Auto stays stopped (%s)'%(entry['file'],reason))
            _unlink(marker);_unlink(staged)
            return {'started':False,'code':code}
        # the owner's Stop (same serialized path as the page's Stop; it takes the control lock itself)
        try:
            if stop is None:
                from auto_control import stop
            stop(request_source='manual')
        except Exception:
            return abort('stop','PREINSTALL-RESTORE-STOP-FAILED')
        journal({'time':stamp,'code':'PREINSTALL-RESTORE-STARTED','file':entry['file'],'sha256':details.get('sha256'),
                 'checksum':details.get('checksum')},directory)
        log('PREINSTALL-RESTORE-STARTED: Auto stopped; the router settings return to the copy %s (%s); the router reboots in about %d s'
            %(entry['file'],details.get('checksum'),DELAY+20))
        try:(spawn or _spawn)(entry['file'],op,fd)
        except Exception:
            return abort('spawn',FAILED)
        return {'started':True,'code':'PREINSTALL-RESTORE-STARTED','file':entry['file'],'reboot_after':DELAY}
    finally:
        if fd is not None:os.close(fd)   # the run holds its inherited copy of the lock


def _code_line(code,lang):
    """a12-54: the code as the database line (errdb.code_line); the bare code when the table is not on this machine."""
    try:
        import errdb
        return errdb.code_line(code,lang)
    except Exception:
        return code


def notice_text(name,saved):
    # a12-54 (Nano D2): the database lines are inserted AFTER the substitution, so a '%' in a title cannot break the notice
    both=name+', '+saved
    return ('HomenSAI Auto VPN notice: '+_code_line('PREINSTALL-RESTORE-STARTED','en')+'\n'
            'The owner pressed "Restore as it was" on the page. Auto is stopped; the router settings return to the copy saved before '
            'the installation ('+both+') and the router reboots in about a minute. Auto does not start by itself afterwards.'+'\n'
            +_code_line('PREINSTALL-RESTORE-STARTED','ru')+'\n'
            'Владелец нажал «Вернуть как было» на странице. Auto остановлен; настройки роутера возвращаются к копии, сохранённой '
            'перед установкой ('+both+'), роутер перезагрузится примерно через минуту. Сам Auto после этого не запустится.')


def notify(name,saved):
    """One Telegram message when Telegram is on with a valid chat and token; never blocks the restore."""
    try:
        from telegram_report import config_snapshot,send_message
        config=config_snapshot()
        if config.get('telegram_enabled')!='1':return 'TELEGRAM-OFF'
        send_message(config,notice_text(name,saved))
        return 'TELEGRAM-DELIVERED'
    except Exception as error:
        return getattr(error,'code','TELEGRAM-DELIVERY-UNKNOWN') if isinstance(getattr(error,'code',None),str) else 'TELEGRAM-DELIVERY-UNKNOWN'


def _default_execute(argv,timeout,keep_fd=None):
    """rc of argv. On a timeout its WHOLE process group is killed and reaped (sysupgrade -r runs tar as a child: a timeout
    must never leave an extraction running behind a FAILED record) and TimeoutExpired is raised."""
    import signal,subprocess
    process=subprocess.Popen(argv,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,close_fds=True,
                             pass_fds=(keep_fd,) if keep_fd is not None else (),start_new_session=True)
    try:return process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        try:os.killpg(process.pid,signal.SIGKILL)
        except OSError:pass
        process.wait()
        raise


def _forget_resume(persist):
    # an older copy may bring back an owner-start marker of its time: Auto never starts by itself after this restore
    try:(Path(persist)/'auto-resume.json').unlink()
    except OSError:pass


def run(name,directory=None,runtime=None,persist=None,sysupgrade=SYSUPGRADE,sleep=time.sleep,execute=None,notify_fn=None,
        prune=None,op=None,lock_fd=None):
    """The detached restore (python3 restore_point.py run NAME OP FD). -> the outcome code."""
    directory=DIRECTORY if directory is None else Path(directory)
    runtime=RUNTIME if runtime is None else Path(runtime)
    persist=PERSIST if persist is None else Path(persist)
    execute=execute or _default_execute
    state=read_state(directory)
    staged=stage_path(runtime,op) if op else None

    def end(row,code,reason,line,keep_marker=False):
        try:
            if row is not None:write_state(row,directory)
        except OSError:pass
        journal(dict({'time':time.time(),'code':code,'file':name},**({'reason':reason} if reason else {})),directory)
        log(line)
        if not keep_marker:
            _unlink(runtime/RUNNING)
            if staged is not None:_unlink(staged)
        return code

    def phase(value,**extra):
        row=dict(state,phase=value,updated=time.time(),**extra)
        write_state(row,directory)
        return row

    if lock_fd is not None:
        try:fcntl.flock(lock_fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError:
            return end(None,FAILED,'owner','PREINSTALL-RESTORE-FAILED: %s: the run does not hold the restore owner lock; nothing was replaced'%name,
                       keep_marker=True)
    if (not isinstance(state,dict) or state['file']!=name or op is None or state['op']!=op or state['phase']!='PREPARING'):
        row=no_apply_row(state,'state',time.time()) if isinstance(state,dict) and state.get('op')==op else None
        return end(row,FAILED,'state','PREINSTALL-RESTORE-FAILED: %s: no prepared restore of this operation; nothing was replaced'%name)
    no_apply=lambda reason:end(no_apply_row(state,reason,time.time()),FAILED,reason,
                               'PREINSTALL-RESTORE-FAILED: %s: nothing was replaced; Auto stays stopped (%s)'%(name,reason))
    try:state=phase('WAITING')
    except OSError:return no_apply('state')
    told=(notify_fn or notify)(name,'%s-%s-%s %s:%s:%s'%NAME.fullmatch(name).groups())
    sleep(DELAY)  # the supervisor finishes the owner's Stop
    try:state=phase('VERIFYING')
    except OSError:return no_apply('state')
    # F02: exactly the confirmed bytes: the private staged copy against the digest the owner's request verified
    try:
        if _regular(staged) is None:raise OSError('staged copy missing')
        fd=os.open(str(staged),os.O_RDONLY|getattr(os,'O_NOFOLLOW',0))
        with os.fdopen(fd,'rb') as handle:raw=handle.read(MAX_SIZE+1)
    except OSError:return no_apply('copy-damaged')
    code,details=check_bytes(raw,None,name)
    if code or details.get('sha256')!=state.get('stage_sha256',state['sha256']):return no_apply('copy-damaged')
    earlier=state
    state={key:value for key,value in state.items() if key!='previous'}   # APPLYING consumes the earlier unresolved record
    try:state=phase('APPLYING')
    except OSError:
        state=earlier   # a12-27: the record is consumed only once APPLYING is durable; otherwise it comes back (no_apply_row)
        return no_apply('state')   # never apply without a durable APPLYING record
    import subprocess
    _forget_resume(persist)   # a12-40: BEFORE the extraction (APPLYING is durable): a power cut during sysupgrade -r leaves no marker
    try:rc=execute([sysupgrade,'-r',str(staged)],120,keep_fd=lock_fd)
    except subprocess.TimeoutExpired:rc='timeout'
    except Exception:rc='error'
    _forget_resume(persist)
    if rc!=0:
        reason='sysupgrade-r rc=%s'%rc
        return end(dict(state,phase='FAILED_POSSIBLY_PARTIAL',reason=reason,updated=time.time()),PARTIAL,reason,
                   'PREINSTALL-RESTORE-POSSIBLY-PARTIAL: %s: sysupgrade -r began and failed (%s); the settings may be partly '
                   'replaced; Auto stays stopped; check the settings or restore again (reconcile)'%(name,reason))
    # F-16: the restored settings no longer name the provider files written after the copy: delete them (VPN keys)
    try:removed,_kept=(prune or prune_import_files)()
    except Exception:removed=[]
    if removed:log('PREINSTALL-RESTORE-REBOOTING: removed provider files no restored channel uses: %s'%' '.join(removed))
    try:state=phase('APPLIED')
    except OSError:pass
    try:sync_rc=execute(['sync'],30)
    except Exception:sync_rc='error'
    # written BEFORE the reboot command: a successful reboot ends this process
    try:state=phase('REBOOT_REQUESTED',sync=sync_rc if isinstance(sync_rc,int) else str(sync_rc))
    except OSError:pass
    journal({'time':time.time(),'code':REBOOTING,'file':name,'telegram':told,'sync':sync_rc},directory)
    log('PREINSTALL-RESTORE-REBOOTING: settings restored from %s; rebooting now (Telegram: %s, sync: %s)'%(name,told,sync_rc))
    try:reboot_rc=execute(['reboot'],30)
    except Exception:reboot_rc='error'
    if reboot_rc!=0:
        reason='reboot rc=%s'%reboot_rc
        return end(dict(state,phase='APPLIED_REBOOT_FAILED',reason=reason,updated=time.time()),REBOOT_FAILED,reason,
                   'PREINSTALL-RESTORE-REBOOT-FAILED: %s: the settings were restored but the reboot failed (%s); reboot the '
                   'router by hand; Auto stays stopped'%(name,reason))
    return REBOOTING


if __name__=='__main__':
    import sys
    if (len(sys.argv)==5 and sys.argv[1]=='run' and NAME.fullmatch(sys.argv[2]) and OP_RX.fullmatch(sys.argv[3])
            and sys.argv[4].isdigit()):
        sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
        run(sys.argv[2],op=sys.argv[3],lock_fd=int(sys.argv[4]))
    else:
        sys.exit(2)
