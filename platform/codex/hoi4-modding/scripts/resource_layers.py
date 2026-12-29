"""Resolve resource origins before checking literal references. No launcher writes."""
from __future__ import annotations

from collections import Counter, defaultdict
from pathlib import Path
import re

import pdx_parser as pdx
from playset import safe_rel


def normal(rel):
    return rel.replace("\\", "/").strip("/").casefold()


def covers(folder, rel):
    return rel == folder or rel.startswith(folder + "/")


def replacements(root):
    desc = root / "descriptor.mod"
    if not desc.is_file():
        return ()
    tree, _ = pdx.parse_file(desc)
    return tuple(dict.fromkeys(normal(p) for p in tree.all_scalars("replace_path")
                               if normal(p) and safe_rel(p.replace("\\", "/"))))


def sprite_names(text):
    # Remove only comments outside quoted strings. Keep repeated definitions.
    clean = re.sub(r'"(?:\\.|[^"\\\n])*"|#[^\n]*',
                   lambda m: "" if m[0].startswith("#") else m[0], text)
    return set(re.findall(r'\bname\s*=\s*"?((?:GFX_)[\w.\-]+)', clean))


def layer_files(root, kind):
    targets = {"sprites": (("interface", "*.gfx"), ("gfx", "*.gfx")),
               "events": (("events", "*.txt"),),
               "loc": (("localisation", "*.yml"),)}
    for folder, glob in targets[kind]:
        for path in sorted((root / folder).rglob(glob)):
            if path.is_file():
                yield path


def dependency_ids(path, kind):
    if kind == "sprites":
        return sprite_names(path.read_text(encoding="utf-8-sig", errors="replace"))
    if kind == "loc":
        return set(re.findall(r'(?m)^[ \t]*([\w@.\-]+):\d*[ \t]+',
                              path.read_text(encoding="utf-8-sig", errors="replace")))
    tree, _ = pdx.parse_file(path)
    return {e.block.first_scalar("id") for e in tree.pairs()
            if e.key in {"country_event", "news_event", "state_event", "unit_leader_event",
                         "operative_leader_event"} and e.block and e.block.first_scalar("id")}


class ResourceView:
    """Lower layers first. Same-path masking is separate from duplicate-ID checks."""

    def __init__(self, game, vanilla, dependencies, mod):
        deps = [Path(x).resolve() for x in dependencies]
        if any(not p.is_dir() or p == mod or p == game for p in deps) or len(set(deps)) != len(deps):
            raise ValueError("--dependency 应给出不同的已有依赖目录，不能与游戏或待检查目录相同")
        roots = ([game] if game and vanilla else []) + deps + [mod]
        self.layers = [(root, replacements(root) if root != game else ()) for root in roots]
        self.external = {}
        self.hidden = defaultdict(list)
        counts = Counter()
        examples = []
        for kind in ("sprites", "loc", "events"):
            # The persisted index is immutable. Only file metadata is copied here.
            original = vanilla.get("origins", {}).get(kind, {})
            files = {normal(p): (str(game), p, ids) for p, ids in original.items()}
            for root, folders in self.layers:
                if root == game:
                    continue
                additions = {normal(p.relative_to(root).as_posix()): p for p in layer_files(root, kind)}
                for key in list(files):
                    mask = next((f for f in folders if covers(f, key)), None)
                    if key not in additions and not mask:
                        continue
                    source, rel, ids = files.pop(key)
                    reason = "same_path" if key in additions else "replace_path"
                    counts[reason] += 1
                    note = {"type": kind, "path": rel, "source": source, "by": str(root),
                            "reason": reason, "folder": mask}
                    if len(examples) < 20:
                        examples.append(note)
                    if kind == "sprites":
                        for key_id in ids:
                            self.hidden[key_id].append(note)
                # Local definitions are collected separately with line numbers.
                if root != mod:
                    for key, path in additions.items():
                        files[key] = (str(root), path.relative_to(root).as_posix(), dependency_ids(path, kind))
            ids = {token for _, _, entries in files.values() for token in entries}
            if kind not in vanilla.get("origins", {}):
                ids.update(vanilla.get(kind, ()))
            self.external[kind] = ids
        self.summary = {
            "order": [str(p) for p in roots], "same_path": counts["same_path"],
            "replace_path": counts["replace_path"], "examples": examples,
            "scope": ["sprites", "textures", "events", "localisation"],
            "base_index": bool(vanilla), "dependencies": len(deps),
        }

    def texture(self, raw):
        rel = raw.replace("\\", "/")
        if not safe_rel(rel) or ":" in rel:
            return "invalid"
        for root, folders in reversed(self.layers):
            path = root / rel
            if path.is_file():
                return "present"
            if any(covers(folder, normal(rel)) for folder in folders):
                return "masked"
        return "unknown"

    def gui_containers(self, wanted):
        """Search only when a mod uses scripted GUIs and only parse candidate files."""
        files = {}
        for root, masks in self.layers:
            if masks:
                files = {rel: p for rel, p in files.items() if not any(covers(f, rel) for f in masks)}
            for path in (root / "interface").rglob("*.gui"):
                files[normal(path.relative_to(root).as_posix())] = path
        containers = set()
        uncertain = []
        for path in files.values():
            raw = path.read_text(encoding="utf-8-sig", errors="replace")
            if not any(name in raw for name in wanted):
                continue
            tree, errors = pdx.parse_text(raw)
            if errors:
                uncertain.append(str(path))
            for e in tree.walk():
                if e.block and e.key.casefold() == "containerwindowtype":
                    name = e.block.first_scalar("name")
                    if name:
                        containers.add(name)
        self.summary["gui_files"] = len(files)
        self.summary["gui_partial"] = sorted(uncertain)
        return containers
