# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a12-108 tg: writes router/tests/tg_own_cases.json - the inputs of tg_own (fake module files, uptime, wall clock, boot id, layouts) and the
answers of the Python reference. tests/test_tg_own.py pins the important answers by hand and checks the file is current;
tests/lua/test_tg_own.lua checks the Lua twin gives the same answers. The code table (ov_codes.lua), places.json and the error table are the
repository files (the runners add them). Server names are fake. Run: python3 router/tests/gen_tg_own_cases.py"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
LIB = os.path.join(HERE, '..', 'files', 'usr', 'lib', 'homensai-vpn')
sys.path.insert(0, LIB)
import errdb  # noqa: E402
import tg_own as O  # noqa: E402

C, R = O.CONF, O.RAM
ERRDB = os.path.join(HERE, '..', 'files', 'www', 'luci-static', 'resources', 'homensai-vpn', 'errdb.txt')
CODES_FILE = os.path.join(HERE, '..', 'files', 'usr', 'lib', 'homensai-ov', 'lua', 'ov_codes.lua')
PLACES_FILE = os.path.join(LIB, 'places.json')
BOOT = '1f0e8d7c-6b5a-4938-8271-605f4e3d2c1b'
NOW = 1800003600  # wall clock of the message
TZ = 3600  # Europe/Berlin in winter
UP = 300  # uptime of the message: power back = NOW - UP

MODEL = {'channels': [{'id': 'c1', 'role': 'pair', 'members': ['t1', 'o1'], 'active': 't1'},
                      {'id': 'c2', 'role': 'lane', 'members': ['t2'], 'active': 't2', 'label': 'c2'},
                      {'id': 'c3', 'role': 'lane', 'members': ['o1'], 'active': 'o1', 'targets': {'set': 'netflix'}},
                      {'id': 'c4', 'role': 'lane', 'members': ['t3'], 'active': 't3', 'enabled': False}],
         'tunnels': [{'id': 't1', 'dev': 'ovw0', 'active': 's1', 'servers': ['s1', 's9']},
                     {'id': 't2', 'dev': 'ovw1', 'active': 's2', 'servers': ['s2']}],
         'servers': [{'id': 's1', 'name': 'de1538.example-vpn.test', 'host': '203.0.113.10', 'country': 'de'},
                     {'id': 's9', 'name': 'de1402.example-vpn.test', 'host': '203.0.113.11', 'country': 'de'},
                     {'id': 's2', 'name': 'ro12.example-vpn.test', 'host': '203.0.113.20', 'country': 'RO'}],
         'openvpn': [{'id': 'o1', 'kind': 'ovpn', 'dev': 'ovo0', 'active': 0,
                      'servers': [{'id': 'h1', 'host': '198.51.100.5', 'name': 'es45.example-vpn.test', 'country': 'es'}]}]}
OVPN = {'o1': {'dev': 'ovo0', 'host': '198.51.100.5'}}
PREV = {'b': 'old-boot', 'u': 86000, 'w': NOW - UP - 30, 'net': 1}
BT = {'v': 1, 'b': BOOT, 'start': 41, 'tun': 70, 'net': 112, 'prev': PREV,
      'ch': {'c1': {'u': 112, 'r': 'pair', 't': 't1', 's': 's1', 'p': 'wg'},
             'c2': {'u': 130, 'r': 'lane', 't': 't2', 's': 's2', 'p': 'wg'},
             'c3': {'u': 271, 'r': 'lane', 't': 'o1', 's': 'h1', 'p': 'ovpn'}}}


def core(bt=BT, up=UP - 1, synced=True, boot=BOOT, q=None):
    x = {'v': 1, 'seq': 9, 't': NOW - 1, 'synced': synced, 'boot': boot, 'up': up, 'mode': 'on',
         'channels': [{'id': 'c1', 'role': 'pair', 'carrier': 't1', 'server': 's1'}, {'id': 'c2', 'role': 'lane', 'carrier': 't2', 'server': 's2'},
                      {'id': 'c3', 'role': 'lane', 'carrier': 'o1'}],
         'q': q if q is not None else {'t1': {'rtt': 41, 'loss': 0}, 't2': {'rtt': 63, 'loss': 25}, 'o1': {'loss': 60}}}
    if bt is not None:
        x['bt'] = bt
    return json.dumps(x)


def cstate(up=UP - 1, boot=BOOT, lanes=True, carrier='alive'):
    """a13-137 F13: the page's core state <ram>/core-state.json (ov_state.build: meta, pair.carrier, lanes[].via + state + facts) - the one
    source of the verdicts (fresh, carriers, lamps) of the Telegram section"""
    x = {'meta': {'v': 1, 'seq': 9, 'boot': boot, 'up': up, 'stale_after_s': 30, 'source': 'daemon'},
         'pair': {'channel': 'c1', 'carrier': {'tunnel': 't1', 'server': 's1', 'state': carrier, 'facts': {'tunnel': {'ms': 41.2, 'loss': 0}}}},
         'lanes': [{'id': 'c2', 'state': 'alive', 'via': {'tunnel': 't2', 'server': 's2'}, 'facts': {'tunnel': {'ms': 63, 'loss': 25}}},
                   {'id': 'c3', 'state': 'dead', 'via': {'tunnel': 'o1', 'server': 'h1'}, 'facts': {'tunnel': {'ms': None, 'loss': 60}}}]
         if lanes else []}
    return json.dumps(x)


EVENTS = '\n'.join(['39.120 VPN-OWN-052 owned=x', '41.500 VPN-OWN-380 kind=switch', '60.000 VPN-OWN-054 tunnel=t1', '61.000 VPN-OWN-054 tunnel=t1',
                    '95.250 VPN-OWN-062 tunnel=t1', '96.000 VPN-OWN-002', '150.000 VPN-OWN-012 tunnel=t2']) + '\n'
TRANS = {'v': 1, 'kinds': {}, 'recent': [
    {'k': 'server-change', 'ds': 124, 'ch': 'c1', 'f': 't1', 'fs': 's9', 'fp': 'wg', 't': 't1', 'ts': 's1', 'tp': 'wg', 'w': NOW - 2400, 'n': 2},
    {'k': 'protocol-change', 'ds': 805, 'ch': 'c1', 'f': 't1', 'fs': 's1', 'fp': 'wg', 't': 'o1', 'ts': 'h1', 'tp': 'ovpn', 'w': NOW - 3000},
    {'k': 'bridge-start', 'ds': 31, 'ch': 'c1', 'b': 1, 'w': NOW - 3100},
    {'k': 'server-change', 'ds': 50, 'ch': 'c2', 'f': 't2', 'fs': 's2', 'fp': 'wg', 't': 't2', 'ts': 's2', 'tp': 'wg', 'w': NOW - 1200},
    {'k': 'recovered', 'ds': 20, 'ch': 'c1', 'w': NOW - 9000},
    {'k': 'recovered', 'ds': 20, 'ch': 'c1'}]}
TLOG = {'v': 1, 'open': {}, 'done': [{'k': 'switch', 'b': 'old-boot', 'u': 85990, 'w': NOW - UP - 40, 'key': 'sw:c2', 'ch': 'c2', 'r': 'VPN-OWN-380',
                                      'i': 1, 'a': 'continue'}]}
LANE_VIA_PAIR = json.dumps(dict(json.loads(cstate(up=3999)), lanes=[
    {'id': 'c2', 'state': 'checking', 'via': {'tunnel': 't1', 'server': 's1'}, 'facts': {'tunnel': {'ms': 41.2, 'loss': 0}}},
    {'id': 'c3', 'state': 'dead', 'via': {'tunnel': 'o1', 'server': 'h1'}, 'facts': {'tunnel': {'ms': None, 'loss': 60}}}]))
BASE = {C + '/model.json': json.dumps(MODEL), R + '/ovpn.json': json.dumps(OVPN), R + '/core.json': core(), R + '/core-state.json': cstate(),
        R + '/events.log': EVENTS, R + '/transitions.json': json.dumps(TRANS), C + '/trans-log.json': json.dumps(TLOG),
        C + '/mode.json': json.dumps({'mode': 'on'}), O.BOARD: 'glinet,gl-mt3000\n',
        R + '/daemon.pid': '4242', '/proc/4242/cmdline': 'python3\x00/usr/lib/homensai-ov/py/ov_main.py\x00daemon\x00'}  # R3-7: a live daemon


def files(**kw):
    out = dict(BASE)
    if 'core' in kw and 'state' not in kw:  # the daemon publishes both in the same tick: the core state follows the snapshot's up / boot
        c = json.loads(kw['core']) if kw['core'] is not None else None
        kw = dict(kw, state=cstate(up=c['up'], boot=c['boot']) if c is not None else None)
    for k, v in kw.items():
        path = {'model': C + '/model.json', 'core': R + '/core.json', 'state': R + '/core-state.json', 'events': R + '/events.log', 'trans': R + '/transitions.json', 'tlog': C + '/trans-log.json',
                'mode': C + '/mode.json', 'board': O.BOARD, 'pid': R + '/daemon.pid', 'proc': '/proc/4242/cmdline'}[k]
        if v is None:
            out.pop(path, None)
        else:
            out[path] = v
    return out


D = {'now': NOW, 'up': UP, 'boot': BOOT, 'tz': TZ, 'kind': 'power-cut', 'internet': True}
NOTICES = [
    ('cut-exact', files(), D, 'OWN-TRANS-POWERCUT'),
    ('boot-online', files(), dict(D, kind=None), 'OWN-BOOT-ONLINE'),
    ('reboot-noclock', files(core=core(synced=False)), dict(D, kind='reboot', internet=None), 'OWN-BOOT-ONLINE'),
    ('no-prev', files(core=core(bt=dict(BT, prev=None))), D, 'OWN-TRANS-POWERCUT'),
    ('net-not-yet', files(core=core(bt={'v': 1, 'b': BOOT, 'start': 41, 'tun': 70, 'prev': PREV, 'ch': {}})), dict(D, internet=False),
     'OWN-TRANS-POWERCUT'),
    ('no-bt', files(core=core(bt=None)), D, 'OWN-TRANS-POWERCUT'),
    ('late-start', files(core=core(bt=dict(BT, start=900))), D, 'OWN-GL-HOLD'),
    ('other-boot-core', files(core=core(boot='another-boot')), D, 'OWN-TRANS-POWERCUT'),
    ('no-board-no-errors', files(board=None, events=None), dict(D, kind='crash'), 'OWN-BOOT-ONLINE'),
]
REPORTS = [
    ('own-60', files(core=core(up=3999)), dict(D, up=4000), 60),
    ('own-boot-in', files(), D, 60),
    ('own-stale', files(core=core(up=100)), dict(D, up=4000), 60),
    ('own-nocore', files(core=None), dict(D, up=4000), 60),
    ('own-quiet', files(trans=json.dumps({'v': 1, 'kinds': {}, 'recent': []}), tlog=None, events=None), dict(D, up=40000), 60),
    ('own-day', files(core=core(up=39999)), dict(D, up=40000), 1440),
    # a13-152 «единое ядро»: the last 24 hours = stats24 of the state (the page «Статистика»), a line's Cyrillic name stays
    ('own-day-core', files(state=json.dumps(dict(json.loads(cstate()), stats24={'vpn_pct': 97.5, 'down_s': 2100, 'gaps': {'n': 32, 'longest_s': 303}})),
                           model=json.dumps(dict(MODEL, channels=[dict(c, label='Украина: банки') if c['id'] == 'c2' else c for c in MODEL['channels']]))), D, 1440),
    # ... and the last 50 transitions that start later than the period are said to be only that part of it
    ('own-part', files(trans=json.dumps(dict(TRANS, recent=[{'k': 'server-change', 'ds': 100, 'ch': 'c1', 'f': 't1', 'fs': 's9', 'fp': 'wg', 't': 't1',
                                                            'ts': 's1', 'tp': 'wg', 'w': NOW - 60 * (i + 1)} for i in range(50)]))), D, 1440),
    # a13-137 F13: the verdicts come from the core state only - a fresh core.json without it is no current state; the carrier the page
    # shows as «checking» is never a green lamp in Telegram, whatever its ping says
    ('own-core-without-state', files(core=core(up=3999), state=None), dict(D, up=4000), 60),
    ('own-state-checking', files(core=core(up=3999), state=cstate(up=3999, carrier='checking')), dict(D, up=4000), 60),
    # a13-137 R2-6 (Codex 6.3 re-review №6): a lane through the pair's tunnel has its own verdict - its «checking» is never the pair's green
    ('own-lane-via-pair-checking', files(core=core(up=3999), state=LANE_VIA_PAIR), dict(D, up=4000), 60),
    # a13-137 R2-7: the rpc's freshness rule - the daemon that wrote the state is gone (its pid no module daemon) = no current state at once
    ('own-daemon-gone', files(core=core(up=3999), state=cstate(up=3999), proc=None), dict(D, up=4000), 60),
    ('own-daemon-no-pid', files(core=core(up=3999), state=cstate(up=3999), pid=None), dict(D, up=4000), 60),  # R3-7: the rpc's rule
    ('own-daemon-alive', files(core=core(up=3999), state=cstate(up=3999)), dict(D, up=4000), 60),
]
WAITS = [
    ('wait-net', files(core=core(bt={'v': 1, 'b': BOOT, 'start': 41, 'ch': {}})), D, {'kind': 'power-cut', 'b': BOOT, 't': NOW - 200}),
    ('send-net-known', files(), D, {'kind': 'power-cut', 'b': BOOT, 't': NOW - 200}),
    ('send-late', files(core=core(bt={'v': 1, 'b': BOOT, 'start': 41, 'ch': {}})), dict(D, up=700), {'kind': 'power-cut', 'b': BOOT, 't': NOW - 200}),
    ('send-mode-off', files(core=core(bt={'v': 1, 'b': BOOT, 'start': 41, 'ch': {}}), mode=json.dumps({'mode': 'off'})), D,
     {'kind': 'power-cut', 'b': BOOT, 't': NOW - 200}),
    ('send-other-boot', files(core=core(bt={'v': 1, 'b': BOOT, 'start': 41, 'ch': {}})), D, {'kind': 'power-cut', 'b': 'x', 't': NOW - 200}),
    ('send-not-timeline', files(core=core(bt={'v': 1, 'b': BOOT, 'start': 41, 'ch': {}})), D, {'kind': 'all-dead', 'b': BOOT, 't': NOW - 200}),
    ('gl-hold-in-window', files(), D, {'kind': 'gl-hold', 'b': BOOT, 't': NOW - 200}),
    ('gl-hold-later', files(), dict(D, up=4000), {'kind': 'gl-hold', 'b': BOOT, 't': NOW - 100}),
]


def repo_read(fs):
    with open(CODES_FILE, encoding='utf-8') as f:
        codes = f.read()
    with open(PLACES_FILE, encoding='utf-8') as f:
        places = f.read()
    full = dict(fs, **{O.CODES_LUA: codes, O.PLACES: places})
    return lambda p: full.get(p)


def line(key, lang):
    return errdb.code_line(key, lang, ERRDB)


FACTS = {'mode': 'own', 'test': False, 'auto': None, 'gl': None, 'proto': 'WireGuard', 'server': 'de1538.example-vpn.test (DE)',
         'internet': True, 'lines': 3}
TEXTS = [
    ('power-cut-continue', {'n': 4, 't': NOW - 200, 'kind': 'power-cut', 'code': 'VPN-OWN-380', 'key': 'OWN-TRANS-POWERCUT', 'reason': 'continue',
                            'b': BOOT}),
    ('boot-test', {'n': 5, 't': NOW - 100, 'kind': 'boot', 'code': 'VPN-OWN-491', 'key': 'OWN-BOOT-ONLINE', 'reason': '', 'b': BOOT, 'test': True}),
    ('gl-hold-boot', {'n': 6, 't': NOW - 100, 'kind': 'gl-hold', 'code': 'VPN-OWN-229', 'key': 'OWN-GL-HOLD', 'reason': 'boot-enabling', 'b': BOOT}),
]


def build():
    import telegram_report
    out = {'notice': [], 'report': [], 'waits': [], 'texts': [], 'facts': FACTS}
    for name, item in TEXTS:
        ans = {}
        for lay in O.LAYOUTS:
            for lang in ('ru', 'en', None):
                ans[lay + ':' + str(lang)] = telegram_report.ownvpn_timeline_text(item, lang, D, lay, FACTS, repo_read(BASE))
        out['texts'].append({'name': name, 'item': item, 'out': ans})
    for name, fs, d, key in NOTICES:
        ans = {}
        for lay in O.LAYOUTS:
            for lang in ('ru', 'en'):
                ans[lay + ':' + lang] = O.notice_lines(repo_read(fs), d, lang, lay, line, key, ['EXTRA ' + lang])
        out['notice'].append({'name': name, 'files': fs, 'd': d, 'key': key, 'out': ans})
    for name, fs, d, minutes in REPORTS:
        ans = {}
        for lay in O.LAYOUTS:
            for lang in ('ru', 'en'):
                ans[lay + ':' + lang] = O.report_lines(repo_read(fs), d, lang, lay, line, minutes)
        out['report'].append({'name': name, 'files': fs, 'd': d, 'minutes': minutes, 'out': ans})
    for name, fs, d, item in WAITS:
        out['waits'].append({'name': name, 'files': fs, 'd': d, 'item': item, 'waits': O.waits(repo_read(fs), d, item),
                             'timeline': O.timeline_item(item, d)})
    return out


if __name__ == '__main__':
    with open(os.path.join(HERE, 'tg_own_cases.json'), 'w', encoding='utf-8', newline='\n') as f:
        json.dump(build(), f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write('\n')
    print('tg_own_cases.json written')
