"""TekLedger entry point (python app.py, or the TekLedger.exe built from it)."""
import sys

from tekledger.gui.app import main

if __name__ == "__main__":
    sys.exit(main())
