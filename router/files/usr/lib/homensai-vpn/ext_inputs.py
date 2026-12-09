# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""The smallest bounded input hook of the G2 external-cause modules (a12-70): builds status.ext_inputs for the router-side
inputs that the monitor status does not carry yet. Lua twin: lua/ext_inputs.lua (shared cases router/tests/ext2_cases.json).

Wiring (framework / integrator, NOT done here): with ext_watch ON, once per EVERY s, status.ext_inputs = sample(io); otherwise
the last sample is kept (constant size). io = {read(path)->text|None, glob(pattern)->[path] (<= GLOB_MAX), run(name)->text|None}
with run names 'iwinfo_apcli' (iwinfo apcli0 info) and 'df_overlay' (df -k /overlay). Never raises; a missing piece = absent key.

Our processes are named in OURS (the cmdline contains 'homensai'); their VmRSS is ours_rss_kb, and the largest other process
(name + VmRSS) is foreign_top: E2 never blames our own growth on others."""
import re

EVERY=60;GLOB_MAX=256;OURS='homensai'


def _int(s):
    return int(s) if isinstance(s,str) and re.fullmatch(r'-?[0-9]{1,12}',s) else None


def parse_meminfo(text):
    if not isinstance(text,str):return None,None
    t=re.search(r'MemTotal:\s*([0-9]+)',text);a=re.search(r'MemAvailable:\s*([0-9]+)',text)
    return (int(t.group(1)) if t else None),(int(a.group(1)) if a else None)


def parse_rss(text):
    """(name, VmRSS kB) of a /proc/<pid>/status; kernel threads have no VmRSS."""
    if not isinstance(text,str):return None,None
    n=re.search(r'Name:\s*(\S+)',text);r=re.search(r'VmRSS:\s*([0-9]+)',text)
    return (n.group(1)[:32] if n else None),(int(r.group(1)) if r else None)


def parse_df(text):
    """(free kB, total kB) of the last line of `df -k <mount>`."""
    if not isinstance(text,str):return None,None
    lines=[x for x in text.strip().split('\n') if x.strip()]
    if len(lines)<2:return None,None
    f=lines[-1].split()
    if len(f)<4:return None,None
    total,avail=_int(f[1]),_int(f[3])
    return avail,total


def parse_thermal(texts):
    vals=[_int(x.strip()) for x in texts if isinstance(x,str)]
    vals=[v for v in vals if v is not None and 0<v<200000]
    return max(vals) if vals else None


def parse_iwinfo(text):
    """{up, signal, channel} of `iwinfo apcli0 info`; None when there is no such interface."""
    if not isinstance(text,str) or 'ESSID' not in text:return None
    sig=re.search(r'Signal:\s*(-?[0-9]+)\s*dBm',text);ch=re.search(r'Channel:\s*([0-9]+)',text)
    essid=re.search(r'ESSID:\s*(\S+)',text)
    up=bool(essid) and essid.group(1)!='unknown' and not re.search(r'Access Point:\s*00:00:00:00:00:00',text)
    return {'up':up,'signal':int(sig.group(1)) if sig and up else None,'channel':int(ch.group(1)) if ch else None}


BOOT_KINDS=('power-cut','reboot','crash','unknown')  # boot_cause.KINDS (boot-kind.json, written once per boot)


def parse_boot(boot_id,uptime,kind_text,now):
    """a12-71: boot {id, t, kind} of THIS boot from facts the product already has: the kernel boot_id, /proc/uptime (t = now -
    uptime) and boot_cause's RAM boot-kind.json; None without a valid boot_id. kind absent = 'unknown' is NOT assumed (key left out)."""
    bid=boot_id.strip() if isinstance(boot_id,str) else ''
    if not re.fullmatch(r'[0-9a-f-]{8,36}',bid):return None
    out={'id':bid}
    up=re.match(r'\s*([0-9]{1,10})(?:\.[0-9]+)?\s',uptime) if isinstance(uptime,str) else None
    if up and isinstance(now,int) and now>=int(up.group(1)):out['t']=now-int(up.group(1))
    m=re.search(r'"kind"\s*:\s*"([a-z-]{1,16})"',kind_text) if isinstance(kind_text,str) else None
    if m and m.group(1) in BOOT_KINDS:out['kind']=m.group(1)
    return out


def sample(io):
    out={}
    def safe(fn,*a):
        try:return fn(*a)
        except Exception:return None
    total,avail=parse_meminfo(safe(io['read'],'/proc/meminfo'))
    if total is not None and avail is not None:
        out['mem_total_kb']=total;out['mem_avail_kb']=avail
        ours=0;top=(None,-1)
        for path in (safe(io['glob'],'/proc/[0-9]*/status') or [])[:GLOB_MAX]:
            name,rss=parse_rss(safe(io['read'],path))
            if rss is None:continue
            cmd=safe(io['read'],path[:-len('status')]+'cmdline') or ''
            if OURS in cmd:ours+=rss
            elif rss>top[1]:top=(name,rss)
        out['ours_rss_kb']=ours
        if top[0] is not None:out['foreign_top']=top[0];out['foreign_top_kb']=top[1]
    free,ftotal=parse_df(safe(io['run'],'df_overlay'))
    if free is not None and ftotal:out['overlay_free_kb']=free;out['overlay_total_kb']=ftotal
    mc=parse_thermal([safe(io['read'],p) for p in (safe(io['glob'],'/sys/class/thermal/thermal_zone*/temp') or [])[:8]])
    if mc is not None:out['thermal_mc']=mc
    ap=parse_iwinfo(safe(io['run'],'iwinfo_apcli'))
    if ap is not None:out['apcli']=ap
    # a12-71: boot {id, t, kind} only when the caller gives the runtime directory and the clock (the monitor hook does)
    if isinstance(io.get('runtime'),str) and callable(io.get('now')):
        now=safe(io['now']);now=int(now) if isinstance(now,(int,float)) else None
        boot=parse_boot(safe(io['read'],'/proc/sys/kernel/random/boot_id'),safe(io['read'],'/proc/uptime'),
                        safe(io['read'],io['runtime']+'/boot-kind.json'),now)
        if boot is not None:out['boot']=boot
    return out
