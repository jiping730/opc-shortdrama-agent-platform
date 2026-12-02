# O5 真实基础设施演练报告

## 1. 报告结论

本报告记录 2026-12-01 在本机隔离环境完成的一次 O5 真实基础设施演练。结论是：

- O5-A：离线 Queue/Outbox/ArtifactStore Contract 通过；
- O5-B：隔离 PostgreSQL 并发、迁移和事务演练通过；
- O5-C：MinIO 工件读写、数据库备份恢复和对象恢复演练通过；
- O5-D：Prometheus、Alertmanager 和 OpenTelemetry Collector 基础观测演练通过；
- O5-E（O5-L）：SQLite 与一次隔离 PostgreSQL 独立进程接管、旧 Worker fencing 和 Outbox 重启幂等证据已补齐；本地验收通过。
- O5-P：长期 Outbox 发布、日志归档、外部通知和跨主机运维需要服务器，当前延期。

因此 O5-L 的“本地基础设施真实演练”通过并冻结，可以进入 O6；O5-P 仍延期，不能表述为生产级 Worker 或完整企业级平台已经完成。

## 2. 隔离环境

本次使用独立 Compose project `shortdrama-o5`，不连接个人数据库、公司服务或真实模型账号：

| 组件 | 本机地址 | 用途 |
| --- | --- | --- |
| PostgreSQL | `127.0.0.1:5434` | 事务、迁移和队列并发 |
| MinIO S3 API | `127.0.0.1:19000` | Artifact 对象存储 |
| Prometheus | `127.0.0.1:9090` | 指标抓取 |
| Alertmanager | `127.0.0.1:9093` | 本地告警接收 |
| OTel Collector | `127.0.0.1:4317` | Workflow Step span 接收 |
| Platform API | `127.0.0.1:8005` | 本次宿主机 API 演练入口 |

演练使用仅存在于本地会话中的临时凭据和脱敏示例；凭据未写入仓库、报告或镜像，不包含真实密钥、公司项目数据、内部地址或真实 Provider 请求。

## 3. PostgreSQL 并发和迁移

通过证据：

```text
tests/gates/test_stage2_gate.py
tests/integration/test_o5_postgres_concurrency.py

6 passed
alembic-head-ok
```

验证内容：

- 8 个并发 Worker 竞争同一条任务时只有一个成功获得 lease；
- `FOR UPDATE SKIP LOCKED` 和 fencing token 边界生效；
- PostgreSQL 迁移可以到达 Alembic head；
- 迁移版本标识长度满足 PostgreSQL `alembic_version.version_num` 约束。

该结果证明隔离数据库并发边界，不等于已经完成多 Worker 被杀后的长期接管和生产队列运维。

## 4. MinIO Artifact 烟测

烟测 Run：

```text
run_id: run_9d31883651539125
status: completed
artifact_count: 12
s3_artifact_count: 12
metrics_status: 200
```

实际检查了：

- Artifact `content_uri` 使用 `s3://artifacts/...`；
- MinIO 中存在 12 个对象；
- 对象读取和内容 hash 校验通过；
- 烟测结果保存于被 `.gitignore` 排除的 `exports/o5-smoke-evidence.json`。

## 5. PostgreSQL + MinIO 备份恢复

完整备份文件：

```text
exports/o5-backups/platform-20261201-170706.dump
exports/o5-backups/platform-20261201-170706.dump.sha256
exports/o5-backups/platform-20261201-170706.dump.objects/
```

备份 SHA-256：

```text
028413D85C94384E36CEBBB2B5B8CB34AD6CCE09102E169C137F9B924DB66661
```

恢复演练步骤：

1. 在数据库写入唯一临时恢复标记；
2. 从 MinIO 删除 `artifact_6f197481d4393b1d.json`；
3. 执行 `scripts/o5-restore.ps1 -Force`；
4. 校验数据库标记已消失、数据库记录和对象均恢复。

恢复结果：

```text
restore_marker_count: 0
artifact_rows: 16
s3_artifact_rows: 16
MinIO objects: 16
deleted test object: restored
```

这证明当前备份脚本和恢复脚本可以完成一次 PostgreSQL + MinIO 的联合恢复；备份文件和对象目录不应提交到 Git。

## 6. 指标、告警和 OpenTelemetry

Prometheus 成功抓取宿主机 API `/metrics`，演练期间观察到：

```text
agent_workflow_external_calls_succeeded_total 3
agent_workflow_steps_started_total 11
agent_workflow_steps_succeeded_total 11
```

Unknown 结果告警演练：

```text
run_id: run_ee52ec9fe22d1acf
status: needs_recovery
alert: AgentWorkflowUnknownExternalResult
severity: critical
```

OpenTelemetry Collector 日志显示：

```text
resource spans: 1
spans: 11
```

本节只证明基础指标、告警规则和 span 链路可运行，不证明生产级告警通知、采样策略、长期日志归档或 SLO 管理已经完成。

## 7. 门禁与当前可复现性

演练前后离线回归：

```text
py -3.9 -m pytest tests/gates -q
82 passed, 1 skipped

py -3.9 -m pytest -q
94 passed, 5 skipped
```

当前跳过项是未配置 `STAGE2_POSTGRES_URL`、`POSTGRES_TEST_DATABASE_URL` 或 `S3_TEST_ENDPOINT_URL` 的隔离 PostgreSQL/MinIO 专项测试。真实演练结束后，为避免再次耗尽 C 盘，O5 Docker 镜像已清理，但 PostgreSQL/MinIO/Alertmanager 数据卷按恢复验收要求保留。因此本报告是历史真实演练证据，不能表示当前机器可以无准备立即重跑。

## 8. O5-E 离线接管与 Outbox 证据

独立门禁：

```text
py -3.9 -m pytest tests/gates/test_o5_worker_outbox_gate.py -q
3 passed
```

PostgreSQL 集成门禁（使用临时无卷数据库）：

```text
py -3.9 -m pytest tests/integration/test_o5_worker_outbox_postgres.py -q
2 passed
```

验证内容：

- Worker A 在独立进程中获得 lease 后直接退出，不执行 ack；
- Worker B 在可见性超时后重新获得同一任务，fencing token 递增；
- Worker A 的旧 owner/token 写回被拒绝，Worker B 可以完成 ack；
- Outbox Sink 已接受事件但本地发布器在标记前退出时，下一次发布使用同一幂等键并被 Sink 去重；
- Sink 暂时失败时，Outbox 记录保持 `pending`，下一次 poll 可以继续处理。

这组门禁证明了 SQLite 和一次隔离 PostgreSQL 的跨进程恢复、旧 Worker fencing 和 Outbox 重启语义，不替代 PostgreSQL 长期 Worker 运行、外部 Sink 认证、长期发布进程和日志归档验收。

## 9. O5-P 延期项和下一阶段入口

以下项目属于 O5-P，当前因没有服务器而延期：

- PostgreSQL Worker 被杀后的 lease 过期、heartbeat、fencing 接管演练；
- Outbox 发布器、重启恢复、长期日志归档；
- S3/MinIO 断网重试、对象一致性修复和保留策略；
- 告警外部通知和生产采样策略；
- 不构建镜像的低磁盘演练流程和可重复环境准备。

O5-L 已通过，可以进入 O6 身份与权限实现；O5-P 仍需在服务器环境中通过独立门禁，进入 O6 不代表平台已经达到生产级企业交付标准。
