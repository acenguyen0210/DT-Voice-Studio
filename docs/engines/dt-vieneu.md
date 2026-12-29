# DT Voice Studio — Vietnamese TTS Engines (VieNeu-TTS / Bambu Breeze / ZeroTTS / Cloud v4)

DT Voice Studio ships six native Vietnamese TTS backends integrated directly into the VoiceStudio engine registry:

| Engine ID | Display Name | Sample Rate | Voices | Cloning | Runtime |
| --- | --- | --- | --- | --- | --- |
| `vieneu-v3-turbo` | VieNeu-TTS v3 Turbo (Tiếng Việt 48kHz) | 48 kHz | 25 presets | Yes | ONNX (CPU) / PyTorch (CUDA) |
| `vieneu-v3-d3` | VieNeu-TTS v3 Turbo d3 (Tiếng Việt) | 48 kHz | 25 presets | Yes | ONNX (CPU) / PyTorch (CUDA) |
| `vieneu-v3-nano` | VieNeu-TTS v3 Nano (Nhẹ 24kHz) | 24 kHz | 11 presets | Yes | ONNX (CPU) |
| `bambu-breeze` | Bambu Breeze (10 giọng Việt) | 24 kHz | 10 presets | No | ONNX (CPU) / PyTorch (CUDA) |
| `zerotts` | ZeroTTS (8 giọng Việt 48kHz) | 48 kHz | 8 presets | No | ONNX (CPU) |
| `vieneu-cloud-v4` | VieNeu Cloud v4 (API) | 48 kHz | Cloud | No | Opt-in HTTPS API |

## Model Discovery

Cached Hugging Face weights are automatically discovered in:
1. `<repo>/models/hf_cache`
2. `%LOCALAPPDATA%\DTVoiceStudio\models` and `hf_cache`
3. Standard Hugging Face cache (`HF_HUB_CACHE` / `HF_HOME` / `~/.cache/huggingface/hub`)

## Vietnamese Synthesis Pipeline

Every DT Vietnamese engine automatically applies persisted DT Studio options (`GET/PUT /api/dt/options`):
- Vietnamese pronunciation dictionary and direct `sea-g2p` IPA overrides
- LaTeX math reading (`math_mode`) and Content Guard (`content_guard`)
- 10 Voice Styles (`[vui vẻ]`..`[vang phòng]`), `[sfx:...]`, `[nghỉ ...]` pauses, and native VieNeu emotion tags (`[cười]`, `[thở dài]`, `[hắng giọng]`)
- Optional 44.1 kHz ONNX output denoising (`denoise_output`)
