# -*- coding: utf-8 -*-
"""舆情分析服务 - 编排爬取 + LLM 分析"""
import json
import logging
from datetime import datetime
from typing import List, Optional, Dict, Any

from analyzer.opinion_analyzer import analyze_posts
from crawler.manager import CrawlerManager
from crawler.models import classify_board
from storage import repositories as repo

logger = logging.getLogger(__name__)


class OpinionService:

    def __init__(self, crawler_manager: CrawlerManager):
        self.crawler = crawler_manager

    def run_full_analysis(self, max_posts_per_blogger: int = 50) -> Dict[str, Any]:
        """完整流程：爬取 → 分析 → 存储"""
        bloggers = repo.list_bloggers()
        if not bloggers:
            return {"error": "没有关注的博主，请先添加"}

        # 1. 采集帖子
        all_posts = self.crawler.fetch_all_bloggers(bloggers, max_posts_per_blogger)
        if not all_posts:
            return {"error": "未采集到任何帖子"}

        # 保存帖子到数据库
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
        saved = repo.save_posts(post_dicts)
        logger.info("保存 %d 条帖子 (总共 %d)", saved, len(all_posts))

        # 更新博主采集时间
        for b in bloggers:
            repo.update_blogger_fetch_time(b["id"])

        # 2. LLM 分析
        session_id = repo.create_session(len(all_posts))
        results = analyze_posts(post_dicts)

        # 3. 存储结果
        result_dicts = [
            {
                "stock_code": r.stock_code,
                "stock_name": r.stock_name,
                "attitude": r.attitude,
                "confidence": r.confidence,
                "key_points": r.key_points,
                "risk_signals": r.risk_signals,
                "mentioned_by": r.mentioned_by,
                "mention_count": r.mention_count,
                "board_type": r.board_type,
            }
            for r in results
        ]
        repo.save_results(result_dicts, session_id)
        repo.update_session(session_id, stock_count=len(results), status="done")

        # 4. 保存分析历史记录
        import uuid
        from analyzer.opinion_analyzer import analyze_sentiment
        sentiment = analyze_sentiment(post_dicts)
        repo.save_analysis_history(
            history_id=str(uuid.uuid4()),
            analysis_type="batch",
            post_count=len(all_posts),
            stock_count=len(results),
            sentiment=sentiment,
            results_json=json.dumps(result_dicts, ensure_ascii=False),
            session_id=session_id,
        )

        return {
            "session_id": session_id,
            "posts_collected": len(all_posts),
            "stocks_found": len(results),
            "results": result_dicts,
        }

    def get_snapshot(self, hours: int = 24, session_id: Optional[str] = None) -> Dict[str, Any]:
        """舆情快照"""
        results = repo.get_latest_results(session_id=session_id, hours=hours)
        for r in results:
            for field in ("key_points", "risk_signals", "mentioned_by"):
                if isinstance(r.get(field), str):
                    try:
                        r[field] = json.loads(r[field])
                    except (json.JSONDecodeError, TypeError):
                        r[field] = []
        return {
            "hours": hours,
            "session_id": session_id,
            "count": len(results),
            "results": results,
        }

    def get_watchlist(self, hours: int = 24, session_id: Optional[str] = None) -> Dict[str, Any]:
        """待分析清单（按板块分组）"""
        results = repo.get_latest_results(session_id=session_id, hours=hours)
        grouped = {}
        for r in results:
            bt = r.get("board_type", "未知")
            if bt not in grouped:
                grouped[bt] = []
            for field in ("key_points", "risk_signals", "mentioned_by"):
                if isinstance(r.get(field), str):
                    try:
                        r[field] = json.loads(r[field])
                    except (json.JSONDecodeError, TypeError):
                        r[field] = []
            grouped[bt].append(r)

        return {
            "hours": hours,
            "total_stocks": len(results),
            "boards": grouped,
        }

    def get_sessions(self) -> List[Dict[str, Any]]:
        return repo.get_sessions()
