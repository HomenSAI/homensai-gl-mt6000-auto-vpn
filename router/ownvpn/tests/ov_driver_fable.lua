-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module, Fable review 22.11 F-M2 / F-M3: the Lua side of test_ov_fable.py. One JSON case on stdin -> one
-- JSON result on stdout (same shapes as the Python side in test_ov_fable.py).
-- usage: OV_MAIN_LIB=1 lua5.1 ov_driver_fable.lua <dir of the module's lua files>
local dir=arg[1]
package.path=dir..'/?.lua;'..package.path
local json=require('cjson')
local case=json.decode(io.read('*a'))
local NULL=json.null
local function nn(v) if v==NULL then return nil end return v end
local E=require('ov_exec')
local G=require('ov_gate')
local P=require('ov_plan')
local out={}

-- a fake ctx: answers by the first argv words (case.answers: [[word1, word2|null, rc, out], ...])
local function fake_ctx(answers,calls)
  return {run=function(_,argv)
    calls[#calls+1]=argv
    for _,a in ipairs(answers or {}) do
      if argv[1]==a[1] and (nn(a[2])==nil or argv[#argv]==a[2] or argv[2]==a[2] or argv[3]==a[2]) then
        return a[3],nn(a[4]) or '',''
      end
    end
    return 0,'',''
  end,sleep=function() end,clock=function() return 0 end,log=function() end}
end

if case.cmd=='restore_steps' then
  -- the Lua twin writes the copy with cjson (auto nil = no key); a JSON null here is the Python spelling of that
  for _,c in ipairs(case.backup.clients) do c.auto=nn(c.auto) end
  local r=P.gl_restore_steps(case.backup,P.after({links={},peers={},routes={},rules={},owned={},lanes={}}))
  for _,s in ipairs(r.steps) do
    if s.kind=='wait' then out.ifaces=s.ifaces;out.any_of=s.any_of end
  end
  out.code=r.code
elseif case.cmd=='route_up' then
  local calls={}
  out.up=E.gl_route_up(fake_ctx(case.answers,calls),case.ifaces,case.any_of,case.final==true,case.late==true)
  out.ip_asked=false
  for _,a in ipairs(calls) do if a[1]=='ip' then out.ip_asked=true end end
elseif case.cmd=='confirmed' then
  out.codes=G.confirmed({reasons=case.reasons},case.unread)
else
  local A=dofile(dir..'/ov_main.lua')
  local said={}
  local app=A.new(case.conf,case.ram,function(l) said[#said+1]=string.match(tostring(l),'(VPN%-OWN%-%d+)') end)
  local calls={}
  app.ctx.run=fake_ctx(case.answers,calls).run
  app.ctx.sleep=function() end
  app.wan_mtu_read=function() end
  if case.cmd=='facts' then
    local f=app:gate_facts()
    out.unread=f.unread;out.setting=f.setting==nil and NULL or f.setting;out.offload=f.offload
  elseif case.cmd=='tick_seq' then
    local i=0
    app.gate=function()
      i=i+1
      local g=case.gates[i] or case.gates[#case.gates]
      return {ok=g.ok,code=g.reasons[1] or 'VPN-OWN-050',reasons=g.reasons,unread=g.unread}
    end
    out.restores={}
    app.restore=function(_,why) out.restores[#out.restores+1]=why;return 'VPN-OWN-058' end
    out.codes={}
    for k,now in ipairs(case.times) do
      local c=app:tick_gate(now)
      out.codes[k]=c==nil and NULL or c
    end
    out.reads=i
    out.frozen=app.frozen==true
    out.said=said
  end
end
io.write(json.encode(out),'\n')
