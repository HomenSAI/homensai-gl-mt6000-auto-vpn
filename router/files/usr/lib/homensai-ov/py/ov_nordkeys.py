# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-111 nordkeys (F3, MT6000 01.12.2026 16:53): the NordVPN WireGuard servers GL keeps WITHOUT a key.

GL's NordVPN provider list (wireguard.peer_N, group of the provider, auth_type 2) keeps the server key, the account key and the
address ONLY for the peer the owner chose (MT6000: 17 peers ua65..ua78 Kyiv + de1550/1554/1558/1562/1666 Berlin, the key and the
end_point only at peer_2017 ua65); the others carry name + location, GL asks NordVPN when one is chosen. Without this module the
import skips them (VPN-OWN-003) and «Свой VPN» has 1 WireGuard server instead of 17.

This module decides which keyless peer the module may complete itself and builds the record that WAITS for the server's public key
and station from the NordVPN server list (the import hook keyless() of ov_import.import_gl puts it into model['wait'][].keyless;
ov_proof.wanted / judge(pub=None) / apply_key / join take it from there). Rules:
  - only a peer whose name is a NordVPN server name (xxNNN.nordvpn.com) and that has NO key and NO address of its own
    (private_key / public_key / preshared key / end_point all absent): a peer with any of them is GL's own data, never completed;
  - the account (private key, tunnel address, MTU, DNS) = the identity of the NordVPN peer of the same GL group that has one
    (NordLynx: one key and one address per account); no such identity = VPN-OWN-683, the peer stays skipped;
  - the setting nord_keys (page «Настройки», 1 on - the default, 0 off): off = VPN-OWN-682, the peer stays skipped;
  - the module's OWN copy only: GL's /etc/config/wireguard is never written; no key is read, logged or printed here.
The request for the key and the station: ov_proof through a live VPN device only (never directly), bounded and cached by its run
cadence (ov_proof.due / MAX_COUNTRIES / MAX_WANT); a refused or missing record keeps the peer skipped with its code.
Pure: no I/O. Lua twin: lua/ov_nordkeys.lua (must answer alike)."""
import re

NAME = re.compile(r'[a-z]{2}[0-9]{1,5}\.nordvpn\.com\Z')  # ua65.nordvpn.com (the NordVPN server name the proof asks for)
PORT = 51820  # NordLynx: the port of every NordVPN WireGuard server (GL writes it into the end_point of the chosen peer)
DEFAULT_KEEPALIVE = 25
OWN_DATA = ('private_key', 'public_key', 'presharedkey', 'preshared_key', 'end_point', 'endpoint')
LOCATION = re.compile(r'[A-Za-z .-]{1,40},([A-Za-z .-]{1,40})\Z')  # GL 'location' of a provider peer: 'Ukraine,Kyiv'
GROUP = re.compile(r'[0-9]{1,9}\Z')
DEFAULT = 1  # the setting nord_keys: on by default (owner rule «every behaviour follows the settings»)


def _one(v):
    if isinstance(v, list):
        return v[0] if len(v) == 1 and isinstance(v[0], str) else None
    return v if isinstance(v, str) else None


def on(v):
    """The setting nord_keys -> False for 0 / '0' / false only; True for 1, absent and anything else (the default on)."""
    return not (v is False or v == '0' or (isinstance(v, (int, float)) and not isinstance(v, bool) and v == 0))


def name_of(sec):
    """A GL peer section -> its NordVPN server name (lower case) when the peer is keyless, else None (not ours: VPN-OWN-003 only)."""
    if not isinstance(sec, dict):
        return None
    for k in OWN_DATA:
        v = sec.get(k)
        if v is not None and v != '' and v != []:
            return None
    n = _one(sec.get('name'))
    n = n.lower() if isinstance(n, str) else None
    return n if n is not None and NAME.match(n) else None


def city_of(sec):
    """GL 'location' 'Ukraine,Kyiv' -> 'kyiv' (the form of the pool place: lower case, '-' for a space) | None."""
    m = LOCATION.match(_one(sec.get('location')) or '') if isinstance(sec, dict) else None
    if not m:
        return None
    c = re.sub(r'[ .]+', '-', m.group(1).strip().lower()).strip('-')
    return c if re.match(r'[a-z-]{1,40}\Z', c) else None


def keepalive_of(sec):
    v = _one(sec.get('persistent_keepalive')) if isinstance(sec, dict) else None
    if isinstance(v, str) and re.match(r'[0-9]{1,6}\Z', v) and int(v) <= 65535:
        return int(v)
    return DEFAULT_KEEPALIVE


def record(sec, group, iid, enabled=DEFAULT):
    """A keyless GL peer -> (record, None) | (None, refusal key) | (None, None) (not a keyless NordVPN peer of this group).
    sec = the GL peer section ('.name' = peer_N), group = the GL group of the tunnel's peer, iid = the NordVPN identity of that
    group in the copy (None = none). The record: {'name', 'source', 'identity', 'port', 'keepalive', 'country', 'city', 'group',
    'provider'} - the server key and the station come from the NordVPN list through a tunnel (ov_proof)."""
    name = name_of(sec)
    if name is None or not isinstance(sec.get('.name'), str):
        return None, None
    g = _one(sec.get('group_id'))
    if g is None or not GROUP.match(g) or g != group:
        return None, None
    if not on(enabled):
        return None, 'OWN-NORDKEY-OFF'
    if not isinstance(iid, str) or not iid:
        return None, 'OWN-NORDKEY-NO-ACCOUNT'
    return {'name': name, 'source': 'wireguard:' + sec['.name'], 'identity': iid, 'port': PORT, 'keepalive': keepalive_of(sec),
            'country': name[:2], 'city': city_of(sec), 'group': g, 'provider': 'nordvpn'}, None


def hook(sec, group, iid, opts, note):
    """The body of the import hook keyless(sec, group, iid) (ov_import.import_gl, a12-111 mt6000fit) - one line there:
        return ov_nordkeys.hook(peer_by.get(sec), group, iid, opts, lambda k, s: _note(notes, k, s))
    opts['nord_keys'] = the setting (ov_main.cmd_import / gl_sync pass it; absent = on). A refusal is noted once per peer
    (VPN-OWN-682 / 683, source wireguard:peer_N) beside the VPN-OWN-003 the import notes for it. -> the record | None."""
    rec, why = record(sec, group, iid, (opts or {}).get('nord_keys', DEFAULT) if isinstance(opts, dict) else DEFAULT)
    if why is not None and note is not None:
        note(why, 'wireguard:' + sec['.name'])
    return rec


def wanted(items, enabled=DEFAULT):
    """The items of a proof run (ov_proof.wanted) with the setting applied: off = the keyless ones ('k' == 'key') are not asked."""
    return [x for x in items or [] if on(enabled) or not (isinstance(x, dict) and x.get('k') == 'key')]
