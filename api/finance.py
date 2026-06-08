# -*- coding: utf-8 -*-
"""金融数据 API"""
from fastapi import APIRouter, Query
from finance import akshare_service as fin

router = APIRouter()


@router.get("/search")
def search(q: str = Query(..., min_length=1), limit: int = Query(10, ge=1, le=50)):
    return {"results": fin.search_stock(q, limit)}


@router.get("/quote/{stock_code}")
def quote(stock_code: str):
    data = fin.get_realtime_quote(stock_code)
    if not data:
        return {"error": "未找到该股票"}
    return {"quote": data}


@router.get("/kline/{stock_code}")
def kline(stock_code: str, period: str = "daily", days: int = Query(120, ge=5, le=500)):
    return {"kline": fin.get_kline(stock_code, period, days)}


@router.get("/financial/{stock_code}")
def financial(stock_code: str):
    data = fin.get_financial_indicators(stock_code)
    return {"financial": data}


@router.get("/market")
def market():
    return fin.get_market_overview()


@router.get("/hot")
def hot():
    return {"stocks": fin.get_hot_stocks()}


@router.get("/limit-up")
def limit_up():
    return {"stocks": fin.get_limit_up_stocks()}


@router.get("/dragon-tiger")
def dragon_tiger():
    return {"stocks": fin.get_dragon_tiger_list()}


@router.get("/sector-flow")
def sector_flow():
    return {"sectors": fin.get_sector_flow()}
