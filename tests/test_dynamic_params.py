# tests/test_dynamic_params.py
# 动态参数管理器单元测试

import unittest
import pandas as pd
import numpy as np
import sys
import os

# 添加项目根目录到路径
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from src.dynamic_params import DynamicParameterManager
from config.settings import BASE_WEIGHTS, VOL_TARGET


class TestDynamicParameterManager(unittest.TestCase):
    """动态参数管理器测试用例"""

    def setUp(self):
        """准备测试数据"""
        # 生成测试日期范围
        dates = pd.date_range('2020-01-01', '2022-12-31', freq='D')

        self.base_params = {
            'VOL_TARGET': 0.08,
            'TREND_MA_WINDOW': 150,
            'BASE_WEIGHTS': BASE_WEIGHTS.copy(),
            'REBALANCE_THRESHOLD': 0.05,
            'MAX_DRAWDOWN_THRESHOLD': -0.12
        }

        # 模拟宏观数据
        self.macro_data = pd.DataFrame({
            'GROWTH': np.random.randn(len(dates)) * 0.02,
            'INFLATION': np.random.randn(len(dates)) * 0.01
        }, index=dates)

        # 模拟市场数据
        self.market_data = pd.DataFrame({
            'STOCK': np.random.randn(len(dates)).cumsum() + 100,
            'BOND_LONG': np.random.randn(len(dates)).cumsum() + 100,
            'BOND_MID': np.random.randn(len(dates)).cumsum() + 100,
            'GOLD': np.random.randn(len(dates)).cumsum() + 100,
            'BTC': np.random.randn(len(dates)).cumsum() + 100,
            'CASH': pd.Series([100] * len(dates), index=dates)
        }, index=dates)

        # 模拟 VIX 数据
        self.vix_data = pd.Series(
            np.random.uniform(10, 30, len(dates)),
            index=dates,
            name='VIX'
        )

        # 创建测试管理器
        self.manager = DynamicParameterManager(
            base_params=self.base_params,
            macro_data=self.macro_data,
            market_data=self.market_data,
            vix_data=self.vix_data,
            adjustment_mode='conservative',
            history_path='data/test_param_history'
        )

    def test_initialization(self):
        """测试初始化"""
        self.assertIsNotNone(self.manager)
        self.assertEqual(self.manager.adjustment_mode, 'conservative')
        self.assertEqual(self.manager.base_params['VOL_TARGET'], 0.08)

    def test_calculate_adjustment_signals(self):
        """测试调整信号计算"""
        date = '2021-06-15'
        signals = self.manager.calculate_adjustment_signals(date)

        # 检查信号字典包含必要的键
        required_keys = ['growth_signal', 'inflation_signal', 'vix_signal',
                        'realized_vol_signal', 'trend_strength_signal']
        for key in required_keys:
            self.assertIn(key, signals, f"缺少信号: {key}")

        # 检查信号值为数值
        for key, value in signals.items():
            self.assertTrue(isinstance(value, (int, float, np.number)),
                          f"{key} 应该是数值类型")

    def test_adjustment_within_bounds(self):
        """测试调整幅度不超过 ±10%"""
        date = '2021-06-15'
        adjusted = self.manager.adjust_parameters(date)

        # 测试数值型参数
        numeric_params = ['VOL_TARGET', 'TREND_MA_WINDOW', 'REBALANCE_THRESHOLD']
        for param_name in numeric_params:
            if param_name in adjusted and param_name in self.base_params:
                base_val = self.base_params[param_name]
                adjusted_val = adjusted[param_name]

                # 允许一定的浮点误差
                lower_bound = base_val * 0.9 * 0.99  # 允许1%误差
                upper_bound = base_val * 1.1 * 1.01

                self.assertGreaterEqual(adjusted_val, lower_bound,
                    f"{param_name} ({adjusted_val}) 低于 -10% 下限 ({lower_bound})")
                self.assertLessEqual(adjusted_val, upper_bound,
                    f"{param_name} ({adjusted_val}) 高于 +10% 上限 ({upper_bound})")

    def test_base_weights_normalization(self):
        """测试权重归一化"""
        date = '2021-06-15'
        adjusted = self.manager.adjust_parameters(date)

        weights = adjusted['BASE_WEIGHTS']
        total_weight = sum(weights.values())

        # 总权重应该接近1（允许浮点误差）
        self.assertAlmostEqual(total_weight, 1.0, places=6,
                              msg="权重总和应该为1")

    def test_manual_override(self):
        """测试手动覆盖功能"""
        # 设置手动覆盖
        self.manager.set_manual_override('VOL_TARGET', 0.06, expiry_days=30)

        # 检查是否生效
        date = '2021-06-15'
        adjusted = self.manager.adjust_parameters(date)

        self.assertEqual(adjusted['VOL_TARGET'], 0.06,
                        "手动覆盖未生效")

        # 清除覆盖
        self.manager.clear_manual_override('VOL_TARGET')

        # 再次调整，应该恢复动态值
        adjusted2 = self.manager.adjust_parameters('2021-06-16')
        self.assertNotEqual(adjusted2['VOL_TARGET'], 0.06,
                           "手动覆盖清除后应该恢复动态调整")

    def test_get_active_overrides(self):
        """测试获取活跃覆盖列表"""
        # 设置多个覆盖
        self.manager.set_manual_override('VOL_TARGET', 0.06, expiry_days=30)
        self.manager.set_manual_override('TREND_MA_WINDOW', 100, expiry_days=30)

        # 获取活跃覆盖
        active = self.manager.get_active_overrides()

        self.assertEqual(len(active), 2, "应该有2个活跃覆盖")
        self.assertIn('VOL_TARGET', active)
        self.assertIn('TREND_MA_WINDOW', active)

    def test_get_adjusted_params_timeseries(self):
        """测试参数时间序列生成"""
        # 使用较小的日期范围以加快测试
        small_market_data = self.market_data.iloc[:30]  # 只取30天
        small_macro_data = self.macro_data.iloc[:30]
        small_vix_data = self.vix_data.iloc[:30]

        small_manager = DynamicParameterManager(
            base_params=self.base_params,
            macro_data=small_macro_data,
            market_data=small_market_data,
            vix_data=small_vix_data,
            adjustment_mode='conservative',
            history_path='data/test_param_history'
        )

        params_ts = small_manager.get_adjusted_params_timeseries()

        # 检查返回的是 DataFrame
        self.assertIsInstance(params_ts, pd.DataFrame)

        # 检查长度匹配
        self.assertEqual(len(params_ts), len(small_market_data))

        # 检查必要的列存在
        required_columns = ['VOL_TARGET', 'TREND_MA_WINDOW', 'REBALANCE_THRESHOLD',
                           'BASE_WEIGHTS', 'REGIME_MULTIPLIERS']
        for col in required_columns:
            self.assertIn(col, params_ts.columns, f"缺少列: {col}")

    def test_history_persistence(self):
        """测试历史记录存储和加载"""
        # 生成一些调整记录
        for date in pd.date_range('2021-01-01', '2021-01-05'):
            self.manager.adjust_parameters(date.strftime('%Y-%m-%d'))

        # 保存历史
        self.manager.save_history()

        # 检查文件是否创建
        json_path = self.manager.history_path / 'param_history.json'
        self.assertTrue(json_path.exists(), "JSON历史文件未创建")

        csv_path = self.manager.history_path / 'param_timeseries.csv'
        self.assertTrue(csv_path.exists(), "CSV历史文件未创建")

        # 创建新实例并加载
        new_manager = DynamicParameterManager(
            base_params=self.base_params,
            macro_data=self.macro_data,
            market_data=self.market_data,
            vix_data=self.vix_data,
            history_path='data/test_param_history'
        )

        self.assertGreater(len(new_manager.history), 0,
                          "历史记录加载失败")

    def tearDown(self):
        """清理测试数据"""
        import shutil
        test_history_path = self.manager.history_path
        if test_history_path.exists():
            shutil.rmtree(test_history_path)


class TestParameterValidation(unittest.TestCase):
    """参数验证测试"""

    def test_vol_target_validation(self):
        """测试VOL_TARGET验证"""
        from src.utils import validate_parameter

        self.assertTrue(validate_parameter('VOL_TARGET', 0.08))
        self.assertTrue(validate_parameter('VOL_TARGET', 0.05))
        self.assertTrue(validate_parameter('VOL_TARGET', 0.15))
        self.assertFalse(validate_parameter('VOL_TARGET', 0.03))
        self.assertFalse(validate_parameter('VOL_TARGET', 0.20))

    def test_trend_ma_window_validation(self):
        """测试TREND_MA_WINDOW验证"""
        from src.utils import validate_parameter

        self.assertTrue(validate_parameter('TREND_MA_WINDOW', 150))
        self.assertTrue(validate_parameter('TREND_MA_WINDOW', 50))
        self.assertTrue(validate_parameter('TREND_MA_WINDOW', 300))
        self.assertFalse(validate_parameter('TREND_MA_WINDOW', 30))
        self.assertFalse(validate_parameter('TREND_MA_WINDOW', 400))


class TestUtilityFunctions(unittest.TestCase):
    """工具函数测试"""

    def test_normalize_weights(self):
        """测试权重归一化"""
        from src.utils import normalize_weights

        weights = {'A': 0.3, 'B': 0.5, 'C': 0.2}
        normalized = normalize_weights(weights)

        self.assertAlmostEqual(sum(normalized.values()), 1.0, places=6)

    def test_clip_adjustment_factor(self):
        """测试调整因子限制"""
        from src.utils import clip_adjustment_factor

        # 保守模式 (±10%)
        self.assertEqual(clip_adjustment_factor(1.2, 'conservative'), 1.1)
        self.assertEqual(clip_adjustment_factor(0.8, 'conservative'), 0.9)
        self.assertEqual(clip_adjustment_factor(1.05, 'conservative'), 1.05)

        # 适中模式 (±20%)
        self.assertEqual(clip_adjustment_factor(1.3, 'moderate'), 1.2)
        self.assertEqual(clip_adjustment_factor(0.7, 'moderate'), 0.8)

    def test_calculate_rolling_zscore(self):
        """测试滚动Z-score计算"""
        from src.utils import calculate_rolling_zscore

        # 创建测试数据
        data = pd.Series(np.random.randn(200))
        zscore = calculate_rolling_zscore(data, window=60)

        # Z-score应该大部分在[-3, 3]范围内
        valid_zscores = zscore.dropna()
        in_range = (valid_zscores.abs() <= 3).sum() / len(valid_zscores)

        self.assertGreater(in_range, 0.90, "Z-score应该主要在±3范围内")


if __name__ == '__main__':
    # 运行测试
    unittest.main(verbosity=2)
