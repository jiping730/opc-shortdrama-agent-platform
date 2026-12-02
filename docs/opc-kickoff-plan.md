# OPC 短剧创作平台开工方案

## 1. 文档状态

| 项目 | 内容 |
| --- | --- |
| 产品代号 | OPC Short Drama Studio |
| OPC 含义 | One-Person Company：由一个人借助 Agent 工作流运营的短剧创作与前期制作平台 |
| 当前基线 | Python 模块化 Agent Workflow Runtime v1 |
| 第一交付目标 | 剧本到可审核、可追溯、可导出的短剧前期制作包 |
| 当前工作流 | `script-to-storyboard`；`script-to-shotlist` 作为扩展验证 |
| 参考策略 | 五类受保护参考能力 + 一个公开制片工作台的脱敏吸收 |
| 文档性质 | 开工基线、范围控制、阶段门禁和交付合同 |

本文档必须与 [opc-platform-design.md](opc-platform-design.md)、[reference-sanitization.md](reference-sanitization.md)、[capability-matrix.md](capability-matrix.md) 一起使用。

## 2. 开工结论

项目可行，但不以“再造一个通用 Agent 框架”为产品目标。OPC 平台的产品价值是让一个人完成原本需要编剧、剧本统筹、分镜师和制片助理共同完成的短剧前期制作工作。

第一版只交付：

```text
剧本导入
  → 场景确认
  → 事实与分镜生成
  → Evidence 校验
  → 人工审核
  → 场景级返修
  → 制作资料导出
```

人物表、场景表、道具表和镜头表先作为分镜工作流中的结构化字段或 Artifact，暂不拆成独立业务工作流。

真实图片、视频、音频生成、复杂多租户、在线计费和 Kubernetes 不属于第一版开工范围。

## 3. 产品目标

### 3.1 用户目标

一个用户应当能够：

1. 创建一个短剧项目；
2. 导入一集剧本并预览场景拆分；
3. 确认或修改场景边界；
4. 生成与分镜相关的事实、人物、地点、道具和镜头字段；
5. 查看每条事实和镜头的原文证据；
6. 拒绝一个场景并只修订该场景；
7. 在运行中断后从 Checkpoint 恢复；
8. 导出可以继续编辑的制作资料；
9. 查看模型、工具、审核和错误记录。

### 3.2 平台目标

- 业务编排和 Runtime 状态分离；
- 所有模型输出经过 Schema 和规则校验；
- 所有成功结果保留 Artifact、Attempt 和 Evidence；
- 所有人工决策可审计；
- 外部结果未知时不自动重复调用；
- 新工作流复用 Runtime、Review、Recovery 和 Export；
- 参考资产不成为本项目依赖。

## 4. 非目标和停止条件

以下事项在满足真实用户需求前不启动：

- 自研图片、视频、音频生成模型；
- 多个微服务和 Kubernetes；
- 面向互联网的开放注册和商业计费；
- Milvus、Embedding、GraphRAG、长期记忆或 MCP 作为平台核心；
- 复制受保护参考仓的源码、Prompt、数据和配置；
- 同时维护两套核心 Runtime；
- 用聊天首页替代生产工作台。

如果一个功能不能提高“剧本到制作包”的准确率、可审核性、可恢复性或交付效率，则放入延期清单。

## 5. 参考能力如何转化

| 能力来源 | 只吸收什么 | 不带入什么 | OPC 交付物 |
| --- | --- | --- | --- |
| Ref-A Agent 编排 | Workflow/Skill 分层、模型注入、ReviewGate、错误测试 | Prompt、Provider 路由、内部工具 | WorkflowAdapter、ModelProvider、Review Gate |
| Ref-B 主流程 | Parser、Preview/Confirm、事务、Checkpoint、局部重试 | 原数据库表、原业务数据、原部署 | Script Processing、Import Preview、Revision |
| Ref-C Context | Evidence、SourceIndex、事件和可追溯写回 | 专有身份、组织和云资源 | Context Contract、Evidence Coverage、Lineage |
| Ref-D CLI | JSON Envelope、ErrorCode、幂等和脱敏 | Token、可信地址、服务端配置 | 本地/远程 CLI Contract |
| Ref-E Eval | Case、Receipt、风险分级、失败样本和 Scorer | 真实业务样本、内部回执 | Golden Dataset、Baseline、评测报告 |
| Ref-P 制片工作台 | 项目、资产、任务看板、预算和交付视图 | 未确认许可证源码、素材和生成链 | OPC 管理台和 Production Workflow |
| 当前 Runtime | Run、Attempt、Checkpoint、Artifact、Review、Recovery | 当前版本的生产级能力声明 | OPC 可靠执行内核 |

## 6. 用户和使用场景

### 6.1 OPC 创作者

负责创建项目、维护剧本、确认拆解、修改结果、导出制作包。

### 6.2 外部协作者

未来可以查看指定项目或审核结果，但第一版不实现完整多人权限，只保留 Reviewer/Operator 的领域角色。

### 6.3 模型和工具 Provider

作为可替换执行能力，不直接拥有 Run 的状态修改权限。

### 6.4 关键用户旅程

```text
创建项目
  → 导入剧本
  → Preview 场景和证据
  → Confirm ScriptVersion
  → 运行拆解工作流
  → 查看分镜和 Evidence
  → 审核通过或拒绝
  → 局部修订
  → 导出制作包
```

## 7. 开工工作包

### O0：范围、来源和脱敏基线

**目标**：建立可公开、可独立运行的工程边界。

**工作内容**：

- 使用 Ref-A～Ref-E 和 Ref-P 作为脱敏代号；
- 建立来源、许可证和风险登记表；
- 清理文档中的公司项目名、真实路径和内部入口；
- 检查 `.gitignore`、`.env.example`、secret scanning 和示例数据；
- 将五类参考能力纳入能力矩阵。

**新增功能**：

- 开发者可以判断一个能力能否进入本仓库；
- 文档和代码可以作为个人作品公开展示；
- 受保护参考资产不会变成 Python import 或安装依赖。

**门禁**：脱敏扫描、许可证登记、文档导航和独立安装测试通过。

### O1：最小 Contract / Evidence 基线

**目标**：先建立可支撑第一条工作流的最小版本化 Contract/Evidence 边界，不在 O1 伪装成完整通用 Context 平台。

**工作内容**：

- 建立 ScriptVersion、Scene、Evidence、Fact、Shot、Artifact 和 Event 的最小 Schema 版本字段；
- 校验 Evidence 的 ScriptVersion 归属、原文范围、原文 hash 和场景归属；
- 为错误、事件、Attempt、ExternalCall 和 Artifact 建立稳定枚举或幂等边界；
- 保留后续通用 SourceIndex、EvidenceCoverage、RuleResult 和 lineage 的扩展点。

**新增功能**：

- 用户可以知道一条分镜引用了哪一段原文；
- Evidence 错误能定位到对象和来源范围；
- 历史 Artifact、Attempt 和 Event 可以保留版本边界；
- 新工作流可以在不复制 Runtime 的前提下复用最小 Evidence Contract。

**门禁**：ScriptVersion/Scene/Evidence 原文校验、稳定 ID、事件序列、Attempt/ExternalCall 幂等和 WorkflowRegistry 测试通过。通用 Context Contract 后置到后续质量与治理阶段。

### O2：Script Processing 与 Preview/Confirm（已冻结）

**目标**：在模型生成前先让用户确认剧本结构，并固定 Run 只能消费 confirmed ScriptVersion。

**工作内容**：

- 抽离确定性场景切分；
- 定义 ParserStrategy；
- 当前只支持确定性场景标题切分；角色、对白、动作、地点和道具的深度解析不属于冻结范围；
- 生成 ImportPreview；
- Confirm 后才创建正式 confirmed ScriptVersion 和 Scene；Run 执行时创建 run-scoped Evidence；
- 支持单场景修改、版本比较和回滚；
- 输出结构化 ValidationReport。

**新增功能**：

- 用户可以在生成前修正场景边界；
- 解析规则升级不会破坏历史 Run；
- 复杂格式保留 ParserStrategy 扩展点，但不作为 O2 交付承诺；
- 当前校验错误具有结构化 code、scene_id 和 message，行号级诊断后置。

**门禁**：Unicode、空行、稳定 scene_id、精确原文范围、重叠/越界拒绝、局部修改、Confirm、版本比较/回滚、API/CLI 和离线全量回归通过。多格式解析后置。

### O3：script-to-storyboard MVP

**状态**：O2 文档和门禁已冻结；O3 SQLite/离线 MVP 门禁已通过，生产级能力和完整管理台明确延期。

**目标**：把 `script-to-storyboard` 做成第一条真实可交付的前期制作工作流，不同时启动多个新业务工作流。

**本阶段只实现**：

- confirmed ScriptVersion 输入；
- 事实抽取与 Evidence 覆盖；
- 分镜生成、Schema 校验和连续性基础校验；
- 场景级人工审核、拒绝和局部返修；
- JSON/CSV/HTML 制作资料导出；
- 通过已有 REST API/CLI 查询 Run、Attempt、Artifact、Evidence、Review 和 Error Inbox；
- 现有轻量管理页只做 smoke 验证，不扩展为完整前端工作台。

**明确不在 O3 实现**：

- `script-to-character-sheet`、`script-to-scene-sheet`；
- `storyboard-to-production-plan`；
- 真实图片、视频、音频生成；
- 多人审核和权限系统；
- 生产级多 Worker 和真实模型闭环。

**门禁**：使用脱敏示例完成一次 Preview → Confirm → Run → Review → 场景返修 → Resume/Recovery → Export 闭环；通过现有 API/CLI 查询运行事实；轻量管理页只通过 smoke；并为 `script-to-storyboard` 补齐独立 API/CLI/E2E 测试。Evidence 高亮、Attempt/Review Diff、批量审核、项目首页和完整 OPC 工作台留到 O8。其他工作流只保留扩展契约，不标记为已支持。

### O4：可靠外部调用与 Provider 离线 Contract（已冻结）

**状态**：O4 SQLite/离线 Contract 门禁已通过并冻结。当前不把 O4 表述为真实 Provider 生产闭环；真实外网 Provider E2E、生产 Worker、工具权限、字段脱敏和预算能力明确延期。

**目标**：把当前 `unknown` Contract 提升为可对账的外部调用系统。

**工作内容**：

- ExternalCall 增加 provider_request_id、session、nonce、generation 和 correlation_id；
- 迟到回执、重复回执和旧 Worker 回执拒绝；
- Provider reconciliation 和人工 abandon；
- 成功结果幂等落库；
- 保留 ToolRegistry 的版本、Schema、超时、重试、幂等和结构化错误 Contract；
- 记录 ExternalCall 状态、关联标识和基础耗时；预算、扣费和释放列为未来商业化扩展，不进入 O4 验收。

**明确不属于本阶段**：

- 真实 Anthropic 网络请求和线上 Provider 回执演练；
- 生产级 Worker lease、heartbeat、fencing 和队列接管；
- ToolRegistry 权限、调用主体校验、字段级脱敏和持久化工具审计；
- 统一远程 Error Envelope、认证、分页和远程 CLI。

**新增功能**：

- 网络中断后可以确认原请求是否执行；
- 不会因为超时重复创建外部任务；
- 用户可以看到 ExternalCall 的状态和对账结果；成本统计列为后续评测/商业化扩展；
- ToolRegistry 当前只提供进程内审计 Contract，安全导出和权限控制留到 O6/O7。

**门禁**：未知、迟到、重复、Provider 成功但本地提交失败、人工对账和幂等结果测试通过；不包含真实网络请求、预算账本、扣费、权限和字段脱敏测试。

### O5：本地运行时验收与生产就绪扩展

**状态**：O5-L（本地验收）已通过并冻结，可以进入 O6。当前项目只有本地服务，O5-P（生产就绪验收）不作为 O6 的前置条件，待未来租用服务器后单独验收。离线 Worker/Outbox/Artifact Contract、隔离 PostgreSQL、MinIO/备份恢复和 Prometheus/Alertmanager/OTel 基础演练已有证据；长期生产 Worker、长期 Outbox 发布、日志归档和跨主机运维属于 O5-P。完整证据见 [O5 真实演练报告](o5-real-drill-report.md)。

O5 子门禁状态：

| 子门禁 | 范围 | 状态 |
| --- | --- | --- |
| O5-A | SQLite/数据库队列 Contract、Lease/Fencing、Outbox、ArtifactStore | 已通过离线门禁 |
| O5-B | 隔离 PostgreSQL 并发与迁移 | 已通过一次真实演练 |
| O5-C | MinIO Artifact、备份恢复和内容校验 | 已通过一次真实演练 |
| O5-D | Prometheus、Alertmanager、OTel Collector 基础观测 | 已通过一次真实演练 |
| O5-E（O5-L） | 本地多 Worker 被杀接管、旧 Worker fencing、Outbox 重启幂等和失败保留 | 已通过 SQLite 与一次隔离 PostgreSQL 进程级证据 |
| O5-P | 生产长期多 Worker、长期 Outbox、日志归档、外部通知和跨主机故障运维 | 延期，需服务器和长期运行环境 |

O5-L 冻结意味着本地验收范围不再继续扩大，并允许进入 O6。O5-P 不阻塞 O6，也不允许把当前项目描述为生产级平台。真实演练使用的 Docker 镜像已在本地验收后清理，当前环境不能无准备地重复运行，重新演练必须先检查磁盘空间并避免默认构建。

**目标**：在本地环境验证模块化单体的队列、存储、恢复和观测边界，并为未来生产部署保留清晰扩展点。

**工作内容**：

- PostgreSQL 正式索引和连接池；
- Worker lease、heartbeat、visibility timeout 和 fencing；
- 任务接管、退避和死信；SQLite/数据库队列均遵守同一 TaskQueue Contract；
- S3/MinIO ArtifactStore 真实演练；
- 业务事实和 Outbox 同事务提交；
- Run/Step/Attempt/ExternalCall trace；
- 指标、告警和错误收件箱。

**已验证或保留的能力边界**：

- Queue Contract 已验证租约、心跳、可见性超时、fencing、退避和死信语义；
- 隔离 PostgreSQL 的并发抢占和迁移可运行；
- MinIO 工件 URI、内容 hash、备份和恢复路径已完成一次演练；
- Prometheus、Alertmanager 和 OTel Collector 已完成基础链路演练；
- SQLite 与一次隔离 PostgreSQL 的独立进程接管、旧 Worker fencing 和 Outbox 发布器重启幂等已有门禁证据；这些构成本地 O5-L 验收，不等同于生产长期运行能力。

**O5-L 门禁**：本地多 Worker 抢占、租约过期、fencing、备份恢复、对象校验、重复副作用和 Outbox 重启语义测试通过。**O5-P 门禁**：服务器环境中的长期运行、跨主机接管、外部 Sink、日志归档和告警通知另行验收。

### O6：身份、权限和安全

O6 的进入条件是 O5-L 已通过；O5-P 为延期的生产就绪工作，不阻塞 O6。

**当前状态**：O6-L 本地安全 Contract 已实现并通过 10 项门禁并冻结；默认鉴权仍关闭以兼容既有离线 CLI。TLS/CSRF、外部 IdP、生产 Secret Manager、脱敏导出和长期安全运维归入 O6-P，待生产环境条件满足后验收。

**目标**：让 OPC 平台可以安全地交给协作者使用。

**工作内容**：

- User、WorkspaceMember、Role、Permission、AuditActor；
- 项目读取、运行、导出、审核和 Workflow 发布权限；
- Token 和 Secret Manager；
- 输入大小、文件大小和速率限制；
- TLS、CSRF、脱敏导出和管理审计；其中 TLS、CSRF、脱敏导出和生产 Secret Manager 不属于当前 O6-L 的完成承诺。

**新增功能**：

- 不同 Workspace 之间不能互相读取；
- Reviewer 才能批准或拒绝；
- Provider 密钥不进入浏览器和日志；
- 重要操作可以追溯到具体用户。

**门禁**：跨 Workspace、越权读取、权限拒绝信息泄露、密钥轮换和审计完整性测试通过。

### O7：Eval、质量和成本闭环

**目标**：证明平台产出质量，而不是只证明模型返回了 JSON。

**工作内容**：

- 建立脱敏 Golden Script；
- 保存成功和失败样本；
- Schema、Rule、Evidence、Continuity、Human Sampling Scorer；
- 固定模型、Prompt、Schema、Parser 和规则版本；
- 输出 Baseline、Receipt 和回归报告；
- 统计结构化成功率、Evidence 覆盖率、人工修改率、耗时和成本。

**新增功能**：

- 可以判断模型或 Prompt 变更是否真的变好；
- 可以定位失败来自解析、规则、模型还是 Evidence；
- 质量和成本可以共同决策 Provider；
- 失败不能被主观评分或文字解释绕过。

**门禁**：每次模型或规则变更都有可复现评测报告，并能回滚到上一版本。

### O8：OPC 管理台和交付产品化

**当前状态**：O8-L1 本地管理台和交付闭环已通过；O8-L2 Evidence 高亮、Attempt/Review Diff、批量审核和完整本地资料包已通过并冻结，人工演示证据见 [o8-l2-freeze.md](o8-l2-freeze.md)；O8-L3-L1～L3 已实现并通过 C0～C6，L3-L4 已完成三场景脱敏人工演示和 C7 Receipt，当前冻结为本地只读创作资料投影，证据见 [o8-l3-freeze.md](o8-l3-freeze.md)。资料编辑、更多工作流和生产前端继续拆分为后续 Contract/生产专项，不在本阶段扩大范围。

**目标**：把基础 Runtime 变成一个人真正能使用的生产工作台。

**工作内容**：

- 项目首页、剧本导入、Preview、工作流启动；
- Run 详情、步骤时间线、Attempt、Evidence、Review 和 Error Inbox；
- 人物/场景/道具/镜头表；
- Evidence 原文高亮和 Attempt Diff；
- 批量审核和导出；
- Workflow Definition/Version 发布流程；
- 生产资料包导出。

**新增功能**：

- 一个用户可以完成从剧本到前期制作包的主要流程；
- 不需要进入聊天窗口才能完成关键操作；
- 每次修改和审核都有版本差异；
- 新工作流无需修改核心 Runtime。

**门禁**：O8-L1/O8-L2 已使用脱敏虚构剧本完成本地控制面演示，并通过安装、测试、恢复、审核、导出和安全检查；O8-L3 另有 C0～C7 门禁和三场景脱敏 Receipt。浏览器兼容性、生产前端和多人协作不属于当前本地冻结证据；后续工作流和生产专项必须另行定义门禁。

## 8. 推荐执行顺序

```text
O0 脱敏与来源基线
  ↓
O1 Contract / Context / Evidence
  ↓
O2 Script Preview / Confirm
  ↓
O3 script-to-storyboard MVP
  ↓
O4 ExternalCall 对账与未知结果恢复 Contract
  ↓
O5 Worker、PostgreSQL、对象存储和观测
  ↓
O6 Auth、RBAC、Workspace 隔离
  ↓
O7 Eval、质量和成本
  ↓
O8 管理台和更多工作流
```

不能跳过 O0～O2 直接堆更多业务工作流；有付费副作用的真实 Provider 只能在 O4 离线 Contract、凭据隔离和专项安全评审通过后单独接入；不能在 O7 前宣称模型质量可控。

## 9. 个人开发交付批次

### 批次 A：可用前期制作核心

包含 O0～O3，交付剧本导入、场景确认、可审核分镜、Evidence、审核、局部返修和导出。人物表、场景表、镜头表和制作计划作为后续扩展，不作为本批次完成条件。

### 批次 B：可靠执行核心

包含已冻结的 O4，交付未知外部调用、回执对账、幂等结果提交和安全恢复。预算、工具权限、字段脱敏和真实 Provider E2E 不属于本批次已交付能力。

### 批次 C：本地受控运行基础

包含 O5-L～O6-L，交付本地/隔离环境的 Worker、PostgreSQL、对象存储、认证和 Workspace 隔离。O5-P/O6-P 的长期运行、生产身份和跨主机运维不属于本批次完成承诺。

### 批次 D：质量和产品化

包含 O7～O8，交付评测、质量看板、管理台和更多短剧工作流。

## 10. 每阶段必须提交的证据

```text
阶段名称：
能力矩阵条目：
新增代码：
新增 Schema / API / CLI：
新增迁移：
新增测试：
成功演示：
失败和恢复演示：
脱敏检查：
许可证检查：
性能或成本证据：
已知限制：
下一阶段入口条件：
```

只有代码、测试、演示和文档四类证据同时存在，才能把阶段标记为完成。

## 11. 验收用例

### 用例 1：完整剧本到分镜

- 创建项目；
- 导入虚构剧本；
- 预览并确认场景；
- 运行 `script-to-storyboard`；
- 检查每个 Shot 的 Evidence；
- 导出 JSON、CSV 和 HTML；
- 运行完成并保留审计时间线。

### 用例 2：单场景审核返修

- 拒绝场景 2；
- 写入审核意见；
- 只创建场景 2 的新 Attempt；
- 场景 1 和场景 3 继续复用原 Artifact；
- 新结果再次进入 Review。

### 用例 3：进程中断恢复

- 在指定安全边界模拟中断；
- 确认已有成功步骤不重复执行；
- 从最新 Checkpoint 恢复；
- 继续到 Review 或完成状态。

### 用例 4：结果未知

- 模拟 Provider 已提交但响应丢失；
- Run 进入 `needs_recovery`；
- Error Inbox 展示待处理项；
- 未确认前拒绝自动重试；
- 对账成功后只采用一个结果。

### 用例 5：脱敏交付

- 扫描仓库中的敏感字符串；
- 检查文档、日志、截图和样例；
- 确认没有参考仓名、真实路径、内部地址和业务数据；
- 通过 secret scanning 后再提交。

## 12. 完成定义

OPC 第一版可以交付的最低标准：

1. 脱敏和来源边界通过；
2. 剧本可以 Preview/Confirm；
3. 人物、场景、镜头和 Evidence 可以持久化；
4. Run 可以审核、局部重试和恢复；
5. JSON/CSV/HTML 制作包可导出；
6. FakeModel 离线测试全通过；
7. 真实 Provider 只作为可选 Adapter，不作为离线 MVP 的必需条件；
8. 所有延期能力明确标注；
9. 没有公司源码、Prompt、账号、密钥、内部地址或业务数据进入 Git；
10. README、设计文档、阶段门禁和命令保持一致。

在此之前，项目应描述为“OPC 短剧前期制作平台原型”和“可恢复 Agent Workflow Runtime”，不应宣称已经完成商业化自动制片平台。
