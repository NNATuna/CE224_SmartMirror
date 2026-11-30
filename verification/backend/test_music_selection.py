"""BM-14: conservative matching, actual metadata, identity and player feedback."""
import json
from urllib.parse import parse_qs, urlsplit
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, AsyncMock, patch

from backend.services.media_service import MediaServiceMixin
from backend.transport.access import AccessPolicy
from backend.config import Settings
from backend.services.music_cache import content_id
from backend.services.music_catalog import online_views, select
from backend.ai.gemini_router import AIEngine
from test_request_coordination import Backend


class FakePlayer:
    def __init__(self):
        self.source = None
        self.closed = False
        self.commands = []

    async def start(self, source, on_state):
        self.source = source
        self.on_state = on_state

    async def set_paused(self, paused):
        self.commands.append(paused)
        await self.on_state('paused' if paused else 'playing', None)
        return True

    async def close(self):
        self.closed = True


class MusicSelectionTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        patcher = patch('backend.services.media_service.MUSIC_DIR', self.directory.name)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.backend = Backend()
        self.backend.lan_ip = '192.0.2.10'
        self.backend.http_port = 18086
        self.backend._stream_cache = {}
        self.backend._media_sources = {}
        self.backend._music_player_factory = FakePlayer
        self.addAsyncCleanup(self.backend.stop_music)

    async def asyncTearDown(self):
        self.backend._cancel_current_request()
        await __import__('asyncio').sleep(0)

    def track(self, name, metadata=None):
        path = Path(self.directory.name, name)
        path.write_bytes(b'local-audio')
        if metadata:
            path.with_suffix('.info.json').write_text(json.dumps(metadata))
        return path

    async def test_near_titles_do_not_match_half_of_query(self):
        self.track('Nơi Này Có Em.m4a')
        self.track('Nơi Ấy Có Anh.m4a')
        exact = self.track('Nơi Này Có Anh.m4a')
        found = self.backend.find_local_music_track('Nơi này có anh')
        self.assertEqual(found['local_filename'], exact.name)
        self.assertEqual(found['title'], 'Nơi Này Có Anh')
        self.assertIsNone(self.backend.find_local_music_track('Nơi này'))
        unverified = self.backend.find_local_music_track('Nơi này có anh', 'Sơn Tùng')
        self.assertEqual(unverified['artist'], '')
        self.assertEqual(unverified['match_kind'], 'artist_unverified')

    async def test_artist_only_and_both_filename_orders_preserve_actual_metadata(self):
        self.track('Sơn Tùng M-TP - Lạc Trôi.m4a')
        self.track('Chạy Ngay Đi - Sơn Tùng M-TP.m4a')
        self.track('Lạc Trôi - Nghệ sĩ khác.m4a')
        first = self.backend.find_local_music_track('Lạc Trôi', 'Sơn Tùng')
        self.assertEqual(first['title'], 'Lạc Trôi')
        self.assertEqual(first['artist'], 'Sơn Tùng M-TP')
        only_artist = self.backend.find_local_music_track('', 'Sơn Tùng')
        self.assertEqual(only_artist['artist'], 'Sơn Tùng M-TP')
        self.assertIsNone(self.backend.find_local_music_track('Lạc Trôi'))

    async def test_spoken_mtp_variants_match_artist_metadata(self):
        self.track('Sơn Tùng M-TP - NƠI NÀY CÓ ANH.m4a')
        for artist in ('Sơn Tùng MTP', 'Sơn Tùng M-TP', 'Sơn Tùng M.T.P', 'son tung mtp'):
            with self.subTest(artist=artist):
                found = self.backend.find_local_music_track('Nơi này có anh', artist)
                self.assertIsNotNone(found)
                self.assertEqual(found['artist'], 'Sơn Tùng M-TP')
        self.assertIsNone(self.backend.find_local_music_track('Nơi này có anh', 'Sơn Tùng Cover Band'))

    async def test_official_youtube_title_matches_without_artist_field(self):
        for title in (
            'NƠI NÀY CÓ ANH | OFFICIAL MUSIC VIDEO | SƠN TÙNG M-TP',
            'SƠN TÙNG M-TP | NƠI NÀY CÓ ANH | OFFICIAL MV',
            '[OFFICIAL MV] SƠN TÙNG M-TP - NƠI NÀY CÓ ANH',
            'NƠI NÀY CÓ ANH｜SƠN TÙNG M-TP｜OFFICIAL AUDIO',
        ):
            with self.subTest(title=title):
                records = online_views({'id': 'official', 'title': title})
                chosen = select(records, 'Nơi này có anh', 'Sơn Tùng MTP')
                self.assertIsNotNone(chosen)
                self.assertEqual(chosen['title'], 'NƠI NÀY CÓ ANH')
                self.assertEqual(chosen['artist'], 'SƠN TÙNG M-TP')

    async def test_structured_artist_and_decorated_title_agree(self):
        records = online_views({'title': 'NƠI NÀY CÓ ANH | OFFICIAL MUSIC VIDEO | SƠN TÙNG M-TP',
                                'artist': 'Sơn Tùng M-TP'})
        chosen = select(records, 'Nơi này có anh', 'Sơn Tùng MTP')
        self.assertIsNotNone(chosen)
        self.assertEqual(chosen['artist'], 'Sơn Tùng M-TP')
        wrong = online_views({'title': 'NƠI NÀY CÓ ANH | SƠN TÙNG M-TP', 'artist': 'Người hát cover'})
        self.assertIsNone(select(wrong, 'Nơi này có anh', 'Sơn Tùng MTP'))

    async def test_extra_version_segments_are_not_discarded_as_official_noise(self):
        for version in ('Remix', 'Cover', 'Live', 'Karaoke', 'Acoustic'):
            with self.subTest(version=version):
                records = online_views({'title': 'NƠI NÀY CÓ ANH | SƠN TÙNG M-TP | ' + version})
                self.assertIsNone(select(records, 'Nơi này có anh', 'Sơn Tùng MTP'))

    async def test_exact_spoken_request_selects_local_song_through_router_and_dispatcher(self):
        self.track('Sơn Tùng M-TP - NƠI NÀY CÓ ANH.m4a')
        self.backend.ai = AIEngine.__new__(AIEngine)
        self.backend._extract_stream_info = Mock(side_effect=AssertionError('should use local music'))
        result = await self.backend.handle_user_prompt('mở bài hát Nơi này có anh của Sơn Tùng MTP')
        self.assertEqual(result['action'], 'PLAY_MEDIA')
        payload = next(item for item in self.backend.messages if item.get('action') == 'PLAY_MEDIA')
        self.assertEqual(payload['title'], 'NƠI NÀY CÓ ANH')
        self.assertEqual(payload['artist'], 'Sơn Tùng M-TP')
        self.assertEqual(self.backend._media_playback['state'], 'loading')
        self.backend._extract_stream_info.assert_not_called()

    async def test_sidecar_metadata_wins_over_query_and_opaque_filename(self):
        self.track('abcdefghijk.m4a', {'id': 'abcdefghijk', 'title': 'Tên Thật', 'artist': 'Nghệ sĩ Thật'})
        found = self.backend.find_local_music_track('tên thật', 'nghệ sĩ thật')
        self.assertEqual(found['title'], 'Tên Thật')
        self.assertEqual(found['artist'], 'Nghệ sĩ Thật')
        self.assertEqual(found['local_filename'], 'abcdefghijk.m4a')
        self.assertIsNone(self.backend.find_local_music_track('abcdefghijk'))

    async def test_remix_is_not_silently_selected_as_original(self):
        self.track('Lạc Trôi [Remix] - Sơn Tùng.m4a')
        self.assertIsNone(self.backend.find_local_music_track('Lạc Trôi', 'Sơn Tùng'))
        self.assertIsNotNone(self.backend.find_local_music_track('Lạc Trôi Remix', 'Sơn Tùng'))

    async def test_online_search_checks_title_and_artist_instead_of_first_result(self):
        wrong = {'id': 'wrong', 'url': 'https://cdn.invalid/wrong', 'title': 'Nơi Này Có Em', 'artist': 'Sơn Tùng'}
        right = {'id': 'right', 'url': 'https://cdn.invalid/right', 'title': 'Nơi Này Có Anh', 'artist': 'Sơn Tùng M-TP'}
        with patch('backend.services.media_service.HAS_YTDLP', True), patch('backend.services.media_service.yt_dlp.YoutubeDL') as downloader:
            downloader.return_value.__enter__.return_value.extract_info.side_effect = [{'entries': [wrong, right]}, right]
            info = self.backend._extract_stream_info('Nơi này có anh Sơn Tùng', title='Nơi này có anh', artist='Sơn Tùng')
        self.assertEqual(info['id'], 'right')
        self.assertEqual(info['title'], 'Nơi Này Có Anh')

    async def test_unique_shortened_title_is_accepted_but_shared_prefix_is_ambiguous(self):
        self.track('Sơn Tùng M-TP - Nơi Này Có Anh.m4a')
        found = self.backend.find_local_music_track('Nơi này', 'Sơn Tùng')
        self.assertIsNotNone(found)
        self.assertEqual(found['title'], 'Nơi Này Có Anh')
        self.assertEqual(found['match_kind'], 'partial')
        self.track('Sơn Tùng M-TP - Nơi Này Bình Yên.m4a')
        self.backend._music_catalog = None
        self.assertIsNone(self.backend.find_local_music_track('Nơi này', 'Sơn Tùng'))

    async def test_minor_typo_is_accepted_without_replacing_short_words(self):
        records = [{'title': 'Yesterday', 'artist': 'The Beatles'}, {'title': 'Nơi Ấy Có Anh', 'artist': 'Sơn Tùng'}]
        self.assertEqual(select(records, 'Yesterdya')['title'], 'Yesterday')
        self.assertIsNone(select(records, 'Nơi Này Có Anh', 'Sơn Tùng'))
        records.append({'title': 'Nơi Này Có Anh', 'artist': 'Sơn Tùng'})
        self.assertEqual(select(records, 'Nơi Này Có Ahn', 'Sơn Tùng')['title'], 'Nơi Này Có Anh')

    async def test_full_title_always_beats_partial_or_typo(self):
        records = [{'title': 'Perfect Symphony', 'artist': 'Ed Sheeran'},
                   {'title': 'Perfect', 'artist': 'Ed Sheeran'}, {'title': 'Perfectt', 'artist': 'Ed Sheeran'}]
        self.assertEqual(select(records, 'Perfect')['title'], 'Perfect')
        self.assertIsNone(select(records, 'Pe'))
        records = [{'title': 'Perfect', 'artist': '', 'metadata_source': 'filename'},
                   {'title': 'Perfectt', 'artist': 'Ed Sheeran', 'metadata_source': 'provider',
                    'channel_is_verified': True, 'view_count': 100000000}]
        self.assertEqual(select(records, 'Perfect')['title'], 'Perfect')

    async def test_artist_short_name_and_collaboration_are_supported(self):
        records = [{'title': 'Đố Em Biết Anh Đang Nghĩ Gì', 'artist': 'Đen Vâu & JustaTee'}]
        for artist in ('Đen', 'Đen Vâu', 'Justa Tee', 'ca sĩ Đen'):
            with self.subTest(artist=artist):
                self.assertIsNotNone(select(records, 'Đố em biết', artist))
        self.assertIsNone(select(records, 'Đố em biết', 'Sơn Tùng'))

    async def test_lyrics_and_subtitles_do_not_hide_the_song(self):
        records = online_views({'id': 'lyrics', 'title': 'Sơn Tùng MTP - Nơi Này Có Anh (Việt Nam Lyrics | Subtitles)'})
        self.assertIsNotNone(select(records, 'Nơi này có anh', 'Sơn Tùng'))

    async def test_language_words_alone_are_not_discarded_from_names(self):
        records = online_views({'id': 'song', 'title': 'VIỆT NAM | NAM'})
        chosen = select(records, 'Việt Nam', 'Nam')
        self.assertIsNotNone(chosen)
        self.assertEqual(chosen['title'], 'VIỆT NAM')

    async def test_explicit_remix_request_accepts_named_remix_but_original_does_not(self):
        records = online_views({'title': 'NƠI NÀY CÓ ANH | SƠN TÙNG M-TP | DJ Test Remix'})
        self.assertIsNone(select(records, 'Nơi này có anh', 'Sơn Tùng'))
        remix = select(records, 'Nơi này có anh remix', 'Sơn Tùng')
        self.assertIsNotNone(remix)
        self.assertIn('Remix', remix['title'])

    async def test_raw_video_version_is_checked_even_when_track_metadata_is_plain(self):
        records = online_views({'title': 'Nơi này có anh [Cover]', 'track': 'Nơi này có anh', 'artist': 'Sơn Tùng'})
        self.assertIsNone(select(records, 'Nơi này có anh', 'Sơn Tùng'))

    async def test_provider_artist_list_and_official_channel_metadata(self):
        samples = [
            {'title': 'Bài Hát', 'artists': ['Đen Vâu', 'JustaTee']},
            {'title': 'Bài Hát', 'channel': 'Đen Vâu Official', 'channel_is_verified': True},
            {'title': 'Bài Hát', 'channel': 'Đen Vâu - Topic'},
        ]
        for info in samples:
            with self.subTest(info=info):
                self.assertIsNotNone(select(online_views(info), 'Bài Hát', 'Đen'))
        self.assertIsNone(select(online_views({'title': 'Bài Hát', 'channel': 'Đen Vâu Official'}), 'Bài Hát', 'Đen'))

    async def test_bray_request_is_recognized_without_artist_alias_hacks(self):
        from backend.ai.intent_policy import fast_intent
        for name in ('bray', 'B Ray', 'B-Ray'):
            with self.subTest(name=name):
                intent = fast_intent('mở nhạc của ' + name)
                self.assertEqual(intent['action'], 'PLAY_MEDIA')
                self.assertEqual(intent['title'], '')
                self.assertEqual(intent['artist'], name)
                records = online_views({'title': 'B Ray - Một Bài Hát | OFFICIAL AUDIO'})
                self.assertIsNotNone(select(records, '', name))

    async def test_verified_record_label_does_not_override_artist_in_title(self):
        for title in ('[FYILY] 1.BẢN NHẠC BUỒN | B RAY | OFFICIAL VIDEO',
                      '[Official Audio] Vầng Thái Dương - Young H X B Ray',
                      'Ba Da Bum - B Ray | Audio Lyric Oficial'):
            with self.subTest(title=title):
                records = online_views({'id': 'song', 'title': title,
                                       'channel': 'EvB Records', 'channel_is_verified': True})
                chosen = select(records, '', 'bray')
                self.assertIsNotNone(chosen)
                self.assertNotEqual(chosen['artist'], 'EvB Records')
                self.assertIn('ray', chosen['artist'].lower())

    async def test_explicit_artist_metadata_still_overrides_title_and_publisher(self):
        info = {'title': 'B Ray - Một Bài Hát', 'artist': 'Người hát khác',
                'channel': 'EvB Records', 'channel_is_verified': True}
        self.assertIsNone(select(online_views(info), '', 'bray'))

    async def test_online_bray_request_survives_flat_search_and_source_resolution(self):
        self.backend.ai = AIEngine.__new__(AIEngine)
        info = {'id': 'bray-song', 'title': 'B Ray - Một Bài Hát | OFFICIAL AUDIO',
                'channel': 'EvB Records', 'channel_is_verified': True}
        with patch('backend.services.media_service.yt_dlp.YoutubeDL') as factory:
            factory.return_value.__enter__.return_value.extract_info.side_effect = [
                {'entries': [{**info, 'url': 'https://www.youtube.com/watch?v=bray-song'}]},
                {**info, 'url': 'https://cdn.invalid/audio'},
            ]
            result = await self.backend.handle_user_prompt('mở nhạc của bray')
        self.assertEqual(result['action'], 'PLAY_MEDIA')
        playback = next(item for item in self.backend.messages if item.get('action') == 'PLAY_MEDIA')
        self.assertEqual(playback['artist'], 'B Ray')
        self.assertEqual(self.backend._music_track['source_id'], 'bray-song')
        self.assertEqual(self.backend._media_playback['state'], 'loading')

    async def test_cache_retains_version_when_provider_track_name_omits_it(self):
        import hashlib
        from backend.services.music_cache import MusicCache
        cache = MusicCache(self.directory.name)
        info = {'id': 'remix', 'title': 'Nơi Này Có Anh [DJ Test Remix]', 'track': 'Nơi Này Có Anh',
                'source_title': 'Sơn Tùng | Nơi Này Có Anh | DJ Test Remix', 'artist': 'Sơn Tùng', 'ext': 'm4a'}
        output, temporary = cache.temporary(content_id(info))
        body = b'fake-audio-for-metadata-test'
        output.write(body); output.close()
        with patch('backend.services.music_cache.validate_audio_file', return_value=True):
            cache.commit(temporary, info, len(body), hashlib.sha256(body).hexdigest(), 'audio/mp4')
        self.assertIsNone(self.backend.find_local_music_track('Nơi này có anh', 'Sơn Tùng'))
        found = self.backend.find_local_music_track('Nơi này có anh remix', 'Sơn Tùng')
        self.assertIsNotNone(found)
        self.assertIn('Remix', found['title'])

    async def test_local_unknown_artist_is_played_with_explicit_notice(self):
        self.track('NƠI NÀY CÓ ANH.m4a')
        self.backend._extract_stream_info = Mock(side_effect=AssertionError('local title exists'))
        await self.backend.play_media('Nơi này có anh', 'Sơn Tùng MTP')
        payload = next(item for item in self.backend.messages if item.get('action') == 'PLAY_MEDIA')
        self.assertEqual(payload['artist'], '')
        self.assertIn('chưa xác nhận', payload['response_text'])
        self.backend._extract_stream_info.assert_not_called()

    async def test_known_wrong_artist_is_not_replaced_with_requested_artist(self):
        self.track('Nơi Này Có Anh - Người Khác.m4a')
        self.assertIsNone(self.backend.find_local_music_track('Nơi này có anh', 'Sơn Tùng'))

    async def test_online_search_ranks_metadata_then_resolves_only_the_selected_video(self):
        entries = [{'id': 'near', 'title': 'Nơi Ấy Có Em | Sơn Tùng', 'url': 'https://www.youtube.com/watch?v=near'},
                   {'id': 'right', 'title': 'NƠI NÀY CÓ ANH | SƠN TÙNG M-TP | OFFICIAL MUSIC VIDEO',
                    'url': 'https://www.youtube.com/watch?v=right'}]
        resolved = {'id': 'right', 'title': entries[1]['title'], 'url': 'https://cdn.invalid/audio'}
        with patch('backend.services.media_service.yt_dlp.YoutubeDL') as factory:
            extract = factory.return_value.__enter__.return_value.extract_info
            extract.side_effect = [{'entries': entries}, resolved]
            info = self.backend._extract_stream_info('Nơi này Sơn Tùng', title='Nơi này', artist='Sơn Tùng')
        self.assertIsNotNone(info)
        self.assertEqual(info['id'], 'right')
        self.assertEqual(extract.call_count, 2)
        self.assertEqual(extract.call_args_list[0].args[0], 'ytsearch10:Nơi này Sơn Tùng')
        self.assertEqual(extract.call_args_list[1].args[0], 'https://www.youtube.com/watch?v=right')

    async def test_online_exact_title_follows_result_order_unless_artist_is_requested(self):
        entries = [
            {'id': 'cover', 'title': 'Ngày Em Bước Đến (Cover)', 'artist': 'Ca sĩ khác'},
            {'id': 'partial', 'title': 'Ngày Em Bước Đến Bên Anh', 'artist': 'Ca sĩ khác'},
            {'id': 'xin', 'title': 'XIN - Ngày Em Bước Đến (Official Lyric Video)'},
            {'id': 'minh', 'title': 'Ngày Em Bước Đến', 'artist': 'Minh Khôi', 'channel_is_verified': True},
        ]
        for entry in entries:
            entry['url'] = 'https://www.youtube.com/watch?v=' + entry['id']
        title = 'Ngày em bước đến'
        for artist, expected in (('', entries[2]), ('Minh Khôi', entries[3])):
            with self.subTest(artist=artist), patch('backend.services.media_service.yt_dlp.YoutubeDL') as factory:
                extract = factory.return_value.__enter__.return_value.extract_info
                extract.side_effect = [{'entries': entries}, {**expected, 'url': 'https://cdn.invalid/audio'}]
                info = self.backend._extract_stream_info(f'{title} {artist}'.strip(), title=title, artist=artist)
                self.assertIsNotNone(info)
                self.assertEqual(info['id'], expected['id'])
                self.assertEqual(info['match_kind'], 'exact')
                extract.assert_called_with(expected['url'], download=False)

    async def test_resolution_cannot_change_selected_video_identity(self):
        flat = {'id': 'right', 'title': 'Nơi Này Có Anh', 'artist': 'Sơn Tùng', 'url': 'https://www.youtube.com/watch?v=right'}
        wrong = {'id': 'different', 'title': flat['title'], 'artist': flat['artist'], 'url': 'https://cdn.invalid/other'}
        with patch('backend.services.media_service.yt_dlp.YoutubeDL') as factory:
            factory.return_value.__enter__.return_value.extract_info.side_effect = [{'entries': [flat]}, wrong]
            self.assertIsNone(self.backend._extract_stream_info('Nơi này có anh Sơn Tùng', title='Nơi này có anh', artist='Sơn Tùng'))

    async def test_no_match_has_explicit_error_and_never_plays_random_substitute(self):
        self.backend._extract_stream_info = Mock(return_value=None)
        self.backend.get_random_music_track = Mock()
        await self.backend.play_media('Bài không tồn tại', 'Nghệ sĩ')
        payload = next(message for message in self.backend.messages if message.get('action') == 'PLAY_MEDIA')
        self.assertEqual(payload['state'], 'error')
        self.assertNotIn('audio_url', payload)
        self.backend.get_random_music_track.assert_not_called()

    async def test_selected_online_identity_reaches_player_via_signed_local_proxy(self):
        info = {'id': 'right', 'extractor_key': 'test', 'title': 'Tên Thật', 'artist': 'Nghệ sĩ',
                'url': 'https://cdn.invalid/signed-secret', 'ext': 'm4a'}
        self.backend.access = AccessPolicy(Settings('127.0.0.1', '0.0.0.0', '', ()))
        self.backend._extract_stream_info = Mock(return_value=info)
        await self.backend.play_media('Tên Thật', 'Nghệ sĩ')
        payload = self.backend.messages[-1]
        self.assertEqual(payload['title'], 'Tên Thật')
        self.assertNotIn('audio_url', payload)
        proxy = urlsplit(self.backend._music_player.source)
        self.assertEqual((proxy.hostname, proxy.port, proxy.path), ('127.0.0.1', 18086, '/stream_music'))
        query = {key: values[0] for key, values in parse_qs(proxy.query).items()}
        self.assertEqual(query['id'], content_id(info))
        self.assertTrue(self.backend.access.verify('media', query['id'], query))
        self.assertEqual(self.backend._media_playback['state'], 'loading')
        self.backend.tts.speak.assert_not_called()

    async def test_new_selection_closes_old_player_and_ignores_its_events(self):
        first_track = self.track('Bài Một.m4a')
        self.track('Bài Hai.m4a')
        await self.backend.play_media('Bài Một')
        first = self.backend._music_player
        self.assertEqual(first.source, str(first_track))
        await self.backend.play_media('Bài Hai')
        second = self.backend._music_player
        self.assertTrue(first.closed)
        await first.on_state('error', 'playback_failed')
        self.assertEqual(self.backend._media_playback['state'], 'loading')
        await second.on_state('playing', None)
        self.assertEqual(self.backend.messages[-1]['action'], 'MEDIA_STATE')
        self.assertEqual(self.backend._media_playback['state'], 'playing')

    async def test_next_artist_track_excludes_current_file(self):
        self.track('Sơn Tùng - Bài Một.m4a')
        self.track('Sơn Tùng - Bài Hai.m4a')
        await self.backend.play_media('', 'Sơn Tùng')
        first = self.backend._music_player.source
        await self.backend.play_media('', 'Sơn Tùng')
        self.assertNotEqual(first, self.backend._music_player.source)

    async def test_playback_survives_frontend_disconnect_and_is_in_snapshot(self):
        self.track('Bài Một.m4a')
        await self.backend.play_media('Bài Một')
        player = self.backend._music_player
        await player.on_state('playing', None)
        self.backend.clients = set()

        class Client:
            remote_address = ('127.0.0.1', 123)
            send = AsyncMock()

            async def __anext__(self):
                raise StopAsyncIteration

            def __aiter__(self):
                return self

        await self.backend._handle_connection(Client())
        self.assertFalse(player.closed)
        self.assertEqual(self.backend.snapshot()['media']['state'], 'playing')

    async def test_voice_pause_and_optional_resume_are_owned_by_backend(self):
        self.backend.ai = AIEngine.__new__(AIEngine)
        self.track('Bài Một.m4a')
        await self.backend.play_media('Bài Một')
        player = self.backend._music_player
        await player.on_state('playing', None)
        with patch.dict('os.environ', {'MUSIC_AUTO_RESUME_AFTER_VOICE': 'false'}):
            await self.backend.ai_think()
            await self.backend.ai_idle()
            self.assertEqual(player.commands, [True])
        with patch.dict('os.environ', {'MUSIC_AUTO_RESUME_AFTER_VOICE': 'true'}):
            await self.backend.ai_idle()
            self.assertEqual(player.commands, [True, False])
            await self.backend.handle_user_prompt('tạm dừng nhạc đi')
            self.assertEqual(self.backend._media_playback['state'], 'paused')
            self.assertEqual(self.backend.messages[-1]['response_text'], 'Đã tạm dừng nhạc.')
            await self.backend.ai_think()
            await self.backend.ai_idle()
            self.assertEqual(player.commands, [True, False, True])
            await self.backend.handle_user_prompt('phát tiếp nhạc')
            self.assertEqual(self.backend._media_playback['state'], 'playing')
            await self.backend.handle_user_prompt('dừng nhạc')
            self.assertEqual(self.backend._media_playback['state'], 'stopped')
            self.assertTrue(player.closed)
            result = await self.backend.handle_user_prompt('đừng phát nhạc')
            self.assertEqual(result['action'], 'NONE')
            self.assertEqual(self.backend._media_playback['state'], 'stopped')
            await self.backend.play_media('Bài Một')
            player = self.backend._music_player
            await self.backend.set_sleep()
            self.assertTrue(player.closed)
            self.assertEqual(self.backend._media_playback['state'], 'stopped')

    async def test_missing_player_reports_error(self):
        self.track('Bài Một.m4a')
        player = FakePlayer()
        player.start = AsyncMock(side_effect=FileNotFoundError)
        self.backend._music_player_factory = lambda: player
        await self.backend.play_media('Bài Một')
        self.assertEqual(self.backend._media_playback['state'], 'error')
        self.assertEqual(self.backend._media_playback['reason'], 'player_unavailable')
