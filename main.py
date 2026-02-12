from src.data_loader import DataLoader
from src.signals import SignalGenerator
from src.strategy import StrategyEngine
from src.dynamic_params import DynamicParameterManager
from config.settings import TREND_MA_WINDOW, DYNAMIC_ADJUSTMENT_ENABLED
from config import settings
import matplotlib.pyplot as plt
import pandas as pd

def run_awda_system():
    # 1. 加载数据（使用更小的日期范围进行测试）
    loader = DataLoader(start_date='2020-01-01', end_date=pd.Timestamp.today().strftime('%Y-%m-%d'))
    market_data = loader.get_market_data()
    macro_data = loader.get_macro_data()
    vix_data = loader.get_volatility_data()  # 【新增】

    # 2. 生成信号
    sig_gen = SignalGenerator(market_data, macro_data)
    regimes = sig_gen.get_macro_regime()

    # 【新增】2.5. 初始化动态参数管理器
    dynamic_params_ts = None
    if DYNAMIC_ADJUSTMENT_ENABLED:
        print("\n=== 启用动态参数调整 ===")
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
            adjustment_mode=settings.ADJUSTMENT_MODE
        )

        # 获取动态参数时间序列
        dynamic_params_ts = param_manager.get_adjusted_params_timeseries()

        # 使用动态趋势窗口的中位数作为初始值
        median_window = int(dynamic_params_ts['TREND_MA_WINDOW'].median())
        trends = sig_gen.get_trend_filter(window=median_window)
    else:
        print("\n=== 使用静态参数 ===")
        trends = sig_gen.get_trend_filter(window=TREND_MA_WINDOW)

    print("\n=== 最近宏观状态 ===")
    print(regimes.tail(5))

    # 3. 执行策略（【修改】传入动态参数）
    strategy = StrategyEngine(
        market_data=market_data,
        regimes=regimes,
        trend_signals=trends,
        dynamic_params=dynamic_params_ts  # 【新增】
    )
    target_weights = strategy.generate_positions()

    # 【新增】3.5. 可视化参数演化和保存历史
    if DYNAMIC_ADJUSTMENT_ENABLED and param_manager:
        print("\n=== 生成参数演化可视化 ===")
        param_manager.visualize_parameter_evolution()
        param_manager.visualize_macro_parameter_relationship()
        param_manager.save_history()
        print(f"参数历史已保存到: {settings.PARAM_HISTORY_PATH}")

    # 4. 简单回测 (Vectorized Backtest)
    asset_returns = market_data.pct_change().dropna()
    # 对齐权重和收益率的时间索引
    common_idx = target_weights.index.intersection(asset_returns.index)
    aligned_weights = target_weights.shift(1).loc[common_idx].dropna()
    aligned_returns = asset_returns.loc[aligned_weights.index]

    portfolio_daily_ret = (aligned_weights * aligned_returns).sum(axis=1)
    cumulative_ret = (1 + portfolio_daily_ret).cumprod()

    if cumulative_ret.empty:
        print("回测数据为空，请检查数据下载是否成功")
        return

    # 5. 可视化结果
    plt.figure(figsize=(12, 8))

    # 绘制净值曲线
    plt.subplot(2, 1, 1)
    plt.plot(cumulative_ret, label='AWDA Strategy')
    plt.title('All-Weather Dynamic Alpha (AWDA) Performance')
    plt.legend()
    plt.grid(True)

    # 绘制仓位变化 (堆叠图)
    plt.subplot(2, 1, 2)
    tw = target_weights.apply(pd.to_numeric, errors='coerce').fillna(0.0)
    asset_cols = [c for c in ['STOCK', 'BOND_LONG', 'BOND_MID', 'GOLD', 'BTC', 'CASH'] if c in tw.columns]
    plt.stackplot(tw.index,
                  *[tw[c] for c in asset_cols],
                  labels=asset_cols, alpha=0.7)
    plt.title('Dynamic Asset Allocation')
    plt.legend(loc='upper left')

    plt.tight_layout()
    plt.show()

    # 6. 输出核心指标
    total_ret = cumulative_ret.iloc[-1] - 1
    annual_ret = portfolio_daily_ret.mean() * 252
    volatility = portfolio_daily_ret.std() * (252**0.5)
    sharpe = (annual_ret - 0.02) / volatility
    max_dd = (cumulative_ret / cumulative_ret.cummax() - 1).min()

    print(f"\n=== 策略回测结果 ===")
    print(f"总回报: {total_ret:.2%}")
    print(f"年化回报: {annual_ret:.2%}")
    print(f"年化波动: {volatility:.2%}")
    print(f"夏普比率: {sharpe:.2f}")
    print(f"最大回撤: {max_dd:.2%}")

    # 7. 宏观周期统计
    daily_regimes = regimes.reindex(market_data.index).ffill()
    print(f"\n=== 宏观周期统计 (回测期间) ===")
    regime_counts = daily_regimes['REGIME'].value_counts()
    for regime, count in regime_counts.items():
        pct = count / len(daily_regimes) * 100
        print(f"  {regime}: {count} 天 ({pct:.1f}%)")

    # 8. 当前状态与推荐配置
    current_regime = daily_regimes['REGIME'].dropna().iloc[-1]
    latest_weights = target_weights.iloc[-1]
    print(f"\n=== 当前宏观状态: {current_regime} ===")
    print("当前推荐配置:")
    for asset in ['STOCK', 'BOND_LONG', 'BOND_MID', 'GOLD', 'BTC', 'CASH']:
        if asset in latest_weights.index:
            print(f"  {asset}: {latest_weights[asset]:.1%}")

if __name__ == "__main__":
    run_awda_system()