-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Replays the cases of ov_cases_c72.json (a12-72c, blockers B0-B7 of the first stage V run on the real MT3000: anonymous uci sections,
-- resolved end_point names, the product's Auto state, the shipped gate values, the plain `nft list table` text, the iptables
-- backend of the nat part) on the Lua twin and prints the answers as JSON (test_ov_c72.py compares them with the Python reference).
-- usage: lua5.1 ov_driver_c72.lua <router/ownvpn> <cases.json>
package.path=arg[1]..'/../files/usr/lib/homensai-ov/lua/?.lua;'..package.path
local json=require('cjson')
local U=require('ov_uci')
local I=require('ov_import')
local G=require('ov_gate')
local K=require('ov_kernel')
local H=require('ov_health')
local P=require('ov_plan')

local function strip(v)
  if v==json.null then return nil end
  if type(v)~='table' then return v end
  local out={}
  for k,x in pairs(v) do out[k]=strip(x) end
  return out
end
local function nul(v) if v==nil then return json.null end;return v end

local FN={
  ['uci.parse_show']=function(t) local s,b=U.parse_show(t);return {s,b} end,
  ['import.import_gl']=function(texts,opts)
    local m,s=I.import_gl(texts,opts)
    local keys={}
    for k in pairs(s) do keys[#keys+1]=k end
    table.sort(keys)
    return {model=m,secret_keys=keys}
  end,
  ['import.parse_nslookup']=I.parse_nslookup,
  ['import.parse_resolveip']=I.parse_resolveip,
  ['gate.auto_running']=function(a,b) return nul(G.auto_running(a,b)) end,
  ['gate.effective_allow']=G.effective_allow,
  ['gate.check']=G.check,
  ['kernel.nft_meta_list']=function(t) return nul(K.nft_meta_list(t)) end,
  ['kernel.nft_meta_text']=function(t) return nul(K.nft_meta_text(t)) end,
  ['kernel.ipt_meta']=function(t) return nul(K.ipt_meta(t)) end,
  ['kernel.observe']=K.observe,
  ['health.hsdiag_counts']=function(t,h) return nul(H.hsdiag_counts(t,h)) end,
  ['plan.fw_nft_text']=P.fw_nft_text,
  ['plan.ipt_text']=P.ipt_text,
  ['plan.build']=P.build,
  ['plan.after']=P.after,
}

local f=assert(io.open(arg[2],'rb'));local raw=f:read('*a');f:close()
local cases=json.decode(raw).cases
local out={}
for i,c in ipairs(cases) do
  local n=#c.args  -- counted BEFORE the nulls are stripped (a trailing null is an argument)
  if c.fn=='gate.check' and type(c.args[1])=='table' and type(c.args[1].tools)=='table' and c.args[1].tools.fw==json.null then
    c.args[1].tools.fw=false  -- a detection that FAILED (py: None) is a refusal, not a missing key (see py/ov_gate.check)
  end
  local args=strip(c.args)
  local ok,res=pcall(FN[c.fn],(table.unpack or unpack)(args,1,n))
  if not ok then res={error=tostring(res)} end
  out[i]={name=c.name,out=res}
end
print(json.encode(out))
