# -*- coding: utf-8 -*-
"""爬取器抽象基类"""
from abc import ABC, abstractmethod
from typing import List, Optional, Dict, Any

from crawler.models import BloggerPost, BloggerProfile


class BaseCrawler(ABC):
    """博主爬取器基类"""

    platform: str = ""

    @abstractmethod
    def fetch_profile(self, blogger_id: str) -> Optional[BloggerProfile]:
        """获取博主信息"""
        ...

    @abstractmethod
    def fetch_posts(self, blogger_id: str, max_posts: int = 50) -> List[BloggerPost]:
        """获取博主最新帖子"""
        ...

    @abstractmethod
    def parse_profile_url(self, url: str) -> Optional[str]:
        """从 URL 解析博主 ID"""
        ...

    def fetch_comments(self, post_id: str, max_comments: int = 50) -> List[Dict]:
        """获取帖子评论区内容（子类可覆盖）"""
        return []

    @staticmethod
    def _clean_html(text: str) -> str:
        import re
        text = re.sub(r"<[^>]+>", "", text)
        text = re.sub(r"\s+", " ", text).strip()
        return text
