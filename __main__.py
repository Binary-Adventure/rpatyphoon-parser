import requests
import re
import socket

from os import path, makedirs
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
OUTPUT_DIR = "files"

HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
}

output_dir = path.join(path.abspath(path.dirname(__file__)), OUTPUT_DIR)
makedirs(output_dir, exist_ok=True)

with requests.get(f"{URL}/products/pollution-media.php") as r:
    soup = BeautifulSoup(r.text, features='lxml') # print(soup.prettify())

hrefs = soup.find_all('a', href=re.compile(r'/upload/medialibrary/(spravki/|aef/)(spravka_|byulleten_rorf_|bуulleten_rorf_|bul_rorf_)'))

for _ in hrefs:
    filename = _['href'].split('/')[-1]
    with open(path.join(output_dir, filename), 'wb') as f:
        f.write(requests.get(URL + _['href']).content)