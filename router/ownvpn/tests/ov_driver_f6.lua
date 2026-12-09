-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Replays the 'fns' of ov_cases_f6.json (a12-72e Ф6: GL / NordVPN profiles, their merge and login, the process argv with the certificate
-- name, the import of a stand-like GL configuration, the module DNS through the live OpenVPN pair device) on the Lua twin and prints
-- the answers as JSON (test_ov_f6.py compares them with the Python reference). The controller sequences of the same file are replayed
-- by ov_driver_w.lua.
-- usage: lua5.1 ov_driver_f6.lua <router/ownvpn> <cases.json>
package.path=arg[1]..'/../files/usr/lib/homensai-ov/lua/?.lua;'..package.path
local json=require('cjson')
local P=require('ov_ovprof')
local O=require('ov_ovpn')
local I=require('ov_import')
local D=require('ov_dns')

local function strip(v)
  if v==json.null then return nil end
  if type(v)~='table' then return v end
  local out={}
  for k,x in pairs(v) do out[k]=strip(x) end
  return out
end
local function nul(v) if v==nil then return json.null end;return v end

local FN={
  ['prof.parse']=function(t) local a,b,c=P.parse_profile(t);return {nul(a),nul(b),nul(c)} end,
  ['prof.merge']=function(items) local a,b,c=P.merge(items);return {nul(a),nul(b),c} end,
  ['prof.login_text']=function(t) local u,p=P.login_text(t);return {nul(u),nul(p)} end,
  ['ovpn.argv']=function(spec,rd) local a,b=O.argv(spec,rd);return {nul(a),nul(b)} end,
  ['import.list_paths']=function(t) return I.ovpn_list_paths(t) end,
  ['import.profile_paths']=function(t,l) return I.ovpn_profile_paths(t,l) end,
  ['import.auth_paths']=function(p) return I.ovpn_auth_paths(p) end,
  ['import.lane_paths']=function(t) return I.lane_list_paths(t) end,
  ['import.list_secs']=function(t) return I.list_secs(t) end,
  ['import.read_ok']=function(p,k) return I.read_ok(p,k) end,
  ['import.gl']=function(t,o) local m,s=I.import_gl(t,o);return {m,s} end,
  ['dns.servers_text']=function(m,d,ld,lp,ov) return D.servers_text(m,d,ld,lp,ov) end,
}

local f=assert(io.open(arg[2],'rb'));local raw=f:read('*a');f:close()
local cases=json.decode(raw).fns
local out={}
for i,c in ipairs(cases) do
  local n=#c.args  -- counted BEFORE the nulls are stripped (a trailing null is an argument)
  local args=strip(c.args)
  local fn=FN[c.fn] or error('unknown fn '..tostring(c.fn))
  out[i]={fn=c.fn,out=fn(unpack(args,1,n))}
end
print(json.encode(out))
