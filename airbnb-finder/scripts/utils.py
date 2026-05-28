#!/usr/bin/env python3
"""Shared utilities for airbnb-finder scripts."""
import csv
import json
import math
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

try:
    import requests
except ImportError:
    print("Missing dependency: pip install requests --break-system-packages")
    sys.exit(1)

try:
    from rich.console import Console
    from rich.table import Table
    from rich.text import Text
    from rich import box as rich_box
    console = Console()
    HAS_RICH = True
except ImportError:
    console = None
    HAS_RICH = False

# ──────────────────────────────────────────────
# Amenity name → Airbnb amenity ID
# ──────────────────────────────────────────────
AMENITY_IDS: dict[str, int] = {
    # Connectivity & work
    "wifi": 4, "wireless internet": 4, "internet": 4,
    "workspace": 77, "dedicated workspace": 77, "desk": 77,
    # Entertainment
    "tv": 1, "television": 1,
    "netflix": 128, "streaming": 128,
    # Kitchen & dining
    "kitchen": 8, "full kitchen": 8,
    "breakfast": 12, "breakfast included": 12,
    # Climate
    "air conditioning": 5, "ac": 5, "air con": 5,
    "heating": 25,
    # Laundry
    "washer": 27, "washing machine": 27,
    "dryer": 28, "tumble dryer": 28,
    # Parking & transport
    "free parking": 9, "parking": 9, "car park": 9,
    "ev charger": 67, "electric vehicle charger": 67,
    # Pool & spa
    "pool": 10, "swimming pool": 10,
    "hot tub": 11, "jacuzzi": 11, "spa": 11,
    # Fitness
    "gym": 33, "fitness": 33, "fitness centre": 33, "fitness center": 33,
    # Family
    "crib": 49, "baby crib": 49, "travel cot": 49,
    "high chair": 51,
    # Pets & check-in
    "pets allowed": 47, "pets": 47, "pet friendly": 47,
    "self check-in": 45, "self checkin": 45, "keypad": 45,
    # Safety
    "smoke alarm": 35, "smoke detector": 35,
    "carbon monoxide alarm": 36, "co alarm": 36,
    # Outdoors & views
    "bbq": 30, "barbecue": 30, "grill": 30,
    "fire pit": 286,
    "beachfront": 280, "beach": 280,
    "ski-in": 293, "ski-out": 293, "ski": 293,
    "lakefront": 308, "lake": 308,
    "ocean view": 327, "sea view": 327,
    "mountain view": 322,
}

ROOM_TYPES: dict[str, str] = {
    "entire": "ENTIRE_HOMES",
    "entire home": "ENTIRE_HOMES",
    "entire place": "ENTIRE_HOMES",
    "apartment": "ENTIRE_HOMES",
    "flat": "ENTIRE_HOMES",
    "house": "ENTIRE_HOMES",
    "private": "PRIVATE_ROOMS",
    "private room": "PRIVATE_ROOMS",
    "room": "PRIVATE_ROOMS",
    "shared": "SHARED_ROOMS",
    "shared room": "SHARED_ROOMS",
    "hotel": "HOTEL_ROOMS",
    "hotel room": "HOTEL_ROOMS",
}

CURRENCY_SYMBOLS: dict[str, str] = {
    "GBP": "£", "USD": "$", "EUR": "€", "AUD": "A$",
    "CAD": "C$", "JPY": "¥", "CHF": "Fr",
}


# ──────────────────────────────────────────────
# Geocoding
# ──────────────────────────────────────────────

def geocode(location_name: str) -> dict:
    """
    Convert a location name to Airbnb-ready bounding box via Nominatim (OpenStreetMap).
    Returns center lat/lon, NE/SW corners, zoom level, and display name.
    """
    url = "https://nominatim.openstreetmap.org/search"
    params = {"q": location_name, "format": "json", "limit": 1}
    headers = {"User-Agent": "AirbnbFinder/1.0 (skill)"}

    resp = requests.get(url, params=params, headers=headers, timeout=15)
    resp.raise_for_status()
    results = resp.json()

    if not results:
        raise ValueError(f"Could not geocode: {location_name!r}. Try a more specific name.")

    r = results[0]
    bbox = r["boundingbox"]  # [min_lat, max_lat, min_lon, max_lon]
    sw_lat, ne_lat, sw_lon, ne_lon = (
        float(bbox[0]), float(bbox[1]), float(bbox[2]), float(bbox[3])
    )
    center_lat = float(r["lat"])
    center_lon = float(r["lon"])

    # Derive zoom from bounding box diagonal — bigger area = lower zoom
    lat_span = ne_lat - sw_lat
    lon_span = ne_lon - sw_lon
    diagonal = math.sqrt(lat_span**2 + lon_span**2)
    zoom = max(8, min(14, round(14 - math.log2(max(diagonal, 0.005) * 8))))

    return {
        "center_lat": center_lat,
        "center_lon": center_lon,
        "ne_lat": ne_lat,
        "ne_lon": ne_lon,
        "sw_lat": sw_lat,
        "sw_lon": sw_lon,
        "zoom": zoom,
        "display_name": r.get("display_name", location_name),
    }


# ──────────────────────────────────────────────
# Distance
# ──────────────────────────────────────────────

def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    R = 6371.0
    lat1, lon1, lat2, lon2 = map(math.radians, [lat1, lon1, lat2, lon2])
    a = (math.sin((lat2 - lat1) / 2) ** 2
         + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2)
    return 2 * R * math.asin(math.sqrt(a))


# ──────────────────────────────────────────────
# Parameter helpers
# ──────────────────────────────────────────────

def parse_amenity_names(names: list[str]) -> list[int]:
    ids, unrecognised = [], []
    for name in names:
        key = name.lower().strip()
        if key in AMENITY_IDS:
            ids.append(AMENITY_IDS[key])
        else:
            unrecognised.append(name)
    if unrecognised:
        print(f"[warn] Unrecognised amenities (ignored): {unrecognised}")
        print("       See references/amenities.md for the full list.")
    return list(set(ids))


def parse_room_type(type_str: str) -> str:
    if not type_str:
        return ""
    return ROOM_TYPES.get(type_str.lower().strip(), "")


def derive_checkout(check_in: str, nights: int) -> str:
    ci = datetime.strptime(check_in, "%Y-%m-%d")
    return (ci + timedelta(days=nights)).strftime("%Y-%m-%d")


def count_nights(check_in: str, check_out: str) -> int:
    fmt = "%Y-%m-%d"
    return (datetime.strptime(check_out, fmt) - datetime.strptime(check_in, fmt)).days


def generate_date_pairs(base_check_in: str, base_check_out: str, flex_days: int) -> list[tuple[str, str]]:
    """All check-in/check-out pairs within ±flex_days of base, maintaining same duration."""
    fmt = "%Y-%m-%d"
    ci = datetime.strptime(base_check_in, fmt)
    nights = count_nights(base_check_in, base_check_out)
    pairs = []
    for delta in range(-flex_days, flex_days + 1):
        new_ci = ci + timedelta(days=delta)
        new_co = new_ci + timedelta(days=nights)
        pairs.append((new_ci.strftime(fmt), new_co.strftime(fmt)))
    return pairs


# ──────────────────────────────────────────────
# Price extraction
# ──────────────────────────────────────────────

def safe_float(val) -> float:
    try:
        return float(val) if val else 0.0
    except (TypeError, ValueError):
        return 0.0


def get_unit_price(r: dict) -> float:
    """
    Per-night price as a float.

    pyairbnb sometimes returns price.unit.qualifier == 'total', meaning
    price.unit.amount is the full stay cost rather than a nightly rate.
    In that case we divide by the trip length, which is stored on the result
    as _nights (annotated by search scripts) or derived from _check_in/_check_out.
    """
    unit = r.get("price", {}).get("unit", {})
    qualifier = unit.get("qualifier", "")
    discounted = safe_float(unit.get("discount"))
    regular = safe_float(unit.get("amount"))
    amount = discounted if discounted else regular

    if qualifier == "total" and amount:
        nights = r.get("_nights") or 0
        if not nights:
            ci = r.get("_check_in", "")
            co = r.get("_check_out", "")
            if ci and co:
                nights = count_nights(ci, co)
        if nights and nights > 0:
            amount = amount / nights

    return amount


def get_total_price(r: dict) -> float:
    """
    Total trip price. pyairbnb doesn't reliably return this from search results;
    it's more reliably available from get_details(). Returns 0.0 when absent.
    """
    return safe_float(r.get("price", {}).get("total", {}).get("amount"))


def get_currency_symbol(r: dict, currency: str = "GBP") -> str:
    sym = r.get("price", {}).get("unit", {}).get("curency_symbol")  # library typo
    if not sym:
        sym = r.get("price", {}).get("total", {}).get("currency_symbol")
    return sym or CURRENCY_SYMBOLS.get(currency.upper(), currency)


def fmt_price(amount: float, symbol: str) -> str:
    if amount:
        return f"{symbol}{amount:,.0f}"
    return "—"


# ──────────────────────────────────────────────
# Filtering
# ──────────────────────────────────────────────

def get_review_count(r: dict) -> int:
    rc = r.get("rating", {}).get("reviewCount", 0)
    try:
        return int(str(rc).replace(",", "").strip() or 0)
    except (ValueError, TypeError):
        return 0


def annotate_distance(r: dict, center_lat: float, center_lon: float):
    """Add _dist_km field in-place from listing coordinates."""
    coords = r.get("coordinates", {})
    lat = coords.get("latitude") or 0.0
    # pyairbnb has a typo: "longitud" not "longitude"
    lon = coords.get("longitud") or coords.get("longitude") or 0.0
    if lat and lon:
        r["_dist_km"] = round(haversine_km(center_lat, center_lon, float(lat), float(lon)), 2)
    else:
        r["_dist_km"] = None


def has_badge(r: dict, badge_key: str) -> bool:
    return any(badge_key.upper() in str(b).upper() for b in r.get("badges", []))


def filter_results(results: list, center_lat: float, center_lon: float, filters: dict) -> list:
    """
    Apply post-search filters. Annotates _dist_km on each result.

    NOTE: price_min/price_max must be applied here (not via pyairbnb's API params)
    because Airbnb's server-side price filter returns 0 results when activated.
    """
    out = []
    for r in results:
        # Distance annotation (needed for centrality filter and display)
        annotate_distance(r, center_lat, center_lon)

        # Per-night price (handles qualifier=='total' division)
        unit_price = get_unit_price(r)

        # Price per night — min/max cap
        if filters.get("price_min") and unit_price and unit_price < filters["price_min"]:
            continue
        if filters.get("price_max") and unit_price and unit_price > filters["price_max"]:
            continue

        # Rating
        rating = safe_float(r.get("rating", {}).get("value"))
        if filters.get("min_rating") and rating and rating < filters["min_rating"]:
            continue

        # Review count
        if filters.get("min_reviews") and get_review_count(r) < filters["min_reviews"]:
            continue

        # Badges
        if filters.get("guest_favourite") and not has_badge(r, "GUEST_FAVORITE"):
            continue
        if filters.get("rare_find") and not has_badge(r, "RARE_FIND"):
            continue

        # Total price cap (post-filter, since API only supports per-night min/max)
        total = get_total_price(r)
        if filters.get("max_total") and total and total > filters["max_total"]:
            continue

        # Centrality
        if filters.get("max_center_km") and r["_dist_km"] is not None:
            if r["_dist_km"] > filters["max_center_km"]:
                continue

        out.append(r)
    return out


def sort_results(results: list, sort_by: str = "price") -> list:
    def key(r):
        if sort_by == "price":
            p = get_unit_price(r)
            return p if p > 0 else float("inf")
        if sort_by == "total":
            p = get_total_price(r)
            return p if p > 0 else float("inf")
        if sort_by == "rating":
            return -(safe_float(r.get("rating", {}).get("value")))
        if sort_by == "reviews":
            return -get_review_count(r)
        if sort_by == "distance":
            return r.get("_dist_km") if r.get("_dist_km") is not None else float("inf")
        return 0
    return sorted(results, key=key)


# ──────────────────────────────────────────────
# Display
# ──────────────────────────────────────────────

def build_url(room_id, check_in: str, check_out: str) -> str:
    if not room_id:
        return ""
    return f"https://www.airbnb.co.uk/rooms/{room_id}?check_in={check_in}&check_out={check_out}"


def badge_icons(r: dict) -> str:
    icons = []
    if has_badge(r, "GUEST_FAVORITE"):
        icons.append("⭐GF")
    if has_badge(r, "RARE_FIND"):
        icons.append("💎RF")
    return " ".join(icons) or ""


def display_results(results: list, title: str, check_in: str, check_out: str,
                    currency: str = "GBP", location_col: bool = False):
    nights = count_nights(check_in, check_out)
    if not results:
        msg = "No results found matching your criteria. Try relaxing filters."
        if HAS_RICH:
            console.print(f"[yellow]{msg}[/yellow]")
        else:
            print(msg)
        return

    if HAS_RICH:
        table = Table(title=title, box=rich_box.ROUNDED, show_lines=False,
                      title_style="bold cyan", header_style="bold")
        table.add_column("#", style="dim", width=3, justify="right")
        if location_col:
            table.add_column("City", min_width=10, max_width=14)
        table.add_column("Dates", width=13)
        table.add_column("Name", min_width=22, max_width=34)
        table.add_column("★", justify="center", width=5)
        table.add_column("Rev", justify="right", width=5)
        table.add_column("/night", justify="right", width=8)
        table.add_column(f"Total ({nights}n)", justify="right", width=10)
        table.add_column("Dist", justify="right", width=6)
        table.add_column("Badges", width=7)
        table.add_column("Link", width=9)

        for i, r in enumerate(results, 1):
            sym = get_currency_symbol(r, currency)
            name = (r.get("name") or r.get("title") or "Listing")[:34]
            rating = safe_float(r.get("rating", {}).get("value"))
            reviews = get_review_count(r)
            unit = get_unit_price(r)
            total = get_total_price(r)
            dist = (f"{r['_dist_km']:.1f}km" if r.get("_dist_km") is not None else "—")
            room_id = r.get("room_id", "")
            ci = r.get("_check_in", check_in)
            co = r.get("_check_out", check_out)
            url = build_url(room_id, ci, co)
            star_style = ("bold green" if rating >= 4.8
                          else "green" if rating >= 4.5
                          else "yellow" if rating >= 4.0
                          else "dim")
            row = [str(i)]
            if location_col:
                row.append(r.get("_location", ""))
            row += [
                f"{ci[5:]} → {co[5:]}",
                name,
                Text(f"{rating:.2f}" if rating else "—", style=star_style),
                str(reviews) if reviews else "—",
                fmt_price(unit, sym),
                fmt_price(total, sym),
                dist,
                badge_icons(r),
                Text("View →", style=f"link {url} cyan bold") if url else Text("—", style="dim"),
            ]
            table.add_row(*row)
        console.print(table)
    else:
        # Plain-text fallback
        sym = CURRENCY_SYMBOLS.get(currency.upper(), currency)
        print(f"\n{title}")
        print("=" * 80)
        header = f"{'#':>3}  {'Name':<36}  {'★':>5}  {'/night':>8}  {'Total':>8}  {'Dist':>6}"
        if location_col:
            header = f"{'City':<12}  " + header
        print(header)
        print("-" * 80)
        for i, r in enumerate(results, 1):
            name = (r.get("name") or r.get("title") or "Listing")[:36]
            rating = safe_float(r.get("rating", {}).get("value"))
            unit = get_unit_price(r)
            total = get_total_price(r)
            dist = (f"{r['_dist_km']:.1f}km" if r.get("_dist_km") is not None else "—")
            row = f"{i:>3}  {name:<36}  {rating:.2f}  {fmt_price(unit, sym):>8}  {fmt_price(total, sym):>8}  {dist:>6}"
            if location_col:
                row = f"{r.get('_location', ''):<12}  " + row
            print(row)
        print()


# ──────────────────────────────────────────────
# CSV export
# ──────────────────────────────────────────────

def save_csv(results: list, filepath: str, check_in: str, check_out: str,
             location: str = "", currency: str = "GBP"):
    rows = []
    for r in results:
        sym = get_currency_symbol(r, currency)
        room_id = r.get("room_id", "")
        ci = r.get("_check_in", check_in)
        co = r.get("_check_out", check_out)
        rows.append({
            "location": r.get("_location", location),
            "check_in": ci,
            "check_out": co,
            "nights": count_nights(ci, co),
            "room_id": room_id,
            "name": r.get("name") or r.get("title", ""),
            "rating": r.get("rating", {}).get("value", ""),
            "reviews": get_review_count(r),
            "price_per_night": get_unit_price(r),
            "total_price": get_total_price(r),
            "currency": currency,
            "dist_from_center_km": r.get("_dist_km", ""),
            "guest_favourite": has_badge(r, "GUEST_FAVORITE"),
            "rare_find": has_badge(r, "RARE_FIND"),
            "badges": "|".join(r.get("badges", [])),
            "url": build_url(room_id, ci, co),
        })
    if not rows:
        return
    Path(filepath).parent.mkdir(parents=True, exist_ok=True)
    with open(filepath, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    print(f"Saved {len(rows)} results → {filepath}")
