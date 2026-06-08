# -*- coding: utf-8 -*-
"""股票排行 API"""
from fastapi import APIRouter, Query
from storage.database import get_connection
from crawler.models import classify_board

router = APIRouter()


@router.get("")
def get_ranking(hours: int = Query(24, ge=1, le=720), sort_by: str = Query("mention_count")):
    conn = get_connection()
    try:
        rows = conn.execute("""
            SELECT stock_code, stock_name, attitude, COUNT(*) as mention_count,
                   SUM(CASE WHEN attitude='看好' THEN 1 ELSE 0 END) as bullish_count,
                   SUM(CASE WHEN attitude='看空' THEN 1 ELSE 0 END) as bearish_count,
                   COUNT(DISTINCT mentioned_by) as blogger_count
            FROM opinion_results
            WHERE analysis_time >= datetime('now', ? || ' hours')
            GROUP BY stock_code
            ORDER BY mention_count DESC
        """, (f"-{hours}",)).fetchall()

        rankings = []
        for i, r in enumerate(rows):
            total = r["mention_count"] or 1
            bullish = r["bullish_count"] or 0
            bullish_rate = round(bullish / total * 100)
            rankings.append({
                "rank": i + 1,
                "stock_code": r["stock_code"],
                "stock_name": r["stock_name"] or "",
                "mention_count": r["mention_count"],
                "bullish_count": bullish,
                "bearish_count": r["bearish_count"] or 0,
                "bullish_rate": bullish_rate,
                "blogger_count": r["blogger_count"] or 0,
                "board_type": classify_board(r["stock_code"]),
            })
    finally:
        conn.close()
    return {"hours": hours, "sort_by": sort_by, "count": len(rankings), "rankings": rankings}
