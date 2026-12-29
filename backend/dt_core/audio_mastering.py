"""Audio Mastering & Xuất định dạng chuyên sâu (FFmpeg nhúng sẵn, torch-free).

Hỗ trợ presets (``raw``, ``broadcast``, ``podcast``, ``clear_voice``) và xuất
WAV 16/24/32-bit float, MP3 192/320 kbps, FLAC, OGG.
"""
from __future__ import annotations

import os
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from dt_core import sound_effects, paths as video_dubbing
from dt_core.paths import require_local_request
require_this_machine = require_local_request()

AMBIENCE_PRESETS: dict[str, dict[str, str]] = {
    "none": {"id": "none", "name": "Không âm thanh nền"},
    "rain": {"id": "rain", "name": "Mưa nhẹ thư giãn"},
    "brown_noise": {"id": "brown_noise", "name": "Nền trầm êm dịu"},
    "ocean": {"id": "ocean", "name": "Sóng biển nhẹ"},
}

MAX_AUDIO_BYTES = 300 * 1024 * 1024
_SAFE_STEM_RE = re.compile(r'[\\/:*?"<>|\x00-\x1f]+')

MASTERING_PRESETS: dict[str, dict[str, str]] = {
    "raw": {
        "id": "raw",
        "name": "Nguyên bản (Raw)",
        "description": "Không lọc hiệu ứng, chỉ chuyển đổi định dạng / bit-depth.",
        "filter": "",
    },
    "broadcast": {
        "id": "broadcast",
        "name": "Phát thanh (-16 LUFS)",
        "description": "Chuẩn hoá âm lượng đều theo chuẩn Broadcast/YouTube -16 LUFS.",
        "filter": "loudnorm=I=-16:TP=-1.5:LRA=11",
    },
    "podcast": {
        "id": "podcast",
        "name": "Podcast ấm & chắc",
        "description": "Cắt ù nền dưới 80 Hz, nén nhẹ giữ giọng đều và chuẩn -16 LUFS.",
        "filter": "highpass=f=80,acompressor=threshold=0.1:ratio=3:attack=10:release=120,loudnorm=I=-16:TP=-1.5:LRA=9",
    },
    "clear_voice": {
        "id": "clear_voice",
        "name": "Giọng rõ nét (Clear Voice)",
        "description": "Lọc ù 90 Hz, tăng nhẹ độ sáng 3.2 kHz và chuẩn hoá -14 LUFS.",
        "filter": "highpass=f=90,equalizer=f=3200:t=q:w=1.2:g=2.5,loudnorm=I=-14:TP=-1.5:LRA=10",
    },
}

OUTPUT_FORMATS: dict[str, dict[str, Any]] = {
    "wav_16": {"id": "wav_16", "label": "WAV 16-bit PCM", "ext": ".wav", "mime": "audio/wav", "args": ["-c:a", "pcm_s16le"]},
    "wav_24": {"id": "wav_24", "label": "WAV 24-bit Studio", "ext": ".wav", "mime": "audio/wav", "args": ["-c:a", "pcm_s24le"]},
    "wav_32f": {"id": "wav_32f", "label": "WAV 32-bit Float", "ext": ".wav", "mime": "audio/wav", "args": ["-c:a", "pcm_f32le"]},
    "mp3_192": {"id": "mp3_192", "label": "MP3 192 kbps", "ext": ".mp3", "mime": "audio/mpeg", "args": ["-c:a", "libmp3lame", "-b:a", "192k"]},
    "mp3_320": {"id": "mp3_320", "label": "MP3 320 kbps", "ext": ".mp3", "mime": "audio/mpeg", "args": ["-c:a", "libmp3lame", "-b:a", "320k"]},
    "flac": {"id": "flac", "label": "FLAC Lossless", "ext": ".flac", "mime": "audio/flac", "args": ["-c:a", "flac"]},
    "ogg": {"id": "ogg", "label": "OGG Vorbis", "ext": ".ogg", "mime": "audio/ogg", "args": ["-c:a", "libvorbis", "-q:a", "6"]},
}


def master_audio_file(
    src: Path,
    dst: Path,
    *,
    preset: str = "raw",
    fmt: str = "wav_16",
    ambience: str = "none",
    bgm_path: Optional[Path] = None,
    bgm_volume: float = 0.15,
) -> Path:
    """Áp dụng bộ lọc mastering, trộn nhạc nền/ambience (tuỳ chọn) và chuyển định dạng."""
    if preset not in MASTERING_PRESETS:
        raise HTTPException(status_code=400, detail=f"Preset mastering không hợp lệ: {preset}")
    if fmt not in OUTPUT_FORMATS:
        raise HTTPException(status_code=400, detail=f"Định dạng xuất không hợp lệ: {fmt}")
    if ambience not in AMBIENCE_PRESETS:
        raise HTTPException(status_code=400, detail=f"Âm thanh nền không hợp lệ: {ambience}")

    ffmpeg_exe, _ = video_dubbing.resolve_ffmpeg()
    if not ffmpeg_exe:
        raise HTTPException(status_code=503, detail="Không tìm thấy FFmpeg để xử lý mastering.")

    af = MASTERING_PRESETS[preset]["filter"]
    codec_args = list(OUTPUT_FORMATS[fmt]["args"])
    bg_vol = max(0.02, min(0.5, float(bgm_volume)))
    tmp_amb: Optional[Path] = None

    try:
        bg_src = bgm_path
        if bg_src is None and ambience != "none":
            import soundfile as sf

            dur = 10.0
            try:
                dur = max(2.0, float(sf.info(str(src)).duration) + 1.0)
            except Exception:
                pass
            tmp_amb = Path(tempfile.NamedTemporaryFile(delete=False, suffix=".wav").name)
            sound_effects.generate_ambience_wav(ambience, dur, tmp_amb)
            bg_src = tmp_amb

        if bg_src is not None:
            v_chain = f"[0:a]{af},aresample=48000[v]" if af else "[0:a]aresample=48000[v]"
            b_chain = f"[1:a]aresample=48000,volume={bg_vol:.3f}[b]"
            fc = f"{v_chain};{b_chain};[v][b]amix=inputs=2:duration=first:dropout_transition=2:normalize=0[out]"
            cmd = [
                ffmpeg_exe, "-y", "-hide_banner", "-loglevel", "error",
                "-i", str(src), "-stream_loop", "-1", "-i", str(bg_src),
                "-vn", "-filter_complex", fc, "-map", "[out]", "-ar", "48000",
            ] + codec_args + [str(dst)]
        else:
            cmd = [ffmpeg_exe, "-y", "-hide_banner", "-loglevel", "error", "-i", str(src), "-vn"]
            if af:
                cmd += ["-af", af, "-ar", "48000"]
            cmd += codec_args + [str(dst)]

        creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        proc = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            shell=False,
            timeout=300,
            creationflags=creationflags,
        )
        if proc.returncode != 0 or not dst.is_file():
            detail = (proc.stderr or "").strip() or f"FFmpeg lỗi mã {proc.returncode}"
            raise HTTPException(status_code=500, detail=f"Lỗi xử lý mastering: {detail[:240]}")
        return dst
    finally:
        if tmp_amb is not None:
            tmp_amb.unlink(missing_ok=True)


router = APIRouter(dependencies=[Depends(require_this_machine)])


@router.get("/api/audio/master/presets", include_in_schema=False)
def api_master_presets():
    return {
        "presets": [
            {"id": p["id"], "name": p["name"], "description": p["description"]}
            for p in MASTERING_PRESETS.values()
        ],
        "formats": [
            {"id": f["id"], "label": f["label"], "ext": f["ext"]}
            for f in OUTPUT_FORMATS.values()
        ],
        "ambiences": list(AMBIENCE_PRESETS.values()),
    }


@router.post("/api/audio/master", include_in_schema=False)
async def api_master_audio(
    preset: str = Form("broadcast"),
    format: str = Form("wav_24"),
    ambience: str = Form("none"),
    bgm_volume: float = Form(0.15),
    history_id: Optional[str] = Form(None),
    file: Optional[UploadFile] = File(None),
    bgm_file: Optional[UploadFile] = File(None),
):
    if format not in OUTPUT_FORMATS:
        raise HTTPException(status_code=400, detail=f"Định dạng xuất không hợp lệ: {format}")
    if preset not in MASTERING_PRESETS:
        raise HTTPException(status_code=400, detail=f"Preset mastering không hợp lệ: {preset}")
    if ambience not in AMBIENCE_PRESETS:
        raise HTTPException(status_code=400, detail=f"Âm thanh nền không hợp lệ: {ambience}")

    fmt_spec = OUTPUT_FORMATS[format]
    tmp_in: Optional[Path] = None
    tmp_bgm: Optional[Path] = None
    tmp_out: Optional[Path] = None

    try:
        if history_id and history_id.strip():
            raise HTTPException(status_code=400, detail="Vui lòng tải lên file âm thanh trực tiếp.")
        elif file is not None:
            orig_name = Path(file.filename or "audio.wav").name
            ext = Path(orig_name).suffix.lower() or ".wav"
            with tempfile.NamedTemporaryFile(delete=False, suffix=ext) as f:
                tmp_in = Path(f.name)
                total = 0
                while True:
                    chunk = await file.read(1024 * 1024)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > MAX_AUDIO_BYTES:
                        raise HTTPException(status_code=413, detail="File âm thanh vượt quá 300 MB.")
                    f.write(chunk)
            if total == 0:
                raise HTTPException(status_code=400, detail="File âm thanh rỗng.")
            src_path = tmp_in
            stem = _SAFE_STEM_RE.sub("", Path(orig_name).stem)[:80] or "audio"
        else:
            raise HTTPException(status_code=400, detail="Cần cung cấp file âm thanh hoặc history_id.")

        if bgm_file is not None:
            bgm_ext = Path(bgm_file.filename or "bgm.mp3").suffix.lower() or ".mp3"
            bgm_bytes = await bgm_file.read(MAX_AUDIO_BYTES + 1)
            if bgm_bytes:
                if len(bgm_bytes) > MAX_AUDIO_BYTES:
                    raise HTTPException(status_code=413, detail="File nhạc nền vượt quá 300 MB.")
                tmp_bgm = Path(tempfile.NamedTemporaryFile(delete=False, suffix=bgm_ext).name)
                tmp_bgm.write_bytes(bgm_bytes)

        tmp_out = Path(tempfile.NamedTemporaryFile(delete=False, suffix=fmt_spec["ext"]).name)
        master_audio_file(
            src_path,
            tmp_out,
            preset=preset,
            fmt=format,
            ambience=ambience,
            bgm_path=tmp_bgm,
            bgm_volume=bgm_volume,
        )
        if tmp_in is not None:
            tmp_in.unlink(missing_ok=True)
            tmp_in = None
        if tmp_bgm is not None:
            tmp_bgm.unlink(missing_ok=True)
            tmp_bgm = None

        filename = f"{stem}_{preset}{fmt_spec['ext']}"
        return FileResponse(
            str(tmp_out),
            media_type=fmt_spec["mime"],
            filename=filename,
            background=BackgroundTask(lambda p=tmp_out: p.unlink(missing_ok=True)),
        )
    except Exception:
        if tmp_in is not None:
            tmp_in.unlink(missing_ok=True)
        if tmp_bgm is not None:
            tmp_bgm.unlink(missing_ok=True)
        if tmp_out is not None:
            tmp_out.unlink(missing_ok=True)
        raise
