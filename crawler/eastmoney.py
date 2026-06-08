# -*- coding: utf-8 -*-
"""东方财富股吧博主爬取器"""
import logging
import re
import time
from datetime import datetime
from typing import List, Optional

import requests
from bs4 import BeautifulSoup

from crawler.base import BaseCrawler
from crawler.models import BloggerPost, BloggerProfile

logger = logging.getLogger(__name__)

DEFAULT_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}


class EastmoneyCrawler(BaseCrawler):
    platform = "eastmoney"

    def __init__(self, request_delay: float = 3.0):
        self.session = requests.Session()
        self.session.headers.update(DEFAULT_HEADERS)
        self.request_delay = request_delay

    def parse_profile_url(self, url: str) -> Optional[str]:
        """解析东方财富用户主页 URL，提取 uid
        支持格式：
        - https://guba.eastmoney.com/list,uid_1234567890.html
        - https://i.eastmoney.com/1234567890
        - https://guba.eastmoney.com/remenba,uid_1234567890.html
        """
        # guba 格式
        match = re.search(r"uid[_=](\d+)", url)
        if match:
            return match.group(1)
        # i.eastmoney 格式
        match = re.search(r"i\.eastmoney\.com/(\d+)", url)
        if match:
            return match.group(1)
        # 纯数字 ID
        match = re.search(r"eastmoney\.com.*?/(\d{6,})", url)
        if match:
            return match.group(1)
        return None

    def fetch_profile(self, blogger_id: str) -> Optional[BloggerProfile]:
        """获取东方财富用户信息（从股吧主页解析）"""
        try:
            time.sleep(self.request_delay)
            resp = self.session.get(
                f"https://guba.eastmoney.com/list,uid_{blogger_id}.html",
                timeout=10,
            )
            if resp.status_code != 200:
                logger.warning("东方财富用户页获取失败: %s", resp.status_code)
                return None

            resp.encoding = "utf-8"
            soup = BeautifulSoup(resp.text, "lxml")

            name = ""
            name_el = soup.select_one(".user-name, .name, h1")
            if name_el:
                name = name_el.get_text(strip=True)

            followers = 0
            follower_el = soup.select_one(".fans, .follower-count")
            if follower_el:
                m = re.search(r"([\d.]+)[万w]", follower_el.get_text())
                if m:
                    followers = int(float(m.group(1)) * 10000)
                else:
                    m2 = re.search(r"(\d+)", follower_el.get_text())
                    if m2:
                        followers = int(m2.group(1))

            return BloggerProfile(
                platform="eastmoney",
                blogger_id=str(blogger_id),
                blogger_name=name or f"东财用户{blogger_id}",
                profile_url=f"https://guba.eastmoney.com/list,uid_{blogger_id}.html",
                follower_count=followers,
            )
        except Exception as e:
            logger.error("东方财富用户信息解析失败: %s", e)
            return None

    def fetch_posts(self, blogger_id: str, max_posts: int = 50) -> List[BloggerPost]:
        """获取东方财富股吧用户帖子列表"""
        posts = []
        page = 1

        while len(posts) < max_posts:
            try:
                time.sleep(self.request_delay)
                resp = self.session.get(
                    f"https://guba.eastmoney.com/list,uid_{blogger_id}_{page}.html",
                    timeout=15,
                )
                if resp.status_code != 200:
                    break

                resp.encoding = "utf-8"
                soup = BeautifulSoup(resp.text, "lxml")

                # 股吧帖子列表通常在 .articleh 或类似容器中
                items = soup.select(".articleh, .listitem, tr[class*='post']")
                if not items:
                    # 尝试备用选择器
                    items = soup.select("div.post_list li, div.normal_post")

                if not items:
                    logger.info("东方财富股吧未找到帖子 (page=%s)", page)
                    break

                for item in items:
                    try:
                        link_el = item.select_one("a[href*='news'], a[href*='detail'], a.tit")
                        if not link_el:
                            link_el = item.select_one("a")
                        if not link_el:
                            continue

                        title = link_el.get_text(strip=True)
                        href = link_el.get("href", "")
                        if href and not href.startswith("http"):
                            href = "https:" + href if href.startswith("//") else "https://guba.eastmoney.com" + href

                        # 提取帖子ID
                        post_id_match = re.search(r",(\d+)\.html", href) or re.search(r"/(\d+)\.html", href)
                        post_id = post_id_match.group(1) if post_id_match else href

                        # 提取时间
                        time_el = item.select_one(".ltime, .time, td:last-child")
                        pub_time = datetime.now()
                        if time_el:
                            time_text = time_el.get_text(strip=True)
                            try:
                                if re.match(r"\d{2}-\d{2}", time_text):
                                    pub_time = datetime.strptime(f"2026-{time_text}", "%Y-%m-%d")
                                elif ":" in time_text:
                                    pub_time = datetime.now()
                            except ValueError:
                                pass

                        # 提取阅读/评论数
                        nums = item.select("td, .num, .read")
                        likes = 0
                        if nums and len(nums) >= 2:
                            try:
                                likes = int(re.sub(r"[^\d]", "", nums[1].get_text()) or 0)
                            except ValueError:
                                pass

                        if title:
                            posts.append(BloggerPost(
                                platform="eastmoney",
                                blogger_id=str(blogger_id),
                                blogger_name="",
                                post_id=str(post_id),
                                content=title,
                                publish_time=pub_time,
                                post_url=href,
                                likes=likes,
                            ))
                    except Exception as e:
                        logger.debug("解析单条帖子失败: %s", e)
                        continue

                page += 1
                if page > 5:  # 最多5页
                    break
            except Exception as e:
                logger.error("东方财富股吧列表解析失败: %s", e)
                break

        return posts[:max_posts]
