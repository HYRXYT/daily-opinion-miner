# -*- coding: utf-8 -*-
"""LLM 配置 API"""
import os
from pathlib import Path

from fastapi import APIRouter
from pydantic import BaseModel
from typing import Optional

router = APIRouter()

ENV_PATH = Path(__file__).resolve().parent.parent / ".env"


class LLMConfig(BaseModel):
    api_base_url: str
    api_key: str
    model: str


class LLMTestRequest(BaseModel):
    api_base_url: str
    api_key: str
    model: str


def _read_env_config() -> dict:
    result = {}
    if ENV_PATH.exists():
        for line in ENV_PATH.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                result[k.strip()] = v.strip()
    return result


@router.get("")
def get_config():
    cfg = _read_env_config()
    key = cfg.get("OPENAI_API_KEY", "")
    if len(key) > 10:
        masked = key[:6] + "*" * (len(key) - 10) + key[-4:]
    else:
        masked = key
    return {
        "api_base_url": cfg.get("OPENAI_BASE_URL", ""),
        "api_key_masked": masked,
        "api_key_length": len(key),
        "model": cfg.get("OPENAI_MODEL", ""),
    }


@router.put("")
def update_config(req: LLMConfig):
    lines = []
    if ENV_PATH.exists():
        lines = ENV_PATH.read_text(encoding="utf-8").splitlines()

    updates = {
        "OPENAI_BASE_URL": req.api_base_url,
        "OPENAI_API_KEY": req.api_key,
        "OPENAI_MODEL": req.model,
    }

    new_lines = []
    seen = set()
    for line in lines:
        stripped = line.strip()
        key = stripped.split("=")[0].strip() if "=" in stripped else ""
        if key in updates:
            new_lines.append(f"{key}={updates[key]}")
            seen.add(key)
        else:
            new_lines.append(line)

    for k, v in updates.items():
        if k not in seen:
            new_lines.append(f"{k}={v}")

    ENV_PATH.write_text("\n".join(new_lines) + "\n", encoding="utf-8")

    # 同步到当前进程环境
    for k, v in updates.items():
        os.environ[k] = v

    return {"status": "ok", "message": "配置已保存，重启服务后生效"}


@router.post("/test")
def test_connection(req: LLMTestRequest):
    try:
        import litellm
        resp = litellm.completion(
            model=f"openai/{req.model}",
            api_key=req.api_key,
            api_base=req.api_base_url,
            messages=[{"role": "user", "content": "Say 'OK' in one word."}],
            max_tokens=10,
            timeout=15,
        )
        reply = resp.choices[0].message.content.strip()
        return {"status": "ok", "reply": reply}
    except Exception as e:
        return {"status": "error", "message": str(e)[:200]}
