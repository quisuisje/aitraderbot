import logging
from datetime import date
from pathlib import Path

from .config import LoggingConfig


def configure_logging(config: LoggingConfig) -> None:
    configured_path = Path(config.file)
    log_dir = configured_path if configured_path.suffix == "" else configured_path.parent
    log_path = log_dir / f"{date.today().isoformat()}.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)

    root = logging.getLogger()
    root.setLevel(getattr(logging, config.level.upper(), logging.INFO))
    # Remove any existing handlers (e.g. default StreamHandler) so logs
    # go only to the file and don't pollute the terminal dashboard.
    root.handlers.clear()
    handler = logging.FileHandler(str(log_path), encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s | %(levelname)s | %(name)s | %(message)s"))
    root.addHandler(handler)
