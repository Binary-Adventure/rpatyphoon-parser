# rpatyphoon bulletin parser

Parses the monthly radioactive-pollution bulletins from [rpatyphoon.ru](https://www.rpatyphoon.ru/products/pollution-media.php) (PDF, 2008 to now) and loads them into PostgreSQL.

Every bulletin has two tables: `MONTH` (fallout and air activity per station, 14 columns) and `AIR` (the same plus number of measurements, 16 columns). The PDFs are inconsistent, so most of the code is about reading them anyway instead of dropping rows. Result for the 226 bulletins on the site: 42,579 `month_data` rows, 13,234 `air_data` rows, 288 stations.

## Quick start

```
pip install -r requirements.txt
copy source\.env.example source\.env      # fill in the PostgreSQL credentials
python -m source cache                     # download PDFs, keep only the raw tables (source/temp/temp_pdf/*.json)
python -m source validate                  # report suspicious values, changes nothing
python -m source load                      # create tables and load everything
python -m pytest
```

`cache` can be interrupted and rerun, it skips what is already downloaded (a full run takes about an hour, the site drops connections). `validate` and `pytest` need no database. `load` needs PostgreSQL and the cache.

## How it works

- `database/get_links.py` collects bulletin links from the site (one session with retries).
- `database/parse_bulletin.py` turns cached raw tables into rows. The cache stores the tables, not the PDF, so parsing rules can change without downloading again.
- `database/core.py` writes to PostgreSQL: one transaction per bulletin, `rollback` on error, a failed bulletin is skipped and listed in the log.
- `validate.py` checks coordinates, negative values and average above maximum.

## Data problems found in the source and how they are handled

| Problem | Handling |
|---|---|
| Station name wrapped over several rows (`Сад-` / `Город(Владивосток)`) | Glued from the neighbour rows, whitespace and punctuation normalised |
| Latin letters inside a Cyrillic name (`Кpacнoяpcк`) | Latin look-alikes replaced |
| Name is `-` or a bare number | Known patch for `Весляна`; otherwise the most frequent name of the station over all bulletins is used |
| One-off typos in names (`Санчары` / `Сангары`) | Majority vote per `r_idx` |
| Tables swapped or both with 14 columns (2023-09) | `INVALID_TABLES`: split by the numbering restart instead of the row length |
| Extra empty column on a page (2015-04) | Dropped before parsing |
| Row number without the dot (`201`) | Still a data row |
| Sampling days `30-1` over the month boundary | Stored as `[30,31]` (int4range counts on past the month end), `31-1` in a 30-day month as `[0,1]` |
| Dash lost in a date (`2122`), lost digit (`3-1` in a 31-day month) | Restored from consecutive days / month length |
| Impossible date (`26-17`) | `NULL` and a warning, the row stays |
| `o.9` instead of `0.9`, `32.6Ф` glued, lowercase `ф`/`э` | Fixed |
| The same rows printed on two pages | Dropped |
| Two real measurements of one station in a month (2021-04, 26896) | Both kept, `seq` 1 and 2 |
| Average above maximum (67 rows) | Kept as is, listed by `validate` (it is in the source) |

## Not done

- No async loading: all 226 bulletins parse in seconds from the cache, the download is the slow part.
- `load` was written against the schema of the earlier versions but its SQL is not covered by tests.
- Older versions of the parser (v1 to v5.1) are not part of this repository.
