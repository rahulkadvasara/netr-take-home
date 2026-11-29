"""Database schema and SQLite helpers for QuickShelf pipeline."""
import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

DB_PATH = Path(__file__).parent / "quickshelf.db"


def get_connection(db_path: Optional[Path] = None) -> sqlite3.Connection:
    """Returns a SQLite connection with WAL mode and row factory enabled."""
    path = db_path or DB_PATH
    conn = sqlite3.connect(str(path), timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 10000")
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(db_path: Optional[Path] = None) -> None:
    """Initializes tables and indexes if they do not exist."""
    conn = get_connection(db_path)
    with conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS stores (
                store_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                city TEXT NOT NULL,
                lat REAL,
                lng REAL
            );

            CREATE TABLE IF NOT EXISTS keywords (
                keyword TEXT PRIMARY KEY,
                monthly_searches INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS crawl_tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                store_id TEXT NOT NULL,
                keyword TEXT NOT NULL,
                day TEXT NOT NULL,
                page INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending', -- pending, done, partial, failed
                attempts INTEGER NOT NULL DEFAULT 0,
                http_status INTEGER,
                error_msg TEXT,
                requested_store_id TEXT,
                returned_store_id TEXT,
                is_mismatch INTEGER DEFAULT 0,
                silent_empty_retried INTEGER DEFAULT 0,
                total_results INTEGER,
                has_next INTEGER,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE(store_id, keyword, day, page)
            );

            CREATE TABLE IF NOT EXISTS search_results (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER REFERENCES crawl_tasks(id) ON DELETE CASCADE,
                requested_store_id TEXT NOT NULL,
                returned_store_id TEXT NOT NULL,
                keyword TEXT NOT NULL,
                day TEXT NOT NULL,
                page INTEGER NOT NULL,
                position INTEGER NOT NULL,
                product_id TEXT NOT NULL,
                title TEXT NOT NULL,
                brand TEXT NOT NULL,
                price REAL NOT NULL,
                mrp REAL NOT NULL,
                in_stock INTEGER NOT NULL,
                sponsored INTEGER NOT NULL,
                is_mismatch INTEGER DEFAULT 0,
                crawled_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS quality_reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_at TEXT NOT NULL,
                total_slices INTEGER NOT NULL,
                covered_slices INTEGER NOT NULL,
                partial_slices INTEGER NOT NULL,
                missing_slices INTEGER NOT NULL,
                coverage_pct REAL NOT NULL,
                mismatches_count INTEGER NOT NULL,
                silent_empties_caught INTEGER NOT NULL,
                can_trust INTEGER NOT NULL,
                summary TEXT NOT NULL,
                details_json TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_tasks_lookup 
                ON crawl_tasks(store_id, keyword, day, page);
            CREATE INDEX IF NOT EXISTS idx_tasks_status 
                ON crawl_tasks(status);
            CREATE INDEX IF NOT EXISTS idx_results_filter 
                ON search_results(day, keyword, requested_store_id);
            CREATE INDEX IF NOT EXISTS idx_results_brand 
                ON search_results(brand, day);
            CREATE INDEX IF NOT EXISTS idx_results_pos 
                ON search_results(day, position);
            """
        )
    conn.close()


def save_stores(stores: List[Dict[str, Any]], db_path: Optional[Path] = None) -> None:
    conn = get_connection(db_path)
    with conn:
        conn.executemany(
            """
            INSERT OR REPLACE INTO stores (store_id, name, city, lat, lng)
            VALUES (:store_id, :name, :city, :lat, :lng)
            """,
            stores,
        )
    conn.close()


def save_keywords(keywords: List[Dict[str, Any]], db_path: Optional[Path] = None) -> None:
    conn = get_connection(db_path)
    with conn:
        conn.executemany(
            """
            INSERT OR REPLACE INTO keywords (keyword, monthly_searches)
            VALUES (:keyword, :monthly_searches)
            """,
            keywords,
        )
    conn.close()


def now_utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat()
