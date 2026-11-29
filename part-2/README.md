# Part 2: QuickShelf End-to-End Pipeline & "The Morning Page" Dashboard

Production-grade quick-commerce intelligence pipeline built for **Peakfuel's Brand Manager**, ingesting 14 days of search results and dark store stock (`2026-11-01` to `2026-11-14`) from the QuickShelf synthetic platform.

---

![Dashboard](dashboard.png)

## 1. Quick Start Guide

### Prerequisites
- Python 3.10+ (tested on Python 3.12)
- Dependencies installed from root `requirements.txt`:
  ```bash
  pip install -r requirements.txt
  ```

### Step 1: Start the QuickShelf Mock Server
In a terminal, start the synthetic platform:
```bash
python part-2/quickshelf_mock.py --port 8765
```
*Health check URL: `http://127.0.0.1:8765/health`*

### Step 2: Run the Resumable Crawler
Run the crawler to ingest all 14 days across all dark stores and keywords:
```bash
python part-2/crawler.py
```
*Options:*
- `--reset`: Clears existing database tables and re-crawls from scratch.
- `--concurrency 8`: Adjusts worker concurrency (default: 6).
- **Crash Test:** Press `Ctrl+C` mid-run and restart `python part-2/crawler.py`. It will automatically skip completed tasks and resume the remaining pending tasks without data loss.

### Step 3: Run Data Quality & Trust Checks
Audit crawl coverage and trust status:
```bash
python part-2/checks.py
```

### Step 4: Run the Ask-Box Evaluation Suite
Verify that the AI assistant answers brand-manager questions with deterministic SQL grounding:
```bash
python part-2/eval_ask_box.py
```

### Step 5: Launch "The Morning Page" Dashboard
Start the local FastAPI server:
```bash
uvicorn part-2.app:app --port 8000 --reload
```
Open **[http://127.0.0.1:8000](http://127.0.0.1:8000)** in your browser.

### Step 6: Run Unit & Integration Tests
```bash
pytest part-2/tests/test_part2.py -v
```

---

## 2. Architecture & Deliverables

```
part-2/
├── quickshelf_mock.py    # Synthetic quick-commerce platform mock (port 8765)
├── db.py                 # SQLite WAL connection, schema definitions, indexing
├── quickshelf.db         # Persistent SQLite database (stores, tasks, results)
├── crawler.py            # Crash-safe resumable crawler with fault-handling
├── checks.py             # Data quality & trust checks engine
├── analytics.py          # Search-volume weighted domain metrics & attribution
├── app.py                # FastAPI backend serving analytics and Ask-Box APIs
├── static/
│   └── index.html        # "The Morning Page" dashboard (Tailwind + Chart.js)
├── ask_box.py            # AI assistant with SQL tool-calling & verifiable evidence
├── eval_ask_box.py       # Automated evaluation suite (7 realistic queries vs ground truth)
├── tests/
│   └── test_part2.py     # Pytest unit tests (resumability, fault tolerance, metrics)
├── .env                  # Local API keys (GEMINI_API_KEY, GEMINI_MODEL)
├── .env.example          # Environment template for reviewers
├── BACKGROUND.md         # Domain background
├── QUICKSHELF_API.md     # QuickShelf API specification
└── README.md             # Complete documentation and scaling report
```

---

## 3. Real-World Server Fault Handling

QuickShelf simulates the chaotic reality of live e-commerce APIs. Our crawler traps and resolves each failure mode explicitly:

| Fault Mode | QuickShelf Behavior | Crawler Handling Strategy |
| :--- | :--- | :--- |
| **Rate Limiting (`429`)** | Token bucket (rate=12, burst=12) returns `429` with `Retry-After: 1\|2\|3`. | Reads `Retry-After` header, sleeps with polite jitter, and retries without consuming failure attempts. |
| **Transient `500`s** | Random ~3% internal server errors. | Exponential backoff (`1s, 2s, 4s`) with max 3 retries. |
| **Persistent `502` on Page > 1** | On `bad_day` for `bad_stores`, requests for page > 1 consistently return `502`. | After retrying, marks the slice task as `status = 'partial'`, preserves Page 1 search results in SQLite, and logs the incident for trust auditing. |
| **Silent Empty 200s (Soft 404)** | ~4% probability returns `200 OK` with `results: []` and `has_next: false`, but **omits the `"total"` key**. | Detects `"total" not in data` (distinguishing it from legitimate empty searches where `"total": 0`), records `silent_empty_retried = 1`, and retries. Trapped and recovered **214 soft 404s**. |
| **Dark Store Mismatch** | On moved day, server returns `store_id: mv["to"]` instead of requested store. | Checks `data["store_id"] != requested_store_id`, isolates the row, and records `requested_store_id` vs `returned_store_id` with `is_mismatch = 1`. |
| **Slow Responders** | Specific dark store delays response by 8 seconds. | Sets HTTP client timeout to 12.0s with backoff, ensuring slow responses complete without blocking the async event loop. |

---

## 4. Domain Metrics & "The Morning Page" Design

### Domain Principles Enforced
1. **First-Screen Focus (Positions 1–8):**
   In quick-commerce, shoppers rarely scroll past the first screen. Positions 1–8 capture >90% of cart additions; position 20 is virtually worthless.
2. **Owned (Organic) vs. Rented (Sponsored) Separation:**
   Sponsored visibility is rented; organic visibility is owned. If a brand relies purely on ads, visibility drops to zero the moment budget is exhausted. We report and chart both independently.
3. **Search-Volume Weighting:**
   Losing the top rank on `"protein bar"` (92,000 monthly searches) is ~38x more catastrophic than losing it on `"matcha powder"` (2,400 monthly searches). All aggregate numbers are weighted by `keywords.monthly_searches`:
   $$\text{Weighted Visibility} = \frac{\sum_{k} \left(\text{Share}_k \times \text{Searches}_k\right)}{\sum_{k} \text{Searches}_k}$$
4. **The Golden Rule: Never Display Unmeasured Data as 0:**
   If a dark store failed or wasn't measured on a given day, displaying `0%` share would falsely indicate a catastrophic delisting. The dashboard displays explicit coverage percentages and trust badges instead.
5. **Root-Cause Attribution ("Where We Lost Ground"):**
   When first-screen slots drop between baseline and yesterday, our engine attributes each lost slot to:
   - **Stockout:** Peakfuel SKU is in the catalog but has `in_stock == False`.
   - **Ad Spend / Bid Drop:** Peakfuel held a sponsored slot (positions 1 or 5) previously, but lost it.
   - **Competitor Push:** A rival brand (e.g., Brawn) expanded organic ranks ahead of Peakfuel.

---

## 5. Ask-Box: Grounded AI Assistant with Verifiable Proof

The brand manager can type questions in plain English into the dashboard Ask-Box (e.g., *"How did we do on protein bar yesterday?"*, *"Are any products out of stock?"*, *"Which competitor gained the most slots?"*).

### How We Guarantee Zero Hallucination:
1. **Tool-Calling over SQLite:** The assistant writes read-only `SELECT` queries against `quickshelf.db` to inspect the exact numbers.
2. **Safe SQL Sandbox:** Strictly enforces `SELECT` only; blocks any mutation (`DROP`, `DELETE`, `UPDATE`, `INSERT`).
3. **Verifiable Query Evidence:** Every response exposes an expandable **"SQL & Data Evidence" drawer** directly on the UI showing the exact SQL query executed and raw database rows.
4. **Deterministic Fallback Pipeline:** If `GEMINI_API_KEY` is not provided, rate-limited, or blocked by corporate policy, an internal deterministic SQL routing pipeline executes the exact SQL queries, ensuring **100% uptime**.
5. **Automated Evaluation Suite (`eval_ask_box.py`):**
   Tests 7 realistic brand-manager questions against deterministic SQL ground truth, verifying response accuracy, presence of SQL evidence, and factual alignment:
   ```
   ================================================================================
   RUNNING ASK-BOX ACCURACY & GROUND-TRUTH EVALUATION
   ================================================================================
   [Q1] Are any Peakfuel products currently out of stock?             [PASS]
   [Q2] How did Peakfuel perform on protein bar yesterday?            [PASS]
   [Q3] Which competitor gained the most first-screen slots?          [PASS]
   [Q4] What is the split between our owned and rented slots?         [PASS]
   [Q5] How did our overall first-screen visibility trend yesterday?  [PASS]
   [Q6] Are there any stockouts affecting our hero SKU?               [PASS]
   [Q7] Which keywords had the highest search volume?                 [PASS]
   --------------------------------------------------------------------------------
   EVALUATION SUMMARY: 7/7 PASSED (100.0%)
   ================================================================================
   ```

---

## 6. Scaling to Production: 40 Stores × 150 Keywords × 4 Runs/Day

### 1. Workload Sizing
- **Dimensions:** 40 dark stores × 150 keywords = **6,000 keyword-store combinations per run**.
- **Pages:** With pagination (1 to 3 pages per keyword), each run generates **~15,000 HTTP requests**.
- **Cadence:** 4 runs per day = **60,000 HTTP requests / day**.
- **Data Volume:** ~60,000 SERP pages / day × 8 products = **~480,000 product observation rows / day** (~15 million rows / month).

### 2. Execution Budget
- At QuickShelf's rate limit of 12 requests/second:
  $$\text{Run Time} = \frac{15,000 \text{ requests}}{12 \text{ req/s}} = 1,250 \text{ seconds} \approx 20.8 \text{ minutes}$$
- Since runs occur every 6 hours (360 minutes), a 21-minute crawl window easily fits with an 17x safety margin.
- If platforms enforce per-store or per-IP rate limits (e.g. Blinkit/Zepto), crawling 40 stores in parallel using 40 distinct egress proxies allows each dark store to be crawled independently at 2 req/s, completing an entire run in **under 4 minutes**.

### 3. Production Architecture Blueprint
```
[Distributed Cron / Airflow / Temporal]
                     │
                     ▼
             [Redis Task Queue]
         (Partitioned by Dark Store)
                     │
       ┌─────────────┼─────────────┐
       ▼             ▼             ▼
  [Worker 1]    [Worker 2]    [Worker N]  (Asynchronous httpx / curl_cffi)
  (Proxy IP A)  (Proxy IP B)  (Proxy IP N)
       │             │             │
       └─────────────┼─────────────┘
                     ▼
          [Kafka / Ingestion Stream]
                     │
       ┌─────────────┴─────────────┐
       ▼                           ▼
[PostgreSQL / TimescaleDB]   [ClickHouse]
 (State & Task Metadata)   (High-speed SERP & SoV OLAP)
                                   │
                                   ▼
                      [FastAPI / The Morning Page]
                     (Sub-50ms analytics queries)
```

### 4. Storage & Query Optimization
- **SQLite -> ClickHouse / TimescaleDB:** For 15 million rows/month, a columnar store like ClickHouse delivers sub-50ms aggregation queries across millions of rows for brand managers.
- **Pre-Aggregated Rollups:** Materialize hourly and daily rollups `(day, store_id, keyword, brand, owned_slots, rented_slots)` at ingestion time so "The Morning Page" dashboard renders instantly without on-the-fly full-table scans.

---

## 7. Where I Disagreed with the AI's Code

During the construction of this pipeline, standard LLM code generation proposed several architectural patterns and metric formulations that I rejected in favor of domain-correct solutions:

### 1. Unweighted Average Rank vs. Search-Volume Weighted Visibility
- **AI Proposal:** The AI initially calculated visibility by taking the simple arithmetic mean of Peakfuel's position across all keywords: `AVG(position)`.
- **My Disagreement:** In quick-commerce, average position is dangerously misleading. A brand holding #1 on `"matcha powder"` (2,400 monthly searches) but dropping to #8 on `"protein bar"` (92,000 monthly searches) would show an "average position" of 4.5, masking a massive revenue collapse.
- **My Decision:** Enforced search-volume weighted share of first-screen slots ($W_k \times \text{Slots}_k$). High-volume terms dominate the executive score, reflecting commercial reality.

### 2. Collapsing Owned and Rented Visibility into a Single Metric
- **AI Proposal:** The AI initially generated a single `visibility_pct = total_peakfuel_slots / total_slots`.
- **My Disagreement:** Lumping paid ads and organic rank together hides existential risk. A brand manager seeing 35% visibility might think their brand is thriving, unaware that 30% is rented ad spend that will evaporate the second ad budget runs out.
- **My Decision:** Enforced a strict architectural separation: Owned (Organic) Visibility vs. Rented (Sponsored) Visibility. Both are surfaced side-by-side in cards, charts, and API responses.

### 3. Naive `response.status_code == 200` Validation on Silent Empty 200s
- **AI Proposal:** The AI wrote `if resp.status_code == 200: return resp.json()["results"]`, treating any empty list as a valid zero-result search.
- **My Disagreement:** QuickShelf's synthetic platform (and real platforms like Zepto/Blinkit) occasionally suffers from soft 404s returning HTTP 200 with `{"results": []}`, but omitting the mandatory `"total"` key. Naively accepting this would have logged false zero-product observations.
- **My Decision:** Trapped `"total" not in data` explicitly, logging it as a server anomaly and issuing retries with exponential backoff. This caught and corrected 214 corrupted responses during the crawl.

### 4. Defaulting Missing Data to Zero
- **AI Proposal:** When calculating daily trends, the AI filled missing dates/stores with `0%` share using SQL `COALESCE(slots, 0)`.
- **My Disagreement:** The assessment domain guidelines explicitly state: *"Never show unmeasured data as zero."* Showing 0% implies that Peakfuel was completely delisted from the store, triggering false alarms for the operations team.
- **My Decision:** Created the Data Quality & Trust Engine (`checks.py`), auditing coverage % and displaying explicit partial/missing badges instead of fabricating zeros.

### 5. Over-engineering with Docker/PostgreSQL vs Pragmatic SQLite WAL
- **AI Proposal:** The AI suggested setting up a multi-container Docker Compose with PostgreSQL, Redis, and Celery for the take-home submission.
- **My Disagreement:** For a take-home assessment designed to run on a reviewer's laptop, requiring Docker and external database provisioning adds friction, setup failures, and port conflicts.
- **My Decision:** Implemented SQLite in WAL mode with busy timeout handling. SQLite with WAL mode supports concurrent async writes and instantaneous zero-setup local execution while easily handling the ~35,000 records of this 14-day crawl.
