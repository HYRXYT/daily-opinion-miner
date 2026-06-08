# -*- coding: utf-8 -*-
"""博主爬取器基类"""
from abc import ABC, abstractmethod
from typing import List, Optional, Dict

from crawler.models import BloggerPost, BloggerProfile


class BaseCrawler(ABC):
    platform: str = ""

    @abstractmethod
    def fetch_profile(self, blogger_id: str) -> Optional[BloggerProfile]:
        ...

    @abstractmethod
    def fetch_posts(self, blogger_id: str, max_posts: int = 50) -> List[BloggerPost]:
        ...

    @abstractmethod
    def parse_profile_url(self, url: str) -> Optional[str]:
        ...

    def fetch_comments(self, post_id: str, max_comments: int = 50) -> List[Dict]:
        return []

    @staticmethod
    def _clean_html(text: str) -> str:
        import re
        text = re.sub(r"<[^>]+>", "", text)
        text = re.sub(r"\s+", " ", text).strip()
        return text
