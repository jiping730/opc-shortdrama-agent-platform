# 能力吸收矩阵与完善路线

本文档基于当前仓库代码、最新测试门禁和已完成演示整理，用来回答三个问题：

1. 五类参考能力的哪些通用能力已经被本项目重新实现；
2. 哪些能力只有接口或离线 Contract，不能宣称为生产能力；
3. 下一步应该按什么顺序继续完善。

本文档中的“吸收”指提炼设计思想、行为契约并用本项目自己的代码重写，不指复制参考项目源码、Prompt、业务数据、账号或内部配置。

## 状态定义

| 状态 | 含义 |
| --- | --- |
| A 已实现 | 当前仓库有代码，并有单元测试、集成测试、门禁测试或可运行演示证据 |
| B 已抽象 | 已有接口、Adapter 或离线 Contract，但缺少真实外部环境、并发或生产级验证 |
| C 待实现 | 当前只有设计结论、扩展点或延期说明，不能作为已支持能力对外承诺 |

## 一、五类参考能力的能力吸收矩阵

### 1. Agent Workflow

| 能力 | 本项目实现 | 代码与测试证据 | 状态 | 尚未覆盖 |
| --- | --- | --- | --- | --- |
| Workflow/Skill 分层 | `WorkflowAdapter` 将业务编排和持久化 Runtime 分离 | `agent_platform/workflows/base.py`、`legacy.py`、`tests/gates/test_stage1_gate.py` | A | 尚未达到原项目全部业务 Skill 的功能覆盖 |
| 生命周期委托 | 支持 `register`、`validate`、`start`、`resume`、`execute_step`、`recover` | `WorkflowAdapter` Contract、Adapter fail-fast 测试 | A | 旧 Workflow 的真实实现需要由部署方注入，仓库不携带参考源码 |
| 稳定 ID 和幂等生成 | `stable_id`、输入哈希、Attempt/ExternalCall 幂等唯一约束、Artifact hash | `agent_platform/domain.py`、`db.py`、`repository.py`、O1/O5 门禁 | A | PostgreSQL 生产长期并发、压力和耐久性测试仍延期 |
| ReviewGate | ReviewTask 持久化、场景级拒绝、局部修订、通过场景复用、Reviewer RBAC、Review Diff 和 Run 内批量审核 | `runtime.py`、`script_to_storyboard.py`、`security.py`、`diffing.py`、O6/O8-L2 门禁 | A | 多人会签和复杂审批策略尚未实现 |
| Tool Bridge 思想 | ToolDefinition、输入/输出 Schema、超时/重试/幂等元数据、结构化错误和 Workspace 调用授权 | `agent_platform/tools.py`、`security.py`、O6 门禁 | A（本地 Contract） | 工具会话/nonce、字段级脱敏和生产级工具策略仍待完善；Provider 回执已由 O4 覆盖 |
| 注入式模型 | `ModelProvider`、FakeModel、官方 Anthropic SDK Adapter、ProviderCallMetadata | `agent_platform/providers.py`、`tests/gates/test_o4_contract_gate.py`、阶段 7 Contract 测试 | A（离线 Contract） | 真实模型端到端、Token/成本统计、限流和生产提示词版本管理尚未完成 |

### 2. Context

| 能力 | 本项目实现 | 代码与测试证据 | 状态 | 尚未覆盖 |
| --- | --- | --- | --- | --- |
| 证据优先 | 新 Evidence 强制绑定 ScriptVersion，校验 source range、source text、hash，并被事实/分镜引用 | `schemas.py`、`repository.py`、`script_to_storyboard.py`、O1 门禁 | A | 历史 NULL Evidence 只读兼容；尚未形成更通用的跨业务 Evidence 规则包 |
| 数据契约 | Pydantic Schema、ScriptVersion/Scene 持久化、字段 schema_version 和 WorkflowRegistry | `agent_platform/schemas.py`、`db.py`、`workflows/base.py`、`tests/gates/test_o1_contract_gate.py` | A | 兼容性矩阵、迁移策略和正式 Contract 发布流程仍待完善 |
| 原文索引 | 确定性场景切分，稳定逻辑 scene ID，ScriptVersion/Scene 持久化、source offset 和管理台 Evidence 高亮 | `agent_platform/script_processing/parser.py`、`db.py`、`api.py`、`dashboard.py`、O2/O8-L2 门禁 | A（最小版） | 行级 SourceIndex、复杂剧本格式和通用 Context Contract 尚未覆盖 |
| 事件与可追溯写回 | RunEvent sequence/schema/correlation/actor、事务写锁/冲突重试、Artifact lineage、Attempt、ExternalCall receipt 和 reconciliation 可查询 | `repository.py`、`db.py`、`exporter.py`、`tests/gates/test_o4_contract_gate.py` | A（SQLite/离线） | PostgreSQL 生产并发压测、跨服务 trace 和长期归档策略尚未完成 |
| 规则和证据覆盖 | 校验事实/分镜 Evidence 存在性及场景覆盖率 | `script_to_storyboard.py`、阶段 4 门禁 | A | 复杂业务规则、规则解释和规则配置化尚未完成 |
| 专有上下文 | 未引入参考项目中的组织、云资源、身份和业务数据 | `docs/reference-analysis.md`、阶段 0 门禁 | A | 如未来需要，只能以脱敏、独立 Contract 和独立 Adapter 重新设计 |

### 3. Main

| 能力 | 本项目实现 | 代码与测试证据 | 状态 | 尚未覆盖 |
| --- | --- | --- | --- | --- |
| 剧本拆解 | 先按确定性规则拆分场景，再生成事实和分镜 | `workflows/script_to_storyboard.py` | A | 目前是可控最小实现，不等于完整剧本解析引擎 |
| 结构化校验 | Pydantic `extra=forbid`、字段约束、Evidence 覆盖和全场景覆盖校验 | `schemas.py`、阶段 4 门禁 | A | 尚未覆盖更多剧本格式、版本迁移和兼容输入 |
| Checkpoint | 每个安全边界保存上下文、下一步和 Artifact 引用 | `runtime.py`、`repository.py`、阶段 3/O5 门禁 | A | 生产长期 Worker lease、心跳、可见性超时运维和跨主机接管仍延期 |
| 进程恢复 | `recover()` 将遗留运行状态恢复到可继续执行的边界 | `runtime.py`、`tests/unit/test_runtime.py` | A | 外部调用未知结果仍需要人工确认或 provider reconciliation |
| 局部重试 | 只对 rejected scene 创建新 Attempt，其他场景复用旧结果 | `runtime.py`、阶段 3/4 门禁 | A | 更复杂的步骤依赖图、批量场景重试和冲突合并尚未实现 |
| Preview/Confirm | ImportPreview 持久化、确定性 Parser、场景边界修改、Confirm、ScriptVersion 比较和回滚 | `script_processing/`、`db.py`、`api.py`、`cli.py`、O2 门禁 | A（SQLite/离线最小版） | 多格式 Parser、行级诊断、通用 Context Contract 和生产并发仍未完成 |
| 数据库事务 | SQLAlchemy、SQLite、PostgreSQL URL、Alembic 初始迁移 | `db.py`、`migrations/`、阶段 2/6 验收 | A | 索引、备份、在线迁移、数据保留和并发压测尚未完成 |

### 4. CLI

| 能力 | 本项目实现 | 代码与测试证据 | 状态 | 尚未覆盖 |
| --- | --- | --- | --- | --- |
| 命令分层 | Run、Review、Workflow、Export 四组命令 | `agent_platform/cli.py`、阶段 5 门禁 | A | 尚未覆盖更丰富的项目/资产/批处理管理命令 |
| 稳定 JSON 输出 | `--json` 输出 Run、Review 和导出结果 | `cli.py`、阶段 5 门禁 | A | 错误响应尚未统一为完整的 code/retryable/details envelope |
| 错误分类 | Runtime 使用结构化 ErrorCode，CLI 返回失败状态和错误文本 | `domain.py`、`cli.py` | B | 需要把错误码、退出码、可重试性和结果未知统一公开给脚本客户端 |
| 幂等与重复提交 | Runtime 根据输入和成功结果复用既有 Run | `runtime.py`、阶段 3 门禁 | A | CLI 尚未提供显式幂等键、请求追踪和远程服务配置 |
| 导出 | JSON、CSV、HTML 和带 manifest/hash 的 ZIP 资料包；Storyboard CSV/HTML；CLI/API/管理台入口 | `exporter.py`、`api.py`、`cli.py`、O8-L1/O8-L2 门禁 | A | 尚未提供脱敏策略、分页导出、增量导出、大文件流式导出和对象存储归档 |
| 服务端边界 | 当前 CLI 直接操作本地 Control Plane 和数据库 | `cli.py`、`config.py` | B | 未来远程 CLI 需要认证、TLS、版本协商和服务端错误映射 |

### 5. Eval / 治理

| 能力 | 本项目实现 | 代码与测试证据 | 状态 | 尚未覆盖 |
| --- | --- | --- | --- | --- |
| Schema/规则门禁 | O7 Golden Dataset、结构化 Scorer、Evidence coverage/recall、场景完整率、Fact coverage 和阶段 Receipt | `evaluation/datasets.py`、`evaluation/scorer.py`、`tests/gates/test_o7_l1_contract_gate.py`、`test_o7_l2_scorer_gate.py` | A（本地 Contract） | 更多业务工作流、风险分级和生产质量告警尚未完成 |
| 成功/失败样本 | FakeModel 有确定性成功、非法输出、超时、模型错误和 unknown；O7 有脱敏 Golden Case 和回归 Receipt | `providers.py`、`examples/evaluation/`、`evaluation/scorer.py`、O7 门禁 | A（本地 Contract） | 真实 Provider 样本、失败归因目录和长期生产采样尚未完成 |
| 评测回执 | O7-L1～L3 Receipt、Provider usage/成本/延迟指标和本地质量 Baseline | `evaluation/runtime.py`、`evaluation/calibration.py`、`evaluation/baseline.py`、`tests/gates/test_o7_l4_provider_quality_gate.py` | A（本地/隔离 Contract） | 账单系统、远程指标库、并发写入、质量告警和生产 SLO 尚未完成 |
| 风险分级 | 当前错误分类和 Review Gate 可以阻断不安全状态 | `domain.py`、`runtime.py` | B | 尚未建立低/中/高风险发布策略和人工抽检闭环 |
| 权限和候选写入 | O6 Workspace/RBAC、审计主体和本地写入授权已实现；Eval 独立权限仍未拆出 | `security.py`、`api.py`、`cli.py`、O6 门禁 | B | 需要将评测候选与生产写入、人工授权明确隔离 |

## 二、平台当前完整度

| 平台层 | 已有能力 | 当前真实边界 |
| --- | --- | --- |
| Control Plane | REST API、CLI、管理台、Review、Error Inbox、导出、O6-L 本地 RBAC 和资源授权、O8-L3 只读 Materials 资料页 | 默认同步、本地单体；Materials 编辑、生产级 IdP、远程 CLI 和多租户治理尚未完成 |
| Workflow Runtime | 11 步 storyboard 流程、状态机、Attempt、Checkpoint、恢复和局部重试；O5-L 有 Lease/Fencing/Outbox Contract | 生产长期并发、跨主机 Worker 运维和压力/耐久性验证尚未完成 |
| Execution Plane | FakeModel、Anthropic SDK Contract、ProviderCallMetadata、ExternalCall reconciliation、带 Workspace 授权的 ToolRegistry、SQLite LocalWorker | 默认离线；真实模型、工具生产策略和外部调用尚未做生产 E2E |
| Data Plane | SQLite 默认、PostgreSQL 配置、Alembic、Local/S3 ArtifactStore、O5 隔离演练配置 | PostgreSQL/MinIO、备份恢复已有一次隔离真实演练证据；断网重试、对象一致性修复、保留策略和长期运维延期 |
| Observability | RunEvent、Attempt、ExternalCall、时间线、Prometheus text backend、阈值告警和可选 OTel boundary | Prometheus/Alertmanager/OTel Collector 已有一次隔离真实演练证据；长期日志归档、生产通知和 SLO 管理延期 |
| Workflow Extension | `script-to-shotlist` 复用同一 Runtime | 更多工作流、统一 Contract Registry 和版本迁移待实现 |
| Security | O6-L 本地 Bearer Token、Workspace/RBAC、Secret、审计和 API/CLI/Artifact/Tool/Workflow 授权 | O6-P 的外部 IdP、TLS/CSRF、云 KMS/Vault、脱敏导出和长期安全运维延期 |
| Eval / Governance | Golden Dataset、离线 Scorer、Evidence/场景/Fact 指标、Provider usage、成本校准、延迟分位数、本地质量 Baseline 和 Runtime Receipt | 真实 Provider 网络 E2E、账单系统、远程指标库、风险分级、质量告警和质量看板待实现 |

因此，当前项目可以称为“可运行的模块化单体 v1”和“企业级 Runtime 基础版”，不能称为已经完成生产级企业平台。

## 三、完善方向和验收标准

### P0 建立自己的能力基线

目标是把“参考项目观察”转换成可执行的本项目 Contract：

- 为 Script、Scene、Evidence、Fact、Shot、Review 和 Artifact 建立版本化 Schema；
- 为每个能力维护本矩阵中的代码入口、测试入口和演示命令；
- 对每个 B 状态项明确负责人、依赖、风险和完成门槛；
- 任何 A 状态都必须有代码和自动化测试，不能只依赖文档描述。

验收结果应能回答：给定一项能力，能否在 5 分钟内找到实现、测试和运行证据。

### P1 完成五类参考能力的通用能力吸收

#### Context 方向

建立自己的 `context_contracts` 层，包含：

- 可复用的 SourceIndex、EvidenceRange、EvidenceCoverage；
- 规则结果、规则版本和失败原因；
- Schema 版本兼容和迁移；
- 事实、场景、分镜之间的 lineage 查询。

验收：构造跨 Run、缺 Evidence、越界 offset、Schema 版本不兼容等测试，所有错误都能定位到具体规则和来源。

#### Main 方向

O2 已将当前最小 `_split_script` 抽离为独立的 Script Processing 最小模块；后续只补齐明确延期能力：

- Parser Strategy：后续支持多种剧本格式；
- Import Preview：已完成场景预览和 Confirm；
- Validation Report：已完成结构化范围、重叠和原文校验问题；
- Revision/Confirm：已完成场景边界修改、版本比较和回滚；
- 解析规则版本化：当前保存 parser_version，完整回放/兼容迁移后置。

验收：同一剧本在相同规则版本下得到稳定 scene ID；修改一个场景不会改变无关场景的 ID 和 Artifact。

#### Agent Workflow 方向

把当前 ToolRegistry 和 ExternalCall Contract 完善为可靠的外部调用边界：

- 调用 nonce、session 和 correlation ID；
- 超时、重复回执、stale callback 的处理；
- provider reconciliation 和人工确认；
- 请求/响应脱敏和调用级审计；
- 工具权限、版本和兼容性检查。

验收：模拟“请求已发出但响应丢失”“旧回执晚到”“同一幂等键重复回调”，系统不得产生重复成功结果。

#### CLI 方向

统一所有控制面输出：

- `code`、`message`、`retryable`、`details`、`correlation_id`；
- 稳定退出码；
- 本地模式和远程 API 模式使用同一命令语义；
- 默认脱敏，显式参数才能显示调试详情；
- 支持幂等键和结果未知查询。

验收：脚本客户端只根据 JSON 和退出码就能区分成功、可重试失败、不可重试失败和结果未知。

#### Eval / 治理方向

把脱敏评测资料转化为平台可执行的质量门禁：

- Eval Case、成功样本和失败样本；
- Schema、Rule、Evidence、Continuity 和 Human Sampling Scorer；
- Runner、Scorer、Baseline 和 Receipt 版本；
- 评测候选与生产写入权限隔离；
- 失败必须归因到输入、规则、模型、工具、权限或 Scorer。

验收：模型、Prompt、Parser 或 Schema 变更都能在固定脱敏样本上复现、比较和回滚。

### P2 生产可靠性和安全（O5-P/O6-P 剩余项）

O5-L/O6-L 的本地 Contract 已完成；以下剩余能力完成后，才适合把平台交给多人或长期运行：

- PostgreSQL 多 Worker 长期运行、跨主机接管、压力/耐久性测试、长期 Outbox 发布和日志归档；
- 外部队列 Adapter、优雅排空和生产故障恢复；
- 外部 IdP、TLS/CSRF、云 KMS/Vault、分布式限流、脱敏导出和数据保留；
- S3/MinIO 断网重试、对象一致性修复和长期端到端运维；
- OpenTelemetry 生产导出可靠性、告警通知和 SLO 管理。

验收：杀掉 Worker、断开模型连接、重复提交请求或切换实例后，不能重复产生成功 Artifact，也不能丢失人工审核状态。

### P3 真实模型和质量评测

真实模型接入不应只验证“能返回 JSON”，还应验证质量和成本：

- Prompt/Model/Schema 版本关联；
- 固定剧本评测集和回归基线；
- Evidence 引用准确率、场景覆盖率和结构化错误率；
- Token、耗时、成本、重试率和人工修改率；
- 模型降级、限流和超时策略。

验收：每次模型或 Prompt 变更都能比较质量指标，并能回滚到上一版本。

### P4 产品化和更多工作流

当前 O8-L3 已完成并冻结为“只读创作资料投影”：Materials 纯投影、只读 API、O6 `project.read` 授权、OPC Studio 资料页、Scene 筛选和 C7 脱敏演示 Receipt 均有代码与门禁证据。独立边界和冻结证据见 [o8-l3-contract-and-gates.md](o8-l3-contract-and-gates.md) 与 [o8-l3-freeze.md](o8-l3-freeze.md)。资料编辑、独立资产持久化、Materials 导出和第二条 Workflow 仍属于后续 Contract。

最后再扩展业务范围：

- 管理台增加 Evidence 高亮、Attempt Diff、审核 Diff 和错误收件箱操作；
- 增加 `script-to-character-sheet`；
- 增加 `storyboard-to-production-plan`；
- 建立 Workflow Definition/Version 的注册和发布流程；
- 为每条工作流分别建立输入、输出、证据、审核和恢复门禁。

## 四、推荐实施顺序

```text
P0 能力基线
  → P1 Context / Main / Agent / CLI 通用能力吸收
  → P2 生产可靠性与安全
  → P3 真实模型评测
  → P4 更多工作流和管理台产品化
```

在 P2 完成前，项目适合作为个人作品库、离线演示和架构验证平台；在 P2 和 P3 完成后，才适合对外描述为可控的生产级 Agent Workflow Platform。
