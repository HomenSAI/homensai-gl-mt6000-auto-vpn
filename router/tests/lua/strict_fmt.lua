-- a12-72d: Lua 5.3 emulation of string.format for the test runs. Lua 5.1 (the test image) truncates a fractional '%d' argument silently; the router's
-- Lua raises "bad argument #N to 'format' (number has no integer representation)" and the supervisor crashes (stand 24.11.2026, pair.lua:5010,
-- three crashes, LUA-AUTO-FALLBACK). Usage: local SF=dofile(dir..'/strict_fmt.lua'); SF.install() ... SF.restore(); a whole run: LUA_INIT=@strict_fmt_init.lua.
local M={real=string.format}
local INT={d=true,i=true,c=true,x=true,X=true,o=true,u=true}
function M.strict(fmt,...)
  if type(fmt)=='string' then
    local n,i,len=0,1,#fmt
    while i<=len do
      if fmt:sub(i,i)=='%' then
        local j=i+1
        if fmt:sub(j,j)=='%' then i=j+1
        else
          while j<=len and fmt:sub(j,j):match('[%-%+ #0%d%.]') do j=j+1 end
          n=n+1
          if INT[fmt:sub(j,j)] then
            local v=select(n,...)
            if type(v)=='string' then v=tonumber(v) end
            if type(v)=='number' and (v~=v or v==math.huge or v==-math.huge or v~=math.floor(v) or v>=2^31 or v<-2^31) then  -- a12-73 lab gl411: the firmware Lua 5.1.5 (LNUM int32) raises at 2^31
              error("bad argument #"..(n+1).." to 'format' (number has no integer representation)",2)
            end
          end
          i=j+1
        end
      else i=i+1 end
    end
  end
  return M.real(fmt,...)
end
function M.install() string.format=M.strict end
function M.restore() string.format=M.real end
return M
