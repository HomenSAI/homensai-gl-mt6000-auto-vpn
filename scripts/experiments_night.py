"""Night-report import for the experiments data file (format: router/tests/EXPERIMENTAL-NOTE.md, "Night report input").

apply_night_report(data, report) -> (new data, summary lines). It refuses (SchemaError) a report whose arm settings differ from
the data file, an unknown method or metric (unless defined in new_metrics), a duplicate measurement or a malformed measure.
Intervals are computed here from the raw counts (Wilson for proportions, exact Garwood for event rates, order statistics for
the median of samples), so the night runner reports what it saw, not its own statistics. Statuses are never changed here:
proven / rejected is the owner's decision after reading the summary."""
import copy

import experiments_lib as X

REPORT_SCHEMA = 'homensai-night-results/1'
RATE_UNITS = {'day': ('/day', '/channel-day'), 'hour': ('/h',)}


def report_measure(entry, metric, where):
    """One measured arm of one metric -> a measure of the data file (value, interval, n)."""
    kinds = [k for k in ('samples', 'successes', 'events', 'value') if k in entry]
    if len(kinds) != 1:
        raise X.SchemaError('NIGHT-MEASURE-KIND: '+where+' (exactly one of samples / successes+trials / events+exposure / value)')
    kind = kinds[0]
    if kind == 'samples':
        if set(entry)-{'id', 'arm', 'samples', 'text'}:
            raise X.SchemaError('NIGHT-MEASURE-FIELDS: '+where)
        try:
            med, ci, interval = X.median_interval(entry['samples'])
        except (ValueError, TypeError):
            raise X.SchemaError('NIGHT-SAMPLES: '+where)
        out = {'value': med, 'ci': ci, 'n': len(entry['samples']), 'interval': interval}
    elif kind == 'successes':
        if set(entry)-{'id', 'arm', 'successes', 'trials', 'text'} or metric['unit'] != '%':
            raise X.SchemaError('NIGHT-PROPORTION: '+where+' (successes/trials need a metric in %)')
        k, n = entry['successes'], entry.get('trials')
        try:
            lo, hi = X.wilson(k, n)
        except ValueError:
            raise X.SchemaError('NIGHT-PROPORTION-VALUES: '+where)
        out = {'value': round(100*k/n, 4), 'ci': [round(lo, 4), round(hi, 4)], 'n': n, 'interval': 'wilson95', 'k': k}
    elif kind == 'events':
        if (set(entry)-{'id', 'arm', 'events', 'exposure', 'exposure_unit', 'text'} or entry.get('exposure_unit') not in RATE_UNITS
                or metric['unit'] not in RATE_UNITS[entry['exposure_unit']]):
            raise X.SchemaError('NIGHT-RATE: '+where+' (exposure_unit "day" for /day or /channel-day, "hour" for /h)')
        try:
            lo, hi = X.poisson_rate(entry['events'], entry.get('exposure'))
        except ValueError:
            raise X.SchemaError('NIGHT-RATE-VALUES: '+where)
        out = {'value': round(entry['events']/entry['exposure'], 4), 'ci': [round(lo, 4), round(hi, 4)], 'interval': 'poisson95',
               'k': entry['events'], 'exposure': entry['exposure']}
    else:
        if set(entry)-{'id', 'arm', 'value', 'ci', 'n', 'interval', 'text'}:
            raise X.SchemaError('NIGHT-MEASURE-FIELDS: '+where)
        out = {k: entry[k] for k in ('value', 'ci', 'n', 'interval') if k in entry}
        if 'ci' in out and 'interval' not in out:
            out['interval'] = 'reported'
    if 'text' in entry:
        out['text'] = entry['text']
    X._measure(out, where)
    return out


def winner(x, router):
    o, s = router.get('ours'), router.get('scientific')
    if not (o and s) or x['better'] == 'none' or o.get('value') is None or s.get('value') is None:
        return ''
    if X._overlap(o.get('ci') or [o['value']]*2, s.get('ci') or [s['value']]*2):
        return 'no clear difference on the router'
    return 'scientific better on the router' if (s['value'] < o['value']) == (x['better'] == 'lower') else 'ours better on the router'


def apply_night_report(data, report, catalogue=None):
    if not isinstance(report, dict) or report.get('schema') != REPORT_SCHEMA:
        raise X.SchemaError('NIGHT-SCHEMA (expected %s)' % REPORT_SCHEMA)
    for key in ('run_id', 'date', 'router', 'version', 'kind', 'what', 'source', 'methods'):
        if key not in report:
            raise X.SchemaError('NIGHT-FIELD: '+key)
    new = copy.deepcopy(data);rid = report['run_id']
    new['runs'][rid] = {'date': report['date'], 'router': report['router'], 'version': report['version'], 'kind': report['kind'],
                        'what': report['what'], 'source': report['source']}
    by = {m['id']: m for m in new['methods']};lines = [];done = set()
    for block in report['methods']:
        mid = block.get('id') if isinstance(block, dict) else None
        if mid not in by:
            raise X.SchemaError('NIGHT-UNKNOWN-METHOD: '+repr(mid))
        if mid in done:
            raise X.SchemaError('NIGHT-DUPLICATE-METHOD: '+mid)
        done.add(mid);m = by[mid]
        if m['status'] == 'rejected':
            raise X.SchemaError('NIGHT-REJECTED-METHOD: '+mid)
        if block.get('failed') is True:
            lines.append('%s: block failed on the router, nothing imported (%s)' % (mid, (block.get('note') or {}).get('en', 'no note')))
            continue
        arms = block.get('arms') or {}
        if not set(arms) <= set(X.ARMS):
            raise X.SchemaError('NIGHT-ARMS: '+mid)
        for arm in arms:
            want = {k: X.uci_text(v) for k, v in m['arms'][arm]['value'].items()}
            got = (arms[arm] or {}).get('uci')
            if got != want:
                raise X.SchemaError('NIGHT-ARM-SETTINGS: %s.%s measured with %r, the data file says %r' % (mid, arm, got, want))
        for d in block.get('new_metrics', []):
            if not isinstance(d, dict) or set(d) != {'id', 'unit', 'better', 'label'} or any(x['id'] == d['id'] for x in m['metrics']):
                raise X.SchemaError('NIGHT-NEW-METRIC: %s.%r' % (mid, d))
            m['metrics'].append({'id': d['id'], 'unit': d['unit'], 'better': d['better'], 'label': d['label'],
                                 'simulation': {'ours': None, 'scientific': None, 'scenario': {'en': 'not simulated', 'ru': 'не моделировалось'}, 'source': '-'},
                                 'router': None, 'agreement': 'pending'})
        metrics = {x['id']: x for x in m['metrics']};fresh = {}
        for entry in block.get('metrics', []):
            xid, arm = entry.get('id'), entry.get('arm')
            where = '%s.%s.%s' % (mid, xid, arm)
            if xid not in metrics or arm not in arms:
                raise X.SchemaError('NIGHT-METRIC: '+where+' (unknown metric, or an arm without its settings)')
            slot = fresh.setdefault(xid, {'run': rid, 'ours': None, 'scientific': None})
            if slot[arm] is not None:
                raise X.SchemaError('NIGHT-DUPLICATE: '+where)
            slot[arm] = report_measure(entry, metrics[xid], where)
        for xid, router in fresh.items():
            x = metrics[xid]
            if 'note' in block:
                router['note'] = block['note']
            old = x['router']['run'] if x['router'] else None
            if x['router'] and old != rid:
                x.setdefault('history', []).append(dict(x['router'], agreement=x['agreement']))  # preserved, never dropped
            x['router'] = router
            x['agreement'] = X.agreement(x, m['status'])
            w = winner(x, router)
            lines.append('%s.%s: %s%s%s' % (mid, xid, x['agreement'], (' · '+w) if w else '', (' (earlier run '+old+' kept in history)') if old and old != rid else ''))
    new['updated'] = report['date']
    X.validate(new, catalogue)
    return new, lines
