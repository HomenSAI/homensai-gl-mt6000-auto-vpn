"""Resident status answers: same JSON as agent.py, root-only socket, strict allowlist, automatic fallback.

The page polls 'status' every ~10 s. These tests pin that the memory path answers exactly what the
per-call RPC answers, recomputes on every control change, never serves an old snapshot, falls back to
agent.py for anything unusual, and that the light client never imports the application.
"""
import ast
from contextlib import redirect_stdout
import hashlib
import io
import json
import os
from pathlib import Path
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1] / 'files'
LIB = ROOT / 'usr/lib/homensai-vpn'
sys.path.insert(0, str(LIB))
import agent
import auto_live
import status_client
import status_server
import test_pair_manual_directions as fixture

PLUGIN = ROOT / 'usr/libexec/rpcd/homensai-vpn'
ACL = ROOT / 'usr/share/rpcd/acl.d/luci-app-homensai-vpn.json'
LIST_FILE = ROOT / 'usr/share/homensai-vpn/rpc-list.json'
APPLICATION = {path.stem for path in LIB.glob('*.py')}
# sha256 of `agent.py list` at f493528 (before the status server); the rpcd signature must not move.
# Moved deliberately since: setup_response gained the optional owner ping_interval; setup_stats gained the optional
# retention/days/mb of the statistics storage choice; setup_response gained the optional owner server_pick (2.1.0)
# (methods/ACL unchanged).
# 03.11.2026: setup_recovery gained the optional rescue_stable field (docs/architecture/RESCUE-STABLE-2026-11-03.ru.md)
# 03.11.2026: setup_recovery gained the optional owner failure_model (channel_model, docs/architecture/HMM-DETECTOR-2026-11-03.ru.md)
# integration alpha8: setup_response gained the optional server_pick_model (the expert setting of the approved page)
# 04.11.2026 (2.1.0-alpha9 work): new methods advisor (read), advisor_apply and advisor_settings (write) of the network
# advisor (docs/architecture/NETWORK-ADVISOR-2026-11-04.ru.md); answered by agent.py, not by the status server
# integration 2.1.0-alpha9 (04.11.2026): new write method server_key_accept {profile, observed} - the page's "Accept the
# new key" (server_pin.rpc_accept, answered by agent.py whichever monitor runs; ACL write)
# 04.11.2026 (owner, wizard exit): new write method setup_onboarding_skip {} (setup_config.skip_onboarding, agent.py, ACL write)
# 04.11.2026 (per-target probe log): new read method probe_targets {after, limit} (probe_target_log.py; answered by the Lua monitor
# or by agent.py from the same RAM ring, ACL read; not a status-server method)
# 04.11.2026 (fast end): advisor_settings gained the optional fast, turbo and turbo_ack
# review 04.11.2026 (finding 7): setup_recovery gained the optional flap_* fields of recovery_settings.payload
# 04.11.2026 (expert settings of the page): new write method setup_detector {retry_backoff, probe_spread, reserve_probe_interval,
# parallel_recheck, auto_event_wake, wan_sensor, wan_recover_grace, wg_events, stall_sensor, stall_veto, heartbeat_quorum,
# server_key_pin, probe_target_log} (setup_config.detector_payload, agent.py, ACL write); setup_recovery declares the flap_* fields
# that recovery_settings.payload already accepted (the page now sends them)
# review 06.11.2026 (F-14): new write method telegram_destination {} - the full stored Telegram destination for the settings
# page (agent.py, ACL write); the read-ACL inventory shows its mask only (test_pair_ownership_guards)
# 07.11.2026 (F-35, commit 5c4650ef; BH-07 6333d883 kept the signature): pair_manual gained the optional client_request_id
# (8-64 of [A-Za-z0-9_-], the idempotent manual click, pair_manual.request / lua manual_request.request). The only
# difference of the list since 8d76c90b; no new method, pair_manual stays write-ACL only, acl.d file unchanged.
# 2.1.0-alpha11: + experiment / experiment_start / experiment_stop (the Experiment page, experiment_control.py)
# 07.11.2026 (feat/a11-experimental-settings, owner rule «Экспериментальные настройки»): setup_detector gained the optional
# booleans cusum_trigger and rtt_watch (setup_config.DETECTOR_BOOL, setup_save.lua allow-list); no new method, ACL unchanged.
# 2.1.0-alpha12-25 (F02/F05): restore_apply gained the optional sha256 (the exact archive the owner confirmed) and reconcile
# (the explicit acknowledgement of an unresolved earlier restore); no new method, write ACL unchanged.
# 2.1.0-alpha12 (R3): + writer_clear {confirm} (the owner's manual clear of a writer ownership record, writer_alarm.clear; write ACL)
LIST_SHA256 = 'a4d32471d33e732943aa59e7dc2057aa02bce2240276e78902e631d738713b21'  # a13-137: + ownvpn_state {part, period, before, limit, until} (read ACL: the ONE state snapshot + journal pages); before: a12-113: ownvpn + tunnel, server (server_now); before: a12-112: + telegram_find_chat {} (write ACL); before: a12-111 rc2: setup_telegram + what (telegram_what: all | loss); before: merge a12-108 tg into integ a12-108: the union - setup_telegram + layout (tg) and ownvpn + size, disk (USB stick prepare); before: Telegram message layout: setup_telegram + layout; before: a12-94 B7: + ownvpn_view {action} (read ACL: servers_get / lane_get only); before: merge a12-81: ownvpn = rev, list (lane_put) + base, rid, ops, name, text, token (the page «Servers and lines»; write ACL: + cgi-io upload, file /tmp/homensai-ov-upload write); before: -81: ownvpn + rev, list (lane_put: the address list of a lane; write ACL unchanged); before: a12-72 (own VPN merge on top of a12-71 laneorder): + ownvpn {action, version} (write) / ownvpn_status {} (read); before: owner 23.11 15:42 (a12-71 laneorder): setup_detector + server_order; before: owner 23.11 (a12-71): setup_detector + server_first_total, server_first_fresh_s, server_warm, server_warm_every; before: review LOGIC-71: setup_detector + gap_starve, dataplane_target_series; before: a12-71 LOGIC-71: setup_detector + server_first, server_first_wait; before: merge a12-70: a12-70: setup_response + server_auth_fails, account_sessions_other, account_sessions_limit, + ext_check_start and setup_response.provider_check (a12-70 provider check)  # + setup_response.dead_server_after (a12-66 dead servers), + setup_response.switch_nowait (a12-66), + setup_response.lanes_rebind, net_freeze_reboot (a12-65 C), + setup_response.lane_server_repair (a12-65, replace a dead server inside a lane), + setup_response.fw_zone_restore (a12-63, restore a lost GL firewall zone), + setup_response.wg_endpoint_fix (a12-59, WG endpoint auto-correction), + setup_batch {parts} (O8, write ACL), setup_appearance {language} (O2, write ACL), setup_onboarding.probe (O8), + setup_recovery.priority_member (a12-38, priority_channel), + plain_lanes (R31, write ACL), plain_channel (ROADMAP item 7), channel_import (R18), setup_response boot_mode (a12-8), lanes/lanes_auto (lanes step 3), lanes_character (lanes step 4), setup_response.server_country_lookup (server display), boot_timeline {} (a12-18, read ACL), setup_lanes (a12-18 wizard, write ACL), lane_stats {} (a12-18, read ACL)  # + setup_detector.dataplane_check_timeout, dataplane_prepare (A70-DETECT §10), + setup_detector.dataplane_verdict, dataplane_quiet (a12-70 A70-DETECT), + setup_response.dead_server_after (a12-66 dead servers), + setup_response.switch_nowait (a12-66), + setup_response.lanes_rebind, net_freeze_reboot (a12-65 C), + setup_response.lane_server_repair (a12-65, replace a dead server inside a lane), + setup_response.fw_zone_restore (a12-63, restore a lost GL firewall zone), + setup_response.wg_endpoint_fix (a12-59, WG endpoint auto-correction), + setup_batch {parts} (O8, write ACL), setup_appearance {language} (O2, write ACL), setup_onboarding.probe (O8), + setup_recovery.priority_member (a12-38, priority_channel), + plain_lanes (R31, write ACL), plain_channel (ROADMAP item 7), channel_import (R18), setup_response boot_mode (a12-8), lanes/lanes_auto (lanes step 3), lanes_character (lanes step 4), setup_response.server_country_lookup (server display), boot_timeline {} (a12-18, read ACL), setup_lanes (a12-18 wizard, write ACL), lane_stats {} (a12-18, read ACL)


def plugin_text():
    """The packaged plugin: build_ipk.py stores text files with LF whatever the checkout uses."""
    return PLUGIN.read_text(encoding='utf-8').replace('\r\n', '\n')


def served(reply):
    """Parse an OK reply and return (answer without the serving fields, serving fields)."""
    value = json.loads(reply)
    return value, {key: value.pop(key) for key in ('served_from', 'served_age')}


class Clock:
    def __init__(self, now=1000.0):
        self.now = now

    def __call__(self):
        return self.now


class Counting:
    def __init__(self, value=None):
        self.calls, self.value, self.error = 0, value, None

    def __call__(self, load):
        self.calls += 1
        if self.error is not None:
            raise self.error
        status = load({'missing': True})
        return dict(self.value or {'answer': 'memory', 'calls': self.calls}, monitor=status)


class ServerCase(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.runtime, self.persist = self.root / 'run', self.root / 'save'
        self.runtime.mkdir(mode=0o700)
        self.persist.mkdir()
        self.config = self.root / 'homensai_vpn'
        self.config.write_text('config main\n')
        self.clock = Clock()
        self.status, self.events, self.history = Counting(), Counting({'events': []}), Counting({'history': 1})
        self.live_calls = []

    def live(self, load):
        self.live_calls.append(load({}))
        return {'live': True, 'time': 5}

    def server(self, start=True, **kwargs):
        server = status_server.StatusServer(
            self.runtime, self.persist, {'status': self.status, 'events': self.events, 'history': self.history},
            self.live, agent.read_json, configs=(str(self.config),), clock=self.clock, **kwargs)
        if start:
            server.start()
        self.addCleanup(server.close)
        return server

    def ask(self, server, method='status', request=b'{}'):
        return status_client.ask(method, request, str(server.path), timeout=10)


class Lifecycle(ServerCase):
    def test_socket_is_root_only_and_removed_on_stop(self):
        server = self.server()
        row = os.lstat(str(server.path))
        self.assertTrue(stat.S_ISSOCK(row.st_mode))
        self.assertEqual(stat.S_IMODE(row.st_mode), 0o600)
        self.assertEqual([p.name for p in self.runtime.iterdir()], ['status.sock'], 'no temporary socket is left')
        server.close()
        self.assertFalse(server.path.exists())
        self.assertIsNone(self.ask(server), 'a stopped server makes the client fall back')

    def test_stale_socket_of_a_killed_monitor_is_replaced(self):
        stale = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        stale.bind(str(self.runtime / 'status.sock'))
        stale.close()
        self.assertIsNone(self.ask(SimpleNamespace(path=self.runtime / 'status.sock')), 'stale socket: fallback')
        server = self.server()
        self.assertIsNotNone(self.ask(server))

    def test_monitor_stop_flag_removes_the_socket_without_waiting_for_the_pass(self):
        stopping = [False]
        server = self.server(stopping=lambda: stopping[0])
        stopping[0] = True
        pause = threading.Event()
        for _ in range(50):
            if not server.path.exists():
                break
            pause.wait(0.1)
        self.assertFalse(server.path.exists())
        self.assertEqual(server.answer('status', b'{}'), status_server.FALLBACK)

    def test_serve_owns_the_socket_only_while_the_monitor_runs(self):
        seen = []

        def loop():
            row = os.lstat(str(self.runtime / 'status.sock'))
            seen.append((stat.S_ISSOCK(row.st_mode), stat.S_IMODE(row.st_mode)))

        with patch.object(agent, 'RUNTIME', self.runtime), patch.object(agent, 'PERSIST', self.persist), \
                patch.object(agent, 'monitor_loop', side_effect=loop):
            agent.serve()
        self.assertEqual(seen, [(True, 0o600)])
        self.assertFalse((self.runtime / 'status.sock').exists())

    def test_server_failure_never_stops_monitoring(self):
        with patch.object(agent, 'RUNTIME', self.runtime), patch.object(agent, 'PERSIST', self.persist), \
                patch('status_server.StatusServer.start', side_effect=OSError('no unix sockets')), \
                patch.object(agent, 'monitor_loop') as loop:
            agent.serve()
        loop.assert_called_once()


class Requests(ServerCase):
    def test_only_argument_free_read_methods_are_served(self):
        server = self.server()
        for method in ('status', 'events', 'history', 'auto_live'):
            for request in (b'', b'{}', b' {} ', b'{"ubus_rpc_session":"SESSION"}'):
                with self.subTest(method=method, request=request):
                    self.assertIsNotNone(self.ask(server, method, request))
        for method in ('inventory', 'scan', 'native_start', 'native_stop', 'manual_switch', 'pair_manual',
                       'statistics', 'speed_live', 'list', '', 'status\x00', 'STATUS', '../status'):
            with self.subTest(method=method):
                self.assertEqual(server.answer(method, b'{}'), status_server.FALLBACK)
                self.assertIsNone(status_client.ask(method, b'{}', str(server.path)))

    def test_malformed_or_extra_input_falls_back_to_agent_codes(self):
        server = self.server()
        for request in (b'{"x":1}', b'[]', b'{', b'{"a":1,"a":1}', b'{"n":NaN}', b'x' * 70000, b'\xff'):
            with self.subTest(request=request[:20]):
                self.assertEqual(server.answer('status', request), status_server.FALLBACK)
        self.assertEqual(self.status.calls, 0, 'nothing is computed for a refused request')

    def test_raw_protocol_violations_get_fallback(self):
        server = self.server()
        for raw in (b'status', b'', b'status\n' + b'x' * (status_server.REQUEST_LIMIT + 10)):
            with self.subTest(raw=raw[:20]):
                connection = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                connection.settimeout(5)
                connection.connect(str(server.path))
                try:
                    connection.sendall(raw)
                    connection.shutdown(socket.SHUT_WR)
                except OSError:
                    pass
                reply = b''
                while True:
                    try:
                        chunk = connection.recv(4096)
                    except OSError:
                        break
                    if not chunk:
                        break
                    reply += chunk
                connection.close()
                self.assertIn(reply, (status_server.FALLBACK, b''))

    def test_compute_failure_falls_back_and_is_not_cached(self):
        server = self.server()
        self.status.error = ValueError('SYSTEM-001')
        self.assertEqual(server.answer('status', b'{}'), status_server.FALLBACK)
        self.status.error = None
        self.clock.now += 0.5
        self.assertTrue(server.answer('status', b'{}').startswith(status_server.OK))

    def test_without_a_computing_thread_the_request_falls_back_at_once(self):
        server = self.server(start=False)
        self.assertEqual(server.answer('status', b'{}'), status_server.FALLBACK)
        self.assertEqual(self.status.calls, 0)

    def test_reply_is_one_json_line_with_serving_facts(self):
        server = self.server()
        reply = self.ask(server)
        self.assertTrue(reply.endswith(b'}\n'))
        self.assertEqual(reply.count(b'\n'), 1)
        value, facts = served(reply)
        self.assertEqual(facts['served_from'], 'memory')
        self.assertGreaterEqual(facts['served_age'], 0)
        self.assertEqual(value['answer'], 'memory')
        self.assertEqual(status_server.splice(b'{}', 1.0), b'{"served_from":"memory","served_age":1.0}')


class Writer(ServerCase):
    """The owner's manual click is answered in the running monitor by the same function agent.py calls."""
    def test_click_is_answered_once_by_the_resident_function(self):
        calls = []
        server = self.server(writers={'pair_manual': lambda arguments: calls.append(arguments) or {'accepted': True, 'queued': True}})
        body = self.ask(server, 'pair_manual', b'{"direction":"reserve","control_revision":"' + b'a' * 32 + b'"}')
        self.assertEqual(json.loads(body), {'accepted': True, 'queued': True})
        self.assertEqual(calls, [{'direction': 'reserve', 'control_revision': 'a' * 32}])

    def test_a_failure_after_the_call_is_never_repeated_through_agent(self):
        def broken(arguments):
            raise RuntimeError('after queueing')
        server = self.server(writers={'pair_manual': broken})
        reply = server.answer('pair_manual', b'{"direction":"reserve"}')
        self.assertTrue(reply.startswith(status_server.OK), 'answered here: agent.py would queue a second click')
        self.assertEqual(json.loads(reply[3:])['blockers'], ['PAIR-MANUAL-REQUEST-UNCONFIRMED'])
        server = self.server(writers={'native_stop': broken})
        self.assertEqual(json.loads(server.answer('native_stop', b'{}')[3:])['code'], 'RPC-UNCONFIRMED')

    def test_malformed_click_and_unknown_writers_go_to_agent(self):
        server = self.server(writers={'pair_manual': lambda arguments: {'accepted': True}, 'setup_system': lambda arguments: {}})
        self.assertEqual(server.answer('pair_manual', b'{'), status_server.FALLBACK)
        self.assertEqual(server.answer('setup_system', b'{}'), status_server.FALLBACK, 'only the listed buttons')
        server.close()
        self.assertEqual(server.answer('pair_manual', b'{}'), status_server.FALLBACK, 'stopping monitor: agent.py')


class Freshness(ServerCase):
    def first(self, server):
        value, _ = served(self.ask(server))
        self.assertEqual(self.status.calls, 1)
        return value

    def test_repeated_polls_are_answered_from_memory(self):
        server = self.server()
        self.first(server)
        for step in range(5):
            self.clock.now += 0.9   # closer than a poll period: no prefetch is scheduled in this test
            value, facts = served(self.ask(server))
            self.assertAlmostEqual(facts['served_age'], 0.9 * (step + 1), places=3)
        self.assertEqual(self.status.calls, 1, 'no recomputation while nothing changed')

    def test_an_old_snapshot_is_never_served(self):
        server = self.server()
        self.first(server)
        self.clock.now += status_server.MAX_SERVE_AGE + 0.5
        value, facts = served(self.ask(server))
        self.assertEqual(self.status.calls, 2)
        self.assertEqual(facts['served_age'], 0)

    def test_every_control_change_recomputes_before_answering(self):
        server = self.server()
        self.first(server)
        changes = [
            lambda: agent.atomic_json(self.runtime / 'auto-control-revision.json', {'revision': 'b' * 32}),
            lambda: agent.atomic_json(self.runtime / 'pair-manual-control.json', {'state': 'QUEUED'}),
            lambda: agent.atomic_json(self.persist / 'native-stop.json', {'requested': 1}),
            lambda: agent.atomic_json(self.persist / 'native-transaction.json', {'schema': 1}),
            lambda: (self.runtime / 'scan.request').write_text('{}'),
            lambda: self.config.write_text('config main\n\toption enabled 1\n'),
            lambda: (self.runtime / 'scan.request').unlink(),
        ]
        for number, change in enumerate(changes, start=2):
            change()
            self.clock.now += 0.1
            served(self.ask(server))
            self.assertEqual(self.status.calls, number)

    def test_native_state_change_recomputes_but_a_new_tick_time_does_not(self):
        native = self.runtime / 'native-status.json'
        agent.atomic_json(native, {'state': 'OBSERVING', 'time': 1, 'channel_path': {'confirmed': True, 'checked_at': 1}})
        server = self.server()
        self.first(server)
        agent.atomic_json(native, {'state': 'OBSERVING', 'time': 2, 'channel_path': {'confirmed': True, 'checked_at': 2}})
        self.clock.now += 0.1
        served(self.ask(server))
        self.assertEqual(self.status.calls, 1, 'a controller tick with the same state is an observation')
        for row in ({'state': 'APPLYING', 'time': 3}, {'state': 'APPLYING', 'time': 4, 'blockers': ['X']},
                    {'state': 'APPLYING', 'time': 5, 'blockers': ['X'], 'channel_path': {'confirmed': False}}):
            agent.atomic_json(native, row)
            self.clock.now += 0.1
            served(self.ask(server))
        self.assertEqual(self.status.calls, 4)

    def test_observation_files_wait_for_the_poll_schedule(self):
        server = self.server()
        self.first(server)
        agent.atomic_json(self.runtime / 'status.json', {'time': 2, 'profiles': []})
        agent.atomic_json(self.persist / 'checkpoint.json', {'a': 1})
        self.clock.now += 0.1
        served(self.ask(server))
        self.assertEqual(self.status.calls, 1)

    def test_own_caches_never_trigger_recomputation(self):
        server = self.server()
        self.first(server)
        for name in status_server.SELF_WRITTEN:
            agent.atomic_json(self.runtime / name, {'cache': 1})
        self.clock.now += 0.1
        served(self.ask(server))
        self.assertEqual(self.status.calls, 1)

    def test_monitor_status_is_parsed_once_per_version_and_handed_out_as_a_copy(self):
        agent.atomic_json(self.runtime / 'status.json', {'time': 1, 'profiles': [{'id': 'a'}]})
        server = self.server(start=False)
        with patch.object(agent, 'read_json', wraps=agent.read_json) as read:
            server.read_json = read
            first = server.load_monitor({})
            first['profiles'].append('mutated')
            second = server.load_monitor({})
            self.assertEqual(second, {'time': 1, 'profiles': [{'id': 'a'}]})
            self.assertEqual(read.call_count, 1)
            agent.atomic_json(self.runtime / 'status.json', {'time': 2})
            self.assertEqual(server.load_monitor({}), {'time': 2})
            self.assertEqual(read.call_count, 2)
        (self.runtime / 'status.json').unlink()
        self.assertEqual(server.load_monitor({'default': 1}), {'default': 1})

    def test_symlinked_monitor_status_is_refused(self):
        target = self.root / 'elsewhere.json'
        target.write_text('{"time":1}')
        (self.runtime / 'status.json').symlink_to(target)
        server = self.server(start=False)
        with self.assertRaises(ValueError):
            server.load_monitor({})

    def test_auto_live_is_computed_per_request_from_the_shared_parse(self):
        agent.atomic_json(self.runtime / 'status.json', {'time': 9})
        server = self.server()
        for _ in range(3):
            value, facts = served(self.ask(server, 'auto_live'))
            self.assertEqual(value, {'live': True, 'time': 5})
        self.assertEqual(self.live_calls, [{'time': 9}] * 3)


class Prefetch(ServerCase):
    def test_one_computation_per_poll_ready_before_the_next_poll(self):
        server = self.server(start=False)
        server.compute('status')
        self.assertTrue(server.answer('status', b'{}').startswith(status_server.OK))
        self.clock.now += 10
        self.assertTrue(server.answer('status', b'{}').startswith(status_server.OK))
        self.assertEqual(self.status.calls, 1)
        self.assertAlmostEqual(server._period['status'], 10)
        self.clock.now += 8.5
        self.assertIsNone(server._choose(), 'too early')
        self.clock.now += 0.5
        self.assertEqual(server._choose(), 'status')
        server.compute('status')
        self.clock.now += 0.5
        self.assertIsNone(server._choose(), 'already prepared for this poll')
        self.clock.now += 0.5
        value, facts = served(server.answer('status', b'{}')[3:])
        self.assertEqual(facts['served_age'], 1.0)
        self.assertEqual(self.status.calls, 2)

    def test_no_background_work_without_polls(self):
        server = self.server(start=False)
        self.assertIsNone(server._choose())
        server.compute('status')
        server.answer('status', b'{}')
        self.clock.now += status_server.DEMAND_WINDOW + 1
        agent.atomic_json(self.runtime / 'auto-control.json', {'mode': 'off'})
        self.assertIsNone(server._choose())

    def test_control_change_is_prepared_before_the_next_poll(self):
        server = self.server(start=False)
        server.compute('status')
        server.answer('status', b'{}')
        agent.atomic_json(self.runtime / 'auto-control.json', {'mode': 'on'})
        self.clock.now += 1
        self.assertIsNone(server._choose(), 'never more often than MIN_REFRESH')
        self.clock.now += status_server.MIN_REFRESH
        self.assertEqual(server._choose(), 'status')


class SameAnswerAsAgent(unittest.TestCase):
    """The real builders on the deterministic pair fixture: memory answers equal agent.py answers."""

    def setUp(self):
        self.case = fixture.PairManualDirections()
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.case.kernel_applied = True
        for target, value in (('speed_test.public_status', {'results': []}), ('retention_settings.configured_days', 7)):
            patcher = patch(target, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def legacy(self, method):
        output = io.StringIO()
        with patch.object(sys, 'stdin', SimpleNamespace(buffer=io.BytesIO(b'{}'))), redirect_stdout(output):
            agent.rpc(method)
        return json.loads(output.getvalue())

    def test_status_events_history_and_auto_live_match_the_per_call_rpc(self):
        manual = __import__('pair_manual')
        manual.request('primary', self.case.revision)
        server = status_server.StatusServer(
            self.case.runtime, self.case.persist,
            {'status': agent.status_reply, 'events': agent.events_reply, 'history': agent.history_reply},
            auto_live.snapshot, agent.read_json, configs=()).start()
        self.addCleanup(server.close)
        for method in ('status', 'events', 'history', 'auto_live'):
            with self.subTest(method=method):
                expected = self.legacy(method)
                reply = status_client.ask(method, b'{}', str(server.path))
                self.assertIsNotNone(reply)
                value, facts = served(reply)
                self.assertEqual(facts['served_from'], 'memory')
                self.assertEqual(value, expected)
        status, _ = served(status_client.ask('status', b'{}', str(server.path)))
        self.assertEqual(status['manual_switch']['state'], 'QUEUED')
        self.assertIn('channel_path', status)
        self.assertIn('history_split', status)


class Client(unittest.TestCase):
    def test_client_imports_only_the_standard_socket_tools(self):
        tree = ast.parse((LIB / 'status_client.py').read_text(encoding='utf-8'))
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(alias.name.split('.')[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                imported.add((node.module or '').split('.')[0])
        self.assertEqual(imported, {'_socket', 'os', 'sys', 'time', 'subprocess'})
        self.assertFalse(imported & APPLICATION)

    def run_client(self, socket_path, agent_path, method='status', request=b'{}'):
        """Run the client as rpcd would (python3 -I -S) and report its output and loaded modules."""
        code = ('import importlib.util,sys\n'
                'spec=importlib.util.spec_from_file_location("light",%r)\n'
                'light=importlib.util.module_from_spec(spec);spec.loader.exec_module(light)\n'
                'code=light.main([%r],path=%r,python=sys.executable,agent=%r)\n'
                'sys.stderr.write(" ".join(sorted(sys.modules)))\n'
                'raise SystemExit(code)\n') % (str(LIB / 'status_client.py'), method, socket_path, agent_path)
        return subprocess.run([sys.executable, '-I', '-S', '-c', code], input=request, capture_output=True, timeout=30)

    def fake_agent(self, directory):
        path = Path(directory) / 'fake_agent.py'
        path.write_text('import json,sys\n'
                        'print(json.dumps({"argv":sys.argv[1:],"stdin":sys.stdin.buffer.read().decode()}))\n'
                        'raise SystemExit(3)\n')
        return str(path)

    def test_served_poll_loads_no_application_module(self):
        with tempfile.TemporaryDirectory() as directory:
            runtime = Path(directory) / 'run'
            runtime.mkdir(mode=0o700)
            server = status_server.StatusServer(runtime, Path(directory), {
                'status': lambda load: {'answer': 'memory'}, 'events': lambda load: {'events': []},
                'history': lambda load: {'time': 1}}, lambda load: {'live': True}, agent.read_json, configs=()).start()
            self.addCleanup(server.close)
            result = self.run_client(str(server.path), self.fake_agent(directory))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(served(result.stdout)[0], {'answer': 'memory'})
            modules = set(result.stderr.decode().split())
            self.assertFalse(modules & APPLICATION, sorted(modules & APPLICATION))
            self.assertNotIn('json', modules, 'the client copies bytes; it does not even parse them')
            self.assertNotIn('socket', modules, 'the C module only: socket.py would load enum and selectors')

    def test_missing_or_stale_socket_runs_agent_with_the_same_request(self):
        with tempfile.TemporaryDirectory() as directory:
            stale = Path(directory) / 'stale.sock'
            holder = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            holder.bind(str(stale))
            holder.close()
            for path in (str(Path(directory) / 'missing.sock'), str(stale)):
                with self.subTest(path=path):
                    result = self.run_client(path, self.fake_agent(directory), request=b'{"ubus_rpc_session":"S"}\n')
                    self.assertEqual(result.returncode, 3, 'agent.py exit status is kept')
                    self.assertEqual(json.loads(result.stdout), {'argv': ['call', 'status'],
                                                                 'stdin': '{"ubus_rpc_session":"S"}\n'})


class Plugin(unittest.TestCase):
    """The rpcd executable: a POSIX sh dispatcher, run here with the test paths substituted."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.runtime = self.root / 'run'
        self.runtime.mkdir(mode=0o700)
        self.socket = self.runtime / 'status.sock'
        fake = self.root / 'agent.py'
        fake.write_text('import json,sys\n'
                        'print(json.dumps({"agent":sys.argv[1:],"stdin":sys.stdin.buffer.read().decode()}))\n')
        client = self.root / 'status_client.py'
        client.write_text((LIB / 'status_client.py').read_text(encoding='utf-8')
                          .replace("'/var/run/homensai-vpn/status.sock'", repr(str(self.socket)))
                          .replace("'/usr/bin/python3'", repr(sys.executable))
                          .replace("'/usr/lib/homensai-vpn/agent.py'", repr(str(fake))))
        self.plugin = self.root / 'plugin'
        self.plugin.write_text(plugin_text()
                               .replace('/usr/lib/homensai-vpn/status_client.py', str(client))
                               .replace('/usr/lib/homensai-vpn/agent.py', str(fake))
                               .replace('/var/run/homensai-vpn/status.sock', str(self.socket))
                               .replace('/usr/bin/python3', sys.executable))

    def run_plugin(self, *arguments, request=b''):
        result = subprocess.run(['sh', str(self.plugin)] + list(arguments), input=request,
                                capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def start(self):
        server = status_server.StatusServer(self.runtime, self.root, {
            'status': lambda load: {'answer': 'memory'}, 'events': lambda load: {'events': []},
            'history': lambda load: {'time': 1}}, lambda load: {'live': True}, agent.read_json, configs=()).start()
        self.addCleanup(server.close)
        return server

    def test_plugin_is_posix_sh_and_keeps_the_agent_entry(self):
        text = plugin_text()
        self.assertTrue(text.startswith('#!/bin/sh\n'))
        self.assertTrue(text.rstrip().endswith('exec /usr/bin/python3 /usr/lib/homensai-vpn/agent.py "$@"'))
        self.assertIn('python3 -I -S /usr/lib/homensai-vpn/status_client.py', text)
        subprocess.run(['sh', '-n', str(self.plugin)], check=True)

    def test_list_and_write_methods_always_use_agent(self):
        self.start()
        self.assertEqual(self.run_plugin('list'), {'agent': ['list'], 'stdin': ''})
        for method in ('native_start', 'scan', 'inventory', 'statistics', 'speed_live'):
            with self.subTest(method=method):
                self.assertEqual(self.run_plugin('call', method, request=b'{"control_revision":"x"}'),
                                 {'agent': ['call', method], 'stdin': '{"control_revision":"x"}'})

    def test_list_is_the_shipped_file_without_python(self):
        """E-3 (emulator install runs 3-4): rpcd's "list" (at every rpcd start and reload) is answered from the shipped file,
        so the object is registered at once instead of after a Python start; agent.py only when the file is missing."""
        listing = self.root / 'rpc-list.json'
        listing.write_bytes(LIST_FILE.read_bytes())
        self.plugin.write_text(self.plugin.read_text().replace('/usr/share/homensai-vpn/rpc-list.json', str(listing)))
        self.assertEqual(self.run_plugin('list'), json.loads(LIST_FILE.read_text()))
        listing.unlink()
        self.assertEqual(self.run_plugin('list'), {'agent': ['list'], 'stdin': ''})

    def onboarding_plugin(self, agent_body, wait='2'):
        """The plugin with a fake agent.py for the wizard save and the RAM directory moved into the test root."""
        slow = self.root / 'slow_agent.py'
        slow.write_text(agent_body)
        self.plugin.write_text(plugin_text()
                               .replace('/usr/lib/homensai-vpn/agent.py', str(slow))
                               .replace('dir=/var/run/homensai-vpn', 'dir=' + str(self.runtime))
                               .replace('/usr/bin/python3', sys.executable))
        return dict(os.environ, HOMENSAI_ONBOARDING_WAIT=wait, PATH=os.environ.get('PATH', '/usr/bin:/bin'))

    def call_onboarding(self, env, method='setup_onboarding', request=b'{"system":{}}'):
        started = time.monotonic()
        result = subprocess.run(['sh', str(self.plugin), 'call', method], input=request, capture_output=True, timeout=30, env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout), time.monotonic() - started

    def test_a_fast_wizard_save_answers_as_before(self):
        """E-2 (emulator install run 4): a save that ends within the wait returns agent.py's own answer, byte for byte."""
        env = self.onboarding_plugin('import json,sys\n'
                                     'print(json.dumps({"saved":True,"argv":sys.argv[1:],"stdin":sys.stdin.read()}))\n')
        for method in ('setup_onboarding', 'setup_onboarding_skip'):
            answer, _ = self.call_onboarding(env, method)
            self.assertEqual(answer, {'saved': True, 'argv': ['call', method], 'stdin': '{"system":{}}'})
        deadline = time.monotonic() + 5
        while list(self.runtime.glob('onboarding-in.*')) and time.monotonic() < deadline:
            time.sleep(0.1)
        self.assertEqual(list(self.runtime.glob('onboarding-in.*')), [], 'request and answer files are removed')

    def test_a_slow_wizard_save_answers_pending_and_still_saves(self):
        """E-2: LuCI aborts a call after 20 s; a slower save answers ONBOARDING-SAVE-PENDING in time and finishes in the
        background (here: the fake agent writes its marker after the plugin has answered), then removes its files."""
        marker = self.root / 'saved'
        env = self.onboarding_plugin('import sys,time\nrequest=sys.stdin.read()\ntime.sleep(3)\n'
                                     'open(%r,"w").write(request)\nprint(\'{"saved": true}\')\n' % str(marker), wait='1')
        answer, took = self.call_onboarding(env)
        self.assertEqual(answer, {'saved': False, 'pending': True, 'code': 'ONBOARDING-SAVE-PENDING'})
        self.assertLess(took, 3)
        self.assertFalse(marker.exists())
        deadline = time.monotonic() + 15
        while (not marker.exists() or list(self.runtime.glob('onboarding-in.*'))) and time.monotonic() < deadline:
            time.sleep(0.2)
        self.assertEqual(marker.read_text(), '{"system":{}}', 'the background save got the same request bytes')
        self.assertEqual(list(self.runtime.glob('onboarding-in.*')), [], 'the late answer is removed: nobody reads it')

    def test_a_wizard_save_without_an_answer_is_unconfirmed(self):
        env = self.onboarding_plugin('import sys\nsys.exit(1)\n')
        answer, _ = self.call_onboarding(env)
        self.assertEqual(answer, {'saved': False, 'code': 'ONBOARDING-SAVE-UNCONFIRMED'})

    def test_read_methods_come_from_memory_and_fall_back_when_the_monitor_is_down(self):
        self.assertEqual(self.run_plugin('call', 'status', request=b'{}'), {'agent': ['call', 'status'], 'stdin': '{}'})
        server = self.start()
        value, facts = served(json.dumps(self.run_plugin('call', 'status', request=b'{}')))
        self.assertEqual((value, facts['served_from']), ({'answer': 'memory'}, 'memory'))
        self.assertEqual(self.run_plugin('call', 'status', request=b'{"extra":1}'),
                         {'agent': ['call', 'status'], 'stdin': '{"extra":1}'}, 'arguments: agent.py decides')
        self.assertEqual(self.run_plugin('call', 'auto_live', request=b'{}')['live'], True)
        server.close()
        self.assertEqual(self.run_plugin('call', 'history', request=b'{}'), {'agent': ['call', 'history'], 'stdin': '{}'})


class Signature(unittest.TestCase):
    def test_rpc_list_and_acl_are_unchanged(self):
        output = io.StringIO()
        with redirect_stdout(output):
            agent.rpc('list')
        self.assertEqual(hashlib.sha256(output.getvalue().encode()).hexdigest(), LIST_SHA256)
        # E-3: the shipped list the rpcd dispatcher answers with is byte for byte agent.py's list (regenerate it with
        # python3 -c "import agent; agent.rpc('list')" > ../../share/homensai-vpn/rpc-list.json in usr/lib/homensai-vpn)
        self.assertEqual(LIST_FILE.read_text(encoding='utf-8').replace('\r\n', '\n'), output.getvalue())
        acl = json.loads(ACL.read_text())['luci-app-homensai-vpn']
        read = set(acl['read']['ubus']['homensai-vpn'])
        write = set(acl['write']['ubus']['homensai-vpn'])
        self.assertLessEqual(status_server.METHODS, read)
        self.assertFalse(status_server.METHODS & write, 'the read path serves read-ACL methods only')
        self.assertEqual(status_server.WRITERS, {'pair_manual', 'native_start', 'native_stop', 'fault_start', 'fault_cancel',
                                                 'setup_probe', 'setup_response', 'setup_stats'})
        self.assertLessEqual(status_server.WRITERS, write, 'the button methods keep their write ACL in rpcd')
        self.assertEqual(set(agent.CONTROL_METHODS) | {'pair_manual'}, status_server.WRITERS)
        self.assertEqual(set(status_client.METHODS), status_server.METHODS | status_server.WRITERS)


if __name__ == '__main__':
    unittest.main()
