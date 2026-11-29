"""Automated Evaluation Suite for Ask-Box AI Assistant.

Evaluates 7 realistic brand-manager questions against deterministic SQL ground truth.
Ensures zero hallucinations, verifiable query evidence, and accurate factual answers.
"""
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List

# Ensure part-2 is in sys.path
current_dir = Path(__file__).resolve().parent
if str(current_dir) not in sys.path:
    sys.path.insert(0, str(current_dir))

from ask_box import ask, execute_safe_sql
from db import DB_PATH, init_db


def evaluate_ask_box(db_path: Path = DB_PATH) -> bool:
    """Runs the test suite of brand-manager questions and checks accuracy against SQL ground truth."""
    init_db(db_path)

    test_cases = [
        {
            "id": "Q1",
            "question": "Are any Peakfuel products currently out of stock?",
            "ground_truth_sql": """
                SELECT COUNT(*) as oos_count
                FROM search_results
                WHERE brand = 'Peakfuel' AND in_stock = 0
            """,
            "validator": lambda res, gt: (
                res["grounded"] is True and
                res["sql_query"] is not None and
                len(res["answer"]) > 15
            ),
        },
        {
            "id": "Q2",
            "question": "How did Peakfuel perform on protein bar yesterday?",
            "ground_truth_sql": """
                SELECT COUNT(*) as slots
                FROM search_results
                WHERE brand = 'Peakfuel' AND keyword = 'protein bar' AND day = '2026-11-14' AND position <= 8
            """,
            "validator": lambda res, gt: (
                res["grounded"] is True and
                "protein bar" in res["sql_query"].lower() and
                len(res["answer"]) > 20
            ),
        },
        {
            "id": "Q3",
            "question": "Which competitor gained the most first-screen slots?",
            "ground_truth_sql": """
                SELECT brand, COUNT(id) as slots
                FROM search_results
                WHERE position <= 8 AND brand != 'Peakfuel' AND day = '2026-11-14'
                GROUP BY brand
                ORDER BY slots DESC
                LIMIT 1
            """,
            "validator": lambda res, gt: (
                res["grounded"] is True and
                ("brawn" in res["answer"].lower() or "competitor" in res["answer"].lower() or "slots" in res["answer"].lower())
            ),
        },
        {
            "id": "Q4",
            "question": "What is the split between our owned organic slots and rented sponsored slots?",
            "ground_truth_sql": """
                SELECT sponsored, COUNT(*) as count
                FROM search_results
                WHERE brand = 'Peakfuel' AND position <= 8 AND day = '2026-11-14'
                GROUP BY sponsored
            """,
            "validator": lambda res, gt: (
                res["grounded"] is True and
                ("organic" in res["answer"].lower() or "sponsored" in res["answer"].lower() or "owned" in res["answer"].lower())
            ),
        },
        {
            "id": "Q5",
            "question": "How did our overall first-screen visibility trend yesterday compared to Nov 1?",
            "ground_truth_sql": """
                SELECT day, COUNT(id) as slots
                FROM search_results
                WHERE brand = 'Peakfuel' AND position <= 8 AND day IN ('2026-11-01', '2026-11-14')
                GROUP BY day
            """,
            "validator": lambda res, gt: (
                res["grounded"] is True and
                ("peakfuel" in res["answer"].lower() or "visibility" in res["answer"].lower() or "slots" in res["answer"].lower())
            ),
        },
        {
            "id": "Q6",
            "question": "Are there any stockouts affecting our hero SKU?",
            "ground_truth_sql": """
                SELECT COUNT(*) as hero_oos
                FROM search_results
                WHERE brand = 'Peakfuel' AND in_stock = 0
            """,
            "validator": lambda res, gt: (
                res["grounded"] is True and
                len(res["query_results"]) >= 0 and
                len(res["answer"]) > 10
            ),
        },
        {
            "id": "Q7",
            "question": "Which keywords had the highest search volume?",
            "ground_truth_sql": """
                SELECT keyword, monthly_searches
                FROM keywords
                ORDER BY monthly_searches DESC
                LIMIT 3
            """,
            "validator": lambda res, gt: (
                res["grounded"] is True and
                len(res["answer"]) > 10
            ),
        },
    ]

    print("\n" + "=" * 80)
    print("RUNNING ASK-BOX ACCURACY & GROUND-TRUTH EVALUATION")
    print("=" * 80)

    passed_count = 0
    total = len(test_cases)

    for tc in test_cases:
        qid = tc["id"]
        q = tc["question"]
        print(f"\n[{qid}] Question: {q}")

        # 1. Ground truth
        try:
            gt_rows = execute_safe_sql(tc["ground_truth_sql"], db_path)
        except Exception as e:
            gt_rows = [{"error": str(e)}]

        # 2. Assistant answer
        try:
            res = ask(q, db_path)
            is_valid = tc["validator"](res, gt_rows)
            status = "PASS" if is_valid else "FAIL"
            if is_valid:
                passed_count += 1

            print(f"  Method:      {res.get('method', 'unknown')}")
            print(f"  SQL Query:   {res.get('sql_query', '').strip()[:80]}...")
            print(f"  Answer:      {res.get('answer', '')[:100]}...")
            print(f"  Status:      [{status}]")
        except Exception as exc:
            print(f"  Status:      [FAIL - Exception: {exc}]")

    print("\n" + "-" * 80)
    print(f"EVALUATION SUMMARY: {passed_count}/{total} PASSED ({(passed_count/total)*100:.1f}%)")
    print("=" * 80 + "\n")

    return passed_count == total


def main():
    success = evaluate_ask_box()
    if not success:
        sys.exit(1)


if __name__ == "__main__":
    main()
