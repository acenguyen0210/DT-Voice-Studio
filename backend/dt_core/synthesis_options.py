"""Persisted DT synthesis options and unified Vietnamese TTS preprocessing pipeline.

Stores options in ``%LOCALAPPDATA%\\DTVoiceStudio\\dt-options.json`` (overridable
via ``DT_DATA_DIR``) and applies:
  - Content Guard (optional)
  - LaTeX math preprocessing (`math_mode`)
  - Vietnamese Pronunciation Dictionary
  - 10 Voice Styles DSP (`[vui vẻ]`..`[vang phòng]`)
  - Builtin & custom `[sfx:...]` audio injection
  - `[nghỉ ...]` pause silence insertion
  - Optional ONNX 44.1 kHz output denoising
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import threading
from pathlib import Path
from typing import Any, Callable, Optional

import numpy as np

from dt_core.paths import dt_data_dir

_LONG_BLOCK_CHARS = 3000
_PARAGRAPH_SPLIT_RE = re.compile(r"\r?\n+")


def _report_progress_best_effort() -> None:
    """Keep VoiceStudio's GPU pool watchdog alive across long multi-block scripts."""
    try:
        mm = sys.modules.get("services.model_manager")
        if mm is not None and hasattr(mm, "report_generate_progress"):
            mm.report_generate_progress()
    except Exception:
        pass


def _split_long_blocks(text: str, limit: int = _LONG_BLOCK_CHARS) -> list[tuple[str, float]]:
    """Split long Vietnamese scripts into sentence/paragraph blocks (~3,000 chars)
    carrying the exact ``V3_GAP_SILENCE`` gap after each block (no overlap crossfade)."""
    from dt_core.vieneu_utils.core_utils import V3_GAP_SILENCE, split_into_sentences

    if len(text) <= limit:
        return [(text, 0.0)]

    units: list[tuple[int, str]] = []
    for pi, para in enumerate(p.strip() for p in _PARAGRAPH_SPLIT_RE.split(text) if p.strip()):
        for sent in split_into_sentences(para) or [para]:
            if sent.strip():
                units.append((pi, sent.strip()))

    if not units:
        return [(text, 0.0)]

    def _join_units(items: list[tuple[int, str]]) -> str:
        paras: dict[int, list[str]] = {}
        for idx, s in items:
            paras.setdefault(idx, []).append(s)
        return "\n".join(" ".join(sents) for sents in paras.values())

    blocks: list[tuple[str, float]] = []
    cur: list[tuple[int, str]] = []
    cur_len = 0
    for pi, sent in units:
        if cur and cur_len + len(sent) + 1 > limit:
            gap = V3_GAP_SILENCE["para"] if pi != cur[-1][0] else V3_GAP_SILENCE["sentence"]
            blocks.append((_join_units(cur), gap))
            cur, cur_len = [], 0
        cur.append((pi, sent))
        cur_len += len(sent) + 1
    if cur:
        blocks.append((_join_units(cur), 0.0))
    return blocks

_lock = threading.Lock()

DEFAULT_OPTIONS: dict[str, Any] = {
    "math_mode": False,
    "content_guard": False,
    "denoise_output": False,
    "active_voice_id": "Hải Đăng",
    "nano_steps": 10,
    "nano_cfg": 2.0,
    "nano_sway": -0.5,
}


def options_path() -> Path:
    return dt_data_dir() / "dt-options.json"


def _normalize_options(raw: dict[str, Any]) -> dict[str, Any]:
    out = dict(DEFAULT_OPTIONS)
    if not isinstance(raw, dict):
        return out
    if "math_mode" in raw:
        out["math_mode"] = bool(raw["math_mode"])
    if "content_guard" in raw:
        out["content_guard"] = bool(raw["content_guard"])
    if "denoise_output" in raw:
        out["denoise_output"] = bool(raw["denoise_output"])
    if "active_voice_id" in raw and isinstance(raw["active_voice_id"], str):
        val = raw["active_voice_id"].strip()
        if val:
            out["active_voice_id"] = val[:120]
    if "nano_steps" in raw:
        try:
            out["nano_steps"] = max(2, min(50, int(raw["nano_steps"])))
        except (TypeError, ValueError):
            pass
    if "nano_cfg" in raw:
        try:
            out["nano_cfg"] = max(0.5, min(10.0, float(raw["nano_cfg"])))
        except (TypeError, ValueError):
            pass
    if "nano_sway" in raw:
        try:
            out["nano_sway"] = max(-2.0, min(2.0, float(raw["nano_sway"])))
        except (TypeError, ValueError):
            pass
    return out


def get_options() -> dict[str, Any]:
    with _lock:
        path = options_path()
        try:
            saved = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            saved = {}
        return _normalize_options(saved)


def update_options(patch: dict[str, Any]) -> dict[str, Any]:
    with _lock:
        path = options_path()
        try:
            saved = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(saved, dict):
                saved = {}
        except (OSError, ValueError):
            saved = {}
        merged = _normalize_options({**saved, **{k: v for k, v in (patch or {}).items() if v is not None}})
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=path.parent, delete=False, suffix=".tmp"
            ) as fh:
                tmp = Path(fh.name)
                json.dump(merged, fh, ensure_ascii=False, indent=2)
            os.replace(tmp, path)
        finally:
            if tmp is not None:
                tmp.unlink(missing_ok=True)
        return merged


def preprocess_vietnamese_text(
    text: str,
    *,
    math_mode: Optional[bool] = None,
    content_guard: Optional[bool] = None,
    apply_pronunciation: bool = True,
) -> str:
    """Run DT Vietnamese text pipeline (content_guard -> math_mode -> pronunciation dict)."""
    opts = get_options()
    use_math = opts["math_mode"] if math_mode is None else bool(math_mode)
    use_guard = opts["content_guard"] if content_guard is None else bool(content_guard)

    out = text or ""
    if use_guard:
        from dt_core.vieneu_utils.content_guard import check_text

        result = check_text(out)
        if not result.allowed:
            raise ValueError(result.reason or "Nội dung không phù hợp theo bộ lọc an toàn.")

    if use_math:
        from dt_core.vieneu_utils.phonemize_text import preprocess_math

        out = preprocess_math(out, math_mode=True)

    if apply_pronunciation:
        from dt_core.pronunciation_settings import apply as apply_pron

        out = apply_pron(out)

    return out


def synthesize_with_dt_pipeline(
    text: str,
    synth_chunk: Callable[[str], np.ndarray],
    sample_rate: int,
    *,
    speed: float = 1.0,
    math_mode: Optional[bool] = None,
    content_guard: Optional[bool] = None,
    denoise_output: Optional[bool] = None,
) -> np.ndarray:
    """Synthesize text with DT preprocessing, 10 Voice Styles, [sfx:...], [nghỉ], and optional ONNX denoise."""
    from dt_core.sound_effects import load_sfx_audio
    from dt_core.vieneu_utils.expression_tags import (
        apply_voice_style,
        has_expression_or_sfx,
        parse_expression_segments,
        style_speed_factor,
    )
    from dt_core.vieneu_utils.pause_tags import split_pauses
    from dt_core.vieneu_utils.time_stretch import time_stretch

    opts = get_options()
    use_denoise = opts["denoise_output"] if denoise_output is None else bool(denoise_output)

    prepared = preprocess_vietnamese_text(
        text,
        math_mode=math_mode,
        content_guard=content_guard,
    )

    pieces: list[np.ndarray] = []

    def _speak_plain(segment_text: str, style_id: Optional[str] = None) -> None:
        from dt_core.vieneu_utils.core_utils import join_audio_chunks

        for sub_text, pause_sec in split_pauses(segment_text):
            cleaned = (sub_text or "").strip()
            if cleaned:
                blocks = _split_long_blocks(cleaned)
                block_wavs: list[np.ndarray] = []
                block_gaps: list[float] = []
                for idx, (block_text, gap_after) in enumerate(blocks):
                    wav = np.asarray(synth_chunk(block_text), dtype=np.float32).reshape(-1)
                    if wav.size > 0:
                        block_wavs.append(wav)
                        if idx < len(blocks) - 1:
                            block_gaps.append(gap_after)
                    if len(blocks) > 1:
                        _report_progress_best_effort()
                if block_wavs:
                    joined = (
                        join_audio_chunks(block_wavs, sample_rate, silence_ps=block_gaps)
                        if len(block_wavs) > 1
                        else block_wavs[0]
                    )
                    if style_id:
                        sf_rate = style_speed_factor(style_id)
                        if abs(sf_rate - 1.0) > 1e-3:
                            joined = np.asarray(time_stretch(joined, sf_rate, sample_rate), dtype=np.float32).reshape(-1)
                        joined = apply_voice_style(joined, sample_rate, style_id)
                    pieces.append(joined)
            if pause_sec and pause_sec > 0:
                n_pad = int(round(sample_rate * float(pause_sec)))
                if n_pad > 0:
                    pieces.append(np.zeros(n_pad, dtype=np.float32))

    if has_expression_or_sfx(prepared):
        for ev in parse_expression_segments(prepared):
            kind = ev.get("kind")
            if kind == "speech":
                _speak_plain(str(ev.get("text") or ""), ev.get("style"))
            elif kind == "pause":
                dur = float(ev.get("seconds") or 0.0)
                if dur > 0:
                    pieces.append(np.zeros(int(round(sample_rate * dur)), dtype=np.float32))
            elif kind == "sfx":
                sfx_wav = load_sfx_audio(str(ev.get("name") or ev.get("sfx_id") or ""), target_sr=sample_rate)
                if sfx_wav is not None and sfx_wav.size > 0:
                    pieces.append(sfx_wav)
    else:
        _speak_plain(prepared, None)

    if not pieces:
        return np.zeros(0, dtype=np.float32)

    audio = np.concatenate(pieces).astype(np.float32, copy=False)
    if speed and abs(float(speed) - 1.0) > 1e-3 and audio.size > 0:
        audio = np.asarray(time_stretch(audio, float(speed), sample_rate), dtype=np.float32).reshape(-1)

    if use_denoise and audio.size > 0:
        try:
            from dt_core.audio_denoiser import _denoise_long, _get_denoiser
            import soxr

            denoiser = _get_denoiser()
            clean_44k = _denoise_long(denoiser, audio, sample_rate)
            if sample_rate != 44_100:
                audio = soxr.resample(clean_44k, 44_100, sample_rate).astype(np.float32)
            else:
                audio = clean_44k.astype(np.float32)
        except Exception:
            pass

    return audio
