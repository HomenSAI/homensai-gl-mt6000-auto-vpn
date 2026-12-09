-- Runs lua/vpn_import.lua on JSON input and prints the results (router/tests/test_vpn_import.py compares them).
-- usage: lua5.1 vpn_import_driver.lua <lib dir> <input.json>
--   input: {"parse": [[kind, text], ...], "requests": [{platform, existing, body}, ...]}
package.path=arg[1]..'/lua/?.lua;'..package.path
local json=require('cjson')
local v=require('vpn_import')
local f=assert(io.open(arg[2],'rb'));local input=json.decode(f:read('*a'));f:close()
local function str_or_nil(x) if type(x)=='string' then return x end;return nil end
local out={parse={},requests={}}
for i,item in ipairs(input.parse or {}) do
  local config,bad
  if item[1]=='wireguard' then config,bad=v.parse_wireguard(item[2])
  else config,bad=v.parse_openvpn(item[2],str_or_nil(item[3]),str_or_nil(item[4])) end
  if config then
    local text=config.kind=='openvpn' and v.render_openvpn(config,'tun_x','/etc/openvpn/x.auth') or json.null
    out.parse[i]={summary=v.summary(config,json.null),rendered=text}
  else out.parse[i]={refusal={bad.code,bad.line,bad.detail}} end
end
for i,item in ipairs(input.requests or {}) do
  local result,bad=v.request(item.body,item.platform,item.existing,json.null)
  if result then out.requests[i]={summary=result.summary,plan=result.plan or json.null}
  else out.requests[i]={refusal={bad.code,bad.line,bad.detail}} end
end
-- apply with a recording fake I/O: {"apply": [{"writes": plan, "fail_on": "text in a uci argument" | null, "exists": [paths],
--   "fail_steps": [n, ...] (the n-th execute call fails), "fail_from": n | null (every call from the n-th on fails)}]}
out.apply={}
for i,item in ipairs(input.apply or {}) do
  local calls,files,exists,n={},{},{},0
  local fail_steps={};for _,k in ipairs(type(item.fail_steps)=='table' and item.fail_steps or {}) do fail_steps[k]=true end
  for _,p in ipairs(item.exists or {}) do exists[p]=true end
  local code=v.apply(item.writes,{
    exists=function(path) return exists[path]==true or files[path]~=nil end,
    write=function(path,mode,content) files[path]=content;calls[#calls+1]='write '..path..' '..string.format('%o',mode);return true end,
    remove=function(path) files[path]=nil;calls[#calls+1]='remove '..path end,
    execute=function(argv)
      local line=table.concat(argv,' ');calls[#calls+1]=line;n=n+1
      if type(item.fail_on)=='string' and line:find(item.fail_on,1,true) then return 1 end
      if fail_steps[n] or (type(item.fail_from)=='number' and n>=item.fail_from) then return 1 end
      return 0
    end})
  local left={}
  for path in pairs(files) do left[#left+1]=path end
  table.sort(left)
  out.apply[i]={code=code or json.null,calls=calls,files=left}
end
out.proto={}
for i,item in ipairs(input.proto or {}) do out.proto[i]=v.proto_notice(item[1],item[2]) or json.null end
print(json.encode(out))
