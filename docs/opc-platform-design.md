# OPC 短剧创作平台设计文档

## 1. 设计摘要

OPC Short Drama Studio 是一个面向一人创作公司的中文短剧前期制作平台。它把剧本、人物、场景、道具、分镜、审核和制作资料组织成可版本化、可追溯、可恢复的工作流。

平台的核心抽象不是聊天，而是：

~~~text
Project → ScriptVersion → WorkflowVersion → Run → Step → Attempt
       → Artifact + Evidence → Review → Recovery → Export → Audit
~~~

### 1.1 设计目标

- 让一个人完成短剧前期制作中的重复结构化工作；
- 保证模型输出有原文依据、有 Schema、有审核入口；
- 只返修变化对象，不重做已经通过的对象；
- 进程中断、模型超时和外部结果未知时可以安全恢复；
- 新增工作流时不复制 Runtime、状态机和审计逻辑；
- 让每项能力都能通过代码、测试和演示证明。

### 1.2 设计非目标

- 不在第一版实现真实视频、图片和音频生成；
- 不把检索、向量数据库或长期记忆作为平台核心；
- 不提前拆微服务或部署 Kubernetes；
- 不实现面向互联网的大规模多租户和复杂计费；
- 不把聊天界面作为主要产品入口。

## 2. 产品边界

### 2.1 产品内

| 领域 | 第一版范围 |
| --- | --- |
| 项目 | Workspace、Project、Project settings |
| 剧本 | 文本导入、场景切分、Preview/Confirm、ScriptVersion |
| 创作资料 | 事实、分镜及其人物/地点/道具字段；独立资产表后置 |
| 工作流 | 第一版只交付 script-to-storyboard；script-to-shotlist 作为扩展验证 |
| 审核 | 场景审核、意见、通过、拒绝、局部修订 |
| 运行 | Run、Step、Attempt、Checkpoint、Artifact、Event |
| 导出 | JSON、CSV、HTML，后续增加表格制作包 |
| 质量 | Evidence coverage、Schema validation、基础连续性规则 |

### 2.2 第一版外部边界

| 领域 | 处理方式 |
| --- | --- |
| 真实模型 | 通过 `ModelProvider` Adapter，可选启用 |
| 图片/视频/音频 | 只保留 Provider 和 Artifact 扩展点 |
| 对象存储 | 本地存储默认，S3-compatible 接口预留 |
| 队列 | SQLite/数据库 Queue、LocalWorker、Lease/Fencing 和 Outbox 已有本地/隔离 Contract；生产长期 Worker 后置 |
| 用户权限 | O6-L 已有本地 Bearer Token、Workspace/RBAC、Secret 和审计；生产 IdP、TLS/CSRF 和长期安全运维后置 |
| 评测 | 先定义 Contract 和脱敏样本，完整评测闭环后置 |

## 3. 总体架构

~~~mermaid
flowchart TB
    USER[OPC Web 工作台 / CLI] --> CP[Control Plane]
    CP --> RUN[Workflow Runtime]
    RUN --> ADAPTER[WorkflowAdapter]
    ADAPTER --> W1[script-to-storyboard]
    ADAPTER --> W2[script-to-shotlist 扩展验证]
    ADAPTER --> W3[character-sheet 后续]
    RUN --> EXEC[Execution Plane]
    EXEC --> MODEL[ModelProvider]
    EXEC --> TOOLS[ToolRegistry]
    EXEC --> WORKER[Local / Persistent Worker]
    RUN --> DB[(SQLite / PostgreSQL)]
    RUN --> STORE[ArtifactStore]
    RUN --> EVENTS[RunEvent / Audit / Metrics]
    EVAL[Eval / Golden Dataset] -. gate .-> ADAPTER
~~~

### 3.1 Control Plane

Control Plane 负责：

- Workspace 和 Project；
- WorkflowDefinition 和 WorkflowVersion；
- Run 创建、查询、暂停、恢复、取消、重试；
- ReviewTask；
- Artifact、Evidence 和事件查询；
- Error Inbox；
- REST API、CLI 和管理台。

Control Plane 不直接实现模型业务逻辑，不绕过 Runtime 修改运行历史。

### 3.2 Workflow Runtime

Runtime 负责：

- 装载 WorkflowVersion；
- 校验输入；
- 推进步骤；
- 记录 Attempt；
- 保存 Checkpoint；
- 执行状态转换；
- 实现幂等和局部重试；
- 创建审核任务；
- 处理 unknown 和恢复；
- 写入 RunEvent。

### 3.3 Execution Plane

Execution Plane 提供：

- FakeModel；
- 官方 SDK Provider Adapter；
- ToolRegistry；
- LocalWorker；
- 后续 PersistentWorker；
- Timeout、Cancel、ExternalCall 和 reconciliation。

### 3.4 Data Plane

Data Plane 保存平台事实：

- SQL 数据库保存领域状态、元数据、Attempt、Review、Event；
- ArtifactStore 保存结构化输出和大文件；
- Evidence 保存原文引用和 hash；
- 队列只负责调度，不复制 Runtime 状态机；
- 缓存和派生索引不能成为唯一事实源。

## 4. OPC 核心工作流

### 4.1 script-to-storyboard

~~~text
prepare_input
  → split_script
  → build_source_index
  → extract_facts
  → validate_facts
  → generate_storyboard
  → validate_storyboard
  → wait_for_human_review
  → revise_rejected_scenes
  → adopt_result
  → export_artifacts
~~~

#### 输入

- `project_id`；
- `script_version_id`；
- Run 只接受已确认的 ScriptVersion；原始 UTF-8 文本必须先经过 Preview/Confirm；
- `workflow_version`；
- `model_policy`；
- `idempotency_key`。

#### 输出

每条 Shot 至少包含：

~~~text
scene_id
shot_id
shot_type
duration_hint
location
characters
action
camera
dialogue_or_voiceover
visual_intent
evidence_ids
~~~

### 4.2 script-to-shotlist（扩展验证，不属于第一版交付）

该工作流复用同一 Runtime，但输出重点是拍摄清单：

- 场次；
- 镜头编号；
- 景别；
- 演员；
- 地点；
- 道具；
- 台词；
- 拍摄备注；
- Evidence。

### 4.3 后续工作流

后续工作流必须各自定义：

- 输入 Schema；
- 输出 Schema；
- Evidence Contract；
- Step Graph；
- Review Gate；
- Recovery 规则；
- API/CLI；
- 导出格式；
- 独立 E2E 和失败测试。

## 5. 领域模型

### 5.1 核心实体

| 实体 | 作用 | 关键字段 |
| --- | --- | --- |
| Workspace | 未来的隔离边界 | `workspace_id`、名称、状态 |
| Project | 一部短剧或创作项目 | `project_id`、名称、配置、状态 |
| ScriptVersion | 不可变剧本版本 | `script_id`、版本、content_hash、parser_version |
| Scene | 已确认的场景 | `scene_id`、script_version、序号、范围 |
| Character | 目标领域实体；O3 不实现独立持久化 | `character_id`、名称、别名、属性、Evidence |
| Location | 目标领域实体；O3 不实现独立持久化 | `location_id`、名称、属性、Evidence |
| Prop | 目标领域实体；O3 不实现独立持久化 | `prop_id`、名称、连续性信息、Evidence |
| WorkflowDefinition | 逻辑工作流 | 名称、步骤、输入/输出契约 |
| WorkflowVersion | 可复现发布版本 | 版本、Schema、规则、Provider 策略 |
| Run | 一次工作流运行 | 状态、输入、版本、correlation_id |
| Task | 可调度业务任务 | 类型、优先级、状态、重试策略 |
| StepExecution | Run 中的一步 | step_id、step_name、状态、输入 hash |
| Attempt | 一次尝试 | attempt_no、快照、模型/Prompt 版本、错误 |
| Checkpoint | 安全边界快照 | 序号、下一步、上下文、Artifact 引用 |
| Artifact | 不可变产物 | 类型、hash、Schema、父产物 |
| Evidence | 原文依据 | 范围、原文、hash、规则版本 |
| ReviewTask | 人工审核任务 | 目标、状态、审核人、意见、版本 |
| ToolCall | 工具审计记录 | 名称、版本、输入/输出 hash、状态 |
| ExternalCall | 外部调用生命周期 | Provider、请求 ID、幂等键、状态 |
| RunEvent | 追加式事件 | 类型、序号、主体、payload、时间 |

### 5.2 Artifact 版本关系

~~~text
ScriptArtifact
   ↓ parent_artifact_ids
SceneArtifact
   ↓
FactArtifact
   ↓
StoryboardArtifact
   ↓
RevisionArtifact
~~~

Artifact 不覆盖。修订结果创建新的 Artifact，原结果标记为 superseded 或保留为历史版本。

## 6. 状态模型

### 6.1 Run 状态

~~~text
created → queued → running → waiting_review → completed
   │        │         │             │
   │        │         ├─────────────┘
   │        │         ├→ failed
   │        │         ├→ needs_recovery
   │        │         └→ paused
   │        └→ cancelled
   └→ cancelled
~~~

合法状态集合：

~~~text
created, queued, running, paused, waiting_review,
failed, completed, cancelled, needs_recovery
~~~

非法转换必须：

1. 抛出领域错误；
2. 不修改目标状态；
3. 写入拒绝事件；
4. 返回稳定 ErrorCode。

### 6.2 Step 状态

~~~text
pending → queued → running → succeeded
                         ├→ failed
                         ├→ waiting_review
                         ├→ unknown
                         └→ skipped
~~~

### 6.3 Review 状态

~~~text
pending → approved
        └→ rejected → revision_pending → pending
~~~

审核拒绝只使目标 Scene 或目标对象进入修订，不自动废弃无关对象。

### 6.4 ExternalCall 状态

~~~text
created → submitted → running → succeeded
                            ├→ failed
                            └→ unknown → reconciling
                                             ├→ succeeded
                                             ├→ failed
                                             └→ abandoned
~~~

`unknown` 在人工或 Provider 对账完成前不能创建第二次有副作用的提交。

## 7. Context 与 Evidence Contract

### 7.1 SourceIndex

SourceIndex 至少记录：

- `script_version_id`；
- `source_hash`；
- 字符起止位置；
- 行起止位置；
- 场景和章节映射；
- parser_version；
- 创建时间。

### 7.2 Evidence

O2/O3 核心 Evidence 至少记录：

- `evidence_id`；
- `script_id`；
- `scene_id`；
- `source_start`；
- `source_end`；
- `source_text`；
- `content_hash`；
- `script_version_id`；
- `validation_status`。

以下字段属于后续通用 Context Contract 扩展，不作为 O2/O3 的已实现要求：

- `rule_version`；
- `evidence_level`；
- `confidence`；
- `sensitivity`；

### 7.3 证据规则

- Fact 没有 Evidence 时不能进入 adopted 状态；
- Shot 没有 Evidence 时不能进入 approved 状态；
- Evidence 范围越界属于 `evidence_missing` 或 `schema_validation_failed`；
- Evidence 必须来自当前 ScriptVersion；
- 跨 Run 引用必须显式记录 lineage，不允许隐式读取；
- 人工确认可以提升状态，但不能伪造原文证据。

## 8. Runtime 执行算法

### 8.1 创建 Run

~~~text
校验 WorkflowVersion
  → 校验 ScriptVersion
  → 计算 input_hash
  → 检查 idempotency_key
  → 创建 Run、Step、Event
  → 写入 created / queued
~~~

### 8.2 执行 Step

~~~text
读取 Run 和 Step
  → 检查状态转换
  → 计算 step_input_hash
  → 查找成功 Attempt
  → 已存在则复用 Artifact
  → 不存在则创建新 Attempt
  → 调用 Adapter / Provider
  → Schema 和业务规则校验
  → 创建 Artifact
  → 保存 Checkpoint
  → 写入事件
~~~

### 8.3 幂等键

建议计算：

~~~text
idempotency_key = hash(
  workflow_version,
  step_name,
  input_hash,
  normalized_parameters,
  scene_scope,
  provider_version,
  schema_version,
)
~~~

相同键只能复用已确认成功的结果。失败和 unknown 不能伪装成成功缓存。

### 8.4 局部重试

场景级重试必须：

- 指定 `scene_id`；
- 校验该场景存在 rejected Review；
- 保留原 Attempt 和 Artifact；
- 新建 revision Attempt；
- 复用未拒绝场景；
- 重新创建目标 Review；
- 记录 `selective_retry_started` 和 `selective_retry_completed` 事件。

## 9. Provider 和 Tool 设计

### 9.1 ModelProvider

~~~python
class ModelProvider(Protocol):
    def generate_facts(...): ...
    def generate_storyboard(...): ...
    def revise_storyboard(...): ...
~~~

Provider 不直接写数据库、不直接改变 Run 状态。Runtime 负责把 Provider 结果转换为 Attempt、Artifact 和 Event。

### 9.2 FakeModel

默认模式：

~~~text
success
invalid_output
timeout
model_error
unknown
~~~

FakeModel 是离线门禁的一部分，不是临时 Mock。每种模式都必须有可重复测试。

### 9.3 ToolRegistry

以下是平台的目标工具契约，不代表 O4 已经完成权限和安全治理。O4 目前只验证版本、Schema、超时、重试、幂等、结构化错误和离线审计边界；权限、调用主体校验、字段级脱敏和持久化工具审计后置到 O6/O7。

每个工具登记：

- 工具名和版本；
- 输入 Schema；
- 输出 Schema；
- 超时；
- 重试策略；
- 幂等策略；
- 调用权限；
- 审计策略；
- 脱敏字段。

工具失败必须返回结构化错误，不得把异常文本包装成成功结果。

## 10. 持久化与存储

### 10.1 SQLite 模式

用于：

- 本地开发；
- 离线演示；
- 单元和集成测试；
- 个人作品库。

### 10.2 PostgreSQL 模式

用于：

- 并发事务验证；
- 生产索引；
- Worker 接管；
- Workspace/RBAC；
- Outbox 和审计查询。

### 10.3 ArtifactStore

统一接口：

~~~text
put(content, metadata) -> ArtifactRef
get(artifact_id) -> ArtifactContent
exists(artifact_id) -> bool
mark_superseded(artifact_id) -> None
~~~

默认使用本地文件存储；S3/MinIO 只能通过 Adapter 接入，不改变 Artifact 元数据 Contract。

当前 O5 已实现 `put`、`get` 和内容 hash 校验的离线/注入式 Contract，并完成一次 MinIO 上传、读取和恢复演练；`exists`、删除标记、对象保留策略、断网重试和对象一致性修复仍未完成。

## 11. Worker 与恢复设计

### 11.1 本地 Worker

第一阶段只要求：

- Queue 入队；
- Lease；
- Runtime 执行；
- 成功 Ack；
- 失败 Nack；
- 复用 Runtime 的恢复逻辑。

### 11.2 生产 Worker 扩展

当前 O5 已在 SQLite/离线边界实现并测试部分租约、心跳、可见性超时、fencing、退避和死信 Contract，并完成一次隔离 PostgreSQL 并发演练；以下列表仍是生产 Worker 的目标边界，不能视为已完成的生产能力。

后续增加：

- `lease_owner`；
- `lease_expiry`；
- `heartbeat_at`；
- `fencing_token`；
- `visibility_timeout`；
- `retry_at`；
- `dead_letter`；
- 优雅取消和排空。

队列不应自行执行第二套状态机，业务状态以数据库 Runtime 为准。

## 12. 管理台设计

管理台不是聊天首页，主导航建议为：

~~~text
项目
  ├── 剧本
  ├── 人物 / 场景 / 道具
  ├── 分镜 / 镜头表
  ├── Runs
  ├── Reviews
  ├── Error Inbox
  └── Exports
~~~

Run 详情页至少展示：

- Run 状态和当前步骤；
- Step 时间线；
- Attempt 历史；
- 输入 hash 和版本；
- Artifact lineage；
- Evidence 原文范围；
- Review 结果和意见；
- ExternalCall 状态；
- 错误、恢复和重试入口。

## 13. API 设计

### 13.1 核心接口

~~~text
POST /api/v1/script-previews
GET  /api/v1/script-previews/{preview_id}
PATCH /api/v1/script-previews/{preview_id}/scenes/{scene_id}
POST /api/v1/script-previews/{preview_id}/confirm
GET  /api/v1/script-versions/{script_version_id}
GET  /api/v1/script-versions/{script_version_id}/compare/{other_version_id}
POST /api/v1/script-versions/{script_version_id}/rollback
POST /api/v1/runs
GET  /api/v1/runs
GET  /api/v1/runs/{run_id}
POST /api/v1/runs/{run_id}/pause
POST /api/v1/runs/{run_id}/resume
POST /api/v1/runs/{run_id}/cancel
POST /api/v1/runs/{run_id}/retry
GET  /api/v1/runs/{run_id}/events
GET  /api/v1/runs/{run_id}/artifacts
GET  /api/v1/runs/{run_id}/reviews
GET  /api/v1/runs/{run_id}/source
GET  /api/v1/runs/{run_id}/materials
GET  /api/v1/runs/{run_id}/attempt-diff
GET  /api/v1/runs/{run_id}/review-diff
POST /api/v1/runs/{run_id}/reviews/batch
POST /api/v1/reviews/{review_id}/approve
POST /api/v1/reviews/{review_id}/reject
GET  /api/v1/runs/{run_id}/delivery-package
GET  /api/v1/error-inbox
~~~

项目创建接口和统一远程资源管理接口属于后续 Control Plane 扩展；当前本地模式会在导入 Preview 时确保 Workspace/Project 存在。

### 13.2 Error Envelope（目标契约）

~~~json
{
  "ok": false,
  "error": {
    "code": "external_result_unknown",
    "message": "外部结果需要人工确认",
    "retryable": false,
    "result_unknown": true,
    "correlation_id": "corr_demo_001",
    "details": []
  }
}
~~~

CLI 只能依赖 `code`、`retryable`、`result_unknown` 和退出码，不依赖异常文本。

当前 O2～O4 的 API/CLI 已统一主要错误码，并在 ExternalCall 对账入口提供局部错误字段；完整 `ok/error/retryable/result_unknown/correlation_id/details` Envelope、稳定退出码矩阵、远程 CLI 和版本协商属于后续 R4 Control Plane 阶段，当前不能宣称已完成。

## 14. 可观测性

每次运行需要能够按以下维度检索：

- `correlation_id`；
- `run_id`；
- `step_id`；
- `attempt_id`；
- `artifact_id`；
- `external_call_id`；
- `review_id`。

第一版记录：

- Run/Step/Attempt 时间；
- 成功率、失败率和重试率；
- 模型/工具调用次数；
- unknown 数量；
- Review 等待时间；
- Artifact 大小和 hash；
- 基础耗时。

OpenTelemetry Collector 的基础 Workflow Step 链路已完成一次隔离演练；生产级采样、导出可靠性、成本和质量看板仍属于后续生产化能力。

## 15. 安全和脱敏

### 15.1 数据边界

- 真实剧本默认不提交 Git；
- Artifact 目录加入 `.gitignore`；
- `.env` 只保留模板；
- Provider 原始响应默认不写日志；
- 当前导出在已授权 Workspace 范围内提供完整内容；脱敏导出属于 O6-P，尚未作为已支持能力承诺；
- Secret 不进入前端、测试和截图；
- 参考资产只以 Ref-A～Ref-P 出现在设计文档中。

### 15.2 权限边界

O6 本地 RBAC 已区分：

- Operator：创建和运行；
- Reviewer：批准和拒绝；
- Developer：发布 WorkflowVersion；
- Auditor：只读查看事件和 Artifact；
- Admin：Workspace 和安全设置。

API Token、WorkspaceMember 和 Permission 通过 `agent_platform/security.py` 持久化；跨 Workspace 资源默认返回统一 404。API Artifact 读取、CLI 导出/审核/运行、ToolRegistry 调用和 Workflow publish 已有本地授权门禁；生产 IdP、TLS/CSRF 和生产 Secret Manager 归入 O6-P。

## 16. 评测设计

评测不能只判断 JSON 是否有效，还要判断：

- 场景是否完整；
- Fact 是否有 Evidence；
- Shot 是否有 Evidence；
- Evidence 范围是否正确；
- 人物、场景和道具是否一致；
- 审核后修改量是否下降；
- 模型耗时、成本和重试率是否可接受。

Scorer 顺序：

~~~text
Schema Scorer
  → Rule Scorer
  → Evidence Scorer
  → Continuity Scorer
  → Human Sampling
  → 可选语义 Judge
~~~

语义 Judge 不能单独决定高风险通过。

## 17. 部署模式

### 17.1 本地模式

~~~text
FastAPI + Runtime + SQLite + LocalArtifactStore + FakeModel
~~~

适合开发、演示和离线验收。

### 17.2 单机 PostgreSQL 模式

~~~text
API + LocalWorker + PostgreSQL + Local/S3 ArtifactStore
~~~

适合个人长期使用和并发事务验证。

### 17.3 生产扩展模式

在 O5-P、O6-P 和 O7 分别验收后，再按真实瓶颈考虑：

- API/Worker 分进程；
- PostgreSQL 连接池和备份；
- 对象存储；
- Redis 作为可重建缓存；
- 专用队列；
- OpenTelemetry；
- 生产 Secret Manager；
- 生产身份、TLS/CSRF 和分布式安全运维。

## 18. 关键设计决策

### D1：Runtime 作为唯一状态机

WorkflowAdapter 不自行保存 Run 状态，不创建第二套重试逻辑。

### D2：Evidence 优先于自由生成

事实和镜头必须能回到输入文本；没有证据的结果不能默认采用。

### D3：模块化单体优先

个人 OPC 产品先保证可运行、可测试和可恢复，再按真实瓶颈拆分服务。

### D4：真实模型可插拔

FakeModel 是默认门禁；真实 Provider 通过官方 SDK 和适配器接入。

### D5：不把 RAG 作为平台核心

短剧证据优先来自明确的原文范围和版本化 SourceIndex，而不是隐式向量召回。

### D6：审核是领域状态

ReviewTask、意见、审批人和版本进入持久化模型，不只写在前端状态。

### D7：未知结果优先安全

外部调用结果不明确时暂停并对账，不以重试换取表面成功率。

## 19. 当前冻结状态（O5-L / O5-P / O6-L / O6-P / O7-L4 / O8-L1 / O8-L2 / O8-L3）

O5 的设计边界已经拆分为本地验收和生产就绪两个层次。当前实现应按以下口径理解：

1. O5-A 离线 Contract 已通过；
2. O5-B PostgreSQL 并发与迁移、O5-C MinIO/备份恢复、O5-D 基础观测已经完成一次真实隔离演练；
3. O5-L 已有 SQLite 与一次隔离 PostgreSQL 独立进程接管、旧 Worker fencing 和 Outbox 重启幂等证据；本地验收通过；
4. O5 的真实演练证据集中记录在 [o5-real-drill-report.md](o5-real-drill-report.md)；
5. O5-P 包含生产长期 Worker、长期 Outbox、日志归档、外部通知和跨主机故障运维，因当前没有服务器而延期；
6. O6-L 的本地身份、Workspace/RBAC、Token、Secret、审计和授权 Contract 已通过 10 项门禁并冻结；默认 `AUTH_ENABLED=false` 仅用于兼容既有离线 CLI；
7. O6-P 包含 TLS/CSRF、外部 IdP、生产 Secret Manager、脱敏导出、分布式限流和长期安全运维，因当前没有服务器而延期；
8. O7-L1～L4 已完成本地/隔离 Eval、质量、成本和 Provider usage Contract，不要求先完成 O5-P 或 O6-P；
9. O7-L4 不包含真实网络 Provider、供应商账单 API、跨主机长期质量采集或生产 SLO；
10. 在 O5-P/O6-P 和真实 Provider 生产质量验收完成前，不能把平台描述为生产级企业平台。
11. O8-L1 已完成本地 `OPC Studio`、项目读模型、Run/Review/Evidence/Artifact/Error Inbox 展示和 JSON/CSV/HTML HTTP 导出；
12. O8-L2 已完成 Evidence 原文高亮、Attempt/Review Diff、Run 内批量审核和带哈希 Manifest 的本地 ZIP 资料包；冻结证据见 [o8-l2-freeze.md](o8-l2-freeze.md)。更多工作流、多人会签、生产对象存储和生产前端仍未完成。
13. O8-L3-L1～L4 已实现 `materials.v1` 纯函数只读创作资料投影、API/权限接入、管理台资料页、Scene 筛选和三场景脱敏人工演示，并通过 C0～C7；冻结证据见 [o8-l3-freeze.md](o8-l3-freeze.md) 和 [o8-l3-c7-receipt.json](o8-l3-c7-receipt.json)。这只是本地 SQLite/FakeModel Contract，资料编辑、第二条 Workflow、生产前端和生产验收仍延期，边界见 [o8-l3-contract-and-gates.md](o8-l3-contract-and-gates.md)。

真实演练环境清理后，不能把“历史通过证据”误写成“当前环境可立即复现”。重新演练必须使用独立 Compose project、磁盘空间预检和不默认构建的启动方式。

## 20. 设计完成标准

本设计进入完整实现阶段前，必须能够回答：

1. 一份剧本如何导入、确认和版本化；
2. 一个 Shot 如何关联 Evidence；
3. 一个被拒绝场景如何产生新 Attempt；
4. 一个进程中断如何从 Checkpoint 恢复；
5. 一个未知外部调用如何避免重复副作用；
6. 一个新 Workflow 如何不修改核心 Runtime；
7. 一个参考能力如何脱敏和独立重写；
8. 一个模型变更如何通过 Eval 证明质量变化；
9. 一个导出文件如何避免泄露受保护数据；
10. 一次提交如何通过测试、扫描和阶段门禁。

