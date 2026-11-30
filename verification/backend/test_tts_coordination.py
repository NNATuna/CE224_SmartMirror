"""Deterministic playback races, using fake synthesis/player and no audio devices."""

from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import Mock, patch

from backend.voice.tts_service import TTSService


class TTSCoordinationTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        with patch.object(TTSService, '_find_audio_player', return_value=['fake-player']):
            self.tts = TTSService(directory.name)
        self.tts.is_enabled = True
        self.addCleanup(self.tts.shutdown)
        self.tts.mic = Mock()
        self.played = []
        self.release = threading.Event()
        self.addCleanup(self.release.set)
        self.tts._generate_audio = Mock(return_value=b'audio')

        def player(command, **kwargs):
            def communicate(audio, timeout):
                self.played.append(audio)
            return Mock(communicate=communicate, returncode=0, poll=Mock(return_value=0), stdin=None)

        patcher = patch('backend.voice.tts_service.subprocess.Popen', side_effect=player)
        patcher.start()
        self.addCleanup(patcher.stop)

    def wait(self, event):
        self.assertTrue(event.wait(2), 'worker did not reach expected checkpoint')

    def test_dynamic_audio_uses_only_memory_and_fixed_prompts_reuse_cache(self):
        tts = self.tts
        del tts._generate_audio
        prompt = 'Mình chưa chọn được bản phù hợp.'
        audio = b'ID3' + b'X' * 2000
        provider = Mock(stream=Mock(side_effect=lambda: iter((audio[:1000], audio[1000:]))))
        with patch('backend.voice.tts_service.gTTS', return_value=provider) as synthesize:
            for text in ('Nội dung AI mới.', 'Nội dung AI mới.'):
                speech = tts.speak(text)
                self.wait(speech.done)
            self.assertEqual(synthesize.call_count, 2)
            self.assertEqual(list(Path(tts.cache_dir).iterdir()), [])

            for _ in range(2):
                speech = tts.speak(prompt)
                self.wait(speech.done)
            self.assertEqual(synthesize.call_count, 3)
            self.assertEqual(list(Path(tts.cache_dir).glob('*.mp3')), [Path(tts._cache_path(prompt))])
            self.assertEqual(self.played, [audio] * 4)

    def test_first_sentence_plays_while_second_is_still_being_synthesized(self):
        waiting = threading.Event()
        playing = threading.Event()

        def generate(text):
            if text == 'Câu thứ hai.':
                waiting.set()
                self.wait(self.release)
            return text.encode()

        def on_event(event):
            if event == 'player_started':
                playing.set()

        self.tts._generate_audio = generate
        speech = self.tts.speak('Câu thứ nhất. Câu thứ hai.', on_event=on_event)
        self.wait(waiting)
        self.wait(playing)
        self.assertFalse(speech.done.is_set())
        self.release.set()
        self.wait(speech.done)
        self.assertEqual(self.played, ['Câu thứ nhất.'.encode(), 'Câu thứ hai.'.encode()])

    def test_out_of_order_synthesis_keeps_order_and_waits_for_last_sentence(self):
        fast_done = threading.Event()
        slow_started = threading.Event()
        def generate(text):
            if text == 'A':
                slow_started.set()
                self.wait(self.release)
            if text == 'B':
                fast_done.set()
            return text.encode()

        self.tts._generate_audio = generate
        finish = Mock()
        statuses = []
        speech = self.tts.start_streaming_speech(on_finish=finish, on_event=statuses.append)
        for text in ('A', 'B', 'C'):
            self.tts.feed_sentence(text, session=speech)
        self.tts.finish_streaming(session=speech)
        self.wait(slow_started)
        self.wait(fast_done)
        self.assertEqual(self.played, [])
        self.assertFalse(speech.done.is_set())
        finish.assert_not_called()
        self.release.set()
        self.wait(speech.done)
        # done is set before callbacks, acquire ownership lock to observe cleanup.
        with self.tts._lock:
            self.assertEqual(self.played, [b'A', b'B', b'C'])
            self.assertEqual(statuses, ['started', 'player_started', 'finished'])
            finish.assert_called_once()
            self.assertFalse(self.tts.is_speaking)

    def test_failed_synthesis_does_not_drop_following_sentence(self):
        self.tts._generate_audio = Mock(side_effect=lambda text: None if text == 'Câu thứ nhất.' else b'audio')
        events = []
        speech = self.tts.speak('Câu thứ nhất. Câu thứ hai.', on_event=events.append)
        self.wait(speech.done)
        with self.tts._lock:
            self.assertEqual(self.played, [b'audio'])
            self.assertIn('player_started', events)
            self.assertEqual(events[-1], 'error')

    def test_synthesis_exception_releases_ordered_slot(self):
        self.tts._generate_audio = Mock(side_effect=RuntimeError('synthesis'))
        events = []
        speech = self.tts.speak('Không tạo được audio.', on_event=events.append)
        self.wait(speech.done)
        with self.tts._lock:
            self.assertEqual(events, ['started', 'error'])

    def test_player_failure_reports_terminal_error(self):
        events = []
        with patch('backend.voice.tts_service.subprocess.Popen', side_effect=OSError('player')):
            speech = self.tts.speak('Xin chào.', on_event=events.append)
            self.wait(speech.done)
        with self.tts._lock:
            self.assertEqual(events[-1], 'error')

    def test_disabled_and_missing_player_complete_once(self):
        for enabled, player in ((False, ['fake']), (True, None)):
            with self.subTest(enabled=enabled):
                self.tts.is_enabled = enabled
                self.tts.player_cmd = player
                callback = Mock()
                events = []
                speech = self.tts.speak('Chào.', on_finish=callback, on_event=events.append)
                self.assertTrue(speech.done.is_set())
                self.assertEqual(events, ['started', 'skipped'])
                callback.assert_called_once()

    def test_empty_stream_finishes_without_waiting_for_an_audio_timeout(self):
        callback = Mock()
        speech = self.tts.start_streaming_speech(on_finish=callback)
        self.tts.finish_streaming(session=speech)
        self.wait(speech.done)
        with self.tts._lock:
            callback.assert_called_once()
            self.assertEqual(self.played, [])

    def test_late_old_synthesis_and_cleanup_cannot_touch_new_session(self):
        old_started = threading.Event()
        old_returned = threading.Event()
        new_started = threading.Event()
        new_release = threading.Event()
        self.addCleanup(new_release.set)

        def generate(text):
            if text == 'old':
                old_started.set()
                self.wait(self.release)
                old_returned.set()
            else:
                new_started.set()
                self.wait(new_release)
            return b'audio'

        self.tts._generate_audio = generate
        old_finish = Mock()
        old = self.tts.start_streaming_speech(on_finish=old_finish)
        self.tts.feed_sentence('old', session=old)
        self.wait(old_started)
        self.tts.stop()
        new = self.tts.start_streaming_speech()
        self.tts.feed_sentence('new', session=new)
        self.tts.finish_streaming(session=new)
        self.wait(new_started)
        self.tts.mic.reset_mock()
        self.release.set()
        self.wait(old_returned)
        # Explicit stale cleanup/feed/finish must never target the current session.
        self.tts.stop(session=old)
        self.assertFalse(self.tts.feed_sentence('late', session=old))
        self.tts.finish_streaming(session=old)
        with self.tts._lock:
            self.assertIs(self.tts._session, new)
            self.assertTrue(self.tts.is_speaking)
            self.tts.mic.resume_after_tts.assert_not_called()
            old_finish.assert_not_called()
        new_release.set()
        self.wait(new.done)
        self.assertEqual(self.played, [b'audio'])

    def test_pending_work_is_bounded_and_stop_unblocks_feeder(self):
        started = threading.Event()
        attempted_ninth = threading.Event()
        feeder_done = threading.Event()
        calls = 0
        lock = threading.Lock()

        def generate(text):
            nonlocal calls
            with lock:
                calls += 1
                if calls == 2:
                    started.set()
            self.wait(self.release)
            return b'audio'

        self.tts._generate_audio = generate
        speech = self.tts.start_streaming_speech()

        def feed():
            for index in range(20):
                if index == 8:
                    attempted_ninth.set()
                if not self.tts.feed_sentence(str(index), session=speech):
                    break
            feeder_done.set()

        threading.Thread(target=feed, daemon=True).start()
        self.wait(started)
        self.wait(attempted_ninth)
        self.assertFalse(feeder_done.is_set())
        self.assertEqual(speech.submitted, 8)
        self.assertEqual(calls, 2)
        self.tts.stop()
        self.wait(feeder_done)

    def test_stop_terminates_only_owned_player(self):
        playing = threading.Event()
        exited = threading.Event()
        process = Mock()
        process.poll.return_value = None
        process.communicate.side_effect = lambda audio, timeout: exited.wait(2)
        process.wait.side_effect = lambda timeout=None: exited.wait(2)
        process.returncode = -15
        process.terminate.side_effect = exited.set

        def start(*args, **kwargs):
            playing.set()
            return process

        with patch('backend.voice.tts_service.subprocess.Popen', side_effect=start):
            speech = self.tts.speak('Đang phát.')
            self.wait(playing)
            self.tts.stop(session=speech)
        self.assertTrue(speech.stopped.is_set())
        self.assertTrue(speech.done.is_set())
        process.terminate.assert_called_once()
