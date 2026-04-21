import re
import requests
from urllib.parse import urljoin, urlparse
from pathlib import Path


class M3U8Parser:
    def __init__(self, timeout: int = 15):
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        })

    def fetch_playlist(self, url: str) -> str | None:
        """Скачивает текст m3u8 плейлиста"""
        try:
            resp = self.session.get(url, timeout=self.timeout)
            resp.raise_for_status()
            return resp.text
        except Exception:
            return None

    def parse_audio_tracks(self, playlist_text: str, base_url: str) -> list[dict]:
        """
        Извлекает аудио-дорожки из m3u8.
        Возвращает список: [{"lang": "ru", "name": "Russian", "url": "...", "uri": "..."}]
        """
        tracks = []
        # Регулярка для EXT-X-MEDIA:TYPE=AUDIO
        pattern = re.compile(
            r'#EXT-X-MEDIA:TYPE=AUDIO,'
            r'(?:GROUP-ID="[^"]+",)?'
            r'(?:LANGUAGE="([^"]+)",)?'
            r'(?:NAME="([^"]+)",)?'
            r'(?:DEFAULT=YES,)?'
            r'URI="([^"]+)"',
            re.IGNORECASE
        )

        for match in pattern.finditer(playlist_text):
            lang, name, uri = match.groups()
            # Превращаем относительный URI в абсолютный URL
            full_url = urljoin(base_url, uri)
            tracks.append({
                "lang": (lang or "??").lower(),
                "name": name or "Unknown",
                "uri": uri,
                "url": full_url
            })
        return tracks

    def get_master_playlist(self, video_url: str, yt_dlp_path: str) -> str | None:
        """
        Использует yt-dlp для получения ссылки на master-плейлист (.m3u8).
        """
        import subprocess, os
        try:
            # -g: получить URL, -f best: любой формат (нам нужен просто плейлист)
            cmd = [yt_dlp_path, "-g", "-f", "best", "--no-playlist", video_url]
            flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=20, creationflags=flags)
            if res.returncode == 0 and res.stdout.strip():
                url = res.stdout.strip().split('\n')[0]
                # Проверяем, что это действительно m3u8
                if ".m3u8" in url or self._check_content_type(url):
                    return url
        except Exception:
            pass
        return None

    def _check_content_type(self, url: str) -> bool:
        """Проверяет заголовок Content-Type без скачивания тела"""
        try:
            resp = self.session.head(url, timeout=5, allow_redirects=True)
            return "application/vnd.apple.mpegurl" in resp.headers.get("Content-Type", "")
        except Exception:
            return False