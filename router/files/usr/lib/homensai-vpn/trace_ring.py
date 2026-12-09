"""HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE

a12-33 TRACE RING (owner decision 15.11.2026 ~15:50): a per-second trace of what the monitor saw (the heartbeat pulse rtt_watch of the
Lua line once a second, the result of every probe pass in both lines) lives in a RAM ring under /tmp - two segments of SEGMENT_LINES
lines each, so about the last 10 minutes at one line per second - and goes to flash ONLY on an event: a channel switch, a channel
failure or CHANNEL-CONGESTED-ON, the start of the monitor when a ring of the run before survived (a monitor/service restart without a
reboot; a reboot clears /tmp) and the owner's Stop. One dump is at most DUMP_MAX bytes (the newest lines), at most KEEP dump files
are kept (the oldest goes first), events closer than DUMP_GAP s on the monotonic clock share one dump (the restart dump is never
held back). Every dump leaves ONE log line 'TRACE-DUMPED: <reason> <file> <bytes> B (<lines> lines)'. Observation-grade: nothing here
decides anything and nothing raises. Lua twin: lua/trace_ring.lua (same names, constants, file format and log line)."""
import json
import os
import re
import time

RAM_DIR='/tmp/homensai-vpn-trace'
FLASH_DIR='/etc/homensai-vpn/trace'
SEGMENT_LINES=300          # x 2 segments: about 10 minutes at one line per second
LINE_MAX=512
DUMP_MAX=65536
KEEP=5
DUMP_GAP=60
DETAIL_MAX=160  # a12-34: the failed channels named in the TRACE-DUMPED line (at most 3, cut here)
CODE='TRACE-DUMPED'
REASONS=('switch','failure','congested','restart','stop')
CUR='trace.cur'
PREV='trace.prev'
_NAME=re.compile(r'trace-[0-9]{8}-[0-9]{6}-[a-z]+(?:-[0-9]+)?\.log')


def _read(path):
    try:
        with open(path,'rb') as stream:return stream.read()
    except OSError:return b''


class Ring:
    """record(kind,row) once a second / per pass; event(reason) dumps; survived() at the monitor start. Lua: trace_ring.new."""
    def __init__(self,ram=None,flash=None,log=None,clock=None,wall=None):
        self.ram=ram or RAM_DIR;self.flash=flash or FLASH_DIR;self.log=log
        self.clock=clock or time.monotonic;self.wall=wall or time.time
        self.lines=None;self.dumped_at=None;self.error=None

    def _count(self):
        if self.lines is None:self.lines=_read(os.path.join(self.ram,CUR)).count(b'\n')
        return self.lines

    def record(self,kind,row):
        """One line [wall, kind, row] (compact JSON, at most LINE_MAX bytes, else dropped). True when written. Never raises."""
        try:
            line=json.dumps([int(self.wall()),str(kind),row],separators=(',',':'),sort_keys=True)+'\n'
            if len(line.encode('utf-8'))>LINE_MAX:return False
            os.makedirs(self.ram,exist_ok=True)
            if self._count()>=SEGMENT_LINES:
                os.replace(os.path.join(self.ram,CUR),os.path.join(self.ram,PREV));self.lines=0
            with open(os.path.join(self.ram,CUR),'a',encoding='utf-8') as stream:stream.write(line)
            self.lines=self._count()+1
            return True
        except Exception:return False  # noqa: BLE001

    def text(self):
        """The ring, oldest first, cut to the newest DUMP_MAX bytes at a line start. Lua: Ring:text."""
        data=_read(os.path.join(self.ram,PREV))+_read(os.path.join(self.ram,CUR))
        if len(data)>DUMP_MAX:
            data=data[-DUMP_MAX:];cut=data.find(b'\n')
            data=data[cut+1:] if cut>=0 else b''
        return data

    def event(self,reason,force=False,detail=None):
        """Dump the ring to flash for an event (REASONS). -> the file name or None (nothing to dump, held back, failed). a12-34: detail
        (the failed channels 'id code, ...') ends the log line as ' after <detail>'."""
        try:
            if reason not in REASONS:return None
            now=self.clock()
            if not force and self.dumped_at is not None and 0<=now-self.dumped_at<DUMP_GAP:return None
            data=self.text()
            if not data:return None
            os.makedirs(self.flash,exist_ok=True)
            base='trace-%s-%s'%(time.strftime('%Y%m%d-%H%M%S',time.gmtime(int(self.wall()))),reason)
            name=base+'.log';n=1
            while os.path.exists(os.path.join(self.flash,name)):
                n+=1;name='%s-%d.log'%(base,n)
            path=os.path.join(self.flash,name);tmp=path+'.tmp'
            with open(tmp,'wb') as stream:
                stream.write(data);stream.flush();os.fsync(stream.fileno())
            os.replace(tmp,path)
            self.dumped_at=now
            self._rotate()
            tail=' after %s'%detail[:DETAIL_MAX] if isinstance(detail,str) and detail else ''
            if self.log:self.log('%s: %s %s %d B (%d lines)%s'%(CODE,reason,name,len(data),data.count(b'\n'),tail))
            return name
        except Exception:return None  # noqa: BLE001

    def _rotate(self):
        names=sorted(n for n in os.listdir(self.flash) if _NAME.fullmatch(n))
        for old in names[:max(0,len(names)-KEEP)]:
            try:os.remove(os.path.join(self.flash,old))
            except OSError:pass

    def survived(self):
        """At the monitor start: a ring of the run before (no reboot in between) goes to flash once ('restart')."""
        if self.text():return self.event('restart',True)
        return None


class Watch:
    """The events of one monitor seen pass by pass: the active channel changed ('switch'), a channel's check went from no code to a
    code ('failure'), the owner's Auto went from on to off ('stop'). Lua: trace_ring.watch."""
    def __init__(self):self.active=None;self.codes={};self.requested=None;self.detail=None

    def observe(self,active,codes,requested):
        """-> the list of event reasons of this pass (in REASONS order)."""
        out=[]
        if isinstance(active,str) and active and isinstance(self.active,str) and self.active and active!=self.active:out.append('switch')
        if isinstance(active,str) and active:self.active=active
        # a12-34 (install of -33, 15.11 19:24:47 and 19:25:53 UTC+1: two 'failure' dumps while Auto was off after a P4 power cut): a
        # failure counts only while the owner's Auto is on (this pass, else the last known request). Under Stop the channels are GL's,
        # a flapping one dumped up to 64 KiB to flash every DUMP_GAP s. self.detail names the failed channels for the log line.
        wanted=requested if requested in ('on','off') else self.requested
        failed=[]
        for ident,code in (codes or {}).items():
            if ident in self.codes and self.codes[ident] is None and code is not None:failed.append('%s %s'%(ident,code))
            self.codes[ident]=code
        self.detail=', '.join(sorted(failed)[:3]) if failed else None
        if failed and wanted=='on':out.append('failure')
        if self.requested=='on' and requested=='off':out.append('stop')
        if requested in ('on','off'):self.requested=requested
        return out
