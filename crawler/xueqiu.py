# -*- coding: utf-8 -*-
"""雪球博主爬取器 - 使用 Playwright 绕过 WAF"""
import json
import logging
import re
import time
from datetime import datetime
from typing import Dict, List, Optional

from crawler.base import BaseCrawler
from crawler.models import BloggerPost, BloggerProfile

logger = logging.getLogger(__name__)

_browser = None
_playwright = None

_ANTI_DETECT_SCRIPT = """
    Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
    Object.defineProperty(navigator, 'plugins', {get: () => [1, 2, 3, 4, 5]});
    Object.defineProperty(navigator, 'languages', {get: () => ['zh-CN', 'zh', 'en']});
    window.chrome = {runtime: {}};
"""


def _get_browser():
    global _browser, _playwright
    if _browser is None or not _browser.is_connected():
        try:
            from playwright.sync_api import sync_playwright
            _playwright = sync_playwright().start()
            _browser = _playwright.chromium.launch(
                headless=True,
                args=[
                    "--no-sandbox",
                    "--disable-blink-features=AutomationControlled",
                    "--disable-dev-shm-usage",
                    "--disable-gpu",
                ],
            )
            logger.info("Playwright 浏览器已启动")
        except Exception as e:
            logger.error("Playwright 启动失败: %s", e)
            raise
    return _browser


def _close_browser():
    global _browser, _playwright
    try:
        if _browser:
            _browser.close()
        if _playwright:
            _playwright.stop()
    except Exception:
        pass
    _browser = None
    _playwright = None


def _wait_waf(page, max_wait=20):
    """等待 WAF 自动通过"""
    for _ in range(max_wait):
        time.sleep(2)
        try:
            title = page.title()
            if "验证" not in title and "Loading" not in title:
                return True
        except Exception:
            pass
    return False


class XueqiuCrawler(BaseCrawler):
    platform = "xueqiu"

    def __init__(self, cookie: Optional[str] = None, request_delay: float = 3.0):
        self.cookie = cookie  # 保留参数兼容，但 Playwright 不需要
        self.request_delay = request_delay

    def parse_profile_url(self, url: str) -> Optional[str]:
        match = re.search(r"xueqiu\.com/u/(\d+)", url)
        return match.group(1) if match else None

    def fetch_profile(self, blogger_id: str) -> Optional[BloggerProfile]:
        try:
            browser = _get_browser()
            context = browser.new_context(
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                           "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
                viewport={"width": 1920, "height": 1080},
                locale="zh-CN",
                timezone_id="Asia/Shanghai",
            )
            context.add_init_script(_ANTI_DETECT_SCRIPT)
            page = context.new_page()

            page.goto(f"https://xueqiu.com/u/{blogger_id}", timeout=30000)
            _wait_waf(page)
            time.sleep(3)

            # 从页面标题提取用户名（格式："昵称 - 雪球"）
            name = ""
            try:
                title = page.title().strip()
                if " - " in title:
                    name = title.split(" - ")[0].strip()
                elif "雪球" in title:
                    name = title.replace(" - 雪球", "").strip()
            except Exception:
                pass

            # 从页面提取粉丝数
            followers = 0
            try:
                body = page.inner_text("body")
                import re as _re
                m = _re.search(r"(\d+)\s*粉丝", body)
                if m:
                    followers = int(m.group(1))
            except Exception:
                pass

            if not name:
                name = f"雪球用户{blogger_id}"

            context.close()

            return BloggerProfile(
                platform="xueqiu",
                blogger_id=str(blogger_id),
                blogger_name=name,
                profile_url=f"https://xueqiu.com/u/{blogger_id}",
                follower_count=followers,
            )
        except Exception as e:
            logger.error("雪球用户信息获取失败: %s", e)
            return BloggerProfile(
                platform="xueqiu",
                blogger_id=str(blogger_id),
                blogger_name=f"雪球用户{blogger_id}",
                profile_url=f"https://xueqiu.com/u/{blogger_id}",
            )

    def fetch_posts(self, blogger_id: str, max_posts: int = 50) -> List[BloggerPost]:
        posts = []
        try:
            browser = _get_browser()
            context = browser.new_context(
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                           "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
                viewport={"width": 1920, "height": 1080},
                locale="zh-CN",
                timezone_id="Asia/Shanghai",
            )
            context.add_init_script(_ANTI_DETECT_SCRIPT)
            page = context.new_page()

            # 拦截 API 响应
            api_data = {"statuses": []}

            def handle_response(response):
                try:
                    if "statuses/user_timeline" in response.url and response.status == 200:
                        body = response.json()
                        if "statuses" in body:
                            api_data["statuses"].extend(body["statuses"])
                except Exception:
                    pass

            page.on("response", handle_response)

            page.goto(f"https://xueqiu.com/u/{blogger_id}", timeout=30000)
            _wait_waf(page)
            time.sleep(5)

            # 滚动加载更多帖子
            scroll_count = 0
            while len(api_data["statuses"]) < max_posts and scroll_count < 5:
                page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
                time.sleep(2)
                scroll_count += 1

            # 解析帖子
            for s in api_data["statuses"][:max_posts]:
                text = s.get("text", "") or s.get("description", "")
                text = self._clean_html(text)
                if not text:
                    continue

                created_ms = s.get("created_at", 0)
                if created_ms > 1000000000000:
                    pub_time = datetime.fromtimestamp(created_ms / 1000)
                elif created_ms > 0:
                    pub_time = datetime.fromtimestamp(created_ms)
                else:
                    pub_time = datetime.now()

                target = s.get("target", "")
                post_url = f"https://xueqiu.com{target}" if target and not target.startswith("http") else target

                posts.append(BloggerPost(
                    platform="xueqiu",
                    blogger_id=str(blogger_id),
                    blogger_name=s.get("user", {}).get("screen_name", ""),
                    post_id=str(s.get("id", "")),
                    content=text,
                    publish_time=pub_time,
                    post_url=post_url,
                    likes=s.get("like_count", 0),
                    reposts=s.get("retweet_count", 0),
                ))

            context.close()

        except Exception as e:
            logger.error("雪球帖子获取失败: %s", e)

        return posts[:max_posts]

    def fetch_comments(self, post_id: str, max_comments: int = 50) -> List[Dict]:
        """获取雪球帖子评论区"""
        comments = []
        try:
            browser = _get_browser()
            context = browser.new_context(
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                           "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
                viewport={"width": 1920, "height": 1080},
                locale="zh-CN",
                timezone_id="Asia/Shanghai",
            )
            context.add_init_script(_ANTI_DETECT_SCRIPT)
            page = context.new_page()

            # 拦截评论 API 响应
            captured_comments = []
            def on_resp(resp):
                if "statuses/comments" in resp.url and resp.status == 200:
                    try:
                        if "json" in resp.headers.get("content-type", ""):
                            data = resp.json()
                            for c in data.get("comments", []):
                                text = self._clean_html(c.get("text", ""))
                                if text:
                                    captured_comments.append({
                                        "author": c.get("user", {}).get("screen_name", ""),
                                        "content": text,
                                        "likes": c.get("like_count", 0),
                                        "reply_to": c.get("reply_comment_id"),
                                        "time": c.get("created_at", 0),
                                    })
                    except Exception:
                        pass

            page.on("response", on_resp)

            # 访问帖子详情页
            page.goto(f"https://xueqiu.com/{post_id}", timeout=30000)
            _wait_waf(page)
            time.sleep(3)

            # 滚动加载更多评论
            for _ in range(3):
                page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
                time.sleep(2)

            comments = captured_comments[:max_comments]
            context.close()

        except Exception as e:
            logger.error("雪球评论获取失败: %s", e)

        return comments
