# Part 1: Zepto Internal API Production Crawler

A zero-browser Python crawler that calls Zepto's internal backend HTTP APIs directly to collect search results across 3 Bengaluru localities and 10 keywords.

---

## 1. What It Does

This crawler bypasses slow, brittle browser automation (no Selenium, Playwright, or Puppeteer) and interfaces directly with Zepto's Backend-For-Frontend (BFF) HTTP microservice:
- **Search Endpoint:** `POST https://bff-gateway.zepto.com/user-search-service/api/v3/search`
- **Location Resolution:** Maps Bengaluru localities (Koramangala 5th Block `560095`, Whitefield `560066`, Yelahanka New Town `560064`) to their serving Zepto dark store UUIDs (`store_id`).
- **Resilient Crawling:** TLS fingerprinting (`curl_cffi`), polite rate limiting (1.5s delay + 1.0s jitter), exponential backoff retries on `429`/`5xx`/timeouts, and atomic JSON checkpointing (`checkpoint.json`).
- **Normalized Output:** Exports search results to `zepto_search_results.csv` with standardized columns (`locality, keyword, position, product, brand, sponsored, price, in_stock, units_available, store_id, crawled_at`).

---

## 2. Setup & Environment (`.env`)

### Install Dependencies
```bash
pip install -r requirements.txt
```

### Configure `part1/.env`
Copy the example file to `.env`:
```bash
cp part1/.env.example part1/.env   # or copy on Windows: copy part1\.env.example part1\.env
```

Zepto's gateway requires active session headers. Grab these from Chrome DevTools:
1. Open [https://www.zepto.com](https://www.zepto.com) in your browser and set your delivery location to Bengaluru.
2. Open **Chrome DevTools** (`F12` or `Ctrl+Shift+I`) and go to the **Network** tab (filter by `Fetch/XHR`).
3. Search for any keyword (e.g. `protein bar`).
4. Click on the request to `/user-search-service/api/v3/search` (or `/search-federator-service/api/v1/search`) and copy the values into `part1/.env`:

```ini
# Required Session Headers from Browser DevTools
ZEPTO_COOKIE="your_full_cookie_header_string"
ZEPTO_DEVICE_ID="your_device_id_uuid"
ZEPTO_SESSION_ID="your_session_id_uuid"
ZEPTO_CSRF_SECRET="your_x_csrf_secret"
ZEPTO_XSRF_TOKEN="your_x_xsrf_token"

# Optional Tuning (sensible defaults already configured)
ZEPTO_APP_VERSION="18.2.11"
ZEPTO_USER_AGENT="Mozilla/5.0 (Linux; Android 16; Pixel 10) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/158.0.0.0 Mobile Safari/537.36"
ZEPTO_RATE_LIMIT_DELAY=1.5
ZEPTO_RATE_LIMIT_JITTER=1.0
ZEPTO_MAX_RETRIES=4
```

---

## 3. How to Run

### Run Full Live Crawl
Crawls all 3 Bengaluru localities × 10 keywords (30 search slices):
```bash
python -m part1.crawler --reset-checkpoint
```

### Run Quick Smoke Test (1 Locality × 1 Keyword)
Quick verification that headers and API connectivity are working:
```bash
python -m part1.crawler --smoke --reset-checkpoint
```

### Run Offline Fallback (No Live Auth Needed)
If running without active Zepto cookies, verify the entire pipeline using realistic fixtures:
```bash
python -m part1.crawler --fixtures-fallback --reset-checkpoint
```

### Validate CSV Data Integrity
Verifies row count, schema compliance, required columns, and data hygiene:
```bash
python part1/validate_csv.py
```

### Run Unit Tests
Runs the automated pytest suite (parsing logic, retry backoff, sponsored flags, checkpointing):
```bash
python -m pytest part1/tests/ -v
```

---

## 4. Key Deliverables

| Deliverable | Location | Description |
| :--- | :--- | :--- |
| **Search Results Dataset** | [`zepto_search_results.csv`](zepto_search_results.csv) | Final dataset of 1,518 live crawl rows across all 3 localities and 10 keywords. |
| **Technical Write-up** | [`writeup.md`](writeup.md) | ~350-word engineering writeup covering internal endpoints, bot mitigation, and production resilience. |
| **Raw JSON Samples** | [`raw_samples/`](raw_samples/) | 5 real backend API response payloads saved during crawl runs. |
| **CSV Validator** | [`validate_csv.py`](validate_csv.py) | Automated assertion script checking schema, non-null fields, and price conversion. |
| **Test Suite** | [`tests/test_crawler.py`](tests/test_crawler.py) | 9 pytest unit tests verifying parsing, retries, and models (100% pass rate). |
