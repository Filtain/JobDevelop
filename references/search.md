# 平台检索

有 Python 时在当前求职工作区运行。命令中的 `RUN` 按[运行方式](hosts.md)替换。没有本机运行权限时，使用当前助手已授权的连接器和公开搜索。将下例中的检索词换成用户实际确认的方向。本人可以完成登录时使用交互模式，无人值守时省略 `--interactive`。

```sh
RUN search --profile default --board-keyword '后端开发' \
  --keyword '后端开发 日常实习 招聘' --english 'Backend Engineering Intern China' \
  --interactive --out .runtime/profiles/default/sources.json
```

读取 sources.json 的实际状态和记录。每轮通常至多审阅 20 条线索。可重复传入 `--keyword`、`--board-keyword` 和 `--english`，并可用 `--city 上海` 为 BOSS 和实习僧浏览器检索及公开检索词指定城市。提供 `--board-keyword` 时，BOSS 和实习僧使用这些岗位词，多关键词浏览器检索会复用同一会话。多关键词结果在同一平台聚合，`queries` 保存各关键词的状态和后续公开检索词。

用 `--platforms boss,shixiseng,linkedin,xhs` 的子集单独重试平台。只需传所选平台的关键词，输出只含所选平台，重试使用独立的 `--out` 文件，入库时汇总本轮四个平台的实际结果。小红书支持 1 至 4 个 `--keyword`，全部词合计默认尝试读取 8 篇不同笔记，可用 `--xhs-limit` 调低。其他平台每个关键词默认最多读取 4 条，可用 `--board-limit` 调整。使用岗位词检索，个人简历及联系方式留在工作区。

| 平台 | 首选路径 | 受限时如何继续 |
| --- | --- | --- |
| BOSS 直聘 | 优先用求职者端的只读 MCP 按岗位词搜索，按返回的职位 ID 取 JD。接入方式见下文。 | MCP 缺失、需要授权或仅返回列表时，由当前对话执行 `fallback_query`，打开实际单岗。只有索引摘要时记为线索。 |
| 实习僧 | 配有 SHIXISENG_APP_ID、SHIXISENG_APP_SECRET 及商户出口 IP 白名单时走商户 API；否则读取公开职位页。 | 无浏览器依赖或读取受限时按返回的 `fallback_query` 限定 shixiseng.com/intern/ 查找单岗，注意“当前职位已下线”与截止日期。 |
| 领英 | `use_web_search` 表示须由当前对话实际执行返回的两条查询，再阅读 jobs/view/ 单岗。已配置的 FANTASTIC_JOBS_API_KEY 可启用按额度使用的第三方数据接口。 | 如需要会员查看且用户希望打开该岗位，执行 `RUN login-linkedin "单岗HTTPS链接"`，由本人在官网登录，可接收用户提供的 JD。 |
| 小红书 | 使用本机只读 MCP 搜索、读正文。交互模式在登录过期时显示二维码。具有 social_data 工具时也可查询 capabilities 和 connection_status，再用 search 结果的 ID 和 token 调 detail。 | 本机已有服务可用 `RUN xhs-setup --check-only` 验收；首次安装入口为 `RUN xhs-setup`，需本人在交互终端扫码，内置安装器适用于 Apple Silicon Mac。 |

若已从一条通路取得足够资料，复用它；若一处受限，继续其他来源。分别记录查了什么、读到列表还是正文、为何受限。搜索索引可能保留过期岗位。小红书需区分招聘原帖、求职自述与教程，并保存去除会话令牌的公开链接。集成依赖本机服务时，远程定时环境需要单独验证可达性。

### BOSS MCP 接入

- **已在当前助手连接服务。** `use_connected_mcp` 表示本轮待查。在当前会话发现 BOSS / zhipin 工具，核对服务说明是否通过后端读取求职者岗位。按实际工具签名执行关键词搜索，使用同一条结果的 ID 读取详情。仅提供推荐流、招聘者查人、使用浏览器驱动或实现不明的服务，均转到 `fallback_query`。把实际使用的来源、可读列表数和取得的 JD 数写入本轮 coverage。
- **已有只读 HTTP MCP 地址。** 在运行环境中设置 `BOSS_MCP_URL` 为已核实服务的 Streamable HTTP 端点。如服务需要 Bearer 认证，设置 `BOSS_MCP_TOKEN`。地址可用 HTTPS 或本机回环 HTTP。下次执行同一条 `search` 命令即会连接。适配器支持 `search_jobs` 或 `search_boss_jobs` 的 `keyword` / `query` 参数，以及 `get_job_detail` 或 `get_boss_job_detail` 的 `job_id` / `id` 参数。搜索详情数受 `--board-limit` 控制。服务工具或结果格式不同，由已连接该服务的助手 按实际签名调用。包内不附带 BOSS 服务地址或账号。
- **交互登录。** 接口提示需授权时，引导本人在服务提供的官方授权入口完成登录并重试。无人值守时记录限制并继续公开检索。用户明确选择浏览器检索时在命令中加 `--boss-source browser`，需要本人登录时同时加 `--interactive`。`--interactive` 单独使用时，BOSS 仍走 MCP。

先运行 `RUN doctor` 检查本机依赖和查询路径。浏览器支持标准 Node 环境中的 Playwright 和工作区安装。可用 `JOBDEVELOP_NODE_MODULES` 指定模块目录。浏览器缺失时可用当前会话的公开检索。诊断信息保留错误类别和可用的原因，隐藏连接器凭据。
