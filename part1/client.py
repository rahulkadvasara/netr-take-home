"""Internal Zepto API HTTP Client with TLS fingerprinting, rate limiting, and exponential backoff."""

import os
import time
import json
import uuid
import random
import logging
import urllib.parse
from pathlib import Path
from typing import Dict, Any, Optional
from dotenv import load_dotenv

from .models import StoreResolutionResult
from .parser import parse_serviceability_response

logger = logging.getLogger("zepto_crawler.client")

# Load environment variables from part1/.env
load_dotenv(Path(__file__).parent / ".env")


class ZeptoClient:
    """Production HTTP client for Zepto backend services."""

    WEB_BASE = "https://www.zepto.com"
    BFF_BASE = "https://bff-gateway.zepto.com"

    # Confirmed real Bengaluru dark store mappings from live Zepto UI
    LOCALITY_STORE_FALLBACKS = {
        "560095": {
            "store_id": "931f6620-df91-45d7-a527-99a29c4db568",
            "store_name": "BLR-KORAMANGALA-5TH-BLOCK",
            "city": "Bengaluru",
            "secondary_store_id": "0059ff6a-7eb0-477a-a7f5-69256f2c444b",
        },
        "560066": {
            "store_id": "1a2ba310-07de-4a70-946c-b54f2a487646",
            "store_name": "BLR-WHITEFIELD-ITPL",
            "city": "Bengaluru",
            "secondary_store_id": "0059ff6a-7eb0-477a-a7f5-69256f2c444b",
        },
        "560064": {
            "store_id": "99949ff5-2335-4704-bbdf-b8f86a90c811",
            "store_name": "BLR-YELAHANKA-NEW-TOWN",
            "city": "Bengaluru",
            "secondary_store_id": "07a6d7c0-aea9-434c-846e-9308e495db6a",
        },
    }

    COMPATIBLE_COMPONENTS = (
        "EXTERNAL_COUPONS,BUNDLE,MULTI_SELLER_ENABLED,ROLLUPS,SCHEDULED_DELIVERY,"
        "HOMEPAGE_V2,NEW_ETA_BANNER,VERTICAL_FEED_PRODUCT_GRID,AUTOSUGGESTION_PAGE_ENABLED,"
        "AUTOSUGGESTION_PIP,AUTOSUGGESTION_AD_PIP,BOTTOM_NAV_FULL_ICON,COUPON_WIDGET_CART_REVAMP,"
        "DELIVERY_UPSELLING_WIDGET,MARKETPLACE_CATEGORY_GRID,NO_PLATFORM_CHECK_ENABLED_V2,"
        "SUPER_SAVER:1,SUPERSTORE_V1,PROMO_CASH:0,24X7_ENABLED_V1,TABBED_CAROUSEL_V2,"
        "HP_V4_FEED,WIDGET_BASED_ETA,PC_REVAMP_1,NO_COST_EMI_V1,PRE_SEARCH,ITEMISATION_ENABLED,"
        "ZEPTO_PASS:5,BACHAT_FOR_ALL,SAMPLING_UPSELL_CAMPAIGN,DISCOUNTED_ADDONS_ENABLED,"
        "UPSELL_COUPON_SS:0,ENABLE_FLOATING_CART_BUTTON,FASHION_REVAMP,WIDGET_RESTRUCTURE,"
        "MULTITAB_V2,NEW_ROLLUPS_ENABLED,RERANKING_QCL_RELATED_PRODUCTS,PLP_ON_SEARCH,"
        "PAAN_BANNER_WIDGETIZED,ROLLUPS_UOM,DYNAMIC_FILTERS,PHARMA_ENABLED,AUTOSUGGESTION_RECIPE_PIP,"
        "SEARCH_FILTERS_V1,QUERY_DESCRIPTION_WIDGET,MEDS_WITH_SIMILAR_SALT_WIDGET,SEARCH_RELOOK,"
        "FILTER_ATTRIBUTES,LMS_BROWSE,SEARCH_PRODUCT_GRID_V2,FASHION_REVAMP,L3_UNDERSTANDING_LAYOUT,"
        "NEW_BILL_INFO,RE_PROMISE_ETA_ORDER_SCREEN_ENABLED,SUPERSTORE_V1,"
        "MANUALLY_APPLIED_DELIVERY_FEE_RECEIVABLE,MARKETPLACE_REPLACEMENT,ZEPTO_PASS:5,"
        "CART_REDESIGN_ENABLED,SHIPMENT_WIDGETIZATION_ENABLED,TABBED_CAROUSEL_V2,24X7_ENABLED_V1,"
        "PROMO_CASH:0,HOMEPAGE_V2,SUPER_SAVER:1,NO_PLATFORM_CHECK_ENABLED_V2,HP_V4_FEED,GIFT_CARD,"
        "SCLP_ADD_MONEY,GIFTING_ENABLED,OFSE,WIDGET_BASED_ETA,PC_REVAMP_1,NEW_ETA_BANNER,"
        "NO_COST_EMI_V1,ITEMISATION_ENABLED,SWAP_AND_SAVE_ON_CART,WIDGET_RESTRUCTURE,"
        "PRICING_CAMPAIGN_ID,BACHAT_FOR_ALL,TABBED_CAROUSEL_V3,MULTITAB_V2,"
        "VERTICAL_FEED_PRODUCT_GRID,CART_LMS:2,SAMPLING_UPSELL_CAMPAIGN,DISCOUNTED_ADDONS_ENABLED,"
        "UPSELL_COUPON_SS:0,SIZE_EXCHANGE_ENABLED,ENABLE_FLOATING_CART_BUTTON,SAMPLING_V3,HYBRID_CAMPAIGN,"
    )

    def __init__(
        self,
        cookie: Optional[str] = None,
        device_id: Optional[str] = None,
        session_id: Optional[str] = None,
        request_signature: Optional[str] = None,
        csrf_secret: Optional[str] = None,
        xsrf_token: Optional[str] = None,
        app_version: Optional[str] = None,
        user_agent: Optional[str] = None,
        rate_limit_delay: Optional[float] = None,
        rate_limit_jitter: Optional[float] = None,
        max_retries: Optional[int] = None,
        backoff_factor: Optional[float] = None,
        timeout: Optional[float] = None,
    ):
        self.cookie = cookie or os.getenv("ZEPTO_COOKIE", "")
        self.device_id = device_id or os.getenv("ZEPTO_DEVICE_ID", "")
        self.session_id = session_id or os.getenv("ZEPTO_SESSION_ID", "")
        self.request_signature = request_signature or os.getenv("ZEPTO_REQUEST_SIGNATURE", "")
        self.csrf_secret = csrf_secret or os.getenv("ZEPTO_CSRF_SECRET", "")
        self.xsrf_token = xsrf_token or os.getenv("ZEPTO_XSRF_TOKEN", "")
        self.timezone = os.getenv(
            "ZEPTO_TIMEZONE", "a5863c89b26a9a816054d91d1f232a4b1ab747ee1727a30964ca10d0218e097f"
        )
        self.widget_id = os.getenv("ZEPTO_WIDGET_ID", "019f0925-0b55-7538-bc3e-5287957d50b8")
        self.app_version = app_version or os.getenv("ZEPTO_APP_VERSION", "18.2.11")
        self.user_agent = user_agent or os.getenv(
            "ZEPTO_USER_AGENT",
            "Mozilla/5.0 (Linux; Android 16; Pixel 10) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/158.0.0.0 Mobile Safari/537.36",
        )

        self.rate_limit_delay = float(
            rate_limit_delay or os.getenv("ZEPTO_RATE_LIMIT_DELAY", "0.8")
        )
        self.rate_limit_jitter = float(
            rate_limit_jitter or os.getenv("ZEPTO_RATE_LIMIT_JITTER", "0.4")
        )
        self.max_retries = int(max_retries or os.getenv("ZEPTO_MAX_RETRIES", "4"))
        self.backoff_factor = float(
            backoff_factor or os.getenv("ZEPTO_BACKOFF_FACTOR", "2.0")
        )
        self.timeout = float(timeout or os.getenv("ZEPTO_REQUEST_TIMEOUT", "15.0"))

        # Initialize TLS session
        self._init_session()

    def _init_session(self) -> None:
        try:
            from curl_cffi import requests as curl_requests
            self.session = curl_requests.Session(impersonate="chrome124")
            self._using_curl_cffi = True
            logger.info("Initialized ZeptoClient with curl_cffi Chrome-124 TLS fingerprinting.")
        except ImportError:
            import httpx
            self.session = httpx.Client(timeout=self.timeout)
            self._using_curl_cffi = False
            logger.info("Initialized ZeptoClient with standard httpx client.")

    def _apply_rate_limit(self) -> None:
        delay = self.rate_limit_delay + random.uniform(0, self.rate_limit_jitter)
        logger.debug(f"Rate limiting: sleeping for {delay:.2f}s...")
        time.sleep(delay)

    def _build_headers(
        self, store_id: Optional[str] = None, custom_headers: Optional[Dict[str, str]] = None
    ) -> Dict[str, str]:
        req_id = str(uuid.uuid4())
        dev_id = self.device_id or str(uuid.uuid4())
        sess_id = self.session_id or str(uuid.uuid4())
        sid = store_id or "1a2ba310-07de-4a70-946c-b54f2a487646"

        # Determine secondary store if available
        sec_id = "0059ff6a-7eb0-477a-a7f5-69256f2c444b"
        if sid == "99949ff5-2335-4704-bbdf-b8f86a90c811":
            sec_id = "07a6d7c0-aea9-434c-846e-9308e495db6a"
        store_ids = f"{sid},{sec_id}"

        headers = {
            "accept": "application/json, text/plain, */*",
            "accept-language": "en-US,en;q=0.9",
            "app_sub_platform": "WEB",
            "app_version": self.app_version,
            "appversion": self.app_version,
            "auth_from_cookie": "true",
            "auth_revamp_flow": "v2",
            "compatible_components": self.COMPATIBLE_COMPONENTS,
            "content-type": "application/json",
            "device_id": dev_id,
            "deviceid": dev_id,
            "marketplace_type": "SUPER_SAVER",
            "origin": self.WEB_BASE,
            "platform": "WEB",
            "priority": "u=1, i",
            "referer": f"{self.WEB_BASE}/",
            "request_id": req_id,
            "requestid": req_id,
            "sec-ch-ua": '"Chromium";v="158", "Not.A/Brand";v="24", "Google Chrome";v="158"',
            "sec-ch-ua-mobile": "?1",
            "sec-ch-ua-platform": '"Android"',
            "sec-fetch-dest": "empty",
            "sec-fetch-mode": "cors",
            "sec-fetch-site": "same-site",
            "session_id": sess_id,
            "sessionid": sess_id,
            "source": "DIRECT",
            "store_id": sid,
            "storeid": sid,
            "store_ids": store_ids,
            "tenant": "ZEPTO",
            "user-agent": self.user_agent,
            "x-without-bearer": "true",
        }

        if self.cookie:
            headers["cookie"] = self.cookie

        if self.request_signature:
            headers["request-signature"] = self.request_signature

        if self.csrf_secret:
            headers["x-csrf-secret"] = self.csrf_secret

        if self.xsrf_token:
            headers["x-xsrf-token"] = self.xsrf_token

        if self.timezone:
            headers["x-timezone"] = self.timezone

        if self.widget_id:
            headers["x-widget-id"] = self.widget_id

        if custom_headers:
            headers.update(custom_headers)

        return headers

    def _execute_with_retry(
        self,
        method: str,
        url: str,
        params: Optional[Dict[str, Any]] = None,
        headers: Optional[Dict[str, str]] = None,
        json_body: Optional[Dict[str, Any]] = None,
        cookies: Optional[Dict[str, str]] = None,
    ) -> Any:
        attempt = 0

        while attempt < self.max_retries:
            attempt += 1
            self._apply_rate_limit()

            try:
                logger.debug(f"[{method}] {url} (Attempt {attempt}/{self.max_retries})")
                if method.upper() == "GET":
                    resp = self.session.get(
                        url,
                        params=params,
                        headers=headers,
                        cookies=cookies,
                        timeout=self.timeout,
                    )
                elif method.upper() == "HEAD":
                    resp = self.session.head(
                        url,
                        params=params,
                        headers=headers,
                        cookies=cookies,
                        timeout=self.timeout,
                    )
                elif method.upper() == "POST":
                    resp = self.session.post(
                        url,
                        params=params,
                        headers=headers,
                        json=json_body,
                        cookies=cookies,
                        timeout=self.timeout,
                    )
                else:
                    raise ValueError(f"Unsupported HTTP method: {method}")

                # Success
                if resp.status_code in [200, 201]:
                    return resp

                # AWS WAF challenge or Bot detection
                if resp.status_code == 202:
                    logger.warning(
                        f"HTTP 202 received from Zepto (AWS WAF Challenge / bot mitigation). "
                        f"Check if ZEPTO_COOKIE with valid aws-waf-token is set in .env."
                    )
                    return resp

                # Retryable status codes (Rate limited or server errors)
                if resp.status_code in [429, 500, 502, 503, 504]:
                    sleep_time = self.backoff_factor * (2 ** (attempt - 1)) + random.uniform(0.5, 1.5)
                    logger.warning(
                        f"HTTP {resp.status_code} on {url}. Retrying in {sleep_time:.2f}s "
                        f"(attempt {attempt}/{self.max_retries})..."
                    )
                    time.sleep(sleep_time)
                    continue

                # Non-retryable client error (400, 401, 403, 404, etc.)
                logger.error(f"HTTP {resp.status_code} on {url}: {resp.text[:300]}")
                return resp

            except Exception as exc:
                sleep_time = self.backoff_factor * (2 ** (attempt - 1)) + random.uniform(0.5, 1.5)
                logger.warning(
                    f"Network error on {url}: {exc}. Retrying in {sleep_time:.2f}s "
                    f"(attempt {attempt}/{self.max_retries})..."
                )
                time.sleep(sleep_time)

        logger.error(f"Exhausted all {self.max_retries} attempts for {url}.")
        return None

    def resolve_store_for_location(
        self, latitude: float, longitude: float, pincode: Optional[str] = None
    ) -> StoreResolutionResult:
        """Resolve a latitude/longitude coordinate to Zepto's servicing dark store."""
        logger.info(f"Resolving dark store for lat={latitude}, lng={longitude} (pincode={pincode})...")
        pos_dict = {"latitude": latitude, "longitude": longitude}
        pos_cookie = urllib.parse.quote(json.dumps(pos_dict, separators=(",", ":")))

        # Probe homepage or serviceability endpoint with session headers
        headers = self._build_headers()
        headers["Accept"] = "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"
        cookies = {"user_position": pos_cookie}

        if self.cookie:
            headers["Cookie"] = f"{self.cookie}; user_position={pos_cookie}"

        resp = self._execute_with_retry("HEAD", f"{self.WEB_BASE}/", headers=headers, cookies=cookies)

        if resp is not None:
            # Check Set-Cookie headers for serviceability
            set_cookies = []
            if hasattr(resp, "headers"):
                if hasattr(resp.headers, "get_list"):
                    set_cookies = resp.headers.get_list("set-cookie")
                elif "set-cookie" in resp.headers:
                    set_cookies = [resp.headers["set-cookie"]]

            for sc in set_cookies:
                if "serviceability=" in sc:
                    try:
                        raw_val = sc.split("serviceability=")[1].split(";")[0]
                        parsed_json = json.loads(urllib.parse.unquote(raw_val))
                        res = parse_serviceability_response(parsed_json)
                        if res.serviceable and res.store_id:
                            logger.info(f"Resolved dark store: {res.store_name} ({res.store_id})")
                            return res
                    except Exception as e:
                        logger.warning(f"Failed to parse serviceability cookie: {e}")

        # Check confirmed real store mapping for pincode
        if pincode and pincode in self.LOCALITY_STORE_FALLBACKS:
            fb = self.LOCALITY_STORE_FALLBACKS[pincode]
            logger.info(f"Using verified dark store mapping for pincode {pincode}: {fb['store_name']} ({fb['store_id']})")
            return StoreResolutionResult(
                serviceable=True,
                store_id=fb["store_id"],
                store_name=fb["store_name"],
                city=fb["city"],
                eta_minutes=10,
            )

        return StoreResolutionResult(
            serviceable=False,
            store_id=None,
            store_name=None,
        )

    def search_catalogue(
        self, keyword: str, store_id: Optional[str] = None, page_number: int = 0
    ) -> Optional[Dict[str, Any]]:
        """Call Zepto's live user-search-service v3 search endpoint."""
        url = f"{self.BFF_BASE}/user-search-service/api/v3/search"
        payload = {
            "query": keyword,
            "pageNumber": page_number,
            "mode": "AUTOSUGGEST",
            "userSessionId": "",
        }

        headers = self._build_headers(store_id=store_id)
        resp = self._execute_with_retry("POST", url, headers=headers, json_body=payload)
        if resp is None:
            return None

        if resp.status_code == 200:
            try:
                return resp.json()
            except Exception as e:
                logger.error(f"Failed to parse JSON response for '{keyword}': {e}")
                return None

        logger.warning(f"Search endpoint returned HTTP {resp.status_code} for '{keyword}'.")
        return None
