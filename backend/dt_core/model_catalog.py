"""DT Voice Studio Vietnamese TTS model repository identifiers and file manifests.

Kept lightweight and torch-free so engine availability probes and catalog reads
never import torch or onnxruntime at module load time.
"""
from __future__ import annotations

from typing import Optional, Tuple

V3_REPO = "pnnbao-ump/VieNeu-TTS-v3-Turbo"
D3_REPO = "cuongyd196/VieNeu-TTS-v3-Turbo-d3"
NANO_REPO = "pnnbao-ump/VieNeu-TTS-v3-Nano"
CODEC_REPO = "OpenMOSS-Team/MOSS-Audio-Tokenizer-Nano-ONNX"
CODEC_REPO_TORCH = "OpenMOSS-Team/MOSS-Audio-Tokenizer-Nano"

NANO_FILES: Tuple[str, ...] = (
    "text_encoder.onnx",
    "duration_predictor.onnx",
    "vector_estimator.onnx",
    "codec_decoder.onnx",
    "config.json",
    "constants.npz",
    "speaker_encoder.onnx",
    "codec_encoder.onnx",
    "reference_encoder.onnx",
    "denoiser.onnx",
)

ZEROTTS_REPO = "cuongyd196/ZeroTTS-int8"
ZEROTTS_REVISION = "6859efd3f14ad759bb1048b9fb5f9c4fea70b113"
ZEROTTS_VOICES: Tuple[str, ...] = (
    "maichi",
    "baotrang",
    "kimoanh",
    "hamy",
    "giahuy",
    "huuduc",
    "quangminh",
    "tiendat",
)
ZEROTTS_FILES: Tuple[str, ...] = (
    "onnx/text_encoder.onnx",
    "onnx/prefix_step.onnx",
    "onnx/local_frame_decode.onnx",
    "config.json",
    "tokenizer.json",
    "voices/index.json",
    *(f"voices/{v}/voice.npz" for v in ZEROTTS_VOICES),
    "LICENSE",
    "README.md",
)
ZEROTTS_CODEC_FILES: Tuple[str, ...] = (
    "moss_audio_tokenizer_decode_step.onnx",
    "moss_audio_tokenizer_decode_shared.data",
    "codec_browser_onnx_meta.json",
)

BAMBU_REPO = "Achilles822/bambu-breeze"
BAMBU_REVISION = "53ef1c1b81d01ba277741dbb8bfc3ab4ab722548"
BAMBU_VOICES: Tuple[str, ...] = (
    "vi_nu2_bac",
    "vi_nam1_bac",
    "vi_nam10_bac",
    "vi_nu1_bac",
    "vi_nu4_bac",
    "vi_nu6_nam",
    "vi_nam2_bac",
    "vi_nam4_bac",
    "vi_nam7_nam",
    "vi_nam8_nam",
)
BAMBU_ONNX_FILES: Tuple[str, ...] = (
    "onnx/bambu_bert.onnx",
    "onnx/bambu_synth.onnx",
    "voices/voices.json",
    *(f"voices/{v}.npy" for v in BAMBU_VOICES),
    "README.md",
)


def has_nvidia_gpu() -> bool:
    """True when PyTorch CUDA is usable without raising."""
    try:
        import torch

        return bool(torch.cuda.is_available())
    except Exception:
        return False


def gpu_vram_gb() -> Optional[float]:
    try:
        import torch

        if torch.cuda.is_available():
            props = torch.cuda.get_device_properties(0)
            return round(props.total_memory / (1024 ** 3), 2)
    except Exception:
        pass
    return None
