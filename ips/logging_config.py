import logging

from rich.logging import RichHandler


def get_logger(name: str) -> logging.Logger:
    """A logger that prints with rich, at the root logger's level, which
    main.py sets from the log_level setting."""
    logger = logging.getLogger(name)
    logger.propagate = False
    if not logger.handlers:
        console_handler = RichHandler()
        console_handler.setFormatter(logging.Formatter('%(message)s'))
        logger.addHandler(console_handler)
    return logger
