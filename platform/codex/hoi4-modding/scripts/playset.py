"""Read launcher entries and correlate them with session evidence. Never activate mods."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pdx_parser as pdx


def target_path(raw, user):
    path = Path(raw.replace("\\", "/")).expanduser()
    return (path if path.is_absolute() else user / path).resolve()


def launcher_entries(user):
    if not user:
        return []
    enabled = set()
    try:
        value = json.loads((user / "dlc_load.json").read_text(encoding="utf-8-sig"))
        if isinstance(value, dict) and isinstance(value.get("enabled_mods"), list):
            enabled = {str(e).replace("\\", "/").casefold() for e in value["enabled_mods"]}
    except (ValueError, OSError):
        pass
    result = []
    for file in sorted((user / "mod").glob("*.mod")):
        try:
            tree, _ = pdx.parse_file(file)
            raw = tree.first_scalar("path")
            root = target_path(raw, user) if raw else None
        except (OSError, ValueError, RuntimeError):
            continue
        rel = "mod/" + file.name
        result.append({"entry": rel, "name": tree.first_scalar("name") or "",
                       "root": str(root) if root else "", "configured": rel.casefold() in enabled,
                       "replace": list(tree.all_scalars("replace_path"))})
    return sorted(result, key=lambda entry: not entry["configured"])


def matching_entry(mod, user):
    for item in launcher_entries(user):
        if item["root"] and Path(item["root"]) == mod.resolve():
            return user / item["entry"]
    return None


def session_info(directory):
    info = {"version": "", "checksum": "", "mods": [], "dlcs": [], "loaded_ai_files": []}
    for name in ("system.log", "setup.log"):
        file = directory / name
        if not file.is_file():
            continue
        with file.open(encoding="utf-8-sig", errors="replace") as stream:
            for line in stream:
                if name == "system.log":
                    match = re.search(r"\bActive (Mod|DLC):\s*(.+)", line)
                    if match:
                        key = "mods" if match[1] == "Mod" else "dlcs"
                        info[key].append(match[2].strip())
                    match = re.search(r"(?:^|\]:)\s*Version:.*?\bv?(\d+\.\d+(?:\.\d+){0,2})[^(]*(?:\(([^)]+)\))?", line)
                    if match:
                        info.update(version=match[1], checksum=match[2] or "")
                elif "AI strategies loaded" in line:
                    match = re.search(r"""AI strategies loaded ['"]([^'"]+)""", line)
                    if match:
                        info["loaded_ai_files"].append(match[1].replace("\\", "/"))
    for key in ("mods", "dlcs", "loaded_ai_files"):
        info[key] = list(dict.fromkeys(info[key]))
    return info


def summarize(directory, user, game=None):
    info = session_info(directory)
    entries = launcher_entries(user)
    active = []
    uncertain = []
    for name in info["mods"]:
        candidates = [e for e in entries if e["name"] == name]
        if len(candidates) > 1:
            chosen = [e for e in candidates if e["configured"]]
            if len(chosen) == 1:
                candidates = chosen
        if len(candidates) != 1 or not candidates[0]["root"]:
            uncertain.append(name)
            continue
        entry = candidates[0].copy()
        root = Path(entry["root"])
        if not root.is_dir():
            uncertain.append(name)
            continue
        desc = root / "descriptor.mod"
        if desc.is_file():
            tree, _ = pdx.parse_file(desc)
            entry["replace"] = sorted(set(entry["replace"] + tree.all_scalars("replace_path")))
        entry["loaded_ai"] = [p for p in info["loaded_ai_files"] if safe_rel(p) and (root / p).is_file()]
        active.append(entry)
    info.update(resolved=active, unresolved=uncertain,
                configured_entries=[e["entry"] for e in entries if e["configured"]])
    if game:
        info["game_root"] = str(game)
    return info


def safe_rel(name):
    path = Path(name)
    return bool(name) and not path.is_absolute() and not path.drive and ".." not in path.parts


def source_info(name, session):
    """Return candidates only. Current configured files may differ from historical sessions."""
    if not safe_rel(name):
        return {}
    if name.lower().endswith(".mod"):
        if any(e["entry"].casefold() == name.casefold() for e in session["resolved"]):
            status = "active"
        elif session["mods"] and not session["unresolved"]:
            status = "scanned_only"
        else:
            status = "unconfirmed"
        return {"entry_status": status}
    files, replaced = [], []
    for entry in session["resolved"]:
        if (Path(entry["root"]) / name).is_file():
            files.append(entry["name"])
        for folder in entry["replace"]:
            base = folder.replace("\\", "/").strip("/")
            if base and (name == base or name.startswith(base + "/")):
                replaced.append(entry["name"])
                break
    game = session.get("game_root")
    return {"base_file": bool(game and (Path(game) / name).is_file()) if game else None,
            "mod_files": files, "replace_path": replaced}
