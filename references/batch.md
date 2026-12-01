# 可保存的岗位批次

将 JSON 写入当前档案目录，给每轮检索独立的 run_id。同一批次可安全重试。coverage 的四个键固定为 BOSS直聘、实习僧、领英、小红书。每个平台使用状态和简短说明，分别标记完整查询 `complete`、部分覆盖 `partial`、受阻 `blocked` 或未查 `not_searched`。完整查询返回零岗位时，在说明中记录零结果。旧批次支持原有字符串。机会不足时 jobs 可为空。

下面是字段格式示例。实际写入时以读到的单岗、本人确认的项目编号及核实时间替换示例值。

```json
{
  "run_id": "sample-run",
  "coverage": {
    "BOSS直聘": {"status": "not_searched", "summary": "本例仅演示已提供的单岗"},
    "实习僧": {"status": "not_searched", "summary": "本例仅演示已提供的单岗"},
    "领英": {"status": "not_searched", "summary": "本例仅演示已提供的单岗"},
    "小红书": {"status": "not_searched", "summary": "本例仅演示已提供的单岗"}
  },
  "jobs": [{
    "platform": "用户提供",
    "company": "示例公司",
    "team": "检索团队",
    "title": "后端开发实习生",
    "location": "上海",
    "job_type": "日常实习",
    "role_family": "后端开发",
    "jd": "据正文整理：开发检索服务，维护接口测试。",
    "features": [],
    "status": "unverified",
    "target_fit": {"status": "match", "reason": "岗位包含后端接口的工程交付。"},
    "apply_url": "https://example.org/jobs/backend",
    "sources": [{"url": "https://example.org/jobs/backend", "source_type": "user_provided", "content_verified": true, "open_verified": false, "checked_at": "2026-01-01T12:00:00+08:00"}],
    "requirements": [{"category": "must_have", "requirement": "开发并测试 Python 接口", "support": "direct", "evidence_ids": ["E1"], "rationale": "项目中实现了相应接口和自动化测试。"}],
    "eligibility": [{"field": "attendance", "state": "pending", "reason": "岗位要求每周四天，个人出勤待确认。"}]
  }]
}
```

- `platform` 使用其中一个 coverage 平台名、“公司官网”或“用户提供”。只有用户提供的 JD 文本时，用 user_provided 记录来源，保留用户提供的真实求职链接；若还缺链接，先完成匹配，取得链接后再入表。`apply_url` 应指向单岗或招聘原帖，并收录到 sources。能获取官方职位 ID 时补充 official_job_id。
- `status` 取 `verified_open`、`unverified` 或 `closed`。核对单岗是否在招或关闭后，在实际看到状态的来源填写 `"opening":{"state":"open","checked_at":"2026-01-01T12:00:00+08:00"}`，可附 `quote` 原文。观察到关闭填 `closed`。只看到列表、访问受阻或无法判断时，省略 `opening`。来源类型用 `official`、`job_board` 或 `xiaohongshu` 等已有值。官网已核实需要雇主来源、岗位正文和开放证据，距官网开放核实满 14 天进入待复核。旧版 `open_verified` 仍可读。
- 截止日期明确时记录 `deadline_at` 和对应的已读 `deadline_source`，建议使用 YYYY-MM-DD，明确到时刻时使用带时区的 ISO 时间。没有新信息可省略这两个字段，已确认取消截止日期时填 `"deadline_at":null`。已过截止日期的岗位会自动标记并归入「暂不匹配」。发布日期记录于 `published_at`，未知时留空。
- `requirements` 中 support 取 direct、partial 或 missing。前两种需要来自该档案的 evidence_ids；缺少支持时用空数组和具体理由。建议附加 `category`（`must_have`、`responsibility`、`nice_to_have`，未显式指定 `weight` 时默认权重分别为 3、2、1）或显式指定 1 至 10 的 `weight`。`eligibility.state` 用 yes、no、pending。`target_fit.status` 用 match、uncertain、mismatch。
- 跨平台核实为同一岗位时，在新条目的 same_as 填已有本地岗位 ID，以保留多个来源和已有投递记录。`run-report` 也会提示同公司且标题高度相似的疑似重复岗位。邮箱用 [application_contact](mail.md)；没有证据时省略。
- 写入前可先用 `RUN --profile default save --dry-run 批次JSON路径` 一次性检查全部字段错误并预览变化，不写入档案。保存后通过 `RUN --profile default run-report` 查看最近批次，或加 `--run-id` 查看指定批次。Excel 首页显示新增、JD 或门槛变化、关闭、未来七天内截止、疑似重复以及受阻平台。「岗位清单」左侧优先展示公司、岗位、位置、排序分、匹配度、岗位状态、截止日期、投递状态、用户决定和求职链接，并对高分、状态与临近截止自动高亮，右侧保留 JD、岗位要求、核实溯源与岗位 ID。状态来源与核实时间对应在招结论，最近查看日期对应最后一条来源检查。匹配度反映简历材料对 JD 的支持程度，排序分同时考虑用户偏好。将脚本返回的文件提供给用户。
