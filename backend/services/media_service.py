"""Local music lookup, downloads, stream metadata and playback.

Methods operate on the shared MirrorBackend instance; construction and state
ownership remain in mirror_server.py during this structural extraction.
"""

import asyncio
import os
import re
import time
import urllib.parse
from typing import Any, Dict, Optional

from backend.paths import MUSIC_DIR
from backend.utils.text import _remove_vietnamese_accents

try:
    import yt_dlp
    HAS_YTDLP = True
except ImportError:
    yt_dlp = None
    HAS_YTDLP = False


class MediaServiceMixin:
    """Local music lookup, downloads, stream metadata and playback."""

    def _is_valid_music_file(self, fname: str) -> bool:
        """Kiểm tra tệp âm thanh có phải bài hát hợp lệ hay không (loại bỏ tệp podcast, truyện, video hướng dẫn, v.v.)"""
        if fname.endswith(".part"):
            return False
        base = os.path.splitext(fname)[0]
        # Bỏ qua các file tên thuần 11 ký tự mã video YouTube không có khoảng trắng
        if len(base) == 11 and " " not in base:
            return False
        f_lower = fname.lower()
        junk_keywords = ["truyện", "truyen", "audi mmi", "how to enable", "trong sinh", "đ.út súng", "học sinh nghèo", "trọng sinh"]
        if any(k in f_lower for k in junk_keywords):
            return False
        return True

    def find_local_music_track(self, title: Optional[str] = "", artist: Optional[str] = "") -> Optional[Dict[str, str]]:
        """
        Tìm kiếm chính xác bài hát trong kho nhạc cục bộ (Local Music Matcher):
        - So khớp token loại bỏ dấu tiếng Việt và ký tự đặc biệt.
        - Trả về thông tin bài hát nếu độ khớp >= 50%.
        - Trả về None nếu không tìm thấy.
        """
        music_dir = MUSIC_DIR
        if not os.path.exists(music_dir):
            return None

        files = [
            f for f in os.listdir(music_dir)
            if f.lower().endswith((".mp3", ".wav", ".ogg", ".m4a")) and self._is_valid_music_file(f)
        ]
        if not files:
            return None

        def _clean_str(s: str) -> str:
            s = _remove_vietnamese_accents(s).lower()
            return re.sub(r"[^\w\s]", " ", s)

        raw_query = f"{title or ''} {artist or ''}".strip()
        q_tokens = set(_clean_str(raw_query).split())
        stop_words = {"bai", "hat", "ca", "khuc", "nhac", "cua", "cho", "nghe", "bat", "mo", "phat", "toi", "di", "sample", "chill"}
        meaningful = q_tokens - stop_words

        if not meaningful:
            return None

        best_f = None
        best_score = 0.0
        for f in files:
            fname_no_ext = os.path.splitext(f)[0]
            f_tokens = set(_clean_str(fname_no_ext).split())
            matched = meaningful.intersection(f_tokens)
            score = len(matched) / len(meaningful)
            if score > best_score:
                best_score = score
                best_f = f

        if best_f and best_score >= 0.5:
            fname_clean = os.path.splitext(best_f)[0]
            fname_clean = re.sub(r"\[.*?\]|\(.*?\)|｜.*|\|.*", "", fname_clean).strip()
            clean_title = (title or fname_clean).title()
            return {
                "title": clean_title,
                "artist": artist or "Thư viện nhạc",
                "audio_url": f"/modules/MMM-StateControl/music/{best_f}"
            }
        return None

    def get_random_music_track(self) -> Dict[str, str]:
        """Chọn ngẫu nhiên một bài hát giai điệu thư giãn từ kho nhạc đã lọc sạch"""
        music_dir = MUSIC_DIR
        if os.path.exists(music_dir):
            files = [
                f for f in os.listdir(music_dir)
                if f.lower().endswith((".mp3", ".wav", ".ogg", ".m4a")) and self._is_valid_music_file(f)
            ]
            if files:
                import random
                chosen = random.choice(files)
                fname_clean = os.path.splitext(chosen)[0]
                fname_clean = re.sub(r"\[.*?\]|\(.*?\)|｜.*|\|.*", "", fname_clean).strip()
                return {
                    "title": (fname_clean or "Giai điệu thư giãn").strip().title(),
                    "artist": "Gương thông minh",
                    "audio_url": f"/modules/MMM-StateControl/music/{chosen}"
                }
        return {
            "title": "Lo-Fi Chillhop Beats",
            "artist": "Chill Radio 24/7",
            "audio_url": "https://streams.ilovemusic.de/iloveradio17.mp3"
        }

    def _extract_stream_info(self, query: str) -> Optional[Dict[str, Any]]:
        """Trích xuất siêu tốc thông tin luồng âm thanh YouTube (download=False) trong ~1.5s"""
        if not HAS_YTDLP:
            print("[!] Chưa cài đặt yt_dlp để trích xuất luồng.")
            return None

        # Kiểm tra cache trong vòng 15 phút
        now = time.time()
        if query in self._stream_cache:
            cached_info, cached_t = self._stream_cache[query]
            if now - cached_t < 900:
                return cached_info

        search_q = f"{query} audio"
        ydl_opts = {
            'format': 'bestaudio[ext=m4a]/bestaudio/best',
            'noplaylist': True,
            'quiet': True,
            'no_warnings': True,
            'default_search': 'ytsearch1',
            'socket_timeout': 6,
            'retries': 2,
        }

        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(search_q, download=False)
                if not info:
                    return None
                if 'entries' in info and info['entries']:
                    info = info['entries'][0]
                self._stream_cache[query] = (info, now)
                return info
        except Exception as e:
            print(f"[!] Lỗi trích xuất luồng âm thanh '{query}': {e}")
            return None

    def _download_music_track(self, title: str, artist: str = "") -> Optional[Dict[str, str]]:
        """Tải bài hát chính xác từ YouTube về thư mục modules/MMM-StateControl/music/ để nghe lần này và lưu vĩnh viễn"""
        if not HAS_YTDLP:
            print("[!] Không có thư viện yt_dlp để tải nhạc.")
            return None

        music_dir = MUSIC_DIR
        os.makedirs(music_dir, exist_ok=True)

        query = f"{title} {artist}".strip()
        search_q = f"{query} audio"
        print(f"[🎵 Music Downloader] Bắt đầu tìm kiếm & tải bài hát: '{query}'...")

        ydl_opts = {
            'format': 'bestaudio[ext=m4a]/bestaudio[ext=mp3]/bestaudio/best',
            'outtmpl': os.path.join(music_dir, '%(title)s.%(ext)s'),
            'noplaylist': True,
            'quiet': True,
            'no_warnings': True,
            'default_search': 'ytsearch1'
        }

        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(search_q, download=True)
                if not info:
                    return None
                if 'entries' in info and info['entries']:
                    info = info['entries'][0]

                target_file = ydl.prepare_filename(info)
                base, _ = os.path.splitext(target_file)
                real_file = None
                for ext in ['.m4a', '.mp3', '.webm', '.opus', '.ogg', '']:
                    candidate = base + ext
                    if os.path.exists(candidate) and os.path.getsize(candidate) > 10000:
                        real_file = candidate
                        break

                if not real_file and os.path.exists(target_file):
                    real_file = target_file

                if not real_file:
                    # Tìm file mới nhất được tải về trong music_dir trong 90 giây qua
                    recent_files = [
                        os.path.join(music_dir, f) for f in os.listdir(music_dir)
                        if f.lower().endswith(('.mp3', '.m4a', '.ogg', '.webm')) and not f.endswith('.part')
                    ]
                    if recent_files:
                        latest = max(recent_files, key=os.path.getmtime)
                        if time.time() - os.path.getmtime(latest) < 90:
                            real_file = latest

                if real_file:
                    fname = os.path.basename(real_file)
                    downloaded_title = info.get("title") or title
                    downloaded_artist = info.get("uploader") or info.get("channel") or artist or "YouTube"
                    clean_title = re.sub(r"\[.*?\]|\(.*?\)|｜.*|\|.*", "", downloaded_title).strip()
                    print(f"[🎵 Music Downloader] Đã tải thành công: '{fname}' (Khớp: '{clean_title}')")
                    return {
                        "title": clean_title or title,
                        "artist": downloaded_artist,
                        "audio_url": f"/modules/MMM-StateControl/music/{fname}"
                    }
        except Exception as e:
            print(f"[!] Lỗi khi tải bài hát '{query}': {e}")
            return None
        return None

    def get_music_track(self, title: Optional[str] = "", artist: Optional[str] = "") -> Dict[str, str]:
        """Hàm tìm kiếm đồng bộ tương thích ngược (ưu tiên kho nhạc, sau đó mới ngẫu nhiên)"""
        safe_title = (title or "").strip()
        safe_artist = (artist or "").strip()
        if safe_title:
            local = self.find_local_music_track(safe_title, safe_artist)
            if local:
                return local
        return self.get_random_music_track()

    async def play_media(
        self,
        title: Optional[str] = "Bài hát",
        artist: Optional[str] = "Ca sĩ",
        state: str = "playing",
        audio_url: Optional[str] = None,
        response_text: Optional[str] = None
    ):
        """
        ACTION 'PLAY_MEDIA':
        Phát nhạc thật và cập nhật Trình phát nhạc mini ở [BOTTOM_RIGHT].
        - Nếu bài hát đã có trong kho: Phát tức thì (<1ms).
        - Nếu bài hát chưa có: Thông báo rõ ràng, tải đúng bài từ YouTube về kho nhạc và phát ngay khi tải xong.
        - Lần sau yêu cầu lại, bài hát đã có sẵn trong kho nhạc và sẽ phát tức thì không cần tải lại!
        """
        self.current_state = 1
        safe_title = (title or "Bài hát").strip()
        safe_artist = (artist or "Ca sĩ").strip()
        state = str(state or "playing").lower()

        # 1. Trạng thái DỪNG / TẮT NHẠC
        if state in ["stopped", "stop", "paused", "pause"]:
            payload = {
                "action": "PLAY_MEDIA",
                "title": safe_title,
                "artist": safe_artist,
                "state": state,
                "audio_url": ""
            }
            if response_text:
                payload["response_text"] = response_text
            await self.broadcast(payload)
            if self.tts and response_text:
                self.tts.speak(response_text, wait=False, on_finish=self._create_tts_finish_callback())
            print(f"[-> Action PLAY_MEDIA] Đã dừng phát nhạc.")
            return

        # 2. Đã có sẵn link audio (ví dụ luồng stream bên ngoài truyền vào)
        if audio_url:
            payload = {
                "action": "PLAY_MEDIA",
                "title": safe_title,
                "artist": safe_artist,
                "state": "playing",
                "audio_url": audio_url
            }
            if response_text:
                payload["response_text"] = response_text
            await self.broadcast(payload)
            return

        # 3. Kiểm tra xem người dùng yêu cầu nhạc chung chung hay bài hát cụ thể
        generic_names = ["", "bài hát", "bai hat", "ca khúc", "ca khuc", "nhạc", "nhac", "sample chill", "giai điệu thư giãn", "nhạc thư giãn", "thư giãn"]
        is_generic = not safe_title or safe_title.lower() in generic_names

        # 3.1. Yêu cầu chung ("bật nhạc", "nghe nhạc", "mở nhạc"):
        if is_generic:
            track = self.get_random_music_track()
            clean_title = track.get("title") or "Giai điệu thư giãn"
            play_msg = f"Đang phát bài '{clean_title}' từ kho nhạc cho bạn."
            payload = {
                "action": "PLAY_MEDIA",
                "title": clean_title,
                "artist": track.get("artist") or "Gương thông minh",
                "state": "playing",
                "audio_url": track["audio_url"],
                "response_text": play_msg
            }
            await self.broadcast(payload)
            if self.tts:
                self.tts.speak(play_msg, wait=False, on_finish=self._create_tts_finish_callback())
            print(f"[-> Action PLAY_MEDIA] Phát ngẫu nhiên: {clean_title} | Audio: {track['audio_url']}")
            return

        # 3.2. Yêu cầu bài hát cụ thể: Tìm trong kho nhạc cục bộ
        local_track = self.find_local_music_track(safe_title, safe_artist)
        if local_track:
            found_title = local_track["title"]
            play_msg = f"Đang phát bài '{found_title}' từ kho nhạc."
            payload = {
                "action": "PLAY_MEDIA",
                "title": found_title,
                "artist": local_track["artist"],
                "state": "playing",
                "audio_url": local_track["audio_url"],
                "response_text": play_msg
            }
            await self.broadcast(payload)
            if self.tts:
                self.tts.speak(play_msg, wait=False, on_finish=self._create_tts_finish_callback())
            print(f"[-> Action PLAY_MEDIA] Tìm thấy trong kho: {found_title} | Audio: {local_track['audio_url']}")
            return

        # 3.3. Chưa có trong kho: Bắt đầu Streaming Proxy siêu tốc (phát nhạc ngay sau ~2 - 3s)
        query = f"{safe_title} {safe_artist}".strip()
        print(f"[-> Action PLAY_MEDIA] Chưa có trong kho local. Bắt đầu trích xuất luồng phát tức thì: '{query}'...")

        loop = asyncio.get_running_loop()
        info = await loop.run_in_executor(None, self._extract_stream_info, query)

        if info and info.get("url"):
            raw_title = info.get("title") or safe_title
            clean_title = re.sub(r"\[.*?\]|\(.*?\)|｜.*|\|.*", "", raw_title).strip()
            final_artist = info.get("uploader") or info.get("channel") or (safe_artist if safe_artist != "Ca sĩ" else "YouTube")
            stream_url = f"http://localhost:{self.http_port}/stream_music?q={urllib.parse.quote(query)}"
            success_msg = f"Đang phát bài '{clean_title}' cho bạn."

            payload = {
                "action": "PLAY_MEDIA",
                "title": clean_title,
                "artist": final_artist,
                "state": "playing",
                "audio_url": stream_url,
                "response_text": success_msg
            }
            await self.broadcast(payload)
            if self.tts:
                self.tts.speak(f"Đang phát bài {clean_title} cho bạn.", wait=False, on_finish=self._create_tts_finish_callback())
            print(f"[-> Action PLAY_MEDIA] ⚡ Khởi chạy Streaming Proxy sau ~2s: '{clean_title}' | Audio: {stream_url}")
        else:
            fail_msg = f"Rất tiếc, gương không thể tìm thấy bài hát '{safe_title}' trên mạng lúc này. Bạn hãy thử bài khác nhé."
            await self.broadcast({
                "action": "PLAY_MEDIA",
                "title": safe_title,
                "artist": "Không tìm thấy",
                "state": "stopped",
                "audio_url": "",
                "response_text": fail_msg
            })
            if self.tts:
                self.tts.speak(fail_msg, wait=False, on_finish=self._create_tts_finish_callback())
            print(f"[-> Action PLAY_MEDIA] Không tìm thấy luồng cho bài: '{safe_title}'")
