"""Where bundled files live (next to the code, or inside the one-file exe)."""
import os
import sys


def asset(*parts: str) -> str:
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return os.path.join(base, "assets", *parts)
