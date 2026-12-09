# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""«Добавить VPN-канал» / "Add a VPN channel" (owner decision 08.11.2026): a provider's WireGuard .conf or OpenVPN .ovpn file
becomes a channel of the router.

Python twin of lua/vpn_import.lua (primary: channel_import.lua); the same rules on the shared cases
router/tests/vpn_import_cases.json. Everything here is pure except run() (the Python fallback of channel_import.lua).

Strict by design: a file is accepted only when every line is understood. Anything that could run a program or touch other
files is refused with a reason: WireGuard PreUp/PostUp/PreDown/PostDown (wg-quick shell hooks), SaveConfig, Table, FwMark;
OpenVPN up/down/route-up/plugin/script-security and every other script hook, management, config, log, status, cd, chroot,
file references (ca/cert/key/tls-auth/auth-user-pass with a path), server directives and every unknown directive.
A refusal names the line number and the directive, never a value (values can be keys).

parse_wireguard(text)    -> (config, None) | (None, {'code', 'line', 'detail'})
parse_openvpn(text, username, password) -> the same
summary(config)          the masked view for the page: no key, no certificate, no password
plan(kind, name, config, existing)
                         the writes: UCI argv steps and files (plain OpenWrt only); (None, code) when refused
request(body, platform, existing)
                         a checked page request: (result, None) | (None, refusal)
"""
import json
import os
import re
import subprocess

WS = ' \t\r\n\f\v'  # ASCII blanks only (Lua %s): both twins strip exactly the same characters
MAX_BYTES = 49152
# The whole rpcd request (JSON) of channel_import: a legal 48 KiB file can grow up to 6x when JSON-escaped (a control byte
# in a WireGuard comment becomes \u00XX), plus the name and the credentials (at most 256 bytes each, escaped 6x) ->
# 6 * 48 KiB + 16 KiB. The rpcd dispatcher (head -c), channel_import.lua and agent.py read up to this many bytes; a longer
# request is VPN-IMPORT-TOO-LARGE (it cannot hold a file of at most 48 KiB). Fuzz finding 08.11.2026: the old 64 KiB read
# cut legal files (VPN-IMPORT-REQUEST).
MAX_REQUEST = 6 * MAX_BYTES + 16384
MAX_LINE = 4096
MAX_PEERS = 16
MAX_LIST = 64
KEY = re.compile(r'^[A-Za-z0-9+/]{42}[AEIMQUYcgkosw480]=$')  # exactly 32 bytes of base64
NAME = re.compile(r'^[A-Za-z][A-Za-z0-9_]{0,10}$')
WG_HOOKS = ('preup', 'postup', 'predown', 'postdown')
WG_FORBIDDEN = ('saveconfig', 'table', 'fwmark')
WG_INTERFACE_KEYS = ('privatekey', 'address', 'dns', 'mtu', 'listenport')
WG_PEER_KEYS = ('publickey', 'presharedkey', 'allowedips', 'endpoint', 'persistentkeepalive')

OVPN_SCRIPT = ('up', 'down', 'route-up', 'route-pre-down', 'ipchange', 'client-connect', 'client-disconnect', 'learn-address',
               'auth-user-pass-verify', 'tls-verify', 'plugin', 'script-security', 'iproute', 'up-delay', 'up-restart',
               'down-pre', 'setenv-safe', 'tls-export-cert', 'route-noexec', 'ifconfig-noexec')
OVPN_FORBIDDEN = ('management', 'management-client', 'management-hold', 'management-query-passwords', 'management-signal',
                  'management-forget-disconnect', 'management-up-down', 'management-client-auth', 'management-external-key',
                  'management-external-cert', 'management-log-cache', 'config', 'cd', 'chroot', 'daemon', 'log', 'log-append',
                  'status', 'status-version', 'writepid', 'tmp-dir', 'askpass', 'user', 'group', 'syslog', 'echo', 'mlock',
                  'machine-readable-output', 'suppress-timestamps', 'errors-to-stderr', 'http-proxy-user-pass',
                  'auth-gen-token', 'replay-persist', 'crl-verify', 'capath', 'dh', 'ca-path')
OVPN_SERVER = ('server', 'server-bridge', 'server-ipv6', 'mode', 'client-to-client', 'push', 'push-reset', 'ifconfig-pool',
               'ifconfig-pool-persist', 'client-config-dir', 'duplicate-cn', 'ccd-exclusive', 'max-clients', 'tls-server')
# directives of a client file this program understands; the value rules below check the ones that matter
OVPN_ALLOWED = ('client', 'tls-client', 'pull', 'dev', 'dev-type', 'proto', 'remote', 'remote-random', 'resolv-retry', 'nobind',
                'persist-key', 'persist-tun', 'persist-remote-ip', 'remote-cert-tls', 'verify-x509-name', 'cipher',
                'data-ciphers', 'data-ciphers-fallback', 'ncp-ciphers', 'ncp-disable', 'auth', 'comp-lzo', 'compress',
                'allow-compression', 'verb', 'mute', 'tls-version-min', 'tls-version-max', 'tls-cipher', 'tls-ciphersuites',
                'tls-groups', 'key-direction', 'auth-user-pass', 'auth-nocache', 'auth-retry', 'reneg-sec', 'mssfix', 'tun-mtu',
                'fragment', 'keepalive', 'ping', 'ping-restart', 'ping-exit', 'explicit-exit-notify', 'float', 'pull-filter',
                'route-nopull', 'redirect-gateway', 'route', 'route-ipv6', 'route-metric', 'route-delay', 'sndbuf', 'rcvbuf',
                'fast-io', 'server-poll-timeout', 'connect-retry', 'connect-retry-max', 'connect-timeout', 'hand-window',
                'tran-window', 'mute-replay-warnings', 'replay-window', 'push-peer-info', 'tun-ipv6', 'topology',
                'ns-cert-type', 'remote-cert-ku', 'remote-cert-eku', 'ca', 'cert', 'key', 'tls-auth', 'tls-crypt', 'tls-crypt-v2',
                'pkcs12', 'extra-certs', 'secret', 'block-outside-dns', 'setenv', 'remote-random-hostname', 'inactive',
                'single-session', 'tls-exit', 'dhcp-option', 'block-ipv6', 'disable-dco', 'link-mtu', 'tun-mtu-extra',
                'auth-token', 'auth-token-user', 'peer-fingerprint', 'tls-timeout', 'route-gateway', 'max-routes')
# dropped with a notice: Windows-only options a Linux openvpn refuses
OVPN_DROPPED = ('block-outside-dns',)
OVPN_BLOCKS = ('ca', 'cert', 'key', 'tls-auth', 'tls-crypt', 'tls-crypt-v2', 'pkcs12', 'extra-certs', 'secret', 'auth-user-pass')
OVPN_FILE_ARGUMENT = ('ca', 'cert', 'key', 'tls-auth', 'tls-crypt', 'tls-crypt-v2', 'pkcs12', 'extra-certs', 'secret')
OVPN_PROTO = ('udp', 'tcp', 'udp4', 'udp6', 'tcp4', 'tcp6', 'tcp-client', 'tcp4-client', 'tcp6-client')
OVPN_SETENV = ('opt', 'CLIENT_CERT', 'FORWARD_COMPATIBLE', 'UV_PLAT', 'PUSH_PEER_INFO')

OPENVPN_DIR = '/etc/openvpn'


def refusal(code, line=0, detail=''):
    return None, {'code': code, 'line': line, 'detail': detail}


def lines_of(text):
    """(lines, refusal): a BOM, CRLF and a final newline are accepted; NUL, non-UTF-8 and overlong lines are not."""
    if not isinstance(text, str):
        return None, {'code': 'VPN-IMPORT-NOT-TEXT', 'line': 0, 'detail': ''}
    if len(text.encode('utf-8', 'surrogatepass')) > MAX_BYTES:
        return None, {'code': 'VPN-IMPORT-TOO-LARGE', 'line': 0, 'detail': ''}
    if text.startswith('﻿'):
        text = text[1:]
    if '\x00' in text:
        return None, {'code': 'VPN-IMPORT-NOT-TEXT', 'line': 0, 'detail': ''}
    out = text.replace('\r\n', '\n').replace('\r', '\n').split('\n')
    if not text.strip(WS):
        return None, {'code': 'VPN-IMPORT-EMPTY', 'line': 0, 'detail': ''}
    for i, line in enumerate(out, 1):
        if len(line.encode('utf-8', 'surrogatepass')) > MAX_LINE:
            return None, {'code': 'VPN-IMPORT-NOT-TEXT', 'line': i, 'detail': 'line too long'}
    return out, None


def ipv4(text):
    parts = text.split('.')
    if len(parts) != 4:
        return False
    for p in parts:
        if not re.fullmatch(r'[0-9]{1,3}', p) or int(p) > 255 or (len(p) > 1 and p[0] == '0'):
            return False
    return True


def ipv6(text):
    if not text or len(text) > 39 or not re.fullmatch(r'[0-9A-Fa-f:]+', text):
        return False
    if text.count('::') > 1:
        return False
    if '::' in text:
        head, tail = text.split('::')
        groups = (head.split(':') if head else []) + (tail.split(':') if tail else [])
        if len(groups) > 7:
            return False
    else:
        groups = text.split(':')
        if len(groups) != 8:
            return False
    return all(1 <= len(g) <= 4 for g in groups)


def cidr(text):
    if text.count('/') != 1:
        return False
    address, bits = text.split('/')
    if not re.fullmatch(r'[0-9]{1,3}', bits):
        return False
    if ipv4(address):
        return int(bits) <= 32
    return ipv6(address) and int(bits) <= 128


def hostname(text):
    if not text or len(text) > 253:
        return False
    for label in text.split('.'):
        if not re.fullmatch(r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?', label):
            return False
    return True


def number(text, low, high):
    return isinstance(text, str) and re.fullmatch(r'[0-9]{1,6}', text) is not None and low <= int(text) <= high


def items(value):
    return [v.strip(WS) for v in value.split(',') if v.strip(WS)]


def endpoint(value):
    """host:port with an IPv4 address, [IPv6] or a host name -> (host, port) or None."""
    m = re.fullmatch(r'\[([0-9A-Fa-f:]+)\]:([0-9]{1,5})', value)
    if m:
        host, port = m.group(1), m.group(2)
        ok = ipv6(host)
    else:
        if value.count(':') != 1:
            return None
        host, port = value.split(':')
        ok = ipv4(host) or (hostname(host) and not re.fullmatch(r'[0-9.]+', host))
    if not ok or not number(port, 1, 65535):
        return None
    return host, int(port)


def parse_wireguard(text):
    lines, bad = lines_of(text)
    if bad:
        return None, bad
    interface, peers, section, keys = None, [], None, set()
    for n, raw in enumerate(lines, 1):
        line = raw.strip(WS)
        if not line or line[0] in '#;':
            continue
        if line.startswith('['):
            name = line.lower()
            if name == '[interface]':
                if interface is not None:
                    return refusal('WG-IMPORT-DUPLICATE-INTERFACE', n, 'Interface')
                interface = {'addresses': [], 'dns': []}
                section, keys = interface, set()
            elif name == '[peer]':
                if len(peers) >= MAX_PEERS:
                    return refusal('WG-IMPORT-BAD-VALUE', n, 'Peer')
                section, keys = {'allowed_ips': []}, set()
                peers.append(section)
            else:
                return refusal('WG-IMPORT-SYNTAX', n, 'section')
            continue
        if '=' not in line:
            return refusal('WG-IMPORT-SYNTAX', n, 'line')
        key, value = line.split('=', 1)
        key, value = key.strip(WS), value.strip(WS)
        lower = key.lower()
        if not re.fullmatch(r'[A-Za-z]{1,32}', key):
            return refusal('WG-IMPORT-SYNTAX', n, 'line')
        if lower in WG_HOOKS:
            return refusal('WG-IMPORT-SCRIPT-HOOK', n, key)
        if lower in WG_FORBIDDEN:
            return refusal('WG-IMPORT-UNSUPPORTED-KEY', n, key)
        if section is None:
            return refusal('WG-IMPORT-SYNTAX', n, key)
        is_interface = section is interface
        if lower not in (WG_INTERFACE_KEYS if is_interface else WG_PEER_KEYS):
            return refusal('WG-IMPORT-UNKNOWN-KEY', n, key)
        if lower in keys and lower not in ('address', 'allowedips', 'dns'):
            return refusal('WG-IMPORT-SYNTAX', n, key)  # a single-value key given twice
        keys.add(lower)
        if lower in ('privatekey', 'publickey', 'presharedkey'):
            if not KEY.fullmatch(value):
                return refusal('WG-IMPORT-BAD-VALUE', n, key)
            section[{'privatekey': 'private_key', 'publickey': 'public_key', 'presharedkey': 'preshared_key'}[lower]] = value
        elif lower in ('address', 'allowedips'):
            target = section['addresses' if lower == 'address' else 'allowed_ips']
            for item in items(value):
                if not cidr(item) or len(target) >= MAX_LIST:
                    return refusal('WG-IMPORT-BAD-VALUE', n, key)
                target.append(item)
        elif lower == 'dns':
            for item in items(value):
                if not (ipv4(item) or ipv6(item) or hostname(item)) or len(section['dns']) >= MAX_LIST:
                    return refusal('WG-IMPORT-BAD-VALUE', n, key)
                section['dns'].append(item)
        elif lower == 'mtu':
            if not number(value, 576, 9200):
                return refusal('WG-IMPORT-BAD-VALUE', n, key)
            section['mtu'] = int(value)
        elif lower == 'listenport':
            if not number(value, 1, 65535):
                return refusal('WG-IMPORT-BAD-VALUE', n, key)
            section['listen_port'] = int(value)
        elif lower == 'endpoint':
            parsed = endpoint(value)
            if not parsed:
                return refusal('WG-IMPORT-BAD-VALUE', n, key)
            section['endpoint_host'], section['endpoint_port'] = parsed
        elif lower == 'persistentkeepalive':
            if value.lower() == 'off':
                value = '0'
            if not number(value, 0, 65535):
                return refusal('WG-IMPORT-BAD-VALUE', n, key)
            section['keepalive'] = int(value)
    if interface is None:
        return refusal('WG-IMPORT-MISSING', 0, 'Interface')
    if 'private_key' not in interface:
        return refusal('WG-IMPORT-MISSING', 0, 'PrivateKey')
    if not interface['addresses']:
        return refusal('WG-IMPORT-MISSING', 0, 'Address')
    if not peers:
        return refusal('WG-IMPORT-MISSING', 0, 'Peer')
    for peer in peers:
        for need, label in (('public_key', 'PublicKey'), ('allowed_ips', 'AllowedIPs'), ('endpoint_host', 'Endpoint')):
            if not peer.get(need):
                return refusal('WG-IMPORT-MISSING', 0, label)
    return {'kind': 'wireguard', 'interface': interface, 'peers': peers}, None


def tokens(line):
    """OpenVPN argument split: blanks separate, "double" and 'single' quotes group; None when a quote is open."""
    out, buf, quote, have = [], [], None, False
    i = 0
    while i < len(line):
        c = line[i]
        if quote:
            if c == quote:
                quote = None
            elif c == '\\' and quote == '"' and i + 1 < len(line):
                i += 1
                buf.append(line[i])
            else:
                buf.append(c)
        elif c in '"\'':
            quote, have = c, True
        elif c in ' \t':
            if buf or have:
                out.append(''.join(buf))
                buf, have = [], False
        else:
            buf.append(c)
        i += 1
    if quote:
        return None
    if buf or have:
        out.append(''.join(buf))
    return out


def printable(text):
    return re.fullmatch(r'[\x20-\x7e\t]*', text) is not None


def credential(value):
    return isinstance(value, str) and 1 <= len(value.encode('utf-8', 'surrogatepass')) <= 256 \
        and re.fullmatch(r'[^\x00-\x1f\x7f]+', value) is not None


def parse_openvpn(text, username=None, password=None):
    lines, bad = lines_of(text)
    if bad:
        return None, bad
    directives, blocks, remotes, dropped = [], {}, [], []
    seen = set()
    block, block_lines, block_start, block_tag = None, [], 0, None
    auth_user_pass = False
    tls_mode = False
    dev_type = 'tun'
    for n, raw in enumerate(lines, 1):
        line = raw.strip(WS)
        if block:
            # OpenVPN closes an inline block only with the tag exactly as it was opened (case-sensitive): <ca>...</CA> stays
            # open there, so it is refused here as unclosed (fuzz finding F1, 08.11.2026)
            if line == '</%s>' % block_tag:
                blocks[block] = '\n'.join(block_lines) + '\n'
                block = None
                continue
            if not printable(raw) or line.startswith('<'):
                return refusal('OVPN-IMPORT-INLINE-UNCLOSED' if line.startswith('<') else 'OVPN-IMPORT-BAD-VALUE', n, block)
            block_lines.append(line)
            continue
        if not line or line[0] in '#;':
            continue
        if not printable(raw):
            return refusal('OVPN-IMPORT-BAD-VALUE', n, 'line')
        m = re.fullmatch(r'<([A-Za-z0-9-]{1,32})>', line)
        if m:
            name = m.group(1).lower()
            if name not in OVPN_BLOCKS:
                return refusal('OVPN-IMPORT-UNKNOWN-BLOCK', n, name)
            if name in blocks:
                return refusal('OVPN-IMPORT-BAD-VALUE', n, name)
            block, block_lines, block_start, block_tag = name, [], n, m.group(1)
            continue
        if line.startswith('<'):
            return refusal('OVPN-IMPORT-SYNTAX', n, 'line')
        args = tokens(line)
        if not args:
            return refusal('OVPN-IMPORT-SYNTAX', n, 'line')
        word = args[0].lower()
        if word.startswith('--'):
            word = word[2:]
        rest = args[1:]
        if not re.fullmatch(r'[a-z0-9][a-z0-9-]{0,40}', word):
            return refusal('OVPN-IMPORT-SYNTAX', n, 'line')
        if args[0] != args[0].lower():
            # a12-70 (Nano 3c49b759): OpenVPN option names are case-sensitive ("PROTO tcp" is an unrecognized option
            # there); the checks below compare the lower-cased word, but the line is stored as written
            return refusal('OVPN-IMPORT-UNKNOWN-DIRECTIVE', n, args[0])
        if word in OVPN_SCRIPT:
            return refusal('OVPN-IMPORT-SCRIPT', n, word)
        if word in OVPN_FORBIDDEN:
            return refusal('OVPN-IMPORT-FORBIDDEN', n, word)
        if word in OVPN_SERVER or (word == 'mode' and rest[:1] == ['server']):
            return refusal('OVPN-IMPORT-SERVER', n, word)
        if word not in OVPN_ALLOWED:
            return refusal('OVPN-IMPORT-UNKNOWN-DIRECTIVE', n, word)
        if word in OVPN_DROPPED:
            dropped.append(word)
            continue
        if word in OVPN_FILE_ARGUMENT:
            if not rest or rest[0] != '[inline]':
                return refusal('OVPN-IMPORT-FILE-REFERENCE', n, word)
            if word == 'tls-auth' and len(rest) == 2:
                if rest[1] not in ('0', '1'):
                    return refusal('OVPN-IMPORT-BAD-VALUE', n, word)
                directives.append('key-direction ' + rest[1])
            elif len(rest) != 1:
                return refusal('OVPN-IMPORT-BAD-VALUE', n, word)
            continue  # the inline block itself carries it
        if word == 'auth-user-pass':
            if rest:
                return refusal('OVPN-IMPORT-FILE-REFERENCE', n, word)
            auth_user_pass = True
            continue
        if word == 'setenv':
            if not rest or rest[0] not in OVPN_SETENV:
                return refusal('OVPN-IMPORT-UNKNOWN-DIRECTIVE', n, word)
            if rest[0] == 'opt':
                # security audit 10.11.2026 (root command execution): OpenVPN re-parses `setenv opt <directive> ...` as that
                # directive (ignored only when unknown), so `setenv opt up /tmp/x` or `setenv opt script-security 2` ran
                # script hooks as root from an imported file. The nested directive gets the same script/forbidden/server
                # rules, and every setenv opt line is dropped (never written): block-outside-dns as before, all others too.
                inner = rest[1].lower() if len(rest) >= 2 else ''
                if not inner or inner in OVPN_SCRIPT:
                    return refusal('OVPN-IMPORT-SCRIPT', n, 'setenv opt ' + inner)
                if inner in OVPN_FORBIDDEN:
                    return refusal('OVPN-IMPORT-FORBIDDEN', n, 'setenv opt ' + inner)
                if inner in OVPN_SERVER:
                    return refusal('OVPN-IMPORT-SERVER', n, 'setenv opt ' + inner)
                dropped.append(inner if inner in OVPN_DROPPED else 'setenv opt ' + inner)
                continue
        if word == 'dev':
            if len(rest) != 1 or not re.fullmatch(r'(tun|tap)[0-9]{0,3}', rest[0]):
                return refusal('OVPN-IMPORT-BAD-VALUE', n, word)
            dev_type = rest[0][:3]
            continue  # the channel gets its own device name (plan)
        if word == 'dev-type':
            if rest not in (['tun'], ['tap']):
                return refusal('OVPN-IMPORT-BAD-VALUE', n, word)
            dev_type = rest[0]
            continue
        if word == 'proto':
            if len(rest) != 1 or rest[0] not in OVPN_PROTO:
                return refusal('OVPN-IMPORT-BAD-VALUE', n, word)
        if word == 'remote':
            if not 1 <= len(rest) <= 3 or not (ipv4(rest[0]) or ipv6(rest[0]) or hostname(rest[0])) \
                    or (len(rest) >= 2 and not number(rest[1], 1, 65535)) or (len(rest) == 3 and rest[2] not in OVPN_PROTO):
                return refusal('OVPN-IMPORT-BAD-VALUE', n, word)
            remotes.append({'host': rest[0], 'port': int(rest[1]) if len(rest) >= 2 else 1194,
                            'proto': rest[2] if len(rest) == 3 else None})
        if word == 'key-direction' and rest not in (['0'], ['1']):
            return refusal('OVPN-IMPORT-BAD-VALUE', n, word)
        if word == 'auth-retry' and rest != ['nointeract']:
            return refusal('OVPN-IMPORT-BAD-VALUE', n, word)
        if word in ('client', 'tls-client'):
            tls_mode = True
        seen.add(word)
        directives.append(line[2:] if line.startswith('--') else line)
    if block:
        return refusal('OVPN-IMPORT-INLINE-UNCLOSED', block_start, block)
    if 'client' not in seen and not ('tls-client' in seen and 'pull' in seen):
        return refusal('OVPN-IMPORT-MISSING', 0, 'client')
    if not remotes:
        return refusal('OVPN-IMPORT-MISSING', 0, 'remote')
    if 'ca' not in blocks and 'pkcs12' not in blocks:
        return refusal('OVPN-IMPORT-MISSING', 0, 'ca')
    inline_auth = blocks.pop('auth-user-pass', None)
    if inline_auth is not None:
        pair = [x for x in inline_auth.split('\n') if x]
        if len(pair) != 2 or not credential(pair[0]) or not credential(pair[1]):
            return refusal('VPN-IMPORT-BAD-CREDENTIALS', 0, 'auth-user-pass')
        auth_user_pass = True
        if username is None and password is None:
            username, password = pair
    if auth_user_pass:
        if username is None and password is None:
            return refusal('OVPN-IMPORT-CREDENTIALS-NEEDED', 0, 'auth-user-pass')
        if not credential(username) or not credential(password):
            return refusal('VPN-IMPORT-BAD-CREDENTIALS', 0, 'auth-user-pass')
    elif not ('cert' in blocks and 'key' in blocks) and 'pkcs12' not in blocks:
        return refusal('OVPN-IMPORT-MISSING', 0, 'cert')
    if not tls_mode:
        return refusal('OVPN-IMPORT-MISSING', 0, 'client')
    config = {'kind': 'openvpn', 'directives': directives, 'blocks': blocks, 'remotes': remotes, 'dev_type': dev_type,
              'dropped': dropped}
    if auth_user_pass:
        config['username'], config['password'] = username, password
    return config, None


def summary(config):
    """What the page may show: addresses, endpoints, counts. Never a key, certificate, user name or password."""
    if config['kind'] == 'wireguard':
        return {'kind': 'wireguard', 'addresses': list(config['interface']['addresses']),
                'dns': list(config['interface']['dns']),
                'peers': [{'endpoint_host': p['endpoint_host'], 'endpoint_port': p['endpoint_port'],
                           'allowed_ips': len(p['allowed_ips']), 'preshared_key': 'preshared_key' in p} for p in config['peers']]}
    return {'kind': 'openvpn', 'remotes': [dict(r) for r in config['remotes']], 'blocks': sorted(config['blocks']),
            'credentials': 'username' in config, 'dropped': list(config['dropped'])}


def wants_exit_notify(config):
    """a12-70 (PROTOCOL-CODE-LESSONS O1/O2, PROTOCOL-DOCS-LESSONS R13): a UDP client the product starts itself
    (/etc/init.d/openvpn) tells the server on SIGTERM that it leaves (explicit-exit-notify 1), so the server frees our
    session at once instead of holding it until its ping timeout (60-120 s; NordVPN counts it against the account).
    Not for TCP (ignored there: the server sees the close) and not when the provider file already sets it. Lua: the same."""
    for d in config['directives']:
        w = d.split()
        if w and w[0] == 'explicit-exit-notify':
            return False
        if w and w[0] == 'proto' and len(w) > 1 and w[1].startswith('tcp'):
            return False
    return not any(isinstance(r.get('proto'), str) and r['proto'].startswith('tcp') for r in config['remotes'])


def render_openvpn(config, device, auth_path):
    """The file this program writes (never the uploaded bytes): checked directives, its own device and auth file."""
    out = ['# written by HomenS.AI Auto VPN «Добавить VPN-канал» from a checked provider file; do not add script hooks',
           'dev ' + device, 'dev-type ' + config['dev_type']]
    out += config['directives']
    if wants_exit_notify(config):out.append('explicit-exit-notify 1')  # a12-70: see wants_exit_notify
    if 'username' in config:
        out.append('auth-user-pass ' + auth_path)
        out.append('auth-nocache')
    for name in OVPN_BLOCKS:
        if name in config['blocks']:
            out += ['<%s>' % name, config['blocks'][name].rstrip('\n'), '</%s>' % name]
    return '\n'.join(out) + '\n'


def plan(kind, name, config, existing):
    """The writes of one new channel on plain OpenWrt: {'uci': [argv...], 'files': [{path, mode, content}], 'after': [argv]}."""
    if not isinstance(name, str) or not NAME.fullmatch(name):
        return None, 'VPN-IMPORT-NAME'
    if name.lower() in [e.lower() for e in existing]:
        return None, 'VPN-IMPORT-NAME-EXISTS'
    if kind == 'wireguard':
        i = config['interface']
        uci = [['set', 'network.%s=interface' % name], ['set', 'network.%s.proto=wireguard' % name],
               ['set', 'network.%s.private_key=%s' % (name, i['private_key'])]]
        uci += [['add_list', 'network.%s.addresses=%s' % (name, a)] for a in i['addresses']]
        uci += [['add_list', 'network.%s.dns=%s' % (name, d)] for d in i['dns']]
        if 'mtu' in i:
            uci.append(['set', 'network.%s.mtu=%d' % (name, i['mtu'])])
        if 'listen_port' in i:
            uci.append(['set', 'network.%s.listen_port=%d' % (name, i['listen_port'])])
        for k, p in enumerate(config['peers'], 1):
            s = 'network.%s_peer%d' % (name, k)
            uci += [['set', '%s=wireguard_%s' % (s, name)], ['set', ('%s.description=%s %d' % (s, name, k)) if len(config['peers']) > 1 else '%s.description=%s' % (s, name)],
                    ['set', '%s.public_key=%s' % (s, p['public_key'])]]
            if 'preshared_key' in p:
                uci.append(['set', '%s.preshared_key=%s' % (s, p['preshared_key'])])
            uci += [['set', '%s.endpoint_host=%s' % (s, p['endpoint_host'])], ['set', '%s.endpoint_port=%d' % (s, p['endpoint_port'])]]
            if 'keepalive' in p:
                uci.append(['set', '%s.persistent_keepalive=%d' % (s, p['keepalive'])])
            uci += [['add_list', '%s.allowed_ips=%s' % (s, a)] for a in p['allowed_ips']]
            # no routes from AllowedIPs: 0.0.0.0/0 would take the router's own traffic away from the WAN and the other
            # channel; the program checks each channel through its own device, the owner routes LAN traffic separately
            uci.append(['set', '%s.route_allowed_ips=0' % s])
        return {'uci': uci, 'commit': ['network'], 'files': [], 'after': [['ubus', 'call', 'network', 'reload']]}, None
    if kind == 'openvpn':
        device = ('tap_' if config['dev_type'] == 'tap' else 'tun_') + name
        path = '%s/homensai_%s.ovpn' % (OPENVPN_DIR, name)
        auth = '%s/homensai_%s.auth' % (OPENVPN_DIR, name)
        files = [{'path': path, 'mode': 0o600, 'content': render_openvpn(config, device, auth)}]
        if 'username' in config:
            files.append({'path': auth, 'mode': 0o600, 'content': config['username'] + '\n' + config['password'] + '\n'})
        uci = [['set', 'openvpn.%s=openvpn' % name], ['set', 'openvpn.%s.enabled=1' % name],
               ['set', 'openvpn.%s.config=%s' % (name, path)],
               # its netifd interface: the program watches a channel through it (plain_openwrt.channels maps dev -> interface)
               ['set', 'network.%s=interface' % name], ['set', 'network.%s.proto=none' % name],
               ['set', 'network.%s.device=%s' % (name, device)]]
        # commit order: the inert netifd interface first, the live openvpn section (enabled, points to the file) last, so a
        # failed commit never leaves a running section behind (fuzz finding F2, 08.11.2026; apply() also undoes a commit)
        return {'uci': uci, 'commit': ['network', 'openvpn'], 'files': files,
                'after': [['ubus', 'call', 'network', 'reload'], ['/etc/init.d/openvpn', 'start', name]]}, None
    return None, 'VPN-IMPORT-KIND'


def request(body, platform_, existing):
    """{kind, name, file, username?, password?, check_only?} -> ({'summary', 'plan'|None}, None) or (None, refusal)."""
    if not isinstance(body, dict) or body.get('kind') not in ('wireguard', 'openvpn') or not isinstance(body.get('file'), str):
        return refusal('VPN-IMPORT-REQUEST')
    username, password = body.get('username'), body.get('password')
    username = username if isinstance(username, str) else None
    password = password if isinstance(password, str) else None
    if username in ('', None) and password in ('', None):
        username = password = None
    if body['kind'] == 'wireguard':
        config, bad = parse_wireguard(body['file'])
    else:
        config, bad = parse_openvpn(body['file'], username, password)
    if bad:
        return None, bad
    result = {'summary': summary(config), 'plan': None}
    if body.get('check_only') is True:
        return result, None
    if platform_ == 'gl':
        return refusal('VPN-IMPORT-GL-USE-PANEL')
    if platform_ != 'plain-openwrt':
        return refusal('VPN-IMPORT-PLATFORM-UNKNOWN')
    writes, code = plan(body['kind'], body.get('name'), config, existing)
    if writes is None:
        return refusal(code)
    result['plan'] = writes
    return result, None


def proto_notice(kind, handlers):
    """After a WireGuard channel is written: netifd must know proto wireguard (it learns handlers only when it starts; right
    after wireguard-tools was installed it does not: emulator run 08.11.2026, NO_DEVICE). -> code | None."""
    if kind != 'wireguard' or not isinstance(handlers, dict):
        return None
    return None if 'wireguard' in handlers else 'WIREGUARD-NETIFD-RESTART-NEEDED'


# ---------------------------------------------------------------------------------------------------------------------
# I/O: the Python fallback of channel_import.lua
# ---------------------------------------------------------------------------------------------------------------------

def existing_names(show=None):
    import plain_openwrt
    show = show or plain_openwrt._uci_show
    names = []
    for config in ('network', 'openvpn'):
        names += [s['.name'] for s in plain_openwrt.parse_uci_show(show(config)) if not s['.name'].startswith('@')]
    return names


def _write_file(path, mode, content):
    tmp = path + '.homensai-new'
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, 'O_NOFOLLOW', 0), mode)
    try:
        os.write(fd, content.encode('utf-8'))
        os.fsync(fd)
    finally:
        os.close(fd)
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def created_sections(writes, config):
    """The sections the plan creates in one UCI config ('set config.section=type' steps): what a compensation deletes."""
    out = []
    for op in writes['uci']:
        m = re.fullmatch(r'([A-Za-z0-9_]+)\.([A-Za-z0-9_]+)=[A-Za-z0-9_]+', op[1]) if op[0] == 'set' and len(op) == 2 else None
        if m and m.group(1) == config and m.group(2) not in out:
            out.append(m.group(2))
    return out


def apply(writes, execute=None, write_file=None):
    """Files first (0600), then UCI, commit config by config, then reload/start. -> None | code

    Any failure reverts the staged UCI changes of every config (a failed revert counts as incomplete, see below). A config
    committed before the failure (UCI commits one config at a time) is compensated: its new sections are deleted and
    committed again (fuzz finding F2, 08.11.2026: a failed `uci commit network` after `uci commit openvpn` left
    openvpn.<name> enabled=1 pointing to the removed file). The files written here are removed -> VPN-IMPORT-WRITE-FAILED.
    When a revert or a compensation step fails too, the files stay (a section left committed or staged may point to them)
    -> VPN-IMPORT-ROLLBACK-INCOMPLETE: the owner removes the channel by hand."""
    execute = execute or (lambda argv: subprocess.run(argv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                                      timeout=25, check=False).returncode)
    write_file = write_file or _write_file
    written, committed = [], []

    def step(argv):
        try:
            return execute(argv) == 0
        except (OSError, subprocess.SubprocessError):
            return False
    try:
        for f in writes['files']:
            if os.path.lexists(f['path']):
                raise FileExistsError(f['path'])
            write_file(f['path'], f['mode'], f['content'])
            written.append(f['path'])
        for op in writes['uci']:
            if execute(['uci', '-q'] + op) != 0:
                raise RuntimeError('uci')
        for config in writes['commit']:
            if execute(['uci', '-q', 'commit', config]) != 0:
                raise RuntimeError('commit')
            committed.append(config)
    except (OSError, RuntimeError, subprocess.SubprocessError):
        # a revert that fails leaves staged changes that the next `uci commit` of anyone would make live: incomplete too
        left = not all([step(['uci', '-q', 'revert', config]) for config in writes['commit']])
        for config in reversed(committed):
            deleted = [step(['uci', '-q', 'delete', '%s.%s' % (config, name)]) for name in created_sections(writes, config)]
            if not (all(deleted) and step(['uci', '-q', 'commit', config])):
                step(['uci', '-q', 'revert', config])
                left = True
        if left:
            return 'VPN-IMPORT-ROLLBACK-INCOMPLETE'
        for path in written:
            try:
                os.unlink(path)
            except OSError:
                pass
        return 'VPN-IMPORT-WRITE-FAILED'
    for argv in writes['after']:
        try:
            execute(argv)
        except (OSError, subprocess.SubprocessError):
            pass
    return None


def run(body, read=None, show=None, execute=None, write_file=None, lock=None):
    """channel_import fallback: {'saved'|'checked': bool, 'code', 'summary', 'name', 'line', 'detail'}."""
    import plain_openwrt
    platform_ = plain_openwrt.platform(read or plain_openwrt._read)
    try:
        existing = existing_names(show) if platform_ == plain_openwrt.PLAIN else []
    except (OSError, ValueError):
        existing = []
    checked, bad = request(body, platform_, existing)
    if bad:
        return dict(bad, saved=False)
    if checked['plan'] is None:
        return {'saved': False, 'checked': True, 'code': None, 'summary': checked['summary']}
    if lock is None:
        from auto_control import control_lock as lock
    with lock():
        code = apply(checked['plan'], execute, write_file)
    if code:
        return {'saved': False, 'code': code}
    notice = None
    if body['kind'] == 'wireguard':
        try:
            out = subprocess.run(['ubus', '-t', '10', 'call', 'network', 'get_proto_handlers'], stdout=subprocess.PIPE,
                                 stderr=subprocess.DEVNULL, timeout=15, check=False).stdout
            notice = proto_notice('wireguard', json.loads(out.decode('utf-8', 'replace') or 'null'))
        except (OSError, ValueError, subprocess.SubprocessError):
            notice = None
    return {'saved': True, 'code': None, 'name': body['name'], 'summary': checked['summary'], 'notice': notice}


if __name__ == '__main__':  # pragma: no cover - manual check: python3 vpn_import.py wireguard file.conf
    import sys
    kind, path = sys.argv[1], sys.argv[2]
    with open(path, encoding='utf-8', errors='replace') as stream:
        text = stream.read()
    config, bad = parse_wireguard(text) if kind == 'wireguard' else parse_openvpn(text)
    print(json.dumps(bad or summary(config), indent=1))
