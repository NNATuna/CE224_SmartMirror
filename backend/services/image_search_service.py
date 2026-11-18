"""Web image lookup and knowledge card enrichment.

Methods operate on the shared MirrorBackend instance; construction and state
ownership remain in mirror_server.py during this structural extraction.
"""

import asyncio
import html
import json
import re
import ssl
from backend.utils.dates import local_now
from backend.utils.execution import run_blocking, remaining, check_budget, setting, sdk_http_options
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional


def _verify_image_url(url: str, timeout: float = 2.0) -> bool:
    """Kiểm tra tiền trạm xác thực URL hình ảnh còn hoạt động tốt và trả về định dạng ảnh hợp lệ"""
    if not url or not url.startswith("http"):
        return False
    try:
        ctx = ssl.create_default_context()
        req = urllib.request.Request(
            url,
            headers={
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36',
                'Accept': 'image/avif,image/webp,image/apng,image/svg+xml,image/*,*/*;q=0.8'
            }
        )
        with urllib.request.urlopen(req, timeout=remaining(timeout), context=ctx) as resp:
            if resp.status == 200:
                ctype = resp.headers.get('Content-Type', '').lower()
                clength = resp.headers.get('Content-Length')
                if clength and int(clength) < 3000:
                    return False
                if any(t in ctype for t in ['image/', 'application/octet-stream']) or 'bing.net' in url or 'wikimedia.org' in url:
                    return True
    except Exception:
        pass
    return False


class ImageSearchServiceMixin:
    """Web image lookup and knowledge card enrichment."""

    def fetch_web_image(self, query: str, english_keyword: Optional[str] = None, entity_name: Optional[str] = None) -> str:
        """
        Tìm kiếm hình ảnh thực tế chất lượng cao qua hệ thống Multi-tier xác thực trước (Pre-flight Verification):
        1. Làm sạch truy vấn: trích xuất từ khóa cốt lõi (bỏ lượng từ 'con', 'loài', 'chú', 'chiếc', 'tìm ảnh'...).
        2. Tier 1 (Wikimedia Commons qua Wikipedia API):
           - Chuẩn bách khoa toàn thư, ảnh phân giải cao (1280px), không bản quyền, không bao giờ chặn hotlink, CDN toàn cầu.
           - Tiêu chuẩn User-Agent tuân thủ Wikimedia API etiquette.
        3. Tier 2 (Bing Images Edge CDN qua English Keyword):
           - Nếu có english_keyword (e.g. 'water buffalo', 'dog breeds', 'eiffel tower paris', 'asian elephant'):
           - Chuyển đổi turl của Microsoft CDN sang phân giải cao 1200x800 (&w=1200&h=800&c=7&rs=1).
           - Tốc độ tải dưới 50ms, không CORS, không chặn 403, ảnh từ kho ảnh quốc tế cực chuẩn xác.
        4. Tier 3: thử Bing với từ khóa tiếng Việt.
        Không tìm thấy ảnh phù hợp thì trả None; không thay bằng ảnh cố định.
        URL tìm được được kiểm tra khả năng tải trước khi trả về.
        """
        raw_q = (query or "").strip()
        if not raw_q:
            return None

        # Loại bỏ các tiền tố yêu cầu
        clean_q = re.sub(r"^(cho tôi xem ảnh|cho xem ảnh|xem ảnh|tìm ảnh|tìm hình ảnh|tìm kiếm ảnh|hình ảnh|xem hình|tìm hình|cho xem|ảnh|hình)\s*(về)?\s*", "", raw_q, flags=re.I).strip()
        # Loại bỏ các lượng từ tiếng Việt ("loài chó" -> "chó", "con trâu" -> "trâu")
        clean_name = re.sub(r"^(loài|giống|con|chú|chiếc|cái|bức|những chú|những con)\s+", "", clean_q, flags=re.I).strip()
        if not clean_name:
            clean_name = clean_q or raw_q

        wiki_title = entity_name or clean_name.capitalize()
        # Chuẩn hóa tên cho Wikipedia (bỏ lượng từ)
        clean_wiki_title = re.sub(r"^(loài|giống|con|chú|chiếc|cái)\s+", "", wiki_title, flags=re.I).strip().capitalize()

        # ==============================================================
        # TIER 1: Wikipedia Tiếng Việt / Wikimedia Commons (1280px CDN)
        # ==============================================================
        for try_title in [clean_wiki_title, clean_name.capitalize()]:
            check_budget()
            try:
                ua = "SmartMirrorAssistant/2.0 (https://github.com/MichMich/MagicMirror; info@smartmirror.local) Python-urllib/3.14"
                url = f"https://vi.wikipedia.org/w/api.php?action=query&format=json&prop=pageimages|extracts&titles={urllib.parse.quote(try_title)}&pithumbsize=1280&exintro=1&explaintext=1"
                req = urllib.request.Request(url, headers={'User-Agent': ua})
                ctx = ssl.create_default_context()
                with urllib.request.urlopen(req, timeout=remaining(3.5), context=ctx) as resp:
                    data = json.loads(resp.read().decode('utf-8'))
                    pages = data.get('query', {}).get('pages', {})
                    for pid, pdata in pages.items():
                        if pid == "-1":
                            continue
                        thumb = pdata.get('thumbnail', {}).get('source')
                        if thumb and _verify_image_url(thumb):
                            print(f"[🔍 Tier 1 Wikimedia Commons] Tìm thấy ảnh cho '{try_title}': {thumb}")
                            return thumb
            except Exception:
                pass

        # ==============================================================
        # TIER 2: Bing Images Edge CDN với English Keyword (Độ chuẩn xác cao nhất)
        # ==============================================================
        target_en = english_keyword or (clean_name if clean_name.isascii() else None)
        if target_en:
            try:
                b_url = f"https://www.bing.com/images/search?q={urllib.parse.quote(target_en)}&scenario=ImageBasicHover"
                b_req = urllib.request.Request(b_url, headers={
                    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36'
                })
                ctx = ssl.create_default_context()
                with urllib.request.urlopen(b_req, timeout=remaining(4.0), context=ctx) as b_resp:
                    content = b_resp.read().decode('utf-8', errors='ignore')
                    matches = re.findall(r'class="iusc"[^>]*?m="([^"]+)"', content)
                    for m in matches[:6]:
                        decoded = html.unescape(m)
                        try:
                            d = json.loads(decoded)
                            turl = d.get('turl')
                            if turl:
                                high_res_cdn = re.sub(r'&pid=.*', '&w=1200&h=800&c=7&rs=1', turl)
                                if _verify_image_url(high_res_cdn):
                                    print(f"[🔍 Tier 2 Bing CDN (EN)] Tìm thấy ảnh cho '{target_en}': {high_res_cdn}")
                                    return high_res_cdn
                        except Exception:
                            continue
            except Exception as e:
                print(f"[!] Lỗi Tier 2 Bing EN: {e}")

        # ==============================================================
        # TIER 3: Bing Images Edge CDN với Từ khóa Tiếng Việt
        # ==============================================================
        try:
            vi_search = f"hình ảnh {clean_name}"
            b_url = f"https://www.bing.com/images/search?q={urllib.parse.quote(vi_search)}&setlang=vi&cc=VN&scenario=ImageBasicHover"
            b_req = urllib.request.Request(b_url, headers={
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36',
                'Accept-Language': 'vi-VN,vi;q=0.9'
            })
            ctx = ssl.create_default_context()
            with urllib.request.urlopen(b_req, timeout=remaining(4.0), context=ctx) as b_resp:
                content = b_resp.read().decode('utf-8', errors='ignore')
                matches = re.findall(r'class="iusc"[^>]*?m="([^"]+)"', content)
                for m in matches[:6]:
                    decoded = html.unescape(m)
                    try:
                        d = json.loads(decoded)
                        turl = d.get('turl')
                        if turl:
                            high_res_cdn = re.sub(r'&pid=.*', '&w=1200&h=800&c=7&rs=1', turl)
                            if _verify_image_url(high_res_cdn):
                                print(f"[🔍 Tier 3 Bing CDN (VI)] Tìm thấy ảnh cho '{clean_name}': {high_res_cdn}")
                                return high_res_cdn
                    except Exception:
                        continue
        except Exception as e:
            print(f"[!] Lỗi Tier 3 Bing VI: {e}")

        # ==============================================================
        # Không có kết quả: báo unavailable thay vì trả ảnh mẫu.
        # ==============================================================
        return None

    async def enrich_entity_knowledge(
        self,
        query: str,
        entity_name: Optional[str] = None,
        summary: Optional[str] = None,
        facts: Optional[List[str]] = None,
        english_keyword: Optional[str] = None,
        scientific_name: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Đảm bảo thẻ tri thức luôn có nội dung phong phú, chuẩn xác và lôi cuốn:
        Nếu NLU chưa cung cấp đủ tóm tắt hoặc gọi từ phím tắt nhanh, hàm này sẽ gọi Gemini
        sinh tri thức thực thể tức thì trong 0.5s.
        """
        needs_enrichment = not summary or len(summary.strip()) < 25 or any(w in (summary or "").lower() for w in ["hiển thị hình ảnh", "tìm kiếm cho", "đã tìm thấy hình ảnh"])
        if not needs_enrichment:
            return {
                "entity_name": entity_name or query.title(),
                "english_keyword": english_keyword or query,
                "scientific_name": scientific_name or "",
                "summary": summary,
                "facts": facts or []
            }

        # Nếu có Gemini AI, tạo hồ sơ tri thức chi tiết
        if self.ai and self.ai.is_api_active():
            clean_q = re.sub(r"^(cho tôi xem ảnh|cho xem ảnh|xem ảnh|tìm ảnh|hình ảnh|xem hình|tìm hình|cho xem)\s*(về)?\s*", "", query, flags=re.I).strip()
            prompt = (
                f"Người dùng tìm kiếm thông tin/hình ảnh về: '{clean_q}'.\n"
                f"Hãy tạo nội dung Thẻ Tri Thức Thông Minh (Knowledge Card) trên Gương MagicMirror.\n"
                f"Trả về DUY NHẤT định dạng JSON thuần túy (không bọc trong markdown block):\n"
                f"{{\n"
                f'  "entity_name": "Tên chuẩn tiếng Việt (ví dụ: Con Trâu (Trâu Nước), Tháp Eiffel)",\n'
                f'  "english_keyword": "từ khóa tiếng Anh chuẩn xác để tìm ảnh chất lượng cao (ví dụ: water buffalo, eiffel tower paris)",\n'
                f'  "scientific_name": "Tên khoa học hoặc phân loại/địa danh",\n'
                f'  "summary": "Đoạn văn 2-3 câu súc tích, chuẩn xác, hấp dẫn về đặc điểm, nguồn gốc, tập tính hoặc ý nghĩa văn hóa",\n'
                f'  "facts": ["Fact 1", "Fact 2", "Fact 3"]\n'
                f"}}"
            )
            for m in ["gemini-flash-lite-latest", "gemini-3.5-flash-lite"]:
                try:
                    def enrich(model=m):
                        from google.genai import types
                        return self.ai.client.models.generate_content(model=model, contents=prompt,
                            config=types.GenerateContentConfig(http_options=sdk_http_options()))
                    res = await run_blocking(enrich, key='image.enrich', timeout=setting('PROVIDER_TIMEOUT', 4), breaker=True)
                    if res and res.text:
                        raw = res.text.strip()
                        raw = re.sub(r"^```(?:json)?\n", "", raw)
                        raw = re.sub(r"\n```$", "", raw)
                        d = json.loads(raw)
                        return {
                            "entity_name": d.get("entity_name") or query.title(),
                            "english_keyword": d.get("english_keyword") or query,
                            "scientific_name": d.get("scientific_name") or "",
                            "summary": d.get("summary") or f"Thông tin tổng quan về {query.title()}.",
                            "facts": d.get("facts") or []
                        }
                except Exception:
                    continue

        # Fallback offline
        clean_title = query.title()
        return {
            "entity_name": entity_name or clean_title,
            "english_keyword": english_keyword or query,
            "scientific_name": scientific_name or "Thực thể / Kiến thức bách khoa",
            "summary": summary or "Chưa có thông tin bổ sung được xác minh cho chủ đề này.",
            "facts": facts or []
        }

    async def search_web_image(
        self,
        query: str,
        image_url: Optional[str] = None,
        caption: str = "",
        entity_name: Optional[str] = None,
        subtitle: Optional[str] = None,
        summary: Optional[str] = None,
        facts: Optional[List[str]] = None,
        english_keyword: Optional[str] = None,
        response_text: str = ""
    ):
        """
        ACTION 'SEARCH (web_image)':
        Hiển thị Thẻ Tri Thức & Hình Ảnh Toàn Diện (Knowledge & Visual Card) ở [MIDDLE_CENTER]:
        - Tự động làm giàu kiến thức thực thể (Tên gọi, Danh mục/Tên khoa học, Tóm tắt 2-3 câu, Sự thật thú vị).
        - Tìm kiếm và xác thực ảnh thực tế qua hệ thống Multi-tier CDN (Wikimedia Commons / Bing CDN / Unsplash).
        - Gửi trọn vẹn dữ liệu cho giao diện gương MMM-StateControl hiển thị kính mờ cao cấp.
        """
        self.current_state = 1

        # 1. Tự động bổ sung tri thức nếu thiếu
        enriched = await self.enrich_entity_knowledge(
            query=query,
            entity_name=entity_name,
            summary=summary,
            facts=facts,
            english_keyword=english_keyword,
            scientific_name=subtitle
        )
        resolved_name = enriched.get("entity_name") or entity_name or query.title()
        resolved_subtitle = enriched.get("scientific_name") or subtitle or ""
        resolved_summary = enriched.get("summary") or summary or ""
        resolved_facts = enriched.get("facts") or facts or []
        resolved_en = enriched.get("english_keyword") or english_keyword

        # 2. Tìm ảnh chất lượng cao đã qua tiền trạm xác thực
        if not image_url or "photo-1511739001486-6bfe10ce785f" in image_url or "photo-1543466835-00a7907e9de1" in image_url:
            image_url = await run_blocking(
                self.fetch_web_image,
                query, key='image.search', timeout=setting('IMAGE_TIMEOUT', 10),
                english_keyword=resolved_en,
                entity_name=resolved_name
            )

        if not image_url:
            await self.broadcast({'action': 'SEARCH', 'target': 'web_image', 'status': 'unavailable',
                                  'source': 'web_image_search', 'query': query, 'image_url': None,
                                  'observed_at': local_now().isoformat(),
                                  'response_text': 'Không tìm thấy hình ảnh phù hợp lúc này.'})
            await self.ai_speak('Không tìm thấy hình ảnh phù hợp lúc này.')
            return
        payload = {
            "action": "SEARCH",
            "status": "available",
            "source": "web_image_search",
            "observed_at": local_now().isoformat(),
            "target": "web_image",
            "query": query,
            "entity_name": resolved_name,
            "subtitle": resolved_subtitle,
            "scientific_name": resolved_subtitle,
            "image_url": image_url,
            "summary": resolved_summary,
            "facts": resolved_facts,
            "caption": caption or (f"Hình ảnh và thông tin về {resolved_name}"),
            "response_text": response_text or f"Dưới đây là hình ảnh và thông tin về {resolved_name}."
        }

        await self.broadcast(payload)
        print(f"[-> Action SEARCH] Thẻ Tri Thức '{resolved_name}': {image_url}")
