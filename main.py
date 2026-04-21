import sys
from pathlib import Path
from PyQt6.QtWidgets import QApplication
from ui.main_window import MainWindow
from core.config import Config
from core.logger import app_logger, log_info, log_debug, log_error, log_critical  # ✅ Импортируем логгер


# 🎯 Глобальная обработка исключений (чтобы ничего не падало молча)
def handle_exception(exc_type, exc_value, exc_traceback):
    if issubclass(exc_type, KeyboardInterrupt):
        return  # Не логируем Ctrl+C
    log_critical(f"💥 Uncaught exception: {exc_type.__name__}: {exc_value}")
    # Опционально: отправка отчёта об ошибке

sys.excepthook = handle_exception


def get_app_path() -> Path:
    """Возвращает путь к папке приложения (работает и в .py, и в .exe)"""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent


def main():
    log_info("🚀 Запуск приложения...")  # ✅ Первый лог
    app_logger.debug(f"📁 App dir: {get_app_dir()}")

    # 1. Инициализируем конфиг (создаст config.json, если его нет)
    app_path = get_app_dir()
    Config(app_path / "config.json")

    # 2. Запускаем Qt
    app = QApplication(sys.argv)
    app.setStyle("Fusion")  # Кроссплатформенная тёмная/светлая тема

    # 3. Создаём и показываем окно
    win = MainWindow()
    win.show()

    # 4. Запускаем главный цикл (НЕ УДАЛЯТЬ И НЕ КОММЕНТИРОВАТЬ)
    sys.exit(app.exec())

    log_info("🪟 Создание главного окна...")
    win = MainWindow()
    win.show()

    log_info("✨ Запуск event loop...")
    exit_code = app.exec()

    log_info(f"🔚 Приложение завершено с кодом: {exit_code}")
    sys.exit(exit_code)

def get_app_dir() -> Path:
    """
    Возвращает корневую папку приложения.
    В .exe: папка с исполняемым файлом.
    В PyCharm: папка, где лежит main.py (VideoDownloader/).
    """
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    # ✅ В режиме разработки: просто папка с main.py (не .parent.parent!)
    return Path(__file__).resolve().parent


def get_resources_dir() -> Path:
    """Умный поиск папки с yt-dlp.exe и ffmpeg.exe"""
    base = get_app_dir()

    # 1. Рядом с .exe (портативный режим / после установки)
    if (base / "resources" / "yt-dlp.exe").exists():
        return base / "resources"

    # 2. Внутри _internal (PyInstaller --onedir)
    if (base / "_internal" / "resources" / "yt-dlp.exe").exists():
        return base / "_internal" / "resources"

    # 3. В _MEIPASS (временная распаковка PyInstaller)
    if getattr(sys, "_MEIPASS", None):
        meipass_res = Path(sys._MEIPASS) / "resources"
        if (meipass_res / "yt-dlp.exe").exists():
            return meipass_res

    # 4. В папке разработки (рядом с main.py)
    dev_res = base / "resources"
    if (dev_res / "yt-dlp.exe").exists():
        return dev_res

    # Фоллбэк
    return base / "resources"


if __name__ == "__main__":
    main()