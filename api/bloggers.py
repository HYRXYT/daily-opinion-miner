# -*- coding: utf-8 -*-
"""博主管理 API"""
import os
from typing import List, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from crawler.manager import CrawlerManager
from service.blogger_service import BloggerService

router = APIRouter()

_delay = float(os.getenv("CRAWL_REQUEST_DELAY_SECONDS", "5"))
_xq_cookie = os.getenv("XUEQIU_COOKIE")
_bili_cookie = os.getenv("BILIBILI_COOKIE")
_xhs_cookie = os.getenv("XIAOHONGSHU_COOKIE")
_manager = CrawlerManager(
    xueqiu_cookie=_xq_cookie,
    bilibili_cookie=_bili_cookie,
    xiaohongshu_cookie=_xhs_cookie,
    request_delay=_delay,
)
_service = BloggerService(_manager)


class AddBloggerByUrlRequest(BaseModel):
    url: str
    tags: Optional[List[str]] = None


class AddBloggerManualRequest(BaseModel):
    platform: str = Field(..., pattern="^(xueqiu|eastmoney|bilibili|xiaohongshu)$")
    blogger_id: str
    blogger_name: str = ""
    tags: Optional[List[str]] = None


@router.get("")
def list_bloggers():
    return {"bloggers": _service.list_all()}


@router.post("/url")
def add_blogger_by_url(req: AddBloggerByUrlRequest):
    result = _service.add_from_url(req.url, req.tags)
    if "error" in result:
        raise HTTPException(status_code=400, detail=result["error"])
    return result


@router.post("")
def add_blogger_manual(req: AddBloggerManualRequest):
    return _service.add_manually(req.platform, req.blogger_id, req.blogger_name, req.tags)


@router.get("/{blogger_pk}")
def get_blogger(blogger_pk: str):
    b = _service.get(blogger_pk)
    if not b:
        raise HTTPException(status_code=404, detail="博主不存在")
    return b


@router.delete("/{blogger_pk}")
def delete_blogger(blogger_pk: str):
    if not _service.delete(blogger_pk):
        raise HTTPException(status_code=404, detail="博主不存在")
    return {"status": "deleted"}
