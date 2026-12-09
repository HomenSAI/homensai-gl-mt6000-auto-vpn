"""Explicit two-channel Auto with router-bound IPv4 evidence, never a LAN proof.

Intent is volatile: reboot/process recovery never silently resumes Auto. Profile
ownership and the rolling retry budget survive a crash. Existing native journal,
Stop revision, independent procd recovery and bounded per-transition leases stay
authoritative. No system routing, credentials or profile selection are imported.
"""
import copy
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import tempfile
import takeover_journal
import threading
import time
import uuid

MODE = 'router-probed-ipv4'
# a12-34 (install of -33, 15.11 19:10: the first Start after the install failed VENDOR-WORKER-BUSY, its transient retry 3 s later
# VENDOR-WORKER-QUIET-UNVERIFIED -> FAILED; the stand's own retry 28 s later passed): GL's worker not proven quiet right after a busy
# spell is the same passing state, retried inside TRANSIENT_START_SECONDS of the request like BUSY, then failed as before. Lua: pair.lua.
TRANSIENT_START = ('VENDOR-WORKER-BUSY', 'VENDOR-SETTLING', 'OBSERVATION-STALE', 'VENDOR-WORKER-QUIET-UNVERIFIED')  # retried, not terminal
TRANSIENT_START_SECONDS = 90
TERMINAL = {'STOPPED', 'FAILED'}
INTERFACES = {'wgclient1': 'wgclient', 'ovpnclient1': 'ovpnclient'}


def require_running(revision):
    import native_switch as n
    n.require_control_revision(revision)
    if n.STOP:
        raise n.Refused('CLIENT-STOP')


def quiet(seconds, revision=None):
    import native_switch as n
    from native_platform import wait_quiet
    from mt3000_manual_platform import _workers
    last=[0.0]
    def sample(end):
        if revision is not None:
            require_running(revision)
        now=time.monotonic()
        if now-last[0]>=4:
            n.publish({'state':'ARMED' if revision else 'RESTORING','reason':'PAIR-CONNECTING' if revision else 'PAIR-CLEANUP',
                       'mode':'continuous-pair','proof_scope':MODE,'blockers':[]})
            last[0]=now
        return _workers(end)
    wait_quiet(seconds,sample=sample)


# a12-72d (A4, stand -72c 24.11 and -72 23.11: after a boot the GL vendor worker was busy for 4-10 minutes and a Start cycled STARTING -> quiet 20 s
# refused -> cleanup ROLLED-BACK -> STOPPED every ~35 s, the session acquiring the guard and writing its state every time): a Start whose vendor worker
# is ALREADY busy waits for it BEFORE it acquires anything (no STARTING record, no guard, no clients, no cleanup to roll back), at most PRE_QUIET_SECONDS
# per tick; the refusal is the transient VENDOR-WORKER-BUSY the tick already retries inside TRANSIENT_START_SECONDS (ARMED PAIR-WAITING-VENDOR).
# A quiet worker (the normal case) costs one read. An unreadable worker state is no evidence of busy: the old path decides. Lua: net.pre_quiet.
PRE_QUIET_SECONDS = 20
PRE_BUSY = {}


def quiet_before_acquire(request):
    import native_switch as n
    from native_platform import wait_quiet
    from mt3000_manual_platform import _workers
    try:
        row=_workers(time.monotonic()+2)
        busy=row.get('busy') if isinstance(row,dict) and row.get('verified') is True else None
        if type(busy) is not int or busy<=0:return
    except Exception:return  # noqa: BLE001 - unknown is not busy
    now=time.monotonic()
    if PRE_BUSY.get('seen') is None or now-PRE_BUSY['seen']>120:PRE_BUSY['since']=now
    PRE_BUSY['seen']=now
    last=[0.0]
    def sample(end):
        require_running(request['revision'])
        t=time.monotonic()
        if t-last[0]>=4:
            n.publish({'state':'ARMED','mode':'continuous-pair','proof_scope':MODE,'reason':'PAIR-WAITING-VENDOR','blockers':['VENDOR-WORKER-BUSY']})
            last[0]=t
        return _workers(end)
    try:wait_quiet(PRE_QUIET_SECONDS,sample=sample)
    except ValueError:
        if PRE_BUSY.get('logged') is not True or now-PRE_BUSY.get('logged_at',0)>=60:
            PRE_BUSY['logged']=True;PRE_BUSY['logged_at']=now
            try:
                from mt3000_manual_platform import busy_names
                holders=busy_names(time.monotonic()+2)
            except Exception:holders=[]  # noqa: BLE001
            _log('PAIR-WAITING-VENDOR VPN-PAIR-163 (005-001-163): the GL vendor worker has been busy for %d s (%s); the Start waits before it acquires anything (no session, no guard, no client touched)'
                 %(int(now-PRE_BUSY['since']),', '.join(holders) if holders else 'not named'))
        raise
    PRE_BUSY.clear()


def paths():
    from agent import RUNTIME, PERSIST
    return RUNTIME / 'pair-auto-control.json', PERSIST / 'pair-auto-state.json'


# F-155-4 (fault matrix 08.11.2026): flash full (ENOSPC) or read-only (EROFS). The recovery after a power cut and the owner's
# Stop end a session by writing STOPPING, then STOPPED; with an unwritable flash the record stayed RUNNING for good (the
# nft guard was gone with the power cut, the Stop answered STOP-UNCONFIRMED, the Lua supervisor restarted every 5 s). Now
# a record that ENDS or HOLDS a session (ENDING) is kept in RAM when its flash write fails: read_state() prefers it for the
# same session, the status names STORAGE_CODE, the next successful flash write removes it. A starting or running record
# is never RAM-only (its owned clients and flags must survive a power cut): its failed write still raises. Lua: pair.save.
RAM_STATE = 'pair-auto-state.ram.json'
STORAGE_CODE = 'PAIR-STATE-FLASH-UNWRITABLE'
ENDING = ('STOPPING', 'STOPPED', 'HELD', 'FAILED')
_storage_logged = [False]


def read_state():
    from agent import RUNTIME, read_json
    _, path = paths()
    if path.is_symlink():
        raise ValueError('PAIR-STATE-UNVERIFIED')
    data = _checked(read_json(path, {}))
    try:
        ram = _checked(read_json(RUNTIME / RAM_STATE, {}))
    except (OSError, ValueError):
        ram = {}  # flash stays the source of truth; a damaged RAM copy is ignored
    if ram and ram.get('phase') in ENDING and ram.get('storage_error') == STORAGE_CODE and (not data or data['id'] == ram['id']):
        return ram
    return data


def _checked(envelope):
    from agent import checksum
    if not envelope:
        return {}
    data = envelope.get('data') if isinstance(envelope, dict) else None
    from pair_interfaces import state as state_interfaces
    try:managed=state_interfaces(data) if isinstance(data,dict) else {}
    except (ValueError,TypeError):raise ValueError('PAIR-STATE-UNVERIFIED') from None
    if (not isinstance(data, dict) or envelope.get('sha256') != checksum(data)
            or not isinstance(data.get('phase'), str)
            or data.get('phase') not in {'STARTING', 'RUNNING', 'STOPPING', 'HELD', 'STOPPED', 'FAILED'}
            or not isinstance(data.get('id'), str) or not __import__('re').fullmatch('[a-f0-9]{32}', data['id'])
            or not isinstance(data.get('owned'), list) or any(not isinstance(x,str) for x in data['owned'])
            or len(data['owned']) != len(set(data['owned']))
            or any(x not in managed for x in data['owned'])
            or not isinstance(data.get('before_flags'), dict) or set(data['before_flags']) != set(managed)
            or any(x not in ('0', '1') for x in data['before_flags'].values())
            or not isinstance(data.get('network_identity'), str) or not __import__('re').fullmatch('[a-f0-9]{64}', data['network_identity'])):
        raise ValueError('PAIR-STATE-UNVERIFIED')
    if 'protected_static' in data and (not isinstance(data['protected_static'],dict) or set(data['protected_static'])!={'firewall'}
            or not isinstance(data['protected_static']['firewall'],str) or not re.fullmatch('[a-f0-9]{64}',data['protected_static']['firewall'])):
        raise ValueError('PAIR-STATE-UNVERIFIED')
    if any(key in data for key in ('kept','kept_flags','kept_at','kept_tx')):
        # the boot handover (boot_keep): only on a STOPPED session, owned clients with their flags before the session;
        # kept_tx: kept for the restart Start after this supervisor's forward resume of that transaction (no boot)
        kept,flags,at=data.get('kept'),data.get('kept_flags'),data.get('kept_at')
        tx=data.get('kept_tx')
        if (data['phase']!='STOPPED' or not isinstance(kept,list) or not kept or len(kept)!=len(set(map(str,kept)))
                or ('kept_tx' in data and (not isinstance(tx,str) or not re.fullmatch('[a-f0-9]{32}',tx)))
                or any(not isinstance(x,str) or x not in managed for x in kept) or not isinstance(flags,dict)
                or set(flags)!=set(kept) or any(v not in ('0','1') for v in flags.values())
                or type(at) not in (int,float) or not math.isfinite(at) or at<0):
            raise ValueError('PAIR-STATE-UNVERIFIED')
    if 'clients_kept' in data:
        # Option A (release_clients): the clients an owner Stop left as they were; only on a STOPPED session
        kept=data['clients_kept']
        if (data['phase']!='STOPPED' or not isinstance(kept,list) or any(not isinstance(x,str) or x not in managed for x in kept)
                or len(kept)!=len(set(kept))):
            raise ValueError('PAIR-STATE-UNVERIFIED')
    if 'handover' in data:
        # the boot handover on the reserve (boot_handover): only on a STOPPED session, its own order and policy;
        # readopt (RN, reserve_readopt): true when the session left the reserve route to its re-adopted successor
        h=data['handover']
        # fallback (a12-70, A70-HANG B): true when the hold fallback handed the proven reserve over (fallback_handover)
        if (data['phase']!='STOPPED' or not isinstance(h,dict) or set(h)-{'readopt','fallback'}!={'tx','order','policy_hash','at'}
                or ('readopt' in h and h['readopt'] is not True) or ('fallback' in h and h['fallback'] is not True)
                or not isinstance(h['tx'],str) or not re.fullmatch('[a-f0-9]{32}',h['tx']) or h['policy_hash']!=data.get('policy_hash')
                or not isinstance(h['order'],list) or h['order']!=data.get('order')
                or type(h['at']) not in (int,float) or not math.isfinite(h['at']) or h['at']<0):
            raise ValueError('PAIR-STATE-UNVERIFIED')
    if 'manual_hold' in data and data['manual_hold'] not in ('source','target'):raise ValueError('PAIR-MANUAL-HOLD-UNVERIFIED')
    if 'manual_hold_source' in data and data['manual_hold_source'] not in ('manual','test','programmatic','unknown'):raise ValueError('PAIR-MANUAL-HOLD-UNVERIFIED')
    if 'policy_roles' in data:
        from pair_policy import validate
        try:validate(data['policy_roles'],data.get('order'))
        except (ValueError,TypeError):raise ValueError('PAIR-STATE-UNVERIFIED') from None
    if 'selected_policy' in data:
        selected=data['selected_policy']
        from pair_policy import role
        if (not isinstance(selected,dict) or set(selected)!={'role','order','hash','since'}
                or selected.get('hash')!=data.get('policy_hash') or selected.get('role') not in ('source','target')
                or type(selected.get('since')) not in (int,float) or not math.isfinite(selected['since']) or selected['since']<=0
                or role(data.get('policy_roles'),selected.get('order'))!=selected['role']):raise ValueError('PAIR-STATE-UNVERIFIED')
    if 'manual_selection' in data:
        from failure_diagnosis import profile_identity
        selected=data['manual_selection']
        if (not isinstance(selected,dict) or set(selected)!={'request_id','role','order','hash','vendor_identity','profiles'}
                or not isinstance(selected.get('request_id'),str) or not re.fullmatch('[a-f0-9]{32}',selected['request_id'])
                or selected.get('role') not in ('source','target') or selected['role']!=data.get('manual_hold')
                or not isinstance(selected.get('order'),list) or selected['hash']!=data.get('policy_hash')
                or len(selected['order'])!=len(data.get('order',[])) or set(selected['order'])!=set(data['order'])
                or not isinstance(selected.get('vendor_identity'),str) or not re.fullmatch('[a-f0-9]{64}',selected['vendor_identity'])
                or not isinstance(selected.get('profiles'),dict) or set(selected['profiles'])!={'source','target'}
                or any(not isinstance(selected['profiles'][key],dict) or profile_identity(selected['profiles'][key])!=selected['profiles'][key]
                       for key in ('source','target'))):
            raise ValueError('PAIR-STATE-UNVERIFIED')
    return data


# a12-24 review G1: the RAM mark {boot_id, id} of the session record written RUNNING in THIS boot (a record still RUNNING from the
# boot before a power cut has none). carry_session_phase counts RUNNING only with it. Lua: pair.SESSION_RUN_FILE
SESSION_RUN_FILE = 'carry-session-run.json'


def _session_run_mark(state):
    if state.get('phase') != 'RUNNING':
        return
    try:
        from agent import RUNTIME, atomic_json
        atomic_json(RUNTIME / SESSION_RUN_FILE, {'boot_id': carry_boot_id(), 'id': state.get('id')})
    except Exception:  # noqa: BLE001 -- the mark only ever makes the own carry wait longer
        pass


def save(state):
    from agent import RUNTIME, atomic_json, checksum
    data = {k: v for k, v in state.items() if k != 'storage_error'}
    try:
        atomic_json(paths()[1], {'data': data, 'sha256': checksum(data)})
    except OSError as error:
        if data.get('phase') not in ENDING or not storage_error(error):
            raise
        ram = dict(data, storage_error=STORAGE_CODE)
        atomic_json(RUNTIME / RAM_STATE, {'data': ram, 'sha256': checksum(ram)})
        state['storage_error'] = STORAGE_CODE
        if not _storage_logged[0]:
            _storage_logged[0] = True
            _log('%s: %s kept in RAM (%s)' % (STORAGE_CODE, data.get('phase'), getattr(error, 'strerror', None) or type(error).__name__))
        return
    state.pop('storage_error', None)
    try:
        (RUNTIME / RAM_STATE).unlink()
    except FileNotFoundError:
        pass
    except OSError:
        pass  # read_state() ignores a RAM copy of another session; the same session's next write retries
    _session_run_mark(data)


def intent():
    from agent import read_json
    row = read_json(paths()[0], {})
    if not isinstance(row, dict):
        raise ValueError('PAIR-INTENT-UNVERIFIED')
    if row and (row.get('mode') not in ('on', 'off') or not isinstance(row.get('revision'), str)
                or type(row.get('time')) not in (int, float) or not math.isfinite(row['time'])):
        raise ValueError('PAIR-INTENT-UNVERIFIED')
    return row


# Settings changed outside the app (a tunnel renamed or reordered, a stock client tidied) must not leave Auto
# off for good. The saved session is handed over to the current configuration automatically: its original record
# is archived first, interface flags are never restored over the new configuration, and a fresh Start re-reads
# everything. Bounded so that a persistent conflict still ends in a visible refusal.
READOPT_CODES = ('PAIR-EXTERNAL-NETWORK-CHANGE', 'PAIR-EXTERNAL-CONFIG-CHANGE', 'PAIR-EXTERNAL-POLICY-CHANGE',
                 'SOURCE-ORDER-MISMATCH')
READOPT_LIMIT = 3

# Owner decision 07.11.2026 ('by risk + notification', review F-32 / A9 finding 2): a RUNNING session that meets a
# change made outside the app adopts the current configuration by itself only when the change is proven to touch
# nothing but these packages (Wi-Fi, DHCP, the GL DNS page) or the network interface/address class of
# PAIR-EXTERNAL-NETWORK-CHANGE (normalized_network without the pair's interfaces; unchanged, not widened). A change of
# the VPN profiles (wireguard, ovpnclient: keys, endpoints), of the firewall, of the pair's route_policy rules
# (PAIR-EXTERNAL-POLICY-CHANGE, SOURCE-ORDER-MISMATCH), of any other package, or one whose class cannot be read
# (unreadable digest, nothing found changed) is HELD: PAIR-OUTSIDE-CHANGE-HELD, the K9 guard stays, and only the
# owner's Start (release_for_start / request -> release_session) or Stop ends it. Every decision is told: a history
# event and the status field outside_change with the class and the package names (never a value or a key), one log
# line. Lua: pair.readopt_class / pair.changed_packages.
ADOPT_PACKAGES = ('wireless', 'dhcp', 'gl-dns-v2')
ADOPT_CODE = 'PAIR-OUTSIDE-CHANGE-ADOPTED'
HOLD_CODE = 'PAIR-OUTSIDE-CHANGE-HELD'


def changed_packages(state, observed):
    """Names of the protected packages whose digest differs (same rule as changed(), one package at a time)."""
    names = sorted(name for name in state['protected'] if name != 'route_policy')
    return [name for name in names if changed(state, observed, skip=tuple(x for x in names if x != name))]


def readopt_class(state, code, now=None):
    """-> {'decision': 'ADOPT'|'HOLD', 'trigger': code, 'packages': [...], 'why': ..., 'time': now}. Never raises."""
    from pair_interfaces import state as state_interfaces
    row = {'decision': 'HOLD', 'trigger': code, 'packages': [], 'why': 'UNCLASSIFIED', 'time': time.time() if now is None else now}
    if code not in ('PAIR-EXTERNAL-NETWORK-CHANGE', 'PAIR-EXTERNAL-CONFIG-CHANGE'):
        row.update(packages=['route_policy'], why='POLICY-OR-ORDER')  # the pair's own rules or their order: the owner decides
        return row
    try:
        packages = changed_packages(state, configs(state_interfaces(state)))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        row['why'] = 'UNREADABLE'
        return row
    if code == 'PAIR-EXTERNAL-NETWORK-CHANGE':
        packages = ['network'] + packages
    row['packages'] = packages
    if not packages:
        return row  # the trigger said changed and nothing is found changed: not proven, HOLD
    lab = lab_adopt_firewall()  # a12-48 H12 (stand switch lab.adopt_firewall, default off: the firewall is held as before)
    foreign = [name for name in packages if name not in ADOPT_PACKAGES and name != 'network' and not (lab and name == 'firewall')]
    if foreign:
        row['why'] = 'FOREIGN-PACKAGES'
        return row
    row.update(decision='ADOPT', why='ADOPT-PACKAGES-ONLY')
    if lab and 'firewall' in packages:
        _lab_action('adopt_firewall', 'firewall change adopted instead of held (%s, packages %s)' % (code, ' '.join(packages)))
    return row


def lab_adopt_firewall():
    """a12-48 H12: lab.adopt_firewall (stand-only; default False). Never raises. Lua: pair.lab_adopt_firewall."""
    return _lab('adopt_firewall', False) is True


def _lab(name, default):
    """a12-48: the value of one stand switch (lab_switch.get), the given default on any doubt. Never raises."""
    try:
        import lab_switch
        value = lab_switch.get(name)
        return default if value is None else value  # Nano review of -48 (X1): as the Lua twin lab_get
    except Exception:  # noqa: BLE001
        return default


def _lab_action(name, detail, every=None):
    try:
        import lab_switch
        return lab_switch.action(name, detail, every)
    except Exception:  # noqa: BLE001
        return False


def outside_change_log(verdict, adopted_by=None):
    try:
        _log('%s: %s by %s, packages %s (%s)' % (ADOPT_CODE if verdict['decision'] == 'ADOPT' else HOLD_CODE, verdict['trigger'],
                                                 adopted_by or 'automatic', ' '.join(verdict['packages']) or '-', verdict['why']))
    except (KeyError, TypeError):
        pass


def outside_notice(verdict):
    """Owner decision 07.11.2026: the decision goes to the Telegram sender's RAM ring (telegram_state.outside_record), told
    on its next round. One local write, never the network, never raises. Lua: pair.lua's outside_notice."""
    try:
        from telegram_state import outside_record
        outside_record(verdict)
    except Exception:  # noqa: BLE001 -- a notice must never stop Auto
        pass


def readopt_allowed(now):
    from agent import RUNTIME, read_json
    try:
        ledger = read_json(RUNTIME / 'pair-readopt.json', {})
    except (OSError, ValueError):
        ledger = {}
    events = ledger.get('events', []) if isinstance(ledger, dict) else []
    # F-155-3 (fault matrix 08.11.2026): the router has no RTC; after the wall clock stepped back an adoption stamped "in the
    # future" was dropped (and lost on the next write): the 3 per 900 s budget allowed more. It counts as made now. Lua: pair.readopt_allowed.
    events = [min(x, now) for x in events if type(x) in (int, float) and math.isfinite(x) and now - x < 900] if isinstance(events, list) else []
    return events, len(events) < READOPT_LIMIT


def release_session(state, code, verdict=None, adopted_by='owner-start', handover=None):
    """verdict: readopt_class row of the automatic adoption; None for the owner's Start (recorded as such).
    adopted_by='owner-stop' (end_hold_on_stop): the owner's Stop ends the hold - no adoption, outside the readopt budget.
    handover (RN, reserve_readopt): the record of the reserve route this session leaves to its re-adopted successor; the
    journal must then be exactly that transaction, COMMITTED or HELD-ON-RESERVE (else none or ROLLED-BACK as before)."""
    import native_switch as n
    from agent import PERSIST, RUNTIME, atomic_json
    now = time.time()
    stop = adopted_by == 'owner-stop'
    if verdict is None:
        verdict = {'decision': 'STOP' if stop else 'ADOPT', 'trigger': code, 'packages': [],
                   'why': 'OWNER-STOP' if stop else 'OWNER-START', 'time': now}
        if isinstance(state.get('outside_change'), dict) and isinstance(state['outside_change'].get('packages'), list):
            verdict['packages'] = list(state['outside_change']['packages'])  # the hold's classification, no values
    events, allowed = readopt_allowed(now)
    journal = n.journal_read()
    if handover is not None:
        held = journal.get('phase') in ('COMMITTED', 'HELD-ON-RESERVE') and journal.get('tx') == handover.get('tx') and not stop
    else:
        held = journal.get('phase') in (None, 'ROLLED-BACK')
    if (not allowed and not stop) or not held:
        return False
    path = paths()[1]
    raw = path.read_bytes()
    directory = PERSIST / 'session-recovery'
    if directory.is_symlink():
        raise ValueError('PAIR-STATE-UNVERIFIED')
    directory.mkdir(mode=0o700, exist_ok=True)
    archive = directory / ('pair-' + state['id'] + ('-stop-' if stop else '-readopt-') + str(int(now)) + '.json')
    fd = os.open(str(archive), os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0), 0o600)
    with os.fdopen(fd, 'wb') as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    if archive.read_bytes() != raw:
        raise ValueError('PAIR-STATE-UNVERIFIED')
    # Review F-37 (06.11.2026): the archive's directory entry is on flash before the ownership is retired below (the
    # Lua line's write_atomic does the same); a power cut can then never keep the retirement and lose the archive.
    handle = os.open(str(directory), os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0))
    try:
        os.fsync(handle)
    finally:
        os.close(handle)
    resolved = copy.deepcopy(state)
    resolved.update(phase='STOPPED', owned=[], original_restored=False, recovery_error=None,
                    operator_resolution={'reason': 'AUTOMATIC-EXTERNAL-CHANGE-READOPT', 'time': now, 'archive': archive.name,
                                         'trigger': code, 'original_sha256': hashlib.sha256(raw).hexdigest(),
                                         'retired_owned': state.get('owned', []), 'old_flags_restored': False,
                                         'adopted_by': adopted_by, 'outside_change': verdict})
    resolved.pop('outside_change', None)
    if handover is not None:
        resolved['handover'] = dict(handover)  # STOPPED with handover: begin() of the next request adopts the reserve route
    save(resolved)
    if not stop:  # the owner's Stop adopts nothing: it never spends (nor is refused by) the 3/900 s adoption budget
        atomic_json(RUNTIME / 'pair-readopt.json', {'events': events + [now]})
    outside_change_log(verdict, adopted_by)
    if adopted_by in ('owner-stop', 'owner-start'):  # owner decision 07.11.2026: the hold the owner ended is told (class RELEASE)
        outside_notice({'decision': 'RELEASE', 'release': 'STOP' if stop else 'START', 'trigger': code, 'why': verdict.get('why'),
                        'packages': verdict.get('packages', []), 'time': now})
    return True


def end_hold_on_stop(state):
    """Owner rule 07.11.2026 (T4-A, router/tests/T4A-NOTE.md): a session HELD by an outside change stays held until the
    owner presses Stop and then Start; the Stop itself ends STOPPED. Before, the Stop only released the K9 guard
    (outside_hold) and the record stayed HELD with its readopt code - since F-32 holds a foreign route_policy change
    instead of adopting it, every Stop after such a change ended HELD. The record is retired exactly as the owner's
    Start retires it (release_session: archived, owned=[] - a profile is never stopped after an outside change), under
    the control lock, only while Auto is off and this session's Stop latch stands, with a settled journal. Lua:
    pair.end_hold_on_stop."""
    from auto_control import control_lock
    with control_lock():
        try:
            current = read_state()
        except (OSError, ValueError, KeyError, TypeError):
            return False
        if (not current or current.get('id') != state.get('id') or current.get('phase') != 'HELD'
                or current.get('recovery_error') not in READOPT_CODES or intent().get('mode') == 'on'
                or not owner_stopped(current)):
            return False
        return release_session(current, current['recovery_error'], adopted_by='owner-stop')


def readopt_running(state, request_row, revision, code, backend=None):
    """A running session met a change made outside the app: adopt the new configuration and start again by itself.
    backend (RN): on the reserve the proven reserve route is handed over to the next request (reserve_readopt)."""
    import native_switch as n
    from auto_control import control_lock, revision_locked
    from agent import RUNTIME, atomic_json
    verdict = readopt_class(state, code)
    if verdict['decision'] != 'ADOPT':
        # HOLD (owner decision 07.11.2026): the record says why under the control lock; publish_failure then writes the
        # same HELD code (no second write) and carries the class into the status. Start or Stop are the only ways out.
        with control_lock():
            try:
                pending = read_state()
            except (OSError, ValueError, KeyError, TypeError):
                pending = None
            if pending and pending.get('id') == state.get('id') and pending.get('phase') not in TERMINAL:
                pending.update(phase='HELD', recovery_error=code, outside_change=verdict)
                save(pending)
        outside_change_log(verdict)
        outside_notice(verdict)
        return False
    handover = None
    if backend is not None:
        # RN (power-cut matrix 10.11.2026): on the reserve (a COMMITTED or HELD-ON-RESERVE journal of this session) the
        # adoption hands the proven reserve route over to the next request, as the boot handover does
        try:
            handover = reserve_readopt(backend, state)
        except (n.Refused, OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
            handover = None
    with control_lock():
        current = intent()
        if (revision_locked(RUNTIME) != revision or current.get('revision') != revision or current.get('mode') != 'on'
                or current.get('id') != request_row.get('id') or not release_session(state, code, verdict, 'automatic', handover)):
            return False
        atomic_json(paths()[0], {'mode': 'on', 'revision': revision, 'time': time.time(), 'id': uuid.uuid4().hex,
                                 'request_source': current.get('request_source', 'unknown')})
    outside_notice(verdict)  # the ARMED status lasts seconds: the Telegram ring keeps the ADOPT for the next round
    n.publish({'state': 'ARMED', 'mode': 'continuous-pair', 'proof_scope': MODE, 'reason': 'PAIR-READOPTED', 'blockers': [],
               'outside_change': verdict})
    return True


def release_for_start(revision, settings, arrived):
    """The owner's Start on a session HELD only by a change made outside the app (03.11.2026, MT3000 alpha6).

    Preparation refuses any write while a session is HELD (preparation_control.guard), and the hand-over in
    request() is reached only after every preparation check passes - with a new GL client (auto unset) and the
    stock boot link back, Start refused PREPARATION-RECOVERY-REQUIRED for good. Here the same release_session
    runs first, under the control lock: the old record is archived, its interfaces are retired (flags are not
    restored over the new configuration), the journal must be absent or ROLLED-BACK and the readopt ledger
    must allow it. Nothing is started; preparation and request() follow with every check of a first Start.
    Returns None (nothing to hand over, or handed over) or a refusal code.
    """
    import native_switch as n
    from agent import PERSIST, RUNTIME, read_json, TERMS_VERSION
    from auto_control import control_lock, revision_locked
    if not isinstance(settings, dict) or settings.get('pair_auto_mode') != MODE or settings.get('terms_version') != TERMS_VERSION:
        return None
    with control_lock():
        # Stop rotates the revision under this lock: a Stop received since the Start arrived wins.
        if revision != revision_locked(RUNTIME):
            return 'CONTROL-REVISION-STALE'
        try:
            state = read_state()
            old = intent()
            stopped = read_json(PERSIST / 'native-stop.json', {})
        except (OSError, ValueError):
            return None  # the ordinary checks name it
        if not state or state.get('phase') != 'HELD' or state.get('recovery_error') not in READOPT_CODES:
            return None
        if old.get('mode') == 'on':
            return None
        epoch = stopped.get('requested') if isinstance(stopped, dict) else None
        if not isinstance(stopped, dict) or stopped.get('control_revision_failed') is True:
            return 'CONTROL-REVISION-STALE'
        # F-155-5 (fault matrix 09.11.2026): a latch stamped ahead of the wall clock (no RTC: a backward clock step; the
        # latch is at least the previous Start's marker time) says nothing about the order of this Start - the revision
        # check above already refused a Start older than the last Stop. Only a latch the clock has passed is compared.
        if type(epoch) in (int, float) and math.isfinite(epoch) and epoch >= arrived and epoch <= time.time():
            return 'STOP-SUPERSEDED-START'
        try:
            handed = release_session(state, state['recovery_error'])
        except (OSError, ValueError, KeyError, TypeError, n.Refused):
            handed = False
    return None if handed else 'PAIR-RECOVERY-REQUIRED'


def request(revision,request_source=None):
    from auto_control import control_lock, revision_locked, maintenance_blocker, own_vpn_blocker, own_claim_write
    from agent import RUNTIME, atomic_json
    with control_lock():
        # Plan item 54 (F-16): the package hooks mark their operation under this lock before they assess
        maintenance=maintenance_blocker()
        if maintenance:return {'accepted':False,'blockers':[maintenance]}
        # Fable a1280 M2: the first check of Start is far behind (preflight, preparation, raising tunnels); «Наш VPN» may be on by now.
        # Here = before a held session is handed over, and once more right before the intent is written.
        own=own_vpn_blocker()
        if own:return {'accepted':False,'blockers':[own]}
        from speed_pause import public as pause_status
        if pause_status().get('active'):return {'accepted':False,'blockers':['SPEED-BUSY']}
        if revision != revision_locked(RUNTIME):
            return {'accepted': False, 'blockers': ['CONTROL-REVISION-STALE']}
        try:
            state = read_state()
            old = intent()
        except (OSError, ValueError):
            return {'accepted': False, 'blockers': ['PAIR-STATE-UNVERIFIED']}
        if state and state.get('phase') not in TERMINAL and not (
                old.get('mode')=='on' and old.get('revision')==revision and old.get('id')==state.get('id')):
            # A session held only because settings changed outside the app is handed over automatically.
            try:
                handed=state.get('phase')=='HELD' and state.get('recovery_error') in READOPT_CODES and release_session(state,state['recovery_error'])
            except (OSError, ValueError, KeyError, TypeError):
                handed=False
            if not handed:
                return {'accepted': False, 'blockers': ['PAIR-RECOVERY-REQUIRED']}
        if old.get('mode') == 'on' and old.get('revision') == revision:
            return {'accepted': True, 'queued': True, 'already_requested': True}
        from auto_control import normalize_request_source as source_label
        own=own_vpn_blocker()
        if own:return {'accepted':False,'blockers':[own]}
        own=own_claim_write(paths()[0], {'mode': 'on', 'revision': revision, 'time': time.time(), 'id': uuid.uuid4().hex,'request_source':source_label(request_source)})  # A81-09: claim, check, write
        if own:return {'accepted':False,'blockers':[own]}
        # Owner decision 31.10.2026: the owner's own Start is remembered on flash, so Auto comes back after a power cut.
        # Under the control lock with its intent, as control_request.lua (trace conformance 04.11.2026): a marker written
        # after the lock could land behind a Stop that came in between and outlive it.
        if source_label(request_source)=='manual':
            try:
                from boot_resume import remember
                remember()
            except (OSError,ValueError):pass
    return {'accepted': True, 'queued': True, 'mode': 'continuous-pair', 'proof_scope': MODE,
            'external_lan_verified': False}


def stop_locked(revision,request_source="programmatic"):
    from agent import atomic_json
    from auto_control import normalize_request_source
    atomic_json(paths()[0], {'mode': 'off', 'revision': revision, 'time': time.time(),'request_source':normalize_request_source(request_source)})


def public_intent():
    try:
        row = intent()
    except (OSError, ValueError):
        return None
    return row if row.get('mode') == 'on' else None


def public_phase():
    """Display phase includes queued work before the supervisor consumes it."""
    try:
        requested = intent()
        state = read_state()
    except (OSError, ValueError):
        return 'UNKNOWN'
    if requested.get('mode') == 'on':
        if state.get('id') != requested.get('id') or state.get('revision') != requested.get('revision'):
            return 'STARTING'
        return state.get('phase', 'STARTING')
    if (requested.get('mode')=='off' and isinstance(requested.get('failed_request_id'),str)
            and __import__('re').fullmatch('[a-f0-9]{32}',requested['failed_request_id'])
            and isinstance(requested.get('failure_code'),str)
            and __import__('re').fullmatch('[A-Z][A-Z0-9_-]{0,95}',requested['failure_code'])
            and state.get('phase') in (None,'STOPPED','FAILED')):
        return 'FAILED'
    if state.get('phase') in ('STARTING', 'RUNNING', 'STOPPING'):
        return 'STOPPING'
    return state.get('phase')


def fail_request(request,revision,error):
    """A refused preflight is terminal, not an indefinitely queued Start."""
    import native_switch as n
    from auto_control import control_lock,revision_locked
    from agent import atomic_json,RUNTIME
    code=str(error) if isinstance(error,(n.Refused,ValueError)) and n.re.fullmatch('[A-Z][A-Z0-9_-]{0,95}',str(error)) else 'PAIR-SYSTEM-001'
    if storage_error(error):code=STORAGE_CODE  # F-155-4: a Start on a full/read-only flash is refused with its code (Lua: pair.tick)
    with control_lock():
        current=intent()
        if (revision_locked(RUNTIME)!=revision or current.get('revision')!=revision
                or current.get('mode')!='on' or current.get('id')!=request.get('id')):
            return False
        atomic_json(paths()[0],{'mode':'off','revision':revision,'time':time.time(),
                    'failed_request_id':request['id'],'failure_code':code,'request_source':current.get('request_source','unknown')})
    return True


# The ledger keeps failovers longer than the rate limit looks back: the flap damping remembers them (return_hold, option
# recovery_flap_window up to 120 min, the half-life penalty several half-lives). LEDGER_SIZE bounds the file: failovers
# older than the 15 minutes of the rate limit give way first, and return_hold never needs more (limit 10 + 5 doublings).
RATE_MEMORY = 900
LEDGER_MEMORY = 14400
LEDGER_SIZE = 15


def budget(events, now, window=900, limit=3):
    """Configurable rolling limit over at most RATE_MEMORY s; the ledger lives longer, and never resets on Start."""
    if (not isinstance(events, list) or len(events) > 16 or type(now) not in (int, float)
            or not math.isfinite(now) or any(type(x) not in (int, float) or not math.isfinite(x)
                                           or x < 0 for x in events)):
        raise ValueError('PAIR-BUDGET-UNVERIFIED')
    events = [min(x, now) for x in events]
    if type(window)is not int or not 60<=window<=900 or type(limit)is not int or not 1<=limit<=10:
        raise ValueError('PAIR-BUDGET-UNVERIFIED')
    # Keep the whole maximum window so later policy changes cannot erase attempts.
    recent = sorted(x for x in events if now - x < RATE_MEMORY)
    count=sum(now-x<window for x in recent)
    older = sorted(x for x in events if RATE_MEMORY <= now - x < LEDGER_MEMORY)
    room = max(0, LEDGER_SIZE-len(recent))
    return (older[-room:] if room else [])+recent, count < limit and len(recent)<16


# BH3-03 (bug hunt 07.11.2026): the ledger stamps are wall time and budget() clamps a stamp in the future to "now", so after
# a backward clock step (sysfixtime on the RTC-less MT3000/MT6000 starts from the newest mtime under /etc, a bad NTP
# answer) the cooldown spacing never elapsed until the wall clock caught up: every failover from a dead primary was
# refused with PAIR-RATE-LIMIT for the size of the step. Ages are now measured on the monotonic clock inside one boot: each
# charge also notes its /proc/uptime second and boot_id in RAM (CLOCK_NAME, gone after a reboot). A stamp noted in this
# boot is at least uptime-now minus uptime-then old; a stamp more than CLOCK_SKEW s in the future without a note (another
# boot, or a ledger written before this change) has an unknown age and counts as old as the current uptime - at most one
# cooldown from now (a stamp of an earlier boot is at least that old anyway). The wall age still wins when it is larger,
# so nothing waits longer than before. charge_clock gives the stamps budget() then sees; the ledger file keeps its format.
# Lua twin: pair.charge_clock / pair.effective_events / pair.clock_note (tests/budget_clock_cases.json).
CLOCK_SKEW = 120
CLOCK_NAME = 'pair-budget-clock.json'
BOOT_ID = '/proc/sys/kernel/random/boot_id'
UPTIME = '/proc/uptime'


def boot_clock():
    """(uptime seconds, boot_id) of this boot; (None, None) when /proc cannot be read. The clock of the Lua twin
    (runner.clock: /proc/uptime, CLOCK_BOOTTIME)."""
    try:
        with open(UPTIME, encoding='ascii') as f:up = float(f.read().split()[0])
        with open(BOOT_ID, encoding='ascii') as f:boot = f.read().strip()
    except (OSError, ValueError, IndexError, UnicodeDecodeError):return None, None
    if not math.isfinite(up) or up < 0 or not re.fullmatch(r'[0-9a-f-]{8,64}', boot):return None, None
    return up, boot


def charge_clock(events, record, now, uptime, boot):
    """The ledger stamps as budget() should see them: a stamp whose monotonic age (record of this boot) or unknown age
    (in the future by more than CLOCK_SKEW, no record: the current uptime) is larger than its wall age becomes now - age.
    Anything that is not a valid stamp passes unchanged (budget() refuses it as before)."""
    if not isinstance(events, list):return events
    if type(uptime) not in (int, float) or not math.isfinite(uptime) or uptime < 0 or type(now) not in (int, float) or not math.isfinite(now):
        return list(events)
    noted = {}
    if (isinstance(record, dict) and isinstance(boot, str) and boot and record.get('boot') == boot
            and isinstance(record.get('at'), list)):
        for pair in record['at']:
            if (isinstance(pair, list) and len(pair) == 2 and all(type(v) in (int, float) and math.isfinite(v) for v in pair)
                    and pair[1] >= 0):
                noted[pair[0]] = pair[1]
    out = []
    for x in events:
        if type(x) not in (int, float) or not math.isfinite(x) or x < 0:
            out.append(x);continue
        age = now - x
        if x in noted:bound = uptime - noted[x] if uptime >= noted[x] else None
        elif age < -CLOCK_SKEW:bound = uptime
        else:bound = None
        out.append(now - bound if bound is not None and bound > age else x)
    return out


def effective_events(ledger, now):
    """charge_clock over the ledger's events with this boot's clock and the RAM notes."""
    from agent import RUNTIME, read_json
    events = ledger.get('events') if isinstance(ledger, dict) else None
    uptime, boot = boot_clock()
    if uptime is None:return events
    try:record = read_json(RUNTIME/CLOCK_NAME, {})
    except (OSError, ValueError, TypeError):record = {}
    return charge_clock(events, record, now, uptime, boot)


def clock_note(events, stamp):
    """Note the uptime second of the charge `stamp` (events: the ledger's events after it). Advisory RAM file: a failure
    only loses the monotonic age of this charge, never the charge itself."""
    from agent import RUNTIME, read_json, atomic_json
    uptime, boot = boot_clock()
    if uptime is None:return
    try:
        record = read_json(RUNTIME/CLOCK_NAME, {})
        at = record.get('at') if isinstance(record, dict) and record.get('boot') == boot else None
        kept = [p for p in at if isinstance(p, list) and len(p) == 2 and p[0] in events and p[0] != stamp] if isinstance(at, list) else []
        atomic_json(RUNTIME/CLOCK_NAME, {'boot': boot, 'at': (kept+[[stamp, uptime]])[-16:]})
    except (OSError, ValueError, TypeError):pass


# Flap damping (MT3000 flap test 02.11.2026, primary 60 s down / 120 s up): the rolling attempt limit used to
# block the FAILOVER, so after three switches traffic stayed on a dead primary while every recovery still
# returned after ~70 s. Like RFC 2439/7196 route-flap damping and BFD/VRRP hold-down, leaving a failed
# primary is never limited (only the cooldown spacing bounds retries of a failed attempt); the RETURN is
# damped instead. HOLD_CAP is the longest primary stability the settings allow (recovery_settings.RANGES).
HOLD_CAP = 600
PENALTY = 1000


def halflife_hold(events, now, recovery):
    """flap_model 'halflife' (RFC 2439 penalty, study wave 3): +PENALTY per failover, halved every flap_halflife s. A
    penalty above flap_suppress damps until it falls below flap_reuse: primary_stable + halflife*log2(penalty/reuse), at
    most HOLD_CAP. Replayed from the ledger on every call, so no new state: it survives restarts and a Lua/Python
    hand-over, and an aborted failover (refunded) never counted."""
    half=recovery['flap_halflife'];stable=recovery['primary_stable'];reuse=recovery['flap_reuse']
    penalty=0.0;last=None;suppressed=False
    for stamp in sorted(x for x in events if x<=now):
        penalty=penalty*0.5**((stamp-last)/half) if last is not None else 0.0
        if suppressed and penalty<reuse:suppressed=False
        penalty+=PENALTY;last=stamp
        if penalty>recovery['flap_suppress']:suppressed=True
    if last is None:return stable
    penalty*=0.5**((now-last)/half)
    if not suppressed or penalty<reuse:return stable
    return int(min(HOLD_CAP,max(stable,stable+half*math.log(penalty/reuse,2))))


def return_hold(events, now, recovery):
    """Seconds the primary must be stably healthy before Auto returns to it.

    flap_model 'double' (default): below flap_limit failovers within flap_window minutes it is primary_stable; the
    failover that reaches the limit, and every further one, doubles it (capped at HOLD_CAP); as failovers age out of the
    window the hold decays back. 'halflife': halflife_hold. Twin: pair.lua M.return_hold (tests/flap_damping_cases.json)."""
    if recovery['flap_model']=='halflife':return halflife_hold(events,now,recovery)
    window=recovery['flap_window']*60
    count=sum(1 for x in events if 0<=now-x<window)
    excess=count-recovery['flap_limit']+1
    if excess<=0:return recovery['primary_stable']
    return min(HOLD_CAP,recovery['primary_stable']*2**min(excess,6))


# Aborted failover retry (MT3000 59-cycle primary-drop soak 03-04.11.2026, 2.1.0-alpha7, cycle 28): the failover was
# dispatched (APPLYING, ledger charged), the apply step's first diagnostic saw VENDOR-WORKER-QUIET-UNVERIFIED and the
# transaction rolled back before any switch; the charge stayed, so the next failover waited the whole cooldown spacing
# (PAIR-RATE-LIMIT, ~60 s) while the primary was dead: traffic moved after 84 s instead of 20-35 s. A failover refused
# by a transient vendor state (ABORT_REFUND_CODES) whose journal is verifiably ROLLED-BACK and never COMMITTED is not a
# switch: its charge is refunded (neither the cooldown spacing nor the flap damping counts it) and the abort is kept
# under 'aborted'. While the primary stays failed the retry waits RETRY_BASE*2^(n-1) s after the n-th consecutive abort,
# capped at max(cooldown, min_dwell): 5, 10, 20, 40, 60 s - prompt, never hot. Every vendor gate stays as it was (the
# diagnostic before the decision, assert_selection, the apply step's diagnostic and wait_quiet): a busy vendor worker
# still refuses the switch itself. Lua twin: pair.lua M.retry_wait / M.refund_abort (tests/vendor_retry_cases.json).
ABORT_REFUND_CODES = frozenset({'VENDOR-WORKER-BUSY', 'VENDOR-SETTLING', 'VENDOR-WORKER-QUIET-UNVERIFIED'})
RETRY_BASE = 5
ABORT_KEEP = 16


def abort_stamps(raw, now):
    """The ledger's 'aborted' stamps inside the 900 s ledger window, oldest first, at most ABORT_KEEP. Lenient: a
    damaged entry is dropped (the next refund writes a clean list); a missing key is no abort."""
    if not isinstance(raw, list):return []
    # BH3-03: an abort stamp more than CLOCK_SKEW s in the future predates a backward clock step; clamped to now it would
    # restart the retry backoff on every call until the clock caught up. It is dropped (its backoff is at most 60 s).
    kept = sorted(min(x, now) for x in raw if type(x) in (int, float) and math.isfinite(x) and x >= 0 and now - x < 900 and x - now <= CLOCK_SKEW)
    return kept[-ABORT_KEEP:]


def retry_wait(aborted, events, now, recovery):
    """Seconds before a failover aborted by the vendor may be dispatched again (0: now). Only the aborts after the last
    charged switch count (a completed switch ends the series)."""
    last = max(events) if events else None
    recent = [x for x in abort_stamps(aborted, now) if last is None or x > last]
    if not recent:return 0
    wait = min(max(recovery['cooldown'], recovery['min_dwell']), RETRY_BASE*2**min(len(recent)-1, 8))
    return max(0, recent[-1]+wait-now)


# a12-72c E12: the repair of a missing graph (reapply) that the child refused before it wrote anything (journal ROLLED-BACK, rtp_dispatched and
# forward_policy_touched both False) is no switch either: TRANSACTION-EXPIRED joins the refundable codes for that path only (REAPPLY_REFUND_CODES;
# the failover path keeps ABORT_REFUND_CODES). The retry spacing of the aborts (retry_wait) still paces it. Lua: pair.REAPPLY_REFUND_CODES.
REAPPLY_REFUND_CODES = ABORT_REFUND_CODES | {'TRANSACTION-EXPIRED'}
CODE_TAG = {'TRANSACTION-EXPIRED':'TRANSACTION-EXPIRED VPN-PAIR-231 (005-001-231)','VENDOR-WORKER-BUSY':'VENDOR-WORKER-BUSY VPN-SRV-042 (005-010-042)'}


def refund_abort(stamp, code, codes=None):
    """The failover charged at `stamp` was refused by `code` and rolled back before COMMITTED: drop its charge and
    remember the abort. Anything unproven (other code, journal not ROLLED-BACK by this very failure, charge not found)
    keeps the charge: the cooldown spacing then applies as before. True when refunded.
    Review 04.11.2026 (finding 6): the same VENDOR-* codes also come AFTER the switch itself (the verify wait after the
    rtp2 dispatch, wait_quiet after it): that rollback followed a real kernel switch, so the charge stays. Refunded only
    when the journal proves that nothing was written: rtp_dispatched and forward_policy_touched both exactly False."""
    from agent import PERSIST, read_json, atomic_json
    import native_switch as n
    if code not in (ABORT_REFUND_CODES if codes is None else codes) or type(stamp) not in (int, float):return False
    journal = n.journal_read()
    started = journal.get('started')
    if (journal.get('phase') != 'ROLLED-BACK' or journal.get('failure_code') != code or journal.get('confirmed') is not None
            or journal.get('pair_transition') is None or type(started) not in (int, float) or started > stamp
            or journal.get('rtp_dispatched') is not False or journal.get('forward_policy_touched') is not False):
        return False
    ledger = read_json(PERSIST/'pair-auto-budget.json', {'events': []})
    events = ledger.get('events') if isinstance(ledger, dict) else None
    if not isinstance(events, list) or stamp not in events:return False
    now = time.time()
    events = list(events);events.remove(stamp)
    row = {'events': events, 'aborted': (abort_stamps(ledger.get('aborted'), now)+[now])[-ABORT_KEEP:]}
    if ledger.get('others'):row['others'] = ledger['others']
    kept = returns_kept(ledger, now)  # a12-72e (E7): the returns stay with the file
    if kept is not None:row['returns'] = kept
    atomic_json(PERSIST/'pair-auto-budget.json', row)
    return True


# Late-switch recheck (MT3000 phase 2, 02.11.2026, 2.1.0-alpha5): a 15 s blackout of the primary was left at
# about 20 s, after the primary had already recovered at 15 s. The streak was met by three dense samples whose
# checks all ran inside the blackout (started at about 3.5/7.5/11.5 s, published about 2.5 s later), and the tick
# that read them needed a few more seconds (diagnostics, lease, kernel proof) before APPLYING; the monitor's first
# healthy sample (started at 15.5 s) arrived only while the switch was already running. Right before the failover
# commits the source is therefore looked at once more: a healthy source sample the monitor published after the
# decision's evidence, else one bounded live probe (RECHECK_SECONDS per check). Only positive health evidence
# aborts (a dead primary can never pass DNS + 2 of 3 HTTPS); a timeout, an error or an unavailable probe goes on
# with the switch exactly as before. Lua twin: pair.lua M.late_recheck (tests/late_switch_cases.json).
LATE_RECHECK_CODE = 'PRIMARY-RECOVERED-BEFORE-SWITCH'
RECHECK_SECONDS = 1
# L2 (FAST-SWITCH-2026-11-04.ru.md): the live probe of the recheck starts with the decision and runs beside the preparation
# (lease, readiness), its answer is taken right before the failover commits; the monitor's newest sample is still read
# last. Owner 05.11.2026: off until measured on a router (option parallel_recheck '1' turns it on, a saved value stays). Never
# skipped: without the parallel start (the default, no start) the old sequential probe runs.
RECHECK_WAIT = 6        # seconds at most the answer of a parallel probe is waited for; then the switch goes on, as on a timeout
# Failures the short live probe cannot see: VPN-MTU (mtu_check.py, large packets lost) passes DNS + HTTPS with small
# packets, and Auto's live probes never run the large-packet check. With such evidence only a newer healthy monitor
# sample (the monitor re-runs that check on every probe after a black hole) may stop the failover.
PROBE_BLIND_CODES = frozenset({'VPN-MTU'})
# source id -> the newest source sample stamp a recheck contradicted (memory only): the same evidence never
# starts a second decision; the monitor's next sample of the source decides again.
# ('beat', source id) -> the `since` of the run of lost heartbeats a recheck contradicted (review 04.11.2026, finding 3).
# The rule 'heartbeat' speaks on healthy monitor samples, so with ICMP filtered on the primary's targets the next sample
# was new evidence for a verdict the live probe had just refuted: a lease on flash and a probe every pass, ~8640 writes a
# day. The refutation holds for the whole run; a new run, or a failure the monitor itself sees (rule 'model'/'streak'),
# decides again.
LATE_ABORTS = {}


def good_point(point):
    return (point.get('code') is None and point.get('dns_ok') is True
            and type(point.get('https_success')) is int and point['https_success']>=2)


def newest_sample(samples, identifier, profile=None):
    """The newest sample of identifier inside its profile generation; None without one or when two samples of one
    stamp disagree (failure_diagnosis.scoped_samples)."""
    from failure_diagnosis import finite,scoped_samples
    if profile is not None:samples=scoped_samples(samples,profile)
    if not isinstance(samples,list):return None
    best=None;seen={}
    for point in samples:
        if not isinstance(point,dict) or point.get('id')!=identifier or not finite(point.get('time')):continue
        health=tuple(point.get(key) for key in ('code','dns_ok','https_success'));stamp=point['time']
        if stamp in seen and seen[stamp]!=health:return None
        seen[stamp]=health
        if best is None or stamp>best['time']:best=point
    return best


def monitor_recovered(samples, identifier, evidence, now, profile=None):
    """The monitor published a healthy sample of the source newer than the decision's evidence (not from the future)."""
    from failure_diagnosis import finite
    if not finite(evidence) or not finite(now):return False
    point=newest_sample(samples,identifier,profile)
    return point is not None and evidence<point['time']<=now and good_point(point)


def same_evidence(aborted, evidence):
    """A recheck already contradicted this very evidence (no newer source sample since)."""
    from failure_diagnosis import finite
    return finite(aborted) and finite(evidence) and evidence<=aborted


def recheck_begin(backend, selection, evidence_code, settings):
    """L2: start the live probe of late_recheck now, beside the preparation -> (thread, box), or None (not started:
    late_recheck then probes sequentially, or not at all for a PROBE_BLIND_CODES failure, as before)."""
    check=getattr(backend,'recheck',None)
    if settings.get('parallel_recheck') not in (True,'1') or check is None or evidence_code in PROBE_BLIND_CODES:return None
    box={}
    def run():
        try:box['healthy']=check(selection['source']['id'],RECHECK_SECONDS)
        except Exception:box['healthy']=None  # any failure of the last look goes on with the switch
    thread=threading.Thread(target=run,daemon=True)
    try:thread.start()
    except RuntimeError:return None
    return thread,box


def late_recheck(backend, selection, evidence, evidence_code=None, parallel=None):
    """The last look at the source before a failover commits: (code, how) or None. evidence_code: the code of the
    decision's newest source sample; a PROBE_BLIND_CODES failure is never contradicted by the live probe. parallel: the
    probe recheck_begin started; its answer takes the place of a new one."""
    from agent import RUNTIME, read_json
    identifier=selection['source']['id']
    try:status=read_json(RUNTIME/'status.json',{})
    except (OSError,ValueError,TypeError):status={}
    if isinstance(status,dict) and monitor_recovered(status.get('samples',[]),identifier,evidence,time.time(),selection['source']):
        return LATE_RECHECK_CODE,'monitor'
    if parallel is not None:
        parallel[0].join(RECHECK_WAIT)
        return (LATE_RECHECK_CODE,'probe') if parallel[1].get('healthy') is True else None
    check=None if evidence_code in PROBE_BLIND_CODES else getattr(backend,'recheck',None)
    if check is not None:
        try:healthy=check(identifier,RECHECK_SECONDS)
        except Exception:healthy=None  # any failure of the last look goes on with the switch
        if healthy is True:return LATE_RECHECK_CODE,'probe'
    return None


def heartbeat_row():
    """The monitor's row for channel_model.heartbeat_failed; anything unreadable is no evidence (Lua: read_json_safe)."""
    from agent import RUNTIME, read_json
    from channel_model import WAKE_NAME
    try:return read_json(RUNTIME/WAKE_NAME,{})
    except (OSError,ValueError,TypeError):return None


def plane_row():
    """a12-70: the monitor's data-plane row for channel_model.plane_failed; anything unreadable is no evidence."""
    from agent import RUNTIME, read_json
    from channel_model import PLANE_NAME
    try:return read_json(RUNTIME/PLANE_NAME,{})
    except (OSError,ValueError,TypeError):return None


def reserve_dead(settings,journal,now,samples=None):
    """a12-71 (E3; Nano review p71c): the live verdict "the carrying reserve carries nothing" (channel_model.plane_dead_target) with the same
    two conditions as plane_failed: no WAN outage (server_pick.wan_ok: no uplink = no verdict) and a fresh failed full probe of the reserve in
    the monitor's samples (given, else status.json). Observation only: anything unreadable is False. Lua: pair.reserve_dead."""
    import channel_model as CM
    if not CM.plane_on(settings) or not isinstance(journal,dict):return False
    try:
        if samples is None:
            from agent import RUNTIME, read_json
            status=read_json(RUNTIME/'status.json',{})
            samples=status.get('samples',[]) if isinstance(status,dict) else []
        try:
            import server_pick as S
            wan=S.wan_ok(_server_io())
        except Exception:wan=None  # noqa: BLE001 - unknown: no WAN verdict, the probe condition still holds
        from observation_freshness import valid_for
        return CM.plane_dead_target(plane_row(),journal.get('target'),settings,now,journal.get('source'),samples,valid_for(settings),None,wan) is True
    except Exception:return False  # noqa: BLE001 - observation only


def plane_log(selection, row):
    """One durable line per data-plane verdict (DATAPLANE-SILENT = VPN-MON-078; Lua: pair.flog_plane). Never fails."""
    from channel_model import PLANE_CODE
    def n(v):return '%d' % int(v) if type(v) in (int,float) and math.isfinite(v) else '?'
    row=row if isinstance(row,dict) else {}
    _log('%s: %s silent %s echoes, rx quiet %s s, full probe failed; reserve %s answers' % (PLANE_CODE, selection['source']['id'],
         n(row.get('silent')), n(row.get('quiet_s')), selection['target']['id']))


def decision_timing(decided, prepared, rechecked, rule, parallel):
    """The router measurement of FAST-SWITCH-2026-11-04.ru.md (how much of the preparation is removable): the stamps of
    the last decision in RAM. Measurement only, never fails."""
    from agent import RUNTIME, atomic_json
    try:atomic_json(RUNTIME/'pair-decision-timing.json',{'decided':decided,'prepared':prepared,'rechecked':rechecked,'rule':rule,'parallel':parallel})
    except (OSError,ValueError,TypeError):pass


def failover_events(events, ledger, window=None):
    """What flap damping counts (review 04.11.2026, finding 5). The ledger's events are every charge, the rate limit and the
    cooldown need them all; the return of the pair_return path, a kernel repair and a manual switch are charges too but no
    failovers, and the documented hold (240 s for two failovers in an hour) was reached by one failover and one of those.
    They are listed under 'others'. A ledger written before this key has none: every charge counts, as it did. Lua: same name.
    a12-72e (E7): of those failovers only the real flaps count (flap_events, with the ledger's 'returns'); window = flap_window in s."""
    others=ledger.get('others') if isinstance(ledger,dict) else None
    failovers=[x for x in events if x not in others] if isinstance(others,list) else events
    return flap_events(failovers,ledger_returns(ledger),window)


# a12-72e (E7, stand -72d 24.11: the return S4 took 283-364 s with primary_stable 120 s, after S5 the pair sat 5-12 min on the reserve with the reason
# PAIR-RATE-LIMIT; owner: the return follows the user's setting, the rate limit never blocks a healthy_primary return, real anti-flap protection stays):
# the damping counted EVERY failover inside flap_window (default 2 in 60 min doubled the hold), also two separate outages minutes apart. A flap is
# a primary that failed AGAIN after the traffic was returned to it: a failover counts towards the damping only when a return to the primary lies
# between the previous failover and it, no longer than flap_window before it. The first failover of an outage never counts; a flapping primary
# (fail - return - fail - return ...) is damped as before from its second failure after a return. The ledger keeps the stamps of the finished
# returns ('returns', at most RETURNS_KEEP, LEDGER_MEMORY s); a ledger written before a12-72e has none: every failover counts, as it did.
RETURNS_KEEP=16


def ledger_returns(ledger):
    """The ledger's 'returns' stamps, sorted; None when the ledger has no such list (written before a12-72e). Lua: pair.ledger_returns."""
    raw=ledger.get('returns') if isinstance(ledger,dict) else None
    if not isinstance(raw,list):return None
    return sorted(x for x in raw if type(x) in (int,float) and math.isfinite(x) and x>=0)


def flap_events(failovers,returns,window=None):
    """The failovers that are flaps: a return lies between the previous failover and this one (within `window` s before it when given).
    returns None: all (the old ledger). Lua: pair.flap_events (shared cases a1272e_cases.json 'flap')."""
    if returns is None or not isinstance(failovers,list):return failovers
    out=[];prev=None
    for f in sorted(x for x in failovers if type(x) in (int,float) and math.isfinite(x)):
        if any((prev is None or r>prev) and r<f and (window is None or f-r<=window) for r in returns):out.append(f)
        prev=f
    return out


def ledger_return(stamp):
    """Record a finished return to the primary in the ledger ('returns'); every other key stays. Never raises (a lost stamp only weakens the
    damping of the next flap). Lua: pair.ledger_return."""
    from agent import PERSIST,read_json,atomic_json
    try:
        ledger=read_json(PERSIST/'pair-auto-budget.json',{'events':[]})
        if not isinstance(ledger,dict):return  # a damaged ledger is left to its own readers (they hold the longest)
        if 'events' not in ledger:ledger=dict(ledger,events=[])  # no charge yet
        if not isinstance(ledger['events'],list):return  # damaged: never rewritten here
        kept=[x for x in (ledger_returns(ledger) or []) if 0<=stamp-x<LEDGER_MEMORY]
        atomic_json(PERSIST/'pair-auto-budget.json',dict(ledger,returns=(kept+[stamp])[-RETURNS_KEEP:]))
    except (OSError,ValueError,TypeError,AttributeError):pass


def returns_kept(ledger,now):
    """The 'returns' a ledger rewrite keeps (None: the ledger had none, the key stays absent)."""
    kept=ledger_returns(ledger)
    return None if kept is None else [x for x in kept if 0<=now-x<LEDGER_MEMORY][-RETURNS_KEEP:]


def ledger_charge(events, stamp, failover=False):
    """Write one charge: events are the budget()ed stamps before it. 'aborted' and 'others' stay with the file, so that no
    writer loses what another one recorded. Lua: pair.ledger_charge."""
    from agent import PERSIST,read_json,atomic_json
    try:ledger=read_json(PERSIST/'pair-auto-budget.json',{})
    except (OSError,ValueError):ledger={}
    if not isinstance(ledger,dict):ledger={}
    aborted=abort_stamps(ledger.get('aborted'),stamp)
    others=[x for x in ledger.get('others') if x in events] if isinstance(ledger.get('others'),list) else []
    if not failover:others.append(stamp)
    row={'events':events+[stamp]}
    if aborted:row['aborted']=aborted  # a refund of this charge must still see the earlier aborts of the series (retry_wait)
    if others:row['others']=others
    kept=returns_kept(ledger,stamp)  # a12-72e (E7): the returns stay with the file
    if kept is not None:row['returns']=kept
    atomic_json(PERSIST/'pair-auto-budget.json',row)
    clock_note(row['events'],stamp)  # BH3-03: the monotonic age of this charge


def priority_room(settings, now):
    """a12-38 (owner 16.11.2026 09:35): True while fewer than attempt_limit switches of the persistent ledger happened inside
    attempt_window (default 3 per 15 min) - the move onto the priority channel may go; False = the pause PRIORITY_LIMIT. An unreadable
    ledger pauses (fails closed). Lua: pair.priority_room."""
    from agent import PERSIST,read_json
    from recovery_settings import normalized
    recovery=normalized(settings)
    try:
        ledger=read_json(PERSIST/'pair-auto-budget.json',{'events':[]})
        return budget(effective_events(ledger,now),now,recovery['attempt_window']*60,recovery['attempt_limit'])[1] is True
    except (ValueError,TypeError,AttributeError,OSError):return False


def priority_paused(priority,room,on_reserve,on_primary,reserve_healthy):
    """a12-38: the pass would move onto the priority channel but the limit pauses it (the published reason PRIORITY_LIMIT)."""
    if priority is None or room:return False
    return bool(priority=='source' and on_reserve or priority=='target' and on_primary and reserve_healthy)


def ledger_hold(settings, now):
    """return_hold from the persistent failover ledger; an unreadable ledger holds the longest."""
    from agent import PERSIST,read_json
    from recovery_settings import normalized
    recovery=normalized(settings)
    try:
        ledger=read_json(PERSIST/'pair-auto-budget.json',{'events':[]})
        events,_=budget(effective_events(ledger,now),now,recovery['attempt_window']*60,recovery['attempt_limit'])
    except (ValueError,TypeError,AttributeError,OSError):return HOLD_CAP
    return return_hold(failover_events(events,ledger,recovery['flap_window']*60),now,recovery)


RETURN_DAMPED_LOG='PAIR-RETURN-DAMPED VPN-PAIR-404 (005-001-404)'  # a12-72e (E7): code + numeric code; Lua: pair.RETURN_DAMPED_LOG
DAMPED_NOTED={}  # process memory: (journal start, hold) already logged


def damped_note(settings,journal,hold,now):
    """a12-72e (E7): the planned return waits a damped hold longer than primary_stable (the state reason stays PAIR-RATE-LIMIT): one log line
    per journal and hold names the hold, the setting and the flaps that made it. Never raises. Lua: pair.damped_note."""
    try:
        from recovery_settings import normalized
        recovery=normalized(settings)
        if not isinstance(hold,(int,float)) or isinstance(hold,bool) or hold<=recovery['primary_stable']:return
        key=(journal.get('started') if isinstance(journal,dict) else None,int(hold))
        if DAMPED_NOTED.get('key')==key:return
        DAMPED_NOTED['key']=key
        from agent import PERSIST,read_json
        ledger=read_json(PERSIST/'pair-auto-budget.json',{'events':[]})
        events,_=budget(effective_events(ledger,now),now,recovery['attempt_window']*60,recovery['attempt_limit'])
        window=recovery['flap_window']*60
        flaps=[x for x in failover_events(events,ledger,window) if 0<=now-x<window]
        _log('%s: the return to %s waits %d s of primary stability instead of primary_stable %d s: the primary failed again after a return '
             '%d time(s) within flap_window %d min (flap_limit %d, flap_model %s); a failure of the reserve or of the walk is never held by it'
             %(RETURN_DAMPED_LOG,journal.get('source') if isinstance(journal,dict) else '?',int(hold),recovery['primary_stable'],len(flaps),
               recovery['flap_window'],recovery['flap_limit'],recovery['flap_model']))
    except Exception:pass  # noqa: BLE001 - a log line never changes the decision


# a12-37 NO BOOT FAST RETURN (owner decision 16.11.2026 ~09:27; replaces the a12-21 BOOT FAST RETURN of 13.11.2026): "the
# internet is given - keep the working channel; the move to the primary only after the stabilisation and only if the owner's
# settings choose it". After a power-on the planned return from a HEALTHY reserve waits the usual damped hold (K2: ledger_hold,
# max(primary_stable, hold)) exactly as at any other time; return_policy hold_reserve keeps a working reserve; the rescue of a
# failed reserve is unchanged. Evidence: MT3000 plug P23 on alpha12-35 (nt10-plugp233329, 16.11.2026): the one undamped return
# of the boot (a12-21) was refused KERNEL-POLICY-UNVERIFIED, spent, and the return waited the damped 600 s (rto 735.2 s).
# boot_return_hold / boot_return_now keep their signatures and always answer the hold (never 'fast'), so the a12-22 users
# (cleanup_hold_fast, boot_hold of handover_check's PRIMARY-PROVEN, boot_primary_wait) behave as without the exception:
# BOOT-CARRY-PRIMARY-WAIT only when the ledger has no damping. pair-boot-return.json is neither read nor written any more
# (boot_return_used / boot_return_mark stay for an old marker in RAM and are called by no path). Lua: pair.boot_return_*.
BOOT_RETURN_WINDOW=300
BOOT_RETURN_FILE='pair-boot-return.json'
BOOT_RETURN_STATES=('returning','spent','aborted')
BOOT_RETURN_USED=('returning','spent')
_boot_return_memo={}  # boot_id -> state in this process (a failed RAM write still spends it here)


def boot_return_hold(hold, recovery, uptime, used):
    """a12-37: the hold of the running tick's planned return is always `hold` (the damped ledger hold); no boot exception."""
    return hold


def boot_return_used():
    """True when this boot's fast return is not available: spent or under way (process memo or the RAM marker of this boot),
    a damaged marker, or no boot_id. A marker of another boot does not count. Never raises (as Lua's pcall: fail closed)."""
    try:boot=carry_boot_id()
    except Exception:return True
    if not boot or not isinstance(boot,str):return True
    if _boot_return_memo.get(boot) in BOOT_RETURN_USED:return True
    try:
        from agent import RUNTIME,read_json
        marker=read_json(RUNTIME/BOOT_RETURN_FILE,None)
    except Exception:return True
    if marker is None:return False
    if not isinstance(marker,dict) or marker.get('state') not in BOOT_RETURN_STATES:return True
    return marker.get('boot_id')==boot and marker['state'] in BOOT_RETURN_USED


def boot_return_now(hold, settings):
    """-> (hold, False): a12-37, no boot fast return; nothing is read (no uptime, no marker)."""
    return hold,False


def boot_return_mark(state, detail=None, quiet=False):
    """Record this boot's fast return ('returning', 'spent' or 'aborted'): process memo + RAM marker + one boot step line
    (none when quiet: a12-22, the boot cleanup's passes that may only hold). Never raises (a failed write keeps the memo)."""
    try:boot=carry_boot_id()
    except Exception:return
    if not boot or not isinstance(boot,str):return
    _boot_return_memo[boot]=state
    try:up=float(_uptime())
    except Exception:up=None
    if up is not None and not math.isfinite(up):up=None  # Lua: canon.float or null, never NaN in the JSON
    try:
        from agent import RUNTIME,atomic_json
        row={'boot_id':boot,'state':state,'at':up}
        if detail:row['detail']=str(detail)[:96]
        atomic_json(RUNTIME/BOOT_RETURN_FILE,row)
    except Exception:pass
    if up is not None and not quiet:  # Lua: the boot step line only with a known uptime, inside pcall
        try:boot_step('boot fast return %s%s'%(state,' '+str(detail)[:96] if detail else ''))
        except Exception:pass


# a12-22 NO RESERVE DETOUR AT THE BOOT (owner 13.11.2026: once the LAN client is online after a power cut it is never interrupted
# again). MT3000 plug P3 x2 on alpha12-20 (power cut in RESTORING): the restore had not written the journal yet, so the boot found it
# COMMITTED on the reserve. The own carry rode the healthy primary from ~70 s. At ~102 s boot_handover rebuilt the stock graph of the
# COMMITTED (reserve-first) order; the carry followed GL onto the reserve (FLOW-RESET-MOVED, 25 flows), was released there, the session
# adopted the reserve and returned to the primary ~70 s later: FLOW-RESET-DONE 92-119 LAN flows, 1.5-3.1 s client gaps at ~231 s.
# Now: (1) the owner's ONE K2 exception of the boot (the boot fast return: once per power-on within BOOT_RETURN_WINDOW, primary_stable
# instead of the damped hold, spent at the commit) is also the hold of the boot cleanup (cleanup_hold_fast) and of the handover's
# PRIMARY-PROVEN check, so the two still agree; (2) while the own carry rides the saved primary (carrier == journal source) the
# handover is refused BOOT-CARRY-PRIMARY-WAIT BEFORE the reserve-first rebuild, for at most primary_stable + BOOT_PRIMARY_SLACK s from
# the carry start. The carry keeps the LAN on the primary (no GL graph: nothing to follow) and the cleanup's finish_committed returns to
# the primary as soon as recovery_ready proves it (primary_stable s of monitor samples + a fresh probe): the restore builds the graph
# primary-first and the carry goes onto the same tunnel by SESSION-GL (no flow reset, no adoption, no later return). A primary not
# proven by then, a carry on the reserve, hold_reserve, an owner Stop or a spent fast return: today's path. Lua: pair.boot_hold /
# pair.boot_primary_wait / pair.cleanup_hold_fast.
BOOT_PRIMARY_SLACK=60
BOOT_PRIMARY_WAIT='BOOT-CARRY-PRIMARY-WAIT'
# a12-38 KEEP THE WORKING CHANNEL AT THE BOOT (owner decision 16.11.2026 ~09:50: "keep the channel that works"). MT3000 plug P23 on
# alpha12-35 (nt10-plugp233329): after the power-on our own carry gave the LAN the internet through the healthy primary (~74 s), the
# journal of before the cut was COMMITTED on the reserve and the ledger damped; the boot handover rebuilt the reserve-first graph and
# the carry followed GL onto the reserve at 124 s (FLOW-RESET-MOVED, 45 LAN flows) - only because the journal said so before the cut.
# alpha12-37 made it the rule for every damped ledger (the wait above only without damping). Now: while the own carry of this boot
# rides the journal's healthy source (the primary), the wait applies with ANY ledger, under every return policy except
# priority_channel with the reserve chosen (the journal's reserve is the owner's channel there); the cleanup accepts the working
# primary - finish_committed's verified restore (recovery_ready over primary_stable s + the fresh probe; rollback's kernel proof;
# the journal goes RESTORING -> ROLLED-BACK, nothing is erased) with hold primary_stable instead of the damped hold, not pinned by
# hold_reserve; own_step does not follow GL onto the other tunnel meanwhile. The acceptance is no channel change for the LAN (it is on
# the primary already), so the K2 damping of returns does not apply; later switches follow return_policy as usual. A primary not
# proven within primary_stable + BOOT_PRIMARY_SLACK s of the carry start, a carry on the reserve, an owner Stop: today's path.
# One line BOOT_PRIMARY_KEPT in the router log (VPN error database). Lua: pair.boot_keeps_primary / pair.boot_keeps_carry.
BOOT_PRIMARY_KEPT='BOOT-CARRY-PRIMARY-KEPT'


def boot_keeps_primary(recovery):
    """a12-38: the return policy lets the boot accept the working primary carry: all but priority_channel on the reserve.
    recovery: normalized settings. Lua: pair.boot_keeps_primary."""
    from recovery_settings import priority_role
    if _lab('boot_keep_primary',True) is not True:  # a12-48 H8 (lab.boot_keep_primary 0): the -37 path, the reserve-first rebuild
        _lab_action('boot_keep_primary','the boot does not keep the working primary carry',0)
        return False
    return priority_role(recovery)!='target'


def boot_hold(settings,now=None):
    """-> (hold, fast, damped): the damped ledger hold, or primary_stable when this boot's fast return is unused inside its window
    (boot_return_now: fast only when it shortens the damped hold). Lua: pair.boot_hold."""
    damped=ledger_hold(settings,time.time() if now is None else now)
    hold,fast=boot_return_now(damped,settings)
    return hold,fast,damped


def boot_primary_wait(backend,state,journal,context):
    """a12-22: True while boot_handover waits for the primary proof instead of building the reserve-first graph: the own carry of
    this boot rides the journal's healthy source, no owner Stop, inside BOOT_RETURN_WINDOW and primary_stable + BOOT_PRIMARY_SLACK s
    from the carry start. a12-38: with any ledger (damped or not) and under every return policy but priority_channel on the reserve
    (boot_keeps_primary). Read-only, never raises. Lua: pair.boot_primary_wait."""
    try:
        from pair_policy import current_role
        from recovery_settings import normalized
        if context is None or not isinstance(state,dict) or not isinstance(journal,dict):return False
        if current_role(journal)!='target' or context['session_order']!=state.get('order'):return False
        source=journal.get('source')
        marker=carry_marker()
        if not (isinstance(marker,dict) and marker.get('own') is True and isinstance(source,str) and source
                and marker.get('carrier')==source):return False
        if owner_stop(state) is not False:return False
        settings=backend.policy().get('settings',{})
        recovery=normalized(settings)
        if not boot_keeps_primary(recovery):return False
        up=float(_uptime());own_at=marker.get('own_at')
        # a12-40 (Nano round 9, boot-return-window-cap): the CARRY START must lie in the boot window, not the current uptime: with
        # primary_stable > ~226 s (preset 300) the acceptance of the working primary could never finish before uptime 300 s and the
        # LAN was moved to the reserve-first rebuild. Bound: carry start <= BOOT_RETURN_WINDOW, wait < primary_stable + slack.
        if not math.isfinite(up) or up<0:return False
        if type(own_at) not in (int,float) or not 0<=own_at<=BOOT_RETURN_WINDOW:return False
        if not 0<=up-own_at<recovery['primary_stable']+BOOT_PRIMARY_SLACK:return False
        # the carry has no GL graph to follow while it waits: only a healthy primary is worth the wait, a failing one takes
        # today's reserve-first rebuild at once (the carry follows GL onto the reserve)
        return backend.health(source) is True  # a12-38: no damped-ledger exit any more (was: boot_hold <= primary_stable)
    except Exception:return False  # noqa: BLE001


def boot_keeps_carry(backend):
    """a12-38: own_step's view of boot_primary_wait - the session of this boot accepts the working primary carry, so the carry must
    not follow GL onto the other tunnel. Reads the session record and the journal itself; read-only, never raises (False: as before).
    Lua: pair.boot_keeps_carry."""
    try:
        import native_switch as n
        from pair_policy import metadata
        journal=n.journal_read()
        if not isinstance(journal,dict) or journal.get('phase') not in ('COMMITTED','HELD-ON-RESERVE'):return False
        return boot_primary_wait(backend,read_state(),journal,metadata(journal)) is True
    except Exception:return False  # noqa: BLE001


def bound_keeps_carry(marker):
    """a12-53 (X1, private/A1252-X1-REVIEW.ru.md): the journal was closed by the cleanup bound while the own carry rode the healthy
    primary (native_switch.release_unready_reserve, carrier 'source': the explicit field bound_carry = the source id). That close
    rebuilt GL's graph reserve-first, onto the reserve that was not connected, so an unproven release of the carry (owner Stop / mode
    gate, the OWN_SESSION_CEILING) would drop the LAN or move it off the working primary. True while the journal is still that
    ROLLED-BACK close and the active carry is on the named carrier: pair_own then releases only onto GL's proven first tunnel
    (own_release_to_gl). A journal of -50..-52 without the field, any new journal, the carry on another tunnel: False (as before).
    Read-only (the journal and the given marker), never raises. Lua: pair.bound_keeps_carry."""
    try:
        import native_switch as n
        journal=n.journal_read()
        if not isinstance(journal,dict) or journal.get('phase')!='ROLLED-BACK' or journal.get('reason')!=n.CLEANUP_BOUND_REASON:return False
        carrier=journal.get(n.BOUND_CARRY_FIELD)
        return (isinstance(carrier,str) and carrier!='' and carrier==journal.get('source') and isinstance(marker,dict)
                and marker.get('own') is True and marker.get('carrier')==carrier)
    except Exception:return False  # noqa: BLE001


def cleanup_keeps_primary(backend,state,journal,stop_revision=None):
    """a12-38: the cleanup accepts the working primary carry (boot_primary_wait on this journal), not after an owner Stop (that
    returns anyway). Read-only, never raises. Lua: pair.cleanup_keeps_primary."""
    if stop_revision is not None:return False
    try:
        from pair_policy import metadata
        return boot_primary_wait(backend,state,journal,metadata(journal)) is True
    except Exception:return False  # noqa: BLE001


NETWORK_READ = r"""
local c=require('uci').cursor();local j=require('cjson');local sections={}
local pending=c:changes('network');assert(not pending or next(pending)==nil,'pending')
c:foreach('network',nil,function(s) s['.index']=nil;sections[#sections+1]=s end)
print(j.encode(sections))
"""
NETWORK_WRITE = r"""
local j=require('cjson');local u=require('uci');local q=j.decode(io.read('*a'))
local c=u.cursor('/etc/config',q.stage);local all={}
for _,p in ipairs({'network','wireguard','ovpnclient','route_policy','homensai_vpn'})do
 local x=u.cursor():changes(p);assert(not x or next(x)==nil,'pending')end
c:foreach('network',nil,function(s)s['.index']=nil;all[#all+1]=s end)
local function eq(a,b)
 if type(a)~=type(b)then return false end
 if type(a)~='table'then return a==b end
 for k,v in pairs(a)do if not eq(v,b[k])then return false end end
 for k in pairs(b)do if a[k]==nil then return false end end return true end
assert(eq(all,q.expected),'changed')
assert(type(q.managed)=='table'and q.managed[q.interface],'interface')
local count=0
for name,proto in pairs(q.managed)do
 assert(name:match('^wgclient[1-9]%d*$')and proto=='wgclient'or name:match('^ovpnclient[1-9]%d*$')and proto=='ovpnclient','interface')
 assert(#name<=14,'interface');count=count+1
end
assert(count==2,'interface')
assert(q.value=='0'or q.value=='1','value')
assert(c:set('network',q.interface,'disabled',q.value));assert(c:save('network'));assert(c:commit('network'))
"""


def network():
    from native_switch import command
    data = json.loads(command(['lua', '-e', NETWORK_READ]))
    if not isinstance(data, list) or not 1 <= len(data) <= 400:
        raise ValueError('PAIR-NETWORK-UNVERIFIED')
    return data


# A stopped client the pair does not use is a stock leftover that the firmware
# may tidy on its first route change; it is not part of the selected pair.
ORPHAN_CLIENT = re.compile(r'(?:wgclient|ovpnclient)[1-9][0-9]{0,3}')
ORPHAN_DNSMASQ = re.compile(rb"config[ \t]+dnsmasq[ \t]+'((?:wgclient|ovpnclient)[1-9][0-9]{0,3})'")
DISABLED_OPTION = re.compile(rb"\n[ \t]*option[ \t]+disabled[ \t]+'1'")


def normalized_network(data, interfaces=None):
    from agent import checksum
    managed = INTERFACES if interfaces is None else interfaces
    rows = []
    for row in copy.deepcopy(data):
        name = row.get('.name')
        if name in managed:
            row.pop('disabled', None)
        elif isinstance(name, str) and ORPHAN_CLIENT.fullmatch(name) and row.get('disabled') == '1':
            continue
        rows.append(row)
    from stock_derived import network_partition
    return checksum(network_partition(rows))


# The stock client adds exit bookkeeping options to the firewall zone of a VPN
# client while its tunnel is up and removes them when it stops. Only those
# options, with the values the stock client writes, on a zone that names a VPN
# client interface are not an external edit (F-34): the same option on any
# other section - the WAN or LAN zone among them - is one, and so is a value
# the stock client never writes.
VENDOR_EXIT_OPTION = re.compile(rb"[ \t]*option[ \t]+gl_(wan_like|bwa_managed|bwa_exit_id|bwa_bridge_reject)[ \t]+'([^'\r\n]*)'[ \t]*")
# R4-05: the complete UCI header syntax - the type and the name each bare, in single or in double quotes, a trailing
# comment - and, conservatively, ANY line that begins with the word config starts a new section (UCI_SECTION_START):
# a header this filter cannot parse is a section of someone else, where nothing is ever filtered out.
UCI_SECTION_START = re.compile(rb"[ \t]*config(?:[ \t].*)?")
UCI_SECTION = re.compile(rb"[ \t]*config[ \t]+(?:'([A-Za-z0-9_-]+)'|\"([A-Za-z0-9_-]+)\"|([A-Za-z0-9_-]+))"
                         rb"(?:[ \t]+(?:'([A-Za-z0-9_]+)'|\"([A-Za-z0-9_]+)\"|([A-Za-z0-9_]+)))?[ \t]*(?:#.*)?")
ZONE_MEMBER = re.compile(rb"[ \t]*(?:option[ \t]+(?:name|network)|list[ \t]+network)[ \t]+'([^'\r\n]*)'[ \t]*")
VPN_CLIENT_NAME = re.compile(r'(?:wgclient|ovpnclient)(?:[1-9][0-9]{0,3})?')


def _section_header(line):
    """(type, name or None) of a UCI section header line; None when the line is not one this filter understands."""
    header = UCI_SECTION.fullmatch(line.rstrip(b'\r'))
    if header is None:
        return None
    kind = header.group(1) or header.group(2) or header.group(3)
    name = header.group(4) or header.group(5) or header.group(6)
    return kind, name


def _vpn_client_zone(lines):
    """True for a firewall zone section whose section name, name or network names a VPN client interface."""
    header = _section_header(lines[0])
    if header is None or header[0] != b'zone':
        return False
    names = [header[1].decode()] if header[1] else []
    for line in lines[1:]:
        match = ZONE_MEMBER.fullmatch(line.rstrip(b'\r'))
        if match:
            names.extend(match.group(1).decode('utf8', 'replace').split())
    return any(VPN_CLIENT_NAME.fullmatch(x) for x in names)


def _vendor_exit_value(option, value):
    if option == b'bwa_exit_id':
        return VPN_CLIENT_NAME.fullmatch(value.decode('utf8', 'replace')) is not None
    return value in (b'0', b'1')


def _firewall_sections(data):
    sections, current = [], []
    for line in data.split(b'\n'):
        if UCI_SECTION_START.fullmatch(line.rstrip(b'\r')) and current:
            sections.append(current)
            current = []
        current.append(line)
    sections.append(current)
    return sections


def firewall_without_vendor_exit(data):
    kept = []
    for lines in _firewall_sections(data):
        owned = _vpn_client_zone(lines)
        for line in lines:
            match = VENDOR_EXIT_OPTION.fullmatch(line.rstrip(b'\r'))
            if owned and match and _vendor_exit_value(match.group(1), match.group(2)):
                continue
            kept.append(line)
    return b'\n'.join(kept)


def config_digest(name, data, interfaces=None):
    if name == 'dhcp':
        managed = INTERFACES if interfaces is None else interfaces
        kept = []
        for block in re.split(rb'\n(?=config )', data):
            match = ORPHAN_DNSMASQ.match(block)
            if match and match.group(1).decode() not in managed and DISABLED_OPTION.search(block):
                continue
            kept.append(block)
        data = b'\n'.join(kept)
    if name == 'firewall':
        data = firewall_without_vendor_exit(data)
    return hashlib.sha256(data).hexdigest()


# Every stock rtp2.sh run deletes and regenerates these vendor-owned sections.
GL_VPN_RULES = re.compile(rb"\n[ \t]*option[ \t]+gl_vpn_rules[ \t]+'1'[ \t]*\r?(?:\n|$)")


def firewall_bytes():
    path = Path('/etc/config/firewall')
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 1048576:
        raise ValueError('PAIR-CONFIG-UNVERIFIED')
    return path.read_bytes()


def static_firewall_digest(data):
    """Firewall digest without the vendor-regenerated gl_vpn_rules sections."""
    kept = [block for block in re.split(rb'\n(?=config[ \t])', data) if not GL_VPN_RULES.search(b'\n' + block)]
    return config_digest('firewall', b'\n'.join(kept))


def configs(interfaces=None):
    result = {}
    for name in ('wireguard', 'ovpnclient', 'firewall', 'route_policy', 'wireless', 'dhcp', 'gl-dns-v2'):
        p = Path('/etc/config') / name
        if p.is_symlink() or not p.is_file() or p.stat().st_size > 1048576:
            raise ValueError('PAIR-CONFIG-UNVERIFIED')
        result[name] = config_digest(name, p.read_bytes(), interfaces)
    return result


def changed(state, observed, skip=()):
    """Protected configuration drift. Sessions saved by alpha36 and older hold the raw firewall digest."""
    for name, sha in state['protected'].items():
        if name == 'route_policy' or name in skip:
            continue
        if observed[name] != sha and not (name == 'firewall' and (hashlib.sha256(firewall_bytes()).hexdigest() == sha
                                                                  or vendor_rules_only(state))):
            return True
    return False


def vendor_rules_only(state):
    """a12-49 (exp2 17.11.2026 on alpha12-45: a GL `firewall restart` ran rtp2.sh, which deletes and regenerates its gl_vpn_rules
    sections; the session saw FOREIGN-PACKAGES firewall and was HELD PAIR-OUTSIDE-CHANGE-HELD): a firewall that differs from the
    session's only inside GL's own gl_vpn_rules sections (static_firewall_digest equal to the session's protected_static, recorded
    at begin) is GL's regeneration, not an outside change. A session without protected_static or an unreadable file: False (as
    before). The kernel graph itself is still attested on every pass. Read-only, never raises. Lua: net.vendor_rules_only."""
    try:
        recorded=state.get('protected_static') if isinstance(state,dict) else None
        if not isinstance(recorded,dict) or not isinstance(recorded.get('firewall'),str):return False
        return static_firewall_digest(firewall_bytes())==recorded['firewall']
    except Exception:return False  # noqa: BLE001


def set_disabled(state, interface, value, revision=None):
    from agent import RUNTIME
    data = network()
    from pair_interfaces import state as state_interfaces
    managed=state_interfaces(state)
    if interface not in managed:raise ValueError('PAIR-PROFILES-UNVERIFIED')
    if normalized_network(data,managed) != state['network_identity']:
        raise ValueError('PAIR-EXTERNAL-NETWORK-CHANGE')
    # RTP legitimately derives gl_process_vpn; the native semantic policy hash
    # separately binds that rule. Never accept edits to profile credentials.
    if changed(state, configs(managed)):
        raise ValueError('PAIR-EXTERNAL-CONFIG-CHANGE')
    with tempfile.TemporaryDirectory(prefix='pair-uci-', dir=str(RUNTIME)) as stage:
        payload = json.dumps({'stage': stage, 'expected': data, 'interface': interface, 'value': value,'managed':managed}).encode()
        if revision is None:
            reply = subprocess.run(['lua', '-e', NETWORK_WRITE], input=payload, stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL, timeout=8)
            if reply.returncode:
                raise ValueError('PAIR-NETWORK-WRITE-FAILED')
        else:
            require_running(revision)
            from auto_control import control_lock, revision_locked
            with control_lock():
                if revision_locked(RUNTIME) != revision:
                    raise ValueError('CONTROL-REVISION-STALE')
                reply = subprocess.run(['lua', '-e', NETWORK_WRITE], input=payload, stdout=subprocess.DEVNULL,
                                       stderr=subprocess.DEVNULL, timeout=8)
            if reply.returncode:
                raise ValueError('PAIR-NETWORK-WRITE-FAILED')
            require_running(revision)
    after = network()
    row = next((r for r in after if r.get('.name') == interface), {})
    if normalized_network(after,managed) != state['network_identity'] or row.get('disabled') != value:
        raise ValueError('PAIR-NETWORK-WRITE-UNVERIFIED')


def preflight(backend, settings):
    import native_switch as n
    from agent import inventory, TERMS_VERSION
    from preparation_status import snapshot
    if settings.get('pair_auto_mode') != MODE or settings.get('terms_version') != TERMS_VERSION:
        raise ValueError('PAIR-MODE-NOT-CONFIGURED')
    if settings.get('native_session_loss') != '1':
        raise ValueError('SESSION-LOSS-NOT-ACCEPTED')
    if Path('/tmp/sysinfo/board_name').read_text().strip() != 'glinet,mt3000-snand':
        raise ValueError('PAIR-PLATFORM-UNVERIFIED')
    if Path('/etc/glversion').read_text().strip() != '4.11.0':
        raise ValueError('UNSUPPORTED-FIRMWARE')
    preparation = snapshot(settings=settings)
    if preparation['state'] != 'pass':
        failed = [row['code'] for row in preparation.get('checks', []) if row.get('state') != 'pass']
        raise ValueError(failed[0] if failed else 'PAIR-PREPARATION-REQUIRED')
    from device_profile import detect,validate
    validate(settings.get('router_model','auto'),detect())
    from native_platform import PINS
    pins = dict(PINS)
    pins.update(json.loads(Path(n.__file__).with_name('native-audit-hashes.json').read_text()))
    for name, sha in pins.items():
        if hashlib.sha256(Path(name).read_bytes()).hexdigest() != sha:
            raise ValueError('VENDOR-CODE-CHANGED')
    acceleration = backend.acceleration()
    if any(x in acceleration['loaded'] for x in ('shortcut_fe', 'fast_classifier')) or (
            any(x in acceleration['loaded'] for x in ('mtkhnat', 'mtk_hnat')) and acceleration['hnat_runtime'] != 'disabled'):
        raise ValueError('PAIR-PREPARATION-REQUIRED')
    data = backend.policy()
    from native_platform import assess
    board=json.loads(n.command(['ubus','call','system','board']))
    errors=assess(board,data)
    # The selected firewall zones may only appear when the inactive clients
    # start. Every firmware/source/worker guard remains mandatory beforehand;
    # the complete diagnostic, including zones, is required before switching.
    errors=[code for code in errors if code not in ('FW3-SELECTED-ZONE-UNVERIFIED','FW3-TUNNEL-ZONE-MISSING')]
    if errors:
        raise ValueError(errors[0])
    selection = n.choose(data, inventory()['profiles'])
    from pair_interfaces import selection as selection_interfaces
    selection_interfaces(selection)
    backend.use_process_bindings(selection['process_bindings'])
    return selection


REVIVE_PAUSE = 120
REVIVE_LIMIT = 4
REVIVE_PHASES = (None, 'ROLLED-BACK', 'COMMITTED', 'HELD-ON-RESERVE')
DEVICE_WAIT = 60  # seconds a recovery revive waits for a revived tunnel device (bounded; no guard meanwhile)


def client_down(interface):
    """True only for a client netifd reports stopped, never one still connecting."""
    import native_switch as n
    try:
        status = json.loads(n.command(['ubus', 'call', 'network.interface.' + interface, 'status']))
    except (OSError, ValueError, subprocess.SubprocessError):
        return False
    return (isinstance(status, dict) and status.get('up') is False and not status.get('pending')
            and status.get('available', True) is not False)


def revive(backend, state, revision, journal, rows):
    """Start an operator-enabled client that is down, so a free channel never waits.

    A client can be enabled yet stopped (no boot start, an earlier stop, a
    dropped reconnect). Link-down on the target would then block the pair
    forever. One bounded, Stop-fenced attempt per client; a client the
    operator disabled is never touched.
    """
    import native_switch as n
    from agent import RUNTIME, atomic_json, read_json
    from pair_interfaces import state as state_interfaces
    from speed_pause import public as pause_status
    if journal.get('phase') not in REVIVE_PHASES or pause_status().get('active'):
        return False
    if list(Path('/var/run').glob('tunnel-switch*.lock')) or Path('/tmp/run/rtp2.lock').exists():
        return False
    now = time.time()
    path = RUNTIME / 'pair-revive.json'
    try:
        ledger = read_json(path, {})
    except (OSError, ValueError):
        ledger = {}
    if not isinstance(ledger, dict):
        ledger = {}
    by_name = {row.get('.name'): row for row in rows}
    for interface in sorted(state_interfaces(state)):
        events = ledger.get(interface, [])
        events = [x for x in events if type(x) in (int, float) and math.isfinite(x) and 0 <= now - x < 900] if isinstance(events, list) else []
        if by_name.get(interface, {}).get('disabled') != '0':
            continue
        if events and now - events[-1] < REVIVE_PAUSE or len(events) >= REVIVE_LIMIT:
            continue
        if not client_down(interface):
            continue
        atomic_json(path, dict(ledger, **{interface: events + [now]}))
        if interface not in state['owned']:
            state['owned'].append(interface)
            save(state)
        try:
            n.forward_dispatch(['ifup', '-w', interface], revision, timeout=20)
        except subprocess.SubprocessError:
            return True  # Counted attempt; the next one waits for the pause.
        quiet(45, revision)
        backend.guard(backend.devices(), control_revision=revision)
        return True
    return False


def _log(line):
    try:subprocess.run(['logger','-t','homensai-vpn',str(line)[:400]],timeout=5,check=False,
                       stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    except (OSError,subprocess.SubprocessError):pass


# VENDOR-WORKER-BUSY has no timeout: with a dead primary Auto waits without an attempt for as long as it lasts, and a long wait
# looked like every short one. After BUSY_SEEN_SECONDS with the same thing in the way (the same file: inode and pid) the
# publication names what was seen: its own code per cause, one log line, one journal event, a Telegram notice. It changes no
# decision: the blocker stays, no lock is touched. The codes say what was observed, never that GL is idle. Lua: pair.busy_fields.
BUSY_SEEN_SECONDS = 120
BUSY_SCAN_SECONDS = 30  # seconds between worker scans; a longer gap in busy ends the episode
BUSY_CODES = {'rtp-lock-dead':'VENDOR-BUSY-RTP-LOCK-DEAD','rtp-lock-live':'VENDOR-BUSY-RTP-LOCK-LIVE','tunnel-switch':'VENDOR-BUSY-TUNNEL-SWITCH',
              'workers':'VENDOR-BUSY-WORKERS','unidentified':'VENDOR-BUSY-UNIDENTIFIED'}
BUSY_TRACK = [None]


def busy_seen_step(track, busy, now, observe):
    """-> track, row|None. observe(scan) -> vendor_busy_seen's row. Monotonic time, counted per mark: a new file or pid starts
    again. Without a file 'workers' stays once seen: each flip of the reason is a journal write."""
    if not busy:return None,None
    if track is not None and now-track['seen']>BUSY_SCAN_SECONDS:track=None
    if track is None:track={'since':now}
    track['seen']=now
    scan=now-track['since']>=BUSY_SEEN_SECONDS and ('scanned' not in track or now-track['scanned']>=BUSY_SCAN_SECONDS)
    if scan:track['scanned']=now
    try:row=observe(scan)
    except (OSError,ValueError,RuntimeError,TypeError):row=None
    if not isinstance(row,dict) or not isinstance(row.get('mark'),str) or row.get('kind') not in BUSY_CODES:row={'kind':'unidentified','mark':'no-file'}
    if row['mark']!=track.get('mark'):
        track.update(mark=row['mark'],mark_since=now,kind=row['kind'],pid=row.get('pid'),workers=None,logged=None)
    elif track['kind']=='unidentified' or row['kind']!='unidentified':track['kind']=row['kind']
    if scan:track['workers']=row.get('workers');track['holders']=row.get('holders')  # a12-72d (A4): and what they are, by name
    if now-track['mark_since']<BUSY_SEEN_SECONDS:return track,None
    return track,{'kind':track['kind'],'pid':track['pid'],'workers':track['workers'],'seconds':int(now-track['mark_since']),'holders':track.get('holders')}


def busy_fields(backend, blockers, value):
    """Adds the code to a BLOCKED publication once a busy lasted. Never raises: only a status text depends on it."""
    try:
        observe=getattr(backend,'vendor_busy_seen',lambda scan:None)
        track,row=busy_seen_step(BUSY_TRACK[0],'VENDOR-WORKER-BUSY' in blockers,time.monotonic(),observe)
        BUSY_TRACK[0]=track
        if row is None or value is None:return value
        code=BUSY_CODES[row['kind']]
        value.update(reason=code,busy_seconds=row['seconds'],vendor_lock_pid=row['pid'],vendor_workers=row['workers'])
        if track.get('logged')!=code:
            track['logged']=code
            holders=row.get('holders')
            _log('%s: VENDOR-WORKER-BUSY for %d s, lock pid %s, vendor workers seen %s%s; observed only, Auto stays blocked, no lock touched'%(code,row['seconds'],row['pid'],row['workers'],
                 ' (%s)'%', '.join(holders) if isinstance(holders,list) and holders else ''))
    except (AttributeError,OSError,ValueError,TypeError,KeyError):pass
    return value


# Verification gap (MT3000 cut 07.11.2026, alpha8: the owner's lamp showed BLOCKED without a reason for 2-3 s about 12 s and
# 27 s after an own transition, then came back by itself). A pass whose diagnostic() answers only a short vendor or observation
# wait (a GL worker holding its tunnel-switch/rtp lock - the lock study of 05.11.2026 measured such only-this-blocker episodes
# at 2.3 s at most -, or the monitor's next write not there yet) ends before its attestation. Right after a CONFIRMED pass of
# the same session that pass now keeps the last confirmed publication (state, reason, roles) with verifying=True and the wait
# codes in verify_blockers; readiness_verified and kernel_policy_verified are False (this pass verified nothing), and the
# channel path carries the earlier kernel proof with its ORIGINAL time (never renewed). The gap lasts only while that proof
# is inside its 15 s validity (channel_path valid_for): after it, for any other blocker, or after a BLOCKED/transition,
# BLOCKED is published exactly as before. No decision is taken in a gap pass (it still ends there). Lua: pair.verify_gap.
VERIFY_GAP_SECONDS = 15
# a12-71 (B4, stand -70 22-23.11.2026 lane repair: the pair lamp flashed BLOCKED 4-30 s while an own lane apply restarted a lane tunnel and
# GL's worker stayed busy longer than the 15 s of the proof): while the lane apply journal is pending, or ended less than LANE_GAP_AFTER s
# ago, the gap lasts LANE_GAP_SECONDS. A lane apply never touches the pair's kernel; the next pass that is not busy attests again.
# Lua: pair.LANE_GAP_SECONDS / lane_gap_limit
LANE_GAP_SECONDS = 60
LANE_GAP_AFTER = 30


# a12-71 (stand -71d P4, 23.11.2026: the pair lamp flashed BLOCKED 13-57 s with no apply pending: GL's own worker held its lock while a lane
# was failing, and again right after the 60 s bound was raised): a lane that is being repaired - a dispatch of the monitor's status
# (status.lanes.dispatches) that waits or acts on a failed lane - is a lane episode too; its reasons are listed here (not 'wan': that is
# the internet, not a lane; not 'healthy'). Lua: pair.LANE_EPISODE_REASONS / lane_episode
LANE_EPISODE_REASONS = frozenset(('confirming','measuring','repair','apply-pending','backoff','dwell','pair-busy','vendor-busy','budget','no-server',
                                  'no-spare','account'))
LANE_STATUS_FRESH = 90  # like the monitor status of channel_path (a pass paused by the speed gate writes nothing for a while)


def lane_episode(status,now):
    """True when the monitor's status (fresh, <= LANE_STATUS_FRESH s) shows a lane under repair."""
    if not isinstance(status,dict) or not _finite_number(now):return False
    t=status.get('time')
    if not _finite_number(t) or not -5<=now-t<=LANE_STATUS_FRESH:return False
    lanes=status.get('lanes')
    rows=lanes.get('dispatches') if isinstance(lanes,dict) else None
    for d in rows if isinstance(rows,list) else []:
        if not isinstance(d,dict):continue
        if d.get('reason') in LANE_EPISODE_REASONS or (d.get('execute') is True and d.get('action') in ('server','protocol','return')):return True
    return False


def lane_gap_limit(rec,now,status=None):
    import lane_apply
    if not _finite_number(now):return VERIFY_GAP_SECONDS
    if lane_episode(status,now):return LANE_GAP_SECONDS
    if not isinstance(rec,dict):return VERIFY_GAP_SECONDS
    if lane_apply.pending(rec):return LANE_GAP_SECONDS
    t=rec.get('time')
    if _finite_number(t) and 0<=now-t<=LANE_GAP_AFTER:return LANE_GAP_SECONDS
    return VERIFY_GAP_SECONDS
VERIFY_GAP_BLOCKERS = frozenset(('VENDOR-WORKER-BUSY','VENDOR-SETTLING','OBSERVATION-STALE','PROFILE-IDENTITY-CHANGED',
                                 'VENDOR-IDENTITY-UNKNOWN','RESERVE-NOT-CONNECTED'))
# a12-71 pairret (stand 71e 15:59-16:06: BLOCKED VENDOR-WORKER-QUIET-UNVERIFIED with the LAN alive for 7 minutes, only Stop ended it): the
# blockers that only WAIT for GL (the verify-gap family plus the worker's quiet proof) never hold a decision for longer than gap_starve s -
# gap_broken, for the idle session too (see waived_blockers). verify_gap itself keeps VERIFY_GAP_BLOCKERS (its 15 s proof window).
# Lua: pair.GAP_WAIT_BLOCKERS.
GAP_WAIT_BLOCKERS = VERIFY_GAP_BLOCKERS | frozenset(('VENDOR-WORKER-QUIET-UNVERIFIED',))
# IR-02 (integration review 07.11.2026): DEGRADED-ON-RESERVE is a confirmed publication too since the owner decisions of
# 07.11 (a held pass on the pinned reserve, RESERVE-FAILED / RESERVE-HEALTH-UNKNOWN, carries the kernel proof); without it
# a short wait right after that pass still fell through to BLOCKED without a reason. Lua: pair.VERIFY_GAP_STATES.
VERIFY_GAP_STATES = frozenset(('OBSERVING','COMMITTED','DEGRADED-ON-RESERVE'))
VERIFY_GAP_KEEP = ('state','reason','source','target','certified','external_lan_verified','vendor_identity','source_failures','reserve_healthy')


def _finite_number(value):
    return type(value) in (int,float) and math.isfinite(value)


def verify_gap(previous,blockers,now,roles,limit=None):
    """The publication that keeps the confirmed state of a verification gap, or None (publish BLOCKED).

    previous: native-status.json as published; roles: the session's policy_roles (source_id/target_id)."""
    if not isinstance(blockers,list) or not blockers or any(code not in VERIFY_GAP_BLOCKERS for code in blockers):return None
    if not isinstance(previous,dict) or not isinstance(roles,dict):return None
    if previous.get('mode')!='continuous-pair' or previous.get('state') not in VERIFY_GAP_STATES or previous.get('blockers'):return None
    source,target=previous.get('source'),previous.get('target')
    if not isinstance(source,str) or source==target or source!=roles.get('source_id') or target!=roles.get('target_id'):return None
    path=previous.get('channel_path')
    proof=previous.get('gap_proof') if previous.get('verifying') is True else None
    if isinstance(proof,dict):
        # a12-71 (stand -71d P4): the NEXT pass of a gap. The channel path of the kept publication is confirmed only while its proof is <= 15 s
        # old (channel_path.from_kernel), so after the first 15 s it no longer says which channel carried: the proof the gap itself published
        # (gap_proof, the ORIGINAL time, never renewed) carries the gap on up to its limit (the lane gap: LANE_GAP_SECONDS)
        if not isinstance(path,dict) or path.get('transitioning') is True or path.get('source_profile_id')!=source or path.get('target_profile_id')!=target:return None
        active=proof.get('profile_id')
        role='source' if active==source and proof.get('role')=='source' else 'target' if active==target and proof.get('role')=='target' else None
        checked=proof.get('time')
    else:
        if (not isinstance(path,dict) or path.get('confirmed') is not True or path.get('kernel_policy_verified') is not True
                or path.get('transitioning') is True or path.get('source_profile_id')!=source or path.get('target_profile_id')!=target):return None
        active=path.get('active_profile_id')
        role='source' if active==source else 'target' if active==target else None
        checked=path.get('checked_at')
    if role is None or not _finite_number(checked) or not _finite_number(now):return None
    age=now-checked
    if age<0 or age>(limit if _finite_number(limit) else VERIFY_GAP_SECONDS):return None
    value={'mode':'continuous-pair','proof_scope':MODE}
    value.update({key:previous[key] for key in VERIFY_GAP_KEEP if key in previous})
    since=previous.get('verifying_since')
    if previous.get('verifying') is not True or not _finite_number(since) or since>now or since<checked:since=now
    value.update(blockers=[],verifying=True,verifying_since=float(since),verify_blockers=list(blockers),readiness_verified=False,
                 kernel_policy_verified=False,kernel_proof={'verified':True,'time':checked,'role':role,'profile_id':active},
                 gap_proof={'time':checked,'role':role,'profile_id':active})
    return value


GAP_STARVE={}  # process memory: the start of the run of passes that ended on waiting blockers only


def gap_broken(settings,journal,blockers,now=None,episode=False):
    """a12-71 (E3): True when waiting blockers (all in VERIFY_GAP_BLOCKERS) must not hold a COMMITTED decision back any longer: the
    live data-plane verdict says the carrying reserve carries nothing (channel_model.plane_dead_target), or the run of such passes is
    gap_starve seconds old (F8: option gap_starve, default GAP_STARVE_SECONDS). F4: episode - a failure episode of server_first has
    used its attempt (no journal): the pair is about to switch, nothing waits for the monitor. One log line per run (PAIR-GAP-BROKEN).
    Lua: pair.gap_broken."""
    import channel_model as CM
    if not isinstance(blockers,list) or not blockers or any(code not in GAP_WAIT_BLOCKERS for code in blockers):
        GAP_STARVE.clear();return False
    now=time.time() if now is None else now
    since=GAP_STARVE.setdefault('since',now)
    dead=reserve_dead(settings,journal,now)
    if not dead and not episode and now-since<CM.gap_starve_seconds(settings):return False
    if GAP_STARVE.get('logged') is not True:
        GAP_STARVE['logged']=True
        _log('%s: %s; the waiting blockers no longer hold the decision (%s)'%(CM.GAP_STARVE_CODE,','.join(blockers),
             'the data-plane verdict: the carrying reserve %s carries nothing'%journal.get('target') if dead
             else 'the server change of this failure is over, the pair switches' if episode else 'no change in %d s'%CM.gap_starve_seconds(settings)))
    return True


def waived_blockers(settings,journal,blockers,selection):
    """a12-71 pairret: True when the blockers of an idle pass only WAIT for GL (GAP_WAIT_BLOCKERS) and have done so for gap_starve s (or a failure
    episode of server_first used its attempt: gap_broken), and the diagnostic still built a complete selection - the pass then decides on the
    monitor's data like any other (a failed primary is left; every write still meets its own diagnostic and the nowait gate, so a busy GL
    refuses it and the retry backoff applies: no loop). A healthy primary: nothing is done, the lamp is OBSERVING. Lua: pair.waived_blockers."""
    if not isinstance(selection,dict) or selection.get('vendor_identity') is None or selection.get('coordination') is None:return False
    return gap_broken(settings,journal,blockers,episode=server_first_tried())


def early_walk(backend,state,settings,revision,journal,status,blockers,selection,kernel):
    """a12-72e (A4, stand -72d 24.11 09:08, S1 step 1 one minute after a Start: the carrying WireGuard server failed while the OpenVPN reserve was
    still connecting; every pass ended on the idle blockers VENDOR-WORKER-BUSY + RESERVE-NOT-CONNECTED, the walk of the primary's servers - which
    needs neither the reserve nor GL's worker: it changes the carrying tunnel inside its own lock, its gate asks GL's switch lock of that tunnel -
    began only at +190 s, the LAN dead 199 s). With blockers that only WAIT for GL (GAP_WAIT_BLOCKERS), a primary the kernel proves carrying and the
    owner's failure rule met for it, the walk of its channel runs at once (server_first_step: the same gate, probe and limits as always).
    True = the walk took the pass; False = the old path (the blockers are published or waived). Lua: pair.early_walk."""
    if not isinstance(blockers,list) or not blockers or any(code not in GAP_WAIT_BLOCKERS for code in blockers):return False
    if not isinstance(kernel,dict) or kernel.get('verified') is not True or kernel.get('role')!='source' or state.get('manual_hold'):return False
    if not isinstance(selection,dict) or not isinstance(selection.get('source'),dict) or not isinstance(selection.get('target'),dict):return False
    source_id=selection['source'].get('id')
    if not isinstance(source_id,str) or not source_id:return False
    from recovery_settings import normalized
    from channel_model import heartbeat_k, leave_rule, plane_on
    from failure_diagnosis import diagnose
    from observation_freshness import valid_for
    now=time.time()
    samples=status.get('samples',[]) if isinstance(status,dict) else []
    try:
        recovery=normalized(settings)
        unstable=source_unstable(selection)
        beat=heartbeat_row() if heartbeat_k(settings) is not None else None
        plane=plane_row() if plane_on(settings) else None
        rule='unstable' if unstable else leave_rule(samples,source_id,recovery['failures'],now,valid_for(settings),settings,selection['source'],
                                                    selection['target'].get('id'),beat,plane)
        if rule is None:return False
        diagnosis=diagnose(status,source_id,now,settings)
    except (ValueError,TypeError,KeyError,AttributeError):return False  # not known: the old path decides
    suppressed=bool(diagnosis.get('suppress_switch')) and not unstable
    return server_first_guarded(suppressed,backend,state,settings,revision,journal,source_id,server_interfaces(state,settings)[0],now) is True


def verify_gap_publish(state,blockers,backend=None):
    """Publishes the kept state of a verification gap; False = publish BLOCKED. Never raises (only the status text depends
    on it); the first pass of a gap leaves one log line naming the wait."""
    import native_switch as n
    from agent import read_json
    try:
        previous=read_json(n.STATE,{})
        limit=VERIFY_GAP_SECONDS
        try:
            from agent import PERSIST, RUNTIME
            try:monitor_status=read_json(RUNTIME/'status.json',{})
            except (OSError,ValueError,TypeError):monitor_status=None  # only the lane-episode reading is lost
            limit=lane_gap_limit(read_json(PERSIST/_LANE_JOURNAL,None),time.time(),monitor_status)
        except (OSError,ValueError,TypeError,KeyError,AttributeError,ImportError):limit=VERIFY_GAP_SECONDS
        value=verify_gap(previous,blockers,time.time(),state.get('policy_roles') if isinstance(state,dict) else None,limit)
    except (OSError,ValueError,TypeError,KeyError,AttributeError):return False
    if value is None:return False
    age=time.time()-value['kernel_proof']['time']
    if backend is not None:busy_fields(backend,blockers,None)  # the busy episode is still measured
    try:n.publish(value)
    except (n.Refused,OSError,ValueError,TypeError,KeyError):return False
    if previous.get('verifying') is not True:
        _log('PAIR-VERIFY-GAP: %s; %s kept on the kernel proof of %.1f s ago (bounded %d s, %d s while a lane is repaired)'%(','.join(blockers),value.get('state'),age,VERIFY_GAP_SECONDS,LANE_GAP_SECONDS))
    return True


# 01.11.2026 boot recovery trace: one line per step of the supervisor recovery and the pair cleanup while the boot is
# young, so a power-cut soak separates our steps from the firmware's. Lua: durable.boot_step (same text).
BOOT_TRACE_UPTIME=600


def boot_step(step,uptime=None):
    try:now=_uptime() if uptime is None else uptime
    except (OSError,ValueError):return False
    if type(now) not in (int,float) or not math.isfinite(now) or not 0<=now<BOOT_TRACE_UPTIME:return False
    _log('BOOT-RECOVERY-STEP: %s at %.1f'%(step,now))
    return True


PROFILE_CONFIGS = ('wireguard', 'ovpnclient')
SKIP_LOG_EVERY = 300
_skip_logged = {}


def _revive_log(line, key=None):
    if key is not None:
        now=time.monotonic()
        if key in _skip_logged and now-_skip_logged[key]<SKIP_LOG_EVERY:return
        _skip_logged[key]=now
    _log(line)


def ensure_devices(backend, state):
    """Start the pair's two configured clients when a recovery needs a tunnel device and none is up.

    Power cut with a held/committed journal (MT3000 sysrq-b, 31.10.2026): after the boot the intent (RAM) is
    gone and the prepared router does not start the VPN clients itself (vendor autostart off; the pair starts
    them). The cleanup of a COMMITTED/HELD-ON-RESERVE journal ends with guard(devices()), which refuses an empty
    list (UNSAFE-GUARD-DEVICE): the journal stayed held and Start refused TRANSACTION-IN-PROGRESS forever.
    The interfaces are the pair state's `interfaces` (not only `owned`: clients already up when the session
    began are not owned - alpha14 cut). Checks as in begin(): each row exists with its protocol, auto='0' and
    disabled='0', netifd reports it stopped, and the profile definitions (wireguard/ovpnclient configs) are the
    session's. The whole-network identity and the other protected configs (wireless, dhcp, DNS - the vendor
    rewrites some at boot) are only logged. Stop-fenced ifup, shared pair-revive.json budget, bounded wait, no
    guard while waiting. A client the session did not own stays up after the cleanup (as before the session).
    Every skip is logged (PAIR-RECOVERY-REVIVE-SKIPPED, at most once per reason per 5 min). Returns the devices
    or None; never raises. Lua counterpart: pair.ensure_devices.
    """
    import native_switch as n
    try:
        devices=backend.devices()
        if devices:return devices
    except (n.Refused,OSError,ValueError,subprocess.SubprocessError):pass
    if n.STOP or not isinstance(state,dict) or not state:return None
    started=[]
    def skip(reason):_revive_log('PAIR-RECOVERY-REVIVE-SKIPPED: '+reason,reason)
    try:
        from agent import RUNTIME, atomic_json, read_json
        from auto_control import current_revision
        from pair_interfaces import state as state_interfaces
        managed=state_interfaces(state)
        rows=network()
        if normalized_network(rows,managed)!=state['network_identity']:
            _revive_log('PAIR-RECOVERY-REVIVE: network identity differs from the session (profiles checked one by one)','identity')
        others=tuple(name for name in state.get('protected',{}) if name not in PROFILE_CONFIGS)
        if changed(state,configs(managed),skip=('firewall',)+others):
            skip('PAIR-EXTERNAL-CONFIG-CHANGE');return None
        revision=current_revision(RUNTIME)
        now=time.time()
        path=RUNTIME/'pair-revive.json'
        try:ledger=read_json(path,{})
        except (OSError,ValueError):ledger={}
        if not isinstance(ledger,dict):ledger={}
        by_name={row.get('.name'):row for row in rows}
        for interface in sorted(managed):
            events=ledger.get(interface,[])
            events=[x for x in events if type(x) in (int,float) and math.isfinite(x) and 0<=now-x<900] if isinstance(events,list) else []
            row=by_name.get(interface)
            if not row or row.get('proto')!=managed[interface] or row.get('auto')!='0' or row.get('disabled')!='0':
                skip('PAIR-PROFILES-UNVERIFIED '+interface);continue
            if events and now-events[-1]<REVIVE_PAUSE or len(events)>=REVIVE_LIMIT:
                skip('REVIVE-BUDGET '+interface);continue
            if not client_down(interface):
                skip('NOT-STOPPED '+interface);continue
            ledger=dict(ledger,**{interface:events+[now]});atomic_json(path,ledger)
            started.append(interface)
            try:
                n.forward_dispatch(['ifup','-w',interface],revision,timeout=20)
                _revive_log('PAIR-RECOVERY-REVIVE: ifup '+interface)
            except (n.Refused,OSError,ValueError,subprocess.SubprocessError) as error:
                _revive_log('PAIR-RECOVERY-REVIVE: ifup '+interface+' failed '+str(getattr(error,'code',error)))
    except (n.Refused,OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError) as error:
        _revive_log('PAIR-RECOVERY-REVIVE: '+str(getattr(error,'code',error)))
    if not started:return None
    deadline=time.monotonic()+DEVICE_WAIT
    while True:
        try:
            devices=backend.devices()
            if devices:return devices
        except (n.Refused,OSError,ValueError,subprocess.SubprocessError):pass
        if n.STOP or time.monotonic()>=deadline:return None
        time.sleep(2)


def boot_devices(backend):
    """ensure_devices() for the pair session a boot recovery finds (none or a terminal one: None)."""
    try:state=read_state()
    except (OSError,ValueError,KeyError,TypeError):return None
    # K3 (formal model 03.11.2026): a session handed over on the reserve (STOPPED with handover) still owns its clients
    # until the Start adopts them: after a power cut they are started for the VPN-only guard of the held reserve
    if not state or state.get('phase') in TERMINAL and not has_handover(state):return None
    return ensure_devices(backend,state)


def begin(backend, settings, request):
    import native_switch as n
    fast_carry_release(backend)  # a12-9: a volatile early carry is undone first (begin's own apply rebuilds from the UCI anyway)
    selection = preflight(backend, settings)
    # Owner 05.11.2026: a Start with an unaccepted key on the channel that carries the traffic afterwards (the source, or the
    # reserve of a boot handover: n.carrying_unaccepted) takes nothing: no session, no guard, no ifup. A key on the other channel
    # lets it go, the directional gate keeps the pair off that channel. The owner's Start and the boot resume alike; the refusal
    # ends the request through fail_request. Lua: pair.begin.
    pinned=n.carrying_unaccepted(backend,selection)
    if pinned:raise n.Refused(pinned)
    from pair_interfaces import selection as selection_interfaces
    managed=selection_interfaces(selection)
    data = network()
    selected = {row['.name']: row for row in data if row.get('.name') in managed}
    if set(selected) != set(managed) or any(
            row.get('proto') != managed[name] or row.get('auto') != '0' or row.get('disabled') not in ('0', '1')
            for name, row in selected.items()):
        raise ValueError('PAIR-PROFILES-UNVERIFIED')
    flags={name: row['disabled'] for name, row in selected.items()}
    # variant D: a boot handover on the reserve is adopted only after a fresh check of everything (else the old path)
    handover=None
    try:hprior=read_state()
    except (OSError,ValueError):hprior={}
    if has_handover(hprior):
        try:held=n.journal_read()
        except (n.Refused,OSError,ValueError):held=None
        if handover_matches(hprior,held):
            why=[]
            try:kernel=adoptable(backend,selection,held,hprior,why)
            except (n.Refused,OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError):kernel=None;why=['ERROR']
            if kernel is None:
                if hprior['handover'].get('readopt') is True:
                    # RN (review a12-3 v032): a re-adoption that cannot be adopted now is no boot error and never turns Auto off
                    raise ValueError(readopt_failed(hprior))
                # review a12-3 v055: retried only for what handover_check can also see (the live order, the kernel proof, the
                # reserve health); an identity mismatch (policy hash, profile ids, session order, roles) would loop for the window
                release_handover(hprior,retry=why[:1] in (['ORDER'],['PROOF'],['ERROR']));raise ValueError('BOOT-RESERVE-UNVERIFIED')
            handover={'prior':hprior,'journal':held,'kernel':kernel}
    # the clients a boot cleanup kept up for this Start (boot_keep) stay owned, with their flags before the old session:
    # a later Stop returns them exactly as the old cleanup would have. Everything else of the session is read fresh here.
    adopted=[]
    try:prior=read_state()
    except (OSError,ValueError):prior={}
    if has_kept(prior):
        for name in prior['kept']:
            if name in selected and selected[name].get('disabled')=='0':adopted.append(name);flags[name]=prior['kept_flags'][name]
    quiet_before_acquire(request)  # a12-72d (A4): a busy vendor worker is waited for before anything is acquired
    takeover_journal.window_start('session-starting')  # a12-41: gated observation, no behaviour change
    state = dict(id=request['id'], phase='STARTING', started=time.time(), revision=request['revision'],
                 network_identity=normalized_network(data,managed), interfaces=managed, protected=configs(managed), owned=adopted,
                 before_flags=flags,
                 process_bindings=selection['process_bindings'],
                 order=list(handover['prior']['handover']['order']) if handover else selection['order'], policy_hash=selection['hash'])
    # Lets a later recovery tell vendor-only gl_vpn_rules drift from a foreign edit.
    try:state['protected_static']={'firewall':static_firewall_digest(firewall_bytes())}
    except (OSError,ValueError):pass  # the full protected digest above still applies
    from pair_policy import proof
    state['policy_roles']=proof(selection)
    save(state)  # Durable ownership precedes any network write.
    # K4 (formal model 03.11.2026): the full block releases itself after GUARD_RELEASE_SECONDS (90 s), but bringing
    # both clients up takes up to ~170 s (quiet 20 + ifup -w + quiet 45 per role). The guard is therefore re-armed
    # before every bounded step (each well below 90 s): never a moment without a guard while the clients start, and
    # the kernel still releases the block 90 s after a lost process. A VPN-only guard already standing - the boot
    # handover's held reserve (proven up), or the outside-change hold this Start ends (K9) - is kept VPN-only on the
    # tunnels that are up, never downgraded to the self-releasing full block.
    keep_vpn=bool(handover) or (_outside_guard.get('mode')=='vpn' and backend.guard_exists())
    outside_guard_reset()
    def hold_guard():
        # P7-boot: an own carry of this boot on an up pair tunnel keeps the guard VPN-only (the full block dropped the carried LAN)
        if keep_vpn or own_vpn_guard(backend):
            try:devices=backend.devices()
            except (n.Refused,OSError,ValueError,subprocess.SubprocessError):devices=None
            if devices:
                backend.guard(devices);return
        backend.guard()
    hold_guard()
    for index,role in enumerate(('source', 'target')):
        interface = selection[role]['interface']
        require_running(request['revision'])
        if index:hold_guard()
        quiet(20,request['revision'])
        if selected[interface]['disabled'] == '1':
            state['owned'].append(interface)
            save(state)
            hold_guard()
            set_disabled(state, interface, '0', request['revision'])
            # Stock -w suppresses unrelated Wi-Fi setup; it is not a wait flag.
            n.forward_dispatch(['ifup', '-w', interface], request['revision'], timeout=20)
            hold_guard()
            quiet(45,request['revision'])
        elif client_down(interface):
            # Enabled by the operator but stopped: Auto starts it and restores it on Stop.
            if interface not in state['owned']:
                state['owned'].append(interface)
                save(state)
            hold_guard()
            try:
                n.forward_dispatch(['ifup', '-w', interface], request['revision'], timeout=20)
            except subprocess.SubprocessError:
                pass  # The running supervisor retries within its bounded budget.
            hold_guard()
            quiet(45,request['revision'])
    state['phase'] = 'RUNNING'
    state['ran'] = True
    require_running(request['revision'])
    backend.guard(backend.devices(), control_revision=request['revision'])
    save(state)
    if handover and handover['prior']['handover'].get('readopt') is True:
        # RN: the journal stays as the switch left it (same control revision); only the session that carries it is new
        try:remember_selected(state,handover['kernel'])
        except (OSError,ValueError,KeyError,TypeError):pass
        boot_step('pair session re-adopted the reserve '+handover['journal']['tx'])
    elif handover:adopt_journal(state,handover['journal'],handover['kernel'],request['revision'])
    return state


# Owner decision 01.11.2026 (variant C, BOOT-RECOVERY-2026-11-01.ru.md; physical power cuts on beta1): the boot
# cleanup stopped the pair's two healthy clients (ifdown + vendor quiet, ~20 s) only for the boot resume's Start to
# bring them up again. Now, when the boot resume will press Start (the owner's marker, no newer Stop latch, the boot
# resume not finished, uptime below BOOT_KEEP_UPTIME) and every owned client is up, the cleanup keeps them: the route
# is restored and verified exactly as before, the session ends STOPPED and records the kept clients with their flags
# before the session. The next Start's begin() adopts them as owned and reads everything else fresh, so no tunnel
# identity of the old session is reused. Without that Start within KEEP_SECONDS (or after a Stop, a failed boot
# resume, the boot window) release_kept() releases them (Option A 07.11.2026: by the rule of an owner Stop, release_clients). An owner Stop and any client
# that is not up keep the old behaviour. Lua: pair.boot_keep.
BOOT_KEEP_UPTIME=900   # boot_resume.UNTIL_UPTIME
KEEP_SECONDS=600


def _uptime():
    return time.monotonic()


# BH-06 (bug hunt 07.11.2026): the hold_reserve rescue probe of a reserve the detector calls failed (tick, path without an
# open journal) is a full live probe (DNS + HTTPS). During a total outage (WAN down) the precondition holds on every tick,
# so the dead reserve was probed afresh each tick, slowing the loop and repeating probe traffic. One probe result is now
# kept per failure episode (this session, this reserve) for RESCUE_PROBE_INTERVAL monotonic seconds; the episode ends
# (the memory is cleared) as soon as the precondition no longer holds. Twin: lua/pair.lua rescue_health (env.rescue_probe).
RESCUE_PROBE_INTERVAL = 60
RESCUE_PROBE = {}


def rescue_health(backend, state, target):
    key = (state.get('id'), target)
    mono = _uptime()
    row = RESCUE_PROBE.get('row')
    if row is not None and row['key'] == key and 0 <= mono - row['at'] < RESCUE_PROBE_INTERVAL:
        return row['health']
    health = backend.health(target)
    RESCUE_PROBE['row'] = {'key': key, 'at': mono, 'health': health}
    return health


def interface_up(interface):
    return Path('/sys/class/net',interface).exists() and not client_down(interface)


def has_kept(state):
    return isinstance(state,dict) and state.get('phase')=='STOPPED' and isinstance(state.get('kept'),list) and bool(state['kept'])


def _resume_pending(tx=None,restart=False):
    """-> (pending, uptime, the reason when not pending: the handover refusal log).

    tx (03.11.2026, forward_resume.py): this supervisor's recovery finished the switch tx on the reserve after a restart
    without a boot; the monitor's restart resume (boot_resume token) presses Start for it, so neither the boot window
    nor this boot's resume state applies - only the owner's marker and Stop latch, and the marker's KEEP_SECONDS.
    restart (variant В, 08.11.2026, ROADMAP Lua item 5): this supervisor's own recovery after a restart without a boot (Auto
    killed or restarted while idle, uptime past the boot window): the same rule as a forward-resumed tx.
    """
    try:now=_uptime()
    except (OSError,ValueError):return False,None,'UPTIME'
    # (2.1.0-alpha7 fix, 03.11.2026: also a refused resume of tx - the restart Start comes all the same; the handover
    # itself still needs a finished one, see boot_handover)
    forward=False
    if tx is not None and type(now) in (int,float):
        from forward_resume import restarted
        forward=restarted(tx)
    if not forward and restart is True and type(now) in (int,float) and math.isfinite(now) and now>=BOOT_KEEP_UPTIME:forward=True
    if not forward and (type(now) not in (int,float) or not math.isfinite(now) or not 0<=now<BOOT_KEEP_UPTIME):return False,now,'UPTIME'
    import boot_resume
    from agent import RUNTIME,PERSIST,read_json
    try:wanted,why=boot_resume.wanted(PERSIST)
    except (OSError,ValueError):return False,now,'RESUME-MARKER-UNREADABLE'
    if not wanted:return False,now,str(why or 'AUTO-RESUME-NOT-REQUESTED')
    if forward:
        # the restart resume of this supervisor start (its token) that failed or skipped ends the wait
        try:row=read_json(RUNTIME/boot_resume.STATE,{})
        except (OSError,ValueError):row={}
        try:token=boot_resume.token(RUNTIME)
        except (OSError,ValueError):token=None
        if token is not None and isinstance(row,dict) and row.get('supervisor')==token and row.get('state') in ('FAILED','SKIPPED'):
            return False,now,'RESUME-'+row['state']
        return True,now,None
    try:row=read_json(RUNTIME/boot_resume.STATE,{})
    except (OSError,ValueError):row={}
    if isinstance(row,dict) and row.get('state') in ('FAILED','SKIPPED'):return False,now,'RESUME-'+row['state']
    return True,now,None


def handover_pending(tx=None):
    """HOR-1a (power-cut matrix 10.11.2026): -> (pending, uptime, why) for the boot handover. The rule of _resume_pending, and
    past the boot window (uptime BOOT_KEEP_UPTIME) or after the hour (FAILED) also while the boot resume still presses Start:
    its RAM row says trigger 'boot', WAITING or FAILED with a code that is not final, and the owner's marker is newer than the
    stop latch. A supervisor-restart resume that failed ends it. Lua: pair.handover_pending."""
    pending,now,why=_resume_pending(tx)
    # past the uptime window, or the resume row FAILED/SKIPPED (_resume_pending's 'RESUME-' + state); the row is checked below
    if pending or not (why=='UPTIME' or str(why).startswith('RESUME-')):return pending,now,why
    if type(now) not in (int,float) or not math.isfinite(now) or now<0:return False,now,why
    import boot_resume
    from agent import RUNTIME,PERSIST,read_json
    try:wanted,_=boot_resume.wanted(PERSIST)
    except (OSError,ValueError):return False,now,why
    if not wanted:return False,now,why
    try:row=read_json(RUNTIME/boot_resume.STATE,{})
    except (OSError,ValueError):return False,now,why
    if (isinstance(row,dict) and row.get('trigger')=='boot' and row.get('state') in ('WAITING','FAILED')
            and row.get('code') not in boot_resume.FINAL):return True,now,None
    return False,now,why


def handover_valid(handover):
    """A handover still waits for the resume's Start: handover_pending and less than HANDOVER_KEEP s old."""
    if not isinstance(handover,dict):return False
    if handover.get('fallback') is True:
        # a12-70 (A70-HANG B): the fallback's handover waits for the owner's Start while its journal stays held on the reserve
        try:
            import native_switch as n
            journal=n.journal_read()
            return journal.get('tx')==handover.get('tx') and journal.get('phase') in ('COMMITTED','HELD-ON-RESERVE')
        except Exception:return False  # noqa: BLE001
    pending,now,_=handover_pending(handover.get('tx'))
    at=handover.get('at')
    return pending and type(at) in (int,float) and at<=now and now-at<HANDOVER_KEEP


def boot_keep(state,stop_revision=None,tx=None,restart=False):
    """tx: the journal's transaction; when this supervisor start ran its forward resume (forward_resume.restarted), the
    restart Start replaces the boot window (MT3000 2.1.0-alpha7: a refused resume tore the healthy reserve down).
    restart: the call comes from recover() (variant В, restart_kept)."""
    if stop_revision is not None or not state.get('owned') or not _resume_pending(tx,restart)[0]:return False
    try:return all(interface_up(interface) for interface in state['owned'])
    except (OSError,ValueError,subprocess.SubprocessError):return False


# Variant В (owner's vendor-wait plan 01.11.2026, VENDOR-SETTLING-2026-11-01.ru.md; ROADMAP Lua item 5; 08.11.2026): Auto
# killed or restarted while idle (no switch in progress, uptime past the boot window). Before, the recovery stopped both
# healthy clients (PAIR-CLEANUP, ifdown + vendor quiet ~20 s), the monitor's restart resume pressed Start, the new session
# brought them up again and waited for the vendor to settle (VENDOR-SETTLING ~100-130 s on the MT3000 soaks). Now the
# recovery pass of recover() keeps them for the restart Start exactly like the boot cleanup (variant C, boot_keep): the
# owner's marker, no newer Stop latch, every owned client up, the route restored and verified first. The session ends
# STOPPED with kept/kept_flags/kept_at; the RAM marker RESTART_KEEP_FILE {session,at} ties that keep to this restart (a
# power cut clears it, so the boot rules apply again). Without the Start within KEEP_SECONDS, after the owner's Stop or a
# FAILED/SKIPPED restart resume, release_kept() releases them by the Option A rule. Only the recovery pass itself keeps: a
# session that still waits for its primary proof after the restart (HELD) ends later by the Option A rule. Lua:
# pair.RESTART_KEEP_FILE, pair.restart_kept.
RESTART_KEEP_FILE='pair-restart-keep.json'


def restart_kept(state):
    """True when the kept clients of this STOPPED record were kept by this supervisor's restart recovery. Never raises."""
    at=state.get('kept_at') if isinstance(state,dict) else None
    if not isinstance(state.get('id') if isinstance(state,dict) else None,str) or type(at) not in (int,float):return False
    from agent import RUNTIME,read_json
    try:row=read_json(RUNTIME/RESTART_KEEP_FILE,{})
    except (OSError,ValueError):return False
    return isinstance(row,dict) and row.get('session')==state['id'] and type(row.get('at')) in (int,float) and row['at']==at


def kept_valid(state,tx=None):
    pending,now,_=_resume_pending(tx,restart_kept(state))
    at=state.get('kept_at')
    return pending and type(at) in (int,float) and at<=now and now-at<KEEP_SECONDS


def release_kept(backend,state):
    """The kept clients are released by the rule of an owner Stop (release_clients, Option A 07.11.2026): the client
    carrying the traffic and the clients the owner had enabled stay up, only a non-carrying client the owner had disabled
    is stopped and its flag restored. Before, every kept client was stopped as the old boot cleanup would have done.
    The same for the clients kept after a restart (variant В, restart_kept)."""
    kept=release_clients(state,carrying_interface(backend,state),state['kept'],state['kept_flags'])
    backend.unguard()
    for key in ('kept','kept_flags','kept_at','kept_tx'):state.pop(key,None)
    state.update(owned=[],clients_kept=kept)
    save(state)
    boot_step('pair kept clients released')


# Owner Option A (07.11.2026, MT3000 2.1.0-alpha10-1: a Stop from OBSERVING took both tunnels down after 21.8 s; with the
# Kill Switch on and no direct WAN exit the LAN had no internet for about 6 minutes, until the next Start). A Stop turns the
# automation off; it never leaves the LAN without a working VPN tunnel. Before, the cleanup stopped every owned client
# (ifdown) and restored its flag - "as before the Start" - but the preparation sets auto=0, so before a Start the clients
# are almost always down and that state was "both tunnels down". release_clients() decides per client, after the route
# restore and with the same outside-change checks before any action:
#   * the client carrying the traffic (the role of the restored session order) is never stopped, also when the owner had
#     it disabled before the Start (its flag stays '0': PAIR-STOP-KEPT-CARRYING); a carrier that is not proven keeps
#     every client (an unknown route is carrying);
#   * a client the owner had enabled before the Start (flag '0') is left as it is;
#   * only a non-carrying client the owner had disabled (flag '1') is stopped and its flag restored - unless the carrying
#     client is not up while this one is: then it is the last working tunnel and stays (PAIR-STOP-KEPT-LAST-TUNNEL).
# The caller clears owned (GL manages the tunnels from here) and records clients_kept for the STOPPED publication (with
# vpn_up). After a power cut a kept client comes back only when the owner's pre-Auto autostart says so:
# preparation_control.restore_autostart puts the saved `auto` value back after the owner's Stop. R4 (owner decision
# 07.11.2026 "Stop = automation only", applied 08.11.2026): the recovery after a supervisor restart (recover) follows the
# same rule - before, it stopped every owned client and restored its flag (ROADMAP Lua item 5). Only the cleanup of a failed
# Start (phase STARTING) keeps the old full release: it returns the clients that Start brought up.
# Lua: pair.release_clients, pair.carrying_interface.
STOP_KEPT_CARRYING='PAIR-STOP-KEPT-CARRYING'
STOP_KEPT_LAST='PAIR-STOP-KEPT-LAST-TUNNEL'


def carrying_interface(backend,state):
    """The client that carries the LAN traffic once the live order is the session's own (after the cleanup's restore),
    or None when that is not proven (another live order, no policy roles, no single managed interface for the role's
    profile in the inventory). Never raises."""
    import native_switch as n
    from pair_policy import role
    from pair_interfaces import state as state_interfaces
    try:
        roles=state.get('policy_roles')
        if not isinstance(roles,dict) or backend.order()!=(state['order'],state['policy_hash']):return None
        identifier=roles[role(roles,state['order'])+'_id']
        from agent import inventory
        names=[p.get('interface') for p in inventory()['profiles'] if isinstance(p,dict) and p.get('id')==identifier]
        return names[0] if len(names)==1 and names[0] in state_interfaces(state) else None
    except (n.Refused,OSError,ValueError,KeyError,TypeError,AttributeError,subprocess.SubprocessError):return None


def _client_up(interface):
    try:return bool(interface_up(interface))
    except (OSError,ValueError,subprocess.SubprocessError):return False


def release_clients(state,carrying,clients=None,flags=None):
    """-> the clients left as they are (kept), in their order. clients/flags: the cleanup's owned clients with before_flags
    (default), release_kept's kept clients with kept_flags."""
    import native_switch as n
    from pair_interfaces import state as state_interfaces
    managed=state_interfaces(state)
    clients=list(state['owned'] if clients is None else clients)
    flags=state['before_flags'] if flags is None else flags
    carrier_up=carrying is not None and _client_up(carrying)
    kept=[]
    for interface in reversed(clients):
        # Never act after an external identity/configuration change (the firewall: the stock client edits it while up).
        if normalized_network(network(),managed) != state['network_identity']:raise ValueError('PAIR-EXTERNAL-NETWORK-CHANGE')
        if changed(state, configs(managed), skip=('firewall',)):raise ValueError('PAIR-EXTERNAL-CONFIG-CHANGE')
        if carrying is None or interface==carrying:
            if flags[interface]=='1':
                _log('%s: %s stays up, it carries the traffic%s (it was disabled before Auto; GL manages it now)'
                     %(STOP_KEPT_CARRYING,interface,'' if carrying else ' or the route is not proven'))
            kept.insert(0,interface);continue
        if flags[interface]!='1':
            kept.insert(0,interface);continue  # enabled by the owner before Auto: left as it is
        if not carrier_up and _client_up(interface):
            _log('%s: %s stays up, the carrying %s is not up (it was disabled before Auto; GL manages it now)'%(STOP_KEPT_LAST,interface,carrying))
            kept.insert(0,interface);continue
        boot_step('pair cleanup ifdown '+interface)
        n.command(['ifdown', interface], timeout=20)
        quiet(45)
        boot_step('pair cleanup quiet '+interface)
        set_disabled(state, interface, '1')
        if Path('/sys/class/net', interface).exists():raise ValueError('PAIR-PROFILE-STOP-UNVERIFIED')
    return kept


def vpn_up(state):
    """True when a client of the pair is up (the STOPPED publication; the page warns when none is). Never raises."""
    from pair_interfaces import state as state_interfaces
    if not isinstance(state,dict) or not state:return None
    try:managed=state_interfaces(state)
    except (ValueError,TypeError):return None
    return any(_client_up(name) for name in sorted(managed))


def stopped_status(state,restored):
    value={'state':'STOPPED','mode':'continuous-pair','proof_scope':MODE,'original_restored':restored,'blockers':[]}
    if isinstance(state,dict) and isinstance(state.get('clients_kept'),list):value['clients_kept']=list(state['clients_kept'])
    if isinstance(state,dict) and state.get('storage_error')==STORAGE_CODE:value.update(reason=STORAGE_CODE,blockers=[STORAGE_CODE])  # F-155-4
    up=vpn_up(state)
    if up is not None:value['vpn_up']=up
    return value


# Owner decision 01.11.2026 (variant D, BOOT-RECOVERY-2026-11-01.ru.md; physical power cuts on beta1): after a boot
# with a completed switch on the reserve (journal COMMITTED or HELD-ON-RESERVE, current role target) the cleanup
# waited ~60-130 s for the primary proof before it could end the session, and only then the boot resume's Start was
# accepted. Now, when the boot resume will press Start, the primary is not proven yet and the reserve route is proven
# freshly (attest_policy verified with role target, the reserve healthy by a fresh probe, the live order the
# journal's), the old session hands over: it ends STOPPED with handover={tx,order,policy_hash,at} (and its kept
# clients, variant C), the guard stays VPN-only, the journal is untouched. Start accepts exactly this journal; the
# new session's begin() checks everything again and then records the adoption in the journal (COMMITTED,
# BOOT-RESERVE-ADOPTED, boot_adopted={session,time,from_phase,from_reason}, confirmed=now so min_dwell counts from
# here, no manual request). The normal committed return policy brings it back to the primary. Any failed check, an
# owner Stop, no Start within KEEP_SECONDS, a failed boot resume: release_handover() and today's path. Interrupted
# switches never get here: they roll back as before (03.11.2026: unless forward_resume.py finished one after a restart
# without a boot; that COMMITTED journal gets its own handover, see _resume_pending). One handover per boot (RAM marker).
# Lua: pair.boot_handover.
HANDOVER_FILE='pair-handover.json'


def has_handover(state):
    return isinstance(state,dict) and state.get('phase')=='STOPPED' and isinstance(state.get('handover'),dict)


def handover_matches(state,journal):
    return (has_handover(state) and isinstance(journal,dict) and state['handover'].get('tx')==journal.get('tx')
            and journal.get('phase') in ('COMMITTED','HELD-ON-RESERVE'))


def _reserve_proven(backend,journal,selection=None):
    kernel=backend.attest_policy(selection)
    if not isinstance(kernel,dict) or kernel.get('verified') is not True or kernel.get('role')!='target':return None
    if backend.health(journal['target']) is not True:return None
    return kernel


# 01.11.2026 (MT3000 sysrq-b on beta3: no handover, no reason in the log): the checks run on every cleanup pass, each
# refusal is logged once per reason (BOOT-RECOVERY-STEP: handover refused <reason>). The reserve health is the backend's
# live probe (health()), never the monitor samples. Only the reserve has to be up: the primary may still be connecting
# (all owned clients are kept and adopted). RAM marker HANDOVER_FILE: {state:'waiting',first} -> {state:'handed'}.
# HOR-1a (PC power-cut matrix 10.11.2026, 285/285 cases "Auto on the reserve, primary dead"): the checks stopped after
# HANDOVER_WAIT=60 s from the first one and the handover was refused for good, but after a real boot the reserve is usable
# later (vendor settling up to 150 s and more, a late WAN, a reserve AUTH_FAILED for minutes): the journal stayed
# HELD-ON-RESERVE, every resume Start was refused TRANSACTION-IN-PROGRESS for the hour and after it. Now the checks go on
# for as long as the owner's resume still presses Start (handover_pending: the boot window, the boot resume's hour and its
# 10-minute retries after it); an owner Stop, a SKIPPED or final resume end them. Lua: pair.boot_handover.
HANDOVER_KEEP=KEEP_SECONDS+120  # a handover waits for one slow retry of the boot resume (boot_resume.SLOW_EVERY=600) and its slack
_handover_logged=[None]


def handover_log_reset():_handover_logged[0]=None


# a12-5 (MT3000 plug P3 on 2.1.0-alpha12-4, cycles 1-3, 10.11.2026): only the last refusal reason was kept (PRIMARY-PROVEN at
# 201/778/625 s), so what blocked the handover while the reserve was up (~410 s in cycle 2) was lost. The RAM marker now keeps
# a bounded HISTORY of the reason changes [{reason, at (uptime s)}] (the newest HANDOVER_HISTORY; a repeat adds nothing) and
# every rewrite of the marker carries it. Diagnostic only: no decision reads it (status.pair_handover shows it). Lua: pair.lua.
HANDOVER_HISTORY=8
# a12-5 bounded wait (owner rule 10.11.2026: hold on to the first WORKING channel): a proven primary refuses the handover
# (PRIMARY-PROVEN: today's return path, which then waits for the damped return hold, cycle 1: Auto back only at 351 s) only for
# PRIMARY_GRACE s from the first handover check. After it a reserve that passes the whole proof of handover_check (role, orders,
# kernel verified with role target, the live health probe) is handed over also with a proven primary; the running tick returns
# to the primary later by the return policy. Every other refusal is unchanged. Lua: pair.PRIMARY_GRACE.
PRIMARY_GRACE=45


def _history_add(marker,reason,at):
    old=marker.get('history') if isinstance(marker,dict) else None
    history=[x for x in old if isinstance(x,dict)] if isinstance(old,list) else []
    if not history or history[-1].get('reason')!=reason:history.append({'reason':reason,'at':at})
    return history[-HANDOVER_HISTORY:]


def _carry(marker,**fields):
    """A rewrite of the marker keeps its diagnostic keys (reason, reason_at, history)."""
    out={key:marker[key] for key in ('reason','reason_at','history') if isinstance(marker,dict) and key in marker}
    out.update(fields)
    return out


def primary_grace_over():
    """PRIMARY_GRACE s have passed since the first handover check of this boot (the RAM marker 'waiting', uptime 'first')."""
    from agent import RUNTIME,read_json
    try:marker=read_json(RUNTIME/HANDOVER_FILE,{})
    except (OSError,ValueError):return False
    if not isinstance(marker,dict):return False
    first=marker.get('first')
    if marker.get('state')!='waiting' or type(first) not in (int,float):return False
    now=_uptime()
    return first<=now and now-first>=PRIMARY_GRACE


def _handover_refused(reason):
    if _handover_logged[0]!=reason:
        _handover_logged[0]=reason;boot_step('handover refused '+reason)
        # MT3000 P3 10.11.2026: the boot step log is gone after 600 s of uptime (and logread may be empty): the RAM marker keeps
        # the last refusal reason and when it changed, so a held reserve says why it is not handed over. One RAM write per new
        # reason, never while handed. Lua: pair.handover_refused.
        try:
            from agent import RUNTIME,atomic_json,read_json
            marker=read_json(RUNTIME/HANDOVER_FILE,{})
            if isinstance(marker,dict) and marker.get('state')=='waiting':
                text=str(reason)[:120];at=float(_uptime())
                atomic_json(RUNTIME/HANDOVER_FILE,dict(marker,reason=text,reason_at=at,history=_history_add(marker,text,at)))
        except (OSError,ValueError,TypeError):pass
    return False


def handover_check(backend,state,journal,context):
    """-> (None, kernel) when the reserve route can be handed over, else (the refusal reason, None)."""
    from pair_policy import current_role,state_order_matches
    current=current_role(journal)
    if current!='target':return 'ROLE %s'%current,None
    if context['session_order']!=state['order']:return 'SESSION-ORDER',None
    # a primary already proven returns at once on today's path; the handover only replaces the wait for the proof.
    # K2 (formal model 03.11.2026): "proven" with the flap-damping hold of the failover ledger, as the running tick
    # (ledger_hold): a restart must not turn a flapping primary into a proven one. a12-22: the hold of cleanup_hold_fast (boot_hold:
    # the damped hold, or primary_stable by this boot's unused fast return), so the refusal and the cleanup's return agree
    from recovery_settings import normalized
    settings=backend.policy()['settings']
    hold=boot_hold(settings)[0]
    if hold>normalized(settings)['primary_stable']:settings=dict(settings,recovery_primary_stable=hold)
    # HOR-1b (power-cut matrix 10.11.2026, 444 cases): under hold_reserve nothing returns from a working reserve - the cleanup
    # holds it (pair_hold_reason pins it) and the Start was refused TRANSACTION-IN-PROGRESS for good. The policy keeps the
    # reserve, so the handover adopts it also with a proven primary (a reserve proven failed is returned by the cleanup:
    # cleanup_reason, the F-80 rescue). Under healthy_primary a proven primary still returns on today's path.
    # a12-5: the proven primary wins only within PRIMARY_GRACE of the first check; after it the first working channel is kept
    from recovery_settings import keeps_reserve  # a12-38: hold_reserve or priority_channel on the reserve
    if (not keeps_reserve(normalized(settings)) and not primary_grace_over()
            and backend.recovery_ready(journal['source'],settings) is True):
        return 'PRIMARY-PROVEN',None
    if not state_order_matches(state,journal,backend.order()):return 'ORDER',None
    kernel=backend.attest_policy()
    if not isinstance(kernel,dict) or kernel.get('verified') is not True:
        # a12-6: the failing check (attest_policy 'site') goes into the reason, so the RAM marker's history names it
        site=kernel.get('site') if isinstance(kernel,dict) and isinstance(kernel.get('site'),str) and kernel.get('site') else None
        return 'KERNEL %s%s'%(kernel.get('code') if isinstance(kernel,dict) and kernel.get('code') else 'UNVERIFIED','@'+site if site else ''),None
    if kernel.get('role')!='target':return 'KERNEL-ROLE %s'%kernel.get('role'),None
    health=backend.health(journal['target'])
    if health is not True:return 'RESERVE-HEALTH %s'%('UNKNOWN' if health is None else str(health).lower()),None
    return None,kernel


# a12-8 FAST BOOT core (owner 11.11.2026 "быстрый интернет после включения", setting boot_mode 'fast' default | 'same').
# On the prepared MT3000 the stock vpn-client boot is removed (PREP-STOCK-VPN-BOOT), rtp2.sh builds nothing at the boot and the LAN has
# no route at all (ip rule 9920 blackholes br-lan: fail closed, no WAN path) until the resume session applies the policy (~200 s
# after power-on on the plug tests). Now, when the supervisor starts after a boot with a SETTLED journal (none / ROLLED-BACK; a held
# reserve keeps the a12-6 boot handover rebuild), the owner's Auto wanted (boot_resume.wanted: the resume marker, no newer Stop latch)
# and boot_mode 'fast', the stock route policy of the SAVED order is built at once (backend.boot_kernel_unrouted: MT3000, a wholly
# unrouted kernel, vendor lock free; backend.boot_rebuild: the stock boot prefix + rtp2.sh). The LAN then goes out through the first
# channel of that order as soon as its tunnel is up; GL's killswitch chains and the per-tunnel blackhole routes keep it VPN-only (a
# tunnel that is down drops, never WAN; owner rule 11.11: no VPN = no internet, wait). Nothing is written to flash by us, no
# session, no Start: Auto itself still starts only through the owner's resume (never silently); an owner Stop (newer latch) skips
# it. Power-cut safe: RAM kernel state only; a cut repeats it on the next boot. 'same': today's path. Lua: pair.boot_fast_carry.
BOOT_MODES=('fast','same')


def boot_mode(settings):
    """The owner's choice for the first minutes after a power-on: 'fast' (default, also for any unknown value) or 'same'."""
    value=settings.get('boot_mode') if isinstance(settings,dict) else None
    return value if value in BOOT_MODES else 'fast'


def boot_fast_carry(backend):
    """a12-10: thin wrapper (the a12-8 rebuild is now early_carry's carry_build, under carry.lock): True when this call carried. Never raises."""
    try:return early_carry_once(backend) in ('CARRY','BOOT-CARRY-SAVED-FIRST')
    except Exception:return False  # noqa: BLE001


# a12-10 EARLY CARRY (owner rule 11.11.2026 09:45, overrides 'first PROVEN'): by default (boot_mode 'fast') the LAN is carried by the first
# tunnel of the pair that netifd reports up AND that passes ONE quick probe through itself (backend.recheck(id,1): DNS + HTTPS, 1 s wait),
# at once: no backend.health, no wait_quiet, no attestation. Watched from the netifd start by the hotplug script 61-homensai-carry
# (auto.lua carry-watch, one watcher per boot under carry.lock) and once by the supervisor at its start. The stock graph is built first when
# the kernel is wholly unrouted (backend.carry_build: recovery prefix + ONE rtp2.sh, never waits); GL's killswitch keeps it VPN-only. The
# marker (RAM) is written BEFORE the swap. Nothing else is written: no Start, no session, no journal, no UCI, no flash. Lua: pair.early_carry.
EARLY_PROBE_SECONDS=1
EARLY_STOP=('CARRY','BOOT-CARRY-SAVED-FIRST','DONE','CARRYING','BOOT-CARRY-PLATFORM','MODE','BOOT-CARRY-NOT-WANTED','SESSION','WINDOW')
CARRY_LOCK_FILE='carry.lock'


def _carry_holder(path):
    """The pid in a lock file, or None."""
    try:text=Path(path).read_text().strip()
    except (OSError,ValueError):return None
    return text if text.isdigit() else None


def _carry_alive(pid):
    """The pid is one of our processes (auto.lua / native_switch / pair_auto) still running."""
    try:raw=Path('/proc/%s/cmdline'%pid).read_bytes()
    except OSError:return False
    return b'auto.lua' in raw or b'native_switch' in raw or b'pair_auto' in raw


def carry_lock(runtime=None):
    """Non-blocking RAM lock RUNTIME/carry.lock (an atomic link(2) of a file holding our pid; a dead holder is replaced): the token, or None when busy. Lua: pair.carry_lock."""
    import os
    try:
        if runtime is None:
            from agent import RUNTIME as runtime
        base=Path(runtime);lock=base/CARRY_LOCK_FILE;me=str(os.getpid())
        tmp=base/('%s.%s'%(CARRY_LOCK_FILE,me))
        for _ in range(2):
            tmp.write_text(me)
            try:
                try:os.link(str(tmp),str(lock));return str(lock)
                except FileExistsError:pass
            finally:
                try:tmp.unlink()
                except OSError:pass
            holder=_carry_holder(lock)
            if holder is None:continue
            if holder==me or _carry_alive(holder):return None
            try:lock.unlink()
            except OSError:pass
        return None
    except OSError:return None


def carry_unlock(token):
    """Release the lock when it is ours. Lua: pair.carry_unlock."""
    import os
    try:
        if token and _carry_holder(token)==str(os.getpid()):Path(token).unlink()
    except OSError:pass


def carry_lock_busy(runtime=None):
    """Another live process holds carry.lock (the early watcher is at work). Lua: pair.carry_busy."""
    import os
    try:
        if runtime is None:
            from agent import RUNTIME as runtime
        holder=_carry_holder(Path(runtime)/CARRY_LOCK_FILE)
    except Exception:return False  # noqa: BLE001
    return holder is not None and holder!=str(os.getpid()) and _carry_alive(holder)


# a12-10 review: the pair state lives on flash and still says RUNNING after a power cut until this boot's recovery rewrites it, so a
# persisted RUNNING/STARTING is a live session only when a session of THIS boot began (begin and the boot handover call
# fast_carry_release first, which writes the RAM mark carry-session.json {boot_id}). Without it the watcher would stop at once (SESSION)
# on every boot that was cut while Auto ran. Lua: pair.carry_session_mark / carry_session_live.
SESSION_MARK_FILE='carry-session.json'


def carry_session_mark():
    """RAM mark: a session of this boot begins (no early carry from now on). Never raises."""
    try:
        from agent import RUNTIME,atomic_json
        atomic_json(RUNTIME/SESSION_MARK_FILE,{'boot_id':carry_boot_id()})
    except (OSError,ValueError,TypeError):pass


def carry_session_live():
    """A session began in this boot (the RAM mark of this boot_id)."""
    try:
        from agent import RUNTIME,read_json
        row=read_json(RUNTIME/SESSION_MARK_FILE,None)
        return isinstance(row,dict) and row.get('boot_id')==carry_boot_id()
    except (OSError,ValueError,TypeError):return False


def carry_session_phase():
    """a12-24 (plug alpha12-23 P3): the phase of the persisted pair session record (STARTING, RUNNING, STOPPING, STOPPED, HELD, FAILED)
    or None (none, unreadable). The session mark says only that a session of this boot BEGAN (a refused boot handover writes it too);
    own_step's SESSION-GL release waits for RUNNING. Review G1: RUNNING counts only when THIS boot wrote it (SESSION_RUN_FILE of this
    boot and this record id); a record still RUNNING from the boot before the power cut reads STARTING. Read-only, never raises.
    Lua: pair.carry_session_phase."""
    try:
        state=read_state()
        if isinstance(state,dict) and isinstance(state.get('phase'),str):
            if state['phase']=='RUNNING':
                from agent import RUNTIME,read_json
                row=read_json(RUNTIME/SESSION_RUN_FILE,None)
                if not (isinstance(row,dict) and row.get('boot_id') is not None and row.get('boot_id')==carry_boot_id()
                        and row.get('id')==state.get('id')):return 'STARTING'
            return state['phase']
        return None
    except Exception:return None  # noqa: BLE001


# boot-B/P2 (owner decision 11.11.2026 18:41; plug data alpha12-10 P2a/P2b: a power cut during APPLYING to the reserve, tunnels up at
# 67-75 s, the boot rollback of the interrupted switch waited ROLLBACK-BOOT-RETRY: KERNEL-POLICY-UNVERIFIED from ~101/107 s to
# ~160/168 s while the LAN had no internet): the supervisor's boot recovery writes this RAM mark {boot_id, tx} right before it carries
# the LAN and starts the rollback (native_switch.serve / auto.recover). Only with it the own carry may act while the journal is in a
# rollback phase (pair_own.own_gate), and only for that transaction of this boot: a live switch (another tx) and a later boot (a power
# cut clears RAM; another boot_id) never see it. Lua: pair.carry_rollback_mark / carry_rollback_live.
ROLLBACK_PHASES=('ARMED','APPLYING','WAIT-CLIENT','RESTORING')
CARRY_ROLLBACK_FILE='carry-rollback.json'


def carry_rollback_mark(journal):
    """RAM mark: the boot recovery rolls back journal['tx'] now. True when written; never raises."""
    try:
        tx=journal.get('tx') if isinstance(journal,dict) else None
        if not isinstance(tx,str) or not tx:return False
        from agent import RUNTIME,atomic_json
        atomic_json(RUNTIME/CARRY_ROLLBACK_FILE,{'boot_id':carry_boot_id(),'tx':tx})
        return True
    except (OSError,ValueError,TypeError):return False


def carry_rollback_live(journal):
    """The journal is in a rollback phase of the transaction the boot recovery of THIS boot marked. Read-only, never raises."""
    try:
        if not isinstance(journal,dict) or journal.get('phase') not in ROLLBACK_PHASES:return False
        tx=journal.get('tx')
        if not isinstance(tx,str) or not tx:return False
        from agent import RUNTIME,read_json
        row=read_json(RUNTIME/CARRY_ROLLBACK_FILE,None)
        return isinstance(row,dict) and row.get('tx')==tx and row.get('boot_id')==carry_boot_id()
    except (OSError,ValueError,TypeError):return False


def carry_rollback_done(journal):
    """a12-50 (9561 class, plug -49 nt10-plugp23755 P2.3 and -48 22:51): the boot recovery of THIS boot rolled journal['tx'] back
    (ROLLED-BACK, the RAM rollback mark of this boot and tx) while the own carry of that rollback still carries the LAN. Before,
    rollback_carry_table accepted our rule only while the journal was in a rollback phase or a session of this boot began; the pair
    cleanup of the old session (Auto off, before the resume Start) then refused its rollback to the session order
    KERNEL-POLICY-UNVERIFIED on our own rule 5000 (rule_bindings) every ~10 s until the carry was handed to GL at own_at + 300 s
    (Auto ~430 s), and with GL's graph wholly missing the stock repair (missing_only) was never allowed either. Read-only, never
    raises. Lua: pair.carry_rollback_done."""
    try:
        if not isinstance(journal,dict) or journal.get('phase')!='ROLLED-BACK':return False
        tx=journal.get('tx')
        if not isinstance(tx,str) or not tx:return False
        from agent import RUNTIME,read_json
        row=read_json(RUNTIME/CARRY_ROLLBACK_FILE,None)
        return isinstance(row,dict) and row.get('tx')==tx and row.get('boot_id')==carry_boot_id()
    except (OSError,ValueError,TypeError):return False


def early_gate(backend):
    """None while the early carry may act, else the first failing gate (read-only). Lua: pair.early_gate."""
    import native_switch as n
    if backend.carry_platform() is not True:return 'BOOT-CARRY-PLATFORM'
    if float(_uptime())>FAST_CARRY_WINDOW:return 'WINDOW'
    if boot_mode(backend.policy().get('settings',{}))!='fast':return 'MODE'
    from boot_resume import wanted
    want=wanted()
    if (want[0] if isinstance(want,tuple) else want) is not True:return 'BOOT-CARRY-NOT-WANTED'
    state=read_state()
    if isinstance(state,dict) and state.get('phase') in ('RUNNING','STARTING') and carry_session_live():return 'SESSION'
    marker=carry_marker()
    if marker is not None:
        if marker.get('done') is True:return 'DONE'
        if marker.get('swapped') is True:return 'CARRYING'
    try:phase=n.journal_read().get('phase')
    except n.Refused:return 'JOURNAL'
    if phase not in (None,'ROLLED-BACK','COMMITTED','HELD-ON-RESERVE'):return 'JOURNAL'  # the recovery of a cut transaction owns the kernel
    return None


def early_carry(backend,iface=None):
    """One early-carry pass (< 3 s, + rtp2.sh when the graph must be built). Returns a short status string, never raises. Lua: pair.early_carry."""
    import native_switch as n
    try:
        reason=early_gate(backend)
        if reason is not None:return reason
        members=backend.carry_pair()
        if iface is not None and iface not in [m['interface'] for m in members]:return 'NOT-PAIR'
        exists={m['id'] for m in members if backend.tunnel_up(m) is True}
        if not exists:return 'WAIT'
        try:view=backend.carry_view()
        except n.Refused as error:
            code=str(error.args[0]) if error.args else 'REFUSED'
            if code!='BOOT-CARRY-GRAPH':return code
            try:built=backend.carry_build()
            except n.Refused as busy:
                code=str(busy.args[0]) if busy.args else 'REFUSED'
                return 'BUSY' if code=='VENDOR-WORKER-BUSY' else code
            if built is not True:return 'BOOT-CARRY-NO-GRAPH'
            boot_step('fast boot: stock route policy built for the early carry')
            fast_boot_write('waiting-vpn')
            view=backend.carry_view()
        profiles,tunnels=view['profiles'],view['tunnels']
        saved=profiles[0]
        marker=carry_marker()
        if marker is not None and marker.get('carrier') in profiles and view['kernel_first']==tunnels[profiles.index(marker['carrier'])]:return 'CARRYING'
        picked=None
        for ident in profiles:
            if ident in exists and backend.recheck(ident,EARLY_PROBE_SECONDS) is True:picked=ident;break
        if picked is None:return 'WAIT'
        tunnel=tunnels[profiles.index(picked)]
        swapped=picked!=saved
        carry_store({'carrier':picked,'primary':saved,'swapped':swapped,'used':True,'done':not swapped,'early':True})  # intent first
        did=False
        if view['kernel_first']!=tunnel:
            try:backend.carry_swap(picked)
            except n.Refused as error:
                code=str(error.args[0]) if error.args else 'REFUSED'
                if code=='BOOT-CARRY-UNVERIFIED':
                    boot_step('fast boot: carry swap unverified');return 'BOOT-CARRY-SWAP-FAILED'
                carry_store({'swapped':False,'done':False})  # the swap did not happen: the next pass tries again
                return 'BUSY' if code=='VENDOR-WORKER-BUSY' else code
            did=True
        boot_carry({'id':picked,'name':picked},'source' if picked==saved else 'target')
        fast_boot_write('carrying',picked)
        carry_log('fast boot: carry on %s at %d s (no proof)'%(picked,int(_uptime())))
        return 'BOOT-CARRY-SAVED-FIRST' if (picked==saved and not did) else 'CARRY'
    except n.Refused as error:return str(error.args[0]) if error.args else 'REFUSED'
    except Exception:return 'ERROR'  # noqa: BLE001 -- never raises


def early_carry_once(backend):
    """The supervisor's one call, under carry.lock (busy = the watcher is at work: 'LOCKED'). Lua: pair.early_carry_once."""
    token=carry_lock()
    if token is None:return 'LOCKED'
    try:return own_then_early(backend)
    finally:carry_unlock(token)


# a12-21 (T_lan <= 70 s after power-on; plug: tunnel up ~70 s, carry ~73 s): between two passes the watcher waits CARRY_WAIT_SLICES
# slices of CARRY_WAIT_SLICE s (~1 s, as before) and wakes at once when the ifup hotplug 61-homensai-carry left the RAM kick file
# RUNTIME/carry.kick (written tmp + mv). The kick is consumed (removed); a missing or unremovable file is no kick. So the own carry is
# placed within ~0.5 s of a tunnel's ifup, while the hotplug itself never waits. Lua: pair.CARRY_KICK_FILE / carry_kicked / carry_wait
CARRY_KICK_FILE='carry.kick'
CARRY_WAIT_SLICE=0.25
CARRY_WAIT_SLICES=4


def carry_kicked(runtime=None):
    """Consume the hotplug's kick: True when RUNTIME/carry.kick existed and was removed. Never raises. Lua: pair.carry_kicked."""
    try:
        if runtime is None:
            from agent import RUNTIME as runtime
        os.unlink(str(Path(runtime)/CARRY_KICK_FILE));return True
    except Exception:return False  # noqa: BLE001


def carry_wait(nap=None,runtime=None):
    """The watcher's pause between two passes: 'KICK' at once on a kick, else 'SLEPT' after the slices. Lua: pair.carry_wait."""
    nap=nap or time.sleep
    for _ in range(CARRY_WAIT_SLICES):
        if carry_kicked(runtime):return 'KICK'
        nap(CARRY_WAIT_SLICE)
    return 'SLEPT'


def carry_watch(backend,iface=None,sleep=None):
    """The early watcher: one per boot (carry.lock); early_carry about every 1 s (a12-21: at once on the hotplug's kick, carry_wait)
    until it carried, a gate that cannot change in this boot closed (an owner Stop during the loop ends it) or the window is over.
    A test's sleep(seconds) replaces the wait. Lua: pair.carry_watch."""
    wait=(lambda:sleep(1)) if sleep is not None else carry_wait
    token=carry_lock()
    if token is None:return 'LOCKED'
    try:
        lab_boot_start(iface,sleep)  # a12-48 H6/H7 (stand switches; defaults: nothing)
        # a12-14 A1 (owner 12.11.2026): the watcher starts on the first WAN/wwan ifup (~55 s after power-on); the tunnels are brought up
        # here at once instead of at our service start (~75-90 s). Gated and bounded like the service start call (pair_own.own_boot_start).
        try:own_boot_start(backend)
        except Exception:pass  # noqa: BLE001
        for _ in range(FAST_CARRY_WINDOW+5):
            status=own_then_early(backend)
            if status=='BOOT-CARRY-NOT-WANTED':
                stop_restore()
                stop_nudge(backend,sleep)
            if status in EARLY_STOP or status=='HANDED':return status
            wait()
        return 'WINDOW'
    finally:carry_unlock(token)


# a12-48 H7 (stand switch lab.ntp_wait s, default 0 = no wait): the boot watcher waits before its first step until the wall clock stepped
# by at least NTP_STEP s against the uptime (the NTP step of the RTC-less router) or lab.ntp_wait s passed; one LAB-SWITCH-ACTION line.
# H6 (lab.boot_hook 'lan': the hotplug 61-homensai-carry also starts the watcher on the LAN ifup): one line with the starting event.
# Lua: pair.lab_boot_start
NTP_STEP=2
NTP_POLL=0.5


def lab_boot_start(iface=None,sleep=None):
    """-> 'OFF' | 'STEP' | 'TIMEOUT'. Never raises."""
    try:
        if _lab('boot_hook','wan')!='wan':
            _lab_action('boot_hook','boot watcher started by %s at %d s'%(iface or '-',int(float(_uptime()))))
        limit=_lab('ntp_wait',0)
        if type(limit) is not int or limit<=0:return 'OFF'
        nap=sleep or time.sleep
        start=float(_uptime());base=time.time()-start
        for _ in range(int(limit/NTP_POLL)+2):
            up=float(_uptime());step=(time.time()-up)-base
            if abs(step)>=NTP_STEP:
                _lab_action('ntp_wait','wall clock stepped %d s at %d s after %d s of wait; the boot watcher goes on'%(int(step),int(up),int(up-start)))
                return 'STEP'
            if up-start>=limit:break
            nap(NTP_POLL)
        _lab_action('ntp_wait','no NTP step within %d s at %d s; the boot watcher goes on'%(limit,int(float(_uptime()))))
        return 'TIMEOUT'
    except Exception:return 'OFF'  # noqa: BLE001


def stop_restore():
    """a12-43 (plug -39/-40/-41 P4/P8, 27 boots: in every boot where the early stock reload PREP-STOCK-NETWORK-APPLIED ran at 54-69 s GL
    did not rotate; it ran from the service's first pass only, and the service starts behind rcS at 52-71 s or later): under the owner's
    Stop the watcher (first WAN/wgclient ifup) also runs the after-Stop restore once, so the restored autostart and its one stock reload
    are applied by the WAN ifup at the latest, before GL's start window. The restore re-checks every condition under the control lock;
    a boot whose Stop finished before the power cut has no record left (nothing runs, no child). Never raises. Lua: pair.stop_restore."""
    if _lab('prep_early',True) is not True:  # a12-48 H8 (lab.prep_early 0): the restore from the service's first pass only (-42)
        try:up=int(float(_uptime()))
        except Exception:up=-1  # noqa: BLE001
        _lab_action('prep_early','the after-Stop restore is not run by the boot watcher at %d s'%up,0)
        return None
    try:
        from preparation_control import autostart_after_stop
        return autostart_after_stop()
    except Exception:return None  # noqa: BLE001


def stop_nudge(backend,sleep=None):
    """a12-40 (owner 16.11.2026, P4.1 / VPN-FLT-046): under the owner's Stop the watcher (first WAN ifup, ~66 s) observes GL's own
    WireGuard client and runs GL's KEYPAIR-CREATED handler once when GL's event waits behind its kmwan hotplug (gl_nudge.py). The gate
    is re-read on every pass (a Start ends it). Never raises. Lua: pair.stop_nudge."""
    if _lab('gl_nudge',True) is not True:  # a12-48 H5 (lab.gl_nudge 0): no observation, no nudge (as -39)
        try:up=int(float(_uptime()))
        except Exception:up=-1  # noqa: BLE001
        _lab_action('gl_nudge','no gl_nudge watch under Stop at %d s'%up,0)
        return 'OFF'
    try:
        import gl_nudge
        import pair_own
        return gl_nudge.watch(backend,lambda:pair_own.own_gate(backend)[0]=='BOOT-CARRY-NOT-WANTED',carry_log,_uptime,sleep)
    except Exception:return 'ERROR'  # noqa: BLE001


def carry_watch_main(arguments):
    """native_switch.py main(): `carry-watch <iface>`: prints the final status, returns 0 (hotplug never cares)."""
    try:
        import native_switch as n
        from agent import RUNTIME
        RUNTIME.mkdir(parents=True,exist_ok=True)
        status=carry_watch(n.Linux(),arguments[0] if arguments else None)
    except Exception:status='ERROR'  # noqa: BLE001
    print(status)
    return 0


# a12-9 EARLY CARRY on the first proven tunnel (owner decisions 11.11.2026: #2 any first proven VPN tunnel, #6 back to the primary
# after 60 s of stability, ONE move). While no pair session runs (the boot window before the resume session begins: pair phase not
# RUNNING/STARTING, journal none/ROLLED-BACK), boot_mode 'fast', Auto wanted, the kernel the stock graph of the saved UCI order
# (fast_policy.plan finds exactly the two jumps), a fresh backend.health probe says the saved-first channel is NOT healthy and the
# other one IS: ONE atomic iptables-restore --noflush swaps the two TUNNEL jumps of mangle ROUTE_POLICY (backend.carry_swap). Volatile
# kernel state only: no UCI, no journal, no rtp2.sh - a power cut or any GL rebuild returns to the saved order. The saved-first channel
# healthy FAST_CARRY_BACK s in a row (hysteresis) moves it back, once. begin's first step (fast_carry_release) undoes the swap; begin's
# own apply rebuilds the kernel from the unchanged UCI = the swap back. Owner Stop: wanted() turns false, no swap, a swap is undone by
# the Stop's stock reload (rebuild from the UCI) or by this tick. RAM marker fast-carry.json. Lua: pair.fast_carry_tick.
FAST_CARRY_FILE='fast-carry.json'
FAST_CARRY_EVERY=5
FAST_CARRY_WINDOW=600
FAST_CARRY_BACK=60
_carry_checked=[None]


def carry_boot_id():
    return Path('/proc/sys/kernel/random/boot_id').read_text().strip()


OWN_HANDOVER_WAIT=30  # a12-13: seconds a boot handover waits for the own carry's hand-off to GL before releasing it


def carry_marker():
    """The RAM marker of this boot, or None. Lua: pair.carry_marker."""
    from agent import RUNTIME,read_json
    try:row=read_json(RUNTIME/FAST_CARRY_FILE,None)
    except (OSError,ValueError):return None
    return row if isinstance(row,dict) and row.get('boot_id')==carry_boot_id() else None


def carry_store(row):
    """One RAM write of the marker (atomic temp+rename), stamped with the boot and the uptime. Lua: pair.carry_store."""
    from agent import RUNTIME,atomic_json
    row=dict(row,boot_id=carry_boot_id(),uptime=float(_uptime()))
    atomic_json(RUNTIME/FAST_CARRY_FILE,row)
    return row


def carry_log(text):
    takeover_journal.event('carry',{'t':text})  # a12-41: gated observation
    boot_step(text)
    try:_log(text)
    except Exception:pass  # noqa: BLE001 -- observation-grade


def carry_gate(backend,marker=None):
    """None while the boot window of the early carry is open, else why not (read-only). Lua: pair.carry_gate."""
    import native_switch as n
    if boot_mode(backend.policy().get('settings',{}))!='fast':return 'MODE'
    from boot_resume import wanted
    want=wanted()
    if (want[0] if isinstance(want,tuple) else want) is not True:return 'BOOT-CARRY-NOT-WANTED'
    phase=n.journal_read().get('phase')
    if phase not in (None,'ROLLED-BACK') and not (isinstance(marker,dict) and marker.get('early') is True and phase in ('COMMITTED','HELD-ON-RESERVE')):return 'JOURNAL'
    state=read_state()
    if isinstance(state,dict) and state.get('phase') in ('RUNNING','STARTING'):return 'SESSION'
    return None


def carry_first(backend):
    """First evaluation: the saved-first channel healthy -> it is the carrier (no swap); else the other one proven -> ONE volatile swap. Lua: pair.carry_first."""
    import native_switch as n
    try:view=backend.carry_view()
    except (n.Refused,OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError):return 'BOOT-CARRY-NO-GRAPH'
    first,other=view['profiles']
    if view['kernel_first']!=view['tunnels'][0]:return 'BOOT-CARRY-KERNEL-ORDER'
    if backend.health(first) is True:
        carry_store({'carrier':first,'primary':first,'swapped':False,'done':True})
        boot_carry({'id':first,'name':first},'source')
        return 'BOOT-CARRY-SAVED-FIRST'
    if backend.health(other) is not True:return 'WAIT'
    current=carry_marker()
    if current is not None and current.get('early') is True:return 'EARLY'  # a12-10: early_carry decided; never swap again
    carry_store({'carrier':other,'primary':first,'swapped':True,'used':True,'done':False})  # intent first: a crash never allows a second swap
    try:backend.carry_swap(other)
    except (n.Refused,OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError) as error:
        boot_step('fast boot: carry swap failed %s'%(error.args[0] if error.args else type(error).__name__));return 'BOOT-CARRY-SWAP-FAILED'
    boot_carry({'id':other,'name':other},'target')
    carry_log('fast boot: carry on %s'%other)
    return 'CARRY'


def carry_back(backend,marker,up):
    """The swapped state: wait for the saved-first channel to be healthy FAST_CARRY_BACK s in a row, then move back once. Lua: pair.carry_back."""
    import native_switch as n
    if marker.get('stay') is True:return 'STAY'  # a12-11: the carry stays on the first working channel (P3: never off a working primary)
    try:view=backend.carry_view()
    except (n.Refused,OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError):
        carry_store(dict(marker,swapped=False,done=True,released='GRAPH'));return 'BOOT-CARRY-GRAPH-GONE'
    profiles,tunnels=view['profiles'],view['tunnels']
    primary=profiles[0]
    if marker.get('carrier')!=profiles[1] or marker.get('primary')!=primary:
        carry_store(dict(marker,swapped=False,done=True,released='REBUILT'));return 'REBUILT'
    if view['kernel_first']==tunnels[0]:
        carry_store(dict(marker,swapped=False,done=True,released='SAVED'));return 'UNDONE'
    if backend.health(primary) is not True:
        if marker.get('since') is not None:carry_store(dict(marker,since=None,sample=up))
        return 'BOOT-CARRY-PRIMARY-WAIT'
    since=marker.get('since');sample=marker.get('sample')
    if type(since) not in (int,float) or since>up or type(sample) not in (int,float) or up-sample>FAST_CARRY_EVERY*6:since=up
    if up-since<FAST_CARRY_BACK:
        carry_store(dict(marker,since=since,sample=up));return 'BOOT-CARRY-STABLE-WAIT'
    try:backend.carry_swap(primary)
    except (n.Refused,OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError):return 'BOOT-CARRY-BACK-RETRY'
    carry_store(dict(marker,swapped=False,done=True,back=True,since=None))
    carry_log('fast boot: back to the saved order after 60 s')
    return 'BACK'


def carry_closed(backend,marker,reason):
    """The gate closed (Stop, mode change, a session or a journal): a swap is undone (Stop, mode) or left to the session's own rebuild. Lua: pair.carry_closed."""
    import native_switch as n
    if not (isinstance(marker,dict) and marker.get('swapped') is True):
        if marker is None and reason=='SESSION':carry_store({'swapped':False,'done':True,'released':'SESSION'})
        return reason
    if reason in ('SESSION','JOURNAL'):
        carry_store(dict(marker,swapped=False,done=True,released=reason));return reason
    try:backend.carry_swap(marker.get('primary'))
    except n.Refused as error:
        if not (error.args and error.args[0]=='BOOT-CARRY-GRAPH'):return 'BOOT-CARRY-UNDO-RETRY'
    except (OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError):return 'BOOT-CARRY-UNDO-RETRY'
    carry_store(dict(marker,swapped=False,done=True,released=reason))
    return reason


def fast_carry_tick(backend):
    """Called by the supervisor's idle loop. Returns a short status string, never raises. Lua: pair.fast_carry_tick."""
    try:wg_side(backend)  # a12-22: the WireGuard endpoint seed's backstop, refresh and Stop cleanup ('OFF' while disabled)
    except Exception:pass  # noqa: BLE001
    try:
        up=float(_uptime())
        marker=carry_marker()
        if marker is not None and marker.get('own') is True:return own_tick(backend)  # a12-11: the own carry (probe, hand-off, Stop) first
        if marker is not None and marker.get('done') is True:return 'DONE'
        active=marker is not None and marker.get('swapped') is True
        if not active and up>FAST_CARRY_WINDOW:return 'WINDOW'
        if not active and marker is not None and marker.get('early') is True:return 'DONE'  # a12-10: early_carry decided; never swap again
        last=_carry_checked[0]
        if type(last) in (int,float) and 0<=up-last<FAST_CARRY_EVERY:return 'RATE'
        _carry_checked[0]=up
        reason=carry_gate(backend,marker)
        if reason is not None:return carry_closed(backend,marker,reason)
        if active:return carry_back(backend,marker,up)
        if carry_lock_busy():return 'BOOT-CARRY-EARLY-WATCH'  # a12-10: the early watcher is at work, the health based fallback waits
        return carry_first(backend)
    except Exception:  # noqa: BLE001 -- observation-grade: the idle loop never fails on it
        return 'ERROR'


def fast_carry_release(backend):
    """begin's first step: undo a volatile swap. True when none is left. Lua: pair.fast_carry_release."""
    import native_switch as n
    carry_session_mark()  # a12-10: a session of this boot begins - the early watcher stops (SESSION)
    if own_session_release(backend) is not True:return False  # a12-11: the session owns the kernel; the own carry goes first
    try:
        marker=carry_marker()
        if marker is None or marker.get('swapped') is not True:return True
        try:backend.carry_swap(marker.get('primary'))
        except n.Refused as error:
            if not (error.args and error.args[0]=='BOOT-CARRY-GRAPH'):raise
        carry_store(dict(marker,swapped=False,done=True,released='BEGIN'))
        boot_step('fast boot: carry undone before the session begins')
        return True
    except Exception:  # noqa: BLE001
        return False


# a12-11 OWN EARLY CARRY at tunnel-up (owner 12.11.2026): the logic lives in pair_own.py (Lua: pair_own.lua attached to pair); these
# names are the stable entry points of the supervisor, the watcher and the tests.
def own_step(backend):
    """One pass of the own early carry (install / probe / switch / hand-off / removal). Never raises. Lua: pair.own_step."""
    import pair_own
    return pair_own.own_step(backend)


def own_tick(backend):
    """The supervisor's idle loop while an own carry is on (under carry.lock). Lua: pair.own_tick."""
    import pair_own
    return pair_own.own_tick(backend)


def own_then_early(backend):
    """The watcher pass: the own carry first, the a12-10 stock path only when the own carry has nothing to do. Lua: pair.own_then_early."""
    import pair_own
    return pair_own.own_then_early(backend)


def own_cleanup_start(backend):
    """Service start: own pieces without a live own marker of this boot are removed. Lua: pair.own_cleanup_start."""
    import pair_own
    return pair_own.own_cleanup_start(backend)


def own_session_release(backend):
    """A session begins: the own carry goes (the session owns the kernel). True when nothing is left. Lua: pair.own_session_release."""
    import pair_own
    return pair_own.own_session_release(backend)


def own_active():
    """alpha12-17: an own carry of this boot is on (read-only, never raises). Lua: pair.own_active."""
    import pair_own
    return pair_own.own_active()


def own_vpn_guard(backend):
    """P7-boot: begin's guard stays VPN-only while an own carry of this boot is on an up pair tunnel. Lua: pair.own_vpn_guard."""
    import pair_own
    return pair_own.own_vpn_guard(backend)


def wg_side(backend):
    """a12-22: the WireGuard endpoint seed's side work of the supervisor's idle loop (pair_own.wg_side). Lua: pair.wg_side."""
    import pair_own
    return pair_own.wg_side(backend)


def own_boot_start(backend):
    """boot-B: the service start of a type B boot brings up the FIRST tunnel of the saved pair (never when Auto was off). Lua: pair.own_boot_start."""
    import pair_own
    return pair_own.own_boot_start(backend)


def rollback_carry_table(backend=None):
    """P2: the routing table of the live own carry of this boot's rollback (kernel_policy accepts exactly that rule), or None. Lua: pair.rollback_carry_table."""
    import pair_own
    return pair_own.rollback_carry_table()




# a12-6, root cause of KERNEL-POLICY-UNVERIFIED (MT3000 plug P3, alpha12-5, 10.11.2026; read-only probes in the held window at
# uptime 91/153/214 s): after a cold boot on the reserve the mangle table had NO route-policy graph at all (no VPN_PREROUTING_HOOK,
# ROUTE_POLICY or TUNNELn chains). GL's rtp2.sh exits at once without /tmp/run/vpn-client-booted, and the stock vpn-client boot
# that creates it is removed by our preparation (PREP-STOCK-VPN-BOOT), so the firewall include built nothing. While the journal
# was held on the reserve nobody ran rtp2.sh: the attestation of the handover failed on every pass (the LAN had no route at
# all, rule 9920 blackholes br-lan) until the damped rollback ran the stock rebuild ~560 s after the boot. The boot handover
# now rebuilds the stock graph of the committed order ONCE per boot, and only when the kernel is unrouted (nothing to
# overwrite: no TUNNEL chain, no LAN mark - the vendor rebuild rule of rollback_recovery), the journal is on the reserve, the
# live order is the journal's and the vendor lock is free. The order is not changed (the UCI is already the reserve's), the
# VPN-only guard of the held journal stays. Then the same pass attests and hands over as before. Lua: pair.boot_rebuild.
BOOT_REBUILD_FIELD='rebuilt'
# a12-19 (plug 12.11.2026 alpha12-18 P3: the one rebuild of the boot failed VENDOR-WORKER-BUSY at 118 s and was never tried again):
# a try refused VENDOR-WORKER-BUSY (marker field rebuild_busy, written AFTER the refusal; a cut or any other error leaves it unset,
# so as before nothing repeats) is tried again every BOOT_REBUILD_EVERY s, at most BOOT_REBUILD_TRIES tries in this boot, and only
# while boot_rebuild_due still holds (a wholly unrouted kernel, the vendor lock free: nothing to overwrite). Each try is recorded
# BEFORE the write (rebuilt = its uptime, rebuild_tries). Lua: pair.BOOT_REBUILD_TRIES / pair.boot_rebuild_open.
BOOT_REBUILD_TRIES=3
BOOT_REBUILD_EVERY=10
# a12-22 review D1: the busy retry window closes when no new try came within BOOT_REBUILD_EVERY + BOOT_REBUILD_GRACE s of the last
# one (GL's own reload routed the kernel again, so boot_rebuild_due no longer fires). Lua: pair.BOOT_REBUILD_GRACE
BOOT_REBUILD_GRACE=10
# a12-19: the own carry now stays through the whole boot handover (refusals, the rebuild, the check) and goes by own_step's session
# rule (SESSION-GL: GL routes the LAN for OWN_READY_HOLD s) after it. No deadlock (a12-13): the handover check accepts exactly our
# carry rule (rollback_carry_table, the session mark of fast_carry_release); should a KERNEL refusal still last OWN_HANDOVER_BOUND s
# from the carry start, the carry is released (HANDOVER) so the next pass attests without it - a12-20: only once GL's path is proven
# for the LAN (pair_own.own_release_to_gl). Lua: pair.OWN_HANDOVER_BOUND
OWN_HANDOVER_BOUND=120


def _rebuild_tries(marker):
    """a12-22 review D3: the recorded tries of this boot, read leniently as a number (bool excluded); 1 when unreadable. Lua: rebuild_tries."""
    tries=marker.get('rebuild_tries')
    return tries if type(tries) in (int,float) and math.isfinite(tries) else 1


def boot_rebuild_open(marker,now):
    """a12-19: the boot rebuild may be tried now (read-only): never tried in this boot, or the last try was refused
    VENDOR-WORKER-BUSY, fewer than BOOT_REBUILD_TRIES tries and at least BOOT_REBUILD_EVERY s since it. a12-22 post-fix review: and
    less than BOOT_REBUILD_EVERY + BOOT_REBUILD_GRACE s since it - the same bound that closes the holds (boot_rebuild_left), so a
    pass stalled past it never fires a try after the carry was released ('closed' => no try). Lua: pair.boot_rebuild_open."""
    if not isinstance(marker,dict):return False
    last=marker.get(BOOT_REBUILD_FIELD)
    if last is None:return True
    tries=_rebuild_tries(marker)
    return (marker.get('rebuild_busy') is True and tries<BOOT_REBUILD_TRIES and type(last) in (int,float)
            and type(now) in (int,float) and BOOT_REBUILD_EVERY<=now-last<BOOT_REBUILD_EVERY+BOOT_REBUILD_GRACE)


def _own_handover_bound(backend,reason):
    """a12-19: the bounded fallback of an own carry kept through a refused handover (see OWN_HANDOVER_BOUND). Never raises.
    Lua: pair.own_handover_bound."""
    try:
        if not str(reason).startswith('KERNEL'):return False
        marker=carry_marker()
        if not (isinstance(marker,dict) and marker.get('own') is True):return False
        own_at=marker.get('own_at');up=float(_uptime())
        age=up-own_at if type(own_at) in (int,float) else None
        if age is not None and 0<=age<OWN_HANDOVER_BOUND:return False
        from pair_own import own_release_to_gl
        # a12-19 review: from the bound on, release as soon as GL's graph really routes the LAN (no gap). a12-20 (owner 12.11.2026:
        # no interruption once the client is online): ONLY onto GL's path proven for the LAN (pair_own._gl_first: an up tunnel, GL's
        # mark routed out of it, the LAN resolver answers); a release onto GL's other tunnel resets the carrier's flows. The a12-19
        # hard bound (a release when GL's stock graph merely exists) is gone: it released onto a path not proven to carry the LAN. No
        # endless hold: boot_handover's fast_carry_release marked the session, so own_step's OWN_SESSION_CEILING bounds the carry.
        return own_release_to_gl(backend,marker,'HANDOVER',True) is True
    except Exception:return False  # noqa: BLE001


def boot_rebuild_due(backend,state,journal,context):
    """True when the boot handover may rebuild the missing stock route-policy graph of this held reserve (read-only)."""
    from pair_policy import current_role,state_order_matches
    import native_switch as n
    try:
        if context is None or journal.get('phase') not in ('COMMITTED','HELD-ON-RESERVE'):return False
        if current_role(journal)!='target' or context['session_order']!=state['order']:return False
        if not state_order_matches(state,journal,backend.order()):return False
        unrouted=getattr(backend,'boot_kernel_unrouted',None)  # MT3000, unrouted kernel, vendor lock free (native_switch.Linux)
        return unrouted is not None and unrouted() is True
    except (n.Refused,OSError,ValueError,KeyError,TypeError,AttributeError,subprocess.SubprocessError):return False


# a12-22 NO CARRY RELEASE WHILE THE BOOT REBUILD IS PENDING (plug alpha12-21 P3 10:55, a 12 s client gap): the own carry followed GL
# onto the reserve at 100 s, SESSION-GL released it at 108.5 s, then GL's graph went (its own reload) and our boot_rebuild was refused
# VENDOR-WORKER-BUSY at 115.5 s: the LAN had no route ~115-127 s. Now no SESSION-GL release (and no follow, own_step) while this boot's
# rebuild may still come: the boot handover of the journal held on the reserve is still open and the rebuild was never tried or its
# last try was refused VENDOR-WORKER-BUSY with tries left (the retry window). Only after the rebuild finished or was given up, GL's
# path is proven again for OWN_READY_HOLD s (session_ready_since restarts after the last try); the handover's HANDOVER bound is held in
# the retry window too. Safety exits stay: Stop / mode / journal gates, a dead carrier's move or PROBE release, OWN_SESSION_CEILING.
# Lua: pair.boot_rebuild_left / pair.boot_rebuild_pending.
def boot_rebuild_left(marker,now=None):
    """a12-22: this boot's rebuild may still come (read-only): never tried, or the last try was refused VENDOR-WORKER-BUSY with fewer
    than BOOT_REBUILD_TRIES tries (the retry window, its spacing aside). Review D1: with the uptime now, the window closes once no
    new try came within BOOT_REBUILD_EVERY + BOOT_REBUILD_GRACE s of the last one. Lua: pair.boot_rebuild_left."""
    if not isinstance(marker,dict):return False
    last=marker.get(BOOT_REBUILD_FIELD)
    if last is None:return True
    if (type(now) in (int,float) and type(last) in (int,float) and math.isfinite(last)
            and now-last>=BOOT_REBUILD_EVERY+BOOT_REBUILD_GRACE):return False
    return marker.get('rebuild_busy') is True and _rebuild_tries(marker)<BOOT_REBUILD_TRIES


def boot_rebuild_pending(now=None):
    """a12-22: -> (pending, rebuilt) at the uptime now (review D1: the busy retry window is bounded by it). pending: the journal is held on the reserve (COMMITTED / HELD-ON-RESERVE, role target), its
    boot handover is still open (not handed, handover_pending) and boot_rebuild_left. rebuilt: the uptime of this boot's last
    rebuild try or None. Read-only, never raises; any doubt (False, None): today's path. Lua: pair.boot_rebuild_pending."""
    try:
        import native_switch as n
        from agent import RUNTIME,read_json
        from forward_resume import marked
        from pair_policy import current_role
        journal=n.journal_read()
        if not isinstance(journal,dict) or journal.get('phase') not in ('COMMITTED','HELD-ON-RESERVE'):return False,None
        if current_role(journal)!='target':return False,None
        marker=read_json(RUNTIME/HANDOVER_FILE,{})
        if not isinstance(marker,dict):marker={}
        forward=marked(journal.get('tx'))
        if forward and marker.get('tx')!=journal.get('tx'):marker={}
        rebuilt=marker.get(BOOT_REBUILD_FIELD)
        rebuilt=float(rebuilt) if type(rebuilt) in (int,float) and math.isfinite(rebuilt) else None
        if marker.get('state')=='handed' or not handover_pending(journal.get('tx') if forward else None)[0]:return False,rebuilt
        return boot_rebuild_left(marker,now),rebuilt
    except Exception:return False,None  # noqa: BLE001


def boot_handover(backend,state,journal,context,stop_revision=None):
    from agent import RUNTIME,atomic_json,read_json
    import native_switch as n
    if stop_revision is not None or context is None or journal.get('phase') not in ('COMMITTED','HELD-ON-RESERVE'):return False
    path=RUNTIME/HANDOVER_FILE
    try:marker=read_json(path,{})
    except (OSError,ValueError):marker={}
    if not isinstance(marker,dict):marker={}
    # one handover per boot; a switch this supervisor finished after a restart (forward_resume) gets its own one
    from forward_resume import marked
    forward=marked(journal.get('tx'))
    if forward and marker.get('tx')!=journal.get('tx'):marker={}
    if marker.get('state')=='handed':return False
    pending,now,why=handover_pending(journal.get('tx') if forward else None)
    if not pending:return _handover_refused(why)
    # a12-11: a carry kept on the working primary (stay) is never moved back by the handover. a12-19 (plug 12.11.2026 alpha12-18 P3):
    # this refusal now comes before any change (after the own release it left the LAN without the carry and without a handover)
    try:carried=carry_marker()
    except Exception:carried=None  # noqa: BLE001
    if isinstance(carried,dict) and carried.get('stay') is True and carried.get('swapped') is True:return _handover_refused('BOOT-CARRY-ON-PRIMARY')
    own=isinstance(carried,dict) and carried.get('own') is True
    if own:
        # a12-13: wait at most OWN_HANDOVER_WAIT s from the carry start for the own carry's hand-off to GL. a12-19 (plug 12.11.2026
        # alpha12-18 P3: the carry was released here, then the rebuild failed VENDOR-WORKER-BUSY and the LAN had no route for 41.5 s
        # until a later handover): the own carry is NOT released by the handover any more; it stays through the refusals, the
        # rebuild and the check and goes by own_step's session rule once GL routes the LAN (OWN_READY_HOLD), with the bounded
        # fallback _own_handover_bound. The VPN-only guard always stays.
        own_at=carried.get('own_at')
        try:up=float(_uptime())
        except Exception:up=None  # noqa: BLE001
        if type(own_at) in (int,float) and up is not None and 0<=up-own_at<OWN_HANDOVER_WAIT:return _handover_refused('BOOT-CARRY-OWN-WAIT')
    # a12-10: the early carry's volatile swap is undone FIRST (as begin's fast_carry_release), so the attestation sees the committed
    # order; its session mark makes the kernel proof accept exactly the own carry's rule (rollback_carry_table)
    if fast_carry_release(backend) is not True:return _handover_refused('BOOT-CARRY-UNDO-RETRY')
    tx=journal.get('tx') if forward else None
    first=marker.get('first')
    if type(first) not in (int,float) or first>now:
        first=now;marker=_carry(marker,state='waiting',first=float(now),tx=tx);atomic_json(path,marker)
    # a12-22: the own carry rides the saved primary - no reserve-first rebuild and no handover while its proof may still come
    # (boot_primary_wait); the cleanup's finish_committed returns to it. The session mark above keeps the carry through that restore.
    if own and boot_primary_wait(backend,state,journal,context):return _handover_refused(BOOT_PRIMARY_WAIT)
    up=float(_uptime())
    if boot_rebuild_open(marker,up) and boot_rebuild_due(backend,state,journal,context):
        # recorded before the write (a cut or an error never repeats it in this boot); a12-19: only a VENDOR-WORKER-BUSY refusal is
        # tried again (boot_rebuild_open), its mark written after the refusal
        tries=marker.get('rebuild_tries') if type(marker.get('rebuild_tries')) is int else (0 if marker.get(BOOT_REBUILD_FIELD) is None else 1)
        tries+=1
        marker=dict(marker,state='waiting',first=float(first),tx=tx,rebuild_tries=tries,**{BOOT_REBUILD_FIELD:up})
        marker.pop('rebuild_busy',None)
        atomic_json(path,marker)
        try:
            backend.boot_rebuild()  # recovery_prefix + apply (rtp2.sh), the committed order unchanged
            boot_step('pair cleanup rebuilt the missing kernel route policy on the reserve')
        except (n.Refused,OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError) as error:
            code=error.args[0] if error.args else type(error).__name__
            if code=='VENDOR-WORKER-BUSY':
                marker=dict(marker,rebuild_busy=True);atomic_json(path,marker)
                boot_step('pair cleanup kernel rebuild failed %s (try %d of %d)'%(code,tries,BOOT_REBUILD_TRIES))
            else:boot_step('pair cleanup kernel rebuild failed %s'%code)
    try:reason,_=handover_check(backend,state,journal,context)
    except (n.Refused,OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError) as error:reason='ERROR %s'%(error.args[0] if error.args else type(error).__name__)
    if reason is not None:
        # a12-22: no HANDOVER release while a busy rebuild may still be tried (the a12-13 no-deadlock exit otherwise as before)
        retry=marker.get(BOOT_REBUILD_FIELD) is not None and boot_rebuild_left(marker,up)
        if own and not retry and _own_handover_bound(backend,reason):
            # the carry is gone: the next pass may rebuild the now wholly unrouted kernel once more (boot_rebuild_due decides)
            marker=dict(marker)
            for key in (BOOT_REBUILD_FIELD,'rebuild_tries','rebuild_busy'):marker.pop(key,None)
            atomic_json(path,marker)
        return _handover_refused(reason)
    backend.guard(backend.devices())  # VPN-only on the running tunnels, as the held journal had
    atomic_json(path,_carry(marker,state='handed',first=float(first),tx=journal['tx'],time=time.time()))
    state['handover']={'tx':journal['tx'],'order':list(state['order']),'policy_hash':state['policy_hash'],'at':float(_uptime())}
    if state.get('owned'):
        state.update(kept=list(state['owned']),kept_flags={x:state['before_flags'][x] for x in state['owned']},kept_at=state['handover']['at'])
    state['phase']='STOPPED';save(state)
    boot_step('pair cleanup handover on the reserve '+journal['tx'])
    return True


def _handover_open(journal):
    """boot_handover may still act on this journal (a read of its first gates)."""
    from agent import RUNTIME,read_json
    from forward_resume import marked
    try:marker=read_json(RUNTIME/HANDOVER_FILE,{})
    except (OSError,ValueError):marker={}
    if not isinstance(marker,dict):marker={}
    forward=marked(journal.get('tx'))
    if forward and marker.get('tx')!=journal.get('tx'):marker={}
    if marker.get('state')=='handed':return False
    return handover_pending(journal.get('tx') if forward else None)[0]


def _rebuild_open():
    """The boot rebuild of boot_handover may be tried now (never tried in this boot, or a busy try due again)."""
    from agent import RUNTIME,read_json
    try:marker=read_json(RUNTIME/HANDOVER_FILE,{})
    except (OSError,ValueError):return False
    try:now=float(_uptime())
    except Exception:return False  # noqa: BLE001
    return boot_rebuild_open(marker,now)  # a12-19: also a busy try that is due again


def reserve_waits(backend,state,journal,context,stop_revision=None):
    """T4 (trace conformance 04.11.2026, as finding 3 for the outside-change hold): a session HELD on a HELD-ON-RESERVE journal
    that waits for its primary (a Stop on a dead primary, K8; also with an edit in the GL panel visible) wrote STOPPING, the
    journal and HELD on every pass, about every 2 s for as long as the primary was down. Read-only: True when this pass would
    change nothing (the cleanup then writes no file). Any doubt: False, the full cleanup. Lua: pair.reserve_waits."""
    import native_switch as n
    if (stop_revision is not None or context is None or state.get('phase')!='HELD' or 'server_change' in state
            or journal.get('phase')!='HELD-ON-RESERVE'):return False
    try:
        if not backend.devices():return False
        if _handover_open(journal):
            # a12-22: boot_handover marked the session and waits for the primary proof: quiet until the hold changes (the return)
            if carry_session_live() and boot_primary_wait(backend,state,journal,context):_handover_refused(BOOT_PRIMARY_WAIT)
            else:
                # a12-6: a held reserve whose stock graph is missing takes the full cleanup (boot_handover rebuilds it once per boot)
                if _rebuild_open() and boot_rebuild_due(backend,state,journal,context):return False
                # HOR-1a: the handover is retried for the whole resume window; a pass whose check refuses it (logged once per
                # reason) and would write the same hold again stays quiet, a pass that can hand over takes the full cleanup
                reason,_=handover_check(backend,state,journal,context)
                if reason is None:return False
                _handover_refused(reason)
        # a12-50: a pass where the bound would close the journal is a full pass (the quiet branch never calls finish_committed)
        if cleanup_bound_due(backend,state,journal,context,stop_revision,stop_quick(state,stop_revision)) is not None:return False
        if recovery_fallback_due(journal):return False  # a12-70 (A70-HANG B): the bounded fallback takes a full pass
        return n.hold_unchanged(backend,journal,cleanup_reason(backend,state,journal,stop_revision),state['order'],
                                cleanup_hold(backend,state,journal,stop_revision),
                                owner_stop(state,stop_revision) or cleanup_keeps_primary(backend,state,journal,stop_revision),
                                stop_quick(state,stop_revision))
    except (n.Refused,OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError):return False


# MT3000 plug test P3 with 2.1.0-alpha12-3 (10.11.2026): Auto ran on the reserve (journal COMMITTED, target openvpn:40354_2034
# on ovpnclient1), the power was cut, and after the boot GL had renumbered that OpenVPN profile (40354_2029: the same interface,
# protocol, vendor tunnel and route_policy rule). The journal still named the vanished id: health(journal.target) was never
# True, the boot handover was refused on every pass and the resume Start got TRANSACTION-IN-PROGRESS for ~13 min until the
# primary was proven. The cleanup of a COMMITTED/HELD-ON-RESERVE journal now rebinds the journal's reserve id first, by the
# identity rules of reserve_rebound and the RN re-adoption: the live selection's reserve has the same protocol, interface and
# vendor tunnel id as the journal's recorded reserve, the same route_policy rule and the same primary; only the profile id
# changed. Under the control lock, the journal's open transaction unchanged: target, pair_transition.target_id and
# vendor_profiles.target take the live identity; the held session's policy_roles.target_id follows. One log line. Any doubt:
# nothing changes (the old path). Lua: pair.reserve_renumbered.
def reserve_renumbered(backend,state,journal):
    """-> True when the journal's reserve id was rebound to the renumbered live profile."""
    import native_switch as n
    from auto_control import control_lock
    from failure_diagnosis import profile_identity
    from pair_policy import metadata
    ctx=metadata(journal)
    proofs=journal.get('vendor_profiles')
    old=proofs.get('target') if isinstance(proofs,dict) else None
    if ctx is None or not isinstance(old,dict) or old.get('id')!=journal.get('target') or ctx.get('target_id')!=journal.get('target'):return False
    _,selection=idle_diagnostic(backend)
    if not isinstance(selection,dict) or not isinstance(selection.get('target'),dict) or not isinstance(selection.get('source'),dict):return False
    live=profile_identity(selection['target'])
    if live is None or live.get('id')==journal['target'] or not isinstance(live.get('id'),str):return False
    if any(live.get(key)!=old.get(key) or not live.get(key) for key in ('protocol','interface','vendor_tunnel_id')):return False
    if selection.get('target_rule')!=ctx.get('target_rule') or selection['source'].get('id')!=journal.get('source'):return False
    with control_lock():
        current=n.journal_read()
        if current.get('tx')!=journal.get('tx') or current.get('phase')!=journal.get('phase') or current.get('target')!=journal.get('target'):return False
        n.journal_write(dict(current,target=live['id'],pair_transition=dict(current['pair_transition'],target_id=live['id']),
                             vendor_profiles=dict(current['vendor_profiles'],target=live)))
        roles=state.get('policy_roles')
        if isinstance(roles,dict) and roles.get('target_id')==journal['target']:
            state['policy_roles']=dict(roles,target_id=live['id']);save(state)
    _log('BOOT-RECOVERY-STEP: pair reserve renumbered, journal reserve %s -> %s (same interface, protocol, tunnel and rule)'%(journal['target'],live['id']))
    return True


def _running_rebind(backend,state,journal):
    """reserve_renumbered for a running session; any doubt or error: False (the caller raises the outside change)."""
    # any error (as the Lua twin's pcall, review a12-5): the caller raises the outside change, as without the rebind
    try:return reserve_renumbered(backend,state,journal) is True
    except Exception:return False  # noqa: BLE001


def release_handover(state,retry=False):
    """Back to today's path: the old session is HELD again and the next cleanup waits for the primary proof.
    retry (HOR-1a, 10.11.2026): adoptable found the reserve route changed between the handover and the Start's begin (a
    transient: the same checks passed a moment before): the RAM marker goes back to 'waiting', so a later cleanup pass may hand
    over once more while the owner's resume still presses Start (paced by its backoff). An expired, stopped or otherwise refused
    handover is not retried."""
    readopt=isinstance(state.get('handover'),dict) and state['handover'].get('readopt') is True
    for key in ('handover','kept','kept_flags','kept_at','kept_tx'):state.pop(key,None)
    state['phase']='HELD';save(state)
    if retry and not readopt:  # a re-adoption's record never re-arms the boot handover marker (review a12-3 v032)
        from agent import RUNTIME,atomic_json,read_json
        try:marker=read_json(RUNTIME/HANDOVER_FILE,{})
        except (OSError,ValueError):marker={}
        if isinstance(marker,dict) and marker.get('state')=='handed':
            first=marker.get('first')
            atomic_json(RUNTIME/HANDOVER_FILE,_carry(marker,state='waiting',first=float(first) if type(first) in (int,float) else float(_uptime()),
                                                    tx=marker.get('tx')))
    boot_step('pair handover released')


def _route_on_reserve(backend,selection=None):
    """The kernel proof that the live route is the reserve's (verified, role target), or None. No health probe."""
    kernel=backend.attest_policy(selection)
    return kernel if isinstance(kernel,dict) and kernel.get('verified') is True and kernel.get('role')=='target' else None


def adoptable(backend,selection,journal,prior,why=None):
    """begin(): the fresh checks of the adoption; the kernel proof or None. why (a list) gets the class of a refusal: 'IDENTITY'
    (policy hash, profile ids, session order, roles: final), 'ORDER' (the live order or role) or 'PROOF' (kernel proof, reserve
    health) - the last two are what handover_check sees too (review a12-3 v055). Lua: pair.adoptable."""
    from pair_policy import metadata,proof,current_order,current_role
    why=why if why is not None else []
    def no(reason):why.append(reason)
    ctx=metadata(journal)
    if ctx is None or selection['hash']!=journal['hash'] or selection['hash']!=prior['handover']['policy_hash']:return no('IDENTITY')
    if selection['source'].get('id')!=journal['source'] or selection['target'].get('id')!=journal['target']:return no('IDENTITY')
    if ctx['session_order']!=prior['handover']['order'] or sorted(selection['order'])!=sorted(prior['handover']['order']):return no('IDENTITY')
    if any(ctx.get(key)!=item for key,item in proof(selection).items()):return no('IDENTITY')
    if backend.order()!=(current_order(journal),journal['hash']) or current_role(journal)!='target':return no('ORDER')
    # a re-adoption (RN) needs the reserve route only, a boot handover the reserve's health too.
    # a12-7 (MT3000 plug P3 on alpha12-6, read-only probe 11.11.2026 00:53): the Start's selection is preflight()'s - choose()
    # without the live kernel bindings - so attest_policy(selection) always failed static-source-binding:None, while the
    # handover_check of the same pass (attest_policy() of the backend's live selection) verified role target: handed over,
    # BOOT-RESERVE-UNVERIFIED, released, handed over again, for the whole resume window. The proof is now the backend's own live
    # attestation, as handover_check makes it, tied to this selection (policy hash, reserve profile). Lua: pair.adoptable.
    kernel=_route_on_reserve(backend) if prior['handover'].get('readopt') is True else _reserve_proven(backend,journal)
    if kernel is not None and (kernel.get('policy_hash',selection['hash'])!=selection['hash']
                               or kernel.get('profile_id',journal['target'])!=journal['target']):kernel=None
    if kernel is None:no('PROOF')
    return kernel


def readopt_failed(prior):
    """RN (review a12-3 v032): the reserve route of a re-adoption could not be adopted now (the reserve probe flapped, the vendor still
    rebuilding). As before the re-adoption, the old session is HELD with its readopt code and stays the session of the Auto
    request: the intent row goes back to the old id under the control lock (Auto stays on, no fail_request, no boot code, the
    boot handover marker untouched). The next pass meets the outside change again and the re-adoption is tried again within the
    readopt budget (3 per 900 s, tick: retry_readopt); after that the owner's Start or Stop as before. -> the readopt code.
    Lua: pair.readopt_failed."""
    from auto_control import control_lock
    from agent import atomic_json
    resolution=prior.get('operator_resolution') if isinstance(prior.get('operator_resolution'),dict) else {}
    code=resolution.get('trigger') if resolution.get('trigger') in READOPT_CODES else 'PAIR-EXTERNAL-NETWORK-CHANGE'
    with control_lock():
        current=intent()
        if current.get('mode')=='on' and current.get('id')!=prior['id']:
            atomic_json(paths()[0],{'mode':'on','revision':current['revision'],'time':time.time(),'id':prior['id'],
                                    'request_source':current.get('request_source','unknown')})
        for key in ('handover','kept','kept_flags','kept_at','kept_tx'):prior.pop(key,None)
        prior.update(phase='HELD',recovery_error=code);save(prior)
    boot_step('pair re-adoption on the reserve not adoptable now: HELD '+code)
    return code


def retry_readopt(pending):
    """RN (review a12-3 v032): a session readopt_failed put back (HELD with its readopt code after an automatic re-adoption, the
    journal still on the reserve) is re-adopted again on the next outside-change pass; any other HELD record is not."""
    import native_switch as n
    resolution=pending.get('operator_resolution') if isinstance(pending.get('operator_resolution'),dict) else {}
    return (pending.get('phase')=='HELD' and pending.get('ran') is True and pending.get('recovery_error') in READOPT_CODES
            and resolution.get('reason')=='AUTOMATIC-EXTERNAL-CHANGE-READOPT' and resolution.get('adopted_by')=='automatic'
            and n.journal_read().get('phase') in ('COMMITTED','HELD-ON-RESERVE'))


def adopt_journal(state,journal,kernel,revision):
    """The new session's journal says where it started: on the reserve, adopted at this boot."""
    import native_switch as n
    now=time.time()
    journal['boot_adopted']={'session':state['id'],'time':now,'from_phase':journal['phase'],'from_reason':journal.get('reason')}
    journal.update(phase='COMMITTED',reason='BOOT-RESERVE-ADOPTED',confirmed=now,control_revision=revision)
    journal.pop('manual_request_id',None)
    n.journal_write(journal)
    try:remember_selected(state,kernel)
    except (OSError,ValueError,KeyError,TypeError):pass
    n.publish({'state':'COMMITTED','reason':'BOOT-RESERVE-ADOPTED','source':journal['source'],'target':journal['target'],'mode':'continuous-pair',
               'proof_scope':MODE,'readiness_verified':True,'kernel_policy_verified':True,'kernel_proof':kernel,'original_restored':False,'blockers':[]})
    boot_step('pair session adopted the reserve '+journal['tx'])


# RN (PC power-cut matrix 10.11.2026, 8 timelines): Auto runs on the reserve (a COMMITTED switch) and the GL firmware renumbers
# the WireGuard peer (a new network identity, PAIR-EXTERNAL-NETWORK-CHANGE). On the primary the same change is re-adopted within
# one pass (readopt_running: readopt_class ADOPT, release_session, a new request id, begin()); on the reserve release_session
# refused any journal but none/ROLLED-BACK, so the session stayed HELD for good: no return to a healthy primary, and a LAN
# without internet once the reserve died. Now the same adoption hands the reserve route over to the new request, by the
# identity rules of the boot handover: the journal is this session's own (its session order and policy hash), the current
# role is the reserve and the live order is the journal's, the kernel proof says role target and a fresh probe says the
# reserve is healthy. The record ends STOPPED with handover={tx,order,policy_hash,at,readopt:true}; begin() checks everything
# again (adoptable: the pair's ids, policy hash and roles, the live order, the kernel proof, the reserve health; the profiles
# and their protocols) and keeps the VPN-only guard while the clients start. The journal is not rewritten: the switch, its
# confirmation and min_dwell stay as they were, the normal return policy goes on. Any failed check: the old HELD path (the
# owner's Start or Stop). Lua: pair.reserve_readopt.
def reserve_readopt(backend, state):
    """-> the handover record for the re-adopted successor, or None (the ordinary readopt rules apply)."""
    import native_switch as n
    from pair_policy import metadata, current_order, current_role
    journal = n.journal_read()
    context = metadata(journal)
    if context is None or journal.get('phase') not in ('COMMITTED', 'HELD-ON-RESERVE'):return None
    if context['session_order'] != state.get('order') or journal.get('hash') != state.get('policy_hash'):return None
    if current_role(journal) != 'target' or backend.order() != (current_order(journal), journal['hash']):return None
    # final matrix 10.11.2026 (dsx-100-1, dsx-135-3): the renumbering may meet a reserve that is down; the re-adoption needs only
    # the kernel proof of the reserve route (the running session then rescues a failed reserve to a healthy primary, F-80);
    # requiring its health left the session HELD for good with a dead reserve and a healthy primary
    if _route_on_reserve(backend) is None:return None
    return {'tx': journal['tx'], 'order': list(state['order']), 'policy_hash': state['policy_hash'], 'at': float(_uptime()), 'readopt': True}


def owner_stopped(state=None):
    """A Stop (or a give-up) is newer than the last Start of this session: the stop latch native-stop.json against the
    later of the owner's resume marker auto-resume.json (boot_resume.wanted's decision) and the session's own start
    (state['started']: a programmatic Start leaves no marker, an older latch is not its Stop). A damaged latch is not a
    Stop (the guard of the outside-change hold is never dropped on a damaged file). Lua: pair.owner_stopped."""
    import boot_resume
    from agent import PERSIST,read_json
    try:latch=read_json(PERSIST/'native-stop.json',None)
    except (OSError,ValueError):return False
    stopped=latch.get('requested') if isinstance(latch,dict) else None
    if type(stopped) not in (int,float) or not math.isfinite(stopped):return False
    try:marker=read_json(PERSIST/boot_resume.MARKER,None)
    except (OSError,ValueError):marker=None
    at=marker.get('time') if isinstance(marker,dict) and marker.get('enabled') is True else None
    if type(at) not in (int,float) or not math.isfinite(at):at=None
    started=state.get('started') if isinstance(state,dict) else None
    own=type(started) in (int,float) and math.isfinite(started) and (at is None or started>at)
    if own:at=started
    if at is None or stopped<at:return at is None
    # F-155-5 (fault matrix 09.11.2026): no RTC. A latch ahead of a stepped-back wall clock against the session's own start
    # (a programmatic Start writes no marker; the owner's marker is stamped after such a latch, boot_resume.start_time)
    # does not tell which came first. Every Stop and give-up rotates the control revision: the session's own revision
    # still current means no Stop since its Start. A latch whose rotation failed, or no readable revision, stays a Stop.
    if own and stopped>time.time() and latch.get('control_revision_failed') is not True:
        from agent import RUNTIME
        try:current=read_json(RUNTIME/'auto-control-revision.json',None)
        except (OSError,ValueError):current=None
        revision=current.get('revision') if isinstance(current,dict) and set(current)=={'revision'} else None
        if isinstance(revision,str) and re.fullmatch(r'[a-f0-9]{32}',revision) and revision==state.get('revision'):return False
    return True


def owner_stop(state,stop_revision=None):
    """Fix 09.11.2026 (MT3000 alpha11): the cleanup ends a session the owner stopped - the Stop request itself (stop_revision)
    or a Stop latch newer than the last Start (owner_stopped: the tick's cleanup after the Stop, a restart, a power cut).
    finish_committed then returns from the reserve under hold_reserve as under healthy_primary. Lua: pair.owner_stop."""
    if stop_revision is not None:return True
    try:return owner_stopped(state) is True
    except (OSError,ValueError,TypeError,KeyError,AttributeError):return False


def stop_quick(state,stop_revision=None):
    """a12-47 (owner decision 17.11.2026 «откат как Стоп + журнал», plug -45 P8 83610: a power cut 0.5 s after the owner's Stop on a
    held reserve; after the boot our guard kept the LAN 117 s (69.5-186.7 s uptime): 84 s the reserve waited for primary_stable 120 s,
    then the full LAN block of the restore for 33 s; GL's autostart came back only after it, at 189 s). True: the owner stopped this
    session (owner_stop) and Auto is off (intent not 'on'; an unreadable intent is not off). Then the cleanup (a) returns from the
    reserve at once with the short check of the rescue (native_switch.finish_committed quick), (b) gives GL its autostart back first
    (prep_before_rollback), (d) the restore keeps no full LAN block (native_switch.rollback_guard). Lua: pair.stop_quick."""
    if not owner_stop(state,stop_revision):return False
    if _lab('stop_quick',True) is not True:  # a12-48 H9 (lab.stop_quick 0): the -46 cleanup of the owner's Stop (no quick return)
        _lab_action('stop_quick','the owner Stop cleanup as -46 (no quick return, no prep before the rollback, the full restore block)',60)
        return False
    try:row=intent()
    except (OSError,ValueError,TypeError,KeyError,AttributeError):return False
    return isinstance(row,dict) and row.get('mode')!='on'


def prep_before_rollback():
    """a12-47 (b): the after-Stop restore of the preparation BEFORE the return (preparation_control.autostart_before_rollback: no work
    unless a preparation record is left and a deciding file changed; every condition re-checked under the control lock). Never
    raises. Lua: pair.prep_before_rollback."""
    try:
        from preparation_control import autostart_before_rollback
        return autostart_before_rollback()
    except Exception:return None  # noqa: BLE001


# a12-47 (c): why a cleanup pass did not finish - PAIR-CLEANUP-WAIT <reason> on every change of the reason and at most every
# CLEANUP_WAIT_EVERY s while it stays (the waiting passes run every tick). Lua: pair.cleanup_wait
CLEANUP_WAIT_EVERY=30
_cleanup_wait_last={}


def cleanup_wait(reason,journal,quick):
    try:
        text='%s (journal %s, owner Stop %s)'%(reason or 'UNKNOWN',(journal or {}).get('phase') or 'none','yes' if quick else 'no')
        now=time.monotonic()
        if _cleanup_wait_last.get('text')==text and now-_cleanup_wait_last.get('at',-1e9)<CLEANUP_WAIT_EVERY:return False
        _cleanup_wait_last.clear();_cleanup_wait_last.update(text=text,at=now)
        _log('PAIR-CLEANUP-WAIT: '+text)
        return True
    except Exception:return False  # noqa: BLE001


# a12-50 (plug -48 P1.1/P10.1, private/A1250-DESIGN-20261117.ru.md problem 1): the boot cleanup of a HELD-ON-RESERVE journal whose
# session order is the reserve's waited PAIR-CLEANUP-WAIT RESERVE-NOT-CONNECTED ~250 s while our own carry kept the LAN on the
# healthy primary (Auto RESUMED ~380-430 s, LAN back at ~90 s). After CLEANUP_RESERVE_BOUND s of that carry (the RAM carry marker's
# own_at: this boot only), with the primary proven now and the reserve still not ready, the cleanup closes the journal
# (native_switch.release_unready_reserve: ROLLED-BACK PAIR-CLEANUP-BOUND) and goes on to its usual tail; the next session checks the
# reserve. Never after an owner Stop (quick / owner_stop / stop_revision), never for another hold reason. A failed try waits
# CLEANUP_BOUND_EVERY s. Lua: pair.cleanup_bound_due
CLEANUP_RESERVE_BOUND=90
CLEANUP_BOUND_EVERY=60
_cleanup_bound_last={}
# a12-51 (-50 stand 18.11 02:18-02:23, private/BOUND-NOFIRE-A1250-20261118.ru.md): the bound never fired and nothing said why. One line
# PAIR-CLEANUP-BOUND-WAIT: <tag> names the condition that holds it back, per change of the tag and at most every BOUND_WHY_EVERY s
# (an age under the bound stays silent: simply too early). Log only. Lua: pair.bound_no.
BOUND_WHY_EVERY=60
_bound_why={}


def _bound_no(tag,result=None):
    try:
        now=float(_uptime())
        if _bound_why.get('tag')==tag and type(_bound_why.get('at')) in (int,float) and 0<=now-_bound_why['at']<BOUND_WHY_EVERY:return result
        _bound_why.clear();_bound_why.update(tag=tag,at=now)
        _log('PAIR-CLEANUP-BOUND-WAIT: '+str(tag)[:160])
    except Exception:pass  # noqa: BLE001
    return result


# a12-52 (-51 stand 18.11 05:05-05:16, P1.1 filler nt10-plugp13805): the own carry ran on the session target (the OpenVPN reserve) and
# kept the LAN (internet ~89 s), but GL's vendor view never called that reserve connected: recovery_ready(target) stayed false and the
# bound, written for a carry on the primary, waited for ever (PAIR-CLEANUP-BOUND-WAIT: CARRY own=True carrier=<reserve> every ~62 s,
# Auto 400-820 s). With the own carry on the journal's target, the session order the cleanup restores routing to that target (role
# 'target'), CLEANUP_RESERVE_BOUND s of that carry and the target's live probe healthy now, the same bounded release closes the journal
# (CARRY-ON-TARGET). The normal close (rollback) is not taken: its proof of a target-role order (rollback settled + attest_policy, no
# tolerated blocker) needs exactly the vendor view that is missing (ROLLBACK-UNVERIFIED, counters, give-up). The release moves no traffic:
# the kernel order becomes the order that already routes to the carrier. Lua: pair.cleanup_bound_check
def cleanup_bound_check(state,journal,context,stop_revision=None,quick=False):
    """(age, carrier role) when every cheap condition of the bound holds (no probe), else (None, None). The carrier role is 'source'
    (a12-50/-51: the own carry on the primary) or 'target' (a12-52: on the session target the order restores to). Read-only, never
    raises. Lua: pair.cleanup_bound_check."""
    try:
        from pair_policy import current_role
        if stop_revision is not None or quick is True or context is None:return None,None
        if not isinstance(state,dict) or not isinstance(journal,dict) or 'server_change' in state:return None,None
        if owner_stop(state) is not False:return None,None
        if journal.get('phase')!='HELD-ON-RESERVE' or journal.get('reason')!='RESERVE-NOT-CONNECTED':return None,None
        # a12-51 (-50 stand 18.11, H2): no requirement on the session order's role any more. A session started on the primary keeps the
        # primary's order (pair_policy.role 'source'), so the -50 condition 'session order = the reserve's' shut the bound for the usual
        # case; release_unready_reserve itself accepts only the journal's session or primary order. The live order may be either
        # (coordinator 18.11 00:15, -49 fillers: a cut on the primary, 'handover refused ROLE source').
        current=current_role(journal)
        if current not in ('source','target'):return _bound_no('ROLE live=%s'%current,(None,None))
        source=journal.get('source');target=journal.get('target')
        marker=carry_marker()
        own=isinstance(marker,dict) and marker.get('own') is True
        carrier=marker.get('carrier') if isinstance(marker,dict) else None
        on=None
        if own and isinstance(source,str) and source and carrier==source:on='source'
        elif own and isinstance(target,str) and target and carrier==target:
            # a12-52: the order the release writes routes to the carrier. a12-53 (X1 review 1.1b): reason RESERVE-NOT-CONNECTED (required
            # above) is written by native_switch.pair_hold_reason only for a restore order (state['order']) of role target, so the role
            # check here was always true; it now lives in the writer (release_unready_reserve, carrier 'target') as its own precondition
            on='target'
        if on is None:
            return _bound_no('CARRY own=%s carrier=%s'%(marker.get('own') if isinstance(marker,dict) else None,carrier),(None,None))
        if carry_session_live() is not True:return _bound_no('NO-SESSION-MARK of this boot',(None,None))
        up=float(_uptime());own_at=marker.get('own_at')
        if not math.isfinite(up) or type(own_at) not in (int,float) or not math.isfinite(own_at) or own_at<0:return None,None
        age=up-own_at
        if age<CLEANUP_RESERVE_BOUND:return None,None
        last=_cleanup_bound_last.get('at')
        if type(last) in (int,float) and 0<=up-last<CLEANUP_BOUND_EVERY:return None,None
        return age,on
    except Exception:return None,None  # noqa: BLE001


def cleanup_bound_age(state,journal,context,stop_revision=None,quick=False):
    """The seconds of own carry (on the journal's source or, a12-52, on the session target) when every cheap condition of the bound
    holds (no probe), else None. Read-only, never raises. Lua: pair.cleanup_bound_age."""
    return cleanup_bound_check(state,journal,context,stop_revision,quick)[0]


_bound_on={}  # a12-52: the carrier role of the last due bound (cleanup_bound_release names it in its line)


def cleanup_bound_due(backend,state,journal,context,stop_revision=None,quick=False):
    """a12-50: the age (s) when the bound closes this held journal now, else None. The cheap conditions (cleanup_bound_check), no
    unresolved policy writer, the carrier proven now by its live probe (health: the primary a12-51, the session target a12-52) and
    the reserve not ready in GL's vendor view (ready = the usual return, nothing changes). Read-only, never raises.
    Lua: pair.cleanup_bound_due."""
    _bound_on.clear()  # a12-52: a role is only ever from the due answer right before the release
    # a12-65 B1 safety net: no own carry because no pair tunnel was started - start the down ones once per boot
    # a12-70 (A70-HANG B): also on the passes after the owner's Stop (quick) - its return needs the primary up
    if stop_revision is None:cleanup_tunnel_start(backend,state,journal)
    age,on=cleanup_bound_check(state,journal,context,stop_revision,quick)
    if age is None:return None
    try:
        writer=getattr(backend,'writer_unresolved',None)
        if callable(writer) and writer() is not False:return _bound_no('WRITER')
        settings=backend.policy().get('settings',{})
        # a12-51 (-50 stand 18.11, H1): recovery_ready needs BOTH vendor groups SETTLED (diagnosis resolve_pair) and fresh samples - false
        # exactly while the reserve is not connected, the case the bound exists for. The primary is proven by its live probe (DNS and
        # 2 of 3 HTTPS through the tunnel, negative cache), the evidence the own carry and boot_primary_wait already trust.
        # a12-52: a carry on the session target is proven the same way on the target: never a release onto an unhealthy target.
        if on=='target':
            if backend.health(journal['target']) is not True:return _bound_no('CARRY-ON-TARGET target not healthy')
        elif backend.health(journal['source']) is not True:return _bound_no('SOURCE-NOT-HEALTHY')
        if backend.recovery_ready(journal['target'],settings) is True:return _bound_no('RESERVE-READY (the usual return)')
        _bound_on['role']=on
        return age
    except Exception:return None  # noqa: BLE001


def cleanup_bound_release(backend,state,journal,age):
    """a12-50: one try of the bound (paced by CLEANUP_BOUND_EVERY from now). True when the journal was closed. Refused propagates
    (WRITER-UNRESOLVED, EXTERNAL-POLICY-CHANGE-RELEASED). a12-52: a carry on the session target is named in the line (CARRY-ON-TARGET).
    Lua: pair.cleanup_bound_release."""
    import native_switch as n
    try:_cleanup_bound_last['at']=float(_uptime())
    except Exception:_cleanup_bound_last['at']=None  # noqa: BLE001
    on=_bound_on.pop('role',None)
    if on=='target':return n.release_unready_reserve(backend,journal,state['order'],age,carrier='target') is True
    return n.release_unready_reserve(backend,journal,state['order'],age) is True


# a12-65 B1 safety net (B-DIAG B1b): the boot cleanup holds a journal on the reserve (HELD-ON-RESERVE RESERVE-NOT-CONNECTED) while no own
# carry exists and a pair tunnel is down: nobody else starts it, so the wait never ended. After CLEANUP_RESERVE_BOUND s of uptime the down
# pair tunnels are started ONCE per boot (backend.tunnel_start, no UCI; the VPN-only guard follows the tunnels on every pass). One line
# PAIR-CLEANUP-TUNNEL-START. a12-70: also for SOURCE-NOT-VERIFIED and after an owner Stop (A70-HANG B). Never raises. Lua: pair.cleanup_tunnel_start
CLEANUP_TUNNEL_CODE='PAIR-CLEANUP-TUNNEL-START'
_cleanup_tunnel={'done':False,'tries':0,'last':None}
# a12-66 (Nano -65 p5 X2): a start that raised (netifd failure / timeout) does not burn the once-per-boot safety net: up to
# CLEANUP_TUNNEL_TRIES tries, CLEANUP_TUNNEL_SPACING s apart; a clean try (started or refused) is final as before
CLEANUP_TUNNEL_TRIES=3
CLEANUP_TUNNEL_SPACING=30
CLEANUP_TUNNEL_REASONS=('RESERVE-NOT-CONNECTED','SOURCE-NOT-VERIFIED')  # a12-70 (A70-HANG B)


def cleanup_tunnel_start(backend,state,journal):
    try:
        if _cleanup_tunnel['done']:return 'DONE'
        for name in ('carry_pair','tunnel_start','tunnel_up'):
            if not callable(getattr(backend,name,None)):return 'NONE'
        # a12-70 (A70-HANG B): also the hold that waits for the primary (SOURCE-NOT-VERIFIED) and also after the owner's Stop - the Stop's
        # return needs its primary up, and nobody else starts a pair tunnel under a held journal (MT3000 22.11 11:06-11:34, 28+ min)
        if not isinstance(journal,dict) or journal.get('phase')!='HELD-ON-RESERVE' or journal.get('reason') not in CLEANUP_TUNNEL_REASONS:return 'JOURNAL'
        marker=carry_marker()
        if isinstance(marker,dict) and marker.get('own') is True:return 'CARRY'
        up=float(_uptime())
        if not math.isfinite(up) or up<CLEANUP_RESERVE_BOUND:return 'WAIT'
        members=backend.carry_pair()
        if not isinstance(members,list):return 'NONE'
        down=[m for m in members if backend.tunnel_up(m) is not True]
        if not down:return 'UP'
        if _cleanup_tunnel['last'] is not None and up-_cleanup_tunnel['last']<CLEANUP_TUNNEL_SPACING:return 'WAIT'
        _cleanup_tunnel['tries']+=1;_cleanup_tunnel['last']=up
        started=[];raised=0
        for m in down:
            try:
                if backend.tunnel_start(m) is True:started.append(str(m.get('id')))
            except Exception:raised+=1  # noqa: BLE001
        # once per boot (process memory: a restart without a boot may try once more); a raised start is tried again (bounded)
        if raised==0 or _cleanup_tunnel['tries']>=CLEANUP_TUNNEL_TRIES:_cleanup_tunnel['done']=True
        _log('%s: the boot cleanup waits (journal HELD-ON-RESERVE %s) without an own carry; down pair tunnels started at %d s: %s%s'
             %(CLEANUP_TUNNEL_CODE,journal.get('reason'),int(math.floor(up)),', '.join(started) if started else 'none (start refused)',
               ' (start error x%d, try %d of %d)'%(raised,_cleanup_tunnel['tries'],CLEANUP_TUNNEL_TRIES) if raised else ''))
        if started:return 'STARTED'
        return 'ERROR' if raised else 'START-REFUSED'
    except Exception:return 'ERROR'  # noqa: BLE001


# a12-70 (owner 22.11.2026 «зависания устранить в 70»; A70-HANG B): a cleanup hold on the reserve never lasts for ever. After
# HOLD_FALLBACK_BOUND s of one held journal (this process, monotonic; a restart counts again, still bounded) every HOLD_FALLBACK_EVERY s:
# the down pair tunnels get one more start (at most HOLD_FALLBACK_TUNNEL_TRIES per journal, no UCI), then native_switch.hold_fallback
# closes the journal on the first pair channel the kernel proves with a passing live probe (PAIR-RECOVERY-FALLBACK) and the session ends
# by the usual cleanup. Nothing proven: nothing is written, the VPN-only guard stays, one line PAIR-RECOVERY-FALLBACK-NO-ROUTE (at once,
# then every HOLD_FALLBACK_NO_ROUTE_EVERY s) and the try repeats. Never raises. Lua: pair.recovery_fallback_due / pair.recovery_fallback
HOLD_FALLBACK_BOUND=240
HOLD_FALLBACK_EVERY=60
HOLD_FALLBACK_TUNNEL_TRIES=5
HOLD_FALLBACK_NO_ROUTE_EVERY=600
HOLD_FALLBACK_NO_ROUTE_CODE='PAIR-RECOVERY-FALLBACK-NO-ROUTE'
_hold_fallback={'tx':None,'since':None,'last':None,'tries':0,'said':None}


def _hold_fallback_reset(tx=None,since=None):
    _hold_fallback.update(tx=tx,since=since,last=None,tries=0,said=None)


def recovery_fallback_due(journal):
    """True when the bounded fallback tries this held journal now (read-only apart from the tracker of the hold's start)."""
    try:
        if not isinstance(journal,dict) or journal.get('phase')!='HELD-ON-RESERVE':
            if _hold_fallback['tx'] is not None:_hold_fallback_reset()
            return False
        now=float(_uptime())
        if not math.isfinite(now):return False
        if _hold_fallback['tx']!=journal.get('tx') or _hold_fallback['since'] is None or _hold_fallback['since']>now:_hold_fallback_reset(journal.get('tx'),now)
        if now-_hold_fallback['since']<HOLD_FALLBACK_BOUND:return False
        last=_hold_fallback['last']
        return last is None or last>now or now-last>=HOLD_FALLBACK_EVERY
    except Exception:return False  # noqa: BLE001


def recovery_fallback(backend,state,journal):
    """One try of the bounded fallback (paced from now). -> 'closed' (the journal closed on a proven channel: the cleanup ends the
    session), 'handed' (the proven reserve of a primary-first session: the journal stays held and the session was handed over, STOPPED
    with handover.fallback - the next Start adopts it), 'superseded' (a12-70 NANO-A: the record changed hands meanwhile, nothing
    written) or None. Never raises."""
    import native_switch as n
    try:
        now=float(_uptime())
        _hold_fallback['last']=now
        held=now-(_hold_fallback['since'] if _hold_fallback['since'] is not None else now)
        try:
            if _hold_fallback['tries']<HOLD_FALLBACK_TUNNEL_TRIES and all(callable(getattr(backend,x,None)) for x in ('carry_pair','tunnel_start','tunnel_up')):
                members=backend.carry_pair()
                down=[m for m in members if backend.tunnel_up(m) is not True] if isinstance(members,list) else []
                if down:
                    _hold_fallback['tries']+=1
                    started=[]
                    for m in down:
                        try:
                            if backend.tunnel_start(m) is True:started.append(str(m.get('id')))
                        except Exception:pass  # noqa: BLE001
                    _log('%s: down pair tunnels started again at %d s of the hold (try %d of %d): %s'
                         %(n.HOLD_FALLBACK_CODE,int(held),_hold_fallback['tries'],HOLD_FALLBACK_TUNNEL_TRIES,', '.join(started) or 'none (start refused)'))
        except Exception:pass  # noqa: BLE001
        role,closed=n.hold_fallback(backend,journal,state.get('order'))
        if role is not None:
            _hold_fallback_reset()
            if closed:
                boot_step('%s: the session ends on the working %s %s after %d s of the held recovery'
                          %(n.HOLD_FALLBACK_CODE,'primary' if role=='source' else 'reserve',journal.get(role),int(held)))
                return 'closed'
            if not fallback_handover(backend,state,journal):
                boot_step('pair cleanup superseded by a hand-over (%s: the session record changed during the held recovery)'%n.HOLD_FALLBACK_CODE)
                return 'superseded'
            boot_step('%s: the session hands the working reserve %s over after %d s of the held recovery (the next Start adopts it)'
                      %(n.HOLD_FALLBACK_CODE,journal.get('target'),int(held)))
            return 'handed'
        said=_hold_fallback['said']
        if said is None or said>now or now-said>=HOLD_FALLBACK_NO_ROUTE_EVERY:
            _hold_fallback['said']=now
            _log('%s: the held recovery (journal HELD-ON-RESERVE %s) did not finish in %d s and no pair channel is proven working (kernel + live '
                 'probe); VPN-only guard kept, the try repeats every %d s'%(HOLD_FALLBACK_NO_ROUTE_CODE,journal.get('reason'),int(held),HOLD_FALLBACK_EVERY))
        return None
    except Exception:return None  # noqa: BLE001


def fallback_handover(backend,state,journal):
    """a12-70: the session ends on the proven reserve as a boot handover ends it (STOPPED, handover {tx,order,policy_hash,at} with
    fallback=True, kept clients, the VPN-only guard on the up tunnels); the journal stays held. handover_valid keeps a fallback handover
    while that journal stays held (no resume window: the owner's later Start adopts it too). Lua: pair.fallback_handover
    a12-70 NANO-A (hang 102bbace X1): written under the control lock after the record is read again (K11, as the STOPPING write of
    the cleanup): the owner's Start may have handed this session over during the held recovery - then nothing is written. -> written"""
    from auto_control import control_lock
    with control_lock():
        current=read_state()
        if current and (current.get('id')!=state.get('id') or (current.get('phase') in TERMINAL and state.get('phase') not in TERMINAL)):return False
        try:backend.guard(backend.devices())
        except Exception:pass  # noqa: BLE001
        state['handover']={'tx':journal['tx'],'order':list(state['order']),'policy_hash':state['policy_hash'],'at':float(_uptime()),'fallback':True}
        if state.get('owned'):
            state.update(kept=list(state['owned']),kept_flags={x:state['before_flags'][x] for x in state['owned']},kept_at=state['handover']['at'])
        state['phase']='STOPPED';save(state)
    return True


def fallback_closed(journal,context,live):
    """a12-70: the journal this session's fallback closed (PAIR-RECOVERY-FALLBACK) and the live order is its restored order: the session
    ends on that order (the final session-order check takes the journal's order). Pure, never raises. Lua: pair.fallback_closed"""
    try:
        import native_switch as n
        if context is None or not isinstance(journal,dict) or journal.get('phase')!='ROLLED-BACK' or journal.get('reason')!=n.HOLD_FALLBACK_CODE:return False
        restored=journal.get('restored_order')
        return isinstance(restored,list) and tuple(live)==(restored,journal.get('hash'))
    except Exception:return False  # noqa: BLE001


def open_return(journal):
    """a12-65 B1: a COMMITTED journal of a CONFIRMED automatic return to the primary (alpha12-64 and older; -65 closes it in attempt):
    its current role is the primary, so it is no reserve hold. Pure, never raises. Lua: pair.open_return"""
    try:
        from pair_policy import metadata,current_role
        if not isinstance(journal,dict) or journal.get('phase')!='COMMITTED':return False
        if journal.get('manual_request_id') is not None or journal.get('trial') is True or journal.get('activation_reapply') is True or journal.get('confirmed') is None:
            return False
        context=metadata(journal)
        if context is None or context.get('destination_role')!='source':return False
        return current_role(journal)=='source'
    except Exception:return False  # noqa: BLE001


RETURN_CLOSED_CODE='PAIR-RETURN-JOURNAL-CLOSED'


def settle_return_boot(backend):
    """a12-65 B1: the recovery closes such a journal (ROLLED-BACK, restored_order = its primary order) when the live order is exactly that
    order; otherwise it is left to the cleanup. One line PAIR-RETURN-JOURNAL-CLOSED. True when closed. Never raises.
    Lua: pair.settle_return_boot"""
    try:
        import native_switch as n
        from auto_control import control_lock
        journal=n.journal_read()
        if not open_return(journal):return False
        if backend.order()!=(journal['after'],journal['hash']):
            _log(RETURN_CLOSED_CODE+': not closed - the live order is not the return order of %s; left to the cleanup'%journal.get('tx'))
            return False
        with control_lock():
            again=n.journal_read()
            if again.get('tx')!=journal.get('tx') or not open_return(again):return False
            n.settle_return(again,again.get('reason') or 'PRIMARY-STABLY-RECOVERED');n.journal_write(again)
        _log(RETURN_CLOSED_CODE+': the confirmed return %s to the primary %s was still open (COMMITTED); closed ROLLED-BACK on the live primary order'
             ' - a power cut there is a normal interruption, the fast boot starts the pair tunnels'%(journal.get('tx'),journal.get('source')))
        return True
    except Exception:return False  # noqa: BLE001


def cleanup_keeps_return(backend,state,journal,context,stop_revision,live):
    """a12-65 B1: the cleanup of a ROLLED-BACK journal whose restored order is the primary's (a confirmed return) while the session started
    reserve-first: with the owner's Auto still wanted, a healthy primary and the boot rule that keeps the working primary
    (boot_keeps_primary, a12-38) the session ends on the live primary order instead of a detour onto a reserve that is not connected yet.
    Read-only. Lua: pair.cleanup_keeps_return"""
    try:
        from pair_policy import role
        from recovery_settings import normalized
        if stop_revision is not None or context is None or not isinstance(journal,dict) or journal.get('phase')!='ROLLED-BACK':return False
        if owner_stop(state) is not False:return False
        restored=journal.get('restored_order')
        live_order,live_hash=live
        if not isinstance(restored,list) or restored!=context['primary_order'] or list(live_order)!=restored:return False
        if live_hash!=journal.get('hash') or journal.get('hash')!=state.get('policy_hash'):return False
        if role(context,state['order'])!='target':return False
        if not boot_keeps_primary(normalized(backend.policy().get('settings',{}))):return False
        return backend.health(journal['source']) is True
    except Exception:return False  # noqa: BLE001


def cleanup_hold(backend,state,journal,stop_revision=None):
    """K2 (formal model 03.11.2026): the cleanup of a committed/held reserve that no owner Stop asked for (a recovery
    after a crash or a power cut, a released handover) returns to the primary only after the flap-damping hold of the
    failover ledger, exactly as the running tick (ledger_hold, committed_recovery_decision): the restart must not
    reset a hold that was doubled by a flapping primary. A failing reserve is left without the damped hold (as the
    tick), and an owner Stop returns as before. None = no damping. a12-22: inside BOOT_RETURN_WINDOW the boot fast return applies
    here too (cleanup_hold_fast). Lua: pair.cleanup_hold."""
    return cleanup_hold_fast(backend,state,journal,stop_revision)[0]


def cleanup_hold_fast(backend,state,journal,stop_revision=None):
    """-> (the hold of cleanup_hold, True when it is this boot's fast return, the damped hold). a12-22 (see BOOT_PRIMARY_SLACK): a
    damped hold of a healthy reserve becomes None (primary_stable) once per power-on inside BOOT_RETURN_WINDOW (boot_return_now);
    the cleanup spends it at the verified return. The probe order is unchanged. Lua: pair.cleanup_hold_fast."""
    from recovery_settings import normalized
    if stop_revision is not None or owner_stopped(state):return None,False,None
    settings=backend.policy().get('settings',{})
    damped=ledger_hold(settings,time.time())
    if damped<=normalized(settings)['primary_stable']:return None,False,damped
    if backend.health(journal['target']) is not True:return None,False,damped
    if cleanup_keeps_primary(backend,state,journal,stop_revision):return None,False,damped  # a12-38: accept the working primary
    _,fast=boot_return_now(damped,settings)
    return (None,True,damped) if fast else (damped,False,damped)


def cleanup_reason(backend,state,journal,stop_revision=None):
    """HOR-1b (power-cut matrix 10.11.2026): the reason finish_committed gets from the cleanup. Under hold_reserve the cleanup
    of a session nobody stopped held every return (pair_hold_reason pins it) - also from a reserve a fresh probe proves failed,
    while a proven primary waited: nobody returned and the boot handover cannot adopt a failed reserve. That reserve is now
    returned as the running tick returns it (owner decision 07.11.2026, F-80): the rescue reason RESCUE_REASON, to a primary
    proven ready with rescue_stable, verified by the rollback; a primary not ready keeps the reserve under VPN-only. Under
    healthy_primary, after an owner Stop or with a reserve that is not proven failed: 'PAIR-STOPPED' as before (no probe
    under healthy_primary). Lua: pair.cleanup_reason."""
    from recovery_settings import normalized,RESCUE_REASON
    if stop_revision is not None or owner_stopped(state):return 'PAIR-STOPPED'
    from recovery_settings import keeps_reserve  # a12-38: hold_reserve or priority_channel on the reserve
    if not keeps_reserve(normalized(backend.policy().get('settings',{}))):return 'PAIR-STOPPED'
    return RESCUE_REASON if backend.health(journal.get('target')) is False else 'PAIR-STOPPED'  # a12-38: .get (the default policy reads it)


# K9, owner decision 03.11.2026 (formal model): a session HELD by a change made outside the app (a readopt code; the
# cleanup stops before its guard step) keeps the LAN behind the VPN-only guard until the owner presses Start
# (release_for_start hands it over) or Stop. Before, a power cut dropped the guard (RAM) and the recovery never put it
# back: the LAN went out through the GL configuration without the VPN. Only with a settled journal (none or
# ROLLED-BACK; a held journal keeps its own guard rules). VPN-only on the tunnels that are up; with no tunnel up the
# full block, re-armed every OUTSIDE_REARM s (it still releases itself 90 s after a lost process). The owner's Stop
# (owner_stopped) releases the guard. Called after a failed recovery or cleanup of a session that is not running;
# returns True when the session is such a hold. Lua: pair.outside_hold.
OUTSIDE_REARM=45
_outside_guard={}


def outside_guard_reset():_outside_guard.clear();_orphan_seen.clear()


def outside_hold(backend):
    import native_switch as n
    state=read_state()
    if not state or state.get('phase')!='HELD' or state.get('recovery_error') not in READOPT_CODES:return False
    if n.journal_read().get('phase') not in (None,'ROLLED-BACK'):return False
    if owner_stopped(state):
        _outside_guard.clear()
        if backend.guard_exists():
            backend.unguard()
            _log('PAIR-OUTSIDE-CHANGE-GUARD: released by the owner Stop')
        if end_hold_on_stop(state):  # T4-A: the Stop ends STOPPED; the next Start begins a new session
            n.publish({'state': 'STOPPED', 'mode': 'continuous-pair', 'proof_scope': MODE, 'original_restored': False, 'blockers': []})
        return True
    try:devices=backend.devices()
    except (n.Refused,OSError,ValueError,subprocess.SubprocessError):devices=None
    devices=sorted(devices) if devices else None
    now=time.monotonic()
    exists=backend.guard_exists()
    if devices:
        key=' '.join(devices)
        if not exists or _outside_guard.get('mode')!='vpn' or _outside_guard.get('key')!=key:
            backend.guard(devices);_outside_guard.clear();_outside_guard.update(mode='vpn',key=key,at=now)
            _log('PAIR-OUTSIDE-CHANGE-GUARD: VPN-only %s until Start or Stop'%key)
    elif not exists or _outside_guard.get('mode')!='full' or now-_outside_guard['at']>=OUTSIDE_REARM:
        first=_outside_guard.get('mode')!='full'
        backend.guard();_outside_guard.clear();_outside_guard.update(mode='full',at=now)
        if first:_log('PAIR-OUTSIDE-CHANGE-GUARD: no VPN tunnel up, LAN blocked until Start or Stop')
    return True


# Review 04.11.2026 (finding 5): a session that owns no interface (its clients were already up when it started) had no
# network/configuration check left in cleanup: a K9 hold with PAIR-EXTERNAL-NETWORK-/CONFIG-CHANGE ended STOPPED and
# unguarded on the next pass, against the owner decision "the guard stays until Start or Stop". Until the owner's Stop
# (or Start) the change is checked again exactly as for owned interfaces. Lua: pair.outside_recheck.
OUTSIDE_RECHECK_CODES=('PAIR-EXTERNAL-NETWORK-CHANGE','PAIR-EXTERNAL-CONFIG-CHANGE')


def outside_recheck(state,stop_revision=None):
    return (stop_revision is None and isinstance(state,dict) and state.get('phase')=='HELD'
            and state.get('recovery_error') in OUTSIDE_RECHECK_CODES and not owner_stopped(state))


def held_unchanged(backend,state,journal,context,stop_revision=None):
    """Review 04.11.2026 (finding 3): the refusal the cleanup of a session HELD by an outside change would raise before
    its first action, found read-only - or None (the full cleanup runs). Before, every pass of a stable hold wrote STOPPING
    and then HELD again (publish_failure), about every 2 s for as long as the hold lasted: flash writes, and the Lua
    supervisor's after-stop key (it holds the state file's identity) started python3 on every pass. Lua: pair.held_unchanged."""
    from pair_policy import state_order_matches
    from pair_interfaces import state as state_interfaces
    if (stop_revision is not None or state.get('phase')!='HELD' or state.get('recovery_error') not in READOPT_CODES
            or 'server_change' in state or journal.get('phase') not in (None,'ROLLED-BACK')):return None
    order=backend.order()
    if order!=(state['order'],state['policy_hash']):
        if context is not None and state_order_matches(state,journal,order):return None  # the cleanup rolls back
        return 'PAIR-EXTERNAL-POLICY-CHANGE'
    if not (state.get('owned') or outside_recheck(state)):return None
    managed=state_interfaces(state)
    if normalized_network(network(),managed)!=state['network_identity']:return 'PAIR-EXTERNAL-NETWORK-CHANGE'
    if changed(state,configs(managed),skip=('firewall',)):return 'PAIR-EXTERNAL-CONFIG-CHANGE'
    return None


# Review 04.11.2026 (finding 4): the owner's Start hands a session HELD by an outside change over (release_for_start:
# STOPPED, owned=[]) and the next session's begin() takes the K9 VPN-only guard over. A Start refused after that hand-over
# (preparation, SPEED-BUSY, CONTROL-REVISION-STALE) or ended before its request left the guard with no session at all:
# no internet on the LAN while it is routed via WAN, and the owner's Stop did not release it (the journal path of the
# supervisor needs the restored order). Now the refused Start releases it (auto_control.start) and the supervisor after
# the owner's Stop (once per handed-over record). Only that guard: a STOPPED handed-over record that owns nothing, no
# kept/handover clients, intent not 'on', journal absent or ROLLED-BACK. Lua: pair.release_orphan_guard.
_orphan_seen={}


def _orphan_candidate(state):
    resolution=state.get('operator_resolution') if isinstance(state,dict) else None
    return (isinstance(state,dict) and state.get('phase')=='STOPPED' and not state.get('owned')
            and not any(key in state for key in ('kept','handover'))
            and isinstance(resolution,dict) and resolution.get('reason')=='AUTOMATIC-EXTERNAL-CHANGE-READOPT')


def release_orphan_guard(backend,state=None,start_refused=False):
    """True when the guard of a handed-over session nobody took over was removed."""
    import native_switch as n
    from auto_control import control_lock
    if state is None:state=read_state()
    if not _orphan_candidate(state):return False
    key=None
    if not start_refused:
        key=(state.get('id'),state['operator_resolution'].get('time'))
        if _orphan_seen.get('key')==key:return False  # looked at once after the Stop: nothing installs this guard again
        if not owner_stopped(state):return False
    released=False
    with control_lock():
        current=read_state()
        if (_orphan_candidate(current) and intent().get('mode')!='on' and n.journal_read().get('phase') in (None,'ROLLED-BACK')
                and backend.guard_exists()):
            backend.unguard();released=True
    if key is not None:_orphan_seen['key']=key
    if released:
        _outside_guard.clear()
        _log('PAIR-OUTSIDE-CHANGE-GUARD: released, the handed-over session ended without a new one (%s)'
             %('Start refused' if start_refused else 'owner Stop'))
    return released


def _orphan_guard_safe(backend,state=None,start_refused=False):
    import native_switch as n
    try:return release_orphan_guard(backend,state,start_refused)
    except (n.Refused,OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError):return False


def cleanup(backend, state, stop_revision=None, keep=False, restart=False):
    """keep (Option A, 07.11.2026): the Stop path of the tick and the recovery after a supervisor restart (recover, R4
    08.11.2026) - the clients are released by release_clients (the LAN stays on a working tunnel). Without it (only the
    cleanup of a failed Start) every owned client is stopped and its flag restored, as before. restart: the pass of
    recover() (variant В, restart_kept)."""
    import native_switch as n
    from pair_interfaces import state as state_interfaces
    managed=state_interfaces(state)
    backend.use_process_bindings(state.get('process_bindings'))
    if 'server_change' in state:server_resume(backend,state)  # a server change cut short: adopt this supervisor's own write
    journal = n.journal_read()
    stuck_sync(journal)  # a12-51: the stuck-hold age of a journal that left the hold goes
    from pair_policy import metadata,role,state_order_matches
    context=metadata(journal)
    if context is not None and (context['session_order']!=state['order'] or journal.get('hash')!=state['policy_hash']):
        # T4 (trace conformance 04.11.2026): a finished journal of the policy before an outside change is no claim on this
        # session (the Start after the change adopted the new policy): its Stop ended HELD instead of STOPPED until the next
        # Start. Only a journal still in progress is one; the live order is checked below for both. Lua: pair.cleanup.
        if journal.get('phase') not in (None,'ROLLED-BACK'):raise ValueError('PAIR-EXTERNAL-POLICY-CHANGE')
        context=None
    # K11 (formal model 03.11.2026): the owner's Start hands a session HELD by an outside change over under the control
    # lock (release_for_start / request -> release_session: archived, STOPPED). A cleanup pass that read the record
    # before must not write its STOPPING over that hand-over (Start then refused PAIR-RECOVERY-REQUIRED and the session
    # stayed HELD). The record is read again under the same lock: another session or a finished one (the hand-over's
    # STOPPED) - this pass ends without a write.
    if context is not None and stop_revision is None and journal.get('phase') in ('COMMITTED','HELD-ON-RESERVE'):
        # MT3000 P3 (10.11.2026): GL renumbered the reserve profile at the boot; the journal's reserve id is rebound first
        try:
            if reserve_renumbered(backend,state,journal):journal=n.journal_read();context=metadata(journal)
        except (n.Refused,OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError):pass
    quick=journal.get('phase') in ('COMMITTED','HELD-ON-RESERVE') and stop_quick(state,stop_revision)  # a12-47
    recheck=outside_recheck(state,stop_revision)  # finding 5: read before the STOPPING write (phase HELD)
    unchanged=held_unchanged(backend,state,journal,context,stop_revision)  # finding 3
    waiting=unchanged is None and reserve_waits(backend,state,journal,context,stop_revision)  # T4
    from auto_control import control_lock
    with control_lock():
        current=read_state()
        ours=not current or current.get('id')==state.get('id') and (current.get('phase') not in TERMINAL or state.get('phase') in TERMINAL)
        if ours and unchanged is None and not waiting:
            state['phase']='STOPPING';save(state)  # Route restoration does not complete interface ownership cleanup.
    if not ours:
        boot_step('pair cleanup superseded by a hand-over')
        return False
    if unchanged is not None:raise ValueError(unchanged)  # the hold is unchanged: nothing written (publish_failure: same code)
    if waiting:
        backend.guard(backend.devices())  # the guard follows the tunnels as on every pass; no file is written
        stuck_wait_mark(backend,journal)  # a12-71: the wait is a state, not an event: a KPU seen this pass keeps the mark growing
        cleanup_wait(journal.get('reason'),journal,quick)  # a12-47 (c)
        return False
    boot_step('pair cleanup %s'%journal.get('phase'))
    keeps_return=False  # a12-65 B1 (cleanup_keeps_return)
    if journal.get('phase') in ('ARMED','APPLYING','WAIT-CLIENT','RESTORING'):
        if journal.get('activation_reapply') is True and journal.get('before')==journal.get('after'):
            from activation_recovery import finalize
            finalize(backend,state,journal,allow_stopping=True)
        else:raise ValueError('PAIR-RECOVERY-REQUIRED')
    if journal.get('phase') in ('COMMITTED', 'HELD-ON-RESERVE'):
        ensure_devices(backend,state)  # finish_committed/rollback end with guard(devices()): the pair's own tunnels first
        if boot_handover(backend,state,journal,context,stop_revision):return True
        # a12-47 (b): GL's autostart comes back inside finish_committed(quick), right before the rollback (Nano review of -47: X4, not
        # before ensure_devices; X1 medium, not on a pass that stays HELD)
        hold,fast,damped=cleanup_hold_fast(backend,state,journal,stop_revision)
        stopped=owner_stop(state,stop_revision)  # fix 09.11.2026: hold_reserve never keeps a stopped session on the reserve
        # a12-38: the working primary carry is accepted under hold_reserve too - finish_committed's owner_stop flag only lifts the
        # hold_reserve pin (pair_hold_reason); the readiness proof and the verified rollback stay
        accept=not stopped and cleanup_keeps_primary(backend,state,journal,stop_revision)  # not `keep`: the Option A parameter
        reason=cleanup_reason(backend,state,journal,stop_revision)  # HOR-1b: the F-80 rescue of a failed reserve
        # a12-22: this boot's fast return as in the tick: 'returning' before (quiet: most passes only hold), 'spent' after the verified
        # return, 'aborted' (usable again) on a vendor abort or a hold; an unknown error after the dispatch spends it
        if fast:boot_return_mark('returning','cleanup hold primary_stable instead of %g s'%damped,quiet=True)
        try:
            finished=(n.finish_committed(backend,journal,reason,restore_order=state['order'],hold=hold,owner_stop=stopped or accept,quick=quick)
                      if context is not None else n.finish_committed(backend,journal,reason,hold=hold,owner_stop=stopped or accept,quick=quick))
        except n.Refused as error:
            if fast and str(error) in ABORT_REFUND_CODES:boot_return_mark('aborted',str(error))
            # a12-49 (stand -45 17.11.2026 18:00-18:40): the cleanup's rollback of a held journal was refused KERNEL-POLICY-UNVERIFIED
            # every ~11 s on a kernel without GL's route policy (rtp2.sh stuck in a deadlocked fw3, then a reboot: GL never rebuilt
            # it). The same paced, bounded no-switch stock rebuild as the session pass (skeleton_rebuild: unrouted kernel only);
            # the next pass retries the rollback, which verifies the rebuilt graph. The refusal is raised as before.
            # a12-51: and notes the age of the stuck hold for the package guard (stuck_mark, lifecycle_guard.stuck_held)
            if str(error)=='KERNEL-POLICY-UNVERIFIED':cleanup_kernel_refused(backend);stuck_mark(journal,str(error))
            raise
        if finished:stuck_clear()  # a12-51
        if fast:
            if finished:boot_return_mark('spent','cleanup hold primary_stable instead of %g s'%damped)
            else:boot_return_mark('aborted','HELD',quiet=True)
        if accept and finished:
            boot_step('%s: the journal follows the own carry onto the working primary %s (verified restore, no reserve detour)'
                      %(BOOT_PRIMARY_KEPT,journal.get('source')))
        if not finished:
            # a12-50: bounded wait for a reserve that is not ready while the own carry keeps the LAN on the healthy primary
            age=cleanup_bound_due(backend,state,journal,context,stop_revision,quick)
            if age is not None:finished=cleanup_bound_release(backend,state,journal,age)
        if not finished and recovery_fallback_due(journal):
            # a12-70 (A70-HANG B): the hold never lasts for ever - closed on a channel the kernel and a live probe prove
            done=recovery_fallback(backend,state,journal)
            if done=='handed':return True
            if done=='superseded':return False  # a12-70 NANO-A: the owner's Start took the record over
            if done=='closed':finished=True;keeps_return=True
        if not finished:
            state['phase'] = 'HELD'
            save(state)
            cleanup_wait(journal.get('reason'),journal,quick)  # a12-47 (c)
            return False
    elif context is not None and backend.order()!=(state['order'],state['policy_hash']) and fallback_closed(journal,context,backend.order()):
        # a12-70 (A70-HANG B): a later pass of a journal the fallback closed ends the session on that order as well
        keeps_return=True
        boot_step('%s: the session ends on the order of the fallback (%s)'%(n.HOLD_FALLBACK_CODE,journal.get('recovery_fallback')))
    elif context is not None and backend.order()!=(state['order'],state['policy_hash']) and cleanup_keeps_return(backend,state,journal,context,stop_revision,backend.order()):
        # a12-65 B1: no reserve detour after a confirmed return (the final session-order check below is replaced by the journal's order)
        keeps_return=True
        boot_step('%s: the session ends on the working primary %s of the confirmed return (no reserve detour)'%(BOOT_PRIMARY_KEPT,journal.get('source')))
    elif context is not None and state_order_matches(state,journal,backend.order()) and backend.order()!=(state['order'],state['policy_hash']):
        ensure_devices(backend,state)
        if backend.recovery_ready(journal[role(context,state['order'])],backend.policy()['settings']) is not True:raise ValueError('PAIR-RECOVERY-REQUIRED')
        try:n.rollback(backend,journal,'PAIR-STOPPED',restore_order=state['order'])
        except n.Refused as error:
            # a12-50: the closed journal's restore of the session order (9561 class on -49) takes the same bounded path as a held one
            if str(error)=='KERNEL-POLICY-UNVERIFIED':cleanup_kernel_refused(backend)
            raise
    if keeps_return:
        if backend.order()!=(journal['restored_order'],journal['hash']):raise ValueError('PAIR-EXTERNAL-POLICY-CHANGE')
    elif backend.order() != (state['order'], state['policy_hash']):
        raise ValueError('PAIR-EXTERNAL-POLICY-CHANGE')
    if boot_keep(state,stop_revision,journal.get('tx'),restart):
        if normalized_network(network(),managed) != state['network_identity']:raise ValueError('PAIR-EXTERNAL-NETWORK-CHANGE')
        if changed(state, configs(managed), skip=('firewall',)):raise ValueError('PAIR-EXTERNAL-CONFIG-CHANGE')
        # the guard stays: the next session's begin() guards again, release_kept() removes it
        state.update(kept=list(state['owned']),kept_flags={x:state['before_flags'][x] for x in state['owned']},kept_at=float(_uptime()),phase='STOPPED')
        from forward_resume import restarted
        if isinstance(journal.get('tx'),str) and restarted(journal['tx']):state['kept_tx']=journal['tx']
        if restart is True and state['kept_at']>=BOOT_KEEP_UPTIME:  # variant В: kept for the restart Start
            from agent import RUNTIME,atomic_json
            atomic_json(RUNTIME/RESTART_KEEP_FILE,{'session':state['id'],'at':state['kept_at']})
        save(state)
        boot_step('pair cleanup kept '+' '.join(state['kept']))
        return True
    if recheck and not state['owned']:
        if normalized_network(network(),managed) != state['network_identity']:raise ValueError('PAIR-EXTERNAL-NETWORK-CHANGE')
        if changed(state, configs(managed), skip=('firewall',)):raise ValueError('PAIR-EXTERNAL-CONFIG-CHANGE')
    if keep:
        # Option A (07.11.2026): the Stop path of the tick keeps the LAN on a working tunnel (release_clients)
        kept=release_clients(state,carrying_interface(backend,state))
        _finish_stopped(backend,state,stop_revision,dict(owned=[],clients_kept=kept))
        boot_step('pair cleanup done, kept '+(' '.join(kept) or 'none'))
        return True
    for interface in reversed(state['owned']):
        # Never stop a profile after an external identity/configuration change.
        if normalized_network(network(),managed) != state['network_identity']:
            raise ValueError('PAIR-EXTERNAL-NETWORK-CHANGE')
        # The stock client edits the firewall while a tunnel is up; ifdown undoes it,
        # and set_disabled below verifies the firewall again after the stop.
        if changed(state, configs(managed), skip=('firewall',)):
            raise ValueError('PAIR-EXTERNAL-CONFIG-CHANGE')
        boot_step('pair cleanup ifdown '+interface)
        n.command(['ifdown', interface], timeout=20)
        quiet(45)
        boot_step('pair cleanup quiet '+interface)
        set_disabled(state, interface, state['before_flags'][interface])
        if Path('/sys/class/net', interface).exists():
            raise ValueError('PAIR-PROFILE-STOP-UNVERIFIED')
    _finish_stopped(backend,state,stop_revision)
    boot_step('pair cleanup done')
    return True


def _finish_stopped(backend,state,stop_revision,fields=None):
    import native_switch as n
    def finish():
        backend.unguard()
        if fields:state.update(fields)
        state['phase']='STOPPED';save(state)
    if stop_revision is None:
        finish()
    else:
        from auto_control import control_lock
        with control_lock():
            n.require_control_revision(stop_revision)
            if intent().get('mode')!='off' or intent().get('revision')!=stop_revision:raise n.Refused('CLIENT-STOP')
            finish()


def fence_recovery():
    """Revoke pair intent and pending commands before guarded journal recovery."""
    from auto_control import control_lock, revision_locked
    from agent import RUNTIME
    from pair_manual import terminalize_pending_locked
    with control_lock():
        if paths()[0].exists():
            stop_locked(revision_locked(RUNTIME))
        try:terminalize_pending_locked('UNCONFIRMED','PAIR-MANUAL-RECOVERED')
        except (OSError,ValueError,TypeError,KeyError):
            pass  # Preserve the damaged command; it must not block journal recovery.


def recover(backend):
    """Called after core journal recovery on supervisor restart; never resumes.

    R4 (owner decision 07.11.2026 "Stop = automation only", Option A; 08.11.2026): the old session ends like the owner's
    Stop (keep: release_clients - the carrying tunnel and the tunnels the owner had enabled stay up, only a non-carrying
    tunnel the owner had disabled goes down, never the last working one). Before, it stopped every owned client: with the
    Kill Switch on and no direct WAN exit the LAN had no internet until the next Start. restart: variant В (restart_kept)
    keeps the healthy clients for the monitor's restart Start. Lua: pair.recover."""
    import native_switch as n
    try:
        # Fence old intent even when its durable ownership can no longer be
        # reconciled. Retain that ownership and every recovery guard on failure.
        fence_recovery()
        state = read_state()
        try:stuck_sync(n.journal_read())  # a12-51: no stuck-hold record outlives its journal's hold
        except (n.Refused,OSError,ValueError):pass
        if state and state['phase'] not in TERMINAL:
            if not cleanup(backend, state, keep=True, restart=True):
                publish_failure('PAIR-RECOVERY-REQUIRED')
                _outside_hold_safe(backend)
                return False
    except (n.Refused, OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        publish_failure(error)
        _outside_hold_safe(backend)  # K9: a session held by an outside change keeps its guard
        return False
    return True


def _outside_hold_safe(backend):
    import native_switch as n
    try:return outside_hold(backend)
    except (n.Refused,OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError):return False


def resume_running(state):
    """A session held by a transient error returns to RUNNING once a full tick verified network, configs and policy."""
    if state.get('phase') == 'HELD' and state.get('ran') is True:
        state['phase'] = 'RUNNING'
        state.pop('recovery_error', None)
        state.pop('recovery_site', None)
        save(state)


def remember_selected(state,kernel):
    if (kernel.get('verified') is not True or kernel.get('role') not in ('source','target')
            or kernel.get('policy_hash')!=state.get('policy_hash') or type(kernel.get('time')) not in (int,float)):
        raise ValueError('KERNEL-POLICY-UNVERIFIED')
    from pair_policy import role
    if role(state['policy_roles'],kernel.get('order'))!=kernel['role']:raise ValueError('KERNEL-POLICY-UNVERIFIED')
    old=state.get('selected_policy',{})
    if old.get('role')==kernel['role'] and old.get('hash')==kernel['policy_hash'] and old.get('order')==kernel['order']:return False
    state['selected_policy']={'role':kernel['role'],'order':list(kernel['order']),'hash':kernel['policy_hash'],'since':kernel['time']}
    save(state);return True


# Owner decision 10.11.2026 ("RESUMED only with traffic"; PC power-cut matrix, 2072 cases): the boot resume said RESUMED as soon as
# the session record said RUNNING - on the simulator about 65 s after the boot while the WAN came up at 300 s. The supervisor now
# proves the channel of its session once: in a pass whose kernel policy is verified (attest_policy, role source or target),
# a health probe through the channel of that role (backend.health: DNS + HTTPS through the tunnel) that passes writes the RAM
# record boot_resume.TRAFFIC {session,role,time}. Only while a resume waits for it (its RAM row: WAITING / CHANNEL_WAIT, or
# FAILED / AUTO-RESUME-UNCONFIRMED after the hour), at most every TRAFFIC_PROBE_EVERY s, never again for the same session (a new
# session, a re-adoption or a boot needs its own proof): no extra probe in normal operation, none of a dead channel beyond that
# pace (BH-06). Observation-grade: never fails the pass. The boot resume says RESUMED only with this record for its session
# (boot_resume.proof_level). Lua: pair.traffic_proof.
TRAFFIC_PROBE_EVERY=15
TRAFFIC_WAIT_CODES=('AUTO-RESUME-CHANNEL-WAIT','AUTO-RESUME-UNCONFIRMED')
_traffic_probe={}


def traffic_proof(backend,state,selection,kernel):
    """True when the channel of this session is proven (now or before). Never raises."""
    try:
        import boot_resume
        from agent import RUNTIME,read_json,atomic_json
        session=state.get('id')
        role=kernel.get('role') if isinstance(kernel,dict) else None
        if not isinstance(session,str) or role not in ('source','target') or kernel.get('verified') is not True:return False
        try:row=read_json(RUNTIME/boot_resume.TRAFFIC,None)
        except (OSError,ValueError):row=None
        started=state.get('started')
        if isinstance(row,dict) and row.get('session')==session and row.get('started')==started:return True
        try:resume=read_json(RUNTIME/boot_resume.STATE,None)
        except (OSError,ValueError):resume=None
        if not (isinstance(resume,dict) and resume.get('state') in ('WAITING','FAILED') and resume.get('code') in TRAFFIC_WAIT_CODES):return False
        now=time.monotonic()
        last=_traffic_probe.get(session)
        if type(last) in (int,float) and 0<=now-last<TRAFFIC_PROBE_EVERY:return False
        _traffic_probe.clear();_traffic_probe[session]=now
        if backend.health(selection[role]['id']) is not True:return False
        atomic_json(RUNTIME/boot_resume.TRAFFIC,{'session':session,'started':started,'role':role,'time':time.time()})
        boot_carry(selection[role],role)
        return True
    except Exception:  # noqa: BLE001 -- a proof is observation-grade: it never fails the pass
        return False


BOOT_CARRY_FILE='boot-carry.json'


def boot_carry(profile,role):
    """a12-8 (owner answer 8, the Telegram boot message): the first channel this boot proved with traffic, once per boot (RAM,
    boot_id): {profile,name,primary,uptime_proven,boot_id}. Written by the traffic proof of the resume. Never raises.
    Lua: pair.boot_carry."""
    try:
        from agent import RUNTIME,read_json,atomic_json
        boot_id=Path('/proc/sys/kernel/random/boot_id').read_text().strip()
        try:old=read_json(RUNTIME/BOOT_CARRY_FILE,None)
        except (OSError,ValueError):old=None
        if isinstance(old,dict) and old.get('boot_id')==boot_id:return False
        fast_boot_write('carrying',profile.get('id'))  # a12-9: before boot-carry.json, so a cut between the two writes is repeated
        atomic_json(RUNTIME/BOOT_CARRY_FILE,{'profile':profile.get('id'),'name':str(profile.get('name') or profile.get('id')),
                                            'primary':role=='source','uptime_proven':float(_uptime()),'boot_id':boot_id})
        return True
    except Exception:  # noqa: BLE001 -- observation-grade
        return False


# a12-9 (owner decision 5): the page says WHY there is no internet right after a power-on. RAM file fast-boot.json
# {state 'waiting-vpn'|'carrying',since (uptime s),boot_id,carrier}; read as status.fast_boot (agent.fast_boot_field). Lua: pair.fast_boot_write.
FAST_BOOT_FILE='fast-boot.json'
FAST_BOOT_STATES=('waiting-vpn','carrying')


def _fast_boot_id():
    return Path('/proc/sys/kernel/random/boot_id').read_text().strip()


def fast_boot_write(state,carrier=None):
    """'waiting-vpn' right after the fast-boot rebuild, 'carrying' when boot_carry records the first proven carrier. A
    'waiting-vpn' never overwrites the 'carrying' of the same boot. Observation-grade (RAM only): never raises.
    -> True when written."""
    try:
        if state not in FAST_BOOT_STATES:return False
        from agent import RUNTIME,read_json,atomic_json
        boot_id=_fast_boot_id()
        if not boot_id:return False
        if state=='waiting-vpn':
            try:old=read_json(RUNTIME/FAST_BOOT_FILE,None)
            except (OSError,ValueError):old=None
            if isinstance(old,dict) and old.get('boot_id')==boot_id and old.get('state')=='carrying':return False
        atomic_json(RUNTIME/FAST_BOOT_FILE,{'state':state,'since':float(_uptime()),'boot_id':boot_id,
                                           'carrier':carrier if isinstance(carrier,str) and carrier else None})
        return True
    except Exception:  # noqa: BLE001 -- observation-grade
        return False


def charge_attempt(settings,revision,limited=True,failover=True):
    """Record a dispatched automatic switch. limited=False (leaving a failed path) ignores the attempt count:
    only the cooldown spacing applies; it bounds retries of a failed attempt (<=15 per 15 min, the ledger size).
    failover=False: a charge flap damping does not count (failover_events): the return of the pair_return path."""
    from agent import PERSIST,read_json
    from recovery_settings import normalized
    import native_switch as n
    require_running(revision);now=time.time();policy=normalized(settings)
    ledger=read_json(PERSIST/'pair-auto-budget.json',{'events':[]})
    events,allowed=budget(effective_events(ledger,now),now,policy['attempt_window']*60,policy['attempt_limit'])
    aborted=abort_stamps(ledger.get('aborted'),now)
    if (limited and not allowed or events and now-events[-1]<max(policy['cooldown'],policy['min_dwell'])
            or retry_wait(aborted,events,now,policy)>0):raise n.Refused('PAIR-RATE-LIMIT')
    ledger_charge(events,now,failover)
    return now


def source_unstable(selection):
    """The diagnostic accepted a source that keeps being rebuilt only to leave it (failure_diagnosis)."""
    from failure_diagnosis import SOURCE_UNSTABLE
    coordination=selection.get('coordination') if isinstance(selection,dict) else None
    return isinstance(coordination,dict) and coordination.get('code')==SOURCE_UNSTABLE


# Idle view (owner decision 08.11.2026, TODO-PERF 4.2/4.3): the two diagnostics of an idle pass may answer the route/rule
# tables and the /proc walk from the idle view (backend.diagnostic_idle; at most 50 s old, refreshed on every netifd event
# and own write). Whatever writes next runs a fresh diagnostic first: attempt (assert_selection, the apply step), the
# pre-write diagnostic of tick and the fresh repeat of reapply_missing_policy. view_reused() says whether the idle
# diagnostic used the view; then a blocker found by the fresh one was hidden from this pass and is published as this
# pass's blocker (publish_pass_blockers), exactly what a fresh idle diagnostic would have published. Lua: pair.idle_diagnostic.
def idle_diagnostic(backend):
    # a method of the backend's class (native_switch.Linux); test doubles without it keep the fresh diagnostic
    if getattr(type(backend),'diagnostic_idle',None) is None:return backend.diagnostic()
    return backend.diagnostic_idle()


def view_reused(backend):
    if getattr(type(backend),'view_reused',None) is None:return False
    return backend.view_reused() is True


def publish_pass_blockers(backend,state,blockers,selection):
    """ARMED (preparing: only waiting codes within 180 s of the start) or BLOCKED; the pass ends without a write."""
    import native_switch as n
    if verify_gap_publish(state,blockers,backend):return True  # a short wait right after a confirmed pass
    preparing=(0<=time.time()-state['started']<=180 and all(x in('VENDOR-SETTLING','OBSERVATION-STALE','PROFILE-IDENTITY-CHANGED','RESERVE-NOT-CONNECTED')for x in blockers))
    value={'state': 'ARMED'if preparing else'BLOCKED', 'mode': 'continuous-pair', 'proof_scope': MODE,
           'reason':'PAIR-WAITING-PROBES'if preparing else None,'blockers': blockers}
    # the page names the pair that waits; a manual switch still meets the same blocker in its transaction
    if 'VENDOR-WORKER-BUSY' in blockers and selection:value.update(source=selection['source']['id'],target=selection['target']['id'])
    n.publish(busy_fields(backend,blockers,value))
    return True


# alpha12-17 (MT3000 plug 12.11.2026 alpha12-15/16: after a power cut the resumed session stayed HELD KERNEL-POLICY-UNVERIFIED for
# 4-9 min although GL's graph was complete at ~238 s): inside the boot window a session HELD on that code takes a FRESH diagnostic
# (never the idle view, up to 50 s old) at most every HELD_REATTEST_EVERY s, and the first pass whose unchanged attestation verifies
# on a settled journal resumes RUNNING in that same pass. Read-only: no kernel write, no ledger charge; blockers still end the pass
# BLOCKED; Stop (CLIENT-STOP) unchanged. Window: BOOT_KEEP_UPTIME (the boot window of the boot keep). Lua: pair.held_reattest_due.
HELD_REATTEST_EVERY=3
HELD_REATTEST_UPTIME=BOOT_KEEP_UPTIME
HELD_REATTEST_CODE='KERNEL-POLICY-UNVERIFIED'
HELD_REATTEST_PHASES=(None,'ROLLED-BACK','COMMITTED','HELD-ON-RESERVE')
_held_reattest=[None]  # uptime of the last fresh re-attestation (process memory)


def held_reattest_due(state,journal):
    """True when this pass re-attests a HELD (ran) session on an unverified kernel freshly: settled journal, boot window, paced."""
    if (not isinstance(state,dict) or state.get('phase')!='HELD' or state.get('ran') is not True
            or state.get('recovery_error')!=HELD_REATTEST_CODE
            or not isinstance(journal,dict) or journal.get('phase') not in HELD_REATTEST_PHASES):return False
    try:up=float(_uptime())
    except (OSError,ValueError,TypeError):return False
    if not math.isfinite(up) or not 0<=up<HELD_REATTEST_UPTIME:return False
    return fresh_paced(up)


def fresh_paced(up=None):
    """The one pacing of the fresh re-attestations (alpha12-17 HELD and the GL settle wait): at most one fresh diagnostic every
    HELD_REATTEST_EVERY s of uptime, one shared stamp (_held_reattest). Lua: pair.fresh_paced."""
    if up is None:
        try:up=float(_uptime())
        except (OSError,ValueError,TypeError):return False
    if type(up) not in (int,float) or not math.isfinite(up):return False
    last=_held_reattest[0]
    if type(last) in (int,float) and 0<=up-last<HELD_REATTEST_EVERY:return False
    _held_reattest[0]=up
    return True


# alpha12-17 GL settle (MT3000 plug 12.11.2026 alpha12-16 P1: the resumed session found GL's graph missing at ~146 s and dispatched the
# reapply attempt; its LAN guard blacked the LAN out 17-22 s while GL built the same graph by itself at ~146-165 s). In the boot window,
# while our own carry gives the LAN VPN internet in a session of this boot, a wholly missing graph (repairable_missing) is not repaired:
# BLOCKED GL-SETTLING, no lease, no attempt, no ledger charge; the next paced pass re-attests freshly. Anything else: as before.
# Lua: pair.gl_settle_wait / pair.gl_settling_publish.
# alpha12-18 (MT3000 plug 12.11.2026 alpha12-17 P1): GL never builds the graph alone. PREP-STOCK-VPN-BOOT removes the stock
# vpn-client boot, so rtp2.sh exits at once and the wait ran to the 420 s bound, followed by a 22.7 s LAN gap in the reapply.
# The first settling pass now runs the no-switch stock rebuild of the boot handover (backend.boot_rebuild). It runs ONCE per
# boot and only on an unrouted kernel with the vendor lock free. The RAM marker GL_REBUILD_FILE {boot_id, at} is written
# BEFORE the rebuild. No guard change, no ledger charge, no journal write, no order change. The bound is now 240 s; after it
# the reapply runs as before. Lua: pair.gl_rebuild_once.
BOOT_GL_SETTLE_UPTIME=240
GL_SETTLING_CODE='GL-SETTLING'
GL_REBUILD_FILE='gl-rebuild.json'
_gl_settle={}  # process memory: 'wait' (uptime of the first wait, logged once), 'done' (settled logged)


def gl_settle_wait(journal):
    """True while a wholly missing GL graph is left to GL: settled journal, boot window, own carry on, a session of this boot."""
    if not isinstance(journal,dict) or journal.get('phase') not in HELD_REATTEST_PHASES:return False
    try:
        up=float(_uptime())
        if not math.isfinite(up) or not 0<=up<BOOT_GL_SETTLE_UPTIME:return False
        return own_active() is True and carry_session_live() is True
    except Exception:return False  # noqa: BLE001 -- any doubt: the repair as before


def gl_settling_publish(selection):
    import native_switch as n
    if _gl_settle.get('wait') is None:
        try:up=float(_uptime())
        except (OSError,ValueError,TypeError):up=0.0
        _gl_settle['wait']=up
        _log('PAIR-GL-SETTLING: waiting for GL to build its route policy (own carry on) at %d s'%int(up))
    n.publish({'state':'BLOCKED','reason':GL_SETTLING_CODE,'blockers':[GL_SETTLING_CODE],'source':selection['source']['id'],
               'target':selection['target']['id'],'mode':'continuous-pair','proof_scope':MODE,'readiness_verified':False,
               'kernel_policy_verified':False})
    return True


def gl_rebuild_once(backend):
    """alpha12-18: the no-switch stock rebuild while GL-SETTLING, once per boot (marker before the write). True when rebuilt.
    Never raises. Lua: pair.gl_rebuild_once."""
    import native_switch as n
    from agent import RUNTIME,read_json,atomic_json
    unrouted=getattr(backend,'boot_kernel_unrouted',None);rebuild=getattr(backend,'boot_rebuild',None)
    if not callable(unrouted) or not callable(rebuild):return False
    try:
        boot=carry_boot_id()
        try:row=read_json(RUNTIME/GL_REBUILD_FILE,None)
        except (OSError,ValueError):row=None
        if isinstance(row,dict) and row.get('boot_id')==boot:return False
        if unrouted() is not True:return False
        up=float(_uptime())
        atomic_json(RUNTIME/GL_REBUILD_FILE,{'boot_id':boot,'at':up})
    except Exception:return False  # noqa: BLE001 -- no marker, no rebuild
    try:rebuild()
    except (n.Refused,OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError) as error:
        _log('PAIR-GL-REBUILD-FAILED: %s'%(error.args[0] if error.args else type(error).__name__))
        return False
    _log('PAIR-GL-REBUILT: stock route policy rebuilt without a switch (own carry on) at %d s'%int(up))
    return True


# a12-49 (9561, MT3000 plug P2.3 alpha12-46 17.11.2026): a RUNNING session was BLOCKED KERNEL-POLICY-UNVERIFIED for 900 s and no log
# said which check failed (the attestation's site was published nowhere). The session pass now logs the site of a non-repairable
# refusal once per change (process memory), e.g. 'route-policy', 'hook', 'rules-source-prior:5000'. Log only. Lua: pair.kernel_site_log.
_kernel_site=[None]


def kernel_site_log(kernel):
    """One log line per new site of a non-repairable KERNEL-POLICY-UNVERIFIED (never raises)."""
    try:
        site=str(kernel.get('site') or '?')[:80] if isinstance(kernel,dict) else '?'
        if site==_kernel_site[0]:return False
        _kernel_site[0]=site
        _log('PAIR-KERNEL-UNVERIFIED: site %s (not repairable)'%site)
        return True
    except Exception:return False  # noqa: BLE001


def cleanup_kernel_refused(backend):
    """a12-50 (9561 class on -49, plug nt10-plugp23755: 33 cleanup passes refused KERNEL-POLICY-UNVERIFIED, no site line, no rebuild):
    a cleanup rollback refused KERNEL-POLICY-UNVERIFIED names its failing check once (kernel_site_log of a fresh attestation, read-only)
    and takes the paced, bounded no-switch stock rebuild (skeleton_rebuild 'cleanup': unrouted kernel only, one budget per boot).
    Both branches of the cleanup (held journal, closed journal). Never raises. Lua: pair.cleanup_kernel_refused."""
    try:kernel_site_log(backend.attest_policy())
    except Exception:pass  # noqa: BLE001
    return skeleton_rebuild(backend,'cleanup')


# a12-51 (stand -45 17.11.2026: an hour HELD-ON-RESERVE, pair STOPPING/HELD KERNEL-POLICY-UNVERIFIED, the old prerm refused every
# upgrade LIFECYCLE-STOP-AUTO-FIRST): the age of the stuck hold on flash for the package guard (lifecycle_guard.stuck_held lets an
# upgrade through after STUCK_HELD_AGE s). PERSIST/pair-stuck-held.json {tx, code, boot_id, up0, last_up, prior} (whole seconds of
# /proc/uptime): a new journal or code starts afresh, a new boot adds the previous boot's marked span to prior, the same boot moves
# last_up - at most once per STUCK_MARK_EVERY s (paced by the file itself, so a one-shot process never writes more often).
# Removed when the journal leaves the hold (another phase or tx: stuck_sync; a finished cleanup: stuck_clear). No journal field,
# no phase, no counter of the journal. Never raises. Lua: pair.stuck_mark / pair.stuck_sync / pair.stuck_clear / pair.stuck_next.
STUCK_FILE='pair-stuck-held.json'
STUCK_CODE='KERNEL-POLICY-UNVERIFIED'
STUCK_MARK_EVERY=60
STUCK_PHASES=('HELD-ON-RESERVE','COMMITTED')  # Nano X2: a COMMITTED journal's cleanup rollback is the same finish_committed
STUCK_KEYS=('tx','code','boot_id','up0','last_up','prior')


def _stuck_valid(row):
    return (isinstance(row,dict) and set(row)==set(STUCK_KEYS) and all(isinstance(row[k],str) and row[k] for k in ('tx','code','boot_id'))
            and all(type(row[k]) is int and row[k]>=0 for k in ('up0','last_up','prior')) and row['up0']<=row['last_up'])


def stuck_next(row,tx,code,boot,up):
    """The record to write after a refusal of journal tx with code at uptime up (whole seconds) in boot, or None (paced: nothing to
    write). Pure; tests/stuck_held_cases.json runs the same cases through the Lua twin."""
    fresh={'tx':tx,'code':code,'boot_id':boot,'up0':up,'last_up':up,'prior':0}
    if not _stuck_valid(row) or row['tx']!=tx or row['code']!=code:return fresh
    if row['boot_id']!=boot:
        return dict(row,boot_id=boot,up0=up,last_up=up,prior=row['prior']+row['last_up']-row['up0'])
    if up<row['last_up']:return fresh  # the same boot never runs back: a doubtful record starts afresh
    if up-row['last_up']<STUCK_MARK_EVERY:return None
    return dict(row,last_up=up)


def stuck_mark(journal,code):
    """a12-51: note the stuck hold of a HELD-ON-RESERVE journal refused KERNEL-POLICY-UNVERIFIED. True when written."""
    try:
        if code!=STUCK_CODE or not isinstance(journal,dict) or journal.get('phase') not in STUCK_PHASES:return False
        tx=journal.get('tx')
        if not isinstance(tx,str) or not tx:return False
        up,boot=boot_clock()
        if up is None:return False
        from agent import PERSIST,atomic_json,read_json
        path=PERSIST/STUCK_FILE
        try:row=read_json(path,None)
        except (OSError,ValueError):row=None
        value=stuck_next(row,tx,code,boot,int(up))
        if value is None:return False
        atomic_json(path,value)
        if not _stuck_valid(row) or row.get('tx')!=tx or row.get('boot_id')!=boot:
            _log('PAIR-STUCK-HELD: %s journal refused %s, stuck %d s marked'%(journal['phase'],code,value['prior']+value['last_up']-value['up0']))
        return True
    except Exception:return False  # noqa: BLE001


def stuck_wait_next(row,journal,kpu,boot,up):
    """a12-71 (stand -69 -> -70 22.11.2026, the internal design notes): the record to write on a cleanup pass that
    only WAITS (PAIR-CLEANUP-WAIT, finish_committed not reached, so no refusal to mark): the mark of stuck_next when this very pass
    observed KERNEL-POLICY-UNVERIFIED (kpu True) on a held journal, else None. A healthy hold of the owner (no KPU) never marks.
    Pure; tests/stuck_held_cases.json (wait_cases) runs the same cases through the Lua twin."""
    if kpu is not True or not isinstance(journal,dict) or journal.get('phase') not in STUCK_PHASES:return None
    tx=journal.get('tx')
    if not isinstance(tx,str) or not tx:return None
    return stuck_next(row,tx,STUCK_CODE,boot,up)


def kpu_observed(backend):
    """a12-71: this pass's read-only attestation names KERNEL-POLICY-UNVERIFIED (never raises). Lua: pair.kpu_observed."""
    try:
        proof=backend.attest_policy()
        return isinstance(proof,dict) and proof.get('verified') is False and proof.get('code')==STUCK_CODE
    except Exception:return False  # noqa: BLE001


def stuck_wait_mark(backend,journal):
    """a12-71: the mark of a waiting cleanup pass (stuck_wait_next). The attestation is read only when a write is due (the file
    paces it: one per STUCK_MARK_EVERY s), so a healthy hold costs one file read per pass. True when written. Never raises."""
    try:
        if not isinstance(journal,dict) or journal.get('phase') not in STUCK_PHASES:return False
        up,boot=boot_clock()
        if up is None:return False
        from agent import PERSIST,read_json
        try:row=read_json(PERSIST/STUCK_FILE,None)
        except (OSError,ValueError):row=None
        if stuck_wait_next(row,journal,True,boot,int(up)) is None or not kpu_observed(backend):return False
        return stuck_mark(journal,STUCK_CODE)
    except Exception:return False  # noqa: BLE001


def stuck_clear():
    """a12-51: the hold ended (the journal finished or closed): the record goes. True when one was removed."""
    try:
        from agent import PERSIST
        (PERSIST/STUCK_FILE).unlink()
        return True
    except Exception:return False  # noqa: BLE001


def stuck_sync(journal):
    """a12-51: a record of another journal (closed, another phase or tx) is removed. True when one was removed."""
    try:
        from agent import PERSIST,read_json
        path=PERSIST/STUCK_FILE
        if not os.path.lexists(str(path)):return False
        try:row=read_json(path,None)
        except (OSError,ValueError):row=None
        if (isinstance(journal,dict) and journal.get('phase') in STUCK_PHASES and _stuck_valid(row)
                and row['tx']==journal.get('tx')):return False
        return stuck_clear()
    except Exception:return False  # noqa: BLE001


# a12-49 (9561, MT3000 plug P2.3 alpha12-46 17.11.2026; exp2 17.11 on alpha12-45): GL's firewall reload/restart can leave its
# route-policy SKELETON (kernel_policy.gl_skeleton: no TUNNEL chain, no LAN mark, the LAN blackholed by GL's rule 9920 or carried
# by our own carry). GL rebuilds it only at its next vpn-client boot/reload; the session stayed BLOCKED KERNEL-POLICY-UNVERIFIED
# 900 s until a reboot. A RUNNING session pass whose fresh attestation names the skeleton (attest_policy 'gl_skeleton': the
# pair's ip rules intact, diagnostic without blockers, so no GL worker - fw3, rtp2.sh, gl_block_wan_access_exit - is running)
# runs the no-switch stock rebuild of the boot handover (backend.boot_rebuild: recovery_prefix + apply = rtp2.sh), the same
# write as alpha12-18's gl_rebuild_once: no guard change, no ledger charge, no journal write, no order change. Only after the
# skeleton was seen for SKELETON_SETTLE s (GL's own rebuild first), at most every SKELETON_REBUILD_EVERY s, at most
# SKELETON_REBUILD_TRIES times per boot, and only on an unrouted kernel with the vendor lock free (boot_kernel_unrouted).
# Process memory only. A stuck GL firewall (VENDOR-WORKER-BUSY) is never rebuilt over. Lua: pair.skeleton_rebuild.
SKELETON_SETTLE=20
SKELETON_REBUILD_EVERY=60
SKELETON_REBUILD_TRIES=3
_skeleton={}  # boot, first (uptime the skeleton was first seen), last (uptime of the last try), tries


def skeleton_rebuild(backend,why='session'):
    """a12-49: the paced stock rebuild of GL's skeleton (why 'session') or of the unrouted kernel under a held journal's refused
    rollback (why 'cleanup', pair cleanup). One budget per boot for both. True when rebuilt now. Never raises."""
    import native_switch as n
    unrouted=getattr(backend,'boot_kernel_unrouted',None);rebuild=getattr(backend,'boot_rebuild',None)
    if not callable(unrouted) or not callable(rebuild):return False
    try:
        up=float(_uptime());boot=carry_boot_id()
        if not math.isfinite(up):return False
        if _skeleton.get('boot')!=boot:
            _skeleton.clear();_skeleton.update(boot=boot,tries=0)
        if type(_skeleton.get('first')) not in (int,float):_skeleton['first']=up
        if up-_skeleton['first']<SKELETON_SETTLE:return False
        last=_skeleton.get('last')
        if _skeleton['tries']>=SKELETON_REBUILD_TRIES or (type(last) in (int,float) and 0<=up-last<SKELETON_REBUILD_EVERY):return False
        if unrouted() is not True:return False
        _skeleton.update(last=up,tries=_skeleton['tries']+1)
        tries=_skeleton['tries']
    except Exception:return False  # noqa: BLE001 -- no try
    try:rebuild()
    except (n.Refused,OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError) as error:
        _log('PAIR-GL-SKELETON-REBUILD-FAILED: %s (%s, try %d of %d)'%(error.args[0] if error.args else type(error).__name__,why,tries,SKELETON_REBUILD_TRIES))
        return False
    _log('PAIR-GL-SKELETON-REBUILT: stock route policy rebuilt without a switch at %d s (%s, try %d of %d)'%(int(up),why,tries,SKELETON_REBUILD_TRIES))
    return True


def reapply_missing_policy(backend,state,settings,revision,journal,observed=None,fresh=False):
    """A valid ON intent may repair absent compiled rules, without changing policy order."""
    if state.get('policy_roles') is None:return False
    import native_switch as n
    requested=intent()
    if requested.get('mode')!='on' or requested.get('revision')!=revision or requested.get('id')!=state.get('id'):
        raise n.Refused('CLIENT-STOP')
    from pair_policy import proof,role,state_order_matches
    from recovery_settings import normalized
    from agent import PERSIST,read_json
    reattest=not fresh and held_reattest_due(state,journal)  # alpha12-17: a fresh view for a HELD session in the boot window
    if reattest:fresh=True
    blockers,selection=backend.diagnostic() if fresh else idle_diagnostic(backend)
    reused=not fresh and view_reused(backend)
    if blockers==['RESERVE-NOT-CONNECTED'] and journal.get('phase') in ('COMMITTED','HELD-ON-RESERVE'):
        # T3 (trace conformance 04.11.2026): the traffic is on a reserve whose client is gone. This blocker used to end the
        # pass here, before the committed decision: no return while the primary was healthy, until the reserve came back.
        # Nothing to repair without a selection; the outside-change check stays and the decision below goes on.
        if not state_order_matches(state,journal,backend.order()):raise ValueError('PAIR-EXTERNAL-POLICY-CHANGE')
        return False
    committed_gap=journal.get('phase') in ('COMMITTED','HELD-ON-RESERVE')
    # a12-71 pairret: the idle session too (stand 71e: PAIR-GAP-BROKEN was logged for a failure episode and the pass still ended BLOCKED - the
    # idle diagnostic of tick() blocked it again; and 7 minutes of QUIET-UNVERIFIED never ended). Bounded: gap_starve s, then the pass decides
    if blockers and gap_broken(settings,journal,blockers,episode=not committed_gap and server_first_tried()):
        # a12-71 (E3, stand 22.11 A1-2: 6 minutes OBSERVING "on the kernel proof" while the reserve carried nothing): waiting blockers
        # (the VERIFY-GAP family: VENDOR-WORKER-BUSY, PROFILE-IDENTITY-CHANGED, ...) end where the live traffic verdict says the carrying
        # reserve is dead, or after GAP_STARVE_SECONDS in all; the committed decision below goes on (like RESERVE-NOT-CONNECTED above)
        if committed_gap and not state_order_matches(state,journal,backend.order()):raise ValueError('PAIR-EXTERNAL-POLICY-CHANGE')
        return False
    if not blockers:GAP_STARVE.clear()
    if blockers or not selection:
        if verify_gap_publish(state,blockers,backend):return True  # a short wait right after a confirmed pass
        identity=state['policy_roles']
        value={'state':'BLOCKED','mode':'continuous-pair','proof_scope':MODE,'source':identity['source_id'],'target':identity['target_id'],
               'blockers':blockers or ['PAIR-POLICY-UNVERIFIED'],'readiness_verified':False,'kernel_policy_verified':False}
        n.publish(busy_fields(backend,blockers,value))
        return True
    if 'selected_policy' not in state:
        # A Start does not begin with an unaccepted key on the carrying channel (begin; here: a key seen while it ran, which waits
        # for the owner's word); a key on the other channel changes nothing. A session that already proved its route goes on
        # working, only a move onto that channel is refused (native_switch.key_unaccepted).
        pinned=n.carrying_unaccepted(backend,selection)
        if pinned:
            n.publish({'state':'BLOCKED','mode':'continuous-pair','proof_scope':MODE,'source':selection['source']['id'],'target':selection['target']['id'],
                       'blockers':[pinned],'readiness_verified':False,'kernel_policy_verified':False})
            return True
    if proof(selection)!=state['policy_roles'] or not state_order_matches(state,journal,backend.order()):
        # a12-5 (power-cut simulator, class reserve_renumbered): GL renumbered the reserve profile AFTER the boot handover, while
        # the session runs on it (COMMITTED BOOT-RESERVE-ADOPTED): the live proof names the new id, the session the vanished one,
        # and the session was HELD PAIR-EXTERNAL-POLICY-CHANGE on the reserve for good (no return to a healthy primary). The
        # same identity rules as the boot cleanup (reserve_renumbered: protocol, interface, vendor tunnel id, rule, primary;
        # under the control lock, the journal unchanged otherwise) rebind it; the pass ends and the next one goes on with it.
        # Anything else is the outside change it always was. Lua: pair.reapply_missing_policy.
        if journal.get('phase') in ('COMMITTED','HELD-ON-RESERVE') and _running_rebind(backend,state,journal):return True
        raise ValueError('PAIR-EXTERNAL-POLICY-CHANGE')
    kernel=backend.attest_policy(selection)
    kernel=kpu_tolerate(backend,selection,kernel)  # a12-48 H11 (lab.kpu_retry, default 0: as before)
    if kernel.get('verified') is True:
        _skeleton.pop('first',None)  # a12-49: a later skeleton waits its own settle time
        remember_selected(state,kernel)
        if _gl_settle.get('wait') is not None and not _gl_settle.get('done'):
            _gl_settle['done']=True
            try:_log('PAIR-GL-SETTLED: GL route policy verified at %d s'%int(_uptime()))
            except (OSError,ValueError,TypeError):pass
        if reattest and state.get('phase')=='HELD':
            resume_running(state)  # alpha12-17: one flash write, nothing else
            _log('PAIR-HELD-REATTESTED: kernel policy verified (%s) at %d s uptime'%(kernel.get('role'),int(_held_reattest[0])))
        # LAN DNS follows the verified active channel: repairs drift after a GL rebuild of dns_mark (fw3/vpn-client
        # reload, boot). Observation-grade: never fails the pass.
        follow=getattr(backend,'dns_mark_follow',None)
        if kernel.get('role') in ('source','target') and follow is not None:
            try:follow()
            except Exception:pass
        repair=getattr(backend,'guard_repair',None)  # a12-57 W3: a VPN-only guard of ours always allows the verified active profile
        if kernel.get('role') in ('source','target') and repair is not None:
            try:repair()
            except Exception:pass
        traffic_proof(backend,state,selection,kernel)  # owner decision 10.11.2026: RESUMED only with traffic
        if observed is not None:observed.update(selection=selection,kernel=kernel)
        return False
    # an unproven policy is decided on a fresh view only: the repair below writes, and the blockers of the pass must be the
    # ones a fresh diagnostic sees (the same pass again, without the idle view)
    if kernel.get('repairable_missing') is True and gl_settle_wait(journal):
        # alpha12-17 GL settle: GL builds its own graph after the boot; the own carry keeps the LAN on the VPN meanwhile
        if reused and fresh_paced():return reapply_missing_policy(backend,state,settings,revision,journal,observed,True)
        gl_rebuild_once(backend)  # alpha12-18: GL never builds it alone; once per boot, no switch
        return gl_settling_publish(selection)
    if reused:return reapply_missing_policy(backend,state,settings,revision,journal,observed,True)
    if kernel.get('repairable_missing') is not True:
        # a12-49 (9561): GL's skeleton (no route chain, no LAN mark) gets the paced stock rebuild of the committed order
        if kernel.get('gl_skeleton') is True and skeleton_rebuild(backend):return gl_settling_publish(selection)
        kernel_site_log(kernel)  # a12-49: the failing check of a held KERNEL-POLICY-UNVERIFIED is in the log
        n.publish({'state':'BLOCKED','reason':'KERNEL-POLICY-UNVERIFIED','blockers':['KERNEL-POLICY-UNVERIFIED'],
                   'source':selection['source']['id'],'target':selection['target']['id'],'mode':'continuous-pair','proof_scope':MODE})
        return True
    destination=role(state['policy_roles'],selection['order'])
    # Never rebuild the policy towards a source the vendor keeps rebuilding: the decision below leaves it.
    if destination=='source' and source_unstable(selection):return False
    if state.get('manual_hold') not in (None,destination):raise n.Refused('PAIR-MANUAL-HOLD-UNVERIFIED')
    recovery=normalized(settings);now=time.time()
    ledger_row=read_json(PERSIST/'pair-auto-budget.json',{'events':[]})
    events,allowed=budget(effective_events(ledger_row,now),now,recovery['attempt_window']*60,recovery['attempt_limit'])
    if not allowed or events and now-events[-1]<max(recovery['cooldown'],recovery['min_dwell']):
        n.publish({'state':'BLOCKED','reason':'KERNEL-POLICY-UNVERIFIED','blockers':['KERNEL-POLICY-UNVERIFIED','PAIR-RATE-LIMIT'],
                   'source':selection['source']['id'],'target':selection['target']['id'],'mode':'continuous-pair','proof_scope':MODE})
        return True
    # a12-72c E12: a refunded repair (REAPPLY_REFUND_CODES) leaves no charge, so its retry is paced by the aborts' own backoff (5..60 s)
    if retry_wait(ledger_row.get('aborted') if isinstance(ledger_row,dict) else None,events,now,recovery)>0:
        n.publish({'state':'BLOCKED','reason':'KERNEL-POLICY-UNVERIFIED','blockers':['KERNEL-POLICY-UNVERIFIED'],
                   'source':selection['source']['id'],'target':selection['target']['id'],'mode':'continuous-pair','proof_scope':MODE})
        return True
    until=configure_lease(state,backend)
    charged_at=[]
    def charge_dispatched():
        require_running(revision);stamp=time.time()
        fresh_ledger=read_json(PERSIST/'pair-auto-budget.json',{'events':[]})
        charged,permitted=budget(effective_events(fresh_ledger,stamp),stamp,recovery['attempt_window']*60,recovery['attempt_limit'])
        if not permitted or charged and stamp-charged[-1]<max(recovery['cooldown'],recovery['min_dwell']):raise n.Refused('PAIR-RATE-LIMIT')
        # Nano (twin of pair.charge_attempt): an abort that landed after the gate above still waits out its backoff
        if retry_wait(fresh_ledger.get('aborted') if isinstance(fresh_ledger,dict) else None,charged,stamp,recovery)>0:raise n.Refused('PAIR-RATE-LIMIT')
        ledger_charge(charged,stamp);charged_at.append(stamp)
    require_running(revision)
    try:
        n.attempt(backend,selection,until,False,control_revision=revision,pair_destination=destination,
                  pair_session_order=state['order'],pair_reapply=True,on_dispatch=charge_dispatched)
    except n.Refused as error:
        # a12-72c E12: a repair the child refused before it wrote anything (no rtp2.sh, no kernel write) is not charged
        if charged_at:
            try:
                if refund_abort(charged_at[0],str(error),REAPPLY_REFUND_CODES):
                    _log('PAIR-REPAIR-REFUNDED: the repair of the missing route policy was refused before any write (%s); the attempt is not counted towards PAIR-RATE-LIMIT VPN-PAIR-153 (005-001-153)'%CODE_TAG.get(str(error),str(error)))
            except (OSError,ValueError,KeyError,TypeError,AttributeError):pass  # unproven: the charge stays
        raise
    # Success was kernel-attested inside the child and again before COMMITTED.
    resume_running(state)
    return True


def kpu_tolerate(backend,selection,kernel,sleep=None):
    """a12-48 H11 (stand switch lab.kpu_retry s, default 0 = as before): an unverified kernel policy that is not wholly missing is
    attested again every second for up to lab.kpu_retry s before the pass publishes BLOCKED KERNEL-POLICY-UNVERIFIED. The pass waits
    meanwhile (read-only). -> the last attestation. Never raises. Lua: pair.kpu_tolerate."""
    try:
        limit=_lab('kpu_retry',0)
        if type(limit) is not int or limit<=0 or not isinstance(kernel,dict):return kernel
        if kernel.get('verified') is True or kernel.get('repairable_missing') is True:return kernel
        nap=sleep or time.sleep
        start=time.monotonic();tries=0
        while tries<limit and time.monotonic()-start<limit:
            nap(1);tries+=1
            again=backend.attest_policy(selection)
            if not isinstance(again,dict):break
            kernel=again
            if kernel.get('verified') is True:
                _lab_action('kpu_retry','kernel policy verified after %d s (%d attestations)'%(int(time.monotonic()-start),tries+1))
                return kernel
            if kernel.get('repairable_missing') is True:break
        _lab_action('kpu_retry','still KERNEL-POLICY-UNVERIFIED after %d s (%d attestations, %s)'%(int(time.monotonic()-start),tries+1,
                    kernel.get('code') or '-'),60)
        return kernel
    except Exception:return kernel  # noqa: BLE001


def storage_error(error):
    import errno
    return isinstance(error, OSError) and error.errno in (errno.ENOSPC, errno.EROFS, errno.EIO, errno.EDQUOT)


def publish_failure(error):
    """Expected recovery conflicts are observable states, never daemon exits."""
    import native_switch as n
    code = str(error) if isinstance(error, (str, n.Refused, ValueError)) and n.re.fullmatch('[A-Z][A-Z0-9_-]{0,95}', str(error)) else 'PAIR-SYSTEM-001'
    if storage_error(error):code = STORAGE_CODE  # F-155-4/F-155-1: flash full or read-only is named (Lua: durable write errors)
    # alpha12-17: the failing attest check (kernel_policy.Unverified.site) is kept with the HELD record (recovery_site)
    site = None
    if code == HELD_REATTEST_CODE:
        raw = getattr(error, 'site', None)
        if isinstance(raw, str) and re.fullmatch(r'[A-Za-z0-9:_@.+-]{1,96}', raw):site = raw
    outside = None
    try:
        # K11 (formal model 03.11.2026): read and write under the control lock. The owner's Start hands a session HELD
        # by an outside change over under this lock (release_session: STOPPED); a HELD written from an older read
        # would undo that hand-over (the Start then refused PAIR-RECOVERY-REQUIRED). Lua: pair.publish_failure.
        from auto_control import control_lock
        with control_lock():
            pending = read_state()
            # review 04.11.2026 (finding 3): an unchanged HELD record is not written again on every pass
            if (pending and pending['phase'] not in TERMINAL
                    and (pending['phase'], pending.get('recovery_error'), pending.get('recovery_site')) != ('HELD', code, site)):
                pending.update(phase='HELD', recovery_error=code)
                if site is None:pending.pop('recovery_site', None)
                else:pending['recovery_site'] = site
                save(pending)
            # owner decision 07.11.2026: a hold decided by readopt_class is named with its class (never a value)
            if (pending and pending.get('phase') == 'HELD' and isinstance(pending.get('outside_change'), dict)
                    and pending['outside_change'].get('trigger') == code):
                outside = pending['outside_change']
    except (OSError, ValueError, KeyError, TypeError):
        pass  # Never overwrite an unreadable ownership record.
    value = {'state': 'BLOCKED', 'mode': 'continuous-pair', 'proof_scope': MODE,
             'original_restored': False, 'blockers': [code]}
    if outside is not None:
        value.update(reason=HOLD_CODE, outside_change=outside)
    try:
        n.publish(value)
    except n.Refused:
        # A damaged history must not hide the live recovery error.
        from agent import atomic_json
        atomic_json(n.STATE, dict(value, time=time.time(), history_error='HISTORY-001'))


# a12-72c E12 (stand -72, 23.11.2026 23:04-23:21, the internal design notes): after a reboot the pair session could not repair the
# missing GL route-policy graph. The repair is a transaction that dispatches the stock rtp2.sh, and the child refuses a dispatch the
# journal's monotonic deadline cannot finish (remaining < RTP_DISPATCH_RESERVE + lane_extra, native_switch.child write_command). With three
# lane tunnels above the pair lane_extra is 100 s (lane_budget(3)), so the reserve is 75+100 = 175 s - but the lease was a fixed 180 s and
# the deadline is min(lease, 120 + lane_extra): the child had 172.8 s left after ~4.7 s of its own checks and refused TRANSACTION-EXPIRED
# before writing anything, three times in 2 minutes; each dispatch was charged, the third made PAIR-RATE-LIMIT (>5 min BLOCKED
# KERNEL-POLICY-UNVERIFIED). The lease now grows with the lane budget of the backend (LEASE_SECONDS + lane_extra, at most
# LANE_EXTRA_MAX more). Lua: pair.configure_lease / pair.LEASE_SECONDS.
LEASE_SECONDS=180


def lease_seconds(backend=None):
    """The lease length (s): LEASE_SECONDS plus the lane tunnels' extra transaction seconds of the backend (0 without a lane view)."""
    import native_switch as n
    try:extra=n.budget_of(backend)[3] if backend is not None else 0
    except Exception:extra=0  # noqa: BLE001  (no lane view: the plain pair number)
    return LEASE_SECONDS+(max(0,min(extra,n.LANE_EXTRA_MAX)) if type(extra) in (int,float) and math.isfinite(extra) else 0)  # Nano: NaN is no lane view


def configure_lease(state,backend=None):
    """A fresh bounded transaction lease, not an expiring controller session."""
    import native_switch as n
    from agent import RUNTIME
    require_running(state['revision'])
    until = time.time() + lease_seconds(backend)
    with tempfile.TemporaryDirectory(prefix='pair-lease-', dir=str(RUNTIME)) as stage:
        script = ("local c=require('uci').cursor('/etc/config',%s);"
                  "c:set('homensai_vpn','main','native_proof_scope','router-probed-ipv4');"
                  "c:set('homensai_vpn','main','native_trial',%s);"
                  "c:set('homensai_vpn','main','native_until',%s);"
                  "assert(c:save('homensai_vpn'));assert(c:commit('homensai_vpn'))") % (
                      json.dumps(stage), json.dumps(state['id']), json.dumps(str(until)))
        path = Path(stage) / 'lease.lua'
        path.write_text(script, encoding='utf8')
        n.forward_dispatch(['lua', str(path)], state['revision'], timeout=8)
    return until


def tick(backend, settings, revision):
    import native_switch as n
    from agent import RUNTIME, PERSIST, read_json
    from recovery_settings import normalized, return_rule, priority_role, returns_primary, rescue_settings, PRIORITY_LIMIT
    from failover_plan import streak
    from channel_model import channel_failed, heartbeat_k, leave_rule, plane_on, return_ready, name as failure_model
    from failure_diagnosis import diagnose
    request_row={}
    try:
        request_row = intent()
        state = read_state()
        running = request_row.get('mode') == 'on' and request_row.get('revision') == revision
        lane_account_settle(settings,running)  # a12-70 Fable F-M1: a held lane never outlives the session, the option or its pause
        if not running and state.get('storage_error') == STORAGE_CODE:
            # F-155-4: an ending record kept in RAM goes back to flash once it is writable (save() removes the RAM copy)
            try:save(state)
            except OSError:pass
        if not running and has_handover(state):
            # the journal stays as the old session left it until the Start: nothing else may finish it meanwhile
            if handover_valid(state['handover']):return True  # HOR-1a: the resume's Start may come for the whole resume window
            # review a12-3 v033: expired while the resume still presses Start: a later pass may hand over again
            release_handover(state,retry=handover_pending(state['handover'].get('tx'))[0])
            return True
        if not running and has_kept(state):
            if kept_valid(state,state.get('kept_tx')):return False  # the boot (or restart) resume's Start is still coming
            release_kept(backend,state)
            n.publish(stopped_status(state,True))
            return True
        relevant = running or state and state['phase'] not in TERMINAL
        if not relevant:
            if not running and state:_orphan_guard_safe(backend,state)  # review 04.11.2026 (finding 4)
            return False
        if not running:
            if state and state['phase'] not in TERMINAL:
                if not cleanup(backend, state, keep=True):
                    return True
            n.publish(stopped_status(state,not state or state['phase'] == 'STOPPED'))
            return True
        # P5 (plug-cut tests 09.11.2026, MT3000 alpha12): a Start whose begin() failed with a TRANSIENT_START code after its STARTING
        # write ended STOPPED (cleanup) while its request stays queued (on, the same id) for TRANSIENT_START_SECONDS: begin()
        # again. Before, the same id skipped begin() and the tick ran on the ended record for ever (intent on, pair STOPPED,
        # no traffic proof, boot resume RESUMED). Lua: pair.tick.
        if not state or state['id'] != request_row['id'] or state['phase'] in TERMINAL:
            if settings.get('pair_auto_mode')!=MODE:
                raise ValueError('PAIR-MODE-NOT-CONFIGURED')
            if state and state['phase'] not in TERMINAL:
                raise ValueError('PAIR-RECOVERY-REQUIRED')
            # Plan item 54: no new session while a package operation runs; the Start stays queued (a stale marker never
            # blocks: maintenance.py). Nothing was acquired or written. Lua: pair.tick.
            from auto_control import maintenance_blocker
            maintenance=maintenance_blocker()
            if maintenance:
                n.publish({'state':'ARMED','mode':'continuous-pair','proof_scope':MODE,'reason':maintenance,'blockers':[maintenance]})
                return True
            state = begin(backend, settings, request_row)
        backend.use_process_bindings(state['process_bindings'])
        if settings.get('pair_auto_mode')!=MODE:
            raise ValueError('PAIR-MODE-NOT-CONFIGURED')
        from pair_interfaces import state as state_interfaces
        rows=network()
        pending=state.get('server_change')
        if isinstance(pending,dict) and (pending.get('phase')=='APPLYING' or normalized_network(rows,state_interfaces(state))!=state['network_identity']
                                         or changed(state,configs(state_interfaces(state)))):
            # a change cut short in any phase (a crash, a rollback that raised after its uci writes): resolved before the checks
            server_resume(backend,state,revision);rows=network()
        if 'lane_change' in state:
            # lanes step 3b: a lane apply cut short in this process (the session records it before the first write)
            lane_resume(backend,state);rows=network()
        if normalized_network(rows,state_interfaces(state))!=state['network_identity']:
            raise ValueError('PAIR-EXTERNAL-NETWORK-CHANGE')
        current_configs=configs(state_interfaces(state))
        if changed(state,current_configs):
            raise ValueError('PAIR-EXTERNAL-CONFIG-CHANGE')
        journal = n.journal_read()
        status = read_json(RUNTIME / 'status.json', {})
        lane_verify_step(backend,state,status,settings)  # a12-65 (A7): a repair move checked without the lock; never takes the pass
        from pair_manual import consume as consume_manual,held_reserve
        if 'server_change' in state:
            if server_pending(backend,state,settings,revision):return True  # this session's own server change (stages 2, 3)
            journal=n.journal_read()  # a finished change may have re-bound or completed the journal
        if consume_manual(backend,state,settings,revision):return True
        if server_start(backend,state,settings,revision,journal,True):return True  # a12-65 (P7): a server change before a revive
        if revive(backend,state,revision,journal,rows):return True
        if held_reserve(backend,state,journal,settings,status):return True
        if server_start(backend,state,settings,revision,journal):return True
        if lane_start(backend,state,settings,revision,journal):return True  # lanes step 3b (option lanes '1' only)
        observed={}
        if reapply_missing_policy(backend,state,settings,revision,journal,observed):return True
        kernel=observed.get('kernel')
        from pair_policy import current_role,state_order_matches
        applied_target=(journal.get('phase') in ('COMMITTED','HELD-ON-RESERVE')
                        or journal.get('activation_reapply') is True and journal.get('phase')=='ROLLED-BACK'
                        and journal.get('trial_nonce')==state['id']
                        and journal.get('control_revision')==state['revision']==revision)
        if applied_target and current_role(journal)!='source':
            now=time.time()
            # a12-21: once per boot inside BOOT_RETURN_WINDOW the planned return waits primary_stable, not the damped hold
            damped=ledger_hold(settings,now)
            hold,boot_fast=boot_return_now(damped,settings)
            # a12-38: priority_channel - the limit of attempt_limit switches per attempt_window (committed_recovery_decision)
            room=priority_room(settings,now) if priority_role(normalized(settings)) is not None else True
            dead_reserve=reserve_dead(settings,journal,now,status.get('samples',[]))  # a12-71 (E3; Nano p71c: no WAN outage, a fresh failed probe)
            decision = n.committed_recovery_decision(backend, journal, settings, status.get('samples', []), now, status, hold=hold, priority_open=room,
                                                     **({'reserve_dead':True} if dead_reserve else {}))
            # a12-71 (E2) + ovwalk (owner 23.11.2026, golden rule; stand -71 O1): the carrying reserve (COMMITTED after an automatic switch,
            # HELD-ON-RESERVE) failed on its server - the servers of ITS channel are walked first, whether the primary is healthy (the return
            # waits) or dead too (HOLD: the decision never leaves the reserve); the other protocol only when the channel has none left
            walked,hold_reason=committed_reserve_walk(backend,state,settings,revision,journal,decision,dead_reserve is True,status,now)
            if walked:return True
            if decision['action'] == 'RESTORE-PRIMARY':
                from pair_policy import metadata
                context=metadata(journal)
                progress=dict(journal,restore_before_order=list(kernel['order']),restore_before_verified=True) if kernel else journal
                fields=n.pair_event_fields(progress,restoring=True,restore_order=context['primary_order']) if context else {}
                n.publish(dict(fields,state='RESTORING',mode='continuous-pair',proof_scope=MODE,
                               source=journal['source'],target=journal['target'],reason=decision['reason'],blockers=[]))
                fast=boot_fast and decision['reason']=='PRIMARY-STABLY-RECOVERED'  # a rescue never waited the hold
                if fast:boot_return_mark('returning','hold %s s instead of %s s'%(hold,damped))
                try:finished=n.finish_committed(backend, journal, decision['reason'])
                except n.Refused as error:
                    if fast and str(error) in ABORT_REFUND_CODES:boot_return_mark('aborted',str(error))  # not spent
                    raise
                if fast and not finished:boot_return_mark('aborted','HELD')  # nothing switched: not spent
                if finished:
                    ledger_return(time.time())  # a12-72e (E7): a failure after this return is a flap
                    if priority_role(normalized(settings)) is not None:
                        # a12-42 (journal-return-not-charged): the priority return through the journal path is charged like pair_return's
                        # (not a failover charge); never fails the finished return. Lua: pair.tick
                        try:charge_attempt(settings,revision,limited=False,failover=False)
                        except (n.Refused,OSError,ValueError):pass
                    final_kernel=backend.attest_policy() if context else None
                    if context:
                        if (final_kernel.get('verified') is not True or final_kernel.get('role')!='source'
                                or final_kernel.get('order')!=context['primary_order']):raise n.Refused('ROLLBACK-UNVERIFIED')
                        remember_selected(state,final_kernel)
                    if fast:boot_return_mark('spent')
                    resume_running(state)
                    fields=n.pair_event_fields(journal,completed=True,outcome='restored',restoring=True) if context else {}
                    n.publish(dict(fields,state='ROLLED-BACK',reason=decision['reason'],source=journal['source'],target=journal['target'],
                                   original_restored=backend.order()==(state['order'],state['policy_hash']),mode='continuous-pair',proof_scope=MODE,kernel_proof=final_kernel))
                    try:
                        from channel_model import return_done_line as _return_done_line  # a local alias of its own: `import channel_model as CM` here would make CM local for the whole function
                        _log(_return_done_line(decision['reason'],journal.get('source'),journal.get('target')))  # a12-72: code + numeric code per return (Lua: pair.tick)
                    except Exception:pass  # a log line never changes the return
                else:
                    n.publish({'state':'DEGRADED-ON-RESERVE','reason':journal.get('reason','SOURCE-NOT-VERIFIED'),
                               'source':journal['source'],'target':journal['target'],'mode':'continuous-pair',
                               'proof_scope':MODE,'original_restored':False,'blockers':[]})
                # This decision has been handled. Its kernel/order snapshot is
                # obsolete after a restore, including a refused fresh health check.
                return True
            else:
                if decision.get('rebind'):reserve_rebound(backend,revision)  # finding 7
                if decision.get('reason')=='PAIR-RATE-LIMIT':damped_note(settings,journal,hold,now)  # a12-72e (E7): why the return waits longer
                resume_running(state)
                n.publish({'state': ('OBSERVING' if journal.get('activation_reapply') else 'COMMITTED') if decision['action']=='OBSERVE' else 'DEGRADED-ON-RESERVE',
                           'source': journal['source'], 'target': journal['target'], 'mode': 'continuous-pair',
                           'proof_scope':MODE,'readiness_verified':bool(kernel and kernel.get('verified') is True),
                           'kernel_policy_verified':bool(kernel and kernel.get('verified') is True),'kernel_proof':kernel,
                           'reason':'PAIR-WATCHING' if journal.get('activation_reapply') and decision['action']=='OBSERVE' else (hold_reason or decision['reason']),'blockers':[]})
                return True
        blockers, selection = idle_diagnostic(backend)
        reused = view_reused(backend)
        if not blockers:busy_fields(backend,blockers,None)
        # a12-72e (A4): the walk of the failed carrying primary does not wait for blockers that only wait for GL (the reserve connecting, GL busy)
        if blockers and early_walk(backend,state,settings,revision,journal,status,blockers,selection,kernel):return True
        if blockers and waived_blockers(settings,journal,blockers,selection):
            # a12-71 pairret: the waiting blockers end here; a fresh diagnostic that still meets them before a write is published as the pass's
            # blockers (BLOCKED, like a blocker hidden by the idle view), never raised as PAIR-READINESS-CHANGED every tick (Nano pairret D3)
            blockers=[];reused=True
        if blockers:return publish_pass_blockers(backend,state,blockers,selection)
        if not state_order_matches(state,journal,backend.order()):
            raise ValueError('PAIR-EXTERNAL-POLICY-CHANGE')
        resume_running(state)
        now = time.time()
        recovery = normalized(settings)
        from observation_freshness import valid_for
        age = valid_for(settings)
        # An unstable source (no healthy observation for the whole bounded window, across its vendor rebuilds)
        # is the failure evidence itself: its generation-scoped streak restarts on every rebuild.
        unstable = source_unstable(selection)
        # The owner's failure model (channel_model: 'hmm' default, 'hmm-fast', or 'consecutive' = the streak).
        beat = heartbeat_row() if heartbeat_k(settings) is not None else None
        # a12-70: the monitor's data-plane row, read only with the owner's option dataplane_verdict (channel_model.plane_failed)
        plane = plane_row() if plane_on(settings) else None
        rule = 'unstable' if unstable else leave_rule(status.get('samples', []), selection['source']['id'], recovery['failures'], now, age, settings, selection['source'], selection['target']['id'], beat, plane)
        if rule == 'dataplane':plane_log(selection, plane)
        failed = rule is not None
        healthy = streak(status.get('samples', []), selection['target']['id'], recovery['successes'], now, age, True, selection['target'])
        diagnosis = diagnose(status, selection['source']['id'], now, settings)
        if unstable and diagnosis.get('suppress_switch'):diagnosis = dict(diagnosis, suppress_switch=False)
        ledger = read_json(PERSIST / 'pair-auto-budget.json', {'events': []})
        events, _ = budget(effective_events(ledger, now), now, recovery['attempt_window']*60, recovery['attempt_limit'])
        dwell = not events or now - events[-1] >= max(recovery['cooldown'], recovery['min_dwell'])
        # a failover the vendor aborted is retried after its short backoff (retry_wait), not after the cooldown
        retry_ready = retry_wait(ledger.get('aborted'), events, now, recovery) <= 0
        # The one return rule (recovery_settings.return_rule, Lua pair.return_rule): a healthy reserve is left only
        # after the damped stable window AND, in the HMM modes, channel_model.return_ready; a reserve that failed itself
        # after the rescue stability min(primary_stable, rescue_stable) without the model gate; otherwise primary_stable.
        on_reserve = bool(kernel and kernel.get('role')=='target' and not state.get('manual_hold')
                          and now-state.get('selected_policy',{}).get('since',now)>=recovery['min_dwell'] and dwell)
        # Owner decision 07.11.2026 (F-80), the path without an open journal (traffic on the reserve per selected_policy
        # after a boot or an accepted manual selection): hold_reserve means "do not return from a WORKING reserve". A
        # reserve the detector calls failed is probed once per RESCUE_PROBE_INTERVAL s of one failure episode (BH-06:
        # rescue_health, backend.health); only a FRESH NEGATIVE probe opens the rescue
        # rule (rescue_stable, no model gate, RESERVE-FAILED-PRIMARY-VERIFIED) through the same attempt, guards and
        # cooldown as the planned return; an unknown probe holds (RESERVE-HEALTH-UNKNOWN), an alive probe observes.
        # Twin: native_switch.committed_recovery_decision (journal path), Lua pair.lua tick.
        # a12-38 priority_channel (owner 16.11.2026 09:35): the owner's channel is taken as soon as it is healthy (return_rule
        # 'priority': rescue_stable s, primary_successes probes, no damping hold, no model gate), also from a working channel, at most
        # attempt_limit switches per attempt_window (priority_room; then the pause PRIORITY_LIMIT). Leaving a failed channel never
        # waits for the limit; min_dwell, the cooldown, the guards, the vendor queue and the kernel proof stay as for every switch.
        priority=priority_role(recovery)
        room=priority_room(settings,now) if priority is not None else True
        planned_return=recovery['return_policy']=='healthy_primary' or priority=='source' and room
        reserve_health, held = None, None
        if on_reserve and not planned_return and not healthy and channel_failed(status.get('samples', []), selection['target']['id'], recovery['failures'], now, age, settings, selection['target']):
            reserve_health = rescue_health(backend, state, selection['target']['id'])
            if reserve_health is False: held = 'RESERVE-FAILED'
            elif reserve_health is None: held = 'RESERVE-HEALTH-UNKNOWN'
        else:
            RESCUE_PROBE.clear()  # BH-06: the failure episode ended, the next one probes at once
        returning = on_reserve and (planned_return or reserve_health is False)
        if returning and reserve_health is False and not planned_return:
            # a12-71 (E2): the carrying reserve failed on one server - its server is changed first, the rescue return waits
            if server_first_guarded(diagnosis.get('suppress_switch'),backend,state,settings,revision,journal,selection['target']['id'],server_interfaces(state,settings)[1],now):return True
        elif reserve_health is not False:server_first_reset(server_interfaces(state,settings)[1])
        ready_settings, model_gate, boot_fast = settings, False, False
        if returning:
            reserve = ('planned' if healthy else 'failed' if reserve_health is False or channel_failed(status.get('samples', []), selection['target']['id'], recovery['failures'], now, age, settings, selection['target'])
                       else 'unknown')
            if priority=='source' and reserve!='failed':reserve='priority'  # a12-38
            hold = damped = None
            if reserve=='planned':
                # a12-21: once per boot inside BOOT_RETURN_WINDOW the planned return waits primary_stable, not the damped hold
                damped = return_hold(failover_events(events, ledger, recovery['flap_window']*60), now, recovery)
                hold, boot_fast = boot_return_now(damped, settings)
            ready_settings, model_gate = return_rule(settings, reserve, hold)
        if (returning
                and (not model_gate or return_ready(status.get('samples', []), selection['source']['id'], recovery['primary_successes'], now, age, settings, selection['source']))
                and not n.key_unaccepted(selection['source']['id'])
                and backend.recovery_ready(selection['source']['id'],ready_settings) is True):
            until=configure_lease(state,backend)
            blockers,fresh=backend.diagnostic()
            if blockers and reused:return publish_pass_blockers(backend,state,blockers,fresh)  # hidden by the idle view
            if blockers:raise ValueError('PAIR-READINESS-CHANGED')
            marked=[]
            def dispatched():
                charge_attempt(settings,revision,limited=False,failover=False)
                if boot_fast:  # the return is under way: a cut or an unknown error from here on counts it spent
                    marked.append(True);boot_return_mark('returning','hold %s s instead of %s s'%(hold,damped))
            try:
                n.attempt(backend,fresh,until,False,control_revision=revision,pair_destination='source',pair_return=True,
                          pair_session_order=state['order'],on_dispatch=dispatched,
                          pair_rescue_check=isinstance(ready_settings,dict) and ready_settings.get('rescue_return') is True)
            except n.Refused as error:
                if marked and str(error) in ABORT_REFUND_CODES:boot_return_mark('aborted',str(error))  # a vendor abort: not spent
                raise
            if marked:boot_return_mark('spent')
            ledger_return(time.time())  # a12-72e (E7): a failure after this return is a flap
            return True
        order = selection.get('order') or []
        reserve_first = (selection.get('direction', 'first') == 'first' and selection.get('source_rule') in order
                         and selection.get('target_rule') in order
                         and order.index(selection['target_rule']) < order.index(selection['source_rule']))
        if failed and healthy and reserve_first:
            # The router already sends traffic through the reserve first (its VPN priority list was
            # changed outside the app): there is nothing to switch, and Auto keeps watching.
            n.publish({'state': 'OBSERVING', 'mode': 'continuous-pair', 'readiness_verified': True,
                       'certified': False, 'proof_scope': MODE, 'external_lan_verified': False,
                       'source': selection['source']['id'], 'target': selection['target']['id'],
                       'reason':'RESERVE-ALREADY-FIRST','blockers':[],'kernel_proof':kernel,'kernel_policy_verified':bool(kernel and kernel.get('verified') is True)})
            return True
        # a12-38: priority_channel with the reserve chosen - the move from a working primary onto the healthy reserve as soon as the
        # reserve passes the short check (recovery_ready over rescue_stable s); one switch like a failover (the same attempt, guards,
        # vendor queue, kernel proof), rule 'priority' (no late recheck of the primary: it did not fail)
        on_primary = bool(kernel and kernel.get('role')=='source' and not state.get('manual_hold')
                          and now-state.get('selected_policy',{}).get('since',now)>=recovery['min_dwell'])
        priority_move = (priority=='target' and room and not failed and healthy and on_primary and dwell and retry_ready
                         and not n.key_unaccepted(selection['target']['id'])
                         and backend.recovery_ready(selection['target']['id'],rescue_settings(settings)) is True)
        if priority_move:rule,failed='priority',True
        if not failed:server_first_reset(server_interfaces(state,settings)[0])
        if (failed and rule!='priority' and isinstance(kernel,dict) and kernel.get('role')=='source' and not returning
                and server_first_guarded(diagnosis.get('suppress_switch'),backend,state,settings,revision,journal,selection['source']['id'],server_interfaces(state,settings)[0],now)):
            return True  # a12-71 (E1): the failed server of the carrying primary is changed first; the pair switch waits for it
        # Leaving a failed primary is never blocked by the attempt limit (flap damping slows the return instead).
        if failed and healthy and dwell and retry_ready and not diagnosis.get('suppress_switch'):
            pinned=n.key_unaccepted(selection['target']['id'])
            if pinned:
                # the owner's option: the reserve is not trusted, the pair stays where it is until he accepts the key
                n.publish({'state':'BLOCKED','mode':'continuous-pair','proof_scope':MODE,'reason':pinned,'blockers':[pinned],
                           'source':selection['source']['id'],'target':selection['target']['id'],'source_failures':failed,'reserve_healthy':healthy,
                           'kernel_proof':kernel,'kernel_policy_verified':bool(kernel and kernel.get('verified') is True)})
                return True
            # late-switch recheck (see late_recheck); an unstable source is left on its instability as before
            evidence=evidence_code=None
            if not unstable and rule!='priority':
                newest=newest_sample(status.get('samples',[]),selection['source']['id'],selection['source'])
                evidence=newest['time'] if newest is not None else None
                evidence_code=newest.get('code') if newest is not None else None
            decided=selection
            def late_abort(how):
                n.publish({'state': 'OBSERVING', 'mode': 'continuous-pair', 'readiness_verified': True,
                           'certified': False, 'proof_scope': MODE, 'external_lan_verified': False,
                           'source': decided['source']['id'], 'target': decided['target']['id'],
                           'vendor_identity':decided.get('vendor_identity'),'kernel_proof':kernel,
                           'kernel_policy_verified':bool(kernel and kernel.get('verified') is True),
                           'source_failures': failed, 'reserve_healthy': healthy,
                           'reason': LATE_RECHECK_CODE, 'late_recheck': how, 'blockers': []})
                return True
            if evidence is not None and same_evidence(LATE_ABORTS.get(selection['source']['id']),evidence):return late_abort('same-evidence')
            beat_run=beat.get('since') if rule=='heartbeat' and isinstance(beat,dict) else None
            if beat_run is not None and LATE_ABORTS.get(('beat',selection['source']['id']))==beat_run:return late_abort('same-run')
            parallel = recheck_begin(backend,decided,evidence_code,settings) if evidence is not None else None
            until = configure_lease(state,backend)
            blockers, selection = backend.diagnostic()
            if blockers and reused:return publish_pass_blockers(backend,state,blockers,selection)  # hidden by the idle view
            if blockers:
                raise ValueError('PAIR-READINESS-CHANGED')
            prepared = time.time()
            if evidence is not None:
                late=late_recheck(backend,decided,evidence,evidence_code,parallel)
                decision_timing(now,prepared,time.time(),rule,parallel is not None)
                if late:
                    LATE_ABORTS[decided['source']['id']]=evidence
                    if beat_run is not None:LATE_ABORTS[('beat',decided['source']['id'])]=beat_run
                    return late_abort(late[1])
            LATE_ABORTS.pop(decided['source']['id'],None);LATE_ABORTS.pop(('beat',decided['source']['id']),None)
            # the owner's hold ends only when the traffic really moves: a refuted decision leaves it (review 04.11.2026, finding 3)
            if state.get('manual_hold'):
                state.pop('manual_hold',None);save(state)
            charged=[]
            try:
                n.attempt(backend, selection, until, False,
                          probe_evidence={'source_streak_met': True, 'reserve_streak_met': True, 'failure_model': failure_model(settings), 'failure_rule': rule,
                                          'required_failures': recovery['failures'], 'required_successes': recovery['successes']},
                          control_revision=revision,pair_session_order=state['order'],on_dispatch=lambda:charged.append(charge_attempt(settings,revision,limited=False)))
            except n.Refused as error:
                # a vendor-aborted, rolled-back failover is not a switch (refund_abort); the error is still published
                if charged:
                    try:refund_abort(charged[0],str(error))
                    except (OSError,ValueError,KeyError,TypeError,AttributeError):pass  # unproven: the charge stays
                raise
        else:
            # held: the pinned reserve failed (fresh probe false, the primary not yet rescue_stable) or its probe is unknown
            n.publish({'state': 'DEGRADED-ON-RESERVE' if held else 'OBSERVING', 'mode': 'continuous-pair', 'readiness_verified': True,
                       'certified': False, 'proof_scope': MODE, 'external_lan_verified': False,
                       'source': selection['source']['id'], 'target': selection['target']['id'],
                       'vendor_identity':selection.get('vendor_identity'),'kernel_proof':kernel,
                       'kernel_policy_verified':bool(kernel and kernel.get('verified') is True),
                       'source_failures': failed, 'reserve_healthy': healthy,
                       'reason': held if held else diagnosis.get('code') if diagnosis.get('suppress_switch') else 'PAIR-RATE-LIMIT' if failed and healthy and not (dwell and retry_ready) else 'PAIR-MANUAL-HOLD-PRIMARY' if state.get('manual_hold')=='source'
                                 else PRIORITY_LIMIT if priority_paused(priority,room,on_reserve,on_primary,healthy) else 'PAIR-WATCHING',
                       'blockers': []})
    except (n.Refused, OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        try:pending = read_state()
        except (OSError, ValueError, KeyError, TypeError):pending = {}
        if (str(error) in READOPT_CODES and request_row.get('mode') == 'on'
                and (pending.get('phase') == 'RUNNING' or str(error) == pending.get('recovery_error') and retry_readopt(pending))):
            try:
                if readopt_running(pending, request_row, revision, str(error), backend):
                    return True
            except (n.Refused, OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
                pass  # Falls back to the ordinary held state below.
        if str(error)=='BOOT-RESERVE-UNVERIFIED' and request_row.get('mode')=='on':
            try:fail_request(request_row,revision,error)  # the old session is HELD again; today's path follows
            except (n.Refused, OSError, ValueError, KeyError, TypeError):pass
            publish_failure(error)
            return True
        if pending.get('phase') == 'STARTING':
            try:
                # Plug-cut test 09.11.2026: a failed programmatic Start (the boot/restart resume of the owner's Auto) releases
                # its clients by the rule of an owner Stop (Option A, release_clients: the carrying tunnel stays up); the
                # owner's own failed Start keeps the old full release. Lua: pair.tick.
                cleanup(backend, pending, keep=request_row.get('request_source')=='programmatic')
                pending=read_state()
            except (n.Refused, OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
                pending['phase'] = 'HELD'
                save(pending)
        # A failed Start before durable acquisition has no STARTING state to
        # finish. Consume its exact request; a newer Stop/Start cannot be lost.
        # A session that already ran is not switched off by one more error: it stays HELD and resumes by itself.
        if (str(error) in TRANSIENT_START and pending.get('phase') in (None,'STOPPED','FAILED') and request_row.get('mode')=='on'
                and 0<=time.time()-(request_row.get('time') or 0)<=TRANSIENT_START_SECONDS):
            # GL is still bringing tunnels up (typical right after an upgrade or reboot): keep the Start
            # queued and let the next tick rerun the full preflight. Nothing was acquired or written.
            n.publish({'state':'ARMED','mode':'continuous-pair','proof_scope':MODE,'reason':'PAIR-WAITING-VENDOR','blockers':[str(error)]})
            return True
        if (pending.get('phase') in (None,'STOPPED','FAILED') or pending.get('phase')=='HELD' and not pending.get('ran')) and request_row.get('mode')=='on':
            fail_request(request_row,revision,error)
            if has_handover(pending):
                # HOR-1a: the Start that met the handover failed (e.g. SERVER-KEY-UNACCEPTED): the old session is HELD again at
                # once and today's path decides (a proven primary returns); before, the handover waited out the boot window
                # and blocked that return. A final refusal is not retried (it would come again); a transient one (the vendor
                # still settling past TRANSIENT_START_SECONDS) re-arms the handover (review a12-3 v033). Lua: pair.tick.
                try:release_handover(pending,retry=str(error) in TRANSIENT_START)
                except (OSError,ValueError,KeyError,TypeError):pass
        # Leave unverified ownership intact. Stop is independent of this code.
        publish_failure(error)
        # K9: not running (after a recovery, or the owner's Stop): the outside-change hold keeps or releases its guard
        if not (request_row.get('mode')=='on' and request_row.get('revision')==revision):_outside_hold_safe(backend)
    return True


# ---- best server inside a channel, stages 2 and 3 (server_pick.py; SERVER-PICK-DESIGN-2026-11-02.ru.md) ----------
# MT3000 02.11.2026: a server change of the idle reserve made outside the pair (uci route_policy + network,
# ifdown/ifup) was an external change for this session - PAIR-READOPTED, a 7.1 s LAN stall on the WORKING channel,
# HELD after three in 15 min. Now this supervisor makes the change itself, inside its control lock, and re-binds its
# own session to it (network_identity, protected route_policy digest, order, policy_hash, policy_roles,
# selected_policy and the journal): no external code, no readopt. The monitor job only measures and writes the
# hand-off (server_pick.CHANGE). The record state['server_change'] (phase APPLYING -> CONNECTING -> SETTLING, role)
# keeps the pair waiting (reason SERVER-CHANGING, no switch decision) at most CONNECT_WAIT s for the tunnel to pass the
# pair's own health check (DNS + HTTPS through it), else the previous server comes back the same way; then at most
# SETTLE_WAIT s for the monitor to observe the new profile.
# Stage 2 (role 'target'): the idle reserve while the traffic is on the primary and the pair rests.
# Stage 3 (role 'source', the owner's main scenario): the failed primary while the traffic is on the reserve after a
# completed automatic switch (journal COMMITTED). The open journal is re-bound too (server_pick.rebind): the normal
# return rules (committed_recovery_decision -> finish_committed -> rollback to the context's primary_order) then bring
# the traffic back to the primary on its new server - the return reads the journal's source id, so the recovery
# streaks and the fresh return check follow the new profile id. The carrying reserve is never touched. Both tunnels
# are bound by tunnel id (plan_source_tunnel / plan_target_tunnel), never by a profile id.
# A crash or power cut inside a change (any phase, or a rollback that raised after its uci writes) leaves the record:
# server_resume() adopts the live `from`, or `to` once its check passed (`verified`); an unverified `to` is restored
# to `from` unless its tunnel carries the traffic. It runs before the boot recovery compares the journal with the
# live order (native_switch.serve / auto.recover), in the cleanup and in tick before the external-change checks;
# anything else stays an external change. The Lua twin is lua/pair.lua (same names).
SERVER_IO=None  # tests: a fake server_pick io


def _server_io():
    if SERVER_IO is not None:return SERVER_IO
    import server_pick
    from agent import RUNTIME
    return server_pick.router_io(str(RUNTIME))


def _server_enabled(settings):return isinstance(settings,dict) and settings.get('server_pick') in ('1',True)


def server_interfaces(state,settings):
    """(source interface, reserve interface, the interfaces bound by their tunnel id: plan_source_tunnel and
    plan_target_tunnel, alpha27). A tunnel chosen by its profile id would lose its binding with the new server's id."""
    from pair_interfaces import state as state_interfaces
    managed=state_interfaces(state)
    anchored={}
    for role in ('source','target'):
        anchor=settings.get('plan_'+role+'_tunnel') if isinstance(settings,dict) else None
        kind,_,name=anchor.partition(':') if isinstance(anchor,str) else ('','','')
        protocol={'wgclient':'wireguard','ovpnclient':'openvpn'}.get(managed.get(name))
        if protocol is not None and kind==protocol:anchored[role]=name
    names=sorted(managed);source,target=anchored.get('source'),anchored.get('target')
    if source is None and target is not None:source=next(x for x in names if x!=target)
    if target is None and source is not None:target=next(x for x in names if x!=source)
    if source is None or source==target:return None,None,()
    return source,target,tuple(sorted(set(anchored.values())))


def _server_tunnel(pending):
    return {key:pending.get(key) for key in ('tunnel_id','protocol','section','interface')}


def server_network_delta_only(state,rows,managed,interface,protocol):
    """F-27: the live network may differ from the session's identity only in the selected interface's `config` naming
    the recorded from/to server (server_pick.network_config, this supervisor's own write). Any other difference - a LAN
    setting, another profile's interface - is somebody else's edit and is never absorbed into the baseline."""
    import server_pick as S
    identity=state.get('network_identity')
    if normalized_network(rows,managed)==identity:return True
    pending=state.get('server_change')
    if not isinstance(pending,dict):return False
    for side in ('from','to'):
        server=pending.get(side)
        config=S.network_config(protocol,server.get('group_id'),server.get('profile_id')) if isinstance(server,dict) else None
        if config is None:continue
        trial=copy.deepcopy(rows)
        for row in trial:
            if row.get('.name')==interface:row['config']=config
        if normalized_network(trial,managed)==identity:return True
    return False


def server_rebind(backend,state,interface,protocol,role='target'):
    """This supervisor's own server change adopted by the session (server_pick.rebind); ValueError when the live
    change is not only the changed tunnel's (the normal checks then see an external change). The journal is written
    before the session (rebind accepts a journal already re-bound)."""
    import native_switch as n
    import server_pick
    from pair_interfaces import state as state_interfaces
    managed=state_interfaces(state)
    rows=network()
    if not server_network_delta_only(state,rows,managed,interface,protocol):raise ValueError(server_pick.FAILED)
    config=next((row.get('config') for row in rows if row.get('.name')==interface),None)
    profile=(('openvpn:' if protocol=='openvpn' else 'wireguard:')+config) if isinstance(config,str) else None
    order,hash_=backend.order()
    pending=state.get('server_change')
    carrying=isinstance(pending,dict) and pending.get('first') is True  # a12-71: the change of the carrying tunnel (server_first)
    updated,journal=server_pick.rebind(state,n.journal_read(),order,hash_,profile,role,carrying)
    updated['network_identity']=normalized_network(rows,managed)
    protected=updated.get('protected')
    if isinstance(protected,dict):
        # route_policy always; wireguard after GL's update_provider_config step (server_pick.PROVIDER_SCRIPT)
        names=[name for name in ('route_policy','wireguard') if name in protected and (name=='route_policy' or protocol=='wireguard')]
        if names:
            current=configs(managed)
            for name in names:protected[name]=current[name]
    if journal is not None:n.journal_write(journal)
    state.clear();state.update(updated);save(state)


def server_apply(backend,state,revision,tunnel,target,io,role='target',outcome=None):
    """One server change of an idle tunnel (stage 1's steps) under the control lock, the session re-bound before the
    lock is released. -> server_pick.PICKED, or FAILED (a failed step, or a change the session cannot explain).
    revision None: a resume outside a running Auto (boot, cleanup) - refused while any Auto intent is on.
    outcome (a dict, optional) gets server_pick.run_plan's changed/committed/touched and rebound (the session re-bound)."""
    import native_switch as n
    import server_pick
    from agent import RUNTIME
    from auto_control import control_lock,revision_locked
    plan=server_pick.switch_plan(tunnel,target,True,True,False,False,1)
    report=outcome if isinstance(outcome,dict) else {}
    report.update(changed=False,committed=False,touched=False,rebound=False)
    if plan['code'] is not None:return server_pick.FAILED
    with control_lock():
        current=intent()
        if revision is None:
            if current.get('mode')=='on':raise n.Refused('CLIENT-STOP')
        elif (revision_locked(RUNTIME)!=revision or current.get('mode')!='on' or current.get('revision')!=revision
                or current.get('id')!=state.get('id')):raise n.Refused('CLIENT-STOP')
        # F-27: the route_policy sections before the change; afterwards only the tunnel's own rule may differ, and
        # only in the server fields the plan writes (server_pick.policy_delta_only). The record's policy_before
        # (server_start, before the first write) is the baseline of the change AND of every rollback or resume
        # restore of it: a foreign edit that landed meanwhile fails the rollback too instead of being adopted.
        policy=getattr(backend,'policy',None)
        pending=state.get('server_change') if isinstance(state,dict) else None
        snapshot=pending.get('policy_before') if isinstance(pending,dict) else None
        if not isinstance(snapshot,list):
            try:snapshot=policy()['sections'] if callable(policy) else None
            except (OSError,ValueError,TypeError,KeyError,n.Refused):snapshot=None
        done=server_pick.run_plan(plan,io,True)
        report.update(changed=done['changed'],committed=done['committed'],touched=done['touched'])
        if callable(policy):
            try:live=policy()['sections']
            except (OSError,ValueError,TypeError,KeyError,n.Refused):live=None
            if snapshot is None or live is None or not server_pick.policy_delta_only(snapshot,live,tunnel.get('section')):return server_pick.FAILED
        try:server_rebind(backend,state,tunnel['interface'],tunnel['protocol'],role)
        except (ValueError,TypeError,KeyError):return server_pick.FAILED
        report['rebound']=True
    return done['code']


def _server_publish(state,kernel=None):
    import native_switch as n
    import server_pick
    roles=state.get('policy_roles') or {}
    n.publish({'state':'OBSERVING','mode':'continuous-pair','proof_scope':MODE,'reason':server_pick.CHANGING,
               'source':roles.get('source_id'),'target':roles.get('target_id'),'readiness_verified':bool(kernel and kernel.get('verified') is True),
               'kernel_policy_verified':bool(kernel and kernel.get('verified') is True),'kernel_proof':kernel,'blockers':[]})


# ---- a12-71 (owner 22.11.2026 21:00, the internal design notes): the failed server of a carrying channel is changed first ----
# "a hop between protocols AND inside each protocol a hop between servers": one failed server (the pair's failure rule says the
# channel failed, another server of it is not known dead, the WAN is up) is answered by the supervisor's own server change of the
# carrying tunnel (stage 2/3 machinery, the traffic stays on it; the gate is armed with `first`) and NOT by the pair switch. The pair
# switches when the change does not restore the channel within server_first_wait s (counted from the first failed decision: the
# wait for the monitor's hand-off, the connect of the new server and its rollback), when every measured server of the channel is dead
# (the channel failed as a whole), when the WAN is down, or when this failure episode already used its one attempt. One attempt
# per episode (the id of the failed channel); the record is process memory. Lua: pair.server_first_step.
FIRST_MIN_CONNECT=5   # s: the shortest connect window of an armed change (channel_model.FIRST_MIN_CONNECT)
# a12-71 (owner 23.11.2026): no ceiling on the number of attempts of a walk. It ends when the list of the channel has no candidate left: every failed
# server (the one that failed first included) is skipped for REJECT_HOLD s (server_pick.reject), so the walk never returns to it and never loops
SERVER_FIRST_STATE={}
# review LOGIC-71 (F1-F6): the limit covers EVERYTHING - the wait for the hand-off, the probe of the candidate, the connect window and the
# rollback: a change is not started when probe_bound + FIRST_MIN_CONNECT s do not fit into since+wait-now (_server_start_row), a refused
# or failed candidate ends the episode at once (the pair switches), a change that did not come up is NOT rolled back (the old server is dead
# too, the pair switches at once; the background change of the failed tunnel picks a live one later). The key of the episode is the
# interface of the carrying tunnel (not a profile id, which a change moves); a record older than 2*wait or of another session is dropped.


def _server_first_tag():
    """a12-72c (E11): 'PAIR-SERVER-FIRST VPN-PAIR-401 (005-001-401)' - the syslog tag (a helper: no local `import channel_model as CM` in a long function)."""
    import channel_model as CM
    return CM.SERVER_FIRST_LOG


def CM_FRESH(settings):
    import channel_model as CM
    return CM.server_first_fresh(settings)


def server_first_reset(ident=None):
    """The failure episode of the interface `ident` ended (None: all). a12-72e: its distrust of older probe successes ends with it."""
    if ident is None:SERVER_FIRST_STATE.clear();FIRST_DISTRUST.clear()
    else:SERVER_FIRST_STATE.pop(ident,None);FIRST_DISTRUST.pop(ident,None)


def server_first_tried(now=None):
    """F4: a failure episode used its one attempt a moment ago (the pair is about to switch: the monitor's waiting blockers do not hold it)."""
    now=time.time() if now is None else now
    # a12-72d (A2, stand -72c 24.11 S3 step 2: the walk logged "waiting up to 3 s" at +18 s and the blockers VENDOR-SETTLING held every later pass for
    # gap_starve (30 s): the next walk line came at +89 s): an episode that has BEGUN (the walk waits for its hand-off) is an episode too - the
    # pair's rule already confirmed the failure, nothing is left to wait for GL
    return any((r.get('tried') is True or r.get('logged')=='waiting') and 0<=now-r.get('seen',0)<=2*r.get('wait',10) for r in SERVER_FIRST_STATE.values())


# a12-72e (A2, stand -72d 24.11 S3 step 2: all ten WireGuard servers blocked, the walk changed the carrying tunnel to one candidate after another,
# 40 s each - a blind change (the candidate had answered the background probe before the block: "proven"), 20 s without a handshake, the record
# of that kept change SETTLING for the rest and refusing the next attempt as "server-change-pending" - 364 s with the LAN dead 356 s):
#  * kept_first: the record of a failed in-channel attempt that was KEPT (the old server is dead too, nothing to roll back) only waits for GL's
#    rebuild; it no longer refuses the next attempt of the same walk (the next change replaces it);
#  * FIRST_DISTRUST: once a candidate of a failure walk failed after a change WITHOUT a probe, a probe success older than that failure no longer
#    lets a WireGuard candidate skip its probe (a whole-protocol block makes every earlier proof stale): the next candidates are probed
#    (<= 12 s, a silent one ends at 6 s; the tunnel is not touched, GL rebuilds nothing). Process memory {interface: time}. Lua: pair.FIRST_DISTRUST.
FIRST_DISTRUST={}


def kept_first(pending,interface):
    """a12-72e (A2): `pending` (state['server_change']) is a failed in-channel attempt of `interface` that was kept (SETTLING, first, kept).
    Lua: pair.kept_first."""
    return (isinstance(pending,dict) and pending.get('first') is True and pending.get('kept') is True and pending.get('phase')=='SETTLING'
            and isinstance(interface,str) and pending.get('interface')==interface)


def first_distrusted(interface,last_ok):
    """a12-72e (A2): True when a probe success at `last_ok` is older than the last failure of a blind change in a walk of `interface`."""
    stamp=FIRST_DISTRUST.get(interface)
    if not isinstance(stamp,(int,float)) or isinstance(stamp,bool):return False
    return not isinstance(last_ok,(int,float)) or isinstance(last_ok,bool) or last_ok<=stamp


def server_first_refusal(backend,state,settings,journal,interface):
    """F2/F3 (a dry run of the gate, no hand-off needed): why a change of `interface` is known to be refused beforehand, or None.
    Not known (the kernel proof unreadable) is None: the real gate of the hand-off decides. Lua: pair.server_first_refusal."""
    import native_switch as n
    import server_pick as S
    from pair_policy import current_role
    try:kernel=backend.attest_policy()
    except Exception:return None  # noqa: BLE001 - not known
    if not isinstance(kernel,dict):return None
    if 'server_change' in state and not kept_first(state.get('server_change'),interface):return 'server-change-pending'
    source,reserve,_=server_interfaces(state,settings)
    try:current=current_role(journal)
    except (ValueError,TypeError,KeyError):current=None
    c={'enabled':True,'phase':state.get('phase'),'journal_phase':journal.get('phase'),'journal_manual':journal.get('manual_request_id') is not None,
       'journal_current_role':current,'kernel_verified':kernel.get('verified') is True,'kernel_role':kernel.get('role'),'interface':interface,
       'source_interface':source,'target_interface':reserve,'manual_hold':state.get('manual_hold'),'pending':False,'anchored':True,'busy':False,'left':1,'first':True}
    code=S.gate(c)
    if code==S.DEFERRED:return S.defer_reason(c)
    if code is not None and code!=S.WAITING:return code
    roles=state.get('policy_roles') if isinstance(state.get('policy_roles'),dict) else {}
    if n.key_unaccepted(roles.get('source_id'),roles.get('target_id')):return 'key-not-accepted'
    return None


OVWALK_RETRY=60  # s: an episode of a held reserve that ended LAPSED is begun again after this long (committed_reserve_walk)


def reserve_failed_hold(decision,dead_reserve=False,monitor_failed=False):
    """a12-71 ovwalk (stand -71 O1): the committed decision HOLDS on a carrying reserve that FAILED (RESERVE-FAILED: a fresh negative probe;
    RESERVE-HEALTH-UNKNOWN: the detector called it failed, the probe is unknown; the key reason of an unaccepted primary), because the primary
    is not ready to take the traffic. RESERVE-IDENTITY-UNKNOWN says nothing about a failure by itself: only the live data-plane verdict (dead_reserve)
    or the monitor's own word that the carrying tunnel failed (monitor_failed: a hand-off of its interface or TUNNEL-DATA-SILENT; stand -71 P1d d3: the
    identity of the held reserve is unknown right after a quick change of its server) does. Lua: pair.reserve_failed_hold."""
    if not isinstance(decision,dict) or decision.get('action')!='HOLD':return False
    if decision.get('reserve_healthy') is False:return True
    if decision.get('reason')=='RESERVE-IDENTITY-UNKNOWN':return dead_reserve is True or monitor_failed is True
    return decision.get('reserve_healthy') is None


def committed_reserve_walk(backend,state,settings,revision,journal,decision,dead_reserve,status,now):
    """a12-71 ovwalk (owner 23.11.2026, golden rule; stand -71 O1: the OpenVPN reserve carried after PAIR-FAST-SWITCH-NOWAIT, its server was
    blocked, the WireGuard primary dead too, 9 live OpenVPN servers - no change for 9 minutes: the walk of server_first_step was entered only
    from the RESTORE-PRIMARY decision, i.e. with a HEALTHY primary). The failed server of the carrying reserve is changed inside its channel
    whatever the primary does. Lua: pair.committed_reserve_walk.
    -> (done, reason): done = the pass ends (a change started, is pending, or the hand-off is awaited); reason = the state reason to publish
    instead of the decision's: PAIR-NO-LIVE-SERVER when the walk of the reserve's channel ended empty AND the primary's channel has no live
    server either (nothing to change to, nothing to return to; honest, no change is repeated: the walk record keeps the episode)."""
    import channel_model as CM
    import server_pick as S
    source_if,reserve_if,_=server_interfaces(state,settings)
    restore=decision.get('action')=='RESTORE-PRIMARY'
    mf=False
    if decision.get('action')=='HOLD' and decision.get('reason')=='RESERVE-IDENTITY-UNKNOWN' and dead_reserve is not True:
        try:mf=S.monitor_failed(_server_io(),reserve_if,now) is True
        except Exception:mf=False  # noqa: BLE001 - not known: no walk on the identity alone
    held=reserve_failed_hold(decision,dead_reserve,mf)
    if not (restore and decision.get('reason')=='RESERVE-FAILED-PRIMARY-VERIFIED' or held):
        if not restore:server_first_reset(reserve_if)
        return False,None
    # F5: a WAN-class diagnosis (the channel is not to blame) never waits and never touches the tunnel
    try:
        from failure_diagnosis import diagnose as _diagnose
        suppressed=bool(_diagnose(status,journal['target'],now,settings).get('suppress_switch'))
    except Exception:suppressed=False  # noqa: BLE001 - no diagnosis: as before
    rec=SERVER_FIRST_STATE.get(reserve_if)
    # Nano D1: the reserve cannot give way (the primary is not ready), so an episode that ended LAPSED (the protective total limit, no change
    # started in time) is begun again after OVWALK_RETRY s: a server of the channel that answers later is still changed to
    if held and isinstance(rec,dict) and rec.get('ow_lapsed') is not None and now-rec['ow_lapsed']>=OVWALK_RETRY:
        server_first_reset(reserve_if);rec=None
    if server_first_guarded(suppressed,backend,state,settings,revision,journal,journal['target'],reserve_if,now,stays=held):
        rec=SERVER_FIRST_STATE.get(reserve_if)
        if isinstance(rec,dict):rec.pop('ow_lapsed',None)
        return True,None
    rec=SERVER_FIRST_STATE.get(reserve_if)
    if held and isinstance(rec,dict) and rec.get('ended')=='LAPSED':rec.setdefault('ow_lapsed',now)
    if not held or suppressed or not isinstance(rec,dict) or rec.get('ended')!='CHANNEL':return False,None
    io=_server_io()
    try:text=io['read'](io['runtime']+'/'+S.RESULT)
    except Exception:return False,None
    if S.first_evidence(text,source_if,now)!='dead':return False,None
    if rec.get('none_logged') is not True:
        rec['none_logged']=True
        _log('%s: no live server in either channel (%s: no live or unverified server left; %s: every other server measured dead); Auto stays on %s and does not change anything again until a server answers'
             %(CM.NO_LIVE_CODE,reserve_if,source_if,journal['target']))
    return False,CM.NO_LIVE_CODE


def server_first_guarded(suppressed,*args,**kw):
    """F5 (review LOGIC-71): a WAN-class diagnosis (suppress_switch: the channel is not to blame) neither waits nor touches the tunnel."""
    if suppressed:return False
    return server_first_step(*args,**kw)


def server_first_step(backend,state,settings,revision,journal,ident,interface,now,stays=False):
    """True = the pair does not switch in this pass (a server change started, is pending, or the hand-off is awaited);
    False = the pair switch goes on (no option, no live or unverified server left in the channel, the budget of changes spent, protective
    total limit, WAN down).
    Owner 23.11.2026: FIRST ALL servers of the protocol (as GL does in its group), only then the other protocol. Every failed attempt
    leaves the walk to the next candidate (first_next: not rejected, not known dead, live first, then unverified); a candidate with a fresh
    success is changed to without a probe, an unverified one is probed honestly; the limit of ONE attempt is its connect window (server_first_wait);
    server_first_total (default 0 = none) is a protective limit of the whole walk."""
    import channel_model as CM
    import native_switch as n
    import server_pick as S
    if not CM.server_first_on(settings) or not _server_enabled(settings) or not isinstance(interface,str) or not interface:return False
    wait=CM.server_first_wait(settings);total=CM.server_first_total(settings);session=state.get('id')
    rec=SERVER_FIRST_STATE.get(interface)
    gap=2*wait
    if rec is not None and (rec.get('session')!=session or now-rec['seen']>gap):rec=None  # F6: another session / the old failure ended
    if rec is None:rec=SERVER_FIRST_STATE[interface]={'since':now,'tried':False,'logged':None,'session':session,'attempts':0,'progress':now}
    rec['seen']=now;rec['wait']=wait;rec.pop('ended',None)  # ovwalk: 'ended' = the verdict of THIS pass only
    rec['passes']=rec.get('passes',0)+1  # a12-72c (E3): the lapse line says how many passes the walk had (stand 22:05: two, 26 s apart)
    io=_server_io()
    try:text=io['read'](io['runtime']+'/'+S.RESULT)
    except Exception:text=None
    try:wan=S.wan_ok(io)
    except Exception:wan=None
    # F2: the proof that a change is possible: a hand-off of this interface not taken yet, or a round of the monitor not older than the failure
    try:hand=S.hand_rows(io['read'](io['runtime']+'/'+S.CHANGE))
    except Exception:hand=[]
    try:record=json.loads(io['read'](io['runtime']+'/'+S.STATE) or '{}')
    except Exception:record={}
    if not isinstance(record,dict):record={}
    def untaken(r):
        taken=S.taken_for(record,r.get('tunnel_id'))
        return not (S._stamp(taken) and S._stamp(r.get('time')) and r['time']<=taken)
    mine=[r for r in hand if r.get('interface')==interface and untaken(r)]
    # a12-72d (A3, stand -72c 24.11 04:44-04:45, S1 step 3: "hand-off in the file: yes" and "the hand-off row was not claimed" for 25 s, then the pair
    # left for OpenVPN with live WireGuard servers): a row of the monitor whose `from` is not the server the tunnel has NOW (the round began before
    # the previous change of this tunnel) can never be claimed. It is no hand-off: the walk builds its own from the last round and replaces the row
    stale=[r for r in mine if S.stale_row(io,r,now)]
    have_hand=len(mine)>len(stale)
    try:round_time=json.loads(text or 'null').get('time')
    except Exception:round_time=None
    refusal=server_first_refusal(backend,state,settings,journal,interface)
    evidence=S.first_evidence(text,interface,now)
    # a12-72c (E3, stand -72 22:05: "no change could be started within 25 s" with 9 live servers and no line saying why): what this pass saw, in the lapse line.
    # Lua: pair.server_first_step (same words)
    age=now-round_time if S._stamp(round_time) else None
    diag=['round %s'%('%.0f s old'%math.floor(age) if age is not None else 'missing'),'wan %s'%('down' if wan is False else 'up' if wan else 'unknown')]  # a12-72d (A1): Lua's '%d' raises on a fractional age
    if stale:diag.append('%d stale hand-off row%s ignored (its server is not the one the tunnel has now)'%(len(stale),'' if len(stale)==1 else 's'))
    if refusal is None and not have_hand and wan is not False:
        # the next candidate of the channel, built here from the last round: the walk does not wait for a new round of the monitor
        # a12-72e (A5): `since` - a server that failed in THIS episode is never taken again; an older failure is re-verified (first_next)
        nxt=S.first_next(io,interface,now,CM.server_first_fresh(settings),S.order_name(settings.get('server_order')),rec['since'])
        diag.append('first_next known %s, %.0f candidates%s, hand-off %s'%('yes' if nxt['known'] else 'no',nxt['candidates'],
                    ' (%.0f to re-verify)'%nxt['recheck'] if nxt.get('recheck') else '','yes' if nxt['hand'] is not None else 'no'))
        if nxt['refusal']:refusal=nxt['refusal']
        elif nxt['hand'] is not None:
            try:have_hand=S.hand_put(io,nxt['hand']['tunnel_id'],nxt['hand'],now) is True
            except Exception:have_hand=False
            if not have_hand:diag.append('hand-off not written')
        elif nxt['known']:evidence='dead'  # no live or unverified server is left: the channel failed as a whole
    elif refusal:diag.append('refused beforehand: %s'%refusal)
    proof=have_hand or (S._stamp(round_time) and round_time>=rec['since'])
    verdict=CM.server_first_decide({'on':True,'wan_ok':wan,'evidence':evidence,'elapsed':now-rec['since'],'wait':total if total>0 else None,
                                    'proof':bool(proof),'refusal':refusal})
    why={'LAPSED':'the total limit of %d s is over'%total if proof and total>0 and now-rec['since']>=total else 'no hand-off of the monitor within %d s'%CM.FIRST_HANDOFF_WAIT,
         'CHANNEL':'no live or unverified server left in the channel','WAN':'no uplink'}
    if refusal:why['LAPSED']='the change is refused: %s'%refusal
    outcome={}
    if verdict=='WAIT':
        # a12-71 pairret (stand 71e: "14.7 s left of the limit, a change needs 15 s: not begun" cancelled a failure walk): the window of ONE
        # attempt counts from the moment the attempt begins, not from the start of the pass (the diagnostics before it took ~10 s)
        lag=time.time()-now
        deadline=now+wait+(lag if 0<=lag<=wait else 0)
        if total>0:deadline=min(deadline,rec['since']+total)
        if server_start(backend,state,settings,revision,journal,first=interface,first_deadline=deadline,outcome=outcome):
            rec['tried']=True;rec['attempts']+=1;rec['progress']=now
            if rec.get('logged')!='started':
                rec['logged']='started'
                _log('%s: %s failed on its server; the servers of the channel are tried first (one attempt up to %d s), the pair does not switch'%(CM.SERVER_FIRST_LOG,ident,wait))
            return True
        if outcome.get('refusal'):verdict,why['LAPSED']='LAPSED','the change is refused: %s'%outcome['refusal']
        elif outcome.get('lapsed'):verdict,why['LAPSED']='LAPSED','no time left for one attempt within %d s'%wait
        elif outcome.get('failed'):
            # this candidate did not answer a probe: the next one (the hand-off row is taken, first_next skips the rejected server)
            rec['attempts']+=1;rec['progress']=now
            return True
    if verdict=='WAIT' and now-rec['progress']>=wait:
        verdict,why['LAPSED']='LAPSED','no change could be started within %d s (%d passes, hand-off in the file: %s)'%(wait,rec['passes'],'yes' if have_hand else 'no')
    if verdict=='WAIT':
        if rec.get('logged') is None:
            rec['logged']='waiting'
            _log('%s: %s failed on its server; waiting up to %d s for a live server of the same channel before the pair switches'%(CM.SERVER_FIRST_LOG,ident,CM.FIRST_HANDOFF_WAIT))
        roles=state.get('policy_roles') if isinstance(state.get('policy_roles'),dict) else {}
        n.publish({'state':'OBSERVING','mode':'continuous-pair','proof_scope':MODE,'reason':CM.SERVER_FIRST_CODE,'blockers':[],
                   'source':roles.get('source_id'),'target':roles.get('target_id')})
        return True
    if verdict in ('LAPSED','CHANNEL','WAN'):rec['ended']=verdict  # ovwalk: what ended the walk (committed_reserve_walk names an empty channel)
    if verdict in ('LAPSED','CHANNEL','WAN') and rec.get('logged')!='ended':
        rec['logged']='ended';rec['tried']=True
        # ovwalk (Nano D2): stays - the pair has no move (the primary is not ready): the walk of the channel ends, the pair stays on the reserve
        saw=' [saw: %s]'%'; '.join(diag+([outcome['silent']] if outcome.get('silent') else [])) if verdict=='LAPSED' else ''  # a12-72c (E3)
        _log('%s: %s - %s (%s)%s'%(CM.SERVER_FIRST_LOG,ident,'the walk of the channel ends, the pair stays on it' if stays else 'the pair switches',why[verdict],saw))
    return False


def server_start(backend,state,settings,revision,journal,down_first=False,first=None,first_deadline=None,outcome=None,kernel=None):
    """Takes a valid hand-off of the monitor job when the gate allows it. True: this pass changed a server.
    a12-60: the hand-off file holds one row per failed tunnel; the rows are tried oldest first and the first one the gate
    allows is executed (one change per pass). A refusal of a row (CARRYING, DEFERRED, WAITING, LIMIT) is an event, once
    per tunnel and reason per S.NOTE_EVERY s - never silent.
    a12-65 (A-DESIGN P7, live b1 21.11: Auto raised the same dead server three times - ifup + 45 s quiet each - before any
    server change): down_first - only the rows whose client netifd reports stopped (the clients revive() would raise);
    the tick asks this BEFORE revive(), so a valid server change of that tunnel (its own ifdown/ifup) comes first."""
    import server_pick as S
    if not _server_enabled(settings):return False
    io=_server_io()
    try:text=io['read'](io['runtime']+'/'+S.CHANGE)
    except Exception:text=None
    rows=S.hand_rows(text)
    if down_first:rows=[r for r in rows if isinstance(r.get('interface'),str) and client_down(r['interface'])]
    if first is not None:rows=[r for r in rows if r.get('interface')==first]  # a12-71: only the armed carrying tunnel
    if not rows:return False
    now=time.time()
    try:record=json.loads(io['read'](io['runtime']+'/'+S.STATE) or '{}')
    except (ValueError,TypeError):record=None
    if not isinstance(record,dict):record={}
    ctx={'first':first,'first_deadline':first_deadline,'outcome':outcome}
    if kernel is not None:ctx['kernel']=kernel
    for i,row in enumerate(rows):
        if i:  # Nano a12-67 o2 X2: the row before may have spent up to 20 s in its connect test; an owner Stop / new revision ends the pass
            from auto_control import revision_locked
            from agent import RUNTIME
            current=intent()
            if revision_locked(RUNTIME)!=revision or current.get('mode')!='on' or current.get('revision')!=revision:return False
        if _server_start_row(backend,state,settings,revision,journal,row,io,record,now,ctx):return True
    return False


def _silent(ctx,why):
    """a12-72c (E3): a hand-off row of the failure walk that ended without a change and without an event: the reason goes to the lapse line
    (ctx['outcome']['silent'], the first one of the pass). Always False. Lua: pair.silent."""
    outcome=ctx.get('outcome') if isinstance(ctx,dict) else None
    if isinstance(outcome,dict) and ctx.get('first') is not None:outcome.setdefault('silent',why)
    return False


def _server_start_row(backend,state,settings,revision,journal,row,io,record,now,ctx):
    import native_switch as n
    import server_pick as S
    from pair_policy import state_order_matches,rest_order_matches,current_role
    history=record.get('changes') if isinstance(record.get('changes'),dict) else {}
    taken=S.taken_for(record,row.get('tunnel_id'))
    if S._stamp(taken) and S._stamp(row.get('time')) and row['time']<=taken:return _silent(ctx,'hand-off already taken')  # taken once
    claimed=S.claim(io,row,now)
    if claimed is None:return _silent(ctx,'the hand-off row was not claimed (tunnel not found or not claimable)')
    tunnel=claimed['tunnel']
    source,reserve,anchors=server_interfaces(state,settings)
    if 'kernel' not in ctx:ctx['kernel']=backend.attest_policy()
    kernel=ctx['kernel']
    left,_=S.changes_left(history,tunnel['tunnel_id'],now)
    try:current=current_role(journal)  # a12-65: the role the journal's own current order carries (route evidence, not the phase name)
    except (ValueError,TypeError,KeyError):current=None
    gate={'enabled':True,'phase':state.get('phase'),'journal_phase':journal.get('phase'),'journal_manual':journal.get('manual_request_id') is not None,
          'journal_current_role':current,
          'kernel_verified':isinstance(kernel,dict) and kernel.get('verified') is True,
          'kernel_role':kernel.get('role') if isinstance(kernel,dict) else None,'interface':tunnel['interface'],
          'source_interface':source,'target_interface':reserve,'manual_hold':state.get('manual_hold'),
          # a12-72e (A2): the kept record of the walk's own failed attempt of this tunnel does not hold the walk's next attempt
          'pending':'server_change' in state and not (ctx.get('first')==tunnel['interface'] and kept_first(state.get('server_change'),tunnel['interface'])),
          'anchored':tunnel['interface'] in anchors,'busy':S.vendor_busy(tunnel['tunnel_id'],io),'left':left,
          'first':ctx.get('first') is not None and ctx.get('first')==tunnel['interface'],  # a12-71 (LOGIC-71): the carrying tunnel armed by server_first_step
          'fail':S.failed_server(io,tunnel['interface'],now)}  # a12-71 (owner 23.11.2026): the hand-off answers a failed server (the round says the current one is not alive): no hourly limit
    code=S.gate(gate);role=S.role_of(gate);why=S.defer_reason(gate) if code==S.DEFERRED else None
    if code is None:
        # a server change waits for the owner's word on a key of either channel (attest_policy used to refuse it as a blocker)
        roles=state.get('policy_roles') or {}
        if n.key_unaccepted(roles.get('source_id'),roles.get('target_id')):code=S.DEFERRED;why='key-not-accepted'
    if code is None:
        live=backend.order()
        # stage 2: the live order is the session's; stage 3: the COMMITTED journal's, with the session's context
        # a12-65: a COMMITTED return keeps the session order its own: the pair's session check decides
        # a12-68 (OVPN-FAST-FIX F1; MT3000 21-22.11 m66-ovpair: the dead OpenVPN reserve DEFERRED 'order-differs-from-session
        # (reserve change)' for 20+ min while the kernel proved the primary carrying): at rest GL may stand with the two pair rules
        # swapped (RESERVE-ALREADY-FIRST; the dead reserve lets the kernel fall through to the primary). The reserve now uses the
        # primary's session check: rest_order_matches at rest (no journal / ROLLED-BACK), state_order_matches for a COMMITTED return
        if role=='target' and not (rest_order_matches if journal.get('phase') in (None,'ROLLED-BACK') else state_order_matches)(state,journal,live):
            code=S.DEFERRED;why='order-differs-from-session (reserve change)'
        # a12-64 (F6a): an idle source at rest (no journal, the traffic held on the reserve) may stand with the two pair rules swapped
        # a12-65 (P1): the same rest with a closed ROLLED-BACK journal
        if role=='source' and not (rest_order_matches if journal.get('phase') in (None,'ROLLED-BACK') else state_order_matches)(state,journal,live):
            code=S.DEFERRED;why='order-differs-from-session (primary change)'
    # a12-70 (owner 22.11): while the account session limit is suspected no new OpenVPN session is opened (a change is one)
    if code is None and tunnel.get('protocol')=='openvpn' and S.account_blocked(io,now) is not None:
        code=S.DEFERRED;why='account-session-limit-suspected'
    if code is not None:
        if gate['first'] is True and isinstance(ctx.get('outcome'),dict) and code in (S.DEFERRED,S.LIMIT):ctx['outcome']['refusal']=why or code  # F2: nothing to wait for
        if code in S.EVENT_CODES:S.event(io,code,tunnel,now,request=row['time'])
        elif code in S.NOTE_CODES:S.note(io,code,tunnel,now,row['time'],why)
        return False
    change=S.project_change({'time':now,'from':row['from'],'to':row['to'],'from_ms':row.get('from_ms'),'to_ms':row.get('to_ms'),
                             'from_location':row.get('from_location'),'to_location':row.get('to_location')})
    if change is False:change={'time':now,'from':row['from'],'to':row['to'],'from_ms':None,'to_ms':None,'from_location':None,'to_location':None}
    target=dict(claimed['target'],id=S.profile_id(tunnel['protocol'],claimed['target']['group_id'],claimed['target']['profile_id']))
    pending=dict(_server_tunnel(tunnel),phase='APPLYING',role=role,**{'from':claimed['previous'],'to':target,'started':now,
                 'deadline':now+S.CONNECT_WAIT,'request':row['time'],'change':change})
    fail=gate['first'] is True or gate['fail'] is True  # a12-71: this change answers a failed server (never counted, never exhausting)
    if fail:
        pending['fail']=True
        # the server that failed is not tried again in this walk (the 30 min skip of a failed server): the walk cannot loop back to it
        S.reject(io,tunnel['tunnel_id'],row['from'],now,count=False)
    if gate['first'] is True:  # a12-71: the in-channel attempt is bounded by the owner's limit (server_first_wait), not by CONNECT_WAIT
        pending['first']=True;pending['deadline']=max(now+FIRST_MIN_CONNECT,ctx.get('first_deadline') or 0)
    # a12-66 (SRV-NOHS, stand 21.11.2026): a WireGuard candidate must answer a probe handshake from a temporary interface
    # (server_pick.probe) before the tunnel is touched; no answer -> nothing written, the candidate rejected like a
    # NO_HANDSHAKE rollback (the next pass picks another one), the pass not held
    # a12-67: OpenVPN candidates get a connect test (server_pick.probe); 'wait' = this host was tested < 60 s ago: no verdict,
    # the row is dropped without a rejection (a later round asks again)
    probe_skip=False
    if gate['first'] is True:
        # F1 (review LOGIC-71): the limit covers the probe, the connect window and the pair switch: a change that does not fit is not begun
        import server_health
        # owner 23.11.2026: a candidate with a FRESH success (server_first_fresh_s, default 300 s; the background check keeps it fresh) is
        # changed to without a probe: the time of the limit is then the connect window only. OpenVPN has no session probe since a12-69 (its
        # local pre-check below is instant and always runs), a fresh success only shortens the time the limit must keep for it
        fresh_known=server_health.fresh_ok(io,tunnel['tunnel_id'],row['to'],now,CM_FRESH(settings))
        # a12-72e (A2): a proof older than the last blind failure of this walk is stale (a whole-protocol block): the candidate is probed
        if fresh_known and first_distrusted(tunnel['interface'],server_health.last_ok(io,tunnel['tunnel_id'],row['to'])):fresh_known=False
        probe_skip=tunnel.get('protocol')=='wireguard' and fresh_known
        need=FIRST_MIN_CONNECT+(0 if fresh_known else S.probe_bound(tunnel.get('protocol')))
        left_s=(ctx.get('first_deadline') or 0)-time.time()
        if left_s<need:
            if isinstance(ctx.get('outcome'),dict):ctx['outcome']['lapsed']=True
            S.record(io,tunnel['tunnel_id'],now,taken=row['time'],count=False)  # the hand-off is acted on once
            if io.get('log'):
                try:io['log']('%s: tunnel %s: %.1f s left of the limit, a change needs %d s: not begun, the pair switches'%(_server_first_tag(),tunnel['tunnel_id'],max(left_s,0.0),need))
                except Exception:pass
            return False
    order_before=backend.order()
    probe_t0=time.time()
    # a12-70 (coordinator 22.11): the WireGuard probe is an extra session of the account; at the budget limit it is skipped
    # (ACCOUNT-SESSION-BUDGET-FULL in the log) and the change - GL closes the old session first - goes on with its check
    if tunnel.get('protocol')=='wireguard' and (probe_skip or S.budget_full(S.budget_for(io,tunnel['tunnel_id']))):
        verdict,detail=None,''
        if io.get('log') and not probe_skip:
            try:io['log']('%s: tunnel %s: %s'%(S.BUDGET_FULL,tunnel['tunnel_id'],S.TEXT[S.BUDGET_FULL]))
            except Exception:pass
        # a12-71 (Nano a1270 X2): no probe session means no SRV-NOHS protection: the change goes on only for a server that answered
        # a probe handshake lately (server_health.fresh_ok), else it waits for a free session (the row is asked again)
        import server_health
        if not server_health.fresh_ok(io,tunnel['tunnel_id'],row['to'],now):
            S.note(io,S.DEFERRED,tunnel,now,row['time'],S.BUDGET_DEFER)
            return _silent(ctx,'no probe session free and the server not proven (%s)'%row.get('to'))
    else:verdict,detail=S.probe_full(io,tunnel,target)
    # a12-70 (T4): a failed probe before the clock sync is no evidence: nothing recorded, nothing rejected, the row asked again later
    # a12-70 (Nano X1): with no uplink a failed probe is no evidence either (a WAN outage never counts): the row is asked again later
    if verdict in S.PROBE_NO_EVIDENCE and not S.wan_ok(io):
        if io.get('log'):
            try:io['log']('WAN-001: no uplink with the default route: the probe of tunnel %s is no evidence'%tunnel['tunnel_id'])
            except Exception:pass
        return _silent(ctx,'no uplink: the probe is no evidence')
    if verdict in S.PROBE_NO_EVIDENCE and not S.clock_ok(io):
        S.event(io,S.CLOCK_UNSYNCED,tunnel,now,change,row['time'],S.probe_note(verdict,tunnel.get('protocol'),detail))
        S.clock_hold(io,tunnel['tunnel_id'],row['to'],now)  # a12-71 (Nano ac50b097 X1): not re-probed for CLOCK_HOLD s
        return _silent(ctx,'the clock is not synced: the probe is no evidence')
    try:
        import server_health
        server_health.note_probe(io,tunnel,row['to'],verdict,now,detail)  # a12-67 (dead servers + SRV-NOHS): the verdict is the evidence of the probed server
    except Exception:pass  # noqa: BLE001 - observation-grade evidence, never raises
    if verdict=='wait':return _silent(ctx,'the host of %s was probed less than 60 s ago: no verdict yet'%row.get('to'))
    if verdict in S.PROBE_REJECT:
        S.event(io,S.probe_code(verdict,tunnel.get('protocol')),tunnel,now,change,row['time'],S.probe_note(verdict,tunnel.get('protocol'),detail))
        server_reject(io,pending,now)
        if gate['first'] is True:  # F1: the candidate is dead - the hand-off is taken, the episode ends, the pair switches at once
            if isinstance(ctx.get('outcome'),dict):ctx['outcome']['failed']=True
            S.record(io,tunnel['tunnel_id'],now,taken=row['time'],count=False)
        return False
    if verdict=='ok' and tunnel.get('protocol')=='wireguard':S.account_clear(io)  # a12-71 (Nano a1270 X4): a probe session was accepted: the account is fine
    # Nano a12-66 X2/X4: the probe takes up to PROBE_WAIT s outside the lock - the policy baseline below is taken AFTER it,
    # and an owner Stop / new Auto revision that landed meanwhile drops this row before anything is saved
    if verdict is not None:
        from auto_control import revision_locked
        from agent import RUNTIME
        current=intent()
        if revision_locked(RUNTIME)!=revision or current.get('mode')!='on' or current.get('revision')!=revision:return False
        # Nano a12-66 r2 X1: the GL switch lock and the live order are asked again too (both were read before the probe)
        if S.vendor_busy(tunnel['tunnel_id'],io) or backend.order()!=order_before:return False
        # Nano a12-67 o2 D4: the connect window starts after the probe (it took up to OVPN_PROBE_WAIT s of CONNECT_WAIT)
        fresh=now+max(0.0,time.time()-probe_t0);pending['started']=fresh;pending['deadline']=fresh+S.CONNECT_WAIT
        if pending.get('first') is True:pending['deadline']=max(fresh+FIRST_MIN_CONNECT,ctx.get('first_deadline') or 0)
    # F-27: the route_policy sections before the first write, the baseline of the change and of its rollback/resume
    policy=getattr(backend,'policy',None)
    try:before=policy()['sections'] if callable(policy) else None
    except (OSError,ValueError,TypeError,KeyError,n.Refused):before=None
    if isinstance(before,list):pending['policy_before']=before
    state['server_change']=pending;save(state)  # before the first write: a crash in between is seen by server_resume()
    S.record(io,tunnel['tunnel_id'],now,taken=row['time'],count=not fail)  # every change to a better server counts for the hourly limit (a failed server's replacement never); taken once
    first={}
    if server_apply(backend,state,revision,tunnel,target,io,role,first)==S.PICKED:
        state['server_change']=dict(pending,phase='CONNECTING')
    elif first['changed'] is False:
        # nothing was written (the first uci step failed): nothing to roll back, no change to wait for
        S.event(io,S.FAILED,tunnel,now,change,row['time'],S.NOT_CHANGED)
        state.pop('server_change',None);save(state)
        return False
    else:
        back={}
        undone=server_apply(backend,state,revision,tunnel,claimed['previous'],io,role,back)==S.PICKED
        S.event(io,S.FAILED,tunnel,now,change,row['time'],S.rollback_note(undone,first,back))
        server_reject(io,pending,now)  # a12-65 (P3)
        state['server_change']=dict(pending,phase='SETTLING',deadline=now+S.SETTLE_WAIT,rolled_back=True)
    save(state)
    _server_publish(state,kernel)
    return True


def reserve_rebound(backend,revision,settled=False):
    """Finding 7: a vendor rebuild of the reserve proven by committed_recovery_decision (rebind). The open journal records
    the live generations and vendor_identity the way attempt() records them at a switch, so forward_resume, channel_path
    and a later rollback compare the live profiles. Both roles: the vendor rebuilds the primary as well (the incident
    did) and vendor_identity covers both. Fresh diagnostic with no blocker, the same stable identity for both roles, under
    the control lock against a Stop. settled: a manual primary hold, its journal may be ROLLED-BACK. True when the journal
    was updated; False leaves the next pass to try again."""
    import native_switch as n
    from auto_control import control_lock
    from failure_diagnosis import profile_identity
    try:
        blockers,selection=backend.diagnostic()
        if blockers or not isinstance(selection,dict):return False
        live={role:profile_identity(selection.get(role)) for role in ('source','target')}
        identity=selection.get('vendor_identity')
        if any(row is None for row in live.values()) or not isinstance(identity,str) or not re.fullmatch('[a-f0-9]{64}',identity):return False
        with control_lock():
            n.require_control_revision(revision)
            journal=n.journal_read()
            proofs=journal.get('vendor_profiles')
            phases=('COMMITTED','HELD-ON-RESERVE','ROLLED-BACK') if settled else ('COMMITTED','HELD-ON-RESERVE')
            if journal.get('phase') not in phases or not isinstance(proofs,dict):return False
            if any(not isinstance(proofs.get(role),dict) or any(live[role].get(key)!=proofs[role].get(key) for key in n.RESERVE_STABLE)
                   for role in ('source','target')):return False
            if proofs==live and journal.get('vendor_identity')==identity:return False
            n.journal_write(dict(journal,vendor_profiles=live,vendor_identity=identity))
    except (n.Refused,OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError):return False
    _log('PAIR-RESERVE-REBOUND: the vendor rebuilt %s; the journal follows its new generation'%live['target'].get('id'))
    return True


def server_settled(selection):
    """Stage 3: once the monitor observes the new primary profile (a clear diagnostic), the open COMMITTED journal
    records its vendor identity (vendor_profiles.source, vendor_identity) the way attempt() records it at a switch,
    so a later interrupted return compares the live profile, not the old server's. The reserve's recorded identity
    must be unchanged. True when the journal was updated."""
    import native_switch as n
    from failure_diagnosis import profile_identity
    try:journal=n.journal_read()
    except n.Refused:return False
    proofs=journal.get('vendor_profiles')
    if journal.get('phase')!='COMMITTED' or not isinstance(proofs,dict) or not isinstance(selection,dict):return False
    source=profile_identity(selection.get('source'));target=profile_identity(selection.get('target'))
    if source is None or source.get('id')!=journal.get('source') or target is None or target!=proofs.get('target'):return False
    identity=selection.get('vendor_identity')
    identity=identity if isinstance(identity,str) and re.fullmatch('[a-f0-9]{64}',identity) else journal.get('vendor_identity')
    if proofs.get('source')==source and journal.get('vendor_identity')==identity:return False
    updated=dict(journal,vendor_profiles=dict(proofs,source=source))
    if identity is not None:updated['vendor_identity']=identity
    n.journal_write(updated)
    return True


def _server_carrying(backend,pending):
    """At a resume: True unless the kernel proves the traffic on the other tunnel (an unknown route is carrying)."""
    try:kernel=backend.attest_policy()
    except Exception:return True  # noqa: BLE001 - any failure is an unknown route
    role=pending.get('role') or 'target'
    return not (isinstance(kernel,dict) and kernel.get('verified') is True and kernel.get('role') in ('source','target') and kernel['role']!=role)


def server_resume(backend,state,revision=None):
    """A server change record a crash, a power cut or a rollback that raised left behind (any phase). The live server
    of the tunnel (route_policy and network both - this supervisor's own writes) is adopted (server_rebind) when it is
    the recorded `from`, or `to` after its CONNECTING check passed (`verified`). An unverified `to` is restored to
    `from` (server_apply, as a timeout rollback; revision None outside a running Auto) unless its tunnel now carries
    the traffic (then adopted and logged); a failed restore adopts what is live. Anything else (a mixed state between
    the two uci commits, an unreadable rule) is left to the normal checks, which see an external change. The record is
    removed either way. Never raises. -> True when the session (and its journal) were re-bound."""
    import native_switch as n
    import server_pick as S
    pending=state.get('server_change') if isinstance(state,dict) else None
    if pending is None:return False
    adopted=None;note=''
    errors=(n.Refused,OSError,ValueError,KeyError,TypeError,AttributeError,subprocess.SubprocessError)
    def live_side(io,tunnel):
        live=S.live_server(io,tunnel)
        config=next((row.get('config') for row in network() if row.get('.name')==tunnel['interface']),None)
        return next((side for side in ('to','from') if isinstance(pending.get(side),dict) and live is not None
                     and live==(pending[side].get('group_id'),pending[side].get('profile_id'))
                     and config==S.network_config(tunnel['protocol'],pending[side].get('group_id'),pending[side].get('profile_id'))),None)
    try:
        io=_server_io();tunnel=_server_tunnel(pending);role=pending.get('role') or 'target'
        side=live_side(io,tunnel)
        if side=='to' and pending.get('verified') is not True:
            if not isinstance(pending.get('from'),dict) or _server_carrying(backend,pending):note=' (not verified; its tunnel carries the traffic)'
            else:
                try:code=server_apply(backend,state,revision,tunnel,pending['from'],io,role)
                except errors:code=None
                if code==S.PICKED:adopted,side,note='from',None,' (the new one was not verified: restored)'
                else:side,note=live_side(io,tunnel),' (the unverified new one could not be restored)'
        if side is not None:
            server_rebind(backend,state,tunnel['interface'],tunnel['protocol'],role)
            adopted=side
    except errors:adopted=None
    try:
        state.pop('server_change',None);save(state)
    except (OSError,ValueError,TypeError):pass
    _log('SERVER-PICK-RESUMED: %s'%('adopted the recorded '+adopted+' server'+note if adopted else 'not explainable; the normal checks decide'+note))
    return adopted is not None


def server_resume_boot(backend):
    """The supervisor start (native_switch.serve, before it compares a COMMITTED journal with the live order)."""
    try:state=read_state()
    except (OSError,ValueError):return False
    if not isinstance(state,dict) or 'server_change' not in state:return False
    boot_step('server change resume')
    return server_resume(backend,state)


SETTLE_FREEZE=30  # a12-65 (P4): s a verified stage-3 change still holds the pass (was the whole SETTLE_WAIT for every change)


def server_pending(backend,state,settings,revision):
    """While this supervisor's own server change is pending: True = this pass waited (no other decision)."""
    import server_pick as S
    pending=state.get('server_change')
    if pending is None:return False
    now=time.time()
    stamps=[pending.get(key) for key in ('started','deadline')] if isinstance(pending,dict) else []
    if isinstance(pending,dict) and pending.get('phase')=='APPLYING':
        server_resume(backend,state,revision)  # a crash inside the change (the supervisor restarted mid-way)
        return False
    if (not isinstance(pending,dict) or pending.get('phase') not in ('CONNECTING','SETTLING') or len(stamps)!=2
            or any(isinstance(x,bool) or not isinstance(x,(int,float)) or not math.isfinite(x) for x in stamps)
            or not isinstance(pending.get('to'),dict) or not isinstance(pending.get('from'),dict)
            or pending.get('role','target') not in ('source','target')):
        state.pop('server_change',None);save(state)  # a damaged record: the normal checks decide
        return False
    io=_server_io();tunnel=_server_tunnel(pending);role=pending.get('role','target')
    within=pending['started']<=now<pending['deadline']
    if pending['phase']=='CONNECTING':
        if backend.health(pending['to'].get('id')) is True:
            server_health_note(io,pending,now,True)  # a12-66 (dead servers): the new server works
            S.record(io,pending['tunnel_id'],now,pending.get('change'),count=False)
            S.event(io,S.PICKED,tunnel,now,pending.get('change'),pending.get('request'))
            state['server_change']=dict(pending,phase='SETTLING',deadline=now+S.SETTLE_WAIT,verified=True);save(state)  # a resume keeps `to`
        elif not within and server_first_extend(state,pending,settings,io,now):
            pass  # a12-71 pairret: the tunnel of an in-channel attempt is up but its check has not passed yet: the window goes on once
        elif not within or server_no_handshake(io,pending,now):
            # a12-65 (A-DESIGN P3, marathon M001-045 / M007-038: a new NordVPN peer never came up and every try waited the full 60 s):
            # a new WireGuard server without a handshake within WG_HANDSHAKE_WAIT s is rolled back at once (WG-SERVER-NO-HANDSHAKE)
            fast=within
            # a12-69: an OpenVPN change says whether its tunnel came up (asked before the rollback restarts it)
            up=(S.interface_up(io,pending.get('interface')) is True) if pending.get('protocol')=='openvpn' else None
            how=server_health_note(io,pending,now,False,fast,up)  # a12-66 (dead servers): how we know the new server failed
            # F1/F4 (review LOGIC-71): a change of the carrying tunnel that did not come up is NOT rolled back: the old server is dead too
            # (that is why the change began), the pair switches at once; the background change of the failed tunnel picks a live server
            keep=pending.get('first') is True
            # a12-72e (A2): a failed WireGuard change of a failure walk makes every older probe success of the channel stale (first_distrusted)
            if keep and pending.get('protocol')=='wireguard' and isinstance(pending.get('interface'),str):FIRST_DISTRUST[pending['interface']]=now
            undone=None if keep else server_apply(backend,state,revision,tunnel,pending['from'],io,role)==S.PICKED
            # a12-70: the ONE outcome event names what decided: the clock, the account, an AUTH_FAILED pause, else the failure
            code=(how or {}).get('event') or (S.NO_HANDSHAKE if fast else S.FAILED)
            S.event(io,code,tunnel,now,pending.get('change'),pending.get('request'),
                    ('kept, the pair switches' if keep else 'rolled back' if undone else 'rollback failed')+('; no handshake within %d s'%S.WG_HANDSHAKE_WAIT if fast else '')
                    +S.ovpn_change_note(up,pending['deadline']-pending['started'])+S.health_note((getattr(backend,'last_health',None) or {}).get(pending['to'].get('id'))
                                                            if isinstance(getattr(backend,'last_health',None),dict) else None)
                    +((how or {}).get('note') or ''))
            server_reject(io,pending,now,how)
            state['server_change']=dict(pending,phase='SETTLING',deadline=now+S.SETTLE_WAIT,rolled_back=not keep,**({'kept':True} if keep else {}));save(state)
        _server_publish(state)
        return True
    blockers,selection=backend.diagnostic()
    if not blockers or not within:
        if not blockers and role=='source':
            try:server_settled(selection)
            except (ValueError,TypeError,KeyError,OSError):pass  # observation-grade: the return compares ids and orders
        state.pop('server_change',None);save(state)
        return False
    _server_publish(state)
    # a12-65 (A-DESIGN P4, owner question 5 default: SETTLING does not freeze the pair): the change is verified (or rolled back);
    # only the monitor's observation is awaited, so the pass goes on to the pair's own decisions. A verified stage-3 change of
    # the primary keeps at most SETTLE_FREEZE s (the COMMITTED journal learns the new primary's identity: server_settled)
    if role=='source' and pending.get('verified') is True and now<pending['deadline']-S.SETTLE_WAIT+SETTLE_FREEZE:return True
    return False


def server_first_extend(state,pending,settings,io,now):
    """a12-71 pairret (stand 71e: four of five in-channel OpenVPN changes ended SERVER-PICK-FAILED "the tunnel connected, but DNS/HTTPS did not pass"
    although the new server carried the traffic seconds later - the 25 s window of one attempt ended while the tunnel was still bringing its
    routes and DNS up, and the working server was rejected for 30 minutes): the window of an in-channel attempt of an OpenVPN tunnel whose interface
    IS up goes on ONCE by S.FIRST_EXTEND s (the connect is evidence of a live server, the check only has not passed yet). Never past the protective
    total limit of the walk; no second extension, so it cannot loop. True = the window was extended. Lua: pair.server_first_extend."""
    import channel_model as CM
    import server_pick as S
    if pending.get('first') is not True or pending.get('protocol')!='openvpn' or pending.get('extended') is True:return False
    if S.interface_up(io,pending.get('interface')) is not True:return False
    until=now+S.FIRST_EXTEND
    total=CM.server_first_total(settings);rec=SERVER_FIRST_STATE.get(pending.get('interface'))
    if total>0 and isinstance(rec,dict) and isinstance(rec.get('since'),(int,float)):until=min(until,rec['since']+total)
    if until<=now:return False
    state['server_change']=dict(pending,extended=True,deadline=until);save(state)
    return True


def server_no_handshake(io,pending,now):
    """a12-65 (P3): a WireGuard change WG_HANDSHAKE_WAIT s old whose interface has not shaken hands since the change began."""
    import server_pick as S
    started=pending.get('started')
    return (pending.get('protocol')=='wireguard' and isinstance(started,(int,float)) and not isinstance(started,bool)
            and now-started>=S.WG_HANDSHAKE_WAIT and not S.handshake_since(io,pending.get('interface'),started))


def server_health_note(io,pending,now,ok,fast=False,up=None):
    """a12-66 (owner 21.11.2026, dead servers; Lua twin pair.server_health_note): the outcome of a server change as health
    evidence of its new server (server_health): verified -> success; rolled back -> WireGuard without a handshake since the
    change: WG-SERVER-NO-HANDSHAKE (a handshake seen: no evidence, the server answered), OpenVPN: the reason from the system
    log (AUTH_FAILED / TLS / no connect). Never raises."""
    import server_pick as S
    import server_health as H
    try:
        change=pending.get('change') if isinstance(pending,dict) else None
        line=change.get('to') if isinstance(change,dict) else None
        if ok:
            H.record_ok(io,pending.get('tunnel_id'),pending.get('protocol'),line,now)
            S.account_clear(io)  # a12-71 (Nano a1270 X4): a new session came up: the account accepts sessions
            S.auth_clear(io,pending.get('tunnel_id'),line)  # a12-70: the AUTH_FAILED count in a row ends with a working change
            return None
        # a12-70 (T4): a failed change before the clock sync is no evidence: nothing recorded, the server not rejected
        if not S.clock_ok(io):return {'skip':True,'event':S.CLOCK_UNSYNCED,'note':'; '+S.TEXT[S.CLOCK_UNSYNCED]}
        if not S.wan_ok(io):return {'skip':True,'note':'; no uplink with the default route: no evidence against the server'}  # a12-70 Nano X1
        started=pending.get('started')
        started=started if isinstance(started,(int,float)) and not isinstance(started,bool) else None
        shook=False
        if pending.get('protocol')=='wireguard' and not fast and started is not None:shook=S.handshake_since(io,pending.get('interface'),started) is True
        # a12-69 (MT3000 22.11.2026, -68: 2041/2042 up within 15 s, nothing through them in 60 s, recorded «did not connect»): an
        # OpenVPN tunnel that came up (netifd up) connected to its server - server_health.change_evidence gives no such evidence then
        if pending.get('protocol')=='openvpn':shook=(S.interface_up(io,pending.get('interface')) if up is None else up) is True
        failed={'tunnel_id':pending.get('tunnel_id'),'protocol':pending.get('protocol'),'interface':pending.get('interface'),'line':line,
                **({'wait':max(0,int(now-started))} if started is not None else {})}
        verdict=H.change_verdict(io,failed,shook)
        reason='; reason: '+verdict[1] if verdict[0] in (H.AUTH_FAILED,H.TLS_FAILED) and verdict[1] and not verdict[1].endswith(' s') else ''
        if verdict[0]==H.AUTH_FAILED:
            # a12-70 (owner 22.11; VPN-CLIENTS-CODE-LESSONS 1.5): AUTH_FAILED like the NordVPN client, and two hosts = the account
            near=S.budget_near(S.budget_for(io,pending.get('tunnel_id')))  # a12-70: at / near the budget: the account
            action,n,hosts=S.auth_failed(io,pending.get('tunnel_id'),line,H.published_host(io,pending.get('tunnel_id'),line),now,H.auth_k(io),near)
            if action=='account':
                return {'skip':True,'event':S.ACCOUNT_LIMIT,'note':'; AUTH_FAILED from %s within %d min; no server penalised, no new OpenVPN session for %d min%s'
                        %(', '.join(hosts),S.ACCOUNT_WINDOW//60,S.ACCOUNT_HOLD//60,reason)}
            H.note_change_failed(io,failed,now,shook,verdict)
            if action=='pause':
                return {'skip':True,'event':S.AUTH_PAUSED,'note':'; AUTH_FAILED %d of %d in a row: the server is kept, retry after %d s%s'
                        %(n,H.auth_k(io),S.AUTH_PAUSE,reason)}
            return {'note':reason}
        H.note_change_failed(io,failed,now,shook,verdict)
        return {'note':reason}
    except Exception:return None  # noqa: BLE001 - observation-grade evidence: the change itself already happened


def server_reject(io,pending,now,how=None):
    """a12-65 (P3): the new server of a rolled back change is not picked again for REJECT_HOLD s; the third different one
    within an hour makes the tunnel exhausted (SERVER-PICK-EXHAUSTED, its changes stop for an hour). a12-70: not after a change
    that is no evidence (how['skip']: before the clock sync, an AUTH_FAILED below the threshold - paused instead - or the
    account suspicion; a12-71: before the clock sync the server is held CLOCK_HOLD s only, server_pick.clock_hold). Never raises."""
    import server_pick as S
    try:
        change=pending.get('change') if isinstance(pending,dict) else None
        line=change.get('to') if isinstance(change,dict) else None
        if isinstance(how,dict) and how.get('skip') is True:
            # a12-71 (Nano ac50b097 X1): a change failed before the clock sync - no evidence, but not tried again for CLOCK_HOLD s
            if how.get('event')==S.CLOCK_UNSYNCED:S.clock_hold(io,pending.get('tunnel_id'),line,now)
            return
        if S.reject(io,pending.get('tunnel_id'),line,now,count=pending.get('fail') is not True):S.event(io,S.EXHAUSTED,_server_tunnel(pending),now)
    except Exception:pass  # noqa: BLE001 - observation-grade memory: the rollback itself already happened


# ---- Lanes, mode 1 step 3b part 2 (docs/architecture/LANES-GL-2026-11-09.ru.md, owner 09.11.2026) ------------------
# The decision of the ONE extra lane the owner chose (option lanes '1', lanes_auto) is executed here, INSIDE this
# supervisor's control lock, beside server_apply / server_rebind, and the pair session is re-bound in the same lock:
# the route_policy order and policy hash (lane_apply.delta / rebind: the lane's ids renamed, for a jump only the two
# rules of that lane permuted - every other rule keeps its id and its place, the pattern of policy_delta_only), the
# protected fingerprints (route_policy; wireguard / ovpnclient of the lane's tunnel after a server move; firewall only
# when GL changed nothing but its regenerated gl_vpn_rules), the network identity (only the lane interface's config and
# disabled) and a finished ROLLED-BACK pair journal. The pair never sees a lane apply as an outside edit.
# Only while the pair rests (session RUNNING, pair journal empty or ROLLED-BACK, no manual hold, no server change).
# Before the first write the session records lane_change (the policy, network and fingerprints before) and the lane
# journal (flash) the backup; a failed step, a failed verification (DNS + HTTPS through the lane's tunnel, at most
# lane_apply.VERIFY_SECONDS) or an unexplainable change rolls back and the session follows what is live again
# (lane_restore). lane_resume() at the supervisor start (native_switch.serve, before the pair journal is compared with
# the live order) and at the start of a pass: an open lane record is rolled back - exactly "before" or a verified
# "after", never a mixed state. Option lanes off: lane_start answers False before any read; the pair is unchanged.
LANE_IO=None  # tests: {'runtime' RAM (the hand-off), 'persist' flash (the journal), 'exec', 'read', 'write'}
LANE_POLL=5   # s between the verification checks of the lane's tunnel
LANE_PROBE_SECONDS=4  # one probe of the lane tunnel at most (backend.recheck): the owner's Stop never waits longer
LANE_SLICE=0.5  # s between two looks at the owner's control requests while the verification waits
_LANE_JOURNAL='lane-journal.json'  # lane_apply.JOURNAL, on flash


def _lane_sleep(seconds):time.sleep(seconds)


def _lane_clock():return time.monotonic()


def _lane_io():
    if LANE_IO is not None:return LANE_IO
    import server_pick
    from agent import RUNTIME, PERSIST
    return dict(server_pick.router_io(str(RUNTIME)),persist=str(PERSIST))


def lane_settings(settings):
    """The owner's lanes opt-in as the supervisor reads it (native_policy.lua hands it over only with option lanes '1').
    a12-65 (owner 21.11.2026): also with an empty lanes_auto while the dead-server repair is on (option lane_server_repair,
    absent = on; native_policy.lua hands over '0' only when the owner switched it off)."""
    if not isinstance(settings,dict) or settings.get('lanes') not in ('1',True):return None
    import lane_dispatch
    chosen=lane_dispatch.chosen({'lanes_auto':settings.get('lanes_auto')})  # step 4: the lanes of option lanes_auto
    repair=settings.get('lane_server_repair') not in ('0',False)
    if not chosen and not repair:return None
    out={'lanes':True,'lanes_auto':' '.join(chosen)}
    if not repair:out['lane_server_repair']=False
    return out


def _lane_journal(io):
    try:value=json.loads(io['read'](io['persist']+'/'+_LANE_JOURNAL) or 'null')
    except (ValueError,TypeError,OSError):value=None
    return value if isinstance(value,dict) else None


def _lane_save(io,rec):
    try:return io['write'](io['persist']+'/'+_LANE_JOURNAL,json.dumps(rec,sort_keys=True,separators=(',',':'))) is True
    except Exception:return False  # noqa: BLE001 - a journal write failure is a refusal, never a crash of the pass


def _lane_text(io):
    try:rc,out=io['exec'](['uci','-q','-X','show','route_policy'],30)
    except Exception:return None  # noqa: BLE001
    return out if rc==0 and isinstance(out,str) else None


def _lane_lists(io,text):
    """GL's per-tunnel target lists the live rules name ({path: text}; an unreadable one is absent: two lanes, fail closed)."""
    def read(path):
        rc,out=io['exec'](['cat',path],30)
        return out if rc==0 and isinstance(out,str) else None
    try:
        import server_pick
        return server_pick.read_lists(text,read) if isinstance(text,str) else {}
    except Exception:return {}  # noqa: BLE001


def _lane_policy(backend):
    """[[section name, pair section id]] of the live route_policy, the order, the hash and the sections."""
    sections=backend.policy()['sections']
    order,hash_=backend.order()
    names=[s.get('.name') for s in sections]
    if len(names)!=len(order):raise ValueError('PAIR-LANE-POLICY-UNREADABLE')
    return [[a,b] for a,b in zip(names,order)],list(order),hash_,sections


def _lane_snapshot(backend,state,interface):
    from pair_interfaces import state as state_interfaces
    import native_switch as n
    managed=state_interfaces(state)
    pairs,order,hash_,sections=_lane_policy(backend)
    rows=network()
    row=next((r for r in rows if r.get('.name')==interface),None) if interface else None
    try:journal=n.journal_read()
    except n.Refused:journal=None
    return {'policy':pairs,'order':order,'hash':hash_,'sections':sections,'network_identity':normalized_network(rows,managed),
            'protected':configs(managed),'firewall_static':static_firewall_digest(firewall_bytes()),
            'row':{'config':row.get('config'),'disabled':row.get('disabled')} if isinstance(row,dict) else None,
            'session':{key:copy.deepcopy(state.get(key)) for key in ('order','policy_hash','selected_policy','network_identity','protected')},
            'journal':copy.deepcopy(journal) if isinstance(journal,dict) and journal.get('phase')=='ROLLED-BACK' else None}


def _lane_clean(state,before,journal=None,repair=False):
    """The session matches the live router before the lane writes anything (else the pair's own checks decide first).
    a12-65 (A-DESIGN §4.3): for a repair move the order may be the one the pair's own session check accepts - the traffic on
    the reserve (COMMITTED / HELD-ON-RESERVE) or at rest with the two pair rules swapped (pair_policy.rest_order_matches)."""
    if repair:
        from pair_policy import rest_order_matches
        order=rest_order_matches(state,journal if isinstance(journal,dict) else {},(before['order'],before['hash']))
    else:order=before['order']==state.get('order') and before['hash']==state.get('policy_hash')
    return order and before['network_identity']==state.get('network_identity') and not changed(state,before['protected'])


def _lane_owner(directory=None):
    """An owner control request (Stop, Start, return, manual selection, fault test) waits for the control lock
    (auto_control.owner_waiting): the lane verification gives way at once."""
    from auto_control import owner_waiting
    from agent import RUNTIME
    try:return owner_waiting(directory or RUNTIME) is not None
    except Exception:return False  # noqa: BLE001 - an unreadable marker is no request


def _lane_profile(verify):
    import server_pick as S
    return S.profile_id(verify.get('protocol'),verify.get('group_id'),verify.get('profile_id')) if isinstance(verify,dict) else None


def _lane_known(backend,identifier):
    """False only when the backend says its profile list has no profile with this id and an interface (then the lane
    cannot be checked: lane_apply.UNKNOWN, with back-off); a backend without the question answers None (unknown)."""
    known=getattr(backend,'profile_known',None)
    if not callable(known):return None
    try:return known(identifier)
    except Exception:return None  # noqa: BLE001


def _lane_verify(backend,verify):
    """The lane through its tunnel: DNS + HTTPS of the profile that must carry it, for at most lane_apply.VERIFY_SECONDS,
    cooperative with the owner (coordinator 09.11.2026): one probe lasts at most LANE_PROBE_SECONDS (backend.recheck;
    backend.health where there is none), and between probes the owner's waiting control request is looked at every
    LANE_SLICE s. -> True, or the reason: lane_apply.ABORTED (an owner request waits: the change is rolled back at once and
    the lock released), lane_apply.UNKNOWN (no such profile), 'verification failed or timed out'. Worst case for the
    owner's Stop: one probe (<= LANE_PROBE_SECONDS) + one slice + the rollback."""
    import lane_apply as A
    identifier=_lane_profile(verify)
    if identifier is None:return A.UNKNOWN
    if _lane_known(backend,identifier) is False:return A.UNKNOWN
    deadline=_lane_clock()+A.VERIFY_SECONDS
    recheck=getattr(backend,'recheck',None)
    while True:
        if _lane_owner():return A.ABORTED
        left=deadline-_lane_clock()
        if left<=0:return 'verification failed or timed out'
        try:
            ok=recheck(identifier,max(1,min(LANE_PROBE_SECONDS,left))) if callable(recheck) else backend.health(identifier)
        except Exception:ok=None  # noqa: BLE001 - an error is a failed check, the loop keeps its deadline
        if _lane_owner():return A.ABORTED   # even a passed check gives way: the owner's Stop finds exactly "before"
        if ok is True:return True
        end=min(deadline,_lane_clock()+LANE_POLL)
        while _lane_clock()<end:
            if _lane_owner():return A.ABORTED
            _lane_sleep(min(LANE_SLICE,end-_lane_clock()))


def _lane_pair_intact(backend,state,plan,before):
    """a12-59 (W5, MT3000 19.11.2026 03:54): after a lane SERVER change only the lane's own rule (its server fields) and the
    lane tunnel's own network interface (config, disabled) may differ; the pair's rules (via, peer, mark) and every
    managed interface (network.<pair iface>) must be as before. GL's update_provider_config once rewrote the pair's rule
    and deleted wgclient1. Checked before the lane verification. Other kinds: True. Never raises."""
    import server_pick as S
    from pair_interfaces import state as state_interfaces
    if plan['kind']!='server':return True
    try:
        managed=state_interfaces(state)
        sections=_lane_policy(backend)[3]
        if not S.policy_delta_only(before['sections'],sections,plan['lane'][0]):return False
        interface=plan['plan']['backup']['tunnel']['interface']
        if before['row'] is None:return False
        trial=copy.deepcopy(network())
        for row in trial:
            if row.get('.name')==interface:
                for key in ('config','disabled'):
                    if before['row'][key] is None:row.pop(key,None)
                    else:row[key]=before['row'][key]
        return normalized_network(trial,managed)==state['network_identity']
    except Exception:return False  # noqa: BLE001 - an unreadable router is a damaged one: rolled back


def _lane_rebind(backend,state,plan,before,text_before,io):
    """The session (and a finished pair journal) follow this supervisor's own lane change; False when the live change
    is not only the lane's (it is then rolled back)."""
    import lane_apply as A
    import native_switch as n
    import server_pick as S
    from pair_interfaces import state as state_interfaces
    from pair_policy import rest_order_matches
    managed=state_interfaces(state)
    pairs,order,hash_,sections=_lane_policy(backend)
    d=A.delta(before['policy'],pairs,plan['lane'],plan['kind'])
    if d is None:return False
    if plan['kind']=='server':
        if not S.policy_delta_only(before['sections'],sections,plan['lane'][0]):return False
    elif not A.filter_guard(text_before,_lane_text(io),plan['lane']):return False
    rows=network()
    trial=copy.deepcopy(rows)
    if plan['kind']=='server':
        interface=plan['plan']['backup']['tunnel']['interface']
        if before['row'] is None:return False
        for row in trial:
            if row.get('.name')==interface:
                for key in ('config','disabled'):
                    if before['row'][key] is None:row.pop(key,None)
                    else:row[key]=before['row'][key]
    if normalized_network(trial,managed)!=state['network_identity']:return False
    current=configs(managed);protected=dict(state['protected'])
    own={'wireguard':'wireguard','openvpn':'ovpnclient'}.get(plan['verify']['protocol']) if plan['kind']=='server' else None
    for name,sha in state['protected'].items():
        if name=='route_policy' or name==own:protected[name]=current[name]
        elif current[name]==sha:continue
        elif name=='firewall' and static_firewall_digest(firewall_bytes())==before['firewall_static']:protected[name]=current[name]
        else:return False
    try:updated,journal=A.rebind(state,n.journal_read(),order,hash_,d)
    except (ValueError,n.Refused):return False
    updated['network_identity']=normalized_network(rows,managed);updated['protected']=protected
    if journal is not None:n.journal_write(journal)
    state.clear();state.update(updated);save(state)
    # a12-65: the pair's own session check (rest_order_matches covers state_order_matches and the rest on the reserve)
    return rest_order_matches(state,n.journal_read(),backend.order())


def lane_restore(backend,state):
    """After a rollback (or at a resume): the session follows the live router again. Live = the recorded "before":
    the session gets its recorded order, hash, selected policy, network identity and fingerprints back (and a pair
    journal re-bound meanwhile its recorded copy), and after a server move the lane tunnel's own config fingerprint
    (GL's provider step ran again); anything else is left to the pair's normal checks (an outside change). The record
    lane_change is removed either way. Never raises."""
    import native_switch as n
    change=state.get('lane_change') if isinstance(state,dict) else None
    if change is None:return False
    restored=False
    try:
        from pair_interfaces import state as state_interfaces
        before=change['before'];managed=state_interfaces(state)
        live=backend.order()
        if live==(before['order'],before['hash']):
            journal=n.journal_read();saved=before.get('journal')
            if isinstance(saved,dict) and journal.get('phase')=='ROLLED-BACK' and journal.get('tx')==saved.get('tx') and journal!=saved:
                n.journal_write(saved)
            if normalized_network(network(),managed)==before['network_identity']:
                if live!=(state.get('order'),state.get('policy_hash')):
                    for key,value in before['session'].items():
                        if value is None:state.pop(key,None)
                        else:state[key]=copy.deepcopy(value)
                own=change.get('own')
                if own and isinstance(state.get('protected'),dict) and own in state['protected']:
                    # the rollback of a server move ran GL's update_provider_config again (server_pick.PROVIDER_SCRIPT): the
                    # lane tunnel's own config is this supervisor's write, as server_rebind re-records it
                    state['protected'][own]=configs(managed)[own]
                restored=True
    except (n.Refused,OSError,ValueError,KeyError,TypeError,AttributeError,subprocess.SubprocessError):restored=False
    try:
        state.pop('lane_change',None);save(state)
    except (OSError,ValueError,TypeError):pass
    return restored


def lane_start(backend,state,settings,revision,journal):
    """Takes the dispatcher's hand-off for the chosen extra lane when the pair rests. True: this pass applied (or tried)."""
    import lane_apply as A
    import native_switch as n
    import server_pick as S
    from agent import RUNTIME
    from auto_control import control_lock,revision_locked
    from pair_interfaces import state as state_interfaces
    chosen=lane_settings(settings)
    if chosen is None:return False
    if _lane_owner():return False  # an owner control request waits for the lock: no new lane apply delays it
    io=_lane_io();jio=dict(io,runtime=io['persist'])
    previous=_lane_journal(io)
    # a12-65: a failed repair move waits here for its reverse move (the pair at rest)
    if A.is_async(previous):return lane_rollback_async(backend,state,revision,journal,previous,io)
    if A.pending(previous):return False  # open (lane_resume) or FAILED (the owner)
    try:row=json.loads(io['read'](io['runtime']+'/'+A.REQUEST) or 'null')
    except (ValueError,TypeError,OSError):row=None
    now=time.time()
    if not A.request_valid(row,now,chosen):return False
    if isinstance(previous,dict) and previous.get('request')==row['time']:return False  # acted on once
    retry=A.lane_memory(previous,row['lane_id']).get('retry_after')
    if isinstance(retry,(int,float)) and not isinstance(retry,bool) and now<retry:return False  # back-off (lane_apply.backoff)
    repair=A.is_repair(row)
    # a12-65 (A-DESIGN §4.3): a repair move also while the traffic is on the reserve (identity.policy_hash does not depend on
    # the order and a server move never changes it); jumps and returns only at rest as before
    rest=(None,'ROLLED-BACK','COMMITTED','HELD-ON-RESERVE') if repair else (None,'ROLLED-BACK')
    if (state.get('phase')!='RUNNING' or journal.get('phase') not in rest or state.get('manual_hold') is not None
            or 'server_change' in state or 'lane_change' in state):return False
    if repair and S.vendor_busy(row['tunnel_id'],io):return False  # Nano F3: the GL switch holds its lock: wait
    memory=A.lane_memory(previous,row['lane_id'])  # step 4: this lane's memory (its record, or the record's map)
    carrying=memory.get('carrying')
    with control_lock():
        current=intent()
        if (revision_locked(RUNTIME)!=revision or current.get('mode')!='on' or current.get('revision')!=revision
                or current.get('id')!=state.get('id')):raise n.Refused('CLIENT-STOP')
        text=_lane_text(io)
        plan=A.plan_for(text,row,_lane_lists(io,text),sorted(state_interfaces(state)) if repair else None)
        extra={'request':row['time'],'times':A.times_after(previous,now),'carrying':carrying,'lanes':A.fold(previous),
               'carrying_after':{'protocol':2,'return':1}.get(plan['kind'],carrying)}
        if plan['code'] is None and plan['kind']!='server' and _lane_known(backend,_lane_profile(plan['verify'])) is False:
            plan=dict(plan,code=A.UNKNOWN)  # the tunnel to jump to cannot be checked: refused before any write
        if repair and plan['code'] is None and plan['kind']=='server':
            # a12-66/67 (SRV-NOHS): the lane's new server must pass its probe first (WireGuard handshake <= 5 s, OpenVPN connect
            # test <= 20 s; server_pick.probe) - inside the control lock, bounded; no answer -> refused before any write,
            # the server rejected; 'wait' (host tested < 60 s ago) -> nothing done this pass
            backup=plan['plan']['backup']
            # a12-71 (integration of CORE-71): with no uplink no probe can answer and a failed one is no evidence anyway - it is not
            # even started (a WireGuard probe has no 'wait' window: it would hold the control lock up to PROBE_WAIT s on every pass)
            if not S.wan_ok(io):
                _log('WAN-001: lane %s tunnel %s: no uplink with the default route: the lane server is not probed'%(row['lane_id'],row['tunnel_id']))
                return False
            # a12-71 (owner 23.11.2026, golden rule; pair.lua lane_start: the same): a WireGuard server that answered the background check of
            # a round a moment ago (the dispatcher's `verified`) is applied WITHOUT a probe of its own - the verification after the move decides
            verdict=None if (row.get('verified') is True and backup['tunnel'].get('protocol')=='wireguard') else S.probe(io,backup['tunnel'],backup['to'])
            # a12-71 (the gates of _server_start_row): a probe that failed with no uplink or before the clock sync is no evidence:
            # nothing recorded, nothing rejected, nothing refused - the lane move is asked again later (deferred like the pair's change)
            if verdict in S.PROBE_NO_EVIDENCE and not S.wan_ok(io):
                _log('WAN-001: lane %s tunnel %s: no uplink with the default route: the probe of the lane server is no evidence'%(row['lane_id'],row['tunnel_id']))
                return False
            if verdict in S.PROBE_NO_EVIDENCE and not S.clock_ok(io):
                _log('%s: lane %s tunnel %s: %s'%(S.CLOCK_UNSYNCED,row['lane_id'],row['tunnel_id'],S.TEXT[S.CLOCK_UNSYNCED]))
                S.clock_hold(io,row['tunnel_id'],row['to'],now)  # not asked again for CLOCK_HOLD s (rejected()): no probe on every pass
                return False
            try:
                import server_health
                if verdict is not None:server_health.note_probe(io,backup['tunnel'],row['to'],verdict,now)  # a12-67 (dead servers): the evidence
            except Exception:pass  # noqa: BLE001 - observation-grade evidence, never raises
            if verdict=='wait':return False
            if verdict in S.PROBE_REJECT:plan=dict(plan,code=S.probe_code(verdict,backup['tunnel'].get('protocol')))
            elif verdict is not None and S.vendor_busy(row['tunnel_id'],io):return False  # Nano a12-67 o2 D1: GL's switch started during the probe
        if plan['code'] is not None:
            _lane_save(io,dict(A.record(row['action'],row['lane_id'],{'steps':[],'undo':[]},now,extra),phase='REFUSED',note=plan['code'],
                               **A.backoff(previous,row['lane_id'],plan['code'],now)))
            if repair:S.reject(io,row['tunnel_id'],row['to'],now,count=False)  # a12-71: a failed lane's walk is no exhaustion; a12-65: the next pass picks another server, never a refusal loop
            _log('LANE-APPLY-REFUSED: lane %s %s: %s'%(row['lane_id'],row['action'],plan['code']))
            return True
        interface=plan['plan']['backup']['tunnel']['interface'] if plan['kind']=='server' else None
        try:before=_lane_snapshot(backend,state,interface)
        except (n.Refused,OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError):return False
        if not _lane_clean(state,before,journal,repair):return False
        own={'wireguard':'wireguard','openvpn':'ovpnclient'}.get(plan['verify']['protocol']) if plan['kind']=='server' else None
        state['lane_change']={'time':now,'kind':plan['kind'],'lane':plan['lane'],'lane_id':row['lane_id'],'own':own,'before':before}
        save(state)  # before the first write: a crash in between is seen by lane_resume()
        if repair:done=_lane_repair_apply(backend,state,plan,row,before,text,io,now,extra)
        else:
            rec=A.record(plan['kind'],row['lane_id'],plan['plan'],now,extra)
            def verify():
                if not _lane_pair_intact(backend,state,plan,before):return A.PAIR_DAMAGED
                checked=_lane_verify(backend,plan['verify'])
                if checked is not True:return checked
                try:return _lane_rebind(backend,state,plan,before,text,io) is True
                except (n.Refused,OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError):return False
            done=A.run(jio,rec,verify)
            if done.get('phase')=='DONE':
                state.pop('lane_change',None);save(state)
            else:lane_restore(backend,state)
            pause=A.backoff(previous,row['lane_id'],done.get('note'),now)
            if pause:
                done=dict(done,**pause);_lane_save(io,done)
    if repair:
        _log('%s: lane %s tunnel %s: %s -> %s%s'%(A.REPAIR_OK+A.LOG_NUMERIC[A.REPAIR_OK] if done.get('phase')=='VERIFYING' else 'LANE-APPLY',row['lane_id'],row['tunnel_id'],
             row['from'],row['to'],' (checking through the tunnel)' if done.get('phase')=='VERIFYING' else ': %s; %s'%(done.get('phase'),done.get('note'))))
        return True
    _log('LANE-APPLY: lane %s %s: %s%s'%(row['lane_id'],plan['kind'],done.get('phase'),'; '+done['note'] if done.get('note') else ''))
    # free route (a12-19, lane_free.after_apply): a verified move into another country is journaled with its server line,
    # the lane's check address is opened once through the lane's tunnel OUTSIDE the control lock (the owner's Stop never
    # waits for it), LANE-COUNTRY-CHANGED (and LANE-CHECK-BLOCKED) go to the log; Telegram reads status.lanes.apply
    try:
        import lane_free
        kept,line=lane_free.after_apply(io,done,row,plan.get('verify') if isinstance(plan,dict) else None)
        if line is not None:
            _lane_save(io,kept);_log(line)
    except Exception:pass  # noqa: BLE001 - observation: the verified apply stands
    return True


# ---- a12-65 (A-DESIGN §4.3, root A7): the dead-server repair is verified WITHOUT holding the control lock ------------------
# Phase 1 (_lane_repair_apply, inside lane_start's lock): lane_apply.apply_async writes the server move, the pair stays intact
# (_lane_pair_intact), the session follows the NEW server at once (_lane_rebind, also on COMMITTED / HELD-ON-RESERVE / rest
# swapped), lane_change is dropped and the lock is released; the move counts in server_pick's hourly limit (Nano F4).
# Phase 2 (lane_verify_step, every pass, no lock, no probe of its own): the monitor's check rows of the lane interface and the
# WireGuard handshake since the change decide DONE or ROLLING-BACK (the new server rejected for REJECT_HOLD s). The reverse
# move (lane_rollback_async -> _lane_reverse) runs in the lock only while the pair rests and re-binds the CURRENT session and
# pair journal (never an old snapshot: Nano F2); it waits for the pair as long as needed (reported once after REPAIR_WAIT s).
def _lane_repair_apply(backend,state,plan,row,before,text,io,now,extra):
    """Phase 1 of a repair move, inside the caller's lock. -> the lane record (VERIFYING, or ROLLED-BACK/FAILED at once)."""
    import lane_apply as A
    import native_switch as n
    import server_pick as S
    jio=dict(io,runtime=io['persist'])
    verify=plan['verify']
    rec=A.record('server',row['lane_id'],plan['plan'],now,dict(extra,reason=A.REPAIR,tunnel_id=row['tunnel_id'],interface=verify['interface'],
                 protocol=verify['protocol'],to=row['to'],**{'from':row['from']}))
    done=A.apply_async(jio,rec,now,verify['protocol']=='wireguard')
    if done.get('phase')!='VERIFYING':
        lane_restore(backend,state)
        # a12-71 (stand -70 B4 wg: the interface was restarted on the dead host again and again): a move whose steps failed was undone with
        # ifdown/ifup and nothing remembered it - the same server came back next pass. It counts in the hourly limit and the server is
        # rejected, so the next pass takes the NEXT server of the channel (the golden rule: every server inside the channel, one by one)
        if done.get('phase')!='PLANNED':
            S.record(io,row['tunnel_id'],now,count=False)
            if S.reject(io,row['tunnel_id'],row['to'],now,count=False):
                _log('%s: lane %s tunnel %s: three servers did not come up within an hour; replacements stop for 1 h'%(A.REPAIR_EXHAUSTED,row['lane_id'],row['tunnel_id']))
        return done
    S.record(io,row['tunnel_id'],now,count=False)  # Nano F4: every lane move counts in the shared hourly limit of the tunnel; a12-71: the repair of a failed lane never counts (_lane_repair_apply is repair-only)
    if not _lane_pair_intact(backend,state,plan,before):
        done=A.rollback(jio,done,A.PAIR_DAMAGED);lane_restore(backend,state)
        return done
    saved=n.journal_read()
    try:ok=_lane_rebind(backend,state,plan,before,text,io) is True
    except (n.Refused,OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError):ok=False
    if not ok:
        try:
            if n.journal_read()!=saved:n.journal_write(saved)  # nothing moved meanwhile: the pair journal exactly as it was
        except (n.Refused,OSError,ValueError,TypeError):pass
        done=A.rollback(jio,done,A.REBIND);lane_restore(backend,state)
        return done
    state.pop('lane_change',None);save(state)
    return done


# a12-70 (coordinator 22.11, stand 12:07: GL's ovpnclient retried the login about every 7 s after AUTH_FAILED - 74 failures in a
# row - while our own pause governed only our decisions): while ACCOUNT-SESSION-LIMIT-SUSPECTED holds, a GL OpenVPN client of a
# LANE whose own check failed (nothing passes through it, so nothing is lost) is taken down the GL-supported way (netifd ifdown;
# GL's ovpnclient proto stops openvpn) until the account pause ends, then brought back (ifup). Never a pair tunnel (the carrying
# channel or its reserve), never an interface a lane repair is verifying or rolling back. RAM memory: a reboot brings it up.
ACCOUNT_HOLD_FILE='lane-account-hold.json'
OVPN_HELD='OVPN-AUTH-CLIENT-HELD'
# a12-70 Codex M8 (review 22.11): the hold record follows the CONFIRMED command result, never the attempt: ifdown rc 0 -> held,
# ifup rc 0 -> released; a non-zero rc or an exec error keeps the previous record and counts the failure (the file key 'errors':
# {'up': {iface: n}, 'down': {iface: n}}; older readers ignore it). After ACCOUNT_HOLD_TRIES failed ifup the record is dropped
# (bounded: no endless ifup loop; the lane check then sees the lane as it is); after ACCOUNT_HOLD_TRIES failed ifdown that lane
# is not tried again in this pause (the counts of 'down' end with the pause).
ACCOUNT_HOLD_TRIES=3
# a12-71 OP-L1 (Opus review 22.11; Lua: pair.hold_state / hold_exec / hold_up_failed): ifdown/ifup are asynchronous netifd calls - a command
# killed after HANDSHAKE_SECONDS (rc not 0) may have done its work. So a non-zero rc (or an exec error) is checked against the interface
# (ubus network.interface.<iface> status): the state the command was for ('down' after ifdown, 'up' after ifup) confirms it (the record
# follows the state, never the rc alone). A failed ifup does not drop the record while the interface is not seen up: after
# ACCOUNT_HOLD_TRIES quick tries the next tries come every ACCOUNT_HOLD_RETRY_EVERY s (file key 'retry'), ACCOUNT_HOLD_MAX failures in
# all drop it (logged).
ACCOUNT_HOLD_MAX=12
ACCOUNT_HOLD_RETRY_EVERY=300


def hold_state(io,iface):
    """-> 'up' | 'down' | None (unknown: ubus failed, no "up" field)."""
    import server_pick as S
    try:rc,text=io['exec'](['ubus','-t','3','call','network.interface.'+str(iface),'status'],S.HANDSHAKE_SECONDS)
    except Exception:return None  # noqa: BLE001
    if rc!=0 or not isinstance(text,str) or len(text)>65536:return None
    if re.search(r'"up"\s*:\s*true',text):return 'up'
    if re.search(r'"up"\s*:\s*false',text):return 'down'
    return None


def _hold_exec(io,argv):
    """-> (confirmed, rc text) of one ifup / ifdown: confirmed by rc 0 or - OP-L1 - by the interface state the command was for (an exec
    error is a failure unless the state confirms it; never raises)."""
    import server_pick as S
    try:rc,_=io['exec'](argv,S.HANDSHAKE_SECONDS)
    except Exception:rc='error'  # noqa: BLE001 - counted as a failed attempt
    if rc==0 and not isinstance(rc,bool):return True,'0'
    want='down' if argv[0]=='ifdown' else 'up'
    if hold_state(io,argv[1])==want:return True,'%s; the interface is %s all the same'%(rc,want)
    return False,str(rc)


def _hold_retry(raw,ok_name):
    r=raw.get('retry') if isinstance(raw.get('retry'),dict) else {}
    return {k:v for k,v in r.items() if ok_name(k) and isinstance(v,(int,float)) and not isinstance(v,bool)}


def _hold_up_failed(held,eup,retry,iface,now,rc,why):
    """A failed ifup of a held lane: -> True when the record is dropped (ACCOUNT_HOLD_MAX failures), else counters / pacing updated."""
    n=eup.get(iface,0)+1
    if n>=ACCOUNT_HOLD_MAX:
        held.pop(iface,None);eup.pop(iface,None);retry.pop(iface,None)
        _log('%s: lane interface %s: ifup failed %d times (rc %s%s) and the interface is not up, the hold record is dropped'%(OVPN_HELD,iface,n,rc,why))
        return True
    eup[iface]=n
    if n>=ACCOUNT_HOLD_TRIES:retry[iface]=now+ACCOUNT_HOLD_RETRY_EVERY
    _log('%s: lane interface %s: ifup failed (rc %s%s), attempt %d of %d, still held and not up%s'%(OVPN_HELD,iface,rc,why,n,ACCOUNT_HOLD_MAX,
         ': the next try in %d s'%ACCOUNT_HOLD_RETRY_EVERY if n>=ACCOUNT_HOLD_TRIES else ': the next pass retries'))
    return False


def _hold_doc(held,errors,retry):
    doc=dict(held)
    err={d:{k:v for k,v in errors[d].items() if d=='down' or k in held} for d in ('up','down')}
    err={d:v for d,v in err.items() if v}
    if err:doc['errors']=err
    r={k:v for k,v in retry.items() if k in held}
    if r:doc['retry']=r
    return json.dumps(doc,sort_keys=True,separators=(',',':'))


def lane_account_hold(io,status,settings,rec,now):
    """-> the interfaces taken down / brought back in this pass {'down': [...], 'up': [...]} (never raises): only the
    interfaces whose ifdown / ifup returned rc 0 (Codex M8)."""
    import lanes as L
    import server_pick as S
    out={'down':[],'up':[]}
    try:
        path=io['runtime']+'/'+ACCOUNT_HOLD_FILE
        try:raw=json.loads(io['read'](path) or '{}')
        except Exception:raw={}
        raw=raw if isinstance(raw,dict) else {}
        held={k:v for k,v in raw.items() if isinstance(k,str) and S._IFACE['openvpn'].fullmatch(k)
              and isinstance(v,(int,float)) and not isinstance(v,bool)}
        errs=raw.get('errors') if isinstance(raw.get('errors'),dict) else {}
        errors={d:{k:v for k,v in (errs.get(d).items() if isinstance(errs.get(d),dict) else []) if isinstance(k,str)
                   and S._IFACE['openvpn'].fullmatch(k) and type(v) is int and v>0} for d in ('up','down')}
        retry=_hold_retry(raw,lambda k:isinstance(k,str) and S._IFACE['openvpn'].fullmatch(k) is not None)
        before=json.dumps({'h':held,'e':errors,'r':retry},sort_keys=True)
        until=S.account_blocked(io,now)
        pair={v.split(':',1)[1] for v in ((settings or {}).get('plan_source_tunnel'),(settings or {}).get('plan_target_tunnel'))
              if isinstance(v,str) and ':' in v}
        busy=rec.get('interface') if isinstance(rec,dict) and rec.get('phase') in ('VERIFYING','ROLLING-BACK') else None
        failed=[i for i in L.failed_lane_interfaces((status or {}).get('lane_checks') if isinstance(status,dict) else None)
                if S._IFACE['openvpn'].fullmatch(i) and i not in pair and i!=busy]
        errors['up']={k:v for k,v in errors['up'].items() if k in held}
        if until is None:errors['down']={}  # the pause ended: a new pause tries ifdown again
        for iface in sorted(held):
            if (until is None or now>=held[iface] or iface in pair) and now>=retry.get(iface,0):
                ok,rc=_hold_exec(io,['ifup',iface])
                if ok:
                    held.pop(iface);errors['up'].pop(iface,None);retry.pop(iface,None);out['up'].append(iface)
                    _log('%s: lane interface %s brought back up (ifup rc %s): the account pause ended'%(OVPN_HELD,iface,rc))
                    continue
                _hold_up_failed(held,errors['up'],retry,iface,now,rc,'')
        if until is not None:
            for iface in failed:
                if iface in held or errors['down'].get(iface,0)>=ACCOUNT_HOLD_TRIES:continue
                ok,rc=_hold_exec(io,['ifdown',iface])
                if ok:
                    held[iface]=until;errors['down'].pop(iface,None);out['down'].append(iface)
                    _log('%s: lane interface %s taken down until %d (ifdown rc %s): %s holds, GL would retry the login about every 7 s;'
                         ' ifup after the pause'%(OVPN_HELD,iface,int(until),rc,S.ACCOUNT_LIMIT))
                    continue
                n=errors['down'].get(iface,0)+1;errors['down'][iface]=n
                _log('%s: lane interface %s: ifdown failed (rc %s), attempt %d of %d, not held%s'%(OVPN_HELD,iface,rc,n,
                     ACCOUNT_HOLD_TRIES,': no more attempts in this pause' if n>=ACCOUNT_HOLD_TRIES else ': the next pass retries'))
        if json.dumps({'h':held,'e':errors,'r':retry},sort_keys=True)!=before:io['write'](path,_hold_doc(held,errors,retry))
    except Exception:pass  # noqa: BLE001 - the next pass looks again
    return out


# a12-70 Fable F-M1: the ifup of a held lane came only from lane_verify_step of a running session, so Auto Stop, the option
# lanes off or a pass cut short (BLOCKED, PAIR-EXTERNAL-*) left the GL client down until a reboot. The hold heals itself from
# every tick: all held lanes come back when Auto is not running or lanes are off; an expired record (until +
# ACCOUNT_HOLD_GRACE) comes back while Auto runs. Same rules as the hold (Codex M8): the record goes only after a confirmed
# ifup rc 0; ACCOUNT_HOLD_TRIES failed ifup drop it (logged, bounded).
ACCOUNT_HOLD_GRACE=60


def lane_account_release(io,now,all_,why):
    """-> the interfaces brought back up (confirmed rc 0); never raises."""
    import server_pick as S
    out=[]
    try:
        path=io['runtime']+'/'+ACCOUNT_HOLD_FILE
        text=io['read'](path)
        if not text:return out
        try:raw=json.loads(text)
        except Exception:return out  # noqa: BLE001
        if not isinstance(raw,dict):return out
        ok_name=lambda k:isinstance(k,str) and S._IFACE['openvpn'].fullmatch(k) is not None
        held={k:v for k,v in raw.items() if ok_name(k) and isinstance(v,(int,float)) and not isinstance(v,bool)}
        if not held:return out
        errs=raw.get('errors') if isinstance(raw.get('errors'),dict) else {}
        errors={d:{k:v for k,v in (errs.get(d).items() if isinstance(errs.get(d),dict) else []) if ok_name(k)
                   and type(v) is int and v>0} for d in ('up','down')}
        retry=_hold_retry(raw,ok_name)
        changed=False
        for iface in sorted(held):
            if not (all_ or now>=held[iface]+ACCOUNT_HOLD_GRACE) or now<retry.get(iface,0):continue
            ok,rc=_hold_exec(io,['ifup',iface])
            changed=True
            if ok:
                held.pop(iface);errors['up'].pop(iface,None);retry.pop(iface,None);out.append(iface)
                _log('%s: lane interface %s brought back up (ifup rc %s): %s'%(OVPN_HELD,iface,rc,why))
                continue
            _hold_up_failed(held,errors['up'],retry,iface,now,rc,', '+why)
        if changed:io['write'](path,_hold_doc(held,errors,retry))
    except Exception:pass  # noqa: BLE001 - the next tick looks again
    return out


def lane_account_settle(settings,running):
    """From the top of every tick (Lua pair.lane_account_settle): cheap without a record (one RAM read)."""
    try:
        lanes_on=lane_settings(settings) is not None
        why='Auto is not running' if not running else ('the lanes option is off' if not lanes_on else 'the hold expired')
        return lane_account_release(_lane_io(),time.time(),(not running) or not lanes_on,why)
    except Exception:return []  # noqa: BLE001


def lane_verify_step(backend,state,status,settings=None):
    """Phase 2 (a look, never the pass: always False, never raises): a VERIFYING repair record is judged by
    lane_apply.verify_verdict on the monitor's check rows (status.lane_checks, status.profiles) and, for WireGuard, the
    handshake since the change (server_pick.handshake_since). ok -> DONE (LANE-SERVER-REPAIR); no handshake / no good row by
    the deadlines -> ROLLING-BACK (WG-SERVER-NO-HANDSHAKE / LANE-SERVER-REPAIR-FAILED), the new server rejected
    (server_pick.reject; the third one within an hour: LANE-SERVER-REPAIR-EXHAUSTED)."""
    import lane_apply as A
    import server_pick as S
    if lane_settings(settings) is None:return False  # option lanes off: the lane io is never read
    try:
        io=_lane_io();rec=_lane_journal(io)
        lane_account_hold(io,status,settings,rec,time.time())  # a12-70: no GL login storm while the account is suspected
        if not A.is_async(rec) or rec.get('phase')!='VERIFYING':return False
        now=time.time()
        rows=[r for key in ('lane_checks','profiles') for r in ((status or {}).get(key) or []) if isinstance(r,dict)] if isinstance(status,dict) else []
        shook=S.handshake_since(io,rec.get('interface'),rec.get('changed_at')) if rec.get('protocol')=='wireguard' else None
        verdict=A.verify_verdict(rec,rows,shook,now)
        if verdict=='wait':return False
        done=A.verify_finish(rec,verdict,now)
        # a12-66 (dead servers) + a12-70 (owner 22.11: the lane repair follows the rules of the pair's server change; Lua:
        # pair.lane_verify_step): the outcome through server_health_note - the verified server works (its AUTH_FAILED count
        # ends); a failed one before the clock sync or without an uplink is no evidence (SERVER-CHECK-CLOCK-UNSYNCED), an
        # AUTH_FAILED below server_auth_fails pauses the server for 120 s (OVPN-AUTH-RETRY-PAUSED), from two hosts within
        # 10 min or at the account budget it is the account (ACCOUNT-SESSION-LIMIT-SUSPECTED); then the server is not rejected
        at=rec.get('changed_at');at=at if isinstance(at,(int,float)) and not isinstance(at,bool) else None
        pending={'tunnel_id':rec.get('tunnel_id'),'protocol':rec.get('protocol'),'interface':rec.get('interface'),'started':at,
                 'change':{'from':rec.get('from'),'to':rec.get('to')}}
        up=(S.interface_up(io,rec.get('interface')) is True) if verdict!='ok' and rec.get('protocol')=='openvpn' else None
        how=server_health_note(io,pending,now,verdict=='ok',False,up)
        if verdict!='ok' and not (isinstance(how,dict) and how.get('skip') is True) and S.reject(io,rec.get('tunnel_id'),rec.get('to'),now,count=not A.is_repair(rec)):done=dict(done,exhausted=True)
        if verdict!='ok' and A.is_repair(rec):S.reject(io,rec.get('tunnel_id'),rec.get('from'),now,count=False)  # a12-71: the failed origin is skipped too: the walk never returns to it
        if verdict!='ok' and isinstance(how,dict) and how.get('event')==S.CLOCK_UNSYNCED:S.clock_hold(io,rec.get('tunnel_id'),rec.get('to'),now)  # a12-71 (Nano ac50b097 X1)
        _lane_save(io,done)
        what='%s%s: lane %s tunnel %s: %s -> %s'%(done.get('code'),A.LOG_NUMERIC.get(done.get('code'),''),rec.get('lane_id'),rec.get('tunnel_id'),rec.get('from'),rec.get('to'))
        _log(what+(' verified through the tunnel' if verdict=='ok' else '; the previous server comes back when the pair rests'+((how or {}).get('note') or '')))
        if isinstance(how,dict) and how.get('event'):
            _log('%s: lane %s tunnel %s: %s -> %s%s'%(how['event'],rec.get('lane_id'),rec.get('tunnel_id'),rec.get('from'),rec.get('to'),
                                                      how.get('note') or ''))
        if done.get('exhausted'):_log('%s: lane %s tunnel %s: three servers did not come up within an hour; replacements stop for 1 h'
                                      %(A.REPAIR_EXHAUSTED,rec.get('lane_id'),rec.get('tunnel_id')))
    except Exception:pass  # noqa: BLE001 - a look only: the next pass looks again
    return False


def _lane_reverse(backend,state,rec,io):
    """The reverse server move of a repair record, in the caller's lock: the router back to the previous server and the
    session re-bound from what is live NOW (the session must follow the live router first - else only the router is put
    back and the pair's own checks decide). -> the record (ROLLED-BACK / FAILED)."""
    import lane_apply as A
    import native_switch as n
    jio=dict(io,runtime=io['persist'])
    backup=rec.get('backup') if isinstance(rec.get('backup'),dict) else {}
    tunnel=backup.get('tunnel') if isinstance(backup.get('tunnel'),dict) else {}
    plan={'kind':'server','lane':[tunnel.get('section')],'plan':{'backup':backup},'verify':{'protocol':tunnel.get('protocol')}}
    clean=False;before=None
    try:
        before=_lane_snapshot(backend,state,tunnel.get('interface'))
        clean=isinstance(state,dict) and _lane_clean(state,before,n.journal_read(),True)
    except (n.Refused,OSError,ValueError,KeyError,TypeError,AttributeError,subprocess.SubprocessError):clean=False
    done=A.rollback(jio,rec,rec.get('note') or A.REPAIR_FAILED)
    if done.get('phase')=='ROLLED-BACK' and clean:
        try:
            saved=n.journal_read()
            if _lane_rebind(backend,state,plan,before,None,io) is not True:
                if n.journal_read()!=saved:n.journal_write(saved)
                _log('LANE-APPLY: lane %s: the repair rollback put the router back; the pair checks the session itself'%rec.get('lane_id'))
        except (n.Refused,OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError):pass
    return done


def lane_rollback_async(backend,state,revision,journal,rec,io):
    """The reverse move of a failed repair (ROLLING-BACK), in the lock, only while the pair rests (session RUNNING, pair journal
    at rest or on the reserve, no manual hold, no server or lane change, the GL switch idle). True when it acted."""
    import lane_apply as A
    import native_switch as n
    import server_pick as S
    from agent import RUNTIME
    from auto_control import control_lock,revision_locked
    if rec.get('phase')!='ROLLING-BACK':return False  # VERIFYING: lane_verify_step decides
    now=time.time()
    rest=(isinstance(state,dict) and state.get('phase')=='RUNNING' and journal.get('phase') in (None,'ROLLED-BACK','COMMITTED','HELD-ON-RESERVE')
          and state.get('manual_hold') is None and 'server_change' not in state and 'lane_change' not in state
          and not S.vendor_busy(rec.get('tunnel_id'),io))
    if not rest:
        since=rec.get('rollback_since')
        if isinstance(since,(int,float)) and not isinstance(since,bool) and now-since>=A.REPAIR_WAIT and rec.get('wait_noted') is not True:
            _lane_save(io,dict(rec,wait_noted=True))
            _log('%s: lane %s: the rollback waits for the pair to rest (%d s)'%(A.REPAIR_FAILED,rec.get('lane_id'),now-since))
        return False
    with control_lock():
        current=intent()
        if (revision_locked(RUNTIME)!=revision or current.get('mode')!='on' or current.get('revision')!=revision
                or current.get('id')!=state.get('id')):raise n.Refused('CLIENT-STOP')
        done=_lane_reverse(backend,state,rec,io)
    _log('LANE-APPLY: lane %s server: %s; %s'%(rec.get('lane_id'),done.get('phase'),done.get('note')))
    return True


def lane_resume(backend,state):
    """An open lane record (a crash or a power cut inside an apply) is rolled back, and the session follows the live
    router (lane_restore). At the supervisor start and at the start of a pass. Never raises. True when it acted.
    a12-65: a repair record the session already follows (VERIFYING / ROLLING-BACK, no lane_change) is not rolled back here:
    a VERIFYING one becomes ROLLING-BACK and lane_start reverses it with the session re-bound once the pair rests (Nano F7)."""
    import lane_apply as A
    acted=False
    try:
        io=_lane_io();rec=_lane_journal(io)
        if A.is_async(rec) and not (isinstance(state,dict) and 'lane_change' in state):
            if rec.get('phase')=='VERIFYING':
                _lane_save(io,dict(rec,phase='ROLLING-BACK',note='resumed after a restart',code=A.REPAIR_FAILED,rollback_since=time.time()))
                _log('LANE-APPLY-RESUMED: lane %s server: the repair under verification is rolled back when the pair rests'%rec.get('lane_id'))
                acted=True
            rec=None  # nothing else to do here
        if isinstance(rec,dict) and rec.get('phase') in A.OPEN:
            from auto_control import control_lock
            with control_lock():
                out=A.resume(dict(io,runtime=io['persist']),rec)
                if isinstance(out,dict) and rec.get('phase')=='PLANNED':_lane_save(io,out)
            _log('LANE-APPLY-RESUMED: lane %s %s: %s'%(rec.get('lane_id'),rec.get('kind'),out.get('phase') if isinstance(out,dict) else None))
            acted=True
    except Exception:pass  # noqa: BLE001 - never stops the supervisor start; the pair's own checks still run
    if isinstance(state,dict) and 'lane_change' in state:
        lane_restore(backend,state);acted=True
    return acted


def lane_resume_boot(backend):
    """The supervisor start (native_switch.serve, before it compares a pair journal with the live order)."""
    try:state=read_state()
    except (OSError,ValueError):state=None
    io=None
    try:io=_lane_io()
    except Exception:return False  # noqa: BLE001
    rec=_lane_journal(io)
    import lane_apply as A
    if not (isinstance(rec,dict) and rec.get('phase') in A.OPEN) and not (isinstance(state,dict) and 'lane_change' in state):return False
    boot_step('lane apply resume')
    return lane_resume(backend,state if isinstance(state,dict) else None)
