"""Tích hợp tuỳ chọn VieNeu Cloud API v4 (https://api.vieneu.io/api/v1 — chuẩn OpenAI).

Mặc định TẮT hoàn toàn khi chưa cấu hình API Key: không gửi bất kỳ yêu cầu mạng nào.
API Key lưu cục bộ tại ``%LOCALAPPDATA%\\DTVoiceStudio\\cloud-settings.json``, chỉ đọc/sửa
từ chính máy chạy app (require_this_machine) và không bao giờ trả nguyên văn ra GET.
"""
from __future__ import annotations

import io
import json
import os
import tempfile
import threading
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Generator, Optional
from urllib.parse import urlparse

import numpy as np
import soundfile as sf
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from dt_core.paths import require_local_request

require_this_machine = require_local_request()
from dt_core.paths import https_context

CLOUD_MODEL_ID = "VieNeu Cloud v4 (API)"
DEFAULT_BASE_URL = "https://api.vieneu.io/api/v1"
DEFAULT_MODEL = "vieneu-v4"
_LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}

_lock = threading.Lock()


def config_path() -> Path:
    from dt_core.paths import dt_data_dir

    return dt_data_dir() / "cloud-settings.json"


def mask_key(key: str) -> str:
    s = (key or "").strip()
    if not s:
        return ""
    if len(s) <= 8:
        return "*" * len(s)
    return f"{s[:4]}…{s[-4:]}"


def validate_base_url(url: str) -> str:
    raw = (url or DEFAULT_BASE_URL).strip().rstrip("/")
    parsed = urlparse(raw)
    if parsed.scheme == "https" and parsed.netloc:
        return raw
    if parsed.scheme == "http" and (parsed.hostname or "").lower() in _LOOPBACK_HOSTS:
        return raw
    raise ValueError("Địa chỉ API Cloud phải dùng HTTPS (vd. https://api.vieneu.io/api/v1).")


def _read_raw() -> dict[str, Any]:
    try:
        data = json.loads(config_path().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_raw(data: dict[str, Any]) -> None:
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, delete=False, suffix=".tmp"
        ) as f:
            tmp = Path(f.name)
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


def is_configured() -> bool:
    with _lock:
        return bool(str(_read_raw().get("api_key") or "").strip())


def public_settings() -> dict[str, Any]:
    with _lock:
        raw = _read_raw()
        key = str(raw.get("api_key") or "").strip()
        return {
            "has_api_key": bool(key),
            "api_key_masked": mask_key(key),
            "base_url": str(raw.get("base_url") or DEFAULT_BASE_URL),
            "model": str(raw.get("model") or DEFAULT_MODEL),
        }


def save_settings(
    *,
    api_key: Optional[str] = None,
    base_url: Optional[str] = None,
    model: Optional[str] = None,
) -> dict[str, Any]:
    with _lock:
        cur = _read_raw()
        new_url = validate_base_url(base_url if base_url is not None else cur.get("base_url") or DEFAULT_BASE_URL)
        new_model = (model if model is not None else cur.get("model") or DEFAULT_MODEL).strip() or DEFAULT_MODEL
        if len(new_model) > 100:
            raise ValueError("Tên model Cloud tối đa 100 ký tự.")
        if api_key is not None:
            clean_key = api_key.strip()
            if clean_key:
                cur["api_key"] = clean_key
        cur["base_url"] = new_url
        cur["model"] = new_model
        _write_raw(cur)
    return public_settings()


def clear_settings() -> dict[str, Any]:
    with _lock:
        cur = _read_raw()
        cur.pop("api_key", None)
        _write_raw(cur)
    return public_settings()


def _http_call(
    method: str,
    url: str,
    *,
    headers: Optional[dict[str, str]] = None,
    json_body: Optional[dict[str, Any]] = None,
    timeout: int = 60,
) -> tuple[int, bytes, str]:
    req_headers = {"User-Agent": "DT-Voice-Studio/1.0", **(headers or {})}
    data = None
    if json_body is not None:
        data = json.dumps(json_body, ensure_ascii=False).encode("utf-8")
        req_headers.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=https_context()) as resp:
            return int(resp.status), resp.read(), resp.headers.get("Content-Type", "")
    except urllib.error.HTTPError as e:
        return int(e.code), e.read(), e.headers.get("Content-Type", "")


def _friendly_http_error(status: int, body: bytes) -> str:
    if status == 401:
        return "API Key VieNeu Cloud không hợp lệ hoặc đã hết hạn (401)."
    if status == 403:
        return "API Key không có quyền truy cập dịch vụ này (403)."
    if status == 429:
        return "Vượt giới hạn gọi API VieNeu Cloud (429). Vui lòng thử lại sau."
    text = body.decode("utf-8", errors="ignore").strip()[:200]
    return f"VieNeu Cloud API trả lỗi HTTP {status}{': ' + text if text else ''}."


class VieNeuCloudEngine:
    """Adapter cho VieNeu Cloud API v4 tương thích giao diện engine của web_stream.py."""

    def __init__(self, api_key: str, base_url: str = DEFAULT_BASE_URL, model: str = DEFAULT_MODEL):
        self._api_key = api_key.strip()
        self.base_url = validate_base_url(base_url)
        self.model = model.strip() or DEFAULT_MODEL
        self.sample_rate = 48_000
        self._preset_voices: dict[str, dict[str, Any]] = {}
        self.refresh_voices()

    @classmethod
    def from_saved_settings(cls) -> "VieNeuCloudEngine":
        with _lock:
            raw = _read_raw()
        key = str(raw.get("api_key") or "").strip()
        if not key:
            raise RuntimeError("Chưa nhập API Key VieNeu Cloud trong Cài đặt.")
        return cls(
            api_key=key,
            base_url=str(raw.get("base_url") or DEFAULT_BASE_URL),
            model=str(raw.get("model") or DEFAULT_MODEL),
        )

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._api_key}"}

    def refresh_voices(self) -> list[tuple[str, str]]:
        status, body, _ = _http_call("GET", f"{self.base_url}/voices", headers=self._headers(), timeout=15)
        if status != 200:
            raise RuntimeError(_friendly_http_error(status, body))
        payload = json.loads(body.decode("utf-8"))
        raw_voices = payload.get("voices", payload.get("data", payload)) if isinstance(payload, dict) else payload
        presets: dict[str, dict[str, Any]] = {}
        if isinstance(raw_voices, list):
            for v in raw_voices:
                if isinstance(v, str):
                    presets[v] = {"description": "VieNeu Cloud v4"}
                elif isinstance(v, dict):
                    vid = str(v.get("id") or v.get("voice_id") or v.get("name") or "").strip()
                    if vid:
                        presets[vid] = {
                            "description": str(v.get("description") or v.get("name") or "VieNeu Cloud v4"),
                            "gender": v.get("gender"),
                        }
        if not presets:
            presets = {"Hải Đăng": {"description": "VieNeu Cloud v4"}}
        self._preset_voices = presets
        return self.list_preset_voices()

    def list_preset_voices(self) -> list[tuple[str, str]]:
        return [(info.get("description") or vid, vid) for vid, info in self._preset_voices.items()]

    def infer(
        self,
        text: str,
        voice: Optional[str] = None,
        speed: float = 1.0,
        **kwargs: Any,
    ) -> np.ndarray:
        chosen = voice or next(iter(self._preset_voices), "Hải Đăng")
        body_req: dict[str, Any] = {
            "model": self.model,
            "input": text,
            "voice": chosen,
            "response_format": "wav",
        }
        if abs(float(speed) - 1.0) >= 0.02:
            body_req["speed"] = float(speed)

        status, body, _ = _http_call(
            "POST",
            f"{self.base_url}/audio/speech",
            headers=self._headers(),
            json_body=body_req,
            timeout=90,
        )
        if status != 200:
            raise RuntimeError(_friendly_http_error(status, body))

        data, sr = sf.read(io.BytesIO(body), dtype="float32", always_2d=True)
        self.sample_rate = int(sr)
        return data.mean(axis=1).astype(np.float32)

    def infer_stream(
        self,
        text: str,
        voice: Optional[str] = None,
        **kwargs: Any,
    ) -> Generator[np.ndarray, None, None]:
        wav = self.infer(text, voice=voice, **kwargs)
        if len(wav) > 0:
            yield wav


class CloudSettingsReq(BaseModel):
    api_key: Optional[str] = Field(default=None, max_length=256)
    base_url: Optional[str] = Field(default=None, max_length=512)
    model: Optional[str] = Field(default=None, max_length=100)


router = APIRouter(dependencies=[Depends(require_this_machine)])


@router.get("/api/cloud/settings", include_in_schema=False)
def get_cloud_settings():
    return public_settings()


@router.put("/api/cloud/settings", include_in_schema=False)
def put_cloud_settings(req: CloudSettingsReq):
    try:
        return save_settings(api_key=req.api_key, base_url=req.base_url, model=req.model)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except OSError as e:
        raise HTTPException(status_code=500, detail=f"Không lưu được cấu hình Cloud: {e}") from e


@router.delete("/api/cloud/settings", include_in_schema=False)
def delete_cloud_settings():
    return clear_settings()


@router.post("/api/cloud/test", include_in_schema=False)
def test_cloud_connection():
    try:
        engine = VieNeuCloudEngine.from_saved_settings()
        voices = engine.list_preset_voices()
        return {
            "ok": True,
            "voice_count": len(voices),
            "sample_voices": [vid for _, vid in voices[:5]],
            "model": engine.model,
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
