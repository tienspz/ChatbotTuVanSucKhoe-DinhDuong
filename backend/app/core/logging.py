import logging


LOG_FORMAT = "%(asctime)s | %(levelname)s | %(name)s | %(message)s"


def configure_logging(log_level: str) -> None:
    """Configure application logging without exposing request data or secrets."""
    logging.basicConfig(
        level=getattr(logging, log_level),
        format=LOG_FORMAT,
    )
