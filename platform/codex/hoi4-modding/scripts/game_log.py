#!/usr/bin/env python3
"""Stream game.log without retaining log lines. Optional AXT1 support requires no plugin."""
from __future__ import annotations

import argparse
import re
from collections import Counter
from pathlib import Path

import _paths
from _reports import configure, save_report, version

HEAD = re.compile(rb"\[([^\]]+)\]\[([^\]]+)\](?:\[([^\]]+)\])?:[ \t]*")
LAUNCH = re.compile(rb"\[\[\s*Launching\s+.*?game\s*\]\]", re.I)
SIGNALS = re.compile(rb"\b(?:errors?|failed|malformed|unknown|exception|invalid|undefined|unexpected|"
                     rb"missing|warnings?|fatal|oos|crash|cannot|went wrong|no valid|does not exist)\b", re.I)
PART = re.compile(rb"AXT1 S TAG=(\S+) PART=(\d{1,6})/(\d{1,6})(?:\s|\|)")
ACTION = re.compile(rb"\bACTION=([A-Za-z0-9_]+)")


def text(value):
    return value.decode("utf-8", errors="replace")


class Axt:
    """One stream per launch. Parts should be contiguous for each country snapshot."""
    def __init__(self):
        self.kinds = Counter()
        self.actions = Counter()
        self.complete = Counter()
        self.broken = Counter()
        self.dates = set()
        self.open = None
        self.examples = []
        self.last_complete = None

    def issue(self, reason, n):
        self.broken[reason] += 1
        if len(self.examples) < 10:
            self.examples.append({"line": n, "reason": reason})

    def accept(self, msg, n, date):
        kind = text(msg[5:6])
        self.kinds[kind] += 1
        if not msg.endswith(b"|END") or msg.count(b"AXT1 ") != 1:
            self.issue("bad_frame", n)
            self.open = None
            return
        if kind == "W":
            action = ACTION.search(msg)
            if action:
                self.actions[text(action[1])] += 1
            return
        if kind != "S":
            return
        match = PART.match(msg)
        if not match:
            self.issue("missing_part", n)
            self.open = None
            return
        tag, part, total = match[1], int(match[2]), int(match[3])
        if not 1 <= part <= total:
            self.issue("invalid_part", n)
            self.open = None
            return
        if part == 1:
            if self.open:
                self.issue("unfinished_previous", n)
        elif self.open != (date, tag, part, total):
            self.issue("out_of_sequence", n)
            self.open = None
            return
        if part == total:
            self.complete[total] += 1
            self.dates.add(date)
            self.last_complete = {"line": n, "date": date}
            self.open = None
        else:
            self.open = date, tag, part + 1, total

    def finish(self, end):
        if self.open:
            self.issue("incomplete_tail", end)
        return dict(types=dict(self.kinds), actions=dict(self.actions),
                    complete_snapshots=sum(self.complete.values()), sizes=dict(self.complete),
                    sample_times=len(self.dates), last_snapshot=self.last_complete,
                    issues=dict(self.broken), examples=self.examples)


def new_session(start, launch):
    return dict(start_line=start, launch_line=launch, first_date=None, last_date=None,
                telemetry_lines=0, signal_count=0, signal_examples=[], matches=[])


def inspect(path, axt1=False, timeline=None):
    path = Path(path)
    sessions = []
    session = new_session(1, None)
    telemetry = Axt() if axt1 else None
    stats = Counter()
    matched = set()

    def finish(end):
        session.pop("_reset", None)
        session["end_line"] = end
        if telemetry and telemetry.kinds:
            session["axt1"] = telemetry.finish(end)
        sessions.append(session)

    n = 0
    with path.open("rb") as handle:
        for n, raw in enumerate(handle, 1):
            line = raw.rstrip(b"\r\n")
            if n == 1:
                line = line.removeprefix(b"\xef\xbb\xbf")
            first = HEAD.match(line)
            second = HEAD.match(line, first.end()) if first else None
            if second:
                stats["double_headers"] += 1
                if first[2] != second[2]:
                    stats["date_disagreements"] += 1
                if first[0] != second[0]:
                    stats["different_headers"] += 1
            h = second or first
            msg = line[h.end():] if h else line
            if not msg:
                stats["empty"] += 1
                continue
            # Keep the reset timestamp in the outgoing session. The next game's
            # history executes before its Launching marker and rewinds the date.
            if session.pop("_reset", False):
                finish(n - 1)
                session = new_session(n, None)
                telemetry = Axt() if axt1 else None
                matched.clear()
            if msg.startswith(b"Resetting gamestate"):
                session["_reset"] = True
            if b"Launching" in msg and LAUNCH.search(msg):
                if session["launch_line"] is not None or session["telemetry_lines"]:
                    finish(n - 1)
                    session = new_session(n, n)
                    telemetry = Axt() if axt1 else None
                    matched.clear()
                else:
                    session["launch_line"] = n
            date = text(h[2]) if h else ""
            # The reset notice can still carry the previous campaign's final date.
            if date and date != "no_game_date" and msg.strip() != b"Resetting game":
                session["first_date"] = session["first_date"] or date
                session["last_date"] = date
            is_frame = msg.startswith(b"AXT1 ")
            if is_frame:
                stats["telemetry_lines"] += 1
                session["telemetry_lines"] += 1
                if telemetry:
                    telemetry.accept(msg, n, date)
                if not msg.startswith(b"AXT1 W "):
                    continue
            elif SIGNALS.search(msg):
                session["signal_count"] += 1
                if len(session["signal_examples"]) < 20:
                    session["signal_examples"].append(dict(line=n, date=date, text=text(msg[:240])))
            if timeline and date:
                key = (text(h[1]), date)
                if key in timeline and key not in matched:
                    matched.add(key)
                    session["matches"].append(dict(line=n, time=key[0], date=date,
                                                    message=text(msg[:180]), error_counts=dict(timeline[key])))
    if n:
        finish(n)
    return {"skill_version": version(), "log": str(path), "lines": n,
            "telemetry_lines": stats["telemetry_lines"], "double_headers": stats["double_headers"],
            "date_disagreements": stats["date_disagreements"], "different_headers": stats["different_headers"],
            "empty": stats["empty"], "sessions": sessions}


def display(data):
    print(f"game.log 共 {data['lines']} 行，双时间头 {data['double_headers']}，"
          f"内外日期不同 {data['date_disagreements']}，遥测 {data['telemetry_lines']}")
    for n, session in enumerate(data["sessions"], 1):
        print(f"  片段 {n}  L{session['start_line']}–{session['end_line']}  "
              f"{session['first_date']}–{session['last_date']}  可疑文本 {session['signal_count']}，"
              f"与错误日志同刻 {len(session['matches'])} 处")
        if "axt1" in session:
            a = session["axt1"]
            print(f"  AXT1 完整快照 {a['complete_snapshots']}  采样时点 {a['sample_times']}  异常 {a['issues']}")
        for event in session["signal_examples"][:3]:
            print(f"  L{event['line']} {event['text'][:140]}")
    print("日志中的可疑文本及同刻记录是调查线索，需核对脚本来源和触发条件。")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    configure(parser)
    parser.add_argument("log", type=Path)
    parser.add_argument("--axt1", action="store_true", help="核对遥测分段和顺序")
    parser.add_argument("--json", type=Path, help="另存为新文件")
    args = parser.parse_args(argv)
    try:
        result = inspect(args.log, args.axt1)
        display(result)
        if args.json:
            save_report(args.json, result, _paths.find_game_dir())
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
