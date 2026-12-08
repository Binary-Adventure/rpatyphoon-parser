import calendar
import io
import json
import logging
import re
from os import path, replace

import pdfplumber

from source.database.constants import URL, REQ_URL, INVALID_TABLES, TEMP_PDF_DIR_PATH
from source.database.get_links import session, HTTP_TIMEOUT

log = logging.getLogger(__name__)

# latin letters that look like cyrillic ones ('Кpacнoяpcк' is in the source)
LOOKALIKE = str.maketrans('aceopxyABCEHKMOPTXY', 'асеорхуАВСЕНКМОРТХУ')
# the letter o typed instead of zero ('o.9')
O_TO_ZERO = str.maketrans('oOоО', '0000')
GLUED_SB = re.compile(r'^([\d.,]+)([ФЭфэ])$')


def month_days(period: str):
    """(days in the month, days in the previous month) for 'YYYY-MM'."""
    year, month = map(int, period.split('-'))
    prev_year, prev_month = (year - 1, 12) if month == 1 else (year, month - 1)
    return calendar.monthrange(year, month)[1], calendar.monthrange(prev_year, prev_month)[1]


def split_glued(digits: str):
    """'2122' -> ['21', '22']: the dash is lost in some bulletins, consecutive days are the only sane reading."""
    for i in range(1, len(digits)):
        head, tail = digits[:i], digits[i:]
        if not tail.startswith('0') and int(tail) == int(head) + 1:
            return [head, tail]
    return [digits]


def parse_date_to_range(value, days):
    """'DD-DD' (sampling days) -> int4range text.

    A range that crosses the month boundary keeps counting: '30-1' in a 30-day month is [30,31],
    a range that started in the previous month starts at 0 (the last day of the previous month).
    Unreadable dates become NULL, the row stays.
    """
    value = (value or '').strip()
    if value in ('', '-', '–'):
        return None
    dim, prev_dim = days
    nums = re.findall(r'\d+', value)
    if len(nums) == 1:
        nums = split_glued(nums[0])
    if len(nums) != 2:
        log.warning('Date %r is unreadable, stored as NULL', value)
        return None

    start, end = int(nums[0]), int(nums[1])
    if start <= end:
        if 1 <= start <= dim and end <= dim + 1:
            return f'[{start},{end}]'
    elif end == 1 and start < 10 and str(dim).startswith(str(start)):
        # '3-1' in a 31-day month: the second digit of '31' is lost in the source
        log.warning('Date %r read as %s-1 (lost digit)', value, dim)
        return f'[{dim},{dim + 1}]'
    elif end == 1 and start == dim:
        return f'[{start},{dim + 1}]'
    elif end == 1 and start == prev_dim:
        return '[0,1]'
    elif end == 1 and start >= 28:
        log.debug('Date %r does not match month length %s, read as crossing into the next month', value, dim)
        return f'[{start},{dim + 1}]'
    log.warning('Date %r is impossible in a month of %s days, stored as NULL', value, dim)
    return None


def f_value(value):
    if value is None:
        return None
    value = value.strip()
    if value in ('', '-', '–'):
        return None
    value = value.translate(O_TO_ZERO).replace(',', '.')
    if value.isdigit():
        return int(value)
    try:
        return float(value)
    except ValueError:
        log.warning('Value %r is not a number, stored as NULL', value)
        return None


def f_sb(value):
    value = (value or '').strip().upper()
    if value in ('', '-', '–'):
        return None
    if value not in ('Ф', 'Э'):
        log.warning('Unknown sb value %r', value)
    return value


def clean_name(name):
    if name is None:
        return None
    name = re.sub(r'-\s*\n\s*', '-', name)
    name = re.sub(r'\s+', ' ', name).strip()
    name = re.sub(r'\s*,\s*', ', ', name)
    name = re.sub(r'\s*\(\s*', ' (', name)
    name = re.sub(r'\s*\)', ')', name).strip()
    name = ' '.join(w.translate(LOOKALIKE) if re.search('[А-Яа-яЁё]', w) else w for w in name.split(' '))
    if not re.search('[A-Za-zА-Яа-яЁё]', name):
        return None
    return name[0].upper() + name[1:]


def is_name_fragment(row):
    return bool((row[1] or '').strip()) and not any((c or '').strip() for c in row[2:])


def full_name(table, j):
    """A long station name is wrapped over the neighbour rows: the head sits above the data row
    (its first cell is ''), the tail below it (its first cell is None, or '' when it is only ')')."""
    row = table[j]
    if row[1] == '-':
        return 'Весляна'
    own = (row[1] or '').strip()
    parts = [own]
    above = table[j - 1] if j > 0 else None
    below = table[j + 1] if j + 1 < len(table) else None
    # a fragment above is a head of this name only if the name is empty or the fragment itself is unfinished ('Сад-'),
    # otherwise it is the tail of the previous station (')')
    if above and above[0] == '' and is_name_fragment(above) and (not own or above[1].strip().endswith(('-', '('))):
        parts.insert(0, above[1])
    open_name = len(parts) > 1 or not own or own.endswith(('-', '(')) or own.count('(') > own.count(')')
    if open_name and below and is_name_fragment(below) and (
            below[0] is None or (below[0] == '' and below[1].lstrip().startswith(')'))):
        parts.append(below[1])

    name = parts[0].strip()
    for part in parts[1:]:
        part = part.strip()
        glue = '' if name.endswith(('-', '(')) or part.startswith((')', ',')) else ' '
        name += glue + part
    return name


def drop_phantom_column(pages):
    """Some pages (2015-04, p.7) come out with an extra empty column at index 5: 15 cells instead of 14, 17 instead of 16."""
    for tables in pages:
        for table in tables:
            for row in table:
                if len(row) in (15, 17) and not row[5]:
                    del row[5]
    return pages


def fix_row(row):
    """The sb letter glued to vol_max ('32.6Ф') and the rest of the row shifted one cell left (2023-09)."""
    idx = {14: 11, 16: 12}.get(len(row))
    if idx is None:
        return
    match = GLUED_SB.match((row[idx] or '').strip())
    if match and not row[-1]:
        row[idx:idx + 1] = [match[1], match[2]]
        del row[-1]


def dedupe(rows):
    """Rows at a page boundary are printed on both pages: identical copies are dropped.
    A station that really has two measurements in a month (2021-04, Жиздра) keeps both, numbered by `seq`."""
    seen, out = {}, []
    for r in rows:
        k = r['r_idx']
        same = [x for x in seen.get(k, ()) if {a: b for a, b in x.items() if a != 'seq'} == r]
        if k is not None and same:
            continue
        r['seq'] = len(seen.get(k, ())) + 1 if k is not None else 1
        if r['seq'] > 1:
            log.warning('r_idx %s has another measurement in the same bulletin, stored as seq %s', k, r['seq'])
        seen.setdefault(k, []).append(r)
        out.append(r)
    return out


def is_data_row(row):
    c0 = row[0]
    if not c0:
        return False
    if c0.endswith('.'):
        return True
    # some bulletins lose the dot after the number ('201' instead of '201.')
    return c0.isdigit() and len(row) in (14, 16) and (row[2] or '').strip().isdigit()


def base_fields(table, j, days):
    row = table[j]
    return {
        'r_name': clean_name(full_name(table, j)),
        'r_idx': f_value(row[2]),
        'lat': f_value(row[3]),
        'lon': f_value(row[4]),
        'dep_date': parse_date_to_range(row[5], days),
        'dep_days_to_meas': f_value(row[6]),
        'dep_max': f_value(row[7]),
        'dep_avg': f_value(row[8])
    }


def month_fields(row, days):
    return {
        'vol_date': parse_date_to_range(row[9], days),
        'vol_days_to_meas': f_value(row[10]),
        'vol_max': f_value(row[11]),
        'sb': f_sb(row[12]),
        'vol_avg': f_value(row[13])
    }


def air_fields(row, days):
    return {
        'dep_n_meas': f_value(row[9]),
        'vol_date': parse_date_to_range(row[10], days),
        'vol_days_to_meas': f_value(row[11]),
        'vol_max': f_value(row[12]),
        'sb': f_sb(row[13]),
        'vol_avg': f_value(row[14]),
        'vol_n_meas': f_value(row[15])
    }


# ! chunk of shit
def extract_invalid_data(pages, days):
    month, air = [], []
    buffer = []
    for tables in pages[3:]:
        for table in tables:
            for j, row in enumerate(table):
                fix_row(row)
                if is_data_row(row):
                    row_num = row[0].rstrip('.*')
                    if row_num.isdigit():
                        row_num = int(row_num)
                    else: continue

                    if row_num == 1 and buffer:
                        if not month:
                            month = buffer.copy()
                        else:
                            air = buffer.copy()
                        buffer = []

                    try:
                        buffer.append({**base_fields(table, j, days), **month_fields(row, days)})
                    except (AttributeError, IndexError) as e:
                        log.warning('Error parsing row %s: %s', row[0], e)
                        continue
    if buffer:
        if not month:
            month = buffer.copy()
        else:
            air = buffer.copy()

    return month, air


def extract_data(pages, days):
    month, air = [], []
    for tables in pages[3:]:
        for table in tables:
            for j, row in enumerate(table):
                fix_row(row)
                if not is_data_row(row):
                    continue

                if len(row) == 7:
                    # tail of the "Повышенные уровни" table that starts on page 2 and spills past the [3:] slice
                    log.debug('Row skipped, elevated-levels table: %s', row)
                    continue

                try:
                    if len(row) == 14:
                        month.append({**base_fields(table, j, days), **month_fields(row, days)})
                    elif len(row) == 16:
                        air.append({**base_fields(table, j, days), **air_fields(row, days)})
                    else:
                        log.warning('Row dropped, unexpected length %s: %s', len(row), row)

                except AttributeError:
                    log.warning('AttributeError with value %s in row: %s', row[1], row)
                    continue

                except IndexError:
                    log.warning('IndexError with row: %s', row)
                    continue

    return month, air


def get_tables(period: str, href: str):
    """Raw tables of every page ([page][table][row][cell]). Cache miss: download the PDF, keep only the tables."""
    cache_file = path.join(TEMP_PDF_DIR_PATH, f'{period}.json')
    if path.exists(cache_file):
        with open(cache_file, encoding='utf-8') as file:
            return json.load(file)

    if href.startswith('/'):
        request_url = URL + href
    else:
        request_url = REQ_URL + href
    response = session.get(request_url, timeout=HTTP_TIMEOUT)
    response.raise_for_status()

    with pdfplumber.open(io.BytesIO(response.content)) as pdf:
        pages = [page.extract_tables() for page in pdf.pages]

    tmp_file = cache_file + '.tmp'
    with open(tmp_file, 'w', encoding='utf-8') as file:
        json.dump(pages, file, ensure_ascii=False)
    replace(tmp_file, cache_file)
    log.info('%s: downloaded and cached', period)
    return pages


def get_bulletin(period: str, href: str):
    year, month = period.split('-')
    days = month_days(period)
    pages = drop_phantom_column(get_tables(period, href))
    if year in INVALID_TABLES and month in INVALID_TABLES[year]:
        month_rows, air_rows = extract_invalid_data(pages, days)
    else:
        month_rows, air_rows = extract_data(pages, days)
    return dedupe(month_rows), dedupe(air_rows)
