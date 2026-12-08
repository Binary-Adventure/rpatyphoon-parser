import logging
from collections import Counter, defaultdict

import psycopg2
from psycopg2.extras import execute_values

from source import config

from source.database.get_links import get_links
from source.database.parse_bulletin import get_bulletin

log = logging.getLogger(__name__)

_conn = None


def get_conn():
    global _conn
    if _conn is None or _conn.closed:
        db_conf = config.db
        _conn = psycopg2.connect(
            host=db_conf.host,
            port=db_conf.port,
            database=db_conf.name,
            user=db_conf.user,
            password=db_conf.password
        )
        _conn.autocommit = False
    return _conn


def init_tables():
    conn = get_conn()
    with conn.cursor() as cursor:
        cursor.execute('''CREATE TABLE IF NOT EXISTS regions (
            r_name TEXT NOT NULL,
            r_idx INTEGER PRIMARY KEY,
            lat REAL NOT NULL,
            lon REAL NOT NULL
        )''')

        # seq: a station can have two measurements in one bulletin (2021-04, 26896)
        cursor.execute('''CREATE TABLE IF NOT EXISTS month_data (
            year INTEGER NOT NULL,
            month INTEGER NOT NULL,
            r_idx INTEGER NOT NULL,
            seq INTEGER NOT NULL DEFAULT 1,
            dep_date int4range,
            dep_days_to_meas INTEGER,
            dep_max REAL,
            dep_avg REAL,
            vol_date int4range,
            vol_days_to_meas INTEGER,
            vol_max REAL,
            sb TEXT,
            vol_avg REAL,
            PRIMARY KEY (year, month, r_idx, seq),
            FOREIGN KEY (r_idx) REFERENCES regions(r_idx)
        )''')

        cursor.execute('''CREATE TABLE IF NOT EXISTS air_data (
            year INTEGER NOT NULL,
            month INTEGER NOT NULL,
            r_idx INTEGER NOT NULL,
            seq INTEGER NOT NULL DEFAULT 1,
            dep_date int4range,
            dep_days_to_meas INTEGER,
            dep_max REAL,
            dep_avg REAL,
            dep_n_meas INTEGER,
            vol_date int4range,
            vol_days_to_meas INTEGER,
            vol_max REAL,
            sb TEXT,
            vol_avg REAL,
            vol_n_meas INTEGER,
            PRIMARY KEY (year, month, r_idx, seq),
            FOREIGN KEY (r_idx) REFERENCES regions(r_idx)
        )''')

        cursor.execute("CREATE INDEX IF NOT EXISTS idx_month_year_month ON month_data(year, month)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_air_year_month ON air_data(year, month)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_month_r_idx ON month_data(r_idx, year, month)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_air_r_idx ON air_data(r_idx, year, month)")
    conn.commit()


def canonical_regions(bulletins) -> dict:
    """One (name, lat, lon) per station: the most frequent value over all bulletins.
    The source has one-off typos ('Сангары' / 'Санчары', a name cut at 'Сад-'), the majority wins."""
    names, coords = defaultdict(Counter), defaultdict(Counter)
    for month_rows, air_rows in bulletins:
        for r in month_rows + air_rows:
            if r['r_idx'] is None:
                continue
            if r['r_name']:
                names[r['r_idx']][r['r_name']] += 1
            if r['lat'] is not None and r['lon'] is not None:
                coords[r['r_idx']][(r['lat'], r['lon'])] += 1

    regions = {}
    for idx in coords:
        name = names[idx].most_common(1)[0][0] if names[idx] else str(idx)
        lat, lon = coords[idx].most_common(1)[0][0]
        regions[idx] = (name, lat, lon)
    return regions


def save_regions(cursor, regions: dict, overwrite: bool):
    on_conflict = ('DO UPDATE SET r_name=EXCLUDED.r_name, lat=EXCLUDED.lat, lon=EXCLUDED.lon'
                   if overwrite else 'DO NOTHING')
    execute_values(cursor,
        f'INSERT INTO regions (r_name, r_idx, lat, lon) VALUES %s ON CONFLICT (r_idx) {on_conflict}',
        [(name, idx, lat, lon) for idx, (name, lat, lon) in regions.items()])


def save_period(cursor, period: str, month_data: list, air_data: list, known: set):
    """Insert one bulletin. A row whose station has no coordinates anywhere cannot satisfy the FK and is reported."""
    year, month = map(int, period.split('-'))

    def usable(rows):
        ok = [r for r in rows if r['r_idx'] in known]
        if len(ok) != len(rows):
            log.warning('%s: %s rows dropped, station has no r_idx or coordinates', period, len(rows) - len(ok))
        return ok

    month_rows, air_rows = usable(month_data), usable(air_data)

    execute_values(cursor,
        '''INSERT INTO month_data
        (year, month, r_idx, seq, dep_date, dep_days_to_meas, dep_max, dep_avg,
        vol_date, vol_days_to_meas, vol_max, sb, vol_avg)
        VALUES %s ON CONFLICT (year, month, r_idx, seq) DO NOTHING''',
        [(year, month, r['r_idx'], r['seq'], r['dep_date'], r['dep_days_to_meas'], r['dep_max'], r['dep_avg'],
            r['vol_date'], r['vol_days_to_meas'], r['vol_max'], r['sb'], r['vol_avg'])
            for r in month_rows])

    execute_values(cursor,
        '''INSERT INTO air_data
        (year, month, r_idx, seq, dep_date, dep_days_to_meas, dep_max, dep_avg, dep_n_meas,
        vol_date, vol_days_to_meas, vol_max, sb, vol_avg, vol_n_meas)
        VALUES %s ON CONFLICT (year, month, r_idx, seq) DO NOTHING''',
        [(year, month, r['r_idx'], r['seq'], r['dep_date'], r['dep_days_to_meas'], r['dep_max'], r['dep_avg'],
            r.get('dep_n_meas'), r['vol_date'], r['vol_days_to_meas'], r['vol_max'], r['sb'], r['vol_avg'],
            r.get('vol_n_meas'))
            for r in air_rows])

    log.info('%s: month %s, air %s', period, len(month_rows), len(air_rows))


def load_period(period: str, href: str) -> str:
    """Parse one bulletin and write it in a single transaction. Existing stations are not overwritten."""
    month_data, air_data = get_bulletin(period, href)
    regions = canonical_regions([(month_data, air_data)])

    conn = get_conn()
    try:
        with conn.cursor() as cursor:
            save_regions(cursor, regions, overwrite=False)
            save_period(cursor, period, month_data, air_data, set(regions))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return 'created'


def fill_db():
    """Load every bulletin. Stations are written once from all bulletins together (most frequent name wins),
    each period is its own transaction, a failed period is skipped and reported."""
    links = get_links()
    bulletins, failed = {}, []
    for period, href in sorted(links.items()):
        try:
            bulletins[period] = get_bulletin(period, href)
        except Exception:
            log.exception('%s: parsing failed, skipped', period)
            failed.append(period)

    regions = canonical_regions(bulletins.values())
    known = set(regions)

    conn = get_conn()
    with conn.cursor() as cursor:
        save_regions(cursor, regions, overwrite=True)
    conn.commit()

    loaded = 0
    for period, (month_data, air_data) in bulletins.items():
        try:
            with conn.cursor() as cursor:
                save_period(cursor, period, month_data, air_data, known)
            conn.commit()
            loaded += 1
        except Exception:
            conn.rollback()
            log.exception('%s: saving failed, skipped', period)
            failed.append(period)

    log.info('Done: loaded %s, skipped %s %s, stations %s', loaded, len(failed), failed, len(regions))
    return 'db is loaded'


def create(year: str, month: str):
    period = f"{year}-{month}"
    links = get_links()
    if period not in links:
        return 'No data'
    return load_period(period, links[period])
