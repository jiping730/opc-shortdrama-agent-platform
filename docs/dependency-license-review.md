# O0 依赖许可证复核记录

## 1. 复核范围

复核日期：2026-12-02。

范围是 `pyproject.toml` 中声明的直接依赖和可选依赖。仓库不包含第三方源码、复制的 Prompt、参考项目实现或 vendored 依赖；依赖由安装环境按版本范围解析。

下表记录的是上游项目公开声明的许可证口径，不构成法律意见。正式发布或锁定依赖版本前，应以实际安装版本的 LICENSE/NOTICE 文件再次复核。

## 2. 依赖清单

| 依赖 | 用途 | 上游声明许可证 | 当前处理 |
| --- | --- | --- | --- |
| FastAPI | REST API | MIT | 允许作为运行依赖，发布前按实际版本复核 |
| Uvicorn | ASGI 服务 | BSD-3-Clause | 允许作为运行依赖，发布前按实际版本复核 |
| Pydantic | Schema 校验 | MIT | 允许作为运行依赖，发布前按实际版本复核 |
| SQLAlchemy | 持久化和事务 | MIT | 允许作为运行依赖，发布前按实际版本复核 |
| pytest | 测试 | MIT | 仅开发依赖 |
| HTTPX | API/TestClient | BSD-3-Clause | 仅开发依赖 |
| Alembic | 数据库迁移 | MIT | 仅开发依赖 |
| pre-commit | 提交检查 | MIT | 仅开发依赖 |
| Ruff | 格式和静态检查 | MIT | 仅开发依赖 |
| psycopg | PostgreSQL Adapter | LGPL-3.0-only | 可选依赖；启用前由项目所有者单独复核分发义务 |
| anthropic | 官方 Anthropic SDK | MIT | 可选依赖；不随默认安装启用 |
| boto3 | S3/MinIO Adapter | Apache-2.0 | 可选依赖；不随默认安装启用 |
| prometheus-client | 指标后端 | Apache-2.0 | 可选依赖；不随默认安装启用 |
| OpenTelemetry Python packages | Trace/OTel Adapter | Apache-2.0 | 可选依赖；不随默认安装启用 |

## 3. 参考资产边界

四个中文短剧公司项目、公开参考工作台和个人 RAG 项目没有作为依赖、源码、Prompt、数据、账号或配置进入本仓库。文档只使用脱敏代号和设计思想。由于参考项目许可证不作为本仓库分发内容，不能将本项目 MIT License 扩展解释为参考项目授权。

## 4. 结论与剩余动作

- 本仓库自身代码使用根目录 MIT License；
- 当前仓库没有需要随项目重新分发的第三方源码；
- 依赖许可证复核记录已形成；
- `psycopg` 的 LGPL 条件和所有可选依赖的实际安装版本仍应在生产打包前由项目所有者复核；
- gitleaks 扫描必须取得真实退出码后，才能关闭 O0 公开发布人工门禁。
