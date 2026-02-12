import yfinance as yf
import pandas as pd
import requests
import os
from config.settings import ASSETS, MACRO_TICKERS
import time

os.environ['HTTP_PROXY'] = 'http://127.0.0.1:7890'
os.environ['HTTPS_PROXY'] = 'http://127.0.0.1:7890'

class DataLoader:
    def __init__(self, start_date='2015-01-01', end_date=None):
        self.start = start_date
        self.end = end_date

    def get_market_data(self):
        print("正在下载市场数据...")
        inv_map = {v: k for k, v in ASSETS.items()}
        frames = {}

        # 逐个下载避免被限流
        for asset_name, ticker in ASSETS.items():
            max_retries = 5
            for attempt in range(max_retries):
                try:
                    raw = yf.download(ticker, start=self.start, end=self.end, progress=False)
                    if raw.empty or len(raw) == 0:
                        raise ValueError(f"下载返回空数据 (可能被限流)")
                    if 'Close' in raw.columns:
                        series = raw['Close']
                    else:
                        series = raw.iloc[:, 0]
                    # 确保是一维 Series
                    if hasattr(series, 'columns'):
                        series = series.iloc[:, 0]
                    if len(series) == 0:
                        raise ValueError(f"解析后数据为空")
                    frames[asset_name] = series
                    print(f"  {asset_name} ({ticker}) OK - {len(series)} days")
                    time.sleep(2)  # 每次下载间隔2秒
                    break
                except Exception as e:
                    wait_time = 5 * (attempt + 1)  # 递增等待: 5s, 10s, 15s, 20s, 25s
                    print(f"  {asset_name} 下载失败 (尝试 {attempt+1}/{max_retries}): {e}")
                    if attempt < max_retries - 1:
                        print(f"    等待 {wait_time} 秒后重试...")
                        time.sleep(wait_time)
                    else:
                        print(f"  {asset_name} 下载失败，跳过")

        if not frames:
            raise RuntimeError("所有市场数据下载失败，请检查网络和代理")

        data = pd.DataFrame(frames)
        print(f"市场数据下载完成：{len(data)} 天")
        return data.dropna()

    def get_macro_data(self):
        print("正在下载宏观数据 (FRED)...")
        frames = {}
        for name, code in MACRO_TICKERS.items():
            url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={code}&cosd={self.start}"
            if self.end:
                url += f"&coed={self.end}"
            df = pd.read_csv(url, index_col=0, parse_dates=True)
            frames[name] = df.iloc[:, 0]
        macro = pd.DataFrame(frames)
        # 转换为同比数据 (YoY Change)
        macro = macro.pct_change(12).dropna()
        return macro

    def get_volatility_data(self):
        """
        获取 VIX 波动率指数
        使用 yfinance 下载 ^VIX
        """
        print("正在下载 VIX 波动率数据...")
        try:
            raw = yf.download('^VIX', start=self.start, end=self.end, progress=False)
            if 'Close' in raw.columns:
                vix = raw['Close']
            else:
                vix = raw.iloc[:, 0]
            if hasattr(vix, 'columns'):
                vix = vix.iloc[:, 0]
            print(f"VIX 数据下载完成：{len(vix)} 天")
            return vix.dropna()
        except Exception as e:
            print(f"VIX 数据下载失败：{e}")
            print("将使用市场数据估算波动率作为替代")
            return None
