"""
core/voice_lock.py — Local speaker verification ("only listen to the owner").

Pure numpy + scipy implementation (no extra dependencies, no network calls,
no Qt imports). Extracts a compact speaker voiceprint from voiced speech frames:
  - 16 MFCCs (C1..C16, dropping C0 so volume changes don't break matching)
    mean + std
  - First-order delta MFCC mean + std
  - Fundamental frequency (pitch f0) median + IQR via normalized autocorrelation
  - Spectral centroid & rolloff mean + std

When Voice Lock is ON and a voice profile is enrolled:
  - Incoming mic audio is buffered in a short pre-roll ring so the first
    syllable isn't clipped when the owner starts talking.
  - Voiced speech windows (~0.6s) are scored against the enrolled voiceprint
    using cosine similarity (blending mean centroid + best enrollment sample).
  - Once verified, a latch/hangover window (`UNLOCK_HOLD_S`) keeps the gate
    open across natural pauses between words.
  - Audio from other speakers is blocked before it reaches the assistant.

When Voice Lock is OFF, or when no profile is enrolled yet, all audio passes
through untouched (it never silently locks the user out).
"""
from __future__ import annotations

import collections
import threading
import time
from pathlib import Path
from typing import Optional

import numpy as np
from scipy.fftpack import dct

DEFAULT_SAMPLE_RATE = 16_000
DEFAULT_THRESHOLD = 0.72
UNLOCK_HOLD_S = 1.6
PRE_ROLL_S = 0.45
WINDOW_S = 0.65
SCORE_EVERY_S = 0.15

# Minimum RMS energy (normalized -1..1) for a frame to count as voiced speech.
_FRAME_MIN_RMS = 0.006
_PRE_EMPHASIS = 0.97
_N_MELS = 26
_N_MFCC = 16
_FRAME_MS = 25
_HOP_MS = 10


def default_profile_path() -> Path:
    return Path(__file__).resolve().parent.parent / "memory" / "voice_profile.npz"


def _to_float_mono(samples: np.ndarray) -> np.ndarray:
    arr = np.asarray(samples)
    if arr.ndim > 1:
        arr = arr.mean(axis=1)
    if arr.dtype == np.int16:
        return arr.astype(np.float32) / 32768.0
    arr = arr.astype(np.float32)
    peak = float(np.max(np.abs(arr))) if arr.size else 0.0
    if peak > 1.5:
        arr = arr / max(peak, 1e-6)
    return arr


def _hz_to_mel(hz: np.ndarray | float) -> np.ndarray | float:
    return 2595.0 * np.log10(1.0 + np.asarray(hz, dtype=np.float32) / 700.0)


def _mel_to_hz(mel: np.ndarray | float) -> np.ndarray | float:
    return 700.0 * (10.0 ** (np.asarray(mel, dtype=np.float32) / 2595.0) - 1.0)


_MEL_CACHE: dict[tuple[int, int, int], np.ndarray] = {}


def _mel_filterbank(sr: int, n_fft: int, n_mels: int = _N_MELS) -> np.ndarray:
    key = (sr, n_fft, n_mels)
    cached = _MEL_CACHE.get(key)
    if cached is not None:
        return cached
    f_min = 80.0
    f_max = min(7600.0, sr * 0.48)
    mel_pts = np.linspace(_hz_to_mel(f_min), _hz_to_mel(f_max), n_mels + 2)
    hz_pts = _mel_to_hz(mel_pts)
    bins = np.floor((n_fft + 1) * hz_pts / sr).astype(int)
    bins = np.clip(bins, 0, n_fft // 2)
    fb = np.zeros((n_mels, n_fft // 2 + 1), dtype=np.float32)
    for m in range(1, n_mels + 1):
        left, center, right = bins[m - 1], bins[m], bins[m + 1]
        if center <= left:
            center = left + 1
        if right <= center:
            right = center + 1
        for k in range(left, min(center, fb.shape[1])):
            fb[m - 1, k] = (k - left) / max(1, center - left)
        for k in range(center, min(right, fb.shape[1])):
            fb[m - 1, k] = (right - k) / max(1, right - center)
    _MEL_CACHE[key] = fb
    return fb


def _frame_signal(x: np.ndarray, sr: int) -> np.ndarray:
    frame_len = max(128, int(sr * _FRAME_MS / 1000.0))
    hop_len = max(64, int(sr * _HOP_MS / 1000.0))
    if x.size < frame_len:
        return np.empty((0, frame_len), dtype=np.float32)
    n_frames = 1 + (x.size - frame_len) // hop_len
    idx = (
        np.arange(frame_len, dtype=np.int32)[None, :]
        + np.arange(n_frames, dtype=np.int32)[:, None] * hop_len
    )
    return x[idx]


def extract_voiced(samples: np.ndarray, sr: int = DEFAULT_SAMPLE_RATE,
                   min_rms: float = _FRAME_MIN_RMS) -> np.ndarray:
    """Keep only frames with enough energy to be speech."""
    x = _to_float_mono(samples)
    frames = _frame_signal(x, sr)
    if frames.shape[0] == 0:
        return np.empty(0, dtype=np.float32)
    rms = np.sqrt(np.mean(frames * frames, axis=1) + 1e-12)
    peak_rms = float(np.max(rms)) if rms.size else 0.0
    thresh = max(min_rms, peak_rms * 0.16)
    keep = rms >= thresh
    if not np.any(keep):
        return np.empty(0, dtype=np.float32)
    hop_len = max(64, int(sr * _HOP_MS / 1000.0))
    # Reconstruct contiguous voiced frames using hop-sized slices for smooth pitch.
    chunks = [frames[i, :hop_len] for i in np.flatnonzero(keep)]
    return np.concatenate(chunks).astype(np.float32)


def _estimate_pitch_stats(frames: np.ndarray, sr: int) -> tuple[float, float]:
    """Estimate normalized median pitch & IQR across voiced frames via autocorrelation."""
    if frames.shape[0] == 0:
        return 0.0, 0.0
    min_lag = max(2, int(sr / 420.0))   # ~420 Hz max fundamental
    max_lag = min(frames.shape[1] - 2, int(sr / 70.0))  # ~70 Hz min fundamental
    if max_lag <= min_lag:
        return 0.0, 0.0
    pitches = []
    # Sample up to 60 evenly spaced frames to keep real-time scoring fast.
    step = max(1, frames.shape[0] // 60)
    for frame in frames[::step]:
        f = frame - np.mean(frame)
        denom = float(np.dot(f, f))
        if denom < 1e-7:
            continue
        spec = np.fft.rfft(f, n=1024)
        ac = np.fft.irfft(spec * np.conj(spec), n=1024)[: max_lag + 1]
        ac /= max(denom, 1e-9)
        seg = ac[min_lag : max_lag + 1]
        lag_rel = int(np.argmax(seg))
        if seg[lag_rel] >= 0.35:
            lag = min_lag + lag_rel
            f0 = sr / float(lag)
            pitches.append(np.log2(f0 / 100.0))
    if not pitches:
        return 0.0, 0.0
    arr = np.asarray(pitches, dtype=np.float32)
    q25, q50, q75 = np.percentile(arr, [25, 50, 75])
    return float(q50), float(q75 - q25)


def extract_embedding(samples: np.ndarray,
                      sr: int = DEFAULT_SAMPLE_RATE,
                      min_voiced_s: float = 0.25) -> Optional[np.ndarray]:
    """Compute an L2-normalized speaker embedding vector, or None if too quiet/short."""
    voiced = extract_voiced(samples, sr)
    if voiced.size < int(sr * min_voiced_s):
        return None

    # Pre-emphasis boosts higher formants which carry strong speaker identity.
    emph = np.append(voiced[0], voiced[1:] - _PRE_EMPHASIS * voiced[:-1]).astype(np.float32)
    frames = _frame_signal(emph, sr)
    if frames.shape[0] < 5:
        return None

    win = np.hamming(frames.shape[1]).astype(np.float32)
    windowed = frames * win[None, :]
    n_fft = 1 << int(np.ceil(np.log2(max(512, frames.shape[1]))))
    mag = np.abs(np.fft.rfft(windowed, n=n_fft, axis=1)).astype(np.float32)
    power = (mag * mag) / float(n_fft)

    fb = _mel_filterbank(sr, n_fft, _N_MELS)
    mel_energy = np.maximum(power @ fb.T, 1e-10)
    log_mel = np.log(mel_energy)

    # Drop C0 (overall loudness) so mic distance doesn't skew verification.
    mfcc = dct(log_mel, type=2, axis=1, norm="ortho")[:, 1 : _N_MFCC + 1]
    if mfcc.shape[0] >= 3:
        delta = np.zeros_like(mfcc)
        delta[1:-1] = (mfcc[2:] - mfcc[:-2]) * 0.5
        delta[0] = mfcc[1] - mfcc[0]
        delta[-1] = mfcc[-1] - mfcc[-2]
    else:
        delta = np.zeros_like(mfcc)

    # Spectral centroid & rolloff (normalized 0..1).
    freqs = np.linspace(0.0, sr * 0.5, mag.shape[1], dtype=np.float32)
    mag_sum = np.sum(mag, axis=1) + 1e-9
    centroid = (mag @ freqs) / (mag_sum * (sr * 0.5))
    cumsum = np.cumsum(power, axis=1)
    total = cumsum[:, -1:] + 1e-12
    rolloff_idx = np.argmax(cumsum >= 0.85 * total, axis=1)
    rolloff = freqs[rolloff_idx] / max(sr * 0.5, 1.0)

    pitch_med, pitch_iqr = _estimate_pitch_stats(frames, sr)

    vec = np.concatenate([
        np.mean(mfcc, axis=0) * 1.4,     # vocal tract envelope (strongest cue)
        np.std(mfcc, axis=0) * 0.8,      # formant spread
        np.mean(delta, axis=0) * 0.4,    # articulation dynamics
        np.std(delta, axis=0) * 0.5,
        np.array([
            float(np.mean(centroid)) * 3.0,
            float(np.std(centroid)) * 2.0,
            float(np.mean(rolloff)) * 2.5,
            float(np.std(rolloff)) * 1.5,
            pitch_med * 3.5,             # pitch register separates speakers strongly
            pitch_iqr * 1.5,
        ], dtype=np.float32),
    ]).astype(np.float32)

    norm = float(np.linalg.norm(vec))
    if norm < 1e-6 or not np.isfinite(norm):
        return None
    return vec / norm


def cosine_similarity(a: np.ndarray, b: np.ndarray) -> float:
    denom = float(np.linalg.norm(a) * np.linalg.norm(b))
    if denom < 1e-9:
        return 0.0
    return float(np.clip(np.dot(a, b) / denom, -1.0, 1.0))


class VoiceProfile:
    """Enrolled owner voiceprint (mean centroid + individual sample vectors)."""

    def __init__(self, centroid: np.ndarray, samples: np.ndarray,
                 sample_rate: int = DEFAULT_SAMPLE_RATE, enrolled_at: float = 0.0):
        self.centroid = centroid.astype(np.float32)
        self.samples = samples.astype(np.float32)
        self.sample_rate = int(sample_rate)
        self.enrolled_at = float(enrolled_at or time.time())

    def score(self, embedding: np.ndarray) -> float:
        cent_sim = cosine_similarity(embedding, self.centroid)
        best_sim = max(
            (cosine_similarity(embedding, s) for s in self.samples),
            default=cent_sim,
        )
        return 0.65 * cent_sim + 0.35 * best_sim

    @classmethod
    def from_audio_chunks(cls, chunks: list[np.ndarray],
                          sr: int = DEFAULT_SAMPLE_RATE) -> Optional["VoiceProfile"]:
        embeddings = []
        for chunk in chunks:
            emb = extract_embedding(chunk, sr, min_voiced_s=0.30)
            if emb is not None:
                embeddings.append(emb)
        if not embeddings:
            # Try concatenating all audio as one block if individual chunks were short.
            joined = np.concatenate([_to_float_mono(c) for c in chunks]) if chunks else np.empty(0)
            emb = extract_embedding(joined, sr, min_voiced_s=0.35)
            if emb is None:
                return None
            embeddings = [emb]
        mat = np.stack(embeddings, axis=0)
        mean = np.mean(mat, axis=0)
        norm = float(np.linalg.norm(mean))
        if norm < 1e-6:
            return None
        return cls(centroid=mean / norm, samples=mat, sample_rate=sr)

    def save(self, path: Optional[Path] = None) -> Path:
        target = Path(path) if path else default_profile_path()
        target.parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(
            target,
            centroid=self.centroid,
            samples=self.samples,
            sample_rate=np.array([self.sample_rate], dtype=np.int32),
            enrolled_at=np.array([self.enrolled_at], dtype=np.float64),
        )
        return target

    @classmethod
    def load(cls, path: Optional[Path] = None) -> Optional["VoiceProfile"]:
        target = Path(path) if path else default_profile_path()
        if not target.exists():
            return None
        try:
            data = np.load(target)
            centroid = data["centroid"].astype(np.float32)
            samples = data["samples"].astype(np.float32)
            sr = int(data["sample_rate"][0]) if "sample_rate" in data else DEFAULT_SAMPLE_RATE
            at = float(data["enrolled_at"][0]) if "enrolled_at" in data else 0.0
            if centroid.ndim != 1 or samples.ndim != 2 or centroid.size == 0:
                return None
            return cls(centroid=centroid, samples=samples, sample_rate=sr, enrolled_at=at)
        except Exception:
            return None


def clear_profile(path: Optional[Path] = None) -> bool:
    target = Path(path) if path else default_profile_path()
    try:
        if target.exists():
            target.unlink()
            return True
    except Exception:
        pass
    return False


def has_profile(path: Optional[Path] = None) -> bool:
    target = Path(path) if path else default_profile_path()
    return target.exists()


def enroll_from_mic(duration_s: float = 5.0,
                    sample_rate: int = DEFAULT_SAMPLE_RATE,
                    device=None,
                    profile_path: Optional[Path] = None) -> tuple[bool, str]:
    """Record the owner speaking and save their voiceprint locally."""
    try:
        import sounddevice as sd
    except Exception as exc:
        return False, f"Microphone library unavailable: {exc}"

    total_frames = int(max(2.0, duration_s) * sample_rate)
    try:
        audio = sd.rec(total_frames, samplerate=sample_rate, channels=1,
                       dtype="int16", device=device)
        sd.wait()
    except Exception as exc:
        return False, f"Could not record from microphone: {exc}"

    mono = audio.reshape(-1)
    # Split into overlapping ~1.5s windows so the profile stores multiple views.
    win = int(sample_rate * 1.5)
    hop = int(sample_rate * 0.9)
    chunks = []
    for start in range(0, max(1, mono.size - win + 1), hop):
        chunks.append(mono[start : start + win])
    if not chunks:
        chunks = [mono]

    profile = VoiceProfile.from_audio_chunks(chunks, sr=sample_rate)
    if profile is None:
        return False, "Not enough clear speech detected. Please speak normally closer to the mic and try again."

    saved = profile.save(profile_path)
    return True, f"Voice profile saved ({saved.name}, {len(profile.samples)} sample(s))."


class VoiceGate:
    """Thread-safe real-time mic gate that only passes the enrolled owner's voice."""

    def __init__(self, *, enabled: bool = False, threshold: float = DEFAULT_THRESHOLD,
                 profile_path: Optional[Path] = None,
                 sample_rate: int = DEFAULT_SAMPLE_RATE):
        self._lock = threading.Lock()
        self._enabled = bool(enabled)
        self._threshold = float(np.clip(threshold, 0.35, 0.95))
        self._profile_path = Path(profile_path) if profile_path else default_profile_path()
        self._sample_rate = int(sample_rate)
        self._profile: Optional[VoiceProfile] = VoiceProfile.load(self._profile_path)
        self._buffer: collections.deque[np.ndarray] = collections.deque()
        self._buffer_samples = 0
        self._preroll: collections.deque[bytes] = collections.deque()
        self._preroll_bytes = 0
        self._verified_until = 0.0
        self._last_score_at = 0.0
        self._last_score = 0.0
        self._last_verified = False

    @property
    def enabled(self) -> bool:
        return self._enabled

    @property
    def has_profile(self) -> bool:
        return self._profile is not None

    @property
    def threshold(self) -> float:
        return self._threshold

    @property
    def last_score(self) -> float:
        return self._last_score

    @property
    def verified(self) -> bool:
        return self.is_verified()

    def is_verified(self, now: Optional[float] = None) -> bool:
        ts = time.monotonic() if now is None else float(now)
        return self._last_verified and ts <= self._verified_until

    def set_enabled(self, enabled: bool) -> None:
        with self._lock:
            self._enabled = bool(enabled)
            if not self._enabled:
                self._reset_buffers()

    def set_threshold(self, threshold: float) -> None:
        with self._lock:
            self._threshold = float(np.clip(threshold, 0.35, 0.95))

    def reload_profile(self) -> bool:
        prof = VoiceProfile.load(self._profile_path)
        with self._lock:
            self._profile = prof
            self._reset_buffers()
            return prof is not None

    def set_profile(self, profile: Optional[VoiceProfile]) -> None:
        with self._lock:
            self._profile = profile
            self._reset_buffers()

    def _reset_buffers(self) -> None:
        self._buffer.clear()
        self._buffer_samples = 0
        self._preroll.clear()
        self._preroll_bytes = 0
        self._verified_until = 0.0
        self._last_verified = False

    def filter_chunk(self, indata: np.ndarray, sample_rate: Optional[int] = None,
                     *, now: Optional[float] = None) -> list[bytes]:
        """Return list of PCM byte chunks to forward to the assistant (empty if blocked)."""
        raw = indata.tobytes()
        with self._lock:
            if not self._enabled or self._profile is None:
                return [raw]

            sr = int(sample_rate or self._sample_rate)
            ts = time.monotonic() if now is None else float(now)

            # Maintain sliding speech buffer for scoring.
            arr = _to_float_mono(indata)
            self._buffer.append(arr)
            self._buffer_samples += arr.size
            max_samples = int(sr * WINDOW_S)
            while self._buffer and self._buffer_samples > max_samples:
                dropped = self._buffer.popleft()
                self._buffer_samples -= dropped.size

            # Keep a short pre-roll ring so the first syllable is preserved.
            self._preroll.append(raw)
            self._preroll_bytes += len(raw)
            max_preroll_bytes = int(sr * PRE_ROLL_S) * 2
            while self._preroll and self._preroll_bytes > max_preroll_bytes:
                self._preroll_bytes -= len(self._preroll.popleft())

            already_open = ts <= self._verified_until

            # Only score when the incoming chunk actually carries voice energy,
            # so stale speech remaining in the ring buffer can't re-open the gate
            # on silence.
            chunk_rms = float(np.sqrt(np.mean(arr * arr) + 1e-12)) if arr.size else 0.0
            should_score = (
                chunk_rms >= _FRAME_MIN_RMS * 0.6
                and self._buffer_samples >= int(sr * 0.30)
                and (ts - self._last_score_at) >= SCORE_EVERY_S
            )
            if should_score:
                self._last_score_at = ts
                window = np.concatenate(list(self._buffer))
                emb = extract_embedding(window, sr, min_voiced_s=0.20)
                if emb is not None:
                    score = self._profile.score(emb)
                    self._last_score = score
                    if score >= self._threshold:
                        was_open = already_open
                        self._verified_until = ts + UNLOCK_HOLD_S
                        self._last_verified = True
                        if not was_open:
                            # Flush pre-roll so the start of the sentence isn't clipped.
                            out = list(self._preroll)
                            self._preroll.clear()
                            self._preroll_bytes = 0
                            return out
                        already_open = True
                    else:
                        self._last_verified = False

            if already_open:
                # Gate is latched open — clear pre-roll and forward live audio.
                self._preroll.clear()
                self._preroll_bytes = 0
                return [raw]
            return []
