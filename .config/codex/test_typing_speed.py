import json
import unittest
from unittest.mock import patch

import statusline
import typing_speed
from test_statusline import plain


def screen(draft, sidebar="", width=80):
    rows = draft.split("\n")
    column = len(sidebar) + len(rows[-1]) + 3
    if not draft:
        rows = ["Ask Codex to do anything"]
    lines = [sidebar + "  transcript", sidebar]
    for index, row in enumerate(rows):
        marker = "\033[1m›\033[0m " if index == 0 else "  "
        lines.append(sidebar + marker + row.ljust(width))
    cursor = f"\033[{len(lines)};{column}H"
    return "\r\n".join([*lines, sidebar, sidebar + "  $ [default]", cursor])


class FooterTypingTest(unittest.TestCase):
    def test_rex_resource_shows_speed_without_exposing_drafts(self):
        block = "block:test"
        with patch.object(typing_speed, "read_screen", return_value=screen("")) as read:
            meter = typing_speed.Meter(block)
            with patch.object(statusline, "METER", meter):
                for thread, draft, expected in [
                    ("one", "", "0 wpm"),
                    ("one", "hello world ", "40 wpm"),
                    ("two", "hello world ", "0 wpm"),
                ]:
                    read.return_value = screen(draft)
                    params = {"uri": statusline.URI, "_meta": {
                        "com.openai/codex-statusline-state": {"thread": {"id": thread}}}}
                    resource, = statusline.respond("resources/read", params)["contents"]
                    self.assertIn(f"[{expected}]", plain(json.loads(resource["text"])))
                    self.assertNotIn("hello", resource["text"])
            read.assert_called_with(block)

    def test_no_rex_or_failed_capture_keeps_footer_unchanged(self):
        for block in ("", "block:test"):
            with patch.object(statusline, "METER", typing_speed.Meter(block)), \
                    patch.object(typing_speed, "read_screen", side_effect=OSError):
                self.assertNotIn("wpm", plain(statusline.render({"thread": {"id": "one"}})))


class SpeedTest(unittest.TestCase):
    def setUp(self):
        self.meter = typing_speed.Meter("block:test")

    def sample(self, draft, now, sidebar=""):
        with patch.object(typing_speed, "read_screen", return_value=screen(draft, sidebar)):
            return self.meter.sample("one", now)

    def test_checks_completed_english_and_portuguese_words(self):
        sidebar = "  other text │ "
        self.assertEqual(self.sample("", 0, sidebar), "0 wpm")
        self.assertEqual(self.sample("hello", 1, sidebar), "0 wpm")
        self.assertEqual(self.sample("hello qzxxyy ", 2, sidebar), "20 wpm")
        self.assertEqual(self.sample("hello qzxxyy \nação, colour ", 3, sidebar), "60 wpm")
        self.assertEqual(self.sample("hello qzxxyy ação, colour ", 4, sidebar), "60 wpm")
        self.assertEqual(self.sample("hello qzxxyy ação, colour ", 6.1, sidebar), "0 wpm")

    def test_ten_second_window_and_deletion(self):
        self.sample("", 0)
        self.sample("one ", 1)
        self.sample("one two ", 3)
        self.assertEqual(self.sample("one two three ", 6), "36 wpm")
        self.assertEqual(self.sample("one two ", 7), "30 wpm")
        self.sample("one two four ", 9)
        self.assertEqual(self.sample("one two four five ", 11), "30 wpm")

    def test_skips_large_pastes_and_recalled_prompts(self):
        self.sample("", 0)
        self.assertEqual(self.sample("hello " * 20, 1), "0 wpm")
        self.assertEqual(self.sample("completely different text ", 2), "0 wpm")

    def test_missing_aspell_falls_back_to_five_characters_per_word(self):
        self.sample("", 0)
        with patch("subprocess.run", side_effect=FileNotFoundError):
            self.assertEqual(self.sample("test ", 1), "20 wpm (raw)")

    def test_menu_is_not_a_draft(self):
        with patch.object(typing_speed, "read_screen", return_value="› 1. Yes\r\n\033[1;5H"):
            self.assertIsNone(self.meter.sample("one", 1))

    def test_animated_placeholder_is_empty(self):
        animated = screen("").replace("›\033[0m ", "›\033[0m⠁")
        self.assertEqual(typing_speed.composer(animated), "")

    def test_moving_home_does_not_recount_the_draft(self):
        self.sample("", 0)
        self.sample("one two.", 1)
        home = screen("one two.").replace("[3;11H", "[3;3H")
        with patch.object(typing_speed, "read_screen", return_value=home):
            self.meter.sample("one", 2)
        self.assertEqual(self.sample("one two.", 3), "40 wpm")

    def test_does_not_read_scrollback_outside_fullscreen(self):
        with patch("subprocess.run") as command:
            command.return_value.stdout = '{"screen":"main"}'
            self.assertIsNone(self.meter.sample("one", 0))
            self.assertEqual(command.call_count, 1)
