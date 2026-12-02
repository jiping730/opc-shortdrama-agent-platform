# O7-L4 Provider 与质量评测说明

O7-L4 为 O7 评测链路的本地/隔离增强阶段，解决四个问题：模型响应实际报告了多少 Token、配置价格与账单之间偏差多大、调用延迟分布如何、质量是否随模型或 Prompt 版本长期退化。

本阶段不改变 Workflow Runtime 的状态机，不新增数据库迁移、REST API 或 CLI，也不要求 Docker。默认 FakeModel 仍是离线运行方式。门禁使用注入式 SDK 响应验证 Provider Contract，因此不会产生真实网络调用或真实供应商账单。

## 能力边界

| 能力 | 当前实现 | 当前不能声称 |
| --- | --- | --- |
| Provider usage | 官方 Anthropic Adapter 读取响应中的输入、输出和缓存 Token | 已完成真实网络 Provider E2E 或账单 API 对账 |
| Token fallback | 缺少 usage 时使用确定性 UTF-8 字节估算，并标记来源 | 估算等价于供应商 tokenizer |
| 成本 | 按版本化单价计算输入、输出和缓存成本 | 成本等价于实际扣费 |
| 成本校准 | 用调用方提供的估算/账单观察生成可复现校准报告 | 自动获取账单、税费、折扣或供应商月结数据 |
| 延迟 | 模型调用耗时的 p50/p95/p99 及基础摘要 | 生产 SLO、跨主机时钟统一或长期监控 |
| 质量 Baseline | 本地 JSON 保存 Golden Case 的历史质量观察并做回归比较 | 多 Worker 并发写入、远程指标库或生产告警 |

## Provider usage Contract

`agent_platform.providers.ProviderUsageMetadata` 是 Provider 边界的统一 usage 结构：

- `input_tokens`：供应商报告的非缓存输入 Token；
- `output_tokens`：供应商报告的输出 Token；
- `cache_read_input_tokens`：缓存命中读取 Token；
- `cache_creation_input_tokens`：缓存写入 Token；
- `source`：默认 `provider_reported`。

`AnthropicModelAdapter` 从官方 SDK response 的 `usage` 属性读取这些字段，并将其放入 `ProviderCallMetadata.usage`。`InstrumentedModelProvider` 在模型调用完成后优先采用该 usage；响应没有 usage 时才回退到 `deterministic_char_estimate_v1`。每个 `ModelCallMetric` 都保留 `token_source` 和 `pricing_version`，避免把两种口径混在一起。

真实 Provider 使用时，必须显式配置：

```powershell
$env:MODEL_PROVIDER = "anthropic"
$env:ANTHROPIC_MODEL = "your-approved-model"
$env:ANTHROPIC_API_KEY = "inject-at-runtime-only"
py -3.9 -m pip install -e ".[anthropic]"
```

上述配置只说明 Adapter 的接入边界。当前仓库的默认测试不会读取真实 Key，也不会访问网络；生产凭据不得写入 `.env`、Git、测试、报告或导出文件。

## 成本和校准

`EvaluationCostPolicy` 按每 1K Token 的单价计算：

```python
from agent_platform.evaluation import EvaluationCostPolicy

policy = EvaluationCostPolicy(
    currency="USD",
    input_cost_per_1k=1.0,
    output_cost_per_1k=2.0,
    cache_read_input_cost_per_1k=0.5,
    cache_creation_input_cost_per_1k=0.7,
    pricing_version="provider-price-fixture-2026-01",
    pricing_source="approved-pricing-record",
)
```

有任一分项单价时，指标的 `cost_basis` 为 `configured_estimate`；全部单价为零时为 `no_charge`。`pricing_version` 和 `pricing_source` 随 Receipt 输出，便于追溯价格表变更。

当得到脱敏的供应商账单观察或本地账单夹具后，使用 `calibrate_cost()`：

```python
from agent_platform.evaluation import CostObservation, calibrate_cost

report = calibrate_cost(
    "anthropic",
    "provider-price-fixture-2026-01",
    "USD",
    [
        CostObservation(estimated_cost=1.00, billed_cost=1.10),
        CostObservation(estimated_cost=0.50, billed_cost=0.70),
    ],
)
```

报告包含稳定 `calibration_id`、估算总额、账单总额、差额、绝对误差、相对误差和校准倍率。校准输入由调用方负责取得和脱敏；平台不会把账单数据写入默认 Runtime 数据库。

## 延迟分位数

`compute_latency_percentiles()` 对非负毫秒样本排序后采用线性插值，返回 `sample_count`、`minimum_ms`、`mean_ms`、`p50_ms`、`p95_ms`、`p99_ms` 和 `maximum_ms`。Runtime Receipt 将模型调用的延迟摘要放在 `metrics.latency_percentiles`，同时保留总模型耗时和本地 Run 耗时。

少量本地样本只能用于 Contract 和趋势观察，不能作为生产 SLO 结论。正式验收还需要固定采样窗口、并发条件、区域、模型版本和失败请求处理口径。

## 长期质量 Baseline

`QualityBaselineStore` 是无需数据库的本地 JSON Ledger：

```python
from agent_platform.evaluation import QualityBaselineStore

store = QualityBaselineStore(".local/quality-baselines.json")
baseline = store.record(regression_receipt)
comparison = store.compare(current_score, max_quality_regression=0.05)
```

每条 `BaselineObservation` 保留 dataset/case/fingerprint、质量分、Evidence coverage、场景完整率、Fact coverage、模型版本、Prompt 版本和 Receipt ID。Store 按 Receipt ID 去重，汇总均值、最小值、最大值、p50、p95 以及版本集合；当前结果低于历史质量均值超过阈值时返回 `failed`。

Baseline 只接受通过的 Regression Receipt，除非调用方明确传递 `allow_failed=True`。这避免把已知回归污染为正常基线。JSON 写入采用临时文件替换，适合单机本地评测；多进程、远程指标库、锁竞争、告警和保留策略属于后续生产化工作。

## 验收命令

```powershell
py -3.9 -m pytest tests/gates/test_o7_l4_provider_quality_gate.py -q --basetemp=.pytest-tmp-o7-l4
py -3.9 -m pytest tests/gates/test_o7_l1_contract_gate.py tests/gates/test_o7_l2_scorer_gate.py tests/gates/test_o7_l3_runtime_metrics_gate.py -q --basetemp=.pytest-tmp-o7-regression
py -3.9 -m ruff check .
py -3.9 -m ruff format --check .
py -3.9 -m compileall -q agent_platform tests
```

通过这些命令只证明本地/隔离 Contract 正确，不证明真实网络 Provider、生产账单、跨主机延迟或长期生产质量已经验收。
