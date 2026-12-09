"""Run the tar/sysupgrade probe + opkg lifecycle demo in a FRESH disposable container per image.

usage: python -I run_tar_probe.py IMAGE [--keep]
Raw log: results/<image-tag>.log (with image id). Container uses --network none; removed afterwards unless --keep.
Archives are only built as bytes on the host; extraction happens inside the guest VM.
"""
import re, sys, tempfile, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import a1225vm as vm
import make_archives, make_dummy_ipk

CRLF, LF = bytes([13, 10]), bytes([10])
HERE = Path(__file__).resolve().parent
image = sys.argv[1]
keep = '--keep' in sys.argv
tag = re.sub(r'[^A-Za-z0-9_.-]', '_', image)
name = 'a1225-vm-' + tag.lower()[-40:]
log = []


def out(text):
    print(text, flush=True)
    log.append(text)


def run(cmd, timeout=120):
    rc, o = vm.sh(name, cmd, timeout)
    out('$ %s\n%s[rc=%s]' % (cmd, o, rc))
    return o


iid = vm.docker('image', 'inspect', '--format', '{{.Id}}', image).stdout.decode().strip()
out('IMAGE %s\nIMAGE_ID %s\nSTART %s' % (image, iid, time.strftime('%Y-%m-%d %H:%M:%S')))
out('DOCKER RUN: docker run -d --name %s --network none -m %s -e EMU_NET=offline %s' % (name, vm.os.environ.get('A1225_MEM', '1200m'), image))
t0 = time.monotonic()
try:
    vm.up(image, name)
    out('guest ready after %.0f s' % (time.monotonic() - t0))
    out('== guest facts ==')
    run('cat /etc/openwrt_release; uname -r; cat /etc/glversion 2>&1 | head -2; ubus call system board | head -12')
    run('for b in sysupgrade opkg procd ubusd rpcd ubus; do printf "%s: " $b; which $b || echo MISSING; done; '
        'ps | grep -E "procd|ubusd|rpcd" | grep -v grep; ubus list | wc -l; ubus -S call session list | head -3')
    run('mkdir -p /tmp/arch')
    arch = make_archives.build()
    for n, data in arch.items():
        vm.put(name, data, '/tmp/arch/%s.tgz' % n)
    out('archives pushed: %s' % ', '.join(sorted(arch)))
    vm.put(name, (HERE / 'busybox_tar_probe.sh').read_bytes().replace(CRLF, LF), '/tmp/probe.sh')
    out('== probe (busybox_tar_probe.sh) ==')
    run('sh /tmp/probe.sh', 600)
    out('== GNU tar reference (debian:12 container, --network none, listing only, no extraction) ==')
    with tempfile.TemporaryDirectory() as d:
        for n in ('nl', 'bs'):
            (Path(d) / (n + '.tgz')).write_bytes(arch[n])
        r = vm.docker('run', '--rm', '--network', 'none', '-v', str(d) + ':/a:ro', 'debian:12', 'sh', '-c',
                      'tar --version | head -1; for n in nl bs; do echo "-- $n tar -tzf (raw)"; tar -tzf /a/$n.tgz; echo "-- $n tar -tzf (newline->~, entries)"; tar -tzf /a/$n.tgz | tr "\n" "~"; echo; tar -tzf /a/$n.tgz | wc -l; '
                      'echo "-- $n tar -tzvf (raw)"; tar -tzvf /a/$n.tgz; done')
        out(r.stdout.decode(errors='replace') + r.stderr.decode(errors='replace'))
    out('== opkg lifecycle with a dummy ipk (offline) ==')
    for v in ('1.0-1', '2.0-1'):
        vm.put(name, make_dummy_ipk.build(v), '/tmp/a1225-dummy_%s_all.ipk' % v)
    run('opkg install /tmp/a1225-dummy_1.0-1_all.ipk 2>&1; opkg list-installed | grep a1225; cat /etc/config/a1225dummy; ls -l /usr/bin/a1225-dummy')
    run('uci set a1225dummy.main.v=USER-EDIT; uci commit a1225dummy; opkg install /tmp/a1225-dummy_2.0-1_all.ipk 2>&1; '
        'opkg list-installed | grep a1225; cat /etc/config/a1225dummy; ls /etc/config | grep a1225')
    run('sysupgrade -b /tmp/b2.tgz; tar -tzvf /tmp/b2.tgz | grep -E "a1225|opkg|10_disable"')
    run('opkg remove a1225-dummy 2>&1; opkg list-installed | grep a1225; ls -l /etc/config/a1225dummy* /usr/bin/a1225-dummy 2>&1')
    run('opkg list-installed | wc -l; opkg install curl 2>&1 | tail -3')
finally:
    res = HERE / 'results'
    res.mkdir(exist_ok=True)
    (res / (tag + '.log')).write_text('\n'.join(log) + '\n', encoding='utf-8')
    if not keep:
        vm.down(name)
        print('container %s removed' % name)
