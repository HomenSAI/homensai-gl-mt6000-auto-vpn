-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- takeover_journal.lua: a12-41 TAKEOVER JOURNAL (owner task "takeover-gap", 16.11.2026). Millisecond events on BOTH clocks (m monotonic,
-- w wall) of every router change in the takeover path (boot carry -> Auto's confirmation) and a 100 ms sampler of the routing state that
-- runs ONLY inside the takeover window. RAM only, gated (default OFF: nothing written, no behaviour change), bounded, one JSON export
-- per boot. Python twin: takeover_journal.py (same constants, file formats and export shape; read its header for the rules).
-- The monotonic clock here is /proc/uptime (10 ms resolution). Never raises.
pcall(require,'fmt_safe')  -- a13-162: string.format safe beyond int32 (before any module keeps a copy of it)
local M={}
M.DIR='/tmp/homensai-vpn-takeover'
M.FLAG_RAM='/tmp/homensai-vpn-takeover.on'
M.FLAG_FLASH='/etc/homensai-vpn/takeover-debug'
M.EVENTS='events.jsonl'
M.SAMPLES='samples.jsonl'
M.WINDOW='window.json'
M.WINDOW_LOCK='window.d'
M.SAMPLER='sampler.json'
M.SAMPLER_PID='sampler.pid'
M.DROPPED='events.drop'
M.EVENTS_MAX_BYTES=262144
M.SAMPLES_MAX_BYTES=262144
M.LINE_MAX=640
M.DETAIL_MAX=200
M.DROP_MAX=4096
M.TICK_MS=100
M.WINDOW_AFTER_COMMIT=30
M.WINDOW_MAX_MS=300000
M.MAX_TICKS=3000
M.FLAG_CACHE_MS=1000
M.VERSION=1
M.TABLE='5100'
local VERBS={add=1,del=1,delete=1,replace=1,flush=1,change=1,set=1,append=1,insert=1,prepend=1,save=1,restore=1}
local SECRET={['private-key']=1,['preshared-key']=1,psk=1,password=1,['auth-user-pass']=1}

local function exists(path) return os.rename(path,path)==true end
local function read(path,limit)
  local f=io.open(path,'rb');if not f then return '' end
  local t=f:read(limit or 65536) or '';f:close();return t
end
local function shq(s) return "'"..(string.gsub(s,"'",[['\'']])).."'" end
local function safe_dir(path) return type(path)=='string' and string.match(path,'^/[A-Za-z0-9_./-]+$')~=nil and not string.find(path,'..',1,true) end
local function basename(s) return string.match(s,'([^/]*)$') end
local function clean(text,limit)
  text=string.sub(tostring(text),1,limit or M.DETAIL_MAX)
  return (string.gsub(text,'[^\32-\126]','?'))
end
M.clean=clean
local function quote(s)
  return '"'..string.gsub(s,'[\\"]',function(c) return '\\'..c end)..'"'
end
-- flat objects and nil/number/string only; keys sorted; integers as %d (the Python json.dumps(sort_keys, compact) text)
local NULL={}
-- a12-42: '%d' raises on this router's Lua for a wall clock in ms (1.7e12 has no integer representation); '%.0f' formats any whole number
local function fi(v) return string.format('%.0f',v) end
local function enc(v)
  local t=type(v)
  if v==nil or v==NULL then return 'null' end
  if t=='number' then return fi(v) end
  if t=='boolean' then return v and 'true' or 'false' end
  if t=='string' then return quote(v) end
  local keys={}
  for k in pairs(v) do keys[#keys+1]=k end
  table.sort(keys)
  local out={}
  for i,k in ipairs(keys) do out[i]=quote(k)..':'..enc(v[k]) end
  return '{'..table.concat(out,',')..'}'
end
M.enc=enc
function M.checksum(text)
  local h=0
  for i=1,#text do h=(h*31+string.byte(text,i))%4294967296 end
  return h
end
function M.relevant(argv)
  if type(argv)~='table' or #argv==0 then return nil end
  local name=basename(tostring(argv[1]))
  local args={}
  for i=2,#argv do args[#args+1]=tostring(argv[i]) end
  local function has(...) for _,a in ipairs(args) do for _,w in ipairs({...}) do if a==w then return true end end end return false end
  local function first_with(prefix) for _,a in ipairs(args) do if string.sub(a,1,#prefix)==prefix then return true end end return false end
  if name=='ip' then
    local words={}
    for _,a in ipairs(args) do if string.sub(a,1,1)~='-' then words[#words+1]=a end end
    local first=words[1]
    if first~='rule' and first~='route' and first~='link' and first~='addr' and first~='address' and first~='neigh' and first~='tunnel' then return nil end
    for i=1,math.min(4,#words) do if VERBS[words[i]] then return 'ip' end end
    return nil
  end
  if name=='iptables' or name=='ip6tables' then
    if has('-S','-L','-C','-nL','-n','--list','--check','--list-rules') then return nil end
    return 'ipt'
  end
  if name=='iptables-restore' or name=='ip6tables-restore' or name=='ipset' then return 'ipt' end
  if name=='nft' then
    if has('-f','delete','add','flush','insert','replace','create','destroy') then return 'nft' end
    return nil
  end
  if name=='killall' or name=='pkill' or name=='kill' then
    local hit=false
    for _,a in ipairs(args) do if string.find(a,'dnsmasq',1,true) then hit=true end end
    if hit or first_with('-HUP') or has('-1') then return 'kill' end
    return nil
  end
  if name=='conntrack' then if has('-D','-F','--delete','--flush') then return 'conntrack' end return nil end
  if name=='ifup' or name=='ifdown' then return 'ifup' end
  if name=='ubus' then
    local text=table.concat(args,' ')
    if string.find(text,'network.interface',1,true) then
      for w in string.gmatch(text,'%S+') do
        if w=='up' or w=='down' or w=='remove' or w=='add_device' or w=='notify_proto' then return 'ubus' end
      end
    end
    return nil
  end
  if name=='rtp2.sh' or name=='fw3' or name=='setup_instance' then return 'script' end
  if name=='dnsmasq' then return 'dnsmasq' end
  if name=='wg' then
    local a=args[1]
    if a=='set' or a=='setconf' or a=='addconf' or a=='syncconf' then return 'wg' end
    return nil
  end
  if string.sub(tostring(argv[1]),1,12)=='/etc/init.d/' then
    local a=args[1]
    if a=='start' or a=='stop' or a=='restart' or a=='reload' or a=='enable' or a=='disable' then return 'initd' end
    return nil
  end
  if name=='sh' or name=='ash' or name=='bash' then
    local text=table.concat(args,' ')
    if string.find(text,'dnsmasq',1,true) or string.find(text,'ip -4 rule',1,true) or string.find(text,'ip -4 route',1,true)
      or string.find(text,'iptables',1,true) or string.find(text,'nft ',1,true) or string.find(text,'conntrack',1,true) then return 'sh' end
    return nil
  end
  return nil
end
function M.argv_text(argv)
  local out={};local hide=false
  for _,a in ipairs(argv) do
    a=tostring(a)
    if hide then out[#out+1]='<hidden>';hide=false
    else
      out[#out+1]=a
      if SECRET[(string.gsub(a,'^%-+',''))] then hide=true end
    end
  end
  return clean(table.concat(out,' '))
end
local function mkdir(path)
  if exists(path) then return true end
  local ok,nfs=pcall(require,'nixio.fs')
  if ok and type(nfs)=='table' and nfs.mkdirr then return nfs.mkdirr(path)~=nil end
  if not safe_dir(path) then return false end
  return os.execute('mkdir -p '..shq(path)..' 2>/dev/null')==0
end
local function list(path)
  local out={}
  local ok,nfs=pcall(require,'nixio.fs')
  if ok and type(nfs)=='table' and nfs.dir then
    local dok,iter=pcall(nfs.dir,path)
    if dok and iter then for n in iter do out[#out+1]=n end end
    return out
  end
  if not safe_dir(path) then return out end
  local h=io.popen('ls -1A '..shq(path)..' 2>/dev/null')
  if h then for n in h:lines() do out[#out+1]=n end;h:close() end
  return out
end
local function default_mono()
  local text=read('/proc/uptime',64)
  return (tonumber(string.match(text,'^([0-9.]+)')) or os.clock())*1000
end
local function default_wall()
  local ok,nixio=pcall(require,'nixio')
  if ok and type(nixio)=='table' and nixio.gettimeofday then local s,us=nixio.gettimeofday();return s*1000+math.floor(us/1000) end
  return os.time()*1000
end
local function here()
  local src=debug.getinfo(1,'S').source
  return string.match(src,'^@(.*)/[^/]*$') or '.'
end

local J={}
J.__index=J
-- opts: dir, mono() ms, wall() ms, flags {paths}, spawn(line), pid, runtime
function M.new(opts)
  opts=opts or {}
  return setmetatable({dir=opts.dir or M.DIR,mono=opts.mono or default_mono,wall=opts.wall or default_wall,
    flags=opts.flags or {M.FLAG_RAM,M.FLAG_FLASH},spawn=opts.spawn,pid=opts.pid or 0,runtime=opts.runtime or 'lua',
    flag_at=nil,flag=nil},J)
end
function J:now() return math.floor(self.mono()),math.floor(self.wall()) end
function J:mode()
  local m=math.floor(self.mono())
  if self.flag_at~=nil and m-self.flag_at>=0 and m-self.flag_at<M.FLAG_CACHE_MS then return self.flag end
  local value=nil
  for _,path in ipairs(self.flags) do
    local f=io.open(path,'rb')
    if f then
      local text=f:read(16) or '';f:close()
      if string.match(text,'^%s*(.-)%s*$')=='full' then value='full';break end
      value=value or 'on'
    end
  end
  self.flag_at=m;self.flag=value
  return value
end
function J:enabled() return self:mode()~=nil end
-- stamp {m,w} or nil when off
function J:t0()
  if not self:enabled() then return nil end
  local m,w=self:now()
  return {m,w}
end
function J:prepare() return mkdir(self.dir) end
function J:append(name,line,limit)
  if not self:prepare() then return false end
  local path=self.dir..'/'..name
  local size=0
  local f=io.open(path,'rb')
  if f then size=f:seek('end') or 0;f:close() end
  if size+#line>limit then
    local dpath=self.dir..'/'..M.DROPPED
    local d=io.open(dpath,'rb');local dsize=0
    if d then dsize=d:seek('end') or 0;d:close() end
    if dsize<M.DROP_MAX then
      local w=io.open(dpath,'ab');if w then w:write(string.sub(name,1,1));w:close() end
    end
    return false
  end
  local w=io.open(path,'ab');if not w then return false end
  local ok=w:write(line)~=nil;w:close()
  return ok
end
function J:atomic(name,text)
  if not self:prepare() then return false end
  local path=self.dir..'/'..name
  local f=io.open(path..'.tmp','wb');if not f then return false end
  local ok=f:write(text)~=nil;f:close()
  if not ok or not os.rename(path..'.tmp',path) then os.remove(path..'.tmp');return false end
  return true
end
-- a12-42: a dead journal must not be silent: the first error of this process is one system log line (the pcalls below swallow it)
M.failures=0
function M.failed(where,err)
  M.failures=M.failures+1
  if M.failures>1 then return end
  pcall(function() require('durable').log('TAKEOVER-JOURNAL-FAILED: '..tostring(where)..' '..string.sub(tostring(err),1,160)) end)
end
function J:event(kind,detail,stamp)
  local ok,res=pcall(function()
    if not self:enabled() then return false end
    local m,w
    if stamp then m,w=stamp[1],stamp[2] else m,w=self:now() end
    local d={}
    for key,value in pairs(detail or {}) do d[tostring(key)]=type(value)=='number' and math.floor(value) or clean(value) end
    local line=enc({d=d,k=clean(kind,32),m=m,p=self.pid,w=w})..'\n'
    if #line>M.LINE_MAX then
      d=d.a~=nil and {cut=1,a=clean(d.a,120)} or {cut=1}
      line=enc({d=d,k=clean(kind,32),m=m,p=self.pid,w=w})..'\n'
    end
    return self:append(M.EVENTS,line,M.EVENTS_MAX_BYTES)
  end)
  if not ok then M.failed('event',res) end
  return ok and res==true
end
function J:cmd(argv,rc,stamp)
  local ok,res=pcall(function()
    if stamp==nil or not self:enabled() then return false end
    local tag=M.relevant(argv)
    if tag==nil then return false end
    local em=self:now()
    return self:event('cmd',{a=M.argv_text(argv),c=tag,ms=math.max(0,em-stamp[1]),rc=type(rc)=='number' and rc or tostring(rc)},stamp)
  end)
  if not ok then M.failed('cmd',res) end
  return ok and res==true
end
function J:phase(name,detail)
  local ok,res=pcall(function()
    if not self:enabled() then return false end
    local d={phase=name}
    for k,v in pairs(detail or {}) do d[k]=v end
    self:event('phase',d)
    if name=='APPLYING' then self:window_start('APPLYING') elseif name=='COMMITTED' then self:window_commit() end
    return true
  end)
  if not ok then M.failed('phase',res) end
  return ok and res==true
end
-- window.json as a flat table of numbers/strings/nil; only the keys we write are read back
function J:window()
  local text=read(self.dir..'/'..M.WINDOW,4096)
  if not string.match(text,'^%s*{') then return nil end
  local win={}
  win.s_m=tonumber(string.match(text,'"s_m":(%d+)'))
  win.s_w=tonumber(string.match(text,'"s_w":(%d+)'))
  win.e_m=tonumber(string.match(text,'"e_m":(%d+)'))
  win.c_m=tonumber(string.match(text,'"c_m":(%d+)'))
  win.c_w=tonumber(string.match(text,'"c_w":(%d+)'))
  win.r=string.match(text,'"r":"([^"]*)"')
  return win
end
local function win_text(win) return enc({c_m=win.c_m,c_w=win.c_w,e_m=win.e_m==nil and NULL or win.e_m,r=win.r,s_m=win.s_m,s_w=win.s_w}) end
function J:window_start(reason)
  local ok,res=pcall(function()
    if not self:enabled() or not self:prepare() then return false end
    if os.execute('mkdir '..shq(self.dir..'/'..M.WINDOW_LOCK)..' 2>/dev/null')~=0 then
      self:event('window-again',{r=reason});return false
    end
    local m,w=self:now()
    self:atomic(M.WINDOW,win_text({r=clean(reason,64),s_m=m,s_w=w}))
    self:event('window-start',{r=reason})
    self:start_sampler()
    return true
  end)
  if not ok then M.failed('window_start',res) end
  return ok and res==true
end
function J:window_commit()
  local ok,res=pcall(function()
    if not self:enabled() then return false end
    local win=self:window()
    if win==nil or win.e_m~=nil then return false end
    local m,w=self:now()
    win.e_m=m+M.WINDOW_AFTER_COMMIT*1000;win.c_m=m;win.c_w=w
    self:atomic(M.WINDOW,win_text(win))
    self:event('window-commit',{end_in_s=M.WINDOW_AFTER_COMMIT})
    return true
  end)
  if not ok then M.failed('window_commit',res) end
  return ok and res==true
end
function J:sampler_alive()
  local text=string.match(read(self.dir..'/'..M.SAMPLER_PID,32),'^%s*(%d+)%s*$')
  return text~=nil and exists('/proc/'..text)
end
function J:start_sampler()
  if self:sampler_alive() then return false end
  local line="lua -e \"package.path='"..here().."/?.lua;'..package.path;require('takeover_journal').main({'sample'})\" </dev/null >/dev/null 2>&1 &"
  if self.spawn then self.spawn(line);return true end
  return os.execute(line)==0
end
local function shell(argv)
  local parts={}
  for i,a in ipairs(argv) do parts[i]=shq(a) end
  local h=io.popen(table.concat(parts,' ')..' 2>/dev/null </dev/null')
  if not h then return '' end
  local out=h:read('*a') or '';h:close();return out
end
local function count_lines(text) local n=0;for l in string.gmatch(text,'[^\n]+') do n=n+1 end return n end
function J:sample_state(x)
  x=x or shell
  local state={}
  local best
  local first=true
  for row in string.gmatch(read('/proc/net/route',16384),'[^\n]+') do
    if first then first=false
    else
      local col={}
      for w in string.gmatch(row,'%S+') do col[#col+1]=w end
      if #col>=7 and col[2]=='00000000' then
        local metric=tonumber(col[7])
        if metric and (best==nil or metric<best[1] or (metric==best[1] and (col[1]<best[2] or (col[1]==best[2] and col[3]<best[3])))) then best={metric,col[1],col[3]} end
      end
    end
  end
  state.def=best and string.format('%s:%s:%.0f',best[2],best[3],best[1]) or ''
  local rules=x({'ip','-4','rule','show'})
  state.rules=string.format('%.0f:%.0f',count_lines(rules),M.checksum(rules))
  local t=x({'ip','-4','route','show','table',M.TABLE})
  local rows={}
  for r in string.gmatch(t,'[^\n]+') do local s=string.match(r,'^%s*(.-)%s*$');if s~='' then rows[#rows+1]=s end end
  state.t5100=clean(table.concat(rows,' | '),120)
  local marks={}
  for r in string.gmatch(x({'iptables-save','-t','mangle'}),'[^\n]+') do if string.find(r,'MARK',1,true) then marks[#marks+1]=r end end
  state.mark=string.format('%.0f:%.0f',#marks,M.checksum(table.concat(marks,'\n')))
  local pids={}
  for _,n in ipairs(list('/proc')) do
    if string.match(n,'^%d+$') and string.match(read('/proc/'..n..'/comm',32),'^%s*(.-)%s*$')=='dnsmasq' then pids[#pids+1]=tonumber(n) end
  end
  table.sort(pids)
  local ps={};for i,p in ipairs(pids) do ps[i]=fi(p) end
  state.dns=table.concat(ps,',')
  local links={}
  local names=list('/sys/class/net');table.sort(names)
  for _,n in ipairs(names) do
    if string.match(n,'^wg[%w_.%-]*$') or string.match(n,'^ovpn[%w_.%-]*$') or string.match(n,'^tun[%w_.%-]*$') or string.match(n,'^tap[%w_.%-]*$') then
      local flags=tonumber(string.match(read('/sys/class/net/'..n..'/flags',16),'0x(%x+)') or '0',16) or 0
      links[#links+1]=n..'='..((flags%2==1) and 'u' or 'd')
    end
  end
  state.links=table.concat(links,',')
  return state
end
local function same(a,b)
  if a==nil or b==nil then return false end
  return enc(a)==enc(b)
end
function J:sampler_meta(ticks,first,last,max_gap,written,why)
  local rec={first_m=first,last_m=last,max_gap_ms=max_gap,stop=why,tick_ms=M.TICK_MS,ticks=ticks,written=written}
  self:atomic(M.SAMPLER,enc(rec))
  return rec
end
-- opts: x(argv)->text, sleep(seconds), state_fn()
function J:sample_loop(opts)
  opts=opts or {}
  local sleep=opts.sleep
  if not sleep then
    local ok,nixio=pcall(require,'nixio')
    if ok and type(nixio)=='table' and nixio.nanosleep then sleep=function(s) nixio.nanosleep(math.floor(s),math.floor((s%1)*1e9)) end
    else sleep=function(s) os.execute('sleep '..string.format('%.1f',s)) end end
  end
  local state_fn=opts.state_fn or function() return self:sample_state(opts.x) end
  self:atomic(M.SAMPLER_PID,tostring(self.pid))
  local ticks,first,last,max_gap,prev,written,why=0,nil,nil,0,nil,0,'window'
  local start=self:now()
  while true do
    local mode=self:mode()
    local m,w=self:now()
    if mode==nil then why='flag-off';break end
    local win=self:window()
    if win and win.e_m and m>=win.e_m then why='window';break end
    if m-start>M.WINDOW_MAX_MS then why='max-window';break end
    if ticks>=M.MAX_TICKS then why='max-ticks';break end
    local ok,state=pcall(state_fn)
    if not ok then state={err=1} end
    if last then max_gap=math.max(max_gap,m-last) end
    if not first then first=m end
    last=m;ticks=ticks+1
    if mode=='full' or not same(state,prev) then
      if self:append(M.SAMPLES,enc({m=m,s=state,w=w})..'\n',M.SAMPLES_MAX_BYTES) then written=written+1
      else
        local f=io.open(self.dir..'/'..M.SAMPLES,'rb');local size=0
        if f then size=f:seek('end') or 0;f:close() end
        if size>=M.SAMPLES_MAX_BYTES-M.LINE_MAX then why='max-bytes';break end
      end
    end
    prev=state
    if ticks%50==0 then self:sampler_meta(ticks,first,last,max_gap,written,'running') end
    local spent=self:now()-m
    sleep(math.max(0,M.TICK_MS-spent)/1000)
  end
  local rec=self:sampler_meta(ticks,first,last,max_gap,written,why)
  os.remove(self.dir..'/'..M.SAMPLER_PID)
  return rec
end
local function stamp_of(line) return tonumber(string.match(line,'"m":(%d+)')) or 0 end
local function sorted(lines)
  local idx={}
  for i,l in ipairs(lines) do idx[i]={stamp_of(l),i,l} end
  table.sort(idx,function(a,b) if a[1]~=b[1] then return a[1]<b[1] end return a[2]<b[2] end)
  local out={}
  for i,e in ipairs(idx) do out[i]=e[3] end
  return out
end
function J:export()
  local function lines(name)
    local out={}
    for l in string.gmatch(read(self.dir..'/'..name,M.EVENTS_MAX_BYTES+M.SAMPLES_MAX_BYTES),'[^\n]+') do
      if string.sub(l,1,1)=='{' and string.sub(l,-1)=='}' then out[#out+1]=l end
    end
    return out
  end
  local function raw(name)
    local t=string.match(read(self.dir..'/'..name,4096),'^%s*(.-)%s*$')
    if string.sub(t,1,1)=='{' and string.sub(t,-1)=='}' then return t end
    return 'null'
  end
  local m,w=self:now()
  local boot=string.match(read('/proc/sys/kernel/random/boot_id',64),'^%s*(.-)%s*$') or ''
  local up=tonumber(string.match(read('/proc/uptime',64),'^([0-9.]+)'))
  local drops=read(self.dir..'/'..M.DROPPED,M.DROP_MAX)
  local head='{"boot_id":'..quote(clean(boot,64))..',"exported_m":'..fi(m)..',"exported_w":'..fi(w)
    ..',"mode":'..quote(self:mode() or 'off')..',"runtime":'..quote(self.runtime)..',"uptime_s":'..(up and string.format('%.2f',up) or 'null')
    ..',"v":'..fi(M.VERSION)..'}'
  return '{"events":['..table.concat(sorted(lines(M.EVENTS)),',')..'],"events_truncated":'..(string.find(drops,'e',1,true) and 'true' or 'false')
    ..',"head":'..head..',"samples":['..table.concat(sorted(lines(M.SAMPLES)),',')..'],"samples_truncated":'
    ..(string.find(drops,'s',1,true) and 'true' or 'false')..',"sampler":'..raw(M.SAMPLER)..',"window":'..raw(M.WINDOW)..'}'
end

local default_journal
function M.default()
  if not default_journal then
    local pid=tonumber(string.match(read('/proc/self/stat',64),'^(%d+)')) or 0
    default_journal=M.new({pid=pid})
  end
  return default_journal
end
function M.t0() return M.default():t0() end
function M.event(kind,detail,stamp) return M.default():event(kind,detail,stamp) end
function M.cmd(argv,rc,stamp) return M.default():cmd(argv,rc,stamp) end
function M.phase(name,detail) return M.default():phase(name,detail) end
function M.window_start(reason) return M.default():window_start(reason) end
function M.window_commit() return M.default():window_commit() end
function M.main(args)
  if args[1]=='sample' then M.default():sample_loop();return 0 end
  if args[1]=='export' then
    local text=M.default():export()
    if args[2] then local f=io.open(args[2],'wb');if f then f:write(text..'\n');f:close() end
    else io.write(text..'\n') end
    return 0
  end
  io.stderr:write('usage: takeover_journal.lua export [FILE] | sample\n')
  return 2
end
-- command line: lua takeover_journal.lua export [FILE]
if arg and arg[0] and (arg[0]=='takeover_journal.lua' or string.match(arg[0],'/takeover_journal%.lua$')) then
  package.path=here()..'/?.lua;'..package.path
  os.exit(M.main({arg[1],arg[2]}))
end
return M
