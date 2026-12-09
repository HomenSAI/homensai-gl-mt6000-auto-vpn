"""HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE

a12-11 OWN EARLY CARRY at tunnel-up (owner 12.11.2026; measured alpha12-10: tunnel up ~71 s, GL's vendor worker busy until ~96-144 s).
Entry points in pair_auto (own_step / own_tick / own_then_early / own_cleanup_start / own_session_release); every helper of pair_auto
is reached through the module (p.X) so the tests patch one place. Lua twin: lua/pair_own.lua. See the Lua header for the rules."""
import lab_switch
import pair_auto as p
import takeover_journal
import wg_seed as wgs
import wg_endpoint_fix as wef
import fw_zone_restore as fzr

OWN_CHECK_EVERY=5
OWN_READY_HOLD=5
OWN_FAILS=2
# a12-17 (plug 12.11.2026 alpha12-15 P10): the fixed 240 s bound released the carry at ~310 s uptime while the session was HELD
# KERNEL-POLICY-UNVERIFIED for ~9 min, a 533 s LAN gap. The carry now stays while a session of this boot is not yet carried by
# GL. It goes once GL routes the LAN continuously for OWN_READY_HOLD s, or at this safety ceiling from the carry's own_at.
# (Lua: OWN_SESSION_CEILING)
OWN_SESSION_CEILING=3600
# a12-20 (owner 12.11.2026: once the LAN client is online after a power cut it is never interrupted again; plug alpha12-18 P2 x3:
# 6-7.5 s gaps 7-13 s after 'own carry handed to GL', right before the resumed session's begin): with Auto wanted, the own carry is
# not handed off before this boot's session begins (begin then keeps the guard VPN-only, own_vpn_guard) and goes only by SESSION-GL.
# Bound from own_at; after it the hand-off as before. (Lua: OWN_BEGIN_WAIT)
OWN_BEGIN_WAIT=300
# a12-22 review D2: own_step holds SESSION-GL for a pending boot rebuild (pair_auto.boot_rebuild_pending) at most this long from the
# first pending pass (rebuild_kept) or the last rebuild try, whichever is later: a rebuild that is never needed is never tried, so
# 'never tried' alone must not hold the carry for the whole open handover (about one rebuild plus TRIES * EVERY). (Lua: OWN_REBUILD_WAIT)
OWN_REBUILD_WAIT=45
# a12-24 (plug alpha12-23 P3, power cut in RESTORING: the boot cleanup returned to the primary and ended the old session STOPPED at
# 244.2 s; SESSION-GL released the carry at 244.3 s because the session mark of the refused boot handover (101 s) said 'a session began';
# the resumed Start's begin() then found no carry and armed the self-releasing LAN-wide block for its client waits: the LAN client had
# no internet 252.7-260.4 s). SESSION-GL now releases only while the session of this boot is RUNNING and no switch of it is live; between
# sessions (STARTING / STOPPING / STOPPED) the carry stays and begin() keeps the guard VPN-only (own_vpn_guard). The hold restarts after
# it. Bounded by OWN_BEGIN_WAIT from the first such pass (between_kept), then the rules as before. (Lua: OWN_BETWEEN)
# review G2: FAILED too - the boot resume presses Start again after a failed one (boot_resume start_failed, BACKOFF), and that begin()
# would arm the LAN-wide block without a carry; a FAILED that stays is released after OWN_BEGIN_WAIT as any other
OWN_BETWEEN=('STARTING','STOPPING','STOPPED','FAILED')
# a12-24 (plug alpha12-23 P2: the own carry on OpenVPN stopped carrying ~5 s after wgclient1's ifup (GL's hotplug: firewall reload,
# rtp2.sh interface_status_change, conntrack clean); the 5 s cadence + OWN_FAILS noticed it ~8.5 s later): the carrier is probed at every
# pass (at most every OWN_EVENT_EVERY s) after one failed probe and while a pair tunnel came up less than OWN_EVENT_WINDOW s ago (netifd
# uptime). (Lua: OWN_EVENT_WINDOW / OWN_EVENT_EVERY)
OWN_EVENT_WINDOW=30
OWN_EVENT_EVERY=1
# a12-24 review E1: OWN_FAILS failed probes move the carry only when they span at least OWN_FAIL_SPAN s (failed_since: the first failure
# of the run), so two probes 1 s apart inside one GL ifup blip never move it and reset the LAN flows; the 5 s cadence spans it anyway.
# E2: the netifd uptime of the pair is read at most every OWN_UPTIME_EVERY s. (Lua: OWN_FAIL_SPAN / OWN_UPTIME_EVERY)
OWN_FAIL_SPAN=3
OWN_UPTIME_EVERY=2
_uptime_memo={}  # review E2: 'at', 'value' of the last read (this process)


def _active(marker):
    return isinstance(marker,dict) and marker.get('own') is True


def _held(phase):
    return phase in ('COMMITTED','HELD-ON-RESERVE')


def _row(marker,**fields):
    """A copy of the marker with fields set (None removes a field). Lua: row."""
    row=dict(marker) if isinstance(marker,dict) else {}
    for key,value in fields.items():
        if value is None:row.pop(key,None)
        else:row[key]=value
    return row


def _num(value):
    return value if type(value) in (int,float) else None


# a12-33 (plug P3 a1228..a1232: LAN DNS dead 28-37 s in every P3, from GL's dnsmasq restart to the carry's removal; p3-snapshots a1231:
# the questions reach our cache - the DNAT and the HOMENSAI_CARRY_IN counters grow together): LAN DNS goes to the router's resolver as
# soon as GL has restarted its dnsmasq after the carry was placed AND that resolver answers (dns_release; the carry itself stays), one
# line OWN-CARRY-DNS-HANDED. The cache's counters (questions by the DNAT rule, answers by HOMENSAI_CARRY_OUT) are sampled at every pass:
# at least OWN_DNS_STALL_MIN questions in OWN_DNS_STALL_SPAN s and not one answer = OWN-CARRY-DNS-STALL (one line), then at once the
# hand-over when the router's resolver answers, else the redirect to own_carry.DNS_SERVER through the carrier. Lua: dns_side.
OWN_DNS_STALL_SPAN=5
OWN_DNS_STALL_MIN=3
# a12-41 (b) (plug a1239, 100 ms probe: the hand-over came 1.3-5 s after GL's new dnsmasq started, +2.5...+7.6 s after its SIGTERM; the next
# own_step pass was waited for): after GL's dnsmasq restart the router resolver is asked again every OWN_DNS_POLL_STEP s inside the same
# pass until it answers (at most OWN_DNS_POLL_TRIES asks and OWN_DNS_POLL_SECONDS s), so OWN-CARRY-DNS-HANDED follows its first answer.
# Only while our cache still serves (no stall): the wait costs the LAN nothing. Lua: pair_own.lua await_gl
OWN_DNS_POLL_STEP=0.2
OWN_DNS_POLL_TRIES=15
OWN_DNS_POLL_SECONDS=6.0
# a12-48 EXPERIMENT SWITCHES (stand-only, lab_switch.py; every default = -47): H3 lab.dns_stall_span / lab.dns_stall_min replace
# OWN_DNS_STALL_SPAN / OWN_DNS_STALL_MIN; lab.dns_handback 'start' (default: the hand-over follows GL's dnsmasq START, as before),
# 'stop-server' (GL's dnsmasq instances going down - fewer live than this carry has seen - send LAN DNS at once to own_carry.DNS_SERVER
# through the carrier, then the hand-over at GL's start as before) or 'stop-router' (at the same moment LAN DNS goes to the router's
# resolver without its proof). H2 lab.fw_repair 'pass' (default: the read-first repair at every check) or 'fast' (at every pass).
# Lua: pair_own.lua stall_span / stall_min / handback / fw_fast


def _stall_span():
    return lab_switch.get('dns_stall_span')


def _stall_min():
    return lab_switch.get('dns_stall_min')


def _handback_stop(backend,marker,now):
    """a12-48 H3: with lab.dns_handback 'stop-server'/'stop-router', GL's dnsmasq going down (backend.gl_dns_live below the most live
    instances this carry has seen) moves LAN DNS at once. Returns the marker. Never raises. Lua: handback_stop."""
    try:
        mode=lab_switch.get('dns_handback')
        live_of=getattr(backend,'gl_dns_live',None)
        if mode=='start' or not callable(live_of):return marker
        live=live_of()
        if type(live) is not int:return marker
        peak=marker.get('dns_live_peak')
        peak=peak if type(peak) is int else 0
        if live>peak:return p.carry_store(_row(marker,dns_live_peak=live))
        if live>=peak:return marker
        dev=marker.get('dev')
        if mode=='stop-server':
            if _num(marker.get('dns_server')) is not None:return marker
            if backend.own_dns_server() is True:
                marker=p.carry_store(_row(marker,dns_server=now,dns_sample=None,dns_live_peak=live))
                _dns_mode(backend,marker)
                lab_switch.action('dns_handback','GL dnsmasq down (%d of %d live) at %d s, LAN DNS to %s:53 through %s'%(live,peak,int(now),'1.1.1.1',dev))
            return marker
        if backend.own_dns_release() is True:
            marker=p.carry_store(_row(marker,dns_handed=now,dns_sample=None,dns_live_peak=live))
            _dns_mode(backend,marker)
            p.carry_log('OWN-CARRY-DNS-HANDED: LAN DNS handed to the router resolver (GL dnsmasq stopped, lab dns_handback) while the carry stays on %s at %d s'%(dev,int(now)))
            lab_switch.action('dns_handback','GL dnsmasq down (%d of %d live) at %d s, LAN DNS handed to the router resolver without proof'%(live,peak,int(now)))
        return marker
    except Exception:return marker  # noqa: BLE001


def _pause(seconds):
    import time
    time.sleep(seconds)


def _mono():
    import time
    return time.monotonic()


def _await_gl(backend,patient):
    """The router resolver answers (one ask; with patient: asked again until it does, bounded). One journal event 'dns' per wait. Lua: await_gl."""
    # a12-41 (Nano round 10 G2: up to ~9 s under carry.lock): the window counts from before the first ask and every ask of a patient
    # wait is quick (own_carry.DNS_POLL_PROOF_SECONDS), the limit checked after each: at most ~OWN_DNS_POLL_SECONDS + 1 s
    end=_mono()+OWN_DNS_POLL_SECONDS
    asks=1;ok=(backend.gl_dns_proof(True) if patient else backend.gl_dns_proof()) is True
    if not ok and patient:
        while not ok and asks<OWN_DNS_POLL_TRIES and _mono()+OWN_DNS_POLL_STEP<end:
            _pause(OWN_DNS_POLL_STEP)
            asks+=1;ok=backend.gl_dns_proof(True) is True
    if patient:takeover_journal.event('dns',{'step':'gl_proof','asks':asks,'ok':int(ok)})
    return ok


def _fresh_uptime(fallback):
    try:return float(p._uptime())
    except Exception:return fallback  # noqa: BLE001


def _dns_mode(backend,marker):
    """The DNS mode own_install must keep (the backend reads own_dns_mode): 'off' after the hand-over, 'server' after a stall without a
    proven router resolver, else None (the cache). Lua: dns_mode."""
    mode='off' if isinstance(marker,dict) and _num(marker.get('dns_handed')) is not None else 'server' if isinstance(marker,dict) and _num(marker.get('dns_server')) is not None else None
    try:backend.own_dns_mode=mode
    except Exception:pass  # noqa: BLE001
    return mode


def _dns_side(backend,marker,now):
    """One look at the DNS of an active carry (see above). Returns the marker. Never raises. Lua: dns_side."""
    try:
        if not all(callable(getattr(backend,name,None)) for name in ('own_dns_counters','gl_dns_started','gl_dns_proof','own_dns_release','own_dns_server')):
            return marker
        if _num(marker.get('dns_handed')) is not None:return marker
        dev=marker.get('dev');own_at=_num(marker.get('own_at'))
        stall=None
        if _num(marker.get('dns_server')) is None:
            counters=backend.own_dns_counters()
            sample=dict(counters,t=now) if isinstance(counters,dict) else None
            before=marker.get('dns_sample')
            if sample is not None and isinstance(before,dict):
                import own_carry
                stall=own_carry.dns_stalled(before,sample,_stall_span(),_stall_min())  # a12-48 H3: defaults 5 s / 3
                at=_num(before.get('t'))
                if stall is not None or at is None or now-at>=_stall_span():
                    marker=p.carry_store(_row(marker,dns_sample=sample))
            elif sample is not None or before is not None:
                marker=p.carry_store(_row(marker,dns_sample=sample))
        if stall is None:
            marker=_handback_stop(backend,marker,now)  # a12-48 H3 (default 'start': nothing)
            if _num(marker.get('dns_handed')) is not None:return marker
        started=backend.gl_dns_started()
        # a12-45: a start after this pass took `now` (while its probe or repair ran) counts at once, not one pass later
        restarted=own_at is not None and isinstance(started,(int,float)) and own_at<started<=max(now,_fresh_uptime(now))
        if not restarted and stall is None:return marker
        proven=_await_gl(backend,restarted and stall is None)
        if stall is not None:
            action='handed to the router resolver' if proven else 'LAN DNS to %s through %s'%('1.1.1.1:53',dev)
            p.carry_log('OWN-CARRY-DNS-STALL: %d LAN questions and %d answers of the cache in %d s on %s; %s at %d s'
                        %(stall[0],stall[1],_stall_span(),dev,action,int(now)))
        if proven:
            if backend.own_dns_release() is True:
                why='GL dnsmasq restarted at %d s'%int(started) if restarted else 'stalled cache'
                p.carry_log('OWN-CARRY-DNS-HANDED: LAN DNS handed to the router resolver (%s) while the carry stays on %s at %d s'%(why,dev,int(now)))
                marker=p.carry_store(_row(marker,dns_handed=now,dns_sample=None))
                _dns_mode(backend,marker)
            return marker
        if stall is not None and backend.own_dns_server() is True:
            marker=p.carry_store(_row(marker,dns_server=now,dns_sample=None))
            _dns_mode(backend,marker)
        return marker
    except Exception:return marker  # noqa: BLE001


def _code(error):
    return str(error.args[0]) if getattr(error,'args',None) else type(error).__name__


def own_gate(backend):
    """(None, journal phase) while the own carry may act, else (the first failing gate, None). Read-only. Lua: pair.own_gate."""
    import native_switch as n
    if backend.carry_platform() is not True:return 'BOOT-CARRY-PLATFORM',None
    if p.boot_mode(backend.policy().get('settings',{}))!='fast':return 'MODE',None
    from boot_resume import wanted
    want=wanted()
    if (want[0] if isinstance(want,tuple) else want) is not True:return 'BOOT-CARRY-NOT-WANTED',None
    # a12-11 (MT3000 11.11.2026, calm power cut: the boot resume began a session at ~55 s and the a12-10 early carry stopped at
    # 'SESSION' -> LAN internet only at ~215 s): a session of this boot no longer blocks the own carry; the own carry stays until
    # GL's path is verified (hand-off) and own_session_release keeps it while that path is not ready
    try:journal=n.journal_read()
    except n.Refused:return 'JOURNAL',None
    phase=journal.get('phase') if isinstance(journal,dict) else None
    # boot-B/P2: the boot rollback of a switch cut by the power (its RAM mark of this boot and this tx) carries the LAN first;
    # a live switch (no mark, another tx) never
    if phase in p.ROLLBACK_PHASES and p.carry_rollback_live(journal):return None,phase
    if phase not in (None,'ROLLED-BACK') and not _held(phase):return 'JOURNAL',None
    return None,phase


def own_release(backend,marker,reason,final=True):
    """Remove the own pieces; the marker follows only after a verified removal. Lua: pair.own_release."""
    try:removed=backend.own_remove()
    except Exception:removed=False  # noqa: BLE001
    if removed is not True:
        p.carry_log('fast boot: own carry removal failed (%s)'%reason);return False
    at=float(p._uptime())
    if _active(marker):
        p.carry_store(_row(marker,own=False,swapped=False,done=final is True,released=reason,own_removed_at=at))
    p.carry_log('fast boot: own carry removed (%s) at %d s'%(reason,int(at)))
    return True


# a12-19 C (plug 12.11.2026 alpha12-18 P10/P9: the own carry on OpenVPN at 69-70 s, the client's first HTTPS ~29 s after it, ~12 s on
# WireGuard): when both pair tunnels are up, WireGuard is tried first. On the first placement an OpenVPN tunnel that came up less than
# OWN_WG_GRACE s ago (netifd's interface uptime, backend.tunnel_uptime; unknown = no wait) waits for a WireGuard member of the pair
# that is not up yet. Owner rule 11.11 (any first VPN): after the grace, or with no WireGuard member, the first tunnel that is up and
# passes the probe carries. Only with a settled journal (none / ROLLED-BACK: the P1/P5/P9/P10 boots); a held reserve or a boot rollback
# keeps the saved order as before (the held reserve's 'stay' rule and the rollback are unchanged). Lua: pair_own.lua pick
# a12-39 (owner decision 16.11.2026): 8 -> 5 s. Plug cycles -28...-36 (77 boots, p5-analysis): the WireGuard handshake came within
# 4 s of the OpenVPN ifup in 48 boots, 5.6-8.8 s after it in 4 and 55-62 s after it in 25; in the late boots the wait ran out and
# OpenVPN carried anyway, so the shorter wait hands the LAN the carry ~3 s earlier there; WireGuard stays first when it comes in time.
OWN_WG_GRACE=5


def _wireguard(member):
    return isinstance(member.get('interface'),str) and member['interface'].startswith('wgclient')


def _young(backend,member):
    """The member's tunnel came up less than OWN_WG_GRACE s ago (netifd); unknown or any error -> False. Lua: young."""
    try:
        uptime=getattr(backend,'tunnel_uptime',None)
        age=uptime(member) if callable(uptime) else None
    except Exception:return False  # noqa: BLE001
    return type(age) in (int,float) and 0<=age<OWN_WG_GRACE


def _settled(phase):
    return phase in (None,'ROLLED-BACK')


def _order(backend,members,skip,prefer=False):
    """a12-21: the members netifd reports up (skip excluded) in the try order. WireGuard goes first when prefer. The result is []
    while a young OpenVPN tunnel waits for WireGuard (OWN_WG_GRACE, first placement only). No probe. Lua: try_order."""
    up=[member for member in members if member['id']!=skip and backend.tunnel_up(member) is True]
    if prefer and skip is None and up and not any(_wireguard(m) for m in up):
        waiting=any(_wireguard(m) and m['id'] not in [x['id'] for x in up] for m in members)
        if waiting and any(_young(backend,m) for m in up):return []
    if prefer:up=[m for m in up if _wireguard(m)]+[m for m in up if not _wireguard(m)]
    return up


def _pick(backend,members,skip,prefer=False):
    for member in _order(backend,members,skip,prefer):
        if backend.recheck(member['id'],p.EARLY_PROBE_SECONDS) is True:
            dev=backend.tunnel_device(member)
            if isinstance(dev,str) and dev:return member,dev
    return None,None


# a12-23 F1 (plug alpha12-21 P6, power cut during a settings save: 'PAIR-OUTSIDE-CHANGE-GUARD: no VPN tunnel up, LAN blocked until Start
# or Stop' at ~57 s, the own carry on WireGuard at ~68 s, yet the client's first HTTPS only at 130-141 s in 6 of 8 cycles, ~85 s
# elsewhere): a self-releasing LAN-wide block (nft forward hook, priority -310, ahead of our iptables carry chains) installed before
# any tunnel was up - by the outside-change hold, a begin or a restore step - dropped the LAN the carry routed until it expired or a
# later guard replaced it. After every own_step pass that keeps the carry active on a pair tunnel netifd reports up (the own_vpn_guard
# condition; the watcher runs ~1 s and at once on a tunnel ifup kick), our guard is made to let the LAN into the carrier: a LAN-wide
# block becomes VPN-only on the up tunnels, and a VPN-only guard that misses the carrier (a carry moved, a second tunnel up later) is
# extended by it. LAN -> WAN and IPv6 stay dropped, so the outside-change guard keeps its purpose. The end stays the same (backend
# guard_narrow): a narrowed block ends exactly when its full block would have, a permanent guard stays permanent, Start/Stop end it.
# Only an EXISTING guard is rewritten, in one nft transaction that aborts when the table is gone; the control revision is read
# first and the Stop gate re-checked after it, the write dispatched under the control lock (a Stop since then refuses it). With Auto
# off the carry gate is closed: nothing of ours blocks the LAN. One line BOOT-CARRY-GUARD-NARROWED per write. Never raises.
# Lua: pair_own.lua guard_narrow / narrow_after
def _revision():
    """The current control revision (read under the control lock, which the carry callers never hold). Lua: pair.own_revision."""
    from auto_control import current_revision
    return current_revision()


def _guard_narrow(backend,marker,revision=None):
    narrow=getattr(backend,'guard_narrow',None);state=getattr(backend,'guard_state',None)
    if not callable(narrow) or not callable(state) or not _active(marker):return False
    try:
        dev=marker.get('dev')
        if not isinstance(dev,str) or not dev:return False
        have=state()
        if have is None or (have!='full' and dev in have):return False
        try:devices=backend.devices()
        except Exception:devices=None  # noqa: BLE001 -- one unreadable profile: the carrier's own netifd state below
        devices=[d for d in devices if isinstance(d,str) and d] if isinstance(devices,(list,tuple)) else []
        if dev not in devices:
            # the carrier itself up (netifd, the carry's own reader) with its device: VPN-only on it (never the WAN), else the guard stays
            carrier=[m for m in backend.carry_pair() if m.get('id')==marker.get('carrier')]
            if not carrier or backend.tunnel_up(carrier[0]) is not True or backend.tunnel_device(carrier[0])!=dev:return False
            devices.append(dev)
        written=narrow(sorted(set(devices)),revision)
        if not written:return False
        p.carry_log('BOOT-CARRY-GUARD-NARROWED: the guard lets the LAN only into %s (own carry on %s) at %d s'
                    %(' '.join(written),marker.get('carrier'),int(float(p._uptime()))))
        return True
    except Exception:return False  # noqa: BLE001


def _narrow_after(backend):
    """a12-23 F1: after a pass that left the carry active. The revision first, then the Stop gate and the marker again. Never raises."""
    try:
        if not callable(getattr(backend,'guard_state',None)) or not callable(getattr(backend,'guard_narrow',None)):return False
        revision=_revision()
        from boot_resume import wanted
        want=wanted()
        if (want[0] if isinstance(want,tuple) else want) is not True:return False
        marker=p.carry_marker()
        return _active(marker) and _guard_narrow(backend,marker,revision)
    except Exception:return False  # noqa: BLE001


def _place(backend,members,member,dev,phase,marker,move=False):
    saved=members[0]['id'];now=float(p._uptime())
    intent=p.carry_store(_row(marker,own=True,early=True,carrier=member['id'],primary=saved,dev=dev,swapped=False,done=False,used=True,
                              stay=(member['id']!=saved and _held(phase)),probed=now,fails=0,ready_since=None,
                              switch_kept=None,session_ready_since=None,probe_kept=None,repair_code=None,follow_kept=None,
                              follow_tried=None,unproven=None,failed_since=None))  # intent first
    try:table=backend.own_install(dev)
    except Exception as error:  # noqa: BLE001
        code=_code(error)
        if move:
            # a12-20 (make-before-break): a failed move keeps the carry on the old carrier - its marker back, its pieces repaired at once
            back=p.carry_store(marker)
            p.carry_log('fast boot: own carry move to %s failed %s, kept on %s'%(member['id'],code,back.get('carrier')))
            _repair(backend,back)
            return code
        try:backend.own_remove()
        except Exception:pass  # noqa: BLE001
        p.carry_store(_row(intent,own=False,swapped=False,done=False,released='INSTALL'))
        p.carry_log('fast boot: own carry install failed %s'%code)
        return code
    # a12-20 review: a move keeps the carry's start (OWN_BEGIN_WAIT / OWN_SESSION_CEILING / OWN_HANDOVER_BOUND count from it)
    kept=_num(marker.get('own_at')) if move and isinstance(marker,dict) else None
    p.carry_store(_row(intent,own_at=now if kept is None or kept>now else kept,own_table=str(table)))
    p.boot_carry({'id':member['id'],'name':member['id']},'source' if member['id']==saved else 'target')
    p.fast_boot_write('carrying',member['id'])
    p.carry_log('fast boot: own carry on %s at %d s'%(member['id'],int(now)))
    return 'OWN-ON'


def _place_first(backend,members,phase,marker):
    """a12-21 A (T_lan): the first placement with a settled journal does NOT wait for the probe.

    - The first member netifd reports up with a device (WireGuard first; the OWN_WG_GRACE wait kept) gets the carry at once.
      The marker is written before the kernel (_place).
    - Then ONE quick probe runs through the same tunnel.
    - Fail-closed: table 5100 holds only 'default dev <tunnel>' and the blackhole default, never main/WAN. The LAN goes into the
      tunnel or nowhere.
    - Probe False: fails=1, unproven, failed_since are recorded. a12-26 C (plug alpha12-23/-24: ONE failed early probe inside GL's
      firewall reload of the other tunnel's ifup moved the carry and reset the LAN flows): no move here; own_step retries the probe
      at every pass (unproven) and moves make-before-break only after OWN_FAILS failures spanning OWN_FAIL_SPAN s, as on every other
      path (never released to nothing).
    - An unknown answer (None) counts as no failure, like own_step.

    Lua: place_first."""
    member=dev=None
    for candidate in _order(backend,members,None,True):
        found=backend.tunnel_device(candidate)
        if isinstance(found,str) and found:
            member,dev=candidate,found;break
    if member is None:return 'WAIT'
    status=_place(backend,members,member,dev,phase,marker)
    if status!='OWN-ON':return status
    if backend.recheck(member['id'],p.EARLY_PROBE_SECONDS) is not False:return 'OWN-ON'
    placed=p.carry_marker()
    if not _active(placed) or placed.get('carrier')!=member['id']:return 'OWN-ON'
    now=float(p._uptime())
    # a12-21 review: unproven -> own_step checks it at every pass within the window (the old watcher cadence)
    p.carry_store(_row(placed,probed=now,fails=1,unproven=True,failed_since=now))  # review E1: the run starts here
    p.carry_log('fast boot: own carry probe failed on %s right after placing at %d s; retried before any move'%(member['id'],int(now)))
    return 'OWN-ON'


def _follow_gl(backend,members,marker,first,phase,switch_phase,now):
    """a12-21 B (tunnel-preserving release): GL routes the LAN, proven for OWN_READY_HOLD s, by ANOTHER tunnel than the carrier.

    - The release must not change the egress. So the carry first follows GL: a make-before-break move of OUR table onto GL's
      first member, only when that tunnel passes our probe. The carrier's flows are reset there (FLOW-RESET-MOVED).
    - The intent row clears session_ready_since, so the SESSION-GL hold restarts on the new carrier. The later release then
      removes rule 5000 with GL routing the LAN by the same tunnel and the same MASQUERADE source: no re-NAT.
    - No swap: the session owns the order.
    - No move during a live switch, and none when the probe fails. The carry then stays (follow_kept, one line), bounded by
      OWN_SESSION_CEILING.

    -> (status or None while it waits, marker). Lua: follow_gl."""
    old=marker.get('carrier')
    # a12-21 review: at most one follow attempt (probe + move) per OWN_CHECK_EVERY; a failed move restores this row (back-off kept),
    # a successful one clears follow_tried in the intent row
    tried=_num(marker.get('follow_tried'))
    due=tried is None or tried>now or now-tried>=OWN_CHECK_EVERY
    if switch_phase is None and due:marker=p.carry_store(_row(marker,follow_tried=now))
    if switch_phase is None and due and backend.recheck(first['id'],p.EARLY_PROBE_SECONDS) is True:
        dev=backend.tunnel_device(first)
        if isinstance(dev,str) and dev:
            p.carry_log('fast boot: own carry follows GL from %s to %s before the SESSION-GL release at %d s'%(old,first['id'],int(now)))
            status=_place(backend,members,first,dev,phase,marker,True)
            if status=='OWN-ON':
                _flow_move(backend,old,first['id'])
                return status,marker
            # a12-21 review: a FAILED move (marker restored, follow_tried kept) is no terminal status: fall through so
            # own_step reaches the OWN_SESSION_CEILING check at any caller cadence
    if _num(marker.get('follow_kept')) is None:
        marker=p.carry_store(_row(marker,follow_kept=now))
        p.carry_log('fast boot: own carry kept on %s at %d s (GL routes the LAN by %s; no release that changes the egress)'
                    %(old,int(now),first['id']))
    return None,marker


def _verified(backend,dev):
    try:ready=backend.own_ready(dev) is True
    except Exception:ready=False  # noqa: BLE001
    try:view=backend.carry_view()
    except Exception:view=None  # noqa: BLE001
    return ready,(view if isinstance(view,dict) else None)


def _gl_first(backend):
    """a12-20: the pair member GL's stock graph routes the LAN by first, when it is UP and its GL path is proven for the LAN
    (own_ready: GL's pieces + a packet with GL's mark routed out of the tunnel + the router's LAN resolver answering), else None.
    Read-only, never raises. Lua: gl_first (pair.own_gl_first)."""
    try:
        view=backend.carry_view()
        first=view['profiles'][list(view['tunnels']).index(view['kernel_first'])]
        for member in backend.carry_pair():
            if member.get('id')==first:
                dev=backend.tunnel_device(member)
                if isinstance(dev,str) and dev and backend.tunnel_up(member) is True and backend.own_ready(dev) is True:return member
                return None
    except Exception:return None  # noqa: BLE001
    return None


def _gl_routes_lan(backend):
    """a12-15: GL's stock graph routes the LAN first by an UP tunnel of the pair whose GL path is proven (_gl_first). Lua: gl_routes_lan."""
    return _gl_first(backend) is not None


def _flow_move(backend,old_id,new_id):
    """a12-20: the LAN's egress really left old_id for new_id (the carry moved off a carrier whose probe failed, or a release handed
    the LAN to GL's OTHER tunnel): the LAN flows NATed to old_id's address are dead, dropping them lets the applications reconnect at
    once (backend.flow_reset takes profile ids, like native_switch.reset_old_flows). One line FLOW-RESET-MOVED. Never raises.
    Lua: flow_move."""
    reset=getattr(backend,'flow_reset',None)
    if not callable(reset) or not isinstance(old_id,str) or not old_id or not isinstance(new_id,str) or not new_id or old_id==new_id:return None
    try:
        result=reset(old_id,new_id)
        code=result.get('code') if isinstance(result,dict) and isinstance(result.get('code'),str) else None
    except Exception:code='FLOW-RESET-FAILED'  # noqa: BLE001
    try:p.carry_log('FLOW-RESET-MOVED: the LAN left %s for %s (%s)'%(old_id,new_id,code or 'none'))
    except Exception:pass  # noqa: BLE001
    return code


def _repair(backend,marker):
    """a12-20: own_install is read-first (nothing written while intact), so this re-creates exactly the pieces a fw3 flush, a vendor
    script or a tunnel restart removed (own_carry logs OWN-CARRY-REWRITTEN when it had to write). A failure is logged once per code
    (repair_code). Never raises. Lua: repair."""
    dev=marker.get('dev') if isinstance(marker,dict) else None
    if not isinstance(dev,str) or not dev:return marker
    try:table=backend.own_install(dev);code=None
    except Exception as error:table=None;code=_code(error)  # noqa: BLE001
    try:
        if code!=marker.get('repair_code'):
            marker=p.carry_store(_row(marker,repair_code=code))
            if code is not None:p.carry_log('fast boot: own carry repair failed %s on %s'%(code,dev))
        if code is None and str(table)!=marker.get('own_table'):marker=p.carry_store(_row(marker,own_table=str(table)))
    except Exception:pass  # noqa: BLE001
    return marker


def _release_to(backend,marker,first,reason,final=True):
    """a12-20: release onto GL's proven first member; when that is another tunnel than the carrier the LAN's egress changes, so the
    carrier's flows are reset (FLOW-RESET-MOVED). Lua: release_to."""
    carrier=marker.get('carrier') if isinstance(marker,dict) else None
    if own_release(backend,marker,reason,final) is not True:return False
    if isinstance(first,dict) and first.get('id')!=carrier:_flow_move(backend,carrier,first.get('id'))
    return True


def own_release_to_gl(backend,marker,reason,final=True):
    """a12-20 (owner 12.11.2026: no interruption once online): the own carry goes ONLY onto GL's path proven for the LAN (_gl_first),
    never to nothing. True when released. Used by pair_auto._own_handover_bound. Never raises. Lua: pair.own_release_to_gl."""
    try:
        first=_gl_first(backend)
        return first is not None and _release_to(backend,marker,first,reason,final)
    except Exception:return False  # noqa: BLE001


def _view_first_id(backend):
    """a12-20 review: the profile id GL's stock graph routes the LAN by first (unproven), or None. Read-only, never raises. Lua: view_first_id."""
    try:
        view=backend.carry_view()
        first=view['profiles'][list(view['tunnels']).index(view['kernel_first'])]
        return first if isinstance(first,str) and first else None
    except Exception:return None  # noqa: BLE001


def _release_follow(backend,marker,reason,final=True):
    """a12-20 review: an unproven release (gate reason / SESSION-BOUND). flow_reset_carried skipped every switch reset during the carry,
    so when GL routes the LAN by another member than the carrier, the carrier's flows are reset (FLOW-RESET-MOVED). Lua: release_follow."""
    carrier=marker.get('carrier') if isinstance(marker,dict) else None
    first=_view_first_id(backend)
    if own_release(backend,marker,reason,final) is not True:return False
    if first is not None and first!=carrier:_flow_move(backend,carrier,first)
    return True


# a12-53 (X1, private/A1252-X1-REVIEW.ru.md): after the cleanup bound closed a held journal while the carry rode the healthy primary
# (pair_auto.bound_keeps_carry), GL's order routes reserve-first by the reserve that is not connected. The gate releases (owner Stop,
# mode) and the OWN_SESSION_CEILING then go only onto GL's proven first tunnel (own_release_to_gl, tried at most every OWN_CHECK_EVERY
# s, with the read-first repair of the kept pieces); otherwise the carry stays (one line BOOT-CARRY-BOUND-KEPT per carry). The platform
# gate is never held. (Lua: pair_own.lua bound_hold)
BOUND_KEPT='BOOT-CARRY-BOUND-KEPT'


def _bound_hold(backend,marker,reason):
    """-> (None: the rule does not apply, the caller releases as before | True: released onto GL's proven first | False: kept,
    marker). Never raises; once the rule applies any failure keeps the carry (fail-closed, Nano on ab958bac). Lua: bound_hold."""
    try:applies=reason!='BOOT-CARRY-PLATFORM' and _active(marker) and p.bound_keeps_carry(marker) is True
    except Exception:applies=False  # noqa: BLE001 -- bound_keeps_carry never raises; the rule unknown = as before
    if not applies:return None,marker
    try:
        now=float(p._uptime())
        tried=_num(marker.get('bound_tried'))
        if tried is None or tried>now or now-tried>=OWN_CHECK_EVERY:
            marker=p.carry_store(_row(marker,bound_tried=now))
            if own_release_to_gl(backend,marker,reason,True):return True,marker
            marker=_repair(backend,marker)
        if _num(marker.get('bound_kept')) is None:
            marker=p.carry_store(_row(marker,bound_kept=now))
            p.carry_log("%s: %s, own carry kept on %s at %d s (the cleanup bound moved GL's order reserve-first; GL's first %s is not "
                        "proven for the LAN; released only onto GL's proven first tunnel)"%(BOUND_KEPT,reason,marker.get('carrier'),int(now),
                                                                                   _view_first_id(backend)))
        return False,marker
    except Exception:return False,marker  # noqa: BLE001 -- fail-closed: never an unproven release onto the reserve-first graph


def _live_switch_phase(marker):
    """alpha12-16: the journal phase of a LIVE switch of this boot's session while an own carry is active, else None. Read-only,
    never raises; an unreadable journal is None (release as before). Lua: live_switch_phase."""
    import native_switch as n
    try:
        if not _active(marker) or p.carry_session_live() is not True:return None
        journal=n.journal_read()
        phase=journal.get('phase') if isinstance(journal,dict) else None
        return phase if phase not in (None,'ROLLED-BACK') else None
    except Exception:return None  # noqa: BLE001


def _session_between(marker,switch_phase,now):
    """a12-24 (P3): why SESSION-GL must wait now, or None; second value: the session record's phase. 'SWITCH' while a switch of this
    boot's session is live; the phase while the session is between STARTING / STOPPING / STOPPED, for at most OWN_BEGIN_WAIT from the
    first such pass (between_kept). Read-only, never raises. Lua: pair_own.lua session_between."""
    if switch_phase is not None:return 'SWITCH',None
    phase=p.carry_session_phase()
    if phase not in OWN_BETWEEN:return None,phase
    since=_num(marker.get('between_kept'))
    # review (GLM): a stamp ahead of the clock fails toward the release (the bound ends), never suspends it
    if since is not None and (since>now or now-since>=OWN_BEGIN_WAIT):return None,phase
    return phase,phase


def _recent_up(backend,members,now):
    """a12-24 (P2): a pair tunnel netifd reports up for less than OWN_EVENT_WINDOW s (GL's hotplug of its ifup may still change the
    kernel under the carry). Read at most every OWN_UPTIME_EVERY s (review E2). Read-only, never raises; an unknown uptime is False.
    Lua: pair_own.lua recent_up."""
    uptime=getattr(backend,'tunnel_uptime',None)
    if not callable(uptime):return False
    at=_uptime_memo.get('at')
    if at is not None and 0<=now-at<OWN_UPTIME_EVERY:return _uptime_memo['value']
    value=False
    for member in members:
        try:age=uptime(member)
        except Exception:continue  # noqa: BLE001
        if isinstance(age,(int,float)) and not isinstance(age,bool) and 0<=age<OWN_EVENT_WINDOW:value=True;break
    _uptime_memo.update(at=now,value=value)
    return value


def own_uptime_reset():
    """Tests: forget the uptime memo. Lua: pair.own_uptime_reset."""
    _uptime_memo.clear()


def _handoff(backend,marker,now):
    ready,view=_verified(backend,marker.get('dev'))
    if not ready or view is None:
        if marker.get('ready_since') is not None:p.carry_store(_row(marker,ready_since=None))
        return 'OWN'
    since=_num(marker.get('ready_since'))
    if since is None or since>now:
        p.carry_store(_row(marker,ready_since=now));return 'OWN-GL-SEEN'
    if now-since<OWN_READY_HOLD:return 'OWN-GL-SEEN'
    carrier=marker.get('carrier')
    profiles=list(view['profiles'][:2])
    if carrier not in profiles:return 'OWN'
    index=profiles.index(carrier)
    takeover_journal.window_start('own-handoff')  # a12-41: gated observation
    takeover_journal.event('handoff',{'step':'begin','carrier':carrier,'kernel_first_is_carrier':int(view['kernel_first']==view['tunnels'][index])})
    if view['kernel_first']!=view['tunnels'][index]:
        takeover_journal.event('handoff',{'step':'carry_swap'})
        try:backend.carry_swap(carrier)
        except Exception:return 'OWN-SWAP-WAIT'  # noqa: BLE001
    ready,view2=_verified(backend,marker.get('dev'))
    if not ready or view2 is None or view2['kernel_first']!=view2['tunnels'][index]:return 'OWN-GL-UNVERIFIED'
    saved=view2['profiles'][0];moved=carrier!=saved
    handed=p.carry_store(_row(marker,own=False,early=True,primary=saved,swapped=moved,done=not moved,handed_at=now,ready_since=None))
    takeover_journal.event('handoff',{'step':'own_remove'})
    try:removed=backend.own_remove()
    except Exception:removed=False  # noqa: BLE001
    takeover_journal.event('handoff',{'step':'own_removed','ok':int(removed is True)})
    if removed is not True:
        p.carry_store(_row(handed,own=True));return 'OWN-REMOVE-RETRY'
    p.fast_boot_write('carrying',carrier)
    p.carry_log('fast boot: own carry handed to GL at %d s'%int(now))
    return 'HANDED'


def own_step(backend):
    """One pass of the own early carry, then (a12-23 F1) the guard made to let the LAN into a carry that stays. Short status, never
    raises. Lua: pair.own_step."""
    status=_own_pass(backend)
    _narrow_after(backend)
    return status


def _own_pass(backend):
    """The pass itself (a12-11 .. a12-21). Lua: pair_own.lua own_pass."""
    import native_switch as n
    try:
        if not callable(getattr(backend,'own_install',None)):return 'NONE'
        marker=p.carry_marker()
        _dns_mode(backend,marker)  # a12-33: every own_install of this pass keeps the DNS mode of the carry
        reason,phase=own_gate(backend)
        # alpha12-16 (plug 12.11.2026 alpha12-15 P1: carry at 70 s, LAN from ~81 s; the resumed session began a switch at ~166 s ->
        # 'JOURNAL' released the carry while GL kept 'iif br-lan blackhole' (rtp2 marks ~229 s, fw3 ~238 s) -> a 78 s gap; alpha12-14
        # 26-66 s): a LIVE switch of this boot's session keeps an ACTIVE carry (never places one, no move, no hand-off swap); it goes
        # by the session rules (SESSION-GL / SESSION-BOUND) or after OWN_FAILS failed probes. Lua: pair_own.lua live_switch_phase
        switch_phase=_live_switch_phase(marker) if reason=='JOURNAL' else None
        if switch_phase is not None:reason,phase=None,switch_phase
        if reason is not None:
            # a12-53 (X1): the status stays the gate reason (the boot watcher's Stop handling is unchanged), only the release is held
            if _active(marker) and _bound_hold(backend,marker,reason)[0] is None:_release_follow(backend,marker,reason,True)
            return reason
        now=float(p._uptime())
        if _active(marker):
            # a12-45 (plug a1239/a1241 100 ms: OWN-CARRY-DNS-HANDED 2-4 s after GL's new dnsmasq started, the pass that saw it began after
            # the probe and the repair of the pass before): the DNS side comes first in the pass, before the probe and the repair
            marker=_dns_side(backend,marker,now)
            members=backend.carry_pair()
            probed=_num(marker.get('probed'))
            # a12-21 review: an unproven carry (place_first, probe failed) is checked at every pass within the window
            unproven=marker.get('unproven') is True and now<=p.FAST_CARRY_WINDOW
            due=unproven or probed is None or probed>now or now-probed>=OWN_CHECK_EVERY
            # a12-24 (P2): every pass after one failed probe or while a pair tunnel came up less than OWN_EVENT_WINDOW s ago
            if not due and now-probed>=OWN_EVENT_EVERY and ((_num(marker.get('fails')) or 0)>=1 or _recent_up(backend,members,now)):due=True
            if due:
                answer=backend.recheck(marker.get('carrier'),p.EARLY_PROBE_SECONDS)
                fails=_num(marker.get('fails')) or 0
                if answer is False:fails+=1
                elif answer is True:fails=0
                cleared={'unproven':None} if answer is True else {}
                # review E1: the first failure of a run is stamped, a pass clears it
                if answer is False and _num(marker.get('failed_since')) is None:cleared['failed_since']=now
                if answer is True and marker.get('failed_since') is not None:cleared['failed_since']=None
                marker=p.carry_store(_row(marker,probed=now,fails=fails,**cleared))
                since=_num(marker.get('failed_since'))
                if fails>=OWN_FAILS and (since is None or since>now or now-since>=OWN_FAIL_SPAN):
                    # alpha12-16: no move during a live switch (the session owns the order)
                    old=marker.get('carrier')
                    member,dev=_pick(backend,members,old,_settled(phase)) if switch_phase is None else (None,None)
                    if member is not None:
                        # a12-20: make-before-break (our table now routes by the new tunnel), then the dead carrier's flows go
                        p.carry_log('fast boot: own carry probe failed on %s, moving to %s'%(old,member['id']))
                        # the intent row sets fails=0/ready_since; a failed move restores THIS marker (fails kept: the next check retries)
                        status=_place(backend,members,member,dev,phase,marker,True)
                        if status=='OWN-ON':_flow_move(backend,old,member['id'])
                        return status
                    # a12-20 (plug 12.11.2026 alpha12-18 P1 19:33: 'removed (PROBE)' at 168.8 s, a new carry at 171.0 s -> a 7.5 s gap):
                    # never released to nothing. Only GL routing the LAN by ANOTHER up, proven tunnel takes the LAN; else the carry
                    # stays (its table's blackhole keeps the LAN fail-closed, never the WAN) and every check tries a move again.
                    first=_gl_first(backend)
                    if first is not None and first.get('id')!=old:
                        return 'OWN-LOST' if _release_to(backend,marker,first,'PROBE',switch_phase is not None) else 'OWN-REMOVE-RETRY'
                    if _num(marker.get('probe_kept')) is None:
                        marker=p.carry_store(_row(marker,probe_kept=now))
                        p.carry_log('fast boot: own carry kept on %s at %d s (probe failing, no other carrier)'%(old,int(now)))
                elif marker.get('probe_kept') is not None:
                    marker=p.carry_store(_row(marker,probe_kept=None))
                # a12-20: the read-first repair of the carry's pieces at every check
                marker=_repair(backend,marker)
            elif lab_switch.get('fw_repair')=='fast':
                marker=_repair(backend,marker)  # a12-48 H2 (lab.fw_repair fast): the read-first repair at every pass, not only every check
            # P2: no hand-off (it may swap mangle ROUTE_POLICY) while the boot rollback owns the kernel; after ROLLED-BACK as usual
            if switch_phase is None and phase in p.ROLLBACK_PHASES:return 'OWN-ROLLBACK'
            if switch_phase is not None and _num(marker.get('switch_kept')) is None:
                marker=p.carry_store(_row(marker,switch_kept=now))
                p.carry_log('fast boot: own carry kept through the session switch (%s) at %d s'%(switch_phase,int(now)))
            # a12-14 B / a12-17: once a session of this boot began, the kernel proof accepts our rule (rollback_carry_table). The
            # own carry stays until GL carries the LAN, bounded only by OWN_SESSION_CEILING from its start.
            own_at=_num(marker.get('own_at'))
            if switch_phase is not None or p.carry_session_live():
                # a12-15 / a12-17 (plug 12.11.2026 alpha12-15 P10: the 240 s bound released the carry at ~310 s uptime while the
                # session was HELD KERNEL-POLICY-UNVERIFIED for ~9 min -> a 533 s LAN gap). The session owns the order, so no swap.
                # The carry goes only after GL's graph has routed the LAN, by an up pair tunnel whose GL path is ready, continuously
                # for OWN_READY_HOLD s (session_ready_since; this hysteresis rides out the rtp2/fw3 reload window). At the latest it
                # goes at the ceiling.
                # a12-20: GL's path must be proven for the LAN (own_ready: GL's pieces + GL's mark routed out of the tunnel + the LAN
                # resolver) for the whole hold; own_remove takes our rule first and the DNS redirect last. A release onto GL's OTHER
                # tunnel resets the carrier's flows (FLOW-RESET-MOVED).
                # a12-22 (plug alpha12-21 P3: SESSION-GL at 108.5 s, the boot rebuild refused VENDOR-WORKER-BUSY at 115.5 s, the LAN
                # without a route ~115-127 s): no release and no follow while this boot's rebuild may still come
                # (pair_auto.boot_rebuild_pending); afterwards GL's path is proven again for OWN_READY_HOLD s from after the last try
                pending,rebuilt=p.boot_rebuild_pending(now)
                kept=_num(marker.get('rebuild_kept'))
                if pending and kept is not None and kept<=now and now-max(kept,rebuilt if rebuilt is not None else kept)>=OWN_REBUILD_WAIT:
                    pending=False  # review D2: bounded
                # a12-24 (plug alpha12-23 P3): no release and no follow while a switch of this session is live or the session is between
                # STARTING / STOPPING / STOPPED (_session_between); the hold restarts once it RUNS with no live switch
                between,session_phase=(None,None) if pending else _session_between(marker,switch_phase,now)
                # review M2: the bound's stamp stays (a flapping session never re-arms OWN_BEGIN_WAIT); only the log key is cleared
                if between is None and session_phase=='RUNNING' and marker.get('between_logged') is not None:
                    marker=p.carry_store(_row(marker,between_logged=None))
                first=None if (pending or between is not None) else _gl_first(backend)
                if pending:
                    if _num(marker.get('rebuild_kept')) is None:
                        marker=p.carry_store(_row(marker,rebuild_kept=now,session_ready_since=None))
                        p.carry_log('fast boot: own carry kept while the boot kernel rebuild is pending (no SESSION-GL release) at %d s'%int(now))
                    elif marker.get('session_ready_since') is not None:
                        marker=p.carry_store(_row(marker,session_ready_since=None))
                elif between is not None:
                    fields={}
                    if marker.get('session_ready_since') is not None:fields['session_ready_since']=None
                    if between!='SWITCH' and _num(marker.get('between_kept')) is None:fields['between_kept']=now
                    if between!='SWITCH' and marker.get('between_logged')!=between:fields['between_logged']=between
                    if fields:marker=p.carry_store(_row(marker,**fields))
                    if fields.get('between_logged') is not None:
                        p.carry_log('BOOT-CARRY-SESSION-WAIT: own carry kept while the session of this boot is %s (SESSION-GL waits for RUNNING) at %d s'%(between,int(now)))
                elif first is not None and first.get('id')!=marker.get('carrier') and switch_phase is None and p.boot_keeps_carry(backend):
                    # a12-38 (owner 16.11.2026, "keep the channel that works"; plug P23 nt10-plugp233329: the follow onto the reserve
                    # at 124 s, FLOW-RESET-MOVED 45 flows): no follow off the working primary while the session of this boot accepts
                    # it (pair_auto.boot_keeps_carry). Its restore makes GL route by the carrier; the SESSION-GL hold starts only then.
                    # The ceiling below still bounds the carry.
                    if marker.get('session_ready_since') is not None:marker=p.carry_store(_row(marker,session_ready_since=None))
                    if _num(marker.get('primary_kept')) is None:
                        marker=p.carry_store(_row(marker,primary_kept=now))
                        p.carry_log('%s: own carry kept on the working primary %s at %d s (GL routes the LAN by %s; the session '
                                    'accepts the primary, no follow)'%(p.BOOT_PRIMARY_KEPT,marker.get('carrier'),int(now),first['id']))
                elif first is not None:
                    since=_num(marker.get('session_ready_since'))
                    if since is None or since>now or (rebuilt is not None and since<rebuilt):
                        marker=p.carry_store(_row(marker,session_ready_since=now));since=now
                    if now-since>=OWN_READY_HOLD:
                        # a12-21 B: the release only while GL routes the LAN by the CARRIER (same egress, same MASQUERADE source);
                        # otherwise the carry follows GL first (_follow_gl) and the hold restarts
                        if first.get('id')==marker.get('carrier'):
                            return 'OWN-SESSION-HANDED' if _release_to(backend,marker,first,'SESSION-GL',True) else 'OWN-REMOVE-RETRY'
                        status,marker=_follow_gl(backend,members,marker,first,phase,switch_phase,now)
                        if status is not None:return status
                elif marker.get('session_ready_since') is not None:
                    marker=p.carry_store(_row(marker,session_ready_since=None))
                if own_at is None or own_at>now or now-own_at>=OWN_SESSION_CEILING:
                    # a12-53 (X1): never released onto the reserve-first graph of a source-carrier bound close while GL's first is unproven
                    held,marker=_bound_hold(backend,marker,'SESSION-BOUND')
                    if held is True:return 'OWN-SESSION-BOUND'
                    if held is False:return 'OWN-SESSION-WAIT'
                    _release_follow(backend,marker,'SESSION-BOUND',True);return 'OWN-SESSION-BOUND'
                return 'OWN-SESSION-WAIT'
            # a12-20: no hand-off before this boot's session begins (bounded by OWN_BEGIN_WAIT from own_at)
            if own_at is not None and 0<=now-own_at<OWN_BEGIN_WAIT:
                if _num(marker.get('begin_wait')) is None:
                    p.carry_store(_row(marker,begin_wait=now))
                    p.carry_log('fast boot: own carry kept until the session of this boot begins (no hand-off before it) at %d s'%int(now))
                return 'OWN-BEGIN-WAIT'
            return _handoff(backend,marker,now)
        if marker is not None and (marker.get('done') is True or marker.get('swapped') is True):return 'NONE'
        if now>p.FAST_CARRY_WINDOW:return 'WINDOW'
        members=backend.carry_pair()
        # a12-21 A: with a settled journal the carry is placed first and probed right after (_place_first). A held reserve or a boot
        # rollback keeps probe-first in the saved order, as before.
        if _settled(phase):return _place_first(backend,members,phase,marker)
        member,dev=_pick(backend,members,None,False)
        if member is None:return 'WAIT'
        return _place(backend,members,member,dev,phase,marker)
    except n.Refused as error:return _code(error)
    except Exception:return 'ERROR'  # noqa: BLE001 -- never raises


def own_tick(backend):
    if p.carry_lock_busy():return 'OWN-WATCH'
    token=p.carry_lock()
    if token is None:return 'OWN-WATCH'
    try:return p.own_step(backend)
    finally:p.carry_unlock(token)


WG_SIDE_EVERY=5
_wg_side_at=[None]


def _wef_busy(backend):
    """a12-59: True while a pair transaction / journal is active (any phase but none, ROLLED-BACK or a held reserve; an unreadable
    journal too) or GL's tunnel-switch runs: wg_endpoint_fix then writes nothing (any doubt: True). Independent of Stop / Auto off /
    boot mode (the correction does not depend on them, but a journal can exist under them). Lua: pair_own wef_busy."""
    try:
        import native_switch as n
        try:journal=n.journal_read()
        except n.Refused:return True
        phase=journal.get('phase') if isinstance(journal,dict) else None
        if phase not in (None,'ROLLED-BACK') and not _held(phase):return True
        return wgs._gl_switching() is not False
    except Exception:return True  # noqa: BLE001


def _zone_busy(backend):
    """review D3: fw_zone_restore also waits while a pair session is live (STARTING / RUNNING / STOPPING): its firewall digest is part of
    the session's protected state, a write under it would look like a foreign change. Any doubt: busy. Lua: pair_own zone_busy."""
    try:
        if _wef_busy(backend) is not False:return True
        state=p.read_state()
        return bool(state) and state.get('phase') in ('STARTING','RUNNING','STOPPING')
    except Exception:return True  # noqa: BLE001


def _zone_tunnels(backend):
    """a12-63: the selected pair tunnels whose firewall zone fw_zone_restore watches (any doubt: none). Lua: pair_own zone_tunnels."""
    try:
        from pair_interfaces import roles
        return sorted(set(roles(backend.policy().get('settings',{})).values()))
    except Exception:return []  # noqa: BLE001


def wg_side(backend):
    """a12-22: the WireGuard endpoint seed's side work, from the supervisor's idle loop (pair_auto.fast_carry_tick, every pass, not
    under carry.lock: the early watcher holds that lock for the whole carry). Off with wg_seed.WG_SEED_ENABLED False (no read, no
    write). Every pass: wg_seed.seed_tick (missed WAN-up hotplug, the handshake deadline, the window end). Every WG_SIDE_EVERY s the
    own carry gate: open (None) or only the journal busy ('JOURNAL') -> wg_seed.refresh (verified cache, bounded tries); any other
    gate (Stop / Auto off / another boot mode / platform) -> wg_seed.stop when anything of ours is left. Never raises. Lua: wg_side."""
    try:
        wef.tick(busy=lambda:_wef_busy(backend))  # a12-59: GL's pool end_point with one server's key -> that server's address (own setting, own throttle; never raises)
    except Exception:pass  # noqa: BLE001
    try:
        fzr.tick(busy=lambda:_zone_busy(backend),tunnels=lambda:_zone_tunnels(backend))  # a12-63 F2: a lost GL firewall zone of a pair tunnel (own setting fw_zone_restore, default OFF; never raises)
    except Exception:pass  # noqa: BLE001
    try:
        if wgs.WG_SEED_ENABLED is not True:return 'OFF'
        tick=wgs.seed_tick(backend)
        now=float(p._uptime());last=_wg_side_at[0]
        if last is not None and 0<=now-last<WG_SIDE_EVERY:return tick
        _wg_side_at[0]=now
        try:reason=own_gate(backend)[0]
        except Exception:return tick  # noqa: BLE001 -- unknown: neither learn nor remove
        if reason in (None,'JOURNAL'):return wgs.refresh(backend)
        own=reason=='BOOT-CARRY-NOT-WANTED'  # a12-31: the owner's Stop keeps the verified cache and a held boot seed
        return wgs.stop(backend,own) if wgs.present(own) else tick
    except Exception:return 'ERROR'  # noqa: BLE001


def own_then_early(backend):
    status=p.own_step(backend)
    return p.early_carry(backend,None) if status=='NONE' else status


def own_cleanup_start(backend):
    try:
        if not callable(getattr(backend,'own_present',None)) or backend.own_present() is not True:return 'CLEAN'
        try:marker=p.carry_marker()
        except Exception:marker=None  # noqa: BLE001
        if _active(marker):return 'KEPT'
        return 'REMOVED' if own_release(backend,marker,'LEFTOVER',True) else 'RETRY'
    except Exception:return 'ERROR'  # noqa: BLE001


def own_session_release(backend):
    """A session of this boot begins. a12-20: the begin never releases the own carry (a release here left begin's guard without
    own_vpn_guard, i.e. the self-releasing FULL block - the likely cause of the plug alpha12-18 P2 gaps - and a release is only
    gap-free after the SESSION-GL proof). The carry stays through the begin and goes by own_step's SESSION-GL rule (GL proven for the
    LAN for OWN_READY_HOLD s) or the ceiling. One log line per boot (begin_kept). True = the begin may go on.
    Lua: pair.own_session_release."""
    try:
        try:marker=p.carry_marker()
        except Exception:marker=None  # noqa: BLE001
        if _active(marker) and _num(marker.get('begin_kept')) is None:
            now=float(p._uptime())
            p.carry_store(_row(marker,begin_kept=now))
            p.carry_log('fast boot: own carry kept at the begin of the session (SESSION-GL hands it to GL) at %d s'%int(now))
        return True
    except Exception:return True  # noqa: BLE001 -- nothing was changed, the begin may go on


def flow_reset_carried(old_id):
    """a12-19 B (plug 12.11.2026 alpha12-18 P2: a 7.5 s LAN gap while the own carry carried the LAN through the boot rollback, whose
    end ran FLOW-RESET-DONE): True when the own carry of this boot is active ON the channel a switch or rollback just left. Its LAN
    flows are then live (our rule prio 5000 routes the LAN by the carrier, not by GL's graph) and the flow reset (conntrack delete of
    the flows NATed to the old tunnel's address) would cut exactly them, so it is skipped (FLOW-RESET-CARRIED, one log line). A carry
    on the other channel, no carry or any doubt: False, the reset as before. Read-only, never raises.
    Not changed, documented: the dnsmasq restarts of that window come from GL's rtp2.sh (apply's vendor rebuild of the rollback or the
    boot rebuild; we restart no dnsmasq) and DNS-MARK-SYNC only writes /proc/dns_mark; while the own carry is on, LAN DNS is sent to
    1.1.1.1 through the carried tunnel (own_carry HOMENSAI_CARRY_DNS), so neither touches the carried LAN's DNS. Lua: pair.flow_reset_carried.
    a12-20: ANY active own carry skips the reset, whatever channel it is on. Our rule prio 5000 routes every LAN flow by the carrier
    (GL's mark rules are at 6000), so a GL-level switch or rollback moves no LAN flow: carrier == old -> its LAN flows are live;
    carrier != old -> no LAN flow is NATed to old (the move off old already reset them). The reset happens exactly when the LAN's
    egress really changes: a carry move off a failed carrier or a release onto GL's OTHER tunnel (pair_own._flow_move,
    FLOW-RESET-MOVED), and every switch after the release (as before). The role may be an id or a profile {'id',...}."""
    try:
        if isinstance(old_id,dict):old_id=old_id.get('id')
        marker=p.carry_marker()
        if not _active(marker):return False
        p.carry_log('FLOW-RESET-CARRIED: the own carry on %s routes the LAN; no flow reset for %s'
                    %(marker.get('carrier'),old_id if isinstance(old_id,str) and old_id else '?'))
        return True
    except Exception:return False  # noqa: BLE001


def own_active():
    """alpha12-17: the own carry of this boot is active (marker own=True). Read-only, never raises. Lua: pair.own_active."""
    try:return _active(p.carry_marker())
    except Exception:return False  # noqa: BLE001


def own_vpn_guard(backend):
    """P7-boot (plug data alpha12-10 P7a/P1c/P10/P9b: no tunnel at the boot, the resume's Start brings the pair up at ~140 s and
    reaches RUNNING at ~200 s): begin's self-releasing FULL block (nft forward hook, priority -310, before our iptables chains)
    dropped the LAN the own carry of this boot carried. True when an own carry of this boot is active on a pair tunnel that is
    up now: begin keeps the guard VPN-only on the up tunnels (never the WAN). Read-only, never raises; a missing or unreadable
    marker or device list is False (the full block as before). Lua: pair.own_vpn_guard."""
    try:
        marker=p.carry_marker()
        if not _active(marker):return False
        dev=marker.get('dev')
        if not isinstance(dev,str) or not dev:return False
        devices=backend.devices()
        return isinstance(devices,(list,tuple)) and dev in devices
    except Exception:return False  # noqa: BLE001


def _stop_seed(backend,by=None):
    """a12-31 (owner 15.11.2026, plug P4): under Stop / Auto not wanted the boot still seeds the verified WireGuard endpoint (RAM hosts
    line only; no tunnel is started, nothing else of ours is made) so GL's stock path does not wait for DNS and rotate its members; it is
    removed at the normal release. a12-48 H6 (stand switch lab.stop_seed): 'late' (default) = exactly this, from the WAN-ifup watcher;
    'off' = no seed of any kind under Stop (as before -31: the KEPT-STOP seed came with a12-31 9f9b2ce8, -33 had it) (seed_boot is not called: nothing written to /tmp/hosts, the endpoint cache or
    UCI); 'early' = the same seed, also from the LAN ifup (lab_seed_early). On the stand (a section 'lab') every mode writes one
    LAB-SWITCH-ACTION line per call naming the mode. Never raises. Lua: pair.stop_seed."""
    try:
        mode=lab_switch.get('stop_seed')
        if mode=='off':
            lab_switch.action('stop_seed','no WG seed under Stop at %d s (as before -31, nothing seeded)'%int(float(p._uptime())),0)
            return 'LAB-OFF'
        if p._uptime()>wgs.WG_SEED_WINDOW:return 'WINDOW'
        # a12-35 (plug a1233 43201 136 s, 43214 73 s: 'WG-SEED-NO-CACHE' with no reason while wgclient1 was up): the whole pair goes
        # in; seed_boot skips an up member itself and names it (reason UP) in its WG-SEED-KEPT-STOP-SKIP line
        status=wgs.seed_boot(backend,list(backend.carry_pair()),True)
        if mode!='late' or lab_switch.present():
            lab_switch.action('stop_seed','KEPT-STOP seed at %d s by %s: %s'%(int(float(p._uptime())),by or 'the WAN watcher',status))
        return status
    except Exception:return 'ERROR'  # noqa: BLE001


def lab_seed_early(backend,iface=None):
    """a12-48 H6 (coordinator 17.11.2026, observer data: under Stop the KEPT-STOP seed came from the WAN-ifup watcher and was 'LATE at
    77 s', GL's vpn-failover-watcher then rotated the 4 profiles; -26..-33: KEPT-STOP from the watcher only, no early seed). Stand switch
    lab.stop_seed (default 'late': 'OFF', nothing read or written). 'early': the hotplug 61-homensai-carry runs this at the LAN ifup
    (~20-40 s, before the WAN and before GL's watcher window): under the owner's Stop / Auto not wanted (own_gate BOOT-CARRY-NOT-WANTED)
    and before wg_seed.GL_QUIET_FROM the KEPT-STOP seed of _stop_seed (one RAM hosts line from the verified cache: endpoint name -> IP;
    no tunnel start, no channel switch, no UCI); its hold / release / logs as before. With Auto wanted nothing (the normal boot path).
    One LAB-SWITCH-ACTION line with the outcome. Never raises. Lua: pair.lab_seed_early."""
    try:
        if lab_switch.get('stop_seed')!='early':return 'OFF'
        now=float(p._uptime())
        if now>=wgs.GL_QUIET_FROM:
            lab_switch.action('stop_seed','no early seed at %d s by %s: GL start window (LATE)'%(int(now),iface or '-'))
            return 'LATE'
        reason=own_gate(backend)[0]
        if reason!='BOOT-CARRY-NOT-WANTED':return reason or 'WANTED'
        return _stop_seed(backend,'%s ifup'%(iface or '-'))  # its LAB-SWITCH-ACTION line names the mode and the outcome
    except Exception:return 'ERROR'  # noqa: BLE001


def own_boot_start(backend):
    """boot-B (owner decision 11.11.2026 18:41; plug data alpha12-10 P7a/P1c/P10/P9b, the type B boots: no tunnel at the boot, the
    first one only from the resume's Start at ~140 s, the LAN on the internet only at ~200-213 s). Called ONCE by the service start
    (native_switch.serve / auto.recover, before the first early carry): with the owner's Auto on before the cut (the own carry gates:
    MT3000, boot_mode 'fast', boot_resume.wanted = the resume marker and no newer Stop latch), a settled journal (none / ROLLED-BACK;
    a held journal has boot_devices, a cut switch the P2 path), the boot window, no session and no carry of this boot yet, and NO
    tunnel of the pair up (type A: GL brings one up itself), the FIRST tunnel of the saved pair is brought up (backend.tunnel_start:
    `ubus call network.interface.<if> up` only when netifd reports it stopped and the owner has it enabled; no UCI, no flash). The
    early carry (hotplug watcher / own_step) then gives it to the LAN after ONE quick probe; the LAN goes only through a VPN tunnel.
    A Stop afterwards closes the own carry gate (no carry); anything missing or unreadable does nothing. Short status, never raises.
    Lua: pair.own_boot_start."""
    import native_switch as n
    try:
        if not callable(getattr(backend,'tunnel_start',None)) or not callable(getattr(backend,'own_install',None)):return 'NONE'
        reason,phase=own_gate(backend)
        if reason=='BOOT-CARRY-NOT-WANTED':_stop_seed(backend)
        if reason is not None:return reason
        if phase not in (None,'ROLLED-BACK'):
            # a12-65 B1 safety net (B-DIAG B1b): an open journal of a CONFIRMED return (COMMITTED, current role the primary; alpha12-64
            # and older; pair_auto.open_return) is no reserve hold: the pair tunnels start as with a settled journal (no UCI)
            try:journal=n.journal_read()
            except n.Refused:journal=None
            if not p.open_return(journal):return 'JOURNAL'
        now=float(p._uptime())
        if now>p.FAST_CARRY_WINDOW:return 'WINDOW'
        if p.carry_session_live():return 'SESSION'
        if p.carry_marker() is not None:return 'NONE'
        members=backend.carry_pair()
        # a12-14 A2 (owner 12.11.2026): every tunnel of the pair that is not up is started at once; the early carry gives the LAN the
        # first one that passes ONE quick probe (saved order first). A tunnel GL already brings up is left alone.
        down=[member for member in members if backend.tunnel_up(member) is not True]
        if not down:return 'UP'
        # a12-22 (T_lan): the WireGuard endpoint seed (one volatile /tmp/hosts line from the verified cache) before the start, so the
        # proto's first resolution answers at once; 'OFF' unless wg_seed.WG_SEED_ENABLED; its own log line; never raises
        wgs.seed_boot(backend,down)
        started=[member['id'] for member in down if backend.tunnel_start(member) is True]
        if not started:return 'START-REFUSED'
        p.carry_log('fast boot: tunnels %s started at %d s'%(', '.join(started),int(now)))
        return 'STARTED'
    except n.Refused as error:return _code(error)
    except Exception:return 'ERROR'  # noqa: BLE001 -- never raises


def rollback_carry_table():
    """P2: the routing table of the own carry of this boot's rollback (the RAM mark of this boot and of the journal's tx, an active own
    marker), or None. kernel_policy.rule_bindings then skips exactly the row 'prio 5000 iif br-lan lookup <table>' before the mark
    rules (every other iif br-lan rule is still refused). Read-only, never raises. Lua: pair.rollback_carry_table."""
    import re
    import native_switch as n
    try:
        # a12-14 B: also while a session of this boot runs (bounded by OWN_SESSION_CEILING in own_step), not only the boot rollback
        journal=n.journal_read()
        # a12-50: also after this boot's rollback of the same tx closed (pair_auto.carry_rollback_done): the old session's cleanup
        # restores its order on the carried LAN
        if not p.carry_rollback_live(journal) and not p.carry_rollback_done(journal) and not p.carry_session_live():return None
        marker=p.carry_marker()
        if not _active(marker):return None
        table=marker.get('own_table')
        return table if isinstance(table,str) and re.fullmatch(r'[1-9][0-9]{0,4}',table) and int(table)<=32765 else None
    except Exception:return None  # noqa: BLE001
