# demo_dynamic_params.py
# 使用模拟数据演示动态参数调整功能

import pandas as pd
import numpy as np
from src.dynamic_params import DynamicParameterManager
from config import settings

print("=" * 60)
print("AWDA 动态参数调整系统 - 演示")
print("=" * 60)

# 1. 生成模拟数据
print("\n[1/5] 生成模拟市场数据...")
dates = pd.date_range('2024-01-01', '2025-02-11', freq='D')
np.random.seed(42)

# 模拟市场数据
market_data = pd.DataFrame({
    'STOCK': 100 + np.random.randn(len(dates)).cumsum() * 2,
    'BOND_LONG': 100 + np.random.randn(len(dates)).cumsum() * 0.5,
    'BOND_MID': 100 + np.random.randn(len(dates)).cumsum() * 0.3,
    'GOLD': 100 + np.random.randn(len(dates)).cumsum() * 1.5,
    'BTC': 100 + np.random.randn(len(dates)).cumsum() * 5,
    'CASH': pd.Series([100] * len(dates), index=dates)
}, index=dates)

# 模拟宏观数据（月频）
macro_dates = pd.date_range('2024-01-01', '2025-02-11', freq='ME')
macro_data = pd.DataFrame({
    'GROWTH': np.random.randn(len(macro_dates)) * 0.02 + 0.03,  # 平均3%增长
    'INFLATION': np.random.randn(len(macro_dates)) * 0.01 + 0.025  # 平均2.5%通胀
}, index=macro_dates)

# 模拟VIX数据
vix_data = pd.Series(
    15 + np.random.randn(len(dates)) * 5,  # VIX均值15，波动5
    index=dates,
    name='VIX'
)
vix_data = vix_data.clip(lower=10, upper=40)  # 限制在合理范围

print(f"  市场数据: {len(market_data)} 天")
print(f"  宏观数据: {len(macro_data)} 个月")
print(f"  VIX数据: {len(vix_data)} 天")

# 2. 初始化动态参数管理器
print("\n[2/5] 初始化动态参数管理器...")
base_params = {
    'VOL_TARGET': settings.VOL_TARGET,
    'TREND_MA_WINDOW': settings.TREND_MA_WINDOW,
    'BASE_WEIGHTS': settings.BASE_WEIGHTS.copy(),
    'REGIME_MULTIPLIERS': settings.REGIME_MULTIPLIERS.copy(),
    'REBALANCE_THRESHOLD': settings.REBALANCE_THRESHOLD,
    'MAX_DRAWDOWN_THRESHOLD': settings.MAX_DRAWDOWN_THRESHOLD,
    'ADJUSTMENT_DRIVERS': settings.ADJUSTMENT_DRIVERS
}

param_manager = DynamicParameterManager(
    base_params=base_params,
    macro_data=macro_data,
    market_data=market_data,
    vix_data=vix_data,
    adjustment_mode='conservative',
    history_path='data/demo_param_history'
)

# 3. 生成动态参数时间序列
print("\n[3/5] 生成动态参数时间序列...")
dynamic_params_ts = param_manager.get_adjusted_params_timeseries()

print(f"  参数时间序列长度: {len(dynamic_params_ts)} 天")
print(f"  参数列: {list(dynamic_params_ts.columns)}")

# 4. 展示参数调整统计
print("\n[4/5] 参数调整统计:")
print("-" * 60)
print(f"VOL_TARGET:")
print(f"  基准值: {base_params['VOL_TARGET']:.4f}")
print(f"  调整后均值: {dynamic_params_ts['VOL_TARGET'].mean():.4f}")
print(f"  调整后最小: {dynamic_params_ts['VOL_TARGET'].min():.4f}")
print(f"  调整后最大: {dynamic_params_ts['VOL_TARGET'].max():.4f}")
print(f"  变化幅度: {(dynamic_params_ts['VOL_TARGET'].max() / base_params['VOL_TARGET'] - 1) * 100:.1f}%")

print(f"\nTREND_MA_WINDOW:")
print(f"  基准值: {base_params['TREND_MA_WINDOW']}")
print(f"  调整后均值: {dynamic_params_ts['TREND_MA_WINDOW'].mean():.0f}")
print(f"  调整后最小: {dynamic_params_ts['TREND_MA_WINDOW'].min():.0f}")
print(f"  调整后最大: {dynamic_params_ts['TREND_MA_WINDOW'].max():.0f}")
print(f"  变化幅度: {(dynamic_params_ts['TREND_MA_WINDOW'].max() / base_params['TREND_MA_WINDOW'] - 1) * 100:.1f}%")

print(f"\nREBALANCE_THRESHOLD:")
print(f"  基准值: {base_params['REBALANCE_THRESHOLD']:.4f}")
print(f"  调整后均值: {dynamic_params_ts['REBALANCE_THRESHOLD'].mean():.4f}")
print(f"  调整后最小: {dynamic_params_ts['REBALANCE_THRESHOLD'].min():.4f}")
print(f"  调整后最大: {dynamic_params_ts['REBALANCE_THRESHOLD'].max():.4f}")

# 5. 生成可视化
print("\n[5/5] 生成参数演化可视化...")
param_manager.visualize_parameter_evolution(save_path='data/demo_param_history/demo_param_evolution.png')
param_manager.visualize_macro_parameter_relationship(save_path='data/demo_param_history/demo_macro_param_corr.png')

# 6. 保存参数历史
param_manager.save_history()

print("\n" + "=" * 60)
print("演示完成!")
print("=" * 60)
print("\n生成的文件:")
print("  1. data/demo_param_history/demo_param_evolution.png - 参数演化图")
print("  2. data/demo_param_history/demo_macro_param_corr.png - 宏观-参数关联图")
print("  3. data/demo_param_history/param_history.json - 参数历史记录")
print("  4. data/demo_param_history/param_timeseries.csv - 参数时间序列")

# 7. 展示最近5天的参数值
print("\n最近5天的动态参数:")
print("-" * 60)
recent_params = dynamic_params_ts.tail(5)[['VOL_TARGET', 'TREND_MA_WINDOW', 'REBALANCE_THRESHOLD']]
print(recent_params.to_string())

print("\n提示:")
print("  - 所有参数变化都限制在 +/-10% 范围内（保守模式）")
print("  - 参数根据 VIX、已实现波动率、增长和通胀信号每日调整")
print("  - 可通过修改 config/settings.py 中的 ADJUSTMENT_MODE 调整激进程度")
