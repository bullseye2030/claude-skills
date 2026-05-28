---
name: flight-finder
description: >
  Search Google Flights for cheap UK departures using the fast-flights Python library.
  Trigger this skill whenever the user mentions: finding flights, checking airfares,
  cheap flights, flight prices, "when is the cheapest time to fly", holiday planning,
  city break, beach holiday, ski trip, "feeling lucky" travel, "where can I go for £X",
  split purchase, Ryanair/EasyJet/BA/Virgin fares, comparing airports, "all London airports",
  "any UK airport", long-haul deals, outbound/inbound dates, flexible dates for travel.
  Also trigger for: "check flights from MAN", "flights to Barcelona", "cheapest week in July",
  "is it cheaper to book separately", "morning flight out evening flight back", budget travel.
  Load this skill proactively — if the user is planning any trip from the UK, this skill should be active.
---

# Flight Finder

Find cheap flights from UK airports using Google Flights data (scraped via the `fast-flights` library — no API key needed).

## Quick start: pick the right script

| Situation | Script |
|-----------|--------|
| Single route, specific or ±flex dates | `scripts/search.py` |
| Multiple origins (all London airports) or multiple destinations | `scripts/multi_route.py` |
| "Where can I go?" open destination | `scripts/lucky.py` |
| "Is it cheaper to book separately?" | `scripts/split_compare.py` |

---

## Step 1: Understand what the user wants

Extract these parameters from the conversation before running anything:

**Route**
- `origins` — which airport(s) to fly from. See [UK Airports Reference] below.
- `destinations` — where to go. Specific IATA code(s) or open ("anywhere in Europe", "a beach somewhere")

**Dates**
- `depart_date` — exact date, or a range (depart-from / depart-to)
- `return_date` — exact return, OR derive from `duration` (nights away)
- `date_flex` — how many ±days flexibility wanted (default 0; use 1 unless told otherwise for "flexible" requests)
- `duration` / `duration_min` / `duration_max` — trip length in nights

**Preferences**
- `depart_pref` — time of day for outbound: `morning` (06-12) / `afternoon` (12-17) / `evening` (17-22) / `any`
  - Default to `morning` for long-haul, beach, or ski (maximises day at destination)
  - Default to `any` unless user specifies
- `return_pref` — return departure time preference (use `split_compare.py` to filter both legs independently)
- `max_stops` — `0` for direct only; `None` for any
- `max_price` — budget cap per person in £
- `seat` — `economy` / `premium-economy` / `business` / `first`
- `adults` / `children`

**Special modes**
- `split_compare` — whether to also compare two one-way bookings vs round-trip
- "feeling lucky" — open destination search across a region

---

## Step 2: Check dependencies are installed

```bash
# fast-flights (flight data scraper) + rich (table display)
python3 -c "import fast_flights, rich" 2>&1 || pip install fast-flights rich --break-system-packages

# playwright + chromium (required in UK/EU due to Google GDPR consent redirects)
python3 -c "import playwright" 2>&1 || pip install playwright --break-system-packages
playwright install chromium 2>/dev/null || true
```

**Why playwright?** Google Flights redirects UK/EU IPs to a consent page before serving data. The scripts use `fetch_mode="local"` (playwright headless Chrome) to handle this transparently. Playwright adds ~10-15 seconds per search — use targeted searches (fewer routes, fewer dates) rather than bulk sweeps. Each playwright instance uses ~200MB RAM; cap `--max-workers` at 2-3 to avoid OOM.

---

## Step 3: Run the right script

All scripts live in `scripts/` relative to this SKILL.md. Run them from the skill directory. All output to stdout; warnings/progress to stderr.

### search.py — single route

```bash
# Exact dates, 7 nights, ±1 day flexibility, morning departure
python3 scripts/search.py \
  --from LHR --to BCN \
  --depart-date 2025-08-01 --duration 7 --date-flex 1 \
  --depart-pref morning --max-price 300

# Date range, variable duration
python3 scripts/search.py \
  --from LHR --to JFK \
  --depart-from 2025-08-01 --depart-to 2025-08-31 \
  --duration-min 10 --duration-max 14 \
  --seat economy --adults 2

# One-way
python3 scripts/search.py --from LHR --to DXB --depart-date 2025-12-01
```

Key flags:
```
--from / --to          IATA codes (required)
--depart-date          Exact departure YYYY-MM-DD
--depart-from/to       Date range (picks representative dates automatically)
--return-date          Exact return (creates round-trip)
--duration N           Trip length in nights (calculates return date)
--duration-min/max     Range of acceptable trip lengths
--date-flex N          ±N days around exact dates (try 1 for flexible requests)
--depart-pref          morning / afternoon / evening / red-eye / any
--max-price N          Max price per person
--max-stops N          0 = direct only
--seat                 economy / premium-economy / business / first
--adults / --children  Passenger counts
--top-n                Results to show (default 12)
--output               table (default) or json
```

### multi_route.py — multiple origins or destinations

Use when user wants to check several airports or compare destinations.

```bash
# All London airports → Barcelona, ±1 day around a specific date
python3 scripts/multi_route.py \
  --origins LHR,LGW,STN,LTN,LCY \
  --destinations BCN \
  --depart-date 2025-08-01 --duration 7 --date-flex 1

# Named UK airport group
python3 scripts/multi_route.py \
  --origins-group london --destinations BCN,MAD,CDG,AMS \
  --depart-from 2025-08-01 --depart-to 2025-08-31 \
  --duration-min 5 --duration-max 7 --max-price 400

# One origin → many destinations
python3 scripts/multi_route.py \
  --origins MAN \
  --destinations BCN,MAD,CDG,AMS,FCO,VIE,PRG,LIS \
  --depart-date 2025-09-01 --duration 4 --date-flex 1
```

Key flags (same as search.py, plus):
```
--origins-group        london / scotland / major / all / belfast
--max-requests N       Safety cap on total API calls (default 60)
--sample-dates N       Dates to sample from a range per route (default 4)
```

### lucky.py — open destination ("I'm feeling lucky")

For "where can I go?" planning. Searches many destinations, returns ranked by price.

```bash
# European city break from London airports, 3-5 nights, October, under £300
python3 scripts/lucky.py \
  --origins LHR,LGW,STN,LTN,LCY \
  --regions europe \
  --depart-from 2025-10-01 --depart-to 2025-10-31 \
  --duration-min 3 --duration-max 5 \
  --max-price 300

# Beach holiday, any major UK airport, 7 nights in July, under £600
python3 scripts/lucky.py \
  --origins-group major \
  --regions mediterranean \
  --depart-from 2025-07-01 --depart-to 2025-07-31 \
  --duration 7 --max-price 600

# Anywhere in the world from Manchester, 2 weeks, budget £900
python3 scripts/lucky.py \
  --origins MAN \
  --regions long_haul \
  --depart-from 2026-01-01 --depart-to 2026-01-31 \
  --duration-min 12 --duration-max 16 \
  --max-price 900 --max-stops 1

# Ski trip, any London airport, 7 nights in December
python3 scripts/lucky.py \
  --origins-group london \
  --regions ski \
  --depart-from 2025-12-20 --depart-to 2025-12-27 \
  --duration 7
```

Available `--regions` values (comma-separate for multiple):
```
europe            European cities (Amsterdam, Paris, Barcelona, Rome, etc.)
mediterranean     Beach: Canaries, Balearics, Greek islands, Turkey, Morocco, Egypt
ski               European ski resort airports (Geneva, Innsbruck, etc.)
middle_east       Dubai, Abu Dhabi, Doha, Oman
north_america     USA, Canada, Mexico
caribbean         Barbados, Jamaica, Bahamas, Cuba, Dominican Republic
southeast_asia    Thailand, Bali, Singapore, Vietnam, India
east_asia         Japan, South Korea, Hong Kong, China, Australia, NZ
africa            South Africa, Kenya, Tanzania, Egypt, Morocco, Mauritius
south_america     Brazil, Argentina, Colombia, Peru, Chile
indian_ocean      Maldives, Seychelles, Mauritius, Zanzibar, Sri Lanka

Aliases (expand to multiple regions):
beach             → mediterranean + indian_ocean
sun               → mediterranean
asia              → southeast_asia + east_asia
long_haul         → north_america + caribbean + southeast_asia + east_asia + africa + south_america
world             → everything
```

Key flags (same as multi_route.py, plus):
```
--regions              Comma-separated region keys (required)
--max-destinations N   Cap on destinations per region to keep requests manageable (default 30)
--sample-dates N       Date samples per origin×dest pair (default 3)
```

### split_compare.py — compare split purchase vs round-trip

Searches the outbound and return as separate one-way tickets and compares to round-trip pricing. Often reveals significant savings on budget carriers.

```bash
# Basic comparison
python3 scripts/split_compare.py \
  --from LHR --to JFK \
  --depart-date 2025-08-01 --return-date 2025-08-15

# With time preferences (most useful here — morning out, evening back)
python3 scripts/split_compare.py \
  --from LHR --to BCN \
  --depart-date 2025-08-01 --return-date 2025-08-08 \
  --depart-pref morning --return-pref evening

# Business class comparison
python3 scripts/split_compare.py \
  --from LHR --to DXB \
  --depart-date 2025-11-01 --return-date 2025-11-08 \
  --seat business --adults 2
```

---

## UK Airports Reference

### Named groups (use with `--origins-group`)
```
london    → LHR, LGW, STN, LTN, LCY, SEN
scotland  → EDI, GLA, PIK, ABZ, INV
belfast   → BFS, BHD
major     → LHR, LGW, STN, LTN, LCY, MAN, BHX, EDI, GLA, BRS, NCL
all       → all 28 UK airports in the dataset
```

### Individual airport codes
```
London:      LHR (Heathrow), LGW (Gatwick), STN (Stansted), LTN (Luton),
             LCY (City), SEN (Southend)
England:     MAN (Manchester), BHX (Birmingham), BRS (Bristol),
             NCL (Newcastle), LBA (Leeds Bradford), LPL (Liverpool),
             EMA (East Midlands), SOU (Southampton), EXT (Exeter),
             BOH (Bournemouth), MME (Teesside), DSA (Doncaster Sheffield),
             NWI (Norwich), HUY (Humberside)
Scotland:    EDI (Edinburgh), GLA (Glasgow), PIK (Prestwick), ABZ (Aberdeen), INV (Inverness)
Wales:       CWL (Cardiff)
N. Ireland:  BFS (Belfast Int'l), BHD (Belfast City)
```

---

## Step 4: Present results

After running a script, summarise the key findings:

1. **Cheapest option** — price, airline, dates, departure time, stops
2. **Best value** — the `★ BEST VALUE` flag from Google Flights (their price/quality rating)
3. **Price range** — cheapest to 5th-cheapest to show spread
4. **Any standout savings** — if split purchase saves >£30, highlight it
5. **Date patterns** — if a particular day of week is consistently cheaper, mention it
6. **Booking advice** — note that `current_price_level` (low/typical/high) from Google Flights indicates whether it's a good time to book

If results are empty:
- Suggest relaxing `--max-price`, removing `--max-stops 0`, or widening the date range
- Confirm the IATA codes are correct (common errors: DBX vs DXB for Dubai)
- Note that Google Flights may not have data far in advance (>11 months) or for very niche routes

---

## Combining scripts: common workflows

**"Morning out, evening back, cheapest overall"**
Since round-trip searches only filter outbound time, use split_compare.py to filter both legs:
```bash
python3 scripts/split_compare.py --from LHR --to BCN \
  --depart-date 2025-08-01 --return-date 2025-08-08 \
  --depart-pref morning --return-pref evening
```

**"Find the cheapest week in August for a 7-night Barcelona trip from any London airport"**
```bash
python3 scripts/multi_route.py \
  --origins-group london --destinations BCN \
  --depart-from 2025-08-01 --depart-to 2025-08-31 \
  --duration 7 --date-flex 0 --sample-dates 8
```

**"Surprise me — beach holiday under £400, 7 nights, September from Manchester"**
```bash
python3 scripts/lucky.py \
  --origins MAN --regions mediterranean \
  --depart-from 2025-09-01 --depart-to 2025-09-30 \
  --duration 7 --max-price 400
```

**"Long-haul two-week holiday, any UK airport, January, under £700"**
```bash
python3 scripts/lucky.py \
  --origins-group major --regions long_haul \
  --depart-from 2026-01-01 --depart-to 2026-01-31 \
  --duration-min 12 --duration-max 16 \
  --max-price 700 --max-stops 1 --top-n 25
```

---

## Notes on the library

- **Prices**: Shown as quoted by Google Flights. For round-trips, this is typically the per-person total cost for both legs. For one-ways, it's per person for that leg.
- **Rate limiting**: Google Flights may return empty results if queried too rapidly. The scripts add delays automatically. If you get empty results, wait 30 seconds and retry.
- **Data accuracy**: Prices change frequently. Results are a snapshot — always verify on the airline's website before booking.
- **Airport codes**: Use standard 3-letter IATA codes. Common mistakes: DXB (Dubai), DOH (Doha), BKK (Bangkok), NRT (Tokyo Narita).
- **Far-future dates**: Google Flights typically shows data 6-11 months ahead. Searching more than 11 months out may return no results.
