/** Photo-only preview sampling and HUD. The backend owns the hold timer/actions. */
class PhotoGestureController {
    constructor(camera, socket, getState) {
        this.camera = camera;
        this.socket = socket;
        this.getState = getState;
        this.sequence = 0;
        this.stop();
    }

    start(sessionId, settings) {
        this.stop();
        if (!settings || !settings.enabled || !this.camera.isActive) return;
        this.sessionId = sessionId;
        this.settings = settings;
        this.running = true;
        this.createHud();
        this.tick();
    }

    createHud() {
        const root = document.createElement("div");
        root.className = "photo-gesture-hud";
        root.innerHTML = `
            <div class="gesture-hand-box" hidden>
                <span class="gesture-hand-label"></span>
            </div>
            <div class="gesture-hold-indicator" hidden role="progressbar"
                aria-valuemin="0" aria-valuemax="100" aria-label="Giữ tay để xác nhận">
                <svg viewBox="0 0 48 48" aria-hidden="true">
                    <circle class="gesture-hold-track" cx="24" cy="24" r="20"></circle>
                    <circle class="gesture-hold-arc" cx="24" cy="24" r="20" pathLength="100"></circle>
                </svg>
                <span class="gesture-hold-seconds" aria-hidden="true"></span>
            </div>`;
        this.handBox = root.querySelector(".gesture-hand-box");
        this.handLabel = root.querySelector(".gesture-hand-label");
        this.indicator = root.querySelector(".gesture-hold-indicator");
        this.arc = root.querySelector(".gesture-hold-arc");
        this.seconds = root.querySelector(".gesture-hold-seconds");
        this.hud = root;
        (this.camera.imageAreaEl || this.camera.overlayEl).appendChild(root);
        this.resetProgress();
    }

    resetProgress() {
        if (!this.hud) return;
        this.hud.dataset.region = "";
        this.handBox.hidden = true;
        this.arc.style.strokeDashoffset = "0";
        this.seconds.textContent = "";
        this.indicator.hidden = true;
        this.indicator.setAttribute("aria-valuenow", "0");
    }

    tick() {
        if (!this.running) return;
        const now = performance.now();
        const state = this.getState();
        if (!this.camera.isActive || !["opening", "previewing", "counting_down"].includes(state)) {
            this.stop();
            return;
        }
        if (this.lastResultAt && now - this.lastResultAt > this.settings.max_gap * 1000) this.resetProgress();
        if (this.inFlight && now - this.inFlight.at > 2500) {
            this.unavailable();
            return;
        }
        if (document.hidden) {
            this.resetProgress();
        } else if (!this.inFlight && state !== "opening") {
            const frame = this.camera.captureGestureFrame();
            if (frame) {
                const frameId = ++this.sequence;
                this.inFlight = { id: frameId, at: now, viewId: frame.view_id };
                if (!this.socket.send({ action: "PHOTO_GESTURE_FRAME", request_id: null,
                    photo_session_id: this.sessionId, frame_id: frameId, ...frame })) this.stop();
            }
        }
        if (this.running) this.timer = setTimeout(() => this.tick(), this.settings.interval_ms);
    }

    handleResult(data) {
        if (!this.running || data.photo_session_id !== this.sessionId || !this.inFlight
            || data.frame_id !== this.inFlight.id) return;
        const flight = this.inFlight;
        this.inFlight = null;
        if (data.status === "unavailable") { this.unavailable(); return; }
        if (data.status === "inactive") { this.stop(); return; }
        this.lastResultAt = performance.now();
        // Resize, orientation change and delayed replies must not paint stale coordinates.
        if (data.status !== "available" || this.lastResultAt - flight.at > this.settings.max_gap * 1000
            || flight.viewId !== this.camera.gestureViewId() || document.hidden) {
            this.resetProgress();
            return;
        }
        this.resetProgress();
        const detection = data.detection;
        if (detection) {
            const box = detection.box;
            if (!Array.isArray(box) || box.length !== 4 || !box.every(Number.isFinite)
                || box.some(value => value < 0 || value > 1) || box[2] <= box[0] || box[3] <= box[1]) return;
        }
        if (detection && detection.label === "palm") {
            const [x1, y1, x2, y2] = detection.box;
            Object.assign(this.handBox.style, {
                left: `${x1 * 100}%`, top: `${y1 * 100}%`,
                width: `${(x2 - x1) * 100}%`, height: `${(y2 - y1) * 100}%`
            });
            this.handLabel.textContent = Number.isFinite(detection.confidence)
                ? `palm ${Math.round(detection.confidence * 100)}%` : "palm";
            this.handBox.hidden = false;
        }
        if (detection && detection.label === "palm" && ["capture", "cancel"].includes(data.region)) {
            const [, y1, x2] = detection.box;
            // Anchor the small timer to the hand box's upper-right corner. Clamp
            // its center so the cancel indicator stays visible at every edge.
            Object.assign(this.indicator.style, {
                left: `clamp(24px, ${x2 * 100}%, calc(100% - 24px))`,
                top: `clamp(24px, ${y1 * 100}%, calc(100% - 24px))`
            });
            this.hud.dataset.region = data.region;
            const progress = Math.max(0, Math.min(1, Number(data.progress) || 0));
            const remaining = Math.max(0, Number(data.remaining) || 0);
            this.arc.style.strokeDashoffset = String(progress * 100);
            this.seconds.textContent = String(Math.ceil(remaining));
            const action = data.region === "capture" ? "chụp" : "hủy";
            this.indicator.setAttribute("aria-label", `Giữ tay để ${action}`);
            this.indicator.setAttribute("aria-valuenow", String(Math.round(progress * 100)));
            this.indicator.setAttribute("aria-valuetext", `Còn ${remaining.toFixed(1)} giây để ${action}`);
            this.indicator.hidden = false;
        }
    }

    unavailable() {
        this.stop();
    }

    stop() {
        this.running = false;
        clearTimeout(this.timer);
        this.timer = null;
        this.inFlight = null;
        this.lastResultAt = null;
        if (this.hud) this.hud.remove();
        this.hud = null;
        this.sessionId = null;
    }
}

if (typeof window !== "undefined") window.PhotoGestureController = PhotoGestureController;
