# -*- coding: utf-8 -*-
"""舆情分析 API"""
import os
from typing import List, Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from crawler.manager import CrawlerManager
from service.opinion_service import OpinionService
from service.dsa_bridge import DSABridge

router = APIRouter()

_delay = float(os.getenv("CRAWL_REQUEST_DELAY_SECONDS", "5"))
_xq_cookie = os.getenv("XUEQIU_COOKIE")
_bili_cookie = os.getenv("BILIBILI_COOKIE")
_xhs_cookie = os.getenv("XIAOHONGSHU_COOKIE")
_manager = CrawlerManager(
    xueqiu_cookie=_xq_cookie,
    bilibili_cookie=_bili_cookie,
    xiaohongshu_cookie=_xhs_cookie,
    request_delay=_delay,
)
_opinion = OpinionService(_manager)
_bridge = DSABridge()


class AnalyzeRequest(BaseModel):
    max_posts_per_blogger: int = Field(50, ge=1, le=200)


class AnalyzeByPostsRequest(BaseModel):
    post_ids: List[str]


class AnalyzeByBloggersRequest(BaseModel):
    blogger_ids: List[str]
    hours: int = Field(24, ge=1, le=720)
    max_posts_per_blogger: int = Field(50, ge=1, le=200)


class FetchRequest(BaseModel):
    blogger_id: Optional[str] = None
    max_posts_per_blogger: int = Field(50, ge=1, le=200)


class SubmitAnalysisRequest(BaseModel):
    stock_codes: List[str]


@router.post("/analyze")
def run_analysis(req: AnalyzeRequest):
    result = _opinion.run_full_analysis(req.max_posts_per_blogger)
    if "error" in result:
        raise HTTPException(status_code=400, detail=result["error"])
    return result


@router.post("/analyze-posts")
def analyze_selected_posts(req: AnalyzeByPostsRequest):
    from storage import repositories as repo
    from storage.database import get_connection
    if not req.post_ids:
        raise HTTPException(status_code=400, detail="请选择至少一条帖子")
    conn = get_connection()
    try:
        placeholders = ",".join("?" * len(req.post_ids))
        rows = conn.execute(f"SELECT * FROM posts WHERE id IN ({placeholders})", req.post_ids).fetchall()
        posts = [dict(r) for r in rows]
    finally:
        conn.close()
    if not posts:
        raise HTTPException(status_code=404, detail="未找到指定帖子")
    from analyzer.opinion_analyzer import analyze_posts, analyze_sentiment
    from crawler.models import classify_board
    import json
    from datetime import datetime
    import uuid
    results = analyze_posts(posts)
    sentiment = analyze_sentiment(posts)
    session_id = str(uuid.uuid4())
    result_dicts = [
        {
            "stock_code": r.stock_code, "stock_name": r.stock_name,
            "attitude": r.attitude, "confidence": r.confidence,
            "key_points": r.key_points, "risk_signals": r.risk_signals,
            "mentioned_by": r.mentioned_by, "mention_count": r.mention_count,
            "board_type": r.board_type,
        }
        for r in results
    ]
    from storage import repositories as repo
    repo.save_results(result_dicts, session_id)
    repo.update_session(session_id, stock_count=len(results), status="done")
    repo.save_analysis_history(
        str(uuid.uuid4()), "manual", len(posts), len(results),
        sentiment, json.dumps(result_dicts, ensure_ascii=False), session_id,
    )
    return {
        "session_id": session_id,
        "posts_analyzed": len(posts),
        "stocks_found": len(results),
        "results": result_dicts,
        "sentiment": sentiment,
    }


@router.post("/analyze-bloggers")
def analyze_by_bloggers(req: AnalyzeByBloggersRequest):
    from storage.database import get_connection
    conn = get_connection()
    try:
        all_posts = []
        for bid in req.blogger_ids:
            rows = conn.execute(
                "SELECT * FROM posts WHERE blogger_id = ? AND publish_time > datetime('now', ? || ' hours') ORDER BY publish_time DESC LIMIT ?",
                (bid, f"-{req.hours}", req.max_posts_per_blogger),
            ).fetchall()
            all_posts.extend([dict(r) for r in rows])
    finally:
        conn.close()
    if not all_posts:
        raise HTTPException(status_code=404, detail="指定博主在该时间范围内无帖子")
    from analyzer.opinion_analyzer import analyze_posts, analyze_sentiment
    from storage import repositories as repo
    import uuid
    results = analyze_posts(all_posts)
    sentiment = analyze_sentiment(all_posts)
    session_id = str(uuid.uuid4())
    result_dicts = [
        {
            "stock_code": r.stock_code, "stock_name": r.stock_name,
            "attitude": r.attitude, "confidence": r.confidence,
            "key_points": r.key_points, "risk_signals": r.risk_signals,
            "mentioned_by": r.mentioned_by, "mention_count": r.mention_count,
            "board_type": r.board_type,
        }
        for r in results
    ]
    repo.save_results(result_dicts, session_id)
    repo.update_session(session_id, stock_count=len(results), status="done")
    repo.save_analysis_history(
        str(uuid.uuid4()), "manual", len(posts), len(results),
        sentiment, json.dumps(result_dicts, ensure_ascii=False), session_id,
    )
    return {
        "session_id": session_id,
        "posts_analyzed": len(all_posts),
        "stocks_found": len(results),
        "results": result_dicts,
        "sentiment": sentiment,
    }


@router.post("/fetch")
def fetch_posts(req: FetchRequest):
    bloggers = []
    if req.blogger_id:
        from storage import repositories as repo
        b = repo.get_blogger(req.blogger_id)
        if b:
            bloggers = [b]
    else:
        from storage import repositories as repo
        bloggers = repo.list_bloggers()
    if not bloggers:
        raise HTTPException(status_code=400, detail="没有博主")
    all_posts = _manager.fetch_all_bloggers(bloggers, req.max_posts_per_blogger)
    post_dicts = [
        {
            "platform": p.platform, "blogger_id": p.blogger_id,
            "blogger_name": p.blogger_name, "post_id": p.post_id,
            "content": p.content, "publish_time": p.publish_time.isoformat(),
            "post_url": p.post_url, "reply_to": p.reply_to,
            "likes": p.likes, "reposts": p.reposts,
        }
        for p in all_posts
    ]
    from storage import repositories as repo
    saved = repo.save_posts(post_dicts)
    for b in bloggers:
        repo.update_blogger_fetch_time(b["id"])
    return {"fetched": len(all_posts), "saved": saved}


@router.get("/posts")
def get_posts(
    blogger_id: Optional[str] = None,
    platform: Optional[str] = None,
    post_type: Optional[str] = None,
    hours: Optional[int] = None,
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
):
    from storage.database import get_connection
    conn = get_connection()
    try:
        conditions = []
        params = []
        if blogger_id:
            conditions.append("blogger_id = ?")
            params.append(blogger_id)
        if platform:
            conditions.append("platform = ?")
            params.append(platform)
        if post_type == "post":
            conditions.append("(reply_to IS NULL OR reply_to = '')")
        elif post_type == "comment":
            conditions.append("reply_to IS NOT NULL AND reply_to != ''")
        if hours:
            conditions.append("publish_time > datetime('now', ? || ' hours')")
            params.append(f"-{hours}")
        where = " WHERE " + " AND ".join(conditions) if conditions else ""
        count_sql = f"SELECT COUNT(*) FROM posts{where}"
        total = conn.execute(count_sql, params).fetchone()[0]
        sql = f"SELECT * FROM posts{where} ORDER BY publish_time DESC LIMIT ? OFFSET ?"
        params.extend([limit, offset])
        rows = conn.execute(sql, params).fetchall()
        posts = [dict(r) for r in rows]
    finally:
        conn.close()
    return {"total": total, "count": len(posts), "posts": posts}


@router.get("/snapshot")
def get_snapshot(hours: int = 24, session_id: Optional[str] = None):
    return _opinion.get_snapshot(hours=hours, session_id=session_id)


@router.get("/watchlist")
def get_watchlist(hours: int = 24, session_id: Optional[str] = None):
    return _opinion.get_watchlist(hours=hours, session_id=session_id)


@router.get("/sessions")
def get_sessions():
    return {"sessions": _opinion.get_sessions()}


@router.post("/submit-to-dsa")
def submit_to_dsa(req: SubmitAnalysisRequest):
    if not req.stock_codes:
        raise HTTPException(status_code=400, detail="请提供至少一个股票代码")
    results = _bridge.submit_analysis(req.stock_codes)
    return {"results": results}


@router.get("/dsa-health")
def check_dsa_health():
    return {"online": _bridge.check_health(), "url": _bridge.base_url}


@router.get("/comments/{post_id}")
def get_comments(post_id: str, max_comments: int = 30):
    """获取帖子评论区"""
    from storage.database import get_connection
    # post_id 可能是数据库 UUID 或平台帖子 ID
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT platform, post_url FROM posts WHERE id = ? OR post_id = ?",
            (post_id, post_id),
        ).fetchone()
    finally:
        conn.close()
    if not row:
        raise HTTPException(status_code=404, detail="帖子不存在")
    platform = row["platform"]
    # 从 post_url 提取雪球帖子 ID
    actual_post_id = post_id
    if platform == "xueqiu" and row["post_url"]:
        import re
        m = re.search(r"/(\d+)$", row["post_url"])
        if m:
            actual_post_id = m.group(1)
    crawler = _manager.get_crawler(platform)
    if not crawler:
        raise HTTPException(status_code=400, detail=f"不支持的平台: {platform}")
    comments = crawler.fetch_comments(actual_post_id, max_comments)
    return {"post_id": post_id, "count": len(comments), "comments": comments}


@router.get("/history")
def get_history(limit: int = Query(20, ge=1, le=100)):
    """获取历史分析记录列表"""
    from storage import repositories as repo
    return {"history": repo.get_analysis_history(limit)}


@router.get("/history/{history_id}")
def get_history_detail(history_id: str):
    """获取单条历史分析详情"""
    from storage import repositories as repo
    detail = repo.get_analysis_history_detail(history_id)
    if not detail:
        raise HTTPException(status_code=404, detail="记录不存在")
    return detail


@router.delete("/history/{history_id}")
def delete_history(history_id: str):
    """删除历史分析记录"""
    from storage import repositories as repo
    if not repo.delete_analysis_history(history_id):
        raise HTTPException(status_code=404, detail="记录不存在")
    return {"status": "ok"}
