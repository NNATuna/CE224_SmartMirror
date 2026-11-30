"""Local music lookup, stream metadata and backend playback.

Methods operate on the shared MirrorBackend instance; construction and state
ownership remain in mirror_server.py during this structural extraction.
"""

import asyncio
import os
import re
import time
import urllib.parse

from backend.paths import MUSIC_DIR
from uuid import uuid4
from backend.services.music_catalog import catalog, select, online_views, normalized
from backend.services.music_cache import MusicCache, content_id, local_path
from backend.services.music_player import MusicPlayer
from backend.controllers.request_session import current_request
from backend.utils.execution import run_blocking, setting, remaining, check_budget

try:
    import yt_dlp
    HAS_YTDLP = True
except ImportError:
    yt_dlp = None
    HAS_YTDLP = False


class MediaServiceMixin:
    """Local music lookup, stream metadata and backend playback."""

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
                result = downloader.extract_info('ytsearch10:' + query, download=False)
            check_budget()
            entries = result.get('entries') if isinstance(result, dict) and 'entries' in result else [result]
            records = []
            for entry in list(entries or [])[:10]:
                check_budget()
                if not isinstance(entry, dict) or not entry.get('url') or not content_id(entry) or entry.get('id') == exclude_id:
                    continue
                records.extend(item for item in online_views(entry) if not exclude_title
                               or normalized(item['title']) != normalized(exclude_title))
            chosen = select(records, title, artist, prefer_first_exact=True)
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

    def _music_proxy_url(self, identifier):
        access = getattr(self, 'access', None)
        host = access.settings.http_host if access else '127.0.0.1'
        host = {'0.0.0.0': '127.0.0.1', '::': '::1'}.get(host, host)
        if ':' in host:
            host = f'[{host}]'
        path = access.link('/stream_music', 'media', identifier, ttl=86400) if access else '/stream_music?'
        separator = '&' if access else ''
        return f'http://{host}:{self.http_port}{path}{separator}id={identifier}'

    def _music_lock(self):
        lock = getattr(self, '_media_lock', None)
        if lock is None:
            lock = self._media_lock = asyncio.Lock()
        return lock

    async def _publish_music_state(self, playback, state, reason=None):
        if playback is not getattr(self, '_media_playback', None):
            return
        if (playback['state'], playback.get('reason')) == (state, reason):
            return
        playback.update(state=state, reason=reason)
        if state == 'error':
            print(f'[Music] Playback error: {reason}')
        token = current_request.set(None)
        try:
            await self.broadcast(dict(playback, action='MEDIA_STATE'))
        finally:
            current_request.reset(token)

    async def _close_music_player(self):
        player = getattr(self, '_music_player', None)
        if player is not None:
            closing = asyncio.create_task(player.close())
            try:
                await asyncio.shield(closing)
            except asyncio.CancelledError:
                await closing
                raise
            finally:
                self._music_player = None

    async def _stop_music_locked(self):
        self._music_paused_for_voice = None
        self._music_user_paused = False
        playback = getattr(self, '_media_playback', None)
        try:
            await self._close_music_player()
        finally:
            if playback:
                await self._publish_music_state(playback, 'stopped')

    async def _set_music_paused(self, player, playback, paused):
        if (paused and playback['state'] == 'paused') or await player.set_paused(paused):
            return True
        if playback['state'] not in ('ended', 'error'):
            await self._close_music_player()
            self._music_paused_for_voice = None
            await self._publish_music_state(playback, 'error', 'pause_failed' if paused else 'resume_failed')
        return False

    async def stop_music(self):
        async with self._music_lock():
            await self._stop_music_locked()

    async def pause_music_for_voice(self):
        async with self._music_lock():
            player = getattr(self, '_music_player', None)
            playback = getattr(self, '_media_playback', None)
            if (player and playback['state'] in ('loading', 'playing')
                    and not self._music_user_paused and self._music_paused_for_voice is None):
                self._music_paused_for_voice = playback
                await self._set_music_paused(player, playback, True)

    async def resume_music_after_voice(self):
        if os.getenv('MUSIC_AUTO_RESUME_AFTER_VOICE', 'false').lower() not in ('true', '1', 'yes'):
            return
        async with self._music_lock():
            playback = getattr(self, '_music_paused_for_voice', None)
            if (playback and playback is self._media_playback and self._music_player
                    and self.current_sub_state == 'idle' and self.current_state == 1):
                self._music_paused_for_voice = None
                if playback['state'] not in ('ended', 'error', 'stopped'):
                    await self._set_music_paused(self._music_player, playback, False)

    async def play_media(self, title='', artist='', state='playing'):
        self._ensure_current_request()
        state = str(state or 'playing').lower()
        if state in ('stopped', 'stop', 'paused', 'pause', 'resume'):
            async with self._music_lock():
                self._ensure_current_request()
                self._music_paused_for_voice = None
                playback = getattr(self, '_media_playback', None)
                player = getattr(self, '_music_player', None)
                message = 'Không có bài nhạc đang mở.'
                if state in ('stopped', 'stop'):
                    await self._stop_music_locked()
                    if player:
                        message = 'Đã dừng nhạc.'
                elif player and playback['state'] in ('playing', 'loading', 'paused'):
                    paused = state in ('paused', 'pause')
                    self._music_user_paused = paused
                    if await self._set_music_paused(player, playback, paused):
                        message = 'Đã tạm dừng nhạc.' if paused else 'Đang tiếp tục phát nhạc.'
                    else:
                        message = 'Không thể điều khiển trình phát nhạc.'
                self.current_sub_state = 'idle'
                await self.broadcast({'action': 'PLAY_MEDIA', 'response_text': message})
            return

        title, artist = (title or '').strip(), (artist or '').strip()
        if title.lower() in ('bài hát', 'nhạc'):
            title = ''
        if artist.lower() == 'ca sĩ':
            artist = ''
        previous = getattr(self, '_music_track', None) if not title else None
        exclusions = {'exclude_url': previous['audio_url'], 'exclude_title': previous['title']} if previous else {}
        if not title and not artist:
            track = await run_blocking(self.get_random_music_track, key='music.local', timeout=4, **exclusions)
        else:
            track = await run_blocking(self.find_local_music_track, title, artist, key='music.local', timeout=4, **exclusions)
        if track is None:
            query = f'{title} {artist}'.strip() or 'nhạc thư giãn'
            info = await run_blocking(self._extract_stream_info, query, title=title, artist=artist,
                                     exclude_id=previous.get('source_id', '') if previous else '',
                                     exclude_title=previous['title'] if previous else '',
                                     key='music.extract', timeout=setting('MEDIA_LOOKUP_TIMEOUT', 12))
            self._ensure_current_request()
            if info:
                identifier = content_id(info)
                if not isinstance(getattr(self, '_media_sources', None), dict):
                    self._media_sources = {}
                self._media_sources[identifier] = dict(info, _stored_at=time.monotonic())
                if len(self._media_sources) > 128:
                    self._media_sources.pop(next(iter(self._media_sources)))
                track = {'title': info['title'], 'artist': info.get('artist', ''), 'source_id': info['id'],
                         'media_id': identifier, 'audio_url': '/stream_music?id=' + identifier}

        async with self._music_lock():
            self._ensure_current_request()
            if getattr(self, '_closing', False):
                return
            try:
                await self._close_music_player()
                self._ensure_current_request()
            except asyncio.CancelledError:
                await self._stop_music_locked()
                raise
            self._music_paused_for_voice = None
            self._music_user_paused = False
            self._music_track = track
            playback = {'playback_id': uuid4().hex, 'title': track['title'] if track else title,
                        'artist': track.get('artist', '') if track else artist,
                        'state': 'loading' if track else 'error'}
            self._media_playback = playback
            if track:
                self.current_state = 1
                self.current_sub_state = 'idle'
                message = track.get('match_notice') or 'Đang mở bài ' + playback['title'] + '.'
                try:
                    await self.broadcast(dict(playback, action='PLAY_MEDIA', response_text=message))
                    await self._start_music_track(track, playback)
                except asyncio.CancelledError:
                    await self._stop_music_locked()
                    raise
                return

            message = 'Mình chưa chọn được bản phù hợp. Bạn nói thêm tên ca sĩ hoặc một đoạn tên bài nhé.'
            await self.broadcast(dict(playback, action='PLAY_MEDIA', response_text=message))
        await self.ai_speak(message)

    async def _start_music_track(self, track, playback):
        source = (self._music_proxy_url(track['media_id']) if track.get('media_id')
                  else local_path(MUSIC_DIR, track['audio_url']))
        if not source:
            await self._publish_music_state(playback, 'error', 'missing_source')
            return
        player = getattr(self, '_music_player_factory', MusicPlayer)()

        async def on_state(value, reason):
            await self._publish_music_state(playback, value, reason)

        try:
            await player.start(str(source), on_state)
        except OSError as exc:
            print(f'[Music] Player startup failed: {type(exc).__name__}')
            await self._publish_music_state(playback, 'error', 'player_unavailable')
        else:
            self._music_player = player
