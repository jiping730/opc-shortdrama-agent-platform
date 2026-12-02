# O7-L4 阶段冻结记录

冻结日期：2026-12-02
冻结范围：本地/隔离评测 Contract
当前结论：通过并冻结，允许进入 O8-L1。

## 已冻结能力

- 官方 Anthropic Adapter 可读取注入式响应的 input/output/cache usage；
- 无 usage 时回退到明确标记的确定性 Token 估算；
- 成本按版本化单价计算，并可生成成本校准报告；
- 记录模型调用延迟并计算 p50/p95/p99；
- 本地 JSON Quality Baseline 支持历史观察、去重和回归比较；
- O7-L1～L4 测试、格式检查和编译检查通过。

## 验收证据

```text
O7-L4：5 passed
O7-L1～L3 回归：23 passed
全量离线：132 passed, 5 skipped
Ruff / format / compileall：通过
```

5 个跳过项是未配置 PostgreSQL/MinIO 的既有真实服务专项，不作为 O7-L4 失败，也不作为真实基础设施重新验收证据。

## 冻结边界

以下内容不属于本次冻结：真实网络 Provider、真实供应商账单 API、跨主机长期采样、多进程 Baseline 写入、质量告警、生产 SLO、Continuity Scorer 和人工抽样流程。

因此 O7-L4 不得被描述为真实 Provider 生产质量验收，也不解除 O5-P/O6-P 的服务器前置条件。

## 下一阶段

进入 O8-L1：只完善本地 `script-to-storyboard` 工作台和交付闭环。优先实现项目首页、剧本 Preview/Confirm、Run 时间线、Review、Evidence、Artifact、Error Inbox 和导出展示；暂不启动新工作流、生产部署或微服务拆分。
