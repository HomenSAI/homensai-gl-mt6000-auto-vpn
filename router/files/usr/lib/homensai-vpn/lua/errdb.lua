-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- errdb.lua: the pinned error database on the router (a12-32, owner decision 15.11.2026). Twin of errdb.py: the same
-- compact table (errdb_build.py at package build, from vendor/errors checked against errors.lock), the same rules:
-- an exact former code wins over a family ('PAIR-*'), a longer family over a shorter one. Product codes are not
-- renamed; the table only maps them to the database code and its numeric code (005-AAA-NNN).
-- a12-111 (owner 01.12.2026: «лежит файлом и к ней обращаются по мере работы»): nothing keeps the table in memory. Every answer
-- is ONE pass over the file keeping only the lines of the asked code (record_of); the last M.CACHE answers are remembered
-- (cleared when full). M.parse / M.table stay for the tests and the tools (a full parse, never called by the lookups).
local M={}
M.TABLE='/www/luci-static/resources/homensai-vpn/errdb.txt'
M.FULL='/www/luci-static/resources/homensai-vpn/errdb-full.txt'
M.SITE='https://homensai.github.io/ERROR-DATABASE/errors/'
M.CACHE=64
M.BUFFER=65536  -- the read buffer of one pass (freed when the file is closed)
-- a12-111: the fields of one line of errdb-full.txt (errdb_build.FULL_FIELDS, the same order)
M.FULL_FIELDS={'code','number','status','level','aliases','by','since','status_since',
  'title_ru','title_en','title_uk','title_de','cause_ru','cause_en','cause_uk','cause_de',
  'action_ru','action_en','action_uk','action_de','reason_ru','reason_en'}
local cache={}
local hits,nhits={},0
local function remember(key,value)
  if nhits>=M.CACHE then hits={};nhits=0 end
  if hits[key]==nil then nhits=nhits+1 end
  if value==nil then hits[key]=false else hits[key]=value end
  return value
end

local function split(text,sep)
  local out={};local start=1
  while true do
    local i=string.find(text,sep,start,true)
    if not i then out[#out+1]=string.sub(text,start);return out end
    out[#out+1]=string.sub(text,start,i-1);start=i+1
  end
end

function M.parse(text)
  local exact,family,titles,sup={},{},{},{}
  local ns,prefix='',''
  for line in string.gmatch(text,'[^\n]+') do
    local kind,rest=string.match(line,'^(%S+) (.*)$')
    if kind=='n' then ns,prefix=string.match(rest,'^(%S+) (%S+)')
    elseif kind=='a' then
      local area,number,entries=string.match(rest,'^(%S+) (%S+) ?(.*)$')
      if area and entries~='' then
        for i,entry in ipairs(split(entries,'|')) do
          local found={string.format('%s-%s-%03d',ns,area,i),string.format('%s-%s-%03d',prefix,number,i)}
          for _,alias in ipairs(split(entry,',')) do
            if alias~='' then
              if string.sub(alias,-1)=='*' then family[#family+1]={string.sub(alias,1,-2),found} else exact[alias]=found end
            end
          end
        end
      end
    elseif kind=='t' then
      local code,ru,en=string.match(rest,'^(%S+) ([^|]*)|(.*)$')
      if code then titles[code]={ru=ru,en=en} end
    elseif kind=='s' then  -- a12-70: 's <former code> <former code of the replacement> <RU reason>|<EN reason>'
      local code,by,ru,en=string.match(rest,'^(%S+) (%S+) ([^|]*)|(.*)$')
      if code then sup[code]={by=by,reason={ru=ru,en=en}} end
    end
  end
  table.sort(family,function(a,b) if #a[1]~=#b[1] then return #a[1]>#b[1] end;return a[1]<b[1] end)
  return {exact=exact,family=family,titles=titles,sup=sup}
end

-- M.table(path): the whole parsed table (tests and tools only; the lookups below never build it)
function M.table(path)
  path=path or M.TABLE
  if not cache[path] then
    local f=io.open(path,'rb')
    if not f then return {exact={},family={},titles={},sup={}} end
    local text=f:read('*a');f:close()
    local ok,t=pcall(M.parse,text or '')
    if not ok then return {exact={},family={},titles={},sup={}} end
    cache[path]=t
  end
  return cache[path]
end

local function count_bars(s,j)
  local n=0;local at=string.find(s,'|',1,true)
  while at and at<=j do n=n+1;at=string.find(s,'|',at+1,true) end
  return n
end
local function delim(c) return c=='' or c=='|' or c==',' end

-- record_of(code): {found={db,number} or false, title={ru,en} or false, sup={by,reason} or false} of one former code, ONE pass over
-- the table with the rules of M.parse (an exact code wins over a family, the last exact row wins, a longer family over a shorter
-- one); nil when the table cannot be read. Twin of errdb.py _record.
local function record_of(code,path)
  path=path or M.TABLE
  local key='t\0'..path..'\0'..code
  local hit=hits[key]
  if hit~=nil then return hit or nil end
  local f=io.open(path,'rb')
  if f then f:setvbuf('full',M.BUFFER) end  -- one large read instead of many small ones (transient, freed at close)
  if not f then return nil end
  local exact,fam,flen,title,sup=false,false,-1,false,false
  local ns,prefix='',''
  local head=code..' '
  local starred=string.sub(code,-1)=='*'
  for line in f:lines() do
    local kind=string.sub(line,1,2)
    if kind=='n ' then
      local a,b=string.match(line,'^n (%S+) (%S+)')
      if a then ns,prefix=a,b end
    elseif kind=='a ' then
      local area,number,entries=string.match(line,'^a (%S+) (%S+) ?(.*)$')
      if area and entries~='' then
        if not starred then
          local at=string.find(entries,code,1,true)
          while at do
            local stop=at+#code
            if delim(string.sub(entries,at-1,at-1)) and delim(string.sub(entries,stop,stop)) then
              local i=count_bars(entries,at-1)+1
              exact={string.format('%s-%s-%03d',ns,area,i),string.format('%s-%s-%03d',prefix,number,i)}
            end
            at=string.find(entries,code,at+1,true)
          end
        end
        local star=string.find(entries,'*',1,true)
        while star do
          local start=star
          while start>1 do
            local c=string.sub(entries,start-1,start-1)
            if c=='|' or c==',' then break end
            start=start-1
          end
          local stem=string.sub(entries,start,star-1)
          if delim(string.sub(entries,star+1,star+1)) and #stem>flen and string.sub(code,1,#stem)==stem then
            local i=count_bars(entries,start-1)+1
            flen=#stem;fam={string.format('%s-%s-%03d',ns,area,i),string.format('%s-%s-%03d',prefix,number,i)}
          end
          star=string.find(entries,'*',star+1,true)
        end
      end
    elseif kind=='t ' and string.sub(line,3,2+#head)==head then
      local ru,en=string.match(string.sub(line,3+#head),'^([^|]*)|(.*)$')
      if ru then title={ru=ru,en=en} end
    elseif kind=='s ' and string.sub(line,3,2+#head)==head then
      local by,ru,en=string.match(string.sub(line,3+#head),'^(%S+) ([^|]*)|(.*)$')
      if by then sup={by=by,reason={ru=ru,en=en}} end
    end
  end
  f:close()
  return remember(key,{found=exact or fam,title=title,sup=sup})
end

-- available(): true when the table is on the router and maps at least one code (stops at the first 'a' row with entries)
function M.available(path)
  local f=io.open(path or M.TABLE,'rb')
  if not f then return false end
  for line in f:lines() do
    local entries=string.match(line,'^a %S+ %S+ (.*)$')
    if entries and string.find(entries,'[^|,]') then f:close();return true end
  end
  f:close()
  return false
end

-- lookup(code) -> database code, numeric code (or nil: unknown code or no table)
function M.lookup(code,path)
  if type(code)~='string' or code=='' then return nil end
  local ok,rec=pcall(record_of,code,path)
  if not ok or not rec or not rec.found then return nil end
  return rec.found[1],rec.found[2]
end

-- superseded(code) (a12-70, owner 22.11.2026): nil for a valid code; for a SUPERSEDED code a table
-- {by=<former code of the replacement>, by_db=<database code or nil>, by_number=<numeric code or nil>, reason={ru=,en=}}.
-- The code is never deleted: old journals still resolve through lookup(). Twin of errdb.py superseded.
function M.superseded(code,path)
  if type(code)~='string' or code=='' then return nil end
  local ok,rec=pcall(record_of,code,path)
  local row=ok and rec and rec.sup
  if not row then return nil end
  local db,number=M.lookup(row.by,path)
  return {by=row.by,by_db=db,by_number=number,reason={ru=row.reason.ru,en=row.reason.en}}
end

-- title(code, lang): the short title in the message language ('ru', else EN), '' when none is known. The 't' row of the table first;
-- a12-111 errdb-final (owner rule 18.11: every Telegram notice = code + numeric code + plain decoding): ANY other code the table maps
-- (a family member too) takes the title of its database record from errdb-full.txt (M.record, defined below: one more pass, only
-- for such a code, cached). Twin of errdb.py title.
function M.title(code,lang,path,full)
  if type(code)~='string' or code=='' then return '' end
  local ok,rec=pcall(record_of,code,path)
  if not ok or not rec then return '' end
  local row=rec.title
  if row then return lang=='ru' and row.ru or row.en end
  if not rec.found then return '' end
  local okw,whole=pcall(M.record,code,path,full)
  if not okw or type(whole)~='table' then return '' end
  local text=lang=='ru' and whole.title_ru or whole.title_en
  if type(text)~='string' then return '' end
  -- the whitespace collapsed like errdb.py (' '.join(text.split()))
  return (string.gsub(string.gsub(text,'%s+',' '),'^ *(.-) *$','%1'))
end

-- a database code VPN-AREA-NNN or a numeric code NNN-NNN-NNN (no former code has these shapes; twin of errdb.py _db_shape)
local function db_shape(code)
  if string.match(code,'^VPN%-%u+%-%d%d%d$') then return true end
  return string.match(code,'^%d%d%d%-%d%d%d%-%d%d%d$')~=nil
end

local function unescape(text)
  return (string.gsub(text,'\\(.)',function(c) if c=='n' then return '\n' end return c end))
end

-- record(code) (a12-111): the whole database record of a database code (VPN-OWN-150), a numeric code (005-015-150) or a former code,
-- read from its ONE line of errdb-full.txt: {field=text} of M.FULL_FIELDS plus url, or nil. UK/DE fall back to EN when empty.
-- Twin of errdb.py record.
function M.record(code,path,full)
  if type(code)~='string' or code=='' then return nil end
  full=full or M.FULL
  local key='r\0'..full..'\0'..(path or M.TABLE)..'\0'..code
  local hit=hits[key]
  if hit~=nil then return hit or nil end
  local want=code
  if not db_shape(code) then
    local db=M.lookup(code,path)
    if not db then return remember(key,nil) end
    want=db
  end
  local f=io.open(full,'rb')
  if f then f:setvbuf('full',M.BUFFER) end
  if not f then return nil end
  local out=nil
  local numeric=string.sub(want,1,4)~='VPN-'
  for line in f:lines() do
    -- only the line of the asked record is split: '<code>\t<number>\t...'
    local tab=string.find(line,'\t',1,true)
    local hit=tab and (numeric and string.sub(line,tab+1,tab+#want+1)==want..'\t' or not numeric and string.sub(line,1,tab-1)==want)
    if hit and string.sub(line,1,4)=='VPN-' then
      local parts=split(line,'\t')
      if parts[1]==want or parts[2]==want then
        if #parts==#M.FULL_FIELDS then
          out={}
          for i,k in ipairs(M.FULL_FIELDS) do out[k]=unescape(parts[i]) end
          for _,k in ipairs({'title','cause','action'}) do
            for _,l in ipairs({'uk','de'}) do if out[k..'_'..l]=='' then out[k..'_'..l]=out[k..'_en'] end end
          end
          out.url=M.SITE..out.code
        end
        break
      end
    end
  end
  f:close()
  return remember(key,out)
end

-- code_line(code, lang) (a12-54, owner 18.11.2026): 'VPN-PAIR-147 (005-001-147) PAIR-OUTSIDE-CHANGE-HELD — <short title>' (database
-- code, numeric code, the former product code, the title in the message language); without a title the line ends after the former
-- code; a code the table does not know is returned as is. Never raises. Twin of errdb.py code_line.
function M.code_line(code,lang,path,full)
  local ok,out=pcall(function()
    local db,number=M.lookup(code,path)
    if not db then return code end
    local text
    local head=db..' ('..number..') '..code
    local sup=M.superseded(code,path)
    if sup then  -- a12-97 E-27 (owner rule 22.11): a superseded code is shown as invalid with its replacement (see errdb.py)
      local by=sup.by..((sup.by_db and sup.by_number) and (' ('..sup.by_db..', '..sup.by_number..')') or '')
      text=(lang=='ru' and 'код недействителен, заменён на ' or 'the code is invalid, replaced by ')..by
    else
      text=M.title(code,lang,path,full)  -- a12-111: every database code has its title (errdb-full.txt when the table has no 't' row)
    end
    if text~='' then return head..' — '..text end
    return head
  end)
  if ok then return out end
  if type(code)=='string' then return code end
  return ''
end

-- label(code, lang): the former name of the report line helper; the owner's format (code_line) since a12-54.
function M.label(code,lang,path,full) return M.code_line(code,lang,path,full) end

return M
