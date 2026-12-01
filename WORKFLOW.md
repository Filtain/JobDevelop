# JobDevelop 求职工作流

可以在 WorkBuddy、豆包工作、Codex 或其他支持技能、文件或命令的助手中使用。把同一份求职工作区交给有访问权限的助手，可继续已有档案。各客户端导入、权限要求和文件接续见[跨助手说明](references/hosts.md)。

## 开始

在选定的助手中发送「使用 JobDevelop 开始求职」。沿用档案时提供档案名，新用户先提供简历并核对项目，再确认公司、岗位和硬条件。维护程序时从用户指定的操作开始。

工作区的 [SKILL.md](SKILL.md) 是求职流程入口。用按平台的[检索规则](references/search.md)查真实单岗，按[批次格式](references/batch.md)记录各平台覆盖、JD、证据和在招状态。意向变化后旧岗位进入待重评。只根据用户明确表达更新偏好或投递决定。[反馈用法](references/feedback.md)

## 本地运行

通用命令使用当前 Python 和显式工作区。macOS、Linux 也可从项目使用 `./jobflow` 简写。下面路径换成实际位置。Windows 可用 `py -3`，参数使用相同格式。

```sh
python3 scripts/run.py --workspace . version
python3 scripts/run.py --workspace . doctor
python3 scripts/run.py --workspace . profiles
python3 scripts/run.py --workspace . --profile PROFILE show
```

完整匹配后执行 `save`、`run-report`、`export`。原简历、项目、配置、浏览器会话和投递回执留在 `.runtime/`，Excel 默认保存在 `outputs/<档案名>-岗位清单.xlsx`。首页显示新增、变化、截止日期和平台覆盖。

只有文件和联网能力的助手可交付批次 JSON 和表格，由有工作区访问权限的环境入库。用户选择具体岗位并要求发送后，按[本机邮件流程](references/mail.md)确认。无人值守任务到表格交付为止。
