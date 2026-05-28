#!/usr/bin/env python3
"""
Airbnb "Feeling Lucky" search — find the single best deal across multiple cities AND date windows.

Usage:
  python3 lucky.py \
    --locations "Lisbon,Porto,Seville,Granada,Valencia,Malaga" \
    --check-in 2025-09-05 --check-out 2025-09-12 \
    --flex-days 2 --adults 2 --currency GBP --max-total 700 --min-rating 4.5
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


def search_window(location: str, check_in: str, check_out: str, geo: dict, args) -> list[dict]:
    """Search one city × one date window. Returns filtered, annotated results."""
    amenity_ids = []
    if args.amenities:
        names = [a.strip() for a in args.amenities.split(",") if a.strip()]
        amenity_ids = utils.parse_amenity_names(names)

    try:
        raw = pyairbnb.search_all(
            check_in=check_in,
            check_out=check_out,
            ne_lat=geo["ne_lat"],
            ne_long=geo["ne_lon"],
            sw_lat=geo["sw_lat"],
            sw_long=geo["sw_lon"],
            zoom_value=geo["zoom"],
            price_min=0,
            price_max=0,
            place_type=utils.parse_room_type(args.room_type or ""),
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
        print(f"    [!] {location} {check_in}: {e}")
        return []

    window_nights = utils.count_nights(check_in, check_out)
    for r in raw:
        r["_nights"] = window_nights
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
        r["_check_in"] = check_in
        r["_check_out"] = check_out
    return filtered


def parse_args():
    p = argparse.ArgumentParser(
        description="Find the best Airbnb deal across multiple cities and flexible dates.")
    p.add_argument("--locations", required=True,
                   help="Comma-separated cities: 'Lisbon,Porto,Seville'")
    p.add_argument("--check-in", required=True, help="Base check-in YYYY-MM-DD")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--check-out", help="Base check-out YYYY-MM-DD")
    g.add_argument("--nights", type=int, help="Trip duration in nights")
    p.add_argument("--flex-days", type=int, default=1,
                   help="Explore ±N days around base dates (default: 1)")
    p.add_argument("--adults", type=int, default=2)
    p.add_argument("--children", type=int, default=0)
    p.add_argument("--infants", type=int, default=0)
    p.add_argument("--pets", type=int, default=0)
    p.add_argument("--currency", default="GBP")
    p.add_argument("--price-min", type=int, default=0)
    p.add_argument("--price-max", type=int, default=0)
    p.add_argument("--max-total", type=float, help="Max total trip cost")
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
    p.add_argument("--top-n", type=int, default=10,
                   help="Number of top alternatives to show after the winner")
    p.add_argument("--output-dir", default=".")
    p.add_argument("--proxy-url", default="")
    return p.parse_args()


def main():
    args = parse_args()
    base_check_out = args.check_out or utils.derive_checkout(args.check_in, args.nights)
    nights = utils.count_nights(args.check_in, base_check_out)
    locations = [loc.strip() for loc in args.locations.split(",") if loc.strip()]
    date_pairs = utils.generate_date_pairs(args.check_in, base_check_out, args.flex_days)
    sym = utils.CURRENCY_SYMBOLS.get(args.currency, args.currency)

    total_combos = len(locations) * len(date_pairs)
    print(f"\n✈ Feeling Lucky — Airbnb Deal Finder")
    print(f"  Cities: {', '.join(locations)}")
    print(f"  Base dates: {args.check_in} → {base_check_out} ({nights} nights)")
    print(f"  Date flexibility: ±{args.flex_days} day(s) → {len(date_pairs)} windows")
    print(f"  Total combinations to search: {total_combos}")
    if args.max_total:
        print(f"  Budget cap: {sym}{args.max_total:.0f} total")
    print()

    # Step 1: Geocode all cities (sequential, polite)
    geos: dict[str, dict] = {}
    print("Geocoding cities...")
    for loc in locations:
        try:
            geos[loc] = utils.geocode(loc)
            print(f"  ✓ {loc}")
            time.sleep(0.5)
        except Exception as e:
            print(f"  ✗ {loc}: {e}")

    valid_locations = [l for l in locations if l in geos]
    if not valid_locations:
        print("No cities could be geocoded. Exiting.")
        sys.exit(1)

    # Step 2: Search all city × date combos in parallel (bounded concurrency)
    print(f"\nSearching {len(valid_locations)} cities × {len(date_pairs)} date windows...")
    all_results: list[dict] = []

    tasks = [
        (loc, ci, co, geos[loc])
        for loc in valid_locations
        for ci, co in date_pairs
    ]

    # Stagger submissions slightly to avoid hammering Airbnb
    def run_task(task):
        loc, ci, co, geo = task
        results = search_window(loc, ci, co, geo, args)
        return loc, ci, results

    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = []
        for i, task in enumerate(tasks):
            # Small stagger between submissions
            if i > 0 and i % 4 == 0:
                time.sleep(1)
            futures.append(pool.submit(run_task, task))

        completed = 0
        for future in as_completed(futures):
            loc, ci, results = future.result()
            all_results.extend(results)
            completed += 1
            if results:
                best_p = utils.get_unit_price(utils.sort_results(results, "price")[0]) if results else 0
                print(f"  [{completed}/{len(tasks)}] {loc} {ci}: {len(results)} results"
                      + (f" · best {sym}{best_p:.0f}/night" if best_p else ""))
            else:
                print(f"  [{completed}/{len(tasks)}] {loc} {ci}: 0 results")

    if not all_results:
        print("\nNo results found. Try:")
        print("  • Relax --min-rating or --max-total")
        print("  • Reduce --flex-days")
        print("  • Check if Airbnb is rate-limiting (try --proxy-url)")
        return

    # Step 3: Sort and pick winner
    all_sorted = utils.sort_results(all_results, args.sort_by)
    winner = all_sorted[0]
    runner_up = all_sorted[1:args.top_n + 1]

    sym = utils.get_currency_symbol(winner, args.currency)
    winner_name = (winner.get("name") or winner.get("title") or "Listing")
    winner_loc = winner.get("_location", "")
    winner_ci = winner.get("_check_in", args.check_in)
    winner_co = winner.get("_check_out", base_check_out)
    winner_price = utils.get_unit_price(winner)
    winner_total = utils.get_total_price(winner)
    winner_rating = utils.safe_float(winner.get("rating", {}).get("value"))
    winner_reviews = utils.get_review_count(winner)
    winner_url = utils.build_url(winner.get("room_id"), winner_ci, winner_co)
    winner_dist = winner.get("_dist_km")
    winner_badges = utils.badge_icons(winner)

    print(f"\n{'='*60}")
    print(f"🎲 YOUR LUCKY PICK")
    print(f"{'='*60}")
    print(f"  {winner_name}")
    print(f"  📍 {winner_loc}"
          + (f"  ({winner_dist:.1f}km from centre)" if winner_dist else ""))
    print(f"  📅 {winner_ci} → {winner_co} ({nights} nights)")
    print(f"  💰 {sym}{winner_price:.0f}/night · {sym}{winner_total:.0f} total")
    print(f"  ⭐ {winner_rating:.2f} ({winner_reviews} reviews)"
          + (f"  {winner_badges}" if winner_badges else ""))
    print(f"  🔗 {winner_url}")

    # Step 4: Alternatives table
    if runner_up:
        print(f"\n{'='*60}")
        print(f"TOP {len(runner_up)} ALTERNATIVES")
        print(f"{'='*60}")
        utils.display_results(
            runner_up,
            "Alternatives",
            args.check_in, base_check_out, args.currency, location_col=True,
        )

    # Step 5: City summary
    city_bests: dict[str, float] = {}
    for r in all_results:
        loc = r.get("_location", "")
        p = utils.get_unit_price(r)
        if p and (loc not in city_bests or p < city_bests[loc]):
            city_bests[loc] = p

    if city_bests:
        print(f"\nCITY PRICE SUMMARY:")
        for loc, price in sorted(city_bests.items(), key=lambda x: x[1]):
            marker = " ◀ WINNER" if loc == winner_loc else ""
            print(f"  {loc:<18} from {sym}{price:.0f}/night{marker}")

    # Step 6: CSV
    top_all = all_sorted[:50]
    out_path = str(Path(args.output_dir) / f"airbnb_lucky_{args.check_in}.csv")
    utils.save_csv(top_all, out_path, args.check_in, base_check_out, "lucky", args.currency)


if __name__ == "__main__":
    main()
