# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-81: the files of the page «Servers and lines» (.conf WireGuard, .ovpn, .zip of both) - pure functions, no I/O.
Lua twin: lua/ov_upload.lua. Nothing of an archive is ever written to disk and no name of it is ever a path.

unzip(data) -> ([[name, bytes]...], None) or (None, why): stored / deflated entries only; refused whole: not a zip, > ZIP_FILES entries,
  > ZIP_UNPACKED bytes unpacked (the declared sizes AND what the stream really gives), an encrypted entry, a path that leaves its directory.
parse_conf(text) -> (item, None) or (None, why): [Interface] PrivateKey / Address / MTU, one [Peer] PublicKey / PresharedKey / Endpoint /
  PersistentKeepalive. Every other directive (PostUp, DNS, AllowedIPs ...) is ignored: the module builds its own plan.
items(files, model, secrets, resolve) -> (stash items {n: item with the keys}, preview rows without any secret, {name: IPv4}).
  resolve(name) -> IPv4 text | None (called once per name)."""
import re
import zlib

import ov_codes
import ov_import
import ov_ovpn
import ov_ovprof
import ov_servers

C = ov_codes.code
MAX_FILE = ov_ovprof.MAX_TEXT
EXTS = ('.conf', '.ovpn')


# ----------------------------------------------------------------------------------------------------------------------- zip
def _u16(b, i):
    return b[i] + 256 * b[i + 1]


def _u32(b, i):
    return _u16(b, i) + 65536 * _u16(b, i + 2)


def _path_bad(name):
    return name == '' or name.startswith('/') or '\\' in name or ':' in name or '\x00' in name or '..' in name.split('/')


def _inflate(data, size):
    """Raw deflate -> bytes of exactly `size` or None (broken / longer = a bomb)."""
    try:
        d = zlib.decompressobj(-15)
        out = d.decompress(data, size + 1)
    except zlib.error:
        return None
    return out if len(out) == size and d.eof else None


def unzip(data):
    n = len(data)
    if n < 22 or data[:4] not in (b'PK\x03\x04', b'PK\x05\x06'):
        return None, 'zip'
    at = data.rfind(b'PK\x05\x06', max(0, n - 65557))
    if at < 0 or at + 22 > n:
        return None, 'zip'
    count, size, start = _u16(data, at + 10), _u32(data, at + 12), _u32(data, at + 16)
    if count != _u16(data, at + 8) or start + size > at or count == 65535:
        return None, 'zip'
    if count > ov_servers.ZIP_FILES:
        return None, 'zip_files'
    out, total, i = [], 0, start
    for _ in range(count):
        if i + 46 > at or data[i:i + 4] != b'PK\x01\x02':
            return None, 'zip'
        flags, method = _u16(data, i + 8), _u16(data, i + 10)
        csize, usize, nl, xl, cl, off = _u32(data, i + 20), _u32(data, i + 24), _u16(data, i + 28), _u16(data, i + 30), _u16(data, i + 32), \
            _u32(data, i + 42)
        raw = data[i + 46:i + 46 + nl]
        i += 46 + nl + xl + cl
        if i > at or len(raw) != nl:
            return None, 'zip'
        try:
            name = raw.decode('utf-8')
        except UnicodeDecodeError:
            name = ''.join(chr(c) if 32 <= c < 127 else '?' for c in raw)
        if _path_bad(name):
            return None, 'zip_path'
        if name.endswith('/'):
            continue
        if flags % 2 == 1:
            return None, 'zip_encrypted'
        total += usize
        if total > ov_servers.ZIP_UNPACKED:
            return None, 'zip_bomb'
        base = name.split('/')[-1]
        if base.startswith('.') or name.startswith('__MACOSX/'):
            continue
        if not base.lower().endswith(EXTS) or usize > MAX_FILE:
            out.append([name, None])  # named in the preview, never unpacked
            continue
        if method not in (0, 8) or off + 30 > n or data[off:off + 4] != b'PK\x03\x04':
            return None, 'zip'
        body = off + 30 + _u16(data, off + 26) + _u16(data, off + 28)
        if body + csize > n:
            return None, 'zip'
        comp = data[body:body + csize]
        got = comp if method == 0 and csize == usize else _inflate(comp, usize) if method == 8 else None
        if got is None:
            return None, 'zip_bomb' if method == 8 else 'zip'
        out.append([name, got])
    return out, None


# ----------------------------------------------------------------------------------------------------------------------- the files
def text_of(data):
    """bytes -> text (UTF-8, a BOM dropped) or None."""
    if not isinstance(data, (bytes, bytearray)) or len(data) > MAX_FILE or b'\x00' in data:
        return None
    try:
        t = bytes(data).decode('utf-8')
    except UnicodeDecodeError:
        return None
    return t[1:] if t.startswith('﻿') else t


def parse_conf(text):
    sec, iface, peers = None, {}, []
    if not isinstance(text, str) or text == '' or len(text.encode('utf-8')) > MAX_FILE:
        return None, 'text'
    for raw in text.split('\n'):
        ln = raw.split('#')[0].split(';')[0].strip(' \t\r')
        if ln == '':
            continue
        m = re.match(r'\[([A-Za-z]+)\]\Z', ln)
        if m:
            sec = m.group(1).lower()
            if sec == 'peer':
                peers.append({})
            elif sec != 'interface':
                return None, 'section'
            continue
        m = re.match(r'([A-Za-z]+)[ \t]*=[ \t]*(.*)\Z', ln)
        if m is None or sec is None:
            return None, 'line'
        k, v = m.group(1).lower(), m.group(2)
        d = iface if sec == 'interface' else peers[-1]
        if k == 'address':
            d[k] = (d[k] + ',' if k in d else '') + v
        elif k in d and k in ('privatekey', 'publickey', 'presharedkey', 'endpoint'):
            return None, 'twice'
        else:
            d[k] = v
    if len(peers) != 1:
        return None, 'peers'
    p = peers[0]
    priv, pub, psk = iface.get('privatekey'), p.get('publickey'), p.get('presharedkey')
    if not ov_import.valid_key(priv) or not ov_import.valid_key(pub) or priv == pub or (psk is not None and not ov_import.valid_key(psk)):
        return None, 'key'
    addrs = [a for a in (x.strip(' \t') for x in (iface.get('address') or '').split(',')) if a != '' and ':' not in a]
    addrs = [ov_import.address(a) for a in addrs]
    if not addrs or any(a is None for a in addrs) or len(addrs) > 4:
        return None, 'address'
    ep = ov_import.endpoint(p.get('endpoint'))
    if ep is None:
        return None, 'endpoint'
    if ov_import.POOL.match(ep[0]):
        return None, 'pool'

    def num(v, lo, hi):
        return int(v) if isinstance(v, str) and re.match(r'[0-9]{1,5}\Z', v) and lo <= int(v) <= hi else None
    out = {'proto': 'wg', 'host': ep[0], 'port': ep[1], 'pub': pub,
           'account': {'private_key': priv, 'address': addrs, 'mtu': num(iface.get('mtu'), 1280, 1500) or ov_import.DEFAULT_MTU}}
    if psk is not None:
        out['psk'] = psk
    ka = num(p.get('persistentkeepalive'), 1, 65535)
    if ka is not None:
        out['keepalive'] = ka
    return out, None


def base_name(name):
    """The shown name of a file: without its directory and its extension(s)."""
    b = name.split('/')[-1]
    for x in EXTS:
        if b.lower().endswith(x):
            b = b[:len(b) - len(x)]
    for x in ('.udp', '.tcp'):
        if b.lower().endswith(x):
            b = b[:len(b) - len(x)]
    b = b.strip(' ')
    return b if ov_servers.name_ok(b) else None


def _remotes(text, resolve, names):
    """The remote lines given by name -> IPv4 (А3: openvpn never resolves a name itself). -> (text, names not resolved)."""
    out, failed = [], 0
    for raw in text.split('\n'):
        w = raw.split()
        if len(w) >= 2 and w[0] == 'remote' and ov_import.ipv4(w[1]) is None and ov_import.valid_host(w[1].lower()):
            h = w[1].lower()
            if h not in names:
                names[h] = resolve(h)
            if names[h] is None:
                failed += 1
            else:
                raw = ' '.join(['remote', names[h]] + w[2:])
        out.append(raw)
    return '\n'.join(out), failed


def _profile_of(prof, blobs, model, secrets):
    """The OpenVPN profile of the copy the file belongs to (the same options, CA, TLS key and login) -> entry | None."""
    for e in ov_import.ov_entries(model):
        s = secrets.get(e.get('secrets')) if isinstance(secrets, dict) else None
        if not isinstance(s, dict) or any(prof.get(k) != e.get(k) for k in ov_import.OVPN_SAME):
            continue
        if s.get('ca') != blobs.get('ca') or s.get('tls') != blobs.get('tls'):
            continue
        if isinstance(blobs.get('auth'), str):
            u, p = ov_ovprof.login_text(blobs['auth'])
            if u is not None and (u != s.get('user') or p != s.get('password')):
                continue
        return e
    return None


def _same_new(a, b):
    """a12-111: two new OpenVPN profiles of one upload are one account (the same options, CA, TLS key and file login)."""
    return all(a.get(k) == b.get(k) for k in ('ca', 'tls', 'auth')) and all(a['opts'].get(k) == b['opts'].get(k) for k in ov_import.OVPN_SAME)


def new_profile(prof, blobs, names):
    """a12-111 (owner 30.11, BACKLOG-110 item 30): a .ovpn whose profile no OpenVPN entry of the copy has (a new provider, or another login)
    -> the parsed new profile for the stash (RAM 0600, never the page): {'opts': the options of ov_import.OVPN_SAME, 'ca', 'tls', 'auth'
    (the file's own login block, when it has one), 'provider', 'plan'}. names = the file name, the remote names, the certificate names."""
    pid, plan = ov_ovpn.provider_detect(names, blobs.get('ca'))
    out = {'opts': {k: prof[k] for k in ov_import.OVPN_SAME if prof.get(k) is not None}, 'ca': blobs['ca'], 'provider': pid}
    if blobs.get('tls') is not None:
        out['tls'] = blobs['tls']
    if isinstance(blobs.get('auth'), str) and ov_ovprof.login_text(blobs['auth'])[0] is not None:
        out['auth'] = blobs['auth']
    if plan is not None:
        out['plan'] = plan
    return out


def items(files, model, secrets, resolve):
    m = ov_import.upgrade(model)
    secrets = secrets if isinstance(secrets, dict) else {}
    stash, rows, names, seen = {}, [], {}, {}
    groups = []  # a12-111: [new profile, group id] of the new OpenVPN accounts of this upload

    def row(fname, typ, result, code, why=None, item=None, **k):
        r = {'n': len(rows), 'file': fname.split('/')[-1], 'type': typ, 'result': result, 'code': C(code), 'why': why, 'dup': None}
        if item is not None:
            hn = item['host'] if ov_import.ipv4(item['host']) is None else None
            r.update({'name': item.get('name'), 'host': names.get(hn) if hn else item['host'], 'host_name': hn or item.get('host_name'),
                      'port': item['port'], 'transport': item.get('transport') or 'udp', 'country': item.get('country')})
        r.update(k)
        rows.append(r)
        if item is not None and result in ('new', 'account'):
            stash[str(r['n'])] = item
        return r

    def ip_of(h):
        if ov_import.ipv4(h) is not None:
            return h
        if h not in names:
            names[h] = resolve(h)
        return names[h]
    for name, data in files:
        low = name.lower()
        typ = 'wg' if low.endswith('.conf') else 'ovpn' if low.endswith('.ovpn') else None
        if typ is None:
            row(name, None, 'bad', 'OWN-UPLOAD-BAD', 'type')
            continue
        text = text_of(data) if data is not None else None
        if text is None:
            row(name, typ, 'bad', 'OWN-UPLOAD-BAD', 'size' if data is None else 'text')
            continue
        label = base_name(name)
        if typ == 'wg':
            it, why = parse_conf(text)
            if it is None:
                row(name, typ, 'bad', 'OWN-UPLOAD-BAD', why)
                continue
            acc = it['account']
            have = next((i for i in m.get('identities') or [] if secrets.get('key:%s' % i.get('id')) == acc['private_key']), None)
            if label is not None:
                it['name'] = label
            c = ov_import.place(label, it['host'], None)[0]
            if c is not None:
                it['country'] = c
            if have is not None and list(have.get('address') or []) != acc['address']:
                row(name, typ, 'bad', 'OWN-UPLOAD-BAD', 'address', account=have['id'], account_new=False)
                continue
            if have is not None:
                it['account'] = have['id']
            ip = ip_of(it['host'])
            k = dict(account=have['id'] if have is not None else None, account_new=have is None, profile=None)
            if ip is None:
                row(name, typ, 'bad', 'OWN-HOST-NOT-IPV4', 'resolve', **k)
                continue
            dup = next((s['id'] for s in m.get('servers') or [] if s.get('pub') == it['pub'] and s.get('host') == ip and s.get('port') == it['port']
                        and s.get('del') is not True), None)
            key = 'wg:%s:%s:%s' % (it['pub'], ip, it['port'])
            if dup is not None or key in seen:
                row(name, typ, 'dup', 'OWN-EDIT-DUP', 'dup' if dup is not None else 'upload', it, dup=dup, **k)
                continue
            seen[key] = True
            row(name, typ, 'account' if have is not None else 'new', 'OWN-EDIT-ADDED', None, it, **k)
            continue
        text, failed = _remotes(text, resolve, names)
        prof, blobs, bad = ov_ovprof.parse_profile(text)
        if bad is not None:
            row(name, typ, 'bad', 'OWN-UPLOAD-BAD', 'resolve' if bad['reason'] == 'remote' and failed else bad['reason'])
            continue
        e = _profile_of(prof, blobs, m, secrets)
        back = {v: h for h, v in sorted(names.items()) if v is not None}
        newp, gid = None, None
        if e is None:  # a12-111: a new provider / account - its own new profile (the login comes from the file or the page's form)
            newp = new_profile(prof, blobs, [name] + [back[s['host']] for s in prof['servers'] if s['host'] in back]
                               + [s['x509'] for s in prof['servers'] if isinstance(s.get('x509'), str)])
            g = next((x for x in groups if _same_new(x[0], newp)), None)
            if g is None:
                g = [newp, 'p%d' % (len(groups) + 1)]
                groups.append(g)
            newp, gid = g[0], g[1]
        strict = e is not None and any(isinstance(s.get('x509'), str) for s in ov_import.ov_hosts(e))
        for s in prof['servers']:
            it = {'proto': 'ovpn', 'host': s['host'], 'port': s['port'], 'transport': s['proto']}
            if e is not None:
                it['profile'] = e['id']
            else:
                it['newprof'] = newp
            hn = back.get(s['host'])
            if hn is not None:
                it['host'] = hn
            if s.get('x509') is not None:
                it['x509'] = s['x509']
                if s.get('x509_type') is not None:
                    it['x509_type'] = s['x509_type']
            if label is not None:
                it['name'] = label if len(prof['servers']) == 1 else ('%s %d %s' % (label, s['port'], s['proto']))[:ov_servers.NAME_MAX]
            c = ov_import.host_place(s)[1] or ov_import.place(label, hn, None)[0]
            if c is not None:
                it['country'] = c
            k = dict(account=None, account_new=False, profile=e['id']) if e is not None else dict(
                account=None, account_new=True, profile=None, group=gid, login='file' if 'auth' in newp else 'need',
                provider=newp['provider'], plan=newp.get('plan'),
                warn=None if ov_ovpn.PROVIDERS[newp['provider']]['ovpn'] else C('OWN-OVPN-PROVIDER-NO-OVPN'))
            if strict and s.get('x509') is None:
                row(name, typ, 'bad', 'OWN-UPLOAD-BAD', 'x509', **k)
                continue
            key = ov_import.ov_key(s)
            dup = next((h['id'] for e2 in ov_import.ov_entries(m) for h in ov_import.ov_hosts(e2) if ov_import.ov_key(h) == key), None)
            if dup is not None or key in seen:
                row(name, typ, 'dup', 'OWN-EDIT-DUP', 'dup' if dup is not None else 'upload', it, dup=dup, **k)
                continue
            seen[key] = True
            row(name, typ, 'account' if e is not None else 'new', 'OWN-EDIT-ADDED', None, it, **k)
    return stash, rows, {h: v for h, v in names.items() if v is not None}


def kind(name, data):
    """'.zip' | '.conf' | '.ovpn' by the name, else by the content ('zip') -> 'zip' | 'file' | None."""
    low = name.lower()
    if low.endswith('.zip') or data[:4] == b'PK\x03\x04':
        return 'zip'
    return 'file' if low.endswith(EXTS) else None


def name_safe(v):
    """The file name the browser gives: shown only, never a path."""
    return isinstance(v, str) and 1 <= len(v) <= 128 and not any(ord(c) < 32 or ord(c) == 127 or c in '/\\' for c in v)


X509_TYPES = ov_ovpn.X509_TYPES
