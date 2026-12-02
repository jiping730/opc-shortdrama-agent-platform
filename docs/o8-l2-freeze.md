# O8-L2 冻结与人工演示证据

## 1. 冻结结论

O8-L2 已在本地环境通过验收并冻结。冻结范围是：在已有 O8-L1 `OPC Studio` 上，为第一条 `script-to-storyboard` 工作流补齐 Evidence 原文高亮、Attempt/Review Diff、Run 内批量审核和本地 ZIP 交付资料包。

本冻结不等同于生产就绪，也不宣称完成多人会签、生产对象存储、脱敏导出治理、跨主机运维、第二条业务工作流或完整人物/场景/道具资料库。当前没有服务器，因此不启动 O5-P/O6-P 生产验收。

## 2. 实际演示环境

| 项目 | 本次值 |
| --- | --- |
| 服务 | `http://127.0.0.1:8010` |
| 数据库 | SQLite |
| 模型 | `FakeModel(success)` |
| 工作流 | `script-to-storyboard` |
| 工作流版本 | `workflow_script_to_storyboard_v1` |
| 演示目录 | `exports/o8-l2-freeze-demo/`（仅本地临时证据，未提交 Git） |
| 演示方式 | 人工按控制面 API 顺序操作并核对返回结果；不是单元测试替代 |

演示使用脱敏、虚构的两场景短文本，不使用公司剧本、参考项目数据、密钥或真实 Provider。

## 3. 人工演示步骤与观察结果

以下步骤在真实本地服务上按顺序执行，返回结果来自同一个 Run：

| 步骤 | 人工操作 | 观察结果 |
| --- | --- | --- |
| 1 | Preview → Confirm | `preview_id=import-preview_16f6c796659ded22`；`script_version_id=script-version_13111a220ca3de85` |
| 2 | 创建并执行 Run | `run_id=run_8e80e32fdf737724`；初次进入 `waiting_review` |
| 3 | 查询 `/runs/{run_id}/source` | 2 个 Evidence、2 个高亮范围，原文 offset 与持久化 Evidence 一致 |
| 4 | 批准场景 1，拒绝场景 2 | 产生独立 `review.approved`、`review.rejected` 事件；拒绝意见进入修订上下文 |
| 5 | 只重试场景 2 | 保留场景 1 已通过结果；为被拒绝场景创建新的修订 Attempt 和 Artifact |
| 6 | 批准场景 2 修订结果 | Run 从审核等待状态继续执行并最终进入 `completed` |
| 7 | 查询 Attempt/Review Diff | Attempt Diff 可用；Review Diff 返回 2 个场景的历史和当前指针 |
| 8 | 下载交付资料包 | HTTP `200`，返回 `10,121` bytes 的 ZIP |

最终查询结果：

- Run 状态：`completed`；
- Evidence：2 个；Evidence 高亮：2 个；
- Review：3 个，状态序列为 `approved → rejected → approved`；
- Attempt：12 个，Step：11 个；
- RunEvent：42 个，包含 `review.approved`、`review.rejected` 和 `run.completed`；
- Review Diff 场景数：2；
- 交付包文件数：11 个，其中 Manifest 自身不计入 Manifest 文件清单。

这份证据证明的是控制面和本地管理台后端的真实可运行闭环。浏览器截图级人工验收未作为本报告证据，不能据此声称已完成浏览器兼容性或生产前端验收。

## 4. 资料包完整性核对

资料包路径为 `exports/o8-l2-freeze-demo/delivery.zip`。

| 核对项 | 结果 |
| --- | --- |
| ZIP SHA-256 | `69eb4c3e9b91c37074a3961777926e64993c52f5b88651baa3ba9733679385b1` |
| ZIP 实际文件数 | 11 |
| Manifest 文件清单数 | 10 |
| Manifest 路径均存在 | 通过 |
| Manifest 中每个文件的 size/hash | 10/10 通过 |
| Manifest 内容 | `run_id`、workflow version、input hash、生成时间和逐文件 hash/size |

ZIP 包含 `manifest.json`、`source.txt`、`script-version.json`、`scenes.json`、`storyboard.json`、`evidence.json`、`reviews.json`、`attempts.json`、`events.json`、`storyboard.csv` 和 `storyboard.html`。导出内容不包含 Provider 凭据或本地绝对路径。

## 5. 自动门禁

本次冻结前后应复核以下命令；命令输出以本次本地执行结果为准：

```powershell
py -3.9 -m pytest tests/gates/test_o8_l2_productization_gate.py -q
py -3.9 -m pytest -q --basetemp=.pytest-tmp-o8-l2-freeze
py -3.9 -m ruff check agent_platform tests
py -3.9 -m ruff format --check agent_platform tests
py -3.9 -m compileall -q agent_platform tests
git diff --check
```

O8-L2 专项门禁覆盖 Source 高亮、结构化 Attempt/Review Diff、Review Diff、批量审核错误边界、交付包清单和 Manifest hash。全量离线门禁仍允许跳过未配置的 PostgreSQL/MinIO 专项；这些跳过不能解释为生产基础设施已验收。

本次实际结果：O8-L2 专项 `4 passed`；全量离线 `138 passed, 5 skipped`。

## 6. 冻结后的入口条件

冻结后不继续向 O8-L2 追加功能。进入 O8-L3 前必须先单独写清范围、Schema、Evidence Contract、权限、导出、恢复规则和 Gate Test。建议优先做不改变 Runtime 的只读资料投影：人物表、场景表、道具表和镜头表；不立即启动第二条 Agent Workflow。

服务器条件满足后，O5-P/O6-P 的生产长期 Worker、Outbox、对象存储、身份、安全运维和脱敏导出另行验收；真实 Provider 账单和长期质量 Baseline 也必须在隔离环境单独复核。
