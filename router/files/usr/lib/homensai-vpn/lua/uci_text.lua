-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- One option of /etc/config/homensai_vpn read from the file text, without a process (code review 10.11.2026 No 7).
-- Lua twin of uci_text.py (shared cases: router/tests/uci_text_cases.json). UCI writes `option name 'value'`, but a
-- hand-edited file may hold "value" or a bare word; all three mean the same value. Only the section named `main`
-- counts (and lines before the first `config`); when an option repeats, the last one wins, as in uci. Boolean words
-- follow uci: 0/no/off/false/disabled and 1/yes/on/true/enabled (any letter case).
local M={}
M.FALSE={['0']=true,no=true,off=true,['false']=true,disabled=true}
M.TRUE={['1']=true,yes=true,on=true,['true']=true,enabled=true}
M.MAX_TEXT=262144

-- one value token at the start of `rest` followed only by blanks or a # comment -> the value, or nil
local function value_of(rest)
  local v,tail=string.match(rest,"^'([^']*)'(.*)$")
  if v==nil then v,tail=string.match(rest,'^"([^"]*)"(.*)$') end
  if v==nil then v,tail=string.match(rest,"^([^ \t'\"#]+)(.*)$") end
  if v==nil then return nil end
  if string.find(tail,'^[ \t]*$') or string.find(tail,'^[ \t]*#') then return v end
  return nil
end
M.value_of=value_of

-- the value of `option <name>` in the section named `section` (default 'main', or before any section), nil when absent
function M.option(text,name,section)
  section=section or 'main'
  if type(text)~='string' or #text>M.MAX_TEXT or type(name)~='string' then return nil end
  local inside,value=true,nil
  for line in string.gmatch(string.gsub(text,'\r','')..'\n','([^\n]*)\n') do
    local kind,rest=string.match(line,'^[ \t]*config[ \t]+([^ \t]+)(.*)$')
    if kind then
      local label=nil
      local after=string.match(rest,'^[ \t]+(.*)$')
      if after and after~='' and not string.find(after,'^#') then label=value_of(after) end
      inside=label==section
    elseif inside then
      local key,tail=string.match(line,'^[ \t]*option[ \t]+([%w_]+)[ \t]+(.*)$')
      if key==name then
        local v=value_of(tail)
        if v~=nil then value=v end
      end
    end
  end
  return value
end

-- true when the option is set to a uci 'false' word
function M.off(text,name,section)
  local v=M.option(text,name,section)
  return v~=nil and M.FALSE[string.lower(v)]==true
end

-- true when the option is set to a uci 'true' word
function M.on(text,name,section)
  local v=M.option(text,name,section)
  return v~=nil and M.TRUE[string.lower(v)]==true
end

return M
