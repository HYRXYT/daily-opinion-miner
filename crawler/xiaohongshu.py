# -*- coding: utf-8 -*-
"""小红书博主爬取器"""
import logging
import re
import time
from datetime import datetime
from typing import List, Optional

import requests

from crawler.base import BaseCrawler
from crawler.models import BloggerPost, BloggerProfile

logger = logging.getLogger(__name__)

DEFAULT_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Referer": "https://www.xiaohongshu.com/",
}


class XiaohongshuCrawler(BaseCrawler):
    platform = "xiaohongshu"

    def __init__(self, request_delay: float = 5.0, cookie: Optional[str] = None):
        self.session = requests.Session()
        self.session.headers.update(DEFAULT_HEADERS)
        if cookie:
            self.session.headers["Cookie"] = cookie
        self.request_delay = request_delay

    def parse_profile_url(self, url: str) -> Optional[str]:
        """解析小红书用户主页 URL，提取 user_id
        支持格式：
        - https://www.xiaohongshu.com/user/profile/5a1234567890abcdef123456
        - https://www.xiaohongshu.com/user/profile/xxx?xsec_token=xxx
        """
        match = re.search(r"xiaohongshu\.com/user/profile/([a-f0-9]+)", url)
        if match:
            return match.group(1)
        return None

    def fetch_profile(self, blogger_id: str) -> Optional[BloggerProfile]:
        """获取小红书用户信息 — 优先 Playwright"""
        from crawler.xueqiu import _get_browser, _wait_waf
        try:
            browser = _get_browser()
            context = browser.new_context(
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                           "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
                viewport={"width": 1920, "height": 1080}, locale="zh-CN",
            )
            context.add_init_script("Object.defineProperty(navigator,'webdriver',{get:()=>undefined});window.chrome={runtime:{}};")
            page = context.new_page()
            page.goto(f"https://www.xiaohongshu.com/user/profile/{blogger_id}", timeout=30000)
            _wait_waf(page)
            time.sleep(3)

            name = ""
            followers = 0
            try:
                body = page.inner_text("body")
                import re as _re
                m = _re.search(r"(\d[\d,]*)\s*粉丝", body)
                if m:
                    followers = int(m.group(1).replace(",", ""))
            except Exception:
                pass

            try:
                title = page.title().strip()
                if "的主页" in title:
                    name = title.split("的主页")[0].strip()
                elif "的" in title:
                    name = title.split("的")[0].strip()
            except Exception:
                pass

            if not name:
                try:
                    name = page.locator(".user-nickname, h1, .name").first.inner_text(timeout=3000)
                except Exception:
                    pass

            context.close()
            return BloggerProfile(
                platform="xiaohongshu",
                blogger_id=str(blogger_id),
                blogger_name=name or f"小红书用户{blogger_id}",
                profile_url=f"https://www.xiaohongshu.com/user/profile/{blogger_id}",
                follower_count=followers,
            )
        except Exception as e:
            logger.error("小红书用户信息获取失败: %s", e)
            return BloggerProfile(
                platform="xiaohongshu",
                blogger_id=str(blogger_id),
                blogger_name=f"小红书用户{blogger_id}",
                profile_url=f"https://www.xiaohongshu.com/user/profile/{blogger_id}",
            )

    def fetch_posts(self, blogger_id: str, max_posts: int = 50) -> List[BloggerPost]:
        """获取小红书用户笔记列表

        注意：小红书的 Web API 需要签名验证，直接请求可能被限制。
        这里提供基础框架，实际使用时可能需要：
        1. 配置有效的 cookie（登录状态）
        2. 或使用第三方工具（如 MediaCrawler）辅助采集
        """
        posts = []
        cursor = ""

        while len(posts) < max_posts:
            try:
                time.sleep(self.request_delay)
                # 小红书 Web API 获取用户笔记
                resp = self.session.get(
                    "https://edith.xiaohongshu.com/api/sns/web/v1/user_posted",
                    params={
                        "num": 20,
                        "cursor": cursor,
                        "user_id": blogger_id,
                    },
                    timeout=15,
                )
                if resp.status_code != 200:
                    logger.warning("小红书笔记获取失败: %s", resp.status_code)
                    break

                data = resp.json()
                if data.get("code") != 0:
                    logger.warning("小红书API错误: %s (可能需要登录cookie)", data.get("msg"))
                    break

                notes = data.get("data", {}).get("notes", [])
                if not notes:
                    break

                cursor = data.get("data", {}).get("cursor", "")

                for note in notes:
                    try:
                        note_info = note.get("note_card", note)
                        title = note_info.get("title", "")
                        desc = note_info.get("desc", "")
                        content = f"{title} {desc}".strip()
                        if not content:
                            continue

                        note_id = note.get("note_id", note.get("id", ""))
                        interact = note_info.get("interact_info", {})

                        posts.append(BloggerPost(
                            platform="xiaohongshu",
                            blogger_id=str(blogger_id),
                            blogger_name=note_info.get("user", {}).get("nickname", ""),
                            post_id=str(note_id),
                            content=self._clean_html(content),
                            publish_time=datetime.now(),  # 小红书 API 不总是返回精确时间
                            post_url=f"https://www.xiaohongshu.com/explore/{note_id}",
                            likes=int(interact.get("liked_count", "0").replace(",", "") or 0),
                        ))
                    except Exception as e:
                        logger.debug("解析小红书笔记失败: %s", e)

                if not data.get("data", {}).get("has_more", False):
                    break

            except Exception as e:
                logger.error("小红书笔记获取异常: %s", e)
                break

        return posts[:max_posts]
