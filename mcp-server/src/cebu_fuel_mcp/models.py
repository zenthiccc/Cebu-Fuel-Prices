"""Result types. Each tool returns one of these, so clients get a JSON schema for its output."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

Product = Literal["RON 100", "RON 97", "RON 95", "RON 91", "DIESEL", "DIESEL PLUS", "KEROSENE"]
PRODUCTS: tuple[str, ...] = Product.__args__  # type: ignore[attr-defined]

PRICE_UNIT = "PHP per liter"


class Week(BaseModel):
    week_start: date = Field(description="First day of DOE's monitoring week (a Tuesday for most reports)")
    week_end: date
    report_url: str = Field(description="DOE's PDF for this week, for citing the source")


class Area(BaseModel):
    area_name: str
    psgc_code: str = Field(description="PSA place code of the city or municipality")
    area_type: str = Field(description="city, municipality, or barangay (DOE lists one barangay as if it were a town)")
    weeks_reported: int = Field(description="Parsed DOE reports that include this place")
    first_week: date | None
    last_week: date | None


class AreaList(BaseModel):
    areas: list[Area]
    note: str


class BrandPrice(BaseModel):
    brand: str = Field(description="Brand name, e.g. Petron, Shell, Caltex, Independent")
    price_min: float
    price_max: float = Field(description="Equal to price_min when DOE printed a single price")
    may_be_rounded: bool = Field(description="DOE printed a whole number; the real price may differ by up to 0.50")


class ProductPrices(BaseModel):
    product: str
    common_price: float | None = Field(
        description="DOE's COMMON price: what most surveyed stations charged. "
        "Often missing; then use the overall range."
    )
    overall_min: float | None = Field(description="Lowest price DOE found for this product in this place")
    overall_max: float | None
    brands: list[BrandPrice] = Field(description="Per-brand prevailing price ranges, cheapest first")


class LatestPrices(BaseModel):
    area: str
    week: Week
    weeks_behind_latest: int = Field(
        description="0 when this place is in the newest report. DOE's coverage varies, so a place can be "
        "missing from recent weeks; then these are its last reported prices."
    )
    unit: str = PRICE_UNIT
    products: list[ProductPrices]


class HistoryPoint(BaseModel):
    week_start: date
    price: float | None = Field(
        description="The headline price for the week: the brand's midpoint when a brand is "
        "given, else DOE's COMMON price, else the midpoint of the overall range"
    )
    price_min: float | None
    price_max: float | None
    common_price: float | None = Field(default=None, description="Only in the all-brands series")
    report_url: str | None = Field(default=None, description="DOE's PDF; given on first and last only")


class PriceExtreme(BaseModel):
    week_start: date
    price: float
    report_url: str


class PriceHistory(BaseModel):
    area: str
    product: str
    brand: str | None = Field(description="None for the all-brands series")
    unit: str = PRICE_UNIT
    weeks: int
    first: HistoryPoint | None
    last: HistoryPoint | None
    lowest: PriceExtreme | None
    highest: PriceExtreme | None
    change: float | None = Field(description="Last headline price minus the first one")
    change_pct: float | None
    points: list[HistoryPoint] = Field(description="Oldest first; only weeks with a price for this place")
    note: str


class BrandComparison(BaseModel):
    area: str
    product: str
    week: Week
    weeks_behind_latest: int = Field(description="0 when the week is the newest report")
    unit: str = PRICE_UNIT
    brands: list[BrandPrice] = Field(description="Cheapest first, by the middle of each brand's range")
    cheapest: str | None
    priciest: str | None
    spread: float | None = Field(description="Priciest midpoint minus cheapest midpoint")


class AreaPrice(BaseModel):
    rank: int
    area: str
    lowest_price: float = Field(description="Lowest price DOE found for the product in this place this week")
    highest_price: float
    common_price: float | None


class AreaRanking(BaseModel):
    product: str
    week: Week
    order: Literal["cheapest", "priciest"]
    unit: str = PRICE_UNIT
    areas: list[AreaPrice]
    areas_reported: int = Field(description="Places with a price for this product in this week's report")
    note: str


class FillUpCost(BaseModel):
    area: str
    product: str
    liters: float
    week: Week
    weeks_behind_latest: int
    currency: str = "PHP"
    price_low: float
    price_high: float
    price_typical: float | None = Field(description="DOE's COMMON price when it has one")
    cost_low: float
    cost_high: float
    cost_typical: float | None
    note: str


class PriceChange(BaseModel):
    area: str
    product: str
    week_start: date
    common_price: float
    prev_week_start: date
    prev_common_price: float
    change: float
    change_pct: float


class PriceChanges(BaseModel):
    week: Week | None
    unit: str = PRICE_UNIT
    changes: list[PriceChange] = Field(description="Largest moves first")
    note: str


class Coverage(BaseModel):
    reports_published: int = Field(description="Weekly reports on DOE's Visayas index")
    reports_parsed: int = Field(description="Reports with Cebu prices in this data")
    reports_failed: int = Field(description="Mostly 2018-2022 scans, which this project doesn't OCR")
    reports_without_cebu: int
    first_published_week: date
    first_parsed_week: date
    continuous_since: date | None = Field(description="Every published week from here on is parsed, bar gaps listed")
    weeks_missing_since_then: list[date] = Field(
        description="Published weeks after continuous_since with no Cebu prices (scans, Bohol-only reports)"
    )
    latest_published_week: date
    latest_parsed: Week
    newest_report_seen_at: datetime | None = Field(description="When the pipeline first saw the newest report")
    data_origin: str
    data_checked_at: datetime | None = Field(description="Last time the server confirmed its copy is current")
    data_is_stale: bool = Field(description="True if the last refresh failed and an older copy is in use")
    caveats: list[str]
