# -*- coding: utf-8 -*-
"""博主评分 + 涨停命中追踪 + 博主画像 + 市场匹配"""
import json
import logging
import os
from collections import Counter
from datetime import datetime, timedelta
from typing import Dict, List, Optional

import litellm

from crawler.models import classify_board
from storage.database import get_connection

logger = logging.getLogger(__name__)


# ── 涨停板数据入库 ─────────────────────────────────────────

def save_limit_up_stocks(date_str: str, stocks: List[Dict]) -> int:
    """保存每日涨停板数据"""
    conn = get_connection()
    saved = 0
    try:
        for s in stocks:
            code = s.get("code", "")
            conn.execute("""
                INSERT OR REPLACE INTO limit_up_daily
                (date, stock_code, stock_name, board_type, price, change_pct, amount, reason)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                date_str, code, s.get("name", ""), classify_board(code),
                s.get("price"), s.get("change_pct"), s.get("amount"), s.get("reason", ""),
            ))
            saved += 1
        conn.commit()
        return saved
    finally:
        conn.close()


def get_limit_up_stocks(date_str: Optional[str] = None, days: int = 1) -> List[Dict]:
    """获取涨停板数据"""
    conn = get_connection()
    try:
        if date_str:
            rows = conn.execute("SELECT * FROM limit_up_daily WHERE date = ?", (date_str,)).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM limit_up_daily WHERE date >= date('now', ? || ' days') ORDER BY date DESC",
                (f"-{days}",),
            ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


# ── 股票提及提取 ────────────────────────────────────────────

MENTION_EXTRACTION_PROMPT = """分析以下投资帖子/评论内容，提取所有明确提到的具体股票。

规则：
- 只提取个股（有股票代码或明确公司名），不提取板块/行业
- 识别别名：茅子=600519, 宁王=300750, 比亚迪=002594
- 识别代码：600519, 300750, SH600519, SZ300750, AAPL
- 如果没有提到任何具体股票，返回空数组 []

输出 JSON 数组：
[{"stock_code": "600519", "stock_name": "贵州茅台"}]

只输出 JSON，不要其他内容。"""


def extract_mentions_from_posts(posts: List[Dict]) -> List[Dict]:
    """用 LLM 从帖子/评论中提取股票提及"""
    if not posts:
        return []

    model = os.getenv("OPENAI_MODEL", "mimo-v2.5-pro")
    base_url = os.getenv("OPENAI_BASE_URL", "")
    api_key = os.getenv("OPENAI_API_KEY", "")

    # 分批处理，每批 20 条帖子
    all_mentions = []
    batch_size = 20

    for i in range(0, len(posts), batch_size):
        batch = posts[i:i + batch_size]
        lines = []
        for p in batch:
            blogger = p.get("blogger_name", "")
            content = p.get("content", "")
            pub_time = p.get("publish_time", "")
            if isinstance(pub_time, str) and len(pub_time) > 10:
                pub_time = pub_time[:10]
            lines.append(f"[{blogger} | {pub_time}] {content}")

        posts_text = "\n".join(lines)
        if len(posts_text) > 6000:
            posts_text = posts_text[:6000] + "\n...(截断)"

        try:
            resp = litellm.completion(
                model=f"openai/{model}",
                api_key=api_key,
                api_base=base_url,
                messages=[
                    {"role": "system", "content": MENTION_EXTRACTION_PROMPT},
                    {"role": "user", "content": f"提取以下帖子中的股票提及：\n\n{posts_text}"},
                ],
                temperature=0.1,
                max_tokens=2000,
            )
            raw = resp.choices[0].message.content.strip()
            # 提取 JSON
            import re
            m = re.search(r"\[.*\]", raw, re.DOTALL)
            if m:
                items = json.loads(m.group(0))
                for item in items:
                    if isinstance(item, dict) and item.get("stock_code"):
                        # 关联回原始帖子
                        for p in batch:
                            all_mentions.append({
                                "blogger_id": p.get("blogger_id", ""),
                                "post_id": p.get("post_id", p.get("id", "")),
                                "stock_code": item["stock_code"],
                                "stock_name": item.get("stock_name", ""),
                                "mention_date": str(p.get("publish_time", ""))[:10],
                                "source_type": "comment" if p.get("source_type") == "comment" else "post",
                            })
        except Exception as e:
            logger.error("股票提及提取失败: %s", e)

    return all_mentions


def save_mentions(mentions: List[Dict]) -> int:
    """保存股票提及记录"""
    conn = get_connection()
    saved = 0
    try:
        for m in mentions:
            try:
                conn.execute("""
                    INSERT OR IGNORE INTO blogger_mentions
                    (blogger_id, post_id, stock_code, stock_name, mention_date, source_type)
                    VALUES (?, ?, ?, ?, ?, ?)
                """, (m["blogger_id"], m.get("post_id"), m["stock_code"],
                      m.get("stock_name", ""), m["mention_date"], m.get("source_type", "post")))
                saved += 1
            except Exception:
                pass
        conn.commit()
        return saved
    finally:
        conn.close()


def scan_mentions_for_posts(post_ids: Optional[List[str]] = None, hours: int = 720) -> int:
    """扫描帖子并提取股票提及（增量）"""
    conn = get_connection()
    try:
        if post_ids:
            placeholders = ",".join("?" * len(post_ids))
            rows = conn.execute(
                f"SELECT * FROM posts WHERE id IN ({placeholders}) AND analyzed = 0",
                post_ids,
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM posts WHERE analyzed = 0 AND publish_time > datetime('now', ? || ' hours')",
                (f"-{hours}",),
            ).fetchall()
        posts = [dict(r) for r in rows]
    finally:
        conn.close()

    if not posts:
        return 0

    mentions = extract_mentions_from_posts(posts)
    saved = save_mentions(mentions)

    # 标记帖子为已分析
    conn = get_connection()
    try:
        for p in posts:
            conn.execute("UPDATE posts SET analyzed = 1 WHERE id = ?", (p["id"],))
        conn.commit()
    finally:
        conn.close()

    logger.info("扫描 %d 条帖子，提取 %d 条股票提及", len(posts), saved)
    return saved


# ── 涨停命中比对 ────────────────────────────────────────────

def _time_decay(lead_days: int) -> float:
    """时间衰减系数"""
    if lead_days <= 1:
        return 1.0
    elif lead_days <= 3:
        return 0.9
    elif lead_days <= 7:
        return 0.7
    elif lead_days <= 14:
        return 0.5
    elif lead_days <= 30:
        return 0.3
    return 0.1


def calc_hit_score(lead_days: int, is_unique: bool, mention_count: int) -> float:
    """计算单次命中得分"""
    base = 50  # 基础分
    # 提前量加分（最多 30 分）
    lead_bonus = min(lead_days * 5, 30)
    # 独立判断加分（20 分）
    unique_bonus = 20 if is_unique else 0
    # 时间衰减
    decay = _time_decay(lead_days)
    return round((base + lead_bonus + unique_bonus) * decay, 1)


def run_hit_scan(date_str: Optional[str] = None) -> Dict:
    """执行涨停板命中扫描"""
    if not date_str:
        date_str = datetime.now().strftime("%Y-%m-%d")

    # 1. 获取今日涨停板
    limit_up = get_limit_up_stocks(date_str)
    if not limit_up:
        return {"date": date_str, "hits": 0, "message": "今日无涨停板数据"}

    # 2. 获取近 30 天的所有提及
    conn = get_connection()
    try:
        all_mentions = conn.execute(
            "SELECT * FROM blogger_mentions WHERE mention_date >= date(?, '-30 days')",
            (date_str,),
        ).fetchall()
        all_mentions = [dict(m) for m in all_mentions]
    finally:
        conn.close()

    # 3. 交叉比对
    limit_codes = {s["stock_code"] for s in limit_up}
    hits = []
    for m in all_mentions:
        if m["stock_code"] in limit_codes:
            mention_date = datetime.strptime(m["mention_date"], "%Y-%m-%d").date()
            hit_date = datetime.strptime(date_str, "%Y-%m-%d").date()
            lead_days = (hit_date - mention_date).days
            if lead_days < 0:
                continue  # 涨停日早于提及日，不算

            # 检查是否只有这个博主提到
            same_stock_mentions = [x for x in all_mentions if x["stock_code"] == m["stock_code"]]
            is_unique = len(set(x["blogger_id"] for x in same_stock_mentions)) == 1

            score = calc_hit_score(lead_days, is_unique, len(same_stock_mentions))
            hits.append({
                "blogger_id": m["blogger_id"],
                "stock_code": m["stock_code"],
                "mention_date": m["mention_date"],
                "hit_date": date_str,
                "lead_days": lead_days,
                "is_unique": 1 if is_unique else 0,
                "score": score,
            })

    # 4. 保存命中记录
    conn = get_connection()
    saved = 0
    try:
        for h in hits:
            try:
                conn.execute("""
                    INSERT OR REPLACE INTO hit_record
                    (blogger_id, stock_code, mention_date, hit_date, lead_days, is_unique, score)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                """, (h["blogger_id"], h["stock_code"], h["mention_date"],
                      h["hit_date"], h["lead_days"], h["is_unique"], h["score"]))
                saved += 1
            except Exception:
                pass
        conn.commit()
    finally:
        conn.close()

    return {"date": date_str, "limit_up_count": len(limit_up), "hits": saved}


# ── 博主评分 ────────────────────────────────────────────────

def get_blogger_score(blogger_id: str, period_days: int = 7) -> Dict:
    """计算博主评分"""
    conn = get_connection()
    try:
        # 命中记录
        hits = conn.execute("""
            SELECT * FROM hit_record
            WHERE blogger_id = ? AND hit_date >= date('now', ? || ' days')
        """, (blogger_id, f"-{period_days}")).fetchall()
        hits = [dict(h) for h in hits]

        # 提及记录
        mentions = conn.execute("""
            SELECT * FROM blogger_mentions
            WHERE blogger_id = ? AND mention_date >= date('now', ? || ' days')
        """, (blogger_id, f"-{period_days}")).fetchall()
        mentions = [dict(m) for m in mentions]

        # 评论区提及
        comment_mentions = [m for m in mentions if m.get("source_type") == "comment"]
    finally:
        conn.close()

    # 维度1：涨停命中率 (40%)
    hit_rate = len(hits) / max(len(mentions), 1)
    hit_score = min(hit_rate * 100, 100) * 0.4

    # 维度2：提前量 (25%)
    avg_lead = sum(h["lead_days"] for h in hits) / max(len(hits), 1)
    lead_score = min(avg_lead / 7 * 100, 100) * 0.25

    # 维度3：独立判断 (20%)
    unique_count = sum(1 for h in hits if h.get("is_unique"))
    unique_rate = unique_count / max(len(hits), 1)
    unique_score = unique_rate * 100 * 0.2

    # 维度4：评论区验证 (15%)
    comment_score = min(len(comment_mentions) / 10 * 100, 100) * 0.15

    total = round(hit_score + lead_score + unique_score + comment_score, 1)

    # 最近命中天数
    last_hit_days = 999
    if hits:
        latest = max(h["hit_date"] for h in hits)
        last_hit_days = (datetime.now().date() - datetime.strptime(latest, "%Y-%m-%d").date()).days

    return {
        "total_score": total,
        "hit_rate": round(hit_rate, 3),
        "hit_count": len(hits),
        "mention_count": len(mentions),
        "avg_lead_days": round(avg_lead, 1),
        "unique_hits": unique_count,
        "comment_mentions": len(comment_mentions),
        "last_hit_days_ago": last_hit_days,
    }


def get_all_blogger_scores(period_days: int = 7) -> List[Dict]:
    """获取所有博主评分（按综合分排序）"""
    from storage import repositories as repo
    bloggers = repo.list_bloggers()
    results = []
    for b in bloggers:
        score = get_blogger_score(b["blogger_id"], period_days)
        score["blogger_id"] = b["blogger_id"]
        score["blogger_name"] = b.get("blogger_name", "")
        score["platform"] = b.get("platform", "")
        results.append(score)
    results.sort(key=lambda x: x["total_score"], reverse=True)
    return results


# ── 博主画像（LLM 提取）─────────────────────────────────────

BLOGGER_PROFILE_PROMPT = """分析以下投资博主的帖子，提取投资画像。

输出 JSON（不要输出其他内容）：
{
  "sectors": ["最常讨论的2-3个板块"],
  "style": "短线打板/趋势交易/价值投资/波段操作/其他",
  "hold_period": "典型持仓周期",
  "risk_level": "激进/稳健/保守",
  "keywords": ["最常提到的5个投资关键词"]
}"""


def extract_blogger_profile(blogger_id: str) -> Optional[Dict]:
    """用 LLM 从博主帖子中提取投资画像"""
    conn = get_connection()
    try:
        rows = conn.execute("""
            SELECT content, publish_time FROM posts
            WHERE blogger_id = ? AND publish_time > datetime('now', '-30 days')
            ORDER BY publish_time DESC LIMIT 50
        """, (blogger_id,)).fetchall()
        posts = [dict(r) for r in rows]
    finally:
        conn.close()

    if not posts:
        return None

    lines = []
    for p in posts:
        lines.append(f"[{str(p['publish_time'])[:10]}] {p['content']}")
    text = "\n".join(lines)[:6000]

    model = os.getenv("OPENAI_MODEL", "mimo-v2.5-pro")
    try:
        resp = litellm.completion(
            model=f"openai/{model}",
            api_key=os.getenv("OPENAI_API_KEY", ""),
            api_base=os.getenv("OPENAI_BASE_URL", ""),
            messages=[
                {"role": "system", "content": BLOGGER_PROFILE_PROMPT},
                {"role": "user", "content": text},
            ],
            temperature=0.2,
            max_tokens=500,
        )
        raw = resp.choices[0].message.content.strip()
        import re
        m = re.search(r"\{.*\}", raw, re.DOTALL)
        if m:
            profile = json.loads(m.group(0))
            # 保存到数据库
            conn = get_connection()
            try:
                conn.execute("""
                    INSERT OR REPLACE INTO blogger_profiles
                    (blogger_id, sectors, style, hold_period, risk_level, keywords, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                """, (
                    blogger_id,
                    json.dumps(profile.get("sectors", []), ensure_ascii=False),
                    profile.get("style", ""),
                    profile.get("hold_period", ""),
                    profile.get("risk_level", ""),
                    json.dumps(profile.get("keywords", []), ensure_ascii=False),
                    datetime.now().isoformat(),
                ))
                conn.commit()
            finally:
                conn.close()
            return profile
    except Exception as e:
        logger.error("博主画像提取失败: %s", e)
    return None


def get_blogger_profile(blogger_id: str) -> Optional[Dict]:
    """获取已保存的博主画像"""
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT * FROM blogger_profiles WHERE blogger_id = ?", (blogger_id,)
        ).fetchone()
        if row:
            d = dict(row)
            for field in ("sectors", "keywords"):
                if isinstance(d.get(field), str):
                    try:
                        d[field] = json.loads(d[field])
                    except (json.JSONDecodeError, TypeError):
                        d[field] = []
            return d
    finally:
        conn.close()
    return None


# ── 市场状态 + 博主匹配 ─────────────────────────────────────

def get_market_state() -> Dict:
    """识别当前市场状态"""
    from finance.akshare_service import get_market_overview, get_limit_up_stocks
    stats = get_market_overview()
    if not stats or stats.get("error"):
        return {"trend": "unknown", "activity": "unknown", "hot_sectors": []}

    total = stats.get("total_stocks", 1)
    profit_effect = stats.get("up_count", 0) / total

    limit_up = get_limit_up_stocks()
    activity = "very_active" if len(limit_up) > 80 else \
               "active" if len(limit_up) > 40 else \
               "normal" if len(limit_up) > 15 else "quiet"

    # 板块统计
    sector_counts = Counter()
    for s in limit_up:
        reason = s.get("reason", "")
        for sector in reason.split("+"):
            sector = sector.strip()
            if sector:
                sector_counts[sector] += 1
    hot_sectors = [s for s, _ in sector_counts.most_common(5)]

    return {
        "profit_effect": round(profit_effect, 3),
        "activity": activity,
        "hot_sectors": hot_sectors,
        "limit_up_count": len(limit_up),
        "trend": "bull" if profit_effect > 0.6 else "bear" if profit_effect < 0.3 else "range",
    }


def match_blogger_to_market(blogger_id: str) -> float:
    """计算博主与当前市场的匹配度 0-1"""
    profile = get_blogger_profile(blogger_id)
    if not profile:
        return 0.0

    market = get_market_state()
    if market.get("trend") == "unknown":
        return 0.0

    score = 0.0

    # 板块匹配 (50%)
    blogger_sectors = set(profile.get("sectors", []))
    market_sectors = set(market.get("hot_sectors", []))
    if blogger_sectors & market_sectors:
        score += 0.5 * len(blogger_sectors & market_sectors) / max(len(blogger_sectors), 1)

    # 风格匹配 (30%)
    style = profile.get("style", "")
    activity = market.get("activity", "normal")
    trend = market.get("trend", "range")
    style_fit = {
        "短线打板": {"very_active": 1.0, "active": 0.8, "normal": 0.3, "quiet": 0.1},
        "趋势交易": {"bull": 1.0, "range": 0.6, "bear": 0.2},
        "价值投资": {"bear": 0.8, "range": 0.7, "bull": 0.5},
        "波段操作": {"range": 0.9, "bull": 0.7, "bear": 0.4},
    }
    if style in style_fit:
        fit_map = style_fit[style]
        # 用 activity 或 trend 匹配
        score += 0.15 * fit_map.get(activity, 0.5)
        score += 0.15 * fit_map.get(trend, 0.5)

    # 活跃度匹配 (20%)
    score_data = get_blogger_score(blogger_id, period_days=7)
    if score_data.get("last_hit_days_ago", 999) <= 3:
        score += 0.2  # 最近 3 天有命中
    elif score_data.get("last_hit_days_ago", 999) <= 7:
        score += 0.1

    return round(score, 3)


def get_all_blogger_match_scores() -> List[Dict]:
    """获取所有博主的市场匹配度"""
    from storage import repositories as repo
    bloggers = repo.list_bloggers()
    results = []
    for b in bloggers:
        bid = b["blogger_id"]
        match = match_blogger_to_market(bid)
        profile = get_blogger_profile(bid)
        score = get_blogger_score(bid, period_days=7)
        results.append({
            "blogger_id": bid,
            "blogger_name": b.get("blogger_name", ""),
            "platform": b.get("platform", ""),
            "market_match": match,
            "profile": profile,
            **score,
        })
    results.sort(key=lambda x: x["market_match"], reverse=True)
    return results
