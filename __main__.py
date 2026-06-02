import requests
import re
import io
import pdfplumber
import pandas as pd
from bs4 import BeautifulSoup
from os import path, makedirs


URL = "https://www.rpatyphoon.ru"
OUTPUT_FOLDERNAME = "output"
OUTPUT_PATH = path.join(path.abspath(path.dirname(__file__)), OUTPUT_FOLDERNAME)
HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
}

def get_links():
    try:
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
        
        return links
    except Exception as e:
        print(f"Ошибка получения списка бюллетеней: {e}")
        return {}


def extract_tables(pdf, start_page, section_name):
    data = []
    is_air_section = section_name == "ВОЗДУХ"
    
    for current_page in range(start_page, len(pdf.pages)):
        page = pdf.pages[current_page]
        text = page.extract_text() or ""

        if current_page != start_page:
            if not is_air_section and 'ТЕЛЕГРАММ"ВОЗДУХ"' in text:
                break
            if 'СПРАВКА ОБ ОБЪЕМНЫХ АКТИВНОСТЯХ' in text:
                break

        tables = page.extract_tables({
            'vertical_strategy': 'lines',
            'horizontal_strategy': 'lines',
            'snap_tolerance': 5,
            'join_tolerance': 5
        })
        
        for table in tables:
            for row in table:
                cleaned = [str(cell).strip() if cell else '' for cell in row]
                
                if not cleaned[0] or not re.match(r'^\d+\.$', cleaned[0]):
                    continue
                
                try:
                    record = parse_row(cleaned, is_air_section)
                    data.append(record)
                except (IndexError, ValueError):
                    continue
    
    return data


def parse_row(cleaned, is_air_section):
    base = {
        'point_num': cleaned[0].rstrip('.'),
        'region': cleaned[1],
        'index': cleaned[2] if len(cleaned) > 2 else '',
        'latitude': cleaned[3] if len(cleaned) > 3 else '',
        'longitude': cleaned[4] if len(cleaned) > 4 else '',
    }
    
    if is_air_section and len(cleaned) >= 16:
        return {
            **base,
            'dep_max': cleaned[7],
            'dep_avg': cleaned[8],
            'dep_measurements': cleaned[9],
            'air_max': cleaned[12 if cleaned[13].lower() == 'ф' else 13],
            'air_avg': cleaned[13 if cleaned[13].lower() == 'ф' else 14],
            'air_measurements': cleaned[-1]
        }
    return {
        **base,
        'dep_max': cleaned[7],
        'dep_avg': cleaned[8],
        'air_max': cleaned[12] if cleaned[11].lower() == 'ф' else cleaned[11],
        'air_avg': cleaned[13]
    }


def find_pages(pdf):
    month = air = None
    for i, page in enumerate(pdf.pages):
        text = page.extract_text() or ""
        if 'ТЕЛЕГРАММ "МЕСЯЦ"' in text:
            month = i
        if 'ТЕЛЕГРАММ "ВОЗДУХ"' in text:
            air = i
            break

    return month or 3, air or (month + 3 if month else 6)

def process_bulletin(period, href):
    year, month = period.split('-')
    full_url = URL.rstrip('/') + href
    
    try:
        response = requests.get(full_url, headers=HEADERS, timeout=15)
        response.raise_for_status()

        with pdfplumber.open(io.BytesIO(response.content)) as pdf:
            if not pdf:
                print(f"Не удалось открыть PDF {period}: неверный пароль")
                return period, [], []
            
            month_start, air_start = find_pages(pdf)
            month_data = extract_tables(pdf, month_start, "МЕСЯЦ") if month_start < len(pdf.pages) else []
            air_data = extract_tables(pdf, air_start, "ВОЗДУХ") if air_start < len(pdf.pages) else []
            
            for record in month_data:
                record.update({'year': year, 'month': month})
            for record in air_data:
                record.update({'year': year, 'month': month})
            
            return period, month_data, air_data
            
    except Exception as e:
        print(f"Ошибка обработки {period}: {str(e)[:100]}")
        return period, [], []

def main():
    links = get_links()
    if not links:
        return
    
    print(f"Найдено бюллетеней: {len(links)}")
    
    month_records = []
    air_records = []
    
    for period, href in links.items():
        _, month_data, air_data = process_bulletin(period, href)
        month_records.extend(r for r in month_data if not r.get('dep_measurements'))
        air_records.extend(r for r in air_data if r.get('air_measurements'))
        break

    if not month_records and not air_records:
        print("Не удалось извлечь данные из бюллетеней")
        return

    makedirs(OUTPUT_PATH, exist_ok=True)
    output_file = path.join(OUTPUT_PATH, f"{period if period else 'bulletin'}.xlsx")
    
    with pd.ExcelWriter(output_file, engine='openpyxl') as writer:
        if month_records:
            pd.DataFrame(month_records).to_excel(writer, sheet_name='МЕСЯЦ', index=False)
        if air_records:
            pd.DataFrame(air_records).to_excel(writer, sheet_name='ВОЗДУХ', index=False)
    
    print(f"Сохранено: МЕСЯЦ={len(month_records)}, ВОЗДУХ={len(air_records)} -> {output_file}")


if __name__ == "__main__":
    main()