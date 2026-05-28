#!/usr/bin/env python3
"""
"I'm feeling lucky" — open-destination search.

Searches flights from specified UK origins to a curated list of
destinations filtered by region/category, returns cheapest options
sorted by price. Great for "where can I go for under £X?" planning.

Usage:
  # Cheapest European city break from London airports, any week in October
  python3 lucky.py --origins LHR,LGW,STN --regions europe \\
      --depart-from 2025-10-01 --depart-to 2025-10-31 \\
      --duration-min 3 --duration-max 5 --max-price 300

  # Anywhere in the world from Manchester, 10-14 nights, budget £800
  python3 lucky.py --origins MAN --regions world \\
      --depart-from 2025-12-01 --depart-to 2025-12-31 \\
      --duration-min 10 --duration-max 14 --max-price 800

  # Beach holiday, all major UK airports, 7 nights in July
  python3 lucky.py --origins-group major --regions mediterranean \\
      --depart-from 2025-07-01 --depart-to 2025-07-31 --duration 7

  # Multiple regions
  python3 lucky.py --origins LHR --regions europe,ski --depart-date 2025-12-20 --duration 7
"""
import argparse
import json
import sys
import time
import random
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import List, Optional, Dict, Any

sys.path.insert(0, str(Path(__file__).parent))
from utils import (
    parse_price, matches_time_pref, add_days, days_between,
    sample_dates, date_range_list, print_table, build_google_flights_url,
    HAS_RICH, console,
)

DATA_DIR = Path(__file__).parent.parent / "data"

try:
    from fast_flights import FlightData, Passengers, get_flights
except ImportError:
    print("ERROR: fast-flights not installed. Run: pip install fast-flights", file=sys.stderr)
    sys.exit(1)

import json as _json

if HAS_RICH:
    from rich.table import Table
    from rich.text import Text
    from rich import box as rich_box


def load_destinations(region_keys: List[str]) -> List[Dict]:
    with open(DATA_DIR / "destinations.json") as f:
        data = _json.load(f)

    regions = data["regions"]
    aliases = data.get("aliases", {})

    # Expand aliases
    expanded = []
    for key in region_keys:
        key = key.lower()
        if key in aliases:
            expanded.extend(aliases[key])
        else:
            expanded.append(key)

    seen = set()
    result = []
    for key in expanded:
        if key in regions:
            for airport in regions[key]["airports"]:
                if airport["code"] not in seen:
                    seen.add(airport["code"])
                    result.append({**airport, "region": key})
    return result


def load_uk_groups() -> Dict[str, List[str]]:
    try:
        with open(DATA_DIR / "uk_airports.json") as f:
            return _json.load(f)["groups"]
    except Exception:
        return {}


def fetch(origin, dest, depart, ret=None, seat="economy", adults=1, children=0, max_stops=None):
    try:
        legs = [FlightData(date=depart, from_airport=origin, to_airport=dest)]
        trip = "one-way"
        if ret:
            legs.append(FlightData(date=ret, from_airport=dest, to_airport=origin))
            trip = "round-trip"
        result = get_flights(
            flight_data=legs,
            trip=trip,
            passengers=Passengers(adults=adults, children=children),
            seat=seat,
            max_stops=max_stops,
            fetch_mode="local",
        )
        flights = []
        for f in result.flights:
            flights.append({
                "from": origin, "to": dest, "date": depart, "return_date": ret,
                "airline": f.name, "departure": f.departure, "arrival": f.arrival,
                "duration": f.duration, "stops": f.stops,
                "price": parse_price(f.price), "price_raw": f.price, "is_best": f.is_best,
                "trip_type": trip,
            })
        return flights
    except Exception as e:
        print(f"  [warn] {origin}→{dest} {depart}: {e}", file=sys.stderr)
        return []


def main():
    p = argparse.ArgumentParser(description="Open-destination 'feeling lucky' flight search.")
    # Origins
    p.add_argument("--origins",       help="Comma-separated IATA codes, e.g. LHR,LGW,STN")
    p.add_argument("--origins-group", help="UK group: london, scotland, major, all, belfast")

    # Regions to search
    p.add_argument("--regions", required=True,
                   help="Comma-separated region keys. Options: europe, mediterranean, ski, "
                        "middle_east, north_america, caribbean, southeast_asia, east_asia, "
                        "africa, south_america, indian_ocean, beach, sun, asia, long_haul, world")

    # Dates
    p.add_argument("--depart-date")
    p.add_argument("--depart-from")
    p.add_argument("--depart-to")
    p.add_argument("--duration",     type=int, help="Exact nights")
    p.add_argument("--duration-min", type=int)
    p.add_argument("--duration-max", type=int)

    # Passengers & cabin
    p.add_argument("--seat",     default="economy", choices=["economy","premium-economy","business","first"])
    p.add_argument("--adults",   type=int, default=1)
    p.add_argument("--children", type=int, default=0)
    p.add_argument("--max-stops", type=int, default=None)

    # Filtering
    p.add_argument("--depart-pref", default="any")
    p.add_argument("--max-price",   type=float, default=None)

    # Output
    p.add_argument("--top-n",  type=int, default=20)
    p.add_argument("--output", default="table", choices=["table","json"])

    # Performance — lucky searches can involve many routes
    p.add_argument("--max-workers",     type=int, default=2)
    p.add_argument("--delay",           type=float, default=0.6)
    p.add_argument("--max-requests",    type=int, default=80,  help="Safety cap on total API calls")
    p.add_argument("--sample-dates",    type=int, default=3,   help="Date samples per origin×dest route")
    p.add_argument("--max-destinations",type=int, default=30,  help="Cap destinations per region")
    args = p.parse_args()

    # Resolve origins
    if args.origins:
        origins = [o.strip().upper() for o in args.origins.split(",")]
    elif args.origins_group:
        groups = load_uk_groups()
        origins = groups.get(args.origins_group)
        if not origins:
            print(f"ERROR: Unknown group '{args.origins_group}'.", file=sys.stderr)
            sys.exit(1)
    else:
        print("ERROR: Provide --origins or --origins-group", file=sys.stderr)
        sys.exit(1)

    # Load destinations
    region_keys = [r.strip() for r in args.regions.split(",")]
    dest_list = load_destinations(region_keys)

    if not dest_list:
        print(f"ERROR: No destinations found for regions: {args.regions}", file=sys.stderr)
        print(f"Valid region keys: europe, mediterranean, ski, middle_east, north_america, "
              f"caribbean, southeast_asia, east_asia, africa, south_america, indian_ocean, "
              f"beach, sun, asia, long_haul, world", file=sys.stderr)
        sys.exit(1)

    # Cap destinations to keep requests manageable
    if len(dest_list) > args.max_destinations:
        random.shuffle(dest_list)
        dest_list = dest_list[:args.max_destinations]

    # Duration
    d_min = args.duration_min or args.duration
    d_max = args.duration_max or args.duration
    mid_duration = None
    if d_min is not None:
        mid_duration = (d_min + (d_max or d_min)) // 2

    # Outbound dates
    if args.depart_from and args.depart_to:
        depart_dates = sample_dates(args.depart_from, args.depart_to, n=args.sample_dates)
    elif args.depart_date:
        depart_dates = [args.depart_date]
    else:
        print("ERROR: Provide --depart-date or --depart-from/--depart-to", file=sys.stderr)
        sys.exit(1)

    # Build task list
    tasks = []
    for origin in origins:
        for dest_info in dest_list:
            dest = dest_info["code"]
            for dd in depart_dates:
                rd = add_days(dd, mid_duration) if mid_duration else None
                tasks.append((origin, dest, dd, rd, dest_info))

    if len(tasks) > args.max_requests:
        print(f"  [info] {len(tasks)} combinations → capping to {args.max_requests}", file=sys.stderr)
        random.shuffle(tasks)
        tasks = tasks[:args.max_requests]

    print(
        f"Feeling lucky! Searching {len(tasks)} route/date combos "
        f"({len(origins)} origin(s) × {len(dest_list)} destination(s))...",
        file=sys.stderr
    )

    all_flights: List[Dict] = []

    def _search(task, idx):
        if idx > 0:
            time.sleep(args.delay * (idx % args.max_workers) * 0.4)
        origin, dest, dd, rd, dest_info = task
        flights = fetch(origin, dest, dd, rd, args.seat, args.adults, args.children, args.max_stops)
        # Annotate with destination metadata
        for f in flights:
            f["dest_name"] = dest_info.get("name", dest)
            f["dest_country"] = dest_info.get("country", "")
            f["dest_region"] = dest_info.get("region", "")
        return flights

    with ThreadPoolExecutor(max_workers=args.max_workers) as ex:
        futs = {ex.submit(_search, task, i): task for i, task in enumerate(tasks)}
        for fut in as_completed(futs):
            all_flights.extend(fut.result())

    # Filter
    if args.depart_pref != "any":
        all_flights = [f for f in all_flights if matches_time_pref(f["departure"], args.depart_pref)]
    if args.max_price is not None:
        all_flights = [f for f in all_flights if f.get("price") is not None and f["price"] <= args.max_price]

    # Sort by price
    all_flights.sort(key=lambda x: (x.get("price") or float("inf")))

    if args.output == "json":
        print(json.dumps({"total": len(all_flights), "flights": all_flights[:args.top_n]}, indent=2))
        return

    # Table output with destination label
    if not all_flights:
        print(f"\nNo flights found. Try relaxing --max-price, --max-stops, or widening the date range.\n")
        return

    orig_str = ",".join(origins) if len(origins) <= 3 else f"{len(origins)} UK airports"
    shown = all_flights[:args.top_n]

    if HAS_RICH:
        table = Table(
            title=f"Feeling Lucky — {orig_str} → {args.regions.upper()}",
            box=rich_box.ROUNDED, show_lines=False,
            title_style="bold cyan", header_style="bold",
        )
        table.add_column("#", style="dim", width=3, justify="right")
        table.add_column("Date(s)", min_width=22, max_width=24)
        table.add_column("Route", width=9)
        table.add_column("Destination", min_width=20, max_width=30)
        table.add_column("Airline", min_width=14, max_width=22)
        table.add_column("Dep", width=6)
        table.add_column("Dur", width=8)
        table.add_column("Stops", width=10)
        table.add_column("Price", justify="right", width=8)
        table.add_column("Link", width=9)

        for i, f in enumerate(shown, 1):
            try:
                stops_int = int(f.get('stops', 0) or 0)
            except (ValueError, TypeError):
                stops_int = 1
            stops_str = "Direct" if stops_int == 0 else f"{stops_int} stop{'s' if stops_int > 1 else ''}"
            date_str = f.get('date', '')
            if f.get('return_date'):
                date_str += f"→{f['return_date']}"
            dest_label = f"{f.get('dest_name', f.get('to', '?'))} ({f.get('dest_country', '')})"
            url = build_google_flights_url(
                f.get('from', ''), f.get('to', ''), f.get('date', ''), f.get('return_date')
            )
            price_val = f.get('price')
            price_str = f"£{price_val:.0f}" if price_val is not None else f.get('price_raw', '?')
            table.add_row(
                str(i),
                date_str,
                f"{f.get('from', '?')}→{f.get('to', '?')}",
                dest_label,
                f.get('airline', '?'),
                f.get('departure', '?'),
                f.get('duration', '?'),
                stops_str,
                Text(price_str, style="bold green" if f.get('is_best') else ""),
                Text("Search →", style=f"link {url} cyan bold"),
            )
        console.print(table)
        if len(all_flights) > args.top_n:
            console.print(f"[dim]  ... {len(all_flights) - args.top_n} more results omitted[/dim]")
    else:
        print(f"\n{'='*90}")
        print(f"  FEELING LUCKY — {orig_str} → {args.regions.upper()}")
        print(f"  {len(all_flights)} results found. Showing top {min(args.top_n, len(all_flights))} by price.")
        print(f"{'='*90}")
        for i, f in enumerate(shown, 1):
            dest_label = f"{f.get('dest_name','?')} ({f.get('dest_country','')})"
            price = f.get('price_raw', '?')
            airline = f.get('airline', '?')
            dep = f.get('departure', '?')
            dur = f.get('duration', '?')
            stops = "Direct" if f.get('stops', 0) == 0 else f"{f['stops']} stop(s)"
            date = f.get('date', '')
            ret = f.get('return_date', '')
            dates = f"{date}→{ret}" if ret else date
            print(f"  {i:3d}. {dates:23s} | {f['from']}→{f['to']:4s} | {dest_label:30s} | {airline:20s} | dep {dep} | {dur:7s} | {stops:10s} | {price}")
        print(f"{'='*90}")

    print()

    # Summary: unique destinations found
    seen_dests = {}
    for f in all_flights:
        key = f["to"]
        if key not in seen_dests:
            seen_dests[key] = f
    print(f"  Unique destinations in results: {', '.join(seen_dests.keys())}")
    print()


if __name__ == "__main__":
    main()
