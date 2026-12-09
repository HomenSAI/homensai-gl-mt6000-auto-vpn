# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a12-65 F7: the owner option «Перезагрузка при зависании сети» (net_freeze_reboot, DEFAULT OFF - the owner has not been asked yet).

Python counterpart of lua/net_freeze.lua (shared cases router/tests/net_freeze_cases.json). Pure logic, no I/O.
H1 (docs/KNOWN-LIMITATIONS.md, «★ для разработчиков»): the whole router freezes (no ping, no SSH, no forwarding) while the kernel stays
alive - the GL mtkhnat driver (MT7981) blocks the shared events workqueue of CPU0 (entry_delete_by_mac) behind the WireGuard workers;
it ended with a self-reboot after 4.4-10 min or never. Our process cannot repair a kernel driver; the option only shortens the freeze:
kernel.hung_task_panic=1 and kernel.hung_task_timeout_secs=TIMEOUT, so a task blocked that long panics the kernel, and kernel.panic
(seconds before the reboot after a panic; 0 = never reboot) is set to REBOOT only when it is 0 (Nano X2: a panic without a reboot
would hang for ever). ~1.5-2 min instead of 4-10 min or a power cut. Option off: nothing is touched; turned off after on: the values
found before are written back (a reboot restores the kernel defaults anyway).
plan(enabled, current, saved) -> {'writes': [[key, value]], 'saved': the originals to keep or None, 'status': {...}}
  current: {'panic': '0' | .. | None, 'timeout': '120' | .. | None, 'reboot': '3' | .. | None} (None: the file is absent)
"""
import re

FILES={'panic':'/proc/sys/kernel/hung_task_panic','timeout':'/proc/sys/kernel/hung_task_timeout_secs','reboot':'/proc/sys/kernel/panic'}
TIMEOUT='60'
PANIC='1'
REBOOT='10'
ARMED='NET-FREEZE-REBOOT-ARMED'
UNSUPPORTED='NET-FREEZE-UNSUPPORTED'
KEYS=('panic','timeout','reboot')


def _value(v):
    if not isinstance(v,str):return None
    m=re.fullmatch(r'\s*([0-9]+)\s*',v)
    return m.group(1) if m and len(m.group(1))<=10 else None


def plan(enabled,current,saved):
    current=current if isinstance(current,dict) else {}
    cur={k:_value(current.get(k)) for k in KEYS}
    keep=None
    if isinstance(saved,dict) and all(_value(saved.get(k)) for k in KEYS):keep={k:_value(saved.get(k)) for k in KEYS}
    supported=all(cur[k] is not None for k in KEYS)
    code=None;want=None
    if enabled is True:
        if not supported:code=UNSUPPORTED
        else:
            if keep is None:keep=dict(cur)
            want={'panic':PANIC,'timeout':TIMEOUT,'reboot':cur['reboot'] if int(cur['reboot'])>0 else REBOOT};code=ARMED
    elif keep is not None:
        if supported:want=keep
        keep=None
    # Nano round 2 X2: arming writes hung_task_panic LAST (kernel.panic first), disarming writes it FIRST - a failed write in the
    # middle never leaves 'panic on a hung task' without a reboot; the caller rolls back what it wrote and retries next pass
    order=('reboot','timeout','panic') if enabled is True else ('panic','timeout','reboot')
    writes=[[k,want[k]] for k in order if want is not None and cur[k]!=want[k]]
    armed=enabled is True and supported
    return {'writes':writes,'saved':dict(keep) if keep is not None else None,
            'status':{'enabled':enabled is True,'supported':supported,'armed':armed,'code':code,'timeout':int(TIMEOUT) if armed else None}}
