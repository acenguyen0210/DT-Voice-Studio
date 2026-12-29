"""Integration tests for DT Voice Studio Vietnamese engines, /api/dt/* endpoints,
and hard-disabled Supermetry telemetry & VoiceStudio Cloud Sync.
"""
from __future__ import annotations

import importlib.util
import io
import json
import sys
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf
import yaml
from fastapi import FastAPI
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = str(ROOT / "backend")
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)


@pytest.fixture()
def isolated_dt_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Isolate DT user data and prefs so tests never touch real %LOCALAPPDATA%."""
    dt_dir = tmp_path / "DTVoiceStudio"
    dt_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("DT_DATA_DIR", str(dt_dir))
    monkeypatch.setenv("OMNIVOICE_DATA_DIR", str(tmp_path / "vs_data"))
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    monkeypatch.setenv("HF_HUB_CACHE", str(tmp_path / "empty_hf_cache"))

    from dt_core import lora_trainer, pronunciation_settings

    pronunciation_settings.reset_phoneme_cache()
    pronunciation_settings._cache_key = None
    lora_trainer.reset_state_for_tests()
    return dt_dir


@pytest.fixture()
def client(isolated_dt_env: Path) -> TestClient:
    from api.routers import dt_studio, settings as settings_router

    app = FastAPI()
    app.include_router(dt_studio.router)
    app.include_router(settings_router.router)
    return TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000))


# ── 1. Engine Registration + Lockstep Catalog / Licenses ───────────────────


def test_dt_engines_registered_and_lockstep():
    from engines.dt_vieneu import DT_ENGINE_IDS
    from services import tts_backend

    for eid in DT_ENGINE_IDS:
        assert eid in tts_backend._LAZY_REGISTRY, f"{eid} missing from _LAZY_REGISTRY"
        assert eid in tts_backend._REGISTRY, f"{eid} missing from _REGISTRY"
        assert eid in tts_backend._INSTALL_HINTS, f"{eid} missing from _INSTALL_HINTS"
        assert eid in tts_backend._ENGINE_DOCS, f"{eid} missing from _ENGINE_DOCS"
        doc_path = ROOT / tts_backend._ENGINE_DOCS[eid]
        assert doc_path.is_file(), f"Doc file missing for {eid}: {doc_path}"
        cls = tts_backend.get_backend_class(eid)
        assert cls.id == eid
        assert getattr(cls, "instruct_directs_delivery", False) is True

    # Validate models.yaml <-> model_licenses.json <-> source_model_ids lockstep
    spec = importlib.util.spec_from_file_location(
        "check_model_licenses", ROOT / "scripts" / "check_model_licenses.py"
    )
    checker = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(checker)

    registry = json.loads((ROOT / "backend/config/model_licenses.json").read_text(encoding="utf-8"))
    catalog = yaml.safe_load((ROOT / "backend/config/models.yaml").read_text(encoding="utf-8"))
    errors = checker.validate(registry, catalog, checker.source_model_ids(ROOT))
    assert errors == [], f"Model license lockstep errors: {errors}"

    from services import hf_revisions

    catalog_repos = {m.get("repo_id") for m in catalog["models"]}
    for expected_repo in (
        "pnnbao-ump/VieNeu-TTS-v3-Turbo",
        "cuongyd196/VieNeu-TTS-v3-Turbo-d3",
        "pnnbao-ump/VieNeu-TTS-v3-Nano",
        "Achilles822/bambu-breeze",
        "cuongyd196/ZeroTTS-int8",
        "OpenMOSS-Team/MOSS-Audio-Tokenizer-Nano-ONNX",
        "OpenMOSS-Team/MOSS-Audio-Tokenizer-Nano",
    ):
        assert expected_repo in catalog_repos
        rev = hf_revisions.revision_for(expected_repo)
        assert len(rev) == 40, f"{expected_repo} missing pinned 40-char HF revision"


def test_active_backend_auto_defaults_to_vieneu_when_cached(monkeypatch: pytest.MonkeyPatch):
    from dt_core import paths
    from services import tts_backend

    monkeypatch.delenv("OMNIVOICE_TTS_BACKEND", raising=False)
    monkeypatch.setattr("core.prefs.resolve", lambda *a, **kw: None)
    monkeypatch.setattr(paths, "has_local_vieneu_turbo", lambda: True)
    assert tts_backend.active_backend_id() == "vieneu-v3-turbo"

    monkeypatch.setattr(paths, "has_local_vieneu_turbo", lambda: False)
    assert tts_backend.active_backend_id() == "omnivoice"


def test_dt_preset_voice_in_audiobook_resolver():
    from api.routers import audiobook

    assert audiobook._voice_profile_exists("dt-preset:Hải Đăng") is True
    assert audiobook._voice_profile_exists("dt-preset:   ") is False
    resolved = audiobook._resolve_voice("dt-preset:Hải Đăng")
    assert resolved["preset_voice"] == "Hải Đăng"
    assert resolved["ref_audio"] is None


# ── 2. Engines & Voices API ────────────────────────────────────────────────


def test_dt_engines_and_voices_endpoints(client: TestClient):
    res = client.get("/api/dt/engines")
    assert res.status_code == 200
    body = res.json()
    ids = [e["id"] for e in body["engines"]]
    assert ids == [
        "vieneu-v3-turbo",
        "vieneu-v3-d3",
        "vieneu-v3-nano",
        "bambu-breeze",
        "zerotts",
        "vieneu-cloud-v4",
    ]
    turbo = next(e for e in body["engines"] if e["id"] == "vieneu-v3-turbo")
    assert turbo["available"] is True
    assert turbo["sample_rate"] == 48_000
    assert turbo["voices_count"] == 25

    cloud = next(e for e in body["engines"] if e["id"] == "vieneu-cloud-v4")
    assert cloud["available"] is False  # opt-in, off by default

    # Voices per engine
    v_turbo = client.get("/api/dt/voices?engine=vieneu-v3-turbo")
    assert v_turbo.status_code == 200
    vt = v_turbo.json()
    assert vt["default_voice"] == "Hải Đăng"
    assert len(vt["voices"]) == 25
    assert all({"id", "name", "gender", "region", "engine", "custom"} <= set(v) for v in vt["voices"])

    v_nano = client.get("/api/dt/voices?engine=vieneu-v3-nano").json()
    assert len(v_nano["voices"]) == 11

    v_bambu = client.get("/api/dt/voices?engine=bambu-breeze").json()
    assert len(v_bambu["voices"]) == 10

    v_zero = client.get("/api/dt/voices?engine=zerotts").json()
    assert len(v_zero["voices"]) == 8


# ── 3. SFX & 10 Voice Styles ───────────────────────────────────────────────


def test_dt_sfx_list_preview_upload_delete(client: TestClient):
    res = client.get("/api/dt/sfx")
    assert res.status_code == 200
    data = res.json()
    sfx_ids = {item["id"] for item in data["sfx"]}
    assert "whoosh" in sfx_ids
    assert "ting" in sfx_ids
    assert len(data["sfx"]) >= 10
    assert len(data["styles"]) == 10

    preview = client.get("/api/dt/sfx/whoosh/preview")
    assert preview.status_code == 200
    assert preview.headers["content-type"].startswith("audio/wav")
    assert preview.content[:4] == b"RIFF"
    wav, sr = sf.read(io.BytesIO(preview.content), dtype="float32")
    assert sr == 48_000
    assert len(wav) > 1000

    # Upload custom SFX then delete it
    buf = io.BytesIO()
    sf.write(buf, np.zeros(4800, dtype=np.float32), 48_000, format="WAV")
    up = client.post(
        "/api/dt/sfx/upload",
        files={"file": ("ding_test.wav", buf.getvalue(), "audio/wav")},
        data={"name": "my_custom_ding"},
    )
    assert up.status_code == 200
    uploaded_id = up.json()["sfx"]["id"]
    assert uploaded_id == "my_custom_ding"
    assert client.get(f"/api/dt/sfx/{uploaded_id}/preview").status_code == 200

    deleted = client.delete(f"/api/dt/sfx/{uploaded_id}")
    assert deleted.status_code == 200


# ── 4. Persisted DT Synthesis Options ──────────────────────────────────────


def test_dt_options_roundtrip(client: TestClient):
    initial = client.get("/api/dt/options")
    assert initial.status_code == 200
    assert initial.json()["math_mode"] is False

    updated = client.put(
        "/api/dt/options",
        json={
            "math_mode": True,
            "content_guard": True,
            "denoise_output": True,
            "active_voice_id": "Mai Anh",
            "nano_steps": 14,
            "nano_cfg": 2.5,
            "nano_sway": -0.3,
        },
    )
    assert updated.status_code == 200
    body = updated.json()
    assert body["math_mode"] is True
    assert body["content_guard"] is True
    assert body["denoise_output"] is True
    assert body["active_voice_id"] == "Mai Anh"
    assert body["nano_steps"] == 14
    assert body["nano_cfg"] == pytest.approx(2.5)
    assert body["nano_sway"] == pytest.approx(-0.3)

    reread = client.get("/api/dt/options").json()
    assert reread == body


# ── 5. Vietnamese Pronunciation + Math Mode + IPA ──────────────────────────


def test_dt_pronunciation_math_mode_and_ipa(client: TestClient):
    add = client.post(
        "/api/dt/pronunciation",
        json={"word": "DTVoice", "reading": "đê tê voi xì", "match_case": True},
    )
    assert add.status_code == 200
    words = {e["word"]: e["reading"] for e in add.json()["entries"]}
    assert words["DTVoice"] == "đê tê voi xì"

    test_res = client.post(
        "/api/dt/pronunciation/test",
        json={"text": "DTVoice tính $x^2 + 1 = 0$", "math_mode": True},
    )
    assert test_res.status_code == 200
    tb = test_res.json()
    assert "đê tê voi xì" in tb["output"]
    assert "$" not in tb["output"]
    assert tb["math_applied"] is True
    assert tb["changed"] is True

    # Export XLSX + CSV and re-import
    exp_xlsx = client.get("/api/dt/pronunciation/export?format=xlsx")
    assert exp_xlsx.status_code == 200
    assert exp_xlsx.content[:2] == b"PK"

    exp_csv = client.get("/api/dt/pronunciation/export?format=csv")
    assert exp_csv.status_code == 200
    assert "DTVoice" in exp_csv.text

    imp = client.post(
        "/api/dt/pronunciation/import",
        files={"file": ("dict.xlsx", exp_xlsx.content, "application/octet-stream")},
        data={"merge": "true"},
    )
    assert imp.status_code == 200
    assert imp.json()["imported"] >= 1

    # Delete entry
    dele = client.delete("/api/dt/pronunciation/DTVoice")
    assert dele.status_code == 200
    assert all(e["word"] != "DTVoice" for e in dele.json()["entries"])

    # IPA CRUD
    ipa_add = client.post("/api/dt/ipa", json={"word": "chánh", "phoneme": "tʃˈeɜɲ"})
    assert ipa_add.status_code == 200
    assert any(e["word"] == "chánh" for e in ipa_add.json()["entries"])
    assert client.get("/api/dt/ipa").status_code == 200
    ipa_del = client.delete("/api/dt/ipa/chánh")
    assert ipa_del.status_code == 200
    assert all(e["word"] != "chánh" for e in ipa_del.json()["entries"])


# ── 6. AI Lecture Slide Renderer ───────────────────────────────────────────


def test_dt_lecture_slide_render_and_plan(client: TestClient):
    plan = client.post(
        "/api/dt/lecture/ai-plan",
        json={"topic": "Phương trình bậc hai trong toán học", "slide_count": 3, "use_ai": False},
    )
    assert plan.status_code == 200
    slides = plan.json()["slides"]
    assert len(slides) >= 2

    render = client.post(
        "/api/dt/lecture/slides/render-image",
        json={
            "lecture_title": "Toán học 12",
            "slide": {
                "title": "Định lý Pythagore",
                "text": "Trong tam giác vuông, $a^2 + b^2 = c^2$.",
                "bullets": ["Tam giác vuông có góc 90 độ", "Bình phương cạnh huyền bằng tổng bình phương hai cạnh góc vuông"],
                "formula": "a² + b² = c²",
            },
            "slide_num": 1,
            "total_slides": 3,
            "theme": "teal_studio",
            "aspect_ratio": "16:9",
            "generate_ai_art": False,
        },
    )
    assert render.status_code == 200
    rb = render.json()
    assert rb["preview_url"].startswith("/api/dt/lecture/images/")
    img_res = client.get(rb["preview_url"])
    assert img_res.status_code == 200
    assert img_res.headers["content-type"] == "image/png"
    assert img_res.content[:8] == b"\x89PNG\r\n\x1a\n"


# ── 7. URL Extraction SSRF Rejection ───────────────────────────────────────


@pytest.mark.parametrize(
    "bad_url",
    [
        "http://127.0.0.1:8080/secret",
        "http://localhost/admin",
        "http://169.254.169.254/latest/meta-data/",
        "file:///C:/Windows/System32/drivers/etc/hosts",
    ],
)
def test_dt_url_extract_rejects_ssrf(client: TestClient, bad_url: str):
    res = client.post("/api/dt/url/extract", json={"url": bad_url})
    assert res.status_code == 400


# ── 8. Denoise Status, LoRA Status, Cloud Settings, Custom Models ──────────


def test_dt_denoise_lora_cloud_and_custom_models(client: TestClient, tmp_path: Path):
    ds = client.get("/api/dt/denoise/status")
    assert ds.status_code == 200
    assert ds.json()["sample_rate"] == 44_100
    assert ds.json()["onnxruntime_installed"] is True

    ls = client.get("/api/dt/lora/status")
    assert ls.status_code == 200
    assert ls.json()["job"]["state"] == "idle"

    cs = client.get("/api/dt/cloud/settings")
    assert cs.status_code == 200
    assert cs.json()["has_api_key"] is False
    saved = client.put(
        "/api/dt/cloud/settings",
        json={"api_key": "vn_test_secret_123456", "base_url": "https://api.vieneu.io/api/v1"},
    )
    assert saved.status_code == 200
    assert saved.json()["has_api_key"] is True
    assert "vn_test_secret_123456" not in saved.json()["api_key_masked"]

    # Custom model CRUD
    model_dir = tmp_path / "my_lora_ckpt"
    model_dir.mkdir()
    (model_dir / "config.json").write_text("{}", encoding="utf-8")
    cm = client.post(
        "/api/dt/custom-models",
        json={"name": "Giọng Test LoRA", "source": str(model_dir), "source_type": "local"},
    )
    assert cm.status_code == 200
    slug = cm.json()["model"]["slug"]
    assert any(m["slug"] == slug for m in client.get("/api/dt/custom-models").json()["models"])
    assert client.delete(f"/api/dt/custom-models/{slug}").status_code == 200
    assert client.get("/api/dt/custom-models").json()["models"] == []


# ── 9. DT Vietnamese Synthesis Pipeline (Styles + SFX + Pause + Math) ──────


def test_dt_synthesis_pipeline_styles_sfx_pause_math(isolated_dt_env: Path):
    from dt_core.synthesis_options import synthesize_with_dt_pipeline

    spoken_chunks: list[str] = []

    def fake_synth(chunk: str) -> np.ndarray:
        spoken_chunks.append(chunk)
        return np.full(4800, 0.2, dtype=np.float32)

    audio = synthesize_with_dt_pipeline(
        "[vui vẻ] Xin chào $x^2$ [sfx:whoosh] [nghỉ 0.2s] tạm biệt.",
        fake_synth,
        48_000,
        math_mode=True,
        denoise_output=False,
    )
    assert audio.dtype == np.float32
    assert len(audio) > 4800 * 2 + 9000  # 2 speech chunks + whoosh sfx + 0.2s pause
    assert all("$" not in c for c in spoken_chunks)


# ── 10. Supermetry Analytics & VoiceStudio Cloud Sync Hard-Disabled ────────


def test_analytics_diagnostics_and_cloud_sync_hard_disabled(client: TestClient):
    from core import analytics, analytics_transport, diagnostic_app_transport

    # Core analytics disabled even if caller tries to opt in
    analytics.set_opted_in(True)
    assert analytics.token_configured() is False
    assert analytics.enabled() is False
    assert analytics.user_opted_in() is False
    assert analytics.capture("test_event", {"feature": "tts"}) is False
    assert analytics.capture_from_ui("click", {"feature": "tts"}) is False

    # Transports are inert no-ops
    t = analytics_transport.SupermetryTransport(
        {"site": "abc123", "host": "https://app.supermetry.com", "appUrl": "https://app.invalid"},
        lambda: True,
    )
    assert t.capture("test_event", {}) is False
    assert diagnostic_app_transport.app_destination() == {}
    dt = diagnostic_app_transport.AppDiagnosticTransport({"host": "https://app.supermetry.com"}, lambda: True)
    assert dt.capture("diagnostic_report", {}) is False

    # Settings endpoints report available: false and refuse opt-in
    assert client.get("/api/settings/analytics").json()["available"] is False
    put_a = client.put("/api/settings/analytics", json={"enabled": True}).json()
    assert put_a["available"] is False
    assert put_a["enabled"] is False
    assert client.post("/api/settings/analytics/event", json={"event": "ping"}).json() == {"sent": False}

    assert client.get("/api/settings/diagnostics").json()["available"] is False
    assert client.get("/api/settings/diagnostics").json()["enabled"] is False

    # backend/main.py no longer registers cloud_sync or imports services.cloud_account, and mounts dt_studio
    main_src = (ROOT / "backend" / "main.py").read_text(encoding="utf-8")
    assert 'importlib.import_module("services.cloud_account")' not in main_src
    assert "from api.routers import cloud_sync" not in main_src
    assert "from api.routers import dt_studio" in main_src


# ── 11. Smooth Audio Quality Regressions (No Double-Chunk / Emulated BF16 / Click) ──


def test_dt_engines_opt_out_of_outer_crossfade_chunking():
    import torch
    from api.routers.generation import _run_backend_inference
    from engines.dt_vieneu import DT_ENGINE_IDS
    from services import tts_backend

    for eid in DT_ENGINE_IDS:
        cls = tts_backend.get_backend_class(eid)
        assert getattr(cls, "handles_own_chunking", False) is True

    calls: list[str] = []

    class _FakeOwnChunkBackend(tts_backend.TTSBackend):
        id = "fake-dt-own-chunk"
        sample_rate = 48_000
        applies_own_mastering = True
        handles_own_chunking = True

        @classmethod
        def is_available(cls):
            return True, "ready"

        @property
        def supported_languages(self):
            return ["vi"]

        def generate(self, text, **kwargs):
            calls.append(text)
            return torch.full((1, 4800), 0.1, dtype=torch.float32)

    long_vi = "\n\n".join(
        [f"Câu thứ {i} trong đoạn văn dài tiếng Việt dùng để kiểm tra không cắt chồng chéo." for i in range(40)]
    )
    assert len(long_vi) > 2000
    out = _run_backend_inference(
        _FakeOwnChunkBackend(),
        long_vi,
        "vi",
        None,
        None,
        None,
        None,
        16,
        2.0,
        1.0,
        True,
        True,
        42,
        effect_preset="raw",
        max_chunk_chars=800,
        crossfade_ms=50,
    )
    assert len(calls) == 1, f"Expected single pass without outer 800-char slicing, got {len(calls)} calls"
    assert out.shape[-1] == 4800


def test_dt_pipeline_long_blocks_use_natural_gap_and_pause_aliases(isolated_dt_env: Path):
    from dt_core.synthesis_options import synthesize_with_dt_pipeline
    from dt_core.vieneu_utils.core_utils import join_audio_chunks
    from dt_core.vieneu_utils.expression_tags import parse_expression_segments
    from dt_core.vieneu_utils.pause_tags import split_pauses

    # [Ngừng 3 giây] / [ngung 2s] parsed as pauses, never spoken aloud
    assert split_pauses("Đầu câu. [Ngừng 3 giây] Cuối câu.") == [("Đầu câu.", 3.0), ("Cuối câu.", 0.0)]
    events = parse_expression_segments("[vui vẻ] Xin chào [Ngừng 2 giây] bạn.")
    assert any(ev.get("kind") == "pause" and ev.get("seconds") == pytest.approx(2.0) for ev in events)

    # join_audio_chunks micro-fades edges bordering digital zero padding
    sr = 48_000
    a = np.full(sr // 2, 0.25, dtype=np.float32)
    b = np.full(sr // 2, 0.25, dtype=np.float32)
    joined = join_audio_chunks([a, b], sr, silence_ps=[0.5])
    # Edge directly before zeros should taper to 0 instead of stepping from 0.25 -> 0
    assert abs(float(joined[len(a) - 1])) < 0.01
    assert abs(float(joined[len(a) + int(0.5 * sr)])) < 0.01
    # Original input arrays must not be mutated in place
    assert float(a[-1]) == pytest.approx(0.25)
    assert float(b[0]) == pytest.approx(0.25)

    # Long text (>3000 chars) splits into bounded blocks with natural gap padding (no overlap)
    long_text = "\n\n".join(
        [f"Đoạn văn số {i} có đủ độ dài để kiểm tra việc chia khối tự nhiên không trộn đè." for i in range(70)]
    )
    block_calls: list[str] = []

    def fake_synth(chunk: str) -> np.ndarray:
        block_calls.append(chunk)
        return np.full(4800, 0.15, dtype=np.float32)

    out = synthesize_with_dt_pipeline(long_text, fake_synth, sr, denoise_output=False)
    assert len(block_calls) >= 2
    # Total length includes the synthesized blocks PLUS natural gap silence between them
    assert len(out) > len(block_calls) * 4800


def test_v3_turbo_skips_emulated_bf16_on_turing_gpu(monkeypatch: pytest.MonkeyPatch):
    import torch
    from dt_core.vieneu._v3_turbo_engine.inference_v3_turbo import VieNeuTTSv3Turbo, moss_trust_remote_code

    # Security invariant: canonical HF repo id is trusted, local snapshot paths are not
    assert moss_trust_remote_code("OpenMOSS-Team/MOSS-Audio-Tokenizer-Nano") is True
    assert moss_trust_remote_code("C:/local/hf_cache/models--OpenMOSS-Team--MOSS-Audio-Tokenizer-Nano") is False

    # Turing (sm_75) with PyTorch bf16 emulation must resolve to float32, not bfloat16
    monkeypatch.setattr(torch.cuda, "is_available", lambda: True)
    monkeypatch.setattr(torch.cuda, "get_device_capability", lambda *a, **kw: (7, 5))
    monkeypatch.setattr(torch.cuda, "is_bf16_supported", lambda including_emulation=True: bool(including_emulation))
    assert VieNeuTTSv3Turbo._cuda_native_bf16_supported() is False

    inst = object.__new__(VieNeuTTSv3Turbo)
    inst.device = torch.device("cuda")
    assert inst._resolve_dtype("auto") == torch.float32

    # Ampere+ (sm_86) with native bf16 resolves to bfloat16
    monkeypatch.setattr(torch.cuda, "get_device_capability", lambda *a, **kw: (8, 6))
    monkeypatch.setattr(torch.cuda, "is_bf16_supported", lambda including_emulation=True: True)
    assert VieNeuTTSv3Turbo._cuda_native_bf16_supported() is True
    assert inst._resolve_dtype("auto") == torch.bfloat16


# ── 12. Audit Fixes + Upgraded AI Lecture Video Studio (Hybrid Layouts, Ken Burns, xfade, BGM Ducking) ──


def test_audit_fixes_audiobook_dt_preset_and_engine_eviction(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    from api.routers import audiobook
    from services import tts_backend

    # _resolve_default_language returns Vietnamese for dt-preset: voices
    assert audiobook._resolve_default_language(None, "dt-preset:Hải Đăng") == "Vietnamese"
    assert audiobook._resolve_default_language("Auto", "dt-preset:Mai Anh") == "Vietnamese"
    assert audiobook._resolve_default_language("English", "dt-preset:Hải Đăng") == "English"

    # Switching engine via PUT /api/dt/engines/active unloads stale resident engine instances
    unloaded: list[str] = []

    class _FakeOldEngine:
        id = "fake-old-engine"

        def unload(self):
            unloaded.append(self.id)

    monkeypatch.setattr("core.prefs.set_", lambda *a, **kw: None)
    monkeypatch.setattr(tts_backend, "active_backend_id", lambda: "vieneu-v3-nano")
    with tts_backend._ENGINE_CACHE_LOCK:
        tts_backend._ENGINE_INSTANCES[_FakeOldEngine] = _FakeOldEngine()
    try:
        res = client.put("/api/dt/engines/active", json={"engine_id": "vieneu-v3-turbo"})
        assert res.status_code == 200
        assert "fake-old-engine" in unloaded
    finally:
        with tts_backend._ENGINE_CACHE_LOCK:
            tts_backend._ENGINE_INSTANCES.pop(_FakeOldEngine, None)


def test_lecture_script_to_scenes_layouts_subtitles_and_ai_art(
    client: TestClient, isolated_dt_env: Path, monkeypatch: pytest.MonkeyPatch
):
    from PIL import Image
    from dt_core import lecture

    # 1. Script-to-scenes offline preserves 100% of narration text & outputs hybrid layouts + motion + prompts
    script = (
        "Có những đêm tôi ngồi một mình trước màn hình máy tính và nghĩ về công việc kỹ sư.\n\n"
        "Mỗi hệ thống điện mặt trời đều đòi hỏi tính toán chính xác tải trọng gió và an toàn cháy.\n\n"
        "Công thức cơ bản $P = U \\cdot I$ giúp ước lượng nhanh công suất trên từng nhánh dây.\n\n"
        "Và cuối cùng, công nghệ AI giúp kỹ sư làm việc nhanh và chắc chắn hơn rất nhiều."
    )
    res = client.post(
        "/api/dt/lecture/script-to-scenes",
        json={"script": script, "target_scenes": 4, "default_style": "hybrid", "use_ai": False},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["source"] == "offline"
    slides = body["slides"]
    assert len(slides) >= 2
    combined = " ".join(s["text"] for s in slides)
    for needle in ("màn hình máy tính", "điện mặt trời", "P = U", "công nghệ AI"):
        assert needle in combined
    for s in slides:
        assert s["layout"] in ("slide", "full_image", "split", "quote")
        assert s["motion"] in ("zoom_in", "zoom_out", "pan_left", "pan_right", "static")
        assert s["image_prompt"]

    # 2. Render all 4 layouts at 16:9 and 9:16
    for lay in ("full_image", "split", "slide", "quote"):
        for ar, exp_size in (("16:9", (1920, 1080)), ("9:16", (1080, 1920))):
            r = client.post(
                "/api/dt/lecture/slides/render-image",
                json={
                    "lecture_title": "Anh Kỹ Sư AI — Solar & LLM",
                    "slide": {
                        "index": 0,
                        "title": f"Cảnh mẫu {lay}",
                        "bullets": ["Ý chính một", "Ý chính hai"],
                        "formula": "E = mc^2" if lay == "slide" else "",
                        "text": "Nội dung thuyết minh tiếng Việt mẫu.",
                        "layout": lay,
                        "motion": "zoom_in",
                    },
                    "slide_num": 1,
                    "total_slides": 4,
                    "theme": "tech_dark",
                    "aspect_ratio": ar,
                },
            )
            assert r.status_code == 200
            img_res = client.get(r.json()["preview_url"])
            assert img_res.status_code == 200
            im = Image.open(io.BytesIO(img_res.content))
            assert im.size == exp_size

    # 3. Sentence-level subtitles strip non-spoken tags & break long narration into multiple short cues
    cues = lecture._build_scene_cues(
        "[trầm ấm] Xin chào các bạn [cười], hôm nay chúng ta cùng tìm hiểu về AI trong kỹ thuật. [ngừng 2s] Hãy bắt đầu ngay từ nền tảng cơ bản nhất!",
        0.0,
        8.0,
        aspect_ratio="16:9",
    )
    assert len(cues) >= 2
    full_sub = " ".join(c.text for c in cues)
    assert "[cười]" not in full_sub and "[ngừng" not in full_sub and "[trầm ấm]" not in full_sub
    assert cues[0].start == pytest.approx(0.0)
    assert cues[-1].end == pytest.approx(8.0)

    # 4. AI image generation supports Google Gemini Imagen (:predict) & Gemini Native Image (:generateContent)
    import base64

    buf = io.BytesIO()
    Image.new("RGB", (64, 64), (20, 184, 166)).save(buf, format="PNG")
    tiny_png_b64 = base64.b64encode(buf.getvalue()).decode("ascii")

    class _FakeResp:
        def __init__(self, payload: dict):
            self._data = json.dumps(payload).encode("utf-8")

        def read(self, *_a):
            return self._data

        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

    seen_urls: list[str] = []

    def _fake_urlopen(req, timeout=60):
        url = req.full_url if hasattr(req, "full_url") else str(req)
        seen_urls.append(url)
        if ":predict" in url:
            return _FakeResp({"predictions": [{"bytesBase64Encoded": tiny_png_b64}]})
        return _FakeResp({"candidates": [{"content": {"parts": [{"inlineData": {"data": tiny_png_b64}}]}}]})

    monkeypatch.setattr("urllib.request.urlopen", _fake_urlopen)
    out_img1 = isolated_dt_env / "imagen_test.png"
    assert lecture._generate_ai_illustration(
        "Solar roof blueprint",
        {"provider": "gemini", "api_key": "test-key", "image_model": "imagen-3.0-generate-002"},
        out_img1,
        aspect_ratio="16:9",
    ) is True
    assert out_img1.is_file() and ":predict" in seen_urls[-1]

    out_img2 = isolated_dt_env / "gemini_native_test.png"
    assert lecture._generate_ai_illustration(
        "AI workflow diagram",
        {"provider": "gemini", "api_key": "test-key", "image_model": "gemini-2.5-flash-image"},
        out_img2,
        aspect_ratio="9:16",
    ) is True
    assert out_img2.is_file() and ":generateContent" in seen_urls[-1]


def test_lecture_video_end_to_end_ken_burns_xfade_subtitles_bgm_and_watermark(
    client: TestClient, isolated_dt_env: Path, monkeypatch: pytest.MonkeyPatch
):
    from dt_core import lecture

    marked_contexts: list[str] = []

    class _FakeLectureBackend:
        sample_rate = 24_000

        def generate(self, text, **kwargs):
            # 1.4s clean sine tone per scene
            t = np.linspace(0, 1.4, int(24_000 * 1.4), endpoint=False, dtype=np.float32)
            return (0.2 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)

    monkeypatch.setattr(
        lecture,
        "_resolve_lecture_backend",
        lambda eid, vid: (_FakeLectureBackend(), eid or "vieneu-v3-turbo", vid or "Hải Đăng"),
    )

    def _spy_mark(wav: np.ndarray, sr: int, context: str) -> np.ndarray:
        marked_contexts.append(context)
        return wav

    monkeypatch.setattr(lecture, "_mark_lecture_audio", _spy_mark)

    # 1. Single-scene audio preview
    prev = client.post(
        "/api/dt/lecture/slides/preview-audio",
        json={"text": "Xin chào các bạn.", "engine_id": "vieneu-v3-turbo", "voice_id": "Hải Đăng"},
    )
    assert prev.status_code == 200
    assert prev.json()["duration_seconds"] > 1.0
    assert "dt_lecture.preview_audio" in marked_contexts
    assert client.get(prev.json()["audio_url"]).status_code == 200

    # 2. Upload custom BGM WAV
    bgm_buf = io.BytesIO()
    t_bgm = np.linspace(0, 2.0, 48_000, endpoint=False, dtype=np.float32)
    sf.write(bgm_buf, (0.15 * np.sin(2 * np.pi * 110 * t_bgm)).astype(np.float32), 24_000, format="WAV")
    bgm_res = client.post(
        "/api/dt/lecture/bgm/upload",
        files={"file": ("chill_tech.wav", bgm_buf.getvalue(), "audio/wav")},
    )
    assert bgm_res.status_code == 200
    bgm_id = bgm_res.json()["bgm_id"]

    # 3. Real FFmpeg MP4 render: full_image (Ken Burns zoom_in) + split (static) + fade xfade + burned subtitles + ducked BGM
    gen = client.post(
        "/api/dt/lecture/generate-video",
        json={
            "title": "Demo Anh Kỹ Sư AI",
            "theme": "tech_dark",
            "aspect_ratio": "16:9",
            "transition": "fade",
            "transition_duration": 0.35,
            "burn_subtitles": True,
            "bgm_id": bgm_id,
            "bgm_volume": 0.15,
            "bgm_ducking": True,
            "slide_pause": 0.5,
            "slides": [
                {
                    "index": 0,
                    "title": "Mở đầu về AI kỹ thuật",
                    "layout": "full_image",
                    "motion": "zoom_in",
                    "text": "Chào mừng các bạn đến với bài chia sẻ ngắn về kỹ thuật và trí tuệ nhân tạo.",
                },
                {
                    "index": 1,
                    "title": "Ba bước triển khai",
                    "layout": "split",
                    "motion": "static",
                    "bullets": ["Chuẩn hóa dữ liệu", "Chọn đúng công cụ", "Đo lường kết quả"],
                    "text": "Hãy nhớ ba bước cốt lõi: chuẩn hóa dữ liệu, chọn đúng công cụ và đo lường kết quả.",
                },
            ],
        },
    )
    assert gen.status_code == 200, gen.text
    out = gen.json()
    vid = out["video_id"]
    assert "dt_lecture.narration" in marked_contexts
    assert out["duration_seconds"] > 3.0
    assert "-->" in out["srt"]

    # Video & SRT download endpoints work
    vresp = client.get(out["video_url"])
    assert vresp.status_code == 200
    assert len(vresp.content) > 5_000
    assert b"ftyp" in vresp.content[:64]
    assert client.get(out["srt_url"]).status_code == 200

    # Appears in history & deletes cleanly
    hist = client.get("/api/dt/lecture/history").json()["videos"]
    assert any(v["video_id"] == vid for v in hist)
    assert client.delete(f"/api/dt/lecture/videos/{vid}").status_code == 200
    assert client.get(out["video_url"]).status_code == 404


def test_dub_plan_and_preview_return_400_on_unsupported_language_and_support_dt_preset(
    isolated_dt_env: Path, monkeypatch: pytest.MonkeyPatch
):
    import torch
    from fastapi import FastAPI
    from api.dependencies import require_consumer_reads_admin_writes
    from api.routers import dub_generate
    from engines.dt_vieneu import VieNeuV3TurboBackend

    app = FastAPI()
    app.dependency_overrides[require_consumer_reads_admin_writes] = lambda: None
    app.include_router(dub_generate.router)
    dub_client = TestClient(app, raise_server_exceptions=False)

    backend = VieNeuV3TurboBackend()
    captured: list[dict] = []

    def _fake_generate(text: str, **kwargs):
        backend._check_language(kwargs.get("language"))
        captured.append({"text": text, **kwargs})
        return torch.zeros((1, 4800), dtype=torch.float32)

    monkeypatch.setattr(backend, "generate", _fake_generate)

    fake_job = {
        "duration": 10.0,
        "source_lang": "vi",
        "segments_rev": 1,
        "segments": [
            {
                "id": "s00000",
                "start": 0.5,
                "end": 3.5,
                "text": "Đây là câu tiếng Việt gốc.",
                "text_original": "Đây là câu tiếng Việt gốc.",
                "speaker_id": "Speaker 1",
                "profile_id": "auto:speaker_1",
            }
        ],
        "dubbed_tracks": {},
        "speaker_clones": {},
        "segment_clones": {},
    }

    monkeypatch.setattr(dub_generate, "_get_job", lambda jid: fake_job if jid == "job1" else None)

    async def _fake_resolve_dub_exec():
        return ("vieneu-v3-turbo", backend)

    async def _fake_resolve_gen_backend(**_kw):
        return backend

    async def _fake_run_gpu(fn, **_kw):
        return fn()

    monkeypatch.setattr(dub_generate, "_resolve_dub_execution", _fake_resolve_dub_exec)
    monkeypatch.setattr(dub_generate, "resolve_generation_backend", _fake_resolve_gen_backend)
    monkeypatch.setattr(dub_generate, "run_on_gpu_pool_guarded", _fake_run_gpu)

    # 1. /dub/plan with Chinese on VieNeu-TTS v3 Turbo must return HTTP 400 (never unhandled 500)
    plan_res = dub_client.post(
        "/dub/plan/job1",
        json={
            "segments": [
                {"start": 0.5, "end": 3.5, "text": "你好，这是测试。", "profile_id": "auto:speaker_1"}
            ],
            "segment_ids": ["s00000"],
            "language": "Chinese (Simplified)",
            "language_code": "cmn-Hans",
        },
    )
    assert plan_res.status_code == 400, plan_res.text
    assert "Chinese (Simplified)" in plan_res.json()["detail"]

    # 2. /dub/preview-segment with cmn-Hans on VieNeu-TTS v3 Turbo must return HTTP 400 (never 500)
    prev_bad = dub_client.post(
        "/dub/preview-segment/job1",
        json={"segment_id": "s00000", "text": "你好，这是测试。", "language": "cmn-Hans"},
    )
    assert prev_bad.status_code == 400, prev_bad.text
    assert "cmn-Hans" in prev_bad.json()["detail"]

    # 3. /dub/preview-segment with Vietnamese + dt-preset: forwards voice='Hải Đăng' & returns WAV
    prev_ok = dub_client.post(
        "/dub/preview-segment/job1",
        json={
            "segment_id": "s00000",
            "text": "Xin chào các bạn.",
            "language": "Vietnamese",
            "profile_id": "dt-preset:Hải Đăng",
        },
    )
    assert prev_ok.status_code == 200, prev_ok.text
    assert prev_ok.headers["content-type"].startswith("audio/wav")
    assert captured and captured[-1].get("voice") == "Hải Đăng"


def test_audit_regression_guards(
    client: TestClient, isolated_dt_env: Path, monkeypatch: pytest.MonkeyPatch
):
    from fastapi import HTTPException
    from dt_core import lecture, paths as dt_paths
    from engines.dt_vieneu import BambuBreezeBackend, VieNeuV3NanoBackend, VieNeuV3TurboBackend
    from services.tts_backend import TTSInputError

    # C3: _validate_ai_url rejects localhost when allow_localhost=False & rejects private IPs
    with pytest.raises(HTTPException) as exc_info:
        lecture._validate_ai_url("http://127.0.0.1:3900/secret", allow_localhost=False)
    assert exc_info.value.status_code == 400
    with pytest.raises(HTTPException) as exc_info2:
        lecture._validate_ai_url("https://169.254.169.254/latest/meta-data", allow_localhost=False)
    assert exc_info2.value.status_code == 400

    # R1: corrupted image upload returns HTTP 400 (never 500)
    bad_img = client.post(
        "/api/dt/lecture/slides/upload-image",
        files={"file": ("broken.png", b"not-a-real-png", "image/png")},
    )
    assert bad_img.status_code == 400

    # R2: VieNeuV3NanoBackend forwards num_step & guidance_scale into _synthesize_chunk extras
    nano = VieNeuV3NanoBackend()
    seen_nano: dict = {}

    def _fake_nano_chunk(_txt, *, voice, ref_audio, temperature, phoneme_dict, extras):
        seen_nano.update(extras)
        return np.zeros(2400, dtype=np.float32)

    monkeypatch.setattr(nano, "_ensure_loaded", lambda: None)
    monkeypatch.setattr(nano, "_synthesize_chunk", _fake_nano_chunk)
    nano.generate("Xin chào", num_step=24, guidance_scale=3.5)
    assert seen_nano.get("steps") == 24
    assert seen_nano.get("cfg") == pytest.approx(3.5)

    # R2: Non-cloning DT backend rejects ref_audio cleanly with TTSInputError
    bambu = BambuBreezeBackend()
    with pytest.raises(TTSInputError):
        bambu.generate("Xin chào", ref_audio="C:/fake/ref.wav")

    # R2: Custom DT voices in dt_data_dir()/voices_v3_turbo.json appear in active_preset_voices()
    custom_file = dt_paths.dt_data_dir() / "voices_v3_turbo.json"
    custom_file.write_text(
        json.dumps({"presets": {"Giọng Thử Nghiệm": {"gender": "male", "region": "Bắc"}}}),
        encoding="utf-8",
    )
    assert "Giọng Thử Nghiệm" in VieNeuV3TurboBackend.active_preset_voices()
