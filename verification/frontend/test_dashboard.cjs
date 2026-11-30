const { test, mock } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const root = path.resolve(__dirname, '../../frontend');

function element() {
    return { children: [], style: {}, classList: { add() {}, remove() {} },
        appendChild(child) { this.children.push(child); }, textContent: '' };
}

test('standing calendar uses text nodes and replaces legacy only after first managed sync', () => {
    let module;
    const hide = mock.fn();
    const context = { Module: { register(name, value) { module = value; } },
        MM: { getModules: () => ({ withClass: () => ({ enumerate: (fn) => fn({ hide }) }) }) },
        document: { createElement: element }, Date, Number };
    vm.runInNewContext(fs.readFileSync(path.join(root, 'modules/MMM-DashboardCalendar/MMM-DashboardCalendar.js'), 'utf8'), context);
    module.config = module.defaults;
    module.updateDom = mock.fn();
    module.start();
    assert.equal(module.getDom().children.length, 0);
    assert.equal(hide.mock.calls.length, 0);
    module.notificationReceived('MIRROR_CALENDAR_SYNC', { status: 'stale', timezone: 'Asia/Ho_Chi_Minh', events: [{
        title: '<img src=x onerror=alert(1)>', start: '2026-11-22T09:00:00+07:00',
        time: '09:00 - 10:00', calendar_name: 'Cá nhân', color: 'url(javascript:bad)'
    }] });
    assert.equal(hide.mock.calls.length, 1);
    const dom = module.getDom();
    assert.match(dom.children[1].textContent, /chưa cập nhật/);
    const row = dom.children[2];
    assert.equal(row.children[0].textContent, '<img src=x onerror=alert(1)>');
    assert.equal(row.style.borderLeftColor, undefined);
    assert.equal(row.children[0].innerHTML, undefined);
});

test('R2 QR stays hidden while uploading and after expiry, and resets on next capture', () => {
    const timers = [];
    const clear = mock.fn();
    const context = { window: {}, Date, Number, URL,
        setTimeout: (fn, delay) => { timers.push({ fn, delay }); return timers.length; }, clearTimeout: clear };
    vm.runInNewContext(fs.readFileSync(path.join(root, 'modules/MMM-StateControl/js/components/PhotoPreview.js'), 'utf8'), context);
    const preview = new context.window.PhotoPreview();
    preview.popupEl = element();
    preview.qrWrapper = element();
    preview.qrImg = element();
    preview.qrUrlText = element();
    preview.updateSharing({ share_status: 'uploading' });
    assert.equal(preview.qrImg.style.display, 'none');
    assert.match(preview.qrUrlText.textContent, /Đang tải/);
    preview.updateSharing({ share_status: 'available', share_expires_at: new Date(Date.now() + 900000).toISOString(),
        photo_url: 'https://photos.example/file?signature=test', qr_url: 'data:image/png;base64,test' });
    assert.equal(preview.qrImg.style.display, 'block');
    assert.ok(timers[0].delay <= 900000);
    timers[0].fn();
    assert.equal(preview.qrImg.style.display, 'none');
    assert.equal(preview.currentPhotoUrl, null);
    assert.match(preview.qrUrlText.textContent, /hết hạn/);
    preview.showCaptured('data:image/jpeg;base64,test', 'photo.jpg', null, null, { share_status: 'failed' });
    assert.equal(preview.qrImg.style.display, 'none');
    assert.match(preview.qrUrlText.textContent, /vẫn được lưu/);
    assert.ok(clear.mock.calls.length > 0);
});

test('background calendar update does not alter voice state while awaiting stop', () => {
    let module;
    vm.runInNewContext(fs.readFileSync(path.join(root, 'modules/MMM-StateControl/MMM-StateControl.js'), 'utf8'), {
        Module: { register(name, value) { module = value; } }
    });
    module.sendNotification = mock.fn();
    module._awaitingStop = true;
    const data = { revision: 2, events: [] };
    module.handleNluAction({ action: 'CALENDAR_SYNC', calendar: data });
    assert.equal(module.sendNotification.mock.calls[0].arguments[0], 'MIRROR_CALENDAR_SYNC');
    assert.equal(module.sendNotification.mock.calls[0].arguments[1], data);
});
