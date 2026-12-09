"""HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE

a12-40 GL KEYPAIR NUDGE (owner decision 16.11.2026 ~14:40, plug P4.1 = VPN-FLT-046 / 005-011-046; private/FINDINGS-A1239-20261116
in the night report). Under the owner's Stop (Auto off: pair_own.own_gate says BOOT-CARRY-NOT-WANTED) GL alone runs the tunnel after
a power cut. GL marks wgclient1 up only from its hotplug handler /etc/hotplug.d/wireguard/ifup.sh on the WireGuard event
KEYPAIR-CREATED (state 'connecting' + the '_boot' marker -> proto_send_update -> 'connected'). procd runs hotplug events ONE AT A
TIME; GL's kmwan event (/etc/hotplug.d/kmwan/99-atp -> /usr/bin/atp) runs ~56-60 s right after the WAN comes up. When it is queued
before KEYPAIR-CREATED (plug a1237 7808/7811/7818: handshake at 71-75 s, kmwan 70-133 s, the wireguard handler only at 130-135 s),
GL's 30 s watcher (wall clock, NTP step) fires first and tunnel-switch.sh rotates the servers: the LAN gets the internet at ~142-146 s
instead of ~85 s.

The nudge runs GL's OWN handler once, with the variables of that event (ACTION=KEYPAIR-CREATED, ifname=<wgclient>), only while
ALL hold: Auto off (the gate, re-read every pass), the MT3000 fast boot (the same gate), the boot window, a WireGuard handshake on
the device (latest-handshakes > 0: the device is re-created at every proto setup, so any handshake is of this setup; the wall clock
is not trusted across the NTP step), GL's state file says 'connecting', GL's '_boot' marker exists, netifd does not report the
interface up, GL's kmwan hotplug is running and GL's wireguard hotplug is NOT running. Nothing else: no server or profile change,
no Auto start, no UCI, no ifup/ifdown/restart/kick, no file of GL written by us (the handler writes its own).

Double run: the queued KEYPAIR-CREATED later runs the same handler; it exits at once (its own checks: state no longer 'connecting'
after 'connected', and '_boot' was removed by the first run). The only overlap is the instant between its '_boot' test and its
'rm -f' (no lock in GL's script); the nudge requires kmwan still running and the wireguard handler not running at the decision, so
the queued run starts only after kmwan ends. ONE nudge per boot (RAM claim), then at most WATCH_AFTER s of observation for the result
line. Log code GL-KEYPAIR-NUDGE (error database VPN-SET-104 / 005-005-104). Lua twin: lua/gl_nudge.lua (same names, constants,
statuses and log lines).

a12-43 (plug -39/-40/-41 P4/P8, 27 boots, private/p4-compare-20261117.md; owner priority: no connectivity losses): from QUIET_FROM s of
uptime GL's own start window runs (its vpn-failover-watcher startup-connecting-timeout fired at 77-82 s, then tunnel-switch.sh rotates
the profiles). Every product action on wgclient1 inside or near that window made GL's rotation worse (-40 nudge at 96-102 s: 4 of 5
rotations 'no working tunnel found'; -41 netifd re-kick at 68 s: 207 s outage), while -39 without any action lost 11-12 s. So the
nudge runs only BEFORE QUIET_FROM; from then on nothing touches the tunnel (one line 'not nudged', the watch keeps observing). A GL
rotation seen by the watch is observed to its end, untouched: one line when it starts ('SKIPPED ... the devices have no VPN internet
until it ends') and one when it ends ('GL tunnel-switch ended at N s'), each once per boot (RAM claim ROTATION_SEEN), so the outage is
visible in the journal."""
import os
import re
import subprocess
import time

WINDOW=240                       # s of uptime: kmwan ends at ~130-145 s; later the boot is over
POLL=2                           # s between two observations
WATCH_AFTER=20                   # s of observation after the nudge (the result line)
PASSES=WINDOW//POLL              # bound of the loop independent of the clock
STATE_DIR='/tmp/wireguard'       # GL wgclient proto: <if>_state ('connecting'/'connected'), <if>_boot (touched at setup)
HANDLER='/etc/hotplug.d/wireguard/ifup.sh'
CLAIM='/tmp/homensai-gl-nudge.claim'   # RAM: one nudge per boot (mkdir is atomic in both twins)
IFACE=re.compile(r'wgclient[1-9][0-9]{0,3}\Z')
_HS=re.compile(r'\S+\t([0-9]{1,12})\Z')
# a12-41 (plug -40 8365/8366, NIGHT-REPORT 22:55: the nudge at 96-99 s brought wgclient1 up in the middle of GL's own rotation, which
# started at ~52 s - before the uplink - and then failed every client: 44-47 s outages): while GL's tunnel-switch.sh runs (its process
# or one of its locks /var/run/tunnel-switch*.lock) neither the nudge nor the WG-SEED re-kick touches the tunnel; a rotation seen in
# this boot ends the nudge watch for the boot (GL finishes it, then GL runs the tunnel as before).
SWITCH='tunnel-switch.sh'
SWITCH_DIR='/var/run'
KMWAN='/sbin/hotplug-call kmwan'
WGHOT='/sbin/hotplug-call wireguard'
FILE_MAX=4096
QUIET_FROM=75                    # a12-43: s of uptime from which GL's own start window runs: nothing of ours touches wgclient1
ROTATION_SEEN='/tmp/homensai-gl-rotation.seen'   # a12-43: RAM claim, the rotation lines are written once per boot
ROTATION_WATCH=120               # a12-43: an UP tunnel is still watched until this uptime (GL's watcher fired at 77-82 s +8 s grace)


def parse(state_text,boot,handshakes_text,status_text,ps_text,switch_lock=False):
    """Raw reads -> observation {'state','boot','handshake','up','kmwan','wg_hotplug','switching'}. Pure (shared cases with the Lua twin).
    a12-41: switching = GL's tunnel-switch.sh runs (ps) or holds a lock (switch_lock)."""
    state=state_text.strip() if isinstance(state_text,str) and len(state_text)<=FILE_MAX else None
    hs=False
    if isinstance(handshakes_text,str) and len(handshakes_text)<=65536:
        for line in handshakes_text.split('\n'):
            found=_HS.fullmatch(line.rstrip('\r'))
            if found and int(found.group(1))>0:hs=True
    up=isinstance(status_text,str) and re.search(r'"up":\s*true',status_text) is not None
    ps=ps_text if isinstance(ps_text,str) else ''
    return {'state':state or None,'boot':boot is True,'handshake':hs,'up':up,'kmwan':KMWAN in ps,'wg_hotplug':WGHOT in ps,
            'switching':switch_lock is True or SWITCH in ps}


def decide(obs):
    """-> 'UP' (netifd reports it up: nothing to do), 'SWITCHING' (a12-41: GL's rotation runs: never touched), 'NUDGE' (every
    condition holds) or 'WAIT'. Pure."""
    if not isinstance(obs,dict):return 'WAIT'
    if obs.get('switching') is True:return 'SWITCHING'
    if obs.get('up') is True:return 'UP'
    if (obs.get('state')=='connecting' and obs.get('boot') is True and obs.get('handshake') is True
            and obs.get('kmwan') is True and obs.get('wg_hotplug') is not True):return 'NUDGE'
    return 'WAIT'


def _read(path):
    try:
        with open(path,'r',encoding='utf8',errors='replace') as handle:return handle.read(FILE_MAX+1)
    except OSError:return None


def _run(argv):
    try:return subprocess.run(argv,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=5,check=False).stdout.decode('utf8','replace')
    except (OSError,subprocess.SubprocessError,ValueError):return None


def switch_lock():
    """a12-41: one of GL's tunnel-switch locks exists (/var/run/tunnel-switch*.lock). Read-only, never raises (any doubt: True)."""
    try:return any(name.startswith('tunnel-switch') and name.endswith('.lock') for name in os.listdir(SWITCH_DIR))
    except FileNotFoundError:return False
    except OSError:return True


def switching():
    """a12-41: GL's tunnel-switch.sh runs or holds a lock now. Read-only, never raises (any doubt: True). Lua: switching."""
    try:return switch_lock() or SWITCH in (_run(['ps','w']) or '')
    except Exception:return True  # noqa: BLE001


def observe(iface):
    """Read-only observation of one GL WireGuard client (files of GL's proto, wg, netifd, ps). Never raises."""
    try:
        return parse(_read(os.path.join(STATE_DIR,iface+'_state')),os.path.exists(os.path.join(STATE_DIR,iface+'_boot')),
                     _run(['wg','show',iface,'latest-handshakes']),_run(['ubus','-t','3','call','network.interface.'+iface,'status']),
                     _run(['ps','w']),switch_lock())
    except Exception:return parse(None,False,None,None,None)  # noqa: BLE001


def claim():
    """True once per boot (RAM directory claim). Never raises."""
    try:
        os.mkdir(CLAIM);return True
    except OSError:return False


def release():
    """a12-41 (Nano round 9, E claim-before-spawn): a spawn that failed gives the claim back (a later WAN watcher may still nudge).
    Never raises. Lua: release."""
    try:os.rmdir(CLAIM)
    except OSError:pass


def spawn(iface):
    """GL's own handler with the event variables, detached; True when started. The interface name is checked (no shell)."""
    if not isinstance(iface,str) or not IFACE.fullmatch(iface):return False
    try:
        env=dict(os.environ,ACTION='KEYPAIR-CREATED',ifname=iface)
        subprocess.Popen(['/bin/sh',HANDLER],env=env,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                         start_new_session=True,close_fds=True)
        return True
    except (OSError,ValueError):return False


def wg_member(backend):
    """The WireGuard client of the saved pair ({'id','interface'}) or None. Never raises."""
    try:
        for member in backend.carry_pair():
            if isinstance(member,dict) and isinstance(member.get('interface'),str) and IFACE.fullmatch(member['interface']):return member
    except Exception:pass  # noqa: BLE001
    return None


def poll_passes():
    """a12-48 (H5, stand switch lab.gl_nudge_poll; default 2 s): -> (poll seconds, passes); the default is exactly POLL / PASSES (read at
    the call, so a test that patches them still sees them). Lua: poll_passes."""
    try:
        import lab_switch
        if lab_switch.is_default('gl_nudge_poll'):return POLL,PASSES
        poll=lab_switch.get('gl_nudge_poll')
        if type(poll) is not int or poll<1:return POLL,PASSES  # Nano review of -48 (X2): only a whole second count (lab_switch checks it)
        return poll,WINDOW//poll
    except Exception:return POLL,PASSES  # noqa: BLE001


def rotation(iface,now,allowed,log,uptime,sleep):
    """a12-43: GL's tunnel-switch rotates the servers: never touched. Once per boot (ROTATION_SEEN) one line at its start and one at its
    end; between them the watch only observes (POLL steps, the gate re-read, bounded by WINDOW and PASSES). -> 'switching' (the end was
    seen, or another watcher observes it) | 'stop' | 'window'. Never raises. Lua: rotation."""
    try:
        poll,passes=poll_passes()  # a12-48 H5
        try:os.mkdir(ROTATION_SEEN)
        except OSError:return 'switching'
        log('GL-KEYPAIR-NUDGE: %s SKIPPED: GL tunnel-switch or its route-policy reload is running at %d s; GL finishes it untouched, the devices have no '
            'VPN internet until it ends'%(iface,int(now)))
        for _ in range(passes):
            sleep(poll)
            now=float(uptime())
            if now>WINDOW:return 'window'
            if allowed() is not True:return 'stop'
            if switching() is False:
                obs=observe(iface)
                log('GL-KEYPAIR-NUDGE: %s GL tunnel-switch ended at %d s (netifd %s, GL state %s)'%(
                    iface,int(now),'up' if obs.get('up') is True else 'not up',obs.get('state') or '-'))
                # a12-45 (Nano round 12 finding 7): the claim covers ONE rotation (one observer at a time); a later rotation of the same
                # boot is observed and logged again by the next watch
                try:os.rmdir(ROTATION_SEEN)
                except OSError:pass
                return 'switching'
        return 'window'
    except Exception:return 'switching'  # noqa: BLE001


def watch(backend,allowed,log,uptime,sleep=None):
    """The Stop boot loop (pair_auto.carry_watch when the gate says BOOT-CARRY-NOT-WANTED). allowed() re-reads the gate; log(text)
    writes our log line; uptime() seconds; sleep(seconds). -> 'no-wg' | 'no-gl' | 'up' | 'stop' | 'window' | 'claimed' | 'spawn-failed' |
    'nudged-up' | 'nudged-not-up' | 'switching' | 'quiet' | 'error'. Never raises. a12-43: the nudge only before QUIET_FROM; 'quiet' =
    the nudge would have run in GL's window and did not; 'switching' = GL's rotation was observed (rotation()).
    a12-40: the results are lower-case loop outcomes for the caller and the tests, NOT diagnostic codes: they are never shown on the
    page or written to a log (the only log code is GL-KEYPAIR-NUDGE, router-only, router/tests/errdb_router_codes.json), so the page
    coverage test (router/tests/test_error_coverage_ui.js) does not take them for codes without a row (CI a1240p4-4c9ade26).
    a12-40 (Nano round 9, E nudge-statedir-once): GL's /tmp/wireguard is checked on EVERY pass of the window, not once at entry: on the
    target boots GL's proto creates it only when it sets up wgclient (after our watcher started); 'no-gl' = never seen in the window."""
    sleep=sleep or time.sleep
    try:
        poll,passes=poll_passes()  # a12-48 H5 (default: POLL and PASSES)
        member=wg_member(backend)
        if member is None:return 'no-wg'
        iface=member['interface']
        gl_seen=False;quiet=False;seen_up=False
        for _ in range(passes):
            now=float(uptime())
            if seen_up and now>=ROTATION_WATCH:return 'up'
            if now>WINDOW:return 'up' if seen_up else ('quiet' if quiet else 'window') if gl_seen else 'no-gl'
            if allowed() is not True:return 'stop'
            if not os.path.isdir(STATE_DIR):   # GL's proto has not set up any client YET in this boot: re-checked every pass
                sleep(poll);continue
            gl_seen=True
            obs=observe(iface)
            verdict=decide(obs)
            if verdict=='SWITCHING':return rotation(iface,now,allowed,log,uptime,sleep)
            if verdict=='UP' or seen_up:
                # a12-43: netifd up = nothing to do, but GL's watcher may still rotate (its state 'connecting'): observed to ROTATION_WATCH
                seen_up=True;sleep(poll);continue
            if verdict=='NUDGE':
                if now<QUIET_FROM:break
                if not quiet:
                    quiet=True
                    log('GL-KEYPAIR-NUDGE: %s not nudged at %d s: the GL start window runs from %d s; GL finishes its start untouched'%(iface,int(now),QUIET_FROM))
            sleep(poll)
        else:return 'up' if seen_up else ('quiet' if quiet else 'window') if gl_seen else 'no-gl'
        if allowed() is not True:return 'stop'  # a12-41 (E nudge-gate-before-spawn): a Start during the probes of observe()
        if switching():                         # a12-41: GL's rotation began during the probes
            return rotation(iface,now,allowed,log,uptime,sleep)
        if float(uptime())>=QUIET_FROM:         # a12-43: the probes took us into GL's window
            log('GL-KEYPAIR-NUDGE: %s not nudged at %d s: the GL start window runs from %d s; GL finishes its start untouched'%(iface,int(float(uptime())),QUIET_FROM))
            return 'quiet'
        if not claim():return 'claimed'         # one nudge per boot
        if not spawn(iface):
            release()  # a12-41 (E claim-before-spawn)
            log('GL-KEYPAIR-NUDGE: %s SPAWN-FAILED at %d s'%(iface,int(now)));return 'spawn-failed'
        log('GL-KEYPAIR-NUDGE: %s handshake, GL state connecting, _boot, netifd not up, kmwan hotplug running: GL handler ifup.sh '
            'KEYPAIR-CREATED started at %d s (%s)'%(iface,int(now),member.get('id') or '?'))
        start=now
        for _ in range(WATCH_AFTER//poll+1):
            if float(uptime())-start>WATCH_AFTER:break
            if allowed() is not True:return 'stop'  # a12-41 (E nudge-gate-after-spawn): the gate is re-read every pass here too
            obs=observe(iface)
            if obs.get('up') is True:
                log('GL-KEYPAIR-NUDGE: %s UP at %d s (GL state %s)'%(iface,int(float(uptime())),obs.get('state') or '-'));return 'nudged-up'
            sleep(poll)
        obs=observe(iface)
        log('GL-KEYPAIR-NUDGE: %s NOT-UP after %d s (GL state %s)'%(iface,WATCH_AFTER,obs.get('state') or '-'))
        return 'nudged-not-up'
    except Exception:return 'error'  # noqa: BLE001
