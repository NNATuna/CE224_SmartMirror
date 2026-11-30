const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

function harness() {
    const timers = new Map();
    let timerId = 0;
    const context = { window: {},
        setTimeout: (fn) => { timers.set(++timerId, fn); return timerId; },
        clearTimeout: (id) => timers.delete(id) };
    vm.runInNewContext(fs.readFileSync(path.resolve(__dirname, '../../frontend/modules/MMM-StateControl/js/components/MediaPlayerWidget.js'), 'utf8'), context);
    const widget = new context.window.MediaPlayerWidget();
    const classes = new Set();
    widget.widgetEl = { classList: {
        toggle: (name, enabled) => enabled ? classes.add(name) : classes.delete(name),
        remove: (name) => classes.delete(name)
    } };
    widget.titleEl = {};
    widget.artistEl = {};
    widget.statusEl = {};
    return { widget, timers, classes };
}

test('renders authoritative playback states without a browser audio object', () => {
    const { widget, classes } = harness();
    for (const [state, label] of [
        ['loading', 'Đang tải...'], ['playing', 'Đang phát'], ['paused', 'Tạm dừng'],
        ['error', 'Không phát được âm thanh'], ['ended', 'Đã phát xong'], ['stopped', 'Đã dừng']
    ]) {
        widget.update({ title: 'Bài hát', artist: 'Nghệ sĩ', state });
        assert.equal(widget.titleEl.textContent, 'Bài hát');
        assert.equal(widget.artistEl.textContent, 'Nghệ sĩ');
        assert.equal(widget.statusEl.textContent, label);
        assert.equal(classes.has('media-playing'), state === 'playing');
        assert.equal(classes.has('visible'), state !== 'stopped');
    }
});

test('an ended session cannot hide a newer playback', () => {
    const { widget, timers, classes } = harness();
    widget.update({ playback_id: 'A', state: 'ended' });
    const oldTimer = [...timers.values()][0];
    widget.update({ playback_id: 'B', state: 'playing' });
    oldTimer();
    assert.equal(classes.has('visible'), true);
    assert.equal(widget.statusEl.textContent, 'Đang phát');
});
