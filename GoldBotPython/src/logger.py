import logging
import os
from logging.handlers import RotatingFileHandler
from typing import Any, Dict, Optional

# Module-level UI log handler singleton
_ui_handler: "Optional[_UILogHandler]" = None

# Single shared file handler reused by every logger created via setup_logger().
# Multiple RotatingFileHandler instances on the same path each hold the file
# open, which on Windows breaks log rotation with WinError 32 (sharing
# violation) when one of them tries to os.rename() the live file.
_file_handler: "Optional[_SafeRotatingFileHandler]" = None
_file_handler_path: Optional[str] = None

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


class _SafeRotatingFileHandler(RotatingFileHandler):
    """RotatingFileHandler that tolerates transient Windows file locks.

    On Windows, antivirus / indexer / file-explorer preview can briefly hold
    the log file open and cause os.rename() to fail with PermissionError
    (WinError 32). When that happens, skip the rollover this round and keep
    appending to the current file — the next emit will retry rotation.
    """

    def doRollover(self):  # type: ignore[override]
        try:
            super().doRollover()
        except PermissionError:
            # Reopen the stream so logging can continue even if we couldn't rotate.
            try:
                if self.stream:
                    self.stream.close()
            except Exception:
                pass
            self.stream = self._open()


def _build_file_handler() -> "_SafeRotatingFileHandler":
    """(Re)create the shared file handler from current _LOG_CONFIG."""
    global _file_handler, _file_handler_path

    resolved_path = _resolve_log_path(str(_LOG_CONFIG["file"]))
    os.makedirs(os.path.dirname(resolved_path), exist_ok=True)

    max_bytes = int(float(_LOG_CONFIG["max_size_mb"]) * 1024 * 1024)
    backup_count = int(_LOG_CONFIG["backup_count"])
    level = _coerce_level(_LOG_CONFIG["level"])

    handler = _SafeRotatingFileHandler(
        resolved_path,
        encoding='utf-8',
        mode='a',
        maxBytes=max_bytes,
        backupCount=backup_count,
    )
    handler.setLevel(level)
    handler.setFormatter(logging.Formatter(
        '%(asctime)s | %(levelname)s | %(name)s | %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    ))

    _file_handler = handler
    _file_handler_path = resolved_path
    return handler


def _get_file_handler() -> "_SafeRotatingFileHandler":
    """Return the shared file handler, creating it on first use."""
    if _file_handler is None:
        return _build_file_handler()
    return _file_handler


def configure_logging(config: Optional[Dict[str, Any]]) -> None:
    """Apply `logging` section from config.json to all existing/future loggers.

    Safe to call multiple times — updates level/size/backup on the shared
    handler, and rebuilds it if the destination path changed.
    """
    global _file_handler, _file_handler_path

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

    if _file_handler is not None and _file_handler_path != resolved_path:
        # Path changed — close the old handler and swap in a new one on every
        # logger that referenced it.
        old = _file_handler
        new = _build_file_handler()
        for logger_name in list(logging.root.manager.loggerDict.keys()):
            logger = logging.getLogger(logger_name)
            if old in logger.handlers:
                logger.removeHandler(old)
                logger.addHandler(new)
        try:
            old.close()
        except Exception:
            pass
    elif _file_handler is not None:
        _file_handler.setLevel(level)
        _file_handler.maxBytes = int(max_size_mb * 1024 * 1024)
        _file_handler.backupCount = backup_count

    # Update level on all already-created loggers
    for logger_name in list(logging.root.manager.loggerDict.keys()):
        logger = logging.getLogger(logger_name)
        logger.setLevel(level)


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

    # log_dir override is preserved for backwards compatibility but redirects
    # the shared destination so we still keep a single open file handle.
    if log_dir is not None:
        new_file = os.path.join(log_dir, "goldbot.log")
        if _resolve_log_path(str(_LOG_CONFIG["file"])) != new_file:
            _LOG_CONFIG["file"] = new_file
            configure_logging({"logging": dict(_LOG_CONFIG)})

    logger.addHandler(_get_file_handler())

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
