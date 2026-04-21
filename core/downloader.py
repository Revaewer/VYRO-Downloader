# core/downloader.py
import subprocess
import re
import os
import time
from pathlib import Path
from PyQt6.QtCore import QThread, pyqtSignal

# ✅ Улучшенная регулярка: поддерживает фрагменты и ffmpeg
PROGRESS_RE = re.compile(
    r'(?:\[download\]|\[ffmpeg\])\s+'
    r'(?:([\d.]+[KMGT]?i?B)\s*/\s*)?'
    r'(\d+\.?\d*)%\s*of\s+(?:~\s*)?'
    r'([\d.]+[KMGT]?i?B)'
    r'(?:\s+at\s+([\d.]+[KMGT]?i?B/s))?'
    r'(?:\s+ETA\s+(\d+:\d+))?'
)


def _parse_size(size_str: str) -> float:
    if not size_str: return 0
    try:
        units = {'B': 1, 'KiB': 1024, 'MiB': 1024 ** 2, 'GiB': 1024 ** 3, 'TiB': 1024 ** 4}
        m = re.match(r'([\d.]+)\s*([KMGT]?i?B)', str(size_str).strip())
        if m: return float(m.group(1)) * units.get(m.group(2), 1)
    except:
        pass
    return 0


def _format_bytes(b: float) -> str:
    for u in ['B', 'KiB', 'MiB', 'GiB', 'TiB']:
        if b < 1024: return f"{b:.2f}{u}"
        b /= 1024
    return f"{b:.2f}PiB"


class DownloaderWorker(QThread):
    progress_updated = pyqtSignal(str, float, str, str, str, str)
    finished = pyqtSignal(str, bool, str)  # url, ok, msg
    log_updated = pyqtSignal(str)

    def __init__(self, url: str, output_dir: str, yt_dlp_path: str,
                 quality_label: str, manual_audio_id: str | None,
                 ffmpeg_dir: str | None):
        super().__init__()
        self.url = url
        self.output_dir = output_dir
        self.yt_dlp_path = yt_dlp_path
        self.quality_label = quality_label
        self.manual_audio_id = manual_audio_id
        self.ffmpeg_dir = ffmpeg_dir
        self._proc = None
        self._aborted = False
        self._last_update = 0.0
        self._last_pct = -1.0

    def _build_fmt(self) -> str:
        if self.manual_audio_id:
            h = ""
            if "4K" in self.quality_label:
                h = "[height<=2160]"
            elif "1080" in self.quality_label:
                h = "[height<=1080]"
            elif "720" in self.quality_label:
                h = "[height<=720]"
            elif "480" in self.quality_label:
                h = "[height<=480]"
            return f"bv*{h}+{self.manual_audio_id}/best{h}"
        if "Audio Only" in self.quality_label: return "ba/best"
        h = ""
        if "4K" in self.quality_label:
            h = "[height<=2160]"
        elif "1080" in self.quality_label:
            h = "[height<=1080]"
        elif "720" in self.quality_label:
            h = "[height<=720]"
        elif "480" in self.quality_label:
            h = "[height<=480]"
        return f"bv*{h}+ba/best{h}"

    def _get_expected_filename(self) -> str | None:
        """Получает ожидаемое имя файла без скачивания (для пре-чека)"""
        try:
            tpl = os.path.join(self.output_dir, "%(title).150s.%(ext)s")
            cmd = [
                self.yt_dlp_path, "--print", "filename", "--no-download",
                "--no-playlist", "-o", tpl, self.url
            ]
            flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
            self._proc = subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, bufsize=1, encoding="utf-8", errors="ignore",
                creationflags=flags
            )
        except:
            pass
        return None

    # noinspection PyMethodMayBeStatic
    def _file_already_exists(self, expected_path: str) -> bool:
        """Проверяет, существует ли файл и имеет ли он разумный размер"""
        if not expected_path or not os.path.exists(expected_path):
            return False
        # Игнорируем .part, .tmp, .frag файлы
        if any(expected_path.endswith(ext) for ext in ['.part', '.tmp', '.download']):
            return False
        size = os.path.getsize(expected_path)
        return size > 1_000_000  # >1 МБ считаем «достаточно скачанным»

    def run(self):
        """Popen + readline: реальный прогресс в реальном времени"""
        print(f"🔍 [DOWNLOADER] START: {self.url[:50]}")
        result_ok = False
        result_msg = "❌ Ошибка загрузки"

        try:
            fmt = self._build_fmt()
            tpl = os.path.join(self.output_dir, "%(title).150s.%(ext)s")

            # ✅ ПРЕ-ЧЕК: если файл уже есть — пропускаем загрузку
            expected_file = self._get_expected_filename()
            if expected_file and self._file_already_exists(expected_file):
                self.log_updated.emit(f"✅ Файл уже существует: {os.path.basename(expected_file)}")
                result_ok, result_msg = True, "📁 Файл уже скачан"
                try:
                    self.finished.emit(self.url, result_ok, result_msg)
                except:
                    pass
                return

            cmd = [
                self.yt_dlp_path, "--newline", "--no-playlist",
                "--windows-filenames", "--no-part",
                "--merge-output-format", "mp4",
                "--extractor-args", "vk:prefer_hls=true",
                "--socket-timeout", "15", "--retries", "2",
                "--fragment-retries", "2",
                "-o", tpl, "-f", fmt, self.url
            ]
            if self.ffmpeg_dir and os.path.exists(os.path.join(self.ffmpeg_dir, "ffmpeg.exe")):
                cmd.extend(["--ffmpeg-location", self.ffmpeg_dir])

            self.log_updated.emit(f"🔄 Запуск: -f \"{fmt[:40]}...\"")
            flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0

            # 🔥 Popen для реального времени
            self._proc = subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, bufsize=1, encoding="utf-8", errors="ignore",
                creationflags=flags
            )

            # 🔄 Чтение в реальном времени с таймаутом неактивности
            import time
            last_activity = time.time()
            TIMEOUT = 90
            output_buffer = []

            while self._proc.poll() is None and not self._aborted:
                try:
                    line = self._proc.stdout.readline()
                except:
                    break
                if not line:
                    if time.time() - last_activity > TIMEOUT:
                        self._proc.kill()
                        result_msg = "⏱️ Таймаут: нет прогресса 90 сек"
                        break
                    time.sleep(0.05)
                    continue

                line = line.strip()
                if line:
                    last_activity = time.time()
                    output_buffer.append(line.lower())

                    try:
                        self.log_updated.emit(line[:250])
                    except:
                        pass

                    # 🔍 Парсинг прогресса
                    m = PROGRESS_RE.search(line)
                    if m:
                        pct = float(m.group(2))
                        now = time.time()
                        if now - self._last_update > 0.5 and abs(pct - self._last_pct) > 1:
                            try:
                                self.progress_updated.emit(
                                    self.url, pct, m.group(1) or "", m.group(3) or "",
                                                   m.group(4) or "??", m.group(5) or "??"
                                )
                                self._last_update = now
                                self._last_pct = pct
                            except:
                                pass

            # Ждём завершения
            if self._proc:
                try:
                    return_code = self._proc.wait(timeout=10)
                except:
                    return_code = -1
            else:
                return_code = -1

            output_text = "\n".join(output_buffer)

            # 🔍 Детекция ошибок
            if self._aborted:
                result_msg = "🛑 Отменено"
            elif "has already been downloaded" in output_text or "file already exists" in output_text:
                result_ok, result_msg = True, "📁 Файл уже скачан"
            elif "resuming download" in output_text and "did not get any data blocks" in output_text:
                result_msg = "⚠️ Не удалось возобновить (удалите файл и попробуйте снова)"
            elif "did not get any data blocks" in output_text:
                result_msg = "📡 Ошибка сети или сервера"
            elif "no video formats found" in output_text or "private" in output_text:
                result_msg = "🔒 Видео недоступно"
            elif "blocked" in output_text or "only available in" in output_text or "403" in output_text:
                result_msg = "🌍 Заблокировано в регионе"
            elif "404" in output_text or "not found" in output_text:
                result_msg = "❌ Видео удалено"
            elif return_code == 0:
                result_ok, result_msg = True, "✅ Готово"
            else:
                result_msg = f"❌ Ошибка (код {return_code})"

        except subprocess.TimeoutExpired:
            result_msg = "⏱️ Таймаут загрузки (90 сек)"
        except FileNotFoundError:
            result_msg = "💥 yt-dlp.exe не найден"
        except Exception as e:
            result_msg = f"💥 {str(e)[:50]}"

        print(f"✅ [DOWNLOADER] FINISH: ok={result_ok}, msg={result_msg}")
        try:
            self.finished.emit(self.url, result_ok, result_msg)
        except:
            pass

    def abort(self):
        self._aborted = True
        if self._proc and self._proc.poll() is None:
            try:
                self._proc.kill()
            except:
                pass
