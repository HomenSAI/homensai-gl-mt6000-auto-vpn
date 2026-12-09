#!/bin/sh
# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
# DEVELOPER SHORTCUT, NOT A GATE. Changed files (git diff HEAD + untracked, or the files given as arguments) -> the test modules that
# cover them, run in parallel. Test-file edits map to their module (and to modules naming that data/driver file); a product file maps
# to the modules that mention it. Anything unclear (shared helpers, fixtures, run_tests.sh, git not usable, nothing mapped, a product
# file named by more than 12 modules) falls back to the FULL run. A pass here does NOT replace router/ownvpn/run_tests.sh:
# run that before a commit. Usage (same image as run_tests.sh):  sh router/ownvpn/run_affected.sh [changed files...]
set -eu
here=$(cd "$(dirname "$0")" && pwd)
if [ $# -gt 0 ]; then
  files="$*"
else
  # from the repository root (product files live outside router/ownvpn); any git failure = unsure = the full run
  top=$(cd "$here" && git rev-parse --show-toplevel 2>/dev/null) || top=""
  files=""
  if [ -n "$top" ] && d=$(cd "$top" && git diff --name-only HEAD 2>/dev/null) && u=$(cd "$top" && git ls-files --others --exclude-standard 2>/dev/null); then
    files=$(printf '%s
%s
' "$d" "$u" | sed '/^$/d')
  fi
  [ -n "$files" ] || files="UNSURE-no-git-info"
fi
if [ -f "$here/tests/lua/strict_fmt_init.lua" ]; then LUA_INIT="@$here/tests/lua/strict_fmt_init.lua"; export LUA_INIT; fi
cd "$here/tests"
# shellcheck disable=SC2086
exec python3 -B "$here/ov_parallel.py" --affected $files
