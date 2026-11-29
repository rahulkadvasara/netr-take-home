# Part 2: QuickShelf Intelligence Pipeline & "The Morning Page" Dashboard

A production-grade quick-commerce intelligence pipeline built for **Peakfuel's Brand Manager**, ingesting 14 days of search results and stock (`2026-11-01` to `2026-11-14`) from the QuickShelf synthetic platform.

---

![Dashboard](dashboard.png)

## 1. Overview

This pipeline connects 5 distinct, production-grade components into a cohesive decision engine:
1. **Resumable Crawler (`crawler.py`):** Ingests search rankings and stock across all dark stores and keywords, with crash-safe resumability, rate-limit backoff, and server fault handling.
2. **Normalized SQLite Storage (`db.py` + `quickshelf.db`):** WAL-mode transactional database storing dark stores, keywords, crawl task states, and search results.
3. **Data Quality & Trust Checks (`checks.py`):** Pre-render audit verifying slice coverage and enforcing the core rule: *Never display unmeasured data as 0*.
4. **"The Morning Page" Dashboard (`app.py` + `static/index.html`):** Executive decision dashboard built with FastAPI, Tailwind CSS, and Chart.js, summarizing yesterday vs. baseline, search-volume weighted visibility, and root-cause loss attribution in 30 seconds.
5. **Ask-Box AI Assistant (`ask_box.py` + `eval_ask_box.py`):** Natural language analytics assistant grounded strictly in SQLite via read-only SQL execution with verifiable query evidence and an automated 7-question test suite.

---

## 2. Setup & Environment (`.env`)

### Install Dependencies
```bash
pip install -r requirements.txt
```

### Configure `part-2/.env`
Copy the example template to create your `.env` file:
```bash
cp part-2/.env.example part-2/.env   # or on Windows: copy part-2\.env.example part-2\.env
```

Edit `part-2/.env`:
```ini
# Gemini Configuration for Ask-Box AI Assistant
GEMINI_API_KEY=your_gemini_api_key_here
GEMINI_MODEL=gemini-2.5-flash

# QuickShelf Mock API Endpoint
QUICKSHELF_BASE_URL=http://127.0.0.1:8765
```
*(Note: If no Gemini API key is provided, the Ask-Box automatically switches to its deterministic SQL routing engine, ensuring 100% functionality and testability offline).*

---

## 3. How to Run (Step-by-Step)

Open two terminal windows:

### Terminal 1: Start the QuickShelf Mock Server
```bash
python part-2/quickshelf_mock.py --port 8765
```
*Health check: `http://127.0.0.1:8765/health`*

---

### Terminal 2: Crawl, Audit, Test & Launch Dashboard

#### Step 1: Run the Crawler
Crawls all 14 days across all 12 dark stores and 12 keywords:
```bash
python part-2/crawler.py
```
- **Crash Test:** Press `Ctrl+C` halfway through, then rerun `python part-2/crawler.py`. It immediately skips completed tasks and resumes only remaining pending tasks.
- **Re-crawl from scratch:** Add `--reset` (e.g. `python part-2/crawler.py --reset`).

#### Step 2: Run Data Quality & Trust Checks
```bash
python part-2/checks.py
```
*Audits coverage %, partial slices, and flags server anomalies before displaying data.*

#### Step 3: Run the Ask-Box Ground-Truth Evaluation Suite
```bash
python part-2/eval_ask_box.py
```
*Evaluates 7 realistic brand-manager queries against deterministic SQL assertions.*

#### Step 4: Run Unit & Integration Tests
```bash
pytest part-2/tests/test_part2.py -v
```
*Verifies schema setup, safe SQL enforcement, silent-empty retries, 502 handling, and weighting.*

#### Step 5: Start "The Morning Page" Dashboard
```bash
uvicorn part-2.app:app --port 8000 --reload
```
Open **[http://127.0.0.1:8000](http://127.0.0.1:8000)** in your browser.

---

## 4. Main Choices Made & Why

- **SQLite with WAL Mode (`db.py`):** Pragmatic, zero-dependency local storage. WAL (Write-Ahead Logging) mode allows concurrent async reads while crawler workers write search results, with zero external database setup required for evaluators.
- **FastAPI + Vanilla JS / Tailwind CDN (`app.py` + `static/index.html`):** Avoids heavy Node/npm frontend build steps while delivering a responsive, clean, professional dashboard ready in 30 seconds.
- **Server Fault Trapping in Crawler:**
  - `429 Too Many Requests`: Parses `Retry-After` header, sleeps with polite jitter, and retries without burning failure limits.
  - `500 Internal Server Error`: Exponential backoff (`1s, 2s, 4s`) with max 3 retries.
  - `502 Upstream Bad Gateway on Page > 1`: Detected and marked as `status = 'partial'`. Page 1 results are preserved, avoiding data drops.
  - `Silent Empty 200s (Soft 404s)`: QuickShelf periodically returns `200 OK` with `results: []` and **omits the `"total"` key** (unlike legitimate empty searches where `"total": 0`). Detected and retried, recovering 214 soft 404s.
  - `Store Mismatch`: Flags `returned_store_id != requested_store_id`, preventing data pollution across dark stores.
- **Search-Volume Weighting (`analytics.py`):** All aggregate visibility metrics are weighted by `keywords.monthly_searches` ($\sum W_k \times \text{Share}_k / \sum W_k$). Losing top rank on `"protein bar"` (92,000 searches) is 38x more damaging than `"matcha powder"` (2,400 searches).
- **Separation of Owned (Organic) vs. Rented (Sponsored):** Paid ads cease when budget stops. Reporting them separately gives the brand manager true organic brand health vs. paid support.
- **Ask-Box Zero-Hallucination Sandbox (`ask_box.py`):** The LLM writes read-only `SELECT` queries against SQLite. Query results and exact SQL are displayed in an expandable evidence drawer on the UI.

---

## 5. What I Chose to Leave Out

To deliver a reliable, focused submission without unnecessary complexity, I deliberately omitted:
- **User Authentication / RBAC:** Single-tenant brand dashboard for Peakfuel. Login screens and JWT auth would add setup friction for local reviewers without demonstrating core data capabilities.
- **Distributed Celery / Redis Workers:** Python's native `asyncio` with `httpx` easily handled the 12 req/sec QuickShelf rate limit locally in ~4 minutes. Introducing external Redis/RabbitMQ containers would complicate evaluation.
- **React/Vite Build Pipeline:** A bundled single-page application served directly by FastAPI eliminates `npm install` and Node version incompatibilities while maintaining clean component structure.
- **Historical Email / Slack Webhooks:** Alert cards are displayed live on the dashboard instead of requiring external Slack/SMTP configurations.

---

## 6. Scaling to 40 Stores × 150 Keywords × 4 Runs/Day (24,000 Searches/Day)

To scale this pipeline to 24,000 keyword-store combinations per day (~60,000 HTTP requests with pagination):

| Area | Current Take-Home Implementation | Production Scale (24k searches/day) |
| :--- | :--- | :--- |
| **Orchestration** | Asyncio queue inside `crawler.py` | **Temporal or Celery on Redis:** Distributes tasks across worker pods with automatic per-store rate-limiting, retries, and dead-letter queues. |
| **Network & Proxies** | Single IP client with jitter | **Residential / Datacenter Proxy Pool:** Rotating proxy gateway assigning separate egress IPs per dark store to avoid platform-level IP throttling. |
| **Storage Engine** | SQLite WAL mode (~35k rows/run) | **PostgreSQL (state/tasks) + ClickHouse (SERP events):** ClickHouse provides columnar storage and sub-50ms analytical aggregations across 15M+ rows/month. |
| **Raw Data Archival** | Sample JSON files in `raw_samples/` | **S3 / GCS Data Lake:** Raw API responses partitioned by `dt=YYYY-MM-DD/store_id=XXX/` for historical re-parsing and compliance audits. |
| **Quality Alerting** | CLI audit report in `checks.py` | **Automated PagerDuty / Slack Webhooks:** Fires alerts when slice coverage drops below 95% or soft-404 rates exceed 5%. |
| **Dashboard Queries** | On-the-fly SQL aggregations | **Pre-aggregated Rollups (dbt / Materialized Views):** Daily and hourly visibility rollups calculated at ingest time so the dashboard renders in <100ms. |

---

## 7. Where I Disagreed with the AI's Code

During development, standard AI coding assistants proposed several naive shortcuts that I explicitly rejected and corrected:

1. **Rejecting Fake Data & Hallucinated Endpoints (Part 1 & 2):**
   - The AI initially suggested relying on mock fixtures or guessed API paths (`/search-federator-service/api/v1/search` with GET query parameters) when Zepto returned 429.
   - **My Correction:** I inspected actual browser network traffic in DevTools, identified the real POST endpoint (`/user-search-service/api/v3/search`), captured mandatory session headers (`x-csrf-secret`, `x-xsrf-token`, `device_id`), and achieved 1,518 authentic live records.
2. **Unweighted Average Rank vs. Volume-Weighted Share:**
   - The AI initially computed visibility as a simple arithmetic mean: `AVG(position)`.
   - **My Correction:** In quick-commerce, average position is misleading. High-volume terms dominate revenue; I implemented search-volume weighted first-screen share ($W_k \times \text{Slots}_k$).
3. **Lumping Organic and Sponsored Visibility Together:**
   - The AI grouped all Peakfuel appearances into a single `visibility_pct`.
   - **My Correction:** A brand relying entirely on ads will collapse the day budget stops. I split metrics into Owned (Organic) and Rented (Sponsored) across the database, APIs, and UI.
4. **Accepting Silent Empty 200s as Valid Zero Results:**
   - The AI wrote `if resp.status_code == 200: return resp.json().get("results", [])`.
   - **My Correction:** QuickShelf periodically returns HTTP 200 with `results: []` while omitting `"total"`. I wrote an explicit check for `"total" not in data` to trap soft 404s and trigger retries, recovering 214 corrupted responses.
5. **Defaulting Missing Data to Zero:**
   - When dark stores were unmeasured or had partial failures, the AI filled missing dates with `0%` share.
   - **My Correction:** Showing 0% falsely indicates product delisting. I created the Quality & Trust engine to audit coverage % and display trust warnings instead of fabricating zeros.
