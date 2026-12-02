# O5 生产边界演练

O5 将模块化单体从单进程离线基线推进到可验证的运行边界：PostgreSQL 多 Worker 并发、S3 兼容对象存储、数据库备份恢复、Prometheus/Alertmanager 和可选 OpenTelemetry。它仍然不是 Kubernetes、多租户或大规模生产部署方案。

## 隔离环境

`docker-compose.o5.yml` 是独立演练拓扑，包含：

- PostgreSQL：主库，映射到本机 `127.0.0.1:5434`；
- MinIO：S3 API `127.0.0.1:19000`、控制台 `127.0.0.1:19001`；
- Platform：映射到 `127.0.0.1:8005`，Artifact 后端强制使用 MinIO；
- Prometheus：`127.0.0.1:9090`；
- Alertmanager：`127.0.0.1:9093`；
- OTel Collector：gRPC `127.0.0.1:4317`、HTTP `127.0.0.1:4318`。

O5 Compose 不再内置账号或密码。启动前必须在当前 PowerShell 会话中注入本地临时值；这些值不要写入 Git、`.env.example`、日志或演练报告：

```powershell
$env:MINIO_ROOT_USER = "o5-local-user"
$env:POSTGRES_PASSWORD = Read-Host "Local PostgreSQL password"
$env:MINIO_ROOT_PASSWORD = Read-Host "Local MinIO password"
```

PostgreSQL 用户固定为 Compose 拓扑内部的 `platform`；这不是生产身份配置。演练结束后可执行 `Remove-Item Env:POSTGRES_PASSWORD, Env:MINIO_ROOT_PASSWORD` 清理当前会话变量。

## 启动和烟测

使用 Python 3.9+ 和 Docker Desktop。默认验收命令不自动构建镜像，避免在磁盘空间不足时生成大量中间层：

```powershell
docker compose -f docker-compose.o5.yml -p shortdrama-o5 up -d
.\scripts\o5-smoke.ps1 -ComposeProject shortdrama-o5
```

只有在镜像不存在、并且已确认 C 盘有足够空间时，才显式执行构建：

```powershell
docker compose -f docker-compose.o5.yml -p shortdrama-o5 build
docker compose -f docker-compose.o5.yml -p shortdrama-o5 up -d
```

如果平台 API 已在宿主机运行，可使用 `-UseExistingStack`，避免重新构建平台镜像：

```powershell
.\scripts\o5-smoke.ps1 -ComposeProject shortdrama-o5 -UseExistingStack
```

烟测会创建一个脱敏示例 Run，确认审核，检查运行完成、Artifact URI 为 `s3://...`，并访问 `/metrics`。它会写入 `exports/o5-smoke-evidence.json`。

并发队列门禁使用一次性数据库连接串，避免误连个人数据库：

```powershell
$env:POSTGRES_TEST_DATABASE_URL = "postgresql+psycopg://platform:platform@127.0.0.1:5434/platform"
py -3.9 -m pytest tests/integration/test_o5_postgres_concurrency.py -q
```

验收条件是 8 个并发 Worker 只有一个拿到同一条任务，其他 Worker 得到空结果；这证明 PostgreSQL `FOR UPDATE SKIP LOCKED` 和 fencing lease 边界生效。

## 备份和恢复

备份使用 PostgreSQL custom format，文件有 SHA-256 旁车校验文件：

```powershell
.\scripts\o5-backup.ps1 -ComposeProject shortdrama-o5
```

如果只验证 PostgreSQL 而对象存储暂时不可用，可显式使用 `-SkipObjectStore`；这不构成完整 O5 备份验收：

```powershell
.\scripts\o5-backup.ps1 -ComposeProject shortdrama-o5 -SkipObjectStore
```

恢复是有意的破坏性操作，必须显式传入 `-Force`：

```powershell
.\scripts\o5-restore.ps1 `
  -ComposeProject shortdrama-o5 `
  -BackupFile .\exports\o5-backups\platform-YYYYMMDD-HHMMSS.dump `
  -Force
```

备份脚本同时保存 PostgreSQL dump 和 MinIO `artifacts` 对象目录；恢复脚本会先校验 dump 的 SHA-256，再恢复数据库和对象。恢复后应重新运行烟测，并确认 PostgreSQL 中的 Run、Event、Artifact 元数据和 MinIO 中的对象仍可读取。

## 指标、告警和追踪

平台 `/metrics` 输出 Prometheus text exposition。当前关键指标包括：

- `agent_workflow_steps_started_total`；
- `agent_workflow_steps_succeeded_total`；
- `agent_workflow_steps_failed_total`；
- `agent_workflow_steps_reused_total`；
- `agent_workflow_external_calls_unknown_total`；
- `agent_workflow_step_duration_ms_count` 和 `_sum`。

Prometheus 规则将未知外部结果标记为 critical，将连续失败累计到阈值后标记为 warning。Alertmanager 在演练环境只保留告警，不配置外部通知地址，避免把个人数据发送到第三方。

设置 `OTEL_ENABLED=true` 且安装 `.[observability]` extra 后，Runtime 会向 `OTEL_EXPORTER_OTLP_ENDPOINT` 发送 Workflow Step span。O5 真实演练已经在隔离 Collector 中收到 11 个 Workflow Step span；没有 OpenTelemetry SDK 时平台仍可运行，但只使用 no-op tracer。

## O5-L / O5-P 真实演练证据要求

## O5-E 离线接管与 Outbox 门禁

在真实 PostgreSQL 演练前，先运行不依赖 Docker 的进程级和发布器级门禁：

```powershell
py -3.9 -m pytest tests/gates/test_o5_worker_outbox_gate.py -q
```

该门禁覆盖：独立 Worker 进程退出后的 lease 接管、旧 Worker fencing 拒绝、Outbox 发布器重启幂等、Sink 失败时 pending 保留。PostgreSQL 集成门禁 `tests/integration/test_o5_worker_outbox_postgres.py` 进一步验证一次真实数据库进程接管和 Outbox 持久化恢复。这些证据构成 O5-L；长期 Worker、外部通知接收器和日志归档属于需要服务器的 O5-P。

O5-L 只有在以下本地/隔离环境证据全部存在时才能标记通过：

1. Docker Compose 栈健康，PostgreSQL 和 MinIO 都通过 healthcheck；
2. 并发门禁通过，且连接的是本次隔离 PostgreSQL；
3. 烟测的 Artifact `content_uri` 是 `s3://`，并完成读取和 hash 校验；
4. `pg_dump` 文件可校验，清空后 `pg_restore` 成功，恢复后的运行数据可查询；
5. Prometheus 已抓到 `/metrics`，Alertmanager 能显示测试告警；
6. OTel Collector 日志能看到 Workflow Step span；
7. 过程未使用密钥、公司项目数据、内部地址或真实模型账号。

O5 真实演练结果见 [o5-real-drill-report.md](o5-real-drill-report.md)。本机演练结束后已清理 O5 镜像以释放 C 盘，因此当前机器不能无准备地重复运行历史演练；重新运行必须先完成磁盘空间预检，并使用独立 Compose project。O5-L 通过后可以进入 O6；O5-P 的生产 Worker 故障接管、长期 Outbox 发布和日志归档仍延期，不能把平台描述为生产级全部完成。
