-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module, a12-110 news: the news line and the update check - pure. Python twin: py/ov_news.py (the reference: read its header).
-- Shared cases: tests/test_ov_news110.py + tests/ov_driver_news110.lua.
local json=require('cjson')
local M={}
M.VERSION=1
M.FILE='news.json'
M.STATE_FILE='news-state.json'
M.TOLD_FILE='news-told.json'
M.EVERY=1800
M.RETRY_NOVPN=600
M.CHECK_GAP=60
M.RUN_STALE=120
M.FLASH_EVERY=86400
M.MAX_BYTES=32768
M.HDR_MAX=16384
M.MAX_ITEMS=20
M.MAX_TEXT=240
M.MAX_DEPTH=16
M.TIMEOUT=15
M.HOST='raw.githubusercontent.com'
M.BASE='https://'..M.HOST..'/HomenSAI/homensai-gl-mt6000-auto-vpn/main/news/'
M.NEWS_URL=M.BASE..'news.json'
M.LATEST_URL=M.BASE..'latest.json'
M.SOURCE='github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/news'
M.UA='Mozilla/5.0'
M.DOH_HOST='dns.google'
M.DOH_ADDRESS='8.8.8.8'
-- critic -110 H-1: the DoH question of any plain host name (see py doh_url / _NAME)
local function name_ok(n)
  if type(n)~='string' or #n<1 or #n>100 then return false end
  for lab in string.gmatch(n..'.','([^.]*)%.') do
    if #lab<1 or #lab>64 or not string.match(lab,'^[%w%-]+$') or string.sub(lab,1,1)=='-' or string.sub(lab,-1)=='-' then return false end
  end
  return string.sub(n,-1)~='.'
end
function M.doh_url(name)
  if not name_ok(name) then return nil end
  return 'https://'..M.DOH_HOST..'/resolve?name='..name..'&type=A'
end
M.DOH_URL=M.doh_url(M.HOST)
M.EGRESS_FRESH=90
M.KINDS={work=true,ready=true,important=true,info=true}
M.CHANNELS={'stable','alpha'}
M.LINK_PREFIX={'https://github.com/HomenSAI','https://homensai.github.io'}
local STAGE={alpha=0,beta=1,rc=2}
local floor=math.floor

local function num(v) return type(v)=='number' and v==v end
local function null(v) return v==nil or v==json.null end
local function ndigits(s,lo,hi) return s~=nil and #s>=lo and #s<=hi end

-- the UTF-8 rules of the Python decoder (strict, no surrogates, no overlong form) + its replacement character refused -> the character count
local function utf8_count(s)
  local i,n,len=1,0,#s
  while i<=len do
    local c=string.byte(s,i)
    local need,lo,hi
    if c<0x80 then need=0
    elseif c>=0xC2 and c<=0xDF then need=1;lo,hi=0x80,0xBF
    elseif c==0xE0 then need=2;lo,hi=0xA0,0xBF
    elseif c==0xED then need=2;lo,hi=0x80,0x9F
    elseif c>=0xE1 and c<=0xEF then need=2;lo,hi=0x80,0xBF
    elseif c==0xF0 then need=3;lo,hi=0x90,0xBF
    elseif c>=0xF1 and c<=0xF3 then need=3;lo,hi=0x80,0xBF
    elseif c==0xF4 then need=3;lo,hi=0x80,0x8F
    else return nil end
    if need>0 then
      local c2=string.byte(s,i+1)
      if c2==nil or c2<lo or c2>hi then return nil end
      for k=2,need do
        local ck=string.byte(s,i+k)
        if ck==nil or ck<0x80 or ck>0xBF then return nil end
      end
      if c==0xEF and c2==0xBF and string.byte(s,i+2)==0xBD then return nil end  -- U+FFFD (the Python reader's replaced byte)
    end
    i=i+need+1
    n=n+1
  end
  return n
end
M.utf8_count=utf8_count

function M.version_key(v)
  if type(v)~='string' or #v>40 then return nil end
  local a,b,c,rest=string.match(v,'^(%d+)%.(%d+)%.(%d+)(.*)$')
  if not (ndigits(a,1,4) and ndigits(b,1,4) and ndigits(c,1,4)) then return nil end
  local st,sn,rev=3,0,0
  if rest~='' then
    local s1,s2,r2=string.match(rest,'^%-(%a+)(%d+)(.*)$')
    if s1 then
      if STAGE[s1]==nil or not ndigits(s2,1,4) then return nil end
      st,sn=STAGE[s1],tonumber(s2)
      rest=r2
    end
    if rest~='' then
      local r=string.match(rest,'^%-(%d+)$')
      if not ndigits(r,1,5) then return nil end
      rev=tonumber(r)
    end
  end
  return {tonumber(a),tonumber(b),tonumber(c),st,sn,rev}
end
local function kcmp(x,y)
  for i=1,6 do
    if x[i]<y[i] then return -1 end
    if x[i]>y[i] then return 1 end
  end
  return 0
end
function M.version_cmp(a,b)
  local ka,kb=M.version_key(a),M.version_key(b)
  if ka==nil or kb==nil then return nil end
  return kcmp(ka,kb)
end

function M.range_parse(spec)
  if null(spec) or spec=='' then return {'all'} end
  if type(spec)~='string' or #spec>90 then return nil end
  if string.sub(spec,1,2)=='>=' then
    local v=string.sub(spec,3)
    if M.version_key(v)~=nil then return {'ge',v} end
    return nil
  end
  if string.sub(spec,1,1)=='<' then
    local v=string.sub(spec,2)
    if M.version_key(v)~=nil then return {'lt',v} end
    return nil
  end
  local i=string.find(spec,'..',1,true)
  if i then
    local a,b=string.sub(spec,1,i-1),string.sub(spec,i+2)
    if M.version_key(a)~=nil and M.version_key(b)~=nil and M.version_cmp(a,b)<=0 then return {'in',a,b} end
  end
  return nil
end

function M.in_range(spec,installed)
  local r=M.range_parse(spec)
  if r==nil then return false end
  if r[1]=='all' then return true end
  if M.version_key(installed)==nil then return false end
  if r[1]=='lt' then return M.version_cmp(installed,r[2])<0 end
  if r[1]=='ge' then return M.version_cmp(installed,r[2])>=0 end
  return M.version_cmp(installed,r[2])>=0 and M.version_cmp(installed,r[3])<=0
end

local function dim(y,m)
  if m==2 then return (y%4==0 and (y%100~=0 or y%400==0)) and 29 or 28 end
  if m==4 or m==6 or m==9 or m==11 then return 30 end
  return 31
end
local function ymd_ok(y,m,d) return y>=1970 and y<=2999 and m>=1 and m<=12 and d>=1 and d<=dim(y,m) end
function M.date_ok(s)
  if type(s)~='string' then return false end
  local y,mo,d,h,mi,se=string.match(s,'^(%d%d%d%d)%-(%d%d)%-(%d%d)T(%d%d):(%d%d):(%d%d)Z$')
  if not y then return false end
  return ymd_ok(tonumber(y),tonumber(mo),tonumber(d)) and tonumber(h)<=23 and tonumber(mi)<=59 and tonumber(se)<=59
end
function M.day_ok(s)
  if type(s)~='string' then return false end
  local y,mo,d=string.match(s,'^(%d%d%d%d)%-(%d%d)%-(%d%d)$')
  return y~=nil and ymd_ok(tonumber(y),tonumber(mo),tonumber(d))
end

function M.link_ok(s)
  if type(s)~='string' or #s>300 then return false end
  for _,p in ipairs(M.LINK_PREFIX) do
    if s==p then return true end
    if string.sub(s,1,#p+1)==p..'/' then
      local rest=string.sub(s,#p+2)
      return not string.find(rest,'..',1,true) and string.match(rest,'^[%w%._~/#%?=&%+%-]*$')~=nil
    end
  end
  return false
end

function M.text_ok(s)
  if type(s)~='string' or s=='' then return false end
  if string.find(s,'[%z\1-\31\127<>]') or not string.find(s,'[^ ]') then return false end
  local n=utf8_count(s)
  return n~=nil and n>0 and n<=M.MAX_TEXT
end

local function str_or_empty(v) if null(v) then return '' end;return v end

function M.clean_item(x)
  if type(x)~='table' then return nil end
  local iid,kind,date=x.id,x.kind,x.date
  if type(iid)~='string' or #iid>64 or not string.match(iid,'^[%w%._%-]+$') or type(kind)~='string' or not M.KINDS[kind] or not M.date_ok(date) then return nil end
  local ver=str_or_empty(x.version)
  if type(ver)~='string' or (ver~='' and M.version_key(ver)==nil) then return nil end
  local rng=str_or_empty(x['for'])
  if type(rng)~='string' or M.range_parse(rng)==nil then return nil end
  local ch=str_or_empty(x.channel)
  if ch~='' and ch~='stable' and ch~='alpha' then return nil end
  local link=str_or_empty(x.link)
  if type(link)~='string' or (link~='' and not M.link_ok(link)) then return nil end
  local untl=str_or_empty(x['until'])
  if type(untl)~='string' or (untl~='' and not M.day_ok(untl)) then return nil end
  local tx=x.text
  if type(tx)~='table' then return nil end
  local text={}
  for _,lang in ipairs({'ru','en'}) do
    local v=tx[lang]
    if null(v) or v=='' then text[lang]=''
    elseif M.text_ok(v) then text[lang]=v
    else return nil end
  end
  if text.ru=='' and text.en=='' then return nil end
  local out={id=iid,kind=kind,date=date,version=ver,channel=ch,text=text,link=link}
  out['for']=rng;out['until']=untl
  return out
end

local function depth_ok(body)
  local depth,instr,esc=0,false,false
  for i=1,#body do
    local c=string.byte(body,i)
    if instr then
      if esc then esc=false
      elseif c==92 then esc=true
      elseif c==34 then instr=false end
    elseif c==34 then instr=true
    elseif c==91 or c==123 then
      depth=depth+1
      if depth>M.MAX_DEPTH then return false end
    elseif c==93 or c==125 then depth=depth-1 end
  end
  return true
end
M.depth_ok=depth_ok

local function is_array(t)
  if type(t)~='table' then return false end
  local n=0
  for _ in pairs(t) do n=n+1 end
  return n==#t
end

local function decode(body)
  if type(body)~='string' then return nil,'format' end
  if #body>M.MAX_BYTES then return nil,'size' end
  if utf8_count(body)==nil or not depth_ok(body) then return nil,'format' end
  local ok,x=pcall(json.decode,body)
  if not ok or type(x)~='table' or is_array(x) and next(x)~=nil then return nil,'format' end
  if not num(x.v) or x.v~=M.VERSION then return nil,'format' end
  return x,nil
end

function M.parse_news(body)
  local x,why=decode(body)
  if x==nil then return nil,why,0 end
  local items=x.items
  if not is_array(items) then return nil,'format',0 end
  local out,seen={},{}
  local n=math.min(#items,M.MAX_ITEMS)
  for i=1,n do
    local c=M.clean_item(items[i])
    if c~=nil and not seen[c.id] then seen[c.id]=true;out[#out+1]=c end
  end
  return {v=M.VERSION,updated=M.date_ok(x.updated) and x.updated or '',items=out},nil,n
end

function M.clean_channel(x)
  if type(x)~='table' then return nil end
  local ver,tag,date,link=x.version,x.tag,x.date,x.link
  if M.version_key(ver)==nil or type(tag)~='string' or #tag>64 or not string.match(tag,'^[%w%._%-]+$')
    or not (M.day_ok(date) or M.date_ok(date)) or not M.link_ok(link) then return nil end
  local sha,sig=x.sha256,x.sig
  if sha=='' then sha=nil end  -- the stored form: '' = none (see py)
  if sig=='' then sig=nil end
  if not null(sha) and (type(sha)~='string' or #sha~=64 or not string.match(sha,'^%x+$')) then return nil end
  if not null(sig) and (type(sig)~='string' or #sig>4096 or not string.match(sig,'^[%w%+/=%._:%-]+$')) then return nil end
  return {version=ver,tag=tag,date=date,link=link,sha256=null(sha) and '' or string.lower(sha),sig=null(sig) and '' or sig}
end

function M.parse_latest(body)
  local x,why=decode(body)
  if x==nil then return nil,why end
  local ch=x.channels
  if type(ch)~='table' or (is_array(ch) and next(ch)~=nil) then return nil,'format' end
  local out={}
  for _,name in ipairs(M.CHANNELS) do
    local c=M.clean_channel(ch[name])
    if c~=nil then out[name]=c end
  end
  return {v=M.VERSION,updated=M.date_ok(x.updated) and x.updated or '',channels=out},nil
end

function M.allowed(setting)
  if setting==1 then return {'stable','alpha'} end
  return {'stable'}
end
local function allowed_has(setting,ch) for _,x in ipairs(M.allowed(setting)) do if x==ch then return true end end;return false end

function M.update_for(latest,installed,setting)
  local ik=M.version_key(installed)
  local chans=type(latest)=='table' and latest.channels or nil
  if ik==nil or type(chans)~='table' then return nil end
  local best,bk
  for _,name in ipairs(M.allowed(setting)) do
    local c=chans[name]
    local k=type(c)=='table' and M.version_key(c.version) or nil
    if k~=nil and kcmp(k,ik)>0 and (bk==nil or kcmp(k,bk)>0) then
      best={channel=name}
      for kk,vv in pairs(c) do if kk~='channel' then best[kk]=vv end end
      bk=k
    end
  end
  return best
end

function M.show_items(news,installed,setting,day)
  local items=type(news)=='table' and news.items or nil
  local out={}
  for _,it in ipairs(type(items)=='table' and items or {}) do
    local keep=type(it)=='table'
    if keep and type(it['until'])=='string' and it['until']~='' and type(day)=='string' and day>it['until'] then keep=false end
    if keep and not M.in_range(it['for'] or '',installed) then keep=false end
    if keep and it.kind=='ready' then
      if type(it.channel)=='string' and it.channel~='' and not allowed_has(setting,it.channel) then keep=false end
      local c=M.version_cmp(it.version,installed)
      if c~=nil and c<=0 then keep=false end
    end
    if keep then out[#out+1]=it end
  end
  return out
end

function M.etag_ok(s)
  if type(s)~='string' then return false end
  local inner=string.match(s,'^W/"([%w%._:%+/=%-]+)"$') or string.match(s,'^"([%w%._:%+/=%-]+)"$')
  return inner~=nil and #inner<=128
end

function M.http_split(out)
  if type(out)~='string' then return nil,nil,nil end
  local i=string.find(out,'\r\n\r\n',1,true)
  if i==nil or i-1>M.HDR_MAX then return nil,nil,nil end
  local head=string.sub(out,1,i-1)
  local first=string.match(head,'^([^\r]*)')
  local st=string.match(first,'^HTTP/[%d%.]+ (%d%d%d)$') or string.match(first,'^HTTP/[%d%.]+ (%d%d%d) ')
  local ver=string.match(first,'^HTTP/([%d%.]+) ')
  if st==nil or ver==nil or #ver>3 then return nil,nil,nil end
  local etag=nil
  for ln in string.gmatch(string.sub(head,#first+3)..'\r\n','([^\r]*)\r\n') do
    local k,v=string.match(ln,'^([^:]*):(.*)$')
    if k and string.lower((string.gsub(k,'^[ \t]+',''):gsub('[ \t]+$','')))=='etag' then
      v=string.gsub(string.gsub(v,'^[ \t]+',''),'[ \t]+$','')
      etag=M.etag_ok(v) and v or nil
    end
  end
  return tonumber(st),etag,string.sub(out,i+4)
end

function M.public_ipv4(s)
  if type(s)~='string' then return false end
  local q={string.match(s,'^(%d+)%.(%d+)%.(%d+)%.(%d+)$')}
  if #q~=4 then return false end
  for i=1,4 do
    if #q[i]>3 or (#q[i]>1 and string.sub(q[i],1,1)=='0') then return false end
    q[i]=tonumber(q[i])
    if q[i]>255 then return false end
  end
  local a,b,c=q[1],q[2],q[3]
  if a==0 or a==10 or a==127 or a>=224 then return false end
  if (a==100 and b>=64 and b<=127) or (a==169 and b==254) or (a==172 and b>=16 and b<=31) or (a==192 and b==168) then return false end
  if (a==192 and b==0 and (c==0 or c==2)) or (a==198 and (b==18 or b==19)) or (a==198 and b==51 and c==100) or (a==203 and b==0 and c==113) then return false end
  return true
end

function M.doh_address(body)
  if type(body)~='string' or #body>M.MAX_BYTES or not depth_ok(body) then return nil end
  local ok,x=pcall(json.decode,body)
  if not ok or type(x)~='table' or not num(x.Status) or x.Status~=0 or type(x.Answer)~='table' then return nil end
  for _,a in ipairs(x.Answer) do
    if type(a)=='table' and num(a.type) and a.type==1 and M.public_ipv4(a.data) then return a.data end
  end
  return nil
end

function M.egress_pick(data,now)
  local function fresh(v) return num(v) and v<=now+5 and now-v<=M.EGRESS_FRESH end
  if type(data)~='table' or type(data.devs)~='table' or not fresh(data.up) then return nil end
  for _,e in ipairs(data.devs) do
    if type(e)=='table' and type(e.dev)=='string' and string.match(e.dev,'^ov[wo]%d%d?$') and fresh(e.ok) then return e.dev end
  end
  return nil
end

function M.gl_dev(text)
  if type(text)~='string' or #text>65536 then return nil end
  local ok,x=pcall(json.decode,text)
  if not ok or type(x)~='table' or x.up~=true then return nil end
  local d=type(x.l3_device)=='string' and x.l3_device or x.device
  if type(d)=='string' and #d>=1 and #d<=15 and string.match(d,'^[%w_%.%-]+$') then return d end
  return nil
end

function M.fetch_argv(dev,url,ip,etag)
  local argv={'curl','-q','-sS','--http1.1','--proto','=https','--max-redirs','0','--connect-timeout','8','-m',tostring(M.TIMEOUT),
    '--max-filesize',tostring(M.MAX_BYTES),'-4','--interface','if!'..dev,'--resolve',M.HOST..':443:'..ip,'-A',M.UA,'-D','-'}
  if M.etag_ok(etag) then argv[#argv+1]='-H';argv[#argv+1]='If-None-Match: '..etag end
  argv[#argv+1]=url
  return argv
end

function M.doh_argv(dev,name)  -- critic -110 H-1 / L-1: any plain host name, `if!<dev>`, IPv4 (see py)
  local url=M.doh_url(name==nil and M.HOST or name)
  if url==nil then return nil end
  return {'curl','-q','-sS','--http1.1','--proto','=https','--max-redirs','0','--connect-timeout','5','-m','8',
    '--max-filesize',tostring(M.MAX_BYTES),'-4','--interface','if!'..dev,'--resolve',M.DOH_HOST..':443:'..M.DOH_ADDRESS,'-A',M.UA,
    '-H','Accept: application/dns-json',url}
end

function M.due(st,now,by)
  st=type(st)=='table' and st or {}
  local run=st.run
  if num(run) and now-run>=0 and now-run<M.RUN_STALE then return false,floor(M.RUN_STALE-(now-run))+1 end
  if by=='owner' then
    local own=st.own
    if num(own) and now-own>=0 and now-own<M.CHECK_GAP then return false,floor(M.CHECK_GAP-(now-own))+1 end
    return true,0
  end
  local last=st.u
  if not num(last) or now<last then return true,0 end
  local gap=(st.why=='no-vpn') and M.RETRY_NOVPN or M.EVERY
  if now-last>=gap then return true,0 end
  return false,floor(gap-(now-last))+1
end

function M.today(wall)
  if not num(wall) or wall<1577836800 then return nil end
  return os.date('!%Y-%m-%d',floor(wall))
end

return M
