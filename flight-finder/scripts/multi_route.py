#!/usr/bin/env python3
"""
Multi-origin or multi-destination search.

Checks every combination of (origin × destination × sampled_dates) and
returns results ranked by price. Use this when:
  - Checking all London airports vs a specific destination
  - Checking one origin vs a list of destinations
  - Checking the cheapest airport pairing overall

Usage:
  # All London airports → Barcelona
  python3 multi_route.py --origins LHR,LGW,STN,LTN,LCY --destinations BCN \\
      --depart-date 2025-08-01 --duration 7 --date-flex 1

  # One origin → several destinations
  python3 multi_route.py --origins MAN --destinations BCN,MAD,CDG,AMS,FCO \\
      --depart-from 2025-08-01 --depart-to 2025-08-31 --duration-min 5 --duration-max 7

  # All major UK airports → anywhere in a list
  python3 multi_route.py --origins-group major --destinations BCN,PMI,AGP \\
      --depart-date 2025-07-15 --duration 7 --date-flex 1
"""
import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import List, Optional, Tuple, Dict, Any

sys.path.insert(0, str(Path(__file__).parent))
from utils import (
    parse_price, matches_time_pref, add_days, days_between,
    sample_dates, print_table
)

DATA_DIR = Path(__file__).parent.parent / "data"

try:
    from fast_flights import FlightData, Passengers, get_flights
except ImportError:
    print("ERROR: fast-flights not installed. Run: pip install fast-flights", file=sys.stderr)
    sys.exit(1)

import json as _json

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


def build_tasks(
    origins: List[str],
    destinations: List[str],
    depart_date: Optional[str],
    depart_from: Optional[str],
    depart_to: Optional[str],
    return_date: Optional[str],
    duration: Optional[int],
    dur_min: Optional[int],
    dur_max: Optional[int],
    date_flex: int,
    sample_n: int,
) -> List[Tuple]:
    """Build (origin, dest, depart, return_or_None) tuples."""
    # Outbound dates
    if depart_from and depart_to:
        depart_dates = sample_dates(depart_from, depart_to, n=sample_n)
    elif depart_date:
        depart_dates = [add_days(depart_date, d) for d in range(-date_flex, date_flex + 1)]
    else:
        print("ERROR: Provide --depart-date or --depart-from/--depart-to", file=sys.stderr)
        sys.exit(1)

    d_min = dur_min or duration
    d_max = dur_max or duration

    tasks = []
    for origin in origins:
        for dest in destinations:
            for dd in depart_dates:
                if return_date:
                    ret_dates = [add_days(return_date, d) for d in range(-date_flex, date_flex + 1)]
                    for rd in ret_dates:
                        if days_between(dd, rd) >= 1:
                            tasks.append((origin, dest, dd, rd))
                elif d_min is not None:
                    for dur in range(d_min, (d_max or d_min) + 1):
                        tasks.append((origin, dest, dd, add_days(dd, dur)))
                else:
                    tasks.append((origin, dest, dd, None))
    return tasks


def main():
    p = argparse.ArgumentParser(description="Search multiple origins and/or destinations.")
    # Origins
    p.add_argument("--origins",       help="Comma-separated IATA codes, e.g. LHR,LGW,STN")
    p.add_argument("--origins-group", help="Named UK group: london, scotland, major, all, belfast")
    # Destinations
    p.add_argument("--destinations",  required=True, help="Comma-separated IATA codes, e.g. BCN,MAD")

    # Dates
    p.add_argument("--depart-date")
    p.add_argument("--depart-from")
    p.add_argument("--depart-to")
    p.add_argument("--return-date")
    p.add_argument("--duration",     type=int)
    p.add_argument("--duration-min", type=int)
    p.add_argument("--duration-max", type=int)
    p.add_argument("--date-flex",    type=int, default=0)
    p.add_argument("--sample-dates", type=int, default=4, help="Dates to sample per route from a range")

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

    # Performance — cap total requests to avoid rate-limiting
    p.add_argument("--max-workers",   type=int, default=2)
    p.add_argument("--delay",         type=float, default=0.8)
    p.add_argument("--max-requests",  type=int, default=60, help="Safety cap on API calls")
    args = p.parse_args()

    # Resolve origins
    if args.origins:
        origins = [o.strip().upper() for o in args.origins.split(",")]
    elif args.origins_group:
        groups = load_uk_groups()
        origins = groups.get(args.origins_group)
        if not origins:
            print(f"ERROR: Unknown group '{args.origins_group}'. Choose from: {', '.join(groups.keys())}", file=sys.stderr)
            sys.exit(1)
    else:
        print("ERROR: Provide --origins or --origins-group", file=sys.stderr)
        sys.exit(1)

    destinations = [d.strip().upper() for d in args.destinations.split(",")]
    tasks = build_tasks(
        origins, destinations,
        args.depart_date, args.depart_from, args.depart_to,
        args.return_date, args.duration, args.duration_min, args.duration_max,
        args.date_flex, args.sample_dates,
    )

    if len(tasks) > args.max_requests:
        print(f"  [info] Capping {len(tasks)} tasks to {args.max_requests} to avoid rate-limits.", file=sys.stderr)
        # Evenly sample: keep representative spread across origins & destinations
        step = len(tasks) // args.max_requests
        tasks = tasks[::step][:args.max_requests]

    print(f"Searching {len(tasks)} route/date combination(s)...", file=sys.stderr)

    all_flights: List[Dict] = []

    def _search(task, idx):
        if idx > 0:
            time.sleep(args.delay * (idx % args.max_workers + 1) * 0.3)
        origin, dest, dd, rd = task
        return fetch(origin, dest, dd, rd, args.seat, args.adults, args.children, args.max_stops)

    with ThreadPoolExecutor(max_workers=args.max_workers) as ex:
        futs = {ex.submit(_search, task, i): task for i, task in enumerate(tasks)}
        for fut in as_completed(futs):
            all_flights.extend(fut.result())

    if args.depart_pref != "any":
        all_flights = [f for f in all_flights if matches_time_pref(f["departure"], args.depart_pref)]
    if args.max_price is not None:
        all_flights = [f for f in all_flights if f.get("price") is not None and f["price"] <= args.max_price]

    all_flights.sort(key=lambda x: (x.get("price") or float("inf")))

    if args.output == "json":
        print(json.dumps({"total": len(all_flights), "flights": all_flights[:args.top_n]}, indent=2))
    else:
        orig_str = ",".join(origins) if len(origins) <= 4 else f"{len(origins)} UK airports"
        dest_str = ",".join(destinations) if len(destinations) <= 4 else f"{len(destinations)} destinations"
        print_table(all_flights, f"{orig_str} → {dest_str}", args.top_n)

        if all_flights:
            best = all_flights[0]
            print(f"  Cheapest option: {best['from']} → {best['to']}  |  {best.get('airline')}  |  {best.get('price_raw','?')}")
            if best.get("return_date"):
                nights = days_between(best["date"], best["return_date"])
                print(f"  Dates: {best['date']} → {best['return_date']}  ({nights} nights)")
            print()


if __name__ == "__main__":
    main()
