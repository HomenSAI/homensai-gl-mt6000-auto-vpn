"""Reviewed, narrowly scoped preparation changes on the local router.

No remote address, command, path or UCI key is accepted from an RPC caller.
Startup edits do not stop services, reload networking, reconnect VPNs or start
Auto. Each change has a durable private before-record and independent readback.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import tempfile
import time
import uuid

from agent import RUNTIME, PERSIST, atomic_json, read_json, checksum, inventory
from auto_control import control_lock, revision_locked

ROOT = Path('/')
ACTIONS = {
    'wg-autostart': {'kind':'uci', 'package':'network', 'interface':'wgclient1', 'proto':'wgclient'},
    'ovpn-autostart': {'kind':'uci', 'package':'network', 'interface':'ovpnclient1', 'proto':'ovpnclient'},
    'source-autostart': {'kind':'uci','package':'network','role':'source'},
    'target-autostart': {'kind':'uci','package':'network','role':'target'},
    'vpn-boot': {'kind':'boot', 'service':'vpn-client'},
    'sfe-boot': {'kind':'boot', 'service':'shortcut-fe'},
    'hnat': {'kind':'uci', 'package':'mtkhnat'},
    'flow-offload': {'kind':'uci', 'package':'firewall'},
    'sfe-autoload': {'kind':'autoload'},
}
PACKAGES = ('network','firewall','mtkhnat','homensai_vpn','route_policy','wireguard','ovpnclient')
TERMINAL_MANUAL = {'COMPLETED','REFUSED','CANCELLED','UNCONFIRMED'}


class Refused(ValueError):
    pass


def safe_code(error):
    value = str(error)
    return value if isinstance(error, Refused) and re.fullmatch('[A-Z][A-Z0-9-]{0,95}', value) else 'PREPARATION-UNVERIFIED'


def regular(path, limit=1048576):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > limit:
        raise Refused('PREPARATION-FILE-UNVERIFIED')
    return path.read_bytes()


def sync_directory(path):
    fd=os.open(str(path),os.O_RDONLY|os.O_DIRECTORY)
    try:os.fsync(fd)
    finally:os.close(fd)


def file_hashes():
    result={}
    for name in PACKAGES:
        path=ROOT/'etc/config'/name
        result[name]=None if not path.exists() and not path.is_symlink() else hashlib.sha256(regular(path)).hexdigest()
    return result


def boot_id():
    value=regular(ROOT/'proc/sys/kernel/random/boot_id',128).decode('ascii').strip()
    if not re.fullmatch('[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}',value):raise Refused('PREPARATION-PLATFORM-UNVERIFIED')
    return value


def records():
    directory = PERSIST/'preparation-changes'
    if directory.is_symlink():raise Refused('PREPARATION-BACKUP-UNVERIFIED')
    if not directory.exists():return []
    if not directory.is_dir():raise Refused('PREPARATION-BACKUP-UNVERIFIED')
    paths = list(directory.iterdir())
    if len(paths) > 64:raise Refused('PREPARATION-HISTORY-LIMIT')
    rows = []
    for path in paths:
        if not re.fullmatch(r'[a-f0-9]{32}\.json',path.name) or path.is_symlink() or not path.is_file() or path.stat().st_size>65536:
            raise Refused('PREPARATION-BACKUP-UNVERIFIED')
        envelope = read_json(path,{})
        data = envelope.get('data') if isinstance(envelope,dict) else None
        if (not isinstance(data,dict) or envelope.get('sha256') != checksum(data)
                or type(data.get('action')) is not str or data['action'] not in ACTIONS or data.get('state') != 'VERIFIED'
                or type(data.get('restart_required')) is not bool or not isinstance(data.get('boot_id'),str)
                or not re.fullmatch('[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}',data['boot_id'])
                or type(data.get('time')) not in (int,float) or not 0<data['time']<1e12
                or type(data.get('verified_at')) not in (int,float) or not 0<data['verified_at']<1e12
                or not isinstance(data.get('before'),dict) or data.get('board') not in ('mt3000','mt6000')
                or not isinstance(data.get('revision'),str) or not re.fullmatch('[a-f0-9]{64}',data['revision'])):
            raise Refused('PREPARATION-RECOVERY-REQUIRED')
        rows.append(data)
    return rows


def auto_blocker():
    """Saving firewall/SFE boot settings is not proof of changed live flows."""
    try:
        rows=records()
        if rows and any(row.get('restart_required') and row.get('boot_id')==boot_id() for row in rows):
            return 'PREPARATION-RESTART-REQUIRED'
    except (OSError,ValueError,TypeError,KeyError):return 'PREPARATION-RECOVERY-REQUIRED'
    return None


def guard(settings):
    from configuration_guard import blocked
    from pair_auto import read_state, intent
    from native_switch import Refused as NativeRefused
    try:
        reason = blocked(settings)
        state, request = read_state(), intent()
        if reason or request.get('mode') == 'on':raise Refused('PREPARATION-STOP-AUTO-FIRST')
        if state and (state.get('phase') != 'STOPPED' and not (state.get('phase') == 'FAILED' and not state.get('owned'))):
            raise Refused('PREPARATION-RECOVERY-REQUIRED')
        for name in ('manual-control.json','pair-manual-control.json'):
            pending = read_json(RUNTIME/name,{})
            if pending and (not isinstance(pending,dict) or pending.get('state') not in TERMINAL_MANUAL):
                raise Refused('PREPARATION-STOP-AUTO-FIRST')
    except Refused:raise
    except (OSError,ValueError,TypeError,KeyError,NativeRefused):
        raise Refused('PREPARATION-RECOVERY-REQUIRED') from None


READ_OPTIONS = r"""
local c=require('uci').cursor();local j=require('cjson');local result={}
for _,p in ipairs({'network','firewall','mtkhnat','homensai_vpn','route_policy','wireguard','ovpnclient'}) do
 local changed=c:changes(p);assert(not changed or next(changed)==nil,'pending')
end
c:foreach('network','interface',function(s)
 local name=s['.name']or''
 if name:match('^wgclient[1-9]%d*$')or name:match('^ovpnclient[1-9]%d*$')then
  result[name]={proto=s.proto or j.null,auto=s.auto or j.null}
 end
end)
result.hnat=c:get('mtkhnat','global','enable')or j.null
result.hnat_type=c:get('mtkhnat','global')or j.null
result.defaults={}
c:foreach('firewall','defaults',function(s)
 result.defaults[#result.defaults+1]={section=s['.name'],flow_offloading=s.flow_offloading or j.null,flow_offloading_hw=s.flow_offloading_hw or j.null}
end)
print(j.encode(result))
"""


def options():
    reply = subprocess.run(['/usr/bin/lua','-e',READ_OPTIONS],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=8)
    if reply.returncode or len(reply.stdout)>32768:raise Refused('PREPARATION-PENDING-OR-UNREADABLE')
    value = json.loads(reply.stdout)
    if not isinstance(value,dict):raise Refused('PREPARATION-PENDING-OR-UNREADABLE')
    return value


def boot_links(service):
    parent = ROOT/'etc/rc.d'
    if parent.is_symlink() or not parent.is_dir():raise Refused('PREPARATION-BOOT-UNVERIFIED')
    rows=[]
    for path in parent.iterdir():
        if not re.fullmatch('[SK][0-9]{2}'+re.escape(service),path.name):continue
        if not path.is_symlink() or path.resolve() != (ROOT/'etc/init.d'/service).resolve():
            raise Refused('PREPARATION-BOOT-UNVERIFIED')
        metadata=path.lstat()
        rows.append({'name':path.name,'target':os.readlink(str(path)), 'inode':metadata.st_ino,'device':metadata.st_dev})
    if len(rows)>16:raise Refused('PREPARATION-BOOT-UNVERIFIED')
    return sorted(rows,key=lambda row:row['name'])


def hook_available():
    debug = ROOT/'sys/kernel/debug';hook = debug/'hnat/hook_toggle'
    return (not debug.is_symlink() and debug.is_mount() and not (debug/'hnat').is_symlink()
            and not hook.is_symlink() and hook.is_file())


def context(action):
    from device_profile import BOARDS, validate
    from native_switch import Linux
    board = regular(ROOT/'tmp/sysinfo/board_name',128).decode('ascii').strip()
    if board not in BOARDS or regular(ROOT/'etc/glversion',128).decode('ascii').strip()!='4.11.0':
        raise Refused('PREPARATION-PLATFORM-UNVERIFIED')
    data = inventory();settings=data.get('settings',{})
    validate(settings.get('router_model','auto'),BOARDS[board]);guard(settings);history=records()
    before_hashes = file_hashes();boot=boot_id()
    values = options()
    definition=ACTIONS[action];changes=[];before={};done=False;restart=False
    acceleration = Linux().acceleration() if action in ('hnat','sfe-boot','sfe-autoload') else {}
    if definition['kind']=='uci':
        package=definition['package']
        if action in ('wg-autostart','ovpn-autostart','source-autostart','target-autostart'):
            from pair_interfaces import roles,protocol
            name=roles(settings)[definition['role']] if 'role' in definition else definition['interface']
            proto=protocol(name);row=values.get(name,{})
            if not isinstance(row,dict) or row.get('proto')!=proto:raise Refused('PREPARATION-BINDING-UNVERIFIED')
            changes=[{'section':name,'type':'interface','option':'auto','before':row.get('auto'),'after':'0'}]
            before['interface']=name
        elif action=='hnat':
            section_type=values.get('hnat_type')
            if not isinstance(section_type,str) or not re.fullmatch('[A-Za-z0-9_]{1,64}',section_type):raise Refused('PREPARATION-HNAT-UNVERIFIED')
            changes=[{'section':'global','type':section_type,'option':'enable','before':values.get('hnat'),'after':'0'}]
            runtime=acceleration.get('hnat_runtime')
            loaded=acceleration.get('loaded',[])
            if runtime not in ('enabled','disabled') and any(name in loaded for name in ('mtkhnat','mtk_hnat')):
                raise Refused('PREPARATION-HNAT-UNVERIFIED')
            if runtime=='enabled' and not hook_available():raise Refused('PREPARATION-HNAT-UNVERIFIED')
            before['runtime']=runtime
        else:
            restart=True
            defaults=values.get('defaults',[])
            if not isinstance(defaults,list) or not 1<=len(defaults)<=16:raise Refused('PREPARATION-FIREWALL-UNVERIFIED')
            for row in defaults:
                if not isinstance(row,dict) or not isinstance(row.get('section'),str) or not re.fullmatch('[A-Za-z0-9_]{1,64}',row['section']):raise Refused('PREPARATION-FIREWALL-UNVERIFIED')
                for name in ('flow_offloading','flow_offloading_hw'):
                    changes.append({'section':row['section'],'type':'defaults','option':name,'before':row.get(name),'after':'0'})
        if any(row['before'] not in (None,'0','1') for row in changes):raise Refused('PREPARATION-VALUE-UNVERIFIED')
        before.update(package=package,options=changes)
        done=all(row['before']=='0' or action=='flow-offload' and row['before'] is None for row in changes)
        if action=='hnat':done=done and acceleration.get('hnat_runtime')!='enabled'
    elif definition['kind']=='boot':
        before['links']=boot_links(definition['service'])
        done=not any(row['name'].startswith('S') for row in before['links'])
        restart=any(name in acceleration.get('loaded',[]) for name in ('shortcut_fe','shortcut_fe_ipv6','fast_classifier'))
    else:
        from preparation_status import AUTOLOAD_SHA
        source=ROOT/'etc/modules.d/09-shortcut-fe';saved=ROOT/'etc/homensai-vpn/disabled-module-autoload/09-shortcut-fe'
        saved_parent=saved.parent
        if saved_parent.is_symlink():raise Refused('PREPARATION-AUTOLOAD-UNVERIFIED')
        if source.exists() or source.is_symlink():
            content=regular(source,4096)
            if hashlib.sha256(content).hexdigest()!=AUTOLOAD_SHA or saved.exists() or saved.is_symlink():raise Refused('PREPARATION-AUTOLOAD-UNVERIFIED')
            before={'sha256':AUTOLOAD_SHA,'mode':stat.S_IMODE(source.stat().st_mode)}
        else:
            if hashlib.sha256(regular(saved,4096)).hexdigest()!=AUTOLOAD_SHA:raise Refused('PREPARATION-AUTOLOAD-UNVERIFIED')
            before={'sha256':AUTOLOAD_SHA};done=True
        restart=any(name in acceleration.get('loaded',[]) for name in ('shortcut_fe','shortcut_fe_ipv6','fast_classifier'))
    if file_hashes()!=before_hashes:raise Refused('PREPARATION-STALE-REVIEW')
    if not done and len(history)>=64:raise Refused('PREPARATION-HISTORY-LIMIT')
    return {'action':action,'board':BOARDS[board],'boot_id':boot,'firmware':'4.11.0','before':before,'hashes':before_hashes,
            'already_done':done,'restart_required':restart,'runtime':acceleration.get('hnat_runtime')}


def preview(arguments):
    if set(arguments)!={'action'} or type(arguments.get('action')) is not str or arguments['action'] not in ACTIONS:
        return {'accepted':False,'code':'PREPARATION-FIELDS'}
    try:
        with control_lock():
            plan=context(arguments['action']);revision=revision_locked(RUNTIME)
            plan['control_revision']=revision
        return {'accepted':True,'action':plan['action'],'revision':checksum(plan),'control_revision':revision,
                'board':plan['board'],'interface':plan['before'].get('interface'),'already_done':plan['already_done'],'restart_required':plan['restart_required'],
                'auto_started':False}
    except (OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError) as error:
        return {'accepted':False,'code':safe_code(error)}


def write_uci(action,plan):
    package=plan['before']['package']
    original=regular(ROOT/'etc/config'/package).decode('utf-8')
    if hashlib.sha256(original.encode()).hexdigest()!=plan['hashes'][package]:raise Refused('PREPARATION-STALE-REVIEW')
    with tempfile.TemporaryDirectory(prefix='preparation-stage-',dir=str(RUNTIME)) as stage:
        request={'action':action,'expected':original,'changes':plan['before']['options'],'stage':stage}
        reply=subprocess.run(['/usr/bin/lua','/usr/lib/homensai-vpn/preparation_write.lua'],input=json.dumps(request).encode(),stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=10)
    if reply.returncode or reply.stdout.strip()!=b'OK':raise Refused('PREPARATION-WRITE-UNCONFIRMED')
    if action=='hnat' and plan['runtime']=='enabled':
        if not hook_available():raise Refused('PREPARATION-HNAT-UNVERIFIED')
        (ROOT/'sys/kernel/debug/hnat/hook_toggle').write_text('0\n',encoding='ascii')


def mutate(action,plan):
    kind=ACTIONS[action]['kind']
    if kind=='uci':write_uci(action,plan)
    elif kind=='boot':
        service=ACTIONS[action]['service']
        if boot_links(service)!=plan['before']['links']:raise Refused('PREPARATION-STALE-REVIEW')
        # Remove only reviewed startup symlinks. No init-script execution or
        # running-service Stop; even an unusual kill-link is preserved.
        for row in plan['before']['links']:
            if not row['name'].startswith('S'):continue
            path=ROOT/'etc/rc.d'/row['name']
            if not path.is_symlink() or path.lstat().st_ino!=row['inode'] or os.readlink(str(path))!=row['target']:
                raise Refused('PREPARATION-STALE-REVIEW')
            path.unlink()
    else:
        source=ROOT/'etc/modules.d/09-shortcut-fe';saved=ROOT/'etc/homensai-vpn/disabled-module-autoload/09-shortcut-fe'
        content=regular(source,4096);metadata=source.stat()
        if source.is_symlink() or hashlib.sha256(content).hexdigest()!=plan['before']['sha256']:
            raise Refused('PREPARATION-STALE-REVIEW')
        if saved.parent.is_symlink():raise Refused('PREPARATION-AUTOLOAD-UNVERIFIED')
        saved.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
        # Exclusive, fsynced copy also works across overlay filesystems. A
        # crash can leave both copies; an existing backup is never overwritten.
        fd=os.open(str(saved),os.O_WRONLY|os.O_CREAT|os.O_EXCL|getattr(os,'O_NOFOLLOW',0),0o600)
        with os.fdopen(fd,'wb') as stream:
            stream.write(content);stream.flush();os.fsync(stream.fileno())
        sync_directory(saved.parent.parent)
        sync_directory(saved.parent)
        if (source.is_symlink() or source.stat().st_ino!=metadata.st_ino
                or source.stat().st_dev!=metadata.st_dev or regular(source,4096)!=content):
            raise Refused('PREPARATION-STALE-REVIEW')
        source.unlink()
    for directory in ({'uci':ROOT/'etc/config','boot':ROOT/'etc/rc.d','autoload':ROOT/'etc/modules.d'}[kind],):
        sync_directory(directory)


def apply(arguments,automatic=False):
    if (set(arguments)!={'action','revision','control_revision'} or type(arguments.get('action')) is not str
            or arguments['action'] not in ACTIONS or not isinstance(arguments['revision'],str)
            or not re.fullmatch('[a-f0-9]{64}',arguments['revision']) or not isinstance(arguments['control_revision'],str)
            or not re.fullmatch('[a-f0-9]{32}',arguments['control_revision'])):
        return {'applied':False,'code':'PREPARATION-FIELDS'}
    record=None;path=None;attempted=False
    try:
        with control_lock():
            if revision_locked(RUNTIME)!=arguments['control_revision']:raise Refused('PREPARATION-STALE-REVIEW')
            action=arguments['action'];plan=context(action);plan['control_revision']=arguments['control_revision']
            if checksum(plan)!=arguments['revision']:raise Refused('PREPARATION-STALE-REVIEW')
            if plan['already_done']:
                return {'applied':True,'verified':True,'already_done':True,'action':action,'code':'PREPARATION-VERIFIED','restart_required':plan['restart_required'],'auto_started':False}
            from rpc_throttle import allow
            if not automatic and not allow('preparation_apply',2):raise Refused('RPC-RATE-LIMIT')
            record={'action':action,'state':'PREPARED','time':time.time(),'board':plan['board'],'boot_id':plan['boot_id'],
                    'before':plan['before'],'revision':arguments['revision']}
            path=PERSIST/'preparation-changes'/(uuid.uuid4().hex+'.json')
            if PERSIST.is_symlink() or path.parent.is_symlink():raise Refused('PREPARATION-BACKUP-UNVERIFIED')
            path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
            sync_directory(PERSIST)
            atomic_json(path,{'data':record,'sha256':checksum(record)})
            attempted=True
            mutate(action,plan)
            # Ignore only our own PREPARED record during readback; every other
            # guard and a fresh UCI/file observation remains mandatory.
            after=verify(action,plan)
            record.update(state='VERIFIED',verified_at=time.time(),restart_required=after['restart_required'])
            atomic_json(path,{'data':record,'sha256':checksum(record)})
        return {'applied':True,'verified':True,'action':action,'code':'PREPARATION-VERIFIED',
                'restart_required':after['restart_required'],'auto_started':False}
    except (OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError) as error:
        # A durable PREPARED record deliberately survives an unconfirmed write.
        # Do not undo over a possible newer router edit or report a false PASS.
        return {'applied':False,'verified':False,'code':safe_code(error),'change_may_have_applied':attempted,'auto_started':False}


# Pressing Auto is the owner's consent to the preparation it needs. Each failed check that can be
# repaired without a router restart is fixed with the same reviewed writer as its button: the original
# value is preserved first and the result is read back. A restart-only fix still ends in a named refusal.
AUTO_ACTIONS={'PREP-STOCK-VPN-BOOT':'vpn-boot','PREP-SOURCE-AUTOSTART':'source-autostart','PREP-TARGET-AUTOSTART':'target-autostart',
              'PREP-WGCLIENT1-AUTOSTART':'wg-autostart','PREP-OVPNCLIENT1-AUTOSTART':'ovpn-autostart','PREP-HNAT-CONFIG':'hnat','PREP-SFE-BOOT':'sfe-boot'}


def auto_prepare(settings,control_revision):
    from preparation_status import snapshot
    repaired=[]
    for _ in range(len(AUTO_ACTIONS)):
        failed=[row.get('code') for row in snapshot(settings=settings).get('checks',[]) if row.get('state')!='pass']
        todo=[code for code in failed if code in AUTO_ACTIONS and code not in repaired]
        if not todo:return {'repaired':repaired,'code':None}
        code=todo[0];action=AUTO_ACTIONS[code]
        try:
            with control_lock():
                plan=context(action);plan['control_revision']=control_revision
                revision=checksum(plan)
        except (OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError) as error:
            return {'repaired':repaired,'code':safe_code(error)}
        result=apply({'action':action,'revision':revision,'control_revision':control_revision},automatic=True)
        if not result.get('applied'):return {'repaired':repaired,'code':result.get('code') or 'PREPARATION-WRITE-UNCONFIRMED'}
        if result.get('restart_required'):return {'repaired':repaired+[code],'code':'PREPARATION-RESTART-REQUIRED'}
        repaired.append(code)
    return {'repaired':repaired,'code':None}


def verify(action,plan):
    from native_switch import Linux
    guard(inventory().get('settings',{}))
    values=options();kind=ACTIONS[action]['kind'];restart=action=='flow-offload'
    if kind=='uci':
        for row in plan['before']['options']:
            if action in ('wg-autostart','ovpn-autostart','source-autostart','target-autostart'):value=values.get(row['section'],{}).get('auto')
            elif action=='hnat':value=values.get('hnat')
            else:
                matches=[item for item in values.get('defaults',[]) if item.get('section')==row['section']]
                if len(matches)!=1:raise Refused('PREPARATION-WRITE-UNCONFIRMED')
                value=matches[0].get(row['option'])
            if value!='0':raise Refused('PREPARATION-WRITE-UNCONFIRMED')
        if action=='hnat':
            acceleration=Linux().acceleration()
            if any(name in acceleration.get('loaded',[]) for name in ('mtkhnat','mtk_hnat')) and acceleration.get('hnat_runtime')!='disabled':
                raise Refused('PREPARATION-HNAT-UNVERIFIED')
    elif kind=='boot':
        if any(row['name'].startswith('S') for row in boot_links(ACTIONS[action]['service'])):raise Refused('PREPARATION-WRITE-UNCONFIRMED')
    else:
        source=ROOT/'etc/modules.d/09-shortcut-fe';saved=ROOT/'etc/homensai-vpn/disabled-module-autoload/09-shortcut-fe'
        if source.exists() or source.is_symlink() or hashlib.sha256(regular(saved,4096)).hexdigest()!=plan['before']['sha256']:
            raise Refused('PREPARATION-WRITE-UNCONFIRMED')
    if action in ('sfe-boot','sfe-autoload'):
        restart=any(name in Linux().acceleration().get('loaded',[]) for name in ('shortcut_fe','shortcut_fe_ipv6','fast_classifier'))
    after_hashes=file_hashes()
    changed=ACTIONS[action].get('package')
    if any(after_hashes[name]!=value for name,value in plan['hashes'].items() if name!=changed):
        raise Refused('PREPARATION-EXTERNAL-CHANGE')
    return {'restart_required':restart}


# 03.11.2026 (MT3000, owner): after Start, preparation sets network.<tunnel>.auto=0 so that only Auto brings the pair
# up. Once the owner STOPS Auto, the GL VPN dashboard must manage those tunnels again (its toggle did nothing while
# auto stayed 0). restore_autostart() puts back the value each before-record saved, under the control lock, only:
#   * after the owner's own Stop: pair intent not 'on'; the durable stop latch (native-stop.json) is valid, comes from
#     the page (request_source 'manual') and is newer than both the session start and the owner's resume marker;
#     only records written BEFORE that Stop (review 04.11.2026: a newer record is a Start in progress - nothing then);
#   * with a settled route: journal absent or ROLLED-BACK; the session STOPPED (no boot keep/handover), FAILED with
#     nothing owned, absent, or HELD only by a change made outside the app (the K9 hold: its guard is released by the
#     same Stop; nothing else of that session is touched here);
#   * for flags the app changed: a VERIFIED autostart record exists and the flag still reads the app's '0' with the
#     client's own protocol - a flag the owner changed meanwhile is left as it is.
# Nothing is started or stopped (no ifup/ifdown/reload); the next Start prepares again with a new before-record.
# Option A (owner 07.11.2026, pair.release_clients): the owner's Stop no longer stops the pair's tunnels (owned=[],
# clients_kept on the STOPPED record, which does not block this restore). This restore is what decides whether a kept
# tunnel comes back after a power cut: it puts back the owner's pre-Auto `auto` value (unset/'1': netifd starts it at boot,
# '0': it stays down until the owner or Start brings it up). The app never raises a kept tunnel's autostart above what the
# owner had before Auto; a Stop that is not the owner's own (not from the page) restores nothing, as before.
# The records of a restored flag are removed (the change is undone), so Start/Stop cycles never fill the history.
# Owner decision 03.11.2026 (integration alpha8): the same Stop also puts back the stock GL vpn-client boot link
# (/etc/rc.d/S??vpn-client) that the 'vpn-boot' preparation (PREP-STOCK-VPN-BOOT) removed - its before-record keeps every
# link it saw (name, target). Restored only while the app's state still holds: no start link of the service exists (one the
# owner made, e.g. `/etc/init.d/vpn-client enable`, wins), the remaining links are exactly the recorded non-start links,
# and the init script is the regular file the links point to. The restore itself only creates the symlink.
# Owner requirement 12.11.2026 (binding; it overrides "nothing is started" above for exactly one case): a power cut right
# after the owner's Stop must still give the LAN client internet like a stock GL router. procd's rcS reads /etc/rc.d once
# at the start of boot. So if this restore re-creates the vpn-client start link in a boot where the stock client never ran
# (/tmp/run/vpn-client-booted absent), nothing would start it until the next boot. In that case the pinned stock boot
# entry `/etc/init.d/vpn-client boot` runs ONCE in this boot. That is exactly what rcS runs for S??vpn-client: gate
# prefix + start, see rtp_boot.py.
#   * RUNTIME/stock-vpn-start.json (RAM, keyed by boot_id) is written BEFORE the entry runs, so a crash or a kill never
#     causes a second try in the same boot.
#   * The wait is bounded and the entry is never killed half way (new session; left running on timeout).
#   * Never while Auto is on (intent re-read under the control lock right before the start).
#   * Never for a start link the app did not create in this boot. That covers the owner's own link, and a link restored
#     in an earlier boot (rcS already ran it at this boot; a stock router would not retry either).
#   * The record of the restored link is removed only after the try. An interrupted pass therefore resumes on the next
#     pass, which recognizes its own link by name, target and inode from the note.
# a12-24 (plug alpha12-20/-21 P4, 13.11.2026): the autostart flags this same pass restored are APPLIED to netifd at once
# (`ubus call network reload`, bounded; never /etc/init.d/network reload or a wifi command) right before that one stock
# start. Plug evidence (P4 cycles of -20/-21): when the restored flag reached netifd early (before the Wi-Fi uplink
# associated), the first WireGuard handshake came 1-4 s after the uplink and there was no gap (7 of 7 cycles). When it was
# still pending, GL's own hotplug (99-vpn-client -> rtp2.sh interface_status_change -> /etc/init.d/network reload) applied it
# AFTER the uplink had associated, and in that same second netifd reloaded a radio ('Wireless device mt798111 is now down';
# its reopen started a 65 s DFS CAC 'Disable MAC TX' on the 5 GHz band); no handshake for 30-45 s, GL's
# vpn-failover-watcher fired startup-connecting-timeout and tunnel-switch.sh cycled the four profiles, each switch an
# ifdown/ifup with a network reload; the LAN came online in the middle of that cycle and every later switch and the
# post-switch radio reload (mt798112) were gaps (4 of 4 cycles: 136.9-150.3 s; gaps 3.2/14.9 and 7.5/1.5/14.1 s).
# Applying it ourselves first keeps the stock order (netifd starts the client, then vpn-client boot) and leaves nothing for
# a later reload to apply once the uplink is up. The apply writes no configuration, runs only in the one-start case (Auto
# off, pinned platform, flags restored in this pass), and a failure is logged (PREP-STOCK-NETWORK-APPLY-FAILED) without
# blocking the stock start (GL then applies the flags itself, as before).
AUTOSTART_ACTIONS=('wg-autostart','ovpn-autostart','source-autostart','target-autostart')
BOOT_RESTORE_ACTIONS=('vpn-boot',)
STOCK_ACTION='vpn-boot'
STOCK_NOTE='stock-vpn-start.json'
STOCK_BOOTED='tmp/run/vpn-client-booted'
STOCK_ENTRY=('/etc/init.d/vpn-client','boot')
STOCK_START_WAIT=15
STOCK_APPLY=('ubus','call','network','reload')  # a12-24: the restored autostart flags reach netifd before the stock start
STOCK_APPLY_WAIT=10
# a12-72c (E2, stand 23.11 -72, hang boot 21:28 + owner Stop 21:40 / 21:57): the boot after a hang ran our own boot prefix (rtp_boot.recovery_prefix
# creates the gate /tmp/run/vpn-client-booted without running the stock client), so _stock_booted() was True, the one stock start was SKIPPED
# and GL's rtp2.sh never built its route graph: no MARK rules in the mangle table, the LAN stayed dead after PREP-BOOT-RESTORED until a manual
# rtp2.sh. When the gate exists but the kernel graph is wholly unrouted (kernel_policy.unrouted), the stock rebuild /usr/bin/rtp2.sh
# not_reload_network (the vendor rebuild of every rollback) runs once, bounded, and the graph is checked again afterwards.
STOCK_REBUILD=('/usr/bin/rtp2.sh','not_reload_network')
STOCK_REBUILD_WAIT=60
STOCK_TRIED=('STARTING','STARTED','FAILED')
STOCK_STATES=(None,'PENDING','SKIPPED')+STOCK_TRIED
CLIENT_NAME=re.compile(r'(wgclient|ovpnclient)[1-9][0-9]{0,8}')


def _owner_stop_time(state):
    """The time of the owner's own Stop the restore may act on, or None."""
    from boot_resume import MARKER
    latch=read_json(PERSIST/'native-stop.json',None)
    if not isinstance(latch,dict) or latch.get('control_revision_failed') is True or latch.get('request_source')!='manual':return None
    stopped=latch.get('requested')
    if type(stopped) not in (int,float) or not stopped==stopped or stopped in (float('inf'),float('-inf')):return None
    marker=read_json(PERSIST/MARKER,None)
    if isinstance(marker,dict) and marker.get('enabled') is True:
        at=marker.get('time')
        if type(at) not in (int,float) or stopped<at:return None
    started=state.get('started') if isinstance(state,dict) else None
    return None if type(started) in (int,float) and stopped<started else stopped


# a12-47 (owner decision 17.11.2026, plug -45 P8 83610): before_rollback = the cleanup of a session the owner stopped with Auto off
# (pair_auto.prep_before_rollback) gives GL its autostart back BEFORE the return from the reserve, not after it: the session may
# still be RUNNING/STOPPING/HELD and the journal COMMITTED/HELD-ON-RESERVE. Every other condition (Auto off, the owner's own
# Stop latch, no kept/handover clients, no pending manual switch, no record of a later Start) stays.
BEFORE_ROLLBACK_PHASES=('RUNNING','STOPPING','HELD')
BEFORE_ROLLBACK_JOURNAL=('COMMITTED','HELD-ON-RESERVE')


def _restore_allowed(before_rollback=False):
    """-> (skip reason or None, the owner's Stop time)."""
    from pair_auto import read_state,intent,READOPT_CODES
    from native_switch import journal_read
    if intent().get('mode')=='on':return 'auto-on',None
    state=read_state()
    phase=state.get('phase') if state else None
    if any(key in state for key in ('kept','handover')):return 'session-kept',None
    if not (phase is None or phase=='STOPPED' or phase=='FAILED' and not state.get('owned')
            or phase=='HELD' and state.get('recovery_error') in READOPT_CODES
            or before_rollback and phase in BEFORE_ROLLBACK_PHASES):return 'session-not-stopped',None
    if journal_read().get('phase') not in ((None,'ROLLED-BACK')+(BEFORE_ROLLBACK_JOURNAL if before_rollback else ())):
        return 'route-not-settled',None
    stopped=_owner_stop_time(state)
    if stopped is None:return 'no-owner-stop',None
    for name in ('manual-control.json','pair-manual-control.json'):
        pending=read_json(RUNTIME/name,{})
        if pending and (not isinstance(pending,dict) or pending.get('state') not in TERMINAL_MANUAL):return 'manual-pending',None
    return None,stopped


def _autostart_records():
    """{section: [(record path, data)]} of the VERIFIED autostart records, oldest first."""
    found={}
    directory=PERSIST/'preparation-changes'
    if not directory.is_dir() or directory.is_symlink():return found
    records()  # the whole history must verify before any of it is used
    for path in sorted(directory.iterdir()):
        data=read_json(path,{}).get('data',{})
        if data.get('action') not in AUTOSTART_ACTIONS:continue
        options_=data.get('before',{}).get('options',[])
        if (len(options_)!=1 or not isinstance(options_[0],dict) or options_[0].get('option')!='auto'
                or options_[0].get('after')!='0' or options_[0].get('before') not in (None,'0','1')
                or not isinstance(options_[0].get('section'),str) or not CLIENT_NAME.fullmatch(options_[0]['section'])):continue
        found.setdefault(options_[0]['section'],[]).append((path,data))
    for rows in found.values():rows.sort(key=lambda row:row[1]['time'])
    return found


def _boot_records():
    """{action: [(record path, data)]} of the VERIFIED vpn-boot records that removed at least one start link, oldest first."""
    found={}
    directory=PERSIST/'preparation-changes'
    if not directory.is_dir() or directory.is_symlink():return found
    for path in sorted(directory.iterdir()):
        data=read_json(path,{}).get('data',{})
        action=data.get('action')
        if action not in BOOT_RESTORE_ACTIONS:continue
        service=ACTIONS[action]['service'];links=data.get('before',{}).get('links')
        if (not isinstance(links,list) or not 1<=len(links)<=16
                or any(not isinstance(row,dict) or not isinstance(row.get('name'),str) or not isinstance(row.get('target'),str)
                       or not re.fullmatch('[SK][0-9]{2}'+re.escape(service),row['name'])
                       or row['target'] not in ('../init.d/'+service,'/etc/init.d/'+service) for row in links)
                or not any(row['name'].startswith('S') for row in links)):continue
        found.setdefault(action,[]).append((path,data))
    for rows in found.values():rows.sort(key=lambda row:row[1]['time'])
    return found


def _stock_booted():
    """Did anything create the stock RTP gate in this boot (stock boot, or our own rtp_boot prefix)?"""
    path=ROOT/STOCK_BOOTED
    return path.exists() or path.is_symlink()


def _stock_graph_missing():
    """a12-72c (E2): the stock gate exists (our own prefix made it) but GL's route graph does not: the mangle table has no TUNNEL chain and no LAN
    mark (kernel_policy.unrouted) and no GL worker holds the vendor lock. Read-only; any error is False (never a rebuild on an unreadable kernel)."""
    try:
        from rollback_recovery import unrouted_kernel,rtp_lock_busy
        return unrouted_kernel() is True and not rtp_lock_busy()
    except Exception as error:  # noqa: BLE001
        # Nano a12-72c X8: a broken check is told, not silent (the rebuild is then not run)
        _log('PREP-STOCK-VPN-START-FAILED PREP-STOCK-VPN-UNCONFIRMED: the kernel route graph could not be checked (%s); no stock rebuild'%type(error).__name__)
        return False


def _stock_note(boot):
    """This boot's stock-start note, or None. A note of this boot that cannot be read counts as a try already made."""
    path=RUNTIME/STOCK_NOTE
    if not path.exists() and not path.is_symlink():return None
    value=None
    if not path.is_symlink() and path.is_file():
        try:value=read_json(path,None)
        except (OSError,ValueError):value=None
    if isinstance(value,dict) and isinstance(value.get('boot_id'),str) and value['boot_id']!=boot:return None
    if (not isinstance(value,dict) or value.get('boot_id')!=boot or not isinstance(value.get('links'),list)
            or value.get('start') not in STOCK_STATES):
        return {'boot_id':boot,'links':[],'linked':False,'start':'FAILED','code':'PREP-STOCK-NOTE-UNREADABLE'}
    return value


def _stock_links_ours(note,current,wanted):
    """Are the start links now exactly the ones this boot's restore created (name, target; inode once read back)?"""
    mine=note.get('links')
    now={row['name']:row for row in current if row['name'].startswith('S')}
    if (not isinstance(mine,list) or not mine
            or any(not isinstance(row,dict) or not isinstance(row.get('name'),str) or not isinstance(row.get('target'),str)
                   for row in mine)
            or sorted((row['name'],row['target']) for row in mine)!=wanted
            or sorted((row['name'],row['target']) for row in now.values())!=wanted):
        return False
    if note.get('linked') is True:
        return all(now[row['name']]['inode']==row.get('inode') and now[row['name']]['device']==row.get('device') for row in mine)
    return True


def _apply_network():
    """a12-24: netifd takes the autostart flags restored in this pass now (the stock reload, bounded). -> None or a code."""
    try:
        reply=subprocess.run(list(STOCK_APPLY),stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                             timeout=STOCK_APPLY_WAIT,check=False)
    except (OSError,subprocess.SubprocessError):return 'PREP-STOCK-NETWORK-APPLY-FAILED'
    return None if reply.returncode==0 else 'PREP-STOCK-NETWORK-APPLY-FAILED'


def _gl_rotating():
    """a12-43: GL's tunnel-switch.sh runs or holds a lock (gl_nudge.switching). Only an explicit True counts here: the reload is the
    one early boot action, a failed probe must not take it away. Never raises."""
    try:
        import gl_nudge
        return gl_nudge.switch_lock() is True or gl_nudge.SWITCH in (gl_nudge._run(['ps','w']) or '')
    except Exception:return False  # noqa: BLE001


def _start_stock(note,applied=()):
    """The one start of the stock vpn-client in this boot (owner requirement 12.11.2026). -> the updated note.
    Runs under the control lock; the note is written before the entry runs. `applied`: the client sections whose autostart
    flag this pass restored (a12-24: netifd applies them right before the stock entry runs)."""
    from pair_auto import intent
    from rtp_boot import contract,ready
    path=RUNTIME/STOCK_NOTE
    rebuild=_stock_booted() and _stock_graph_missing()  # a12-72c (E2): the gate is ours, the graph is missing: rtp2.sh instead of the stock entry
    if intent().get('mode')=='on' or (_stock_booted() and not rebuild):
        note=dict(note,start='SKIPPED');atomic_json(path,note);return note
    code=None
    try:contract(ROOT)  # only the pinned stock init script on the pinned board/firmware is ever run
    except (OSError,ValueError):code='RTP-BOOT-PRECONDITION-UNVERIFIED'
    note=dict(note,start='STARTING' if code is None else 'FAILED',code=code,start_time=time.time())
    atomic_json(path,note)  # the one try of this boot is noted BEFORE it runs
    applied=sorted(applied)
    if code is None and applied and _gl_rotating():
        # a12-43 (plug -40/-41 P4: every action on wgclient1 inside GL's own rotation made it worse): GL's tunnel-switch already runs
        # the client, so the reload is left out; GL applies the restored flags itself as before
        note=dict(note,network='SKIPPED',network_sections=applied)
        atomic_json(path,note)
        _log('PREP-STOCK-NETWORK-APPLY-FAILED: skipped for %s before the stock start: GL tunnel-switch is rotating the servers (GL applies '
             'the restored flags itself)'%', '.join(applied))
        applied=[]
    if code is None and applied:
        failed=_apply_network()
        note=dict(note,network='FAILED' if failed else 'APPLIED',network_sections=applied)
        atomic_json(path,note)
        if failed:
            _log('PREP-STOCK-NETWORK-APPLY-FAILED: %s for %s before the stock start (GL applies the restored flags itself later)'
                 %(' '.join(STOCK_APPLY),', '.join(applied)))
        else:
            _log('PREP-STOCK-NETWORK-APPLIED: %s for %s before the stock start (the restored autostart reaches netifd now, '
                 'not at a later reload after the uplink is up)'%(' '.join(STOCK_APPLY),', '.join(applied)))
    if code is None and rebuild:
        # a12-72c (E2): GL's rtp2.sh rebuilds the route graph from the saved route_policy order (stock way, as every vendor rebuild of a rollback)
        try:
            from rtp_boot import recovery_prefix
            recovery_prefix()
            # Nano a12-72c X1/X7: like the stock entry, the script is never killed half way (Popen, bounded wait; a timeout leaves it to finish)
            process=subprocess.Popen(list(STOCK_REBUILD),stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                                     close_fds=True,start_new_session=True,cwd='/',env={'PATH':'/usr/sbin:/usr/bin:/sbin:/bin'})
            code=None if process.wait(timeout=STOCK_REBUILD_WAIT)==0 else 'PREP-STOCK-VPN-START-EXIT'
        except subprocess.TimeoutExpired:code='PREP-STOCK-VPN-START-TIMEOUT'
        except (OSError,ValueError,subprocess.SubprocessError):code='PREP-STOCK-VPN-START-UNAVAILABLE'
        if code is None:
            try:
                from rollback_recovery import unrouted_kernel
                if unrouted_kernel() is True:code='PREP-STOCK-VPN-UNCONFIRMED'  # verified: the graph must exist now
            except Exception:code='PREP-STOCK-VPN-UNCONFIRMED'  # noqa: BLE001
        note=dict(note,start='FAILED' if code else 'STARTED',code=code,rebuild=True)
        atomic_json(path,note)
    elif code is None:
        try:
            process=subprocess.Popen(list(STOCK_ENTRY),stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                                     close_fds=True,start_new_session=True,cwd='/',env={'PATH':'/usr/sbin:/usr/bin:/sbin:/bin'})
        except OSError:code='PREP-STOCK-VPN-START-UNAVAILABLE'
        else:
            # bounded wait; on timeout the stock script is left to finish (never killed half way through its setup)
            try:code=None if process.wait(timeout=STOCK_START_WAIT)==0 else 'PREP-STOCK-VPN-START-EXIT'
            except subprocess.TimeoutExpired:code='PREP-STOCK-VPN-START-TIMEOUT'
        if code is None:
            try:ready(ROOT)  # the stock boot prefix (gate file and directories) now exists
            except (OSError,ValueError):code='PREP-STOCK-VPN-UNCONFIRMED'
        note=dict(note,start='FAILED' if code else 'STARTED',code=code)
        atomic_json(path,note)
    if code:
        _log('PREP-STOCK-VPN-START-FAILED %s: %s once in this boot after the owner Stop (no further try in this boot)'
             %(code,' '.join(STOCK_REBUILD if rebuild else STOCK_ENTRY)))
    else:
        _log('PREP-STOCK-VPN-STARTED: %s once in this boot after the owner Stop (%s)'
             %(' '.join(STOCK_REBUILD) if rebuild else ' '.join(STOCK_ENTRY),
               'the stock gate was only our own prefix and the GL route graph was missing: the stock rebuild made the LAN marks, checked' if rebuild
               else 'the stock client had not run in this boot'))
    return note


def _noted_sections(note):
    """a12-24 review (P4 follow-up): the client sections whose autostart flag a pass of THIS boot restored (the stock note's
    restored_sections; only valid client names)."""
    rows=note.get('restored_sections') if isinstance(note,dict) else None
    if not isinstance(rows,list):return []
    return sorted({row for row in rows if isinstance(row,str) and CLIENT_NAME.fullmatch(row)})


def _note_restored(sections):
    """a12-24 review (P4 follow-up): this boot's stock note keeps the sections whose autostart flag was restored, written
    BEFORE their records are removed: a pass that dies between the flag write and the one stock start leaves them to the next
    pass, which still applies them to netifd before that start. Only while the vpn-boot record waits (the one-start case)."""
    boot=boot_id()
    note=_stock_note(boot)
    if note is None:note={'boot_id':boot,'links':[],'linked':False,'start':None}
    note=dict(note,restored_sections=sorted(set(_noted_sections(note))|set(sections)))
    atomic_json(RUNTIME/STOCK_NOTE,note)


def _restore_boot(by_action,applied=()):
    """Recreate the start links the app removed. For vpn-boot, also start the stock client once in a boot where it never ran.
    `applied`: the client sections whose autostart flag this pass restored (netifd applies them before that start).
    -> (restored actions, kept actions, stock start state or None). Raises Refused on an unconfirmed write."""
    restored=[];kept=[];stock=None
    for action,rows in sorted(by_action.items()):
        service=ACTIONS[action]['service'];links=rows[-1][1]['before']['links']
        script=ROOT/'etc/init.d'/service
        try:current=boot_links(service)
        except Refused:kept.append(action);continue
        start=[row for row in links if row['name'].startswith('S')]
        wanted=sorted((row['name'],row['target']) for row in start)
        stay=sorted((row['name'],row['target']) for row in links if not row['name'].startswith('S'))
        # the app's state still holds: the kill links as recorded, a real script
        if (sorted((row['name'],row['target']) for row in current if not row['name'].startswith('S'))!=stay
                or script.is_symlink() or not script.is_file()):
            kept.append(action);continue
        note=None;boot=None
        if action==STOCK_ACTION:boot=boot_id();note=_stock_note(boot)
        if any(row['name'].startswith('S') for row in current):
            # A start link exists, so the owner's own wins. Exception: this boot's note proves it is exactly the link
            # this restore created before an interruption (its record had not been removed yet).
            if note is None or not _stock_links_ours(note,current,wanted):
                kept.append(action);continue
        else:
            if action==STOCK_ACTION:
                tried=note.get('start') if note else None
                noted=_noted_sections(note)
                note={'boot_id':boot,'service':service,'links':[{'name':name,'target':target} for name,target in wanted],
                      'linked':False,'time':time.time(),
                      'start':tried if tried in STOCK_TRIED else (None if _stock_booted() and not _stock_graph_missing() else 'PENDING')}
                if noted:note['restored_sections']=noted  # a12-24 review: kept across the rebuilt note
                atomic_json(RUNTIME/STOCK_NOTE,note)  # before the link: an interrupted pass can recognise its own link
            parent=ROOT/'etc/rc.d'
            for row in start:os.symlink(row['target'],str(parent/row['name']))
            sync_directory(parent)
            after={row['name']:row for row in boot_links(service)}
            if any(row['name'] not in after or after[row['name']]['target']!=row['target'] for row in start):
                raise Refused('PREPARATION-WRITE-UNCONFIRMED')
            if note is not None:
                note=dict(note,linked=True,links=[{'name':name,'target':target,'inode':after[name]['inode'],
                                                   'device':after[name]['device']} for name,target in wanted])
                atomic_json(RUNTIME/STOCK_NOTE,note)
        if note is not None and note.get('start')=='PENDING':
            # a12-24 review: also the flags an interrupted pass of this boot restored (noted before their records went)
            note=_start_stock(note,sorted(set(applied)|set(_noted_sections(note))));stock=note.get('start')
        for path,_ in rows:path.unlink()  # only after the try: an interrupted pass is resumed by the next one
        restored.append(action)
    return restored,kept,stock


def restore_autostart(before_rollback=False):
    """-> {'restored': [sections], 'kept': [sections], 'boot_restored': [actions], 'boot_kept': [actions],
    'stock_start': None | 'STARTED' | 'FAILED' | 'SKIPPED', 'code': None | refusal code[, 'skipped': reason]}.
    before_rollback: see BEFORE_ROLLBACK_PHASES (a12-47). Never raises an Exception."""
    restored=[];kept=[];boot_restored=[];boot_kept=[];stock_start=None
    def answer(code=None,**extra):
        return dict({'restored':restored,'kept':kept,'boot_restored':boot_restored,'boot_kept':boot_kept,
                     'stock_start':stock_start,'code':code},**extra)
    try:
        with control_lock():
            # a condition that is not met is not an error: nothing to do now (lower-case reason, never a page code)
            skipped,stopped=_restore_allowed(before_rollback)
            if skipped:return answer(skipped=skipped)
            records()  # the whole history must verify before any of it is used
            by_section=_autostart_records();by_boot=_boot_records();changes=[]
            if not by_section and not by_boot:return answer()
            # Review 04.11.2026 (finding 1): Start runs auto_prepare BEFORE pair_request writes the 'on' intent. A record
            # written at or after the owner's Stop belongs to a Start after that Stop (in progress, or refused later):
            # undoing it would take back what that Start just prepared (auto=1 again, the stock start link back) and
            # its begin() would refuse PAIR-PROFILES-UNVERIFIED. Nothing is restored then; the owner's next Stop (a
            # newer latch) undoes that Start's preparation as before.
            if any(data['time']>=stopped for rows in list(by_section.values())+list(by_boot.values()) for _,data in rows):
                return answer(skipped='start-in-progress')
            values=options() if by_section else {}
            for section,rows in sorted(by_section.items()):
                row=values.get(section)
                # the value right before the app's latest write; '0' then means nothing was changed by that record
                before=rows[-1][1]['before']['options'][0]['before']
                if (not isinstance(row,dict) or row.get('auto')!='0' or row.get('proto')!=CLIENT_NAME.fullmatch(section).group(1)
                        or before=='0'):
                    kept.append(section);continue
                changes.append({'section':section,'type':'interface','option':'auto','before':'0','after':before})
            if changes:
                package='network';original=regular(ROOT/'etc/config'/package).decode('utf-8')
                with tempfile.TemporaryDirectory(prefix='preparation-stage-',dir=str(RUNTIME)) as stage:
                    request={'action':'restore-autostart','expected':original,'changes':changes,'stage':stage}
                    reply=subprocess.run(['/usr/bin/lua','/usr/lib/homensai-vpn/preparation_write.lua'],input=json.dumps(request).encode(),
                                         stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=10)
                if reply.returncode or reply.stdout.strip()!=b'OK':raise Refused('PREPARATION-WRITE-UNCONFIRMED')
                after=options()
                for change in changes:
                    if after.get(change['section'],{}).get('auto')!=change['after']:raise Refused('PREPARATION-WRITE-UNCONFIRMED')
                if STOCK_ACTION in by_boot:_note_restored([change['section'] for change in changes])
                for change in changes:
                    for path,_ in by_section[change['section']]:path.unlink()
                    restored.append(change['section'])
                sync_directory(PERSIST/'preparation-changes')
            if by_boot:
                done,left,stock_start=_restore_boot(by_boot,restored);boot_restored.extend(done);boot_kept.extend(left)
                if done:sync_directory(PERSIST/'preparation-changes')
        for change in changes:
            _log('PREP-AUTOSTART-RESTORED: network.%s.auto %s after the owner Stop (GL manages the tunnel again)'
                 %(change['section'],change['after'] if change['after'] is not None else 'unset'))
        for action in boot_restored:
            _log('PREP-BOOT-RESTORED: /etc/rc.d start link of %s after the owner Stop (the stock client starts at boot again)'
                 %ACTIONS[action]['service'])
        return answer()
    except (OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError) as error:
        return answer(safe_code(error))


def _log(line):
    try:subprocess.run(['logger','-t','homensai-vpn',str(line)[:400]],timeout=5,check=False,
                       stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    except (OSError,subprocess.SubprocessError):pass


# The supervisors call autostart_after_stop() after every pair tick; it runs restore_autostart() only when one of the
# files that decide it changed since the last run (no Lua/uci child on an idle tick). Lua: backend.autostart_after_stop
# (same key files) runs `python3 preparation_control.py restore-autostart`.
_after_stop={}
# Review 04.11.2026 (finding 3): of the session record only what _restore_allowed decides from. Its file identity changed
# on every STOPPING/HELD pair of writes of a HELD session (a held journal, a damped return): the Lua line then started
# python3 on every pass although nothing it decides from had changed. Lua: backend.after_stop_key (the same fields).
SESSION_FIELDS=('id','phase','recovery_error','started','owned','kept','handover')


def _session_key(path):
    try:data=read_json(path,{}).get('data',{})
    except (OSError,ValueError,AttributeError):return 'unreadable'
    if not isinstance(data,dict):return 'unreadable'
    return tuple(json.dumps(data.get(name),sort_keys=True) for name in SESSION_FIELDS)


def after_stop_key():
    from pair_auto import paths
    from native_switch import JOURNAL
    directory=PERSIST/'preparation-changes'
    try:
        if not directory.is_dir() or not any(directory.iterdir()):return None
    except OSError:return None
    intent_path,state_path=paths()
    try:
        if read_json(intent_path,{}).get('mode')=='on':return None  # Auto runs: nothing to restore, no lock taken
    except (OSError,ValueError,AttributeError):pass
    from boot_resume import MARKER
    key=[]
    # Every file _restore_allowed decides from. The manual-control files were missing: a pass that skipped with
    # 'manual-pending' (the owner's Stop request still RUNNING when the tick's hook ran) was remembered as "seen". It was
    # not looked at again until another keyed file changed - in practice often only at the next boot.
    for path in (directory,ROOT/'etc/config/network',ROOT/'etc/rc.d',PERSIST/'native-stop.json',intent_path,JOURNAL,
                 RUNTIME/'manual-control.json',RUNTIME/'pair-manual-control.json',PERSIST/MARKER,RUNTIME/STOCK_NOTE):
        try:st=path.lstat();key.append((st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns))
        except OSError:key.append(None)
    key.append(_session_key(state_path))
    return tuple(key)


def autostart_after_stop():
    key=after_stop_key()
    if key is None or key==_after_stop.get('key'):return None
    result=restore_autostart()
    _after_stop['key']=after_stop_key()
    return result


# a12-47: the same identity rule for the restore before the rollback (its own memory: an after-Stop pass that skipped
# 'session-not-stopped' must not hide it). Lua: backend.autostart_before_rollback
_before_rollback={}


def autostart_before_rollback():
    key=after_stop_key()
    if key is None or key==_before_rollback.get('key'):return None
    result=restore_autostart(before_rollback=True)
    _before_rollback['key']=after_stop_key()
    return result


if __name__=='__main__':
    import sys
    if sys.argv[1:] not in (['restore-autostart'],['restore-autostart','before-rollback']):
        print(json.dumps({'code':'PREPARATION-FIELDS'}));raise SystemExit(2)
    print(json.dumps(restore_autostart(before_rollback=sys.argv[2:]==['before-rollback']),sort_keys=True))
