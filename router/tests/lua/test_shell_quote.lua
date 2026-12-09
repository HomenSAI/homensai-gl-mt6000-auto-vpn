-- F-1 (methodology 2.5, CWE-78 defence in depth): every path the router Lua hands to sh is quoted; a name that cannot be
-- quoted safely (', newline, NUL) is refused. Behaviour for valid paths is unchanged (the command only gains quotes).
-- Python needs no mirror: the Python side never builds a shell line (subprocess argv lists, no shell=True/os.system).
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/harness.lua')
local ROOT=t.here..'/../../files/usr/lib/homensai-vpn/lua/'

local function capture(fn)
  local seen,execute,popen={},os.execute,io.popen
  os.execute=function(line) seen[#seen+1]=line;return 0 end
  io.popen=function(line) seen[#seen+1]=line;return nil end
  local ok,err=pcall(fn)
  os.execute,io.popen=execute,popen
  return seen,ok,err
end

local HOSTILE={'/tmp/a b','/tmp/a;id','/tmp/$(id)','/tmp/`id`','/tmp/a&b'}

t.test('durable mkdir/chmod600 quote a path with space ; $() and backtick',function()
  local ops=require('durable').default_ops()
  for _,path in ipairs(HOSTILE) do
    local seen,ok=capture(function() ops.mkdir(path);ops.chmod600(path) end)
    t.truthy(ok,'no error for '..path)
    t.eq(seen[1],"mkdir -p '"..path.."' && chmod 700 '"..path.."'",'mkdir line')
    t.eq(seen[2],"chmod 600 '"..path.."'",'chmod line')
  end
end)

t.test('durable refuses a path with a single quote or newline without running anything',function()
  local ops=require('durable').default_ops()
  for _,path in ipairs({"/tmp/a'b","/tmp/a'; id #","/tmp/a\nb"}) do
    local seen,ok,res=capture(function() return ops.mkdir(path) end)
    t.eq(#seen,0,'nothing ran for '..path)
    local seen2=capture(function() ops.chmod600(path) end)
    t.eq(#seen2,0,'nothing ran (chmod)')
  end
end)

t.test('sys.create_exclusive quotes the chmod path and refuses a single quote',function()
  local sys=require('sys')
  local dir=os.tmpname();os.remove(dir);os.execute("mkdir -p '"..dir.."'")
  local path=dir..'/a b;c'
  local seen,ok,err=capture(function() return sys.create_exclusive(path,'x') end)
  t.truthy(ok,tostring(err))
  local found=false
  for _,l in ipairs(seen) do if l=="chmod 600 '"..path.."'" then found=true end end
  -- with nixio the chmod is native (no shell line at all): then nothing unquoted may have run
  for _,l in ipairs(seen) do t.truthy(not string.find(l,'chmod 600 /',1,true),'unquoted chmod') end
  local bad=dir.."/a'b"
  local seen2,ok2=capture(function() return sys.create_exclusive(bad,'x') end)
  for _,l in ipairs(seen2) do t.truthy(not string.find(l,"a'b",1,true),'single quote reached sh') end
  os.execute("rm -rf '"..dir.."'")
end)

t.test('hv_core.install_file_popen quotes the directory',function()
  local core=require('hv_core')
  local popen=io.popen
  local seen=capture(function() core.install_file_popen('/tmp/x y;z') end)
  io.popen=popen
  t.eq(seen[1],"mkdir -p '/tmp/x y;z' && chmod 700 '/tmp/x y;z'")
  local seen2=capture(function() core.install_file_popen("/tmp/x'; id") end)
  io.popen=popen
  t.eq(#seen2,0,'refused, nothing ran')
end)

-- static guard: no os.execute/io.popen line in the router Lua concatenates a path-like variable without a quoting call
t.test('no unquoted path-like variable is concatenated into an os.execute/io.popen line',function()
  local p=io.popen("ls '"..ROOT.."'*.lua")
  local files={};for f in p:lines() do files[#files+1]=f end;p:close()
  t.truthy(#files>50,'sources found')
  local NAMES={'path','directory','runtime','dir','M%.RUNTIME','M%.COMPARE_DIR'}
  local bad={}
  for _,file in ipairs(files) do
    local n=0
    for line in io.lines(file) do
      n=n+1
      if (string.find(line,'os%.execute%(') or string.find(line,'io%.popen%(')) and not string.find(line,'^%s*%-%-') then
        for _,name in ipairs(NAMES) do
          local s,e=string.find(line,'%.%.'..name..'%f[^%w_]')
          if s then
            -- the variable is concatenated bare: acceptable only when it is the argument of shq/quote(...)
            local before=string.sub(line,1,s+1)
            if not string.find(before,'shq%(%s*$') and not string.find(before,'quote%(%s*$') then
              bad[#bad+1]=file:match('[^/]*$')..':'..n..': '..line
            end
          end
        end
      end
    end
  end
  t.eq(bad,{},'unquoted: '..table.concat(bad,'\n'))
end)

t.run()
