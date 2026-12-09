-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module: read-only reader of `uci -q show <config>` text. Python twin: py/ov_uci.py (the reference; same rules).
-- M.parse_show(text) -> sections, bad   (sections in file order: {['.name']=, ['.type']=, option=string|{strings}})
local M={}

local function name_ok(s) return type(s)=='string' and #s>=1 and #s<=64 and string.find(s,'^[A-Za-z0-9_]+$')~=nil end

-- a72c B2: `uci show` of GL 4.11.0 prints anonymous sections as config.@type[n]: they get the id anon_<type>_<n> (py twin: section_id)
local function section_id(token)
  if name_ok(token) then return token end
  local t,n=string.match(token,'^@([A-Za-z0-9_]+)%[([0-9]+)%]$')
  if t and #t>=1 and #t<=40 and #n>=1 and #n<=6 then return 'anon_'..t..'_'..tostring(tonumber(n)) end
  return nil
end
M.section_id=section_id

-- uci show value text -> list of words (quotes removed, \' -> ')
local function words(raw)
  local out,cur,inq,had,i={},{},false,false,1
  local n=#raw
  while i<=n do
    local ch=string.sub(raw,i,i)
    if inq then
      if ch=="'" then inq=false else cur[#cur+1]=ch end
    elseif ch=="'" then inq=true;had=true
    elseif ch=='\\' and i<n then i=i+1;cur[#cur+1]=string.sub(raw,i,i);had=true
    elseif ch==' ' then
      if had or #cur>0 then out[#out+1]=table.concat(cur) end
      cur,had={},false
    else cur[#cur+1]=ch end
    i=i+1
  end
  if had or #cur>0 then out[#out+1]=table.concat(cur) end
  return out
end
M.words=words

local function split_dots(key)
  local parts={}
  local start=1
  while true do
    local d=string.find(key,'.',start,true)
    if not d then parts[#parts+1]=string.sub(key,start);break end
    parts[#parts+1]=string.sub(key,start,d-1)
    start=d+1
  end
  return parts
end

function M.parse_show(text)
  local sections,index,bad={},{},0
  if type(text)~='string' then return sections,1 end
  local start=1
  local n=#text
  while start<=n+1 do
    local nl=string.find(text,'\n',start,true)
    local line=nl and string.sub(text,start,nl-1) or string.sub(text,start)
    start=nl and nl+1 or n+2
    if string.sub(line,-1)=='\r' then line=string.sub(line,1,-2) end
    if line~='' then
      local eq=string.find(line,'=',1,true)
      if not eq or eq<=1 then bad=bad+1
      else
        local key,raw=string.sub(line,1,eq-1),string.sub(line,eq+1)
        local parts=split_dots(key)
        local sid=(#parts==2 or #parts==3) and section_id(parts[2]) or nil
        if #parts==2 and sid then
          local w=words(raw)
          if #w~=1 or not name_ok(w[1]) or index[sid] then bad=bad+1
          else
            local sec={['.name']=sid,['.type']=w[1]}
            index[sid]=sec
            sections[#sections+1]=sec
          end
        elseif #parts==3 and sid and index[sid] and name_ok(parts[3]) and string.sub(parts[3],1,1)~='.' then
          local w=words(raw)
          if #w==1 then index[sid][parts[3]]=w[1] else index[sid][parts[3]]=w end
        else bad=bad+1 end
      end
    end
  end
  return sections,bad
end

-- a12-107: one line of a uci FILE -> its words or nil (an open quote; see py _tokens)
local function tokens(line)
  local out,cur,q,had,i={},{},nil,false,1
  local n=#line
  while i<=n do
    local ch=string.sub(line,i,i)
    if q~=nil then
      if ch==q then q=nil
      elseif ch=='\\' and q=='"' and i<n then i=i+1;cur[#cur+1]=string.sub(line,i,i)
      else cur[#cur+1]=ch end
    elseif ch=='"' or ch=="'" then q=ch;had=true
    elseif ch=='\\' and i<n then i=i+1;cur[#cur+1]=string.sub(line,i,i);had=true
    elseif ch==' ' or ch=='\t' then
      if had or #cur>0 then out[#out+1]=table.concat(cur) end
      cur,had={},false
    elseif ch=='#' and not had and #cur==0 then break
    else cur[#cur+1]=ch end
    i=i+1
  end
  if q~=nil then return nil end
  if had or #cur>0 then out[#out+1]=table.concat(cur) end
  return out
end
-- a12-107: /etc/config/<name> (uci file syntax) -> sections, bad in parse_show's shape (see py parse_file)
function M.parse_file(text)
  local sections,counts,bad,sec={},{},0,nil
  if type(text)~='string' then return sections,1 end
  local start,n=1,#text
  while start<=n+1 do
    local nl=string.find(text,'\n',start,true)
    local line=nl and string.sub(text,start,nl-1) or string.sub(text,start)
    start=nl and nl+1 or n+2
    if string.sub(line,-1)=='\r' then line=string.sub(line,1,-2) end
    local w=tokens(line)
    if w==nil then bad=bad+1
    elseif #w>0 then
      if w[1]=='config' and (#w==2 or #w==3) and name_ok(w[2]) then
        local c=counts[w[2]] or 0
        counts[w[2]]=c+1
        local sid
        if #w==2 then sid='anon_'..w[2]..'_'..string.format('%d',c) elseif name_ok(w[3]) then sid=w[3] end
        if sid==nil then sec=nil;bad=bad+1
        else sec={['.name']=sid,['.type']=w[2]};sections[#sections+1]=sec end
      elseif (w[1]=='option' or w[1]=='list') and #w==3 and sec~=nil and name_ok(w[2]) then
        if w[1]=='option' then sec[w[2]]=w[3]
        else
          local v=sec[w[2]]
          local l={}
          if type(v)=='table' then for _,x in ipairs(v) do l[#l+1]=x end elseif type(v)=='string' then l[1]=v end
          l[#l+1]=w[3]
          sec[w[2]]=l
        end
      else bad=bad+1 end
    end
  end
  return sections,bad
end

function M.one(v)
  if type(v)=='table' then v=v[1] end
  if type(v)=='string' then return v end
  return nil
end

function M.many(v)
  if type(v)=='string' then return {v} end
  local out={}
  if type(v)=='table' then for _,x in ipairs(v) do if type(x)=='string' then out[#out+1]=x end end end
  return out
end

function M.find(sections,name)
  for _,s in ipairs(sections) do if s['.name']==name then return s end end
  return nil
end
return M
