"""
GoldBotPython – XAUUSD Scalping Bot
Entry point.

Usage:
    python main.py

Build .exe:
    build.bat
"""
import sys
import os
import json

# Ensure the project root is on sys.path when running from any directory
ROOT = os.path.dirname(os.path.abspath(__file__))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

# Create required directories
for _dir in ("logs", "data"):
    os.makedirs(os.path.join(ROOT, _dir), exist_ok=True)

from PyQt5.QtWidgets import QApplication
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QFont

from src.ui.main_window import MainWindow
from src.logger import setup_logger, configure_logging

CONFIG_PATH = os.path.join(ROOT, "config.json")


def _load_config() -> dict:
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


# Apply logging config (level/file/max_size_mb) BEFORE any setup_logger() call
# so every module picks up the configured level and rotating file handler.
configure_logging(_load_config())
log = setup_logger("Main")


def _start_web_server(config: dict, db):
    """Start the FastAPI web server in a daemon thread if enabled."""
    try:
        from src.web_server import start_web_server
        start_web_server(config, db)
    except Exception as exc:
        log.warning(f"Web server başlatılamadı: {exc}")


def main():
    # High-DPI support
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)

    app = QApplication(sys.argv)
    app.setApplicationName("GoldBotPython")
    app.setApplicationVersion("1.0.0")
    app.setOrganizationName("GoldBot")

    # Set default font
    font = QFont("Segoe UI", 10)
    app.setFont(font)

    log.info("=" * 60)
    log.info("GoldBotPython XAUUSD Scalping Bot starting…")
    log.info("=" * 60)

    config = _load_config()
    # Re-apply in case the file changed since import time
    configure_logging(config)

    # Initialize database (shared between UI and web server)
    from src.database import Database
    db = Database(config=config)

    # Start web server in background daemon thread (if enabled in config)
    _start_web_server(config, db)

    window = MainWindow(db=db)
    window.show()

    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
