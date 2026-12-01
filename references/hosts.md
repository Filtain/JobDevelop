# 跨助手使用与接续

## 导入通用技能

从发布产物取 `JobDevelop-Agent-Skill.zip`，ZIP 根目录为 `SKILL.md`。支持文件夹安装的助手可解压到名为 `jobdevelop` 的技能目录。此包面向个人导入，商店发布、团队共享或连接器授权由各宿主的独立流程管理。[Agent Skills 规范](https://agentskills.io/specification)

- **腾讯 WorkBuddy**。在技能页选择添加技能，使用上传本地技能包，并按客户端的导入提示操作。打开求职文件夹后，选择 JobDevelop 或在对话中点名它。[WorkBuddy 官方技能说明](https://www.tencentcloud.com/zh/document/product/1316/84503)
- **豆包工作**。打开技能入口，在当前账号有导入权限时导入本地技能文件。能访问本地文件的客户端可选择同一个求职文件夹。飞书或其他云端入口使用本次可访问的文件和连接器。[豆包工作能力说明](https://www.feishu.cn/content/article/7677519271848610746) · [豆包技能包结构](https://open.doubao.com/document/doubao-developer-guide/skill-integration-guide)
- **Codex 或其他 Agent**。通过产品支持的方式导入技能包或指定技能目录。有本地文件读取且没有技能管理时，可让助手读取工作区的 `SKILL.md` 或已解压的技能文件夹。纯对话也可添加 `SKILL.md`、本页和所需参考文档，在能力范围内执行。

开始提示词

> 使用 JobDevelop 开始求职。优先使用我已确认的求职档案。先检查本次可访问的工作区、联网搜索和连接器，再按实际结果交付 Excel 或可入库的批次。

## 能运行 Python 并写入工作区

技能目录存放程序。求职工作区存放个人档案和输出，建议每个助手指向同一个目录。用命令返回的 `workspace` 核对执行位置。运行环境缺少 Python 或写权限时，转到下一节。

```sh
python3 "<技能目录>/scripts/run.py" --workspace "<求职工作区>" doctor
python3 "<技能目录>/scripts/run.py" --workspace "<求职工作区>" profiles
```

Windows PowerShell 例子

```powershell
py -3 "C:\JobDevelop\jobdevelop\scripts\run.py" --workspace "C:\我的求职" doctor
```

建议 Python 3.10 或更新版本。需要解析 PDF、DOCX 或导出常规 Excel 时，在同一 Python 环境运行 `python3 -m pip install -r "<技能目录>/requirements.txt"`。DOC 使用 macOS 的 `textutil`。扫描 PDF 另需 `pypdfium2`、Pillow 和可用的本机 OCR。浏览器自动化是可选能力，使用标准 Node、Playwright 和匹配的浏览器。未启用时可使用助手的公开搜索和获授权的连接器。

本机浏览器会话、小红书回环服务和互动式 SMTP 都要求执行环境实际访问得到。云端的 localhost 指向云端环境。小红书自动安装和扫码入口支持 Apple Silicon Mac，其他系统可连接已启动的兼容本机服务，或使用宿主已接入的只读连接器。

## 只能使用文件、联网或宿主表格工具

1. 沿用已有档案时，可在能运行的环境先用 `RUN --profile 档案名 export-context --out jobdevelop-context.json` 导出接续文件（如项目或意向文本中含邮箱、手机号等联系方式，可加 `--redact` 自动脱敏），检查项目摘录后再明确提供给当前助手。该文件包含已确认项目、意向、已有岗位 ID 及简明状态。新用户可提供简历文本，请本人确认项目后，把证据整理为与 `projects.json` 相同的数组。
2. 只使用当前可访问的来源。能搜索就查真实单岗，遇到登录、入口缺失或权限限制则填写相应平台的 `partial`、`blocked` 或 `not_searched`。只能处理用户给的 JD 时，直接完成这些岗位的匹配。
3. 交付 [岗位批次](batch.md) JSON，并用宿主的表格工具生成可以下载的 XLSX。如果不能生成文件，提供可复制的 JSON 和匹配结果。岗位 ID 以已经入库的记录为准，跨平台合并时才引用上下文中的已有 ID。
4. 后续在原工作区对同一个档案执行 `RUN --profile 档案名 save 批次JSON路径`，然后 `export` 和 `run-report`。新档案先用原简历执行 `init`、用确认过的项目执行 `confirm`，再用 `targets` 写入意向。截图、对话表格和尚未导入的批次均按实际状态标明。邮件只在符合[本机投递流程](mail.md)时发送。

接续文件不包含简历原件、完整状态文件、招聘邮箱、反馈逐字记录或连接器凭据。项目事实仍可能含有个人信息，按需选择分享给哪个助手。
