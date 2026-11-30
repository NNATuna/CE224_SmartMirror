"""Resolve named holidays and compute their dates using local data."""

from datetime import date
import re

from backend.utils.dates import local_now
from backend.utils.text import _remove_vietnamese_accents

LUNAR_HOLIDAYS = {
    "tet_nguyen_dan": {
        2025: date(2025, 1, 29),
        2026: date(2026, 2, 17),
        2027: date(2027, 2, 6),
        2028: date(2028, 1, 26),
        2029: date(2029, 2, 13),
        2030: date(2030, 2, 3),
    },
    "gio_to": {
        2025: date(2025, 4, 7),
        2026: date(2026, 4, 26),
        2027: date(2027, 4, 16),
        2028: date(2028, 4, 4),
        2029: date(2029, 4, 23),
        2030: date(2030, 4, 12),
    },
    "trung_thu": {
        2025: date(2025, 10, 6),
        2026: date(2026, 9, 25),
        2027: date(2027, 9, 15),
        2028: date(2028, 10, 3),
        2029: date(2029, 9, 22),
        2030: date(2030, 9, 12),
    }
}

# Each ID selects a calendar entry independently of the wording used by the user.
HOLIDAY_NAMES = {
    'tet_nguyen_dan': 'Tết Nguyên Đán',
    'tet_duong': 'Tết Dương lịch',
    'giang_sinh': 'Giáng Sinh',
    'ngay_giai_phong': 'Ngày Giải phóng miền Nam',
    'quoc_te_lao_dong': 'Ngày Quốc tế Lao động',
    'quoc_khanh': 'Ngày Quốc khánh Việt Nam',
    'gio_to': 'Giỗ Tổ Hùng Vương',
    'trung_thu': 'Tết Trung Thu',
    'phu_nu_viet_nam': 'Ngày Phụ nữ Việt Nam',
    'quoc_te_phu_nu': 'Ngày Quốc tế Phụ nữ',
}
_FIXED_DATES = {
    'tet_duong': (1, 1),
    'giang_sinh': (12, 25),
    'ngay_giai_phong': (4, 30),
    'quoc_te_lao_dong': (5, 1),
    'quoc_khanh': (9, 2),
    'phu_nu_viet_nam': (10, 20),
    'quoc_te_phu_nu': (3, 8),
}

_ALIASES = {_remove_vietnamese_accents(name): holiday_id for holiday_id, name in HOLIDAY_NAMES.items()}
_ALIASES.update({
    'tet': 'tet_nguyen_dan', 'mung 1 tet': 'tet_nguyen_dan', 'tet am': 'tet_nguyen_dan',
    'tet am lich': 'tet_nguyen_dan', 'tet ta': 'tet_nguyen_dan', 'tet co truyen': 'tet_nguyen_dan',
    'nam moi am lich': 'tet_nguyen_dan', 'tet duong': 'tet_duong', 'tet tay': 'tet_duong',
    'nam moi duong lich': 'tet_duong', 'noel': 'giang_sinh', 'noen': 'giang_sinh', 'christmas': 'giang_sinh',
    'giai phong mien nam': 'ngay_giai_phong', '30/4': 'ngay_giai_phong', '30 thang 4': 'ngay_giai_phong',
    '30/4 va 1/5': 'ngay_giai_phong', 'quoc te lao dong': 'quoc_te_lao_dong',
    '1/5': 'quoc_te_lao_dong', '1 thang 5': 'quoc_te_lao_dong',
    'quoc khanh': 'quoc_khanh', 'quoc khanh viet nam': 'quoc_khanh', '2/9': 'quoc_khanh', '2 thang 9': 'quoc_khanh',
    'gio to': 'gio_to', '10/3 am': 'gio_to', 'trung thu': 'trung_thu',
    'ram thang tam': 'trung_thu', 'ram thang 8': 'trung_thu',
    'phu nu viet nam': 'phu_nu_viet_nam', '20/10': 'phu_nu_viet_nam', '20 thang 10': 'phu_nu_viet_nam',
    'quoc te phu nu': 'quoc_te_phu_nu', '8/3': 'quoc_te_phu_nu', '8 thang 3': 'quoc_te_phu_nu',
})
_COUNTDOWN = re.compile(r'(?:con )?(?:bao nhieu ngay|may ngay|bao lau)(?: nua)? (?:la |moi )?(?:den|toi) (?P<name>.+)')
_DATE = re.compile(r'(?P<name>.+?) (?:la |vao |dien ra )?(?:ngay nao|ngay may|ngay bao nhieu|khi nao)')
_YEAR = re.compile(r' (?:(?:nam )?(?P<year>[1-9]\d{3})|nam (?P<relative>nay|sau|toi|ngoai))$')


def holiday_intent(text, ref_date=None):
    """Only match complete questions that explicitly request a date or a countdown."""
    query = ' '.join(_remove_vietnamese_accents(text).split()).strip(' .,!?')
    match = _COUNTDOWN.fullmatch(query)
    action = 'COUNTDOWN_HOLIDAY' if match else 'GET_DATE'
    match = match or _DATE.fullmatch(query)
    if match is None:
        return None
    name = match['name']
    year = None
    if year_slot := _YEAR.search(name):
        name = name[:year_slot.start()]
        if year_slot['year']:
            year = int(year_slot['year'])
        else:
            today = ref_date or local_now().date()
            year = today.year + {'nay': 0, 'sau': 1, 'toi': 1, 'ngoai': -1}[year_slot['relative']]
    holiday_id = _ALIASES.get(name) or _ALIASES.get(name.removeprefix('ngay '))
    if holiday_id:
        result = {'action': action, 'holiday_id': holiday_id}
        if year is not None:
            result['holiday_year'] = year
        return result
    return None


def _holiday_date(holiday_id, today, year):
    if holiday_id in LUNAR_HOLIDAYS:
        dates = LUNAR_HOLIDAYS[holiday_id]
        if year is not None:
            return dates.get(year)
        return min((value for value in dates.values() if value >= today), default=None)
    month, day = _FIXED_DATES[holiday_id]
    target = date(year if year is not None else today.year, month, day)
    if year is None and target < today:
        return date(today.year + 1, month, day) if today.year < date.max.year else None
    return target


def holiday_result(intent, ref_date=None):
    """Build the response from the selected holiday and the mirror's calendar."""
    holiday_id = intent['holiday_id']
    name = HOLIDAY_NAMES[holiday_id]
    today = ref_date or local_now().date()
    year = intent.get('holiday_year')
    target = _holiday_date(holiday_id, today, year)
    details = {'holiday': name, 'source': 'local_holiday_table'}
    if target is None:
        return {**details, 'status': 'unavailable',
                'response_text': f'Bảng ngày lễ cục bộ chưa có ngày {name} cho thời điểm bạn hỏi.'}

    formatted = target.strftime('%d/%m/%Y')
    details.update(status='available', target_date=formatted)
    if intent['action'] == 'GET_DATE':
        if year is None and holiday_id in _FIXED_DATES:
            details['response_text'] = f'{name} được kỷ niệm vào ngày {target:%d/%m} hằng năm.'
        else:
            details['response_text'] = f'{name} năm {target.year} là ngày {formatted} dương lịch.'
        return details

    days_left = (target - today).days
    if days_left < 0:
        return {**details, 'status': 'past',
                'response_text': f'{name} năm {target.year} đã diễn ra vào ngày {formatted}.'}
    details['days_left'] = days_left
    if days_left == 0:
        details['response_text'] = f'Hôm nay là {name}!'
    else:
        details['response_text'] = f'Còn {days_left} ngày nữa đến {name}, vào ngày {formatted}.'
    return details


def calculate_holiday_countdown(query, ref_date=None):
    """Return a rendered countdown for callers that use the text entry point."""
    today = ref_date or local_now().date()
    intent = holiday_intent(query, today)
    if intent is None or intent['action'] != 'COUNTDOWN_HOLIDAY':
        return None
    details = holiday_result(intent, today)
    if details['status'] == 'unavailable':
        return {'action': 'NONE', **details}
    return {**intent, **details}
