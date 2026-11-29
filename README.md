# Founding Engineer Take-Home Assessment (Monorepo)

This repository contains the deliverables for the Founding Engineer take-home assessment.

## Repository Modules

- **[Part 1: Zepto Internal API Production Search Crawler](part1/README.md)**:
  - Zero-browser internal backend API crawler for Zepto quick-commerce across 3 Bengaluru localities and 10 keywords.
  - Coordinate-to-Dark-Store resolution (`lat/lng` → `store_id`).
  - Production resilience (TLS fingerprinting with `curl_cffi`, polite rate limits with jitter, exponential backoff retries, atomic resumable checkpointing).
  - Clean CSV dataset export (`part1/zepto_search_results.csv`), unit tests (`pytest`), validation script (`validate_csv.py`), and technical writeup (`part1/writeup.md`).

- **[Part 2: QuickShelf Intelligence Pipeline & "The Morning Page" Dashboard](part-2/README.md)**:
  - Crash-safe resumable crawler for synthetic quick-commerce platform mock (`part-2/quickshelf_mock.py`).
  - Real-world server fault handling (429 `Retry-After`, 500 backoff, persistent 502 page > 1 partial coverage, silent-empty 200 soft-404 retries, dark store mismatch isolation).
  - SQLite normalized database with WAL mode (`part-2/quickshelf.db`).
  - Data Quality & Trust auditing engine (`part-2/checks.py`).
  - "The Morning Page" executive decision dashboard (FastAPI + Tailwind CSS + Chart.js).
  - First-screen (positions 1–8) visibility split into Owned (Organic) vs Rented (Sponsored), weighted by `monthly_searches`.
  - Root cause attribution for lost ground (Stockout vs Competitor Push vs Ad Spend Drop).
  - Grounded Ask-Box AI chat assistant with safe SQL sandbox and verifiable query evidence (`part-2/ask_box.py`), evaluated by automated test suite (`part-2/eval_ask_box.py`).

![Dashboard](part-2/dashboard.png)

For full execution instructions, architecture details, and verification commands, see **[part1/README.md](part1/README.md)** and **[part-2/README.md](part-2/README.md)**.
