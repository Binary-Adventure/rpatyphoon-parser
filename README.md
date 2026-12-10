<div align="center">

# rpatyphoon-parser

226 PDF bulletins from rpatyphoon.ru, repaired and loaded into PostgreSQL.

[![tests](https://github.com/Binary-Adventure/rpatyphoon-parser/actions/workflows/tests.yml/badge.svg)](https://github.com/Binary-Adventure/rpatyphoon-parser/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-3da639?style=flat-square)](LICENSE)
[![Python 3.13](https://img.shields.io/badge/python-3.13-3776ab?style=flat-square&logo=python&logoColor=white)](requirements.txt)

[English](README.md) · [Русский](README.ru.md)

</div>

I needed the radioactive fallout data from [rpatyphoon.ru](https://www.rpatyphoon.ru/products/pollution-media.php) and the site only publishes it as monthly PDFs. This turns 226 of those bulletins into PostgreSQL tables, and repairs the cells the PDFs get wrong on the way.

288 stations, 42,579 `MONTH` rows, 13,234 `AIR` rows, 2008-01 to 2026-10. Every number here comes from running the tool on the cache, not from a spreadsheet.

That is every bulletin the site has published so far; `cache` picks up new ones as they appear.

![pgAdmin connected to the loaded database: 12 stations with all 226 bulletins each](docs/pgadmin-query.png)

## Run it

```bash
pip install -r requirements.txt
cp source/.env.example source/.env     # PowerShell: Copy-Item source\.env.example source\.env
python -m source cache                 # 226 PDFs -> JSON tables, ~8 MB, resumable
python -m source validate              # lists suspicious values, changes nothing
python -m source load                  # create the tables and load them
python -m pytest                       # 36 tests, no database needed
```

`cache` can be stopped and started again: it skips what is already downloaded, retries on network errors and gives up after three bulletins in a row fail. Once the cache exists, `validate` and the tests need neither network nor database.

This is what `validate` prints on the full cache:

```text
bulletins: 226, month rows: 42579, air rows: 13234
    38  dep_avg > dep_max  e.g. ('2008-02', 'month', 32128, 'Холмск')
    29  vol_avg > vol_max  e.g. ('2009-02', 'air', 30758, 'Чита')
     1  no station name  e.g. ('2023-10', 'air', 34630, None)
```

The 67 average-above-maximum rows are in the source, so they are loaded as they are and only reported. The missing station name is a real gap in the parser, not in the source — see Known issues.

## What it repairs

The bulletins are table dumps with no cleanup: names wrapped over several rows, Latin letters inside Cyrillic ones, glued letters, dates that cannot exist. A value the parser cannot read becomes `NULL` with a warning; the row is never dropped.

| Problem in the source | Handling |
|---|---|
| Station name wrapped over several rows (`Сад-` / `Город(Владивосток)`) | Glued from the neighbour rows, spaces and punctuation normalised |
| Latin letters inside a Cyrillic name (`Кpacнoяpcк`) | Look-alike Latin letters replaced |
| Name is `-` or a bare number | Known patch for `Весляна`, otherwise the station's most frequent name |
| One-off typos in names (`Санчары` and `Сангары`) | Majority vote per `r_idx` |
| `MONTH` and `AIR` both with 14 columns (2023-09) | `INVALID_TABLES`: split by the numbering restart instead of the row length |
| Extra empty column on a page (2015-04) | Dropped before parsing |
| Row number without the dot (`201`) | Still a data row |
| Letter `Ф` or `Э` glued to a value, row shifted (`32.6Ф`) | Split, row shifted back |
| `o.9` instead of `0.9`, lowercase `ф` and `э` | Fixed |
| The same rows printed on two pages | Dropped |
| Two real measurements of one station in a month (2021-04, station 26896) | Both kept, numbered by `seq` |
| Sampling days over the month boundary (`30-1`) | Stored as `[30,31]`, `31-1` in a 30-day month as `[0,1]` |
| Lost dash (`2122`) or lost digit (`3-1` in a 31-day month) | Restored from consecutive days and the month length |
| Impossible date (`26-17`) | `NULL` and a warning, the row stays |

One example, 2023-09. The letter `Ф` is glued to the value and the rest of the row moved one cell left:

```
['7.', 'Кандалакша', '22217', '67.2', '32.4', '19-20', '28', '3.0', '0.9',
 '5-6', '27', '32.6Ф', '-', '']
```

becomes

```
{'r_name': 'Кандалакша', 'r_idx': 22217, 'lat': 67.2, 'lon': 32.4,
 'dep_date': '[19,20]', 'dep_max': 3.0, 'vol_date': '[5,6]', 'vol_max': 32.6,
 'sb': 'Ф', 'vol_avg': None, 'seq': 1}
```

Every repair has a test built from a row that exists in the source, so the anomaly table above is also the test list.

## How it works

```mermaid
flowchart LR
    site["rpatyphoon.ru<br/>226 PDF bulletins"] -->|"cache"| raw["source/temp/temp_pdf/*.json<br/>raw tables per page"]
    raw -->|"get_bulletin"| rows["MONTH rows<br/>AIR rows"]
    rows -->|"validate"| report["report"]
    rows -->|"load"| pg[("PostgreSQL<br/>regions, month_data, air_data")]
```

Every bulletin carries two tables: `MONTH` (fallout and air activity per station, 14 columns) and `AIR` (the same plus the number of measurements, 16 columns). They are told apart by row length; 2023-09 breaks that rule and is handled separately.

Each bulletin is one transaction: a failed one is rolled back, skipped and listed in the log. `ON CONFLICT DO NOTHING` makes reloads harmless.

## Database

```text
regions     r_idx (PK), r_name, lat, lon
month_data  year, month, r_idx, seq (PK)   dep_date, dep_days_to_meas, dep_max, dep_avg,
                                           vol_date, vol_days_to_meas, vol_max, sb, vol_avg
air_data    year, month, r_idx, seq (PK)   the same plus dep_n_meas, vol_n_meas
```

Sampling days are stored as `int4range`. Both data tables have an index on `(year, month)` and on `(r_idx, year, month)`.

## Known issues

- `load` runs end to end on a fresh database (checked on PostgreSQL 18: 226 bulletins, none skipped, 288 stations). Point it at an empty database. On a database that already holds the older v4 schema the tables stay as they are and `load` fails on the first index, so drop the three tables first.
- 2023-10 has one `AIR` row whose station name is empty in the source. It loads anyway: `regions` takes the name from the other 97 bulletins of that station (34630, Ростов-на-Дону).
- 67 rows have the average above the maximum. That is in the source, kept as is, reported by `validate`.
- The quick start is written for Windows. macOS and Linux are untested.

<details>
<summary>Layout and configuration</summary>

```text
source/
├── __main__.py            cache | load | validate
├── get_config.py          reads source/.env
├── models.py              Point, Coord, PointColor (for the map, not used by the parser yet)
├── validate.py            checks parsed rows
└── database/
    ├── constants.py       URLs, cache paths, INVALID_TABLES
    ├── get_links.py       bulletin links, HTTP session with retries
    ├── create_temp.py     update_cache
    ├── parse_bulletin.py  raw tables to rows
    └── core.py            schema and PostgreSQL loading
tests/test_parse_bulletin.py
```

| Variable | Example | Meaning |
|---|---|---|
| `DB_HOST` | `localhost` | PostgreSQL host |
| `DB_PORT` | `5432` | PostgreSQL port |
| `DB_NAME` | `rpatyphoon` | Database name |
| `DB_USER` | `postgres` | User |
| `DB_PASSWORD` | `change-me` | Password |

Copy `source/.env.example` to `source/.env`; the real `.env` is ignored by git.

</details>

## License

MIT, see [LICENSE](LICENSE).
