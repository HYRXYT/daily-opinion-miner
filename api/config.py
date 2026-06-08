# -*- coding: utf-8 -*-
from fastapi import APIRouter
from pydantic import BaseModel
from typing import Optional
import os

router = APIRouter()

class ConfigUpdate(BaseModel):
    api_base_url: Optional[str] = None
    api_key: Optional[str] = None
    model: Optional[str] = None

class ConfigTest(BaseModel):
    api_base_url: str
    api_key: str
    model: str

@router.get("")
def get_config():
    cfg = {}
    try:
        with open(os.path.join(os.path.dirname(__file__), '..', '.env'), encoding='utf-8') as f:
            for line in f:
                if '=' in line and not line.startswith('#'):
                    k, v = line.strip().split('=', 1)
                    cfg[k] = v
    except Exception:
        pass
    key = cfg.get('OPENAI_API_KEY', '')
    masked = key[:6] + '*' * max(0, len(key)-10) + key[-4:] if len(key) > 10 else key
    return {"api_base_url": cfg.get('OPENAI_BASE_URL', ''),
            "api_key_masked": masked, "api_key_length": len(key),
            "model": cfg.get('OPENAI_MODEL', 'mimo-v2.5-pro')}


@router.put("")
def update_config(req: ConfigUpdate):
    env_path = os.path.join(os.path.dirname(__file__), '..', '.env')
    lines = []
    if os.path.exists(env_path):
        with open(env_path, encoding='utf-8') as f:
            lines = f.readlines()
    updates = {}
    if req.api_base_url is not None: updates['OPENAI_BASE_URL'] = req.api_base_url
    if req.api_key: updates['OPENAI_API_KEY'] = req.api_key
    if req.model is not None: updates['OPENAI_MODEL'] = req.model
    new_lines = []
    seen = set()
    for line in lines:
        k = line.strip().split('=')[0].strip() if '=' in line else ''
        if k in updates:
            new_lines.append(f"{k}={updates[k]}\n"); seen.add(k)
        else:
            new_lines.append(line)
    for k, v in updates.items():
        if k not in seen: new_lines.append(f"{k}={v}\n")
    with open(env_path, 'w', encoding='utf-8') as f:
        f.writelines(new_lines)
    for k, v in updates.items(): os.environ[k] = v
    return {"message": "配置已保存"}


@router.post("/test")
def test_config(req: ConfigTest):
    try:
        import litellm
        resp = litellm.completion(model=f"openai/{req.model}", api_key=req.api_key,
            api_base=req.api_base_url, messages=[{"role":"user","content":"Say OK"}], max_tokens=10, timeout=15)
        return {"status": "ok", "reply": resp.choices[0].message.content.strip()}
    except Exception as e:
        return {"status": "error", "message": str(e)[:200]}
