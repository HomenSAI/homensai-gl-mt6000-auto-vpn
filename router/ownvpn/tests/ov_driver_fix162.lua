-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a13-162: the Lua side of test_ov_fix162.py. argv = lua dir, mode; stdin = JSON; stdout = JSON
package.path=arg[1]..'/?.lua;'..package.path
local json=require('cjson')
if arg[2]=='fmt' then
  -- the router's Lua (LNUM): %d / %i / %u / %x / %X refuse a number outside int32 or with a fraction
  local raw=string.format
  function string.format(fmt,...)
    local k,args=0,{...}
    for mods,c in string.gmatch(fmt,'%%([-+ #0]*%d*%.?%d*)([%a%%])') do
      if not (c=='%' and mods=='') then
        k=k+1
        local v=tonumber(args[k])
        if string.find('diuxX',c,1,true) and v and (v>2147483647 or v<-2147483648 or v~=math.floor(v)) then error('integer expected, got number',2) end
      end
    end
    return raw(fmt,...)
  end
  local before=pcall(string.format,'%013d',2224027000)
  require('ov_fmt')
  local out={before=before}
  for i,t in ipairs({{'%013d-%06d.json',2224027000,7},{'%d|%d|%d|%5d|%-5d|%05d',3000000000,-3000000000,1.9,42,7,-3},
      {'%08x %X %x',3735928559,4294967295,255},{'%%d %s %d %%','a',3000000000},{'%d','12'}}) do
    local ok,r=pcall(string.format,unpack(t))
    out['t'..i]=ok and r or 'ERR'
  end
  out.bad=pcall(string.format,'%d','zz')
  local f='%d';out.method=f:format(5000000000)
  out.flags=string.format('%#010x|%+d|%-12d|%013d|%12.10d|%-10X',3735928559,3000000000,3000000000,-3000000000,7.5,3735928559)
  local UB=require('ov_usb')
  out.batch=UB.batch_name(2224027.5,3);out.batch_ok=UB.batch_ok(out.batch)
  io.write(json.encode(out))
else
  local W=require('ov_watch')
  local book,out={},{}
  for _,s in ipairs(json.decode(io.read('*a'))) do
    local k=s[1]
    if k=='parse' then
      local r=W.parse(s[2]);out[#out+1]=r and {r.round,r.loc or ''} or {'nil'}
    elseif k=='step' then  -- [channel, tid, key, round, now]
      local res=s[5]~='nil' and {round=s[5]} or nil
      out[#out+1]={W.step(book,s[2],s[3],s[4],res,s[6]) or '',W.lost(book,s[2],s[3],s[4],s[6])}
    elseif k=='watch' then  -- [channel, tid, key, round, now] -> the tunnel is watched
      book.w=book.w or {}
      W.step(book.w,s[2],s[3],s[4],s[5]~='nil' and {round=s[5]} or nil,s[6])
      out[#out+1]={book.w.tun[s[3]].watch==true}
    elseif k=='count' then out[#out+1]={W.nft_count(s[2]) or -1}
    elseif k=='script' then out[#out+1]={W.script(s[2],s[3],s[4],s[5]) or ''}
    elseif k=='nft' then out[#out+1]={W.nft_setup(s[2],s[3])}
    end
  end
  io.write(json.encode(out))
end
