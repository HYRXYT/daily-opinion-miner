# -*- coding: utf-8 -*-
"""爬取管理器 - 统一调度各平台爬取器"""
import logging
from typing import Dict, List, Optional

from crawler.base import BaseCrawler
from crawler.models import BloggerPost, BloggerProfile
from crawler.xueqiu import XueqiuCrawler
from crawler.eastmoney import EastmoneyCrawler
from crawler.bilibili import BilibiliCrawler
from crawler.xiaohongshu import XiaohongshuCrawler

logger = logging.getLogger(__name__)


class CrawlerManager:
    """统一管理各平台爬取器"""

    def __init__(self, xueqiu_cookie: Optional[str] = None,
                 bilibili_cookie: Optional[str] = None,
                 xiaohongshu_cookie: Optional[str] = None,
                 request_delay: float = 5.0):
        self._crawlers: Dict[str, BaseCrawler] = {
            "xueqiu": XueqiuCrawler(cookie=xueqiu_cookie, request_delay=request_delay),
            "eastmoney": EastmoneyCrawler(request_delay=request_delay),
            "bilibili": BilibiliCrawler(cookie=bilibili_cookie, request_delay=request_delay),
            "xiaohongshu": XiaohongshuCrawler(cookie=xiaohongshu_cookie, request_delay=request_delay),
        }

    def get_crawler(self, platform: str) -> Optional[BaseCrawler]:
        return self._crawlers.get(platform)

    def resolve_blogger_from_url(self, url: str) -> Optional[Dict[str, str]]:
        """从 URL 自动识别平台并解析博主 ID"""
        for platform, crawler in self._crawlers.items():
            blogger_id = crawler.parse_profile_url(url)
            if blogger_id:
                return {"platform": platform, "blogger_id": blogger_id}
        return None

    def fetch_blogger_info(self, platform: str, blogger_id: str) -> Optional[BloggerProfile]:
        crawler = self.get_crawler(platform)
        if not crawler:
            logger.error("不支持的平台: %s", platform)
            return None
        return crawler.fetch_profile(blogger_id)

    def fetch_posts(self, platform: str, blogger_id: str,
                    max_posts: int = 50) -> List[BloggerPost]:
        crawler = self.get_crawler(platform)
        if not crawler:
            logger.error("不支持的平台: %s", platform)
            return []
        return crawler.fetch_posts(blogger_id, max_posts)

    def fetch_all_bloggers(self, bloggers: List[Dict],
                           max_posts_per_blogger: int = 50) -> List[BloggerPost]:
        """批量采集所有博主的帖子"""
        all_posts = []
        for b in bloggers:
            platform = b.get("platform", "")
            blogger_id = b.get("blogger_id", "")
            blogger_name = b.get("blogger_name", "")
            if not platform or not blogger_id:
                continue

            logger.info("采集博主: %s (%s/%s)", blogger_name, platform, blogger_id)
            posts = self.fetch_posts(platform, blogger_id, max_posts_per_blogger)
            logger.info("  获取 %d 条帖子", len(posts))
            all_posts.extend(posts)

        return all_posts
