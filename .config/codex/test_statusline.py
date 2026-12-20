import json
import os
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import statusline


NOW = int(datetime(2026, 12, 10, 12).timestamp())
HOUR = 3600
DAY = 24 * HOUR
WEEK = 7 * DAY
WEEK_MINUTES = WEEK // 60


def window(minutes, used, left=None):
    return {"window_minutes": minutes, "used_percent": used,
            "resets_at": NOW + left if left is not None else None}


def plain(node):
    if isinstance(node, str):
        return node
    sep = " " if node["type"] == "row" else ""
    return sep.join(plain(child) for child in node["children"])


def footer(primary=None, secondary=None, thread=None, now=NOW):
    state = {"account": {"rate_limits": [
        {"limit_id": "codex", "primary_limit": primary, "secondary_limit": secondary}
    ]}, "thread": thread or {}}
    with patch("time.time", return_value=now):
        return statusline.render(state)


class StatuslineTest(unittest.TestCase):
    def test_slot_follows_selected_thread_and_release(self):
        with tempfile.TemporaryDirectory() as home, patch.dict(os.environ, HOME=home):
            slots = Path(home) / ".claude/slots/tc"
            for name, owner in (("workbench-10", "one"), ("main", "two"), ("workbench-2", "one")):
                lock = slots / name
                lock.mkdir(parents=True)
                (lock / "codex-thread").write_text(owner + "\n")

            first = plain(footer(thread={"id": "one"}))
            second = plain(footer(thread={"id": "two"}))
            (slots / "workbench-2/released").touch()
            remaining = plain(footer(thread={"id": "one"}))
            (slots / "workbench-10/released").touch()
            released = plain(footer(thread={"id": "one"}))

        self.assertIn("[slot workbench-2, workbench-10]", first)
        self.assertNotIn("main", first)
        self.assertIn("[slot main]", second)
        self.assertNotIn("workbench", second)
        self.assertIn("[slot workbench-10]", remaining)
        self.assertNotIn("[slot ", released)

    def test_slot_ignores_stale_process_and_unassigned_locks(self):
        with tempfile.TemporaryDirectory() as home, patch.dict(os.environ, HOME=home):
            slots = Path(home) / ".claude/slots/tc"
            stale = slots / "workbench-1"
            stale.mkdir(parents=True)
            (stale / "codex-thread").write_text("resumed\n")
            (stale / "pid").write_text(f"{os.getpid()} expired start time\n")
            (slots / "main").mkdir()
            line = plain(footer(thread={"id": "resumed"}))

        self.assertNotIn("[slot ", line)

    def test_budgets_and_local_resets_by_duration(self):
        line = plain(footer(window(10080, 25, 5 * DAY), window(300, 40, 3 * HOUR)))
        self.assertIn("[20% per hour vs ~20.0%/h now | 5h:40% @ 15:00] "
                      "[15% per day vs ~12.5%/d now | "
                      "25% per weekday vs ~12.5%/wd now | 7d:25% @ 15th Dec 12:00]", line)

    def test_partial_data_and_expired_limits(self):
        line = plain(footer(window(300, 12), window(10080, 100, -1)))
        self.assertIn("[5h:12%]", line)
        self.assertNotIn("per hour", line)
        self.assertNotIn("7d", line)
        self.assertNotIn("5h", plain(footer()))

    def test_skip_early_or_noisy_pace(self):
        for sample in (window(300, 10, 5 * HOUR - 599), window(300, 1, HOUR)):
            self.assertNotIn("vs", plain(footer(sample)))

    def test_weekly_pace_requires_one_hour_and_two_percent_used(self):
        before_hour = window(WEEK_MINUTES, 2, WEEK - HOUR + 1)
        below_minimum = window(WEEK_MINUTES, 1, WEEK - HOUR)
        at_threshold = window(WEEK_MINUTES, 2, WEEK - HOUR)

        self.assertNotIn("vs", plain(footer(before_hour)))
        self.assertNotIn("vs", plain(footer(below_minimum)))
        self.assertIn("vs ~48.0%/wd now", plain(footer(at_threshold)))

    def test_weekly_budget_and_pace_pause_over_the_weekend(self):
        thursday_reset = window(WEEK_MINUTES, 30, WEEK)
        saturday = datetime(2026, 12, 12).timestamp()
        sunday_noon = datetime(2026, 12, 13, 12).timestamp()
        monday = datetime(2026, 12, 14).timestamp()

        for now in (saturday, sunday_noon, monday):
            line = plain(footer(thursday_reset, now=now))
            self.assertIn("20% per weekday vs ~20.0%/wd now", line)

    def test_weekend_reset_counts_partial_weekdays_and_keeps_actual_reset(self):
        sunday_reset = window(WEEK_MINUTES, 28, 3 * DAY)
        saturday = datetime(2026, 12, 12).timestamp()

        thursday_line = plain(footer(sunday_reset))
        saturday_line = plain(footer(sunday_reset, now=saturday))
        self.assertIn("48% per weekday vs ~8.0%/wd now | 7d:28% @ 13th Dec 12:00", thursday_line)
        self.assertIn("72% per weekday vs ~5.6%/wd now", saturday_line)

    def test_weekend_start_waits_for_one_weekday_hour(self):
        sunday_reset = window(WEEK_MINUTES, 2, 3 * DAY)
        sunday = datetime(2026, 12, 6, 18).timestamp()
        monday_one_am = datetime(2026, 12, 7, 1).timestamp()

        sunday_line = plain(footer(sunday_reset, now=sunday))
        before_weekday_hour = plain(footer(sunday_reset, now=monday_one_am - 1))
        self.assertIn("15% per day vs ~8.0%/d now | 20% per weekday |", sunday_line)
        self.assertNotIn("/wd now", before_weekday_hour)
        self.assertIn("vs ~48.0%/wd now", plain(footer(sunday_reset, now=monday_one_am)))

    def test_scoped_limits_follow_general_and_skip_low_usage(self):
        snapshots = [
            {"limit_id": "extra", "limit_name": "Extra", "primary_limit": window(300, 4, HOUR),
             "secondary_limit": window(10080, 5, DAY)},
            {"limit_id": "codex", "primary_limit": window(300, 25, HOUR)},
        ]
        general, extra = map(plain, statusline.limits(snapshots, NOW))
        self.assertIn("5h:25%", general)
        self.assertTrue(extra.startswith("[Extra "))
        self.assertIn("7d:5%", extra)

    def test_near_reset_and_over_limit(self):
        line = plain(footer(window(300, 104, 60), window(10080, 90, HOUR)))
        self.assertIn("0% per hour", line)
        self.assertIn("10% per weekday", line)
        self.assertIn("5h:104%", line)

    def test_thresholds_and_pace(self):
        for used, color in [(80, "yellow"), (95, "red")]:
            tree = footer(window(300, used, HOUR))
            self.assertIn(f'"color": "{color}"', json.dumps(tree))
        self.assertIn('"color": "red"', json.dumps(footer(window(300, 45, 4 * HOUR))))

    def test_context_model_and_directory(self):
        thread = {"workspace": {"cwd": "/no/repo"},
                  "model": {"display_name": "GPT", "reasoning_level": "high", "service_tier": "fast"},
                  "usage": {"context": {"used_tokens": 45200, "context_window_size": 1000000,
                                        "used_percentage": 95}}}
        tree = footer(thread=thread)
        self.assertIn("[ctx:95% 45.2k/1M] [GPT high fast] /no/repo", plain(tree))
        self.assertIn('"color": "red"', json.dumps(tree))

    def test_percentage_only_and_zero_usage(self):
        self.assertEqual(plain(statusline.context_segment({"used_percentage": 0})), "[ctx:100%]")
        ctx = {"used_tokens": 0, "context_window_size": 200000}
        self.assertEqual(plain(statusline.context_segment(ctx)), "[ctx:100% 0/200k]")

    @patch("subprocess.check_output", side_effect=["topic\n", "/repo/.git/worktrees/side\n"])
    def test_linked_worktree_is_cached_until_next_refresh(self, git):
        for _ in range(2):
            self.assertEqual(statusline.checkout("/side", 1), "topic:side")
        self.assertEqual(git.call_count, 2)

    def test_sharejs_links_distinguish_fork_and_monorepo(self):
        for label, repo in (("ShareJS#73", "ShareJS"), ("conversation/ShareJS#73", "ShareJS"),
                            ("sharejs#73", "ShareJS"), ("tc/sharejs#73", "tc")):
            with self.subTest(label=label):
                rendered = statusline.thread_name(label)
                self.assertEqual(plain(rendered), f"[{label}]")
                self.assertIn(f"https://github.com/conversation/{repo}/issues/73", json.dumps(rendered))

    def test_resource_tracks_selected_thread_and_links(self):
        tool, = statusline.respond("tools/list", {})["tools"]
        entry, = tool["_meta"]["openai/ui"]["entrypoints"]
        self.assertEqual(entry["type"], "statusline")
        for name in ("tc-42 docs#7", "other"):
            params = {"uri": entry["resourceUri"], "_meta": {
                "com.openai/codex-statusline-state": {"thread": {"name": name}}}}
            content, = statusline.respond("resources/read", params)["contents"]
            self.assertTrue(plain(json.loads(content["text"])).startswith(f"[{name}] $"))
            if name == "other":
                self.assertNotIn("TC-42", content["text"])
            else:
                self.assertIn("https://linear.app/theconversation/issue/TC-42", content["text"])
                self.assertIn("https://github.com/conversation/docs/issues/7", content["text"])
