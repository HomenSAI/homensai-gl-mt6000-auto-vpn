"""Screenshots of the interface (a12-83, owner 26.11.2026 decisions 27/30, «Мне не нужен дизайн под мобильный телефон») from the loopback
preview (qa/ui_preview_server.py) with headless Edge: every page of the 5-item menu, EVERY settings sub-page («Наш VPN»: Режим и мост,
Серверы и линии, Линии и правила, Остановки, Журнал; «GL + Авто»: Режим и Auto, Серверы и линии; Система; Уведомления в Telegram), every
window of «Серверы и линии» and the main page of every scenario, in both views (Ф-5, Ф-1), light and dark, desktop 1440 px only.
Synthetic data only. Output: <out>/<page>-<scenario>-<view>-<theme>-1440.png + index.html.
usage: py -3.14 -B qa/ui_shots.py --port 18885 --out <dir> [--edge <msedge.exe>] [--only <part of a name>]"""
import argparse
import html
import pathlib
import subprocess
import sys
import tempfile

from PIL import Image, ImageChops

EDGE = r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe'
W = 1440
# (page name, scenario, hash, extra query, page height)
PAGES = [('home', 'own', '', '', 3200), ('servers', 'own', '#settings/servers', '', 9000), ('rules', 'own', '#settings/rules', '', 7000),
         ('set-mode', 'own', '#settings/mode', '', 3600), ('set-stops', 'own', '#settings/stops', '', 16000), ('set-journal', 'own', '#settings/journal', '', 5000),
         ('set-system', 'own', '#settings/system', '', 5200), ('set-system-open', 'own', '#settings/system', '&open=all', 16000), ('set-tg', 'own', '#settings/tg', '', 3600),
         ('set-auto', 'gl', '#settings/auto', '', 6000), ('servers', 'gl', '#settings/servers', '', 9000),
         ('log', 'own', '#log', '', 5000), ('help', 'own', '#help', '', 3600)]
DIALOGS = ['add', 'upload', 'del', 'line', 'lane', 'hold', 'srvlines']
SCENARIOS = ['bridge', 'alldead', 'holdwait', 'glhold', 'noanswer', 'gl', 'first']
NAMES = {'own': 'Наш VPN: всё работает', 'bridge': 'Мост: трафик на OpenVPN', 'alldead': 'Все серверы мертвы (защита держит)',
         'holdwait': 'Держать страну: ждём сервер страны', 'glhold': 'Возврат к GL: ждём VPN GL (блокировка держится)',
         'noanswer': 'Нет ответа роутера', 'gl': 'Режим GL + Авто', 'first': 'Первый запуск (мастер)'}
TITLES = {'home': 'Главная', 'servers': 'Серверы и линии', 'rules': 'Линии и правила', 'set-mode': 'Настройки › Режим и мост',
          'set-stops': 'Настройки › Остановки', 'set-journal': 'Настройки › Журнал', 'set-system': 'Настройки › Система',
          'set-system-open': 'Настройки › Система (свёрнутое открыто)', 'set-tg': 'Настройки › Уведомления в Telegram',
          'set-auto': 'Настройки › Режим и Auto (GL + Авто)', 'log': 'Журнал', 'help': 'Помощь'}


def trim(path):
    """Cut the empty space below the page."""
    im = Image.open(path).convert('RGB')
    bg = Image.new('RGB', im.size, im.getpixel((im.size[0] - 1, im.size[1] - 1)))
    box = ImageChops.difference(im, bg).getbbox()
    if box:
        im = im.crop((0, 0, im.size[0], min(im.size[1], box[3] + 21)))
    im.save(path, optimize=True)


def shot(edge, url, out, h):
    with tempfile.TemporaryDirectory() as prof:
        subprocess.run([edge, '--headless=new', '--disable-gpu', '--hide-scrollbars', '--virtual-time-budget=12000', '--user-data-dir=' + prof,
                        '--screenshot=' + str(out), '--window-size=%d,%d' % (W, h), url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=180)
    trim(out)


def main(argv):
    a = argparse.ArgumentParser()
    a.add_argument('--port', type=int, default=18885)
    a.add_argument('--out', required=True)
    a.add_argument('--edge', default=EDGE)
    a.add_argument('--only', default='')
    o = a.parse_args(argv)
    out = pathlib.Path(o.out)
    out.mkdir(parents=True, exist_ok=True)
    jobs = list(PAGES) + [('dlg-' + d, 'own', '#settings/servers', '&svdlg=' + d, 1200) for d in DIALOGS] + [('home', sc, '', '', 3200) for sc in SCENARIOS]
    for page, sc, hash_, extra, h in jobs:
        for view in ('f5', 'f1'):
            for theme in ('light', 'dark'):
                name = '%s-%s-%s-%s-%d.png' % (page, sc, view, theme, W)
                if o.only and o.only not in name:
                    continue
                q = 'bar=0&sc=%s&view=%s&theme=%s%s%s' % (sc, view, theme, extra, '&wizard=1' if sc == 'first' else '')
                url = 'http://127.0.0.1:%d/qa/ui-preview/index.html?%s%s' % (o.port, q, hash_)
                shot(o.edge, url, out / name, h)
                print(name, flush=True)
    # the index lists every screenshot of this run's layout in the folder (a partial run with --only keeps the others)
    order = {(pg, sc): i for i, (pg, sc, *_r) in enumerate(jobs)}
    rows = []
    for f in sorted(out.glob('*-%d.png' % W)):
        parts = f.stem.split('-')
        if len(parts) < 5:
            continue
        theme, view, sc, page = parts[-2], parts[-3], parts[-4], '-'.join(parts[:-4])
        rows.append((page, sc, view, theme, f.name))
    rows.sort(key=lambda r: (order.get((r[0], r[1]), 99), r[2] != 'f5', r[3] != 'light'))
    body = ['<!doctype html><html lang="ru"><head><meta charset="utf-8"><title>HomenS.AI Auto VPN · снимки интерфейса a12-83</title>',
            '<style>body{font:14px/1.5 system-ui,sans-serif;margin:21px;background:#f3f5f8;color:#14213d}h2{margin:34px 0 8px}'
            '.g{display:flex;flex-wrap:wrap;gap:13px}.g a{display:block;background:#fff;border:1px solid #e2e6ed;border-radius:8px;padding:8px;'
            'text-decoration:none;color:inherit;font-size:12px}.g img{display:block;width:288px;height:200px;object-fit:cover;object-position:top}</style></head><body>',
            '<h1>HomenS.AI Auto VPN · интерфейс a12-83 (Настройки по макету владельца; Ф-5 «Один экран» + вид Ф-1)</h1>',
            '<p>Просмотр с учебными данными (qa/ui-preview), не роутер. Рабочий стол 1440 px. Имя файла: страница-сценарий-вид-тема-ширина. '
            'dlg-* — окна страницы «Серверы и линии».</p>']
    groups = {}
    for r in rows:
        groups.setdefault((r[0], r[1]), []).append(r)
    for (page, sc), rs in groups.items():
        t = TITLES.get(page) or ('Окно «Серверы и линии»: ' + page[4:] if page.startswith('dlg-') else page)
        body.append('<h2>%s · %s</h2><div class="g">' % (html.escape(t), html.escape(NAMES.get(sc, sc))))
        for _p, _s, view, theme, name in rs:
            body.append('<a href="%s"><img src="%s" alt="" loading="lazy">%s · %s</a>' % (name, name, 'Ф-5' if view == 'f5' else 'Ф-1', theme))
        body.append('</div>')
    body.append('</body></html>')
    (out / 'index.html').write_text('\n'.join(body), encoding='utf-8')
    print('INDEX', out / 'index.html', len(rows))


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
