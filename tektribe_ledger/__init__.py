"""TekTribe Ledger: free, offline bookkeeping, invoices and community tabs for small shops."""

APP_NAME = "TekTribe Ledger"
APP_VERSION = "0.2.0"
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
