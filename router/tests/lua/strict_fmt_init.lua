-- a12-72d: LUA_INIT=@<this file> runs a whole Lua test under the Lua 5.3 string.format emulation (see strict_fmt.lua)
local src=debug.getinfo(1,'S').source:gsub('^@','')
local dir=src:match('^(.*)/[^/]*$') or '.'
dofile(dir..'/strict_fmt.lua').install()
