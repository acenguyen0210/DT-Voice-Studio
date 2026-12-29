"""AI-generated audio metadata labeling helper for DT Voice Studio."""
from __future__ import annotations

try:
    from core.version import APP_VERSION
except Exception:
    APP_VERSION = "0.6.3"

AI_COMMENT = "AI-generated speech (text-to-speech), DT Voice Studio. Giong doc duoc tao bang AI."
SOFTWARE = f"DT Voice Studio {APP_VERSION}"
HEADER = "X-AI-Generated"


def label(sound_file) -> None:
    """Attach ASCII WAV LIST/INFO or MP3 ID3 metadata tags before writing samples."""
    for name, value in (("comment", AI_COMMENT), ("software", SOFTWARE)):
        try:
            setattr(sound_file, name, value)
        except Exception:
            pass
