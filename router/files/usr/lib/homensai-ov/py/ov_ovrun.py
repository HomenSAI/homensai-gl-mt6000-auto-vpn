# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, stage G part 2 (phase F6): the OpenVPN EXECUTOR - the only I/O part of the OpenVPN tunnel (process,
management socket owner, routes in our tables, probe, AUTH policy, make-before-break). Pure decisions come from
ov_ovpn (process contract, session, AUTH policy, stop) and ov_ovprof (model, order, routes, MBB plan).
Lua twin: lua/ov_ovrun.lua (stage G part 3; nixio or luasocket unix sockets, VPN-OWN-128 when neither). The Tunnel
logic runs over an injected I/O object (RealIO here; FakeIO replays the scripted answers of tests/ov_cases_g3.json
on both twins), so the executor decisions are shared cases and the real I/O is checked in the lab.

- secrets: one JSON file 0600 in RAM (save_secrets: O_CREAT 0600 + rename); a process gets ca/tls key as 0600 files in
  its own 0700 run directory and the login/password only through the socket, at `>PASSWORD:Need 'Auth'`;
  the secret text is never logged, journaled or put in an argv/exception.
- every command is an argv list without a shell; the run directory is removed after the process is stopped.
- after CONNECTED the device gets loose rp_filter (2, like ov_exec.loose_rp for ovwN: the reply of a `ping -I ovoN`
  probe comes on ovoN while the channel table may still point to the old device) and a probe table; the traffic route
  moves only after the probe through that device answered (lesson A-2 / F3 -69: «up» is not «works»).
- a NON-password failure ('down' of wait = TLS/silence, the probe through ovoN failed) holds the host 60 -> 120 -> 300 s
  (ov_ovpn.soft_failed, VPN-OWN-127); while the WAN is down (io.wan_up() is False) nobody is held."""
import json
import os
import select
import shutil
import signal
import socket
import subprocess
import time

import ov_codes
import ov_ovnm as N
import ov_ovpn as O
import ov_ovprof as P
import ov_stops as S

C = O.C
CONNECT_WAIT = S.val('ovpn_connect_wait')
PROBE_TRIES = S.val('ovpn_probe_tries')
# lesson 9 (Codex M8): a failed route/rule command of a plan step is tried once more before the plan fails (a
# command that failed changed nothing, so the repeat is safe); bounded - never a loop
CMD_TRIES = S.val('cmd_tries')
POLL_WAIT = 0.3  # stage B part 2: one look at a connecting process in a tick
# a12-73 (stand -72e: the tick holds the module lock, an owner RPC waits 10 s for it): one liveness look of a management process per
# tick reads what the socket buffered (>BYTECOUNT every second) within 0.3 s, never 1.2 s per member
TICK_LOOK = 0.3
# a12-98 (owner 28.11, lab SEC-LEAKS-96 O-1: after `kill -9` of a live openvpn the LAN stayed dark 205 s - the killed host counted as tried,
# the next one was in its soft hold, the account paused): a carrier that answered its probe within EXT_FRESH s and then vanished with no
# reason of the SERVER in its log (no AUTH_FAILED, no ping-restart, no server close, no TLS error: ended() None / VPN-OWN-120) died from
# OUTSIDE - its host gets ONE immediate retry, no soft hold (VPN-OWN-365); a second such death of the same host within EXT_RETRY_WINDOW s
# is judged as before. The account's login gap, unclean pause and pace still apply to the retry (ov_ovpn.may_try / may_login).
EXT_FRESH = 30
EXT_RETRY_WINDOW = 600
# a12-82: the waits of the ACCOUNT's login timing (ov_ovpn.may_login) -> their ov_stops rule; a refusal by them is no failure of anybody
WAIT_CODES = {C('OWN-OVPN-LOGIN-GAP'): 'ovpn_login_gap', C('OWN-OVPN-UNCLEAN'): 'ovpn_unclean_pause',
              C('OWN-OVPN-GL-SESSION'): 'ovpn_unclean_pause',  # a12-97 C1: a host GL's OpenVPN client just left (ov_ovpn.may_try)
              C('OWN-OVPN-ACCT-SESSIONS'): 'session_budget',  # a12-111: the account holds as many sessions as its provider allows
              C('OWN-OVPN-SESSION-GAP'): 'ovpn_session_gap'}  # a12-111 sessgap (owner 01.12): the pause after the last session's exit
STOP_MAX = 60  # a12-111 sessgap: a stop's own wait counted into the exit time (io.stop waits <= ovpn_stop_wait s, then SIGKILL)


def save_secrets(path, secrets):
    tmp = path + '.tmp'
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.fchmod(fd, 0o600)
        os.write(fd, json.dumps(secrets, sort_keys=True).encode('utf-8'))
    finally:
        os.close(fd)
    os.rename(tmp, path)


def load_secrets(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def _write600(path, text):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.fchmod(fd, 0o600)
        os.write(fd, text.encode('utf-8'))
    finally:
        os.close(fd)


def run(argv, timeout=10):
    try:
        r = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
        return r.returncode, r.stdout, r.stderr[-300:]
    except (OSError, subprocess.TimeoutExpired) as e:
        return 127, '', type(e).__name__


def want_idx(entry, want):
    """a12-111 probeguard: the server row of the probed host `want` ({'host', 'port', 'proto'}) the owner left on - the probed port +
    protocol first, then the same protocol, then any row of the host -> index | None."""
    srv = entry.get('servers') or [] if isinstance(entry, dict) else []
    rows = [i for i, s in enumerate(srv) if isinstance(s, dict) and s.get('host') == want.get('host') and not s.get('away')
            and P.host_ok(entry, s)]
    for i in rows:
        if srv[i].get('port') == want.get('port') and srv[i].get('proto') == want.get('proto'):
            return i
    for i in rows:
        if srv[i].get('proto') == want.get('proto'):
            return i
    return rows[0] if rows else None


def lan_nets():
    """a12-97 SEC-02: the router's IPv4 networks right now (ov_ovpn.local_nets of `ip -j -4 addr show`; [] when unreadable): a pushed
    tunnel address inside one of them is rejected by openvpn (ov_ovpn.argv, --pull-filter reject)."""
    rc, out, _e = run(['ip', '-j', '-4', 'addr', 'show'], timeout=3)
    return O.local_nets(out) if rc == 0 else []


def _start_code(run_dir):
    """a12-73: a process that died before its management socket: `Options error` in its log = the binary cannot run this launch
    (VPN-OWN-167, the tunnel never starts it again), anything else = VPN-OWN-120."""
    try:
        with open(run_dir + '/out.log', 'rb') as f:
            text = f.read(N.LOG_MAX).decode('utf-8', 'replace')
    except OSError:
        text = ''
    if 'Options error' in text or 'openvpn: not found' in text:
        return C('OWN-OVPN-UNRUNNABLE')
    return C('OWN-OVPN-FATAL')


def launch_drift(entry, idx, dev, run_dir, argv, mgmt, nets=None):
    """a12-98 (stand -97 28.11: two -96 processes adopted after the upgrade ran without the new --pull-filter / --allow-compression): the
    launch the module would build NOW for this host (the same launch mode as the process: management or not; the router's networks of now)
    against the process's command line -> ov_ovpn.argv_drift ([] = the same launch; a spec that cannot be built = ['?spec'])."""
    sp = P.spec(entry, idx, dev, run_dir)
    if not sp:
        return ['?spec']
    sp['lan_nets'] = lan_nets() if nets is None else nets
    want, err = O.argv(sp, run_dir) if mgmt else N.argv(sp, run_dir)
    return ['?spec'] if err else O.argv_drift(want, argv)


class Proc:
    """One openvpn process = one host (O7). Owner of its management socket."""

    def __init__(self, entry, idx, dev, run_dir, secret, log=None):
        self.entry, self.idx, self.dev, self.run_dir, self.secret = entry, idx, dev, run_dir.rstrip('/'), secret
        self.server = entry['servers'][idx]
        self.p = self.s = None
        self.buf = b''
        self.sess = O.session(self.server['host'], self.server['port'])
        self.bytes, self.verdicts, self.events = {}, [], []
        self.log = log or (lambda code, fields: None)

    def start(self):
        sp = P.spec(self.entry, self.idx, self.dev, self.run_dir)
        if sp:
            sp['lan_nets'] = lan_nets()  # a12-97 SEC-02
        argv, err = O.argv(sp, self.run_dir) if sp else (None, {'code': C('OWN-OVPN-SPEC-BAD'), 'reason': 'spec'})
        if err:
            return err['code']
        os.makedirs(self.run_dir, mode=0o700, exist_ok=True)
        os.chmod(self.run_dir, 0o700)
        for f in P.files(self.entry, self.run_dir):
            if not isinstance(self.secret.get(f['blob']), str):
                return C('OWN-OVPN-SECRET-BAD')
            _write600(f['path'], self.secret[f['blob']])
        out = open(self.run_dir + '/out.log', 'w')
        self.p = subprocess.Popen(argv, stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
        out.close()
        t0 = time.monotonic()
        while not os.path.exists(self.run_dir + '/mgmt.sock'):
            if time.monotonic() - t0 > 5 or self.p.poll() is not None:
                return _start_code(self.run_dir)
            time.sleep(0.05)
        self.s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.s.connect(self.run_dir + '/mgmt.sock')
        for ln in O.boot_lines():
            self.send(ln)
        return None

    def send(self, line):
        try:
            self.s.sendall(line.encode('utf-8') + b'\n')
            return True
        except OSError:
            return False

    def _line(self, timeout):
        end = time.monotonic() + timeout
        while b'\n' not in self.buf:
            left = end - time.monotonic()
            if left <= 0 or self.s is None:
                return None
            r, _, _ = select.select([self.s], [], [], left)
            if not r:
                return None
            try:
                chunk = self.s.recv(4096)
            except OSError:
                chunk = b''
            if not chunk:
                self.s = None
                return None
            self.buf += chunk
        line, self.buf = self.buf.split(b'\n', 1)
        return line.decode('utf-8', 'replace')

    def pump(self, timeout, until=None):
        """Read events for up to `timeout` s; answer the password, stop on a process retry; -> the last verdict."""
        end, last = time.monotonic() + timeout, None
        while time.monotonic() < end:
            line = self._line(min(0.5, max(0.01, end - time.monotonic())))
            if line is None:
                if self.s is None:
                    break
                continue
            ev = O.parse(line)
            if ev['ev'] == 'bytes':
                self.bytes, info = O.bytes_track(self.bytes, int(time.monotonic()), ev)
                self.last_info = info
            if O.reached(ev):
                self.reached = True  # a12-82 (L9): the host answered - this attempt is a login of the account
            self.events.append(ev.get('state') or ev['ev'])
            self.sess, acts, verdict = O.session_step(self.sess, ev, time.monotonic())
            for a in acts:
                if a['do'] == 'auth':
                    lines, bad = O.auth_reply(self.secret.get('user'), self.secret.get('password'))
                    for x in lines or []:
                        self.send(x)
                    if bad:
                        self.verdicts.append({'code': bad, 'decide': True})
                elif a['do'] == 'stop':
                    self.sess = O.stopping(self.sess)
                    self.send('signal SIGTERM')
            if verdict:
                self.verdicts.append(verdict)
                last = verdict
                if until and until(verdict):
                    break
        return last

    def wait_connected(self, seconds=CONNECT_WAIT):
        """-> ('up', verdict) | ('auth', verdict) | ('down', verdict|None)."""
        v = self.pump(seconds, lambda x: x.get('decide') or x['code'] == C('OWN-OVPN-CONNECTED'))
        if v and v['code'] == C('OWN-OVPN-CONNECTED') and not v.get('mismatch'):
            return 'up', v
        if any(x.get('auth') for x in self.verdicts):
            return 'auth', next(x for x in self.verdicts if x.get('auth'))
        return 'down', v

    def poll_connected(self, seconds=POLL_WAIT):
        """Stage B part 2: a short look -> ('up'|'auth'|'down', verdict) once decided, ('pending', None) while the process
        lives and nothing is decided yet (the tick goes on; the Tunnel judges the plan's deadline)."""
        v = self.pump(seconds, lambda x: x.get('decide') or x['code'] == C('OWN-OVPN-CONNECTED'))
        if v and v['code'] == C('OWN-OVPN-CONNECTED') and not v.get('mismatch'):
            return 'up', v
        if any(x.get('auth') for x in self.verdicts):
            return 'auth', next(x for x in self.verdicts if x.get('auth'))
        if (v and v.get('decide')) or self.s is None or self.p is None or self.p.poll() is not None:
            return 'down', v
        return 'pending', None

    def stop(self):
        """stop_steps: signal SIGTERM via the socket (kill -TERM fallback), wait <= 3 s, SIGKILL after -> (exited, waited)."""
        if self.p is None:  # Nano 0b66bba1 X2: a failed start still leaves no socket and no 0600 key files
            if self.s:
                self.s.close()
                self.s = None
            shutil.rmtree(self.run_dir, ignore_errors=True)
            return True, 0
        self.sess = O.stopping(self.sess)
        t0 = time.monotonic()
        steps = O.stop_steps(self.p.pid)
        if self.p.poll() is None and not (self.s and self.send(steps[0]['line'])):
            run(steps[0]['fallback'])
        while time.monotonic() - t0 < steps[1]['seconds'] and self.p.poll() is None:
            self.pump(0.1)
        waited = round(time.monotonic() - t0, 2)
        exited = self.p.poll() is not None
        if not exited:
            self.p.kill()
            self.p.wait()
        if self.s:
            self.s.close()
            self.s = None
        shutil.rmtree(self.run_dir, ignore_errors=True)
        return exited, waited


def _counters(dev):
    """a12-73: the ovoN device counters {'ev': 'bytes', 'rx', 'tx'} (rx = what the server sent into the tunnel) or None."""
    out = {'ev': 'bytes'}
    for k in ('rx', 'tx'):
        try:
            with open('/sys/class/net/%s/statistics/%s_bytes' % (dev, k)) as f:
                out[k] = int(f.read().strip())
        except (OSError, ValueError):
            return None
    return out


class ProcNM:
    """a12-73: one openvpn process WITHOUT the management interface (GL 4.11 openvpn 2.6.12, ov_ovnm): the login from the 0600
    file <run dir>/auth, control by the pid (SIGTERM -> wait <= 3 s -> SIGKILL), the state from the process log
    (<run dir>/out.log, read from the last offset, never blocking), the liveness from the ovoN counters. Every look returns
    at once: a start never waits for anything (the tick goes on, the next ticks poll)."""

    def __init__(self, entry, idx, dev, run_dir, secret, log=None):
        self.entry, self.idx, self.dev, self.run_dir, self.secret = entry, idx, dev, run_dir.rstrip('/'), secret
        self.server = entry['servers'][idx]
        self.p = None
        self.off, self.part = 0, b''
        self.sess = N.session(self.server['host'], self.server['port'])
        self.bytes, self.verdicts, self.events = {}, [], []
        self.log = log or (lambda code, fields: None)

    def start(self):
        sp = P.spec(self.entry, self.idx, self.dev, self.run_dir)
        if sp:
            sp['lan_nets'] = lan_nets()  # a12-97 SEC-02
        argv, err = N.argv(sp, self.run_dir) if sp else (None, {'code': C('OWN-OVPN-SPEC-BAD'), 'reason': 'spec'})
        if err:
            return err['code']
        text, bad = N.auth_text(self.secret.get('user'), self.secret.get('password'))
        if bad:
            return bad
        os.makedirs(self.run_dir, mode=0o700, exist_ok=True)
        os.chmod(self.run_dir, 0o700)
        for f in P.files(self.entry, self.run_dir):
            if not isinstance(self.secret.get(f['blob']), str):
                return C('OWN-OVPN-SECRET-BAD')
            _write600(f['path'], self.secret[f['blob']])
        _write600(self.run_dir + '/auth', text)
        out = open(self.run_dir + '/out.log', 'w')
        try:
            self.p = subprocess.Popen(argv, stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
        finally:
            out.close()
        return None

    def alive(self):
        return self.p is not None and self.p.poll() is None

    def dead(self):
        return not self.alive()

    def _lines(self):
        try:
            with open(self.run_dir + '/out.log', 'rb') as f:
                f.seek(self.off)
                data = f.read(N.LOG_MAX)
        except OSError:
            return []
        self.off += len(data)
        data = self.part + data
        parts = data.split(b'\n')
        self.part = parts.pop()[-N.LINE_MAX:]
        return [x.decode('utf-8', 'replace') for x in parts]

    def pump(self, timeout=0, until=None):
        """One look (never waits): the new log lines -> verdicts; the process gone -> its verdict; the ovoN counters ->
        bytes_track. -> the first deciding verdict of this look (CONNECTED or 'decide'), else the last one."""
        first, last = None, None
        dead = self.dead()  # before the read: every line of a process that exited is in the file now
        lines = self._lines()
        if dead:
            lines += self._lines()  # the last words of an exited process (more than one LOG_MAX look)
            if self.part:
                lines.append(self.part.decode('utf-8', 'replace'))
                self.part = b''
        for ln in lines:
            if N.reached(ln):
                self.reached = True  # a12-82 (L9): the host answered - this attempt is a login of the account
            self.sess, v = N.line(self.sess, ln)
            if v:
                self.verdicts.append(v)
                last = v
                if first is None and (v.get('decide') or v['code'] == C('OWN-OVPN-CONNECTED')):
                    first = v
        if dead and self.sess['phase'] != 'exited':
            self.sess, v = N.gone(self.sess)
            if v:
                self.verdicts.append(v)
                last = v
                first = first or v
        ev = _counters(self.dev)
        if ev is not None:
            self.bytes, self.last_info = O.bytes_track(self.bytes, int(time.monotonic()), ev)
        return first or last

    def poll_connected(self, seconds=0):
        v = self.pump()
        if v and v['code'] == C('OWN-OVPN-CONNECTED'):
            if not v.get('mismatch'):
                return 'up', v
            self.stop_signal()  # R25: the process reached another server than the module asked for
            return 'down', dict(v, decide=True, code=C('OWN-OVPN-TLS-ERROR'))
        if any(x.get('auth') for x in self.verdicts):
            return 'auth', next(x for x in self.verdicts if x.get('auth'))
        if (v and v.get('decide')) or self.dead():
            return 'down', v
        return 'pending', None

    def wait_connected(self, seconds=CONNECT_WAIT):
        """Lab / tools only (the controller uses poll_connected): looks every 0.2 s up to `seconds`."""
        end = time.monotonic() + seconds
        while True:
            state, v = self.poll_connected()
            if state != 'pending' or time.monotonic() >= end:
                return ('down', v) if state == 'pending' else (state, v)
            time.sleep(0.2)

    def stop_signal(self):
        self.sess = N.stopping(self.sess)
        if self.alive():
            try:
                os.kill(self.p.pid, signal.SIGTERM)
            except OSError:
                pass

    def stop(self):
        """SIGTERM (EEN is sent by openvpn itself), wait <= 3 s, SIGKILL after; the run dir (auth file, keys) goes -> (exited, waited)."""
        if self.p is None:
            shutil.rmtree(self.run_dir, ignore_errors=True)
            return True, 0
        t0 = time.monotonic()
        self.stop_signal()
        steps = O.stop_steps(self.p.pid)
        while time.monotonic() - t0 < steps[1]['seconds'] and self.p.poll() is None:
            time.sleep(0.05)
        waited = round(time.monotonic() - t0, 2)
        exited = self.p.poll() is not None
        if not exited:
            self.p.kill()
            self.p.wait()
        shutil.rmtree(self.run_dir, ignore_errors=True)
        return exited, waited


def caps(run, run_dir):
    """a12-73: the launch of this openvpn binary -> {'launch': 'mgmt'|'nomgmt'|None, 'mgmt', 'run', 'why', 'version'}.
    run(argv) -> (rc, out) (the caller's command runner, out = stdout + stderr). Nothing starts: both probes end at `--version`."""
    rc, out = run(N.caps_probe_argv())
    c = N.caps_of(rc, out)
    launch, why = None, c['why']
    if c['run']:
        # a management build whose full launch is refused still gets the launch without management (it needs fewer options)
        for mode in (['mgmt', 'nomgmt'] if c['mgmt'] else ['nomgmt']):
            a = N.probe_argv(mode, run_dir)
            rc2, out2 = run(a) if a else (1, '')
            ok, why2 = N.run_check(rc2, out2)
            if ok:
                launch = mode
                c['version'] = c['version'] or N.version_of(out2)  # a build without management names it only here
                break
            why = why2
        if launch is None:
            c['run'], c['why'] = False, why
    c['launch'] = launch
    return c


class _Pid:
    """a12-82 (A81-13): the handle of an ADOPTED process (a child of an earlier daemon, now a child of init) with the part of the Popen
    interface Proc / ProcNM use: pid, poll() (None while alive and still ours), kill(), wait()."""

    def __init__(self, pid, run_dir):
        self.pid, self.mark = pid, (run_dir.rstrip('/') + '/pid').encode()

    def poll(self):
        return None if _ours_alive(self.pid, self.mark) else 0

    def kill(self):
        try:
            os.kill(self.pid, signal.SIGKILL)
        except OSError:
            pass

    def wait(self, timeout=3.0):
        t0 = time.monotonic()
        while self.poll() is None and time.monotonic() - t0 < timeout:
            time.sleep(0.05)
        return self.poll()


def _ours_alive(pid, mark):
    """pid lives (not a zombie) and its cmdline is openvpn with `--writepid <run dir>/pid` (a recycled pid is never ours)."""
    try:
        with open('/proc/%d/stat' % pid) as f:
            if f.read().split(') ')[-1][:1] == 'Z':
                return False
        with open('/proc/%d/cmdline' % pid, 'rb') as f:
            cmd = f.read()
    except OSError:
        return False
    return b'openvpn' in cmd and mark in cmd.split(b'\0')


def live_runs(run_base):
    """a12-82 (A81-13): {run dir name: pid} of the openvpn processes of an earlier run that still live and are ours (pid file +
    cmdline `--writepid <that dir>/pid`) - the candidates of adoption; sweep(keep=...) leaves them running."""
    out = {}
    try:
        names = sorted(os.listdir(run_base))
    except OSError:
        return out
    for name in names:
        d = os.path.join(run_base, name)
        try:
            with open(os.path.join(d, 'pid')) as f:
                pid = int(f.read().split()[0])
        except (OSError, ValueError, IndexError):
            continue
        if pid > 1 and _ours_alive(pid, (d + '/pid').encode()):
            out[name] = pid
    return out


def sweep(run_base, wait=3.0, keep=None, only=None):
    """Nano 5199b7f6 X1: stop every openvpn process left in `run_base` by an earlier run of the module (the daemon was
    SIGKILLed / respawned - the children outlive it - or a one-shot `restore` ran in a fresh process): each run
    directory holds the process's own pid file; a pid whose /proc cmdline is not openvpn is never signalled. The run
    directories (0600 key files) are removed. -> [pid...] stopped."""
    out = []
    try:
        names = sorted(os.listdir(run_base))
    except OSError:
        return out
    for name in names:
        d = os.path.join(run_base, name)
        if not os.path.isdir(d) or (keep and name in keep) or (only is not None and name not in only):
            continue  # a12-82: keep = the processes adopted at the daemon start; only = stop just these run dirs
        try:
            with open(os.path.join(d, 'pid')) as f:  # Codex 22.11 L4: every file closed at once
                pid = int(f.read().split()[0])
            with open('/proc/%d/cmdline' % pid, 'rb') as f:
                cmd = f.read()
        except (OSError, ValueError, IndexError):
            pid, cmd = None, b''
        # Nano 404c3e26 X2: ours only - a recycled pid of GL's own ovpnclient (or anything else) never matches the
        # `--writepid <this run dir>/pid` of our argv
        if pid and pid > 1 and b'openvpn' in cmd and (d + '/pid').encode() in cmd.split(b'\0'):
            try:
                os.kill(pid, 15)
                t0 = time.monotonic()
                while time.monotonic() - t0 < wait and os.path.exists('/proc/%d' % pid):
                    try:
                        with open('/proc/%d/stat' % pid) as f:
                            zombie = f.read().split(') ')[-1][:1] == 'Z'
                        if zombie:
                            break
                    except OSError:
                        break
                    time.sleep(0.05)
                if os.path.exists('/proc/%d' % pid):
                    os.kill(pid, 9)
            except OSError:
                pass
            out.append(pid)
        shutil.rmtree(d, ignore_errors=True)
    return out


def loose_rp(dev):
    try:
        with open('/proc/sys/net/ipv4/conf/%s/rp_filter' % dev, 'w') as f:
            f.write('2')
        return True
    except OSError:
        return False


def ended_code(verdicts):
    """a12-94: the first deciding verdict after the last CONNECTED of a process's verdicts -> its code | None (Lua twin: ended_code)."""
    ex = None
    for v in verdicts if isinstance(verdicts, list) else []:
        if not isinstance(v, dict):
            continue
        if v.get('code') == C('OWN-OVPN-CONNECTED'):
            ex = None
        elif v.get('decide') and ex is None and isinstance(v.get('code'), str):
            ex = v['code']
    return ex


class RealIO:
    """The real I/O of the Tunnel: openvpn processes (Proc), argv commands, ping probes, rp_filter."""

    def __init__(self, secret, log=None, wan_up=None, launch='mgmt'):
        self.secret, self.log = secret, log
        self._wan = wan_up
        self.launch = launch  # a12-73: 'mgmt' (management socket) | 'nomgmt' (ProcNM, like GL)

    def start(self, entry, idx, dev, run_dir):
        # a12-104 (stand -103 restart82 r2: the first start of ovo2 after the enable connected, then `ip rule add priority 5102 oif ovo2 ...`
        # failed «File exists» -> VPN-OWN-120 why=cmd, VPN-OWN-244 why=dead, a login spent and the unclean pause): the probe rule / table of
        # this device were left by a process that ended without the module (the -102 crash loop and the watchdog's restore killed it; a
        # rule naming an interface outlives the interface). The device is free (mbb_dev: none of our running processes uses it), so its
        # leftover probe rule and table go first, blind (rc ignored: nothing there is the normal case). Not in FakeIO: the shared traces stay.
        pr = P.probe_steps(dev)
        for a in pr['del'] if pr else []:
            run(a, timeout=5)
        proc = (ProcNM if self.launch == 'nomgmt' else Proc)(entry, idx, dev, run_dir, self.secret, self.log)
        try:
            return proc, proc.start()
        except FileNotFoundError as e:  # a12-73: no openvpn binary at all = it cannot run (a missing run dir is FATAL as before)
            return proc, C('OWN-OVPN-UNRUNNABLE') if e.filename in (None, 'openvpn') else C('OWN-OVPN-FATAL')
        except OSError:  # Nano 0b66bba1 X2: Popen / mgmt.sock race / makedirs -> on_fail runs, nothing leaks
            return proc, C('OWN-OVPN-FATAL')

    def dead(self, proc):
        """Nano 0b66bba1 X1: the process exited or its management socket closed (EOF)."""
        if isinstance(proc, ProcNM):
            return proc.dead()
        return proc.p is None or proc.p.poll() is not None or proc.s is None

    def wait(self, proc, seconds):
        return proc.wait_connected(seconds)

    def poll(self, proc, seconds):
        return proc.poll_connected(seconds)

    def rp(self, dev):
        return loose_rp(dev)

    def cmd(self, argv):
        return run(argv)[0] == 0

    def probe(self, dev, target, tries):
        argv = P.probe_argv(dev, target)
        return argv is not None and any(run(argv)[0] == 0 for _ in range(tries))

    def spawned(self, proc):
        """Nano X2: a process was really started (its login counts)."""
        return proc is not None and proc.p is not None

    def reached(self, proc):
        """a12-82 (Fable -81 L9): the attempt reached the provider - the host answered (management: the state AUTH / GET_CONFIG /
        ASSIGN_IP / CONNECTED or a refusal; without management: `TLS: Initial packet from`, `Peer Connection Initiated`, AUTH_FAILED,
        `Initialization Sequence Completed` in its log)."""
        return bool(getattr(proc, 'reached', False))

    def refused(self, proc):
        """a12-80: the running session was refused (AUTH_FAILED after CONNECTED) - True once per process."""
        if getattr(proc, 'judged', False) or not any(v.get('auth') for v in proc.verdicts):
            return False
        proc.judged = True
        return True

    def ended(self, proc):
        """a12-94 (stand -93 27.11: ovo1 died 67 s after its adoption, the reason went with its run dir): the code of the verdict
        that ended the process's session by its own log - the first deciding verdict after its last CONNECTED (VPN-OWN-116
        ping-restart, VPN-OWN-115 the server closed it, VPN-OWN-114 TLS / silence, VPN-OWN-110 refused, VPN-OWN-120 gone without a
        reason line = a signal or a crash) - or None. A process without management gets one last look first (never waits)."""
        if isinstance(proc, ProcNM):
            try:
                proc.pump(0)
            except Exception:  # noqa: BLE001 - a diagnostic look never breaks the reap
                pass
        return ended_code(getattr(proc, 'verdicts', None))

    def stop(self, proc):
        return proc.stop()

    def last_words(self, proc):
        """a12-111 lanespare: [exit code | None (unknown: an adopted process), the end of its log (<= ov_ovpn.EXIT_TAIL_BYTES, from a line
        start)] of a process that ended by itself, read while its RAM run dir still exists - or None (no log)."""
        p = getattr(proc, 'p', None)
        rc = p.poll() if isinstance(p, subprocess.Popen) else None
        try:
            with open(proc.run_dir + '/out.log', 'rb') as f:
                f.seek(0, os.SEEK_END)
                size = f.tell()
                f.seek(max(0, size - O.EXIT_TAIL_BYTES))
                data = f.read(O.EXIT_TAIL_BYTES)
        except (OSError, AttributeError):
            return None
        if size > O.EXIT_TAIL_BYTES:
            data = data[data.find(b'\n') + 1:] if b'\n' in data else b''
        return [rc, data.decode('utf-8', 'replace')]

    def tick(self, proc, seconds):
        proc.pump(0 if isinstance(proc, ProcNM) else seconds)  # a12-73: one look, the tick never waits for a log line
        return getattr(proc, 'last_info', None)

    def wan_up(self):
        return None if self._wan is None else bool(self._wan())

    def adopt(self, entry, dev, run_dir):
        """a12-82 (owner rule 3, A81-13): take over the live process of an earlier daemon in `run_dir` -> (proc, idx, None) or
        (None, None, why). Ours only: the pid file names a live openvpn whose cmdline carries `--writepid <run_dir>/pid`, `--dev <dev>`
        and `--remote` of a server of this tunnel (ov_ovprof.adopt_match); its device exists; a management process answers on its
        socket (no history, no `hold release`: a held process is an attempt that is over)."""
        try:
            with open(run_dir + '/pid') as f:
                pid = int(f.read().split()[0])
            with open('/proc/%d/cmdline' % pid, 'rb') as f:
                argv = [x.decode('utf-8', 'replace') for x in f.read().split(b'\0') if x]
        except (OSError, ValueError, IndexError):
            return None, None, 'foreign'
        if pid <= 1 or not _ours_alive(pid, (run_dir.rstrip('/') + '/pid').encode()):
            return None, None, 'foreign'
        idx, why = P.adopt_match(entry, dev, run_dir, argv)
        if why == 'host':  # a12-108: a host the walk may no longer take - adopted, the normal change moves it (P.adopt_keep)
            run, idx = P.adopt_keep(entry, argv)
            entry, why = (run, None) if run is not None else (entry, 'host')
        if why is not None:
            return None, None, why
        if not os.path.isdir('/sys/class/net/' + dev):
            return None, None, 'dev'
        mgmt = '--management' in argv
        proc = (Proc if mgmt else ProcNM)(entry, idx, dev, run_dir, self.secret, self.log)  # proc.entry = the entry to run with
        proc.p, proc.reached = _Pid(pid, run_dir), True
        proc.drift = launch_drift(entry, idx, dev, run_dir, argv, mgmt)  # a12-98: the flags an older version started it without
        proc.sess['phase'] = 'up'
        if mgmt:
            proc.sess['holds'] = 1  # the start hold is behind it: a later HOLD = the attempt is over
            try:
                proc.s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                proc.s.settimeout(2)
                proc.s.connect(run_dir + '/mgmt.sock')
                proc.s.settimeout(None)
            except OSError:
                proc.s = None
                return None, None, 'mgmt'
            for ln in O.adopt_lines():
                proc.send(ln)
        else:
            try:
                proc.off = os.path.getsize(run_dir + '/out.log')  # only what it writes from now on
            except OSError:
                proc.off = 0
        return proc, idx, None

    def sweep_one(self, run_dir):
        """a12-82: stop the process of one run dir that could not be adopted (ours only, like sweep)."""
        base, name = os.path.split(run_dir.rstrip('/'))
        return sweep(base, only=[name])


class Tunnel:
    """One OpenVPN tunnel of the model (kind 'ovpn'): its channel table, the AUTH/soft policy state, the processes.
    Every effect goes through `io` (RealIO by default) - the same logic as lua/ov_ovrun.lua (shared cases g3)."""

    def __init__(self, entry, table, secret, run_base, probe_target, log=None, io=None, cfg=None, wan_up=None,
                 launch='mgmt'):
        self.entry, self.table, self.run_base = entry, table, run_base.rstrip('/')
        self.target, self.cfg = probe_target, cfg
        self.io = io or RealIO(secret, log, wan_up, launch)
        # a12-73: bad = {'code': VPN-OWN-167, 'why'} once the binary refused the launch (never started again); errs = [n, until] the
        # backoff of start failures in a row (ov_ovnm.BACKOFF), so a broken OpenVPN never costs the tick a start per second
        self.bad, self.errs = None, [0, None]
        self.st, self.procs, self.dev, self.idx, self.fails = {}, {}, None, None, 0
        self.hosts = {}
        self.job, self.gen = None, 0  # stage B part 2: the running asynchronous plan + its generation number
        # a12-82: said = the last wait said (once per wait); dead_at = when check() first judged the carrying process dead (its end is
        # unclean, measured from then); blamed = the process whose host was already held for its death (never twice); again = the index
        # to restart after a WAN outage (the host did not fail: the same host again, no hold)
        self.said, self.dead_at, self.blamed, self.again = None, None, None, None
        self.ep = None  # a12-83 R82-06: the start of this member's current failure episode (ov_ctl walk_ep, set by the daemon)
        self.att = None  # a12-84: [episode, n] - the number of the host attempts of this member in its current failure episode (VPN-OWN-290)
        self.sil = None  # a13-148: [episode, {host: True}] - the hosts whose login failed by the network in that episode (ovpn_silent)
        self.ok_at, self.ext = None, {}  # a12-98 O-1: the last alive verdict of the carrier; {host: time of its last external-death retry}
        self.stale = None  # a12-98: the launch drift of an ADOPTED process (ov_ovpn.argv_drift) until the daemon restarted it once
        # a12-108 (stand -106 restart82: ovo3 adopted, 15 s later VPN-OWN-244 why=dead without a reason): adopted = [dev, when] of the
        # adopted carrier; dead_by = the code of the verdict that judged the carrier dead (VPN-OWN-125 probes, 121 tx without rx, 120 gone)
        self.adopted, self.dead_by = None, None
        self.gone = False  # a13-157: the carrier's PROCESS ended by itself (whatever verdict came first): its device is not there any more
        self.words = None  # a12-111 lanespare: the process whose last words were written (once per process)
        # a12-98 X2: the external-death retry - 'pending' until _reap marks the unclean end, then that mark (exempt for ONE start)
        self.ext_free = None
        # a12-111 (BACKLOG-110 item 28): the account's session limit, set by the daemon before each step: {'max': sessions the provider
        # allows (None = no limit known), 'open': sessions the OTHER members of the same account hold or open now}
        self.acct = None
        self.log = log or (lambda code, fields: None)

    def _failed(self, code, now, res, verdict=None):
        """a12-73: a start that failed not by the server: VPN-OWN-167 = the binary refuses the launch (logged once, never started
        again: the pair must not pretend an OpenVPN member exists); anything else backs the tunnel off ov_ovnm.BACKOFF."""
        if code == C('OWN-OVPN-UNRUNNABLE'):
            self.bad = {'code': code, 'why': (verdict or {}).get('why') or 'options'}
            res['unrunnable'] = True
            return
        n = self.errs[0] + 1
        self.errs = [n, now + N.backoff_wait(n)]
        res['retry_at'], res['backoff'] = self.errs[1], n

    def _soft(self, host, now, res, wan=Ellipsis):
        wan = self.io.wan_up() if wan is Ellipsis else wan
        self.st, pol = O.soft_failed(self.st, host, now, self.cfg, {'wan_up': wan})
        res['hold'] = pol

    def _say_wait(self, code, at, now, idx=None):
        """a12-82: a login that must wait for the account's gap / unclean pause says so ONCE per wait (code + retry_in + rule)."""
        if code not in WAIT_CODES or not isinstance(at, (int, float)):
            return
        key = (code, at)
        if self.said == key:
            return
        self.said = key
        f = {'retry_in': int(at - now), 'rule': WAIT_CODES[code]}
        if idx is not None:
            f['idx'] = idx
        self.log(code, f)

    def _unclean(self, t, why, now, dev=None, ex=None, more=None):
        """a12-82 (owner rule 2): a session ended uncleanly at t - every new login of the ACCOUNT waits ov_ovpn.unclean_wait() after it.
        a12-94: ex = the code that ended a dead carrier by its own log (RealIO.ended) - `exit` in the line."""
        self.st = O.unclean_end(self.st, t)
        up = O.unclean_wait(self.cfg)
        if up > 0:
            f = {'why': why, 'retry_in': max(0, int(t + up - now))}
            if dev is not None:
                f['dev'] = dev
            if ex is not None:
                f['exit'] = ex
            f.update(more or {})
            self.log(C('OWN-OVPN-UNCLEAN'), f)

    def _closed(self, now, waited=None):
        """a12-111 sessgap (owner 01.12): an OpenVPN process of this tunnel exited - clean or killed (io.stop: `waited` = the seconds the stop
        waited for it, so the exit is now + waited) - the anchor of the account's session_gap (ov_ovpn.session_end; RAM only)."""
        if not isinstance(now, (int, float)) or isinstance(now, bool):
            return
        w = waited if isinstance(waited, (int, float)) and not isinstance(waited, bool) and 0 <= waited <= STOP_MAX else 0
        self.st = O.session_end(self.st, now + w)

    def connect(self, idx, now=None, probed=False):
        """Run the make-before-break plan to server `idx` (first start when no process), waiting for CONNECTED inside
        this call (lab / tools; the controller uses begin + poll). -> result dict. probed: see may_host (Fable stage 6 M-1)."""
        return self._open(idx, now, 'sync', probed)

    def begin(self, idx, now=None, probed=False):
        """Stage B part 2: the same plan WITHOUT waiting for CONNECTED: the process is started and the call returns
        {'ok': None, 'pending': True, 'gen'}; poll() of the next ticks finishes the plan (lesson A-5, like WG). A plan
        that fails before the wait (held host, start error) returns its final result at once. Busy -> the running job."""
        if self.job is not None:
            return {'ok': None, 'pending': True, 'busy': True, 'gen': self.job['gen'], 'idx': self.job['idx'],
                    'dev': self.job['dev']}
        return self._open(idx, now, 'begin', probed)

    def poll(self, now=None):
        """One non-blocking look at the running job (<= POLL_WAIT s): None = no job, {'pending': True, 'gen'} = still
        connecting, otherwise the final result of the plan (with 'gen'). No CONNECTED within the plan's wait = 'down'
        (the TLS/silence failure: the soft host hold)."""
        if self.job is None:
            return None
        now = time.time() if now is None else now
        return self._run(self.job, now, 'poll')

    def _open(self, idx, now, mode, probed=False):
        now = time.time() if now is None else now
        if self.bad is not None:
            return {'ok': False, 'code': self.bad['code'], 'idx': idx, 'unrunnable': True}
        if self.errs[1] is not None and now < self.errs[1]:
            return {'ok': False, 'code': C('OWN-OVPN-FATAL'), 'retry_at': self.errs[1], 'idx': idx, 'backoff': self.errs[0]}
        self._reap(now)  # a12-82: a carrier judged dead ends first (unclean) - its end is a fact for the gap / pause below
        host = self.entry['servers'][idx]['host']
        evs = []
        # a12-88 (stand -86 2584-2603): the member's failure episode too, like the pick (ov_ovprof.pick) - a host held by an EARLIER episode is
        # tried once in this one; without it the pick offered the host and the start refused it (VPN-OWN-127) on every tick
        f = {'ev': evs, 'single': P.single_host(self.entry)}
        if self.ep is not None:
            f['ep'] = self.ep
        if probed or getattr(self, 'testing', False) is True:
            # Fable stage 6 M-1: the same check as may_host / the pick - a login on a probe answer after the host's failure (switch(want))
            # or the continuous test skips the host's own soft hold; before, may_host said yes and _open refused (VPN-OWN-127, no login)
            f['testing'] = True
        xu = self.ext_free if isinstance(self.ext_free, (int, float)) and idx == self.again else None
        if xu is not None:
            f['ext_unclean'], f['ext_host'] = xu, host  # a12-98 X2
        if isinstance(self.acct, dict):  # a12-111: a member without a process opens a NEW session of the account (a host change does not)
            f.update(acct_max=self.acct.get('max'), acct_open=self.acct.get('open'), acct_new=self.dev is None,
                     acct_slot=self.acct.get('slot'))  # a12-111 onesession: the session plan's word (False = stay down, VPN-OWN-583)
        ok, code, at = O.may_try(self.st, host, now, self.cfg, f)
        for e in evs:  # a12-73: an override / a switched-off rule of ov_stops, logged once with its rule
            self.log(e['code'], {k: v for k, v in e.items() if k != 'code'})
        if not ok:
            self._say_wait(code, at, now, idx)
            return {'ok': False, 'code': code, 'retry_at': at, 'idx': idx, 'wait': code in WAIT_CODES}
        if self.io.wan_up() is False:
            # a12-82 (owner rule 4, Fable -81 L5 / R5): ONE launcher of logins and no start without the WAN - nothing is spawned, nothing
            # counted, nobody held; the member starts as soon as the WAN is back and the gap allows
            return {'ok': False, 'code': C('OWN-WAN-DOWN'), 'idx': idx, 'wan_down': True}
        new_dev = P.mbb_dev(self.entry, self.procs)
        plan = P.switch_plan(self.entry, self.dev, idx, new_dev, self.table, self.run_base)
        if plan is None:
            return {'ok': False, 'code': C('OWN-OVPN-SPEC-BAD'), 'idx': idx}
        self.gen += 1
        job = {'plan': plan, 'i': 0, 'proc': None, 'host': host, 'idx': idx, 'dev': new_dev, 'gen': self.gen,
               'until': None, 't0': now, 'res': {'ok': False, 'idx': idx, 'dev': new_dev}, 'ext_u': xu}
        return self._run(job, now, mode)

    def _run(self, job, now, mode):
        """Walk the plan from job['i']; mode 'sync' waits in the 'wait' step, 'begin' parks there, 'poll' looks."""
        plan, idx, host, new_dev, res = job['plan'], job['idx'], job['host'], job['dev'], job['res']
        steps = plan['steps']
        while job['i'] < len(steps):
            step = steps[job['i']]
            d = step['do']
            if d == 'start':
                # a12-82: the account's gap / unclean pause once more right before the spawn: the old process of this plan was stopped just
                # now (break-before-make) and its end may have been unclean (SIGKILL) - the new login then waits, the plan ends here
                lok, lcode, lat = O.may_login(self.st, now, self.cfg, {'ext_unclean': job.get('ext_u')})  # a12-98 X2
                if not lok:
                    res.update(code=lcode, retry_at=lat, wait=True)
                    self._say_wait(lcode, lat, now, idx)
                    if lcode == C('OWN-OVPN-SESSION-GAP') and self.dev is None:
                        # a12-111 sessgap: the plan's break-before-make stop just closed the carrier - after the wait the SAME target
                        # host starts (switch / restart take `again` first), never a fresh pick from the top of the list
                        res['sgap'] = True
                    break
                self.st = O.started(self.st, now, self.cfg)
                self.ext_free = None  # a12-98 X2: the exemption is spent (one start)
                job['try'] = True  # a12-84: from here on the plan is an attempt of this host (VPN-OWN-290)
                job['proc'], err = self.io.start(self.entry, idx, new_dev, step['run_dir'])
                if job['proc'] is not None:  # lesson 9: only a process that really exists is tracked (and stopped)
                    self.procs[new_dev] = job['proc']
                    self.hosts[new_dev] = host
                if err:
                    if not self.io.spawned(job['proc']):
                        self.st = O.unstarted(self.st, now)
                    res['code'] = err
                    job['start_err'] = True
                    self._failed(err, now, res)
                    # a12-96 (review O1-02): the host was tried in this episode (like cmd_failed, A95-01) - never the first untried one forever.
                    # a12-97 (critic A-07): a LOCAL error (no space, no fork, the binary refused) - tried without a soft hold (not the host's fault)
                    self.st = O.start_failed(self.st, host, now)
                    break
            elif d == 'wait':
                if mode == 'begin':
                    job['until'] = now + step['seconds']
                    self.job = job
                    return {'ok': None, 'pending': True, 'gen': job['gen'], 'idx': idx, 'dev': new_dev}
                if mode == 'poll':
                    state, v = self.io.poll(job['proc'], POLL_WAIT)
                    if state == 'pending':
                        if now < job['until']:
                            return {'ok': None, 'pending': True, 'gen': job['gen'], 'idx': idx, 'dev': new_dev}
                        state = 'down'  # no CONNECTED within the plan's wait: like the silence of a blocking wait
                else:
                    state, v = self.io.wait(job['proc'], step['seconds'])
                res['verdict'] = v
                if state == 'auth':
                    self.st, pol = O.auth_failed(self.st, host, now, self.cfg, {'t0': job['t0']})
                    res.update(code=pol['code'], policy=pol, auth=True)
                    if (v or {}).get('session_limit') is True or any(isinstance(x, dict) and x.get('session_limit') is True
                                                                       for x in getattr(job.get('proc'), 'verdicts', None) or []):  # Nano X2
                        res['session_limit'] = True  # a12-111 (c): the account's connection limit (VPN-OWN-569)
                    if pol.get('linger'):
                        res['linger'] = True  # a12-103: the old session of our killed process - the same host again (below)
                    break
                if state != 'up':
                    res['code'] = (v or {}).get('code') or C('OWN-OVPN-TLS-ERROR')
                    wan = self.io.wan_up()
                    if res['code'] == C('OWN-OVPN-UNRUNNABLE'):
                        self._failed(res['code'], now, res, v)  # the binary refused the launch: not the host's fault, no host hold
                    else:
                        self._soft(host, now, res, wan)
                    if wan is False or not self.io.reached(job['proc']):
                        # a12-82 (Fable -81 L9 / L5): the host never answered (or the WAN went down) - no login reached the provider:
                        # it leaves the pace (6 per 10 min); the gap still counts from this start
                        self.st = O.unreached(self.st, job['t0'])
                        res['unreached'] = True
                    break
                job['up'] = True  # a12-82: a session exists at the provider from here on (its stop without a working tunnel is unclean)
                self.io.rp(new_dev)
            elif d == 'cmds':
                failed = next((a for a in step['argv'] if not any(self.io.cmd(a) for _ in range(CMD_TRIES))), None)
                if failed is not None:
                    res['code'] = C('OWN-OVPN-FATAL')
                    res['cmd_failed'] = failed
                    # a12-95 (Fable A95-01): the host was tried (CONNECTED, then our route / rule command failed) - its soft record makes
                    # it «tried» in this episode; without it the walk took the same host again and again behind the unclean pause
                    self._soft(host, now, res)
                    break
            elif d == 'probe':
                if not self.io.probe(new_dev, self.target, PROBE_TRIES):
                    res['code'] = C('OWN-OVPN-PROBE-FAIL')
                    self._soft(host, now, res)
                    break
                self.st = O.connected(self.st, host)
            elif d == 'active':
                self.dev, self.idx, res['ok'] = new_dev, idx, True
                self.errs = [0, None]
                self.fails = 0  # a13-153: the misses of the host before it - one lost answer of the new one was called its death
                self.ok_at = now  # a12-98 O-1: the probe of the plan answered
                self.dead_at = self.again = self.said = self.ext_free = self.dead_by = self.adopted = None  # a12-82: a new live carrier; a12-98 X2; a12-108
                self.gone = False
                res['code'] = plan['code']
            elif d == 'stop':
                old = self.procs.pop(step['dev'], None)
                if old is not None:
                    exited, waited = self.io.stop(old)
                    self.st, kc = O.stop_result(self.hosts.pop(step['dev'], ''), True, exited, waited, self.st, now,
                                                self.cfg)
                    self._closed(now, waited)  # a12-111 sessgap: the old session's exit
                    res['old_stop'] = {'exited': exited, 'waited': waited, 'code': kc}
                    if kc:  # a12-82 (owner rule 2): SIGKILL = the exit notification may never have left - an unclean end
                        self._unclean(now, 'kill', now, step['dev'])
                if step['dev'] == self.dev:  # a12-73 break-before-make: the carrying process is gone from here on
                    self.dev = None
            job['i'] += 1
        self.job = None
        if not res['ok'] and not res.get('wait') and job['proc'] is not None:
            self.again = None  # a12-82: the restart of the same host after the WAN came back was tried - the normal walk from here
        if res.get('linger') or res.get('sgap'):
            self.again = idx  # a12-103: the one retry of the same host (under the login gap and the pace: may_try in _open); a12-111 sessgap
        if not res['ok'] and self.dev is None:  # Fable FR73 #2: no carrying process left - never keep a stale index
            self.idx = None
        if not res['ok']:
            for step in plan['on_fail']:
                if step['do'] == 'stop' and step['dev'] in self.procs:
                    self.hosts.pop(step['dev'], None)
                    exited, waited = self.io.stop(self.procs.pop(step['dev']))
                    self._closed(now, waited)  # a12-111 sessgap: the failed attempt's process exited too
                    killed = O.stop_result('', True, exited, waited, {}, None, self.cfg)[1] is not None
                    if killed or job.get('up'):
                        # a12-82: a session the provider holds (CONNECTED, the tunnel did not work) or a SIGKILL - an unclean end
                        self._unclean(now, 'kill' if killed else 'dead', now, step['dev'])
                elif step['do'] == 'cmds':
                    for a in step['argv']:
                        self.io.cmd(a)
        fields = {'idx': idx, 'dev': new_dev, 'ok': res['ok']}
        if res.get('unrunnable'):
            fields['why'] = self.bad['why']
        elif res.get('backoff'):
            fields['retry_in'] = int(res['retry_at'] - now)
        if not res.get('wait'):  # a12-82: a login that waits was said once by _say_wait
            self.log(res.get('code'), fields)
        if job.get('try'):
            self._attempt(job, res)
        if mode != 'sync':
            res['gen'] = job['gen']
        return res

    def _attempt(self, job, res):
        """a12-84 (stand -83 BATCH1 finding 3): ONE journal line per OpenVPN host attempt - tunnel, the host's module id, ip:port/proto,
        the attempt number in this member's current failure episode (Tunnel.ep; a new episode counts from 1 again), the result and why it
        failed: the owner's golden rule «every host once per failure episode» (R82-06) is then provable from the journal, like the
        WireGuard server walk. Only a plan that reached the start of a process is an attempt (a held host, a login wait, no WAN are not)."""
        if self.att is None or self.att[0] != self.ep:
            self.att = [self.ep, 0]
        self.att[1] += 1
        srv = self.entry.get('servers') or []
        s = srv[job['idx']] if isinstance(job['idx'], int) and 0 <= job['idx'] < len(srv) and isinstance(srv[job['idx']], dict) else {}
        port = s.get('port')
        port = '%.0f' % port if isinstance(port, (int, float)) and not isinstance(port, bool) else port
        f = {'tunnel': self.entry.get('id'), 'server': s.get('id'), 'addr': '%s:%s/%s' % (job['host'], port, s.get('proto')),
             'n': self.att[1], 'ok': res.get('ok') is True, 'code': res.get('code')}
        if not f['ok']:
            f['why'] = 'auth' if res.get('auth') else 'start' if job.get('start_err') else 'cmd' if res.get('cmd_failed') else \
                'probe' if res.get('code') == C('OWN-OVPN-PROBE-FAIL') else 'silent' if res.get('unreached') else 'down'
        self.log(C('OWN-OVPN-HOST-TRY'), {k: v for k, v in f.items() if v is not None})  # an absent value is absent on both twins
        if not f['ok'] and f.get('why') in ('silent', 'down', 'probe') and isinstance(job.get('host'), str) and \
                res.get('code') != C('OWN-OVPN-UNRUNNABLE'):  # a13-148 (Codex 147 r1 #4 / 148 r1 #5): never a local launch refusal
            if self.sil is None or self.sil[0] != self.ep:
                self.sil = [self.ep, {}]
            self.sil[1][job['host']] = True
        if res.get('session_limit') is True:  # a12-111 (c): Proton refused - the account is connected elsewhere (one connection)
            self.log(C('OWN-PROVIDER-SESSION-LIMIT'), {'tunnel': self.entry.get('id'), 'server': s.get('id'), 'provider': self.entry.get('provider')})

    def switch_owner(self, sid, want, now):
        """Owner-selected row only: never substitute the automatic probe, recovery index or busy job."""
        if self.job is not None:
            return {'ok': False, 'code': C('OWN-GATE-BUSY'), 'wait': True, 'retry_at': now}
        srv = self.entry.get('servers') or []
        i = next((i for i, h in enumerate(srv) if isinstance(h, dict) and h.get('id') == sid
                  and P.host_ok(self.entry, h) and all(h.get(k) == want.get(k) for k in ('host', 'port', 'proto'))), None)
        if i is None:
            return {'ok': False, 'code': C('OWN-OVPN-NO-CANDIDATE'), 'wait': True, 'retry_at': now}
        st = self.st if isinstance(self.st, dict) else {}
        held = st.get('held') if isinstance(st.get('held'), dict) else {}
        until = held.get(srv[i]['host'])
        if isinstance(until, (int, float)) and not isinstance(until, bool) and until > now:
            return {'ok': False, 'code': C('OWN-OVPN-HOST-PAUSE'), 'wait': True, 'retry_at': until}
        # No blame of a working old peer, no false pre-auth proof. begin/_open enforces the account/session guards.
        return self.begin(i, now, False)

    def switch(self, now=None, wait=True, blame=True, want=None):
        """The next allowed server after the current one (host -> port -> protocol), make-before-break.
        blame=False (a12-81): the owner took the current host away - it did not fail, no hold.
        wait=False (stage B part 2): begin() - the controller's tick never waits for CONNECTED.
        want (a12-111 probeguard): {'host', 'port', 'proto'} - the host whose pre-auth probe answered (ov_ctl: the outage guard / the all-dead
        probe round): THAT host is the attempt (its row of the probed port + protocol first), under every hold of _open (its own hold, the
        account's login gap / pace / pause / sessions); a host the module no longer has = nothing attempted (never a blind walk step)."""
        now = time.time() if now is None else now
        if not wait and self.job is not None:
            return self.begin(self.job['idx'], now)  # busy: the running job answers
        proc = self.procs.get(self.dev) if self.dev is not None else None
        valid = self.idx is not None and 0 <= self.idx < len(self.entry.get('servers') or [])
        if blame and proc is not None and valid and self.blamed is not proc:  # Fable #2
            # a12-73 (found by the ov_stops walk test): the controller asks for another server only when this tunnel is dead - the
            # host it died on is a FAILED one for the walk (the soft hold, like a WireGuard server the carrier died on); before, the
            # walk went back to it (10 hosts: 2, 1, 3, 2, 4, 3 ...). a12-82: once per process (a repeated ask never extends the hold);
            # a process that died while the WAN was down was forgiven by wan_restored (blamed = it)
            self._soft(self.entry['servers'][self.idx]['host'], now, {})
            self.blamed = proc
        self._reap(now)  # a12-82: the dead carrier ends here (unclean, from its death): the next login waits for the pause
        if self.again is not None and 0 <= self.again < len(self.entry.get('servers') or []) \
                and P.host_ok(self.entry, self.entry['servers'][self.again]):
            # a12-82 (Fable -81 L1, rule R5): the process died while the WAN was down - the SAME host again, no hold, under the gap / pause
            return self.connect(self.again, now) if wait else self.begin(self.again, now)
        if isinstance(want, dict) and isinstance(want.get('host'), str):
            i = want_idx(self.entry, want)
            if i is None:
                return {'ok': False, 'code': C('OWN-OVPN-NO-CANDIDATE'), 'why': [], 'wait': True, 'retry_at': now}
            ok, code, at = self.may_host(want['host'], now, True)
            if not ok:  # held now (a race with the controller's facts): nothing attempted - never a failed attempt of the storm guard
                return {'ok': False, 'code': code or C('OWN-OVPN-NO-CANDIDATE'), 'why': [], 'wait': True, 'retry_at': at if at is not None else now}
            return self.connect(i, now, True) if wait else self.begin(i, now, True)  # Fable stage 6 M-1: probed into _open too
        pf = {'ep': self.ep} if self.ep is not None else {}
        if getattr(self, 'testing', False) is True:
            pf['testing'] = True  # a12-110: the continuous test while every member is dead (App.test_step)
        if getattr(self, 'probe', None) is not None:
            pf['probe'] = self.probe  # a12-111 probewalk: the probe's view (ov_ovprof.probe_view, set by the daemon: App.ovpn_probe_in)
            self._say_pskip(now)
        idx, code, why = P.pick(self.entry, self.idx, self.st, now, self.cfg, pf or None)
        if idx is None:
            w = [x for x in why if x.get('code') in WAIT_CODES and isinstance(x.get('at'), (int, float))]
            if w:  # a12-82: every host waits only for the account's gap / pause - said once
                x = min(w, key=lambda y: y['at'])
                self._say_wait(x['code'], x['at'], now)
                # a12-91 (stand -88 10500): a host that passed its own holds waits only for the account's gap / unclean pause - nothing was
                # attempted: 'wait' (like _open's refusal), so ov_main never counts it as a failed attempt (storm guard, after(False))
                return {'ok': False, 'code': code, 'why': why, 'wait': True, 'retry_at': x['at']}
            return {'ok': False, 'code': code, 'why': why}
        return self.connect(idx, now) if wait else self.begin(idx, now)

    def _say_pskip(self, now):
        """a12-111 probewalk: VPN-OWN-665 (OWN-OVPN-PROBE-SKIP) once per host and failure episode - the walk skips that UNTRIED host without a
        login (a fresh probe «dead», ov_ovprof.probe_view): tunnel, server (the row id, never the address), state, n (the hosts skipped
        now). The code block 664-667 belongs to the probe's producer; without it nothing is said."""
        code = ov_codes.BY_KEY.get('OWN-OVPN-PROBE-SKIP')
        pr = getattr(self, 'probe', None)
        srv = self.entry.get('servers') or []
        pd = sorted(i for i in (pr.get('dead') or [] if isinstance(pr, dict) else []) if isinstance(i, int) and 0 <= i < len(srv))
        hs = []
        for i in pd:
            if srv[i]['host'] not in hs and not O.tried(self.st, srv[i]['host'], now, self.ep):
                hs.append(srv[i]['host'])
        ek = self.ep if self.ep is not None else 0
        old = getattr(self, 'pskip', None) or {}
        said = {h: old[h] for h in hs if h in old}
        for i in pd:
            h = srv[i]['host']
            if h in hs and said.get(h) != ek:
                said[h] = ek
                if code is not None:
                    self.log(code, {'tunnel': self.entry.get('id'), 'server': srv[i].get('id') or 'h%d' % (i + 1), 'state': 'dead', 'n': len(hs)})
        self.pskip = said

    def may_host(self, host, now, probed=False, sessions=True):
        """a12-111 probeguard: may a login to `host` start now? The same check as _open (its own hold, the account's login gap / pace /
        pause / sessions; the member's episode) without logging or changing anything -> (ok, code, at). ov_main.ovpn_try (facts).
        probed (reconcile -111): the login is asked on the host's pre-auth probe answer that came AFTER its last failure (ov_ctl.ovp_live
        voids an older one) - that answer is the evidence the hold of the failed host only guessed at: its own soft hold / self-retry wait
        is skipped like in the continuous test (may_try facts testing); the account's rules (pause, kill pause, GL's session, pace, gap,
        storm, sessions) still hold"""
        if self.bad is not None or (self.errs[1] is not None and now < self.errs[1]):
            return False, None, None
        srv = self.entry.get('servers') or []
        idx = next((i for i, s in enumerate(srv) if isinstance(s, dict) and s.get('host') == host), None)
        f = {'single': P.single_host(self.entry)}
        if self.ep is not None:
            f['ep'] = self.ep
        if probed or getattr(self, 'testing', False) is True:
            f['testing'] = True
        xu = self.ext_free if isinstance(self.ext_free, (int, float)) and idx is not None and idx == self.again else None
        if xu is not None:
            f['ext_unclean'], f['ext_host'] = xu, host
        if isinstance(self.acct, dict) and sessions:  # walkfix R1: sessions=False - the pair's claim frees the session first (ovpn_try)
            f.update(acct_max=self.acct.get('max'), acct_open=self.acct.get('open'), acct_new=self.dev is None)
        return O.may_try(self.st, host, now, self.cfg, f)

    def _reap(self, now):
        """a12-82 (owner rule 2, Fable -81 L1): the carrying process that check() judged dead is stopped before anything else - its end
        is UNCLEAN (the provider may hold the session; measured from the death check() saw), its probe table goes, the index stays (the
        walk goes on after the host it died on; a single host is retried by ovpn_self_retry)."""
        proc = self.procs.get(self.dev) if self.dev is not None else None
        if proc is None or self.dead_at is None or self.job is not None:
            return
        dev, t = self.dev, self.dead_at
        ended = getattr(self.io, 'ended', None)
        ex = ended(proc) if ended is not None else None  # a12-94: why it ended, read before the stop removes its run dir and log
        self.procs.pop(dev)
        host = self.hosts.pop(dev, '')
        exited, waited = self.io.stop(proc)
        self.st, kc = O.stop_result(host, True, exited, waited, self.st, now, self.cfg)
        self._closed(now, waited)  # a12-111 sessgap: the dead carrier's process exit
        pr = P.probe_steps(dev)
        for a in pr['del'] if pr else []:
            self.io.cmd(a)
        by, ad = self.dead_by, self.adopted
        self.dev, self.dead_at, self.dead_by, self.gone = None, None, None, False
        # a12-108: by = the verdict that judged it dead; adopted_s = seconds since its adoption (an adopted process only)
        more = {'by': by} if by is not None else {}
        if isinstance(ad, list) and ad[0] == dev and isinstance(ad[1], (int, float)):
            more['adopted_s'] = int(max(0, now - ad[1]))
            self.adopted = None
        self._unclean(now if kc else min(t, now), 'kill' if kc else 'dead', now, dev, ex, more)
        if self.ext_free == 'pending':  # a12-98 X2: this very mark is exempt for the one immediate retry of the same host
            self.ext_free = self.st.get('unclean')

    def again_ok(self, now):
        """a12-98 X2: the restart of the same host after an external death (or a WAN outage, Tunnel.again) may start now - for
        ov_main.ovpn_next / ovpn_waits (ov_ctl acts at once instead of waiting for the account's unclean pause of that death)."""
        a, srv = self.again, self.entry.get('servers') or []
        if not isinstance(a, int) or isinstance(a, bool) or not 0 <= a < len(srv) or not P.host_ok(self.entry, srv[a]):
            return False
        f = {'single': P.single_host(self.entry)}
        if self.ep is not None:
            f['ep'] = self.ep
        if isinstance(self.ext_free, (int, float)):
            f['ext_unclean'], f['ext_host'] = self.ext_free, srv[a]['host']
        return O.may_try(self.st, srv[a]['host'], now, self.cfg, f)[0]

    def restart(self, now=None, wait=True):
        """A restart of the CURRENT server (owner 23.11: the lane repair order hosts -> restart -> down): the same make-before-break
        plan to the current index (the host's own hold / pause still applies: ov_ovpn.may_try). No current server = switch."""
        now = time.time() if now is None else now
        if not wait and self.job is not None:
            return self.begin(self.job['idx'], now)
        if self.idx is None or not P.host_ok(self.entry, self.entry['servers'][self.idx]):  # a12-81: never again a host the owner took away
            return self.switch(now, wait)
        return self.connect(self.idx, now) if wait else self.begin(self.idx, now)

    def check(self, now=None):
        """One liveness tick: bytecount (passive) + probe through the active device -> P.live verdict. a12-80: a session refused after
        CONNECTED (AUTH_FAILED) pauses the account like a refused login - the tunnel never logs in again at once."""
        proc = self.procs.get(self.dev)
        if proc is None:
            if self.job is not None:  # a12-73 break-before-make: the next host is connecting (the old one is stopped)
                return 'wait', None
            return 'dead', C('OWN-OVPN-FATAL')
        info = self.io.tick(proc, TICK_LOOK)
        refused = False
        if now is not None and self.io.refused(proc):
            refused = True
            self.st, pol = O.auth_failed(self.st, self.hosts.get(self.dev, ''), now, self.cfg)
            self.log(pol['code'], {'dev': self.dev, 'late': True, 'retry_in': int(pol['retry_at'] - now)})
        if self.io.dead(proc):  # Nano 0b66bba1 X1: an old 'rx grew' must never keep a dead process 'alive'
            first = self.dead_at is None
            if self.words is not proc:
                self.words = proc
                self._last_words(proc)
            self._dead(now, C('OWN-OVPN-FATAL'))
            self.gone = True
            if first and not refused:
                self._ext_death(proc, now)
            return 'dead', C('OWN-OVPN-FATAL')
        self.gone = False
        self.fails, verdict, code = P.live(self.fails, info, self.io.probe(self.dev, self.target, 1))
        if verdict == 'dead':
            self._dead(now, code)
        elif verdict == 'alive':
            self.dead_at = self.dead_by = None
            self.ok_at = now  # a12-98 O-1
        return verdict, code

    def _last_words(self, proc):
        """a12-111 lanespare (stand -110 01.12 07:41: the spare v2 died, VPN-OWN-120; its log lived in RAM and the power cut took the
        reason): the carrying process ended by itself - the last lines of its log (ov_ovpn.exit_tail: secret-like lines dropped) go into the
        journal as VPN-OWN-585, one line each (the journal is copied to the flash and the stick within their wear budget). A known exit
        code 0 = a clean end, nothing written. Once per process (check() judges it dead every tick until the reap)."""
        lw = getattr(self.io, 'last_words', None)
        r = lw(proc) if lw is not None else None
        if not isinstance(r, (list, tuple)) or len(r) != 2 or r[0] == 0:
            return
        x = O.exit_tail(r[1])
        base = {'tunnel': self.entry.get('id'), 'dev': self.dev, 'host': self.hosts.get(self.dev, '')}
        if isinstance(r[0], int) and not isinstance(r[0], bool):
            base['rc'] = r[0]
        n = len(x['lines'])
        if n == 0:
            self.log(C('OWN-OVPN-EXIT-TAIL'), dict(base, i=0, of=0, cut=x['cut']))
            return
        for i, ln in enumerate(x['lines'], 1):
            f = dict(base, i=i, of=n, text=ln)
            if i == 1:
                f['cut'] = x['cut']
            self.log(C('OWN-OVPN-EXIT-TAIL'), f)

    def _ext_death(self, proc, now):
        """a12-98 O-1 (owner 28.11): the carrying process vanished right after a good probe and its own log names no reason of the server
        (RealIO.ended: None or VPN-OWN-120 = a signal / a crash; a refused session was judged before): an EXTERNAL death - the same host
        once more at once, no soft hold (blamed = this process, again = its index: Tunnel.switch / restart take it under the account's gap,
        unclean pause and pace). Once per host per EXT_RETRY_WINDOW s; VPN-OWN-365 either way."""
        if now is None or self.idx is None or self.blamed is proc or not isinstance(self.ok_at, (int, float)) \
                or not 0 <= now - self.ok_at <= EXT_FRESH:
            return
        ended = getattr(self.io, 'ended', None)
        ex = ended(proc) if ended is not None else None
        if ex is not None and ex != C('OWN-OVPN-FATAL'):
            return  # ping-restart / the server closed it / TLS / refused: the server's side - the normal walk
        host = self.hosts.get(self.dev, '')
        last = self.ext.get(host)
        retry = not (isinstance(last, (int, float)) and 0 <= now - last < EXT_RETRY_WINDOW)
        f = {'tunnel': self.entry.get('id'), 'dev': self.dev, 'host': host, 'retry': retry}
        if not retry:
            f['last_s'] = int(now - last)
        self.log(C('OWN-OVPN-EXT-DEATH'), f)
        if retry:
            self.ext[host] = now
            self.blamed, self.again = proc, self.idx
            self.ext_free = 'pending'  # a12-98 X2: the unclean mark of this death will not hold the retry

    def _dead(self, now, code=None):
        if self.dead_at is None:  # a12-82: the first time the carrier was seen dead (the end of its session, for the unclean pause)
            self.dead_at = time.time() if now is None else now
            self.dead_by = code  # a12-108: why it was judged dead (VPN-OWN-244 by)

    def wan_restored(self, now=None, since=None):
        """The WAN is back: the soft holds of the outage end (ov_ovpn.wan_restored). a12-82 (Fable -81 L1, rule R5): a carrier that died
        during the outage is not guilty - no hold for its host, and the next switch() starts the SAME host again (under the gap / pause)."""
        self.st = O.wan_restored(self.st, since)  # a12-96 O1-01: only the records of the outage (since = verdict - WAN_GRACE)
        proc = self.procs.get(self.dev) if self.dev is not None else None
        if proc is not None and self.dead_at is not None and self.idx is not None:
            self.blamed, self.again = proc, self.idx

    def adopt(self, dev, now):
        """a12-82 (owner rule 3, A81-13): a restart of the daemon costs NO login - the live process of the earlier run on `dev` (one of
        this tunnel's devices) becomes this tunnel's carrier after it proved to be ours (RealIO.adopt) and healthy (its probe table again,
        PROBE_TRIES probes through it answered; the channel route when it carries). Anything else: that process is stopped as an UNCLEAN
        end (VPN-OWN-244) and the normal start follows under the login gap. -> (True, None) | (False, why)."""
        tid = self.entry.get('id')
        run_dir = self.run_base + '/' + dev
        if self.procs or self.job is not None or dev not in P.devs(self.entry):
            proc, idx, why = None, None, 'tunnel'
        else:
            proc, idx, why = self.io.adopt(self.entry, dev, run_dir)
        pr = P.probe_steps(dev)
        old = self.entry
        if proc is not None:
            # a12-108: the entry to run with (P.adopt_keep: the host the walk may no longer take is kept, maybe as an 'away' row)
            run = proc.get('entry') if isinstance(proc, dict) else getattr(proc, 'entry', None)
            if isinstance(run, dict) and run.get('id') == tid:
                self.entry = run
            self.procs[dev], self.hosts[dev] = proc, self.entry['servers'][idx]['host']
            for a in pr['del']:
                self.io.cmd(a)
            ok = all(any(self.io.cmd(a) for _ in range(CMD_TRIES)) for a in pr['add'])
            self.io.rp(dev)
            if ok and self.io.probe(dev, self.target, PROBE_TRIES):
                for a in (P.route_steps(dev, self.table) or []) if self.table is not None else []:
                    self.io.cmd(a)
                self.dev, self.idx, self.ok_at, self.gone = dev, idx, now, False  # a12-98 O-1: its probe answered
                self.adopted = [dev, now]  # a12-108: a later death of this process says how long after its adoption (VPN-OWN-244 adopted_s)
                f = {'tunnel': tid, 'dev': dev, 'host': self.hosts[dev], 'idx': idx}
                if not P.host_ok(self.entry, self.entry['servers'][idx]):
                    f['leave'] = True  # a12-108: kept until the normal change (ov_main.own_gone) - no login now
                self.log(C('OWN-OVPN-ADOPTED'), f)
                drift = proc.get('drift') if isinstance(proc, dict) else getattr(proc, 'drift', None)
                if isinstance(drift, list) and drift:
                    # a12-98: an older version started it with another launch (security flags) - the daemon restarts it ONCE, one member at a
                    # time, under the account's pace (ov_main.ovpn_refresh); until then it carries as it is (no gap for a flag)
                    self.stale = list(drift)
                    self.log(C('OWN-OVPN-ARGV-STALE'), {'tunnel': tid, 'dev': dev, 'step': 'found', 'flags': ' '.join(drift[:12]),
                                                         'n': len(drift)})
                return True, None
            why = 'probe'
            self.procs.pop(dev)
            self.hosts.pop(dev)
            self.entry = old
            self._closed(now, self.io.stop(proc)[1])  # a12-111 sessgap
        elif self.io.sweep_one(run_dir):
            self._closed(now)  # a12-111 sessgap: a process of the earlier run was stopped
        for a in pr['del'] if pr else []:
            self.io.cmd(a)
        self.log(C('OWN-OVPN-ADOPT-REFUSED'), {'tunnel': tid, 'dev': dev, 'why': why})
        self._unclean(now, 'adopt', now, dev)
        return False, why

    def down(self, now=None):
        """Stop every process; the channel table keeps only the blackhole (kill switch, fail closed). a12-111 sessgap: now = the daemon's clock
        (the exits become the account's session_gap anchor - ov_main keeps it in RAM)."""
        for argv in P.killswitch_steps(self.table, self.dev) if self.table is not None else []:  # stage Б: a reserve
            self.io.cmd(argv)
        for dev in sorted(self.procs):
            self.hosts.pop(dev, None)
            self._closed(now, self.io.stop(self.procs.pop(dev))[1])
            pr = P.probe_steps(dev)
            for a in pr['del'] if pr else []:
                self.io.cmd(a)
        self.dev = self.idx = None
        self.gone = False
        self.dead_at = self.again = self.blamed = self.dead_by = self.adopted = None  # a12-82: nothing of the stopped processes is remembered (a12-108)
        if self.job is not None:  # stage B part 2: a pending start is cancelled; a late answer = an older generation
            self.job = None
            self.gen += 1


class FakeIO:
    """Scripted I/O for the shared cases (tests/ov_cases_g3.json): answers come from `script`, every call is traced.
    script = {'start': {dev: code}, 'wait': [[state, verdict]...], 'poll': [[state, verdict]...], 'cmd_fail': ['ip rule add ...'], 'probe': [bool...],
    'stop': [[exited, waited]...], 'tick': [info...], 'wan_up': bool|None}. Lua twin: ov_ovrun.FakeIO."""

    def __init__(self, script):
        self.s = script
        self.trace = []
        self.n = {'wait': 0, 'probe': 0, 'stop': 0, 'tick': 0, 'dead': 0, 'poll': 0, 'refused': 0}

    def _next(self, k, default):
        lst = self.s.get(k) or []
        i = self.n[k]
        self.n[k] += 1
        return lst[i] if i < len(lst) else default

    def start(self, entry, idx, dev, run_dir):
        self.trace.append(['start', dev, idx])
        return {'dev': dev, 'idx': idx}, (self.s.get('start') or {}).get(dev)

    def wait(self, proc, seconds):
        self.trace.append(['wait', proc['dev'], seconds])
        st, v = self._next('wait', ['down', None])
        return st, v

    def poll(self, proc, seconds):
        """script 'poll': [[state, verdict]...]; past the end = still connecting ('pending')."""
        self.trace.append(['poll', proc['dev']])
        st, v = self._next('poll', ['pending', None])
        return st, v

    def rp(self, dev):
        self.trace.append(['rp', dev])
        return True

    def cmd(self, argv):
        line = ' '.join(argv)
        self.trace.append(['cmd', line])
        return line not in (self.s.get('cmd_fail') or [])

    def probe(self, dev, target, tries):
        self.trace.append(['probe', dev, tries])
        return self._next('probe', False)

    def stop(self, proc):
        self.trace.append(['stop', proc['dev']])
        r = self._next('stop', [True, 1.0])
        return r[0], r[1]

    def tick(self, proc, seconds):
        self.trace.append(['tick', proc['dev']])
        return self._next('tick', None)

    def dead(self, proc):
        self.trace.append(['dead', proc['dev']])
        return self._next('dead', False)

    def spawned(self, proc):
        return not (self.s.get('nospawn') or {}).get(proc['dev'])

    def reached(self, proc):
        """a12-82: script 'unreached': {dev: True} = that attempt got no answer from its host (default: reached)."""
        return not (self.s.get('unreached') or {}).get(proc['dev'])

    def refused(self, proc):
        return self._next('refused', False)

    def ended(self, proc):
        """a12-94: script 'ended': {dev: code} = the code that ended that process's session by its log (default: unknown)."""
        return (self.s.get('ended') or {}).get(proc['dev'])

    def last_words(self, proc):
        """a12-111 lanespare: script 'words': {dev: [rc | None, log text]} (default: no log)."""
        w = (self.s.get('words') or {}).get(proc['dev'])
        return list(w) if isinstance(w, list) and len(w) == 2 else None

    def adopt(self, entry, dev, run_dir):
        """a12-82: script 'adopt': {dev: idx | why-string}; no entry = nothing to adopt ('foreign')."""
        self.trace.append(['adopt', dev])
        a = (self.s.get('adopt') or {}).get(dev)
        if isinstance(a, int) and not isinstance(a, bool):
            return {'dev': dev, 'idx': a, 'drift': list((self.s.get('drift') or {}).get(dev) or [])}, a, None  # a12-98: script drift {dev: [..]}
        if isinstance(a, dict) and isinstance(a.get('argv'), list):  # a12-108: {argv: the command line} - the match of RealIO.adopt
            argv = [run_dir.rstrip('/') + '/pid' if x == '{run}/pid' else x for x in a['argv']]  # '{run}/pid' = the pid file of run_dir
            idx, why = P.adopt_match(entry, dev, run_dir, argv)
            run = entry
            if why == 'host':
                run, idx = P.adopt_keep(entry, argv)
                run, why = (run, None) if run is not None else (entry, 'host')
            if why is not None:
                return None, None, why
            return {'dev': dev, 'idx': idx, 'drift': [], 'entry': run}, idx, None
        return None, None, a if isinstance(a, str) else 'foreign'

    def sweep_one(self, run_dir):
        self.trace.append(['sweep', run_dir.rstrip('/').split('/')[-1]])
        return []

    def wan_up(self):
        return self.s.get('wan_up')
