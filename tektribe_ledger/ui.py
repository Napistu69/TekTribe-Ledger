"""Shared look for every window: fonts, ttk styles, form fields, lists and the dialog frame.

All pixel sizes go through scaling.px (authored at 100%); fonts are in points, which Tk scales itself once
scaling.apply_to_tk has run. So one factor makes the whole UI crisp at 4K instead of stretched.
"""
from __future__ import annotations

import os
import tkinter as tk
import tkinter.font as tkfont
from dataclasses import dataclass
from tkinter import ttk

from . import scaling
from . import theme as T
from .scaling import hair, px
from .widgets import FlatButton

FONT_CHOICES = ("Segoe UI", "Calibri", "Verdana", "Tahoma", "Arial", "DejaVu Sans", "Noto Sans", "Liberation Sans")


@dataclass
class Fonts:
    family: str
    body: tkfont.Font
    small: tkfont.Font
    bold: tkfont.Font
    head: tkfont.Font
    title: tkfont.Font
    big: tkfont.Font


def pick_family(root, wanted: str = "") -> str:
    have = {f.lower(): f for f in tkfont.families(root)}
    for f in ((wanted,) if wanted else ()) + FONT_CHOICES:
        if f and f.lower() in have:
            return have[f.lower()]
    return "TkDefaultFont"


def make_fonts(root, family: str, size: int) -> Fonts:
    fam = pick_family(root, family)
    mk = lambda s, w="normal": tkfont.Font(root=root, family=fam, size=s, weight=w)  # noqa: E731
    return Fonts(fam, mk(size), mk(max(7, size - 1)), mk(size, "bold"), mk(max(7, size - 1), "bold"),
                 mk(size + 6, "bold"), mk(size + 8, "bold"))


def row_height(f: Fonts) -> int:
    return f.body.metrics("linespace") + px(10)


def apply_styles(root, f: Fonts) -> None:
    st = ttk.Style(root)
    st.theme_use("clam")
    st.configure(".", background=T.VOID, foreground=T.TEXT, font=f.body, bordercolor=T.VOID_LINE,
                 lightcolor=T.VOID_RAISED, darkcolor=T.VOID_RAISED, troughcolor=T.VOID_PANEL)
    st.configure("Treeview", background=T.VOID_PANEL, fieldbackground=T.VOID_PANEL, foreground=T.TEXT,
                 rowheight=row_height(f), font=f.body, borderwidth=0)
    st.map("Treeview", background=[("selected", T.TEAL_DIM)], foreground=[("selected", T.ICE)])
    st.configure("Treeview.Heading", background=T.VOID_RAISED, foreground=T.TEXT_MUTED, font=f.head,
                 relief="flat", padding=(px(8), px(6)))
    st.map("Treeview.Heading", background=[("active", T.VOID_HOVER)])
    st.configure("TCombobox", fieldbackground=T.VOID_RAISED, background=T.VOID_RAISED, foreground=T.TEXT,
                 arrowcolor=T.TEAL, selectbackground=T.TEAL_DIM, selectforeground=T.ICE, padding=(px(6), px(4)),
                 arrowsize=px(14))
    st.map("TCombobox", fieldbackground=[("readonly", T.VOID_RAISED)], foreground=[("readonly", T.TEXT)],
           selectbackground=[("readonly", T.VOID_RAISED)], selectforeground=[("readonly", T.TEXT)])
    st.configure("TCheckbutton", background=T.VOID_PANEL, foreground=T.TEXT, font=f.body,
                 indicatorbackground=T.VOID_RAISED, indicatorforeground=T.CYAN, indicatorsize=px(14))
    st.map("TCheckbutton", background=[("active", T.VOID_PANEL)])
    for orient in ("Vertical", "Horizontal"):
        st.configure(f"{orient}.TScrollbar", background=T.VOID_HOVER, troughcolor=T.VOID_PANEL,
                     arrowcolor=T.TEXT_MUTED, bordercolor=T.VOID_PANEL, lightcolor=T.VOID_HOVER,
                     darkcolor=T.VOID_HOVER, arrowsize=px(14), gripcount=0)
        st.map(f"{orient}.TScrollbar", background=[("active", T.TEAL_DIM)])
    st.configure("TSpinbox", fieldbackground=T.VOID_RAISED, foreground=T.TEXT, arrowcolor=T.TEAL,
                 arrowsize=px(12))
    root.option_add("*TCombobox*Listbox.background", T.VOID_RAISED)
    root.option_add("*TCombobox*Listbox.foreground", T.TEXT)
    root.option_add("*TCombobox*Listbox.selectBackground", T.TEAL_DIM)
    root.option_add("*TCombobox*Listbox.selectForeground", T.ICE)
    root.option_add("*TCombobox*Listbox.font", f.body)
    root.option_add("*Menu.font", f.body)
    root.configure(bg=T.VOID)


# ------------------------------------------------------------------------------------------- small widgets
def label(parent, text, f, muted=False, bg=None, **kw) -> tk.Label:
    kw.setdefault("anchor", "w")
    kw.setdefault("justify", "left")
    return tk.Label(parent, text=text, bg=bg or parent.cget("bg"), fg=T.TEXT_MUTED if muted else T.TEXT, font=f, **kw)


def entry(parent, var, f, width=24, **kw) -> tk.Entry:
    return tk.Entry(parent, textvariable=var, font=f, width=width, bg=T.VOID_RAISED, fg=T.TEXT,
                    insertbackground=T.TEXT, relief="flat", highlightthickness=hair(), highlightbackground=T.VOID_LINE,
                    highlightcolor=T.TEAL, disabledbackground=T.VOID_PANEL, disabledforeground=T.DISABLED_FG,
                    selectbackground=T.TEAL_DIM, selectforeground=T.ICE, **kw)


def text_box(parent, f, height=3, width=30, value="") -> tk.Text:
    t = tk.Text(parent, font=f, height=height, width=width, bg=T.VOID_RAISED, fg=T.TEXT, insertbackground=T.TEXT,
                relief="flat", highlightthickness=hair(), highlightbackground=T.VOID_LINE, highlightcolor=T.TEAL,
                wrap="word", padx=px(6), pady=px(4), selectbackground=T.TEAL_DIM, selectforeground=T.ICE, undo=True)
    if value:
        t.insert("1.0", value)
    return t


def text_value(t: tk.Text) -> str:
    return t.get("1.0", "end-1c").strip()


def combo(parent, var, values, f, width=22, editable=False) -> ttk.Combobox:
    return ttk.Combobox(parent, textvariable=var, values=list(values), font=f, width=width,
                        state="normal" if editable else "readonly")


class Tree(tk.Frame):
    """A Treeview with a scrollbar. columns: (key, heading, width at 100%, anchor 'w'|'e'|'center').

    `height` is only the rows it *asks* for; pack it with expand=True and it grows into the free space. Asking
    for few rows keeps the window small enough for any screen and scale, so totals below it are never squeezed."""

    def __init__(self, parent, columns, f: Fonts, height=6, **kw):
        super().__init__(parent, bg=T.VOID_PANEL, highlightthickness=hair(), highlightbackground=T.VOID_LINE, **kw)
        keys = [c[0] for c in columns]
        self.tv = ttk.Treeview(self, columns=keys, show="headings", height=height, selectmode="browse")
        for i, (key, head, width, anchor) in enumerate(columns):
            self.tv.heading(key, text=head, anchor=anchor)
            self.tv.column(key, width=px(width), minwidth=px(40), anchor=anchor, stretch=(anchor == "w"))
        sb = ttk.Scrollbar(self, orient="vertical", command=self.tv.yview)
        self.tv.configure(yscrollcommand=sb.set)
        self.tv.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tv.tag_configure("alt", background=T.ROW_ALT)
        self.tv.tag_configure("warn", foreground=T.AMBER)
        self.tv.tag_configure("good", foreground=T.TEAL)
        self.tv.tag_configure("muted", foreground=T.TEXT_MUTED)

    def fill(self, rows):
        """rows: (iid, values, extra_tags)"""
        self.tv.delete(*self.tv.get_children())
        for n, (iid, values, tags) in enumerate(rows):
            self.tv.insert("", "end", iid=str(iid), values=values, tags=tuple(tags) + (("alt",) if n % 2 else ()))

    def selected(self) -> str | None:
        sel = self.tv.selection()
        return sel[0] if sel else None

    def select(self, iid) -> None:
        if self.tv.exists(str(iid)):
            self.tv.selection_set(str(iid))
            self.tv.see(str(iid))


# ------------------------------------------------------------------------------------------- dialog frame
def style_titlebar(win, dark: bool) -> None:
    """Dark title bar on Windows 10/11 so the frame matches the theme. Harmless elsewhere."""
    if os.name != "nt":
        return
    try:
        import ctypes
        win.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(win.winfo_id()) or win.winfo_id()
        val = ctypes.c_int(1 if dark else 0)
        for attr in (20, 19):
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(val), ctypes.sizeof(val)) == 0:
                break
    except Exception:
        pass


class Dialog:
    """A themed child window with a body, an error line and a button row. Subclasses fill self.body and
    implement save() -> raise ValueError/BooksError with a plain message to keep the window open.

    A form that writes to the ledger reports itself to the app as "not saved yet" from the first change you
    make in it until it's saved or closed, so the Saved indicator never claims more than is in the file."""

    edits_ledger = True          # False for Settings, About, and forms whose buttons save at once
    starts_dirty = False         # True when opening the form already means work is waiting (CSV import)

    def __init__(self, app, title: str, ok_text: str = "Save", extra_buttons=(), cancel: bool = True):
        self.app = app
        self.dirty = False
        self._watching = False
        f = app.fonts
        self.win = tk.Toplevel(app.root, bg=T.VOID_PANEL)
        self.win.withdraw()
        self.win.title(title)
        self.win.transient(app.root)
        self.win.protocol("WM_DELETE_WINDOW", self.cancel)
        outer = tk.Frame(self.win, bg=T.VOID_PANEL)
        outer.pack(fill="both", expand=True, padx=px(18), pady=px(14))
        head = tk.Frame(outer, bg=T.VOID_PANEL)
        head.pack(fill="x", pady=(0, px(10)))
        tk.Frame(head, bg=T.GOLD, width=px(4), height=px(22)).pack(side="left", padx=(0, px(10)))
        tk.Label(head, text=title, bg=T.VOID_PANEL, fg=T.TEXT, font=f.title).pack(side="left")
        self.body = tk.Frame(outer, bg=T.VOID_PANEL)
        self.body.pack(fill="both", expand=True)
        self.error = tk.Label(outer, text="", bg=T.VOID_PANEL, fg=T.ERROR, font=f.body, anchor="w", justify="left")
        self.error.pack(fill="x", pady=(px(8), 0))
        bar = tk.Frame(outer, bg=T.VOID_PANEL)
        bar.pack(fill="x", pady=(px(8), 0))
        self.ok_button = FlatButton(bar, ok_text, self.ok, "primary", f.bold)
        self.ok_button.pack(side="right")
        if cancel:
            FlatButton(bar, "Cancel", self.cancel, "secondary", f.body).pack(side="right", padx=(0, px(8)))
        for text, cmd in extra_buttons:
            FlatButton(bar, text, cmd, "secondary", f.body).pack(side="right", padx=(0, px(8)))
        self.bar = bar
        self.result = None
        self.done = False
        self.win.bind("<Escape>", lambda e: self.cancel())
        app.last_dialog = self

    def grid_row(self, row: int, text: str, widget, parent=None, hint: str = ""):
        parent = parent or self.body
        label(parent, text, self.app.fonts.body, muted=True).grid(row=row, column=0, sticky="nw",
                                                                   padx=(0, px(12)), pady=px(4))
        widget.grid(row=row, column=1, sticky="ew", pady=px(4))
        if hint:
            label(parent, hint, self.app.fonts.small, muted=True).grid(row=row, column=2, sticky="w", padx=(px(8), 0))
        parent.columnconfigure(1, weight=1)
        return widget

    def show(self, focus=None):
        self.win.update_idletasks()
        style_titlebar(self.win, T.PALETTE.get("dark", True))
        r = self.app.root
        w, h = self.win.winfo_reqwidth(), self.win.winfo_reqheight()
        x = r.winfo_rootx() + max(0, (r.winfo_width() - w) // 2)
        y = r.winfo_rooty() + max(0, (r.winfo_height() - h) // 3)
        self.win.geometry(f"+{x}+{y}")
        self.win.deiconify()
        scaling.clamp_when_mapped(self.win)
        self.win.bind("<Return>", self._enter)
        self._watch()
        if focus is not None:
            focus.focus_set()
        try:
            self.win.grab_set()
        except tk.TclError:
            pass
        return self

    # ------------------------------------------------------------------ "not saved yet" tracking
    def _watch(self):
        if not self.edits_ledger:
            return
        self._watching = True
        self.watch(self.__dict__.values())
        for w in _descendants(self.win):
            if isinstance(w, tk.Text):
                w.edit_modified(False)
                w.bind("<<Modified>>", lambda e: e.widget.edit_modified() and self.mark_dirty(), add="+")
        if self.starts_dirty:
            self.mark_dirty()

    def watch(self, items, depth: int = 0):
        """Mark the form changed when any of these Tk variables (also inside dicts/lists) is written."""
        if not self._watching or depth > 3:
            return
        for v in items:
            if isinstance(v, tk.Variable):
                v.trace_add("write", lambda *_: self.mark_dirty())
            elif isinstance(v, dict):
                self.watch(v.values(), depth + 1)
            elif isinstance(v, (list, tuple)):
                self.watch(v, depth + 1)

    def mark_dirty(self):
        if self._watching and not self.done and not self.dirty:
            self.dirty = True
            self._report(True)

    def _enter(self, event):
        if isinstance(event.widget, tk.Text):
            return None
        self.ok()
        return "break"

    def fail(self, message: str):
        self.error.config(text=message, wraplength=max(px(300), self.body.winfo_width()))

    def save(self):            # override
        return True

    def ok(self):
        from .db import BooksError
        from .dates import DateError
        from .money import MoneyError
        # Pressing Save hands the form to the write, which shows "Saving..." then "Saved". If the save is
        # refused or fails, the form is "not saved yet" again.
        waiting = self.dirty or self.starts_dirty
        if waiting:
            self._report(False)
        try:
            self.result = self.save()
        except (BooksError, DateError, MoneyError, ValueError) as exc:
            if waiting:
                self._report(True)
            self.fail(str(exc))
            return False
        except Exception:
            if waiting:
                self._report(True)
            raise
        self.close()
        self.app.after_change()
        return True

    def cancel(self):
        self.result = None
        self.close()

    def _report(self, dirty: bool):
        hook = getattr(self.app, "form_changed", None)
        if hook:
            hook(self, dirty)

    def close(self):
        self.done = True
        if self.dirty or self.starts_dirty:
            self.dirty = False
            self._report(False)
        try:
            self.win.grab_release()
            self.win.destroy()
        except tk.TclError:
            pass


def _descendants(w):
    for c in w.winfo_children():
        yield c
        yield from _descendants(c)
