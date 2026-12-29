"""Content Guard cho các chunk âm thanh đã sinh xong của VieNeu-TTS v3 Turbo.

Hỗ trợ hai mức:
1. ``trim_trailing_artifacts`` (torch-free, chạy mặc định khi bật Content Guard):
   phát hiện trường hợp mô hình AR bắn trượt stop-token tạo khoảng lặng dài bất
   thường (> 450 ms) theo sau bởi một đoạn ngắn cuối câu (babble/hallucination
   tail) và cắt gọn ngay tại khoảng lặng kèm fade-out 5 ms, không chạm vào lời
   nói bình thường.
2. ``trim_unrequested_tail``: cắt đuôi thừa theo word-timestamps (tương thích
   công thức ``WhisperTailGuard`` của pnnbao97/VieNeu-TTS docs/content_guard.md).
"""
from __future__ import annotations

import math
import re
import unicodedata
from typing import Any, Callable, Sequence

import numpy as np

_MARKUP_RE = re.compile(r"(<\|emotion_\d+\|>|\[[^\]]+\])")


def trim_trailing_artifacts(
    audio: np.ndarray,
    sample_rate: int,
    text: str = "",
    *,
    min_silence_s: float = 0.45,
    max_tail_s: float = 0.9,
) -> np.ndarray:
    """Cắt đuôi ảo giác (babble tail) tách biệt sau khoảng lặng dài ở cuối chunk.

    Một chunk đơn câu bình thường hiếm khi có khoảng lặng tuyệt đối > 450 ms rồi
    lại phát thêm một mẩu ngắn ở cuối (đặc trưng lỗi stop-token). Giữ nguyên vẹn
    audio nếu không thấy mẫu lỗi rõ ràng.
    """
    wav = np.asarray(audio, dtype=np.float32)
    if wav.ndim != 1 or len(wav) == 0 or sample_rate <= 0:
        return wav

    peak = float(np.max(np.abs(wav)))
    if not math.isfinite(peak) or peak < 1e-4:
        return wav

    frame = max(1, int(round(sample_rate * 0.02)))  # cửa sổ 20 ms
    n_frames = len(wav) // frame
    if n_frames < 30:
        return wav

    rms = np.sqrt(np.mean(wav[: n_frames * frame].reshape(n_frames, frame) ** 2, axis=1))
    thresh = max(peak * 0.025, 1e-4)
    active = rms > thresh
    if not np.any(active):
        return wav

    # Tìm các khoảng hoạt động (start_frame, end_frame) liên tiếp
    runs: list[tuple[int, int]] = []
    in_run = False
    start = 0
    for idx, flag in enumerate(active):
        if flag and not in_run:
            start = idx
            in_run = True
        elif not flag and in_run:
            runs.append((start, idx))
            in_run = False
    if in_run:
        runs.append((start, n_frames))

    if len(runs) < 2:
        return wav

    # Kiểm tra khoảng lặng trước đoạn cuối cùng
    prev_end = runs[-2][1]
    last_start, last_end = runs[-1]
    gap_s = (last_start - prev_end) * frame / sample_rate
    tail_s = (last_end - last_start) * frame / sample_rate
    main_s = (prev_end - runs[0][0]) * frame / sample_rate

    if gap_s >= min_silence_s and tail_s <= max_tail_s and main_s >= 0.35:
        cut_sample = min(len(wav), int((prev_end + 2) * frame))
        out = wav[:cut_sample].copy()
        fade = min(int(round(sample_rate * 0.005)), len(out))
        if fade > 1:
            out[-fade:] *= np.linspace(1.0, 0.0, fade, dtype=np.float32)
        return out

    return wav


def _tokens(text: str) -> list[str]:
    norm = unicodedata.normalize("NFC", text).casefold().replace("’", "'")
    norm = _MARKUP_RE.sub(" ", norm)
    return re.findall(r"[^\W_]+(?:'[^\W_]+)*", norm)


def trim_unrequested_tail(
    audio: np.ndarray,
    sample_rate: int,
    text: str,
    chunks: Sequence[dict[str, Any]],
) -> np.ndarray:
    """Cắt phần từ thừa cuối câu dựa trên word-timestamp ASR (tương thích VieNeu-TTS)."""
    wav = np.asarray(audio, dtype=np.float32)
    expected = _tokens(text)
    if not expected or wav.ndim != 1 or len(wav) == 0 or sample_rate <= 0:
        return wav

    observed = [(tok, i) for i, ch in enumerate(chunks) for tok in _tokens(str(ch.get("text", "")))]
    if [t for t, _ in observed[: len(expected)]] != expected or len(observed) <= len(expected):
        return wav

    last_idx = observed[len(expected) - 1][1]
    extra_idx = observed[len(expected)][1]
    if last_idx == extra_idx:
        return wav
    try:
        end_s = float(chunks[last_idx]["timestamp"][1])
        start_s = float(chunks[extra_idx]["timestamp"][0])
    except (KeyError, TypeError, ValueError, IndexError):
        return wav
    if start_s - end_s < 0.08:
        return wav
    cut = int(round(((end_s + start_s) / 2.0) * sample_rate))
    cut = max(1, min(len(wav), cut))
    out = wav[:cut].copy()
    fade = min(int(round(sample_rate * 0.005)), len(out))
    if fade > 1:
        out[-fade:] *= np.linspace(1.0, 0.0, fade, dtype=np.float32)
    return out


ContentGuardFn = Callable[[np.ndarray, int, str], np.ndarray]
