"""Per-Worker adaptation of the Zilliqa bot's three-file logging."""

import logging
from logging.handlers import RotatingFileHandler, TimedRotatingFileHandler
from pathlib import Path
import re


def worker_logging(worker, directory="logs", level="INFO", *, chain_id=295):
    if not re.fullmatch(r"[A-Za-z0-9_-]+", worker) or level not in {"INFO", "DEBUG"}:
        raise ValueError("invalid Worker logging configuration")
    folder = Path(directory).resolve() / worker
    folder.mkdir(parents=True, exist_ok=True)
    logger = logging.Logger(f"arbitrage.{worker}", level)
    trades = logging.Logger(f"arbitrage.{worker}.trades", logging.INFO)
    context = {"block": "N/A", "chain_id": "N/A"}
    plain = "%(levelname)s: [%(worker)s] %(message)s (Block: %(block)s, ChainID: %(chain_id)s)"
    dated = "[%(asctime)s] " + plain
    general = TimedRotatingFileHandler(
        folder / "arbitrage_bot.log", when="midnight", backupCount=7, utc=True, encoding="utf-8"
    )
    errors = RotatingFileHandler(folder / "errors.log", maxBytes=50 * 1024**2,
                                 backupCount=0, encoding="utf-8")
    errors.setLevel(logging.ERROR)
    console = logging.StreamHandler()
    console.setLevel(logging.INFO)
    for handler, format_string in ((general, plain), (errors, dated), (console, dated)):
        handler.setFormatter(logging.Formatter(format_string, defaults=context))
        logger.addHandler(handler)
    trade = RotatingFileHandler(folder / "trades.log", maxBytes=50 * 1024**2,
                                backupCount=0, encoding="utf-8")
    trade.setFormatter(logging.Formatter("[%(asctime)s] [%(worker)s] %(message)s"))
    trades.addHandler(trade)
    return (logging.LoggerAdapter(logger, {"worker": worker, "chain_id": chain_id}),
            logging.LoggerAdapter(trades, {"worker": worker}))
