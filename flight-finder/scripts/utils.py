"""Shared utilities for flight-finder scripts."""
import re
import json
import sys
from datetime import datetime, timedelta
from urllib.parse import urlencode
from typing import Optional, List, Dict, Any

try:
    from rich.console import Console
    from rich.table import Table
    from rich.text import Text
    from rich import box as rich_box
    console = Console()
    HAS_RICH = True
except ImportError:
    HAS_RICH = False


def parse_price(price_str: str) -> Optional[float]:
    """Parse '£89', '$1,234', 'From £89' to float."""
    if not price_str:
        return None
    cleaned = re.sub(r'[^\d.]', '', price_str.replace(',', ''))
    try:
        return float(cleaned) if cleaned else None
    except ValueError:
        return None


def parse_hour(time_str: str) -> Optional[int]:
    """Parse 'HH:MM' or '8:30 AM' to 24h integer."""
    if not time_str:
        return None
    try:
        if 'AM' in time_str.upper() or 'PM' in time_str.upper():
            t = datetime.strptime(time_str.strip(), "%I:%M %p")
            return t.hour
        return int(time_str.split(':')[0])
    except (ValueError, AttributeError, IndexError):
        return None


TIME_WINDOWS = {
    "morning":   (6, 12),    # 06:00-11:59 - good for long-haul, full day arrival
    "afternoon": (12, 17),   # 12:00-16:59
    "evening":   (17, 22),   # 17:00-21:59 - after-work departures, maximize last day
    "red-eye":   None,       # 22:00-05:59
}


def matches_time_pref(time_str: str, pref: str) -> bool:
    """Return True if departure time matches the given preference."""
    if not pref or pref in ("any", ""):
        return True
    hour = parse_hour(time_str)
    if hour is None:
        return True
    if pref == "red-eye":
        return hour >= 22 or hour < 6
    window = TIME_WINDOWS.get(pref)
    if not window:
        return True
    lo, hi = window
    return lo <= hour < hi


def add_days(date_str: str, n: int) -> str:
    """Add n days to a YYYY-MM-DD string."""
    d = datetime.strptime(date_str, "%Y-%m-%d")
    return (d + timedelta(days=n)).strftime("%Y-%m-%d")


def days_between(date1: str, date2: str) -> int:
    """Number of days from date1 to date2."""
    d1 = datetime.strptime(date1, "%Y-%m-%d")
    d2 = datetime.strptime(date2, "%Y-%m-%d")
    return (d2 - d1).days


def date_range_list(start: str, end: str) -> List[str]:
    """All dates between start and end inclusive."""
    dates = []
    current = datetime.strptime(start, "%Y-%m-%d")
    end_dt = datetime.strptime(end, "%Y-%m-%d")
    while current <= end_dt:
        dates.append(current.strftime("%Y-%m-%d"))
        current += timedelta(days=1)
    return dates


def sample_dates(start: str, end: str, n: int = 6, prefer_weekends: bool = True) -> List[str]:
    """Sample n dates from range, preferring Fri/Sat if requested."""
    all_dates = date_range_list(start, end)
    if len(all_dates) <= n:
        return all_dates

    if prefer_weekends:
        weekdays = {d: datetime.strptime(d, "%Y-%m-%d").weekday() for d in all_dates}
        # Fri=4, Sat=5 for departures; Tue=1, Wed=2 for cheapest midweek
        priority = sorted(all_dates, key=lambda d: (0 if weekdays[d] in (4, 5, 1) else 1))
        selected = priority[:n]
    else:
        step = max(1, len(all_dates) // n)
        selected = all_dates[::step][:n]

    return sorted(selected)


def format_price(price: Optional[float], currency: str = "£") -> str:
    if price is None:
        return "n/a"
    return f"{currency}{price:.0f}"


def format_flight_row(f: Dict[str, Any], show_return: bool = True) -> str:
    price = format_price(f.get('price'))
    try:
        stops = int(f.get('stops', 0) or 0)
    except (ValueError, TypeError):
        stops = 1
    stops_str = "Direct" if stops == 0 else f"{stops} stop{'s' if stops > 1 else ''}"
    best = " ★" if f.get('is_best') else ""
    date_part = f.get('date', '')
    if show_return and f.get('return_date'):
        date_part += f"→{f['return_date']}"
    return (
        f"{date_part} | {f.get('from','?')}→{f.get('to','?')} | "
        f"{f.get('airline','?')} | dep {f.get('departure','?')} arr {f.get('arrival','?')} | "
        f"{f.get('duration','?')} | {stops_str} | {price}{best}"
    )


def dedup_flights(flights: List[Dict]) -> List[Dict]:
    """Remove duplicate flights (same airline + departure + from + to + price)."""
    seen = set()
    out = []
    for f in flights:
        key = (f.get('from'), f.get('to'), f.get('date'), f.get('airline'), f.get('departure'), f.get('price'))
        if key not in seen:
            seen.add(key)
            out.append(f)
    return out


def build_google_flights_url(from_iata: str, to_iata: str, depart_date: str,
                             return_date: Optional[str] = None) -> str:
    if return_date:
        q = f"Round trip flights from {from_iata} to {to_iata} {depart_date} return {return_date}"
    else:
        q = f"One way flights from {from_iata} to {to_iata} {depart_date}"
    return f"https://www.google.com/travel/flights?{urlencode({'q': q})}"


def print_table(flights: List[Dict], title: str = "Results", top_n: int = 15):
    flights = dedup_flights(flights)
    if not flights:
        msg = f"\n{title}: No flights found.\n"
        if HAS_RICH:
            console.print(f"\n[yellow]{title}: No flights found.[/yellow]\n")
        else:
            print(msg)
        return

    priced = sorted([f for f in flights if f.get('price') is not None], key=lambda x: x['price'])
    unpriced = [f for f in flights if f.get('price') is None]
    ranked = priced + unpriced

    if HAS_RICH:
        table = Table(title=title, box=rich_box.ROUNDED, show_lines=False,
                      title_style="bold cyan", header_style="bold")
        table.add_column("#", style="dim", width=3, justify="right")
        table.add_column("Date(s)", min_width=22, max_width=24)
        table.add_column("Route", width=9)
        table.add_column("Airline", min_width=14, max_width=22)
        table.add_column("Dep", width=6)
        table.add_column("Arr", width=6)
        table.add_column("Dur", width=8)
        table.add_column("Stops", width=10)
        table.add_column("Price", justify="right", width=8)
        table.add_column("Link", width=9)

        for i, f in enumerate(ranked[:top_n], 1):
            price_val = f.get('price')
            price_str = format_price(price_val)
            try:
                stops_int = int(f.get('stops', 0) or 0)
            except (ValueError, TypeError):
                stops_int = 1
            stops_str = "Direct" if stops_int == 0 else f"{stops_int} stop{'s' if stops_int > 1 else ''}"
            date_str = f.get('date', '')
            if f.get('return_date'):
                date_str += f"→{f['return_date']}"
            route = f"{f.get('from', '?')}→{f.get('to', '?')}"
            url = build_google_flights_url(
                f.get('from', ''), f.get('to', ''), f.get('date', ''), f.get('return_date')
            )
            link_cell = Text("Search →", style=f"link {url} cyan bold")
            price_text = Text(
                price_str + (" ★" if f.get('is_best') else ""),
                style="bold green" if f.get('is_best') else "",
            )
            table.add_row(str(i), date_str, route, f.get('airline', '?'),
                          f.get('departure', '?'), f.get('arrival', '?'),
                          f.get('duration', '?'), stops_str, price_text, link_cell)

        console.print(table)
        if len(ranked) > top_n:
            console.print(f"[dim]  ... {len(ranked) - top_n} more results omitted[/dim]")
    else:
        print(f"\n{'='*90}")
        print(f"  {title}  —  {len(ranked)} result(s) found, showing top {min(top_n, len(ranked))}")
        print(f"{'='*90}")
        for i, f in enumerate(ranked[:top_n], 1):
            print(f"  {i:3d}. {format_flight_row(f)}")
        if len(ranked) > top_n:
            print(f"       ... {len(ranked)-top_n} more results omitted")
        print(f"{'='*90}\n")
