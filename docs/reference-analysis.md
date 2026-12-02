# 参考能力脱敏盘点

> 状态：O0 自动脱敏门禁、O1 Contract/Evidence 最小版已通过本次离线门禁；O0 公开发布人工门禁尚未关闭。本文只记录抽象能力，不是参考源码清单。

## 1. 文档用途

本文档记录五类受保护中文短剧参考资产和一个公开短剧制片工作台的可吸收能力。参考资产只读分析，不进入本仓库的依赖树；本项目只重新实现经过脱敏的行为契约、领域模型和测试。

本文档不记录：

- 公司项目名称、真实目录、内部模块路径和接口地址；
- 公司 Prompt、账号、密钥、数据库配置和业务数据；
- 参考项目的源码、专有命名和不可确认许可证内容。

## 2. 脱敏参考模块

| 脱敏代号 | 能力类型 | 只读观察范围 | 本项目吸收方式 |
| --- | --- | --- | --- |
| Ref-A | Agent 编排参考 | 工作流、Skill 分层、模型注入、`ReviewGate`、Mock/错误测试 | `WorkflowAdapter`、`ModelProvider`、`ReviewTask` 和 Runtime 生命周期 |
| Ref-B | 短剧主流程参考 | 剧本拆解、结构化校验、导入预览、Worker、Checkpoint、局部重试和事务 | Pydantic Schema、Script Processing、Checkpoint 和 Repository Contract |
| Ref-C | Context 契约参考 | 证据、来源范围、事件契约、模块边界、可追溯写回 | Evidence、SourceIndex、RunEvent 和 Context Contract |
| Ref-D | CLI/服务边界参考 | 稳定 JSON、错误码、可重试性、结果未知、幂等键和脱敏输出 | REST/CLI Error Envelope、退出码、幂等键和导出 |
| Ref-E | Eval/治理参考 | Eval Case、失败样本、权限矩阵、Audit Receipt、风险分级和评测门禁 | Golden Dataset、Scorer、Baseline、Receipt 和 R7 评测闭环 |
| Ref-P | 公开制片工作台参考 | 项目、资产、生产阶段、预算、API/Worker、对象存储和制片管理台 | OPC 产品形态、生产任务视图和后续适配器设计；不复制代码 |

## 3. 观察到的通用能力

| 能力 | 脱敏观察结论 | 本项目落点 |
| --- | --- | --- |
| 稳定业务 ID | 场景、任务、调用和候选结果需要可复现 stable ID | `stable_id`、`content_hash`、`scene_id`、Attempt idempotency key |
| 编排与状态分离 | 业务步骤不应自行维护持久化状态机 | `WorkflowAdapter` 只负责业务，`WorkflowRuntime` 负责状态和恢复 |
| 结构化输出 | 模型输出必须经过 Schema 和规则校验 | Pydantic `extra=forbid`、Evidence 覆盖和结构化 ErrorCode |
| 人工审核闸门 | 审核是状态转换，不是 UI 上的备注 | `ReviewTask`、`waiting_review`、场景级拒绝和新 Attempt |
| Tool Bridge | 工具回执需要结构化、可关联和可审计 | `ToolRegistry`、`ToolCall`、`ExternalCall` 和 ErrorCode |
| 外部回执安全 | 超时不能被当作失败后直接重提 | `ExternalCall.unknown`、Error Inbox、reconciliation 扩展点 |
| 可恢复 Worker | 任务需要租约、心跳、接管和 fencing | 当前 SQLite Queue 为基础，R5 补齐生产 Worker Contract |
| 事实源分层 | 业务状态、二进制对象、缓存和派生索引职责不同 | PostgreSQL/SQLite、ArtifactStore、未来对象存储和可选派生投影 |
| Eval 先于扩展 | 新能力必须有成功/失败样本、Scorer 和回执 | `evaluation/` 目标模块和阶段门禁 |
| 运行冻结 | 运行中不能静默改变输入、规则或模型策略 | WorkflowVersion、Prompt/Model/Schema 版本和输入快照 |

## 4. 必须重写或隔离的内容

| 内容类别 | 风险 | 处置 |
| --- | --- | --- |
| 参考项目的 Prompt 和 Provider 路由 | 可能包含受保护业务和内部配置，归属不能由本项目假设 | 只保留 `ModelProvider` 接口，默认使用 FakeModel |
| 参考项目的数据库表和 Repository | 领域范围、身份模型和部署边界不同 | 使用本项目自己的 SQLAlchemy 模型和迁移 |
| 参考项目的 CLI 服务端配置 | 可能包含账号、Token、可信地址和会话边界 | CLI 先服务本地 Control Plane，远程模式另行设计 |
| 参考项目的资产、媒体和业务数据 | 可能属于公司或第三方版权范围 | 只使用脱敏样例和本仓库自有示例 |
| 参考项目的组织、云资源和权限命名 | 会泄露公司环境信息 | 使用 Workspace、Project、Reviewer 等通用角色 |
| 公开制片工作台的源码和素材 | 许可证或第三方归属未必覆盖整体仓库 | 只参考产品结构和公开设计，逐项核对许可证后再决定 |

## 5. 明确不引入

- 公司内部 Prompt、密钥、账号、接口地址、数据库配置和业务数据；
- 未确认许可证的源码、素材、第三方组件和专有命名；
- 向量数据库、Embedding、GraphRAG、长期对话记忆和 MCP 作为平台核心；
- 真实图片、视频、音频生成作为第一版默认能力；
- 微服务、Kubernetes、复杂计费和大规模多租户；
- 以聊天窗口替代运行管理、审核和错误收件箱。

## 6. 许可证与公开发布状态

本仓库的独立实现代码采用 MIT License，见根目录 `LICENSE`。参考资产、外部素材、公司源码、Prompt、业务数据和无法确认许可证的实现不属于本仓库授权范围，也未被打包进本仓库。

在每次公开发布前，必须重新执行 `docs/security-scanning.md` 和 `docs/reference-sanitization.md` 的检查；检查未通过时禁止发布。当前 O0 验收以自动化测试、脱敏扫描和人工逐项复核为准，不把历史测试结果当作当前环境证据。

## 7. 盘点结论

参考能力证明了短剧 Agent 不应只是一次性模型调用，但也不能直接成为本项目的代码依赖。OPC 平台采用清洁重写边界：以 Python Runtime 作为可靠执行内核，吸收 Ref-A～Ref-E 的业务契约和评测纪律，吸收 Ref-P 的产品信息架构，再通过自己的 Schema、测试、脱敏数据和许可证记录证明独立实现。
