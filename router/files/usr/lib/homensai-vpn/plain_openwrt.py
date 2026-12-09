# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Plain (stock) OpenWrt 21.02+ without GL.iNet firmware (ROADMAP "Still separate" item 7).

Python twin of lua/plain_openwrt.lua: the same rules on the same shared cases (router/tests/plain_openwrt_cases.json).
The Lua side is primary: inventory.lua reads the channels and plain_channel.lua runs the page buttons; this module is the
fallback agent.py uses when Lua cannot answer (and the reader of `uci show` text, which Lua does not need).

platform(read)            'gl' (an /etc/glversion with text), 'plain-openwrt' (an OpenWrt /etc/openwrt_release without
                          it) or 'unknown'; on 'gl' nothing here is used, so every GL.iNet path stays unchanged
release(text)             DISTRIB_RELEASE of /etc/openwrt_release or None
channels(network, openvpn, facts)
                          WireGuard: netifd interfaces with proto 'wireguard' (peers: sections 'wireguard_<interface>',
                          counted only: no key, endpoint or allowed IPs leave this function); OpenVPN: client instances of
                          /etc/config/openvpn, mapped to the netifd interface whose device/ifname is the exact tun/tap device
plan(row, action)         argv steps for 'up', 'down', 'bring-up' or (None, code)
request(body, platform, rows)
                          the checked row and steps of one page request, or (None, code)
device_binding(device, answers, ifindex)
                          the device-only probe binding of a plain OpenWrt tunnel (no fwmark rule there)
parse_uci_show(text)      `uci -q show <config>` text -> the section list uci:foreach gives Lua
openvpn_facts(sections)   the 'dev' line of each instance's own config file (only that line is read)
run(body)                 the fallback of plain_channel.lua: read, check, lock, run the steps
"""
import json
import os
import re
import subprocess
import time

GL = 'gl'
PLAIN = 'plain-openwrt'
UNKNOWN = 'unknown'
ACTIONS = ('up', 'down', 'bring-up', 'remove')
OPENVPN_INIT = '/etc/init.d/openvpn'
IMPORT_DIR = '/etc/openvpn'
OPENVPN_SAMPLES = ('sample_server', 'sample_client', 'custom_config')
WORD = re.compile(r'^[A-Za-z0-9_.-]+$')
PROFILE = re.compile(r'^[A-Za-z0-9_.:-]{1,96}$')
LOCK = '/var/run/homensai-vpn/plain-channel.lock'
LOCK_STALE = 120
STEP_TIMEOUT = 25


def word(value, limit=64):
    return isinstance(value, str) and 1 <= len(value) <= limit and WORD.fullmatch(value) is not None


def _text(value):
    if isinstance(value, list):
        value = value[0] if value else None
    return value if isinstance(value, str) else None


def platform(read):
    glv = read('/etc/glversion')
    if isinstance(glv, str) and glv.strip():
        return GL
    release = read('/etc/openwrt_release')
    if not isinstance(release, str):
        return UNKNOWN
    for line in release.split('\n'):
        m = re.fullmatch(r'''DISTRIB_ID=['"]?([^'"]*)['"]?\s*''', line)
        if m:
            return PLAIN if m.group(1) == 'OpenWrt' else UNKNOWN
    return UNKNOWN


def release(content):
    if not isinstance(content, str):
        return None
    for line in content.split('\n'):
        m = (re.fullmatch(r"DISTRIB_RELEASE='([^']*)'\s*", line) or re.fullmatch(r'DISTRIB_RELEASE="([^"]*)"\s*', line)
             or re.fullmatch(r'DISTRIB_RELEASE=(\S+)\s*', line))
        if m:
            v = m.group(1)
            return v if 1 <= len(v) <= 32 and re.fullmatch(r'[A-Za-z0-9._+~-]+', v) else None
    return None


def _admin_state(disabled):
    if disabled is None or disabled == '0':
        return 'enabled'
    if disabled == '1':
        return 'disabled'
    return 'unknown'


def _devices_of(s):
    out = []
    for key in ('device', 'ifname'):
        v = s.get(key)
        if isinstance(v, str):
            out.extend(v.split())
        elif isinstance(v, list):
            out.extend(item for item in v if isinstance(item, str))
    return out


def _exact_device(dev):
    return word(dev, 15) and dev not in ('tun', 'tap')


def _own_interface(sec, name, dev):
    """a12-5: the netifd section `name` is exactly the inert interface "Add a VPN channel" wrote for the OpenVPN instance
    `name` (vpn_import.plan: network.<name>=interface, proto none, device tun_<name>|tap_<name>) and nothing else: no
    other option, the device the instance uses. A section of the same name with any other shape is somebody else's
    (a name collision) and Remove never deletes it. Lua twin: plain_openwrt.lua own_interface."""
    if not isinstance(sec, dict) or sec.get('.type') != 'interface' or sec.get('.name') != name or sec.get('proto') != 'none':
        return False
    if any(not key.startswith('.') and key not in ('proto', 'device') for key in sec):
        return False
    return dev in ('tun_' + name, 'tap_' + name) and sec.get('device') == dev


def channels(network, openvpn, facts=None):
    network = network if isinstance(network, list) else []
    openvpn = openvpn if isinstance(openvpn, list) else []
    facts = facts if isinstance(facts, dict) else {}
    rows = []
    peers = {}
    for s in network:
        kind = s.get('.type')
        m = re.fullmatch(r'wireguard_(.+)', kind, re.S) if isinstance(kind, str) else None
        if m:
            entry = peers.setdefault(m.group(1), {'count': 0, 'active': 0, 'name': None, 'sections': [], 'ours': True})
            entry['count'] += 1
            # item 159 F-15: "Add a VPN channel" names its peers <interface>_peer<k> and never routes AllowedIPs
            entry['sections'].append(s.get('.name'))
            if s.get('.name') != '%s_peer%d' % (m.group(1), entry['count']) or s.get('route_allowed_ips') != '0':
                entry['ours'] = False
            if s.get('disabled') != '1':
                entry['active'] += 1
                d = _text(s.get('description'))
                if entry['name'] is None and d:
                    entry['name'] = d
    by_device = {}
    by_name = {}
    for s in network:
        if s.get('.type') == 'interface' and s.get('proto') != 'wireguard' and word(s.get('.name')):
            by_name.setdefault(s['.name'], s)
            for dev in _devices_of(s):
                if dev not in by_device:
                    by_device[dev] = s['.name']
                elif by_device[dev] != s['.name']:
                    by_device[dev] = False
    for s in network:
        iface = s.get('.name')
        if s.get('.type') == 'interface' and s.get('proto') == 'wireguard' and word(iface, 15):
            p = peers.get(iface, {'active': 0, 'name': None})
            row = {'id': 'wireguard:' + iface, 'section': iface, 'protocol': 'wireguard',
                   'name': (p.get('name') or iface)[:64], 'group_id': '', 'profile_id': iface,
                   'vendor_profile_group_id': None, 'vendor_tunnel_id': 'wireguard:' + iface, 'interface': iface,
                   'administrative_state': _admin_state(s.get('disabled')), 'platform': PLAIN, 'source': 'netifd',
                   'peers': p['active'],
                   'imported': bool(p.get('count')) and p.get('ours') is True and all(word(x) for x in p.get('sections', []))}
            if row['imported']:
                row['peer_sections'] = list(p['sections'])
            if p['active'] == 0:
                row['notice'] = 'PLAIN-WG-NO-PEER'
            rows.append(row)
    for s in openvpn:
        name = s.get('.name')
        fact = facts.get(name) if isinstance(facts.get(name), dict) else {}
        server = (s.get('mode') == 'server' or s.get('server') is not None or s.get('server_bridge') is not None
                  or fact.get('server') is True)
        sample = name in OPENVPN_SAMPLES and s.get('enabled') != '1'
        if s.get('.type') == 'openvpn' and word(name) and not server and not sample:
            dev = _text(s.get('dev')) or fact.get('dev')
            iface = by_device.get(dev) if _exact_device(dev) else None
            if iface is False:
                iface = None
            enabled = s.get('enabled')
            state = 'enabled' if enabled == '1' else 'disabled' if enabled in (None, '0') else 'unknown'
            row = {'id': 'openvpn:' + name, 'section': name, 'protocol': 'openvpn', 'name': name, 'group_id': '',
                   'profile_id': name, 'vendor_profile_group_id': None,
                   'vendor_tunnel_id': 'openvpn:' + iface if iface else None, 'interface': iface,
                   'administrative_state': state, 'platform': PLAIN, 'source': 'openvpn',
                   'imported': s.get('config') == IMPORT_DIR + '/homensai_%s.ovpn' % name}
            if not iface:
                row['notice'] = 'PLAIN-OVPN-NO-INTERFACE'
            elif row['imported'] and iface == name and _own_interface(by_name.get(name), name, dev):
                row['own_interface'] = True
            rows.append(row)
    return rows


def plan(row, action):
    if action not in ACTIONS:
        return None, 'PLAIN-CHANNEL-ACTION'
    if not isinstance(row, dict):
        return None, 'PLAIN-CHANNEL-UNKNOWN-PROFILE'
    if action == 'remove':
        return _remove_plan(row)
    if row.get('administrative_state') == 'disabled' and action != 'down':
        return None, 'PLAIN-CHANNEL-DISABLED'
    if row.get('protocol') == 'wireguard':
        if not word(row.get('interface'), 15):
            return None, 'PLAIN-CHANNEL-NO-INTERFACE'
        obj = 'network.interface.' + row['interface']
        up, down = ['ubus', 'call', obj, 'up'], ['ubus', 'call', obj, 'down']
        return ([up] if action == 'up' else [down] if action == 'down' else [down, up]), None
    if row.get('protocol') == 'openvpn':
        if not word(row.get('section')):
            return None, 'PLAIN-CHANNEL-UNKNOWN-PROFILE'
        verb = 'start' if action == 'up' else 'stop' if action == 'down' else 'restart'
        return [[OPENVPN_INIT, verb, row['section']]], None
    return None, 'PLAIN-CHANNEL-UNKNOWN-PROFILE'


def _remove_plan(row):
    """Item 159 F-15: Remove only a channel "Add a VPN channel" created (row['imported']); any other channel is refused
    (the page offers the button for imported channels only; LuCI removes the others). Lua twin: plain_openwrt.lua."""
    if not row.get('imported'):
        return None, 'PLAIN-CHANNEL-ACTION'
    reload = ['ubus', 'call', 'network', 'reload']
    if row.get('protocol') == 'wireguard':
        iface, sections = row.get('interface'), row.get('peer_sections')
        if not word(iface, 15) or not isinstance(sections, list) or not all(word(x) for x in sections):
            return None, 'PLAIN-CHANNEL-NO-INTERFACE'
        return ([['ubus', 'call', 'network.interface.' + iface, 'down']] + [['uci', 'delete', 'network.' + x] for x in sections]
                + [['uci', 'delete', 'network.' + iface], ['uci', 'commit', 'network'], reload]), None
    if row.get('protocol') == 'openvpn':
        name = row.get('section')
        if not word(name, 11) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]*', name):
            return None, 'PLAIN-CHANNEL-UNKNOWN-PROFILE'
        steps = [[OPENVPN_INIT, 'stop', name], ['uci', 'delete', 'openvpn.' + name], ['uci', 'commit', 'openvpn']]
        # a12-5: network.<name> only when channels() proved it is the interface our import wrote (a same-named section of
        # the owner's stays; the OpenVPN instance and our files are still removed)
        if row.get('own_interface') is True and row.get('interface') == name:
            steps += [['uci', 'delete', 'network.' + name], ['uci', 'commit', 'network']]
        return steps + [['rm', '-f', '%s/homensai_%s.ovpn' % (IMPORT_DIR, name), '%s/homensai_%s.auth' % (IMPORT_DIR, name)],
                        reload], None
    return None, 'PLAIN-CHANNEL-UNKNOWN-PROFILE'


def device_binding(device, answers, ifindex):
    """The probe binding of a plain OpenWrt tunnel: device-bound only (stock OpenWrt has no per-tunnel fwmark rule).

    answers: the decoded `ip -4 -j route get <target> oif <device>` of every probe target; each must leave through the
    device. mark 0 = no mark, table '254' = main. Auto never accepts such a binding (it needs mark > 0): monitoring only."""
    if not word(device, 15):
        return {'code': 'ROUTE-001'}
    if not isinstance(answers, list) or not answers:
        return {'code': 'ROUTE-001', 'device': device}
    for answer in answers:
        if not isinstance(answer, list) or len(answer) != 1 or not isinstance(answer[0], dict) or answer[0].get('dev') != device:
            return {'code': 'ROUTE-001', 'device': device}
    if type(ifindex) is not int or ifindex <= 0:
        return {'code': 'CHECK-001', 'device': device}
    return {'code': None, 'device': device, 'mark': 0, 'table': '254', 'ifindex': ifindex}


def request(body, platform_, rows):
    if platform_ == GL:
        return None, 'PLAIN-CHANNEL-GL-FIRMWARE'
    if platform_ != PLAIN:
        return None, 'PLAIN-CHANNEL-PLATFORM-UNKNOWN'
    if not isinstance(body, dict) or not isinstance(body.get('profile'), str) or not isinstance(body.get('action'), str):
        return None, 'PLAIN-CHANNEL-REQUEST'
    if body['action'] not in ACTIONS:
        return None, 'PLAIN-CHANNEL-ACTION'
    if not PROFILE.fullmatch(body['profile']):
        return None, 'PLAIN-CHANNEL-REQUEST'
    found = None
    for row in rows if isinstance(rows, list) else []:
        if row.get('id') == body['profile']:
            found = row
    if found is None:
        return None, 'PLAIN-CHANNEL-UNKNOWN-PROFILE'
    steps, code = plan(found, body['action'])
    if steps is None:
        return None, code
    return {'row': found, 'steps': steps}, None


def _unquote(raw):
    """One `uci show` value: 'a' 'b' (a list) or 'it'\\''s' (an escaped quote)."""
    items = []
    i, n = 0, len(raw)
    while i < n:
        while i < n and raw[i] == ' ':
            i += 1
        if i >= n:
            break
        buf = []
        while i < n and raw[i] != ' ':
            if raw[i] == "'":
                j = raw.find("'", i + 1)
                if j < 0:
                    raise ValueError('unterminated uci value')
                buf.append(raw[i + 1:j])
                i = j + 1
            elif raw[i] == '\\' and i + 1 < n:
                buf.append(raw[i + 1])
                i += 2
            else:
                buf.append(raw[i])
                i += 1
        items.append(''.join(buf))
    return items


def parse_uci_show(text):
    """`uci -q show <config>` -> [{'.name', '.type', option: str | [str]}] in file order (lists: more than one value)."""
    sections, index = [], {}
    for line in (text or '').split('\n'):
        if not line or '=' not in line:
            continue
        key, raw = line.split('=', 1)
        parts = key.split('.')
        if len(parts) == 2:
            name = parts[1]  # an anonymous section as uci prints it: @type[n]
            sec = {'.name': name, '.type': raw.strip("'")}
            index[name] = sec
            sections.append(sec)
        elif len(parts) == 3 and parts[1] in index:
            values = _unquote(raw)
            index[parts[1]][parts[2]] = values[0] if len(values) == 1 else values
    return sections


def openvpn_facts(sections, read=None, limit=65536):
    """The 'dev' (and a server mode) of each instance's own config file; only those lines are looked at."""
    read = read or _read
    facts = {}
    for s in sections:
        path = _text(s.get('config'))
        name = s.get('.name')
        if not word(name) or not path or not re.fullmatch(r'/etc/openvpn/[A-Za-z0-9_.-]{1,96}', path):
            continue
        content = read(path, limit)
        if not isinstance(content, str):
            continue
        fact = {}
        for line in content.split('\n'):
            m = re.match(r'\s*dev\s+(\S+)', line)
            if m and 'dev' not in fact:
                fact['dev'] = m.group(1)
            if re.match(r'\s*(server(\s|$)|server-bridge|mode\s+server)', line):
                fact['server'] = True
        facts[name] = fact
    return facts


def _read(path, limit=65536):
    try:
        if os.path.islink(path):
            return None
        with open(path, 'r', encoding='utf-8', errors='replace') as stream:
            return stream.read(limit)
    except OSError:
        return None


def _uci_show(config):
    try:
        result = subprocess.run(['uci', '-q', 'show', config], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                timeout=5, check=False)
        return result.stdout.decode('utf-8', 'replace') if result.returncode == 0 else ''
    except (OSError, subprocess.SubprocessError):
        return ''


def current_rows(read=None, show=None):
    """Read this router: (platform, rows)."""
    read = read or _read
    show = show or _uci_show
    kind = platform(read)
    if kind != PLAIN:
        return kind, []
    network = parse_uci_show(show('network'))
    openvpn = parse_uci_show(show('openvpn'))
    return kind, channels(network, openvpn, openvpn_facts(openvpn, read))


def _lock(path=LOCK, now=None):
    now = time.time() if now is None else now
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    try:
        os.mkdir(path, 0o700)
        return True
    except FileExistsError:
        try:
            if now - os.stat(path).st_mtime > LOCK_STALE:
                os.rmdir(path)
                os.mkdir(path, 0o700)
                return True
        except OSError:
            pass
        return False


def run(body, read=None, show=None, execute=None, lock_path=LOCK):
    """plain_channel fallback: {'done': bool, 'code': str|None, 'profile', 'action', 'steps'}."""
    kind, rows = current_rows(read, show)
    checked, code = request(body, kind, rows)
    if checked is None:
        return {'done': False, 'code': code}
    if not _lock(lock_path):
        return {'done': False, 'code': 'PLAIN-CHANNEL-BUSY'}
    execute = execute or (lambda argv: subprocess.run(argv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                                      timeout=STEP_TIMEOUT, check=False).returncode)
    try:
        for argv in checked['steps']:
            try:
                rc = execute(argv)
            except (OSError, subprocess.SubprocessError):
                rc = -1
            if rc != 0:
                return {'done': False, 'code': 'PLAIN-CHANNEL-COMMAND-FAILED', 'profile': body['profile'],
                        'action': body['action'], 'failed': argv[0] + ' ' + argv[-1]}
        return {'done': True, 'code': None, 'profile': body['profile'], 'action': body['action'],
                'steps': len(checked['steps'])}
    finally:
        try:
            os.rmdir(lock_path)
        except OSError:
            pass


if __name__ == '__main__':  # pragma: no cover - manual use on the router: python3 plain_openwrt.py
    print(json.dumps({'platform': current_rows()[0], 'channels': current_rows()[1]}, indent=1))


# Item 159 F-09 (VM OpenWrt 24.10.8): a WireGuard server that stopped answering and a live server without Internet both
# showed VPN-003 ("fewer than two of three HTTPS checks"). WireGuard says which: no handshake for more than
# HANDSHAKE_STALE seconds (WireGuard re-handshakes every 2 minutes while traffic flows; the probes always send) means the
# server does not answer - the existing VPN-001 "VPN did not connect"; a fresh handshake keeps VPN-003 (the server is
# alive but passes nothing). Plain OpenWrt only (the GL path keeps its own detector). Lua twin: plain_openwrt.lua.
HANDSHAKE_STALE = 180
WG_DEVICE = re.compile(r'[A-Za-z][A-Za-z0-9_.-]{0,14}')


def wg_latest(text):
    """`wg show <dev> latest-handshakes` -> the newest peer handshake (unix time, 0 = never), None when unreadable."""
    latest = None
    for line in (text or '').splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1].isdigit():
            latest = max(latest or 0, int(parts[1]))
    return latest


def read_wg_latest(device):
    if not WG_DEVICE.fullmatch(device or ''):
        return None
    try:
        out = subprocess.run(['wg', 'show', device, 'latest-handshakes'], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             universal_newlines=True, timeout=2)
    except (OSError, subprocess.SubprocessError):
        return None
    return wg_latest(out.stdout) if out.returncode == 0 else None


def mark_dead_peers(rows, now, read=read_wg_latest):
    """VPN-003 rows of WireGuard channels whose server gave no handshake for HANDSHAKE_STALE s become VPN-001 with
    handshake_age_s (None = never) and cause 'wg-handshake-stale'. Returns the ids changed."""
    changed = []
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict) or row.get('protocol') != 'wireguard' or row.get('code') != 'VPN-003':
            continue
        device = row.get('device') or row.get('interface') or ''
        latest = read(device) if isinstance(device, str) and WG_DEVICE.fullmatch(device) else None
        if latest is None:
            continue
        age = None if latest == 0 else now - latest
        if age is None or age > HANDSHAKE_STALE:
            row['code'] = 'VPN-001'
            row['handshake_age_s'] = None if age is None else int(round(age))
            row['cause'] = 'wg-handshake-stale'
            changed.append(row.get('id'))
    return changed
