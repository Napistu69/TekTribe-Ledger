"""Start TekLedger: the Qt application, the glass look (appearance.json) and the main window.

`TekLedger.exe --diagnose out.json` runs the no-window self-check instead (see diagnose.py)."""
from __future__ import annotations

import os
import sys

from .. import APP_NAME, APP_USER_MODEL_ID, APP_VERSION, config, is_ledger_path


def set_windows_app_id() -> None:
    """Tell Windows this process is TekLedger, so the taskbar shows TekLedger's own icon."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
    except Exception:  # noqa: BLE001  (cosmetic only)
        pass


def hand_over_legacy_look(settings_dir: str) -> bool:
    """First run after TekTribe Ledger 0.2: copy its font, text size and screen scale into TekLedger's
    appearance.json. Only when TekLedger has no look of its own yet; old files are only read. True if it wrote one."""
    from ..settings import legacy_look
    from .theme import APPEARANCE_FILE, Appearance
    path = os.path.join(settings_dir, APPEARANCE_FILE)
    if os.path.exists(path):
        return False
    look = legacy_look()
    if not look:
        return False
    try:
        Appearance.from_dict(look).save(path)
    except OSError:
        return False
    return True


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv if argv is None else argv)
    if argv[1:2] == ["--diagnose"]:
        from ..diagnose import run
        return run(argv[2] if len(argv) > 2 else None)
    set_windows_app_id()
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication
    from .theme.manager import install
    from .theme.wheel import install_wheel_router
    app = QApplication.instance() or QApplication(argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setOrganizationName("TekTribe")
    app.setStyle("Fusion")
    from .window import TekLedgerWindow, asset_path
    app.setWindowIcon(QIcon(asset_path("icon.png")))
    hand_over_legacy_look(config.config_dir())
    install(config.config_dir())          # appearance.json lives next to TekLedger's config.json
    install_wheel_router()
    books = next((a for a in argv[1:] if is_ledger_path(a)), None)
    win = TekLedgerWindow(books_path=books)
    if win.settings.window_zoomed:
        win.showMaximized()
    else:
        win.show()
    return app.exec()
