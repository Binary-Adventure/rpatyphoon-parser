import os
import asyncio
import aiohttp
import aiofiles
import re

from bs4 import BeautifulSoup
from re import compile


BASE_URL='https://www.rpatyphoon.ru/'
OUTPUT_DIR="files"

HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
}



class Worker:
    def __init__(self, session: aiohttp.ClientSession, chunk: list, url: str, output_dir: str, worker_id: int):
        self._session = session
        self._chunk = chunk
        self._url = url
        self._output_dir = output_dir

        self._worker_id = worker_id

    async def __download_file(self, url: str):
        try:
            async with self._session.get(url) as resp:
                if resp.status == 200:
                    filename = url.split('/')[-1]
                    y_match = re.search(r'(?<!\d)(20\d{2}|19\d{2})(?!\d)', filename)
                    m_match = re.search(r'(?<!\d)(0[1-9]|1[0-2])(?!\d)', filename)
                    filepath = os.path.join(self._output_dir, filename)
                    async with aiofiles.open(filepath, 'wb') as f:
                        await f.write(await resp.read())
                    print(f' №{self._worker_id} скачал - {filename}')
                else:
                    print(f' ? Ошибка скачивания ({url}) (статус код: {resp.status})')
        except Exception as e:
            print(f' ! Ошибка скачивания ({url}): {e}')

    async def run(self):
        tasks = set()
        for link in self._chunk:
            tasks.add(self.__download_file(self._url + link['href']))
        await asyncio.gather(*tasks)


class Parser:
    def __init__(self, url: str, output_dir: str):
        try:
            value = int(input('[ ]Enter a count workers: '))
            self._workers_count = min(max(1, value), 20)
        except ValueError:
            raise ' ! Ввод не корректен'
        output_dir = os.path.join(os.path.abspath(os.path.dirname(__file__)), output_dir)
        os.makedirs(output_dir, exist_ok=True)
        self._output_dir = output_dir
        self._url = url.rstrip('/')

    def __split_data(self, data: list, n: int):
        """Разделяет список на n частей."""
        k, m = divmod(len(data), n)
        return [data[i * k + min(i, m):(i + 1) * k + min(i + 1, m)] for i in range(n)]

    async def __start(self):
        # мог бы сделать и цикличный парсинг ссылок с автоподачей воркерам, но это запарно ...
        async with aiohttp.ClientSession(connector=aiohttp.TCPConnector(limit=40), headers=HEADERS) as session:
            async with session.get(self._url + '/products/pollution-media.php') as resp:
                soup = BeautifulSoup(await resp.text(), 'lxml')
           
            data = soup.find_all('a', href=compile(r'/upload/medialibrary/(spravki/|aef/)(spravka_|byulleten_rorf_|bуulleten_rorf_|bul_rorf_)'))
            if not data: return
            chunks = self.__split_data(data, self._workers_count)
            print(f'Всего ссылок: {len(data)}\nWorkers: {len(chunks)}')
            
            workers = [Worker(session=session, chunk=chunk, url=self._url, output_dir=self._output_dir, worker_id=num) for num, chunk in enumerate(chunks, start=1)]
            tasks = (worker.run() for worker in workers)
            await asyncio.gather(*tasks)

    def run(self):
        asyncio.run(self.__start())


parser = Parser(url=BASE_URL, output_dir=OUTPUT_DIR)
parser.run()