"""Local audio handling for the Rhythm metric (no network, no external API).

Any input (learner video audio track, or an uploaded .mp3/.wav/.m4a/.ogg) is first decoded to
mono 22.05 kHz WAV with ffmpeg (system or bundled imageio-ffmpeg), then beats are tracked with
``librosa.beat.beat_track``. Missing/silent audio returns ``None`` instead of raising.
"""

from __future__ import annotations

import logging
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

import numpy as np

log = logging.getLogger(__name__)
SR = 22050
SILENCE_RMS = 1e-3  # PLACEHOLDER: below this RMS the track is treated as silent


@dataclass
class BeatInfo:
    beats_s: np.ndarray
    bpm: float | None
    source: str  # "music_upload" | "video_audio" | "reference_bpm"


def decode_audio(path: Path, ffmpeg: str | None = None) -> np.ndarray | None:
    """Decode the first audio stream of ``path`` to a mono float32 array at 22.05 kHz, or None."""
    from .visualize.renderer import find_ffmpeg

    exe = find_ffmpeg(ffmpeg)
    if exe is None:
        log.warning("ffmpeg_missing_for_audio")
        return None
    with tempfile.TemporaryDirectory() as td:
        out = Path(td) / "a.wav"
        cmd = [exe, "-y", "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", str(SR), "-f", "wav", str(out)]
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        except (OSError, subprocess.TimeoutExpired):
            return None
        if res.returncode != 0 or not out.exists() or out.stat().st_size < 100:
            return None
        import soundfile as sf

        try:
            y, _ = sf.read(str(out), dtype="float32")
        except Exception:  # noqa: BLE001
            return None
    if y.ndim > 1:
        y = y.mean(axis=1)
    return y if y.size else None


def beats_from_audio(y: np.ndarray | None, source: str) -> BeatInfo | None:
    """Track beats in a decoded signal; None if silent or no beats found."""
    if y is None or y.size < SR or float(np.sqrt(np.mean(y.astype(np.float64) ** 2))) < SILENCE_RMS:
        return None
    import librosa

    y = np.ascontiguousarray(y, dtype=np.float32)
    onset = librosa.onset.onset_strength(y=y, sr=SR)
    tempo, beats = librosa.beat.beat_track(onset_envelope=onset, sr=SR, units="time")
    beats = np.asarray(beats, dtype=np.float64)
    if beats.size < 2:
        return None
    bpm = float(np.atleast_1d(tempo)[0])
    return BeatInfo(beats, bpm if np.isfinite(bpm) and bpm > 0 else None, source)


def beat_grid(bpm: float, duration_s: float, phase_s: float = 0.0) -> np.ndarray:
    """Regular beat grid at ``bpm`` starting at ``phase_s``."""
    period = 60.0 / bpm
    return np.arange(phase_s % period, duration_s + 1e-9, period)


def load_beats(music_path: Path | None, video_path: Path | None, ffmpeg: str | None = None) -> tuple[BeatInfo | None, list[str]]:
    """Beats from the uploaded music file, else from the video's own audio track.

    Returns (beats or None, warning codes). ``MUSIC_UNREADABLE`` is added when an uploaded music
    file could not be decoded or contained no detectable beat.
    """
    warns: list[str] = []
    if music_path is not None:
        b = beats_from_audio(decode_audio(music_path, ffmpeg), "music_upload")
        if b is not None:
            return b, warns
        warns.append("MUSIC_UNREADABLE")
    if video_path is not None:
        b = beats_from_audio(decode_audio(video_path, ffmpeg), "video_audio")
        if b is not None:
            return b, warns
    return None, warns
