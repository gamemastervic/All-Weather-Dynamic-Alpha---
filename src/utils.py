# src/utils.py
# 辅助工具函数模块

import numpy as np
import pandas as pd


def normalize_weights(weights_dict):
    """
    权重归一化，确保总和为1

    参数:
        weights_dict: 资产权重字典 {asset_name: weight}

    返回:
        归一化后的权重字典
    """
    total = sum(weights_dict.values())
    if total == 0:
        # 如果总权重为0，返回原字典
        return weights_dict
    return {k: v / total for k, v in weights_dict.items()}


def validate_parameter(param_name, value):
    """
    参数合理性检查

    验证规则：
    - VOL_TARGET: [0.05, 0.15]
    - TREND_MA_WINDOW: [50, 300]
    - REBALANCE_THRESHOLD: [0.01, 0.15]
    - MAX_DRAWDOWN_THRESHOLD: [-0.30, -0.05]

    参数:
        param_name: 参数名称
        value: 参数值

    返回:
        bool: 参数是否合理
    """
    validators = {
        'VOL_TARGET': lambda x: 0.05 <= x <= 0.15,
        'TREND_MA_WINDOW': lambda x: 50 <= x <= 300,
        'REBALANCE_THRESHOLD': lambda x: 0.01 <= x <= 0.15,
        'MAX_DRAWDOWN_THRESHOLD': lambda x: -0.30 <= x <= -0.05
    }

    validator = validators.get(param_name, lambda x: True)
    return validator(value)


def clip_adjustment_factor(factor, mode='conservative'):
    """
    限制调整因子范围

    调整模式：
    - conservative: [0.9, 1.1] (±10%)
    - moderate: [0.8, 1.2] (±20%)
    - aggressive: [0.7, 1.3] (±30%)

    参数:
        factor: 原始调整因子
        mode: 调整模式 ('conservative', 'moderate', 'aggressive')

    返回:
        限制后的调整因子
    """
    ranges = {
        'conservative': (0.9, 1.1),
        'moderate': (0.8, 1.2),
        'aggressive': (0.7, 1.3)
    }
    min_val, max_val = ranges.get(mode, (0.9, 1.1))
    return np.clip(factor, min_val, max_val)


def calculate_rolling_zscore(series, window=60):
    """
    计算滚动 Z-score

    用于标准化时间序列数据，识别异常值

    参数:
        series: pandas Series 时间序列
        window: 滚动窗口大小

    返回:
        滚动 Z-score Series
    """
    rolling_mean = series.rolling(window).mean()
    rolling_std = series.rolling(window).std()

    # 避免除以零
    rolling_std = rolling_std.replace(0, np.nan)

    zscore = (series - rolling_mean) / rolling_std
    return zscore


def safe_dict_to_str(dict_obj):
    """
    安全地将字典转换为字符串（用于CSV存储）

    参数:
        dict_obj: 字典对象

    返回:
        JSON格式字符串
    """
    import json
    if isinstance(dict_obj, dict):
        return json.dumps(dict_obj)
    return str(dict_obj)


def safe_str_to_dict(str_obj):
    """
    安全地将字符串转换为字典（用于CSV加载）

    参数:
        str_obj: JSON格式字符串或字典对象

    返回:
        字典对象
    """
    import json
    if isinstance(str_obj, dict):
        return str_obj
    if isinstance(str_obj, str):
        try:
            return json.loads(str_obj)
        except json.JSONDecodeError:
            # 如果JSON解析失败，尝试eval（仅用于简单字典）
            try:
                return eval(str_obj)
            except:
                return {}
    return {}


def calculate_realized_volatility(returns, window=60, annualize=True):
    """
    计算已实现波动率

    参数:
        returns: 收益率 Series
        window: 滚动窗口大小
        annualize: 是否年化（假设252个交易日）

    返回:
        已实现波动率 Series
    """
    vol = returns.rolling(window).std()
    if annualize:
        vol = vol * np.sqrt(252)
    return vol


def calculate_trend_strength(prices, ma_window=200):
    """
    计算趋势强度（价格相对均线的偏离度）

    参数:
        prices: 价格 Series
        ma_window: 移动平均窗口

    返回:
        趋势强度 Series（-1到1之间，0表示无趋势）
    """
    ma = prices.rolling(window=ma_window).mean()
    deviation = (prices / ma - 1)

    # 标准化到 [-1, 1] 范围
    # 使用tanh函数进行软限制
    trend_strength = np.tanh(deviation * 10)  # 10倍放大后使用tanh

    return trend_strength
