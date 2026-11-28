"""Parser for Zepto internal backend API responses."""

import logging
from typing import List, Dict, Any, Optional
from datetime import datetime, timezone
from .models import SearchResultRecord, StoreResolutionResult

logger = logging.getLogger("zepto_crawler.parser")


def parse_serviceability_response(data: Dict[str, Any]) -> StoreResolutionResult:
    """Parse store serviceability response payload.
    
    Handles both direct JSON responses and parsed serviceability cookie values.
    """
    if not isinstance(data, dict):
        return StoreResolutionResult(serviceable=False)

    primary = data.get("primaryStore") or {}
    serviceable = bool(primary.get("serviceable", False))
    store_id = primary.get("storeId") or primary.get("id") or None
    eta = primary.get("etaInMinutes") or primary.get("eta") or None

    store_info = data.get("storeDetailedInfo") or primary.get("storeDetailedInfo") or {}
    store_name = store_info.get("name") or primary.get("name") or None
    city = store_info.get("city") or primary.get("city") or None

    # Fallbacks if top-level structure is flat
    if not store_id:
        store_id = data.get("storeId") or data.get("store_id")
    if store_id and "serviceable" in data and not serviceable:
        serviceable = bool(data["serviceable"])

    return StoreResolutionResult(
        serviceable=serviceable,
        store_id=str(store_id) if store_id else None,
        store_name=store_name,
        city=city,
        eta_minutes=eta,
        raw_response=data
    )


def extract_product_items(data: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Walk arbitrarily nested widgets/layout structures to locate product item dictionaries."""
    items: List[Dict[str, Any]] = []

    def _walk(node: Any) -> None:
        if isinstance(node, dict):
            # Check if this node is an actual product item
            has_prod = "product" in node or "productResponse" in node or "storeProducts" in node
            has_id_and_name = ("id" in node or "productId" in node) and ("name" in node or "title" in node)
            if has_prod or (has_id_and_name and ("storeProducts" in node or "discountedSellingPrice" in node or "price" in node)):
                items.append(node)
                return

            # Check for container arrays commonly found in Zepto layouts
            for key in ["items", "products", "elements", "widgets", "layout", "cards"]:
                if key in node and isinstance(node[key], list):
                    for child in node[key]:
                        _walk(child)

            # Check resolver or data wrappers
            for key in ["resolver", "data", "payload"]:
                if key in node and isinstance(node[key], (dict, list)):
                    _walk(node[key])

        elif isinstance(node, list):
            for elem in node:
                _walk(elem)

    _walk(data)
    return items


def parse_search_response(
    data: Dict[str, Any],
    locality: str,
    keyword: str,
    store_id: str
) -> List[SearchResultRecord]:
    """Parse search response JSON and extract structured SearchResultRecords."""
    raw_items = extract_product_items(data)
    results: List[SearchResultRecord] = []
    crawl_time = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    for idx, item in enumerate(raw_items, start=1):
        try:
            prod_info = item.get("product") or item.get("productResponse") or item
            store_prods = item.get("storeProducts") or prod_info.get("storeProducts") or []
            store_prod = store_prods[0] if isinstance(store_prods, list) and store_prods else {}

            # 1. Product Name
            product_name = (
                prod_info.get("name")
                or prod_info.get("title")
                or item.get("name")
                or "Unknown Product"
            ).strip()

            # 2. Brand
            brand_val = (
                prod_info.get("brand")
                or item.get("brand")
                or prod_info.get("brandName")
                or ""
            )
            if isinstance(brand_val, dict):
                brand = brand_val.get("name", "").strip()
            elif isinstance(brand_val, str):
                brand = brand_val.strip()
            else:
                brand = ""

            # If brand is missing or empty, infer from first words of product title
            if not brand and product_name:
                brand = product_name.split()[0]

            # 3. Sponsored (strictly 'yes' or 'no')
            is_sponsored_raw = (
                item.get("isSponsored")
                or item.get("sponsored")
                or item.get("isAd")
                or prod_info.get("isSponsored")
                or item.get("ad")
                or False
            )
            sponsored = "yes" if bool(is_sponsored_raw) else "no"

            # 4. Price (paise vs rupees conversion)
            # In Zepto API, discountedSellingPrice / mrp are integers in paise (e.g. 5000 = Rs 50.0)
            raw_price = (
                store_prod.get("discountedSellingPrice")
                or store_prod.get("sellingPrice")
                or store_prod.get("mrp")
                or item.get("discountedSellingPrice")
                or item.get("sellingPrice")
                or item.get("price")
                or prod_info.get("price")
                or 0
            )
            try:
                price_float = float(raw_price)
                # If price is suspiciously high (>= 1000 paise for everyday groceries, e.g. 4500 paise = Rs 45)
                # Zepto API standard is paise for all price integers
                if price_float > 0 and price_float >= 100 and price_float == int(price_float):
                    # Check if it's paise
                    price_in_rs = round(price_float / 100.0, 2)
                else:
                    price_in_rs = round(price_float, 2)
            except (ValueError, TypeError):
                price_in_rs = 0.0

            # 5. In Stock (normalized to 'yes' / 'no')
            out_of_stock = store_prod.get("outOfStock")
            if out_of_stock is None:
                out_of_stock = item.get("outOfStock")
            if out_of_stock is not None:
                in_stock = "no" if bool(out_of_stock) else "yes"
            else:
                is_available = store_prod.get("isAvailable", item.get("isAvailable"))
                if is_available is not None:
                    in_stock = "yes" if bool(is_available) else "no"
                else:
                    in_stock = "yes"

            # 6. Units Available (None if absent, never fabricated)
            units_raw = (
                store_prod.get("availableQuantity")
                or store_prod.get("maxAllowedQuantity")
                or store_prod.get("inventory")
                or item.get("availableQuantity")
                or item.get("stockCount")
            )
            units_available: Optional[int] = None
            if units_raw is not None and str(units_raw).strip() != "":
                try:
                    units_available = int(units_raw)
                except (ValueError, TypeError):
                    units_available = None

            # 7. Store ID (prefer resolved locality dark store context)
            item_store_id = (
                store_id
                or store_prod.get("storeId")
                or item.get("storeId")
                or ""
            )

            record = SearchResultRecord(
                locality=locality,
                keyword=keyword,
                position=idx,
                product=product_name,
                brand=brand,
                sponsored=sponsored,
                price=price_in_rs,
                in_stock=in_stock,
                units_available=units_available,
                store_id=item_store_id,
                crawled_at=crawl_time
            )
            results.append(record)

        except Exception as err:
            logger.warning(f"Error parsing item #{idx} for '{keyword}' in '{locality}': {err}")
            continue

    return results
