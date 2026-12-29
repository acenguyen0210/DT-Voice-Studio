"""Trích xuất nội dung bài viết sạch từ URL (kèm phòng chống SSRF).

Adapted from pnnbao97/VieNeu-TTS `src/vieneu_utils/url_extract.py` (Apache-2.0),
bổ sung lớp chặn SSRF nghiêm ngặt: chỉ chấp nhận http/https, phân giải toàn bộ
IP DNS và từ chối mọi địa chỉ loopback, private, link-local, multicast, reserved
(kể cả khi server trả redirect 3xx).
"""
from __future__ import annotations

import ipaddress
import json
import socket
import urllib.error
import urllib.request
from urllib.parse import urljoin, urlparse

import trafilatura

MAX_HTML_BYTES = 5 * 1024 * 1024  # 5 MB cap chống DoS bộ nhớ
MAX_REDIRECTS = 4
_USER_AGENT = "Mozilla/5.0 (compatible; DT-Voice-Studio/1.0)"


def _is_forbidden_ip(ip_str: str) -> bool:
    try:
        ip = ipaddress.ip_address(ip_str)
    except ValueError:
        return True
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def _validate_public_url(url: str) -> tuple[str | None, str | None]:
    """Kiểm tra scheme + hostname + toàn bộ bản ghi DNS đều là IP công khai."""
    if not url or not isinstance(url, str):
        return None, "URL không được để trống."
    url = url.strip()
    try:
        parsed = urlparse(url)
    except Exception:
        return None, "Định dạng URL không hợp lệ."

    if parsed.scheme not in ("http", "https"):
        return None, "URL phải bắt đầu bằng http:// hoặc https://."
    host = (parsed.hostname or "").strip().lower()
    if not host:
        return None, "URL thiếu tên miền hợp lệ."
    if host in ("localhost", "localhost.localdomain") or host.endswith(".local"):
        return None, "Không được phép truy cập địa chỉ mạng cục bộ."

    # Nếu hostname là IP trực tiếp, kiểm tra ngay trước khi gọi DNS.
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        if _is_forbidden_ip(host):
            return None, "Không được phép truy cập địa chỉ IP nội bộ hoặc riêng tư."

    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError:
        return None, "Không thể phân giải tên miền của URL này."

    if not infos:
        return None, "Không tìm thấy địa chỉ IP cho tên miền này."

    for info in infos:
        ip_str = info[4][0]
        if _is_forbidden_ip(ip_str):
            return None, "URL trỏ tới địa chỉ mạng nội bộ hoặc riêng tư nên bị chặn."
    return url, None


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _fetch_public_html(url: str, timeout: int = 15) -> str:
    """Tải HTML theo từng bước chuyển hướng, kiểm tra SSRF lại ở MỖI hop."""
    from dt_core.paths import https_context

    opener = urllib.request.build_opener(
        _NoRedirect(),
        urllib.request.HTTPSHandler(context=https_context()),
    )
    current = url
    for _ in range(MAX_REDIRECTS + 1):
        checked, err = _validate_public_url(current)
        if err or not checked:
            raise ValueError(err or "URL không hợp lệ.")
        req = urllib.request.Request(
            checked,
            headers={"User-Agent": _USER_AGENT, "Accept": "text/html,application/xhtml+xml,*/*;q=0.8"},
        )
        try:
            with opener.open(req, timeout=timeout) as resp:
                raw = resp.read(MAX_HTML_BYTES + 1)
                if len(raw) > MAX_HTML_BYTES:
                    raise ValueError("Trang web quá lớn để trích xuất (> 5 MB).")
                charset = resp.headers.get_content_charset() or "utf-8"
                return raw.decode(charset, errors="replace")
        except urllib.error.HTTPError as e:
            if e.code in (301, 302, 303, 307, 308):
                loc = e.headers.get("Location")
                if not loc:
                    raise ValueError("Chuyển hướng không hợp lệ.") from e
                current = urljoin(checked, loc)
                continue
            raise ValueError(f"Trang web trả về mã lỗi HTTP {e.code}.") from e
    raise ValueError("Quá nhiều lần chuyển hướng URL.")


def extract_text_from_url(url: str, max_chars: int = 50_000) -> dict:
    """Trích xuất tiêu đề và văn bản bài báo từ URL công khai.

    Trả về dict: ``{title, text, char_count, truncated, error}``.
    """
    checked, err = _validate_public_url(url)
    if err or not checked:
        return {"title": None, "text": None, "char_count": 0, "truncated": False, "error": err}

    try:
        html = _fetch_public_html(checked)
    except ValueError as e:
        return {"title": None, "text": None, "char_count": 0, "truncated": False, "error": str(e)}
    except Exception as e:
        return {
            "title": None,
            "text": None,
            "char_count": 0,
            "truncated": False,
            "error": f"Không tải được trang web: {e}",
        }

    if not html or not html.strip():
        return {
            "title": None,
            "text": None,
            "char_count": 0,
            "truncated": False,
            "error": "Không tải được nội dung từ URL này.",
        }

    text = trafilatura.extract(html, include_comments=False, include_tables=False)
    if not text or len(text.strip()) < 20:
        return {
            "title": None,
            "text": None,
            "char_count": 0,
            "truncated": False,
            "error": "Không trích xuất được nội dung văn bản từ trang web này.",
        }

    title = None
    metadata = trafilatura.extract(html, output_format="json", include_comments=False)
    if metadata:
        try:
            meta_dict = json.loads(metadata)
            title = meta_dict.get("title")
        except (json.JSONDecodeError, TypeError):
            pass

    text = text.strip()
    limit = max(50, min(int(max_chars), 200_000))
    truncated = len(text) > limit
    if truncated:
        text = text[:limit]

    return {
        "title": title,
        "text": text,
        "char_count": len(text),
        "truncated": truncated,
        "error": None,
    }
