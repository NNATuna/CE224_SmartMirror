/* Run with node --test; fake socket, components and timers require no browser. */
const { test, mock } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const root = path.resolve(__dirname, "../../frontend");
const read = (file) => fs.readFileSync(path.join(root, "modules/MMM-StateControl", file), "utf8");

function socketHarness(callbacks) {
    const context = { window: {}, Set, setTimeout: mock.fn(), clearTimeout: mock.fn(),
        WebSocket: class { static OPEN = 1; readyState = 1; send() {} } };
    vm.runInNewContext(read("js/core/SocketClient.js"), context);
    const client = new context.window.SocketClient("ws://test", callbacks);
    client.connect();
    return { client, send: (data) => client.socket.onmessage({ data: JSON.stringify(data) }) };
}

function moduleHarness() {
    let definition;
    const timers = new Map();
    let nextTimer = 0;
    vm.runInNewContext(read("MMM-StateControl.js"), {
        Module: { register: (_, value) => { definition = value; } },
        Log: { info() {} },
        setTimeout: (fn) => { timers.set(++nextTimer, fn); return nextTimer; },
        clearTimeout: (id) => timers.delete(id)
    });
    const ui = { ...definition, config: { autoHideDelay: 9000 },
        stateMgr: { currentState: 1, currentSubState: "idle",
            setSystemState(state) { this.currentState = state; },
            updateAssistantStatus(status) { this.currentSubState = status; } },
        chatBubble: { show: mock.fn(), startStream: mock.fn(), appendStreamChunk: mock.fn(), finishStream: mock.fn() },
        cameraMgr: { isActive: false },
        hideAllPopups: mock.fn(),
        bottomWave: { setAmplitude: mock.fn() },
        mediaPlayer: { update: mock.fn() },
        socketClient: { send: mock.fn() }
    };
    return { ui, fireTimers: () => { for (const fn of [...timers.values()]) fn(); timers.clear(); } };
}

test("SocketClient forwards a subState-only packet without inventing system sleep", () => {
    const onState = mock.fn();
    const { send } = socketHarness({ onState });
    send({ subState: "idle" });
    assert.equal(onState.mock.calls.length, 1);
    assert.deepEqual(Array.from(onState.mock.calls[0].arguments).slice(0, 3), [null, null, "idle"]);
});

test("SocketClient dispatches TTS lifecycle actions and retires old request IDs", () => {
    const onAction = mock.fn();
    const onRequest = mock.fn();
    const { send } = socketHarness({ onAction, onRequest });
    send({ request_id: "A", action: "TTS_STARTED", speech_id: "a" });
    send({ request_id: "B", action: "TTS_STARTED", speech_id: "b" });
    send({ request_id: "A", action: "TTS_FINISHED", speech_id: "a" });
    send({ request_id: "B", action: "TTS_ERROR", speech_id: "b" });
    assert.deepEqual(onAction.mock.calls.map((c) => c.arguments[0].action),
        ["TTS_STARTED", "TTS_STARTED", "TTS_ERROR"]);
    assert.equal(onRequest.mock.calls.length, 2);
});

test("reconnect resets request history and still accepts state snapshots", () => {
    const onState = mock.fn();
    const { client, send } = socketHarness({ onState });
    send({ request_id: "A", state: 1, subState: "speaking", speech_id: "a" });
    send({ request_id: "B", state: 1, subState: "idle" });
    client.socket.onopen();
    send({ request_id: "A", state: 1, subState: "speaking", speech_id: "a" });
    assert.equal(onState.mock.calls.length, 3);
    assert.equal(onState.mock.calls[2].arguments[3].speech_id, "a");
});

for (const text of ["Chào bạn.", "Câu trả lời dài. ".repeat(100)]) {
    test(`popup timeout leaves audio/music state alone (${text.length} characters)`, () => {
        const { ui, fireTimers } = moduleHarness();
        ui.handleNluAction({ action: "NONE", response_text: text });
        ui.handleNluAction({ action: "TTS_STARTED", speech_id: "s" });
        fireTimers();
        assert.equal(ui.stateMgr.currentSubState, "speaking");
        assert.equal(ui.mediaPlayer.update.mock.calls.length, 0);
        ui.handleNluAction({ action: "TTS_FINISHED", speech_id: "s", subState: "idle" });
        assert.equal(ui.stateMgr.currentSubState, "idle");
        assert.equal(ui.mediaPlayer.update.mock.calls.length, 0);
    });
}

test("stream producer finish never declares audio finished", () => {
    const { ui, fireTimers } = moduleHarness();
    ui.handleNluAction({ action: "STREAM_START" });
    ui.handleNluAction({ action: "TTS_STARTED", speech_id: "s" });
    ui.handleNluAction({ action: "STREAM_CHUNK", chunk: "Đang kể." });
    ui.handleNluAction({ action: "STREAM_FINISH" });
    fireTimers();
    assert.equal(ui.stateMgr.currentSubState, "speaking");
    assert.equal(ui.mediaPlayer.update.mock.calls.length, 0);
});

test("disabled TTS and later text chunks leave the assistant idle", () => {
    const { ui } = moduleHarness();
    ui.handleNluAction({ action: "STREAM_START" });
    ui.handleNluAction({ action: "TTS_STARTED", speech_id: "s" });
    ui.handleNluAction({ action: "TTS_FINISHED", speech_id: "s", status: "skipped" });
    ui.handleNluAction({ action: "STREAM_CHUNK", chunk: "Nội dung tiếp theo." });
    assert.equal(ui.stateMgr.currentSubState, "idle");
});

test("stale speech finish within the same request cannot idle newer speech", () => {
    const { ui } = moduleHarness();
    ui.handleNluAction({ action: "TTS_STARTED", speech_id: "a" });
    ui.handleNluAction({ action: "TTS_STARTED", speech_id: "b" });
    ui.handleNluAction({ action: "TTS_FINISHED", speech_id: "a" });
    assert.equal(ui.stateMgr.currentSubState, "speaking");
    assert.equal(ui.mediaPlayer.update.mock.calls.length, 0);
    ui.handleNluAction({ action: "TTS_ERROR", speech_id: "b", subState: "idle" });
    assert.equal(ui.stateMgr.currentSubState, "idle");
    assert.equal(ui.mediaPlayer.update.mock.calls.length, 0);
});

test("barge-in waits for backend stop acknowledgement and accepts backend media state", () => {
    const { ui } = moduleHarness();
    ui.handleNluAction({ action: "TTS_STARTED", speech_id: "a" });
    ui.triggerBargeIn();
    assert.equal(ui.stateMgr.currentSubState, "idle");
    assert.equal(ui.socketClient.send.mock.calls[0].arguments[0].action, "STOP_SPEAKING");
    assert.equal(ui.mediaPlayer.update.mock.calls.length, 0);
    ui.handleNluAction({ action: "STREAM_CHUNK", chunk: "cũ" });
    assert.equal(ui.chatBubble.appendStreamChunk.mock.calls.length, 0);
    ui.handleNluAction({ action: "STOP_SPEAKING" });
    assert.equal(ui.mediaPlayer.update.mock.calls.length, 0);
    assert.equal(ui._awaitingStop, false);
    ui.handleNluAction({ action: "MEDIA_STATE", state: "playing" });
    assert.equal(ui.mediaPlayer.update.mock.calls[0].arguments[0].state, "playing");
});

test("TTS completion travels through real SocketClient dispatch to the UI", () => {
    const { ui } = moduleHarness();
    const { send } = socketHarness({ onAction: (data) => ui.handleNluAction(data) });
    send({ action: "TTS_STARTED", speech_id: "s", request_id: "r" });
    send({ action: "TTS_FINISHED", speech_id: "s", request_id: "r", subState: "idle" });
    assert.equal(ui.stateMgr.currentSubState, "idle");
    assert.equal(ui._ttsSpeaking, false);
    assert.equal(ui.mediaPlayer.update.mock.calls.length, 0);
});

test("outgoing messages carry request ownership and preserve explicit older IDs", () => {
    const { client, send } = socketHarness({});
    client.socket.send = mock.fn();
    send({ action: "THINK", request_id: "B" });
    client.send({ action: "STOP_SPEAKING" });
    client.send({ action: "CLIENT_VISION_FRAME", request_id: "A" });
    const packets = client.socket.send.mock.calls.map((call) => JSON.parse(call.arguments[0]));
    assert.equal(packets[0].request_id, "B");
    assert.equal(packets[1].request_id, "A");
});

for (const mode of ["vision", "photo"]) {
    test(`late ${mode} preview completion cannot change the next request`, async () => {
        const { ui, fireTimers } = moduleHarness();
        let resolve;
        ui.cameraMgr.startPreview = () => new Promise((done) => { resolve = done; });
        ui.socketClient.activeRequestId = "A";
        const pending = mode === "vision"
            ? ui.startVisionScanSequence({ request_id: "A" })
            : ui.openPhotoModePreview({ request_id: "A" });
        ui.socketClient.activeRequestId = "B";
        resolve(true);
        await pending;
        fireTimers();
        assert.equal(ui.stateMgr.currentSubState, "idle");
        assert.equal(ui._isPhotoModeWaiting, false);
        assert.equal(ui.socketClient.send.mock.calls.length, 0);
    });
}


test("camera preview UI and IDLE cannot finish active TTS or resume music", async () => {
    const { ui } = moduleHarness();
    ui.cameraMgr.startPreview = async () => true;
    ui.cameraMgr.setPosingHintVisible = mock.fn();
    ui.socketClient.activeRequestId = "A";
    ui.handleNluAction({ action: "TTS_STARTED", speech_id: "s" });
    await ui.openPhotoModePreview({ request_id: "A" });
    assert.equal(ui.stateMgr.currentSubState, "speaking");
    ui.handleNluAction({ action: "IDLE" });
    assert.equal(ui.stateMgr.currentSubState, "speaking");
    assert.equal(ui.mediaPlayer.update.mock.calls.length, 0);
});

test('request deadline failure resets the active UI and stale failure cannot interrupt the next request', () => {
    const { ui } = moduleHarness();
    const { send } = socketHarness({ onAction: (data) => ui.handleNluAction(data) });
    send({ request_id: 'A', action: 'TTS_STARTED', speech_id: 'a' });
    send({ request_id: 'B', action: 'TTS_STARTED', speech_id: 'b' });
    send({ request_id: 'A', action: 'REQUEST_FAILED', response_text: 'old' });
    assert.equal(ui.stateMgr.currentSubState, 'speaking');
    send({ request_id: 'B', action: 'REQUEST_FAILED', response_text: 'timeout' });
    assert.equal(ui.stateMgr.currentSubState, 'idle');
    assert.equal(ui._ttsSpeaking, false);
    assert.equal(ui.chatBubble.show.mock.calls.at(-1).arguments[0], 'timeout');
});

test("music command feedback clears thinking without overriding the reported playback state", () => {
    const { ui } = moduleHarness();
    ui.stateMgr.currentSubState = "thinking";
    ui.handleNluAction({ action: "MEDIA_STATE", state: "paused" });
    ui.handleNluAction({ action: "PLAY_MEDIA", response_text: "Đã tạm dừng nhạc." });
    assert.equal(ui.stateMgr.currentSubState, "idle");
    assert.equal(ui.mediaPlayer.update.mock.calls.length, 1);
    assert.equal(ui.mediaPlayer.update.mock.calls[0].arguments[0].state, "paused");
});
