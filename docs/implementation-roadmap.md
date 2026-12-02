# 能力矩阵完整实现路线图

## 1. 使用说明

本文档把 capability-matrix.md 中的 A、B、C 状态转换为可执行的开发步骤。

- A：当前已经实现，本路线图只做增强和生产化；
- B：当前已有接口、Adapter 或离线 Contract，本路线图负责补齐真实边界；
- C：当前是规划或延期能力，本路线图定义首次实现顺序。

每个步骤都包含：

1. 实现目标；
2. 需要修改或新增的模块；
3. 实现完成后新增的功能；
4. 必须补充的测试；
5. 进入下一步的门槛。

R0～R8 是能力矩阵的长期路线记录；当前唯一执行入口是开工门禁 O0～O8。本路线图从“能力矩阵完整实现”开始，不把已有的离线 Contract 直接等同于生产能力。

## 2. 总体依赖关系

~~~text
R0 能力基线与 Contract Registry
  ↓
R1 Context Contract 与 Evidence 体系
  ↓
R2 Script Processing 与 Preview/Confirm
  ↓
R3 Agent Tool Bridge 与 ExternalCall Reconciliation
  ↓
R4 统一 API/CLI/Error Contract
  ↓
R5 PostgreSQL、生产队列、对象存储和观测
  ↓
R6 身份、权限、Workspace 隔离和安全
  ↓
R7 真实模型、评测和质量闭环
  ↓
R8 更多工作流和管理台产品化
~~~

不能跳过 R0～R4 直接扩展更多业务工作流。否则新增工作流会继续建立在不完整的 Context、错误和外部调用语义上。

## 3. R0 能力基线与 Contract Registry

### 3.1 实现目标

将当前能力矩阵变成可被代码、测试和 CI 消费的能力登记表。

### 3.2 主要实现

建议新增：

~~~text
agent_platform/contracts/
├── registry.py
├── versions.py
├── errors.py
├── events.py
└── compatibility.py
~~~

具体工作：

- 给 Script、Scene、Evidence、Fact、Shot、Storyboard、Review、Artifact 建立 Schema 版本；
- 为每个 Contract 登记名称、版本、兼容范围、生产状态和测试入口；
- 为 RunEvent、ExternalCall、Error Envelope 建立稳定事件类型；
- 将 capability-matrix 中每一行映射到 implementation path、test path 和 demo command；
- 增加 Contract 兼容性检查，阻止未知版本进入 Runtime；
- 将当前硬编码的 workflow version、prompt version、schema version 统一纳入版本对象。

### 3.3 实现后新增功能

- 可以查询某个对象当前使用的 Schema 版本；
- 旧 Artifact 可以按照版本策略读取；
- 新版本发布前可以发现不兼容字段；
- 任何能力都能从文档追踪到代码、测试和演示；
- CI 可以检查“文档标记为 A 但没有测试”的情况。

### 3.4 测试和验收

- Schema version registry 测试；
- 向后兼容和拒绝不兼容版本测试；
- Event type registry 测试；
- Contract 到代码/测试路径完整性测试；
- 重复注册和未知版本失败测试。

### 3.5 完成门槛

- 所有当前 A 状态能力有登记记录；
- 所有当前 B/C 状态能力有缺口和目标版本；
- Runtime 不再接受未登记的 workflow/schema/event version。

## 4. R1 Context Contract 与 Evidence 体系

### 4.1 对应能力矩阵

主要补齐 Context 的 B/C 能力：

- 通用 SourceIndex；
- EvidenceRange 和 EvidenceCoverage；
- RuleResult；
- confidence、evidence_level、sensitivity、status；
- 跨业务 lineage；
- Schema 版本兼容。

### 4.2 主要实现

建议新增：

~~~text
agent_platform/context/
├── source_index.py
├── evidence.py
├── rules.py
├── coverage.py
├── lineage.py
└── contracts.py
~~~

实现内容：

- 将当前 storyboard 中的场景切分和 Evidence 生成抽象为通用服务；
- Evidence 增加 rule_version、evidence_level、confidence、sensitivity 和 validation_status；
- SourceIndex 同时保存字符范围、行范围和原文 hash；
- RuleEngine 返回结构化 RuleResult，不直接抛出不可解释文本；
- 建立跨 Run、跨 Artifact、跨 Scene 的 lineage 查询；
- 支持 Evidence 的脱敏视图和审计视图；
- 将无依据事实、越界范围、跨 Run 引用统一收敛为 Context 错误。

### 4.3 实现后新增功能

- 新工作流可以复用同一套 Evidence 和 SourceIndex；
- 用户能看到“这条事实为什么被接受或拒绝”；
- 可以区分原始证据、模型推断和人工确认；
- 证据缺失会显示具体规则、字段和来源范围；
- 允许对历史 Evidence 做版本化比较；
- 未来人物表、镜头表和制作计划可以共享同一证据链。

### 4.4 测试和验收

- Evidence range 字符/行坐标一致性测试；
- 越界、空文本、跨 Run、跨 Script 引用测试；
- evidence_level/confidence/sensitivity 校验测试；
- RuleResult 可解释错误测试；
- Artifact lineage 跨修订、跨步骤查询测试；
- 同一输入在同一规则版本下生成稳定 Evidence ID 测试。

### 4.5 完成门槛

- script-to-storyboard 改用通用 Context Contract；
- script-to-shotlist 不再维护自己的 Evidence 逻辑；
- 所有事实和分镜输出都能查询来源、规则版本和校验结果。

## 5. R2 Script Processing 与 Preview/Confirm

### 5.1 对应能力矩阵

主要补齐 Main 的 B/C 能力：

- Parser Strategy；
- 多格式剧本解析；
- 导入 Preview；
- 人工 Confirm；
- Validation Report；
- 解析规则版本化；
- 局部修改和回滚。

### 5.2 主要实现

O2 已完成的最小实现：

~~~text
agent_platform/script_processing/
├── parser.py
├── preview.py
├── validation.py
└── __init__.py
~~~

实现内容：

- 将当前 _split_script 从业务 Adapter 中抽出；
- 定义 ParserStrategy 接口和解析规则版本；
- 当前版本先支持确定性场景标题切分；多格式策略保留为扩展点；
- 生成 ImportPreview，不直接进入模型生成；
- 允许用户修改场景边界、标题和标签；
- Confirm 后才创建正式 confirmed ScriptVersion 和 Scene；Run 创建 run-scoped Evidence；
- 修改一个场景时保持无关 scene_id、Evidence 和 Artifact 不变；
- 输出结构化 ValidationReport；
- 允许保存 rejected import、修订版本和回滚版本。

O2 实际代码和门禁已落地：`ImportPreviewModel`、Alembic `0005_script_import_preview`、版本化 Runtime/API/CLI，以及 `tests/gates/test_o2_contract_gate.py`。O2 当前只证明 SQLite/离线单进程边界；多格式 Parser、PostgreSQL 并发、生产 Worker 和真实 Provider 不在本阶段。

### 5.6 O3 `script-to-storyboard` MVP（已通过离线门禁）

O3 在 O2 confirmed ScriptVersion 之上交付第一条真实业务闭环：

- 执行 `prepare_input` 到 `export_artifacts` 的 11 步工作流；
- 对 Fact、Shot 和 Storyboard 执行 Pydantic、Evidence 归属和基础连续性校验；
- 在 `waiting_review` 暂停，按 scene 创建 ReviewTask；
- 只对被拒绝场景执行 `revise_rejected_scenes`，通过场景复用原结果；
- 每个安全边界创建 Checkpoint，进程中断后恢复且不重复成功步骤；
- 审核完成后允许 JSON、CSV、HTML 导出，未完成审核的 Run 被拒绝导出。

O3 证据为 `tests/gates/test_o3_contract_gate.py` 的 6 项 Contract 门禁、阶段 5 的 API/CLI/管理页门禁和现有端到端演示。O3 只证明 SQLite/离线 MVP，不包含真实模型生产闭环、生产级 Worker 并发、权限系统、完整管理台或其他业务工作流。

### 5.3 实现后新增功能

- 用户可以在生成分镜前预览和修正剧本拆解；
- 同一剧本可以使用不同 Parser 版本重新解析；
- 复杂剧本格式可以通过新增 Strategy 扩展；
- 错误不再只显示“解析失败”，而是显示具体行、字段和建议；
- 重新解析不会无条件破坏历史 Run；
- 人工确认后的 ScriptVersion 可重复使用。

### 5.4 测试和验收

- 多种剧本格式解析测试；
- Unicode、空行、长行和混合换行测试；
- Preview 不落正式 Artifact 测试；
- Confirm 后稳定 ID 测试；
- 修改一个场景不影响其他场景测试；
- ValidationReport 错误定位测试；
- 解析规则版本回放和回滚测试。

### 5.5 完成门槛

- script-to-storyboard 只能消费 Confirmed ScriptVersion；
- Preview 和 Confirm 的 API/CLI 有稳定 Contract；
- 解析规则升级有迁移或兼容策略；
- 现有离线 E2E 全部保持通过。

## 6. R3/O4 Agent Tool Bridge 与 ExternalCall Reconciliation（O4 已冻结）

### 6.1 对应能力矩阵

主要补齐 Agent Workflow 的 B 能力：

- nonce/session；
- correlation ID；
- stale callback；
- 结果未知；
- provider reconciliation；
- ToolRegistry 版本和调用契约。

工具权限、调用主体校验、请求/响应字段级脱敏和持久化工具审计不属于本阶段，分别留到 R6/O6 安全阶段及后续治理阶段。

### 6.2 主要实现

O4 已完成 SQLite/离线 ExternalCall reconciliation Contract。实现集中在现有模块化单体边界，不新增未实现的 `execution/` 服务目录；ToolRegistry 权限、字段级脱敏和真实云端对账后置。

扩展：

~~~text
agent_platform/tools.py
agent_platform/providers.py
agent_platform/runtime.py
agent_platform/repository.py
migrations/versions/0006_external_call_reconciliation.py
tests/gates/test_o4_contract_gate.py
~~~

实现内容：

- ProviderCallMetadata 和 ExternalCall 增加 provider_request_id、session_id、nonce、generation 和 correlation_id；
- ExternalCall 增加 `reconciling` 中间状态和 receipt fence；
- 迟到回执必须根据 nonce、session 和 generation 拒绝；
- 同一幂等键的重复回执只能产生一个成功结果；
- provider 超时后进入 `unknown`，人工对账后进入成功、失败或放弃；
- 增加人工确认和 Provider 查询 API/CLI；
- Provider 成功但本地提交失败时保留 `reconciling`，禁止盲目重复调用；
- ToolRegistry 权限、字段脱敏、调用主体校验和持久化工具审计留到 O6/O7。

### 6.3 实现后新增功能

- 外部调用断线后可以查询，而不是盲目重试；
- 旧 Worker 或旧回调不会污染新 Run；
- Anthropic 官方 SDK 调用有可追踪的请求回执边界；
- 管理台可以显示调用正在确认、已确认或需要人工处理；
- ExternalCall 状态、回执和关联标识可以查询；ToolRegistry 当前仅提供进程内审计 Contract，权限和字段脱敏后置。

### 6.4 测试和验收

- 请求发出但响应丢失测试；
- 迟到回执测试；
- 重复 callback 测试；
- 同一幂等键并发调用测试；
- provider reconciliation 成功/失败测试；
- provider 成功但数据库提交失败的恢复测试。

### 6.5 完成门槛

- unknown 不会被默认 resume 盲目重放；
- 所有外部调用均可通过 correlation_id 查询；
- 同一外部结果最多产生一个成功 Artifact；
- Anthropic Adapter 的官方 SDK 离线 Contract 通过；真实外网 E2E 作为后续隔离专项，明确不属于当前 O4 门禁；
- O4 receipt fence、reconciliation、API/CLI 和本地提交失败测试通过。

## 7. R4 统一 API、CLI 和 Error Contract

### 7.1 对应能力矩阵

主要补齐 CLI 的 B 能力和 Control Plane 的远程边界：

- Error Envelope；
- 稳定退出码；
- retryable/result_unknown；
- correlation_id；
- 幂等键；
- 本地/远程模式统一；
- 分页、版本协商和脱敏。

### 7.2 主要实现

建议新增：

~~~text
agent_platform/controlplane/
├── envelopes.py
├── pagination.py
├── auth_context.py
├── versioning.py
└── client.py
~~~

扩展 CLI：

- 增加 endpoint、token、workspace、timeout 和 idempotency-key；
- 本地模式继续直接使用 Runtime；
- 远程模式调用 REST API；
- 统一成功、业务失败、可重试失败和结果未知输出；
- 稳定退出码不随异常文本变化；
- 默认隐藏内部 traceback 和敏感响应；
- 大列表支持分页和过滤；
- 所有请求携带 correlation_id。

### 7.3 实现后新增功能

- 同一条 CLI 命令可以切换本地模式和远程模式；
- 自动化脚本可以可靠判断是否重试；
- 用户可以查询“请求是否真正执行”的未知结果；
- 远程 API 和本地 Runtime 的错误语义一致；
- 大量 Run、Review 和 Artifact 可以分页查询；
- 作品库外部用户可以通过稳定 API 使用平台。

### 7.4 测试和验收

- Error Envelope 全部错误类型测试；
- CLI 退出码矩阵测试；
- 本地/远程命令一致性测试；
- retryable/result_unknown 映射测试；
- 幂等键透传测试；
- 分页、过滤和版本协商测试；
- 默认脱敏和显式 debug 模式测试。

### 7.5 完成门槛

- CLI 不再依赖异常文本判断失败类型；
- REST、CLI、Runtime 共用错误码；
- API 文档、CLI help 和 README 完全一致；
- 旧客户端的兼容策略有测试。

## 8. R5 生产数据、队列、对象存储和观测

当前 O5 代码和真实演练入口已实现，并已完成一次真实基础设施演练；但生产 Worker 故障接管、长期 Outbox 发布和运维归档仍未完成，因此不能把 R5/O5 标记为“生产级全部完成”。SQLite/离线 Worker Contract、PostgreSQL 并发、MinIO、备份恢复、Prometheus/Alertmanager 和 OTel 基础链路的证据见 [o5-real-drill-report.md](o5-real-drill-report.md)。

### 8.1 对应能力矩阵

主要补齐 O5-P 的生产边界；O5-L 的本地/隔离 Contract 已完成：

- PostgreSQL Worker 长期运行、被杀后的跨主机接管、长期 Outbox 发布和日志归档；SQLite 与一次 PostgreSQL 进程接管、Outbox 重启证据已先行通过；
- 外部队列、长期排空和故障恢复；
- S3/MinIO 断网、重试、对象一致性修复和保留策略；
- OpenTelemetry 生产采样、导出可靠性和告警通知闭环。

### 8.2 主要实现

数据库：

- 补充唯一约束、复合索引和查询索引；
- 增加 migration lock 和在线迁移策略；
- 配置连接池、事务隔离和重试；
- 增加备份、恢复和数据保留策略。

Worker（O5-L 已有 Contract，O5-P 继续完善）：

- 完成长周期 lease/heartbeat/visibility timeout 运维和跨主机接管；
- 支持优雅取消、排空和生产队列 Adapter；
- 保持 ack/nack、fencing 与 Runtime 状态一致。

Artifact：

- 补齐真实 S3/MinIO 的断网重试、URI 可用性检查和对象保留策略；
- 增加数据库 metadata 与对象内容的一致性修复任务。

Observability：

- Run/Step/Attempt/ExternalCall trace；
- 成功率、失败率、重试率、耗时、队列积压和模型成本；
- Error Inbox 告警；
- 日志脱敏和长期归档。

### 8.3 实现后新增功能

- 多个 Worker 可以安全并行处理 Run；
- Worker 崩溃后任务会自动恢复；
- 大型 Artifact 不再依赖本地磁盘；
- 运维人员可以看到队列、模型、数据库和 Artifact 的健康状态；
- 可以通过指标发现慢步骤、异常重试和成本异常；
- 生产数据有备份和恢复路径。

### 8.4 测试和验收

- 多 Worker 同一消息抢占测试；
- lease 过期和 fencing 测试；
- Worker 被杀后的恢复测试；
- Outbox 发布器重启幂等、Sink 失败 pending 保留和重复投递去重测试；
- PostgreSQL 并发事务测试；
- S3/MinIO 上传、读取、断网和重试测试；
- 备份恢复演练；
- OTel trace 与 correlation_id 对齐测试；
- 指标和告警阈值测试。

### 8.5 完成门槛

- 不能重复产生成功 Artifact；
- 不能丢失 ReviewTask 和 Checkpoint；
- PostgreSQL 和对象存储均有独立演练记录；
- PostgreSQL 生产 Worker 的长期并发、被杀接管和故障测试通过；Outbox 长期发布和运维证据完整。

## 9. R6 身份、权限和安全

### 9.1 对应能力矩阵

**当前状态**：O6-L 本地身份、RBAC、Workspace 隔离、Token、Secret、审计、API/CLI/Artifact/Tool/Workflow publish 授权已通过 10 项门禁并冻结。O6-P 不再重复实现本地 Auth/RBAC，剩余内容是生产身份基础设施和安全运维：

- 外部 IdP/OIDC、TLS/CSRF；
- 云 KMS/Vault、长期密钥轮换和多主机身份生命周期；
- 分布式限流、脱敏导出和生产安全审计归档。

### 9.2 已实现与剩余实现

领域对象：

- User；
- WorkspaceMember；
- Role；
- Permission；
- APIKey/Session；
- AuditActor。

权限点：

- Workspace 读取和管理；
- Project 读取、运行和导出；
- Review 批准/拒绝；
- Workflow 发布；
- Artifact 读取；
- Error Inbox 处理；
- Tool/Model 调用权限。

O6-L 已实现：

- Token 不进入日志；
- Secret Manager 注入模型凭据；
- 请求大小和文件大小限制；
- API 限流；
- 管理操作写 AuditEvent；
- API/CLI/Artifact/Tool/Workflow publish 的 Workspace 授权。

O6-P 剩余：

- TLS/CSRF 和外部 IdP/OIDC；
- 生产 Secret Manager、分布式限流和脱敏导出；
- 多主机身份生命周期、长期密钥轮换和安全审计归档。

### 9.3 O6-L 已新增功能与 O6-P 目标

O6-L 已新增：

- 多个本地协作者可以在 Workspace 内受控共享；
- 不同 Workspace 之间无法读取数据；
- 只有授权 Reviewer 可以批准结果；
- 只有授权 Developer 可以发布 Workflow；
- 重要操作可追溯到具体用户；
- 本地 Secret 可以轮换且不写入明文数据库。

O6-P 目标：

- 接入外部 IdP、TLS/CSRF 和生产 Secret Manager；
- 支持脱敏导出、分布式限流和长期安全审计归档。

### 9.4 测试和验收

- 未授权读取/修改测试；
- 跨 Workspace 访问测试；
- RBAC 角色矩阵测试；
- Token 泄漏扫描；
- 限流和大输入测试；
- Secret rotation 测试；
- 审计完整性测试。

### 9.5 完成门槛

- 所有 API、CLI、Artifact 和 Tool 路径都执行权限校验；
- 权限拒绝不泄露资源是否存在；
- 安全扫描、依赖扫描和审计测试通过。

## 10. R7 真实模型和质量评测

### 10.1 对应能力矩阵

补齐真实模型能力：

- Prompt/Model/Schema 版本关联；
- Golden script 评测；
- Evidence 准确率；
- 质量、成本、延迟和人工修改指标；
- 降级、限流和模型回滚。

### 10.2 O7-L1 已完成：评测数据与版本 Contract

O7-L1 先固定评测输入和版本语义，不提前实现 Scorer 或真实 Provider 回归。已新增：

~~~text
agent_platform/evaluation/
├── __init__.py
└── datasets.py
examples/evaluation/golden_cases.json
tests/gates/test_o7_l1_contract_gate.py
~~~

实现内容：

- 只接受 `synthetic` 或 `redacted_fixture` 来源类型；
- 为每个 Case 保存期望场景、事实、Evidence 原文范围和 Shot 规则；
- 固定 dataset、model、Prompt、Schema、Parser 和 Workflow 版本；
- 根据来源和脚本生成稳定 Case/Scene ID；
- 对完整 Case 生成确定性 fingerprint，版本元数据变化会改变 fingerprint；
- 使用 Pydantic `extra="forbid"` 拒绝未知字段；
- 拒绝绝对路径、secret-like 内容和非公开来源；
- 生成可 JSON round-trip 的 `EvaluationReceipt`，状态仅表示 Contract 已验证。

O7-L1 通过证据为 `tests/gates/test_o7_l1_contract_gate.py` 的 12 项门禁、全量 `116 passed, 5 skipped`、Ruff 检查和格式检查。该阶段不新增数据库迁移、API、CLI 或真实模型调用。

### 10.3 O7-L1 实现后新增功能

- 可以在本地加载一份版本明确且可复现的 Golden Dataset；
- 可以证明评测 Case 的来源边界、Evidence 范围和 Shot 规则是合法的；
- 可以对同一 Case 生成稳定 fingerprint，发现版本或样本内容变化；
- 可以把 Contract 验证结果序列化为 Receipt，供后续 Scorer 和报告使用；
- 公开样例不依赖公司数据、内部路径、账号、密钥或外部服务。

### 10.4 O7-L2 已完成：离线 Scorer 与回归 Receipt

O7-L2 已新增 `agent_platform/evaluation/scorer.py`，读取 O7-L1 Dataset Contract 并执行：

- Shot/Fact Pydantic Schema 校验和结构化 issue；
- 同场景 Evidence 校验、Evidence coverage 和 expected Evidence recall；
- 按 Golden Scene 的最小 Shot 数计算场景完整率；
- 按场景、类型、规范化值和 Evidence 集合计算 Fact coverage；
- 固定权重质量分：结构 20%、Evidence coverage 30%、场景完整率 30%、Fact coverage 20%；
- 显式阈值、Baseline quality delta 和可 JSON round-trip 的 Regression Receipt。

O7-L2 的离线入口是 `score_case()` 和 `build_regression_receipt()`。非法输出不直接中断评测，而是进入 `EvaluationScore.issues`；缺少 Baseline 时使用 `baseline_not_available`，不会伪造回归结论。其 8 项专项门禁覆盖完整候选、错误 Evidence、Schema、版本隔离、回归失败和 Receipt 稳定性。

O7-L2 不调用 FakeModel、真实 Provider 或外部服务，也不采集 Token、耗时、成本和人工修改率；这些进入 O7-L3。

### 10.5 O7-L3 已完成：FakeModel/Runtime 指标闭环

O7-L3 已新增 `agent_platform/evaluation/runtime.py`，通过 `InstrumentedModelProvider` 装饰现有 FakeModel，不改变 WorkflowRuntime 的执行语义。实际离线演练已经完成：创建 Run、执行 FakeModel、进入人工审核、拒绝一个场景、局部返修、重新审核，再将最终 Runtime context 适配到 O7-L2 Scorer。

新增指标和 Receipt：

- `ModelCallMetric`：操作、输入/输出/总 Token、模型调用耗时、成功/失败和成本估算；
- `RuntimeEvaluationMetrics`：Provider 版本、Run 耗时、Attempt 数、重试数、失败 Attempt 数、审核场景数、拒绝场景数和人工修改率；
- `RuntimeEvaluationReceipt`：组合 O7-L2 `RegressionReceipt` 与 Runtime 指标，可 JSON round-trip；
- Runtime Evidence/Scene ID 适配：按原文范围和文本将 Run-scoped ID 映射到 Golden Case ID，不复制或改变持久化 Evidence。

O7-L3 明确不做：真实 Provider、真实 tokenizer、供应商账单、数据库指标持久化、分布式指标后端和长期 Baseline。默认 FakeModel 的成本口径为 `no_charge`；只有调用方显式提供单价才产生 `configured_estimate`。

### 10.6 O7-L4 已完成：Provider usage、成本校准、延迟分位数和质量 Baseline

- `ProviderUsageMetadata` 保留 Provider 报告的输入、输出和缓存 Token，并在缺少 usage 时明确回退估算；
- `EvaluationCostPolicy` 将分项单价、货币、定价版本和来源写入指标，`calibrate_cost()` 输出稳定校准报告；
- Runtime Receipt 输出模型调用延迟 p50/p95/p99 及样本摘要；
- `QualityBaselineStore` 在本地 JSON Ledger 中保存去重的 Golden Case 质量观察，并对当前结果给出回归结论；
- O7-L4 的 5 项门禁和 O7-L1～L3 回归门禁通过，评测数据、报告和导出路径继续受脱敏与 secret scanning 约束。

O7-L4 的本地/隔离 Contract 已完成。服务器和真实 Provider 条件满足后仍需单独进行真实网络 E2E、账单校准、长期采样、多进程写入和质量告警验收；这些不应被本地 Contract 代替。

## 11. R8 更多工作流和管理台产品化

### 11.0 O8-L1 已完成：本地管理台和交付闭环

O8-L1 只完善第一条 `script-to-storyboard` 工作流的本地操作面，不新增工作流和生产部署。已交付：

- `OPC Studio` 项目首页和项目只读汇总；
- 剧本 Preview/Confirm 和 Run 启动；
- Run Timeline、Review、Evidence、Artifact、Error Inbox 展示；
- 待审核场景的 Approve/Reject，拒绝场景的 Retry Scene；
- 已完成 Run 的 JSON/CSV/HTML HTTP 导出；
- O8-L1 管理台和导出 Contract 门禁。

O8-L1 不包含 Evidence 编辑器级高亮、Attempt/Review Diff、批量审核、人物/场景/道具表、第二业务工作流、生产前端部署或跨主机安全运维。下一步为 O8-L2 设计和门禁。

### 11.0.1 O8-L2 已完成：Evidence、Diff、批量审核和交付资料包

O8-L2 仍只面向本地 `script-to-storyboard`，不改变 Runtime 状态机和数据库模型。已交付：

- `GET /api/v1/runs/{run_id}/source`，返回受控原文、Scene、Evidence range 和高亮投影；
- Attempt input snapshot 与输出 Artifact 的结构化 JSON Diff；
- 按 Scene 聚合的 Review 历史、Artifact lineage 和修订 Diff；
- Run 内 pending Review 的批量 Approve/Reject，逐项返回并保留独立审计事件；
- 完成 Run 的内存 ZIP 交付资料包，含 source、script version、scenes、storyboard、evidence、reviews、attempts、events、Storyboard CSV/HTML 和哈希 Manifest；
- 管理台 Evidence 高亮、Diff 控件、批量审核和资料包下载；
- CLI `export package` 和 O8-L2 专项门禁。

O8-L2 不包含多人会签、跨 Run 事务、生产对象存储、脱敏导出治理、分页/流式大文件、人物/场景/道具资料表和第二业务工作流。这些能力必须在 O8-L3 或生产专项中分别定义 Contract，不得由 O8-L2 的本地实现代替。

### 11.0.2 O8-L3 已完成并冻结：只读创作资料投影

O8-L3 已完成 L3-1～L3-4：从已完成 Run 的 Scene、Fact、Shot 和最终 Storyboard 生成稳定的人物、场景、地点、道具和镜头视图，通过 `GET /api/v1/runs/{run_id}/materials` 暴露给具备 O6 `project.read` 权限的同 Workspace 用户，并在 OPC Studio 中支持只读浏览和 Scene 筛选。三场景脱敏人工演示、重复读取、Evidence/Artifact 来源、只读计数和跨 Workspace 404 已形成 C7 Receipt。

规划明确：不新增 Workflow、Runtime 状态、持久化人物表、模型调用或 O8-L2 导出字段。完整来源、Schema、错误、权限、幂等、Evidence、自动门禁和人工演示记录见 [o8-l3-contract-and-gates.md](o8-l3-contract-and-gates.md) 与 [o8-l3-freeze.md](o8-l3-freeze.md)。L3-1 已通过 `3 passed`，L3-2 已通过 `3 passed`，L3-3 已通过 `1 passed`，L3-4/C7 已通过 `1 passed`；O8-L3 已冻结为本地只读 Contract。

### 11.1 对应能力矩阵

O8-L2 已补齐并冻结：

- Evidence 原文高亮；
- Attempt/Review Diff；
- Run 内批量审核；
- 带 Manifest hash 的本地 ZIP 交付资料包。

O8-L3 或生产专项再补齐：

- character-sheet；
- production-plan；
- Workflow 发布；
- WorkflowVersion 迁移；
- 多人审核和审批策略。

### 11.2 主要实现

新工作流必须分别定义：

- 输入 Schema；
- 输出 Schema；
- Evidence Contract；
- 步骤图；
- Review Gate；
- Recovery 规则；
- Provider/Tool 依赖；
- API、CLI 和导出；
- 独立 Gate Tests。

O8-L2 已交付的管理台能力：

- Evidence 原文高亮；
- Attempt Diff；
- Review 批量操作；
- 交付资料包下载。

O8-L3/生产专项候选：

- Artifact lineage 图；
- 运行比较；
- 规则和模型版本筛选；
- 成本、质量和延迟看板；
- 多人会签和审批策略。

### 11.3 实现后新增功能

- 同一平台可以处理多种短剧生产任务；
- 用户可以从人物表继续生成镜头表和制作计划；
- 不同工作流版本可并行运行；
- 审核员可以比较修订前后差异；
- 运营人员可以按项目、模型、规则和结果质量分析运行；
- 新业务不需要重新开发状态机和恢复系统。

### 11.4 测试和验收

- 每个工作流独立 E2E；
- 工作流版本迁移测试；
- 跨工作流 Artifact lineage 测试；
- 多人审核和权限测试；
- 管理台关键操作 smoke；
- 批量运行和导出测试。

### 11.5 完成门槛

- 新工作流不修改核心 Runtime；
- 所有工作流共享错误、审核、恢复和审计语义；
- 每个工作流都有独立验收报告；
- 管理台不依赖聊天交互才能完成核心操作。

## 12. 每一步完成后的功能增量

| 步骤 | 用户直接获得的新增功能 | 平台新增基础能力 |
| --- | --- | --- |
| R0 | 能查看每项能力是否真正完成 | Contract Registry、状态可追踪 |
| R1 | 查看证据级别、置信度、规则结果和来源链 | 通用 Context/Evidence 层 |
| R2 | 生成前预览、修改和确认剧本拆分 | Parser Strategy、Preview/Confirm、规则版本 |
| R3 | 外部调用超时后可确认，不会盲目重复生成 | nonce/session、stale callback、reconciliation |
| R4 | 本地和远程 CLI 行为一致，可自动判断是否重试 | 统一 Error Envelope、退出码、分页和幂等 |
| R5 | 多 Worker、云存储、断点恢复和运行指标 | lease、心跳、S3、PostgreSQL、OTel |
| R6 | 多用户、多 Workspace 和权限控制 | Auth、RBAC、Secret Manager、审计主体 |
| R7 | 真实模型质量可比较，成本和效果可量化 | Golden dataset、评测、降级和回滚 |
| R8 | 人物表、制作计划、多版本工作流和可视化 Diff | Workflow 发布、版本迁移、产品化管理台 |

## 13. 推荐交付节奏

### 第一个交付批次：R0 + R1

结果：从“当前单条工作流有 Evidence”升级为“平台有通用、版本化、可解释的 Context Contract”。

### 第二个交付批次：R2

结果：从“输入文本直接进入流程”升级为“用户可以预览、修订、确认和回滚剧本拆解”。

### 第三个交付批次：R3 + R4

结果：从“本地可靠运行”升级为“外部调用可确认，API 和 CLI 可被自动化系统稳定使用”。

### 第四个交付批次：R5 + R6

结果：从“个人单机作品库”升级为“可供多人和长期运行的受控平台”。

### 第五个交付批次：R7

结果：从“模型能返回结构化结果”升级为“模型质量、成本、延迟和回归风险可量化”。

### 第六个交付批次：R8

结果：从“一个工作流的 Runtime”升级为“可承载多条业务工作流的平台产品”。

## 14. 阶段门禁模板

每个步骤结束时必须提交以下证据：

~~~text
阶段名称：
能力矩阵条目：
新增代码：
新增 API/CLI：
新增数据表或迁移：
新增测试：
新增演示命令：
失败和恢复场景：
安全检查：
性能或成本证据：
延期事项：
下一阶段入口条件：
~~~

只有当代码、测试、演示和文档四类证据同时存在，才可以把该步骤标记为已完成。

## 15. 最终完成标准

能力矩阵完整实现后，平台应能够：

1. 接收一个带版本的 WorkflowDefinition；
2. 创建可幂等的 Run；
3. 按步骤执行并持久化每个 Attempt；
4. 为每个结果保存 Artifact 和 Evidence；
5. 在人工审核节点暂停；
6. 只修订被拒绝的对象；
7. 在进程、Worker、模型或网络故障后安全恢复；
8. 对未知外部结果进行确认而非盲目重试；
9. 通过本地或远程 API/CLI 操作；
10. 支持多用户权限和多 Workspace 隔离；
11. 记录模型、工具、成本、质量和审计信息；
12. 在不修改核心 Runtime 的情况下增加新工作流。

在这些条件全部满足之前，项目应继续使用“企业级 Runtime 基础版”或“可运行的模块化单体 v1”表述，而不宣称已经完成生产级企业平台。
