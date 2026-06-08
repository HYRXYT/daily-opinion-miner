# -*- coding: utf-8 -*-
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel
from typing import Optional
from service.blogger_service import get_posts
from service.opinion_service import analyze_selected_posts, run_full_analysis, get_snapshot
from service.dsa_bridge import DSABridge

router = APIRouter()
_bridge = DSABridge()


class AnalyzePostsRequest(BaseModel):
    post_ids: list


class AnalyzeBloggersRequest(BaseModel):
    blogger_ids: list
    hours: int = 720


class SubmitRequest(BaseModel):
    stock_codes: list


@router.get("/posts")
def api_get_posts(blogger_id: Optional[str] = None, platform: Optional[str] = None,
                  type: Optional[str] = None, hours: Optional[int] = None,
                  limit: int = Query(30, ge=1, le=500), offset: int = Query(0, ge=0)):
    return get_posts(blogger_id, platform, type, hours, limit, offset)


@router.post("/analyze-posts")
def api_analyze_posts(req: AnalyzePostsRequest):
    result = analyze_selected_posts(req.post_ids)
    if "error" in result:
        raise HTTPException(status_code=400, detail=result["error"])
    return result


@router.post("/analyze")
def api_analyze_all():
    from service.opinion_service import run_full_analysis
    result = run_full_analysis()
    if "error" in result:
        raise HTTPException(status_code=400, detail=result["error"])
    return result


@router.get("/snapshot")
def api_snapshot(hours: int = 24, session_id: Optional[str] = None):
    return get_snapshot(hours, session_id)


@router.post("/submit-to-dsa")
def api_submit(req: SubmitRequest):
    if not req.stock_codes:
        raise HTTPException(status_code=400, detail="请提供股票代码")
    return {"results": _bridge.submit_analysis(req.stock_codes)}


@router.get("/dsa-health")
def api_dsa_health():
    return {"online": _bridge.check_health(), "url": _bridge.base_url}
