# OPC Short Drama Agent Platform

[![CI](https://github.com/jiping730/opc-shortdrama-agent-platform/actions/workflows/ci.yml/badge.svg)](https://github.com/jiping730/opc-shortdrama-agent-platform/actions/workflows/ci.yml)

一个面向个人 Git 作品库的、可恢复且可观测的 Agent Workflow Platform。

它解决的不是“如何聊天”，而是如何把一次 Agent 业务执行变成可追踪、可审核、可恢复的工程流程：

```text
Workflow Definition → Run → Step → Attempt → Artifact → Review → Recovery → Audit
```

当前以 `script-to-storyboard` 作为第一条业务工作流，并用 `script-to-shotlist` 验证平台的扩展边界。平台采用模块化单体设计，优先保证领域模型、运行时状态、持久化和验收闭环，再逐步扩展到更多受控工作流。

当前的产品化方向是 OPC 短剧创作平台：以本 Runtime 作为可靠执行内核，先完成 `script-to-storyboard` MVP，再逐步增加独立人物/场景/镜头资料和更多受控工作流。完整开工范围与设计见 [opc-kickoff-plan.md](docs/opc-kickoff-plan.md) 和 [opc-platform-design.md](docs/opc-platform-design.md)；这些文档描述目标方案，不代表所有 OPC 产品能力已经完成。

## 项目状态

当前准确状态（2026-12-02）：

- Runtime v1 已有离线实现和回归基线；
- O0 当前公开发布基线已通过：GitHub Actions 在 Python 3.10/3.12 上完成 Ruff、pytest、compileall 和 gitleaks；参考资产不随仓库分发，依赖许可证边界记录在 [依赖许可证复核](docs/dependency-license-review.md) 中。后续提交必须重新执行同等扫描。
- O1 Contract/Evidence 最小版已通过离线门禁；并发生产验证仍延期；
- O2 Script Processing 最小版已通过离线门禁，包含 Preview/Confirm、场景边界修改、版本比较和回滚；多格式 Parser、Eval、生产 Worker 和真实 Provider 仍未完成，不能按已支持能力使用。
- O3 `script-to-storyboard` MVP 已通过 SQLite/离线门禁，包含审核、场景级返修、Checkpoint 恢复、Evidence/连续性校验和完成后 JSON/CSV/HTML 导出；生产并发、真实 Provider 和完整管理台仍未完成。权限能力已在后续 O6-L 本地 Contract 中补齐。
- O4 Provider/ExternalCall 离线 Contract 已通过并冻结，包含官方 Anthropic SDK Adapter 边界、ExternalCall 回执围栏、迟到/重复回执拒绝、成功结果对账和 unknown 人工恢复；真实外网 E2E、生产 Worker、工具权限、字段脱敏和完整 Error Envelope 仍未完成。
- O5-L（本地验收）已通过并冻结，可以进入 O6；SQLite/数据库队列 Contract、隔离 PostgreSQL 进程接管、MinIO/备份恢复和 Prometheus/Alertmanager/OTel 基础演练已有证据。O5-P（生产就绪验收）因当前没有服务器而延期，包含长期 Worker、长期 Outbox、日志归档和跨主机运维，详见 [O5 真实演练报告](docs/o5-real-drill-report.md)。
- O6-L（本地安全验收）已通过并冻结：Bearer Token、Workspace/RBAC、跨 Workspace 隔离、Secret 轮换、审计哈希链、API/CLI、Artifact、Tool 和 Workflow publish 授权已通过 10 项 Contract 门禁；O6-P 的 TLS/CSRF、外部 IdP、生产 Secret Manager 和脱敏导出延期。
- O7-L1（离线评测数据 Contract）已通过：新增脱敏虚构 Golden Case、期望场景/事实/Evidence/Shot 规则、模型/Prompt/Schema/Parser/Workflow 版本、稳定 Case ID、确定性 fingerprint 和可序列化评测 Receipt。
- O7-L2（离线 Scorer 与回归 Receipt）已通过：支持结构化输出校验、Evidence coverage/recall、场景完整率、Fact coverage、质量分、Baseline delta 和确定性回归 Receipt。
- O7-L3（FakeModel/Runtime 指标闭环）已通过：实际运行结果可接入 Scorer，并采集确定性 Token 估算、模型/Run 耗时、显式单价成本估算、Attempt 重试数和审核人工修改率。
- O7-L4（Provider usage、成本校准、延迟分位数和质量 Baseline）已通过并冻结本地隔离 Contract：官方 Anthropic Adapter 可读取注入式响应 usage，支持估算回退、成本校准报告、p50/p95/p99 和本地 JSON 长期质量 Baseline；未进行真实网络 Provider、供应商账单或生产长期验收，冻结记录见 [O7-L4 冻结记录](docs/o7-l4-freeze.md)。
- O8-L1（本地管理台和交付产品化）已通过：`OPC Studio` 提供项目首页、剧本 Preview/Confirm、Run Timeline、Review、Evidence、Artifact、Error Inbox 和 JSON/CSV/HTML HTTP 导出。
- O8-L2（Evidence、Diff、批量审核和交付资料包）已通过本地门禁并冻结：原文 Evidence 高亮、Attempt/Review Diff、批量审核逐项审计和带哈希 manifest 的 ZIP 资料包均已实现；人工演示证据见 [O8-L2 冻结记录](docs/o8-l2-freeze.md)，更多工作流和生产前端仍延期。
- O8-L3（只读创作资料投影）已通过并冻结：完成 Materials 纯投影、只读 API、O6 `project.read` 授权、OPC Studio 资料页和 Scene 筛选；C0～C7 定向门禁通过（3 passed、3 passed、1 passed、1 passed）。三场景脱敏人工演示和 JSON Receipt 见 [O8-L3 冻结记录](docs/o8-l3-freeze.md) 与 [C7 Receipt](docs/o8-l3-c7-receipt.json)。这只是本地 SQLite/FakeModel Contract，不代表生产验收。
- O8-L4（`script-to-character-sheet`）已通过 L4-0～L4-2 门禁：Contract、纯 Schema/projector 和共享 WorkflowRuntime 接入均已实现；L4-2 C3～C5 为 `4 passed`，全量离线回归为 `156 passed, 5 skipped`。仍未实现独立 API、CLI、管理台、生产审核入口或真实 Provider。边界见 [O8-L4 Contract](docs/o8-l4-character-sheet-contract-and-gates.md)。

Runtime v1 已具备：

- 可持久化的 Workflow Runtime、状态转换和事件审计；
- Checkpoint、进程重启恢复、幂等和局部重试；
- 人工审核暂停、场景级拒绝与修订；
- SQLite 本地模式、PostgreSQL 配置模式和 Alembic 首迁移；
- FakeModel 离线演示、REST API、CLI、O8-L1/O8-L2/O8-L3 本地管理台和 JSON/CSV/HTML/ZIP 资料包导出；
- `WorkflowAdapter`、`ModelProvider`、`ToolRegistry`、Artifact Store 和本地队列扩展点。

`script-to-shotlist` 仅作为 Runtime 扩展边界的离线测试样例，不属于当前 OPC 第一版公开产品范围。

生产级多 Worker 调度、生产级身份体系、多租户、OpenTelemetry 生产导出、真实云对象存储故障闭环和真实媒体生成仍属于后续范围；O5-P/O6-P 继续作为服务器条件满足后的生产就绪阶段，O7-L1～L4 目前是本地/隔离评测闭环，不等同于生产质量验收。

## 核心能力

| 能力 | 当前实现 |
| --- | --- |
| 运行时 | Run、StepExecution、Attempt、Checkpoint、状态转换和恢复 |
| 可靠性 | 输入哈希、幂等键、成功结果复用、局部重试、Attempt 历史保留 |
| 审核 | `waiting_review`、ReviewTask、场景级拒绝和修订 |
| 脚本处理 | Preview/Confirm、confirmed ScriptVersion、场景边界修改和版本回滚 |
| 证据 | 稳定 `scene_id`、原文 offset、Evidence 关联、覆盖校验和 O8-L2 原文高亮 |
| 模型 | 默认 FakeModel；可选官方 Anthropic SDK Adapter |
| 工具 | 统一注册、Schema、超时、重试、幂等和审计边界 |
| 存储 | SQLite / PostgreSQL；本地 Artifact Store；预留 S3/MinIO 接口 |
| 入口 | FastAPI REST API、CLI、O8-L1～O8-L3 `OPC Studio` 本地管理台 |
| 可观测性 | Run/Step/Attempt 时间线、ToolCall、ModelCall、ExternalCall 和 RunEvent |
| 评测治理 | Golden Dataset、离线 Scorer、Evidence/场景指标、Provider usage、成本校准、延迟分位数和本地质量 Baseline |

## 架构

```mermaid
flowchart LR
    Client[REST / CLI / 管理台] --> Control[Control Plane]
    Control --> Runtime[Workflow Runtime]
    Runtime --> Adapter[WorkflowAdapter]
    Adapter --> Storyboard[script-to-storyboard]
    Adapter --> Shotlist[script-to-shotlist 扩展验证]
    Runtime --> Execution[ModelProvider / ToolRegistry / LocalWorker]
    Runtime --> Database[(SQLite / PostgreSQL)]
    Runtime --> Artifacts[Local / S3 Artifact Store]
    Runtime --> Audit[Events / Attempts / ExternalCalls]
```

平台按模块化单体组织，并保留未来拆分边界：

- **Control Plane**：项目、工作流版本、Run、Review、Artifact 查询，以及 REST API、CLI 和管理台。
- **Workflow Runtime**：步骤调度、状态转换、Attempt、Checkpoint、幂等、暂停、恢复和局部重试。
- **Execution Plane**：ModelProvider、ToolRegistry、FakeModel、可选真实模型 Adapter 和 LocalWorker。
- **Data Plane**：SQLAlchemy 领域模型、SQLite/PostgreSQL、Alembic 和 Artifact Store。
- **Observability**：结构化事件、调用记录、时间线和基础运行指标。

## 数据模型

一次运行的主要关系如下：

```text
Workspace / Project
        └── WorkflowDefinition / WorkflowVersion
                └── Run
                    ├── Task / StepExecution
                    │       └── Attempt
                    ├── Checkpoint
                    ├── Artifact ── Evidence
                    ├── ReviewTask
                    ├── ToolCall / ExternalCall
                    └── RunEvent
```

关键设计原则：

- 成功结果和历史 Attempt 不被覆盖；
- 每个安全边界保存 Checkpoint 和工件引用；
- 外部调用超时或连接中断进入 `unknown`，确认前不自动重复；
- 相同工作流版本、步骤、输入哈希和参数不会重复产生成功结果；
- 非法状态转换会抛出领域错误，并写入审计事件。

## 第一条工作流：script-to-storyboard

标准步骤链路为：

```text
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
```

业务约束：

- 场景切分优先采用确定性规则，并生成稳定的 `scene_id`；
- 事实和分镜都必须关联原文 Evidence；
- 模型输出必须经过 Pydantic Schema 校验；
- 审核拒绝某个场景时，只创建该场景的新 Attempt；
- 已通过的场景复用既有 Artifact，不重新生成；
- FakeModel 支持 `success`、`invalid_output`、`timeout`、`model_error` 和 `unknown` 五种确定性模式。

## 快速开始

### 本地运行

项目要求 Python 3.9 或更高版本。Windows PowerShell 可执行：

```powershell
py -3.9 -m venv .venv
\.venv\Scripts\Activate.ps1
py -3.9 -m pip install -e ".[dev]"
py -3.9 -m uvicorn agent_platform.api:app --reload
```

macOS/Linux 将 `py -3.9` 替换为 `python3` 即可。

打开 <http://localhost:8000/> 可进入 O8-L1～O8-L3 `OPC Studio` 本地管理台。页面以项目、剧本 Preview/Confirm、Run 时间线、Attempt、Evidence 高亮、审核 Diff、Materials 只读资料、工件、Error Inbox 和交付资料包为中心，不是聊天首页。

### Docker + PostgreSQL

```bash
docker compose up --build
```

服务地址仍为 <http://localhost:8000/>；PostgreSQL 默认映射到本机 `127.0.0.1:5433`。停止服务：

```bash
docker compose down
```

### 第一个离线 Run

使用默认 FakeModel，不需要 API Key：

```bash
python -m agent_platform.cli workflow list
python -m agent_platform.cli --json script preview \
  --project-id demo \
  --script-file examples/sample_script.txt
# 从上一步 JSON 取得 PREVIEW_ID
python -m agent_platform.cli --json script confirm --preview-id PREVIEW_ID
# 从上一步 JSON 取得 SCRIPT_VERSION_ID
python -m agent_platform.cli --json run create \
  --project-id demo \
  --script-version-id SCRIPT_VERSION_ID
python -m agent_platform.cli --json run list --project-id demo
```

正式 Run 不接受原始文本；必须先 Preview，再确认生成 `confirmed` ScriptVersion。旧的 `create_legacy_run()` 只用于迁移旧调用方，不是控制面入口。

Windows PowerShell 可以使用同一组命令；续行符也可以改成单行执行。

## 审核、局部重试与恢复

Run 完成生成后会停在 `waiting_review`。拒绝一个场景，只修订该场景：

```bash
python -m agent_platform.cli --json review list --run-id RUN_ID
python -m agent_platform.cli --json review reject \
  --review-id REVIEW_ID \
  --reviewer demo \
  --comment "请强化动作"
python -m agent_platform.cli --json run retry \
  --run-id RUN_ID \
  --scene-id SCENE_ID
```

修订完成后，再次查看新 Review 并批准：

```bash
python -m agent_platform.cli --json review list --run-id RUN_ID
python -m agent_platform.cli --json review approve \
  --review-id NEW_REVIEW_ID \
  --reviewer demo
```

进程中断后，Runtime 从最近有效 Checkpoint 继续。已经成功的步骤不会被重复执行；被拒绝的场景保留原 Attempt，并生成新的修订 Attempt。恢复和状态转换的详细约束见 [docs/recovery.md](docs/recovery.md) 和 [docs/state-machine.md](docs/state-machine.md)。

## REST API

启动服务后，主要接口包括：

```text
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
GET  /api/v1/external-calls/{external_call_id}
POST /api/v1/external-calls/{external_call_id}/reconcile
GET  /api/v1/runs/{run_id}/events
GET  /api/v1/runs/{run_id}/artifacts
GET  /api/v1/runs/{run_id}/source
GET  /api/v1/runs/{run_id}/materials
GET  /api/v1/runs/{run_id}/reviews
GET  /api/v1/runs/{run_id}/attempt-diff
GET  /api/v1/runs/{run_id}/review-diff
POST /api/v1/runs/{run_id}/reviews/batch
POST /api/v1/reviews/{review_id}/approve
POST /api/v1/reviews/{review_id}/reject
GET  /api/v1/runs/{run_id}/delivery-package
```

FastAPI 文档可在 <http://localhost:8000/docs> 查看。

## CLI 与导出

```text
agent-platform script preview/preview-show/scene-update/confirm/version-show/compare/rollback
agent-platform run create/show/list/pause/resume/cancel/retry
agent-platform external-call reconcile
agent-platform review list/approve/reject
agent-platform workflow list/describe
agent-platform export json/csv/html/package
```

导出示例：

```bash
python -m agent_platform.cli export json --run-id RUN_ID --output exports/run.json
python -m agent_platform.cli export csv  --run-id RUN_ID --output exports/run.csv
python -m agent_platform.cli export html --run-id RUN_ID --output exports/run.html
python -m agent_platform.cli export package --run-id RUN_ID --output exports/run-delivery.zip
```

使用 `--json` 获取稳定的机器可读输出，便于脚本、CI 和其他控制面客户端调用。

## 环境变量与配置

`.env.example` 是脱敏配置模板。项目不会把密钥写入代码或提交到 Git；按需将变量注入本地进程或容器环境。

| 变量 | 默认值 / 说明 |
| --- | --- |
| `DATABASE_URL` | `sqlite:///./agent_platform.db`；PostgreSQL 使用 `postgresql+psycopg://...` |
| `ARTIFACT_DIR` | `./data/artifacts` |
| `FAKE_MODEL_MODE` | `success`；也可设为 `invalid_output`、`timeout`、`model_error`、`unknown` |
| `MODEL_PROVIDER` | `fake`；可选 `anthropic` |
| `ARTIFACT_BACKEND` | `local`；可选 `s3` |
| `S3_ARTIFACT_BUCKET` | S3/MinIO 模式下的 Bucket |
| `S3_ARTIFACT_PREFIX` | 默认 `artifacts` |
| `S3_ENDPOINT_URL` | 可选的 S3/MinIO Endpoint |
| `ANTHROPIC_API_KEY` | 仅在 `MODEL_PROVIDER=anthropic` 时注入，禁止提交真实值 |
| `ANTHROPIC_MODEL` | Anthropic Adapter 使用的模型名 |

### 可选真实模型

```bash
python -m pip install -e ".[anthropic]"
```

显式设置 `MODEL_PROVIDER=anthropic` 后，平台通过官方 Anthropic SDK 调用模型。真实模型结果仍必须经过 Schema 校验，并记录 Attempt、Artifact 和事件审计；项目不使用 OpenAI 兼容接口模拟 Claude。

真实调用发生超时或连接中断时，ExternalCall 会进入 `unknown`，不会自动重复调用。需要使用 Provider 返回的 request/session/nonce/generation 回执，通过 REST 的 `reconcile` 接口或 `external-call reconcile` CLI 显式确认 `succeeded`、`failed` 或 `abandoned`。

## 扩展方式

平台通过稳定的接口承载后续工作流和执行能力：

- `WorkflowAdapter`：注册、校验、启动、恢复、执行步骤和恢复处理；
- `ModelProvider`：`generate_facts`、`generate_storyboard`、`revise_storyboard`；
- `ToolRegistry`：工具名、版本、输入/输出 Schema、超时、重试、幂等和审计；
- `ArtifactStore`：本地文件存储和 S3/MinIO 扩展边界；
- `LocalWorker` + `SQLiteTaskQueue`：单机异步执行验证，不改变核心 Runtime 状态机。

扩展新工作流时，应先定义输入/输出 Schema、证据契约、状态边界和验收测试，再接入 Runtime。具体约定见 [docs/extension-guide.md](docs/extension-guide.md)。

## 测试与质量门禁

安装开发依赖：

```bash
python -m pip install -e ".[dev]"
```

运行格式、静态检查和测试：

```bash
python -m ruff check .
python -m ruff format --check .
python -m pytest -q --basetemp=.pytest-tmp
python -m compileall agent_platform tests
```

只运行阶段门禁：

```bash
python -m pytest -q tests/gates
```

本次离线全量基线为 `146 passed, 5 skipped`；跳过项是未配置隔离 PostgreSQL、MinIO 真实服务环境的专项测试。跳过项不影响 O8-L3 的本地 Contract 门禁，也不能被解释为生产基础设施已验收。GitHub Actions 会在 Python 3.10 和 3.12 上执行 Ruff、pytest、compileall 和 secret scan。每次交付仍以本次执行的命令和输出为准。

也可以使用仓库内的 Makefile：

```bash
make install
make test
make run
```

## 文档

完整文档入口：[docs/README.md](docs/README.md)。重要文档包括：

- [reference-analysis.md](docs/reference-analysis.md)：五类参考能力、公开制片工作台和脱敏隔离边界；
- [opc-kickoff-plan.md](docs/opc-kickoff-plan.md)：OPC 短剧创作平台的开工方案、阶段工作包和交付门禁；
- [opc-platform-design.md](docs/opc-platform-design.md)：OPC 平台完整产品与技术设计；
- [reference-sanitization.md](docs/reference-sanitization.md)：受保护参考资产的脱敏和清洁重写规范；
- [architecture-decisions.md](docs/architecture-decisions.md)：Runtime 解耦、模块化单体和非 RAG 核心决策；
- [capability-matrix.md](docs/capability-matrix.md)：当前已吸收能力、代码证据、未覆盖能力和完善路线；
- [implementation-guide.md](docs/implementation-guide.md)：完整实现规范、模块契约、运行时算法、测试和交付门禁；
- [implementation-roadmap.md](docs/implementation-roadmap.md)：能力矩阵 R0～R8 路线；当前执行顺序以 O0～O8 为准；
- [platform-overview.md](docs/platform-overview.md)：目标平台的详细介绍、使用方式、用户角色和完成态说明；
- [stage-gates.md](docs/stage-gates.md)：当前 O0～O8 门禁与历史 Runtime v1 证据的区分；
- [architecture.md](docs/architecture.md)：模块边界与数据流；
- [state-machine.md](docs/state-machine.md)：Run/Step 状态和合法转换；
- [recovery.md](docs/recovery.md)：Checkpoint、恢复、幂等和 `unknown` 安全策略；
- [o5-operations.md](docs/o5-operations.md)：PostgreSQL、MinIO、备份恢复、指标、告警和 OTel 演练手册；
- [extension-guide.md](docs/extension-guide.md)：WorkflowAdapter、Provider、Tool 和存储扩展方法；
- [security-scanning.md](docs/security-scanning.md)：脱敏、secret scanning 和 Git 交付检查。
- [o6-security.md](docs/o6-security.md)：O6 身份、权限、Secret 和审计的本地实现与使用方式。
- [o8-l2-freeze.md](docs/o8-l2-freeze.md)：O8-L2 本地人工演示、资料包 hash 核对、冻结结论和后续入口条件。
- [o8-l3-contract-and-gates.md](docs/o8-l3-contract-and-gates.md)：O8-L3 只读创作资料投影的 Contract、C0～C7 门禁和冻结边界。
- [o8-l3-freeze.md](docs/o8-l3-freeze.md)：O8-L3 三场景脱敏人工演示、C7 结果和本地冻结说明。
- [o8-l4-character-sheet-contract-and-gates.md](docs/o8-l4-character-sheet-contract-and-gates.md)：O8-L4 `script-to-character-sheet` Contract、L4-0/L4-1 门禁和后续 L4-2～L4-4 边界（当前 L4-1 已通过）。

受保护参考资产始终只读。新项目不复制公司源码、内部 Prompt、账号、密钥、接口地址或业务数据；已有个人 RAG 项目也不在新项目依赖树中。

## 已知限制与路线图

当前明确限制：

- 核心 API 默认同步执行；
- 本地队列适合单机 Worker，不替代 Redis、SQS 等生产级队列；
- O5-L 的 S3/MinIO、PostgreSQL 进程接管、备份恢复、指标、告警和 OTel 基础演练已经通过一次，证据记录在 [O5 真实演练报告](docs/o5-real-drill-report.md)；O5-P 的生产长期 Worker、长期 Outbox、跨主机故障接管和日志归档因没有服务器而延期；
- Anthropic Adapter 需要显式安装可选依赖、配置模型和真实凭据；
- 当前已提供 O6-L 本地 Bearer Token、Workspace/RBAC、Secret、审计和资源授权；仍未提供生产级 IdP、TLS/CSRF、云 KMS/Vault、脱敏导出、多租户、复杂计费以及 O5-P 生产级多 Worker 故障接管和长期 Outbox 运维。
- O8-L1/O8-L2/O8-L3 已提供本地 `OPC Studio` 工作台、Evidence 高亮、Attempt/Review Diff、批量审核、交付资料包和只读 Materials 资料页；仍未提供 Materials 编辑、更多业务工作流、生产前端部署和生产级导出治理。
- 不实现真实视频、图片或音频生成。

O8-L3 已冻结为本地第一条工作流的只读创作资料投影；下一步若要实现资料编辑、独立资产持久化、Materials 导出字段或第二条工作流，必须先单独定义 Contract 和门禁。服务器条件满足后另行验收 O5-P/O6-P 的生产级队列、对象存储、OpenTelemetry 和长期安全运维，真实 Provider 账单校准和生产质量基线也应在隔离环境单独复核。向量数据库、Embedding、GraphRAG、Tavily、长期对话记忆和 MCP 不属于本平台核心技术路线。

## 安全与 Git 交付

- `.env`、数据库文件、Artifact、密钥和本地日志均加入 `.gitignore`；
- 提交前可运行 `gitleaks detect --no-banner` 进行敏感信息扫描；
- 不提交 API Key、内部地址、账号、业务原文或本地绝对路径；
- 所有“已支持”能力必须对应代码、测试或可运行演示；延期能力不会作为当前版本承诺。

## License

本仓库独立实现代码采用 MIT License，见 [LICENSE](LICENSE)。该授权不覆盖任何未随仓库分发的参考项目、外部素材、公司数据或无法确认许可证的内容。
