# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Generates router/ownvpn/tests/ov_cases_d72.json: the shared cases of a12-72d (the findings O1-O6 of the first real stage V run of the
own VPN module on the MT3000, private/ownvpn/stage-v-72c/REPORT.ru.md). PURE function calls {fn, args} of the Python reference;
tests/ov_driver_d72.lua replays them on the Lua twin, test_ov_d72.py compares.
  O1/O2  kernel.ipt_meta / kernel.observe       the filter + raw chains (HV_OV_FWD, HV_OV_RAW) are part of «hooked»; plan.ipt_scripts
  O3     health.chrony_synced / wall_plausible  GL runs chrony: the clock-synchronised fact comes from `chronyc tracking`
  O4     exec.cmd_timeout                       GL's own service commands get 120 s
  O6     ctl.after                              a just failed, not judged server is skipped for `cool` seconds
Run: python router/ownvpn/tests/gen_ov_cases_d72.py   (rewrites ov_cases_d72.json; review the diff)."""
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / '../files/usr/lib/homensai-ov/py'))
sys.path.insert(0, str(HERE))
import gen_ov_cases_c72 as G  # noqa: E402
import ov_ctl  # noqa: E402
import ov_exec  # noqa: E402
import ov_health  # noqa: E402
import ov_kernel  # noqa: E402
import ov_plan  # noqa: E402

HOOKED = G.IPT_HOOKED


def ipt_scripts():
    return {'hooks': ov_plan.IPT_HOOKS, 'unhook': ov_plan.IPT_UNHOOK, 'delete': ov_plan.IPT_DELETE, 'remove': ov_plan.IPT_REMOVE}


FN = {
    'kernel.ipt_meta': ov_kernel.ipt_meta,
    'kernel.observe': ov_kernel.observe,
    'plan.ipt_scripts': ipt_scripts,
    'health.chrony_synced': lambda t: ov_health.chrony_synced(t),
    'health.wall_plausible': lambda w: ov_health.wall_plausible(w),
    'exec.cmd_timeout': ov_exec.cmd_timeout,
    'ctl.after': ov_ctl.after,
}

CHRONY_OK = """Reference ID    : A29FC87B (a29fc87b.example)
Stratum         : 3
Ref time (UTC)  : Tue Nov 24 03:00:00 2026
System time     : 0.000012 seconds fast of NTP time
Leap status     : Normal
"""
CHRONY_NOT = CHRONY_OK.replace('A29FC87B (a29fc87b.example)', '00000000 ()').replace('Stratum         : 3', 'Stratum         : 0').replace(
    'Leap status     : Normal', 'Leap status     : Not synchronised')
CHRONY_STRAT16 = CHRONY_OK.replace('Stratum         : 3', 'Stratum         : 16')
CHRONY_LEAP_INS = CHRONY_OK.replace('Leap status     : Normal', 'Leap status     : Insert second')

NO_FWD_OVW2 = ''.join(l + '\n' for l in HOOKED.split('\n') if l and not ('HV_OV_FWD' in l and 'ovw2' in l))
NO_RAW_RULE = ''.join(l + '\n' for l in HOOKED.split('\n') if l and not l.startswith('-A HV_OV_RAW '))
NO_FWD_JUMP = HOOKED.replace('-A FORWARD -j HV_OV_FWD\n', '')
NO_RAW_JUMP = HOOKED.replace('-A PREROUTING -j HV_OV_RAW\n', '')
NO_RAW_CHAIN = ''.join(l + '\n' for l in HOOKED.split('\n') if l and 'HV_OV_RAW' not in l)
DUPLICATED = HOOKED + HOOKED  # three tables read one after the other in a fake can repeat lines: still one set of facts


def obs(ipt):
    return ('kernel.observe', {'wg': '', 'addr': '[]', 'routes': '[]', 'rules': '[]', 'nft': G.LIST_ONE, 'ipt': ipt}, G.MODEL, {},
            {'nft_texts': [G.CANON], 'peers': []})


def case(name, fn, *args):
    return {'name': name, 'fn': fn, 'args': list(args)}


FAIL_ACTION = {'do': 'server', 'tunnel': 't1', 'server': 's2', 'failed_now': True}
CASES = [
    # O1/O2: the four chains + four jumps and the content of the filter / raw chains
    case('ipt-meta-four-chains', 'kernel.ipt_meta', HOOKED),
    case('ipt-meta-fwd-jump-missing', 'kernel.ipt_meta', NO_FWD_JUMP),
    case('ipt-meta-raw-jump-missing', 'kernel.ipt_meta', NO_RAW_JUMP),
    case('ipt-meta-raw-chain-missing', 'kernel.ipt_meta', NO_RAW_CHAIN),
    case('ipt-meta-one-tunnel-without-forward-rules', 'kernel.ipt_meta', NO_FWD_OVW2),
    case('ipt-meta-no-raw-accept-rule', 'kernel.ipt_meta', NO_RAW_RULE),
    case('ipt-meta-repeated-text', 'kernel.ipt_meta', DUPLICATED),
    case('observe-ipt-four-chains-recognised', *obs(HOOKED)),
    case('observe-ipt-forward-rule-missing-is-drift', *obs(NO_FWD_OVW2)),
    case('observe-ipt-raw-accept-missing-is-drift', *obs(NO_RAW_RULE)),
    case('observe-ipt-fwd-jump-missing', *obs(NO_FWD_JUMP)),
    case('observe-ipt-raw-jump-missing', *obs(NO_RAW_JUMP)),
    case('plan-ipt-scripts', 'plan.ipt_scripts'),
    # O3
    case('chrony-synced', 'health.chrony_synced', CHRONY_OK),
    case('chrony-not-synchronised', 'health.chrony_synced', CHRONY_NOT),
    case('chrony-stratum-16', 'health.chrony_synced', CHRONY_STRAT16),
    case('chrony-leap-second-still-synced', 'health.chrony_synced', CHRONY_LEAP_INS),
    case('chrony-not-a-chrony-answer', 'health.chrony_synced', 'chronyc: command not found\n'),
    case('chrony-not-a-string', 'health.chrony_synced', None),
    case('wall-plausible-after', 'health.wall_plausible', ov_health.PLAUSIBLE_WALL + 1),
    case('wall-implausible-before', 'health.wall_plausible', ov_health.PLAUSIBLE_WALL - 1),
    case('wall-implausible-not-a-number', 'health.wall_plausible', 'x'),
    # O4
    case('timeout-vpn-client-start', 'exec.cmd_timeout', ['/etc/init.d/vpn-client', 'start']),
    case('timeout-vpn-client-enable', 'exec.cmd_timeout', ['/etc/init.d/vpn-client', 'enable']),
    case('timeout-ubus-up', 'exec.cmd_timeout', ['ubus', 'call', 'network.interface.wgclient1', 'up']),
    case('timeout-ubus-down', 'exec.cmd_timeout', ['ubus', 'call', 'network.interface.ovpnclient1', 'down']),
    case('timeout-ubus-status-stays-short', 'exec.cmd_timeout', ['ubus', 'call', 'network.interface.wgclient1', 'status']),
    case('timeout-ifup', 'exec.cmd_timeout', ['/sbin/ifup', 'wgclient1']),
    case('timeout-nft-stays-short', 'exec.cmd_timeout', ['nft', 'list', 'table', 'inet', 'homensai_ov']),
    case('timeout-empty', 'exec.cmd_timeout', []),
    # O6
    case('after-failed-not-judged-is-skipped', 'ctl.after', {}, FAIL_ACTION, None, 100, None),
    case('after-not-judged-without-failure-is-not-skipped', 'ctl.after', {}, dict(FAIL_ACTION, failed_now=False), None, 100, None),
    case('after-failed-not-judged-restart-is-not-a-server-skip', 'ctl.after', {}, {'do': 'restart', 'tunnel': 't1', 'failed_now': True},
         None, 100, None),
]


def build():
    out = []
    for c in CASES:
        res = FN[c['fn']](*c['args'])
        out.append(dict(c, out=json.loads(json.dumps(res))))
    return {'cases': out}


if __name__ == '__main__':
    data = build()
    (HERE / 'ov_cases_d72.json').write_text(json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True) + '\n',
                                            encoding='utf-8', newline='\n')
    print('ov_cases_d72.json: %d cases' % len(data['cases']))
