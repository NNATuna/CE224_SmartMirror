"""Small escaped photo templates, independent of HTTP routing."""
from html import escape

def page(body):
    return ('<!doctype html><html lang="vi"><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>Ảnh Smart Mirror</title><body>' + body + '</body></html>')

def photo_page(filename, raw_url, qr_url):
    raw, qr = escape(raw_url, quote=True), escape(qr_url, quote=True)
    return page(f'<h1>Ảnh Smart Mirror</h1><p>{escape(filename)}</p>'
                f'<img src="{raw}" alt="Ảnh chụp" width="360">'
                f'<p><a href="{raw}" download>Tải ảnh</a></p>'
                f'<img src="{qr}" alt="QR liên kết có thời hạn" width="180">'
                '<p>Liên kết có thời hạn. Người có liên kết có thể xem ảnh này.</p>')

def gallery_page(items):
    return page('<h1>Ảnh trên gương</h1>' + ''.join(
        f'<p><a href="{escape(link, quote=True)}">{escape(name)}</a></p>' for name, link in items))
