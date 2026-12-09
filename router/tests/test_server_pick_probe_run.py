# HomenS.AI Auto VPN · © 2026 Serhii Khomenko · https://homensai.com/ · https://github.com/HomenSAI
"""a12-70: the REAL server_pick.PROBE_SCRIPT (the WireGuard probe handshake) run by sh with stub uci/wg/ip/nft: the first
handshake ends it (0), no packet at all -> 12 (silent), cookie replies only -> 13 (loaded), no counter -> 1, a host name or a
non-IPv4 endpoint -> 14 before anything is created (never given to `wg set`), the host of another tunnel -> 6; the temporary
interface and the counter table are removed on every exit."""
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'files/usr/lib/homensai-vpn'))
import server_pick as S  # noqa: E402

UCI = r'''case "$*" in
"-q get wireguard.peer_2067.group_id") echo 10004;;
"-q get wireguard.peer_2067.private_key") echo PRIVKEY=;;
"-q get wireguard.peer_2067.public_key") echo PUBKEY=;;
"-q get wireguard.peer_2067.end_point_ip") cat @R@/endpoint;;
*) exit 1;;
esac'''
WG = r'''echo "wg $*" >> @R@/log
case "$*" in
"show all endpoints") [ -f @R@/wg.out ] && cat @R@/wg.out;exit 0;;
*listen-port) echo 40000;;
*latest-handshakes) if [ "$MODE" = hs ];then printf 'PUBKEY=\t1795000000\n';else printf 'PUBKEY=\t0\n';fi;;
esac
exit 0'''
NFT = r'''echo "nft $*" >> @R@/log
case "$1" in
add) [ "$MODE" = nonft ] && exit 1;exit 0;;
list) case "$MODE" in
  cookie) c=3;b=0;a=3;; silent) c=0;b=0;a=0;; other) c=0;b=0;a=2;; *) c=0;b=1;a=1;; esac
  printf 'table inet x {\n\tchain c {\n'
  printf '\t\tip saddr 203.0.113.9 udp sport 51820 udp dport 40000 udp length 72 counter packets %s bytes 0\n' $c
  printf '\t\tip saddr 203.0.113.9 udp sport 51820 udp dport 40000 udp length 100 counter packets %s bytes 0\n' $b
  printf '\t\tip saddr 203.0.113.9 udp sport 51820 udp dport 40000 counter packets %s bytes 0\n\t}\n}\n' $a;;
esac
exit 0'''


@unittest.skipUnless(sys.platform.startswith('linux') and shutil.which('sh'), 'the probe handshake script is run by a POSIX shell (Linux)')
class WgProbeScriptRuns(unittest.TestCase):
    def setUp(self):
        self.R = Path(tempfile.mkdtemp(prefix='wgprobe'));R = self.R;self.bin = R / 'bin';self.bin.mkdir()
        (R / 'tmp/run/ovpn_resolved_ip').mkdir(parents=True)
        self.endpoint = '203.0.113.9:51820'
        for name, body in (('uci', UCI), ('wg', WG), ('nft', NFT), ('ip', 'echo "ip $*" >> @R@/log;exit 0')):
            f = self.bin / name;f.write_text('#!/bin/sh\n' + body.replace('@R@', str(R)) + '\n');f.chmod(0o755)
        self.text = S.PROBE_SCRIPT.replace('/tmp/', str(R) + '/tmp/')

    def tearDown(self):shutil.rmtree(self.R, ignore_errors=True)

    def run_probe(self, mode, window='2', wait=None):
        (self.R / 'endpoint').write_text(self.endpoint + '\n')
        if (self.R / 'log').exists():(self.R / 'log').unlink()
        env = dict(os.environ, PATH=str(self.bin) + ':' + os.environ['PATH'], MODE=mode)
        done = subprocess.run(['sh', '-c', self.text, 'wg_probe', 'peer_2067', 'wgclient2', window] + ([wait] if wait else []), env=env, capture_output=True, timeout=60, text=True)
        log = (self.R / 'log').read_text() if (self.R / 'log').exists() else ''
        return done.returncode, done.stdout, log

    def test_verdicts_and_cleanup(self):
        for mode, rc, verdict in (('hs', 0, 'ok'), ('silent', 12, 'silent'), ('cookie', 13, 'loaded'), ('nonft', 1, 'silent'), ('other', 1, 'silent')):
            got, out, log = self.run_probe(mode)
            self.assertEqual(got, rc, (mode, out, log));self.assertEqual(S._PROBE_RC[got], verdict)
            self.assertIn('wg set hvp2 fwmark 0x8000 private-key', log)
            self.assertIn('endpoint 203.0.113.9:51820 persistent-keepalive 1', log)
            self.assertIn('ip link del hvp2', log.split('ip link set hvp2 up')[-1], 'the interface is removed on every exit')
            if mode != 'nonft':self.assertIn('nft delete table inet hvp', log, 'the counter table is removed')
        self.assertEqual(S.probe_detail(self.run_probe('cookie')[1]), 'cookie 3, reply 0, all 3 in 2 s')
        self.assertEqual(S.probe_detail(self.run_probe('nonft')[1]), 'no counter in 2 s')
        self.assertIn('hvp w=12 ', self.run_probe('cookie', 'x')[1], 'a bad window argument falls back to 12 s')

    def test_silent_is_decided_after_two_initiations_cookie_waits_the_window(self):
        """a12-70 (stand X1 22.11: de684/de688 4 initiations in 16 s, zero inbound packets): no packet at all after ~6 s (two
        initiations) -> silent at once; a cookie seen -> the whole window (the handshake can come with the second initiation)."""
        got, out, log = self.run_probe('silent', '9')
        self.assertEqual(got, 12, out);self.assertRegex(out, r' s=[67]$', 'decided at ~6 s, not at 9 s')
        got, out, log = self.run_probe('cookie', '8')
        self.assertEqual(got, 13, out);self.assertRegex(out, r' s=(8|9)$', 'a loaded server is given the whole window')

    def test_names_and_neighbours_never_reach_wg_set(self):
        for bad in ('de684.nordvpn.com:51820', '203.0.113.9', '[2001:db8::1]:51820', '300.1.1.1:51820', '203.0.113.9:5182x'):
            self.endpoint = bad
            got, out, log = self.run_probe('hs')
            self.assertEqual(got, 14, bad);self.assertNotIn('wg set', log, bad);self.assertNotIn('ip link add', log, bad)
        self.endpoint = '203.0.113.9:51820'
        (self.R / 'wg.out').write_text('wgclient1\tPUB\t203.0.113.9:51820\n')
        got, out, log = self.run_probe('hs');self.assertEqual(got, 6);self.assertNotIn('ip link add', log)


    @unittest.skipUnless(shutil.which('flock'), 'flock(1) (busybox on the router)')
    def test_one_probe_per_hvp_interface(self):
        """Codex 22.11: the provider check (wait 0) and Auto (wait 15) never share hvp<N>: while one probe holds it, a check
        probe exits 15 ('wait') before touching the interface; an Auto probe waits and runs after the first one removed it."""
        (self.R / 'endpoint').write_text(self.endpoint + '\n')
        env = dict(os.environ, PATH=str(self.bin) + ':' + os.environ['PATH'], MODE='cookie')
        first = subprocess.Popen(['sh', '-c', self.text, 'wg_probe', 'peer_2067', 'wgclient2', '4', '15'], env=env, stdout=subprocess.PIPE, text=True)
        try:
            for _ in range(100):
                if (self.R / 'log').exists() and 'ip link set hvp2 up' in (self.R / 'log').read_text():break
                time.sleep(0.05)
            t0 = time.monotonic()
            check = subprocess.run(['sh', '-c', self.text, 'wg_probe', 'peer_2067', 'wgclient2', '4', '0'], env=env, capture_output=True, timeout=30, text=True)
            self.assertEqual(check.returncode, 15);self.assertEqual(S._PROBE_RC[15], 'wait');self.assertLess(time.monotonic() - t0, 2)
            auto = subprocess.run(['sh', '-c', self.text, 'wg_probe', 'peer_2067', 'wgclient2', '4', '15'], env=env, capture_output=True, timeout=30, text=True)
        finally:
            first.communicate(timeout=30)
        self.assertEqual((first.returncode, auto.returncode), (13, 13))
        log = [l for l in (self.R / 'log').read_text().splitlines() if l.startswith('ip link')]
        self.assertEqual(log, ['ip link del hvp2', 'ip link add hvp2 type wireguard', 'ip link set hvp2 up', 'ip link del hvp2'] * 2,
                         'strictly one after the other; the check probe touched nothing')


if __name__ == '__main__':
    unittest.main()
