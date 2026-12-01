#!/bin/sh
set -eu
umask 077
package_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
py="$HOME/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/bin/python3"
if [ ! -x "$py" ]; then py=python3; fi
export PYTHONDONTWRITEBYTECODE=1
exec "${JOBDEVELOP_PYTHON:-$py}" "$package_dir/jobdevelop/scripts/install_skill.py" "$@"
