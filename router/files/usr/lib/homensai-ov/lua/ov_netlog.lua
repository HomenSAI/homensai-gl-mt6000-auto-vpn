-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module, a12-111 stick week: the INTERNET-LOSS RECORDER (pure; it only observes, never decides). Python twin: py/ov_netlog.py
-- (the reference: read its header). Shared cases: tests/test_ov_netlog111.py + tests/ov_driver_netlog111.lua.
--   M.new() M.clean(x) M.step(s,now,wall,obs,cfg) M.feed(s,now,code,fields) M.cause(ep) M.tell(s,now,cap) M.day_key(wall)
--   M.lost_fields(ep,obs,now) M.back_fields(ep,tell_id) M.blip_fields(ep) M.day_fields(day,ch,d) M.view(s,obs) M.hist_clean(x)
--   M.hist_add(h,ep,kind,wall) M.hist_due(s,now) M.klog_kind(line) M.klog_take(s,kind,now) M.klog_line(line) M.syslog_win(s,eid,now,wall) M.syslog_pick(text,win)
--   M.syslog_take(s,now) M.secs(ds) M.min_s(v)
local codes=require('ov_codes')
local M={}
M.VERSION=1
M.FILE='netloss.json'
M.HIST_FILE='netloss-hist.json'
M.OPEN_S=3
M.MIN_S={3,300,10}
M.KEEP=30
M.BLIPS=50
M.STEPS_HEAD,M.STEPS_TAIL=12,12
M.STEP_TXT=100
M.OBS_GAP=30  -- rc3: s - a longer pause between two ticks of ONE daemon = not observed (a slow tick during a loss observed; see py)
M.PRE_MAX=12  -- a13-143: the PRE facts of an episode not open yet (field log 19.12 03:21: a 22.5 s WAN drop said cause=unknown wan_s=0; see py)
M.TG_WIN=3600
M.HIST_DAYS,M.HIST_MAX,M.HIST_WRITES=8,600,12
M.KLOG_WIN,M.KLOG_MAX=600,5
M.SYS_READ,M.SYS_LINES,M.SYS_HOUR,M.SYS_LEN=300,30,6,200
M.DAYS_KEEP=3
local INT_MAX=2147483647
local floor=math.floor
M.HOLD_MODES={restoring=true,hold=true}  -- stick week 2 (see py)
M.GL_MODES={off=true}

local function C(k) return codes.code(k) end
local function set(keys) local o={};for _,k in ipairs(keys) do o[C(k)]=true end;return o end

M.CLASSES={
  {'wan',{'OWN-WAN-DOWN','OWN-WAN-WAIT'}},
  {'user',{'OWN-SETTING-SAVED','OWN-EDIT-ADDED','OWN-EDIT-REMOVED','OWN-EDIT-ORDER','OWN-STORE-SAVED','OWN-LANE-ONOFF','OWN-MODE-OFF-SAVED',
           'OWN-STOP-OFF','OWN-LANE-REMOVED','OWN-ACCOUNT-REMOVED'}},
  {'auth',{'OWN-OVPN-AUTH-FAILED','OWN-OVPN-AUTH-PAUSE','OWN-OVPN-AUTH-EXCLUDED','OWN-OVPN-AUTH-ACCOUNT','OWN-OVPN-LOGIN-PACE',
           'OWN-OVPN-LOGIN-GAP','OWN-OVPN-ACCT-SESSIONS','OWN-OVPN-SESSION-GAP','OWN-PROVIDER-SESSION-LIMIT'}},
  {'provider',{'OWN-PROVIDER-FAILOVER','OWN-PROVIDER-EXHAUSTED','OWN-PROVIDER-BRIDGE','OWN-PROVIDER-RESERVE-DOWN','OWN-PROVIDER-ALL-DEAD',
               'OWN-LANE-RESERVE'}},
  {'all-dead',{'OWN-ALL-DEAD','OWN-WALK-DONE','OWN-SERVER-EXHAUSTED','OWN-OVPN-NO-CANDIDATE'}},
  {'kernel',{'OWN-NETWD-HANG'}},
  {'server',{'OWN-PROBE-FAIL','OWN-HANDSHAKE-NO-TRAFFIC','OWN-TX-NO-RX','OWN-QUALITY-FAIL','OWN-TUNNEL-SLOW','OWN-OVPN-PING-RESTART',
             'OWN-OVPN-TLS-ERROR','OWN-OVPN-PROBE-FAIL','OWN-OVPN-FATAL','OWN-OVPN-TX-NO-RX','OWN-OVPN-EXT-DEATH','OWN-LANE-DOWN'}},
  {'dns',{'OWN-DNS-FAIL','OWN-LANE-DNS-FAIL','OWN-NET-DNS'}},
  {'gl',{'OWN-GL-FAILOVER-ACTIVE','OWN-GL-RETAKEN','OWN-GL-RESTORE','OWN-RESTORE-STARTED','OWN-GL-HOLD'}},
  {'restart',{'OWN-DAEMON-CRASHLOOP','OWN-DAEMON-REARM','OWN-DAEMON-DEAD'}},
}
M.PRECEDENCE={'gl','wan','user','auth','provider','all-dead','kernel','server','dns','restart'}
M.KLOG_CLASS={link='wan',txto='kernel',oom='kernel',ct='kernel',hnat='kernel',panic='kernel'}
local CLASS_OF={}
for _,r in ipairs(M.CLASSES) do for _,k in ipairs(r[2]) do CLASS_OF[C(k)]=r[1] end end
CLASS_OF['VPN-OWN-681']='server';CLASS_OF['VPN-OWN-690']='server';CLASS_OF['VPN-OWN-692']='server'  -- + 692 the address changed; by number: the provider retired the server / changed its key (see py)
M.STEP_EXTRA={'OWN-SERVER-CHANGE','OWN-LANE-OTHER-COUNTRY','OWN-CHANNEL-SWITCH','OWN-BRIDGE','OWN-ONLINE-MOVE','OWN-TRANSITION','OWN-RECOVERED',
  'OWN-WAN-BACK','OWN-TUNNEL-RESTART','OWN-OVPN-CONNECTED','OWN-OVPN-SWITCH','OWN-OVPN-HOST-PAUSE','OWN-OVPN-HOST-TRY',
  'OWN-OVPN-PROBE','OWN-OVPN-PROBE-SKIP','OWN-OUTAGE-GUARD','OWN-RETURN-PRIMARY','OWN-RESTORED','OWN-PROVIDER-RETURN',
  'OWN-PROVIDER-RETURN-FLAP','OWN-PROVIDER-RESERVE-READY','OWN-PROVIDER-SESSION-SWAP','OWN-PROVIDER-RESTORED',
  'OWN-LANE-RESERVE-BACK','OWN-LANE-HOME','OWN-KLOG','OWN-CLOCK-JUMP','OWN-TICK-LATE','OWN-HOLD-WAIT','OWN-DNS-UP',
  'OWN-WARM-OK','OWN-WARM-FAIL','OWN-BRIDGE-INACTIVE','OWN-BRIDGE-FLAP','OWN-BRIDGE-BUDGET','OWN-SERVER-BLOCKED',
  'OWN-NET-DNS-BACK','OWN-OFFLOAD-STATE'}  -- a12-111 stick week 2
local STEPS=set(M.STEP_EXTRA)
for k in pairs(CLASS_OF) do STEPS[k]=true end
local TRY=set({'OWN-SERVER-CHANGE','OWN-LANE-OTHER-COUNTRY','OWN-OVPN-HOST-TRY'})
local OWN=set({'OWN-NET-LOST','OWN-NET-BACK','OWN-NET-DAY','OWN-NET-FOLDED','OWN-SYSLOG','OWN-BOOT-PREV','OWN-NET-BLIP'})
local WAN_SAID=C('OWN-WAN-DOWN')  -- a13-157 (see py)
M.STEP_FIELDS={'kind','channel','tunnel','server','from','to','from_server','to_server','proto','seconds','tried','phase',
  'why','reason','provider','country','live','async','again','bridge','wan','leave','n','alive','dead','refused','line'}
local STEP_FIELD={};for _,k in ipairs(M.STEP_FIELDS) do STEP_FIELD[k]=true end
M.KLOG={{'txto',{'transmit timed out','tx timeout','fe reset'}},
  {'oom',{'out of memory','oom-kill','invoked oom-killer','page allocation failure'}},
  {'panic',{'kernel panic','oops:','call trace','soft lockup','hard lockup','self-detected stall','watchdog: bug'}},
  {'ct',{'nf_conntrack: table full','nf_conntrack: expectation table full'}},
  {'hnat',{'hnat','mtk_ppe','ppe:'}},
  {'flash',{'ubifs error','ubi error','ubifs warning','squashfs error','jffs2','mmcblk0','mmc0: error','remounting filesystem read-only'}},
  {'usb',{'usb disconnect','reset high-speed usb','reset superspeed usb','over-current','usb-storage'}},
  {'link',{'link is down','link is up','link down','link up','carrier lost','nic link'}},
  {'segv',{'segfault at','unhandled page fault','killed process'}}}
M.LINK_PORTS={'eth','lan','wan','port','dsa','mt753','switch'}
M.SYS_TAGS={'netifd','kernel','udhcpc','odhcp6c','openvpn','procd','homensai','gl_','gl-','mwan3','kmwan','firewall','fw4',
  'chronyd','ntpd','sysntpd','rtp2','tunnel-switch','vpn-failover','vpn-client','wireguard','pppd','modem'}
M.SYS_FAIL={'fail','error','refused','timeout','timed out','unreachable'}
M.SECRET_NAMES={'password','passwd','pass','token','secret','private_key','private-key','privatekey','psk','preshared_key',
  'presharedkey','api_key','apikey','bearer','cookie'}
M.SECRET_EQ={key=true,auth=true,pin=true,sig=true}

local function num(v) return type(v)=='number' and v==v end
local function int(v) return type(v)=='number' and v==floor(v) and v>=-INT_MAX and v<=INT_MAX end
local function id(v)
  if type(v)~='string' or v=='' then return nil end
  return string.sub((string.gsub(v,'[^%w_.:%-]','_')),1,32)
end
local function keys(t) local o={};for k in pairs(t or {}) do if type(k)=='string' then o[#o+1]=k end end;table.sort(o);return o end
local function has(s,needle) return string.find(s,needle,1,true)~=nil end
local function any(s,list) for _,n in ipairs(list) do if has(s,n) then return true end end;return false end
local function islist(t) return type(t)=='table' and (next(t)==nil or t[1]~=nil) end
local function slice(t,a,b) local o={};for i=math.max(a,1),math.min(b,#t) do o[#o+1]=t[i] end;return o end
local function last(t,n) return slice(t,#t-n+1,#t) end
local function push(t,x) t[#t+1]=x;return t end

function M.tenths(x) return floor(x*10+0.5) end
local tenths=M.tenths

function M.secs(ds)
  if not int(ds) or ds<0 then ds=0 end
  return string.format('%d.%d',floor(ds/10),ds%10)
end
local secs=M.secs

function M.min_s(v)
  if int(v) and v>=M.MIN_S[1] and v<=M.MIN_S[2] then return v end
  return M.MIN_S[3]
end

function M.day_key(wall)
  if not num(wall) or wall<=0 then return nil end
  return os.date('!%Y-%m-%d',floor(wall))
end

function M.new()
  return {v=M.VERSION,seq=0,told=0,open={},items={},blips={},trk={},tg={},days={},day=nil,klog={},sys={},hw={}}
end

local function listof(v,pred)
  local o={}
  if not islist(v) then return o end
  for _,x in ipairs(v) do if pred(x) then o[#o+1]=x end end
  return o
end

function M.clean(x)
  local s=M.new()
  if type(x)~='table' or x.v~=M.VERSION then return s end
  for _,k in ipairs({'seq','told'}) do if int(x[k]) and x[k]>=0 then s[k]=x[k] end end
  if type(x.open)=='table' then
    for _,k in ipairs(keys(x.open)) do
      local v=x.open[k]
      if id(k)==k and type(v)=='table' and int(v.id) and num(v.u0) and type(v.from)=='table' then
        local e={};for kk,vv in pairs(v) do e[kk]=vv end
        e.ch=k
        e.steps=islist(v.steps) and v.steps or {}
        e.cz=type(v.cz)=='table' and v.cz or {}
        for _,n in ipairs({'wan_s','gap_s','tried','bridge','more'}) do if not int(v[n]) then e[n]=0 end end
        for _,n in ipairs({'mem','load','t203'}) do if not int(v[n]) then e[n]=nil end end
        s.open[k]=e
      end
    end
  end
  s.items=last(listof(x.items,function(e) return type(e)=='table' and int(e.id) end),M.KEEP)
  s.blips=last(listof(x.blips,function(e) return islist(e) and #e==3 end),M.BLIPS)
  if type(x.trk)=='table' then
    for _,k in ipairs(keys(x.trk)) do
      local v=x.trk[k]
      if id(k)==k and type(v)=='table' then s.trk[k]={ok=num(v.ok) and v.ok or nil,t=num(v.t) and v.t or nil,f=v.f==true or nil,c=(id(v.c)~=nil and id(v.c)==v.c) and v.c or nil} end
    end
  end
  for _,k in ipairs({'tg','sys','hw'}) do s[k]=listof(x[k],num) end
  if type(x.days)=='table' then
    for _,d in ipairs(keys(x.days)) do
      local v=x.days[d]
      if string.match(d,'^%d%d%d%d%-%d%d%-%d%d$') and type(v)=='table' then
        local o={}
        for _,c in ipairs(keys(v)) do
          local r=v[c]
          if id(c)==c and islist(r) and #r==5 and int(r[1]) and int(r[2]) and int(r[3]) and int(r[4]) and int(r[5]) then o[c]=r end
        end
        s.days[d]=o
      end
    end
  end
  if type(x.day)=='string' and s.days[x.day]~=nil then s.day=x.day end
  if type(x.klog)=='table' then
    for _,k in ipairs(keys(x.klog)) do if type(x.klog[k])=='table' then s.klog[k]=x.klog[k] end end
  end
  if type(x.boot_ep)=='table' and int(x.boot_ep.w0) and x.boot_ep.w0>0 then s.boot_ep=x.boot_ep end  -- review B L1 (see py)
  return s
end

local function tun(c)
  local p=nil
  if c.proto=='wg' or c.proto=='ovpn' then p=c.proto end
  return {t=id(c.carrier),s=id(c.server),p=p}
end

local function day(s,ch)
  local d=s.day and s.days[s.day] or nil
  if d==nil then return nil end
  if d[ch]==nil then d[ch]={0,0,0,0,0} end
  return d[ch]
end

local function open(s,ch,c,now,wall,obs)
  local t=s.trk[ch]
  s.seq=s.seq+1
  local u0=t.ok
  local b=type(obs.boot)=='string' and string.sub(obs.boot,1,8) or ''
  local ep={id=s.seq,ch=ch,role=c.role=='pair' and 'pair' or 'lane',u0=tenths(u0)/10,
            w0=(num(wall) and wall>0) and floor(wall-(now-u0)) or 0,from=tun(c),wan_s=0,gap_s=0,tried=0,bridge=obs.bridge and 1 or 0,
            steps={},more=0,cz={},t203=nil,mem=int(obs.mem) and obs.mem or nil,load=int(obs.load) and obs.load or nil,b=b~='' and b or nil}
  s.open[ch]=ep
  return ep
end

local function close(s,ep,now,wall,c,end_,mds)
  local ch=ep.ch
  s.open[ch]=nil
  ep.u1=tenths(now)/10
  ep.w1=(num(wall) and wall>0) and floor(wall) or 0
  ep.ds=math.max(0,tenths(now)-tenths(ep.u0))
  ep['end']=end_
  ep.to=(c~=nil and end_=='answer') and tun(c) or nil
  if ep.t203~=nil then ep.tried=math.max(ep.tried,ep.t203) end
  local d=day(s,ch)
  if end_=='answer' and ep.ds<mds*10 then
    s.blips=last(push(s.blips,{ep.w0,ep.ds,ch}),M.BLIPS)
    if d~=nil then d[5]=d[5]+1 end
    return 'blip'
  end
  ep.cause,ep.code=M.cause(ep)
  local out={};for k,v in pairs(ep) do if k~='cz' and k~='t203' then out[k]=v end end
  s.items=last(push(s.items,out),M.KEEP)
  if d~=nil then d[2]=d[2]+ep.ds;d[3]=d[3]+1;d[4]=math.max(d[4],ep.ds) end
  return 'back'
end

local step_of  -- a13-143: defined with feed (below)
function M.pending(s)  -- a13-143: a channel without an answer whose episode is not open yet (see py)
  for _,t in pairs(s.trk or {}) do if type(t)=='table' and t.f==true then return true end end
  return false
end
function M.wants(s,code)  -- a13-157: does feed() need this journal line now? (see py)
  return next(s.open)~=nil or code==WAN_SAID or M.pending(s)
end
local function pre_take(s,ep,t,tw,tg)  -- a13-143: the episode that opens now takes its PRE facts (see py _pre)
  ep.wan_s=ep.wan_s+(t.pw or 0)+tw
  ep.gap_s=ep.gap_s+(t.pg or 0)+tg
  t.pw,t.pg=nil,nil
  local w,late=s.wl,false
  if type(w)=='table' and num(w.u) and w.u>ep.u0 then late=true end  -- a13-157: the same tenth = the answer won
  for _,x in ipairs(s.pre or {}) do if x==w then late=false end end
  for _,x in ipairs(s.pre or {}) do
    if type(x)=='table' and num(x.u) then
      if late and w.u<=x.u then step_of(ep,w);late=false end
      if x.u>=ep.u0 then step_of(ep,x) end
    end
  end
  if late then step_of(ep,w) end
end

function M.step(s,now,wall,obs,cfg)
  cfg=type(cfg)=='table' and cfg or {}
  local mds=M.min_s(cfg.min_s)
  obs=type(obs)=='table' and obs or {}
  local ev={}
  local dk=M.day_key(wall)
  if dk~=nil and dk~=s.day then
    if s.day and s.days[s.day] and next(s.days[s.day])~=nil then ev[#ev+1]={'day',s.day,s.days[s.day]} end
    s.days[dk]=s.days[dk] or {}
    s.day=dk
    local ks=keys(s.days)
    for i=1,#ks-M.DAYS_KEEP do s.days[ks[i]]=nil end
  end
  local chans=(obs.mode=='on' and type(obs.chans)=='table') and obs.chans or nil
  if chans==nil then
    s.trk={}
    s.pre=nil
    if M.HOLD_MODES[obs.mode] then return ev end  -- the return / the hold: the open episodes go on (see py)
    local end_=M.GL_MODES[obs.mode] and 'gl' or 'off'
    for _,ch in ipairs(keys(s.open)) do
      local ep=s.open[ch]
      ev[#ev+1]={close(s,ep,now,wall,nil,end_,mds),ep}
    end
    s.trk={}
    return ev
  end
  for _,ch in ipairs(keys(s.open)) do
    if chans[ch]==nil then
      local ep=s.open[ch]
      ev[#ev+1]={close(s,ep,now,wall,nil,'off',mds),ep}
    end
  end
  for _,ch in ipairs(keys(chans)) do
    local c=type(chans[ch])=='table' and chans[ch] or {}
    if id(ch)==ch then
      local b=s.boot_ep
      if type(b)=='table' and b.u1==nil and c.ok==true and c.role=='pair' then b.u1,b.ch,b.to=now,ch,tun(c) end  -- review B L1 (see py)
      local t=s.trk[ch] or {}
      s.trk[ch]=t
      local dt=nil
      if num(t.t) and now>=t.t then dt=now-t.t end
      local fresh=obs.fresh==true  -- rc3: the first observation of a new daemon process (see py)
      local d=day(s,ch)
      if d~=nil and dt~=nil and not fresh then d[1]=d[1]+tenths(math.min(dt,M.OBS_GAP)) end
      local ep=s.open[ch]
      local tw,tg=0,0  -- this tick's interval: WAN-down seconds, not observed seconds
      if dt~=nil then
        if fresh or dt>M.OBS_GAP then tg=floor(dt-1) end
        if obs.wan==false and not fresh then tw=floor(math.min(dt,M.OBS_GAP)+0.5) end
      end
      if ep~=nil then
        ep.gap_s=ep.gap_s+tg
        ep.wan_s=ep.wan_s+tw
        if obs.bridge then ep.bridge=1 end
        if int(obs.mem) and (ep.mem==nil or obs.mem<ep.mem) then ep.mem=obs.mem end
        if int(obs.load) and (ep.load==nil or obs.load>ep.load) then ep.load=obs.load end
      end
      if c.ok==true then
        -- rc3: found late; rc3b: never across a carrier change (the new carrier's own start after a switch, see py)
        if ep==nil and t.f==true and num(t.ok) and now-t.ok>=M.OPEN_S and t.c~=nil and t.c==c.carrier then
          ep=open(s,ch,c,now,wall,obs)
          pre_take(s,ep,t,tw,tg)
          ev[#ev+1]={'lost',ep}
        end
        if ep~=nil then ev[#ev+1]={close(s,ep,now,wall,c,'answer',mds),ep} end
        t.ok=now
        t.f,t.pw,t.pg=nil,nil,nil
        t.c=(id(c.carrier)~=nil and id(c.carrier)==c.carrier) and c.carrier or nil
      elseif ep==nil and num(t.ok) and now-t.ok>=M.OPEN_S then
        ep=open(s,ch,c,now,wall,obs)
        pre_take(s,ep,t,tw,tg)
        ev[#ev+1]={'lost',ep}
        t.f=nil
      elseif ep==nil and num(t.ok) then
        t.f=true
        if tw~=0 then t.pw=(t.pw or 0)+tw end  -- a13-143: the PRE facts (see py)
        if tg~=0 then t.pg=(t.pg or 0)+tg end
      end
      t.t=now
    end
  end
  for _,ch in ipairs(keys(s.trk)) do if chans[ch]==nil then s.trk[ch]=nil end end
  if not M.pending(s) then s.pre=nil end
  local b=s.boot_ep
  if type(b)=='table' and num(b.u1) and ((num(wall) and wall>0) or now-b.u1>=M.BOOT_WAIT) then ev[#ev+1]={'back',M.boot_close(s,now,wall)} end
  return ev
end

M.BOOT_WAIT=900
function M.boot_open(s,prev,stop,boot)  -- review B L1: the loss of the LAN across the reboot / the power cut (see py)
  if type(prev)~='table' or not int(prev.w) or prev.w<=0 then return false end
  if stop~='clean' and stop~='none' and stop~='unknown' then stop='unknown' end
  s.boot_ep={w0=prev.w,net0=prev.net==1 and 1 or 0,stop=stop,pb=type(prev.b)=='string' and string.sub(prev.b,1,8) or '',
             b=type(boot)=='string' and string.sub(boot,1,8) or ''}
  return true
end
function M.boot_close(s,now,wall)
  local b=s.boot_ep
  s.boot_ep=nil
  s.seq=s.seq+1
  local w_ans=0
  if num(wall) and wall>0 then w_ans=floor(wall-(now-b.u1)) end
  local ds
  if b.w0>0 and w_ans>=b.w0 then ds=(w_ans-b.w0)*10 else ds=tenths(b.u1) end
  local pb=b.pb;if pb==nil or pb=='' then pb='-' end
  local bb=b.b;if bb=='' then bb=nil end
  local ep={id=s.seq,ch=b.ch,role='pair',u0=0,u1=tenths(b.u1)/10,w0=b.w0,w1=w_ans,ds=ds,['end']='answer',
            cause=b.stop=='clean' and 'reboot' or 'power',code=C('OWN-BOOT-PREV'),from={},to=b.to,wan_s=0,gap_s=floor(ds/10),tried=0,bridge=0,
            steps={{0,C('OWN-BOOT-PREV'),'stop='..b.stop..' prev_boot='..pb}},more=0,b=bb,boot=1,approx=b.net0==1 and 600 or 0}
  s.items=last(push(s.items,ep),M.KEEP)
  local d=type(ep.ch)=='string' and day(s,ep.ch) or nil
  if d~=nil then d[2]=d[2]+ds;d[3]=d[3]+1;d[4]=math.max(d[4],ds) end
  return ep
end

local function txt(fields)
  local out,n={},0
  for _,p in ipairs(fields or {}) do
    if type(p)=='table' and STEP_FIELD[p[1]] and p[2]~=nil then
      local v=p[2]
      if v==true then v='true' elseif v==false then v='false'
      elseif type(v)=='number' then if num(v) and v==floor(v) and math.abs(v)<=INT_MAX then v=string.format('%d',v) else v=nil end
      elseif type(v)~='string' then v=nil end
      if v~=nil then
        local item=p[1]..'='..string.sub((string.gsub(v,'[^%w_.:/,+%-]','_')),1,32)
        if n+#item+1>M.STEP_TXT then break end
        out[#out+1]=item
        n=n+#item+1
      end
    end
  end
  return table.concat(out,' ')
end

local function line(now,code,fields)  -- a13-143: a journal line -> the facts of one step (see py _line)
  local f={}
  for _,p in ipairs(fields or {}) do if type(p)=='table' and p[1]~=nil then f[p[1]]=p[2] end end
  local cl=CLASS_OF[code]
  if code==C('OWN-KLOG') then
    cl=M.KLOG_CLASS[f.kind]
    if f.kind=='link' and type(f.line)=='string' and string.find(string.lower(f.line),'lan%d') then cl=nil end  -- a13-157 (see py)
  end
  local x={u=tenths(now)/10,c=code,x=txt(fields),cl=cl}
  if TRY[code] and f.to==nil and f.ovpn~=true then x.try=1 end
  if code==C('OWN-TRANSITION') and int(f.tried) then x.n=f.tried end
  for _,k in ipairs({'lane','channel'}) do  -- a13-149 (self-audit A2): the line names its lane (see py)
    if type(f[k])=='string' and f[k]~='' then x.ch=f[k] end
  end
  return x
end
step_of=function(ep,x)
  if x.ch~=nil and x.ch~=ep.ch then return end  -- another channel's line (a13-149: every code, see py)
  if x.cl~=nil and ep.cz[x.cl]==nil then ep.cz[x.cl]=x.c end
  if x.try then ep.tried=ep.tried+1 end
  if int(x.n) then ep.t203=(ep.t203 or 0)+x.n end
  local st={math.max(0,tenths(x.u)-tenths(ep.u0)),x.c,x.x}
  if #ep.steps<M.STEPS_HEAD+M.STEPS_TAIL then
    ep.steps[#ep.steps+1]=st
  else
    local o=slice(ep.steps,1,M.STEPS_HEAD)
    for i=M.STEPS_HEAD+2,#ep.steps do o[#o+1]=ep.steps[i] end
    o[#o+1]=st
    ep.steps=o
    ep.more=ep.more+1
  end
end
function M.feed(s,now,code,fields)
  if OWN[code] or not STEPS[code] or not num(now) then return false end
  local x=line(now,code,fields)
  if code==WAN_SAID then s.wl=x end  -- a13-157
  if next(s.open)==nil then  -- a13-143: a PRE line while a channel is pending (see py)
    if M.pending(s) then
      local p=last(s.pre or {},M.PRE_MAX-1)
      p[#p+1]=x
      s.pre=p
    end
    return false
  end
  for _,ch in ipairs(keys(s.open)) do step_of(s.open[ch],x) end
  return true
end

function M.cause(ep)
  local cz=type(ep.cz)=='table' and ep.cz or {}
  local ds=int(ep.ds) and ep.ds or 0
  if ep['end']=='gl' then return 'gl',cz.gl end
  local short=false  -- a13-155: under a tenth of a drop of a minute or more, and another cause is known (see py)
  if ds>=600 and (ep.wan_s or 0)*100<ds then
    short=(ep.gap_s or 0)*20>=ds
    for i=3,#M.PRECEDENCE do if cz[M.PRECEDENCE[i]]~=nil then short=true;break end end
  end
  if (cz.wan~=nil and not short) or (ds>0 and (ep.wan_s or 0)*20>=ds) then return 'wan',cz.wan or C('OWN-WAN-DOWN') end
  for i=3,#M.PRECEDENCE do
    local cl=M.PRECEDENCE[i]
    if cl=='restart' and ds>0 and (ep.gap_s or 0)*20>=ds then return 'restart',cz.restart end
    if cz[cl]~=nil then return cl,cz[cl] end
  end
  return 'unknown',nil
end

function M.tell(s,now,cap)
  if not int(cap) or cap<1 then cap=6 end
  s.tg=listof(s.tg,function(u) return now-u>=0 and now-u<M.TG_WIN end)
  local ids={}
  for _,e in ipairs(s.items) do if e.id>s.told and e.role=='pair' then ids[#ids+1]=e.id end end  -- the pair only (see py)
  if #ids==0 or #s.tg>=cap then return nil end
  local lo,hi=ids[1],ids[1]
  for _,v in ipairs(ids) do lo=math.min(lo,v);hi=math.max(hi,v) end
  s.told=hi
  s.tg[#s.tg+1]=now
  return {lo,hi,#ids}
end

local function w(v) if type(v)=='string' and v~='' then return v end;return '-' end

function M.lost_fields(ep,obs,now)
  obs=type(obs)=='table' and obs or {}
  local f=ep.from or {}
  local wan='-';if obs.wan==false then wan='down' elseif obs.wan==true then wan='up' end
  return {{'channel',ep.ch},{'role',ep.role},{'id',ep.id},{'since',secs(math.max(0,tenths(now)-tenths(ep.u0)))},
          {'carrier',f.t},{'server',f.s},{'proto',f.p},{'wan',wan},{'route',obs.route},{'link',obs.link},{'bridge',w(obs.bridge)},
          {'mem',obs.mem},{'load',obs.load},{'ct',obs.ct},{'last',w(obs.last)}}
end

function M.back_fields(ep,tell_id)
  local f,t=ep.from or {},ep.to or {}
  return {{'channel',ep.ch},{'id',ep.id},{'seconds',secs(ep.ds)},{'cause',ep.cause},{'code',ep.code},{'end',ep['end']},
          {'from',f.t},{'from_server',f.s},{'to',t.t},{'to_server',t.s},{'proto',(f.p or '-')..'/'..(t.p or '-')},
          {'wan_s',ep.wan_s},{'gap_s',ep.gap_s},{'tried',ep.tried},{'bridge',ep.bridge},{'steps',#ep.steps+ep.more},
          {'mem',ep.mem},{'load',ep.load},{'tell',tell_id}}
end

function M.blip_fields(ep)
  local f=ep.from or {}
  local r={{'channel',ep.ch},{'id',ep.id},{'seconds',secs(ep.ds)},{'carrier',f.t},{'server',f.s}}
  if type(ep.cz)=='table' and ep.cz.wan~=nil then r[#r+1]={'cause','wan'} end  -- a13-157 (see py)
  return r
end

function M.day_fields(d_,ch,d)
  return {{'day',d_},{'channel',ch},{'losses',d[3]},{'lost_s',secs(d[2])},{'longest',secs(d[4])},{'blips',d[5]},
          {'observed_s',floor(d[1]/10)}}
end

function M.view(s,obs)
  local chans=(type(obs)=='table' and type(obs.chans)=='table') and obs.chans or {}
  local ok,lost={},{}
  for _,ch in ipairs(keys(chans)) do
    if id(ch)==ch then ok[ch]=(type(chans[ch])=='table' and chans[ch].ok==true) and 1 or 0 end
  end
  for _,ch in ipairs(keys(s.open)) do lost[ch]=s.open[ch].id end
  return {ok=ok,lost=lost}
end

-- the flash history ---------------------------------------------------------------------------------------------------------------------
function M.hist_clean(x)
  local rows={}
  if type(x)=='table' and x.v==M.VERSION and islist(x.e) then
    for _,r in ipairs(x.e) do
      if islist(r) and #r==5 and int(r[1]) and int(r[2]) and (r[3]=='loss' or r[3]=='blip') and type(r[4])=='string' and int(r[5]) then
        rows[#rows+1]=r
      end
    end
  end
  return {v=M.VERSION,e=last(rows,M.HIST_MAX)}
end

function M.hist_add(h,ep,kind,wall)
  h=M.hist_clean(h)
  local rows=h.e
  rows[#rows+1]={int(ep.w0) and ep.w0 or 0,ep.ds,kind,ep.ch,ep.id}
  if num(wall) and wall>0 then
    rows=listof(rows,function(r) return r[1]==0 or wall-r[1]<M.HIST_DAYS*86400 end)
  end
  h.e=last(rows,M.HIST_MAX)
  return h
end

function M.hist_due(s,now)
  s.hw=listof(s.hw,function(u) return now-u>=0 and now-u<3600 end)
  return #s.hw<M.HIST_WRITES
end

-- kernel lines, syslog -----------------------------------------------------------------------------------------------------------------
local function secret_name(low,sep)
  local i=#low
  while i>0 and string.find(string.sub(low,i,i),'^[%w_%-]$') do i=i-1 end
  local name=string.sub(low,i+1)
  for _,n in ipairs(M.SECRET_NAMES) do
    if name==n then return true end
    local tail=string.sub(name,-(#n+1))
    if #name>#n and (tail=='_'..n or tail=='-'..n) then return true end
  end
  return sep=='=' and M.SECRET_EQ[name]==true
end

local function longrun(wd)
  return (string.gsub(wd,'[%w%+/=_%-]+',function(r) if #r>=32 then return '***' end;return r end))
end

local function clean_text(t)
  local out,mask={},false
  for wd in string.gmatch(t,'[^ ]+') do
    if mask then
      out[#out+1]='***'
      mask=false
    else
      local low=string.lower(wd)
      local p=string.find(low,'[=:]')
      if p~=nil and p>1 and secret_name(string.sub(low,1,p-1),string.sub(low,p,p)) then
        if p<#wd then wd=string.sub(wd,1,p)..'***' else mask=true end
      end
      out[#out+1]=longrun(wd)
    end
  end
  return table.concat(out,' ')
end
M.clean_text=clean_text

local function printable(t) return (string.gsub(t,'[^\32-\126]',' ')) end  -- a tab / a UTF-8 byte = a word gap (see py _PRINT)

function M.klog_kind(line)
  if type(line)~='string' then return nil end
  local low=string.lower(line)
  for _,r in ipairs(M.KLOG) do
    if any(low,r[2]) then
      if r[1]=='link' and (has(low,'wlan') or not any(low,M.LINK_PORTS)) then return nil end
      return r[1]
    end
  end
  return nil
end

function M.klog_line(line)
  return string.sub(clean_text(printable(type(line)=='string' and line or '')),1,160)
end

function M.klog_take(s,kind,now)
  local k=type(s.klog[kind])=='table' and s.klog[kind] or {t={},d=0}
  k.t=listof(k.t or {},function(u) return num(u) and now-u>=0 and now-u<M.KLOG_WIN end)
  if not int(k.d) then k.d=0 end
  s.klog[kind]=k
  if #k.t>=M.KLOG_MAX then k.d=k.d+1;return nil end
  k.t[#k.t+1]=now
  local d=k.d
  k.d=0
  return d
end

local MONTHS={Jan=1,Feb=2,Mar=3,Apr=4,May=5,Jun=6,Jul=7,Aug=8,Sep=9,Oct=10,Nov=11,Dec=12}
function M.syslog_win(s,eid,now,wall)  -- a13-149 (self-audit B2): the episode's window on the clock of the log (see py)
  local ep
  if int(eid) then
    for _,e in pairs(s.open) do if e.id==eid then ep=e end end
    if ep==nil then for _,e in ipairs(s.items) do if e.id==eid then ep=e;break end end end
  end
  if ep==nil or not num(ep.u0) or not num(now) or not num(wall) or wall<=0 then return nil end
  local function at(u) return floor(wall-(now-u)) end
  return {at(ep.u0),at(num(ep.u1) and ep.u1 or now),at(0)}
end
local function stamp(line)
  local mo,d,h,mi,se,y=string.match(line,'^[A-Z][a-z][a-z] ([A-Z][a-z][a-z]) +(%d+) (%d+):(%d+):(%d+) (%d%d%d%d) ')
  if mo==nil or MONTHS[mo]==nil then return nil end
  return os.time({year=tonumber(y),month=MONTHS[mo],day=tonumber(d),hour=tonumber(h),min=tonumber(mi),sec=tonumber(se)})
end
function M.syslog_pick(text,win)  -- a13-149: + win, only the lines of the episode (see py)
  local out={}
  local lines={}
  for line in string.gmatch((text or '')..'\n','([^\n]*)\n') do lines[#lines+1]=line end
  if win~=nil then
    local keep={}
    for i=#lines,1,-1 do
      local at=stamp(lines[i])
      if at==nil or at<win[3] then keep[#keep+1]=lines[i]
      elseif at<win[1] then break
      elseif at<=win[2] then keep[#keep+1]=lines[i] end
    end
    lines={}
    for i=#keep,1,-1 do lines[#lines+1]=keep[i] end
  end
  for _,line in ipairs(lines) do
    local low=string.lower(line)
    if any(low,M.SYS_TAGS) or (has(low,'dnsmasq') and any(low,M.SYS_FAIL)) then
      local t=clean_text(printable(line))
      if t~='' then out[#out+1]=string.sub(t,1,M.SYS_LEN) end
    end
  end
  return last(out,M.SYS_LINES)
end

function M.syslog_take(s,now)
  s.sys=listof(s.sys,function(u) return now-u>=0 and now-u<3600 end)
  if #s.sys>=M.SYS_HOUR then return false end
  s.sys[#s.sys+1]=now
  return true
end

-- stick week 2 (owner 01.12): the DNS probe through the tunnel and the acceleration state (see py) -----------------------------------
M.DNS_EVERY,M.DNS_FAST,M.DNS_FAILS,M.DNS_WAIT=60,15,2,5
M.DNS_DOMAIN='example.com'
M.DNS_OK={'nxdomain',"can't find",'name:'}
M.DNS_BAD={{'timeout',{'timed out','no servers could be reached','connection refused'}},{'servfail',{'servfail'}},{'refused',{'refused'}}}
M.OFF_MODS={{'hnat',{'hnat','mtk_ppe','mtkhnat','hw_nat'}},{'sfe',{'shortcut_fe','fast_classifier'}}}

function M.dns_name(now,pid)
  local n=floor((num(now) and now or 0)*1000)%1000000000
  return string.format('hs%d-%d.%s',n,(int(pid) and pid or 0)%100000,M.DNS_DOMAIN)
end

function M.dns_parse(text)
  if type(text)~='string' or not has(text,'rc=') then return nil,nil end
  local low=string.lower(text)
  local rc=string.match(low,'.*rc=(.*)$')
  rc=rc and string.match(rc,'^%s*(.-)%s*$') or ''
  if rc=='124' or rc=='143' then return false,'timeout' end
  if rc=='127' then return nil,'tool' end
  for _,r in ipairs(M.DNS_BAD) do if any(low,r[2]) then return false,r[1] end end
  if any(low,M.DNS_OK) then return true,nil end
  return nil,'unknown'
end

function M.dns_due(s,now)
  local d=type(s.dns)=='table' and s.dns or {}
  local gap=(int(d.bad) and d.bad>0 or d.down==true) and M.DNS_FAST or M.DNS_EVERY
  return not num(d.t) or now<d.t or now-d.t>=gap
end

function M.dns_step(s,now,ok,why)
  local o=type(s.dns)=='table' and s.dns or {}
  local d={t=now,bad=int(o.bad) and o.bad or 0,since=num(o.since) and o.since or nil,down=o.down==true}
  s.dns=d
  if ok==nil then return nil end
  if ok then
    local was,since=d.down,d.since
    d.bad,d.since,d.down=0,nil,false
    if was and num(since) then return {'back',{{'seconds',secs(math.max(0,tenths(now)-tenths(since)))}}} end
    return nil
  end
  d.bad=d.bad+1
  if d.since==nil then d.since=now end
  if d.bad>=M.DNS_FAILS and not d.down then
    d.down=true
    return {'fail',{{'why',why or 'timeout'},{'since',secs(math.max(0,tenths(now)-tenths(d.since)))},{'n',d.bad}}}
  end
  return nil
end

function M.offload_view(sw,hw,modules)
  local function v(x) if x=='1' then return 1 end;return 0 end  -- not set = off, like the gate (see py)
  local out={sw=v(sw),hw=v(hw)}
  local low=type(modules)=='string' and string.lower(modules) or nil
  for _,r in ipairs(M.OFF_MODS) do
    if low==nil then out[r[1]]=-1 elseif any(low,r[2]) then out[r[1]]=1 else out[r[1]]=0 end
  end
  return out
end

function M.offload_change(s,view)
  local key=string.format('%d,%d,%d,%d',view.sw,view.hw,view.hnat,view.sfe)
  if s.off==key then return nil end
  s.off=key
  local out={}
  for _,k in ipairs({'sw','hw','hnat','sfe'}) do out[#out+1]={k,view[k]<0 and '-' or view[k]} end
  return out
end

-- integ -111: status.netloss {day, week, last {w0, ds, cause, code}} (see py status_view; nil = no netloss.json / not ours)
M.WEEK=7*86400
function M.status_view(x,h,wall,pair,limit)  -- a13-149: the ONE count of the losses (see py)
  if type(x)~='table' or x.v~=M.VERSION then return nil end
  local s=M.clean(x)
  local hist=M.hist_clean(h).e
  local rows,seen={},{}
  for _,r in ipairs(hist) do rows[#rows+1]=r;seen[r[5]]=true end
  for _,e in ipairs(s.items) do
    if int(e.id) and not seen[e.id] and int(e.ds) then rows[#rows+1]={int(e.w0) and e.w0 or 0,e.ds,'loss',e.ch,e.id} end
  end
  local there={}
  for _,r in ipairs(hist) do if r[3]=='blip' then there[r[1]..'|'..r[2]..'|'..tostring(r[4])]=true end end
  for _,b in ipairs(s.blips) do
    if int(b[1]) and int(b[2]) and not there[b[1]..'|'..b[2]..'|'..tostring(b[3])] then rows[#rows+1]={b[1],b[2],'blip',b[3],0} end
  end
  local lim=10*M.min_s(limit)  -- Codex r6 #10: by the limit the page shows (see py)
  for i,r in ipairs(rows) do rows[i]={r[1],r[2],r[2]>=lim and 'loss' or 'blip',r[4],r[5]} end
  local valid=num(wall) and wall>0
  local day,short,longest,lanes,week=0,0,0,0,0
  for _,r in ipairs(rows) do
    local mine=pair==nil or r[4]==pair
    local age=valid and r[1]>0 and wall-r[1] or nil
    if mine and r[3]=='loss' and (not valid or (age~=nil and age>=0 and age<M.WEEK)) then week=week+1 end
    if age~=nil and age>=0 and age<86400 then
      if mine then
        if r[3]=='loss' then day=day+1 else short=short+1 end
        if r[2]>longest then longest=r[2] end
      elseif r[3]=='loss' then lanes=lanes+1 end
    end
  end
  local out={min_s=M.min_s(limit),week=week}
  if valid then
    out.day=day;out.short=short;out.longest_ds=longest;out.lanes=lanes
    local old=nil
    for _,r in ipairs(hist) do if r[1]>0 and (old==nil or r[1]<old) then old=r[1] end end
    out.week_part=#hist>=M.HIST_MAX and old~=nil and wall-old<M.WEEK
  end
  local best=nil
  for _,e in ipairs(s.items) do if int(e.id) and (pair==nil or e.ch==pair) and (best==nil or e.id>best.id) then best=e end end
  if best~=nil then
    out.last={w0=int(best.w0) and best.w0 or nil,ds=int(best.ds) and best.ds or nil,cause=type(best.cause)=='string' and best.cause or nil,
      code=type(best.code)=='string' and best.code or nil}
  end
  local old=nil  -- Codex r6 #11: RAM lost it (see py)
  for _,r in ipairs(hist) do if r[3]=='loss' and (pair==nil or r[4]==pair) then old=r end end
  if old~=nil and (best==nil or old[5]>best.id) then out.last={w0=old[1]>0 and old[1] or nil,ds=old[2]} end
  return out
end
return M
