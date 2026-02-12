# src/dynamic_params.py
# 动态参数管理器 - 根据宏观数据自动调整策略参数

import pandas as pd
import numpy as np
import json
import os
from datetime import datetime, timedelta
from pathlib import Path
import matplotlib.pyplot as plt
import matplotlib.dates as mdates

from src.utils import (
    normalize_weights,
    validate_parameter,
    clip_adjustment_factor,
    calculate_rolling_zscore,
    calculate_realized_volatility,
    calculate_trend_strength,
    safe_dict_to_str,
    safe_str_to_dict
)


class DynamicParameterManager:
    """
    动态参数管理器

    根据宏观数据（GDP增长、通胀、VIX等）每日调整策略参数
    - 保守调整：±10%范围内
    - 支持参数历史记录、可视化、敏感性分析、手动覆盖
    """

    def __init__(self, base_params, macro_data, market_data, vix_data=None,
                 adjustment_mode='conservative', history_path='data/param_history'):
        """
        初始化动态参数管理器

        参数:
            base_params: 基准参数字典（从settings.py读取）
                {
                    'VOL_TARGET': 0.08,
                    'TREND_MA_WINDOW': 150,
                    'BASE_WEIGHTS': {'STOCK': 0.28, ...},
                    'REGIME_MULTIPLIERS': {...},
                    'REBALANCE_THRESHOLD': 0.05,
                    'MAX_DRAWDOWN_THRESHOLD': -0.12
                }
            macro_data: 宏观数据DataFrame（GROWTH, INFLATION列）
            market_data: 市场数据DataFrame（各资产价格列）
            vix_data: VIX波动率指数Series（可选）
            adjustment_mode: 调整模式 'conservative'(±10%), 'moderate'(±20%), 'aggressive'(±30%)
            history_path: 参数历史存储路径
        """
        self.base_params = base_params
        self.macro_data = macro_data
        self.market_data = market_data
        self.vix_data = vix_data
        self.adjustment_mode = adjustment_mode
        self.history_path = Path(history_path)

        # 创建历史记录目录
        self.history_path.mkdir(parents=True, exist_ok=True)

        # 初始化历史记录
        self.history = {}  # {date_str: {base_params, adjustment_signals, adjusted_params, manual_overrides}}
        self.manual_overrides = {}  # {param_name: {'value': x, 'set_date': date, 'expiry_date': date}}

        # 尝试加载历史记录
        self.load_history()

        print(f"动态参数管理器初始化完成 (模式: {adjustment_mode})")

    def calculate_adjustment_signals(self, date):
        """
        基于宏观指标计算当日参数调整信号

        驱动逻辑：
        - GDP增长率（INDPRO同比）影响 BASE_WEIGHTS['STOCK']
        - 通胀率（CPI同比）影响 BASE_WEIGHTS['GOLD']
        - VIX波动率影响 VOL_TARGET 和 TREND_MA_WINDOW
        - 市场趋势强度影响 REBALANCE_THRESHOLD

        参数:
            date: 日期（字符串或Timestamp）

        返回:
            调整信号字典 {
                'growth_signal': float,
                'inflation_signal': float,
                'vix_signal': float,
                'realized_vol_signal': float,
                'trend_strength_signal': float
            }
        """
        date = pd.to_datetime(date)
        signals = {}

        # 1. 计算增长信号（基于宏观数据）
        if date in self.macro_data.index and 'GROWTH' in self.macro_data.columns:
            growth_series = self.macro_data['GROWTH'].loc[:date]
            if len(growth_series) > 6:
                growth_ma_6m = growth_series.iloc[-6:].mean()
                current_growth = growth_series.iloc[-1]
                growth_std = growth_series.std()
                if growth_std > 1e-6:
                    signals['growth_signal'] = (current_growth - growth_ma_6m) / growth_std
                else:
                    signals['growth_signal'] = 0.0
            else:
                signals['growth_signal'] = 0.0
        else:
            signals['growth_signal'] = 0.0

        # 2. 计算通胀信号
        if date in self.macro_data.index and 'INFLATION' in self.macro_data.columns:
            inflation_series = self.macro_data['INFLATION'].loc[:date]
            if len(inflation_series) > 6:
                inflation_ma_6m = inflation_series.iloc[-6:].mean()
                current_inflation = inflation_series.iloc[-1]
                inflation_std = inflation_series.std()
                if inflation_std > 1e-6:
                    signals['inflation_signal'] = (current_inflation - inflation_ma_6m) / inflation_std
                else:
                    signals['inflation_signal'] = 0.0
            else:
                signals['inflation_signal'] = 0.0
        else:
            signals['inflation_signal'] = 0.0

        # 3. 计算VIX信号（如果提供）
        if self.vix_data is not None and date in self.vix_data.index:
            vix = self.vix_data.loc[date]
            # VIX标准化：15为中性值，>15波动率高，<15波动率低
            signals['vix_signal'] = (vix - 15) / 20
        else:
            signals['vix_signal'] = 0.0

        # 4. 计算已实现波动率信号
        market_returns = self.market_data.pct_change()
        if date in market_returns.index:
            # 计算组合收益率（等权重简化）
            portfolio_ret = market_returns.loc[:date].mean(axis=1)
            if len(portfolio_ret) >= 60:
                realized_vol = calculate_realized_volatility(portfolio_ret, window=60, annualize=True)
                current_vol = realized_vol.iloc[-1]
                # 8%作为目标波动率
                signals['realized_vol_signal'] = (current_vol - 0.08) / 0.04
            else:
                signals['realized_vol_signal'] = 0.0
        else:
            signals['realized_vol_signal'] = 0.0

        # 5. 计算趋势强度信号
        if date in self.market_data.index:
            # 计算各资产价格相对均线的偏离度
            deviations = []
            for col in self.market_data.columns:
                if col != 'CASH':  # 排除现金
                    prices = self.market_data[col].loc[:date]
                    if len(prices) >= 200:
                        ma_200 = prices.rolling(200).mean()
                        deviation = (prices / ma_200 - 1).iloc[-1]
                        if not np.isnan(deviation):
                            deviations.append(abs(deviation))

            if deviations:
                signals['trend_strength_signal'] = np.mean(deviations)
            else:
                signals['trend_strength_signal'] = 0.0
        else:
            signals['trend_strength_signal'] = 0.0

        return signals

    def adjust_parameters(self, date, override_params=None):
        """
        执行参数调整

        参数:
            date: 日期
            override_params: 手动覆盖参数字典（可选）

        返回:
            调整后的参数字典
        """
        date = pd.to_datetime(date)
        date_str = date.strftime('%Y-%m-%d')

        # 获取调整信号
        signals = self.calculate_adjustment_signals(date)

        # 初始化调整后的参数（深拷贝基准参数）
        adjusted_params = {
            'VOL_TARGET': self.base_params['VOL_TARGET'],
            'TREND_MA_WINDOW': self.base_params['TREND_MA_WINDOW'],
            'BASE_WEIGHTS': self.base_params['BASE_WEIGHTS'].copy(),
            'REGIME_MULTIPLIERS': self.base_params.get('REGIME_MULTIPLIERS', {}).copy(),
            'REBALANCE_THRESHOLD': self.base_params['REBALANCE_THRESHOLD'],
            'MAX_DRAWDOWN_THRESHOLD': self.base_params.get('MAX_DRAWDOWN_THRESHOLD', -0.12)
        }

        # 1. 调整VOL_TARGET（基于VIX、已实现波动率、宏观不确定性）
        drivers = self.base_params.get('ADJUSTMENT_DRIVERS', {})
        vol_drivers = drivers.get('VOL_TARGET', {'vix': 0.5, 'realized_vol': 0.3, 'macro_uncertainty': 0.2})
        vix_weight = vol_drivers.get('vix', 0.5)
        realized_vol_weight = vol_drivers.get('realized_vol', 0.3)
        macro_uncertainty_weight = vol_drivers.get('macro_uncertainty', 0.2)

        # 宏观不确定性信号：增长和通胀信号绝对值的平均
        macro_uncertainty_signal = (abs(signals['growth_signal']) + abs(signals['inflation_signal'])) / 2

        vol_adjustment = 1 - 0.1 * (
            vix_weight * signals['vix_signal'] +
            realized_vol_weight * signals['realized_vol_signal'] +
            macro_uncertainty_weight * macro_uncertainty_signal
        )
        vol_adjustment = clip_adjustment_factor(vol_adjustment, self.adjustment_mode)
        adjusted_params['VOL_TARGET'] = self.base_params['VOL_TARGET'] * vol_adjustment

        # 验证参数合理性
        if not validate_parameter('VOL_TARGET', adjusted_params['VOL_TARGET']):
            adjusted_params['VOL_TARGET'] = self.base_params['VOL_TARGET']

        # 2. 调整TREND_MA_WINDOW（基于市场波动率）
        # 高波动时缩短窗口（快速反应），低波动时延长窗口（减少噪音）
        realized_vol_signal = signals['realized_vol_signal']
        if realized_vol_signal > 0.7:  # 高波动
            window_adjustment = 0.9
        elif realized_vol_signal < -0.7:  # 低波动
            window_adjustment = 1.1
        else:  # 正常波动
            window_adjustment = 1.0

        window_adjustment = clip_adjustment_factor(window_adjustment, self.adjustment_mode)
        adjusted_params['TREND_MA_WINDOW'] = int(self.base_params['TREND_MA_WINDOW'] * window_adjustment)

        if not validate_parameter('TREND_MA_WINDOW', adjusted_params['TREND_MA_WINDOW']):
            adjusted_params['TREND_MA_WINDOW'] = self.base_params['TREND_MA_WINDOW']

        # 3. 调整BASE_WEIGHTS（基于宏观增长、通胀、VIX）
        growth_signal = np.clip(signals['growth_signal'], -2, 2)
        inflation_signal = np.clip(signals['inflation_signal'], -2, 2)
        vix_signal = np.clip(signals.get('vix_signal', 0), -2, 2)

        # 复制基准权重
        base = self.base_params['BASE_WEIGHTS']
        new_weights = base.copy()

        # 增长信号影响股票权重（正相关）
        if 'STOCK' in new_weights:
            stock_adjustment = 1 + 0.05 * growth_signal
            stock_adjustment = clip_adjustment_factor(stock_adjustment, self.adjustment_mode)
            new_weights['STOCK'] = base['STOCK'] * stock_adjustment

        # 通胀信号影响黄金权重（正相关）
        if 'GOLD' in new_weights:
            gold_adjustment = 1 + 0.05 * inflation_signal
            gold_adjustment = clip_adjustment_factor(gold_adjustment, self.adjustment_mode)
            new_weights['GOLD'] = base['GOLD'] * gold_adjustment

        # 增长信号影响长债权重（负相关：经济放缓时债券走强）
        if 'BOND_LONG' in new_weights:
            bond_long_adjustment = 1 - 0.05 * growth_signal
            bond_long_adjustment = clip_adjustment_factor(bond_long_adjustment, self.adjustment_mode)
            new_weights['BOND_LONG'] = base['BOND_LONG'] * bond_long_adjustment

        # 增长信号影响中债权重（弱负相关）
        if 'BOND_MID' in new_weights:
            bond_mid_adjustment = 1 - 0.03 * growth_signal
            bond_mid_adjustment = clip_adjustment_factor(bond_mid_adjustment, self.adjustment_mode)
            new_weights['BOND_MID'] = base['BOND_MID'] * bond_mid_adjustment

        # BTC：增长正相关，高VIX负相关（风险资产）
        if 'BTC' in new_weights:
            btc_adjustment = 1 + 0.04 * growth_signal - 0.03 * np.clip(vix_signal, 0, 2)
            btc_adjustment = clip_adjustment_factor(btc_adjustment, self.adjustment_mode)
            new_weights['BTC'] = base['BTC'] * btc_adjustment

        # 归一化权重
        new_weights = normalize_weights(new_weights)
        adjusted_params['BASE_WEIGHTS'] = new_weights

        # 4. 调整REBALANCE_THRESHOLD（基于趋势强度）
        trend_strength = signals['trend_strength_signal']
        if trend_strength > 0.1:  # 强趋势
            threshold_adjustment = 0.9  # 降低阈值，更频繁调仓
        elif trend_strength < 0.05:  # 弱趋势
            threshold_adjustment = 1.1  # 提高阈值，减少交易
        else:
            threshold_adjustment = 1.0

        threshold_adjustment = clip_adjustment_factor(threshold_adjustment, self.adjustment_mode)
        adjusted_params['REBALANCE_THRESHOLD'] = self.base_params['REBALANCE_THRESHOLD'] * threshold_adjustment

        if not validate_parameter('REBALANCE_THRESHOLD', adjusted_params['REBALANCE_THRESHOLD']):
            adjusted_params['REBALANCE_THRESHOLD'] = self.base_params['REBALANCE_THRESHOLD']

        # 5. 应用手动覆盖
        active_overrides = self.get_active_overrides(date)
        for param_name, override_info in active_overrides.items():
            if param_name in adjusted_params:
                adjusted_params[param_name] = override_info['value']

        # 保存到历史记录
        self.history[date_str] = {
            'base_params': self.base_params.copy(),
            'adjustment_signals': signals,
            'adjusted_params': adjusted_params.copy(),
            'manual_overrides': {k: v['value'] for k, v in active_overrides.items()}
        }

        return adjusted_params

    def get_adjusted_params_timeseries(self):
        """
        获取整个回测期间的参数时间序列

        返回:
            DataFrame (index=日期, columns=参数名)
        """
        if not hasattr(self.market_data, 'index'):
            raise ValueError("market_data必须是带有日期索引的DataFrame")

        print("正在生成参数时间序列...")
        all_dates = self.market_data.index

        params_list = []
        for date in all_dates:
            adjusted = self.adjust_parameters(date)

            # 将参数展开为平面字典（用于DataFrame）
            flat_params = {
                'VOL_TARGET': adjusted['VOL_TARGET'],
                'TREND_MA_WINDOW': adjusted['TREND_MA_WINDOW'],
                'REBALANCE_THRESHOLD': adjusted['REBALANCE_THRESHOLD'],
                'MAX_DRAWDOWN_THRESHOLD': adjusted.get('MAX_DRAWDOWN_THRESHOLD', -0.12),
                # 权重和乘数存储为JSON字符串
                'BASE_WEIGHTS': safe_dict_to_str(adjusted['BASE_WEIGHTS']),
                'REGIME_MULTIPLIERS': safe_dict_to_str(adjusted.get('REGIME_MULTIPLIERS', {}))
            }
            params_list.append(flat_params)

        params_ts = pd.DataFrame(params_list, index=all_dates)
        print(f"参数时间序列生成完成：{len(params_ts)} 天")

        return params_ts

    def save_history(self):
        """保存参数历史到JSON和CSV"""
        # 保存JSON格式（完整记录）
        json_path = self.history_path / 'param_history.json'
        with open(json_path, 'w', encoding='utf-8') as f:
            # 转换numpy类型为Python原生类型
            history_serializable = {}
            for date_str, record in self.history.items():
                history_serializable[date_str] = self._make_serializable(record)

            json.dump(history_serializable, f, indent=2, ensure_ascii=False)

        # 保存CSV格式（时间序列）
        if self.history:
            records = []
            for date_str, record in sorted(self.history.items()):
                adjusted = record['adjusted_params']
                flat_record = {
                    'date': date_str,
                    'VOL_TARGET': adjusted['VOL_TARGET'],
                    'TREND_MA_WINDOW': adjusted['TREND_MA_WINDOW'],
                    'REBALANCE_THRESHOLD': adjusted['REBALANCE_THRESHOLD'],
                    'has_manual_override': len(record['manual_overrides']) > 0
                }

                # 添加权重信息
                if 'BASE_WEIGHTS' in adjusted:
                    for asset, weight in adjusted['BASE_WEIGHTS'].items():
                        flat_record[f'WEIGHT_{asset}'] = weight

                records.append(flat_record)

            df = pd.DataFrame(records)
            csv_path = self.history_path / 'param_timeseries.csv'
            df.to_csv(csv_path, index=False)

        print(f"参数历史已保存到: {self.history_path}")

    def _make_serializable(self, obj):
        """递归转换numpy类型为Python原生类型（用于JSON序列化）"""
        if isinstance(obj, dict):
            return {k: self._make_serializable(v) for k, v in obj.items()}
        elif isinstance(obj, (list, tuple)):
            return [self._make_serializable(item) for item in obj]
        elif isinstance(obj, (np.integer, np.int64, np.int32)):
            return int(obj)
        elif isinstance(obj, (np.floating, np.float64, np.float32)):
            return float(obj)
        elif isinstance(obj, np.ndarray):
            return obj.tolist()
        elif pd.isna(obj):
            return None
        else:
            return obj

    def load_history(self):
        """从本地加载历史记录"""
        json_path = self.history_path / 'param_history.json'

        if json_path.exists():
            with open(json_path, 'r', encoding='utf-8') as f:
                self.history = json.load(f)
            print(f"已加载 {len(self.history)} 条参数历史记录")
        else:
            print("未找到历史记录文件，将创建新记录")

    def set_manual_override(self, param_name, value, expiry_days=30):
        """
        手动覆盖参数

        参数:
            param_name: 参数名（如 'VOL_TARGET'）
            value: 覆盖值
            expiry_days: 过期天数（None表示永久）
        """
        if not validate_parameter(param_name, value):
            print(f"警告：参数 {param_name}={value} 超出合理范围，可能导致策略异常")

        self.manual_overrides[param_name] = {
            'value': value,
            'set_date': datetime.now(),
            'expiry_date': datetime.now() + timedelta(days=expiry_days) if expiry_days else None
        }

        print(f"已设置手动覆盖：{param_name} = {value} (过期: {expiry_days}天后)")

    def clear_manual_override(self, param_name):
        """清除手动覆盖"""
        if param_name in self.manual_overrides:
            del self.manual_overrides[param_name]
            print(f"已清除手动覆盖：{param_name}")
        else:
            print(f"未找到手动覆盖：{param_name}")

    def get_active_overrides(self, date=None):
        """
        获取当前生效的手动覆盖列表

        参数:
            date: 检查日期（默认为当前日期）

        返回:
            活跃覆盖字典
        """
        if date is None:
            check_date = datetime.now()
        else:
            check_date = pd.to_datetime(date).to_pydatetime()

        active = {}
        for param_name, override_info in self.manual_overrides.items():
            expiry_date = override_info['expiry_date']
            if expiry_date is None or check_date <= expiry_date:
                active[param_name] = override_info

        return active

    def visualize_parameter_evolution(self, save_path=None):
        """
        生成参数演化图表（多子图布局）

        参数:
            save_path: 保存路径（默认保存到 history_path/param_evolution.png）
        """
        if not self.history:
            print("无历史记录，请先运行 get_adjusted_params_timeseries()")
            return

        if save_path is None:
            save_path = self.history_path / 'param_evolution.png'

        # 提取时间序列数据
        dates = []
        vol_targets = []
        trend_windows = []
        rebalance_thresholds = []
        manual_override_dates = []

        for date_str in sorted(self.history.keys()):
            record = self.history[date_str]
            dates.append(pd.to_datetime(date_str))
            adjusted = record['adjusted_params']

            vol_targets.append(adjusted['VOL_TARGET'])
            trend_windows.append(adjusted['TREND_MA_WINDOW'])
            rebalance_thresholds.append(adjusted['REBALANCE_THRESHOLD'])

            if record['manual_overrides']:
                manual_override_dates.append(pd.to_datetime(date_str))

        # 创建图表
        fig, axes = plt.subplots(3, 1, figsize=(14, 10))
        fig.suptitle('AWDA Dynamic Parameter Evolution', fontsize=16, fontweight='bold')

        # 子图1：VOL_TARGET
        axes[0].plot_date(dates, vol_targets, '-', label='VOL_TARGET', color='blue', linewidth=1.5)
        axes[0].axhline(self.base_params['VOL_TARGET'], color='red', linestyle='--',
                       label=f'基准值 ({self.base_params["VOL_TARGET"]:.3f})')
        axes[0].fill_between(dates,
                            self.base_params['VOL_TARGET'] * 0.9,
                            self.base_params['VOL_TARGET'] * 1.1,
                            alpha=0.2, color='gray', label='±10%区间')
        axes[0].set_ylabel('VOL_TARGET')
        axes[0].legend(loc='upper left')
        axes[0].grid(True, alpha=0.3)

        # 子图2：TREND_MA_WINDOW
        axes[1].plot_date(dates, trend_windows, '-', label='TREND_MA_WINDOW', color='green', linewidth=1.5)
        axes[1].axhline(self.base_params['TREND_MA_WINDOW'], color='red', linestyle='--',
                       label=f'基准值 ({self.base_params["TREND_MA_WINDOW"]})')
        axes[1].fill_between(dates,
                            self.base_params['TREND_MA_WINDOW'] * 0.9,
                            self.base_params['TREND_MA_WINDOW'] * 1.1,
                            alpha=0.2, color='gray', label='±10%区间')
        axes[1].set_ylabel('TREND_MA_WINDOW (天)')
        axes[1].legend(loc='upper left')
        axes[1].grid(True, alpha=0.3)

        # 子图3：REBALANCE_THRESHOLD
        axes[2].plot_date(dates, rebalance_thresholds, '-', label='REBALANCE_THRESHOLD', color='orange', linewidth=1.5)
        axes[2].axhline(self.base_params['REBALANCE_THRESHOLD'], color='red', linestyle='--',
                       label=f'基准值 ({self.base_params["REBALANCE_THRESHOLD"]:.3f})')
        axes[2].fill_between(dates,
                            self.base_params['REBALANCE_THRESHOLD'] * 0.9,
                            self.base_params['REBALANCE_THRESHOLD'] * 1.1,
                            alpha=0.2, color='gray', label='±10%区间')
        axes[2].set_ylabel('REBALANCE_THRESHOLD')
        axes[2].set_xlabel('日期')
        axes[2].legend(loc='upper left')
        axes[2].grid(True, alpha=0.3)

        # 标注手动覆盖事件
        for ax in axes:
            for override_date in manual_override_dates:
                ax.axvline(override_date, color='red', linestyle=':', alpha=0.5, linewidth=1)

        # 格式化X轴日期
        for ax in axes:
            ax.xaxis.set_major_formatter(mdates.DateFormatter('%Y-%m'))
            ax.xaxis.set_major_locator(mdates.MonthLocator(interval=3))
            plt.setp(ax.xaxis.get_majorticklabels(), rotation=45, ha='right')

        plt.tight_layout()
        plt.savefig(save_path, dpi=150, bbox_inches='tight')
        print(f"参数演化图表已保存：{save_path}")
        plt.close()

    def visualize_macro_parameter_relationship(self, save_path=None):
        """
        生成宏观指标与参数关联图

        参数:
            save_path: 保存路径
        """
        if not self.history:
            print("无历史记录")
            return

        if save_path is None:
            save_path = self.history_path / 'macro_param_correlation.png'

        # 提取数据
        dates = []
        growth_signals = []
        inflation_signals = []
        stock_weights = []
        gold_weights = []

        for date_str in sorted(self.history.keys()):
            record = self.history[date_str]
            dates.append(pd.to_datetime(date_str))

            signals = record['adjustment_signals']
            growth_signals.append(signals.get('growth_signal', 0))
            inflation_signals.append(signals.get('inflation_signal', 0))

            weights = record['adjusted_params']['BASE_WEIGHTS']
            stock_weights.append(weights.get('STOCK', 0))
            gold_weights.append(weights.get('GOLD', 0))

        # 创建双Y轴图表
        fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(14, 10))
        fig.suptitle('宏观指标与参数关联分析', fontsize=16, fontweight='bold')

        # 子图1：增长信号 vs 股票权重
        color = 'tab:blue'
        ax1.set_xlabel('Date')
        ax1.set_ylabel('Growth Signal (Z-score)', color=color)
        ax1.plot_date(dates, growth_signals, '-', color=color, label='Growth Signal', linewidth=1.5)
        ax1.tick_params(axis='y', labelcolor=color)
        ax1.grid(True, alpha=0.3)

        ax1_twin = ax1.twinx()
        color = 'tab:red'
        ax1_twin.set_ylabel('Stock Weight', color=color)
        ax1_twin.plot_date(dates, stock_weights, '--', color=color, label='Stock Weight', linewidth=1.5)
        ax1_twin.tick_params(axis='y', labelcolor=color)

        # 子图2：通胀信号 vs 黄金权重
        color = 'tab:green'
        ax2.set_xlabel('Date')
        ax2.set_ylabel('Inflation Signal (Z-score)', color=color)
        ax2.plot_date(dates, inflation_signals, '-', color=color, label='Inflation Signal', linewidth=1.5)
        ax2.tick_params(axis='y', labelcolor=color)
        ax2.grid(True, alpha=0.3)

        ax2_twin = ax2.twinx()
        color = 'tab:orange'
        ax2_twin.set_ylabel('Gold Weight', color=color)
        ax2_twin.plot_date(dates, gold_weights, '--', color=color, label='Gold Weight', linewidth=1.5)
        ax2_twin.tick_params(axis='y', labelcolor=color)

        # 格式化X轴
        for ax in [ax1, ax2]:
            ax.xaxis.set_major_formatter(mdates.DateFormatter('%Y-%m'))
            ax.xaxis.set_major_locator(mdates.MonthLocator(interval=3))
            plt.setp(ax.xaxis.get_majorticklabels(), rotation=45, ha='right')

        plt.tight_layout()
        plt.savefig(save_path, dpi=150, bbox_inches='tight')
        print(f"宏观-参数关联图已保存：{save_path}")
        plt.close()

    def sensitivity_analysis(self, param_name, range_pct=0.2, steps=10):
        """
        参数敏感性分析

        需要集成回测引擎后才能使用。

        参数:
            param_name: 参数名
            range_pct: 扫描范围（±20%）
            steps: 扫描步数

        返回:
            DataFrame {param_value, annual_return, sharpe, max_dd}
        """
        raise NotImplementedError(
            "sensitivity_analysis requires integration with a backtest engine. "
            "Use StrategyEngine to run full backtests with varied parameters."
        )
