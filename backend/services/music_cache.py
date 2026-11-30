"""Verified whole-object music cache. Partial responses never become complete files."""
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from urllib.parse import unquote

from backend.utils.execution import remaining


def content_id(info):
    identifier = info.get('id')
    extractor = info.get('extractor_key') or info.get('extractor') or 'youtube'
    if not isinstance(extractor, str):
        return None
    if not isinstance(identifier, str) or not identifier:
        return None
    return hashlib.sha256(f'{extractor.lower()}:{identifier}'.encode()).hexdigest()


def audio_signature(data):
    return (len(data) >= 12 and (data[4:8] == b'ftyp' or data.startswith(b'\x1aE\xdf\xa3')
            or data.startswith(b'OggS') or data.startswith(b'fLaC')
            or (data.startswith(b'RIFF') and data[8:12] == b'WAVE')
            or data.startswith(b'ID3') or (data[0] == 0xff and data[1] & 0xe0 == 0xe0)))


def validate_audio_file(path):
    """Do not commit an unprobed file when a decoder is unavailable or rejects it."""
    if not shutil.which('ffprobe'):
        return False
    try:
        output = subprocess.run(['ffprobe', '-v', 'error', '-count_packets', '-show_entries',
                                 'stream=codec_type,nb_read_packets:format=duration', '-of', 'json', str(path)],
                                capture_output=True, text=True, check=True, timeout=remaining(5))
        data = json.loads(output.stdout)
        duration = float(data.get('format', {}).get('duration', 0))
        return not output.stderr.strip() and math.isfinite(duration) and duration > 0 and any(
            stream.get('codec_type') == 'audio' and str(stream.get('nb_read_packets', '0')).isdigit() and int(stream['nb_read_packets']) > 0 for stream in data.get('streams', []))
    except (OSError, ValueError, subprocess.SubprocessError):
        return False


def validate_range(requested, status, headers):
    content_range = headers.get('Content-Range')
    if status == 200:
        return not content_range
    if status != 206 or not requested:
        return False
    match = re.fullmatch(r'bytes (\d+)-(\d+)/(\d+|\*)', content_range or '')
    want = re.fullmatch(r'bytes=(\d*)-(\d*)', requested)
    if not match or not want:
        return False
    first, last = int(match[1]), int(match[2])
    total = None if match[3] == '*' else int(match[3])
    if last < first or (total is not None and last >= total):
        return False
    try:
        if headers.get('Content-Length') and int(headers['Content-Length']) != last - first + 1:
            return False
        start, end = want.groups()
        if start:
            return first == int(start) and (not end or last <= int(end))
        return bool(end and total is not None and first == max(0, total - int(end)))
    except ValueError:
        return False


class MusicCache:
    def __init__(self, music_dir):
        self.directory = Path(music_dir) / '.stream_cache'
        self.directory.mkdir(parents=True, exist_ok=True)
        self._verified = {}

    def get(self, media_id):
        if not re.fullmatch(r'[a-f0-9]{64}', media_id or ''):
            return None
        try:
            manifest = self.directory / (media_id + '.json')
            info = json.loads(manifest.read_text())
            filename = info['filename']
            if Path(filename).name != filename or not filename.startswith(media_id + '.'):
                return None
            path = self.directory / filename
            stat = path.stat()
            if info.get('media_id') != media_id or stat.st_size != info['size']:
                return None
            stamp = (stat.st_mtime_ns, stat.st_size, info['sha256'])
            if self._verified.get(media_id) != stamp:
                digest = hashlib.sha256()
                with path.open('rb') as file:
                    for chunk in iter(lambda: file.read(128 * 1024), b''):
                        digest.update(chunk)
                if digest.hexdigest() != info['sha256']:
                    return None
                self._verified[media_id] = stamp
            return {**info, 'path': path}
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def temporary(self, media_id):
        fd, path = tempfile.mkstemp(prefix=(media_id or 'uncached') + '-', suffix='.part', dir=self.directory)
        return os.fdopen(fd, 'wb'), path

    def commit(self, temporary, info, size, digest, content_type):
        media_id = content_id(info)
        if not media_id or not validate_audio_file(temporary):
            return None
        extension = info.get('ext', 'audio')
        if not isinstance(extension, str) or not re.fullmatch(r'[a-z0-9]{1,8}', extension):
            extension = 'audio'
        filename = f'{media_id}.{extension}'
        record = {'media_id': media_id, 'filename': filename, 'size': size, 'sha256': digest,
                  'content_type': content_type, 'title': info.get('title') or info.get('track') or '',
                  'source_title': info.get('source_title') or info.get('title') or '',
                  'artist': info.get('artist') or '',
                  'id': info['id'], 'extractor_key': info.get('extractor_key') or info.get('extractor') or 'youtube'}
        fd, meta_temp = tempfile.mkstemp(prefix=media_id, suffix='.json.tmp', dir=self.directory)
        try:
            with os.fdopen(fd, 'w') as file:
                json.dump(record, file, ensure_ascii=False)
            os.replace(temporary, self.directory / filename)
            os.replace(meta_temp, self.directory / (media_id + '.json'))
            return record
        finally:
            if os.path.exists(meta_temp):
                os.unlink(meta_temp)


def local_path(music_dir, url):
    """Resolve existing local track URLs without treating an encoded filename as a path."""
    if not isinstance(url, str) or not url.startswith('/modules/MMM-StateControl/music/'):
        return None
    name = unquote(url.rsplit('/', 1)[-1])
    if Path(name).name != name:
        return None
    path = Path(music_dir) / name
    return path if path.is_file() else None
