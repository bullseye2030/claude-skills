#!/usr/bin/env python3
"""
Single-route flight search with optional date flexibility.

Handles:
  - Exact dates or ±flex-day windows
  - Round-trip (with duration or explicit return date) or one-way
  - Time-of-day preference filtering (morning out / evening back)
  - Budget cap, stop count, seat class, passenger count

Usage examples:
  # Exact one-way
  python3 search.py --from LHR --to BCN --depart-date 2025-08-01

  # Round-trip, 7 nights, ±1 day flexibility
  python3 search.py --from LHR --to BCN --depart-date 2025-08-01 --duration 7 --date-flex 1

  # Explicit return date, morning departure preferred
  python3 search.py --from LHR --to JFK --depart-date 2025-08-01 --return-date 2025-08-15 --depart-pref morning

  # Date range (depart anywhere in a window, 5-7 night stay)
  python3 search.py --from LHR --to BCN --depart-from 2025-08-01 --depart-to 2025-08-14 --duration-min 5 --duration-max 7

  # JSON output for piping to other scripts
  python3 search.py --from LHR --to BCN --depart-date 2025-08-01 --duration 7 --output json
"""
import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Optional, List, Tuple, Dict, Any

sys.path.insert(0, str(Path(__file__).parent))
from utils import (
    parse_price, matches_time_pref, add_days, days_between,
    sample_dates, date_range_list, print_table, format_flight_row
)

try:
    from fast_flights import FlightData, Passengers, get_flights
except ImportError:
    print("ERROR: fast-flights not installed. Run: pip install fast-flights", file=sys.stderr)
    sys.exit(1)


def fetch(
    from_iata: str,
    to_iata: str,
    depart: str,
    ret: Optional[str] = None,
    seat: str = "economy",
    adults: int = 1,
    children: int = 0,
    max_stops: Optional[int] = None,
) -> List[Dict[str, Any]]:
    """Return a list of flight dicts for one (origin, dest, date[, return]) combo."""
    try:
        legs = [FlightData(date=depart, from_airport=from_iata, to_airport=to_iata)]
        trip = "one-way"
        if ret:
            legs.append(FlightData(date=ret, from_airport=to_iata, to_airport=from_iata))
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
                "from": from_iata,
                "to": to_iata,
                "date": depart,
                "return_date": ret,
                "airline": f.name,
                "departure": f.departure,
                "arrival": f.arrival,
                "arrival_day_offset": f.arrival_time_ahead,
                "duration": f.duration,
                "stops": f.stops,
                "delay": f.delay,
                "price": parse_price(f.price),
                "price_raw": f.price,
                "is_best": f.is_best,
                "trip_type": trip,
                "seat": seat,
                "adults": adults,
            })
        return flights
    except Exception as e:
        print(f"  [warn] {from_iata}→{to_iata} {depart}: {e}", file=sys.stderr)
        return []


def build_pairs(
    depart_date: Optional[str],
    depart_from: Optional[str],
    depart_to: Optional[str],
    return_date: Optional[str],
    duration: Optional[int],
    dur_min: Optional[int],
    dur_max: Optional[int],
    date_flex: int,
    sample_n: int = 6,
) -> List[Tuple[str, Optional[str]]]:
    """Build (depart, return_or_None) pairs to search."""
    # Determine outbound dates
    if depart_from and depart_to:
        depart_dates = sample_dates(depart_from, depart_to, n=sample_n)
    elif depart_date:
        depart_dates = [add_days(depart_date, d) for d in range(-date_flex, date_flex + 1)]
    else:
        print("ERROR: Provide --depart-date or --depart-from/--depart-to", file=sys.stderr)
        sys.exit(1)

    # Determine duration bounds
    d_min = dur_min or duration
    d_max = dur_max or duration

    # Build pairs
    pairs: List[Tuple[str, Optional[str]]] = []
    if return_date:
        ret_dates = [add_days(return_date, d) for d in range(-date_flex, date_flex + 1)]
        for dd in depart_dates:
            for rd in ret_dates:
                if days_between(dd, rd) >= 1:
                    pairs.append((dd, rd))
    elif d_min is not None:
        for dd in depart_dates:
            for dur in range(d_min, (d_max or d_min) + 1):
                pairs.append((dd, add_days(dd, dur)))
    else:
        # One-way
        pairs = [(dd, None) for dd in depart_dates]

    return pairs


def main():
    p = argparse.ArgumentParser(description="Search flights: single route, flexible dates.")
    p.add_argument("--from",       dest="origin",       required=True)
    p.add_argument("--to",         dest="dest",         required=True)

    # Date modes: exact date or range
    p.add_argument("--depart-date",  help="Exact departure YYYY-MM-DD")
    p.add_argument("--depart-from",  help="Start of depart range YYYY-MM-DD")
    p.add_argument("--depart-to",    help="End of depart range YYYY-MM-DD")
    p.add_argument("--return-date",  help="Exact return date (round-trip)")
    p.add_argument("--duration",     type=int, help="Trip length in nights")
    p.add_argument("--duration-min", type=int)
    p.add_argument("--duration-max", type=int)
    p.add_argument("--date-flex",    type=int, default=0, help="±days around exact dates (default 0)")
    p.add_argument("--sample-dates", type=int, default=6, help="How many dates to sample from a range")

    # Passengers & cabin
    p.add_argument("--seat",     default="economy", choices=["economy","premium-economy","business","first"])
    p.add_argument("--adults",   type=int, default=1)
    p.add_argument("--children", type=int, default=0)
    p.add_argument("--max-stops", type=int, default=None)

    # Filtering
    p.add_argument("--depart-pref", default="any", help="morning/afternoon/evening/red-eye/any")
    p.add_argument("--max-price",   type=float, default=None, help="Max price to show (per person)")

    # Output
    p.add_argument("--top-n",  type=int, default=12)
    p.add_argument("--output", default="table", choices=["table","json"])

    # Performance
    p.add_argument("--max-workers", type=int, default=3)
    p.add_argument("--delay",       type=float, default=0.8)
    args = p.parse_args()

    pairs = build_pairs(
        args.depart_date, args.depart_from, args.depart_to,
        args.return_date, args.duration, args.duration_min, args.duration_max,
        args.date_flex, args.sample_dates,
    )

    if not pairs:
        print("ERROR: no date combinations generated — check your date arguments.", file=sys.stderr)
        sys.exit(1)

    trip_type = "round-trip" if any(r for _, r in pairs) else "one-way"
    print(
        f"Searching {len(pairs)} combination(s): {args.origin}→{args.dest} ({trip_type})...",
        file=sys.stderr
    )

    all_flights: List[Dict] = []

    def _search(pair: Tuple, idx: int):
        if idx > 0:
            time.sleep(args.delay * min(idx, args.max_workers))
        dd, rd = pair
        return fetch(args.origin, args.dest, dd, rd, args.seat, args.adults, args.children, args.max_stops)

    with ThreadPoolExecutor(max_workers=args.max_workers) as ex:
        futs = {ex.submit(_search, pair, i): pair for i, pair in enumerate(pairs)}
        for fut in as_completed(futs):
            all_flights.extend(fut.result())

    # Apply filters
    if args.depart_pref != "any":
        all_flights = [f for f in all_flights if matches_time_pref(f["departure"], args.depart_pref)]
    if args.max_price is not None:
        all_flights = [f for f in all_flights if f.get("price") is not None and f["price"] <= args.max_price]

    all_flights.sort(key=lambda x: (x.get("price") or float("inf")))

    if args.output == "json":
        print(json.dumps({"total": len(all_flights), "flights": all_flights[:args.top_n]}, indent=2))
    else:
        title = f"{args.origin} → {args.dest}"
        if args.depart_pref != "any":
            title += f"  [{args.depart_pref} departures]"
        if args.max_price:
            title += f"  [≤ £{args.max_price:.0f}]"
        print_table(all_flights, title, args.top_n)

        if all_flights:
            best = all_flights[0]
            print(f"  Cheapest: {best.get('airline')} on {best.get('date')} — {best.get('price_raw','?')}")
            if best.get('return_date'):
                nights = days_between(best['date'], best['return_date'])
                print(f"  Return:   {best['return_date']}  ({nights} nights)")
            print()


if __name__ == "__main__":
    main()
