"""Công cụ khử nhiễu âm thanh độc lập dùng ONNX Denoiser 44.1 kHz của VieNeu-TTS.

Chạy hoàn toàn trên CPU (onnxruntime + numpy + soxr), không cần PyTorch hay GPU.
Hỗ trợ file dài bằng cách chia đoạn 25 giây có crossfade 0.25 giây.
"""
from __future__ import annotations

import asyncio
import io
import os
import tempfile
import threading
from pathlib import Path
from typing import Optional

import numpy as np
import soundfile as sf
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from dt_core import ai_label, model_catalog
from dt_core.paths import require_local_request
require_this_machine = require_local_request()

MAX_UPLOAD_BYTES = 100 * 1024 * 1024  # 100 MB
TARGET_SR = 44_100
_CHUNK_SECONDS = 25.0
_OVERLAP_SECONDS = 0.25

_lock = threading.Lock()
_denoiser = None


def find_local_denoiser_model() -> Optional[Path]:
    """Return cached ONNX denoiser model path if present offline, else None."""
    from dt_core.paths import find_cached_file

    for repo, filename in (
        (model_catalog.V3_REPO, "onnx_update/denoiser_core.onnx"),
        (model_catalog.V3_REPO, "denoiser_core.onnx"),
        (model_catalog.NANO_REPO, "denoiser.onnx"),
    ):
        found = find_cached_file(repo, filename)
        if found is not None:
            return found
    return None


def denoiser_status() -> dict:
    """Return availability status of the standalone ONNX 44.1 kHz denoiser."""
    try:
        import onnxruntime  # noqa: F401
        has_ort = True
    except Exception:
        has_ort = False
    model_path = find_local_denoiser_model()
    return {
        "available": has_ort,
        "onnxruntime_installed": has_ort,
        "model_cached": model_path is not None,
        "model_path": str(model_path) if model_path is not None else None,
        "loaded": _denoiser is not None,
        "sample_rate": TARGET_SR,
    }


def _get_denoiser():
    """Nạp và cache ONNX denoiser (ưu tiên tái dùng file đã có trong HF cache)."""
    global _denoiser
    with _lock:
        if _denoiser is not None:
            return _denoiser
        from huggingface_hub import hf_hub_download
        from dt_core.vieneu._v3_turbo_engine.onnx_denoiser import OnnxDenoiser

        local = find_local_denoiser_model()
        path = str(local) if local is not None else None
        if path is None:
            path = hf_hub_download(model_catalog.V3_REPO, "onnx_update/denoiser_core.onnx")
        _denoiser = OnnxDenoiser(path)
        return _denoiser


def _read_audio_mono(src_path: Path) -> tuple[np.ndarray, int]:
    """Đọc audio (WAV, FLAC, OGG, MP3, M4A...) thành mono float32."""
    try:
        with sf.SoundFile(str(src_path)) as f:
            data = f.read(dtype="float32", always_2d=True)
            return data.mean(axis=1), int(f.samplerate)
    except Exception:
        pass
    try:
        import librosa
        wav, sr = librosa.load(str(src_path), sr=None, mono=True)
        return np.asarray(wav, dtype=np.float32), int(sr)
    except Exception as e:
        raise ValueError(
            "Không đọc được file âm thanh. Hãy dùng file WAV, MP3, FLAC hoặc OGG."
        ) from e


def _denoise_long(denoiser, wav: np.ndarray, sr: int) -> np.ndarray:
    """Khử nhiễu toàn bộ clip; nếu dài hơn 25 giây thì chia đoạn có crossfade."""
    from dt_core.vieneu._v3_turbo_engine.onnx_denoiser import WAV_RATE, _resample

    wav_44k = _resample(wav, sr, WAV_RATE)
    chunk_len = int(round(_CHUNK_SECONDS * WAV_RATE))
    overlap = int(round(_OVERLAP_SECONDS * WAV_RATE))
    if len(wav_44k) <= chunk_len + overlap:
        return np.asarray(denoiser.denoise(wav_44k, WAV_RATE), dtype=np.float32)

    step = chunk_len - overlap
    out = np.zeros(len(wav_44k), dtype=np.float32)
    weight = np.zeros(len(wav_44k), dtype=np.float32)
    pos = 0
    while pos < len(wav_44k):
        end = min(len(wav_44k), pos + chunk_len)
        seg = wav_44k[pos:end]
        clean = np.asarray(denoiser.denoise(seg, WAV_RATE), dtype=np.float32)
        n = min(len(clean), end - pos)
        clean = clean[:n]
        win = np.ones(n, dtype=np.float32)
        if pos > 0 and overlap > 0 and n > overlap:
            win[:overlap] = np.linspace(0.0, 1.0, overlap, dtype=np.float32)
        if end < len(wav_44k) and overlap > 0 and n > overlap:
            win[-overlap:] = np.linspace(1.0, 0.0, overlap, dtype=np.float32)
        out[pos : pos + n] += clean * win
        weight[pos : pos + n] += win
        if end >= len(wav_44k):
            break
        pos += step
    return (out / np.maximum(weight, 1e-6)).astype(np.float32)


def denoise_audio_file(src_path: Path, dst_path: Path) -> tuple[int, float]:
    """Khử nhiễu file âm thanh và ghi kết quả WAV 44.1 kHz 16-bit."""
    wav, sr = _read_audio_mono(src_path)
    if len(wav) == 0:
        raise ValueError("File âm thanh không có dữ liệu.")
    denoiser = _get_denoiser()
    clean = _denoise_long(denoiser, wav, sr)
    peak = float(np.max(np.abs(clean))) if len(clean) else 0.0
    if peak > 0.99:
        clean = clean * (0.99 / peak)
    with sf.SoundFile(str(dst_path), mode="w", samplerate=TARGET_SR, channels=1, format="WAV", subtype="PCM_16") as out:
        ai_label.label(out)
        out.write(clean)
    return TARGET_SR, len(clean) / float(TARGET_SR)


def _unlink_quietly(*paths: Optional[Path]) -> None:
    for p in paths:
        if p is not None:
            try:
                p.unlink(missing_ok=True)
            except OSError:
                pass


router = APIRouter(dependencies=[Depends(require_this_machine)])


@router.post("/api/audio/denoise", include_in_schema=False)
async def denoise_audio_endpoint(file: UploadFile = File(...)):
    """Lọc tạp âm nền cho file âm thanh bất kỳ (44.1 kHz ONNX, không cần GPU)."""
    raw = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(raw) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="File âm thanh vượt quá giới hạn 100 MB.")
    if not raw:
        raise HTTPException(status_code=400, detail="File âm thanh rỗng.")

    suffix = Path(file.filename or "audio.wav").suffix.lower() or ".wav"
    if len(suffix) > 10 or not suffix.startswith("."):
        suffix = ".wav"

    def _run_denoise() -> tuple[int, float]:
        src_tmp = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
        dst_tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".wav")
        src_path_local, dst_path_local = Path(src_tmp.name), Path(dst_tmp.name)
        src_tmp.write(raw)
        src_tmp.close()
        dst_tmp.close()
        return src_path_local, dst_path_local

    src_path, dst_path = await asyncio.to_thread(_run_denoise)

    try:
        sr, duration = await asyncio.to_thread(denoise_audio_file, src_path, dst_path)
    except ValueError as e:
        _unlink_quietly(src_path, dst_path)
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:
        _unlink_quietly(src_path, dst_path)
        raise HTTPException(status_code=500, detail=f"Lỗi khử nhiễu âm thanh: {e}") from e
    finally:
        _unlink_quietly(src_path)

    stem = Path(file.filename or "audio").stem or "audio"
    safe_stem = "".join(c for c in stem if c.isalnum() or c in ("-", "_", " ")).strip()[:60] or "audio"
    return FileResponse(
        str(dst_path),
        media_type="audio/wav",
        filename=f"{safe_stem}_clean.wav",
        headers={
            "X-Sample-Rate": str(sr),
            "X-Duration-Seconds": f"{duration:.2f}",
        },
        background=BackgroundTask(_unlink_quietly, dst_path),
    )
