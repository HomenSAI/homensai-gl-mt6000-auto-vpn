# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a12-103: writes router/tests/tg_mode_cases.json - the inputs of tg_mode (fake files, status, uptime, texts) and the answers of the Python
reference. tests/test_tg_mode.py pins the important answers by hand and checks the file is current; tests/lua/test_tg_mode.lua checks the
Lua twin gives the same answers. Server names are fake. Run: python3 router/tests/gen_tg_mode_cases.py"""
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'files', 'usr', 'lib', 'homensai-vpn'))
import tg_mode as T  # noqa: E402

C, R = T.CONF, T.RAM
MODEL = {'channels': [{'id': 'c1', 'role': 'pair', 'members': ['t1', 'o1'], 'active': 't1'},
                      {'id': 'c2', 'role': 'lane', 'members': ['t2'], 'active': 't2'},
                      {'id': 'c3', 'role': 'lane', 'members': ['t3'], 'active': 't3', 'enabled': False}],
         'tunnels': [{'id': 't1', 'dev': 'ovw0', 'active': 's1', 'servers': ['s1', 's2']},
                     {'id': 't2', 'dev': 'ovw1', 'active': 's2', 'servers': ['s2']}],
         'servers': [{'id': 's1', 'name': 'de901.example-vpn.test', 'host': '203.0.113.10', 'country': 'de', 'city': 'Frankfurt'},
                     {'id': 's2', 'name': 'nl77.example-vpn.test', 'host': '203.0.113.20', 'country': 'NL', 'city': 'Amsterdam'}],
         'openvpn': [{'id': 'o1', 'kind': 'ovpn', 'dev': 'ovo0', 'active': 0,
                      'servers': [{'id': 'h1', 'host': '198.51.100.5', 'name': 'pl12.example-vpn.test', 'country': 'pl'}]}]}


def eg(up, devs):
    return json.dumps({'v': 1, 'up': up, 'devs': devs})


ON = json.dumps({'mode': 'on'})
SPEED = json.dumps({'schema': 1, 'data': {'results': [{'time': 1796200000, 'download_mbps': 88.0, 'upload_mbps': 20.0},
                                                         {'time': 1796215501, 'download_mbps': 45.3, 'upload_mbps': 9.46}]}})
GATHER = [
    ('gl-auto-off', {C + '/mode.json': json.dumps({'mode': 'off'}), T.AUTO_RETIRED_FLAG: ''},
     {'profiles': [{'id': 'p1', 'interface': 'wgclient2', 'role': 'source'}, {'id': 'p2', 'interface': None}]}, 1000),
    ('gl-missing-file', {}, {'profiles': []}, 1000),
    ('gl-status-unknown', {T.AUTO_RETIRED_FLAG: ''}, None, None),
    ('gl-two-clients-test', {T.TEST_MARK: '', T.AUTO_RETIRED_FLAG: ''},
     {'profiles': [{'interface': 'wgclient1'}, {'interface': 'ovpnclient3'}, {'interface': 'wgclient1'}, {'interface': 'bad name!'}]}, 5),
    ('own-wg', {C + '/mode.json': ON, C + '/model.json': json.dumps(MODEL), T.SPEED_FILE: SPEED,
                R + '/egress.json': eg(1000, [{'dev': 'ovw0', 'tunnel': 't1', 'role': 'pair', 'ok': 995},
                                              {'dev': 'ovw1', 'tunnel': 't2', 'role': 'lane', 'ok': 1000}])}, None, 1010),
    # a12-112 (owner 02.12.2026 13:58): the last known speed - only one direction, a damaged file, rows without a speed
    ('gl-speed-down-only', {C + '/mode.json': json.dumps({'mode': 'off'}), T.SPEED_FILE: json.dumps({'schema': 1, 'data': {'results': [
        {'time': 1796215000, 'download_mbps': 7.26, 'upload_mbps': None}, {'time': 1796216000, 'phase': 'failed'}, 'junk']}})},
     {'profiles': [{'interface': 'wgclient1'}]}, 5),
    ('gl-speed-damaged', {C + '/mode.json': json.dumps({'mode': 'off'}), T.SPEED_FILE: '{broken'}, {'profiles': []}, 5),
    ('own-ovpn', {C + '/mode.json': ON, C + '/model.json': json.dumps(MODEL), R + '/ovpn.json': json.dumps({'o1': {'dev': 'ovo0', 'host': '198.51.100.5'}}),
                  R + '/egress.json': eg(1000, [{'dev': 'ovo0', 'tunnel': 'o1', 'role': 'pair', 'ok': 1000}])}, None, 1001),
    ('own-ovpn-unknown-host', {C + '/mode.json': ON, C + '/model.json': json.dumps(MODEL), R + '/ovpn.json': json.dumps({'o1': {'dev': 'ovo0', 'host': '192.0.2.9'}}),
                               R + '/egress.json': eg(1000, [{'dev': 'ovo0', 'tunnel': 'o1', 'role': 'pair', 'ok': 1000}])}, None, 1001),
    ('own-pair-silent', {C + '/mode.json': ON, C + '/model.json': json.dumps(MODEL),
                         R + '/egress.json': eg(1000, [{'dev': 'ovw0', 'tunnel': 't1', 'role': 'pair', 'ok': 800},
                                                       {'dev': 'ovw1', 'tunnel': 't2', 'role': 'lane', 'ok': 1000}])}, None, 1000),
    ('own-egress-stale', {C + '/mode.json': ON, C + '/model.json': json.dumps(MODEL),
                          R + '/egress.json': eg(100, [{'dev': 'ovw0', 'tunnel': 't1', 'role': 'pair', 'ok': 100}])}, None, 1000),
    ('own-nothing-known', {C + '/mode.json': ON}, None, None),
    ('own-damaged-model', {C + '/mode.json': ON, C + '/model.json': '{broken', R + '/egress.json': '[]'}, None, 10),
    ('own-hostile-name', {C + '/mode.json': ON, C + '/model.json': json.dumps(dict(MODEL, servers=[
        {'id': 's1', 'name': 'evil\nname<script>' + 'x' * 60, 'country': 'Germany', 'city': 'Mü nchen'}])),
        R + '/egress.json': eg(50, [{'dev': 'ovw0', 'tunnel': 't1', 'role': 'pair', 'ok': 50}])}, None, 50),
    ('enabling', {C + '/mode.json': json.dumps({'mode': 'enabling'})}, None, 1),
    ('restoring', {C + '/mode.json': json.dumps({'mode': 'restoring'})}, None, 1),
    ('hold', {C + '/mode.json': json.dumps({'mode': 'restoring'}), C + '/gl-hold.json': '{"t":1}'}, None, 1),
    ('orphan-hold', {C + '/mode.json': json.dumps({'mode': 'off'}), C + '/orphan-hold': 'devs=wgclient2'}, None, 1),
    ('damaged-mode', {C + '/mode.json': '{nope'}, None, 1),
    ('empty-mode', {C + '/mode.json': ''}, None, 1),
    ('missing-with-mark', {C + '/gl-backup.json': '{}'}, None, 1),
    ('strange-mode', {C + '/mode.json': json.dumps({'mode': 'sideways'}), T.TEST_MARK: ''}, None, 1),
]

TEXTS = [
    ('code-first', 'VPN-SRV-048 (005-010-048) FW3-TUNNEL-ZONE-MISSING — GL firewall settings have no zone for the tunnel\nRecreate the line.'),
    ('bilingual', 'VPN-SRV-049 (005-010-049) FW3-TUNNEL-ZONE-RESTORED — The zone was recreated\nNothing to do.\n\n'
                  'VPN-SRV-049 (005-010-049) FW3-TUNNEL-ZONE-RESTORED — Зона создана заново\nДелать ничего не нужно.'),
    ('title-then-code', 'HomenSAI Auto VPN: internet is back after a power cut\nCode: TELEGRAM-BOOT-CARRY\nTime: 31 s'),
    ('report', 'Report id: interval:123\nHomenSAI Auto VPN · monitoring\n28.11.2026 23:00 Europe/Berlin\nReport interval: 60 min\n'
               'Code: VPN-TG-001 (005-020-001) TELEGRAM-REPORT-PERIOD — periodic report\nCurrently connected servers:\nNo connected profiles found.'),
    ('summary', 'Сводка: 2 важных событий «Свой VPN» старше 6 часов (Telegram не мог отправить их раньше: он идёт только через VPN):\n'
                '28.11 10:00 VPN-OWN-095 (005-015-095) OWN-ACCOUNT-SUSPECT — аккаунт\n28.11 11:00 VPN-OWN-229 (005-015-229) OWN-GL-HOLD — блокировка'),
    ('already-test', '[тест] VPN-OWN-095 (005-015-095) OWN-ACCOUNT-SUSPECT — аккаунт\nМолчит последний сервер.'),
    ('no-code', 'HomenSAI Auto VPN: delivery test. This is not router measurement data.'),
    ('already-framed', 'VPN-X-1 (001-001-001) X — y\nMode: GL · GL VPN: wgclient1 · Auto: off\ntext'),
    ('blank-edges', '\n\nFIRST-CODE line\n\n\n'),
]


def build():
    # a12-112: the speed time is the router's local time - the shared cases are built in UTC whatever TZ another test set
    old = os.environ.get('TZ')
    os.environ['TZ'] = 'UTC'
    time.tzset()
    try:
        return _build()
    finally:
        if old is None:
            os.environ.pop('TZ', None)
        else:
            os.environ['TZ'] = old
        time.tzset()


def _build():
    gather = []
    for name, files, status, up in GATHER:
        facts = T.gather(lambda p, files=files: files.get(p), status, up)
        gather.append({'name': name, 'files': files, 'status': status, 'up': up, 'facts': facts,
                       'class': T.mode_class(facts), 'line': {l: T.mode_line(facts, l) for l in ('ru', 'en')}})
    frame = []
    for g in gather:
        for tname, text in TEXTS:
            for report in (False, True):
                frame.append({'facts': g['name'], 'text': tname, 'report': report, 'out': T.frame(text, g['facts'], report)})
    return {'gather': gather, 'texts': dict(TEXTS), 'frame': frame}


if __name__ == '__main__':
    with open(os.path.join(HERE, 'tg_mode_cases.json'), 'w', encoding='utf-8', newline='\n') as f:
        json.dump(build(), f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write('\n')
    print('tg_mode_cases.json written')
