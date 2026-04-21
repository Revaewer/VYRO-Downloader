# ui/features/updater/dialog.py
import urllib.request
import os
import subprocess
from pathlib import Path
from PyQt6.QtWidgets import QDialog, QVBoxLayout, QLabel, QPushButton, QTextEdit, QProgressBar
from PyQt6.QtCore import Qt, QThread, pyqtSignal
from core.utils import get_app_path


class DownloadWorker(QThread):
    progress = pyqtSignal(int, str)  # percent, status
    finished = pyqtSignal(str)  # file_path or error

    def __init__(self, url: str, dest: Path):
        super().__init__()
        self.url = url
        self.dest = dest

    def run(self):
        try:
            def hook(count, block, total):
                pct = int(count * block * 100 / total) if total else 0
                self.progress.emit(pct, f"Загрузка: {pct}%")

            urllib.request.urlretrieve(self.url, self.dest, hook)
            self.finished.emit(str(self.dest))
        except Exception as e:
            self.finished.emit(f"ERROR: {e}")


class UpdateDialog(QDialog):
    def __init__(self, update_info: dict, app):
        super().__init__(app)
        self.app = app
        self.info = update_info
        self.setWindowTitle(f"🔄 Доступно обновление: {update_info['latest']}")
        self.resize(450, 350)
        self._setup_ui()

    def _setup_ui(self):
        lay = QVBoxLayout(self)

        # Заголовок
        lay.addWidget(QLabel(f"<b>Новая версия: {self.info['latest']}</b>"))
        lay.addWidget(QLabel(f"Текущая: {self.info['current']}"))

        # Заметки к релизу
        notes = QTextEdit()
        notes.setPlainText(self.info.get("notes", "Нет описания"))
        notes.setReadOnly(True)
        notes.setMaximumHeight(100)
        lay.addWidget(notes)

        # Прогресс
        self.progress = QProgressBar()
        self.progress.setVisible(False)
        lay.addWidget(self.progress)

        self.status = QLabel()
        lay.addWidget(self.status)

        # Кнопки
        btn_lay = QVBoxLayout()
        self.btn_download = QPushButton("⬇️ Скачать обновление")
        self.btn_download.clicked.connect(self._start_download)
        btn_lay.addWidget(self.btn_download)

        self.btn_open = QPushButton("📁 Открыть папку загрузок")
        self.btn_open.clicked.connect(self._open_downloads)
        self.btn_open.setVisible(False)
        btn_lay.addWidget(self.btn_open)

        btn_lay.addWidget(QPushButton("✖️ Позже", clicked=self.reject))
        lay.addLayout(btn_lay)

    def _start_download(self):
        if not self.info.get("asset_url"):
            self.status.setText("❌ Ссылка на загрузку не найдена")
            return

        self.btn_download.setEnabled(False)
        self.progress.setVisible(True)

        dest = Path(os.getenv("TEMP")) / f"VYRO-Downloader-{self.info['latest']}.exe"
        self.downloader = DownloadWorker(self.info["asset_url"], dest)
        self.downloader.progress.connect(lambda pct, msg: (self.progress.setValue(pct), self.status.setText(msg)))
        self.downloader.finished.connect(self._on_download_finished)
        self.downloader.start()

    def _on_download_finished(self, result: str):
        if result.startswith("ERROR:"):
            self.status.setText(f"❌ {result}")
            self.btn_download.setEnabled(True)
        else:
            self.status.setText("✅ Загрузка завершена!")
            self.btn_open.setVisible(True)
            self.app._log(f"📥 Обновление загружено: {result}")

    def _open_downloads(self):
        os.startfile(
            os.path.dirname(self.info.get("asset_url", "")) if self.info.get("asset_url") else os.getenv("TEMP"))