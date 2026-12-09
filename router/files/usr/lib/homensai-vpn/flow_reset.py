"""HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE.

flow_reset.py: after a verified move of the LAN traffic from one channel to the other, drop the LAN flows that are
still source-NATed to the channel left, so applications reconnect at once. Twin of lua/flow_reset.lua; the cases in
tests/flow_reset_cases.json are shared by both. The full reasoning is in the Lua module's header; in short:
GL marks TCP packets per packet (ctmark stays 0x0), so after the move an old TCP flow leaves through the new tunnel
with the OLD tunnel's NAT address and hangs until the application's timeout. One bounded command drops exactly the
masqueraded flows whose reply destination is the old tunnel's address:
    conntrack -D -f ipv4 --reply-dst <old address> --src-nat
The router's own (not NATed) flows, inbound flows and the new tunnel's flows are never matched. Routing and the
VPN-only guard are untouched. `option flow_reset '0'` turns it off; no config file -> nothing runs.
The codes (FLOW-RESET-*) are written to the system log; the FLOW-RESET- family row of the page's error table explains them.

Active TCP reset (R16, expert opt-in, OFF by default: `option flow_reset_rst '1'`): the TCP flows the delete printed go
into one kernel set whose elements expire by themselves after RST_TTL s; one rule rejects with a TCP reset only a NEW
(loose pick-up), non-SYN, non-RST packet of exactly those four-tuples, so the client gets the reset from the router at
its next retransmission instead of waiting for a far end that may stay silent. New connections (SYN, then ESTABLISHED)
are never matched. One atomic nft batch per switch; codes FLOW-RESET-RST-*; never a switch failure. Full reasoning in
the Lua twin's header.
"""
import re
import subprocess

import takeover_journal

CONFIG='/etc/config/homensai_vpn'
TIMEOUT=1
PREFIX='FLOW-RESET-'
RST_TABLE='homensai_vpn_rst'
RST_TTL=60
RST_MAX=256
RST_TIMEOUT=2
# The full codes, written literally (the FLOW-RESET- family row of router/error_rows_extra.inc.js covers them).
OFF,DONE,NONE,NO_TOOL,NO_ADDRESS,SAME_ADDRESS,TIMEOUT_CODE,FAILED=(
    'FLOW-RESET-OFF','FLOW-RESET-DONE','FLOW-RESET-NONE','FLOW-RESET-NO-TOOL','FLOW-RESET-NO-ADDRESS',
    'FLOW-RESET-SAME-ADDRESS','FLOW-RESET-TIMEOUT','FLOW-RESET-FAILED')
RST_DONE,RST_NO_TOOL,RST_TIMEOUT_CODE,RST_FAILED=(
    'FLOW-RESET-RST-DONE','FLOW-RESET-RST-NO-TOOL','FLOW-RESET-RST-TIMEOUT','FLOW-RESET-RST-FAILED')
_SP='[ \t\r\f\v]'  # Lua %s within one line (Python's \s also takes other Unicode spaces)
_NS='[^ \t\r\f\v]'
_RST_OPTION=re.compile(_SP+'*option'+_SP+'+flow_reset_rst'+_SP+'+[\'"]?([A-Za-z0-9]*)[\'"]?'+_SP+'*')
_EVENT=re.compile(_SP+r'*\[[A-Z]+\]'+_SP+'+(.*)')
_LEAD=re.compile(_SP+'*(.*)')
_TCP=re.compile('tcp'+_SP)
_TUPLE=re.compile('src=('+_NS+'+)'+_SP+'+dst=('+_NS+'+)'+_SP+'+sport=([0-9]+)'+_SP+'+dport=([0-9]+)')
_QUAD=re.compile(r'([0-9]+)\.([0-9]+)\.([0-9]+)\.([0-9]+)')  # ASCII digits, as Lua %d


def enabled(text):
    if not isinstance(text,str):return False
    import uci_text  # a12-13 CR-07: any quoting of the uci false word, main section
    return not uci_text.off(text,'flow_reset')


def ipv4(text):
    if not isinstance(text,str) or len(text)>15:return None
    match=_QUAD.fullmatch(text)
    if not match:return None
    parts=match.groups()
    if any(len(p)>1 and p[0]=='0' for p in parts):return None
    numbers=[int(p) for p in parts]
    if any(n>255 for n in numbers) or numbers[0] in (0,127) or numbers[0]>=224:return None
    return text


def address(status):
    if not isinstance(status,dict) or status.get('up') is not True:return None
    rows=status.get('ipv4-address')
    if not isinstance(rows,list):return None
    for row in rows:
        if isinstance(row,dict):
            found=ipv4(row.get('address'))
            if found:return found
    return None


def argv(old):
    return ['conntrack','-D','-f','ipv4','--reply-dst',old,'--src-nat']


def outcome(rc,out,timed_out):
    deleted=sum(1 for line in (out if isinstance(out,str) else '').split('\n') if line.strip())
    if timed_out or rc in (124,143,137):return TIMEOUT_CODE,deleted
    if rc in (126,127):return NO_TOOL,0
    if rc==0:return DONE,deleted
    if rc==1 and deleted==0:return NONE,0
    return FAILED,deleted


def rst_enabled(text):
    """The LAST `option flow_reset_rst` line decides; on only for exactly 1 (Lua: flow_reset.rst_enabled)."""
    if not isinstance(text,str):return False
    value=None
    for line in text.split('\n'):
        match=_RST_OPTION.fullmatch(line)
        if match:value=match.group(1)
    return value=='1'


def _port(text):
    if not isinstance(text,str) or not 1<=len(text)<=5 or text.startswith('0'):return None
    return text if 1<=int(text)<=65535 else None


def flows(out):
    """The original direction (src, dst, sport, dport) of every TCP entry conntrack -D printed; valid only, unique, in order."""
    found,seen=[],set()
    for line in (out if isinstance(out,str) else '').split('\n'):
        if not line:continue
        rest=(_EVENT.fullmatch(line) or _LEAD.fullmatch(line)).group(1)
        if not _TCP.match(rest):continue
        match=_TUPLE.search(rest)
        if not match:continue
        src,dst,sport,dport=match.groups()
        if ipv4(src) and ipv4(dst) and _port(sport) and _port(dport):
            key=(src,dst,sport,dport)
            if key not in seen:seen.add(key);found.append([src,dst,sport,dport])
    return found


def rst_script(found):
    """The one atomic nft batch, at most RST_MAX elements (Lua: flow_reset.rst_script)."""
    t='inet '+RST_TABLE
    lines=['add table '+t,
           'add set '+t+' stale { type ipv4_addr . ipv4_addr . inet_service . inet_service; flags timeout; timeout %ds; }'%RST_TTL,
           'add chain '+t+' forward { type filter hook forward priority -300; policy accept; }',
           'flush chain '+t+' forward',
           'flush set '+t+' stale',
           'add rule '+t+' forward ct state new tcp flags & (syn | rst) == 0 ip saddr . ip daddr . tcp sport . tcp dport @stale counter reject with tcp reset comment "homensai-owned-rst"']
    elements=[' . '.join(f) for f in found[:RST_MAX]]
    if elements:lines.append('add element '+t+' stale { '+', '.join(elements)+' }')
    return '\n'.join(lines)+'\n'


def rst_outcome(rc,timed_out):
    if timed_out or rc in (124,143,137):return RST_TIMEOUT_CODE
    if rc in (126,127):return RST_NO_TOOL
    if rc==0:return RST_DONE
    return RST_FAILED  # nft refused the batch (most likely no nft_reject_inet module): nothing changed


def run(ctx):
    """ctx: config (text|None), old_status/new_status (netifd status|None), exec(argv)->(rc,stdout,timed_out), log(line),
    rst(nft script)->(rc,timed_out) (only used with the expert opt-in). Returns code/deleted/address (+ rst/tcp/armed)."""
    result={'code':OFF,'deleted':0,'address':None}
    if not enabled(ctx.get('config')):return result
    old,new=address(ctx.get('old_status')),address(ctx.get('new_status'))
    result['address']=old
    deleted=0;out=None
    if not old or not new:code=NO_ADDRESS
    elif old==new:code=SAME_ADDRESS
    else:
        try:rc,text,timed_out=ctx['exec'](argv(old));code,deleted=outcome(rc,text,timed_out);out=text
        except Exception:code=FAILED  # never a switch failure
    result.update(code=code,deleted=deleted)
    log=ctx.get('log')
    if log:
        try:log('%s: address %s deleted %d'%(result['code'],old or 'none',deleted))
        except Exception:pass
    # the active reset: only after a delete that ran (its printed entries are the flows), only with the opt-in
    if old and new and old!=new and rst_enabled(ctx.get('config')):
        found=flows(out)
        result.update(tcp=len(found),armed=min(len(found),RST_MAX))
        rst=ctx.get('rst')
        if not callable(rst):result['rst']=RST_NO_TOOL
        else:
            try:rc,timed_out=rst(rst_script(found));result['rst']=rst_outcome(rc,timed_out)
            except Exception:result['rst']=RST_FAILED  # never a switch failure
        if result['rst']!=RST_DONE:result['armed']=0
        if log:
            try:log('%s: tcp %d armed %d ttl %d'%(result['rst'],result['tcp'],result['armed'],RST_TTL))
            except Exception:pass
    return result


REMOVE_LIST=['nft','list','table','inet',RST_TABLE]
REMOVE_DELETE=['nft','delete','table','inet',RST_TABLE]


def remove(ctx):
    """Idempotent removal of the owned reset table: 'absent' | 'removed' | 'foreign' | 'failed' (Lua: flow_reset.remove).
    ctx: exec(argv)->(rc,stdout,timed_out), log(line). A missing table or no nft is not an error; only a table carrying our
    rule comment is deleted; silent unless the delete fails (FLOW-RESET-RST-FAILED). Never raises."""
    log=ctx.get('log')
    def failed(why):
        if log:
            try:log('FLOW-RESET-RST-FAILED: the owned reset table could not be removed (%s)'%why)
            except Exception:pass
        return 'failed'
    def call(argv):
        try:rc,out,timed_out=ctx['exec'](argv)
        except Exception:return None
        return rc,out,timed_out
    listed=call(REMOVE_LIST)
    if listed is None:return failed('list')
    rc,out,timed_out=listed
    if timed_out or rc in (124,143,137):return failed('list timeout')
    if rc!=0:return 'absent'
    if 'homensai-owned-rst' not in (out if isinstance(out,str) else ''):return 'foreign'
    deleted=call(REMOVE_DELETE)
    if deleted is None or deleted[2] or deleted[0]!=0:
        again=call(REMOVE_LIST)
        # a table that vanished between list and delete is the wanted end state
        if again is not None and not again[2] and again[0] not in (0,124,143,137):return 'removed'
        return failed('delete')
    return 'removed'


def execute(args):
    """The router side of ctx.exec: stdout only, bounded by TIMEOUT (a missing tool is rc 127, as under the shell)."""
    try:
        done=takeover_journal.run(args,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=TIMEOUT)
    except subprocess.TimeoutExpired as error:
        out=error.stdout or b''
        return 124,out.decode('utf8','replace'),True
    except FileNotFoundError:
        return 127,'',False
    return done.returncode,done.stdout.decode('utf8','replace'),False


def execute_rst(script,directory):
    """The router side of ctx.rst: one `nft -f <private file>` (vendor nft cannot read '-'), bounded by RST_TIMEOUT."""
    import os
    import tempfile
    fd,path=tempfile.mkstemp(prefix='rst-',suffix='.nft',dir=str(directory))
    try:
        with os.fdopen(fd,'w',encoding='ascii') as stream:stream.write(script)
        try:
            done=takeover_journal.run(['nft','-f',path],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=RST_TIMEOUT)
        except subprocess.TimeoutExpired:return 124,True
        except FileNotFoundError:return 127,False
        return done.returncode,False
    finally:
        try:os.unlink(path)
        except OSError:pass


def read_config():
    try:
        with open(CONFIG,encoding='utf8') as stream:return stream.read()
    except (OSError,UnicodeError):return None
