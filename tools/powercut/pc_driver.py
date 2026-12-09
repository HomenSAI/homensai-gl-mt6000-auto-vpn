#!/usr/bin/env python3
# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Power-cut matrix 09.11.2026, Python line: co-simulation of the REAL Python supervisor (native_switch.serve with
pair_auto / forward_resume / auto_control) and the REAL boot-resume monitor (boot_resume._boot(slow=True) + watch, the
boot thread of the product) on the fake router of router/tests/trace_driver.py, on one simulated time axis.

The supervisor runs in the main thread (its loop sleeps through the fake clock); the monitor runs in a second thread in
strict lock-step (it only runs while the main thread waits, at the instants its own sleeps end), so the run is
deterministic. A power cut kills both at the scheduled instant (between passes, inside a sleep, or as a TORN flash write:
the write is not performed, a partial '.<name>.<random>.pending' file is left, as agent.atomic_json would leave it), wipes
RAM (RUNTIME), the nft guard and the in-process state; the boot starts the monotonic clock at 0 with a new boot_id and a
wall clock as the scenario says; tunnels come up only when the world allows it (vendor settling, WAN, reserve
AUTH_FAILED, provider faults); the GL renumbering changes the network identity. Usage (container, /app = product tree):

  python3 -I pc_driver.py worlds.json out.json
"""
import errno
import heapq
import json
import os
import signal
import sys
import threading
import traceback
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'router' / 'tests'))  # the product tree (/app in the matrix containers)
sys.path.insert(0, str(Path(__file__).resolve().parent))
import trace_driver as TD  # noqa: E402
import pair_auto as pair  # noqa: E402
import native_switch as native  # noqa: E402
import agent  # noqa: E402
import auto_control  # noqa: E402
import boot_resume  # noqa: E402
import pc_world as W  # noqa: E402

Killed, ScenarioEnd, Hung = TD.Killed, TD.ScenarioEnd, TD.Hung
QUIET_JUMP = 30.0      # a quiet supervisor (nothing changed for 3 passes) sleeps up to this long (fast-forward)


class SimClock(TD.Clock):
    def __init__(self):
        super().__init__()
        self.wall = W.REAL0
        self.mono = 5000.0
        self.boot = 0.0
        self.sim = 0.0
        self.drv = None

    def sleep(self, seconds):           # native.time.sleep: the supervisor's own pauses (main thread)
        # at least 1 ms: a real sleep always takes time; a loop like native_switch.nap (sleep(min(.2,left))) with left ~1e-12
        # never ends on a float clock that a tiny step cannot move (PCM-3096: 286 000 sleeps of ~0 s)
        s = min(max(float(seconds or 0), 0.001), 120.0)
        if self.drv.dead:        # a cut inside the supervisor (caught KILLED): the dead box does not move the time axis
            raise Killed()
        self.drv.advance_to(self.sim + s, in_sup=True)

    def advance(self, seconds):        # driver-internal advances (none on the world axis)
        self.drv.advance_to(self.sim + seconds, in_sup=self.drv.in_sup)


class PCDriver(TD.Driver):
    def setUp(self):
        TD.Clock, real = SimClock, TD.Clock
        try:
            super().setUp()
        finally:
            TD.Clock = real
        self.clock.drv = self
        st, b = self.stack, self.b
        b.diagnostic = self.diagnostic_w
        b.recovery_ready = lambda identifier, settings: self.healthy(identifier)
        # a12-6: the boot rebuild gate and the rebuild of native_switch.Linux (the MT3000 with a wholly missing graph)
        b.boot_kernel_unrouted = lambda: self.world.get('boot_kernel') == 'empty' and self.powered and not b.kernel
        b.boot_rebuild = lambda: b.apply()
        # a12-10 early carry (native_switch.Linux carry_*; twin: pc_driver.lua): the tunnel of a profile EXISTS when the router is
        # powered with WAN and not settling (the reserve also needs its authentication); the quick probe (recheck) is the health;
        # the kernel graph is b.kernel (empty on the prepared MT3000 after a boot), the saved order is b.current
        b.carry_platform = lambda: True
        b.tunnel_up = lambda profile: self.tunnel_exists(profile.get('id'))
        b.recheck = lambda identifier, seconds: self.healthy(identifier)
        b.carry_pair = lambda: [{'id': i, 'interface': b.iface.get(i, i)} for i in self.saved_profiles()]
        b.carry_view = self.carry_view
        b.carry_build = self.carry_build
        b.carry_swap = self.carry_swap
        # the real attestation of a wholly missing stock graph: unverified, repairable_missing (kernel_policy.missing_only)
        attest = b.attest_policy

        def attest_missing(*a, **k):
            r = attest(*a, **k)
            if self.world.get('boot_kernel') == 'empty' and not b.kernel and isinstance(r, dict):
                r = dict(r, verified=False, repairable_missing=True)
            sel = a[0] if a else k.get('selection')
            if (self.world.get('strict_attest') and isinstance(sel, dict) and isinstance(r, dict)
                    and not all(isinstance((sel.get(x) or {}).get('kernel_binding'), dict) for x in ('source', 'target'))):
                # a12-7: kernel_policy.static_bindings refuses a selection without its live kernel bindings
                r = dict(r, verified=False, repairable_missing=False, site='static-source-binding:None')
            return r
        b.attest_policy = attest_missing
        self.base_current = list(b.current)
        # torn flash writes: one more layer over the trace driver's atomic_json hooks
        for module in (agent, auto_control, native):
            prev = module.atomic_json

            def torn(path, value, *a, _prev=prev, **k):
                self.pre_trigger(path)
                self.maybe_tear(path, value)
                return _prev(path, value, *a, **k)
            st.enter_context(patch.object(module, 'atomic_json', side_effect=torn))
        st.enter_context(patch.object(pair, '_uptime', side_effect=lambda: self.clock.mono))
        st.enter_context(patch.object(pair, 'boot_clock', side_effect=lambda: (self.clock.mono, '%032x' % self.boots)))
        b.data['settings']['recovery_return_policy'] = 'healthy_primary'
        # every patched callable is a MagicMock that records each call: millions of time.time()/sleep() calls in 1.5 h of
        # simulated time filled 900 MB; the records are dropped every 100 passes (side effects are kept)
        import gc
        from unittest import mock as _mock
        self.mocks = [o for o in gc.get_objects() if isinstance(o, _mock.NonCallableMock)]

    # ------------------------------------------------------------------------------------------- world
    def diagnostic_w(self):
        blockers = []
        if self.flags['auth'] and self.powered:
            blockers.append('RESERVE-NOT-CONNECTED')
        if self.flags['settling'] and self.powered:
            blockers.append('VENDOR-SETTLING')
        if self.renumber_until is not None and self.clock.sim < self.renumber_until:
            blockers.append('PROFILE-IDENTITY-CHANGED')
        sel = self.live_selection()
        if self.world.get('strict_attest'):
            # a12-7: the live diagnostic selection carries the kernel bindings (route_binding), as on the router
            sel = dict(sel, **{r: dict(sel[r], kernel_binding={'code': None, 'device': sel[r].get('interface'), 'mark': 0, 'table': '0'})
                               for r in ('source', 'target')})
        return blockers, sel

    def preflight(self, backend, settings):
        if self.world.get('boot_kernel') == 'empty' and not self.b.kernel and not self.prep:
            sel = self.live_selection()    # the real preflight never reads the kernel graph (a cold boot has none yet)
        else:
            sel = super().preflight(backend, settings)
        if self.world.get('strict_attest'):
            # a12-7: pair_preflight is choose() - no live kernel bindings (MT3000 probe 11.11.2026)
            sel = dict(sel, **{r: {k: v for k, v in sel[r].items() if k != 'kernel_binding'} for r in ('source', 'target')})
        return sel

    def recompute(self):
        f = self.flags
        base = self.powered and f['wan'] and not f['settling']
        self.b.health_of[self.source] = bool(base and not f['pf'])
        self.b.health_of[self.target] = bool(base and not f['auth'] and not f['rf'])
        self.reserve_lost = bool(self.powered and f['auth'])

    # ------------------------------------------------------------------------------------------- a12-10 early carry fakes
    def tunnel_exists(self, identifier):
        f = self.flags
        base = bool(self.powered and f['wan'] and not f['settling'])
        return base and not f['auth'] if identifier == self.target else base and identifier == self.source

    def saved_profiles(self):
        """The pair's two profiles in the saved (UCI) order: the source first while b.current is the base order."""
        return [self.source, self.target] if list(self.b.current) == self.base_current else [self.target, self.source]

    def carry_view(self):
        b = self.b
        if not b.kernel:
            raise native.Refused('BOOT-CARRY-GRAPH')
        return {'profiles': self.saved_profiles(), 'tunnels': ['1', '2'], 'kernel_first': '1' if list(b.kernel) == list(b.current) else '2'}

    def carry_build(self):
        if self.b.kernel:
            return False
        self.b.kernel = self.b.current[:]
        return True

    def carry_swap(self, first):
        b = self.b
        if not b.kernel:
            raise native.Refused('BOOT-CARRY-GRAPH')
        cur = list(b.current)
        b.kernel = cur[:] if first == self.saved_profiles()[0] else [cur[1], cur[0]] + cur[2:]
        return {'changed': True, 'first': first}

    def early_watch(self):
        """The hotplug watcher (61-homensai-carry -> carry-watch): one early_carry pass per second in the first 600 s of a boot."""
        early = getattr(pair, 'early_carry', None)
        if early is None or not self.powered or self.clock.mono > getattr(pair, 'FAST_CARRY_WINDOW', 600):
            return
        try:
            status = early(self.b)
        except Exception as error:  # noqa: BLE001 -- the product function never raises; a raise is a driver error worth seeing
            status = 'RAISED ' + type(error).__name__
        if status in ('CARRY', 'BOOT-CARRY-SAVED-FIRST'):
            self.note('early_carry', status)
            self.sample()
        if status not in getattr(pair, 'EARLY_STOP', ()):
            self.push(self.clock.sim + 1.0, {'e': 'watch', 'boot': self.boots})

    def renumber_reserve_profile(self):
        """The GL firmware renumbered the RESERVE profile (MT3000 P3 10.11.2026: network.ovpnclient1.config 40354_2034 -> 40354_2029):
        a new profile id, the SAME interface / protocol / vendor tunnel id / route_policy rule. The live selection, the status
        (resolve_pair), the exits and the diagnostic follow the new id; the old id vanished (no health, no exit). The change
        outlives power cuts (it is the router's configuration). Twin: pc_driver.lua renumber_reserve."""
        old = self.target
        self.renum_n = getattr(self, 'renum_n', 0) + 1
        new = '%s_%d' % (old.rsplit('_', 1)[0], 2000 + self.renum_n)
        tgt = self.b.selection['target']
        tgt['id'] = new                 # the same dict object as the profile in b.profiles (native.choose returns it)
        for prof in self.b.profiles:
            if prof.get('interface') == tgt.get('interface') and prof.get('id') == old:
                prof['id'] = new
        if self.b.data['settings'].get('plan_target') == old:
            self.b.data['settings']['plan_target'] = new
        if hasattr(self.b, 'iface') and old in self.b.iface:
            self.b.iface[new] = self.b.iface.pop(old)
        self.b.health_of[old] = False   # a vanished id is not healthy (healthy(): only an explicit True counts)
        self.target = new
        self.recompute()
        self.note('renumber_reserve', {'old': old, 'new': new})

    def push(self, t, ev):
        self.seq += 1
        heapq.heappush(self.heap, (t, self.seq, ev))

    # ------------------------------------------------------------------------------------------- monitor thread (lock-step)
    def mon_sleep(self, seconds):
        me = self.mon
        me['wake'] = self.clock.sim + max(float(seconds or 0), 0.0)
        me['running'] = False
        me['to_main'].set()
        me['to_mon'].wait()
        me['to_mon'].clear()
        if me['kill']:
            raise Killed()
        me['running'] = True

    def mon_main(self, uptime):
        me = self.mon
        me['to_mon'].wait()
        me['to_mon'].clear()
        try:
            if me['kill']:
                return
            _, handled = boot_resume._boot(self.ram, self.dir, self.mon_sleep, uptime, self.clock.monotonic, slow=True)
            boot_resume.watch(self.ram, self.dir, sleep=self.mon_sleep, clock=self.clock.monotonic, handled=handled)
        except Killed:
            pass
        except BaseException:  # noqa: BLE001
            me['error'] = traceback.format_exc()[-1500:]
        finally:
            me['done'] = True
            me['running'] = False
            me['to_main'].set()

    def mon_start(self):
        self.mon = {'to_main': threading.Event(), 'to_mon': threading.Event(), 'wake': self.clock.sim, 'kill': False, 'done': False,
                    'running': False, 'error': None}
        th = threading.Thread(target=self.mon_main, args=(self.clock.mono,), daemon=True)
        self.mon['thread'] = th
        th.start()
        self.mon_step()

    def mon_step(self):
        me = self.mon
        if me is None or me['done']:
            return
        me['to_main'].clear()
        me['to_mon'].set()
        me['to_main'].wait()
        if me.get('error') and not self.mon_error:
            self.mon_error = me['error']

    def mon_kill(self):
        me = self.mon
        if me is None:
            return
        if not me['done']:
            me['kill'] = True
            me['to_main'].clear()
            me['to_mon'].set()
            me['to_main'].wait()
            me['thread'].join(5)
        self.mon = None

    # ------------------------------------------------------------------------------------------- torn writes, triggers
    COUNTED = ('native-transaction.json', 'pair-auto-state.json', 'pair-auto-control.json', 'native-stop.json', boot_resume.MARKER)

    def pre_trigger(self, path):
        """An armed any_write cut with then='tear' fires on THIS write (so it is the one torn), not only on the next one.
        Same set of files as the Lua twin's `counted`."""
        a = self.armed
        if (a is not None and self.clock.sim >= a['t_arm'] and a.get('then') == 'tear' and (a.get('cond') or {}).get('field') == 'any_write'
                and Path(path).name in self.COUNTED and threading.current_thread() is threading.main_thread() and self.in_sup and not self.dead):
            self.eval_trigger(on_write=True)

    def maybe_tear(self, path, value):
        if self.tear and threading.current_thread() is threading.main_thread() and self.in_sup and not self.dead:
            p = Path(path)
            try:
                text = json.dumps(value, separators=(',', ':'))
                pend = p.parent / ('.%s.torn%04d.pending' % (p.name, self.seq % 10000))
                pend.write_text(text[:max(1, len(text) // 2)], encoding='utf-8')
            except (OSError, TypeError, ValueError):
                pass
            self.cut_ev = {'e': 'power_off', 'torn': True, 'cut': self.tear}
            self.tear = None
            self.torn_files.append(p.name)
            self.cut_now()

    def wrote(self, what):
        """trace_driver write hook (journal, pair state, control, stop latch, marker): trigger evaluation only."""
        self.n_writes += 1
        if self.dead:
            raise Killed()
        if self.armed is not None and self.clock.sim >= self.armed['t_arm']:
            self.eval_trigger(on_write=True)

    def eval_trigger(self, on_write):
        a = self.armed
        c = a['cond']
        if c is None:
            return
        f = c['field']
        if f == 'any_write':
            hit = on_write
        else:
            s = self.sample_obs()
            v = s.get(f)
            hit = ('ge' in c and isinstance(v, (int, float)) and v >= c['ge']) or ('in' in c and v in c['in']) or ('eq' in c and v == c['eq'])
        if not hit:
            return
        self.armed = None
        self.cut_info.append({'trigger': f, 'hit_at': self.clock.sim})
        if a.get('then') == 'delay':
            self.push(self.clock.sim + float(a.get('delay') or 0), {'e': 'power_off', 'torn': False, 'cut': a})
        else:
            self.tear = a             # the next product flash write (main thread) is torn; else the cut at the next instant
            self.push(self.clock.sim, {'e': 'power_off', 'torn': False, 'cut': a})

    def cut_now(self):
        """Inside the supervisor (main thread): the cut is raised here; the outer loop applies it."""
        self.dead = True
        self.cut_pending = True
        raise Killed()

    # ------------------------------------------------------------------------------------------- the time axis
    def advance_to(self, target, in_sup=False):
        while True:
            nxt = self.heap[0][0] if self.heap else float('inf')
            mon_t = self.mon['wake'] if (self.mon and not self.mon['done']) else float('inf')
            t = min(nxt, mon_t)
            if t > target:
                break
            self.set_sim(max(t, self.clock.sim))
            if mon_t <= nxt:
                self.mon_step()
                if self.powered:
                    self.sample()
                continue
            _, _, ev = heapq.heappop(self.heap)
            self.apply_world(ev, in_sup)
            if self.powered and ev['e'] not in ('sample', 'end', 'arm', 'watch'):
                self.sample()
        self.set_sim(max(target, self.clock.sim))

    def set_sim(self, t):
        d = t - self.clock.sim
        if d > 0:
            self.clock.sim = t
            self.clock.mono += d
            self.clock.wall += d
            self.real += d

    def apply_world(self, ev, in_sup):
        e = ev['e']
        b = self.b
        if e == 'power_off':
            if not self.powered:
                return
            cut = ev.get('cut')
            if cut is not None and cut.get('ci') in self.cut_fired:
                return            # this cut already happened (a trigger or a tear before its fallback instant)
            self.tear = None
            if in_sup:
                self.cut_ev = ev
                self.cut_now()
            self.do_power_off(ev)
            return
        if ev.get('boot') is not None and ev['boot'] != self.boots:
            return                # an event of an earlier boot's template (that boot was cut short)
        if not self.powered and e not in ('power_on', 'jump', 'sample', 'end', 'arm'):
            return                # nothing happens on a router without power (owner clicks impossible)
        if e == 'owner_start':
            reply = auto_control.start(control_revision=auto_control.current_revision(), request_source='manual')
            self.note('owner_start', (reply.get('blockers') or ['accepted' if reply.get('accepted') else '?'])[0])
        elif e == 'owner_stop':
            try:
                reply = auto_control.stop(request_source='manual')
                r = 'already_requested' if reply.get('already_requested') else 'queued'
            except (OSError, ValueError) as error:
                r = 'error ' + type(error).__name__
            self.note('owner_stop', r)
        elif e == 'policy':
            b.data['settings']['recovery_return_policy'] = ev['v']
        elif e == 'set':
            self.flags[ev['k']] = bool(ev['v'])
            self.recompute()
        elif e == 'renumber':
            import hashlib
            self.identity = hashlib.sha256((self.identity + 'renumber').encode()).hexdigest()
            self.renumber_until = self.clock.sim + W.RENUMBER_BLOCK
            self.note('renumber', None)
        elif e == 'renumber_reserve':
            self.renumber_reserve_profile()
        elif e == 'watch':
            self.early_watch()
        elif e == 'ntp':
            self.clock.wall = self.real
        elif e == 'jump':
            self.clock.wall += float(ev['v'])
        elif e == 'power_on':
            self.do_power_on()
        elif e == 'modules':
            if self.boot_of_modules != self.boots:
                self.boot_of_modules = self.boots
                self.sup_ready = True
        elif e == 'arm':
            if ev['cut'].get('ci') in self.cut_fired:
                return
            self.armed = dict(ev['cut'], t_arm=self.clock.sim)
            if self.armed['cond'] is None:
                self.armed = None
        elif e == 'sample':
            self.snap(ev['tag'])
        elif e == 'end':
            raise ScenarioEnd()

    def do_power_off(self, ev):
        """Both supervisors are dead now (the main-thread supervisor already left serve via Killed)."""
        import shutil
        self.mon_kill()
        self.powered = False
        self.sup_ready = False
        self.armed = None
        self.tear = None
        self.cuts_done += 1
        if ev.get('cut') is not None:
            self.cut_fired.add(ev['cut'].get('ci'))
        self.events_log.append({'t': self.clock.sim, 'e': 'power_off', 'torn': bool(self.torn_files and ev.get('torn')), 'n': self.cuts_done})
        self.wall_at_cut = self.clock.wall
        shutil.rmtree(self.ram)
        self.ram.mkdir()
        for name in self.b.up:
            self.b.up[name] = False
        self.b.guarded = None
        # a12-6 (MT3000 plug P3, alpha12-5): world boot_kernel 'empty' = the prepared MT3000 - the stock vpn-client boot is removed,
        # rtp2.sh builds nothing at the boot, the route-policy graph is missing until a rebuild (backend.apply). Default: from UCI.
        self.b.kernel = [] if self.world.get('boot_kernel') == 'empty' else self.b.current[:]
        self.lose_process()
        self.recompute()
        cut = ev.get('cut') or {}
        if self.world['kind'] == 'matrix':
            self.push(self.clock.sim + float(cut.get('off', 1.0)), {'e': 'power_on'})

    def do_power_on(self):
        if self.powered:
            return
        mode = self.world['clock']
        self.boots += 1
        self.powered = True
        self.clock.mono = 0.0
        self.clock.boot = 0.0
        real = self.real
        if mode in ('ok', 'timeline'):
            wall = real if mode == 'ok' else self.wall_at_cut + (self.clock.sim - self.t_cut_sim())
        # clock modes are named after the NTP step that follows the boot (spec.txt): back_1h boots 1 h AHEAD, forward_1h 1 h BEHIND
        elif mode == 'back_1h':
            wall = real + 3600
        elif mode == 'forward_1h':
            wall = real - 3600
        elif mode == 'epoch_1970':
            wall = 0.0
        elif mode == 'back_during_off':
            wall = self.wall_at_cut - 3600
        elif mode == 'forward_during_off':
            wall = real + 3600
        elif mode == 'ntp_late_10min':
            wall = self.wall_at_cut
        else:
            wall = real
        self.clock.wall = wall
        self.flags.update(settling=False, wan=True, auth=False, rf=False)
        if not self.world.get('pf_persist'):
            self.flags['pf'] = False
        self.renumber_until = None
        self.events_log.append({'t': self.clock.sim, 'e': 'power_on', 'n': self.boots})
        p = self.clock.sim
        for x in self.world['boot']:
            ev = {'e': x['e'], 'boot': self.boots}     # dropped when another boot has begun meanwhile
            if x['k'] is not None:
                ev.update(k=x['k'], v=x['v'])
            self.push(p + x['dt'], ev)
        self.recompute()
        # a12-10: the hotplug watcher starts with netifd (first pass 1 s after the power-on; the tunnel then exists or not)
        self.push(p + 1.0, {'e': 'watch', 'boot': self.boots})
        # the next cut of a burst (relative to this boot), else the final checks
        if self.cut_i < len(self.world['cuts']):
            self.schedule_cut(self.world['cuts'][self.cut_i], p)
        elif self.world['kind'] == 'matrix' and not any(self.live_power(ev) for _, _, ev in self.heap):
            self.last_on = p
            fin = self.world['final']
            for tag in ('f15', 'hour', 'hour11'):
                self.push(p + fin[tag], {'e': 'sample', 'tag': tag})
            self.push(p + fin['hour11'] + 1, {'e': 'end'})

    def live_power(self, ev):
        if ev['e'] not in ('power_off', 'power_on'):
            return False
        cut = ev.get('cut')
        return not (cut is not None and cut.get('ci') in self.cut_fired)

    def t_cut_sim(self):
        for x in reversed(self.events_log):
            if x['e'] == 'power_off':
                return x['t']
        return self.clock.sim

    def schedule_cut(self, cut, ref):
        cut = dict(cut, ci=self.cut_i)
        self.cut_i += 1
        base = 0.0 if cut['ref'] == 'abs' else ref
        if cut.get('cond') is not None:
            self.push(base + cut['arm'], {'e': 'arm', 'cut': cut})
        self.push(base + cut['tmax'], {'e': 'power_off', 'torn': False, 'cut': cut, 'fallback': cut.get('cond') is not None})

    # ------------------------------------------------------------------------------------------- observation
    def sample_obs(self):
        s = self.observe()
        try:
            row = agent.read_json(self.ram / boot_resume.STATE, {})
        except (OSError, ValueError):
            row = {'state': 'BAD'}
        row = row if isinstance(row, dict) else {}
        s['mon'] = row.get('state') or '-'
        s['mon_code'] = row.get('code')
        s['mon_n'] = int(row.get('attempts') or 0) if isinstance(row.get('attempts'), int) else 0
        cur = list(self.b.current)
        s['route'] = 'primary' if cur == self.base_current else ('reserve' if sorted(cur) == sorted(self.base_current) else 'foreign')
        try:
            st = pair.read_state()
        except (OSError, ValueError):
            st = {}
        s['running'] = bool(st.get('ran') and st.get('phase') in ('RUNNING', 'HELD'))
        s['code'] = st.get('recovery_error') or st.get('code') or st.get('failure_code')
        s['powered'] = self.powered
        s['sup'] = 'run' if self.in_sup else ('off' if not self.powered else ('wait' if not self.sup_ready else 'down'))
        return s

    def note(self, what, reply):
        self.events_log.append({'t': self.clock.sim, 'e': what, 'reply': reply})

    def sample(self, force=False):
        s = self.sample_obs()
        key = json.dumps(s, sort_keys=True)
        changed = key != self.last_key
        if changed or force:
            self.last_key = key
            row = dict(s, t=round(self.clock.sim, 3), boot=self.boots, since_mod=round(self.clock.mono - W.MODULES, 3) if self.powered else None,
                       rec=self.rec_done != self.boots)
            self.samples.append(row)
        return changed

    def snap(self, tag):
        s = self.sample_obs()
        s.update(t=round(self.clock.sim, 3), mono=round(self.clock.mono, 3), wall_minus_real=round(self.clock.wall - self.real, 3))
        try:
            s['marker_wanted'] = list(boot_resume.wanted(self.dir))
        except (OSError, ValueError) as error:
            s['marker_wanted'] = ['ERR', str(error)]
        self.snaps_out[tag] = s
        self.sample(force=True)

    # ------------------------------------------------------------------------------------------- supervisor
    def gate(self, name):
        """speed_pause.gate: the top of every supervisor pass (main thread)."""
        if self.dead:
            raise Killed()
        if self.rec_done != self.boots or self.new_sup:
            # the supervisor finished its recovery (write_token): the boot thread starts with it (once per boot)
            first = self.rec_done != self.boots
            self.rec_done = self.boots
            self.new_sup = False
            if first and self.mon is None:
                self.mon_start()
        if self.armed is not None and self.clock.sim >= self.armed['t_arm']:
            self.eval_trigger(on_write=False)
        changed = self.sample()
        self.passes += 1
        if self.passes % 100 == 0:
            for m in self.mocks:
                try:
                    m.reset_mock()
                except Exception:  # noqa: BLE001
                    pass
        self.quiet = 0 if changed else self.quiet + 1
        if self.passes > 20000:
            raise Hung('too many passes')
        if self.clock.sim <= self.last_gate:
            self.advance_to(self.clock.sim + 1.0, in_sup=True)
        elif self.quiet >= 3 and not self.busy_soon():
            self.advance_to(self.clock.sim + QUIET_JUMP, in_sup=True)
        self.last_gate = self.clock.sim
        return False

    def run_world(self, world):
        self.world = world
        self.base_hash = self.b.fingerprint
        self.heap, self.seq = [], 0
        self.flags = {'wan': True, 'settling': False, 'auth': False, 'pf': False, 'rf': False}
        self.powered, self.sup_ready, self.in_sup = True, True, False
        self.renumber_until = None
        self.mon, self.mon_error = None, None
        self.armed, self.tear, self.cut_pending, self.cut_ev, self.cut_fired = None, None, False, None, set()
        self.torn_files, self.cut_info, self.events_log, self.samples, self.snaps_out = [], [], [], [], {}
        self.boots, self.boot_of_modules, self.rec_done, self.new_sup = 1, 1, 0, False
        self.cut_seq = 0
        self.cut_i, self.cuts_done, self.last_on, self.wall_at_cut = 0, 0, None, self.clock.wall
        self.real = W.REAL0
        self.passes, self.quiet, self.last_gate, self.last_key, self.n_writes = 0, 0, -1.0, None, 0
        self.downs, self.errors = 0, []
        self.recompute()
        for ev in world['pre']:
            if ev['e'] == 'power_off' and ev.get('torn'):
                # a cut while the timeline says a flash write is in progress: the first product write in the window is torn
                cut = {'ref': 'abs', 'arm': ev['t'], 'cond': {'field': 'any_write'}, 'then': 'tear', 'tmax': ev['t'] + ev.get('win', 1.0),
                       'ci': 't%d' % self.cut_seq}
                self.cut_seq += 1
                self.push(ev['t'], {'e': 'arm', 'cut': cut})
                self.push(cut['tmax'], {'e': 'power_off', 'torn': False, 'cut': cut})
                continue
            self.push(ev['t'], dict(ev))
        if world['cuts']:
            self.schedule_cut(world['cuts'][0], 0.0)
        elif world['kind'] == 'timeline':
            # finals after the last power_on of the timeline
            lp = world['last_power_on']
            for tag in ('f15', 'hour', 'hour11'):
                self.push(lp + world['final'][tag], {'e': 'sample', 'tag': tag})
            self.push(lp + world['final']['hour11'] + 1, {'e': 'end'})
            self.last_on = lp
        try:
            while True:
                if self.powered and self.sup_ready:
                    self.in_sup = True
                    self.dead = False
                    try:
                        native.STOP = False
                        self.gave_up = False
                        try:
                            native.serve()
                            end, err = ('GIVEUP' if self.gave_up else 'DOWN'), None
                        except (Killed, ScenarioEnd):
                            raise
                        except Exception as error:  # noqa: BLE001
                            end, err = 'DOWN', '%s: %s' % (type(error).__name__, error)
                    except Killed:
                        self.in_sup = False
                        self.dead = False
                        ev = self.cut_ev or {'e': 'power_off', 'torn': True}
                        self.cut_ev = None
                        self.do_power_off(ev)
                        continue
                    self.in_sup = False
                    self.downs += 1
                    if err and len(self.errors) < 5:
                        self.errors.append({'t': self.clock.sim, 'err': err[:300]})
                    # v072 reverted (10.11.2026): the boot resume runs in the MONITOR process (agent.monitor_loop ->
                    # boot_resume.start_thread; Lua: monitor.lua -> boot_resume.new), not in the supervisor: a supervisor crash
                    # or exit leaves it alive (it then serves the restart through the supervisor-start token). Only a cut kills it.
                    self.lose_process()
                    self.events_log.append({'t': self.clock.sim, 'e': 'sup_' + end.lower()})
                    if end == 'GIVEUP':
                        self.sup_ready = False      # the alarm loop: no passes until the next boot (or the end)
                        self.advance_to(self.next_power_event())
                        continue
                    self.new_sup = True
                    self.advance_to(self.clock.sim + 5.0)   # procd respawn
                    continue
                nxt = self.heap[0][0] if self.heap else None
                if nxt is None:
                    break
                self.advance_to(nxt)
        except ScenarioEnd:
            pass
        finally:
            self.mon_kill()
        return {'samples': self.samples, 'snaps': self.snaps_out, 'events': self.events_log, 'downs': self.downs,
                'errors': self.errors, 'mon_error': self.mon_error, 'cut_info': self.cut_info, 'torn': self.torn_files,
                'passes': self.passes, 'boots': self.boots, 'last_on': self.last_on}

    def busy_soon(self):
        """No fast-forward near an owner click, an armed or timed cut: the supervisor keeps its own pace there."""
        lim = self.clock.sim + 40.0
        return self.armed is not None or any(t < lim and (ev['e'] in ('owner_start', 'owner_stop', 'arm') or (ev['e'] == 'power_off' and self.live_power(ev)))
                                             for t, _, ev in self.heap)

    def next_power_event(self):
        ts = [t for t, _, ev in self.heap if self.live_power(ev) or ev['e'] == 'end']
        return min(ts) if ts else self.clock.sim + 1


def run(worlds, budget=240):
    def hung(signum, frame):
        raise Hung('scenario over %d s' % budget)
    signal.signal(signal.SIGALRM, hung)
    out = []
    for world in worlds:
        signal.alarm(budget)
        driver = PCDriver()
        import time as _t
        started = TD.REAL_TIME()
        try:
            driver.setUp()
            res = driver.run_world(world)
            res.update(id=world['id'], runtime='python', seconds=round(TD.REAL_TIME() - started, 2))
            out.append(res)
        except BaseException as error:  # noqa: BLE001
            out.append({'id': world['id'], 'runtime': 'python', 'driver_error': traceback.format_exc()[-3000:],
                        'samples': getattr(driver, 'samples', [])[-20:]})
            if isinstance(error, KeyboardInterrupt):
                raise
        finally:
            signal.alarm(0)
            try:
                driver.mon_kill()
            except Exception:  # noqa: BLE001
                pass
            driver.doCleanups()
    return out


def main(argv):
    if os.getpid() == 1:
        # the fake apply child carries pid=os.getpid(): as PID 1 (docker run without a shell) the product's process checks see
        # init and the supervisor exits after a switch - a harness artefact. Run through a shell or a parent process.
        print('PC-DRIVER python: refusing to run as PID 1 (use sh -c or pc_runner.py)')
        return 2
    worlds = json.loads(Path(argv[1]).read_text(encoding='utf-8'))
    res = run(worlds)
    Path(argv[2]).write_text(json.dumps(res), encoding='utf-8')
    print('PC-DRIVER python: %d worlds, %d driver errors' % (len(res), sum(1 for r in res if 'driver_error' in r)))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
