# -*- coding: utf-8 -*-
"""爬取管理器"""
import logging
from typing import Dict, List, Optional

from crawler.base import BaseCrawler
from crawler.xueqiu import XueqiuCrawler
from crawler.bilibili import BilibiliCrawler

logger = logging.getLogger(__name__)


class CrawlerManager:
    def __init__(self, xueqiu_cookie: str = "", bilibili_cookie: str = "", request_delay: float = 3.0):
        self._crawlers: Dict[str, BaseCrawler] = {
            "xueqiu": XueqiuCrawler(cookie=xueqiu_cookie, request_delay=request_delay),
            "bilibili": BilibiliCrawler(cookie=bilibili_cookie, request_delay=request_delay),
        }

    def get_crawler(self, platform: str) -> Optional[BaseCrawler]:
        return self._crawlers.get(platform)

    def resolve_blogger_from_url(self, url: str) -> Optional[Dict[str, str]]:
        for platform, crawler in self._crawlers.items():
            blogger_id = crawler.parse_profile_url(url)
            if blogger_id:
                return {"platform": platform, "blogger_id": blogger_id}
        return None

    def fetch_blogger_info(self, platform: str, blogger_id: str) -> Optional[object]:
        crawler = self.get_crawler(platform)
        if not crawler:
            return None
        return crawler.fetch_profile(blogger_id)

    def fetch_posts(self, platform: str, blogger_id: str, max_posts: int = 50):
        crawler = self.get_crawler(platform)
        if not crawler:
            return []
        return crawler.fetch_posts(blogger_id, max_posts)

    def fetch_comments(self, platform: str, post_id: str, max_comments: int = 50) -> List[Dict]:
        crawler = self.get_crawler(platform)
        if not crawler:
            return []
        return crawler.fetch_comments(post_id, max_comments)

    def fetch_all_bloggers(self, bloggers: List[Dict], max_per_blogger: int = 50):
        all_posts = []
        for b in bloggers:
            posts = self.fetch_posts(b.get("platform", ""), b.get("blogger_id", ""), max_per_blogger)
            all_posts.extend(posts)
        return all_posts
