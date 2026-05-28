---
name: airbnb-finder
description: >
  Search Airbnb for the cheapest and best-value accommodation using the pyairbnb library —
  no API key required. Trigger this skill whenever the user mentions: finding Airbnbs,
  cheap accommodation, where to stay, short-term rental, "best value Airbnb",
  "cheapest place to stay", "Airbnb under £X / under $X", "compare cities for accommodation",
  "flexible dates Airbnb", "feeling lucky" travel accommodation, guest favourite,
  rare find, Airbnb with pool / parking / hot tub / amenities, "how much is an Airbnb in...",
  "is it cheaper to stay in X or Y", minimum bedrooms, entire place, private room.
  Also trigger when the user gives a list of holiday destinations and wants to know where
  accommodation is cheapest, or when planning any trip where they need a place to stay.
  Load proactively — if the user is planning a trip or holiday and hasn't sorted accommodation,
  this skill should be active even if they haven't said "Airbnb" explicitly.
---

# Airbnb Finder

Search Airbnb for cheap stays — one destination, multiple cities to compare, flexible dates,
or full "feeling lucky" mode (best deal across locations AND dates).

## Quick start: pick the right script

| Situation | Script |
|-----------|--------|
| Specific city, specific dates | `scripts/search.py` |
| Compare multiple cities | `scripts/multi_search.py` |
| Flexible check-in/out (±N days) | `scripts/flex_search.py` |
| "Feeling lucky" — best deal anywhere + any dates | `scripts/lucky.py` |

---

## Step 1: Understand the user's intent

Determine **mode** first:

- **Targeted** — destination and dates are known → `search.py`
- **Multi-destination** — list of cities, pick the cheapest → `multi_search.py`
- **Flexible dates** — one destination, willing to shift dates → `flex_search.py`
- **Feeling lucky** — open on both location AND dates → `lucky.py`

Then extract these parameters:

### Route / Destination
- `--location` — single city/area: "Lisbon", "Tuscany", "East London"
- `--locations` — comma-separated list: "Porto,Seville,Granada"

### Dates
- `--check-in` — YYYY-MM-DD (required, or derive from "next Friday", "June 15")
- `--check-out` — YYYY-MM-DD (or derive from `--nights`)
- `--nights` — alternative: number of nights (derive check-out from check-in + nights)
- `--flex-days` — for flex/lucky modes: ±N days to explore around the base dates (default: 1)

### Guests
- `--adults` (default: 2)
- `--children` (default: 0) — under 12
- `--infants` (default: 0) — under 2
- `--pets` (default: 0)

### Smart defaults (apply unless the user says otherwise)
- `--currency GBP`
- `--sort-by price`
- `--max-results 20`
- Mention that results are unfiltered by rating unless the user specifies `--min-rating`

---

## Step 2: Gather parameters efficiently

Only ask for what's missing. A good search needs **location + dates + guests + optional budget**.
Ask for all missing required fields in one message. Optional refinements can be offered
*after* showing the first batch of results.

**Key optional filters** (offer as refinements after first search):

| Flag | What it does |
|------|-------------|
| `--price-max N` | Max price per night |
| `--max-total N` | Max total trip cost |
| `--min-rating N` | Minimum overall rating (e.g. 4.5) |
| `--min-reviews N` | Minimum review count (weeds out new/unproven listings) |
| `--min-bedrooms N` | Minimum number of bedrooms |
| `--min-beds N` | Minimum number of beds |
| `--min-bathrooms N` | Minimum bathrooms |
| `--room-type TYPE` | `entire` / `private` / `shared` / `hotel` |
| `--amenities LIST` | Comma-separated amenity names (see `references/amenities.md`) |
| `--free-cancellation` | Only free-cancellation listings |
| `--guest-favourite` | Only "Guest Favourite" badge listings |
| `--rare-find` | Include / prioritise "Rare Find" badge listings |
| `--max-center-km N` | Max km from city centre (centrality filter) |
| `--proxy-url URL` | HTTP proxy if Airbnb rate-limits |

---

## Step 3: Check dependencies and run

```bash
python3 -c "import pyairbnb, rich, requests" 2>&1 || \
  pip install pyairbnb rich requests --break-system-packages
```

### Single destination
```bash
python3 scripts/search.py \
  --location "Lisbon" \
  --check-in 2025-06-15 \
  --check-out 2025-06-22 \
  --adults 2 \
  --currency GBP \
  --price-max 120 \
  --min-rating 4.3 \
  --guest-favourite \
  --max-results 15
```

### Multi-destination comparison
```bash
python3 scripts/multi_search.py \
  --locations "Porto,Seville,Barcelona,Valencia" \
  --check-in 2025-07-04 \
  --check-out 2025-07-07 \
  --adults 4 \
  --min-bedrooms 2 \
  --currency GBP \
  --sort-by price
```

### Flexible dates (same destination, shift dates ±N days)
```bash
python3 scripts/flex_search.py \
  --location "Amsterdam" \
  --check-in 2025-08-10 \
  --check-out 2025-08-17 \
  --flex-days 3 \
  --adults 2 \
  --currency GBP \
  --price-max 120
```

### Feeling lucky (best deal across multiple cities AND flexible dates)
```bash
python3 scripts/lucky.py \
  --locations "Lisbon,Porto,Seville,Granada,Valencia,Malaga" \
  --check-in 2025-09-05 \
  --check-out 2025-09-12 \
  --flex-days 2 \
  --adults 2 \
  --currency GBP \
  --max-total 700 \
  --min-rating 4.5 \
  --guest-favourite
```

---

## Step 4: Present and refine results

- Show the rich table output in the terminal
- Mention the CSV file path saved alongside it
- **For multi-destination**: call out which city has the best value overall
- **For lucky mode**: lead with "Your best deal is X in Y on dates Z" then show top 5 alternatives
- After showing results, offer to:
  - Tighten filters (rating, reviews, amenities, centrality)
  - Shift dates or flex range
  - Fetch full details for a specific listing (room ID) using `pyairbnb.get_details()`
  - Export results to CSV for side-by-side comparison

---

## Rate limiting notes

Airbnb may throttle rapid requests during multi-destination or large flexible-date searches.
If you get empty results or connection errors:
1. Suggest `--proxy-url http://...` if the user has proxy access
2. Reduce scope (fewer destinations, `--flex-days 1` instead of 3)
3. Re-run — the search hash rotates and a retry often succeeds

Amenity name → ID mapping: see `references/amenities.md`
