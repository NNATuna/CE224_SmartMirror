"""Conservative local intent rules and validation at the execution boundary."""
import math
import re
import random
from backend.utils.text import _remove_vietnamese_accents

ACTIONS = {'NONE', 'COUNTDOWN_HOLIDAY', 'TAKE_PHOTO', 'CANCEL_PHOTO', 'SEARCH',
           'PLAY_MEDIA', 'SMART_HOME', 'SYSTEM', 'SHOW_WEATHER', 'GET_TIME', 'GET_DATE', 'GET_CALENDAR', 'REFRESH_CALENDAR'}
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


def normalized(text):
    return re.sub(r'\s+', ' ', _remove_vietnamese_accents(text or '').lower()).strip(' .,!?')


def is_negated(text):
    return bool(re.search(r'\b(dung|khong|khoi)\s+(?:(?:can|nen|duoc|muon)\s+)?(?:bat|mo|tat|dong|khoa|tang|giam|chup|phat|nghe|tim|ke|noi|cap nhat|lam moi|dong bo|tai lai)\b|^(?:toi )?(?:khong muon|dung|khoi)\b', normalized(text)))


def safe_reply(text='Tôi chưa hiểu rõ yêu cầu. Bạn nói cụ thể hơn nhé.'):
    return {'action': 'NONE', 'response_text': text}


def validate_intent(value, user_text=''):
    if not isinstance(value, dict) or not isinstance(value.get('action'), str):
        return None
    d = dict(value)
    action = d['action'].upper()
    if action not in ACTIONS:
        return None
    d['action'] = action
    for key in ('response_text', 'query', 'title', 'artist', 'target', 'image_url', 'audio_url',
                'caption', 'entity_name', 'summary', 'scientific_name', 'english_keyword'):
        if key in d and d[key] is not None and not isinstance(d[key], str):
            return None
    if 'facts' in d and (not isinstance(d['facts'], list) or not all(isinstance(x, str) for x in d['facts'])):
        return None
    if action in CONTROL and is_negated(user_text):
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
        if d.get('state') not in ('playing', 'paused', 'stopped', 'pause', 'stop'):
            return None
    elif action == 'TAKE_PHOTO':
        if type(d.get('countdown', 3)) is not int or not 1 <= d.get('countdown', 3) <= 10:
            return None
    elif action == 'SHOW_WEATHER':
        d.setdefault('query', '')
    d.setdefault('response_text', '')
    if action in ('NONE', 'COUNTDOWN_HOLIDAY') and not (d.get('response_text') or '').strip():
        return None
    return d


def fast_intent(text, previous=None):
    t = normalized(text)
    t = re.sub(r'^(?:hay |vui long |lam on |ban |giup toi )+', '', t)
    t = re.sub(r' (?:di|nhe|nha|nao|voi|giup toi|cho toi)$', '', t)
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
    if re.fullmatch(r'(?:ngay )?(?:mai|mot|thu .+)(?: thi sao)?', t):
        if previous.get('action') in ('SHOW_WEATHER', 'GET_DATE', 'GET_CALENDAR'):
            return {'action': previous['action'], 'query': previous.get('query', '') if previous['action'] == 'SHOW_WEATHER' else text,
                    'response_text': ''}
        return safe_reply('Bạn muốn hỏi thời tiết, ngày tháng hay lịch trình vào ngày đó?')
    if re.fullmatch(r'(?:tat|dong|huy|dung|ngung|khong|dung) (?:camera|may anh|chup(?: anh)?|soi guong)(?: nua)?', t):
        return {'action': 'CANCEL_PHOTO', 'response_text': 'Đang hủy camera.'}
    if is_negated(t):
        # Never turn a negated or ambiguous command into an opposite physical action.
        return safe_reply('Tôi sẽ không thực hiện thao tác đó.')
    if re.fullmatch(r'(?:cap nhat|lam moi|dong bo|tai lai|refresh) (?:lai )?(?:lich(?: hoc| trinh| lam viec| ca nhan)?|thoi khoa bieu)(?: moi nhat)?', t):
        return {'action': 'REFRESH_CALENDAR', 'response_text': ''}
    if re.fullmatch(r'(?:bay gio |hien tai )?(?:la )?(?:may gio(?: roi)?|xem gio)|gio roi', t):
        return {'action': 'GET_TIME', 'response_text': ''}
    if re.match(r'^(?:xem )?lich(?:\s|$)', t) or re.search(r'\b(lich (hoc|trinh|lam viec)|thoi khoa bieu|tiet hoc|thoi gian hoc)\b', t) or re.fullmatch(r'(?:hom nay|ngay mai|thu .+) (?:co )?hoc (?:gi|khong)', t):
        return {'action': 'GET_CALENDAR', 'query': text, 'response_text': ''}
    if re.fullmatch(r'(?:hom nay|ngay mai|ngay mot|thu .+|ngay \d[\d /a-z]*)?\s*(?:la )?(?:thu may|ngay may|ngay bao nhieu)(?: roi)?|xem ngay|ngay hom nay', t):
        return {'action': 'GET_DATE', 'query': text, 'response_text': ''}
    if re.match(r'^(?:xem |cho toi biet )?(?:thoi tiet|nhiet do|du bao thoi tiet)\b', t) or re.fullmatch(r'(?:hom nay |(?:ngay )?mai )?(?:co mua khong|nong khong|lanh khong)', t):
        location = re.search(r'\b(?:tại|ở)\s+(.+)', text, re.I)
        return {'action': 'SHOW_WEATHER', 'query': location.group(1).strip() if location else '', 'response_text': ''}
    if re.fullmatch(r'(?:chup|chop)(?: anh| hinh)?|(?:mo|bat) (?:camera|may anh)|soi guong|selfie', t):
        return {'action': 'TAKE_PHOTO', 'countdown': 3, 'response_text': ''}
    if re.fullmatch(r'(?:day la (?:cai )?gi|nhan dien(?: vat the)?|quet (?:camera|do vat)|xem vat the)', t):
        return {'action': 'SEARCH', 'target': 'camera', 'response_text': ''}
    image = re.fullmatch(r'(?:tim (?:kiem )?(?:anh|hinh(?: anh)?)|xem (?:anh|hinh)|cho (?:toi )?xem anh)\s+(?:ve\s+)?(.+)', t)
    if image:
        return {'action': 'SEARCH', 'target': 'web_image', 'query': image.group(1), 'response_text': ''}
    if re.fullmatch(r'(?:tat|dung|tam dung|ngung) (?:nhac|bai hat)|stop music|pause music', t):
        return {'action': 'PLAY_MEDIA', 'state': 'stopped', 'title': '', 'artist': '', 'response_text': ''}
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
