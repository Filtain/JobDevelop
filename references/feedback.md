# 岗位决定和偏好反馈

先用 `RUN --profile default show` 查岗位及反馈事件 ID，或从 Excel 的“岗位 ID”列取值。只记录用户明确说过的话，给 `source_ref` 填可回找的消息或本地记录编号。看到用户跳过单条岗位时，只更新该岗位。

```sh
RUN --profile default decide 岗位ID applied --quote '这家公司我已在官网投过了' --source-ref '消息编号'
RUN --profile default feedback 反馈文件.json
RUN --profile default export
```

岗位决定可填 `interested`（感兴趣）、`skip`（跳过）、`reject`（不考虑）或 `applied`（已手动投递）。同一岗位采用最新生效的决定。跳过、拒绝和已投递的岗位列在“暂不匹配”，投递中或已通过邮件发出的状态来自独立回执。

反馈文件支持一个 JSON 对象或非空数组。下面的事件格式对应不同的用户表达。用同一来源重复保存同一事件时会返回已有 ID。

- `{"type":"dimension","feature":"early_stage","direction":1,"quote":"我更想去早期团队","source_ref":"消息编号"}` 用于加减已记录的特征权重。 `direction` 取 `1` 或 `-1`，`feature` 对应岗位 JSON 的 `features`。
- `{"type":"constraint","field":"location","operator":"allow","values":["上海"],"quote":"只考虑上海","source_ref":"消息编号"}` 用于明确的硬条件。可用字段有 `company`、`location`、`job_type`、`role_family`：`location` 支持市/区与多城市归一化匹配（如 `上海-徐汇区`、`北京/上海` 均可命中 `上海`），`company` 支持简称与全称匹配，其余字段精确匹配。排除用 `exclude`。用户明确要替换同一字段原有条件时，加 `"supersedes_same_field":true`。
- `{"type":"retract","target_id":"原反馈事件ID","quote":"撤销上一条反馈","source_ref":"消息编号"}` 用于撤回偏好、硬条件或手动岗位决定。SMTP 回执据实际发送结果保留。
