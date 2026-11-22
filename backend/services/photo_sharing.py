"""Optional R2 upload worker, separate from capture and voice lifetimes."""
import asyncio
import base64
from datetime import datetime, timedelta, timezone
import io
import os
import re
from urllib.parse import urlsplit
from uuid import uuid4

from backend.utils.execution import run_blocking, check_budget


def r2_enabled():
    mode = os.getenv('PHOTO_SHARE_MODE', 'local')
    if mode not in ('local', 'r2'):
        raise ValueError('PHOTO_SHARE_MODE must be local or r2')
    return mode == 'r2'


def validate_r2():
    if not r2_enabled():
        return
    for name in ('R2_ENDPOINT_URL', 'R2_BUCKET', 'R2_ACCESS_KEY_ID', 'R2_SECRET_ACCESS_KEY'):
        if not os.getenv(name, '').strip():
            raise ValueError('Missing ' + name)
    endpoint = urlsplit(os.environ['R2_ENDPOINT_URL'])
    if (endpoint.scheme != 'https' or not endpoint.hostname or endpoint.username or endpoint.password or
            endpoint.query or endpoint.fragment or endpoint.path not in ('', '/')):
        raise ValueError('Invalid R2_ENDPOINT_URL')
    if not re.fullmatch(r'[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]', os.environ['R2_BUCKET']):
        raise ValueError('Invalid R2_BUCKET')


class PhotoShareWorker:
    def __init__(self, backend):
        validate_r2()
        self.backend = backend
        self.queue = asyncio.Queue(maxsize=1)
        self.client = None

    def enqueue(self, session, filepath):
        try:
            self.queue.put_nowait((session, filepath))
            return True
        except asyncio.QueueFull:
            return False

    def upload(self, filepath):
        if self.client is None:
            import boto3
            from botocore.config import Config
            self.client = boto3.client('s3', endpoint_url=os.environ['R2_ENDPOINT_URL'], region_name='auto',
                aws_access_key_id=os.environ['R2_ACCESS_KEY_ID'],
                aws_secret_access_key=os.environ['R2_SECRET_ACCESS_KEY'],
                config=Config(signature_version='s3v4', connect_timeout=3, read_timeout=8,
                              retries={'total_max_attempts': 1}, max_pool_connections=1))
        key = 'mirror-temporary/' + uuid4().hex + '.jpg'
        check_budget()
        with open(filepath, 'rb') as file:
            self.client.put_object(Bucket=os.environ['R2_BUCKET'], Key=key, Body=file,
                                   ContentType='image/jpeg', ContentDisposition='attachment; filename="mirror-photo.jpg"',
                                   CacheControl='private, no-store', StorageClass='STANDARD')
        check_budget()
        url = self.client.generate_presigned_url('get_object', Params={'Bucket': os.environ['R2_BUCKET'], 'Key': key},
                                                 ExpiresIn=900)
        import qrcode
        output = io.BytesIO()
        qrcode.make(url).save(output, format='PNG')
        return {'photo_url': url, 'raw_photo_url': url,
                'qr_url': 'data:image/png;base64,' + base64.b64encode(output.getvalue()).decode(),
                'share_status': 'available',
                'share_expires_at': (datetime.now(timezone.utc) + timedelta(seconds=900)).isoformat()}

    async def run(self):
        while not self.backend._closing:
            session, filepath = await self.queue.get()
            try:
                result = await run_blocking(self.upload, filepath, key='photo.r2', timeout=20)
            except asyncio.CancelledError:
                raise
            except Exception:
                result = {'photo_url': None, 'raw_photo_url': None, 'qr_url': None,
                          'share_status': 'failed', 'share_expires_at': None}
                print('[Photo] R2 sharing unavailable; local capture preserved')
            finally:
                self.queue.task_done()
            session.share_result = result
            # An old capture may finish uploading after a newer session starts.
            if getattr(self.backend, '_photo_session', None) is session:
                self.backend._sequence += 1
                payload = {'version': 1, 'seq': self.backend._sequence, 'action': 'PHOTO_SHARE_READY',
                           'photo_session_id': session.session_id, **result}
                for outbox in list(self.backend._outboxes.values()):
                    outbox.offer(payload)
