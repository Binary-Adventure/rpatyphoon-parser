import asyncio
import aiohttp
import io
import sqlite3
import pdfplumber
import re
from bs4 import BeautifulSoup
from os import path
from concurrent.futures import ProcessPoolExecutor
from itertools import chain
import time
import aiofiles


URL = "https://www.rpatyphoon.ru"
URL_BASE = URL.rstrip('/')
DATABASE = "async_rpatyphoon.db"
INVALID_TABLES = {'2023': ('09',)} # , '2013': ('05',)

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

def f_value(value):
    if not value or value == '' or value == '-':
        return None
    if value.isdigit():
        return int(value)
    try:
        return float(value.replace(',', '.'))
    except (ValueError, AttributeError):
        return value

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
                            "r_name": row[1],
                            "r_idx": f_value(row[2]),
                            "lat": f_value(row[3]),
                            "lon": f_value(row[4]),
                            "dep_max": f_value(row[7]),
                            "dep_avg": f_value(row[8]),
                            "vol_max": f_value(row[11]),
                            "vol_avg": f_value(row[13])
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
                if row[0] == '' or row[0] is None:
                    continue
                row_len = len(row)
                if row_len < 14 or not row[0].endswith('.'):
                    continue
                if row[1] == '-':
                    continue

                try:
                    d = {
                        "r_name": row[1],
                        "r_idx": f_value(row[2]),
                        "lat": f_value(row[3]),
                        "lon": f_value(row[4]),
                        "dep_date": f_value(row[5]),
                        "dep_days_to_meas": f_value(row[6]),
                        "dep_max": f_value(row[7]),
                        "dep_avg": f_value(row[8])
                    }
                    
                    if row_len == 14:
                        month.append({
                            **d,
                            "vol_date": f_value(row[9]),
                            "vol_days_to_meas": f_value(row[10]),
                            "vol_max": f_value(row[11]),
                            "sb": f_value(row[12]),
                            "vol_avg": f_value(row[13])
                        })
                    elif row_len == 16:
                        air.append({
                            **d,
                            "dep_n_meas": f_value(row[9]),
                            "vol_date": f_value(row[10]),
                            "vol_days_to_meas": f_value(row[11]),
                            "vol_max": f_value(row[12]),
                            "sb": f_value(row[13]),
                            "vol_avg": f_value(row[14]),
                            "vol_n_meas": f_value(row[15])
                        })
                except (AttributeError, IndexError):
                    continue
    return month, air

async def parse_pdf(session, period, href, queue, semaphore, executor):
    """Асинхронный парсинг PDF и добавление в очередь"""
    async with semaphore:
        try:
            full_url = URL_BASE + href
            async with session.get(full_url) as response:
                content = await response.read()
                
            y, m = period.split('-')
            loop = asyncio.get_event_loop()
            with pdfplumber.open(io.BytesIO(content)) as pdf:
                month_data, air_data = await loop.run_in_executor(executor, extract_invalid_data if y in INVALID_TABLES and m in INVALID_TABLES[y] else extract_data, pdf)
            
            # ? export to dict files
            # async with aiofiles.open(path.join(path.join(path.abspath(path.dirname(__file__)), "files\\"), f'{period}.py'), 'w', encoding='utf-8') as file:
            #     await file.write('{\n' + f'"month": {month_data},\n"air": {air_data}\n' + '}')


            await queue.put((period, month_data, air_data))
            print(f"✓ {period}")
        except Exception as e:
            print(f"✗ {period}: {type(e).__name__}")
            print(e)

async def producer(links, queue):
    """Производитель: парсит PDF и добавляет в очередь"""
    timeout = aiohttp.ClientTimeout(total=90, connect=30, sock_read=60)
    connector = aiohttp.TCPConnector(limit=20, limit_per_host=10, ttl_dns_cache=300)
    semaphore = asyncio.Semaphore(20)
    
    with ProcessPoolExecutor(max_workers=6) as executor:
        async with aiohttp.ClientSession(timeout=timeout, connector=connector) as session:
            tasks = [parse_pdf(session, period, href, queue, semaphore, executor) 
                     for period, href in links.items()]
            await asyncio.gather(*tasks, return_exceptions=True)
    await queue.put(None)

async def consumer(queue):
    """Потребитель: ожидает данные из очереди и записывает в БД"""
    batch = []
    while True:
        item = await queue.get()
        if item is None:
            if batch:
                _save_batch(batch)
            break
        
        batch.append(item)
        if len(batch) >= 12:
            _save_batch(batch)
            batch = []
        queue.task_done()

def _save_batch(batch):
    """Пакетная запись в БД"""
    conn.execute("BEGIN TRANSACTION")
    try:
        for period, month_data, air_data in batch:
            year, month = period.split('-')
            
            if month_data or air_data:
                cursor.executemany('INSERT OR REPLACE INTO regions (r_name, r_idx, lat, lon) VALUES (?, ?, ?, ?)',
                    [(r['r_name'], r['r_idx'], r['lat'], r['lon']) 
                        for r in chain(month_data, air_data) if r['r_name'] and r['r_idx']])

                if month_data:
                    cursor.executemany('''INSERT OR IGNORE INTO month_data 
                        (year, month, r_idx, dep_max, dep_avg, dep_date, dep_days_to_meas,
                        vol_date, vol_days_to_meas, vol_max, sb, vol_avg)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
                        [(year, month, r['r_idx'], r['dep_max'], r['dep_avg'], 
                            r['dep_date'], r['dep_days_to_meas'], r['vol_date'], 
                            r['vol_days_to_meas'], r['vol_max'], r['sb'], r['vol_avg'])
                            for r in month_data if r['r_idx']])

                if air_data:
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
        print(f"💾 {len(batch)}")
    except Exception as e:
        conn.rollback()
        print(f"❌ Batch save error: {e}")

async def fill_db_async():
    """Главная функция асинхронной загрузки"""
    links = await get_links()
    # links = {'2023-09': '/upload/medialibrary/spravki/byulleten_rorf_09_2023.pdf'}
    print(f"📥 Found {len(links)} files to process")
    queue = asyncio.Queue(maxsize=20)
    
    await asyncio.gather(
        producer(links, queue),
        consumer(queue)
    )
    return 'db is loaded'

if __name__ == '__main__':
    start = time.time()
    asyncio.run(fill_db_async())
    print(f"\n⏱️  Total time: {time.time() - start:.2f}s")
    # ~ 800 seconds
