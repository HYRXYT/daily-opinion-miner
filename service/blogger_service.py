# -*- coding: utf-8 -*-
"""博主管理服务"""
import uuid
from datetime import datetime
from typing import Dict, List, Optional
from storage.database import get_connection


def add_blogger(platform: str, blogger_id: str, blogger_name: str, profile_url: str, follower_count: int = 0, tags: list = None) -> str:
    pk = str(uuid.uuid4())
    conn = get_connection()
    try:
        conn.execute("INSERT OR REPLACE INTO bloggers (id,platform,blogger_id,blogger_name,profile_url,follower_count,tags,added_at) VALUES (?,?,?,?,?,?,?,?)",
            (pk, platform, blogger_id, blogger_name, profile_url, follower_count, json.dumps(tags or []), datetime.now().isoformat()))
        conn.commit()
        return pk
    finally:
        conn.close()


def list_bloggers() -> List[Dict]:
    conn = get_connection()
    try:
        return [dict(r) for r in conn.execute("SELECT * FROM bloggers WHERE enabled=1 ORDER BY added_at DESC").fetchall()]
    finally:
        conn.close()


def get_blogger(blogger_pk: str) -> Optional[Dict]:
    conn = get_connection()
    try:
        row = conn.execute("SELECT * FROM bloggers WHERE id=?", (blogger_pk,)).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def delete_blogger(blogger_pk: str) -> bool:
    conn = get_connection()
    try:
        cur = conn.execute("DELETE FROM bloggers WHERE id=?", (blogger_pk,))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def update_fetch_time(blogger_pk: str):
    conn = get_connection()
    try:
        conn.execute("UPDATE bloggers SET last_fetched_at=? WHERE id=?", (datetime.now().isoformat(), blogger_pk))
        conn.commit()
    finally:
        conn.close()


def save_posts(posts: List[Dict]) -> int:
    import uuid as _uuid
    conn = get_connection()
    try:
        for p in posts:
            try:
                raw_pid = p.get("post_id", p.get("id", ""))
                post_id = str(raw_pid).strip().lstrip("/").lstrip("-") or str(_uuid.uuid4())
                conn.execute("INSERT OR IGNORE INTO posts (id,platform,blogger_id,blogger_name,content,publish_time,post_url,reply_to,likes,reposts,fetched_at,post_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    (str(_uuid.uuid4()), p["platform"], p["blogger_id"], p["blogger_name"], p["content"],
                     p["publish_time"], p["post_url"], p.get("reply_to"), p.get("likes",0), p.get("reposts",0),
                     datetime.now().isoformat(), post_id))
            except Exception:
                pass
        conn.commit()
        return conn.total_changes
    finally:
        conn.close()


def get_posts(blogger_id=None, platform=None, post_type=None, hours=None, limit=100, offset=0) -> Dict:
    conn = get_connection()
    try:
        conds, params = [], []
        if blogger_id: conds.append("blogger_id=?"); params.append(blogger_id)
        if platform: conds.append("platform=?"); params.append(platform)
        if post_type == "post": conds.append("(reply_to IS NULL OR reply_to='')")
        elif post_type == "comment": conds.append("reply_to IS NOT NULL AND reply_to!=''")
        if hours: conds.append("publish_time>datetime('now',?||' hours')"); params.append(f"-{hours}")
        where = " WHERE " + " AND ".join(conds) if conds else ""
        total = conn.execute(f"SELECT COUNT(*) FROM posts{where}", params).fetchone()[0]
        params.extend([limit, offset])
        rows = conn.execute(f"SELECT * FROM posts{where} ORDER BY publish_time DESC LIMIT ? OFFSET ?", params).fetchall()
        return {"total": total, "count": len(rows), "posts": [dict(r) for r in rows]}
    finally:
        conn.close()


import json
