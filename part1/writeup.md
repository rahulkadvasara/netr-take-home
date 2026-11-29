# Technical Report: Zepto Search Crawler (Part 1)

## 1. Internal Endpoint Discovery & Store Resolution
Zepto decommissioned its legacy standalone API distributions and routes client traffic through Amazon CloudFront and Kong Gateway to **`https://bff-gateway.zepto.com/`**. Location and catalog reads are strictly hyper-local, requiring coordinates to be mapped to a serving dark store (`store_id`):
- **Store Resolution Primitive:** Making a `HEAD` request to `https://www.zepto.com/` with a URL-encoded `user_position={"latitude":<lat>,"longitude":<lng>}` cookie causes the gateway to emit a `set-cookie: serviceability=<urlencoded JSON>` header. This directly resolves the servicing dark store's UUID (`storeId`), name, and ETA without transferring an HTML payload.
  - Confirmed Serving Stores:
    - **Koramangala 5th Block (560095):** `796c71f3-568e-4d6d-8767-87285ad4f23a` (`BLR-BTM Layout Network-3`)
    - **Whitefield ITPL (560066):** `1a2ba310-07de-4a70-946c-b54f2a487646` (`BLR-WHITEFIELD-ITPL`)
    - **Yelahanka New Town (560064):** `99949ff5-2335-4704-bbdf-b8f86a90c811` (`BLR-YELAHANKA-NEW-TOWN`, secondary `07a6d7c0-aea9-434c-846e-9308e495db6a`)
- **Search Execution:** Search queries are executed via `POST https://bff-gateway.zepto.com/user-search-service/api/v3/search` with JSON payload `{"query": "<keyword>", "pageNumber": 0, "mode": "AUTOSUGGEST", "userSessionId": ""}` accompanied by client platform headers (`platform: WEB`, `app_sub_platform: WEB`, `tenant: ZEPTO`, `app_version: 18.2.11`, `marketplace_type: SUPER_SAVER`), dynamic session tokens (`request-signature`, `x-csrf-secret`, `x-xsrf-token`, rotating `request_id` UUID4), and `store_id`/`store_ids`.

## 2. Data Verification & Price Normalization
- **Currency & Stock Normalization:** Zepto’s backend returns product prices as integers in **paise** (e.g., `3800` paise for ₹38.00). The parser automatically divides whole-number prices by 100 to yield clean INR decimal values. Availability is driven by the `outOfStock` boolean, normalized to binary `in_stock` values (`yes`/`no`).
- **Validation Pipeline:** Automated verification via `validate_csv.py` and `pytest` confirmed 100% matrix coverage across all 3 localities × 10 keywords (30 pairs), collecting 1,518 live products with price sanity bounds (₹15.00 to ₹1,188.00, average ₹167.46) and distinct dark store IDs.

## 3. Engineering Challenges & Mitigations
- **Bot Mitigation & AWS WAF:** CloudFront enforces AWS WAF challenges (HTTP 202) on cold sessions. We mitigated this by integrating `curl_cffi` for realistic Chrome-124 TLS/JA3/HTTP2 fingerprinting and supporting pluggable `ZEPTO_COOKIE` (holding the browser `aws-waf-token`) and CSRF tokens via `.env`.
- **Resilience & Resumability:** The crawler implements polite delays (0.8s + 0.4s jitter) to prevent gateway throttling, exponential backoff (2.0× factor) on HTTP 429/5xx, and atomic JSON checkpointing (`checkpoint.json`) allowing interrupted crawls to resume without duplicate requests.

## 4. Platform Limitations & Unobtainable Data
- **Capped Inventory Quantities:** Zepto's API caps `availableQuantity` and `maxAllowedQuantity` to customer purchase limits (typically 1–50 units) to conceal true warehouse stock levels. When missing or unexposed, `units_available` is kept empty (`None`) rather than fabricated.
- **Personalized vs Guest Pricing:** Public guest requests reflect standard list pricing; loyalty campaign pricing (Zepto Pass / individualized cart coupons) requires authenticated customer bearer tokens.
