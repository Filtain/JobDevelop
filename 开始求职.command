#!/bin/sh
set -eu
project_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
printf '%s\n' '在你使用的 Agent 中打开此工作区，然后发送下面这句：' ''
printf '使用 JobDevelop 开始求职。读取这个工作区的 WORKFLOW.md，沿用我确认过的档案。\n\n'
printf '工作区：%s\n使用说明：%s/WORKFLOW.md\n' "$project_dir" "$project_dir"
