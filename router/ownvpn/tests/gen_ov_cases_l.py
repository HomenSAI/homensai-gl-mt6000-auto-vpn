# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, lessons 22.11 (№12 network watchdog): shared cases for the Python reference and the Lua twin.
Run: python router/ownvpn/tests/gen_ov_cases_l.py   (rewrites ov_cases_l.json = what the reference answers now)."""
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / '../../files/usr/lib/homensai-ov/py'))
import ov_netwd as W  # noqa: E402

B1, B2 = 'b0000001-aaaa', 'b0000002-bbbb'
TXTO = 'mtk_soc_eth 15100000.ethernet eth0: transmit timed out'
ON = {'enabled': True}


def s(up, tx=None, ct=None, carrier=True, boot=B1, klog=None, route=True, lan=True, busy=None):
    d = {'up': up, 'boot': boot, 'carrier': carrier, 'tx': tx, 'ct': ct, 'klog': klog or [], 'route': route, 'lan': lan}
    if busy is not None:
        d['busy'] = busy
    return d


def frozen_run(t0, t1, boot=B1, tx=500, ct=1408, every=5, **kw):
    return [s(t, tx, ct, boot=boot, **kw) for t in range(t0, t1 + 1, every)]


# watchdog scenarios: a list of samples on one daemon (persist carried along; 'reboot' = a new boot: RAM state is lost)
SCEN = [
    {'name': 'tx-timeout-off-by-default', 'cfg': None, 'samples': [s(400, 1, 1), s(405, 2, 2, klog=['x', TXTO])]},
    {'name': 'frozen-20s-reboot', 'cfg': ON, 'samples': [s(395, 10, 5)] + frozen_run(400, 425)},
    {'name': 'frozen-19s-nothing', 'cfg': ON, 'samples': frozen_run(400, 419, every=1)},
    {'name': 'wan-down-carrier-never', 'cfg': ON,
     'samples': [s(t, 500, 1408, carrier=False) for t in range(400, 500, 5)]},
    {'name': 'upstream-down-tx-grows', 'cfg': ON,
     'samples': [s(400 + 5 * k, 500 + 3 * k, 1408 - (k % 2)) for k in range(30)]},
    {'name': 'unreadable-counters', 'cfg': ON,
     'samples': [s(t, None, 1408) for t in range(400, 460, 5)] + [s(t, 7, None) for t in range(460, 520, 5)]},
    {'name': 'carrier-flap-restarts-timer', 'cfg': ON,
     'samples': frozen_run(400, 415) + [s(416, 500, 1408, carrier=False)] + frozen_run(417, 437, every=1)},
    # Opus 22.11 OP-M5 (a): a trigger of the first min_uptime seconds is dropped, never remembered; the same hang that is
    # still there after the guard fires (the counters are judged at the moment of firing)
    {'name': 'early-boot-trigger-dropped', 'cfg': ON,
     'samples': [s(60, 1, 1, klog=[TXTO])] + frozen_run(70, 120, every=5) + [s(300, 2, 2), s(305, 3, 3)]},
    {'name': 'early-boot-still-frozen-fires', 'cfg': ON, 'samples': frozen_run(270, 320, every=5)},
    # (b) only an ethN line counts
    {'name': 'other-device-lines-ignored', 'cfg': ON, 'samples': [s(400, 1, 1, klog=[
        'usb0: transmit timed out', 'wlan0: transmit timed out', 'veth0: transmit timed out', 'br-lan: transmit timed out'])]},
    {'name': 'eth1-line-counts', 'cfg': ON, 'samples': [s(400, 1, 1, klog=['mtk eth1: transmit timed out'])]},
    # (c) trigger B needs a default route and a LAN neighbour; a gap between samples restarts the timer
    {'name': 'no-route-no-frozen', 'cfg': ON, 'samples': frozen_run(400, 460, route=False)},
    {'name': 'no-lan-neighbour-no-frozen', 'cfg': ON, 'samples': frozen_run(400, 460, lan=False)},
    {'name': 'unknown-route-no-frozen', 'cfg': ON, 'samples': frozen_run(400, 460, route=None)},
    {'name': 'gap-restarts-timer', 'cfg': ON,
     'samples': [s(400, 500, 1408), s(405, 500, 1408), s(440, 500, 1408), s(450, 500, 1408), s(459, 500, 1408),
                 s(460, 500, 1408)]},
    # OP-M6: a running transition postpones the verdict (not latched); it fires when the hang is still there
    {'name': 'busy-postpones-not-latched', 'cfg': ON,
     'samples': frozen_run(400, 425, busy=True) + [s(430, 500, 1408, busy=False), s(435, 500, 1408)]},
    # OP-M7: a damaged netwd.json (persist False) = unknown history: evidence, never a reboot
    {'name': 'history-unknown-no-reboot', 'cfg': ON, 'persist': False, 'samples': frozen_run(400, 425)},
    {'name': 'latched-once-per-boot', 'cfg': ON, 'samples': [s(400, 1, 1, klog=[TXTO]), s(401, 2, 2, klog=[TXTO])]},
    {'name': 'no-uptime-no-boot', 'cfg': ON,
     'samples': [s(None, 1, 1, klog=[TXTO]), s(400, 1, 1, boot='', klog=[TXTO])]},
    # the boot-loop guard: two watchdog reboots in a row, the third boot only saves evidence (VPN-OWN-142)
    {'name': 'loop-guard-third-boot', 'cfg': ON, 'samples': [
        s(400, 1, 1, klog=[TXTO]), 'reboot', s(400, 1, 1, boot=B2, klog=[TXTO]), 'reboot',
        s(400, 1, 1, boot='b0000003-cccc', klog=[TXTO])]},
    # a boot that lives stable_uptime s without a trigger clears the chain
    {'name': 'stable-boot-clears-chain', 'cfg': ON, 'persist': {'chain': [B1, 'old']}, 'samples': [
        s(1000, 1, 1, boot=B2), s(1800, 2, 2, boot=B2), s(1900, 3, 3, boot=B2, klog=[TXTO])]},
    {'name': 'cfg-bad-kept-default', 'cfg': {'enabled': 1, 'freeze': 3, 'min_uptime': 'x', 'max_chain': True},
     'samples': [s(400, 1, 1, klog=[TXTO])]},
    {'name': 'cfg-freeze-floor-10', 'cfg': {'enabled': True, 'freeze': 3}, 'samples': frozen_run(400, 412, every=1)},
]


def run(sc):
    st, per, out = {}, sc.get('persist'), []
    for smp in sc['samples']:
        if smp == 'reboot':
            st = {}
            out.append('reboot')
            continue
        st, per, v = W.step(st, per, smp, sc['cfg'])
        out.append({'v': v, 'persist': per})
    return out


def build():
    return {'scen': [dict(sc, out=run(sc)) for sc in SCEN],
            'cfg': [[c, W.cfg_of(c)] for c in (None, {}, {'enabled': 'yes'}, {'freeze': 0}, {'stable_uptime': 60})]}


if __name__ == '__main__':
    data = build()
    (HERE / 'ov_cases_l.json').write_text(json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True) + '\n',
                                          encoding='utf-8', newline='\n')
    print('ov_cases_l.json: %d watchdog scenarios, %d cfg' % (len(data['scen']), len(data['cfg'])))
