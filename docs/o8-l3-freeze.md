# O8-L3 本地冻结与 C7 脱敏演示证据

## 1. 冻结结论

O8-L3 已在本地环境通过 C0～C7，并冻结为“只读创作资料投影”。冻结范围包括：从已完成的 `script-to-storyboard` Run 投影 Scene、Character、Location、Prop 和 Shot，提供只读 Materials API、Evidence/Artifact 来源链、Workspace 授权和 OPC Studio 的 Scene 筛选。

本冻结不等同于生产就绪，也不宣称完成第二条业务工作流、资料编辑、多人会签、生产对象存储、浏览器兼容性、真实 Provider 质量或 O5-P/O6-P 生产验收。当前只有本地服务和离线 FakeModel 条件，因此这些能力继续延期。

## 2. 演示环境与脱敏边界

| 项目 | 本次值 |
| --- | --- |
| 数据库 | SQLite 临时本地数据库 |
| 模型 | `FakeModel(success)` |
| 工作流 | `script-to-storyboard` |
| Workflow 版本 | `1.0.0` |
| 脚本 | 三场景虚构文本，角色为 `Lina`，地点和道具为通用英文占位值 |
| 网络 | 不访问网络，不连接 Docker、PostgreSQL、MinIO 或真实 Provider |
| 密钥与数据 | 不使用公司剧本、内部 Prompt、真实账号、密钥或 Provider 原始响应 |
| 证据 | [o8-l3-c7-receipt.json](o8-l3-c7-receipt.json) |

演示脚本为 [scripts/o8-l3-c7-demo.py](../scripts/o8-l3-c7-demo.py)，会在临时目录中建立数据库，结束时释放临时文件。它通过 FastAPI 控制面和 Dashboard HTML 路径复现本地人工操作顺序；本报告不把 HTML smoke 检查描述为浏览器截图或生产前端验收。

## 3. 人工演示步骤与观察结果

| 步骤 | 操作 | 结果 |
| --- | --- | --- |
| 1 | Preview → Confirm | 成功创建确认版 ScriptVersion |
| 2 | 创建并执行 Run | 初次进入 `waiting_review`，三场景均产生审核任务 |
| 3 | 审核场景 1、3 通过，场景 2 拒绝 | 拒绝意见保留在 Review 历史中 |
| 4 | 仅对场景 2 执行 selective retry | 只调用该场景的修订路径，已通过场景复用原结果 |
| 5 | 通过场景 2 修订结果 | Run 最终进入 `completed` |
| 6 | 打开 Dashboard Materials 入口并读取资料 | 页面入口、Materials 视图和 Scene filter 均存在；显示 3 个 Scene、1 个 Character、3 个 Location、3 个 Prop、3 个 Shot |
| 7 | 重复读取 Materials API | 两次 JSON 完全一致，`projection_hash` 不变 |
| 8 | 使用第二个 Workspace 读取同一 Run | 返回统一 `404`，不泄露 Project ID |
| 9 | 对比只读前后持久化计数 | Run、Attempt、Artifact、Checkpoint、RunEvent 均无新增 |

Receipt 中记录的代表性结果：

- Run 最终状态为 `completed`；
- 被拒绝并返修的场景只有一个；
- Materials 记录数量为 `3 / 1 / 3 / 3 / 3`（Scene / Character / Location / Prop / Shot）；
- 同 Workspace Materials 为 `200`，跨 Workspace 为 `404`；
- 重复响应一致，`projection_hash` 稳定；
- 只读请求的 RunEvent、Attempt、Artifact 和 Checkpoint 增量均为 `0`。

安全审计事件的增加只来自两次授权读取和一次跨 Workspace 拒绝，是 O6 授权审计行为，不属于 Materials 投影或 Runtime 写副作用；该差异已在 Receipt 中单独列出。

## 4. C7 自动门禁

```powershell
py -3.9 -m pytest tests/gates/test_o8_l3_c7_receipt_gate.py -q --basetemp=.pytest-tmp-o8-l3-c7
py -3.9 scripts/o8-l3-c7-demo.py
```

C7 门禁覆盖 Preview/Confirm/Run、审核拒绝、单场景返修、完成态 Materials、重复读取稳定性、Scene 筛选、只读计数、同/跨 Workspace 授权和管理台入口。当前定向 O8-L3 门禁共 `8 passed`，包括 C0～C2、C3～C5、C6 和 C7。

Receipt 是脱敏的本地离线证据，不是生产长期验收证据。重新演示时应以本次命令输出为准，不应把 Receipt 中的历史 Run ID 或 hash 当作生产数据。

## 5. 冻结后的边界

冻结后不继续向 O8-L3 追加写操作或第二条 Workflow。后续若要实现人物资料编辑、角色小传生成、资料导出、独立资产持久化或 `storyboard-to-production-plan`，必须另立 Contract、Schema、Evidence、权限、恢复和门禁。

服务器条件满足后，O5-P/O6-P 的长期 Worker、Outbox、跨主机接管、生产身份、安全运维和对象存储另行验收；真实 Provider、供应商账单和长期质量 Baseline 也必须在隔离环境单独复核。
