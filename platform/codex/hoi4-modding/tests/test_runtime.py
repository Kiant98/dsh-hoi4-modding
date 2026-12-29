"""Self-contained test cases. No game, player directory or network required."""
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import errorlog_triage as triage
import font_audit
import game_log
import hoi4_lint
import playset
from _reports import save_report, version


def put(path, data):
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_bytes(data.encode("utf-8"))
    return path


def line(message, date="1940.01.01.03", wall="00:00:01"):
    return f"[{wall}][{date}]: {message}\n"


class Runtime(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.game = self.root / "game"
        self.mod = self.root / "external/42"
        self.user = self.root / "player"
        self.log = self.user / "logs/error.log"
        self.desc = 'name="Outside"\nsupported_version="1.20.*"\n'
        put(self.mod / "descriptor.mod", self.desc)
        put(self.game / "launcher-settings.json", '{"rawVersion":"1.20.2.1"}')

    def lint(self, languages=None):
        return hoi4_lint.Linter(self.mod, self.game, None, user_dir=self.user, languages=languages).run()

    def entry(self):
        path = put(self.user / "mod/ugc_42.mod", self.desc + f'path="{self.mod.as_posix()}"\n')
        put(self.user / "dlc_load.json", '{"enabled_mods":["mod/ugc_42.mod"]}')
        return path

    def test_times_ids_and_multiline(self):
        body = "events/AB1.txt:97: Invalid Scope, provided: None"
        put(self.log, line(body) + line(body, "1940.01.02.01") + line(body.replace("97", "98"))
            + line(body.replace("AB1", "AB2")) + line("create_unit parsing issue") + "\tunit = example\n")
        data = triage.get_report(self.log)
        self.assertEqual((data["lines"], data["records"], data["group_count"]), (6, 5, 4))
        self.assertEqual(data["files"], {"events/AB1.txt": 3, "events/AB2.txt": 1})
        self.assertEqual(data["groups"][0]["last_date"], "1940.01.02.01")
        self.assertIn("\nunit = example", data["groups"][-1]["message"])

    def test_three_part_header_and_embedded_path(self):
        put(self.log, "[01:02:03][no_game_date][countrytechtreeview.cpp:42]: diagnostic\n"
            + line("failed (common/scripted_effects/a_22.txt:321: set_politics)"))
        result = triage.get_report(self.log)
        self.assertEqual(result["counts"]["科技树-其它"], 1)
        self.assertEqual(result["groups"][1]["source_line"], 321)
        self.assertEqual(result["debug_sources"], {"countrytechtreeview.cpp:42": 1})

    def test_show_does_not_truncate_counts(self):
        put(self.log, line("AI tried to post an invalid command: move_2") * 4 + line("unclassified"))
        report = self.root / "summary.json"
        with contextlib.redirect_stdout(io.StringIO()):
            triage.main([str(self.log), "--show", "0", "--json", str(report), "--game", str(self.game)])
        result = json.loads(report.read_bytes())
        self.assertEqual(result["commands"], {"move_2": 4})
        self.assertEqual(sum(result["counts"].values()), 5)
        self.assertEqual(len(result["groups"]), 2)

    def test_baseline_same_cutoff(self):
        put(self.log, line("common") * 3 + line("only current") * 2 + line("late", "1940.01.01.06"))
        ref = put(self.root / "other/error.log", line("common", "1939.12.31.24")
                  + line("only current", "1941.01.01.01") + line("other"))
        result = triage.get_report(self.log, baseline=ref, until="1940.01.01.03")
        self.assertEqual(result["records"], 5)
        self.assertEqual(result["baseline"]["records"], 2)
        self.assertEqual(result["comparison"]["new_records"], 2)
        self.assertEqual(result["groups"][0]["delta"], 2)
        self.assertIsNone(result["comparison"]["mods_match"])

    def test_matching_entry_and_disabled_descriptors(self):
        self.entry()
        put(self.game / "events/a.txt", "")
        put(self.mod / "events/a.txt", "")
        put(self.mod / "descriptor.mod", self.desc + 'replace_path="events"\n')
        put(self.log.parent / "system.log", line("Active Mod: Outside") + line("Active DLC: Test"))
        put(self.log, line("Invalid supported_version in file: mod/ugc_42.mod line: 6")
            + line('Error: "Unexpected token: thumbnail" in file: "mod/other.mod" near line: 8')
            + line("events/a.txt:90: diagnostic"))
        result = triage.get_report(self.log, user=self.user, game=self.game)
        self.assertEqual(result["sources"]["mod/ugc_42.mod"]["entry_status"], "active")
        self.assertEqual(result["sources"]["mod/other.mod"]["entry_status"], "scanned_only")
        src = result["sources"]["events/a.txt"]
        self.assertTrue(src["base_file"])
        self.assertEqual(src["replace_path"], ["Outside"])
        self.assertEqual(src["mod_files"], ["Outside"])

    def test_ambiguous_name_is_not_a_verified_mod(self):
        self.entry()
        put(self.user / "dlc_load.json", "{}")
        put(self.user / "mod/also.mod", self.desc + 'path="mod/other"\n')
        put(self.log.parent / "system.log", line("Active Mod: Outside"))
        self.assertEqual(playset.summarize(self.log.parent, self.user)["unresolved"], ["Outside"])

    def test_pure_script_mod_and_real_loc_reference(self):
        self.entry()
        put(self.mod / "common/on_actions/check.txt", "on_actions = { on_startup = { } }")
        self.assertFalse(self.lint().issues)
        put(self.mod / "common/national_focus/check.txt", "focus_tree = { id = T focus = { id = F } }")
        self.assertIn("loc.missing_focus", {i.code for i in self.lint().issues})

    def test_translation_only_replacement(self):
        self.entry()
        put(self.mod / "localisation/simp_chinese/replace/test_l_simp_chinese.yml",
            '\ufeffl_simp_chinese:\n title:0 "文本"\n')
        self.assertFalse(self.lint().issues)
        self.assertIn("loc.translation_missing", {i.code for i in self.lint(["english"]).issues})

    def test_game_sessions_and_inner_timestamp(self):
        start = "[[ Launching SINGLEPLAYER-game ]]\n"
        sample = line("AXT1 S TAG=ABC PART=1/1 X=1 |END")
        path = put(self.root / "game.log", start + sample + line("Resetting gamestate")
                   + line("Resetting game", "1940.04.12.03")
                   + start + "[00:00:00][1939.12.31.24]: " + sample)
        result = game_log.inspect(path, True)
        self.assertEqual(result["date_disagreements"], 1)
        self.assertEqual(len(result["sessions"]), 2)
        for segment in result["sessions"]:
            self.assertEqual(segment["axt1"]["complete_snapshots"], 1)
            self.assertEqual(segment["first_date"], "1940.01.01.03")
            self.assertEqual(segment["last_date"], "1940.01.01.03")

    def test_game_without_telemetry_and_correlation(self):
        timeline = {}
        put(self.log, line("Invalid Scope") * 2)
        triage.get_report(self.log, timeline=timeline)
        path = put(self.root / "game.log", line("an event") + line("warning") + line("warning", wall="04:03:02"))
        result = game_log.inspect(path, timeline=timeline)
        self.assertEqual(result["telemetry_lines"], 0)
        session = result["sessions"][0]
        self.assertEqual(session["signal_count"], 2)
        self.assertEqual(len(session["matches"]), 1)
        self.assertEqual(session["matches"][0]["error_counts"]["scope 错误"], 2)

    def test_truncated_frames_fail_validation(self):
        path = put(self.root / "game.log", line("AXT1 S TAG=ABC PART=1/3 X=1 |END")
                   + line("AXT1 S TAG=ABC PART=3/3 X=2 |END") + line("AXT1 S TAG=ABC PART=1/2 X=1 |END"))
        result = game_log.inspect(path, True)["sessions"][0]["axt1"]
        self.assertEqual(result["complete_snapshots"], 0)
        self.assertEqual(result["issues"], {"out_of_sequence": 1, "incomplete_tail": 1})

    def test_font_chain_without_gui(self):
        put(self.mod / "interface/fonts.gfx",
            'bitmapfonts = { bitmapfont = { name = "ui" fontfiles = { "gfx/f" "gfx/extra" } } }')
        put(self.game / "gfx/f.fnt", "common lineHeight=18 base=16\nchar id=65\n")
        put(self.mod / "gfx/extra.fnt", "common lineHeight=20 base=16\nchar id=20013\n")
        result = font_audit.audit(self.mod, self.game, sample="中文")
        self.assertEqual(result["references"], [])
        self.assertEqual(result["supported"], ["ui"])
        self.assertEqual([e["metric"] for e in result["metric_issues"]], ["lineHeight"])
        self.assertEqual(result["missing_sample"], {"ui": "文"})

    def test_unavailable_font_is_not_proof_of_missing_glyphs(self):
        put(self.mod / "interface/a.gui", 'buttonFont = "ui" # font = "comment"')
        put(self.mod / "interface/f.gfx", 'bitmapfont = { name = "ui" path = "gfx/f" }')
        result = font_audit.audit(self.mod, self.game, sample="中")
        self.assertEqual(result["unchecked"][0]["status"], "missing")
        self.assertFalse(result["missing_sample"])
        self.assertEqual(len(result["references"]), 1)

    def test_cannot_overwrite_evidence_or_write_into_game(self):
        put(self.log, "keep")
        with self.assertRaises(FileExistsError):
            save_report(self.log, {})
        with self.assertRaises(ValueError):
            save_report(self.game / "report.json", {}, self.game)
        self.assertEqual(self.log.read_bytes(), b"keep")

    def test_driver_version_is_not_game_version(self):
        put(self.log.parent / "system.log", line("Version: Operation Postern v1.20.2.1.0f3f (abcd)")
            + line("Driver Version: 31.0.15.3456"))
        info = playset.session_info(self.log.parent)
        self.assertEqual((info["version"], info["checksum"]), ("1.20.2.1", "abcd"))

    def test_quoted_and_unquoted_script_lines(self):
        for text in ('in file: "events/sample.txt" near line: 4', 'events/sample.txt near line: 4',
                     "events/sample.txt line: 4", "events/sample.txt:4: error"):
            self.assertEqual(triage.origin(text), ("events/sample.txt", 4))

    def test_same_names_changed_order(self):
        put(self.log, line("current"))
        ref = put(self.root / "other/error.log", line("ref"))
        put(self.log.parent / "system.log", line("Active Mod: A") + line("Active Mod: B"))
        put(ref.parent / "system.log", line("Active Mod: B") + line("Active Mod: A"))
        result = triage.get_report(self.log, baseline=ref)["comparison"]
        self.assertFalse(result["mods_match"])
        self.assertTrue(result["mod_names_match"])
        self.assertFalse(result["mod_order_match"])

    def test_cli_version_matches_report(self):
        put(self.log, line("one"))
        self.assertEqual(triage.get_report(self.log)["skill_version"], version())


if __name__ == "__main__":
    unittest.main()
