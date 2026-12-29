"""Shared paths, multi-cache model discovery, FFmpeg, and TLS helpers for DT Core.

DT user data (custom voices, SFX, pronunciation/IPA dicts, options, lecture
videos, LoRA runs, cloud & custom model settings) lives under
``%LOCALAPPDATA%\\DTVoiceStudio\\`` on Windows (or ``~/.DTVoiceStudio``
elsewhere, overridable via ``DT_DATA_DIR`` for isolated tests).

Cached Hugging Face / ONNX models are auto-discovered across:
  1. ``<repo>/models/hf_cache`` (bundled / pre-fetched project cache)
  2. ``%LOCALAPPDATA%\\DTVoiceStudio\\models`` and ``hf_cache``
  3. Standard HF cache (``HF_HUB_CACHE``, ``HF_HOME``, ``~/.cache/huggingface/hub``)
"""
from __future__ import annotations

import os
import shutil
import ssl
import sys
from pathlib import Path
from typing import Iterable, Optional

APP_NAME = "DT Voice Studio"
APP_DATA_DIR_NAME = "DTVoiceStudio"


def repo_root() -> Path:
    """Repository / application root directory."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


def dt_data_dir() -> Path:
    """Persistent user data directory for DT Voice Studio."""
    override = (os.environ.get("DT_DATA_DIR") or "").strip()
    if override:
        return Path(override)
    base = os.environ.get("LOCALAPPDATA") or str(Path.home())
    return Path(base) / APP_DATA_DIR_NAME


def user_data_dir() -> Path:
    return dt_data_dir()


def model_search_roots() -> list[Path]:
    """Ordered candidate Hugging Face cache roots (local project first)."""
    candidates: list[Path] = []
    root = repo_root()
    data = dt_data_dir()

    raw_paths: list[Path] = [
        root / "models" / "hf_cache" / "hub",
        root / "models" / "hf_cache",
        root / "models",
        data / "models" / "hub",
        data / "models",
        data / "hf_cache" / "hub",
        data / "hf_cache",
    ]
    for env_key in ("HF_HUB_CACHE", "HUGGINGFACE_HUB_CACHE", "OMNIVOICE_CACHE_DIR"):
        val = (os.environ.get(env_key) or "").strip()
        if val:
            p = Path(val)
            raw_paths.append(p / "hub")
            raw_paths.append(p)
    hf_home = (os.environ.get("HF_HOME") or "").strip()
    if hf_home:
        p = Path(hf_home)
        raw_paths.append(p / "hub")
        raw_paths.append(p)
    local_app = (os.environ.get("LOCALAPPDATA") or "").strip()
    if local_app:
        raw_paths.append(Path(local_app) / "OmniVoice" / "hf_cache")
        raw_paths.append(Path(local_app) / "OmniVoice" / "hf_cache" / "hub")
    raw_paths.append(Path.home() / ".cache" / "huggingface" / "hub")

    seen: set[str] = set()
    for p in raw_paths:
        key = str(p).lower()
        if key not in seen:
            seen.add(key)
            candidates.append(p)
    return candidates


def _repo_folder_name(repo_id: str) -> str:
    return "models--" + repo_id.replace("/", "--")


def _candidate_snapshot_dirs(repo_id: str, revision: Optional[str] = None) -> Iterable[Path]:
    folder = _repo_folder_name(repo_id)
    short_name = repo_id.split("/")[-1]
    for root in model_search_roots():
        if not root.is_dir():
            continue
        # 1. Standard HF hub cache layout: <root>/models--org--name/snapshots/<rev>
        repo_dir = root / folder
        snapshots = repo_dir / "snapshots"
        if snapshots.is_dir():
            if revision:
                rev_dir = snapshots / revision
                if rev_dir.is_dir():
                    yield rev_dir
            refs_main = repo_dir / "refs" / "main"
            if refs_main.is_file():
                try:
                    ref_rev = refs_main.read_text(encoding="utf-8").strip()
                    if ref_rev and (snapshots / ref_rev).is_dir():
                        yield snapshots / ref_rev
                except OSError:
                    pass
            try:
                for sub in sorted(snapshots.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
                    if sub.is_dir():
                        yield sub
            except OSError:
                pass
        # 2. Direct unpacked model directory: <root>/<short_name> or <root>/<org>/<name>
        for direct in (root / short_name, root / repo_id):
            if direct.is_dir():
                yield direct


def find_cached_snapshot(
    repo_id: str,
    *,
    required_files: tuple[str, ...] = (),
    revision: Optional[str] = None,
) -> Optional[Path]:
    """Return local directory holding ``repo_id`` if present offline, else None."""
    for snap in _candidate_snapshot_dirs(repo_id, revision=revision):
        if not required_files:
            if any(snap.iterdir()):
                return snap
            continue
        if all((snap / rel).is_file() for rel in required_files):
            return snap
    return None


def find_cached_file(
    repo_id: str,
    filename: str,
    *,
    revision: Optional[str] = None,
) -> Optional[Path]:
    """Return local path to ``filename`` inside any known cache of ``repo_id``."""
    for snap in _candidate_snapshot_dirs(repo_id, revision=revision):
        candidate = snap / filename
        if candidate.is_file():
            return candidate
    try:
        from huggingface_hub import hf_hub_download

        kwargs = {"local_files_only": True}
        if revision:
            kwargs["revision"] = revision
        found = hf_hub_download(repo_id, filename, **kwargs)
        p = Path(found)
        if p.is_file():
            return p
    except Exception:
        pass
    return None


def preferred_hf_cache_dir() -> Path:
    """Best writable cache directory for HF downloads (prefers <repo>/models/hf_cache)."""
    for env_key in ("HF_HUB_CACHE", "HF_HOME", "OMNIVOICE_CACHE_DIR"):
        val = (os.environ.get(env_key) or "").strip()
        if val:
            return Path(val)
    project_cache = repo_root() / "models" / "hf_cache"
    try:
        project_cache.mkdir(parents=True, exist_ok=True)
        return project_cache
    except OSError:
        fallback = dt_data_dir() / "hf_cache"
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback


def has_local_vieneu_turbo() -> bool:
    """True when VieNeu-TTS v3 Turbo weights exist locally on disk (no network)."""
    from dt_core.model_catalog import V3_REPO

    for marker in (
        "onnx_update/backbone.onnx",
        "onnx_update/backbone_q4.onnx",
        "backbone.onnx",
        "config.json",
        "update/model.safetensors",
    ):
        if find_cached_file(V3_REPO, marker) is not None:
            return True
    return False


def https_context() -> ssl.SSLContext:
    """SSL context trusting OS certificates + certifi."""
    ctx = ssl.create_default_context()
    try:
        import certifi

        ctx.load_verify_locations(certifi.where())
    except (ImportError, OSError):
        pass
    return ctx


def find_ffmpeg_exe() -> Optional[str]:
    """Locate ffmpeg via VoiceStudio's ffmpeg_utils, imageio-ffmpeg, or PATH."""
    try:
        from services.ffmpeg_utils import find_ffmpeg

        found = find_ffmpeg()
        if found:
            return found
    except Exception:
        pass
    try:
        import imageio_ffmpeg

        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and Path(exe).is_file():
            return exe
    except Exception:
        pass
    return shutil.which("ffmpeg")


def resolve_ffmpeg() -> tuple[Optional[str], str]:
    """Return ``(ffmpeg_exe, source_label)`` compatible with DT modules."""
    exe = find_ffmpeg_exe()
    return (exe, "resolved" if exe else "missing")


def gpu_python_executable() -> str:
    """Return GPU venv python if present under repo/gpu_venv, else current interpreter."""
    root = repo_root()
    candidates = [
        root / "gpu_venv" / "Scripts" / "python.exe",
        root / "gpu_venv" / "bin" / "python",
        dt_data_dir() / "gpu_venv" / "Scripts" / "python.exe",
        dt_data_dir() / "gpu_venv" / "bin" / "python",
    ]
    for p in candidates:
        if p.is_file():
            return str(p)
    return sys.executable


def require_local_request():
    """FastAPI dependency delegating to VoiceStudio's admin/loopback guard."""
    try:
        from api.dependencies import require_admin

        return require_admin
    except Exception:
        def _noop() -> None:
            return None

        return _noop
