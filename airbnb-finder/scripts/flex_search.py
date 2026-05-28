#!/usr/bin/env python3
"""
Airbnb flexible-date search — shift check-in/out by ±N days to find the cheapest window.

Usage:
  python3 flex_search.py --location "Amsterdam" \
    --check-in 2025-08-10 --check-out 2025-08-17 --flex-days 3 \
    --adults 2 --price-max 120
"""
import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import utils

try:
    import pyairbnb
except ImportError:
    print("Missing: pip install pyairbnb --break-system-packages")
    sys.exit(1)


def parse_args():
    p = argparse.ArgumentParser(description="Search Airbnb with flexible check-in/out dates.")
    p.add_argument("--location", required=True)
    p.add_argument("--check-in", required=True, help="Base check-in date YYYY-MM-DD")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--check-out", help="Base check-out date YYYY-MM-DD")
    g.add_argument("--nights", type=int, help="Trip duration in nights")
    p.add_argument("--flex-days", type=int, default=1,
                   help="Search ±N days around the base dates (default: 1)")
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
    p.add_argument("--sort-by", default="price",
                   choices=["price", "total", "rating", "reviews", "distance"])
    p.add_argument("--max-results", type=int, default=20,
                   help="Max results in the combined output")
    p.add_argument("--output-dir", default=".")
    p.add_argument("--proxy-url", default="")
    return p.parse_args()


def main():
    args = parse_args()
    base_check_out = args.check_out or utils.derive_checkout(args.check_in, args.nights)
    nights = utils.count_nights(args.check_in, base_check_out)
    date_pairs = utils.generate_date_pairs(args.check_in, base_check_out, args.flex_days)

    print(f"\nFlexible-date Airbnb search: {args.location}")
    print(f"  Base dates: {args.check_in} → {base_check_out} ({nights} nights)")
    print(f"  Flexibility: ±{args.flex_days} day(s) → {len(date_pairs)} date windows to check")

    # Geocode once
    print("\nGeocoding location...")
    try:
        geo = utils.geocode(args.location)
    except Exception as e:
        print(f"Geocoding failed: {e}")
        sys.exit(1)
    print(f"  → {geo['display_name'][:60]}")

    amenity_ids = []
    if args.amenities:
        names = [a.strip() for a in args.amenities.split(",") if a.strip()]
        amenity_ids = utils.parse_amenity_names(names)
    place_type = utils.parse_room_type(args.room_type or "")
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

    all_results: list[dict] = []
    cheapest_per_window: list[tuple[str, str, float, dict]] = []
    sym = utils.CURRENCY_SYMBOLS.get(args.currency, args.currency)

    for i, (ci, co) in enumerate(date_pairs, 1):
        label = "BASE" if (ci == args.check_in and co == base_check_out) else ""
        print(f"\n  [{i}/{len(date_pairs)}] {ci} → {co} {label}")
        try:
            raw = pyairbnb.search_all(
                check_in=ci,
                check_out=co,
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
            print(f"    [!] Failed: {e}")
            if i < len(date_pairs):
                time.sleep(2)
            continue

        window_nights = utils.count_nights(ci, co)
        for r in raw:
            r["_nights"] = window_nights
        filtered = utils.filter_results(raw, geo["center_lat"], geo["center_lon"], filters)
        for r in filtered:
            r["_location"] = args.location
            r["_check_in"] = ci
            r["_check_out"] = co

        sorted_window = utils.sort_results(filtered, args.sort_by)
        if sorted_window:
            best = sorted_window[0]
            best_price = utils.get_unit_price(best)
            cheapest_per_window.append((ci, co, best_price, best))
            print(f"    → {len(filtered)} results · cheapest {sym}{best_price:.0f}/night")
        else:
            print(f"    → 0 results after filtering")

        all_results.extend(sorted_window)
        if i < len(date_pairs):
            time.sleep(1.5)  # polite pacing between Airbnb requests

    if not all_results:
        print("\nNo results found across any date window. Try relaxing your filters.")
        return

    # ── Date-window comparison ──
    cheapest_per_window.sort(key=lambda x: x[2])
    print(f"\n{'='*55}")
    print(f"DATE WINDOW COMPARISON — {args.location}")
    print(f"{'='*55}")
    print(f"{'Dates':<27}  {'Cheapest /night':>14}  {'Vs base':>8}")
    print("-" * 55)
    base_min = next((p for c, o, p, _ in cheapest_per_window
                     if c == args.check_in), None)
    for ci, co, price, _ in cheapest_per_window:
        is_base = (ci == args.check_in and co == base_check_out)
        delta = ""
        if base_min and not is_base and price and base_min:
            diff = price - base_min
            delta = f"+{sym}{diff:.0f}" if diff > 0 else f"{sym}{diff:.0f}"
        marker = " ◀ BASE" if is_base else ""
        print(f"  {ci} → {co}   {sym}{price:>8.0f}/night   {delta:>8}{marker}")

    if cheapest_per_window:
        best_ci, best_co, best_price, _ = cheapest_per_window[0]
        print(f"\n💡 Cheapest window: {best_ci} → {best_co} at {sym}{best_price:.0f}/night")

    # ── Combined results table ──
    all_sorted = utils.sort_results(all_results, args.sort_by)[:args.max_results]
    print(f"\n{'='*55}")
    print(f"TOP {args.max_results} LISTINGS ACROSS ALL DATE WINDOWS")
    print(f"{'='*55}")
    utils.display_results(
        all_sorted,
        f"{args.location}  ·  ±{args.flex_days}d flex  ·  sorted by {args.sort_by}",
        args.check_in, base_check_out, args.currency, location_col=False,
    )

    # ── CSV ──
    out_path = str(Path(args.output_dir) /
                   f"airbnb_{args.location.lower().replace(' ', '_')}_flex{args.flex_days}d_{args.check_in}.csv")
    utils.save_csv(all_sorted, out_path, args.check_in, base_check_out, args.location, args.currency)


if __name__ == "__main__":
    main()
