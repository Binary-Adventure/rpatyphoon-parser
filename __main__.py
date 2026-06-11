import requests
import re
import io
import sqlite3
import pdfplumber
from bs4 import BeautifulSoup
from os import path
from time import process_time
from itertools import chain




URL = "https://www.rpatyphoon.ru"
URL = URL.rstrip('/')
DATABASE = "rpatyphoon.db"


db_path = path.join(path.abspath(path.dirname(__file__)), DATABASE)

conn = sqlite3.connect(db_path, check_same_thread=False, timeout=30)
conn.execute("PRAGMA journal_mode=WAL")
conn.execute("PRAGMA synchronous=NORMAL")
conn.execute("PRAGMA cache_size=-64000")
conn.execute("PRAGMA temp_store=MEMORY")

cursor = conn.cursor()

cursor.execute('''CREATE TABLE IF NOT EXISTS regions (
    r_name TEXT NOT NULL,
    r_idx INTEGER PRIMARY KEY,
    lat REAL NOT NULL,
    lon REAL NOT NULL
)''')

cursor.execute('''CREATE TABLE IF NOT EXISTS month_data (
    year INTEGER NOT NULL,
    month INTEGER NOT NULL,
    r_idx INTEGER,
    dep_date TEXT,
    dep_days_to_meas INTEGER,
    dep_max REAL,
    dep_avg REAL,
    vol_date TEXT,
    vol_days_to_meas INTEGER,
    vol_max REAL,
    sb TEXT,
    vol_avg REAL,
    PRIMARY KEY (year, month, r_idx),
    FOREIGN KEY (r_idx) REFERENCES regions(r_idx)
)''')

cursor.execute('''CREATE TABLE IF NOT EXISTS air_data (
    year INTEGER NOT NULL,
    month INTEGER NOT NULL,
    r_idx INTEGER,
    dep_date TEXT,
    dep_days_to_meas INTEGER,
    dep_max REAL,
    dep_avg REAL,
    dep_n_meas INTEGER,
    vol_date TEXT,
    vol_days_to_meas INTEGER,
    vol_max REAL,
    sb TEXT,
    vol_avg REAL,
    vol_n_meas INTEGER,
    PRIMARY KEY (year, month, r_idx),
    FOREIGN KEY (r_idx) REFERENCES regions(r_idx)
)''')

cursor.execute("CREATE INDEX IF NOT EXISTS idx_month_year_month ON month_data(year, month)")
cursor.execute("CREATE INDEX IF NOT EXISTS idx_air_year_month ON air_data(year, month)")
conn.commit()


def get_links():
    try:
        response = requests.get(f"{URL}/products/pollution-media.php", timeout=10)
        response.raise_for_status()
        
        soup = BeautifulSoup(response.text, 'lxml')
        hrefs = soup.find_all('a', href=re.compile(r'/upload/medialibrary/(spravki/|aef/)(spravka_|byulleten_rorf_|bуulleten_rorf_|bul_rorf_)'))
        
        links = {}
        for link in hrefs:
            href = link['href']
            filename = href.split('/')[-1]
            y_match = re.search(r'(?<!\d)(20\d{2}|19\d{2})(?!\d)', filename)
            m_match = re.search(r'(?<!\d)(0[1-9]|1[0-2])(?!\d)', filename)
            if y_match and m_match:
                y, m = y_match.group(), m_match.group()
                links[f"{y}-{m}"] = href
        
        return links
    except Exception:
        return {}


def f_value(value):
    if not value or value == '' or value == '-':
        return None
    if value.isdigit():
        return int(value)
    try:
        return float(value.replace(',', '.'))
    except (ValueError, AttributeError):
        return value

def extract_data(pdf):
    month, air = [], []
    for page in pdf.pages[3:]:
        tables = page.extract_tables()
        if not tables: continue
        for table in tables:
            for row in table:
                len_row = len(row)
                if row[0] == '' or row[0] is None:
                    continue
                if len_row < 14 or not row[0].endswith('.'):
                    continue

                try:
                    d = {
                        'r_name': row[1],
                        'r_idx': f_value(row[2]),
                        'lat': f_value(row[3]),
                        'lon': f_value(row[4]),
                        'dep_date': f_value(row[5]),
                        'dep_days_to_meas': f_value(row[6]),
                        'dep_max': f_value(row[7]),
                        'dep_avg': f_value(row[8])
                    }
                    
                    if len_row == 14:
                        month.append({
                            **d,
                            'vol_date': f_value(row[9]),
                            'vol_days_to_meas': f_value(row[10]),
                            'vol_max': f_value(row[11]),
                            'sb': f_value(row[12]),
                            'vol_avg': f_value(row[13])
                        })
                    elif len_row == 16:
                        air.append({
                            **d,
                            'dep_n_meas': f_value(row[9]),
                            'vol_date': f_value(row[10]),
                            'vol_days_to_meas': f_value(row[11]),
                            'vol_max': f_value(row[12]),
                            'sb': f_value(row[13]),
                            'vol_avg': f_value(row[14]),
                            'vol_n_meas': f_value(row[15])
                        })

                except AttributeError:
                    print(f'AttributeError with value {row[1]} in row:\n{row}')
                    continue

                except IndexError:
                    print(f"IndexError with row: {row}")
                    continue

    return month, air

def get_bulletin(href):
    response = requests.get(URL+href, timeout=10)
    response.raise_for_status()
    with pdfplumber.open(io.BytesIO(response.content)) as pdf:
        return extract_data(pdf)


def fill_db():
    links = get_links()
    conn.execute("BEGIN TRANSACTION")
    for period, href in reversed(links.items()):
        month_data, air_data = get_bulletin(href)
        year, month = period.split('-')

        cursor.executemany('INSERT OR REPLACE INTO regions (r_name, r_idx, lat, lon) VALUES (?, ?, ?, ?)',
            [(r['r_name'], r['r_idx'], r['lat'], r['lon']) 
                for r in chain(month_data, air_data) if r['r_name'] and r['r_idx']])

        cursor.executemany('''INSERT OR IGNORE INTO month_data 
            (year, month, r_idx, dep_max, dep_avg, dep_date, dep_days_to_meas,
            vol_date, vol_days_to_meas, vol_max, sb, vol_avg)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
            [(year, month, r['r_idx'], r['dep_max'], r['dep_avg'], 
                r['dep_date'], r['dep_days_to_meas'], r['vol_date'], 
                r['vol_days_to_meas'], r['vol_max'], r['sb'], r['vol_avg'])
                for r in month_data if r['r_idx']])

        cursor.executemany('''INSERT OR IGNORE INTO air_data 
            (year, month, r_idx, dep_max, dep_avg, dep_n_meas, dep_date, dep_days_to_meas,
            vol_date, vol_days_to_meas, vol_max, sb, vol_avg, vol_n_meas)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
            [(year, month, r['r_idx'], r['dep_max'], r['dep_avg'], 
                r['dep_n_meas'], r['dep_date'], r['dep_days_to_meas'],
                r['vol_date'], r['vol_days_to_meas'], r['vol_max'], 
                r['sb'], r['vol_avg'], r['vol_n_meas'])
                for r in air_data if r['r_idx']])

        conn.commit()
    return 'db is loaded'


def clear_db():
    cursor.execute("DELETE FROM month_data")
    cursor.execute("DELETE FROM air_data")
    cursor.execute("DELETE FROM regions")
    conn.commit()
    return 'cleared'


def create(year, month):
    links = get_links()
    period = f"{year}-{month}"
    if period not in links:
        return 'No data'
    
    month_data, air_data = get_bulletin(links[period])
    cursor.executemany('INSERT OR REPLACE INTO regions (r_name, r_idx, lat, lon) VALUES (?, ?, ?, ?)',
        [(r['r_name'], r['r_idx'], r['lat'], r['lon']) 
            for r in chain(month_data, air_data) if r['r_name'] and r['r_idx']])
    
    cursor.executemany('''INSERT OR IGNORE INTO month_data 
        (year, month, r_idx, dep_max, dep_avg, dep_date, dep_days_to_meas,
        vol_date, vol_days_to_meas, vol_max, sb, vol_avg)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
        [(year, month, r['r_idx'], r['dep_max'], r['dep_avg'], 
            r['dep_date'], r['dep_days_to_meas'], r['vol_date'], 
            r['vol_days_to_meas'], r['vol_max'], r['sb'], r['vol_avg'])
            for r in month_data if r['r_idx']])

    cursor.executemany('''INSERT OR IGNORE INTO air_data 
        (year, month, r_idx, dep_max, dep_avg, dep_n_meas, dep_date, dep_days_to_meas,
        vol_date, vol_days_to_meas, vol_max, sb, vol_avg, vol_n_meas)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
        [(year, month, r['r_idx'], r['dep_max'], r['dep_avg'], 
            r['dep_n_meas'], r['dep_date'], r['dep_days_to_meas'],
            r['vol_date'], r['vol_days_to_meas'], r['vol_max'], 
            r['sb'], r['vol_avg'], r['vol_n_meas'])
            for r in air_data if r['r_idx']])

    conn.commit()
    return 'done'


def read(y, m):
    month = cursor.execute('''SELECT *
        FROM month_data m
        WHERE m.year = ? AND m.month = ?''', (y, m)).fetchall()
    air = cursor.execute('''SELECT *
        FROM air_data a
        WHERE a.year = ? AND a.month = ?''', (y, m)).fetchall()
    return month + air


def update(y, m, r_idx, **kwargs):
    try:
        if kwargs['vol_n_meas']:
            cursor.execute('''UPDATE air_data SET dep_max = ?, dep_avg = ?, 
                vol_max = ?, vol_avg = ? WHERE year = ? AND month = ? AND r_idx = ?''',
                (kwargs['dep_max'], kwargs['dep_avg'],
                kwargs['vol_max'], kwargs['vol_avg'], y, m, r_idx))
        else:
            cursor.execute('''UPDATE month_data SET dep_max = ?, dep_avg = ?, 
                vol_max = ?, vol_avg = ? WHERE year = ? AND month = ? AND r_idx = ?''',
                (kwargs['dep_max'], kwargs['dep_avg'],
                kwargs['vol_max'], kwargs['vol_avg'], y, m, r_idx))
        conn.commit()
        return 'updated'
    except Exception:
        return 'not updated'


def delete(y, m, r_idx=None):
    try:
        if r_idx:
            cursor.execute("DELETE FROM month_data WHERE year = ? AND month = ? AND r_idx = ?", (y, m, r_idx))
            cursor.execute("DELETE FROM air_data WHERE year = ? AND month = ? AND r_idx = ?", (y, m, r_idx))
        else:
            cursor.execute("DELETE FROM month_data WHERE year = ? AND month = ?", (y, m))
            cursor.execute("DELETE FROM air_data WHERE year = ? AND month = ?", (y, m))
        conn.commit()
        return 'deleted'
    except Exception:
        return 'not deleted'


if __name__ == "__main__":
    commands = '''fill_db - fill db
clear - full clear db
create - add row
read - get row
update - update row
del - clear row'''
    
    while True:
        try:
            value = input(f'{commands}\n ? Enter a command - ')
            start_time = process_time()
        except KeyboardInterrupt:
            exit()
        
        if 'fill_db' in value:
            print(fill_db())
        elif 'clear' in value:
            print(clear_db())
        elif 'create' in value or 'read' in value or 'update' in value or 'del' in value:
            try:
                y = re.search(r'(?<!\d)\d{4}(?!\d)', value).group()
                m = re.search(r'(?<!\d)\d{2}(?!\d)', value).group()
            except AttributeError:
                print('format <command> [<year> <month> or <month> <year>]')
                continue
            
            if 'create' in value:
                print(create(y, m))
            elif 'read' in value:
                print(*read(y, m), sep='\n')
            elif 'update' in value:
                region = input('Region: ')
                print(update(y, m, region))
            elif 'del' in value:
                region = input('Region: ')
                print(delete(y, m, region))
        else:
            continue

        print(f'Time spent: {(process_time() - start_time) // 60} minutes')
        # ~ 2520 seconds