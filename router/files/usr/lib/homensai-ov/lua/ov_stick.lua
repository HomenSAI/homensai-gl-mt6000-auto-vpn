-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module, a12-111 stick TRUST (trust modes A/C, the PIN with its lockout and the Telegram recovery, the Telegram answers, the
-- swap of the stick in use, INDEX.html, the history, the page view). Python twin: py/ov_stick.py (the reference: read its header).
-- SHA-256 / HMAC-SHA256 are pure Lua here (Lua 5.1 has no bit library; the router's Lua has no openssl binding): the same bytes as the
-- Python hashlib. Shared cases: tests/test_ov_stick111.py + tests/ov_driver_stick111.lua.
local json=require('cjson')
local codes=require('ov_codes')
local E=require('ov_exec')
local U=require('ov_usb')
local M={}
local function C(key) return codes.code(key) end

M.TRUST_FILE='usb-trust.json'
M.PIN_FILE='usb-pin.json'
M.RESET_FILE='usb-pin-reset.json'
M.KEY_FILE='usb-stick-key.json'
M.HIST_FILE='usb-stick-hist.json'
M.ASK_FILE='tg-ask.json'
M.IN_FILE='tg-in.json'
M.EJECT_FILE='usb-eject.json'
M.MARK='STICK-ID.json'
M.INDEX='INDEX.html'
M.V=1
M.PIN_FAILS=5
M.LOCK_FIRST=900
M.LOCK_MAX=6*3600
M.RESET_LEN=8
M.RESET_ALPHA='ABCDEFGHJKLMNPQRSTUVWXYZ23456789'
M.RESET_TTL=900
M.RESET_TRIES=5
M.RESET_HOUR,M.RESET_DAY=3,10
M.ASK_TTL=3600
M.PIN_LOCK='usb-pin.lock'  -- security review 111 M-1: ONE PIN check at a time (see py PIN_LOCK)
M.PIN_WAIT=10
M.IN_MAX=8
M.EJECT_FRESH=120
M.HIST_MAX=12
M.MARK_MAX=1024
local function set(t) local o={};for _,k in ipairs(t) do o[k]=true end;return o end
M.STATES=set({'trusted','refused','unknown','forgotten','swapped','ejected'})
M.HOWS=set({'first','prepared','auto','page','telegram','setting','seen','swap','eject'})
M.NOTE_CODES=set({'VPN-OWN-620','VPN-OWN-621','VPN-OWN-622','VPN-OWN-630','VPN-OWN-631'})

-------------------------------------------------------------------------------------------------- SHA-256 / HMAC (pure Lua 5.1)
local XOR4,AND4={},{}
for a=0,15 do
  XOR4[a],AND4[a]={},{}
  for b=0,15 do
    local x,y,r,s,bit=a,b,0,0,1
    for _=1,4 do
      local p,q=x%2,y%2
      if p~=q then r=r+bit end
      if p==1 and q==1 then s=s+bit end
      x,y,bit=(x-p)/2,(y-q)/2,bit*2
    end
    XOR4[a][b],AND4[a][b]=r,s
  end
end
local function bop(T,a,b)
  local r,m=0,1
  for _=1,8 do
    local x,y=a%16,b%16
    r=r+T[x][y]*m
    a,b,m=(a-x)/16,(b-y)/16,m*16
  end
  return r
end
local function bxor(a,b) return bop(XOR4,a,b) end
local function band(a,b) return bop(AND4,a,b) end
local function bnot(a) return 4294967295-a end
local function rrot(x,n) local p=2^n;local lo=x%p;return (x-lo)/p+lo*2^(32-n) end
local function rshift(x,n) local p=2^n;return (x-x%p)/p end
local K={0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,0xd807aa98,0x12835b01,0x243185be,
  0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,
  0x76f988da,0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,0x27b70a85,0x2e1b2138,0x4d2c6dfc,
  0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,
  0x106aa070,0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,0x748f82ee,0x78a5636f,0x84c87814,
  0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2}
local MOD=4294967296
local function sha256_raw(msg)
  local H={0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19}
  local ml=#msg
  local bits=ml*8
  local hi,lo=math.floor(bits/MOD),bits%MOD
  local function be32(v) return string.char(math.floor(v/16777216)%256,math.floor(v/65536)%256,math.floor(v/256)%256,v%256) end
  msg=msg..'\128'..string.rep('\0',(55-ml)%64)..be32(hi)..be32(lo)
  local w={}
  for chunk=1,#msg,64 do
    for i=0,15 do
      local p=chunk+i*4
      local a,b,c,d=string.byte(msg,p,p+3)
      w[i]=((a*256+b)*256+c)*256+d
    end
    for i=16,63 do
      local v15,v2=w[i-15],w[i-2]
      local s0=bxor(bxor(rrot(v15,7),rrot(v15,18)),rshift(v15,3))
      local s1=bxor(bxor(rrot(v2,17),rrot(v2,19)),rshift(v2,10))
      w[i]=(w[i-16]+s0+w[i-7]+s1)%MOD
    end
    local a,b,c,d,e,f,g,h=H[1],H[2],H[3],H[4],H[5],H[6],H[7],H[8]
    for i=0,63 do
      local S1=bxor(bxor(rrot(e,6),rrot(e,11)),rrot(e,25))
      local ch=bxor(band(e,f),band(bnot(e),g))
      local t1=(h+S1+ch+K[i+1]+w[i])%MOD
      local S0=bxor(bxor(rrot(a,2),rrot(a,13)),rrot(a,22))
      local maj=bxor(bxor(band(a,b),band(a,c)),band(b,c))
      local t2=(S0+maj)%MOD
      h,g,f,e,d,c,b,a=g,f,e,(d+t1)%MOD,c,b,a,(t1+t2)%MOD
    end
    H[1],H[2],H[3],H[4]=(H[1]+a)%MOD,(H[2]+b)%MOD,(H[3]+c)%MOD,(H[4]+d)%MOD
    H[5],H[6],H[7],H[8]=(H[5]+e)%MOD,(H[6]+f)%MOD,(H[7]+g)%MOD,(H[8]+h)%MOD
  end
  local out={}
  for i=1,8 do out[i]=be32(H[i]) end
  return table.concat(out)
end
local function hex(s) return (string.gsub(s,'.',function(c) return string.format('%02x',string.byte(c)) end)) end
function M.sha256_hex(text) return hex(sha256_raw(text)) end
local function xor_with(key,byte)
  local out={}
  for i=1,64 do
    local k=string.byte(key,i)
    out[i]=string.char(XOR4[k%16][byte%16]+16*XOR4[math.floor(k/16)][math.floor(byte/16)])
  end
  return table.concat(out)
end
function M.hmac_hex(key,msg)
  if #key>64 then key=sha256_raw(key) end
  key=key..string.rep('\0',64-#key)
  return hex(sha256_raw(xor_with(key,0x5c)..sha256_raw(xor_with(key,0x36)..msg)))
end
function M.same(a,b)
  if type(a)~='string' or type(b)~='string' or #a~=#b then return false end
  local d=0
  for i=1,#a do if string.byte(a,i)~=string.byte(b,i) then d=d+1 end end
  return d==0
end
local function hexok(v,n) return type(v)=='string' and #v==n and string.match(v,'^[0-9a-f]+$')~=nil end
local function int(v,lo,hi,dflt)
  if type(v)=='number' and v==math.floor(v) and v>=lo and v<=hi then return v end
  return dflt or 0
end
local function idtext(v,n)  -- = ov_usb idtext (local there)
  local t=string.gsub(type(v)=='string' and v or '','[^%w%._%-]',' ')
  local w={}
  for x in string.gmatch(t,'%S+') do w[#w+1]=x end
  return string.sub(table.concat(w,' '),1,n)
end
M.idtext=idtext

-------------------------------------------------------------------------------------------------- the trust mode
function M.trust_mode(x)
  if type(x)=='table' and x.v==M.V and x.mode=='C' then return 'C' end
  return 'A'
end
function M.decide(known,idn,mode,warn,pin_set,prepared,marked)
  if known==nil then return 'adopt' end
  if known.forgot==1 then return 'adopt-said' end
  if U.ident_same(known,idn) then return 'same' end
  if prepared then return 'adopt' end
  if warn==0 and not pin_set then return 'adopt' end
  if mode=='A' and marked then return 'trust-a' end
  return 'unknown'
end

-------------------------------------------------------------------------------------------------- the PIN
function M.pin_ok(pin) return type(pin)=='string' and string.match(pin,'^%d%d%d%d$')~=nil end
function M.pin_hash(salt,pin) return M.hmac_hex(salt,'pin:'..pin) end
function M.pin_make(salt,pin,wall)
  return {v=M.V,salt=salt,hash=M.pin_hash(salt,pin),t=int(wall,0,1e12),fails=0,locks=0,lock_len=0,lock_b='',lock_until=0}
end
function M.pin_clean(x)
  if type(x)~='table' or x.v~=M.V or not hexok(x.salt,32) or not hexok(x.hash,64) then return nil end
  local b=x.lock_b
  return {v=M.V,salt=x.salt,hash=x.hash,t=int(x.t,0,1e12),fails=int(x.fails,0,99),locks=int(x.locks,0,99),
    lock_len=int(x.lock_len,0,M.LOCK_MAX),lock_b=(type(b)=='string' and #b<=64 and string.match(b,'^[%w%-]*$')) and b or '',
    lock_until=int(x.lock_until,0,1e12)}
end
function M.lock_for(locks)
  local n=M.LOCK_FIRST
  for _=1,math.max(0,locks) do
    n=n*2
    if n>=M.LOCK_MAX then return M.LOCK_MAX end
  end
  return math.min(n,M.LOCK_MAX)
end
local function copy(t) local o={};for k,v in pairs(t) do o[k]=v end;return o end
function M.lock_rebase(rec,boot,now)
  rec=copy(rec)
  if rec.lock_len>0 and rec.lock_b~=(boot or '') then
    rec.lock_b=boot or ''
    rec.lock_until=math.floor(now)+rec.lock_len
  end
  return rec
end
function M.lock_left(rec,now)
  if rec.lock_len>0 then return math.max(0,rec.lock_until-math.floor(now)) end
  return 0
end
function M.pin_try(rec,pin,boot,now)
  rec=M.lock_rebase(rec,boot,now)
  local left=M.lock_left(rec,now)
  if left>0 then return 'locked',rec,left end
  if rec.lock_len>0 then rec.lock_len,rec.lock_until,rec.lock_b=0,0,'' end
  if M.pin_ok(pin) and M.same(M.pin_hash(rec.salt,pin),rec.hash) then
    rec.fails,rec.locks=0,0
    return 'ok',rec,0
  end
  rec.fails=rec.fails+1
  if rec.fails>=M.PIN_FAILS then
    local n=M.lock_for(rec.locks)
    rec.locks=math.min(99,rec.locks+1)
    rec.fails,rec.lock_len,rec.lock_b,rec.lock_until=0,n,boot or '',math.floor(now)+n
    return 'lock',rec,n
  end
  return 'wrong',rec,M.PIN_FAILS-rec.fails
end

-------------------------------------------------------------------------------------------------- the reset code
function M.reset_code(raw)
  if type(raw)~='string' or #raw<M.RESET_LEN then return nil end
  local o={}
  for i=1,M.RESET_LEN do local b=string.byte(raw,i)%32;o[i]=string.sub(M.RESET_ALPHA,b+1,b+1) end
  return table.concat(o)
end
function M.reset_norm(text)
  if type(text)~='string' or #text>32 then return nil end
  local s=string.gsub(string.gsub(string.upper(text),' ',''),'%-','')
  if #s==8 and string.match(s,'^[A-HJ-NP-Z2-9]+$') then return s end
  return nil
end
function M.reset_clean(x)
  local out={times={},code=nil}
  if type(x)~='table' or x.v~=M.V then return out end
  local t={}
  for _,v in ipairs(type(x.times)=='table' and x.times or {}) do if int(v,1,1e12)~=0 then t[#t+1]=v end end
  while #t>M.RESET_DAY do table.remove(t,1) end
  out.times=t
  if hexok(x.salt,32) and hexok(x.hash,64) and int(x['until'],1,1e12)~=0 then
    out.code={salt=x.salt,hash=x.hash,['until']=x['until'],tries=int(x.tries,0,99)}
  end
  return out
end
function M.reset_store(r)
  local out={v=M.V,times=r.times}
  if r.code then for k,v in pairs(r.code) do out[k]=v end end
  return out
end
function M.reset_rate(times,wall)
  local w=math.floor(wall)
  local kept,hour={},0
  for _,t in ipairs(times) do
    if w-t>=0 and w-t<86400 then kept[#kept+1]=t;if w-t<3600 then hour=hour+1 end end
  end
  return hour<M.RESET_HOUR and #kept<M.RESET_DAY,kept
end
function M.reset_try(r,text,now)
  local times={}
  for i,t in ipairs(r.times) do times[i]=t end
  r={times=times,code=r.code and copy(r.code) or nil}
  local c=r.code
  if c==nil then return 'none',r end
  if math.floor(now)>c['until'] then r.code=nil;return 'expired',r end
  local code=M.reset_norm(text)
  if code~=nil and M.same(M.hmac_hex(c.salt,'reset:'..code),c.hash) then r.code=nil;return 'ok',r end
  c.tries=c.tries+1
  if c.tries>=M.RESET_TRIES then r.code=nil;return 'burnt',r end
  return (code==nil) and 'format' or 'wrong',r
end

-------------------------------------------------------------------------------------------------- the stick mark
function M.mark_msg(idn,mid)
  local parts=idn.parts or {}
  local ks={}
  for k in pairs(parts) do ks[#ks+1]=k end
  table.sort(ks,function(a,b) return tonumber(a)<tonumber(b) end)
  local uu={}
  for i,k in ipairs(ks) do uu[i]=parts[k] end
  local u=(#ks>0) and table.concat(uu,',') or (idn.uuid or '')
  return 'hs-stick-v1|'..(idn.serial or '')..'|'..string.format('%d',idn.size_mb or 0)..'|'..(idn.model or '')..'|'..u..'|'..mid
end
function M.mark_text(key,idn,mid)
  return '{"id":"'..mid..'","mac":"'..M.hmac_hex(key,M.mark_msg(idn,mid))..'","v":1}\n'
end
function M.mark_ok(key,idn,text)
  if not hexok(key,64) or type(text)~='string' or #text>M.MARK_MAX or type(idn)~='table' then return false end
  local ok,x=pcall(json.decode,text)
  if not ok or type(x)~='table' or x.v~=1 or not hexok(x.id,16) or not hexok(x.mac,64) then return false end
  return M.same(M.hmac_hex(key,M.mark_msg(idn,x.id)),x.mac)
end
function M.key_clean(x)
  if type(x)=='table' and x.v==M.V and hexok(x.k,64) then return x.k end
  return nil
end

-------------------------------------------------------------------------------------------------- the history
local DAY='^%d%d%d%d%-%d%d%-%d%d$'
local function hent(x)
  if type(x)~='table' or not M.STATES[x.state] or not M.HOWS[x.how] then return nil end
  local out={state=x.state,how=x.how}
  for _,kn in ipairs({{'sn',4},{'vendor',32},{'model',32},{'label',32}}) do out[kn[1]]=idtext(x[kn[1]],kn[2]) end
  out.size_mb=int(x.size_mb,0,1e9)
  out.weak=(x.weak==1) and 1 or 0
  for _,k in ipairs({'first','last'}) do local v=x[k];out[k]=(type(v)=='string' and string.match(v,DAY)) and v or '' end
  return out
end
function M.hist_clean(x)
  local out={}
  local items=(type(x)=='table' and x.v==M.V and type(x.items)=='table') and x.items or {}
  for _,i in ipairs(items) do
    local e=hent(i)
    if e and #out<M.HIST_MAX then out[#out+1]=e end
  end
  return out
end
function M.hist_add(items,idn,state,how,day)
  local s=U.ident_short(idn)
  local out={}
  if s==nil or not M.STATES[state] or not M.HOWS[how] then for i,e in ipairs(items) do out[i]=e end;return out end
  local row,rest=nil,{}
  for _,e in ipairs(items) do
    if row==nil and e.sn==s.sn and e.vendor==s.vendor and e.model==s.model and e.size_mb==s.size_mb then row=copy(e)
    else rest[#rest+1]=e end
  end
  local d=(type(day)=='string' and string.match(day,DAY)) and day or ''
  if row==nil then
    row={sn=s.sn,vendor=s.vendor,model=s.model,size_mb=s.size_mb,label=s.label,weak=s.weak,first=d,last=d,state=state,how=how}
  else
    row.state,row.how,row.label=state,how,s.label
    if d~='' then
      row.last=d
      if row.first=='' then row.first=d end
    end
  end
  out[1]=row
  for i=1,math.min(#rest,M.HIST_MAX-1) do out[#out+1]=rest[i] end
  return out
end

-------------------------------------------------------------------------------------------------- the Telegram answers
local function token_ok(v) return type(v)=='string' and #v>=1 and #v<=24 and string.match(v,'^%w+$')~=nil end
function M.in_clean(x)  -- security review 111 L-1: only answers bound to a question (k) (see py in_clean)
  if type(x)~='table' or x.v~=M.V then return {},0,0 end
  local out={}
  local items=type(x.items)=='table' and x.items or {}
  for n,i in ipairs(items) do
    if n>M.IN_MAX*4 then break end
    if type(i)=='table' and (i.cmd=='pin' or i.cmd=='no') and token_ok(i.k) then
      local e={u=int(i.u,0,2^53),t=int(i.t,0,1e12),cmd=i.cmd,k=i.k}
      if i.cmd=='pin' then if M.pin_ok(i.pin) then e.pin=i.pin else e=nil end end
      if e and #out<M.IN_MAX then out[#out+1]=e end
    end
  end
  return out,int(x.foreign,0,1e6),int(x.unbound,0,1e6)
end
function M.ask_clean(x,clock)  -- security review 111 L-1: the window by the monotonic clock (see py ask_clean)
  if type(x)~='table' or x.v~=M.V or not token_ok(x.token) then return nil end
  local c,e=int(x.c,0,1e12,-1),int(x.e,1,1e12)
  local now=math.floor(clock)
  if c<0 or e==0 or now<c or now>e then return nil end
  return {token=x.token,c=c,e=e}
end
function M.stick_words(idn)
  local s=U.ident_short(idn)
  if s==nil then return '' end
  local p={}
  for _,v in ipairs({s.vendor,s.model,(s.size_mb>0) and string.format('%d MB',s.size_mb) or '',s.label,(s.sn~='') and ('..'..s.sn) or ''}) do
    if v~='' then p[#p+1]=v end
  end
  return idtext(table.concat(p,' '),60)
end

-------------------------------------------------------------------------------------------------- the page view
function M.view(mode,pin,reset,hist,known,boot,now,ask)
  local out={mode=mode,pin=pin and 1 or 0,hist=hist}
  if pin then
    local rec=M.lock_rebase(pin,boot,now)
    out.pin_t=pin.t
    local left=M.lock_left(rec,now)
    if left>0 then out.locked=left else out.tries=M.PIN_FAILS-((pin.lock_len==0) and pin.fails or 0) end
  end
  if reset and reset.code and reset.code['until']>math.floor(now) then out.reset=reset.code['until']-math.floor(now) end
  local k=(type(known)=='table' and known.forgot~=1) and U.ident_view(known) or nil
  if k then out.known=k end
  if ask then out.ask=1 end
  return out
end

-------------------------------------------------------------------------------------------------- INDEX.html
function M.esc(s)
  return (string.gsub(tostring(s),'[&<>"\']',{['&']='&amp;',['<']='&lt;',['>']='&gt;',['"']='&quot;',["'"]='&#39;'}))
end
M.KEPT_FILES={
  {'&lt;host&gt;/events.log, events.log.1 … .4','журнал событий модуля (коды VPN-OWN с расшифровкой в базе ошибок)',
   'the event journal of the module (VPN-OWN codes, decoded in the error database)'},
  {'&lt;host&gt;/transitions-history.jsonl','история переходов: каналы, серверы, время без интернета','the transition history: channels, servers, time without internet'},
  {'&lt;host&gt;/trans-log.json, transitions.json, diag-ctl.json','копии состояния переходов и диагностики','copies of the transition state and the diagnostics'},
  {'&lt;host&gt;/mirror/ (+ history/)','настройки модуля, очищенные от секретов, и их прежние версии (список серверов model.json - только текущий + один дубль model-prev.json)','the module settings cleaned of secrets and their older versions (the server list model.json - only the current + one duplicate model-prev.json)'},
  {'&lt;host&gt;/days/ГГГГ-ММ-ДД/state-1s/ЧЧ.jsonl','посекундный регистратор состояния','the 1-second state recorder'},
  {'&lt;host&gt;/glog/','журнал состояний золотого правила (до мс)','the state journal of the golden rule (to the ms)'},
  {'&lt;host&gt;/recovery/ (раздел HSKIT)','аварийный комплект: программа восстановления, пакет, зашифрованные настройки, README-RECOVERY.txt',
   'the recovery kit: the recovery program, the package, the encrypted settings, README-RECOVERY.txt'},
  {'&lt;host&gt;/STICK-ID.json','метка доверия этой флешки (не секрет: число и цифровая подпись роутера)',
   'the trust mark of this stick (no secret: an id and the digest of the router)'}}
M.AI_PROMPT_RU='Ты помогаешь восстановить домашний роутер GL.iNet с модулем HomenS.AI «Свой VPN». Я прикладываю содержимое папки HomenSAI '..
  'с его USB-флешки. 1) Сначала прочитай INDEX.html и README-RECOVERY.txt. 2) Восстанови картину: модель, прошивка, версия '..
  'пакета, что происходило в последние дни, когда и почему был последний сбой (events.log, transitions-history.jsonl, '..
  'state-1s), ссылайся на файлы и время. 3) Предложи диагноз и режим восстановления (только пакет / пакет + настройки / '..
  'полное). 4) Дай план по шагам: каждая команда отдельно, что она делает и как проверить. Всегда сначала hs-recover.sh '..
  '--check. Ничего не меняй без моего подтверждения; никогда не делай сброс к заводским настройкам и не меняй адрес LAN; '..
  'не проси у меня пароли и ключи в чат.'
M.AI_PROMPT_EN='You help restore a home GL.iNet router with the HomenS.AI «Own VPN» module. I attach the folder HomenSAI of its USB stick. '..
  '1) First read INDEX.html and README-RECOVERY.txt. 2) Rebuild the picture: model, firmware, package version, what happened '..
  'in the last days, when and why the last failure was (events.log, transitions-history.jsonl, state-1s), citing files and '..
  'times. 3) Propose a diagnosis and a recovery mode (package only / package + settings / full). 4) Give a step-by-step plan: '..
  'one command at a time, what it does and how to check it. Always run hs-recover.sh --check first. Change nothing without '..
  'my confirmation; never factory-reset and never change the LAN address; never ask me for passwords or keys in the chat.'
M.TRUST_WORDS={trusted={'доверенная','trusted'},unknown={'ждёт решения владельца','waits for the owner'},refused={'не используется','not used'}}
function M.index_html(info)
  local host=M.esc(idtext(info.host,64)~='' and idtext(info.host,64) or '-')
  local ver=M.esc(idtext(info.version,64)~='' and idtext(info.version,64) or '-')
  local hour=M.esc((type(info.hour)=='string' and info.hour~='') and info.hour or '-')
  local s=type(info.stick)=='table' and info.stick or {}
  local p={}
  for _,v in ipairs({s.vendor or '',s.model or '',(type(s.size_mb)=='number' and s.size_mb>0) and string.format('%d MB',s.size_mb) or '',s.label or '',
    (type(s.sn)=='string' and s.sn~='') and ('..'..s.sn) or ''}) do if v~='' then p[#p+1]=v end end
  local stick=M.esc(#p>0 and table.concat(p,' ') or '-')
  local tw=M.TRUST_WORDS[info.trust] or {'-','-'}
  local mode=(info.mode=='C') and 'C' or 'A'
  local rows={}
  for _,r in ipairs(M.KEPT_FILES) do rows[#rows+1]='<tr><td><code>'..r[1]..'</code></td><td>'..r[2]..'<br><i>'..r[3]..'</i></td></tr>\n' end
  return '<!doctype html>\n<html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">\n'..
    '<title>HomenS.AI - флешка роутера / router stick</title>\n'..
    '<style>body{font:15px/1.5 system-ui,sans-serif;max-width:56rem;margin:1rem auto;padding:0 1rem;color:#1d2433;background:#fff}'..
    'table{border-collapse:collapse;width:100%}td,th{border:1px solid #c9d1dc;padding:.35rem .5rem;vertical-align:top;text-align:left}'..
    'code,pre{background:#f1f4f8;padding:0 .2rem}pre{white-space:pre-wrap;padding:.6rem}i{color:#4a5568}'..
    '@media (prefers-color-scheme:dark){body{background:#111722;color:#e3e8f0}td,th{border-color:#3a4558}code,pre{background:#1c2433}i{color:#a7b2c3}}'..
    '</style></head><body>\n'..
    '<h1>HomenS.AI Auto VPN - флешка роутера <span lang="en">/ the router stick</span></h1>\n'..
    '<p>Эта страница открывается с флешки на любом компьютере без роутера и без сети. '..
    '<i lang="en">This page opens from the stick on any computer, without the router and without a network.</i></p>\n'..
    '<h2>Паспорт <span lang="en">/ Passport</span></h2>\n<table>\n'..
    '<tr><th>Роутер <i>router</i></th><td><code>'..host..'</code></td></tr>\n'..
    '<tr><th>Версия пакета <i>package</i></th><td><code>'..ver..'</code></td></tr>\n'..
    '<tr><th>Страница обновлена <i>updated</i></th><td>'..hour..'</td></tr>\n'..
    '<tr><th>Флешка <i>stick</i></th><td>'..stick..'</td></tr>\n'..
    '<tr><th>Доверие <i>trust</i></th><td>'..M.esc(tw[1])..' <i>'..M.esc(tw[2])..'</i> · режим <i>mode</i> '..mode..'</td></tr>\n</table>\n'..
    '<h2>Что модуль хранит здесь <span lang="en">/ What the module keeps here</span></h2>\n'..
    '<p>Папка <code>HomenSAI/'..host..'/</code> (&lt;host&gt;). <i>The folder of this router.</i></p>\n<table>\n'..table.concat(rows)..'</table>\n'..
    '<h2>Безопасность <span lang="en">/ Security</span></h2>\n'..
    '<p>Секретов в открытом виде на флешке нет: ключи VPN, пароли, токен Telegram и PIN-код сюда не пишутся; копия настроек '..
    'с секретами только зашифрована фразой восстановления владельца. PIN-код защищает действия на роутере, а не файлы на флешке. '..
    '<i>No secret is kept here in clear: VPN keys, passwords, the Telegram token and the PIN are never written here; the settings copy '..
    'with secrets is only encrypted with the owner\'s recovery phrase. The PIN guards the actions on the router, not the files.</i></p>\n'..
    '<h2>Восстановление <span lang="en">/ Recovery</span></h2>\n<ol>\n'..
    '<li>Перепрошить ту же прошивку GL с сохранением настроек, без сброса к заводским. <i>Reflash the same GL firmware keeping the '..
    'settings, never a factory reset.</i></li>\n'..
    '<li>Вставить флешку, по ssh: <code>sh hs-recover.sh --check</code> из папки recovery (раздел HSKIT). <i>Plug the stick in; over '..
    'ssh run the check first.</i></li>\n'..
    '<li>Режимы: только пакет · пакет + настройки (нужна фраза владельца) · полное. Подробно: README-RECOVERY.txt. <i>Modes: package '..
    'only · package + settings (the owner phrase) · full; details in README-RECOVERY.txt.</i></li>\n</ol>\n'..
    '<h2>Восстановление с помощью нейросети <span lang="en">/ Recovery with a neural network</span></h2>\n'..
    '<p>Приложите папку HomenSAI к чату нейросети и вставьте промпт. Не отправляйте в чат пароли, ключи и фразу восстановления. '..
    '<i>Attach the folder HomenSAI to the chat of a neural network and paste the prompt. Never send passwords, keys or the recovery '..
    'phrase to the chat.</i></p>\n<pre lang="ru">'..M.esc(M.AI_PROMPT_RU)..'</pre>\n<pre lang="en">'..M.esc(M.AI_PROMPT_EN)..'</pre>\n'..
    '<p><a href="https://homensai.com">homensai.com</a> · Serhii Khomenko · HomenS.AI</p>\n</body></html>\n'
end

-------------------------------------------------------------------------------------------------- the App side (see py)
local function rj(app,name,ram) return E.read_json(ram and app:r(name) or app:p(name)) end
local function boot(app)
  local ok,b=pcall(function() return app.ctx:boot_id() end)
  if ok and type(b)=='string' and #b>=1 and #b<=64 and string.match(b,'^[%w%-]+$') then return b end
  return ''
end
local function wall(app)
  local w=app.ctx:wall()
  if type(w)=='number' then return math.floor(w) end
  return 0
end
function M.rand_hex(n)
  local f=io.open('/dev/urandom','rb')
  local s=f and f:read(n) or nil
  if f then f:close() end
  if type(s)~='string' or #s<n then
    local o={}
    for i=1,n do o[i]=string.char(math.random(0,255)) end
    s=table.concat(o)
  end
  return hex(s),s
end
local function exists(p) local f=io.open(p,'r');if f then f:close();return true end;return false end
local function isdir(p) local f=io.open(p..'/.','r');if f then f:close();return true end;return false end
function M.tg_ready(app)
  if app.STICK_TG~=nil then return app.STICK_TG==true end
  local vals={}
  for _,k in ipairs({'homensai_vpn.main.telegram_enabled','homensai_vpn.main.telegram_chat'}) do
    local ok,rc,out=pcall(function() return app.ctx:run({'uci','-q','get',k}) end)
    if not ok then return false end
    vals[#vals+1]=(rc==0 and type(out)=='string') and (string.match(out,'^%s*(.-)%s*$')) or ''
  end
  return vals[1]=='1' and string.match(vals[2],'^[1-9]%d*$')~=nil and #vals[2]<=20  -- security review 111 L-2: a private chat only (see py)
end
function M.hist_note(app,idn,state,how)
  pcall(function()
    local items=M.hist_clean(rj(app,M.HIST_FILE))
    local new=M.hist_add(items,idn,state,how,app:usb_day())
    if json.encode(new)~=json.encode(items) then E.write_json(app:p(M.HIST_FILE),{v=M.V,items=new},true) end
  end)
end
local function host(app) return E.read_file(app.USB_HOST) or '' end
function M.mark_read(app,picked)
  local ok,res=pcall(function()
    local top=app:usb_lstat(picked.dir)
    if top==nil or top.type~='dir' then return nil end
    local p=picked.dir
    for _,part in ipairs({U.TOP,U.host_dir(host(app))}) do
      p=p..'/'..part
      local st=app:usb_lstat(p)
      if st==nil or st.type~='dir' or st.dev~=top.dev then return nil end
    end
    return app:kit_file(p,top.dev,M.MARK,M.MARK_MAX)
  end)
  if ok then return res end
  return nil
end
function M.ask_close(app) os.remove(app:r(M.ASK_FILE)) end
function M.check(app,picked,now)
  local idn=app:usb_stick_ident(picked)
  local known=U.stick_clean(E.read_json(app:p(U.STICK_FILE)))
  local prep=U.prepared_same(app.usb_prepared,idn,U.disk_of(picked.dev))
  local pin=M.pin_clean(rj(app,M.PIN_FILE))
  local mode=M.trust_mode(rj(app,M.TRUST_FILE))
  local marked=false
  if mode=='A' and known~=nil and known.forgot~=1 and not prep and not U.ident_same(known,idn) then
    local key=M.key_clean(rj(app,M.KEY_FILE))
    marked=key~=nil and M.mark_ok(key,idn,M.mark_read(app,picked))
  end
  local dec=M.decide(known,idn,mode,U.warn_setting(app.settings.usb_warn_new),pin~=nil,prep,marked)
  local day=app:usb_day()
  local function rec_of(x,d)
    local r={v=U.STICK_V}
    for k,v in pairs(x) do r[k]=v end
    r.v=U.STICK_V
    if d then r.seen=d end
    return r
  end
  if dec=='same' then
    local learn=(known.parts==nil or next(known.parts)==nil) and idn.parts~=nil
    if (known.seen~=day and day~=nil) or learn then
      local rec=rec_of(known,(day~=nil and known.seen~=day) and day or nil)
      if day~=nil and known.seen~=day then M.hist_note(app,idn,'trusted','seen') end
      if learn then rec.parts=idn.parts end  -- critic -110 M-1
      app:usb_stick_save(rec)
    end
    return nil
  end
  if prep then app.usb_prepared=nil end
  if dec=='adopt' or dec=='adopt-said' or dec=='trust-a' then
    app:usb_stick_save(rec_of(idn,day))
    if dec=='adopt-said' then app:usb_say(C('OWN-USB-STICK-SAVED'),{{'do','adopt'},{'new',U.ident_text(idn)},{'dev',picked.dev}}) end
    if dec=='trust-a' then app:usb_say(C('OWN-USB-TRUST-AUTO'),{{'dev',picked.dev},{'new',U.ident_text(idn)},{'was',U.ident_text(known)}}) end
    local how='setting'
    if prep then how='prepared' elseif dec=='trust-a' then how='auto' elseif known==nil or dec=='adopt-said' then how='first' end
    M.hist_note(app,idn,'trusted',how)
    app.usb_unk=nil
    M.ask_close(app)
    return nil
  end
  local key=U.ident_key(idn)
  local sett=U.setting(app.settings.usb_logs)
  local ref=E.read_json(app:r(U.REFUSED_FILE))
  local unk={token=string.format('u%d',math.floor(now)),dev=picked.dev,new=U.ident_short(idn),was=U.ident_short(known)}
  if type(ref)=='table' and ref[picked.dev]==key then
    unk.refused=1
    return app:usb_state({target=(sett==2) and 'ram' or 'internal',why='refused',unk=unk})
  end
  local code=nil
  if app.usb_unk~=key or app.usb_unk_dev~=picked.dev then  -- once per inserted stick
    app.usb_unk,app.usb_unk_dev=key,picked.dev
    local pend={key=key,ident=idn}
    for k,v in pairs(unk) do pend[k]=v end
    E.write_json(app:r(U.UNKNOWN_FILE),pend,false)
    code=app:usb_say(C('OWN-USB-UNKNOWN'),{{'dev',picked.dev},{'new',U.ident_text(idn)},{'was',U.ident_text(known)},{'seen',known.seen},
      {'weak',idn.weak},{'mode',mode}})
    M.hist_note(app,idn,'unknown','seen')
    local tg=pin~=nil and M.tg_ready(app)
    if tg then
      local w=wall(app)
      local c=math.floor(app.ctx:clock())  -- security review 111 L-1 (see py)
      E.write_json(app:r(M.ASK_FILE),{v=M.V,token=unk.token,t=w,c=c,e=c+M.ASK_TTL},false)
    end
    if tg then app:usb_say(C('OWN-USB-TRUST-ASK'),{{'dev',picked.dev},{'mode',mode},{'tg',1},{'pin',1},{'stick',M.stick_words(idn)},{'q',unk.token}}) end  -- see py
  else
    local pend=E.read_json(app:r(U.UNKNOWN_FILE))
    if type(pend)=='table' and type(pend.token)=='string' then unk.token=pend.token end
  end
  return app:usb_state({target=(sett==2) and 'ram' or 'internal',why='unknown',unk=unk},code)
end
-- security review 111 M-1: ONE PIN check at a time across the processes (see py pin_lock): mkdir <ram>/usb-pin.lock with the pid
-- inside, a dead holder taken over by App:lock_break; re-entrant in one process; the wait on os.time (never the test's frozen clock)
function M.pin_lock(app,wait)
  wait=wait or M.PIN_WAIT
  local depth=app.pin_depth or 0
  if depth>0 then app.pin_depth=depth+1;return true end
  local path=app:r(M.PIN_LOCK)
  local t0,broke=os.time(),false
  while true do
    local rc=os.execute("mkdir '"..path.."' 2>/dev/null")
    if rc==0 or rc==true then
      local f=io.open(path..'/pid','wb');if f then f:write(tostring(E.pid()));f:close() end
      app.pin_depth=1
      return true
    end
    if not isdir(app.ram) then return false end  -- no RAM directory: never an unserialized check
    -- Nano -111 R4: mkdir failed and nothing stands at the path (tmpfs full / read-only, a dangling link): the OSError of py - never
    -- a spin without a sleep or a limit
    if not exists(path) then return false end
    local pid=E.read_file(path..'/pid')
    pid=pid and string.match(pid,'^(%d+)') or nil
    local stale=false
    if pid then stale=not exists('/proc/'..pid..'/stat')
    else  -- no pid (a directory being made, or a plain file at the path): stale by its age, like py _age
      local okr,rc2,out=pcall(function() return app.ctx:run({'stat','-c','%Y',path}) end)
      local mt=(okr and rc2==0) and tonumber(string.match(out or '','^(%d+)')) or nil
      stale=mt~=nil and os.time()-mt>10
    end
    -- 142: a stale lock is taken over ONCE at once, like py, before the wait limit (os.time counts whole seconds: a slow stat crossing a
    -- second boundary refused the right PIN with nobody holding the lock); then mkdir again
    if stale and not broke then app:lock_break(path,pid or '');broke=true
    -- Nano -111 R4: the wait limit holds for every other failed mkdir (held, a takeover that keeps failing): bounded like py
    elseif os.time()-t0>=wait then return false
    elseif stale then app:lock_break(path,pid or '')
    else app.ctx:sleep(0.05) end  -- held: wait (released meanwhile: mkdir again at once)
  end
end
function M.pin_unlock(app)
  local depth=app.pin_depth or 0
  if depth>1 then app.pin_depth=depth-1;return end
  if depth==1 then os.remove(app:r(M.PIN_LOCK)..'/pid');os.remove(app:r(M.PIN_LOCK)) end
  app.pin_depth=0
end
function M.pin_busy(app,where) return app:say(C('OWN-USB-PIN-BUSY'),{{'where',where}}) end  -- VPN-OWN-633 (see py)
function M.pin_gate(app,pin,where)  -- security review 111 M-1: read, check and write under the PIN lock (see py)
  if M.pin_clean(rj(app,M.PIN_FILE))==nil then return nil end
  if pin==nil or pin=='' then return app:say(C('OWN-USB-PIN-NEEDED'),{{'where',where}}) end
  if not M.pin_lock(app) then return M.pin_busy(app,where) end
  local ok,res,n,early=pcall(function()
    local rec=M.pin_clean(rj(app,M.PIN_FILE))  -- read again under the lock
    if rec==nil then return 'none' end
    local r,rec2,k=M.pin_try(rec,type(pin)=='string' and pin or '',boot(app),app.ctx:clock())
    if json.encode(rec2)~=json.encode(rec) then
      local refusal=app:owner_write_refused('setting')
      if refusal then return 'refused',nil,refusal end
      E.write_json(app:p(M.PIN_FILE),rec2,true)  -- counted before the answer
    end
    return r,k
  end)
  M.pin_unlock(app)
  if not ok then error(res,0) end
  if res=='none' then return nil end
  if res=='refused' then return early end
  if res=='ok' then return nil end
  if res=='wrong' then return app:say(C('OWN-USB-PIN-WRONG'),{{'where',where},{'left',n}}) end
  return app:say(C('OWN-USB-PIN-LOCKED'),{{'where',where},{'minutes',math.floor((n+59)/60)},{'new',(res=='lock') and 1 or 0}})
end
function M.ask(app,what,token,pin,via)
  via=via or 'page'
  local function refused(why) return app:say(C('OWN-USB-STICK-REFUSED'),{{'do',U.STICK_DO[what] and what or nil},{'why',why},{'via',via}}) end
  if not U.STICK_DO[what] then return refused('do') end
  if U.setting(app.settings.usb_logs)==0 then return refused('off') end
  local refusal=app:owner_write_refused('setting')
  if refusal then return refusal end
  local pend=E.read_json(app:r(U.UNKNOWN_FILE))
  if what~='forget' then
    if type(pend)~='table' or U.ident_clean(pend.ident)==nil or type(pend.dev)~='string' then return refused('none') end
    if type(token)~='string' or token~=pend.token then return refused('key') end
  end
  if what=='accept' or what=='forget' then
    local gate=M.pin_gate(app,pin,via)
    if gate~=nil then return gate end
  end
  local new=nil
  if what=='forget' then
    local known=U.stick_clean(E.read_json(app:p(U.STICK_FILE)))
    app:usb_stick_save({v=U.STICK_V,forgot=1})
    if type(known)=='table' and known.forgot~=1 then M.hist_note(app,known,'forgotten',via) end
  else
    local idn=U.ident_clean(pend.ident)
    new=U.ident_text(idn)
    if what=='accept' then
      local x={v=U.STICK_V}
      for k,v in pairs(idn) do x[k]=v end
      local day=app:usb_day()
      if day then x.seen=day end
      app:usb_stick_save(x)
      M.hist_note(app,idn,'trusted',via)
    else
      local ref=E.read_json(app:r(U.REFUSED_FILE))
      ref=type(ref)=='table' and ref or {}
      ref[pend.dev]=type(pend.key)=='string' and pend.key or U.ident_key(idn)
      E.write_json(app:r(U.REFUSED_FILE),ref,false)
      M.hist_note(app,idn,'refused',via)
    end
  end
  os.remove(app:r(U.UNKNOWN_FILE))
  M.ask_close(app)
  E.write_json(app:r(U.STICK_POKE),{['do']=what,t=app.ctx:clock()},false)
  return app:say(C('OWN-USB-STICK-SAVED'),{{'do',what},{'new',new},{'via',via}})
end
function M.answers(app)
  local said={}
  local path=app:r(M.IN_FILE)
  local had=exists(path)
  local x=had and E.read_json(path) or nil
  if had then os.remove(path) end
  local clock=app.ctx:clock()  -- security review 111 L-1 (see py)
  local q=M.ask_clean(E.read_json(app:r(M.ASK_FILE)),clock)
  if q==nil and exists(app:r(M.ASK_FILE)) then M.ask_close(app) end
  if x==nil then return said end
  local items,foreign,unbound=M.in_clean(x)
  if q~=nil then  -- an answer bound to an older question: never applied (see py)
    local keep={}
    for _,i in ipairs(items) do if i.k==q.token then keep[#keep+1]=i else unbound=unbound+1 end end
    items=keep
  end
  if foreign>0 then said[#said+1]=app:say(C('OWN-USB-TG-FOREIGN'),{{'n',foreign}}) end
  if unbound>0 then said[#said+1]=app:say(C('OWN-USB-TG-UNBOUND'),{{'n',unbound},{'open',q and 1 or 0}}) end  -- L-1 / L-3 (see py)
  for _,i in ipairs(items) do
    if q==nil then
      said[#said+1]=app:say(C('OWN-USB-STICK-REFUSED'),{{'do',(i.cmd=='pin') and 'accept' or 'refuse'},{'why','none'},{'via','telegram'}})
      break
    end
    if i.cmd=='no' then said[#said+1]=M.ask(app,'refuse',q.token,nil,'telegram')
    else said[#said+1]=M.ask(app,'accept',q.token,i.pin,'telegram') end
    q=M.ask_clean(E.read_json(app:r(M.ASK_FILE)),clock)
    if q==nil then break end
  end
  return said
end
local PIN_DO={set=true,clear=true,['reset-ask']=true,reset=true}
function M.set_pin(app,req)
  local what,cur,new=req.text,req.token,req.name
  local function no(why)
    return {done=false,code=app:say(C('OWN-USB-PIN-REFUSED'),{{'do',PIN_DO[what] and what or nil},{'why',why}})}
  end
  if not PIN_DO[what] then return no('do') end
  local refusal=app:owner_write_refused('setting')
  if refusal then return {done=false,code=refusal} end
  if not M.pin_lock(app) then return {done=false,code=M.pin_busy(app,'page')} end  -- security review 111 M-1 (see py)
  local ok,r=pcall(M.set_pin_locked,app,what,cur,new,no)
  M.pin_unlock(app)
  if not ok then error(r,0) end
  return r
end
function M.set_pin_locked(app,what,cur,new,no)
  local rec=M.pin_clean(rj(app,M.PIN_FILE))
  local w=wall(app)
  local now=app.ctx:clock()
  if what=='reset-ask' then
    if rec==nil then return no('none') end
    if not M.tg_ready(app) then return no('telegram') end
    local r=M.reset_clean(rj(app,M.RESET_FILE,true))
    local ok,kept=M.reset_rate(r.times,w)
    if not ok then return no('rate') end
    local _,raw=M.rand_hex(M.RESET_LEN)
    local code=M.reset_code(raw)
    local salt=M.rand_hex(16)
    kept[#kept+1]=w
    r={times=kept,code={salt=salt,hash=M.hmac_hex(salt,'reset:'..code),['until']=math.floor(now)+M.RESET_TTL,tries=0}}
    E.write_json(app:r(M.RESET_FILE),M.reset_store(r),false)
    app.stick_secret=string.sub(code,1,4)..'-'..string.sub(code,5)  -- the Telegram ring item only (notice); never a journal field
    local ok2,said=pcall(function() return app:say(C('OWN-USB-PIN-RESET-SENT'),{{'minutes',M.RESET_TTL/60}}) end)
    app.stick_secret=nil
    if not ok2 then error(said,0) end
    return {done=true,code=said}
  end
  if not M.pin_ok(new) and what~='clear' then return no('format') end
  local old
  if what=='reset' then
    local r=M.reset_clean(rj(app,M.RESET_FILE,true))
    local res,r2=M.reset_try(r,cur,now)
    E.write_json(app:r(M.RESET_FILE),M.reset_store(r2),false)
    if res~='ok' then return no('code-'..res) end
    old=rec
  elseif rec~=nil then
    local gate=M.pin_gate(app,type(cur)=='string' and cur or '',  'page')
    if gate~=nil then return {done=false,code=gate} end
    old=rec
  else
    if what=='clear' then return no('none') end
    if not M.tg_ready(app) then return no('telegram') end
    old=nil
  end
  if what=='clear' then
    os.remove(app:p(M.PIN_FILE))
    M.ask_close(app)
    return {done=true,code=app:say(C('OWN-USB-PIN-SET'),{{'do','clear'}})}
  end
  E.write_json(app:p(M.PIN_FILE),M.pin_make(M.rand_hex(16),new,w),true)
  local d='set'
  if what=='reset' then d='reset' elseif old then d='change' end
  return {done=true,code=app:say(C('OWN-USB-PIN-SET'),{{'do',d}})}
end
function M.set_mode(app,mode,pin)
  if mode~='A' and mode~='C' then return {done=false,code=app:say(C('OWN-USB-PIN-REFUSED'),{{'do','mode'},{'why','do'}})} end
  local refusal=app:owner_write_refused('setting')
  if refusal then return {done=false,code=refusal} end
  local gate=M.pin_gate(app,pin,'page')
  if gate~=nil then return {done=false,code=gate} end
  E.write_json(app:p(M.TRUST_FILE),{v=M.V,mode=mode},true)
  return {done=true,code=app:say(C('OWN-USB-TRUST-MODE'),{{'mode',mode}})}
end
function M.eject_ask(app,pin)
  if U.setting(app.settings.usb_logs)==0 then return {done=false,code=app:say(C('OWN-USB-EJECTED'),{{'ok',0},{'why','off'}})} end
  local gate=M.pin_gate(app,pin,'page')
  if gate~=nil then return {done=false,code=gate} end
  E.write_json(app:r(M.EJECT_FILE),{t=app.ctx:clock()},false)
  return {done=true,code=nil}
end
function M.status(app)
  local clock=app.ctx:clock()
  return M.view(M.trust_mode(rj(app,M.TRUST_FILE)),M.pin_clean(rj(app,M.PIN_FILE)),M.reset_clean(rj(app,M.RESET_FILE,true)),
    M.hist_clean(rj(app,M.HIST_FILE)),U.stick_clean(E.read_json(app:p(U.STICK_FILE))),boot(app),clock,
    M.ask_clean(rj(app,M.ASK_FILE,true),clock)~=nil)
end

-------------------------------------------------------------------------------------------------- the writer (see py)
local function sysfp(app,dev)
  local disk=U.disk_of(dev)
  if not disk or not isdir(app.USB_SYSDIR..'/block') then return nil,nil end
  local base=app.USB_SYSDIR..'/block/'..disk
  if not isdir(base) then return false,nil end
  local _,_,serial=app:usb_sys_ident(disk)
  return true,{app:usb_realpath(base..'/device') or '',serial or ''}
end
function M.swap(app,now)
  local cur=type(app.usb)=='table' and app.usb or {}
  if cur.target~='usb' or not cur.dev then app.stick_fp=nil;return false end
  local here,fp=sysfp(app,cur.dev)
  if here==nil then return false end
  if here==false then
    app.stick_fp=nil
    app:usb_watch_lost('gone',nil,now)
    return true
  end
  local take=app.usb_take
  if app.stick_fp==nil or app.stick_fp[1]~=take then app.stick_fp={take,fp};return false end
  local old=app.stick_fp[2]
  if old[1]==fp[1] and old[2]==fp[2] then return false end
  app.stick_fp=nil
  local sett=U.setting(app.settings.usb_logs)
  local code=nil
  if old[2]~='' and fp[2]~='' and old[2]~=fp[2] then
    local function l4(s) return (#s<=4) and s or string.sub(s,-4) end
    code=app:usb_say(C('OWN-USB-SWAPPED'),{{'dev',cur.dev},{'was','..'..l4(old[2])},{'new','..'..l4(fp[2])}})
  end
  app:usb_pwr_release()
  if app.usb_lost_t==nil and code~=nil then app.usb_lost_t=now end
  app.usb_next=now
  app.usb_retry=0
  app:usb_state({target=(sett==2) and 'ram' or 'internal',why=code and 'swapped' or 'replug'},code)
  return true
end
local function mkey(app)
  local k=M.key_clean(rj(app,M.KEY_FILE))
  if k==nil then
    k=M.rand_hex(32)
    E.write_json(app:p(M.KEY_FILE),{v=M.V,k=k},true)
  end
  return k
end
function M.index_info(app,cur)
  local w=app.ctx:wall()
  local hour=(type(w)=='number' and w>1.6e9) and os.date('!%Y-%m-%d %H:00 UTC',math.floor(w)) or ''
  local known=U.stick_clean(E.read_json(app:p(U.STICK_FILE)))
  local ver=U.control_version(E.read_file(app.OPKG_CONTROL) or '') or ''
  return {host=U.host_dir(host(app)),version=ver,hour=hour,
    stick=(type(known)=='table' and known.forgot~=1) and U.ident_short(known) or nil,trust='trusted',mode=M.trust_mode(rj(app,M.TRUST_FILE))}
end
function M.files(app,now)
  local cur=type(app.usb)=='table' and app.usb or {}
  if cur.target~='usb' or not cur.dir or not cur.sub then return end
  local take=app.usb_take
  local ok,e=pcall(function()
    if app.stick_mtake~=take then
      app.stick_mtake=take
      local idn=app:usb_stick_ident({dev=cur.dev,dir=cur.dir})
      local known=U.stick_clean(E.read_json(app:p(U.STICK_FILE)))
      if type(known)=='table' and known.forgot~=1 and U.ident_same(known,idn) then
        local key=mkey(app)
        local base,dev=app:usb_base(cur.dir,cur.sub)
        if not M.mark_ok(key,idn,app:kit_file(base,dev,M.MARK,M.MARK_MAX)) then
          app:usb_copy(base,dev,M.MARK,M.mark_text(key,idn,M.rand_hex(8)),function(n) return n==M.MARK end)
        end
      end
    end
    local text=M.index_html(M.index_info(app,cur))
    if app.stick_itake~=take or app.stick_itext~=text then
      local base,dev=app:usb_base(cur.dir,U.TOP)
      app:usb_copy(base,dev,M.INDEX,text,function(n) return n==M.INDEX end)
      app.stick_itake,app.stick_itext=take,text
    end
  end)
  if not ok then
    if app.stick_ftake~=take then
      app.stick_ftake=take
      local name=(type(e)=='table' and e.name) or 'Error'
      app:usb_say(C('OWN-USB-INDEX-FAILED'),{{'error',(type(e)=='table' and e.usb) and 'OSError' or tostring(name)},{'dev',cur.dev}})
    end
    app.stick_itake,app.stick_itext=take,nil
  end
end
function M.eject(app,now)
  local req=E.read_json(app:r(M.EJECT_FILE))
  if req==nil then return false end
  os.remove(app:r(M.EJECT_FILE))
  local t=type(req)=='table' and req.t or nil
  if type(t)~='number' or math.abs(now-t)>M.EJECT_FRESH then return false end
  local cur=type(app.usb)=='table' and app.usb or {}
  local disk=(cur.target=='usb') and U.disk_of(cur.dev) or nil
  if not disk then
    app:usb_say(C('OWN-USB-EJECTED'),{{'ok',0},{'why','none'}})
    return true
  end
  app:usb_pwr_release()
  local dirs={}
  for _,c in ipairs(U.mounts(E.read_file(app.USB_MOUNTS) or '',app.USB_ROOTS)) do if U.disk_of(c.dev)==disk then dirs[#dirs+1]=c.dir end end
  app.ctx:run({'sync'})
  local bad=0
  for _,d in ipairs(dirs) do if app.ctx:run({'umount',d})~=0 then bad=bad+1 end end
  local sett=U.setting(app.settings.usb_logs)
  local code=app:usb_say(C('OWN-USB-EJECTED'),{{'ok',(bad>0) and 0 or 1},{'dev',cur.dev},{'n',#dirs-bad},{'why',(bad>0) and 'busy' or nil}})
  app.usb_next=now+U.DETECT_EVERY
  app:usb_state({target=(sett==2) and 'ram' or 'internal',why=(bad>0) and 'eject-busy' or 'ejected'},code)
  return true
end

return M
