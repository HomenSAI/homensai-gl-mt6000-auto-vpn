-- a12-70 F-H1: a uloop stub with the reference semantics of the libubox Lua binding (libubox 2021-05-16 lua/uloop.c,
-- the version GL 4.x ships; private/c-build/src/libubox-2021-05-16-b14c4688/lua/uloop.c):
--   * uloop.timer(fn)/fd_add/process put the callback into the GLOBAL table __uloop_cb with luaL_ref (free list in
--     slot 0, Lua 5.1 lauxlib); fd_add also puts the fd argument into __uloop_fds;
--   * a timer that FIRES only reads its callback (ul_timer_cb: lua_rawgeti) - the reference stays;
--   * the reference is dropped only by timer:cancel() or the timer's __gc (ul_timer_free), by ufd:delete()/__gc
--     (ul_ufd_delete), and for a process when it exits (ul_process_cb) or by process:delete()/__gc (ul_process_free);
--   * the C side (the uloop timeout/fd/process lists) holds the C struct only, never the Lua userdata.
-- A second cancel/delete of the same object would luaL_unref the same slot twice and corrupt the free list in the real
-- binding; the stub raises 'double unref' instead so a test sees it.
-- U.cb_count() = the live callbacks in __uloop_cb (the field lua-monitor-mem.json should report), U.advance(ms) fires
-- the due timers in deadline order, U.exit(pid, code) ends a child, U.ready(fd) runs an fd callback.
local M={}

function M.new()
  local U={ULOOP_READ=1,ULOOP_WRITE=2}
  local cbt,fds={},{}
  _G.__uloop_cb=cbt;_G.__uloop_fds=fds
  local live={}   -- slot -> true while referenced (the strict double-unref check)
  local now,seq=0,0
  local timers,procs,ufds={},{},{}
  local next_pid=1000
  U.fail_set=false

  local function ref(t,v)  -- luaL_ref (Lua 5.1)
    local r=tonumber(rawget(t,0)) or 0
    if r~=0 then rawset(t,0,rawget(t,r)) else r=#t+1 end
    rawset(t,r,v)
    if t==cbt then live[r]=true end
    return r
  end
  local function unref(t,r)  -- luaL_unref (Lua 5.1)
    if t==cbt then
      if not live[r] then error('double unref of __uloop_cb slot '..tostring(r),2) end
      live[r]=nil
    end
    rawset(t,r,rawget(t,0));rawset(t,0,r)
  end
  local function object(methods,gc)
    local ud=newproxy(true)
    local mt=getmetatable(ud)
    mt.__index=methods
    mt.__gc=function() mt.__gc=nil;gc() end
    return ud,mt
  end

  function U.timer(fn,ms)
    if type(fn)~='function' then error('invalid arg list',2) end
    local entry={r=ref(cbt,fn),pending=false}
    local mt
    local function free()  -- ul_timer_free: cancel, __gc=nil, luaL_unref
      entry.pending=false;timers[entry]=nil
      mt.__gc=nil
      unref(cbt,entry.r)
    end
    local methods={}
    function methods.set(_,value)
      if U.fail_set or type(value)~='number' then error('invalid arg list',2) end
      seq=seq+1;entry.due=now+value;entry.seq=seq;entry.pending=true;timers[entry]=true
    end
    function methods.remaining() return entry.pending and entry.due-now or -1 end
    function methods.cancel() free() end
    local ud
    ud,mt=object(methods,function() entry.pending=false;timers[entry]=nil;unref(cbt,entry.r) end)
    if ms then methods.set(ud,ms) end
    return ud
  end

  function U.fd_add(fd,fn,flags)
    if not flags or flags==0 then error('flags cannot be zero',2) end
    if type(fn)~='function' then error('bad argument #2',2) end
    local entry={r=ref(cbt,fn),fr=ref(fds,fd),fd=fd}
    local mt
    local function free() ufds[entry]=nil;mt.__gc=nil;unref(cbt,entry.r);unref(fds,entry.fr) end
    local ud
    ud,mt=object({delete=function() free() end},function() ufds[entry]=nil;unref(cbt,entry.r);unref(fds,entry.fr) end)
    ufds[entry]=true
    return ud
  end

  function U.process(path,args,env,fn)
    if type(fn)~='function' then error('invalid arg list',2) end
    next_pid=next_pid+1
    local entry={r=ref(cbt,fn),pid=next_pid}
    local mt
    local function free()  -- ul_process_free
      mt.__gc=nil
      if entry.r then procs[entry.pid]=nil;unref(cbt,entry.r);entry.r=nil end
    end
    local ud
    ud,mt=object({delete=function() free() end,pid=function() return entry.pid end},function()
      if entry.r then procs[entry.pid]=nil;unref(cbt,entry.r);entry.r=nil end
    end)
    procs[entry.pid]=entry
    return ud
  end

  -- the event loop side
  function U.advance(ms)
    local target=now+ms
    while true do
      local best
      for entry in pairs(timers) do
        if entry.pending and entry.due<=target and (not best or entry.due<best.due or (entry.due==best.due and entry.seq<best.seq)) then best=entry end
      end
      if not best then break end
      if best.due>now then now=best.due end
      best.pending=false;timers[best]=nil  -- uloop_process_timeouts removes the timeout before the callback
      cbt[best.r]()                         -- ul_timer_cb: lua_rawgeti only, the reference stays
    end
    now=target
  end
  function U.exit(pid,code)  -- ul_process_cb: the reference is dropped before the call
    local entry=procs[pid]
    if not entry or not entry.r then return false end
    procs[pid]=nil
    local fn=cbt[entry.r];unref(cbt,entry.r);entry.r=nil
    fn(code or 0)
    return true
  end
  function U.ready(fd)
    for entry in pairs(ufds) do if entry.fd==fd then cbt[entry.r](fd,U.ULOOP_READ);return true end end
    return false
  end
  function U.pids() local out={};for pid in pairs(procs) do out[#out+1]=pid end;table.sort(out);return out end
  function U.pending_timers() local n=0;for _ in pairs(timers) do n=n+1 end;return n end
  function U.cb_count() local n=0;for k,v in pairs(cbt) do if k~=0 and type(v)=='function' then n=n+1 end end;return n end
  function U.now() return now end
  return U
end

return M
