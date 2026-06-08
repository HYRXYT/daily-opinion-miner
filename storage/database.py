# -*- coding: utf-8 -*-
"""SQLite 数据库初始化"""
import logging
import sqlite3
from pathlib import Path

logger = logging.getLogger(__name__)

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "opinion.db"


def get_connection() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db():
    conn = get_connection()
    try:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS bloggers (
                id TEXT PRIMARY KEY,
                platform TEXT NOT NULL,
                blogger_id TEXT NOT NULL,
                blogger_name TEXT,
                profile_url TEXT,
                follower_count INTEGER DEFAULT 0,
                tags TEXT DEFAULT '[]',
                description TEXT DEFAULT '',
                added_at TEXT NOT NULL,
                last_fetched_at TEXT,
                enabled INTEGER DEFAULT 1
            );
            CREATE UNIQUE INDEX IF NOT EXISTS idx_bloggers_platform_id
                ON bloggers(platform, blogger_id);

            CREATE TABLE IF NOT EXISTS posts (
                id TEXT PRIMARY KEY,
                platform TEXT NOT NULL,
                blogger_id TEXT NOT NULL,
                blogger_name TEXT,
                content TEXT,
                publish_time TEXT,
                post_url TEXT,
                reply_to TEXT,
                likes INTEGER DEFAULT 0,
                reposts INTEGER DEFAULT 0,
                fetched_at TEXT NOT NULL,
                analyzed INTEGER DEFAULT 0,
                post_id TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_posts_platform_blogger
                ON posts(platform, blogger_id);
            CREATE UNIQUE INDEX IF NOT EXISTS idx_posts_post_id
                ON posts(platform, post_id);

            CREATE TABLE IF NOT EXISTS analysis_sessions (
                id TEXT PRIMARY KEY,
                created_at TEXT NOT NULL,
                post_count INTEGER DEFAULT 0,
                stock_count INTEGER DEFAULT 0,
                status TEXT DEFAULT 'pending'
            );

            CREATE TABLE IF NOT EXISTS opinion_results (
                id TEXT PRIMARY KEY,
                session_id TEXT,
                stock_code TEXT NOT NULL,
                stock_name TEXT,
                attitude TEXT,
                confidence REAL DEFAULT 0.5,
                key_points TEXT DEFAULT '[]',
                risk_signals TEXT DEFAULT '[]',
                mentioned_by TEXT DEFAULT '[]',
                mention_count INTEGER DEFAULT 1,
                board_type TEXT DEFAULT '主板',
                analysis_time TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_results_session
                ON opinion_results(session_id);
            CREATE INDEX IF NOT EXISTS idx_results_stock
                ON opinion_results(stock_code);

            -- 涨停板每日快照
            CREATE TABLE IF NOT EXISTS limit_up_daily (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                date TEXT NOT NULL,
                stock_code TEXT NOT NULL,
                stock_name TEXT,
                board_type TEXT,
                price REAL,
                change_pct REAL,
                amount REAL,
                reason TEXT,
                UNIQUE(date, stock_code)
            );
            CREATE INDEX IF NOT EXISTS idx_limit_up_date ON limit_up_daily(date);

            -- 博主帖子/评论中提到的股票
            CREATE TABLE IF NOT EXISTS blogger_mentions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                blogger_id TEXT NOT NULL,
                post_id TEXT,
                stock_code TEXT NOT NULL,
                stock_name TEXT,
                mention_date TEXT NOT NULL,
                source_type TEXT DEFAULT 'post',
                UNIQUE(blogger_id, post_id, stock_code)
            );
            CREATE INDEX IF NOT EXISTS idx_mentions_blogger ON blogger_mentions(blogger_id);
            CREATE INDEX IF NOT EXISTS idx_mentions_stock ON blogger_mentions(stock_code);
            CREATE INDEX IF NOT EXISTS idx_mentions_date ON blogger_mentions(mention_date);

            -- 涨停命中记录
            CREATE TABLE IF NOT EXISTS hit_record (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                blogger_id TEXT NOT NULL,
                stock_code TEXT NOT NULL,
                mention_date TEXT,
                hit_date TEXT NOT NULL,
                lead_days INTEGER DEFAULT 0,
                is_unique INTEGER DEFAULT 0,
                score REAL DEFAULT 0,
                UNIQUE(blogger_id, stock_code, hit_date)
            );
            CREATE INDEX IF NOT EXISTS idx_hit_blogger ON hit_record(blogger_id);
            CREATE INDEX IF NOT EXISTS idx_hit_date ON hit_record(hit_date);

            -- 博主画像（LLM 提取）
            CREATE TABLE IF NOT EXISTS blogger_profiles (
                blogger_id TEXT PRIMARY KEY,
                sectors TEXT DEFAULT '[]',
                style TEXT DEFAULT '',
                hold_period TEXT DEFAULT '',
                risk_level TEXT DEFAULT '',
                keywords TEXT DEFAULT '[]',
                updated_at TEXT
            );

            -- 分析历史记录
            CREATE TABLE IF NOT EXISTS analysis_history (
                id TEXT PRIMARY KEY,
                created_at TEXT NOT NULL,
                type TEXT DEFAULT 'manual',
                post_count INTEGER DEFAULT 0,
                stock_count INTEGER DEFAULT 0,
                sentiment TEXT,
                results_json TEXT,
                session_id TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_history_created
                ON analysis_history(created_at);
        """)
        conn.commit()
        logger.info("数据库初始化完成: %s", DB_PATH)
    finally:
        conn.close()
