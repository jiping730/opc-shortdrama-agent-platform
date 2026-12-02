# 文档导航

本目录是项目的设计、验收和扩展文档入口。文档按“脱敏参考分析 → OPC 开工方案 → 平台设计 → 运行时契约 → 验收门禁”的顺序组织。

## 参考项目只读分析

以下文档只保留五类受保护参考能力和一个公开制片工作台的脱敏分析，只提炼契约、边界和工程思想，不复制源码、Prompt、业务数据、账号或内部配置：

- [reference-analysis.md](reference-analysis.md)：五类参考能力、公开制片工作台和脱敏隔离边界。
- [architecture-decisions.md](architecture-decisions.md)：复用已有 Workflow 思想、Runtime 解耦、模块化单体和非 RAG 核心决策。
- [capability-matrix.md](capability-matrix.md)：逐项说明参考能力的吸收状态、代码证据和后续完善方向。
- [stage-gates.md](stage-gates.md)：当前 O0～O8 门禁，以及历史 Runtime v1 的交付证据。

参考目录始终只读；任何新增实现必须落在本仓库，并通过独立测试证明行为。

## 平台架构与运行时

- [opc-kickoff-plan.md](opc-kickoff-plan.md)：OPC 短剧创作平台的开工目标、工作包、阶段门禁和交付清单。
- [opc-platform-design.md](opc-platform-design.md)：OPC 平台的产品、领域模型、Runtime、数据、安全和评测设计。
- [reference-sanitization.md](reference-sanitization.md)：受保护参考资产的脱敏、清洁重写和提交前检查规范。

- [architecture.md](architecture.md)：Control Plane、Workflow Runtime、Execution Plane、Data Plane 和 Observability 边界。
- [state-machine.md](state-machine.md)：Run/Step 状态、合法转换和非法转换审计。
- [recovery.md](recovery.md)：Checkpoint、恢复、幂等、局部重试和 unknown 安全策略。
- [extension-guide.md](extension-guide.md)：WorkflowAdapter、ModelProvider、ToolRegistry、队列和 Artifact Storage 扩展方法。
- [implementation-guide.md](implementation-guide.md)：从当前 v1 到能力矩阵完整落地的实现规范、模块契约、可靠性算法和分阶段门禁。
- [implementation-roadmap.md](implementation-roadmap.md)：能力矩阵 R0～R8 路线；当前执行顺序以 O0～O8 为准。
- [platform-overview.md](platform-overview.md)：平台定位、用户流程、架构组成、目标完成态和产品价值。
- [o5-operations.md](o5-operations.md)：PostgreSQL、MinIO、备份恢复、Prometheus/Alertmanager 和 OTel 演练手册。

## 工程交付

- [security-scanning.md](security-scanning.md)：脱敏、`.env`、secret scanning 和 Git 提交检查。
- [dependency-license-review.md](dependency-license-review.md)：O0 直接依赖、可选依赖和参考资产的许可证复核边界。
- [o0-public-release-audit.md](o0-public-release-audit.md)：O0 公开发布审计证据、当前发现和剩余关闭动作。
- [o6-security.md](o6-security.md)：O6 身份、权限、Secret 和审计的本地实现与使用方式。
- [o7-provider-quality.md](o7-provider-quality.md)：O7-L4 Provider usage、成本校准、延迟分位数和长期质量 Baseline 的边界与验收方式。
- [o7-l4-freeze.md](o7-l4-freeze.md)：O7-L4 阶段冻结记录、延期边界和 O8-L1 入口。
- [o8-l1-management.md](o8-l1-management.md)：O8-L1 本地管理台、项目读模型、导出入口和使用路径。
- [o8-l2-productization.md](o8-l2-productization.md)：O8-L2 Evidence 高亮、Attempt/Review Diff、批量审核和交付资料包。
- [o8-l2-freeze.md](o8-l2-freeze.md)：O8-L2 本地人工演示证据、资料包 hash 核对和冻结边界。
- [o8-l3-contract-and-gates.md](o8-l3-contract-and-gates.md)：O8-L3 只读创作资料投影的 Contract、C0～C7 门禁和冻结边界。
- [o8-l3-freeze.md](o8-l3-freeze.md)：O8-L3 三场景脱敏人工演示和本地冻结证据。
- [o8-l4-character-sheet-contract-and-gates.md](o8-l4-character-sheet-contract-and-gates.md)：`script-to-character-sheet` 的 Contract、L4-0～L4-2 门禁和后续 C6～C7 边界（当前已接入共享 WorkflowRuntime，尚无独立 API/管理台）。

文档中的“已支持”必须对应代码、测试或可运行验收；“延期”不作为当前版本能力对外承诺。当前 O0 公开发布基线已通过，O1/O2/O3/O4 已通过 SQLite/离线最小门禁，O5-L 已通过本地/隔离真实演练并冻结，O6-L 已通过本地身份、权限和安全 Contract 并冻结，O8-L3 已通过 C0～C7 并冻结为本地只读投影；O5-P/O6-P 的生产长期运行和生产安全能力因当前没有服务器而延期。
