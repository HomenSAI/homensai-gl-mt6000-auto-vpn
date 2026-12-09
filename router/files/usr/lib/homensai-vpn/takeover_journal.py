"""HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE

a12-41 TAKEOVER JOURNAL (owner task "takeover-gap", 16.11.2026): after a power cut the LAN sees HTTPS/DNS gaps of 1.5-5 s at ~145-170 s,
20-40 s before Auto confirms (~190 s), while Auto takes the channel over from the boot carry. This journal records, with millisecond
timestamps on BOTH clocks (m = CLOCK_MONOTONIC, w = wall clock), every router change of the takeover path, and runs a 100 ms sampler of
the routing state ONLY inside the takeover window. Observation-grade: nothing here decides anything, nothing raises, RAM only.

Gate (default OFF, zero behaviour change and nothing written when off): the flag file /tmp/homensai-vpn-takeover.on (RAM, lost at a
reboot) or /etc/homensai-vpn/takeover-debug (flash, kept over a power cut; this code never writes it). The file content 'full' makes the
sampler write EVERY 100 ms tick, otherwise only the ticks where the state changed (the export still carries the tick count and the
largest gap between ticks). The router agent sets the flag with `touch`, no reinstall.

Files (RAM, DIR): events.jsonl (one JSON object per line: m, w, k kind, p pid, d detail), samples.jsonl (m, w, s state), window.json
(start/end of the takeover window), sampler.json (ticks, first/last, max gap), sampler.pid. Bounds: EVENTS_MAX_BYTES, SAMPLES_MAX_BYTES,
LINE_MAX, a window of at most WINDOW_MAX_MS and MAX_TICKS ticks. Window: opens once per boot at the first takeover step (Auto start
STARTING, journal APPLYING, own-carry hand-off), ends WINDOW_AFTER_COMMIT s after the journal phase COMMITTED.
Export: `python3 takeover_journal.py export [FILE]` prints (or writes) ONE JSON of the boot. Lua twin: lua/takeover_journal.lua (same
constants, file formats and export shape; the Lua monotonic clock has the 10 ms resolution of /proc/uptime)."""
import json
import os
import re
import subprocess
import sys
import time

DIR='/tmp/homensai-vpn-takeover'
FLAG_RAM='/tmp/homensai-vpn-takeover.on'
FLAG_FLASH='/etc/homensai-vpn/takeover-debug'
EVENTS='events.jsonl'
SAMPLES='samples.jsonl'
WINDOW='window.json'
WINDOW_LOCK='window.d'
SAMPLER='sampler.json'
SAMPLER_PID='sampler.pid'
DROPPED='events.drop'
EVENTS_MAX_BYTES=262144
SAMPLES_MAX_BYTES=262144
LINE_MAX=640
DETAIL_MAX=200
DROP_MAX=4096
TICK_MS=100
WINDOW_AFTER_COMMIT=30
WINDOW_MAX_MS=300000
MAX_TICKS=3000
FLAG_CACHE_MS=1000
VERSION=1
TABLE='5100'
_LINKS=re.compile(r'(wg|ovpn|tun|tap|wgclient|ovpnclient)[A-Za-z0-9_.\-]*')
_VERB=('add','del','delete','replace','flush','change','set','append','insert','prepend','save','restore')
_SECRET=('private-key','preshared-key','psk','password','auth-user-pass')


def _clean(text,limit=DETAIL_MAX):
    """Printable ASCII only (the same rule in the Lua twin), cut to limit."""
    return ''.join(chr(b) if 32<=b<127 else '?' for b in str(text).encode('utf8','replace')[:limit])  # bytes, as the Lua twin


def relevant(argv):
    """Short kind of a command that CHANGES the router in the takeover path, else None (reads, probes and logger are not journaled)."""
    if not isinstance(argv,(list,tuple)) or not argv:return None
    name=os.path.basename(str(argv[0]))
    args=[str(a) for a in argv[1:]]
    if name=='ip':
        words=[a for a in args if not a.startswith('-')]
        return 'ip' if any(w in _VERB for w in words[:4]) and words[:1] and words[0] in ('rule','route','link','addr','address','neigh','tunnel') else None
    if name in ('iptables','ip6tables'):
        return None if any(a in ('-S','-L','-C','-nL','-n','--list','--check','--list-rules') for a in args) else 'ipt'
    if name in ('iptables-restore','ip6tables-restore','ipset'):return 'ipt'
    if name=='nft':
        return 'nft' if any(a in ('-f','delete','add','flush','insert','replace','create','destroy') for a in args) else None
    if name in ('killall','pkill','kill'):return 'kill' if any('dnsmasq' in a for a in args) or any(a.startswith('-HUP') or a=='-1' for a in args) else None
    if name=='conntrack':return 'conntrack' if any(a in ('-D','-F','--delete','--flush') for a in args) else None
    if name in ('ifup','ifdown'):return 'ifup'
    if name=='ubus':
        text=' '.join(args)
        return 'ubus' if 'network.interface' in text and any(w in text.split() for w in ('up','down','remove','add_device','notify_proto')) else None
    if name in ('rtp2.sh','fw3','setup_instance'):return 'script'
    if name=='dnsmasq':return 'dnsmasq'
    if name=='wg':return 'wg' if args[:1] and args[0] in ('set','setconf','addconf','syncconf') else None
    if name.startswith(('S','K')) and '/etc/rc.d/' in str(argv[0]):return 'initd'
    if str(argv[0]).startswith('/etc/init.d/'):return 'initd' if args[:1] and args[0] in ('start','stop','restart','reload','enable','disable') else None
    if name in ('sh','ash','bash'):
        text=' '.join(args)
        return 'sh' if re.search(r'\b(dnsmasq|ip -4 (rule|route)|iptables|nft |conntrack)\b',text) else None
    return None


def argv_text(argv):
    """The command line for the log: key material after private-key / preshared-key and friends is never kept."""
    out=[];hide=False
    for a in argv:
        a=str(a)
        if hide:out.append('<hidden>');hide=False;continue
        out.append(a)
        if a.lstrip('-') in _SECRET:hide=True
    return _clean(' '.join(out))


def _enc(value):
    return json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=True)


def checksum(text):
    """Small 32-bit rolling checksum shared with the Lua twin (h = h*31 + byte mod 2^32)."""
    h=0
    for b in str(text).encode('ascii','replace'):h=(h*31+b)&0xFFFFFFFF
    return h


def _read(path,limit=65536):
    try:
        with open(path,'rb') as stream:return stream.read(limit).decode('utf8','replace')
    except OSError:return ''


class Journal:
    """Injectable for tests: directory, clocks, flag paths, a spawn callable for the sampler and the readers of the sampler."""
    def __init__(self,directory=None,mono=None,wall=None,flags=None,spawn=None,runtime='python',pid=None):
        self.dir=directory or DIR
        self.mono=mono or time.monotonic
        self.wall=wall or time.time
        self.flags=list(flags) if flags is not None else [FLAG_RAM,FLAG_FLASH]
        self.spawn=spawn
        self.runtime=runtime
        self.pid=os.getpid() if pid is None else pid
        self._flag_at=None;self._flag=None

    # clocks and gate
    def now(self):
        """(m, w) in integer milliseconds."""
        return int(self.mono()*1000),int(self.wall()*1000)

    def mode(self):
        """None (off), 'on' or 'full'. Cached FLAG_CACHE_MS, never raises."""
        m=int(self.mono()*1000)
        if self._flag_at is not None and 0<=m-self._flag_at<FLAG_CACHE_MS:return self._flag
        value=None
        for path in self.flags:
            try:
                if os.path.isfile(path) and not os.path.islink(path):
                    value='full' if _read(path,16).strip()=='full' else (value or 'on')
                    if value=='full':break
            except OSError:pass
        self._flag_at=m;self._flag=value
        return value

    def enabled(self):return self.mode() is not None

    def t0(self):
        """The start stamp (m, w) for cmd(), or None when the journal is off (so a disabled run pays one cached flag check)."""
        return self.now() if self.enabled() else None

    # files
    def _path(self,name):return os.path.join(self.dir,name)

    def _prepare(self):
        try:
            os.makedirs(self.dir,mode=0o700,exist_ok=True);return True
        except OSError:return False

    def _append(self,name,line,limit):
        """One O_APPEND write of a whole line; False (and one byte in DROPPED) once the file is at its bound."""
        if not self._prepare():return False
        path=self._path(name)
        try:
            size=os.path.getsize(path)
        except OSError:size=0
        if size+len(line)>limit:
            try:
                if os.path.getsize(self._path(DROPPED))<DROP_MAX:
                    with open(self._path(DROPPED),'a') as stream:stream.write(name[0])
            except OSError:
                try:
                    with open(self._path(DROPPED),'a') as stream:stream.write(name[0])
                except OSError:pass
            return False
        try:
            fd=os.open(path,os.O_WRONLY|os.O_APPEND|os.O_CREAT,0o600)
            try:os.write(fd,line.encode('ascii'))
            finally:os.close(fd)
            return True
        except OSError:return False

    def _atomic(self,name,text):
        if not self._prepare():return False
        path=self._path(name)
        try:
            with open(path+'.tmp','w') as stream:stream.write(text)
            os.replace(path+'.tmp',path)
            return True
        except OSError:return False

    # events
    def event(self,kind,detail=None,stamp=None):
        """One event line. stamp = (m, w) of the START of what happened (t0()), default now. True when written."""
        try:
            if not self.enabled():return False
            m,w=stamp if stamp is not None else self.now()
            d={}
            for key,value in (detail or {}).items():
                d[str(key)]=value if type(value) is int else _clean(value)
            line=_enc({'d':d,'k':_clean(kind,32),'m':m,'p':self.pid,'w':w})+'\n'
            if len(line)>LINE_MAX:
                d={'cut':1,'a':_clean(d.get('a',''),120)} if 'a' in d else {'cut':1}
                line=_enc({'d':d,'k':_clean(kind,32),'m':m,'p':self.pid,'w':w})+'\n'
            return self._append(EVENTS,line,EVENTS_MAX_BYTES)
        except Exception:return False  # noqa: BLE001

    def cmd(self,argv,rc,stamp=None):
        """A finished command of the takeover path (relevant() decides), stamp = t0() taken before it ran."""
        try:
            if stamp is None or not self.enabled():return False
            tag=relevant(argv)
            if tag is None:return False
            end=self.now()
            return self.event('cmd',{'a':argv_text(argv),'c':tag,'ms':max(0,end[0]-stamp[0]),'rc':rc if type(rc) is int else str(rc)},stamp)
        except Exception:return False  # noqa: BLE001

    def run(self,argv,**kw):
        """subprocess.run with a journal line; identical result and exceptions as subprocess.run (zero extra work when the gate is off)."""
        stamp=self.t0()
        if stamp is None:return subprocess.run(argv,**kw)
        try:done=subprocess.run(argv,**kw)
        except subprocess.TimeoutExpired:
            self.cmd(argv,'timeout',stamp);raise
        except BaseException:
            self.cmd(argv,'error',stamp);raise
        self.cmd(argv,done.returncode,stamp)
        return done

    def phase(self,name,detail=None):
        """A journal phase write; APPLYING opens the window, COMMITTED schedules its end."""
        try:
            if not self.enabled():return False
            d={'phase':name};d.update(detail or {})
            self.event('phase',d)
            if name=='APPLYING':self.window_start('APPLYING')
            elif name=='COMMITTED':self.window_commit()
            return True
        except Exception:return False  # noqa: BLE001

    # window and sampler
    def window(self):
        """The window record {s_m, s_w, r, e_m} or None. e_m: monotonic ms the sampler stops at (None while uncommitted)."""
        try:
            data=json.loads(_read(self._path(WINDOW)))
            return data if isinstance(data,dict) else None
        except ValueError:return None

    def window_start(self,reason):
        """Once per boot: records the start and starts the bounded sampler. True when THIS call opened the window."""
        try:
            if not self.enabled():return False
            if not self._prepare():return False
            try:os.mkdir(self._path(WINDOW_LOCK),0o700)
            except OSError:
                self.event('window-again',{'r':reason});return False
            m,w=self.now()
            self._atomic(WINDOW,_enc({'e_m':None,'r':_clean(reason,64),'s_m':m,'s_w':w}))
            self.event('window-start',{'r':reason})
            self.start_sampler()
            return True
        except Exception:return False  # noqa: BLE001

    def window_commit(self):
        """COMMITTED seen: the sampler runs WINDOW_AFTER_COMMIT s longer. True when the end was set."""
        try:
            if not self.enabled():return False
            win=self.window()
            if win is None or win.get('e_m') is not None:return False
            m,w=self.now()
            win['e_m']=m+WINDOW_AFTER_COMMIT*1000;win['c_m']=m;win['c_w']=w
            self._atomic(WINDOW,_enc(win))
            self.event('window-commit',{'end_in_s':WINDOW_AFTER_COMMIT})
            return True
        except Exception:return False  # noqa: BLE001

    def sampler_alive(self):
        text=_read(self._path(SAMPLER_PID),32).strip()
        if not text.isdigit():return False
        return os.path.exists('/proc/%s'%text) if os.path.isdir('/proc/self') else False

    def start_sampler(self):
        """One detached background sampler (never twice). spawn(argv) is injected by the tests."""
        if self.sampler_alive():return False
        argv=[sys.executable or '/usr/bin/python3',os.path.abspath(__file__),'sample']
        if self.spawn is not None:
            self.spawn(argv);return True
        try:
            subprocess.Popen(argv,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True,close_fds=True)
            return True
        except OSError:return False

    def sample_state(self,x=None):
        """The routing state of one tick (compact). x(argv) -> text is injectable; the default runs the real commands."""
        x=x or _shell
        state={}
        route=_read('/proc/net/route',16384).split('\n')[1:]
        best=None
        for row in route:
            col=row.split()
            if len(col)>=7 and col[1]=='00000000':
                try:key=(int(col[6]),col[0],col[2])
                except ValueError:continue
                if best is None or key<best:best=key
        state['def']='%s:%s:%d'%(best[1],best[2],best[0]) if best else ''
        rules=x(['ip','-4','rule','show'])
        state['rules']='%d:%d'%(len([r for r in rules.split('\n') if r]),checksum(rules))
        t5100=x(['ip','-4','route','show','table',TABLE])
        state['t5100']=_clean(' | '.join(r.strip() for r in t5100.split('\n') if r.strip()),120)
        mangle=x(['iptables-save','-t','mangle'])
        marks=[r for r in mangle.split('\n') if 'MARK' in r]
        state['mark']='%d:%d'%(len(marks),checksum('\n'.join(marks)))
        state['dns']=_dnsmasq_pids()
        state['links']=_links()
        return state

    def sample_loop(self,x=None,sleep=None,state_fn=None):
        """The sampler body: ticks every TICK_MS until the window ends or a bound is hit. Returns the sampler record."""
        sleep=sleep or time.sleep
        state_fn=state_fn or (lambda:self.sample_state(x))
        self._atomic(SAMPLER_PID,str(self.pid))
        ticks=0;first=None;last=None;max_gap=0;prev=None;written=0;why='window'
        start=self.now()[0]
        while True:
            mode=self.mode()
            m,w=self.now()
            if mode is None:why='flag-off';break
            win=self.window()
            if win is not None and win.get('e_m') is not None and m>=win['e_m']:why='window';break
            if m-start>WINDOW_MAX_MS:why='max-window';break
            if ticks>=MAX_TICKS:why='max-ticks';break
            try:state=state_fn()
            except Exception:state={'err':1}  # noqa: BLE001
            if last is not None:max_gap=max(max_gap,m-last)
            if first is None:first=m
            last=m;ticks+=1
            if mode=='full' or state!=prev:
                if self._append(SAMPLES,_enc({'m':m,'s':state,'w':w})+'\n',SAMPLES_MAX_BYTES):written+=1
                elif os.path.exists(self._path(DROPPED)) and not self._room(SAMPLES,SAMPLES_MAX_BYTES):why='max-bytes';break
            prev=state
            if ticks%50==0:self._sampler_meta(ticks,first,last,max_gap,written,'running')
            spent=self.now()[0]-m
            sleep(max(0,TICK_MS-spent)/1000.0)
        rec=self._sampler_meta(ticks,first,last,max_gap,written,why)
        try:os.unlink(self._path(SAMPLER_PID))
        except OSError:pass
        return rec

    def _room(self,name,limit):
        try:return os.path.getsize(self._path(name))<limit-LINE_MAX
        except OSError:return True

    def _sampler_meta(self,ticks,first,last,max_gap,written,why):
        rec={'first_m':first,'last_m':last,'max_gap_ms':max_gap,'stop':why,'tick_ms':TICK_MS,'ticks':ticks,'written':written}
        self._atomic(SAMPLER,_enc(rec))
        return rec

    # export
    def export(self):
        """ONE JSON text of the boot: meta, window, sampler, events and samples (oldest first, whole lines only)."""
        def lines(name):
            return [l for l in _read(self._path(name),EVENTS_MAX_BYTES+SAMPLES_MAX_BYTES).split('\n') if l.startswith('{') and l.endswith('}')]
        def raw(name):
            text=_read(self._path(name),4096).strip()
            return text if text.startswith('{') and text.endswith('}') else 'null'
        m,w=self.now()
        boot=_read('/proc/sys/kernel/random/boot_id',64).strip()
        up=_read('/proc/uptime',64).split()
        events=lines(EVENTS);samples=lines(SAMPLES)
        events.sort(key=_stamp);samples.sort(key=_stamp)
        drops=_read(self._path(DROPPED),DROP_MAX)
        head=_enc({'boot_id':_clean(boot,64),'exported_m':m,'exported_w':w,'mode':self.mode() or 'off','runtime':self.runtime,
                   'uptime_s':float(up[0]) if up else None,'v':VERSION})
        return ('{"events":[%s],"events_truncated":%s,"head":%s,"samples":[%s],"samples_truncated":%s,"sampler":%s,"window":%s}'
                %(','.join(events),'true' if 'e' in drops else 'false',head,','.join(samples),'true' if 's' in drops else 'false',
                  raw(SAMPLER),raw(WINDOW)))


def _stamp(line):
    mo=re.search(r'"m":(\d+)',line)
    return int(mo.group(1)) if mo else 0


def _shell(argv):
    try:
        done=subprocess.run(argv,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=2)
        return done.stdout.decode('utf8','replace')
    except (OSError,subprocess.SubprocessError):return ''


def _dnsmasq_pids():
    out=[]
    try:names=os.listdir('/proc')
    except OSError:return ''
    for name in names:
        if name.isdigit() and _read('/proc/%s/comm'%name,32).strip()=='dnsmasq':out.append(int(name))
    return ','.join(str(p) for p in sorted(out))


def _links():
    out=[]
    try:names=sorted(os.listdir('/sys/class/net'))
    except OSError:return ''
    for name in names:
        if _LINKS.fullmatch(name):
            try:flags=int(_read('/sys/class/net/%s/flags'%name,16).strip() or '0',16)
            except ValueError:flags=0
            out.append('%s=%s'%(name,'u' if flags&1 else 'd'))
    return ','.join(out)


_default=None


def default():
    global _default
    if _default is None:_default=Journal()
    return _default


def t0():return default().t0()
def event(kind,detail=None,stamp=None):return default().event(kind,detail,stamp)
def cmd(argv,rc,stamp=None):return default().cmd(argv,rc,stamp)
def run(argv,**kw):return default().run(argv,**kw)
def phase(name,detail=None):return default().phase(name,detail)
def window_start(reason):return default().window_start(reason)
def window_commit():return default().window_commit()


def main(argv):
    if argv[:1]==['sample']:
        default().sample_loop();return 0
    if argv[:1]==['export']:
        text=default().export()
        if len(argv)>1:
            with open(argv[1],'w') as stream:stream.write(text+'\n')
        else:sys.stdout.write(text+'\n')
        return 0
    sys.stderr.write('usage: takeover_journal.py export [FILE] | sample\n')
    return 2


if __name__=='__main__':
    sys.exit(main(sys.argv[1:]))
