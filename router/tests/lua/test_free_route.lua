-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- test_free_route.lua: lua/free_route.lua against router/tests/free_route_cases.json (exact, the same cases as
-- test_free_route.py). Own small JSON reader/writer: null -> canon.null, arrays/objects marked by canon.array/object.
local here=((arg and arg[0]) or ''):match('^(.*)/[^/]*$') or '.'
local root=here..'/../..'
package.path=root..'/files/usr/lib/homensai-vpn/lua/?.lua;'..package.path
local canon=require('canon')
local free_route=require('free_route')
local NULL=canon.null

local function utf8(c)
  if c<0x80 then return string.char(c) end
  if c<0x800 then return string.char(0xC0+math.floor(c/64),0x80+c%64) end
  if c<0x10000 then return string.char(0xE0+math.floor(c/4096),0x80+math.floor(c/64)%64,0x80+c%64) end
  return string.char(0xF0+math.floor(c/262144),0x80+math.floor(c/4096)%64,0x80+math.floor(c/64)%64,0x80+c%64)
end

local ESC={['"']='"',['\\']='\\',['/']='/',b='\b',f='\f',n='\n',r='\r',t='\t'}

local function decode(text)
  local pos=1
  local function ws() pos=text:find('[^ \t\r\n]',pos) or #text+1 end
  local function str()
    pos=pos+1
    local out={}
    while true do
      local c=text:sub(pos,pos)
      if c=='' then error('unterminated string') end
      if c=='"' then pos=pos+1;break end
      if c=='\\' then
        local e=text:sub(pos+1,pos+1)
        if e=='u' then
          local code=tonumber(text:sub(pos+2,pos+5),16);pos=pos+6
          if code>=0xD800 and code<=0xDBFF and text:sub(pos,pos+1)=='\\u' then
            local low=tonumber(text:sub(pos+2,pos+5),16);pos=pos+6
            code=0x10000+(code-0xD800)*0x400+(low-0xDC00)
          end
          out[#out+1]=utf8(code)
        else out[#out+1]=ESC[e];pos=pos+2 end
      else out[#out+1]=c;pos=pos+1 end
    end
    return table.concat(out)
  end
  local value
  function value()
    ws()
    local c=text:sub(pos,pos)
    if c=='{' then
      local t=canon.object({});pos=pos+1;ws()
      if text:sub(pos,pos)=='}' then pos=pos+1;return t end
      while true do
        ws();local k=str();ws();pos=pos+1
        t[k]=value();ws()
        local d=text:sub(pos,pos);pos=pos+1
        if d=='}' then return t end
      end
    elseif c=='[' then
      local t=canon.array({});pos=pos+1;ws()
      if text:sub(pos,pos)==']' then pos=pos+1;return t end
      while true do
        t[#t+1]=value();ws()
        local d=text:sub(pos,pos);pos=pos+1
        if d==']' then return t end
      end
    elseif c=='"' then return str()
    elseif text:sub(pos,pos+3)=='true' then pos=pos+4;return true
    elseif text:sub(pos,pos+4)=='false' then pos=pos+5;return false
    elseif text:sub(pos,pos+3)=='null' then pos=pos+4;return NULL end
    local s,e=text:find('^-?%d+%.?%d*[eE]?[-+]?%d*',pos)
    if not s then error('bad JSON at '..pos) end
    pos=e+1
    return tonumber(text:sub(s,e))
  end
  return value()
end

local function encode(v)
  if v==nil or v==NULL then return 'null' end
  local tv=type(v)
  if tv=='boolean' then return tostring(v) end
  if tv=='number' then
    if v%1==0 then return string.format('%d',v) end
    return string.format('%.17g',v)
  end
  if tv=='string' then return string.format('%q',v) end
  if tv=='table' then
    if canon.is_array(v) or (#v>0 and not canon.is_object(v)) then
      local parts={}
      for i=1,#v do parts[i]=encode(v[i]) end
      return '['..table.concat(parts,',')..']'
    end
    local keys={}
    for k in pairs(v) do if type(k)=='string' then keys[#keys+1]=k end end
    table.sort(keys)
    local parts={}
    for i,k in ipairs(keys) do parts[i]=string.format('%q',k)..':'..encode(v[k]) end
    return '{'..table.concat(parts,',')..'}'
  end
  return '?'..tv
end

local stream=assert(io.open(root..'/tests/free_route_cases.json','rb'))
local text=stream:read('*a');stream:close()
local cases=decode(text).cases
local fails,count=0,0
for _,case in ipairs(cases) do
  count=count+1
  local ok,got=pcall(free_route.plan,case.lane,case.measured,case.settings,case.now)
  local want=encode(case.expect)
  local have=ok and encode(got) or ('error: '..tostring(got))
  if have~=want then
    fails=fails+1
    io.stderr:write('FAIL ',case.name,'\n  want ',want,'\n  have ',have,'\n')
  end
end
if count<14 then fails=fails+1;io.stderr:write('FAIL fewer than 14 cases\n') end

-- junk never raises
local junk={NULL,true,false,0,1,2,-1,1.5,'','1','x','wan',canon.array({}),canon.object({}),
  canon.array({NULL,7,'x'}),canon.object({protocols=canon.array({canon.object({protocol='wan'})}),pool='x'})}
for _,a in ipairs(junk) do
  for _,b in ipairs(junk) do
    local ok,got=pcall(free_route.plan,a,b,b,a)
    if not ok or type(got)~='table' then fails=fails+1;io.stderr:write('FAIL junk raised: ',tostring(got),'\n') end
  end
end

if fails>0 then io.stderr:write(fails,' failure(s)\n');os.exit(1) end
print('test_free_route.lua: '..count..' tests OK')
