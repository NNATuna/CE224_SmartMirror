/**
 * ====================================================================
 *   PHOTO PREVIEW COMPONENT (PHOTO CAPTURE PREVIEW & QR CODE SHARING)
 *   Khung hiển thị ảnh vừa chụp (TAKE_PHOTO / PHOTO_CAPTURED)
 *   Bao gồm: Tên tập tin ảnh, ảnh chụp sắc nét với độ rộng tối ưu,
 *   thông báo lưu trữ và Mã QR chia sẻ ảnh tải ngay về điện thoại qua LAN.
 * ====================================================================
 */
class PhotoPreview {
    constructor() {
        this.popupEl = null;
        this.countdownBox = null;
        this.previewBox = null;
        this.previewImg = null;
        this.previewFilename = null;
        this.qrWrapper = null;
        this.qrImg = null;
        this.qrUrlText = null;
        this.currentPhotoUrl = null;
    }

    createDom() {
        const popup = document.createElement("div");
        popup.id = "nlu-take-photo-popup";
        popup.className = "nlu-take-photo-popup";
        popup.innerHTML = `
            <div class="countdown-box" id="nlu-countdown-box" style="display: none;">
                <div class="countdown-circle">
                    <span class="countdown-number" id="nlu-countdown-number">3</span>
                </div>
                <div class="countdown-hint">Chuẩn bị chụp ảnh...</div>
            </div>
            <div class="photo-preview-box" id="nlu-photo-preview-box" style="display:none;">
                <div class="preview-header">
                    <span class="preview-header-badge">📸 Ảnh vừa chụp</span>
                    <span class="preview-filename" id="nlu-photo-preview-filename">photo_snapshot.jpg</span>
                </div>
                <div class="photo-preview-body">
                    <div class="photo-preview-img-wrapper">
                        <img id="nlu-photo-preview-src" class="photo-preview-img" src="" alt="Snapshot" />
                    </div>
                    <div class="photo-preview-qr-wrapper" id="nlu-photo-qr-wrapper" style="display: none;">
                        <div class="qr-card">
                            <div class="qr-code-frame">
                                <img id="nlu-photo-qr-src" class="photo-qr-img" src="" alt="QR Code" />
                            </div>
                            <div class="qr-info-block">
                                <span class="qr-badge">📱 QUÉT LẤY ẢNH</span>
                                <span class="qr-hint">Mở Camera điện thoại quét mã để tải ảnh gốc</span>
                                <span class="qr-url-text" id="nlu-photo-qr-url"></span>
                            </div>
                        </div>
                    </div>
                </div>
                <div class="preview-footer">
                    <span class="preview-footer-icon">✅</span>
                    <span class="preview-footer-text">Đã lưu ảnh sắc nét vào thư mục <strong>backend/data/screen_shot/</strong></span>
                </div>
            </div>
        `;
        return popup;
    }

    bindDom() {
        this.popupEl = document.getElementById("nlu-take-photo-popup");
        this.countdownBox = document.getElementById("nlu-countdown-box");
        this.previewBox = document.getElementById("nlu-photo-preview-box");
        this.previewImg = document.getElementById("nlu-photo-preview-src");
        this.previewFilename = document.getElementById("nlu-photo-preview-filename");
        this.qrWrapper = document.getElementById("nlu-photo-qr-wrapper");
        this.qrImg = document.getElementById("nlu-photo-qr-src");
        this.qrUrlText = document.getElementById("nlu-photo-qr-url");
    }

    /**
     * Hiển thị khung ảnh vừa chụp kèm mã QR tải ảnh
     * @param {string} imageUrl URL hoặc base64 data URL của ảnh
     * @param {string|null} filename Tên file đã lưu
     * @param {string|null} photoUrl URL tải ảnh qua mạng WiFi nội bộ (để tạo QR Code)
     */
    showCaptured(imageUrl, filename = null, photoUrl = null, qrUrl = null, sharing = {}) {
        clearTimeout(this._shareExpiryTimer);
        if (!this.popupEl) return;

        if (this.countdownBox) {
            this.countdownBox.style.display = "none";
        }

        if (this.previewBox) {
            this.previewBox.style.display = "flex";
        }

        if (this.previewImg && imageUrl) {
            this.previewImg.src = imageUrl;
        }

        if (this.previewFilename) {
            if (filename) {
                this.previewFilename.textContent = filename;
            } else {
                const now = new Date();
                const pad = (n) => String(n).padStart(2, '0');
                this.previewFilename.textContent = `photo_${now.getFullYear()}${pad(now.getMonth()+1)}${pad(now.getDate())}_${pad(now.getHours())}${pad(now.getMinutes())}${pad(now.getSeconds())}.jpg`;
            }
        }

        // Cập nhật mã QR quét ảnh về điện thoại
        if (this.qrWrapper) {
            if (photoUrl) {
                this.currentPhotoUrl = photoUrl;
                this.qrWrapper.style.display = "flex";
                if (this.qrImg) {
                    this.qrImg.src = qrUrl || "";
                    this.qrImg.style.display = qrUrl ? "block" : "none";
                }
                if (this.qrUrlText) {
                    const displayUrl = new URL(photoUrl).host + ' · Liên kết có thời hạn';
                    this.qrUrlText.textContent = displayUrl;
                }
            } else {
                this.qrWrapper.style.display = "none";
            }
        }

        this.popupEl.classList.add("visible");
        if (sharing.share_status) this.updateSharing(sharing);
    }

    updateSharing(data) {
        clearTimeout(this._shareExpiryTimer);
        if (!this.qrWrapper) return;
        this.qrWrapper.style.display = "flex";
        const expires = Date.parse(data.share_expires_at || "");
        const available = data.share_status === "available" && Number.isFinite(expires) && expires > Date.now();
        this.currentPhotoUrl = available ? data.photo_url : null;
        if (this.qrImg) {
            this.qrImg.src = available ? (data.qr_url || "") : "";
            this.qrImg.style.display = available && data.qr_url ? "block" : "none";
        }
        if (this.qrUrlText) {
            this.qrUrlText.textContent = available
                ? "Tải bằng Wi-Fi hoặc 4G/5G · Hết hạn lúc " + new Date(expires).toLocaleTimeString("vi-VN")
                : data.share_status === "uploading" ? "Đang tải ảnh lên để tạo QR…"
                : data.share_status === "available" || data.share_status === "expired" ? "Liên kết đã hết hạn"
                : "Chưa chia sẻ được ảnh · ảnh vẫn được lưu trên gương";
        }
        if (available) this._shareExpiryTimer = setTimeout(() => this.updateSharing({ share_status: "expired" }), expires - Date.now());
    }

    hide() {
        if (this.popupEl) {
            this.popupEl.classList.remove("visible");
        }
    }
}

if (typeof window !== "undefined") {
    window.PhotoPreview = PhotoPreview;
}
