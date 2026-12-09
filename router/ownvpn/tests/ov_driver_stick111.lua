-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-111 stick trust: the Lua side of test_ov_stick111.py (the pure ov_stick functions and the Telegram inbox parser).
-- One JSON case on stdin -> one JSON answer on stdout. usage: lua5.1 ov_driver_stick111.lua <module lua dir> <homensai-vpn lua dir>
local dir,vdir=arg[1],arg[2]
package.path=dir..'/?.lua;'..vdir..'/?.lua;'..package.path
local json=require('cjson')
local function strip(v)
  if v==json.null then return nil end
  if type(v)~='table' then return v end
  local o={}
  for k,x in pairs(v) do o[k]=strip(x) end
  return o
end
local case=strip(json.decode(io.read('*a')))
local function nul(v) if v==nil then return json.null end;return v end
local SK=require('ov_stick')
local function unhex(h) return (string.gsub(h,'..',function(c) return string.char(tonumber(c,16)) end)) end
local out={}
for _,s in ipairs(case.steps) do
  local r
  if s.op=='sha' then r=SK.sha256_hex(s.text)
  elseif s.op=='hmac' then r=SK.hmac_hex(s.key,s.msg)
  elseif s.op=='pinok' then r=SK.pin_ok(s.pin)
  elseif s.op=='pinhash' then r=SK.pin_hash(s.salt,s.pin)
  elseif s.op=='pinclean' then r=nul(SK.pin_clean(s.x))
  elseif s.op=='pinseq' then
    local rec=SK.pin_clean(s.rec)
    r={}
    for _,t in ipairs(s.tries) do
      local res,n
      res,rec,n=SK.pin_try(rec,t[1],t[2],t[3])
      r[#r+1]={res,n,rec}
    end
  elseif s.op=='lockfor' then r=SK.lock_for(s.n)
  elseif s.op=='rcode' then r=nul(SK.reset_code(unhex(s.raw)))
  elseif s.op=='rnorm' then r=nul(SK.reset_norm(s.text))
  elseif s.op=='rclean' then local x=SK.reset_clean(s.x);r={x.times,nul(x.code)}
  elseif s.op=='rrate' then local ok,k=SK.reset_rate(s.times,s.wall);r={ok,k}
  elseif s.op=='rtry' then local res,x=SK.reset_try(SK.reset_clean(s.x),s.text,s.now);r={res,x.times,nul(x.code)}
  elseif s.op=='decide' then r=SK.decide(s.k,s.i,s.mode,s.warn,s.pin,s.prep,s.marked)
  elseif s.op=='tmode' then r=SK.trust_mode(s.x)
  elseif s.op=='mtext' then r=SK.mark_text(s.key,s.idn,s.mid)
  elseif s.op=='mok' then r=SK.mark_ok(s.key,s.idn,s.text)
  elseif s.op=='hadd' then r=SK.hist_add(s.items,s.idn,s.state,s.how,s.day)
  elseif s.op=='hclean' then r=SK.hist_clean(s.x)
  elseif s.op=='inclean' then local a,b,c=SK.in_clean(s.x);r={a,b,c}
  elseif s.op=='askclean' then r=nul(SK.ask_clean(s.x,s.clock))
  elseif s.op=='words' then r=SK.stick_words(s.idn)
  elseif s.op=='view' then r=SK.view(s.mode,s.pin and SK.pin_clean(s.pin) or nil,SK.reset_clean(s.reset),s.hist,s.known,s.boot,s.now,s.ask)
  elseif s.op=='index' then r=SK.index_html(s.info)
  elseif s.op=='intext' then r=require('telegram').inbox_text(s.text);if r then r={r[1],nul(r[2])} else r=json.null end
  elseif s.op=='inparse' then
    local canon=require('canon')
    local a,b,c,d,e=require('telegram').inbox_parse(canon.decode(s.body),s.chat,s.qmid)
    r={a,nul(b),c,d,e}
  end
  out[#out+1]=nul(r)
end
print(json.encode(out))
