-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a13-162: the router's Lua (5.1 with LNUM, int32 integers) raises «integer expected, got number» when %d / %i / %u / %x / %X meets a
-- number outside int32 or with a fraction. Stand MT6000 28.12.2026: the uptime passed 2^31 ms (24.85 days) and every write of the stick
-- journal failed from that second on, silently. string.format is made safe HERE, once, before any module keeps a local copy of it:
-- require this file first in every entry script. A call that works is untouched; only a failed one is rewritten (the value truncated
-- towards zero, as Lua 5.1 on a PC does).
-- The same file is homensai-vpn/lua/fmt_safe.lua (a test keeps the two equal).
if rawget(string,'hv_fmt_on') then return true end
-- the native pcall / select are kept: hv_core replaces the global pcall inside its tasks (a coroutine per call)
local raw,floor,ceil,unpack_,pcall,select=string.format,math.floor,math.ceil,unpack,pcall,select
local TOP,LOW=2147483647,-2147483648

local function trunc(v) local r=v<0 and ceil(v) or floor(v);if r==0 then return 0 end;return r end  -- never -0

local function hex(v,upper)  -- 0 <= v < 2^53
  local hi,lo=floor(v/16777216),v%16777216
  local s=hi>0 and (raw('%x',hi)..raw('%06x',lo)) or raw('%x',lo)
  if upper then s=string.upper(s) end
  return s
end

local function number_text(mods,c,v)  -- %d / %i / %u / %x / %X of a whole number past int32, the flags of C
  local flags,width,dot,prec=string.match(mods,'^([-+ #0]*)(%d*)(%.?)(%d*)$')
  if not flags then return nil end
  local sign,digits,prefix='','',''
  if c=='x' or c=='X' then
    digits=hex(v,c=='X')
    if string.find(flags,'#',1,true) and v~=0 then prefix=c=='X' and '0X' or '0x' end
  else
    digits=raw('%.0f',v<0 and -v or v)
    sign=v<0 and '-' or (string.find(flags,'+',1,true) and '+' or (string.find(flags,' ',1,true) and ' ' or ''))
  end
  if dot=='.' and #digits<(tonumber(prec) or 0) then digits=string.rep('0',tonumber(prec)-#digits)..digits end
  local pad=(tonumber(width) or 0)-#sign-#prefix-#digits
  if pad<=0 then return sign..prefix..digits end
  if string.find(flags,'-',1,true) then return sign..prefix..digits..string.rep(' ',pad) end
  if dot=='' and string.find(flags,'0',1,true) then return sign..prefix..string.rep('0',pad)..digits end
  return string.rep(' ',pad)..sign..prefix..digits
end

local function safe(fmt,...)
  local n=select('#',...)
  local args={...}
  local k=0
  local out=string.gsub(fmt,'%%([-+ #0]*%d*%.?%d*)([%a%%])',function(mods,c)
    if c=='%' and mods=='' then return nil end
    k=k+1
    local v=args[k]
    local int=c=='d' or c=='i' or c=='u'
    if not int and c~='x' and c~='X' then return nil end
    v=tonumber(v)
    if v==nil or v~=v or (v<=TOP and v>=LOW and v==floor(v)) or v>=9007199254740992 or v<=-9007199254740992 then return nil end
    if not int and v<0 then return nil end
    local text=number_text(mods,c,trunc(v))
    if text==nil then return nil end
    args[k]=text
    return '%s'
  end)
  return raw(out,unpack_(args,1,n))
end

function string.format(fmt,...)
  local ok,res=pcall(raw,fmt,...)
  if ok then return res end
  local ok2,res2=pcall(safe,fmt,...)
  if ok2 then return res2 end
  error(res,2)
end
string.hv_fmt_on=true
return true
