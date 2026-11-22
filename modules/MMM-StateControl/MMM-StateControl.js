/**
 * ====================================================================
 *                 MMM-StateControl (MagicMirror2)
 *                 BỐ CỤC KHÔNG GIAN NLU ROUTER (MODULAR ORCHESTRATOR)
 * ====================================================================
 * - State 0: Sleep / Standby (Màn hình tắt đen, ẩn toàn bộ widget)
 * - State 1: Active Display:
 *     + MODULE TĨNH (Cố định ở 4 góc):
 *         [TOP_LEFT]     : Đồng hồ số & Thứ Ngày (clock) -> GET_TIME, GET_DATE
 *         [TOP_RIGHT]    : Thời tiết hiện tại (weather)   -> SHOW_WEATHER
 *         [BOTTOM_LEFT]  : Lịch trình cá nhân (calendar) -> GET_CALENDAR
 *         [BOTTOM_RIGHT] : Trình phát nhạc mini (PLAY_MEDIA) & Trạng thái SmartHome (SMART_HOME)
 *     + MODULE ĐỘNG:
 *         [MIDDLE_CENTER]: Khu vực hiển thị tương tác (Popup / Overlay khi có voice action):
 *             • NONE          : Bong bóng phụ AI hội thoại (response_text)
 *             • SEARCH (img)  : Popup ảnh toàn màn hình / modal web image
 *             • SEARCH (cam)  : Phân tích đồ vật + Vision tag
 *             • TAKE_PHOTO    : Đếm ngược 3-2-1 + Xem trước ảnh vừa chụp
 *         [BOTTOM_BAR]   : Thanh trạng thái trợ lý: [Đang nghe...] / [Volume] (SYSTEM)
 * ====================================================================
 */

Module.register("MMM-StateControl", {
    defaults: {
        websocketUrl: "ws://localhost:8085",
        backendToken: "",
        performanceMode: false,
        waveMaxFps: 30,
        mediaHttpUrl: null, // Optional public HTTP base for the music proxy.
        animationSpeed: 400,
        enableChime: true,
        enableTypewriter: true,
        autoHideDelay: 9000,
        assistantName: "Trợ lý AI",
        autoResumeMusicAfterVoice: false // true: Tự phát lại nhạc sau khi AI xong | false: Tạm dừng hẳn để mic yên tĩnh
    },

    // Sub-components & Helpers
    audioSynth: null,
    cameraMgr: null,
    photoGesture: null,
    socketClient: null,
    stateMgr: null,
    chatBubble: null,
    knowledgeCard: null,
    visionPopup: null,
    photoPreview: null,
    mediaPlayer: null,
    smartHome: null,
    scheduleWidget: null,
    bottomWave: null,

    // UI Element References
    masterContainerEl: null,
    volumeBarEl: null,
    volumeValEl: null,

    // Camera Flow State & Timers
    _isPhotoModeWaiting: false,
    _countdownInterval: null,
    _autoHideTimer: null,
    _ttsSpeaking: false,
    _activeSpeechId: null,
    _awaitingStop: false,
    _photoSessionId: null,
    _photoState: null,

    getHeader: function () {
        return "";
    },

    getStyles: function () {
        const resolve = (p) => (this.file ? this.file(p) : `modules/MMM-StateControl/${p}`);
        return [
            resolve("css/base.css"),
            resolve("css/camera.css"),
            resolve("css/popups.css"),
            resolve("css/widgets.css"),
            resolve("css/bottom-bar.css")
        ];
    },

    getScripts: function () {
        const resolve = (p) => (this.file ? this.file(p) : `modules/MMM-StateControl/${p}`);
        return [
            resolve("js/audio/SiriWaveVisualizer.js"),
            resolve("js/audio/AudioSynthesizer.js"),
            resolve("js/camera/CameraManager.js"),
            resolve("js/camera/PhotoGestureController.js"),
            resolve("js/core/SocketClient.js"),
            resolve("js/core/StateManager.js"),
            resolve("js/components/ChatBubble.js"),
            resolve("js/components/KnowledgeCard.js"),
            resolve("js/components/VisionPopup.js"),
            resolve("js/components/PhotoPreview.js"),
            resolve("js/components/MediaPlayerWidget.js"),
            resolve("js/components/SmartHomeWidget.js"),
            resolve("js/components/ScheduleWidget.js")
        ];
    },

    start: function () {
        Log.info("[MMM-StateControl] Khởi tạo Orchestrator MMM-StateControl...");

        // Khởi tạo các module con
        this.audioSynth = new AudioSynthesizer(this.config.enableChime);
        this.cameraMgr = new CameraManager();
        this.chatBubble = new ChatBubble({
            assistantName: this.config.assistantName,
            enableTypewriter: this.config.enableTypewriter
        });
        this.knowledgeCard = new KnowledgeCard();
        this.visionPopup = new VisionPopup();
        this.photoPreview = new PhotoPreview();
        this.mediaPlayer = new MediaPlayerWidget({ ...this.config,
            onPlayback: (data) => { if (this.socketClient) this.socketClient.send(data); }
        });
        this.smartHome = new SmartHomeWidget();
        this.scheduleWidget = new ScheduleWidget();
        this.stateMgr = new StateManager(this, {
            animationSpeed: this.config.animationSpeed
        });
    },

    notificationReceived: function (notification) {
        if (notification !== "DOM_OBJECTS_CREATED") return;

        // Binds DOM elements vào các component tương ứng
        this.masterContainerEl = document.getElementById("nlu-mirror-container");
        this.volumeBarEl = document.getElementById("nlu-bottom-volume-bar");
        this.volumeValEl = document.getElementById("nlu-bottom-volume-val");

        this.cameraMgr.bindDom();
        this.chatBubble.bindDom();
        this.knowledgeCard.bindDom();
        this.visionPopup.bindDom();
        this.photoPreview.bindDom();
        this.mediaPlayer.bindDom();
        this.smartHome.bindDom();
        this.scheduleWidget.bindDom();

        // Gắn cố định container vào body để điều phối toàn màn hình
        if (this.masterContainerEl && this.masterContainerEl.parentNode !== document.body) {
            document.body.appendChild(this.masterContainerEl);
        }

        // Khởi tạo Siri Wave Canvas ở bottom bar
        const waveHolder = document.getElementById("nlu-bottom-wave-holder");
        if (waveHolder && typeof BottomBarSiriWave !== "undefined") {
            this.bottomWave = new BottomBarSiriWave(waveHolder, { width: 380, height: 55, maxFps: this.config.waveMaxFps });

        }

        // Binds StateManager và kích hoạt trạng thái mặc định: State 0 (Sleep)
        this.stateMgr.bindDom({
            masterContainerEl: this.masterContainerEl,
            bottomBarZoneEl: document.getElementById("nlu-bottom-bar-zone"),
            statusTextEl: document.getElementById("nlu-bottom-status-text"),
            bottomWave: this.bottomWave
        });
        this.stateMgr.setSystemState(0);

        // Khởi tạo WebSocket kết nối Backend
        const self = this;
        this.socketClient = new SocketClient(this.config.websocketUrl, {
            token: this.config.backendToken || "",
            onAmplitude: (val, data) => {
                if (self._awaitingStop) return;
                if (data.speech_id && data.speech_id !== self._activeSpeechId) return;
                self.handleAmplitude(val);
            },
            onAction: (data) => self.handleNluAction(data),
            onRequest: () => {
                self.clearAutoHideTimer();
                self._ttsSpeaking = false;
                self._activeSpeechId = null;
                self._awaitingStop = false;
            },
            onClose: () => {
                self.clearAutoHideTimer();
                self.cancelPhotoMode();
                self._photoSessionId = null;
            },
            onState: (stateNum, text, subState, data) => {
                if (data.calendar) self.sendNotification("MIRROR_CALENDAR_SYNC", data.calendar);
                if (data.smart_home) self.smartHome.update(data.smart_home);
                if (data.media) self.mediaPlayer.restoreSnapshot(data.media);
                if (data.photo) {
                    self._photoSessionId = data.photo.photo_session_id;
                    self._photoState = data.photo.photo_state;
                    if (data.photo.result) {
                        const photo = data.photo.result;
                        self.photoPreview.showCaptured(photo.image_url, photo.filename, photo.photo_url, photo.qr_url, photo);
                    }
                }
                if (data.speech_id !== undefined) self._activeSpeechId = data.speech_id;
                if (subState) self._ttsSpeaking = subState === "speaking";
                if (data.job && data.job.presentation) self.chatBubble.restoreSnapshot(data.job.presentation);
                self.stateMgr.setSystemState(stateNum === null ? self.stateMgr.currentState : stateNum, text, subState, (targetState) => {
                    if (targetState === 0) {
                        self.hideAllPopups();
                        self.mediaPlayer.stop();
                        if (self.scheduleWidget) self.scheduleWidget.hide();
                    }
                });
            }
        });
        this.socketClient.connect();

        // Thiết lập sự kiện tương tác cắt lời trợ lý (UI & Keyboard Barge-in)
        if (this.chatBubble && this.chatBubble.bubbleEl) {
            this.chatBubble.bubbleEl.addEventListener("click", () => {
                if (["thinking", "speaking"].includes(self.stateMgr.currentSubState)) {
                    self.triggerBargeIn();
                }
            });
        }

        const bottomBarEl = document.getElementById("nlu-bottom-bar-zone");
        if (bottomBarEl) {
            bottomBarEl.addEventListener("click", () => {
                if (["thinking", "speaking"].includes(self.stateMgr.currentSubState)) {
                    self.triggerBargeIn();
                }
            });
        }

        window.addEventListener("keydown", (e) => {
            if (["Escape", "KeyS", "KeyX"].includes(e.code) || e.key === "Escape" || e.key === "s" || e.key === "x") {
                if (["thinking", "speaking"].includes(self.stateMgr.currentSubState)) {
                    self.triggerBargeIn();
                }
            }
        });
    },

    triggerBargeIn: function () {
        Log.info("[MMM-StateControl] Kích hoạt cắt lời trợ lý (Barge-in / Stop Speaking)...");
        this._awaitingStop = true;
        this._ttsSpeaking = false;
        this._activeSpeechId = null;
        this.clearAutoHideTimer();
        if (this.socketClient) {
            this.socketClient.send({ action: "STOP_SPEAKING" });
        }
        this.hideAllPopups();
        this.stateMgr.updateAssistantStatus("idle");
        if (this.bottomWave) {
            this.bottomWave.setAmplitude(0.0);
        }
    },

    handleAmplitude: function (value) {
        if (this.stateMgr.currentState !== 1) return;
        const val = Math.max(0.0, Math.min(1.0, Number(value) || 0));

        if (this.bottomWave) {
            this.bottomWave.setAmplitude(val);
        }

        if (this.volumeBarEl) {
            const pct = Math.round(val * 100);
            this.volumeBarEl.style.width = Math.max(8, pct) + "%";
            if (this.volumeValEl) {
                this.volumeValEl.textContent = pct + "%";
            }
        }

        if (this.stateMgr.currentSubState === "listening" && val > 0.06) {
            this.stateMgr.updateAssistantStatus("user_speaking");
        }
    },

    /**
     * XỬ LÝ 10 ACTIONS NLU ROUTER
     */
    handleNluAction: function (data) {
        const action = (data.action || "").toUpperCase();
        if (action === "CALENDAR_SYNC") {
            this.sendNotification("MIRROR_CALENDAR_SYNC", data.calendar);
            return;
        }
        if (action === 'REQUEST_FAILED') {
            this._ttsSpeaking = false;
            this._activeSpeechId = null;
            this._awaitingStop = false;
            this.clearAutoHideTimer();
            this.hideAllPopups();
            this.chatBubble.show(data.response_text || 'Chưa thể xử lý yêu cầu.');
            this.stateMgr.updateAssistantStatus('idle');
            if (this.mediaPlayer) this.mediaPlayer.resumeAfterVoice();
            return;
        }
        if (action === "OPEN_PHOTO_PREVIEW") {
            this._photoSessionId = data.photo_session_id;
            this._photoState = "opening";
            if (data.owner_client_id && data.owner_client_id !== this.socketClient.clientId) return;
        }
        if (["START_PHOTO_COUNTDOWN", "PHOTO_STATE", "PHOTO_CAPTURED", "PHOTO_FAILED", "CANCEL_PHOTO", "PHOTO_SHARE_READY"].includes(action)
            && data.photo_session_id && data.photo_session_id !== this._photoSessionId) return;
        if (action === "START_PHOTO_COUNTDOWN" && data.owner_client_id !== this.socketClient.clientId) return;
        if (action === "PHOTO_STATE") {
            this._photoState = data.photo_state;
            if (this.photoGesture && !["opening", "previewing", "counting_down"].includes(data.photo_state)) this.photoGesture.stop();
            return;
        }
        if (action === "PHOTO_GESTURE_RESULT") {
            if (this.photoGesture) this.photoGesture.handleResult(data);
            return;
        }
        if (action === "PHOTO_SHARE_READY") {
            this.photoPreview.updateSharing(data);
            if (this.photoPreview.popupEl && this.photoPreview.popupEl.classList.contains("visible")) {
                this.startAutoHideTimer(14000);
            }
            return;
        }
        if (action === "PHOTO_FAILED") {
            this.cancelPhotoMode();
            this._photoState = "failed";
            this.chatBubble.show(data.response_text || "Không lưu được ảnh.");
            this.startAutoHideTimer(8000);
            return;
        }
        if (this._awaitingStop && !["STOP_SPEAKING", "INTERRUPT"].includes(action)) return;

        if (action === "TTS_STARTED") {
            this._ttsSpeaking = true;
            this._activeSpeechId = data.speech_id;
            if (this.stateMgr.currentState !== 1) this.stateMgr.setSystemState(1);
            this.stateMgr.updateAssistantStatus("speaking");
            if (this.mediaPlayer) this.mediaPlayer.pauseForVoice();
            return;
        }
        if (action === "TTS_FINISHED" || action === "TTS_ERROR") {
            if (data.speech_id !== this._activeSpeechId) return;
            this._ttsSpeaking = false;
            this._activeSpeechId = null;
            this.stateMgr.updateAssistantStatus(data.subState || "idle");
            if (this.bottomWave) this.bottomWave.setAmplitude(0);
            if (this.mediaPlayer) this.mediaPlayer.resumeAfterVoice();
            return;
        }

        if (action === "STOP_SPEAKING" || action === "INTERRUPT") {
            this._awaitingStop = false;
            this._ttsSpeaking = false;
            this._activeSpeechId = null;
            this.clearAutoHideTimer();
            this.hideAllPopups();
            this.stateMgr.updateAssistantStatus("idle");
            if (this.bottomWave) {
                this.bottomWave.setAmplitude(0.0);
            }
            if (this.mediaPlayer) {
                this.mediaPlayer.resumeAfterVoice();
            }
            return;
        }

        if (action === "STREAM_START") {
            this.hideAllPopups();
            this.chatBubble.startStream();
            this.stateMgr.updateAssistantStatus(this._ttsSpeaking ? "speaking" : "idle");
            return;
        } else if (action === "STREAM_CHUNK") {
            this.chatBubble.appendStreamChunk(data.chunk || data.text || "");
            this.stateMgr.updateAssistantStatus(this._ttsSpeaking ? "speaking" : "idle");
            return;
        } else if (action === "STREAM_FINISH") {
            this.chatBubble.finishStream();
            const delay = this.config.autoHideDelay || 14000;
            this.startAutoHideTimer(delay);
            return;
        }

        // Luôn chuyển sang State 1 khi có tương tác người dùng
        if (this.stateMgr.currentState !== 1) {
            this.stateMgr.setSystemState(1);
        }

        if (action === "NONE" || action === "SPEAK" || action === "CHAT") {
            const text = data.response_text || data.text || "Tôi có thể giúp gì cho bạn?";
            // Khi camera đang mở chờ tạo dáng hoặc đang đếm ngược: hiển thị vào status bar, KHÔNG tắt camera!
            if (this.cameraMgr.isActive || this._isPhotoModeWaiting || this._countdownInterval) {
                this.stateMgr.updateAssistantStatus(this._ttsSpeaking ? "speaking" : "idle", text);
                return;
            }
            this.hideAllPopups();
            this.chatBubble.show(text);
            this.stateMgr.updateAssistantStatus(this._ttsSpeaking ? "speaking" : "idle");

            // Câu thoại ngắn (< 50 ký tự) như xác nhận đơn giản: 4.5s là vừa đủ; câu dài mới giữ 8s
            const delay = (text.length < 50) ? 4500 : (this.config.autoHideDelay || 8000);
            this.startAutoHideTimer(delay);

        } else if (action === "SEARCH") {
            const target = (data.target || "web_image").toLowerCase();
            if (target === "web_image" || target === "image") {
                this.hideAllPopups();
                if (data.status === "unavailable") {
                    this.chatBubble.show(data.response_text || "Không tìm thấy ảnh phù hợp.");
                } else {
                    this.knowledgeCard.show(data);
                }
                this.stateMgr.updateAssistantStatus(this._ttsSpeaking ? "speaking" : "idle");
                this.startAutoHideTimer(16000);
            } else if (target === "camera" || target === "vision" || target === "object") {
                this.startVisionScanSequence(data);
            }

        } else if (action === "VISION_RESULT") {
            this.hideAllPopups();
            this.visionPopup.show(data);
            this.stateMgr.updateAssistantStatus(this._ttsSpeaking ? "speaking" : "idle", "👁️ Đã nhận diện vật thể");
            this.startAutoHideTimer(11000);

        } else if (action === "OPEN_PHOTO_PREVIEW") {
            this.openPhotoModePreview(data);

        } else if (action === "START_PHOTO_COUNTDOWN") {
            const countdown = data.countdown || 3;
            this.startPhotoCountdownSequence(countdown);

        } else if (action === "CANCEL_PHOTO") {
            this.cancelPhotoMode();

        } else if (action === "TAKE_PHOTO") {
            if (data.immediate) {
                const countdown = data.countdown || 3;
                this.startPhotoCountdownSequence(countdown);
            } else {
                this.openPhotoModePreview(data);
            }

        } else if (action === "PHOTO_CAPTURED") {
            this._photoState = "completed";
            this.photoPreview.showCaptured(data.image_url, data.filename,
                data.share_status ? data.photo_url : (data.photo_url || data.raw_photo_url), data.qr_url, data);
            this.stateMgr.updateAssistantStatus(this._ttsSpeaking ? "speaking" : "idle", "Ảnh đã được lưu.");
            this.startAutoHideTimer(data.share_status === "uploading" ? 30000 : 14000);

        } else if (action === "PLAY_MEDIA") {
            this.mediaPlayer.update(data);
            if (data.response_text) {
                this.chatBubble.show(data.response_text);
                this.stateMgr.updateAssistantStatus(this._ttsSpeaking ? "speaking" : "idle");
                // Câu lệnh điều khiển nhạc đơn giản: Ẩn bong bóng nhanh sau 4 giây
                this.startAutoHideTimer(4000);
            }

        } else if (action === "SMART_HOME") {
            this.smartHome.update(data);
            if (data.response_text) {
                this.chatBubble.show(data.response_text);
                this.stateMgr.updateAssistantStatus(this._ttsSpeaking ? "speaking" : "idle");
                // Câu lệnh điều khiển nhà thông minh đơn giản: Ẩn bong bóng nhanh sau 4 giây
                this.startAutoHideTimer(4000);
            }

        } else if (action === "GET_CALENDAR") {
            this.hideAllPopups();
            this.scheduleWidget.update(data);
            if (data.response_text) {
                this.chatBubble.show(data.response_text);
                this.stateMgr.updateAssistantStatus(this._ttsSpeaking ? "speaking" : "idle");
                this.startAutoHideTimer(14000);
            }

        } else if (action === "WAKEWORD_TRIGGERED") {
            this._ttsSpeaking = false;
            this._activeSpeechId = null;
            this.clearAutoHideTimer();
            if (this.mediaPlayer) this.mediaPlayer.pauseForVoice();

        } else if (action === "LISTEN" || action === "LISTENING") {
            this.clearAutoHideTimer();
            if (!this.cameraMgr.isActive && !this._isPhotoModeWaiting && !this._countdownInterval) {
                this.hideAllPopups();
            }
            if (this.mediaPlayer) this.mediaPlayer.pauseForVoice();
            this.stateMgr.updateAssistantStatus("listening", data.text || "Đang lắng nghe...");
            this.audioSynth.playWakeChime();

        } else if (action === "THINK" || action === "THINKING") {
            this.clearAutoHideTimer();
            if (this.mediaPlayer) this.mediaPlayer.pauseForVoice();
            this.stateMgr.updateAssistantStatus("thinking", data.text || "Đang xử lý câu hỏi...");

        } else if (action === "IDLE") {
            if (!this.cameraMgr.isActive && !this._isPhotoModeWaiting && !this._countdownInterval) {
                this.hideAllPopups();
            }
            if (!this._ttsSpeaking && this.mediaPlayer) this.mediaPlayer.resumeAfterVoice();
            this.stateMgr.updateAssistantStatus(this._ttsSpeaking ? "speaking" : "idle");

        } else if (action === "SYSTEM") {
            if (data.state !== undefined) {
                this.stateMgr.setSystemState(Number(data.state), null, null, (targetState) => {
                    if (targetState === 0) {
                        this.hideAllPopups();
                        this.mediaPlayer.stop();
                    }
                });
            }

        }
    },

    // -------------------------------------------------------------
    // CAMERA FLOWS (PHOTO PREVIEW, COUNTDOWN, VISION SCANNER)
    // -------------------------------------------------------------

    openPhotoModePreview: async function (data) {
        this.clearAutoHideTimer();
        this.hideAllPopups(true);

        const photoId = this._photoSessionId;
        const cameraStarted = await this.cameraMgr.startPreview("photo");
        if (this._awaitingStop || !photoId || photoId !== this._photoSessionId || ["cancelled", "failed"].includes(this._photoState)) return;
        this.socketClient.send({ action: "PHOTO_PREVIEW_READY", photo_session_id: photoId, success: cameraStarted });

        this._isPhotoModeWaiting = true;
        this.cameraMgr.setPosingHintVisible(cameraStarted);
        if (cameraStarted && data.gesture && typeof PhotoGestureController !== "undefined") {
            if (!this.photoGesture) {
                this.photoGesture = new PhotoGestureController(this.cameraMgr, this.socketClient, () => this._photoState);
                this.cameraMgr.onPreviewStopped = () => this.photoGesture.stop();
            }
            this.photoGesture.start(photoId, data.gesture);
            if (data.gesture.enabled) this.cameraMgr.setPosingHintVisible(false);
        }

        const textMsg = (data && (data.text || data.response_text)) || "Đang chờ tạo dáng... Nói 'Chụp ảnh' để chụp, hoặc 'Hủy' để thoát";
        this.stateMgr.updateAssistantStatus(this._ttsSpeaking ? "speaking" : "listening", textMsg);
    },

    startPhotoCountdownSequence: function (countdownSeconds) {
        const requestId = this.socketClient.activeRequestId;
        const photoId = this._photoSessionId;
        this._photoState = "counting_down";
        this.clearAutoHideTimer();
        this._isPhotoModeWaiting = false;

        let currentCount = Number(countdownSeconds) || 3;
        this.cameraMgr.showCountdown(currentCount);
        this.audioSynth.playCountdownBeep(currentCount);
        this.stateMgr.updateAssistantStatus("thinking", `📸 Chuẩn bị... Chụp sau ${currentCount}s`);

        if (this._countdownInterval) {
            clearInterval(this._countdownInterval);
        }

        this._countdownInterval = setInterval(() => {
            if (this._awaitingStop || photoId !== this._photoSessionId || ["cancelled", "failed"].includes(this._photoState)) {
                clearInterval(this._countdownInterval);
                this._countdownInterval = null;
                return;
            }
            currentCount--;
            if (currentCount > 0) {
                this.cameraMgr.showCountdown(currentCount);
                this.audioSynth.playCountdownBeep(currentCount);
                this.stateMgr.updateAssistantStatus("thinking", `📸 Tạo dáng nào! Chụp sau ${currentCount}s`);
            } else {
                clearInterval(this._countdownInterval);
                this._countdownInterval = null;

                // Phát âm thanh cơ học màn trập & chớp flash máy ảnh
                this.audioSynth.playShutterSound();
                this.cameraMgr.triggerFlash();

                this._photoState = "capturing";
                this.socketClient.send({ action: "PHOTO_CAPTURE_STARTED", photo_session_id: photoId, request_id: requestId });
                // Chụp frame trực tiếp từ camera live preview
                const capturedDataUrl = this.cameraMgr.captureFrame();

                // Đóng camera live preview
                this.cameraMgr.stopPreview();

                if (capturedDataUrl) {
                    // Gửi ảnh chụp lên backend Python để lưu vào thư mục screen_shot/
                    this.socketClient.send({
                        action: "CLIENT_PHOTO_CAPTURED",
                        request_id: requestId,
                        photo_session_id: photoId,
                        data_url: capturedDataUrl
                    });

                    this._photoState = "saving";
                    this.stateMgr.updateAssistantStatus("thinking", "📸 Đang lưu ảnh...");
                } else {
                    // Fallback sang camera cảm biến OpenCV trên backend Python
                    this.socketClient.send({
                        action: "TRIGGER_BACKEND_CAPTURE",
                        photo_session_id: photoId,
                        request_id: requestId
                    });
                    this.stateMgr.updateAssistantStatus("thinking", "📸 Đang chụp ảnh qua camera cảm biến...");
                }
            }
        }, 1000);
    },

    cancelPhotoMode: function () {
        if (this.photoGesture) this.photoGesture.stop();
        this._photoState = "cancelled";
        this.clearAutoHideTimer();
        this._isPhotoModeWaiting = false;
        if (this._countdownInterval) {
            clearInterval(this._countdownInterval);
            this._countdownInterval = null;
        }
        this.cameraMgr.stopPreview();
        this.stateMgr.updateAssistantStatus("idle", "Đã hủy chế độ chụp ảnh");
    },

    startVisionScanSequence: async function (data) {
        const requestId = data.request_id || this.socketClient.activeRequestId;
        this.hideAllPopups();

        const cameraStarted = await this.cameraMgr.startPreview("vision");
        if (this._awaitingStop || requestId !== this.socketClient.activeRequestId) return;
        this.stateMgr.updateAssistantStatus("thinking", "👁️ Đưa đồ vật vào trước gương (chụp sau 3s)...");

        const reticleLabel = document.querySelector(".reticle-label");
        if (reticleLabel) {
            reticleLabel.textContent = "ĐƯA ĐỒ VẬT VÀO VÒNG TRÒN (3s)";
        }

        // Bước trung gian sau 1.8s: Cảnh báo người dùng giữ yên để radar quét
        this._visionStepTimer = setTimeout(() => {
            if (this._awaitingStop || requestId !== this.socketClient.activeRequestId) return;
            this.stateMgr.updateAssistantStatus("thinking", "👁️ Giữ yên đồ vật... AI đang khóa mục tiêu...");
            if (reticleLabel) {
                reticleLabel.textContent = "GIỮ YÊN VẬT THỂ ĐỂ AI QUÉT...";
            }
        }, 1800);

        // Chờ 3.5 giây để người dùng kịp đưa đồ vật vào đúng khung ngắm camera trước khi chụp
        this._visionTimeout = setTimeout(() => {
            if (this._awaitingStop || requestId !== this.socketClient.activeRequestId) return;
            if (this._visionStepTimer) {
                clearTimeout(this._visionStepTimer);
                this._visionStepTimer = null;
            }
            this._visionTimeout = null;

            let capturedDataUrl = null;
            if (cameraStarted) {
                capturedDataUrl = this.cameraMgr.captureFrame();
            }

            this.cameraMgr.stopPreview();

            if (capturedDataUrl) {
                // Hiển thị khung kết quả ở MIDDLE_CENTER với ảnh vừa quét và trạng thái loading
                this.visionPopup.showLoading(capturedDataUrl);
                this.stateMgr.updateAssistantStatus("thinking", "Đang nhận diện vật thể qua Gemini Vision...");

                // Gửi frame lên backend Python để phân tích qua Gemini Vision
                this.socketClient.send({
                    action: "CLIENT_VISION_FRAME",
                    request_id: requestId,
                    data_url: capturedDataUrl
                });
            } else {
                Log.warn("[MMM-StateControl] Không thể lấy frame từ camera live feed, chuyển sang OpenCV backend.");
                this.socketClient.send({
                    action: "TRIGGER_BACKEND_VISION",
                    request_id: requestId
                });
            }
        }, 3500);
    },

    // -------------------------------------------------------------
    // POPUPS & AUTO-HIDE MANAGEMENT
    // -------------------------------------------------------------

    hideAllPopups: function (preserveCamera = false) {
        if (this._visionTimeout) {
            clearTimeout(this._visionTimeout);
            this._visionTimeout = null;
        }
        if (this._visionStepTimer) {
            clearTimeout(this._visionStepTimer);
            this._visionStepTimer = null;
        }

        this.chatBubble.hide();
        this.knowledgeCard.hide();
        this.visionPopup.hide();
        this.photoPreview.hide();
        if (this.scheduleWidget) {
            this.scheduleWidget.hide();
        }

        if (!preserveCamera) {
            if (this._countdownInterval) {
                clearInterval(this._countdownInterval);
                this._countdownInterval = null;
            }
            this._isPhotoModeWaiting = false;
            this.cameraMgr.stopPreview();
        }
    },

    startAutoHideTimer: function (customDelay) {
        this.clearAutoHideTimer();
        const delay = customDelay || this.config.autoHideDelay || 9000;
        this._autoHideTimer = setTimeout(() => {
            if (this.cameraMgr.isActive || this._isPhotoModeWaiting || this._countdownInterval) {
                return;
            }
            // Popup lifetime is independent of microphone/audio/music state.
            this.hideAllPopups();
        }, delay);
    },

    clearAutoHideTimer: function () {
        if (this._autoHideTimer) {
            clearTimeout(this._autoHideTimer);
            this._autoHideTimer = null;
        }
    },

    // -------------------------------------------------------------
    // DOM ASSEMBLY
    // -------------------------------------------------------------

    getDom: function () {
        if (!this.cameraMgr) {
            this.start();
        }

        const wrapper = document.createElement("div");
        wrapper.id = "nlu-mirror-container";
        wrapper.className = "nlu-mirror-container" + (this.config.performanceMode ? " performance-mode" : "");

        // Flash máy ảnh
        wrapper.appendChild(this.cameraMgr.createFlashDom());

        // Fullscreen Camera Overlay (Gương soi toàn màn hình)
        wrapper.appendChild(this.cameraMgr.createDom());

        // MIDDLE_CENTER ZONE (Popups tương tác)
        const middleZone = document.createElement("div");
        middleZone.id = "nlu-middle-center-zone";
        middleZone.className = "nlu-middle-center-zone";
        middleZone.appendChild(this.chatBubble.createDom());
        middleZone.appendChild(this.knowledgeCard.createDom());
        middleZone.appendChild(this.visionPopup.createDom());
        middleZone.appendChild(this.photoPreview.createDom());
        wrapper.appendChild(middleZone);

        // BOTTOM_RIGHT ZONE (Widgets phụ)
        const bottomRightZone = document.createElement("div");
        bottomRightZone.id = "nlu-bottom-right-zone";
        bottomRightZone.className = "nlu-bottom-right-zone";
        bottomRightZone.appendChild(this.mediaPlayer.createDom());
        bottomRightZone.appendChild(this.smartHome.createDom());
        bottomRightZone.appendChild(this.scheduleWidget.createDom());
        wrapper.appendChild(bottomRightZone);

        // BOTTOM_BAR ZONE (Thanh trạng thái trợ lý AI)
        const bottomBarZone = document.createElement("div");
        bottomBarZone.id = "nlu-bottom-bar-zone";
        bottomBarZone.className = "nlu-bottom-bar-zone status-idle";
        bottomBarZone.innerHTML = `
            <div class="bottom-bar-left">
                <span class="assistant-orb-pulse">✦</span>
                <span class="bottom-status-text" id="nlu-bottom-status-text">Sẵn sàng</span>
            </div>
            <div class="bottom-bar-center" id="nlu-bottom-wave-holder"></div>
            <div class="bottom-bar-right">
                <span class="volume-label">🔊 Âm lượng:</span>
                <div class="volume-meter-track">
                    <div class="volume-meter-fill" id="nlu-bottom-volume-bar" style="width: 25%;"></div>
                </div>
                <span class="volume-percent" id="nlu-bottom-volume-val">25%</span>
            </div>
        `;
        wrapper.appendChild(bottomBarZone);

        return wrapper;
    }
});
