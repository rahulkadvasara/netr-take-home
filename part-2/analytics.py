"""Domain analytics module for Peakfuel brand performance metrics.

Calculates:
- First-screen (positions 1-8) visibility split into Organic vs Sponsored, weighted by monthly_searches.
- Yesterday (2026-11-14) metrics vs prior baseline trend.
- Lost ground attribution: Stockout vs Ad Spend change vs Competitor Push.
- Peakfuel Stockout alerts (SKU, Store, since_date).
- Competitor Watch: slots gained, cities, keywords, timeline.
"""
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# Ensure part-2 is in sys.path
current_dir = Path(__file__).resolve().parent
if str(current_dir) not in sys.path:
    sys.path.insert(0, str(current_dir))

from db import DB_PATH, get_connection


def get_daily_visibility(db_path: Optional[Path] = None, brand: str = "Peakfuel") -> List[Dict[str, Any]]:
    """Calculates search-volume-weighted first-screen (pos 1-8) visibility for each day.

    Splits visibility into Organic and Sponsored shares.
    Formula per day:
      For each keyword k:
        organic_share(k) = (count of Peakfuel organic slots in pos 1..8) / (total stores * 8)
        sponsored_share(k) = (count of Peakfuel sponsored slots in pos 1..8) / (total stores * 8)
      weighted_organic = sum(organic_share(k) * searches(k)) / sum(searches(k))
      weighted_sponsored = sum(sponsored_share(k) * searches(k)) / sum(searches(k))
    """
    conn = get_connection(db_path)

    # 1. Total active stores count
    store_count = conn.execute("SELECT COUNT(*) FROM stores").fetchone()[0] or 1

    # 2. Daily metrics per keyword
    query = """
        SELECT r.day, r.keyword, k.monthly_searches,
               COUNT(r.id) as total_slots,
               SUM(CASE WHEN r.brand = :brand AND r.position <= 8 AND r.sponsored = 0 THEN 1 ELSE 0 END) as brand_organic_slots,
               SUM(CASE WHEN r.brand = :brand AND r.position <= 8 AND r.sponsored = 1 THEN 1 ELSE 0 END) as brand_sponsored_slots
        FROM search_results r
        JOIN keywords k ON r.keyword = k.keyword
        WHERE r.position <= 8
        GROUP BY r.day, r.keyword
        ORDER BY r.day ASC
    """
    rows = conn.execute(query, {"brand": brand}).fetchall()
    conn.close()

    # Aggregate by day with weights
    day_groups: Dict[str, List[Dict[str, Any]]] = {}
    for r in rows:
        day_groups.setdefault(r["day"], []).append(r)

    daily_results = []
    for day in sorted(day_groups.keys()):
        items = day_groups[day]
        total_weight = sum(item["monthly_searches"] for item in items)
        if total_weight == 0:
            continue

        weighted_org = 0.0
        weighted_spons = 0.0
        for item in items:
            w = item["monthly_searches"]
            # Available slots for this keyword on this day = store_count * 8
            avail = max(item["total_slots"], store_count * 8)
            org_share = item["brand_organic_slots"] / avail
            spons_share = item["brand_sponsored_slots"] / avail
            weighted_org += org_share * w
            weighted_spons += spons_share * w

        final_org = round((weighted_org / total_weight) * 100, 2)
        final_spons = round((weighted_spons / total_weight) * 100, 2)
        total_share = round(final_org + final_spons, 2)

        daily_results.append({
            "day": day,
            "organic_pct": final_org,
            "sponsored_pct": final_spons,
            "total_pct": total_share,
        })

    return daily_results


def get_morning_brief(db_path: Optional[Path] = None, brand: str = "Peakfuel") -> Dict[str, Any]:
    """Generates the executive summary / 30-second morning brief for yesterday (2026-11-14)."""
    trend = get_daily_visibility(db_path, brand)
    if not trend:
        return {"error": "No crawl data available yet"}

    yesterday = trend[-1]
    # Prior week average (baseline days 1 to 7)
    baseline_days = trend[:7]
    base_org = sum(d["organic_pct"] for d in baseline_days) / len(baseline_days) if baseline_days else yesterday["organic_pct"]
    base_spons = sum(d["sponsored_pct"] for d in baseline_days) / len(baseline_days) if baseline_days else yesterday["sponsored_pct"]
    base_total = sum(d["total_pct"] for d in baseline_days) / len(baseline_days) if baseline_days else yesterday["total_pct"]

    org_diff = round(yesterday["organic_pct"] - base_org, 2)
    spons_diff = round(yesterday["sponsored_pct"] - base_spons, 2)
    total_diff = round(yesterday["total_pct"] - base_total, 2)

    # Determine primary takeaway
    if total_diff < -2.0:
        headline = f"Peakfuel total first-screen visibility dropped by {abs(total_diff):.1f}% vs baseline."
        if org_diff < -1.5 and spons_diff >= 0:
            takeaway = "Visibility loss is driven by organic rank erosion under aggressive competitor push, despite steady ad spend."
        elif spons_diff < -1.5:
            takeaway = "Visibility loss is driven by sponsored slot drops, indicating competitor outbidding or budget exhaustion."
        else:
            takeaway = "Visibility loss is a combination of stockout events and competitor displacement in key categories."
    elif total_diff > 2.0:
        headline = f"Peakfuel first-screen visibility gained +{total_diff:.1f}% vs baseline."
        takeaway = "Strong organic gains and consistent sponsored presence drove top-of-search share expansion."
    else:
        headline = "Peakfuel visibility remained steady yesterday."
        takeaway = "Overall share held stable; monitor localized stockouts and competitor keyword tests."

    return {
        "yesterday_date": yesterday["day"],
        "yesterday_metrics": yesterday,
        "baseline_metrics": {
            "organic_pct": round(base_org, 2),
            "sponsored_pct": round(base_spons, 2),
            "total_pct": round(base_total, 2),
        },
        "change_pct": {
            "organic": org_diff,
            "sponsored": spons_diff,
            "total": total_diff,
        },
        "headline": headline,
        "takeaway": takeaway,
        "trend_14d": trend,
    }


def get_lost_ground_breakdown(db_path: Optional[Path] = None, brand: str = "Peakfuel") -> List[Dict[str, Any]]:
    """Analyzes where Peakfuel lost ground and attributes root causes:

    - Stockout: Peakfuel product was in top-8 or catalog, but in_stock == 0
    - Ad spend drop: Peakfuel lost sponsored slots (pos 1 or 5)
    - Competitor push: Competitor products took first-screen positions
    """
    conn = get_connection(db_path)
    days = [r["day"] for r in conn.execute("SELECT DISTINCT day FROM search_results ORDER BY day").fetchall()]
    if len(days) < 2:
        conn.close()
        return []

    day_start = days[0]
    day_end = days[-1]

    # Compare first-screen slots per keyword & store between day_start and day_end
    query = """
        SELECT r.keyword, r.requested_store_id, s.name as store_name, s.city,
               SUM(CASE WHEN r.day = :day_start AND r.brand = :brand AND r.position <= 8 THEN 1 ELSE 0 END) as slots_start,
               SUM(CASE WHEN r.day = :day_end AND r.brand = :brand AND r.position <= 8 THEN 1 ELSE 0 END) as slots_end,
               SUM(CASE WHEN r.day = :day_end AND r.brand = :brand AND r.in_stock = 0 THEN 1 ELSE 0 END) as oos_end,
               SUM(CASE WHEN r.day = :day_start AND r.brand = :brand AND r.sponsored = 1 THEN 1 ELSE 0 END) as spons_start,
               SUM(CASE WHEN r.day = :day_end AND r.brand = :brand AND r.sponsored = 1 THEN 1 ELSE 0 END) as spons_end,
               GROUP_CONCAT(DISTINCT CASE WHEN r.day = :day_end AND r.brand != :brand AND r.position <= 3 THEN r.brand END) as top_competitors
        FROM search_results r
        LEFT JOIN stores s ON r.requested_store_id = s.store_id
        WHERE r.day IN (:day_start, :day_end)
        GROUP BY r.keyword, r.requested_store_id
        HAVING slots_start > slots_end
        ORDER BY (slots_start - slots_end) DESC
    """
    rows = conn.execute(query, {"day_start": day_start, "day_end": day_end, "brand": brand}).fetchall()
    conn.close()

    breakdown = []
    for r in rows:
        lost = r["slots_start"] - r["slots_end"]
        # Determine root cause
        if r["oos_end"] > 0:
            cause = "Stockout"
            detail = f"{r['oos_end']} Peakfuel SKU(s) currently out of stock at this store"
        elif r["spons_start"] > r["spons_end"]:
            cause = "Ad Spend / Bid Drop"
            detail = f"Lost {r['spons_start'] - r['spons_end']} sponsored slot(s); outbid by rivals"
        else:
            cause = "Competitor Push"
            top_rival = r["top_competitors"] or "Rival brands"
            detail = f"Displaced organically by {top_rival} taking top ranks"

        breakdown.append({
            "keyword": r["keyword"],
            "store_id": r["requested_store_id"],
            "store_name": r["store_name"] or r["requested_store_id"],
            "city": r["city"] or "Unknown",
            "slots_lost": lost,
            "root_cause": cause,
            "detail": detail,
        })

    return breakdown


def get_stockout_alerts(db_path: Optional[Path] = None, brand: str = "Peakfuel") -> List[Dict[str, Any]]:
    """Identifies Peakfuel SKUs that are out of stock and pinpoints since when."""
    conn = get_connection(db_path)
    query = """
        SELECT r.product_id, r.title, r.requested_store_id as store_id, s.name as store_name, s.city,
               MIN(r.day) as first_oos_day,
               MAX(r.day) as latest_oos_day,
               COUNT(DISTINCT r.day) as days_affected
        FROM search_results r
        LEFT JOIN stores s ON r.requested_store_id = s.store_id
        WHERE r.brand = :brand AND r.in_stock = 0
        GROUP BY r.product_id, r.requested_store_id
        ORDER BY days_affected DESC, latest_oos_day DESC
    """
    rows = conn.execute(query, {"brand": brand}).fetchall()
    conn.close()

    alerts = []
    for r in rows:
        alerts.append({
            "product_id": r["product_id"],
            "title": r["title"],
            "store_id": r["store_id"],
            "store_name": r["store_name"] or r["store_id"],
            "city": r["city"],
            "since_date": r["first_oos_day"],
            "latest_date": r["latest_oos_day"],
            "days_affected": r["days_affected"],
            "status": "Active Stockout" if r["latest_oos_day"] == "2026-11-14" else "Recovered",
        })
    return alerts


def get_competitor_watch(db_path: Optional[Path] = None, brand: str = "Peakfuel") -> List[Dict[str, Any]]:
    """Analyzes competitor movements: who gained first-screen slots, on which keywords, and since when."""
    conn = get_connection(db_path)
    days = [r["day"] for r in conn.execute("SELECT DISTINCT day FROM search_results ORDER BY day").fetchall()]
    if len(days) < 2:
        conn.close()
        return []

    baseline_day = days[0]
    recent_day = days[-1]

    query = """
        WITH pos_counts AS (
            SELECT r.day, r.brand, s.city, r.keyword,
                   COUNT(r.id) as slots
            FROM search_results r
            LEFT JOIN stores s ON r.requested_store_id = s.store_id
            WHERE r.position <= 8 AND r.brand != :brand
            GROUP BY r.day, r.brand, s.city, r.keyword
        )
        SELECT b.brand, b.city,
               COUNT(DISTINCT b.keyword) as keywords_active,
               SUM(CASE WHEN b.day = :recent_day THEN b.slots ELSE 0 END) -
               SUM(CASE WHEN b.day = :baseline_day THEN b.slots ELSE 0 END) as net_slots_gained,
               GROUP_CONCAT(DISTINCT b.keyword) as affected_keywords
        FROM pos_counts b
        WHERE b.day IN (:baseline_day, :recent_day)
        GROUP BY b.brand, b.city
        HAVING net_slots_gained > 0
        ORDER BY net_slots_gained DESC
    """
    rows = conn.execute(query, {"baseline_day": baseline_day, "recent_day": recent_day, "brand": brand}).fetchall()

    # Find inflection date (when push started) for top competitor
    competitors = []
    for r in rows:
        inflection_query = """
            SELECT day, COUNT(id) as daily_slots
            FROM search_results
            WHERE brand = :comp_brand AND position <= 8
            GROUP BY day
            ORDER BY day ASC
        """
        day_counts = conn.execute(inflection_query, {"comp_brand": r["brand"]}).fetchall()
        # Detect day with biggest jump
        jump_day = baseline_day
        max_jump = 0
        for i in range(1, len(day_counts)):
            diff = day_counts[i]["daily_slots"] - day_counts[i - 1]["daily_slots"]
            if diff > max_jump:
                max_jump = diff
                jump_day = day_counts[i]["day"]

        competitors.append({
            "brand": r["brand"],
            "city": r["city"],
            "net_slots_gained": r["net_slots_gained"],
            "keywords_active": r["keywords_active"],
            "affected_keywords": r["affected_keywords"].split(",") if r["affected_keywords"] else [],
            "surge_started_on": jump_day,
        })

    conn.close()
    return competitors
