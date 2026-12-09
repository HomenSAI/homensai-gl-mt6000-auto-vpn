# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Owner decision 10.11.2026 (Telegram egress, part a): a Telegram message goes ONLY through a working VPN tunnel.

With no carrying tunnel nothing is connected or looked up (no socket, no getaddrinfo, no urllib, no subprocess); the message
waits with TELEGRAM-VPN-WAIT (retryable, no failure counter, the report stays queued) and is sent once a tunnel is up. With a
tunnel the socket is SO_BINDTODEVICE (+SO_MARK) before connect, the address comes from the tunnel (DoH to dns.google) and the
system resolver is never used. Lua twin: tests/lua/test_telegram_egress.lua; shared cases: tests/telegram_egress_cases.json.
Fake sockets only: no network, no real token."""
import io
import json
from pathlib import Path
import socket
import ssl
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'files/usr/lib/homensai-vpn'))
import agent  # noqa: E402
import telegram_report as tr  # noqa: E402

CASES = json.loads((HERE / 'telegram_egress_cases.json').read_text(encoding='utf-8'))
TOKEN, CHAT = '123456:SYNTHETICtokenNOTREAL', '-100123'
CONFIG = {'telegram_enabled': '1', 'telegram_chat': CHAT, 'telegram_token': TOKEN, 'telegram_interval': '60'}
BINDING = {'device': 'wgclient1', 'mark': 4096}
T0 = 1794040000.0


class SharedCases(unittest.TestCase):
    def test_which_tunnel_carries_the_message(self):
        for case in CASES['pick']:
            with self.subTest(case=case['name']):
                def binding(logical):
                    row = case['bindings'].get(logical, {'code': 'VPN-001'})
                    return dict(row, code=row.get('code'))
                with patch.object(tr, 'kernel_role', return_value=case['role']), patch.object(agent, 'route_binding', side_effect=binding):
                    carrier = tr.carrier({'profiles': case['profiles']})
                self.assertEqual(carrier['device'] if carrier else 'none', case['expect'])

    def test_a_lookup_result_must_be_a_public_unicast_address(self):
        for case in CASES['ipv4']:
            with self.subTest(ip=case['ip']):
                self.assertEqual(tr.public_ipv4(case['ip']), case['expect'])

    def test_the_dns_google_answer(self):
        for case in CASES['doh']:
            with self.subTest(case=case['name']):
                self.assertEqual(tr.doh_address(case['body']) or 'none', case['expect'])


class Base(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.runtime = Path(temp.name) / 'run'
        self.persist = Path(temp.name) / 'etc'
        self.runtime.mkdir()
        self.persist.mkdir()
        for target, name, value in ((agent, 'RUNTIME', self.runtime), (agent, 'PERSIST', self.persist)):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        import auto_control
        patcher = patch.object(auto_control, 'RUNTIME', self.runtime)
        patcher.start()
        self.addCleanup(patcher.stop)
        for module, name in ((tr.time, 'sleep'),):
            patcher = patch.object(module, name)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = patch.object(tr, 'config_snapshot', side_effect=lambda: dict(CONFIG))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(lambda: tr.CONTEXT.update(status=None))


class WanGuard:
    """Every way out of the process that is not the tunnel-bound socket: any call is a WAN egress."""
    def __init__(self, case):
        self.hits = []
        self.patchers = []
        for target, name in ((socket, 'getaddrinfo'), (socket, 'gethostbyname'), (socket, 'create_connection'),
                             (tr.urllib.request, 'urlopen'), (tr.subprocess, 'run'), (tr.subprocess, 'Popen')):
            self.patchers.append(patch.object(target, name, side_effect=lambda *a, _n=name, **k: self.hits.append(_n) or (_ for _ in ()).throw(AssertionError('WAN egress: ' + _n))))
        self.socket = patch.object(socket, 'socket', side_effect=lambda *a, **k: self.hits.append('socket') or (_ for _ in ()).throw(AssertionError('WAN egress: socket')))
        self.patchers.append(self.socket)

    def __enter__(self):
        for patcher in self.patchers:
            patcher.start()
        return self

    def __exit__(self, *args):
        for patcher in self.patchers:
            patcher.stop()


class NoTunnel(Base):
    def test_no_carrying_tunnel_nothing_is_connected_and_the_message_waits(self):
        with WanGuard(self) as guard, patch.object(tr, 'carrier', return_value=None):
            with self.assertRaises(tr.DeliveryError) as raised:
                tr.send_message(CONFIG, 'hello')
        error = raised.exception
        self.assertEqual(error.code, 'TELEGRAM-VPN-WAIT')
        self.assertEqual((error.uncertain, error.wait, error.retry_after), (False, True, tr.WAIT_RETRY))
        self.assertEqual(guard.hits, [], 'no socket, no lookup, no urllib, no subprocess')

    def test_a_carrier_that_fails_is_the_same_wait(self):
        with WanGuard(self) as guard, patch.object(tr, 'carrier', side_effect=OSError('route table unreadable')):
            with self.assertRaises(tr.DeliveryError) as raised:
                tr.send_message(CONFIG, 'hello')
        self.assertEqual(raised.exception.code, 'TELEGRAM-VPN-WAIT')
        self.assertEqual(guard.hits, [])

    def test_the_real_carrier_without_a_valid_binding_is_none(self):
        (self.runtime / 'status.json').write_text(json.dumps({'profiles': [{'id': 'a', 'interface': 'wg1', 'role': 'source', 'code': None}]}))
        with patch.object(agent, 'route_binding', return_value={'code': 'VPN-001'}):
            self.assertIsNone(tr.carrier())
        (self.runtime / 'status.json').write_text('{broken')
        self.assertIsNone(tr.carrier())

    def test_a_bad_config_is_still_a_config_error(self):
        with patch.object(tr, 'carrier', return_value=None):
            with self.assertRaises(tr.DeliveryError) as raised:
                tr.send_message({'telegram_token': 'bad', 'telegram_chat': CHAT}, 'x')
        self.assertEqual(raised.exception.code, 'TELEGRAM-CONFIG')

    def test_a_round_without_a_tunnel_keeps_the_report_queued(self):
        with WanGuard(self) as guard, patch.object(tr, 'carrier', return_value=None):
            public, state, sent = tr.deliver({}, {'sent': T0 - 4000}, T0)
            self.assertFalse(sent)
            self.assertEqual(public['code'], 'TELEGRAM-VPN-WAIT')
            self.assertEqual((state['last_code'], state['retry_after']), ('TELEGRAM-VPN-WAIT', tr.WAIT_RETRY))
            self.assertNotIn('known_failures', state)
            self.assertNotIn('unknown_deliveries', state)
            self.assertFalse(state.get('uncertain'))
            self.assertNotIn('period_keys', state, 'the report is not marked as sent: it stays queued')
            public2, _, sent2 = tr.deliver({}, state, T0 + 10)  # the backoff holds the item without touching the network
            self.assertFalse(sent2)
            self.assertEqual(public2['code'], 'TELEGRAM-VPN-WAIT')
            self.assertGreater(public2['retry_in'], 0)
        self.assertEqual(guard.hits, [])

    def test_the_notices_wait_too(self):
        native = {'state': 'BLOCKED', 'reason': 'VENDOR-BUSY-WORKERS', 'time': T0, 'busy_seconds': 700}
        with WanGuard(self) as guard, patch.object(tr, 'carrier', return_value=None):
            state = tr.vendor_notice(CONFIG, {'native_failover': native}, {}, T0)
        self.assertEqual(state['last_code'], 'TELEGRAM-VPN-WAIT')
        self.assertNotIn('known_failures', state)
        self.assertEqual(guard.hits, [])

    def test_the_test_message_waits_too(self):
        with WanGuard(self) as guard, patch.object(tr, 'carrier', return_value=None):
            reply = tr.send_test()
        self.assertEqual((reply['delivered'], reply['code'], reply['uncertain']), (False, 'TELEGRAM-VPN-WAIT', False))
        self.assertEqual(guard.hits, [])


class FakeTLS:
    """What ssl wraps: records what the client sent, answers like dns.google / api.telegram.org."""
    def __init__(self, ops, hostname):
        self.ops, self.hostname, self.sent = ops, hostname, b''

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def settimeout(self, seconds):
        pass

    def sendall(self, data):
        self.sent += data
        self.ops.append(('send', self.hostname))

    def makefile(self, mode='r', *a, **k):
        if self.hostname == 'dns.google':
            body = json.dumps({'Status': 0, 'Answer': [{'type': 1, 'data': '149.154.167.220'}]}).encode()
        else:
            body = b'{"ok":true,"result":{}}'
        return io.BytesIO(b'HTTP/1.1 200 OK\r\nContent-Length: %d\r\nConnection: close\r\n\r\n' % len(body) + body)

    def close(self):
        pass


class FakeSocket:
    ops = None

    def __init__(self, *a, **k):
        self.ops.append(('socket',) + a)

    def settimeout(self, seconds):
        pass

    def setsockopt(self, level, option, value):
        self.ops.append(('setsockopt', option, value))

    def connect(self, address):
        self.ops.append(('connect', address))

    def close(self):
        self.ops.append(('close',))


class WithTunnel(Base):
    def setUp(self):
        super().setUp()
        self.ops = []
        FakeSocket.ops = self.ops
        context = self

        class Context:
            def wrap_socket(self, raw, server_hostname=None):
                context.ops.append(('wrap', server_hostname))
                return FakeTLS(context.ops, server_hostname)
        for patcher in (patch.object(socket, 'socket', FakeSocket),
                        patch.object(socket, 'getaddrinfo', side_effect=AssertionError('the system resolver')),
                        patch.object(socket, 'gethostbyname', side_effect=AssertionError('the system resolver')),
                        patch.object(socket, 'create_connection', side_effect=AssertionError('unbound connect')),
                        patch.object(tr.urllib.request, 'urlopen', side_effect=AssertionError('urllib')),
                        patch.object(ssl, 'create_default_context', return_value=Context()),
                        patch.object(tr, 'carrier', return_value=dict(BINDING))):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_the_sockets_are_bound_to_the_device_before_connect_and_the_address_comes_from_the_tunnel(self):
        tr.send_message(CONFIG, 'hello')
        connects = [op[1] for op in self.ops if op[0] == 'connect']
        self.assertEqual(connects, [('8.8.8.8', 443), ('149.154.167.220', 443)], 'the lookup, then the message at the tunnel-resolved address')
        self.assertEqual([op[1] for op in self.ops if op[0] == 'wrap'], ['dns.google', 'api.telegram.org'], 'the certificate is checked for the host name')
        # per connection: SO_BINDTODEVICE and SO_MARK come before connect
        position = 0
        for _ in range(2):
            window = self.ops[position:]
            index = next(i for i, op in enumerate(window) if op[0] == 'connect')
            before = window[:index]
            self.assertIn(('setsockopt', agent.SO_BINDTODEVICE, b'wgclient1\0'), before)
            self.assertIn(('setsockopt', agent.SO_MARK, 4096), before)
            position += index + 1
        sent = [op for op in self.ops if op[0] == 'send']
        self.assertEqual([op[1] for op in sent], ['dns.google', 'api.telegram.org'])

    def test_a_lookup_that_fails_sends_nothing(self):
        with patch.object(tr, 'doh_address', return_value=None):
            with self.assertRaises(tr.DeliveryError) as raised:
                tr.send_message(CONFIG, 'hello')
        self.assertEqual((raised.exception.code, raised.exception.uncertain), ('TELEGRAM-DNS', False))
        self.assertEqual([op[1] for op in self.ops if op[0] == 'connect'], [('8.8.8.8', 443)], 'the message connection was never made')

    def test_the_message_request_is_a_post_to_the_bot_url_and_the_token_is_not_logged(self):
        captured = []
        real = FakeTLS.sendall
        FakeTLS.sendall = lambda self, data: (captured.append((self.hostname, data)), real(self, data))[1]
        self.addCleanup(setattr, FakeTLS, 'sendall', real)
        tr.send_message(CONFIG, 'hello')
        host, request = captured[-1]
        self.assertEqual(host, 'api.telegram.org')
        self.assertTrue(request.startswith(b'POST /bot' + TOKEN.encode() + b'/sendMessage HTTP/1.1\r\nHost: api.telegram.org\r\n'))
        self.assertTrue(captured[0][1].startswith(b'GET /resolve?name=api.telegram.org&type=A HTTP/1.1\r\nHost: dns.google\r\n'))


class Held(Base):
    def test_a_held_report_is_sent_after_the_tunnel_comes_up(self):
        up = [False]
        sent = []
        calls = []

        def carrier(status=None):
            return dict(BINDING) if up[0] else None

        def exchange(binding, address, path, payload):
            calls.append((binding, address))
            sent.append(json.loads(payload)['text'])
            return 200, b'{"ok":true,"result":{}}'
        with patch.object(tr, 'carrier', side_effect=carrier), patch.object(tr, 'resolve_through', return_value='149.154.167.220'), \
                patch.object(tr, 'exchange', side_effect=exchange):
            _, state, was_sent = tr.deliver({}, {'sent': T0 - 4000}, T0)
            self.assertFalse(was_sent)
            self.assertEqual(sent, [])
            _, state, was_sent = tr.deliver({}, state, T0 + tr.WAIT_RETRY + 1)  # still no tunnel when the backoff is over
            self.assertFalse(was_sent)
            self.assertEqual((sent, state.get('known_failures')), ([], None))
            up[0] = True  # the tunnel comes up
            public, state2, was_sent = tr.deliver({}, state, T0 + 2 * tr.WAIT_RETRY + 2)
            self.assertTrue(was_sent)
            self.assertEqual(len(sent), 1, 'exactly one message')
            self.assertEqual(state2['last_code'], 'TELEGRAM-DELIVERED')
            self.assertIn('interval', state2['period_keys'], 'the report is marked as sent')
            self.assertEqual(calls[0], (BINDING, '149.154.167.220'))
            _, _, again = tr.deliver({}, state2, T0 + 2 * tr.WAIT_RETRY + 3)  # and not again in the next round
            self.assertFalse(again)
            self.assertEqual(len(sent), 1)


if __name__ == '__main__':
    unittest.main()
