"""Validation script for Zepto crawled search results CSV.

Verifies schema adherence, coverage of all 3 localities x 10 keywords,
distinct store_ids, price sanity, sponsored flag strictness, and formats a clean report.
"""

import sys
import csv
import logging
from pathlib import Path
from collections import defaultdict
from typing import Dict, List, Set, Any
from datetime import datetime

REQUIRED_COLUMNS = [
    "locality",
    "keyword",
    "position",
    "product",
    "brand",
    "sponsored",
    "price",
    "in_stock",
    "units_available",
    "store_id",
    "crawled_at",
]

EXPECTED_LOCALITIES = [
    "Koramangala 5th Block, 560095",
    "Whitefield (ITPL Main Road), 560066",
    "Yelahanka New Town, 560064",
]

EXPECTED_KEYWORDS = [
    "protein bar",
    "peanut butter",
    "greek yogurt",
    "cold coffee",
    "energy drink",
    "dark chocolate",
    "muesli",
    "ice cream",
    "chips",
    "paneer",
]


class CSVValidator:
    """Validates the structure and data integrity of zepto_search_results.csv."""

    def __init__(self, csv_path: Path | str = "part1/zepto_search_results.csv"):
        self.csv_path = Path(csv_path)
        self.errors: List[str] = []
        self.warnings: List[str] = []
        self.rows: List[Dict[str, str]] = []

    def validate(self) -> bool:
        print(f"\n{'='*70}")
        print(f"VALIDATING DATASET: {self.csv_path}")
        print(f"{'='*70}")

        # 1. File existence
        if not self.csv_path.exists():
            self.errors.append(f"File not found: {self.csv_path}")
            self.report()
            return False

        if self.csv_path.stat().st_size == 0:
            self.errors.append(f"File is empty: {self.csv_path}")
            self.report()
            return False

        # 2. Read and verify headers
        with open(self.csv_path, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            fieldnames = [fn.strip() for fn in (reader.fieldnames or [])]
            if fieldnames != REQUIRED_COLUMNS:
                self.errors.append(
                    f"Header mismatch!\n  Expected: {REQUIRED_COLUMNS}\n  Found:    {fieldnames}"
                )
            self.rows = list(reader)

        if not self.rows:
            self.errors.append("CSV has headers but 0 data rows.")
            self.report()
            return False

        # 3. Track combinations, stores, and field integrity
        seen_pairs: Set[tuple] = set()
        locality_stores: Dict[str, Set[str]] = defaultdict(set)
        locality_keywords: Dict[str, Set[str]] = defaultdict(set)
        sponsored_counts: Dict[str, int] = defaultdict(int)
        in_stock_counts: Dict[str, int] = defaultdict(int)
        price_values: List[float] = []

        for row_idx, row in enumerate(self.rows, start=2):
            loc = row.get("locality", "").strip()
            kw = row.get("keyword", "").strip()
            pos = row.get("position", "").strip()
            prod = row.get("product", "").strip()
            brand = row.get("brand", "").strip()
            spons = row.get("sponsored", "").strip()
            price_str = row.get("price", "").strip()
            stock = row.get("in_stock", "").strip()
            units = row.get("units_available", "").strip()
            store_id = row.get("store_id", "").strip()
            crawled_at = row.get("crawled_at", "").strip()

            # Record tracking
            seen_pairs.add((loc, kw))
            if loc:
                locality_keywords[loc].add(kw)
            if loc and store_id:
                locality_stores[loc].add(store_id)

            # Check required non-empty fields
            if not prod:
                self.errors.append(f"Row {row_idx}: Missing product name")
            if not brand:
                self.warnings.append(f"Row {row_idx}: Missing brand for product '{prod}'")
            if not store_id:
                self.errors.append(f"Row {row_idx}: Missing store_id for locality '{loc}'")

            # Validate sponsored strictly 'yes' or 'no'
            if spons not in ["yes", "no"]:
                self.errors.append(
                    f"Row {row_idx}: Invalid 'sponsored' value '{spons}' (must be strictly 'yes' or 'no')"
                )
            sponsored_counts[spons] += 1

            # Validate in_stock
            if stock.lower() not in ["yes", "no", "true", "false"]:
                self.errors.append(
                    f"Row {row_idx}: Invalid 'in_stock' value '{stock}' (must be normalized 'yes'/'no' or boolean)"
                )
            in_stock_counts[stock.lower()] += 1

            # Validate price
            try:
                price = float(price_str)
                if price <= 0:
                    self.errors.append(f"Row {row_idx}: Non-positive price {price} for '{prod}'")
                elif price > 50000:
                    self.warnings.append(f"Row {row_idx}: Suspiciously high price {price} for '{prod}'")
                price_values.append(price)
            except ValueError:
                self.errors.append(f"Row {row_idx}: Invalid price format '{price_str}' for '{prod}'")

            # Validate units_available (can be empty string or positive int)
            if units:
                try:
                    units_val = int(units)
                    if units_val < 0:
                        self.errors.append(f"Row {row_idx}: Negative units_available {units_val}")
                except ValueError:
                    self.errors.append(f"Row {row_idx}: Non-integer units_available '{units}'")

            # Validate position
            try:
                pos_val = int(pos)
                if pos_val < 1:
                    self.errors.append(f"Row {row_idx}: Invalid position {pos_val}")
            except ValueError:
                self.errors.append(f"Row {row_idx}: Non-integer position '{pos}'")

            # Validate timestamp ISO-8601
            if crawled_at:
                try:
                    datetime.fromisoformat(crawled_at.replace("Z", "+00:00"))
                except ValueError:
                    self.errors.append(f"Row {row_idx}: Invalid ISO-8601 timestamp '{crawled_at}'")

        # 4. Verify all 3 localities are present
        for exp_loc in EXPECTED_LOCALITIES:
            if exp_loc not in locality_keywords:
                self.errors.append(f"Missing locality entirely: '{exp_loc}'")
            else:
                # Verify all 10 keywords are present in this locality
                missing_kw = set(EXPECTED_KEYWORDS) - locality_keywords[exp_loc]
                if missing_kw:
                    self.errors.append(
                        f"Locality '{exp_loc}' missing keywords: {sorted(list(missing_kw))}"
                    )

        # 5. Confirm distinct store_ids across localities
        distinct_stores_per_loc = {}
        for loc, stores in locality_stores.items():
            if len(stores) == 1:
                distinct_stores_per_loc[loc] = list(stores)[0]
            elif len(stores) > 1:
                self.warnings.append(f"Locality '{loc}' mapped to multiple store_ids: {stores}")
                distinct_stores_per_loc[loc] = list(stores)[0]
            else:
                self.errors.append(f"Locality '{loc}' has no store_id")

        unique_store_ids = set(distinct_stores_per_loc.values())
        if len(unique_store_ids) < len(EXPECTED_LOCALITIES):
            self.errors.append(
                f"Store IDs are not distinct across all localities! "
                f"Found {len(unique_store_ids)} unique store_ids for {len(EXPECTED_LOCALITIES)} localities: {distinct_stores_per_loc}"
            )

        self.report(
            seen_pairs=seen_pairs,
            distinct_stores=distinct_stores_per_loc,
            sponsored_counts=sponsored_counts,
            in_stock_counts=in_stock_counts,
            price_values=price_values,
        )

        return len(self.errors) == 0

    def report(
        self,
        seen_pairs: Set[tuple] = None,
        distinct_stores: Dict[str, str] = None,
        sponsored_counts: Dict[str, int] = None,
        in_stock_counts: Dict[str, int] = None,
        price_values: List[float] = None,
    ) -> None:
        """Print clean summary validation report."""
        print("\n--- VALIDATION SUMMARY REPORT ---")
        print(f"Total Rows Checked:     {len(self.rows)}")
        if seen_pairs:
            print(f"Locality-Keyword Pairs: {len(seen_pairs)} / 30 expected")
        if distinct_stores:
            print(f"\nResolved Dark Store IDs ({len(distinct_stores)} localities):")
            for loc, sid in distinct_stores.items():
                print(f"  - {loc[:32]}... -> {sid}")

        if sponsored_counts:
            print(f"\nSponsored Distribution:")
            print(f"  - Sponsored (yes): {sponsored_counts.get('yes', 0)}")
            print(f"  - Organic   (no):  {sponsored_counts.get('no', 0)}")

        if in_stock_counts:
            print(f"\nStock Availability:")
            print(f"  - In Stock:     {in_stock_counts.get('yes', 0) + in_stock_counts.get('true', 0)}")
            print(f"  - Out Of Stock: {in_stock_counts.get('no', 0) + in_stock_counts.get('false', 0)}")

        if price_values:
            min_p = min(price_values)
            max_p = max(price_values)
            avg_p = sum(price_values) / len(price_values)
            print(f"\nPrice Sanity Metrics (INR):")
            print(f"  - Min Price: Rs {min_p:.2f}")
            print(f"  - Max Price: Rs {max_p:.2f}")
            print(f"  - Avg Price: Rs {avg_p:.2f}")

        print("\n--- STATUS CHECKS ---")
        if self.warnings:
            print(f"[!] {len(self.warnings)} WARNINGS:")
            for w in self.warnings[:5]:
                print(f"    - {w}")
            if len(self.warnings) > 5:
                print(f"    ... and {len(self.warnings) - 5} more.")

        if self.errors:
            print(f"[X] {len(self.errors)} ERRORS DETECTED:")
            for e in self.errors[:10]:
                print(f"    - {e}")
            if len(self.errors) > 10:
                print(f"    ... and {len(self.errors) - 10} more.")
            print("\nRESULT: FAILED [X]\n")
        else:
            print("[V] ALL DATA INTEGRITY & SCHEMA CHECKS PASSED!")
            print("RESULT: SUCCESS [V]\n")


def main() -> None:
    csv_file = sys.argv[1] if len(sys.argv) > 1 else "part1/zepto_search_results.csv"
    validator = CSVValidator(csv_file)
    success = validator.validate()
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()
