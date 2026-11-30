const { test, mock } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const base = path.resolve(__dirname, '../../frontend/modules/MMM-StateControl');
const read = (file) => fs.readFileSync(path.join(base, file), 'utf8');
const settings = { enabled: true, hold_seconds: 3, center_width: .5, center_height: .5,
    edge_width: .18, interval_ms: 200, max_gap: .65 };

// Minimal DOM adapter keeps the offline suite dependency-free. A real Chromium
// preview is also checked separately; these tests exercise lifecycle/coordinates.
class Element {
    constructor() {
        this.children = [];
        this.parts = new Map();
        this.style = { setProperty(key, value) { this[key] = value; }, getPropertyValue(key) { return this[key]; } };
        this.dataset = {};
        this.attributes = {};
        this.classList = { add() {}, remove() {} };
        this.hidden = false;
    }
    set textContent(value) { this.text = value; }
    get textContent() { return (this.text || '') + Array.from(this.parts.values(), node => node.textContent).join(''); }
    querySelector(selector) {
        if (!this.parts.has(selector)) this.parts.set(selector, new Element());
        return this.parts.get(selector);
    }
    appendChild(child) { this.children.push(child); child.parentNode = this; }
    setAttribute(key, value) { this.attributes[key] = value; }
    getAttribute(key) { return this.attributes[key]; }
    remove() { if (this.parentNode) this.parentNode.children = this.parentNode.children.filter(child => child !== this); }
}
function testDom() {
    const w = { document: { body: new Element(), createElement: () => new Element(), hidden: false },
        performance: { now: () => 0 }, setTimeout, clearTimeout, close() {} };
    w.window = w;
    const context = vm.createContext(w);
    w.eval = source => vm.runInContext(source, context);
    return { window: w };
}

function harness(state = 'previewing') {
    const dom = testDom();
    const w = dom.window;
    let now = 1000;
    let timer;
    Object.defineProperty(w.document, 'hidden', { value: false, configurable: true });
    w.performance.now = () => now;
    w.setTimeout = (callback) => { timer = callback; return 1; };
    w.clearTimeout = () => { timer = null; };
    w.eval(read('js/camera/PhotoGestureController.js'));
    const overlayEl = w.document.createElement('div');
    w.document.body.appendChild(overlayEl);
    const camera = { overlayEl, isActive: true,
        gestureViewId: () => 'landscape',
        captureGestureFrame: mock.fn(() => ({ view_id: 'landscape', data_url: 'data:image/jpeg;base64,frame' })) };
    const socket = { send: mock.fn(() => true) };
    const controller = new w.PhotoGestureController(camera, socket, () => state);
    const result = (extra = {}) => controller.handleResult({ action: 'PHOTO_GESTURE_RESULT',
        photo_session_id: 'p', frame_id: socket.send.mock.calls.at(-1).arguments[0].frame_id,
        status: 'available', detection: { label: 'palm', box: [.4,.3,.6,.7] },
        region: 'capture', progress: .5, remaining: 1.5, ...extra });
    return { w, dom, camera, socket, controller, result,
        next(ms = 200) { now += ms; const fn = timer; timer = null; if (fn) fn(); },
        setState(value) { state = value; } };
}

test('gesture HUD is attached to the actual image area, excluding letterbox bars', () => {
    const h = harness();
    h.camera.imageAreaEl = h.w.document.createElement('div');
    h.controller.start('p', settings);
    assert.equal(h.controller.hud.parentNode, h.camera.imageAreaEl);
    assert.equal(h.camera.overlayEl.children.length, 0);
    h.controller.stop();
    h.dom.window.close();
});

test('hand box and local countdown are shown without region guides; progress comes from backend', () => {
    const h = harness();
    h.controller.start('p', settings);
    assert.equal(h.socket.send.mock.calls.length, 1);
    assert.doesNotMatch(h.controller.hud.innerHTML, /gesture-zone|gesture-feedback/);
    assert.equal(h.controller.indicator.hidden, true);
    assert.equal(h.controller.handBox.hidden, true);
    h.next(); h.next();
    assert.equal(h.socket.send.mock.calls.length, 1);
    h.result({ detection: { label: 'palm', confidence: .91, box: [.4,.3,.6,.7] } });
    assert.equal(h.controller.handBox.hidden, false);
    assert.equal(h.controller.handBox.style.left, '40%');
    assert.equal(h.controller.handBox.style.top, '30%');
    assert.ok(Math.abs(parseFloat(h.controller.handBox.style.width) - 20) < .001);
    assert.ok(Math.abs(parseFloat(h.controller.handBox.style.height) - 40) < .001);
    assert.equal(h.controller.handLabel.textContent, 'palm 91%');
    assert.equal(h.controller.arc.style.strokeDashoffset, '50');
    assert.equal(h.controller.seconds.textContent, '2');
    assert.equal(h.controller.indicator.getAttribute('aria-valuenow'), '50');
    assert.equal(h.controller.indicator.hidden, false);
    assert.equal(h.controller.indicator.style.left, 'clamp(24px, 60%, calc(100% - 24px))');
    assert.equal(h.controller.indicator.style.top, 'clamp(24px, 30%, calc(100% - 24px))');
    h.next();
    assert.equal(h.socket.send.mock.calls.length, 2);
    assert.equal(h.socket.send.mock.calls[0].arguments[0].request_id, null);
    h.controller.stop(); h.dom.window.close();
});

test('loss of palm, neutral region or reset response hides the countdown', () => {
    const h = harness(); h.controller.start('p', settings); h.result();
    h.next(); h.result({ detection: null, region: null, progress: 0 });
    assert.equal(h.controller.arc.style.strokeDashoffset, '0');
    assert.equal(h.controller.indicator.hidden, true);
    assert.equal(h.controller.handBox.hidden, true);
    h.next(); h.result({ region: null, progress: 0 });
    assert.equal(h.controller.indicator.hidden, true);
    assert.equal(h.controller.handBox.hidden, false); // Detection is visible even in the neutral region.
    h.next(); h.result({ status: 'reset' });
    assert.equal(h.controller.indicator.hidden, true);
    assert.equal(h.controller.handBox.hidden, true);
    h.controller.stop(); h.dom.window.close();
});

test('old session/frame results cannot paint progress or release a newer in-flight frame', () => {
    const h = harness(); h.controller.start('p', settings);
    h.result({ photo_session_id: 'old' });
    h.result({ frame_id: 0 });
    assert.ok(h.controller.inFlight);
    assert.equal(h.controller.indicator.hidden, true);
    h.result(); h.next();
    h.result({ frame_id: 1 });
    assert.equal(h.controller.inFlight.id, 2);
    h.controller.stop(); h.dom.window.close();
});

test('malformed or out-of-image boxes cannot leave a stale box or countdown visible', () => {
    const h = harness(); h.controller.start('p',settings); h.result();
    for (const box of [[0,0,1,NaN],[-1,0,1,1],[.8,.2,.4,.6],[]]) {
        h.next();
        h.result({detection:{label:'palm',confidence:.99,box}});
        assert.equal(h.controller.handBox.hidden,true);
        assert.equal(h.controller.indicator.hidden,true);
    }
    h.controller.stop(); h.dom.window.close();
});

test('delayed result, resized view, hidden document and stale feed clear progress', () => {
    const h = harness(); h.controller.start('p', settings);
    h.next(700); h.result();
    assert.equal(h.controller.indicator.hidden, true);
    assert.equal(h.controller.handBox.hidden, true);
    h.next(); h.camera.gestureViewId = () => 'portrait'; h.result();
    assert.equal(h.controller.indicator.hidden, true);
    assert.equal(h.controller.handBox.hidden, true);
    h.camera.gestureViewId = () => 'landscape';
    h.next(); h.result();
    h.next(700);
    assert.equal(h.controller.indicator.hidden, true);
    Object.defineProperty(h.w.document, 'hidden', { value: true });
    h.result();
    assert.equal(h.controller.indicator.hidden, true);
    h.controller.stop(); h.dom.window.close();
});

test('recognition continues during countdown and stops on save, camera close or disabled setting', () => {
    const h = harness('opening'); h.controller.start('p', settings);
    assert.equal(h.socket.send.mock.calls.length, 0);
    h.setState('previewing'); h.next(); h.result();
    h.setState('counting_down'); h.next();
    h.result({ region: 'cancel', remaining: 2, progress: 1/3 });
    assert.equal(h.controller.hud.dataset.region, 'cancel');
    assert.match(h.controller.indicator.getAttribute('aria-label'), /hủy/);
    h.setState('saving'); h.next();
    assert.equal(h.controller.running, false);
    assert.equal(h.camera.overlayEl.children.length, 0);
    h.controller.start('p', { ...settings, enabled: false });
    assert.equal(h.controller.running, false);
    h.dom.window.close();
});

test('missing model or response timeout removes the countdown without covering the preview', () => {
    for (const timeout of [false, true]) {
        const h = harness(); h.controller.start('p', settings);
        if (timeout) h.next(2600);
        else h.result({ status: 'unavailable' });
        assert.equal(h.controller.running, false);
        assert.equal(h.controller.hud, null);
        assert.equal(h.camera.overlayEl.children.length, 0);
        h.next(); assert.equal(h.socket.send.mock.calls.length, 1);
        h.controller.stop(); h.dom.window.close();
    }
});

test('portrait screen sampling keeps the entire landscape source and mirrors once', () => {
    const dom = testDom();
    const w = dom.window;
    w.eval(read('js/camera/CameraManager.js'));
    const camera = new w.CameraManager();
    const context = { translate: mock.fn(), scale: mock.fn(), drawImage: mock.fn() };
    const canvas = { getContext: () => context, toDataURL: mock.fn(() => 'jpeg') };
    w.document.createElement = () => canvas;
    camera.isActive = true;
    camera.videoEl = { videoWidth: 1280, videoHeight: 720, clientWidth: 720,
        clientHeight: 1280, readyState: 4, currentTime: 1 };
    const result = camera.captureGestureFrame();
    const args = context.drawImage.mock.calls[0].arguments;
    assert.equal(args[1], 0);
    assert.equal(args[2], 0);
    assert.equal(args[3], 1280);
    assert.equal(args[4], 720);
    assert.deepEqual(Array.from(args.slice(5)), [0,0,640,360]);
    assert.deepEqual(Array.from(context.scale.mock.calls[0].arguments), [-1,1]);
    assert.equal(result.view_id, '1280x720:720x1280');
    assert.equal(camera.captureGestureFrame(), null); // No repeat of a frozen video frame.
    dom.window.close();
});

test('MediaPipe sampling uses sensor proportions regardless of screen proportions', () => {
    const dom = testDom();
    const w = dom.window;
    w.eval(read('js/camera/CameraManager.js'));
    const camera = new w.CameraManager();
    const context = { translate: mock.fn(), scale: mock.fn(), drawImage: mock.fn() };
    const canvas = { getContext: () => context, toDataURL: () => 'jpeg' };
    w.document.createElement = () => canvas;
    camera.isActive = true;
    camera.videoEl = { videoWidth: 1280, videoHeight: 720, readyState: 4, currentTime: 0 };
    for (const [width, height, expectedWidth, expectedHeight] of [[1280,720,640,360], [720,1280,640,360]]) {
        Object.assign(camera.videoEl, { clientWidth: width, clientHeight: height, currentTime: camera.videoEl.currentTime + 1 });
        assert.ok(camera.captureGestureFrame());
        assert.equal(canvas.width, expectedWidth);
        assert.equal(canvas.height, expectedHeight);
        assert.deepEqual(Array.from(context.translate.mock.calls.at(-1).arguments), [expectedWidth,0]);
        assert.deepEqual(Array.from(context.drawImage.mock.calls.at(-1).arguments.slice(5)), [0,0,expectedWidth,expectedHeight]);
    }
    dom.window.close();
});
