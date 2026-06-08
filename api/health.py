# -*- coding: utf-8 -*-
"""健康检查"""
from fastapi import APIRouter

router = APIRouter()


@router.get("/health")
async def health():
    return {"status": "ok", "service": "opinion-miner"}
