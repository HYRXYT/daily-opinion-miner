# -*- coding: utf-8 -*-
from fastapi import APIRouter
router = APIRouter()

@router.get("")
def health():
    return {"status": "ok", "service": "opinion-miner"}
