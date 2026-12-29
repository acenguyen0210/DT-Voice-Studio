"""Trình huấn luyện LoRA Studio (VieNeu-TTS v3 Turbo) có bảo vệ VRAM 8 GB.

Chạy các script chính thức trong ``finetune/`` dưới dạng subprocess (``shell=False``),
tự tạm dỡ TTS engine khỏi GPU trước khi ``train`` / ``merge``, stream log + metric
(``step``, ``audio``, ``acc_cb0``), hỗ trợ huỷ an toàn và tự đăng ký model merged
vào ``apps/custom_models.py``.
"""
from __future__ import annotations

import importlib.util
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from dt_core import custom_models, model_catalog
from dt_core.paths import require_local_request
require_this_machine = require_local_request()

ROOT_DIR = Path(__file__).resolve().parents[2]
FINETUNE_DIR = Path(__file__).resolve().parent / "finetune"

_RUN_NAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_METRIC_RE = re.compile(
    r"step[=:\s]+(?P<step>\d+).*?audio[=:\s]+(?P<audio>[0-9.]+).*?acc_cb0[=:\s]+(?P<acc>[0-9.]+)",
    re.IGNORECASE,
)
_MAX_LOG_LINES = 400

# web_stream gắn callback dỡ TTS engine khỏi GPU để tránh tràn 8 GB VRAM.
unload_tts_handler: Optional[Callable[[], None]] = None

_lock = threading.Lock()
_active_proc: Optional[subprocess.Popen] = None
_cancel_requested = False
_job_state: dict[str, Any] = {
    "state": "idle",
    "task": None,
    "run_name": None,
    "logs": [],
    "metrics": [],
    "error": None,
    "started_at": None,
    "finished_at": None,
    "output_dir": None,
}


def lora_root() -> Path:
    from dt_core.paths import dt_data_dir

    return dt_data_dir() / "lora"


def reset_state_for_tests() -> None:
    global _active_proc, _cancel_requested, _job_state
    with _lock:
        _active_proc = None
        _cancel_requested = False
        _job_state = {
            "state": "idle",
            "task": None,
            "run_name": None,
            "logs": [],
            "metrics": [],
            "error": None,
            "started_at": None,
            "finished_at": None,
            "output_dir": None,
        }


def parse_metric_line(line: str) -> Optional[dict[str, float | int]]:
    m = _METRIC_RE.search(line or "")
    if not m:
        return None
    try:
        return {
            "step": int(m.group("step")),
            "audio": float(m.group("audio")),
            "acc_cb0": float(m.group("acc")),
        }
    except ValueError:
        return None


def _python_executable() -> str:
    from dt_core.paths import gpu_python_executable

    return gpu_python_executable()


def _has_module(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except Exception:
        return False


def _validate_run_name(run_name: str) -> str:
    clean = (run_name or "").strip()
    if not _RUN_NAME_RE.fullmatch(clean):
        raise ValueError("Tên phiên huấn luyện chỉ được dùng chữ cái, số, '-' và '_' (tối đa 64 ký tự).")
    return clean


def _validate_dataset_dir(dataset_dir: str) -> tuple[Path, Path, Path]:
    ds = Path((dataset_dir or "").strip()).expanduser()
    if not ds.is_dir():
        raise ValueError(f"Không tìm thấy thư mục dataset: {dataset_dir}")
    meta = ds / "metadata.csv"
    raw_audio = ds / "raw_audio"
    if not meta.is_file():
        raise ValueError("Thư mục dataset thiếu file metadata.csv (định dạng: file_name|text).")
    if not raw_audio.is_dir():
        raise ValueError("Thư mục dataset thiếu thư mục con raw_audio/.")
    return ds.resolve(), meta.resolve(), raw_audio.resolve()


def _discover_runs() -> list[dict[str, Any]]:
    out_root = lora_root() / "output"
    if not out_root.is_dir():
        return []
    runs: list[dict[str, Any]] = []
    for sub in sorted(out_root.iterdir(), reverse=True):
        if not sub.is_dir() or not _RUN_NAME_RE.fullmatch(sub.name):
            continue
        adapter = sub / "adapter"
        merged = sub / "merged"
        runs.append(
            {
                "run_name": sub.name,
                "path": str(sub),
                "has_adapter": adapter.is_dir(),
                "has_merged": merged.is_dir() and (merged / "config.json").is_file(),
                "has_voice": (merged / "voices_v3_turbo.json").is_file(),
                "adapter_dir": str(adapter),
                "merged_dir": str(merged),
            }
        )
    return runs


def _append_log(line: str) -> None:
    text = line.rstrip("\r\n")
    if not text:
        return
    metric = parse_metric_line(text)
    with _lock:
        logs = _job_state["logs"]
        logs.append(text)
        if len(logs) > _MAX_LOG_LINES:
            del logs[: len(logs) - _MAX_LOG_LINES]
        if metric is not None:
            _job_state["metrics"].append(metric)


def _start_job(
    *,
    task: str,
    run_name: Optional[str],
    cmd: list[str],
    output_dir: Optional[str] = None,
    unload_gpu: bool = False,
    on_success: Optional[Callable[[], None]] = None,
) -> dict[str, Any]:
    global _active_proc, _cancel_requested
    with _lock:
        if _job_state["state"] == "running":
            raise HTTPException(status_code=409, detail="Đang có tác vụ LoRA khác chạy. Hãy chờ hoặc huỷ trước.")
        _cancel_requested = False
        _job_state.update(
            {
                "state": "running",
                "task": task,
                "run_name": run_name,
                "logs": [f"▶ Bắt đầu {task}: {' '.join(cmd)}"],
                "metrics": [],
                "error": None,
                "started_at": time.time(),
                "finished_at": None,
                "output_dir": output_dir,
            }
        )

    def worker() -> None:
        global _active_proc
        try:
            if unload_gpu and callable(unload_tts_handler):
                _append_log("Đang tạm dỡ mô hình TTS để giải phóng VRAM cho GPU...")
                try:
                    unload_tts_handler()
                except Exception as exc:
                    _append_log(f"Lưu ý giải phóng VRAM: {exc}")

            env = dict(os.environ)
            env["PYTHONUNBUFFERED"] = "1"
            env["PYTHONIOENCODING"] = "utf-8"
            backend_dir = str(Path(__file__).resolve().parents[1])
            dt_core_dir = str(Path(__file__).resolve().parent)
            extra_pp = os.pathsep.join([backend_dir, dt_core_dir])
            env["PYTHONPATH"] = f"{extra_pp}{os.pathsep}{env['PYTHONPATH']}" if env.get("PYTHONPATH") else extra_pp

            proc = subprocess.Popen(
                cmd,
                cwd=str(ROOT_DIR),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                shell=False,
                env=env,
            )
            with _lock:
                _active_proc = proc

            if proc.stdout is not None:
                for line in proc.stdout:
                    _append_log(line)

            rc = proc.wait()
            with _lock:
                cancelled = _cancel_requested
                _active_proc = None

            if cancelled:
                with _lock:
                    _job_state.update({"state": "cancelled", "finished_at": time.time()})
                _append_log("Đã huỷ tác vụ theo yêu cầu.")
                return
            if rc != 0:
                with _lock:
                    _job_state.update(
                        {
                            "state": "error",
                            "error": f"Tiến trình thoát với mã lỗi {rc}.",
                            "finished_at": time.time(),
                        }
                    )
                return

            if on_success is not None:
                try:
                    on_success()
                except Exception as exc:
                    _append_log(f"Cảnh báo sau khi hoàn tất: {exc}")

            with _lock:
                _job_state.update({"state": "done", "finished_at": time.time()})
            _append_log("Hoàn tất!")
        except Exception as exc:
            with _lock:
                _active_proc = None
                _job_state.update({"state": "error", "error": str(exc), "finished_at": time.time()})

    threading.Thread(target=worker, name=f"lora-{task}", daemon=True).start()
    with _lock:
        return dict(_job_state)


class DatasetReq(BaseModel):
    dataset_dir: str = Field(max_length=512)
    output_parquet: Optional[str] = Field(default=None, max_length=512)


class TrainLoraReq(BaseModel):
    data_path: str = Field(max_length=512)
    run_name: str = Field(max_length=64)
    epochs: float = Field(default=3.0, ge=0.5, le=50.0)
    rank: int = Field(default=16, ge=4, le=128)
    alpha: int = Field(default=32, ge=4, le=256)
    lr: float = Field(default=2e-4, gt=1e-6, le=1e-2)
    target: Literal["backbone", "all"] = "backbone"
    grad_checkpoint: bool = True
    merge: bool = True


class MergeLoraReq(BaseModel):
    run_name: str = Field(max_length=64)
    adapter_dir: Optional[str] = Field(default=None, max_length=512)
    out_dir: Optional[str] = Field(default=None, max_length=512)


class MakeVoiceReq(BaseModel):
    run_name: str = Field(max_length=64)
    audio_path: str = Field(max_length=512)
    voice_name: str = Field(min_length=1, max_length=80)
    description: str = Field(default="", max_length=200)
    gender: Literal["male", "female", ""] = "female"
    register_custom_model: bool = True


router = APIRouter(dependencies=[Depends(require_this_machine)])


@router.get("/api/lora/status", include_in_schema=False)
def api_lora_status():
    has_gpu = model_catalog.has_nvidia_gpu()
    has_torch = _has_module("torch")
    has_peft = _has_module("peft")
    has_pyarrow = _has_module("pyarrow")
    with _lock:
        job_copy = {
            **_job_state,
            "logs": list(_job_state["logs"]),
            "metrics": list(_job_state["metrics"]),
        }
    return {
        "has_nvidia_gpu": has_gpu,
        "has_torch": has_torch,
        "has_peft": has_peft,
        "has_pyarrow": has_pyarrow,
        "finetune_ready": bool(has_gpu and has_torch and has_peft and has_pyarrow),
        "python_executable": _python_executable(),
        "lora_root": str(lora_root()),
        "job": job_copy,
        "runs": _discover_runs(),
    }


@router.post("/api/lora/inspect-dataset", include_in_schema=False)
def api_inspect_dataset(req: DatasetReq):
    try:
        ds, meta, raw_audio = _validate_dataset_dir(req.dataset_dir)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e

    clip_count = 0
    missing: list[str] = []
    for ln, line in enumerate(meta.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
        s = line.strip()
        if not s or (ln == 1 and s.lower().startswith("file_name|")):
            continue
        parts = s.split("|")
        if len(parts) < 2:
            continue
        fname = parts[0].strip()
        clip_count += 1
        candidate = (raw_audio / fname).resolve()
        if not candidate.is_file() or raw_audio not in candidate.parents:
            missing.append(fname)
    return {
        "dataset_dir": str(ds),
        "clip_count": clip_count,
        "missing_audio": missing[:20],
        "missing_count": len(missing),
        "has_parquet": (ds / "train.parquet").is_file(),
    }


@router.post("/api/lora/prepare-dataset", status_code=202, include_in_schema=False)
def api_prepare_dataset(req: DatasetReq):
    try:
        ds, _, _ = _validate_dataset_dir(req.dataset_dir)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    out_pq = Path(req.output_parquet).expanduser().resolve() if req.output_parquet else ds / "train.parquet"
    cmd = [
        _python_executable(),
        str(FINETUNE_DIR / "prepare_dataset.py"),
        "--dataset-dir",
        str(ds),
        "--out",
        str(out_pq),
    ]
    job = _start_job(task="prepare_dataset", run_name=None, cmd=cmd, output_dir=str(out_pq), unload_gpu=False)
    return {"status": "accepted", "job": job}


@router.post("/api/lora/train", status_code=202, include_in_schema=False)
def api_train_lora(req: TrainLoraReq):
    try:
        run_name = _validate_run_name(req.run_name)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e

    data_path = Path(req.data_path).expanduser()
    if not data_path.is_file():
        raise HTTPException(status_code=400, detail=f"Không tìm thấy file dữ liệu huấn luyện: {req.data_path}")

    out_root = lora_root() / "output"
    out_root.mkdir(parents=True, exist_ok=True)
    cmd = [
        _python_executable(),
        str(FINETUNE_DIR / "train_lora.py"),
        "--data",
        str(data_path.resolve()),
        "--run",
        run_name,
        "--output-dir",
        str(out_root),
        "--epochs",
        str(req.epochs),
        "--r",
        str(req.rank),
        "--alpha",
        str(req.alpha),
        "--lr",
        str(req.lr),
        "--target",
        req.target,
    ]
    if req.grad_checkpoint:
        cmd.append("--grad-checkpoint")
    if req.merge:
        cmd.append("--merge")

    job = _start_job(
        task="train",
        run_name=run_name,
        cmd=cmd,
        output_dir=str(out_root / run_name),
        unload_gpu=True,
    )
    return {"status": "accepted", "job": job}


@router.post("/api/lora/merge", status_code=202, include_in_schema=False)
def api_merge_lora(req: MergeLoraReq):
    try:
        run_name = _validate_run_name(req.run_name)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e

    run_dir = lora_root() / "output" / run_name
    adapter = Path(req.adapter_dir).expanduser().resolve() if req.adapter_dir else run_dir / "adapter"
    if not adapter.is_dir():
        raise HTTPException(status_code=400, detail=f"Không tìm thấy thư mục LoRA adapter: {adapter}")
    out_dir = Path(req.out_dir).expanduser().resolve() if req.out_dir else run_dir / "merged"
    cmd = [
        _python_executable(),
        str(FINETUNE_DIR / "merge_lora.py"),
        "--adapter",
        str(adapter),
        "--out",
        str(out_dir),
    ]
    job = _start_job(task="merge", run_name=run_name, cmd=cmd, output_dir=str(out_dir), unload_gpu=True)
    return {"status": "accepted", "job": job}


@router.post("/api/lora/make-voice", status_code=202, include_in_schema=False)
def api_make_voice(req: MakeVoiceReq):
    try:
        run_name = _validate_run_name(req.run_name)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e

    audio_path = Path(req.audio_path).expanduser()
    if not audio_path.is_file():
        raise HTTPException(status_code=400, detail=f"Không tìm thấy file âm thanh mẫu: {req.audio_path}")

    merged_dir = lora_root() / "output" / run_name / "merged"
    cmd = [
        _python_executable(),
        str(FINETUNE_DIR / "make_voice.py"),
        "--audio",
        str(audio_path.resolve()),
        "--name",
        req.voice_name.strip(),
        "--description",
        req.description.strip(),
        "--gender",
        req.gender,
        "--out",
        str(merged_dir),
    ]

    def register_model() -> None:
        if req.register_custom_model and merged_dir.is_dir():
            custom_models.add_model(
                name=req.voice_name.strip(),
                source=str(merged_dir),
                source_type="local",
                backend="gpu",
            )
            _append_log(f"Đã đăng ký mô hình tuỳ chỉnh '{req.voice_name.strip()}' vào Cài đặt → Mô hình AI.")

    job = _start_job(
        task="make_voice",
        run_name=run_name,
        cmd=cmd,
        output_dir=str(merged_dir),
        unload_gpu=False,
        on_success=register_model,
    )
    return {"status": "accepted", "job": job}


@router.post("/api/lora/cancel", include_in_schema=False)
def api_cancel_lora():
    global _cancel_requested
    with _lock:
        proc = _active_proc
        if _job_state["state"] != "running" or proc is None:
            raise HTTPException(status_code=409, detail="Không có tác vụ LoRA nào đang chạy.")
        _cancel_requested = True
    try:
        proc.terminate()
    except OSError:
        pass
    return {"status": "cancelling"}
