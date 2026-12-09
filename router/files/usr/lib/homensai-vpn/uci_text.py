# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""One option of /etc/config/homensai_vpn read from the file text, without a process (code review 10.11.2026 No 7).

Python twin of lua/uci_text.lua (shared cases: router/tests/uci_text_cases.json). UCI writes `option name 'value'`,
but a hand-edited file may hold `"value"` or a bare word; all three mean the same value. Only the section named
`main` counts (and lines before the first `config`, the form some callers pass); an option of another section is
not ours. When an option repeats, the last one wins, as in uci. Boolean words follow uci: 0/no/off/false/disabled
and 1/yes/on/true/enabled (any letter case); anything else is neither.
"""
import re

FALSE=('0','no','off','false','disabled')
TRUE=('1','yes','on','true','enabled')
MAX_TEXT=262144
_CONFIG=re.compile(r'[ \t]*config[ \t]+([^ \t]+)(.*)')
_OPTION=re.compile(r'[ \t]*option[ \t]+([A-Za-z0-9_]+)[ \t]+(.*)')
_VALUE=re.compile(r'''(?:'([^']*)'|"([^"]*)"|([^ \t'"#]+))[ \t]*(?:#.*)?''')


def value_of(rest):
    """One value token ('quoted', "quoted" or bare) followed only by blanks or a # comment -> the value, or None."""
    match=_VALUE.fullmatch(rest)
    return next(g for g in match.groups() if g is not None) if match else None


def option(text,name,section='main'):
    """The value of `option <name>` in the section named `section` (or before any section), None when absent."""
    if not isinstance(text,str) or len(text)>MAX_TEXT or not isinstance(name,str):return None
    inside=True;value=None
    for line in text.replace('\r','').split('\n'):
        head=_CONFIG.fullmatch(line)
        if head:
            rest=head.group(2);label=None
            if rest[:1] in (' ','\t'):
                after=rest.lstrip(' \t')
                if after and not after.startswith('#'):label=value_of(after)
            inside=label==section;continue
        if not inside:continue
        match=_OPTION.fullmatch(line)
        if match and match.group(1)==name:
            found=value_of(match.group(2))
            if found is not None:value=found
    return value


def off(text,name,section='main'):
    """True when the option is set to a uci 'false' word (0, no, off, false, disabled)."""
    value=option(text,name,section)
    return value is not None and value.lower() in FALSE


def on(text,name,section='main'):
    """True when the option is set to a uci 'true' word (1, yes, on, true, enabled)."""
    value=option(text,name,section)
    return value is not None and value.lower() in TRUE
