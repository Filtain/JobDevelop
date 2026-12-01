#!/bin/sh
set -eu
umask 077
project_dir=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
project_dir=${JOBDEVELOP_WORKSPACE:-$project_dir}
mkdir -p "$project_dir/.runtime"
cd "$project_dir/.runtime"
if [ ! -x ./bin/xiaohongshu-mcp-darwin-arm64 ]; then
  printf '%s\n' 'Run python3 scripts/setup_xhs.py from the project root first.' >&2
  exit 2
fi
# Stay in the foreground so the owner can stop the server normally.
# This does not install a launch agent, modify global agent configuration, or persist secrets in the package.
export COOKIES_PATH="$project_dir/.runtime/cookies.json"
exec ./bin/xiaohongshu-mcp-darwin-arm64 -headless=true -port=127.0.0.1:18060
