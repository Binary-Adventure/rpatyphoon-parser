from os import path, makedirs

URL = "https://www.rpatyphoon.ru"
REQ_URL = URL + "/upload/medialibrary/spravki/"
# bulletins where MONTH and AIR tables both have 14 columns and can only be told apart by the numbering restart
INVALID_TABLES = {'2023': ('09',)}

SOURCE_DIR_PATH = path.dirname(path.dirname(path.abspath(__file__)))
TEMP_DIR_PATH = path.join(SOURCE_DIR_PATH, 'temp')
TEMP_PDF_DIR_PATH = path.join(TEMP_DIR_PATH, 'temp_pdf')


def init_dirs():
    makedirs(TEMP_PDF_DIR_PATH, exist_ok=True)
