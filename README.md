# Claude Code Travel Skills

Two Claude Code skills for travel planning — no API keys, no subscription costs:

| Skill | What it does | Library used |
|-------|-------------|--------------|
| **Flight Finder** | Searches Google Flights for cheap UK departures | [`fast-flights`](https://github.com/AWeirdDev/flights) |
| **Airbnb Finder** | Searches Airbnb for stays across one or many destinations | [`pyairbnb`](https://github.com/johnbalvin/pyairbnb) |

Both work by calling unofficial scraping libraries under the hood. That's what makes them free — and also what makes them occasionally brittle.

---

## Prerequisites

- [Claude Code](https://claude.ai/code) installed
- Python 3.10 or newer
- ~300 MB of disk space for the Playwright browser (Flight Finder only)

---

## Installation

### 1. Clone this repository

```bash
git clone https://github.com/bullseye2030/claude-skills ~/claude-skills
```

Put it wherever you keep your Claude Code files.

### 2. Register the skills with Claude Code

Each skill is a folder containing a `SKILL.md` file. Claude Code needs to know where to find them. The exact configuration varies by Claude Code version — the easiest approach is to ask Claude itself:

> "How do I add a skills directory to Claude Code?"

Or check the [Claude Code documentation](https://docs.anthropic.com/en/docs/claude-code).

### 3. Install Python dependencies

Using a virtual environment is recommended:

```bash
cd ~/claude-skills
python3 -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 4. Install the Playwright browser (Flight Finder only)

Google Flights redirects UK/EU IPs to a cookie consent page before serving data. Playwright handles this with a headless browser, but you need to download Chromium once:

```bash
playwright install chromium
```

This downloads around 280 MB. You only need to do it once.

---

## Usage

Just talk to Claude naturally. The skills activate automatically.

**Airbnb examples:**

- *"Find me a flat in Lisbon for June 15–22, 2 adults, max £100/night, guest favourite only"*
- *"Compare Porto, Seville, and Valencia for a long weekend in August — 4 of us, need 2 bedrooms"*
- *"I'm flexible on dates and destination — find me the best deal in southern Spain, budget £400 total for 5 nights"*

**Flight examples:**

- *"Cheap flights from London airports to Barcelona in August, 7 nights, under £300 return"*
- *"Where can I go for a beach holiday under £400 from Manchester in September? 7 nights"*
- *"Is it cheaper to book my LHR → JFK flights as two one-ways or a round trip?"*
- *"Check all major UK airports for a ski trip in December, 7 nights, any Alpine resort"*

Claude picks the right script for the job, runs it in your terminal, and summarises the output.

---

## What each script does

### Airbnb Finder (`airbnb-finder/scripts/`)

| Script | Use when… |
|--------|-----------|
| `search.py` | You know the city and dates |
| `multi_search.py` | You want to compare several cities side-by-side |
| `flex_search.py` | You have a destination but can shift dates by a few days |
| `lucky.py` | You're open on both destination and dates — find the best deal anywhere |

Results are printed as a table and saved as a CSV alongside the script.

### Flight Finder (`flight-finder/scripts/`)

| Script | Use when… |
|--------|-----------|
| `search.py` | Single route, exact or ±flex dates |
| `multi_route.py` | Multiple origins (all London airports) or multiple destinations |
| `lucky.py` | Open destination — "where can I go for under £X?" |
| `split_compare.py` | You want to know if booking two one-ways beats a round-trip |

---

## Known limitations

These skills work well in practice but have genuine rough edges. Worth knowing before you trust a result:

### Both skills

**Unofficial scrapers — they will eventually break.** `pyairbnb` and `fast-flights` reverse-engineer Airbnb and Google Flights respectively. When those services update their internals, the libraries stop working. If searches suddenly return nothing or throw errors, check for library updates (`pip install --upgrade pyairbnb fast-flights`).

**UK/GBP defaults throughout.** The scripts default to `--currency GBP` and UK departure airports. If you're not in the UK, override `--currency` (e.g. `EUR`, `USD`) and specify your own origin airports. The skill prompts are also written from a UK traveller's perspective.

**Python 3.10+ required.** The scripts use newer type hint syntax (`dict[str, int]` rather than `Dict[str, int]`).

### Airbnb Finder

**Total price is usually blank.** The `Total` column in results is frequently empty — pyairbnb doesn't reliably return it from bulk search results. The per-night price is accurate. For the exact total including cleaning fees, check the listing directly on Airbnb.

**Rate limiting is common.** Airbnb throttles rapid requests, especially during multi-city and lucky searches. If you get empty results unexpectedly, wait 30 seconds and retry. For heavy use, try `--proxy-url http://...` if you have proxy access.

**Amenity filters can silently fail.** Airbnb's API sometimes ignores amenity filters or returns listings that don't have the amenity confirmed. If results seem off with `--amenities`, try without it and filter manually.

**Geocoding is approximate.** Location lookup uses OpenStreetMap (Nominatim). Vague or hyperlocal names may not resolve well. If geocoding fails, try a broader name — "Lake District" rather than "Langdale".

**The `min_bedrooms` filter is hit-or-miss.** It's sent to Airbnb's API, but Airbnb sometimes uses a different schema for this field internally. Check bedroom counts in the listing before booking.

### Flight Finder

**It's slow.** Playwright launches a full headless Chrome browser per search. Each request takes 10–15 seconds. A lucky-mode search across multiple regions and dates can take several minutes. The script will get there — just be patient and don't interrupt it.

**Memory usage.** Each Playwright instance uses ~200 MB of RAM. The scripts default to 2–3 parallel workers to stay safe. If you see OOM errors or crashes, reduce `--max-workers` to 1.

**Rate limiting on heavy searches.** Google Flights may silently return empty results when queried too quickly. In lucky and multi-route modes, the scripts stagger requests automatically, but you may still hit limits. Retry after 30–60 seconds.

**No data far in the future.** Google Flights typically shows availability 6–11 months ahead. Searching beyond 11 months usually returns nothing — this is a Google Flights limitation, not a bug.

**Prices change constantly.** Results are a snapshot at search time. Always verify on the airline's website before booking.

**Not all routes appear.** Some budget carrier routes (particularly Ryanair point-to-point) don't appear on Google Flights. Use the airline's own website to check those.

**The split-purchase verdict always shows `£`.** In `split_compare.py`, the final "VERDICT" section is hardcoded to `£` regardless of the `--seat` or `--currency` you pass. The numbers are correct; only the symbol is wrong if you're using another currency.

---

## Troubleshooting

**Empty results / "No flights found"**
→ Relax your filters — remove `--max-price`, set `--max-stops` to 1, or widen the date range. For Airbnb, try fewer locations or a higher `--price-max`.

**Playwright errors / `playwright: command not found`**
→ Install Playwright first: `pip install playwright && playwright install chromium`

**`ModuleNotFoundError: No module named 'pyairbnb'` or similar**
→ Your virtual environment probably isn't active. Run `source .venv/bin/activate` and try again.

**Airbnb geocoding fails for my location**
→ Try a different spelling or a more well-known nearby place. "Tuscany" works better than "Chianti Hills".

**`--break-system-packages` appearing in Claude's install commands**
→ Harmless — this flag only matters on system Python installs (Debian, Ubuntu, Arch). If you're in a virtual environment, it has no effect.

**"Rate limited" / empty results on multi-search**
→ Reduce the number of destinations or flex days, wait a minute, and retry. The scraping libraries don't have official API access so rate limits are a fact of life.

---

## Project structure

```
airbnb-finder/
  SKILL.md               # Claude reads this to understand the skill
  scripts/
    search.py            # Single destination
    multi_search.py      # Compare multiple cities
    flex_search.py       # Flexible dates
    lucky.py             # Best deal across cities + flexible dates
    utils.py             # Shared helpers
  references/
    amenities.md         # Amenity name → Airbnb ID lookup table
  evals/
    evals.json           # Example prompts you can test with

flight-finder/
  SKILL.md               # Claude reads this to understand the skill
  scripts/
    search.py            # Single route, exact or flexible dates
    multi_route.py       # Multiple origins/destinations
    lucky.py             # Open-destination search by region
    split_compare.py     # Split purchase vs round-trip comparison
    utils.py             # Shared helpers
  data/
    destinations.json    # Curated airport list grouped by region
    uk_airports.json     # UK airports with named groups (london, major, etc.)
```

The `SKILL.md` files are instructions for Claude, not documentation for humans. You don't need to read them, but they're the source of truth for what each skill can do and which flags it supports.

---

## Tips for best results

- **Start broad, then narrow.** Run a search without filters first, then add `--min-rating`, `--price-max` etc. based on what comes back.
- **Lucky mode for inspiration.** If you don't have a destination in mind, lucky mode across a few regions is the most fun way to use these — it often surfaces places you wouldn't have thought to search.
- **CSV files are your friend.** Every search saves a CSV you can open in a spreadsheet to compare options side-by-side.
- **Combine the skills.** Find cheap flights first with Flight Finder, then find a place to stay in the destination with Airbnb Finder.
- **For Airbnb multi-city searches, keep it to 4–5 cities.** More than that and you'll hit rate limits before getting useful results.
- **For flight lucky mode, use `--max-price` to keep results manageable.** Without a price cap, results tables can be enormous.
