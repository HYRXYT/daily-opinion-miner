# -*- coding: utf-8 -*-
"""B站爬取器 - Playwright + WBI 签名"""
import hashlib
import logging
import re
import time
import urllib.parse
from datetime import datetime
from typing import Dict, List, Optional

import requests

from crawler.base import BaseCrawler
from crawler.models import BloggerPost, BloggerProfile

logger = logging.getLogger(__name__)

ANTI_DETECT = "Object.defineProperty(navigator,'webdriver',{get:()=>undefined});window.chrome={runtime:{}};"
_WBI_ENC_TAB = [46,47,18,2,53,8,23,32,15,50,10,31,58,3,45,35,27,43,5,49,33,9,42,19,29,28,14,39,12,38,41,13,37,48,7,16,24,55,40,61,26,17,0,1,60,51,30,4,22,25,54,21,56,59,6,63,57,62,11,36,20,34,44,52]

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


class BilibiliCrawler(BaseCrawler):
    platform = "bilibili"

    def __init__(self, cookie: str = "", request_delay: float = 3.0):
        self.cookie = cookie
        self.request_delay = request_delay
        self._wbi_img = ""
        self._wbi_sub = ""
        self._init_wbi()

    def _init_wbi(self):
        try:
            s = requests.Session()
            s.get("https://www.bilibili.com/", timeout=10)
            r = s.get("https://api.bilibili.com/x/web-interface/nav", timeout=10)
            wbi = r.json().get("data", {}).get("wbi_img", {})
            self._wbi_img = wbi.get("img_url", "").split("/")[-1].split(".")[0]
            self._wbi_sub = wbi.get("sub_url", "").split("/")[-1].split(".")[0]
        except Exception:
            pass

    def _wbi_sign(self, params: dict) -> dict:
        if not self._wbi_img:
            self._init_wbi()
        raw = self._wbi_img + self._wbi_sub
        mixin_key = "".join([raw[i] for i in _WBI_ENC_TAB])[:32]
        params["wts"] = int(time.time())
        ps = dict(sorted(params.items()))
        query = urllib.parse.urlencode(ps)
        ps["w_rid"] = hashlib.md5((query + mixin_key).encode()).hexdigest()
        return ps

    def parse_profile_url(self, url: str) -> Optional[str]:
        m = re.search(r"space\.bilibili\.com/(\d+)", url)
        return m.group(1) if m else None

    def fetch_profile(self, blogger_id: str) -> Optional[BloggerProfile]:
        from crawler.xueqiu import _get_browser as gb, _wait_waf as wf
        try:
            browser = gb()
            ctx = browser.new_context(user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
                viewport={"width": 1920, "height": 1080}, locale="zh-CN")
            ctx.add_init_script(ANTI_DETECT)
            page = ctx.new_page()
            page.goto(f"https://space.bilibili.com/{blogger_id}", timeout=30000)
            wf(page)
            time.sleep(3)
            name, followers = "", 0
            try:
                title = page.title().strip()
                if "的主页" in title: name = title.split("的主页")[0].strip()
                elif "的bilibili" in title: name = title.split("的bilibili")[0].strip()
            except Exception:
                pass
            try:
                body = page.inner_text("body")
                m = re.search(r"(\d[\d,]*)\s*粉丝", body)
                if m: followers = int(m.group(1).replace(",", ""))
            except Exception:
                pass
            ctx.close()
            return BloggerProfile(platform="bilibili", blogger_id=str(blogger_id),
                blogger_name=name or f"B站用户{blogger_id}", profile_url=f"https://space.bilibili.com/{blogger_id}",
                follower_count=followers)
        except Exception as e:
            logger.error("B站用户获取失败: %s", e)
            return BloggerProfile(platform="bilibili", blogger_id=str(blogger_id),
                blogger_name=f"B站用户{blogger_id}", profile_url=f"https://space.bilibili.com/{blogger_id}")

    def fetch_posts(self, blogger_id: str, max_posts: int = 50) -> List[BloggerPost]:
        posts = []
        try:
            browser = _get_browser()
            ctx = browser.new_context(user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
                viewport={"width": 1920, "height": 1080}, locale="zh-CN")
            ctx.add_init_script(ANTI_DETECT)
            page = ctx.new_page()
            captured = []
            def on_resp(resp):
                try:
                    if "statuses/user_timeline" in resp.url and resp.status == 200:
                        data = resp.json()
                        if "statuses" in data: captured.extend(data["statuses"])
                except Exception:
                    pass
            page.on("response", on_resp)
            page.goto(f"https://space.bilibili.com/{blogger_id}", timeout=30000)
            _wait_waf(page)
            time.sleep(5)
            for _ in range(3):
                page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
                time.sleep(2)
            for s in captured[:max_posts]:
                desc_mod = s.get("modules", {}).get("module_dynamic", {})
                major = desc_mod.get("major") or {}
                text_parts = []
                dt = desc_mod.get("desc")
                if isinstance(dt, dict): text_parts.append(dt.get("text", ""))
                if major.get("type") == "MAJOR_TYPE_ARCHIVE":
                    archive = major.get("archive") or {}
                    if archive.get("title"): text_parts.insert(0, f"[视频] {archive['title']}")
                    if archive.get("desc"): text_parts.append(f"简介: {archive['desc']}")
                    aid = str(archive.get("aid", ""))
                else:
                    aid = ""
                content = " ".join(p for p in text_parts if p).strip()
                if not content: continue
                author = (s.get("modules") or {}).get("module_author", {})
                created_ms = author.get("pub_ts", 0)
                pub = datetime.fromtimestamp(created_ms) if created_ms > 0 else datetime.now()
                url = f"https://www.bilibili.com/video/{aid}" if aid else f"https://space.bilibili.com/{blogger_id}/dynamic"
                posts.append(BloggerPost(platform="bilibili", blogger_id=str(blogger_id),
                    blogger_name=author.get("name", ""), post_id=s.get("id_str", ""),
                    content=self._clean_html(content), publish_time=pub, post_url=url))
            ctx.close()
        except Exception as e:
            logger.error("B站帖子获取失败: %s", e)
        return posts[:max_posts]

    def fetch_comments(self, oid: str, max_comments: int = 50) -> List[Dict]:
        comments = []
        for reply_type in [1, 17]:
            try:
                time.sleep(self.request_delay)
                r = self.session_get(f"https://api.bilibili.com/x/v2/reply/main?type={reply_type}&oid={oid}&mode=3&next=0")
                if r.status_code != 200 or r.json().get("code") != 0:
                    continue
                for reply in (r.json().get("data", {}).get("replies") or []):
                    msg = (reply.get("content") or {}).get("message", "").strip()
                    if msg:
                        comments.append({"author": (reply.get("member") or {}).get("uname", ""), "content": msg, "likes": reply.get("like", 0)})
                    for sub in (reply.get("replies") or [])[:3]:
                        sub_msg = (sub.get("content") or {}).get("message", "").strip()
                        if sub_msg:
                            comments.append({"author": (sub.get("member") or {}).get("uname", ""), "content": sub_msg, "likes": sub.get("like", 0)})
                    if len(comments) >= max_comments: break
                if comments: break
            except Exception as e:
                logger.debug("B站评论获取失败: %s", e)
        return comments[:max_comments]

    def session_get(self, url, **kwargs):
        s = requests.Session()
        s.headers.update({"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36", "Referer": "https://www.bilibili.com/"})
        return s.get(url, **kwargs)
