"""Rank music by title/performer, preserving versions and actual source metadata."""
import json
import math
from pathlib import Path
import re
import unicodedata
from urllib.parse import quote
from backend.utils.text import _remove_vietnamese_accents
from backend.services.music_cache import MusicCache


_PRESENTATION = {'official', 'oficial', 'officical', 'music', 'video', 'mv', 'audio', 'hd', 'full', 'hq', '4k', '1080p', '720p',
                 'lyric', 'lyrics', 'viet', 'nam', 'vietnam', 'vietnamese', 'english', 'subtitles',
                 'subtitle', 'vietsub', 'engsub', 'visualizer', 'visualiser'}
_VERSION = re.compile(r'\b(remix|cover|live|karaoke|acoustic|instrumental|beat|lofi|nightcore|mashup|slowed|sped\s+up)\b')


def _noise(value):
    words = re.findall(r'\w+', _remove_vietnamese_accents(value))
    markers = _PRESENTATION - {'viet', 'nam', 'vietnam', 'vietnamese', 'english', 'full'}
    return bool(set(words) & markers) and set(words) <= _PRESENTATION


def _versions(value):
    return set(_VERSION.findall(_remove_vietnamese_accents(value or '')))


def normalized(value):
    def bracket(match):
        return ' ' if _noise(match[1]) else ' ' + match[1] + ' '
    value = unicodedata.normalize('NFKC', value or '')
    value = re.sub(r'[\[(]([^\])]+)[\])]', bracket, value)
    value = _remove_vietnamese_accents(value).lower()
    value = re.sub(r'\bofficial(?: music)?(?: video| mv| audio)?\b|\b(?:lyrics?|mv)\b', ' ', value)
    return re.sub(r'\s+', ' ', re.sub(r'[^\w\s]', ' ', value)).strip()


def artist_key(value):
    value = normalized(value)
    value = re.sub(r'^(?:ca si|nhac si|nhom(?: nhac)?|ban nhac)\s+', '', value)
    if value.replace(' ', '') in ('sontung', 'sontungmtp'):
        return 'son tung'
    return value


def _label(value):
    """Remove presentation labels while keeping musical versions such as Remix."""
    value = unicodedata.normalize('NFKC', value or '')
    value = re.sub(r'[\[(]([^\])]+)[\])]',
                   lambda match: ' ' if _noise(match[1]) else match[0], value)
    return re.sub(r'\s+', ' ', value).strip()


def views(title, artist='', source='metadata'):
    label = _label(title)
    # YouTube commonly puts an OFFICIAL segment between title and performer.
    # ASCII hyphens need spaces so the stage name M-TP stays intact.
    parts = [_label(part) for part in re.split(r'\s+-\s+|\s*[–—|]\s*', label)]
    parts = [part for part in parts if part and not _noise(part)]
    suffix = ''
    if len(parts) > 2 and all(_versions(part) for part in parts[2:]):
        suffix = ' [' + ' - '.join(parts[2:]) + ']'
        parts = parts[:2]
    if len(parts) == 2:
        candidates = [{'title': parts[0] + suffix, 'artist': parts[1], 'metadata_source': source, 'source_title': title},
                      {'title': parts[1] + suffix, 'artist': parts[0], 'metadata_source': source, 'source_title': title}]
        if not artist:
            return candidates
        # Explicit performer metadata must agree with any performer in the title.
        candidates = [dict(item, artist=artist) for item in candidates
                      if _artist_match(artist, item['artist']) >= .9]
        if candidates:
            return candidates
    # Extra meaningful segments (Cover/Live/Remix/etc.) must not become an original.
    return [{'title': parts[0] if len(parts) == 1 else label,
             'artist': artist, 'metadata_source': source}]


def _core(value):
    value = re.sub(r'[\[(]([^\])]+)[\])]',
                   lambda match: ' ' if _versions(match[1]) or _noise(match[1]) else match[0], value or '')
    return re.sub(r'\s+', ' ', _VERSION.sub(' ', normalized(value))).strip()


def _small_typo(left, right):
    """One edit in a longer word, or a transposition; short Vietnamese words stay distinct."""
    if left == right:
        return True
    if len(left) == len(right):
        for index in range(len(left) - 1):
            if len(left) >= 3 and left[:index] + left[index + 1] + left[index] + left[index + 2:] == right:
                return True
        return min(len(left), len(right)) >= 4 and sum(a != b for a, b in zip(left, right)) == 1
    if min(len(left), len(right)) < 4 or abs(len(left) - len(right)) != 1:
        return False
    shorter, longer = sorted((left, right), key=len)
    return any(longer[:index] + longer[index + 1:] == shorter for index in range(len(longer)))


def _title_match(query, candidate):
    query, candidate = _core(query), _core(candidate)
    if not query or not candidate or max(len(query), len(candidate)) > 1024:
        return 0., ''
    if query == candidate or (len(query) >= 6 and query.replace(' ', '') == candidate.replace(' ', '')):
        return 1., 'exact'
    left, right = query.split(), candidate.split()
    if len(left) == len(right) and sum(a != b for a, b in zip(left, right)) == 1:
        if all(_small_typo(a, b) for a, b in zip(left, right)):
            return .965, 'typo'
    coverage = .3 if len(left) >= 3 else .5
    if len(left) < len(right) and len(left) / len(right) >= coverage and (len(left) >= 2 or len(query) >= 5):
        if any(right[index:index + len(left)] == left for index in range(len(right) - len(left) + 1)):
            return .86 + .07 * len(left) / len(right), 'partial'
        iterator = iter(right)
        if all(any(word == item for item in iterator) for word in left):
            return .83 + .07 * len(left) / len(right), 'partial'
    return 0., ''


def _artist_match(query, candidate):
    query_key, candidate_key = artist_key(query), artist_key(candidate)
    if not query_key or not candidate_key:
        return 0.
    if query_key.replace(' ', '') == candidate_key.replace(' ', ''):
        return 1.
    members = re.split(r'\s*(?:[,/&]|\b(?:ft|feat|featuring|x)\b\.?)\s*', candidate, flags=re.I)
    score = 0.
    for member in members:
        key = artist_key(member)
        if query_key.replace(' ', '') == key.replace(' ', ''):
            return 1.
        if len(query_key.replace(' ', '')) >= 3 and key.startswith(query_key + ' '):
            score = max(score, .9)
        left, right = query_key.split(), key.split()
        if len(left) == len(right) and sum(a != b for a, b in zip(left, right)) == 1:
            if all(_small_typo(a, b) for a, b in zip(left, right)):
                score = max(score, .86)
    return score


def _quality(record):
    score = .01 if record.get('metadata_source') in ('provider', 'verified_cache') else 0.
    if record.get('channel_is_verified') is True:
        score += .03
    source_title = record.get('source_title')
    if isinstance(source_title, str) and 'official' in _remove_vietnamese_accents(source_title):
        score += .008
    views = record.get('view_count')
    if type(views) in (int, float) and math.isfinite(views) and views > 0:
        score += min(.008, math.log10(views + 1) / 1000)
    return score


def select(records, title='', artist='', *, prefer_first_exact=False):
    title_key, performer = _core(title), artist_key(artist)
    if title and not title_key:
        return None
    wanted_versions = _versions(title)
    matched = []
    for record in records:
        candidate_title, candidate_artist = record.get('title', ''), record.get('artist', '')
        if not isinstance(candidate_title, str) or not isinstance(candidate_artist, str):
            continue
        if not normalized(candidate_title):
            continue
        source_title = record.get('source_title')
        versions = _versions(candidate_title + ' ' + (source_title if isinstance(source_title, str) else ''))
        if re.search(r'\bcover\b', normalized(candidate_artist)):
            versions.add('cover')
        if versions != wanted_versions:
            continue
        title_score, kind = _title_match(title, candidate_title) if title_key else (1., 'artist')
        if not title_score:
            continue
        unverified = False
        if performer:
            artist_score = _artist_match(artist, candidate_artist)
            if not artist_score:
                # A local title remains playable without inventing performer metadata.
                if not candidate_artist and record.get('metadata_source') in ('filename', 'verified_cache') and kind in ('exact', 'typo'):
                    artist_score, unverified = .7, True
                else:
                    continue
        else:
            artist_score = 1. if candidate_artist else .85
        result = dict(record, match_kind='artist_unverified' if unverified else kind)
        if prefer_first_exact and not performer and kind == 'exact':
            return result
        if unverified:
            result['match_notice'] = 'Đang mở bản có sẵn trên máy; chưa xác nhận được nghệ sĩ.'
        matched.append((.8 * title_score + .2 * artist_score + _quality(record), kind, result))
    if not matched:
        return None
    matched.sort(key=lambda item: (item[1] != 'exact', -item[0], str(item[2].get('audio_url', '')), item[2]['title']))
    score, kind, result = matched[0]
    if title_key:
        for runner_score, runner_kind, runner in matched[1:]:
            same_title = _core(result['title']) == _core(runner['title'])
            compatible_artist = not result.get('artist') or not runner.get('artist') or _artist_match(result['artist'], runner['artist']) > 0
            if same_title and compatible_artist:
                continue
            if kind == 'exact' and runner_kind != 'exact':
                continue
            if score - runner_score < .035:
                return None
    elif performer and len(matched) > 1 and _artist_match(artist, result.get('artist', '')) < 1:
        if any(_artist_match(result['artist'], item[2].get('artist', '')) == 0 for item in matched[1:]):
            return None
    if not title_key and not performer and result.get('source_title'):
        result.update(title=result['source_title'], artist='')
    return result


def online_views(info):
    if not isinstance(info, dict):
        return []
    title = info.get('track') or info.get('title')
    artist = info.get('artist') or ''
    if not artist and isinstance(info.get('artists'), list):
        artist = ' & '.join(value for value in info['artists'] if isinstance(value, str))
    if not isinstance(title, str) or not isinstance(artist, str):
        return []
    candidates = views(title, artist, 'provider')
    if not artist and not any(item.get('artist') for item in candidates):
        channel = info.get('channel') if isinstance(info.get('channel'), str) else ''
        if info.get('channel_is_verified') is True or channel.endswith(' - Topic'):
            # A verified channel may be a publisher. Prefer the performer in the
            # title; use channel metadata only when the title supplies none.
            hint = re.sub(r'\s+(?:-\s*Topic|Official|VEVO)$', '', channel, flags=re.I).strip()
            candidates = views(title, hint, 'provider')
    return [{**info, **item, 'source_title': info.get('source_title') or info.get('title') or title}
            for item in candidates]


def catalog(directory, valid, cache=None):
    directory = Path(directory)
    if not directory.is_dir():
        return []
    result = []
    for path in sorted(directory.iterdir()):
        if not path.is_file() or path.suffix.lower() not in ('.mp3', '.m4a', '.wav', '.ogg', '.webm', '.opus') or not valid(path.name):
            continue
        metadata = None
        try:
            sidecar = json.loads(path.with_suffix('.info.json').read_text())
            if isinstance(sidecar, dict): metadata = online_views(sidecar)
        except (OSError, ValueError):
            pass
        candidates = metadata or views(path.stem, source='filename')
        for item in candidates:
            result.append({**item, 'audio_url': '/modules/MMM-StateControl/music/' + quote(path.name),
                           'local_filename': path.name})
    cache_dir = directory / '.stream_cache'
    if cache_dir.exists():
        cache = cache or MusicCache(directory)
        for manifest in sorted(cache_dir.glob('*.json')):
            item = cache.get(manifest.stem)
            if item:
                result.append({**item, 'metadata_source': 'verified_cache',
                               'audio_url': '/stream_music?id=' + item['media_id']})
    return result
