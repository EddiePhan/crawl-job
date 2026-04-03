import logging
import os
from logging.handlers import RotatingFileHandler

from rich.logging import RichHandler


def setup_logger(verbose: bool = False, debug: bool = False) -> logging.Logger:
    """Configure the root logger with Rich console + rotating file handlers."""
    level = logging.DEBUG if debug else (logging.INFO if verbose else logging.WARNING)

    # Root logger for the project
    logger = logging.getLogger("crawljob")
    logger.setLevel(logging.DEBUG)  # capture everything, handlers filter

    # Console handler with Rich formatting
    console = RichHandler(
        level=level,
        rich_tracebacks=True,
        show_path=False,
        markup=True,
    )
    console.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(console)

    # File handler with rotation
    os.makedirs("logs", exist_ok=True)
    file_handler = RotatingFileHandler(
        "logs/crawl.log",
        maxBytes=10 * 1024 * 1024,  # 10 MB
        backupCount=5,
        encoding="utf-8",
    )
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(
        logging.Formatter("%(asctime)s | %(name)s | %(levelname)s | %(message)s")
    )
    logger.addHandler(file_handler)

    return logger


def get_logger(name: str) -> logging.Logger:
    """Get a child logger for a specific module."""
    return logging.getLogger(f"crawljob.{name}")
