# core/updater.py
import os
import re
import json
import requests
import subprocess
import shutil
import zipfile
from pathlib import Path
from datetime import datetime

# 🔑 Опционально: добавьте ваш токен для увеличения лимита (не обязательно)
# Получить: https://github.com/settings/tokens (без прав, только public_repo)
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN", "")  # Читает из переменных среды
HEADERS = {"Authorization": f"token {GITHUB_TOKEN}"} if GITHUB_TOKEN else {}


class YtDlpUpdater:
    # ✅ Прямая ссылка для скачивания (без лимитов)
    DIRECT_URL = "https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp.exe"
    # ✅ API только для получения версии (через редирект)
    API_URL = "https://api.github.com/repos/yt-dlp/yt-dlp/releases/latest"

    def __init__(self, target_path: Path, config):
        self.target = target_path
        self.config = config

    def _get_version_from_redirect(self) -> str | None:
        """Получает версию через заголовок редиректа (быстро, без парсинга JSON)"""
        try:
            # HEAD-запрос: получаем только заголовки, не скачиваем файл
            resp = requests.head(self.DIRECT_URL, allow_redirects=True, timeout=10, headers=HEADERS)
            # URL после редиректа содержит тег версии: .../download/v2026.04.15/yt-dlp.exe
            match = re.search(r'/v([\d.]+)/', resp.url)
            if match:
                return match.group(1)
        except Exception:
            pass
        return None

    def _safe_get_version(self) -> str | None:
        """Безопасно получает версию установленного yt-dlp"""
        if not self.target.exists():
            return None
        try:
            result = subprocess.run(
                [str(self.target), "--version"],
                capture_output=True, text=True, timeout=5,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
            )
            if result.returncode == 0 and result.stdout.strip():
                return result.stdout.strip()
        except Exception:
            pass
        return None

    def is_update_needed(self) -> bool:
        """Проверяет, нужно ли обновление (с фоллбэком на кэш)"""
        if not self.target.exists():
            return True

        # Если недавно проверяли — используем кэш
        if not self.config.should_check_yt_dlp(24):
            return False  # Не проверяем чаще раза в сутки

        current = self._safe_get_version()
        latest = self._get_version_from_redirect()

        # Сохраняем результат в кэш (даже если ошибка)
        if latest:
            self.config.mark_yt_dlp_checked(latest)

        # Если не удалось получить версию — доверяем кэшу или возрасту файла
        if not latest:
            return (os.path.getmtime(self.target) / 86400) > 30  # 30 дней

        return current != latest

    def download_latest(self) -> bool:
        """Скачивает новую версию через прямую ссылку (без лимитов)"""
        try:
            tmp_path = self.target.with_suffix(".tmp.download")
            # Прямая ссылка → никаких 403
            with requests.get(self.DIRECT_URL, stream=True, timeout=60, headers=HEADERS) as r:
                r.raise_for_status()
                with open(tmp_path, "wb") as f:
                    for chunk in r.iter_content(8192):
                        f.write(chunk)

            # Атомарная замена
            if self.target.exists():
                backup = self.target.with_suffix(".bak")
                self.target.rename(backup)
            tmp_path.rename(self.target)

            # Проверяем работоспособность
            if self._safe_get_version():
                if self.target.with_suffix(".bak").exists():
                    self.target.with_suffix(".bak").unlink()
                return True
            else:
                # Откат при битом файле
                if self.target.with_suffix(".bak").exists():
                    self.target.unlink()
                    self.target.with_suffix(".bak").rename(self.target)
                return False
        except Exception:
            return False


class FfmpegManager:
    # ✅ Прямая ссылка на static-сборку
    DIRECT_URL = "https://github.com/BtbN/FFmpeg-Builds/releases/latest/download/ffmpeg-master-latest-win64-gpl.zip"
    API_URL = "https://api.github.com/repos/BtbN/FFmpeg-Builds/releases/latest"

    def __init__(self, target_dir: Path, config):
        self.dir = target_dir
        self.ffmpeg = target_dir / "ffmpeg.exe"
        self.ffprobe = target_dir / "ffprobe.exe"
        self.config = config

    def ensure_ready(self, log_func) -> Path | None:
        """Проверяет/скачивает FFmpeg (без API-лимитов)"""
        # Быстрая проверка наличия
        if self.ffmpeg.exists() and self.ffprobe.exists():
            try:
                result = subprocess.run(
                    [str(self.ffmpeg), "-version"],
                    capture_output=True, text=True, timeout=3,
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
                )
                if result.returncode == 0:
                    if not self.config.get("ffmpeg_installed"):
                        self.config.mark_ffmpeg_ready()
                    return self.dir
            except Exception:
                pass  # Файлы есть, но не работают — переустановим

        log_func("🔍 FFmpeg не найден или устарел. Загрузка...")
        try:
            zip_path = self.dir / "ffmpeg_tmp.zip"
            # ✅ Прямая ссылка → никаких 403
            with requests.get(self.DIRECT_URL, stream=True, timeout=180, headers=HEADERS) as r:
                r.raise_for_status()
                with open(zip_path, "wb") as f:
                    for chunk in r.iter_content(8192):
                        f.write(chunk)

            log_func("📦 Распаковка...")
            with zipfile.ZipFile(zip_path) as z:
                for name in z.namelist():
                    if name.endswith("bin/ffmpeg.exe"):
                        z.extract(name, self.dir)
                        shutil.move(str(self.dir / name), str(self.ffmpeg))
                    elif name.endswith("bin/ffprobe.exe"):
                        z.extract(name, self.dir)
                        shutil.move(str(self.dir / name), str(self.ffprobe))

            zip_path.unlink(missing_ok=True)
            for item in self.dir.iterdir():
                if item.is_dir() and "ffmpeg" in item.name.lower():
                    shutil.rmtree(item, ignore_errors=True)

            # Финальная проверка
            result = subprocess.run(
                [str(self.ffmpeg), "-version"],
                capture_output=True, text=True, timeout=3,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
            )
            if result.returncode == 0:
                self.config.mark_ffmpeg_ready()
                log_func("✅ FFmpeg установлен!")
                return self.dir
            else:
                raise RuntimeError("FFmpeg не запустился")

        except Exception as e:
            log_func(f"⚠️ Ошибка FFmpeg: {e}")
            log_func("💡 Скачайте вручную и поместите в resources/")
            return None