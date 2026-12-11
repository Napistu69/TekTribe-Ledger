"""TekLedger: free, offline bookkeeping, invoices and community tabs for small shops.

Formerly "TekTribe Ledger" (0.2.0) and, before that, "TekTribe Tomes" (0.1.0). The GitHub repository keeps the
TekTribe-Ledger name for now, so old links keep working. No telemetry, no accounts. The only network code in the
whole app lives in updates.py and runs only when you ask for an update check (or switch the start-up check on).
"""

APP_NAME = "TekLedger"
APP_FORMER_NAME = "TekTribe Ledger"
APP_VERSION = "0.3.0"          # single source of truth: the exe resource and the build spec read this too
APP_USER_MODEL_ID = "TekTribe.TekLedger"     # Windows taskbar identity
APP_COPYRIGHT = "Copyright (c) 2026 TekTribe / Napištu"
APP_LICENSE = "MIT"
GITHUB_REPO = "Napistu69/TekTribe-Ledger"
URL_GITHUB = f"https://github.com/{GITHUB_REPO}"
URL_RELEASES = f"{URL_GITHUB}/releases"
URL_OVERSEER = "https://overseer.ae"
URL_LATEST_API = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
LEDGER_EXT = ".tekledger"     # the only file type this app makes or opens (.tektomes is reserved for something else)


def is_ledger_path(path: str) -> bool:
    return path.lower().endswith(LEDGER_EXT)
