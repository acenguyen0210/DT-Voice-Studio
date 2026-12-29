"""Native VoiceStudio TTSBackend adapters for DT Voice Studio Vietnamese engines.

Exposes six lazy-loaded engines through VoiceStudio's ``TTSBackend`` protocol:
  - ``vieneu-v3-turbo`` : VieNeu-TTS v3 Turbo (48 kHz, 25 presets + voice cloning + emotions)
  - ``vieneu-v3-d3``    : VieNeu-TTS v3 Turbo d3 (48 kHz enhanced fine-tune)
  - ``vieneu-v3-nano``  : VieNeu-TTS v3 Nano (24 kHz lightweight ONNX, 11 presets + cloning)
  - ``bambu-breeze``    : Bambu Breeze (24 kHz, 10 Vietnamese voices)
  - ``zerotts``         : ZeroTTS int8 (48 kHz, 8 Vietnamese voices)
  - ``vieneu-cloud-v4`` : Opt-in VieNeu Cloud v4 API

All synthesis automatically applies DT Voice Studio's persisted options:
``math_mode`` (LaTeX), ``content_guard``, Vietnamese pronunciation dictionary,
``sea-g2p`` IPA ``phoneme_dict``, 10 Voice Styles DSP, ``[sfx:...]`` tags,
``[nghỉ]`` pauses, and optional ONNX 44.1 kHz output denoising.
"""
from __future__ import annotations

import importlib.util
import json
import logging
import threading
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional

import numpy as np

from dt_core import model_catalog
from dt_core.paths import dt_data_dir, find_cached_snapshot, preferred_hf_cache_dir
from dt_core.pronunciation_settings import current_phoneme_dict
from dt_core.synthesis_options import get_options, synthesize_with_dt_pipeline
from services.tts_backend import TTSBackend, TTSInputError

logger = logging.getLogger("omnivoice.tts.dt_vieneu")

_ASSETS_DIR = Path(__file__).resolve().parents[1] / "dt_core" / "vieneu" / "assets"

# Static metadata for Bambu Breeze (10 Vietnamese voices) so GET /api/dt/voices
# responds instantaneously even before the ONNX snapshot is loaded.
_BAMBU_VOICE_CATALOG: list[dict[str, Any]] = [
    {"id": "vi_nu2_bac", "name": "Nữ 2 (Miền Bắc)", "gender": "female", "region": "Bắc"},
    {"id": "vi_nam1_bac", "name": "Nam 1 (Miền Bắc)", "gender": "male", "region": "Bắc"},
    {"id": "vi_nam10_bac", "name": "Nam 10 (Miền Bắc)", "gender": "male", "region": "Bắc"},
    {"id": "vi_nu1_bac", "name": "Nữ 1 (Miền Bắc)", "gender": "female", "region": "Bắc"},
    {"id": "vi_nu4_bac", "name": "Nữ 4 (Miền Bắc)", "gender": "female", "region": "Bắc"},
    {"id": "vi_nu6_nam", "name": "Nữ 6 (Miền Nam)", "gender": "female", "region": "Nam"},
    {"id": "vi_nam2_bac", "name": "Nam 2 (Miền Bắc)", "gender": "male", "region": "Bắc"},
    {"id": "vi_nam4_bac", "name": "Nam 4 (Miền Bắc)", "gender": "male", "region": "Bắc"},
    {"id": "vi_nam7_nam", "name": "Nam 7 (Miền Nam)", "gender": "male", "region": "Nam"},
    {"id": "vi_nam8_nam", "name": "Nam 8 (Miền Nam)", "gender": "male", "region": "Nam"},
]

# Static metadata for ZeroTTS (8 Vietnamese voices, 48 kHz).
_ZEROTTS_VOICE_CATALOG: list[dict[str, Any]] = [
    {"id": "Quang Minh", "name": "Quang Minh", "gender": "male", "region": "Việt Nam"},
    {"id": "Mai Chi", "name": "Mai Chi", "gender": "female", "region": "Việt Nam"},
    {"id": "Bảo Trang", "name": "Bảo Trang", "gender": "female", "region": "Việt Nam"},
    {"id": "Kim Oanh", "name": "Kim Oanh", "gender": "female", "region": "Việt Nam"},
    {"id": "Hà My", "name": "Hà My", "gender": "female", "region": "Việt Nam"},
    {"id": "Gia Huy", "name": "Gia Huy", "gender": "male", "region": "Việt Nam"},
    {"id": "Hữu Đức", "name": "Hữu Đức", "gender": "male", "region": "Việt Nam"},
    {"id": "Tiến Đạt", "name": "Tiến Đạt", "gender": "male", "region": "Việt Nam"},
]


def _has_package(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except Exception:
        return False


def _to_output_tensor(wav: np.ndarray):
    """Convert 1-D numpy float32 audio to ``(1, N)`` torch.Tensor (or numpy if torch absent)."""
    arr = np.asarray(wav, dtype=np.float32).reshape(1, -1)
    try:
        import torch

        return torch.from_numpy(arr.copy())
    except ImportError:
        return arr


@lru_cache(maxsize=4)
def _load_json_presets(filename: str) -> tuple[str, list[dict[str, Any]]]:
    path = _ASSETS_DIR / filename
    if not path.is_file():
        return "", []
    data = json.loads(path.read_text(encoding="utf-8"))
    presets = data.get("presets", {})
    default_voice = str(data.get("default_voice") or next(iter(presets), ""))
    sorted_items = sorted(
        presets.items(),
        key=lambda kv: (kv[1].get("featured") is None, kv[1].get("featured") or 0),
    )
    voices: list[dict[str, Any]] = []
    for name, info in sorted_items:
        voices.append(
            {
                "id": name,
                "name": name,
                "gender": str(info.get("gender") or ""),
                "region": str(info.get("region") or ""),
                "description": str(info.get("description") or ""),
                "featured": info.get("featured"),
                "custom": bool(info.get("is_custom", False)),
            }
        )
    return default_voice, voices


def _load_custom_user_voices(filename: str) -> list[dict[str, Any]]:
    path = dt_data_dir() / filename
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        presets = data.get("presets", {}) if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return []
    out: list[dict[str, Any]] = []
    for name, info in presets.items():
        if not isinstance(info, dict):
            continue
        out.append(
            {
                "id": name,
                "name": name,
                "gender": str(info.get("gender") or ""),
                "region": str(info.get("region") or ""),
                "description": str(info.get("description") or ""),
                "custom": True,
            }
        )
    return out


def list_engine_voices(engine_id: str) -> dict[str, Any]:
    """Return ``{voices: [{id, name, gender, region, engine, custom}], default_voice}``."""
    eid = (engine_id or "vieneu-v3-turbo").strip().lower()
    if eid in ("vieneu-v3-turbo", "vieneu-v3-d3"):
        default_voice, base = _load_json_presets("voices_v3_turbo.json")
        custom = _load_custom_user_voices("voices_v3_turbo.json")
        seen = {v["id"] for v in base}
        merged = [
            {
                "id": v["id"],
                "name": v["name"],
                "gender": v["gender"],
                "region": v["region"],
                "engine": eid,
                "custom": v["custom"],
            }
            for v in base
        ]
        for cv in custom:
            if cv["id"] not in seen:
                merged.append(
                    {
                        "id": cv["id"],
                        "name": cv["name"],
                        "gender": cv["gender"],
                        "region": cv["region"],
                        "engine": eid,
                        "custom": True,
                    }
                )
        return {"voices": merged, "default_voice": default_voice or (merged[0]["id"] if merged else "")}

    if eid == "vieneu-v3-nano":
        default_voice, base = _load_json_presets("voices_v3_nano.json")
        custom = _load_custom_user_voices("voices_v3_nano.json")
        seen = {v["id"] for v in base}
        merged = [
            {
                "id": v["id"],
                "name": v["name"],
                "gender": v["gender"],
                "region": v["region"],
                "engine": eid,
                "custom": v["custom"],
            }
            for v in base
        ]
        for cv in custom:
            if cv["id"] not in seen:
                merged.append(
                    {
                        "id": cv["id"],
                        "name": cv["name"],
                        "gender": cv["gender"],
                        "region": cv["region"],
                        "engine": eid,
                        "custom": True,
                    }
                )
        return {"voices": merged, "default_voice": default_voice or (merged[0]["id"] if merged else "")}

    if eid == "bambu-breeze":
        voices = [{**v, "engine": eid, "custom": False} for v in _BAMBU_VOICE_CATALOG]
        return {"voices": voices, "default_voice": voices[0]["id"]}

    if eid == "zerotts":
        voices = [{**v, "engine": eid, "custom": False} for v in _ZEROTTS_VOICE_CATALOG]
        return {"voices": voices, "default_voice": voices[0]["id"]}

    if eid == "vieneu-cloud-v4":
        voices = [
            {
                "id": "Hải Đăng",
                "name": "Hải Đăng (Cloud v4)",
                "gender": "male",
                "region": "Bắc",
                "engine": eid,
                "custom": False,
            }
        ]
        return {"voices": voices, "default_voice": "Hải Đăng"}

    return {"voices": [], "default_voice": ""}


_TURBO_DEFAULT, _TURBO_VOICES = _load_json_presets("voices_v3_turbo.json")
_NANO_DEFAULT, _NANO_VOICES = _load_json_presets("voices_v3_nano.json")


class _DTVietnameseBackend(TTSBackend):
    """Common base for DT Voice Studio Vietnamese TTSBackend adapters."""

    language_display_names = {"vi": "Vietnamese", "en": "English"}
    catalogue_language_codes = ("vi", "en")
    supports_voice_design = False
    supports_emotion = False
    instruct_directs_delivery = True
    instruct_vocabulary = "freeform"
    supports_num_step = False
    supports_guidance_scale = False
    honours_speed = True
    handles_own_chunking = True
    gpu_compat = ("cpu", "cuda")
    min_vram_gb = 0.0

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._engine: Any = None

    def is_loaded(self) -> bool:
        return self._engine is not None

    def unload(self) -> None:
        with self._lock:
            eng = self._engine
            self._engine = None
        if eng is not None and hasattr(eng, "close"):
            try:
                eng.close()
            except Exception:
                pass

    @property
    def supported_languages(self) -> list[str]:
        return ["vi", "en"]

    @classmethod
    def active_preset_voices(cls) -> list[str]:
        """Return built-in plus user-cloned DT preset voices dynamically."""
        info = list_engine_voices(getattr(cls, "id", ""))
        voices = [str(v["id"]) for v in (info.get("voices") or []) if v.get("id")]
        return voices or list(getattr(cls, "PRESET_VOICES", ()))

    def _resolve_voice_arg(self, voice: Optional[str], ref_audio: Optional[str]) -> Optional[str]:
        if ref_audio:
            return None
        if voice and str(voice).strip():
            return str(voice).strip()
        opts = get_options()
        active = str(opts.get("active_voice_id") or "").strip()
        presets = self.active_preset_voices()
        if active and (not presets or active in presets):
            return active
        return getattr(self, "DEFAULT_VOICE", None)

    def _synthesize_chunk(
        self,
        chunk_text: str,
        *,
        voice: Optional[str],
        ref_audio: Optional[str],
        temperature: float,
        phoneme_dict: dict[str, str],
        extras: dict[str, Any],
    ) -> np.ndarray:
        raise NotImplementedError

    def generate(
        self,
        text: str,
        *,
        ref_audio: Optional[str] = None,
        ref_text: Optional[str] = None,
        instruct: Optional[str] = None,
        language: Optional[str] = None,
        duration: Optional[float] = None,
        description: Optional[str] = None,
        num_step: Optional[int] = None,
        guidance_scale: Optional[float] = None,
        speed: float = 1.0,
        **extras: Any,
    ):
        self._check_language(language)
        if not text or not str(text).strip():
            raise TTSInputError("Text to synthesize cannot be empty.")
        if ref_audio and not self.supports_cloning:
            raise TTSInputError(
                f"Engine {self.display_name} does not support voice cloning with reference audio."
            )

        call_extras = dict(extras)
        if num_step is not None and "steps" not in call_extras:
            call_extras["steps"] = int(num_step)
        if guidance_scale is not None and "cfg" not in call_extras:
            call_extras["cfg"] = float(guidance_scale)

        self._ensure_loaded()
        voice = self._resolve_voice_arg(call_extras.get("voice"), ref_audio)
        temperature = float(call_extras.get("temperature", 0.8))
        math_mode = call_extras.get("math_mode")
        content_guard = call_extras.get("content_guard")
        denoise_output = call_extras.get("denoise_output")
        phoneme_dict = current_phoneme_dict()
        synth_text = str(text)
        if instruct and str(instruct).strip():
            from dt_core.vieneu_utils.expression_tags import VOICE_STYLES, resolve_style_id

            raw_inst = str(instruct).strip()
            for candidate in (raw_inst, raw_inst.strip("[]").strip()):
                sid = resolve_style_id(candidate)
                if sid and sid in VOICE_STYLES:
                    tag = VOICE_STYLES[sid]["tag"]
                    if not synth_text.lstrip().startswith("["):
                        synth_text = f"{tag} {synth_text}"
                    break

        with self._lock:
            wav = synthesize_with_dt_pipeline(
                synth_text,
                lambda chunk: self._synthesize_chunk(
                    chunk,
                    voice=voice,
                    ref_audio=ref_audio,
                    temperature=temperature,
                    phoneme_dict=phoneme_dict,
                    extras=call_extras,
                ),
                self.sample_rate,
                speed=float(speed or 1.0),
                math_mode=math_mode,
                content_guard=content_guard,
                denoise_output=denoise_output,
            )
        if wav.size == 0:
            raise TTSInputError("Synthesis produced empty audio.")
        return _to_output_tensor(wav)


class VieNeuV3TurboBackend(_DTVietnameseBackend):
    """VieNeu-TTS v3 Turbo — 48 kHz Vietnamese TTS with 25 presets + instant cloning."""

    id = "vieneu-v3-turbo"
    display_name = "VieNeu-TTS v3 Turbo (Tiếng Việt 48kHz)"
    _DEFAULT_SAMPLE_RATE = 48_000
    _BACKBONE_REPO = model_catalog.V3_REPO
    PRESET_VOICES = tuple(v["id"] for v in _TURBO_VOICES)
    DEFAULT_VOICE = _TURBO_DEFAULT or "Hải Đăng"
    supports_cloning = True
    inline_tags = ("[cười]", "[thở dài]", "[hắng giọng]")
    applies_own_mastering = True

    @property
    def sample_rate(self) -> int:
        return 48_000

    @classmethod
    def is_available(cls) -> tuple[bool, str]:
        missing = [pkg for pkg in ("onnxruntime", "sea_g2p", "soxr") if not _has_package(pkg)]
        if missing:
            return False, f"Missing required package(s): {', '.join(missing)}"
        return True, "ready"

    def _ensure_loaded(self) -> None:
        with self._lock:
            if self._engine is not None:
                return
            from dt_core.vieneu.v3turbo import V3TurboVieNeuTTS

            local_snap = find_cached_snapshot(self._BACKBONE_REPO)
            moss_pt_snap = find_cached_snapshot("OpenMOSS-Team/MOSS-Audio-Tokenizer-Nano")
            kwargs: dict[str, Any] = {
                "backbone_repo": str(local_snap) if local_snap else self._BACKBONE_REPO,
                "backend": "auto",
            }
            # Keep the canonical HF repo id for moss_tokenizer so
            # moss_trust_remote_code() stays strict; point moss_cache_dir at the
            # cache root that holds the local snapshot instead.
            if moss_pt_snap and len(moss_pt_snap.parents) >= 3:
                kwargs["moss_cache_dir"] = str(moss_pt_snap.parents[2])
            if local_snap:
                if (local_snap / "onnx_update").is_dir():
                    kwargs["onnx_dir"] = str(local_snap / "onnx_update")
                elif (local_snap / "onnx_int8").is_dir():
                    kwargs["precision"] = "int8"
                    kwargs["onnx_dir"] = str(local_snap / "onnx_int8")
            engine = V3TurboVieNeuTTS(**kwargs)
            extra_voices = dt_data_dir() / "voices_v3_turbo.json"
            if extra_voices.is_file() and hasattr(engine, "load_extra_voices"):
                try:
                    engine.load_extra_voices(extra_voices)
                except Exception:
                    pass
            self._engine = engine

    def _synthesize_chunk(
        self,
        chunk_text: str,
        *,
        voice: Optional[str],
        ref_audio: Optional[str],
        temperature: float,
        phoneme_dict: dict[str, str],
        extras: dict[str, Any],
    ) -> np.ndarray:
        return self._engine.infer(
            chunk_text,
            ref_audio=ref_audio,
            voice=voice,
            temperature=temperature,
            phoneme_dict=phoneme_dict or None,
            math_mode=False,
            apply_watermark=False,
        )


class VieNeuV3D3Backend(VieNeuV3TurboBackend):
    """VieNeu-TTS v3 Turbo d3 — enhanced Vietnamese fine-tune (Blaze AI, Apache-2.0)."""

    id = "vieneu-v3-d3"
    display_name = "VieNeu-TTS v3 Turbo d3 (Tiếng Việt)"
    _BACKBONE_REPO = model_catalog.D3_REPO


class VieNeuV3NanoBackend(_DTVietnameseBackend):
    """VieNeu-TTS v3 Nano — lightweight 24 kHz ONNX Vietnamese TTS (11 presets + cloning)."""

    id = "vieneu-v3-nano"
    display_name = "VieNeu-TTS v3 Nano (Nhẹ 24kHz)"
    _DEFAULT_SAMPLE_RATE = 24_000
    PRESET_VOICES = tuple(v["id"] for v in _NANO_VOICES)
    DEFAULT_VOICE = _NANO_DEFAULT or "Minh Quân"
    supports_cloning = True
    supports_num_step = True
    supports_guidance_scale = True
    num_step_range = (2, 50)
    gpu_compat = ("cpu",)

    @property
    def sample_rate(self) -> int:
        return 24_000

    @classmethod
    def is_available(cls) -> tuple[bool, str]:
        missing = [pkg for pkg in ("onnxruntime", "sea_g2p", "soxr") if not _has_package(pkg)]
        if missing:
            return False, f"Missing required package(s): {', '.join(missing)}"
        return True, "ready"

    def _ensure_loaded(self) -> None:
        with self._lock:
            if self._engine is not None:
                return
            from dt_core.vieneu.v3nano import V3NanoVieNeuTTS

            opts = get_options()
            local_snap = find_cached_snapshot(
                model_catalog.NANO_REPO,
                required_files=("text_encoder.onnx", "codec_decoder.onnx", "config.json"),
            )
            engine = V3NanoVieNeuTTS(
                backbone_repo=model_catalog.NANO_REPO,
                onnx_dir=str(local_snap) if local_snap else None,
                steps=int(opts.get("nano_steps", 10)),
                cfg=float(opts.get("nano_cfg", 2.0)),
            )
            extra_voices = dt_data_dir() / "voices_v3_nano.json"
            if extra_voices.is_file():
                try:
                    engine.load_extra_voices(extra_voices)
                except Exception:
                    pass
            self._engine = engine

    def _synthesize_chunk(
        self,
        chunk_text: str,
        *,
        voice: Optional[str],
        ref_audio: Optional[str],
        temperature: float,
        phoneme_dict: dict[str, str],
        extras: dict[str, Any],
    ) -> np.ndarray:
        opts = get_options()
        steps = int(extras.get("steps") or opts.get("nano_steps", 10))
        cfg = float(extras.get("cfg") if extras.get("cfg") is not None else opts.get("nano_cfg", 2.0))
        sway = float(extras.get("sway") if extras.get("sway") is not None else opts.get("nano_sway", -0.5))
        return self._engine.infer(
            chunk_text,
            ref_audio=ref_audio,
            voice=voice,
            steps=steps,
            cfg=cfg,
            sway=sway,
            phoneme_dict=phoneme_dict or None,
            math_mode=False,
            apply_watermark=False,
        )


class BambuBreezeBackend(_DTVietnameseBackend):
    """Bambu Breeze — 10 Vietnamese voices at 24 kHz (Kokoro-82M Vietnamese fine-tune)."""

    id = "bambu-breeze"
    display_name = "Bambu Breeze (10 giọng Việt)"
    _DEFAULT_SAMPLE_RATE = 24_000
    PRESET_VOICES = tuple(v["id"] for v in _BAMBU_VOICE_CATALOG)
    DEFAULT_VOICE = _BAMBU_VOICE_CATALOG[0]["id"]
    supports_cloning = False

    @property
    def sample_rate(self) -> int:
        return 24_000

    @classmethod
    def is_available(cls) -> tuple[bool, str]:
        missing = [pkg for pkg in ("onnxruntime", "sea_g2p") if not _has_package(pkg)]
        if missing:
            return False, f"Missing required package(s): {', '.join(missing)}"
        return True, "ready"

    def _ensure_loaded(self) -> None:
        with self._lock:
            if self._engine is not None:
                return
            from dt_core.bambu_engine import BambuTTS

            snap = find_cached_snapshot(
                model_catalog.BAMBU_REPO,
                required_files=("onnx/bambu_bert.onnx", "onnx/bambu_synth.onnx", "voices/voices.json"),
                revision=model_catalog.BAMBU_REVISION,
            )
            if snap is None:
                from huggingface_hub import snapshot_download

                snap = Path(
                    snapshot_download(
                        repo_id=model_catalog.BAMBU_REPO,
                        revision=model_catalog.BAMBU_REVISION,
                        allow_patterns=list(model_catalog.BAMBU_ONNX_FILES),
                        cache_dir=str(preferred_hf_cache_dir()),
                    )
                )
            self._engine = BambuTTS(snap)

    def _synthesize_chunk(
        self,
        chunk_text: str,
        *,
        voice: Optional[str],
        ref_audio: Optional[str],
        temperature: float,
        phoneme_dict: dict[str, str],
        extras: dict[str, Any],
    ) -> np.ndarray:
        return self._engine.infer(chunk_text, voice=voice)


class ZeroTTSBackend(_DTVietnameseBackend):
    """ZeroTTS int8 — 8 Vietnamese voices at 48 kHz using MOSS ONNX codec."""

    id = "zerotts"
    display_name = "ZeroTTS (8 giọng Việt 48kHz)"
    _DEFAULT_SAMPLE_RATE = 48_000
    PRESET_VOICES = tuple(v["id"] for v in _ZEROTTS_VOICE_CATALOG)
    DEFAULT_VOICE = _ZEROTTS_VOICE_CATALOG[0]["id"]
    supports_cloning = False
    applies_own_mastering = True
    gpu_compat = ("cpu",)

    @property
    def sample_rate(self) -> int:
        return 48_000

    @classmethod
    def is_available(cls) -> tuple[bool, str]:
        missing = [pkg for pkg in ("onnxruntime", "tokenizers") if not _has_package(pkg)]
        if missing:
            return False, f"Missing required package(s): {', '.join(missing)}"
        return True, "ready"

    def _ensure_loaded(self) -> None:
        with self._lock:
            if self._engine is not None:
                return
            from dt_core.zerotts_engine import ZeroTTS

            cache_dir = str(preferred_hf_cache_dir())
            snap = find_cached_snapshot(
                model_catalog.ZEROTTS_REPO,
                required_files=("onnx/text_encoder.onnx", "config.json", "tokenizer.json"),
                revision=model_catalog.ZEROTTS_REVISION,
            )
            if snap is None:
                from huggingface_hub import snapshot_download

                snap = Path(
                    snapshot_download(
                        repo_id=model_catalog.ZEROTTS_REPO,
                        revision=model_catalog.ZEROTTS_REVISION,
                        allow_patterns=list(model_catalog.ZEROTTS_FILES),
                        cache_dir=cache_dir,
                    )
                )
            codec_snap = find_cached_snapshot(
                model_catalog.CODEC_REPO,
                required_files=("moss_audio_tokenizer_decode_step.onnx", "codec_browser_onnx_meta.json"),
            )
            if codec_snap is None:
                from huggingface_hub import snapshot_download

                codec_snap = Path(
                    snapshot_download(
                        repo_id=model_catalog.CODEC_REPO,
                        allow_patterns=list(model_catalog.ZEROTTS_CODEC_FILES),
                        cache_dir=cache_dir,
                    )
                )
            self._engine = ZeroTTS(snap, codec_snap)

    def _synthesize_chunk(
        self,
        chunk_text: str,
        *,
        voice: Optional[str],
        ref_audio: Optional[str],
        temperature: float,
        phoneme_dict: dict[str, str],
        extras: dict[str, Any],
    ) -> np.ndarray:
        return self._engine.infer(chunk_text, voice=voice, temperature=temperature)


class VieNeuCloudV4Backend(_DTVietnameseBackend):
    """Opt-in VieNeu Cloud API v4 backend (off by default until user saves API key)."""

    id = "vieneu-cloud-v4"
    display_name = "VieNeu Cloud v4 (API)"
    _DEFAULT_SAMPLE_RATE = 48_000
    PRESET_VOICES = ("Hải Đăng",)
    DEFAULT_VOICE = "Hải Đăng"
    supports_cloning = False
    applies_own_mastering = True
    gpu_compat = ("cpu",)

    @property
    def sample_rate(self) -> int:
        if self._engine is not None:
            return int(getattr(self._engine, "sample_rate", 48_000))
        return 48_000

    @classmethod
    def is_available(cls) -> tuple[bool, str]:
        from dt_core import vieneu_cloud

        if not vieneu_cloud.is_configured():
            return False, "VieNeu Cloud API key is not configured (opt-in)."
        return True, "ready"

    def _ensure_loaded(self) -> None:
        with self._lock:
            if self._engine is not None:
                return
            from dt_core.vieneu_cloud import VieNeuCloudEngine

            self._engine = VieNeuCloudEngine.from_saved_settings()

    def _synthesize_chunk(
        self,
        chunk_text: str,
        *,
        voice: Optional[str],
        ref_audio: Optional[str],
        temperature: float,
        phoneme_dict: dict[str, str],
        extras: dict[str, Any],
    ) -> np.ndarray:
        return self._engine.infer(chunk_text, voice=voice)


DT_ENGINE_IDS: tuple[str, ...] = (
    "vieneu-v3-turbo",
    "vieneu-v3-d3",
    "vieneu-v3-nano",
    "bambu-breeze",
    "zerotts",
    "vieneu-cloud-v4",
)
