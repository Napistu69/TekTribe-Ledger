"""Promises the project makes in its README and licence files, checked."""
import ast
import json
import os
import re
import sys
from pathlib import Path

import pytest

from tekledger import APP_VERSION, config, updates
from tekledger.settings import Settings

ROOT = Path(__file__).resolve().parent.parent
PKG = ROOT / "tekledger"


# ---- settings ---------------------------------------------------------------------------------------------------
def test_settings_live_in_appdata_tekledger(monkeypatch):
    monkeypatch.delenv("TEKLEDGER_CONFIG")
    monkeypatch.setenv("APPDATA", r"C:\Users\shop\AppData\Roaming")
    assert Path(config.config_path().replace("\\", "/")).parts[-4:] == ("Roaming", "TekTribe", "TekLedger", "config.json")


def test_defaults_and_bad_values():
    s = Settings()
    assert not s.check_updates_on_start                                   # the update check is off by default
    assert s.open_default_on_start and s.currency == "$"
    bad = Settings.from_dict({"paper": "Legal", "check_updates_on_start": "yes", "currency": "$$$$$$",
                              "recent_ledgers": [1, "a.tekledger", "old.tektomes"], "theme": "magenta"})
    assert bad.paper == "Letter" and not bad.check_updates_on_start and bad.currency == "$$$$"
    assert bad.recent_ledgers == ["a.tekledger"]                           # not a .tekledger: dropped
    assert Settings.from_dict("junk") == Settings()
    assert not hasattr(bad, "theme")                                      # the look lives in appearance.json now


def test_save_and_load_round_trip(tmp_path, monkeypatch):
    monkeypatch.setenv("TEKLEDGER_CONFIG", str(tmp_path / "sub" / "config.json"))
    s = Settings(shop_name="Café Ñ", currency="€", open_default_on_start=False)
    for name in ("a", "b", "a"):
        s.remember_ledger(str(tmp_path / f"{name}.tekledger"))
    s.save()
    t = Settings.load()
    assert (t.shop_name, t.currency, t.open_default_on_start) == ("Café Ñ", "€", False)
    assert [os.path.basename(p) for p in t.recent_ledgers] == ["a.tekledger", "b.tekledger"]
    json.loads((tmp_path / "sub" / "config.json").read_text(encoding="utf-8"))


# ---- no network, no telemetry -----------------------------------------------------------------------------------
NET = {"urllib", "http", "socket", "requests", "ssl", "ftplib", "smtplib"}
QT_NET = re.compile(r"QtNetwork|QtWebEngine|QNetwork")


@pytest.mark.parametrize("py", sorted(PKG.rglob("*.py")), ids=lambda p: str(p.relative_to(PKG)))
def test_only_the_update_check_can_go_online(py):
    src = py.read_text(encoding="utf-8")
    tree = ast.parse(src)
    mods = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            mods |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            mods.add(node.module)
    net = {m for m in mods if m.split(".")[0] in NET}
    if py.name == "updates.py":
        assert net
    else:
        assert not net, f"{py.name} imports {net}"
    assert not QT_NET.search(src)


def test_update_check_only_talks_to_our_github():
    assert updates.URL_LATEST_API.startswith("https://api.github.com/repos/Napistu69/TekTribe-Ledger/")
    assert updates.is_newer("v0.3.0", "0.2.0")
    assert not updates.is_newer("v0.3.0", "0.3.0")
    assert not updates.is_newer("0.3.0-rc1", "0.3.0")
    assert updates._safe_release_url("https://evil.example/x") == updates.URL_RELEASES


def test_money_modules_do_not_use_float():
    for name in ("money.py", "db.py", "pdf.py", "importer.py"):
        src = (PKG / name).read_text(encoding="utf-8")
        calls = [n for n in ast.walk(ast.parse(src)) if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "float"]
        assert calls == [], name


# ---- release files ------------------------------------------------------------------------------------------------
def test_licence_notice_readme_changelog():
    assert (ROOT / "LICENSE").read_text(encoding="utf-8").startswith("MIT License")
    notice = (ROOT / "NOTICE").read_text(encoding="utf-8")
    for dep in ("PySide6", "LGPL", "Python", "ReportLab", "BSD", "Pillow", "charset-normalizer", "DejaVu"):
        assert dep in notice, dep
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert f"Version **{APP_VERSION}**" in readme
    for promise in ("Export Everything", "never locked", "no card fees", "off", ".tekledger", "TekTribe Ledger",
                    "Napistu69/TekTribe-Ledger", "LICENSE", "NOTICE", "TekLedger.exe"):
        assert promise in readme, promise
    assert f"## [{APP_VERSION}] - Unreleased" in (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")


def test_every_picture_the_readme_shows_exists_and_no_old_ones_linger():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    linked = set(re.findall(r"\]\((docs/[^)]+\.png)\)", readme)) | set(re.findall(r'src="(docs/[^"]+\.png)"', readme))
    assert linked, "the README should show screenshots"
    for img in linked:
        assert (ROOT / img).is_file(), img
    on_disk = {str(p.relative_to(ROOT)).replace("\\", "/") for p in (ROOT / "docs").rglob("*.png")}
    assert on_disk - linked == set(), "pictures nobody links to"
    for shot in ("wide", "invoices", "narrow", "settings", "about", "large-text"):
        assert f"docs/shots/{shot}.png" in linked, shot


def test_requirements_are_pinned_open_source():
    req = [l for l in (ROOT / "requirements.txt").read_text().splitlines() if l and not l.startswith("#")]
    assert sorted(r.split("==")[0].lower() for r in req) == ["charset-normalizer", "pillow", "pyside6-essentials",
                                                              "reportlab"]
    assert all("==" in r for r in req)
    build = (ROOT / "requirements-build.txt").read_text()
    assert "-r requirements.txt" in build and "pyinstaller==" in build


def test_icon_files():
    a = ROOT / "assets"
    for f in ("icon.svg", "icon.ico", "icon.png"):
        assert (a / f).is_file(), f
    for s in (16, 24, 32, 48, 64, 128, 256, 512):
        assert (a / "png" / f"icon-{s}.png").is_file(), s
    for f in ("DejaVuSans.ttf", "DejaVuSans-Bold.ttf", "LICENSE-DejaVu.txt"):
        assert (a / "fonts" / f).is_file(), f
    svg = (a / "icon.svg").read_text(encoding="utf-8").upper()
    for colour in ("#D9A441", "#E5573B"):                                  # gold and ember (Colour Doctrine)
        assert colour in svg


def test_build_script_refuses_protected_folders_before_writing():
    ps = (ROOT / "build_windows.ps1").read_text(encoding="utf-8")
    guard = ps.index("Assert-NotProtected $BuildRoot")
    assert '$full -like "C:\\TekTribe\\*"' in ps and "proton ?drive" in ps
    assert ps.index("Assert-NotProtected $Src") < ps.index("New-Item") and guard < ps.index("New-Item")
    for item in re.findall(r'"([^"]+)"', ps[ps.index("foreach ($item"):ps.index("Copy-Item")]):
        assert (ROOT / item).exists(), item
    assert "tekledger.spec" in ps and "TekLedger.exe" in ps
    assert '"docs"' in ps[ps.index("foreach ($item"):ps.index("Copy-Item")]   # the README-image test runs there
    for f in ("LICENSE", "NOTICE"):
        assert re.search(rf'Copy-Item[^\n]*"{f}"[^\n]*\$AppDir', ps), f"{f} must sit beside TekLedger.exe"
    for dll in ("Qt6Network.dll", "qtuiotouchplugin.dll", "opengl32sw.dll"):
        assert dll in ps


def test_independent_branding():
    pat = re.compile("quick" + "books|int" + "uit", re.I)
    files = list(PKG.rglob("*.py")) + [ROOT / "README.md", ROOT / "NOTICE", ROOT / "CHANGELOG.md",
                                       ROOT / "assets" / "icon.svg", ROOT / "tekledger.spec"]
    for f in files:
        assert pat.search(f.read_text(encoding="utf-8")) is None, f.name


def test_version_resource_matches():
    sys.path.insert(0, str(ROOT / "tools"))
    import version_info
    text = version_info.render()
    assert f"'FileVersion', '{APP_VERSION}'" in text and "TekLedger.exe" in text and "TekLedger" in text


def test_ci_is_read_only_and_runs_the_tests_offscreen():
    wf = (ROOT / ".github" / "workflows" / "build-windows.yml").read_text(encoding="utf-8")
    assert re.search(r"permissions:\s*\n\s*contents:\s*read", wf)
    assert "write" not in wf.split("permissions:")[1].split("\n\n")[0]
    assert "QT_QPA_PLATFORM: offscreen" in wf and "pytest" in wf


# ---- packaging: what goes into TekLedger.exe ----------------------------------------------------------------------
def spec_text():
    return (ROOT / "tekledger.spec").read_text(encoding="utf-8")


def test_spec_makes_a_one_folder_tekledger_exe():
    s = spec_text().replace('"', "'").replace(" ", "")
    assert "name='TekLedger'" in s and "COLLECT(" in s
    assert "icon.ico" in s and "version_info" in s


def test_spec_leaves_out_what_tekledger_never_uses():
    s = spec_text()
    for mod in ("tkinter", "PySide6.QtNetwork", "PIL.ImageTk"):
        assert f'"{mod}"' in s, mod
    for dll in ("Qt6Network", "qtuiotouchplugin", "opengl32sw"):
        assert dll in s, dll


def test_pillow_stays_because_pdf_needs_it():
    """Checked, not assumed: ReportLab depends on Pillow and our pdf.py reads logos with it."""
    from importlib.metadata import requires
    assert any(r.lower().startswith("pillow") for r in requires("reportlab"))
    assert "from PIL" in (PKG / "pdf.py").read_text(encoding="utf-8") or "import PIL" in (PKG / "pdf.py").read_text(encoding="utf-8")
    assert '"PIL"' not in spec_text().split("excludes")[1].split("]")[0]


def test_the_app_never_imports_what_the_spec_leaves_out():
    for py in PKG.rglob("*.py"):
        src = py.read_text(encoding="utf-8")
        for mod in ("tkinter", "QtNetwork", "ImageTk"):
            assert not re.search(rf"^\s*(import|from)\s+\S*{mod}", src, re.M), (py.name, mod)
