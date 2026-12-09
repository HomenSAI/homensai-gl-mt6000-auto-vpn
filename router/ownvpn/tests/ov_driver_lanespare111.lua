-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-111 lanespare: the Lua side of test_ov_lanespare111.py Words - the executor's last words over the scripted I/O, exit_tail and the
-- real I/O's read of the log end.   lua5.1 ov_driver_lanespare111.lua <lua dir>   stdin: {entry, table, run, target, up, no_gap, cases,
-- log, dir} -> {words: [[fields...] per case], tails: [exit_tail(log), exit_tail(log, 2)], real: the text RealIO reads from <dir>/out.log}
local json=require('cjson')
package.path=arg[1]..'/?.lua;'..package.path
local O=require('ov_ovpn')
local R=require('ov_ovrun')
local codes=require('ov_codes')
local function strip(v)
  if v==json.null then return nil end
  if type(v)~='table' then return v end
  local out={}
  for k,x in pairs(v) do out[k]=strip(x) end
  return out
end
local c=strip(json.decode(io.read('*a')))
local out={words={},tails={},real=json.null}
for i,k in ipairs(c.cases) do
  local logs={}
  local io_=R.FakeIO({wait={c.up},probe={true},tick={{alive=true},{alive=true},{alive=true}},dead={true,true,true},
    words={ovo1={k.rc,k.text}}})
  local t=R.Tunnel(c.entry,c.table,nil,c.run,c.target,function(code,f)
    if code==codes.code('OWN-OVPN-EXIT-TAIL') then logs[#logs+1]=f end
  end,io_,{stops={rules=c.no_gap}})
  t:connect(0,1000)
  for _=1,3 do t:check(1001) end
  out.words[i]=logs
end
out.tails={O.exit_tail(c.log),O.exit_tail(c.log,2)}
local r=R.RealIO({}).last_words(nil,{run_dir=c.dir})
if r then out.real=r[2] end
print(json.encode(out))
