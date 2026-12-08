"""Checks the parsed rows against what the data must look like. Reports only, never edits."""
import glob
import os
from collections import Counter

from source.database.constants import TEMP_PDF_DIR_PATH
from source.database.parse_bulletin import get_bulletin

# Russia incl. Chukotka; wide on purpose, it only has to catch a lost decimal point or a shifted column
LAT_RANGE = (30, 90)
LON_RANGE = (10, 200)
PAIRS = (('dep_max', 'dep_avg'), ('vol_max', 'vol_avg'))
VALUES = ('dep_max', 'dep_avg', 'vol_max', 'vol_avg')


def check_row(row: dict) -> list:
    problems = []
    if not isinstance(row['r_idx'], int):
        problems.append('r_idx is not an integer')
    if not row['r_name']:
        problems.append('no station name')
    if not isinstance(row['lat'], (int, float)) or not LAT_RANGE[0] <= row['lat'] <= LAT_RANGE[1]:
        problems.append('lat out of range')
    if not isinstance(row['lon'], (int, float)) or not LON_RANGE[0] <= row['lon'] <= LON_RANGE[1]:
        problems.append('lon out of range')
    for key in VALUES:
        if row[key] is not None and row[key] < 0:
            problems.append(f'{key} is negative')
    for high, avg in PAIRS:
        if row[high] is not None and row[avg] is not None and row[avg] > row[high]:
            problems.append(f'{avg} > {high}')
    return problems


def main(cache_dir: str = TEMP_PDF_DIR_PATH):
    files = sorted(glob.glob(os.path.join(cache_dir, '*.json')))
    totals, kinds, examples = Counter(), Counter(), {}
    for file in files:
        period = os.path.basename(file)[:-5]
        for table, rows in zip(('month', 'air'), get_bulletin(period, '')):
            totals[table] += len(rows)
            for row in rows:
                for problem in check_row(row):
                    kinds[problem] += 1
                    examples.setdefault(problem, (period, table, row['r_idx'], row['r_name']))

    print(f'bulletins: {len(files)}, month rows: {totals["month"]}, air rows: {totals["air"]}')
    if not kinds:
        print('no problems found')
    for problem, count in kinds.most_common():
        print(f'{count:6}  {problem}  e.g. {examples[problem]}')
    return kinds
