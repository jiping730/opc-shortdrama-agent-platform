# O8-L2 Evidence、Diff、批量审核和交付资料包

O8-L2 在 O8-L1 本地 `OPC Studio` 上补齐可审核交付所需的四项能力。范围仍冻结在本地 `script-to-storyboard`，不增加第二条业务工作流、不改变 Runtime 状态机、不接真实 Provider、不启动 Docker 或服务器。

## 已交付能力

### 1. Evidence 原文高亮

`GET /api/v1/runs/{run_id}/source` 返回：

- 当前 Run 的 `ScriptVersion` 元数据和原文；
- confirmed scenes；
- run-scoped Evidence；
- `source_start`、`source_end`、`source_text`、`content_hash`；
- 可直接用于管理台高亮的 `highlights`。

接口不重新生成 Evidence。管理台按照持久化 offset 切分原文，并展示 Evidence 与原文的精确对应关系；Repository 已有的 source range 校验仍是唯一事实来源。

### 2. Attempt Diff

`GET /api/v1/runs/{run_id}/attempt-diff` 支持：

```text
?left_attempt_id=ATTEMPT_ID&right_attempt_id=ATTEMPT_ID
```

也可以使用 `step_name`、`scene_id` 让服务选择同一范围内最近的两次 Attempt。返回内容包括：

- 两侧 Attempt 元数据、输入快照和输出 Artifact；
- Artifact ID、content hash、schema version 和 parent artifact IDs；
- 输入快照和输出 Artifact 的结构化 `added/removed/changed` 字段 Diff；
- `changed` 总结标志。

Diff 是只读的、确定性的、无第三方 Diff 依赖的 JSON Contract。数组按下标比较，对象按字段比较，标量变化保留 `from` 和 `to`。

### 3. Review Diff

`GET /api/v1/runs/{run_id}/review-diff` 按 `scene_id` 聚合同一场景的全部 Review 历史，返回每次 Review 的：

- 状态、审核人、意见、创建和决定时间；
- 关联 Artifact 和 Attempt；
- 与前一条 Review 结果之间的 Artifact Diff；
- 当前 Review 指针。

历史 ReviewTask、Attempt 和 Artifact 不会覆盖。修订场景仍由原 Runtime 创建新的 Attempt、新 Artifact 和新的 ReviewTask。

### 4. 批量审核

```text
POST /api/v1/runs/{run_id}/reviews/batch
```

请求示例：

```json
{
  "reviewer": "local-operator",
  "decisions": [
    {"review_id": "review-a", "decision": "approve", "comment": "通过"},
    {"review_id": "review-b", "decision": "reject", "comment": "动作需要返修"}
  ]
}
```

批量接口先校验所有 Review 均属于目标 Run、ID 不重复且状态为 `pending`，然后逐条调用原有 Runtime 审核语义。每条决定仍产生独立 `review.approved` 或 `review.rejected` 事件，并在响应 `items` 中返回独立结果；批量接口不伪造事务回滚，也不绕过 ReviewGate。

### 5. 交付资料包

`GET /api/v1/runs/{run_id}/delivery-package` 和 CLI `export package` 仅接受 `completed` Run，在内存中生成 ZIP，不写永久临时目录。资料包包含：

```text
manifest.json
source.txt
script-version.json
scenes.json
storyboard.json
evidence.json
reviews.json
attempts.json
events.json
storyboard.csv
storyboard.html
```

`manifest.json` 记录 Run、Project、Workflow Version、输入哈希、生成时间以及每个文件的 SHA-256 和字节数。Manifest 不把自身重复写入文件清单，便于消费者逐文件校验。资料包来源是持久化 ScriptVersion、Scene、Run context、Evidence、Review、Attempt 和 Event，不包含密钥、外部 Provider 凭据或本地绝对路径。

## 管理台路径

打开 `http://127.0.0.1:8000/`，进入一个 Run 的详情页：

1. Evidence 区域展示带高亮的原文；
2. Review 区域勾选待审核场景，执行 `Approve Selected` 或 `Reject Selected`；
3. 点击 `Review Diff` 查看场景审核历史和版本变化；
4. 在 Attempts 区域选择左右 Attempt，点击 `Compare Attempts`；
5. 完成 Run 后点击 `Download Delivery Package`。

## O8-L2 门禁

```powershell
py -3.9 -m pytest tests/gates/test_o8_l2_productization_gate.py -q --basetemp=.pytest-tmp-o8-l2
py -3.9 -m pytest tests/gates/test_o8_l1_management_gate.py tests/gates/test_o8_l2_productization_gate.py -q
py -3.9 -m ruff check agent_platform tests/gates/test_o8_l2_productization_gate.py
py -3.9 -m ruff format --check agent_platform tests/gates/test_o8_l2_productization_gate.py
py -3.9 -m compileall -q agent_platform tests
```

门禁覆盖原文范围一致性、结构化 Attempt/Review Diff、重复和跨 Run 批量审核拒绝、批量审核逐条结果、完成 Run 资料包清单和 manifest 哈希。O8-L2 通过只代表本地交付能力可运行，不代表生产前端、多人会签、远程对象存储或生产级导出脱敏治理已完成。阶段冻结和人工控制面演示见 [o8-l2-freeze.md](o8-l2-freeze.md)。
