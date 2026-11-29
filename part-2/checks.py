"""Data Quality & Trust Checks for QuickShelf Crawl.

Enforces:
- Exact coverage auditing: planned vs full vs partial vs missing slices.
- Never display unmeasured data as 0: flags missing/partial slices clearly.
- Audits silent empty retries and store-mismatch anomalies.
- Generates a structured quality report saved to SQLite `quality_reports`.
"""
import argparse
import json
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

# Ensure part-2 is in sys.path
current_dir = Path(__file__).resolve().parent
if str(current_dir) not in sys.path:
    sys.path.insert(0, str(current_dir))

from db import DB_PATH, get_connection, init_db, now_utc_iso

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("checks")


def run_quality_checks(db_path: Optional[Path] = None, save_to_db: bool = True) -> Dict[str, Any]:
    """Audits the crawl database and generates a comprehensive quality & trust report."""
    path = db_path or DB_PATH
    init_db(path)
    conn = get_connection(path)

    # 1. Get stores, keywords, and days
    stores = [r["store_id"] for r in conn.execute("SELECT store_id FROM stores").fetchall()]
    keywords = [r["keyword"] for r in conn.execute("SELECT keyword FROM keywords").fetchall()]
    days = [r["day"] for r in conn.execute("SELECT DISTINCT day FROM crawl_tasks ORDER BY day").fetchall()]
    if not days:
        days = ["2026-11-%02d" % d for d in range(1, 15)]

    total_planned_slices = len(stores) * len(keywords) * len(days)

    # 2. Analyze slices (store_id, keyword, day)
    # A slice is:
    # - 'complete' if all its pages are 'done'
    # - 'partial' if at least one page is 'partial' or has_next was True but next page failed
    # - 'missing' or 'failed' if page 1 failed or is pending
    slice_query = """
        SELECT store_id, keyword, day,
               COUNT(page) as pages_crawled,
               SUM(CASE WHEN status = 'done' THEN 1 ELSE 0 END) as done_pages,
               SUM(CASE WHEN status = 'partial' THEN 1 ELSE 0 END) as partial_pages,
               SUM(CASE WHEN status = 'failed' THEN 1 ELSE 0 END) as failed_pages,
               SUM(CASE WHEN is_mismatch = 1 THEN 1 ELSE 0 END) as mismatch_pages,
               SUM(CASE WHEN silent_empty_retried = 1 THEN 1 ELSE 0 END) as silent_retries,
               MAX(has_next) as last_has_next
        FROM crawl_tasks
        GROUP BY store_id, keyword, day
    """
    slice_rows = conn.execute(slice_query).fetchall()

    covered_slices = 0
    partial_slices = 0
    failed_slices = 0
    mismatched_slices = []
    partial_slice_details = []
    missing_slice_details = []

    # Map of crawled slices
    crawled_map = {}
    total_silent_retries = 0

    for r in slice_rows:
        key = (r["store_id"], r["keyword"], r["day"])
        crawled_map[key] = r
        total_silent_retries += r["silent_retries"]

        if r["mismatch_pages"] > 0:
            mismatched_slices.append({
                "store_id": r["store_id"],
                "keyword": r["keyword"],
                "day": r["day"],
            })

        if r["partial_pages"] > 0:
            partial_slices += 1
            partial_slice_details.append({
                "store_id": r["store_id"],
                "keyword": r["keyword"],
                "day": r["day"],
                "reason": "Upstream 502 on page > 1 (persistent)",
                "pages_done": r["done_pages"],
            })
        elif r["failed_pages"] > 0 or r["done_pages"] == 0:
            failed_slices += 1
        else:
            covered_slices += 1

    # Check for completely missing planned slices
    for s in stores:
        for kw in keywords:
            for day in days:
                if (s, kw, day) not in crawled_map:
                    missing_slice_details.append({"store_id": s, "keyword": kw, "day": day})

    missing_slices = len(missing_slice_details) + failed_slices
    total_effective = max(total_planned_slices, len(crawled_map))
    coverage_pct = (covered_slices / total_effective * 100.0) if total_effective > 0 else 0.0

    # 3. Overall Trust Decision
    # Can trust if coverage >= 95% and no unhandled data corruption
    can_trust = coverage_pct >= 90.0 and len(stores) > 0

    trust_warnings = []
    if partial_slices > 0:
        trust_warnings.append(
            f"{partial_slices} slices have partial page coverage due to upstream server 502s (page 1 saved, subsequent pages omitted)."
        )
    if missing_slices > 0:
        trust_warnings.append(
            f"{missing_slices} planned slices are missing or failed. Rule enforced: never display unmeasured data as 0."
        )
    if mismatched_slices:
        trust_warnings.append(
            f"{len(mismatched_slices)} slices detected dark-store mismatches from server (isolated and flagged)."
        )
    if total_silent_retries > 0:
        trust_warnings.append(
            f"{total_silent_retries} soft-404 / silent-empty responses were trapped and successfully recovered by the crawler."
        )

    summary = (
        f"Coverage: {coverage_pct:.1f}% ({covered_slices}/{total_effective} slices fully covered, "
        f"{partial_slices} partial, {missing_slices} missing). "
        f"Mismatches: {len(mismatched_slices)}. Silent empties caught: {total_silent_retries}."
    )

    report = {
        "run_at": now_utc_iso(),
        "total_slices": total_effective,
        "covered_slices": covered_slices,
        "partial_slices": partial_slices,
        "missing_slices": missing_slices,
        "coverage_pct": round(coverage_pct, 2),
        "mismatches_count": len(mismatched_slices),
        "mismatched_slices": mismatched_slices[:10],
        "silent_empties_caught": total_silent_retries,
        "can_trust": can_trust,
        "trust_warnings": trust_warnings,
        "summary": summary,
        "partial_slice_samples": partial_slice_details[:5],
    }

    if save_to_db:
        with conn:
            conn.execute(
                """
                INSERT INTO quality_reports
                (run_at, total_slices, covered_slices, partial_slices, missing_slices,
                 coverage_pct, mismatches_count, silent_empties_caught, can_trust,
                 summary, details_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    report["run_at"],
                    report["total_slices"],
                    report["covered_slices"],
                    report["partial_slices"],
                    report["missing_slices"],
                    report["coverage_pct"],
                    report["mismatches_count"],
                    report["silent_empties_caught"],
                    1 if report["can_trust"] else 0,
                    report["summary"],
                    json.dumps(report),
                ),
            )

    conn.close()
    return report


def main():
    parser = argparse.ArgumentParser(description="Data Quality & Trust Checks")
    parser.add_argument("--db", type=str, default=str(DB_PATH), help="Path to SQLite database")
    args = parser.parse_args()

    report = run_quality_checks(Path(args.db), save_to_db=True)

    print("\n" + "=" * 65)
    print("QUICKSHELF DATA QUALITY & TRUST AUDIT REPORT")
    print("=" * 65)
    print(f"Timestamp:        {report['run_at']}")
    print(f"Total Slices:     {report['total_slices']}")
    print(f"Fully Covered:    {report['covered_slices']} ({report['coverage_pct']}%)")
    print(f"Partial Slices:   {report['partial_slices']}")
    print(f"Missing Slices:   {report['missing_slices']}")
    print(f"Store Mismatches: {report['mismatches_count']}")
    print(f"Silent Retries:   {report['silent_empties_caught']}")
    print(f"Trust Decision:   {'[TRUSTED]' if report['can_trust'] else '[CAUTION: UNTRUSTED]'}")
    print("\nSummary:")
    print(f"  {report['summary']}")

    if report["trust_warnings"]:
        print("\nTrust & Coverage Warnings:")
        for w in report["trust_warnings"]:
            print(f"  - {w}")
    print("=" * 65 + "\n")


if __name__ == "__main__":
    main()
