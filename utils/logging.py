"""Centralized logging configuration for CV Bot."""

import logging
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional


def setup_logging(
    level: str = "INFO",
    log_file: Optional[str] = None,
    log_dir: str = "logs",
) -> logging.Logger:
    """
    Set up centralized logging configuration.

    Args:
        level: Log level (DEBUG, INFO, WARNING, ERROR, CRITICAL)
        log_file: Optional log file name. If None, auto-generates based on date.
        log_dir: Directory to store log files.

    Returns:
        Root logger configured for the application.
    """
    # Create logs directory if it doesn't exist
    log_path = Path(log_dir)
    log_path.mkdir(exist_ok=True)

    # Generate log file name if not provided
    if log_file is None:
        log_file = f"cv_bot_{datetime.now().strftime('%Y%m%d')}.log"

    # Get root logger
    root_logger = logging.getLogger()
    root_logger.setLevel(getattr(logging, level.upper()))

    # Clear any existing handlers
    root_logger.handlers.clear()

    # Create formatters
    console_formatter = logging.Formatter(
        "%(asctime)s [%(name)s] %(levelname)s: %(message)s",
        datefmt="%H:%M:%S",
    )
    file_formatter = logging.Formatter(
        "%(asctime)s [%(name)s] %(levelname)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    # Console handler
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(logging.INFO)
    console_handler.setFormatter(console_formatter)
    root_logger.addHandler(console_handler)

    # File handler
    file_handler = logging.FileHandler(log_path / log_file, encoding="utf-8")
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(file_formatter)
    root_logger.addHandler(file_handler)

    return root_logger


def get_logger(name: str) -> logging.Logger:
    """
    Get a logger for a specific module.

    Args:
        name: Logger name (typically __name__).

    Returns:
        Logger instance.
    """
    return logging.getLogger(name)


# Convenience loggers for common components
def get_platform_logger(platform_name: str) -> logging.Logger:
    """Get a logger for a platform adapter."""
    return logging.getLogger(f"platforms.{platform_name}")


def get_browser_logger() -> logging.Logger:
    """Get a logger for browser operations."""
    return logging.getLogger("browser")


def get_bouncer_logger() -> logging.Logger:
    """Get a logger for bouncer operations."""
    return logging.getLogger("bouncer")


def get_tracker_logger() -> logging.Logger:
    """Get a logger for application tracking."""
    return logging.getLogger("tracker")
