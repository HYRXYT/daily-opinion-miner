# -*- coding: utf-8 -*-
"""AKShare 金融服务模块 — 股票搜索、行情、技术指标、财务、龙虎榜、涨停板"""
import logging
import os
import traceback
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

# akshare 不走代理，直连国内数据源
# 保存并临时清除代理环境变量
_proxy_keys = ["HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY", "all_proxy"]
_saved_proxy = {k: os.environ.pop(k, "") for k in _proxy_keys}

try:
    import akshare as ak
    import pandas as pd
    HAS_AK = True
except ImportError:
    HAS_AK = False
    logger.warning("akshare 未安装，金融数据功能不可用")
finally:
    # 恢复代理环境变量（供其他模块使用）
    for k, v in _saved_proxy.items():
        if v:
            os.environ[k] = v


def _safe(func, *args, default=None, **kwargs):
    """调用 akshare 函数，临时清除代理避免连接问题"""
    saved = {}
    proxy_keys = ["HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY", "all_proxy"]
    for k in proxy_keys:
        if k in os.environ:
            saved[k] = os.environ.pop(k)
    # 强制设置 no_proxy 覆盖 Windows 系统代理
    os.environ["NO_PROXY"] = "*"
    os.environ["no_proxy"] = "*"
    try:
        # 覆盖 urllib 的代理检测
        import urllib.request
        orig_getproxies = urllib.request.getproxies
        urllib.request.getproxies = lambda: {}
        try:
            return func(*args, **kwargs)
        finally:
            urllib.request.getproxies = orig_getproxies
    except Exception as e:
        logger.debug("AKShare 调用失败: %s - %s", func.__name__, e)
        return default
    finally:
        for k, v in saved.items():
            os.environ[k] = v
        os.environ.pop("NO_PROXY", None)
        os.environ.pop("no_proxy", None)


def search_stock(keyword: str, limit: int = 10) -> List[Dict]:
    """搜索股票（按名称/代码/拼音）"""
    if not HAS_AK:
        return []
    try:
        df = _safe(ak.stock_zh_a_spot_em)
        if df is None:
            return []
        mask = (
            df["名称"].str.contains(keyword, na=False) |
            df["代码"].str.contains(keyword, na=False)
        )
        results = df[mask].head(limit)
        return [
            {
                "code": str(row["代码"]),
                "name": str(row["名称"]),
                "price": float(row["最新价"]) if pd.notna(row["最新价"]) else None,
                "change_pct": float(row["涨跌幅"]) if pd.notna(row["涨跌幅"]) else None,
                "market": "SH" if str(row["代码"]).startswith("6") else "SZ",
            }
            for _, row in results.iterrows()
        ]
    except Exception as e:
        logger.error("股票搜索失败: %s", e)
        return []


def get_realtime_quote(stock_code: str) -> Optional[Dict]:
    """获取个股实时行情"""
    if not HAS_AK:
        return None
    code = stock_code.replace("SH", "").replace("SZ", "").replace("sh", "").replace("sz", "")
    try:
        df = _safe(ak.stock_zh_a_spot_em, )
        row = df[df["代码"] == code]
        if row.empty:
            return None
        r = row.iloc[0]
        fields = {}
        for col in df.columns:
            val = r[col]
            if pd.isna(val):
                fields[col] = None
            elif isinstance(val, (int, float)):
                fields[col] = float(val)
            else:
                fields[col] = str(val)
        return fields
    except Exception as e:
        logger.error("实时行情获取失败 %s: %s", code, e)
        return None


def get_kline(stock_code: str, period: str = "daily", days: int = 120) -> List[Dict]:
    """获取 K 线数据"""
    if not HAS_AK:
        return []
    code = stock_code.replace("SH", "").replace("SZ", "")
    start = (datetime.now() - timedelta(days=days)).strftime("%Y%m%d")
    try:
        df = _safe(ak.stock_zh_a_hist, symbol=code, period=period, start_date=start, adjust="qfq")
        records = []
        for _, row in df.iterrows():
            records.append({
                "date": str(row["日期"]),
                "open": float(row["开盘"]),
                "close": float(row["收盘"]),
                "high": float(row["最高"]),
                "low": float(row["最低"]),
                "volume": float(row["成交量"]),
                "amount": float(row["成交额"]),
                "change_pct": float(row["涨跌幅"]),
            })
        return records
    except Exception as e:
        logger.error("K线获取失败 %s: %s", code, e)
        return []


def get_financial_indicators(stock_code: str) -> Optional[Dict]:
    """获取财务指标"""
    if not HAS_AK:
        return None
    code = stock_code.replace("SH", "").replace("SZ", "")
    try:
        df = _safe(ak.stock_financial_abstract_ths, symbol=code)
        if df.empty:
            return None
        latest = df.iloc[0]
        return {str(k): (str(v) if not isinstance(v, (int, float)) else (float(v) if not pd.isna(v) else None))
                for k, v in latest.to_dict().items()}
    except Exception as e:
        logger.debug("财务指标获取失败 %s: %s", code, e)
        return None


def get_market_overview() -> Dict:
    """获取市场概况"""
    if not HAS_AK:
        return {}
    try:
        df = _safe(ak.stock_zh_a_spot_em, )
        if df is None or df.empty:
            return {"error": "数据获取失败（可能非交易时段或网络问题）"}
        total = len(df)
        up = len(df[df["涨跌幅"] > 0])
        down = len(df[df["涨跌幅"] < 0])
        flat = total - up - down
        limit_up = len(df[df["涨跌幅"] >= 9.8])
        limit_down = len(df[df["涨跌幅"] <= -9.8])
        total_amount = df["成交额"].sum() / 1e8

        return {
            "total_stocks": total,
            "up_count": up,
            "down_count": down,
            "flat_count": flat,
            "limit_up": limit_up,
            "limit_down": limit_down,
            "total_amount_yi": round(total_amount, 2),
            "up_ratio": round(up / total * 100, 1) if total else 0,
        }
    except Exception as e:
        logger.error("市场概况获取失败: %s", e)
        return {}


def get_hot_stocks() -> List[Dict]:
    """获取人气股排行"""
    if not HAS_AK:
        return []
    try:
        df = _safe(ak.stock_hot_rank_em, )
        results = []
        for _, row in df.head(20).iterrows():
            results.append({
                "code": str(row.get("股票代码", "")),
                "name": str(row.get("股票名称", "")),
                "rank": int(row.get("当前排名", 0)),
                "price": float(row.get("最新价", 0)) if pd.notna(row.get("最新价")) else None,
                "change_pct": float(row.get("涨跌幅", 0)) if pd.notna(row.get("涨跌幅")) else None,
            })
        return results
    except Exception as e:
        logger.error("人气股获取失败: %s", e)
        return []


def get_limit_up_stocks() -> List[Dict]:
    """获取今日涨停股"""
    if not HAS_AK:
        return []
    try:
        today = datetime.now().strftime("%Y%m%d")
        df = _safe(ak.stock_zt_pool_em, date=today)
        results = []
        for _, row in df.iterrows():
            results.append({
                "code": str(row.get("代码", "")),
                "name": str(row.get("名称", "")),
                "price": float(row.get("最新价", 0)) if pd.notna(row.get("最新价")) else None,
                "change_pct": float(row.get("涨跌幅", 0)) if pd.notna(row.get("涨跌幅")) else None,
                "amount": float(row.get("成交额", 0)) if pd.notna(row.get("成交额")) else None,
                "reason": str(row.get("涨停原因", "")) if pd.notna(row.get("涨停原因")) else "",
            })
        return results
    except Exception as e:
        logger.error("涨停股获取失败: %s", e)
        return []


def get_dragon_tiger_list() -> List[Dict]:
    """获取龙虎榜"""
    if not HAS_AK:
        return []
    try:
        df = _safe(ak.stock_lhb_detail_em, )
        results = []
        for _, row in df.head(20).iterrows():
            results.append({
                "code": str(row.get("代码", "")),
                "name": str(row.get("名称", "")),
                "close": float(row.get("收盘价", 0)) if pd.notna(row.get("收盘价")) else None,
                "change_pct": float(row.get("涨跌幅", 0)) if pd.notna(row.get("涨跌幅")) else None,
                "reason": str(row.get("解读", row.get("上榜原因", ""))) if pd.notna(row.get("解读", row.get("上榜原因"))) else "",
                "net_buy": float(row.get("龙虎榜净买额", 0)) if pd.notna(row.get("龙虎榜净买额")) else None,
            })
        return results
    except Exception as e:
        logger.error("龙虎榜获取失败: %s", e)
        return []


def get_sector_flow() -> List[Dict]:
    """获取板块资金流向"""
    if not HAS_AK:
        return []
    try:
        df = _safe(ak.stock_sector_fund_flow_rank, indicator="今日")
        results = []
        for _, row in df.head(15).iterrows():
            results.append({
                "name": str(row.get("名称", "")),
                "change_pct": float(row.get("今日涨跌幅", 0)) if pd.notna(row.get("今日涨跌幅")) else None,
                "net_inflow": float(row.get("今日主力净流入-净额", 0)) if pd.notna(row.get("今日主力净流入-净额")) else None,
            })
        return results
    except Exception as e:
        logger.error("板块资金流向获取失败: %s", e)
        return []
