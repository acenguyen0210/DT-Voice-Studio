# Third-Party Notices — DT Voice Studio

DT Voice Studio is licensed under the **GNU Affero General Public License v3.0
(AGPL-3.0)** (see [`LICENSE`](LICENSE) and [`LICENSE-NOTICE.md`](LICENSE-NOTICE.md)).
It builds upon and incorporates open-source software and models listed below.
Each component retains its original copyright notice and license terms.

---

## 1. Upstream Application Base

| Component | Copyright / Authors | License | Source |
|---|---|---|---|
| **VoiceStudio** | Copyright 2024-present Palash Debnath and VoiceStudio contributors | AGPL-3.0-only | <https://github.com/debpalash/VoiceStudio> |
| **T3 Code** (adapted Electron shell components) | Copyright (c) 2026 T3 Tools Inc. | MIT (`electron/T3CODE-LICENSE.txt`) | <https://github.com/pingdotgg/t3code> |

---

## 2. Vietnamese TTS & Studio Components (Apache-2.0 / MIT)

| Component | Copyright / Authors | License | Source |
|---|---|---|---|
| **VieNeu-TTS** (v3 Turbo, v3 Turbo d3, v3 Nano, ONNX codec & denoiser, text/phoneme utilities) | Phạm Nguyễn Ngọc Bảo & VieNeu-TTS contributors | Apache-2.0 | <https://github.com/pnnbao97/VieNeu-TTS> · <https://huggingface.co/pnnbao-ump/VieNeu-TTS-v3-Turbo> |
| **CIT Voice Studio** (Vietnamese voice presets, pronunciation/IPA tooling, procedural SFX, lecture video pipeline, LoRA studio, URL extractor) | CIT Voice Studio contributors | Apache-2.0 | Derived from `CIT Voice Studio` / `VieNeu-TTS` |
| **MOSS Audio Tokenizer Nano (ONNX)** | OpenMOSS Team | Apache-2.0 | <https://huggingface.co/OpenMOSS-Team/MOSS-Audio-Tokenizer-Nano-ONNX> |
| **VieNeu-TTS v3 Turbo "d3"** (optional download) | Blaze AI (fine-tune of VieNeu-TTS v3 Turbo) | Apache-2.0 | <https://huggingface.co/blaze-voice-ai/vienue-v3-turbo-enhanced> |
| **Bambu Breeze** (optional Vietnamese TTS engine & `bambu_text` frontend) | Copyright (c) 2026 Biubiu82 / Bambu Breeze authors (fine-tune of hexgrad/Kokoro-82M) | Apache-2.0 | <https://github.com/Biubiu82/bambu-breeze> · <https://huggingface.co/Achilles822/bambu-breeze> |
| **ZeroTTS** (optional Vietnamese TTS engine) | Copyright (c) 2026 ZeroWeight AI | MIT | <https://github.com/zeroweight-ai/ZeroTTS> · <https://huggingface.co/zeroweight-ai/ZeroTTS> |

---

## 3. Additional Bundled Engine Code

| Component | Copyright / Authors | License | Source |
|---|---|---|---|
| **OmniVoice** (`omnivoice/` Python package) | Han Zhu et al. | Apache-2.0 (code); model weights subject to upstream card (CC-BY-NC + Boson Higgs Audio 2 & Meta Llama 3 community terms) | <https://huggingface.co/k2-fsa/OmniVoice> |
| **Caramel-2** (`backend/services/caramel2/`) | Copyright 2026 Cloudy Softwares Inc. | Apache-2.0 | <https://cloudy.so> |

Required literal attribution for OmniVoice's optional `audio_tokenizer` weights:

> Built with Higgs Materials licensed from Boson AI USA, Inc., Copyright Boson AI USA, Inc., All Rights Reserved and Meta Llama 3 licensed under the Meta Llama 3 Community License, Copyright Meta Platforms, Inc., All Right Reserved

---

## 4. LGPL & System Media Libraries

The following libraries may be dynamically loaded or bundled unmodified in
Python wheels (e.g. `soundfile`, `soxr`, `av`, `imageio-ffmpeg`):

| Component | License | Source |
|---|---|---|
| **libsndfile** (WAV/MP3/FLAC I/O) | LGPL-2.1-or-later | <https://github.com/libsndfile/libsndfile> |
| **LAME** (MP3 encoder via libsndfile) | LGPL-2.0-or-later | <https://lame.sourceforge.io> |
| **mpg123** (MP3 decoder via libsndfile) | LGPL-2.1 | <https://www.mpg123.de> |
| **libsoxr** (resampling via `soxr`) | LGPL-2.1-or-later | <https://github.com/dofuuz/python-soxr> |
| **FFmpeg / PyAV** | LGPL / GPL (per wheel build configuration) | <https://ffmpeg.org> |

---

## 5. Model Weights & Dependency Lockfiles

Downloaded AI model weights are not relicensed by DT Voice Studio; each model
retains its upstream license terms (see `backend/config/model_licenses.json`
and the in-app **Settings → About** model credits list). Complete resolved
JavaScript and Python package inventories are recorded in `bun.lock` and
`uv.lock`.
