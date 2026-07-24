import asyncio
import aiohttp
import io
import psycopg2
from psycopg2.extras import execute_values
import pdfplumber
import re
from bs4 import BeautifulSoup
from concurrent.futures import ProcessPoolExecutor
from itertools import chain
from time import time
from dotenv import load_dotenv
import os

load_dotenv()

URL = "https://www.rpatyphoon.ru"
URL_BASE = URL.rstrip('/')
INVALID_TABLES = {2023: (9,), 2013: (5,)}
INVALID_TABLES = [f'{y}-{m[0] if m[0] > 9 else f"0{m[0]}"}' for y, m in INVALID_TABLES.items()]

conn = psycopg2.connect(
    host=os.getenv('DB_HOST'),
    port=os.getenv('DB_PORT'),
    database=os.getenv('DB_NAME'),
    user=os.getenv('DB_USER'),
    password=os.getenv('DB_PASSWORD')
)
conn.autocommit = False
cursor = conn.cursor()

def recreate():
    cursor.execute("DROP TABLE IF EXISTS air_data CASCADE")
    cursor.execute("DROP TABLE IF EXISTS month_data CASCADE")
    cursor.execute("DROP TABLE IF EXISTS regions CASCADE")
    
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
        dep_date int4range,
        dep_days_to_meas INTEGER,
        dep_max REAL,
        dep_avg REAL,
        vol_date int4range,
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
        PRIMARY KEY (year, month, r_idx),
        FOREIGN KEY (r_idx) REFERENCES regions(r_idx)
    )''')

    conn.commit()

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
    dep_date int4range,
    dep_days_to_meas INTEGER,
    dep_max REAL,
    dep_avg REAL,
    vol_date int4range,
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
    PRIMARY KEY (year, month, r_idx),
    FOREIGN KEY (r_idx) REFERENCES regions(r_idx)
)''')

cursor.execute("CREATE INDEX IF NOT EXISTS idx_month_year_month ON month_data(year, month)")
cursor.execute("CREATE INDEX IF NOT EXISTS idx_air_year_month ON air_data(year, month)")
conn.commit()

async def get_links():
    timeout = aiohttp.ClientTimeout(total=30)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.get(f"{URL}/products/pollution-media.php") as response:
            text = await response.text()
            soup = BeautifulSoup(text, 'lxml')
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

def parse_date_to_range(value):
    if not value or value == '' or value == '-':
        return None
    if '-' in str(value) and len(str(value).split('-')) == 2:
        start, end = str(value).split('-')
        try:
            start, end = int(start), int(end)
            if start > end:
                start, end = end, start
            return f'[{start},{end}]'
        except ValueError:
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

def extract_data(content):
    month, air = [], []
    with pdfplumber.open(io.BytesIO(content)) as pdf:
        for page in pdf.pages[3:]:
            tables = page.extract_tables()
            if not tables: continue
            for table in tables:
                for row in table:
                    if row[0] == '' or row[0] is None:
                        continue
                    row_len = len(row)
                    if row_len < 14 or not row[0] or not row[0].endswith('.'):
                        continue
                    
                    try:
                        d = {
                            'r_name': row[1],
                            'r_idx': f_value(row[2]),
                            'lat': f_value(row[3]),
                            'lon': f_value(row[4]),
                            'dep_date': parse_date_to_range(row[5]),
                            'dep_days_to_meas': f_value(row[6]),
                            'dep_max': f_value(row[7]),
                            'dep_avg': f_value(row[8])
                        }
                        
                        if row_len == 14:
                            month.append({
                                **d,
                                'vol_date': parse_date_to_range(row[9]),
                                'vol_days_to_meas': f_value(row[10]),
                                'vol_max': f_value(row[11]),
                                'sb': f_value(row[12]),
                                'vol_avg': f_value(row[13])
                            })
                        elif row_len == 16:
                            air.append({
                                **d,
                                'dep_n_meas': f_value(row[9]),
                                'vol_date': parse_date_to_range(row[10]),
                                'vol_days_to_meas': f_value(row[11]),
                                'vol_max': f_value(row[12]),
                                'sb': f_value(row[13]),
                                'vol_avg': f_value(row[14]),
                                'vol_n_meas': f_value(row[15])
                            })
                    except (AttributeError, IndexError):
                        continue
    return month, air

async def parse_pdf(session, period, href, queue, semaphore, executor):
    async with semaphore:
        try:
            full_url = URL_BASE + href
            async with session.get(full_url) as response:
                content = await response.read()
                
            loop = asyncio.get_event_loop()
            month_data, air_data = await loop.run_in_executor(executor, extract_data, content)
            
            await queue.put((period, month_data, air_data))
            print(f"✓ {period}")
        except Exception as e:
            print(f"✗ {period}: {type(e).__name__}")

async def producer(links, queue):
    timeout = aiohttp.ClientTimeout(total=90, connect=30, sock_read=60)
    connector = aiohttp.TCPConnector(limit=20, limit_per_host=10, ttl_dns_cache=300)
    semaphore = asyncio.Semaphore(20)

    with ProcessPoolExecutor(max_workers=4) as executor:
        async with aiohttp.ClientSession(timeout=timeout, connector=connector) as session:
            tasks = [parse_pdf(session, period, href, queue, semaphore, executor) 
                    for period, href in links.items() if period not in INVALID_TABLES]
            await asyncio.gather(*tasks, return_exceptions=True)
    await queue.put(None)

async def consumer(queue):
    batch = []
    while True:
        item = await queue.get()
        if item is None:
            if batch:
                _save_batch(batch)
            break
        
        batch.append(item)
        if len(batch) >= 10:
            _save_batch(batch)
            batch = []
        queue.task_done()

def _save_batch(batch):
    try:
        for period, month_data, air_data in batch:
            year, month = period.split('-')
            
            if month_data or air_data:
                execute_values(cursor, 
                    'INSERT INTO regions (r_name, r_idx, lat, lon) VALUES %s ON CONFLICT (r_idx) DO UPDATE SET r_name=EXCLUDED.r_name, lat=EXCLUDED.lat, lon=EXCLUDED.lon',
                    [(r['r_name'], r['r_idx'], r['lat'], r['lon']) 
                        for r in chain(month_data, air_data) if r['r_name'] and r['r_idx']])

                if month_data:
                    execute_values(cursor, 
                        '''INSERT INTO month_data 
                        (year, month, r_idx, dep_max, dep_avg, dep_date, dep_days_to_meas,
                        vol_date, vol_days_to_meas, vol_max, sb, vol_avg)
                        VALUES %s ON CONFLICT (year, month, r_idx) DO NOTHING''',
                        [(year, month, r['r_idx'], r['dep_max'], r['dep_avg'], 
                            r['dep_date'], r['dep_days_to_meas'], r['vol_date'], 
                            r['vol_days_to_meas'], r['vol_max'], r['sb'], r['vol_avg'])
                            for r in month_data if r['r_idx']])

                if air_data:
                    execute_values(cursor, 
                        '''INSERT INTO air_data 
                        (year, month, r_idx, dep_max, dep_avg, dep_n_meas, dep_date, dep_days_to_meas,
                        vol_date, vol_days_to_meas, vol_max, sb, vol_avg, vol_n_meas)
                        VALUES %s ON CONFLICT (year, month, r_idx) DO NOTHING''',
                        [(year, month, r['r_idx'], r['dep_max'], r['dep_avg'], 
                            r['dep_n_meas'], r['dep_date'], r['dep_days_to_meas'],
                            r['vol_date'], r['vol_days_to_meas'], r['vol_max'], 
                            r['sb'], r['vol_avg'], r['vol_n_meas'])
                            for r in air_data if r['r_idx']])
        
        conn.commit()
        print(f"💾 {len(batch)}")
    except Exception as e:
        conn.rollback()
        print(f"❌ Batch save error: {e}")

async def fill_db_async():
    links = await get_links()
    print(f"📥 Found {len(links)} files to process")
    queue = asyncio.Queue(maxsize=20)
    
    await asyncio.gather(
        producer(links, queue),
        consumer(queue)
    )
    return 'db is loaded'

if __name__ == '__main__':
    recreate()
    start = time()
    asyncio.run(fill_db_async())
    print(f"\n⏱️  Total time: {time() - start:.2f}s")