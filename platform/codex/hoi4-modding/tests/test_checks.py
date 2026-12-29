"""Offline integration tests with synthetic game, dependency and mod roots."""
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import errorlog_triage as triage
import font_audit
import hoi4_lint as lint
import map_audit
import script_lookup
import semantic_checks
from _reports import version


def write(path, body):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")
    return path


class Checks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.game, self.mod, self.dep = (self.root / p for p in ("game", "mod", "dependency"))
        self.header = 'name="Probe"\nsupported_version="1.20.*"\n'
        write(self.mod / "descriptor.mod", self.header)
        write(self.root / "mod.mod", self.header + 'path="' + self.mod.as_posix() + '"')
        write(self.game / "launcher-settings.json", '{"rawVersion":"1.20.2.1"}')
        write(self.game / "common/ideas/blank.txt", "")
        self.gfx = 'spriteTypes = { spriteType = { name = GFX_X } spriteType = { name = GFX_Z } }'
        write(self.game / "interface/goals.gfx", self.gfx)
        write(self.game / "events/a.txt", "add_namespace = t country_event = { id = t.1 hidden = yes }")
        write(self.game / "localisation/english/base_l_english.yml", '\ufeffl_english:\n F:0 "title"\n')
        cache = patch.object(lint, "CACHE_PATH", self.root / "cache/index.json")
        cache.start()
        self.addCleanup(cache.stop)
        with contextlib.redirect_stderr(io.StringIO()):
            self.index = lint.load_vanilla_index(self.game)

    def run_lint(self, deps=(), base=True):
        return lint.Linter(self.mod, self.game, self.index if base else None,
                           dependencies=deps, user_dir=self.root / "player").run()

    def codes(self, deps=(), base=True):
        return [i.code for i in self.run_lint(deps, base).issues]

    def focus(self, icon):
        write(self.mod / "common/national_focus/f.txt", "focus_tree = {\n focus = { id = F\n icon = " + icon + "\n }\n}")

    def test_repeated_icon_branches_and_line_numbers(self):
        self.focus("{\n GFX_X = { has_war = yes }\n GFX_missing = { always = no }\n GFX_X = yes }")
        report = self.run_lint()
        self.assertEqual(report.stats["conditional_icons"], 3)
        self.assertEqual([(i.code, i.line) for i in report.issues], [("gfx.missing", 5)])

    def test_dynamic_and_scalar(self):
        self.focus("GFX_bad")
        self.assertIn("gfx.missing", self.codes())
        self.focus('"[GetIcon]"')
        self.assertFalse(self.codes())

    def test_same_path_is_not_an_id_union(self):
        self.focus("GFX_X")
        f = write(self.mod / "interface/goals.gfx", "# name = GFX_X\nspriteTypes = {}")
        self.assertEqual(self.codes(), ["gfx.masked"])
        write(f, self.gfx)
        self.assertFalse(self.codes())
        self.assertEqual(len(self.index["sprites"]), 2)

    def test_replace_folder_and_sibling_prefix(self):
        self.focus("GFX_X")
        write(self.mod / "descriptor.mod", self.header + 'replace_path="inter"')
        self.assertFalse(self.codes())
        write(self.mod / "descriptor.mod", self.header + 'replace_path="interface/"')
        report = self.run_lint()
        self.assertEqual(report.stats["resource_layers"]["replace_path"], 1)
        self.assertIn("replace_path", report.issues[0].message)
        write(self.mod / "interface/other.gfx", self.gfx)
        self.assertFalse(self.codes())

    def test_remaining_origin_and_dependency_order(self):
        self.focus("GFX_X")
        write(self.dep / "interface/goals.gfx", "")
        self.assertIn("gfx.masked", self.codes([self.dep]))
        newer = self.root / "higher"
        write(newer / "interface/goals.gfx", self.gfx)
        self.assertFalse(self.codes([self.dep, newer]))
        self.assertIn("gfx.masked", self.codes([newer, self.dep]))
        write(self.dep / "interface/second.gfx", self.gfx)
        self.assertFalse(self.codes([newer, self.dep]))

    def test_texture_layers_and_no_traversal(self):
        write(self.mod / "interface/x.gfx",
              'spriteTypes = { spriteType = { name = GFX_Y texturefile = "gfx/demo.dds" } }')
        self.assertIn("gfx.texture_missing", self.codes())
        write(self.dep / "gfx/demo.dds", "")
        self.assertFalse(self.codes([self.dep]))
        write(self.mod / "descriptor.mod", self.header + 'replace_path = "gfx"')
        self.assertIn("gfx.texture_masked", self.codes([self.dep]))
        write(self.mod / "interface/x.gfx", 'texturefile = "../other.dds"')
        self.assertIn("gfx.texture_path", self.codes())

    def test_unloaded_dependency_and_offline(self):
        with self.assertRaises(ValueError):
            self.codes([self.dep])
        self.focus("GFX_absent")
        self.assertNotIn("gfx.missing", self.codes(base=False))

    def test_events_and_loc_masked_and_restored(self):
        self.focus("GFX_X")
        write(self.mod / "common/scripted_effects/a.txt", "call = { country_event = { id = t.1 } }")
        self.assertFalse(self.codes())
        write(self.dep / "descriptor.mod", 'replace_path = "events"\nreplace_path = "localisation/english"')
        self.assertEqual(set(self.codes([self.dep])), {"event.unresolved", "loc.missing_focus"})
        write(self.dep / "events/more.txt", 'country_event = { id = t.1 hidden = yes }')
        write(self.dep / "localisation/english/extra_l_english.yml", '\ufeffl_english:\n F:0 "found"\n')
        self.assertFalse(self.codes([self.dep]))

    def test_tokens_multiplicity_and_reordering(self):
        def lang(name, body):
            write(self.mod / f"localisation/{name}/a_l_{name}.yml",
                  '\ufeffl_' + name + ':\n F:0 "' + body + '" # $COMMENT$\n')
        lang("english", "$X|0$ $Y$ £some_icon $X$ $$")
        lang("simp_chinese", "$Y$ $X$ $X|1$ £some_icon")
        self.assertFalse(self.codes())
        lang("simp_chinese", "$Y$ $X$")
        diff = self.run_lint().issues
        self.assertEqual([i.code for i in diff], ["loc.tokens"])
        self.assertIn("£some_icon", diff[0].message)
        self.assertIn("$X$", diff[0].message)

    def test_scoped_diagnostics(self):
        write(self.mod / "common/decisions/a.txt", "cat = { D = { state_trigger = any_owned_state } }")
        write(self.mod / "common/scripted_gui/test.txt", "scripted_gui = { panel = {} }")
        write(self.mod / "common/special_projects/projects/p.txt",
              "p = { available = { OR = { has_tech = foo FROM = { has_tech = bar } } } }")
        write(self.mod / "common/characters/test.txt",
              "characters = { C = { corps_commander = { visible = { NOT = { has_character_flag = f } } } } }")
        codes = self.codes()
        for expected in ("decision.state_target", "gui.directory", "scope.project_country", "scope.commander_review"):
            self.assertEqual(codes.count(expected), 1)

    def test_scope_boundaries(self):
        write(self.mod / "common/ai_strategy/x.txt", "p = { ai_strategy = { type = front_control state_trigger = { always = yes } } }")
        write(self.mod / "common/scripted_guis/p.txt", "scripted_gui = { panel = {} }")
        write(self.mod / "common/special_projects/projects/p.txt",
              "p = { available = { FROM = { has_tech = f } } breakthrough_cost = { has_tech = b } }")
        write(self.mod / "common/characters/c.txt",
              "characters = { C = { corps_commander = { visible = { C = { has_character_flag = k } } } } }")
        self.assertFalse({"gui.directory", "scope.project_country", "scope.commander_review",
                          "decision.state_target"} & set(self.codes()))

    def test_gui_refresh_and_ai(self):
        f = write(self.mod / "common/scripted_guis/ui.txt",
                  'scripted_gui = { demo = { dirty = v ai_enabled = no effects = { ok_click = { dirty = v } } } }')
        self.assertEqual(set(self.codes()), {"gui.ai_enabled", "gui.dirty"})
        write(f, 'scripted_gui = { demo = { dirty = v ai_enabled = { always = no } '
                 'effects = { ok_click = { add_to_variable = { var = v value = 1 } } } } }')
        self.assertFalse(self.codes())

    def test_unclosed_translation(self):
        write(self.mod / "localisation/english/replace/a_l_english.yml",
              '\ufeffl_english:\n Good:0 "Test \\"quoted\\""\n Bad:0 "Not closed\nbroken"\n')
        self.assertEqual([(i.code, i.line) for i in self.run_lint().issues], [("loc.quote", 3)])

    def test_gui_window_layers(self):
        write(self.mod / "common/scripted_guis/ui.txt",
              'scripted_gui = { demo = { window_name = "demo_window" } }')
        self.assertIn("gui.window", self.codes())
        self.assertNotIn("gui.window", self.codes(base=False))
        write(self.dep / "interface/demo.gui", 'guiTypes={ containerWindowType = { name = "demo_window" } }')
        self.assertFalse(self.codes([self.dep]))
        write(self.mod / "interface/demo.gui", 'guiTypes={ buttonType = { name = "demo_window" } }')
        self.assertIn("gui.window", self.codes([self.dep]))

    def test_pulse(self):
        write(self.mod / "common/on_actions/x.txt",
              "on_actions = { on_daily = { effect = { every_country = {} } } on_daily_FRA = { effect = { every_country = {} } } }")
        self.assertEqual(self.codes().count("hook.nested_country"), 1)

    def test_page_id_not_a_substring(self):
        write(self.mod / "interface/qs.gfx", 'bitmapfont = { name = ui path = "gfx/font" }')
        file = self.mod / "gfx/font.fnt"
        head = 'common lineHeight=16 base=12 pages=2\npage id=0 file="a.dds"\npage id=1 file="b.dds"\nchars count=1\n'
        write(file, head + 'char id=20013 page=10\n')
        data = font_audit.audit(self.mod, sample="中")
        self.assertIn("10", data["page_issues"][0]["message"])
        self.assertNotIn("ui", data["supported"])
        write(file, head + 'char id=20013 page=1\n')
        write(self.dep / "gfx/b.dds", "")
        data = font_audit.audit(self.mod, dependencies=[self.dep], sample="中")
        self.assertFalse(data["page_issues"])
        self.assertEqual(data["supported"], ["ui"])
        self.assertEqual([x["page"] for x in data["unresolved_textures"]], ["0"])

    def test_old_font_without_page(self):
        f = write(self.mod / "gfx/font.fnt", "common lineHeight=14 base=12 pages=1\nchar id=65 page=0\n")
        self.assertFalse(font_audit.font_data(f, {65})["page_issues"])

    def test_changed_paths_do_not_filter(self):
        f = write(self.root / "error.log", "[01:02:03][no_game_date]: common/ideas/a.txt:4: oops\n"
                  "[01:02:04][no_game_date]: common/decisions/a.txt:5: oops\n")
        data = triage.get_report(f, changed=["common\\ideas\\A.txt", "common/ideas/b.txt"])
        self.assertEqual(data["changed"]["matched_records"], 1)
        self.assertEqual(data["changed"]["unmatched"], ["common/ideas/b.txt"])
        self.assertEqual(data["records"], 2)
        with self.assertRaises(ValueError):
            triage.get_report(f, changed=["a.txt"])

    def test_offline_lookup(self):
        write(self.game / "documentation/triggers_documentation.md", "* [abc](#abc)\n## abc\nCOUNTRY")
        write(self.game / "common/ideas/c.txt", "# abc = no\nabc_extra = 1\nabc = 2")
        data = script_lookup.lookup(self.game, "abc")
        self.assertEqual(data["docs"][0]["line"], 2)
        self.assertEqual(data["examples"][0]["line"], 3)
        with self.assertRaises(ValueError):
            script_lookup.lookup(self.game, "abc", "..")

    def test_map_membership_and_overrides(self):
        write(self.game / "map/definition.csv", "1;20;30;40;land\n2;30;40;50;land\n")
        write(self.game / "map/adjacencies.csv", "From;To;Type;Through\n1;2;sea;-1\n-1;-1;;-1\n")
        write(self.game / "history/states/a.txt", "state={id=1 provinces={1 2}}")
        write(self.game / "map/strategicregions/a.txt", "strategic_region={id=5 provinces={1 2}}")
        good = map_audit.audit(self.game)
        self.assertFalse(good["issues"] or good["unchecked"])
        write(self.mod / "history/states/a.txt",
              "state={id=1 provinces={1 9} history={victory_points={2 5} buildings={2={naval_base=1}}}}")
        write(self.mod / "map/strategicregions/b.txt", "strategic_region={id=6 provinces={2}}")
        data = map_audit.audit(self.game, self.mod)
        self.assertEqual({i["code"] for i in data["issues"]},
                         {"state.vp", "state.building", "province.unknown", "strategic_region.overlap"})

    def test_unknown_sprite_and_texture_are_distinct(self):
        self.assertEqual(triage.classify("Unknown sprite GFX_X"), "图标缺失")
        self.assertEqual(triage.classify("Could not find texture gfx/a.dds"), "贴图缺失")

    def test_no_cache_keeps_vanilla(self):
        self.focus("GFX_absent")
        blocked = self.root / "readonly" / "index.json"
        with patch.object(lint, "CACHE_PATH", blocked), contextlib.redirect_stdout(io.StringIO()) as out, \
                contextlib.redirect_stderr(io.StringIO()):
            code = lint.main([str(self.mod), "--game", str(self.game), "--no-cache", "--json"])
        report = json.loads(out.getvalue())
        self.assertEqual(code, 1)
        self.assertTrue(report["vanilla_index"])
        self.assertEqual(report["issues"][0]["code"], "gfx.missing")
        self.assertFalse(blocked.parent.exists())

    def test_cli_json(self):
        self.focus("GFX_X")
        with contextlib.redirect_stdout(io.StringIO()) as output:
            status = lint.main([str(self.mod), "--game", str(self.game), "--json"])
        self.assertEqual(status, 0)
        self.assertEqual(json.loads(output.getvalue())["skill_version"], version())


if __name__ == "__main__":
    unittest.main()
