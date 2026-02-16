"""PyQt6 GUI for Akimbo — modern minimal edition."""

import json
import sys

from PyQt6.QtCore import (
    QEasingCurve,
    QPropertyAnimation,
    QSequentialAnimationGroup,
    Qt,
    QThread,
    QTimer,
    pyqtSignal,
)
from PyQt6.QtGui import (
    QColor,
    QFont,
    QPainter,
    QPainterPath,
    QPen,
)
from PyQt6.QtWidgets import (
    QApplication,
    QGraphicsDropShadowEffect,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .config import AppConfig
from .epic import get_owned_games as epic_owned
from .epic import get_wishlist as epic_wishlist
from .matcher import find_matches
from .models import Game
from .steam import (
    get_owned_games as steam_owned_games,
    get_wishlist as steam_wishlist_games,
    resolve_steam_id,
)

type MatchResult = tuple[Game, Game, int]


# ─── Palette ─────────────────────────────────────────────────────────
# Qt rgba() requires integer alpha 0-255, NOT decimal 0.0-1.0.

BG = "#111117"
SURFACE = "#19191f"
SURFACE_2 = "#1f1f27"
SURFACE_3 = "#26262f"
BORDER = "rgba(255, 255, 255, 10)"  # ~0.04
ACCENT = "#7c8aff"
ACCENT_SOFT = "rgba(124, 138, 255, 20)"  # ~0.08
ACCENT_SOFTER = "rgba(124, 138, 255, 10)"  # ~0.04
ACCENT_FOCUS = "rgba(124, 138, 255, 77)"  # ~0.30
GREEN = "#6ee7a0"
GREEN_SOFT = "rgba(110, 231, 160, 26)"  # ~0.10
AMBER = "#fbbf60"
AMBER_SOFT = "rgba(251, 191, 96, 26)"  # ~0.10
RED = "#f47272"
TEXT = "#e2e2ea"
TEXT_2 = "#9898a8"
TEXT_3 = "#56566a"

RADIUS_SM = "10px"
RADIUS_XS = "8px"

FONT_STACK = '"Inter", "SF Pro Display", "Segoe UI", sans-serif'

STYLESHEET = f"""
    * {{
        font-family: {FONT_STACK};
    }}

    QMainWindow, QWidget#central {{
        background-color: {BG};
        color: {TEXT};
    }}

    /* ── Scrollbar ── */
    QScrollBar:vertical {{
        background: transparent;
        width: 6px;
        margin: 0;
    }}
    QScrollBar::handle:vertical {{
        background: {SURFACE_3};
        border-radius: 3px;
        min-height: 40px;
    }}
    QScrollBar::handle:vertical:hover {{
        background: {TEXT_3};
    }}
    QScrollBar::add-line:vertical,
    QScrollBar::sub-line:vertical,
    QScrollBar::add-page:vertical,
    QScrollBar::sub-page:vertical {{
        background: none;
        height: 0;
    }}
    QScrollBar:horizontal {{
        height: 0;
    }}

    /* ── Table ── */
    QTableWidget {{
        background-color: {SURFACE};
        alternate-background-color: {SURFACE_2};
        border: none;
        border-radius: 14px;
        gridline-color: transparent;
        color: {TEXT};
        selection-background-color: {ACCENT_SOFT};
        selection-color: {TEXT};
        font-size: 13px;
    }}
    QTableWidget::item {{
        padding: 10px 16px;
        border: none;
    }}
    QTableWidget::item:hover {{
        background-color: {ACCENT_SOFTER};
    }}
    QHeaderView::section {{
        background-color: {SURFACE};
        color: {TEXT_3};
        padding: 12px 16px;
        border: none;
        border-bottom: 1px solid {BORDER};
        font-weight: bold;
        font-size: 10px;
    }}

    /* ── Search ── */
    QLineEdit#search {{
        background-color: {SURFACE};
        color: {TEXT};
        border: 1px solid {BORDER};
        border-radius: {RADIUS_XS};
        padding: 10px 16px;
        font-size: 13px;
        selection-background-color: {ACCENT_SOFT};
    }}
    QLineEdit#search:focus {{
        border: 1px solid {ACCENT_FOCUS};
    }}

    /* ── Progress ── */
    QProgressBar {{
        border: none;
        border-radius: 2px;
        background-color: {SURFACE_2};
        max-height: 4px;
        min-height: 4px;
    }}
    QProgressBar::chunk {{
        background-color: {ACCENT};
        border-radius: 2px;
    }}

    QLabel {{
        border: none;
    }}
"""


# ─── Utility ─────────────────────────────────────────────────────────


def _shadow(
    parent: QWidget,
    blur: int = 24,
    dy: int = 6,
    opacity: int = 50,
) -> QGraphicsDropShadowEffect:
    s = QGraphicsDropShadowEffect(parent)
    s.setBlurRadius(blur)
    s.setOffset(0, dy)
    s.setColor(QColor(0, 0, 0, opacity))
    return s


def _fade_in(widget: QWidget, duration: int = 400, delay: int = 0):
    effect = QGraphicsOpacityEffect(widget)
    widget.setGraphicsEffect(effect)
    anim = QPropertyAnimation(effect, b"opacity", widget)
    anim.setStartValue(0.0)
    anim.setEndValue(1.0)
    anim.setDuration(duration)
    anim.setEasingCurve(QEasingCurve.Type.OutCubic)
    if delay:
        group = QSequentialAnimationGroup(widget)
        group.addPause(delay)
        group.addAnimation(anim)
        group.start()
    else:
        anim.start()


# ─── Custom Title Bar ───────────────────────────────────────────────


class TitleBar(QWidget):
    """Minimal draggable title bar for a frameless window."""

    def __init__(self, parent: QMainWindow):
        super().__init__(parent)
        self.window = parent
        self._drag_pos = None
        self.setFixedHeight(48)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(20, 0, 12, 0)
        layout.setSpacing(8)

        dot = QLabel("●")
        dot.setStyleSheet(f"color: {ACCENT}; font-size: 10px;")
        layout.addWidget(dot)

        title = QLabel("Akimbo")
        title.setStyleSheet(f"color: {TEXT_2}; font-size: 12px; font-weight: bold;")
        layout.addWidget(title)
        layout.addStretch()

        for symbol, color, action in [
            ("─", TEXT_3, self.window.showMinimized),
            ("□", TEXT_3, self._toggle_max),
            ("✕", RED, self.window.close),
        ]:
            btn = QPushButton(symbol)
            btn.setFixedSize(32, 32)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setStyleSheet(
                "QPushButton {"
                f"  background: transparent; color: {color};"
                "  border: none; border-radius: 6px; font-size: 13px;"
                "}"
                "QPushButton:hover {"
                f"  background: {SURFACE_3};"
                "}"
            )
            btn.clicked.connect(action)
            layout.addWidget(btn)

    def _toggle_max(self):
        if self.window.isMaximized():
            self.window.showNormal()
        else:
            self.window.showMaximized()

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = e.globalPosition().toPoint() - self.window.pos()

    def mouseMoveEvent(self, e):
        if self._drag_pos and e.buttons() & Qt.MouseButton.LeftButton:
            self.window.move(e.globalPosition().toPoint() - self._drag_pos)

    def mouseReleaseEvent(self, e):
        self._drag_pos = None

    def mouseDoubleClickEvent(self, e):
        self._toggle_max()


# ─── Stat Card ───────────────────────────────────────────────────────


class StatCard(QWidget):
    """Single-metric card with counting animation."""

    def __init__(self, label: str, accent: str = ACCENT):
        super().__init__()
        self._accent = accent
        self._target = 0
        self._current = 0

        self.setFixedHeight(84)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setGraphicsEffect(_shadow(self, 20, 4, 35))

        vbox = QVBoxLayout(self)
        vbox.setContentsMargins(20, 16, 20, 16)
        vbox.setSpacing(4)

        self.val = QLabel("—")
        self.val.setStyleSheet(f"color: {accent}; font-size: 26px; font-weight: bold;")
        self.desc = QLabel(label.upper())
        self.desc.setStyleSheet(f"color: {TEXT_3}; font-size: 10px; font-weight: bold;")
        vbox.addWidget(self.val)
        vbox.addWidget(self.desc)

        self._timer = QTimer(self)
        self._timer.setInterval(20)
        self._timer.timeout.connect(self._tick)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(self.rect().toRectF(), 14, 14)
        p.fillPath(path, QColor(SURFACE))
        p.end()

    def set_value(self, n: int):
        self._target = n
        self._current = 0
        self._timer.start()

    def _tick(self):
        step = max(1, (self._target - self._current) // 5)
        self._current = min(self._current + step, self._target)
        self.val.setText(f"{self._current:,}")
        if self._current >= self._target:
            self._timer.stop()


# ─── Segment Control (tab replacement) ──────────────────────────────


class SegmentButton(QPushButton):
    """One button inside the segment control."""

    ACTIVE_STYLE = (
        "QPushButton {"
        f"  background: {ACCENT_SOFT}; color: {ACCENT};"
        f"  border: none; border-radius: {RADIUS_XS};"
        "  font-size: 12px; font-weight: bold;"
        "  padding: 0 16px;"
        "}"
    )

    INACTIVE_STYLE = (
        "QPushButton {"
        f"  background: transparent; color: {TEXT_3};"
        f"  border: none; border-radius: {RADIUS_XS};"
        "  font-size: 12px; font-weight: bold;"
        "  padding: 0 16px;"
        "}"
        "QPushButton:hover {"
        f"  color: {TEXT_2};"
        f"  background: {ACCENT_SOFTER};"
        "}"
    )

    def __init__(self, text: str, index: int):
        super().__init__(text)
        self.index = index
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(36)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.mark_active(False)

    def mark_active(self, active: bool):
        self.setStyleSheet(self.ACTIVE_STYLE if active else self.INACTIVE_STYLE)


class SegmentControl(QWidget):
    """iOS-style segmented control that replaces QTabWidget."""

    changed = pyqtSignal(int)

    def __init__(self, labels: list[str]):
        super().__init__()
        self.buttons: list[SegmentButton] = []
        self.setFixedHeight(44)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(4)

        for i, text in enumerate(labels):
            btn = SegmentButton(text, i)
            btn.clicked.connect(lambda _, idx=i: self._select(idx))
            layout.addWidget(btn)
            self.buttons.append(btn)

        self._select(0)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(self.rect().toRectF(), 12, 12)
        p.fillPath(path, QColor(SURFACE))
        p.end()

    def _select(self, idx: int):
        for btn in self.buttons:
            btn.setChecked(btn.index == idx)
            btn.mark_active(btn.index == idx)
        self.changed.emit(idx)

    def set_label(self, idx: int, text: str):
        self.buttons[idx].setText(text)
        self.buttons[idx].mark_active(self.buttons[idx].isChecked())


# ─── Score Pill ──────────────────────────────────────────────────────


class ScorePill(QWidget):
    def __init__(self, score: int):
        super().__init__()
        self.setFixedSize(72, 26)
        if score == 100:
            self._bg = QColor(110, 231, 160, 26)
            self._fg = QColor(GREEN)
            self._text = "EXACT"
        elif score >= 90:
            self._bg = QColor(251, 191, 96, 26)
            self._fg = QColor(AMBER)
            self._text = f"{score}%"
        else:
            self._bg = QColor(124, 138, 255, 20)
            self._fg = QColor(ACCENT)
            self._text = f"{score}%"

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(self.rect().toRectF(), 13, 13)
        p.fillPath(path, self._bg)

        font = p.font()
        font.setPixelSize(11)
        font.setWeight(QFont.Weight.Bold)
        p.setFont(font)
        p.setPen(self._fg)
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self._text)
        p.end()


# ─── Empty State ─────────────────────────────────────────────────────


class EmptyState(QWidget):
    def __init__(
        self,
        heading: str = "No data yet",
        sub: str = "Scan to begin",
    ):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.setSpacing(8)

        icon = QLabel("◇")
        icon.setStyleSheet(f"color: {TEXT_3}; font-size: 36px;")
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)

        h = QLabel(heading)
        h.setStyleSheet(f"color: {TEXT_2}; font-size: 14px; font-weight: bold;")
        h.setAlignment(Qt.AlignmentFlag.AlignCenter)

        s = QLabel(sub)
        s.setStyleSheet(f"color: {TEXT_3}; font-size: 12px;")
        s.setAlignment(Qt.AlignmentFlag.AlignCenter)

        layout.addWidget(icon)
        layout.addWidget(h)
        layout.addWidget(s)


# ─── Worker Thread ───────────────────────────────────────────────────


class FetchWorker(QThread):
    progress = pyqtSignal(str, int)
    finished = pyqtSignal(dict)
    error = pyqtSignal(str)
    STEPS = 6

    def __init__(self, config: AppConfig):
        super().__init__()
        self.config = config

    def run(self):
        try:
            cfg = self.config

            self.progress.emit("Resolving Steam ID…", 1)
            steam_id = resolve_steam_id(cfg.steam.api_key, cfg.steam.steam_id)

            self.progress.emit("Fetching Steam library…", 2)
            s_owned = steam_owned_games(cfg.steam.api_key, steam_id)

            self.progress.emit("Fetching Steam wishlist…", 3)
            ttl = cfg.cache.steam_applist_ttl_hours * 3600
            s_wish = steam_wishlist_games(cfg.steam.api_key, steam_id, ttl)

            self.progress.emit("Fetching Epic library…", 4)
            e_owned = epic_owned()

            self.progress.emit("Fetching Epic wishlist…", 5)
            e_wish = epic_wishlist()

            self.progress.emit("Matching…", 6)
            t = cfg.matching.threshold
            owned_dupes = find_matches(s_owned, e_owned, t)
            sw_in_epic = find_matches(s_wish, e_owned, t)
            ew_in_steam = find_matches(e_wish, s_owned, t)

            self.finished.emit(
                {
                    "steam_owned": s_owned,
                    "epic_owned": e_owned,
                    "steam_wish": s_wish,
                    "epic_wish": e_wish,
                    "owned_dupes": owned_dupes,
                    "steam_wish_in_epic": sw_in_epic,
                    "epic_wish_in_steam": ew_in_steam,
                }
            )
        except Exception as e:
            self.error.emit(str(e))


# ─── Main Window ─────────────────────────────────────────────────────


class AkimboWindow(QMainWindow):
    def __init__(self, config: AppConfig):
        super().__init__()
        self.config = config
        self.worker = None
        self._data: dict | None = None

        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Window)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setMinimumSize(1000, 660)
        self.resize(1160, 760)
        self._build()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(self.rect().toRectF(), 16, 16)
        p.fillPath(path, QColor(BG))
        p.setPen(QPen(QColor(255, 255, 255, 10), 1))
        p.drawPath(path)
        p.end()

    def _build(self):
        central = QWidget()
        central.setObjectName("central")
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.title_bar = TitleBar(self)
        root.addWidget(self.title_bar)

        content = QWidget()
        cl = QVBoxLayout(content)
        cl.setContentsMargins(28, 8, 28, 24)
        cl.setSpacing(20)

        cl.addLayout(self._build_header())
        cl.addWidget(self._build_progress())
        cl.addLayout(self._build_stats())
        cl.addWidget(self._build_body(), stretch=1)

        root.addWidget(content, stretch=1)

    def _build_header(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(0)

        col = QVBoxLayout()
        col.setSpacing(2)

        title = QLabel("Akimbo - Game Library Comparator")
        title.setStyleSheet(f"color: {TEXT}; font-size: 20px; font-weight: bold;")

        sub = QLabel("Find duplicates across Steam & Epic")
        sub.setStyleSheet(f"color: {TEXT_3}; font-size: 12px;")

        col.addWidget(title)
        col.addWidget(sub)
        row.addLayout(col)
        row.addStretch()

        self.scan_btn = QPushButton("Scan")
        self.scan_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.scan_btn.setFixedSize(100, 40)
        self.scan_btn.setStyleSheet(
            "QPushButton {"
            f"  background: {ACCENT}; color: #fff;"
            f"  border: none; border-radius: {RADIUS_XS};"
            "  font-size: 13px; font-weight: bold;"
            "}"
            "QPushButton:hover {"
            "  background: #8f9bff;"
            "}"
            "QPushButton:pressed {"
            "  background: #6a76e0;"
            "}"
            "QPushButton:disabled {"
            f"  background: {SURFACE_3}; color: {TEXT_3};"
            "}"
        )
        self.scan_btn.clicked.connect(self._start_scan)
        row.addWidget(self.scan_btn)

        return row

    def _build_progress(self) -> QWidget:
        w = QWidget()
        vbox = QVBoxLayout(w)
        vbox.setContentsMargins(0, 0, 0, 0)
        vbox.setSpacing(6)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, FetchWorker.STEPS)
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setVisible(False)
        vbox.addWidget(self.progress_bar)

        self.status = QLabel("")
        self.status.setStyleSheet(
            f"color: {TEXT_3}; font-size: 11px; font-weight: bold;"
        )
        vbox.addWidget(self.status)

        return w

    def _build_stats(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(12)
        self.cards: dict[str, StatCard] = {}

        defs = [
            ("steam_owned", "Steam Library", ACCENT),
            ("epic_owned", "Epic Library", "#b4befe"),
            ("steam_wish", "Steam Wishlist", AMBER),
            ("epic_wish", "Epic Wishlist", GREEN),
        ]
        for key, label, color in defs:
            card = StatCard(label, color)
            self.cards[key] = card
            row.addWidget(card)

        return row

    def _build_body(self) -> QWidget:
        body = QWidget()
        vbox = QVBoxLayout(body)
        vbox.setContentsMargins(0, 0, 0, 0)
        vbox.setSpacing(12)

        top_row = QHBoxLayout()
        top_row.setSpacing(12)

        self.segment = SegmentControl(
            ["Duplicates", "Steam Wishlist → Epic", "Epic Wishlist → Steam"]
        )
        self.segment.changed.connect(self._on_tab)
        top_row.addWidget(self.segment, stretch=1)

        self.search = QLineEdit()
        self.search.setObjectName("search")
        self.search.setPlaceholderText("Search…")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedSize(200, 36)
        self.search.textChanged.connect(self._on_filter)
        top_row.addWidget(self.search)

        vbox.addLayout(top_row)

        self.stack = QStackedWidget()
        self.tables: list[QTableWidget] = []
        self.empties: list[EmptyState] = []
        self.wrappers: list[QStackedWidget] = []

        headers_list = [
            ["Steam Title", "Epic Title", "Score"],
            ["Wishlist Title", "Epic Title", "Score"],
            ["Wishlist Title", "Steam Title", "Score"],
        ]
        empty_texts = [
            ("No duplicates found", "Shared games appear here"),
            ("No matches", "Wishlisted → owned matches appear here"),
            ("No matches", "Wishlisted → owned matches appear here"),
        ]

        for hdrs, (eh, es) in zip(headers_list, empty_texts):
            wrapper = QStackedWidget()
            empty = EmptyState(eh, es)
            table = self._make_table(hdrs)

            wrapper.addWidget(empty)  # index 0
            wrapper.addWidget(table)  # index 1
            wrapper.setCurrentIndex(0)

            self.tables.append(table)
            self.empties.append(empty)
            self.wrappers.append(wrapper)
            self.stack.addWidget(wrapper)

        self.stack.setCurrentIndex(0)
        vbox.addWidget(self.stack, stretch=1)

        return body

    def _make_table(self, headers: list[str]) -> QTableWidget:
        t = QTableWidget(0, len(headers))
        t.setHorizontalHeaderLabels(headers)
        t.setAlternatingRowColors(True)
        t.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        t.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        t.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        t.verticalHeader().setVisible(False)
        t.setShowGrid(False)
        t.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        hdr = t.horizontalHeader()
        for i in range(len(headers) - 1):
            hdr.setSectionResizeMode(i, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(len(headers) - 1, QHeaderView.ResizeMode.Fixed)
        t.setColumnWidth(len(headers) - 1, 100)

        return t

    # ── Actions ──

    def _on_tab(self, idx: int):
        self.stack.setCurrentIndex(idx)
        self._on_filter()

    def _on_filter(self, _: str | None = None):
        idx = self.stack.currentIndex()
        table = self.tables[idx]
        q = self.search.text().strip().lower()
        for row in range(table.rowCount()):
            show = True
            if q:
                texts = []
                for col in range(table.columnCount() - 1):
                    item = table.item(row, col)
                    if item:
                        texts.append(item.text().lower())
                show = any(q in t for t in texts)
            table.setRowHidden(row, not show)

    def _start_scan(self):
        self.scan_btn.setEnabled(False)
        self.scan_btn.setText("Scanning…")
        self.progress_bar.setValue(0)
        self.progress_bar.setVisible(True)
        self.status.setText("Starting…")
        self.status.setStyleSheet(
            f"color: {TEXT_3}; font-size: 11px; font-weight: bold;"
        )

        self.worker = FetchWorker(self.config)
        self.worker.progress.connect(self._on_progress)
        self.worker.finished.connect(self._on_finished)
        self.worker.error.connect(self._on_error)
        self.worker.start()

    def _on_progress(self, msg: str, step: int):
        self.status.setText(msg)
        self.progress_bar.setValue(step)

    def _on_error(self, msg: str):
        self.progress_bar.setVisible(False)
        self.scan_btn.setEnabled(True)
        self.scan_btn.setText("Scan")
        self.status.setText(msg)
        self.status.setStyleSheet(f"color: {RED}; font-size: 11px; font-weight: bold;")

    def _on_finished(self, data: dict):
        self.progress_bar.setVisible(False)
        self.scan_btn.setEnabled(True)
        self.scan_btn.setText("Scan")
        self.status.setText("Done")
        self.status.setStyleSheet(
            f"color: {GREEN}; font-size: 11px; font-weight: bold;"
        )
        self._data = data

        for key in (
            "steam_owned",
            "epic_owned",
            "steam_wish",
            "epic_wish",
        ):
            self.cards[key].set_value(len(data[key]))

        # Same logic as CLI: Steam wish vs Epic library, Epic wish vs Steam library
        lists = [
            data["owned_dupes"],
            data["steam_wish_in_epic"],   # Steam wishlist → already own on Epic
            data["epic_wish_in_steam"],  # Epic wishlist → already own on Steam
        ]
        seg_labels = [
            "Duplicates",
            "Steam Wishlist → Epic",
            "Epic Wishlist → Steam",
        ]

        for i, (matches, base_label) in enumerate(zip(lists, seg_labels)):
            n = len(matches)
            self.segment.set_label(i, f"{base_label}  {n}" if n else base_label)
            self._fill(self.tables[i], matches)
            self.wrappers[i].setCurrentIndex(1 if n else 0)

        for i, card in enumerate(self.cards.values()):
            _fade_in(card, 350, i * 60)

        if self.config.output.json_out:
            self._save_json(data)

    def _fill(self, table: QTableWidget, matches: list[MatchResult]):
        matches = sorted(matches, key=lambda m: -m[2])
        table.setRowCount(len(matches))
        for row, (a, b, score) in enumerate(matches):
            table.setItem(row, 0, QTableWidgetItem(a.title))
            table.setItem(row, 1, QTableWidgetItem(b.title))
            table.setCellWidget(row, 2, ScorePill(score))
            table.setRowHeight(row, 44)

    def _save_json(self, data: dict):
        output = {
            "owned_duplicates": [
                {"steam": a.title, "epic": b.title, "score": s}
                for a, b, s in data["owned_dupes"]
            ],
            "steam_wishlist_owned_on_epic": [
                {
                    "wishlist_title": a.title,
                    "epic_title": b.title,
                    "score": s,
                }
                for a, b, s in data["steam_wish_in_epic"]
            ],
            "epic_wishlist_owned_on_steam": [
                {
                    "wishlist_title": a.title,
                    "steam_title": b.title,
                    "score": s,
                }
                for a, b, s in data["epic_wish_in_steam"]
            ],
        }
        with open(self.config.output.json_out, "w") as f:
            json.dump(output, f, indent=2)


def run_gui(config: AppConfig):
    """Launch the Akimbo GUI."""
    app = QApplication(sys.argv)
    app.setStyleSheet(STYLESHEET)
    window = AkimboWindow(config)
    window.show()
    sys.exit(app.exec())
