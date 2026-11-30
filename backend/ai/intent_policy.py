"""Conservative local intent rules and validation at the execution boundary."""
import math
import re
import random
import unicodedata
from backend.services.holiday_service import HOLIDAY_NAMES, holiday_intent
from backend.services.weather_service import known_weather_location
from backend.utils.text import _remove_vietnamese_accents

ACTIONS = {'NONE', 'COUNTDOWN_HOLIDAY', 'TAKE_PHOTO', 'CANCEL_PHOTO', 'SEARCH',
           'PLAY_MEDIA', 'SMART_HOME', 'SYSTEM', 'SHOW_WEATHER', 'GET_TIME', 'GET_DATE', 'GET_CALENDAR', 'REFRESH_CALENDAR'}
INTENT_TEXT_FIELDS = ('response_text', 'query', 'title', 'artist', 'target', 'image_url',
                      'caption', 'entity_name', 'summary', 'scientific_name', 'english_keyword')
OFFLINE_JOKES = ["Vợ nhắn cho chồng: 'Anh đi làm về ghé chợ mua 1 ký tôm, nếu thấy có trứng thì mua 2 ký nhé!' "
 "Chồng mua về 2 ký tôm. Vợ thắc mắc sao mua nhiều vậy, chồng hớn hở đáp: 'Vì con nào cũng có "
 "trứng em à!'",
 "Thầy giáo hỏi Tèo: 'Nếu em có 10 quả táo, em cho bạn Nam 3 quả, cho bạn Lan 4 quả, em còn lại "
 "gì?' Tèo vui vẻ trả lời: 'Thưa thầy, em còn lại rất nhiều bạn tốt ạ!'",
 "Bác sĩ dặn bệnh nhân: 'Bác nhớ uống thuốc này đúng 6 giờ sáng nhé.' Bệnh nhân gãi đầu: 'Nhưng 8 "
 "giờ tôi mới ngủ dậy thì làm sao?' Bác sĩ bảo: 'Thì 6 giờ hẹn chuông dậy uống thuốc rồi đi ngủ "
 "tiếp!'",
 "Khách vào quán cà phê hỏi phục vụ: 'Em ơi, wifi ở đây mật khẩu là gì?' Phục vụ lễ phép: 'Uống gì "
 "đi đã.' Khách bảo: 'Cho anh ly trà đá, rồi pass là gì?' Phục vụ cười: 'Dạ, uonggidida viết liền "
 "không dấu anh nhé!'",
 "Trong giờ kiểm tra, Tèo nhìn bài bạn. Thầy giáo nhắc: 'Tèo, sao em cứ nhìn bài bạn thế?' Tèo gãi "
 "đầu: 'Dạ thưa thầy, em kiểm tra xem bạn có chép sai giống em không thôi ạ!'"]

CONTROL = {'TAKE_PHOTO', 'PLAY_MEDIA', 'SMART_HOME', 'SYSTEM', 'SEARCH', 'REFRESH_CALENDAR'}

_CONCEPT_DEFINITIONS = {
    'du bao thoi tiet': 'Dự báo thời tiết là việc ước tính các điều kiện như nhiệt độ, mưa và gió trong thời gian tới.',
    'thoi tiet': 'Thời tiết là trạng thái của khí quyển tại một địa điểm và thời điểm nhất định. '
                  'Nó bao gồm nhiệt độ, độ ẩm, gió, mây và mưa.',
    'nhiet do': 'Nhiệt độ là đại lượng cho biết một vật hoặc môi trường nóng hay lạnh đến mức nào.',
    'thoi khoa bieu': 'Thời khóa biểu là bảng sắp xếp các môn học hoặc hoạt động theo ngày và giờ.',
    'lich trinh': 'Lịch trình là kế hoạch sắp xếp các hoạt động, công việc hoặc chuyến đi theo thời gian.',
    'lich hoc': 'Lịch học cho biết các buổi học diễn ra khi nào và thường kèm môn học hoặc địa điểm.',
    'lich': 'Lịch là hệ thống sắp xếp ngày, tháng và năm, cũng được dùng để ghi các sự kiện theo thời gian.',
}
_CONCEPT_QUESTION = re.compile(
    rf'^(?:hay |vui long |lam on |ban |cho toi biet |giai thich (?:cho toi )?)*'
    rf'(?P<term>{"|".join(_CONCEPT_DEFINITIONS)}) '
    r'(?:(?P<definition>la gi|(?:co )?nghia la gi|duoc dinh nghia (?:nhu )?the nao)'
    r'|(?:va khi hau )?(?:co gi khac nhau|khac (?:.+ )?(?:(?:nhu )?the nao|ra sao)))\b'
)
_WEEKDAY = r'(?:thu (?:hai|ba|tu|nam|sau|bay|[2-7])|chu nhat)'
_DAY = (
    rf'(?:hom nay|hom qua|(?:ngay )?(?:mai|mot)|ngay kia|tuan (?:nay|toi|sau)'
    rf'|{_WEEKDAY}(?: tuan (?:nay|toi|sau))?'
    r'|ngay \d{1,2}(?:[ /](?:thang )?\d{1,2})?(?:[ /](?:nam )?\d{4})?)'
)
_SCHEDULE = r'(?:lich(?: hoc| trinh| lam viec| ca nhan)?|thoi khoa bieu|tiet hoc|thoi gian hoc)'
_SCHEDULE_REQUEST = re.compile(
    rf'(?:(?:xem |cho toi (?:xem|biet) )?{_SCHEDULE}(?: {_DAY})?'
    rf'|{_DAY} (?:co )?(?:{_SCHEDULE}|hoc)(?: gi| khong)?)'
)
_WEATHER_REQUEST = re.compile(
    rf'(?:{_DAY} )?(?:xem |cho toi biet )?(?:du bao thoi tiet|thoi tiet|nhiet do)(?: (?P<detail>.+))?'
)
_WEATHER_QUESTION = r'(?:bao nhieu|(?:nhu )?the nao|ra sao|co mua khong|nong khong|lanh khong)'


def _weather_request(text):
    """Return the canonical place for a clear lookup, or an empty default place."""
    if re.fullmatch(rf'(?:{_DAY} )?(?:co mua khong|nong khong|lanh khong)', text):
        return ''
    request = _WEATHER_REQUEST.fullmatch(text)
    if not request:
        return None
    detail = request['detail'] or ''
    if not detail or re.fullmatch(rf'(?:{_DAY}(?: {_WEATHER_QUESTION})?|{_WEATHER_QUESTION})', detail):
        return ''
    place = re.sub(rf'^(?:{_DAY} )?(?:o |tai )?', '', detail)
    place = re.sub(rf'(?: {_DAY})?(?: {_WEATHER_QUESTION})?$', '', place)
    known = known_weather_location(place)
    return known[2] if known else None


def normalized(text):
    return re.sub(r'\s+', ' ', _remove_vietnamese_accents(text or '').lower()).strip(' .,!?')


def is_negated(text):
    original = unicodedata.normalize('NFC', text or '').lower().strip()
    if re.fullmatch(
        r'(?:hãy |vui lòng |làm ơn |bạn |giúp tôi )*dừng (?:phát )?(?:nhạc|bài hát)'
        r'(?: đi| nhé| nha| với| giúp tôi| cho tôi)?[ .,!?]*', original
    ):
        return False
    folded = re.sub(r'^(?:hay |vui long |lam on |ban |giup toi )+', '', normalized(text))
    return bool(re.search(
        r'\b(dung|khong|khoi)\s+(?:(?:can|nen|duoc|muon)\s+)?'
        r'(?:bat|mo|tat|dong|khoa|tang|giam|chup|phat|nghe|tim|ke|noi|cap nhat|lam moi|dong bo|tai lai)\b'
        r'|^(?:toi )?(?:khong muon|dung|khoi)\b', folded
    ))


def safe_reply(text='Tôi chưa hiểu rõ yêu cầu. Bạn nói cụ thể hơn nhé.'):
    return {'action': 'NONE', 'response_text': text}


def is_concept_question(text):
    return bool(_CONCEPT_QUESTION.match(normalized(text)))


def offline_concept_reply(text):
    match = _CONCEPT_QUESTION.match(normalized(text))
    if match and match.group('definition'):
        return safe_reply(_CONCEPT_DEFINITIONS[match.group('term')])
    return None


def validate_intent(value, user_text=''):
    if not isinstance(value, dict) or not isinstance(value.get('action'), str):
        return None
    d = dict(value)
    action = d['action'].upper()
    if action not in ACTIONS:
        return None
    d['action'] = action
    for key in INTENT_TEXT_FIELDS:
        if key in d and d[key] is not None and not isinstance(d[key], str):
            return None
    if 'facts' in d and (not isinstance(d['facts'], list) or not all(isinstance(x, str) for x in d['facts'])):
        return None
    if action in CONTROL and is_negated(user_text):
        return None
    if action != 'NONE' and is_concept_question(user_text):
        return None
    holiday_id = d.get('holiday_id')
    holiday_year = d.get('holiday_year')
    if action == 'COUNTDOWN_HOLIDAY' or holiday_id is not None:
        if action not in ('GET_DATE', 'COUNTDOWN_HOLIDAY') or not isinstance(holiday_id, str) or holiday_id not in HOLIDAY_NAMES:
            return None
        for field in ('holiday', 'days_left', 'target_date', 'status', 'source'):
            d.pop(field, None)
        d['response_text'] = ''
    if action in ('GET_DATE', 'COUNTDOWN_HOLIDAY') and re.search(r'\bla gi\b', normalized(user_text)):
        return None
    if holiday_year is not None and (holiday_id is None or type(holiday_year) is not int or not 1 <= holiday_year <= 9999):
        return None
    if action == 'SYSTEM':
        keys = [k for k in ('state', 'volume', 'volume_delta') if d.get(k) is not None]
        if len(keys) != 1:
            return None
        key = keys[0]
        val = d[key]
        if key == 'state':
            if type(val) is not int or val not in (0, 1):
                return None
        elif type(val) not in (int, float) or not math.isfinite(val) or not (-1 <= val <= 1):
            return None
        elif key == 'volume' and val < 0:
            return None
    elif action == 'SMART_HOME':
        devices = d.get('devices')
        if not isinstance(devices, list) or not devices or len(devices) > 16:
            return None
        for device in devices:
            if not isinstance(device, dict) or not isinstance(device.get('name'), str) or not device['name'].strip():
                return None
            status = device.get('status')
            if not isinstance(status, str) or not (status in ('ON', 'OFF', 'LOCKED', 'UNLOCKED') or re.fullmatch(r'(?:1[6-9]|2\d|30)°C', status)):
                return None
    elif action == 'SEARCH':
        if d.get('target') not in ('camera', 'web_image'):
            return None
        if d['target'] == 'web_image' and not (d.get('query') or '').strip():
            return None
    elif action == 'PLAY_MEDIA':
        if d.get('state') not in ('playing', 'paused', 'stopped', 'pause', 'stop', 'resume'):
            return None
    elif action == 'TAKE_PHOTO':
        if type(d.get('countdown', 3)) is not int or not 1 <= d.get('countdown', 3) <= 10:
            return None
    elif action == 'SHOW_WEATHER':
        d.setdefault('query', '')
    d.setdefault('response_text', '')
    if action == 'NONE' and not (d.get('response_text') or '').strip():
        return None
    return d


def fast_intent(text, previous=None):
    t = normalized(text)
    if _CONCEPT_QUESTION.match(t):
        return None
    t = re.sub(r'^(?:hay |vui long |lam on |ban |giup toi )+', '', t)
    polite_suffix = re.search(r' (?:di|nhe|nha|voi|giup toi|cho toi)$|(?<!the)(?<!ngay) nao$', t)
    if polite_suffix:
        t = t[:polite_suffix.start()]
    previous = previous or {}
    if t in ('xin chao', 'chao ban', 'chao guong'):
        return safe_reply('Chào bạn! Tôi có thể giúp gì cho bạn?')
    if t in ('cam on', 'cam on ban'):
        return safe_reply('Rất vui được hỗ trợ bạn.')
    if t in ('ke chuyen cuoi', 'ke chuyen hai', 'ke mot chuyen cuoi', 'ke chuyen vui') and OFFLINE_JOKES:
        return safe_reply(random.choice(OFFLINE_JOKES))
    if re.fullmatch(r'(?:nghe |mo |bat |phat )?bai khac', t):
        if previous.get('action') == 'PLAY_MEDIA':
            return {'action': 'PLAY_MEDIA', 'state': 'playing', 'title': '',
                    'artist': previous.get('artist', ''), 'response_text': 'Đang tìm bài khác.'}
        return safe_reply('Bạn muốn nghe nhạc của ca sĩ nào?')
    if re.fullmatch(rf'(?:(?:ngay )?(?:mai|mot)|{_WEEKDAY})(?: thi sao)?', t):
        if previous.get('action') in ('SHOW_WEATHER', 'GET_DATE', 'GET_CALENDAR'):
            return {'action': previous['action'], 'query': previous.get('query', '') if previous['action'] == 'SHOW_WEATHER' else text,
                    'response_text': ''}
        return safe_reply('Bạn muốn hỏi thời tiết, ngày tháng hay lịch trình vào ngày đó?')
    if re.fullmatch(r'(?:tat|dong|huy|dung|ngung|khong|dung) (?:camera|may anh|chup(?: anh)?|soi guong)(?: nua)?', t):
        return {'action': 'CANCEL_PHOTO', 'response_text': 'Đang hủy camera.'}
    if is_negated(text):
        # Never turn a negated or ambiguous command into an opposite physical action.
        return safe_reply('Tôi sẽ không thực hiện thao tác đó.')
    if re.fullmatch(r'(?:cap nhat|lam moi|dong bo|tai lai|refresh) (?:lai )?(?:lich(?: hoc| trinh| lam viec| ca nhan)?|thoi khoa bieu)(?: moi nhat)?', t):
        return {'action': 'REFRESH_CALENDAR', 'response_text': ''}
    if re.fullmatch(r'(?:bay gio |hien tai )?(?:la )?(?:may gio(?: roi)?|xem gio)|gio roi', t):
        return {'action': 'GET_TIME', 'response_text': ''}
    if _SCHEDULE_REQUEST.fullmatch(t):
        return {'action': 'GET_CALENDAR', 'query': text, 'response_text': ''}
    if holiday := holiday_intent(t):
        return holiday
    if re.fullmatch(rf'(?:{_DAY} )?(?:la )?(?:thu may|ngay may|ngay bao nhieu)(?: roi)?|xem ngay|ngay hom nay', t):
        return {'action': 'GET_DATE', 'query': text, 'response_text': ''}
    location = _weather_request(t)
    if location is not None:
        return {'action': 'SHOW_WEATHER', 'query': location, 'response_text': ''}
    if re.fullmatch(r'(?:chup|chop)(?: anh| hinh)?|(?:mo|bat) (?:camera|may anh)|soi guong|selfie', t):
        return {'action': 'TAKE_PHOTO', 'countdown': 3, 'response_text': ''}
    if re.fullmatch(r'(?:day la (?:cai )?gi|nhan dien(?: vat the)?|quet (?:camera|do vat)|xem vat the)', t):
        return {'action': 'SEARCH', 'target': 'camera', 'response_text': ''}
    image = re.fullmatch(r'(?:tim (?:kiem )?|xem |cho (?:toi )?xem )(?:anh|hinh(?: anh)?)\s+(?:ve\s+)?(.+)', t)
    if image:
        # Match the command without accents, then take the query from the transcript.
        original = unicodedata.normalize('NFC', text)
        words = ' '.join(original.split()).strip(' .,!?').split()
        if polite_suffix:
            words = words[:-len(polite_suffix.group().split())]
        query = ' '.join(words[-len(image.group(1).split()):])
        return {'action': 'SEARCH', 'target': 'web_image', 'query': query, 'response_text': ''}
    for state, pattern in (
        ('paused', r'tam dung (?:nhac|bai hat)|pause music'),
        ('stopped', r'(?:tat|dung|ngung) (?:phat )?(?:nhac|bai hat)|stop music'),
        ('resume', r'(?:tiep tuc|phat tiep) (?:phat )?(?:nhac|bai hat)|resume music'),
    ):
        if re.fullmatch(pattern, t):
            return {'action': 'PLAY_MEDIA', 'state': state, 'title': '', 'artist': '', 'response_text': ''}
    music = re.fullmatch(r'(?:bat|mo|phat|nghe) (nhac|bai(?: hat)?|ca khuc)(?: (.+))?', t)
    if music:
        original = re.sub(r'^(?:hãy )?(?:bật|mở|phát|nghe) (?:nhạc|bài(?: hát)?|ca khúc)\s*', '', text.strip(), flags=re.I)
        original = re.sub(r'\s+(?:đi|nhé|nha|nào|với)$', '', original, flags=re.I)
        if not music.group(2): original = ''
        bits = re.split(r'\s+của\s+', original, maxsplit=1, flags=re.I)
        if re.match(r'^của\s+', original, re.I):
            bits = ['', re.sub(r'^của\s+', '', original, flags=re.I)]
        return {'action': 'PLAY_MEDIA', 'state': 'playing', 'title': bits[0], 'artist': bits[1] if len(bits) > 1 else '', 'response_text': ''}
    device = re.fullmatch(r'(bat|mo|tat|dong|khoa|mo khoa) (den(?: phong khach| phong ngu| nha bep| phong tam)?|quat|dieu hoa|may lanh|cua)', t)
    if device:
        verb, name = device.groups()
        if name == 'cua' and verb not in ('khoa', 'mo khoa'): return None
        status = ('UNLOCKED' if verb == 'mo khoa' else 'LOCKED') if name == 'cua' else ('ON' if verb in ('bat', 'mo') else 'OFF')
        names = {'cua': 'Cửa thông minh', 'quat': 'Quạt điện', 'dieu hoa': 'Điều hòa', 'may lanh': 'Điều hòa', 'den': 'Đèn phòng khách', 'den phong khach': 'Đèn phòng khách', 'den phong ngu': 'Đèn phòng ngủ', 'den nha bep': 'Đèn nhà bếp', 'den phong tam': 'Đèn phòng tắm'}
        return {'action': 'SMART_HOME', 'devices': [{'name': names[name], 'status': status}], 'response_text': 'Đang gửi yêu cầu điều khiển.'}
    if t in ('di ngu', 'tat man hinh', 'tat guong', 'ngu di'):
        return {'action': 'SYSTEM', 'state': 0, 'response_text': ''}
    if t in ('thuc day', 'bat man hinh', 'mo man hinh', 'mo guong', 'bat guong'):
        return {'action': 'SYSTEM', 'state': 1, 'response_text': ''}
    if t in ('tang am luong', 'noi to len', 'tang loa'):
        return {'action': 'SYSTEM', 'volume_delta': 0.1, 'response_text': ''}
    if t in ('giam am luong', 'noi nho lai', 'giam loa'):
        return {'action': 'SYSTEM', 'volume_delta': -0.1, 'response_text': ''}
    volume = re.fullmatch(r'(?:dat|chinh|de) am luong (\d{1,3})(?:\s*(?:%|phan tram))?', t)
    if volume and int(volume.group(1)) <= 100:
        return {'action': 'SYSTEM', 'volume': int(volume.group(1)) / 100, 'response_text': ''}
    return None
