"""Promises the project makes in its README and licence files, checked."""
import ast
import json
import os
import re
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PKG = ROOT / "tektribe_ledger"

from tektribe_ledger import APP_VERSION, config, updates  # noqa: E402
from tektribe_ledger.settings import Settings  # noqa: E402


class Settings_(unittest.TestCase):
    def test_settings_live_in_appdata_tektribe_ledger(self):
        old = dict(os.environ)
        try:
            os.environ.pop("TEKTRIBE_LEDGER_CONFIG", None)
            os.environ["APPDATA"] = r"C:\Users\shop\AppData\Roaming"
            self.assertEqual(Path(config.config_path().replace("\\", "/")).parts[-4:],
                             ("Roaming", "TekTribe", "Ledger", "config.json"))
        finally:
            os.environ.clear()
            os.environ.update(old)

    def test_defaults_and_bad_values(self):
        s = Settings()
        self.assertFalse(s.check_updates_on_start)
        self.assertEqual(s.currency, "$")
        bad = Settings.from_dict({"font_size": 999, "theme": "magenta", "paper": "Legal", "ui_scale": 137,
                                  "check_updates_on_start": "yes", "currency": "$$$$$$", "recent_ledgers": [1, "a.tekledger", "old.tektomes"]})
        self.assertEqual((bad.font_size, bad.theme, bad.paper, bad.ui_scale), (24, "emerald", "Letter", 125))
        self.assertFalse(bad.check_updates_on_start)
        self.assertEqual(bad.currency, "$$$$")
        self.assertEqual(bad.recent_ledgers, ["a.tekledger"])   # not a .tekledger: dropped
        self.assertEqual(Settings.from_dict("junk"), Settings())

    def test_save_and_load_round_trip(self):
        old = os.environ.get("TEKTRIBE_LEDGER_CONFIG")
        self.addCleanup(lambda: os.environ.__setitem__("TEKTRIBE_LEDGER_CONFIG", old) if old
                        else os.environ.pop("TEKTRIBE_LEDGER_CONFIG", None))
        with tempfile.TemporaryDirectory() as d:
            os.environ["TEKTRIBE_LEDGER_CONFIG"] = os.path.join(d, "sub", "config.json")
            s = Settings(shop_name="Café Ñ", currency="€")
            s.remember_ledger(os.path.join(d, "a.tekledger"))
            s.remember_ledger(os.path.join(d, "b.tekledger"))
            s.remember_ledger(os.path.join(d, "a.tekledger"))
            s.save()
            t = Settings.load()
            self.assertEqual((t.shop_name, t.currency), ("Café Ñ", "€"))
            self.assertEqual([os.path.basename(p) for p in t.recent_ledgers], ["a.tekledger", "b.tekledger"])
            json.loads(Path(os.environ["TEKTRIBE_LEDGER_CONFIG"]).read_text(encoding="utf-8"))


class NoNetworkNoTelemetry(unittest.TestCase):
    NET = {"urllib", "urllib.request", "http", "http.client", "socket", "requests", "ssl", "ftplib", "smtplib"}

    def test_only_the_update_check_can_go_online(self):
        for py in PKG.glob("*.py"):
            tree = ast.parse(py.read_text(encoding="utf-8"))
            mods = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    mods |= {a.name for a in node.names}
                elif isinstance(node, ast.ImportFrom) and node.module:
                    mods.add(node.module)
            net = {m for m in mods if m in self.NET or m.split(".")[0] in {"urllib", "http", "socket", "requests"}}
            with self.subTest(file=py.name):
                if py.name == "updates.py":
                    self.assertTrue(net)
                else:
                    self.assertFalse(net, f"{py.name} imports {net}")

    def test_update_check_only_talks_to_our_github(self):
        self.assertTrue(updates.URL_LATEST_API.startswith("https://api.github.com/repos/Napistu69/TekTribe-Ledger/"))
        self.assertTrue(updates.is_newer("v0.2.0", "0.1.0"))
        self.assertFalse(updates.is_newer("v0.1.0", "0.1.0"))
        self.assertFalse(updates.is_newer("0.1.0-rc1", "0.1.0"))
        self.assertEqual(updates._safe_release_url("https://evil.example/x"), updates.URL_RELEASES)


class MoneyNeverFloat(unittest.TestCase):
    def test_money_modules_do_not_use_float(self):
        for name in ("money.py", "db.py", "pdf.py", "importer.py"):
            src = (PKG / name).read_text(encoding="utf-8")
            calls = [n for n in ast.walk(ast.parse(src)) if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "float"]
            with self.subTest(file=name):
                self.assertEqual(calls, [])


class ReleaseFiles(unittest.TestCase):
    def test_licence_notice_readme_changelog(self):
        lic = (ROOT / "LICENSE").read_text(encoding="utf-8")
        self.assertTrue(lic.startswith("MIT License"))
        notice = (ROOT / "NOTICE").read_text(encoding="utf-8")
        for dep in ("ReportLab", "BSD", "Pillow", "charset-normalizer", "DejaVu"):
            self.assertIn(dep, notice)
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn(f"Version **{APP_VERSION}**", readme)
        for promise in ("Export everything", "never locked", "No card fees", "off"):
            self.assertIn(promise, readme)
        self.assertIn(f"## {APP_VERSION}", (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))
        for img in re.findall(r"\]\((docs/[^)]+\.png)\)", readme):
            self.assertTrue((ROOT / img).is_file(), img)

    def test_requirements_are_pinned_open_source(self):
        req = [l for l in (ROOT / "requirements.txt").read_text().splitlines() if l and not l.startswith("#")]
        self.assertEqual(sorted(r.split("==")[0].lower() for r in req), ["charset-normalizer", "pillow", "reportlab"])
        self.assertTrue(all("==" in r for r in req))

    def test_icon_files(self):
        self.assertTrue((ROOT / "assets" / "icon.svg").is_file())
        self.assertTrue((ROOT / "assets" / "icon.ico").is_file())
        for s in (16, 24, 32, 48, 64, 128, 256, 512):
            self.assertTrue((ROOT / "assets" / "png" / f"icon-{s}.png").is_file())
        for f in ("DejaVuSans.ttf", "DejaVuSans-Bold.ttf", "LICENSE-DejaVu.txt"):
            self.assertTrue((ROOT / "assets" / "fonts" / f).is_file())

    def test_build_script_refuses_protected_folders_before_writing(self):
        ps = (ROOT / "build_windows.ps1").read_text(encoding="utf-8")
        self.assertIn('"TekTribeTools\\build-ledger"', ps)
        guard = ps.index("Assert-NotProtected $BuildRoot")
        self.assertIn('$full -like "C:\\TekTribe\\*"', ps)
        self.assertIn("proton ?drive", ps)
        self.assertLess(ps.index("Assert-NotProtected $Src"), ps.index("New-Item"))
        self.assertLess(guard, ps.index("New-Item"))
        for item in re.findall(r'"([^"]+)"', ps[ps.index("foreach ($item"):ps.index("Copy-Item")]):
            self.assertTrue((ROOT / item).exists(), item)
        self.assertIn("tektribe_ledger.spec", ps)
        # docs/ must travel with the Windows build copy: the README-image test runs there.
        self.assertIn('"docs"', ps[ps.index("foreach ($item"):ps.index("Copy-Item")])

    def test_independent_branding(self):
        # our own clean tool: no other product's name in the program or its branding
        pat = re.compile("quick" + "books|int" + "uit", re.I)
        files = list(PKG.glob("*.py")) + [ROOT / "README.md", ROOT / "NOTICE", ROOT / "CHANGELOG.md",
                                         ROOT / "assets" / "icon.svg", ROOT / "tektribe_ledger.spec"]
        for f in files:
            with self.subTest(file=f.name):
                self.assertIsNone(pat.search(f.read_text(encoding="utf-8")))

    def test_version_resource_matches(self):
        import sys
        sys.path.insert(0, str(ROOT / "tools"))
        import version_info
        self.assertIn(f"'FileVersion', '{APP_VERSION}'", version_info.render())
        self.assertIn("TekTribeLedger.exe", version_info.render())


if __name__ == "__main__":
    unittest.main()
