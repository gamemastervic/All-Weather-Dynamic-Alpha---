import pandas as pd
import numpy as np

class SignalGenerator:
    def __init__(self, market_data, macro_data):
        self.market = market_data
        self.macro = macro_data

    def get_macro_regime(self):
        """
        计算美林时钟状态
        逻辑：比较当前值与6个月前的趋势
        """
        # 对齐数据频率 (将日频转为月频)
        macro_monthly = self.macro.resample('ME').last().ffill()
        
        # 计算趋势 (Trend)
        # 如果当前增长 > 6个月前增长 => Growth Up
        delta_growth = macro_monthly['GROWTH'].diff(6)
        delta_inflation = macro_monthly['INFLATION'].diff(6)

        regimes = []
        for g, i in zip(delta_growth, delta_inflation):
            if np.isnan(g) or np.isnan(i):
                regimes.append('UNKNOWN')
                continue
            
            if g > 0 and i < 0:
                regimes.append('RECOVERY')
            elif g > 0 and i > 0:
                regimes.append('OVERHEAT')
            elif g < 0 and i > 0:
                regimes.append('STAGFLATION')
            else:
                regimes.append('REFLATION')
        
        macro_monthly['REGIME'] = regimes
        return macro_monthly[['REGIME']]

    def get_trend_filter(self, window=200):
        """
        计算分级趋势信号（优化版）
        根据价格相对均线的偏离度，返回不同的权重乘数：
        - 偏离 > +5%: 满仓 (1.0)
        - 偏离 0~5%: 0.85
        - 偏离 -5%~0: 0.6
        - 偏离 < -5%: 0.3
        """
        ma = self.market.rolling(window=window).mean()
        price_vs_ma = (self.market / ma - 1)  # 计算偏离度

        # 分级函数
        def classify_trend(deviation):
            if pd.isna(deviation):
                return 1.0  # 数据不足时默认满仓
            elif deviation > 0.05:
                return 1.0
            elif deviation > 0:
                return 0.85
            elif deviation > -0.05:
                return 0.6
            else:
                return 0.3

        trend_strength = price_vs_ma.apply(lambda col: col.apply(classify_trend))
        return trend_strength