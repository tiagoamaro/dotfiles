"""Local Codex footer. The stdio MCP adapter follows the CLI's create-statusline starter."""

import json
import os
import re
import subprocess
import sys
import time
from calendar import SATURDAY
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path

import turn_perf
import typing_speed

HOME_LABEL = "default"
METER = typing_speed.Meter(None)
CODEX_HOME = Path.home() / ".codex"
URI = "ui://codex-footer/footer"
TOOL = {
    "name": "statusline",
    "title": "Shared Codex footer",
    "description": "Show thread, slot, checkout, context, usage pace and model in the Codex footer.",
    "inputSchema": {"type": "object", "properties": {}},
    "_meta": {
        "openai/ui": {"entrypoints": [{"type": "statusline", "resourceUri": URI}]}
    },
}

MUTED = "#808080"
GREEN = "#87af87"
SLOT_PS_TIMEOUT = 0.5
MINUTE = 60
HOUR = 60 * MINUTE
DAY = 24 * HOUR
FIVE_HOUR_MINUTES = 5 * HOUR // MINUTE
WEEK_MINUTES = 7 * DAY // MINUTE
FIVE_HOUR_WARMUP = 10 * MINUTE
REPO_ALIASES = {"analytics": "tc", "tc/sharejs": "tc", "sharejs": "ShareJS"}
REFERENCE = re.compile(
    r"(?P<issue>[Tt][Cc]-[0-9]+)|(?<![\w./-])(?:conversation/)?"
    r"(?P<repo>tc-donations|tc-ops|tc-share|tc-analytics|tc-data-client|tc|analytics|(?i:tc/sharejs|sharejs)|"
    r"docs|brand-kit|docker-images|buildkite-agent-metrics-logger|user-analytics-events-collector|"
    r"carlton|gauges-api|dill|apple-news|secret-manager-notifier|gke-cluster-notifier|"
    r"buildkite-agents|prototype-playground)#(?P<number>[0-9]+)"
)


def text(*children, **props):
    return {"type": "text", "props": props, "children": list(children)}


def segment(*children):
    return text("[", *children, "]", color=MUTED, preserveWhitespace=True)


def thread_name(name):
    parts = []
    start = 0
    for match in REFERENCE.finditer(name):
        if match["issue"]:
            href = "https://linear.app/theconversation/issue/" + match["issue"].upper()
        else:
            repo = REPO_ALIASES.get(match["repo"].lower(), match["repo"])
            href = f"https://github.com/conversation/{repo}/issues/{match['number']}"
        parts.extend([name[start:match.start()],
                      {"type": "link", "props": {"href": href}, "children": [match[0]]}])
        start = match.end()
        if len(parts) >= 32:
            break
    return segment(text(*parts, name[start:], color="#afafd7"))


@lru_cache(maxsize=8)
def checkout(cwd, refresh):
    # Codex reads every second. Recheck Git at Claude's 10-second cadence.
    try:
        def git(*args):
            return subprocess.check_output(
                ["git", "--no-optional-locks", "-C", cwd, *args],
                stderr=subprocess.DEVNULL, timeout=0.5, text=True, errors="replace"
            ).strip()

        branch = git("branch", "--show-current")
        git_dir = Path(git("rev-parse", "--absolute-git-dir"))
        if git_dir.parent.name == "worktrees":
            return f"{branch or 'HEAD'}:{git_dir.name}"
        return branch
    except (OSError, subprocess.SubprocessError):
        return ""


def slot_owner_alive(lock):
    # Sandboxed takes can lack a PID. In that case only release ends the lock.
    try:
        pid, start = (lock / "pid").read_text().split(maxsplit=1)
    except FileNotFoundError:
        return True
    if not pid.isdecimal():
        return False
    actual = subprocess.check_output(
        ["ps", "-o", "lstart=", "-p", pid], text=True,
        stderr=subprocess.DEVNULL, timeout=SLOT_PS_TIMEOUT
    )
    return " ".join(actual.split()) == start.strip()


def held_slots(thread_id):
    if not thread_id:
        return []
    slots = Path.home() / ".claude/slots/tc"
    names = []
    for marker in slots.glob("*/codex-thread"):
        lock = marker.parent
        if not re.fullmatch(r"main|workbench-[0-9]+", lock.name):
            continue
        try:
            if marker.read_text().strip() != thread_id or (lock / "released").exists():
                continue
            if slot_owner_alive(lock):
                names.append(lock.name)
        except (OSError, ValueError, subprocess.SubprocessError):
            # A slot can change hands during a refresh.
            continue
    return sorted(names, key=lambda name: (len(name), name))


def compact(count):
    for divisor, suffix in ((1_000_000, "M"), (1_000, "k")):
        if count >= divisor:
            return f"{count / divisor:.1f}".removesuffix(".0") + suffix
    return str(count)


def warning(used, normal):
    return "red" if used >= 95 else "yellow" if used >= 80 else normal


def context_segment(ctx):
    used, size = ctx.get("used_tokens"), ctx.get("context_window_size")
    percent = ctx.get("used_percentage")
    counts = ""
    if used is not None and size:
        # Print the share of the displayed counts. Warn using Codex's compaction estimate.
        full = 100 * used / size
        counts = f" {compact(used)}/{compact(size)}"
    elif percent is not None:
        full = percent
    else:
        return None
    color = warning(percent if percent is not None else full, GREEN)
    return segment(text(f"ctx:{max(0, 100 - full):.0f}%", color=color), counts)


def reset_date(reset):
    day = reset.day
    suffix = "th" if 11 <= day <= 13 else {1: "st", 2: "nd", 3: "rd"}.get(day % 10, "th")
    return f"{day}{suffix} {reset:%b %H:%M}"


def weekday_seconds(start, end):
    """Count Monday through Friday in local time, including partial days."""
    seconds = 0
    while start < end:
        day = datetime.fromtimestamp(start).date()
        midnight = datetime.combine(day + timedelta(days=1), datetime.min.time())
        stop = min(end, midnight.timestamp())
        if day.weekday() < SATURDAY:
            seconds += stop - start
        start = stop
    return seconds


def quota(window, now, scope):
    minutes = window["window_minutes"]
    used, reset = window["used_percent"], window.get("resets_at")
    weekly = minutes == WEEK_MINUTES
    if weekly:
        label = "7d"
        seconds, warmup, normal = DAY, HOUR, "#af87ff"
    else:
        label = "5h"
        seconds, warmup, normal = HOUR, FIVE_HOUR_WARMUP, "white"
    color = warning(used, normal)
    usage = f"{label}:{used:.0f}%"
    parts = [text(scope + " ", color="#d7875f")] if scope else []

    def add_budget(unit, suffix, elapsed, remaining):
        budget = round(max(0, 100 - used) / max(1, remaining / seconds))
        parts.append(text(f"{budget}% per {unit}", color=color))
        if elapsed >= warmup and used >= 2:
            pace = used * seconds / elapsed
            tint = "red" if pace >= 1.5 * budget else "yellow" if pace > budget else MUTED
            parts.append(text(f" vs ~{pace:.1f}%/{suffix} now", color=tint))
        parts.append(" | ")

    if reset is not None:
        start = reset - minutes * MINUTE
        if weekly:
            add_budget("day", "d", now - start, reset - now)
            add_budget("weekday", "wd", weekday_seconds(start, now), weekday_seconds(now, reset))
        else:
            add_budget("hour", "h", now - start, reset - now)
        date = datetime.fromtimestamp(reset)
        usage += " @ " + (reset_date(date) if weekly else date.strftime("%H:%M"))
    return segment(*parts, text(usage, color=color))


def limits(snapshots, now):
    # Identify windows by duration, not their position in the account snapshot.
    for snapshot in sorted(snapshots, key=lambda item: item["limit_id"] != "codex"):
        scope = ""
        if snapshot["limit_id"] != "codex":
            scope = snapshot.get("limit_name") or snapshot["limit_id"]
        windows = (snapshot.get("primary_limit"), snapshot.get("secondary_limit"))
        for minutes in (FIVE_HOUR_MINUTES, WEEK_MINUTES):
            for window in windows:
                if not window or window.get("window_minutes") != minutes:
                    continue
                if window.get("resets_at") is not None and window["resets_at"] <= now:
                    continue
                if scope and window["used_percent"] < 5:
                    continue
                yield quota(window, now, scope[:48])


def performance_segment(thread_id):
    result = turn_perf.latest(CODEX_HOME, thread_id)
    if not result:
        return None
    ttft, tps = result
    parts = []
    if ttft is not None:
        parts.append(text(f"TTFT {ttft / 1000:.1f}s", color="#22d3ee"))
    if tps is not None:
        if parts:
            parts.append(" · ")
        parts.append(text(f"TPS ~{tps:.1f}", color="#a3e635"))
    return segment(*parts) if parts else None


def render(state):
    thread = state.get("thread", {})
    cwd = thread.get("workspace", {}).get("cwd", "")
    model = thread.get("model", {})
    items = []
    if name := thread.get("name"):
        items.append(thread_name(name[:300]))
    items.extend([text("$", weight="bold"), segment(HOME_LABEL)])
    if speed := METER.sample(thread.get("id"), time.monotonic()):
        items.append(segment(speed))
    if profile := state.get("config", {}).get("profile"):
        items.append(segment(profile))
    if slots := held_slots(thread.get("id")):
        items.append(segment(text("slot " + ", ".join(slots), color="#d7af5f")))
    if cwd and (branch := checkout(cwd, int(time.monotonic() // 10))):
        items.append(segment(text(branch[:200], color=GREEN)))
    if context := context_segment(thread.get("usage", {}).get("context", {})):
        items.append(context)
    if performance := performance_segment(thread.get("id")):
        items.append(performance)
    for limit in limits(state.get("account", {}).get("rate_limits", []), time.time()):
        items.append(limit)
        if len(items) >= 12:
            break
    if title := model.get("display_name"):
        if effort := model.get("reasoning_level"):
            title += " " + effort
        if model.get("service_tier") in ("fast", "priority"):
            title += " fast"
        items.append(segment(text(title, color="status-model")))
    if cwd:
        path = Path(cwd)
        if path.is_relative_to(Path.home()):
            path = Path("~") / path.relative_to(Path.home())
        items.append(text(str(path), color="#0087ff", weight="bold"))
    return {"type": "row", "props": {"gap": 1, "rowGap": 0, "wrap": "wrap"}, "children": items}


def respond(method, params):
    if method == "initialize":
        return {
            "protocolVersion": "2025-06-18",
            "capabilities": {"tools": {}, "resources": {}},
            "serverInfo": {"name": "codex-footer", "version": "1.0"},
        }
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": [TOOL]}
    if method == "tools/call":
        if params.get("name") != TOOL["name"]:
            raise ValueError("Unknown tool name")
        return {
            "content": [{"type": "text", "text": f"The statusline resource is {URI}."}]
        }
    if method == "resources/list":
        return {
            "resources": [
                {"name": "footer", "uri": URI, "mimeType": "application/json"}
            ]
        }
    if method == "resources/templates/list":
        return {"resourceTemplates": []}
    if method == "resources/read":
        if params.get("uri") != URI:
            raise ValueError("Unknown resource URI")
        state = params.get("_meta", {}).get("com.openai/codex-statusline-state", {})
        return {
            "contents": [
                {
                    "uri": URI,
                    "mimeType": "application/json",
                    "text": json.dumps(render(state), ensure_ascii=False),
                }
            ]
        }
    raise KeyError(method)


def main():
    for line in sys.stdin.buffer:
        reply = {"jsonrpc": "2.0", "id": None}
        try:
            request = json.loads(line)
            if not isinstance(request, dict) or not isinstance(
                request.get("method"), str
            ):
                reply["error"] = {"code": -32600, "message": "Invalid request"}
            elif "id" not in request:
                continue
            else:
                reply["id"] = request["id"]
                reply["result"] = respond(request["method"], request.get("params", {}))
        except json.JSONDecodeError:
            reply["error"] = {"code": -32700, "message": "Parse error"}
        except KeyError:
            reply["error"] = {"code": -32601, "message": "Method not found"}
        except (TypeError, ValueError, AttributeError):
            reply["error"] = {"code": -32602, "message": "Invalid parameters"}
        print(json.dumps(reply), flush=True)


if __name__ == "__main__":
    if os.environ.get("CODEX_WPM", "1") != "0":
        METER = typing_speed.Meter(os.environ.get("REX_BLOCK"))
    if len(sys.argv) > 1:
        HOME_LABEL = sys.argv[1]
    if len(sys.argv) > 2:
        CODEX_HOME = Path(sys.argv[2]).resolve()
    main()
