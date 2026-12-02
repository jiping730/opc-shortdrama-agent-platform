# O8-L4 `script-to-character-sheet` Contract 与门禁

## 1. 规划状态

O8-L3 已冻结为本地只读创作资料投影。本文件定义下一条受控工作流的 Contract。L4-0 Contract、L4-1 纯 Schema/projector 和 L4-2 共享 WorkflowRuntime 接入已实现并通过独立门禁；这不代表 O8-L4 API/管理台产品面已实现。

当前环境只有本地服务，因此 O8-L4 先做 SQLite/FakeModel 离线 Contract。真实 Provider、真实图片生成、生产 Worker、多人协作和长期质量基线不属于本批次。

## 2. 目标与非目标

### 2.1 目标

- 从已完成并审核通过的 `script-to-storyboard` Run 读取角色 Fact、Scene、Shot 和 Evidence；
- 生成可审核、可追溯的 `character-sheet.v1` 候选 Artifact；
- 每个角色保留 ScriptVersion、Fact、Scene 和 Evidence 来源链；
- 支持角色级 Review、Selective Retry、Checkpoint、Attempt 保留和恢复；
- 通过统一 Workflow Runtime 执行，不复制第二套状态机；
- 为未来的角色小传、角色关系和生产资料导出保留扩展边界。

### 2.2 非目标

- 不修改原始 ScriptVersion、Fact、Scene、Shot 或 O8-L3 Materials 投影；
- 不建立永久 Character 表或把候选结果自动写成生产事实；
- 不从自由文本、标题或模型常识补造没有 Evidence 的事实；
- 不生成真实图片、视频、音频、服化道素材或演员推荐；
- 不实现多人会签、复杂审批策略、跨 Run 合并或生产级导出治理；
- 不把 RAG、向量数据库、Embedding、长期记忆或 MCP 引入工作流；
- 不在 Contract 阶段接入真实 Provider 或付费外部调用。

## 3. 输入 Contract

### 3.1 唯一事实源

输入必须来自一个 `status=completed` 的 `script-to-storyboard` Run：

| 输入 | 要求 | 禁止来源 |
| --- | --- | --- |
| ScriptVersion | 已 Confirm、内容 hash 稳定 | 未确认 Preview、历史草稿 |
| Character Fact | `kind=character`、已通过 Fact 校验 | Shot 自由文本、标题猜测 |
| Scene | 属于当前 ScriptVersion | 其他版本或其他 Run |
| Shot | 当前 Run 最终采用的 Storyboard | 失败 Attempt、被替代 Artifact |
| Evidence | 当前 ScriptVersion 的合法原文范围 | 隐式召回、跨版本 Evidence |

如果角色 Fact 缺少合法 Evidence，角色不得进入候选 Sheet。输入错误必须返回结构化错误，不能生成部分成功结果。

### 3.2 角色去重

同一 ScriptVersion 内按 NFKC、去首尾空白、连续空白折叠后的 `normalized_name` 去重。`character_id` 必须由以下输入确定性计算，不使用随机值：

```text
hash("character-sheet.v1|<script_version_id>|<normalized_name>")
```

展示名称保留首次出现的原始值，所有来源 Fact 和 Evidence 必须保留。不同 ScriptVersion 不得共享 `character_id`。

## 4. 输出 Schema Contract

顶层响应和 Artifact 使用 `character-sheet.v1`：

```json
{
  "schema_version": "character-sheet.v1",
  "source": {
    "run_id": "run_...",
    "project_id": "project_...",
    "script_version_id": "script-version_...",
    "workflow_version": "workflow_script_to_character_sheet_v1",
    "source_hash": "sha256",
    "source_artifact_ids": ["artifact_..."],
    "status": "candidate"
  },
  "characters": [
    {
      "character_id": "character_...",
      "name": "Lina",
      "normalized_name": "Lina",
      "scene_ids": ["scene_..."],
      "fact_ids": ["fact_..."],
      "evidence_ids": ["evidence_..."],
      "source_artifact_ids": ["artifact_..."],
      "known_attributes": [],
      "continuity_notes": [],
      "schema_version": "character-sheet.character.v1"
    }
  ]
}
```

### 4.1 字段边界

- `known_attributes` 只能保存已被 Character Fact 或明确 Evidence 支持的结构化属性；
- `continuity_notes` 只能保存可回溯到当前 Run 的连续性问题或待审核提示，不得伪装成事实；
- 角色关系、外貌小传、心理动机等生成性字段不进入本 Contract 的必填输出；后续若增加，必须建立新的 Schema 版本和独立门禁；
- 数组按 `scene_no`、首次出现顺序和稳定 ID 排序；
- 未知字段、缺少 Evidence、跨版本来源和错误 Artifact lineage 均拒绝。

## 5. Workflow Runtime Contract

首个离线版本的步骤图为：

```text
prepare_source
  → collect_character_facts
  → build_character_sheet
  → validate_character_sheet
  → wait_for_character_review
  → revise_rejected_characters
  → adopt_character_sheet
  → export_character_sheet
```

工作流必须复用现有 `WorkflowRuntime` 的 Run、Step、Attempt、Checkpoint、ReviewTask、Artifact 和 RunEvent 语义。禁止在 Workflow 内创建第二套状态机。

### 5.1 审核与局部返修

- 初始结果进入 `waiting_review`，按角色创建 ReviewTask；
- 拒绝某一个角色时，只为该角色创建新的 Attempt 和 Artifact；
- 未拒绝角色复用已通过 Artifact，不重新生成；
- 原 Attempt、Artifact、Review 和 Evidence 永不覆盖；
- 未确认的 `unknown` 外部调用不得自动进入新的角色 Attempt；
- `adopt` 只能采用通过 Schema、Evidence 和 Review 的候选结果。

## 6. API、CLI 和管理台边界

L4-0 Contract 阶段只定义边界，不实现接口。L4-2 及以后候选接口为：

```text
POST /api/v1/character-sheet-runs
GET  /api/v1/character-sheet-runs/{run_id}
GET  /api/v1/character-sheet-runs/{run_id}/characters
GET  /api/v1/character-sheet-runs/{run_id}/reviews
POST /api/v1/character-sheet-reviews/{review_id}/approve
POST /api/v1/character-sheet-reviews/{review_id}/reject
POST /api/v1/character-sheet-runs/{run_id}/retry
```

这些接口只有在 Contract、权限、幂等和 E2E 门禁通过后才允许实现。L4-1/L4-2 不实现这些接口；CLI 和管理台必须另列命令与页面，不得借用 Materials 只读 GET 接口伪装成生成工作流。

## 7. 错误 Contract

至少使用以下稳定错误：

| 情况 | ErrorCode |
| --- | --- |
| Run 不存在或跨 Workspace | 统一资源不可见 |
| Run 未完成或审核未闭合 | `character_sheet_source_not_ready` |
| Character Fact 缺少 Evidence | `evidence_missing` |
| 跨 ScriptVersion/Run/Artifact 引用 | `character_sheet_lineage_invalid` |
| 输出 Schema 不合法 | `schema_validation_failed` |
| Provider 失败 | `model_error` |
| 外部工具失败 | `tool_error` |
| 外部结果未知 | `external_result_unknown` |
| 审核拒绝 | `review_rejected` |

异常文本不能作为成功输出，也不能把模型错误包装成空 Sheet。

## 8. C0～C7 门禁

### C0：范围与隔离

- 不修改 O8-L3 Materials 的只读语义；
- 不新增永久 Character 表；
- 不引入 RAG、向量数据库、媒体生成或真实 Provider；
- L4-1 只允许纯 Schema/projector；不得导入 Runtime、数据库、API、Provider、队列或外部服务。

### C1：Schema、稳定 ID 和排序

- `character-sheet.v1` 顶层和记录 Schema 拒绝未知字段；
- 同名角色在同一 ScriptVersion 内去重；
- 相同输入生成相同 `character_id`、顺序和内容 hash；
- 不同 ScriptVersion 不共享角色 ID。

### C2：Evidence 与 lineage

- 每个角色、属性和连续性提示都有合法 Evidence 或明确来源 Fact；
- Evidence offset 与原文切片逐字一致；
- 来源 Artifact 必须属于当前 Run 的最终采用链；
- 失败 Attempt、跨 Run Evidence 和自由文本猜测必须被拒绝。

L4-1 projector gate 已新增 `tests/gates/test_o8_l4_character_sheet_projector_gate.py`，结果为 `3 passed`。它证明：

- `agent_platform.character_sheet` 只提供纯 Schema/projector，不导入 Runtime、数据库、API、Provider 或队列；
- 相同 ScriptVersion 内的 NFKC 名称稳定去重，首次展示名称、Fact、Evidence、Scene 和 Artifact 来源均保留；
- Evidence offset、当前 ScriptVersion、当前 Run Artifact lineage 和事实文本支持关系被校验；
- 不修改输入映射，不生成模型调用，不创建数据库行，不创建 Artifact/事件；
- 输出未知字段、跨版本来源、跨 Run Artifact、无依据角色和不确定来源均被拒绝。

### C3：输入状态与权限

- 只接受 completed 且审核闭合的 storyboard Run；
- 同 Workspace 且具备 `project.read`/运行权限的主体才可读取或启动；
- 跨 Workspace 返回统一 404；
- 未确认 ScriptVersion 或未闭合 Review 返回结构化错误。

### C4：Runtime 可靠性

- 初始候选保留 Attempt、Artifact、Checkpoint 和事件；
- 已成功角色不重复执行；
- 进程中断可从最近 Checkpoint 恢复；
- `unknown` 未对账前禁止自动副作用重试。

### C5：Selective Retry 与 Review

- 拒绝一个角色只创建该角色的新 Attempt；
- 通过角色复用原 Artifact；
- 审核意见进入修订输入；
- 历史 Review/Attempt/Artifact 不被覆盖。

### C6：API、CLI 和管理台

- API/CLI 错误、权限、幂等和导出契约一致；
- 管理台明确区分候选 Sheet 与已采用 Sheet；
- 没有真实图片/视频/音频生成按钮；
- 旧 O8-L1～O8-L3 回归不受影响。

### C7：脱敏人工演示与 Receipt

使用至少三场景脱敏脚本完成：

1. 从已完成 storyboard Run 启动 Character Sheet；
2. 核对角色来源 Fact、Scene、Artifact 和 Evidence；
3. 拒绝一个角色并只返修该角色；
4. 模拟进程中断并从 Checkpoint 恢复；
5. 重复读取和重复启动不产生重复成功 Artifact；
6. 保存脱敏 JSON Receipt，并记录测试、权限和副作用计数。

Receipt 只能证明本地离线 Contract，不证明真实 Provider 质量、生产性能或多人协作。

### C3～C5：L4-2 Runtime gate（已通过）

`tests/gates/test_o8_l4_runtime_gate.py` 共 `4 passed`，证明：

- 只有 `completed` 且 Artifact/Evidence lineage 完整的 storyboard Run 才能启动 Character Sheet Run；跨项目来源和未完成来源被结构化拒绝；
- Character Sheet 使用共享 `WorkflowRuntime` 的 Run、Step、Attempt、Artifact、Checkpoint、ReviewTask 和 RunEvent 持久化语义；没有 Character 独立表，也没有第二套状态机；
- 进程中断可从最近 Checkpoint 恢复，重复提交相同 source Run 可复用已完成 Run 且不新增成功 Attempt；
- 拒绝一个 `character_id` 只执行 `revise_rejected_characters`，通过角色不重新生成；返修后的 Schema/Evidence/Artifact lineage 仍受校验；
- L4-2 没有外部 Provider 调用，unknown 外部结果仍沿用共享 Runtime 的禁止盲重试边界。

## 9. 实施顺序与出口条件

| 步骤 | 工作 | 结果 | 进入下一步条件 |
| --- | --- | --- | --- |
| L4-0 | Contract、脱敏 Fixture、错误码和 C0～C2 纯 Contract 测试 | 可审查的输入/输出边界 | 已通过：`3 passed` |
| L4-1 | Schema/纯函数 Character Sheet projector | 稳定、证据优先的候选构建 | 已通过：projector gate `3 passed`，全量回归 `152 passed, 5 skipped` |
| L4-2 | WorkflowAdapter/Runtime 接入 | Attempt、Checkpoint、Review 和局部返修 | 已通过：`4 passed`，全量回归 `156 passed, 5 skipped` |
| L4-3 | API、CLI、管理台只读/审核入口 | 可操作的候选审核流程 | C6 通过 |
| L4-4 | 脱敏人工演示和 Receipt | 本地可交付工作流证据 | C7 通过后冻结 |

L4-0～L4-2 已通过本地门禁。当前只允许在 L4-2 远程 CI 再次通过后进入 L4-3；尚未创建独立 Character Sheet API、CLI、管理台、生产审核入口或真实 Provider Adapter。

## 10. 进入和退出条件

### 进入条件

- O8-L3 已冻结；
- O0 当前公开发布基线已通过；
- 本 Contract 的输入事实源、输出 Schema、Evidence、Review、Recovery 和权限边界已固定；
- 脱敏 Fixture 不包含公司剧本、Prompt、账号、密钥、内部地址或未确认许可证素材。

### 退出条件

- L4-0 C0～C2 测试通过；
- 后续每个 L4 子阶段独立形成代码、测试、演示和限制说明；
- 不把 Character Sheet 的本地 Contract 描述为真实模型质量或生产平台能力。
