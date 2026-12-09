# HomenS.AI Auto VPN · © 2026 Serhii Khomenko · https://homensai.com/ · https://github.com/HomenSAI
"""a12-70 A70-HANG A: the events-workqueue canary of the owner option net_freeze_reboot (DEFAULT OFF) on a kernel without
kernel.hung_task_panic (MT3000). Pure logic, no I/O. Lua twin: lua/net_canary.lua (shared cases router/tests/net_canary_cases.json).

Every EVERY s a short child writes /proc/sys/vm/stat_refresh (refresh_vm_stats on every CPU through the shared events workqueue,
waited for). A child that has not come back after STUCK s means the events queue of a CPU is stuck (H1: mtkhnat entry_delete_by_mac):
the evidence record goes to flash and the router reboots (sysrq s, b) - about 2 min instead of 4-21 min. Never in the first BOOT_GRACE s
of uptime, never twice within LOOP_GUARD s of wall time (held and named).
a12-70 NANO-A: the child writes its own pid first (PID); a running child whose process is gone (alive False: killed, OOM, a service
restart) is lost, not stuck - it is spawned again, never a reboot (a child blocked in the stat_refresh write is in D state and stays in
/proc). The loop guard also holds when the wall clock is BEHIND the last canary reboot (MT3000 has no RTC: after the sysrq reboot the
clock restarts from sysfixtime until NTP syncs), so an unsynced clock can never turn the guard off."""
import math

EVERY=30;STUCK=90;BOOT_GRACE=300;LOOP_GUARD=1800
MAX_PER_HOUR=2;HOUR=3600;HISTORY=4  # a12-70 NETWD: the shared boot-loop guard of both reboot paths (canary and TX hang)
BOOT_ID='/proc/sys/kernel/random/boot_id'
TRIGGER='/proc/sys/vm/stat_refresh'
START='net-canary.start';DONE='net-canary.done';PID='net-canary.pid'
RECORD='net-canary-reboot.json'
ARMED='NET-FREEZE-CANARY-ARMED';REBOOT='NET-FREEZE-CANARY-REBOOT';REBOOTED='NET-FREEZE-CANARY-REBOOTED';HELD='NET-FREEZE-CANARY-HELD'
REBOOT_SCRIPT='echo s > /proc/sysrq-trigger; sleep 3; echo b > /proc/sysrq-trigger; sleep 5; reboot -f'


def _finite(x):
    return type(x) in (int,float) and not isinstance(x,bool) and math.isfinite(x)


def decide(s):
    """{enabled,supported,uptime,started,done,alive,last_reboot,wall} -> {action,stuck,code}; action off|unsupported|spawn|wait|reboot|held.
    alive: True/False when the child's pid was read (False = its process is gone), absent/None when unknown (old behaviour)."""
    s=s if isinstance(s,dict) else {}
    if s.get('enabled') is not True:return {'action':'off','stuck':None,'code':None}
    if s.get('supported') is not True:return {'action':'unsupported','stuck':None,'code':None}
    up=s.get('uptime')
    if not _finite(up) or up<0:return {'action':'wait','stuck':None,'code':None}
    started=s.get('started') if _finite(s.get('started')) else None
    done=s.get('done') if _finite(s.get('done')) else None
    if started is not None and started>up:started=None  # a stamp of an earlier boot
    running=started is not None and (done is None or done<started)
    if running and s.get('alive') is False:return {'action':'spawn','stuck':None,'code':None}  # a lost child, not a stuck queue
    if running:
        stuck=up-started
        if stuck<STUCK or up<BOOT_GRACE:return {'action':'wait','stuck':stuck,'code':None}
        if guard_held(s):return {'action':'held','stuck':stuck,'code':HELD}  # NETWD/M7: the shared boot-loop guard
        return {'action':'reboot','stuck':stuck,'code':REBOOT}
    if started is None or up-started>=EVERY:return {'action':'spawn','stuck':None,'code':None}
    return {'action':'wait','stuck':None,'code':None}


def child_script(start_path,done_path,pid_path=None):
    """the child's pid first (field 4 of cut's /proc/self/stat = the shell that then blocks in the write), then its uptime stamps"""
    head="cut -d' ' -f4 /proc/self/stat > '%s'; "%pid_path if pid_path else ''
    return head+"cut -d' ' -f1 /proc/uptime > '%s'; echo 1 > %s; cut -d' ' -f1 /proc/uptime > '%s'"%(start_path,TRIGGER,done_path)


def parse_pid(text):
    if not isinstance(text,str):return None
    import re
    m=re.fullmatch(r'\s*([1-9][0-9]{0,9})\s*',text)
    return int(m.group(1)) if m else None


def parse_stamp(text):
    if not isinstance(text,str):return None
    import re
    m=re.fullmatch(r'\s*([0-9]+\.?[0-9]*)\s*',text)
    if not m:return None
    v=float(m.group(1))
    return v if math.isfinite(v) else None


# a12-70 NETWD (Codex M7): the boot-loop guard shared by the canary and the TX-hang path. Every reboot of either path is kept in
# the record as {wall, uptime, boot} (the last HISTORY). The time elapsed since a reboot is the monotonic difference when it was
# written in THIS boot (same boot ID); for an earlier boot it is at least the current uptime (the reboot came before this boot
# started), and the wall difference only when that is larger - a router without an RTC whose clock restarted behind the record
# (sysfixtime until NTP) is therefore never held for ever: after LOOP_GUARD s of uptime the guard opens, whatever the clock says.
def elapsed(entry,now):
    """entry {wall,uptime,boot}, now {wall,uptime,boot} -> the lower bound of the seconds since that reboot, or None (no uptime)"""
    entry=entry if isinstance(entry,dict) else {};now=now if isinstance(now,dict) else {}
    up=now.get('uptime')
    if not _finite(up):return None
    boot,eboot=now.get('boot'),entry.get('boot')
    if isinstance(boot,str) and boot and boot==eboot and _finite(entry.get('uptime')):return max(0.0,up-entry['uptime'])
    if _finite(now.get('wall')) and _finite(entry.get('wall')):return max(now['wall']-entry['wall'],up)
    return up


def history(row):
    """the reboot entries of a record (a record of the old format: its time/uptime as one entry of an unknown boot)"""
    if not isinstance(row,dict):return []
    rows=row.get('history')
    out=[e for e in rows if isinstance(e,dict) and _finite(e.get('wall'))] if isinstance(rows,list) else []
    if not out and _finite(row.get('time')):out=[{'wall':row['time'],'uptime':row.get('uptime') if _finite(row.get('uptime')) else None,'boot':None}]
    return out[-HISTORY:]


def guard_held(s):
    """s: {history:[entries], uptime, wall, boot} or the old {last_reboot, wall, uptime} -> True: no reboot now (boot loop guard):
    a reboot less than LOOP_GUARD s ago, or MAX_PER_HOUR reboots within the last HOUR"""
    s=s if isinstance(s,dict) else {}
    loop=s['loop_guard'] if _finite(s.get('loop_guard')) and s['loop_guard']>0 else LOOP_GUARD  # a12-72d: the KMEM path has its own limits
    per_hour=s['max_per_hour'] if _finite(s.get('max_per_hour')) and s['max_per_hour']>0 else MAX_PER_HOUR
    rows=s.get('history') if isinstance(s.get('history'),list) else None
    if rows is None:rows=[{'wall':s['last_reboot'],'uptime':None,'boot':None}] if _finite(s.get('last_reboot')) else []
    now={'wall':s.get('wall'),'uptime':s.get('uptime'),'boot':s.get('boot')}
    spans=[elapsed(e,now) for e in rows]
    if any(x is None for x in spans):return True  # no uptime: never a reboot on a guess
    return any(x<loop for x in spans) or sum(1 for x in spans if x<HOUR)>=per_hour


def remember(row,now):
    """the reboot history after a reboot now (bounded to HISTORY)"""
    rows=history(row)+[{'wall':now.get('wall'),'uptime':now.get('uptime'),'boot':now.get('boot') or None}]
    return rows[-HISTORY:]


# a12-70 NETWD (the internal design notes §1, §7 P1): the MediaTek frame engine TX hang. The kernel logs
# «mtk_soc_eth ... eth0: transmit timed out» every ~5 s and «No need to do FE reset !», the network path (LAN, WAN, tunnels) is dead,
# conntrack is frozen, user space keeps running (the hardware watchdog never fires) - 10-21 min or a power cut. The signal: a NEW
# kernel line «ethN: transmit timed out» (N 0/1), or eth0 TX packets AND the conntrack count unchanged for FROZEN s while the link
# carrier is up, a default route exists and LAN clients are present. WAN simply down (no carrier or no default route) never fires.
TX_IFACE='eth0';FROZEN=60;REBOOT_WAIT=10
TXHANG='NET-FREEZE-TXHANG-REBOOT'
# a12-71 OP-M1 (Opus review 22.11): the record of a reboot could not be written (flash full / read-only) - no reboot, the loop guard has
# no memory without it (VPN-SYS-078)
RECORD_FAILED='NET-FREEZE-RECORD-FAILED'
# a12-71 OPA-2b: the watch reads eth0 TX counters. That is the right interface only where the MediaTek frame engine hang was observed
# (MT3000, board glinet,mt3000-snand: the WAN port is eth0). On the MT6000 eth0 is the DSA master of the wired LAN ports (WAN and
# Wi-Fi do not go through it): there the counters say nothing, so the watch is off with the honest code (VPN-SYS-079)
NOT_FOR_DEVICE='NET-FREEZE-TXHANG-NOT-FOR-THIS-DEVICE'
TX_BOARDS=('glinet,mt3000-snand',)
BOARD_FILE='/tmp/sysinfo/board_name'
# a12-71 OPA-2a (Opus review 22.11): ONE kernel line «transmit timed out» is no proof (a link pause or a PHY renegotiation may log one
# and the queue lives on). The reboot needs the line to REPEAT in a later pass at least CONFIRM s after the first one and eth0 TX
# packets not to have grown since: a real hang logs every ~5 s and sends nothing. Option net_freeze_confirm_s (0..CONFIRM_MAX, default
# CONFIRM_S); 0 = the old behaviour (the first new line is enough). A candidate without a new line for CONFIRM_WINDOW s is forgotten.
CONFIRM_S=15;CONFIRM_MAX=120;CONFIRM_WINDOW=60
# a12-71 Nano X1 (nano-review-wt-a1270): 20 s of unchanged counters is no hang - a quiet router sends a WireGuard keepalive only every
# 25 s. FROZEN is now 60 s (option net_freeze_frozen_s, 20..FROZEN_MAX) AND the counters must have been ALIVE before: eth0 TX packets
# changed at least ACTIVE_MIN times within an ACTIVE_WINDOW s span that ended where the freeze began (the monitor's own probes alone
# move the counter every pass on a healthy router). A router whose counters never moved is not «frozen», it is idle.
FROZEN_MAX=600;ACTIVE_MIN=3;ACTIVE_WINDOW=300


def tx_supported(board_text):
    """/tmp/sysinfo/board_name -> True only on a board where the eth0 TX counters mean the WAN path (a12-71 OPA-2b)"""
    if not isinstance(board_text,str):return False
    parts=board_text.split()
    return len(parts)==1 and parts[0] in TX_BOARDS


def frozen_s(value):
    """the option net_freeze_frozen_s as a whole number 20..FROZEN_MAX (a string from uci too), else FROZEN"""
    if isinstance(value,str) and value.isascii() and value.isdigit():value=int(value)
    if _finite(value) and value==int(value) and 20<=value<=FROZEN_MAX:return int(value)
    return FROZEN


def confirm_s(value):
    """the option net_freeze_confirm_s as a whole number 0..CONFIRM_MAX (a string from uci too), else CONFIRM_S"""
    if isinstance(value,str) and value.isascii() and value.isdigit():value=int(value)
    if _finite(value) and value==int(value) and 0<=value<=CONFIRM_MAX:return int(value)
    return CONFIRM_S
TXHANG_DIR='net-txhang-evidence'
KMSG_COMMAND="dmesg 2>/dev/null | grep -F 'transmit timed out' | tail -n 8"


def parse_tx_timeout(text,last):
    """the kernel lines of KMSG_COMMAND, the last seen kernel stamp (None: first read) -> (iface of a NEW line or None, the new stamp).
    The first read only takes the baseline (an old line of this boot never fires)."""
    import re
    top=last if _finite(last) else None
    hit=None
    for line in (text if isinstance(text,str) else '').splitlines()[-64:]:
        m=re.match(r'\s*\[\s*([0-9]+\.[0-9]+)\]',line)
        i=re.search(r'(?<![0-9A-Za-z_])(eth[01]): transmit timed out',line)
        if not m or not i:continue
        ts=float(m.group(1))
        if _finite(last) and ts>last:hit=i.group(1)
        if top is None or ts>top:top=ts
    return hit,(top if top is not None else 0.0)


def has_default_route(text):
    """/proc/net/route -> a default route (destination and mask 0) exists"""
    for line in (text if isinstance(text,str) else '').splitlines()[1:]:
        f=line.split()
        if len(f)>=8 and f[1]=='00000000' and f[7]=='00000000':return True
    return False


def lan_clients(text):
    """/proc/net/arp -> the complete neighbours (flags 0x2) on br-lan"""
    n=0
    for line in (text if isinstance(text,str) else '').splitlines()[1:]:
        f=line.split()
        if len(f)>=6 and f[2]=='0x2' and f[5].startswith('br-lan'):n+=1
    return n


def decide_tx(s,mem):
    """s {enabled,tx_supported,uptime,carrier,route,clients,tx,ct,kmsg,held,confirm,frozen_s}, mem {tx,ct,since,mv_n,mv_t0,k_since,k_last,k_tx,k_n}
    -> (decision {action,reason,frozen,code,pending}, new mem). action off|unsupported|down|watch|wait|reboot|held; wait = inside
    BOOT_GRACE; pending = a kernel line waits for its confirmation (CONFIRM_S)."""
    s=s if isinstance(s,dict) else {};mem=mem if isinstance(mem,dict) else {}
    none={'tx':None,'ct':None,'since':None}
    if s.get('enabled') is not True:return {'action':'off','reason':None,'frozen':None,'code':None},none
    if s.get('tx_supported') is False:return {'action':'unsupported','reason':None,'frozen':None,'code':NOT_FOR_DEVICE},none
    up=s.get('uptime')
    if s.get('carrier') is not True or s.get('route') is not True or not _finite(up):
        return {'action':'down','reason':None,'frozen':None,'code':None},none  # WAN simply down: never a reboot
    tx,ct=s.get('tx'),s.get('ct')
    frozen=None;new=dict(none)
    clients=s.get('clients')
    # the span of TX movement before the freeze (Nano X1): mv_n changes of the TX counter, the first one at mv_t0 (all within ACTIVE_WINDOW)
    mv_n,mv_t0=mem.get('mv_n'),mem.get('mv_t0')
    if not (_finite(mv_n) and _finite(mv_t0)) or mv_t0>up:mv_n,mv_t0=0,None
    if _finite(tx) and _finite(ct) and _finite(clients) and clients>0:
        if mem.get('tx')==tx and mem.get('ct')==ct and _finite(mem.get('since')) and mem['since']<=up:
            new={'tx':mem['tx'],'ct':mem['ct'],'since':mem['since']};frozen=up-mem['since']
        else:
            new={'tx':tx,'ct':ct,'since':up}
            if _finite(mem.get('tx')) and mem['tx']!=tx:  # the TX counter moved since the last pass: the path was alive
                if mv_t0 is None or up-mv_t0>ACTIVE_WINDOW:mv_n,mv_t0=1,up
                else:mv_n+=1
        new.update(mv_n=mv_n,mv_t0=mv_t0)
    # the kernel line candidate (a12-71 OPA-2a)
    confirm=confirm_s(s.get('confirm',CONFIRM_S))
    k_since,k_last,k_tx,k_n=mem.get('k_since'),mem.get('k_last'),mem.get('k_tx'),mem.get('k_n')
    if not (_finite(k_since) and _finite(k_last) and _finite(k_n)) or k_since>up or k_last>up or up-k_last>CONFIRM_WINDOW:
        k_since=k_last=k_tx=k_n=None
    kmsg=s.get('kmsg')
    line=isinstance(kmsg,str) and kmsg!=''
    kmsg_ok=False
    if line:
        if k_since is None:k_since=k_last=up;k_tx=tx if _finite(tx) else None;k_n=1
        else:k_last=up;k_n+=1
        if confirm<=0:kmsg_ok=True
        else:
            grown=_finite(k_tx) and _finite(tx) and tx>k_tx
            kmsg_ok=k_n>=2 and up-k_since>=confirm and not grown
    if k_since is not None:new.update(k_since=k_since,k_last=k_last,k_tx=k_tx,k_n=k_n)
    pending=bool(line and not kmsg_ok)
    alive_before=mv_n>=ACTIVE_MIN
    reason='kmsg' if kmsg_ok else ('frozen' if frozen is not None and frozen>=frozen_s(s.get('frozen_s',FROZEN)) and alive_before else None)
    if reason is None:return {'action':'watch','reason':None,'frozen':frozen,'code':None,'pending':pending},new
    if up<BOOT_GRACE:return {'action':'wait','reason':reason,'frozen':frozen,'code':None},new
    if s.get('held') is True:return {'action':'held','reason':reason,'frozen':frozen,'code':HELD},new
    return {'action':'reboot','reason':reason,'frozen':frozen,'code':TXHANG},new


def txhang_script(directory):
    """the evidence (bounded: dmesg tail 64 KiB, meminfo 16 KiB, tc -s qdisc 32 KiB, the previous set kept as .1) on flash, then
    reboot -f; if the box is still up after REBOOT_WAIT s, sysrq b. tc runs in the background (rtnl may be held in the hang)."""
    d="'%s'"%directory;old="'%s.1'"%directory
    return ("rm -rf %s; [ -d %s ] && mv %s %s; mkdir -p %s; dmesg 2>/dev/null | tail -n 400 | head -c 65536 > %s/dmesg.txt; "
            "head -c 16384 /proc/meminfo > %s/meminfo.txt; ( tc -s qdisc 2>&1 | head -c 32768 > %s/tc.txt ) & p=$!; sleep 3; "
            "kill $p 2>/dev/null; sync; reboot -f & sleep %d; echo b > /proc/sysrq-trigger")%(old,d,d,old,d,d,d,d,REBOOT_WAIT)


# a12-71 (owner 22.11, hang-2037/REPORT.ru.md; Lua twin: net_canary.lua decide_kmem): the KERNEL MEMORY PRESSURE hang. 22.11 20:37 (and the
# long tail of 15:50): the GL MediaTek WiFi driver (mt_wifi MCU assert, ApCli reconnect) fails, then the kernel's UNRECLAIMABLE slab grows
# ~1 MB/s (SUnreclaim 49 -> 102 MB), MemAvailable falls below 30 MB, the OOM killer works, the load goes to 44 - and conntrack is NOT
# frozen, no «transmit timed out» line: the TX watch above does not see it. The cause is the kernel / the driver of GL (the product is
# the victim); the signal is the pressure itself: MemAvailable below KMEM_MA_MB AND (load1 at or above KMEM_LOAD OR SUnreclaim grew
# KMEM_SU_GROW_MB within 60 s or stands at KMEM_SU_MB), all of it held for KMEM_HOLD_S (an episode: pressure passes closer than KMEM_GAP s
# belong together, so a killed process that frees memory for a moment does not restart the count). The thresholds are options (all
# net_freeze_kmem_*; net_freeze_kmem = 0 turns the signal off); the defaults sit well away from the stand's normal life (MemAvailable
# never below 44 MB, load at most 7.8 with MemAvailable above 47 MB, SUnreclaim 47-49 MB). Same boot-loop guard as the other signals.
KMEM='NET-FREEZE-KMEM-REBOOT'
KMEM_DIR='net-kmem-evidence'
KMEM_GAP=45;KMEM_RING=120;KMEM_SU_WINDOW=60
# a12-72 (hang-1725, owner 23.11): the HARD slab signal, independent of MemAvailable. After the OOM killer has freed process memory
# MemAvailable climbs back above KMEM_MA_MB (45-62 MB) while SUnreclaim stands at 102 MB and the load at 40: the ma branch never fires.
# a12-72b (hang-2123, owner 23.11 21:37): SUnreclaim stuck at 79.7 MB (under the 90 MB mark) and the growth branch held 25 s of 30. Four su branches,
# each its own episode (pressure passes closer than KMEM_GAP s belong together), all independent of the load:
#   h su_hard   SUnreclaim >= high mark (su_mb, 90 MB)                                  held 30 s
#   g su_grow   growth >= su_grow_mb (20 MB) within 60 s AND SUnreclaim >= floor (65 MB) held 20 s  (was 30)
#   l su_ma     SUnreclaim >= floor (65 MB) AND MemAvailable < ma_mb (40 MB)           held 30 s
#   m su_mid    SUnreclaim >= mid mark (70 MB)                                          held 60 s
# The marks follow the option su_mb (MT6000: measure the normal first, then raise it): floor = max(65, su_mb - 25) MB, mid = floor + 5, high = max(su_mb, floor).
# pressure = (mem_low and (load_hi or su_sig)) or any su branch. The normal day (SUnreclaim 47-50 MB) never reaches the floor.
# a12-72d (hang 01:48, owner night 24.11): the boot-loop limit of the KMEM path (the monitor twin and the ash guard) is NOT the 30 min of the canary:
# not more often than once in KMEM_LOOP_GUARD s and at most KMEM_MAX_PER_HOUR in an hour of wall time; the first BOOT_GRACE s after the boot stay free
KMEM_LOOP_GUARD=600;KMEM_MAX_PER_HOUR=4
KMEM_SU_FLOOR_MB=65;KMEM_HOLD_SU_S=30;KMEM_HOLD_GROW_S=20;KMEM_HOLD_LOW_S=30;KMEM_HOLD_MID_S=60;KMEM_MARK_FLOOR=25;KMEM_MARK_MID=5
KMEM_BRANCHES=(('h','su_hard',KMEM_HOLD_SU_S),('g','su_grow',KMEM_HOLD_GROW_S),('l','su_ma',KMEM_HOLD_LOW_S),('m','su_mid',KMEM_HOLD_MID_S))
# the episode survives a monitor respawn: a RAM file (uptime stamps of this boot), ignored when stale
KMEM_EPISODE_FILE='/tmp/hv-kmem-episode';KMEM_EPISODE_STALE=120
# the independent ash guard (usr/sbin/homensai-vpn-kmemwatch): its record on flash after the reboot is named once by the monitor
KMEM_ASH='NET-FREEZE-KMEM-ASH-REBOOT';KMEM_ASH_RECORD='net-kmem-ash-record'
# the monitor is not the first OOM victim (the kernel kills the biggest score first; its children inherit the value): written at the start
OOM_SCORE_ADJ=-900;OOM_SCORE_FILE='/proc/self/oom_score_adj'
KMEM_DEFAULTS={'ma_mb':40,'load':8,'su_grow_mb':20,'su_mb':90,'hold_s':60}
KMEM_RANGES={'ma_mb':(10,200),'load':(2,200),'su_grow_mb':(5,200),'su_mb':(50,400),'hold_s':(30,600)}
KMEM_KEYS=('ma_mb','load','su_grow_mb','su_mb','hold_s')


def _whole(v,lo,hi):
    if isinstance(v,str) and v.isascii() and v.isdigit():v=int(v)
    return int(v) if _finite(v) and v==int(v) and lo<=v<=hi else None


def kmem_opts(raw):
    """the settings dict (keys net_freeze_kmem_<name>, numbers or numeric strings) -> the whole numbers in range, else the default"""
    raw=raw if isinstance(raw,dict) else {}
    out={}
    for k in KMEM_KEYS:
        v=_whole(raw.get('net_freeze_kmem_'+k),*KMEM_RANGES[k])
        out[k]=KMEM_DEFAULTS[k] if v is None else v
    return out


def parse_meminfo(text):
    """/proc/meminfo -> (MemAvailable kB, SUnreclaim kB), None when absent"""
    import re
    text=text if isinstance(text,str) else ''
    a=re.search(r'MemAvailable:\s*(\d+)',text);b=re.search(r'SUnreclaim:\s*(\d+)',text)
    return (int(a.group(1)) if a else None),(int(b.group(1)) if b else None)


def parse_loadavg(text):
    """/proc/loadavg -> the 1 minute load"""
    import re
    m=re.match(r'\s*(\d+\.?\d*)',text if isinstance(text,str) else '')
    return float(m.group(1)) if m else None


def _episode(active,since,last,up):
    """one episode: pressure passes closer than KMEM_GAP s belong together -> (since,last)"""
    if active:
        if since is None or up-last>KMEM_GAP:since=up
        return since,up
    if since is not None and up-last>KMEM_GAP:return None,None
    return since,last


def _pair(a,b,up):
    return (a,b) if _finite(a) and _finite(b) and a<=b<=up else (None,None)


def kmem_marks(o):
    """the options -> (floor, mid, high) in MB: floor = max(65, su_mb - 25), mid = floor + 5, high = max(su_mb, floor)"""
    floor=max(KMEM_SU_FLOOR_MB,o['su_mb']-KMEM_MARK_FLOOR)
    return floor,floor+KMEM_MARK_MID,max(o['su_mb'],floor)


def episode_encode(mem):
    """mem {since,last,hsince,hlast,gsince,glast,lsince,llast,msince,mlast,ring} -> one text line for KMEM_EPISODE_FILE ('-' = none; ring t:su,t:su)"""
    mem=mem if isinstance(mem,dict) else {}
    f=lambda v:'%.2f'%v if _finite(v) else '-'
    ring=','.join('%.2f:%d'%(e[0],e[1]) for e in (mem.get('ring') or []) if isinstance(e,(list,tuple)) and len(e)==2 and _finite(e[0]) and _finite(e[1]))
    keys=('since','last','hsince','hlast','gsince','glast','lsince','llast','msince','mlast')
    return '2 %s %s\n'%(' '.join(f(mem.get(k)) for k in keys),ring or '-')


def episode_decode(text,up):
    """the file text -> mem, or None: unreadable, or the newest stamp is older than KMEM_EPISODE_STALE s (or from the future: another boot)"""
    if not isinstance(text,str) or not _finite(up):return None
    w=text.split()
    if len(w)!=12 or w[0]!='2':return None
    def num(x):
        try:v=float(x)
        except ValueError:return None
        return v if math.isfinite(v) else None
    vals=[None if x=='-' else num(x) for x in w[1:11]]
    ring=[]
    if w[11]!='-':
        for part in w[11].split(','):
            t,_,v=part.partition(':')
            t,v=num(t),num(v)
            if t is not None and v is not None:ring.append([t,v])
    out={'ring':[e for e in ring if e[0]<=up]}
    lasts=[]
    for i,pre in enumerate(('','h','g','l','m')):
        a,b=_pair(vals[2*i],vals[2*i+1],up)
        out[pre+'since'],out[pre+'last']=a,b
        if b is not None:lasts.append(b)
    stamps=lasts+[e[0] for e in out['ring']]
    if not stamps or up-max(stamps)>KMEM_EPISODE_STALE:return None
    return out


def decide_kmem(s,mem):
    """s {enabled,uptime,ma_kb,load,su_kb,held,opts}, mem {since,last,hsince,hlast,gsince,glast,lsince,llast,msince,mlast,ring:[[t,su],...]}
    -> (decision {action,reason,since,code}, new mem). action off|watch|wait|reboot|held (wait = inside BOOT_GRACE). Episodes: the ma branch
    (held hold_s) and the su branches of KMEM_BRANCHES; reason su_hard | su_grow | su_ma | su_mid | su | load"""
    s=s if isinstance(s,dict) else {};mem=mem if isinstance(mem,dict) else {}
    if s.get('enabled') is not True:return {'action':'off','reason':None,'since':None,'code':None},{}
    up=s.get('uptime')
    if not _finite(up):return {'action':'watch','reason':None,'since':None,'code':None},{}
    o=dict(KMEM_DEFAULTS)
    given=s.get('opts') if isinstance(s.get('opts'),dict) else {}
    for k in KMEM_KEYS:  # the short names (the cases) or the settings keys
        v=_whole(given.get(k,given.get('net_freeze_kmem_'+k)),*KMEM_RANGES[k])
        if v is not None:o[k]=v
    ring=[[e[0],e[1]] for e in (mem.get('ring') or []) if isinstance(e,(list,tuple)) and len(e)==2 and _finite(e[0]) and _finite(e[1])
          and e[0]<up and up-e[0]<=KMEM_RING]
    mem_low=_finite(s.get('ma_kb')) and s['ma_kb']<o['ma_mb']*1024
    load_hi=_finite(s.get('load')) and s['load']>=o['load']
    su=s.get('su_kb') if _finite(s.get('su_kb')) else None
    su_sig=False
    active={'h':False,'g':False,'l':False,'m':False}
    if su is not None:
        floor,mid,high=kmem_marks(o)
        low=min([e[1] for e in ring if up-e[0]<=KMEM_SU_WINDOW],default=None)
        grow=low is not None and su-low>=o['su_grow_mb']*1024
        su_sig=su>=o['su_mb']*1024 or grow
        active['h']=su>=high*1024
        active['g']=bool(grow and su>=floor*1024)
        active['l']=bool(mem_low and su>=floor*1024)
        active['m']=su>=mid*1024
        ring.append([up,su])
    since,last=_pair(mem.get('since'),mem.get('last'),up)
    pressure=bool(mem_low and (load_hi or su_sig))
    since,last=_episode(pressure,since,last,up)
    new={'since':since,'last':last,'ring':ring}
    fired=None;first=None
    for key,reason,hold in KMEM_BRANCHES:
        a,b=_pair(mem.get(key+'since'),mem.get(key+'last'),up)
        a,b=_episode(active[key],a,b,up)
        new[key+'since'],new[key+'last']=a,b
        if active[key]:
            if first is None:first=(reason,a)
            if fired is None and a is not None and up-a>=hold:fired=(reason,a)
    ma_ok=bool(pressure and since is not None and up-since>=o['hold_s'])
    ma_reason='su' if su_sig else 'load'
    if fired:reason,sn=fired
    elif ma_ok or pressure:reason,sn=ma_reason,since
    elif first:reason,sn=first
    else:reason,sn=None,since
    if not (fired or ma_ok):return {'action':'watch','reason':reason,'since':sn,'code':None},new
    if not fired:reason,sn=ma_reason,since
    if up<BOOT_GRACE:return {'action':'wait','reason':reason,'since':sn,'code':None},new
    if s.get('held') is True:return {'action':'held','reason':reason,'since':sn,'code':HELD},new
    return {'action':'reboot','reason':reason,'since':sn,'code':KMEM},new
