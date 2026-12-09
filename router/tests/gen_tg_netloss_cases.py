# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a12-111 rc2: writes router/tests/tg_netloss_cases.json - the inputs of tg_own.netloss_lines (fake module files exactly per
private/fix-a1270/stick-week/CONTRACT-NETLOSS.md: <ram>/netloss.json, <conf>/netloss-hist.json, model.json, ovpn.json, a small ov_codes.lua)
and the answers of the Python reference. tests/test_tg_netloss.py pins the important answers by hand and checks the file is current;
tests/lua/test_tg_netloss.lua checks the Lua twin gives the same answers. The code table and the code lines are FAKE (stubs inside this
file), so the cases do not depend on the repository's error table. Run: python3 router/tests/gen_tg_netloss_cases.py"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'files', 'usr', 'lib', 'homensai-vpn'))
import tg_own as O  # noqa: E402

C, R = O.CONF, O.RAM
NOW = 1800003600  # the wall clock of the message (2027-01-14 ... local = +3600)
TZ = 3600
T0 = NOW - 600  # the start of the main episode
# code -> (key, class, EN title, RU title): the fake code table and the fake code lines
CODES = {'VPN-OWN-012': ('OWN-SERVER-CHANGE', 'info', 'In-channel server change', 'Смена сервера внутри канала'),
         'VPN-OWN-054': ('OWN-PROBE-FAIL', 'temp', 'The traffic probe failed', 'Проба трафика не прошла'),
         'VPN-OWN-060': ('OWN-WAN-DOWN', 'temp', 'No WAN', 'Нет WAN'),
         'VPN-OWN-175': ('OWN-BRIDGE', 'info', 'The bridge', 'Мост'),
         'VPN-OWN-290': ('OWN-OVPN-HOST-TRY', 'info', 'An OpenVPN host attempt', 'Попытка хоста OpenVPN'),
         'VPN-OWN-560': ('OWN-PROVIDER-FAILOVER', 'temp', 'The network moved to the reserve provider', 'Сеть перешла на резервного провайдера'),
         'VPN-OWN-571': ('OWN-PROVIDER-NO-RESERVE', 'perm', 'No reserve provider', 'Нет резервного провайдера'),
         'VPN-OWN-670': ('OWN-NET-BACK', 'info', 'The internet came back', 'Интернет вернулся'),
         'VPN-OWN-672': ('OWN-NET-FOLDED', 'info', 'Losses folded into one message', 'Пропажи сведены в одно сообщение'),
         'VPN-OWN-999': ('OWN-FAKE-UNKNOWN', 'info', 'Not in the table', 'Нет в таблице')}
CODES_LUA = '\n'.join('{"%s","%s","%s"' % (c, v[0], v[1]) for c, v in sorted(CODES.items() ) if c != 'VPN-OWN-999') + '\n'
KEYS = {v[0]: (c, v) for c, v in CODES.items()}


def line(key, lang):
    """the stub of errdb.code_line: «VPN-OWN-NNN (005-015-NNN) KEY — title», an unknown key as is."""
    if key not in KEYS:
        return key
    code, v = KEYS[key]
    n = code[-3:]
    return 'VPN-OWN-%s (005-015-%s) %s — %s' % (n, n, key, v[3] if lang == 'ru' else v[2])


MODEL = {'channels': [{'id': 'c0', 'role': 'pair', 'members': ['t1', 'o1'], 'active': 't1'},
                      {'id': 'c1', 'role': 'lane', 'members': ['t2'], 'active': 't2', 'label': 'netflix'}],
         'tunnels': [{'id': 't1', 'dev': 'ovw0', 'active': 's1', 'servers': ['s1', 's9']},
                     {'id': 't2', 'dev': 'ovw1', 'active': 's2', 'servers': ['s2']}],
         'servers': [{'id': 's1', 'name': 'de1538.example-vpn.test', 'host': '203.0.113.10', 'country': 'de'},
                     {'id': 's9', 'name': 'de1402.example-vpn.test', 'host': '203.0.113.11', 'country': 'de'},
                     {'id': 's2', 'name': 'ro12.example-vpn.test', 'host': '203.0.113.20', 'country': 'RO'}],
         'openvpn': [{'id': 'o1', 'kind': 'ovpn', 'dev': 'ovo0', 'active': 0,
                      'servers': [{'id': 'h1', 'host': '198.51.100.5', 'name': 'es45.example-vpn.test', 'country': 'es'}]}]}
OVPN = {'o1': {'dev': 'ovo0', 'host': '198.51.100.5'}}


def ep(i, w0, ds, **kw):
    x = {'id': i, 'ch': 'c0', 'role': 'pair', 'u0': 100.0 + (w0 - (NOW - 86400) if w0 else i), 'u1': 100.0 + (w0 - (NOW - 86400) if w0 else i) + ds / 10.0, 'w0': w0, 'w1': w0 + ds // 10 if w0 else 0,
         'ds': ds, 'cause': 'server', 'code': 'VPN-OWN-054', 'from': {'t': 't1', 's': 's1', 'p': 'wg'}, 'to': {'t': 't1', 's': 's9', 'p': 'wg'},
         'end': 'answer', 'wan_s': 0, 'gap_s': 0, 'tried': 2, 'bridge': 0, 'steps': [], 'more': 0, 'mem': 345678, 'load': 12, 'b': '3f2a9c1e'}
    x.update(kw)
    return x


STEPS = [[30, 'VPN-OWN-054', 'tunnel=t1 server=s1'], [41, 'VPN-OWN-012', 'tunnel=t1 from=s1 to_server=s9'],
         [95, 'VPN-OWN-175', 'channel=c0'], [250, 'VPN-OWN-290', 'tunnel=o1 server=h1 ok=false'],
         [1210, 'VPN-OWN-560', 'provider=reserve'], [1850, 'VPN-OWN-999', 'x=1'], [2400, 'VPN-OWN-063', ''],
         [3615, 'VPN-OWN-060', 'wan=down']]
MAIN = ep(16, T0, 4130, cause='all-dead', steps=STEPS, more=3, bridge=1, tried=5, wan_s=12, gap_s=4,
          to={'t': 'o1', 's': 'h1', 'p': 'ovpn'})
SHORT = ep(15, T0 - 3000, 413, cause='wan', code='VPN-OWN-060', steps=[[20, 'VPN-OWN-060', 'wan=down'], [380, 'VPN-OWN-061', 'wan=up']],
           to={'t': 't1', 's': 's1', 'p': 'wg'})
GLEND = ep(17, NOW - 300, 700, cause='gl', code=None, end='gl', to=None, steps=[[10, 'VPN-OWN-229', '']])
OFFEND = ep(18, NOW - 200, 90, cause='unknown', end='off', to=None, steps=[])
LANE = ep(19, NOW - 100, 55, ch='c1', role='lane', cause='dns', code='VPN-OWN-571', **{'from': {'t': 't2', 's': 's2', 'p': 'wg'}}, steps=[])
LANE['to'] = {'t': 't2', 's': 's2', 'p': 'wg'}
NOCLOCK = ep(20, 0, 300, steps=[[5, 'VPN-OWN-054', '']])
MINIMAL = {'id': 21}
BLIPS = [[T0 - 2000, 31, 'c0'], [T0 - 1500, 22, 'c0'], [T0 - 100, 40, 'c1'], [NOW - 2000, 18, 'c0'], [0, 10, 'c0']]


def hist(rows):
    return json.dumps({'v': 1, 'e': rows})


def nl(items, blips=BLIPS, seq=None):
    return json.dumps({'v': 1, 'seq': seq or max([x['id'] for x in items] + [0]), 'told': 0, 'open': {}, 'items': items, 'blips': blips})


def row(x, kind='loss'):
    return [x['w0'], x['ds'], kind, x['ch'], x['id']]


HIST = hist([row(SHORT), row(MAIN), [T0 - 90000, 80, 'loss', 'c0', 12], [T0 - 700000, 90, 'loss', 'c0', 3], [T0 - 1000, 12, 'blip', 'c0', 0],
             row(GLEND), row(OFFEND), row(LANE)])
BASE = {C + '/model.json': json.dumps(MODEL), R + '/ovpn.json': json.dumps(OVPN), O.CODES_LUA: CODES_LUA,
        R + '/netloss.json': nl([SHORT, MAIN, GLEND, OFFEND, LANE, NOCLOCK, MINIMAL]), C + '/netloss-hist.json': HIST}


def files(**kw):
    out = dict(BASE)
    for k, v in kw.items():
        path = {'nl': R + '/netloss.json', 'hist': C + '/netloss-hist.json', 'model': C + '/model.json', 'codes': O.CODES_LUA}[k]
        if v is None:
            out.pop(path, None)
        else:
            out[path] = v
    return out


D = {'now': NOW, 'up': 5000, 'boot': 'x', 'tz': TZ, 'kind': None, 'internet': True}
# the lanes (owner 01.12: ONE message per loss of the LAN's internet; a lane loss goes into the pair's message or the count of the next one)
P30 = ep(30, NOW - 3000, 300, cause='wan', code='VPN-OWN-060', steps=[[10, 'VPN-OWN-060', 'wan=down']], to={'t': 't1', 's': 's1', 'p': 'wg'})
L31 = ep(31, NOW - 2000, 80, ch='c1', role='lane', cause='server', code='VPN-OWN-054', **{'from': {'t': 't2', 's': 's2', 'p': 'wg'}}, steps=[[10, 'VPN-OWN-054', '']])
P32 = ep(32, NOW - 1000, 600, cause='all-dead', steps=STEPS[:3], to={'t': 'o1', 's': 'h1', 'p': 'ovpn'})
L33 = ep(33, NOW - 995, 200, ch='c1', role='lane', cause='server', code='VPN-OWN-054', **{'from': {'t': 't2', 's': 's2', 'p': 'wg'}},
         steps=[[10, 'VPN-OWN-054', 'tunnel=t2 server=s2'], [60, 'VPN-OWN-012', 'tunnel=t2 to_server=s2']])
L34 = ep(34, NOW - 1010, 700, ch='c1', role='lane', cause='dns', code=None, end='gl', to=None, **{'from': {'t': 't2', 's': 's2', 'p': 'wg'}},
         steps=[[n * 10, 'VPN-OWN-054', ''] for n in range(1, 11)], more=2)
L35 = ep(35, NOW - 100, 50, ch='c1', role='lane', cause='server', code='VPN-OWN-054', **{'from': {'t': 't2', 's': 's2', 'p': 'wg'}}, steps=[])
LANE_SET = [P30, L31, P32, L33, L34, L35]
LANE_FILES = dict(BASE, **{R + '/netloss.json': nl(LANE_SET, blips=[]), C + '/netloss-hist.json': hist([row(x) for x in LANE_SET])})
MANY = [ep(100 + n, NOW - 3500 + n * 100, 120 + n, cause='server', steps=STEPS[:3 + n % 4]) for n in range(30)]
CASES = [
    ('episode-full', files(), D, '16', 'OWN-NET-BACK'),
    ('lanes-overlap', LANE_FILES, D, '32', 'OWN-NET-BACK'),
    ('lanes-none', LANE_FILES, D, '30', 'OWN-NET-BACK'),
    ('lane-only-request', LANE_FILES, D, '31', 'OWN-NET-BACK'),
    ('fold-lanes', LANE_FILES, D, '30-35', 'OWN-NET-FOLDED'),
    ('episode-wan-short', files(), D, '15', 'OWN-NET-BACK'),
    ('episode-gl', files(), D, '17', 'OWN-NET-BACK'),
    ('episode-mode-off', files(), D, '18', 'OWN-NET-BACK'),
    ('episode-lane', files(), D, '19', 'OWN-NET-BACK'),
    ('episode-noclock', files(), D, '20', 'OWN-NET-BACK'),
    ('episode-minimal', files(), D, '21', 'OWN-NET-BACK'),
    ('fold', files(), D, '15-17', 'OWN-NET-FOLDED'),
    ('fold-missing', files(), D, '13-16', 'OWN-NET-FOLDED'),
    ('fold-many', files(nl=nl(MANY), hist=hist([row(x) for x in MANY])), D, '100-129', 'OWN-NET-FOLDED'),
    ('no-netloss-file', files(nl=None), D, '16', 'OWN-NET-BACK'),
    ('damaged-netloss-file', files(nl='{broken'), D, '16', 'OWN-NET-BACK'),
    ('no-hist-file', files(hist=None), D, '16', 'OWN-NET-BACK'),
    ('no-model', files(model=None), D, '19', 'OWN-NET-BACK'),
    ('no-codes-table', files(codes=None), D, '16', 'OWN-NET-BACK'),
    ('bad-reason', files(), D, 'x-y', 'OWN-NET-BACK'),
    ('reason-none', files(), D, None, 'OWN-NET-BACK'),
    ('unknown-key', files(), D, '16', 'OWN-NOT-IN-TABLE'),
    ('no-blips', files(nl=nl([MAIN], blips=[])), D, '16', 'OWN-NET-BACK'),
    ('hostile-values', files(nl=nl([ep(16, T0, 100, cause=['x'], code=7, steps=[1, ['a'], [5, 'VPN-OWN-012', 'to_server=\x07evil'], [6, 7, 8]], tried='many',
                                      bridge=True, **{'from': 5}, to='x', more='lots')])), D, '16', 'OWN-NET-BACK'),
]
FITS = [('fit-half', files(), D, '16', 'OWN-NET-BACK', 1000)]


def build():
    out = {'codes': {k: [v[0], v[2], v[3]] for k, v in CODES.items() if True}, 'cases': []}

    def read(fs):
        return lambda p: fs.get(p)
    for name, fs, d, reason, key, *fit in CASES + FITS:
        ans = {}
        for lang in ('ru', 'en'):
            ans[lang] = O.netloss_lines(read(fs), d, lang, reason, line, key, *fit)
        out['cases'].append({'name': name, 'files': fs, 'd': d, 'reason': reason, 'key': key, 'fit': fit[0] if fit else None, 'out': ans})
    return out


if __name__ == '__main__':
    with open(os.path.join(HERE, 'tg_netloss_cases.json'), 'w', encoding='utf-8', newline='\n') as f:
        json.dump(build(), f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write('\n')
    print('tg_netloss_cases.json written')
