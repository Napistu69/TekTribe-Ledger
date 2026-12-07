"""What the Saved indicator says, as plain logic (no Tk), so it can be tested on its own.

There is no unsaved buffer in TekTribe Ledger: every confirmed entry is written to the ledger file in one
all-or-nothing transaction the moment you press Save. The only things that can be "not saved yet" are open
forms you've typed into but not saved. The indicator shows exactly that, and never claims "saved" while such a
form is open.

States, most important first:
    no ledger   nothing open, nothing to save
    saving      a change is being written right now
    pending     a form you've changed is still open (not in the file until you press Save)
    saved       everything you've confirmed is in the file
"""
from __future__ import annotations

import datetime as dt

NO_LEDGER, SAVING, PENDING, SAVED = "no ledger", "saving", "pending", "saved"


class SaveState:
    def __init__(self):
        self.has_ledger = False
        self.writing = 0
        self.dirty_forms: set = set()
        self.last_saved: dt.datetime | None = None
        self.just_saved = False          # True right after a write, until the app settles it (a short flash)
        self.last_failed = False

    # events -------------------------------------------------------------
    def ledger_opened(self) -> None:
        self.has_ledger, self.writing, self.last_saved = True, 0, None
        self.just_saved = self.last_failed = False

    def ledger_closed(self) -> None:
        self.has_ledger, self.writing = False, 0
        self.just_saved = False

    def write_event(self, event: str, now: dt.datetime | None = None) -> None:
        if event == "begin":
            self.writing += 1
        elif event in ("commit", "rollback"):
            self.writing = max(0, self.writing - 1)
            if event == "commit":
                self.last_saved = now or dt.datetime.now()
                self.just_saved, self.last_failed = True, False
            else:
                self.last_failed = True      # nothing in the file changed; the form that tried stays open

    def form_changed(self, form, dirty: bool) -> None:
        if dirty:
            self.dirty_forms.add(form)
        else:
            self.dirty_forms.discard(form)

    def settle(self) -> None:
        self.just_saved = False

    # reading ------------------------------------------------------------
    @property
    def state(self) -> str:
        if not self.has_ledger:
            return NO_LEDGER
        if self.writing:
            return SAVING
        if self.dirty_forms:
            return PENDING
        return SAVED

    @property
    def is_saved(self) -> bool:
        return self.state == SAVED

    def text(self) -> str:
        s = self.state
        if s == NO_LEDGER:
            return ""
        if s == SAVING:
            return "Saving\u2026"
        if s == PENDING:
            n = len(self.dirty_forms)
            return ("\u25cf Not saved yet: press Save in the open form" if n == 1 else
                    f"\u25cf Not saved yet: {n} open forms")
        if self.just_saved:
            return "Saved \u2713"
        when = f" \u00b7 last change {self.last_saved:%H:%M}" if self.last_saved else ""
        return f"All changes saved \u2713{when}"
