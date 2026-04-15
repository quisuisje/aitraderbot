from __future__ import annotations

import logging

from bot.bot import TraderBot
from bot.config import load_config
from bot.logging_setup import configure_logging



def main() -> None:
    configure_logging()
    logger = logging.getLogger(__name__)

    config = load_config()
    bot = TraderBot(config)

    logger.info("Starting bot in dry_run=%s mode.", config.dry_run)
    try:
        bot.run()
    except KeyboardInterrupt:
        logger.info("Shutdown requested by user (KeyboardInterrupt). Exiting cleanly.")


if __name__ == "__main__":
    main()
