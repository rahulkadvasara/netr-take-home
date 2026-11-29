"""Resumable crawler for QuickShelf mock API.

Features:
- Crash-safe SQLite-backed resumability: skips already completed (store, kw, day, page) tasks.
- Polite rate-limiting and 429 Retry-After handling.
- Exponential backoff for 500, 502, timeouts.
- Handles persistent 502 on page > 1 by marking slice as 'partial' instead of crashing.
- Traps silent empty 200 responses (missing 'total' key) and retries them.
- Traps store mismatch anomalies (returned_store_id != requested_store_id).
- Graceful shutdown on Ctrl+C (SIGINT).
"""
import argparse
import asyncio
import logging
import os
import random
import signal
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# Ensure part-2 is in sys.path
current_dir = Path(__file__).resolve().parent
if str(current_dir) not in sys.path:
    sys.path.insert(0, str(current_dir))

import httpx
from dotenv import load_dotenv

from db import (
    DB_PATH,
    get_connection,
    init_db,
    now_utc_iso,
    save_keywords,
    save_stores,
)

load_dotenv(Path(__file__).parent / ".env")

DEFAULT_BASE_URL = os.getenv("QUICKSHELF_BASE_URL", "http://127.0.0.1:8765")
DAYS = ["2026-11-%02d" % d for d in range(1, 15)]

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("crawler")


class GracefulExit:
    def __init__(self):
        self.stop_requested = False
        try:
            signal.signal(signal.SIGINT, self._handle_signal)
            signal.signal(signal.SIGTERM, self._handle_signal)
        except Exception:
            pass

    def _handle_signal(self, signum, frame):
        logger.warning("Interrupt signal received. Gracefully stopping workers...")
        self.stop_requested = True


class QuickShelfCrawler:
    def __init__(
        self,
        base_url: str = DEFAULT_BASE_URL,
        concurrency: int = 6,
        max_retries: int = 3,
        db_path: Optional[Path] = None,
    ):
        self.base_url = base_url.rstrip("/")
        self.concurrency = concurrency
        self.max_retries = max_retries
        self.db_path = db_path or DB_PATH
        self.stopper = GracefulExit()
        self.stats = {
            "completed": 0,
            "partial": 0,
            "failed": 0,
            "429s": 0,
            "silent_empties": 0,
            "mismatches": 0,
        }

    def reset_db(self):
        """Clears all tasks and results from the database."""
        init_db(self.db_path)
        conn = get_connection(self.db_path)
        with conn:
            conn.execute("DELETE FROM search_results")
            conn.execute("DELETE FROM crawl_tasks")
            conn.execute("DELETE FROM quality_reports")
        conn.close()
        logger.info("Database reset: cleared search_results, crawl_tasks, and quality_reports.")

    async def bootstrap_metadata(self, client: httpx.AsyncClient) -> Tuple[List[str], List[str]]:
        """Fetches /v1/stores and /v1/keywords and seeds database."""
        # 1. Fetch stores
        resp = await client.get(f"{self.base_url}/v1/stores")
        resp.raise_for_status()
        stores_data = resp.json().get("stores", [])
        save_stores(stores_data, self.db_path)
        store_ids = [s["store_id"] for s in stores_data]

        # 2. Fetch keywords
        resp = await client.get(f"{self.base_url}/v1/keywords")
        resp.raise_for_status()
        kws_data = resp.json().get("keywords", [])
        save_keywords(kws_data, self.db_path)
        keywords = [k["keyword"] for k in kws_data]

        logger.info("Discovered %d stores and %d keywords.", len(store_ids), len(keywords))

        # 3. Seed initial page 1 crawl_tasks if they don't exist
        conn = get_connection(self.db_path)
        now_ts = now_utc_iso()
        tasks_to_seed = []
        for s in store_ids:
            for kw in keywords:
                for day in DAYS:
                    tasks_to_seed.append((s, kw, day, 1, "pending", now_ts, now_ts))

        with conn:
            conn.executemany(
                """
                INSERT OR IGNORE INTO crawl_tasks 
                (store_id, keyword, day, page, status, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                tasks_to_seed,
            )
        conn.close()
        return store_ids, keywords

    async def fetch_page(
        self,
        client: httpx.AsyncClient,
        store_id: str,
        keyword: str,
        day: str,
        page: int,
    ) -> Dict[str, Any]:
        """Fetches a single search page with full fault handling.

        Handles:
        - 429: Rate limited with Retry-After header.
        - 500/502/timeouts: Exponential backoff retries.
        - Silent empty 200s: Retries if 'total' is missing from response.
        - Store mismatches: Flags returned_store_id != requested_store_id.
        """
        url = f"{self.base_url}/v1/search"
        params = {"store": store_id, "keyword": keyword, "day": day, "page": page}

        attempt = 0
        silent_empty_caught = False

        while attempt < self.max_retries and not self.stopper.stop_requested:
            attempt += 1
            try:
                # Add polite client-side delay to stay well under rate limits
                await asyncio.sleep(0.04 + random.uniform(0.01, 0.03))
                resp = await client.get(url, params=params, timeout=12.0)

                # Case 1: Rate Limited (429)
                if resp.status_code == 429:
                    self.stats["429s"] += 1
                    retry_header = resp.headers.get("Retry-After", "1")
                    try:
                        retry_after = float(retry_header)
                    except ValueError:
                        retry_after = 1.0
                    wait_time = retry_after + random.uniform(0.1, 0.5)
                    logger.debug("Rate limited (429) on %s %s day %s p%d. Sleeping %.2fs", store_id, keyword, day, page, wait_time)
                    await asyncio.sleep(wait_time)
                    # 429 does NOT count against failure attempts
                    attempt -= 1
                    continue

                # Case 2: Server error (500 or 502)
                if resp.status_code in (500, 502):
                    if attempt < self.max_retries:
                        backoff = (2 ** (attempt - 1)) + random.uniform(0.1, 0.5)
                        logger.debug("Server error %d on %s %s day %s p%d (attempt %d/%d). Backing off %.2fs",
                                     resp.status_code, store_id, keyword, day, page, attempt, self.max_retries, backoff)
                        await asyncio.sleep(backoff)
                        continue
                    else:
                        return {
                            "ok": False,
                            "http_status": resp.status_code,
                            "error": f"HTTP {resp.status_code}: {resp.text}",
                            "silent_empty_retried": silent_empty_caught,
                        }

                # Raise for any other 4xx/5xx
                resp.raise_for_status()

                data = resp.json()

                # Case 3: Silent Empty 200 (Soft 404 / Missing 'total' key defect)
                if "total" not in data:
                    self.stats["silent_empties"] += 1
                    silent_empty_caught = True
                    logger.warning("Detected silent empty 200 on %s %s day %s p%d (missing 'total' key). Retrying...",
                                   store_id, keyword, day, page)
                    await asyncio.sleep(0.5 + random.uniform(0.1, 0.3))
                    continue

                # Case 4: Store Mismatch
                returned_store = data.get("store_id", store_id)
                is_mismatch = (returned_store != store_id)
                if is_mismatch:
                    self.stats["mismatches"] += 1
                    logger.warning("Store mismatch detected! Requested: %s, Returned: %s for %s day %s p%d",
                                   store_id, returned_store, keyword, day, page)

                return {
                    "ok": True,
                    "http_status": 200,
                    "data": data,
                    "is_mismatch": is_mismatch,
                    "requested_store_id": store_id,
                    "returned_store_id": returned_store,
                    "silent_empty_retried": silent_empty_caught,
                    "attempts": attempt,
                }

            except (httpx.TimeoutException, httpx.NetworkError) as exc:
                if attempt < self.max_retries:
                    backoff = (2 ** (attempt - 1)) + random.uniform(0.1, 0.5)
                    logger.debug("Network error/timeout on %s %s day %s p%d: %s. Backoff %.2fs",
                                 store_id, keyword, day, page, exc, backoff)
                    await asyncio.sleep(backoff)
                    continue
                else:
                    return {
                        "ok": False,
                        "http_status": 0,
                        "error": f"Network/Timeout: {str(exc)}",
                        "silent_empty_retried": silent_empty_caught,
                    }

        return {
            "ok": False,
            "http_status": 0,
            "error": "Max retries exceeded or interrupted",
            "silent_empty_retried": silent_empty_caught,
        }

    def save_task_success(self, task_id: int, res: Dict[str, Any], store_id: str, keyword: str, day: str, page: int):
        """Saves search results and marks task as done."""
        data = res["data"]
        total = data.get("total", 0)
        has_next = 1 if data.get("has_next") else 0
        is_mismatch = 1 if res.get("is_mismatch") else 0
        returned_store = res.get("returned_store_id", store_id)
        now_ts = now_utc_iso()

        conn = get_connection(self.db_path)
        with conn:
            # 1. Update task
            conn.execute(
                """
                UPDATE crawl_tasks
                SET status = 'done',
                    http_status = 200,
                    attempts = :attempts,
                    requested_store_id = :req_store,
                    returned_store_id = :ret_store,
                    is_mismatch = :is_mismatch,
                    silent_empty_retried = :silent_empty,
                    total_results = :total,
                    has_next = :has_next,
                    updated_at = :now_ts
                WHERE id = :task_id
                """,
                {
                    "attempts": res.get("attempts", 1),
                    "req_store": store_id,
                    "ret_store": returned_store,
                    "is_mismatch": is_mismatch,
                    "silent_empty": 1 if res.get("silent_empty_retried") else 0,
                    "total": total,
                    "has_next": has_next,
                    "now_ts": now_ts,
                    "task_id": task_id,
                },
            )

            # 2. Insert search results
            results = data.get("results", [])
            if results:
                rows_to_insert = []
                for item in results:
                    rows_to_insert.append(
                        (
                            task_id,
                            store_id,
                            returned_store,
                            keyword,
                            day,
                            page,
                            item["position"],
                            item["product_id"],
                            item["title"],
                            item["brand"],
                            item["price"],
                            item["mrp"],
                            1 if item["in_stock"] else 0,
                            1 if item["sponsored"] else 0,
                            is_mismatch,
                            now_ts,
                        )
                    )
                conn.executemany(
                    """
                    INSERT INTO search_results
                    (task_id, requested_store_id, returned_store_id, keyword, day, page,
                     position, product_id, title, brand, price, mrp, in_stock, sponsored,
                     is_mismatch, crawled_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    rows_to_insert,
                )

            # 3. If has_next is True, ensure next page is enqueued
            if has_next:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO crawl_tasks
                    (store_id, keyword, day, page, status, created_at, updated_at)
                    VALUES (?, ?, ?, ?, 'pending', ?, ?)
                    """,
                    (store_id, keyword, day, page + 1, now_ts, now_ts),
                )

        conn.close()
        self.stats["completed"] += 1

    def save_task_failure(self, task_id: int, res: Dict[str, Any], store_id: str, keyword: str, day: str, page: int):
        """Handles task failure. If page > 1, marks as 'partial'; if page 1, marks 'failed'."""
        status = "partial" if page > 1 else "failed"
        if status == "partial":
            self.stats["partial"] += 1
        else:
            self.stats["failed"] += 1

        now_ts = now_utc_iso()
        conn = get_connection(self.db_path)
        with conn:
            conn.execute(
                """
                UPDATE crawl_tasks
                SET status = :status,
                    http_status = :http_status,
                    error_msg = :error_msg,
                    silent_empty_retried = :silent_empty,
                    updated_at = :now_ts
                WHERE id = :task_id
                """,
                {
                    "status": status,
                    "http_status": res.get("http_status", 0),
                    "error_msg": res.get("error", "Unknown error"),
                    "silent_empty": 1 if res.get("silent_empty_retried") else 0,
                    "now_ts": now_ts,
                    "task_id": task_id,
                },
            )
        conn.close()

    async def worker(self, queue: asyncio.Queue, client: httpx.AsyncClient):
        while not self.stopper.stop_requested:
            try:
                task = await asyncio.wait_for(queue.get(), timeout=1.0)
            except asyncio.TimeoutError:
                if queue.empty():
                    break
                continue

            task_id, store_id, keyword, day, page = task
            try:
                res = await self.fetch_page(client, store_id, keyword, day, page)
                if res["ok"]:
                    self.save_task_success(task_id, res, store_id, keyword, day, page)
                    # If next page was spawned, enqueue it
                    if res["data"].get("has_next"):
                        # Get newly created task id
                        conn = get_connection(self.db_path)
                        cur = conn.execute(
                            "SELECT id FROM crawl_tasks WHERE store_id=? AND keyword=? AND day=? AND page=?",
                            (store_id, keyword, day, page + 1),
                        )
                        next_row = cur.fetchone()
                        conn.close()
                        if next_row:
                            await queue.put((next_row["id"], store_id, keyword, day, page + 1))
                else:
                    self.save_task_failure(task_id, res, store_id, keyword, day, page)
            except Exception as exc:
                logger.exception("Unexpected error crawling task %d: %s", task_id, exc)
                self.save_task_failure(task_id, {"error": str(exc)}, store_id, keyword, day, page)
            finally:
                queue.task_done()

    async def run(self):
        init_db(self.db_path)

        async with httpx.AsyncClient(timeout=15.0) as client:
            # 1. Health check
            try:
                h_resp = await client.get(f"{self.base_url}/health")
                if h_resp.status_code != 200:
                    logger.error("QuickShelf health check failed: %s", h_resp.text)
                    return
                logger.info("QuickShelf mock server is healthy at %s.", self.base_url)
            except Exception as e:
                logger.error("Cannot connect to QuickShelf server at %s. Is it running? Error: %s", self.base_url, e)
                return

            # 2. Bootstrap stores & keywords & seed page 1
            await self.bootstrap_metadata(client)

            # 3. Pull uncompleted tasks (pending, failed, or partial that need retry)
            conn = get_connection(self.db_path)
            cur = conn.execute(
                """
                SELECT id, store_id, keyword, day, page
                FROM crawl_tasks
                WHERE status IN ('pending', 'failed')
                ORDER BY day ASC, store_id ASC, keyword ASC, page ASC
                """
            )
            rows = cur.fetchall()
            conn.close()

            logger.info("Starting crawler with %d pending/retryable tasks (concurrency=%d)...", len(rows), self.concurrency)
            if not rows:
                logger.info("All crawl tasks are already completed! Use --reset to re-crawl from scratch.")
                return

            queue: asyncio.Queue = asyncio.Queue()
            for r in rows:
                queue.put_nowait((r["id"], r["store_id"], r["keyword"], r["day"], r["page"]))

            workers = [
                asyncio.create_task(self.worker(queue, client))
                for _ in range(self.concurrency)
            ]

            # Periodic progress reporting
            async def progress_reporter():
                while not queue.empty() and not self.stopper.stop_requested:
                    logger.info(
                        "Progress: %d completed, %d partial, %d failed | 429s: %d, silent_empties: %d, mismatches: %d | Remaining: %d",
                        self.stats["completed"],
                        self.stats["partial"],
                        self.stats["failed"],
                        self.stats["429s"],
                        self.stats["silent_empties"],
                        self.stats["mismatches"],
                        queue.qsize(),
                    )
                    await asyncio.sleep(5.0)

            reporter = asyncio.create_task(progress_reporter())

            await queue.join()
            self.stopper.stop_requested = True
            reporter.cancel()
            await asyncio.gather(*workers, return_exceptions=True)

            logger.info("=" * 60)
            logger.info("Crawl finished!")
            logger.info("Tasks Completed: %d", self.stats["completed"])
            logger.info("Tasks Partial (page > 1 persistent 502): %d", self.stats["partial"])
            logger.info("Tasks Failed: %d", self.stats["failed"])
            logger.info("Rate-limits (429) caught & retried: %d", self.stats["429s"])
            logger.info("Silent-empty 200s caught & retried: %d", self.stats["silent_empties"])
            logger.info("Store mismatches detected & isolated: %d", self.stats["mismatches"])
            logger.info("=" * 60)


def main():
    parser = argparse.ArgumentParser(description="QuickShelf Resumable Crawler")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL, help="QuickShelf API Base URL")
    parser.add_argument("--concurrency", type=int, default=6, help="Worker concurrency limit")
    parser.add_argument("--reset", action="store_true", help="Reset all crawl tasks and results before crawling")
    args = parser.parse_args()

    crawler = QuickShelfCrawler(base_url=args.base_url, concurrency=args.concurrency)
    if args.reset:
        crawler.reset_db()

    asyncio.run(crawler.run())


if __name__ == "__main__":
    main()
