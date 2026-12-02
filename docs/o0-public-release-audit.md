# O0 公开发布审计记录

## 1. 审计结论

当前 O0 自动脱敏检查通过，公开发布人工门禁仍未完全关闭。

已完成：

- 仓库独立实现代码使用根目录 `LICENSE` 中的 MIT License；
- 参考项目只以 Ref-A～Ref-E、Ref-P 脱敏代号出现；
- 未发现参考项目源码、Prompt、业务数据、账号、内部地址或真实绝对路径进入仓库；
- Compose 不再内置 PostgreSQL 或 MinIO 密码，启动时必须由本地环境注入；
- O5 MinIO 集成测试不再包含默认 Access Key/Secret，缺少完整环境变量时直接跳过；
- SQLite、Artifact、导出、日志和密钥文件均有 `.gitignore` 边界；
- 高置信度私钥、云访问密钥和常见 Token 模式扫描未发现真实值；
- 两份 Compose 文件在注入临时环境变量后通过 `docker compose config --quiet`。

尚未关闭：

- 当前环境未安装 `gitleaks`，尚未取得 gitleaks 的实际扫描结果；
- 已尝试从官方 GitHub Release 获取固定版本扫描器，但网络连接被重置，未将下载文件留在仓库或本地临时目录；
- 第三方依赖的上游许可证口径已记录在 [dependency-license-review.md](dependency-license-review.md)；参考资产不随仓库分发，许可证边界仍需由项目所有者确认；`psycopg` LGPL 和生产实际安装版本仍需在打包前复核；
- 最新提交 `21ab1d8` 已推送至公开仓库 `jiping730/opc-shortdrama-agent-platform`；但这不等于 O0 公开发布门禁已通过。

因此当前版本仍不得标记为“公开发布门禁已通过”。仓库已经公开，剩余 gitleaks 和许可证人工复核应优先完成，并将结果记录为当前公开仓库的真实审计证据。

## 2. 已执行检查

```text
py -3.9 -m pytest tests/gates/test_stage0_gate.py -q
通过

py -3.9 -m pytest tests/gates/test_stage0_gate.py tests/gates/test_o6_contract_gate.py -q
14 passed

py -3.9 -m ruff check .
通过

py -3.9 -m pytest -q
104 passed, 5 skipped

git diff --check
通过（仅有 Windows 工作区换行符提示）
```

手工检查范围：

- 私钥头、AWS/GitHub/Slack 常见 Token 模式；
- Windows 驱动器根路径和用户目录等本地绝对路径模式；
- 参考项目真实名称和个人 RAG 项目名称；
- Compose 密码默认值和对象存储凭据默认值；
- LICENSE、参考能力登记和脱敏规范；
- 数据库、Artifact、导出、日志、证书和密钥文件是否被忽略。

扫描中出现的 `api_key`、`ANTHROPIC_API_KEY`、Bearer 示例、测试 Token 和密码字段均为接口字段、空配置、测试占位或扫描规则本身，未发现真实凭据。

## 3. 许可证边界

本仓库只授权本项目独立实现代码。根目录 MIT License 不覆盖：

- 任何未随仓库分发的参考项目；
- 公司源码、Prompt、剧本、业务数据和内部服务；
- 未确认许可证的公开项目源码、素材、字体或媒体；
- 运行时由用户另行安装的第三方依赖。

第三方依赖当前以 `pyproject.toml` 的版本范围安装，仓库没有锁定依赖清单。因此在最终公开发布前，应基于实际安装版本复核直接依赖及其传递依赖的许可证，并保留复核结果；不能仅凭本文件将依赖许可证视为已完成法律审查。

## 4. 关闭 O0 的剩余动作

1. 在不构建 Docker 镜像的前提下安装或提供受信任的 gitleaks 扫描工具；
2. 执行 `gitleaks detect --no-banner --redact`，保存退出码和人工复核结论；
3. 逐项确认 Ref-A～Ref-E、Ref-P 只贡献设计思想，未携带受保护实现或素材；
4. 按 [dependency-license-review.md](dependency-license-review.md) 对最终安装版本和 `psycopg` 分发边界做项目所有者复核；
5. 清理无关本地变更，形成单独提交后再进行最终 `git diff --check`、测试和扫描；
6. 所有动作完成后，才将 `docs/stage-gates.md` 中 O0 的公开发布状态改为通过；在此之前保持“自动通过、公开发布人工门禁未完成”。

本记录不替代许可证法律意见，也不把历史扫描结果当作当前版本证据。
