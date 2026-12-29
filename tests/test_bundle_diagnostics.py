"""Exercise the shipped MCP server over stdio, without a real game or user profile."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class BundleDiagnostics(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.game = self.root / "game"
        self.mod = self.root / "player/mod/演示"
        self.write("game/common/ideas/test.txt", "# sample_key\nsample_key_extra = 1\nsample_key = 42")
        self.write("game/documentation/test.md", "# sample_key\nCOUNTRY")
        self.write("player/mod/演示/descriptor.mod", 'name="Demo"\nsupported_version="1.20.*"\n')
        self.write("player/mod/演示.mod", 'name="Demo"\nsupported_version="1.20.*"\npath="mod/演示"\n')

    def write(self, name, body):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body.encode("utf-8"))
        return str(path)

    def rpc(self, *calls):
        reqs = [{"jsonrpc": "2.0", "id": i, "method": method, "params": params}
                for i, (method, params) in enumerate(calls, 1)]
        env = dict(os.environ, HOI4_GAME=str(self.game), HOI4_USER_DIR=str(self.root / "player"))
        result = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", str(ROOT / "mcp-server/server.py")],
            input="".join(json.dumps(r) + "\n" for r in reqs), capture_output=True, env=env,
            cwd=self.root, encoding="utf-8", check=True, timeout=30)
        responses = [json.loads(x) for x in result.stdout.splitlines()]
        self.assertEqual([r["id"] for r in responses], [q["id"] for q in reqs], result.stderr)
        return [r["result"] for r in responses]

    def call(self, name, **args):
        result, = self.rpc(("tools/call", {"name": "kiant_hoi4_" + name, "arguments": args}))
        self.assertFalse(result.get("isError"), result)
        return json.loads(result["content"][0]["text"])

    def test_handshake_and_manifests(self):
        hello, tools = self.rpc(("initialize", {}), ("tools/list", {}))
        plugin, package = [json.loads((ROOT / name).read_text(encoding="utf-8"))
                           for name in ("plugin.json", "package.json")]
        self.assertEqual(hello["serverInfo"]["version"], package["version"])
        self.assertEqual(plugin["version"], package["version"])
        declared = plugin["capabilities"]["mcpServers"]["kiant-hoi4-modkit"]["tools"]
        self.assertCountEqual([item["name"] for item in tools["tools"]], declared)
        self.assertIn("kiant_hoi4_audit_mod", declared)
        self.assertIn("kiant_hoi4_script_lookup", declared)

    def test_lookup_and_error_recovery(self):
        def lookup(folder):
            return "tools/call", {"name": "kiant_hoi4_script_lookup",
                                  "arguments": {"token": "sample_key", "folder": folder}}
        error, ok = self.rpc(lookup(".."), lookup("common/ideas"))
        self.assertTrue(error["isError"])
        report = json.loads(ok["content"][0]["text"])
        self.assertEqual(report["examples"][0]["line"], 3)
        self.assertEqual(report["docs"][0]["line"], 1)

    def test_log_baseline_timeline_and_low_frequency_group(self):
        line = "[00:00:01][1940.01.01.03]: "
        old = (line + "Invalid Scope\n") * 3
        baseline = self.write("old/error.log", old)
        self.write("old/system.log", "Active Mod: Old\n")
        self.write("player/logs/system.log", "Active Mod: Demo\n")
        path = self.write("player/logs/error.log", old + line + "common/ideas/new.txt:7: missing\n")
        game = self.write("player/logs/game.log", line + "warning\n")
        basic = self.call("analyze_error_log", log_path=path)
        self.assertNotIn("details", basic)
        self.assertEqual(basic["total_lines"], 4)
        data = self.call("analyze_error_log", top_n=1, baseline_path=baseline,
                         game_log_path=game, changed_paths=["common/ideas/new.txt"])["details"]
        self.assertEqual(data["comparison"]["new_groups"], 1)
        self.assertFalse(data["comparison"]["mods_match"])
        self.assertEqual(data["changed"]["matched_records"], 1)
        self.assertEqual(data["new_groups"][0]["source_line"], 7)
        self.assertEqual(data["omitted"]["groups"], 1)
        self.assertEqual(len(data["game_log"]["sessions"][0]["matches"]), 1)

    def test_log_explicit_user_never_falls_back(self):
        data = self.call("analyze_error_log", user_dir=str(self.root / "other"))
        self.assertFalse(data["found"])
        self.assertEqual(len(data["tried"]), 1)

    def test_map_fonts_and_layered_scripts(self):
        self.write("game/map/definition.csv", "1;20;30;40;land\n")
        self.write("dep/interface/a.gfx", 'spriteTypes={spriteType={name="GFX_test"}}')
        self.write("player/mod/演示/interface/a.gfx", "spriteTypes={}")
        self.write("player/mod/演示/interface/demo.gui", 'guiTypes={textBoxType={font="missing_font"}}')
        self.write("player/mod/演示/history/states/a.txt", "state={id=1 provinces={1 8 9}}")
        data = self.call("audit_mod", mod_path=str(self.mod), game_dir=str(self.game),
                         checks=["scripts", "map", "fonts"], dependencies=[str(self.root / "dep")],
                         vanilla_index=True, sample="中文", limit=1)
        self.assertTrue(data["scripts"]["vanilla_references"])
        self.assertGreaterEqual(data["scripts"]["resource_layers"]["same_path"], 1)
        self.assertEqual(data["map"]["issues"][0]["code"], "province.unknown")
        self.assertGreaterEqual(data["map"]["omitted"]["issues"], 1)
        self.assertIn("missing_font", data["fonts"]["unsupported"])
        self.assertNotIn("chains", data["fonts"])

    def test_invalid_audit_inputs(self):
        calls = [("tools/call", {"name": "kiant_hoi4_audit_mod",
                                "arguments": {"mod_path": str(self.mod), **options}})
                 for options in ({"limit": 0}, {"checks": []}, {"dependencies": [str(self.mod)]},
                                 {"bitmap": True}, {"sample": "字"}, {"vanilla_index": True})]
        for result in self.rpc(*calls):
            self.assertTrue(result["isError"])
