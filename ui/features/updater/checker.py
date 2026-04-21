# ui/features/updater/checker.py
import json
import urllib.request
import urllib.error
from pathlib import Path
from PyQt6.QtCore import QObject, pyqtSignal, QThread
from core.version import APP_VERSION, GITHUB_REPO


class UpdateCheckWorker(QThread):
    """Фоновая проверка обновлений через GitHub API"""
    result_ready = pyqtSignal(dict)  # {has_update: bool, latest: str, asset_url: str, notes: str}

    def __init__(self, repo: str, current_version: str):
        super().__init__()
        self.repo = repo
        self.current_version = current_version

    def run(self):
        try:
            url = f"https://api.github.com/repos/{self.repo}/releases/latest"
            with urllib.request.urlopen(url, timeout=10) as response:
                data = json.loads(response.read().decode())

            latest_tag = data.get("tag_name", "").lstrip("v")
            asset = next((a for a in data.get("assets", []) if a["name"].endswith(".exe")), None)

            result = {
                "has_update": self._compare_versions(latest_tag, self.current_version) > 0,
                "latest": latest_tag,
                "current": self.current_version,
                "asset_url": asset["browser_download_url"] if asset else None,
                "notes": data.get("body", "")[:500],
                "html_url": data.get("html_url", "")
            }
            self.result_ready.emit(result)
        except Exception as e:
            self.result_ready.emit({"error": str(e)})

    @staticmethod
    def _compare_versions(v1: str, v2: str) -> int:
        """Сравнивает версии: возвращает -1, 0 или 1"""

        def parse(v): return [int(x) for x in v.split(".")[:3]]

        p1, p2 = parse(v1), parse(v2)
        return (p1 > p2) - (p1 < p2)


class UpdateChecker(QObject):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.worker = None

    def check_now(self):
        """Запускает проверку обновлений вручную"""
        self.app._log("🔄 Проверка обновлений...")

        self.worker = UpdateCheckWorker(GITHUB_REPO, APP_VERSION)
        self.worker.result_ready.connect(self._on_result)
        self.worker.start()

    def _on_result(self, result: dict):
        if "error" in result:
            self.app._log(f"⚠️ Ошибка проверки: {result['error']}")
            return

        if result["has_update"]:
            self.app._log(f"🎉 Доступна новая версия: {result['latest']}")
            # Показываем диалог обновления
            from .dialog import UpdateDialog
            dlg = UpdateDialog(result, self.app)
            dlg.exec()
        else:
            self.app._log(f"✅ У вас последняя версия: {APP_VERSION}")