"""Quản lý và nạp Custom Model / LoRA (VieNeu-TTS v3 Turbo từ thư mục máy hoặc Hugging Face).

Lưu danh sách tại ``%LOCALAPPDATA%\\DTVoiceStudio\\custom-models.json``.
HF Token (nếu người dùng nhập cho repo private) chỉ lưu cục bộ và TUYỆT ĐỐI không
trả ra ở các endpoint GET hay ghi vào log.
"""
from __future__ import annotations

import json
import os
import re
import tempfile
import threading
from pathlib import Path
from typing import Any, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from dt_core.paths import require_local_request

require_this_machine = require_local_request()

CUSTOM_PREFIX = "custom:"
_HF_REPO_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*$")
_SLUG_BAD_RE = re.compile(r"[^a-z0-9]+")
_MODEL_HINTS = ("config.json", "voices_v3_turbo.json", "update", "onnx_update")

_lock = threading.Lock()


def registry_path() -> Path:
    from dt_core.paths import dt_data_dir

    return dt_data_dir() / "custom-models.json"


def is_custom_id(model_id: Optional[str]) -> bool:
    return isinstance(model_id, str) and model_id.startswith(CUSTOM_PREFIX)


def _read_raw() -> list[dict[str, Any]]:
    path = registry_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        items = data.get("models", []) if isinstance(data, dict) else []
        return [x for x in items if isinstance(x, dict) and isinstance(x.get("id"), str)]
    except (OSError, ValueError):
        return []


def _write_raw(items: list[dict[str, Any]]) -> None:
    path = registry_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, delete=False, suffix=".tmp"
        ) as f:
            tmp = Path(f.name)
            json.dump({"version": 1, "models": items}, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


def _public_entry(item: dict[str, Any]) -> dict[str, Any]:
    """Bản công khai an toàn cho giao diện — KHÔNG bao giờ trả hf_token."""
    return {
        "id": item["id"],
        "name": item["name"],
        "source": item["source"],
        "source_type": item.get("source_type", "local"),
        "backend": item.get("backend", "auto"),
        "has_token": bool(item.get("hf_token")),
    }


def _slugify(name: str, existing: set[str]) -> str:
    base = _SLUG_BAD_RE.sub("-", name.lower()).strip("-")[:40] or "model"
    candidate = f"{CUSTOM_PREFIX}{base}"
    n = 2
    while candidate in existing:
        candidate = f"{CUSTOM_PREFIX}{base}-{n}"
        n += 1
    return candidate


def _validate_local_dir(source: str) -> str:
    p = Path(source.strip()).expanduser()
    if not p.is_dir():
        raise ValueError(f"Không tìm thấy thư mục mô hình: {source}")
    resolved = p.resolve()
    has_file = any((resolved / h).exists() for h in _MODEL_HINTS) or any(
        resolved.glob("*.onnx")
    ) or any(resolved.glob("*.safetensors"))
    if not has_file:
        raise ValueError(
            "Thư mục không giống checkpoint VieNeu v3 Turbo (thiếu config.json, file .onnx hoặc .safetensors)."
        )
    return str(resolved)


def _validate_hf_repo(source: str) -> str:
    repo = source.strip()
    if not _HF_REPO_RE.fullmatch(repo):
        raise ValueError("Mã repo Hugging Face không hợp lệ (định dạng đúng: tac-gia/ten-model).")
    return repo


def list_models() -> list[dict[str, Any]]:
    with _lock:
        return [_public_entry(x) for x in _read_raw()]


def get_model(model_id: str) -> Optional[dict[str, Any]]:
    with _lock:
        for item in _read_raw():
            if item["id"] == model_id:
                return _public_entry(item)
    return None


def get_token(model_id: str) -> Optional[str]:
    """Chỉ dùng nội bộ backend khi tải repo Hugging Face private."""
    with _lock:
        for item in _read_raw():
            if item["id"] == model_id:
                tok = str(item.get("hf_token") or "").strip()
                return tok or None
    return None


def add_model(
    *,
    name: str,
    source: str,
    source_type: str = "local",
    backend: str = "auto",
    hf_token: Optional[str] = None,
) -> dict[str, Any]:
    clean_name = " ".join((name or "").split()).strip()
    if not clean_name:
        raise ValueError("Tên mô hình không được để trống.")
    if len(clean_name) > 80:
        raise ValueError("Tên mô hình tối đa 80 ký tự.")
    if source_type not in ("local", "huggingface"):
        raise ValueError("Loại nguồn phải là 'local' hoặc 'huggingface'.")
    if backend not in ("auto", "cpu", "gpu"):
        raise ValueError("Chế độ chạy phải là 'auto', 'cpu' hoặc 'gpu'.")

    clean_source = _validate_local_dir(source) if source_type == "local" else _validate_hf_repo(source)
    clean_token = (hf_token or "").strip() if source_type == "huggingface" else ""

    with _lock:
        items = _read_raw()
        existing_ids = {x["id"] for x in items}
        entry: dict[str, Any] = {
            "id": _slugify(clean_name, existing_ids),
            "name": clean_name,
            "source": clean_source,
            "source_type": source_type,
            "backend": backend,
        }
        if clean_token:
            entry["hf_token"] = clean_token
        items.append(entry)
        _write_raw(items)
        return _public_entry(entry)


def delete_model(model_id: str) -> bool:
    with _lock:
        items = _read_raw()
        kept = [x for x in items if x["id"] != model_id]
        if len(kept) == len(items):
            return False
        _write_raw(kept)
        return True


class AddCustomModelReq(BaseModel):
    name: str = Field(max_length=80)
    source: str = Field(max_length=512)
    source_type: Literal["local", "huggingface"] = "local"
    backend: Literal["auto", "cpu", "gpu"] = "auto"
    hf_token: Optional[str] = Field(default=None, max_length=256)


router = APIRouter(dependencies=[Depends(require_this_machine)])


@router.get("/api/models/custom", include_in_schema=False)
def api_list_custom_models():
    return {"models": list_models()}


@router.post("/api/models/custom", include_in_schema=False)
def api_add_custom_model(req: AddCustomModelReq):
    try:
        model = add_model(
            name=req.name,
            source=req.source,
            source_type=req.source_type,
            backend=req.backend,
            hf_token=req.hf_token,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except OSError as e:
        raise HTTPException(status_code=500, detail=f"Không lưu được danh sách mô hình: {e}") from e
    return {"model": model}


@router.delete("/api/models/custom/{model_id:path}", include_in_schema=False)
def api_delete_custom_model(model_id: str):
    if not delete_model(model_id):
        raise HTTPException(status_code=404, detail="Không tìm thấy mô hình tuỳ chỉnh.")
    return {"status": "ok"}
