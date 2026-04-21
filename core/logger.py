# core/logger.py
import logging
import sys
from pathlib import Path


def setup_logger(name: str = "VideoDownloader",
                 log_file: Path | None = None,
                 level: int = logging.DEBUG) -> logging.Logger:
    """
    Настраивает логгер для приложения.
    - Вывод в консоль (PyCharm автоматически раскрашивает уровни)
    - Опционально: запись в файл
    """
    logger = logging.getLogger(name)
    logger.setLevel(level)

    # Если уже настроен — не перенастраиваем
    if logger.handlers:
        return logger

    # ✅ Формат сообщений
    fmt_str = '%(asctime)s | %(levelname)-8s | %(name)s:%(lineno)d | %(message)s'
    formatter = logging.Formatter(fmt_str, datefmt='%H:%M:%S')

    # 🖥️ Консольный обработчик
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(level)
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)

    # 📁 Файловый обработчик (раскомментируйте log_file ниже для включения)
    if log_file:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(log_file, encoding='utf-8', mode='a')
        file_handler.setLevel(level)
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)

    # Запрещаем всплытие логов в корневой логгер
    logger.propagate = False
    return logger


# 🎯 Глобальный логгер приложения
app_logger = setup_logger(
    name="VideoDownloader",
    # log_file=Path(__file__).parent.parent / "logs" / "app.log",  # 🔍 Раскомментируйте для записи в файл
    level=logging.DEBUG
)


# 🚀 Удобные хелперы
def log_debug(msg: str): app_logger.debug(msg)


def log_info(msg: str): app_logger.info(msg)


def log_warning(msg: str): app_logger.warning(msg)


def log_error(msg: str): app_logger.error(msg)


def log_critical(msg: str): app_logger.critical(msg)