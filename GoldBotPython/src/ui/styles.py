"""
QSS Dark Stylesheet for GoldBotPython.

Design goals:
- Consistent font sizes and weights throughout
- Properly aligned widgets (no skewed labels)
- Full Turkish character support (via font stack)
- Professional dark gold trading theme
- Responsive layouts (no fixed pixel hacks)
"""

# ---------------------------------------------------------------------------
# Colour palette constants  (also used in Python code)
# ---------------------------------------------------------------------------

COLOR_PROFIT    = "#27ae60"
COLOR_LOSS      = "#e74c3c"
COLOR_NEUTRAL   = "#a0a0c0"
COLOR_ACCENT    = "#e94560"
COLOR_BG        = "#1a1a2e"
COLOR_BG_PANEL  = "#16213e"
COLOR_BG_WIDGET = "#0d1b2a"
COLOR_BG_INPUT  = "#0a1525"
COLOR_BORDER    = "#2a3050"
COLOR_PRICE     = "#f0c040"
COLOR_TF_H1     = "#e94560"
COLOR_TF_M15    = "#f0a030"
COLOR_TF_M5     = "#4090e0"
COLOR_TF_M1     = "#30c090"
COLOR_HEADER    = "#a0b8d0"

# ---------------------------------------------------------------------------
# QSS
# ---------------------------------------------------------------------------

DARK_STYLE = """
/* ── Global ─────────────────────────────────────────── */
QMainWindow, QDialog {
    background-color: #1a1a2e;
}

QWidget {
    background-color: #1a1a2e;
    color: #d8dde8;
    font-family: 'Segoe UI', 'Noto Sans', 'Arial Unicode MS', Arial, sans-serif;
    font-size: 11px;
}

/* ── Tab widget ──────────────────────────────────────── */
QTabWidget::pane {
    border: 1px solid #2a3050;
    background-color: #16213e;
    border-radius: 0px 6px 6px 6px;
    padding: 4px;
}

QTabBar {
    background-color: transparent;
}

QTabBar::tab {
    background-color: #0f3460;
    color: #8090a8;
    padding: 10px 12px;
    border: 1px solid #2a3050;
    border-bottom: none;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    min-width: 160px;
    font-size: 12px;
    font-weight: 600;
    font-family: 'Segoe UI', Arial, sans-serif;
}

QTabBar::tab:selected {
    background-color: #e94560;
    color: #ffffff;
    font-weight: bold;
    border-color: #e94560;
}

QTabBar::tab:hover:!selected {
    background-color: #1a4880;
    color: #d8dde8;
}

/* ── Buttons ─────────────────────────────────────────── */
QPushButton {
    background-color: #0f3460;
    color: #d8dde8;
    border: 1px solid #2a3050;
    border-radius: 6px;
    padding: 8px 18px;
    font-size: 11px;
    font-weight: 600;
    font-family: 'Segoe UI', Arial, sans-serif;
    min-height: 36px;
    min-width: 120px;
}

QPushButton:hover {
    background-color: #1a4880;
    border-color: #e94560;
    color: #ffffff;
}

QPushButton:pressed {
    background-color: #e94560;
    border-color: #e94560;
    color: #ffffff;
}

QPushButton:disabled {
    background-color: #1a1a2e;
    color: #404060;
    border-color: #1e2040;
}

QPushButton#btn_start {
    background-color: #1a5c34;
    border-color: #27ae60;
    color: #ffffff;
    font-size: 11px;
    font-weight: bold;
    min-height: 40px;
}
QPushButton#btn_start:hover { background-color: #27ae60; border-color: #2ecc71; }
QPushButton#btn_start:disabled { background-color: #162a1e; color: #406050; }

QPushButton#btn_stop {
    background-color: #6b3010;
    border-color: #e67e22;
    color: #ffffff;
    font-size: 11px;
    font-weight: bold;
    min-height: 40px;
}
QPushButton#btn_stop:hover { background-color: #e67e22; border-color: #f39c12; }

QPushButton#btn_emergency {
    background-color: #6b0f0f;
    border-color: #e74c3c;
    color: #ffffff;
    font-size: 11px;
    font-weight: bold;
    min-height: 40px;
}
QPushButton#btn_emergency:hover { background-color: #e74c3c; border-color: #ff6b6b; }

/* ── Labels ─────────────────────────────────────────── */
QLabel {
    color: #d8dde8;
    background-color: transparent;
    font-family: 'Segoe UI', Arial, sans-serif;
}

QLabel#price_label {
    font-size: 40px;
    font-weight: bold;
    color: #f0c040;
    letter-spacing: 1px;
    background-color: transparent;
    padding: 4px 0;
    font-family: 'Segoe UI', Arial, sans-serif;
}

QLabel#section_title {
    font-size: 14px;
    font-weight: bold;
    color: #e94560;
    padding: 4px 0;
    background-color: transparent;
    font-family: 'Segoe UI', Arial, sans-serif;
}

QLabel#lbl_dim {
    color: #6070a0;
    font-size: 10px;
    font-family: 'Segoe UI', Arial, sans-serif;
}

/* ── Tables ─────────────────────────────────────────── */
QTableWidget, QTableView {
    background-color: #0d1b2a;
    color: #c8cdd8;
    border: 1px solid #2a3050;
    gridline-color: #1e2a3e;
    selection-background-color: #0f3460;
    alternate-background-color: #0a1525;
    border-radius: 6px;
    font-size: 11px;
}

QTableWidget::item, QTableView::item {
    padding: 7px 12px;
    border: none;
}

QTableWidget::item:selected, QTableView::item:selected {
    background-color: #0f3460;
    color: #ffffff;
}

QHeaderView {
    background-color: transparent;
}

QHeaderView::section {
    background-color: #0f3460;
    color: #a0b8d0;
    padding: 8px 12px;
    border: none;
    border-right: 1px solid #2a3050;
    border-bottom: 1px solid #2a3050;
    font-weight: bold;
    font-size: 11px;
    font-family: 'Segoe UI', Arial, sans-serif;
}

QHeaderView::section:last {
    border-right: none;
}

/* ── Input widgets ───────────────────────────────────── */
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {
    background-color: #0a1525;
    color: #d8dde8;
    border: 1px solid #2a3050;
    border-radius: 5px;
    padding: 6px 10px;
    min-height: 30px;
    font-size: 11px;
    font-family: 'Segoe UI', Arial, sans-serif;
    selection-background-color: #0f3460;
}

QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {
    border-color: #e94560;
    background-color: #0d1e30;
}

QLineEdit:read-only {
    background-color: #0a1020;
    color: #8090a8;
}

QSpinBox::up-button, QDoubleSpinBox::up-button,
QSpinBox::down-button, QDoubleSpinBox::down-button {
    background-color: #1a2a40;
    border: none;
    width: 18px;
}

QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover,
QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover {
    background-color: #0f3460;
}

QComboBox::drop-down {
    border: none;
    width: 24px;
    background-color: #1a2a40;
    border-radius: 0px 5px 5px 0px;
}

QComboBox QAbstractItemView {
    background-color: #0d1b2a;
    color: #d8dde8;
    border: 1px solid #2a3050;
    selection-background-color: #0f3460;
    selection-color: #ffffff;
    outline: none;
    padding: 4px;
}

/* ── Group boxes ─────────────────────────────────────── */
QGroupBox {
    border: 1px solid #2a3050;
    border-radius: 8px;
    margin-top: 18px;
    padding: 12px 12px 12px 12px;
    font-weight: bold;
    font-size: 11px;
    color: #8090a8;
    background-color: transparent;
    font-family: 'Segoe UI', Arial, sans-serif;
}

QGroupBox::title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 12px;
    top: -9px;
    padding: 2px 8px;
    color: #e94560;
    font-size: 14px;
    font-weight: bold;
    font-family: 'Segoe UI', Arial, sans-serif;
    background-color: #1a1a2e;
}

/* ── Scroll bars ─────────────────────────────────────── */
QScrollBar:vertical {
    background-color: #12182a;
    width: 10px;
    border: none;
    border-radius: 5px;
}
QScrollBar::handle:vertical {
    background-color: #1a3060;
    border-radius: 5px;
    min-height: 30px;
}
QScrollBar::handle:vertical:hover { background-color: #e94560; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }

QScrollBar:horizontal {
    background-color: #12182a;
    height: 10px;
    border: none;
    border-radius: 5px;
}
QScrollBar::handle:horizontal {
    background-color: #1a3060;
    border-radius: 5px;
    min-width: 30px;
}
QScrollBar::handle:horizontal:hover { background-color: #e94560; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }

QScrollArea {
    border: none;
    background-color: transparent;
}
QScrollArea > QWidget > QWidget {
    background-color: transparent;
}

/* ── Text edit (log console) ─────────────────────────── */
QTextEdit {
    background-color: #060b14;
    color: #b0bac8;
    border: 1px solid #1e2a3e;
    border-radius: 6px;
    font-family: 'Consolas', 'Courier New', monospace;
    font-size: 11px;
    line-height: 1.5;
    padding: 4px;
}

/* ── Progress bar ────────────────────────────────────── */
QProgressBar {
    background-color: #0a1525;
    border: 1px solid #2a3050;
    border-radius: 5px;
    text-align: center;
    color: #d8dde8;
    font-size: 11px;
    font-weight: bold;
    font-family: 'Segoe UI', Arial, sans-serif;
    min-height: 20px;
    max-height: 24px;
}
QProgressBar::chunk {
    background-color: qlineargradient(
        x1:0, y1:0, x2:1, y2:0,
        stop:0 #c0203a, stop:0.5 #e94560, stop:1 #ff6080
    );
    border-radius: 4px;
}

/* ── Checkboxes ──────────────────────────────────────── */
QCheckBox {
    spacing: 8px;
    color: #c0c8d8;
    font-size: 11px;
    font-family: 'Segoe UI', Arial, sans-serif;
}
QCheckBox::indicator {
    width: 18px;
    height: 18px;
    border: 2px solid #2a3050;
    border-radius: 4px;
    background-color: #0a1525;
}
QCheckBox::indicator:checked {
    background-color: #e94560;
    border-color: #e94560;
    image: none;
}
QCheckBox::indicator:hover {
    border-color: #e94560;
}

/* ── Splitter ────────────────────────────────────────── */
QSplitter::handle {
    background-color: #2a3050;
}
QSplitter::handle:horizontal { width: 4px; }
QSplitter::handle:vertical   { height: 4px; }

/* ── Status bar ──────────────────────────────────────── */
QStatusBar {
    background-color: #0c1428;
    color: #6a7898;
    border-top: 1px solid #2a3050;
    font-size: 11px;
    font-family: 'Segoe UI', Arial, sans-serif;
}

QStatusBar::item {
    border: none;
}

/* ── Form layout label alignment fix ────────────────── */
QFormLayout QLabel {
    color: #7888a0;
    font-size: 11px;
    font-family: 'Segoe UI', Arial, sans-serif;
    min-width: 160px;
    padding: 3px 0;
}

/* ── Tooltip ─────────────────────────────────────────── */
QToolTip {
    background-color: #0f1e30;
    color: #d8dde8;
    border: 1px solid #2a3050;
    padding: 6px 10px;
    font-size: 11px;
    font-family: 'Segoe UI', Arial, sans-serif;
    border-radius: 5px;
}

/* ── Message box ─────────────────────────────────────── */
QMessageBox {
    background-color: #1a1a2e;
}
QMessageBox QLabel {
    color: #d8dde8;
    font-size: 13px;
    font-family: 'Segoe UI', Arial, sans-serif;
}
"""
