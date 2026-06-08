# -*- coding: utf-8 -*-
from fastapi import APIRouter, Query
from service.scorer import get_blogger_score, get_all_scores, get_market_state
from service.opinion_service import _save_results, get_snapshot
from storage.database import get_connection
from datetime import datetime

router = APIRouter()


@router.get("/scores")
def api_scores(period: int = Query(7, ge=1, le=90)):
    return {"period_days": period, "count": 0, "scores": get_all_scores(period)}


@router.get("/scores/{blogger_id}")
def api_score(blogger_id: str, period: int = Query(7, ge=1, le=90)):
    return get_blogger_score(blogger_id, period)


@router.post("/profile/{blogger_id}")
def api_extract_profile(blogger_id: str):
    from analyzer.opinion_analyzer import extract_mentions
    from service.blogger_service import get_posts
    import json
    conn = get_connection()
    try:
        rows = conn.execute("SELECT * FROM posts WHERE blogger_id=? AND publish_time>datetime('now','-30 days') ORDER BY publish_time DESC LIMIT 50", (blogger_id,)).fetchall()
        posts = [dict(r) for r in rows]
    finally:
        conn.close()
    if not posts:
        raise HTTPException(status_code=404, detail="无帖子数据")
    text = "\n".join(f"[{str(p.get('publish_time',''))[:10]}] {p.get('content','')}" for p in posts)[:6000]
    try:
        import litellm, os
        resp = litellm.completion(model=f"openai/{os.getenv('OPENAI_MODEL','mimo-v2.5-pro')}",
            api_key=os.getenv("OPENAI_API_KEY",""), api_base=os.getenv("OPENAI_BASE_URL",""),
            messages=[{"role":"system","content":"分析以下帖子，输出JSON：{\"sectors\":[\"板块\"],\"style\":\"风格\",\"hold_period\":\"周期\",\"risk_level\":\"激进/稳健/保守\",\"keywords\":[\"关键词\"]}"},
                       {"role":"user","content":text[:6000]}], temperature=0.2, max_tokens=500)
        raw = resp.choices[0].message.content.strip()
        import re
        m = re.search(r"\{.*\}", raw, re.DOTALL)
        profile = json.loads(m.group(0)) if m else {}
        conn = get_connection()
        try:
            conn.execute("INSERT OR REPLACE INTO blogger_profiles (blogger_id,sectors,style,hold_period,risk_level,keywords,updated_at) VALUES (?,?,?,?,?,?,?)",
                (blogger_id, json.dumps(profile.get("sectors",[]), ensure_ascii=False), profile.get("style",""),
                 profile.get("hold_period",""), profile.get("risk_level",""), json.dumps(profile.get("keywords",[]), ensure_ascii=False), datetime.now().isoformat()))
            conn.commit()
        finally:
            conn.close()
        return {"blogger_id": blogger_id, "profile": profile}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e)[:200])


@router.get("/profile/{blogger_id}")
def api_get_profile(blogger_id: str):
    conn = get_connection()
    try:
        row = conn.execute("SELECT * FROM blogger_profiles WHERE blogger_id=?", (blogger_id,)).fetchone()
        if not row:
            return {"blogger_id": blogger_id, "profile": None}
        d = dict(row)
        for f in ("sectors", "keywords"):
            if isinstance(d.get(f), str):
                try: d[f] = json.loads(d[f])
                except: d[f] = []
        return {"blogger_id": blogger_id, "profile": d}
    finally:
        conn.close()


@router.get("/market-state")
def api_market_state():
    return get_market_state()


@router.get("/history")
def api_history():
    conn = get_connection()
    try:
        rows = conn.execute("SELECT * FROM analysis_sessions ORDER BY created_at DESC LIMIT 20").fetchall()
        return {"history": [dict(r) for r in rows]}
    finally:
        conn.close()
