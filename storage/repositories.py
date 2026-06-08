# -*- coding: utf-8 -*-
"""数据访问层"""
import json
import logging
import uuid
from datetime import datetime
from typing import List, Optional, Dict, Any

from storage.database import get_connection

logger = logging.getLogger(__name__)


# ── Bloggers ──────────────────────────────────────────────

def add_blogger(platform: str, blogger_id: str, blogger_name: str,
                profile_url: str, follower_count: int = 0,
                tags: Optional[List[str]] = None, description: str = "") -> str:
    blogger_pk = str(uuid.uuid4())
    conn = get_connection()
    try:
        conn.execute("""
            INSERT OR REPLACE INTO bloggers
            (id, platform, blogger_id, blogger_name, profile_url,
             follower_count, tags, description, added_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (blogger_pk, platform, blogger_id, blogger_name, profile_url,
              follower_count, json.dumps(tags or [], ensure_ascii=False),
              description, datetime.now().isoformat()))
        conn.commit()
        return blogger_pk
    finally:
        conn.close()


def list_bloggers(enabled_only: bool = True) -> List[Dict[str, Any]]:
    conn = get_connection()
    try:
        sql = "SELECT * FROM bloggers"
        if enabled_only:
            sql += " WHERE enabled = 1"
        sql += " ORDER BY added_at DESC"
        rows = conn.execute(sql).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_blogger(blogger_pk: str) -> Optional[Dict[str, Any]]:
    conn = get_connection()
    try:
        row = conn.execute("SELECT * FROM bloggers WHERE id = ?", (blogger_pk,)).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def delete_blogger(blogger_pk: str) -> bool:
    conn = get_connection()
    try:
        cur = conn.execute("DELETE FROM bloggers WHERE id = ?", (blogger_pk,))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def update_blogger_fetch_time(blogger_pk: str):
    conn = get_connection()
    try:
        conn.execute("UPDATE bloggers SET last_fetched_at = ? WHERE id = ?",
                     (datetime.now().isoformat(), blogger_pk))
        conn.commit()
    finally:
        conn.close()


# ── Posts ─────────────────────────────────────────────────

def save_posts(posts: List[Dict[str, Any]]) -> int:
    conn = get_connection()
    saved = 0
    try:
        for p in posts:
            try:
                raw_pid = p.get("post_id", p.get("id", str(uuid.uuid4())))
                post_id = str(raw_pid).strip().lstrip("/").lstrip("-")
                if not post_id:
                    post_id = str(uuid.uuid4())
                conn.execute("""
                    INSERT OR IGNORE INTO posts
                    (id, platform, blogger_id, blogger_name, content,
                     publish_time, post_url, reply_to, likes, reposts, fetched_at, post_id)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (str(uuid.uuid4()), p["platform"], p["blogger_id"],
                      p["blogger_name"], p["content"], p["publish_time"],
                      p["post_url"], p.get("reply_to"), p.get("likes", 0),
                      p.get("reposts", 0), datetime.now().isoformat(), post_id))
            except Exception as e:
                logger.debug("保存帖子跳过(可能重复): %s", e)
        conn.commit()
        # 返回本次实际新增数
        return conn.total_changes
    finally:
        conn.close()


def get_unanalyzed_posts(limit: int = 200) -> List[Dict[str, Any]]:
    conn = get_connection()
    try:
        rows = conn.execute("""
            SELECT * FROM posts WHERE analyzed = 0
            ORDER BY publish_time DESC LIMIT ?
        """, (limit,)).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_posts_by_blogger(blogger_id: str, limit: int = 50) -> List[Dict[str, Any]]:
    conn = get_connection()
    try:
        rows = conn.execute("""
            SELECT * FROM posts WHERE blogger_id = ?
            ORDER BY publish_time DESC LIMIT ?
        """, (blogger_id, limit)).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def mark_posts_analyzed(post_ids: List[str]):
    if not post_ids:
        return
    conn = get_connection()
    try:
        placeholders = ",".join("?" * len(post_ids))
        conn.execute(f"UPDATE posts SET analyzed = 1 WHERE id IN ({placeholders})", post_ids)
        conn.commit()
    finally:
        conn.close()


# ── Analysis Sessions ─────────────────────────────────────

def create_session(post_count: int) -> str:
    session_id = str(uuid.uuid4())
    conn = get_connection()
    try:
        conn.execute("""
            INSERT INTO analysis_sessions (id, created_at, post_count, status)
            VALUES (?, ?, ?, 'running')
        """, (session_id, datetime.now().isoformat(), post_count))
        conn.commit()
        return session_id
    finally:
        conn.close()


def update_session(session_id: str, stock_count: int = 0, status: str = "done"):
    conn = get_connection()
    try:
        conn.execute("""
            UPDATE analysis_sessions SET stock_count = ?, status = ?
            WHERE id = ?
        """, (stock_count, status, session_id))
        conn.commit()
    finally:
        conn.close()


# ── Opinion Results ───────────────────────────────────────

def save_results(results: List[Dict[str, Any]], session_id: str):
    conn = get_connection()
    try:
        for r in results:
            conn.execute("""
                INSERT INTO opinion_results
                (id, session_id, stock_code, stock_name, attitude, confidence,
                 key_points, risk_signals, mentioned_by, mention_count,
                 board_type, analysis_time)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (str(uuid.uuid4()), session_id, r["stock_code"], r["stock_name"],
                  r["attitude"], r["confidence"],
                  json.dumps(r["key_points"], ensure_ascii=False),
                  json.dumps(r["risk_signals"], ensure_ascii=False),
                  json.dumps(r["mentioned_by"], ensure_ascii=False),
                  r["mention_count"], r["board_type"],
                  datetime.now().isoformat()))
        conn.commit()
    finally:
        conn.close()


def get_latest_results(session_id: Optional[str] = None,
                       hours: int = 24) -> List[Dict[str, Any]]:
    conn = get_connection()
    try:
        if session_id:
            rows = conn.execute("""
                SELECT * FROM opinion_results WHERE session_id = ?
                ORDER BY mention_count DESC, confidence DESC
            """, (session_id,)).fetchall()
        else:
            rows = conn.execute("""
                SELECT * FROM opinion_results
                WHERE analysis_time > datetime('now', ? || ' hours')
                ORDER BY mention_count DESC, confidence DESC
            """, (f"-{hours}",)).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_sessions(limit: int = 20) -> List[Dict[str, Any]]:
    conn = get_connection()
    try:
        rows = conn.execute("""
            SELECT * FROM analysis_sessions ORDER BY created_at DESC LIMIT ?
        """, (limit,)).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


# ── 分析历史 ────────────────────────────────────────────────

def save_analysis_history(history_id: str, analysis_type: str, post_count: int,
                          stock_count: int, sentiment: str, results_json: str, session_id: str):
    conn = get_connection()
    try:
        conn.execute("""
            INSERT INTO analysis_history
            (id, created_at, type, post_count, stock_count, sentiment, results_json, session_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (history_id, datetime.now().isoformat(), analysis_type,
              post_count, stock_count, sentiment, results_json, session_id))
        conn.commit()
    finally:
        conn.close()


def get_analysis_history(limit: int = 20) -> List[Dict[str, Any]]:
    conn = get_connection()
    try:
        rows = conn.execute("""
            SELECT id, created_at, type, post_count, stock_count, sentiment, session_id
            FROM analysis_history ORDER BY created_at DESC LIMIT ?
        """, (limit,)).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_analysis_history_detail(history_id: str) -> Optional[Dict[str, Any]]:
    conn = get_connection()
    try:
        row = conn.execute("SELECT * FROM analysis_history WHERE id = ?", (history_id,)).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def delete_analysis_history(history_id: str) -> bool:
    conn = get_connection()
    try:
        cur = conn.execute("DELETE FROM analysis_history WHERE id = ?", (history_id,))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()
