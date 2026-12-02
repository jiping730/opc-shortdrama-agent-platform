# O6 身份、权限和安全

O6-L 已将本项目从“本地 Operator/Reviewer 语义”推进到可供多个协作者使用的本地安全边界，并通过 10 项 Contract 门禁。当前实现面向本地模块化单体，不宣称已经完成 O6-P 生产级身份基础设施。

## 已实现

- User、WorkspaceMember、Role、Permission；
- Bearer API Token：只持久化 SHA-256 哈希，可撤销，可设置过期时间；
- Workspace 级 RBAC：`admin`、`operator`、`reviewer`、`developer`、`auditor`；
- API 资源授权：Run、ScriptVersion、Preview、Review 和 Project 按所属 Workspace 校验；
- 跨 Workspace 访问返回统一 404，不泄露资源是否存在；
- 本地 Secret Manager：密文持久化、版本号、轮换和完整性校验；
- Audit Event 哈希链：记录 Actor、动作、资源、结果、前序哈希和事件哈希；
- 请求体大小限制和进程内速率限制；
- `/api/v1/auth/bootstrap`、`/api/v1/auth/me`、Token、Workspace Member、Secret 和 Audit API。
- Artifact 读取、CLI 导出/审核/运行和 ToolRegistry 调用授权；
- Workflow publish API/CLI 的 `workflow.publish` 权限。

## 本地启动

默认为了兼容既有离线 CLI，鉴权关闭。启用 O6：

```dotenv
AUTH_ENABLED=true
AUTH_BOOTSTRAP_TOKEN=只在本地环境注入的一次性值
SECRET_MASTER_KEY=只在本地环境注入的本地密钥
MAX_REQUEST_BYTES=1048576
RATE_LIMIT_PER_MINUTE=120
```

使用 `AUTH_BOOTSTRAP_TOKEN` 调用一次 Bootstrap 接口，返回的 API Token 只在响应中显示一次：

```bash
curl -X POST http://127.0.0.1:8000/api/v1/auth/bootstrap \
  -H "X-Bootstrap-Token: ${AUTH_BOOTSTRAP_TOKEN}" \
  -H "Content-Type: application/json" \
  -d '{"email":"owner@example.test","display_name":"Owner","workspace_id":"opc-local","workspace_name":"OPC Local"}'
```

后续请求使用：

```text
Authorization: Bearer awp_...
```

## 角色边界

| 角色 | 主要能力 |
| --- | --- |
| admin | Workspace、成员、Token、Secret 和全部业务操作 |
| operator | 项目输入、运行、导出和运行态控制 |
| reviewer | 读取项目并批准/拒绝审核 |
| developer | 项目运行和 Workflow 发布 |
| auditor | 只读项目、事件、错误和审计 |

## O6-P 明确延期

以下不是当前本地 O6 已完成能力：

- 外部 IdP/OIDC、密码登录、多因素认证；
- TLS 终止和 CSRF 防护；
- Redis/网关级分布式限流；
- 云 KMS、Vault 等生产 Secret Manager；
- 浏览器 Cookie 场景下的 CSRF 防护和外部 IdP/OIDC；
- 脱敏导出和生产安全审计归档；
- 多主机安全运维和长期密钥轮换演练。

本地 Secret codec 只是离线开发适配器；生产部署必须替换为受管 Secret Manager，不应把 `SECRET_MASTER_KEY` 提交到 Git。
