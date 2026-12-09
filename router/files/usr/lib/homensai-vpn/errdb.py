# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""errdb.py: the pinned error database on the router (a12-32, owner decision 15.11.2026, «как в Rent, вшить»).

Reads the compact table the package carries (errdb_build.py at build time, from vendor/errors checked against
errors.lock) and answers lookup(former code) -> (database code, numeric code) or None. Product codes are not renamed:
journals, the formal model and the Lua/Python parity keep the former codes; the table only maps them. Lua twin:
lua/errdb.lua (same file, same rules). The full text of a code: SITE + database code, and offline record() (the whole
database file errdb-full.txt of the package, one line per record).

a12-111 (owner 01.12.2026: «на сайте она не загружается сразу в память системы, а лежит файлом и к ней обращаются по мере
работы»): nothing keeps the table in memory. Every answer is ONE pass over the file that keeps only the lines of the asked code
(_record); the last CACHE answers are remembered (a bounded dict, cleared when full). parse()/table() stay for the tests and
the tools (a full parse, never called by the daemon paths)."""
TABLE='/www/luci-static/resources/homensai-vpn/errdb.txt'
FULL='/www/luci-static/resources/homensai-vpn/errdb-full.txt'
SITE='https://homensai.github.io/ERROR-DATABASE/errors/'
CACHE=64
BUFFER=65536  # the read buffer of one pass (freed when the file is closed)
FULL_LANGS=('ru','en','uk','de')
FULL_FIELDS=('code','number','status','level','aliases','by','since','status_since')+tuple(
    '%s_%s'%(k,lang) for k in ('title','cause','action') for lang in FULL_LANGS)+('reason_ru','reason_en')
_hits={}
_cache={}


def parse(text):
    """The whole table as dicts (tests and tools only; the lookups below never build it)."""
    exact={};family=[];titles={};sup={}
    ns=prefix=''
    for line in text.splitlines():
        kind,_,rest=line.partition(' ')
        if kind=='n':
            ns,prefix=rest.split(' ')[:2]
        elif kind=='a':
            area,number,entries=(rest.split(' ',2)+[''])[:3]
            for i,entry in enumerate(entries.split('|') if entries else [],1):
                found=('%s-%s-%03d'%(ns,area,i),'%s-%s-%03d'%(prefix,number,i))
                for alias in filter(None,entry.split(',')):
                    if alias.endswith('*'):family.append((alias[:-1],found))
                    else:exact[alias]=found
        elif kind=='t':
            code,_,both=rest.partition(' ')
            ru,_,en=both.partition('|')
            titles[code]={'ru':ru,'en':en}
        elif kind=='s':  # a12-70: 's <former code> <former code of the replacement> <RU reason>|<EN reason>'
            code,by,both=(rest.split(' ',2)+['',''])[:3]
            ru,_,en=both.partition('|')
            if code and by:sup[code]={'by':by,'reason':{'ru':ru,'en':en}}
    family.sort(key=lambda item:-len(item[0]))
    return {'exact':exact,'family':family,'titles':titles,'sup':sup}


def table(path=None):
    """The whole parsed table (tests and tools only, kept per path)."""
    path=path or TABLE
    if path not in _cache:
        try:
            with open(path,encoding='utf-8') as handle:_cache[path]=parse(handle.read())
        except (OSError,ValueError):
            return {'exact':{},'family':[],'titles':{},'sup':{}}
    return _cache[path]


def _remember(key,value):
    if len(_hits)>=CACHE:_hits.clear()
    _hits[key]=value
    return value


def _record(code,path=None):
    """{'found': (database code, numeric code) or None, 'title': {'ru','en'} or None, 'sup': {...} or None} of one former code:
    one pass over the table, the same rules as parse() (an exact code wins over a family, the last exact row wins, a longer
    family over a shorter one), nothing else kept. None when the table cannot be read."""
    path=path or TABLE
    key=('t',path,code)
    if key in _hits:return _hits[key]
    exact=None;fam=None;flen=-1;title=None;sup=None;ns=prefix='';head=code+' '
    try:
        with open(path,encoding='utf-8',buffering=BUFFER) as handle:
            for line in handle:
                line=line.rstrip('\n')
                kind=line[:2]
                if kind=='n ':
                    ns,prefix=line[2:].split(' ')[:2]
                elif kind=='a ':
                    area,number,entries=(line[2:].split(' ',2)+[''])[:3]
                    if not entries:continue
                    if code[-1]!='*' and code in entries:  # exact: the code between delimiters (' ' start, '|' entry, ',' alias); the last one wins
                        at=entries.find(code)
                        while at>=0:
                            end=at+len(code)
                            if (at==0 or entries[at-1] in '|,') and (end==len(entries) or entries[end] in '|,'):
                                i=entries.count('|',0,at)+1
                                exact=('%s-%s-%03d'%(ns,area,i),'%s-%s-%03d'%(prefix,number,i))
                            at=entries.find(code,at+1)
                    star=entries.find('*')
                    while star>=0:  # families 'X-*': the longest prefix of the code wins
                        start=max(entries.rfind('|',0,star),entries.rfind(',',0,star))+1
                        stem=entries[start:star]
                        if (star+1==len(entries) or entries[star+1] in '|,') and len(stem)>flen and code.startswith(stem):
                            i=entries.count('|',0,start)+1
                            flen=len(stem);fam=('%s-%s-%03d'%(ns,area,i),'%s-%s-%03d'%(prefix,number,i))
                        star=entries.find('*',star+1)
                elif kind=='t ' and line.startswith(head,2):
                    ru,_,en=line[2+len(head):].partition('|')
                    title={'ru':ru,'en':en}
                elif kind=='s ' and line.startswith(head,2):
                    by,_,both=line[2+len(head):].partition(' ')
                    ru,_,en=both.partition('|')
                    if by:sup={'by':by,'reason':{'ru':ru,'en':en}}
    except (OSError,ValueError):
        return None
    return _remember(key,{'found':exact or fam,'title':title,'sup':sup})


def available(path=None):
    """True when the table is on the router and maps at least one code (stops at the first 'a' row with entries; nothing parsed)."""
    try:
        with open(path or TABLE,encoding='utf-8') as handle:
            for line in handle:
                parts=line.rstrip('\n').split(' ',3)
                if parts[0]=='a' and len(parts)==4 and parts[3].strip('|,'):return True
    except (OSError,ValueError):
        return False
    return False


def unescape(text):
    """A text field of errdb-full.txt: '\\n' = a line break, '\\\\' = a backslash, decoded in ONE pass left to right (Nano a12-111 D1:
    two replace() calls broke a backslash followed by 'n'). Twins: lua/errdb.lua unescape, ui/errdb_search.js edbUnesc."""
    out=[];i=0;n=len(text)
    while i<n:
        c=text[i]
        if c=='\\' and i+1<n:
            out.append('\n' if text[i+1]=='n' else text[i+1]);i+=2
        else:
            out.append(c);i+=1
    return ''.join(out)


def _db_shape(code):
    """A database code VPN-AREA-NNN or a numeric code NNN-NNN-NNN (never a former code: no alias has these shapes, test_errdb_search)."""
    p=code.split('-')
    if len(p)!=3:return False
    if p[0]=='VPN':return p[1].isalpha() and p[1].isupper() and len(p[2])==3 and p[2].isdigit()
    return all(len(x)==3 and x.isdigit() for x in p)


def lookup(code,path=None):
    """(database code, numeric code) of a former product code, or None (unknown code or no table)."""
    if not isinstance(code,str) or not code:return None
    rec=_record(code,path)
    return rec['found'] if rec else None


def superseded(code,path=None):
    """a12-70 (owner 22.11.2026): None for a valid code; for a SUPERSEDED code (wrong meaning found by research, never deleted)
    {'by': former code of the replacement, 'by_db': (database code, numeric code) of the replacement or None,
    'reason': {'ru':..,'en':..}}. Old journals / Telegram with the code still resolve through lookup(). Lua twin: errdb.superseded."""
    if not isinstance(code,str) or not code:return None
    rec=_record(code,path)
    row=rec and rec['sup']
    if not row:return None
    return {'by':row['by'],'by_db':lookup(row['by'],path),'reason':dict(row['reason'])}


def title(code,lang,path=None,full=None):
    """Short title of a code in the message language ('ru', else EN), '' when none is known. The 't' row of the table first (the
    Telegram subset and every VPN-OWN code: the pass over the small table); a12-111 errdb-final (owner rule 18.11: every Telegram
    notice = code + numeric code + plain decoding): ANY other code the table maps (a family member too) takes the title of its
    database record from errdb-full.txt (record(): one more pass, only for such a code, cached like every answer).
    Lua twin: errdb.title."""
    if not isinstance(code,str) or not code:return ''
    rec=_record(code,path)
    row=rec and rec['title']
    if row:return row.get('ru' if lang=='ru' else 'en','')
    if not rec or not rec['found']:return ''
    whole=record(code,path,full)
    if not whole:return ''
    # the ASCII whitespace only, like the Lua twin ('%s' of the C locale; Nano efA2 D4: str.split() also splits Unicode spaces)
    text=str(whole.get('title_ru' if lang=='ru' else 'title_en') or '')
    for ch in '\t\n\r\f\v':text=text.replace(ch,' ')
    return ' '.join(x for x in text.split(' ') if x)


def record(code,path=None,full=None):
    """a12-111: the whole database record of a code - a database code (VPN-OWN-150), a numeric code (005-015-150) or a former product
    code (WAN-001, a family member) - read from the line of the package file errdb-full.txt (one pass, nothing kept but the last CACHE
    answers): {field: text} of errdb_build.FULL_FIELDS plus 'url' (the public page), or None. UK/DE fall back to EN when empty.
    Lua twin: errdb.record."""
    if not isinstance(code,str) or not code:return None
    full=full or FULL
    key=('r',full,path or TABLE,code)
    if key in _hits:return _hits[key]
    want=code
    if not _db_shape(code):
        found=lookup(code,path)
        if not found:return _remember(key,None)
        want=found[0]
    out=None
    try:
        with open(full,encoding='utf-8',buffering=BUFFER) as handle:
            numeric=not want.startswith('VPN-')
            for line in handle:
                # only the line of the asked record is split: '<code>\t<number>\t...'
                if not line.startswith('VPN-'):continue
                tab=line.find('\t')
                if (line[tab+1:tab+2+len(want)]!=want+'\t') if numeric else (line[:tab]!=want):continue
                parts=line.rstrip('\n').split('\t')
                if parts[0]!=want and parts[1]!=want:continue
                if len(parts)!=len(FULL_FIELDS):break
                out={k:unescape(v) for k,v in zip(FULL_FIELDS,parts)}
                for k in ('title','cause','action'):
                    for lang in ('uk','de'):
                        if not out[k+'_'+lang]:out[k+'_'+lang]=out[k+'_en']
                out['url']=SITE+out['code']
                break
    except (OSError,ValueError):
        return None
    return _remember(key,out)


def code_line(code,lang,path=None,full=None):
    """a12-54 (owner 18.11.2026): the line of a Telegram message for a code: 'VPN-PAIR-147 (005-001-147) PAIR-OUTSIDE-CHANGE-HELD — text'
    (database code, numeric code, the former product code, the short title in the message language: title(), since a12-111 for every
    code of the database); without a title (no database file) 'VPN-PAIR-147 (005-001-147) PAIR-OUTSIDE-CHANGE-HELD'; a code the table
    does not know is returned as is. Never raises. Lua twin: errdb.code_line."""
    try:
        found=lookup(code,path)
        if not found:return code
        head='%s (%s) %s'%(found[0],found[1],code)
        sup=superseded(code,path)
        if sup:  # a12-97 E-27 (owner rule 22.11): a superseded code is shown as invalid with its replacement, never with its old title
            by=sup['by']+(' (%s, %s)'%sup['by_db'] if sup['by_db'] else '')
            text=('код недействителен, заменён на %s' if lang=='ru' else 'the code is invalid, replaced by %s')%by
        else:
            text=title(code,lang,path,full)
        return '%s — %s'%(head,text) if text else head
    except Exception:
        return code if isinstance(code,str) else ''


def label(code,lang,path=None,full=None):
    """Former name of the report line helper: the owner's format (code_line) since a12-54."""
    return code_line(code,lang,path,full)
