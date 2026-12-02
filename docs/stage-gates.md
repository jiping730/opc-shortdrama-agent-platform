# 分阶段开发门禁记录

本文件是本项目的交付门禁。任何阶段只有在其交付物、自动化测试和人工验收命令全部通过后，才允许开始下一阶段；“有接口/骨架”不等于“已支持”。

当前 OPC 产品采用 O0～O8 顺序。下面的“历史 Runtime v1 门禁”只证明旧 Runtime 基线，不代表 OPC 产品阶段已经完成。

## 当前 OPC 门禁规则

| 阶段 | 范围 | 进入条件 | 状态 |
|---|---|---|---|
| O0 | 脱敏、许可证、公开发布边界 | 脱敏扫描、License、文档口径和独立安装检查 | 当前公开发布基线已通过；后续提交仍需重新扫描 |
| O1 | Contract/Evidence 最小版 | ScriptVersion、Scene、Evidence 原文校验、版本字段、事件序列、Registry 测试 | 离线 Contract 通过；生产并发验证延期 |
| O2 | Script Preview/Confirm | O1 通过；预览、人工确认、版本比较和回滚测试 | 离线 Contract 通过；PostgreSQL/生产并发延期 |
| O3 | `script-to-storyboard` MVP | O2 冻结；审核、局部返修、恢复、导出和管理台闭环 | SQLite/离线 MVP 门禁通过；生产并发、真实 Provider、完整管理台延期 |
| O4 | Provider/ExternalCall 离线 Contract | ExternalCall、回执对账和未知结果处理 | SQLite/离线 Contract 通过并冻结；真实外网 E2E、生产 Worker、Error Envelope 和工具权限延期 |
| O5 | PostgreSQL/Worker/存储/观测 | 本地 O5-L 验收；生产 O5-P 作为延期扩展 | O5-L 已通过并冻结；O5-P 需服务器，延期 |
| O6 | Auth/RBAC/安全 | 本地 O6-L 安全验收；生产 O6-P 作为延期扩展 | O6-L 已通过并冻结；O6-P 延期 |
| O7 | Eval/质量/成本 | Golden Dataset、Scorer、Baseline、Receipt 和回归验收 | O7-L1～O7-L4 本地/隔离验收通过并冻结；真实网络 Provider、供应商账单和生产长期基线延期 |
| O8 | 管理台和更多工作流 | 产品化管理台、Workflow 发布和扩展工作流验收 | O8-L1～O8-L3 本地管理台、交付闭环和只读 Materials 投影已通过；更多工作流和生产前端延期 |

不得以 O3～O8 的目标文档替代实现证据；每一阶段完成后才更新状态并允许进入下一阶段。

## 历史 Runtime v1 门禁

| 阶段 | 必须通过的证据 | 状态 |
|---|---|---|
| 0 只读盘点与架构决策 | `docs/reference-analysis.md`、`docs/architecture-decisions.md`、只读边界测试、依赖边界扫描 | 历史基线已通过 |
| 1 Workflow Adapter 与 Runtime 接口 | Adapter contract tests、已有 workflow 接入/隔离测试、Fake provider contract | 已通过（2026-10-28） |
| 2 领域模型、数据库、迁移、事件 | SQLite transaction tests、migration smoke test、PostgreSQL integration evidence | 已通过（2026-10-28） |
| 3 Checkpoint、恢复、幂等、局部重试、Error Inbox | process interruption/restart test、unknown safety test、idempotency and retry matrix | 已通过（2026-10-28） |
| 4 script-to-storyboard | 每个业务步骤的 schema/evidence/review tests 和 offline e2e | 已通过（2026-10-28） |
| 5 API、CLI、管理台 | REST contract、CLI contract、export contract、UI smoke | 已通过（2026-10-28） |
| 6 FakeModel、测试、Docker、CI、文档 | clean environment tests、Docker startup、CI checks、secret scan | 已通过（2026-10-28） |
| 7 可选扩展 | real provider/queue/object storage/additional workflow 各自独立验收 | 历史离线 Contract 已通过；生产能力延期 |

## 阶段 0 当前验收（历史基线）

验收对象：五类脱敏参考能力、个人 RAG 项目边界、目标仓库当前代码。

已形成的证据：

- [reference-analysis.md](reference-analysis.md)：包含参考模块、可复用思想、重写/隔离内容和明确不引入内容四张表。
- [architecture-decisions.md](architecture-decisions.md)：记录 workflow 复用边界、Runtime 解耦、非 RAG 核心和模块化单体决策。
- `tests/gates/test_stage0_gate.py`：自动检查阶段 0 文档存在、平台代码不引用参考绝对路径/个人 RAG 项目/禁止技术路线。
- 参考目录只读访问；本项目 Git 工作区为独立仓库。

阶段 0 通过标准：

```bash
py -3.9 -m pytest tests/gates/test_stage0_gate.py -q --basetemp=.pytest-tmp
```

只有该命令通过后，才进入阶段 1。此前已有的业务实现不自动视为后续阶段已通过。

阶段 0 的历史结果只作为 Runtime 基线记录。当前公开发布还必须通过 O0 的最新脱敏和许可证检查。

## O0 当前验收

- `LICENSE` 明确独立实现代码的授权边界；
- `tests/gates/test_stage0_gate.py` 不再硬编码受保护仓名或机器路径；
- 参考能力统一使用 Ref-A～Ref-E、Ref-P；
- README、能力矩阵和路线文档明确区分 Runtime v1 与 OPC 目标态；本次 O0 自动测试已通过。

验收命令：

```text
py -3.9 -m pytest tests/gates/test_stage0_gate.py -q
```

仅在本次命令和人工复核均通过后，才允许公开发布；O3 可以在 O2 门禁和文档冻结后开始，但不能因此宣称公开发布门禁已关闭。

## O1 当前验收

已形成的证据：

- `agent_platform/db.py`：ScriptVersion、Scene 和版本字段；Attempt、Artifact、ExternalCall、RunEvent 的唯一/序列约束；
- `agent_platform/repository.py`：脚本版本、场景、Evidence 原文切片、hash 冲突和追加事件写入；
- `agent_platform/workflows/base.py`：版本化 WorkflowRegistry；
- `tests/gates/test_o1_contract_gate.py`：11 项 O1 Contract/Evidence 门禁；
- `migrations/versions/0002_o1_contract.py`、`0003_script_schema_version.py`、`0004_o1_reliability.py`：O1 增量迁移。

本次验收命令及结果：

```text
py -3.9 -m ruff check .                         All checks passed
py -3.9 -m ruff format --check .               60 files already formatted (O1 historical snapshot)
py -3.9 -m pytest -q
69 passed, 1 skipped
git diff --check                                通过
```

唯一跳过项是未配置 `STAGE2_POSTGRES_URL` 的 PostgreSQL 专项测试。O1 新 Evidence 已强制要求 `script_version_id`；历史 NULL Evidence 只能作为迁移后的只读 legacy 数据处理。生产多进程并发、真实 Provider 和公开发布仍未通过各自门禁。

## O2 当前验收

已形成的证据：

- `agent_platform/script_processing/parser.py`：`ParserStrategy` 与确定性 Parser；同一输入生成稳定 `scene_id` 和精确原文范围。
- `agent_platform/script_processing/validation.py`：结构化 `ValidationReport`，拒绝空场景、越界范围、原文不匹配和场景重叠。
- `agent_platform/script_processing/preview.py`：持久化 ImportPreview、场景边界修改、Confirm、ScriptVersion 比较和新版本回滚。
- `agent_platform/runtime.py`：正式 `create_run()` 只接受 `confirmed` ScriptVersion；Run 固定自己的 ScriptVersion 和已确认场景。旧文本入口仅保留为显式命名的 `create_legacy_run()` 迁移辅助方法。
- `agent_platform/api.py`、`agent_platform/cli.py`：Preview/Confirm、场景修改、版本查看/比较/回滚和版本化 Run 创建入口。
- `migrations/versions/0005_script_import_preview.py`：ImportPreview 持久化迁移。
- `tests/gates/test_o2_contract_gate.py`：7 项 O2 Contract 门禁，覆盖 Preview 无 Run、稳定 ID、边界修改、确认、draft 拒绝、版本比较/回滚、API 和 CLI。

O2 验收命令及结果：

```text
py -3.9 -m pytest tests/gates/test_o2_contract_gate.py -q
7 passed

py -3.9 -m ruff check agent_platform migrations
All checks passed

py -3.9 -m ruff format --check .
66 files already formatted (current O2 snapshot)

py -3.9 -m compileall -q agent_platform migrations
通过

O2 验收时的 Alembic head
0005_script_import_preview
```

O2 只证明 SQLite/离线 Contract 和单进程边界；PostgreSQL 并发、生产 Worker、真实 Provider、权限和公开发布仍然延期，不能据此标记整体企业级生产完成。O3 已在 O2 冻结基础上完成 SQLite/离线 MVP 门禁，但不代表生产级 OPC 平台完成。

## O3 当前验收与结果

O2 已冻结为最小可交付 Contract。O3 只实现 `script-to-storyboard` MVP，不启动人物表、场景表、制作计划或真实媒体生成工作流。

进入 O3 前已确认：

- 正式 Run 只能消费 `confirmed` ScriptVersion；
- Preview、Confirm、场景边界修改、版本比较和回滚有离线门禁；
- O2 API/CLI 和实际路径已写入 README、设计文档和本门禁文档；
- O2 全量回归保持通过；
- PostgreSQL 并发、真实 Provider、Worker lease、Auth/RBAC 和 Eval 不属于 O3 阻塞项，但必须继续列为延期能力。

O3 完成条件：

- 使用脱敏剧本完成 Preview → Confirm → Run → Review → 场景返修 → Recovery → Export 闭环；
- 通过场景复用已有 Artifact，拒绝场景只产生目标场景的新 Attempt；
- 每个 Shot 具备 Evidence，Schema/基础连续性规则失败可定位；
- 通过已有 REST API/CLI 查询步骤、Attempt、Evidence、Review、Error Inbox 和导出结果；
- 现有轻量管理页只做 smoke 验证，不新增完整管理台功能；
- `script-to-storyboard` 独立 API/CLI/E2E 门禁通过。

O3 已形成的实现证据：

- `agent_platform/workflows/script_to_storyboard.py`：11 步工作流、结构化输出校验、Evidence 版本归属和基础连续性校验；
- `agent_platform/runtime.py`：场景级拒绝返修、通过场景结果复用、Checkpoint 恢复，以及审核节点中断后的闸门保持；
- `agent_platform/exporter.py`：只有 `completed` Run 才能导出 JSON/CSV/HTML；
- `tests/gates/test_o3_contract_gate.py`：6 项 O3 Contract 门禁，覆盖正式 Confirm→Run→Review→Export、场景返修、恢复、输入边界、跨版本 Evidence 和导出边界；
- `tests/gates/test_stage5_gate.py`：REST、CLI、管理页 smoke 和三种导出格式 Contract；
- `tests/e2e/test_demo_flow.py`：脱敏示例端到端导出。

O3 验收命令及结果：

```text
py -3.9 -m pytest tests/gates/test_o3_contract_gate.py -q
6 passed

py -3.9 -m pytest -q
75 passed, 1 skipped

py -3.9 -m ruff check agent_platform tests/gates/test_o3_contract_gate.py
All checks passed

py -3.9 -m ruff format --check agent_platform tests/gates/test_o3_contract_gate.py
26 files already formatted
```

全量测试中唯一跳过项是未设置 `STAGE2_POSTGRES_URL` 的 PostgreSQL 专项测试；O3 的 SQLite/离线门禁不覆盖生产级并发、真实 Provider、Worker lease、Auth/RBAC、质量评测和完整管理台。

## O4 当前验收与结果（已冻结）

O4 将 O3 的 `unknown` 外部调用边界提升为可人工对账的离线 Contract。默认仍为 FakeModel；Anthropic 只通过官方 SDK 注入式 Adapter 进行离线 Contract 验证，不在门禁中发起真实网络请求。O4 到此冻结，不把离线 Contract 等同于真实 Provider 生产闭环。

已形成的实现证据：

- `agent_platform/db.py`、`migrations/versions/0006_external_call_reconciliation.py`：ExternalCall 持久化 provider request ID、session、nonce、generation 和 correlation ID；
- `agent_platform/providers.py`：FakeModel 和官方 Anthropic SDK Adapter 暴露 ProviderCallMetadata；网络/超时异常进入可识别的 timeout 路径；
- `agent_platform/repository.py`：ExternalCall receipt fence、迟到/冲突回执拒绝、重复回执幂等、`reconciling` 中间状态；
- `agent_platform/runtime.py`：成功结果对账提交、失败/放弃后的显式重试入口、unknown 不自动重放，以及本地提交失败时保留 `reconciling`；
- `agent_platform/api.py`、`agent_platform/cli.py`：ExternalCall 查询和人工 reconcile 入口；
- `tests/gates/test_o4_contract_gate.py`：6 项 O4 Contract 门禁，覆盖 metadata、stale callback、duplicate receipt、成功/失败/放弃对账、Anthropic timeout、局部提交失败和 API/CLI。

O4 验收命令及结果：

```text
py -3.9 -m pytest tests/gates/test_o4_contract_gate.py -q
6 passed

py -3.9 -m pytest -q
81 passed, 1 skipped

py -3.9 -m ruff check .
All checks passed

py -3.9 -m ruff format --check .
通过
```

全量测试中的跳过项是未配置隔离 PostgreSQL、MinIO 真实服务环境的专项测试，其中包括历史 PostgreSQL 专项和 O5 真实服务专项。O4 尚不宣称真实云端 Provider E2E、生产级多 Worker lease、工具权限/字段脱敏、预算计费或完整 Error Envelope 已完成；这些分别进入 O5、O6、O7 或后续 Control Plane 阶段。真实 Provider E2E 如需验收，应作为隔离环境的后续专项，不进入默认离线门禁。

## O5 当前冻结状态（O5-L 已通过，O5-P 延期）

O5 已拆分为两个层次：O5-L 是当前本地环境的可交付验收，O5-P 是未来服务器环境的生产就绪验收。O5-L 已通过并冻结，可以进入 O6；O5-P 不作为 O6 前置条件，也不代表当前平台已经达到生产级。2026-12-01 的隔离基础设施演练和后续接管证据见 [o5-real-drill-report.md](o5-real-drill-report.md)。

O5 子门禁：

| 子门禁 | 验收范围 | 状态 |
| --- | --- | --- |
| O5-A | SQLite/数据库队列 Contract、Lease/Fencing、Outbox、ArtifactStore | 已通过离线门禁 |
| O5-B | 隔离 PostgreSQL 并发、迁移和事务 | 已通过一次真实演练 |
| O5-C | MinIO 工件、备份恢复和内容校验 | 已通过一次真实演练 |
| O5-D | Prometheus、Alertmanager、OTel Collector 基础观测 | 已通过一次真实演练 |
| O5-E（O5-L） | 本地多 Worker 被杀接管、旧 Worker fencing、Outbox 重启幂等和失败保留 | 已通过 SQLite 与一次隔离 PostgreSQL 进程级证据 |
| O5-P | 生产长期多 Worker、长期 Outbox、日志归档、外部通知和跨主机故障运维 | 延期，需服务器和长期运行环境 |

已形成的阶段内证据：

- `agent_platform/queue.py`：Queue lease、heartbeat、visibility timeout、fencing token、retry backoff、dead-letter，以及 SQLite/数据库队列的跨实例接管边界；
- `agent_platform/db.py`、`agent_platform/repository.py`、`migrations/versions/0007_o5_outbox.py`、`0008_o5_task_leases.py`：RunEvent 与 OutboxEvent 的同事务写入、Task lease 字段、Outbox 查询和发布标记；
- `agent_platform/artifact_storage.py`：本地/S3-compatible ArtifactStore 的读取、内容校验和内容地址不可变保护；
- `agent_platform/config.py`、`agent_platform/observability.py`：PostgreSQL 连接池参数、Prometheus text backend、阈值告警去重和可选 OTel tracer boundary；
- `docker-compose.o5.yml`、`deploy/o5/`：隔离 PostgreSQL、MinIO、Prometheus、Alertmanager 和 OTel Collector 拓扑；
- `scripts/o5-*.ps1`、`docs/o5-operations.md`：烟测、备份恢复和证据收集入口；
- `tests/gates/test_o5_contract_gate.py`：10 项 O5 离线 Contract 测试；`tests/integration/test_o5_*.py`：显式配置后运行的真实服务门禁。

O5-L 已形成的结论：

- 本地 PostgreSQL/SQLite 的进程级接管、fencing 写回和 Outbox 重启语义已有证据；
- 当前只承诺本地/隔离环境的 Artifact、指标、告警和 OTel 基础边界。

O5-P 延期项：

- PostgreSQL 多 Worker 长期运行、跨主机故障接管、死信运维流程和压力/耐久性演练；
- S3/MinIO 断网重试、对象一致性修复和保留策略；
- Outbox 长期发布、外部通知接收器、日志归档和生产 SLO 管理。

O5 当前验证命令及结果：

```text
py -3.9 -m pytest tests/gates/test_o5_contract_gate.py -q
10 passed

py -3.9 -m pytest tests/gates/test_o5_worker_outbox_gate.py -q
3 passed

py -3.9 -m pytest -q
104 passed, 5 skipped

py -3.9 -m ruff check .
All checks passed

py -3.9 -m ruff format --check .
83 files already formatted

py -3.9 -m compileall -q agent_platform migrations
通过
```

当前跳过项是未配置 `STAGE2_POSTGRES_URL` 的历史 PostgreSQL 专项，以及当前清理 Docker 演练镜像后未配置 `POSTGRES_TEST_DATABASE_URL`/`S3_TEST_ENDPOINT_URL` 的 O5 真实服务专项。跳过项不构成新的真实演练证据；历史真实演练结果以 [o5-real-drill-report.md](o5-real-drill-report.md) 为准。

真实演练入口：

```text
docker compose -f docker-compose.o5.yml -p shortdrama-o5 up -d
.\scripts\o5-smoke.ps1 -ComposeProject shortdrama-o5
.\scripts\o5-backup.ps1 -ComposeProject shortdrama-o5
```

若镜像不存在，必须先检查 C 盘空间，再显式执行 `docker compose ... build`；不得把 `--build` 放入默认验收命令。历史真实演练已经通过，但演练结束后镜像被清理，当前机器不能把历史结果当作立即可重现状态；详见 `docs/o5-operations.md` 和 `docs/o5-real-drill-report.md`。

O5-L 的 SQLite/隔离 PostgreSQL 进程接管和 Outbox 重启证据已通过，因此允许进入 O6。O5-P 的生产长期能力仍延期，不能把进入 O6 解读为生产级平台验收完成。

## O6 当前冻结状态（O6-L 已通过，O6-P 延期）

O6 已拆分为两个层次：O6-L 是当前本地环境的安全可交付验收，O6-P 是未来生产环境的安全就绪验收。O6-L 已通过并冻结；O6-P 不阻塞后续本地阶段。默认 `AUTH_ENABLED=false` 只为保持既有离线 CLI 兼容；开启后 API 使用 Bearer API Token、Workspace 成员和 RBAC 校验。

已形成的实现证据：

- `agent_platform/security.py`：User、WorkspaceMember、Role、Permission、API Token、Secret Manager 和 tamper-evident Audit Event；
- `agent_platform/db.py`、`migrations/versions/0009_o6_identity_security.py`：身份、成员、角色权限、Token、Secret 和审计链持久化；
- `agent_platform/api.py`：Bearer 鉴权、跨 Workspace 资源隔离、权限拒绝统一响应、Bootstrap、成员、Secret、审计查询、Artifact 读取、Workflow publish、请求大小和本地速率限制；
- `agent_platform/cli.py`、`agent_platform/tools.py`：CLI Token 权限透传、导出/审核/运行授权和 ToolRegistry 调用授权；
- `tests/gates/test_o6_contract_gate.py`：跨 Workspace、越权不泄露、Token 撤销、Secret 轮换、审计篡改、API/CLI、Artifact、Tool 和 Workflow publish 门禁。

O6 当前门禁结果：

```text
py -3.9 -m pytest tests/gates/test_o6_contract_gate.py -q
10 passed

py -3.9 -m pytest -q
104 passed, 5 skipped

py -3.9 -m ruff check .
All checks passed
```

O6-P 延期项：

- TLS 终止、浏览器 Cookie 场景下的 CSRF 防护和外部 IdP/OIDC；
- 云 KMS/Vault 等生产 Secret Manager、脱敏导出、分布式限流和安全运维演练；
- 多主机身份生命周期、长期密钥轮换和生产安全审计归档。

O6-L 通过后允许进入 O7；进入后续阶段不代表 O6-P 生产安全验收完成。当前导出器只提供授权范围内的完整导出，脱敏导出尚未作为已支持能力对外承诺。O5-P 的生产长期 Worker/Outbox 能力仍按延期口径执行。

## O7-L1 当前验收（离线评测数据 Contract 已通过）

O7-L1 只建立可审计、可复现且不含敏感数据的评测样本 Contract，不实现质量 Scorer、Baseline、成本计量或真实模型回归。该边界适配当前只有本地服务、公开 Git 发布门禁仍延期的环境；不会因为建立样本格式而虚报真实模型质量。

已形成的实现证据：

- `agent_platform/evaluation/datasets.py`：`EvalCase`、`EvaluationDataset`、`EvalScene`、`EvalEvidence`、`EvalFact`、`EvalShotRules`、版本元数据、稳定 Case ID、确定性 fingerprint 和可序列化 `EvaluationReceipt`；
- `examples/evaluation/golden_cases.json`：脱敏、虚构的 `script-to-storyboard` Golden Case，包含期望场景、事实、Evidence 和 Shot 规则；
- `tests/gates/test_o7_l1_contract_gate.py`：12 项门禁，覆盖合法加载、必需 metadata、来源类型、稳定 fingerprint、未知字段、绝对路径/secret-like 内容和 JSON round-trip；
- 不新增数据库迁移、API、CLI 或外部服务依赖；样本加载是纯本地 JSON 校验。

O7-L1 验收结果：

```text
py -3.9 -m pytest tests/gates/test_o7_l1_contract_gate.py -q --basetemp=.pytest-tmp-o7-l1
12 passed

py -3.9 -m pytest -q --basetemp=.pytest-tmp-o7-all
116 passed, 5 skipped

py -3.9 -m ruff check .
All checks passed

py -3.9 -m ruff format --check .
87 files already formatted
```

5 个跳过项是未配置 `STAGE2_POSTGRES_URL`、`POSTGRES_TEST_DATABASE_URL` 或 `S3_TEST_*` 的既有真实服务专项；O7-L1 本身不依赖这些服务。

O7-L1 已通过，随后进入 O7-L2。O7-L2 的结果见下节；真实模型评测仍需显式配置和隔离环境，不进入默认离线门禁。

## O7-L2 当前验收（离线 Scorer、覆盖率和回归 Receipt 已通过）

O7-L2 在 O7-L1 的 Golden Dataset 上实现确定性的离线 Scorer，不调用 ModelProvider、不访问网络、不写数据库。它只对候选 Shot/Fact 做结构化质量判断和回归决策，不能被解读为真实模型质量或生产成本评估。

已形成的实现证据：

- `agent_platform/evaluation/scorer.py`：`score_case()`、`EvaluationScore`、`EvaluationScoreIssue`、`SceneScore`、`ScoreThresholds`、`RegressionReceipt` 和 `build_regression_receipt()`；
- `agent_platform/evaluation/__init__.py`：公开评测 Contract 与 Scorer 入口；
- `tests/gates/test_o7_l2_scorer_gate.py`：8 项门禁，覆盖完整候选、Evidence 错误、Schema/规则错误、Fingerprint、版本隔离、回归通过/失败、Receipt 序列化和未知字段拒绝；
- 不新增数据库迁移、API、CLI 或外部服务依赖。

指标定义固定为：

- `evidence_coverage`：有至少一个合法、同场景 Golden Evidence 的有效 Shot 数 / 候选 Shot 总数；
- `expected_evidence_recall`：被有效 Shot 引用的不同 Golden Evidence 数 / Golden Evidence 总数；
- `scene_completeness`：达到 `minimum_shots_per_scene` 的场景数 / Golden 场景总数；
- `fact_coverage`：场景、类型、规范化事实值和 Evidence 集合均匹配的 Golden Fact 数 / Golden Fact 总数；
- `quality_score`：`0.2 × structure_valid + 0.3 × evidence_coverage + 0.3 × scene_completeness + 0.2 × fact_coverage`；
- 回归 Receipt：按显式阈值判断质量、Evidence、场景、事实和非法项，并与 Baseline 的质量分计算确定性 delta。

O7-L2 完成门槛：

- 完整离线候选能得到 `1.0` Evidence coverage、`1.0` 场景完整率和通过 Receipt；
- 非法 Schema、未知 Evidence、跨场景 Evidence、缺失场景和不允许 Shot 类型都变成结构化 issue；
- Baseline 缺失时记录 `baseline_not_available`，不伪造回归结论；
- 有 Baseline 且质量下降超过阈值时 Receipt 为 `failed`；
- score 和 Receipt 可 JSON round-trip，重复输入生成相同 candidate fingerprint 和 receipt_id。

O7-L2 已通过后，下一步才是 O7-L3：FakeModel/Runtime 结果适配、成本/延迟/重试指标和真实 Provider 的显式隔离评测。当前仍不得宣称已经完成真实模型质量、成本、降级或生产基线能力。

## O7-L3 当前验收（FakeModel/Runtime 结果与本地指标已通过）

O7-L3 将 O7-L2 Scorer 接入实际的 FakeModel 和 WorkflowRuntime 结果。它只在本地读取已持久化 Run 和审核记录，不新增数据库表、不改变 Runtime 状态机、不调用真实 Provider。

已形成的实现证据：

- `agent_platform/evaluation/runtime.py`：`InstrumentedModelProvider`、`EvaluationCostPolicy`、`RuntimeEvaluationMetrics`、`RuntimeEvaluationReceipt` 和 `evaluate_runtime_run()`；
- `examples/evaluation/fake_runtime_case.json`：与现有 FakeModel/Runtime 契约匹配的脱敏虚构样例；
- `tests/gates/test_o7_l3_runtime_metrics_gate.py`：3 项门禁，覆盖实际 Runtime 审核/局部返修、指标采集、确定性 token/cost 统计、失败 Provider 调用和 Receipt round-trip；
- `agent_platform/evaluation/__init__.py`：公开 L3 评测入口。

指标口径：

- Token：按 UTF-8 字节数 / 4 的确定性估算，字段标记为 `deterministic_char_estimate_v1`，不是远程模型 tokenizer 的真实用量；
- 耗时：Instrumented Provider 的墙钟模型调用耗时，以及 Run `created_at` 到 `updated_at` 的本地耗时；
- 成本：按显式 `EvaluationCostPolicy` 单价估算；默认 FakeModel 为 `no_charge`，配置单价后才标记 `configured_estimate`，不代表供应商账单；
- 重试：按持久化 Attempt 的 `attempt_no > 1` 计数，保留失败/unknown Attempt 计数；
- 人工修改率：被拒绝的去重场景数 / 已决定审核的去重场景数，拒绝后局部返修仍保留原审核证据。

O7-L3 验收结果：

```text
py -3.9 -m pytest tests/gates/test_o7_l3_runtime_metrics_gate.py -q --basetemp=.pytest-tmp-o7-l3
3 passed

py -3.9 -m pytest -q --basetemp=.pytest-tmp-o7-all
127 passed, 5 skipped

py -3.9 -m ruff check .
All checks passed

py -3.9 -m ruff format --check .
91 files already formatted
```

O7-L3 已通过后进入 O7-L4。O7-L4 仍是本地/隔离 Contract，不要求真实网络 Provider 或服务器；它把官方 Anthropic Adapter 的 usage 读取、成本校准、延迟分位数和长期质量 Baseline 做成可复现边界，但不把注入式 SDK 响应或配置单价写成供应商账单证据。

## O7-L4 当前验收（Provider usage、成本校准、延迟分位数和质量 Baseline 已通过）

O7-L4 在不改变 Runtime 状态机、不新增数据库迁移/API/CLI、不启动 Docker 的前提下，补齐模型评测的可观测 Contract。真实 Provider 仍通过显式配置和官方 SDK Adapter 接入；默认 FakeModel 和默认测试继续离线运行。本阶段门禁使用注入式 Anthropic SDK 响应，不访问网络、不使用真实 API Key。

已形成的实现证据：

- `agent_platform/providers.py`：`ProviderUsageMetadata` 和 `ProviderCallMetadata.usage`；官方 Anthropic Adapter 读取 `input_tokens`、`output_tokens`、`cache_read_input_tokens` 和 `cache_creation_input_tokens`；
- `agent_platform/evaluation/runtime.py`：Provider usage 优先、无 usage 时确定性估算回退、缓存 Token、定价版本/来源、成本口径和延迟分位数接入 Runtime Receipt；
- `agent_platform/evaluation/calibration.py`：`CostObservation`、`CostCalibrationReport`、`calibrate_cost()` 和线性插值 `p50/p95/p99`；
- `agent_platform/evaluation/baseline.py`：本地 JSON `QualityBaselineStore`、去重观察、质量均值/最小值/最大值/p50/p95、版本集合和回归比较；
- `tests/gates/test_o7_l4_provider_quality_gate.py`：5 项门禁，覆盖 Provider usage、估算回退、成本校准、延迟分位数和长期 Baseline；
- `docs/o7-provider-quality.md`：指标定义、使用方式、校准输入和本地边界说明。

O7-L4 指标口径：

- Provider usage：成功响应中的供应商回报优先，`token_source=provider_reported`；响应没有 usage 时标记为 `deterministic_char_estimate_v1`，不可伪装成真实 Token；
- 成本：按输入、输出和缓存 Token 分项单价计算 `configured_estimate`；`calibrate_cost()` 只比较调用方提供的估算与账单/夹具观察，不自动连接账单系统；
- 延迟：对已采集模型调用墙钟耗时做确定性线性插值，输出样本数、最小值、均值、p50、p95、p99 和最大值；空样本返回零值摘要；
- 质量 Baseline：按 dataset/case/fingerprint 持久化不可覆盖的历史观察，重复 Receipt 去重；当前只提供本地 JSON 文件，不宣称多进程生产指标库；
- 生产边界：真实网络 Provider E2E、真实账单 API、跨主机长期采集、质量告警和生产 SLO 仍延期到具备服务器和隔离凭据后单独验收。

O7-L4 完成门槛：

- Anthropic usage 可由注入式 SDK 响应进入 ModelCallMetric 和 RuntimeEvaluationMetrics；
- 无 usage 的响应明确回退到估算，并保留 token source；
- 成本校准能输出稳定校准 ID、偏差、相对误差和倍率；
- 延迟 p50/p95/p99 对固定样本产生确定性结果；
- 质量 Baseline 可保存、去重、汇总并对当前结果给出回归结论；
- 通过定向门禁、O7-L1～L3 回归、全量测试、Ruff 和 compileall；
- 文档明确“本地/隔离 Contract ≠ 真实 Provider 生产验收”。

O7-L4 验收结果：

```text
py -3.9 -m pytest tests/gates/test_o7_l4_provider_quality_gate.py -q --basetemp=.pytest-tmp-o7-l4
5 passed

py -3.9 -m pytest tests/gates/test_o7_l1_contract_gate.py tests/gates/test_o7_l2_scorer_gate.py tests/gates/test_o7_l3_runtime_metrics_gate.py -q --basetemp=.pytest-tmp-o7-regression
23 passed

py -3.9 -m pytest -q --basetemp=.pytest-tmp-o7-all
132 passed, 5 skipped

py -3.9 -m ruff check .
All checks passed

py -3.9 -m ruff format --check .
95 files already formatted

py -3.9 -m compileall -q agent_platform tests
passed
```

5 个跳过项仍是未配置隔离 PostgreSQL、MinIO 真实服务环境的既有专项；它们不影响 O7-L4 的本地/隔离 Contract，但也不能被解释为真实基础设施已再次验收。

O7-L4 已通过并冻结，冻结记录见 [o7-l4-freeze.md](o7-l4-freeze.md)。允许进入 O8-L1 本地产品化，或在未来服务器条件满足后另行进行真实 Provider/账单/长期质量专项；不允许将本地 Contract 标记为生产级模型质量验收。

## O8-L1 当前验收（本地管理台和交付闭环已通过）

O8-L1 只把已有 `script-to-storyboard` Runtime 做成可操作的本地工作台，不新增工作流、不改变状态机、不接入真实 Provider。页面以项目、剧本、Run、Review、Evidence、Artifact、Error Inbox 和导出为主，不以聊天交互为入口。

已形成的实现证据：

- `agent_platform/dashboard.py`：独立的本地 `OPC Studio` 页面，包含项目首页、剧本 Preview/Confirm、Run Timeline、Run Detail、Review、Evidence、Artifact、Error Inbox 和 Export 操作；
- `agent_platform/repository.py`：项目只读查询和项目列表；
- `agent_platform/api.py`：`/api/v1/projects`、`/api/v1/projects/{project_id}` 和 `/api/v1/runs/{run_id}/export/{format}`；
- `agent_platform/exporter.py`：JSON/CSV/HTML 渲染函数复用同一导出校验；
- `tests/gates/test_o8_l1_management_gate.py`：管理台表面、项目首页、Preview/Confirm、Run、Review 完成和三种 HTTP 导出门禁；
- `docs/o8-l1-management.md`：启动命令、用户路径和范围边界。

O8-L1 门禁结果：

```text
O8-L1 专项：2 passed
O3/O5 回归 + O8-L1：10 passed
全量离线：134 passed, 5 skipped
Ruff / format / compileall：通过
```

O8-L1 的限制：Evidence 编辑器级高亮、Attempt/Review Diff、批量审核、人物/场景/道具表、第二业务工作流、生产前端部署和跨主机安全运维不属于本阶段。下一步只能进入 O8-L2 设计和门禁，或等待服务器条件满足后验收 O5-P/O6-P；不应借此宣称完整 OPC 产品已经完成。

## O8-L2 当前验收（Evidence、Diff、批量审核和交付资料包已通过）

O8-L2 继续使用本地 `script-to-storyboard`，只补齐管理台和交付层能力，不新增 Runtime 状态、不接真实 Provider、不要求服务器。

已形成的实现证据：

- `agent_platform/api.py`：`/source`、`/attempt-diff`、`/review-diff`、`/reviews/batch` 和 `/delivery-package`；
- `agent_platform/diffing.py`：无第三方依赖的确定性结构化 JSON Diff；
- `agent_platform/exporter.py`：带文件哈希 Manifest 的内存 ZIP 资料包、Storyboard CSV/HTML；
- `agent_platform/dashboard.py`：Evidence 原文高亮、批量审核按钮、Attempt/Review Diff 查询和资料包下载；
- `agent_platform/cli.py`：`export package`；
- `tests/gates/test_o8_l2_productization_gate.py`：Source、Diff、批量审核错误边界和资料包哈希清单门禁；
- `docs/o8-l2-productization.md`：API、管理台路径、交付清单和本地验收命令。
- `docs/o8-l2-freeze.md`：同一脱敏演示 Run 的人工控制面演示、Review/Attempt 结果、ZIP hash 核对和冻结边界。

O8-L2 门禁结果：

```text
O8-L2 专项：4 passed
O8-L1 + O8-L2：6 passed
Ruff / format / compileall：通过
```

O8-L2 人工演示已完成并冻结：`run_8e80e32fdf737724` 最终为 `completed`；2 个 Evidence 均有高亮；3 个 Review 为 `approved → rejected → approved`；12 个 Attempt、42 个 RunEvent；Attempt Diff 可用、Review Diff 返回 2 个场景；交付 ZIP 为 10,121 bytes，Manifest 的 10 个文件 hash 全部匹配，ZIP SHA-256 为 `69eb4c3e9b91c37074a3961777926e64993c52f5b88651baa3ba9733679385b1`。

O8-L2 的限制：批量审核仍是同一 Run 内的本地同步操作，不提供多人会签、复杂审批策略或跨 Run 事务；资料包仍依赖本地 Artifact 内容和同步导出，不提供生产对象存储、脱敏策略、分页/流式大文件导出或长期归档；更多工作流、人物/场景/道具表、生产前端和 O5-P/O6-P 仍延期。下一阶段只能在冻结基础上为 O8-L3 或生产专项单独写 Contract 和门禁，不能继续向 O8-L2 追加范围。

## O8-L3 当前冻结状态（L3-1～L3-4 已通过）

O8-L3 不直接进入第二条 Workflow。L3-1 已实现“只读创作资料投影”纯函数模块，L3-2 已将它接入 `GET /api/v1/runs/{run_id}/materials`，L3-3 已在 OPC Studio 中增加只读 Materials 资料页和 Scene 筛选，L3-4 已完成三场景脱敏人工演示和 C7 Receipt。O8-L3 当前冻结为本地只读投影。

规划文档为 [o8-l3-contract-and-gates.md](o8-l3-contract-and-gates.md)，其中已明确：

- 只接受 `completed` Run，所有结果必须回溯到当前 ScriptVersion 和 Evidence；
- 只新增 `GET /api/v1/runs/{run_id}/materials`，不新增写操作、不改 Runtime、不建独立人物表；
- 采用确定性 ID、排序和 `projection_hash`，重复读取不得写数据库或产生事件；
- C0～C7 独立门禁覆盖范围、Schema、Evidence/lineage、Run 状态、只读幂等、权限脱敏、管理台和人工演示；
- `agent_platform/materials.py`：无数据库、无 Provider、无 Runtime 写入的纯函数投影模块；
- `agent_platform/api.py`：只读 source adapter 和 GET API；不新增数据库表、写操作或 O8-L2 ZIP 字段；
- `tests/gates/test_o8_l3_materials_contract_gate.py`：调用生产投影模块验证 C0～C2，当前结果为 `3 passed`；
- `tests/gates/test_o8_l3_materials_api_gate.py`：验证 C3～C5，当前结果为 `3 passed`；
- `tests/gates/test_o8_l3_materials_ui_gate.py`：验证 C6，当前结果为 `1 passed`；
- `tests/gates/test_o8_l3_c7_receipt_gate.py`：验证三场景脱敏流程、单场景返修、Materials 幂等、Scene 筛选、只读计数和同/跨 Workspace 授权，当前结果为 `1 passed`；
- `scripts/o8-l3-c7-demo.py` 和 [o8-l3-c7-receipt.json](o8-l3-c7-receipt.json)：保存可复跑 Demo 和脱敏 JSON Receipt；完整演示记录见 [o8-l3-freeze.md](o8-l3-freeze.md)。

O8-L3 定向门禁结果为 `8 passed`（C0～C2: 3、C3～C5: 3、C6: 1、C7: 1）。该结果仅证明本地 SQLite/FakeModel Contract；真实 Provider、生产前端、多人协作、长期运行和 O5-P/O6-P 仍延期。冻结后如需资料编辑、独立资产持久化、导出字段或第二条 Workflow，必须另立 Contract 和阶段门禁。

### O8-L4 当前进度（`script-to-character-sheet`）

O8-L4 已完成 L4-0 Contract 和 L4-1 纯 Schema/projector。当前两组离线门禁均已通过：

```text
py -3.9 -m pytest tests/gates/test_o8_l4_character_sheet_contract_gate.py -q
3 passed
py -3.9 -m pytest tests/gates/test_o8_l4_character_sheet_projector_gate.py -q
3 passed
```

L4-1 只新增 `agent_platform.character_sheet` 纯模块：Evidence offset、Artifact lineage、NFKC 角色去重、稳定 `character_id`、确定性排序和 `character-sheet.v1` Pydantic Schema。L4-2 已将其接入共享 `WorkflowRuntime`，不新增 Character 表或第二套状态机。L4-2 C3～C5 门禁为 `4 passed`，全量离线回归为 `156 passed, 5 skipped`。当前仍未实现独立 API、CLI、管理台、真实 Provider 或人工 Receipt，这些属于 L4-3～L4-4。

L4-2 门禁命令：

```text
py -3.9 -m pytest tests/gates/test_o8_l4_runtime_gate.py -q
4 passed
```

边界见 [o8-l4-character-sheet-contract-and-gates.md](o8-l4-character-sheet-contract-and-gates.md)。下一步只有在 L4-2 独立提交及远程 CI 通过后，才可进入 L4-3 API、CLI 和管理台入口。

## 阶段 1 当前验收

已形成的证据：

- `agent_platform/workflows/base.py`：明确 `register`、`validate`、`start`、`resume`、`execute_step`、`recover` 六项 Adapter contract，并在 Runtime 初始化时 fail fast 校验。
- `agent_platform/workflows/legacy.py`：通过注入式 `LegacyWorkflowAdapter` 委托已有 workflow 的业务方法和生命周期，不导入参考仓库源码；Runtime 继续持有 Attempt、Checkpoint、事务和事件。
- `tests/gates/test_stage1_gate.py`：验证契约完整性、注入式 workflow 的持久化执行、`start/resume/recover` 生命周期委托和不完整 Adapter 拒绝。
- `tests/unit`、`tests/integration`、`tests/e2e`：既有基线回归通过。

阶段 1 验收命令及结果：

```text
py -3.9 -m pytest tests/gates/test_stage1_gate.py -q --basetemp=.pytest-tmp
4 passed

py -3.9 -m pytest -q --basetemp=.pytest-tmp-stage1-all
19 passed
```

阶段 1 已通过，现允许进入阶段 2。阶段 2 的数据库扩展和迁移验收仍未开始，不能以本阶段结果代替。

## 阶段 2 当前验收

已形成的证据：

- `agent_platform/db.py`：15 个核心领域表通过 SQLAlchemy 统一建模，包含 Run、Task、StepExecution、Attempt、Checkpoint、Artifact、Evidence、ReviewTask、ToolCall、ExternalCall 和 RunEvent 等持久化边界。
- `migrations/versions/0001_initial.py`：Alembic 初始 revision；SQLite 空库 upgrade smoke test 通过且重复 upgrade 幂等。
- `tests/gates/test_stage2_gate.py`：验证 SQLite 表/列契约、事务回滚、结构化事件顺序、Alembic upgrade 和 PostgreSQL schema/事务。
- `Dockerfile`、`docker-compose.yml`：镜像包含 Alembic 配置/迁移目录，PostgreSQL 测试端口仅绑定本机回环地址。

阶段 2 验收命令及结果：

```text
py -3.9 -m pytest tests/gates/test_stage2_gate.py -q --basetemp=.pytest-tmp-stage2-postgres
5 passed

py -3.9 -c "... command.upgrade(c, 'head') ..."
postgres alembic upgrade head: ok
```

PostgreSQL 证据使用隔离的 `stage2gate` compose project 和新 volume，未修改原有数据库卷；验证后该临时 project 会停止。阶段 2 已通过，现允许进入阶段 3。阶段 3 的恢复、幂等、局部重试和 Error Inbox 仍需单独门禁。

## 阶段 3 当前验收

已形成的证据：

- `agent_platform/runtime.py`：每个成功安全边界保存 Checkpoint；重启后可从最新快照恢复；成功 Attempt 保留且不重复执行；超时外部调用落为 `unknown`；unknown 在 reconciliation 前禁止 retry；场景 retry 只调整目标 revision；取消终态可重复调用；非法 step 转换写入事件。
- `agent_platform/repository.py`、`agent_platform/api.py`：Error Inbox 聚合 failed/needs_recovery Run、unknown ExternalCall 和 pending ReviewTask，保持只读投影，不自动重试。
- `agent_platform/workflows/script_to_storyboard.py`：Evidence ID 在同一 Run 内稳定，同时避免相同脚本跨 Run 的全局主键冲突；选择性修订先 revise、再 validate，再重新打开审核闸门。
- `tests/gates/test_stage3_gate.py`：覆盖进程中断恢复、成功步骤不重复、局部场景重试、timeout/unknown 安全、Error Inbox、pause/resume/cancel 和非法转换审计。

阶段 3 验收命令及结果：

```text
py -3.9 -m pytest tests/gates/test_stage3_gate.py -q --basetemp=.pytest-tmp-stage3-gate2
7 passed

py -3.9 -m pytest -q --basetemp=.pytest-tmp-stage3-all2
30 passed, 1 skipped
```

全量测试中的 1 个 skip 是阶段 2 PostgreSQL 测试未设置连接串；阶段 2 已在隔离 PostgreSQL 环境单独取得 `5 passed`，不影响阶段 3 专项门禁。阶段 3 已通过，现允许进入阶段 4；阶段 4 只验证 script-to-storyboard 业务契约和证据覆盖，不把本阶段可靠性测试当作业务验收。

## 阶段 4 当前验收

已形成的证据：

- `agent_platform/workflows/script_to_storyboard.py`、`agent_platform/schemas.py`：11 个声明步骤；确定性 scene/evidence 范围；Fact、Shot、Storyboard 的结构化校验；事实和分镜的 Evidence 覆盖约束；审核后只修订目标 scene。
- `tests/gates/test_stage4_gate.py`：验证步骤顺序、稳定 scene ID、原文 offset、跨 Run Evidence 隔离、Schema 拒绝、无依据事实拒绝、分镜字段契约和 FakeModel 离线全流程。
- 离线流程实际从 `waiting_review` 经审核批准到 `completed`，并产生 JSON/CSV/HTML 导出 Artifact。

阶段 4 验收命令及结果：

```text
py -3.9 -m pytest tests/gates/test_stage4_gate.py -q --basetemp=.pytest-tmp-stage4-gate
5 passed

py -3.9 -m pytest -q --basetemp=.pytest-tmp-stage4-all
35 passed, 1 skipped
```

阶段 4 已通过，现允许进入阶段 5。阶段 5 的 REST、CLI、导出契约和管理台 smoke test 尚未开始；本阶段只证明业务插件，不证明控制面完整。

## 阶段 5 当前验收

已形成的证据：

- `agent_platform/api.py`：版本化 REST 路由覆盖 Run 创建/查询/暂停/恢复/取消/重试、事件、Artifact、Review、审核决策、Workflow 描述和 Error Inbox。
- `agent_platform/cli.py`：`run create/show/list/pause/resume/cancel/retry`、`review list/approve/reject`、`workflow list/describe` 和 `export json/csv/html` 均通过真实 SQLite 控制面调用。
- `agent_platform/exporter.py`：JSON、CSV、HTML 三种导出均写入文件并包含 Run/步骤/审核/审计信息。
- `agent_platform/api.py` 根路由：运行管理台 smoke 页面展示 Run 控制面入口、状态和时间线，不以聊天窗口为首页。
- `tests/gates/test_stage5_gate.py`：验证 OpenAPI 路径契约、API 审核/局部重试闭环、CLI 全部命令族和三种导出。

阶段 5 验收命令及结果：

```text
py -3.9 -m pytest tests/gates/test_stage5_gate.py -q --basetemp=.pytest-tmp-stage5-gate2
2 passed

py -3.9 -m pytest -q --basetemp=.pytest-tmp-stage5-all
37 passed, 1 skipped
```

阶段 5 已通过，现允许进入阶段 6。阶段 6 的 clean environment、FakeModel 全模式、Docker startup、CI 和 secret scan 仍需单独验证。

## 阶段 6 当前验收

已形成的证据：

- `tests/gates/test_stage6_gate.py`：验证 FakeModel 的 `success`、`invalid_output`、`timeout`、`model_error`、`unknown` 五种确定性模式，工程交付文件、文档契约、CI 检查项和高置信度敏感信息/参考路径扫描。
- `Dockerfile`：包含 `alembic.ini` 和 `migrations`，并通过 PostgreSQL extra 安装正式数据库驱动。
- `docker-compose.yml`：PostgreSQL 健康检查、`service_healthy` 启动依赖、本机回环端口绑定和隔离数据卷。
- `agent_platform/runtime.py`：修复 PostgreSQL 外键顺序问题；先写 Run，再写输入 Artifact，最后回填 `input_artifact_id`，SQLite 与 PostgreSQL 行为一致。
- `.github/workflows/ci.yml`：配置 pytest、compileall 和 gitleaks CI 检查；本机未安装 gitleaks，因此不把本地检查冒充为已执行。

阶段 6 验收命令及结果：

```text
py -3.9 -m pytest tests/gates/test_stage6_gate.py -q --basetemp=.pytest-tmp-stage6-gate4
4 passed

py -3.9 -m pytest -q --basetemp=.pytest-tmp-stage6-all2
41 passed, 1 skipped
```

Docker 隔离验收使用 Compose project `stage6gate2`，未删除既有 Docker volume：

```text
docker compose -p stage6gate2 ps
platform: Up; postgres: Up (healthy)

容器内 GET /health: 200
容器内 POST /api/v1/runs: 200, status=waiting_review
PostgreSQL: 该 Run 存在，9 个 artifacts，23 条 run_events，input_artifact_id 已正确回填
```

阶段 6 已通过，现允许进入阶段 7。阶段 7 必须分别证明真实模型边界、队列 Worker、对象存储适配器和第二条工作流；未通过前不能标记整体目标完成。

## 阶段 7 当前验收条件

- 官方 Anthropic SDK：注入式 SDK client 的离线 contract test；有效 JSON、非法 JSON、Pydantic schema 错误均进入结构化错误路径；默认 provider 仍为 FakeModel。
- 队列：SQLite 队列跨实例重开后保留消息；幂等 enqueue 不复制消息；LocalWorker 能执行 deferred Run，并正确 ack/nack。
- 对象存储：Local 和 S3-compatible `put` contract；Runtime 注入 S3 adapter 后数据库仍保存 URI、hash、schema version 和父工件关系；不上传真实业务数据。
- 更多工作流：`script-to-shotlist` 使用同一 Runtime，产生自己的结构化 Artifact、Checkpoint 和 Evidence，不复制状态机。
- 安全边界：阶段 7 测试不需要真实密钥、外网模型请求或云端对象存储；生产级多 worker lease、可见性超时和云端演练继续明确延期。

阶段 7 专项门禁命令：

```text
py -3.9 -m pytest tests/gates/test_stage7_gate.py -q --basetemp=.pytest-tmp-stage7-gate
```

阶段 7 验收结果：

```text
py -3.9 -m pytest tests/gates/test_stage7_gate.py -q --basetemp=.pytest-tmp-stage7-gate2
9 passed

py -3.9 -m pytest -q --basetemp=.pytest-tmp-stage7-all3
50 passed, 1 skipped
```

Docker/PostgreSQL 验收使用隔离 Compose project `stage6gate2`，未删除既有 volume：

```text
容器内 GET /health: 200
script-to-shotlist Run: completed
PostgreSQL: 6 artifacts, 5 checkpoints, 2 evidence
```

阶段 7 已通过，允许将“历史 Runtime v1 离线基线”标记为完成，不代表 OPC O5～O8 已完成。明确延期项仍为生产级多 worker lease/可见性超时、真实云对象存储端到端演练、OpenTelemetry exporter、完整鉴权/多租户、复杂计费、真实媒体生成和更多业务工作流；这些不被当前代码宣称为已支持。
