-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-70 «Внешние причины» G2: ext_gl (D1-D6), ext_router (E1-E4), ext_uplink (C1-C2), ext_provider2 (A6-A10), ext_inputs.
-- Python twin: tests/test_a1270_ext2.py (shared cases: tests/ext2_cases.json).
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/harness.lua')
local canon=require('canon')
local NULL=canon.null
local function read_file(p) local f=assert(io.open(p,'rb'));local s=f:read('*a');f:close();return s end
local CASES=canon.decode(read_file(t.here..'/../ext2_cases.json'))
local MODULES={'ext_gl','ext_router','ext_uplink','ext_provider2'}

local function run(mod,case)
  local state=mod.new_state()
  for _,e in ipairs(case.events) do mod.observe(state,e) end
  return state,mod.detect(state,case.now)
end

t.test('shared cases: every module, positives and negatives',function()
  for _,name in ipairs(MODULES) do
    local mod=require(name)
    for _,case in ipairs(CASES.modules[name]) do
      local _,found=run(mod,case)
      t.eq(#found,#case.expect,name..': '..case.name..' (count)')
      for i,x in ipairs(case.expect) do
        local f=found[i]
        t.eq(f.pattern,x.pattern,case.name);t.eq(f.confidence,x.confidence,case.name);t.eq(f.since,x.since,case.name)
        t.eq(f.evidence,x.evidence,case.name..' evidence')
        if x.servers~=nil then t.eq(f.servers,x.servers,case.name..' servers') end
        if x.subject~=nil then t.eq(f.subject,x.subject,case.name..' subject') end
        t.eq(f.group,mod.GROUP);t.eq(f.code,f.pattern);t.eq(f.db,mod.CODES[f.pattern][1]);t.eq(f.numeric,mod.CODES[f.pattern][2])
        for _,part in ipairs({'explain','advice'}) do for _,lang in ipairs({'ru','en'}) do
          t.truthy(not string.find(f[part][lang],'{[a-z_]+}'),case.name..' unfilled '..part..'.'..lang)
        end end
        local enc=canon.encode(f)  -- canonical JSON: ints and strings only (no float objects)
        t.truthy(not string.find(enc,'%d%.%d'),case.name..' float in '..enc)
      end
    end
  end
end)

t.test('codes: VPN-EXT 070..119, unique',function()
  local seen={}
  for _,name in ipairs(MODULES) do
    local mod=require(name)
    for _,alias in ipairs(mod.PATTERNS) do
      local c=mod.CODES[alias];local n=tonumber(string.sub(c[1],-3))
      t.truthy(string.sub(c[1],1,8)=='VPN-EXT-' and n>=70 and n<=119,alias);t.truthy(not seen[n],alias);seen[n]=true
      t.truthy(mod.TEXTS[alias] and #mod.TEXTS[alias]==4,alias)
    end
  end
end)

t.test('rings stay bounded in a long run',function()
  for _,name in ipairs(MODULES) do
    local mod=require(name);local state=mod.new_state()
    for i=0,1999 do
      local tt=1000+i*30
      local inp={gl_auth_total=i*3,fw_reload_total=i,policy_foreign=i%2==0,our_write_t=tt-500,config_change_t=tt,rpc_total=i*5,
        rpc_timeout_total=i*3,boot={id='b'..i,t=tt,kind='crash'},mem_total_kb=500000,mem_avail_kb=1000,ours_rss_kb=100,thermal_mc=99000,
        apcli={up=i%2==0,signal=-90,channel=1+i%11,auth_fail_total=i},api={t=tt,ok=false,why='garbage'},
        servers=canon.array({{host='h'..(i%50),listed=false}}),tunnel_dns={t=tt,ok=false,tunnel_ok=true},endpoints_t=tt,
        endpoints=canon.array({{host='e'..(i%50),expected='a',seen='b'}})}
      mod.observe(state,{kind='pass',t=tt,wan_ok=true,status={events=canon.array({{time=tt,code='OVPN-AUTH-CLIENT-HELD'},
        {time=tt,code='PAIR-EXTERNAL-CONFIG-CHANGE'},{time=tt,code='NET-FREEZE-CANARY-REBOOTED'}}),ext_inputs=inp}})
      mod.observe(state,{kind='check_result',t=tt,step={kind='wireguard',host='w'},verdict='silent'})
    end
    for k,v in pairs(state) do if type(v)=='table' and #v>3 then t.truthy(#v<=32,name..'.'..k..' '..#v) end end
    mod.detect(state,1000+2000*30)
  end
end)

t.test('ext_inputs parsers and sample (our processes excluded)',function()
  local I=require('ext_inputs');local C=CASES.inputs
  local function nz(v) if v==nil then return NULL end return v end
  for _,r in ipairs(C.meminfo) do local a,b=I.parse_meminfo(r[1]);t.eq({nz(a),nz(b)},{r[2][1],r[2][2]}) end
  for _,r in ipairs(C.rss) do local a,b=I.parse_rss(r[1]);t.eq({nz(a),nz(b)},{r[2][1],r[2][2]}) end
  for _,r in ipairs(C.df) do local a,b=I.parse_df(r[1]);t.eq({nz(a),nz(b)},{r[2][1],r[2][2]}) end
  for _,r in ipairs(C.thermal) do t.eq(nz(I.parse_thermal(r[1])),r[2]) end
  for _,r in ipairs(C.iwinfo) do
    local v=I.parse_iwinfo(r[1])
    if r[2]==NULL then t.eq(v,nil) else t.eq({v.up,nz(v.signal),nz(v.channel)},{r[2].up,r[2].signal,r[2].channel}) end
  end
  local files={['/proc/meminfo']='MemTotal: 500000 kB\nMemAvailable: 30000 kB\n',
    ['/proc/1/status']='Name:\tlua\nVmRSS:\t20000 kB\n',['/proc/1/cmdline']='/usr/bin/lua\0/usr/lib/homensai-vpn/lua/monitor.lua',
    ['/proc/2/status']='Name:\tAdGuardHome\nVmRSS:\t200000 kB\n',['/proc/2/cmdline']='/usr/bin/AdGuardHome',
    ['/proc/3/status']='Name:\tkthreadd\n',['/sys/class/thermal/thermal_zone0/temp']='51000\n'}
  local globs={['/proc/[0-9]*/status']={'/proc/1/status','/proc/2/status','/proc/3/status'},
    ['/sys/class/thermal/thermal_zone*/temp']={'/sys/class/thermal/thermal_zone0/temp'}}
  local out=I.sample({read=function(p) return files[p] end,glob=function(p) return globs[p] end,run=function() error('no') end})
  t.eq(out,{mem_total_kb=500000,mem_avail_kb=30000,ours_rss_kb=20000,foreign_top='AdGuardHome',foreign_top_kb=200000,thermal_mc=51000})
end)

t.run()
