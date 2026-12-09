-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Replays the inputs of ov_cases.json on the Lua twins and prints the answers as JSON (test_ov_core.py compares them with
-- the Python reference). usage: lua5.1 ov_driver.lua <router/ownvpn dir> <ov_cases.json>
package.path=arg[1]..'/../files/usr/lib/homensai-ov/lua/?.lua;'..package.path
local json=require('cjson')
local codes=require('ov_codes')
local U=require('ov_uci')
local I=require('ov_import')
local Mo=require('ov_model')
local P=require('ov_plan')
local J=require('ov_journal')

-- JSON null -> nil (the modules see absent values exactly like Python's None)
local function strip(v)
  if v==json.null then return nil end
  if type(v)~='table' then return v end
  local out={}
  for k,x in pairs(v) do out[k]=strip(x) end
  return out
end
local f=assert(io.open(arg[2],'rb'));local raw=json.decode(f:read('*a'));f:close()
local cases=strip(raw)

local out={}
out.codes={}
for _,r in ipairs(codes.ROWS) do
  local c=codes.CODES[r[1]]
  out.codes[#out.codes+1]={r[1],c.number,c.key,c.class,c.ru,c.en,codes.describe(r[1]),codes.describe(r[1],'en'),codes.describe(r[1],'de')}
end
out.uci={}
for i,c in ipairs(cases.uci) do local s,b=U.parse_show(c.text);out.uci[i]={s,b} end

-- validator inputs keep their JSON nulls in place (raw arrays), each element is passed as nil
local V=cases.validators.input
local RV=raw.validators.input
local function nn(x) if x==json.null then return nil end;return x end
out.validators={ipv4={},endpoint={},address={},key={},place={}}
for i=1,#RV.ipv4 do out.validators.ipv4[i]=I.ipv4(nn(RV.ipv4[i])) or json.null end
for i=1,#RV.endpoint do
  local h,p=I.endpoint(nn(RV.endpoint[i]));out.validators.endpoint[i]=h and {h,p} or json.null
end
for i=1,#RV.address do out.validators.address[i]=I.address(nn(RV.address[i])) or json.null end
for i=1,#RV.key do out.validators.key[i]=I.valid_key(nn(RV.key[i])) end
for i,pl in ipairs(V.place) do local c,ci=I.place(pl[1],pl[2],pl[3]);out.validators.place[i]={c or json.null,ci or json.null} end

local models={}
out.imports={}
for i,c in ipairs(cases.imports) do
  local m,secrets=I.import_gl(c.input.texts,c.input.opts)
  models[i-1]=m
  local refs={};for k in pairs(secrets) do refs[#refs+1]=k end;table.sort(refs)
  out.imports[i]={model=m,secret_refs=refs,desired=Mo.desired(m),secret_check=P.check_secrets(P.build(Mo.desired(m),nil),secrets) or json.null}
end
out.selects={}
for i,s in ipairs(cases.selects) do out.selects[i]=Mo.select_server(models[s.import],s.tunnel,s.facts) end
out.switches={}
for i,s in ipairs(cases.switches) do local m,code=Mo.switch_member(models[s.import],s.args[1],s.args[2]);out.switches[i]={m,code} end
-- the plan scenarios rebuilt from the public API (the same chain as gen_ov_cases.scenario_plans)
out.chain={}
do
  local m0,m1=models[0],models[1]
  local sel=Mo.select_server(m0,'t1',{now=1})
  local sel2=Mo.select_server(m0,'t2',{now=1})
  local m1s=Mo.switch_member(m1,'c1','t2')
  out.chain={['server-change']=Mo.desired(Mo.apply_server(m0,'t1',sel.to)),['identity-change']=Mo.desired(Mo.apply_server(m0,'t2',sel2.to)),
    ['pair-switch']=Mo.desired(m1s),['boot-pair-first']=Mo.desired(m0,{'c1'}),['after-pair']=P.after(Mo.desired(m0,{'c1'}))}
end
out.plans={}
local plans={}
do
  local secs=U.parse_show(cases.gl[1].input.network)
  plans['gl-restore']=P.gl_restore_steps(P.gl_backup(secs,cases.gl[1].input.links,cases.gl[1].input.up),
    P.after(Mo.desired(models[0])))
end
for i,c in ipairs(cases.plans) do
  local p=P.build(c.desired,c.observed,c.fail_closed)
  plans[c.name]=p
  out.plans[i]={plan=p,after=P.after(c.desired)}
end
out.journal={}
for i,s in ipairs(cases.journal) do
  local plan=plans[s.plan]
  local j=J.begin(plan,'b1',7,s.kind or 'apply')
  local trail={{codes.code('OWN-JOURNAL-BEGIN'),j}}
  for _,op in ipairs(s.ops) do
    local code
    if op[1]=='done' then j,code=J.step_done(j,op[2])
    elseif op[1]=='fail' then j,code=J.step_failed(j,op[2])
    elseif op[1]=='commit' then j,code=J.commit(j)
    else j,code=J.rolled_back(j,op[2]) end
    trail[#trail+1]={code,j}
  end
  out.journal[i]={trail=trail,rollback=J.rollback(plan,j),complete=J.rollback_complete(plan,j)}
end
out.boots={}
for i,b in ipairs(cases.boots) do out.boots[i]=J.on_boot(b.input[1],b.input[2]) end
out.lines={}
for i,l in ipairs(cases.lines) do out.lines[i]=J.line(l.input[1],l.input[2]) end
out.gl={}
for i,g in ipairs(cases.gl) do
  if g.input then
    local secs=U.parse_show(g.input.network)
    local b=P.gl_backup(secs,g.input.links,g.input.up)
    out.gl[i]={backup=b,off=P.gl_off_steps(b),restore=P.gl_restore_steps(b,P.after(Mo.desired(models[0])))}
  else
    out.gl[i]={off=P.gl_off_steps({schema=9}),restore=P.gl_restore_steps(nil,nil)}
  end
end
local ok,err=pcall(codes.describe,'VPN-OWN-999')
out.unknown_code_raises=not ok
print(json.encode(out))
