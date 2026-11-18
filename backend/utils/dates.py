"""Shared Vietnamese date slots, interpreted in the mirror's timezone."""
from datetime import date, datetime, timedelta
import os
import re
from zoneinfo import ZoneInfo
from backend.utils.text import _remove_vietnamese_accents


def mirror_timezone():
    return ZoneInfo(os.getenv('MIRROR_TIMEZONE', 'Asia/Ho_Chi_Minh'))


def local_now():
    return datetime.now(mirror_timezone())


def parse_target_date(text, base_date=None):
    base = base_date or local_now().date()
    t = _remove_vietnamese_accents(text or '').lower()
    explicit = re.search(r'\bngay\s+(\d{1,2})(?:\s*(?:thang|/)\s*(\d{1,2}))?(?:\s*(?:nam|/)\s*(\d{4}))?\b', t)
    if explicit:
        day, month, year = explicit.groups()
        target = date(int(year or base.year), int(month or base.month), int(day))
        return target, target.strftime('Ngày %d/%m/%Y')
    for pattern, delta, label in (
        (r'\b(hom qua)\b', -1, 'Hôm qua'),
        (r'\b(ngay mot|mot|ngay kia)\b', 2, 'Ngày mốt'),
        (r'\b(ngay mai|mai|hom sau)\b', 1, 'Ngày mai'),
        (r'\b(hom nay|bua nay|hom ni)\b', 0, 'Hôm nay'),
    ):
        if re.search(pattern, t):
            return base + timedelta(days=delta), label
    match = re.search(r'\b(?:thu\s+(hai|ba|tu|nam|sau|bay|2|3|4|5|6|7)|chu nhat|chua nhat|cn)\b', t)
    if match:
        day = match.group(1)
        weekday = {'hai': 0, 'ba': 1, 'tu': 2, 'nam': 3, 'sau': 4, 'bay': 5,
                   '2': 0, '3': 1, '4': 2, '5': 3, '6': 4, '7': 5}.get(day, 6)
        monday = base - timedelta(days=base.weekday())
        if re.search(r'\btuan (sau|toi)\b', t):
            target = monday + timedelta(days=7 + weekday)
        elif 'tuan nay' in t:
            target = monday + timedelta(days=weekday)
        else:
            target = base + timedelta(days=(weekday - base.weekday()) % 7)
            if target == base and re.search(r'\btoi\b', t):
                target += timedelta(days=7)
        return target, target.strftime('Ngày %d/%m/%Y')
    if re.search(r'\btuan (sau|toi)\b', t):
        target = base + timedelta(days=7)
        return target, target.strftime('Ngày %d/%m/%Y')
    return base, 'Hôm nay'
