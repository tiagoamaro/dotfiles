import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import statusline
import turn_perf
from test_statusline import plain


def event(kind, **fields):
    return {"type": "event_msg", "payload": {"type": kind, "turn_id": "a", **fields}}


def item(kind, start):
    return event("item_completed", item={"type": kind}, started_at_ms=start, thread_id="one")


def usage(second, tokens):
    return {"type": "token_usage_record", "timestamp": f"1970-01-01T00:00:{second:02}Z",
            "payload": {"turn_id": "a", "thread_id": "one", "usage": {"output_tokens": tokens}}}


DONE = event("task_complete", time_to_first_token_ms=1400)
SAMPLE = [
    item("Reasoning", 1000), item("AgentMessage", 2000), usage(4, 100),
    item("CommandExecution", 4000), usage(15, 300),
    item("AgentMessage", 20000), usage(27, 420), DONE,
]


class PerformanceTest(unittest.TestCase):
    def test_weights_requests_by_generation_time_and_skips_untimed_tool_calls(self):
        self.assertEqual(turn_perf.summarize(SAMPLE, "one", "a"), (1400, 52.0))

    def test_excludes_other_threads_and_turns(self):
        other = usage(2, 1000)
        other["payload"]["thread_id"] = "other"
        events = [item("AgentMessage", 1000), other, usage(3, 40),
                  event("task_complete", turn_id="another", time_to_first_token_ms=999), DONE]
        self.assertEqual(turn_perf.summarize(events, "one", "a"), (1400, 20.0))

    def test_no_incomplete_or_invented_measurements(self):
        self.assertIsNone(turn_perf.summarize(SAMPLE[:-1], "one", "a"))
        events = [item("AgentMessage", 2000), usage(2, 80), usage(4, 40), DONE]
        self.assertEqual(turn_perf.summarize(events, "one", "a"), (1400, None))
        self.assertEqual(turn_perf.summarize([usage(4, 40), DONE], "one", "a"), (1400, None))

    def test_footer_uses_latest_completed_turn_in_this_home(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            path = home / "sessions" / "rollout.jsonl"
            path.parent.mkdir()
            start = b"earlier data\n"
            records = start + b"".join(json.dumps(e).encode() + b"\n" for e in SAMPLE)
            path.write_bytes(records + b"unfinished")
            with closing(sqlite3.connect(home / "state_5.sqlite")) as db, db:
                db.execute("CREATE TABLE threads(id, rollout_path)")
                db.execute("INSERT INTO threads VALUES ('one', ?)", (str(path),))
            with closing(sqlite3.connect(home / "thread_history_1.sqlite")) as db, db:
                db.execute("CREATE TABLE thread_turns(thread_id, turn_id, status, rollout_ordinal, "
                           "rollout_byte_offset, rollout_end_byte_offset)")
                db.execute("INSERT INTO thread_turns VALUES ('one','a','completed',1,?,?)",
                           (len(start), len(records)))
                db.execute("INSERT INTO thread_turns VALUES ('one','b','inProgress',2,?,NULL)",
                           (len(records),))
            with patch.object(statusline, "CODEX_HOME", home):
                tree = statusline.render({"thread": {"id": "one"}})
                self.assertIn("[TTFT 1.4s · TPS ~52.0]", plain(tree))
                self.assertNotIn("TTFT", plain(statusline.render({"thread": {"id": "two"}})))
                self.assertIsNone(turn_perf.latest(home / "missing", "one"))
                self.assertFalse((home / "missing").exists())
