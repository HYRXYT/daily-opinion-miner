# -*- coding: utf-8 -*-
"""实时采集 API + SSE 流"""
import asyncio
import json
import os

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from crawler.manager import CrawlerManager
from service.realtime import realtime_service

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


@router.post("/start")
async def start_realtime(interval: int = 30):
    """启动实时采集"""
    await realtime_service.start(_manager, interval_seconds=interval)
    return {"status": "started", "interval": interval}


@router.post("/stop")
async def stop_realtime():
    """停止实时采集"""
    await realtime_service.stop()
    return {"status": "stopped"}


@router.get("/status")
def realtime_status():
    """实时采集状态"""
    return {
        "running": realtime_service.is_running,
        "subscribers": realtime_service.subscriber_count,
    }


@router.get("/stream")
async def stream():
    """SSE 流式推送新帖子"""

    async def event_generator():
        queue = realtime_service.subscribe()
        try:
            # 发送初始连接确认
            yield f"data: {json.dumps({'type': 'connected', 'timestamp': ''})}\n\n"

            while True:
                try:
                    message = await asyncio.wait_for(queue.get(), timeout=30)
                    yield f"data: {json.dumps(message, ensure_ascii=False)}\n\n"
                except asyncio.TimeoutError:
                    # 心跳
                    yield f": heartbeat\n\n"
                except asyncio.CancelledError:
                    break
        finally:
            realtime_service.unsubscribe(queue)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
