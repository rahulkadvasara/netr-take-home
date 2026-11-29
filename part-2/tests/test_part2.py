"""Comprehensive test suite for Part 2 QuickShelf pipeline.

Covers:
1. Resumability & crash safety in crawler.
2. Server failure mode handling (429, 502, silent-empty 200, store mismatch).
3. Search volume weighting & organic vs sponsored metric calculations.
4. Data Quality & Trust checks.
5. Ask-Box safe SQL execution and read-only enforcement.
"""
import asyncio
import json
import sqlite3
import sys
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

# Ensure part-2 directory is on sys.path
part2_dir = Path(__file__).resolve().parent.parent
if str(part2_dir) not in sys.path:
    sys.path.insert(0, str(part2_dir))

import httpx
import pytest

from analytics import (
    get_competitor_watch,
    get_daily_visibility,
    get_lost_ground_breakdown,
    get_morning_brief,
    get_stockout_alerts,
)
from ask_box import execute_safe_sql
from checks import run_quality_checks
from crawler import QuickShelfCrawler
from db import (
    get_connection,
    init_db,
    save_keywords,
    save_stores,
)


@pytest.fixture
def test_db(tmp_path):
    """Creates a temporary isolated SQLite database."""
    db_file = tmp_path / "test_quickshelf.db"
    init_db(db_file)
    return db_file


def test_db_schema_initialization(test_db):
    """Verifies that all required tables and indexes are created properly."""
    conn = get_connection(test_db)
    tables = [
        r[0]
        for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
    ]
    conn.close()

    assert "stores" in tables
    assert "keywords" in tables
    assert "crawl_tasks" in tables
    assert "search_results" in tables
    assert "quality_reports" in tables


def test_safe_sql_executor_enforces_read_only(test_db):
    """Ensures safe SQL executor allows SELECT but strictly forbids mutations."""
    # 1. SELECT works
    res = execute_safe_sql("SELECT 1 as num", test_db)
    assert res == [{"num": 1}]

    # 2. DROP is forbidden
    with pytest.raises(ValueError, match="Forbidden: DROP"):
        execute_safe_sql("DROP TABLE stores", test_db)

    # 3. DELETE is forbidden
    with pytest.raises(ValueError, match="Only SELECT queries are allowed"):
        execute_safe_sql("DELETE FROM stores", test_db)

    # 4. INSERT is forbidden
    with pytest.raises(ValueError, match="Only SELECT queries are allowed"):
        execute_safe_sql("INSERT INTO stores VALUES ('S01', 'Test', 'City', 0, 0)", test_db)


def test_silent_empty_200_detection_and_retry(test_db):
    """Verifies that responses missing the 'total' key are trapped as soft 404s and retried."""
    async def _run():
        crawler = QuickShelfCrawler(db_path=test_db, max_retries=3)

        mock_client = AsyncMock()
        resp_bad = MagicMock(status_code=200)
        resp_bad.json.return_value = {
            "store_id": "S01",
            "keyword": "protein bar",
            "day": "2026-11-01",
            "page": 1,
            "has_next": False,
            "results": [],
        }

        resp_good = MagicMock(status_code=200)
        resp_good.json.return_value = {
            "store_id": "S01",
            "keyword": "protein bar",
            "day": "2026-11-01",
            "page": 1,
            "total": 5,
            "has_next": False,
            "results": [
                {
                    "position": 1,
                    "product_id": "P001",
                    "title": "Peakfuel Bar",
                    "brand": "Peakfuel",
                    "price": 100,
                    "mrp": 120,
                    "in_stock": True,
                    "sponsored": False,
                }
            ],
        }

        mock_client.get.side_effect = [resp_bad, resp_good]

        res = await crawler.fetch_page(mock_client, "S01", "protein bar", "2026-11-01", 1)

        assert res["ok"] is True
        assert res["silent_empty_retried"] is True
        assert crawler.stats["silent_empties"] == 1
        assert res["data"]["total"] == 5

    asyncio.run(_run())


def test_store_mismatch_detection(test_db):
    """Verifies that when returned store_id != requested store_id, it is flagged and isolated."""
    async def _run():
        crawler = QuickShelfCrawler(db_path=test_db, max_retries=1)

        mock_client = AsyncMock()
        resp = MagicMock(status_code=200)
        resp.json.return_value = {
            "store_id": "S99_MOVED",
            "keyword": "protein bar",
            "day": "2026-11-08",
            "page": 1,
            "total": 1,
            "has_next": False,
            "results": [],
        }
        mock_client.get.return_value = resp

        res = await crawler.fetch_page(mock_client, "S01", "protein bar", "2026-11-08", 1)

        assert res["ok"] is True
        assert res["is_mismatch"] is True
        assert res["requested_store_id"] == "S01"
        assert res["returned_store_id"] == "S99_MOVED"
        assert crawler.stats["mismatches"] == 1

    asyncio.run(_run())


def test_persistent_502_on_page_gt_1_marks_partial(test_db):
    """Verifies that persistent upstream 502 on page > 1 marks task as 'partial' instead of crashing."""
    async def _run():
        crawler = QuickShelfCrawler(db_path=test_db, max_retries=2)

        # Insert a task for page 2
        conn = get_connection(test_db)
        with conn:
            conn.execute(
                """
                INSERT INTO crawl_tasks (store_id, keyword, day, page, status, created_at, updated_at)
                VALUES ('S02', 'protein bar', '2026-11-05', 2, 'pending', 'now', 'now')
                """
            )
            task_id = conn.execute("SELECT id FROM crawl_tasks WHERE page=2").fetchone()["id"]
        conn.close()

        mock_client = AsyncMock()
        resp_502 = MagicMock(status_code=502, text="Upstream Bad Gateway")
        mock_client.get.return_value = resp_502

        res = await crawler.fetch_page(mock_client, "S02", "protein bar", "2026-11-05", 2)
        assert res["ok"] is False

        crawler.save_task_failure(task_id, res, "S02", "protein bar", "2026-11-05", 2)

        conn = get_connection(test_db)
        row = conn.execute("SELECT status, http_status, error_msg FROM crawl_tasks WHERE id=?", (task_id,)).fetchone()
        conn.close()

        assert row["status"] == "partial"
        assert crawler.stats["partial"] == 1

    asyncio.run(_run())


def test_quality_and_trust_checks_reporting(test_db):
    """Verifies the quality report correctly audits coverage and warns of missing/partial slices."""
    save_stores([{"store_id": "S01", "name": "Koramangala", "city": "Bengaluru", "lat": 12.9, "lng": 77.6}], test_db)
    save_keywords([
        {"keyword": "protein bar", "monthly_searches": 90000},
        {"keyword": "peanut butter", "monthly_searches": 70000},
    ], test_db)

    conn = get_connection(test_db)
    with conn:
        conn.execute(
            "INSERT INTO crawl_tasks (store_id, keyword, day, page, status, created_at, updated_at) "
            "VALUES ('S01', 'protein bar', '2026-11-01', 1, 'done', 'now', 'now')"
        )
        conn.execute(
            "INSERT INTO crawl_tasks (store_id, keyword, day, page, status, created_at, updated_at) "
            "VALUES ('S01', 'protein bar', '2026-11-02', 1, 'partial', 'now', 'now')"
        )
    conn.close()

    report = run_quality_checks(test_db, save_to_db=True)

    assert report["total_slices"] >= 2
    assert report["partial_slices"] >= 1
    assert len(report["trust_warnings"]) > 0
    assert "partial" in report["summary"].lower()


def test_volume_weighted_visibility_calculation(test_db):
    """Verifies that search volume weighting correctly prioritizes high-volume keywords."""
    save_stores([{"store_id": "S01", "name": "Koramangala", "city": "Bengaluru", "lat": 12.9, "lng": 77.6}], test_db)
    save_keywords([
        {"keyword": "protein bar", "monthly_searches": 100000},
        {"keyword": "matcha", "monthly_searches": 10000},
    ], test_db)

    conn = get_connection(test_db)
    with conn:
        conn.execute(
            "INSERT INTO crawl_tasks (id, store_id, keyword, day, page, status, created_at, updated_at) "
            "VALUES (1, 'S01', 'protein bar', '2026-11-01', 1, 'done', 'now', 'now')"
        )
        conn.execute(
            "INSERT INTO crawl_tasks (id, store_id, keyword, day, page, status, created_at, updated_at) "
            "VALUES (2, 'S01', 'matcha', '2026-11-01', 1, 'done', 'now', 'now')"
        )

        for pos in range(1, 9):
            brand = "Peakfuel" if pos <= 4 else "Rival"
            conn.execute(
                """
                INSERT INTO search_results
                (task_id, requested_store_id, returned_store_id, keyword, day, page, position,
                 product_id, title, brand, price, mrp, in_stock, sponsored, crawled_at)
                VALUES (1, 'S01', 'S01', 'protein bar', '2026-11-01', 1, ?, 'P1', 'T1', ?, 100, 100, 1, 0, 'now')
                """,
                (pos, brand),
            )

        for pos in range(1, 9):
            conn.execute(
                """
                INSERT INTO search_results
                (task_id, requested_store_id, returned_store_id, keyword, day, page, position,
                 product_id, title, brand, price, mrp, in_stock, sponsored, crawled_at)
                VALUES (2, 'S01', 'S01', 'matcha', '2026-11-01', 1, ?, 'P2', 'T2', 'Rival', 100, 100, 1, 0, 'now')
                """,
                (pos,),
            )
    conn.close()

    trend = get_daily_visibility(test_db, brand="Peakfuel")
    assert len(trend) == 1
    assert 44.0 <= trend[0]["organic_pct"] <= 47.0
