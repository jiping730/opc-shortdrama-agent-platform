# O0 公开发布审计记录（当前基线已通过）

## 1. 审计结论

当前 O0 公开发布基线已通过。该结论对应远程公开仓库 master 的 GitHub Actions CI 结果；后续任何提交都必须重新执行同等门禁。

已完成：

- 仓库独立实现代码使用根目录 `LICENSE` 中的 MIT License；
- 参考项目只以 Ref-A～Ref-E、Ref-P 脱敏代号出现；
- 未发现参考项目源码、Prompt、业务数据、账号、内部地址或真实绝对路径进入仓库；
- Compose 不再内置 PostgreSQL 或 MinIO 密码，启动时必须由本地环境注入；
- O5 MinIO 集成测试不再包含默认 Access Key/Secret，缺少完整环境变量时直接跳过；
- SQLite、Artifact、导出、日志和密钥文件均有 `.gitignore` 边界；
- 高置信度私钥、云访问密钥和常见 Token 模式扫描未发现真实值；
- 两份 Compose 文件在注入临时环境变量后通过 `docker compose config --quiet`。

持续复核项：

- 第三方依赖的上游许可证口径已记录在 [dependency-license-review.md](dependency-license-review.md)；参考资产不随仓库分发；`psycopg` LGPL 和生产实际安装版本仍需在打包前复核；
- 后续新增依赖、真实 Provider、服务器、对象存储或新素材进入仓库前，需要重新进行 O0 审查；
- 最新公开发布基线已推送至 `jiping730/opc-shortdrama-agent-platform`；远程仓库为公开仓库。

因此当前版本可以标记为“公开发布基线已通过”。这不等于生产就绪，也不豁免后续提交的重新扫描、许可证复核和 GitHub Actions 检查。

## 2. 已执行检查

当前公开发布 CI 必须包含以下证据；最近一次基线已全部通过：

```text
Python: 3.10 / 3.12
Ruff: passed
Format: passed
Pytest: passed
Compileall: passed
Gitleaks: passed, no leaks found
```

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

## 4. 后续维护动作

1. 每个后续提交继续运行 GitHub Actions 的 gitleaks、Ruff、pytest 和 compileall；
2. 逐项确认 Ref-A～Ref-E、Ref-P 只贡献设计思想，未携带受保护实现或素材；
3. 按 [dependency-license-review.md](dependency-license-review.md) 对新增依赖、实际安装版本和 `psycopg` 分发边界做复核；
4. 真实 Provider、服务器、对象存储或新素材进入仓库前，重新执行 O0 脱敏与许可证审查。

本记录不替代许可证法律意见，也不把历史扫描结果当作当前版本证据。
