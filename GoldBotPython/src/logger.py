import logging
import os

# Module-level UI log handler singleton
_ui_handler: "Optional[_UILogHandler]" = None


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
    logger.setLevel(logging.DEBUG)
    if log_dir is None:
        log_dir = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            'logs'
        )
    os.makedirs(log_dir, exist_ok=True)
    fh = logging.FileHandler(os.path.join(log_dir, 'goldbot.log'), encoding='utf-8', mode='a')
    fh.setLevel(logging.DEBUG)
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
