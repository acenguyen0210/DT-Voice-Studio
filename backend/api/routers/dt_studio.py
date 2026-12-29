"""DT Voice Studio dedicated REST router (``/api/dt/*``).

Exposes DT Voice Studio's Vietnamese engines, preset voices, synthesis options,
10 Voice Styles + 10 procedural/custom SFX, Vietnamese pronunciation & sea-g2p
IPA dictionaries (incl. XLSX/CSV), SSRF-guarded URL extraction, standalone ONNX
44.1 kHz denoiser, AI Lecture Video MP4 studio, VieNeu LoRA fine-tuning studio,
opt-in VieNeu Cloud v4 API, and Custom/LoRA model registry.
"""
from __future__ import annotations

import csv
import io
import logging
from pathlib import Path
from typing import Any, Literal, Optional

import soundfile as sf
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

from api.dependencies import require_admin
from dt_core import (
    audio_denoiser,
    custom_models,
    dictionary_xlsx,
    lecture,
    lora_trainer,
    pronunciation_settings,
    sound_effects,
    synthesis_options,
    vieneu_cloud,
)
from dt_core.vieneu_utils.pronunciation import DEFAULT_ENTRIES, MAX_ENTRIES

logger = logging.getLogger("omnivoice.api.dt_studio")

router = APIRouter(
    prefix="/api/dt",
    tags=["DT Voice Studio"],
    dependencies=[Depends(require_admin)],
)


# ── Engines & Voices ───────────────────────────────────────────────────────


class ActiveEngineReq(BaseModel):
    engine_id: str = Field(..., min_length=1, max_length=64)


@router.get("/engines")
def dt_list_engines():
    from engines.dt_vieneu import DT_ENGINE_IDS, list_engine_voices
    from services import tts_backend

    active = tts_backend.active_backend_id()
    rows: list[dict[str, Any]] = []
    for eid in DT_ENGINE_IDS:
        try:
            cls = tts_backend.get_backend_class(eid)
            ok, msg = cls.is_available()
            sr = getattr(cls, "_DEFAULT_SAMPLE_RATE", 48_000)
            voice_info = list_engine_voices(eid)
            loaded = (
                (tts_backend._active_instance_id == eid and tts_backend._active_instance is not None
                 and getattr(tts_backend._active_instance, "is_loaded", lambda: False)())
                or (
                    cls in tts_backend._ENGINE_INSTANCES
                    and getattr(tts_backend._ENGINE_INSTANCES[cls], "is_loaded", lambda: False)()
                )
            )
            rows.append(
                {
                    "id": eid,
                    "name": cls.display_name,
                    "available": bool(ok),
                    "reason": None if ok else msg,
                    "sample_rate": int(sr),
                    "voices_count": len(voice_info.get("voices", [])),
                    "loaded": bool(loaded),
                }
            )
        except Exception as exc:
            rows.append(
                {
                    "id": eid,
                    "name": eid,
                    "available": False,
                    "reason": str(exc),
                    "sample_rate": 48_000,
                    "voices_count": 0,
                    "loaded": False,
                }
            )
    return {"engines": rows, "active_engine": active}


@router.put("/engines/active")
def dt_set_active_engine(req: ActiveEngineReq):
    from core import prefs
    from services import tts_backend

    eid = req.engine_id.strip()
    if eid not in tts_backend._REGISTRY:
        raise HTTPException(status_code=400, detail=f"Unknown TTS engine: {eid}")
    prev = tts_backend.active_backend_id()
    prefs.set_("tts_backend", eid)
    if prev != eid:
        try:
            tts_backend.reset_active_backend()
        except Exception:
            pass
        # Release any other resident engine instances from memory/VRAM.
        with tts_backend._ENGINE_CACHE_LOCK:
            stale_classes = [
                cls for cls in list(tts_backend._ENGINE_INSTANCES)
                if getattr(cls, "id", None) != eid
            ]
            stale_instances = [tts_backend._ENGINE_INSTANCES.pop(cls, None) for cls in stale_classes]
        for inst in stale_instances:
            if inst is not None and hasattr(inst, "unload"):
                try:
                    inst.unload()
                except Exception:
                    pass
    return {"active_engine": tts_backend.active_backend_id()}


@router.get("/voices")
def dt_list_voices(engine: str = Query("vieneu-v3-turbo")):
    from engines.dt_vieneu import list_engine_voices

    return list_engine_voices(engine)


# ── DT Synthesis Options ───────────────────────────────────────────────────


class DtOptionsPatch(BaseModel):
    math_mode: Optional[bool] = None
    content_guard: Optional[bool] = None
    denoise_output: Optional[bool] = None
    active_voice_id: Optional[str] = Field(default=None, max_length=120)
    nano_steps: Optional[int] = Field(default=None, ge=2, le=50)
    nano_cfg: Optional[float] = Field(default=None, ge=0.5, le=10.0)
    nano_sway: Optional[float] = Field(default=None, ge=-2.0, le=2.0)


@router.get("/options")
def dt_get_options():
    return synthesis_options.get_options()


@router.put("/options")
def dt_put_options(body: DtOptionsPatch):
    return synthesis_options.update_options(body.model_dump(exclude_none=True))


# ── 10 Voice Styles & Sound Effects (SFX) ──────────────────────────────────


@router.get("/sfx")
def dt_list_sfx():
    return sound_effects.api_list_sfx()


@router.get("/sfx/{sfx_id}/preview")
def dt_preview_sfx(sfx_id: str):
    wav = sound_effects.load_sfx_audio(sfx_id, target_sr=sound_effects.BUILTIN_SR)
    if wav is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy âm thanh SFX.")
    buf = io.BytesIO()
    sf.write(buf, wav, sound_effects.BUILTIN_SR, format="WAV", subtype="PCM_16")
    return Response(
        content=buf.getvalue(),
        media_type="audio/wav",
        headers={"Cache-Control": "no-store"},
    )


@router.post("/sfx/upload")
async def dt_upload_sfx(file: UploadFile = File(...), name: str = Form("")):
    res = await sound_effects.api_upload_sfx(file=file, name=name)
    if isinstance(res, dict) and "id" in res:
        res.setdefault("preview_url", f"/api/dt/sfx/{res['id']}/preview")
        if isinstance(res.get("preview_url"), str):
            res["preview_url"] = res["preview_url"].replace("/api/sfx/", "/api/dt/sfx/")
    return res


@router.delete("/sfx/{sfx_id}")
def dt_delete_sfx(sfx_id: str):
    return sound_effects.api_delete_sfx(sfx_id)


# ── Vietnamese Pronunciation Dictionary & sea-g2p IPA ──────────────────────


class PronunciationEntryIn(BaseModel):
    word: str = Field(..., min_length=1, max_length=200)
    reading: str = Field(..., min_length=1, max_length=500)
    match_case: bool = True


class PronunciationPostReq(BaseModel):
    word: Optional[str] = Field(default=None, max_length=200)
    reading: Optional[str] = Field(default=None, max_length=500)
    match_case: bool = True
    entries: Optional[list[PronunciationEntryIn]] = Field(default=None, max_length=MAX_ENTRIES)


class PronunciationTestReq(BaseModel):
    text: str = Field(..., max_length=5000)
    math_mode: bool = False


@router.get("/pronunciation")
def dt_get_pronunciation():
    return {
        "entries": pronunciation_settings._as_json(pronunciation_settings.current_dict()),
        "defaults": DEFAULT_ENTRIES,
        "path": str(pronunciation_settings.dict_path()),
    }


@router.post("/pronunciation")
def dt_save_pronunciation(req: PronunciationPostReq):
    try:
        if req.entries is not None:
            saved = pronunciation_settings.save_entries([e.model_dump() for e in req.entries])
        elif req.word is not None and req.reading is not None:
            word = req.word.strip()
            reading = req.reading.strip()
            if not word or not reading:
                raise HTTPException(status_code=400, detail="Từ và cách đọc không được để trống.")
            existing = pronunciation_settings._as_json(pronunciation_settings.current_dict())
            updated: list[dict[str, Any]] = []
            replaced = False
            for item in existing:
                if item["word"].lower() == word.lower():
                    updated.append({"word": word, "reading": reading, "match_case": req.match_case})
                    replaced = True
                else:
                    updated.append(item)
            if not replaced:
                updated.append({"word": word, "reading": reading, "match_case": req.match_case})
            saved = pronunciation_settings.save_entries(updated)
        else:
            raise HTTPException(status_code=400, detail="Cần cung cấp 'word' + 'reading' hoặc danh sách 'entries'.")
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "entries": pronunciation_settings._as_json(saved),
        "defaults": DEFAULT_ENTRIES,
        "path": str(pronunciation_settings.dict_path()),
    }


@router.delete("/pronunciation/{word:path}")
def dt_delete_pronunciation(word: str):
    target = (word or "").strip()
    if not target:
        raise HTTPException(status_code=400, detail="Thiếu từ cần xoá.")
    existing = pronunciation_settings._as_json(pronunciation_settings.current_dict())
    remaining = [e for e in existing if e["word"] != target]
    if len(remaining) == len(existing):
        remaining = [e for e in existing if e["word"].lower() != target.lower()]
    if len(remaining) == len(existing):
        raise HTTPException(status_code=404, detail=f"Không tìm thấy từ '{target}'.")
    saved = pronunciation_settings.save_entries(remaining)
    return {
        "entries": pronunciation_settings._as_json(saved),
        "deleted": target,
    }


@router.post("/pronunciation/test")
def dt_test_pronunciation(req: PronunciationTestReq):
    text = req.text or ""
    math_output = text
    if req.math_mode:
        try:
            from dt_core.vieneu_utils.phonemize_text import preprocess_math

            math_output = preprocess_math(text, math_mode=True)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Lỗi công thức toán LaTeX: {exc}") from exc
    output = pronunciation_settings.apply(math_output)
    return {
        "input": text,
        "output": output,
        "result": output,
        "math_applied": bool(req.math_mode),
        "math_output": math_output,
        "changed": output != text,
    }


@router.get("/pronunciation/export")
def dt_export_pronunciation(format: Literal["xlsx", "csv"] = Query("xlsx")):
    entries = pronunciation_settings._as_json(pronunciation_settings.current_dict())
    rows = [(e["word"], e["reading"], bool(e.get("match_case", True))) for e in entries]
    if format == "csv":
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["word", "reading", "match_case"])
        for w, r, mc in rows:
            writer.writerow([w, r, "true" if mc else "false"])
        return Response(
            content=("\ufeff" + buf.getvalue()).encode("utf-8"),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="dt-pronunciation.csv"'},
        )
    data = dictionary_xlsx.write_xlsx(entries)
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="dt-pronunciation.xlsx"'},
    )


@router.post("/pronunciation/import")
async def dt_import_pronunciation(file: UploadFile = File(...), merge: bool = Form(True)):
    raw = await file.read(dictionary_xlsx.MAX_FILE_BYTES + 1)
    if not raw:
        raise HTTPException(status_code=400, detail="File từ điển rỗng.")
    if len(raw) > dictionary_xlsx.MAX_FILE_BYTES:
        raise HTTPException(status_code=413, detail="File từ điển vượt quá giới hạn dung lượng.")

    fname = (file.filename or "").lower()
    parsed_rows: list[dict[str, Any]] = []
    if fname.endswith(".xlsx") or raw[:2] == b"PK":
        try:
            for row in dictionary_xlsx.read_xlsx(raw):
                if len(row) >= 2 and str(row[0]).strip() and str(row[1]).strip():
                    w = str(row[0]).strip()
                    r = str(row[1]).strip()
                    if w.lower() in ("word", "từ", "tu") and r.lower() in ("reading", "cách đọc", "cach doc"):
                        continue
                    mc_raw = str(row[2]).strip().lower() if len(row) >= 3 else "true"
                    mc = mc_raw not in ("0", "false", "no", "không", "khong")
                    parsed_rows.append({"word": w, "reading": r, "match_case": mc})
        except dictionary_xlsx.XlsxError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    else:
        text = raw.decode("utf-8-sig", errors="replace")
        reader = csv.reader(io.StringIO(text))
        for idx, row in enumerate(reader):
            if len(row) < 2:
                continue
            w = row[0].strip()
            r = row[1].strip()
            if not w or not r:
                continue
            if idx == 0 and w.lower() in ("word", "từ", "tu") and r.lower() in ("reading", "cách đọc", "cach doc"):
                continue
            mc_raw = row[2].strip().lower() if len(row) >= 3 else "true"
            mc = mc_raw not in ("0", "false", "no", "không", "khong")
            parsed_rows.append({"word": w, "reading": r, "match_case": mc})

    if not parsed_rows:
        raise HTTPException(status_code=400, detail="Không tìm thấy mục phát âm hợp lệ trong file.")

    try:
        if merge:
            by_key: dict[str, dict[str, Any]] = {}
            order: list[str] = []
            for item in pronunciation_settings._as_json(pronunciation_settings.current_dict()):
                k = item["word"].lower()
                by_key[k] = item
                order.append(k)
            for item in parsed_rows:
                k = item["word"].lower()
                if k not in by_key:
                    order.append(k)
                by_key[k] = item
            saved = pronunciation_settings.save_entries([by_key[k] for k in order])
        else:
            saved = pronunciation_settings.save_entries(parsed_rows)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return {
        "imported": len(parsed_rows),
        "entries": pronunciation_settings._as_json(saved),
        "rows": parsed_rows,
    }


class IpaEntryIn(BaseModel):
    word: str = Field(..., min_length=1, max_length=64)
    phoneme: str = Field(..., min_length=1, max_length=200)


class IpaPostReq(BaseModel):
    word: Optional[str] = Field(default=None, max_length=64)
    phoneme: Optional[str] = Field(default=None, max_length=200)
    entries: Optional[list[IpaEntryIn]] = Field(default=None, max_length=MAX_ENTRIES)


@router.get("/ipa")
def dt_get_ipa():
    items = [{"word": w, "phoneme": p} for w, p in pronunciation_settings.current_phoneme_dict().items()]
    return {"entries": items, "path": str(pronunciation_settings.phoneme_dict_path())}


@router.post("/ipa")
def dt_save_ipa(req: IpaPostReq):
    try:
        if req.entries is not None:
            saved = pronunciation_settings.save_phoneme_entries([e.model_dump() for e in req.entries])
        elif req.word is not None and req.phoneme is not None:
            word = req.word.strip()
            phoneme = " ".join(req.phoneme.split())
            if not word or not phoneme:
                raise HTTPException(status_code=400, detail="Từ và phiên âm IPA không được để trống.")
            cur = [{"word": w, "phoneme": p} for w, p in pronunciation_settings.current_phoneme_dict().items()]
            updated: list[dict[str, str]] = []
            replaced = False
            for item in cur:
                if item["word"].lower() == word.lower():
                    updated.append({"word": word, "phoneme": phoneme})
                    replaced = True
                else:
                    updated.append(item)
            if not replaced:
                updated.append({"word": word, "phoneme": phoneme})
            saved = pronunciation_settings.save_phoneme_entries(updated)
        else:
            raise HTTPException(status_code=400, detail="Cần cung cấp 'word' + 'phoneme' hoặc danh sách 'entries'.")
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"entries": saved, "path": str(pronunciation_settings.phoneme_dict_path())}


@router.delete("/ipa/{word:path}")
def dt_delete_ipa(word: str):
    target = (word or "").strip()
    cur = [{"word": w, "phoneme": p} for w, p in pronunciation_settings.current_phoneme_dict().items()]
    remaining = [e for e in cur if e["word"] != target]
    if len(remaining) == len(cur):
        remaining = [e for e in cur if e["word"].lower() != target.lower()]
    if len(remaining) == len(cur):
        raise HTTPException(status_code=404, detail=f"Không tìm thấy mục IPA '{target}'.")
    saved = pronunciation_settings.save_phoneme_entries(remaining)
    return {"entries": saved, "deleted": target}


# ── SSRF-guarded URL Article Extraction ────────────────────────────────────


class UrlExtractReq(BaseModel):
    url: str = Field(..., min_length=1, max_length=2048)
    max_chars: int = Field(default=50_000, ge=50, le=200_000)


@router.post("/url/extract")
def dt_extract_url(req: UrlExtractReq):
    from dt_core.vieneu_utils.url_extract import extract_text_from_url

    result = extract_text_from_url(req.url, max_chars=req.max_chars)
    if result.get("error"):
        raise HTTPException(status_code=400, detail=result["error"])
    text = str(result.get("text") or "")
    return {
        "title": result.get("title") or "",
        "text": text,
        "chars": int(result.get("char_count") or len(text)),
        "truncated": bool(result.get("truncated", False)),
    }


# ── Standalone ONNX 44.1 kHz Denoiser ──────────────────────────────────────


@router.get("/denoise/status")
def dt_denoise_status():
    return audio_denoiser.denoiser_status()


@router.post("/denoise")
async def dt_denoise_audio(file: UploadFile = File(...)):
    return await audio_denoiser.denoise_audio_endpoint(file=file)


# ── AI Lecture Video MP4 Studio ────────────────────────────────────────────


@router.get("/lecture/ai-settings")
def dt_lecture_get_ai_settings():
    return lecture.api_get_ai_settings()


@router.put("/lecture/ai-settings")
def dt_lecture_put_ai_settings(req: lecture.AiSettingsReq):
    return lecture.api_save_ai_settings(req)


@router.post("/lecture/ai-plan")
def dt_lecture_ai_plan(req: lecture.AiPlanReq):
    return lecture.api_ai_plan_lecture(req)


@router.post("/lecture/script-to-scenes")
def dt_lecture_script_to_scenes(req: lecture.ScriptToScenesReq):
    return lecture.api_script_to_scenes(req)


@router.post("/lecture/slides/render-image")
def dt_lecture_render_slide_image(req: lecture.RenderSlideImageReq):
    return lecture.api_render_slide_image(req)


@router.post("/lecture/slides/generate-art")
def dt_lecture_generate_slides_art(req: lecture.GenerateSlidesArtReq):
    return lecture.api_generate_slides_art(req)


@router.post("/lecture/slides/upload-image")
async def dt_lecture_upload_slide_image(file: UploadFile = File(...)):
    return await lecture.api_upload_slide_image(file=file)


@router.post("/lecture/slides/preview-audio")
def dt_lecture_preview_slide_audio(req: lecture.PreviewSlideAudioReq):
    return lecture.api_preview_slide_audio(req)


@router.get("/lecture/previews/{pid}")
def dt_lecture_get_preview_audio(pid: str):
    return lecture.api_get_preview_audio(pid)


@router.post("/lecture/bgm/upload")
async def dt_lecture_upload_bgm(file: UploadFile = File(...)):
    return await lecture.api_upload_bgm(file=file)


@router.post("/lecture/validate-math")
def dt_lecture_validate_math(req: lecture.ValidateLectureReq):
    return lecture.api_validate_lecture_math(req)


@router.post("/lecture/generate-video")
def dt_lecture_generate_video(req: lecture.GenerateLectureVideoReq):
    return lecture.api_generate_lecture_video(req)


@router.post("/lecture/jobs", status_code=202)
def dt_lecture_start_job(req: lecture.GenerateLectureVideoReq):
    return lecture.api_start_lecture_job(req)


@router.get("/lecture/jobs/{job_id}")
def dt_lecture_get_job(job_id: str):
    return lecture.api_get_lecture_job(job_id)


@router.post("/lecture/jobs/{job_id}/cancel")
def dt_lecture_cancel_job(job_id: str):
    return lecture.api_cancel_lecture_job(job_id)


@router.get("/lecture/history")
def dt_lecture_history():
    return lecture.api_list_lecture_history()


@router.get("/lecture/videos/{vid}/srt")
def dt_lecture_get_video_srt(vid: str):
    return lecture.api_get_lecture_srt(vid)


@router.delete("/lecture/videos/{vid}")
def dt_lecture_delete_video(vid: str):
    return lecture.api_delete_lecture_video(vid)


@router.get("/lecture/videos/{vid}")
def dt_lecture_get_video(vid: str):
    return lecture.api_get_lecture_video(vid)


@router.get("/lecture/images/{img_id}")
def dt_lecture_get_image(img_id: str):
    return lecture.api_get_lecture_image(img_id)


# ── VieNeu LoRA Fine-Tuning Studio ─────────────────────────────────────────


class LoraStartReq(BaseModel):
    task: Literal["prepare_dataset", "train", "merge", "make_voice"] = "train"
    # prepare_dataset
    dataset_dir: Optional[str] = Field(default=None, max_length=512)
    output_parquet: Optional[str] = Field(default=None, max_length=512)
    # train
    data_path: Optional[str] = Field(default=None, max_length=512)
    run_name: Optional[str] = Field(default=None, max_length=64)
    epochs: float = Field(default=3.0, ge=0.5, le=50.0)
    rank: int = Field(default=16, ge=4, le=128)
    alpha: int = Field(default=32, ge=4, le=256)
    lr: float = Field(default=2e-4, gt=1e-6, le=1e-2)
    target: Literal["backbone", "all"] = "backbone"
    grad_checkpoint: bool = True
    merge: bool = True
    # merge
    adapter_dir: Optional[str] = Field(default=None, max_length=512)
    out_dir: Optional[str] = Field(default=None, max_length=512)
    # make_voice
    audio_path: Optional[str] = Field(default=None, max_length=512)
    voice_name: Optional[str] = Field(default=None, max_length=80)
    description: str = Field(default="", max_length=200)
    gender: Literal["male", "female", ""] = "female"
    register_custom_model: bool = True


@router.get("/lora/status")
def dt_lora_status():
    return lora_trainer.api_lora_status()


@router.post("/lora/start", status_code=202)
def dt_lora_start(req: LoraStartReq):
    from services import tts_backend

    lora_trainer.unload_tts_handler = tts_backend.reset_active_backend

    if req.task == "prepare_dataset":
        if not req.dataset_dir:
            raise HTTPException(status_code=400, detail="Thiếu đường dẫn thư mục dataset (dataset_dir).")
        return lora_trainer.api_prepare_dataset(
            lora_trainer.DatasetReq(dataset_dir=req.dataset_dir, output_parquet=req.output_parquet)
        )
    if req.task == "merge":
        if not req.run_name:
            raise HTTPException(status_code=400, detail="Thiếu tên phiên (run_name).")
        return lora_trainer.api_merge_lora(
            lora_trainer.MergeLoraReq(
                run_name=req.run_name,
                adapter_dir=req.adapter_dir,
                out_dir=req.out_dir,
            )
        )
    if req.task == "make_voice":
        if not req.run_name or not req.audio_path or not req.voice_name:
            raise HTTPException(status_code=400, detail="Thiếu run_name, audio_path hoặc voice_name.")
        return lora_trainer.api_make_voice(
            lora_trainer.MakeVoiceReq(
                run_name=req.run_name,
                audio_path=req.audio_path,
                voice_name=req.voice_name,
                description=req.description,
                gender=req.gender,
                register_custom_model=req.register_custom_model,
            )
        )
    # Default: train
    if not req.data_path or not req.run_name:
        raise HTTPException(status_code=400, detail="Thiếu file train.parquet (data_path) hoặc tên phiên (run_name).")
    return lora_trainer.api_train_lora(
        lora_trainer.TrainLoraReq(
            data_path=req.data_path,
            run_name=req.run_name,
            epochs=req.epochs,
            rank=req.rank,
            alpha=req.alpha,
            lr=req.lr,
            target=req.target,
            grad_checkpoint=req.grad_checkpoint,
            merge=req.merge,
        )
    )


@router.post("/lora/cancel")
def dt_lora_cancel():
    return lora_trainer.api_cancel_lora()


# ── Opt-in VieNeu Cloud v4 API ─────────────────────────────────────────────


class CloudSettingsPatch(BaseModel):
    api_key: Optional[str] = Field(default=None, max_length=256)
    base_url: Optional[str] = Field(default=None, max_length=512)
    model: Optional[str] = Field(default=None, max_length=100)
    clear_key: bool = False


@router.get("/cloud/settings")
def dt_cloud_get_settings():
    return vieneu_cloud.public_settings()


@router.put("/cloud/settings")
def dt_cloud_put_settings(req: CloudSettingsPatch):
    try:
        if req.clear_key or (req.api_key is not None and req.api_key == ""):
            vieneu_cloud.clear_settings()
        return vieneu_cloud.save_settings(
            api_key=req.api_key if (req.api_key and not req.clear_key) else None,
            base_url=req.base_url,
            model=req.model,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except OSError as exc:
        raise HTTPException(status_code=500, detail=f"Không lưu được cấu hình Cloud: {exc}") from exc


@router.post("/cloud/test")
def dt_cloud_test():
    return vieneu_cloud.test_cloud_connection()


# ── Custom / LoRA Local & HF Models ────────────────────────────────────────


class CustomModelCreateReq(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)
    source: str = Field(..., min_length=1, max_length=512)
    source_type: Literal["local", "huggingface"] = "local"
    backend: Literal["auto", "cpu", "gpu"] = "auto"
    hf_token: Optional[str] = Field(default=None, max_length=256)


def _with_slug(entry: dict[str, Any]) -> dict[str, Any]:
    raw_id = str(entry.get("id") or "")
    slug = raw_id.removeprefix(custom_models.CUSTOM_PREFIX)
    return {**entry, "slug": slug}


@router.get("/custom-models")
def dt_list_custom_models():
    return {"models": [_with_slug(m) for m in custom_models.list_models()]}


@router.post("/custom-models")
def dt_add_custom_model(req: CustomModelCreateReq):
    try:
        created = custom_models.add_model(
            name=req.name,
            source=req.source,
            source_type=req.source_type,
            backend=req.backend,
            hf_token=req.hf_token,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "model": _with_slug(created),
        "models": [_with_slug(m) for m in custom_models.list_models()],
    }


@router.delete("/custom-models/{slug:path}")
def dt_delete_custom_model(slug: str):
    raw = (slug or "").strip()
    candidates = [raw] if raw.startswith(custom_models.CUSTOM_PREFIX) else [f"{custom_models.CUSTOM_PREFIX}{raw}", raw]
    for cid in candidates:
        if custom_models.delete_model(cid):
            return {"status": "ok", "id": cid}
    raise HTTPException(status_code=404, detail="Không tìm thấy mô hình tuỳ chỉnh.")
