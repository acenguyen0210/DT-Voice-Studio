"""Thẻ biểu cảm giọng nói (prosody + DSP) và phân tách thẻ âm thanh [sfx:...].

Hoạt động độc lập với mô hình TTS (tương thích VieNeu, Supertonic, Kokoro) và giữ
nguyên hoàn toàn 3 thẻ phi ngôn ngữ gốc ([cười], [thở dài], [hắng giọng]).
"""
from __future__ import annotations

import re
from typing import Any, Optional

import numpy as np
from scipy import signal

from dt_core.vieneu_utils.pause_tags import parse_pause

# 10 sắc thái biểu cảm & hiệu ứng không gian (id -> cấu hình + bí danh).
VOICE_STYLES: dict[str, dict[str, Any]] = {
    "vui_ve": {
        "id": "vui_ve",
        "tag": "[vui vẻ]",
        "label": "Vui vẻ",
        "group": "emotion",
        "speed": 1.06,
        "pitch_steps": 0.8,
        "aliases": ("vui vẻ", "vui ve", "vui", "happy", "cheerful"),
    },
    "hao_hung": {
        "id": "hao_hung",
        "tag": "[hào hứng]",
        "label": "Hào hứng",
        "group": "emotion",
        "speed": 1.12,
        "pitch_steps": 1.2,
        "aliases": ("hào hứng", "hao hung", "excited", "energetic"),
    },
    "buon": {
        "id": "buon",
        "tag": "[buồn]",
        "label": "Buồn",
        "group": "emotion",
        "speed": 0.88,
        "pitch_steps": -1.0,
        "aliases": ("buồn", "buon", "sad"),
    },
    "tram_am": {
        "id": "tram_am",
        "tag": "[trầm ấm]",
        "label": "Trầm ấm",
        "group": "emotion",
        "speed": 0.93,
        "pitch_steps": -0.8,
        "aliases": ("trầm ấm", "tram am", "warm", "deep"),
    },
    "thi_tham": {
        "id": "thi_tham",
        "tag": "[thì thầm]",
        "label": "Thì thầm",
        "group": "emotion",
        "speed": 0.94,
        "pitch_steps": 0.0,
        "aliases": ("thì thầm", "thi tham", "whisper"),
    },
    "nhan_manh": {
        "id": "nhan_manh",
        "tag": "[nhấn mạnh]",
        "label": "Nhấn mạnh",
        "group": "emotion",
        "speed": 0.96,
        "pitch_steps": 0.3,
        "aliases": ("nhấn mạnh", "nhan manh", "emphasis", "strong"),
    },
    "khan_truong": {
        "id": "khan_truong",
        "tag": "[khẩn trương]",
        "label": "Khẩn trương",
        "group": "emotion",
        "speed": 1.15,
        "pitch_steps": 0.5,
        "aliases": ("khẩn trương", "khan truong", "urgent"),
    },
    "dien_thoai": {
        "id": "dien_thoai",
        "tag": "[điện thoại]",
        "label": "Điện thoại",
        "group": "space",
        "speed": 1.0,
        "pitch_steps": 0.0,
        "aliases": ("điện thoại", "dien thoai", "phone"),
    },
    "loa_phat_thanh": {
        "id": "loa_phat_thanh",
        "tag": "[loa phát thanh]",
        "label": "Loa phát thanh",
        "group": "space",
        "speed": 1.0,
        "pitch_steps": 0.0,
        "aliases": ("loa phát thanh", "loa phat thanh", "radio", "pa"),
    },
    "vang_phong": {
        "id": "vang_phong",
        "tag": "[vang phòng]",
        "label": "Vang phòng",
        "group": "space",
        "speed": 0.98,
        "pitch_steps": 0.0,
        "aliases": ("vang phòng", "vang phong", "reverb", "hall"),
    },
}

_ALIAS_TO_STYLE: dict[str, str] = {
    alias.lower(): sid
    for sid, spec in VOICE_STYLES.items()
    for alias in spec["aliases"]
}

_BRACKET_RE = re.compile(r"\[([^\[\]]+)\]")
_PAUSE_HEAD_RE = re.compile(r"^\s*(?:nghỉ|nghi|ngừng|ngung|pause)(?![^\W\d_])(.*)$", re.IGNORECASE)
_SFX_RE = re.compile(r"^\s*sfx\s*:\s*([A-Za-z0-9_-]{1,48})\s*$", re.IGNORECASE)


def resolve_style_id(raw: str) -> Optional[str]:
    key = " ".join((raw or "").strip().lower().split())
    return _ALIAS_TO_STYLE.get(key)


def has_expression_or_sfx(text: str) -> bool:
    if not text or "[" not in text:
        return False
    for m in _BRACKET_RE.finditer(text):
        inner = m.group(1).strip()
        if _SFX_RE.match(inner):
            return True
        if inner.startswith("/") and resolve_style_id(inner[1:]) is not None:
            return True
        if resolve_style_id(inner) is not None:
            return True
    return False


def parse_expression_segments(text: str) -> list[dict[str, Any]]:
    """Tách văn bản thành chuỗi sự kiện ``speech`` (kèm ``style``), ``sfx``, ``pause``.

    Giữ nguyên các thẻ phi ngôn ngữ của model ([cười], [thở dài], [hắng giọng]) trong
    đoạn ``speech`` để engine tự phát âm.
    """
    if not text:
        return []
    events: list[dict[str, Any]] = []
    current_style: Optional[str] = None
    buf_start = 0

    def flush_text(chunk: str, style: Optional[str]) -> None:
        cleaned = chunk.strip()
        if cleaned:
            events.append({"kind": "speech", "text": cleaned, "style": style})

    for m in _BRACKET_RE.finditer(text):
        inner = m.group(1).strip()

        # 1. Thẻ SFX: [sfx:ting]
        m_sfx = _SFX_RE.match(inner)
        if m_sfx:
            flush_text(text[buf_start:m.start()], current_style)
            events.append({"kind": "sfx", "name": m_sfx.group(1).lower()})
            buf_start = m.end()
            continue

        # 2. Thẻ nghỉ: [nghỉ 1s]
        m_pause = _PAUSE_HEAD_RE.match(inner)
        if m_pause:
            flush_text(text[buf_start:m.start()], current_style)
            sec = parse_pause(m_pause.group(1))
            if sec > 0:
                if events and events[-1]["kind"] == "pause":
                    events[-1]["seconds"] += sec
                else:
                    events.append({"kind": "pause", "seconds": sec})
            buf_start = m.end()
            continue

        # 3. Thẻ đóng biểu cảm: [/vui vẻ]
        if inner.startswith("/"):
            closing = resolve_style_id(inner[1:])
            if closing is not None:
                flush_text(text[buf_start:m.start()], current_style)
                if current_style == closing:
                    current_style = None
                buf_start = m.end()
                continue

        # 4. Thẻ mở biểu cảm: [vui vẻ]
        opening = resolve_style_id(inner)
        if opening is not None:
            flush_text(text[buf_start:m.start()], current_style)
            current_style = opening
            buf_start = m.end()
            continue

        # Thẻ khác ([cười], [thở dài], [hắng giọng]...) giữ nguyên trong văn bản.

    flush_text(text[buf_start:], current_style)
    return events


def _sos_filter(wav: np.ndarray, sr: int, btype: str, cutoff) -> np.ndarray:
    nyq = 0.5 * sr
    if isinstance(cutoff, (tuple, list)):
        wn = [max(0.001, min(0.99, c / nyq)) for c in cutoff]
    else:
        wn = max(0.001, min(0.99, cutoff / nyq))
    sos = signal.butter(4, wn, btype=btype, output="sos")
    return signal.sosfilt(sos, wav).astype(np.float32)


def _soft_limit(wav: np.ndarray, target_peak: float = 0.94) -> np.ndarray:
    peak = float(np.max(np.abs(wav))) if len(wav) else 0.0
    if peak > target_peak and peak > 0:
        wav = wav * (target_peak / peak)
    return np.nan_to_num(wav, nan=0.0, posinf=0.0, neginf=0.0).astype(np.float32)


def _simple_reverb(wav: np.ndarray, sr: int, delays_ms=(29, 43, 67, 97), wet: float = 0.24) -> np.ndarray:
    tail_pad = int(sr * 0.25)
    out = np.zeros(len(wav) + tail_pad, dtype=np.float32)
    out[: len(wav)] = wav
    for i, d_ms in enumerate(delays_ms):
        shift = int(sr * d_ms / 1000.0)
        gain = wet * (0.68 ** i)
        if shift < len(out):
            end = min(len(out), shift + len(wav))
            out[shift:end] += wav[: end - shift] * gain
    return out


def style_speed_factor(style: Optional[str]) -> float:
    if not style or style not in VOICE_STYLES:
        return 1.0
    return float(VOICE_STYLES[style]["speed"])


def apply_voice_style(wav: np.ndarray, sr: int, style: Optional[str]) -> np.ndarray:
    """Áp dụng sắc thái cảm xúc / hiệu ứng không gian sạch lên đoạn giọng nói."""
    if not style or style not in VOICE_STYLES or len(wav) == 0:
        return np.asarray(wav, dtype=np.float32)

    x = np.asarray(wav, dtype=np.float32)
    spec = VOICE_STYLES[style]
    pitch_steps = float(spec.get("pitch_steps", 0.0))

    if abs(pitch_steps) >= 0.15 and len(x) > int(sr * 0.1):
        try:
            import librosa

            x = librosa.effects.pitch_shift(x, sr=sr, n_steps=pitch_steps).astype(np.float32)
        except Exception:
            pass

    if style in ("vui_ve", "hao_hung"):
        bright = _sos_filter(x, sr, "highpass", 2400.0)
        x = x + 0.18 * bright
    elif style in ("buon", "tram_am"):
        warm = _sos_filter(x, sr, "lowpass", 420.0)
        x = 0.92 * x + 0.22 * warm
    elif style == "thi_tham":
        x = _sos_filter(x, sr, "highpass", 260.0)
        air = _sos_filter(x, sr, "highpass", 3200.0)
        x = (0.62 * x + 0.24 * air)
    elif style in ("nhan_manh", "khan_truong"):
        x = np.tanh(x * 1.45) / np.tanh(1.45) * 1.05
    elif style == "dien_thoai":
        x = _sos_filter(x, sr, "bandpass", (320.0, 3300.0))
        x = np.tanh(x * 1.6) / np.tanh(1.6)
    elif style == "loa_phat_thanh":
        x = _sos_filter(x, sr, "bandpass", (380.0, 4200.0))
        x = _simple_reverb(x, sr, delays_ms=(18, 37, 61), wet=0.18)
    elif style == "vang_phong":
        x = _simple_reverb(x, sr, delays_ms=(31, 53, 83, 127), wet=0.28)

    return _soft_limit(x)
