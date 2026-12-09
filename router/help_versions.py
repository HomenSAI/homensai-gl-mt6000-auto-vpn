"""Compact version-history index for the Help page and its search (alpha11).

Built from releases/v2.*.md (the shipped release notes are not packaged; this index is). Each entry:
[version, title, english bullet leads, russian bullet leads], newest first; at most four leads of at most 140 characters
per language. Older versions stay in CHANGELOG.md and releases/ of the project.
"""
from pathlib import Path
import json
import re

ORDER={'alpha':0,'beta':1,'rc':2}
CYR=re.compile('[А-Яа-яЁё]')


def version_key(version):
    m=re.match(r'^(\d+)\.(\d+)\.(\d+)(?:-([a-z]+)(\d+))?',version)
    if not m:return (0,0,0,9,0)
    major,minor,patch,kind,num=m.groups()
    return (int(major),int(minor),int(patch),ORDER.get(kind,9) if kind else 9,int(num or 0))


def plain(text):
    text=re.sub(r'\[([^\]]+)\]\([^)]*\)',r'\1',text)
    text=text.replace('**','').replace('`','')
    return re.sub(r'\s+',' ',text).strip()


def cut(text,limit):
    return text if len(text)<=limit else text[:limit-1].rsplit(' ',1)[0]+'…'


def lead(line):
    body=line[2:].strip()
    bold=re.match(r'\*\*(.+?)\*\*',body)
    text=plain(bold.group(1) if bold else body).rstrip(':')
    return cut(text,140)


def entry(path):
    text=path.read_text(encoding='utf8')
    version=path.stem[1:]
    head=next((l for l in text.splitlines() if l.startswith('# ')),'# '+version)
    title=plain(head[2:]).replace('HomenS.AI Auto VPN ','',1)
    en,ru=[],[]
    for line in text.splitlines():
        if not line.startswith('- '):continue
        item=lead(line)
        if len(item)<12:continue
        bucket=ru if CYR.search(item) else en
        if len(bucket)<4 and item not in bucket:bucket.append(item)
    return [version,cut(title,160),en,ru]


def versions(root):
    files=sorted(Path(root,'releases').glob('v2.*.md'),key=lambda p:version_key(p.stem[1:]),reverse=True)
    return [entry(p) for p in files]


def script(root):
    return 'var HELP_VERSIONS='+json.dumps(versions(root),ensure_ascii=False,separators=(',',':'))+';\n'


if __name__=='__main__':
    data=versions(Path(__file__).resolve().parents[1])
    print(len(data),len(json.dumps(data,ensure_ascii=False)))
