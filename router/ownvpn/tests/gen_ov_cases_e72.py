# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Generates router/ownvpn/tests/ov_cases_e72.json: the shared cases of a12-72e (owner 24.11 08:20 «что в GL мешает - забирай себе, в GL
отключай, оптимизируй»; private/ownvpn/DECISION-GL-TAKEOVER-20261124.ru.md, inventory private/ownvpn/TAKEOVER-72E.ru.md). PURE function
calls {fn, args} of the Python reference; tests/ov_driver_e72.lua replays them on the Lua twin, test_ov_e72.py compares.
  plan.gl_backup / gl_rtp        the copy records GL's route policy (route_policy.global.enabled = '1') and the marker vpn-client-booted
  plan.gl_off_steps              the hand-off takes the route policy LAST, by GL's own switch (RTP_OFF, its undo rebuilds it)
  plan.gl_restore_steps          the return puts the option and the marker back BEFORE `vpn-client start`
  plan.gl_taken / gl_drift / gl_heal_steps / gl_take_state / gl_diff   VPN-OWN-156 / the healer (157) / the observer / «GL before == after» (158)
  exec.cmd_timeout               the rtp2.sh step gets the GL deadline
Run: python router/ownvpn/tests/gen_ov_cases_e72.py   (rewrites ov_cases_e72.json; review the diff)."""
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / '../files/usr/lib/homensai-ov/py'))
import ov_exec  # noqa: E402
import ov_plan  # noqa: E402


def steps_of(plan):
    """The comparable part of a plan (argv, stdin reference, undo, phase, wait) - the teardown of an empty kernel is empty."""
    return {'code': plan['code'], 'texts': plan['texts'],
            'steps': [{k: s.get(k) for k in ('n', 'phase', 'kind', 'argv', 'stdin', 'undo', 'wait', 'ifaces', 'any_of', 'late_default')}
                      for s in plan['steps']]}


FN = {
    'plan.gl_backup': ov_plan.gl_backup,
    'plan.gl_rtp': ov_plan.gl_rtp,
    'plan.gl_off_steps': lambda b: steps_of(ov_plan.gl_off_steps(b)),
    'plan.gl_restore_steps': lambda b, interrupted: steps_of(ov_plan.gl_restore_steps(b, {}, interrupted)),
    'plan.gl_taken': ov_plan.gl_taken,
    'plan.gl_drift': ov_plan.gl_drift,
    'plan.gl_heal_steps': ov_plan.gl_heal_steps,
    'plan.gl_take_state': ov_plan.gl_take_state,
    'plan.gl_diff': ov_plan.gl_diff,
    'plan.rtp_scripts': lambda: {'off': ov_plan.RTP_OFF, 'on_run': ov_plan.rtp_on(True, True), 'on_mark': ov_plan.rtp_on(True, False),
                                 'on_nomark': ov_plan.rtp_on(False, True)},
    'plan.gl_heal_wait': ov_plan.gl_heal_wait,
    'exec.cmd_timeout': ov_exec.cmd_timeout,
}

NET = [{'.name': 'wgclient1', '.type': 'interface', 'proto': 'wgclient'},
       {'.name': 'wgclient2', '.type': 'interface', 'proto': 'wgclient', 'auto': '1'},
       {'.name': 'ovpnclient1', '.type': 'interface', 'proto': 'ovpnclient', 'auto': '0'},
       {'.name': 'lan', '.type': 'interface', 'proto': 'static'}]
LINKS = ['S95vpn-client', 'K10vpn-client', 'S99homensai-vpn']
UP = ['wgclient2', 'ovpnclient1']
RTP = {'enabled': '1', 'booted': True}


def backup(rtp=RTP, hotplug=True, links=LINKS, up=UP):
    return ov_plan.gl_backup(NET, links, up, hotplug, rtp)


B = backup()
B_NOBOOT = backup({'enabled': '1', 'booted': False})
B_OLD = {k: v for k, v in backup(None).items()}  # a copy of -72d: no 'rtp' key
B_OLD_NOHP = {k: v for k, v in B_OLD.items() if k != 'hotplug'}  # an even older copy: no hotplug key either
B_NOLINKS = backup(links=[], up=[])

F_OFF = {'hotplug': False, 'links': [], 'rp': '0', 'booted': False,
         'auto': {'wgclient1': '0', 'wgclient2': '0', 'ovpnclient1': '0'}}
F_BACK = {'hotplug': True, 'links': ['K10vpn-client', 'S95vpn-client'], 'rp': '1', 'booted': True, 'auto': None}
F_GL = {'hotplug': True, 'links': ['K10vpn-client', 'S95vpn-client'], 'rp': '1', 'booted': True,
        'auto': {'wgclient1': None, 'wgclient2': '1', 'ovpnclient1': '0'}}


def case(name, fn, *args):
    return {'name': name, 'fn': fn, 'args': list(args)}


CASES = [
    case('backup-takes-the-route-policy-when-on', 'plan.gl_backup', NET, LINKS, UP, True, RTP),
    case('backup-marker-absent', 'plan.gl_backup', NET, LINKS, UP, True, {'enabled': '1', 'booted': False}),
    case('backup-policy-off-nothing-to-take', 'plan.gl_backup', NET, LINKS, UP, True, {'enabled': '0', 'booted': True}),
    case('backup-policy-option-absent', 'plan.gl_backup', NET, LINKS, UP, True, {'enabled': None, 'booted': True}),
    case('backup-policy-foreign-value', 'plan.gl_backup', NET, LINKS, UP, True, {'enabled': 'yes', 'booted': True}),
    case('backup-setting-off-no-rtp', 'plan.gl_backup', NET, LINKS, UP, False, None),
    case('rtp-of-a-copy', 'plan.gl_rtp', B),
    case('rtp-of-an-old-copy', 'plan.gl_rtp', B_OLD),
    case('rtp-damaged', 'plan.gl_rtp', dict(B, rtp={'enabled': '1', 'booted': 'yes'})),
    case('rtp-scripts', 'plan.rtp_scripts'),
    case('off-steps-route-policy-last', 'plan.gl_off_steps', B),
    case('off-steps-marker-absent', 'plan.gl_off_steps', B_NOBOOT),
    case('off-steps-old-copy-as-72d', 'plan.gl_off_steps', B_OLD),
    case('off-steps-oldest-copy', 'plan.gl_off_steps', B_OLD_NOHP),
    case('off-steps-no-links', 'plan.gl_off_steps', B_NOLINKS),
    case('restore-steps-route-policy-before-start', 'plan.gl_restore_steps', B, False),
    case('restore-steps-marker-absent', 'plan.gl_restore_steps', B_NOBOOT, True),
    case('restore-steps-old-copy-as-72d', 'plan.gl_restore_steps', B_OLD, False),
    case('taken-all', 'plan.gl_taken', B),
    case('taken-old-copy', 'plan.gl_taken', B_OLD),
    case('taken-nothing-up', 'plan.gl_taken', B_NOLINKS),
    case('drift-none', 'plan.gl_drift', B, F_OFF),
    case('drift-everything-back', 'plan.gl_drift', B, F_BACK),
    case('drift-only-the-marker', 'plan.gl_drift', B, dict(F_OFF, booted=True)),
    case('drift-route-policy-not-taken', 'plan.gl_drift', B_OLD, F_BACK),
    case('drift-oldest-copy-hotplug', 'plan.gl_drift', B_OLD_NOHP, dict(F_OFF, hotplug=True)),
    case('drift-links-gl-enabled-them', 'plan.gl_drift', B_NOLINKS, dict(F_OFF, links=['S95vpn-client'])),
    case('drift-unread-is-no-drift', 'plan.gl_drift', B, {'hotplug': None, 'links': None, 'rp': None, 'booted': None}),
    case('drift-not-a-dict', 'plan.gl_drift', B, None),
    case('heal-steps-all', 'plan.gl_heal_steps', ['hotplug', 'links', 'rtp']),
    case('heal-steps-marker', 'plan.gl_heal_steps', ['marker']),
    case('heal-steps-none', 'plan.gl_heal_steps', []),
    case('heal-wait-first', 'plan.gl_heal_wait', 1, 60),
    case('heal-wait-third', 'plan.gl_heal_wait', 3, 60),
    case('heal-wait-capped', 'plan.gl_heal_wait', 9, 60),
    case('heal-wait-lab', 'plan.gl_heal_wait', 1, 5),
    case('state-all-off', 'plan.gl_take_state', B, F_OFF),
    case('state-all-back', 'plan.gl_take_state', B, F_BACK),
    case('state-unread', 'plan.gl_take_state', B, {}),
    case('state-old-copy', 'plan.gl_take_state', B_OLD, F_OFF),
    case('diff-exactly-as-before', 'plan.gl_diff', B, F_GL),
    case('diff-route-policy-and-marker-not-back', 'plan.gl_diff', B, dict(F_GL, rp='0', booted=False)),
    case('diff-marker-absent-before-and-after', 'plan.gl_diff', B_NOBOOT, dict(F_GL, booted=False)),
    case('diff-marker-created-though-absent-before', 'plan.gl_diff', B_NOBOOT, F_GL),
    case('diff-auto-and-links', 'plan.gl_diff', B, dict(F_GL, links=['S95vpn-client'], auto={'wgclient1': '0', 'wgclient2': '1',
                                                                                              'ovpnclient1': '0'})),
    case('diff-hotplug-not-back', 'plan.gl_diff', B, dict(F_GL, hotplug=False)),
    case('diff-unread-auto-is-a-diff', 'plan.gl_diff', B, dict(F_GL, auto=None)),
    case('diff-old-copy-route-policy-not-judged', 'plan.gl_diff', B_OLD, dict(F_GL, rp='0', booted=False)),
    case('timeout-route-policy-step', 'exec.cmd_timeout', ['sh', '-c', ov_plan.RTP_OFF]),
    case('timeout-route-policy-undo', 'exec.cmd_timeout', ['sh', '-c', ov_plan.rtp_on(True, True)]),
    case('timeout-marker-only-stays-short', 'exec.cmd_timeout', ['sh', '-c', 'rm -f ' + ov_plan.GL_BOOTED]),
    case('timeout-hotplug-move-stays-short', 'exec.cmd_timeout', ov_plan.gl_heal_steps(['hotplug'])[0]),
]


def build():
    out = []
    for c in CASES:
        res = FN[c['fn']](*c['args'])
        out.append(dict(c, out=json.loads(json.dumps(res))))
    return {'cases': out}


if __name__ == '__main__':
    data = build()
    (HERE / 'ov_cases_e72.json').write_text(json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True) + '\n',
                                            encoding='utf-8', newline='\n')
    print('ov_cases_e72.json: %d cases' % len(data['cases']))
