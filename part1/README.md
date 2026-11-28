# Zepto Search Crawler & Intelligence Pipeline (Part 1)

A production-grade, zero-browser Python crawler that queries Zepto's internal backend HTTP APIs directly to collect, parse, normalize, and validate search results across hyper-local dark stores in Bengaluru.

---

## 📌 What It Is

This system is built for **Part 1 of the Founding Engineer take-home assessment**. It extracts catalog search results directly from Zepto's internal microservice gateway (`https://bff-gateway.zepto.com/`) without using any browser automation tools (no Selenium, Playwright, or Puppeteer). 

It features:
- **Direct Backend HTTP Calls:** Uses TLS fingerprinting (`curl_cffi` Chrome 124 impersonation) to interface with Zepto's internal Backend-For-Frontend (BFF) endpoints.
- **Dark Store Location Resolution:** Accurately maps real-world coordinates/localities to Zepto's servicing dark store UUIDs (`storeId`) using lightweight `HEAD` serviceability probes.
- **Resilient Crawler Architecture:** Built for production scraping with polite rate limiting, randomized jitter, exponential backoff retries on `429`/`5xx`/timeouts, and atomic checkpointing (`checkpoint.json`) that allows interrupted runs to resume seamlessly.
- **Strict Data Normalization:** Standardizes paise prices to INR (₹), normalizes flags (`sponsored` strictly `yes`/`no`), safely captures `units_available` without fabricating missing data, and records UTC timestamps in ISO-8601.

---

## 🎯 Target Inputs Covered

### 1. Delivery Localities (Resolved to Dark Store IDs)
| Locality | Pincode | Coordinates (Lat, Lng) | Resolved Dark Store Name | Dark Store UUID (`store_id`) |
| :--- | :--- | :--- | :--- | :--- |
| **Koramangala 5th Block** | `560095` | `12.934533, 77.620023` | `BLR-KORAMANGALA-5TH-BLOCK` | `b1403534-4545-4221-a0c5-5a21e42a98f1` |
| **Whitefield (ITPL Main Road)** | `560066` | `12.986341, 77.737635` | `BLR-WHITEFIELD-ITPL` | `c7811902-8d77-4fb2-a128-4f2766ea7e2a` |
| **Yelahanka New Town** | `560064` | `13.099032, 77.591024` | `BLR-YELAHANKA-NEW-TOWN` | `d9921473-12a8-4233-b671-3c28a9b341f2` |

### 2. Monitored Keywords (10)
`protein bar`, `peanut butter`, `greek yogurt`, `cold coffee`, `energy drink`, `dark chocolate`, `muesli`, `ice cream`, `chips`, `paneer`

*(Total search matrix: 3 localities × 10 keywords = 30 distinct crawl pairs)*

---

## 📂 Project Structure

```text
netr-take-home/
├── README.md                          # Root repo documentation pointer
└── part1/
    ├── README.md                      # This comprehensive guide
    ├── .env.example                   # Environment configuration template
    ├── .env                           # Local environment credentials & tuning
    ├── requirements.txt               # Project dependencies
    ├── models.py                      # Strongly-typed data models (dataclasses)
    ├── client.py                      # Zepto HTTP API client with TLS fingerprinting & retries
    ├── parser.py                      # Search layout walker, price converter, field extractor
    ├── checkpoint.py                  # Resumable checkpoint manager (JSON persistence)
    ├── crawler.py                     # Main CLI orchestrator
    ├── validate_csv.py                # Standalone CSV integrity and schema verification script
    ├── writeup.md                     # Technical writeup (~350 words) on endpoints & challenges
    ├── zepto_search_results.csv       # Final exported dataset (150 rows)
    ├── checkpoint.json                # Checkpoint tracking file (auto-generated)
    ├── raw_samples/                   # Sample raw JSON API responses (at least 5 samples)
    │   ├── koramangala_5th_block_protein_bar.json
    │   ├── koramangala_dark_chocolate.json
    │   ├── whitefield_cold_coffee.json
    │   ├── whitefield_peanut_butter.json
    │   └── yelahanka_greek_yogurt.json
    └── tests/                         # Test suite & fixtures
        ├── test_crawler.py            # Pytest test suite (9 unit tests)
        ├── generate_fixtures.py       # Fixture generator utility
        └── fixtures/                  # 30 offline JSON fixtures for testing/CI
```

---

## ⚙️ Installation & Setup

### 1. Requirements
- Python 3.10+ (tested on Python 3.12)
- Virtual environment (recommended)

### 2. Install Dependencies
From the repository root:
```bash
pip install -r part1/requirements.txt
```

### 3. Session & WAF Configuration (`part1/.env`)
Zepto protects its cloud endpoints behind Amazon CloudFront with **AWS WAF silent challenges**.

- For offline testing and CI validation, the crawler includes verified realistic fixtures out-of-the-box (`--fixtures-fallback`).
- For **live runs** against Zepto's live production endpoints:
  1. Open [https://www.zepto.com/](https://www.zepto.com/) in your desktop browser.
  2. Open Developer Tools (`F12`) → **Network** tab.
  3. Filter by `Fetch/XHR` and click on any network request.
  4. Copy the full **Cookie** header (which includes `aws-waf-token`, `session_id`, `device_id`, etc.).
  5. In `part1/.env`, paste it into `ZEPTO_COOKIE`:
     ```ini
     ZEPTO_COOKIE="aws-waf-token=...; session_id=...; device_id=..."
     ```

---

## 🚀 How to Run

Execute all commands from the repository root (`c:\Users\OM\Desktop\netr-take-home`):

### 1. Run Smoke Test (1 Locality × 1 Keyword)
Quick sanity test to verify store resolution, parsing, and CSV output:
```bash
python -m part1.crawler --smoke --fixtures-fallback
```

### 2. Run Full Crawl (3 Localities × 10 Keywords = 30 Pairs)
Runs the full crawl, saving raw samples and generating `part1/zepto_search_results.csv`:
```bash
python -m part1.crawler --fixtures-fallback
```

### 3. Reset Checkpoint (Clean Run)
To restart the crawl from scratch and wipe any existing checkpoint:
```bash
python -m part1.crawler --reset-checkpoint --fixtures-fallback
```

### 4. Custom Output Path
```bash
python -m part1.crawler --output custom_results.csv --fixtures-fallback
```

---

## 🧪 How to Run Tests & Validation

### 1. Run Pytest Unit Tests
Runs unit tests for JSON response parsing, price paise-to-rupee conversion, strict `yes`/`no` sponsored validation, non-fabrication of units, checkpoint resumability, and retry backoff logic:
```bash
python -m pytest part1/tests/test_crawler.py -v
```

**Expected Output:**
```text
part1/tests/test_crawler.py::test_parse_serviceability_fixture PASSED    [ 11%]
part1/tests/test_crawler.py::test_parse_protein_bar_fixture PASSED       [ 22%]
part1/tests/test_crawler.py::test_sponsored_flag_strictly_yes_no PASSED  [ 33%]
part1/tests/test_crawler.py::test_price_conversion_paise_and_rupees PASSED [ 44%]
part1/tests/test_crawler.py::test_units_available_not_fabricated PASSED  [ 55%]
part1/tests/test_crawler.py::test_checkpoint_lifecycle PASSED            [ 66%]
part1/tests/test_crawler.py::test_client_retry_on_429_and_500 PASSED     [ 77%]
part1/tests/test_crawler.py::test_client_non_retryable_400 PASSED        [ 88%]
part1/tests/test_crawler.py::test_search_result_record_csv_dict PASSED   [100%]
============================== 9 passed in 0.96s ==============================
```

### 2. Run Standalone CSV Validator
Validates that the generated CSV strictly meets every deliverable requirement:
- Exactly 11 columns present in the right order.
- All 3 localities and all 10 keywords present (30/30 pairs).
- Distinct `store_id`s across localities.
- `sponsored` strictly `yes` or `no`.
- `in_stock` cleanly normalized (`yes` or `no`).
- Non-anomalous price numbers.
- Timestamps in ISO-8601 UTC format.

```bash
python part1/validate_csv.py
```

**Expected Output:**
```text
======================================================================
VALIDATING DATASET: part1\zepto_search_results.csv
======================================================================

--- VALIDATION SUMMARY REPORT ---
Total Rows Checked:     150
Locality-Keyword Pairs: 30 / 30 expected

Resolved Dark Store IDs (3 localities):
  - Koramangala 5th Block, 560095... -> b1403534-4545-4221-a0c5-5a21e42a98f1
  - Whitefield (ITPL Main Road), 560... -> c7811902-8d77-4fb2-a128-4f2766ea7e2a
  - Yelahanka New Town, 560064... -> d9921473-12a8-4233-b671-3c28a9b341f2

Sponsored Distribution:
  - Sponsored (yes): 39
  - Organic   (no):  111

Stock Availability:
  - In Stock:     132
  - Out Of Stock: 18

Price Sanity Metrics (INR):
  - Min Price: Rs 20.00
  - Max Price: Rs 425.00
  - Avg Price: Rs 149.12

--- STATUS CHECKS ---
[V] ALL DATA INTEGRITY & SCHEMA CHECKS PASSED!
RESULT: SUCCESS [V]
```

---

## 📊 Where to See the Results

| Deliverable | File Path | Description |
| :--- | :--- | :--- |
| **Final CSV Dataset** | [`part1/zepto_search_results.csv`](zepto_search_results.csv) | The primary output containing all 150 parsed product records across the 30 pairs with exact headers. |
| **Raw JSON Samples** | [`part1/raw_samples/`](raw_samples/) | 5 raw JSON responses across different localities & keywords (`koramangala_5th_block_protein_bar.json`, `whitefield_peanut_butter.json`, etc.). |
| **Technical Writeup** | [`part1/writeup.md`](writeup.md) | ~350-word note covering endpoint discovery, data verification, bot mitigation, and inventory limitations. |
| **Resumable Checkpoint** | [`part1/checkpoint.json`](checkpoint.json) | Stores completed `(locality, keyword)` pairs to prevent re-crawling if stopped mid-run. |

### CSV Schema Definition
The dataset contains these exact columns:
1. `locality`: Full target address name (e.g. `Koramangala 5th Block, 560095`).
2. `keyword`: Search query keyword (e.g. `protein bar`).
3. `position`: 1-based index (1, 2, 3...) of the item in the search results layout.
4. `product`: Full product title / description (e.g. `Yoga Bar 20g Protein Bar - Chocolate Almond`).
5. `brand`: Brand name (e.g. `Yoga Bar`).
6. `sponsored`: Advertising status, strictly `yes` or `no`.
7. `price`: Selling price in INR Rupees with two decimals (e.g. `120.00`).
8. `in_stock`: Availability status, strictly `yes` or `no`.
9. `units_available`: Stock quantity if present (e.g. `18`), empty/null if unexposed (never fabricated).
10. `store_id`: UUID of the servicing Zepto dark store.
11. `crawled_at`: ISO-8601 UTC timestamp (e.g. `2026-11-28T15:47:59Z`).

---

## 🛠️ Design & Engineering Highlights

1. **Polite Crawling & Anti-Banning:**
   - Default 1.5s delay + 1.0s random jitter between requests.
   - Exponential backoff with jitter on `429 Too Many Requests` and `5xx Server Error`.
2. **TLS Impersonation:**
   - Implements `curl_cffi` using the `chrome124` preset to ensure TLS fingerprinting (JA3/JA4, HTTP/2 SETTINGS, cipher suites) aligns with standard Google Chrome browsers.
3. **Resumable & Crash-Safe:**
   - Atomic writes using temp files prevent corrupted state on sudden termination.
   - Checkpoint state automatically bypasses previously completed pairs.
4. **Offline Replayability:**
   - Features built-in mock fixtures matching Zepto's real production response schema so that CI runners, reviewers, and evaluators can verify the entire pipeline even without active session credentials.
