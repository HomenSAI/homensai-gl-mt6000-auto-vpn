"""Tiny helper: start/exec/put/stop a disposable OpenWrt QEMU container (offline, --network none).

Uses the serial console (127.0.0.1:4555 inside the container) through qc.py. Never touches the host network.
"""
import base64, os, subprocess, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ANSI = __import__('re').compile(r'\x1b\[[0-9;]*[A-Za-z]')


def docker(*a, input=None, timeout=300, check=False):
    env = dict(os.environ, MSYS_NO_PATHCONV='1')
    return subprocess.run(['docker', *a], capture_output=True, input=input, timeout=timeout, env=env, check=check)


def _count(name):
    r = docker('exec', name, 'grep', '-c', 'Please press Enter to activate this console', '/lab/console.log')
    try:
        return int(r.stdout.strip() or 0)
    except ValueError:
        return 0


def up(image, name, mem=os.environ.get('A1225_MEM', '1200m'), ready_timeout=600):
    docker('rm', '-f', name)
    r = docker('run', '-d', '--name', name, '--network', 'none', '-m', mem, '-e', 'EMU_NET=offline', image)
    if r.returncode:
        raise SystemExit(r.stderr.decode())
    docker('cp', str(HERE / 'qc.py'), name + ':/tmp/qc.py')
    base = _count(name)
    end = time.monotonic() + ready_timeout
    # Never type into the console while GRUB is still up: wait for the kernel's boot-complete message first.
    while time.monotonic() < end:
        if _count(name) > base or time.monotonic() > end - ready_timeout + 240:  # stale console.log in image; 240 s fallback
            break
        time.sleep(5)
    time.sleep(10)
    while time.monotonic() < end:
        rc, out = sh(name, 'test -x /sbin/sysupgrade && echo HAVE_$((40+2))', 30)
        if rc == 0 and 'HAVE_42' in out:
            time.sleep(15)  # let procd/rpcd/ubus finish boot
            return
        time.sleep(5)
    raise SystemExit('guest did not become ready')


def sh(name, cmd, timeout=60):
    r = docker('exec', name, 'python3', '/tmp/qc.py', cmd, '--timeout', str(timeout), timeout=timeout + 30)
    return r.returncode, ANSI.sub('', r.stdout.decode(errors='replace'))


def put(name, data, dest):
    """Copy bytes into the guest through the serial console as printf octal escapes (busybox here has no base64).
    Fine for <= ~200 KB."""
    sh(name, ': > ' + dest, 20)
    for i in range(0, len(data), 1200):
        esc = ''.join(r'\%03o' % b for b in data[i:i + 1200])
        rc, out = sh(name, "printf '%s' >> " % esc + dest, 120)
        if rc:
            raise SystemExit('put failed: ' + out)
    rc, out = sh(name, 'wc -c < ' + dest, 30)
    if out.split()[-1:] != [str(len(data))]:
        raise SystemExit('put size mismatch: %r vs %d' % (out, len(data)))


def down(name):
    docker('rm', '-f', name)


if __name__ == '__main__':
    cmd = sys.argv[1]
    if cmd == 'up':
        up(sys.argv[2], sys.argv[3])
    elif cmd == 'sh':
        rc, out = sh(sys.argv[2], sys.argv[3]); print(out); sys.exit(rc)
    elif cmd == 'put':
        put(sys.argv[2], Path(sys.argv[3]).read_bytes(), sys.argv[4])
    elif cmd == 'down':
        down(sys.argv[2])
