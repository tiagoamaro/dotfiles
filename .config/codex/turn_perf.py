"""Read just the last completed turn from the local Codex CLI history."""

import json
import sqlite3
from contextlib import closing
from datetime import datetime
from functools import lru_cache
from pathlib import Path


def summarize(records, thread_id, turn_id):
    """Return Codex's turn TTFT in ms and approximate output tokens per generation second."""
    first = None
    tokens = elapsed = 0
    for record in records:
        payload = record["payload"]
        if payload.get("turn_id") != turn_id or payload.get("thread_id", thread_id) != thread_id:
            continue
        if record["type"] == "token_usage_record":
            # Each usage record closes a model request, before local tool execution.
            # A tool-only request may have no timestamped model output. Skip both
            # its tokens and its time, as in Claude's turn-perf mod.
            count = (payload.get("usage") or {}).get("output_tokens")
            if first is not None and count and count > 0:
                stamp = datetime.fromisoformat(record["timestamp"].replace("Z", "+00:00"))
                duration = round(stamp.timestamp() * 1000) - first
                if duration > 0:
                    elapsed += duration
                    tokens += count
            first = None
        elif record["type"] == "event_msg":
            if payload["type"] == "item_completed":
                kind = payload["item"]["type"]
                if first is None and kind in ("AgentMessage", "Reasoning"):
                    first = payload.get("started_at_ms")
            elif payload["type"] == "task_complete":
                return payload.get("time_to_first_token_ms"), tokens * 1000 / elapsed if elapsed else None
    return None


def lookup(db, query, thread_id):
    # Never create a database or wait on a writer for a footer refresh.
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=0)) as connection:
        return connection.execute(query, (thread_id,)).fetchone()


def records(stream, start, end):
    stream.seek(start)
    while stream.tell() < end:
        line = stream.readline(end - stream.tell())
        if not line:
            return
        # Skip tool results, prompts and other large records without decoding them.
        header = line[:512]
        if b'"token_usage_record"' in header or b'"task_complete"' in header or (
            b'"item_completed"' in header and (b'"AgentMessage"' in header or b'"Reasoning"' in header)
        ):
            yield json.loads(line)


@lru_cache(maxsize=32)
def read_turn(home, thread_id, turn_id, start, end):
    row = lookup(home / "state_5.sqlite", "SELECT rollout_path FROM threads WHERE id=?", thread_id)
    if not row:
        return None
    path = Path(row[0]).resolve()
    if not path.is_relative_to((home / "sessions").resolve()) or path.suffix != ".jsonl":
        return None
    with path.open("rb") as stream:
        return summarize(records(stream, start, end), thread_id, turn_id)


def latest(home, thread_id):
    if not thread_id:
        return None
    try:
        # Codex 0.177 stores byte ranges per turn. The active turn can still be
        # streaming, so select the most recent completed one for this thread.
        row = lookup(home / "thread_history_1.sqlite", """
            SELECT turn_id, rollout_byte_offset, rollout_end_byte_offset
            FROM thread_turns WHERE thread_id=? AND status='completed'
            ORDER BY rollout_ordinal DESC LIMIT 1
        """, thread_id)
        if row and 0 <= row[1] < row[2]:
            return read_turn(home, thread_id, *row)
    except (sqlite3.Error, OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError):
        # Missing/rotating files or a different history schema must not stop the footer.
        return None
    return None
