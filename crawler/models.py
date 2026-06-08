# -*- coding: utf-8 -*-
"""数据模型定义"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import List, Optional


@dataclass
class BloggerProfile:
    platform: str               # "xueqiu" | "eastmoney"
    blogger_id: str             # 平台用户ID
    blogger_name: str           # 昵称
    profile_url: str            # 主页链接
    follower_count: int = 0
    tags: List[str] = field(default_factory=list)
    description: str = ""


@dataclass
class BloggerPost:
    platform: str
    blogger_id: str
    blogger_name: str
    post_id: str
    content: str
    publish_time: datetime
    post_url: str
    reply_to: Optional[str] = None
    likes: int = 0
    reposts: int = 0


@dataclass
class OpinionResult:
    stock_code: str
    stock_name: str
    attitude: str               # "看好" | "看空" | "中性" | "讨论"
    confidence: float           # 0-1
    key_points: List[str] = field(default_factory=list)
    risk_signals: List[str] = field(default_factory=list)
    mentioned_by: List[dict] = field(default_factory=list)
    mention_count: int = 1
    board_type: str = "主板"     # "主板" | "创业板" | "科创板" | "港股" | "美股"


BOARD_TYPE_MAP = {
    "300": "创业板", "301": "创业板",
    "688": "科创板", "689": "科创板",
    "83": "北交所", "87": "北交所", "43": "北交所",
    "60": "沪市主板", "601": "沪市主板", "603": "沪市主板", "605": "沪市主板",
    "000": "深市主板", "001": "深市主板", "002": "深市主板", "003": "深市主板",
}


def classify_board(stock_code: str) -> str:
    code = stock_code.strip().upper()
    if code.startswith("HK"):
        return "港股"
    if code.isalpha() or "." in code:
        return "美股"
    digits = "".join(c for c in code if c.isdigit())
    for prefix in sorted(BOARD_TYPE_MAP.keys(), key=len, reverse=True):
        if digits.startswith(prefix):
            return BOARD_TYPE_MAP[prefix]
    return "未知"
