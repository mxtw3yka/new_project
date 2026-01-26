import logger
import sys
import os
from logging.handlers import RotatingFileHandler, TimedRotatingFileHandler
from datetime import datetime
from pathlib import Path
import logging


LOG_DIR = Path('logs')
LOG_DIR.mkdir(exist_ok=True)

class CustomFormatter(logging.Formatter):
    grey = "\x1b[38;20m"
    blue = "\x1b[34;20m"
    yellow = "\x1b[33;20m"
    red = "\x1b[31;20m"
    bold_red = "\x1b[31;1m"
    reset = "\x1b[0m"

    format_str = '%(asctime)s - %(name)s - %(levelname)s - %(message)s'

    FORMATS = {
        logging.DEBUG: grey + format_str + reset,
        logging.INFO: blue + format_str + reset,
        logging.WARNING: yellow + format_str + reset,
        logging.ERROR: red + format_str + reset,
        logging.CRITICAL: bold_red + format_str + reset
    }
    def format(self, record):
        log_fmt = self.FORMATS.get(record.levelno)
        formatter = logging.Formatter(log_fmt, datefmt="%Y-%m-%d %H:%M:%S")

def setup_logger(
        name: str = 'bot',
        log_level: str = 'INFO',
        console_output: bool = True,
        file_output: bool = True,
        max_file_size: int = 10,
        backup_count: int = 5,
        log_to_dir: bool = True
) -> logging.Logger:
    level = getattr(logging, log_level.upper(), logging.INFO)
    logger = logging.getLogger(name)
    logger.setLevel(level)

    logger.handlers.clear()

    file_formatter = logging.Formatter(fmt="%(asctime)s - %(name)s - %(levelname)s - %(filename)s:%(lineno)d - %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S")
    
    if file_output:
        if log_to_dir:
            current_date = datetime.now().strftime("%Y-%m-%d")
            log_file = LOG_DIR / f'{name}_{current_date}.log'
        else:
            log_file = f'{name}.log'

        file_handler = RotatingFileHandler(filename=log_file, maxBytes=max_file_size * 1024 * 1024, backupCount=backup_count, encoding='utf-8')
        file_handler.setLevel(level)
        file_handler.setFormatter(file_formatter)
        logger.addHandler(file_handler)

    if console_output:
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setLevel(level)
        console_handler.setFormatter(CustomFormatter())
        logger.addHandler(console_handler)

    return logger

def get_request_logger() -> logging.Logger:
    request_logger = logging.getLogger('requests')
    request_logger.setLevel(logging.INFO)

    request_logger.propagate = False
    request_file = LOG_DIR / 'requests.log'

    handler = RotatingFileHandler(filename=request_file, maxBytes=5 * 1024 * 1024, backupCount=3, encoding='utf-8')
    formatter = logging.Formatter( fmt="%(asctime)s - %(levelname)s - %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S")
    handler.setFormatter(formatter)
    request_logger.addHandler(handler)

    return request_logger

def get_error_logger() -> logging.Logger:
    error_logger = logging.getLogger('errors')
    error_logger.setLevel(logging.ERROR)
    error_logger.propagate = False

    error_file = LOG_DIR / "errors.log"
    handler = RotatingFileHandler(
        filename=error_file,
        maxBytes=5 * 1024 * 1024,  # 5 MB
        backupCount=3,
        encoding='utf-8'
    )
    
    formatter = logging.Formatter(
        fmt="%(asctime)s - %(levelname)s - %(filename)s:%(lineno)d - %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    )
    handler.setFormatter(formatter)
    error_logger.addHandler(handler)
    
    return error_logger

main_logger = setup_logger()
request_logger = get_request_logger()
error_logger = get_error_logger()

def log_exception(exc_type, exc_value, exc_traceback):
    """Глобальный обработчик необработанных исключений"""
    error_logger.critical(
        "Необработанное исключение",
        exc_info=(exc_type, exc_value, exc_traceback)
    )

# Устанавливаем глобальный обработчик исключений
sys.excepthook = log_exception

if __name__ == "__main__":
    # Тестирование логгера
    main_logger.debug("Это сообщение уровня DEBUG")
    main_logger.info("Это сообщение уровня INFO")
    main_logger.warning("Это сообщение уровня WARNING")
    main_logger.error("Это сообщение уровня ERROR")
    main_logger.critical("Это сообщение уровня CRITICAL")
    
    # Тестирование логгера запросов
    request_logger.info("Запрос к API: GET /users")
    request_logger.info("Ответ от API: 200 OK")
    
    print(f"\nЛоги сохранены в папке: {LOG_DIR.absolute()}")