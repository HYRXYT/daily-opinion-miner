# -*- coding: utf-8 -*-
"""实时采集 API"""
import asyncio, json, os, time
from datetime import datetime
from fastapi import APIRouter
from fastapi.responses import StreamingResponse

router = APIRouter()

_running = False
_subscribers = []


@router.post("/start")
async def start(interval: int = 30):
    global _running
    _running = True
    asyncio.create_task(_poll_loop(interval))
    return {"status": "started", "interval": interval}


@router.post("/stop")
async def stop():
    global _running
    _running = False
    return {"status": "stopped"}


@router.get("/status")
def status():
    return {"running": _running, "subscribers": len(_subscribers)}


@router.get("/stream")
async def stream():
    q = asyncio.Queue()
    _subscribers.append(q)

    async def gen():
        try:
            yield f"data: {json.dumps({'type': 'connected'})}\n\n"
            while True:
                try:
                    msg = await asyncio.wait_for(q.get(), timeout=30)
                    yield f"data: {json.dumps(msg, ensure_ascii=False)}\n\n"
                except asyncio.TimeoutError:
                    yield ": heartbeat\n\n"
        finally:
            if q in _subscribers:
                _subscribers.remove(q)

    return StreamingResponse(gen(), media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive"})


async def _poll_loop(interval: int):
    from crawler.manager import CrawlerManager
    from service.blogger_service import list_bloggers, save_posts, update_fetch_time
    from storage.database import get_connection

    mgr = CrawlerManager(
        xueqiu_cookie=os.getenv("XUEQIU_COOKIE", ""),
        bilibili_cookie=os.getenv("BILIBILI_COOKIE", ""),
        request_delay=float(os.getenv("CRAWL_REQUEST_DELAY_SECONDS", "3")))

    while _running:
        try:
            bloggers = list_bloggers()
            all_new = []
            for b in bloggers:
                try:
                    posts = mgr.fetch_posts(b.get("platform", ""), b.get("blogger_id", ""), 20)
                    post_dicts = [{"platform": p.platform, "blogger_id": p.blogger_id, "blogger_name": p.blogger_name,
                                    "post_id": p.post_id, "content": p.content, "publish_time": p.publish_time.isoformat(),
                                    "post_url": p.post_url, "reply_to": p.reply_to, "likes": p.likes, "reposts": p.reposts}
                                   for p in posts]
                    saved = save_posts(post_dicts)
                    if saved > 0:
                        for pd in post_dicts:
                            if pd.get("post_id"):
                                all_new.append(pd)
                    update_fetch_time(b["id"])
                except Exception as e:
                    logger.debug("实时采集 %s 失败: %s", b.get("blogger_name"), e)
            for post in all_new:
                for q in _subscribers[:]:
                    try: q.put_nowait({"type": "new_post", "data": post})
                    except: pass
        except Exception as e:
            logger.error("实时采集异常: %s", e)
        await asyncio.sleep(interval)

import logging
logger = logging.getLogger(__name__)
