const { test, mock } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const base = path.resolve(__dirname, '../../modules/MMM-StateControl');
const { allowPermission, sameOrigin } = require('../../js/electron_security');
const malicious = '<img src=x onerror="alert(1)"><script>attack()</script>';
function element() {
    return { children: [], textContent: '', style: {}, classList: { add() {}, remove() {} },
        appendChild(child) { this.children.push(child); },
        set innerHTML(value) { assert.equal(value, '', 'Dynamic content must not enter HTML'); this.children = []; } };
}
function component(file, name) {
    const context = { URL, window: {}, document: { createElement: element }, setTimeout: () => 1, clearTimeout() {} };
    vm.runInNewContext(fs.readFileSync(path.join(base, file), 'utf8'), context);
    return new context.window[name]();
}
function text(node) { return node.textContent + node.children.map(text).join(''); }

test('Electron grants video only to the exact mirror origin', () => {
    const mirror = 'http://localhost:8080';
    assert.equal(allowPermission('media', mirror + '/index', mirror, { mediaTypes: ['video'] }), true);
    for (const [permission, origin, types] of [
        ['media', 'https://evil.test', ['video']], ['media', mirror, ['audio']],
        ['media', mirror, ['video', 'audio']], ['notifications', mirror, ['video']],
        ['media', 'http://localhost:9090', ['video']], ['media', mirror, []]
    ]) assert.equal(allowPermission(permission, origin, mirror, { mediaTypes: types }), false);
    assert.equal(sameOrigin('javascript:alert(1)', mirror), false);
});

test('Knowledge facts render model markup as text', () => {
    const widget = component('js/components/KnowledgeCard.js', 'KnowledgeCard');
    widget.popupEl = element(); widget.factsEl = element();
    widget.show({ facts: [malicious] });
    assert.equal(text(widget.factsEl), '✦ ' + malicious);
});

test('Calendar title, location, note and code render as text', () => {
    const widget = component('js/components/ScheduleWidget.js', 'ScheduleWidget');
    widget.widgetEl = element(); widget.listContainer = element();
    widget.update({ events: [{ time: malicious, title: malicious, location: malicious, note: malicious, code: malicious }] });
    assert.equal(text(widget.listContainer).split(malicious).length - 1, 5);
});

test('Smart Home labels simulation and treats device names as text', () => {
    const widget = component('js/components/SmartHomeWidget.js', 'SmartHomeWidget');
    widget.widgetEl = element(); widget.listContainer = element();
    widget.update({ status: 'simulated', devices: [{ name: malicious, status: 'ON' }] });
    assert.equal(text(widget.listContainer), malicious + 'ON (mô phỏng)');
});

test('Photo QR uses the backend link without contacting a QR provider', () => {
    const widget = component('js/components/PhotoPreview.js', 'PhotoPreview');
    widget.popupEl = element(); widget.qrWrapper = element(); widget.qrImg = element(); widget.qrUrlText = element();
    widget.showCaptured('data:image/jpeg;base64,x', 'photo_a.jpg', 'http://mirror/view/photo_a.jpg?signature=secret', '/qr/photo_a.jpg?signature=secret');
    assert.equal(widget.qrImg.src, '/qr/photo_a.jpg?signature=secret');
    assert.equal(widget.qrUrlText.textContent.includes('secret'), false);
});

test('Wave drawing is capped and suspends while the page is hidden', () => {
    let listener;
    const callbacks = new Map(); let id = 0;
    const context = { window: { devicePixelRatio: 1 }, performance: { now: () => 0 },
        document: { hidden: false, addEventListener: (_, fn) => { listener = fn; }, removeEventListener() {},
            createElement: () => ({ style: {}, getContext: () => ({ setTransform() {}, clearRect() {} }) }) },
        requestAnimationFrame: (fn) => { callbacks.set(++id, fn); return id; },
        cancelAnimationFrame: (n) => callbacks.delete(n) };
    vm.runInNewContext(fs.readFileSync(path.join(base, 'js/audio/SiriWaveVisualizer.js'), 'utf8'), context);
    const wave = new context.window.BottomBarSiriWave({ appendChild() {} }, { maxFps: 30 });
    wave.draw = mock.fn(); wave.start();
    const frame = (now) => { const [n, fn] = callbacks.entries().next().value; callbacks.delete(n); fn(now); };
    frame(10); frame(20); frame(40);
    assert.equal(wave.draw.mock.calls.length, 1);
    context.document.hidden = true; listener();
    assert.equal(callbacks.size, 0); assert.equal(wave.running, false);
    context.document.hidden = false; listener(); assert.equal(wave.running, true);
    wave.stop(); listener(); assert.equal(wave.running, false); wave.destroy();
});

test('Media snapshot restores paused metadata without autoplay', () => {
    const widget = component('js/components/MediaPlayerWidget.js', 'MediaPlayerWidget');
    widget.widgetEl = element(); widget.titleEl = element(); widget.artistEl = element(); widget.statusEl = element();
    widget.restoreSnapshot({ playback_id: 'a', state: 'playing', title: 'Tên bài', artist: 'Ca sĩ', audio_url: 'https://mirror/audio' });
    assert.equal(widget.titleEl.textContent, 'Tên bài'); assert.equal(widget.bgAudio, null);
    assert.equal(widget._desired, 'paused');
});

test('Streaming acknowledges UI milestones without flooding the command rate limit', () => {
    class Socket { static OPEN = 1; readyState = 1; send = mock.fn(); }
    const context = { window: {}, WebSocket: Socket, setTimeout: (fn) => { fn(); return 1; }, clearTimeout() {},
        requestAnimationFrame: (fn) => { fn(); return 1; } };
    vm.runInNewContext(fs.readFileSync(path.join(base, 'js/core/SocketClient.js'), 'utf8'), context);
    const client = new context.window.SocketClient('ws://localhost', { token: 'secret', onAction() {} });
    client.connect(); client.socket.onopen();
    for (let n = 1; n <= 100; n++) client.socket.onmessage({ data: JSON.stringify({ version: 1, seq: n,
        request_id: 'request', action: n === 1 ? 'THINK' : 'STREAM_CHUNK', text: 'chunk' }) });
    const packets = client.socket.send.mock.calls.map((call) => JSON.parse(call.arguments[0]));
    assert.equal(packets[0].action, 'AUTH');
    assert.deepEqual(packets.slice(1).map((p) => p.phase), ['feedback', 'result']);
    client.send({ action: 'STOP_SPEAKING' });
    assert.ok(JSON.parse(client.socket.send.mock.calls.at(-1).arguments[0]).message_id);
});

test('Reconnect restores accumulated story text before receiving later chunks', () => {
    const bubble = component('js/components/ChatBubble.js', 'ChatBubble');
    const events = [];
    bubble.startStream = () => events.push('start');
    bubble.appendStreamChunk = (text) => events.push(text);
    bubble.finishStream = () => events.push('finish');
    bubble.restoreSnapshot({ kind: 'story', text: 'Đoạn trước khi mất kết nối', status: 'streaming' });
    bubble.appendStreamChunk(' · đoạn mới');
    assert.deepEqual(events, ['start', 'Đoạn trước khi mất kết nối', ' · đoạn mới']);
    bubble.restoreSnapshot({ kind: 'story', text: 'Toàn bộ truyện', status: 'finished' });
    assert.equal(events.at(-1), 'finish');
});
