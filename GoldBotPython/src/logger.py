import logging
import os
from logging.handlers import RotatingFileHandler
from typing import Any, Dict, Optional

# Module-level UI log handler singleton
_ui_handler: "Optional[_UILogHandler]" = None

# Config applied to all loggers created via setup_logger()
_LOG_CONFIG: Dict[str, Any] = {
    "level": "DEBUG",
    "file": "logs/goldbot.log",
    "max_size_mb": 50,
    "backup_count": 3,
}


def _resolve_log_path(file_cfg: str) -> str:
    """Resolve a config `logging.file` value to an absolute path.

    Relative paths are resolved against the project root
    (one level above this module's directory).
    """
    if os.path.isabs(file_cfg):
        return file_cfg
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(project_root, file_cfg)


def _coerce_level(level: Any) -> int:
    if isinstance(level, int):
        return level
    if isinstance(level, str):
        return getattr(logging, level.upper(), logging.INFO)
    return logging.INFO


def configure_logging(config: Optional[Dict[str, Any]]) -> None:
    """Apply `logging` section from config.json to all existing/future loggers.

    Safe to call multiple times — updates level on handlers that already exist.
    """
    if not isinstance(config, dict):
        return
    log_cfg = config.get("logging") or {}
    if not isinstance(log_cfg, dict):
        return

    level = _coerce_level(log_cfg.get("level", _LOG_CONFIG["level"]))
    file_cfg = str(log_cfg.get("file", _LOG_CONFIG["file"]))
    max_size_mb = float(log_cfg.get("max_size_mb", _LOG_CONFIG["max_size_mb"]))
    backup_count = int(log_cfg.get("backup_count", _LOG_CONFIG["backup_count"]))

    _LOG_CONFIG["level"] = level
    _LOG_CONFIG["file"] = file_cfg
    _LOG_CONFIG["max_size_mb"] = max_size_mb
    _LOG_CONFIG["backup_count"] = backup_count

    resolved_path = _resolve_log_path(file_cfg)
    os.makedirs(os.path.dirname(resolved_path), exist_ok=True)

    # Update level on all already-created loggers + their file handlers
    for logger_name in list(logging.root.manager.loggerDict.keys()):
        logger = logging.getLogger(logger_name)
        logger.setLevel(level)
        for handler in list(logger.handlers):
            if isinstance(handler, RotatingFileHandler):
                handler.setLevel(level)


class _UILogHandler(logging.Handler):
    """Forwards ERROR and WARNING log records to the UI via a registered callback.

    Attached to every logger EXCEPT 'TradeManager' (which already routes messages
    to the UI through its own _emit_log → log_message.emit path).
    """

    def __init__(self):
        super().__init__(logging.WARNING)
        self._callback = None
        self.setFormatter(logging.Formatter('%(name)s | %(message)s'))

    def set_callback(self, callback):
        """callback(level: str, message: str) — called on WARNING+ records."""
        self._callback = callback

    def emit(self, record):
        if self._callback is None:
            return
        try:
            level = record.levelname  # "ERROR", "WARNING", "CRITICAL"
            msg = self.format(record)
            self._callback(level, msg)
        except Exception:
            pass


def setup_logger(name='goldbot', log_dir=None):
    global _ui_handler
    logger = logging.getLogger(name)
    if logger.handlers:
        return logger

    level = _coerce_level(_LOG_CONFIG["level"])
    logger.setLevel(level)

    if log_dir is None:
        resolved_file = _resolve_log_path(str(_LOG_CONFIG["file"]))
        log_dir = os.path.dirname(resolved_file)
    else:
        resolved_file = os.path.join(log_dir, "goldbot.log")

    os.makedirs(log_dir, exist_ok=True)

    max_bytes = int(float(_LOG_CONFIG["max_size_mb"]) * 1024 * 1024)
    fh = RotatingFileHandler(
        resolved_file,
        encoding='utf-8',
        mode='a',
        maxBytes=max_bytes,
        backupCount=int(_LOG_CONFIG["backup_count"]),
    )
    fh.setLevel(level)
    fh.setFormatter(logging.Formatter(
        '%(asctime)s | %(levelname)s | %(name)s | %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    ))
    logger.addHandler(fh)

    # Add UI handler to all loggers EXCEPT TradeManager.
    # TradeManager already routes messages to the UI via _emit_log → log_message.emit,
    # so attaching the handler there would cause duplicate UI entries.
    if name != 'TradeManager':
        if _ui_handler is None:
            _ui_handler = _UILogHandler()
        logger.addHandler(_ui_handler)

    return logger


def set_ui_log_callback(callback):
    """Register callback(level: str, message: str) to receive ERROR/WARNING log records
    from all modules (e.g. Strategy) that use setup_logger() directly."""
    global _ui_handler
    if _ui_handler is None:
        _ui_handler = _UILogHandler()
    _ui_handler.set_callback(callback)
