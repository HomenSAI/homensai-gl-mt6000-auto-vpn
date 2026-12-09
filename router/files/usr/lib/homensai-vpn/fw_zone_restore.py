# HomenS.AI Auto VPN · © 2026 Serhii Khomenko · https://homensai.com/ · https://github.com/HomenSAI
"""a12-63 (stand finding F2, 19.11.2026): the GL firewall lost the zone of a pair tunnel (wgclient2), Auto stayed blocked 20+ min with
FW3-SELECTED-ZONE-UNVERIFIED and the product said nothing actionable. Lua twin: lua/fw_zone_restore.lua (this file is the reference:
same constants, codes, files, setting, limits and decision order; the pure cases are shared: tests/fw_zone_restore_cases.json).

What it does
  * detect (read-only, any time): a zone section with `option name <tunnel>` is missing in /etc/config/firewall for a selected pair
    tunnel -> code FW3-TUNNEL-ZONE-MISSING (status blocker via native_platform.assess; one Telegram notice per tunnel and boot).
    A zone that exists in uci but is not loaded yet (the tunnel is still down) stays FW3-SELECTED-ZONE-UNVERIFIED.
  * restore (ONLY with the owner's setting homensai_vpn.main.fw_zone_restore = '1'; absent / '0' = report only, DEFAULT OFF because it
    writes GL's firewall config and reloads the firewall): copy the zone of an existing GL VPN zone of the same kind (wgclient* from a
    wgclient*, ovpnclient* from an ovpnclient*; it must carry gl_vpn_rules) with every option, replace name/network by the tunnel, add the
    forwardings of the template (lan2<tunnel>, guest2<tunnel>: same options, dest = the tunnel). Order: backup of /etc/config/firewall to
    flash -> uci set -> uci commit firewall -> ONE firewall reload (bounded) -> verify -> FW3-TUNNEL-ZONE-RESTORED. Any failure before the
    commit reverts the uci changes. No other zone, rule or forwarding is touched. No template of the same kind: nothing is written.
  * a12-103 (stand -101: VPN-SRV-048 fired while the own VPN module was returning to GL - GL was rebuilding its zones, the zone was there
    a minute later): while the module owns the tunnels (its mode file /etc/homensai-ov/mode.json says on / enabling / restoring incl. the
    hold of a return - the one truth table auto_control.own_vpn_state; no file = off, a damaged one never keeps it quiet) nothing is said
    and nothing is written (status OWN);
    after it went `off` the zone gets OWN_SETTLE s to come back (status SETTLING, the gl-settle idea of the module's VPN-OWN-158): only a
    zone still missing then is said. Both re-checked every OWN_RECHECK s.
    a12-106 (stand -105 R2: VPN-SRV-048 for ovpnclient3 after a power cut during the return - GL rebuilt the zone only when that client came
    up, ~110 s after the mode went off): after OWN_SETTLE s the quiet goes on while GL's clients of the module's saved copy
    (/etc/homensai-ov/gl-backup.prev.json: the clients up at the hand-off and the LAN's clients) are not all up yet, or the module's watch of
    GL's LAN clients still runs (<ram>/gl-lan-watch.json), at most OWN_SETTLE_MAX s after `off`; then the zone is looked at again.
  * limits: busy() (a pair transaction / GL tunnel switch) -> nothing is written; at most MAX_RESTORE_PER_BOOT restores per boot and
    MIN_BETWEEN seconds between two tries; the file is looked at only when its stat signature changed or RECHECK_EVERY s passed.
Entry: tick(system,busy,tunnels) from pair_own.wg_side (the supervisor's idle loop).
"""
import json
import os
import re
import subprocess
import time

SETTING_OPTION='fw_zone_restore'
FIREWALL_CONFIG='/etc/config/firewall'
BACKUP_DIR='/etc/homensai-vpn'
BACKUP_PREFIX='firewall-before-zone-restore-'
BACKUP_KEEP=3
FW3_STATE='/var/run/fw3.state'
STATE_PATH='/tmp/homensai-fw-zone-restore.json'
NOTICES_PATH='/tmp/homensai-wg-endpoint-notices.json'  # the shared RAM ring of GL-config notices (wg_endpoint_fix.telegram_text sends them)
FILE_MAX=262144
RECHECK_EVERY=60
MIN_BETWEEN=300
MAX_RESTORE_PER_BOOT=3
RELOAD_SECONDS=60
NOTICE_KEEP=8
OWN_MODE_FILE='/etc/homensai-ov/mode.json'  # a12-103: the own VPN module's mode (auto_control.OWN_MODE)
OWN_SETTLE=90    # a12-103: s after the module went `off` before a missing zone is said (the module's gl-settle: 6 x 15 s)
OWN_RECHECK=10   # a12-103: s between two looks while the module owns the tunnels / GL settles
OWN_SETTLE_MAX=300  # a12-106: the longest quiet after `off` while GL's clients of the saved copy are not up (OWN_COPY / OWN_WATCH)
OWN_COPY='/etc/homensai-ov/gl-backup.prev.json'  # a12-106: the module's copy of GL, retired when its return completed
OWN_WATCH='/var/run/homensai-ov/gl-lan-watch.json'  # a12-106: the module's watch of GL's LAN clients after a return (RAM)
SYS_NET='/sys/class/net'
OWN_MODES=('on','enabling','restoring')  # a12-103 (Nano fix103 X2): the module modes that keep the notice quiet
_TUNNEL=re.compile(r'(wgclient|ovpnclient)([1-9][0-9]{0,3})\Z')
_KEY=re.compile(r'[A-Za-z0-9_]{1,64}\Z')
_ID=re.compile(r'[A-Za-z0-9_]{1,64}\Z')


def _wall():
    return time.time()


def _mono():
    return time.monotonic()


def _log(text):
    try:
        import pair_auto as p
        p.carry_log(text)
    except Exception:pass  # noqa: BLE001 -- observation-grade


# ---------------------------------------------------------------------------------------------------------------------------
# pure parts (shared cases)
# ---------------------------------------------------------------------------------------------------------------------------
def _unquote(text):
    text=text.strip()
    if len(text)>=2 and text[0]==text[-1] and text[0] in "'\"":return text[1:-1]
    return text


def parse_firewall(text):
    """The uci config file text -> [{'type','id','opts':{k:v},'lists':{k:[v]}}] in file order (id None = anonymous)."""
    sections=[];cur=None
    for raw in text.splitlines():
        line=raw.strip()
        if not line or line.startswith('#'):continue
        m=re.match(r'config\s+(\S+)(?:\s+(.+))?\Z',line)
        if m:
            cur={'type':m.group(1),'id':_unquote(m.group(2)) if m.group(2) else None,'opts':{},'lists':{}}
            sections.append(cur);continue
        m=re.match(r'(option|list)\s+(\S+)\s*(.*)\Z',line)
        if m and cur is not None:
            value=_unquote(m.group(3))
            if m.group(1)=='option':cur['opts'][m.group(2)]=value
            else:cur['lists'].setdefault(m.group(2),[]).append(value)
    return sections


def zone_names(sections):
    return [s['opts'].get('name') for s in sections if s['type']=='zone' and isinstance(s['opts'].get('name'),str)]


def missing_zones(sections,tunnels):
    """The selected tunnels without a zone section in the config (sorted, unique)."""
    have=set(zone_names(sections))
    return sorted({t for t in tunnels if isinstance(t,str) and _TUNNEL.match(t) and t not in have})


def _kind(name):
    m=_TUNNEL.match(name)
    return m.group(1) if m else None


def pick_template(sections,tunnel):
    """The GL VPN zone of the same kind to copy: carries gl_vpn_rules (not '0'), another name; lowest number first. None = no template."""
    kind=_kind(tunnel);found=[]
    for s in sections:
        name=s['opts'].get('name') if s['type']=='zone' else None
        m=_TUNNEL.match(name) if isinstance(name,str) else None
        if m and m.group(1)==kind and name!=tunnel and s['opts'].get('gl_vpn_rules') not in (None,'','0'):found.append((int(m.group(2)),name,s))
    found.sort(key=lambda x:(x[0],x[1]))
    return found[0][2] if found else None


def _okvalue(v):
    return isinstance(v,str) and len(v)<=256 and '\n' not in v and '\x00' not in v


def plan(sections,tunnel,template):
    """The uci operations that create the zone of `tunnel` from `template`: [('set',path,value)|('add_list',path,value)], or None when
    a section id of ours is taken by something else (nothing is written then)."""
    if not _TUNNEL.match(tunnel) or template is None:return None
    ids={s['id'] for s in sections if s['id']}
    if tunnel in ids:return None
    tname=template['opts'].get('name')
    ops=[('set','firewall.%s'%tunnel,'zone'),('set','firewall.%s.name'%tunnel,tunnel)]
    for key in sorted(template['opts']):
        if key in ('name','network'):continue  # review D6: the network list is ours only
        if not _KEY.match(key) or not _okvalue(template['opts'][key]):return None
        ops.append(('set','firewall.%s.%s'%(tunnel,key),template['opts'][key]))
    lists=dict(template['lists']);lists['network']=[tunnel]
    for key in sorted(lists):
        if not _KEY.match(key):return None
        for value in lists[key]:
            if not _okvalue(value):return None
            ops.append(('add_list','firewall.%s.%s'%(tunnel,key),value))
    for s in sections:
        if s['type']!='forwarding' or s['opts'].get('dest')!=tname:continue
        src=s['opts'].get('src')
        if not isinstance(src,str) or not _ID.match(src):continue
        fid='%s2%s'%(src,tunnel)
        if fid in ids:continue
        ops.append(('set','firewall.'+fid,'forwarding'))
        for key in sorted(s['opts']):
            if not _KEY.match(key) or not _okvalue(s['opts'][key]):return None
            ops.append(('set','firewall.%s.%s'%(fid,key),tunnel if key=='dest' else s['opts'][key]))
        for key in sorted(s['lists']):
            return None  # a list in a forwarding: not a GL shape, never guess
    return ops


def decide(text,tunnels):
    """Read-only decision for one config text: {'missing':[...], 'plans':{tunnel:(template name, ops)}, 'no_template':[...]}."""
    sections=parse_firewall(text)
    missing=missing_zones(sections,tunnels)
    plans={};no_template=[]
    for t in missing:
        template=pick_template(sections,t)
        ops=plan(sections,t,template) if template is not None else None
        if ops is None:no_template.append(t)
        else:plans[t]=(template['opts']['name'],ops)
    return {'missing':missing,'plans':plans,'no_template':no_template}


# ---------------------------------------------------------------------------------------------------------------------------
# files
# ---------------------------------------------------------------------------------------------------------------------------
def _read(path):
    try:
        with open(path,'rb') as handle:raw=handle.read(FILE_MAX+1)
        if len(raw)>FILE_MAX:return None
        return json.loads(raw.decode('utf-8'))
    except Exception:return None  # noqa: BLE001


def _write(path,data,sync=False):
    tmp='%s.tmp.%d'%(path,os.getpid())
    try:
        with open(tmp,'w') as handle:
            json.dump(data,handle,sort_keys=True,separators=(',',':'));handle.flush()
            if sync:os.fsync(handle.fileno())
        os.replace(tmp,path);return True
    except Exception:
        try:os.remove(tmp)
        except Exception:pass  # noqa: BLE001
        return False


def _state():
    s=_read(STATE_PATH)
    s=s if isinstance(s,dict) else {}
    s.setdefault('told',[]);s.setdefault('restores',0);s.setdefault('last_try',None);s.setdefault('sig',None);s.setdefault('seen',None)
    s.setdefault('own_at',None)  # a12-103: monotonic s of the last pass that saw the own VPN module not `off`
    return s


def notice(code,state,key,**fields):
    """One RAM notice per (code, key) and boot for the Telegram round (wg_endpoint_fix.TEXT knows these codes)."""
    mark='%s|%s'%(code,key)
    if mark in state['told']:return False
    state['told']=(state['told']+[mark])[-64:]
    data=_read(NOTICES_PATH)
    ring=data.get('items') if isinstance(data,dict) else None
    ring=ring if isinstance(ring,list) else []
    ring.append(dict(fields,code=code,key=key,at=int(_wall())))
    _write(NOTICES_PATH,{'v':1,'items':ring[-NOTICE_KEEP:]})
    return True


# ---------------------------------------------------------------------------------------------------------------------------
# the system (every command bounded). Tests inject a fake with the same methods.
# ---------------------------------------------------------------------------------------------------------------------------
def _run(argv,seconds=8):
    result=subprocess.run(argv,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=seconds,check=True)
    return result.stdout[:262144].decode('utf8','replace')


class System:
    def allowed(self):
        """The owner's setting: '1' = restore allowed; absent / anything else = report only (DEFAULT OFF)."""
        try:return _run(['uci','-q','get','homensai_vpn.main.'+SETTING_OPTION],5).strip()=='1'
        except Exception:return False  # noqa: BLE001
    def firewall_sig(self):
        try:
            st=os.stat(FIREWALL_CONFIG);return [int(st.st_mtime_ns),int(st.st_size)]
        except Exception:return None  # noqa: BLE001
    def read_firewall(self):
        try:
            with open(FIREWALL_CONFIG,'rb') as handle:raw=handle.read(FILE_MAX+1)
            return raw.decode('utf-8') if len(raw)<=FILE_MAX else None
        except Exception:return None  # noqa: BLE001
    def backup(self,text):
        """A copy of the config on flash (durable), the three newest kept. The path or None."""
        stamp=int(_wall());path='%s/%s%d.bak'%(BACKUP_DIR,BACKUP_PREFIX,stamp)
        try:
            os.makedirs(BACKUP_DIR,exist_ok=True)
            tmp=path+'.tmp'
            with open(tmp,'w') as handle:
                handle.write(text);handle.flush();os.fsync(handle.fileno())
            os.replace(tmp,path)
            old=sorted(f for f in os.listdir(BACKUP_DIR) if f.startswith(BACKUP_PREFIX) and f.endswith('.bak'))
            for f in old[:-BACKUP_KEEP]:
                try:os.remove(os.path.join(BACKUP_DIR,f))
                except OSError:pass
            return path
        except Exception:return None  # noqa: BLE001
    def pending_delta(self):
        """review D2: True when an uncommitted uci change of the firewall package exists (or cannot be told): never publish or revert foreign changes."""
        try:
            path='/tmp/.uci/firewall'
            return os.path.exists(path) and os.path.getsize(path)>0
        except Exception:return True  # noqa: BLE001
    def apply(self,ops):
        """Every uci operation; the first failure reverts the whole uci firewall change and returns False."""
        try:
            for kind,path,value in ops:
                _run(['uci',kind,'%s=%s'%(path,value)],5)
            return True
        except Exception:  # noqa: BLE001
            try:_run(['uci','revert','firewall'],5)
            except Exception:pass  # noqa: BLE001
            return False
    def commit(self):
        try:_run(['uci','commit','firewall'],8)
        except Exception:  # noqa: BLE001
            try:_run(['uci','revert','firewall'],5)  # Nano review: a refused commit leaves no staged change of ours behind
            except Exception:pass  # noqa: BLE001
            return False
        try:  # review D4: the directory entry of the committed file is on flash before RESTORED is logged
            fd=os.open('/etc/config',os.O_RDONLY)
            try:os.fsync(fd)
            finally:os.close(fd)
        except OSError:pass
        return True
    def reload(self):
        try:_run(['/etc/init.d/firewall','reload'],RELOAD_SECONDS);return True
        except Exception:return False  # noqa: BLE001
    def own_mode(self):
        """a12-103: (the own VPN module's mode: off | on | enabling | restoring | unknown, the wall time its mode file was last written or
        None). Nano fix103 X2: no mode file (the module not installed, never enabled) = off; a present file by the one truth table
        auto_control.own_vpn_state, or - when that cannot be loaded - by its own `mode` value."""
        try:changed=os.stat(OWN_MODE_FILE).st_mtime
        except OSError:return 'off',None
        try:
            import auto_control
            mode=auto_control.own_vpn_state(OWN_MODE_FILE)
        except Exception:  # noqa: BLE001
            m=_read(OWN_MODE_FILE)
            mode=m.get('mode') if isinstance(m,dict) and m.get('mode') in ('off','on','enabling','restoring') else 'unknown'
        return mode,changed
    def own_clients_waiting(self):
        """a12-106: True while GL's clients of the module's saved copy are not all up (a device that exists with IFF_UP), or the module's
        watch of GL's LAN clients still runs, or the copy cannot be read; False when every such client is up / the copy names none."""
        if os.path.exists(OWN_WATCH):return True
        b=_read(OWN_COPY)
        if not isinstance(b,dict):return True
        names=copy_clients(b)
        for n in names:
            try:
                with open('%s/%s/flags'%(SYS_NET,n)) as handle:flags=int(handle.read().strip(),16)
            except Exception:return True  # noqa: BLE001 -- no device (yet) / unreadable
            if not flags&1:return True
        return False


def copy_clients(b):
    """a12-106: the GL clients of a module copy that GL brings back: the clients up at the hand-off and the LAN's clients (sorted, unique)."""
    out=set()
    for key in ('up','lan'):
        v=b.get(key) if isinstance(b,dict) else None
        for n in v if isinstance(v,list) else []:
            if isinstance(n,str) and _TUNNEL.match(n):out.add(n)
    return sorted(out)


# ---------------------------------------------------------------------------------------------------------------------------
# detection for the status (read-only, any caller)
# ---------------------------------------------------------------------------------------------------------------------------
def uci_missing(tunnels,system=None):
    """The selected tunnels whose zone is absent in the firewall config, or [] (also when the file cannot be read: unknown is not missing)."""
    text=(system or System()).read_firewall()
    if text is None:return []
    return missing_zones(parse_firewall(text),tunnels)


# ---------------------------------------------------------------------------------------------------------------------------
# the supervisor pass
# ---------------------------------------------------------------------------------------------------------------------------
def tick(system=None,busy=None,tunnels=None,now=None):
    """One pass. Returns a status string: 'OFF' (no tunnels), 'SKIP' (unchanged / throttled), 'OK' (no zone missing), 'REPORTED'
    (missing, restore not allowed or not possible), 'BUSY', 'LIMIT', 'RESTORED', 'FAILED', a12-103: 'OWN' / 'SETTLING' (missing, but the own
    VPN module owns the tunnels / GL is settling after its return: not said, not written). Never raises."""
    try:return _tick(system or System(),busy,tunnels,_mono() if now is None else now)
    except Exception:return 'FAILED'  # noqa: BLE001


def _tick(system,busy,tunnels,now):
    st=_state()
    sig=system.firewall_sig()
    seen=st.get('seen')
    if isinstance(seen,dict) and seen.get('sig')==sig and 0<=now-seen.get('at',-1e9)<(OWN_RECHECK if seen.get('status') in ('BUSY','OWN','SETTLING') else RECHECK_EVERY):return 'SKIP'
    names=tunnels() if callable(tunnels) else tunnels
    if not names:return 'OFF'
    text=system.read_firewall()
    if text is None:return 'SKIP'
    d=decide(text,names)
    if not d['missing']:
        st['seen']={'sig':sig,'at':now,'status':'OK'};_write(STATE_PATH,st);return 'OK'
    quiet=_own_quiet(system,st,now)
    if quiet:  # a12-103: the module owns the tunnels / GL is still rebuilding after its return: not said, not written, looked at again soon
        st['seen']={'sig':sig,'at':now,'status':quiet};_write(STATE_PATH,st);return quiet
    for t in d['missing']:
        if notice('FW3-TUNNEL-ZONE-MISSING',st,t,interface=t):
            _log('FW3-TUNNEL-ZONE-MISSING: no firewall zone for tunnel %s in %s (GL lost it; recreate the line in GL, or allow the product to restore the zone in the settings)'%(t,FIREWALL_CONFIG))
    status='REPORTED'
    if system.allowed() and d['plans']:
        last=st.get('last_try')
        if busy is not None and busy() is not False:status='BUSY'
        elif system.pending_delta():status='REPORTED'  # review D2: foreign uncommitted firewall changes: nothing is written
        elif st['restores']>=MAX_RESTORE_PER_BOOT:status='LIMIT'
        elif isinstance(last,(int,float)) and 0<=now-last<MIN_BETWEEN:status='LIMIT'
        else:
            st['last_try']=now;_write(STATE_PATH,st)
            status=_restore(system,st,text,d)
    st['seen']={'sig':sig,'at':now,'status':status};_write(STATE_PATH,st)
    return status


def _own_quiet(system,st,now):
    """a12-103: 'OWN' while the own VPN module is not `off`, 'SETTLING' within OWN_SETTLE s after it went `off` (seen by a pass, or its mode
    file written that recently), else None. A fake system without own_mode() = no module. a12-106: after OWN_SETTLE s still 'SETTLING' while
    GL's clients of the saved copy are not up (own_clients_waiting; a system without it = not waiting), at most OWN_SETTLE_MAX s."""
    own=getattr(system,'own_mode',None)
    mode,changed=own() if callable(own) else ('off',None)
    if mode in OWN_MODES:  # Nano fix103 X2: only a module that owns the tunnels; `unknown` (a damaged file) never keeps the notice quiet for ever
        st['own_at']=now;return 'OWN'
    since=[]
    at=st.get('own_at')
    if isinstance(at,(int,float)) and 0<=now-at:since.append(now-at)
    if isinstance(changed,(int,float)) and 0<=_wall()-changed:since.append(_wall()-changed)
    if not since:return None
    off=min(since)
    if off<OWN_SETTLE:return 'SETTLING'
    wait=getattr(system,'own_clients_waiting',None)
    if off<OWN_SETTLE_MAX and callable(wait) and wait():return 'SETTLING'
    return None


def _restore(system,st,text,d):
    path=system.backup(text)
    if path is None:
        _log('FW3-TUNNEL-ZONE-MISSING: restore not done, the backup of %s could not be written'%FIREWALL_CONFIG);return 'FAILED'
    ops=[op for t in sorted(d['plans']) for op in d['plans'][t][1]]
    if not (system.apply(ops) and system.commit()):
        _log('FW3-TUNNEL-ZONE-MISSING: restore not done, uci refused the change (reverted; backup %s)'%path);return 'FAILED'
    st['restores']+=1
    reloaded=system.reload()
    after=system.read_firewall()
    left=missing_zones(parse_firewall(after),sorted(d['plans'])) if after is not None else sorted(d['plans'])
    if left:
        _log('FW3-TUNNEL-ZONE-MISSING: restore of %s not visible in the config after the commit (backup %s)'%(','.join(left),path));return 'FAILED'
    for t in sorted(d['plans']):
        _log('FW3-TUNNEL-ZONE-RESTORED: zone of %s created from %s, backup %s, firewall reload %s'%(t,d['plans'][t][0],path,'done' if reloaded else 'FAILED (retry by GL)'))
        notice('FW3-TUNNEL-ZONE-RESTORED',st,t,interface=t,name=d['plans'][t][0])
    return 'RESTORED'
