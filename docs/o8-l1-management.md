# O8-L1 本地管理台和交付产品化

O8-L1 将已有 Runtime/API/CLI 变成可操作的本地 `script-to-storyboard` 工作台。它只增强控制面和展示层，不新增业务工作流、不改变 Runtime 状态机、不接入真实 Provider，也不要求服务器。

## 当前交付

打开本地服务根路径即可进入 `OPC Studio`：

```powershell
py -3.9 -m uvicorn agent_platform.api:app --reload
# 浏览器打开 http://127.0.0.1:8000/
```

工作台包含：

- Projects：项目列表和项目首页；
- Script Preview：剧本导入、场景边界预览和 Confirm；
- Runs：Run 列表和 Run Timeline；
- Run Detail：状态、当前步骤、Attempt、Checkpoint 相关审计事件、Evidence、Review、Artifact 和 ExternalCall；
- Reviews：逐场景 Approve/Reject，拒绝场景可直接 Retry Scene；
- Error Inbox：失败 Run、unknown/reconciling ExternalCall 和待审核任务；
- Exports：已完成 Run 的 JSON、CSV、HTML 浏览器导出。

## 新增本地 API

```text
GET /api/v1/projects
GET /api/v1/projects/{project_id}
GET /api/v1/runs/{run_id}/export/{json|csv|html}
```

项目详情是只读工作台投影，返回项目、脚本版本摘要、Run 列表和计数；不会暴露脚本全文。导出接口复用已有导出校验：Run 未完成审核时返回冲突，避免把半成品当成交付包。

## 一次本地操作路径

1. 在 Projects 点击 `New Script`；
2. 填写 Project、Workspace、标题和脱敏剧本；
3. 创建 `Script Preview`，确认场景边界；
4. Confirm Script Version；
5. 启动 `script-to-storyboard` Run；
6. 在 Run Detail 查看步骤时间线、Evidence 和待审核场景；
7. Approve 或 Reject 场景；被拒绝场景可单独 Retry；
8. 全部通过后，从 Exports 导出 JSON/CSV/HTML。

## 范围边界

本阶段仍然是单机、本地、同步管理台：

- 不实现 Evidence 原文的编辑器级高亮、Attempt/Review 可视化 Diff、批量审核和完整资料包编排；
- 不实现人物表、场景表、道具表等第二业务工作流；
- 不实现多用户生产 IdP、跨主机 Worker、远程 CLI、生产通知和多租户运营；
- 不把静态管理台页面当作生产级前端部署验收。

这些能力已在后续 [O8-L2](o8-l2-productization.md) 中补齐本地版本；多人会签、生产导出治理和服务器专项仍然延期。O8-L1 的目标是先让第一条工作流在本地无需直接操作 API/数据库即可完成 Preview → Run → Review → Retry → Export。

## O8-L1 门禁

```powershell
py -3.9 -m pytest tests/gates/test_o8_l1_management_gate.py -q --basetemp=.pytest-tmp-o8-l1
py -3.9 -m pytest tests/gates/test_stage5_gate.py tests/gates/test_o3_contract_gate.py tests/gates/test_o8_l1_management_gate.py -q
py -3.9 -m ruff check .
py -3.9 -m ruff format --check .
py -3.9 -m compileall -q agent_platform tests
```

通过门禁只证明本地管理台和交付 HTTP Contract 可用，不证明生产前端、生产鉴权部署或跨主机运行已完成。
