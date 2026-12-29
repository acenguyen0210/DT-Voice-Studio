"""Studio Bài giảng & Video Kiến thức AI (Hybrid Slide + Full-Image Ken Burns).

Tính năng:
- 2 chế độ đầu vào:
  1. Dán kịch bản dài (3–15 phút) -> AI / bộ tách tiếng Việt tự chia từng cảnh,
     giữ nguyên 100% lời giảng, tự đề xuất bố cục (Full-ảnh AI / Chia đôi / Slide / Điểm nhấn)
     và viết prompt sinh ảnh tiếng Anh cho từng cảnh.
  2. Gõ chủ đề -> AI (Google Gemini / OpenAI / Ollama) hoặc Offline tự soạn dàn ý & lời giảng.
- Tự sinh ảnh minh họa AI cho từng cảnh hoặc hàng loạt qua Google Gemini
  (Imagen `:predict` hoặc Gemini Native Image `:generateContent`) và OpenAI (`/images/generations`),
  kèm chèn ảnh từ máy hoặc dựng slide đồ họa Full HD offline (16:9 / 9:16).
- Tổng hợp giọng đọc dùng chung thực thể GPU (`get_engine_instance`) + kiểm tra công thức toán
  LaTeX (`math_mode`) + đóng dấu nguồn `mark_synthetic` + nghe thử giọng từng cảnh.
- Dựng video MP4 hoàn chỉnh bằng FFmpeg: hiệu ứng chuyển động Ken Burns (`zoompan`),
  chuyển cảnh mượt (`xfade`), phụ đề tách theo từng câu ngắn đồng bộ giọng đọc, và nhạc nền
  tự tải (`.mp3/.wav`) có auto-ducking (`sidechaincompress`) tự hạ âm lượng khi có giọng nói.
"""
from __future__ import annotations

import asyncio
import base64
import io
import ipaddress
import json
import logging
import os
import re
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any, Callable, Literal, Optional

import numpy as np
import soundfile as sf
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from dt_core import ai_label, audio_mastering, paths as video_dubbing
from dt_core.lecture_renderer import SLIDE_THEMES, render_slide_png
from dt_core.paths import require_local_request
from dt_core.vieneu_utils.phonemize_text import preprocess_math
from dt_core.vieneu_utils.subtitles import Cue, to_srt

logger = logging.getLogger("omnivoice.dt.lecture")
require_this_machine = require_local_request()

_SLIDE_SPLIT_RE = re.compile(r"^\s*---\s*$", re.MULTILINE)
_ID_RE = re.compile(r"^[0-9a-f]{16,32}$")
_SAFE_NAME_RE = re.compile(r'[\\/:*?"<>|\x00-\x1f]+')
_FORMULA_INLINE_RE = re.compile(r"\$\$?([^$]+)\$\$?")
_NON_SPOKEN_TAG_RE = re.compile(
    r"\[\s*(?:cười|cuoi|thở dài|tho dai|hắng giọng|hang giong|nghỉ|nghi|ngừng|ngung|pause|"
    r"sfx\s*:[^\[\]]+|/?(?:vui vẻ|vui ve|hào hứng|hao hung|buồn|buon|trầm ấm|tram am|"
    r"thì thầm|thi tham|nhấn mạnh|nhan manh|khẩn trương|khan truong|điện thoại|dien thoai|"
    r"loa phát thanh|loa phat thanh|vang phòng|vang phong))[^\]]*\]",
    re.IGNORECASE,
)

_lock = threading.Lock()
_synth_lock = threading.Lock()

# In-memory async render job registry (bounded to latest 40 jobs).
_jobs_lock = threading.Lock()
_jobs: dict[str, dict[str, Any]] = {}
_job_cancels: dict[str, threading.Event] = {}
_job_procs: dict[str, Optional[subprocess.Popen]] = {}

LayoutType = Literal["slide", "full_image", "split", "quote"]
MotionType = Literal["zoom_in", "zoom_out", "pan_left", "pan_right", "static"]
TransitionType = Literal["fade", "fadeblack", "slideleft", "wipeleft", "none"]
ThemeType = Literal["teal_studio", "tech_dark", "chalkboard", "academic_light", "midnight"]


def lecture_dir() -> Path:
    from dt_core.paths import dt_data_dir

    return dt_data_dir() / "lecture_videos"


def ai_settings_path() -> Path:
    from dt_core.paths import dt_data_dir

    return dt_data_dir() / "lecture-ai.json"


def _load_ai_settings() -> dict[str, Any]:
    defaults = {
        "provider": "offline",
        "base_url": "https://api.openai.com/v1",
        "api_key": "",
        "text_model": "gpt-4o-mini",
        "image_model": "",
    }
    p = ai_settings_path()
    if not p.is_file():
        return defaults
    try:
        saved = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(saved, dict):
            defaults.update(saved)
    except (OSError, ValueError):
        pass
    return defaults


def _save_ai_settings(data: dict[str, Any]) -> None:
    p = ai_settings_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=p.parent, delete=False, suffix=".tmp") as f:
            tmp = Path(f.name)
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, p)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


def _mask_key(key: str) -> str:
    k = (key or "").strip()
    if not k:
        return ""
    if len(k) <= 8:
        return "****"
    return f"{k[:4]}...{k[-4:]}"


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Reject HTTP redirects so validated external image URLs cannot pivot to internal IPs."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D401
        raise urllib.error.HTTPError(
            req.full_url,
            code,
            f"Từ chối chuyển hướng (HTTP {code}) khi tải ảnh AI.",
            headers,
            fp,
        )


def _assert_public_host(host: str) -> None:
    try:
        ip = ipaddress.ip_address(host)
        ips = [ip]
    except ValueError:
        try:
            infos = socket.getaddrinfo(host, None)
        except OSError as exc:
            raise HTTPException(status_code=400, detail="Không thể phân giải tên miền AI API.") from exc
        ips = []
        for info in infos:
            addr = info[4][0]
            try:
                ips.append(ipaddress.ip_address(addr.split("%")[0]))
            except ValueError:
                continue
        if not ips:
            raise HTTPException(status_code=400, detail="Không tìm thấy địa chỉ IP hợp lệ cho AI API.")
    for ip in ips:
        if (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_reserved
            or ip.is_multicast
            or ip.is_unspecified
        ):
            raise HTTPException(status_code=400, detail="Không cho phép gọi địa chỉ IP nội bộ.")


def _validate_ai_url(url: str, *, allow_localhost: bool = True) -> str:
    u = (url or "").strip().rstrip("/")
    parsed = urllib.parse.urlparse(u)
    host = (parsed.hostname or "").lower()
    if allow_localhost and parsed.scheme == "http" and host in ("127.0.0.1", "localhost", "::1"):
        return u
    if parsed.scheme != "https" or not host:
        raise HTTPException(
            status_code=400,
            detail="Địa chỉ AI API phải dùng HTTPS (hoặc http://localhost cho Ollama cục bộ).",
        )
    _assert_public_host(host)
    return u


def _default_motion_for_layout(layout: str, idx: int) -> str:
    if layout == "full_image":
        cycle = ("zoom_in", "pan_right", "zoom_out", "pan_left")
        return cycle[idx % len(cycle)]
    if layout == "split":
        return "zoom_in" if idx % 2 == 0 else "static"
    return "static"


def _normalize_slide_dict(raw: dict[str, Any], idx: int) -> dict[str, Any]:
    layout = str(raw.get("layout") or "slide").strip().lower()
    if layout not in ("slide", "full_image", "split", "quote"):
        layout = "slide"
    motion = str(raw.get("motion") or "").strip().lower()
    if motion not in ("zoom_in", "zoom_out", "pan_left", "pan_right", "static"):
        motion = _default_motion_for_layout(layout, idx)
    title = str(raw.get("title") or f"Slide {idx + 1}").strip()[:140]
    bullets = [str(b).strip()[:160] for b in (raw.get("bullets") or []) if str(b).strip()][:5]
    formula = str(raw.get("formula") or "").strip()[:220]
    text = str(raw.get("text") or title).strip()
    image_prompt = str(raw.get("image_prompt") or "").strip()[:360]
    if not image_prompt:
        image_prompt = (
            f"Modern clean educational tech illustration for '{title}', "
            "cinematic soft lighting, minimalist composition, no text"
        )
    return {
        "index": idx,
        "title": title,
        "bullets": bullets,
        "formula": formula,
        "text": text,
        "layout": layout,
        "motion": motion,
        "image_prompt": image_prompt,
        "image_id": raw.get("image_id"),
        "show_title_overlay": raw.get("show_title_overlay", True) is not False,
    }


def parse_slides(raw_text: str) -> list[dict[str, Any]]:
    """Tách nội dung bài giảng thành các slide dựa trên dòng ``---``."""
    raw = (raw_text or "").strip()
    if not raw:
        return []
    blocks = [b.strip() for b in _SLIDE_SPLIT_RE.split(raw) if b.strip()]
    slides: list[dict[str, Any]] = []
    for idx, block in enumerate(blocks):
        lines = block.splitlines()
        first = lines[0].strip()
        if first.startswith("#"):
            title = first.lstrip("#").strip()[:120] or f"Slide {idx + 1}"
            body = "\n".join(lines[1:]).strip()
        else:
            title = f"Slide {idx + 1}"
            body = block
        bullets = [ln.lstrip("-*• ").strip() for ln in body.splitlines() if ln.strip()][:5]
        fm = _FORMULA_INLINE_RE.search(body)
        layout = "slide" if (fm or len(bullets) >= 3) else ("full_image" if idx % 2 == 0 else "split")
        slides.append(
            _normalize_slide_dict(
                {
                    "title": title,
                    "bullets": bullets or [body[:120]],
                    "formula": fm.group(1).strip() if fm else "",
                    "text": body or title,
                    "layout": layout,
                },
                idx,
            )
        )
    return slides


def _offline_script_to_scenes(
    script: str,
    target_scenes: Optional[int] = None,
    default_style: Literal["hybrid", "full_image", "slide"] = "hybrid",
) -> list[dict[str, Any]]:
    """Tách kịch bản tiếng Việt dài thành các phân cảnh cân đối mà giữ nguyên 100% lời giảng."""
    raw = (script or "").strip()
    if not raw:
        return []
    if "---" in raw:
        return parse_slides(raw)

    paras = [p.strip() for p in re.split(r"\r?\n\s*\r?\n+", raw) if p.strip()]
    if not paras:
        paras = [raw]

    total_chars = sum(len(p) for p in paras)
    if target_scenes and target_scenes > 0:
        n_target = max(1, min(30, int(target_scenes)))
    else:
        n_target = max(2, min(24, round(total_chars / 320) or 1))

    # Group paragraphs into balanced scenes close to target_len chars without breaking paragraphs.
    target_len = max(140, total_chars / max(1, n_target))
    groups: list[list[str]] = []
    cur: list[str] = []
    cur_len = 0
    for p in paras:
        if cur and (cur_len + len(p) > target_len * 1.25 or (cur_len >= target_len * 0.75 and len(groups) < n_target - 1)):
            groups.append(cur)
            cur = [p]
            cur_len = len(p)
        else:
            cur.append(p)
            cur_len += len(p)
    if cur:
        groups.append(cur)

    # If script was one giant paragraph, split by sentences into groups.
    if len(groups) == 1 and len(raw) > 450 and n_target > 1:
        sents = [s.strip() for s in re.split(r"(?<=[.!?…])\s+", raw) if s.strip()]
        if len(sents) >= 2:
            groups = []
            cur, cur_len = [], 0
            for s in sents:
                if cur and cur_len + len(s) > target_len * 1.15 and len(groups) < n_target - 1:
                    groups.append(cur)
                    cur, cur_len = [s], len(s)
                else:
                    cur.append(s)
                    cur_len += len(s)
            if cur:
                groups.append(cur)

    scenes: list[dict[str, Any]] = []
    for idx, grp in enumerate(groups):
        text = "\n\n".join(grp).strip()
        clean_for_display = _NON_SPOKEN_TAG_RE.sub(" ", text).strip()
        sents = [s.strip() for s in re.split(r"(?<=[.!?…])\s+|\n+", clean_for_display) if s.strip()]
        first_sent = sents[0] if sents else clean_for_display
        title_words = first_sent.rstrip(".!?…,:;").split()
        title = " ".join(title_words[:10]) + ("…" if len(title_words) > 10 else "")
        fm = _FORMULA_INLINE_RE.search(text)
        bullets = [s[:130] for s in sents[:4]]

        if default_style == "full_image":
            layout = "full_image"
        elif default_style == "slide":
            layout = "slide"
        else:
            if fm:
                layout = "slide"
            elif idx == 0:
                layout = "full_image"
            elif len(clean_for_display) < 95:
                layout = "quote"
            else:
                cycle = ("full_image", "split", "slide", "full_image", "split")
                layout = cycle[idx % len(cycle)]

        scenes.append(
            _normalize_slide_dict(
                {
                    "title": title or f"Cảnh {idx + 1}",
                    "bullets": bullets,
                    "formula": fm.group(1).strip() if fm else "",
                    "text": text,
                    "layout": layout,
                    "image_prompt": (
                        f"Editorial tech YouTube visual illustration depicting: {title}, "
                        "clean modern lighting, crisp composition, no text or watermarks"
                    ),
                },
                idx,
            )
        )
    return scenes


def _offline_plan_slides(topic: str, slide_count: int) -> list[dict[str, Any]]:
    raw = (topic or "").strip()
    if "---" in raw:
        return parse_slides(raw)
    paras = [p.strip() for p in re.split(r"\n{2,}", raw) if p.strip()]
    if len(paras) >= 2:
        return _offline_script_to_scenes(raw, target_scenes=slide_count, default_style="hybrid")

    n = max(2, min(15, int(slide_count)))
    templates = [
        ("full_image", "Mở đầu & Bối cảnh",
         [f"Tại sao {raw} đang cực kỳ quan trọng", "Vấn đề thực tế bạn thường gặp", "Những gì bạn sẽ nắm được trong video này"],
         f"Xin chào các bạn. Trong video hôm nay, chúng ta sẽ cùng bóc tách rõ ràng về {raw} và cách áp dụng hiệu quả ngay vào công việc thực tế."),
        ("split", "Bản chất cốt lõi",
         [f"Hiểu đúng khái niệm {raw} trong 30 giây", "3 thành phần quan trọng nhất cần nhớ", "Sai lầm nhiều người hay mắc phải"],
         f"Trước hết, hãy nắm đúng bản chất của {raw}. Khi hiểu rõ từng thành phần cốt lõi, bạn sẽ không bị rối trước những chi tiết phức tạp."),
        ("slide", "Nguyên lý & Quy trình áp dụng",
         ["Bước 1: Xác định đúng đầu vào & mục tiêu", "Bước 2: Triển khai theo cấu trúc chuẩn", "Bước 3: Kiểm chứng & tối ưu kết quả"],
         f"Tiếp theo là quy trình triển khai {raw} theo từng bước cụ thể. Bạn chỉ cần đi đúng thứ tự này để tránh lỗi vặt và tiết kiệm rất nhiều thời gian."),
        ("full_image", "Ví dụ thực tế minh họa",
         ["Tình huống triển khai thực chiến", "So sánh trước và sau khi tối ưu", "Bài học rút ra từ thực tế"],
         f"Hãy nhìn vào một tình huống thực tế khi áp dụng {raw}. Sự khác biệt rõ rệt nhất nằm ở độ ổn định và tốc độ xử lý so với cách làm thủ công."),
        ("quote", "Tổng kết & Hành động ngay",
         [f"Điểm mấu chốt cần nhớ về {raw}", "Bắt đầu từ bước nhỏ nhất hôm nay", "Hẹn gặp bạn ở video chia sẻ tiếp theo"],
         f"Tóm lại, chìa khóa của {raw} là hiểu bản chất và thử nghiệm ngay trên công việc thật của bạn. Chúc bạn áp dụng thành công và hẹn gặp lại ở video tiếp theo!"),
    ]
    out: list[dict[str, Any]] = []
    for i in range(n):
        lay, t_title, t_bullets, t_text = templates[min(i, len(templates) - 1)]
        if i == n - 1 and n > 1:
            lay, t_title, t_bullets, t_text = templates[-1]
        out.append(
            _normalize_slide_dict(
                {
                    "title": f"{t_title}",
                    "bullets": t_bullets,
                    "formula": "",
                    "text": t_text,
                    "layout": lay,
                    "image_prompt": (
                        f"Clean cinematic tech YouTube explainer illustration for '{raw} — {t_title}', "
                        "modern dark-teal studio aesthetic, sharp details, no text"
                    ),
                },
                i,
            )
        )
    return out


def _call_llm_json(prompt: str, cfg: dict[str, Any]) -> Any:
    provider = cfg.get("provider", "offline")
    api_key = (cfg.get("api_key") or "").strip()

    if provider == "gemini":
        if not api_key:
            raise HTTPException(status_code=400, detail="Chưa nhập Gemini API Key trong cài đặt AI Bài giảng.")
        model = (cfg.get("text_model") or "gemini-2.0-flash").strip()
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{urllib.parse.quote(model)}:generateContent?key={urllib.parse.quote(api_key)}"
        )
        body = json.dumps(
            {
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"responseMimeType": "application/json"},
            }
        ).encode("utf-8")
        req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=90) as resp:
            raw_json = json.loads(resp.read().decode("utf-8"))
        content = raw_json["candidates"][0]["content"]["parts"][0]["text"]
    else:
        base_url = _validate_ai_url(cfg.get("base_url") or "https://api.openai.com/v1")
        model = (cfg.get("text_model") or "gpt-4o-mini").strip()
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        body = json.dumps(
            {
                "model": model,
                "messages": [
                    {"role": "system", "content": "Return strict valid JSON only."},
                    {"role": "user", "content": prompt},
                ],
                "response_format": {"type": "json_object"},
                "temperature": 0.5,
            }
        ).encode("utf-8")
        req = urllib.request.Request(f"{base_url}/chat/completions", data=body, headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=90) as resp:
            raw_json = json.loads(resp.read().decode("utf-8"))
        content = raw_json["choices"][0]["message"]["content"]

    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", content.strip(), flags=re.IGNORECASE)
    return json.loads(cleaned)


def _call_ai_plan(topic: str, slide_count: int, audience: str, cfg: dict[str, Any]) -> list[dict[str, Any]]:
    if cfg.get("provider", "offline") == "offline":
        return _offline_plan_slides(topic, slide_count)

    prompt = (
        f"Bạn là đạo diễn & biên kịch video chia sẻ kiến thức YouTube tiếng Việt (phong cách kỹ sư chia sẻ thực tế, "
        f"dễ hiểu, trực quan). Hãy tạo đúng {slide_count} phân cảnh về chủ đề: '{topic}'. "
        f"Đối tượng khán giả: {audience or 'người đi làm, sinh viên yêu công nghệ'}. "
        "Luân phiên hợp lý trường layout trong 4 loại: "
        "'full_image' (ảnh AI phủ toàn màn hình cho mở đầu/kể chuyện/ví dụ), "
        "'split' (chia đôi màn hình ảnh + ý chính cho giải thích kỹ thuật), "
        "'slide' (slide trình chiếu cho các bước/công thức), "
        "'quote' (câu chốt/điểm nhấn ngắn). "
        "Trả về DUY NHẤT JSON hợp lệ dạng: "
        '{"slides":[{"title":"Tiêu đề ngắn 4-9 từ","layout":"full_image|split|slide|quote",'
        '"motion":"zoom_in|zoom_out|pan_left|pan_right|static",'
        '"bullets":["Ý ngắn 1","Ý ngắn 2"],"formula":"Công thức LaTeX nếu có, không thì rỗng",'
        '"text":"Lời đọc tự nhiên bằng tiếng Việt (30-80 từ/cảnh, hỗ trợ $...$ nếu có toán)",'
        '"image_prompt":"Vivid English prompt for modern digital illustration, clean lighting, no text"}]}.'
    )
    parsed = _call_llm_json(prompt, cfg)
    raw_slides = parsed.get("slides") if isinstance(parsed, dict) else parsed
    if not isinstance(raw_slides, list) or not raw_slides:
        raise ValueError("AI không trả về danh sách phân cảnh hợp lệ.")
    return [_normalize_slide_dict(s, idx) for idx, s in enumerate(raw_slides[:25]) if isinstance(s, dict)]


def _call_ai_script_to_scenes(
    script: str,
    target_scenes: Optional[int],
    default_style: Literal["hybrid", "full_image", "slide"],
    cfg: dict[str, Any],
) -> list[dict[str, Any]]:
    if cfg.get("provider", "offline") == "offline":
        return _offline_script_to_scenes(script, target_scenes=target_scenes, default_style=default_style)

    # For very long scripts (> 12,000 chars), chunk into segments to keep LLM JSON reliable.
    if len(script) > 12_000:
        chunks = _offline_script_to_scenes(script, target_scenes=max(2, len(script) // 6000), default_style=default_style)
        out: list[dict[str, Any]] = []
        per_chunk = max(3, round((target_scenes or 16) / max(1, len(chunks))))
        for ch in chunks:
            sub = _call_ai_script_to_scenes(ch["text"], per_chunk, default_style, cfg)
            out.extend(sub)
        return [_normalize_slide_dict(s, i) for i, s in enumerate(out[:30])]

    n_hint = target_scenes or max(3, min(20, round(len(script) / 340) or 3))
    style_hint = {
        "hybrid": "Luân phiên tự nhiên giữa 'full_image', 'split', 'slide', 'quote'.",
        "full_image": "Ưu tiên dùng layout 'full_image' cho hầu hết các cảnh.",
        "slide": "Ưu tiên dùng layout 'slide' và 'split' có cấu trúc rõ ràng.",
    }[default_style]

    prompt = (
        f"Bạn là đạo diễn dựng video kiến thức YouTube tiếng Việt. Hãy chia kịch bản sau thành khoảng {n_hint} phân cảnh hợp lý. "
        "QUY TẮC BẮT BUỘC: Giữ nguyên đầy đủ lời đọc tiếng Việt của tác giả trong trường 'text', KHÔNG tự ý lược bỏ nội dung hay đổi ý. "
        f"{style_hint} "
        "Trả về DUY NHẤT JSON hợp lệ dạng: "
        '{"slides":[{"title":"Tiêu đề ngắn 4-8 từ","layout":"full_image|split|slide|quote",'
        '"motion":"zoom_in|zoom_out|pan_left|pan_right|static",'
        '"bullets":["2-3 ý tóm tắt ngắn hiển thị trên hình"],"formula":"",'
        '"text":"Nguyên văn đoạn lời đọc thuộc cảnh này",'
        '"image_prompt":"Vivid English prompt for cinematic modern educational illustration matching this scene, no text"}]}.\n\n'
        f"KỊCH BẢN GỐC:\n{script}"
    )
    parsed = _call_llm_json(prompt, cfg)
    raw_slides = parsed.get("slides") if isinstance(parsed, dict) else parsed
    if not isinstance(raw_slides, list) or not raw_slides:
        raise ValueError("AI không trả về danh sách phân cảnh hợp lệ.")
    return [_normalize_slide_dict(s, idx) for idx, s in enumerate(raw_slides[:30]) if isinstance(s, dict)]


def _generate_ai_illustration(
    prompt: str,
    cfg: dict[str, Any],
    out_path: Path,
    *,
    aspect_ratio: str = "16:9",
) -> bool:
    """Generate an illustration via Google Gemini (Imagen or Native Image) or OpenAI Images API."""
    from PIL import Image

    provider = cfg.get("provider", "offline")
    api_key = (cfg.get("api_key") or "").strip()
    img_model = (cfg.get("image_model") or "").strip()
    if provider == "offline" or not api_key:
        return False

    clean_prompt = (prompt or "").strip()
    if not clean_prompt:
        return False

    img_bytes: Optional[bytes] = None

    if provider == "gemini":
        model = img_model or "imagen-3.0-generate-002"
        if model.lower().startswith("imagen"):
            url = (
                f"https://generativelanguage.googleapis.com/v1beta/models/"
                f"{urllib.parse.quote(model)}:predict?key={urllib.parse.quote(api_key)}"
            )
            body = json.dumps(
                {
                    "instances": [{"prompt": clean_prompt}],
                    "parameters": {
                        "sampleCount": 1,
                        "aspectRatio": "9:16" if aspect_ratio == "9:16" else "16:9",
                    },
                }
            ).encode("utf-8")
            req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(req, timeout=120) as resp:
                res = json.loads(resp.read().decode("utf-8"))
            preds = res.get("predictions") or []
            b64 = preds[0].get("bytesBase64Encoded") if preds and isinstance(preds[0], dict) else None
            if b64:
                img_bytes = base64.b64decode(b64)
        else:
            # Gemini native image generation (e.g., gemini-2.5-flash-image, gemini-2.0-flash-exp-image-generation)
            ratio_note = "vertical 9:16 portrait composition" if aspect_ratio == "9:16" else "widescreen 16:9 landscape composition"
            url = (
                f"https://generativelanguage.googleapis.com/v1beta/models/"
                f"{urllib.parse.quote(model)}:generateContent?key={urllib.parse.quote(api_key)}"
            )
            body = json.dumps(
                {
                    "contents": [{"parts": [{"text": f"{clean_prompt}. {ratio_note}. High quality, no text."}]}],
                    "generationConfig": {"responseModalities": ["IMAGE", "TEXT"]},
                }
            ).encode("utf-8")
            req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(req, timeout=120) as resp:
                res = json.loads(resp.read().decode("utf-8"))
            for cand in res.get("candidates") or []:
                for part in (cand.get("content") or {}).get("parts") or []:
                    inline = part.get("inlineData") or part.get("inline_data")
                    if isinstance(inline, dict) and inline.get("data"):
                        img_bytes = base64.b64decode(inline["data"])
                        break
                if img_bytes:
                    break
    else:
        model = img_model or "gpt-image-1"
        base_url = _validate_ai_url(cfg.get("base_url") or "https://api.openai.com/v1")
        size = "1024x1536" if aspect_ratio == "9:16" else "1536x1024"
        if "dall-e-3" in model.lower():
            size = "1024x1792" if aspect_ratio == "9:16" else "1792x1024"

        def _post_openai(sz: str) -> dict[str, Any]:
            payload: dict[str, Any] = {"model": model, "prompt": clean_prompt, "size": sz}
            if "gpt-image" not in model.lower():
                payload["response_format"] = "b64_json"
            req = urllib.request.Request(
                f"{base_url}/images/generations",
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=120) as resp:
                return json.loads(resp.read().decode("utf-8"))

        try:
            res = _post_openai(size)
        except urllib.error.HTTPError as exc:
            if exc.code == 400 and size != "1024x1024":
                res = _post_openai("1024x1024")
            else:
                raise
        first = (res.get("data") or [{}])[0]
        if first.get("b64_json"):
            img_bytes = base64.b64decode(first["b64_json"])
        elif first.get("url"):
            safe_img_url = _validate_ai_url(str(first["url"]), allow_localhost=False)
            opener = urllib.request.build_opener(_NoRedirectHandler())
            with opener.open(safe_img_url, timeout=60) as dl:
                img_bytes = dl.read(20 * 1024 * 1024 + 1)
                if len(img_bytes) > 20 * 1024 * 1024:
                    raise ValueError("Ảnh AI trả về vượt quá 20 MB.")

    if not img_bytes:
        return False
    out_path.parent.mkdir(parents=True, exist_ok=True)
    Image.open(io.BytesIO(img_bytes)).convert("RGB").save(str(out_path), format="PNG")
    return True


def validate_slides_math(slides: list[dict[str, Any]]) -> dict[str, Any]:
    """Kiểm tra cú pháp LaTeX/<math> trên từng slide trước khi tổng hợp audio."""
    from sea_g2p import MathTextError

    errors: list[dict[str, Any]] = []
    for pos, slide in enumerate(slides):
        idx = int(slide.get("index", pos))
        title = str(slide.get("title") or f"Slide {idx + 1}")
        text = str(slide.get("text") or "")
        if not text.strip():
            continue
        try:
            preprocess_math(text, math_mode=True)
        except MathTextError as exc:
            errors.append({"slide_index": idx, "title": title, "detail": str(exc)})
    return {"valid": len(errors) == 0, "errors": errors}


# ── Subtitle segmentation (sentence/clause-level synced captions) ───────────


def _build_scene_cues(
    narration: str,
    start_s: float,
    end_s: float,
    *,
    aspect_ratio: str = "16:9",
) -> list[Cue]:
    """Split a scene's narration into crisp, short readable caption cues."""
    clean = _NON_SPOKEN_TAG_RE.sub(" ", narration or "")
    clean = re.sub(r"\s+", " ", clean).strip()
    dur = max(0.2, float(end_s) - float(start_s))
    if not clean:
        return []

    max_chars = 36 if aspect_ratio == "9:16" else 62
    raw_sents = [s.strip() for s in re.split(r"(?<=[.!?…])\s+", clean) if s.strip()]
    chunks: list[str] = []
    for sent in raw_sents:
        if len(sent) <= max_chars:
            chunks.append(sent)
            continue
        # Split long sentences at commas/semicolons first, then words.
        clauses = [c.strip() for c in re.split(r"(?<=[,;:–—])\s+", sent) if c.strip()]
        buf = ""
        for cl in clauses:
            if len(cl) > max_chars:
                if buf:
                    chunks.append(buf)
                    buf = ""
                words = cl.split()
                cur = ""
                for w in words:
                    cand = f"{cur} {w}".strip()
                    if cur and len(cand) > max_chars:
                        chunks.append(cur)
                        cur = w
                    else:
                        cur = cand
                if cur:
                    chunks.append(cur)
            elif not buf:
                buf = cl
            elif len(buf) + 1 + len(cl) <= max_chars:
                buf = f"{buf} {cl}"
            else:
                chunks.append(buf)
                buf = cl
        if buf:
            chunks.append(buf)

    if not chunks:
        return [Cue(start=start_s, end=end_s, text=clean)]

    weights = [max(4, len(c)) for c in chunks]
    total_w = float(sum(weights))
    cues: list[Cue] = []
    cursor = float(start_s)
    for i, (ch, w_len) in enumerate(zip(chunks, weights)):
        seg_dur = dur * (w_len / total_w)
        c_end = float(end_s) if i == len(chunks) - 1 else min(float(end_s), cursor + seg_dur)
        cues.append(Cue(start=cursor, end=max(cursor + 0.15, c_end - (0.02 if i < len(chunks) - 1 else 0.0)), text=ch))
        cursor = c_end
    return cues


# ── Shared TTS backend resolution + provenance watermark ───────────────────


def _resolve_lecture_backend(engine_id: Optional[str], voice_id: Optional[str]):
    """Reuse the process-wide cached TTS engine instance (never double-load VRAM)
    and align ``voice_id`` with the resolved engine's preset catalog."""
    from engines.dt_vieneu import DT_ENGINE_IDS, list_engine_voices
    from services.tts_backend import (
        active_backend_id,
        ensure_engine_licence,
        get_backend_class,
        get_engine_instance,
    )

    eid = (engine_id or "").strip() or active_backend_id()
    if eid not in DT_ENGINE_IDS and voice_id:
        # If caller picked a known VieNeu preset voice while another engine is active,
        # route cleanly to the owning DT engine instead of crashing with Voice not found.
        for dt_eid in DT_ENGINE_IDS:
            catalog = list_engine_voices(dt_eid)
            if any(v["id"] == voice_id for v in catalog.get("voices") or []):
                eid = dt_eid
                break

    cls = get_backend_class(eid)
    ensure_engine_licence(cls)
    backend = get_engine_instance(cls)

    resolved_voice = (voice_id or "").strip() or None
    presets = getattr(cls, "PRESET_VOICES", ())
    if presets and resolved_voice and resolved_voice not in presets:
        resolved_voice = getattr(cls, "DEFAULT_VOICE", None) or presets[0]
    return backend, eid, resolved_voice


def _mark_lecture_audio(wav: np.ndarray, sr: int, context: str) -> np.ndarray:
    """Route synthetic lecture narration through the mandatory ``mark_synthetic`` chokepoint."""
    if wav.size == 0:
        return wav
    try:
        import torch
        from services.watermark import mark_synthetic

        tensor = torch.from_numpy(np.asarray(wav, dtype=np.float32).reshape(1, -1))
        marked = mark_synthetic(tensor, sr, context=context)
        return marked.detach().cpu().numpy().reshape(-1).astype(np.float32)
    except Exception as exc:
        logger.debug("mark_synthetic fallback in lecture (%s): %s", context, exc)
        return np.asarray(wav, dtype=np.float32).reshape(-1)


# ── Pydantic Models ────────────────────────────────────────────────────────


class SlideItem(BaseModel):
    index: int = 0
    title: str = Field(default="", max_length=160)
    bullets: list[str] = Field(default_factory=list)
    formula: str = Field(default="", max_length=240)
    text: str = Field(min_length=1, max_length=50_000)
    layout: LayoutType = "slide"
    motion: MotionType = "zoom_in"
    image_prompt: str = Field(default="", max_length=400)
    image_id: Optional[str] = None
    show_title_overlay: bool = True


class ParseLectureReq(BaseModel):
    raw_text: str = Field(min_length=1, max_length=200_000)


class ValidateLectureReq(BaseModel):
    slides: list[SlideItem] = Field(min_length=1, max_length=200)


class AiSettingsReq(BaseModel):
    provider: Literal["offline", "openai", "gemini"] = "offline"
    base_url: str = Field(default="https://api.openai.com/v1", max_length=300)
    api_key: Optional[str] = Field(default=None, max_length=300)
    text_model: str = Field(default="gpt-4o-mini", max_length=120)
    image_model: str = Field(default="", max_length=120)


class AiPlanReq(BaseModel):
    topic: str = Field(min_length=1, max_length=20_000)
    slide_count: int = Field(default=5, ge=2, le=15)
    audience: str = Field(default="", max_length=120)
    use_ai: bool = True


class ScriptToScenesReq(BaseModel):
    script: str = Field(min_length=1, max_length=100_000)
    target_scenes: Optional[int] = Field(default=None, ge=1, le=30)
    default_style: Literal["hybrid", "full_image", "slide"] = "hybrid"
    use_ai: bool = True


class RenderSlideImageReq(BaseModel):
    lecture_title: str = Field(default="", max_length=160)
    slide: SlideItem
    slide_num: int = Field(default=1, ge=1)
    total_slides: int = Field(default=1, ge=1)
    theme: ThemeType = "teal_studio"
    aspect_ratio: Literal["16:9", "9:16"] = "16:9"
    generate_ai_art: bool = False


class GenerateSlidesArtReq(BaseModel):
    lecture_title: str = Field(default="", max_length=160)
    slides: list[SlideItem] = Field(min_length=1, max_length=30)
    theme: ThemeType = "teal_studio"
    aspect_ratio: Literal["16:9", "9:16"] = "16:9"
    overwrite_existing: bool = False


class PreviewSlideAudioReq(BaseModel):
    text: str = Field(min_length=1, max_length=10_000)
    engine_id: Optional[str] = None
    voice_id: Optional[str] = None
    speed: float = Field(default=1.0, gt=0.25, le=2.0)
    temperature: float = Field(default=0.8, ge=0.1, le=1.5)
    math_mode: bool = True


class GenerateLectureReq(BaseModel):
    title: str = Field(default="Bài giảng", max_length=160)
    slides: list[SlideItem] = Field(min_length=1, max_length=200)
    engine_id: Optional[str] = None
    voice_id: Optional[str] = None
    speed: float = Field(default=1.0, gt=0.25, le=2.0)
    temperature: float = Field(default=0.8, ge=0.1, le=1.5)
    slide_pause: float = Field(default=0.7, ge=0.0, le=10.0)
    math_mode: bool = True


class GenerateLectureVideoReq(GenerateLectureReq):
    theme: ThemeType = "tech_dark"
    aspect_ratio: Literal["16:9", "9:16"] = "16:9"
    transition: TransitionType = "fade"
    transition_duration: float = Field(default=0.4, ge=0.0, le=1.5)
    burn_subtitles: bool = True
    ambience: Literal["none", "rain", "brown_noise", "ocean"] = "none"
    bgm_id: Optional[str] = None
    bgm_volume: float = Field(default=0.14, ge=0.0, le=0.5)
    bgm_ducking: bool = True


# ── FFmpeg Motion, Transition & BGM Mixing Helpers ─────────────────────────


def _run_ffmpeg(
    cmd: list[str],
    *,
    cwd: Path,
    timeout: int = 600,
    cancel_event: Optional[threading.Event] = None,
    job_id: Optional[str] = None,
) -> subprocess.CompletedProcess[str]:
    creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    proc = subprocess.Popen(
        cmd,
        cwd=str(cwd),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        shell=False,
        creationflags=creationflags,
    )
    if job_id:
        with _jobs_lock:
            _job_procs[job_id] = proc
    try:
        deadline = time.monotonic() + timeout
        while proc.poll() is None:
            if cancel_event is not None and cancel_event.is_set():
                proc.terminate()
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.kill()
                raise RuntimeError("Đã huỷ dựng video bài giảng theo yêu cầu.")
            if time.monotonic() > deadline:
                proc.kill()
                raise RuntimeError("Quá thời gian dựng video FFmpeg.")
            time.sleep(0.12)
        out, err = proc.communicate()
        return subprocess.CompletedProcess(cmd, proc.returncode, out, err)
    finally:
        if job_id:
            with _jobs_lock:
                if _job_procs.get(job_id) is proc:
                    _job_procs[job_id] = None


def _render_scene_clip(
    ffmpeg_exe: str,
    img_name: str,
    clip_name: str,
    duration_s: float,
    motion: str,
    aspect_ratio: str,
    vdir: Path,
    *,
    cancel_event: Optional[threading.Event] = None,
    job_id: Optional[str] = None,
) -> None:
    """Render one scene image to a 25 fps H.264 clip with optional Ken Burns motion."""
    fps = 25
    w, h = (1080, 1920) if aspect_ratio == "9:16" else (1920, 1080)
    frames = max(fps // 2, int(round(duration_s * fps)))
    dur_str = f"{max(0.3, duration_s):.3f}"

    if motion == "static" or duration_s < 0.8:
        cmd = [
            ffmpeg_exe, "-y", "-hide_banner", "-loglevel", "error",
            "-loop", "1", "-framerate", str(fps), "-i", img_name,
            "-t", dur_str,
            "-vf", f"scale={w}:{h},format=yuv420p",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-r", str(fps),
            clip_name,
        ]
    else:
        # Smooth Ken Burns motion (gentle 1.00 <-> 1.07 zoom/pan, upscaled 1.25x first to eliminate jitter)
        up_w = int(w * 1.25)
        n_denom = max(1, frames - 1)
        if motion == "zoom_out":
            z_expr = f"1.07-0.07*on/{n_denom}"
            x_expr = "iw/2-(iw/zoom/2)"
            y_expr = "ih/2-(ih/zoom/2)"
        elif motion == "pan_left":
            z_expr = "1.08"
            x_expr = f"(iw-iw/zoom)*(1-on/{n_denom})"
            y_expr = "(ih-ih/zoom)/2"
        elif motion == "pan_right":
            z_expr = "1.08"
            x_expr = f"(iw-iw/zoom)*(on/{n_denom})"
            y_expr = "(ih-ih/zoom)/2"
        else:  # zoom_in
            z_expr = f"1.00+0.07*on/{n_denom}"
            x_expr = "iw/2-(iw/zoom/2)"
            y_expr = "ih/2-(ih/zoom/2)"

        vf = (
            f"scale={up_w}:-2:flags=lanczos,"
            f"zoompan=z='{z_expr}':x='{x_expr}':y='{y_expr}':d={frames}:s={w}x{h}:fps={fps},"
            "format=yuv420p"
        )
        cmd = [
            ffmpeg_exe, "-y", "-hide_banner", "-loglevel", "error",
            "-i", img_name,
            "-vf", vf,
            "-t", dur_str,
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-r", str(fps),
            clip_name,
        ]

    proc = _run_ffmpeg(cmd, cwd=vdir, timeout=300, cancel_event=cancel_event, job_id=job_id)
    if proc.returncode != 0 or not (vdir / clip_name).is_file():
        raise RuntimeError(f"Lỗi dựng cảnh {img_name}: {(proc.stderr or '').strip()[:240]}")


def _join_clips_with_transitions(
    ffmpeg_exe: str,
    clip_names: list[str],
    clip_durs: list[float],
    transition: str,
    transition_dur: float,
    out_video_name: str,
    vdir: Path,
    *,
    cancel_event: Optional[threading.Event] = None,
    job_id: Optional[str] = None,
) -> str:
    """Join rendered scene clips using smooth FFmpeg ``xfade`` (or stream-copy concat if ``none``)."""
    if len(clip_names) == 1:
        return clip_names[0]

    use_xfade = transition != "none" and transition_dur > 0.05
    if not use_xfade:
        lst = "\n".join(f"file '{c}'" for c in clip_names) + "\n"
        (vdir / "clips.txt").write_text(lst, encoding="utf-8")
        cmd = [
            ffmpeg_exe, "-y", "-hide_banner", "-loglevel", "error",
            "-f", "concat", "-safe", "0", "-i", "clips.txt",
            "-c", "copy", out_video_name,
        ]
        proc = _run_ffmpeg(cmd, cwd=vdir, timeout=300, cancel_event=cancel_event, job_id=job_id)
        if proc.returncode != 0 or not (vdir / out_video_name).is_file():
            raise RuntimeError(f"Lỗi ghép các cảnh: {(proc.stderr or '').strip()[:240]}")
        return out_video_name

    # Batch xfade in groups of <= 10 clips so memory stays bounded even for 25-scene videos.
    def _xfade_batch(names: list[str], durs: list[float], target: str) -> float:
        if len(names) == 1:
            shutil.copyfile(str(vdir / names[0]), str(vdir / target))
            return durs[0]
        cmd = [ffmpeg_exe, "-y", "-hide_banner", "-loglevel", "error"]
        for nm in names:
            cmd += ["-i", nm]
        filters: list[str] = []
        prev_label = "[0:v]"
        running_dur = durs[0]
        for i in range(1, len(names)):
            td = min(transition_dur, max(0.1, min(running_dur, durs[i]) * 0.4))
            offset = max(0.0, running_dur - td)
            out_lbl = f"[v{i}]"
            filters.append(f"{prev_label}[{i}:v]xfade=transition={transition}:duration={td:.3f}:offset={offset:.3f}{out_lbl}")
            prev_label = out_lbl
            running_dur = offset + durs[i]
        cmd += [
            "-filter_complex", ";".join(filters),
            "-map", prev_label,
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p", "-r", "25",
            target,
        ]
        proc = _run_ffmpeg(cmd, cwd=vdir, timeout=480, cancel_event=cancel_event, job_id=job_id)
        if proc.returncode != 0 or not (vdir / target).is_file():
            raise RuntimeError(f"Lỗi chuyển cảnh xfade: {(proc.stderr or '').strip()[:240]}")
        return running_dur

    if len(clip_names) <= 10:
        _xfade_batch(clip_names, clip_durs, out_video_name)
        return out_video_name

    # Two-level hierarchical xfade for 11..30 scenes
    group_names: list[str] = []
    group_durs: list[float] = []
    for gi in range(0, len(clip_names), 8):
        sub_n = clip_names[gi : gi + 8]
        sub_d = clip_durs[gi : gi + 8]
        gname = f"group_{gi // 8:02d}.mp4"
        gdur = _xfade_batch(sub_n, sub_d, gname)
        group_names.append(gname)
        group_durs.append(gdur)
    _xfade_batch(group_names, group_durs, out_video_name)
    return out_video_name


def _mix_custom_bgm(
    ffmpeg_exe: str,
    narration_wav: Path,
    bgm_file: Path,
    out_wav: Path,
    *,
    duration_s: float,
    bgm_volume: float,
    ducking: bool,
    vdir: Path,
    cancel_event: Optional[threading.Event] = None,
    job_id: Optional[str] = None,
) -> Path:
    """Loop custom BGM to narration length and mix with optional sidechain auto-ducking."""
    vol = max(0.01, min(0.5, float(bgm_volume)))
    fade_start = max(0.0, duration_s - 2.0)
    fade_dur = min(2.0, duration_s * 0.25)
    if ducking:
        fc = (
            f"[0:a]asplit=2[voice_mix][voice_sc];"
            f"[1:a]volume={vol:.3f},atrim=0:{duration_s:.3f},asetpts=PTS-STARTPTS,"
            f"afade=t=in:st=0:d=0.6,afade=t=out:st={fade_start:.3f}:d={fade_dur:.3f}[bgm_raw];"
            f"[bgm_raw][voice_sc]sidechaincompress=threshold=0.025:ratio=6:attack=60:release=450:makeup=1[bgm_duck];"
            f"[voice_mix][bgm_duck]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,alimiter=limit=0.95[aout]"
        )
    else:
        fc = (
            f"[1:a]volume={vol:.3f},atrim=0:{duration_s:.3f},asetpts=PTS-STARTPTS,"
            f"afade=t=in:st=0:d=0.6,afade=t=out:st={fade_start:.3f}:d={fade_dur:.3f}[bgm_raw];"
            f"[0:a][bgm_raw]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,alimiter=limit=0.95[aout]"
        )
    cmd = [
        ffmpeg_exe, "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(narration_wav),
        "-stream_loop", "-1", "-i", str(bgm_file),
        "-filter_complex", fc,
        "-map", "[aout]",
        "-c:a", "pcm_s16le",
        str(out_wav),
    ]
    proc = _run_ffmpeg(cmd, cwd=vdir, timeout=240, cancel_event=cancel_event, job_id=job_id)
    if proc.returncode != 0 or not out_wav.is_file():
        logger.warning("Custom BGM mix failed, falling back to narration only: %s", (proc.stderr or "")[:200])
        return narration_wav
    return out_wav


# ── Narration Synthesis ────────────────────────────────────────────────────


def _synthesize_lecture_slides(
    req: GenerateLectureReq,
    *,
    aspect_ratio: str = "16:9",
    progress_cb: Optional[Callable[[str, int, int, int, str], None]] = None,
    cancel_event: Optional[threading.Event] = None,
):
    slides = [_normalize_slide_dict(s.model_dump(), idx) for idx, s in enumerate(req.slides) if s.text.strip()]
    if not slides:
        raise HTTPException(status_code=400, detail="Bài giảng chưa có nội dung cảnh nào.")

    if req.math_mode:
        check = validate_slides_math(slides)
        if not check["valid"]:
            first = check["errors"][0]
            raise HTTPException(
                status_code=400,
                detail=f"Lỗi công thức toán ở {first['title']} (cảnh {first['slide_index'] + 1}): {first['detail']}",
            )

    backend, resolved_engine, resolved_voice = _resolve_lecture_backend(req.engine_id, req.voice_id)
    sr = int(getattr(backend, "sample_rate", 48_000) or 48_000)
    pause_samples = int(round(sr * float(req.slide_pause)))

    tmp_dir = lecture_dir() / "tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    wav_path = tmp_dir / f"lecture_{uuid.uuid4().hex}.wav"
    slide_timings: list[dict[str, Any]] = []
    cues: list[Cue] = []
    pieces: list[np.ndarray] = []
    cursor_samples = 0

    try:
        for pos, slide in enumerate(slides):
            if cancel_event is not None and cancel_event.is_set():
                raise RuntimeError("Đã huỷ dựng video bài giảng theo yêu cầu.")
            if progress_cb:
                pct = int(5 + (pos / max(1, len(slides))) * 45)
                progress_cb("tts", pct, pos + 1, len(slides), f"Đang tổng hợp giọng đọc cảnh {pos + 1}/{len(slides)}...")

            if pos > 0 and pause_samples > 0:
                pieces.append(np.zeros(pause_samples, dtype=np.float32))
                cursor_samples += pause_samples

            start_s = cursor_samples / sr
            with _synth_lock:
                rendered = backend.generate(
                    slide["text"],
                    voice=resolved_voice,
                    speed=req.speed,
                    temperature=req.temperature,
                    math_mode=req.math_mode,
                )
            if hasattr(rendered, "detach"):
                wav = rendered.detach().cpu().numpy().reshape(-1).astype(np.float32)
            else:
                wav = np.asarray(rendered, dtype=np.float32).reshape(-1)
            if wav.size > 0:
                pieces.append(wav)
                cursor_samples += wav.size
            end_s = cursor_samples / sr
            title = slide["title"].strip() or f"Cảnh {pos + 1}"
            slide_timings.append({"index": pos, "title": title, "start": round(start_s, 3), "end": round(end_s, 3)})
            cues.extend(_build_scene_cues(slide["text"], start_s, max(end_s, start_s + 0.2), aspect_ratio=aspect_ratio))

        if cursor_samples == 0:
            raise HTTPException(status_code=500, detail="Không tạo được dữ liệu âm thanh cho bài giảng.")

        full_wav = np.concatenate(pieces).astype(np.float32, copy=False)
        # Mandatory provenance watermark chokepoint
        full_wav = _mark_lecture_audio(full_wav, sr, context="dt_lecture.narration")
        with sf.SoundFile(str(wav_path), mode="w", samplerate=sr, channels=1, format="WAV", subtype="PCM_16") as out:
            ai_label.label(out)
            out.write(full_wav)

        duration = len(full_wav) / sr
        srt = to_srt(cues)
        return slides, wav_path, sr, duration, srt, slide_timings, resolved_engine, resolved_voice
    except Exception:
        wav_path.unlink(missing_ok=True)
        raise


def _find_bgm_file(bgm_id: Optional[str]) -> Optional[Path]:
    if not bgm_id or not _ID_RE.fullmatch(bgm_id):
        return None
    bdir = lecture_dir() / "bgm"
    if not bdir.is_dir():
        return None
    for ext in (".mp3", ".wav", ".m4a", ".ogg", ".flac"):
        cand = bdir / f"{bgm_id}{ext}"
        if cand.is_file():
            return cand
    return None


def _render_lecture_video_core(
    req: GenerateLectureVideoReq,
    *,
    progress_cb: Optional[Callable[[str, int, int, int, str], None]] = None,
    cancel_event: Optional[threading.Event] = None,
    job_id: Optional[str] = None,
) -> dict[str, Any]:
    ffmpeg_exe, _ = video_dubbing.resolve_ffmpeg()
    if not ffmpeg_exe:
        raise HTTPException(status_code=503, detail="Không tìm thấy FFmpeg để xuất video bài giảng.")

    t0 = time.time()
    slides, wav_path, sr, duration, srt, slide_timings, resolved_engine, resolved_voice = _synthesize_lecture_slides(
        req,
        aspect_ratio=req.aspect_ratio,
        progress_cb=progress_cb,
        cancel_event=cancel_event,
    )

    vid = uuid.uuid4().hex
    vdir = lecture_dir() / vid
    vdir.mkdir(parents=True, exist_ok=True)
    audio_copy = vdir / "narration.wav"
    shutil.move(str(wav_path), str(audio_copy))
    (vdir / "subtitles.srt").write_text(srt, encoding="utf-8")

    # Mix custom BGM (with auto-ducking) or builtin ambience
    audio_for_mux = audio_copy
    bgm_file = _find_bgm_file(req.bgm_id)
    if bgm_file is not None and req.bgm_volume > 0:
        if progress_cb:
            progress_cb("audio_mix", 52, len(slides), len(slides), "Đang trộn nhạc nền (auto-ducking)...")
        audio_for_mux = _mix_custom_bgm(
            ffmpeg_exe,
            audio_copy,
            bgm_file,
            vdir / "narration_bgm.wav",
            duration_s=duration,
            bgm_volume=req.bgm_volume,
            ducking=req.bgm_ducking,
            vdir=vdir,
            cancel_event=cancel_event,
            job_id=job_id,
        )
    elif req.ambience != "none" and req.bgm_volume > 0:
        if progress_cb:
            progress_cb("audio_mix", 52, len(slides), len(slides), "Đang trộn âm thanh nền...")
        mixed_audio = vdir / "narration_amb.wav"
        audio_mastering.master_audio_file(
            audio_copy,
            mixed_audio,
            preset="broadcast",
            fmt="wav_16",
            ambience=req.ambience,
            bgm_volume=req.bgm_volume,
        )
        audio_for_mux = mixed_audio

    # Render PNG frames + per-scene Ken Burns clips
    art_dir = lecture_dir() / "uploads"
    use_xfade = req.transition != "none" and req.transition_duration > 0.05 and len(slides) > 1
    td = float(req.transition_duration) if use_xfade else 0.0
    clip_names: list[str] = []
    clip_durs: list[float] = []

    for pos, (slide, timing) in enumerate(zip(slides, slide_timings)):
        if cancel_event is not None and cancel_event.is_set():
            raise RuntimeError("Đã huỷ dựng video bài giảng theo yêu cầu.")
        if progress_cb:
            pct = int(55 + (pos / max(1, len(slides))) * 30)
            progress_cb("render_scenes", pct, pos + 1, len(slides), f"Đang dựng hình & chuyển động cảnh {pos + 1}/{len(slides)}...")

        ill_path: Optional[Path] = None
        img_id = slide.get("image_id")
        if img_id and _ID_RE.fullmatch(str(img_id)):
            cand = art_dir / f"{img_id}.png"
            if cand.is_file():
                ill_path = cand

        img_name = f"slide_{pos:03d}.png"
        render_slide_png(
            slide,
            vdir / img_name,
            slide_num=pos + 1,
            total_slides=len(slides),
            lecture_title=req.title,
            theme=req.theme,
            aspect_ratio=req.aspect_ratio,
            illustration_path=ill_path,
        )
        next_start = slide_timings[pos + 1]["start"] if pos + 1 < len(slide_timings) else duration
        base_dur = max(0.4, float(next_start) - float(timing["start"]))
        # Pad scenes 0..N-2 by transition overlap so total timeline matches narration audio exactly.
        scene_dur = base_dur + (td if (use_xfade and pos < len(slides) - 1) else 0.0)
        clip_name = f"scene_{pos:03d}.mp4"
        _render_scene_clip(
            ffmpeg_exe,
            img_name,
            clip_name,
            scene_dur,
            slide.get("motion", "static"),
            req.aspect_ratio,
            vdir,
            cancel_event=cancel_event,
            job_id=job_id,
        )
        clip_names.append(clip_name)
        clip_durs.append(scene_dur)

    # Join clips with smooth xfade transitions
    if progress_cb:
        progress_cb("mux", 88, len(slides), len(slides), "Đang ghép chuyển cảnh, phụ đề & xuất MP4...")

    joined_video = _join_clips_with_transitions(
        ffmpeg_exe,
        clip_names,
        clip_durs,
        req.transition,
        td,
        "joined_video.mp4",
        vdir,
        cancel_event=cancel_event,
        job_id=job_id,
    )

    out_mp4 = vdir / "lecture.mp4"
    cmd = [
        ffmpeg_exe, "-y", "-hide_banner", "-loglevel", "error",
        "-i", joined_video,
        "-i", audio_for_mux.name,
    ]
    if req.burn_subtitles and srt.strip():
        margin_v = 136 if req.aspect_ratio == "9:16" else 42
        font_sz = 18 if req.aspect_ratio == "9:16" else 20
        style = (
            f"FontName=Segoe UI,FontSize={font_sz},Bold=1,"
            f"PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,"
            f"BackColour=&H80000000,BorderStyle=3,Outline=4,Shadow=0,MarginV={margin_v}"
        )
        cmd += [
            "-vf", f"subtitles=subtitles.srt:force_style='{style}'",
            "-c:v", "libx264", "-preset", "fast", "-crf", "20", "-pix_fmt", "yuv420p",
        ]
    else:
        cmd += ["-c:v", "copy"]
    cmd += [
        "-map", "0:v:0", "-map", "1:a:0",
        "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart",
        out_mp4.name,
    ]
    proc = _run_ffmpeg(cmd, cwd=vdir, timeout=600, cancel_event=cancel_event, job_id=job_id)
    if proc.returncode != 0 or not out_mp4.is_file():
        raise HTTPException(
            status_code=500,
            detail=f"Không dựng được video bài giảng: {(proc.stderr or '').strip()[:240]}",
        )

    # Clean intermediate scene clips to save disk space, keep lecture.mp4 + subtitles.srt + slide_000.png thumb
    for fn in clip_names + ["joined_video.mp4", "narration_bgm.wav", "narration_amb.wav", "clips.txt"]:
        p = vdir / fn
        if p.is_file() and p != out_mp4:
            p.unlink(missing_ok=True)
    for pos in range(1, len(slides)):
        (vdir / f"slide_{pos:03d}.png").unlink(missing_ok=True)

    dl_name = f"{_SAFE_NAME_RE.sub('', req.title.strip())[:80] or 'bai_giang'}.mp4"
    meta = {
        "video_id": vid,
        "title": req.title.strip() or "Bài giảng",
        "download_filename": dl_name,
        "duration_seconds": round(duration, 3),
        "slide_count": len(slides),
        "aspect_ratio": req.aspect_ratio,
        "theme": req.theme,
        "engine_id": resolved_engine,
        "voice_id": resolved_voice or "",
        "created_at": time.time(),
    }
    (vdir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    entry = {
        "id": vid,
        "title": meta["title"],
        "voice_id": resolved_voice or "",
        "engine_id": resolved_engine,
        "duration_seconds": meta["duration_seconds"],
        "mode": "lecture",
    }
    return {
        "video_id": vid,
        "video_url": f"/api/dt/lecture/videos/{vid}",
        "srt_url": f"/api/dt/lecture/videos/{vid}/srt",
        "download_filename": dl_name,
        "entry": entry,
        "srt": srt,
        "slide_timings": slide_timings,
        "duration_seconds": meta["duration_seconds"],
        "elapsed_seconds": round(time.time() - t0, 3),
    }


# ── API Handlers (reused by backend/api/routers/dt_studio.py) ──────────────

router = APIRouter(dependencies=[Depends(require_this_machine)])


@router.get("/api/lecture/ai-settings", include_in_schema=False)
def api_get_ai_settings():
    cfg = _load_ai_settings()
    return {
        "provider": cfg["provider"],
        "base_url": cfg["base_url"],
        "has_api_key": bool(cfg.get("api_key")),
        "api_key_masked": _mask_key(cfg.get("api_key", "")),
        "text_model": cfg["text_model"],
        "image_model": cfg["image_model"],
    }


@router.put("/api/lecture/ai-settings", include_in_schema=False)
def api_save_ai_settings(req: AiSettingsReq):
    if req.provider == "openai" and req.base_url:
        _validate_ai_url(req.base_url)
    with _lock:
        cfg = _load_ai_settings()
        cfg["provider"] = req.provider
        cfg["base_url"] = req.base_url.strip().rstrip("/")
        cfg["text_model"] = req.text_model.strip()
        cfg["image_model"] = req.image_model.strip()
        if req.api_key is not None and req.api_key.strip():
            cfg["api_key"] = req.api_key.strip()
        _save_ai_settings(cfg)
    return api_get_ai_settings()


@router.post("/api/lecture/ai-plan", include_in_schema=False)
def api_ai_plan_lecture(req: AiPlanReq):
    cfg = _load_ai_settings()
    if not req.use_ai or cfg.get("provider") == "offline":
        return {"slides": _offline_plan_slides(req.topic, req.slide_count), "source": "offline"}
    try:
        slides = _call_ai_plan(req.topic, req.slide_count, req.audience, cfg)
        return {"slides": slides, "source": cfg["provider"]}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Không gọi được AI soạn bài giảng: {exc}") from exc


@router.post("/api/lecture/script-to-scenes", include_in_schema=False)
def api_script_to_scenes(req: ScriptToScenesReq):
    cfg = _load_ai_settings()
    if not req.use_ai or cfg.get("provider") == "offline":
        return {
            "slides": _offline_script_to_scenes(req.script, req.target_scenes, req.default_style),
            "source": "offline",
        }
    try:
        slides = _call_ai_script_to_scenes(req.script, req.target_scenes, req.default_style, cfg)
        return {"slides": slides, "source": cfg["provider"]}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Không tách được kịch bản bằng AI: {exc}") from exc


@router.post("/api/lecture/slides/upload-image", include_in_schema=False)
async def api_upload_slide_image(file: UploadFile = File(...)):
    orig = Path(file.filename or "image.png").name
    ext = Path(orig).suffix.lower()
    if ext not in (".png", ".jpg", ".jpeg", ".webp"):
        raise HTTPException(status_code=400, detail="Chỉ hỗ trợ ảnh .png, .jpg, .webp.")
    data = await file.read(15 * 1024 * 1024 + 1)
    if not data or len(data) > 15 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Ảnh không hợp lệ hoặc vượt quá 15 MB.")
    img_id = uuid.uuid4().hex
    art_dir = lecture_dir() / "uploads"
    out_path = art_dir / f"{img_id}.png"

    def _decode_and_save() -> None:
        from PIL import Image, UnidentifiedImageError

        art_dir.mkdir(parents=True, exist_ok=True)
        try:
            Image.open(io.BytesIO(data)).convert("RGB").save(str(out_path), format="PNG")
        except (UnidentifiedImageError, OSError, ValueError) as exc:
            out_path.unlink(missing_ok=True)
            raise HTTPException(status_code=400, detail="File ảnh không hợp lệ hoặc bị hỏng.") from exc

    await asyncio.to_thread(_decode_and_save)
    return {"image_id": img_id, "image_url": f"/api/dt/lecture/images/{img_id}"}


@router.post("/api/lecture/bgm/upload", include_in_schema=False)
async def api_upload_bgm(file: UploadFile = File(...)):
    orig = Path(file.filename or "bgm.mp3").name
    ext = Path(orig).suffix.lower()
    if ext not in (".mp3", ".wav", ".m4a", ".ogg", ".flac"):
        raise HTTPException(status_code=400, detail="Chỉ hỗ trợ nhạc nền .mp3, .wav, .m4a, .ogg, .flac.")
    data = await file.read(30 * 1024 * 1024 + 1)
    if not data or len(data) > 30 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="File nhạc nền không hợp lệ hoặc vượt quá 30 MB.")
    bgm_id = uuid.uuid4().hex
    bdir = lecture_dir() / "bgm"
    out_path = bdir / f"{bgm_id}{ext}"

    def _write_and_probe() -> float:
        bdir.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(data)
        try:
            info = sf.info(str(out_path))
            return round(float(info.duration), 2)
        except Exception:
            return 0.0

    dur_s = await asyncio.to_thread(_write_and_probe)
    return {"bgm_id": bgm_id, "filename": orig, "duration_seconds": dur_s}


@router.post("/api/lecture/slides/render-image", include_in_schema=False)
def api_render_slide_image(req: RenderSlideImageReq):
    art_dir = lecture_dir() / "uploads"
    art_dir.mkdir(parents=True, exist_ok=True)
    ill_path: Optional[Path] = None
    if req.slide.image_id and _ID_RE.fullmatch(req.slide.image_id):
        cand = art_dir / f"{req.slide.image_id}.png"
        if cand.is_file():
            ill_path = cand

    if req.generate_ai_art and req.slide.image_prompt.strip():
        cfg = _load_ai_settings()
        if cfg.get("provider") == "offline" or not (cfg.get("api_key") or "").strip():
            raise HTTPException(
                status_code=400,
                detail="Cần chọn Gemini hoặc OpenAI và nhập API Key trong Cài đặt AI để sinh ảnh minh họa.",
            )
        ai_art_id = uuid.uuid4().hex
        ai_art_path = art_dir / f"{ai_art_id}.png"
        try:
            if _generate_ai_illustration(req.slide.image_prompt, cfg, ai_art_path, aspect_ratio=req.aspect_ratio):
                ill_path = ai_art_path
            else:
                raise HTTPException(status_code=400, detail="Model sinh ảnh không trả về dữ liệu hình ảnh.")
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"Không tạo được ảnh minh hoạ AI: {exc}") from exc

    preview_id = uuid.uuid4().hex
    out_path = art_dir / f"{preview_id}.png"
    render_slide_png(
        req.slide.model_dump(),
        out_path,
        slide_num=req.slide_num,
        total_slides=req.total_slides,
        lecture_title=req.lecture_title,
        theme=req.theme,
        aspect_ratio=req.aspect_ratio,
        illustration_path=ill_path,
    )
    return {
        "preview_id": preview_id,
        "preview_url": f"/api/dt/lecture/images/{preview_id}",
        "illustration_id": ill_path.stem if ill_path else None,
    }


@router.post("/api/lecture/slides/generate-art", include_in_schema=False)
def api_generate_slides_art(req: GenerateSlidesArtReq):
    cfg = _load_ai_settings()
    if cfg.get("provider") == "offline" or not (cfg.get("api_key") or "").strip():
        raise HTTPException(
            status_code=400,
            detail="Cần cấu hình Google Gemini hoặc OpenAI API Key trong Cài đặt AI để sinh ảnh hàng loạt.",
        )
    art_dir = lecture_dir() / "uploads"
    art_dir.mkdir(parents=True, exist_ok=True)
    results: list[dict[str, Any]] = []
    total = len(req.slides)
    for pos, slide in enumerate(req.slides):
        if slide.image_id and not req.overwrite_existing and _ID_RE.fullmatch(slide.image_id):
            cand = art_dir / f"{slide.image_id}.png"
            if cand.is_file():
                results.append(
                    {
                        "index": pos,
                        "image_id": slide.image_id,
                        "preview_url": f"/api/dt/lecture/images/{slide.image_id}",
                        "ok": True,
                        "skipped": True,
                    }
                )
                continue
        prompt = slide.image_prompt.strip() or f"Clean modern educational illustration for {slide.title}, no text"
        art_id = uuid.uuid4().hex
        art_path = art_dir / f"{art_id}.png"
        try:
            ok = _generate_ai_illustration(prompt, cfg, art_path, aspect_ratio=req.aspect_ratio)
            if not ok:
                results.append({"index": pos, "ok": False, "error": "API không trả về ảnh."})
                continue
            prev_id = uuid.uuid4().hex
            slide_dict = {**slide.model_dump(), "image_id": art_id}
            render_slide_png(
                slide_dict,
                art_dir / f"{prev_id}.png",
                slide_num=pos + 1,
                total_slides=total,
                lecture_title=req.lecture_title,
                theme=req.theme,
                aspect_ratio=req.aspect_ratio,
                illustration_path=art_path,
            )
            results.append(
                {
                    "index": pos,
                    "image_id": art_id,
                    "image_url": f"/api/dt/lecture/images/{art_id}",
                    "preview_url": f"/api/dt/lecture/images/{prev_id}",
                    "ok": True,
                }
            )
        except Exception as exc:
            art_path.unlink(missing_ok=True)
            results.append({"index": pos, "ok": False, "error": str(exc)[:220]})
    return {"results": results, "generated": sum(1 for r in results if r.get("ok") and not r.get("skipped"))}


@router.post("/api/lecture/slides/preview-audio", include_in_schema=False)
def api_preview_slide_audio(req: PreviewSlideAudioReq):
    text = (req.text or "").strip()
    if not text:
        raise HTTPException(status_code=400, detail="Chưa có lời đọc cho cảnh này.")
    if req.math_mode:
        check = validate_slides_math([{"index": 0, "title": "Preview", "text": text}])
        if not check["valid"]:
            raise HTTPException(status_code=400, detail=check["errors"][0]["detail"])

    backend, resolved_engine, resolved_voice = _resolve_lecture_backend(req.engine_id, req.voice_id)
    sr = int(getattr(backend, "sample_rate", 48_000) or 48_000)
    try:
        with _synth_lock:
            rendered = backend.generate(
                text,
                voice=resolved_voice,
                speed=req.speed,
                temperature=req.temperature,
                math_mode=req.math_mode,
            )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    wav = rendered.detach().cpu().numpy().reshape(-1).astype(np.float32) if hasattr(rendered, "detach") else np.asarray(rendered, dtype=np.float32).reshape(-1)
    if wav.size == 0:
        raise HTTPException(status_code=500, detail="Không tạo được âm thanh nghe thử.")
    wav = _mark_lecture_audio(wav, sr, context="dt_lecture.preview_audio")

    pdir = lecture_dir() / "previews"
    pdir.mkdir(parents=True, exist_ok=True)
    # Keep preview folder tidy (latest 20 files)
    try:
        old = sorted(pdir.glob("*.wav"), key=lambda p: p.stat().st_mtime, reverse=True)[20:]
        for p in old:
            p.unlink(missing_ok=True)
    except OSError:
        pass
    pid = uuid.uuid4().hex
    out_wav = pdir / f"{pid}.wav"
    with sf.SoundFile(str(out_wav), mode="w", samplerate=sr, channels=1, format="WAV", subtype="PCM_16") as out:
        ai_label.label(out)
        out.write(wav)
    return {
        "preview_id": pid,
        "audio_url": f"/api/dt/lecture/previews/{pid}",
        "duration_seconds": round(len(wav) / sr, 3),
        "engine_id": resolved_engine,
        "voice_id": resolved_voice,
    }


@router.get("/api/lecture/previews/{pid}", include_in_schema=False)
def api_get_preview_audio(pid: str):
    if not _ID_RE.fullmatch(pid):
        raise HTTPException(status_code=404, detail="Không tìm thấy âm thanh nghe thử.")
    p = lecture_dir() / "previews" / f"{pid}.wav"
    if not p.is_file():
        raise HTTPException(status_code=404, detail="Không tìm thấy âm thanh nghe thử.")
    return FileResponse(str(p), media_type="audio/wav", headers={"Cache-Control": "no-store"})


@router.get("/api/lecture/images/{img_id}", include_in_schema=False)
def api_get_lecture_image(img_id: str):
    if not _ID_RE.fullmatch(img_id):
        raise HTTPException(status_code=404, detail="Không tìm thấy ảnh slide.")
    p = lecture_dir() / "uploads" / f"{img_id}.png"
    if not p.is_file():
        raise HTTPException(status_code=404, detail="Không tìm thấy ảnh slide.")
    return FileResponse(str(p), media_type="image/png", headers={"Cache-Control": "no-store"})


@router.post("/api/lecture/parse", include_in_schema=False)
def api_parse_lecture(req: ParseLectureReq):
    return {"slides": parse_slides(req.raw_text)}


@router.post("/api/lecture/validate-math", include_in_schema=False)
def api_validate_lecture_math(req: ValidateLectureReq):
    return validate_slides_math([s.model_dump() for s in req.slides])


@router.post("/api/lecture/generate", include_in_schema=False)
def api_generate_lecture(req: GenerateLectureReq):
    t0 = time.time()
    try:
        slides, wav_path, sr, duration, srt, slide_timings, _, _ = _synthesize_lecture_slides(req)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "audio_path": str(wav_path),
        "srt": srt,
        "slide_timings": slide_timings,
        "duration_seconds": round(duration, 3),
        "elapsed_seconds": round(time.time() - t0, 3),
    }


@router.post("/api/lecture/generate-video", include_in_schema=False)
def api_generate_lecture_video(req: GenerateLectureVideoReq):
    try:
        return _render_lecture_video_core(req)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# ── Async Video Render Jobs (Live Progress + Cancel) ───────────────────────


def _prune_old_jobs() -> None:
    if len(_jobs) <= 40:
        return
    ordered = sorted(_jobs.items(), key=lambda kv: kv[1].get("created_at", 0))
    for jid, info in ordered[:-40]:
        if info.get("status") in ("done", "error", "cancelled"):
            _jobs.pop(jid, None)
            _job_cancels.pop(jid, None)
            _job_procs.pop(jid, None)


def api_start_lecture_job(req: GenerateLectureVideoReq) -> dict[str, Any]:
    job_id = uuid.uuid4().hex
    cancel_ev = threading.Event()
    total_slides = len([s for s in req.slides if s.text.strip()])
    state: dict[str, Any] = {
        "job_id": job_id,
        "status": "running",
        "stage": "queued",
        "percent": 2,
        "current_slide": 0,
        "total_slides": total_slides,
        "message": "Đang khởi tạo tiến trình dựng video...",
        "result": None,
        "error": None,
        "created_at": time.time(),
    }
    with _jobs_lock:
        _prune_old_jobs()
        _jobs[job_id] = state
        _job_cancels[job_id] = cancel_ev
        _job_procs[job_id] = None

    def _on_progress(stage: str, pct: int, cur_s: int, tot_s: int, msg: str) -> None:
        with _jobs_lock:
            j = _jobs.get(job_id)
            if j is not None and j["status"] == "running":
                j.update(stage=stage, percent=max(0, min(99, pct)), current_slide=cur_s, total_slides=tot_s, message=msg)

    def _worker() -> None:
        try:
            res = _render_lecture_video_core(req, progress_cb=_on_progress, cancel_event=cancel_ev, job_id=job_id)
            with _jobs_lock:
                j = _jobs.get(job_id)
                if j is not None:
                    j.update(status="done", stage="done", percent=100, message="Hoàn tất xuất video!", result=res)
        except HTTPException as exc:
            with _jobs_lock:
                j = _jobs.get(job_id)
                if j is not None:
                    j.update(status="cancelled" if cancel_ev.is_set() else "error", error=str(exc.detail), message=str(exc.detail))
        except Exception as exc:
            with _jobs_lock:
                j = _jobs.get(job_id)
                if j is not None:
                    status = "cancelled" if cancel_ev.is_set() else "error"
                    j.update(status=status, error=str(exc), message=str(exc))

    threading.Thread(target=_worker, name=f"dt-lecture-{job_id[:8]}", daemon=True).start()
    return dict(state)


def api_get_lecture_job(job_id: str) -> dict[str, Any]:
    with _jobs_lock:
        j = _jobs.get(job_id)
        if j is None:
            raise HTTPException(status_code=404, detail="Không tìm thấy tiến trình dựng video.")
        return dict(j)


def api_cancel_lecture_job(job_id: str) -> dict[str, Any]:
    with _jobs_lock:
        ev = _job_cancels.get(job_id)
        proc = _job_procs.get(job_id)
        j = _jobs.get(job_id)
        if j is None or ev is None:
            raise HTTPException(status_code=404, detail="Không tìm thấy tiến trình dựng video.")
        ev.set()
        if j["status"] == "running":
            j["message"] = "Đang huỷ..."
    if proc is not None and proc.poll() is None:
        try:
            proc.terminate()
        except Exception:
            pass
    return {"job_id": job_id, "cancelling": True}


# ── History & Video Serving ────────────────────────────────────────────────


def api_list_lecture_history(limit: int = 20) -> dict[str, Any]:
    root = lecture_dir()
    if not root.is_dir():
        return {"videos": []}
    items: list[dict[str, Any]] = []
    for child in root.iterdir():
        if not child.is_dir() or not _ID_RE.fullmatch(child.name):
            continue
        mp4 = child / "lecture.mp4"
        if not mp4.is_file():
            continue
        meta_path = child / "meta.json"
        meta: dict[str, Any] = {}
        if meta_path.is_file():
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
            except Exception:
                meta = {}
        vid = child.name
        items.append(
            {
                "video_id": vid,
                "title": meta.get("title") or "Bài giảng",
                "download_filename": meta.get("download_filename") or f"{vid}.mp4",
                "duration_seconds": meta.get("duration_seconds") or 0.0,
                "slide_count": meta.get("slide_count") or 0,
                "aspect_ratio": meta.get("aspect_ratio") or "16:9",
                "theme": meta.get("theme") or "tech_dark",
                "created_at": meta.get("created_at") or mp4.stat().st_mtime,
                "video_url": f"/api/dt/lecture/videos/{vid}",
                "srt_url": f"/api/dt/lecture/videos/{vid}/srt" if (child / "subtitles.srt").is_file() else None,
            }
        )
    items.sort(key=lambda x: float(x.get("created_at") or 0), reverse=True)
    return {"videos": items[: max(1, min(50, limit))]}


@router.get("/api/lecture/videos/{vid}", include_in_schema=False)
def api_get_lecture_video(vid: str):
    if not _ID_RE.fullmatch(vid):
        raise HTTPException(status_code=404, detail="Không tìm thấy video bài giảng.")
    vdir = lecture_dir() / vid
    mp4 = vdir / "lecture.mp4"
    if not mp4.is_file():
        raise HTTPException(status_code=404, detail="Không tìm thấy video bài giảng.")
    dl = "lecture.mp4"
    meta = vdir / "meta.json"
    if meta.is_file():
        try:
            dl = json.loads(meta.read_text(encoding="utf-8")).get("download_filename", dl)
        except Exception:
            pass
    return FileResponse(str(mp4), media_type="video/mp4", filename=dl, headers={"Cache-Control": "no-store"})


def api_get_lecture_srt(vid: str):
    if not _ID_RE.fullmatch(vid):
        raise HTTPException(status_code=404, detail="Không tìm thấy phụ đề bài giảng.")
    srt_path = lecture_dir() / vid / "subtitles.srt"
    if not srt_path.is_file():
        raise HTTPException(status_code=404, detail="Không tìm thấy phụ đề bài giảng.")
    return FileResponse(
        str(srt_path),
        media_type="text/plain; charset=utf-8",
        filename=f"{vid}.srt",
        headers={"Cache-Control": "no-store"},
    )


def api_delete_lecture_video(vid: str) -> dict[str, Any]:
    if not _ID_RE.fullmatch(vid):
        raise HTTPException(status_code=404, detail="Không tìm thấy video bài giảng.")
    vdir = lecture_dir() / vid
    if not vdir.is_dir():
        raise HTTPException(status_code=404, detail="Không tìm thấy video bài giảng.")
    shutil.rmtree(str(vdir), ignore_errors=True)
    return {"deleted": vid}
