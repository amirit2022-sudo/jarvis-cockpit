import unittest
from unittest.mock import MagicMock, patch

from main import JarvisLive
from memory.config_manager import get_turn_tuning


class VoiceControlTests(unittest.TestCase):
    def test_turn_tuning_defaults_to_quicker_speech_detection(self):
        with patch("memory.config_manager.load_api_keys", return_value={}):
            tuning = get_turn_tuning()

        self.assertEqual(tuning["silence_ms"], 120)
        self.assertEqual(tuning["prefix_ms"], 100)
        self.assertEqual(tuning["mic_gain"], 1.6)
        self.assertEqual(tuning["start_sensitivity"], "high")
        self.assertEqual(tuning["end_sensitivity"], "high")

    def test_turn_tuning_preserves_custom_silence_pause(self):
        with patch(
            "memory.config_manager.load_api_keys",
            return_value={"turn_tuning": {"silence_ms": 700}},
        ):
            tuning = get_turn_tuning()

        self.assertEqual(tuning["silence_ms"], 700)

    def test_turn_tuning_defaults_to_deliberate_pace_and_sensitive_talk_over(self):
        with patch("memory.config_manager.load_api_keys", return_value={}):
            tuning = get_turn_tuning()

        self.assertEqual(tuning["speech_pace"], "deliberate")
        self.assertTrue(tuning["barge_in_enabled"])
        self.assertEqual(tuning["barge_in_sensitivity"], "sensitive")

    def test_talk_over_toggle_persists_the_live_setting(self):
        live = JarvisLive.__new__(JarvisLive)
        live._barge_in_enabled = True

        with patch("main.save_turn_tuning") as save:
            message = live._ui_barge_in_toggle(False)

        self.assertFalse(live._barge_in_enabled)
        save.assert_called_once_with({"barge_in_enabled": False})
        self.assertIn("disabled", message)


if __name__ == "__main__":
    unittest.main()
