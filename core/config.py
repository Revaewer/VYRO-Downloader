import json
import os
from pathlib import Path
from datetime import datetime, timedelta

DEFAULT_SETTINGS = {
    "last_quality": "🌟 Best (Auto)",
    "output_dir": None,  # None = использовать авто-определение
    "auto_download": True,
    "yt_dlp_version": None,
    "yt_dlp_last_check": None,
    "ffmpeg_installed": False
}


def get_safe_download_dir() -> Path:
    """
    Возвращает гарантированно существующую и доступную для записи папку.
    Приоритет: Папка "Загрузки" пользователя → временная папка → текущая директория.
    """
    # 1. Пробуем стандартную папку "Загрузки"
    try:
        downloads = Path.home() / "Downloads"
        if downloads.exists() and os.access(downloads, os.W_OK):
            return downloads / "VideoDownloader"
    except Exception:
        pass

    # 2. Пробуем временную папку (всегда есть)
    try:
        temp = Path(os.environ.get("TEMP", os.environ.get("TMP", "")))
        if temp.exists() and os.access(temp, os.W_OK):
            return temp / "VideoDownloader"
    except Exception:
        pass

    # 3. Фоллбэк: папка рядом с приложением
    return Path.cwd() / "downloads"


class Config:
    def __init__(self, config_path: Path):
        self.path = config_path
        self._data = DEFAULT_SETTINGS.copy()
        self._load()

    def _load(self):
        if self.path.exists():
            try:
                with open(self.path, "r", encoding="utf-8") as f:
                    self._data.update(json.load(f))
            except Exception:
                pass  # Игнорируем битый конфиг

            # 🔑 Валидация output_dir при загрузке
            saved_dir = self._data.get("output_dir")
            if saved_dir:
                saved_path = Path(saved_dir)
                # Если папки нет или в неё нельзя писать — сбрасываем на None (будет использован safe-дефолт)
                if not saved_path.exists() or not os.access(saved_path, os.W_OK):
                    self._data["output_dir"] = None
                    # Опционально: можно залогировать это событие, если есть логгер

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with open(self.path, "w", encoding="utf-8") as f:
                json.dump(self._data, f, indent=2, ensure_ascii=False)
        except Exception:
            pass

    def get(self, key, default=None):
        return self._data.get(key, default)

    def set(self, key, value):
        self._data[key] = value
        self.save()

    def get_output_dir(self) -> Path:
        """
        Возвращает валидную папку для загрузок.
        Если сохранённая папка недоступна — создаёт и возвращает безопасную.
        """
        saved = self.get("output_dir")
        if saved:
            target = Path(saved)
            if target.exists() and os.access(target, os.W_OK):
                target.mkdir(parents=True, exist_ok=True)
                return target
        # Фоллбэк на безопасную папку
        safe = get_safe_download_dir()
        safe.mkdir(parents=True, exist_ok=True)
        return safe

    def should_check_yt_dlp(self, hours: int = 24) -> bool:
        last = self.get("yt_dlp_last_check")
        if not last: return True
        try:
            return datetime.now() - datetime.fromisoformat(last) > timedelta(hours=hours)
        except Exception:
            return True

    def mark_yt_dlp_checked(self, version: str):
        self.set("yt_dlp_version", version)
        self.set("yt_dlp_last_check", datetime.now().isoformat())

    def mark_ffmpeg_ready(self):
        self.set("ffmpeg_installed", True)
