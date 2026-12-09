-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module, stage Ф1: the enable gate (pure). Python twin: py/ov_gate.py (the reference; read its header).
--   M.check(facts,allow,boot) -> {code,ok,reasons}: one code per real reason, the first one is the answer.
local codes=require('ov_codes')
local M={}
M.ALLOW_DEFAULT={boards={}}
-- a72c B1: the values READ ON THE ROUTERS (py/ov_gate.SHIPPED_ALLOW) - every other board needs the owner's gate-allow.json
-- a12-111 (owner 01.12): + the MT6000, exact entry from its read-only facts of 27.11 (same firmware, same vpn-client pin)
M.SHIPPED_ALLOW={boards={['glinet,mt3000-snand']={firmware={'4.11.0'},
  vpn_client_sha256={'3b751f0691202bc930b8113d7b55d0a38003369c015c672d0797723f1aa79e9a'}},
  ['glinet,gl-mt6000']={firmware={'4.11.0'},
  vpn_client_sha256={'3b751f0691202bc930b8113d7b55d0a38003369c015c672d0797723f1aa79e9a'}}}}
M.AUTO_PHASES={STARTING=true,RUNNING=true,STOPPING=true,HELD=true}
M.FW_BACKENDS={nft=true,ipt=true}
local function C(key) return codes.code(key) end
local function contains(list,v)
  for _,x in ipairs(type(list)=='table' and list or {}) do if x==v then return true end end
  return false
end

-- Fable F-M3: the facts behind each refusal; a refusal whose fact could not be read is not a confirmed refusal
M.ABSENT='absent'  -- -73 indep: GL's VPN service removed (see py ABSENT)
M.FACTS={['OWN-OFF']={'setting'},['OWN-GATE-BOARD']={'board','firmware'},['OWN-GATE-INIT-HASH']={'init_sha256'},
  ['OWN-GATE-OFFLOAD']={'offload'},['OWN-GATE-AUTO-ON']={'auto_on'},['OWN-GATE-NO-FW']={'fw'}}
-- a72c B1: SHIPPED_ALLOW plus the owner's gate-allow.json (any damaged shape is ignored); a fresh copy
function M.effective_allow(extra)
  local boards={}
  for b,v in pairs(M.SHIPPED_ALLOW.boards) do
    local fwv,hs={},{}
    for i,x in ipairs(v.firmware) do fwv[i]=x end
    for i,x in ipairs(v.vpn_client_sha256) do hs[i]=x end
    boards[b]={firmware=fwv,vpn_client_sha256=hs}
  end
  if type(extra)=='table' and type(extra.boards)=='table' then
    for b,v in pairs(extra.boards) do
      if type(b)=='string' and type(v)=='table' then
        local e=boards[b]
        if e==nil then e={firmware={},vpn_client_sha256={}};boards[b]=e end
        for _,k in ipairs({'firmware','vpn_client_sha256'}) do
          if type(v[k])=='table' then
            for _,x in ipairs(v[k]) do
              if type(x)=='string' and not contains(e[k],x) then e[k][#e[k]+1]=x end
            end
          end
        end
      end
    end
  end
  return {boards=boards}
end

local function nnum(v) if type(v)=='number' then return v end;return 0 end

-- a72c B0: does the PRODUCT's Auto run? -> true | false | nil (unknown). live = the parsed `ubus call homensai-vpn auto_live` or nil;
-- files = {pair=, legacy=, stop=}: a table, nil (no such file) or false (unreadable) (py twin: auto_running)
function M.auto_running(live,files)
  if type(live)=='table' and type(live.auto_control)=='table' then
    local ac=live.auto_control
    if ac.requested=='on' or (type(ac.pair_phase)=='string' and M.AUTO_PHASES[ac.pair_phase]) then return true end
    if ac.requested=='off' then return false end
    return nil
  end
  if type(files)~='table' then return nil end
  for _,k in ipairs({'pair','legacy','stop'}) do
    local v=files[k]
    if v==false or (v~=nil and type(v)~='table') then return nil end
  end
  local pair,legacy,stop=files.pair or {},files.legacy or {},files.stop or {}
  local mode=(legacy.mode=='on' or legacy.mode=='off') and legacy.mode or 'off'
  local stop_t=nnum(stop.requested)
  if stop_t>=nnum(legacy.time) then mode='off' end
  if (pair.mode=='on' or pair.mode=='off') and nnum(pair.time)>stop_t then mode=pair.mode end
  return mode=='on'
end

function M.confirmed(res,unread)
  local bad={}
  for _,f in ipairs(unread or {}) do bad[f]=true end
  local by_code={}
  for k,v in pairs(M.FACTS) do by_code[C(k)]=v end
  local out={}
  for _,c in ipairs(type(res)=='table' and res.reasons or {}) do
    local ok=true
    for _,f in ipairs(by_code[c] or {}) do if bad[f] then ok=false end end
    if ok then out[#out+1]=c end
  end
  return out
end

function M.check(facts,allow,boot)
  local f=type(facts)=='table' and facts or {}
  local a=(type(allow)=='table' and type(allow.boards)=='table') and allow or M.ALLOW_DEFAULT
  local reasons={}
  local function add(key) reasons[#reasons+1]=C(key) end
  if f.setting~='on' then add('OWN-OFF') end
  if not boot and f.mark~=true then add('OWN-GATE-NO-MARK') end
  local b=type(f.board)=='string' and a.boards[f.board] or nil
  if type(b)~='table' or not contains(b.firmware,f.firmware) then add('OWN-GATE-BOARD')
  elseif not contains(b.vpn_client_sha256,f.init_sha256) and f.init_sha256~=M.ABSENT then add('OWN-GATE-INIT-HASH') end  -- -73 indep
  local t=type(f.tools)=='table' and f.tools or {}
  if not (t.wg==true and t.nft==true and t.proto==true) then add('OWN-GATE-TOOLS') end
  local fwb=t.fw
  if fwb==nil then fwb='nft' end
  if not M.FW_BACKENDS[fwb] then add('OWN-GATE-NO-FW') end  -- a72c B7: no nft NAT and no iptables nat = no masquerade, no DNS redirect
  if f.offload~=false then add('OWN-GATE-OFFLOAD') end  -- also at boot / every 30 s (offload bypasses nft)
  if f.mark_conflict==true then add('OWN-MARK-CONFLICT') end  -- stage A (№14): foreign marks in our lane mask
  if not boot then
    if f.auto_on~=false then add('OWN-GATE-AUTO-ON') end
    if f.journal_open==true or f.gl_switching==true then add('OWN-GATE-BUSY') end
  end
  if #reasons>0 then return {code=reasons[1],ok=false,reasons=reasons} end
  return {code=C('OWN-GATE-OK'),ok=true,reasons={}}
end

-- a12-108 fw: THE FIRMWARE COMPATIBILITY CHECK (py/ov_gate.fw_compat is the reference; read its comment)
M.FP_KEYS={'board','firmware','build','kernel','init_sha256'}
M.FP_NAMES={init_sha256='vpn_client'}
M.FW_READ={board=true,firmware=true,init_sha256=true}
function M.fw_compat(facts,allow,seen,used)
  local f=type(facts)=='table' and facts or {}
  local a=(type(allow)=='table' and type(allow.boards)=='table') and allow or M.ALLOW_DEFAULT
  local g=M.check({setting='on',mark=true,board=f.board,firmware=f.firmware,init_sha256=f.init_sha256,tools=f.tools,offload=false},a,true)
  local why={}
  for _,r in ipairs(g.reasons) do
    if r==C('OWN-GATE-BOARD') then
      why[#why+1]=(type(f.board)=='string' and a.boards[f.board]~=nil) and 'firmware' or 'board'
    elseif r==C('OWN-GATE-INIT-HASH') then why[#why+1]='vpn_client'
    elseif r==C('OWN-GATE-TOOLS') then why[#why+1]='tools' end
  end
  local unread=false
  for _,x in ipairs(type(f.unread)=='table' and f.unread or {}) do if M.FW_READ[x] then unread=true end end
  if unread or type(f.board)~='string' or type(f.firmware)~='string' then why[#why+1]='unread' end
  local s=type(seen)=='table' and seen or nil
  local changed={}
  if s~=nil then
    for _,k in ipairs(M.FP_KEYS) do if s[k]~=f[k] then changed[#changed+1]=M.FP_NAMES[k] or k end end
  end
  local relevant=used==true or (type(f.board)=='string' and a.boards[f.board]~=nil)
  if #why>0 then return {state='incompatible',code=C('OWN-FW-INCOMPATIBLE'),why=why,changed=changed,relevant=relevant} end
  if #changed>0 then return {state='changed-ok',code=C('OWN-FW-CHANGED-OK'),why={},changed=changed,relevant=relevant} end
  return {state='ok',code=C('OWN-FW-OK'),why={},changed={},relevant=relevant}
end

return M
