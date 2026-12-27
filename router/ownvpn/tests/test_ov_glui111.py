# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-111 glui (owner 30.11 ~13:50, BACKLOG-110 item 9; private/fix-a1270/glinject111/DESIGN.ru.md): «Свой VPN» on GL's
admin pages - a note with the state, and GL's VPN on/off buttons caught (a dialog to our page) - without changing a file of GL.
  GU-1  the helper homensai-ov-glui.sh (a fake GL root: GL 4.11.0 gl.conf excerpt + gl_home.html of the stand, a fake nginx): apply
        installs exactly our two files (conf with the version mark, rpc object), `nginx -t` then one reload; apply again = same, no
        reload; a changed script = updated; remove = every trace gone (+ reload), again = absent; GL's files byte for byte; GL layout
        not the verified one = 602 why=layout and nothing of ours; nginx -t refused = 602 why=nginx-test and nothing of ours, no
        reload; nginx not running = no reload; sync follows the module service; a held lock = 602 why=busy
  GU-2  serve.lua (the content of `location = /gl_home.html`) on lua5.1 with a fake ngx: one stylesheet + script pair before </head>
        only while the mode is not off and our script is there; anything else = GL's page byte for byte; no page = GL's own location
  GU-3  the nginx include: exact / named locations only, no *_by_lua_block (GL's nginx has NGX_LUA_NO_BY_LUA_BLOCK), GL's access check
        and headers kept, error_page 500 -> GL's static page, every path it names is a package file
  GU-4  glui_status.lua: the state, the channels (protocol, server name, country, connecting) from the module's files; stale / no WAN /
        off / missing / garbage; a WHITE LIST - no key, psk, host address or identity reaches the answer; the rpc object (GL's /rpc)
  GU-5  the wiring: extras_set of both twins carries glui (py + Lua glui_set alike), the init syncs at every start and removes before a
        firmware upgrade, the package removal removes, codes 600-604 in both twins, the Help topic
  GU-6  the node tests of the injected script (tests/glui/test_glui.js on the fixtures of GL's pages) when node is installed"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent.parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
GLUI = PKG / 'glui'
HELPER = PKG / 'service' / 'homensai-ov-glui.sh'
FIX = HERE / 'fixtures' / 'glui'
sys.path.insert(0, str((PKG / 'py').resolve()))
import ov_codes  # noqa: E402
import ov_main  # noqa: E402

LUA = shutil.which('lua5.1')
SH = shutil.which('sh')
NODE = shutil.which('node')
DRIVER = HERE / 'ov_driver_glui111.lua'


def lua(case):
    r = subprocess.run([LUA, str(DRIVER)], input=json.dumps(case), capture_output=True, text=True, encoding='utf-8', timeout=60)
    if r.returncode != 0:
        raise AssertionError('driver failed: ' + r.stderr[-2000:])
    return json.loads(r.stdout)


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


# ------------------------------------------------------------------------------------------------------------------------ GU-1 helper
@unittest.skipUnless(SH and shutil.which('md5sum') and shutil.which('cmp'), 'sh / md5sum / cmp not installed')
class Helper(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        r = self.root = self.tmp / 'root'
        for d in ('etc/nginx/conf.d', 'etc/nginx/gl-conf.d', 'usr/share/gl-ngx', 'usr/lib/lua/oui', 'usr/lib/oui-httpd/rpc', 'www', 'etc/init.d',
                  'var/run'):
            (r / d).mkdir(parents=True, exist_ok=True)
        shutil.copy(FIX / 'gl.conf', r / 'etc/nginx/conf.d/gl.conf')
        shutil.copy(FIX / 'gl_home.html', r / 'www/gl_home.html')
        (r / 'etc/nginx/gl-conf.d/access.conf').write_text('location / {\n    access_by_lua_file /usr/share/gl-ngx/oui-access.lua;\n}\n')
        (r / 'usr/share/gl-ngx/oui-access.lua').write_text('-- GL\n')
        (r / 'usr/lib/lua/oui/rpc.lua').write_text('-- GL\n')
        (r / 'usr/lib/oui-httpd/rpc/ui').write_text('-- GL\n')
        shutil.copytree(GLUI, r / 'usr/lib/homensai-ov/glui')
        self.gl = {p: sha(r / p) for p in ('etc/nginx/conf.d/gl.conf', 'www/gl_home.html', 'etc/nginx/gl-conf.d/access.conf',
                                            'usr/share/gl-ngx/oui-access.lua', 'usr/lib/lua/oui/rpc.lua', 'usr/lib/oui-httpd/rpc/ui')}
        self.ram = self.tmp / 'ram'
        self.proc = self.tmp / 'proc'
        self.proc.mkdir()
        (self.proc / 'uptime').write_text('123.45 99.0\n')
        self.nlog = self.tmp / 'nginx.log'
        self.ntest = self.tmp / 'nginx.t'
        self.ntest.write_text('0')
        self.nginx = self.tmp / 'nginx'
        self.nginx.write_text('#!/bin/sh\necho "$*" >>%s\nif [ "$1" = -t ]; then exit $(cat %s); fi\nexit 0\n' % (self.nlog, self.ntest))
        self.nginx.chmod(0o755)
        (r / 'var/run/nginx.pid').write_text('%d\n' % os.getpid())  # a running process: «nginx runs»

    def run_h(self, *args):
        env = dict(os.environ, OV_ROOT=str(self.root), OV_RAM=str(self.ram), OV_NGINX=str(self.nginx), OV_LOGGER='true', OV_PROC=str(self.proc),
                   OV_CONF=str(self.root / 'etc/homensai-ov'))
        r = subprocess.run([SH, str(HELPER)] + list(args), capture_output=True, text=True, env=env, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.split()[-1] if r.stdout.split() else ''

    def calls(self):
        return self.nlog.read_text().splitlines() if self.nlog.exists() else []

    def events(self):
        p = self.ram / 'events.log'
        return p.read_text().splitlines() if p.exists() else []

    def ours(self):
        return sorted(str(p.relative_to(self.root)).replace(os.sep, '/') for p in (self.root / 'etc/nginx/gl-conf.d').iterdir()
                      if p.name != 'access.conf') + sorted('rpc/' + p.name for p in (self.root / 'usr/lib/oui-httpd/rpc').iterdir() if p.name != 'ui')

    def gl_same(self):
        self.assertEqual({p: sha(self.root / p) for p in self.gl}, self.gl, "GL's own files never change")

    def test_apply_same_update_remove(self):
        self.assertEqual(self.run_h('apply'), 'installed')
        self.assertEqual(self.ours(), ['etc/nginx/gl-conf.d/homensai-glui.conf', 'rpc/homensai_ov'])
        conf = (self.root / 'etc/nginx/gl-conf.d/homensai-glui.conf').read_text(encoding='utf-8')
        m = re.search(r'set \$homensai_glui_v "([0-9a-f]{12})";', conf)
        self.assertTrue(m, 'version mark')
        v = hashlib.md5((GLUI / 'glui.js').read_bytes() + (GLUI / 'glui.css').read_bytes()).hexdigest()[:12]
        self.assertEqual(m.group(1), v)
        self.assertNotIn('@V@', conf)
        self.assertEqual(conf.replace(v, '@V@'), (GLUI / 'nginx-glui.conf').read_text(encoding='utf-8'))
        self.assertEqual((self.root / 'usr/lib/oui-httpd/rpc/homensai_ov').read_bytes(), (GLUI / 'rpc_homensai_ov.lua').read_bytes())
        self.assertEqual(self.calls(), ['-t -q', '-s reload'])
        self.assertTrue(any('VPN-OWN-600 glui=on conf=new v=' + v in e for e in self.events()), self.events())
        self.assertTrue(self.events()[0].startswith('123.45 '))
        self.gl_same()
        # again: nothing written, no reload
        self.assertEqual(self.run_h('apply'), 'same')
        self.assertEqual(self.calls(), ['-t -q', '-s reload'])
        self.assertEqual(self.run_h('sync'), 'removed')  # no module service: sync removes
        self.assertEqual(self.ours(), [])
        (self.root / 'etc/init.d/homensai-ov').write_text('#!/bin/sh /etc/rc.common\n')
        self.assertEqual(self.run_h('sync'), 'installed')
        # a changed script: updated (a new version mark), checked and reloaded
        js = self.root / 'usr/lib/homensai-ov/glui/glui.js'
        js.write_bytes(js.read_bytes() + b'\n')
        n = len(self.calls())
        self.assertEqual(self.run_h('apply'), 'installed')
        self.assertEqual(self.calls()[n:], ['-t -q', '-s reload'])
        self.assertIn('conf=updated', self.events()[-1])
        # remove: every trace, one reload; again: absent, no reload
        (self.root / 'etc/nginx/gl-conf.d/homensai-glui.conf.new').write_text('x')
        n = len(self.calls())
        self.assertEqual(self.run_h('remove'), 'removed')
        self.assertEqual(self.ours(), [])
        self.assertEqual(self.calls()[n:], ['-s reload'])
        self.assertIn('VPN-OWN-601 glui=off', self.events()[-1])
        self.assertEqual(self.run_h('remove'), 'absent')
        self.assertEqual(self.calls()[n:], ['-s reload'])
        self.assertFalse((self.ram / 'glui.lock').exists(), 'the lock is released')
        self.gl_same()

    def test_layout_not_verified(self):
        self.assertEqual(self.run_h('apply'), 'installed')
        gl = self.root / 'etc/nginx/conf.d/gl.conf'
        gl.write_text(gl.read_text().replace('include /etc/nginx/gl-conf.d/*.conf;', ''))
        self.gl['etc/nginx/conf.d/gl.conf'] = sha(gl)
        self.assertEqual(self.run_h('apply'), 'failed')
        self.assertEqual(self.ours(), [], 'nothing of ours stays')
        self.assertIn('VPN-OWN-602 glui=failed why=layout missing=gl-conf-include', self.events()[-1])
        self.gl_same()
        for miss, rel in (('/usr/share/gl-ngx/oui-access.lua', 'usr/share/gl-ngx/oui-access.lua'), ('/www/gl_home.html', 'www/gl_home.html'),
                          ('/usr/lib/homensai-ov/glui/serve.lua', 'usr/lib/homensai-ov/glui/serve.lua')):
            shutil.copy(FIX / 'gl.conf', gl)
            keep = (self.root / rel).read_bytes()
            (self.root / rel).unlink()
            self.assertEqual(self.run_h('apply'), 'failed', miss)
            self.assertIn('missing=' + miss, self.events()[-1])
            self.assertEqual(self.ours(), [])
            (self.root / rel).write_bytes(keep)

    def test_the_page_setting(self):
        """the owner rule «every behaviour follows the settings»: gl_ui 0 = apply / sync remove instead (601 why=setting); a missing or
        unreadable value = the default on"""
        conf = self.root / 'etc/homensai-ov'
        conf.mkdir(parents=True)
        (self.root / 'etc/init.d/homensai-ov').write_text('#!/bin/sh /etc/rc.common\n')
        self.assertEqual(self.run_h('apply'), 'installed')
        (conf / 'settings.json').write_text(json.dumps({'full_control': True, 'gl_ui': 0, 'news': 1}))
        self.assertEqual(self.run_h('sync'), 'removed')
        self.assertIn('VPN-OWN-601 glui=off why=setting', self.events()[-1])
        self.assertEqual(self.ours(), [])
        self.assertEqual(self.run_h('apply'), 'absent')
        self.assertEqual(self.ours(), [])
        for text in ('{"gl_ui": 1}', '{"news": 0}', 'not json', '{"gl_ui":1,"x":{"gl_ui":0}}'[:12] + '}'):
            (conf / 'settings.json').write_text(text)
            self.assertIn(self.run_h('apply'), ('installed', 'same'), text)
            self.assertEqual(self.ours(), ['etc/nginx/gl-conf.d/homensai-glui.conf', 'rpc/homensai_ov'], text)
        (conf / 'settings.json').write_text('{"gl_ui":0}')
        self.assertEqual(self.run_h('remove'), 'removed')
        self.assertIn('VPN-OWN-601 glui=off', self.events()[-1])
        self.assertNotIn('why=setting', self.events()[-1], 'an explicit remove is not the setting')
        self.gl_same()

    def test_nginx_refuses(self):
        self.ntest.write_text('1')
        self.assertEqual(self.run_h('apply'), 'failed')
        self.assertEqual(self.ours(), [])
        self.assertEqual(self.calls(), ['-t -q'], 'no reload: nginx keeps its running configuration')
        self.assertIn('VPN-OWN-602 glui=failed why=nginx-test', self.events()[-1])
        self.gl_same()

    def test_nginx_not_running(self):
        (self.root / 'var/run/nginx.pid').unlink()
        self.assertEqual(self.run_h('apply'), 'installed')
        self.assertEqual(self.calls(), ['-t -q'], 'nginx reads the file when it starts')
        self.assertEqual(self.run_h('remove'), 'removed')
        self.assertEqual(self.calls(), ['-t -q'])

    def test_busy_and_status_and_usage(self):
        self.ram.mkdir(parents=True)
        (self.ram / 'glui.lock').mkdir()
        self.assertEqual(self.run_h('apply'), 'failed')
        self.assertIn('VPN-OWN-602 glui=failed why=busy op=apply', self.events()[-1])
        self.assertEqual(self.ours(), [])
        (self.ram / 'glui.lock').rmdir()
        env = dict(os.environ, OV_ROOT=str(self.root), OV_RAM=str(self.ram))
        r = subprocess.run([SH, str(HELPER), 'status'], capture_output=True, text=True, env=env)
        self.assertEqual(r.stdout.strip(), 'conf=absent rpc=absent')
        self.run_h('apply')
        r = subprocess.run([SH, str(HELPER), 'status'], capture_output=True, text=True, env=env)
        self.assertEqual(r.stdout.strip(), 'conf=present rpc=present')
        r = subprocess.run([SH, str(HELPER), 'bogus'], capture_output=True, text=True, env=env)
        self.assertEqual(r.returncode, 2)


# ------------------------------------------------------------------------------------------------------------------------- GU-2 serve
@unittest.skipUnless(LUA, 'lua5.1 not installed (run router/ownvpn/run_tests.sh)')
class Serve(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        for d in ('www', 'etc/homensai-ov', 'usr/lib/homensai-ov/glui'):
            (self.tmp / d).mkdir(parents=True)
        self.page = (FIX / 'gl_home.html').read_bytes()
        (self.tmp / 'www/gl_home.html').write_bytes(self.page)
        (self.tmp / 'usr/lib/homensai-ov/glui/glui.js').write_text('// js\n')
        self.src = (GLUI / 'serve.lua').read_text(encoding='utf-8')
        (self.tmp / 'etc/config').mkdir()
        for a in ("'/www/gl_home.html'", "'/etc/homensai-ov/mode.json'", "'/usr/lib/homensai-ov/glui/glui.js'",
                  "'/usr/lib/homensai-ov/glui/glui_status.lua'", "'/etc/config/uhttpd'"):
            self.assertIn(a, self.src)
            self.src = self.src.replace(a, "'" + str(self.tmp).replace('\\', '/') + a[1:])

    def mode(self, text):
        p = self.tmp / 'etc/homensai-ov/mode.json'
        if text is None:
            if p.exists():
                p.unlink()
        else:
            p.write_text(text)

    def serve(self, **kw):
        return lua(dict({'op': 'serve', 'src': self.src, 'var': '0123456789ab'}, **kw))

    def test_injected_once_while_owned(self):
        tag = ('<link rel="stylesheet" href="/homensai-glui.css?v=0123456789ab"><script src="/homensai-glui.js?v=0123456789ab" defer>'
               '</script>')
        for m in ('on', 'enabling', 'restoring'):
            self.mode('{"mode": "%s"}' % m)
            r = self.serve()
            self.assertEqual((r['kind'], r['ctype']), ('print', 'text/html'))
            body = r['body']
            self.assertEqual(body.count(tag), 1)
            self.assertEqual(body.replace(tag, '').encode('utf-8'), self.page, 'only the pair is added')
            self.assertLess(body.index(tag), body.index('</head>'))
            self.assertEqual(body.index(tag) + len(tag), body.index('</head>'))

    def test_the_port_of_luci_goes_with_the_page(self):  # a13-157 (owner 27.12): the link is right before the first answer of /rpc
        self.mode('{"mode":"on"}')
        shutil.copy(GLUI / 'glui_status.lua', self.tmp / 'usr/lib/homensai-ov/glui/glui_status.lua')
        cfg = self.tmp / 'etc/config/uhttpd'
        for text, port in (("config uhttpd 'main'\n\tlist listen_http '0.0.0.0:8080'\n\tlist listen_http '[::]:8080'\n", '8080'),
                           ("config uhttpd 'main'\n\tlist listen_http '0.0.0.0:80'\n", '80'),
                           ("config uhttpd 'main'\n\tlist listen_http '\"><script>:x'\n", None), (None, None)):
            if text is None:
                cfg.unlink()
            else:
                cfg.write_text(text)
            mark = '' if port is None else ' data-luci-port="%s"' % port
            self.assertIn('<script src="/homensai-glui.js?v=0123456789ab"%s defer></script></head>' % mark, self.serve()['body'], text)

    def test_page_as_is_otherwise(self):
        cases = [('off', '{"mode":"off"}', {}), ('missing', None, {}), ('garbage', 'xx{', {}), ('empty', '', {}),
                 ('no js', '{"mode":"on"}', {'nojs': 1}), ('no var', '{"mode":"on"}', {'novar': True})]
        for name, text, kw in cases:
            self.mode(text)
            js = self.tmp / 'usr/lib/homensai-ov/glui/glui.js'
            if kw.pop('nojs', None):
                js.unlink()
            r = self.serve(**kw)
            self.assertEqual(r['kind'], 'print', name)
            self.assertEqual(r['body'].encode('utf-8'), self.page, name)
            js.write_text('// js\n')
        # a bad version mark is never echoed
        self.mode('{"mode":"on"}')
        r = self.serve(var='"><script>x')
        self.assertIn('/homensai-glui.js?v=0"', r['body'])
        self.assertNotIn('<script>x', r['body'])
        # GL's page without </head>: as is
        (self.tmp / 'www/gl_home.html').write_text('<html><body>no head</body></html>')
        r = self.serve()
        self.assertEqual(r['body'], '<html><body>no head</body></html>')

    def test_no_page_falls_back_to_gl(self):
        (self.tmp / 'www/gl_home.html').unlink()
        self.mode('{"mode":"on"}')
        r = self.serve()
        self.assertEqual((r['kind'], r['body']), ('exec', '@homensai_gl_orig'))


# -------------------------------------------------------------------------------------------------------------------------- GU-3 conf
class Conf(unittest.TestCase):
    def test_conf_shape(self):
        t = (GLUI / 'nginx-glui.conf').read_text(encoding='utf-8')
        body = '\n'.join(l for l in t.splitlines() if not l.lstrip().startswith('#'))
        self.assertEqual(body.count('{'), body.count('}'))
        self.assertNotRegex(body, r'_by_lua_block', "GL's nginx is built with NGX_LUA_NO_BY_LUA_BLOCK")
        locs = re.findall(r'^location\s+(.+?)\s*\{', body, re.M)
        self.assertEqual(locs, ['= /gl_home.html', '@homensai_gl_orig', '= /homensai-glui.js', '= /homensai-glui.css'])
        for bad in ('proxy_pass', 'root ', 'autoindex', 'server {', 'listen'):
            self.assertNotIn(bad, body)
        blocks = re.findall(r'^location\s+[^{]+\{(.*?)^\}', body, re.M | re.S)
        main, orig, js, css = blocks
        for b in (main, js, css):
            self.assertIn('access_by_lua_file /usr/share/gl-ngx/oui-access.lua;', b, "GL's own access check kept")
        for b in (main, orig):
            self.assertIn('add_header X-Frame-Options DENY;', b)
            self.assertIn('add_header Cache-Control "private, no-store, no-cache, must-revalidate, proxy-revalidate";', b)
        self.assertIn('error_page 500 = @homensai_gl_orig;', main)
        self.assertIn('set $homensai_glui_v "@V@";', main)
        self.assertIn('try_files /gl_home.html =404;', orig)
        for p in re.findall(r'(?:content_by_lua_file|alias)\s+(/usr/lib/homensai-ov/[^;\s]+);', body):
            self.assertTrue((PKG.parent.parent.parent / p.lstrip('/')).is_file(), p)
        self.assertEqual(len(re.findall(r'(?:content_by_lua_file|alias)\s+/usr/lib/homensai-ov/', body)), 3)

    def test_gl_layout_fixture_matches_the_check(self):
        """the helper's include check matches GL 4.11.0's gl.conf (stand, read only 30.11)"""
        t = (FIX / 'gl.conf').read_text()
        self.assertRegex(t, r'(?m)^\s*include\s*/etc/nginx/gl-conf\.d/\*\.conf;')
        self.assertIn("grep -q '^[[:space:]]*include[[:space:]]*/etc/nginx/gl-conf.d/\\*\\.conf;'", HELPER.read_text())
        self.assertIn('location ~.*\\.(html|png|jpg|svg)$', t, 'GL serves .html from a regex location: our exact location wins')


# ------------------------------------------------------------------------------------------------------------------------ GU-4 status
SECRETS = ('PUBKEYPUBKEYPUBKEYPUBKEYPUBKEYPUBKEYPUBKEY=', 'PSKPSKPSK', '187.40.49.20', '187.13.8.104', '10.5.0.2', 'ovpn:v1', 'SECRETPASS',
           'wgclient2', '/etc/homensai-ov/lists')
MODEL = {
    'channels': [
        {'id': 'c1', 'role': 'pair', 'members': ['t1', 'v1'], 'active': 'v1', 'primary': 't1', 'table': 5201},
        {'id': 'c2', 'role': 'lane', 'members': ['t2', 'v2'], 'active': 'v2', 'targets': {'list': '/etc/homensai-ov/lists/x.list'}},
        {'id': 'c3', 'role': 'lane', 'members': ['v3'], 'active': 'v3', 'enabled': False},
    ],
    'servers': [
        {'id': 's12', 'name': 'de1605.nordvpn.com', 'country': 'de', 'pub': SECRETS[0], 'psk': SECRETS[1], 'host': SECRETS[2], 'port': 51820},
        {'id': 's40', 'name': 'x' * 100, 'country': 'Germany'},
    ],
    'tunnels': [{'id': 't1', 'kind': 'wg', 'active': 's12', 'gl_iface': 'wgclient2', 'servers': ['s12']},
                {'id': 't2', 'kind': 'wg', 'active': 's40', 'servers': ['s40']}],
    'identities': [{'id': 'i1', 'address': ['10.5.0.2/16']}],
    'openvpn': [{'id': 'v1', 'secrets': 'ovpn:v1', 'servers': [{'id': 'h1', 'host': SECRETS[3], 'port': 1231, 'proto': 'udp', 'name': 'de1552.nordvpn.com', 'country': 'de'}]},
                {'id': 'v2', 'servers': [{'id': 'h1', 'host': '187.40.16.218', 'port': 1194, 'name': 'nl10.nordvpn.com', 'country': 'nl'}]}],
}
NOW = 1796071519
UP = 5000.0
BOOT = '1f0e8d7c-6b5a-4938-8271-605f4e3d2c1b'
SRV = {'t1': 's12', 't2': 's40', 'v1': 'h1', 'v2': 'h1'}  # R2-7: an OpenVPN carrier's server = its host row id (ov_state.carrier)


def core(t=NOW - 5, wan='up', c1='t1', c2='v2', boot=BOOT, lim=30):
    """a13-137 F13: the page's core state <ram>/core-state.json (ov_state.build) - the one source of the note's verdicts; t = the wall time
    of the state (meta.made_at), its uptime meta.up follows it"""
    return {'meta': {'v': 1, 'boot': boot, 'up': UP - (NOW - t), 'made_at': t, 'stale_after_s': lim, 'source': 'daemon'},
            'internet': {'lan': 'up', 'wan': wan}, 'pair': {'channel': 'c1', 'carrier': {'tunnel': c1, 'server': SRV[c1]}},
            'lanes': [{'id': 'c2', 'via': {'tunnel': c2, 'server': SRV[c2]}}]}


OVPN = {'v1': {'now': [SECRETS[3], 1231, 'udp'], 'host': SECRETS[3], 'verdict': 'alive'},
        'v2': {'now': ['187.40.16.218', 1194, 'udp'], 'connecting': True, 'host': '187.40.16.218'}}


def norm(x):
    if isinstance(x, dict):
        return {k: norm(v) for k, v in x.items()} if x else []
    if isinstance(x, list):
        return [norm(v) for v in x]
    return x


@unittest.skipUnless(LUA, 'lua5.1 not installed (run router/ownvpn/run_tests.sh)')
class Status(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.conf, self.ram = self.tmp / 'conf', self.tmp / 'ram'
        self.conf.mkdir()
        self.ram.mkdir()
        self.proc = self.tmp / 'proc'  # R3-7: a live module daemon (its pid + cmdline), the rpc's freshness rule
        (self.proc / '4242').mkdir(parents=True)
        (self.proc / '4242' / 'cmdline').write_bytes(b'python3\x00/usr/lib/homensai-ov/py/ov_main.py\x00daemon\x00')
        (self.ram / 'daemon.pid').write_text('4242')

    def files(self, mode='{"mode":"on"}', core_=None, model=MODEL, ovpn=OVPN):
        for p, v in ((self.conf / 'mode.json', mode), (self.ram / 'core-state.json', core_), (self.conf / 'model.json', model), (self.ram / 'ovpn.json', ovpn)):
            if v is None:
                if p.exists():
                    p.unlink()
            else:
                p.write_text(v if isinstance(v, str) else json.dumps(v))

    def status(self, now=NOW, lang='ru', up=UP, boot=BOOT):
        return norm(lua({'op': 'status', 'lib': str(GLUI / 'glui_status.lua'), 'conf': str(self.conf), 'ram': str(self.ram), 'now': now, 'lang': lang,
                         'up': up, 'boot': boot, 'proc': str(self.proc)}))

    def test_on(self):
        self.files(core_=core())
        s = self.status()
        self.assertEqual({k: s[k] for k in ('v', 'mode', 'state', 'wan', 'age', 'lang', 'page')},
                         {'v': 1, 'mode': 'on', 'state': 'on', 'wan': 'up', 'age': 5, 'lang': 'ru', 'page': '/cgi-bin/luci/admin/services/homensai-vpn'})
        self.assertNotIn('code', s)
        self.assertEqual(s['channels'], [
            {'id': 'c1', 'role': 'pair', 'proto': 'wireguard', 'server': 'de1605.nordvpn.com', 'country': 'DE'},
            {'id': 'c2', 'role': 'lane', 'proto': 'openvpn', 'server': 'nl10.nordvpn.com', 'country': 'NL', 'connecting': True}])
        # the pair on its OpenVPN member: the host the executor is on; a lane on a WireGuard server with a long name and a bad country
        self.files(core_=core(c1='v1', c2='t2'))
        s = self.status()
        self.assertEqual(s['channels'][0], {'id': 'c1', 'role': 'pair', 'proto': 'openvpn', 'server': 'de1552.nordvpn.com', 'country': 'DE'})
        self.assertEqual(s['channels'][1], {'id': 'c2', 'role': 'lane', 'proto': 'wireguard', 'server': 'x' * 64})
        # R2-7 (Codex 6.3 re-review №7): ovpn.json's host on another server never mixes in - the core state's server wins
        self.files(core_=core(), ovpn=dict(OVPN, v2={'now': ['198.51.100.99', 1194, 'udp'], 'host': '198.51.100.99'}))
        self.assertEqual(self.status()['channels'][1]['server'], 'nl10.nordvpn.com')

    def test_r2_7_a_dead_daemons_state_is_stale_at_once(self):
        """R2-7: the rpc's rule - the daemon's pid is not a live module daemon = stale now, not after stale_after_s"""
        self.files(core_=core())
        (self.ram / 'daemon.pid').write_text('999999')  # no such process
        s = self.status()
        self.assertEqual(s['state'], 'stale')
        (self.ram / 'daemon.pid').unlink()  # R3-7 (Codex 6.3 r3 №7): no pid file = gone, like the rpc
        self.assertEqual(self.status()['state'], 'stale')
        (self.ram / 'daemon.pid').write_text('4242')
        self.assertEqual(self.status()['state'], 'on')
        r = norm(lua({'op': 'summary', 'lib': str(GLUI / 'glui_status.lua'), 'mode': {'mode': 'on'}, 'core': core(), 'model': MODEL,
                      'ovpn': OVPN, 'now': NOW, 'lang': 'ru', 'up': UP, 'boot': BOOT, 'gone': False}))
        self.assertEqual(r['state'], 'on')
        r = norm(lua({'op': 'summary', 'lib': str(GLUI / 'glui_status.lua'), 'mode': {'mode': 'on'}, 'core': dict(core(), meta=dict(core()['meta'], source='rpc')),
                      'model': MODEL, 'ovpn': OVPN, 'now': NOW, 'lang': 'ru', 'up': UP, 'boot': BOOT, 'gone': True}))
        self.assertEqual(r['state'], 'on')  # a state the rpc built (mode off / no daemon) is not the daemon's

    def test_white_list(self):
        self.files(core_=core(c1='v1'))
        text = json.dumps(self.status())
        for bad in SECRETS:
            self.assertNotIn(bad, text)
        self.files(core_=core())
        text = json.dumps(self.status())
        for bad in SECRETS:
            self.assertNotIn(bad, text)

    def test_states(self):
        self.files(core_=core(t=NOW - 31))
        s = self.status()
        self.assertEqual((s['state'], s['code'], s['age']), ('stale', 'VPN-OWN-604', 31))  # F13: the core state's own bound (30 s)
        self.files(core_=core(t=NOW - 31, lim=60))
        self.assertEqual(self.status()['state'], 'on')  # the bound the state carries
        self.files(core_=core(boot='another-boot'))
        self.assertEqual((self.status()['state'], self.status()['code']), ('stale', 'VPN-OWN-604'))  # another boot = no current state
        self.files(core_=core())
        (self.ram / 'core.json').write_text(json.dumps({'t': NOW, 'wan': 'up', 'channels': []}))
        (self.ram / 'core-state.json').unlink()
        self.assertEqual(self.status()['state'], 'stale')  # F13: a fresh core.json alone is no current state (one core)
        (self.ram / 'core.json').unlink()
        self.files(core_=None)
        self.assertEqual(self.status()['state'], 'stale')
        self.files(core_=core(wan='down'))
        self.assertEqual((self.status()['state'], self.status()['wan']), ('nowan', 'down'))
        for m in ('enabling', 'restoring'):
            self.files(mode='{"mode":"%s"}' % m, core_=core())
            self.assertEqual(self.status()['state'], m)
        self.files(mode='{"mode":"off"}', core_=core())
        s = self.status()
        self.assertEqual((s['mode'], s['state'], s['channels']), ('off', 'off', []))
        self.files(mode=None, core_=core())
        self.assertEqual(self.status()['state'], 'off')
        self.files(mode='not json', core_=core())
        s = self.status()
        self.assertEqual((s['mode'], s['state']), ('unknown', 'unknown'))
        self.files(core_=core(), model='{"channels": 5}')
        self.assertEqual(self.status()['channels'], [])
        self.files(core_=core(), model='broken')
        self.assertEqual(self.status()['channels'], [])

    def test_lang(self):
        self.files(core_=core())
        self.assertEqual([self.status(lang=x)['lang'] for x in ('ru', 'RU', 'ru_RU', 'en', 'de', None)], ['ru', 'ru', 'ru', 'en', 'en', 'en'])

    def test_rpc_object(self):
        # the rpc passes no clock: the note reads the kernel's uptime and boot id (F13) - the core state of this boot, written now
        try:
            up = float(Path('/proc/uptime').read_text().split()[0])
            boot = Path('/proc/sys/kernel/random/boot_id').read_text().strip()
        except OSError:
            self.skipTest('no /proc')
        c = core(boot=boot)
        c['meta']['up'] = up
        self.files(core_=c)
        src = (GLUI / 'rpc_homensai_ov.lua').read_text(encoding='utf-8')
        self.assertIn("local SRC = '/usr/lib/homensai-ov/glui/glui_status.lua'", src)
        # the real module under a test root: the rpc reads /etc/homensai-ov (absent here) = mode off
        lib = self.tmp / 'glui_status.lua'
        lib.write_text((GLUI / 'glui_status.lua').read_text(encoding='utf-8').replace("M.CONF = '/etc/homensai-ov'", "M.CONF = '%s'" % self.conf.as_posix())
                       .replace("M.RAM = '/var/run/homensai-ov'", "M.RAM = '%s'" % self.ram.as_posix())
                       .replace("(opt.proc or '/proc')", "(opt.proc or '%s')" % self.proc.as_posix()), encoding='utf-8')  # R3-7: the fake daemon
        r = norm(lua({'op': 'rpc', 'src': src.replace('/usr/lib/homensai-ov/glui/glui_status.lua', lib.as_posix())}))
        self.assertEqual(r['methods'], ['glui_status'])
        self.assertEqual((r['res']['mode'], r['res']['lang']), ('on', 'en'), 'no uci in the test: GL language unknown = en')
        self.assertEqual(r['res']['channels'][0]['server'], 'de1605.nordvpn.com')
        r = norm(lua({'op': 'rpc', 'src': src.replace('/usr/lib/homensai-ov/glui/glui_status.lua', (self.tmp / 'none.lua').as_posix())}))
        self.assertEqual((r['res']['code'], r['res']['why'], r['res']['mode']), ('VPN-OWN-604', 'module', 'unknown'))
        bad = self.tmp / 'bad.lua'
        bad.write_text("return {status=function() error('boom') end}\n")
        r = norm(lua({'op': 'rpc', 'src': src.replace('/usr/lib/homensai-ov/glui/glui_status.lua', bad.as_posix())}))
        self.assertEqual((r['res']['code'], r['res']['why']), ('VPN-OWN-604', 'status'))


# ------------------------------------------------------------------------------------------------------------------------ GU-5 wiring
class Wiring(unittest.TestCase):
    def py_set(self, root, sh, rc=0, out='', on=True):
        seen = {}

        def run(argv, stdin=None, timeout=None, max_out=None):
            seen['argv'], seen['timeout'] = argv, timeout
            return rc, out, ''
        me = types.SimpleNamespace(root=root, GLUI_SH=sh, GLUI_WORDS=ov_main.App.GLUI_WORDS, ctx=types.SimpleNamespace(run=run))
        me.glui_run = types.MethodType(ov_main.App.glui_run, me)
        return ov_main.App.glui_set(me, on), seen

    def test_py_glui_set(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        sh = tmp / 'h.sh'
        self.assertEqual(self.py_set('', str(sh))[0], 'absent')
        sh.write_text('#\n')
        self.assertEqual(self.py_set(str(tmp), '/h.sh')[0], 'skipped')
        r, seen = self.py_set('', str(sh), 0, 'x\ninstalled\n')
        self.assertEqual((r, seen['argv'], seen['timeout']), ('installed', ['/bin/sh', str(sh), 'apply'], 60))
        r, seen = self.py_set('', str(sh), 0, 'removed\n', on=False)
        self.assertEqual((r, seen['argv'][-1]), ('removed', 'remove'))
        self.assertEqual(self.py_set('', str(sh), 1, 'installed')[0], 'error')
        self.assertEqual(self.py_set('', str(sh), 0, 'what')[0], 'error')
        self.assertEqual(self.py_set('', str(sh), 0, '')[0], 'error')
        seen = {}
        me = types.SimpleNamespace(root='', GLUI_SH=str(sh), GLUI_WORDS=ov_main.App.GLUI_WORDS,
                                   ctx=types.SimpleNamespace(run=lambda argv, timeout=None, **k: seen.update(argv=argv) or (0, 'removed\n', '')))
        self.assertEqual((ov_main.App.glui_run(me, 'sync'), seen['argv'][-1]), ('removed', 'sync'))

    def test_the_page_setting_wiring(self):
        """a12-111 glui: gl_ui is a page setting of both twins (default 1, 0..1, saved by set:gl_ui and re-read), the page row, the Help line"""
        self.assertEqual((ov_main.SETTINGS['gl_ui'], ov_main.MAX_SETTING['gl_ui']), (1, 1))
        self.assertIn('gl_ui', ov_main.App.PAGE_SAVE)
        self.assertIn('gl_ui', ov_main.App.RELOAD_KEYS)
        py = (PKG / 'py' / 'ov_main.py').read_text(encoding='utf-8')
        lu = (PKG / 'lua' / 'ov_main.lua').read_text(encoding='utf-8')
        self.assertIn("glui = [['glui', self.glui_run('sync')]] if kind == 'set' and name == 'gl_ui' else []", py)
        self.assertIn("if kind=='set' and name=='gl_ui' then sf[#sf+1]={'glui',self:glui_run('sync')} end", lu)
        self.assertIn("App.PAGE_SAVE[#App.PAGE_SAVE+1]='gl_ui'", lu)
        self.assertIn("gl_ui=self.settings.gl_ui==0 and 0 or 1}", lu)
        self.assertIn("gl_ui=0 if self.settings.get('gl_ui') == 0 else 1", py)
        t = (REPO / 'router' / 'ui' / 'settings_table.js').read_text(encoding='utf-8')
        row = re.search(r"\{id:'gl_ui',sec:7,.*?\]\},\n", t, re.S)
        self.assertTrue(row)
        r = row.group(0)
        for want in ("ctl:'toggle'", 'def:true', "read:'own.gl_ui'", "save:{kind:'ownvpn',action:'set:gl_ui'}", "topic:'own-glui'",
                     'Показывать в админке GL плашку и перехватывать кнопки VPN', 'Show the note in the GL admin pages and catch its VPN buttons',
                     'VPN-OWN-601', 'VPN-OWN-603'):
            self.assertIn(want, r)
        help_ = (REPO / 'router' / 'help_panel.inc.js').read_text(encoding='utf-8')
        self.assertIn('«Показывать в админке GL плашку и перехватывать кнопки VPN» выключить', help_)
        self.assertIn('«Show the note in the GL admin pages and catch its VPN buttons» off', help_)

    @unittest.skipUnless(LUA, 'lua5.1 not installed (run router/ownvpn/run_tests.sh)')
    def test_lua_glui_set_alike(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        sh = tmp / 'h.sh'
        env_dir = str((PKG / 'lua').resolve())
        os.environ['OV_MAIN_LIB'] = '1'
        try:
            def go(root, shp, rc, out, on):
                return lua({'op': 'app', 'dir': env_dir, 'root': root, 'sh': shp, 'rc': rc, 'out': out, 'on': on})
            self.assertEqual(go('', str(sh), 0, '', True)['res'], 'absent')
            sh.write_text('#\n')
            for rc, out, on in ((0, 'x\ninstalled\n', True), (0, 'removed\n', False), (1, 'installed', True), (0, 'what', True), (0, '', True)):
                r = go('', str(sh), rc, out, on)
                py, seen = self.py_set('', str(sh), rc, out, on)
                self.assertEqual(r['res'], py, (rc, out))
                self.assertEqual((r['argv'], r['timeout']), (seen['argv'], seen['timeout']))
            self.assertEqual(go(str(tmp), '/h.sh', 0, 'installed', True)['res'], 'skipped')
        finally:
            os.environ.pop('OV_MAIN_LIB', None)

    def test_extras_carry_glui_in_both_twins(self):
        py = (PKG / 'py' / 'ov_main.py').read_text(encoding='utf-8')
        lu = (PKG / 'lua' / 'ov_main.lua').read_text(encoding='utf-8')
        # rc5 (critic B2 LOW-2): the note may be synced in the background (glui_bg) - the glui entry is still the last of the extras
        self.assertIn("['upgrade', self.upghook_set(on)],\n                ['glui', self.glui_bg() if glui_bg else self.glui_set(on)]]", py)
        self.assertIn("if glui_bg then g=self:glui_bg() else g=self:glui_set(on) end\n  return {{'watchdog',w},{'ntp',n},{'upgrade',u},{'glui',g}}", lu)
        self.assertEqual(ov_main.App.GLUI_SH, '/usr/lib/homensai-ov/service/homensai-ov-glui.sh')
        self.assertIn("App.GLUI_SH='/usr/lib/homensai-ov/service/homensai-ov-glui.sh'", lu)

    def test_init_and_package(self):
        init = (PKG / 'service' / 'homensai-ov.init').read_text(encoding='utf-8')
        self.assertIn('OV_GLUI=${OV_GLUI-/usr/lib/homensai-ov/service/homensai-ov-glui.sh}', init)
        start = init[init.index('start_service() {'):init.index('stop_service() {')]
        self.assertEqual(start.count('ov_glui sync'), 2, 'both branches (mode off / not off)')
        self.assertGreater(start.index('ov_glui sync  # a12-111 glui: after both'), start.index('procd_open_instance watchdog'))
        fw = init[init.index('fw_prepare() {'):init.index('start_service() {')]
        self.assertIn('ov_glui remove', fw)
        hooks = (REPO / 'router' / 'package_hooks.py').read_text(encoding='utf-8')
        self.assertIn('/bin/sh /usr/lib/homensai-ov/service/homensai-ov-glui.sh remove', hooks)
        self.assertIn('for f in /etc/nginx/gl-conf.d/homensai-glui.conf /usr/lib/oui-httpd/rpc/homensai_ov; do', hooks)
        mk = (REPO / 'router' / 'package-hooks.mk').read_text(encoding='utf-8')
        self.assertIn('homensai-ov-glui.sh remove', mk, 'package-hooks.mk regenerated')
        keep = (REPO / 'router' / 'files' / 'lib' / 'upgrade' / 'keep.d' / 'homensai-vpn').read_text(encoding='utf-8')
        self.assertNotIn('gl-conf.d', keep, 'the firmware upgrade never keeps the note')
        self.assertNotIn('oui-httpd', keep)

    def test_codes(self):
        want = {'VPN-OWN-600': ('OWN-GLUI-ON', 'info'), 'VPN-OWN-601': ('OWN-GLUI-OFF', 'info'), 'VPN-OWN-602': ('OWN-GLUI-FAILED', 'temp'),
                'VPN-OWN-603': ('OWN-GLUI-INTERCEPTED', 'info'), 'VPN-OWN-604': ('OWN-GLUI-NO-STATUS', 'temp')}
        lu = (PKG / 'lua' / 'ov_codes.lua').read_text(encoding='utf-8')
        for c, (k, cls) in want.items():
            r = ov_codes.CODES[c]
            self.assertEqual((r['key'], r['class'], r['number']), (k, cls, '005-015-' + c[-3:]))
            self.assertTrue(r['ru'] and r['en'])
            self.assertIn('{"%s","%s","%s",' % (c, k, cls), lu)
        js = (GLUI / 'glui.js').read_text(encoding='utf-8')
        self.assertIn('VPN-OWN-603 (005-015-603)', js)
        self.assertIn('VPN-OWN-604 (005-015-604)', js)
        sh = HELPER.read_text(encoding='utf-8')
        for c in ('VPN-OWN-600', 'VPN-OWN-601', 'VPN-OWN-602'):
            self.assertIn(c, sh)
        help_ = (REPO / 'router' / 'help_panel.inc.js').read_text(encoding='utf-8')
        self.assertIn('HELP_TOPICS.push({id:"own-glui"', help_)
        for c in want:
            self.assertIn(c + ' (005-015-' + c[-3:] + ')', help_)


# -------------------------------------------------------------------------------------------------------------------------- GU-6 node
@unittest.skipUnless(NODE, 'node not installed (the PC runs it)')
class Node(unittest.TestCase):
    def test_injected_script(self):
        r = subprocess.run([NODE, str(HERE / 'glui' / 'test_glui.js'), str(REPO)], capture_output=True, text=True, encoding='utf-8', timeout=120)
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr[-1500:])
        self.assertRegex(r.stdout, r'(\d+)/\1 passed')


if __name__ == '__main__':
    unittest.main()
