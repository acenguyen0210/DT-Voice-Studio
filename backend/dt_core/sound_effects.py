"""Thư viện Âm thanh kèm theo (SFX dựng sẵn + SFX người dùng tải lên) & Ambience.

Hỗ trợ chèn thẻ ``[sfx:ting]``, ``[sfx:whoosh]``, ``[sfx:custom_id]`` trực tiếp trong văn bản.
SFX cá nhân lưu tại ``%LOCALAPPDATA%\\DTVoiceStudio\\sfx\\<id>.wav``.
"""
from __future__ import annotations

import asyncio
import io
import os
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Optional

import numpy as np
import soundfile as sf
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from scipy import signal

from dt_core import paths as video_dubbing
from dt_core.paths import require_local_request
require_this_machine = require_local_request()

BUILTIN_SR = 48_000
MAX_SFX_BYTES = 20 * 1024 * 1024
_ID_RE = re.compile(r"^[a-z0-9_-]{1,48}$")
_ALLOWED_EXTS = {".wav", ".mp3", ".ogg", ".flac", ".m4a"}


def sfx_dir() -> Path:
    from dt_core.paths import dt_data_dir

    return dt_data_dir() / "sfx"


def _env(n: int, sr: int, attack: float = 0.005, decay: float = 0.2) -> np.ndarray:
    t = np.linspace(0, n / sr, n, endpoint=False, dtype=np.float32)
    a = np.minimum(1.0, t / max(1e-4, attack))
    d = np.exp(-t / max(1e-4, decay))
    return (a * d).astype(np.float32)


def _gen_ting(sr: int = BUILTIN_SR) -> np.ndarray:
    n = int(sr * 0.75)
    t = np.linspace(0, n / sr, n, endpoint=False, dtype=np.float32)
    sig = 0.55 * np.sin(2 * np.pi * 1318.5 * t) + 0.3 * np.sin(2 * np.pi * 2637.0 * t)
    return (sig * _env(n, sr, 0.004, 0.22)).astype(np.float32)


def _gen_chime(sr: int = BUILTIN_SR) -> np.ndarray:
    n = int(sr * 1.1)
    t = np.linspace(0, n / sr, n, endpoint=False, dtype=np.float32)
    out = np.zeros(n, dtype=np.float32)
    for idx, freq in enumerate((523.25, 659.25, 783.99, 1046.5)):
        start = int(idx * 0.09 * sr)
        sub_n = n - start
        st = t[:sub_n]
        tone = np.sin(2 * np.pi * freq * st) * _env(sub_n, sr, 0.008, 0.35)
        out[start:] += 0.28 * tone
    return out


def _gen_whoosh(sr: int = BUILTIN_SR) -> np.ndarray:
    rng = np.random.default_rng(42)
    n = int(sr * 0.65)
    noise = rng.standard_normal(n).astype(np.float32)
    sos = signal.butter(4, [250 / (sr / 2), 2600 / (sr / 2)], btype="bandpass", output="sos")
    filtered = signal.sosfilt(sos, noise).astype(np.float32)
    win = np.maximum(0.0, np.sin(np.linspace(0, np.pi, n, dtype=np.float32))) ** 1.6
    out = filtered * win
    peak = float(np.max(np.abs(out))) or 1.0
    return (out / peak * 0.65).astype(np.float32)


def _gen_pop(sr: int = BUILTIN_SR) -> np.ndarray:
    n = int(sr * 0.14)
    t = np.linspace(0, n / sr, n, endpoint=False, dtype=np.float32)
    f = 240.0 + 680.0 * (t / (n / sr))
    phase = 2 * np.pi * np.cumsum(f) / sr
    return (0.65 * np.sin(phase) * _env(n, sr, 0.003, 0.035)).astype(np.float32)


def _gen_dong(sr: int = BUILTIN_SR) -> np.ndarray:
    n = int(sr * 1.35)
    t = np.linspace(0, n / sr, n, endpoint=False, dtype=np.float32)
    sig = 0.6 * np.sin(2 * np.pi * 220.0 * t) + 0.3 * np.sin(2 * np.pi * 440.0 * t) + 0.12 * np.sin(2 * np.pi * 660.0 * t)
    return (sig * _env(n, sr, 0.006, 0.48)).astype(np.float32)


def _gen_tada(sr: int = BUILTIN_SR) -> np.ndarray:
    n = int(sr * 1.0)
    out = np.zeros(n, dtype=np.float32)
    for start_s, freqs, dec in ((0.0, (523.25, 659.25), 0.14), (0.18, (659.25, 783.99, 1046.5), 0.42)):
        start = int(start_s * sr)
        sub_n = n - start
        t = np.linspace(0, sub_n / sr, sub_n, endpoint=False, dtype=np.float32)
        chord = sum(np.sin(2 * np.pi * f * t) for f in freqs) / len(freqs)
        out[start:] += (0.55 * chord * _env(sub_n, sr, 0.006, dec)).astype(np.float32)
    return out


def _gen_click(sr: int = BUILTIN_SR) -> np.ndarray:
    n = int(sr * 0.05)
    t = np.linspace(0, n / sr, n, endpoint=False, dtype=np.float32)
    return (0.7 * np.sin(2 * np.pi * 1800.0 * t) * _env(n, sr, 0.001, 0.008)).astype(np.float32)


def _gen_beep(sr: int = BUILTIN_SR) -> np.ndarray:
    n = int(sr * 0.32)
    t = np.linspace(0, n / sr, n, endpoint=False, dtype=np.float32)
    fade = np.ones(n, dtype=np.float32)
    edge = int(sr * 0.01)
    fade[:edge] = np.linspace(0, 1, edge)
    fade[-edge:] = np.linspace(1, 0, edge)
    return (0.45 * np.sin(2 * np.pi * 1000.0 * t) * fade).astype(np.float32)


def _gen_alarm(sr: int = BUILTIN_SR) -> np.ndarray:
    n = int(sr * 0.72)
    out = np.zeros(n, dtype=np.float32)
    for i in range(3):
        st = int(i * 0.24 * sr)
        dur = int(0.14 * sr)
        t = np.linspace(0, dur / sr, dur, endpoint=False, dtype=np.float32)
        tone = 0.45 * np.sin(2 * np.pi * 880.0 * t) * _env(dur, sr, 0.004, 0.12)
        out[st : st + dur] += tone
    return out


def _gen_heartbeat(sr: int = BUILTIN_SR) -> np.ndarray:
    n = int(sr * 0.95)
    out = np.zeros(n, dtype=np.float32)
    for st_s, amp in ((0.05, 0.8), (0.28, 0.55)):
        st = int(st_s * sr)
        dur = int(0.22 * sr)
        t = np.linspace(0, dur / sr, dur, endpoint=False, dtype=np.float32)
        f = 95.0 - 45.0 * (t / (dur / sr))
        phase = 2 * np.pi * np.cumsum(f) / sr
        out[st : st + dur] += (amp * np.sin(phase) * _env(dur, sr, 0.008, 0.055)).astype(np.float32)
    return out


BUILTIN_SFX: dict[str, dict[str, Any]] = {
    "ting": {"id": "ting", "label": "Chuông ting", "category": "notify", "gen": _gen_ting},
    "chime": {"id": "chime", "label": "Hợp âm mở đầu", "category": "transition", "gen": _gen_chime},
    "whoosh": {"id": "whoosh", "label": "Lướt chuyển cảnh", "category": "transition", "gen": _gen_whoosh},
    "pop": {"id": "pop", "label": "Bong bóng bật", "category": "notify", "gen": _gen_pop},
    "dong": {"id": "dong", "label": "Chuông trầm tin tức", "category": "drama", "gen": _gen_dong},
    "tada": {"id": "tada", "label": "Hoàn thành (Tada)", "category": "notify", "gen": _gen_tada},
    "click": {"id": "click", "label": "Bấm nút", "category": "ui", "gen": _gen_click},
    "beep": {"id": "beep", "label": "Tiếng bíp", "category": "ui", "gen": _gen_beep},
    "alarm": {"id": "alarm", "label": "Cảnh báo ngắn", "category": "drama", "gen": _gen_alarm},
    "heartbeat": {"id": "heartbeat", "label": "Nhịp tim hồi hộp", "category": "drama", "gen": _gen_heartbeat},
}


def generate_ambience_wav(kind: str, duration_seconds: float, out_path: Path, sr: int = BUILTIN_SR) -> Path:
    """Tạo track âm thanh môi trường dịu mượt dài ``duration_seconds`` để trộn nền."""
    n = max(sr, int(round(sr * max(1.0, duration_seconds))))
    rng = np.random.default_rng(1234)
    white = rng.standard_normal(n).astype(np.float32)
    if kind == "rain":
        sos = signal.butter(3, [400 / (sr / 2), 4800 / (sr / 2)], btype="bandpass", output="sos")
        sig = signal.sosfilt(sos, white).astype(np.float32)
    elif kind == "ocean":
        sos = signal.butter(3, 750 / (sr / 2), btype="lowpass", output="sos")
        base = signal.sosfilt(sos, white).astype(np.float32)
        t = np.linspace(0, duration_seconds, n, endpoint=False, dtype=np.float32)
        swell = 0.55 + 0.45 * np.sin(2 * np.pi * 0.14 * t)
        sig = (base * swell).astype(np.float32)
    else:  # brown_noise
        sos = signal.butter(2, 320 / (sr / 2), btype="lowpass", output="sos")
        sig = signal.sosfilt(sos, white).astype(np.float32)

    peak = float(np.max(np.abs(sig))) or 1.0
    sig = (sig / peak * 0.35).astype(np.float32)
    fade = min(int(sr * 1.5), n // 4)
    if fade > 0:
        sig[:fade] *= np.linspace(0, 1, fade, dtype=np.float32)
        sig[-fade:] *= np.linspace(1, 0, fade, dtype=np.float32)
    sf.write(str(out_path), sig, sr, format="WAV", subtype="PCM_16")
    return out_path


def load_sfx_audio(sfx_id: str, target_sr: int = BUILTIN_SR) -> Optional[np.ndarray]:
    """Lấy mảng float32 mono của SFX dựng sẵn hoặc SFX người dùng tải lên ở đúng ``target_sr``."""
    key = (sfx_id or "").strip().lower()
    if not _ID_RE.fullmatch(key):
        return None
    if key in BUILTIN_SFX:
        wav = BUILTIN_SFX[key]["gen"](BUILTIN_SR)
        sr = BUILTIN_SR
    else:
        custom_path = sfx_dir() / f"{key}.wav"
        if not custom_path.is_file():
            return None
        data, sr = sf.read(str(custom_path), dtype="float32", always_2d=True)
        wav = data.mean(axis=1).astype(np.float32)
    if int(sr) != int(target_sr):
        import soxr

        wav = soxr.resample(wav, int(sr), int(target_sr)).astype(np.float32)
    return wav


def _slugify(name: str) -> str:
    s = re.sub(r"[^a-z0-9_-]+", "_", (name or "").strip().lower()).strip("_")
    return s[:40]


router = APIRouter(dependencies=[Depends(require_this_machine)])


@router.get("/api/sfx", include_in_schema=False)
def api_list_sfx():
    from dt_core.vieneu_utils.expression_tags import VOICE_STYLES

    items = [
        {
            "id": sid,
            "label": spec["label"],
            "tag": f"[sfx:{sid}]",
            "category": spec["category"],
            "builtin": True,
            "preview_url": f"/api/dt/sfx/{sid}/preview",
        }
        for sid, spec in BUILTIN_SFX.items()
    ]
    d = sfx_dir()
    if d.is_dir():
        for p in sorted(d.glob("*.wav")):
            sid = p.stem.lower()
            if not _ID_RE.fullmatch(sid) or sid in BUILTIN_SFX:
                continue
            items.append(
                {
                    "id": sid,
                    "label": sid.replace("_", " ").replace("-", " "),
                    "tag": f"[sfx:{sid}]",
                    "category": "custom",
                    "builtin": False,
                    "preview_url": f"/api/dt/sfx/{sid}/preview",
                }
            )
    styles = [
        {"id": s["id"], "tag": s["tag"], "label": s["label"], "group": s["group"]}
        for s in VOICE_STYLES.values()
    ]
    return {"sfx": items, "styles": styles}


@router.post("/api/sfx/upload", include_in_schema=False)
async def api_upload_sfx(file: UploadFile = File(...), name: str = Form("")):
    orig = Path(file.filename or "sound.wav").name
    ext = Path(orig).suffix.lower()
    if ext not in _ALLOWED_EXTS:
        raise HTTPException(status_code=400, detail="Chỉ hỗ trợ file âm thanh .wav, .mp3, .ogg, .flac, .m4a.")

    slug = _slugify(name or Path(orig).stem)
    if not slug or slug in BUILTIN_SFX:
        slug = f"custom_{slug or 'sfx'}"
    if not _ID_RE.fullmatch(slug):
        raise HTTPException(status_code=400, detail="Tên mã SFX không hợp lệ.")

    data = await file.read(MAX_SFX_BYTES + 1)
    if not data:
        raise HTTPException(status_code=400, detail="File SFX rỗng.")
    if len(data) > MAX_SFX_BYTES:
        raise HTTPException(status_code=413, detail="File SFX vượt quá 20 MB.")

    d = sfx_dir()
    target = d / f"{slug}.wav"

    def _save_and_transcode() -> None:
        d.mkdir(parents=True, exist_ok=True)
        tmp_in = Path(tempfile.NamedTemporaryFile(delete=False, suffix=ext).name)
        try:
            tmp_in.write_bytes(data)
            ffmpeg_exe, _ = video_dubbing.resolve_ffmpeg()
            if ffmpeg_exe:
                creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
                proc = subprocess.run(
                    [
                        ffmpeg_exe, "-y", "-hide_banner", "-loglevel", "error",
                        "-i", str(tmp_in), "-vn", "-ac", "1", "-ar", str(BUILTIN_SR), "-c:a", "pcm_s16le", str(target),
                    ],
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, shell=False, timeout=60, creationflags=creationflags,
                )
                if proc.returncode != 0 or not target.is_file():
                    raise HTTPException(status_code=400, detail="Không giải mã được file SFX này.")
            else:
                audio, sr = sf.read(str(tmp_in), dtype="float32", always_2d=True)
                sf.write(str(target), audio.mean(axis=1), sr, format="WAV", subtype="PCM_16")
        finally:
            tmp_in.unlink(missing_ok=True)

    await asyncio.to_thread(_save_and_transcode)

    return {
        "sfx": {
            "id": slug,
            "label": (name or slug).strip(),
            "tag": f"[sfx:{slug}]",
            "category": "custom",
            "builtin": False,
            "preview_url": f"/api/dt/sfx/{slug}/preview",
        }
    }


@router.get("/api/sfx/{sfx_id}/preview", include_in_schema=False)
def api_preview_sfx(sfx_id: str):
    wav = load_sfx_audio(sfx_id, BUILTIN_SR)
    if wav is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy âm thanh SFX.")
    buf = io.BytesIO()
    sf.write(buf, wav, BUILTIN_SR, format="WAV", subtype="PCM_16")
    return Response(content=buf.getvalue(), media_type="audio/wav", headers={"Cache-Control": "no-store"})


@router.delete("/api/sfx/{sfx_id}", include_in_schema=False)
def api_delete_sfx(sfx_id: str):
    key = (sfx_id or "").strip().lower()
    if key in BUILTIN_SFX:
        raise HTTPException(status_code=400, detail="Không thể xoá SFX dựng sẵn.")
    if not _ID_RE.fullmatch(key):
        raise HTTPException(status_code=404, detail="Không tìm thấy SFX.")
    p = sfx_dir() / f"{key}.wav"
    if not p.is_file():
        raise HTTPException(status_code=404, detail="Không tìm thấy SFX.")
    p.unlink(missing_ok=True)
    return {"status": "ok"}
