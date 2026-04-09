"""Application style definitions."""

COLOR_BG = "#0a0e1a"
COLOR_PANEL = "#111827"
COLOR_CARD = "#1f2937"
COLOR_BORDER = "#374151"
COLOR_TEXT_PRIMARY = "#f9fafb"
COLOR_TEXT_SECONDARY = "#9ca3af"
COLOR_GREEN = "#10b981"
COLOR_RED = "#ef4444"
COLOR_YELLOW = "#f59e0b"
COLOR_ACCENT = "#3b82f6"

# Backward-compatible aliases used across dashboard/log widgets
COLOR_PROFIT = COLOR_GREEN
COLOR_LOSS = COLOR_RED
COLOR_NEUTRAL = COLOR_TEXT_SECONDARY
COLOR_BG_WIDGET = COLOR_PANEL

# Timeframe score colors
COLOR_TF_H1 = "#8b5cf6"
COLOR_TF_M15 = "#3b82f6"
COLOR_TF_M5 = "#06b6d4"
COLOR_TF_M1 = "#10b981"

DARK_STYLE = """
QMainWindow, QDialog {
    background-color: #0a0e1a;
}

QWidget {
    background-color: #0a0e1a;
    color: #f9fafb;
    font-family: 'Segoe UI', Arial, sans-serif;
    font-size: 11px;
}

QFrame, QGroupBox, QTabWidget::pane, QStatusBar {
    background-color: #111827;
    border: 1px solid #374151;
    border-radius: 10px;
}

QGroupBox {
    margin-top: 14px;
    padding: 14px 12px 12px 12px;
    font-weight: bold;
}

QGroupBox::title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 12px;
    padding: 0 8px;
    color: #3b82f6;
    font-weight: 700;
    background-color: #111827;
}

QLabel {
    background: transparent;
    color: #f9fafb;
}

QFormLayout QLabel {
    color: #9ca3af;
}

QTabBar::tab {
    background: #374151;
    color: #9ca3af;
    border: 1px solid #374151;
    border-bottom: none;
    padding: 10px 14px;
    min-width: 140px;
    border-top-left-radius: 10px;
    border-top-right-radius: 10px;
    font-weight: 600;
}

QTabBar::tab:selected {
    background: #3b82f6;
    color: #f9fafb;
    border-color: #3b82f6;
}

QTabBar::tab:hover:!selected {
    background: #4b5563;
    color: #f9fafb;
}

QPushButton {
    background-color: #1f2937;
    border: 1px solid #374151;
    border-radius: 12px;
    padding: 8px 16px;
    min-height: 34px;
    color: #f9fafb;
    font-weight: 600;
}

QPushButton:hover {
    background-color: #2563eb;
    border-color: #3b82f6;
}

QPushButton:pressed {
    background-color: #1d4ed8;
}

QPushButton:disabled {
    background-color: #111827;
    color: #6b7280;
    border-color: #374151;
}

QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QTextEdit {
    background-color: #111827;
    color: #f9fafb;
    border: 1px solid #374151;
    border-radius: 10px;
    padding: 6px 10px;
    selection-background-color: #3b82f6;
}

QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus, QTextEdit:focus {
    border: 1px solid #3b82f6;
    background-color: #1f2937;
}

QComboBox QAbstractItemView {
    background-color: #111827;
    color: #f9fafb;
    border: 1px solid #374151;
    selection-background-color: #3b82f6;
}

QCheckBox {
    spacing: 8px;
    color: #f9fafb;
}

QCheckBox::indicator {
    width: 17px;
    height: 17px;
    border: 2px solid #374151;
    border-radius: 5px;
    background-color: #111827;
}

QCheckBox::indicator:checked {
    background-color: #3b82f6;
    border-color: #3b82f6;
}

QRadioButton {
    color: #f9fafb;
    spacing: 8px;
}

QRadioButton::indicator {
    width: 16px;
    height: 16px;
}

QProgressBar {
    background: #111827;
    border: 1px solid #374151;
    border-radius: 8px;
    text-align: center;
    color: #f9fafb;
    min-height: 18px;
}

QProgressBar::chunk {
    border-radius: 7px;
    background: qlineargradient(
        x1:0, y1:0, x2:1, y2:0,
        stop:0 #10b981,
        stop:0.5 #3b82f6,
        stop:1 #f59e0b
    );
}

QTableWidget, QTableView {
    background-color: #111827;
    color: #f9fafb;
    border: 1px solid #374151;
    gridline-color: #374151;
    alternate-background-color: #1f2937;
    selection-background-color: #3b82f6;
}

QHeaderView::section {
    background-color: #1f2937;
    color: #9ca3af;
    border: 1px solid #374151;
    padding: 6px;
    font-weight: 700;
}

QScrollBar:vertical, QScrollBar:horizontal {
    background: #111827;
    border: none;
}

QScrollBar:vertical { width: 10px; }
QScrollBar:horizontal { height: 10px; }

QScrollBar::handle:vertical, QScrollBar::handle:horizontal {
    background: #374151;
    border-radius: 5px;
}

QScrollBar::handle:vertical:hover, QScrollBar::handle:horizontal:hover {
    background: #3b82f6;
}

QToolTip {
    background-color: #1f2937;
    color: #f9fafb;
    border: 1px solid #374151;
    padding: 6px 8px;
}

QLabel#profit { color: #10b981; }
QLabel#loss { color: #ef4444; }
QLabel#warning { color: #f59e0b; }
"""
