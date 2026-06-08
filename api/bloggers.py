# -*- coding: utf-8 -*-
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import Optional, List
import os
from crawler.manager import CrawlerManager
from service.blogger_service import add_blogger, list_bloggers, delete_blogger, update_fetch_time, save_posts, get_posts

router = APIRouter()

_delay = float(os.getenv("CRAWL_REQUEST_DELAY_SECONDS", "3"))
_manager = CrawlerManager(xueqiu_cookie=os.getenv("XUEQIU_COOKIE", ""), request_delay=_delay)


class AddByUrlRequest(BaseModel):
    url: str


@router.post("/url")
def add_by_url(req: AddByUrlRequest):
    info = _manager.resolve_blogger_from_url(req.url)
    if not info:
        raise HTTPException(status_code=400, detail="无法识别 URL")
    profile = _manager.fetch_blogger_info(info["platform"], info["blogger_id"])
    if not profile:
        raise HTTPException(status_code=400, detail="无法获取博主信息")
    pk = add_blogger(info["platform"], info["blogger_id"], profile.blogger_name,
                     profile.profile_url, profile.follower_count)
    return {"id": pk, "platform": info["platform"], "blogger_id": info["blogger_id"],
            "blogger_name": profile.blogger_name}


@router.get("")
def get_bloggers():
    return {"bloggers": list_bloggers()}


@router.delete("/{blogger_id}")
def remove_blogger(blogger_id: str):
    if not delete_blogger(blogger_id):
        raise HTTPException(status_code=404, detail="博主不存在")
    return {"ok": True}
