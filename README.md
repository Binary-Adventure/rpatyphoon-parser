<a id="readme-top"></a>

<div align="center">

[![English](https://img.shields.io/badge/README-English-1f6feb?style=for-the-badge)](README.md)
[![Русский](https://img.shields.io/badge/README-%D0%A0%D1%83%D1%81%D1%81%D0%BA%D0%B8%D0%B9-6e7681?style=for-the-badge)](README.ru.md)

# rpatyphoon-parser

**Turns 18 years of messy PDF pollution bulletins into clean PostgreSQL tables.**

Reads the monthly radioactive-pollution bulletins from [rpatyphoon.ru](https://www.rpatyphoon.ru/products/pollution-media.php), repairs what the PDFs get wrong, and loads the result into PostgreSQL.

![Python 3.13](https://img.shields.io/badge/Python-3.13-3776ab?logo=python&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-psycopg2-336791?logo=postgresql&logoColor=white)
![pdfplumber](https://img.shields.io/badge/PDF-pdfplumber-b22222)

[Quick Start](#quick-start) &nbsp;·&nbsp;
[What You Get](#what-you-get) &nbsp;·&nbsp;
[How It Works](#how-it-works) &nbsp;·&nbsp;
[Source Anomalies](#source-anomalies) &nbsp;·&nbsp;
[Database](#database)

</div>

> [!NOTE]
> 226 bulletins from 2008-01 to 2026-10 give **42,579** `MONTH` rows, **13,234** `AIR` rows and **288** stations. The numbers come from running `python -m source validate` on the cached tables.

## Quick Start

```bash
pip install -r requirements.txt
copy source\.env.example source\.env     # then put your PostgreSQL credentials in it
python -m source cache                   # download the PDFs, keep only the tables as JSON
python -m source validate                # report suspicious values, changes nothing
python -m source load                    # create the tables and load everything
python -m pytest                         # 36 tests, no database needed
```

`cache` can be stopped and started again: it skips what is already downloaded, retries on network errors and gives up after three bulletins in a row fail. `validate` and `pytest` need neither the network nor a database once the cache exists.

> [!WARNING]
> The parser, the cache, `validate` and the tests are run against all 226 bulletins. The `load` step (SQL against PostgreSQL) has not been exercised end to end yet. Try it on an empty database first.

## What You Get

- 🗂️ **Raw-table cache.** The PDF is downloaded once, only the extracted tables are kept (about 8 MB of JSON for all bulletins). Parsing rules can change without downloading anything again.
- 🧩 **Rows instead of drops.** Wrapped names, shifted columns, glued letters and broken dates are repaired. A value that cannot be read becomes `NULL` with a warning, the row stays.
- 🏷️ **One name per station.** The most frequent name and coordinates over all bulletins win, so one-off typos do not reach `regions`.
- 🔁 **Safe reruns.** Each bulletin is one transaction, a failed one is rolled back, skipped and listed in the log. `ON CONFLICT DO NOTHING` makes reloads harmless.
- 🔍 **A validator.** `python -m source validate` lists values that look wrong (coordinates out of range, negative values, average above maximum) without touching the data.
- 🧪 **Tests on real anomalies.** Every repair has a test built from a row that exists in the source.

## How It Works

```mermaid
%%{init: {'theme': 'base', 'themeVariables': {'primaryColor': '#eef4fb', 'primaryBorderColor': '#336791', 'primaryTextColor': '#1a1a1a', 'lineColor': '#336791'}}}%%
flowchart LR
    site["rpatyphoon.ru<br/>226 PDF bulletins"] -->|"cache"| raw["source/temp/temp_pdf/*.json<br/>raw tables per page"]
    raw -->|"get_bulletin"| rows["MONTH rows<br/>AIR rows"]
    rows -->|"validate"| report["report"]
    rows -->|"load"| pg[("PostgreSQL<br/>regions, month_data, air_data")]
```

Every bulletin carries two tables: `MONTH` (fallout and air activity per station, 14 columns) and `AIR` (the same plus the number of measurements, 16 columns). They are told apart by row length. One bulletin (2023-09) breaks that rule and is handled separately (see below).

### What the Repair Looks Like

<table>
<tr>
<th align="left">Cells from the PDF (2023-09)</th>
<th align="left">Row after parsing</th>
</tr>
<tr>
<td valign="top">

```python
['7.', 'Кандалакша', '22217', '67.2', '32.4',
 '19-20', '28', '3.0', '0.9',
 '5-6', '27', '32.6Ф', '-', '']
```

The letter `Ф` is glued to the value and the rest of the row moved one cell left.

</td>
<td valign="top">

```python
{'r_name': 'Кандалакша', 'r_idx': 22217,
 'lat': 67.2, 'lon': 32.4,
 'dep_date': '[19,20]', 'dep_max': 3.0,
 'vol_date': '[5,6]', 'vol_max': 32.6,
 'sb': 'Ф', 'vol_avg': None, 'seq': 1, ...}
```

The value and the letter are separated, `-` is read as `NULL`. Some fields are left out for brevity.

</td>
</tr>
</table>

## Source Anomalies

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
| Average above maximum (67 rows) | Kept as is, listed by `validate`, it is in the source |

## Database

```text
regions     r_idx (PK), r_name, lat, lon
month_data  year, month, r_idx, seq (PK)   dep_date, dep_days_to_meas, dep_max, dep_avg,
                                           vol_date, vol_days_to_meas, vol_max, sb, vol_avg
air_data    year, month, r_idx, seq (PK)   the same plus dep_n_meas, vol_n_meas
```

Sampling days are stored as `int4range`. Both data tables have an index on `(year, month)` and on `(r_idx, year, month)`.

## Configuration

| Variable | Example | Meaning |
|---|---|---|
| `DB_HOST` | `localhost` | PostgreSQL host |
| `DB_PORT` | `5432` | PostgreSQL port |
| `DB_NAME` | `rpatyphoon` | Database name |
| `DB_USER` | `postgres` | User |
| `DB_PASSWORD` | `change-me` | Password |

Copy `source/.env.example` to `source/.env`. The real `.env` is ignored by git.

<details>
<summary><b>Project Layout</b></summary>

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

</details>

<details>
<summary><b>History</b></summary>

The git history keeps the earlier versions as separate commits, from the first PDF downloader (v1) to the async PostgreSQL pipeline (v5.1). The last commit reworks v5.1 into the package above.

</details>

<div align="center">

<a href="#readme-top">↑ back to top</a>

</div>
