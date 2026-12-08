import requests
import re
from bs4 import BeautifulSoup
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from source.database.constants import URL

# the site drops TLS handshakes and times out at random, so every request goes through retries
session = requests.Session()
session.mount('https://', HTTPAdapter(max_retries=Retry(total=6, backoff_factor=1.5, status_forcelist=(500, 502, 503, 504))))
HTTP_TIMEOUT = (20, 60)


REGULAR_EXPRESSION = r'/upload/medialibrary/(spravki/|aef/)(spravka_|byulleten_rorf_|bуulleten_rorf_|bul_rorf_)'

standart_inter_url = '/upload/medialibrary/spravki/'
other_inter_urls = ['/upload/medialibrary/aef/']



def get_href_around_excepion(href: str):
    return href.removeprefix(standart_inter_url) if href.startswith(standart_inter_url) else href


def get_links() -> dict:
    response = session.get(f"{URL}/products/pollution-media.php", timeout=HTTP_TIMEOUT)
    response.raise_for_status()

    soup = BeautifulSoup(response.text, 'lxml')
    hrefs = soup.find_all('a', href=re.compile(REGULAR_EXPRESSION))

    links = {}
    for link in hrefs:
        href = link['href']
        filename = href.split('/')[-1][:-4]
        y_match = re.search(r'(?<!\d)(20\d{2}|19\d{2})(?!\d)', filename)
        m_match = re.search(r'(?<!\d)(0[1-9]|1[0-2])(?!\d)', filename)
        if y_match and m_match:
            y, m = y_match.group(), m_match.group()
            links[f"{y}-{m}"] = get_href_around_excepion(href)
    
    return links