#!/usr/bin/env python3
"""
Airbnb multi-destination search — compare cheapest stays across multiple cities.

Usage:
  python3 multi_search.py --locations "Porto,Seville,Barcelona" \
    --check-in 2025-07-04 --check-out 2025-07-07 --adults 4 --min-bedrooms 2
"""
import argparse
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import utils

try:
    import pyairbnb
except ImportError:
    print("Missing: pip install pyairbnb --break-system-packages")
    sys.exit(1)


def search_one(location: str, args, check_out: str) -> tuple[str, list, dict]:
    """Search a single location. Returns (location, results, geo)."""
    try:
        geo = utils.geocode(location)
        time.sleep(1)  # polite rate limiting between geocode calls
    except Exception as e:
        print(f"  [!] Geocoding failed for {location}: {e}")
        return location, [], {}

    amenity_ids = []
    if args.amenities:
        names = [a.strip() for a in args.amenities.split(",") if a.strip()]
        amenity_ids = utils.parse_amenity_names(names)

    place_type = utils.parse_room_type(args.room_type or "")

    try:
        raw = pyairbnb.search_all(
            check_in=args.check_in,
            check_out=check_out,
            ne_lat=geo["ne_lat"],
            ne_long=geo["ne_lon"],
            sw_lat=geo["sw_lat"],
            sw_long=geo["sw_lon"],
            zoom_value=geo["zoom"],
            price_min=0,
            price_max=0,
            place_type=place_type,
            amenities=amenity_ids,
            free_cancellation=args.free_cancellation,
            adults=args.adults,
            children=args.children,
            infants=args.infants,
            min_bedrooms=args.min_bedrooms,
            min_beds=args.min_beds,
            min_bathrooms=args.min_bathrooms,
            currency=args.currency,
            proxy_url=args.proxy_url,
        )
    except Exception as e:
        print(f"  [!] Search failed for {location}: {e}")
        return location, [], geo

    nights = utils.count_nights(args.check_in, check_out)
    for r in raw:
        r["_nights"] = nights
    filters = {
        "price_min": args.price_min or None,
        "price_max": args.price_max or None,
        "min_rating": args.min_rating,
        "min_reviews": args.min_reviews,
        "max_total": args.max_total,
        "guest_favourite": args.guest_favourite,
        "rare_find": args.rare_find,
        "max_center_km": args.max_center_km,
    }
    filtered = utils.filter_results(raw, geo["center_lat"], geo["center_lon"], filters)

    for r in filtered:
        r["_location"] = location
        r["_check_in"] = args.check_in
        r["_check_out"] = check_out

    return location, filtered, geo


def parse_args():
    p = argparse.ArgumentParser(description="Compare Airbnb prices across multiple cities.")
    p.add_argument("--locations", required=True, help="Comma-separated cities: 'Porto,Seville,Barcelona'")
    p.add_argument("--check-in", required=True)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--check-out")
    g.add_argument("--nights", type=int)
    p.add_argument("--adults", type=int, default=2)
    p.add_argument("--children", type=int, default=0)
    p.add_argument("--infants", type=int, default=0)
    p.add_argument("--pets", type=int, default=0)
    p.add_argument("--currency", default="GBP")
    p.add_argument("--price-min", type=int, default=0)
    p.add_argument("--price-max", type=int, default=0)
    p.add_argument("--max-total", type=float)
    p.add_argument("--min-rating", type=float)
    p.add_argument("--min-reviews", type=int)
    p.add_argument("--min-bedrooms", type=int, default=0)
    p.add_argument("--min-beds", type=int, default=0)
    p.add_argument("--min-bathrooms", type=int, default=0)
    p.add_argument("--room-type")
    p.add_argument("--amenities")
    p.add_argument("--free-cancellation", action="store_true")
    p.add_argument("--guest-favourite", action="store_true")
    p.add_argument("--rare-find", action="store_true")
    p.add_argument("--max-center-km", type=float)
    p.add_argument("--top-per-city", type=int, default=3,
                   help="Best N listings to show per city in summary (default: 3)")
    p.add_argument("--sort-by", default="price",
                   choices=["price", "total", "rating", "reviews", "distance"])
    p.add_argument("--max-results", type=int, default=30,
                   help="Max results across all cities in the combined table")
    p.add_argument("--output-dir", default=".")
    p.add_argument("--proxy-url", default="")
    return p.parse_args()


def main():
    args = parse_args()
    check_out = args.check_out or utils.derive_checkout(args.check_in, args.nights)
    nights = utils.count_nights(args.check_in, check_out)
    locations = [loc.strip() for loc in args.locations.split(",") if loc.strip()]

    print(f"\nMulti-destination Airbnb search")
    print(f"  Destinations: {', '.join(locations)}")
    print(f"  Dates: {args.check_in} → {check_out} ({nights} nights)")
    print(f"  Guests: {args.adults} adults")
    print(f"  Searching {len(locations)} cities in parallel...\n")

    # Parallel search with thread pool (one thread per city)
    all_results: list[dict] = []
    per_city: dict[str, list] = {}

    with ThreadPoolExecutor(max_workers=min(len(locations), 4)) as pool:
        futures = {pool.submit(search_one, loc, args, check_out): loc for loc in locations}
        for future in as_completed(futures):
            loc, results, geo = future.result()
            sorted_city = utils.sort_results(results, args.sort_by)
            per_city[loc] = sorted_city
            all_results.extend(sorted_city)
            sym = utils.CURRENCY_SYMBOLS.get(args.currency, args.currency)
            best_price = utils.get_unit_price(sorted_city[0]) if sorted_city else 0
            print(f"  ✓ {loc}: {len(results)} listings found"
                  + (f" · cheapest {sym}{best_price:.0f}/night" if best_price else ""))

    # ── Per-city best picks ──
    print(f"\n{'='*60}")
    print(f"BEST PICKS PER CITY (top {args.top_per_city})")
    print(f"{'='*60}")
    for loc in locations:
        city_results = per_city.get(loc, [])[:args.top_per_city]
        if not city_results:
            print(f"\n{loc}: no results found")
            continue
        utils.display_results(
            city_results,
            f"{loc}  ·  {args.check_in} → {check_out}  ·  {nights}n",
            args.check_in, check_out, args.currency, location_col=False,
        )

    # ── Combined ranking across all cities ──
    all_sorted = utils.sort_results(all_results, args.sort_by)[:args.max_results]
    print(f"\n{'='*60}")
    print(f"COMBINED RANKING — ALL CITIES")
    print(f"{'='*60}")
    utils.display_results(
        all_sorted,
        f"All cities  ·  {args.check_in} → {check_out}  ·  sorted by {args.sort_by}",
        args.check_in, check_out, args.currency, location_col=True,
    )

    # ── City summary ──
    print("\nCITY SUMMARY (median cheapest listing per city):")
    sym = utils.CURRENCY_SYMBOLS.get(args.currency, args.currency)
    city_summary = []
    for loc in locations:
        city_results = per_city.get(loc, [])
        if city_results:
            prices = [utils.get_unit_price(r) for r in city_results if utils.get_unit_price(r)]
            if prices:
                median_p = sorted(prices)[len(prices) // 2]
                best_p = min(prices)
                city_summary.append((loc, best_p, median_p, len(city_results)))
    city_summary.sort(key=lambda x: x[1])
    for loc, best_p, median_p, count in city_summary:
        print(f"  {loc:<18}  cheapest {sym}{best_p:.0f}/night  "
              f"median {sym}{median_p:.0f}/night  ({count} listings)")

    # ── Winner ──
    if city_summary:
        winner = city_summary[0]
        print(f"\n🏆 Cheapest city: {winner[0]} at {sym}{winner[1]:.0f}/night")

    # ── CSV ──
    out_path = str(Path(args.output_dir) / f"airbnb_multi_{args.check_in}.csv")
    utils.save_csv(all_sorted, out_path, args.check_in, check_out, "multiple", args.currency)


if __name__ == "__main__":
    main()
