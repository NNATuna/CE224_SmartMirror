"""Local music lookup, downloads, stream metadata and playback.

Methods operate on the shared MirrorBackend instance; construction and state
ownership remain in mirror_server.py during this structural extraction.
"""

import asyncio
import os
import re
import time
import urllib.parse
from typing import Any, Dict, Optional

from backend.paths import MUSIC_DIR
from backend.utils.text import _remove_vietnamese_accents
from uuid import uuid4
from backend.services.music_catalog import catalog, select, online_views, normalized
from backend.services.music_cache import MusicCache, content_id, validate_audio_file
from backend.utils.execution import run_blocking, setting, remaining, check_budget

try:
    import yt_dlp
    HAS_YTDLP = True
except ImportError:
    yt_dlp = None
    HAS_YTDLP = False


class MediaServiceMixin:
    """Local music lookup, downloads, stream metadata and playback."""

    def _is_valid_music_file(self, fname: str) -> bool:
        """Kiểm tra tệp âm thanh có phải bài hát hợp lệ hay không (loại bỏ tệp podcast, truyện, video hướng dẫn, v.v.)"""
        if fname.endswith(".part"):
            return False
        base = os.path.splitext(fname)[0]
        # Bỏ qua các file tên thuần 11 ký tự mã video YouTube không có khoảng trắng
        if len(base) == 11 and " " not in base and not os.path.isfile(os.path.join(MUSIC_DIR, base + '.info.json')):
            return False
        f_lower = fname.lower()
        junk_keywords = ["truyện", "truyen", "audi mmi", "how to enable", "trong sinh", "đ.út súng", "học sinh nghèo", "trọng sinh"]
        if any(k in f_lower for k in junk_keywords):
            return False
        return True

    def _catalog_tracks(self):
        from pathlib import Path
        directory = Path(MUSIC_DIR)
        signature = (str(directory), directory.stat().st_mtime_ns if directory.exists() else 0,
                     (directory / '.stream_cache').stat().st_mtime_ns if (directory / '.stream_cache').exists() else 0)
        previous = getattr(self, '_music_catalog', None)
        if previous and previous[0] == signature and time.monotonic() < previous[1]:
            return previous[2]
        verifier = getattr(self, '_library_cache', None)
        if (directory / '.stream_cache').is_dir() and (verifier is None or verifier.directory.parent != directory):
            verifier = MusicCache(directory)
            self._library_cache = verifier
        tracks = catalog(MUSIC_DIR, self._is_valid_music_file, verifier)
        check_budget()
        self._music_catalog = (signature, time.monotonic() + 2, tracks)
        return tracks

    def find_local_music_track(self, title='', artist='', exclude_url='', exclude_title=''):
        if not title and not artist:
            return None
        tracks = [item for item in self._catalog_tracks() if item.get('audio_url') != exclude_url
                  and (not exclude_title or normalized(exclude_title) not in (normalized(item['title']), normalized(item.get('source_title', ''))))]
        return select(tracks, title, artist)

    def get_random_music_track(self, exclude_url='', exclude_title=''):
        import random
        tracks = {}
        for item in self._catalog_tracks():
            if item['audio_url'] == exclude_url or (exclude_title and normalized(exclude_title) in (normalized(item['title']), normalized(item.get('source_title', '')))):
                continue
            item = dict(item)
            if item.get('source_title') and item.get('metadata_source') == 'filename':
                item.update(title=item['source_title'], artist='')
            tracks[item['audio_url']] = item
        return random.choice(list(tracks.values())) if tracks else None

    def _extract_stream_info(self, query, title=None, artist='', exclude_id='', exclude_title=''):
        if not HAS_YTDLP:
            return None
        title = query if title is None else title
        key = (query, title, artist, exclude_id, exclude_title)
        cache = getattr(self, '_stream_cache', {})
        cached = cache.get(key)
        if cached and time.monotonic() - cached[1] < 600:
            return cached[0]
        options = {'format': 'bestaudio[ext=m4a]/bestaudio', 'noplaylist': True,
                   'quiet': True, 'no_warnings': True,
                   'socket_timeout': remaining(6), 'retries': 0, 'extractor_retries': 0,
                   'fragment_retries': 0}
        check_budget()
        try:
            # Rank inexpensive search metadata before resolving a single audio source.
            with yt_dlp.YoutubeDL({**options, 'extract_flat': True}) as downloader:
                result = downloader.extract_info('ytsearch10:' + query + ' audio', download=False)
            check_budget()
            entries = result.get('entries') if isinstance(result, dict) and 'entries' in result else [result]
            records = []
            for entry in list(entries or [])[:10]:
                check_budget()
                if not isinstance(entry, dict) or not entry.get('url') or not content_id(entry) or entry.get('id') == exclude_id:
                    continue
                records.extend(item for item in online_views(entry) if not exclude_title
                               or normalized(item['title']) != normalized(exclude_title))
            chosen = select(records, title, artist)
            if chosen:
                check_budget()
                expected = chosen['id']
                with yt_dlp.YoutubeDL({**options, 'extract_flat': False, 'socket_timeout': remaining(6)}) as downloader:
                    resolved = downloader.extract_info('https://www.youtube.com/watch?v=' + urllib.parse.quote(expected, safe=''), download=False)
                check_budget()
                if not isinstance(resolved, dict) or resolved.get('id') != expected or not resolved.get('url'):
                    return None
                chosen = select(online_views(resolved), title, artist)
                if not chosen:
                    return None
                cache[key] = (chosen, time.monotonic())
                if len(cache) > 128: cache.pop(next(iter(cache)))
                self._stream_cache = cache
            return chosen
        except Exception as exc:
            print(f'[Music] Extraction failed: {type(exc).__name__}')
            return None

    def _download_music_track(self, title, artist=''):
        # Legacy synchronous entry point: download only the selected identity.
        info = self._extract_stream_info(f'{title} {artist}'.strip(), title=title, artist=artist)
        if not info or not info.get('webpage_url'):
            return None
        options = {'format': 'bestaudio', 'outtmpl': os.path.join(MUSIC_DIR, '%(id)s.%(ext)s'),
                   'writeinfojson': True, 'noplaylist': True, 'quiet': True,
                   'socket_timeout': remaining(6), 'retries': 0}
        try:
            with yt_dlp.YoutubeDL(options) as downloader:
                saved = downloader.extract_info(info['webpage_url'], download=True)
                path = downloader.prepare_filename(saved)
            check_budget()
            if saved.get('id') != info['id'] or not validate_audio_file(path):
                return None
            return {'title': info['title'], 'artist': info.get('artist', ''),
                    'audio_url': '/modules/MMM-StateControl/music/' + urllib.parse.quote(os.path.basename(path))}
        except Exception as exc:
            print(f'[Music] Download failed: {type(exc).__name__}')
            return None

    def get_music_track(self, title='', artist=''):
        return self.find_local_music_track(title, artist) if title or artist else self.get_random_music_track()

    def _media_url(self, path):
        if not path.startswith('/stream_music'):
            return path
        access = getattr(self, 'access', None)
        host = access.settings.http_host if access and access.settings.http_host in ('127.0.0.1', 'localhost', '::1') else self.lan_ip
        if ':' in host: host = '[' + host + ']'
        base = os.getenv('MEDIA_PUBLIC_BASE_URL', '').rstrip('/') or f'http://{host}:{self.http_port}'
        access = getattr(self, 'access', None)
        if access:
            query = urllib.parse.parse_qs(urllib.parse.urlsplit(path).query)
            identifier = query.get('id', [''])[0]
            if identifier:
                signed = access.link('/stream_music', 'media', identifier, ttl=86400)
                return base + signed + '&id=' + identifier
        return base + path

    async def handle_media_playback(self, data, client_id):
        playback = getattr(self, '_media_playback', None)
        if not playback or data.get('playback_id') != playback['playback_id']:
            return
        state = data.get('state')
        if state not in ('loading', 'playing', 'paused', 'stopped', 'ended', 'error'):
            return
        clients = playback.setdefault('clients', {})
        clients[client_id] = {'state': state, 'connected': True, 'reason': data.get('reason') if data.get('reason') in (
            'network_error', 'decode_error', 'not_allowed', 'missing_source', 'play_failed') else None}
        states = [entry['state'] for entry in clients.values() if entry.get('connected')]
        playback['state'] = next((value for value in ('playing', 'loading', 'paused', 'error', 'ended', 'stopped') if value in states), 'unknown')
        if state == 'error':
            print(f'[Music] Player reported failure ({client_id})')

    def handle_media_disconnect(self, client_id):
        playback = getattr(self, '_media_playback', None)
        if not playback:
            return
        client = playback.get('clients', {}).get(client_id)
        if client:
            client['connected'] = False
            if not any(entry.get('connected') for entry in playback['clients'].values()):
                playback['state'] = 'unknown'

    async def play_media(self, title='', artist='', state='playing', audio_url=None, response_text=None):
        self._ensure_current_request()
        current = getattr(self, '_media_playback', None)
        state = str(state or 'playing').lower()
        if state in ('stopped', 'stop', 'paused', 'pause'):
            wanted = 'paused' if state in ('paused', 'pause') else 'stopped'
            playback = current or {'playback_id': uuid4().hex, 'title': '', 'artist': '', 'audio_url': '', 'state': 'unknown'}
            playback['desired_state'] = wanted
            self._media_playback = playback
            await self.broadcast({**{k:v for k,v in playback.items() if k != 'clients'}, 'action': 'PLAY_MEDIA', 'state': wanted,
                                  'response_text': 'Đang gửi yêu cầu tạm dừng nhạc.' if wanted == 'paused' else 'Đang gửi yêu cầu dừng nhạc.'})
            self.current_sub_state = 'idle'
            return
        title, artist = (title or '').strip(), (artist or '').strip()
        if title.lower() in ('bài hát', 'nhạc'): title = ''
        if artist.lower() == 'ca sĩ': artist = ''
        previous_url = current.get('audio_url', '') if current and not title else ''
        if previous_url.startswith('http') and '/stream_music' in previous_url:
            previous_url = urllib.parse.urlsplit(previous_url).path + '?' + urllib.parse.urlsplit(previous_url).query
        if audio_url:
            track = {'title': title, 'artist': artist, 'audio_url': audio_url}
        elif not title and not artist:
            track = await run_blocking(self.get_random_music_track, key='music.local', timeout=4,
                                       **({'exclude_url': previous_url, 'exclude_title': current.get('title', '')} if previous_url else {}))
        else:
            track = await run_blocking(self.find_local_music_track, title, artist, key='music.local', timeout=4,
                                       **({'exclude_url': previous_url, 'exclude_title': current.get('title', '')} if previous_url else {}))
        if track is None:
            query = f'{title} {artist}'.strip() or 'nhạc thư giãn'
            info = await run_blocking(self._extract_stream_info, query, title=title, artist=artist,
                                     exclude_id=current.get('source_id', '') if current and not title else '',
                                     exclude_title=current.get('title', '') if current and not title else '',
                                     key='music.extract', timeout=setting('MEDIA_LOOKUP_TIMEOUT', 12))
            self._ensure_current_request()
            if info:
                identifier = content_id(info)
                if not isinstance(getattr(self, '_media_sources', None), dict): self._media_sources = {}
                self._media_sources[identifier] = dict(info, _stored_at=time.monotonic())
                if len(self._media_sources) > 128: self._media_sources.pop(next(iter(self._media_sources)))
                track = {'title': info['title'], 'artist': info.get('artist', ''), 'source_id': info['id'],
                         'media_id': identifier, 'audio_url': '/stream_music?id=' + identifier}
        self._ensure_current_request()
        if not track:
            message = 'Mình chưa chọn được bản phù hợp. Bạn nói thêm tên ca sĩ hoặc một đoạn tên bài nhé.'
            failed = {'action': 'PLAY_MEDIA', 'state': 'error', 'playback_id': uuid4().hex,
                      'title': title, 'artist': artist, 'audio_url': '', 'response_text': message}
            self._media_playback = dict(failed)
            await self.broadcast(failed)
            await self.ai_speak(message)
            return
        playback = {'playback_id': uuid4().hex, 'media_id': track.get('media_id'), 'source_id': track.get('source_id'),
                    'title': track.get('title', ''), 'artist': track.get('artist', ''), 'state': 'loading',
                    'audio_url': self._media_url(track['audio_url']), 'match_kind': track.get('match_kind'), 'clients': {}}
        self._media_playback = playback
        self.current_state = 1
        self.current_sub_state = 'idle'
        await self.broadcast({**{k:v for k,v in playback.items() if k != 'clients'}, 'action': 'PLAY_MEDIA',
                              'state': 'playing', 'response_text': track.get('match_notice') or 'Đang mở bài ' + playback['title'] + '.'})
        # Actual playback success comes from MEDIA_PLAYBACK, not an optimistic TTS claim.
