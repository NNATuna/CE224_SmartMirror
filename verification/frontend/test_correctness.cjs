const { test, mock } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const base = path.resolve(__dirname, '../../frontend/modules/MMM-StateControl');
const read = (file) => fs.readFileSync(path.join(base, file), 'utf8');
const tick = () => new Promise((resolve) => setImmediate(resolve));

function cameraHarness(getUserMedia) {
    const classList = { add: mock.fn(), remove: mock.fn() };
    const body = { classList, appendChild: mock.fn() };
    const document = { body, contains: () => true };
    const context = { window: {}, navigator: { mediaDevices: { getUserMedia } }, document, setTimeout, clearTimeout };
    vm.runInNewContext(read('js/camera/CameraManager.js'), context);
    const camera = new context.window.CameraManager();
    camera.overlayEl = { parentNode: body, style: {}, classList };
    camera.videoEl = { srcObject: null, videoWidth: 640, videoHeight: 480, readyState: 4,
        play: mock.fn(async () => {}), addEventListener() {}, removeEventListener() {} };
    return { camera, context };
}
function stream() {
    const track = { readyState: 'live', stop: mock.fn() };
    return { track, getTracks: () => [track], getVideoTracks: () => [track] };
}

test('camera permission failure returns false and closes overlay', async () => {
    const { camera } = cameraHarness(async () => { throw new Error('denied'); });
    assert.equal(await camera.startPreview(), false);
    assert.equal(camera.isActive, false);
    assert.equal(camera.stream, null);
});

test('camera without mediaDevices returns false', async () => {
    const { camera, context } = cameraHarness(null);
    context.navigator.mediaDevices = null;
    assert.equal(await camera.startPreview(), false);
});

test('successful preview requires live track, dimensions and playback', async () => {
    const media = stream();
    const { camera } = cameraHarness(async () => media);
    assert.equal(await camera.startPreview(), true);
    assert.equal(camera.isActive, true);
    camera.stopPreview();
    assert.equal(media.track.stop.mock.calls.length, 1);
});

test('late permission completion releases old tracks without closing new preview', async () => {
    let resolveOld;
    const old = stream();
    const newer = stream();
    let calls = 0;
    const { camera } = cameraHarness(() => ++calls === 1 ? new Promise((resolve) => { resolveOld = resolve; }) : Promise.resolve(newer));
    const first = camera.startPreview();
    const second = camera.startPreview();
    assert.equal(await first, false);
    assert.equal(await second, true);
    resolveOld(old);
    await tick();
    assert.equal(old.track.stop.mock.calls.length, 1);
    assert.equal(newer.track.stop.mock.calls.length, 0);
    assert.equal(camera.isActive, true);
    assert.equal(camera.stream, newer);
    camera.stopPreview();
});

test('ended track and failed playback do not report successful preview', async () => {
    const media = stream();
    media.track.readyState = 'ended';
    const a = cameraHarness(async () => media).camera;
    assert.equal(await a.startPreview(), false);
    const b = cameraHarness(async () => stream()).camera;
    b.videoEl.play = async () => { throw new Error('playback'); };
    assert.equal(await b.startPreview(), false);
});

test('saved photos retain the entire sensor frame after screen orientation changes', () => {
    const { camera, context } = cameraHarness(null);
    const draw = mock.fn();
    const flip = mock.fn();
    const canvas = { getContext: () => ({ translate() {}, scale: flip, drawImage: draw }),
        toDataURL: mock.fn(() => 'data:image/jpeg;base64,photo') };
    context.document.createElement = () => canvas;
    for (const [sourceWidth, sourceHeight, viewWidth, viewHeight] of [
        [1280, 720, 720, 1280],
        [1280, 720, 1280, 720],
        [1280, 720, 720, 720],
        [720, 1280, 1280, 720],
        [1280, 720, 0, 0]
    ]) {
        Object.assign(camera.videoEl, { videoWidth: sourceWidth, videoHeight: sourceHeight,
            clientWidth: viewWidth, clientHeight: viewHeight });
        assert.equal(camera.captureFrame(), 'data:image/jpeg;base64,photo');
        assert.equal(canvas.width, sourceWidth);
        assert.equal(canvas.height, sourceHeight);
        assert.deepEqual(Array.from(draw.mock.calls.at(-1).arguments.slice(1)), [0, 0, sourceWidth, sourceHeight]);
        assert.deepEqual(Array.from(flip.mock.calls.at(-1).arguments), [-1, 1]);
    }
    assert.deepEqual(Array.from(canvas.toDataURL.mock.calls.at(-1).arguments), ['image/jpeg', .95]);
});

function uiHarness() {
    let definition;
    let interval;
    const document = { querySelector: () => null };
    vm.runInNewContext(read('MMM-StateControl.js'), {
        Module: { register: (_, value) => { definition = value; } }, document,
        Log: { info() {}, warn() {}, error() {} },
        setTimeout: () => 1, clearTimeout() {}, setInterval: (fn) => { interval = fn; return 1; }, clearInterval() {}
    });
    const ui = { ...definition, config: {},
        stateMgr: { currentState: 1, currentSubState: 'idle', updateAssistantStatus(status) { this.currentSubState = status; } },
        socketClient: { activeRequestId: 'A', clientId: 'owner', send: mock.fn() },
        cameraMgr: { isActive: false, startPreview: mock.fn(async () => true), stopPreview: mock.fn(),
            setPosingHintVisible: mock.fn(), showCountdown: mock.fn(), triggerFlash: mock.fn(),
            captureFrame: mock.fn(() => 'data:image/jpeg;base64,ZmFrZQ==') },
        audioSynth: { playCountdownBeep: mock.fn(), playShutterSound: mock.fn() },
        hideAllPopups: mock.fn(), chatBubble: { show: mock.fn() },
        photoPreview: { showCaptured: mock.fn() }
    };
    return { ui, countdown: () => { interval(); interval(); interval(); } };
}

test('only photo owner opens preview or initiates capture', async () => {
    const { ui } = uiHarness();
    ui.handleNluAction({ action: 'OPEN_PHOTO_PREVIEW', photo_session_id: 'p', owner_client_id: 'other' });
    ui.handleNluAction({ action: 'START_PHOTO_COUNTDOWN', photo_session_id: 'p', owner_client_id: 'other' });
    await tick();
    assert.equal(ui.cameraMgr.startPreview.mock.calls.length, 0);
    assert.equal(ui.socketClient.send.mock.calls.length, 0);
});

test('photo waits for server save acknowledgement before showing success', async () => {
    const { ui, countdown } = uiHarness();
    ui.handleNluAction({ action: 'OPEN_PHOTO_PREVIEW', request_id: 'A', photo_session_id: 'p', owner_client_id: 'owner' });
    await tick();
    const ready = ui.socketClient.send.mock.calls[0].arguments[0];
    assert.equal(ready.action, 'PHOTO_PREVIEW_READY');
    assert.equal(ready.success, true);
    ui.handleNluAction({ action: 'START_PHOTO_COUNTDOWN', photo_session_id: 'p', owner_client_id: 'owner', countdown: 3 });
    countdown();
    assert.equal(ui._photoState, 'saving');
    assert.equal(ui.stateMgr.currentSubState, 'thinking');
    assert.equal(ui.photoPreview.showCaptured.mock.calls.length, 0);
    const messages = ui.socketClient.send.mock.calls.map((call) => call.arguments[0]);
    assert.deepEqual(messages.map((m) => m.action), ['PHOTO_PREVIEW_READY', 'PHOTO_CAPTURE_STARTED', 'CLIENT_PHOTO_CAPTURED']);
    assert.ok(messages.every((m) => m.photo_session_id === 'p'));
    ui.handleNluAction({ action: 'PHOTO_CAPTURED', photo_session_id: 'p', filename: 'saved.jpg' });
    assert.equal(ui.photoPreview.showCaptured.mock.calls.length, 1);
    assert.equal(ui._photoState, 'completed');
});

test('photo failure and obsolete acknowledgements cannot show success', () => {
    const { ui } = uiHarness();
    ui._photoSessionId = 'new';
    ui.handleNluAction({ action: 'PHOTO_CAPTURED', photo_session_id: 'old', filename: 'old.jpg' });
    ui.handleNluAction({ action: 'PHOTO_FAILED', photo_session_id: 'new', response_text: 'Không lưu được ảnh.' });
    assert.equal(ui.photoPreview.showCaptured.mock.calls.length, 0);
    assert.equal(ui.chatBubble.show.mock.calls[0].arguments[0], 'Không lưu được ảnh.');
    assert.equal(ui._photoState, 'failed');
});

test('failed WebRTC vision sends one backend fallback without pretending to have a frame', async () => {
    const { ui } = uiHarness();
    ui.cameraMgr.startPreview = async () => false;
    // A separate VM exposes the actual timer callbacks.
    let def;
    const timers = [];
    vm.runInNewContext(read('MMM-StateControl.js'), {
        Module: { register: (_, value) => { def = value; } },
        document: { querySelector: () => null }, Log: { warn() {} },
        setTimeout: (fn) => { timers.push(fn); return timers.length; }, clearTimeout() {}
    });
    await def.startVisionScanSequence.call(ui, { request_id: 'A' });
    timers[1]();
    assert.equal(ui.cameraMgr.captureFrame.mock.calls.length, 0);
    assert.equal(ui.socketClient.send.mock.calls.length, 1);
    assert.equal(ui.socketClient.send.mock.calls[0].arguments[0].action, 'TRIGGER_BACKEND_VISION');
});

test('missing Vision data shows an unavailable message and no invented percentage', () => {
    let count = 0;
    const nodes = [];
    const document = { createElement: () => ({ textContent: '', className: '' }) };
    const context = { window: {}, document };
    vm.runInNewContext(read('js/components/VisionPopup.js'), context);
    const popup = new context.window.VisionPopup();
    popup.popupEl = { classList: { add() { count++; } } };
    popup.tagContainer = { innerHTML: '', appendChild: (node) => nodes.push(node) };
    popup.show({ status: 'unavailable', summary: 'Chưa có kết quả.' });
    assert.equal(nodes.length, 1);
    assert.equal(nodes[0].textContent, 'Chưa có kết quả.');
    assert.equal(count, 1);
});

test('photo opening can finish after a new spoken command in the same photo session', async () => {
    const { ui } = uiHarness();
    let complete;
    ui._photoSessionId = 'p';
    ui._photoState = 'opening';
    ui.cameraMgr.startPreview = () => new Promise((resolve) => { complete = resolve; });
    const preview = ui.openPhotoModePreview({ request_id: 'A', photo_session_id: 'p' });
    ui.socketClient.activeRequestId = 'B';
    complete(true);
    await preview;
    const message = ui.socketClient.send.mock.calls[0].arguments[0];
    assert.equal(message.action, 'PHOTO_PREVIEW_READY');
    assert.equal(message.photo_session_id, 'p');
});

test('image loading failure clears the broken image without substituting an unrelated photo', () => {
    const context = { window: {} };
    vm.runInNewContext(read('js/components/KnowledgeCard.js'), context);
    const card = new context.window.KnowledgeCard();
    card.popupEl = { classList: { add() {} } };
    card.captionEl = { textContent: '' };
    card.imgEl = { style: {}, removeAttribute: mock.fn() };
    card.show({ image_url: 'https://example.test/broken.jpg' });
    card.imgEl.onerror();
    assert.equal(card.imgEl.removeAttribute.mock.calls[0].arguments[0], 'src');
    assert.equal(card.imgEl.src, 'https://example.test/broken.jpg');
    assert.equal(card.imgEl.onerror, null);
    assert.equal(card.captionEl.textContent, 'Không tải được hình ảnh phù hợp.');
});

test('calendar widget distinguishes unavailable data from an empty schedule and marks stale cache', () => {
    const nodes = [];
    const context = { window: {}, document: { createElement: () => ({}) }, setTimeout: () => 1, clearTimeout() {} };
    vm.runInNewContext(read('js/components/ScheduleWidget.js'), context);
    const widget = new context.window.ScheduleWidget();
    widget.widgetEl = { classList: { add() {} } };
    widget.titleEl = { textContent: '' };
    widget.listContainer = { innerHTML: '', appendChild: (node) => nodes.push(node) };
    widget.countBadgeEl = { style: {} };
    widget.update({ status: 'unavailable', events: [], response_text: 'Chưa lấy được dữ liệu lịch.' });
    assert.equal(nodes.pop().textContent, 'Chưa lấy được dữ liệu lịch.');
    widget.update({ status: 'stale', events: [], date_label: 'Ngày mai' });
    assert.match(widget.titleEl.textContent, /chưa cập nhật/);
    widget.update({ status: 'available', events: [], date_label: 'Ngày mai' });
    assert.equal(widget.titleEl.textContent, 'Ngày mai');
    assert.equal(nodes.pop().textContent, 'Không có sự kiện trong dữ liệu lịch của ngày này.');
});
