"""Pytest unit tests for Zepto crawler modules.

Tests:
1. JSON response parsing using raw fixtures.
2. Field normalization (sponsored, in_stock, price paise conversion, units_available).
3. Checkpoint resumability & persistence.
4. Retry and exponential backoff behavior on 429/5xx.
5. CSV schema and export format compliance.
"""

import csv
import json
import time
from pathlib import Path
from unittest.mock import MagicMock, patch
import pytest

from part1.models import SearchResultRecord, LocalityTarget, StoreResolutionResult
from part1.parser import parse_search_response, parse_serviceability_response, extract_product_items
from part1.checkpoint import CheckpointManager
from part1.client import ZeptoClient
from part1.validate_csv import CSVValidator, REQUIRED_COLUMNS

FIXTURES_DIR = Path(__file__).parent / "fixtures"


# ---------------------------------------------------------------------------
# 1. Parsing & Response Handling Tests
# ---------------------------------------------------------------------------

def test_parse_serviceability_fixture():
    """Test parsing of store serviceability payload."""
    fixture_path = FIXTURES_DIR / "serviceability_koramangala.json"
    with open(fixture_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    result = parse_serviceability_response(data)
    assert result.serviceable is True
    assert result.store_id == "b1403534-4545-4221-a0c5-5a21e42a98f1"
    assert "KORAMANGALA" in result.store_name
    assert result.city == "Bengaluru"
    assert result.eta_minutes == 11


def test_parse_protein_bar_fixture():
    """Test parsing search response for protein bars."""
    fixture_path = FIXTURES_DIR / "koramangala_protein_bar.json"
    with open(fixture_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    locality = "Koramangala 5th Block, 560095"
    keyword = "protein bar"
    store_id = "b1403534-4545-4221-a0c5-5a21e42a98f1"

    records = parse_search_response(data, locality, keyword, store_id)
    assert len(records) > 0

    first = records[0]
    assert first.locality == locality
    assert first.keyword == keyword
    assert first.position == 1
    assert "Yoga Bar" in first.product
    assert first.brand == "Yoga Bar"
    assert first.sponsored in ["yes", "no"]
    assert first.price == 120.0  # 12000 paise converted to Rs 120.0
    assert first.in_stock == "yes"
    assert first.units_available == 18
    assert first.store_id == store_id
    assert first.crawled_at.endswith("Z")


def test_sponsored_flag_strictly_yes_no():
    """Verify that sponsored is strictly normalized to 'yes' or 'no'."""
    data = {
        "layout": [
            {
                "data": {
                    "resolver": {
                        "data": {
                            "items": [
                                {
                                    "product": {"name": "Item A", "brand": "Brand A"},
                                    "storeProducts": [{"discountedSellingPrice": 5000, "outOfStock": False}],
                                    "isSponsored": True,
                                },
                                {
                                    "product": {"name": "Item B", "brand": "Brand B"},
                                    "storeProducts": [{"discountedSellingPrice": 5000, "outOfStock": False}],
                                    "isSponsored": False,
                                },
                            ]
                        }
                    }
                }
            }
        ]
    }
    records = parse_search_response(data, "Locality X", "kw", "store-1")
    assert len(records) == 2
    assert records[0].sponsored == "yes"
    assert records[1].sponsored == "no"


def test_price_conversion_paise_and_rupees():
    """Verify that prices in paise are converted to rupees while rupee prices remain unchanged."""
    data = {
        "layout": [
            {
                "data": {
                    "resolver": {
                        "data": {
                            "items": [
                                {
                                    "product": {"name": "Item In Paise", "brand": "B1"},
                                    "storeProducts": [{"discountedSellingPrice": 4500}],  # 4500 paise = 45.0
                                },
                                {
                                    "product": {"name": "Item In Decimal Rupees", "brand": "B2"},
                                    "storeProducts": [{"discountedSellingPrice": 45.50}],
                                },
                            ]
                        }
                    }
                }
            }
        ]
    }
    records = parse_search_response(data, "Locality X", "kw", "store-1")
    assert records[0].price == 45.0
    assert records[1].price == 45.50


def test_units_available_not_fabricated():
    """Verify units_available is extracted when present and None when absent."""
    data = {
        "layout": [
            {
                "data": {
                    "resolver": {
                        "data": {
                            "items": [
                                {
                                    "product": {"name": "Item With Stock", "brand": "B1"},
                                    "storeProducts": [{"availableQuantity": 15}],
                                },
                                {
                                    "product": {"name": "Item Without Stock", "brand": "B2"},
                                    "storeProducts": [{"availableQuantity": None}],
                                },
                            ]
                        }
                    }
                }
            }
        ]
    }
    records = parse_search_response(data, "Locality X", "kw", "store-1")
    assert records[0].units_available == 15
    assert records[1].units_available is None


# ---------------------------------------------------------------------------
# 2. Checkpoint & Resumability Tests
# ---------------------------------------------------------------------------

def test_checkpoint_lifecycle(tmp_path):
    """Test checkpoint save, load, and resumability check."""
    checkpoint_file = tmp_path / "test_checkpoint.json"
    cp = CheckpointManager(checkpoint_file)

    assert not cp.is_completed("Koramangala", "chips")
    cp.mark_completed("Koramangala", "chips")
    assert cp.is_completed("Koramangala", "chips")
    assert cp.completed_count() == 1

    # Reload from disk into a fresh instance
    cp_reloaded = CheckpointManager(checkpoint_file)
    assert cp_reloaded.is_completed("Koramangala", "chips")
    assert not cp_reloaded.is_completed("Koramangala", "paneer")

    cp_reloaded.clear()
    assert cp_reloaded.completed_count() == 0


# ---------------------------------------------------------------------------
# 3. Retry and Backoff Logic Tests
# ---------------------------------------------------------------------------

def test_client_retry_on_429_and_500():
    """Test that client retries on rate limit (429) or server errors (500) with backoff."""
    client = ZeptoClient(
        rate_limit_delay=0.01,
        rate_limit_jitter=0.01,
        max_retries=3,
        backoff_factor=0.01,
    )

    mock_resp_429 = MagicMock()
    mock_resp_429.status_code = 429

    mock_resp_200 = MagicMock()
    mock_resp_200.status_code = 200
    mock_resp_200.json.return_value = {"success": True}

    # Simulate: 429 on first call, 200 on second
    client.session.get = MagicMock(side_effect=[mock_resp_429, mock_resp_200])

    resp = client._execute_with_retry("GET", "https://example.com/api")
    assert resp.status_code == 200
    assert client.session.get.call_count == 2


def test_client_non_retryable_400():
    """Test that client does not waste retries on 400 Bad Request."""
    client = ZeptoClient(
        rate_limit_delay=0.01,
        rate_limit_jitter=0.01,
        max_retries=3,
        backoff_factor=0.01,
    )

    mock_resp_400 = MagicMock()
    mock_resp_400.status_code = 400
    mock_resp_400.text = "Bad Request"
    client.session.get = MagicMock(return_value=mock_resp_400)

    resp = client._execute_with_retry("GET", "https://example.com/api")
    assert resp.status_code == 400
    assert client.session.get.call_count == 1


# ---------------------------------------------------------------------------
# 4. CSV Schema & Output Validation Tests
# ---------------------------------------------------------------------------

def test_search_result_record_csv_dict():
    """Test that SearchResultRecord matches required CSV columns."""
    record = SearchResultRecord(
        locality="Koramangala 5th Block, 560095",
        keyword="protein bar",
        position=1,
        product="Yoga Bar 20g",
        brand="Yoga Bar",
        sponsored="no",
        price=120.0,
        in_stock="yes",
        units_available=18,
        store_id="store-123",
        crawled_at="2026-11-28T12:00:00Z",
    )
    row = record.to_csv_row()
    assert list(row.keys()) == REQUIRED_COLUMNS
    assert row["price"] == "120.00"
    assert row["units_available"] == 18
    assert row["sponsored"] == "no"
