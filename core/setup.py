from pathlib import Path
from PyQt6.QtCore import QThread, pyqtSignal
from core.config import Config
from core.updater import YtDlpUpdater, FfmpegManager


class SetupWorker(QThread):
    log = pyqtSignal(str)
    ready = pyqtSignal(str)  # ✅ Изменено с object на str для безопасной передачи между потоками
    error = pyqtSignal(str)

    def __init__(self, app_path: Path):
        super().__init__()
        self.app_path = app_path
        self.resources = app_path / "resources"
        self.config_path = app_path / "config.json"
        self.config = Config(self.config_path)

    def run(self):
        try:
            self.resources.mkdir(exist_ok=True)
            self.log.emit("🔍 Проверка зависимостей...")

            yt_dlp_path = self.resources / "yt-dlp.exe"
            upd = YtDlpUpdater(yt_dlp_path, self.config)

            if upd.is_update_needed():
                self.log.emit("📥 Обновление yt-dlp...")
                if upd.download_latest():
                    version = upd._safe_get_version() or "unknown"
                    self.config.mark_yt_dlp_checked(version)
                    self.log.emit(f"✅ yt-dlp обновлён ({version})")
                else:
                    self.log.emit("⚠️ Не удалось обновить yt-dlp")
            else:
                version = self.config.get("yt_dlp_version", "кэш")
                self.log.emit(f"✅ yt-dlp актуален ({version})")

            fm = FfmpegManager(self.resources, self.config)
            ffmpeg_dir = fm.ensure_ready(self.log.emit)

            # ✅ Преобразуем Path в str перед отправкой в UI-поток
            self.ready.emit(str(ffmpeg_dir) if ffmpeg_dir else "")

        except Exception as e:
            self.error.emit(f"💥 Ошибка инициализации: {e}")
            self.ready.emit("")