# Netr Founding Engineer Take-Home Assessment

Production-grade take-home assessment submission for Netr, featuring a zero-browser internal backend crawler for Zepto (Part 1) and an end-to-end quick-commerce intelligence pipeline with "The Morning Page" executive dashboard and AI assistant for QuickShelf (Part 2).

---

## Repository Structure

```text
netr-take-home/
├── part1/                      # Part 1: Zepto Internal API Production Crawler
│   ├── README.md               # Part 1 Quickstart & Architecture Guide
│   ├── writeup.md              # Technical writeup on internal endpoints & resilience
│   ├── crawler.py              # Main crawler orchestrator
│   ├── client.py               # HTTP client (TLS fingerprinting, retries, headers)
│   ├── parser.py               # Search response parser & normalizer
│   ├── checkpoint.py           # Atomic JSON checkpoint manager
│   ├── validate_csv.py         # Standalone CSV validation script
│   ├── zepto_search_results.csv# Live crawl results dataset (1,518 rows)
│   ├── raw_samples/            # Sample raw backend JSON API responses
│   └── tests/                  # Pytest unit & integration test suite
│
├── part-2/                     # Part 2: QuickShelf Intelligence Pipeline & "The Morning Page"
│   ├── README.md               # Part 2 Quickstart, Architecture & Scaling Guide
│   ├── quickshelf_mock.py      # QuickShelf platform mock (port 8765)
│   ├── crawler.py              # Crash-safe resumable crawler (14 days, 12 stores)
│   ├── db.py                   # SQLite schema, indexing & WAL helpers
│   ├── quickshelf.db           # Persistent SQLite database
│   ├── checks.py               # Data Quality & Trust checks engine
│   ├── analytics.py            # Search-volume weighted metrics & root-cause attribution
│   ├── app.py                  # FastAPI server for dashboard & Ask-Box APIs
│   ├── static/index.html       # "The Morning Page" single-page UI (Tailwind + Chart.js)
│   ├── ask_box.py              # AI assistant with read-only SQL grounding
│   ├── eval_ask_box.py         # Automated evaluation suite (7 queries vs SQL ground truth)
│   └── tests/                  # Pytest unit tests for crawler, metrics & safe SQL
│
├── chat_logs/                  # Development audit trail & conversation transcripts
│   └── antigravity.md
│
├── requirements.txt            # Unified dependencies
└── pytest.ini                  # Pytest configuration
```

---

## Quick Links to Documentation

- **Part 1 — Zepto Production Crawler:**
  - **[part1/README.md](part1/README.md)**: Full setup, `.env` configuration, run commands, and dataset verification.
  - **[part1/writeup.md](part1/writeup.md)**: 350-word engineering writeup on Zepto internal endpoints, bot mitigation, and production durability.
- **Part 2 — QuickShelf Pipeline & "The Morning Page":**
  - **[part-2/README.md](part-2/README.md)**: Architecture, crawler resumability, data quality checks, FastAPI dashboard, Ask-Box AI evaluation, scaling analysis (24,000 searches/day), and technical critiques.

![Dashboard](part-2/dashboard.png)