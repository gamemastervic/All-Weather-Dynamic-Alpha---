# config/settings.py

# 1. 资产标的 (使用美股ETF作为代理，方便获取数据)
ASSETS = {
    'STOCK': 'SPY',       # 标普500
    'BOND_LONG': 'TLT',   # 20年+美债 (长久期，对衰退敏感)
    'BOND_MID': 'IEF',    # 7-10年美债 (中期久期，分散利率风险)
    'GOLD': 'GLD',        # 黄金
    'BTC': 'BTC-USD',     # 比特币
    'CASH': 'SHV'         # 短债/现金等价物
}

# 2. 宏观数据源 (FRED Codes)
MACRO_TICKERS = {
    'GROWTH': 'INDPRO',   # 工业产出指数 (代表经济增长)
    'INFLATION': 'CPIAUCSL' # CPI消费者物价指数 (代表通胀)
}

# 3. 基准权重 (风险平衡版 v2 - 提高BTC权重，分散债券久期)
BASE_WEIGHTS = {
    'STOCK': 0.28,
    'BOND_LONG': 0.30,
    'BOND_MID': 0.12,
    'GOLD': 0.15,
    'BTC': 0.08,
    'CASH': 0.07
}

# 4. 动态乘数矩阵 (美林时钟逻辑 v2 - 优化BTC乘数，增加债券分级)
# 格式: [股票, 长债, 中债, 黄金, BTC, 现金] 的倍数
REGIME_MULTIPLIERS = {
    'RECOVERY':    {'STOCK': 1.3, 'BOND_LONG': 0.7, 'BOND_MID': 0.9, 'GOLD': 0.8, 'BTC': 1.2, 'CASH': 0.0},
    'OVERHEAT':    {'STOCK': 1.0, 'BOND_LONG': 0.5, 'BOND_MID': 0.7, 'GOLD': 1.3, 'BTC': 1.0, 'CASH': 0.0},
    'STAGFLATION': {'STOCK': 0.5, 'BOND_LONG': 0.8, 'BOND_MID': 1.0, 'GOLD': 1.5, 'BTC': 0.3, 'CASH': 1.0},
    'REFLATION':   {'STOCK': 0.8, 'BOND_LONG': 1.3, 'BOND_MID': 1.2, 'GOLD': 1.2, 'BTC': 0.5, 'CASH': 0.5}
}

# 5. 风控参数
TREND_MA_WINDOW = 150     # 150日均线过滤 (比200日更灵敏)
VOL_TARGET = 0.08         # 目标波动率 8%
REBALANCE_THRESHOLD = 0.05  # 再平衡阈值 5% (避免频繁交易)
MAX_DRAWDOWN_THRESHOLD = -0.12  # 最大回撤控制阈值 -12%

# ========== 动态参数调整配置 ==========
DYNAMIC_ADJUSTMENT_ENABLED = True  # 启用动态调整开关
ADJUSTMENT_MODE = 'conservative'   # 'conservative'(±10%), 'moderate'(±20%), 'aggressive'(±30%)
ADJUSTMENT_FREQUENCY = 'daily'     # 'daily', 'weekly', 'monthly'
PARAM_HISTORY_PATH = 'data/param_history'

# 可调整参数白名单
ADJUSTABLE_PARAMS = [
    'VOL_TARGET',
    'TREND_MA_WINDOW',
    'REBALANCE_THRESHOLD',
    'BASE_WEIGHTS',  # 仅调整权重，不调整 REGIME_MULTIPLIERS
]

# 参数调整驱动因子权重
ADJUSTMENT_DRIVERS = {
    'VOL_TARGET': {
        'vix': 0.5,              # VIX 影响权重 50%
        'realized_vol': 0.3,     # 已实现波动率 30%
        'macro_uncertainty': 0.2 # 宏观不确定性 20%
    },
    'TREND_MA_WINDOW': {
        'market_vol': 0.7,       # 市场波动率 70%
        'trend_clarity': 0.3     # 趋势明确度 30%
    },
    'BASE_WEIGHTS': {
        'macro_regime': 0.6,     # 宏观状态 60%
        'momentum': 0.4          # 动量信号 40%
    }
}