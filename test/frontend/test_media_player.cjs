const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const tick = () => new Promise((resolve) => setImmediate(resolve));

function harness(config = {}) {
    const audios = [], reports = [], timers = new Map();
    let timerId = 0;
    class Audio {
        constructor() { this.src = ''; this.paused = true; this.currentTime = 0; this.plays = 0; audios.push(this); }
        play() { this.plays++; this.paused = false; return this.promise || Promise.resolve(); }
        pause() { this.paused = true; if (this.onpause) this.onpause(); }
        load() {}
        removeAttribute(name) { if (name === 'src') this.src = ''; }
    }
    const context = { window: { location: { href: 'http://display.example:8080/' } }, URL, Audio,
        setTimeout: (fn) => { timers.set(++timerId, fn); return timerId; }, clearTimeout: (id) => timers.delete(id) };
    vm.runInNewContext(fs.readFileSync(path.resolve(__dirname, '../../modules/MMM-StateControl/js/components/MediaPlayerWidget.js'), 'utf8'), context);
    const widget = new context.window.MediaPlayerWidget({ ...config, onPlayback: (data) => reports.push(data) });
    const classes = new Set();
    widget.widgetEl = { classList: { add: (name) => classes.add(name), remove: (name) => classes.delete(name) } };
    widget.titleEl = {}; widget.artistEl = {}; widget.statusEl = {};
    const update = (data = {}) => widget.update({ playback_id: 'A', title: 'Tên thật', artist: 'Ca sĩ thật',
        state: 'playing', audio_url: 'http://mirror.example:18086/stream_music?id=abc', ...data });
    return { widget, update, audios, reports, classes, timers };
}

test('player stays loading until the actual playing event, including after play promise resolves', async () => {
    const { widget, update, audios, reports, classes } = harness();
    update();
    await tick();
    assert.equal(widget.statusEl.textContent, 'Đang tải...');
    assert.equal(classes.has('media-playing'), false);
    assert.equal(reports.at(-1).state, 'loading');
    audios[0].onplaying();
    assert.equal(widget.statusEl.textContent, 'Đang phát');
    assert.equal(classes.has('media-playing'), true);
    assert.equal(reports.at(-1).state, 'playing');
    assert.equal(reports.at(-1).playback_id, 'A');
});

test('waiting and decode errors remove optimistic playing status and report failure', () => {
    const { widget, update, audios, reports, classes } = harness();
    update(); audios[0].onplaying(); audios[0].onwaiting();
    assert.equal(widget.statusEl.textContent, 'Đang tải...');
    assert.equal(classes.has('media-playing'), false);
    audios[0].error = { code: 3 };
    audios[0].onerror();
    assert.equal(reports.at(-1).state, 'error');
    assert.equal(reports.at(-1).reason, 'decode_error');
    assert.equal(widget.statusEl.textContent, 'Không phát được âm thanh');
});

test('autoplay rejection reports not_allowed rather than showing playing', async () => {
    const { widget, update, reports, classes } = harness();
    const audio = widget._ensureAudio();
    const denied = new Error('blocked'); denied.name = 'NotAllowedError';
    audio.promise = Promise.reject(denied);
    // Keep the Audio generation owned by this update.
    widget._playbackId = 'A';
    update();
    await tick();
    assert.equal(reports.at(-1).state, 'error');
    assert.equal(reports.at(-1).reason, 'not_allowed');
    assert.equal(classes.has('media-playing'), false);
});

test('late promise rejection or events from A do not change track B', async () => {
    const { widget, update, audios, reports } = harness();
    update();
    let reject;
    audios[0].promise = new Promise((resolve, fail) => { reject = fail; });
    widget._play();
    const oldError = audios[0].onerror;
    update({ playback_id: 'B', title: 'Bài B', audio_url: 'http://mirror.example/b.m4a' });
    audios[1].onplaying();
    reject(new Error('late'));
    oldError();
    await tick();
    assert.equal(widget.titleEl.textContent, 'Bài B');
    assert.equal(widget.statusEl.textContent, 'Đang phát');
    assert.equal(reports.at(-1).playback_id, 'B');
    assert.equal(reports.at(-1).state, 'playing');
});

test('voice pause/resume waits for the new playing event and obeys auto resume config', () => {
    for (const enabled of [false, true]) {
        const { widget, update, audios } = harness({ autoResumeMusicAfterVoice: enabled });
        update(); audios[0].onplaying(); audios[0].currentTime = 42;
        widget.pauseForVoice(); widget.resumeAfterVoice();
        assert.equal(audios[0].plays, enabled ? 2 : 1);
        assert.equal(audios[0].currentTime, 42);
        assert.equal(widget.statusEl.textContent, enabled ? 'Đang tải...' : 'Tạm dừng');
        if (enabled) { audios[0].onplaying(); assert.equal(widget.statusEl.textContent, 'Đang phát'); }
    }
});

test('missing source never falls back to sample music and stops an existing source', () => {
    const { widget, update, audios, reports } = harness();
    update(); audios[0].onplaying();
    update({ audio_url: '' });
    assert.equal(widget.bgAudio, null);
    assert.equal(audios[0].paused, true);
    assert.equal(audios[0].src, '');
    assert.equal(reports.at(-1).reason, 'missing_source');
});

test('relative media URLs use the explicit backend origin; local library URLs keep frontend origin', () => {
    const { update, audios } = harness({ mediaHttpUrl: 'https://mirror.remote:8443' });
    update({ audio_url: '/stream_music?id=abc' });
    assert.equal(audios[0].src, 'https://mirror.remote:8443/stream_music?id=abc');
    update({ playback_id: 'B', audio_url: '/modules/MMM-StateControl/music/a%20b.m4a' });
    assert.equal(audios[1].src, 'http://display.example:8080/modules/MMM-StateControl/music/a%20b.m4a');
});

test('ended-track hide timer cannot hide a newer playback', () => {
    const { widget, update, audios, timers, reports, classes } = harness();
    update(); audios[0].onended();
    assert.equal(reports.at(-1).state, 'ended');
    const oldTimer = [...timers.values()][0];
    update({ playback_id: 'B', audio_url: 'http://mirror.example/b.m4a' });
    audios[1].onplaying(); oldTimer();
    assert.equal(classes.has('visible'), true);
    assert.equal(widget.statusEl.textContent, 'Đang phát');
});

test('explicit display backend origin overrides an advertised proxy URL', () => {
    const { update, audios } = harness({ mediaHttpUrl: 'https://public-mirror.example/audio/' });
    update({ media_id: 'abc', audio_url: 'http://192.168.1.2:8086/stream_music?id=abc' });
    assert.equal(audios[0].src, 'https://public-mirror.example/audio/stream_music?id=abc');
});
