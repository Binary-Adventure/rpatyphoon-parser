import requests
import re
import io
import sqlite3
import pdfplumber
import socket

from os import path
from bs4 import BeautifulSoup


def check_internet_connection():
    try:
        socket.create_connection(("yandex.ru", 80))
        return True
    except OSError:
        return False

if not check_internet_connection():
    raise "No internet connection."

URL = "https://www.rpatyphoon.ru"
DATABASE = "rpatyphoon.db"

HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
}

db_path = path.join(path.abspath(path.dirname(__file__)), DATABASE)
conn = sqlite3.connect(db_path)
cursor = conn.cursor()
cursor.execute('''CREATE TABLE IF NOT EXISTS  tables (
                    year INTEGER,
                    month INTEGER,
                    region TEXT,
                    max_val INTEGER,
                    avg_val INTEGER
                )''')
cursor.execute('''CREATE UNIQUE INDEX IF NOT EXISTS idx_unique_entry ON tables (year, month, region);''')
conn.commit()



response = requests.get(f"{URL}/products/pollution-media.php", headers=HEADERS, timeout=10)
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

# data = {'2025-01': '/upload/medialibrary/spravki/byulleten_rorf_01_2025.pdf', '2025-02': '/upload/medialibrary/spravki/byulleten_rorf_02_2025.pdf', '2025-03': '/upload/medialibrary/spravki/byulleten_rorf_03_2025.pdf', '2025-04': '/upload/medialibrary/spravki/byulleten_rorf_04_2025.pdf', '2025-05': '/upload/medialibrary/spravki/byulleten_rorf_05_2025.pdf', '2025-06': '/upload/medialibrary/spravki/byulleten_rorf_06_2025.pdf', '2025-07': '/upload/medialibrary/spravki/byulleten_rorf_07_2025.pdf', '2025-08': '/upload/medialibrary/spravki/byulleten_rorf_08_2025.pdf', '2025-09': '/upload/medialibrary/spravki/byulleten_rorf_09_2025.pdf', '2025-10': '/upload/medialibrary/spravki/byulleten_rorf_10_2025.pdf', '2024-01': '/upload/medialibrary/spravki/byulleten_rorf_01_2024.pdf', '2024-02': '/upload/medialibrary/spravki/byulleten_rorf_02_2024.pdf', '2024-03': '/upload/medialibrary/spravki/byulleten_rorf_03_2024.pdf', '2024-04': '/upload/medialibrary/spravki/byulleten_rorf_04_2024.pdf', '2024-05': '/upload/medialibrary/spravki/byulleten_rorf_05_2024.pdf', '2024-06': '/upload/medialibrary/spravki/byulleten_rorf_06_2024.pdf', '2024-07': '/upload/medialibrary/spravki/byulleten_rorf_07_2024.pdf', '2024-08': '/upload/medialibrary/spravki/byulleten_rorf_08_2024.pdf', '2024-09': '/upload/medialibrary/spravki/byulleten_rorf_09_2024.pdf', '2024-10': '/upload/medialibrary/spravki/byulleten_rorf_10_2024.pdf', '2024-11': '/upload/medialibrary/spravki/byulleten_rorf_11_2024.pdf', '2024-12': '/upload/medialibrary/spravki/byulleten_rorf_12_2024.pdf', '2023-01': '/upload/medialibrary/spravki/byulleten_rorf_01_2023.pdf', '2023-02': '/upload/medialibrary/spravki/byulleten_rorf_02_2023.pdf', '2023-03': '/upload/medialibrary/spravki/byulleten_rorf_03_2023.pdf', '2023-04': '/upload/medialibrary/spravki/byulleten_rorf_04_2023.pdf', '2023-05': '/upload/medialibrary/spravki/byulleten_rorf_05_2023.pdf', '2023-06': '/upload/medialibrary/spravki/byulleten_rorf_06_2023.pdf', '2023-07': '/upload/medialibrary/spravki/byulleten_rorf_07_2023.pdf', '2023-08': '/upload/medialibrary/spravki/byulleten_rorf_08_2023.pdf', '2023-09': '/upload/medialibrary/spravki/byulleten_rorf_09_2023.pdf', '2023-10': '/upload/medialibrary/spravki/byulleten_rorf_10_2023.pdf', '2023-11': '/upload/medialibrary/spravki/byulleten_rorf_11_2023.pdf', '2023-12': '/upload/medialibrary/spravki/byulleten_rorf_12_2023.pdf', '2022-01': '/upload/medialibrary/spravki/byulleten_rorf_01_2022.pdf', '2022-02': '/upload/medialibrary/spravki/byulleten_rorf_02_2022.pdf', '2022-03': '/upload/medialibrary/spravki/byulleten_rorf_03_2022.pdf', '2022-04': '/upload/medialibrary/spravki/byulleten_rorf_04_2022.pdf', '2022-05': '/upload/medialibrary/spravki/byulleten_rorf_05_2022.pdf', '2022-06': '/upload/medialibrary/spravki/byulleten_rorf_06_2022.pdf', '2022-07': '/upload/medialibrary/spravki/byulleten_rorf_07_2022.pdf', '2022-08': '/upload/medialibrary/spravki/byulleten_rorf_08_2022.pdf', '2022-09': '/upload/medialibrary/spravki/byulleten_rorf_09_2022.pdf', '2022-10': '/upload/medialibrary/spravki/byulleten_rorf_10_2022.pdf', '2022-12': '/upload/medialibrary/spravki/byulleten_rorf_12_2022.pdf', '2021-01': '/upload/medialibrary/spravki/byulleten_rorf_01_2021.pdf', '2021-02': '/upload/medialibrary/spravki/byulleten_rorf_02_2021.pdf', '2021-03': '/upload/medialibrary/spravki/byulleten_rorf_03_2021.pdf', '2021-04': '/upload/medialibrary/spravki/byulleten_rorf_04_2021.pdf', '2021-05': '/upload/medialibrary/spravki/byulleten_rorf_05_2021.pdf', '2021-06': '/upload/medialibrary/spravki/byulleten_rorf_06_2021.pdf', '2021-07': '/upload/medialibrary/spravki/byulleten_rorf_07_2021.pdf', '2021-08': '/upload/medialibrary/spravki/byulleten_rorf_08_2021.pdf', '2021-09': '/upload/medialibrary/spravki/byulleten_rorf_09_2021.pdf', '2021-10': '/upload/medialibrary/spravki/byulleten_rorf_10_2021.pdf', '2021-11': '/upload/medialibrary/spravki/byulleten_rorf_11_2021.pdf', '2021-12': '/upload/medialibrary/spravki/byulleten_rorf_12_2021.pdf', '2020-01': '/upload/medialibrary/spravki/byulleten_rorf_01_2020.pdf', '2020-02': '/upload/medialibrary/spravki/byulleten_rorf_02_2020.pdf', '2020-03': '/upload/medialibrary/spravki/byulleten_rorf_03_2020.pdf', '2020-04': '/upload/medialibrary/spravki/byulleten_rorf_04_2020.pdf', '2020-05': '/upload/medialibrary/spravki/byulleten_rorf_05_2020.pdf', '2020-06': '/upload/medialibrary/spravki/byulleten_rorf_06_2020.pdf', '2020-07': '/upload/medialibrary/spravki/byulleten_rorf_07_2020.pdf', '2020-08': '/upload/medialibrary/spravki/byulleten_rorf_08_2020.pdf', '2020-09': '/upload/medialibrary/spravki/byulleten_rorf_09_2020.pdf', '2020-10': '/upload/medialibrary/spravki/byulleten_rorf_10_2020.pdf', '2020-11': '/upload/medialibrary/spravki/byulleten_rorf_11_2020.pdf', '2020-12': '/upload/medialibrary/spravki/byulleten_rorf_12_2020.pdf', '2019-01': '/upload/medialibrary/spravki/byulleten_rorf_01_2019.pdf', '2019-02': '/upload/medialibrary/spravki/byulleten_rorf_02_2019.pdf', '2019-03': '/upload/medialibrary/spravki/byulleten_rorf_03_2019.pdf', '2019-04': '/upload/medialibrary/spravki/byulleten_rorf_04_2019.pdf', '2019-05': '/upload/medialibrary/spravki/byulleten_rorf_05_2019.pdf', '2019-06': '/upload/medialibrary/spravki/byulleten_rorf_06_2019.pdf', '2019-07': '/upload/medialibrary/spravki/byulleten_rorf_07_2019.pdf', '2019-08': '/upload/medialibrary/spravki/byulleten_rorf_08_2019.pdf', '2019-09': '/upload/medialibrary/spravki/byulleten_rorf_09_2019.pdf', '2019-10': '/upload/medialibrary/spravki/byulleten_rorf_10_2019.pdf', '2019-11': '/upload/medialibrary/spravki/byulleten_rorf_11_2019.pdf', '2019-12': '/upload/medialibrary/spravki/byulleten_rorf_12_2019.pdf', '2018-01': '/upload/medialibrary/spravki/byulleten_rorf_01_2018.pdf', '2018-02': '/upload/medialibrary/spravki/byulleten_rorf_02_2018.pdf', '2018-03': '/upload/medialibrary/spravki/byulleten_rorf_03_2018.pdf', '2018-04': '/upload/medialibrary/spravki/byulleten_rorf_04_2018.pdf', '2018-05': '/upload/medialibrary/spravki/byulleten_rorf_05_2018.pdf', '2018-06': '/upload/medialibrary/spravki/byulleten_rorf_06_2018.pdf', '2018-07': '/upload/medialibrary/spravki/byulleten_rorf_07_2018.pdf', '2018-08': '/upload/medialibrary/spravki/byulleten_rorf_08_2018.pdf', '2018-09': '/upload/medialibrary/spravki/byulleten_rorf_09_2018.pdf', '2018-10': '/upload/medialibrary/spravki/byulleten_rorf_10_2018.pdf', '2018-11': '/upload/medialibrary/spravki/byulleten_rorf_11_2018.pdf', '2018-12': '/upload/medialibrary/spravki/byulleten_rorf_12_2018.pdf', '2017-01': '/upload/medialibrary/spravki/byulleten_rorf_01_2017.pdf', '2017-02': '/upload/medialibrary/spravki/byulleten_rorf_02_2017.pdf', '2017-06': '/upload/medialibrary/spravki/byulleten_rorf_06_2017.pdf', '2017-07': '/upload/medialibrary/spravki/byulleten_rorf_07_2017.pdf', '2017-08': '/upload/medialibrary/spravki/byulleten_rorf_08_2017.pdf', '2017-09': '/upload/medialibrary/spravki/byulleten_rorf_09_2017.pdf', '2017-10': '/upload/medialibrary/spravki/byulleten_rorf_10_2017.pdf', '2017-11': '/upload/medialibrary/spravki/byulleten_rorf_11_2017.pdf', '2017-12': '/upload/medialibrary/spravki/byulleten_rorf_12_2017.pdf', '2016-01': '/upload/medialibrary/spravki/spravka_01_2016.pdf', '2016-02': '/upload/medialibrary/spravki/spravka_02_2016.pdf', '2016-03': '/upload/medialibrary/spravki/spravka_03_2016.pdf', '2016-04': '/upload/medialibrary/spravki/spravka_04_2016.pdf', '2016-05': '/upload/medialibrary/spravki/byulleten_rorf_05_2016.pdf', '2016-06': '/upload/medialibrary/spravki/byulleten_rorf_06_2016.pdf', '2016-07': '/upload/medialibrary/spravki/byulleten_rorf_07_2016.pdf', '2016-08': '/upload/medialibrary/spravki/byulleten_rorf_08_2016.pdf', '2016-09': '/upload/medialibrary/spravki/byulleten_rorf_09_2016.pdf', '2016-10': '/upload/medialibrary/spravki/byulleten_rorf_10_2016.pdf', '2016-11': '/upload/medialibrary/spravki/byulleten_rorf_11_2016.pdf', '2016-12': '/upload/medialibrary/spravki/byulleten_rorf_12_2016.pdf', '2015-01': '/upload/medialibrary/spravki/spravka_01_2015.pdf', '2015-02': '/upload/medialibrary/spravki/spravka_02_2015.pdf', '2015-03': '/upload/medialibrary/spravki/spravka_03_2015.pdf', '2015-04': '/upload/medialibrary/spravki/spravka_04_2015.pdf', '2015-05': '/upload/medialibrary/spravki/spravka_05_2015.pdf', '2015-06': '/upload/medialibrary/spravki/spravka_06_2015.pdf', '2015-07': '/upload/medialibrary/spravki/spravka_07_2015.pdf', '2015-08': '/upload/medialibrary/spravki/spravka_08_2015.pdf', '2015-09': '/upload/medialibrary/spravki/spravka_09_2015.pdf', '2015-10': '/upload/medialibrary/spravki/spravka_10_2015.pdf', '2015-11': '/upload/medialibrary/spravki/spravka_11_2015.pdf', '2015-12': '/upload/medialibrary/spravki/spravka_12_2015.pdf', '2014-01': '/upload/medialibrary/spravki/spravka_01_2014.pdf', '2014-02': '/upload/medialibrary/spravki/spravka_02_2014.pdf', '2014-03': '/upload/medialibrary/spravki/spravka_03_2014.pdf', '2014-04': '/upload/medialibrary/spravki/spravka_04_2014.pdf', '2014-05': '/upload/medialibrary/spravki/spravka_05_2014.pdf', '2014-06': '/upload/medialibrary/spravki/spravka_06_2014.pdf', '2014-07': '/upload/medialibrary/spravki/spravka_07_2014.pdf', '2014-08': '/upload/medialibrary/spravki/spravka_08_2014.pdf', '2014-09': '/upload/medialibrary/spravki/spravka_09_2014.pdf', '2014-10': '/upload/medialibrary/spravki/spravka_10_2014.pdf', '2014-11': '/upload/medialibrary/spravki/spravka_11_2014.pdf', '2014-12': '/upload/medialibrary/spravki/spravka_12_2014.pdf', '2013-01': '/upload/medialibrary/spravki/spravka_01_2013.pdf', '2013-02': '/upload/medialibrary/spravki/spravka_02_2013.pdf', '2013-03': '/upload/medialibrary/spravki/spravka_03_2013.pdf', '2013-04': '/upload/medialibrary/spravki/spravka_04_2013.pdf', '2013-05': '/upload/medialibrary/spravki/spravka_05_2013.pdf', '2013-06': '/upload/medialibrary/spravki/spravka_06_2013.pdf', '2013-07': '/upload/medialibrary/spravki/spravka_07_2013.pdf', '2013-08': '/upload/medialibrary/spravki/spravka_08_2013.pdf', '2013-09': '/upload/medialibrary/spravki/spravka_09_2013.pdf', '2013-10': '/upload/medialibrary/spravki/spravka_10_2013.pdf', '2013-11': '/upload/medialibrary/spravki/spravka_11_2013.pdf', '2013-12': '/upload/medialibrary/spravki/spravka_12_2013.pdf', '2012-01': '/upload/medialibrary/spravki/spravka_01_2012.pdf', '2012-02': '/upload/medialibrary/spravki/spravka_02_2012.pdf', '2012-03': '/upload/medialibrary/spravki/spravka_03_2012.pdf', '2012-04': '/upload/medialibrary/spravki/spravka_04_2012.pdf', '2012-05': '/upload/medialibrary/spravki/spravka_05_2012.pdf', '2012-06': '/upload/medialibrary/spravki/spravka_06_2012.pdf', '2012-07': '/upload/medialibrary/spravki/spravka_07_2012.pdf', '2012-08': '/upload/medialibrary/spravki/spravka_08_2012.pdf', '2012-09': '/upload/medialibrary/spravki/spravka_09_2012.pdf', '2012-10': '/upload/medialibrary/spravki/spravka_10_2012.pdf', '2012-11': '/upload/medialibrary/spravki/spravka_11_2012.pdf', '2012-12': '/upload/medialibrary/spravki/spravka_12_2012.pdf', '2011-01': '/upload/medialibrary/spravki/spravka_01_2011.pdf', '2011-02': '/upload/medialibrary/spravki/spravka_02_2011.pdf', '2011-03': '/upload/medialibrary/spravki/spravka_03_2011.pdf', '2011-04': '/upload/medialibrary/spravki/spravka_04_2011.pdf', '2011-05': '/upload/medialibrary/spravki/spravka_05_2011.pdf', '2011-06': '/upload/medialibrary/spravki/spravka_06_2011.pdf', '2011-07': '/upload/medialibrary/spravki/spravka_07_2011.pdf', '2011-08': '/upload/medialibrary/spravki/spravka_08_2011.pdf', '2011-09': '/upload/medialibrary/spravki/spravka_09_2011.pdf', '2011-10': '/upload/medialibrary/spravki/spravka_10_2011.pdf', '2011-11': '/upload/medialibrary/spravki/spravka_11_2011.pdf', '2011-12': '/upload/medialibrary/spravki/spravka_12_2011.pdf', '2010-01': '/upload/medialibrary/spravki/spravka_01_2010.pdf', '2010-02': '/upload/medialibrary/spravki/spravka_02_2010.pdf', '2010-03': '/upload/medialibrary/spravki/spravka_03_2010.pdf', '2010-04': '/upload/medialibrary/spravki/spravka_04_2010.pdf', '2010-05': '/upload/medialibrary/spravki/spravka_05_2010.pdf', '2010-06': '/upload/medialibrary/spravki/spravka_06_2010.pdf', '2010-07': '/upload/medialibrary/spravki/spravka_07_2010.pdf', '2010-08': '/upload/medialibrary/spravki/spravka_08_2010.pdf', '2010-09': '/upload/medialibrary/spravki/spravka_09_2010.pdf', '2010-10': '/upload/medialibrary/spravki/spravka_10_2010.pdf', '2010-11': '/upload/medialibrary/spravki/spravka_11_2010.pdf', '2010-12': '/upload/medialibrary/spravki/spravka_12_2010.pdf', '2009-01': '/upload/medialibrary/spravki/spravka_01_2009.pdf', '2009-02': '/upload/medialibrary/spravki/spravka_02_2009.pdf', '2009-03': '/upload/medialibrary/spravki/spravka_03_2009.pdf', '2009-04': '/upload/medialibrary/spravki/spravka_04_2009.pdf', '2009-05': '/upload/medialibrary/spravki/spravka_05_2009.pdf', '2009-06': '/upload/medialibrary/spravki/spravka_06_2009.pdf', '2009-07': '/upload/medialibrary/spravki/spravka_07_2009.pdf', '2009-08': '/upload/medialibrary/spravki/spravka_08_2009.pdf', '2009-09': '/upload/medialibrary/spravki/spravka_09_2009.pdf', '2009-10': '/upload/medialibrary/spravki/spravka_10_2009.pdf', '2009-11': '/upload/medialibrary/spravki/spravka_11_2009.pdf', '2009-12': '/upload/medialibrary/spravki/spravka_12_2009.pdf', '2008-01': '/upload/medialibrary/spravki/spravka_2008_01.pdf', '2008-02': '/upload/medialibrary/spravki/spravka_2008_02.pdf', '2008-03': '/upload/medialibrary/spravki/spravka_2008_03.pdf', '2008-04': '/upload/medialibrary/spravki/spravka_2008_04.pdf', '2008-05': '/upload/medialibrary/spravki/spravka_2008_05.pdf', '2008-06': '/upload/medialibrary/spravki/spravka_2008_06.pdf', '2008-07': '/upload/medialibrary/spravki/spravka_2008_07.pdf', '2008-08': '/upload/medialibrary/spravki/spravka_2008_08.pdf', '2008-09': '/upload/medialibrary/spravki/spravka_2008_09.pdf', '2008-10': '/upload/medialibrary/spravki/spravka_2008_10.pdf', '2008-11': '/upload/medialibrary/spravki/spravka_2008_11.pdf', '2008-12': '/upload/medialibrary/spravki/spravka_2008_12.pdf'}


def get_full_url(y, m):
    try:
        return URL.rstrip('/') + links[f'{y}-{m}']
    except KeyError:
        return None


def load_db() -> str:
    for _ in links:
        y, m = _.split('-')
        with requests.get(get_full_url(y, m), headers=HEADERS, timeout=10) as r:
            with pdfplumber.open(io.BytesIO(r.content)) as pdf:
                table = pdf.pages[1].extract_table()[2:]
                [cursor.execute(f"INSERT OR IGNORE INTO tables (year, month, region, max_val, avg_val) VALUES (?, ?, ?, ?, ?)", (y, m, i[1], i[2], i[3])) for i in table]
        conn.commit()
    return 'bd is loaded'

def clear_db() -> str:
    cursor.execute("DELETE FROM tables")
    conn.commit()
    return 'cleared'


def create(y, m) -> str:
    full_url = get_full_url(y, m)
    if not full_url:
        return 'No data'
    with requests.get(full_url, headers=HEADERS, timeout=10) as r:
        with pdfplumber.open(io.BytesIO(r.content)) as pdf:
            try:
                table = pdf.pages[1].extract_table()[2:]
                [cursor.execute(f"INSERT OR IGNORE INTO tables (year, month, region, max_val, avg_val) VALUES (?, ?, ?, ?, ?)", (y, m, i[1], i[2], i[3])) for i in table]
            except requests.exceptions.MissingSchema:
                return 'Invalid URL'
    conn.commit()
    return 'done'

def read(y, m) -> str:
    return cursor.execute(f"SELECT * FROM tables WHERE year = ? and month = ?", (y, m)).fetchall()

def update(y, m, region, max_val, avg_val) -> str:
    try:
        cursor.execute("UPDATE tables SET region = ?, max_val = ?, avg_val = ? WHERE year = ? and month = ?", (y, m, region, max_val, avg_val))
        conn.commit()
        return 'updated'
    except Exception as e:
        return 'non updated'

def delete(y, m, region, max_val, avg_val) -> str:
    try:
        cursor.execute("DELETE FROM tables WHERE (year = ? and month = ?) and (region = ? or max_val = ? or avg_val = ?)", (y, m, region if region else None, max_val if max_val else None, avg_val if avg_val else None))
        conn.commit()
        return 'deleted'
    except Exception as e:
        return 'non deleted'


commands = '''
load_db - fill db
clear - full clear db
create - add row
read - get row
update - update row
del - clear row
'''
while True:
    try:
        value = input(f'{commands}\n ? Enter a command - ')
    except KeyboardInterrupt:
        exit()
    if 'load_db' in value:
        print(load_db())
        continue
    if 'clear' in value:
        print(clear_db())
        continue
    try:
        y, m = re.search(r'(?<!\d)\d{4}(?!\d)', value).group(), re.search(r'(?<!\d)\d{2}(?!\d)', value).group()
    except AttributeError:
        print('format <command> [<year> <month> or <month> <year>] Optional for global commands - load_db and clear_db')
        continue

    if 'create' in value:
        print(create(y, m))
        continue
    if 'read' in value:
        print(*read(y, m), sep='\n')
        continue
    if 'update' in value:
        region = input('Region: ')
        max_val = input('Max val: ')
        avg_val = input('Avg val: ')
        print(update(y, m, region, max_val, avg_val))
        continue
    if 'del' in value:
        region = input('Region: ')
        max_val = input('Max val: ')
        avg_val = input('Avg val: ')
        print(delete(y, m, region, max_val, avg_val))
        continue