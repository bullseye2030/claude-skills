#!/usr/bin/env python3
"""
Split-purchase vs round-trip comparison.

Books outbound + return as two separate one-way tickets and compares
the combined price to the cheapest round-trip option. Often cheaper
with low-cost carriers (Ryanair, EasyJet) where return fares aren't
discounted relative to one-ways.

Usage:
  python3 split_compare.py --from LHR --to JFK --depart-date 2025-08-01 --return-date 2025-08-15
  python3 split_compare.py --from LHR --to BCN --depart-date 2025-08-01 --return-date 2025-08-08 --depart-pref morning --return-pref evening
"""
import argparse
import json
import sys
import time
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).parent))
from utils import (
    parse_price, matches_time_pref, days_between, format_flight_row,
    build_google_flights_url, HAS_RICH, console,
)

if HAS_RICH:
    from rich.table import Table
    from rich.text import Text
    from rich import box as rich_box

try:
    from fast_flights import FlightData, Passengers, get_flights
except ImportError:
    print("ERROR: fast-flights not installed. Run: pip install fast-flights", file=sys.stderr)
    sys.exit(1)


def fetch_flights(from_iata, to_iata, date, trip="one-way", return_date=None,
                  seat="economy", adults=1, children=0, max_stops=None):
    legs = [FlightData(date=date, from_airport=from_iata, to_airport=to_iata)]
    if return_date:
        legs.append(FlightData(date=return_date, from_airport=to_iata, to_airport=from_iata))

    result = get_flights(
        flight_data=legs,
        trip=trip,
        passengers=Passengers(adults=adults, children=children),
        seat=seat,
        max_stops=max_stops,
        fetch_mode="local",
    )
    out = []
    for f in result.flights:
        out.append({
            "from": from_iata, "to": to_iata, "date": date, "return_date": return_date,
            "airline": f.name, "departure": f.departure, "arrival": f.arrival,
            "duration": f.duration, "stops": f.stops, "delay": f.delay,
            "price": parse_price(f.price), "price_raw": f.price, "is_best": f.is_best,
        })
    return sorted([f for f in out if f["price"] is not None], key=lambda x: x["price"])


def main():
    p = argparse.ArgumentParser(description="Compare split purchase vs round-trip pricing.")
    p.add_argument("--from",        dest="origin",      required=True)
    p.add_argument("--to",          dest="dest",        required=True)
    p.add_argument("--depart-date", required=True)
    p.add_argument("--return-date", required=True)
    p.add_argument("--seat",        default="economy",  choices=["economy","premium-economy","business","first"])
    p.add_argument("--adults",      type=int, default=1)
    p.add_argument("--children",    type=int, default=0)
    p.add_argument("--max-stops",   type=int, default=None)
    p.add_argument("--depart-pref", default="any",  help="morning/afternoon/evening/any")
    p.add_argument("--return-pref", default="any",  help="morning/afternoon/evening/any")
    p.add_argument("--top-n",       type=int, default=5)
    p.add_argument("--output",      default="table", choices=["table","json"])
    p.add_argument("--delay",       type=float, default=1.2)
    args = p.parse_args()

    nights = days_between(args.depart_date, args.return_date)
    print(f"\nComparing {args.origin}↔{args.dest}  {args.depart_date} → {args.return_date}  ({nights} nights)", file=sys.stderr)

    # 1. Round-trip
    print("Fetching round-trip prices...", file=sys.stderr)
    try:
        rt_flights = fetch_flights(
            args.origin, args.dest, args.depart_date,
            trip="round-trip", return_date=args.return_date,
            seat=args.seat, adults=args.adults, children=args.children, max_stops=args.max_stops,
        )
    except Exception as e:
        print(f"  [warn] round-trip fetch failed: {e}", file=sys.stderr)
        rt_flights = []

    time.sleep(args.delay)

    # 2. Outbound one-way
    print("Fetching outbound one-way prices...", file=sys.stderr)
    try:
        out_flights = fetch_flights(
            args.origin, args.dest, args.depart_date,
            trip="one-way",
            seat=args.seat, adults=args.adults, children=args.children, max_stops=args.max_stops,
        )
    except Exception as e:
        print(f"  [warn] outbound fetch failed: {e}", file=sys.stderr)
        out_flights = []

    time.sleep(args.delay)

    # 3. Return one-way
    print("Fetching return one-way prices...", file=sys.stderr)
    try:
        ret_flights = fetch_flights(
            args.dest, args.origin, args.return_date,
            trip="one-way",
            seat=args.seat, adults=args.adults, children=args.children, max_stops=args.max_stops,
        )
    except Exception as e:
        print(f"  [warn] return fetch failed: {e}", file=sys.stderr)
        ret_flights = []

    # Apply time preferences
    if args.depart_pref != "any":
        out_flights = [f for f in out_flights if matches_time_pref(f["departure"], args.depart_pref)]
    if args.return_pref != "any":
        ret_flights = [f for f in ret_flights if matches_time_pref(f["departure"], args.return_pref)]

    # Find best round-trip
    best_rt = rt_flights[0] if rt_flights else None
    # Find cheapest split combo
    best_out = out_flights[0] if out_flights else None
    best_ret = ret_flights[0] if ret_flights else None

    split_total = None
    if best_out and best_ret:
        split_total = best_out["price"] + best_ret["price"]

    if args.output == "json":
        print(json.dumps({
            "round_trip_best": best_rt,
            "split_outbound_best": best_out,
            "split_return_best": best_ret,
            "split_total": split_total,
            "saving": (best_rt["price"] - split_total) if (best_rt and split_total) else None,
            "recommendation": (
                "SPLIT" if (best_rt and split_total and split_total < best_rt["price"])
                else "ROUND-TRIP" if best_rt
                else "UNKNOWN"
            ),
        }, indent=2))
        return

    def _flight_table(flights_list, title, is_roundtrip=False):
        if not flights_list:
            if HAS_RICH:
                console.print(f"\n[yellow]{title}: No results found.[/yellow]")
            else:
                print(f"\n  {title}:\n    No results found.")
            return
        if HAS_RICH:
            t = Table(title=title, box=rich_box.ROUNDED, show_lines=False,
                      title_style="bold", header_style="bold")
            t.add_column("#", style="dim", width=3, justify="right")
            if is_roundtrip:
                t.add_column("Dates", min_width=22, max_width=24)
            else:
                t.add_column("Date", width=12)
            t.add_column("Airline", min_width=14, max_width=22)
            t.add_column("Dep", width=6)
            t.add_column("Arr", width=6)
            t.add_column("Dur", width=8)
            t.add_column("Stops", width=10)
            t.add_column("Price", justify="right", width=8)
            t.add_column("Link", width=9)
            for i, f in enumerate(flights_list[:args.top_n], 1):
                try:
                    stops_int = int(f.get('stops', 0) or 0)
                except (ValueError, TypeError):
                    stops_int = 1
                stops_str = "Direct" if stops_int == 0 else f"{stops_int} stop{'s' if stops_int > 1 else ''}"
                date_str = f.get('date', '')
                ret_date = f.get('return_date')
                if is_roundtrip and ret_date:
                    date_str += f"→{ret_date}"
                price_val = f.get('price')
                price_str = f"£{price_val:.0f}" if price_val is not None else f.get('price_raw', '?')
                url = build_google_flights_url(
                    f.get('from', ''), f.get('to', ''), f.get('date', ''),
                    ret_date if is_roundtrip else None,
                )
                t.add_row(
                    str(i), date_str, f.get('airline', '?'),
                    f.get('departure', '?'), f.get('arrival', '?'),
                    f.get('duration', '?'), stops_str,
                    Text(price_str, style="bold green" if f.get('is_best') else ""),
                    Text("Search →", style=f"link {url} cyan bold"),
                )
            console.print(t)
        else:
            print(f"\n  {title}:")
            for i, f in enumerate(flights_list[:args.top_n], 1):
                print(f"    {i}. {format_flight_row(f, show_return=is_roundtrip)}")

    depart_label = args.depart_date + (f" | {args.depart_pref}" if args.depart_pref != "any" else "")
    return_label = args.return_date + (f" | {args.return_pref}" if args.return_pref != "any" else "")

    _flight_table(rt_flights,   f"Round-trip: {args.origin} ↔ {args.dest}  ({nights} nights)", is_roundtrip=True)
    _flight_table(out_flights,  f"Split — Outbound one-way  [{depart_label}]", is_roundtrip=False)
    _flight_table(ret_flights,  f"Split — Return one-way  [{return_label}]",  is_roundtrip=False)

    print(f"\n{'='*60}")
    print(f"  VERDICT:")
    if best_rt:
        print(f"    Round-trip cheapest : £{best_rt['price']:.0f}  ({best_rt['airline']}, dep {best_rt['departure']})")
    if split_total:
        print(f"    Split purchase total: £{split_total:.0f}  (£{best_out['price']:.0f} out + £{best_ret['price']:.0f} back)")
        if best_rt:
            saving = best_rt["price"] - split_total
            if saving > 0:
                print(f"    ✅ SPLIT IS CHEAPER by £{saving:.0f} per person!")
            elif saving < 0:
                print(f"    ✅ ROUND-TRIP IS CHEAPER by £{abs(saving):.0f} per person")
            else:
                print(f"    Both options are the same price.")
    elif best_rt:
        print(f"    Could not get one-way prices to compare.")
    print(f"{'='*60}\n")


if __name__ == "__main__":
    main()
