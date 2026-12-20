import tempfile
import unittest
from pathlib import Path

import numpy as np

from core.voice_lock import (
    DEFAULT_SAMPLE_RATE,
    UNLOCK_HOLD_S,
    VoiceGate,
    VoiceProfile,
    extract_embedding,
)


def _synth_voice(f0_hz: float, formants: tuple[float, float, float],
                 duration_s: float = 1.6, sr: int = DEFAULT_SAMPLE_RATE,
                 seed: int = 0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    t = np.arange(int(duration_s * sr), dtype=np.float32) / sr
    # Harmonic glottal source with slight natural pitch vibrato.
    vibrato = 1.0 + 0.015 * np.sin(2.0 * np.pi * 5.0 * t)
    phase = 2.0 * np.pi * np.cumsum(f0_hz * vibrato) / sr
    sig = np.zeros_like(t)
    for k in range(1, 18):
        freq = k * f0_hz
        if freq >= sr * 0.45:
            break
        # Simple formant envelope weighting.
        gain = 0.15
        for f_center in formants:
            gain += float(np.exp(-((freq - f_center) / 260.0) ** 2))
        sig += (gain / (k ** 0.55)) * np.sin(k * phase)
    # Amplitude modulation mimicking syllables + tiny breath noise.
    env = 0.55 + 0.45 * np.abs(np.sin(2.0 * np.pi * 3.1 * t))
    sig = sig * env + 0.005 * rng.standard_normal(t.size).astype(np.float32)
    sig /= max(float(np.max(np.abs(sig))), 1e-6)
    return (sig * 0.6 * 32767.0).astype(np.int16)


class VoiceLockTests(unittest.TestCase):
    def setUp(self):
        self.owner_a = _synth_voice(125.0, (500.0, 1450.0, 2500.0), seed=1)
        self.owner_b = _synth_voice(127.0, (510.0, 1470.0, 2520.0), seed=2)
        self.other = _synth_voice(235.0, (780.0, 2150.0, 3200.0), seed=3)

    def test_same_speaker_scores_much_higher_than_other_speaker(self):
        profile = VoiceProfile.from_audio_chunks([self.owner_a])
        self.assertIsNotNone(profile)
        same_emb = extract_embedding(self.owner_b)
        other_emb = extract_embedding(self.other)
        self.assertIsNotNone(same_emb)
        self.assertIsNotNone(other_emb)

        same_score = profile.score(same_emb)
        other_score = profile.score(other_emb)
        self.assertGreater(same_score, 0.80)
        self.assertGreater(same_score - other_score, 0.25)

    def test_profile_save_and_load_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "voice_profile.npz"
            profile = VoiceProfile.from_audio_chunks([self.owner_a, self.owner_b])
            self.assertIsNotNone(profile)
            profile.save(path)
            loaded = VoiceProfile.load(path)
            self.assertIsNotNone(loaded)
            emb = extract_embedding(self.owner_b)
            self.assertAlmostEqual(profile.score(emb), loaded.score(emb), places=5)

    def test_gate_passes_all_when_off_or_unenrolled(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "missing.npz"
            gate_off = VoiceGate(enabled=False, profile_path=missing)
            chunk = self.other[:1024]
            self.assertEqual(len(gate_off.filter_chunk(chunk)), 1)

            gate_no_prof = VoiceGate(enabled=True, profile_path=missing)
            self.assertFalse(gate_no_prof.has_profile)
            self.assertEqual(len(gate_no_prof.filter_chunk(chunk)), 1)

    def test_gate_accepts_owner_rejects_other_and_holds_latch(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "voice_profile.npz"
            profile = VoiceProfile.from_audio_chunks([self.owner_a])
            profile.save(path)

            gate = VoiceGate(enabled=True, threshold=0.72, profile_path=path)
            # Feed another speaker in 0.1s chunks -> must remain blocked.
            step = 1600
            other_out = []
            for i in range(0, self.other.size, step):
                other_out.extend(gate.filter_chunk(self.other[i : i + step], now=1.0 + i / DEFAULT_SAMPLE_RATE))
            self.assertEqual(other_out, [])

            # Feed the owner -> gate opens and forwards pre-roll + live chunks.
            owner_out = []
            t0 = 10.0
            for i in range(0, self.owner_b.size, step):
                owner_out.extend(gate.filter_chunk(self.owner_b[i : i + step], now=t0 + i / DEFAULT_SAMPLE_RATE))
            self.assertGreater(len(owner_out), 0)
            self.assertTrue(gate.is_verified(now=t0 + 1.0))

            # Still latched open during a brief pause (< UNLOCK_HOLD_S).
            pause_chunk = np.zeros(step, dtype=np.int16)
            self.assertEqual(
                len(gate.filter_chunk(pause_chunk, now=t0 + 1.0)),
                1,
            )
            # Closes cleanly after latch expires on silence.
            gate_end = t0 + self.owner_b.size / DEFAULT_SAMPLE_RATE + UNLOCK_HOLD_S + 0.5
            self.assertEqual(gate.filter_chunk(pause_chunk, now=gate_end), [])


if __name__ == "__main__":
    unittest.main()
