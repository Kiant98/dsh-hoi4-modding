"""Shared CLI metadata and non-destructive local report output."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path


def version():
    front = (Path(__file__).resolve().parents[1] / "SKILL.md").read_text(encoding="utf-8-sig")
    return re.search(r'(?m)^  version: "([^"]+)"$', front.partition("\n---")[0])[1]


def configure(parser):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser.add_argument("--version", action="version", version=f"hoi4-modding {version()}")


def save_report(path, data, game=None):
    path = Path(path)
    if game and path.resolve().is_relative_to(Path(game).resolve()):
        raise ValueError("请把报告输出到游戏目录以外")
    body = json.dumps(data, ensure_ascii=False, indent=2)
    with path.open("x", encoding="utf-8") as stream:
        stream.write(body + "\n")
