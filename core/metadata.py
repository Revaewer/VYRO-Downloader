import json
import os
import subprocess
from pathlib import Path

from PyQt6.QtCore import QThread, pyqtSignal


class MetadataWorker(QThread):
    tracks_ready = pyqtSignal(list)  # Список словарей с дорожками
    error = pyqtSignal(str)

    def __init__(self, url: str, yt_dlp_path: str, ffmpeg_dir: Path | None = None):
        super().__init__()
        self.url = url
        self.yt_dlp_path = yt_dlp_path
        self.ffmpeg_dir = ffmpeg_dir

    def run(self):
        try:
            cmd = [self.yt_dlp_path, "-J", "--no-playlist", "--no-warnings",
                   "--extractor-args", "youtube:player-client=default",  # ✅ Используем default вместо android
                   self.url]
            if self.ffmpeg_dir and (self.ffmpeg_dir / "ffmpeg.exe").exists():
                cmd.extend(["--ffmpeg-location", str(self.ffmpeg_dir)])

            res = subprocess.run(cmd, capture_output=True, text=True, timeout=30,
                                 creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
            if res.returncode != 0:
                raise RuntimeError(res.stderr[:300] if res.stderr else "Unknown error")

            data = json.loads(res.stdout)
            tracks = []
            for f in data.get("formats", []):
                # Фильтруем только аудио-потоки
                if f.get("acodec") != "none" and f.get("vcodec") == "none":
                    lang = (f.get("tlang") or f.get("language") or "??").upper()
                    name = f.get("format_note") or ""
                    ext = f.get("ext") or "???"
                    abr = int(f.get("abr") or 0)

                    # Человекочитаемое отображение
                    display = f"{lang:>4} | {name:<30} | {ext.upper():>4} {abr:>4}kbps"
                    tracks.append({
                        "id": f["format_id"],
                        "lang": lang,
                        "name": name,
                        "ext": ext,
                        "abr": abr,
                        "display": display.strip()
                    })

            # Сортировка: RU сначала, потом по битрейту (убывание)
            tracks.sort(key=lambda t: (0 if "RU" in t["lang"] else 1, -t["abr"]))
            self.tracks_ready.emit(tracks)

            # 🔍 Если дорожек мало или нет языков — пробуем m3u8
            if not tracks or all(t["lang"] == "??" for t in tracks):
                self.log_updated.emit("🔍 Стандартные метаданные пустые. Пробую парсинг m3u8...")
                m3u8_tracks = self._fetch_via_m3u8(self.url)
                if m3u8_tracks:
                    tracks = m3u8_tracks  # Заменяем на найденные через m3u8

        except Exception as e:
            self.error.emit(f"⚠️ Не удалось получить дорожки: {str(e)[:150]}")

    def _fetch_via_m3u8(self, url: str) -> list[dict]:
        """Альтернативный метод: парсинг m3u8 для точного списка дорожек"""
        from core.m3u8_parser import M3U8Parser
        parser = M3U8Parser()

        master_url = parser.get_master_playlist(url, self.yt_dlp_path)
        if not master_url:
            return []

        playlist_text = parser.fetch_playlist(master_url)
        if not playlist_text:
            return []

        tracks = parser.parse_audio_tracks(playlist_text, master_url)
        # Добавляем пометку, что это "прямой" режим
        for t in tracks:
            t["direct_mode"] = True
            t["id"] = t["url"]  # В прямом режиме ID — это URL
        return tracks
