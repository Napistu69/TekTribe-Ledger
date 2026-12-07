"""TekTribe Ledger entry point (python app.py, or the TekTribeLedger.exe built from it)."""
import sys

from tektribe_ledger.gui import main

if __name__ == "__main__":
    sys.exit(main())
