# -*- coding: utf-8 -*-
"""雪球爬取器 - Playwright 绕过 WAF"""
import json
import logging
import re
import time
from datetime import datetime
from typing import Dict, List, Optional

from crawler.base import BaseCrawler
from crawler.models import BloggerPost, BloggerProfile

logger = logging.getLogger(__name__)

ANTI_DETECT = "Object.defineProperty(navigator,'webdriver',{get:()=>undefined});window.chrome={runtime:{}};"

_browser = None
_playwright = None


def _get_browser():
    global _browser, _playwright
    if _browser is None or not _browser.is_connected():
        from playwright.sync_api import sync_playwright
        _playwright = sync_playwright().start()
        _browser = _playwright.chromium.launch(
            headless=True, args=["--no-sandbox", "--disable-blink-features=AutomationControlled"])
    return _browser


def _wait_waf(page, max_wait=15):
    for _ in range(max_wait):
        time.sleep(2)
        try:
            t = page.title()
            if "验证" not in t and "Loading" not in t:
                return True
        except Exception:
            pass
    return False


def _close_browser():
    global _browser, _playwright
    try:
        if _browser: _browser.close()
        if _playwright: _playwright.stop()
    except Exception:
        pass
    _browser = _playwright = None


class XueqiuCrawler(BaseCrawler):
    platform = "xueqiu"

    def __init__(self, cookie: str = "", request_delay: float = 3.0):
        self.cookie = cookie
        self.request_delay = request_delay

    def parse_profile_url(self, url: str) -> Optional[str]:
        m = re.search(r"xueqiu\.com/u/(\d+)", url)
        return m.group(1) if m else None

    def _new_context(self, browser):
        ctx = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
            viewport={"width": 1920, "height": 1080}, locale="zh-CN", timezone_id="Asia/Shanghai")
        ctx.add_init_script(ANTI_DETECT)
        return ctx

    def fetch_profile(self, blogger_id: str) -> Optional[BloggerProfile]:
        try:
            browser = _get_browser()
            ctx = self._new_context(browser)
            page = ctx.new_page()
            page.goto(f"https://xueqiu.com/u/{blogger_id}", timeout=30000)
            _wait_waf(page)
            time.sleep(3)

            name = ""
            try:
                title = page.title().strip()
                if " - " in title:
                    name = title.split(" - ")[0].strip()
            except Exception:
                pass

            followers = 0
            try:
                body = page.inner_text("body")
                m = re.search(r"(\d[\d,]*)\s*粉丝", body)
                if m:
                    followers = int(m.group(1).replace(",", ""))
            except Exception:
                pass

            ctx.close()
            return BloggerProfile(platform="xueqiu", blogger_id=str(blogger_id),
                blogger_name=name or f"雪球用户{blogger_id}",
                profile_url=f"https://xueqiu.com/u/{blogger_id}", follower_count=followers)
        except Exception as e:
            logger.error("雪球用户获取失败: %s", e)
            return BloggerProfile(platform="xueqiu", blogger_id=str(blogger_id),
                blogger_name=f"雪球用户{blogger_id}", profile_url=f"https://xueqiu.com/u/{blogger_id}")

    def fetch_posts(self, blogger_id: str, max_posts: int = 50) -> List[BloggerPost]:
        posts = []
        try:
            browser = _get_browser()
            ctx = self._new_context(browser)
            page = ctx.new_page()
            api_data = {"statuses": []}
            def on_resp(resp):
                try:
                    if "statuses/user_timeline" in resp.url and resp.status == 200:
                        data = resp.json()
                        if "statuses" in data:
                            api_data["statuses"].extend(data["statuses"])
                except Exception:
                    pass
            page.on("response", on_resp)
            page.goto(f"https://xueqiu.com/u/{blogger_id}", timeout=30000)
            _wait_waf(page)
            time.sleep(5)
            for _ in range(3):
                page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
                time.sleep(2)
            for s in api_data["statuses"][:max_posts]:
                text = self._clean_html(s.get("text", "") or s.get("description", ""))
                if not text:
                    continue
                created_ms = s.get("created_at", 0)
                pub = datetime.fromtimestamp(created_ms / 1000) if created_ms > 1000000000000 else datetime.now()
                target = s.get("target", "")
                posts.append(BloggerPost(platform="xueqiu", blogger_id=str(blogger_id),
                    blogger_name=s.get("user", {}).get("screen_name", ""),
                    post_id=str(s.get("id", "")), content=text, publish_time=pub,
                    post_url=f"https://xueqiu.com{target}" if target else "",
                    likes=s.get("like_count", 0), reposts=s.get("retweet_count", 0)))
            ctx.close()
        except Exception as e:
            logger.error("雪球帖子获取失败: %s", e)
        return posts[:max_posts]

    def fetch_comments(self, post_id: str, max_comments: int = 50) -> List[Dict]:
        comments = []
        try:
            browser = _get_browser()
            ctx = self._new_context(browser)
            page = ctx.new_page()
            captured = []
            def on_resp(resp):
                if "statuses/comments" in resp.url and resp.status == 200:
                    try:
                        if "json" in resp.headers.get("content-type", ""):
                            for c in resp.json().get("comments", []):
                                msg = (c.get("content") or {}).get("message", "").strip()
                                if msg:
                                    captured.append({"author": (c.get("user") or {}).get("screen_name", ""), "content": msg, "likes": c.get("like_count", 0)})
                    except Exception:
                        pass
            page.on("response", on_resp)
            page.goto(f"https://xueqiu.com/{post_id}", timeout=30000)
            _wait_waf(page)
            time.sleep(3)
            for _ in range(3):
                page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
                time.sleep(2)
            ctx.close()
            comments = captured[:max_comments]
        except Exception as e:
            logger.error("雪球评论获取失败: %s", e)
        return comments
