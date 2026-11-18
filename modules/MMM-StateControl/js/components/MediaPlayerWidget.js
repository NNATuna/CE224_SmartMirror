/** Music state follows the current Audio instance; stale events cannot replace it. */
class MediaPlayerWidget {
    constructor(config = {}) {
        this.widgetEl = this.titleEl = this.artistEl = this.statusEl = null;
        this.bgAudio = null;
        this._hideTimer = null;
        this._generation = 0;
        this._pausedByVoice = false;
        this._isDucked = false;
        this._targetVolume = 0.65;
        this._desired = 'stopped';
        this._playbackId = null;
        this._mediaId = null;
        this._lastReport = null;
        this.autoResumeAfterVoice = config.autoResumeMusicAfterVoice ?? false;
        this.onPlayback = config.onPlayback || null;
        this.mediaHttpUrl = config.mediaHttpUrl || null;
    }

    createDom() {
        const widget = document.createElement('div');
        widget.id = 'nlu-media-player-widget';
        widget.className = 'nlu-media-player-widget';
        widget.innerHTML = `<div class="media-icon-disc">🎵</div><div class="media-info">
            <div class="media-title" id="nlu-media-title">Chưa phát nhạc</div>
            <div class="media-artist" id="nlu-media-artist"></div>
            <div class="media-status" id="nlu-media-status">Sẵn sàng</div></div>
            <div class="media-wave-bars"><span></span><span></span><span></span><span></span></div>`;
        return widget;
    }

    bindDom() {
        this.widgetEl = document.getElementById('nlu-media-player-widget');
        this.titleEl = document.getElementById('nlu-media-title');
        this.artistEl = document.getElementById('nlu-media-artist');
        this.statusEl = document.getElementById('nlu-media-status');
    }

    _clearTimer() {
        if (this._hideTimer) clearTimeout(this._hideTimer);
        this._hideTimer = null;
    }

    _state(state, reason = null) {
        this._observed = state;
        const labels = { loading: 'Đang tải...', playing: 'Đang phát', paused: 'Tạm dừng',
            stopped: 'Đã dừng', ended: 'Đã phát xong', error: 'Không phát được âm thanh' };
        if (this.statusEl) this.statusEl.textContent = labels[state] || state;
        if (this.widgetEl) {
            if (state === 'playing') this.widgetEl.classList.add('media-playing');
            else this.widgetEl.classList.remove('media-playing');
        }
        const report = state + ':' + reason;
        if (this._playbackId && report !== this._lastReport && this.onPlayback) {
            this.onPlayback({ action: 'MEDIA_PLAYBACK', playback_id: this._playbackId,
                media_id: this._mediaId, state, reason });
        }
        this._lastReport = report;
    }

    _ensureAudio() {
        if (this.bgAudio) return this.bgAudio;
        const audio = new Audio();
        this.bgAudio = audio;
        audio.volume = this._targetVolume;
        const generation = this._generation;
        const active = () => this.bgAudio === audio && generation === this._generation;
        audio.onplaying = () => {
            if (!active()) return;
            if (this._pausedByVoice || this._desired !== 'playing') {
                audio.pause();
                return;
            }
            this._state('playing');
        };
        audio.onwaiting = audio.onstalled = () => {
            if (active() && this._desired === 'playing' && !this._pausedByVoice) this._state('loading');
        };
        audio.onpause = () => {
            if (active() && this._desired !== 'error') this._state(this._desired === 'stopped' ? 'stopped' : 'paused');
        };
        audio.onended = () => {
            if (!active()) return;
            this._pausedByVoice = false;
            this._desired = 'ended';
            this._state('ended');
            this._clearTimer();
            this._hideTimer = setTimeout(() => { if (active()) this.hide(); }, 2500);
        };
        audio.onerror = () => {
            if (!active()) return;
            this._desired = 'error';
            this._pausedByVoice = false;
            this._state('error', audio.error && audio.error.code === 3 ? 'decode_error' : 'network_error');
        };
        return audio;
    }

    _disposeAudio() {
        const previous = this.bgAudio;
        this.bgAudio = null;
        this._generation++;
        if (previous) {
            previous.onplaying = previous.onwaiting = previous.onstalled = previous.onpause = previous.onended = previous.onerror = null;
            previous.pause();
            previous.removeAttribute('src');
            previous.load();
        }
    }

    _play() {
        const audio = this._ensureAudio();
        const generation = this._generation;
        this._state('loading');
        try {
            const promise = audio.play();
            if (promise && promise.catch) promise.catch((error) => {
                if (audio !== this.bgAudio || generation !== this._generation) return;
                if (this._pausedByVoice || this._desired !== 'playing') return;
                this._desired = 'error';
                this._state('error', error && error.name === 'NotAllowedError' ? 'not_allowed' : 'play_failed');
            });
        } catch (error) {
            this._desired = 'error';
            this._state('error', 'play_failed');
        }
    }

    restoreSnapshot(data) {
        // Preserve an existing player on reconnect. A new renderer starts paused.
        if (this.bgAudio && data.playback_id === this._playbackId) {
            this._lastReport = null;
            this._state(this._observed || 'paused');
            return;
        }
        this.update({ ...data, state: data.state === 'error' ? 'error' : 'paused' });
    }

    update(data) {
        if (!this.widgetEl) return;
        const state = String(data.state || 'playing').toLowerCase();
        const id = data.playback_id || null;
        this._clearTimer();
        this.widgetEl.classList.add('visible');
        if (this.titleEl) this.titleEl.textContent = data.title || 'Chưa có tên bài';
        if (this.artistEl) this.artistEl.textContent = data.artist || 'Chưa rõ nghệ sĩ';
        if (id !== this._playbackId) {
            this._disposeAudio();
            this._playbackId = id;
            this._mediaId = data.media_id || null;
            this._lastReport = null;
        }
        this._pausedByVoice = false;
        if (['paused', 'pause', 'stopped', 'stop'].includes(state)) {
            this._desired = ['paused', 'pause'].includes(state) ? 'paused' : 'stopped';
            if (this.bgAudio) {
                this.bgAudio.pause();
                if (this._desired === 'stopped') this.bgAudio.currentTime = 0;
            }
            this._state(this._desired);
            return;
        }
        if (state === 'error') {
            this._desired = 'error';
            this._disposeAudio();
            this._state('error', 'missing_source');
            return;
        }
        this._desired = 'playing';
        const source = data.audio_url || data.url;
        if (!source) {
            this._desired = 'error';
            this._disposeAudio();
            this._state('error', 'missing_source');
            return;
        }
        try {
            const base = source.startsWith('/stream_music') && this.mediaHttpUrl
                ? this.mediaHttpUrl : window.location.href;
            const proxy = new URL(source, base);
            const target = this.mediaHttpUrl && (source.startsWith('/stream_music') || data.media_id)
                ? this.mediaHttpUrl.replace(/\/$/, '') + '/stream_music' + proxy.search : proxy.href;
            let audio = this._ensureAudio();
            if (audio.src && audio.src !== target) {
                this._disposeAudio();
                audio = this._ensureAudio();
            }
            if (audio.src !== target) {
                audio.src = target;
                audio.load();
            }
            this._play();
        } catch (error) {
            this._desired = 'error';
            this._disposeAudio();
            this._state('error', 'missing_source');
        }
    }

    pauseForVoice() {
        if (this.bgAudio && this._desired === 'playing') {
            this._pausedByVoice = true;
            this.bgAudio.pause();
            this._state('paused');
        }
    }

    resumeAfterVoice() {
        if (this.autoResumeAfterVoice && this._pausedByVoice && this._desired === 'playing') {
            this._pausedByVoice = false;
            this._clearTimer();
            this._play();
        }
    }

    duck(targetVolume = 0.15) {
        if (this.bgAudio && !this.bgAudio.paused) {
            this._isDucked = true;
            this.bgAudio.volume = targetVolume;
        }
    }

    unduck() {
        if (this.bgAudio && this._isDucked) {
            this._isDucked = false;
            this.bgAudio.volume = this._targetVolume;
        }
    }

    stop() {
        this._desired = 'stopped';
        this._pausedByVoice = false;
        this._clearTimer();
        this._disposeAudio();
        this._state('stopped');
        this.hide();
    }

    hide() {
        this._clearTimer();
        if (this.widgetEl) this.widgetEl.classList.remove('visible');
    }
}

if (typeof window !== 'undefined') window.MediaPlayerWidget = MediaPlayerWidget;
