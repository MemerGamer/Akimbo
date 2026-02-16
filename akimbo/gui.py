"""PyQt6 GUI for Akimbo."""

import json
import sys

from PyQt6.QtCore import QThread, pyqtSignal, Qt
from PyQt6.QtGui import QColor, QFont
from PyQt6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMainWindow,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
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


# ─── Colors ──────────────────────────────────────────────────────────

DARK_BG = "#1e1e2e"
DARK_SURFACE = "#2a2a3c"
DARK_BORDER = "#3a3a4c"
ACCENT = "#89b4fa"
GREEN = "#a6e3a1"
YELLOW = "#f9e2af"
RED = "#f38ba8"
TEXT = "#cdd6f4"
TEXT_DIM = "#6c7086"

STYLESHEET = f"""
    QMainWindow, QWidget {{
        background-color: {DARK_BG};
        color: {TEXT};
    }}
    QTabWidget::pane {{
        border: 1px solid {DARK_BORDER};
        border-radius: 6px;
        background-color: {DARK_SURFACE};
    }}
    QTabBar::tab {{
        background-color: {DARK_SURFACE};
        color: {TEXT_DIM};
        padding: 10px 20px;
        border: 1px solid {DARK_BORDER};
        border-bottom: none;
        border-top-left-radius: 6px;
        border-top-right-radius: 6px;
        margin-right: 2px;
    }}
    QTabBar::tab:selected {{
        background-color: {DARK_BG};
        color: {ACCENT};
        border-bottom: 2px solid {ACCENT};
    }}
    QTableWidget {{
        background-color: {DARK_SURFACE};
        alternate-background-color: {DARK_BG};
        border: 1px solid {DARK_BORDER};
        border-radius: 6px;
        gridline-color: {DARK_BORDER};
        color: {TEXT};
        selection-background-color: {ACCENT};
        selection-color: {DARK_BG};
    }}
    QTableWidget::item {{
        padding: 6px;
    }}
    QHeaderView::section {{
        background-color: {DARK_SURFACE};
        color: {ACCENT};
        padding: 8px;
        border: 1px solid {DARK_BORDER};
        font-weight: bold;
    }}
    QPushButton {{
        background-color: {ACCENT};
        color: {DARK_BG};
        border: none;
        border-radius: 6px;
        padding: 10px 24px;
        font-weight: bold;
        font-size: 14px;
    }}
    QPushButton:hover {{
        background-color: #b4d0fb;
    }}
    QPushButton:pressed {{
        background-color: #6a9ae8;
    }}
    QPushButton:disabled {{
        background-color: {DARK_BORDER};
        color: {TEXT_DIM};
    }}
    QProgressBar {{
        border: 1px solid {DARK_BORDER};
        border-radius: 6px;
        background-color: {DARK_SURFACE};
        text-align: center;
        color: {TEXT};
        height: 24px;
    }}
    QProgressBar::chunk {{
        background-color: {ACCENT};
        border-radius: 5px;
    }}
    QLabel {{
        color: {TEXT};
    }}
"""


# ─── Worker Thread ───────────────────────────────────────────────────


class FetchWorker(QThread):
    """Runs all fetching + matching off the main thread."""

    progress = pyqtSignal(str)
    finished = pyqtSignal(dict)
    error = pyqtSignal(str)

    def __init__(self, config: AppConfig):
        super().__init__()
        self.config = config

    def run(self):
        try:
            cfg = self.config

            self.progress.emit("Resolving Steam ID...")
            steam_id = resolve_steam_id(
                cfg.steam.api_key, cfg.steam.steam_id
            )

            self.progress.emit("Fetching Steam owned games...")
            s_owned = steam_owned_games(cfg.steam.api_key, steam_id)

            self.progress.emit("Fetching Steam wishlist...")
            s_wish = steam_wishlist_games(cfg.steam.api_key, steam_id)

            self.progress.emit("Fetching Epic owned games...")
            e_owned = epic_owned()

            self.progress.emit("Fetching Epic wishlist...")
            e_wish = epic_wishlist()

            self.progress.emit("Comparing libraries...")
            threshold = cfg.matching.threshold
            owned_dupes = find_matches(s_owned, e_owned, threshold)
            sw_in_epic = find_matches(s_wish, e_owned, threshold)
            ew_in_steam = find_matches(e_wish, s_owned, threshold)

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
        self.setWindowTitle("Akimbo — Library Comparator")
        self.setMinimumSize(900, 600)
        self.resize(1100, 700)
        self._build_ui()

    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        # ── Header ──
        header_layout = QHBoxLayout()
        title = QLabel("⚔  Akimbo")
        title_font = QFont()
        title_font.setPointSize(22)
        title_font.setBold(True)
        title.setFont(title_font)
        title.setStyleSheet(f"color: {ACCENT};")

        subtitle = QLabel("Steam ↔ Epic Library & Wishlist Comparator")
        subtitle.setStyleSheet(f"color: {TEXT_DIM}; font-size: 13px;")

        header_layout.addWidget(title)
        header_layout.addWidget(subtitle)
        header_layout.addStretch()

        self.scan_btn = QPushButton("🔍  Scan Libraries")
        self.scan_btn.clicked.connect(self._start_scan)
        header_layout.addWidget(self.scan_btn)

        layout.addLayout(header_layout)

        # ── Progress ──
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 0)  # indeterminate
        self.progress_bar.setVisible(False)
        layout.addWidget(self.progress_bar)

        self.status_label = QLabel("")
        self.status_label.setStyleSheet(
            f"color: {TEXT_DIM}; font-size: 12px;"
        )
        layout.addWidget(self.status_label)

        # ── Stats row ──
        self.stats_layout = QHBoxLayout()
        self.stat_labels: dict[str, QLabel] = {}
        for key, label in [
            ("steam_owned", "Steam Owned"),
            ("epic_owned", "Epic Owned"),
            ("steam_wish", "Steam Wishlist"),
            ("epic_wish", "Epic Wishlist"),
        ]:
            card = self._make_stat_card(label, "—")
            self.stat_labels[key] = card["value"]
            self.stats_layout.addWidget(card["widget"])
        layout.addLayout(self.stats_layout)

        # ── Tabs ──
        self.tabs = QTabWidget()
        self.table_dupes = self._make_table(
            ["Steam Title", "Epic Title", "Match"]
        )
        self.table_sw_epic = self._make_table(
            ["Wishlist Title", "Epic Title", "Match"]
        )
        self.table_ew_steam = self._make_table(
            ["Wishlist Title", "Steam Title", "Match"]
        )
        self.tabs.addTab(
            self.table_dupes, "🔁  Owned Duplicates"
        )
        self.tabs.addTab(
            self.table_sw_epic, "📋  Steam Wishlist → Epic"
        )
        self.tabs.addTab(
            self.table_ew_steam, "📋  Epic Wishlist → Steam"
        )
        layout.addWidget(self.tabs)

    def _make_stat_card(
        self, label: str, value: str
    ) -> dict:
        widget = QWidget()
        widget.setStyleSheet(
            f"background-color: {DARK_SURFACE}; "
            f"border: 1px solid {DARK_BORDER}; "
            f"border-radius: 8px;"
        )
        vbox = QVBoxLayout(widget)
        vbox.setContentsMargins(16, 12, 16, 12)

        lbl = QLabel(label)
        lbl.setStyleSheet(f"color: {TEXT_DIM}; font-size: 11px; border: none;")
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)

        val = QLabel(value)
        val.setStyleSheet(
            f"color: {ACCENT}; font-size: 24px; "
            f"font-weight: bold; border: none;"
        )
        val.setAlignment(Qt.AlignmentFlag.AlignCenter)

        vbox.addWidget(val)
        vbox.addWidget(lbl)
        return {"widget": widget, "value": val}

    def _make_table(self, headers: list[str]) -> QTableWidget:
        table = QTableWidget(0, len(headers))
        table.setHorizontalHeaderLabels(headers)
        table.setAlternatingRowColors(True)
        table.setEditTriggers(
            QTableWidget.EditTrigger.NoEditTriggers
        )
        table.setSelectionBehavior(
            QTableWidget.SelectionBehavior.SelectRows
        )
        table.verticalHeader().setVisible(False)

        header = table.horizontalHeader()
        for i in range(len(headers) - 1):
            header.setSectionResizeMode(
                i, QHeaderView.ResizeMode.Stretch
            )
        header.setSectionResizeMode(
            len(headers) - 1,
            QHeaderView.ResizeMode.ResizeToContents,
        )
        return table

    def _start_scan(self):
        self.scan_btn.setEnabled(False)
        self.progress_bar.setVisible(True)
        self.status_label.setText("Starting scan...")

        self.worker = FetchWorker(self.config)
        self.worker.progress.connect(self._on_progress)
        self.worker.finished.connect(self._on_finished)
        self.worker.error.connect(self._on_error)
        self.worker.start()

    def _on_progress(self, msg: str):
        self.status_label.setText(msg)

    def _on_error(self, msg: str):
        self.progress_bar.setVisible(False)
        self.scan_btn.setEnabled(True)
        self.status_label.setText(f"❌ Error: {msg}")
        self.status_label.setStyleSheet(
            f"color: {RED}; font-size: 12px;"
        )

    def _on_finished(self, data: dict):
        self.progress_bar.setVisible(False)
        self.scan_btn.setEnabled(True)
        self.status_label.setText("✅ Scan complete!")
        self.status_label.setStyleSheet(
            f"color: {GREEN}; font-size: 12px;"
        )

        # Update stats
        self.stat_labels["steam_owned"].setText(
            str(len(data["steam_owned"]))
        )
        self.stat_labels["epic_owned"].setText(
            str(len(data["epic_owned"]))
        )
        self.stat_labels["steam_wish"].setText(
            str(len(data["steam_wish"]))
        )
        self.stat_labels["epic_wish"].setText(
            str(len(data["epic_wish"]))
        )

        # Update tab labels with counts
        self.tabs.setTabText(
            0,
            f"🔁  Owned Duplicates ({len(data['owned_dupes'])})",
        )
        self.tabs.setTabText(
            1,
            f"📋  Steam Wishlist → Epic "
            f"({len(data['steam_wish_in_epic'])})",
        )
        self.tabs.setTabText(
            2,
            f"📋  Epic Wishlist → Steam "
            f"({len(data['epic_wish_in_steam'])})",
        )

        # Populate tables
        self._fill_table(self.table_dupes, data["owned_dupes"])
        self._fill_table(
            self.table_sw_epic, data["steam_wish_in_epic"]
        )
        self._fill_table(
            self.table_ew_steam, data["epic_wish_in_steam"]
        )

        # Save JSON if configured
        if self.config.output.json_out:
            self._save_json(data)

    def _fill_table(
        self,
        table: QTableWidget,
        matches: list[MatchResult],
    ):
        table.setRowCount(len(matches))
        for row, (a, b, score) in enumerate(matches):
            item_a = QTableWidgetItem(a.title)
            item_b = QTableWidgetItem(b.title)

            tag = "exact" if score == 100 else f"fuzzy {score}%"
            item_score = QTableWidgetItem(tag)
            item_score.setTextAlignment(
                Qt.AlignmentFlag.AlignCenter
            )

            color = (
                QColor(GREEN) if score == 100 else QColor(YELLOW)
            )
            item_score.setForeground(color)

            table.setItem(row, 0, item_a)
            table.setItem(row, 1, item_b)
            table.setItem(row, 2, item_score)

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
        path = self.config.output.json_out
        with open(path, "w") as f:
            json.dump(output, f, indent=2)


def run_gui(config: AppConfig):
    """Launch the Akimbo GUI."""
    app = QApplication(sys.argv)
    app.setStyleSheet(STYLESHEET)
    window = AkimboWindow(config)
    window.show()
    sys.exit(app.exec())