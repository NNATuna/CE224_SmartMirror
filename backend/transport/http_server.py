"""HTTP photo sharing, gallery and music streaming routes.

Methods operate on the shared MirrorBackend instance; construction and state
ownership remain in mirror_server.py during this structural extraction.
"""

import asyncio
import html
import json
import os
import re

from backend.hardware.camera_service import SCREENSHOT_DIR
from backend.paths import MUSIC_DIR
from backend.services.media_service import HAS_YTDLP, yt_dlp

try:
    import aiohttp
    from aiohttp import web
    HAS_AIOHTTP = True
except ImportError:
    aiohttp = None
    web = None
    HAS_AIOHTTP = False


class PhotoHTTPServerMixin:
    """HTTP photo sharing, gallery and music streaming routes."""

    async def start_photo_http_server(self):
        """Khởi động máy chủ HTTP tĩnh phục vụ xem và tải ảnh chụp qua QR Code mạng LAN"""
        if not HAS_AIOHTTP:
            print("[⚠️ Photo Server] aiohttp chưa được cài đặt, tính năng tải ảnh qua HTTP tạm tắt.")
            return

        app = web.Application()

        # Route 1: Phục vụ trực tiếp file ảnh raw trong thư mục screen_shot/
        app.router.add_static('/photo/', path=SCREENSHOT_DIR, name='photo', show_index=False)

        # Route 2: Trang web xem & tải ảnh phong cách Glassmorphism cho điện thoại
        async def handle_view(request):
            filename = request.match_info.get('filename', '')
            safe_filename = os.path.basename(filename)
            filepath = os.path.join(SCREENSHOT_DIR, safe_filename)
            if not os.path.isfile(filepath):
                return web.Response(text=f"<h3>Không tìm thấy file ảnh: {html.escape(safe_filename)}</h3>", content_type="text/html", status=404)

            safe_base = os.path.splitext(safe_filename)[0]
            qr_filename = f"qr_{safe_base}.png"
            qr_filepath = os.path.join(SCREENSHOT_DIR, qr_filename)
            has_qr = os.path.isfile(qr_filepath)

            qr_section_html = ""
            if has_qr:
                qr_section_html = f"""
                <div style="margin-top: 14px; padding-top: 14px; border-top: 1px solid rgba(255,255,255,0.1);">
                    <div style="font-size: 11.5px; color: #94a3b8; margin-bottom: 8px;">📱 Mã QR xem lại ảnh này:</div>
                    <div style="background: #fff; padding: 6px; border-radius: 12px; display: inline-block; box-shadow: 0 4px 14px rgba(0,242,254,0.25);">
                        <img src="/photo/{qr_filename}" style="width: 110px; height: 110px; display: block;" alt="QR" />
                    </div>
                </div>
                """

            html_content = f"""<!DOCTYPE html>
<html lang="vi">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no">
    <title>Ảnh chụp từ Gương Thông Minh</title>
    <style>
        * {{ box-sizing: border-box; margin: 0; padding: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }}
        body {{
            background: linear-gradient(135deg, #0b0f19 0%, #111827 50%, #030712 100%);
            color: #f1f5f9;
            min-height: 100vh;
            display: flex;
            flex-direction: column;
            align-items: center;
            justify-content: center;
            padding: 16px;
        }}
        .card {{
            background: rgba(17, 24, 39, 0.88);
            backdrop-filter: blur(20px);
            -webkit-backdrop-filter: blur(20px);
            border: 1.5px solid rgba(0, 242, 254, 0.35);
            border-radius: 24px;
            padding: 20px;
            max-width: 440px;
            width: 100%;
            box-shadow: 0 20px 45px rgba(0,0,0,0.65), 0 0 30px rgba(0, 242, 254, 0.18);
            text-align: center;
        }}
        .badge {{
            display: inline-flex;
            align-items: center;
            gap: 6px;
            background: rgba(0, 242, 254, 0.12);
            color: #00f2fe;
            border: 1px solid rgba(0, 242, 254, 0.3);
            border-radius: 20px;
            padding: 5px 14px;
            font-size: 13px;
            font-weight: 600;
            margin-bottom: 14px;
        }}
        .img-box {{
            width: 100%;
            border-radius: 16px;
            overflow: hidden;
            background: #000;
            box-shadow: 0 10px 25px rgba(0,0,0,0.5);
            margin-bottom: 16px;
            border: 1px solid rgba(255, 255, 255, 0.1);
        }}
        .img-box img {{
            width: 100%;
            height: auto;
            max-height: 52vh;
            object-fit: contain;
            display: block;
        }}
        .info {{
            font-size: 12px;
            color: #94a3b8;
            margin-bottom: 18px;
            line-height: 1.5;
        }}
        .info strong {{ color: #e2e8f0; }}
        .actions {{
            display: flex;
            flex-direction: column;
            gap: 10px;
        }}
        .btn-download {{
            background: linear-gradient(135deg, #00f2fe 0%, #4facfe 100%);
            color: #051329;
            font-weight: 700;
            font-size: 15px;
            padding: 14px 20px;
            border-radius: 14px;
            text-decoration: none;
            display: flex;
            align-items: center;
            justify-content: center;
            gap: 8px;
            box-shadow: 0 6px 20px rgba(0, 242, 254, 0.4);
            transition: transform 0.2s, box-shadow 0.2s;
        }}
        .btn-download:active {{
            transform: scale(0.98);
        }}
        .btn-raw {{
            background: rgba(255, 255, 255, 0.08);
            color: #cbd5e1;
            font-weight: 500;
            font-size: 13px;
            padding: 10px 16px;
            border-radius: 12px;
            text-decoration: none;
            border: 1px solid rgba(255, 255, 255, 0.12);
            display: flex;
            align-items: center;
            justify-content: center;
            gap: 6px;
        }}
        .footer {{
            margin-top: 16px;
            font-size: 11px;
            color: #64748b;
        }}
    </style>
</head>
<body>
    <div class="card">
        <div class="badge">📸 Smart Mirror 2.0</div>
        <div class="img-box">
            <img src="/photo/{safe_filename}" alt="Ảnh chụp" />
        </div>
        <div class="info">
            Tập tin: <strong>{safe_filename}</strong><br>
            <em>Chạm giữ vào ảnh để lưu nhanh, hoặc nhấn nút bên dưới:</em>
        </div>
        <div class="actions">
            <a href="/photo/{safe_filename}" download="{safe_filename}" class="btn-download">
                📥 Tải ảnh về điện thoại
            </a>
            <a href="/photo/{safe_filename}" target="_blank" class="btn-raw">
                🔍 Xem ảnh gốc toàn màn hình
            </a>
            <a href="/gallery" class="btn-raw">
                🖼️ Mở Thư Viện Tất Cả Ảnh Đã Chụp
            </a>
        </div>
        {qr_section_html}
        <div class="footer">✨ Chụp từ Trợ lý Gương Thông Minh AI</div>
    </div>
</body>
</html>"""
            return web.Response(text=html_content, content_type="text/html")

        # Route 3: Bộ sưu tập toàn bộ ảnh & mã QR đã chụp (Gallery)
        async def handle_gallery(request):
            photo_files = sorted(
                [f for f in os.listdir(SCREENSHOT_DIR) if f.startswith('photo_') and f.endswith('.jpg')],
                reverse=True
            )

            cards_html = ""
            for pf in photo_files:
                base = os.path.splitext(pf)[0]
                qr_name = f"qr_{base}.png"
                qr_path = os.path.join(SCREENSHOT_DIR, qr_name)
                has_qr = os.path.isfile(qr_path)
                qr_img_tag = f'<img src="/photo/{qr_name}" style="width: 50px; height: 50px; background: #fff; padding: 2px; border-radius: 6px;" alt="QR" />' if has_qr else ''

                cards_html += f"""
                <div class="gallery-card">
                    <a href="/view/{pf}">
                        <img src="/photo/{pf}" class="thumb" loading="lazy" alt="{pf}" />
                    </a>
                    <div class="card-meta">
                        <div class="meta-title">{pf}</div>
                        <div class="meta-actions">
                            <a href="/photo/{pf}" download="{pf}" class="btn-mini">📥 Tải ảnh</a>
                            <a href="/view/{pf}" class="btn-mini-view">👁️ Xem</a>
                            {f'<a href="/photo/{qr_name}" download="{qr_name}" class="btn-mini-qr">{qr_img_tag}</a>' if has_qr else ''}
                        </div>
                    </div>
                </div>
                """

            if not cards_html:
                cards_html = '<div style="color: #94a3b8; padding: 40px; text-align: center;">Chưa có bức ảnh nào trong thư mục screen_shot/.</div>'

            gallery_html = f"""<!DOCTYPE html>
<html lang="vi">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no">
    <title>Thư Viện Ảnh • Smart Mirror</title>
    <style>
        * {{ box-sizing: border-box; margin: 0; padding: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }}
        body {{
            background: linear-gradient(135deg, #0b0f19 0%, #111827 50%, #030712 100%);
            color: #f1f5f9;
            min-height: 100vh;
            padding: 20px 14px;
        }}
        .header {{
            text-align: center;
            margin-bottom: 24px;
        }}
        .header h1 {{
            font-size: 20px;
            font-weight: 700;
            color: #00f2fe;
            display: flex;
            align-items: center;
            justify-content: center;
            gap: 8px;
            margin-bottom: 6px;
        }}
        .header p {{
            font-size: 12px;
            color: #94a3b8;
        }}
        .grid {{
            display: grid;
            grid-template-columns: repeat(auto-fill, minmax(280px, 1fr));
            gap: 16px;
            max-width: 900px;
            margin: 0 auto;
        }}
        .gallery-card {{
            background: rgba(17, 24, 39, 0.85);
            backdrop-filter: blur(16px);
            -webkit-backdrop-filter: blur(16px);
            border: 1px solid rgba(0, 242, 254, 0.25);
            border-radius: 18px;
            overflow: hidden;
            box-shadow: 0 10px 25px rgba(0,0,0,0.5);
            display: flex;
            flex-direction: column;
        }}
        .thumb {{
            width: 100%;
            height: 200px;
            object-fit: cover;
            display: block;
            background: #000;
        }}
        .card-meta {{
            padding: 12px 14px;
            display: flex;
            flex-direction: column;
            gap: 8px;
        }}
        .meta-title {{
            font-size: 12px;
            font-weight: 600;
            color: #e2e8f0;
            word-break: break-all;
        }}
        .meta-actions {{
            display: flex;
            align-items: center;
            gap: 8px;
            flex-wrap: wrap;
        }}
        .btn-mini {{
            background: linear-gradient(135deg, #00f2fe 0%, #4facfe 100%);
            color: #051329;
            font-weight: 700;
            font-size: 11.5px;
            padding: 6px 12px;
            border-radius: 8px;
            text-decoration: none;
        }}
        .btn-mini-view {{
            background: rgba(255,255,255,0.08);
            color: #cbd5e1;
            font-size: 11.5px;
            padding: 6px 12px;
            border-radius: 8px;
            text-decoration: none;
            border: 1px solid rgba(255,255,255,0.12);
        }}
        .btn-mini-qr {{
            margin-left: auto;
            text-decoration: none;
            display: flex;
            align-items: center;
        }}
    </style>
</head>
<body>
    <div class="header">
        <h1>🖼️ Bộ Sưu Tập Ảnh Smart Mirror</h1>
        <p>Tổng hợp các bức ảnh chụp và mã QR lưu lại trên gương</p>
    </div>
    <div class="grid">
        {cards_html}
    </div>
</body>
</html>"""
            return web.Response(text=gallery_html, content_type="text/html")

        # Route 4: OPTIONS CORS preflight cho stream_music
        async def handle_stream_music_options(request):
            return web.Response(
                status=200,
                headers={
                    'Access-Control-Allow-Origin': '*',
                    'Access-Control-Allow-Methods': 'GET, OPTIONS',
                    'Access-Control-Allow-Headers': 'Range, Content-Type, Accept',
                    'Access-Control-Max-Age': '86400'
                }
            )

        # Route 5: Local Audio Streaming Proxy (Phát nhạc sau 2-3s và đồng thời lưu vào kho offline)
        async def handle_stream_music(request):
            query = request.query.get('q', '').strip()
            if not query:
                return web.Response(status=400, text="Thiếu từ khóa tìm kiếm 'q'")

            music_dir = MUSIC_DIR
            os.makedirs(music_dir, exist_ok=True)

            # 1. Nếu bài hát đã có sẵn trên đĩa thì phục vụ trực tiếp
            local_track = self.find_local_music_track(query)
            if local_track and local_track.get("audio_url"):
                local_f = os.path.basename(local_track["audio_url"])
                full_p = os.path.join(music_dir, local_f)
                if os.path.isfile(full_p):
                    resp = web.FileResponse(full_p)
                    resp.headers['Access-Control-Allow-Origin'] = '*'
                    resp.headers['Accept-Ranges'] = 'bytes'
                    return resp

            # 2. Trích xuất luồng YouTube trực tiếp (~1.5s)
            if not HAS_YTDLP:
                return web.Response(status=500, text="Hệ thống chưa cài đặt yt-dlp")

            loop = asyncio.get_running_loop()
            info = await loop.run_in_executor(None, self._extract_stream_info, query)
            if not info or not info.get("url"):
                return web.Response(status=404, text=f"Không tìm thấy luồng âm thanh cho '{query}'")

            stream_url = info["url"]
            ext = info.get("ext", "m4a")
            raw_title = info.get("title") or query
            clean_title = re.sub(r"\[.*?\]|\(.*?\)|｜.*|\|.*", "", raw_title).strip()
            safe_fname = re.sub(r'[\\/*?:"<>|]', "_", clean_title) + f".{ext}"
            save_path = os.path.join(music_dir, safe_fname)
            temp_path = os.path.join(music_dir, f".part_{safe_fname}")

            if os.path.isfile(save_path) and os.path.getsize(save_path) > 100 * 1024:
                resp = web.FileResponse(save_path)
                resp.headers['Access-Control-Allow-Origin'] = '*'
                resp.headers['Accept-Ranges'] = 'bytes'
                return resp

            content_type = "audio/mp4" if ext == "m4a" else ("audio/webm" if ext == "webm" else "audio/mpeg")
            upstream_headers = dict(info.get("http_headers", {}))
            client_range = request.headers.get("Range")
            if client_range:
                upstream_headers["Range"] = client_range

            timeout = aiohttp.ClientTimeout(total=600, connect=10)
            try:
                session = aiohttp.ClientSession(timeout=timeout)
                upstream = await session.get(stream_url, headers=upstream_headers)
            except Exception as e:
                print(f"[!] Lỗi kết nối luồng YouTube CDN: {e}")
                return web.Response(status=502, text=f"Lỗi kết nối CDN: {e}")

            resp_status = upstream.status
            resp_headers = {
                'Content-Type': upstream.headers.get('Content-Type', content_type),
                'Accept-Ranges': 'bytes',
                'Access-Control-Allow-Origin': '*',
                'Access-Control-Allow-Headers': 'Range, Content-Type, Accept',
                'Cache-Control': 'no-cache'
            }
            if 'Content-Range' in upstream.headers:
                resp_headers['Content-Range'] = upstream.headers['Content-Range']
            if 'Content-Length' in upstream.headers:
                resp_headers['Content-Length'] = upstream.headers['Content-Length']

            response = web.StreamResponse(status=resp_status, headers=resp_headers)
            await response.prepare(request)

            is_start_of_file = (not client_range) or client_range.startswith("bytes=0-")
            out_f = None
            if is_start_of_file:
                try:
                    out_f = open(temp_path, "wb")
                except Exception as e:
                    print(f"[!] Không thể mở file đệm: {e}")

            is_complete = False
            try:
                async for chunk in upstream.content.iter_chunked(64 * 1024):
                    if out_f:
                        try:
                            out_f.write(chunk)
                        except Exception:
                            pass
                    await response.write(chunk)
                is_complete = True
            except (ConnectionResetError, aiohttp.ClientConnectionResetError, asyncio.CancelledError):
                pass
            except Exception as e:
                print(f"[!] Lỗi khi pipe audio chunk: {e}")
            finally:
                if out_f:
                    try:
                        out_f.close()
                    except Exception:
                        pass
                await upstream.release()
                await session.close()

                if is_start_of_file and os.path.isfile(temp_path):
                    if is_complete and os.path.getsize(temp_path) > 300 * 1024:
                        try:
                            if os.path.exists(save_path):
                                os.remove(save_path)
                            os.rename(temp_path, save_path)
                            print(f"[🎵 Music Streamer] Đã lưu vĩnh viễn bài hát vào kho: '{safe_fname}'")
                        except Exception as e:
                            print(f"[!] Lỗi lưu file nhạc: {e}")

            return response

        app.router.add_get('/', handle_gallery)
        app.router.add_get('/gallery', handle_gallery)
        app.router.add_get('/view/{filename}', handle_view)
        app.router.add_get('/stream_music', handle_stream_music)
        app.router.add_options('/stream_music', handle_stream_music_options)

        try:
            runner = web.AppRunner(app)
            await runner.setup()
            self._http_site = web.TCPSite(runner, self.host, self.http_port)
            await self._http_site.start()
            self._http_runner = runner
            print(f"[📷 Photo Server] Máy chủ chia sẻ ảnh QR đang chạy tại: http://{self.lan_ip}:{self.http_port}/view/<tên_ảnh>")
        except Exception as e:
            print(f"[⚠️ Photo Server] Không thể khởi động máy chủ ảnh HTTP trên cổng {self.http_port}: {e}")
