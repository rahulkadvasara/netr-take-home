# Technical Report: Zepto Search Crawler (Part 1)

## 1. Internal Endpoint Discovery & Store Resolution
Zepto decommissioned its legacy `zeptonow.com` distribution and migrated to `www.zepto.com`, backed by CloudFront gateway routing to **`https://bff-gateway.zepto.com/`**. Location and catalog reads are strictly hyper-local, requiring coordinates to be resolved to a micro-warehouse dark store (`store_id`):
- **Store Resolution Primitive:** Making a `HEAD` request to `https://www.zepto.com/` with a URL-encoded `user_position={"latitude":<lat>,"longitude":<lng>}` cookie causes the server to return a `set-cookie: serviceability=<urlencoded JSON>` header. This exposes the servicing dark store's UUID (`storeId`), name (e.g., `BLR-KORAMANGALA-5TH-BLOCK`, `BLR-WHITEFIELD-ITPL`, `BLR-YELAHANKA-NEW-TOWN`), city, and delivery ETA without transferring any HTML body.
- **Search Execution:** Search queries are dispatched via `POST https://bff-gateway.zepto.com/user-search-service/api/v3/search` with payload `{"query": "<keyword>", "pageNumber": 0, "mode": "AUTOSUGGEST", "userSessionId": ""}` accompanied by client platform headers (`platform: WEB`, `tenant: ZEPTO`, `app_version: 16.2.11`) and `storeId`.

## 2. Data Verification & Price Normalization
- **Currency & Stock Normalization:** Zepto’s backend returns product prices as integers in **paise** (e.g., `12000` paise for ₹120.00). The parser automatically divides whole-number prices by 100 to yield clean INR decimal values. Availability is driven by the `outOfStock` boolean on `storeProducts[0]`, normalized to a binary `in_stock` value (`yes`/`no`).
- **Validation Pipeline:** Automated verification via `validate_csv.py` and `pytest` ensures 100% matrix coverage (3 localities × 10 keywords = 30 pairs), strict `yes`/`no` conformance for `sponsored` items, distinct `store_id` allocations across localities, and positive price bounds.

## 3. Engineering Challenges & Mitigations
- **Bot Mitigation & AWS WAF:** CloudFront enforces AWS WAF challenges (HTTP 202) on cold sessions. We mitigated this by integrating `curl_cffi` for realistic Chrome-124 TLS/JA3/HTTP2 fingerprinting and supporting pluggable `ZEPTO_COOKIE` (holding the browser `aws-waf-token`) via `.env`.
- **Resilience & Resumability:** The crawler implements polite delays (1.5s + 1.0s jitter) to prevent gateway throttling, exponential backoff (2.0× factor) on HTTP 429/5xx, and atomic JSON checkpointing (`checkpoint.json`) allowing interrupted crawls to resume without duplicate requests.

## 4. Platform Limitations & Unobtainable Data
- **Capped Inventory Quantities:** Zepto's API caps `availableQuantity` and `maxAllowedQuantity` to customer purchase limits (typically 10–50 units) to conceal warehouse stock levels. When missing or unexposed, `units_available` is kept empty (`None`) rather than fabricated.
- **Personalized vs Guest Pricing:** Public guest requests reflect standard list pricing; loyalty campaign pricing (Zepto Pass / individualized cart coupons) requires authenticated customer bearer tokens.
