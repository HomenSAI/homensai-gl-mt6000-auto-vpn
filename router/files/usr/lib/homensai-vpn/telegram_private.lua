-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Root-only pipe, never a public RPC result. Read credentials/config atomically.
local c=require('uci').cursor()
local json=require('cjson')
local s=c:get_all('homensai_vpn','main') or {}
local out={}
for _,key in ipairs({'telegram_enabled','telegram_token','telegram_chat','telegram_interval',
  'telegram_schedule','telegram_hour','telegram_weekly','telegram_monthly','telegram_items','telegram_layout','telegram_what',
  'appearance_language'}) do  -- a12-112: the page language of the Telegram texts (owner 02.12.2026 14:02)
  out[key]=s[key] or ''
end
io.write(json.encode(out))
