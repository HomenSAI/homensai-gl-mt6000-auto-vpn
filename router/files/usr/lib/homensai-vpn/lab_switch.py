"""HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE

a12-48 EXPERIMENT SWITCHES (owner 17.11.2026: every hypothesis about the open defects P4.1/P4.2, P8.1, the DNS gap and 9561 is tested on
the stand with one `uci set; uci commit`, without a new build). Stand-only options of the section 'lab' of /etc/config/homensai_vpn: no
page, no RPC, no Telegram, never written by the product. A missing section, a missing option or an invalid value is the default, and
every default is exactly the behaviour of 2.1.0-alpha12-47. The file is a conffile, so the options survive an install and a rollback.

    uci set homensai_vpn.lab=lab
    uci set homensai_vpn.lab.gl_nudge='0'
    uci commit homensai_vpn

The options are read straight from the file (no uci binary, no lock), at most once per CACHE_SECONDS per process. Options read when a
module loads (dns_cache_port, dns_cache_bin) apply from the next service start or boot; all others at the next pass that asks.
At every service start (init.d) `lab_switch journal` writes one line per option that is not at its default (LAB-SWITCH-ON) and one per
invalid or unknown option (LAB-SWITCH-INVALID), so every plug cycle shows which switches were on; a decision that a non-default switch
changed writes LAB-SWITCH-ACTION. Codes: VPN error database (router-only journal codes). Lua twin: lua/lab_switch.lua (same names,
defaults, limits, lines)."""
import os
import re
import subprocess
import sys
import time

CONFIG='/etc/config/homensai_vpn'
SECTION='lab'
CACHE_SECONDS=5
FILE_MAX=65536
CODE_ON='LAB-SWITCH-ON'
CODE_INVALID='LAB-SWITCH-INVALID'
CODE_ACTION='LAB-SWITCH-ACTION'
# (name, kind, default, limits, hypothesis): kind 'bool' ('0'/'1'), 'int' ((low, high), decimal digits only) or 'enum' (the values).
# The ORDER is the order of the journal lines. Every default = the behaviour of -47.
SPEC=(
    ('dns_stale_cache','bool',False,None,'H1 own carry DNS cache use-stale-cache'),
    ('dns_cache_bin','enum','dnsmasq',('dnsmasq','link','copy'),'H4 own carry DNS cache process name hv-dnscache'),
    ('dns_cache_port','int',5354,(1024,65535),'H4 own carry DNS cache port'),
    ('dns_handback','enum','start',('start','stop-server','stop-router'),'H3 DNS hand-back trigger'),
    ('dns_stall_span','int',5,(1,60),'H3 OWN_DNS_STALL_SPAN s'),
    ('dns_stall_min','int',3,(1,1000),'H3 OWN_DNS_STALL_MIN questions'),
    ('fw_repair','enum','pass',('pass','fast'),'H2 carry rules re-applied after a firewall reload'),
    ('gl_nudge','bool',True,None,'H5 gl_nudge watch under Stop'),
    ('gl_nudge_poll','int',2,(1,30),'H5 gl_nudge poll interval s'),
    ('boot_hook','enum','wan',('wan','lan'),'H6 boot watcher start event'),
    ('stop_seed','enum','late',('off','late','early'),'H6 WG endpoint seed under Stop: off as before -31, late -47, early LAN ifup'),
    ('ntp_wait','int',0,(0,300),'H7 boot watcher waits for the NTP step s'),
    ('prep_early','bool',True,None,'H8 PREP-STOCK early reload by the boot watcher'),
    ('boot_keep_primary','bool',True,None,'H8 hold the working channel after the boot'),
    ('stop_quick','bool',True,None,'H9 -47 rollback as Stop (0 = -46 HELD-ON-RESERVE)'),
    ('kpu_retry','int',0,(0,120),'H11 KERNEL-POLICY-UNVERIFIED re-verified s before BLOCKED'),
    ('adopt_firewall','bool',False,None,'H12 firewall change of GL adopted instead of held'),
)
NAMES=tuple(row[0] for row in SPEC)
_ROWS={row[0]:row for row in SPEC}
_CONFIG_LINE=re.compile(r'config\s+(\S+)(?:\s+(\S+))?\s*\Z')
_OPTION_LINE=re.compile(r'option\s+([A-Za-z0-9_]+)\s+(.*?)\s*\Z')
_cache={'at':None,'raw':None}


def _unquote(text):
    if len(text)>=2 and text[0]==text[-1] and text[0] in ('"',"'"):return text[1:-1]
    return text


def parse(text):
    """The raw options of the section named SECTION in a uci file text -> {name: raw string}. Lists and other sections are ignored.
    Pure (shared cases with the Lua twin)."""
    out={}
    if not isinstance(text,str):return out
    inside=False
    for line in text.split('\n'):
        line=line.strip()
        if not line or line.startswith('#'):continue
        found=_CONFIG_LINE.fullmatch(line)
        if found:
            inside=found.group(2) is not None and _unquote(found.group(2))==SECTION
            continue
        if not inside:continue
        found=_OPTION_LINE.fullmatch(line)
        if found:out[found.group(1)]=_unquote(found.group(2))
    return out


def check(name,raw):
    """-> (value, valid) of one option: the typed value of a valid raw string, else (default, False). Pure. Lua: check."""
    row=_ROWS.get(name)
    if row is None:return None,False
    _,kind,default,limits,_=row
    if not isinstance(raw,str):return default,False
    if kind=='bool':
        if raw in ('0','1'):return raw=='1',True
        return default,False
    if kind=='int':
        if re.fullmatch(r'[0-9]{1,6}',raw) is None:return default,False
        value=int(raw)
        if limits[0]<=value<=limits[1]:return value,True
        return default,False
    if raw in limits:return raw,True
    return default,False


def text(value):
    """The journal / uci form of a value ('0'/'1' for a bool). Lua: text."""
    if value is True:return '1'
    if value is False:return '0'
    return str(value)


def _path():
    return os.environ.get('HOMENSAI_LAB_CONFIG') or CONFIG


def reset():
    """Forget the cached read (tests; a caller that must see a change at once). Lua: reset."""
    _cache['at']=None;_cache['raw']=None


def raw():
    """{name: raw} of the section, read at most once per CACHE_SECONDS. A missing or unreadable file = {} (every default). Never raises."""
    now=time.monotonic()
    at=_cache['at']
    if at is not None and 0<=now-at<CACHE_SECONDS and isinstance(_cache['raw'],dict):return _cache['raw']
    try:
        with open(_path(),'r',encoding='utf8',errors='replace') as handle:data=handle.read(FILE_MAX+1)
        values=parse(data) if len(data)<=FILE_MAX else {}
    except OSError:values={}
    except Exception:values={}  # noqa: BLE001
    _cache['at']=now;_cache['raw']=values
    return values


def present():
    """True when the section 'lab' has any option (the stand). Never raises. Lua: present."""
    try:return bool(raw())
    except Exception:return False  # noqa: BLE001


def get(name):
    """The effective value of one switch (its default when unset or invalid). Never raises. Lua: get."""
    row=_ROWS.get(name)
    if row is None:return None
    try:return check(name,raw().get(name))[0] if name in raw() else row[2]
    except Exception:return row[2]  # noqa: BLE001


def is_default(name):
    row=_ROWS.get(name)
    return row is None or get(name)==row[2]


def lines(values=None):
    """The service-start journal: one LAB-SWITCH-ON line per valid option not at its default, one LAB-SWITCH-INVALID line per invalid
    or unknown option (no '=' or quotes: the Lua log filter keeps letters, digits, space and . , : ; - _ / ( )). Pure for values.
    Lua: lines."""
    values=raw() if values is None else values
    out=[]
    for name,_,default,_,hypothesis in SPEC:
        if name not in values:continue
        value,valid=check(name,values[name])
        if not valid:
            shown=re.sub(r'[^A-Za-z0-9._:/-]','?',values[name])[:24] or '(empty)'
            out.append('%s: %s %s ignored, default %s used (%s)'%(CODE_INVALID,name,shown,text(default),hypothesis))
        elif value!=default:
            out.append('%s: %s %s (default %s; %s)'%(CODE_ON,name,text(value),text(default),hypothesis))
    for name in sorted(values):
        if name not in _ROWS:
            out.append('%s: %s unknown option ignored'%(CODE_INVALID,re.sub(r'[^A-Za-z0-9_]','?',name)[:32]))
    return out


def log(line):
    """One system log line (tag homensai-vpn). Never raises. Lua: log."""
    try:subprocess.run(['logger','-t','homensai-vpn',str(line)[:400]],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=5,check=False)
    except Exception:pass  # noqa: BLE001


_action_at={}


def action(name,detail,every=None):
    """LAB-SWITCH-ACTION: a decision a non-default switch changed (one line). every: at most one line per `every` s for this name in
    this process (0 = once per process). Never raises. Lua: action."""
    try:
        if every is not None:
            now=time.monotonic();last=_action_at.get(name)
            if last is not None and (every==0 or 0<=now-last<every):return False
            _action_at[name]=now
        log('%s: %s %s: %s'%(CODE_ACTION,name,text(get(name)),detail))
        return True
    except Exception:return False  # noqa: BLE001


def journal():
    """The service-start lines, logged; -> the lines. Never raises."""
    reset()
    try:out=lines()
    except Exception:out=[]  # noqa: BLE001
    for line in out:log(line)
    return out


def main(argv):
    """`lab_switch.py journal` (init.d, every service start) | `lab_switch.py show` (every switch: name value default)."""
    if argv[:1]==['journal']:
        for line in journal():print(line)
        return 0
    if argv[:1]==['show']:
        reset()
        for name,_,default,_,hypothesis in SPEC:print('%s %s %s %s'%(name,text(get(name)),text(default),hypothesis.split(' ')[0]))
        return 0
    print('usage: lab_switch.py journal|show',file=sys.stderr)
    return 2


if __name__=='__main__':
    sys.exit(main(sys.argv[1:]))
