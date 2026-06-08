# -*- coding: utf-8 -*-
"""帖子分析服务"""
import json
import logging
from datetime import datetime
from typing import Dict, List
from analyzer.opinion_analyzer import extract_mentions, summarize_sentiment
from crawler.models import classify_board
from service.blogger_service import get_posts, save_posts
from storage.database import get_connection

logger = logging.getLogger(__name__)


def analyze_selected_posts(post_ids: List[str]) -> Dict:
    """分析选中帖子"""
    conn = get_connection()
    try:
        placeholders = ",".join("?" * len(post_ids))
        rows = conn.execute(f"SELECT * FROM posts WHERE id IN ({placeholders})", post_ids).fetchall()
        posts = [dict(r) for r in rows]
    finally:
        conn.close()
    if not posts:
        return {"error": "未找到帖子"}

    results = extract_mentions(posts)
    sentiment = summarize_sentiment(posts)
    session_id = str(__import__("uuid").uuid4())

    result_dicts = [
        {"stock_code": r.stock_code, "stock_name": r.stock_name, "attitude": r.attitude,
         "confidence": r.confidence, "key_points": r.key_points, "risk_signals": r.risk_signals,
         "mentioned_by": r.mentioned_by, "mention_count": r.mention_count, "board_type": r.board_type}
        for r in results
    ]
    _save_results(result_dicts, session_id, len(posts))

    return {
        "session_id": session_id, "posts_analyzed": len(posts),
        "stocks_found": len(results), "results": result_dicts, "sentiment": sentiment,
    }


def run_full_analysis(max_posts_per_blogger: int = 50) -> Dict:
    """全量分析"""
    from service.blogger_service import list_bloggers, save_posts as sp, update_fetch_time
    from crawler.manager import CrawlerManager
    import os

    bloggers = list_bloggers()
    if not bloggers:
        return {"error": "没有博主"}

    mgr = CrawlerManager(
        xueqiu_cookie=os.getenv("XUEQIU_COOKIE", ""),
        request_delay=float(os.getenv("CRAWL_REQUEST_DELAY_SECONDS", "3")))

    all_posts = []
    for b in bloggers:
        posts = mgr.fetch_posts(b.get("platform", ""), b.get("blogger_id", ""), max_posts_per_blogger)
        post_dicts = [{"platform": p.platform, "blogger_id": p.blogger_id, "blogger_name": p.blogger_name,
                        "post_id": p.post_id, "content": p.content, "publish_time": p.publish_time.isoformat(),
                        "post_url": p.post_url, "reply_to": p.reply_to, "likes": p.likes, "reposts": p.reposts}
                       for p in posts]
        sp(post_dicts)
        update_fetch_time(b["id"])
        all_posts.extend(post_dicts)

    if not all_posts:
        return {"error": "未采集到帖子"}

    results = extract_mentions(all_posts)
    sentiment = summarize_sentiment(all_posts)
    session_id = str(__import__("uuid").uuid4())

    result_dicts = [
        {"stock_code": r.stock_code, "stock_name": r.stock_name, "attitude": r.attitude,
         "confidence": r.confidence, "key_points": r.key_points, "risk_signals": r.risk_signals,
         "mentioned_by": r.mentioned_by, "mention_count": r.mention_count, "board_type": r.board_type}
        for r in results
    ]
    _save_results(result_dicts, session_id, len(all_posts))

    return {
        "session_id": session_id, "posts_analyzed": len(all_posts),
        "stocks_found": len(results), "results": result_dicts, "sentiment": sentiment,
    }


def get_snapshot(hours: int = 24, session_id: str = None) -> Dict:
    conn = get_connection()
    try:
        if session_id:
            rows = conn.execute("SELECT * FROM opinion_results WHERE session_id=? ORDER BY mention_count DESC", (session_id,)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM opinion_results WHERE analysis_time>=datetime('now',?||' hours') ORDER BY mention_count DESC", (f"-{hours}",)).fetchall()
        results = [dict(r) for r in rows]
    finally:
        conn.close()
    return {"hours": hours, "session_id": session_id, "count": len(results), "results": results}


def _save_results(result_dicts: List[Dict], session_id: str, post_count: int):
    conn = get_connection()
    try:
        for r in result_dicts:
            conn.execute("INSERT INTO opinion_results (id,session_id,stock_code,stock_name,attitude,confidence,key_points,risk_signals,mentioned_by,mention_count,board_type,analysis_time) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (str(__import__("uuid").uuid4()), session_id, r["stock_code"], r["stock_name"], r["attitude"], r["confidence"],
                 json.dumps(r["key_points"], ensure_ascii=False), json.dumps(r["risk_signals"], ensure_ascii=False),
                 json.dumps(r["mentioned_by"], ensure_ascii=False), r["mention_count"], r["board_type"], datetime.now().isoformat()))
        conn.execute("INSERT INTO analysis_sessions (id,created_at,post_count,stock_count,status) VALUES (?,?,?,?,?)",
            (session_id, datetime.now().isoformat(), post_count, len(result_dicts), "done"))
        conn.commit()
    finally:
        conn.close()
