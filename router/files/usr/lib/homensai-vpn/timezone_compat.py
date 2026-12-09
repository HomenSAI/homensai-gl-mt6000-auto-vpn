"""Refresh libc timezone on full and reduced OpenWrt Python builds."""
import re
import time

# a12-14 CR-04 (code review 10.11.2026): the timezone of the ROUTER (OpenWrt writes the POSIX rule of system.@system[0].timezone to
# /etc/TZ at boot) instead of a hard-coded Berlin; Berlin only when the file is missing or not a plain POSIX rule. Lua: monitor_io.router_tz
DEFAULT_TZ='CET-1CEST,M3.5.0,M10.5.0/3'
_TZ=re.compile(r'[A-Za-z0-9<>+\-:,./]{3,64}')


SYSTEM='/etc/config/system'
TZDATA='/usr/lib/lua/luci/sys/zoneinfo/tzdata.lua'
_ZONE=re.compile(r'[A-Za-z0-9/_+\-]{1,64}')
_OPTION=re.compile(r"""\s*option\s+(zoneinfo|timezone)\s+(?:'([^']*)'|"([^"]*)"|([^'"\s]\S*))\s*$""")


def _plain(value):
    return isinstance(value,str) and _TZ.fullmatch(value) is not None and (value[0].isalpha() or value.startswith('<'))


def _read(path,limit):
    try:
        with open(path,encoding='utf-8',errors='replace',newline='') as stream:return stream.read(limit)
    except (OSError,UnicodeError,ValueError):return None


def system_options(path=SYSTEM):
    """zoneinfo and timezone of the first `config system` section of /etc/config/system ({} on any doubt). Never raises."""
    text=_read(path,65536);found={};inside=None
    for line in (text or '').split('\n'):
        line=line[:-1] if line.endswith('\r') else line
        head=line.strip()
        if re.match(r'config\s',head):
            if inside:break
            inside=head.split()[1:2]==['system']
            continue
        match=_OPTION.match(line) if inside else None
        if match:found.setdefault(match.group(1),next(v for v in match.groups()[1:] if v is not None))
    return found


def zone_rule(zone,path=TZDATA):
    """The POSIX rule of a zone name from LuCI tzdata.lua (`{ 'Europe/Berlin', 'CET-1CEST,...' },`), or None."""
    if not isinstance(zone,str) or not _ZONE.fullmatch(zone):return None
    key="{ '%s', '"%zone
    for line in (_read(path,262144) or '').split('\n'):
        at=line.find(key)
        if at>=0:
            rule=line[at+len(key):].split("'",1)[0]
            return rule if _plain(rule) else None
    return None


def router_tz(path='/etc/TZ',system=SYSTEM,tzdata=TZDATA):
    """The router's POSIX TZ rule, or DEFAULT_TZ. Never raises. a12-33 R4 (review 15.11): UCI system.zoneinfo (its rule from
    LuCI tzdata), then system.timezone, then /etc/TZ (path), Berlin only when none of them is a plain POSIX rule.
    Same order: monitor_io.router_tz and homensai_router_tz in /etc/init.d/homensai-vpn."""
    options=system_options(system)
    for value in (zone_rule(options.get('zoneinfo'),tzdata),options.get('timezone'),((_read(path,256) or '').strip() if path else None)):
        if _plain(value):return value
    return DEFAULT_TZ


def refresh_timezone():
    native=getattr(time,'tzset',None)
    if callable(native):
        native()
    else:
        import ctypes
        libc=ctypes.CDLL(None)
        libc.tzset.argtypes=[]
        libc.tzset.restype=None
        libc.tzset()
