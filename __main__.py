import requests
import re
import io
import psycopg2
from psycopg2.extras import execute_values
import pdfplumber
from bs4 import BeautifulSoup
from time import process_time
from itertools import chain
from dotenv import load_dotenv
import os

# ! not working because date range is broken
raise "shit date-range"

load_dotenv()

URL = "https://www.rpatyphoon.ru"
URL = URL.rstrip('/')
INVALID_TABLES = {'2023': ('09',), '2013': ('05',)}


conn = psycopg2.connect(
    host=os.getenv('DB_HOST'),
    port=os.getenv('DB_PORT'),
    database=os.getenv('DB_NAME'),
    user=os.getenv('DB_USER'),
    password=os.getenv('DB_PASSWORD')
)

conn.autocommit = False

cursor = conn.cursor()

def remove_tables():
    cursor.execute("DROP TABLE IF EXISTS air_data CASCADE")
    cursor.execute("DROP TABLE IF EXISTS month_data CASCADE")
    cursor.execute("DROP TABLE IF EXISTS regions CASCADE")
    conn.commit()
    return 'tables removed'

def clear_db():
    cursor.execute("DELETE FROM month_data")
    cursor.execute("DELETE FROM air_data")
    cursor.execute("DELETE FROM regions")
    conn.commit()
    return 'cleared'

cursor.execute('''CREATE TABLE IF NOT EXISTS regions (
    r_name TEXT NOT NULL,
    r_idx INTEGER PRIMARY KEY,
    lat REAL NOT NULL,
    lon REAL NOT NULL
)''')

cursor.execute('''CREATE TABLE IF NOT EXISTS month_data (
    date DATE NOT NULL,
    r_idx INTEGER,
    dep_date daterange,
    dep_days_to_meas INTEGER,
    dep_max REAL,
    dep_avg REAL,
    vol_date daterange,
    vol_days_to_meas INTEGER,
    vol_max REAL,
    sb TEXT,
    vol_avg REAL,
    PRIMARY KEY (date, r_idx),
    FOREIGN KEY (r_idx) REFERENCES regions(r_idx)
)''')

cursor.execute('''CREATE TABLE IF NOT EXISTS air_data (
    date DATE NOT NULL,
    r_idx INTEGER,
    dep_date daterange,
    dep_days_to_meas INTEGER,
    dep_max REAL,
    dep_avg REAL,
    dep_n_meas INTEGER,
    vol_date daterange,
    vol_days_to_meas INTEGER,
    vol_max REAL,
    sb TEXT,
    vol_avg REAL,
    vol_n_meas INTEGER,
    PRIMARY KEY (date, r_idx),
    FOREIGN KEY (r_idx) REFERENCES regions(r_idx)
)''')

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

links = get_links()

def parse_date_to_range(value, year, month):
    if not value or value == '' or value == '-':
        return None
    if '-' in str(value) and len(str(value).split('-')) == 2:
        start, end = str(value).split('-')
        try:
            start_date = f"{year}-{month}-{int(start):02d}"
            end_date = f"{year}-{month}-{int(end):02d}"
            return f'[{start_date},{end_date}]'
        except (ValueError, TypeError):
            return None
    return None

def f_value(value):
    if not value or value == '' or value == '-':
        return None
    if value.isdigit():
        return int(value)
    try:
        return float(value.replace(',', '.'))
    except (ValueError, AttributeError):
        return value



def extract_invalid_data(pdf, date: tuple):
    month, air = [], []
    buffer = []
    for page in pdf.pages[3:]:
        tables = page.extract_tables()
        if not tables: continue
        for table in tables:
            for row in table:
                if row[0] is None:
                    continue
                if not row[1] or row[1] == '-':
                    continue
                if row[0].endswith('.'):
                    row_num = row[0][:-1]
                    if row_num.isdigit():
                        row_num = int(row_num)
                    else: continue

                    if row_num == 1 and buffer:
                        len_buff = len(buffer)
                        if len_buff > 150:
                            month = buffer.copy()
                        elif len_buff < 100:
                            air = buffer.copy()
                        buffer = []
                    
                    try:
                        buffer.append({
                            'r_name': row[1],
                            'r_idx': f_value(row[2]),
                            'lat': f_value(row[3]),
                            'lon': f_value(row[4]),
                            'dep_date': parse_date_to_range(row[5], date[0], date[1]),
                            'dep_days_to_meas': f_value(row[6]),
                            'dep_max': f_value(row[7]),
                            'dep_avg': f_value(row[8]),
                            'dep_n_meas': None,
                            'vol_date': parse_date_to_range(row[9], date[0], date[1]),
                            'vol_days_to_meas': f_value(row[10]),
                            'vol_max': f_value(row[11]),
                            'sb': f_value(row[12]),
                            'vol_avg': f_value(row[13]),
                            'vol_n_meas': None
                        })
                    except (AttributeError, IndexError) as e:
                        print(f'Error parsing row {row[0]}: {e}')
                        continue
    if buffer:
        len_buff = len(buffer)
        if len_buff > 150:
            month = buffer.copy()
        elif len_buff < 100:
            air = buffer.copy()

    return month, air

def extract_data(pdf, date: tuple):
    month, air = [], []
    for page in pdf.pages[3:]:
        tables = page.extract_tables()
        if not tables: continue
        for table in tables:
            for row in table:
                len_row = len(row)
                if row[0] is None:
                    continue
                if not row[0].endswith('.'):
                    continue

                try:
                    d = {
                        'r_name': row[1],
                        'r_idx': f_value(row[2]),
                        'lat': f_value(row[3]),
                        'lon': f_value(row[4]),
                        'dep_date': parse_date_to_range(row[5], date[0], date[1]),
                        'dep_days_to_meas': f_value(row[6]),
                        'dep_max': f_value(row[7]),
                        'dep_avg': f_value(row[8])
                    }
                    
                    if len_row == 14:
                        month.append({
                            **d,
                            'vol_date': parse_date_to_range(row[9], date[0], date[1]),
                            'vol_days_to_meas': f_value(row[10]),
                            'vol_max': f_value(row[11]),
                            'sb': f_value(row[12]),
                            'vol_avg': f_value(row[13])
                        })
                    elif len_row == 16:
                        air.append({
                            **d,
                            'dep_n_meas': f_value(row[9]),
                            'vol_date': parse_date_to_range(row[10], date[0], date[1]),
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

def get_bulletin(href, year, month):
    response = requests.get(URL+href, timeout=10)
    response.raise_for_status()
    with pdfplumber.open(io.BytesIO(response.content)) as pdf:
        if year in INVALID_TABLES and month in INVALID_TABLES[year]:
            return extract_invalid_data(pdf, (year, month,))
        else:
            return extract_data(pdf, (year, month,))


def fill_db():
    # links = get_links()
    for period, href in reversed(links.items()):
        year, month = period.split('-')
        month_data, air_data = get_bulletin(href, year, month)
        date = f"{period}-01"

        execute_values(cursor, 
            'INSERT INTO regions (r_name, r_idx, lat, lon) VALUES %s ON CONFLICT (r_idx) DO UPDATE SET r_name=EXCLUDED.r_name, lat=EXCLUDED.lat, lon=EXCLUDED.lon',
            [(r['r_name'], r['r_idx'], r['lat'], r['lon']) 
                for r in chain(month_data, air_data) if r['r_name'] and r['r_idx']])

        execute_values(cursor, 
            '''INSERT INTO month_data 
            (date, r_idx, dep_date, dep_days_to_meas, dep_max, dep_avg,
            vol_date, vol_days_to_meas, vol_max, sb, vol_avg)
            VALUES %s ON CONFLICT (date, r_idx) DO NOTHING''',
            [(date, r['r_idx'], r['dep_date'], r['dep_days_to_meas'], 
                r['dep_max'], r['dep_avg'], r['vol_date'], r['vol_days_to_meas'], 
                r['vol_max'], r['sb'], r['vol_avg'])
                for r in month_data if r['r_idx']])

        execute_values(cursor, 
            '''INSERT INTO air_data 
            (date, r_idx, dep_date, dep_days_to_meas, dep_max, dep_avg, dep_n_meas,
            vol_date, vol_days_to_meas, vol_max, sb, vol_avg, vol_n_meas)
            VALUES %s ON CONFLICT (date, r_idx) DO NOTHING''',
            [(date, r['r_idx'], r['dep_date'], r['dep_days_to_meas'], 
                r['dep_max'], r['dep_avg'], r['dep_n_meas'],
                r['vol_date'], r['vol_days_to_meas'], r['vol_max'], 
                r['sb'], r['vol_avg'], r['vol_n_meas'])
                for r in air_data if r['r_idx']])

        conn.commit()
    return 'db is loaded'


def create(year, month):
    # links = get_links()
    period = f"{year}-{month}"
    if period not in links:
        return 'No data'
    
    month_data, air_data = get_bulletin(links[period], year, month)
    date = f"{period}-01"

    execute_values(cursor, 
        'INSERT INTO regions (r_name, r_idx, lat, lon) VALUES %s ON CONFLICT (r_idx) DO UPDATE SET r_name=EXCLUDED.r_name, lat=EXCLUDED.lat, lon=EXCLUDED.lon',
        [(r['r_name'], r['r_idx'], r['lat'], r['lon']) 
            for r in chain(month_data, air_data) if r['r_name'] and r['r_idx']])

    execute_values(cursor, 
        '''INSERT INTO month_data 
        (date, r_idx, dep_date, dep_days_to_meas, dep_max, dep_avg,
        vol_date, vol_days_to_meas, vol_max, sb, vol_avg)
        VALUES %s ON CONFLICT (date, r_idx) DO NOTHING''',
        [(date, r['r_idx'], r['dep_date'], r['dep_days_to_meas'], 
            r['dep_max'], r['dep_avg'], r['vol_date'], r['vol_days_to_meas'], 
            r['vol_max'], r['sb'], r['vol_avg'])
            for r in month_data if r['r_idx']])
    
    execute_values(cursor, 
        '''INSERT INTO air_data 
        (date, r_idx, dep_date, dep_days_to_meas, dep_max, dep_avg, dep_n_meas,
        vol_date, vol_days_to_meas, vol_max, sb, vol_avg, vol_n_meas)
        VALUES %s ON CONFLICT (date, r_idx) DO NOTHING''',
        [(date, r['r_idx'], r['dep_date'], r['dep_days_to_meas'], 
            r['dep_max'], r['dep_avg'], r['dep_n_meas'],
            r['vol_date'], r['vol_days_to_meas'], r['vol_max'], 
            r['sb'], r['vol_avg'], r['vol_n_meas'])
            for r in air_data if r['r_idx']])
    
    conn.commit()
    return 'created'


def read(y, m, idx: int = None):
    if idx:
        cursor.execute('''SELECT r.*, m.* FROM regions r
            LEFT JOIN month_data m ON r.r_idx = m.r_idx AND m.year = %s AND m.month = %s
            WHERE r.r_idx = %s''', (y, m, idx))
        month_result = cursor.fetchall()
        cursor.execute('''SELECT r.*, a.* FROM regions r
            LEFT JOIN air_data a ON r.r_idx = a.r_idx AND a.year = %s AND a.month = %s
            WHERE r.r_idx = %s''', (y, m, idx))
        air_result = cursor.fetchall()
        return month_result, air_result
    
    cursor.execute('''SELECT r.*, m.* FROM regions r
        JOIN month_data m ON r.r_idx = m.r_idx
        WHERE m.year = %s AND m.month = %s''', (y, m))
    months = cursor.fetchall()
    cursor.execute('''SELECT r.*, a.* FROM regions r
        JOIN air_data a ON r.r_idx = a.r_idx
        WHERE a.year = %s AND a.month = %s''', (y, m))
    airs = cursor.fetchall()
    return months, airs


def update(y, m, r_idx, **kwargs):
    cursor.execute("SELECT 1 FROM air_data WHERE year = %s AND month = %s AND r_idx = %s", (y, m, r_idx))
    is_air = cursor.fetchone() is not None
    
    if is_air:
        set_clause = ', '.join(f"{k} = %s" for k in kwargs.keys())
        cursor.execute("UPDATE air_data SET %s WHERE year = %s AND month = %s AND r_idx = %s",
                      (set_clause, *kwargs.values(), y, m, r_idx))
    else:
        set_clause = ', '.join(f"{k} = %s" for k in kwargs.keys())
        cursor.execute("UPDATE month_data SET %s WHERE year = %s AND month = %s AND r_idx = %s",
                      (set_clause, *kwargs.values(), y, m, r_idx))
    conn.commit()
    return 'updated' if cursor.rowcount > 0 else 'not found'


def delete(y, m, r_idx=None):
    if r_idx:
        cursor.execute("DELETE FROM month_data WHERE year = %s AND month = %s AND r_idx = %s", (y, m, r_idx))
        count1 = cursor.rowcount
        cursor.execute("DELETE FROM air_data WHERE year = %s AND month = %s AND r_idx = %s", (y, m, r_idx))
        count2 = cursor.rowcount
    else:
        cursor.execute("DELETE FROM month_data WHERE year = %s AND month = %s", (y, m))
        count1 = cursor.rowcount
        cursor.execute("DELETE FROM air_data WHERE year = %s AND month = %s", (y, m))
        count2 = cursor.rowcount
    conn.commit()
    return f'deleted {count1 + count2} rows' if count1 + count2 > 0 else 'not found'


if __name__ == "__main__":
    commands = '''fill_db - fill db
clear - full clear db
remove - remove tables with new structure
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
        
        if 'rm' in value:
            print(remove_tables())
        elif 'fill_db' in value:
            print(fill_db())
        elif 'clr' in value:
            print(clear_db())
        elif 'create' in value or 'read' in value or 'upt' in value or 'del' in value:
            try:
                y = re.search(r'(?<!\d)\d{4}(?!\d)', value).group()
                m = re.search(r'(?<!\d)\d{2}(?!\d)', value).group()
            except AttributeError:
                print('format <command> [<year> <month> or <month> <year>]')
                continue
            
            if 'create' in value:
                print(create(y, m))
            elif 'read' in value:
                r_idx = input('Region index: ')
                print(read(y, m, idx=r_idx), sep='\n')
            elif 'upt' in value:
                region = input('Region: ')
                print(update(y, m, region))
            elif 'del' in value:
                region = input('Region: ')
                print(delete(y, m, region))
        else:
            continue

        print(f'Time spent: {(process_time() - start_time):2}')