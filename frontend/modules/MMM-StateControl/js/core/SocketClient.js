/**
 * ====================================================================
 *   SOCKET CLIENT (WEBSOCKET REALTIME DISPATCHER)
 *   Quản lý kết nối WebSocket với backend Python, tự động kết nối lại (auto-reconnect),
 *   phân loại và điều phối các gói tin Action, Amplitude, State.
 * ====================================================================
 */
class SocketClient {
    constructor(url = "ws://localhost:8085", callbacks = {}) {
        this.url = url;
        this.callbacks = callbacks;
        this.socket = null;
        this.reconnectTimer = null;
        this.isExplicitClose = false;
        this.activeRequestId = null;
        this.retiredRequestIds = new Set();
        this.uiAcknowledged = new Set();
        this.messageSequence = 0;
    }

    connect() {
        const self = this;
        this.isExplicitClose = false;

        try {
            const socket = new WebSocket(this.url);
            this.socket = socket;

            socket.onopen = function () {
                if (typeof Log !== "undefined") {
                    Log.info("[SocketClient] Kết nối WebSocket Backend thành công tại: " + self.url);
                }
                self.lastSequence = 0;
                self.uiAcknowledged.clear();
                if (self.callbacks.token) socket.send(JSON.stringify({ version: 1, action: "AUTH", token: self.callbacks.token }));
                self.activeRequestId = null;
                self.retiredRequestIds.clear();
                if (self.callbacks.onOpen) self.callbacks.onOpen();
            };

            socket.onmessage = function (event) {
                try {
                    const data = JSON.parse(event.data);
                    if (data.version !== undefined && data.version !== 1) return;
                    if (data.seq && data.seq <= (self.lastSequence || 0)) return;
                    if (data.seq) self.lastSequence = data.seq;
                    if (["ACK", "PROTOCOL_ERROR", "COMMAND_ERROR"].includes(data.action)) {
                        if (self.callbacks.onProtocol) self.callbacks.onProtocol(data);
                        return;
                    }
                    if (data.client_id) self.clientId = data.client_id;
                    if (data.request_id && data.request_id !== self.activeRequestId) {
                        if (self.retiredRequestIds.has(data.request_id)) return;
                        if (self.activeRequestId) self.retiredRequestIds.add(self.activeRequestId);
                        // Keep memory bounded; backend also rejects obsolete requests.
                        if (self.retiredRequestIds.size > 64) {
                            self.retiredRequestIds.delete(self.retiredRequestIds.values().next().value);
                        }
                        self.activeRequestId = data.request_id;
                        if (self.callbacks.onRequest) self.callbacks.onRequest(data.request_id);
                    }

                    // 1. Gói tin biên độ âm thanh RMS thời gian thực
                    if (data.type === "amplitude" || typeof data.amplitude !== "undefined") {
                        const val = data.value !== undefined ? data.value : data.amplitude;
                        if (self.callbacks.onAmplitude) self.callbacks.onAmplitude(val, data);
                        return;
                    }

                    const acknowledge = () => {
                        if (!data.seq || data.snapshot || !data.request_id) return;
                        const resultActions = ["NONE", "SEARCH", "VISION_RESULT", "PHOTO_CAPTURED", "PLAY_MEDIA",
                            "SMART_HOME", "SHOW_WEATHER", "GET_CALENDAR", "STREAM_CHUNK"];
                        const phase = resultActions.includes(data.action) ? "result" : "feedback";
                        const key = data.request_id + ":" + phase;
                        if (self.uiAcknowledged.has(key)) return;
                        self.uiAcknowledged.add(key);
                        if (self.uiAcknowledged.size > 128) self.uiAcknowledged.delete(self.uiAcknowledged.values().next().value);
                        const applied = () => self.send({ action: "UI_APPLIED", seq: data.seq, phase });
                        if (typeof requestAnimationFrame === "function") requestAnimationFrame(applied);
                        else setTimeout(applied, 0);
                    };

                    // 2. Gói tin Action theo NLU Router (10 ACTIONS)
                    if (data.action) {
                        if (self.callbacks.onAction) self.callbacks.onAction(data);
                        acknowledge();
                        return;
                    }

                    // 3. Gói tin State (0: Sleep, 1: Active)
                    if (typeof data.state !== "undefined" || data.subState || data.sub_state) {
                        const stateNum = data.state !== undefined ? Number(data.state) : null;
                        const subState = data.subState || data.sub_state || null;
                        const text = data.text || null;
                        if (self.callbacks.onState) self.callbacks.onState(stateNum, text, subState, data);
                        acknowledge();
                    }
                } catch (e) {
                    if (typeof Log !== "undefined") {
                        Log.error("[SocketClient] Lỗi phân tích cú pháp WebSocket JSON:", e);
                    }
                }
            };

            socket.onclose = function () {
                if (typeof Log !== "undefined") {
                    Log.warn("[SocketClient] Mất kết nối WebSocket. Thử kết nối lại sau 3s...");
                }
                if (self.callbacks.onClose) self.callbacks.onClose();

                if (!self.isExplicitClose) {
                    clearTimeout(self.reconnectTimer);
                    self.reconnectTimer = setTimeout(function () {
                        self.connect();
                    }, 3000);
                }
            };

            socket.onerror = function (error) {
                if (typeof Log !== "undefined") {
                    Log.error("[SocketClient] WebSocket Error:", error);
                }
                if (self.callbacks.onError) self.callbacks.onError(error);
            };
        } catch (err) {
            if (typeof Log !== "undefined") {
                Log.error("[SocketClient] Ngoại lệ khi tạo WebSocket:", err);
            }
        }
    }

    send(payload) {
        if (this.socket && this.socket.readyState === WebSocket.OPEN) {
            try {
                const message = { version: 1, ...payload };
                if (message.action !== "UI_APPLIED" && !message.message_id) {
                    message.message_id = (this.clientId || "client") + ":" + (++this.messageSequence);
                }
                if (this.activeRequestId && message.request_id === undefined) {
                    message.request_id = this.activeRequestId;
                }
                this.socket.send(JSON.stringify(message));
                return true;
            } catch (err) {
                if (typeof Log !== "undefined") {
                    Log.error("[SocketClient] Lỗi gửi tin nhắn qua WebSocket:", err);
                }
                return false;
            }
        } else {
            if (typeof Log !== "undefined") {
                Log.warn("[SocketClient] WebSocket chưa mở, không thể gửi tin nhắn.");
            }
            return false;
        }
    }

    close() {
        this.isExplicitClose = true;
        clearTimeout(this.reconnectTimer);
        if (this.socket) {
            this.socket.close();
            this.socket = null;
        }
    }
}

if (typeof window !== "undefined") {
    window.SocketClient = SocketClient;
}
