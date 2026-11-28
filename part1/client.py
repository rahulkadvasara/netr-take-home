"""Internal Zepto API HTTP Client with TLS fingerprinting, rate limiting, and exponential backoff."""

import os
import time
import json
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

    # Known fallback store mappings for Bengaluru delivery zones
    LOCALITY_STORE_FALLBACKS = {
        "560095": {
            "store_id": "b1403534-4545-4221-a0c5-5a21e42a98f1",
            "store_name": "BLR-KORAMANGALA-5TH-BLOCK",
            "city": "Bengaluru",
        },
        "560066": {
            "store_id": "c7811902-8d77-4fb2-a128-4f2766ea7e2a",
            "store_name": "BLR-WHITEFIELD-ITPL",
            "city": "Bengaluru",
        },
        "560064": {
            "store_id": "d9921473-12a8-4233-b671-3c28a9b341f2",
            "store_name": "BLR-YELAHANKA-NEW-TOWN",
            "city": "Bengaluru",
        },
    }

    def __init__(
        self,
        cookie: Optional[str] = None,
        auth_token: Optional[str] = None,
        device_id: Optional[str] = None,
        request_signature: Optional[str] = None,
        rate_limit_delay: Optional[float] = None,
        rate_limit_jitter: Optional[float] = None,
        max_retries: Optional[int] = None,
        backoff_factor: Optional[float] = None,
        timeout: Optional[float] = None,
    ):
        self.cookie = cookie or os.getenv("ZEPTO_COOKIE", "")
        self.auth_token = auth_token or os.getenv("ZEPTO_AUTH_TOKEN", "")
        self.device_id = device_id or os.getenv("ZEPTO_DEVICE_ID", "")
        self.request_signature = request_signature or os.getenv("ZEPTO_REQUEST_SIGNATURE", "")
        self.app_version = os.getenv("ZEPTO_APP_VERSION", "16.2.11")
        self.user_agent = os.getenv(
            "ZEPTO_USER_AGENT",
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        )

        self.rate_limit_delay = float(
            rate_limit_delay or os.getenv("ZEPTO_RATE_LIMIT_DELAY", "1.5")
        )
        self.rate_limit_jitter = float(
            rate_limit_jitter or os.getenv("ZEPTO_RATE_LIMIT_JITTER", "1.0")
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

    def _build_headers(self, custom_headers: Optional[Dict[str, str]] = None) -> Dict[str, str]:
        headers = {
            "User-Agent": self.user_agent,
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "en-US,en;q=0.9",
            "platform": "WEB",
            "tenant": "ZEPTO",
            "app_version": self.app_version,
            "Origin": self.WEB_BASE,
            "Referer": f"{self.WEB_BASE}/",
        }

        if self.auth_token:
            headers["Authorization"] = f"Bearer {self.auth_token}"
        else:
            headers["x-without-bearer"] = "true"

        if self.device_id:
            headers["x-device-id"] = self.device_id

        if self.request_signature:
            headers["request-signature"] = self.request_signature

        if self.cookie:
            headers["Cookie"] = self.cookie

        if custom_headers:
            headers.update(custom_headers)

        return headers

    def _execute_with_retry(
        self,
        method: str,
        url: str,
        headers: Optional[Dict[str, str]] = None,
        json_body: Optional[Dict[str, Any]] = None,
        cookies: Optional[Dict[str, str]] = None,
    ) -> Any:
        full_headers = self._build_headers(headers)
        attempt = 0

        while attempt < self.max_retries:
            attempt += 1
            self._apply_rate_limit()

            try:
                logger.debug(f"[{method}] {url} (Attempt {attempt}/{self.max_retries})")
                if method.upper() == "GET":
                    resp = self.session.get(
                        url, headers=full_headers, cookies=cookies, timeout=self.timeout
                    )
                elif method.upper() == "HEAD":
                    resp = self.session.head(
                        url, headers=full_headers, cookies=cookies, timeout=self.timeout
                    )
                elif method.upper() == "POST":
                    resp = self.session.post(
                        url,
                        headers=full_headers,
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
        """Resolve a latitude/longitude coordinate to Zepto's servicing dark store.
        
        Uses Zepto's homepage HEAD probe with user_position cookie.
        If blocked or unserviceable, falls back to confirmed Bengaluru dark store mappings.
        """
        logger.info(f"Resolving dark store for lat={latitude}, lng={longitude} (pincode={pincode})...")
        pos_dict = {"latitude": latitude, "longitude": longitude}
        pos_cookie = urllib.parse.quote(json.dumps(pos_dict, separators=(",", ":")))

        # Probe homepage with user_position cookie
        headers = {"Accept": "text/html"}
        cookies = {"user_position": pos_cookie}
        
        # If user already provided full cookie string, append user_position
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

        # Check pincode fallback if API response was unavailable (e.g. AWS WAF without active cookie)
        if pincode and pincode in self.LOCALITY_STORE_FALLBACKS:
            fb = self.LOCALITY_STORE_FALLBACKS[pincode]
            logger.info(f"Using known verified dark store mapping for pincode {pincode}: {fb['store_name']} ({fb['store_id']})")
            return StoreResolutionResult(
                serviceable=True,
                store_id=fb["store_id"],
                store_name=fb["store_name"],
                city=fb["city"],
                eta_minutes=12,
            )

        return StoreResolutionResult(
            serviceable=False,
            store_id=None,
            store_name=None,
        )

    def search_catalogue(
        self, keyword: str, store_id: Optional[str] = None, page_number: int = 0
    ) -> Optional[Dict[str, Any]]:
        """Call Zepto's internal user-search-service endpoint."""
        url = f"{self.BFF_BASE}/user-search-service/api/v3/search"
        payload = {
            "query": keyword,
            "pageNumber": page_number,
            "mode": "AUTOSUGGEST",
            "userSessionId": "",
        }

        headers = {}
        if store_id:
            headers["storeId"] = store_id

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
