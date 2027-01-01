import unittest
from unittest.mock import patch

import numpy as np

from core.echo import EchoGuard


class EchoGuardTests(unittest.TestCase):
    def test_echo_tail_learns_during_warmup_without_false_interrupt(self):
        guard = EchoGuard()
        played = np.array([1.0, 0.0, 0.0], dtype=np.float32)
        spoken_over = np.array([1.0, 0.5, 0.0], dtype=np.float32)

        with patch("core.echo.band_energies", side_effect=[played, spoken_over]):
            guard.note_output(np.zeros(320, dtype=np.int16), 24000, 0.8, when=1.0)
            detected = guard.is_user_speech(
                np.ones(320, dtype=np.int16), 16000, 0.5, when=1.05
            )

        self.assertFalse(detected)
        self.assertEqual(len(guard._residuals), 1)

    def test_calibrated_guard_detects_distinct_user_voice_and_drops_pure_echo(self):
        guard = EchoGuard()
        played = np.array([1.0, 0.0, 0.0], dtype=np.float32)
        pure_echo = np.array([0.95, 0.05, 0.0], dtype=np.float32)
        distinct_voice = np.array([0.1, 0.8, 0.6], dtype=np.float32)

        with patch("core.echo.band_energies", return_value=played):
            guard.note_output(np.zeros(320, dtype=np.int16), 24000, 0.8, when=1.0)
        with patch("core.echo.band_energies", return_value=pure_echo):
            for i in range(18):
                self.assertFalse(
                    guard.is_user_speech(np.ones(320, dtype=np.int16), 16000, 0.4, when=1.02 + i * 0.02)
                )

        # After warmup, pure echo stays suppressed while a distinct voice passes.
        guard._hist = [(2.0, played, 0.8)]
        with patch("core.echo.band_energies", return_value=distinct_voice):
            self.assertTrue(
                guard.is_user_speech(np.ones(320, dtype=np.int16), 16000, 0.5, when=2.05)
            )


if __name__ == "__main__":
    unittest.main()
