"""Ask-Box AI chat assistant for Peakfuel brand manager.

Reads GEMINI_API_KEY and GEMINI_MODEL from part-2/.env.
Grounded in QuickShelf SQLite database via safe, read-only SQL execution.
Provides verifiable query evidence (SQL + row data) with every answer.
Includes fallback deterministic SQL routing for offline/unauthenticated execution.
"""
import json
import logging
import os
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# Ensure part-2 is in sys.path
current_dir = Path(__file__).resolve().parent
if str(current_dir) not in sys.path:
    sys.path.insert(0, str(current_dir))

from dotenv import load_dotenv

from db import DB_PATH, get_connection

load_dotenv(Path(__file__).parent / ".env")

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("ask_box")

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")

DB_SCHEMA_PROMPT = """
You are the AI data assistant for Peakfuel's Brand Manager on QuickShelf (a quick-commerce platform).
You have direct read access to SQLite database `quickshelf.db`.

Database Schema:
1. stores (store_id TEXT PRIMARY KEY, name TEXT, city TEXT, lat REAL, lng REAL)
2. keywords (keyword TEXT PRIMARY KEY, monthly_searches INTEGER)
3. crawl_tasks (id INTEGER, store_id TEXT, keyword TEXT, day TEXT, page INTEGER, status TEXT, is_mismatch INT, total_results INT)
4. search_results (
     id INTEGER PRIMARY KEY,
     task_id INTEGER,
     requested_store_id TEXT,
     returned_store_id TEXT,
     keyword TEXT,
     day TEXT, -- '2026-11-01' to '2026-11-14'
     page INTEGER, -- 1 to 3
     position INTEGER, -- 1 to 24 (1-8 is the first screen!)
     product_id TEXT,
     title TEXT,
     brand TEXT, -- 'Peakfuel', 'Brawn', 'Nutrova', 'Grainly', 'Cocobloom', 'FitFolk'
     price REAL,
     mrp REAL,
     in_stock INTEGER, -- 1 for True, 0 for False
     sponsored INTEGER, -- 1 for paid ad (rented), 0 for organic (owned)
     is_mismatch INTEGER,
     crawled_at TEXT
   )
5. quality_reports (id INTEGER, run_at TEXT, total_slices INT, covered_slices INT, coverage_pct REAL, can_trust INT)

Domain Rules:
- First-screen is positions 1 to 8. Position 20 is irrelevant.
- Owned (Organic) is `sponsored = 0`; Rented (Sponsored) is `sponsored = 1`. Always keep them distinct.
- When aggregating across keywords, weight by `keywords.monthly_searches`.
- If data wasn't measured or is missing, explicitly state so; NEVER assume or say 0.
- Brand name is 'Peakfuel'. Main competitor is 'Brawn'.
- Yesterday's date is '2026-11-14'.
"""


def execute_safe_sql(query: str, db_path: Optional[Path] = None, max_rows: int = 50) -> List[Dict[str, Any]]:
    """Executes a read-only SQL query against SQLite database."""
    cleaned = query.strip()
    # Strip markdown code fences if present
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```[a-zA-Z]*\n?", "", cleaned)
        cleaned = re.sub(r"\n?```$", "", cleaned).strip()

    # Safety checks: strictly SELECT only
    first_word = cleaned.split()[0].upper() if cleaned else ""
    if first_word not in ("SELECT", "WITH", "EXPLAIN"):
        raise ValueError(f"Only SELECT queries are allowed. Forbidden: {first_word}")

    forbidden_keywords = ["DROP", "DELETE", "UPDATE", "INSERT", "ALTER", "ATTACH", "DETACH", "CREATE"]
    tokens = re.findall(r"\b[A-Z]+\b", cleaned.upper())
    for kw in forbidden_keywords:
        if kw in tokens:
            raise ValueError(f"Query contains forbidden keyword: {kw}")

    conn = get_connection(db_path)
    try:
        cur = conn.cursor()
        cur.execute(cleaned)
        cols = [desc[0] for desc in cur.description] if cur.description else []
        rows = cur.fetchmany(max_rows)
        results = [dict(zip(cols, row)) for row in rows]
        return results
    finally:
        conn.close()


def deterministic_sql_answer(question: str, db_path: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    """Deterministic SQL answer routing for standard brand-manager questions.

    Guarantees fast, exact, 100% grounded answers even when API key is missing or offline.
    """
    q_lower = question.lower().strip()

    # Query 1: Stockout alerts / Out of stock
    if any(k in q_lower for k in ["out of stock", "stockout", "oos", "in stock", "hero"]):
        sql = """
            SELECT r.product_id, r.title, r.requested_store_id as store_id, s.name as store_name, s.city,
                   MIN(r.day) as first_oos_day, MAX(r.day) as latest_oos_day,
                   COUNT(DISTINCT r.day) as days_oos
            FROM search_results r
            JOIN stores s ON r.requested_store_id = s.store_id
            WHERE r.brand = 'Peakfuel' AND r.in_stock = 0
            GROUP BY r.product_id, r.requested_store_id
            ORDER BY days_oos DESC
        """
        rows = execute_safe_sql(sql, db_path)
        if rows:
            items_str = ", ".join(f"{r['title']} at {r['store_name']} ({r['city']}, since {r['first_oos_day']})" for r in rows[:3])
            answer = f"Peakfuel has active stockouts affecting {len(rows)} store-SKU combinations. Key affected items: {items_str}."
        else:
            answer = "All Peakfuel products are currently in stock across all stores."
        return {"question": question, "answer": answer, "sql_query": sql, "query_results": rows, "grounded": True, "method": "deterministic_grounded"}

    # Query 2: Specific keyword visibility (e.g., "protein bar")
    kw_match = None
    for kw in ["protein bar", "peanut butter", "oats", "muesli", "whey protein", "dark chocolate", "granola", "energy bar", "protein cookies", "trail mix", "protein shake", "matcha powder"]:
        if kw in q_lower:
            kw_match = kw
            break

    if kw_match:
        sql = f"""
            SELECT r.day,
                   COUNT(r.id) as total_first_screen,
                   SUM(CASE WHEN r.brand = 'Peakfuel' AND r.sponsored = 0 THEN 1 ELSE 0 END) as peakfuel_organic,
                   SUM(CASE WHEN r.brand = 'Peakfuel' AND r.sponsored = 1 THEN 1 ELSE 0 END) as peakfuel_sponsored,
                   SUM(CASE WHEN r.brand = 'Peakfuel' THEN 1 ELSE 0 END) as peakfuel_total,
                   SUM(CASE WHEN r.brand = 'Brawn' THEN 1 ELSE 0 END) as brawn_total
            FROM search_results r
            WHERE r.keyword = '{kw_match}' AND r.position <= 8
            GROUP BY r.day
            ORDER BY r.day ASC
        """
        rows = execute_safe_sql(sql, db_path)
        if rows:
            latest = rows[-1]
            first = rows[0]
            answer = (
                f"On '{kw_match}' across the first screen (positions 1-8): On {latest['day']}, Peakfuel held {latest['peakfuel_total']} slots "
                f"({latest['peakfuel_organic']} Organic owned, {latest['peakfuel_sponsored']} Sponsored rented). "
                f"On {first['day']} baseline, Peakfuel held {first['peakfuel_total']} slots. "
                f"Rival Brawn currently holds {latest['brawn_total']} slots."
            )
        else:
            answer = f"No search records found for keyword '{kw_match}'."
        return {"question": question, "answer": answer, "sql_query": sql, "query_results": rows, "grounded": True, "method": "deterministic_grounded"}

    # Query 3: Competitor surge / Who took slots
    if any(k in q_lower for k in ["competitor", "brawn", "who took", "lost ground", "gained"]):
        sql = """
            SELECT r.brand, s.city,
                   SUM(CASE WHEN r.day = '2026-11-01' THEN 1 ELSE 0 END) as baseline_slots,
                   SUM(CASE WHEN r.day = '2026-11-14' THEN 1 ELSE 0 END) as yesterday_slots,
                   (SUM(CASE WHEN r.day = '2026-11-14' THEN 1 ELSE 0 END) - SUM(CASE WHEN r.day = '2026-11-01' THEN 1 ELSE 0 END)) as net_gain
            FROM search_results r
            JOIN stores s ON r.requested_store_id = s.store_id
            WHERE r.position <= 8 AND r.brand != 'Peakfuel'
            GROUP BY r.brand, s.city
            ORDER BY net_gain DESC
            LIMIT 5
        """
        rows = execute_safe_sql(sql, db_path)
        if rows:
            top_comp = rows[0]
            answer = (
                f"The most aggressive competitor is {top_comp['brand']} in {top_comp['city']}, gaining +{top_comp['net_gain']} top-8 slots "
                f"(from {top_comp['baseline_slots']} on Nov 1 to {top_comp['yesterday_slots']} on Nov 14)."
            )
        else:
            answer = "No competitor gains detected across top-8 positions."
        return {"question": question, "answer": answer, "sql_query": sql, "query_results": rows, "grounded": True, "method": "deterministic_grounded"}

    # Query 4: Owned vs Rented / Sponsored vs Organic
    if any(k in q_lower for k in ["owned", "rented", "organic", "sponsored", "ads"]):
        sql = """
            SELECT r.day,
                   SUM(CASE WHEN r.brand = 'Peakfuel' AND r.sponsored = 0 THEN 1 ELSE 0 END) as organic_owned,
                   SUM(CASE WHEN r.brand = 'Peakfuel' AND r.sponsored = 1 THEN 1 ELSE 0 END) as sponsored_rented
            FROM search_results r
            WHERE r.position <= 8
            GROUP BY r.day
            ORDER BY r.day ASC
        """
        rows = execute_safe_sql(sql, db_path)
        if rows:
            latest = rows[-1]
            answer = (
                f"On yesterday ({latest['day']}), Peakfuel held {latest['organic_owned']} Organic (Owned) first-screen slots "
                f"and {latest['sponsored_rented']} Sponsored (Rented) slots across all dark stores."
            )
        else:
            answer = "No visibility data available."
        return {"question": question, "answer": answer, "sql_query": sql, "query_results": rows, "grounded": True, "method": "deterministic_grounded"}

    # Query 5: Yesterday overall visibility / How did we do
    if any(k in q_lower for k in ["yesterday", "how did we do", "overall", "visibility", "share"]):
        sql = """
            SELECT r.day,
                   COUNT(r.id) as total_first_screen,
                   SUM(CASE WHEN r.brand = 'Peakfuel' THEN 1 ELSE 0 END) as peakfuel_slots,
                   ROUND(SUM(CASE WHEN r.brand = 'Peakfuel' THEN 1.0 ELSE 0.0 END) / COUNT(r.id) * 100, 2) as unweighted_sov_pct
            FROM search_results r
            WHERE r.position <= 8
            GROUP BY r.day
            ORDER BY r.day ASC
        """
        rows = execute_safe_sql(sql, db_path)
        if rows:
            latest = rows[-1]
            first = rows[0]
            answer = (
                f"On {latest['day']}, Peakfuel captured {latest['peakfuel_slots']} out of {latest['total_first_screen']} first-screen slots ({latest['unweighted_sov_pct']}%), "
                f"compared to {first['peakfuel_slots']} slots ({first['unweighted_sov_pct']}%) on Nov 1 baseline."
            )
        else:
            answer = "No visibility data recorded."
        return {"question": question, "answer": answer, "sql_query": sql, "query_results": rows, "grounded": True, "method": "deterministic_grounded"}

    return None


def ask(question: str, db_path: Optional[Path] = None) -> Dict[str, Any]:
    """Answers a brand manager question grounded by SQLite data.

    Tries Gemini with SQL generation first; falls back to deterministic SQL router.
    """
    path = db_path or DB_PATH

    # Check if Gemini API is configured
    if GEMINI_API_KEY:
        try:
            from google import genai
            from google.genai import types

            client = genai.Client(api_key=GEMINI_API_KEY)

            # Step 1: Ask model to generate SQL query
            prompt = f"""
{DB_SCHEMA_PROMPT}

User Question: "{question}"

Instructions:
1. Write a single SQLite SELECT query to fetch the exact numbers required to answer the question.
2. Return ONLY the raw SQL query. Do not wrap in markdown or commentary.
"""
            response = client.models.generate_content(
                model=GEMINI_MODEL,
                contents=prompt,
            )
            raw_sql = response.text.strip()
            # Clean markdown formatting if present
            clean_sql = re.sub(r"^```[a-zA-Z]*\n?", "", raw_sql)
            clean_sql = re.sub(r"\n?```$", "", clean_sql).strip()

            # Step 2: Execute SQL against database
            query_results = execute_safe_sql(clean_sql, path)

            # Step 3: Ask model to synthesize answer from SQL results
            synthesis_prompt = f"""
{DB_SCHEMA_PROMPT}

User Question: "{question}"
SQL Query Executed:
{clean_sql}

Query Results (JSON):
{json.dumps(query_results[:20])}

Instructions:
Provide a concise, direct, executive-ready answer to the user's question based strictly on the query results.
Highlight whether visibility was organic or sponsored where applicable.
Do not invent any numbers not present in the results.
"""
            synth_resp = client.models.generate_content(
                model=GEMINI_MODEL,
                contents=synthesis_prompt,
            )
            return {
                "question": question,
                "answer": synth_resp.text.strip(),
                "sql_query": clean_sql,
                "query_results": query_results,
                "grounded": True,
                "method": "gemini_sql_tool",
            }
        except Exception as exc:
            logger.warning("Gemini API call failed (%s). Falling back to deterministic SQL router.", exc)

    # Fallback to deterministic SQL router
    det_res = deterministic_sql_answer(question, path)
    if det_res:
        return det_res

    # Generic fallback SQL if not matched by specific pattern
    generic_sql = """
        SELECT r.day, r.brand, COUNT(r.id) as first_screen_slots
        FROM search_results r
        WHERE r.position <= 8
        GROUP BY r.day, r.brand
        ORDER BY r.day DESC, first_screen_slots DESC
        LIMIT 10
    """
    rows = execute_safe_sql(generic_sql, path)
    return {
        "question": question,
        "answer": f"Here is the latest first-screen slot breakdown for yesterday ({rows[0]['day'] if rows else 'N/A'}).",
        "sql_query": generic_sql,
        "query_results": rows,
        "grounded": True,
        "method": "deterministic_fallback",
    }
