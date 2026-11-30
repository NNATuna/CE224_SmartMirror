"""BM-13: real local HTTP streams; no external CDN, AI or music files."""
import asyncio
import io
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch
import wave

import aiohttp
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from backend.services.music_cache import content_id, validate_audio_file
from backend.transport.music_stream import MusicStream


def wav_bytes():
    buffer = io.BytesIO()
    with wave.open(buffer, 'wb') as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(8000)
        output.writeframes(b'\0\0' * 80000)
    return buffer.getvalue()


class MusicStreamTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.audio = wav_bytes()
        self.requests = []
        self.release = asyncio.Event()
        self.started = asyncio.Event()
        upstream = web.Application()
        upstream.router.add_get('/audio/{kind}', self.upstream)
        self.cdn = TestServer(upstream)
        await self.cdn.start_server()
        self.backend = Mock()
        self.backend.find_local_music_track.return_value = None
        self.backend._extract_stream_info.side_effect = self.info
        self.service = MusicStream(self.backend, self.directory.name)
        proxy = web.Application()
        proxy.router.add_get('/stream_music', self.service.handle)
        self.client = TestClient(TestServer(proxy))
        await self.client.start_server()
        # HTTP tests use a deterministic WAV decoder; real ffprobe is checked separately.
        def probe(path):
            try:
                with wave.open(str(path), 'rb') as audio:
                    return audio.getnframes() > 0
            except (OSError, wave.Error, EOFError):
                return False
        patcher = patch('backend.services.music_cache.validate_audio_file', side_effect=probe)
        patcher.start()
        self.addCleanup(patcher.stop)

    async def asyncTearDown(self):
        self.release.set()
        await self.client.close()
        await self.cdn.close()

    def info(self, query):
        return {'id': query, 'extractor_key': 'test', 'title': 'Same title', 'artist': 'Test artist',
                'url': str(self.cdn.make_url('/audio/' + query)), 'ext': 'wav'}

    async def upstream(self, request):
        kind = request.match_info['kind']
        self.requests.append((kind, request.headers.get('Range')))
        if kind in ('403', '404'):
            return web.Response(status=int(kind))
        if kind == 'html':
            return web.Response(body=b'<html>not audio</html>', content_type='audio/wav')
        if kind in ('truncated', 'slow', 'chunked'):
            response = web.StreamResponse(headers={'Content-Type': 'audio/wav'})
            if kind != 'chunked': response.content_length = len(self.audio)
            await response.prepare(request)
            await response.write(self.audio[:16384])
            if kind == 'truncated':
                request.transport.close()
                return response
            if kind == 'slow':
                self.started.set()
                await self.release.wait()
            try:
                await response.write(self.audio[16384:])
                await response.write_eof()
            except ConnectionResetError:
                pass
            return response
        selected = request.headers.get('Range') if kind != 'ignores-range' else None
        if selected:
            start, end = selected[6:].split('-')
            if start:
                first = int(start)
                last = min(int(end) if end else len(self.audio)-1, len(self.audio)-1)
                if kind == 'short-open-range':
                    last = min(last, len(self.audio) // 2)
            else:
                first, last = max(0, len(self.audio)-int(end)), len(self.audio)-1
            return web.Response(status=206, body=self.audio[first:last+1], headers={
                'Content-Type': 'audio/wav', 'Content-Range': f'bytes {first+1 if kind == 'malformed-range' else first}-{last}/{len(self.audio)}'})
        if kind == 'bad-range':
            return web.Response(status=206, body=self.audio, headers={'Content-Type': 'audio/wav',
                'Content-Range': f'bytes 0-{len(self.audio)-1}/{len(self.audio)}'})
        return web.Response(body=self.audio, content_type='audio/wav')

    async def fetch(self, query, headers=None):
        async with self.client.get('/stream_music', params={'q': query}, headers=headers) as response:
            result = response.status, await response.read(), dict(response.headers)
        # Content-Length lets the client finish before the server's decoder/cache commit.
        for _ in range(200):
            if not self.service._locks: break
            await asyncio.sleep(.005)
        return result

    def cached(self, query):
        return self.service.cache.get(content_id(self.info(query)))

    async def test_complete_transfer_is_committed_and_reused(self):
        status, body, _ = await self.fetch('song')
        self.assertEqual(status, 200)
        self.assertEqual(body, self.audio)
        self.assertIsNotNone(self.cached('song'))
        await self.fetch('song')
        self.assertEqual(len(self.requests), 1)
        self.assertFalse(list(self.service.cache.directory.glob('*.part')))

    async def test_two_full_requests_have_one_download_and_one_cache_entry(self):
        results = await asyncio.gather(self.fetch('song'), self.fetch('song'))
        self.assertTrue(all(item[0] == 200 and item[1] == self.audio for item in results))
        self.assertEqual(len(self.requests), 1)
        self.assertEqual(len(list(self.service.cache.directory.glob('*.json'))), 1)
        self.assertFalse(self.service._locks)

    async def test_mpv_open_range_caches_only_a_verified_whole_object(self):
        headers = {'Range': 'bytes=0-'}
        status, body, _ = await self.fetch('song', headers)
        self.assertEqual((status, body), (206, self.audio))
        self.assertIsNotNone(self.cached('song'))
        self.assertEqual((await self.fetch('song', headers))[1], self.audio)
        self.assertEqual(len(self.requests), 1)

        status, body, _ = await self.fetch('short-open-range', headers)
        self.assertEqual(status, 206)
        self.assertLess(len(body), len(self.audio))
        self.assertIsNone(self.cached('short-open-range'))

    async def test_zero_start_partial_open_and_suffix_ranges_never_commit(self):
        for selected in ('bytes=0-63', 'bytes=0-4', 'bytes=100-199', 'bytes=100-', 'bytes=-64'):
            with self.subTest(selected=selected):
                status, body, headers = await self.fetch('song', {'Range': selected})
                self.assertEqual(status, 206)
                self.assertTrue(body)
                self.assertIn('Content-Range', headers)
                self.assertIsNone(self.cached('song'))
        self.assertFalse(list(self.service.cache.directory.glob('*.part')))

    async def test_upstream_errors_close_sessions_and_do_not_create_cache(self):
        original = aiohttp.ClientSession
        sessions = []
        def create(**kwargs):
            session = original(**kwargs)
            sessions.append(session)
            return session
        with patch('backend.transport.music_stream.aiohttp.ClientSession', side_effect=create):
            for code in ('403', '404'):
                self.assertEqual((await self.fetch(code))[0], int(code))
        self.assertTrue(all(session.closed for session in sessions))
        self.assertFalse(list(self.service.cache.directory.iterdir()))

    async def test_connection_error_closes_created_session(self):
        self.backend._extract_stream_info.side_effect = lambda query: {**self.info(query), 'url': 'http://127.0.0.1:1/no-service'}
        original = aiohttp.ClientSession
        sessions = []
        def create(**kwargs):
            session = original(**kwargs)
            sessions.append(session)
            return session
        with patch('backend.transport.music_stream.aiohttp.ClientSession', side_effect=create):
            self.assertEqual((await self.fetch('missing'))[0], 502)
        self.assertTrue(all(session.closed for session in sessions))

    async def test_truncated_and_unexpected_partial_response_do_not_commit(self):
        with self.assertRaises(aiohttp.ClientPayloadError):
            await self.fetch('truncated')
        self.assertEqual((await self.fetch('bad-range'))[0], 502)
        self.assertFalse(list(self.service.cache.directory.glob('*.json')))
        self.assertFalse(list(self.service.cache.directory.glob('*.part')))

    async def test_client_disconnect_cleans_partial_writer(self):
        response = await self.client.get('/stream_music?q=slow')
        await response.content.read(64)
        response.close()
        self.release.set()
        for _ in range(100):
            if not self.service._locks: break
            await asyncio.sleep(.01)
        self.assertFalse(self.service._locks)
        self.assertIsNone(self.cached('slow'))
        self.assertFalse(list(self.service.cache.directory.glob('*.part')))

    async def test_unknown_length_and_fake_audio_are_not_complete_cache(self):
        status, body, _ = await self.fetch('chunked')
        self.assertEqual(status, 200)
        self.assertEqual(body, self.audio)
        self.assertIsNone(self.cached('chunked'))
        self.assertEqual((await self.fetch('html'))[0], 502)
        self.assertIsNone(self.cached('html'))

    async def test_same_title_different_content_never_overwrites(self):
        await self.fetch('song-a')
        await self.fetch('song-b')
        self.assertNotEqual(self.cached('song-a')['path'], self.cached('song-b')['path'])
        self.assertEqual(len(list(self.service.cache.directory.glob('*.json'))), 2)

    async def test_cache_hash_rejects_modified_file_and_range_uses_verified_cache(self):
        await self.fetch('song')
        cached = self.cached('song')
        status, body, _ = await self.fetch('song', {'Range': 'bytes=10-29'})
        self.assertEqual(status, 206)
        self.assertEqual(body, self.audio[10:30])
        self.assertEqual(len(self.requests), 1)
        cached['path'].write_bytes(b'!' + self.audio[1:])
        self.assertIsNone(self.cached('song'))

    async def test_failed_validation_and_disk_commit_do_not_mark_cache_complete(self):
        with patch('backend.services.music_cache.validate_audio_file', return_value=False):
            await self.fetch('song')
        self.assertIsNone(self.cached('song'))
        with patch('backend.services.music_cache.os.replace', side_effect=OSError('disk full')):
            await self.fetch('song')
        self.assertIsNone(self.cached('song'))
        self.assertFalse(list(self.service.cache.directory.glob('*.part')))

    async def test_head_and_ignored_range_never_persist_complete_cache(self):
        async with self.client.head('/stream_music?q=head') as response:
            self.assertEqual(response.status, 200)
            self.assertEqual(await response.read(), b'')
            self.assertEqual(int(response.headers['Content-Length']), len(self.audio))
        status, body, _ = await self.fetch('ignores-range', {'Range': 'bytes=0-63'})
        self.assertEqual(status, 200)
        self.assertEqual(body, self.audio)
        self.assertIsNone(self.cached('head'))
        self.assertIsNone(self.cached('ignores-range'))

    async def test_malformed_content_range_is_rejected(self):
        self.assertEqual((await self.fetch('malformed-range', {'Range': 'bytes=0-63'}))[0], 502)
        self.assertIsNone(self.cached('malformed-range'))

    async def test_cached_query_can_be_served_offline_without_searching_again(self):
        await self.fetch('song')
        cached = self.cached('song')
        self.backend.find_local_music_track.return_value = {**cached, 'audio_url': '/stream_music?id=' + cached['media_id']}
        self.backend._extract_stream_info.reset_mock()
        self.backend._extract_stream_info.side_effect = AssertionError('must not search while cached')
        self.assertEqual((await self.fetch('song'))[1], self.audio)
        self.backend._extract_stream_info.assert_not_called()

    async def test_stream_deadline_closes_partial_response_and_writer(self):
        with patch.dict('os.environ', {'MUSIC_STREAM_TIMEOUT': '.04'}):
            with self.assertRaises(aiohttp.ClientPayloadError):
                await self.fetch('slow')
        for _ in range(100):
            if not self.service._locks: break
            await asyncio.sleep(.005)
        self.assertFalse(self.service._locks)
        self.assertIsNone(self.cached('slow'))
        self.assertFalse(list(self.service.cache.directory.glob('*.part')))

    async def test_write_and_close_errors_still_cleanup_without_committing(self):
        original = self.service.cache.temporary
        class FaultyWriter:
            def __init__(self, file): self.file = file
            def write(self, chunk): raise OSError('disk full')
            def close(self):
                self.file.close()
                raise OSError('flush failed')
        def temporary(media_id):
            file, path = original(media_id)
            return FaultyWriter(file), path
        with patch.object(self.service.cache, 'temporary', side_effect=temporary):
            status, body, _ = await self.fetch('song')
        self.assertEqual(status, 200)
        self.assertEqual(body, self.audio)
        self.assertIsNone(self.cached('song'))
        self.assertFalse(list(self.service.cache.directory.glob('*.part')))


class AudioValidationTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('ffprobe'), 'optional ffprobe unavailable')
    def test_real_decoder_accepts_wav_and_rejects_fake_container(self):
        with TemporaryDirectory() as directory:
            path = Path(directory, 'test.wav')
            path.write_bytes(wav_bytes())
            self.assertTrue(validate_audio_file(path))
            path.write_bytes(b'\0\0\0\x20ftyp' + b'0'*80)
            self.assertFalse(validate_audio_file(path))
