/** Render the playback state reported by the mirror backend. */
class MediaPlayerWidget {
    constructor() {
        this.widgetEl = this.titleEl = this.artistEl = this.statusEl = null;
        this._hideTimer = null;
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

    update(data) {
        if (!this.widgetEl) return;
        this._clearTimer();
        const labels = {
            loading: 'Đang tải...',
            playing: 'Đang phát',
            paused: 'Tạm dừng',
            stopped: 'Đã dừng',
            ended: 'Đã phát xong',
            error: 'Không phát được âm thanh'
        };
        if (this.titleEl) this.titleEl.textContent = data.title || 'Chưa có tên bài';
        if (this.artistEl) this.artistEl.textContent = data.artist || 'Chưa rõ nghệ sĩ';
        if (this.statusEl) this.statusEl.textContent = labels[data.state] || 'Sẵn sàng';
        this.widgetEl.classList.toggle('media-playing', data.state === 'playing');
        this.widgetEl.classList.toggle('visible', data.state !== 'stopped');
        if (data.state === 'ended') {
            const timer = setTimeout(() => {
                if (this._hideTimer !== timer) return;
                this._hideTimer = null;
                this.widgetEl.classList.remove('visible');
            }, 2500);
            this._hideTimer = timer;
        }
    }
}

if (typeof window !== 'undefined') window.MediaPlayerWidget = MediaPlayerWidget;
