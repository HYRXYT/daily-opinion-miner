# -*- coding: utf-8 -*-
"""B站（Bilibili）博主爬取器 — 支持视频/图文/动态，自动合并评论区，含 WBI 签名"""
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

DEFAULT_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Referer": "https://www.bilibili.com/",
}

# WBI 签名混淆表
_WBI_MIXIN_KEY_ENC_TAB = [
    46, 47, 18, 2, 53, 8, 23, 32, 15, 50, 10, 31, 58, 3, 45, 35,
    27, 43, 5, 49, 33, 9, 42, 19, 29, 28, 14, 39, 12, 38, 41, 13,
    37, 48, 7, 16, 24, 55, 40, 61, 26, 17, 0, 1, 60, 51, 30, 4,
    22, 25, 54, 21, 56, 59, 6, 63, 57, 62, 11, 36, 20, 34, 44, 52,
]


class BilibiliCrawler(BaseCrawler):
    platform = "bilibili"

    def __init__(self, request_delay: float = 3.0, cookie: Optional[str] = None):
        self.session = requests.Session()
        self.session.headers.update(DEFAULT_HEADERS)
        if cookie:
            self.session.headers["Cookie"] = cookie
        self.request_delay = request_delay
        self._wbi_img_key = ""
        self._wbi_sub_key = ""
        self._wbi_init()

    def _wbi_init(self):
        """初始化 WBI 签名密钥"""
        try:
            self.session.get("https://www.bilibili.com/", timeout=10)
            r = self.session.get("https://api.bilibili.com/x/web-interface/nav", timeout=10)
            data = r.json().get("data", {})
            wbi = data.get("wbi_img", {})
            self._wbi_img_key = wbi.get("img_url", "").split("/")[-1].split(".")[0]
            self._wbi_sub_key = wbi.get("sub_url", "").split("/")[-1].split(".")[0]
            logger.info("B站 WBI 签名初始化完成")
        except Exception as e:
            logger.warning("B站 WBI 初始化失败: %s", e)

    def _wbi_sign(self, params: dict) -> dict:
        """对请求参数进行 WBI 签名"""
        if not self._wbi_img_key or not self._wbi_sub_key:
            self._wbi_init()
        raw = self._wbi_img_key + self._wbi_sub_key
        mixin_key = "".join([raw[i] for i in _WBI_MIXIN_KEY_ENC_TAB])[:32]
        params["wts"] = int(time.time())
        params_sorted = dict(sorted(params.items()))
        query = urllib.parse.urlencode(params_sorted)
        w_rid = hashlib.md5((query + mixin_key).encode()).hexdigest()
        params_sorted["w_rid"] = w_rid
        return params_sorted

    def parse_profile_url(self, url: str) -> Optional[str]:
        match = re.search(r"space\.bilibili\.com/(\d+)", url)
        return match.group(1) if match else None

    def fetch_profile(self, blogger_id: str) -> Optional[BloggerProfile]:
        """获取B站用户信息 — 优先 Playwright 获取真实昵称"""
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
            page.goto(f"https://space.bilibili.com/{blogger_id}", timeout=30000)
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
                elif "的bilibili" in title:
                    name = title.split("的bilibili")[0].strip()
            except Exception:
                pass

            if not name:
                try:
                    name = page.locator(".header-name, .h-name, .user-name, h1").first.inner_text(timeout=3000)
                except Exception:
                    pass

            context.close()
            return BloggerProfile(
                platform="bilibili",
                blogger_id=str(blogger_id),
                blogger_name=name or f"B站用户{blogger_id}",
                profile_url=f"https://space.bilibili.com/{blogger_id}",
                follower_count=followers,
            )
        except Exception as e:
            logger.error("B站用户信息获取失败: %s", e)
            return self._fallback_profile(blogger_id)

    def _fallback_profile(self, blogger_id: str) -> BloggerProfile:
        return BloggerProfile(
            platform="bilibili",
            blogger_id=str(blogger_id),
            blogger_name=f"B站用户{blogger_id}",
            profile_url=f"https://space.bilibili.com/{blogger_id}",
        )

    def fetch_posts(self, blogger_id: str, max_posts: int = 50) -> List[BloggerPost]:
        """获取B站用户动态 — 视频自动合并评论区"""
        posts = []
        offset = ""

        while len(posts) < max_posts:
            try:
                time.sleep(self.request_delay)
                params = self._wbi_sign({
                    "host_mid": blogger_id,
                    "offset": offset,
                    "features": "itemOpusStyle,listOnlyfans,opusBigCover,onlyfansVote,decorationCard,onlyfansAssetsV2,forwardListHidden,ugcDelete",
                })
                resp = self.session.get(
                    "https://api.bilibili.com/x/polymer/web-dynamic/v1/feed/space",
                    params=params, timeout=15,
                )
                if resp.status_code != 200:
                    logger.warning("B站动态获取失败: %s", resp.status_code)
                    break
                data = resp.json()
                if data.get("code") != 0:
                    logger.warning("B站动态API错误: %s", data.get("message"))
                    break
                items = data.get("data", {}).get("items", [])
                if not items:
                    break
                offset = data.get("data", {}).get("offset", "")
                for item in items:
                    try:
                        post = self._parse_dynamic(item, blogger_id)
                        if post:
                            posts.append(post)
                    except Exception as e:
                        logger.debug("解析B站动态失败: %s", e)
                if not data.get("data", {}).get("has_more", False):
                    break
            except Exception as e:
                logger.error("B站动态获取异常: %s", e)
                break
        return posts[:max_posts]

    def _parse_dynamic(self, item: dict, blogger_id: str) -> Optional[BloggerPost]:
        """解析单条B站动态 — 视频自动合并评论区"""
        dyn_id = item.get("id_str", "")
        modules = item.get("modules", {})
        author = modules.get("module_author", {})
        desc = modules.get("module_dynamic", {})
        major = desc.get("major") or {}
        dyn_type = item.get("type", "")

        blogger_name = author.get("name", "")
        pub_ts = author.get("pub_ts", 0)
        try:
            pub_ts = int(pub_ts)
        except (TypeError, ValueError):
            pub_ts = 0
        pub_time = datetime.fromtimestamp(pub_ts) if pub_ts > 0 else datetime.now()

        content_parts = []
        content_type = "text"
        aid = ""

        # 文字描述
        desc_text = desc.get("desc", {})
        if isinstance(desc_text, dict):
            content_parts.append(desc_text.get("text", ""))
        elif isinstance(desc_text, str):
            content_parts.append(desc_text)

        # 转发动态
        orig = item.get("orig", {})
        if orig:
            orig_desc = (orig.get("modules") or {}).get("module_dynamic", {}).get("desc", {})
            if isinstance(orig_desc, dict):
                content_parts.append(f"[转发] {orig_desc.get('text', '')}")

        # 视频类型
        if dyn_type == "DYNAMIC_TYPE_AV" or major.get("type") == "MAJOR_TYPE_ARCHIVE":
            content_type = "video"
            archive = major.get("archive") or {}
            video_title = archive.get("title", "")
            video_desc = archive.get("desc", "")
            aid = str(archive.get("aid", ""))
            if video_title:
                content_parts.insert(0, f"[视频] {video_title}")
            if video_desc:
                content_parts.append(f"视频简介: {video_desc}")

        # 图文类型
        elif major.get("type") == "MAJOR_TYPE_OPUS":
            content_type = "article"
            opus = major.get("opus") or {}
            if opus.get("title"):
                content_parts.insert(0, opus["title"])
            summary = (opus.get("summary") or {}).get("text", "")
            if summary:
                content_parts.append(summary)

        content = " ".join(p for p in content_parts if p).strip()
        if not content and content_type == "text":
            return None

        # 视频动态：自动拉取评论区合并
        if content_type == "video" and aid:
            comments = self._fetch_comments(aid, max_comments=20)
            if comments:
                comment_lines = [f"[评论-{c['author']}] {c['content']}" for c in comments if c.get("content")]
                content = f"{content}\n\n--- 评论区 ---\n" + "\n".join(comment_lines)

        post_url = f"https://www.bilibili.com/video/{archive.get('bvid', '')}" if content_type == "video" else f"https://space.bilibili.com/{blogger_id}/dynamic"

        return BloggerPost(
            platform="bilibili",
            blogger_id=str(blogger_id),
            blogger_name=blogger_name,
            post_id=dyn_id,
            content=self._clean_html(content),
            publish_time=pub_time,
            post_url=post_url,
        )

    def _fetch_comments(self, oid: str, max_comments: int = 20) -> List[Dict]:
        """获取B站视频/动态的评论"""
        comments = []
        for reply_type in [1, 17]:  # 1=视频, 17=动态
            try:
                time.sleep(self.request_delay)
                resp = self.session.get(
                    "https://api.bilibili.com/x/v2/reply/main",
                    params={"type": reply_type, "oid": oid, "mode": 3, "next": 0},
                    timeout=15,
                )
                if resp.status_code != 200:
                    continue
                data = resp.json()
                if data.get("code") != 0:
                    continue
                replies = data.get("data", {}).get("replies", [])
                if not replies:
                    continue
                for r in replies:
                    msg = (r.get("content") or {}).get("message", "").strip()
                    if msg:
                        comments.append({"author": (r.get("member") or {}).get("uname", ""), "content": msg, "likes": r.get("like", 0)})
                    for sr in (r.get("replies") or [])[:3]:
                        sub_msg = (sr.get("content") or {}).get("message", "").strip()
                        if sub_msg:
                            comments.append({"author": (sr.get("member") or {}).get("uname", ""), "content": sub_msg, "likes": sr.get("like", 0)})
                    if len(comments) >= max_comments:
                        break
                if comments:
                    break
            except Exception as e:
                logger.debug("B站评论获取失败: %s", e)
        return comments[:max_comments]

    def fetch_comments(self, post_id: str, max_comments: int = 50) -> List[Dict]:
        return self._fetch_comments(post_id, max_comments)
