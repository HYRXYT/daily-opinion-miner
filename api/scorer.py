# -*- coding: utf-8 -*-
"""涨停板追踪 + 博主评分 API"""
from typing import Optional
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from service import scorer

router = APIRouter()


class LimitUpScanRequest(BaseModel):
    date: Optional[str] = None  # YYYY-MM-DD, 默认今天


class MentionScanRequest(BaseModel):
    hours: int = 720  # 扫描最近多少小时的帖子


@router.get("/limit-up")
def get_limit_up(date: Optional[str] = None, days: int = Query(1, ge=1, le=30)):
    """获取涨停板数据"""
    stocks = scorer.get_limit_up_stocks(date, days)
    return {"date": date, "days": days, "count": len(stocks), "stocks": stocks}


@router.post("/limit-up/scan")
def scan_limit_up(req: LimitUpScanRequest):
    """执行涨停板数据入库（从 AKShare 拉取）"""
    from finance.akshare_service import get_limit_up_stocks as ak_limit_up
    from datetime import datetime
    date_str = req.date or datetime.now().strftime("%Y-%m-%d")
    stocks = ak_limit_up()
    if not stocks:
        return {"message": "获取涨停板数据失败（可能非交易时段）", "date": date_str, "saved": 0}
    saved = scorer.save_limit_up_stocks(date_str, stocks)
    return {"date": date_str, "saved": saved, "total": len(stocks)}


@router.post("/mentions/scan")
def scan_mentions(req: MentionScanRequest):
    """扫描帖子并提取股票提及"""
    saved = scorer.scan_mentions_for_posts(hours=req.hours)
    return {"scanned_mentions": saved}


@router.post("/hit-scan")
def hit_scan(req: LimitUpScanRequest):
    """执行涨停板命中扫描"""
    result = scorer.run_hit_scan(req.date)
    return result


@router.get("/scores")
def get_scores(period: int = Query(7, ge=1, le=90)):
    """获取所有博主评分"""
    scores = scorer.get_all_blogger_scores(period)
    return {"period_days": period, "count": len(scores), "scores": scores}


@router.get("/scores/{blogger_id}")
def get_score(blogger_id: str, period: int = Query(7, ge=1, le=90)):
    """获取单个博主评分"""
    score = scorer.get_blogger_score(blogger_id, period)
    return score


@router.post("/profile/{blogger_id}")
def extract_profile(blogger_id: str):
    """LLM 提取博主画像"""
    profile = scorer.extract_blogger_profile(blogger_id)
    if not profile:
        raise HTTPException(status_code=404, detail="未找到该博主的帖子或提取失败")
    return profile


@router.get("/profile/{blogger_id}")
def get_profile(blogger_id: str):
    """获取已保存的博主画像"""
    profile = scorer.get_blogger_profile(blogger_id)
    if not profile:
        return {"blogger_id": blogger_id, "profile": None, "message": "未提取画像，请先调用 POST /profile/{blogger_id}"}
    return {"blogger_id": blogger_id, "profile": profile}


@router.get("/market-match")
def get_market_match():
    """获取所有博主与当前市场的匹配度"""
    results = scorer.get_all_blogger_match_scores()
    return {"count": len(results), "matches": results}


@router.get("/market-state")
def get_market_state():
    """获取当前市场状态"""
    return scorer.get_market_state()
