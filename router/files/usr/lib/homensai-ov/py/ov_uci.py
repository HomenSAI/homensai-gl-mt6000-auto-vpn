# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module: read-only reader of `uci -q show <config>` text. Lua twin: lua/ov_uci.lua.

parse_show(text) -> (sections, bad): sections in file order, each {'.name', '.type', option: str | [str]}; bad = number of
lines that are not `config.section=type` or `config.section.option=value` of a known section (counted, never guessed).
a72c B2: on GL 4.11.0 `uci show` prints ANONYMOUS sections as `config.@type[n]` (route_policy.@rule[0], network.@device[0],
ovpnclient.@providers[0]); they are read too, under the stable id `anon_<type>_<n>` (n = the position uci printed in THIS text,
so one text gives one consistent numbering - never mix ids of two texts).
Values follow uci's own quoting: every value is in single quotes, a quote inside a value is written '\\'' and list items
are separate quoted words. A value with a line break cannot appear (uci show prints one line per option).
a12-107: parse_file(text) -> (sections, bad) reads the uci FILE syntax (/etc/config/<name>: `config type ['name']`, `option key 'value'`,
`list key 'value'`) into the same shape - the daemon reads GL's network / firewall files every tick without a process (ov_main.nets_read);
an anonymous section gets anon_<type>_<n> like parse_show, a `list` option is always a list."""
import re

NAME = re.compile(r'[A-Za-z0-9_]{1,64}\Z')
ANON = re.compile(r'@([A-Za-z0-9_]{1,40})\[([0-9]{1,6})\]\Z')


def section_id(token):
    """The section token of a `uci show` key -> its id: a plain name as it is, `@type[n]` -> `anon_<type>_<n>`, else None."""
    if NAME.match(token):
        return token
    m = ANON.match(token)
    return 'anon_%s_%d' % (m.group(1), int(m.group(2))) if m else None


def _words(raw):
    """uci show value text -> list of words (quotes removed, \\' -> ')."""
    out, cur, inq, had, i = [], '', False, False, 0
    while i < len(raw):
        ch = raw[i]
        if inq:
            if ch == "'":
                inq = False
            else:
                cur += ch
        elif ch == "'":
            inq, had = True, True
        elif ch == '\\' and i + 1 < len(raw):
            i += 1
            cur += raw[i]
            had = True
        elif ch == ' ':
            if had or cur:
                out.append(cur)
            cur, had = '', False
        else:
            cur += ch
        i += 1
    if had or cur:
        out.append(cur)
    return out


def parse_show(text):
    sections, index, bad = [], {}, 0
    if not isinstance(text, str):
        return sections, 1
    for line in text.split('\n'):
        if line.endswith('\r'):
            line = line[:-1]
        if line == '':
            continue
        eq = line.find('=')
        if eq <= 0:
            bad += 1
            continue
        key, raw = line[:eq], line[eq + 1:]
        parts = key.split('.')
        sid = section_id(parts[1]) if len(parts) in (2, 3) else None
        if len(parts) == 2 and sid is not None:
            words = _words(raw)
            if len(words) != 1 or not NAME.match(words[0]):
                bad += 1
                continue
            sec = {'.name': sid, '.type': words[0]}
            if sid in index:
                bad += 1
                continue
            index[sid] = sec
            sections.append(sec)
        elif len(parts) == 3 and sid in index and NAME.match(parts[2]) and not parts[2].startswith('.'):
            words = _words(raw)
            index[sid][parts[2]] = words[0] if len(words) == 1 else words
        else:
            bad += 1
    return sections, bad


def _tokens(line):
    """a12-107: one line of a uci file -> its words (quotes ' and " removed, \\x outside single quotes = x, # starts a comment) or None
    (an open quote: a line uci itself refuses)."""
    out, cur, q, had, i = [], '', None, False, 0
    while i < len(line):
        ch = line[i]
        if q is not None:
            if ch == q:
                q = None
            elif ch == '\\' and q == '"' and i + 1 < len(line):
                i += 1
                cur += line[i]
            else:
                cur += ch
        elif ch in ('"', "'"):
            q, had = ch, True
        elif ch == '\\' and i + 1 < len(line):
            i += 1
            cur += line[i]
            had = True
        elif ch in (' ', '\t'):
            if had or cur:
                out.append(cur)
            cur, had = '', False
        elif ch == '#' and not had and not cur:
            break
        else:
            cur += ch
        i += 1
    if q is not None:
        return None
    if had or cur:
        out.append(cur)
    return out


def parse_file(text):
    """a12-107: the uci file text -> (sections, bad) in parse_show's shape (bad = lines that are not config / option / list of a section)."""
    sections, counts, bad, sec = [], {}, 0, None
    if not isinstance(text, str):
        return sections, 1
    for line in text.split('\n'):
        w = _tokens(line[:-1] if line.endswith('\r') else line)
        if w is None:
            bad += 1
            continue
        if not w:
            continue
        if w[0] == 'config' and len(w) in (2, 3) and NAME.match(w[1]):
            n = counts.get(w[1], 0)
            counts[w[1]] = n + 1
            sid = ('anon_%s_%d' % (w[1], n)) if len(w) == 2 else (w[2] if NAME.match(w[2]) else None)
            sec = {'.name': sid, '.type': w[1]} if sid is not None else None
            if sec is None:
                bad += 1
            else:
                sections.append(sec)
        elif w[0] in ('option', 'list') and len(w) == 3 and sec is not None and NAME.match(w[1]):
            if w[0] == 'option':
                sec[w[1]] = w[2]
            else:
                v = sec.get(w[1])
                sec[w[1]] = (v if isinstance(v, list) else ([v] if isinstance(v, str) else [])) + [w[2]]
        else:
            bad += 1
    return sections, bad


def one(v):
    """First value or None (a list option read as a scalar gives its first item)."""
    if isinstance(v, list):
        v = v[0] if v else None
    return v if isinstance(v, str) else None


def many(v):
    if isinstance(v, str):
        return [v]
    return [x for x in v if isinstance(x, str)] if isinstance(v, list) else []


def find(sections, name):
    for s in sections:
        if s.get('.name') == name:
            return s
    return None
