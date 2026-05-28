# Airbnb Amenity IDs

Pass amenity names via `--amenities "pool,wifi,kitchen"` — the script maps them to the IDs below
before sending to Airbnb's API.

## Common amenities

| Name (use in --amenities) | Airbnb ID |
|--------------------------|-----------|
| `wifi` / `wireless internet` | 4 |
| `kitchen` | 8 |
| `free parking` / `parking` | 9 |
| `pool` / `swimming pool` | 10 |
| `hot tub` / `jacuzzi` | 11 |
| `breakfast` | 12 |
| `air conditioning` / `ac` | 5 |
| `heating` | 25 |
| `washer` / `washing machine` | 27 |
| `dryer` / `tumble dryer` | 28 |
| `gym` / `fitness` | 33 |
| `tv` / `television` | 1 |
| `netflix` / `streaming` | 128 |
| `ev charger` | 67 |
| `workspace` / `dedicated workspace` | 77 |
| `self check-in` / `keypad` | 45 |
| `pets allowed` / `pets` | 47 |
| `smoke alarm` | 35 |
| `carbon monoxide alarm` / `co alarm` | 36 |
| `bbq` / `barbecue` / `grill` | 30 |
| `fire pit` | 286 |
| `crib` / `baby crib` / `travel cot` | 49 |
| `high chair` | 51 |

## Location / views

| Name | Airbnb ID |
|------|-----------|
| `beachfront` / `beach` | 280 |
| `ski-in` / `ski-out` / `ski` | 293 |
| `lakefront` / `lake` | 308 |
| `ocean view` / `sea view` | 327 |
| `mountain view` | 322 |

## Notes

- IDs are sent to the Airbnb API at search time — only listings that have **all** specified
  amenities confirmed will appear in results.
- Some amenities (e.g. views) are self-reported by hosts and may not be perfectly reliable.
- Airbnb occasionally changes their amenity IDs. If you get unexpected empty results when
  filtering by amenity, try removing that filter to confirm listings exist.
- To add new amenity names, edit `AMENITY_IDS` in `scripts/utils.py`.
