import logging
import logging.handlers
import os
from config import get_settings

settings = get_settings()

LOG_DIR = os.path.join(os.path.dirname(__file__), "logs")
os.makedirs(LOG_DIR, exist_ok=True)

LOG_LEVEL = getattr(logging, settings.log_level.upper(), logging.INFO)


def _make_rotating_handler(filename: str) -> logging.handlers.RotatingFileHandler:
    h = logging.handlers.RotatingFileHandler(
        os.path.join(LOG_DIR, filename),
        maxBytes=10 * 1024 * 1024,  # 10 MB
        backupCount=5,
        encoding="utf-8",
    )
    h.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s — %(message)s"))
    return h


def setup_logging():
    """Configure all app loggers."""
    root = logging.getLogger()
    root.setLevel(LOG_LEVEL)

    # Console handler
    console = logging.StreamHandler()
    console.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s — %(message)s"))
    root.addHandler(console)

    # access.log — HTTP requests (added via middleware in main.py)
    access_logger = logging.getLogger("access")
    access_logger.addHandler(_make_rotating_handler("access.log"))
    access_logger.propagate = False

    # error.log
    error_logger = logging.getLogger("error")
    error_logger.addHandler(_make_rotating_handler("error.log"))
    error_logger.setLevel(logging.ERROR)

    # crawler.log
    crawler_logger = logging.getLogger("MonitoringCrawler")
    crawler_logger.addHandler(_make_rotating_handler("crawler.log"))

    # ai_filter.log
    ai_logger = logging.getLogger("AIFilter")
    ai_logger.addHandler(_make_rotating_handler("ai_filter.log"))

    logging.getLogger("uvicorn.access").propagate = False
