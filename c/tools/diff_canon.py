#!/usr/bin/env python3
# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
# diff_canon.py: differential test of the C canonical JSON against Python (the reference of every file format).
#   python3 tools/diff_canon.py build/hv-canon-tool [cases]
# Checks: repr(float) on random/edge bit patterns, json.dumps(sort_keys, compact, ensure_ascii) of random values,
# native_switch.digest, the journal envelope, and accept/reject of malformed texts under agent.read_json rules.
import hashlib, json, math, random, struct, subprocess, sys

tool = sys.argv[1]
cases = int(sys.argv[2]) if len(sys.argv) > 2 else 20000
rnd = random.Random(20261031)

def canon(v):
    return json.dumps(v, sort_keys=True, separators=(',', ':'), ensure_ascii=True, allow_nan=False)

def read_json(text):
    """agent.read_json without the file part; ints beyond 2^53 are refused like canon.lua (documented deviation)."""
    def number(raw):
        value = float(raw)
        if value in (math.inf, -math.inf):
            raise ValueError('nonfinite')
        return value
    def pairs(items):
        row = {}
        for k, v in items:
            if k in row:
                raise ValueError('dup')
            row[k] = v
        return row
    def constant(raw):
        raise ValueError('nonfinite')
    if text.startswith('﻿'):
        raise ValueError('bom')
    value = json.loads(text, parse_int=int, parse_float=number, parse_constant=constant, object_pairs_hook=pairs)
    def walk(v, depth):
        if depth > 64:
            raise ValueError('depth')
        if isinstance(v, int) and not isinstance(v, bool) and abs(v) > 2**53:
            raise ValueError('int')
        if isinstance(v, dict):
            for x in v.values(): walk(x, depth + 1)
        if isinstance(v, list):
            for x in v: walk(x, depth + 1)
    walk(value, 0)
    return value

def rfloat():
    r = rnd.random()
    if r < 0.3:
        bits = rnd.getrandbits(64)
        return struct.unpack('<d', struct.pack('<Q', bits))[0]
    if r < 0.5:
        return rnd.uniform(-1e6, 1e6)
    if r < 0.6:
        return float(rnd.randint(-2**53, 2**53))
    if r < 0.7:
        return 2.0 ** rnd.randint(-1074, 1023) * rnd.choice([1, -1])
    if r < 0.8:
        return round(rnd.uniform(0, 2e9), rnd.randint(0, 6))
    if r < 0.9:
        return float('%.*e' % (rnd.randint(0, 16), rnd.uniform(1, 10))) * 10.0 ** rnd.randint(-30, 30)
    return rnd.choice([0.1, 0.2, 0.3, 1e16, 1e-5, 1e-4, 9999999999999998.0, 5e-324, 1.7976931348623157e308, -0.0, 0.0])

ALPHABET = ['a', 'Z', '0', ' ', '"', '\\', '/', '\n', '\t', '\x00', '\x01', '\x7f', 'é', 'ж', '€',
            '퟿', '', '￿', '\U0001f600', '\U0010ffff', '\ud800', '\udfff', '_', ':', '-']

def rstr():
    return ''.join(rnd.choice(ALPHABET) for _ in range(rnd.randint(0, 8)))

def rvalue(depth=0):
    r = rnd.random()
    if depth > 4 or r < 0.5:
        k = rnd.randint(0, 6)
        if k == 0: return None
        if k == 1: return rnd.choice([True, False])
        if k == 2: return rnd.randint(-2**53, 2**53)
        if k == 3: return rnd.randint(-1000, 1000)
        if k == 4:
            x = rfloat()
            return x if math.isfinite(x) else 1.5
        return rstr()
    if r < 0.75:
        return [rvalue(depth + 1) for _ in range(rnd.randint(0, 5))]
    return {rstr(): rvalue(depth + 1) for _ in range(rnd.randint(0, 5))}

def run(lines):
    p = subprocess.run([tool], input=('\n'.join(lines) + '\n').encode('utf-8', 'surrogatepass'),
                       stdout=subprocess.PIPE, check=True)
    return p.stdout.decode('utf-8', 'surrogatepass').split('\n')[:len(lines)]

failures = 0
kinds = {}
def fail(kind, what, got, want):
    global failures
    failures += 1
    kinds[kind] = kinds.get(kind, 0) + 1
    if failures <= 20:
        print('MISMATCH', kind, repr(what)[:200], '\n  got: ', got[:200], '\n  want:', want[:200])

# 1. repr(float)
bits = []
for _ in range(cases):
    x = rfloat()
    bits.append(struct.unpack('<Q', struct.pack('<d', x))[0])
for e in range(-1074, 1024, 7):  # powers of two and neighbours (asymmetric intervals)
    for x in (2.0 ** e, math.nextafter(2.0 ** e, 0), math.nextafter(2.0 ** e, math.inf)) if hasattr(math, 'nextafter') else (2.0 ** e,):
        bits.append(struct.unpack('<Q', struct.pack('<d', x))[0])
out = run(['F %016x' % b for b in bits])
for b, got in zip(bits, out):
    x = struct.unpack('<d', struct.pack('<Q', b))[0]
    want = repr(x) if math.isfinite(x) else 'nonfinite'
    if got != want: fail('repr', x, got, want)
print('repr: %d numbers' % len(bits))

# 2. canonical encoding of random values (C decodes Python's non-canonical text, re-encodes canonically)
# Python itself joins an escaped high+low surrogate pair into one code point, so the reference is the value as
# Python reads it back (a raw pair of surrogate code points would sort differently)
values = [json.loads(canon(rvalue())) for _ in range(cases // 4)]
texts = []
for v in values:
    t = json.dumps(v, ensure_ascii=rnd.random() < 0.5, indent=rnd.choice([None, 1]))
    try:
        t.encode('utf-8')  # a raw lone surrogate is not a UTF-8 file: Python's reader would refuse it too
    except UnicodeEncodeError:
        t = json.dumps(v, ensure_ascii=True)
    texts.append(t)
lines = ['J ' + t.replace('\n', ' ') for t in texts]
out = run(lines)
for v, t, got in zip(values, texts, out):
    want = 'OK ' + canon(v)
    if got != want: fail('encode', t, got, want)
print('encode: %d values' % len(values))

# 3. digest and journal envelope
out = run(['S ' + canon(v) for v in values[:2000]])
for v, got in zip(values, out):
    want = hashlib.sha256(canon(v).encode('ascii')).hexdigest()
    if got != want: fail('digest', v, got, want)
journals = [{'phase': 'APPLYING', 'tx': '%032x' % rnd.getrandbits(128), 'started': rnd.uniform(1.7e9, 1.8e9),
             'before': ['a', 'b'], 'after': ['b', 'a'], 'pid': None, 'trial': False, 'n': rnd.randint(0, 9)} for _ in range(500)]
out = run(['E ' + canon(j) for j in journals])
for j, got in zip(journals, out):
    c = canon(j)
    want = '{"schema":1,"data":' + c + ',"sha256":"' + hashlib.sha256(c.encode()).hexdigest() + '"}'
    if got != want: fail('envelope', j, got, want)
print('digest/envelope: %d+%d' % (min(2000, len(values)), len(journals)))

# 4. accept/reject of mutated texts (agent.read_json rules)
pieces = ['{', '}', '[', ']', ',', ':', '"', '\\', 'u', 'd800', '1', '-', '.', 'e', 'E', '+', '0', 'null', 'true',
          'NaN', 'Infinity', ' ', '\t', '1e400', '9007199254740993', '"a"', '\x01']
mutants = []
for v in values[:3000]:
    t = canon(v)
    for _ in range(2):
        i = rnd.randint(0, len(t))
        k = rnd.random()
        if k < 0.4: m = t[:i] + rnd.choice(pieces) + t[i:]
        elif k < 0.8: m = t[:i] + t[i + 1:]
        else: m = t[:i] + rnd.choice(pieces) + t[i + 1:]
        if '\n' in m or '\r' in m: continue
        mutants.append(m)
out = run(['J ' + m for m in mutants])
accepted = 0
for m, got in zip(mutants, out):
    try:
        want = 'OK ' + canon(read_json(m))
    except (ValueError, RecursionError):
        want = 'ERR'
    if got != want: fail('mutant', m, got, want)
    accepted += want != 'ERR'
print('mutants: %d (%d valid)' % (len(mutants), accepted))

print('diff_canon: %d failures %s' % (failures, kinds))
sys.exit(1 if failures else 0)
