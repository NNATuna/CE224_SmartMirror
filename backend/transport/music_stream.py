"""Audio proxy: scoped upstream resources, one complete-cache writer per ID."""
import asyncio
from contextlib import asynccontextmanager
import hashlib
import os
import re
import time
import weakref
from collections import Counter

import aiohttp
from aiohttp import web

from backend.services.music_cache import MusicCache, audio_signature, content_id, local_path, validate_range
from backend.utils.execution import run_blocking, setting, ServiceBusy, WorkTimeout

CORS = {'Accept-Ranges': 'bytes',
        'Access-Control-Expose-Headers': 'Content-Length, Content-Range, Accept-Ranges'}


class CachedResponse(web.FileResponse):
    """Protect cached bytes until FileResponse has finished preparing/sending."""
    def __init__(self, stream, path, **kwargs):
        super().__init__(path, **kwargs)
        stream.leases[str(path)] += 1
        def release():
            stream.leases[str(path)] -= 1
            if stream.leases[str(path)] <= 0: del stream.leases[str(path)]
        self._release = weakref.finalize(self, release)

    async def prepare(self, request):
        try:
            return await super().prepare(request)
        finally:
            self._release()


class MusicStream:
    def __init__(self, backend, music_dir):
        self.backend = backend
        self.cache = MusicCache(music_dir)
        self.music_dir = music_dir
        self._locks = {}
        self.active_requests = 0
        self.maintenance = False
        self.leases = Counter()
        self._extracting = {}

    async def _extract(self, query):
        task = self._extracting.get(query)
        if task is None:
            task = asyncio.create_task(run_blocking(self.backend._extract_stream_info, query,
                key='music.extract', timeout=setting('MEDIA_LOOKUP_TIMEOUT', 12)))
            self._extracting[query] = task
            def finished(done):
                self._extracting.pop(query, None)
                if not done.cancelled(): done.exception()
            task.add_done_callback(finished)
        return await asyncio.shield(task)

    @asynccontextmanager
    async def _writer(self, key, ranged):
        if ranged or key is None:
            yield
            return
        lock, users = self._locks.get(key, (asyncio.Lock(), 0))
        self._locks[key] = (lock, users + 1)
        try:
            async with asyncio.timeout(setting('MUSIC_STREAM_TIMEOUT', 600)):
                await lock.acquire()
            try:
                yield
            finally:
                lock.release()
        finally:
            lock, users = self._locks[key]
            if users == 1: self._locks.pop(key, None)
            else: self._locks[key] = (lock, users - 1)

    async def handle(self, request):
        if self.maintenance or self.active_requests >= 8:
            return web.Response(status=503, text='Too many streams')
        self.active_requests += 1
        try:
            return await self._handle(request)
        finally:
            self.active_requests -= 1

    async def _handle(self, request):
        query = request.query.get('q', '').strip()
        media_id = request.query.get('id', '')
        if not query and not media_id:
            return web.Response(status=400, text='Thiếu mã nội dung hoặc truy vấn', headers=CORS)
        requested = request.headers.get('Range')
        if requested and (len(requested) > 128 or not re.fullmatch(r'bytes=(\d+)-(\d*)|bytes=-(\d+)', requested)):
            return web.Response(status=416, text='Unsupported Range', headers=CORS)
        try:
            if media_id:
                cached = await run_blocking(self.cache.get, media_id, key='music.cache', timeout=5)
                if cached:
                    return CachedResponse(self, cached['path'], headers={**CORS, 'Content-Type': cached['content_type']})
                entry = getattr(self.backend, '_media_sources', {}).get(media_id)
                if not entry or time.monotonic() - entry.get('_stored_at', time.monotonic()) > 600:
                    return web.Response(status=404, text='Nguồn phát đã hết hạn, hãy chọn lại bài', headers=CORS)
                info = entry
            else:
                track = await run_blocking(self.backend.find_local_music_track, query, key='music.local', timeout=5)
                if track and track.get('media_id'):
                    cached = await run_blocking(self.cache.get, track['media_id'], key='music.cache', timeout=5)
                    if cached:
                        return CachedResponse(self, cached['path'], headers={**CORS, 'Content-Type': cached['content_type']})
                path = local_path(self.music_dir, track.get('audio_url')) if track else None
                if path:
                    return web.FileResponse(path, headers=CORS)
                info = await self._extract(query)
            if not info or not isinstance(info.get('url'), str):
                return web.Response(status=404, text='Không tìm thấy nguồn âm thanh', headers=CORS)
            actual_id = content_id(info)
            if media_id and actual_id != media_id:
                return web.Response(status=502, text='Nguồn không khớp mã nội dung', headers=CORS)
            partial_request = requested not in (None, 'bytes=0-') or request.method == 'HEAD'
            async with self._writer(actual_id, partial_request):
                if actual_id:
                    cached = await run_blocking(self.cache.get, actual_id, key='music.cache', timeout=5)
                    if cached:
                        return CachedResponse(self, cached['path'], headers={**CORS, 'Content-Type': cached['content_type']})
                return await self._pipe(request, info, requested, actual_id)
        except (WorkTimeout, asyncio.TimeoutError):
            return web.Response(status=504, text='Nguồn âm thanh phản hồi quá chậm', headers=CORS)
        except ServiceBusy:
            return web.Response(status=503, text='Nguồn phát đang bận', headers=CORS)
        except (aiohttp.ClientError, OSError, ValueError):
            return web.Response(status=502, text='Không thể tải nguồn âm thanh', headers=CORS)

    async def _pipe(self, request, info, requested, media_id):
        headers = dict(info.get('http_headers') or {})
        headers['Accept-Encoding'] = 'identity'
        if requested: headers['Range'] = requested
        timeout = aiohttp.ClientTimeout(total=setting('MUSIC_STREAM_TIMEOUT', 600), connect=5, sock_read=10)
        temporary = None
        output = None
        response = None
        def close_output():
            nonlocal output
            target, output = output, None
            if target is None:
                return True
            try:
                target.close()
                return True
            except OSError:
                try: target.close()
                except OSError: pass
                return False
        try:
            async with asyncio.timeout(setting('MUSIC_STREAM_TIMEOUT', 600)):
                async with aiohttp.ClientSession(timeout=timeout, auto_decompress=False) as session:
                    method = 'HEAD' if getattr(request, 'method', 'GET') == 'HEAD' else 'GET'
                    async with session.request(method, info['url'], headers=headers) as upstream:
                        if upstream.status not in (200, 206):
                            return web.Response(status=upstream.status if upstream.status in (403, 404, 416, 429) else 502,
                                                text='Nguồn âm thanh từ chối yêu cầu', headers={**CORS, **(
                                                    {'Content-Range': upstream.headers['Content-Range']} if upstream.status == 416 and 'Content-Range' in upstream.headers else {})})
                        if not validate_range(requested, upstream.status, upstream.headers):
                            return web.Response(status=502, text='Phản hồi byte range không hợp lệ', headers=CORS)
                        mime = upstream.headers.get('Content-Type', '').split(';')[0].lower()
                        if not (mime.startswith('audio/') or mime in ('video/mp4', 'video/webm', 'application/octet-stream')):
                            return web.Response(status=502, text='Nguồn không phải audio', headers=CORS)
                        length = int(upstream.headers['Content-Length']) if 'Content-Length' in upstream.headers else None
                        if length is not None and length <= 0:
                            return web.Response(status=502, text='Audio rỗng', headers=CORS)
                        # mpv starts at byte zero. Cache only if the response accounts for the whole object.
                        full_response = upstream.status == 200 or (requested == 'bytes=0-' and length is not None
                            and upstream.headers.get('Content-Range') == f'bytes 0-{length - 1}/{length}')
                        expected_size = info.get('filesize')
                        if (full_response and type(expected_size) is int and expected_size > 0
                                and length is not None and length != expected_size):
                            return web.Response(status=502, text='Kích thước nguồn thay đổi', headers=CORS)
                        if method == 'HEAD':
                            return web.Response(status=upstream.status, headers={**CORS, **{
                                key: upstream.headers[key] for key in ('Content-Type', 'Content-Length', 'Content-Range') if key in upstream.headers}})
                        # Inspect only whole-object starts; middle ranges have no container header.
                        iterator = upstream.content.iter_chunked(64 * 1024).__aiter__()
                        prefix = bytearray()
                        while len(prefix) < 12:
                            try: prefix.extend(await anext(iterator))
                            except StopAsyncIteration: break
                        starts_at_zero = upstream.status == 200 or (upstream.headers.get('Content-Range') or '').startswith('bytes 0-')
                        if starts_at_zero and (len(prefix) >= 12 or upstream.status == 200) and not audio_signature(prefix):
                            return web.Response(status=502, text='Dữ liệu không có chữ ký audio hợp lệ', headers=CORS)
                        passthrough = {**CORS, 'Content-Type': mime}
                        for key in ('Content-Length', 'Content-Range'):
                            if key in upstream.headers: passthrough[key] = upstream.headers[key]
                        response = web.StreamResponse(status=upstream.status, headers=passthrough)
                        await response.prepare(request)
                        eligible = (requested in (None, 'bytes=0-') and full_response and media_id and length
                                    and length <= int(os.getenv('MUSIC_CACHE_MAX_MB', '512')) * 1024**2)
                        if eligible:
                            output, temporary = self.cache.temporary(media_id)
                        digest = hashlib.sha256()
                        count = 0
                        async def write(chunk):
                            nonlocal count, output
                            count += len(chunk)
                            if length is not None and count > length:
                                raise ValueError('Upstream exceeds advertised size')
                            if output:
                                try:
                                    await run_blocking(output.write, chunk, key='music.disk', timeout=3)
                                    digest.update(chunk)
                                except (OSError, ServiceBusy, WorkTimeout):
                                    close_output()
                            await response.write(chunk)
                        await write(prefix)
                        async for chunk in iterator:
                            await write(chunk)
                        if length is not None and count != length:
                            raise ValueError('Incomplete audio body')
                        if output and close_output():
                            await run_blocking(self.cache.commit, temporary, info, count, digest.hexdigest(), mime,
                                               key='music.commit', timeout=6)
                        await response.write_eof()
                        return response
        except asyncio.CancelledError:
            raise
        except (aiohttp.ClientError, ConnectionError, OSError, ValueError, asyncio.TimeoutError, WorkTimeout, ServiceBusy):
            if response is not None:
                # Headers already sent: close transport so a short body cannot masquerade as complete.
                if request.transport:
                    request.transport.close()
                return response
            raise
        finally:
            close_output()
            if temporary:
                try: os.unlink(temporary)
                except FileNotFoundError: pass
                except OSError: print('[Music] Could not remove an incomplete temporary file')
