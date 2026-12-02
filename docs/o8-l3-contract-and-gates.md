# O8-L3 Contract 与门禁（已冻结）

## 1. 规划状态

O8-L3 已完成 L3-1 纯函数投影模块、L3-2 只读 API/权限接入、L3-3 本地管理台资料页和 L3-4 脱敏人工演示。C0～C7 已通过，当前冻结为本地只读 Contract；冻结证据见 [o8-l3-freeze.md](o8-l3-freeze.md) 和 [o8-l3-c7-receipt.json](o8-l3-c7-receipt.json)。本规划建立在已冻结的 O8-L2 之上，前一阶段证据见 [o8-l2-freeze.md](o8-l2-freeze.md)。

O8-L3 的第一子批次定义为“只读创作资料投影”：把已完成的 `script-to-storyboard` Run 中已经存在的 Scene、Fact、Shot 和 Storyboard 投影为人物、场景、地点、道具和镜头资料视图，供 OPC Studio 浏览和核对。

这不是第二条 Agent Workflow，也不是 character-sheet 生成工作流。当前只冻结已实现的只读投影，不自动扩大为资料编辑、生成或新工作流。

## 2. 目标和非目标

### 2.1 目标

- 从已确认的 ScriptVersion 和已完成 Run 读取结构化创作资料；
- 提供人物、场景、地点、道具和镜头的稳定只读视图；
- 保留每条资料到 Scene、Fact、Shot、Artifact 和 Evidence 的来源链；
- 同一输入重复读取产生相同顺序、相同 ID 和相同 `projection_hash`；
- 在管理台展示资料，不引入聊天交互和新的模型调用；
- 让后续 `character-sheet` 或 `production-plan` 可以复用一个明确的投影 Contract。

### 2.2 非目标

- 不新增第二条 Workflow，不新增 Run/Step/Attempt/Checkpoint/Review 状态；
- 不建立 Character、Location、Prop 的独立持久化表；
- 不允许人工编辑资料或从资料页反向修改剧本、Fact、Shot、Storyboard；
- 不使用 LLM、向量检索、Embedding、RAG 或自由文本猜测补齐字段；
- 不生成角色小传、制作计划、预算、真实图片/视频/音频；
- 不改变 O8-L2 ZIP 资料包 Contract；资料包增加 `materials.json` 另立变更和门禁；
- 不实现多人会签、跨 Run 合并、生产级分页/流式导出或生产对象存储。

## 3. 数据来源 Contract

### 3.1 唯一事实源

投影只能读取以下已持久化事实：

| 投影对象 | 数据来源 | 禁止来源 |
| --- | --- | --- |
| Scene | 当前 ScriptVersion 的 `Scene` | 未确认 Preview、其他 ScriptVersion |
| Character | Run context 中 `Fact.kind=character` | Shot 的自由文本、模型二次推断 |
| Location | Run context 中 `Fact.kind=location` | 标题猜测、Shot 自由文本 |
| Prop | Run context 中 `Fact.kind=prop` | 动作或对白猜测 |
| Shot | 已校验的最终 Storyboard `Shot` | 失败 Attempt、被替代 Artifact |

Facts 的 `evidence_ids` 用于反查所属 Scene；如果无法通过合法 Evidence 归属到当前 ScriptVersion，投影必须失败，不得静默归入某个场景。

### 3.2 Run 选择规则

- 只接受 `status=completed` 的 Run；
- Run 必须绑定已确认的 `ScriptVersion`；
- Run context 必须包含通过校验的 `scenes`、`facts` 和 `storyboard`；
- Storyboard 必须是当前 Run 最终采用的结果，不能读取历史失败或被替代 Attempt；
- `waiting_review`、`paused`、`failed`、`needs_recovery` 和 `cancelled` Run 返回稳定的 `materials_projection_not_ready`，不对外暴露未审核资料；
- Run、Project、Workspace 的权限校验沿用现有资源授权；跨 Workspace 资源继续返回统一 404。

## 4. 输出 Schema Contract

### 4.1 顶层响应

接口为：

```text
GET /api/v1/runs/{run_id}/materials
```

响应固定使用 `materials.v1`：

```json
{
  "schema_version": "materials.v1",
  "projection_version": "materials-projection.v1",
  "source": {
    "run_id": "run_...",
    "project_id": "project_...",
    "script_version_id": "script-version_...",
    "workflow_version": "workflow_script_to_storyboard_v1",
    "source_hash": "sha256",
    "artifact_ids": {
      "scene_index": "artifact_...",
      "facts": "artifact_...",
      "storyboard": "artifact_..."
    },
    "projection_hash": "sha256",
    "status": "ready"
  },
  "scenes": [],
  "characters": [],
  "locations": [],
  "props": [],
  "shots": []
}
```

顶层和记录对象均使用 `extra=forbid` 等价规则；未知字段、缺失必填字段和错误类型都进入 `schema_validation_failed`，不返回部分成功结果。

### 4.2 Scene 记录

Scene 记录复用现有 `Scene` Contract，并至少包含：

```text
scene_id, scene_no, title,
source_start, source_end, source_text, evidence_ids,
script_version_id, source_artifact_ids, schema_version
```

`source[source_start:source_end]` 必须逐字等于 `source_text`。Scene 按 `scene_no` 升序返回。

### 4.3 Character、Location、Prop 记录

三类资料使用相同的派生记录 Contract：

```text
material_id       # 稳定派生 ID
name              # 同一 ScriptVersion 首次出现时的展示值
normalized_name   # NFKC、去首尾空白、连续空白折叠
scene_ids         # 按 scene_no 排序、去重
fact_ids          # 按原始 Fact 顺序去重
evidence_ids      # 按 Evidence 稳定顺序去重
source_value_hash
source_artifact_ids
schema_version    # materials.character.v1/location.v1/prop.v1
```

同一 ScriptVersion、同一 `kind`、同一 `normalized_name` 只产生一条记录。`material_id` 由以下规范化输入确定性计算，不使用随机值：

```text
hash("materials.v1|<script_version_id>|<kind>|<normalized_name>")
```

展示名称不覆盖原始 Fact；若同一规范化名称出现不同展示形式，保留首次出现值，并在内部 Contract 测试中验证来源 Fact 全部保留。排序为 `first_scene_no`、`normalized_name`、`material_id`。

### 4.4 Shot 记录

Shot 记录必须保留现有 Storyboard 的业务字段：

```text
scene_id, shot_id, shot_type, duration_hint,
location, characters, action, camera,
dialogue_or_voiceover, visual_intent, evidence_ids,
script_version_id, source_artifact_ids, schema_version
```

Shot 按 `scene_no` 和 Storyboard 内原始顺序返回。不得在投影层重新编号、重写台词、修改动作或补造 Evidence。

## 5. Evidence、Lineage 与 Hash Contract

每一条 Scene、Character、Location、Prop 和 Shot 都必须至少有一个属于当前 ScriptVersion 的 `evidence_id`，并带有产生它的 `source_artifact_ids`。校验规则为：

1. Evidence 存在且属于当前 Run/ScriptVersion；
2. `source_start`、`source_end` 不越界；
3. Evidence 的 `source_text` 与原文切片一致；
4. 派生资料的 Evidence 集合等于其来源 Fact/Shot Evidence 的稳定并集；
5. `source_artifact_ids` 必须来自当前 Run 的 `step_artifacts`，且不能指向失败或被替代 Attempt；
6. 不允许跨 Run、跨 ScriptVersion 或只依赖自由文本的隐式引用。

`source_hash` 取确认版 ScriptVersion 内容 hash。`projection_hash` 对去除时间字段后的规范化 JSON 做 SHA-256，数组顺序必须先按本 Contract 规范化。相同 Run、相同源码和相同规则版本必须得到相同 hash。

## 6. API、权限和错误 Contract

### 6.1 API 边界

- O8-L3 MVP 只新增一个 GET 接口：`/api/v1/runs/{run_id}/materials`；
- 不新增 POST、PATCH、DELETE；
- 不新增独立 CLI 命令，CLI 继续使用已有 `run show` 查看来源；资料导出另立 Contract；
- 管理台只增加只读资料页和按 Scene 的筛选，不增加写操作。

### 6.2 稳定错误

| 情况 | HTTP | ErrorCode |
| --- | ---: | --- |
| Run 不存在或跨 Workspace | 404 | 统一资源不可见 |
| Run 尚未完成或缺少最终 Storyboard | 409 | `materials_projection_not_ready` |
| Facts/Scenes/Shots/Evidence 归属不一致 | 422 | `materials_projection_invalid` |
| 输出不符合 `materials.v1` | 422 | `schema_validation_failed` |
| 鉴权开启时无权读取 | 401/403 | 沿用 O6 资源授权 Contract |

错误响应不得把异常文本包装成成功资料，也不得返回其他 Workspace 的存在性信息。

## 7. 独立门禁

已新增独立的 `tests/gates/test_o8_l3_materials_contract_gate.py`、`tests/gates/test_o8_l3_materials_api_gate.py`、`tests/gates/test_o8_l3_materials_ui_gate.py` 和 `tests/gates/test_o8_l3_c7_receipt_gate.py`。它们分别使用脱敏 Fixture、FastAPI TestClient 和可复跑 Demo 验证纯投影、Run 状态、只读幂等、O6 资源授权、管理台入口和 C7 演示回执。

### C0：范围与边界门禁

- 只读资料投影不新增 Workflow、Runtime 状态、数据库表和模型调用；
- 不修改 O8-L2 的接口、ZIP、审核和恢复语义；
- 测试或静态检查证明没有 RAG、向量数据库和媒体生成依赖。

### C1：Schema 与稳定 ID 门禁

- 完整 `materials.v1` 可由 Pydantic 或等价 Schema 校验；
- 缺字段、未知字段、错误类型和空 Evidence 被拒绝；
- 相同输入两次生成完全相同的记录、排序、material ID 和 `projection_hash`；
- 同名资料在同一 ScriptVersion 内正确去重；不同 ScriptVersion 不共享派生 ID。

### C2：Evidence 与 lineage 门禁

- 每个投影记录都有合法 Evidence；
- Evidence offset 与原文切片逐字一致；
- 跨 ScriptVersion、跨 Run、未知 Evidence 和无依据自由文本都被拒绝；
- Shot 只来自最终 Storyboard，失败 Attempt 不会泄漏到结果。

当前 C0～C2 测试结果：`3 passed`。这证明纯投影模块已经满足 Schema、稳定 ID/hash、Evidence range 和 Artifact lineage 规则。

### C3：Run 状态门禁

- completed Run 返回 `status=ready`；
- waiting_review、paused、failed、needs_recovery、cancelled Run 返回 `materials_projection_not_ready`；
- 缺少 scenes、facts、storyboard 任一必要输入时返回结构化错误，不返回半成品。

### C4：只读与幂等门禁

- GET 前后数据库领域表行数、RunEvent、Attempt、Artifact 和 Checkpoint 不变化；
- 不触发 ModelProvider、ToolRegistry、队列或外部调用；
- 重复请求不创建新 Artifact，不产生新事件，响应 hash 保持一致。

### C5：权限与脱敏门禁

- 同 Workspace 且具备现有 O6 `project.read` 权限可读取；
- 跨 Workspace 资源统一 404；
- 开启鉴权时无 Token/错误角色按 O6 Contract 拒绝；
- 响应不包含 Secret、Provider 原始响应、数据库绝对路径或本地内部配置。

L3-2 已形成的 C3～C5 API 证据：

- `tests/gates/test_o8_l3_materials_api_gate.py`：`3 passed`；
- completed Run 返回 `materials.v1`，重复 GET 响应和 `projection_hash` 一致；
- GET 前后 SQLite 领域表计数和 FakeModel 调用数不变，接口不创建 RunEvent、Attempt、Artifact 或 Checkpoint；
- 未完成 Run 返回 `409 materials_projection_not_ready`；
- 鉴权开启时沿用 `_authorize_resource(..., "project.read", "run", run_id)`，同 Workspace 可读、跨 Workspace 返回 404、匿名请求返回 401；
- source adapter 只读取当前 Run 的 ScriptVersion、Run context、最终 step Artifacts 和 WorkflowVersion，不调用模型、工具、队列或 Runtime 写接口。

### C6：API 与管理台门禁

- API 返回状态、Schema、错误码和 `projection_hash` 符合 Contract；
- 管理台可展示人物、场景、地点、道具、镜头，并能按 Scene 筛选；
- 页面没有编辑、生成、删除按钮，不依赖聊天才能完成查看；
- 旧 O8-L1/O8-L2 页面和接口回归通过。

L3-3 已形成的 C6 证据：

- `tests/gates/test_o8_l3_materials_ui_gate.py`：`1 passed`；
- OPC Studio 新增 Materials 导航和独立资料页，可从当前 Run 或输入 completed Run ID 加载；
- 页面展示 Scene、Character、Location、Prop、Shot、Evidence ID、Artifact ID 和 `projection_hash`；
- Scene 下拉筛选仅在浏览器内过滤已返回的投影记录，不新增写 API、不修改 Run、不调用模型；
- 页面没有资料编辑、生成或删除操作；O8-L1/O8-L2 管理台回归仍通过。

C6 测试结果：`1 passed`。

### C7：人工演示与冻结门禁

使用脱敏虚构的至少三场景脚本完成：

1. Preview → Confirm → Run → Review → 局部返修 → completed；
2. 打开 Materials 页面，核对人物/地点/道具/镜头数量和来源 Evidence；
3. 重复刷新并核对 `projection_hash` 不变；
4. 用第二个 Workspace 请求同一 Run，确认统一 404；
5. 记录数据库行数、Event、Attempt、Artifact 前后无新增；
6. 导出或保存脱敏 JSON 响应作为人工演示 Receipt。

人工演示只能证明本地离线 Contract，不证明生产性能、多人协作、生产对象存储或真实 Provider 质量。

本次 C7 已通过。三场景演示使用 `FakeModel(success)` 完成审核拒绝、仅场景级返修、Materials 重复读取、Scene 筛选、只读计数和跨 Workspace 404 核对。可复跑脚本、完整步骤和脱敏 JSON 证据见 [o8-l3-freeze.md](o8-l3-freeze.md) 与 [o8-l3-c7-receipt.json](o8-l3-c7-receipt.json)。

## 8. 实施顺序（获准后）

| 步骤 | 工作 | 新增能力 | 退出条件 |
| --- | --- | --- | --- |
| L3-0 | 固化 Fixture、Schema、错误码和 hash golden | 可审查的 Contract 样例 | C0～C2 纯函数测试先通过 |
| L3-1 | 实现无副作用的 materials projector | 稳定资料投影 | 已通过：C0～C2 生产模块测试 `3 passed` |
| L3-2 | 接入 GET API 和 O6 资源授权 | 可查询的只读接口 | 已通过：C3～C5 API/只读/权限测试 `3 passed` |
| L3-3 | 增加管理台资料页和 Scene 筛选 | 可视化人物/场景/道具/镜头 | 已通过：C6 UI smoke `1 passed` |
| L3-4 | 脱敏本地人工演示和 Receipt | 可复核交付证据 | 已通过：C7 `1 passed`，O8-L3 已冻结 |

任一步骤失败都不得进入下一步；实现期间不得顺手扩展为第二条 Workflow 或修改 O8-L2 冻结范围。

## 9. O8-L3 进入和退出条件

### 进入条件

- O8-L2 冻结提交存在且工作区干净；
- 本文 Contract 经评审后不再存在未决字段、状态或权限歧义；
- Golden Fixture 不含公司剧本、内部 Prompt、账号、密钥或未确认许可证素材；
- C0～C2 的测试先写入仓库，且能在离线环境运行。

### 退出条件

- C0～C7 自动门禁通过；
- C7 人工演示 Receipt 和脱敏检查通过；
- O8-L1/O8-L2 全量回归通过；
- 文档、README、能力矩阵和阶段门禁明确标记 O8-L3 为“已冻结本地只读投影”，不扩大为第二条 Workflow；
- 如需编辑、导出、独立资产持久化或新 Workflow，必须重新建立下一子批次 Contract。

