import requests
import re
import io
import psycopg2
import pandas as pd
from psycopg2.extras import execute_values
import pdfplumber
from bs4 import BeautifulSoup
from itertools import chain
from dotenv import load_dotenv
from time import process_time
import os



load_dotenv()

URL = "https://www.rpatyphoon.ru"
URL = URL.rstrip('/')
INVALID_TABLES = {'2023': ('09',)}
EXCEL_PATH = os.path.join(os.path.abspath(os.path.dirname(__file__)), "excel_tables\\")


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
    dep_max REAL,
    dep_avg REAL,
    vol_max REAL,
    vol_avg REAL,
    PRIMARY KEY (date, r_idx),
    FOREIGN KEY (r_idx) REFERENCES regions(r_idx)
)''')

cursor.execute('''CREATE TABLE IF NOT EXISTS air_data (
    date DATE NOT NULL,
    r_idx INTEGER,
    dep_max REAL,
    dep_avg REAL,
    vol_max REAL,
    vol_avg REAL,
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

def f_value(value):
    if not value or value == '' or value == '-':
        return None
    if value.isdigit():
        return int(value)
    try:
        return float(value.replace(',', '.'))
    except (ValueError, AttributeError):
        return value

# ! chunk of shit
def extract_invalid_data(pdf):
    month, air = [], []
    buffer = []
    for page in pdf.pages[3:]:
        tables = page.extract_tables()
        if not tables: continue
        for table in tables:
            for row in table:
                if row[0] is None:
                    continue
                if row[0].endswith('.'):
                    row_num = row[0][:-1]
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
                        buffer.append({
                            'r_name': row[1],
                            'r_idx': f_value(row[2]),
                            'lat': f_value(row[3]),
                            'lon': f_value(row[4]),
                            'dep_max': f_value(row[7]),
                            'dep_avg': f_value(row[8]),
                            'vol_max': f_value(row[11]),
                            'vol_avg': f_value(row[13])
                        })
                    except (AttributeError, IndexError) as e:
                        print(f'Error parsing row {row[0]}: {e}')
                        continue
    if buffer:
        if not month:
            month = buffer.copy()
        else:
            air = buffer.copy()

    return month, air

def extract_data(pdf):
    month, air = [], []
    for page in pdf.pages[3:]:
        tables = page.extract_tables()
        if not tables: continue
        for table in tables:
            for row in table:
                if row[0] is None:
                    continue
                if not row[0].endswith('.'):
                    continue
                if row[1] == '-':
                    continue

                try:
                    d = {
                        'r_name': row[1],
                        'r_idx': f_value(row[2]),
                        'lat': f_value(row[3]),
                        'lon': f_value(row[4]),
                        'dep_max': f_value(row[7]),
                        'dep_avg': f_value(row[8])
                    }
                    
                    if len(row) == 14:
                        month.append({
                            **d,
                            'vol_max': f_value(row[11]),
                            'vol_avg': f_value(row[13])
                        })
                    elif len(row) == 16:
                        air.append({
                            **d,
                            'vol_max': f_value(row[12]),
                            'vol_avg': f_value(row[14])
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
            return extract_invalid_data(pdf)
        return extract_data(pdf)



def fill_excel():
    for period, href in links.items():
        year, month = period.split('-')
        month_data, air_data = get_bulletin(href, year, month)

        if not os.path.exists(EXCEL_PATH): os.mkdir(EXCEL_PATH)

        with pd.ExcelWriter(f'{EXCEL_PATH}{period}.xlsx') as writer:
            df_month = pd.DataFrame(month_data)
            df_air = pd.DataFrame(air_data)
            df_month.to_excel(writer, sheet_name="month", index=False)
            df_air.to_excel(writer, sheet_name="air", index=False)

    return 'excel tables is filled'


def excel_to_db():
    for table in os.listdir(EXCEL_PATH):
        with open(EXCEL_PATH + table, 'rb') as f:
            df_month = pd.read_excel(f, sheet_name='month')
            df_air = pd.read_excel(f, sheet_name='air')
            date = "{}-{}-01".format(*(table.removesuffix('.xlsx')).split('-'))

            month_data = df_month.to_dict('records')
            air_data = df_air.to_dict('records')

            execute_values(cursor,
                'INSERT INTO regions (r_name, r_idx, lat, lon) VALUES %s ON CONFLICT (r_idx) DO UPDATE SET r_name=EXCLUDED.r_name, lat=EXCLUDED.lat, lon=EXCLUDED.lon',
                [(r['r_name'], r['r_idx'], r['lat'], r['lon'])
                    for r in chain(month_data, air_data) if r.get('r_name') and r.get('r_idx')])

            execute_values(cursor,
                '''INSERT INTO month_data
                (date, r_idx, dep_max, dep_avg, vol_max, vol_avg)
                VALUES %s ON CONFLICT (date, r_idx) DO NOTHING''',
                [(date, r['r_idx'], r.get('dep_max'), r.get('dep_avg'), r.get('vol_max'), r.get('vol_avg'))
                    for r in month_data if r.get('r_idx')])

            execute_values(cursor,
                '''INSERT INTO air_data
                (date, r_idx, dep_max, dep_avg, vol_max, vol_avg)
                VALUES %s ON CONFLICT (date, r_idx) DO NOTHING''',
                [(date, r['r_idx'], r.get('dep_max'), r.get('dep_avg'), r.get('vol_max'), r.get('vol_avg'))
                    for r in air_data if r.get('r_idx')])

            conn.commit()
    return 'db is loaded from excel'




def fill_db():
    for period, href in links.items():
        year, month = period.split('-')
        month_data, air_data = get_bulletin(href, year, month)
        date = f"{period}-01"

        execute_values(cursor, 
            'INSERT INTO regions (r_name, r_idx, lat, lon) VALUES %s ON CONFLICT (r_idx) DO UPDATE SET r_name=EXCLUDED.r_name, lat=EXCLUDED.lat, lon=EXCLUDED.lon',
            [(r['r_name'], r['r_idx'], r['lat'], r['lon']) 
                for r in chain(month_data, air_data) if r['r_name'] and r['r_idx']])

        execute_values(cursor, 
            '''INSERT INTO month_data 
            (date, r_idx, dep_max, dep_avg, vol_max, vol_avg)
            VALUES %s ON CONFLICT (date, r_idx) DO NOTHING''',
            [(date, r['r_idx'], r['dep_max'], r['dep_avg'], r['vol_max'], r['vol_avg'])
                for r in month_data if r['r_idx']])

        execute_values(cursor, 
            '''INSERT INTO air_data 
            (date, r_idx, dep_max, dep_avg, vol_max, vol_avg)
            VALUES %s ON CONFLICT (date, r_idx) DO NOTHING''',
            [(date, r['r_idx'], r['dep_max'], r['dep_avg'], r['vol_max'], r['vol_avg'])
                for r in air_data if r['r_idx']])

        conn.commit()
    return 'db is loaded'


def create(year, month):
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
        (date, r_idx, dep_max, dep_avg, vol_max, vol_avg)
        VALUES %s ON CONFLICT (date, r_idx) DO NOTHING''',
        [(date, r['r_idx'], r['dep_max'], r['dep_avg'], r['vol_max'], r['vol_avg'])
            for r in month_data if r['r_idx']])
    
    execute_values(cursor, 
        '''INSERT INTO air_data 
        (date, r_idx, dep_max, dep_avg, vol_max, vol_avg)
        VALUES %s ON CONFLICT (date, r_idx) DO NOTHING''',
        [(date, r['r_idx'], r['dep_max'], r['dep_avg'], r['vol_max'], r['vol_avg'])
            for r in air_data if r['r_idx']])
    
    conn.commit()
    return 'created'


def read(y, m, idx: int = None):
    date = f"{y}-{m}-01"
    if idx:
        cursor.execute('''SELECT r.*, m.* FROM regions r
            LEFT JOIN month_data m ON r.r_idx = m.r_idx AND m.date = %s
            WHERE r.r_idx = %s''', (date, idx))
        month_result = cursor.fetchall()
        cursor.execute('''SELECT r.*, a.* FROM regions r
            LEFT JOIN air_data a ON r.r_idx = a.r_idx AND a.date = %s
            WHERE r.r_idx = %s''', (date, idx))
        air_result = cursor.fetchall()
        return month_result, air_result
    
    cursor.execute('''SELECT r.*, m.* FROM regions r
        JOIN month_data m ON r.r_idx = m.r_idx
        WHERE m.date = %s''', (date,))
    months = cursor.fetchall()
    cursor.execute('''SELECT r.*, a.* FROM regions r
        JOIN air_data a ON r.r_idx = a.r_idx
        WHERE a.date = %s''', (date,))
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
    # print(fill_excel())
    print(excel_to_db())
#     commands = '''fill_db - fill db
# clear - full clear db
# remove - remove tables with new structure
# create - add row
# read - get row
# update - update row
# del - clear row'''
    
#     while True:
#         try:
#             value = input(f'{commands}\n ? Enter a command - ')
#             start_time = process_time()
#         except KeyboardInterrupt:
#             exit()
        
#         if 'rm' in value:
#             print(remove_tables())
#         elif 'fill_db' in value:
#             print(fill_db())
#         elif 'clr' in value:
#             print(clear_db())
#         elif 'create' in value or 'read' in value or 'upt' in value or 'del' in value:
#             try:
#                 y = re.search(r'(?<!\d)\d{4}(?!\d)', value).group()
#                 m = re.search(r'(?<!\d)\d{2}(?!\d)', value).group()
#             except AttributeError:
#                 print('format <command> [<year> <month> or <month> <year>]')
#                 continue
            
#             if 'create' in value:
#                 print(create(y, m))
#             elif 'read' in value:
#                 r_idx = input('Region index: ')
#                 print(read(y, m, idx=r_idx), sep='\n')
#             elif 'upt' in value:
#                 region = input('Region: ')
#                 print(update(y, m, region))
#             elif 'del' in value:
#                 region = input('Region: ')
#                 print(delete(y, m, region))
#         else:
#             continue

#         print(f'Time spent: {(process_time() - start_time):2}')