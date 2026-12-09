-- Runs lua/plain_openwrt.lua on router/tests/plain_openwrt_cases.json and prints every result as one JSON document;
-- router/tests/test_plain_openwrt.py compares it with the expected values (the Python twin is checked there directly).
-- usage: lua5.1 plain_openwrt_driver.lua <lib dir> <cases.json>
package.path=arg[1]..'/lua/?.lua;'..package.path
local json=require('cjson')
local plain=require('plain_openwrt')
local f=assert(io.open(arg[2],'r'));local cases=json.decode(f:read('*a'));f:close()
local function files_reader(files)
  return function(path) local v=files[path];if type(v)=='string' then return v end;return nil end
end
local out={platform={},release={},channels={},plan={},request={},openvpn_facts={},binding={}}
for i,c in ipairs(cases.platform) do out.platform[i]=plain.platform(files_reader(c.files)) end
for i,c in ipairs(cases.release) do local v=plain.release(c.text);out.release[i]=v==nil and json.null or v end
for i,c in ipairs(cases.channels) do out.channels[i]=plain.channels(c.network,c.openvpn,c.facts,json.null) end
for i,c in ipairs(cases.plan) do
  local steps,code=plain.plan(c.row,c.action)
  out.plan[i]={steps=steps or json.null,code=code or json.null}
end
for i,c in ipairs(cases.request.cases) do
  local checked,code=plain.request(c.body,c.platform,cases.request.rows)
  out.request[i]={steps=checked and checked.steps or json.null,id=checked and checked.row.id or json.null,code=code or json.null}
end
for i,c in ipairs(cases.openvpn_facts) do out.openvpn_facts[i]=plain.openvpn_facts(c.sections,files_reader(c.files)) end
for i,c in ipairs(cases.binding) do
  local b=plain.device_binding(c.device,c.answers,c.ifindex)
  if b.code==nil then b.code=json.null end
  out.binding[i]=b
end
print(json.encode(out))
