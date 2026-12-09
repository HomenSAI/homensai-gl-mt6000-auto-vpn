# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, stage Ф1: the enable gate (pure). Lua twin: lua/ov_gate.lua.

check(facts, allow, boot=False) -> {'code', 'ok', 'reasons': [codes]}: ONE code per real reason, the first one is the
answer (lesson D-3: a refusal names the true cause and the action that removes it; D-4: class temp = wait and repeat).
facts: {'setting': value of homensai_vpn.main.full_vpn_control, 'mark': experiment mark present, 'board', 'firmware',
        'init_sha256': sha256 of /etc/init.d/vpn-client, 'tools': {'wg', 'nft', 'proto'}, 'offload': flow offloading or MediaTek HNAT (mtkhnat.global.enable, a12-111) on,
        'auto_on': the product Auto (GL path) runs, 'journal_open': a plan/hand-off journal is open, 'gl_switching',
        'mark_conflict': stage A - foreign ip rules match marks inside the lane mask 0x00ff0000 (VPN-OWN-101)}
allow: {'boards': {board: {'firmware': [versions], 'vpn_client_sha256': [hashes]}}} - the verified list. a72c B1: the
       module ships the values READ ON THE ROUTERS (SHIPPED_ALLOW: the MT3000 stand and - a12-111, owner 01.12 «включи 6000
       в разрешенные» - the owner's MT6000 by its read-only facts of 27.11: board glinet,gl-mt6000, firmware 4.11.0, the SAME
       pinned hash of /etc/init.d/vpn-client); effective_allow() adds what the owner's gate-allow.json says. No other board
       passes: model selection never bypasses the detected hardware, and every entry is EXACT (board + firmware + hash, no
       wildcard); the other gate checks (tools, flow offloading, Auto, journals, foreign marks) apply to every board alike.
       Continuous-mode acceptance on the MT6000 stays a separate acceptance.
a72c B0: auto_running() reads the PRODUCT's real Auto state (`ubus call homensai-vpn auto_live`, else the product's own state
       files) - the uci option the gate read before was never written by the product.
boot=True (every boot and every 30 s while the mode is on, P-2): what a firmware update or a settings change can break
       under us (board/firmware/hash/tools/flow offloading); a failure there means «hand control back to GL»."""
import ov_codes

ALLOW_DEFAULT = {'boards': {}}
# a72c B1: measured on the MT3000 stand (stage V, 23.11): /tmp/sysinfo/board_name, /etc/glversion and the sha256 of
# /etc/init.d/vpn-client (the same pin the product keeps in native-audit-hashes.json - a test compares them)
# a12-111 (owner 01.12 ~15:00): the MT6000 - read on the owner's GL-MT6000 27.11 (private/mt6000-readonly-20261127/facts.txt:
# `cat /tmp/sysinfo/board_name` = glinet,gl-mt6000, `cat /etc/glversion` = 4.11.0, `sha256sum /etc/init.d/vpn-client` = the same pin)
SHIPPED_ALLOW = {'boards': {'glinet,mt3000-snand': {
    'firmware': ['4.11.0'],
    'vpn_client_sha256': ['3b751f0691202bc930b8113d7b55d0a38003369c015c672d0797723f1aa79e9a']},
    'glinet,gl-mt6000': {
    'firmware': ['4.11.0'],
    'vpn_client_sha256': ['3b751f0691202bc930b8113d7b55d0a38003369c015c672d0797723f1aa79e9a']}}}
# the pair phases of the product's Auto in which it still owns the tunnels (auto_live.py)
AUTO_PHASES = ('STARTING', 'RUNNING', 'STOPPING', 'HELD')


def C(key):
    return ov_codes.code(key)


# Fable F-M3: the facts behind each refusal; a refusal whose fact could not be read is not a confirmed refusal
FACTS = {'OWN-OFF': ('setting',), 'OWN-GATE-BOARD': ('board', 'firmware'), 'OWN-GATE-INIT-HASH': ('init_sha256',),
         'OWN-GATE-OFFLOAD': ('offload',), 'OWN-GATE-AUTO-ON': ('auto_on',), 'OWN-GATE-NO-FW': ('fw',)}
FW_BACKENDS = ('nft', 'ipt')  # a72c B7: the NAT path of the data plane (ov_exec.detect_fw)


def effective_allow(extra):
    """a72c B1: SHIPPED_ALLOW plus the boards / firmware versions / hashes of the owner's gate-allow.json (`extra`, any
    damaged shape = ignored). A fresh copy: nobody can change the shipped list through the result."""
    boards = {b: {'firmware': list(v['firmware']), 'vpn_client_sha256': list(v['vpn_client_sha256'])}
              for b, v in SHIPPED_ALLOW['boards'].items()}
    if isinstance(extra, dict) and isinstance(extra.get('boards'), dict):
        for b, v in extra['boards'].items():
            if not isinstance(b, str) or not isinstance(v, dict):
                continue
            e = boards.setdefault(b, {'firmware': [], 'vpn_client_sha256': []})
            for k in ('firmware', 'vpn_client_sha256'):
                for x in v.get(k) if isinstance(v.get(k), list) else []:
                    if isinstance(x, str) and x not in e[k]:
                        e[k].append(x)
    return {'boards': boards}


def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else 0


def auto_running(live, files):
    """a72c B0: does the PRODUCT's Auto run (or still own the tunnels)? -> True | False | None (unknown).
    live  = the parsed `ubus call homensai-vpn auto_live` or None; its auto_control {'requested': on|off|unknown,
            'pair_phase'} is the product's own verdict (auto_control.public_status + auto_live.snapshot).
    files = the product's state files when the call gave no answer: {'pair': RAM pair-auto-control.json, 'legacy': RAM
            auto-control.json, 'stop': flash native-stop.json}, each a dict, None (no such file) or False (unreadable); the same
            rule as the product (a stop at or after the start wins; a later pair request overrides)."""
    if isinstance(live, dict) and isinstance(live.get('auto_control'), dict):
        ac = live['auto_control']
        if ac.get('requested') == 'on' or ac.get('pair_phase') in AUTO_PHASES:
            return True
        return False if ac.get('requested') == 'off' else None
    if not isinstance(files, dict):
        return None
    vals = [files.get(k) for k in ('pair', 'legacy', 'stop')]
    if any(v is False or (v is not None and not isinstance(v, dict)) for v in vals):
        return None
    pair, legacy, stop = (v or {} for v in vals)
    mode = legacy.get('mode') if legacy.get('mode') in ('on', 'off') else 'off'
    stop_t = _num(stop.get('requested'))
    if stop_t >= _num(legacy.get('time')):
        mode = 'off'
    if pair.get('mode') in ('on', 'off') and _num(pair.get('time')) > stop_t:
        mode = pair['mode']
    return mode == 'on'


def confirmed(res, unread):
    """Fable F-M3: the refusal codes of res that rest only on facts that were read (unread = names of facts whose read
    failed: the command did not start, a file read failed other than «no such file»)."""
    bad = set(unread or [])
    by_code = {C(k): v for k, v in FACTS.items()}
    return [c for c in (res.get('reasons') or []) if not any(f in bad for f in by_code.get(c, ()))]


ABSENT = 'absent'  # -73 indep: /etc/init.d/vpn-client does not exist (GL's VPN removed - the module replaces it)


def check(facts, allow=None, boot=False):
    f = facts if isinstance(facts, dict) else {}
    a = allow if isinstance(allow, dict) and isinstance(allow.get('boards'), dict) else ALLOW_DEFAULT
    reasons = []
    if f.get('setting') != 'on':
        reasons.append(C('OWN-OFF'))
    if not boot and f.get('mark') is not True:
        reasons.append(C('OWN-GATE-NO-MARK'))
    b = a['boards'].get(f.get('board')) if isinstance(f.get('board'), str) else None
    if not isinstance(b, dict) or f.get('firmware') not in (b.get('firmware') or []):
        reasons.append(C('OWN-GATE-BOARD'))
    elif f.get('init_sha256') not in (b.get('vpn_client_sha256') or []) and f.get('init_sha256') != ABSENT:
        # -73 indep: a pinned hash or GL's VPN service removed entirely (ABSENT: the hand-off then never calls it)
        reasons.append(C('OWN-GATE-INIT-HASH'))
    t = f.get('tools') if isinstance(f.get('tools'), dict) else {}
    if not (t.get('wg') is True and t.get('nft') is True and t.get('proto') is True):
        reasons.append(C('OWN-GATE-TOOLS'))
    if t.get('fw', FW_BACKENDS[0]) not in FW_BACKENDS:  # a72c B7: no nft NAT and no iptables nat = no masquerade, no DNS redirect
        reasons.append(C('OWN-GATE-NO-FW'))
    if f.get('offload') is not False:  # also at boot and every 30 s while on (Nano F1-X3: offload bypasses nft)
        reasons.append(C('OWN-GATE-OFFLOAD'))
    if f.get('mark_conflict') is True:  # stage A (lesson №14): pbr & co. mark inside our lane mask 0x00ff0000
        reasons.append(C('OWN-MARK-CONFLICT'))
    if not boot:
        if f.get('auto_on') is not False:
            reasons.append(C('OWN-GATE-AUTO-ON'))
        if f.get('journal_open') is True or f.get('gl_switching') is True:
            reasons.append(C('OWN-GATE-BUSY'))
    if reasons:
        return {'code': reasons[0], 'ok': False, 'reasons': reasons}
    return {'code': C('OWN-GATE-OK'), 'ok': True, 'reasons': []}


# a12-108 fw (owner 29.11 20:02 «what happens when the router firmware is upgraded?» / 20:13 «a module that at boot after a firmware
# update checks whether our program is compatible with the new firmware; if not - an error is shown and we cannot work on it»): THE
# FIRMWARE COMPATIBILITY CHECK. The same verified list and the same rules as check() (board + GL version, the pinned hash of GL's
# vpn-client script, wg / nft / the WireGuard protocol) - only the firmware-bound refusals; the setting, Auto, offload and foreign marks
# are not the firmware. The fingerprint (FP_KEYS) is kept on flash (<conf>/fw-compat.json, kept by a firmware upgrade with «keep
# settings») so the next check knows the firmware CHANGED. A fact that cannot be read is a refusal here (never «compatible» blind).
# The list itself: SHIPPED_ALLOW (+ the owner's gate-allow.json, effective_allow); fw-compat.json of the package is the same list for
# the shell (the kit, the stand) - router/ownvpn/tests/test_ov_fw108.py pins both.
FP_KEYS = ('board', 'firmware', 'build', 'kernel', 'init_sha256')
FP_NAMES = {'init_sha256': 'vpn_client'}  # the plain word of a changed key in the code line / the page
FW_READ = ('board', 'firmware', 'init_sha256')  # the facts a verdict rests on (unread = incompatible)


def fw_compat(facts, allow=None, seen=None, used=False):
    """facts {board, firmware, build, kernel, init_sha256, tools: {wg, nft, proto}, unread: [names]}, allow = effective_allow(..),
    seen = the facts of the last check (None = none on flash), used = the module was used on this router (its mode file exists)
    -> {'state': ok | changed-ok | incompatible, 'code', 'why': [board | firmware | vpn_client | tools | unread], 'changed': [names],
        'relevant': the board is a module board or the module was used here (an incompatible state is shown to the owner only then)}."""
    f = facts if isinstance(facts, dict) else {}
    a = allow if isinstance(allow, dict) and isinstance(allow.get('boards'), dict) else ALLOW_DEFAULT
    g = check({'setting': 'on', 'mark': True, 'board': f.get('board'), 'firmware': f.get('firmware'),
               'init_sha256': f.get('init_sha256'), 'tools': f.get('tools'), 'offload': False}, a, True)
    why = []
    for r in g['reasons']:
        if r == C('OWN-GATE-BOARD'):
            why.append('firmware' if isinstance(f.get('board'), str) and f['board'] in a['boards'] else 'board')
        elif r == C('OWN-GATE-INIT-HASH'):
            why.append('vpn_client')
        elif r == C('OWN-GATE-TOOLS'):
            why.append('tools')
    unread = [x for x in (f.get('unread') or []) if x in FW_READ]
    if unread or not isinstance(f.get('board'), str) or not isinstance(f.get('firmware'), str):
        why.append('unread')
    s = seen if isinstance(seen, dict) else None
    changed = [FP_NAMES.get(k, k) for k in FP_KEYS if s is not None and s.get(k) != f.get(k)]
    relevant = bool(used) or (isinstance(f.get('board'), str) and f['board'] in a['boards'])
    if why:
        return {'state': 'incompatible', 'code': C('OWN-FW-INCOMPATIBLE'), 'why': why, 'changed': changed, 'relevant': relevant}
    if changed:
        return {'state': 'changed-ok', 'code': C('OWN-FW-CHANGED-OK'), 'why': [], 'changed': changed, 'relevant': relevant}
    return {'state': 'ok', 'code': C('OWN-FW-OK'), 'why': [], 'changed': [], 'relevant': relevant}
