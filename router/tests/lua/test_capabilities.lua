-- a12-29 capabilities.lua against the shared cases (router/tests/capabilities_cases.json, also run by test_capabilities.py): every probe
-- branch with a fake executor, the cache file bytes equal to the Python twin's, the argv helpers and the timeout prefix.
local here=(arg and arg[0] and arg[0]:match('^(.*)/[^/]*$')) or '.'
package.path=here..'/../../files/usr/lib/homensai-vpn/lua/?.lua;'..here..'/stubs/?.lua;'..package.path
local canon=require('canon')
local caps=require('capabilities')
local count=0
local function eq(a,b,msg) if a~=b then error((msg or 'eq')..': expected '..tostring(b)..' got '..tostring(a),2) end end
local function test(name,fn) local ok,err=pcall(fn);if not ok then error('FAIL '..name..': '..tostring(err),0) end;count=count+1 end
local function read(path) local f=assert(io.open(path,'rb'));local t=f:read('*a');f:close();return t end
local cases=canon.decode(read(here..'/../capabilities_cases.json')).cases
local TMP=os.getenv('TMPDIR') or '/tmp'

local function fake(case)
  local now={0}
  local calls={}
  local function x(argv)
    local line=table.concat(argv,' ')
    calls[#calls+1]=line
    if argv[1]=='sleep' then now[1]=now[1]+(canon.number(case.sleep_elapsed) or case.sleep_elapsed) end
    for _,a in ipairs(case.answers) do
      if string.find(line,a[1],1,true) then return a[2],a[3] end
    end
    if argv[1]=='sleep' then return 0,'' end
    return 127,''
  end
  return x,function() return now[1] end,calls
end
local function flat(t)
  local keys={}
  for k in pairs(t) do keys[#keys+1]=k end
  table.sort(keys)
  local out={}
  for _,k in ipairs(keys) do out[#out+1]=k..'='..tostring(t[k]) end
  return table.concat(out,';')
end

for _,case in ipairs(cases) do
  test('probe: '..case.name,function()
    local x,clock,calls=fake(case)
    local got=caps.probe(x,clock)
    local want={}
    for k,v in pairs(case.expect) do want[k]=v end
    eq(flat(got),flat(want))
    if case.nslookup_calls~=canon.null and case.nslookup_calls then
      local seen={}
      for _,c in ipairs(calls) do if string.find(c,'nslookup',1,true) then seen[#seen+1]=c end end
      eq(table.concat(seen,'|'),table.concat(case.nslookup_calls,'|'))
    end
    eq(#calls<=10,true,'cheap')
  end)
end

test('cache: probe once, file bytes are the Python twin format, second call runs nothing',function()
  local dir=TMP..'/hv-caps-'..tostring(os.time())..'-'..tostring(math.random(1,1e9))
  os.execute("mkdir -p '"..dir.."'")
  caps.forget()
  local x,clock,calls=fake(cases[2])
  local first=caps.ensure(dir,x,clock)
  local n=#calls
  eq(first.busybox,'1.36.1')
  eq(read(dir..'/capabilities.json'),caps.encode(first)..'\n')
  eq(read(dir..'/capabilities.json'),'{"busybox":"1.36.1","flock":true,"gzip_t":true,"known":true,"nslookup_p":false,"nslookup_port":"port_eq","nslookup_port_eq":true,"nslookup_server_port":true,"schema":1,"sha256sum":true,"sleep_fractional":true,"timeout":"plain"}\n')
  caps.forget()
  local second=caps.ensure(dir,x,clock)
  eq(#calls,n,'reads the file')
  eq(flat(second),flat(first))
  caps.ensure(dir,x,clock,true)
  eq(#calls,2*n,'force probes again')
  os.execute("rm -rf '"..dir.."'")
end)
test('current: defaults are unknown and never memoised; damaged files are ignored',function()
  caps.forget()
  local dir=TMP..'/hv-caps-bad-'..tostring(os.time())
  os.execute("mkdir -p '"..dir.."'")
  eq(caps.current(dir).known,false)
  eq(caps.current(dir).nslookup_port,'p')
  for _,text in ipairs({'','{','{"schema":2}','{"schema":1,"timeout":"x"}'}) do
    local f=io.open(dir..'/capabilities.json','wb');f:write(text);f:close()
    eq(caps.load(dir),nil,text)
  end
  os.execute("rm -rf '"..dir.."'")
end)
test('argv helpers and timeout prefix',function()
  eq(table.concat(caps.nslookup_argv({nslookup_port='p'},'5354','n.test','192.168.8.1'),' '),'nslookup -p 5354 n.test 192.168.8.1')
  eq(table.concat(caps.nslookup_argv({nslookup_port='port_eq'},'5354','n.test','192.168.8.1'),' '),'nslookup -port=5354 n.test 192.168.8.1')
  eq(table.concat(caps.nslookup_argv({nslookup_port='server_port'},'5354','n.test','192.168.8.1'),' '),'nslookup n.test 192.168.8.1:5354')
  eq(caps.nslookup_argv({nslookup_port='none'},'5354','n.test','192.168.8.1'),nil)
  eq(table.concat(caps.timeout_argv({timeout='dash_t'},3,{'a'}),' '),'timeout -t 3 a')
  eq(table.concat(caps.timeout_argv({timeout='plain'},3,{'a'}),' '),'timeout 3 a')
  eq(table.concat(caps.timeout_argv({timeout='none'},3,{'a'}),' '),'a')
  local dir=TMP..'/hv-caps-to-'..tostring(os.time())
  os.execute("mkdir -p '"..dir.."'")
  for form,want in pairs({plain='timeout 7 ',dash_t='timeout -t 7 ',none=''}) do
    caps.forget()
    local f=io.open(dir..'/capabilities.json','wb')
    f:write(caps.encode({schema=1,known=true,busybox='',nslookup_p=true,nslookup_server_port=true,nslookup_port='p',sleep_fractional=true,nslookup_port_eq=false,
      gzip_t=true,flock=true,sha256sum=true,timeout=form}));f:close()
    eq(caps.timeout_prefix(7,dir),want,form)
  end
  os.execute("rm -rf '"..dir.."'")
end)
test('lines are ASCII',function()
  local x,clock=fake(cases[1])
  local out=caps.lines(caps.probe(x,clock))
  local found=false
  for _,l in ipairs(out) do if l=='CAPABILITY nslookup_port=p' then found=true end;assert(not string.find(l,'[\128-\255]')) end
  eq(found,true)
end)
print('test_capabilities.lua: '..count..' tests OK')
