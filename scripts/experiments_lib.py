"""Experimental settings (owner rule 07.11.2026): the simulation-vs-router data of every scientific method of the product.

ONE source of truth: router/files/usr/lib/homensai-vpn/experiment_methods.json (shipped; the Experiment page catalogue read by
experiment.py). Its last key "experimental_settings" holds this data; a method may link a catalogue experiment
("experiment": catalogue id, "experiment_arm": which of our two arms equals that experiment's settings), and the page reads
the experiment state and the hours it needs from the rpc `experiment` instead of keeping a copy. The section itself is part
of the Experiment page module homensai-vpn/exp<N>.js (router/ui/experimental.js, built by router/build_sidebar_ui.py).
Generated from the source by scripts/build-experiments.py (never edit these by hand):
    router/experiments_help.inc.js                  the Help topic «experimental-settings»
    docs/EXPERIMENTS.en.md, docs/EXPERIMENTS.ru.md  "Scientific methods: simulation vs practice"
Format, agreement rule and the night-report input: router/tests/EXPERIMENTAL-NOTE.md.
"""
import json
import math
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT/'router/files/usr/lib/homensai-vpn/experiment_methods.json'
KEY = 'experimental_settings'
# the catalogue's option names (experiment.OPTION_INVENTORY, tested) -> the inventory/UCI names used here
CATALOGUE_OPTION = {'flap_model': 'recovery_flap_model'}
HELP_JS = ROOT/'router/experiments_help.inc.js'
DOCS = {'en': ROOT/'docs/EXPERIMENTS.en.md', 'ru': ROOT/'docs/EXPERIMENTS.ru.md'}
HELP_ID = 'experimental-settings'

ARMS = ('ours', 'scientific')
GROUPS = ('detector', 'return', 'switching', 'probing', 'advisor', 'servers')
STATUSES = ('experimental', 'proven', 'rejected')
SHOWN = ('used', 'folded')  # where the section «Экспериментальные настройки» shows a method (a12-82)
SIM_VERDICTS = ('CRITERIA_FAIL', 'PASS', 'PARTIAL', 'UNKNOWN', 'NOT_RUN')
REGISTRY = ('STOP', 'DEFER', 'KEEP', None)
INTERVALS = ('wilson95', 'poisson95', 'median-order95', 'range', 'ci95', 'sd', 'reported')
AGREEMENTS = ('agree', 'disagree', 'partial', 'pending', 'n/a')
RUN_KINDS = ('live', 'trace-replay')
UNITS = {'': '', 's': 'с', 'min': 'мин', '%': '%', '/day': '/сут', '/h': '/ч', 's/day': 'с/сут', 'J/day': 'J/сут',
         '/channel-day': '/канал·сут', 'processes': 'процессов', 'switches': 'переключений'}
# Level tolerance of a simulator point without its own interval: +-20 % of the value (or the metric's "tolerance").
SIM_TOLERANCE = 0.2

# Which RPC writes which option, the backend's value domain and whether the backend asks for Auto off.
# The test cross-checks these against recovery_settings / setup_config / advisor (router/tests/test_experiments_data.py).
RPC_OPTIONS = {
    'setup_recovery': {'failure_model': ('enum', ('hmm', 'hmm-fast', 'consecutive')),
                       'recovery_primary_stable': ('int', (30, 600)), 'recovery_rescue_stable': ('int', (0, 60)),
                       'recovery_return_policy': ('enum', ('healthy_primary', 'hold_reserve')),
                       'recovery_flap_model': ('enum', ('double', 'halflife'))},
    'setup_detector': {'retry_backoff': ('enum', ('fibonacci', 'fixed')), 'probe_spread': ('bool', None),
                       'reserve_probe_interval': ('int0', (20, 120)), 'heartbeat_quorum': ('bool', None),
                       'parallel_recheck': ('bool', None), 'cusum_trigger': ('bool', None), 'rtt_watch': ('bool', None)},
    'setup_response': {'server_pick_model': ('enum', ('simple', 'bayes'))},
    'advisor_settings': {'slider_fast': ('bool', None), 'advisor_mode': ('enum', ('advice', 'auto', 'manual'))},
}
DETECTOR_STOP = ('server_order', 'retry_backoff', 'parallel_recheck', 'auto_event_wake', 'dataplane_verdict', 'dataplane_quiet', 'dataplane_prepare', 'server_first', 'server_first_wait', 'server_first_fresh_s', 'server_first_total', 'gap_starve', 'dataplane_target_series')  # setup_config.DETECTOR_STOP (tested)
SAVE_RPCS = tuple(RPC_OPTIONS)+('none',)
CYR = re.compile('[А-Яа-яЁё]')


class SchemaError(ValueError):
    pass


def _bi(value, where, cyr=False):
    if not isinstance(value, dict) or set(value) != {'en', 'ru'} or not all(isinstance(value[k], str) and value[k].strip() for k in ('en', 'ru')):
        raise SchemaError('EXP-TEXT: '+where)
    if CYR.search(value['en']):
        raise SchemaError('EXP-TEXT-EN-CYRILLIC: '+where)
    if cyr and not CYR.search(value['ru']):
        raise SchemaError('EXP-TEXT-RU-MISSING: '+where)


def _num(x):
    return type(x) in (int, float) and math.isfinite(x)


def uci_text(value):
    """The UCI string the router stores for an inventory-typed value (bool '1'/'0', numbers as text)."""
    if value is True:
        return '1'
    if value is False:
        return '0'
    return str(value)


def option_ok(rpc, option, value):
    kind, domain = RPC_OPTIONS[rpc][option]
    if kind == 'bool':
        return type(value) is bool
    if kind == 'enum':
        return isinstance(value, str) and value in domain
    if type(value) is not int:
        return False
    return domain[0] <= value <= domain[1] or (kind == 'int0' and value == 0)


def needs_stop(rpc, options):
    if rpc == 'setup_recovery':
        return True
    if rpc == 'setup_detector':
        return any(k in DETECTOR_STOP for k in options)
    return False


def _measure(m, where):
    if m is None:
        return
    if not isinstance(m, dict) or not set(m) <= {'value', 'ci', 'n', 'interval', 'text', 'k', 'exposure'} or 'value' not in m:
        raise SchemaError('EXP-MEASURE: '+where)
    v = m['value']
    if v is not None and not _num(v):
        raise SchemaError('EXP-MEASURE-VALUE: '+where)
    if v is None and 'text' not in m:
        raise SchemaError('EXP-MEASURE-EMPTY: '+where)
    if 'ci' in m:
        ci = m['ci']
        if not (isinstance(ci, list) and len(ci) == 2 and all(_num(x) for x in ci) and ci[0] <= ci[1]):
            raise SchemaError('EXP-MEASURE-CI: '+where)
        if v is not None and not ci[0]-1e-9 <= v <= ci[1]+1e-9:
            raise SchemaError('EXP-MEASURE-CI-VALUE: '+where)
        if m.get('interval') not in INTERVALS:
            raise SchemaError('EXP-MEASURE-INTERVAL: '+where)
    elif 'interval' in m and m['interval'] not in INTERVALS:
        raise SchemaError('EXP-MEASURE-INTERVAL: '+where)
    if 'n' in m and (type(m['n']) is not int or m['n'] < 1):
        raise SchemaError('EXP-MEASURE-N: '+where)
    if 'text' in m:
        _bi(m['text'], where+'.text')


def _sim_interval(m, metric):
    if m.get('ci'):
        return m['ci']
    v = m['value'];tol = max(SIM_TOLERANCE*abs(v), metric.get('tolerance', 0))
    return [v-tol, v+tol]


def _router_interval(m):
    return m['ci'] if m.get('ci') else [m['value'], m['value']]


def _overlap(a, b):
    return a[0] <= b[1]+1e-9 and b[0] <= a[1]+1e-9


def _sign(x, eps):
    return 0 if abs(x) <= eps else (1 if x > 0 else -1)


def agreement(metric, status):
    """Does the router agree with the simulator? One rule, written down in EXPERIMENTAL-NOTE.md:
    levels: for each arm with both a simulated and a measured value, the simulator interval (its CI, else the point
            +-20 % or +-tolerance) overlaps the router interval (its CI, else the point);
    direction: when both arms are known on both sides and the router intervals of the two arms do not overlap, the sign
            of (scientific - ours) on the router equals the simulator's (a simulated difference within 10 % of the larger
            value counts as none).
    agree = every evaluable check passes; disagree = every one fails; partial = mixed; n/a = nothing evaluable;
    pending = no router value yet (a rejected method without one is n/a)."""
    router = metric.get('router')
    sim = metric.get('simulation') or {}
    if not router or (router.get('ours') is None and router.get('scientific') is None):
        return 'n/a' if status == 'rejected' else 'pending'
    checks = []
    have = lambda m: m is not None and m.get('value') is not None
    for arm in ARMS:
        s, r = sim.get(arm), router.get(arm)
        if have(s) and have(r):
            checks.append(_overlap(_sim_interval(s, metric), _router_interval(r)))
    if all(have(sim.get(a)) and have(router.get(a)) for a in ARMS):
        ri = [_router_interval(router[a]) for a in ARMS]
        if not _overlap(ri[0], ri[1]):
            so, ss = sim['ours']['value'], sim['scientific']['value']
            ds = _sign(ss-so, 0.1*max(abs(so), abs(ss)))
            dr = _sign(router['scientific']['value']-router['ours']['value'], 0)
            checks.append(ds == dr)
    if not checks:
        return 'n/a'
    if all(checks):
        return 'agree'
    if not any(checks):
        return 'disagree'
    return 'partial'


def validate(data, catalogue=None):
    """Raise SchemaError on the first problem; return the data unchanged. catalogue: the whole experiment_methods.json, for
    the links to its experiments (checked when given)."""
    if not isinstance(data, dict):
        raise SchemaError('EXP-SCHEMA')
    if set(data) != {'updated', 'title', 'intro', 'sources', 'runs', 'methods', 'cards'}:
        raise SchemaError('EXP-TOP-KEYS')
    cards = _cards(data.get('cards'), catalogue)
    if not isinstance(data.get('updated'), str) or not re.fullmatch(r'20[0-9]{2}-[01][0-9]-[0-3][0-9]', data['updated']):
        raise SchemaError('EXP-UPDATED')
    _bi(data.get('title'), 'title', True);_bi(data.get('intro'), 'intro', True)
    runs = data.get('runs')
    if not isinstance(runs, dict):
        raise SchemaError('EXP-RUNS')
    for rid, run in runs.items():
        if not re.fullmatch(r'[a-z0-9][a-z0-9.-]{2,63}', rid) or not isinstance(run, dict):
            raise SchemaError('EXP-RUN-ID: '+rid)
        if run.get('kind') not in RUN_KINDS or not re.fullmatch(r'20[0-9]{2}-[01][0-9]-[0-3][0-9]', str(run.get('date'))):
            raise SchemaError('EXP-RUN: '+rid)
        for key in ('router', 'version', 'source'):
            if not isinstance(run.get(key), str) or not run[key]:
                raise SchemaError('EXP-RUN-FIELD: '+rid+'.'+key)
        _bi(run.get('what'), 'runs.'+rid+'.what')
    methods = data.get('methods')
    if not isinstance(methods, list) or not methods:
        raise SchemaError('EXP-METHODS')
    seen = set();options_seen = {};cards_used = set()
    for m in methods:
        mid = m.get('id') if isinstance(m, dict) else None
        if not isinstance(mid, str) or not re.fullmatch(r'[a-z][a-z0-9_]{1,40}', mid) or mid in seen:
            raise SchemaError('EXP-METHOD-ID: '+repr(mid))
        seen.add(mid)
        base = {'id', 'group', 'title', 'what', 'card', 'status', 'shown', 'status_note', 'default_arm', 'save', 'arms', 'metrics', 'verdict'}
        if not base <= set(m) or not set(m) <= base | {'experiment', 'experiment_arm'} or (('experiment' in m) != ('experiment_arm' in m)):
            raise SchemaError('EXP-METHOD-KEYS: '+mid)
        if m['group'] not in GROUPS or m['status'] not in STATUSES or m['default_arm'] not in ARMS:
            raise SchemaError('EXP-METHOD-ENUM: '+mid)
        # a12-82 (owner 26.11.2026): 'used' cards stay open in the section, 'folded' ones go into its one collapsed block; a
        # rejected method is never 'used'
        if m['shown'] not in SHOWN or (m['status'] == 'rejected' and m['shown'] != 'folded'):
            raise SchemaError('EXP-METHOD-SHOWN: '+mid)
        if m['card'] not in cards or m['card'] in cards_used:
            raise SchemaError('EXP-METHOD-CARD: '+mid+' -> '+repr(m['card']))
        if 'changes' in cards[m['card']]:
            raise SchemaError('EXP-CARD-CHANGES: '+m['card']+' (a card of a method shows the from -> to of its arms, no own text)')
        cards_used.add(m['card'])
        for key in ('title', 'what', 'status_note'):
            _bi(m[key], mid+'.'+key, True)
        save = m['save']
        if not isinstance(save, dict) or save.get('rpc') not in SAVE_RPCS or type(save.get('stop')) is not bool or not set(save) <= {'rpc', 'stop', 'where'}:
            raise SchemaError('EXP-SAVE: '+mid)
        arms = m['arms']
        if not isinstance(arms, dict) or set(arms) != set(ARMS):
            raise SchemaError('EXP-ARMS: '+mid)
        for arm in ARMS:
            a = arms[arm]
            if not isinstance(a, dict) or set(a) != {'label', 'value'} or not isinstance(a['value'], dict):
                raise SchemaError('EXP-ARM: '+mid+'.'+arm)
            _bi(a['label'], mid+'.'+arm+'.label')
        keys = set(arms['ours']['value'])
        if keys != set(arms['scientific']['value']):
            raise SchemaError('EXP-ARM-OPTIONS: '+mid)
        if save['rpc'] == 'none':
            if save['stop']:
                raise SchemaError('EXP-SAVE-STOP: '+mid)
            if keys and m['status'] != 'rejected':
                if 'where' not in save:
                    raise SchemaError('EXP-SAVE-WHERE: '+mid)
            if 'where' in save:
                _bi(save['where'], mid+'.save.where')
        else:
            if m['status'] == 'rejected':
                raise SchemaError('EXP-REJECTED-SAVES: '+mid)
            if not keys or not keys <= set(RPC_OPTIONS[save['rpc']]) or 'where' in save:
                raise SchemaError('EXP-SAVE-OPTIONS: '+mid)
            for arm in ARMS:
                for k, v in arms[arm]['value'].items():
                    if not option_ok(save['rpc'], k, v):
                        raise SchemaError('EXP-SAVE-VALUE: '+mid+'.'+arm+'.'+k)
            if save['stop'] != needs_stop(save['rpc'], keys):
                raise SchemaError('EXP-SAVE-STOP-RULE: '+mid)
        if keys and arms['ours']['value'] == arms['scientific']['value']:
            raise SchemaError('EXP-ARMS-SAME: '+mid)
        if 'experiment' in m:
            if m['experiment_arm'] not in ARMS or m['status'] == 'rejected':
                raise SchemaError('EXP-EXPERIMENT-ARM: '+mid)
            if catalogue is not None:
                e = next((c for c in catalogue.get('methods', []) if c.get('id') == m['experiment']), None)
                if e is None:
                    raise SchemaError('EXP-EXPERIMENT-UNKNOWN: '+mid+' -> '+repr(m['experiment']))
                got = {CATALOGUE_OPTION.get(k, k): v for k, v in (e.get('settings') or {}).items()}
                if got != arms[m['experiment_arm']]['value']:
                    raise SchemaError('EXP-EXPERIMENT-SETTINGS: %s arm %s is %r, the catalogue experiment %s writes %r' % (mid, m['experiment_arm'], arms[m['experiment_arm']]['value'], m['experiment'], got))
        for k in keys:
            if k in options_seen:
                raise SchemaError('EXP-OPTION-TWICE: '+k+' in '+options_seen[k]+' and '+mid)
            options_seen[k] = mid
        if m['status'] == 'rejected' and save['rpc'] != 'none':
            raise SchemaError('EXP-REJECTED-SAVES: '+mid)
        metrics = m['metrics']
        if not isinstance(metrics, list) or not metrics:
            raise SchemaError('EXP-METRICS: '+mid)
        mseen = set()
        for x in metrics:
            xid = x.get('id') if isinstance(x, dict) else None
            where = mid+'.'+str(xid)
            if not isinstance(xid, str) or not re.fullmatch(r'[a-z][a-z0-9_]{1,40}', xid) or xid in mseen:
                raise SchemaError('EXP-METRIC-ID: '+where)
            mseen.add(xid)
            if not {'id', 'unit', 'better', 'label', 'simulation', 'router', 'agreement'} <= set(x) or not set(x) <= {'id', 'unit', 'better', 'label', 'simulation', 'router', 'agreement', 'tolerance', 'history'}:
                raise SchemaError('EXP-METRIC-KEYS: '+where)
            if x['unit'] not in UNITS or x['better'] not in ('lower', 'higher', 'none'):
                raise SchemaError('EXP-METRIC-ENUM: '+where)
            if 'tolerance' in x and not (_num(x['tolerance']) and x['tolerance'] >= 0):
                raise SchemaError('EXP-METRIC-TOLERANCE: '+where)
            _bi(x['label'], where+'.label', True)
            sim = x['simulation']
            if not isinstance(sim, dict) or set(sim) != {'ours', 'scientific', 'scenario', 'source'} or not isinstance(sim['source'], str):
                raise SchemaError('EXP-SIM: '+where)
            _bi(sim['scenario'], where+'.scenario')
            for arm in ARMS:
                _measure(sim[arm], where+'.simulation.'+arm)
            r = x['router']
            if r is not None:
                if not isinstance(r, dict) or not {'run', 'ours', 'scientific'} <= set(r) or not set(r) <= {'run', 'ours', 'scientific', 'note'} or r['run'] not in runs:
                    raise SchemaError('EXP-ROUTER: '+where)
                if 'note' in r:
                    _bi(r['note'], where+'.router.note')
                for arm in ARMS:
                    _measure(r[arm], where+'.router.'+arm)
            # history: earlier router measurements replaced by a newer run (kept, never deleted: failed evidence is preserved)
            for h in x.get('history', []):
                if not isinstance(h, dict) or not {'run', 'ours', 'scientific'} <= set(h) or not set(h) <= {'run', 'ours', 'scientific', 'note', 'agreement'} or h['run'] not in runs:
                    raise SchemaError('EXP-HISTORY: '+where)
                for arm in ARMS:
                    _measure(h[arm], where+'.history.'+arm)
            if 'history' in x and not isinstance(x['history'], list):
                raise SchemaError('EXP-HISTORY: '+where)
            if x['agreement'] not in AGREEMENTS or x['agreement'] != agreement(x, m['status']):
                raise SchemaError('EXP-AGREEMENT: '+where+' stored '+repr(x['agreement'])+', rule gives '+repr(agreement(x, m['status'])))
        v = m['verdict']
        if not isinstance(v, dict) or set(v) != {'simulation', 'registry', 'note', 'source'} or v['simulation'] not in SIM_VERDICTS or v['registry'] not in REGISTRY or not isinstance(v['source'], str):
            raise SchemaError('EXP-VERDICT: '+mid)
        _bi(v['note'], mid+'.verdict.note')
    for cid, c in cards.items():
        if cid not in cards_used and 'changes' not in c:
            raise SchemaError('EXP-CARD-CHANGES: '+cid+' (a card without a method keeps its own from -> to text)')
    return data


def _cards(cards, catalogue=None):
    """The science cards (owner rule 08.11.2026: every method is shown with its plain name, the science it comes from and a
    short description, never only a code). Copied from the independently checked catalogue private/science-methods-catalog.json
    (origin "catalog") or written for a product-only method (origin "product"). Returns {id: card}."""
    if not isinstance(cards, list) or not cards:
        raise SchemaError('EXP-CARDS')
    out = {};exp_seen = set()
    for c in cards:
        cid = c.get('id') if isinstance(c, dict) else None
        if not isinstance(cid, str) or not re.fullmatch(r'[a-z][a-z0-9-]{1,40}', cid) or cid in out:
            raise SchemaError('EXP-CARD-ID: '+repr(cid))
        if not {'id', 'origin', 'name', 'science', 'what', 'experiments'} <= set(c) or not set(c) <= {'id', 'origin', 'name', 'science', 'what', 'changes', 'experiments'} or c['origin'] not in ('catalog', 'product'):
            raise SchemaError('EXP-CARD-KEYS: '+cid)
        for key in ('name', 'science', 'what', 'changes'):
            if key in c:
                _bi(c[key], 'cards.'+cid+'.'+key, True)
        if not isinstance(c['experiments'], list):
            raise SchemaError('EXP-CARD-EXPERIMENTS: '+cid)
        for e in c['experiments']:
            if e in exp_seen or (catalogue is not None and not any(x.get('id') == e for x in catalogue.get('methods', []))):
                raise SchemaError('EXP-CARD-EXPERIMENT: '+cid+' -> '+repr(e))
            exp_seen.add(e)
        out[cid] = c
    if catalogue is not None:
        missing = [x.get('id') for x in catalogue.get('methods', []) if x.get('id') not in exp_seen]
        if missing:
            raise SchemaError('EXP-CARD-EXPERIMENT-MISSING: '+', '.join(map(str, missing)))
    return out


def load_catalogue(path=SOURCE):
    """(whole catalogue, validated experimental_settings)."""
    cat = json.loads(Path(path).read_text(encoding='utf-8'))
    if not isinstance(cat, dict) or KEY not in cat or list(cat)[-1] != KEY:
        raise SchemaError('EXP-CATALOGUE: %s must be the last key of %s' % (KEY, Path(path).name))
    return cat, validate(cat[KEY], cat)


def load_source(path=SOURCE):
    return load_catalogue(path)[1]


def source_text(data, path=SOURCE):
    """The catalogue text with only its last key replaced: the Experiment page part stays byte-identical."""
    text = Path(path).read_text(encoding='utf-8').replace('\r\n', '\n')
    at = text.index('\n  "'+KEY+'": ')
    out = text[:at]+'\n  "'+KEY+'": '+json.dumps(data, ensure_ascii=False, indent=2).replace('\n', '\n  ')+'\n}\n'
    json.loads(out)
    return out


# ---------------- interval helpers (used by the night-report import) ----------------
Z95 = 1.959963984540054


def wilson(k, n, z=Z95):
    """95 % Wilson score interval of a proportion k/n, in percent."""
    if type(k) is not int or type(n) is not int or n < 1 or not 0 <= k <= n:
        raise ValueError('WILSON-INPUT')
    p = k/n;d = 1+z*z/n;c = p+z*z/(2*n);h = z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))
    return [100*max(0.0, (c-h)/d), 100*min(1.0, (c+h)/d)]


def _gamma_p(a, x):
    """Regularized lower incomplete gamma P(a, x) (series / continued fraction, Numerical Recipes)."""
    if x <= 0:
        return 0.0
    gln = math.lgamma(a)
    if x < a+1:
        ap, s, d = a, 1.0/a, 1.0/a
        for _ in range(1000):
            ap += 1;d *= x/ap;s += d
            if abs(d) < abs(s)*1e-15:
                break
        return s*math.exp(-x+a*math.log(x)-gln)
    b = x+1-a;c = 1e300;d = 1/b;h = d
    for i in range(1, 1000):
        an = -i*(i-a);b += 2;d = an*d+b;d = 1e-300 if abs(d) < 1e-300 else d;c = b+an/c;c = 1e-300 if abs(c) < 1e-300 else c
        d = 1/d;delta = d*c;h *= delta
        if abs(delta-1) < 1e-15:
            break
    return 1-math.exp(-x+a*math.log(x)-gln)*h


def _gamma_quantile(a, p):
    lo, hi = 0.0, max(10.0, a*10+50)
    for _ in range(200):
        mid = (lo+hi)/2
        if _gamma_p(a, mid) < p:
            lo = mid
        else:
            hi = mid
    return (lo+hi)/2


def poisson_rate(k, exposure):
    """Exact (Garwood) 95 % interval of a Poisson rate: k events in `exposure` units (e.g. days)."""
    if type(k) is not int or k < 0 or not _num(exposure) or exposure <= 0:
        raise ValueError('POISSON-INPUT')
    lo = 0.0 if k == 0 else _gamma_quantile(k, 0.025)
    hi = _gamma_quantile(k+1, 0.975)
    return [lo/exposure, hi/exposure]


def median_interval(samples):
    """Median and its distribution-free 95 % interval from order statistics (binomial). Below n = 6 no order-statistic
    interval reaches 95 %: the range (min..max) is returned and marked 'range'."""
    xs = sorted(samples);n = len(xs)
    if n < 1 or not all(_num(x) for x in xs):
        raise ValueError('MEDIAN-INPUT')
    med = xs[n//2] if n % 2 else (xs[n//2-1]+xs[n//2])/2
    if n < 6:
        return med, [xs[0], xs[-1]], 'range'
    cdf = lambda j: sum(math.comb(n, i) for i in range(j+1))/2**n
    j = 0
    while cdf(j+1) <= 0.025:
        j += 1
    return med, [xs[j], xs[n-1-j]], 'median-order95'


# ---------------- presentation (docs and Help share these) ----------------
def fmt(x, lang):
    if x is None:
        return '—'
    if isinstance(x, float) and x.is_integer() and abs(x) >= 100:
        x = int(x)
    s = ('%.2f' % x).rstrip('0').rstrip('.') if isinstance(x, float) else str(x)
    s = s.replace('-', '−') if s.startswith('-') else s
    return s.replace('.', ',') if lang == 'ru' else s


def unit(u, lang):
    return UNITS[u] if lang == 'ru' else u


def measure_text(m, u, lang):
    if m is None:
        return '—'
    out = (fmt(m['value'], lang)+(' '+unit(u, lang) if unit(u, lang) else '')) if m.get('value') is not None else ''
    if m.get('ci'):
        out += ' ['+fmt(m['ci'][0], lang)+'–'+fmt(m['ci'][1], lang)+', '+INTERVAL_NAMES[m['interval']][lang]+']'
    if m.get('n'):
        out += ' n='+str(m['n'])
    if m.get('text'):
        out += (' · ' if out else '')+m['text'][lang]
    return out


INTERVAL_NAMES = {'wilson95': {'en': 'Wilson 95 %', 'ru': 'Вильсон 95 %'}, 'poisson95': {'en': 'Poisson 95 %', 'ru': 'Пуассон 95 %'},
                  'median-order95': {'en': 'median 95 %', 'ru': 'медиана 95 %'}, 'range': {'en': 'min–max', 'ru': 'мин–макс'},
                  'ci95': {'en': '95 % CI', 'ru': '95 % ДИ'}, 'sd': {'en': '±SD', 'ru': '±СО'}, 'reported': {'en': 'as reported', 'ru': 'как в отчёте'}}
AGREE_NAMES = {'agree': {'en': 'agrees', 'ru': 'совпало'}, 'disagree': {'en': 'disagrees', 'ru': 'не совпало'},
               'partial': {'en': 'partly agrees', 'ru': 'совпало частично'}, 'pending': {'en': 'router measurement pending', 'ru': 'замер на роутере ожидается'},
               'n/a': {'en': 'not comparable', 'ru': 'не сравнимо'}}
STATUS_NAMES = {'experimental': {'en': 'experimental', 'ru': 'экспериментальный'}, 'proven': {'en': 'proven, moved to the normal settings', 'ru': 'доказан, перенесён в обычные настройки'},
                'rejected': {'en': 'rejected, removed', 'ru': 'отвергнут, убран'}}
RPC_WHERE = {'setup_recovery': {'en': 'Experiment -> Experimental settings (saved with the rules; Auto off)', 'ru': 'Эксперимент → Экспериментальные настройки (сохраняется с правилами; Auto выключен)'},
             'setup_detector': {'en': 'Experiment -> Experimental settings', 'ru': 'Эксперимент → Экспериментальные настройки'},
             'setup_response': {'en': 'Experiment -> Experimental settings', 'ru': 'Эксперимент → Экспериментальные настройки'},
             'advisor_settings': {'en': 'Experiment -> Experimental settings (advisor)', 'ru': 'Эксперимент → Экспериментальные настройки (советник)'}}


def where_text(m, lang):
    s = m['save']
    if m['status'] == 'rejected':
        return {'en': 'not offered', 'ru': 'не предлагается'}[lang]
    if s['rpc'] == 'none':
        return s.get('where', {'en': '—', 'ru': '—'})[lang]
    return RPC_WHERE[s['rpc']][lang]+(' · '+{'en': 'needs Auto off', 'ru': 'нужен выключенный Auto'}[lang] if s['stop'] and s['rpc'] != 'setup_recovery' else '')


def router_runs(data, m):
    return sorted({x['router']['run'] for x in m['metrics'] if x['router']})


def experiment_line(m, catalogue, lang):
    if 'experiment' not in m or catalogue is None:
        return ''
    e = next(c for c in catalogue['methods'] if c['id'] == m['experiment'])
    title = e['title'][1 if lang == 'en' else 0]
    states = {'tested-worse': ('tested: worse', 'проверен: хуже'), 'tested-better': ('tested: better', 'проверен: лучше'),
              'tested-same': ('tested: the same', 'проверен: так же'), 'not-tested': ('not tested yet', 'пока не проверен')}
    st = states.get(e.get('state'), (str(e.get('state')), str(e.get('state'))))[0 if lang == 'en' else 1]
    arm = ({'ours': 'ours', 'scientific': 'scientific'} if lang == 'en' else {'ours': 'наш', 'scientific': 'научный'})[m['experiment_arm']]
    if lang == 'en':
        return '- On-router experiment (Experiment page): «%s», %s design, compares the %s arm with your settings; state: %s (the page shows the hours it needs).' % (title, e.get('design'), arm, st)
    return '- Опыт на роутере (страница «Эксперимент»): «%s», схема %s, сравнивает вариант «%s» с вашими настройками; состояние: %s (сколько часов нужно — на странице).' % (title, e.get('design'), arm, st)


def change_text(m, lang):
    """What choosing the other arm changes, from -> to: the product default arm first (the same text the page shows)."""
    a = m['default_arm'];b = 'ours' if a == 'scientific' else 'scientific'
    keys = ', '.join(m['arms'][a]['value'])
    return (keys+': ' if keys else '')+m['arms'][a]['label'][lang]+' → '+m['arms'][b]['label'][lang]


def card_of(data, m):
    return next(c for c in data['cards'] if c['id'] == m['card'])


def other_cards(data):
    used = {m['card'] for m in data['methods']}
    return [c for c in data['cards'] if c['id'] not in used]


def card_text(c, lang, change=None):
    """One card as plain text: name (science) - description - what it changes - code id."""
    en = lang == 'en'
    return (c['name'][lang]+' — '+('science: ' if en else 'наука: ')+c['science'][lang]+' '+c['what'][lang]+' '+
            ('What it changes: ' if en else 'Что меняет: ')+(change if change is not None else c['changes'][lang])+' ('+c['id']+')')


def docs_markdown(data, lang, catalogue=None):
    en = lang == 'en';L = lambda e, r: e if en else r
    out = ['<!-- doc-role: current-generated-experiments -->', '# '+data['title'][lang], '',
           L('Generated by scripts/build-experiments.py from the key experimental_settings of router/files/usr/lib/homensai-vpn/experiment_methods.json (the one data file: the Experiment page catalogue; the section «Experimental settings» shows the same data). Do not edit by hand.',
             'Создано скриптом scripts/build-experiments.py из ключа experimental_settings файла router/files/usr/lib/homensai-vpn/experiment_methods.json (единственный файл данных: каталог страницы «Эксперимент»; раздел «Экспериментальные настройки» показывает те же данные). Вручную не править.'),
           '', L('Updated: ', 'Обновлено: ')+data['updated']+' · ['+L('Built-in Help', 'Встроенная помощь')+'](BUILTIN-HELP.'+lang+'.md#'+HELP_ID+') · ['+L('Science principles', 'Принципы науки')+'](PRINCIPLES-SCIENCE.'+lang+'.md) · '+('[Русский](EXPERIMENTS.ru.md)' if en else '[English](EXPERIMENTS.en.md)'), '',
           data['intro'][lang], '',
           '## '+L('Status of every method', 'Статус каждого метода'), '',
           '| '+' | '.join([L('Method', 'Метод'), L('Status', 'Статус'), L('Product default', 'Умолчание продукта'), L('Where to choose', 'Где выбирать'), L('Simulator verdict', 'Вердикт симулятора'), L('Router', 'Роутер')])+' |',
           '|---|---|---|---|---|---|']
    for m in data['methods']:
        meas = [x for x in m['metrics'] if x['router']]
        router = ', '.join(sorted({AGREE_NAMES[x['agreement']][lang] for x in meas})) if meas else L('measurements pending', 'замеры ожидаются')
        out.append('| ['+m['title'][lang]+'](#'+m['id'].replace('_', '-')+') | '+STATUS_NAMES[m['status']][lang]+' | '+
                   m['arms'][m['default_arm']]['label'][lang]+' | '+where_text(m, lang)+' | '+m['verdict']['simulation']+(' / '+m['verdict']['registry'] if m['verdict']['registry'] else '')+' | '+router+' |')
    others = other_cards(data)
    if others:
        out += ['', '## '+L('Other scientific methods of the product (no choice in this section)', 'Другие научные методы продукта (без выбора в этом разделе)'), '']
        for c in others:
            out.append('- **'+c['name'][lang]+'** — '+L('science', 'наука')+': '+c['science'][lang]+' '+c['what'][lang]+' '+L('What it changes', 'Что меняет')+': '+c['changes'][lang]+' <sub>`'+c['id']+'`</sub>')
    if catalogue is not None:
        out += ['', '<a id="on-router-experiments"></a>', '## '+L('On-router experiments: all %d methods', 'Эксперименты на роутере: все %d методов') % len(catalogue.get('methods', [])), '',
                experiments_intro(lang), '']+['- '+row for row in experiment_rows(catalogue, lang)]
    out += ['', '## '+L('Agreement rule', 'Правило совпадения'), '',
            L('Levels: for each arm with both numbers, the simulator interval (its CI, otherwise the point ±20 %) must overlap the router interval (its CI, otherwise the point). Direction: when both arms are measured and their router intervals do not overlap, the router must show the same sign of (scientific − ours) as the simulator. Agrees = every evaluable check passes; disagrees = every one fails; partly = mixed.',
              'Уровни: для каждого варианта, где есть оба числа, интервал симулятора (его ДИ, иначе точка ±20 %) должен пересекаться с интервалом роутера (его ДИ, иначе точка). Направление: если измерены оба варианта и их интервалы на роутере не пересекаются, знак разницы (научный − наш) на роутере должен совпасть с симулятором. «Совпало» — прошли все проверки, которые можно сделать; «не совпало» — не прошла ни одна; «частично» — смешанно.'), '']
    runs = data['runs']
    out += ['## '+L('Router runs', 'Прогоны на роутере'), '']
    for rid, run in runs.items():
        out.append('- `'+rid+'` — '+run['date']+', '+run['router']+' '+run['version']+', '+(L('live', 'вживую') if run['kind'] == 'live' else L('replay of real router data', 'переигрывание реальных данных роутера'))+': '+run['what'][lang]+' ('+run['source']+')')
    out.append('')
    for m in data['methods']:
        c = card_of(data, m)
        out += ['<a id="'+m['id'].replace('_', '-')+'"></a>', '## '+m['title'][lang], '',
                '**'+L('Method', 'Метод')+':** '+c['name'][lang]+' · **'+L('Science', 'Наука')+':** '+c['science'][lang], '',
                c['what'][lang], '',
                '**'+L('What it changes', 'Что меняет')+':** '+change_text(m, lang)+' · <sub>`'+m['id']+'` / `'+c['id']+'`</sub>', '',
                '**'+L('Status', 'Статус')+':** '+STATUS_NAMES[m['status']][lang]+'. '+m['status_note'][lang], '',
                m['what'][lang], '',
                '- '+L('Ours', 'Наш')+': '+m['arms']['ours']['label'][lang]+(' — `'+', '.join(k+'='+uci_text(v) for k, v in m['arms']['ours']['value'].items())+'`' if m['arms']['ours']['value'] else ''),
                '- '+L('Scientific', 'Научный')+': '+m['arms']['scientific']['label'][lang]+(' — `'+', '.join(k+'='+uci_text(v) for k, v in m['arms']['scientific']['value'].items())+'`' if m['arms']['scientific']['value'] else ''),
                '- '+L('Where to choose', 'Где выбирать')+': '+where_text(m, lang)]+([experiment_line(m, catalogue, lang)] if 'experiment' in m and catalogue else [])+['',
                '| '+' | '.join([L('Metric', 'Показатель'), L('Arm', 'Вариант'), L('Simulation predicted', 'Симуляция предсказала'), L('On the router we measured', 'На роутере измерили'), L('Agreement', 'Совпадение')])+' |',
                '|---|---|---|---|---|']
        for x in m['metrics']:
            for i, arm in enumerate(ARMS):
                r = x['router'][arm] if x['router'] else None
                rtext = measure_text(r, x['unit'], lang) if r else (L('pending', 'ожидается') if not x['router'] else '—')
                if r:
                    rtext += ' ('+x['router']['run']+')'
                out.append('| '+(x['label'][lang]+' ('+unit(x['unit'], lang)+')' if i == 0 and x['unit'] else x['label'][lang] if i == 0 else '')+' | '+
                           (L('ours', 'наш') if arm == 'ours' else L('scientific', 'научный'))+' | '+measure_text(x['simulation'][arm], x['unit'], lang).replace('|', '/')+' | '+rtext.replace('|', '/')+' | '+
                           (AGREE_NAMES[x['agreement']][lang] if i == 0 else '')+' |')
            out.append('| | | '+L('Scenario', 'Сценарий')+': '+x['simulation']['scenario'][lang]+' · '+x['simulation']['source']+' | | |')
            for h in x.get('history', []):
                out.append('| | '+L('earlier', 'раньше')+' | | '+L('ours', 'наш')+' '+measure_text(h['ours'], x['unit'], lang).replace('|', '/')+'; '+L('scientific', 'научный')+' '+measure_text(h['scientific'], x['unit'], lang).replace('|', '/')+' ('+h['run']+') | '+AGREE_NAMES[h.get('agreement', 'n/a')][lang]+' |')
        out += ['', '**'+L('Study verdict', 'Вердикт исследования')+':** '+m['verdict']['simulation']+(' / '+m['verdict']['registry'] if m['verdict']['registry'] else '')+' — '+m['verdict']['note'][lang]+' ('+m['verdict']['source']+')', '']
    return '\n'.join(out).rstrip()+'\n'


# ---------------- the on-router experiments of all 20 methods (R8, alpha12), from the catalogue "methods" ----------------
SAVE_NAMES = {'detector': ('Settings -> For experts -> Detector and sensors (setup_detector)', 'Настройки → Для эксперта → Детектор и датчики (setup_detector)'),
              'recovery': ('the recovery settings (setup_recovery; Auto is stopped for the change and started again only if it was on)',
                           'настройки восстановления (setup_recovery; Auto останавливается на время смены и включается снова, только если был включён)'),
              'response': ('Settings -> Best-server pick (setup_response)', 'Настройки → Подбор лучшего сервера (setup_response)'),
              'advisor': ('the network advisor mode (advisor_settings)', 'режим советника сети (advisor_settings)'),
              'slider': ('the master slider position (the advisor\'s safety rules; your exact values come back)',
                         'положение главного ползунка (правила безопасности советника; ваши точные значения возвращаются)'),
              'recovery+shadow': ('nothing: shadow', 'ничего: тень')}
DESIGN_NAMES = {'shadow': ('shadow (no risk, nothing switched)', 'тень (без риска, ничего не переключается)'),
                'crossover': ('alternating periods ours / method with a washout', 'чередование периодов «наши» / «метод» с промывкой')}


def validate_experiments(catalogue):
    """The catalogue methods of the Experiment page: 20, each startable (settings + a known save path) or honestly
    unavailable (code + RU/EN reason), or 'requires' an owner setting with its code and reason."""
    methods = catalogue.get('methods', [])
    ids = [m.get('id') for m in methods]
    # a12-65 (D1-D3): a method taken out of the experiments stays documented in "removed" (id, since, settings, RU/EN why)
    removed = catalogue.get('removed', [])
    gone = [r.get('id') for r in removed]
    for r in removed:
        if set(r) != {'id', 'since', 'settings', 'why'} or r['id'] in ids:
            raise SchemaError('EXP-CATALOGUE-REMOVED: '+repr(r.get('id')))
        _bi_list(r['why'], 'removed.'+r['id']+'.why')
    want = 20 - len(set(gone))
    if len(ids) != want or len(set(ids)) != want:
        raise SchemaError('EXP-CATALOGUE-METHODS: %d methods, %d distinct (%d expected)' % (len(ids), len(set(ids)), want))
    for m in methods:
        mid = m['id']
        if m.get('design') not in DESIGN_NAMES or m.get('primary') not in catalogue.get('metrics', {}):
            raise SchemaError('EXP-CATALOGUE-DESIGN: '+mid)
        off = m.get('unavailable')
        if off is not None:
            if m.get('settings') is not None or m.get('save') != 'none' or not re.fullmatch('EXPERIMENT-[A-Z-]+', off.get('code', '')):
                raise SchemaError('EXP-CATALOGUE-UNAVAILABLE: '+mid)
            _bi_list(off.get('why'), mid+'.unavailable.why')
            continue
        if m['design'] != 'shadow' and (not isinstance(m.get('settings'), dict) or not m['settings'] or m.get('save') not in SAVE_NAMES):
            raise SchemaError('EXP-CATALOGUE-SAVE: '+mid)
        inv = m.get('inverse')
        if inv is not None and (not isinstance(inv, dict) or set(inv) != set(m['settings']) or inv == m['settings']):
            raise SchemaError('EXP-CATALOGUE-INVERSE: '+mid)
        req = m.get('requires')
        if req is not None:
            if set(req) != {'setting', 'value', 'code', 'why'} or not re.fullmatch('EXPERIMENT-[A-Z-]+', req['code']):
                raise SchemaError('EXP-CATALOGUE-REQUIRES: '+mid)
            _bi_list(req['why'], mid+'.requires.why')
    return methods


def _bi_list(x, where):
    if not isinstance(x, list) or len(x) != 2 or not all(isinstance(t, str) and t for t in x) or not CYR.search(x[0]):
        raise SchemaError('EXP-CATALOGUE-TEXT: '+where)


def experiment_rows(catalogue, lang):
    """One line per catalogue method: name, design, primary measure, what the experiment writes, or the reason it cannot run."""
    i = 0 if lang == 'en' else 1   # SAVE_NAMES / DESIGN_NAMES: (en, ru)
    c = 1 if lang == 'en' else 0   # the catalogue's pairs: [ru, en]
    L = lambda e, r: e if lang == 'en' else r
    out = []
    for m in validate_experiments(catalogue):
        title = m['title'][c]
        metric = catalogue['metrics'][m['primary']]['title'][c]
        if m.get('unavailable'):
            out.append('%s — %s %s' % (title, m['unavailable']['why'][c], m['unavailable']['code']))
            continue
        where = SAVE_NAMES['recovery+shadow' if m['design'] == 'shadow' else m['save']][i]
        line = '%s — %s; %s: %s; %s: %s' % (title, DESIGN_NAMES[m['design']][i], L('primary measure', 'главная мера'), metric,
                                            L('written through', 'пишется через'), where)
        if m.get('inverse'):
            inv = ', '.join('%s=%s' % (k, str(v).lower() if isinstance(v, bool) else v) for k, v in sorted(m['inverse'].items()))
            line += L('; when your setting already equals the method, it is compared against %s (the result reads the other way round)',
                      '; если ваша настройка уже равна методу, сравнение идёт с %s (результат читается наоборот)') % inv
        if m.get('requires'):
            line += '. '+m['requires']['why'][c]+' '+m['requires']['code']
        out.append(line)
    for r in catalogue.get('removed', []):
        out.append('`%s` (%s) — %s' % (r['id'], ', '.join('%s=%s' % kv for kv in sorted(r['settings'].items())), r['why'][c]))
    return out


def experiments_intro(lang):
    return {'en': 'On-router experiments (page Experiment, the scientific methods of the catalogue): each method compares itself with your settings on live traffic, with the same measures, the 4 states (better / worse / same / not tested) and the time needed from the power calculation. Start and Stop (with a confirmation that keeps the partial data) as usual, optional Telegram summary. A method that no product setting switches, or one that needs your own typed consent first, is shown greyed with the reason and its code and cannot be started from the page; the program never types a consent for you.',
            'ru': 'Эксперименты на роутере (страница «Эксперимент», научные методы каталога): каждый метод сравнивается с вашими настройками на живом трафике, по тем же мерам, с 4 состояниями (лучше / хуже / так же / не проверен) и временем из расчёта мощности. Запуск и «Остановить» (с подтверждением, данные сохраняются) как обычно, по желанию итог в Telegram. Метод, который не переключается настройками продукта, или метод, которому сначала нужно ваше собственное набранное согласие, показан серым с причиной и кодом и со страницы не запускается; программа никогда не набирает согласие за вас.'}[lang]


def help_topic(data, catalogue=None):
    """The Help topic «experimental-settings» as a HELP_TOPICS entry (EN first, RU second, like every topic)."""
    def bi(e, r):
        return [e, r]
    steps = [{'t': bi(data['intro']['en'], data['intro']['ru'])},
             {'t': bi('Where: the page Experiment (menu «Experiment» in the Simple view, tab «Experiment» in the Console view; Settings -> For experts links to it), section Experimental settings. Each method shows two choices, ours and scientific, and next to them what the simulator predicted and what the router measured (n, date, interval). Saving goes through the same router checks as every other setting: settings of the Auto loop are saved only with Auto off (the router refuses with CONFIG-STOP-AUTO-FIRST and nothing is written; stop Auto yourself, then save), saving never starts Auto and never accepts the terms. A linked on-router experiment shows its state and how many hours it needs.',
                      'Где: страница «Эксперимент» (пункт меню «Эксперимент» в виде «Простой», вкладка «Эксперимент» в виде «Пульт»; из «Настройки → Для эксперта» туда ведёт ссылка), раздел «Экспериментальные настройки». У каждого метода два варианта, «наш» и «научный», а рядом — что предсказал симулятор и что измерил роутер (n, дата, интервал). Сохранение проходит те же проверки роутера, что и любая настройка: настройки цикла Auto сохраняются только при выключенном Auto (роутер отказывает с CONFIG-STOP-AUTO-FIRST и ничего не записывает; остановите Auto сами и сохраните), сохранение никогда не включает Auto и не принимает условия. У связанного опыта на роутере видно его состояние и сколько часов он требует.')},
             {'t': bi('Badges: experimental - you may choose; proven - moved to the normal settings; rejected - shown greyed with the reason, no choice. "Agrees" means the router numbers fall inside the simulator interval (point +-20 % without one) and show the same direction. Simulator numbers are predictions, not measurements.',
                      'Метки: «экспериментальный» — можно выбрать; «доказан» — перенесён в обычные настройки; «отвергнут» — показан серым с причиной, без выбора. «Совпало» значит, что числа роутера попали в интервал симулятора (без него — точка ±20 %) и показывают то же направление. Числа симулятора — прогноз, а не измерение.')}]
    for m in data['methods']:
        def line(lang):
            c = card_of(data, m)
            parts = [m['title'][lang]+' — '+STATUS_NAMES[m['status']][lang]+'. '+('Method: ' if lang == 'en' else 'Метод: ')+card_text(c, lang, change_text(m, lang)), m['what'][lang]]
            for x in m['metrics']:
                so, ss = x['simulation']['ours'], x['simulation']['scientific']
                lab = {'en': ('simulation', 'ours', 'scientific', 'router'), 'ru': ('симуляция', 'наш', 'научный', 'роутер')}[lang]
                txt = x['label'][lang]+': '+lab[0]+' '+lab[1]+' '+measure_text(so, x['unit'], lang)+', '+lab[2]+' '+measure_text(ss, x['unit'], lang)
                if x['router']:
                    r = x['router']
                    txt += '; '+lab[3]+' ('+r['run']+') '+lab[1]+' '+measure_text(r['ours'], x['unit'], lang)+', '+lab[2]+' '+measure_text(r['scientific'], x['unit'], lang)
                txt += ' — '+AGREE_NAMES[x['agreement']][lang]
                parts.append(txt)
            parts.append(m['status_note'][lang])
            return ' · '.join(parts)
        steps.append({'t': bi(line('en'), line('ru'))})
    others = other_cards(data)
    if others:
        steps.append({'t': bi('Other scientific methods of the product (no choice in this section): '+' · '.join(card_text(c, 'en') for c in others),
                              'Другие научные методы продукта (без выбора в этом разделе): '+' · '.join(card_text(c, 'ru') for c in others))})
    if catalogue is not None:
        steps.append({'t': bi(experiments_intro('en'), experiments_intro('ru'))})
        for en, ru in zip(experiment_rows(catalogue, 'en'), experiment_rows(catalogue, 'ru')):
            steps.append({'t': bi(en, ru)})
    steps.append({'t': bi('Full tables with sources: docs/EXPERIMENTS.en.md.', 'Полные таблицы с источниками: docs/EXPERIMENTS.ru.md.')})
    topic = {'id': HELP_ID, 'open': False, 'title': bi('Experimental settings: our method or the scientific one', 'Экспериментальные настройки: наш метод или научный'),
             'when': bi('You want to choose between our rule and a scientific method and see whether it is worth it: what the simulator predicted and what the router measured.',
                        'Вы хотите выбрать между нашим правилом и научным методом и понять, стоит ли: что предсказал симулятор и что измерил роутер.'),
             'steps': steps}
    return ('/* GENERATED by scripts/build-experiments.py from router/experiments/methods.json - do not edit. The Help topic of the\n'
            '   section «Экспериментальные настройки» / "Experimental settings" (router/ui/experimental.js). */\n'
            'HELP_TOPICS.push('+json.dumps(topic, ensure_ascii=False, separators=(',', ':'))+');\n')


def outputs(data, catalogue=None):
    files = {HELP_JS: help_topic(data, catalogue)}
    for lang, path in DOCS.items():
        files[path] = docs_markdown(data, lang, catalogue)
    return files
