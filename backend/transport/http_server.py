"""Authenticated local gallery, scoped photo links and audio proxy."""
import io
from pathlib import Path
from urllib.parse import urlencode
from backend.hardware.camera_service import SCREENSHOT_DIR
from backend.paths import MUSIC_DIR
from backend.transport.photo_pages import photo_page, gallery_page
from backend.utils.execution import run_blocking
try:
    from aiohttp import web
    HAS_AIOHTTP = True
except ImportError:
    HAS_AIOHTTP = False


class PhotoHTTPServerMixin:
    def create_http_app(self):
        access = self.access

        def control(request):
            header = request.headers.get('Authorization', '')
            token = header[7:] if header.startswith('Bearer ') else ''
            return access.control(request.remote or '', request.headers.get('Origin'), token)

        @web.middleware
        async def policy(request, handler):
            if getattr(self, '_closing', False): raise web.HTTPServiceUnavailable()
            origin = request.headers.get('Origin')
            if origin and origin not in access.settings.origins:
                raise web.HTTPForbidden()
            path = request.path
            resource = request.match_info.get('filename', '')
            if path.startswith(('/photo/', '/view/', '/qr/')):
                allowed = access.verify('photo', resource, request.query)
            elif path == '/stream_music':
                allowed = control(request) or access.verify('media', request.query.get('id', ''), request.query)
            else:
                allowed = control(request)
            if not allowed:
                raise web.HTTPForbidden()
            response = await handler(request)
            response.headers['Referrer-Policy'] = 'no-referrer'
            response.headers['X-Content-Type-Options'] = 'nosniff'
            response.headers['Cache-Control'] = 'private, no-store'
            response.headers['Content-Security-Policy'] = "default-src 'none'; img-src 'self'; style-src 'self'; frame-ancestors 'none'"
            if origin:
                response.headers['Access-Control-Allow-Origin'] = origin
                response.headers['Vary'] = 'Origin'
            return response

        async def prepared(request, response):
            origin = request.headers.get('Origin')
            response.headers['Referrer-Policy'] = 'no-referrer'
            response.headers['X-Content-Type-Options'] = 'nosniff'
            response.headers['Cache-Control'] = 'private, no-store'
            if origin in access.settings.origins:
                response.headers['Access-Control-Allow-Origin'] = origin
                response.headers['Vary'] = 'Origin'
        app = web.Application(middlewares=[policy], client_max_size=1024)
        app.on_response_prepare.append(prepared)

        def photo_file(request):
            name = request.match_info['filename']
            path = Path(SCREENSHOT_DIR) / name
            if Path(name).name != name or not name.startswith('photo_') or path.suffix.lower() not in ('.jpg', '.png'):
                raise web.HTTPNotFound()
            if not path.is_file() or path.is_symlink():
                raise web.HTTPNotFound()
            return name, path

        def scoped(path, request):
            return path + '?' + urlencode(dict(request.query))

        async def raw(request):
            _, path = photo_file(request)
            return web.FileResponse(path)

        async def view(request):
            name, _ = photo_file(request)
            return web.Response(text=photo_page(name, scoped('/photo/' + name, request),
                                                scoped('/qr/' + name, request)), content_type='text/html')

        async def qr(request):
            name, _ = photo_file(request)
            # QR generation is local; the signed photo URL never leaves this machine.
            url = self.photo_base_url() + scoped('/view/' + name, request)
            def generate():
                import qrcode
                output = io.BytesIO()
                qrcode.make(url).save(output, format='PNG')
                return output.getvalue()
            try:
                content = await run_blocking(generate, key='photo.qr', timeout=3)
            except Exception:
                raise web.HTTPServiceUnavailable(text='QR unavailable')
            return web.Response(body=content, content_type='image/png')

        async def gallery(request):
            def listing():
                return sorted(p.name for p in Path(SCREENSHOT_DIR).glob('photo_*')
                              if p.is_file() and not p.is_symlink() and p.suffix.lower() in ('.jpg', '.png'))
            names = await run_blocking(listing, key='photo.disk', timeout=3)
            items = [(name, access.link('/view/' + name, 'photo', name)) for name in names]
            return web.Response(text=gallery_page(items), content_type='text/html')

        async def options(request):
            return web.Response(headers={'Access-Control-Allow-Methods': 'GET, HEAD, OPTIONS',
                                         'Access-Control-Allow-Headers': 'Range, Authorization'})

        from backend.transport.music_stream import MusicStream
        self._music_stream = MusicStream(self, MUSIC_DIR)
        async def health(request):
            from backend.services.telemetry import Metrics
            from backend.utils.io_metrics import stats
            import time
            import sys
            try:
                import resource
                rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (1024 if sys.platform.startswith('linux') else 1)
            except ImportError:
                rss = None
            runtime = {'backend_cpu_seconds': time.process_time(), 'backend_peak_rss_bytes': rss}
            agent = getattr(self, '_dashboard_agent', None)
            dashboard = {'enabled': agent is not None,
                         'last_success': agent.last_success if agent else None,
                         'last_error': agent.last_error if agent else None,
                         'calendar_revision': agent.calendar.revision if agent else None}
            return web.json_response({'runtime': runtime, 'capabilities': Metrics.capabilities(self),
                                      'system': getattr(self, '_system_snapshot', None), 'dashboard': dashboard,
                                      'metrics': self.metrics.summary(), 'io': stats.snapshot()})
        app.router.add_get('/health', health)
        app.router.add_get('/', gallery)
        app.router.add_get('/gallery', gallery)
        app.router.add_get('/photo/{filename}', raw)
        app.router.add_get('/view/{filename}', view)
        app.router.add_get('/qr/{filename}', qr)
        app.router.add_get('/stream_music', self._music_stream.handle)
        app.router.add_options('/stream_music', options)
        return app

    async def start_photo_http_server(self):
        if not HAS_AIOHTTP:
            raise RuntimeError('HTTP transport requires aiohttp')
        runner = web.AppRunner(self.create_http_app(), shutdown_timeout=3)
        try:
            await runner.setup()
            self._http_site = web.TCPSite(runner, self.access.settings.http_host, self.http_port)
            await self._http_site.start()
        except BaseException:
            await runner.cleanup()
            raise
        self._http_runner = runner
