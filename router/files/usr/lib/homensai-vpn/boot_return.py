# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""boot_return.py: the countdown «Auto is returning: ~N s» after a power-on or reboot with the owner's Auto on (a12-54, U1).

The router measures by itself how long Auto took to come back: once per boot, when the controller first reaches OBSERVING within
WINDOW s of the power-on, the uptime is appended to PERSIST/boot-return.json {"durations": [...]} (the newest KEEP). The estimate is
the median of those (DEFAULT when there are none). status.boot_return (agent.status_reply; Lua: monitor.page_fields) carries
{est, uptime, left, longer, stage, ru, en} while Auto is coming back, else null; the page only shows the two texts. Past the
estimate the text says «longer than usual» (never a negative number).

The stage is read from fields that already exist (no controller change): GL-SETTLING = GL is still building its route policy (own
carry on) -> 'gl'; another GL-* reason or blocker -> 'routes'; any other non-working controller state -> 'channels'; no controller
state yet -> 'gl' (GL.iNet is still starting). Observation only: nothing here decides anything. Lua twin: lua/boot_return.lua
(same cases: tests/boot_return_cases.json)."""
import math

FILE='boot-return.json'
SEEN='boot-return-seen.json'
SHOWN='boot-return-shown.json'   # RAM marker: the countdown was on early in this boot (Auto was requested on from the start)
EARLY=150             # s of uptime: only a countdown shown by then makes the first OBSERVING a boot return (not an owner's later Start)
OWNER=('ROLLBACK-GIVEN-UP',)   # a blocker only the owner's Start ends: Auto does not come back by itself, so no countdown
DEFAULT=200
KEEP=10
WINDOW=900            # s of uptime: the countdown is shown, and a duration is recorded, only inside the boot window
WORKING=('OBSERVING','COMMITTED','DEGRADED-ON-RESERVE')
STAGES={'gl':('ждём, пока GL.iNet закончит свой запуск','waiting for GL.iNet to finish its start'),
        'routes':('проверяем маршруты GL','checking the GL routes'),
        'channels':('проверяем оба канала','checking both channels')}
HELP=('Справка: «После включения интернет есть, а Auto возвращается ~3 минуты»','Help: "Internet is back after power-on but Auto takes ~3 minutes"')


def _int(value):
    return isinstance(value,(int,float)) and not isinstance(value,bool) and math.isfinite(value) and value==int(value)


def clean(raw):
    """The recorded durations of a file body: whole seconds 1..WINDOW, the newest KEEP; anything else is dropped."""
    rows=raw.get('durations') if isinstance(raw,dict) else None
    rows=[int(x) for x in rows if _int(x) and 1<=x<=WINDOW] if isinstance(rows,list) else []
    return rows[-KEEP:]


def estimate(durations):
    """Median of the last KEEP durations (the mean of the two middle ones, rounded down, for an even count); DEFAULT without any."""
    rows=sorted(clean({'durations':durations}))
    if not rows:return DEFAULT
    middle=len(rows)//2
    return rows[middle] if len(rows)%2 else (rows[middle-1]+rows[middle])//2


def stage(native,fast_boot,auto):
    """'gl' | 'routes' | 'channels' while the owner's Auto is coming back, else None."""
    if not isinstance(auto,dict) or auto.get('requested')!='on':return None
    native=native if isinstance(native,dict) else {}
    state=native.get('state')
    if state in WORKING:return None
    blockers=native.get('blockers') if isinstance(native.get('blockers'),list) else []
    codes=[c for c in [native.get('reason')]+blockers if isinstance(c,str)]
    if any(c in OWNER for c in codes):return None
    if 'GL-SETTLING' in codes:return 'gl'
    if any(c.startswith('GL-') for c in codes):return 'routes'
    if not isinstance(state,str) or state=='SERVICE-STOPPED':return 'gl'
    return 'channels'


def field(uptime,native,fast_boot,auto,durations):
    """status.boot_return: None (not returning) or {est, uptime, left, longer, stage, ru, en}; whole seconds only."""
    if not isinstance(uptime,(int,float)) or isinstance(uptime,bool) or not math.isfinite(uptime) or uptime<0 or uptime>WINDOW:return None
    where=stage(native,fast_boot,auto)
    if where is None:return None
    est=estimate(durations);up=int(uptime)
    left=est-up
    longer=left<=0
    ru,en=STAGES[where]
    if longer:head=('Auto возвращается: дольше обычного','Auto is returning: longer than usual')
    else:head=('Auto возвращается: ~%d с'%left,'Auto is returning: ~%d s'%left)
    return {'est':est,'uptime':up,'left':None if longer else left,'longer':longer,'stage':where,
            'ru':'%s · %s · %s'%(head[0],ru,HELP[0]),'en':'%s · %s · %s'%(head[1],en,HELP[1])}


def history():
    from agent import PERSIST,read_json
    try:return clean(read_json(PERSIST/FILE,None))
    except (OSError,ValueError,TypeError):return []


def note(native_state,uptime,auto=None):
    """Once per boot, when the controller first shows OBSERVING: remember the uptime. RAM marker first (a failed flash write is not
    retried this boot), then one small flash write. a12-54 (Nano D3-old): only when the countdown was on early in this boot (SHOWN: Auto
    requested on and not yet working at uptime <= EARLY), so an owner's later manual Start is not taken for a boot return.
    -> True when a duration was recorded. Never raises."""
    try:
        from agent import PERSIST,RUNTIME,atomic_json,read_json
        good=isinstance(uptime,(int,float)) and not isinstance(uptime,bool) and math.isfinite(uptime)
        if (isinstance(auto,dict) and auto.get('requested')=='on' and native_state not in WORKING and good and 0<=uptime<=EARLY
                and read_json(RUNTIME/SHOWN,None) is None):
            atomic_json(RUNTIME/SHOWN,{'uptime':int(uptime)})
        if native_state!='OBSERVING':return False
        if read_json(RUNTIME/SEEN,None) is not None:return False
        early=read_json(RUNTIME/SHOWN,None) is not None
        atomic_json(RUNTIME/SEEN,{'uptime':int(uptime) if isinstance(uptime,(int,float)) and math.isfinite(uptime) else None})
        if not early or not good or not 1<=uptime<=WINDOW:return False
        rows=history()
        rows.append(int(uptime))
        atomic_json(PERSIST/FILE,{'durations':rows[-KEEP:]})
        return True
    except Exception:  # noqa: BLE001 -- observation only
        return False
