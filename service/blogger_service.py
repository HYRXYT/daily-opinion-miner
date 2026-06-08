# -*- coding: utf-8 -*-
"""博主管理服务"""
import logging
from typing import List, Optional, Dict, Any

from crawler.manager import CrawlerManager
from storage import repositories as repo

logger = logging.getLogger(__name__)


class BloggerService:

    def __init__(self, crawler_manager: CrawlerManager):
        self.crawler = crawler_manager

    def add_from_url(self, url: str, tags: Optional[List[str]] = None) -> Dict[str, Any]:
        """从 URL 添加博主"""
        resolved = self.crawler.resolve_blogger_from_url(url)
        if not resolved:
            return {"error": "无法识别该 URL 的平台或博主 ID", "url": url}

        platform = resolved["platform"]
        blogger_id = resolved["blogger_id"]

        # 获取博主信息
        profile = self.crawler.fetch_blogger_info(platform, blogger_id)
        if not profile:
            return {"error": f"无法获取博主信息 ({platform}/{blogger_id})"}

        pk = repo.add_blogger(
            platform=platform,
            blogger_id=blogger_id,
            blogger_name=profile.blogger_name,
            profile_url=profile.profile_url,
            follower_count=profile.follower_count,
            tags=tags or [],
            description=profile.description,
        )
        return {
            "id": pk,
            "platform": platform,
            "blogger_id": blogger_id,
            "blogger_name": profile.blogger_name,
            "follower_count": profile.follower_count,
        }

    def add_manually(self, platform: str, blogger_id: str,
                     blogger_name: str = "", tags: Optional[List[str]] = None) -> Dict[str, Any]:
        """手动添加博主"""
        url_map = {
            "xueqiu": f"https://xueqiu.com/u/{blogger_id}",
            "eastmoney": f"https://guba.eastmoney.com/list,uid_{blogger_id}.html",
        }
        profile_url = url_map.get(platform, "")
        name = blogger_name or f"{platform}_{blogger_id}"

        pk = repo.add_blogger(
            platform=platform, blogger_id=blogger_id,
            blogger_name=name, profile_url=profile_url,
            tags=tags or [],
        )
        return {"id": pk, "platform": platform, "blogger_id": blogger_id, "blogger_name": name}

    def list_all(self) -> List[Dict[str, Any]]:
        bloggers = repo.list_bloggers()
        for b in bloggers:
            if isinstance(b.get("tags"), str):
                import json
                try:
                    b["tags"] = json.loads(b["tags"])
                except (json.JSONDecodeError, TypeError):
                    b["tags"] = []
        return bloggers

    def delete(self, blogger_pk: str) -> bool:
        return repo.delete_blogger(blogger_pk)

    def get(self, blogger_pk: str) -> Optional[Dict[str, Any]]:
        return repo.get_blogger(blogger_pk)
