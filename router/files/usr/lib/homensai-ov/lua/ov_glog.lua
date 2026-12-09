-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module, a12-111 glog: the STATE JOURNAL of the golden rule (pure). Python twin: py/ov_glog.py (the reference: read its header -
-- the record line, the segments, the flash wear budget, the reader). Shared cases: tests/test_ov_glog111.py + tests/ov_driver_glog111.lua.
-- The router's Lua is 5.1 with int32 integers (LNUM): a wall time in ms or a CRC above 2^31 is never given to %d / %x (stand 30.11:
-- «bad argument #2 to 'format' (integer expected, got number)»): '%.0f' and two 16-bit halves instead. CRC32 with nixio.bit in blocks of
-- 32 bytes (stand: 184 us per record of 124 bytes), else (the test image) by arithmetic only (2.5 ms per record on the router).
--   M.crc32(s) M.hex32(n) M.record(mono,wall,boot,pid,n,t,payload) M.parse(line) M.scan(text) M.complete(text) M.seg_name(i) M.seg_ok(name)
--   M.seg_num(name) M.next_seg(names) M.trim(segs,cap,keep_last) M.enc(x) M.state(core,ctl,hosts,with_q) M.state_key(st)
--   M.state_due(last_key,last_t,key,now) M.bucket(now) M.flash_plan(b,now,pend,mode,last) M.flash_spent(b,nbytes) M.saver(b)
--   M.merge(lists) M.at(recs,t) M.offsets(recs)
local P=require('ov_persist')
local okj,json=pcall(require,'cjson')
local M={}
M.VERSION=1
M.DIR='glog'
M.RAM_SEG=256*1024
M.RAM_MAX=1024*1024
M.FLASH_SEG=256*1024
M.USB_SEG=1024*1024
M.MAX_BODY=12000
M.KEYFRAME=300
M.POLL=0.05
M.USB_POLL=0.2
M.RATE=1.0
M.BURST=30
M.SAVER_BYTES=4*1024*1024
M.SAVER_GAP=10
M.HARD_BYTES=8*1024*1024
M.WRITER_STALE=30
M.FLASH_MB={1,64,16}
M.FLASH_HOURS={1,48,2}  -- owner 30.11 ~18:00: the flash copy keeps hours (see py)
M.NOSTICK_HOURS={2,72,24}
M.USB_DAYS={1,90,10}  -- a12-111 stick week (see py)
M.TRIM_EVERY=600
M.TAIL=16*1024
M.USB_MB={16,8192,1024}
M.NOTE_CODES={}
for n=530,535 do M.NOTE_CODES[string.format('VPN-OWN-%03d',n)]=true end
local TYPES={B=true,E=true,S=true,N=true}

local function num(v) return type(v)=='number' end

function M.setting(v,rng)
  if num(v) and v==math.floor(v) and v>=rng[1] and v<=rng[2] then return v end
  return rng[3]
end
function M.flash_mode(v) if v==0 or v==1 or v==2 then return v end;return 1 end
function M.on(v) if v==0 or v==false then return 0 end;return 1 end

-- CRC32 (IEEE) ------------------------------------------------------------------------------------------------------------------------
local B=nil
do
  local okn,nx=pcall(require,'nixio')
  if okn and type(nx)=='table' and type(nx.bit)=='table' then B=nx.bit end
  if B==nil then local okb,bl=pcall(require,'bit');if okb and type(bl)=='table' and bl.bxor then B=bl end end
end
M.use_bit=B~=nil
local TU={}  -- unsigned table (0..2^32-1)
do
  for i=0,255 do
    local c=i
    for _=1,8 do
      if c%2==1 then
        -- c = 0xEDB88320 xor (c >> 1), by arithmetic (built once)
        local a,b,r,p=0xEDB88320,math.floor(c/2),0,1
        for _=1,32 do if (a%2)~=(b%2) then r=r+p end;a=math.floor(a/2);b=math.floor(b/2);p=p*2 end
        c=r
      else c=math.floor(c/2) end
    end
    TU[i]=c
  end
end
local X={}
for a=0,15 do X[a]={} for b=0,15 do local r,p,x,y=0,1,a,b for _=1,4 do if (x%2)~=(y%2) then r=r+p end;x=math.floor(x/2);y=math.floor(y/2);p=p*2 end;X[a][b]=r end end
local function xor32(a,b) local r,p=0,1 for _=1,8 do r=r+X[a%16][b%16]*p;a=math.floor(a/16);b=math.floor(b/16);p=p*16 end;return r end
local function xor8(a,b) return X[a%16][b%16]+X[math.floor(a/16)][math.floor(b/16)]*16 end
local function crc_pure(s)
  local c=4294967295
  for i=1,#s do c=xor32(TU[xor8(c%256,string.byte(s,i))],math.floor(c/256)) end
  return xor32(c,4294967295)
end
local function crc_bit(s)
  local band,bxor,rsh=B.band,B.bxor,B.rshift
  local T=TU
  local c=0xFFFFFFFF
  local n,i=#s,1
  while i<=n do
    local t={string.byte(s,i,i+31)}
    for k=1,#t do c=bxor(T[band(bxor(c,t[k]),255)],rsh(c,8)) end
    i=i+32
  end
  return bxor(c,0xFFFFFFFF)%4294967296
end
function M.crc32(s) if B~=nil then return crc_bit(s) end;return crc_pure(s) end
M.crc_pure=crc_pure
function M.hex32(n) n=n%4294967296;return string.format('%04x%04x',math.floor(n/65536),n%65536) end

-- records ------------------------------------------------------------------------------------------------------------------------------
local function ms(v) if num(v) and v>=0 then return math.floor(v) end;return 0 end
function M.boot8(boot)
  local b=string.sub(string.gsub(string.lower(tostring(boot or '')),'[^0-9a-f]',''),1,8)
  if b=='' then return '0' end
  return b
end
local function payload(p) if p==nil then p='' end;return (string.gsub(tostring(p),'[\r\n]',' ')) end
function M.record(mono,wall,boot,pid,n,t,p)
  if not TYPES[t] then error('glog type '..tostring(t)) end
  local body=string.format('%.0f %.0f %s %.0f.%.0f %s ',ms(mono),ms(wall),M.boot8(boot),ms(pid),ms(n),t)..payload(p)
  if #body>M.MAX_BODY then
    body=string.sub(body,1,M.MAX_BODY)
    while #body>0 do local c=string.byte(body,#body);if c>=128 and c<192 then body=string.sub(body,1,#body-1) else break end end
    if #body>0 and string.byte(body,#body)>=192 then body=string.sub(body,1,#body-1) end
  end
  return string.format('#%04x %s %s\n',#body,body,M.hex32(M.crc32(body)))
end
function M.parse(line)
  if type(line)~='string' then return nil end
  if string.sub(line,-1)=='\n' then line=string.sub(line,1,-2) end
  local len,body,c=string.match(line,'^#([0-9a-f][0-9a-f][0-9a-f][0-9a-f]) (.*) ([0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f])$')
  if not body or tonumber(len,16)~=#body or c~=M.hex32(M.crc32(body)) then return nil end
  local mo,wa,bo,pid,n,t,p=string.match(body,'^(%d+) (%d+) ([0-9a-f]+) (%d+)%.(%d+) ([BESN]) (.*)$')
  if not mo or #bo>8 then return nil end
  return {mono=tonumber(mo),wall=tonumber(wa),boot=bo,pid=tonumber(pid),n=tonumber(n),t=t,p=p}
end
function M.complete(text)
  local last=0
  local i=0
  while true do i=string.find(text,'\n',i+1,true);if not i then break end;last=i end
  return last
end
function M.scan(text)
  local recs,bad,e,pos=({}),0,0,1
  local n=M.complete(text)
  while pos<=n do
    local j=string.find(text,'\n',pos,true)
    local r=M.parse(string.sub(text,pos,j-1))
    if r==nil then bad=bad+1 else recs[#recs+1]=r;e=j end
    pos=j+1
  end
  return {recs=recs,bad=bad,torn=#text-n,['end']=e}
end
function M.seg_name(i) return string.format('g%08d',i%100000000)..'.glog' end
function M.seg_ok(name) return type(name)=='string' and string.match(name,'^g%d%d%d%d%d%d%d%d%.glog$')~=nil end
function M.seg_num(name) if M.seg_ok(name) then return tonumber(string.sub(name,2,9)) end;return nil end
function M.next_seg(names)
  local mx=nil
  for _,n in ipairs(names or {}) do local k=M.seg_num(n);if k and (mx==nil or k>mx) then mx=k end end
  return M.seg_name(mx and mx+1 or 1)
end
function M.trim(segs,cap,keep_last)
  if keep_last==nil then keep_last=true end
  local fs={}
  for _,s in ipairs(segs or {}) do if type(s)=='table' and M.seg_ok(s[1]) and num(s[2]) then fs[#fs+1]=s end end
  table.sort(fs,function(a,b) return a[1]<b[1] end)
  local total=0
  for _,s in ipairs(fs) do total=total+s[2] end
  local out={}
  for i,s in ipairs(fs) do
    if total<=cap or (keep_last and i==#fs) then break end
    out[#out+1]=s[1]
    total=total-s[2]
  end
  return out
end

-- canonical JSON (see py enc) ----------------------------------------------------------------------------------------------------------
local function encs(s)
  return '"'..string.gsub(s,'[%z\1-\31"\\]',function(ch)
    if ch=='"' then return '\\"' elseif ch=='\\' then return '\\\\' end
    return string.format('\\u%04x',string.byte(ch))
  end)..'"'
end
local function encn(x)
  if x==math.floor(x) and math.abs(x)<2^53 then
    if x==0 then return '0' end
    return string.format('%.0f',x)
  end
  local s=string.format('%.3f',x)
  s=string.gsub(s,'0+$','');s=string.gsub(s,'%.$','')
  if s=='-0' or s=='' then return '0' end
  return s
end
local function is_list(t)
  local n=#t
  if n==0 then return false end
  local c=0
  for _ in pairs(t) do c=c+1 end
  return c==n
end
function M.enc(x)
  local tx=type(x)
  if x==nil or (okj and x==json.null) then return 'null' end
  if tx=='boolean' then return x and 'true' or 'false' end
  if tx=='number' then return encn(x) end
  if tx=='string' then return encs(x) end
  if tx=='table' then
    if is_list(x) then
      local o={}
      for i=1,#x do o[i]=M.enc(x[i]) end
      return '['..table.concat(o,',')..']'
    end
    local ks={}
    for k,v in pairs(x) do if not (okj and v==json.null) then ks[#ks+1]=tostring(k) end end
    if #ks==0 then return '{}' end
    table.sort(ks)
    local d={}
    for k,v in pairs(x) do d[tostring(k)]=v end
    local o={}
    for i,k in ipairs(ks) do o[i]=encs(k)..':'..M.enc(d[k]) end
    return '{'..table.concat(o,',')..'}'
  end
  return encs(tostring(x))
end

local function str(v) if type(v)=='string' then return v end;return '' end
function M.state(core,ctl,hosts,with_q)
  core=type(core)=='table' and core or {}
  ctl=type(ctl)=='table' and ctl or {}
  local out={v=M.VERSION,mode=core.mode,wan=ctl.wan,sync=(core.synced==true) and 1 or 0}
  if type(out.mode)~='string' and type(out.mode)~='number' and type(out.mode)~='boolean' then out.mode=nil end
  if type(out.wan)=='table' then out.wan=nil end
  local br=ctl.bridge
  if type(br)=='table' and type(br.from)=='string' then out.br=br.from end
  local ch={}
  for _,c in ipairs(type(core.channels)=='table' and core.channels or {}) do
    if type(c)=='table' and type(c.id)=='string' then ch[#ch+1]={c.id,str(c.role),str(c.carrier),str(c.server)} end
  end
  if #ch>0 then out.ch=ch end
  local stats=type(ctl.stats)=='table' and ctl.stats or {}
  local tu={}
  for _,t in ipairs(type(core.tunnels)=='table' and core.tunnels or {}) do
    if type(t)=='table' and type(t.id)=='string' then
      local s=stats[t.id]
      local ring=type(s)=='table' and s.ring or nil
      local ok=-1
      if type(ring)=='string' and ring~='' then ok=(string.sub(ring,-1)=='1') and 1 or 0 end
      tu[#tu+1]={t.id,str(t.server),str(t.dev),ok}
    end
  end
  if #tu>0 then out.tu=tu end
  local tr={}
  for _,x in ipairs(type(core.trans)=='table' and core.trans or {}) do if type(x)=='string' then tr[#tr+1]=x end end
  if #tr>0 then out.tr=tr end
  local walk=P.snapshot(ctl,type(hosts)=='table' and hosts or {})
  if next(walk.ctl)~=nil then out.w=walk.ctl end
  if next(walk.hosts)~=nil then out.h=walk.hosts end
  if with_q then
    local q,ks={},{}
    local cq=type(core.q)=='table' and core.q or {}
    for k in pairs(cq) do if type(k)=='string' then ks[#ks+1]=k end end
    table.sort(ks)
    for _,tid in ipairs(ks) do
      local y=type(cq[tid])=='table' and cq[tid] or {}
      q[tid]={num(y.rtt) and y.rtt or -1,num(y.loss) and y.loss or -1}
    end
    if #ks>0 then out.q=q end
  end
  return out
end
-- nanohigh (Nano A-hunt H04): the S payload that fits one record WHOLE ('q', then 'h', then 'w' dropped until it fits; 'cut' 1), see py
M.SNAP_MAX=M.MAX_BODY-96
function M.snap_text(st)
  local s=M.enc(st)
  if type(st)~='table' or #s<=M.SNAP_MAX then return s end
  local c={}
  for k,v in pairs(st) do c[k]=v end
  c.cut=1
  for _,k in ipairs({'q','h','w'}) do
    c[k]=nil
    s=M.enc(c)
    if #s<=M.SNAP_MAX then return s end
  end
  return s
end
function M.state_key(st)
  local c={}
  for k,v in pairs(st or {}) do if k~='q' then c[k]=v end end
  return M.enc(c)
end
function M.state_due(last_key,last_t,key,now)
  if last_key==nil or key~=last_key then return 'change' end
  if last_t==nil or not num(now) or now-last_t>=M.KEYFRAME or now<last_t then return 'key' end
  return nil
end

-- the age retention (see py last_wall / first_wall / age_old / age_trim)
function M.last_wall(tail)
  tail=tail or ''
  local n=M.complete(tail)
  local lines={}
  local pos=1
  while pos<=n do local j=string.find(tail,'\n',pos,true);lines[#lines+1]=string.sub(tail,pos,j-1);pos=j+1 end
  for i=#lines,1,-1 do
    local r=M.parse(lines[i])
    if r~=nil then if r.wall>0 then return r.wall end;return nil end
  end
  return nil
end
function M.first_wall(head)
  head=head or ''
  local j=string.find(head,'\n',1,true)
  local r=j and M.parse(string.sub(head,1,j-1)) or nil
  if r~=nil and r.wall>0 then return r.wall end
  return nil
end
function M.age_old(last,now,keep) return num(last) and last>0 and num(now) and now-last>keep end
function M.age_trim(lasts,now,keep)
  local fs={}
  for _,x in ipairs(lasts or {}) do if type(x)=='table' and M.seg_ok(x[1]) then fs[#fs+1]=x end end
  table.sort(fs,function(a,b) return a[1]<b[1] end)
  local out={}
  for i,x in ipairs(fs) do
    if i==#fs or not M.age_old(x[2],now,keep) then break end
    out[#out+1]=x[1]
  end
  return out
end

-- the flash wear budget (see py flash_plan) --------------------------------------------------------------------------------------------
function M.bucket(now) return {tok=M.BURST,t=now,h0=now,hb=0} end
function M.flash_plan(b,now,pend,mode,last)
  if not num(b.h0) or now-b.h0>=3600 or now<b.h0 then b.h0=now;b.hb=0 end
  if num(b.t) and now>b.t then b.tok=math.min(M.BURST,b.tok+(now-b.t)*M.RATE) end
  b.t=now
  if not pend or pend<=0 then return nil end
  if b.hb+pend>M.HARD_BYTES then return 'drop' end
  local gap=0
  if b.hb+pend>M.SAVER_BYTES then gap=M.SAVER_GAP elseif mode==2 then gap=1 end
  if last~=nil and now-last>=0 and now-last<gap then return 'wait' end
  if b.tok<1 then return 'wait' end
  return 'commit'
end
function M.flash_spent(b,nbytes) b.tok=b.tok-1;b.hb=b.hb+math.floor(nbytes);return b end
function M.saver(b)
  if b.hb>M.HARD_BYTES then return 'cap' end
  if b.hb>M.SAVER_BYTES then return 'saver' end
  return nil
end

-- the reader -------------------------------------------------------------------------------------------------------------------------
local function rkey(r) return string.format('%s %.0f %.0f.%.0f',r.boot,r.mono,r.pid,r.n) end
function M.offsets(recs)
  local out={}
  for _,r in ipairs(recs) do
    if r.t=='S' and out[r.boot]==nil and r.wall>0 and string.find(r.p,'"sync":1',1,true) then out[r.boot]=r.wall-r.mono end
  end
  return out
end
function M.wall_of(r,off) if off[r.boot]~=nil then return r.mono+off[r.boot] end;return r.wall end
function M.merge(lists)
  local seen,all={},{}
  for _,lst in ipairs(lists or {}) do
    for _,r in ipairs(lst or {}) do
      local k=rkey(r)
      if not seen[k] then seen[k]=true;all[#all+1]=r end
    end
  end
  local off=M.offsets(all)
  local first={}
  for i,r in ipairs(all) do
    local w=M.wall_of(r,off)
    local f=first[r.boot]
    if f==nil then first[r.boot]={w,i} elseif w<f[1] then f[1]=w end
  end
  local idx={}
  for i=1,#all do idx[i]=i end
  table.sort(idx,function(a,b)
    local ra,rb=all[a],all[b]
    local fa,fb=first[ra.boot],first[rb.boot]
    if fa[1]~=fb[1] then return fa[1]<fb[1] end
    if fa[2]~=fb[2] then return fa[2]<fb[2] end
    if ra.mono~=rb.mono then return ra.mono<rb.mono end
    return a<b
  end)
  local out={}
  for i,k in ipairs(idx) do out[i]=all[k] end
  return out
end
function M.at(recs,t)
  local off=M.offsets(recs)
  local snap,sw,sb,ev=nil,nil,nil,{}
  for _,r in ipairs(recs) do
    local w=M.wall_of(r,off)
    if w<=t then
      if r.t=='S' then
        local ok,x=pcall(json.decode,r.p)
        if ok and x~=nil then snap,sw,sb,ev=x,w,r.boot,{} end
      elseif r.t=='E' and snap~=nil and r.boot==sb then ev[#ev+1]={w,r.p}
      elseif r.t=='B' and r.boot~=sb then snap,sw,sb,ev=nil,nil,r.boot,{} end
    end
  end
  return {state=snap,s_wall=sw,events=ev,boot=sb}
end
return M
