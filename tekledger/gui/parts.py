"""TekLedger building blocks on top of the glass kit: wrapping rows, form rows, stat cards and the record table.

The record table is the one big custom piece. A bookkeeping list has many columns, and at 28 pt text on a 200%
screen they cannot all fit side by side. So the table measures itself: while every column fits whole it is a
normal table with a header; when they do not, each record becomes a small card (the first column in bold, then
"Column value" pairs that wrap). Nothing is ever cut short with "…" and nothing scrolls sideways."""
from __future__ import annotations

import html
from dataclasses import dataclass

from PySide6.QtCore import QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen, QTextDocument
from PySide6.QtWidgets import (QAbstractItemView, QGridLayout, QHBoxLayout, QListView, QListWidget,
                               QListWidgetItem, QPlainTextEdit, QSizePolicy, QStyle, QStyledItemDelegate,
                               QVBoxLayout, QWidget)

from .theme.flowlayout import FlowLayout
from .theme.layout import pad, px
from .theme.manager import css_color, manager
from .theme.widgets import GlassPanel, ToggleSwitch, label

ZWSP = "\u200b"


# ---- small text helpers ---------------------------------------------------------------------------------
def breakable(path: str) -> str:
    """A path that a wrapping label may break after each folder separator (long paths have no spaces)."""
    return (path or "").replace("\\", "\\" + ZWSP).replace("/", "/" + ZWSP)


def solid(value: str) -> str:
    """'#rrggbb' for any theme colour (rich text in Qt does not read rgba())."""
    return css_color(value).name()


def esc(text: str) -> str:
    return html.escape(text or "", quote=False)


def tone_colour(tone: str | None) -> QColor:
    t = manager().theme
    return css_color({"good": t.ok, "warn": t.warn, "danger": t.danger, "gold": t.action}.get(tone or "", t.text))


# ---- rows that wrap -----------------------------------------------------------------------------------------
class FlowBox(QWidget):
    """A row that wraps. It asks for room for everything on one line (so it stays one line when there is room),
    but needs only its widest item (so it wraps instead of pushing the page wider). Same as TekPad's."""

    def sizeHint(self) -> QSize:
        lay = self.layout()
        items = [lay.itemAt(i) for i in range(lay.count())]
        items = [it for it in items if it.widget() is None or not it.widget().isHidden()]
        if not items:
            return super().sizeHint()
        m = lay.contentsMargins()
        w = sum(it.sizeHint().width() for it in items) + lay.spacing() * (len(items) - 1) + m.left() + m.right()
        h = max(it.sizeHint().height() for it in items) + m.top() + m.bottom()
        return QSize(w, h)


def flow_box(spacing: int = 8) -> tuple[QWidget, FlowLayout]:
    w = FlowBox()
    f = FlowLayout(w, spacing=spacing)
    f.setContentsMargins(0, 0, 0, 0)
    sp = QSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
    sp.setHeightForWidth(True)
    w.setSizePolicy(sp)
    return w, f


def labelled(text: str, control: QWidget) -> QWidget:
    """A word and its control; the control drops under the word when the row is narrow."""
    box, f = flow_box(px(8))
    lb = label(text, "dim")
    lb.setWordWrap(False)
    lb.setMinimumHeight(control.sizeHint().height())
    lb.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    f.addWidget(lb)
    f.addWidget(control)
    box.word, box.control = lb, control
    return box


class LabeledToggle(QWidget):
    """A switch with its words beside it. Clicking the words flips it too."""
    toggled = Signal(bool)

    def __init__(self, text: str, on: bool, tip: str = ""):
        super().__init__()
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(px(8))
        self.switch = ToggleSwitch(on)
        self.text = label(text)
        h.addWidget(self.switch, 0, Qt.AlignVCenter)
        h.addWidget(self.text, 0, Qt.AlignVCenter)
        self.switch.toggled.connect(self.toggled.emit)
        self.setToolTip(tip)
        self.setAccessibleName(text)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)

    def isChecked(self) -> bool:
        return self.switch.isChecked()

    def setChecked(self, on: bool):
        self.switch.setChecked(on)

    def mousePressEvent(self, e):
        self.switch.toggle()


def text_box(text: str = "", lines: int = 3) -> QPlainTextEdit:
    """A few lines of plain text (addresses, notes)."""
    t = QPlainTextEdit(text)
    t.setTabChangesFocus(True)
    t.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    t.setLineWrapMode(QPlainTextEdit.WidgetWidth)
    fm = QFontMetrics(manager().ui_font())
    t.setFixedHeight(fm.lineSpacing() * lines + px(18))
    return t


def plain(widget: QPlainTextEdit) -> str:
    return widget.toPlainText().strip()


class FormRow(QWidget):
    """A form line: the label on the left and the control filling the rest; on a narrow form (big text) the label
    goes on top, then the control, then the hint."""

    def __init__(self, text: str, control: QWidget, hint: str = "", parent=None):
        super().__init__(parent)
        self.control = control
        self.word = label(text, "dim", wrap=True)
        self.hint = label(hint, "caption", wrap=True) if hint else None
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, pad(3), 0, pad(3))
        self.grid.setHorizontalSpacing(px(14))
        self.grid.setVerticalSpacing(px(4))
        self.stacked: bool | None = None
        self._arrange(False)

    @staticmethod
    def label_width() -> int:
        return px(170)

    def _control_min(self) -> int:
        c = self.control
        return max(c.minimumSizeHint().width(), c.minimumWidth(), px(160))

    def _arrange(self, stacked: bool) -> None:
        if stacked == self.stacked:
            return
        self.stacked = stacked
        parts = [w for w in (self.word, self.control, self.hint) if w is not None]
        for w in parts:
            self.grid.removeWidget(w)
        if stacked:
            self.word.setMinimumWidth(0)
            self.word.setMaximumWidth(16777215)
            self.grid.addWidget(self.word, 0, 0)
            self.grid.addWidget(self.control, 1, 0)
            if self.hint is not None:
                self.grid.addWidget(self.hint, 2, 0)
            self.grid.setColumnStretch(0, 1)
            self.grid.setColumnStretch(1, 0)
        else:
            self.word.setFixedWidth(self.label_width())
            self.grid.addWidget(self.word, 0, 0, Qt.AlignTop | Qt.AlignLeft)
            self.grid.addWidget(self.control, 0, 1)
            if self.hint is not None:
                self.grid.addWidget(self.hint, 1, 1)
            self.grid.setColumnStretch(0, 0)
            self.grid.setColumnStretch(1, 1)
        self.updateGeometry()

    def minimumSizeHint(self) -> QSize:
        base = super().minimumSizeHint()
        return QSize(min(base.width(), self._control_min()), base.height())

    def resizeEvent(self, e):
        self._arrange(self.width() < self.label_width() + self.grid.horizontalSpacing() + self._control_min())
        super().resizeEvent(e)


# ---- stat cards -----------------------------------------------------------------------------------------------
class StatCard(GlassPanel):
    """A number with what it means: MONEY IN THIS MONTH / $1,234.56 / 2026-12 · sales, incl. on tabs."""

    def __init__(self, title: str, value: str, sub: str = "", tone: str | None = None, parent=None):
        super().__init__("card", 14, parent)
        v = QVBoxLayout(self)
        v.setContentsMargins(pad(16), pad(12), pad(16), pad(12))
        v.setSpacing(px(2))
        self.title = label(title.upper(), "eyebrow", wrap=True)
        self.value = label(value, "h2", wrap=True)
        if tone:
            self.value.setStyleSheet(f"color: {tone_colour(tone).name()};")
        self.sub = label(sub, "caption", wrap=True)
        v.addWidget(self.title)
        v.addWidget(self.value)
        v.addWidget(self.sub)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)

    def minimumSizeHint(self) -> QSize:
        fm = QFontMetrics(self.value.font())
        m = self.layout().contentsMargins()
        return QSize(fm.horizontalAdvance(self.value.text()) + m.left() + m.right() + 2,
                     super().minimumSizeHint().height())


class CardGrid(QWidget):
    """Equal-width cards, up to max_cols per row; fewer columns when they would not fit."""

    def __init__(self, max_cols: int = 3, spacing: int = 10, min_card: int = 230, parent=None):
        super().__init__(parent)
        self.max_cols, self.min_card = max_cols, px(min_card)
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(pad(spacing))
        self.items: list[QWidget] = []
        self.cols = 0

    def add(self, w: QWidget) -> None:
        self.items.append(w)
        self._place(self.max_cols, force=True)

    def _tile(self) -> int:
        return max([self.min_card] + [w.minimumSizeHint().width() for w in self.items])

    def _place(self, cols: int, force: bool = False) -> None:
        if cols == self.cols and not force:
            return
        self.cols = cols
        for w in self.items:
            self.grid.removeWidget(w)
        for i, w in enumerate(self.items):
            self.grid.addWidget(w, i // cols, i % cols)
        for c in range(self.max_cols):
            self.grid.setColumnStretch(c, 1 if c < cols else 0)
        self.updateGeometry()

    def minimumSizeHint(self) -> QSize:
        return QSize(max((w.minimumSizeHint().width() for w in self.items), default=0), super().minimumSizeHint().height())

    def resizeEvent(self, e):
        gap = self.grid.spacing()
        n = (self.width() + gap) // max(1, self._tile() + gap)
        self._place(int(max(1, min(self.max_cols, n))))
        super().resizeEvent(e)


# ---- the record table ---------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Col:
    title: str
    align: str = "left"        # "left" | "right" | "center"
    stretch: bool = False      # takes the spare width in table mode


ALIGN = {"left": Qt.AlignLeft, "right": Qt.AlignRight, "center": Qt.AlignHCenter}
TABLE, CARDS = "table", "cards"


class _Header(QWidget):
    def __init__(self, table: "RecordTable"):
        super().__init__(table)
        self.table = table
        self.setAttribute(Qt.WA_TransparentForMouseEvents)

    def font_(self) -> QFont:
        f = manager().ui_font(0.8, 600)
        return f

    def sizeHint(self) -> QSize:
        return QSize(0, QFontMetrics(self.font_()).height() + self.table.vpad * 2)

    def minimumSizeHint(self) -> QSize:
        return QSize(0, self.sizeHint().height())

    def paintEvent(self, ev):
        t = self.table
        if t.mode != TABLE:
            return
        p = QPainter(self)
        p.setFont(self.font_())
        p.setPen(css_color(manager().theme.text_faint))
        x = 0
        for col, w in zip(t.cols, t.widths):
            r = QRect(x + t.hpad, 0, w - 2 * t.hpad, self.height())
            p.drawText(r, ALIGN[col.align] | Qt.AlignVCenter, col.title.upper())
            x += w
        p.setPen(QPen(css_color(manager().theme.border), 1))
        p.drawLine(0, self.height() - 1, sum(t.widths), self.height() - 1)
        p.end()


class _Delegate(QStyledItemDelegate):
    def __init__(self, table: "RecordTable"):
        super().__init__(table.view)
        self.table = table

    def sizeHint(self, option, index):
        return QSize(max(10, self.table.view.viewport().width()), self.table.row_height(index.row()))

    def paint(self, painter, option, index):
        th = manager().theme
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        r = QRectF(option.rect).adjusted(1, 1, -1, -1)
        rad = min(px(8), 12)
        if option.state & QStyle.State_Selected:
            painter.setPen(QPen(css_color(th.border_hot), 1.2))
            painter.setBrush(css_color(th.select_bg))
            painter.drawRoundedRect(r, rad, rad)
        elif option.state & QStyle.State_MouseOver:
            painter.setPen(Qt.NoPen)
            painter.setBrush(css_color(th.hover_bg))
            painter.drawRoundedRect(r, rad, rad)
        painter.restore()
        self.table.paint_row(painter, option.rect, index.row())


class _View(QListWidget):
    def __init__(self, table: "RecordTable"):
        super().__init__(table)
        self.table = table
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setResizeMode(QListView.Adjust)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setMouseTracking(True)
        self.setFrameShape(QListWidget.NoFrame)
        self.setStyleSheet("QListWidget { background: transparent; border: none; outline: 0; }"
                           "QListWidget::item { background: transparent; }")

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.table.relayout()

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter) and self.currentRow() >= 0:
            self.table.activated.emit(self.table.current_id())
            return
        super().keyPressEvent(e)


class RecordTable(QWidget):
    """Rows of records: fill([(id, [cell texts], tone), ...]). Emits picked(id) on selection and activated(id)
    on double-click or Enter."""
    picked = Signal(object)
    activated = Signal(object)

    def __init__(self, cols: list[Col], name: str = "", empty: str = "Nothing here yet.", min_rows: int = 4,
                 parent=None):
        super().__init__(parent)
        self.cols = list(cols)
        self.rows: list[tuple] = []
        self.mode = TABLE
        self.widths: list[int] = []
        self.hpad, self.vpad = px(10), px(7)
        self._docs: dict = {}
        self._natural: list[int] | None = None
        self.setAccessibleName(name)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.header = _Header(self)
        self.view = _View(self)
        self.view.setAccessibleName(name)
        self.view.setItemDelegate(_Delegate(self))
        self.empty = label(empty, "dim", wrap=True)
        self.empty.setContentsMargins(self.hpad, px(10), self.hpad, px(10))
        v.addWidget(self.header)
        v.addWidget(self.view, 1)
        v.addWidget(self.empty)
        self.empty.hide()
        line = QFontMetrics(self.view.font()).height() + 2 * self.vpad
        self.view.setMinimumHeight(max(pad(150), line * min_rows))
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.view.currentRowChanged.connect(self._row_changed)
        self.view.itemDoubleClicked.connect(lambda _it: self.activated.emit(self.current_id()))

    # ---- data ------------------------------------------------------------------------------------------
    def fill(self, rows, select=None) -> None:
        """rows: (id, cells, tone). Keeps `select` (an id) selected if it is still there, else nothing."""
        self.rows = [(rid, [str(c) if c is not None else "" for c in cells], tone) for rid, cells, tone in rows]
        self._natural = None
        self._docs.clear()
        v = self.view
        v.blockSignals(True)
        v.clear()
        for _ in self.rows:
            v.addItem(QListWidgetItem())
        v.blockSignals(False)
        self.empty.setVisible(not self.rows)
        self.view.setVisible(bool(self.rows))
        self.relayout(force=True)
        if select is not None:
            self.select(select, emit=False)

    def ids(self) -> list:
        return [r[0] for r in self.rows]

    def current_id(self):
        i = self.view.currentRow()
        return self.rows[i][0] if 0 <= i < len(self.rows) else None

    def select(self, rid, emit: bool = True) -> bool:
        for i, r in enumerate(self.rows):
            if r[0] == rid:
                if not emit:
                    self.view.blockSignals(True)
                self.view.setCurrentRow(i)
                self.view.blockSignals(False)
                return True
        return False

    def _row_changed(self, i: int):
        self.picked.emit(self.rows[i][0] if 0 <= i < len(self.rows) else None)

    # ---- measuring ---------------------------------------------------------------------------------------
    def _fm(self) -> QFontMetrics:
        return QFontMetrics(self.view.font())

    def natural_widths(self) -> list[int]:
        if self._natural is None:
            fm, hfm = self._fm(), QFontMetrics(self.header.font_())
            out = []
            for i, c in enumerate(self.cols):
                w = hfm.horizontalAdvance(c.title.upper())
                for r in self.rows:
                    w = max(w, fm.horizontalAdvance(r[1][i] if i < len(r[1]) else ""))
                out.append(w + 2 * self.hpad + 2)
            self._natural = out
        return self._natural

    def _avail(self) -> int:
        return max(10, self.view.viewport().width())

    def relayout(self, force: bool = False) -> None:
        avail = self._avail()
        nat = self.natural_widths()
        mode = TABLE if sum(nat) <= avail else CARDS
        if mode == TABLE:
            spare = avail - sum(nat)
            grow = [i for i, c in enumerate(self.cols) if c.stretch] or list(range(len(self.cols)))
            widths = list(nat)
            for n, i in enumerate(grow):
                widths[i] += spare // len(grow) + (1 if n < spare % len(grow) else 0)
        else:
            widths = []
        changed = mode != self.mode or widths != self.widths
        self.mode, self.widths = mode, widths
        self.header.setVisible(mode == TABLE and bool(self.rows))
        self.view.setUniformItemSizes(mode == TABLE)
        if changed or force:
            self._docs.clear()
            self.view.doItemsLayout()
            self.header.update()
            self.view.viewport().update()

    def row_height(self, row: int) -> int:
        if self.mode == TABLE:
            return self._fm().height() + 2 * self.vpad
        return int(self._doc(row).size().height()) + 2 * self.vpad

    def _card_html(self, row: int, width: int) -> str:
        rid, cells, tone = self.rows[row]
        t = manager().theme
        fm = self._fm()
        colour = tone_colour(tone).name()
        dim = solid(t.text_dim)
        first = esc(cells[0]) if cells else ""
        pairs = []
        for i, c in enumerate(self.cols[1:], start=1):
            value = cells[i] if i < len(cells) else ""
            if not value:
                continue
            whole = fm.horizontalAdvance(f"{c.title} {value}") <= width
            gap = "&nbsp;" if whole else " "
            title = esc(c.title).replace(" ", "&nbsp;") if whole else esc(c.title)
            val = esc(value).replace(" ", "&nbsp;") if whole else esc(value)
            pairs.append(f'<span style="color:{dim};">{title}</span>{gap}{val}')
        return (f'<div style="color:{colour};"><div style="font-weight:600;">{first}</div>'
                f'<div>{" &nbsp;&nbsp;·&nbsp; ".join(pairs)}</div></div>')

    def _doc(self, row: int) -> QTextDocument:
        width = self._avail() - 2 * self.hpad
        key = (row, width)
        doc = self._docs.get(key)
        if doc is None:
            doc = QTextDocument()
            doc.setDefaultFont(self.view.font())
            doc.setDocumentMargin(0)
            doc.setHtml(self._card_html(row, width))
            doc.setTextWidth(max(20, width))
            self._docs[key] = doc
        return doc

    def paint_row(self, p: QPainter, rect: QRect, row: int) -> None:
        if not (0 <= row < len(self.rows)):
            return
        p.save()
        if self.mode == TABLE:
            _rid, cells, tone = self.rows[row]
            p.setFont(self.view.font())
            p.setPen(tone_colour(tone))
            x = rect.x()
            for i, (col, w) in enumerate(zip(self.cols, self.widths)):
                r = QRect(x + self.hpad, rect.y(), w - 2 * self.hpad, rect.height())
                p.drawText(r, ALIGN[col.align] | Qt.AlignVCenter, cells[i] if i < len(cells) else "")
                x += w
        else:
            p.translate(rect.x() + self.hpad, rect.y() + self.vpad)
            self._doc(row).drawContents(p)
        p.restore()

    def problems(self) -> list[str]:
        """Cells that would not show whole (used by the layout tests)."""
        bad = []
        if not self.rows or not self.view.isVisible():
            return bad
        if self.mode == TABLE:
            nat = self.natural_widths()
            for c, n, w in zip(self.cols, nat, self.widths):
                if w < n:
                    bad.append(f"{self.accessibleName()}: column {c.title!r} needs {n}px, has {w}px")
            if sum(self.widths) > self._avail():
                bad.append(f"{self.accessibleName()}: wider than its view")
        else:
            for i in range(len(self.rows)):
                d = self._doc(i)
                if d.idealWidth() > d.textWidth() + 1:
                    bad.append(f"{self.accessibleName()}: card {i} is {d.idealWidth():.0f}px in {d.textWidth():.0f}px")
        return bad
