# AWDA - All-Weather Dynamic Alpha

全天候动态 Alpha 资产配置系统

## 项目简介

AWDA 是一个基于宏观经济周期的多资产动态配置策略系统。核心思路借鉴桥水"全天候"策略框架，结合美林时钟进行宏观择时，叠加趋势过滤、波动率目标控制和回撤保护进行风控，实现对股票、债券、黄金、比特币和现金六类资产的动态权重调整。

系统支持两种运行模式：
- **完整回测**：下载真实市场/宏观数据，执行回测并输出当前周期判断和调仓建议
- **演示模式**：使用模拟数据，无需网络即可验证动态参数调整逻辑

## 最新回测结果 (2020-2026)

| 指标 | 数值 |
|------|------|
| 总回报 | 71.17% |
| 年化回报 | 9.16% |
| 年化波动 | 8.14% |
| 夏普比率 | 0.88 |
| 最大回撤 | -15.45% |

## 策略逻辑

### 1. 宏观周期判断（美林时钟）

通过 FRED 获取两个核心宏观指标：

| 指标 | FRED 代码 | 含义 |
|------|-----------|------|
| 经济增长 | INDPRO | 工业产出指数 |
| 通胀水平 | CPIAUCSL | CPI 消费者物价指数 |

将两个指标转为同比变化率，比较当前值与 6 个月前的趋势，划分为四个象限：

| 宏观状态 | 增长趋势 | 通胀趋势 | 利好资产 |
|----------|----------|----------|----------|
| RECOVERY（复苏） | 上升 | 下降 | 股票、BTC |
| OVERHEAT（过热） | 上升 | 上升 | 黄金、商品 |
| STAGFLATION（滞胀） | 下降 | 上升 | 黄金、现金 |
| REFLATION（再通胀） | 下降 | 下降 | 债券 |

### 2. 资产配置

| 资产 | ETF 代理 | 基准权重 |
|------|----------|----------|
| 股票 (STOCK) | SPY | 28% |
| 长期债券 (BOND_LONG) | TLT | 30% |
| 中期债券 (BOND_MID) | IEF | 12% |
| 黄金 (GOLD) | GLD | 15% |
| 比特币 (BTC) | BTC-USD | 8% |
| 现金 (CASH) | SHV | 7% |

### 3. 动态乘数矩阵

根据当前宏观状态，对基准权重施加乘数调整：

| 状态 | STOCK | BOND_LONG | BOND_MID | GOLD | BTC | CASH |
|------|-------|-----------|----------|------|-----|------|
| RECOVERY | 1.3x | 0.7x | 0.9x | 0.8x | 1.2x | 0.0x |
| OVERHEAT | 1.0x | 0.5x | 0.7x | 1.3x | 1.0x | 0.0x |
| STAGFLATION | 0.5x | 0.8x | 1.0x | 1.5x | 0.3x | 1.0x |
| REFLATION | 0.8x | 1.3x | 1.2x | 1.2x | 0.5x | 0.5x |

### 4. 风控层

策略按顺序叠加以下风控机制：

**分级趋势过滤** — 根据价格偏离均线的程度分级调整仓位：
- 偏离 > +5%：满仓 (1.0x)
- 偏离 0~5%：0.85x
- 偏离 -5%~0：0.6x
- 偏离 < -5%：0.3x

**再平衡阈值** — 目标权重偏离前一日权重超过 5% 时才执行调仓，减少交易摩擦。

**波动率目标缩放** — 用过去 60 日实际年化波动率计算缩放因子 `scale = VOL_TARGET / realized_vol`，将风险资产仓位乘以该因子（限制在 0.3~1.5），使组合波动率趋近 8% 目标。

**回撤控制** — 监控组合回撤水平，分级减仓：
- 回撤 > -8%：不干预
- 回撤 -8% ~ -12%：风险资产降至 80%
- 回撤 < -12%：风险资产降至 50%

### 5. 动态参数调整

系统支持根据宏观环境自动调整核心参数（可关闭回退到静态模式）：

| 参数 | 驱动因子 | 调整逻辑 |
|------|----------|----------|
| VOL_TARGET | VIX (50%) + 已实现波动率 (30%) + 宏观不确定性 (20%) | 高波动时降低目标，低波动时提升 |
| TREND_MA_WINDOW | 已实现波动率 | 高波动缩短窗口（快速反应），低波动延长（减少噪音） |
| BASE_WEIGHTS | 增长/通胀/VIX 信号 | 六类资产全部动态调整（详见下表） |
| REBALANCE_THRESHOLD | 趋势强度 | 强趋势降低阈值（更频繁调仓），弱趋势提高 |

**权重动态调整逻辑：**

| 资产 | 驱动因子 | 关系 |
|------|----------|------|
| STOCK | 增长信号 | 正相关 |
| GOLD | 通胀信号 | 正相关 |
| BOND_LONG | 增长信号 | 负相关（经济放缓时债券走强） |
| BOND_MID | 增长信号 | 弱负相关 |
| BTC | 增长信号 + VIX | 增长正相关，高 VIX 负相关 |

所有参数调整幅度受模式限制：
- conservative: ±10%（推荐）
- moderate: ±20%
- aggressive: ±30%

## 项目结构

```
AWDA_System/
├── config/
│   ├── __init__.py
│   └── settings.py              # 核心配置：资产、权重、乘数、风控参数、驱动因子
├── src/
│   ├── __init__.py
│   ├── data_loader.py           # 数据获取：Yahoo Finance / FRED / VIX
│   ├── signals.py               # 信号生成：宏观周期、趋势过滤
│   ├── strategy.py              # 策略引擎：仓位计算、波动率缩放、回撤控制
│   ├── dynamic_params.py        # 动态参数管理器：参数自动调整、可视化、历史记录
│   └── utils.py                 # 工具函数：归一化、验证、Z-score、波动率计算
├── tests/
│   ├── __init__.py
│   └── test_dynamic_params.py   # 单元测试
├── main.py                      # 主程序（完整回测 + 周期报告 + 调仓建议）
├── demo_dynamic_params.py       # 演示脚本（模拟数据，无需网络）
├── requirements.txt             # 依赖库
└── README.md
```

## 环境要求

- Python 3.11+
- 需要能访问 Yahoo Finance 和 FRED（国内用户需配置代理）

## 安装与运行

### 1. 安装依赖

```bash
pip install -r requirements.txt
```

### 2. 配置代理（国内用户）

确保 Clash 等代理工具已开启，默认端口 7890。如端口不同，修改 `src/data_loader.py` 中的代理地址：

```python
os.environ['HTTP_PROXY'] = 'http://127.0.0.1:7890'
os.environ['HTTPS_PROXY'] = 'http://127.0.0.1:7890'
```

如不需要代理（海外网络），注释掉这两行即可。

### 3. 运行

**演示模式（无需网络）**
```bash
cd AWDA_System
python demo_dynamic_params.py
```

**完整回测（需要网络）**
```bash
cd AWDA_System
python main.py
```

### 输出示例

```
=== 策略回测结果 ===
总回报: 71.17%
年化回报: 9.16%
年化波动: 8.14%
夏普比率: 0.88
最大回撤: -15.45%

=== 宏观周期统计 (回测期间) ===
  REFLATION: 398 天 (25.9%)
  RECOVERY: 279 天 (18.2%)
  OVERHEAT: 272 天 (17.7%)
  STAGFLATION: 168 天 (10.9%)

=== 当前宏观状态: RECOVERY ===
当前推荐配置:
  STOCK: 34.1%
  BOND_LONG: 19.6%
  BOND_MID: 10.1%
  GOLD: 13.2%
  BTC: 3.1%
  CASH: 19.8%
```

同时生成：
- matplotlib 窗口：净值曲线 + 六类资产仓位堆叠图
- `data/param_history/` 目录：参数演化图、宏观-参数关联图、参数历史 JSON/CSV

## 配置说明

### 动态参数开关

编辑 `config/settings.py`:

```python
DYNAMIC_ADJUSTMENT_ENABLED = True   # 启用动态调整
DYNAMIC_ADJUSTMENT_ENABLED = False  # 回退到静态模式
```

### 调整模式

```python
ADJUSTMENT_MODE = 'conservative'  # ±10% (推荐)
ADJUSTMENT_MODE = 'moderate'      # ±20%
ADJUSTMENT_MODE = 'aggressive'    # ±30%
```

### 驱动因子权重

```python
ADJUSTMENT_DRIVERS = {
    'VOL_TARGET': {
        'vix': 0.5,              # VIX 影响权重 50%
        'realized_vol': 0.3,     # 已实现波动率 30%
        'macro_uncertainty': 0.2 # 宏观不确定性 20%
    },
    'TREND_MA_WINDOW': {
        'market_vol': 0.7,
        'trend_clarity': 0.3
    },
    'BASE_WEIGHTS': {
        'macro_regime': 0.6,
        'momentum': 0.4
    }
}
```

### 手动覆盖参数

```python
from src.dynamic_params import DynamicParameterManager

param_manager = DynamicParameterManager(...)

# 设置手动覆盖（30天后过期）
param_manager.set_manual_override('VOL_TARGET', 0.06, expiry_days=30)

# 清除覆盖
param_manager.clear_manual_override('VOL_TARGET')
```

## 参数调优方向

- `BASE_WEIGHTS` — 各资产基准权重比例
- `REGIME_MULTIPLIERS` — 各状态乘数强度
- `TREND_MA_WINDOW` — 趋势过滤均线窗口（默认 150 日）
- `VOL_TARGET` — 组合目标波动率（默认 8%）
- `REBALANCE_THRESHOLD` — 再平衡阈值（默认 5%）
- `MAX_DRAWDOWN_THRESHOLD` — 回撤保护触发点（默认 -12%）
- `signals.py` 中的宏观趋势比较周期（当前 6 个月 `diff(6)`）
- `signals.py` 中趋势过滤的偏离度阈值（当前 ±5%）

## 数据来源

| 数据类型 | 来源 | 说明 |
|----------|------|------|
| 市场行情 | Yahoo Finance | SPY, TLT, IEF, GLD, BTC-USD, SHV 日收盘价 |
| 宏观数据 | FRED | INDPRO (工业产出), CPIAUCSL (CPI) |
| 波动率 | Yahoo Finance | ^VIX 波动率指数 |

## 故障排查

**Yahoo Finance 下载失败 (Too Many Requests)** — 系统会自动递增等待重试（最多 5 次）。如仍失败，等待 30 分钟后重试，或使用演示脚本。

**中文字体警告** — matplotlib 的 CJK 字体缺失警告，不影响数据和图表生成。

**缺少依赖** — `pip install -r requirements.txt`
