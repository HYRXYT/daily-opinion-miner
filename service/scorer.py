# -*- coding: utf-8 -*-
"""评分引擎"""
import json
import logging
import os
from datetime import datetime, timedelta
from typing import Dict, List
from storage.database import get_connection

logger = logging.getLogger(__name__)


def _time_decay(days: int) -> float:
    if days <= 1: return 1.0
    elif days <= 3: return 0.9
    elif days <= 7: return 0.7
    elif days <= 14: return 0.5
    elif days <= 30: return 0.3
    return 0.1


def calc_hit_score(lead_days: int, is_unique: bool) -> float:
    base = 50 + min(lead_days * 5, 30)
    if is_unique: base += 20
    return round(base * _time_decay(lead_days), 1)


def get_blogger_score(blogger_id: str, period_days: int = 7) -> Dict:
    conn = get_connection()
    try:
        hits = [dict(r) for r in conn.execute(
            "SELECT * FROM hit_record WHERE blogger_id=? AND hit_date>=date('now',?||' days')",
            (blogger_id, f"-{period_days}")).fetchall()]
        mentions = [dict(r) for r in conn.execute(
            "SELECT * FROM blogger_mentions WHERE blogger_id=? AND mention_date>=date('now',?||' days')",
            (blogger_id, f"-{period_days}")).fetchall()]
        comments = [m for m in mentions if m.get("source_type") == "comment"]
    finally:
        conn.close()

    hit_rate = len(hits) / max(len(mentions), 1)
    avg_lead = sum(h["lead_days"] for h in hits) / max(len(hits), 1)
    unique_count = sum(1 for h in hits if h.get("is_unique"))
    unique_rate = unique_count / max(len(hits), 1)

    score = min(hit_rate * 100, 100) * 0.35 + min(avg_lead / 7 * 100, 100) * 0.20 + unique_rate * 100 * 0.10 + min(len(comments) / 10 * 100, 100) * 0.10
    last_hit = 999
    if hits:
        latest = max(h["hit_date"] for h in hits)
        last_hit = (datetime.now().date() - datetime.strptime(latest, "%Y-%m-%d").date()).days

    return {
        "total_score": round(score, 1), "hit_rate": round(hit_rate, 3),
        "hit_count": len(hits), "mention_count": len(mentions),
        "avg_lead_days": round(avg_lead, 1), "unique_hits": unique_count,
        "comment_mentions": len(comments), "last_hit_days_ago": last_hit,
    }


def get_all_scores(period_days: int = 7) -> List[Dict]:
    from service.blogger_service import list_bloggers
    results = []
    for b in list_bloggers():
        score = get_blogger_score(b["blogger_id"], period_days)
        score.update({"blogger_id": b["blogger_id"], "blogger_name": b.get("blogger_name", ""), "platform": b.get("platform", "")})
        results.append(score)
    results.sort(key=lambda x: x["total_score"], reverse=True)
    return results


def get_market_state() -> Dict:
    """识别当前市场状态"""
    try:
        from finance.akshare_service import get_market_overview, get_limit_up_stocks
        stats = get_market_overview()
        if not stats or stats.get("error"):
            return {"trend": "unknown", "activity": "unknown", "hot_sectors": [], "limit_up_count": 0, "profit_effect": 0}
        total = stats.get("total_stocks", 1)
        profit_effect = stats.get("up_count", 0) / max(total, 1)
        limit_up = get_limit_up_stocks()
        activity = "very_active" if len(limit_up) > 80 else "active" if len(limit_up) > 40 else "normal" if len(limit_up) > 15 else "quiet"
        return {
            "profit_effect": round(profit_effect, 3), "activity": activity,
            "limit_up_count": len(limit_up), "hot_sectors": [],
            "trend": "bull" if profit_effect > 0.6 else "bear" if profit_effect < 0.3 else "range",
        }
    except Exception as e:
        logger.debug("市场状态获取失败: %s", e)
        return {"trend": "unknown", "activity": "unknown", "hot_sectors": [], "limit_up_count": 0, "profit_effect": 0}
