import unittest
from unittest.mock import MagicMock, patch

from main import JarvisLive
from memory.config_manager import get_turn_tuning


class VoiceControlTests(unittest.TestCase):
    def test_turn_tuning_defaults_to_quicker_speech_detection(self):
        with patch("memory.config_manager.load_api_keys", return_value={}):
            tuning = get_turn_tuning()

        self.assertEqual(tuning["silence_ms"], 200)
        self.assertEqual(tuning["start_sensitivity"], "high")

    def test_turn_tuning_preserves_custom_silence_pause(self):
        with patch(
            "memory.config_manager.load_api_keys",
            return_value={"turn_tuning": {"silence_ms": 700}},
        ):
            tuning = get_turn_tuning()

        self.assertEqual(tuning["silence_ms"], 700)

    def test_double_clap_wakes_and_opens_remote_control(self):
        live = JarvisLive.__new__(JarvisLive)
        live._awake = False
        live.ui = MagicMock()
        live.ui.muted = False

        live._on_double_clap()

        self.assertTrue(live._awake)
        live.ui.open_remote_control.assert_called_once_with()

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
