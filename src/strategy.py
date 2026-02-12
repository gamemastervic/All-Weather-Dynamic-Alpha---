import pandas as pd
import numpy as np
import json
from config.settings import BASE_WEIGHTS, REGIME_MULTIPLIERS, VOL_TARGET, REBALANCE_THRESHOLD, MAX_DRAWDOWN_THRESHOLD

VOL_LOOKBACK = 60  # 波动率回看窗口（交易日）
SCALE_CAP = 1.5    # 缩放因子上限
SCALE_FLOOR = 0.3  # 缩放因子下限

class StrategyEngine:
    def __init__(self, market_data, regimes, trend_signals, dynamic_params=None, vol_target=VOL_TARGET):
        self.market = market_data
        self.regimes = regimes
        self.trends = trend_signals
        self.dynamic_params = dynamic_params  # 新增：动态参数时间序列 DataFrame
        self.vol_target = vol_target

    def generate_positions(self):
        # 初始化权重 DataFrame
        weights = pd.DataFrame(index=self.market.index, columns=self.market.columns, dtype=float).fillna(0.0)

        # 将宏观信号重新采样回日频 (ffill)
        daily_regimes = self.regimes.reindex(self.market.index).ffill()

        print("正在计算动态仓位...")
        prev_weights = None  # 用于再平衡阈值判断

        for date, row in weights.iterrows():
            regime = daily_regimes.loc[date].item() if date in daily_regimes.index else 'UNKNOWN'

            # 【新增】获取当日动态参数（如果提供）
            if self.dynamic_params is not None and date in self.dynamic_params.index:
                current_vol_target = self.dynamic_params.loc[date, 'VOL_TARGET']
                current_rebalance_thresh = self.dynamic_params.loc[date, 'REBALANCE_THRESHOLD']
                current_base_weights = self._parse_weights(self.dynamic_params.loc[date, 'BASE_WEIGHTS'])
                current_regime_mults = self._parse_multipliers(self.dynamic_params.loc[date, 'REGIME_MULTIPLIERS'])
            else:
                # 使用静态参数作为 fallback
                current_vol_target = self.vol_target
                current_rebalance_thresh = REBALANCE_THRESHOLD
                current_base_weights = BASE_WEIGHTS
                current_regime_mults = REGIME_MULTIPLIERS

            # 1. 获取该状态下的乘数
            if regime in current_regime_mults:
                mults = current_regime_mults[regime]
            else:
                mults = {k: 1.0 for k in current_base_weights}

            # 2. 计算基准权重 * 宏观乘数
            current_weights = {}
            for asset, base_w in current_base_weights.items():
                w = base_w * mults.get(asset, 1.0)

                # 3. 应用分级趋势过滤 (Trend Strength)
                if asset in self.trends.columns and asset != 'CASH':
                    trend_strength = self.trends.loc[date, asset]
                    w = w * trend_strength

                current_weights[asset] = w

            # 4. 归一化 - 剩余权重给 CASH
            total_risk_w = sum([v for k,v in current_weights.items() if k != 'CASH'])
            current_weights['CASH'] = max(0, 1.0 - total_risk_w)

            # 5. 再平衡阈值判断（避免频繁调仓）
            if prev_weights is not None:
                max_deviation = max(abs(current_weights[k] - prev_weights[k]) for k in current_weights)
                if max_deviation < current_rebalance_thresh:
                    weights.loc[date] = prev_weights  # 保持不变
                    continue

            weights.loc[date] = current_weights
            prev_weights = current_weights.copy()

        # 6. 应用波动率目标缩放
        weights = self._apply_vol_target(weights)

        # 7. 应用回撤控制
        weights = self._apply_drawdown_control(weights)

        return weights

    def _apply_vol_target(self, weights):
        """
        波动率目标模块（修复前视偏差）

        逻辑：
        - 用过去 60 日的组合日收益率估算年化波动率
        - scale = vol_target / realized_vol
        - 风险资产权重 *= scale (限制在 0.3 ~ 1.5 之间)
        - 多余/不足归入 CASH，确保总仓位 = 100%
        """
        print("正在应用波动率目标缩放...")
        asset_returns = self.market.pct_change()
        risk_assets = [c for c in weights.columns if c != 'CASH']

        # 修复前视偏差：使用 shift(1) 确保只用前一日可见的数据
        # 计算每日组合收益率 (用前一日权重 × 当日收益率)
        portfolio_ret = (weights.shift(1) * asset_returns).sum(axis=1)

        # 滚动波动率 (年化)
        rolling_vol = portfolio_ret.rolling(window=VOL_LOOKBACK).std() * np.sqrt(252)

        scaled_weights = weights.copy()

        for i, date in enumerate(weights.index):
            # 确保至少有 VOL_LOOKBACK 天数据
            if i < VOL_LOOKBACK:
                continue

            vol = rolling_vol.iloc[i]

            if np.isnan(vol) or vol < 1e-6:
                continue  # 数据不足或波动率为0，不缩放

            scale = self.vol_target / vol
            scale = np.clip(scale, SCALE_FLOOR, SCALE_CAP)

            # 缩放风险资产
            for asset in risk_assets:
                scaled_weights.loc[date, asset] = weights.loc[date, asset] * scale

            # 重新计算 CASH
            total_risk = scaled_weights.loc[date, risk_assets].sum()
            scaled_weights.loc[date, 'CASH'] = max(0.0, 1.0 - total_risk)

        return scaled_weights

    def _apply_drawdown_control(self, weights):
        """
        回撤控制模块

        逻辑：
        - 计算组合累计净值和当前回撤
        - 当回撤超过阈值（如 -12%）时，降低风险资产仓位
        - 采用分级减仓：
          - 回撤 > -8%: 不干预
          - 回撤 -8% ~ -12%: 风险资产降至 80%
          - 回撤 < -12%: 风险资产降至 50%
        """
        print("正在应用回撤控制...")
        asset_returns = self.market.pct_change()
        risk_assets = [c for c in weights.columns if c != 'CASH']

        # 计算组合日收益率
        portfolio_ret = (weights.shift(1) * asset_returns).sum(axis=1)

        # 计算累计净值和回撤
        cumulative = (1 + portfolio_ret).cumprod()
        running_max = cumulative.cummax()
        drawdown = cumulative / running_max - 1

        controlled_weights = weights.copy()

        for i, date in enumerate(weights.index):
            if i < 1:  # 第一天无法计算回撤
                continue

            dd = drawdown.iloc[i]

            # 分级回撤控制
            if dd > -0.08:
                scale = 1.0  # 不干预
            elif dd > MAX_DRAWDOWN_THRESHOLD:
                scale = 0.8  # 轻度减仓
            else:
                scale = 0.5  # 重度减仓

            if scale < 1.0:
                # 缩放风险资产
                for asset in risk_assets:
                    controlled_weights.loc[date, asset] = weights.loc[date, asset] * scale

                # 重新计算 CASH
                total_risk = controlled_weights.loc[date, risk_assets].sum()
                controlled_weights.loc[date, 'CASH'] = max(0.0, 1.0 - total_risk)

        return controlled_weights

    def _parse_weights(self, weights_obj):
        """
        从字符串或对象解析权重字典

        参数:
            weights_obj: 权重对象（可能是dict或JSON字符串）

        返回:
            权重字典
        """
        if isinstance(weights_obj, dict):
            return weights_obj
        if isinstance(weights_obj, str):
            try:
                return json.loads(weights_obj)
            except json.JSONDecodeError:
                # 回退到eval（仅用于简单字典）
                try:
                    return eval(weights_obj)
                except:
                    return BASE_WEIGHTS.copy()
        return BASE_WEIGHTS.copy()

    def _parse_multipliers(self, mults_obj):
        """
        解析 REGIME_MULTIPLIERS

        参数:
            mults_obj: 乘数对象（可能是dict或JSON字符串）

        返回:
            乘数字典
        """
        if isinstance(mults_obj, dict):
            return mults_obj
        if isinstance(mults_obj, str):
            try:
                return json.loads(mults_obj)
            except json.JSONDecodeError:
                try:
                    return eval(mults_obj)
                except:
                    return REGIME_MULTIPLIERS.copy()
        return REGIME_MULTIPLIERS.copy()

