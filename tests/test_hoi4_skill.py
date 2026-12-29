"""Regression tests using synthetic game and player directories only."""
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO / "platform/codex/hoi4-modding/scripts"), str(REPO / "mcp-server")]
import build_reference
import errorlog_triage
import font_audit
import hoi4_lint as lint
import install_mod
import kb
import new_mod
import scaffolder
import tech_folder_available as flags
import tech_tree_audit
import validators


def put(file, content):
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(content.encode("utf-8"))
    return file


class SkillTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.mod = self.root / "Sample"
        self.game = self.root / "game"
        self.player = self.root / "player"
        self.target = self.player / "mod/Sample"
        self.config = self.player / "dlc_load.json"
        self.settings = put(self.game / "launcher-settings.json", '{"rawVersion":"1.20.2.1"}')
        self.descriptor = put(self.mod / "descriptor.mod", 'name="Sample"\nsupported_version="1.20.*"\n')
        for stream in (contextlib.redirect_stdout, contextlib.redirect_stderr):
            handle = stream(io.StringIO())
            handle.__enter__()
            self.addCleanup(handle.__exit__, None, None, None)

    def install(self, *args, src=None):
        return install_mod.main([str(src or self.mod), "--user-dir", str(self.player), *args])

    def codes(self, vanilla=None):
        return [i.code for i in lint.Linter(self.mod, self.game, vanilla).run().issues]

    def test_install_requires_consent_and_ownership(self):
        self.assertEqual(self.install("--dry-run"), 0)
        self.assertNotEqual(self.install(), 0)
        self.assertFalse(self.player.exists())
        keep = put(self.target / "keep.txt", "keep")
        self.assertNotEqual(self.install("--force", "--yes"), 0)
        self.assertNotEqual(self.install("--uninstall", "--yes"), 0)
        self.assertNotEqual(self.install("--yes", "--force", src=self.target), 0)
        self.assertEqual(keep.read_bytes(), b"keep")

    def test_link_removal_preserves_unrelated_copy(self):
        keep = put(self.target / "keep.txt", "keep")
        self.assertEqual(self.install("--link", "--yes"), 0)
        self.assertEqual(self.install("--uninstall", "--yes"), 0)
        self.assertEqual(keep.read_bytes(), b"keep")
        self.assertTrue(self.descriptor.exists())

    def test_update_and_uninstall_restore_playset_entries(self):
        config = {"enabled_mods": ["mod/other.mod"], "disabled_dlcs": ["x"], "extra": 1}
        put(self.config, json.dumps(config))
        self.assertEqual(self.install("--yes", "--enable"), 0)
        put(self.mod / "file", "new")
        self.assertEqual(self.install("--yes", "--force"), 0)
        self.assertIn("mod/Sample.mod", json.loads(self.config.read_bytes())["enabled_mods"])
        self.assertEqual((self.target / "file").read_bytes(), b"new")
        self.assertEqual(self.install("--yes", "--uninstall"), 0)
        self.assertFalse(self.target.exists())
        self.assertEqual(json.loads(self.config.read_bytes()), config)
        self.assertTrue(self.descriptor.exists())

    def test_bad_config_and_modified_entry_block_writes(self):
        put(self.config, "{")
        self.assertNotEqual(self.install("--yes", "--enable"), 0)
        self.assertFalse(self.target.exists())
        self.assertEqual(self.install("--yes"), 0)
        entry = put(self.target.with_suffix(".mod"), "other")
        self.assertNotEqual(self.install("--yes", "--uninstall"), 0)
        self.assertEqual(entry.read_bytes(), b"other")
        self.assertTrue(self.target.is_dir())

    def test_rollback_after_partial_update(self):
        self.assertEqual(self.install("--yes"), 0)
        put(self.mod / "file", "new")
        rename = Path.rename

        def fail_entry(path, target):
            if path.parent.name == "stage" and path.name == "Sample.mod":
                raise PermissionError("simulated failure")
            return rename(path, target)

        with patch.object(Path, "rename", fail_entry):
            self.assertNotEqual(self.install("--yes", "--force"), 0)
        self.assertFalse((self.target / "file").exists())
        self.assertEqual(self.install("--yes", "--uninstall"), 0)

    def test_skeleton_dual_descriptor_offline_and_existing_outer(self):
        root = self.root / "New"
        args = [str(root), "--game", str(self.game), "--focus", "--no-lint"]
        self.assertEqual(new_mod.main(args), 0)
        for path in (root / "descriptor.mod", root.with_suffix(".mod")):
            self.assertIn(b'1.20.*', path.read_bytes())
        self.assertFalse(lint.Linter(root, self.game, None).run().issues)
        sibling = put(self.root / "Taken.mod", "keep")
        with self.assertRaises(SystemExit):
            new_mod.main([str(self.root / "Taken"), *args[1:]])
        self.assertEqual(sibling.read_bytes(), b"keep")
        self.assertFalse((self.root / "Taken").exists())

    def test_offline_generation_needs_target_and_skips_external_resources(self):
        root = self.root / "Offline"
        with patch.object(new_mod, "find_game_dir", return_value=None):
            with self.assertRaises(SystemExit):
                new_mod.main([str(root)])
            self.assertFalse(root.exists())
            self.assertEqual(new_mod.main([str(root), "--target-version", "1.19", "--focus"]), 0)
        put(root / "interface/icon.gfx", 'spriteTypes = { spriteType = { name = "GFX_SAMPLE" texturefile = "gfx/base.dds" } }')
        report = lint.Linter(root, None, None, target="1.19").run()
        self.assertFalse(report.issues)
        self.assertIn("mod.version_mismatch", [i.code for i in lint.Linter(root, self.game, None).run().issues])

    def test_index_and_in_place_upgrade(self):
        put(self.game / "events/test.txt", "country_event = { id = MIX.1 option = { country_event = { id = MIX.2 } } }")
        put(self.game / "common/national_focus/tree.txt", "shared_focus = { id = S } joint_focus = { id = J }")
        put(self.game / "common/on_actions/test.txt", "on_actions = { on_startup = { } }")
        with patch.object(lint, "CACHE_PATH", self.root / "index.json"):
            first = lint.load_vanilla_index(self.game)
            self.assertEqual(first["events"], ["MIX.1"])
            self.assertEqual(first["focus"], ["J", "S"])
            self.assertEqual(first["on_actions"], ["on_startup"])
            put(self.settings, '{"rawVersion":"1.21.0"}')
            self.assertEqual(lint.load_vanilla_index(self.game)["version"], "1.21.0")
            put(self.game / "hoi4_rev.txt", "next")
            self.assertEqual(lint.load_vanilla_index(self.game)["revision"], "next")

    def test_installed_pack_is_a_conditional_asset(self):
        put(self.game / "dlc/pack/gfx/test.dds", "fixture")
        put(self.mod / "interface/test.gfx",
            'spriteTypes = { spriteType = { name = "GFX_X" texturefile = "gfx//test.dds" } }')
        with patch.object(lint, "CACHE_PATH", self.root / "index.json"):
            codes = self.codes(lint.load_vanilla_index(self.game))
        self.assertNotIn("gfx.texture_missing", codes)
        self.assertIn("gfx.dlc", codes)
        ctx = validators.Ctx(str(self.mod), {}, {}, vanilla_root=str(self.game))
        self.assertEqual([i["kind"] for i in validators.check_assets(ctx)], ["dlc_asset"])

    def test_event_calls_and_duplicates(self):
        body = ("add_namespace = MIX\ncountry_event = { id = MIX.1 option = { "
                "country_event = { id = MIX.2 } country_event = MIX.99 } }\ncountry_event = { id = MIX.2 }")
        file = put(self.mod / "events/test.txt", body)
        codes = self.codes()
        self.assertNotIn("id.duplicate", codes)
        self.assertEqual(codes.count("event.unresolved"), 1)
        put(file, body + "\ncountry_event = { id = MIX.2 }")
        self.assertIn("id.duplicate", self.codes())

    def test_localisation_and_button_font(self):
        loc = self.mod / "localisation/english"
        put(loc / "a_l_english.yml", '\ufeffl_english:\n key:0 "ok"')
        put(loc / "b.yml", 'l_english:\n key:0 "dup"')
        self.assertTrue({"loc.duplicate_key", "loc.no_bom", "loc.translation_missing", "loc.filename"} <= set(self.codes()))
        put(self.mod / "interface/a.gui", 'buttonFont = "hoi_14mbs" # font = bad')
        self.assertEqual([x["font"] for x in font_audit.scan(self.mod)], ["hoi_14mbs"])

    def test_documentation_preserves_placeholder_and_description(self):
        path = put(self.root / "doc.md", '## <span id="b"></span><Building>_limit\n* **Description**: Cap\n')
        self.assertEqual(build_reference.parse_markdown_doc(path, "modifier")[0][0].name, "<Building>_limit")
        put(path, "## is_deployed\nChecks deployment.\n* Supported scopes: CHARACTER\n```\nactor = { }\n```")
        item = build_reference.parse_markdown_doc(path, "trigger")[0][0]
        self.assertEqual(item.desc, "Checks deployment.")
        self.assertIn("actor", item.example)

    def test_technology_overlay_and_doctrine(self):
        rel = "common/technology_tags/base.txt"
        put(self.game / rel, "technology_folders = { infantry_folder = { } d = { doctrine = yes } }")
        self.assertEqual(tech_tree_audit.folder_registry(self.mod, self.game), ({"infantry_folder"}, {"d"}))
        put(self.mod / rel, "technology_folders = { custom = { } }")
        self.assertEqual(tech_tree_audit.folder_registry(self.mod, self.game), ({"custom"}, set()))

    def test_flag_mapping_keeps_comments_nested_conditions_and_bom(self):
        raw = ("\ufefftechnology_folders = { f = { available = {\r\n"
               " has_country_flag = owned # has_country_flag = owned\r\n"
               " NOT = { has_country_flag = owned } has_country_flag = other } } }")
        file = put(self.mod / "common/technology_tags/a.txt", raw)
        args = [str(self.mod), "--map", "owned=LUX"]
        self.assertEqual(flags.main(args), 0)
        self.assertEqual(file.read_bytes(), raw.encode())
        with self.assertRaises(SystemExit):
            flags.main([str(self.mod), "--apply"])
        self.assertEqual(flags.main([*args, "--apply"]), 0)
        self.assertEqual(file.read_bytes(), raw.replace("has_country_flag = owned", "original_tag = LUX", 1).encode())
        self.assertEqual(flags.main([str(self.mod), "--revert"]), 0)
        self.assertEqual(file.read_bytes(), raw.encode())

    def test_ai_strategy_and_lua(self):
        put(self.game / "common/ai_strategy/_documentation.md", "### `building_level_target`\n### `stockpile_fuel`")
        put(self.game / "common/ai_strategy/base.txt", "base = { ai_strategy = { type = undocumented } }")
        put(self.game / "common/buildings/b.txt", "buildings = { a = { level_cap = { state_max = 5 } } "
            "b = { level_cap = { province_max = 2 } } }")
        put(self.game / "history/states/s.txt", "state = { id = 1 }")
        put(self.game / "map/definition.csv", "2;1;2;3;land")
        put(self.game / "common/defines/base.lua", "NDefines = {\n NAI = {\n KNOWN = 1,\n }\n}")
        put(self.mod / "common/defines/test.lua", "NDefines.NAI.KNOWN = 2\nNDefines.NAI.MISSING = 3 -- }")
        put(self.mod / "common/ai_strategy/a.txt", """policy = {
            ai_strategy = { type = typo }
            ai_strategy = { type = undocumented }
            ai_strategy = { type = building_level_target id = a target = 2 value = 6 }
            ai_strategy = { type = building_level_target id = b target = 2 value = 1 }
            ai_strategy = { type = stockpile_fuel start_below = 70 stop_above = 20 }
            ai_strategy = { type = stockpile_fuel start_below = 10 }
            ai_strategy = { type = stockpile_fuel stop_above = 80 }
        }""")
        codes = self.codes({"version": "test"})
        expected = {"ai.unknown", "ai.cap", "ai.target", "ai.fuel_order", "ai.fuel_threshold", "lua.unknown"}
        self.assertCountEqual([c for c in codes if c.startswith(("ai.", "lua."))], expected)
        ctx = validators.Ctx(str(self.mod), {}, {}, vanilla_root=str(self.game))
        self.assertCountEqual([i["kind"] for i in validators.check_strategy(ctx)], expected)

    def test_mcp_decision_paths_and_target_override(self):
        self.assertEqual(kb.game_family(str(self.game)), "1.20")
        root = self.root / "Legacy"
        scaffolder.scaffold(str(root), "mod", tag="LUX", target_version="1.19")
        self.assertIn(b"1.19.*", (root / "descriptor.mod").read_bytes())
        scaffolder.scaffold(str(root), "decision", name="test", tag="LUX")
        symbols = []
        for file in (root / "common/decisions").rglob("*.txt"):
            symbols.extend(kb.extract_symbols(file.relative_to(root).as_posix(), file.read_text("utf-8"))["symbols"])
        self.assertCountEqual([s[1] for s in symbols], ["decision_category", "decision"])

    def test_alternative_prerequisite_breaks_cycle(self):
        path = self.mod / "common/national_focus/test.txt"
        block = """focus_tree = { id = T
            focus = { id = A prerequisite = { focus = B focus = C } EXTRA }
            focus = { id = B prerequisite = { focus = A } }
            focus = { id = C }
        }"""
        for extra, cyclic in (("", False), ("prerequisite = { focus = B }", True)):
            put(path, block.replace("EXTRA", extra))
            ctx = validators.Ctx(str(self.mod), {}, {})
            issues = validators.check_focus_tree(ctx)
            self.assertEqual(any("成环" in i["message"] for i in issues), cyclic)

    def test_log_uses_source_filename(self):
        log = put(self.root / "error.log", "[12:34:56][no_game_date][countrytechtreeview.cpp:99]: diagnostic\n")
        with contextlib.redirect_stdout(io.StringIO()) as output:
            errorlog_triage.main([str(log)])
        self.assertIn("科技树-其它", output.getvalue())
