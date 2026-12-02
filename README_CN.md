<h1 align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/logo-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="assets/logo-light.svg">
    <img alt="JobDevelop" src="assets/logo-light.svg" width="720">
  </picture>
</h1>

<h2 align="center">JobDevelop</h2>

<p align="center">
  <a href="README.md"><strong>English</strong></a>
  &nbsp;·&nbsp;
  <strong>简体中文</strong>
</p>

<p align="center">
  <a href="VERSION"><img src="https://img.shields.io/badge/version-v0.3.0-orange" alt="Version"></a>
  &nbsp;
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue.svg" alt="License"></a>
  &nbsp;
  <img src="https://img.shields.io/badge/Agent_Skills-compatible-blueviolet" alt="Agent Skills">
  &nbsp;
  <img src="https://img.shields.io/badge/privacy-local--first-2ea44f" alt="Local First">
</p>

<p align="center">
  <strong>找实习与求职的作弊码</strong> -- 自带记忆更新、从BOSS直聘、实习僧、领英、小红书快速挖掘岗位，还能一键直投。
</p>

<p align="center">
你还在为找不到实习岗位发愁吗？每天被不同的信息差轰炸<br>
你每天刷两小时招聘软件，都没人约面试，可能不是简历的问题：<br>
你找到的岗位根本不适合你，或者早就招满了，永远落后于信息差；
看昨天看过的公司，点早就下线的链接，顺便错过真正招人的小团队。<br>
<strong>JobDevelop 不做一次性搜岗玩具——它把靠运气刷实习，变成一套有记忆、会增量更新、能挖社区直招、还能一键直投的本地求职系统。</strong><br>
所有信息保存在你的本地，保护你的隐私安全<br>
别人还在靠手感拼运气刷信息流，你每天只需要打开一张已经排好队的 Excel。
</p>

---

## 🎬 它真正在干什么

绝大多数人的找实习和求职，都困在同一个低效死循环里：

> 刷 BOSS → 切实习僧 → 翻领英 → 随缘刷小红书 → 点进去发现早就停招 → 明天换个词再刷一遍同一批公司

就算把简历扔给普通网页 AI，也只是换了种方式内耗——**换个对话它就失忆，昨天刚拒掉的岗位今天又端上来，真正藏在社区里的直招它压根看不见。**

**JobDevelop** 把这套靠体力与运气的流程，变成一条自动运转的增量流水线：

🔍 扫四端真岗 → 🧠 记忆库去重 → 🎯 简历项目逐条对账 → 📊 输出「本轮变化」表 → 📩 核实邮箱一键直投

这不是"换个更好的搜索提示词"，而是**把每天 2 小时的机械刷岗，压缩成 5 分钟的精准决策**。

跑第一轮 = 四个平台的真岗按你的真实简历项目排好队。
跑一周 = 它已经记住你投过谁、跳过谁、只看哪座城、偏爱什么团队，**每天只把真正的新增和快截止的好岗推到你面前**。

<p align="center">
  <img src="assets/workbook-preview.png" alt="JobDevelop Excel 岗位看板预览（脱敏示例数据）" width="880">
  <br>
  <sub><em>JobDevelop 实际导出的 Excel 结构预览（100% 虚构示例数据）：顶部「本轮变化」摘要、语义高亮的「岗位清单」、小红书初创直招与已核实邮箱，以及自动分流的「暂不匹配」。</em></sub>
</p>

---

## 🌀 起源

> 现在的现实很残酷：不管你是什么学校出来的，**没有实习经历，就很难找到好工作**。
>
> 所有人都意识到了这一点，于是所有人都挤在同一批招聘软件里，每天机械地刷着同一批大厂、点着早就过期的链接、卷着同一批公开岗位。
>
> 真正拉开差距的，往往不是谁刷得更晚，而是**谁能第一时间看到别人刷不到的隐藏直招，并且不把时间浪费在重复和过期的岗位上**。
>
> 这就是 JobDevelop 诞生的原因——既然找实习已经卷成了一场信息战，那就别再用"失忆聊天框"打仗，把你的 AI 武装成一台真正记住你、帮你盯盘、帮你扫社区直招、还能帮你一键直投的本地雷达。
>
> —— [@Filtain](https://github.com/Filtain)

---

## ⚖️ 它和别的"AI 找工作"哪里不一样

| 别人（网页 AI / 通用 Agent） | JobDevelop |
|---|---|
| 手动切 4 个 App 慢慢刷，或搜出一堆 404 过期摘要 | **极速跨四端批量扫岗**：一次跑完 **BOSS / 实习僧 / 领英 / 小红书**，多关键词复用会话直读真实单岗 JD，核验在招与截止日 |
| 每次开新对话就失忆，**翻来覆去推同一家** | 自带**本地记忆更新系统**，跨轮自动去重、跨平台合并，首页只看**「本轮变化」** |
| 泛泛夸一句"你的背景很匹配" | 简历拆成带编号的项目证据（`E1`、`E2`…），逐条核对职责、硬门槛和缺口 |
| 只能看到大厂官网和传统招聘站 | 深入**小红书**捞出只发在社区里的初创 / 特色直招原帖 |
| 顶多给你写段求职信模板 | 核实原帖邮箱、自动挂好简历原件，**本机预览确认后一键 SMTP 直投** |

一句话：普通 AI 只是陪你"聊找工作"，**JobDevelop 直接替你极速扫全四端、记住所有偏好、挖出社区直招并把投递闭环跑完**。

---

## ⚡ 几分钟扫全四个平台，告别每天 2 小时切 App 刷岗

绝大多数人找实习最耗命的，其实是纯体力重复劳动：在 BOSS 直聘、实习僧、领英、小红书之间来回切换，反复敲同一批关键词，点开几十个帖子才发现届别不符、早就停招，或者昨天刚看过。

**JobDevelop 把这套机械刷岗压缩成一次极速扫描：**

- 🚀 **一次触发，四端同时出活**：支持多岗位词、中英文关键词和城市筛选（`--keyword` / `--board-keyword` / `--english` / `--city`），浏览器与 MCP 自动复用会话批量拉取真实单岗正文，不用再手开几十个标签页
- 🔌 **多通路智能接力与单平台重试**：优先走只读 MCP / 官方接口 / 浏览器检索，某平台受限时自动给出公开单岗补查路径，也支持用 `--platforms` 对单个平台快速补跑
- ⏱️ **先帮你筛干净，你只管看结论**：读完正文先核验在招状态、标出 7 天内截止，再拿你的简历项目逐条打分对账，**把省下来的时间全部留给准备面试**

---

## 🤔 那 ChatGPT / 豆包 / 普通 Agent 不是也能搜岗位？

能搜——但它们都是**没有记忆的通用助手**，每天醒来都把你当陌生人。

今天你把简历贴进去，它靠泛搜索给你吐 10 条链接：一半是过期的聚合页，两家你上周刚投过，还有三家根本不招你的届别。明天你再问一次，**它不记得你昨天跳过了谁、讨厌哪类岗位、只要哪个城市——于是把同一批公司翻来覆去再推一遍。**

JobDevelop 是**只认你这一份简历的长期求职引擎**：

- **绝不反复推同一家**：本地档案库（`.runtime/`）按单岗链接和官方 ID 持久化去重，支持跨平台合并，投过的、跳过的、拒掉的自动归档，永远不再来烦你
- **越用越懂你的个性化需求**：一句"只看上海""排除某公司""更想去早期团队"，系统直接写入硬条件和特征权重；说过的每一条规则或决定都能随时撤回
- **方向变了不用推倒重来**：改了目标公司或岗位，旧岗位自动进入待重评，按新意向重新排序
- **只看增量，不看废话**：每轮首页直接列出**新增岗位、7 天内截止、状态变化、已下线**，不浪费你一分钟重复阅读

通用 AI 服务所有人，每次都是陌生人；**JobDevelop 只服务你这一次求职，跑得越久越顺手**。

---

## 🎯 很多神仙岗不在官网，而在小红书里——而且能一键直投

真正找过实习的人都知道：很多**早期 AI 初创、核心业务小团队、急招的特色岗位**，根本不上大厂官网，也不走传统网申流程。创始人或业务负责人往往直接在**小红书**发一条帖子，留个邮箱，招到人就删。

以前拿到这种机会，全靠**刷信息流撞大运**：
能不能刷到看算法心情；刷到了还要分辨是不是求职自述或引流帖；找到真帖还得手动抄邮箱、按要求改标题、贴自我介绍、挂简历附件、记自己投过没……

**JobDevelop 直接把"碰运气"变成系统化收割：**

- 📡 **自动扫出社区隐藏直招**：通过本机只读小红书 MCP 按关键词批量检索并读取帖子正文，自动区分**真实招聘原帖**与求职自述/经验水帖，把散落在信息流里的隐藏好岗和投递邮箱全部捞进同一张表
- 🧾 **真邮箱核验，拒绝瞎投**：只采信已读招聘原帖中明确用于收简历的邮箱与主题要求，客服邮箱和无关评论直接拦截
- ✉️ **一键直发简历邮件**：看中某个岗位，系统按你的简历项目草拟针对性正文、自动挂上已核对指纹的简历原件；你只需本机预览核对收件人并确认，在隐藏输入框填入 SMTP 授权码（绝不经过聊天记录）即可**直接发出**
- 📒 **自动记账防重投**：发完自动写入本地 SQLite 防重投账本（`applications.sqlite3`），并同步刷新 Excel 里的投递状态，再也不会忘了投没投过、更不会手滑连发两封

---

## 🛡️ 它怎么做到真的省时间，又不翻车

🧠 **有据可查，绝不瞎吹匹配度**：简历项目带 `E` 编号留底，每条匹配依据、缺口和硬门槛（学历/届别/城市/出勤）都有原文可回溯，**绝不胡编经历硬凑高分**。

📊 **打开 Excel 就能直接开工**（`outputs/<档案名>-岗位清单.xlsx`）：
- **本轮变化**：新增、7 天内截止、状态变化、确认下线、疑似跨平台重复、四平台覆盖情况一目了然
- **岗位清单**：按匹配度与个性化权重排好队，带语义配色高亮、可点击原帖超链接、投递邮箱、项目依据与完整 JD
- **暂不匹配**：硬条件不符或你已投递/跳过/不考虑的留档，清静不打扰，随时可回查或撤回决定

🔒 **隐私全程留在本机**：简历原件、档案记忆、浏览器会话和投递回执全部留在本地工作区 `.runtime/`，不上传第三方服务器；需要跨助手协作时支持 `export-context --redact` 一键脱敏导出。

🚦 **直投有刹车**：绝不会背着你静默海投——每一封邮件都在本机弹出全文与附件预览，由你本人核对收件邮箱后才真正发出。

---

## 📦 安装与上手（1 分钟开跑）

### 方式一：直接导入通用技能包（推荐）

从 [Releases](https://github.com/Filtain/JobDevelop/releases) 下载 **`JobDevelop-Agent-Skill.zip`**（遵循 [Agent Skills 规范](https://agentskills.io/specification)）：

- **腾讯 WorkBuddy / 豆包工作**：在客户端的本地技能导入入口上传 `JobDevelop-Agent-Skill.zip`
- **Codex 或其他支持 Agent Skills 的助手**：导入该 ZIP 或解压后的技能目录（macOS Codex 用户也可用分享包里的双击安装器，支持备份与回滚）

导入后，在助手中打开你的求职文件夹，直接说：

```text
使用 JobDevelop 开始求职
```

第一次会引导你上传简历、核对项目事实、确认目标公司与岗位，然后直接开跑。多个助手只要指向同一个求职文件夹，记忆完全互通。详见 [跨助手导入与接续说明](references/hosts.md)。

### 方式二：从源码运行或自行打包

```bash
git clone https://github.com/Filtain/JobDevelop.git
cd JobDevelop

# 1. 检查本地运行环境（Windows 可用 py -3）
python3 scripts/run.py --workspace . doctor

# 2. 安装解析 PDF/DOCX 与导出 Excel 所需的 Python 依赖
python3 -m pip install -r requirements.txt

# 3. 从源码生成通用技能包（输出到 dist/JobDevelop-Agent-Skill.zip）
python3 scripts/package.py --agent
```

### 小红书直招与一键邮件的前置说明

- **小红书隐藏直招**：Apple Silicon Mac 运行 `python3 scripts/run.py --workspace . xhs-setup` 即可自动安装本机只读 MCP 并扫码登录（其他系统可连接已启动的兼容本机 MCP 服务或宿主已接入的只读连接器）。
- **一键 SMTP 直投**：直接使用你个人邮箱的 SMTP 授权码（QQ 邮箱、163、Gmail 等均可），发件时在本机隐藏输入框临时输入，无需写死配置文件，授权码绝不进入聊天记录。
- **可选浏览器检索**：使用 Node + Playwright（支持 `JOBDEVELOP_NODE` / `JOBDEVELOP_NODE_MODULES`）；无终端权限的云端助手也能运行匹配并交付可入库的标准化 JSON。

---

## ⚡ 日常用法

```text
使用 JobDevelop 开始求职            → 建档 / 跑新一轮四平台检索、去重与增量更新
这家我投过了 / 跳过 / 不考虑         → 记入本地记忆库，以后绝不重复推荐
只看上海 / 排除 XX / 更想去早期团队   → 更新硬条件与偏好权重，自动重排清单
给这个岗位发简历邮件                 → 核对原帖邮箱、草拟正文、本机预览确认后一键直投
```

<details>
<summary><strong>进阶命令、打包校验与文档导航</strong></summary>

### 常用维护命令

```bash
# 构建并校验全部 4 份分发包（通用技能包、应用包、Codex 技能包与分享包）
python3 scripts/package.py --release

# 校验现有分发包与源码一致
python3 scripts/package.py --check

# 创建仅供本人保存的私有历史归档（默认写入 .runtime/backups/，禁止写入 dist/）
python3 scripts/package.py --private-backup

# 运行全部 51 项单元测试
python3 -m unittest discover -s tests -v
```

### 完整参考文档

- [WORKFLOW.md](WORKFLOW.md)：完整工作流入口与本地命令说明
- [references/hosts.md](references/hosts.md)：WorkBuddy、豆包工作、Codex 与无终端环境接续指南
- [references/search.md](references/search.md)：BOSS 只读 MCP、实习僧、领英、小红书 MCP 接入与降级说明
- [references/feedback.md](references/feedback.md)：硬条件、偏好权重、投递决定与撤回用法
- [references/mail.md](references/mail.md)：邮箱核验、正文草稿、本机确认与 SMTP 防重投账本

历史 `data/job_search_state.json` 可在本人明确同意后通过 `init --existing` 迁移。版本与源码摘要可通过 `./jobflow version` 查询。

</details>

---

## 📈 Star History

<a href="https://star-history.com/#Filtain/JobDevelop&Date">
  <img src="https://api.star-history.com/svg?repos=Filtain/JobDevelop&type=Date" alt="Star History Chart" width="720">
</a>

---

## 🙏 致谢

- 本机只读小红书接入基于开源项目 [xpzouying/xiaohongshu-mcp](https://github.com/xpzouying/xiaohongshu-mcp)。
- 跨助手技能包结构遵循 [Agent Skills 规范](https://agentskills.io/specification)。

---

## 📜 License

[MIT](LICENSE)。商用、魔改、自用都行。

---

*这是作弊吗？别人还在翻黄页的时候，用搜索引擎也是。*
*好实习从不奖励刷得更累的人——它只奖励先把雷达架起来、把闭环跑通的人。*
