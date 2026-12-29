# DT Voice Studio — License Notice

## Abbreviation

AGPL-3.0-only

## Notice

DT Voice Studio is **free and open-source software, licensed under the GNU
Affero General Public License, Version 3 (AGPL-3.0)**.

DT Voice Studio is a local-first derivative of **VoiceStudio**
(Copyright 2024-present Palash Debnath and VoiceStudio contributors,
licensed under AGPL-3.0, <https://github.com/debpalash/VoiceStudio>),
integrating Vietnamese speech synthesis, pronunciation, denoiser, and studio
workflow components from **VieNeu-TTS** and **CIT Voice Studio** (licensed
under Apache License 2.0).

You are free to use, copy, modify, and redistribute this application under the
terms of the GNU AGPL-3.0, including for personal, educational, and commercial
use. Model weights, tokenizers, and other third-party assets retain their own
separate licenses and terms; this application license does not grant or replace
rights under those separate model terms.

Because this is the **Affero** GPL, if you modify DT Voice Studio and make that
modified version available to others over a network, you must also offer those
users the complete corresponding source code of your modified version under
these same AGPL-3.0 terms. See the full canonical license text in
[`LICENSE`](LICENSE).

(This Notice is a plain-language summary; the binding terms are the full GNU
AGPL-3.0 text in [`LICENSE`](LICENSE).)

### Scope & Attributions

- **DT Voice Studio application shell, backend & UI**: GNU AGPL-3.0-only
  (`electron/`, `backend/`, `cli/`, `native/`, `scripts/`). Derived from
  `debpalash/VoiceStudio` (AGPL-3.0).
- **VieNeu-TTS & CIT Voice Studio components**: Apache License 2.0. Apache
  License 2.0 is compatible with, and combined here under, GNU AGPL-3.0.
  See [`THIRD-PARTY-NOTICES.md`](THIRD-PARTY-NOTICES.md) for detailed
  attributions covering VieNeu-TTS, MOSS Audio Tokenizer Nano, Bambu Breeze,
  ZeroTTS, and Vietnamese studio tooling.
- **T3 Code Electron components**: MIT License — notice retained in
  [`electron/T3CODE-LICENSE.txt`](electron/T3CODE-LICENSE.txt).
- **Bundled `omnivoice/` package** (Han Zhu): separately licensed under
  Apache License 2.0 by its upstream authors.
- **Caramel-2** (Cloudy Softwares Inc.): Apache License 2.0, notice retained
  in `backend/services/caramel2/LICENSE` and `backend/services/caramel2/NOTICE`.
- **Downloaded model weights & third-party libraries**: retain their own
  upstream licenses. See [`THIRD-PARTY-NOTICES.md`](THIRD-PARTY-NOTICES.md),
  `backend/config/model_licenses.json`, `bun.lock`, and `uv.lock`.

### Reference

The full canonical text of the GNU Affero General Public License, Version 3 is
reproduced verbatim in [`LICENSE`](LICENSE). The authoritative copy lives at
<https://www.gnu.org/licenses/agpl-3.0.txt>.
