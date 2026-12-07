# 知界 ZhiJie

知界在 AI Agent 调用工具、访问框架和发出网络请求时检查权限。可信入口为本次任务签发委托，工具守卫核对身份、参数和运行版本，并记录决策、执行与返回结果。资产扫描器可独立使用。

![工具守卫、框架网关和出网网关在调用链中的位置](docs/figures/architecture.svg)

## 快速运行

在 Linux 或 WSL2 的 Python 3.12 环境中，从仓库根目录执行以下命令。示例是一个只需要读取配置文件的服务清单。

```bash
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m defender.assets --source examples/inventory --output build/inventory
python -m pytest -q @tests/public-suite.txt
```

扫描器将资产及关系写入 `build/inventory/assets.json`，将风险发现写入 `build/inventory/findings.jsonl`。

## 代码目录

| 目录 | 用途 |
|---|---|
| [defender/assets](defender/assets) | 静态识别服务、工具、依赖、技能和配置 |
| [defender/guard](defender/guard)、[defender/identity](defender/identity)、[defender/policy](defender/policy) | 检查签名委托、任务授权和具体工具调用 |
| [defender/gateways](defender/gateways)、[defender/contracts](defender/contracts) | 检查框架和出网请求，核对组件及接口版本 |
| [defender/provenance](defender/provenance)、[defender/audit](defender/audit) | 保存跨会话来源标签，记录调用与决策证据 |
| [deploy](deploy) | 可信应用入口与宿主运行版本测量 |
| [evaluation](evaluation) | 核验资产和审计证据，计算任务级指标 |
| [examples](examples)、[tests](tests) | 扫描样例、初始标签和防御回归用例 |

## 本机 HTTP 验证

下面的命令从空标签库开始，用 1 个客户端完成 16 次正常知识查询。脚本会在临时目录运行守卫和只读上游，使用本机回环地址，输出逐请求延迟、审计对账和标签更新数。运行时需要 Linux 的 `/proc` 和本机回环套接字。

```bash
python scripts/benchmark_guard_latency.py --cell "$PWD" examples/labels-empty.json 1 16
```

2026 年 12 月的实验在 10,000 个历史标签、四并发时测得端到端 P95 从 594.9 ms 降到 104.3 ms。其他负载、长尾和测量边界见[性能结果](docs/performance.md)。组件间的证据关联见[架构图说明](docs/figures/README.md)。

2026 年 10 月的竞赛版本另有两轮容器业务记录。每轮均检出 80 个测试样例，完成 5,120 项正常任务，正常请求误拒为 0。在同版本的配对实验中，80 个固定样例里出现可观测危害的数量从影子轮的 69 个降到执行轮的 0 个。这些数据对应当时的靶场、样例与可观测效果。
