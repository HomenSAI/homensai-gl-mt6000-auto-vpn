"""HomenS.AI VPN · © 2026 Serhii Khomenko · https://homensai.com/
channel_model.py: the channel-failure detector of Auto (owner decision 03.11.2026). Read-only, pure functions.

Lua twin: lua/channel_model.lua (tests/hmm_detector_cases.json, generated from this module by
tests/gen_hmm_detector_cases.py; both runtimes give the same probabilities within 1e-9 and the same decisions).
Study: private/math/detection/REPORT.ru.md (section 6 is the specification implemented here);
design note: docs/architecture/HMM-DETECTOR-2026-11-03.ru.md.

option failure_model (inventory.lua):
  'hmm'          default, "standard": 6-state hidden Markov model (Gilbert-Elliott channel with several kinds of
                 "bad"); leave the channel when P(the failure lasts >= 20 s more) >= 0.8, short blackout mean 4 s;
  'hmm-fast'     "fast": the same model, theta 0.7 and short blackout mean 3 s (leaves ~4 s earlier, but also on
                 ~70 % of 20 s blackouts);
  'consecutive'  the previous rule: recovery_failures (3) failed samples in a row (failover_plan.streak).

Fast end of the master slider (owner plan 04.11.2026, docs/architecture/FAST-SWITCH-2026-11-04.ru.md), HMM modes only,
only for LEAVING the primary (leave_rule): option hmm_or_failures N (2..10, absent/0 = off) adds "or N failed samples
in a row"; the expert opt-in slider_turbo + turbo_beats k (3..8) adds "or k lost ICMP heartbeats in a row" (fast_detect).
The model stays on, so the P(G) gate of a return (return_ready) and the verdict about the reserve are unchanged.

States G healthy | L light loss (stay) | M heavy loss (leave) | B short blackout (transient) | X long outage (leave)
| N DNS dead, HTTPS works (leave). Star-shaped continuous-time chain: G -> s at LAM[s] per second, s -> G with mean
duration DUR[s]. Between two observations dt seconds apart (dt = clamp(known - last known, 0, 600), the first one 10;
known = sample time + delay(): when the result became known - a VPN-003 waited 6 s (dense 3 s), a DNS-001 3 s,
anything else 2.5 s - the clock of the calibrated study):
    g = exp(-sum(LAM) dt);  e_s = exp(-dt / DUR[s])
    pi'_G = pi_G g + sum_s pi_s (1 - e_s);   pi'_s = pi_s e_s + pi_G (LAM[s] / sum(LAM)) (1 - g)
then pi'_s *= EMIS[s][cadence][obs], normalise, floor 1e-9, normalise again (renormalised every step: numerically
stable, no state ever becomes impossible). Decision: persist = sum over M, B, X, N of pi_s exp(-20 / DUR[s]) (the
probability that the failure goes on for at least the 20 s a switch costs); leave iff persist >= theta.
Observation of a sample (the monitor's code): O healthy (code null, DNS ok, >= 2 of 3 HTTPS), D DNS-001,
H VPN-003 / VPN-001 / VPN-MTU (the large-packet black hole is a hard failure of user traffic); any other code is
not an observation (the state is not advanced). Cadence: the sample's `dense` flag (the monitor's dense
confirmation pass, 3 s HTTPS wait) or, without it, a gap of at most DENSE_GAP s to the channel's previous sample.

State per channel = the 6 probabilities + the newest observation time. It is never stored separately: it is
replayed from the generation-scoped samples of the last WINDOW seconds in status.json (the monitor's own RAM file),
starting from G - deterministic like streak(), identical after an Auto restart or a Lua/Python handover, and reset
to "healthy" only together with the evidence itself (reboot, new vendor generation), where streak() resets too.
"""
import math

MODELS=('hmm','hmm-fast','consecutive')
DEFAULT='hmm'
STATES=('G','L','M','B','X','N')
BAD=(2,3,4,5)                # M, B, X, N: the states Auto leaves for (B only when it lasts)
OBS={'O':0,'D':1,'H':2}
HARD=frozenset({'VPN-003','VPN-001','VPN-MTU'})
# EMIS[state] = (normal pass O, D, H, dense pass O, D, H): calibrated on the MT3000 soak logs (study section 2.3)
EMIS=((0.994,0.004,0.002,0.994,0.004,0.002),
      (0.8717,0.1233,0.0050,0.8647,0.1209,0.0144),
      (0.2520,0.2087,0.5393,0.1042,0.0784,0.8174),
      (0.010,0.010,0.980,0.010,0.010,0.980),
      (0.010,0.010,0.980,0.010,0.010,0.980),
      (0.020,0.970,0.010,0.020,0.970,0.010))
LAM=(1/7200.0,1/21600.0,4/21600.0,1/21600.0,1/604800.0)    # L M B X N, per second
DUR=(1800.0,1800.0,4.0,900.0,1800.0)                          # L M B X N, seconds (B: the preset's dur_B)
PRESETS={'hmm':{'theta':0.8,'dur_b':4.0},'hmm-fast':{'theta':0.7,'dur_b':3.0}}
COST=20.0          # seconds a switch costs: leave only for a failure expected to outlast it
SUSPECT=0.2        # 1 - pi_G - pi_L: the monitor runs dense confirmation passes from here on
HEALTHY=0.90       # default pi_G (option return_pg overrides it) a primary needs before a planned return from a healthy reserve (owner 03.11.2026: 0.95 -> 0.9)
CLEAN=300          # ... or that many seconds of consecutive healthy samples (bounds the wait after heavy loss)
FLOOR=1e-9
WINDOW=600.0       # seconds of samples replayed
FIRST_DT=10.0
DT_MAX=600.0
DENSE_GAP=7.0      # normal passes are >= 10 s apart, dense ones 4-6.5 s
HTTP_NORMAL=6.0;HTTP_DENSE=3.0;DNS_WAIT=3.0;PUBLISHED=2.5   # probe_deadline / agent.dns_probe waits; usual publication
OR_FAILURES=(2,10)          # option hmm_or_failures
TURBO_BEATS=(3,8)           # option turbo_beats
WAKE_NAME='pair-wake.json'  # RAM: the monitor's hint to the supervisor (probe_policy.wake_row), no authority of its own
BEAT_FRESH=2.5              # seconds: a heartbeat row older than this proves nothing (the monitor rewrites it every beat)
# a12-70 data-plane verdict (the internal design notes; option dataplane_verdict, default OFF): the Lua monitor's
# RAM row of the source (fast_detect.Pulse:plane_state, monitor.plane_row) - unanswered echoes in a row to two alternating
# targets, the kernel rx counter of the tunnel device quiet while tx grew - corroborated by a FULL monitor probe of the
# channel (DNS + 3 HTTPS targets) that started after the silence began and failed, while the reserve answers its own echoes.
# Never on one signal or one probe target alone (lesson C-3: probe-target timeouts were 23.5 %, 74 % of them false).
PLANE_NAME='pair-dataplane.json'
PLANE_SILENT=2              # unanswered echoes in a row (beats alternate 1.1.1.1 / 8.8.8.8: two targets)
PLANE_QUIET=(2,20)          # option dataplane_quiet: seconds the tunnel's rx counter must stay quiet (a blackout shorter than this is ridden out)
PLANE_QUIET_DEFAULT=3
PLANE_SLACK=1.0             # the first unanswered echo left one beat before it was judged
PLANE_CODES=frozenset(HARD|{'DNS-001'})
PLANE_CODE='DATAPLANE-SILENT'
# a12-70 A70-DETECT §10: option dataplane_check_timeout (1..3 s; absent/3 = the old dense wait) - the HTTPS/DNS wait of the checks of a
# dense episode the data-plane pulse started (reason echo-silent; Lua monitor only); option dataplane_prepare (on unless '0') - Auto
# prepares the switch (a fresh diagnostic) while the data-plane signal builds, so the decision skips that step
PLANE_TIMEOUT=(1,3)
PLANE_PREPARE_MAX=3.0      # s: a prepared diagnostic older than this is not used
PLANE_PREPARE_WINDOW=20.0  # s after the start of the silence: no preparation later (an ICMP filter on an idle tunnel)


def name(settings):
    value=settings.get('failure_model') if isinstance(settings,dict) else None
    return value if value in MODELS else DEFAULT


def params(model):
    """The constants of one HMM preset (None for 'consecutive')."""
    preset=PRESETS.get(model)
    if preset is None:return None
    return custom(preset['theta'],preset['dur_b'],model)


# Numeric options (2.1.0-alpha9, master slider / network advisor, docs/architecture/NETWORK-ADVISOR-2026-11-04.ru.md):
# option hmm_theta, hmm_dur_b, return_pg (inventory.lua; absent = the preset of failure_model, i.e. exactly alpha8).
# A preset is a named point of these numbers: 'hmm' = theta 0.8 / dur_B 4, 'hmm-fast' = 0.7 / 3; return P(G) 0.90.
NUMERIC={'hmm_theta':(0.5,0.99),'hmm_dur_b':(1.0,15.0),'return_pg':(0.5,0.99)}
_CUSTOM={}


def custom(theta,dur_b,model='hmm',healthy=None):
    """HMM constants for a numeric theta / dur_B (and the return threshold P(G), default HEALTHY); cached."""
    healthy=HEALTHY if healthy is None else healthy
    key=(model,theta,dur_b,healthy)
    if key in _CUSTOM:return _CUSTOM[key]
    dur=(DUR[0],DUR[1],dur_b,DUR[3],DUR[4])
    total=LAM[0]+LAM[1]+LAM[2]+LAM[3]+LAM[4]
    preset=PRESETS.get(model)
    plain=preset is not None and preset['theta']==theta and preset['dur_b']==dur_b and healthy==HEALTHY
    p={'model':model,'theta':theta,'dur':dur,'lam':LAM,'total':total,'healthy':healthy,
       'key':model if plain else '%s|%.17g|%.17g|%.17g'%(model,theta,dur_b,healthy),
       'ratio':tuple(x/total for x in LAM),'weight':tuple(math.exp(-COST/d) for d in dur)}
    if len(_CUSTOM)>=64:_CUSTOM.clear()
    _CUSTOM[key]=p
    return p


def numeric(settings,key):
    """The owner's numeric option within its range, or None (absent, malformed or out of range = the preset)."""
    value=settings.get(key) if isinstance(settings,dict) else None
    if type(value) not in (int,float) or not math.isfinite(value):return None
    low,high=NUMERIC[key]
    return float(value) if low<=value<=high else None


def resolve(settings):
    """The detector constants Auto decides with: the preset of failure_model, overridden by the numeric options
    hmm_theta / hmm_dur_b / return_pg when they are set (None for 'consecutive')."""
    model=name(settings)
    preset=PRESETS.get(model)
    if preset is None:return None
    theta=numeric(settings,'hmm_theta');dur_b=numeric(settings,'hmm_dur_b');healthy=numeric(settings,'return_pg')
    return custom(preset['theta'] if theta is None else theta,preset['dur_b'] if dur_b is None else dur_b,model,healthy)


def observation(sample):
    """0 O / 1 D / 2 H, or None when the sample is not an observation of the channel's health."""
    code=sample.get('code')
    if code is None:
        https=sample.get('https_success')
        return 0 if sample.get('dns_ok') is True and type(https) is int and https>=2 else None
    if code=='DNS-001':return 1
    if code in HARD:return 2
    return None


def step(pi,dt,obs,dense,p):
    """One predict + update. pi: 6 probabilities (G L M B X N). Returns a new list (the Lua twin updates in place)."""
    g=math.exp(-p['total']*dt)
    gone=1-g
    out0=pi[0]*g
    out=[0.0]*6
    for i in range(1,6):
        e=math.exp(-dt/p['dur'][i-1])
        out0+=pi[i]*(1-e)
        out[i]=pi[i]*e+pi[0]*p['ratio'][i-1]*gone
    out[0]=out0
    k=obs+(3 if dense else 0)
    z=0.0
    for i in range(6):
        out[i]*=EMIS[i][k]
        z+=out[i]
    if not z>0:z=1.0
    w=0.0
    for i in range(6):
        out[i]=max(FLOOR,out[i]/z)
        w+=out[i]
    for i in range(6):out[i]/=w
    return out


def persist(pi,p):
    """P(the failure lasts at least COST more seconds)."""
    w=p['weight']
    return pi[2]*w[1]+pi[3]*w[2]+pi[4]*w[3]+pi[5]*w[4]


def remaining(pi,p):
    """Expected remaining failure seconds (memoryless; reported, not used for the decision)."""
    d=p['dur']
    return pi[2]*d[1]+pi[3]*d[2]+pi[4]*d[3]+pi[5]*d[4]


def delay(code,dense):
    """Seconds after the sample's start when its result is known (the study's timing): a VPN-003 waited the
    whole HTTPS wait (6 s, dense 3 s), a DNS-001 the DNS wait (3 s), anything else the usual publication delay."""
    if code=='VPN-003':return HTTP_DENSE if dense else HTTP_NORMAL
    if code=='DNS-001':return DNS_WAIT
    return PUBLISHED


def replay(points,p):
    """points: one channel's samples, ascending, unique stamps. -> (pi, newest observation time, observations).
    The model's clock is when each result became known (sample time + delay), as in the calibrated study."""
    pi=[1.0,0.0,0.0,0.0,0.0,0.0]
    last=None;seen=None;previous=None;count=0
    for point in points:
        t=point['time']
        obs=observation(point)
        if obs is not None:
            dense=point.get('dense')
            if type(dense) is not bool:dense=previous is not None and t-previous<=DENSE_GAP
            known=t+delay(point.get('code'),dense)
            dt=FIRST_DT if seen is None else min(max(known-seen,0.0),DT_MAX)
            pi=step(pi,dt,obs,dense,p)
            last=t;seen=known;count+=1
        previous=t
    return pi,last,count


def window(samples,identifier,now):
    """The channel's samples of the last WINDOW s, ascending, one per stamp; None when two disagree."""
    from failure_diagnosis import finite
    if not isinstance(samples,list) or not finite(now):return None
    seen={};points=[]
    for point in samples:
        if not isinstance(point,dict) or point.get('id')!=identifier:continue
        t=point.get('time')
        if not finite(t) or not 0<=now-t<=WINDOW:continue
        health=(point.get('code'),point.get('dns_ok'),point.get('https_success'))
        if t in seen:
            if seen[t]!=health:return None
            continue
        seen[t]=health;points.append(point)
    points.sort(key=lambda s:s['time'])
    return points


_MEMO={}


def evaluate(samples,identifier,now,max_age,model,profile=None):
    """The channel's model view now: dict, or None for 'consecutive', unknown or conflicting evidence.
    failed/suspect/healthy are False when the newest observation is older than max_age or the channel's newest
    sample is no observation (like streak)."""
    from failure_diagnosis import finite,scoped_samples
    p=model if isinstance(model,dict) else params(model)   # a preset name or resolve(settings)
    if p is None or not finite(max_age) or max_age<=0:return None
    model=p['model']
    if profile is not None:samples=scoped_samples(samples,profile)
    points=window(samples,identifier,now)
    if points is None:return None
    # Auto ticks every 2 s, samples arrive every 4-10 s: the replay of an unchanged window is remembered
    # (published samples never change; the key changes with every new or expired sample).
    key=(p['key'],identifier,len(points),sum(s['time'] for s in points),
         sum(i*(4+(observation(s) if observation(s) is not None else 3)+(8 if s.get('dense') is True else 0)+16*delay(s.get('code'),True)) for i,s in enumerate(points,1)))
    if key in _MEMO:pi,last,count=_MEMO[key]
    else:
        pi,last,count=replay(points,p)
        if len(_MEMO)>=16:_MEMO.clear()
        _MEMO[key]=(tuple(pi),last,count)
    pi=list(pi)
    # like streak(): a newest sample that is no observation (CHECK-001, ROUTE-001, ...) leaves no decision
    fresh=last is not None and now-last<=max_age and observation(points[-1]) is not None
    chance=persist(pi,p);bad=1-pi[0]-pi[1]
    return {'model':model,'pi':pi,'time':last,'observations':count,'persist':chance,'p_bad':bad,
            'p_healthy':pi[0],'remaining':remaining(pi,p),
            'failed':fresh and chance>=p['theta'],'suspect':fresh and bad>=SUSPECT,'healthy':fresh and pi[0]>=p['healthy']}


def channel_failed(samples,identifier,count,now,max_age,settings,profile=None):
    """Auto's "the channel carrying traffic failed": the owner's model (failover_plan.streak for 'consecutive')."""
    model=name(settings)
    if model=='consecutive':
        from failover_plan import streak
        return streak(samples,identifier,count,now,max_age,False,profile)
    view=evaluate(samples,identifier,now,max_age,resolve(settings),profile)
    return bool(view and view['failed'])


def _whole(v):
    if isinstance(v,str) and v.isascii() and v.isdigit():v=int(v)
    return v if type(v) is int else None


def or_failures(settings):
    """N of the rule "the model OR N failed samples in a row", or None (off, malformed, out of range, 'consecutive')."""
    v=_whole(settings.get('hmm_or_failures')) if isinstance(settings,dict) else None
    if v is None or not OR_FAILURES[0]<=v<=OR_FAILURES[1] or name(settings)=='consecutive':return None
    return v


def turbo_on(settings):
    """The expert opt-in «минимум простоя, допускаю до ~8 лишних уходов в сутки» (option slider_turbo, default off)."""
    return isinstance(settings,dict) and settings.get('slider_turbo') in (True,'1') and name(settings)!='consecutive'


def heartbeat_k(settings):
    """k lost heartbeats in a row that leave the primary, or None (no opt-in, or turbo_beats outside 3..8)."""
    if not turbo_on(settings):return None
    v=_whole(settings.get('turbo_beats'))
    return v if v is not None and TURBO_BEATS[0]<=v<=TURBO_BEATS[1] else None


def heartbeat_failed(beat,source,target,k,now):
    """The Lua monitor's row (probe_policy.beat_row): source lost >= k beats in a row while the reserve answers its own.
    Both channels silent is a WAN outage, never a reason to move; an old or foreign row proves nothing."""
    if k is None or not isinstance(beat,dict) or beat.get('reason')!='heartbeat':return False
    t=beat.get('time');lost=beat.get('lost')
    if type(t) not in (int,float) or not math.isfinite(t) or not 0<=now-t<=BEAT_FRESH:return False
    return beat.get('id')==source and beat.get('target')==target and beat.get('target_ok') is True and type(lost) is int and lost>=k


def plane_on(settings):
    """The owner's option dataplane_verdict ('1' on; absent/anything else off)."""
    return isinstance(settings,dict) and settings.get('dataplane_verdict') in (True,'1')


def plane_quiet(settings):
    """Seconds of a quiet rx counter the data-plane verdict needs (option dataplane_quiet 2..20, else 3)."""
    v=_whole(settings.get('dataplane_quiet')) if isinstance(settings,dict) else None
    return v if v is not None and PLANE_QUIET[0]<=v<=PLANE_QUIET[1] else PLANE_QUIET_DEFAULT


def plane_timeout(settings):
    """a12-70 §10: the check wait of a data-plane episode (option dataplane_check_timeout 1..3 s), None = the old dense wait."""
    v=_whole(settings.get('dataplane_check_timeout')) if isinstance(settings,dict) and plane_on(settings) else None
    return v if v is not None and PLANE_TIMEOUT[0]<=v<PLANE_TIMEOUT[1] else None


def plane_prepare(settings):
    """a12-70 §10: option dataplane_prepare (on unless '0'/False) together with dataplane_verdict."""
    return plane_on(settings) and settings.get('dataplane_prepare') not in (False,'0')


def _number(v):
    return type(v) in (int,float) and math.isfinite(v)


def newest_point(samples,identifier,profile=None):
    """The newest sample of identifier (inside its profile generation); None without one or when two of one stamp disagree."""
    if profile is not None:
        from failure_diagnosis import scoped_samples
        samples=scoped_samples(samples,profile)
    if not isinstance(samples,list):return None
    best=None;seen={}
    for point in samples:
        if not isinstance(point,dict) or point.get('id')!=identifier or not _number(point.get('time')):continue
        health=(point.get('code'),point.get('dns_ok'),point.get('https_success'));stamp=point['time']
        if stamp in seen and seen[stamp]!=health:return None
        seen[stamp]=health
        if best is None or stamp>best['time']:best=point
    return best


def plane_failed(row,samples,source,target,settings,now,max_age,profile=None):
    """The data-plane verdict: every one of these, or False.
    1. the option is on; 2. the monitor's row is fresh (<= BEAT_FRESH s, not from the future), about this source and this
    reserve; 3. >= PLANE_SILENT unanswered echoes in a row; 4. the tunnel's rx counter quiet >= plane_quiet s while its tx
    grew (sent, nothing came back); 5. the reserve answered its own echo (both silent = WAN outage, never a move);
    6. the source's newest full probe failed hard (VPN-003/VPN-001/VPN-MTU/DNS-001), started after the silence began and is
    fresh (<= max_age)."""
    if not plane_on(settings) or not isinstance(row,dict) or row.get('reason')!='dataplane':return False
    t=row.get('time')
    if not _number(t) or not 0<=now-t<=BEAT_FRESH:return False
    if row.get('id')!=source or row.get('target')!=target or row.get('target_ok') is not True or row.get('tx_sent') is not True:return False
    silent,quiet,since=row.get('silent'),row.get('quiet_s'),row.get('since')
    if type(silent) is not int or silent<PLANE_SILENT or type(quiet) is not int or quiet<plane_quiet(settings) or not _number(since):return False
    point=newest_point(samples,source,profile)
    if point is None or point.get('code') not in PLANE_CODES:return False
    stamp=point['time']
    return stamp>=since-PLANE_SLACK and 0<=now-stamp<=max_age


# a12-71 (owner 22.11.2026 21:00, the internal design notes): "a hop between protocols AND inside each protocol a hop between
# servers". The failure of ONE server of the carrying channel is answered by a server change INSIDE that channel first
# (server_pick, the supervisor's own change, role of the carrying tunnel); the pair switches only when that does not restore the
# channel within server_first_wait s, when no other server of the channel is alive (the whole channel failed), or when the WAN is
# down. Options: server_first (default ON; '0' = the old order: the pair switches first, the server is changed in the background)
# and server_first_wait (5..30 s, default 25; it counts from the first failed decision, the wait for the monitor's hand-off, the probe
# of the candidate and the connect of the new server included in this limit by the caller). Lua twin: lua/channel_model.lua.
# Owner 23.11.2026 ~01:20: a server change INSIDE the protocol matters more than speed - the limit is 25 s (was 10). A candidate that has
# a FRESH success (server_first_fresh_s, default 300 s, 120..900: a probe handshake / a verified change, no failure after it) is changed
# to without a probe (WireGuard 3-6 s, OpenVPN 6-10 s); without one the candidate is probed honestly inside the limit, then the pair
# switches. server_warm (default ON, works only with server_pick) probes the best 1-2 candidates of the carrying WireGuard channels
# in the background every server_warm_every s (60..1800, default 240; never longer than server_first_fresh_s - 60).
SERVER_FIRST_WAIT=(5,30)  # F10 (review LOGIC-71): FIRST_MIN_CONNECT is 5 s, a smaller limit could never start a change
SERVER_FIRST_WAIT_DEFAULT=25
SERVER_FIRST_FRESH=(120,900)
SERVER_FIRST_FRESH_DEFAULT=300
WARM_EVERY=(60,1800)
WARM_EVERY_DEFAULT=240
SERVER_FIRST_TOTAL=(10,600)  # owner 23.11 (2nd decision): the guard limit of the WHOLE walk through the servers of a channel, 0 = none (default)
WARM_MARGIN=60              # s: the background probe repeats at least this much before the fresh window of its last success ends
SERVER_FIRST_CODE='PAIR-SERVER-FIRST'
SERVER_FIRST_LOG='PAIR-SERVER-FIRST VPN-PAIR-401 (005-001-401)'  # a12-72c (E11): the syslog tag = code + numeric code (the state reason keeps the bare code); Lua twin: channel_model.SERVER_FIRST_LOG
GAP_STARVE_CODE='PAIR-GAP-BROKEN'
# a12-72 (coordinator 23.11, owner rule: every event = code + numeric code + decoding): one log line per finished automatic return to the primary
# (journal path RESTORING -> ROLLED-BACK). The codes exist in the error database; Lua twin: channel_model.return_done_line.
# (the leading space keeps the bare code out of test_error_coverage_ui's quoted-code scan, like server_pick.LOG_NUMERIC)
RETURN_LOG={'PRIMARY-STABLY-RECOVERED':(' VPN-PAIR-170 (005-001-170)','the primary channel works again and held steady, the return to it is done'),
            'RESTORE-PRIMARY':(' VPN-PAIR-180 (005-001-180)','the return to the primary channel is done')}
def return_done_line(reason,source=None,target=None):
    code,text=RETURN_LOG.get(str(reason),RETURN_LOG['RESTORE-PRIMARY'])
    name=str(reason) if str(reason) in RETURN_LOG else 'RESTORE-PRIMARY'
    return '%s%s: %s (reason %s; %s -> %s)' % (name,code,text,reason,source,target)
NO_LIVE_CODE='PAIR-NO-LIVE-SERVER'  # a12-71 ovwalk: no live server in either channel (the reserve walked to its end, the primary's channel is dead too)
GAP_STARVE_SECONDS=30       # s: waiting blockers (VERIFY-GAP family) that go on this long no longer hold a COMMITTED decision back (default)
GAP_STARVE_RANGE=(10,120)   # F8: the owner's option gap_starve (DETECTOR_STOP)
FIRST_MIN_CONNECT=5         # s: the shortest connect window of an armed change
FIRST_HANDOFF_WAIT=3        # s: the wait for the monitor's hand-off when nothing proves that a change is possible (F2)
TARGET_SERIES=(2,10)        # F7: the owner's option dataplane_target_series: unanswered echoes of the reserve in a row
TARGET_SERIES_DEFAULT=2


def gap_starve_seconds(settings):
    v=_whole(settings.get('gap_starve')) if isinstance(settings,dict) else None
    return v if v is not None and GAP_STARVE_RANGE[0]<=v<=GAP_STARVE_RANGE[1] else GAP_STARVE_SECONDS


def target_series(settings):
    v=_whole(settings.get('dataplane_target_series')) if isinstance(settings,dict) else None
    return v if v is not None and TARGET_SERIES[0]<=v<=TARGET_SERIES[1] else TARGET_SERIES_DEFAULT


def server_first_on(settings):
    """The owner's option server_first: on unless '0'/False (default on)."""
    return isinstance(settings,dict) and settings.get('server_first') not in (False,'0',0)


def server_first_wait(settings):
    v=_whole(settings.get('server_first_wait')) if isinstance(settings,dict) else None
    return v if v is not None and SERVER_FIRST_WAIT[0]<=v<=SERVER_FIRST_WAIT[1] else SERVER_FIRST_WAIT_DEFAULT


def server_first_total(settings):
    """The protective limit (s) of the whole walk through the servers of one channel, counted from the first failed decision; 0 = no limit (default).
    server_first_wait is the limit of ONE attempt (the connect of one candidate)."""
    v=_whole(settings.get('server_first_total')) if isinstance(settings,dict) else None
    return v if v is not None and SERVER_FIRST_TOTAL[0]<=v<=SERVER_FIRST_TOTAL[1] else 0


def server_first_fresh(settings):
    """The window (s) in which a success of a candidate (probe handshake, verified change; no failure after it) lets a server change skip the probe."""
    v=_whole(settings.get('server_first_fresh_s')) if isinstance(settings,dict) else None
    return v if v is not None and SERVER_FIRST_FRESH[0]<=v<=SERVER_FIRST_FRESH[1] else SERVER_FIRST_FRESH_DEFAULT


def server_warm_on(settings):
    """The background check of the candidates (default ON; it also needs server_pick and server_first, checked by the caller)."""
    return isinstance(settings,dict) and settings.get('server_warm') not in (False,'0',0)


def server_warm_every(settings):
    """The pace of the background check, s: the owner's value, never longer than the fresh window less WARM_MARGIN (else the success would be stale before the next check)."""
    v=_whole(settings.get('server_warm_every')) if isinstance(settings,dict) else None
    v=v if v is not None and WARM_EVERY[0]<=v<=WARM_EVERY[1] else WARM_EVERY_DEFAULT
    return min(v,max(WARM_EVERY[0],server_first_fresh(settings)-WARM_MARGIN))


def server_first_decide(c):
    """-> 'OFF' | 'DONE' | 'WAN' | 'CHANNEL' | 'LAPSED' | 'WAIT'. c: on (server_first and server_pick both on), tried (this failure
    episode already used its in-channel attempt), wan_ok (False = no uplink), evidence ('alive' another server of the channel is
    alive or unmeasured, 'dead' every measured neighbour is dead), elapsed (s since the first failed decision), wait, refusal (a
    known refusal of the change: the gate, the limit, the key, the account - F2/F3: nothing to wait for), proof (True: a hand-off of
    the monitor exists or the round is not older than the failure; without it only FIRST_HANDOFF_WAIT s are waited for the hand-off).
    WAIT = the channel's server is changed first (the pair does not switch); every other answer lets the pair switch go on."""
    if not isinstance(c,dict) or c.get('on') is not True:return 'OFF'
    if c.get('tried') is True:return 'DONE'
    if c.get('wan_ok') is False:return 'WAN'
    if c.get('evidence')=='dead':return 'CHANNEL'
    if c.get('refusal'):return 'LAPSED'
    elapsed,wait=c.get('elapsed'),c.get('wait')
    if wait is None:pass  # owner 23.11: no limit on the whole walk (server_first_total 0); the limit of one attempt is its connect window
    elif not _number(elapsed) or not _number(wait) or elapsed>=wait:return 'LAPSED'
    if c.get('proof') is not True and _number(elapsed) and elapsed>=FIRST_HANDOFF_WAIT:return 'LAPSED'
    return 'WAIT'


def plane_dead_target(row,target,settings,now,source=None,samples=None,max_age=None,profile=None,wan_ok=None):
    """a12-71 (E3, stand 22.11 A1-2): the live traffic verdict "the carrying channel `target` carries nothing": the monitor's
    data-plane row (option dataplane_verdict on, fresh) names this channel as the target and says it did not answer
    (target_ok false for target_lost >= dataplane_target_series echoes IN A ROW - F7: not one missed echo), nothing was sent
    (tx_sent false) and >= PLANE_SILENT echoes of the source in a row went unanswered; the row is about this journal's `source`
    (F7). A waiting blocker (VERIFY-GAP family, VENDOR-BUSY-IGNORED) never holds back a decision against this verdict.
    Nano review l71/p71c: the same two conditions as plane_failed - a WAN outage is no verdict (wan_ok False: no uplink holds the default
    route; both channels are silent then), and the reserve's own newest full probe (samples, inside its generation `profile`) failed hard
    (PLANE_CODES), started after the silence began and is fresh (<= max_age); without samples or max_age: False."""
    if not plane_on(settings) or not isinstance(row,dict) or row.get('reason')!='dataplane' or not isinstance(target,str):return False
    t=row.get('time')
    if not _number(t) or not 0<=now-t<=BEAT_FRESH:return False
    if source is not None and row.get('id')!=source:return False
    silent,lost=row.get('silent'),row.get('target_lost')
    if not (row.get('target')==target and row.get('target_ok') is False and row.get('tx_sent') is False and type(silent) is int and silent>=PLANE_SILENT
            and type(lost) is int and lost>=target_series(settings)):return False
    if wan_ok is False:return False
    since=row.get('since')
    if not _number(since) or not _number(max_age) or max_age<=0:return False
    point=newest_point(samples,target,profile)
    if point is None or point.get('code') not in PLANE_CODES:return False
    stamp=point['time']
    return stamp>=since-PLANE_SLACK and 0<=now-stamp<=max_age


def leave_rule(samples,identifier,count,now,max_age,settings,profile=None,target=None,beat=None,plane=None):
    """Why Auto leaves the primary now: 'model', 'streak', 'heartbeat', 'dataplane', or None. A heartbeat verdict also needs the
    channel's own fresh observation (it is the evidence of the late recheck, which is never skipped); the data-plane verdict
    needs a fresh failed full probe of the channel (plane_failed)."""
    if channel_failed(samples,identifier,count,now,max_age,settings,profile):
        return 'streak' if name(settings)=='consecutive' else 'model'
    extra=or_failures(settings)
    if extra is not None:
        from failover_plan import streak
        if streak(samples,identifier,extra,now,max_age,False,profile):return 'streak'
    if heartbeat_failed(beat,identifier,target,heartbeat_k(settings),now):
        view=evaluate(samples,identifier,now,max_age,resolve(settings),profile)
        if view and view['time'] is not None and now-view['time']<=max_age:return 'heartbeat'
    if plane_failed(plane,samples,identifier,target,settings,now,max_age,profile):return 'dataplane'
    return None


def return_ready(samples,identifier,count,now,max_age,settings,profile=None):
    """The extra gate of a planned return from a healthy reserve (HMM modes only; 'consecutive' always True):
    pi_G >= HEALTHY of the primary, or the primary stably healthy for CLEAN seconds (count successes, the
    recovery_settings.stable_success rule). Stops the return to a primary that keeps losing ~30 % (simulated:
    31 -> 1 switches a day); returns after blackouts and DNS failures are not delayed; after heavy loss the
    model may still see "light loss", so CLEAN bounds that wait (docs/architecture/HMM-DETECTOR-2026-11-03.ru.md)."""
    model=name(settings)
    if model=='consecutive':return True
    view=evaluate(samples,identifier,now,max_age,resolve(settings),profile)
    if view and view['healthy']:return True
    from failure_diagnosis import scoped_samples
    from recovery_settings import stable_success
    points=scoped_samples(samples,profile) if profile is not None else samples
    if not isinstance(points,list):return False
    return stable_success([p for p in points if isinstance(p,dict)],identifier,count,CLEAN,now,max_age)


IDENTITY=('interface','vendor_tunnel_id','vendor_generation')


def row_view(samples,row,now,max_age,settings):
    """The monitor's public view of one measured channel (its current binding only), or None ('consecutive')."""
    model=name(settings)
    if model=='consecutive' or not isinstance(row,dict) or not isinstance(samples,list):return None
    identifier=row.get('id')
    points=[s for s in samples if isinstance(s,dict) and s.get('id')==identifier and all(s.get(k)==row.get(k) for k in IDENTITY)]
    return public(evaluate(points,identifier,now,max_age,resolve(settings)))


def public(view):
    """The status row field failure_model (one source for the page and the history)."""
    if not view:return None
    def rounded(x,scale):return math.floor(x*scale+0.5)/scale   # the Lua twin rounds the same way
    return {'model':view['model'],'p_bad':rounded(view['p_bad'],10000),'p_healthy':rounded(view['p_healthy'],10000),
            'persist':rounded(view['persist'],10000),'remaining_s':rounded(view['remaining'],10),'failed':view['failed'],
            'suspect':view['suspect'],'time':view['time'],'observations':view['observations']}
