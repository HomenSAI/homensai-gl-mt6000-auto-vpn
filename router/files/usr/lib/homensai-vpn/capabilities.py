"""a12-29: what the installed busybox/system really supports, found by cheap local feature tests (never by version number, never over the
network), cached in RAM for the boot. The MT3000 busybox (GL 4.11, OpenWrt 21.02) rejects 'nslookup NAME SERVER:PORT' ('Invalid NS server
address') but takes 'nslookup -p PORT NAME SERVER'; other builds differ again. Lua twin: lua/capabilities.lua (same probes, same file).

Capability map (all booleans except timeout / nslookup_port / busybox):
  nslookup_p            'nslookup -p PORT NAME SERVER' parses
  nslookup_port_eq      'nslookup -port=PORT NAME SERVER' parses (busybox 1.36: '-p PORT' is refused there, '-port=PORT' works)
  nslookup_server_port  'nslookup NAME SERVER:PORT' parses
  nslookup_port         'p' (preferred) | 'port_eq' | 'server_port' | 'none'  (derived)
  sleep_fractional      'sleep 0.1' succeeds AND really delays (a busybox without it fails or returns at once)
  gzip_t                'gzip -t' works on a stream
  timeout               'plain' (timeout SECS cmd) | 'dash_t' (timeout -t SECS cmd, old busybox) | 'none'
  flock / sha256sum     the applet is present
  busybox               version string, informational only ('' when not obtainable)
"""
import json
import os
import re
import subprocess
import time

RUNTIME = '/var/run/homensai-vpn'
FILE = 'capabilities.json'
SCHEMA = 1
PROBE_NAME = 'homensai-capability-probe.test'
PROBE_PORT = '9'            # closed on 127.0.0.1: a refusal or a timeout is an answer, a parse error is the finding
PROBE_SECONDS = 3
SLEEP_MIN = 0.08            # a real 'sleep 0.1' lasts at least this long
BOOLS = ('nslookup_p', 'nslookup_port_eq', 'nslookup_server_port', 'sleep_fractional', 'gzip_t', 'flock', 'sha256sum')
TIMEOUTS = ('plain', 'dash_t', 'none')
# text that means the option / address form itself was refused (not a connection result)
PARSE_ERRORS = ('invalid ns server address', 'invalid number', 'bad port', 'invalid port', 'invalid option', 'unrecognized option',
                'unknown option', 'usage:', 'invalid server')
_VERSION = re.compile(r'BusyBox v([0-9][0-9A-Za-z._-]{0,31})')
_memo = {}


def execute(argv):
    """argv -> (rc, stdout); never raises, bounded by 10 s."""
    try:
        done = subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return 127, ''
    return done.returncode, done.stdout.decode('utf8', 'replace')


def defaults():
    """Nothing known (no probe yet): the assumptions of a12-28 (nslookup -p, fractional sleep, gzip -t, plain timeout)."""
    return {'schema': SCHEMA, 'busybox': '', 'nslookup_p': True, 'nslookup_port_eq': False, 'nslookup_server_port': False, 'nslookup_port': 'p',
            'sleep_fractional': True, 'gzip_t': True, 'timeout': 'plain', 'flock': True, 'sha256sum': True, 'known': False}


def timeout_argv(caps, seconds, argv):
    """argv bounded by the detected timeout syntax (unchanged when the system has none)."""
    form = (caps or {}).get('timeout')
    if form == 'plain':
        return ['timeout', str(int(seconds))] + list(argv)
    if form == 'dash_t':
        return ['timeout', '-t', str(int(seconds))] + list(argv)
    return list(argv)


def nslookup_argv(caps, port, name, server):
    """The probe argv for 'ask server:port for name' in the form this system accepts; None when it accepts neither."""
    form = (caps or {}).get('nslookup_port')
    if form == 'p':
        return ['nslookup', '-p', str(port), name, server]
    if form == 'port_eq':
        return ['nslookup', '-port=%s' % port, name, server]
    if form == 'server_port':
        return ['nslookup', name, '%s:%s' % (server, port)]
    return None


def _refused(out):
    low = (out or '').lower()
    return any(marker in low for marker in PARSE_ERRORS)


def _version(out):
    found = _VERSION.search(out or '')
    return found.group(1) if found else ''


def probe(x=execute, clock=time.monotonic):
    """Run every feature test through x(argv) -> (rc, text). Pure: nothing is written."""
    caps = {'schema': SCHEMA, 'known': True}
    caps['busybox'] = _version(x(['sh', '-c', 'busybox 2>&1 | head -n 3'])[1])
    if x(['timeout', '1', 'true'])[0] == 0:
        caps['timeout'] = 'plain'
    elif x(['timeout', '-t', '1', 'true'])[0] == 0:
        caps['timeout'] = 'dash_t'
    else:
        caps['timeout'] = 'none'
    before = clock()
    rc = x(['sleep', '0.1'])[0]
    caps['sleep_fractional'] = rc == 0 and clock() - before >= SLEEP_MIN
    caps['gzip_t'] = x(['sh', '-c', 'echo x | gzip -c | gzip -t'])[0] == 0
    caps['flock'] = x(['sh', '-c', 'command -v flock >/dev/null 2>&1'])[0] == 0
    caps['sha256sum'] = x(['sh', '-c', 'command -v sha256sum >/dev/null 2>&1'])[0] == 0
    shell = ['sh', '-c', 'exec nslookup "$@" 2>&1', 'sh']      # stderr is where a parse error is printed
    caps['nslookup_p'] = not _refused(x(timeout_argv(caps, PROBE_SECONDS, shell + ['-p', PROBE_PORT, PROBE_NAME, '127.0.0.1']))[1])
    caps['nslookup_port_eq'] = not _refused(x(timeout_argv(caps, PROBE_SECONDS, shell + ['-port=' + PROBE_PORT, PROBE_NAME, '127.0.0.1']))[1])
    caps['nslookup_server_port'] = not _refused(x(timeout_argv(caps, PROBE_SECONDS, shell + [PROBE_NAME, '127.0.0.1:' + PROBE_PORT]))[1])
    caps['nslookup_port'] = ('p' if caps['nslookup_p'] else 'port_eq' if caps['nslookup_port_eq'] else
                             'server_port' if caps['nslookup_server_port'] else 'none')
    return caps


def encode(caps):
    """Flat JSON, sorted keys, no spaces: byte-identical to the Lua twin."""
    return json.dumps(caps, sort_keys=True, separators=(',', ':'))


def _valid(value):
    if not isinstance(value, dict) or value.get('schema') != SCHEMA:
        return False
    if any(type(value.get(key)) is not bool for key in BOOLS) or value.get('timeout') not in TIMEOUTS:
        return False
    return value.get('nslookup_port') in ('p', 'port_eq', 'server_port', 'none') and isinstance(value.get('busybox'), str)


def load(runtime=RUNTIME):
    try:
        with open(os.path.join(runtime, FILE), encoding='ascii') as stream:
            value = json.loads(stream.read(4096))
    except (OSError, ValueError, UnicodeError):
        return None
    return value if _valid(value) else None


def store(caps, runtime=RUNTIME):
    path = os.path.join(runtime, FILE)
    tmp = path + '.tmp'
    try:
        os.makedirs(runtime, mode=0o700, exist_ok=True)
        with open(tmp, 'w', encoding='ascii') as stream:
            stream.write(encode(caps) + '\n')
        os.replace(tmp, path)
        return True
    except OSError:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        return False


def ensure(runtime=RUNTIME, x=execute, clock=time.monotonic, force=False):
    """The cached map of this boot, else probe once and cache it (RAM only). A cache that cannot be written is still used in-process."""
    if not force:
        cached = load(runtime)
        if cached is not None:
            _memo[runtime] = cached
            return cached
    caps = probe(x, clock)
    store(caps, runtime)
    _memo[runtime] = caps
    return caps


def current(runtime=RUNTIME):
    """Read-only, no command is run: the memo, else the cached file, else defaults() (known False, never memoised)."""
    cached = _memo.get(runtime) or load(runtime)
    if cached is None:
        return defaults()
    _memo[runtime] = cached
    return cached


def summary(caps):
    """The map for status / diagnostics: {'known': False} before any probe, else every capability without the schema number."""
    if not caps.get('known'):
        return {'known': False}
    return {k: v for k, v in caps.items() if k != 'schema'}


def forget():
    _memo.clear()


def lines(caps):
    """ASCII 'CAPABILITY name=value' lines for the install kit."""
    keys = sorted(k for k in caps if k not in ('schema', 'known'))
    return ['CAPABILITY %s=%s' % (k, str(caps[k]).lower() if isinstance(caps[k], bool) else (caps[k] or 'unknown')) for k in keys]


def main(argv):
    runtime = os.environ.get('HOMENSAI_RUNTIME') or RUNTIME
    caps = ensure(runtime, force=argv[1:2] == ['probe'])
    for line in lines(caps):
        print(line)
    return 0


if __name__ == '__main__':
    import sys
    sys.exit(main(sys.argv))
