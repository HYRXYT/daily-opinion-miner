# -*- coding: utf-8 -*-
"""实时流式采集服务 — 定时轮询 + 增量去重 + SSE 推送"""
import asyncio
import json
import logging
import os
import time
from datetime import datetime
from typing import AsyncGenerator, Dict, List, Optional, Set

from storage.database import get_connection
from storage import repositories as repo

logger = logging.getLogger(__name__)


class RealtimeService:
    """管理实时采集和 SSE 推送"""

    def __init__(self):
        self._subscribers: List[asyncio.Queue] = []
        self._running = False
        self._task: Optional[asyncio.Task] = None
        self._seen_ids: Set[str] = set()  # 本会话已见的帖子ID，避免重复推送

    async def start(self, crawler_manager, interval_seconds: int = 30):
        """启动定时采集任务"""
        if self._running:
            return
        self._running = True
        self._task = asyncio.create_task(self._poll_loop(crawler_manager, interval_seconds))
        logger.info("实时采集已启动，间隔 %d 秒", interval_seconds)

    async def stop(self):
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        logger.info("实时采集已停止")

    async def _poll_loop(self, crawler_manager, interval: int):
        """定时轮询所有博主"""
        while self._running:
            try:
                bloggers = repo.list_bloggers()
                if not bloggers:
                    await asyncio.sleep(interval)
                    continue

                all_new_posts = []
                for b in bloggers:
                    try:
                        platform = b.get("platform", "")
                        blogger_id = b.get("blogger_id", "")
                        crawler = crawler_manager.get_crawler(platform)
                        if not crawler:
                            continue

                        # 获取博主帖子
                        posts = crawler.fetch_posts(blogger_id, max_posts=20)

                        # 同时抓取每条帖子的评论区
                        comment_posts = []
                        for p in posts[:5]:  # 只对最新5条帖子抓评论
                            try:
                                comments = crawler.fetch_comments(p.post_id, max_comments=10)
                                for c in comments:
                                    comment_content = f"[{c.get('author', '')}] {c.get('content', '')}"
                                    if comment_content.strip() and comment_content != "[]":
                                        comment_posts.append(type('obj', (object,), {
                                            'platform': p.platform,
                                            'blogger_id': p.blogger_id,
                                            'blogger_name': p.blogger_name,
                                            'post_id': f"{p.post_id}_cmt_{hash(comment_content) & 0xFFFFFFFF}",
                                            'content': comment_content,
                                            'publish_time': p.publish_time,
                                            'post_url': p.post_url,
                                            'reply_to': p.post_id,
                                            'likes': c.get('likes', 0),
                                            'reposts': 0,
                                        })())
                            except Exception:
                                pass

                        # 合并帖子和评论
                        all_raw = posts + comment_posts

                        post_dicts = [
                            {
                                "platform": p.platform,
                                "blogger_id": p.blogger_id,
                                "blogger_name": p.blogger_name,
                                "post_id": p.post_id,
                                "content": p.content,
                                "publish_time": p.publish_time.isoformat(),
                                "post_url": p.post_url,
                                "reply_to": p.reply_to,
                                "likes": p.likes,
                                "reposts": p.reposts,
                            }
                            for p in all_raw
                        ]

                        saved = repo.save_posts(post_dicts)
                        if saved > 0:
                            # 找出新入库的帖子
                            new_posts = self._find_new_posts(post_dicts)
                            all_new_posts.extend(new_posts)

                        repo.update_blogger_fetch_time(b["id"])
                    except Exception as e:
                        logger.debug("实时采集博主 %s 失败: %s", b.get("blogger_name"), e)

                # 推送新帖子给所有订阅者
                if all_new_posts:
                    logger.info("实时采集发现 %d 条新帖子", len(all_new_posts))
                    for post in all_new_posts:
                        await self._broadcast({
                            "type": "new_post",
                            "data": post,
                            "timestamp": datetime.now().isoformat(),
                        })

            except Exception as e:
                logger.error("实时采集循环异常: %s", e)

            await asyncio.sleep(interval)

    def _find_new_posts(self, posts: List[Dict]) -> List[Dict]:
        """找出未见过的新帖子"""
        new = []
        for p in posts:
            pid = p.get("post_id", "")
            if pid and pid not in self._seen_ids:
                self._seen_ids.add(pid)
                new.append(p)
        return new

    async def _broadcast(self, message: Dict):
        """推送给所有 SSE 订阅者"""
        dead = []
        for q in self._subscribers:
            try:
                q.put_nowait(message)
            except asyncio.QueueFull:
                dead.append(q)
        for q in dead:
            self._subscribers.remove(q)

    def subscribe(self) -> asyncio.Queue:
        """订阅 SSE 流"""
        q = asyncio.Queue(maxsize=100)
        self._subscribers.append(q)
        return q

    def unsubscribe(self, q: asyncio.Queue):
        """取消订阅"""
        if q in self._subscribers:
            self._subscribers.remove(q)

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def subscriber_count(self) -> int:
        return len(self._subscribers)


# 全局实例
realtime_service = RealtimeService()
