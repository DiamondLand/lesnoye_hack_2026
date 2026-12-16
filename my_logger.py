import logging
import logging.handlers
import os

from src.core.config import (
    FILE_LOG_LEVEL,
    LOG_BACKUP_COUNT,
    LOG_DIR,
    LOG_LEVEL,
    LOG_MAX_BYTES,
    SQL_LOG_LEVEL,
)


os.makedirs(LOG_DIR, exist_ok=True)

formatter = logging.Formatter(
    "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)

logger = logging.getLogger("backend")
logger.setLevel(FILE_LOG_LEVEL)
logger.propagate = False

console_handler = logging.StreamHandler()
console_handler.setLevel(LOG_LEVEL)
console_handler.setFormatter(formatter)

file_handler = logging.handlers.RotatingFileHandler(
    os.path.join(LOG_DIR, "app.log"),
    maxBytes=LOG_MAX_BYTES,
    backupCount=LOG_BACKUP_COUNT,
    encoding="utf-8",
)
file_handler.setLevel(FILE_LOG_LEVEL)
file_handler.setFormatter(formatter)

logger.addHandler(console_handler)
logger.addHandler(file_handler)

tortoise_logger = logging.getLogger("tortoise")
tortoise_logger.setLevel(SQL_LOG_LEVEL)
tortoise_logger.propagate = False
tortoise_logger.addHandler(console_handler)
tortoise_logger.addHandler(file_handler)
logging.getLogger("tortoise.db_client").setLevel(SQL_LOG_LEVEL)

