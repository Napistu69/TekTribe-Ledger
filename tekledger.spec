# PyInstaller spec for TekLedger: one folder with a windowed TekLedger.exe (one folder starts much faster than one
# file for a Qt app, and trips fewer antivirus false alarms). No UPX.
#
#   pyinstaller --noconfirm --clean tekledger.spec
#
# Built and checked on Windows only (build_windows.ps1 or the GitHub Windows runner).
import os
import sys

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

block_cipher = None
here = os.path.abspath(SPECPATH)
is_win = sys.platform.startswith("win")

# One version for everything: tekledger/__init__.py -> the exe's Windows version resource.
sys.path.insert(0, os.path.join(here, "tools"))
import version_info as _vi  # noqa: E402

_workpath = workpath          # injected by PyInstaller into the spec namespace
os.makedirs(_workpath, exist_ok=True)
version_file = os.path.join(_workpath, "version_info.generated.txt")
with open(version_file, "w", encoding="utf-8") as _fh:
    _fh.write(_vi.render())

a = Analysis(
    [os.path.join(here, "app.py")],
    pathex=[here],
    binaries=[],
    datas=[(os.path.join(here, "assets", "icon.png"), "assets"),
           (os.path.join(here, "assets", "icon.ico"), "assets"),
           (os.path.join(here, "assets", "png"), os.path.join("assets", "png")),
           (os.path.join(here, "assets", "fonts"), os.path.join("assets", "fonts")),
           (os.path.join(here, "LICENSE"), "."),
           (os.path.join(here, "NOTICE"), ".")]
          + collect_data_files("reportlab"),
    # ReportLab loads its built-in font tables by name at run time, so list them explicitly.
    hiddenimports=collect_submodules("tekledger") + collect_submodules("reportlab.pdfbase"),
    excludes=["tkinter", "numpy", "scipy", "pandas", "matplotlib", "PyQt5", "PyQt6", "PySide2",
              "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.Qt3DCore", "PySide6.QtQuick3D",
              "PySide6.QtMultimedia", "PySide6.QtPdf",
              # The update check uses Python's own urllib (tekledger/updates.py), so Qt's network module stays out.
              "PySide6.QtNetwork", "IPython", "pytest", "pydoc", "test", "lib2to3",
              # Pillow stays (ReportLab needs it and pdf.py reads logos with it), but not its tkinter bridge.
              "PIL.ImageTk", "cairosvg", "cairocffi"],
    noarchive=False,
)
# Not needed: Qt's software OpenGL fallback (20 MB; TekLedger draws with the normal raster painter), and the TUIO
# touch plugin, whose only job is to drag Qt6Network.dll in. Normal touch and pen input are unaffected.
DROP = {"opengl32sw.dll", "qtuiotouchplugin.dll", "qt6network.dll"}
a.binaries = [b for b in a.binaries if os.path.basename(b[0]).lower() not in DROP]

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)
exe = EXE(
    pyz, a.scripts, [], exclude_binaries=True,
    name="TekLedger",
    console=False,               # GUI app, no console window
    upx=False,
    icon=os.path.join(here, "assets", "icon.ico") if is_win else None,
    version=version_file if is_win else None,
)
coll = COLLECT(exe, a.binaries, a.datas, name="TekLedger", strip=False, upx=False)
