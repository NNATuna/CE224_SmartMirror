"""TTL/quota policy only for generated caches. User photo retention is opt-in."""
import os
from pathlib import Path
import time
from backend.utils.execution import check_budget

class CachePolicy:
    def __init__(self, directory, *, ttl, max_bytes, suffixes, temporary=('.tmp', '.part'), temp_ttl=3600, temporary_prefixes=()):
        self.directory = Path(directory)
        self.ttl, self.max_bytes, self.suffixes = ttl, max_bytes, suffixes
        self.temporary, self.temp_ttl = temporary, temp_ttl
        self.temporary_prefixes = temporary_prefixes

    def prune(self, protected=(), paired=False):
        protected = {Path(p).resolve() for p in protected}
        protected_stems = {p.stem for p in protected} if paired else set()
        now = time.time()
        groups = {}
        removed = 0
        if not self.directory.exists(): return removed
        for path in self.directory.iterdir():
            check_budget()
            try:
                if path.is_symlink() or not path.is_file(): continue
                stat = path.stat()
                temporary = any(path.name.endswith(suffix) for suffix in self.temporary) or path.name.startswith(self.temporary_prefixes)
                if temporary:
                    if now - stat.st_mtime > self.temp_ttl and path.resolve() not in protected:
                        path.unlink()
                        removed += 1
                    continue
                if path.suffix not in self.suffixes: continue
                key = path.stem if paired else path.name
                groups.setdefault(key, []).append((path, stat))
            except OSError:
                continue
        total = sum(stat.st_size for group in groups.values() for _, stat in group)
        ordered = sorted(groups.values(), key=lambda group: max(stat.st_mtime for _, stat in group))
        for group in ordered:
            if any(path.resolve() in protected or path.stem in protected_stems for path, _ in group):
                continue
            expired = self.ttl > 0 and now - max(stat.st_mtime for _, stat in group) > self.ttl
            over_quota = self.max_bytes > 0 and total > self.max_bytes
            if not expired and not over_quota: continue
            for path, stat in group:
                check_budget()
                try:
                    path.unlink()
                    total -= stat.st_size
                    removed += 1
                except OSError:
                    pass
        return removed


def maintain(backend):
    from backend.paths import MUSIC_DIR
    from backend.hardware.camera_service import SCREENSHOT_DIR
    tts = getattr(backend, 'tts', None)
    if tts:
        # Keep audio used by the active speech; avoid racing the next sentence.
        with tts._lock:
            if not tts.is_speaking:
                CachePolicy(tts.cache_dir, ttl=float(os.getenv('TTS_CACHE_TTL_DAYS', '7'))*86400,
                            max_bytes=int(os.getenv('TTS_CACHE_MAX_MB', '128'))*1024**2,
                            suffixes=('.mp3',)).prune()
    CachePolicy(Path(MUSIC_DIR)/'.stream_cache', ttl=float(os.getenv('MUSIC_CACHE_TTL_DAYS', '30'))*86400,
                max_bytes=int(os.getenv('MUSIC_CACHE_MAX_MB', '512'))*1024**2,
                suffixes=('.json', '.m4a', '.mp3', '.webm', '.opus', '.audio')).prune(
                    protected=list(getattr(getattr(backend, '_music_stream', None), 'leases', {}).copy()), paired=True)
    # No quota automatically removes personal photos. Explicit days enables retention.
    days = float(os.getenv('PHOTO_RETENTION_DAYS', '0'))
    CachePolicy(SCREENSHOT_DIR, ttl=days*86400, max_bytes=0, suffixes=('.jpg', '.png'),
                temporary=('.tmp',), temporary_prefixes=('vision-',), temp_ttl=3600).prune()
