import pytest

from source.database import parse_bulletin as pb
from source.validate import check_row

DAYS = (30, 31)  # a 30-day month that follows a 31-day one


def cells(first, name, *rest, width=14):
    row = [first, name, *rest]
    return row + [''] * (width - len(row))


MONTH_ROW = ['1.', 'Обнинск', '1000', '55.1', '36.6', '20-21', '4', '2,9', '0,9', '19-20', '5', '58,8', 'Ф', '28,2']
AIR_ROW = ['1.', 'Обнинск', '1000', '55.1', '36.6', '30-31', '4', '3,8', '1,0', '28', '31-1', '4', '54,3', 'Ф', '25,7', '28']


@pytest.mark.parametrize('raw, expected', [
    ('20-21', '[20,21]'),
    ('2–3', '[2,3]'),
    ('30-1', '[30,31]'),
    ('31-1', '[0,1]'),
    ('2122', '[21,22]'),
    ('1011', '[10,11]'),
    ('-', None),
    ('', None),
    (None, None),
    ('3-1', '[30,31]'),
    ('21–12', None),
])
def test_parse_date_to_range(raw, expected):
    assert pb.parse_date_to_range(raw, DAYS) == expected


@pytest.mark.parametrize('raw, expected', [
    ('12', 12), ('1,5', 1.5), ('o.9', 0.9), (' 3.0 ', 3.0), ('-', None), ('', None), (None, None), ('abc', None),
])
def test_f_value(raw, expected):
    assert pb.f_value(raw) == expected


def test_sb_is_normalised():
    assert pb.f_sb('ф') == 'Ф'
    assert pb.f_sb('-') is None


@pytest.mark.parametrize('raw, expected', [
    ('Кpacнoяpcк', 'Красноярск'),
    ('Сад-\nГород(Владивосток)', 'Сад-Город (Владивосток)'),
    ('Москва,Балчуг', 'Москва, Балчуг'),
    ('фатеж', 'Фатеж'),
    ('34630', None),
])
def test_clean_name(raw, expected):
    assert pb.clean_name(raw) == expected


def test_name_wrapped_over_neighbour_rows():
    table = [
        cells('', 'Сад-'),
        cells('170.', None, '31960'),
        [None, 'Город(Владивосток)'] + [None] * 12,
    ]
    assert pb.full_name(table, 1) == 'Сад-Город(Владивосток)'


def test_tail_of_previous_station_is_not_taken_as_a_head():
    table = [cells('', ')'), cells('5.', 'Оха', '32010')]
    assert pb.full_name(table, 1) == 'Оха'


def test_dash_instead_of_name_is_the_known_patch():
    assert pb.full_name([cells('3.', '-', '23701')], 0) == 'Весляна'


def test_sb_letter_glued_to_value_shifts_the_row_back():
    row = ['7.', 'Кандалакша', '22217', '67.2', '32.4', '19-20', '28', '3.0', '0.9', '5-6', '27', '32.6Ф', '-', '']
    pb.fix_row(row)
    assert len(row) == 14 and row[11:] == ['32.6', 'Ф', '-']


def test_phantom_column_is_dropped():
    row = MONTH_ROW[:5] + [None] + MONTH_ROW[5:]
    assert pb.drop_phantom_column([[[row]]])[0][0][0] == MONTH_ROW


def test_row_number_without_dot_is_a_data_row():
    assert pb.is_data_row(['201'] + MONTH_ROW[1:])
    assert not pb.is_data_row(['Среднее значение'] + [None] * 13)


def test_extract_data_splits_tables_by_row_length():
    pages = [[], [], [], [[MONTH_ROW, AIR_ROW]]]
    month, air = pb.extract_data(pages, DAYS)
    assert len(month) == 1 and len(air) == 1
    assert month[0]['vol_max'] == 58.8 and month[0]['sb'] == 'Ф' and month[0]['dep_date'] == '[20,21]'
    assert air[0]['vol_n_meas'] == 28 and air[0]['dep_date'] == '[30,31]'


def test_invalid_tables_are_split_by_numbering_restart():
    second = ['1.', 'Обнинск'] + MONTH_ROW[2:]
    pages = [[], [], [], [[MONTH_ROW, ['2.', 'Архангельск'] + MONTH_ROW[2:], second]]]
    month, air = pb.extract_invalid_data(pages, DAYS)
    assert len(month) == 2 and len(air) == 1


def test_dedupe_drops_page_boundary_copies_and_keeps_real_second_measurement():
    base = {'r_idx': 26896, 'dep_max': 3.1}
    rows = pb.dedupe([dict(base), dict(base), {**base, 'dep_max': 1.1}])
    assert [r['seq'] for r in rows] == [1, 2]


def test_canonical_regions_majority_wins_and_fills_missing_name():
    from source.database.core import canonical_regions
    good = {'r_idx': 24652, 'r_name': 'Сангары', 'lat': 63.9, 'lon': 127.5}
    typo = {**good, 'r_name': 'Санчары'}
    nameless = {**good, 'r_name': None}
    result = canonical_regions([([good, good, typo, nameless], [])])
    assert result == {24652: ('Сангары', 63.9, 127.5)}


def test_validate_flags_avg_above_max():
    row = {'r_idx': 1, 'r_name': 'X', 'lat': 55.0, 'lon': 37.0,
           'dep_max': 1.0, 'dep_avg': 2.0, 'vol_max': None, 'vol_avg': None}
    assert check_row(row) == ['dep_avg > dep_max']
