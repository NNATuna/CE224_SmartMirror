"""Palm decoding, continuous holds, lifecycle races and wire validation; no camera."""
import asyncio
import base64
import hashlib
import io
import json
from dataclasses import replace
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

import numpy as np
from PIL import Image

# Support both unittest discovery and the direct command used on the mirror.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from backend.services.palm_detector import DEFAULT_MODEL, GestureSettings, PalmHold
from backend.services.palm_tracking import PalmTracker
from backend.services.mediapipe_gesture import MediaPipePalmDetector, extended_fingers
from backend.services.photo_service import PhotoServiceMixin
from backend.services.photo_session import PhotoSession
from backend.transport.protocol import ProtocolError, validate_command
from backend.transport.websocket_server import WebSocketServerMixin
from backend.transport.access import AccessPolicy
from backend.config import Settings
from verification.tools.inspect_photo_gesture import prepare_frame


def palm(x=.5, y=.5):
    return {'label': 'palm', 'confidence': .95, 'box': [x-.05, y-.05, x+.05, y+.05]}


def frame_data(size=(128, 128)):
    output = io.BytesIO()
    Image.new('RGB', size, (64, 128, 192)).save(output, 'JPEG')
    return 'data:image/jpeg;base64,' + base64.b64encode(output.getvalue()).decode()


class HoldTests(unittest.TestCase):
    def setUp(self):
        self.settings = GestureSettings()
        self.hold = PalmHold()

    def update(self, detection, at, view='landscape', allow_capture=True):
        return self.hold.update(detection, at, self.settings, view, allow_capture)

    def test_requires_full_three_seconds_of_samples(self):
        for index in range(12):
            region, progress, confirmed = self.update(palm(), index * .25)
            self.assertEqual(region, 'capture')
            self.assertFalse(confirmed)
        self.assertEqual(self.update(palm(), 3), ('capture', 1, True))

    def test_every_edge_and_center_use_box_center(self):
        for x, y in ((.1,.5),(.9,.5),(.5,.1),(.5,.9),(.1,.1)):
            self.assertEqual(self.settings.region(palm(x,y)['box']), 'cancel')
        self.assertEqual(self.settings.region([.1,.1,.9,.9]), 'capture')
        self.assertIsNone(self.settings.region(palm(.22,.5)['box']))

    def test_loss_region_neutral_gap_view_and_missing_frames_reset(self):
        resets = [(None, 'landscape', .5), (palm(.1,.5), 'landscape', .5),
                  (palm(.22,.5), 'landscape', .5), (palm(), 'portrait', .5),
                  (palm(), 'landscape', 1.5)]
        for detection, view, at in resets:
            with self.subTest(detection=detection, view=view, at=at):
                self.hold.reset()
                self.update(palm(), 0)
                self.update(palm(), .25)
                self.assertEqual(self.update(detection, at, view)[1], 0)

    def test_cancel_during_countdown_but_center_cannot_retrigger(self):
        self.assertEqual(self.update(palm(), 0, allow_capture=False), (None, 0, False))
        for index in range(13):
            result = self.update(palm(.1,.5), index * .25, allow_capture=False)
        self.assertEqual(result, ('cancel', 1, True))

    def test_configuration_rejects_overlap_nan_and_invalid_timing(self):
        for env in ({'PHOTO_GESTURE_CENTER_WIDTH': '.8'}, {'PHOTO_GESTURE_CONFIDENCE': 'nan'},
                    {'PHOTO_GESTURE_HOLD_SECONDS': '0'}, {'PHOTO_GESTURE_INTERVAL_MS': '10'},
                    {'PHOTO_GESTURE_MAX_GAP': '.1'}, {'PHOTO_GESTURE_ENABLED': 'maybe'},
                    {'PHOTO_GESTURE_MAX_BOX_AREA': '0.001'}, {'PHOTO_GESTURE_STABLE_FRAMES': '0'},
                    {'PHOTO_GESTURE_MAX_SCALE_CHANGE': '1'}, {'PHOTO_GESTURE_SMOOTHING': 'nan'}):
            with patch.dict('os.environ', env), self.assertRaises(ValueError):
                GestureSettings.from_env()


class MediaPipeAdapterTests(unittest.TestCase):
    def setUp(self):
        self.detector = MediaPipePalmDetector(GestureSettings())

    def hand(self, label='Open_Palm', score=.95, box=(.3, .2, .6, .6)):
        x1, y1, x2, y2 = box
        points = [SimpleNamespace(x=x1 + (x2-x1)*i/20, y=y1 + (y2-y1)*i/20, z=0.) for i in range(21)]
        return points, [SimpleNamespace(category_name=label, score=score)]

    def result(self, *hands):
        return SimpleNamespace(hand_landmarks=[hand[0] for hand in hands],
                               gestures=[hand[1] for hand in hands], handedness=[])

    def test_default_factory_and_frontend_sampling_select_mediapipe(self):
        from backend.services.palm_detector import create_palm_detector
        settings = GestureSettings()
        self.assertIsInstance(create_palm_detector(settings), MediaPipePalmDetector)
        self.assertEqual(settings.public()['frame_size'], 640)
        self.assertEqual(settings.model_path, str(DEFAULT_MODEL))
        self.assertEqual(settings.confidence, .6)

    def test_open_palm_box_covers_all_21_landmarks(self):
        result = self.detector.evaluate(self.result(self.hand()))
        self.assertEqual(result['reason'], 'accepted')
        self.assertEqual(result['detection']['label'], 'palm')
        self.assertEqual(len(result['detection']['landmarks']), 21)
        np.testing.assert_allclose(result['detection']['box'], [.3, .2, .6, .6])

    def test_relaxed_confidence_accepts_point_six_five_but_rejects_below_point_six(self):
        accepted = self.detector.evaluate(self.result(self.hand(score=.65)))
        rejected = self.detector.evaluate(self.result(self.hand(score=.59)))
        self.assertIsNotNone(accepted['detection'])
        self.assertIsNone(rejected['detection'])
        self.assertEqual(rejected['reason'], 'low_confidence')

    def test_other_gestures_are_visible_but_never_control_photos(self):
        for label in ('Closed_Fist', 'Victory', 'Thumb_Up', 'None'):
            result = self.detector.evaluate(self.result(self.hand(label)))
            self.assertIsNone(result['detection'])
            self.assertEqual(result['hands'][0]['label'], label)
            self.assertEqual(result['reason'], 'not_palm')

    def test_two_hands_choose_valid_open_palm_without_hiding_other_hand(self):
        result = self.detector.evaluate(self.result(self.hand('Closed_Fist', .99), self.hand('Open_Palm', .9)))
        self.assertEqual(result['detection']['confidence'], .9)
        self.assertEqual(len(result['hands']), 2)

    def test_low_confidence_and_invalid_boxes_cannot_confirm(self):
        for hand, reason in ((self.hand(score=.4), 'low_confidence'),
                             (self.hand(box=(.1,.1,.9,.9)), 'box_too_large'),
                             (self.hand(box=(-.2,.2,.1,.5)), 'box_outside_image')):
            result = self.detector.evaluate(self.result(hand))
            self.assertIsNone(result['detection'])
            self.assertEqual(result['reason'], reason)

    def test_missing_malformed_or_nonfinite_landmarks_clear_detection(self):
        hand = self.hand()
        hand[0][0].x = float('nan')
        self.assertEqual(self.detector.evaluate(self.result(hand))['reason'], 'no_hand')
        hand = self.hand()
        hand[0].pop()
        self.assertEqual(self.detector.evaluate(self.result(hand))['hands'], [])
        self.assertIsNone(self.detector.evaluate(self.result())['detection'])

    def test_frame_limits_reject_before_native_model_is_loaded(self):
        with self.assertRaises(ValueError):
            self.detector.detect(frame_data((641,128)))
        with self.assertRaises(ValueError):
            self.detector.detect(frame_data((20,128)))
        self.assertIsNone(self.detector._recognizer)
        self.detector._lock.acquire()
        try:
            with self.assertRaises(RuntimeError): self.detector.detect(frame_data())
        finally:
            self.detector._lock.release()

    def test_close_releases_native_recognizer_and_is_idempotent(self):
        native = self.detector._recognizer = Mock()
        self.detector.close()
        self.detector.close()
        native.close.assert_called_once()

    def test_finger_extension_is_invariant_to_rotation_scale_and_translation(self):
        points = np.zeros((21,3))
        points[1:5] = [[-1,1,0], [-2,2,0], [-3,3,0], [-4,4,0]]
        for index, start in enumerate((5,9,13,17), 1):
            points[start:start+4] = [[index,y,0] for y in (2,3,4,5)]
        self.assertTrue(all(extended_fingers(points)))
        for angle in (0, .7, 1.5, 3.14):
            c, s = np.cos(angle), np.sin(angle)
            rotation = np.array([[c,-s,0], [s,c,0], [0,0,1]])
            self.assertTrue(all(extended_fingers(points @ rotation * 3 + [8,9,2])))
        points[8] = points[6]  # Fold the index fingertip back toward its PIP.
        self.assertFalse(extended_fingers(points)[1])
        self.assertFalse(any(extended_fingers(np.zeros((21,3)))))


class MediaPipeONNXTests(unittest.TestCase):
    def test_real_bundled_models_checksums_and_blank_input(self):
        try:
            import cv2
            import onnxruntime
        except ImportError:
            self.skipTest('Install requirements-gesture.txt for real MediaPipe ONNX tests')
        settings = GestureSettings()
        for filename, digest in (
            ('palm_detection_mediapipe_2023feb.onnx', '78ff51c38496b7fc8b8ebdb6cc8c1abb02fa6c38427c6848254cdaba57fcce7c'),
            ('handpose_estimation_mediapipe_2023feb.onnx', 'db0898ae717b76b075d9bf563af315b29562e11f8df5027a1ef07b02bef6d81c')):
            self.assertEqual(hashlib.sha256(Path(settings.model_path).with_name(filename).read_bytes()).hexdigest(), digest)
        detector = MediaPipePalmDetector(settings)
        try:
            result = detector.detect(frame_data((640,360)), diagnostics=True)
            self.assertIsNone(result['detection'])
            self.assertEqual(result['hands'], [])
            for model in (detector._recognizer.palm.model, detector._recognizer.pose.model):
                self.assertEqual(model.session.get_providers(), ['CPUExecutionProvider'])
            anchors = detector._recognizer.palm.anchors
            self.assertEqual(anchors.shape, (2016,2))
            np.testing.assert_allclose(anchors[0], [.5/24,.5/24])
            np.testing.assert_allclose(anchors[-1], [11.5/12,11.5/12])
        finally:
            detector.close()


class TrackingTests(unittest.TestCase):
    def setUp(self):
        self.settings = GestureSettings()
        self.tracker = PalmTracker()

    def update(self, detection, at, view='landscape'):
        return self.tracker.update(detection, at, self.settings, view)

    def acquire(self):
        self.assertIsNone(self.update(palm(), 0))
        self.assertIsNone(self.update(palm(), .2))
        return self.update(palm(), .4)

    def test_requires_three_consistent_boxes_before_confirmation(self):
        self.assertIsNotNone(self.acquire())
        self.assertEqual(self.tracker.reason, 'stable')

    def test_single_large_box_disappears_instead_of_poisoning_smoothed_box(self):
        self.acquire()
        large = dict(palm(), box=[.05,.05,.95,.95])
        self.assertIsNone(self.update(large, .6))
        self.assertIsNone(self.update(palm(), .8))
        self.assertIsNone(self.update(palm(), 1.0))
        result = self.update(palm(), 1.2)
        np.testing.assert_allclose(result['box'], [.45,.45,.55,.55])

    def test_sudden_scale_or_location_jump_requires_reacquisition(self):
        for detection in (dict(palm(), box=[.41,.41,.59,.59]), palm(.85,.5)):
            self.tracker.reset()
            self.acquire()
            self.assertIsNone(self.update(detection, .6))
            self.assertIsNone(self.update(detection, .8))
            self.assertIsNotNone(self.update(detection, 1.0))

    def test_size_jitter_is_smoothed_but_control_box_keeps_current_position(self):
        self.acquire()
        current = dict(palm(), box=[.448,.449,.558,.551])
        result = self.update(current, .6)
        width = result['box'][2]-result['box'][0]
        self.assertGreater(width, .1)
        self.assertLess(width, .11)
        self.assertEqual(result['raw_box'], current['box'])
        self.assertAlmostEqual((result['box'][0]+result['box'][2])/2, .503)

    def test_missing_palm_gap_view_and_nonfinite_input_reset_track(self):
        for detection, at, view in ((None,.6,'landscape'), (palm(),2,'landscape'),
                                    (palm(),.6,'portrait'), (dict(palm(), confidence=float('nan')),.6,'landscape')):
            self.tracker.reset()
            self.acquire()
            self.assertIsNone(self.update(detection,at,view))

    def test_raw_region_change_resets_hold_even_when_display_size_is_smoothed(self):
        hold = PalmHold()
        for index in range(15):
            detection = self.update(palm(.745,.5), index*.2)
            control = dict(detection, box=detection['raw_box']) if detection else None
            hold.update(control,index*.2,self.settings,'landscape')
        self.assertEqual(hold.region,'capture')
        detection = self.update(palm(.755,.5),3.0)
        control = dict(detection,box=detection['raw_box'])
        self.assertEqual(hold.update(control,3.0,self.settings,'landscape'),(None,0,False))


class Service(PhotoServiceMixin):
    def __init__(self):
        self._photo_session = PhotoSession(owner_id='owner', state='previewing')
        self.photo_mode_active = True
        self.tts = Mock()
        self.mic = None
        self._client_ids = {}
        self.broadcast = AsyncMock()
        self._palm_detector = Mock(settings=self._photo_session.gesture_settings)

    def _ensure_current_request(self): pass


class GestureServiceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.service = Service()
        self.session = self.service._photo_session
        self.now = 100.
        self.clock = patch('backend.services.photo_gesture.time', SimpleNamespace(monotonic=lambda: self.now))
        self.clock.start()
        self.addCleanup(self.clock.stop)
        self.inference = patch('backend.services.photo_gesture.run_blocking', new_callable=AsyncMock)
        self.worker = self.inference.start()
        self.addCleanup(self.inference.stop)
        self.worker.return_value = palm()
        self.frame = 0

    async def send(self, detection=None, **changes):
        self.frame += 1
        if detection is not None: self.worker.return_value = detection
        data = {'photo_session_id': self.session.session_id, 'frame_id': self.frame,
                'view_id': 'landscape', 'data_url': 'test'}
        data.update(changes)
        await self.service.handle_photo_gesture(data, 'owner')
        self.now += .25

    async def test_three_seconds_starts_existing_countdown_once(self):
        for _ in range(15): await self.send()
        self.assertEqual(self.session.state, 'counting_down')
        starts = [call.args[0] for call in self.service.broadcast.call_args_list
                  if call.args[0]['action'] == 'START_PHOTO_COUNTDOWN']
        self.assertEqual(len(starts), 1)
        self.assertEqual(starts[0]['countdown'], 5)
        for _ in range(15): await self.send()
        self.assertEqual(sum(c.args[0]['action'] == 'START_PHOTO_COUNTDOWN'
                             for c in self.service.broadcast.call_args_list), 1)

    async def test_edge_hold_cancels_preview_and_countdown(self):
        for state in ('previewing', 'counting_down'):
            self.session = self.service._photo_session = PhotoSession(owner_id='owner', state=state)
            self.service.photo_mode_active = True
            for _ in range(15): await self.send(palm(.1,.5))
            self.assertEqual(self.session.state, 'cancelled')
            self.assertFalse(self.service.photo_mode_active)

    async def test_palm_loss_resets_accumulated_hold(self):
        for _ in range(10): await self.send()
        self.worker.return_value = None
        await self.send()
        for _ in range(10): await self.send(palm())
        self.assertEqual(self.session.state, 'previewing')

    async def test_box_outlier_resets_hold_and_cannot_trigger_photo(self):
        for _ in range(14): await self.send()
        self.assertEqual(self.session.state, 'previewing')
        await self.send(dict(palm(), box=[0,0,1,1]))
        self.assertIsNone(self.session.gesture_hold.started)
        for _ in range(14): await self.send(palm())
        self.assertEqual(self.session.state, 'previewing')
        await self.send()
        self.assertEqual(self.session.state, 'counting_down')

    async def test_wrong_owner_old_session_and_inactive_never_infer(self):
        await self.service.handle_photo_gesture({'photo_session_id': self.session.session_id}, 'other')
        await self.send(photo_session_id='old')
        self.session.state = 'saving'
        await self.send()
        self.worker.assert_not_called()

    async def test_duplicate_frame_does_not_advance_hold(self):
        await self.send()
        self.now += 2
        await self.send(frame_id=1)
        self.assertIsNone(self.session.gesture_hold.started)
        self.assertEqual(self.worker.await_count, 1)

    async def test_cancel_or_voice_transition_during_inference_ignores_result(self):
        async def cancel(*args, **kwargs):
            await self.service.cancel_photo_mode(speak=False)
            return palm()
        self.worker.side_effect = cancel
        await self.send()
        self.assertEqual(self.session.state, 'cancelled')
        self.assertFalse(any(c.args[0]['action'] == 'PHOTO_GESTURE_RESULT'
                             for c in self.service.broadcast.call_args_list))

    async def test_slow_inference_resets_and_missing_model_keeps_voice_available(self):
        async def slow(*args, **kwargs):
            self.now += 1
            return palm()
        self.worker.side_effect = slow
        await self.send()
        self.assertIsNone(self.session.gesture_hold.started)
        self.worker.side_effect = FileNotFoundError('test model missing')
        await self.send()
        self.assertTrue(self.session.gesture_unavailable)
        self.assertEqual(self.session.state, 'previewing')
        await self.service.start_photo_countdown(3)
        self.assertEqual(self.session.state, 'counting_down')


class WireTests(unittest.TestCase):
    def test_inspection_frame_preserves_both_edges_of_full_camera_image(self):
        from PIL import ImageDraw
        source = Image.new('RGB',(1280,720),'red')
        ImageDraw.Draw(source).rectangle((640,0,1279,719),fill='blue')
        frame = prepare_frame(source)
        self.assertEqual(frame.size,(640,360))
        self.assertEqual(frame.getpixel((10,180)),(0,0,255))
        self.assertEqual(frame.getpixel((630,180)),(255,0,0))
        unmirrored = prepare_frame(source,mirror=False)
        self.assertEqual(unmirrored.getpixel((10,180)),(255,0,0))

    def test_frame_requires_session_sequence_view_and_small_jpeg(self):
        valid = {'action': 'PHOTO_GESTURE_FRAME', 'photo_session_id': 'p',
                 'frame_id': 1, 'view_id': 'landscape', 'data_url': frame_data()}
        self.assertEqual(validate_command(valid)['action'], 'PHOTO_GESTURE_FRAME')
        for changes in ({'frame_id': True}, {'frame_id': -1}, {'view_id': ''},
                        {'photo_session_id': ''}, {'data_url': 'x' * (384 * 1024 + 1)}):
            with self.subTest(changes=changes), self.assertRaises(ProtocolError):
                validate_command(dict(valid, **changes))


class SocketService(Service, WebSocketServerMixin):
    def __init__(self):
        super().__init__()
        self.clients = set()
        self._request = None
        self._speech_id = None
        self.current_state = 1
        self.current_sub_state = 'idle'
        self.access = AccessPolicy(Settings('127.0.0.1', '127.0.0.1', '', ('http://localhost:8080',)))


class GestureSocketTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        import websockets
        self.service = SocketService()
        self.server = await websockets.serve(self.service._accept_connection, '127.0.0.1', 0)
        self.addAsyncCleanup(self.close_server)
        port = self.server.sockets[0].getsockname()[1]
        self.socket = await websockets.connect(f'ws://127.0.0.1:{port}', origin='http://localhost:8080')
        self.addAsyncCleanup(self.socket.close)
        snapshot = json.loads(await self.socket.recv())
        self.session = self.service._photo_session
        # Wire tests inspect one-frame dispatch; tracking is exercised separately.
        self.session.gesture_settings = replace(self.session.gesture_settings, stable_frames=1)
        self.session.owner_id = snapshot['client_id']

    async def close_server(self):
        self.server.close()
        await self.server.wait_closed()

    async def receive(self, action):
        async with asyncio.timeout(3):
            while True:
                data = json.loads(await self.socket.recv())
                if data.get('action') == action: return data

    async def send_frame(self):
        await self.socket.send(json.dumps({'action': 'PHOTO_GESTURE_FRAME', 'frame_id': 1,
            'photo_session_id': self.session.session_id, 'view_id': 'landscape',
            'data_url': frame_data(), 'request_id': 'obsolete-conversation'}))

    async def test_frame_result_is_delivered_to_owner_independent_of_conversation(self):
        with patch('backend.services.photo_gesture.run_blocking', AsyncMock(return_value=palm())):
            await self.send_frame()
            result = await self.receive('PHOTO_GESTURE_RESULT')
        self.assertEqual(result['detection']['label'], 'palm')
        self.assertEqual(result['region'], 'capture')
        self.assertNotIn('request_id', result)

    async def test_cancel_is_received_while_inference_is_blocked(self):
        entered, release = asyncio.Event(), asyncio.Event()
        async def wait(*args, **kwargs):
            entered.set()
            await release.wait()
            return palm()
        with patch('backend.services.photo_gesture.run_blocking', side_effect=wait):
            await self.send_frame()
            await asyncio.wait_for(entered.wait(), 2)
            await self.socket.send(json.dumps({'action': 'CANCEL_PHOTO',
                'photo_session_id': self.session.session_id, 'message_id': 'cancel'}))
            ack = await self.receive('ACK')
            self.assertEqual(ack['message_id'], 'cancel')
            self.assertEqual(self.session.state, 'cancelled')
            release.set()

    async def test_inference_does_not_block_photo_upload(self):
        entered, release = asyncio.Event(), asyncio.Event()
        async def wait(*args, **kwargs):
            entered.set()
            await release.wait()
            return palm()
        with patch('backend.services.photo_gesture.run_blocking', side_effect=wait):
            await self.send_frame()
            await asyncio.wait_for(entered.wait(), 2)
            self.session.state = 'capturing'
            self.service._save_client_photo = AsyncMock()
            await self.socket.send(json.dumps({'action': 'CLIENT_PHOTO_CAPTURED',
                'photo_session_id': self.session.session_id, 'data_url': frame_data(), 'message_id': 'photo'}))
            ack = await self.receive('ACK')
            self.assertEqual(ack['message_id'], 'photo')
            self.assertEqual(ack['status'], 'handled')
            self.service._save_client_photo.assert_awaited_once()
            release.set()


if __name__ == '__main__': unittest.main()
