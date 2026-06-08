# -*- coding: utf-8 -*-
"""股票排行 API — 基于博主帖子/评论提及的股票统计"""
from typing import Optional

from fastapi import APIRouter, Query

router = APIRouter()


@router.get("")
def get_ranking(
    hours: int = Query(24, ge=1, le=720),
    sort_by: str = Query("mentions", pattern="^(mentions|bullish|blogger_count|latest)$"),
):
    """获取股票排行 — 基于博主帖子/评论中提及的股票"""
    from storage.database import get_connection
    from crawler.models import classify_board

    conn = get_connection()
    try:
        rows = conn.execute("""
            SELECT
                bm.stock_code,
                bm.stock_name,
                COUNT(DISTINCT bm.blogger_id) as mention_count,
                COUNT(DISTINCT CASE WHEN p.content LIKE '%看好%' OR p.content LIKE '%做多%' OR p.content LIKE '%买入%' THEN bm.blogger_id END) as bullish_count,
                COUNT(DISTINCT CASE WHEN p.content LIKE '%看空%' OR p.content LIKE '%做空%' OR p.content LIKE '%卖出%' THEN bm.blogger_id END) as bearish_count,
                COUNT(DISTINCT bm.blogger_id) as blogger_count,
                MAX(bm.mention_date) as latest_mention
            FROM blogger_mentions bm
            LEFT JOIN posts p ON bm.post_id = p.id
            WHERE bm.mention_date >= date('now', ? || ' days')
              AND bm.stock_code IS NOT NULL
              AND bm.stock_code != ''
              AND LENGTH(bm.stock_code) >= 4
            GROUP BY bm.stock_code
            HAVING mention_count >= 1
        """, (f"-{hours}",)).fetchall()

        results = []
        for r in rows:
            code = r["stock_code"]
            bullish = r["bullish_count"] or 0
            bearish = r["bearish_count"] or 0
            total = max(bullish + bearish, 1)
            results.append({
                "stock_code": code,
                "stock_name": r["stock_name"] or "",
                "mention_count": r["mention_count"],
                "blogger_count": r["blogger_count"],
                "bullish_count": bullish,
                "bearish_count": bearish,
                "bullish_rate": round(bullish / total * 100, 1),
                "latest_mention": r["latest_mention"] or "",
                "board_type": classify_board(code),
            })

        # 排序
        if sort_by == "bullish":
            results.sort(key=lambda x: x["bullish_rate"], reverse=True)
        elif sort_by == "blogger_count":
            results.sort(key=lambda x: x["blogger_count"], reverse=True)
        elif sort_by == "latest":
            results.sort(key=lambda x: x["latest_mention"] or "", reverse=True)
        else:
            results.sort(key=lambda x: x["mention_count"], reverse=True)

        return {"hours": hours, "count": len(results), "rankings": results}
    finally:
        conn.close()
