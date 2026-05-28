#!/usr/bin/env python3
"""
Airbnb single-destination search.

Usage:
  python3 search.py --location "Lisbon" --check-in 2025-06-15 --check-out 2025-06-22
  python3 search.py --location "Tuscany" --check-in 2025-07-01 --nights 7 --adults 4 --min-bedrooms 2
"""
import argparse
import sys
import time
from pathlib import Path

# Allow running from any directory
sys.path.insert(0, str(Path(__file__).parent))
import utils

try:
    import pyairbnb
except ImportError:
    print("Missing: pip install pyairbnb --break-system-packages")
    sys.exit(1)


def parse_args():
    p = argparse.ArgumentParser(description="Search Airbnb for a single destination.")
    # Route
    p.add_argument("--location", required=True, help="City or area to search (e.g. 'Lisbon', 'Lake District')")
    # Dates
    p.add_argument("--check-in", required=True, help="Check-in date YYYY-MM-DD")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--check-out", help="Check-out date YYYY-MM-DD")
    g.add_argument("--nights", type=int, help="Number of nights (derives check-out)")
    # Guests
    p.add_argument("--adults", type=int, default=2)
    p.add_argument("--children", type=int, default=0)
    p.add_argument("--infants", type=int, default=0)
    p.add_argument("--pets", type=int, default=0)
    # Currency
    p.add_argument("--currency", default="GBP")
    # Price filters (applied at API level)
    p.add_argument("--price-min", type=int, default=0, help="Min price per night")
    p.add_argument("--price-max", type=int, default=0, help="Max price per night (0 = no limit)")
    # Post-search filters
    p.add_argument("--max-total", type=float, help="Max total trip cost")
    p.add_argument("--min-rating", type=float, help="Min overall rating (e.g. 4.5)")
    p.add_argument("--min-reviews", type=int, help="Min number of reviews")
    p.add_argument("--min-bedrooms", type=int, default=0)
    p.add_argument("--min-beds", type=int, default=0)
    p.add_argument("--min-bathrooms", type=int, default=0)
    p.add_argument("--room-type", help="entire / private / shared / hotel")
    p.add_argument("--amenities", help="Comma-separated amenity names (e.g. 'pool,wifi,kitchen')")
    p.add_argument("--free-cancellation", action="store_true")
    p.add_argument("--guest-favourite", action="store_true", help="Only Guest Favourite listings")
    p.add_argument("--rare-find", action="store_true", help="Only Rare Find listings")
    p.add_argument("--max-center-km", type=float, help="Max km from city centre")
    # Output
    p.add_argument("--sort-by", default="price",
                   choices=["price", "total", "rating", "reviews", "distance"],
                   help="Sort order for results")
    p.add_argument("--max-results", type=int, default=20)
    p.add_argument("--output-dir", default=".", help="Directory to save CSV results")
    p.add_argument("--proxy-url", default="", help="HTTP proxy URL (if rate-limited)")
    return p.parse_args()


def main():
    args = parse_args()

    check_out = args.check_out or utils.derive_checkout(args.check_in, args.nights)
    nights = utils.count_nights(args.check_in, check_out)

    print(f"\nSearching Airbnb: {args.location}")
    print(f"  Dates: {args.check_in} → {check_out} ({nights} nights)")
    print(f"  Guests: {args.adults} adults"
          + (f", {args.children} children" if args.children else "")
          + (f", {args.infants} infants" if args.infants else "")
          + (f", {args.pets} pets" if args.pets else ""))
    print(f"  Currency: {args.currency}")
    if args.price_max:
        print(f"  Price cap: {utils.CURRENCY_SYMBOLS.get(args.currency, args.currency)}{args.price_max}/night")

    # 1. Geocode
    print("\nGeocoding location...")
    try:
        geo = utils.geocode(args.location)
    except Exception as e:
        print(f"Geocoding failed: {e}")
        sys.exit(1)
    print(f"  → {geo['display_name'][:60]}")
    print(f"  → Bounding box (zoom {geo['zoom']}): "
          f"SW({geo['sw_lat']:.3f},{geo['sw_lon']:.3f}) "
          f"NE({geo['ne_lat']:.3f},{geo['ne_lon']:.3f})")

    # 2. Amenities
    amenity_ids = []
    if args.amenities:
        names = [a.strip() for a in args.amenities.split(",") if a.strip()]
        amenity_ids = utils.parse_amenity_names(names)

    # 3. Room type
    place_type = utils.parse_room_type(args.room_type or "")

    # 4. Fetch results from Airbnb
    print("\nFetching results from Airbnb...")
    try:
        results = pyairbnb.search_all(
            check_in=args.check_in,
            check_out=check_out,
            ne_lat=geo["ne_lat"],
            ne_long=geo["ne_lon"],
            sw_lat=geo["sw_lat"],
            sw_long=geo["sw_lon"],
            zoom_value=geo["zoom"],
            # price_min/price_max intentionally omitted: Airbnb's server-side price
            # filter returns 0 results. Applied post-fetch via filters dict instead.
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
        print(f"Search failed: {e}")
        print("Tip: try --proxy-url or reduce the search scope.")
        sys.exit(1)

    print(f"  → {len(results)} raw results returned")

    # 5. Post-search filters (price_min/max applied here, not in API call)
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
    # Annotate nights on each result so get_unit_price() can handle qualifier=='total'
    for r in results:
        r["_nights"] = nights
    filtered = utils.filter_results(results, geo["center_lat"], geo["center_lon"], filters)
    print(f"  → {len(filtered)} results after filtering")

    # 6. Sort and trim
    sorted_results = utils.sort_results(filtered, args.sort_by)[:args.max_results]

    # Tag with location info for display/CSV
    for r in sorted_results:
        r.setdefault("_location", args.location)
        r.setdefault("_check_in", args.check_in)
        r.setdefault("_check_out", check_out)

    # 7. Display
    title = (f"Airbnb: {args.location}  ·  {args.check_in} → {check_out}  ·  "
             f"{args.adults} adults  ·  {nights} nights")
    utils.display_results(sorted_results, title, args.check_in, check_out, args.currency)

    # 8. Save CSV
    out_path = str(Path(args.output_dir) / f"airbnb_{args.location.lower().replace(' ', '_')}_{args.check_in}.csv")
    utils.save_csv(sorted_results, out_path, args.check_in, check_out, args.location, args.currency)

    # 9. Summary line
    if sorted_results:
        best = sorted_results[0]
        sym = utils.get_currency_symbol(best, args.currency)
        unit = utils.get_unit_price(best)
        total = utils.get_total_price(best)
        print(f"\nBest deal: {(best.get('name') or best.get('title', ''))[:50]}")
        print(f"  {sym}{unit:.0f}/night · {sym}{total:.0f} total · "
              f"★{utils.safe_float(best.get('rating', {}).get('value')):.2f} · "
              f"{utils.get_review_count(best)} reviews")
        print(f"  {utils.build_url(best.get('room_id'), args.check_in, check_out)}")


if __name__ == "__main__":
    main()
