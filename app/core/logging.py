"""
Minimal structured logging setup.

Deliberately simple for a hackathon MVP: consistent format, one place to
configure it, no external logging infrastructure. Every log line carries a
timestamp, level, and logger name so loop events (SCAN, SURFACE, CHALLENGE,
etc.) can be traced during a demo run or in a post-mortem.
"""
import logging
import sys

from app.core.config import settings

_LOG_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"


def setup_logging() -> None:
    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO),
        format=_LOG_FORMAT,
        stream=sys.stdout,
    )
    # Quiet down noisy third-party loggers by default.
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
