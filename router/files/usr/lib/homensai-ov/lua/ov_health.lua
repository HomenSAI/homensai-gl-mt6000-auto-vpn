-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module, stage A: tunnel health from the KERNEL counters and the clocks (pure). Python twin: py/ov_health.py
-- (the reference; read its header: monotonic handshake age T5, clock jump/NTP R4, passive liveness №1, tx without rx R1,
-- tick-delay watchdog №2, hot standby health T11, nft counters of a candidate endpoint T3, jitter №19, MTU R10).
--   M.track(h,now,wall,synced,peers,tick) -> h2,info   M.tick_end(h,now)   M.adjust(probes,info)
--   M.hsdiag_counts(text,host)  M.hsdiag_code(before,after)  M.jitter(sid,n,now,pct)  M.tunnel_mtu(wan_mtu,mtu)
local json=require('cjson')
local codes=require('ov_codes')
local S=require('ov_stops')
local M={}
-- a12-73: the stop / limit values come from ov_stops (the ONE table)
M.LATE=S.val('late_tick');M.JUMP=S.val('clock_jump');M.JUMP_MAX=S.val('clock_jump_max');M.DEAD=S.val('dead_wait')
M.TXNORX=S.val('txnorx');M.AGING=S.val('hs_aging');M.STALE=S.val('hs_stale');M.MTU_MIN=1280
local function C(key) return codes.code(key) end
-- a72d O3 (python twin: chrony_synced / wall_plausible): GL runs chrony, the sysntpd hotplug event never comes
M.PLAUSIBLE_WALL=1795478400
function M.chrony_synced(text)
  if type(text)~='string' then return nil end
  local st,lp  -- line by line, anchored at the line start like the Python twin (Nano a72d-p2 D5)
  for line in string.gmatch(text..'\n','([^\n]*)\n') do
    local a=string.match(line,'^%s*Stratum%s*:%s*([0-9]+)')
    if a and st==nil then st=a end
    local b=string.match(line,'^%s*Leap status%s*:%s*(.-)%s*$')
    if b and lp==nil then lp=b end
  end
  if st==nil or lp==nil then return nil end
  local n=tonumber(st)
  return n>=1 and n<=15 and string.lower(string.sub(lp,1,3))~='not'
end
function M.wall_plausible(wall) return type(wall)=='number' and wall>=M.PLAUSIBLE_WALL end
local function num(v) return type(v)=='number' end
local function round1(x) return math.floor(x*10+0.5)/10 end
local function keys(t) local o={};for k in pairs(t) do o[#o+1]=k end;table.sort(o);return o end

local function h_of(h)
  h=type(h)=='table' and h or {}
  local peers={}
  for tid,p in pairs(type(h.peers)=='table' and h.peers or {}) do
    if type(p)=='table' and type(p.pub)=='string' then
      local x={pub=p.pub}
      for _,k in ipairs({'hs','seen','rx','tx','txt'}) do if num(p[k]) then x[k]=p[k] end end
      peers[tid]=x
    end
  end
  return {['end']=num(h['end']) and h['end'] or nil,off=num(h.off) and h.off or nil,nopen=num(h.nopen) and h.nopen or nil,
    peers=peers}
end

function M.standby(age)
  if age==nil then return nil end
  if age>M.STALE then return 'stale' end
  if age>M.AGING then return 'aging' end
  return 'ok'
end

-- wan_reset=true: the WAN was down in the last tick - the rx/tx baselines start anew (a WAN outage is no «tx without rx»)
function M.track(h,now,wall,synced,peers,tick,wan_reset)
  tick=tick or 1.0
  h=h_of(h)
  peers=type(peers)=='table' and peers or {}
  local late=h['end']~=nil and (now-h['end']>=M.LATE or now<h['end'])
  local off=wall-now
  local jump
  if h.off~=nil and h.off-off>M.JUMP then
    jump=math.floor(h.off-off)
    h.nopen=now+math.min(jump,M.JUMP_MAX)+M.DEAD
  end
  h.off=off
  if h.nopen~=nil and now>=h.nopen then h.nopen=nil end
  local no_penalty=synced~=true or h.nopen~=nil
  local info={late=late,jump=jump,synced=synced==true,no_penalty=no_penalty,tunnels={}}
  local out={}
  for _,tid in ipairs(keys(peers)) do
    local p=peers[tid]
    if type(p)=='table' and type(p.pub)=='string' then
      local hs=(num(p.hs) and p.hs>=0) and p.hs or 0
      local rx=num(p.rx) and p.rx or nil
      local tx=num(p.tx) and p.tx or nil
      local old=h.peers[tid]
      local fresh=old==nil or old.pub~=p.pub
      local reset=fresh or late or wan_reset==true or rx==nil or tx==nil or old.rx==nil or old.tx==nil or rx<old.rx or tx<old.tx
      local seen=nil
      if not fresh then seen=old.seen end
      if not fresh and old.hs~=nil and hs~=old.hs and hs>0 then seen=now  -- CHANGED (a jump back = smaller stamp)
      elseif hs==0 then seen=nil
      elseif seen==nil and not no_penalty and wall-hs>=0 then seen=now-(wall-hs) end
      -- only transport packets (32 + 16k bytes) prove a live session; a server's own initiations (148) do not
      -- Nano 1aa6c0ee X1: a cookie reply is 64 B too - only a peer with a completed fresh handshake can be alive by rx
      local rx_grew=(not reset) and rx>old.rx and (rx-old.rx)%16==0 and hs>0 and seen~=nil and now-seen<=M.STALE
      local txt=nil
      if not reset then txt=old.txt end
      if rx_grew then txt=nil
      elseif (not reset) and tx>old.tx and txt==nil then txt=now-tick end
      local age=seen~=nil and (now-seen) or nil
      out[tid]={pub=p.pub,hs=hs,seen=seen,rx=rx,tx=tx,txt=txt}
      info.tunnels[tid]={hs_age=age~=nil and round1(age) or nil,rx_grew=rx_grew,
        txnorx=txt~=nil and round1(now-txt) or nil,standby=M.standby(age)}
    end
  end
  h.peers=out
  return h,info
end

function M.tick_end(h,now)
  h=h_of(h)
  h['end']=now
  return h
end

-- stage A (emergency path): rx before/after a failed probe -> true (grew by transport packets) | false | nil (unknown)
function M.rx_window(before,after)
  if not num(before) or not num(after) then return nil end
  return after>before  -- any growth (see py/ov_health.rx_window)
end

-- window = {tid=rx_window(..)} of the failed probes (see py/ov_health.adjust)
function M.adjust(probes,info,window)
  local out={}
  local tun=type(info)=='table' and type(info.tunnels)=='table' and info.tunnels or {}
  local win=type(window)=='table' and window or {}
  for _,tid in ipairs(keys(type(probes)=='table' and probes or {})) do
    local v=probes[tid]
    local p={}
    if type(v)=='table' then for k,x in pairs(v) do p[k]=x end else p.ok=v==true end
    local t=tun[tid] or {}
    p.hs_age=t.hs_age
    if p.ok~=true and t.rx_grew and win[tid]~=false then p.ok=true;p.passive=true
    elseif p.ok~=true and num(t.txnorx) and t.txnorx>=M.TXNORX then p.txnorx=true end
    out[tid]=p
  end
  return out
end

-- a72c B5: `nft list chain inet homensai_ov raw` as plain text (the JSON of `nft -j` is read as before)
function M.hsdiag_counts(text,host)
  if type(text)~='string' then return nil end
  if not string.find(text,'^%s*{') then
    local out,seen={c72=0,c100=0,cx=0},false
    local kmap={hv_ov_hs72='c72',hv_ov_hs100='c100',hv_ov_hsx='cx'}
    for line in string.gmatch(text..'\n','([^\n]*)\n') do
      local n,key,h=string.match(line,'counter packets (%d+) bytes %d+ comment "(hv_ov_hs%w+) ([0-9.]+)"%s*$')
      if n and kmap[key] and h==host then
        out[kmap[key]]=out[kmap[key]]+tonumber(n)
        seen=true
      end
    end
    if seen then return out end
    return nil
  end
  local ok,v=pcall(json.decode,text)
  if not ok or type(v)~='table' or type(v.nftables)~='table' then return nil end
  local out,seen={c72=0,c100=0,cx=0},false
  local kmap={hv_ov_hs72='c72',hv_ov_hs100='c100',hv_ov_hsx='cx'}
  for _,item in ipairs(v.nftables) do
    local r=type(item)=='table' and item.rule or nil
    if type(r)=='table' and type(r.comment)=='string' and type(r.expr)=='table' then
      local a,b=string.match(r.comment,'^(%S+) (%S+)$')
      if a and kmap[a] and b==host then
        for _,e in ipairs(r.expr) do
          if type(e)=='table' and type(e.counter)=='table' and num(e.counter.packets) then
            out[kmap[a]]=out[kmap[a]]+math.floor(e.counter.packets)
            seen=true
          end
        end
      end
    end
  end
  if seen then return out end
  return nil
end

function M.hsdiag_code(before,after)
  if type(after)~='table' then return nil end
  local b=type(before)=='table' and before or {c72=0,c100=0,cx=0}
  local d={}
  for _,k in ipairs({'c72','c100','cx'}) do d[k]=math.max(0,(tonumber(after[k]) or 0)-(tonumber(b[k]) or 0)) end
  if d.c100>0 then return C('OWN-HS-NOT-US') end
  if d.c72>0 then return C('OWN-HS-COOKIE') end
  if d.cx>0 then return C('OWN-HS-OTHER') end
  return C('OWN-HS-SILENT')
end

function M.jitter(sid,n,now,pct)
  if not num(pct) or pct<=0 then return 0 end
  pct=math.floor(pct)
  local s=0
  if sid~=nil then local t=tostring(sid);for i=1,#t do s=s+string.byte(t,i) end end
  return (s+7*math.floor(n)+math.floor(now))%(2*pct+1)-pct
end

local function flag(v) if v==nil then return '-' end;return v==true and '1' or '0' end

-- a12-107 probe: a text as ONE word of the trace (see py trace_word)
function M.trace_word(text,n)
  local s=type(text)=='string' and string.sub((string.gsub(text,'[^%w_%.:/=+%-]','_')),1,n or 60) or ''
  if s=='' then return '-' end
  return s
end

-- a12-107 probe: one line of the router-side probe trace of one probed tunnel (see py trace_probe)
function M.trace_probe(tid,dev,tmo,ms,targets,p,win,rx_grew)
  local out={'probe',M.trace_word(tid,31),'dev='..M.trace_word(dev,15),string.format('tmo=%d',math.floor(tmo or 0)),
    string.format('ms=%d',math.floor(ms or 0))}
  for _,t in ipairs(targets or {}) do
    local ip,rc,rtt,why=t[1],t[2],t[3],t[4]
    local x=string.format('%s=%s/%s',M.trace_word(ip,15),num(rc) and string.format('%d',math.floor(rc)) or '-',
      num(rtt) and string.format('%.1f',rtt) or '-')
    if why then x=x..'/'..M.trace_word(why) end
    out[#out+1]=x
  end
  p=type(p)=='table' and p or {}
  out[#out+1]='ok='..flag(p.ok==true)
  out[#out+1]='passive='..flag(p.passive==true)
  out[#out+1]='txnorx='..flag(p.txnorx==true)
  local w,g=nil,nil  -- (never `x and v or nil`: false would turn into nil)
  if type(win)=='boolean' then w=win end
  if type(rx_grew)=='boolean' then g=rx_grew end
  out[#out+1]='win='..flag(w)
  out[#out+1]='rxg='..flag(g)
  out[#out+1]='hs='..(num(p.hs_age) and string.format('%.1f',p.hs_age) or '-')
  return table.concat(out,' ')
end

function M.tunnel_mtu(wan_mtu,mtu)
  if not num(wan_mtu) or wan_mtu<M.MTU_MIN+80 then return mtu end
  return math.max(M.MTU_MIN,math.min(mtu,math.floor(wan_mtu)-80))
end

-- a12-110 (analogs research 107, idea 1): the QUALITY of a probed tunnel with separate fail / recover thresholds (see py quality)
M.QDEF={q_fail_loss=40,q_fail_rtt=1000,q_rec_loss=10,q_rec_rtt=500,q_min=10,q_switch=0,q_hold=60,window=20}
local QKEYS={'q_fail_loss','q_fail_rtt','q_rec_loss','q_rec_rtt','q_min','q_switch','q_hold','window'}
local function qcfg(cfg)
  local c={}
  for _,k in ipairs(QKEYS) do
    local v=type(cfg)=='table' and cfg[k] or nil
    if num(v) and v>=0 then c[k]=math.floor(v) else c[k]=M.QDEF[k] end
  end
  c.window=math.max(1,c.window)
  c.q_rec_loss=math.min(c.q_rec_loss,math.max(0,c.q_fail_loss-1))  -- the gap is kept whatever the settings say (see py)
  c.q_rec_rtt=math.min(c.q_rec_rtt,math.max(0,c.q_fail_rtt-1))
  return c
end
local function qrec(r,sid)
  if type(r)=='table' and r.s==sid and type(r.ring)=='string' and type(r.rt)=='table' then
    local rt,good={},true
    for i,x in ipairs(r.rt) do if num(x) then rt[i]=math.floor(x) else good=false end end
    if good then return {s=sid,ring=r.ring,rt=rt,bad=num(r.bad) and r.bad or nil,sig=r.sig==true} end
  end
  return {s=sid,ring='',rt={},bad=nil,sig=false}
end
local function tail(list,n)
  local o={}
  for i=math.max(1,#list-n+1),#list do o[#o+1]=list[i] end
  return o
end
function M.quality(q,tid,sid,ok,rtt,now,cfg,dead,carrier)
  local c=qcfg(cfg)
  local q2={}
  if type(q)=='table' then for k,v in pairs(q) do if type(k)=='string' then q2[k]=v end end end
  local r=qrec(q2[tid],sid)
  local out={ev=nil,loss=nil,rtt=nil,n=0,force=false}
  if dead==true then
    q2[tid]=qrec(nil,sid)
    return q2,out
  end
  r.ring=string.sub(r.ring..(ok==true and '1' or '0'),-c.window)
  if ok==true and num(rtt) and rtt>=0 then
    local rt=r.rt
    rt[#rt+1]=math.floor(rtt+0.5)
    r.rt=tail(rt,c.window)
  end
  local n=#r.ring
  local _,zeros=string.gsub(r.ring,'0','')
  local loss=math.floor(zeros*100/n)
  local avg=nil
  if #r.rt>0 then
    local sum=0
    for _,x in ipairs(r.rt) do sum=sum+x end
    avg=math.floor(sum/#r.rt)
  end
  out.loss,out.rtt,out.n=loss,avg,n
  if n>=math.max(1,c.q_min) then
    if r.bad==nil and (loss>=c.q_fail_loss or (avg~=nil and avg>=c.q_fail_rtt)) then
      r.bad,r.sig,out.ev=now,false,'degraded'
    elseif r.bad~=nil and loss<=c.q_rec_loss and (avg==nil or avg<=c.q_rec_rtt) then
      r.bad,r.sig,out.ev=nil,false,'recovered'
    end
  end
  if r.bad~=nil and c.q_switch==1 and carrier==true and not r.sig and ok==true and now-r.bad>=c.q_hold then
    r.sig=true
    out.force=true
  end
  q2[tid]=r
  return q2,out
end
M.Q_SITE=30  -- a13-145 (owner 20.12, see py)
M.SITE_RETRY=60  -- Codex 145 H2 (see py)
M.SITE_TRIES=3
local function fin(v) return type(v)=='number' and v==v and v~=math.huge and v~=-math.huge end
function M.site_due(memo,tid,carrier,ok,noyes,now)  -- a13-145 (see py)
  local m={}
  if type(memo)=='table' then
    for k,v in pairs(memo) do
      if type(k)=='string' and type(v)=='table' and #v==3 and fin(v[1]) and fin(v[2]) and fin(v[3]) then m[k]={v[1],v[2],math.floor(v[3])} end
    end
  end
  if not (fin(noyes) and noyes>=0 and fin(now)) then return m,false end
  if carrier~=true or ok~=true or noyes<M.Q_SITE then return m,false end
  local start=now-noyes
  local r=m[tid]
  if r~=nil and (math.abs(r[1]-start)<1.0 or (r[1]<=now and start<=r[2] and r[2]<=now)) then  -- a13-153 (see py)
    if r[3]>=M.SITE_TRIES or now-r[2]<M.SITE_RETRY then return m,false end
    m[tid]={r[1],now,r[3]+1}
    return m,true
  end
  m[tid]={start,now,1}
  return m,true
end
function M.site_uncount(memo,tid)  -- a13-145 (Codex 145 r2 H2, see py)
  local m={}
  if type(memo)=='table' then for k,v in pairs(memo) do m[k]=v end end
  local r=m[tid]
  if type(r)=='table' and #r==3 and fin(r[3]) then m[tid]={r[1],r[2],math.max(0,math.floor(r[3])-1)} end
  return m
end
M.AGAIN_MAX=30
M.AGAIN_TRIES=5
M.SPENT_GAP=300
local function sp_fit(sp) return type(sp)=='table' and #sp==2 and type(sp[1])=='number' and type(sp[2])=='number' end
function M.spent_ok(sp,now)  -- a13-158 (see py)
  if not sp_fit(sp) then return true end
  local d=now-sp[1]
  return not (d>=0 and d<M.SPENT_GAP*2^math.min(3,math.max(0,math.floor(sp[2])-1)))
end
function M.spent_note(sp,now)
  local row=sp_fit(sp) and now-sp[1]>=0 and now-sp[1]<3600
  return {now,row and math.floor(sp[2])+1 or 1}
end
function M.signal_unused(hf,tid)  -- a13-151 (see py)
  if type(hf.sig)=='table' and #hf.sig>0 then
    local s={}
    for i=1,#hf.sig-1 do s[i]=hf.sig[i] end
    hf.sig=s
  end
  hf.qs=M.site_uncount(hf.qs,tid)
end
function M.signal_back(hf,tid,sid,now)  -- a13-151 (see py)
  local back={}
  for _,x in ipairs(type(hf.back)=='table' and hf.back or {}) do if fin(x) and now-x>=0 and now-x<3600 then back[#back+1]=x end end
  if #back>=M.AGAIN_TRIES then return end
  back[#back+1]=now
  hf.back=back
  M.signal_unused(hf,tid)
  hf.again={tid,sid,now}
end
function M.site_again(hf,tid,sid,carrier,ok,ready,now)  -- a13-151 (see py)
  local a=hf.again
  if type(a)~='table' or #a~=3 or a[1]~=tid then return false end
  if a[2]~=sid or not fin(a[3]) or now-a[3]<0 or now-a[3]>M.AGAIN_MAX or carrier~=true or (ready~=false and ready~=nil) then hf.again=nil;return false end
  if ok~=true or ready~=false then return false end
  hf.again=nil
  return true
end
function M.quality_keep(q,tids)
  local o={}
  if type(q)~='table' then return o end
  local want={}
  for _,t in ipairs(tids or {}) do want[t]=true end
  for k,v in pairs(q) do if want[k] then o[k]=v end end
  return o
end

-- a12-110 (analogs research 107, idea 2): the throughput probe through a tunnel (see py tput_*)
M.TPUT_RETRY=30;M.TPUT_CONFIRM=2;M.TPUT_MIN_BYTES=16384
M.TPUT_SLOW_RC={[18]=true,[28]=true,[52]=true,[55]=true,[56]=true}  -- critic -110 H-1: 6/7/35/60 = «unknown», never «slow» (see py)
M.TPUT_DNS_RC=6
M.TDEF={tput_rate=64,tput_every=900,tput_bytes=262144,tput_timeout=15}
local TKEYS={'tput_rate','tput_every','tput_bytes','tput_timeout'}
local function tcfg(cfg)
  local c={}
  for _,k in ipairs(TKEYS) do
    local v=type(cfg)=='table' and cfg[k] or nil
    if num(v) and v>=0 then c[k]=math.floor(v) else c[k]=M.TDEF[k] end
  end
  return c
end
M._tcfg=tcfg
local function ipv4_lit(h)  -- a dotted IPv4 without leading zeros, every part <= 255 (see py _IPV4)
  local p={string.match(h,'^(%d+)%.(%d+)%.(%d+)%.(%d+)$')}
  if #p~=4 then return false end
  for _,x in ipairs(p) do
    if #x>3 or (#x>1 and string.sub(x,1,1)=='0') or tonumber(x)>255 then return false end
  end
  return true
end
function M.tput_target(url)  -- critic -110 H-1 (see py): -> host, port, literal | nil
  if type(url)~='string' or #url>270 then return nil end
  local host,rest=string.match(url,'^https://([%w%.%-]+)(.*)$')
  if host==nil or #host<1 or #host>100 then return nil end
  local port=443
  local pp,path=string.match(rest,'^:(%d+)(.*)$')
  if pp~=nil then
    if #pp>5 then return nil end
    port=tonumber(pp)
    rest=path
  elseif string.sub(rest,1,1)==':' then return nil end
  if rest~='' and (#rest>151 or not string.match(rest,'^/[%w%._~/%?=&%%%-]*$')) then return nil end
  if port<1 or port>65535 then return nil end
  return host,port,ipv4_lit(host)
end
function M.tput_argv(dev,url,ip,cfg)  -- critic -110 H-1 / L-1 (see py)
  local host,port,lit=M.tput_target(url)
  if host==nil or type(dev)~='string' or (not lit and type(ip)~='string') then return nil end
  local c=tcfg(cfg)
  local argv={'curl','-q','-4','-s','-o','/dev/null','--proto','=https','--max-redirs','0','--interface','if!'..dev,
    '--max-time',string.format('%d',c.tput_timeout),'--max-filesize',string.format('%d',c.tput_bytes)}
  if not lit then argv[#argv+1]='--resolve';argv[#argv+1]=string.format('%s:%d:%s',host,port,ip) end
  argv[#argv+1]='-w';argv[#argv+1]='%{http_code} %{size_download} %{time_total} %{time_starttransfer}'
  argv[#argv+1]=url
  return argv
end
local function ms_of(x) return math.floor(tonumber(x)*1000+0.5) end
function M.tput_parse(text)
  if type(text)~='string' then return nil end
  local t=string.match(text,'^%s*(.-)%s*$')
  local h,b,tt,st,rc=string.match(t,'^(%d%d%d) (%d+)%.?%d* (%d+%.?%d*) (%d+%.?%d*)%s*rc=(%d+)$')
  if h then return {rc=tonumber(rc),http=tonumber(h),bytes=tonumber(b),ms=ms_of(tt),st=ms_of(st)} end
  local r=string.match(t,'rc=(%d+)$')
  if r then return {rc=tonumber(r)} end
  return nil
end
function M.tput_judge(res,cfg,rx)
  local c=tcfg(cfg)
  local lim=c.tput_rate
  if type(res)~='table' or not num(res.rc) then return {v='unknown',why='none'} end
  local rc=math.floor(res.rc)
  if res.bytes==nil then return {v='unknown',why=string.format('rc%d',rc)} end
  local b,ms,st=math.floor(res.bytes),math.floor(res.ms),math.floor(res.st)
  local rate,why
  if rc==0 then
    local h=math.floor(res.http)
    if h<200 or h>299 then return {v='unknown',why=string.format('http%d',h)} end
    if b<M.TPUT_MIN_BYTES then return {v='unknown',why='small'} end
    rate=math.floor(math.floor(b*1000/math.max(50,ms-st))/1024)
    if rate>=lim then return {v='ok',rate=rate,why='rate'} end
    why='rate'
  elseif M.TPUT_SLOW_RC[rc] then
    rate=math.floor(math.floor(b*1000/math.max(50,ms))/1024)
    if rate>=lim then return {v='unknown',rate=rate,why=string.format('rc%d',rc)} end
    why=string.format('rc%d',rc)
  else
    return {v='unknown',why=string.format('rc%d',rc)}
  end
  if num(rx) and rx>=lim*1024*math.max(1,math.floor(ms/1000)) then return {v='busy',rate=rate,why=why} end
  return {v='slow',rate=rate,why=why}
end
function M.tput_due(tp,now,cfg,cands)
  local c=tcfg(cfg)
  tp=type(tp)=='table' and tp or {}
  if c.tput_rate<=0 or tp.run~=nil or type(cands)~='table' or #cands==0 then return nil end
  local cf=tp.conf
  if type(cf)=='table' and #cf>=3 then
    for _,x in ipairs(cands) do
      if x[1]==cf[1] and x[2]==cf[2] then
        if num(cf[3]) and now-cf[3]>=M.TPUT_RETRY then return x end
        return nil
      end
    end
  end
  local last=tp.last
  if num(last) and now-last>=0 and now-last<math.max(60,c.tput_every) then return nil end
  if type(tp.rr)=='string' then
    for _,x in ipairs(cands) do if x[1]>tp.rr then return x end end
  end
  return cands[1]
end
function M.tput_after(tp,cand,verdict,now)
  local t2={}
  if type(tp)=='table' then for k,v in pairs(tp) do t2[k]=v end end
  t2.run=nil
  local v=type(verdict)=='table' and verdict.v or nil
  local cf=(type(t2.conf)=='table' and #t2.conf>=3) and t2.conf or nil
  if v~='slow' then t2.conf=nil;return t2,false end
  local n=1
  if cf~=nil and cf[1]==cand[1] and cf[2]==cand[2] then n=(num(cf[4]) and math.floor(cf[4]) or 1)+1 end
  if n>=M.TPUT_CONFIRM then t2.conf=nil;return t2,true end
  t2.conf={cand[1],cand[2],now,n}
  return t2,false
end
-- a12-110: the hourly budget of the quality / throughput failure signals (see py signal_take)
function M.signal_take(sig,now,limit)
  local s={}
  for _,x in ipairs(type(sig)=='table' and sig or {}) do if num(x) and now-x>=0 and now-x<3600 then s[#s+1]=x end end
  if not num(limit) or #s>=math.floor(limit) then return s,false end
  s[#s+1]=now
  return s,true
end

return M
