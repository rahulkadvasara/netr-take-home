"""Data models for Zepto crawler."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional, Dict, Any


@dataclass
class LocalityTarget:
    """Target locality with geographical coordinates for store resolution."""
    name: str
    pincode: str
    latitude: float
    longitude: float
    store_id: Optional[str] = None
    store_name: Optional[str] = None


@dataclass
class StoreResolutionResult:
    """Result of resolving a location to a Zepto dark store."""
    serviceable: bool
    store_id: Optional[str] = None
    store_name: Optional[str] = None
    city: Optional[str] = None
    eta_minutes: Optional[int] = None
    raw_response: Dict[str, Any] = field(default_factory=dict)


@dataclass
class SearchResultRecord:
    """Normalized search result item matching the required CSV schema."""
    locality: str
    keyword: str
    position: int
    product: str
    brand: str
    sponsored: str  # "yes" or "no"
    price: float
    in_stock: str  # "yes" or "no"
    units_available: Optional[int] = None
    store_id: str = ""
    crawled_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    )

    def to_csv_row(self) -> Dict[str, Any]:
        """Convert to dict matching exact CSV output column order."""
        return {
            "locality": self.locality,
            "keyword": self.keyword,
            "position": self.position,
            "product": self.product,
            "brand": self.brand,
            "sponsored": self.sponsored,
            "price": f"{self.price:.2f}" if isinstance(self.price, (int, float)) else self.price,
            "in_stock": self.in_stock,
            "units_available": self.units_available if self.units_available is not None else "",
            "store_id": self.store_id,
            "crawled_at": self.crawled_at,
        }
