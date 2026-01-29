import logging
from datetime import date
from pathlib import Path

from .config import LoggingConfig


def configure_logging(config: LoggingConfig) -> None:
    configured_path = Path(config.file)
    log_dir = configured_path if configured_path.suffix == "" else configured_path.parent
    log_path = log_dir / f"{date.today().isoformat()}.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)

    logging.basicConfig(
        filename=str(log_path),
        level=getattr(logging, config.level.upper(), logging.INFO),
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
