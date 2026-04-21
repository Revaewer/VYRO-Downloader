# ui/main_window.py
import sys
import os
import time
import subprocess
import glob
from pathlib import Path
from PyQt6.QtCore import Qt, QThread, pyqtSignal, QTimer
from PyQt6.QtGui import QDragEnterEvent, QDropEvent, QColor, QIcon
from PyQt6.QtWidgets import (QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
                             QLabel, QPushButton, QTextEdit, QProgressBar,
                             QFileDialog, QMessageBox, QComboBox, QLineEdit, QCheckBox,
                             QListWidget, QListWidgetItem, QMenu)

# ✅ Импорты из core (удаляем дублирующиеся функции из этого файла!)
from core.downloader import DownloaderWorker
from core.module_loader import FeatureLoader
from core.setup import SetupWorker
from core.metadata import MetadataWorker
from core.logger import log_info, log_warning, log_error
from core.utils import get_app_path, get_app_dir, get_resources_dir, show_windows_toast, get_resource_path
from core.config import Config


# 🔹 Класс TitleFetcher (определяется ПЕРЕД MainWindow, так как используется в аннотациях)
class TitleFetcher(QThread):
    title_ready = pyqtSignal(str, str)

    def __init__(self, urls: list[str], yt_dlp_path: str, parent=None):
        super().__init__(parent)
        self.urls = urls
        self.yt_dlp_path = yt_dlp_path

    def run(self):
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        for url in self.urls:
            title = "Без названия"
            try:
                res = subprocess.run(
                    [self.yt_dlp_path, "--print", "%(title)s", "--no-warnings",
                     "--socket-timeout", "3", "--no-playlist", url],
                    capture_output=True, text=True, timeout=5, creationflags=flags
                )
                if res.returncode == 0 and res.stdout.strip():
                    title = res.stdout.strip()[:80]
            except:
                pass
            print(f"📝 [TITLE] {url[:40]}... -> '{title}'")
            try:
                self.title_ready.emit(url, title)
            except:
                pass
            time.sleep(0.05)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("VYRO Downloader")
        self.resize(950, 680)
        self.setAcceptDrops(True)

        # 📍 Пути и конфиг
        self.app_path = get_app_path()
        self.app_dir = get_app_dir()
        self.resources_dir = get_resources_dir()
        self.yt_dlp_path = str(self.resources_dir / "yt-dlp.exe")
        self.ffmpeg_dir = str(self.resources_dir)
        self.settings = Config(self.app_dir / "config.json")
        self.output_dir = str(self.settings.get_output_dir())
        Path(self.output_dir).mkdir(exist_ok=True)

        # 📊 Состояние приложения (инициализируем ДО _setup_ui)
        self._queue: list[str] = []
        self.active_workers: list[DownloaderWorker] = []
        self.active_title_fetchers: list[TitleFetcher] = []  # ✅ Теперь PyCharm видит тип
        self.url_to_item: dict[str, QListWidgetItem] = {}
        self.is_downloading = False
        self.is_ready = False
        self.selected_track_id = None
        self.tasks_completed = 0
        self.tasks_total = 0
        self.feature_loader = None  # Будет создан в конце __init__

        # 🖼️ UI и запуск
        self._setup_ui()
        self._load_saved_settings()
        self._start_setup()

        # 🔌 Модульная загрузка фич (если используете новую архитектуру)
        from core.module_loader import FeatureLoader
        self.feature_loader = FeatureLoader(Path(__file__).parent / "features", self)
        self.feature_loader.load_all()

        # 🪟 Иконка
        icon_path = get_app_path().parent / "icon.ico"  # или используйте get_resource_path
        if icon_path.exists():
            self.setWindowIcon(QIcon(str(icon_path)))

        icon_path = get_resource_path("icon.ico")
        if icon_path.exists(): self.setWindowIcon(QIcon(str(icon_path)))

    def _load_saved_settings(self):
        try:
            q = self.settings.get("last_quality", "🌟 Best (Auto)")
            idx = self.quality_combo.findText(q)
            if idx >= 0: self.quality_combo.setCurrentIndex(idx)
            self.auto_dl_chk.setChecked(self.settings.get("auto_download", True))
            self.url_info.setText(f"Папка: {self.output_dir}")
        except:
            pass

    def _setup_ui(self):
        # 🎯 Меню-бар
        menubar = self.menuBar()
        file_menu = menubar.addMenu("Файл")
        file_menu.addAction("📥 Импорт .txt", self._import_from_file)
        file_menu.addSeparator()
        file_menu.addAction("🚪 Выход", self.close)

        view_menu = menubar.addMenu("Вид")
        view_menu.addAction("📜 Журнал загрузок", self._open_journal)

        # Справка
        help_menu = menubar.addMenu("Справка")
        help_menu.addAction("ℹ️ О программе", self._show_about)

        central = QWidget()
        self.setCentralWidget(central)
        lay = QVBoxLayout(central)

        url_lay = QHBoxLayout()
        self.url_input = QLineEdit()
        self.url_input.setPlaceholderText("Вставьте ссылку на YouTube, VK, RuTube...")
        self.url_input.returnPressed.connect(self._add_url_from_input)
        url_lay.addWidget(self.url_input)

        self.btn_add = QPushButton("➕ Добавить")
        self.btn_add.clicked.connect(self._add_url_from_input)
        url_lay.addWidget(self.btn_add)

        self.btn_import = QPushButton("📥 Импорт .txt")
        self.btn_import.clicked.connect(self._import_from_file)
        url_lay.addWidget(self.btn_import)
        lay.addLayout(url_lay)

        track_lay = QHBoxLayout()
        self.btn_fetch_tracks = QPushButton("🔍 Получить дорожки")
        self.btn_fetch_tracks.clicked.connect(self._fetch_tracks)
        self.btn_fetch_tracks.setEnabled(False)
        track_lay.addWidget(self.btn_fetch_tracks)
        self.combo_tracks = QComboBox()
        self.combo_tracks.addItem("⚙️ Автоматический выбор")
        self.combo_tracks.setEnabled(False)
        self.combo_tracks.currentIndexChanged.connect(self._on_track_selected)
        track_lay.addWidget(self.combo_tracks, stretch=1)
        lay.addLayout(track_lay)

        self.drop_lbl = QLabel("📥 Или перетащите ссылки/файлы сюда")
        self.drop_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.drop_lbl.setStyleSheet(
            "QLabel { border: 2px dashed #777; border-radius: 12px; background: #1e1e1e; color: #ddd; padding: 15px; font-size: 16px; }")
        lay.addWidget(self.drop_lbl)

        ctrl = QHBoxLayout()
        self.url_info = QLabel("Очередь пуста")
        ctrl.addWidget(self.url_info)
        self.btn_clear = QPushButton("🗑️ Очистить")
        self.btn_clear.clicked.connect(self._clear_queue)
        self.btn_clear.setEnabled(False)
        ctrl.addWidget(self.btn_clear)

        self.quality_combo = QComboBox()
        self.quality_combo.addItems(["🌟 Best (Auto)", "🎬 4K (2160p)", "📺 1080p", "💻 720p", "📱 480p", "🎵 Audio Only"])
        self.quality_combo.currentTextChanged.connect(lambda t: self.settings.set("last_quality", t))
        ctrl.addWidget(self.quality_combo)

        self.auto_dl_chk = QCheckBox("⚡ Автоскачивание")
        self.auto_dl_chk.setChecked(True)
        self.auto_dl_chk.toggled.connect(lambda s: self.settings.set("auto_download", s))
        ctrl.addWidget(self.auto_dl_chk)

        self.btn_start = QPushButton("⬇️ Скачать")
        self.btn_start.clicked.connect(self._start_next_from_queue)
        self.btn_start.setEnabled(False)
        ctrl.addWidget(self.btn_start)

        self.btn_cancel = QPushButton("⛔ Отмена")
        self.btn_cancel.clicked.connect(self._cancel_download)
        self.btn_cancel.setEnabled(False)
        ctrl.addWidget(self.btn_cancel)

        self.btn_folder = QPushButton("📁 Папка...")
        self.btn_folder.clicked.connect(self._choose_folder)
        ctrl.addWidget(self.btn_folder)
        lay.addLayout(ctrl)

        self.progress = QProgressBar()
        self.progress.setFormat("0% | 0/0")
        lay.addWidget(self.progress)

        self.log = QTextEdit()
        self.log.setReadOnly(True)
        self.log.setStyleSheet("background: #111; color: #0f0; font-family: Consolas, monospace; padding: 5px;")
        lay.addWidget(self.log)

        self.queue_list = QListWidget()
        self.queue_list.setMaximumHeight(130)
        self.queue_list.setStyleSheet(
            "QListWidget { background: #1e1e1e; color: #ccc; border: 1px solid #444; border-radius: 6px; padding: 4px; } QListWidget::item:selected { background: #2a2a2a; }")
        lay.addWidget(QLabel("📋 Очередь загрузок:"))
        lay.addWidget(self.queue_list)
        self.queue_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.queue_list.customContextMenuRequested.connect(self._show_queue_context_menu)

    def _start_setup(self):
        log_info("⏳ Загрузка компонентов...")
        self.worker_setup = SetupWorker(self.app_path)
        self.worker_setup.log.connect(self._log)
        self.worker_setup.ready.connect(self._on_setup_ready)
        self.worker_setup.error.connect(self._log)
        self.worker_setup.finished.connect(self.worker_setup.deleteLater)
        self.worker_setup.start()

    def _start_next_from_queue(self):
        if not self.is_ready or not self._queue or len(self.active_workers) >= 3: return
        url = self._queue.pop(0)
        q_label = self.quality_combo.currentText()
        if self.tasks_total == 0: self.tasks_total = len(self.active_workers) + len(self._queue) + 1
        self._update_queue_status(url, "🔄", "#2196f3", "Скачивается")
        self.progress.setFormat(
            f"⏳ Загрузка... | Активно: {len(self.active_workers) + 1} | Ожидание: {len(self._queue)}")

        worker = DownloaderWorker(
            url=str(url), output_dir=str(self.output_dir),
            yt_dlp_path=str(self.yt_dlp_path), quality_label=str(q_label),
            manual_audio_id=str(self.selected_track_id) if self.selected_track_id else None,
            ffmpeg_dir=str(self.ffmpeg_dir) if self.ffmpeg_dir else None
        )

        # 🔥 БЕЗОПАСНОЕ подключение: отключаем старые, если есть
        try:
            worker.finished.disconnect()
        except:
            pass  # Игнорируем, если не было подключено

        worker.progress_updated.connect(self._on_progress)
        worker.progress_updated.connect(self._on_download_progress)  # ✅ Обновляет строку очереди
        worker.log_updated.connect(self._log)
        worker.finished.connect(lambda u, ok, msg, w=worker: self._on_worker_finished(w, u, ok, msg))
        worker.finished.connect(worker.deleteLater)

        # ✅ ИСПРАВЛЕНО: порядок параметров совпадает с pyqtSignal(str, bool, str)
        worker._my_url = url
        worker.finished.connect(
            lambda url_sig, ok, msg, w=worker: self._on_worker_finished(w, url_sig, ok, msg),
            Qt.ConnectionType.QueuedConnection  # 🔥 Обязательно!
        )
        worker.finished.connect(worker.deleteLater)

        self.active_workers.append(worker)
        worker.start()
        worker.finished.connect(lambda w=worker: self._cleanup_worker(w))
        self._log(f"🚀 Старт #{len(self.active_workers)}/3: {url[:50]}...")
        self._update_ui_state(True)
        self._start_next_from_queue()

    def _on_setup_ready(self, ffmpeg_dir_str: str):
        try:
            self.ffmpeg_dir = Path(ffmpeg_dir_str) if ffmpeg_dir_str else None
            self.is_ready = True
            self.btn_start.setEnabled(True)
            self.btn_add.setEnabled(True)
            self.url_input.setEnabled(True)
            self._log("🚀 Приложение готово!")
            if self._queue and self.auto_dl_chk.isChecked(): self._start_next_from_queue()
        except Exception as e:
            self._log(f"⚠️ Ошибка инициализации: {e}")

    @staticmethod
    def _truncate(text: str, max_len: int = 32) -> str:
        if not text or len(text) <= max_len:
            return text or "Без названия"
        return text[:max_len - 3] + "..."

    def _on_progress(self, url: str, pct: float, downloaded: str, total: str, speed: str, eta: str):
        if self.active_workers:
            avg_pct = sum(getattr(w, '_last_pct', 0) for w in self.active_workers) / len(self.active_workers)
            self.progress.setValue(int(avg_pct))
            # ✅ setFormat работает только со стандартным QProgressBar
            self.progress.setFormat(
                f"{int(avg_pct)}% | Активно: {len(self.active_workers)} | Ожидание: {len(self._queue)}")

    # def _on_download_progress(self, url: str, pct: float, downloaded: str, total: str, speed: str, eta: str):
    #     """Обновляет прогресс конкретного элемента в очереди с деталями"""
    #     if url not in self.url_to_item:
    #         return
    #     item = self.url_to_item[url]
    #     data = self._safe_item_data(item, Qt.ItemDataRole.UserRole)
    #     if not data or not isinstance(data, dict):
    #         return
    #
    #     # Сохраняем прогресс
    #     data["progress_pct"] = pct
    #     data["downloaded"] = downloaded
    #     data["total"] = total
    #     data["speed"] = speed
    #     data["eta"] = eta
    #
    #     status = data.get("status", "🔄")
    #     idx = data.get("index", "?")
    #     title = self._truncate_text(data.get("title", "Без названия"), 32)  # ✅ Обрезаем
    #     short_url = self._truncate_text(url, 35)
    #
    #     # 🎯 Формируем текст с полным прогрессом
    #     progress_parts = []
    #     if pct > 0:
    #         progress_parts.append(f"{int(pct)}%")
    #     if speed and speed not in ("??", ""):
    #         progress_parts.append(f"@ {speed}")
    #     if eta and eta not in ("??", ""):
    #         progress_parts.append(f"ETA {eta}")
    #
    #     progress_text = " | ".join(progress_parts) if progress_parts else ""
    #
    #     text = f"{status} #{idx}. {title} | {short_url}"
    #     if progress_text:
    #         text += f" | {progress_text}"
    #
    #     reason = data.get("reason", "")
    #     if reason and status in ("❌", "✅", "📁", "⚠️"):
    #         text += f" | {reason}"
    #
    #     item.setText(text)
    #     item.setData(int(Qt.ItemDataRole.UserRole), data)

    def _on_download_progress(self, url: str, pct: float, downloaded: str, total: str, speed: str, eta: str):
        if url not in self.url_to_item: return
        item = self.url_to_item[url]
        data = item.data(int(Qt.ItemDataRole.UserRole))
        if not isinstance(data, dict): return

        data["progress_pct"] = pct
        idx = data.get("index", "?")
        title = self._truncate(data.get("title", "Без названия"), 32)
        short_url = self._truncate(url, 35)

        # ✅ Всегда ⬇️ + формат "Скачивание 65%"
        status = "⬇️"
        progress_text = f"Скачивание {int(pct)}%" if pct > 0 else ""

        text = f"{status} #{idx}. {title} | {short_url}"
        if progress_text:
            text += f" | {progress_text}"

        item.setText(text)
        item.setData(int(Qt.ItemDataRole.UserRole), data)

    def _on_tracks_ready(self, tracks):
        self.combo_tracks.clear()
        if not tracks:
            self.combo_tracks.addItem("❌ Дорожки не найдены")
            return self._log("⚠️ Нет аудио-потоков")
        self.combo_tracks.addItem("⚙️ Авто-выбор")
        for t in tracks: self.combo_tracks.addItem(t["display"], userData=t)
        self.combo_tracks.setEnabled(True)
        self._log(f"✅ Найдено {len(tracks)} дорожек")
        if tracks and "RU" in tracks[0]["lang"]: self.combo_tracks.setCurrentIndex(1)

    def _on_track_selected(self, idx):
        data = self.combo_tracks.itemData(idx)
        if isinstance(data, dict):
            self.selected_track_id = data["id"]
            self._log(f"🎧 Выбрано: {data['display']}")
        else:
            self.selected_track_id = None

    # def _on_title_resolved(self, url: str, title: str):
    #     """Обновляет название + проверяет файл на диске + обновляет UI"""
    #     if url not in self.url_to_item:
    #         return
    #     item = self.url_to_item[url]
    #
    #     # ✅ Безопасное получение данных
    #     data = item.data(int(Qt.ItemDataRole.UserRole))
    #     if not isinstance(data, dict):
    #         return
    #
    #     # ✅ Если название получено — проверяем диск
    #     if title and title not in ("Определение...", "Без названия", ""):
    #         import glob
    #         # Ищем файл по шаблону названия в папке загрузок
    #         pattern = os.path.join(self.output_dir, f"*{title[:30]}*.mp4")
    #         found = glob.glob(pattern)
    #
    #         # ✅ Если файл найден и >1 МБ — помечаем как "уже скачан"
    #         if found and os.path.getsize(found[0]) > 1_000_000:
    #             data["status"] = "📁"
    #             data["reason"] = "Файл уже скачан"
    #             data["title"] = title[:80]  # Сохраняем название
    #             # ✅ Сохраняем данные обратно в элемент
    #             item.setData(int(Qt.ItemDataRole.UserRole), data)
    #             # ✅ Перерисовываем элемент
    #             self._refresh_item_text(item)
    #             # ✅ Меняем цвет на зелёный
    #             item.setForeground(QColor("#4caf50"))
    #             # ✅ Логируем
    #             self._log(f"📁 Найдено на диске: {title[:40]}...")
    #             # ✅ Удаляем из очереди, чтобы не качать заново
    #             if url in self._queue:
    #                 self._queue.remove(url)
    #             # ✅ Обновляем счётчик в интерфейсе
    #             self.url_info.setText(f"В очереди: {len(self._queue)}")
    #             return  # Выходим, загрузка не нужна
    #
    #         # ✅ Если файл НЕ найден — просто обновляем название
    #         data["title"] = title[:80]
    #         # ✅ Сохраняем и перерисовываем
    #         item.setData(int(Qt.ItemDataRole.UserRole), data)
    #         self._refresh_item_text(item)
    #         item.setForeground(QColor("#ccc"))

    def _on_title_resolved(self, url: str, title: str):
        """Обновляет название + проверяет файл на диске + применяет изменения в UI"""
        if url not in self.url_to_item:
            return
        item = self.url_to_item[url]

        # Получаем данные элемента (явное приведение к int для стабильности PyQt6)
        role = int(Qt.ItemDataRole.UserRole)
        data = item.data(role)
        if not isinstance(data, dict):
            return

        # Работаем только с реальными названиями
        if title and title not in ("Определение...", "Без названия", ""):
            import glob, os
            # 1. Проверяем наличие файла на диске
            pattern = os.path.join(self.output_dir, f"*{title[:30]}*.mp4")
            found = glob.glob(pattern)
            file_exists = bool(found and os.path.getsize(found[0]) > 1_000_000)

            # 2. Обновляем состояние
            data["title"] = title[:80]
            if file_exists:
                data["status"] = "📁"
                data["reason"] = "Файл уже скачан"
                self._log(f"📁 Найдено на диске: {title[:40]}...")
                if url in self._queue:
                    self._queue.remove(url)
                self.url_info.setText(f"В очереди: {len(self._queue)}")

            # 3. Формируем финальный текст строки
            status = data.get("status", "⏳")
            idx = data.get("index", "?")
            reason = data.get("reason", "")
            short_title = title[:32] + ("..." if len(title) > 32 else "")
            short_url = url[:35] + ("..." if len(url) > 35 else "")

            text = f"{status} #{idx}. {short_title} | {short_url}"
            if reason:
                text += f" | {reason}"

            # 4. Применяем изменения в UI напрямую
            item.setText(text)
            item.setData(int(Qt.ItemDataRole.UserRole), data)
            self._refresh_item_text(item)
            item.setForeground(QColor("#4caf50" if file_exists else "#ccc"))

    def _on_worker_finished(self, worker: DownloaderWorker, url: str, ok: bool, msg: str):
        print(f"📊 [UI] FINISHED: {url[:30]}... | ok={ok} | {msg}")

        # ✅ Удаляем воркера из списка активных
        if worker in self.active_workers:
            self.active_workers.remove(worker)

        self.tasks_completed += 1
        if self.tasks_total > 0:
            pct = int((self.tasks_completed / self.tasks_total) * 100)
            self.progress.setValue(pct)
            self.progress.setFormat(
                f"{pct}% | {self.tasks_completed}/{self.tasks_total} | Активно: {len(self.active_workers)}")

        # ✅ Обновляем статус в очереди
        self._update_queue_status(url, "✅" if ok else "❌", "#4caf50" if ok else "#f44336", msg)

        # ✅ Если все завершены — сбрасываем UI
        if not self.active_workers and not self._queue:
            self._update_ui_state(False)  # ✅ Кнопки "Скачать"/"Импорт" станут активны
            if not self._queue:
                self.url_info.setText("✅ Все загрузки завершены" if ok else "🛑 Загрузки прерваны")
                if ok: show_windows_toast("✅ Готово", f"Скачано: {self.tasks_completed}")
                self.tasks_completed = 0
                self.tasks_total = 0
        else:
            # ✅ Авто-запуск следующей, если есть место и очередь не пуста
            if self._queue and len(self.active_workers) < 3:
                QTimer.singleShot(300, self._start_next_from_queue)
            self._update_ui_state(len(self.active_workers) > 0)

        # ✅ Сохраняем в журнал ТОЛЬКО если ещё не добавляли
        if ok and ("Готово" in msg or "уже скачан" in msg):
            # Проверяем, нет ли уже такой ссылки в журнале
            if not any(e["url"] == url for e in self.journal.entries):
                title_data = self.url_to_item.get(url)
                title = title_data.data(int(Qt.ItemDataRole.UserRole)).get("title", "video") if title_data else "video"
                self.journal.add(url, title, self.output_dir)

        # ✅ Запускаем следующую из очереди, если есть место
        if self._queue and len(self.active_workers) < 3 and not self.is_downloading:
            QTimer.singleShot(200, self._start_next_from_queue)

    def dragEnterEvent(self, event: QDragEnterEvent):
        if event.mimeData().hasText() or event.mimeData().hasUrls(): event.acceptProposedAction()

    def dropEvent(self, event):
        event.acceptProposedAction()
        data = event.mimeData()
        if data.hasUrls():
            for qurl in data.urls():
                path = qurl.toLocalFile()
                if path and os.path.isfile(path) and path.lower().endswith(('.txt', '.log', '.csv', '.md')):
                    try:
                        with open(path, 'r', encoding='utf-8', errors='ignore') as f:
                            self._add_urls_from_text(f.read())
                        self._log(f"📥 Файл добавлен: {os.path.basename(path)}")
                    except Exception as e:
                        self._log(f"❌ Ошибка чтения: {e}")
                elif path and path.startswith("http"):
                    self._add_urls_from_text(path)
        elif data.hasText():
            self._add_urls_from_text(data.text())

    def _add_url_from_input(self):
        url = self.url_input.text().strip()
        if url and url.startswith("http"):
            self._add_urls_from_text(url)
            self.url_input.clear()

    def _add_urls_from_text(self, raw: str):
        try:
            urls = [u.strip() for u in raw.split() if u.startswith("http")]
            if not urls:
                return

            new_count = 0
            new_urls = []
            for u in urls:
                # ✅ Пропускаем дубликаты (в очереди и в отображении)
                if u in self._queue or u in self.url_to_item:
                    continue
                self._queue.append(u)
                new_count += 1
                new_urls.append(u)
                idx = len(self._queue)
                self._add_to_queue_view(u, idx)

            # ✅ Обрабатываем ТОЛЬКО если добавлены новые ссылки
            if new_count > 0:
                self.url_info.setText(f"В очереди: {len(self._queue)}")
                self._log(f"➕ Добавлено: {new_count} новых (всего: {len(self._queue)})")

                # Запускаем определение названий
                self._fetch_titles_for_urls(new_urls)

                # ✅ Если есть свободные слоты (до 3 параллельных) или загрузка не идёт
                if not self.is_downloading or len(self.active_workers) < 3:
                    self._update_ui_state(False)  # Активируем кнопки
                    if self.auto_dl_chk.isChecked():
                        self._start_next_from_queue()  # Авто-старт
            elif len(urls) > 0:
                self._log(f"⚠️ Все {len(urls)} ссылок уже в очереди (дубликаты пропущены)")
        except Exception as e:
            self._log(f"⚠️ Ошибка в _add_urls_from_text: {str(e)[:50]}")

    def _cancel_download(self):
        """Останавливает только активные загрузки, очередь остаётся"""
        log_warning("⛔ Остановка активных загрузок...")

        # Останавливаем только активные воркеры
        for w in list(self.active_workers):
            w.abort()
        self.active_workers.clear()

        # Останавливаем фетчеры названий
        for f in list(self.active_title_fetchers):
            if f.isRunning(): f.abort()
        self.active_title_fetchers.clear()

        # ✅ НЕ очищаем очередь и url_to_item!
        # Сбрасываем только прогресс-бар
        self.progress.setValue(0)
        self.progress.setFormat(f"0% | Остановлено | В очереди: {len(self._queue)}")

        # Обновляем UI: кнопки станут активны, если есть что качать
        self._update_ui_state(False)
        log_info("⏸️ Активные загрузки остановлены. Очередь сохранена.")

    def _update_ui_state(self, running: bool):
        self.is_downloading = running
        has_items = len(self._queue) > 0 or self.queue_list.count() > 0
        self.btn_start.setEnabled(not running and has_items)
        self.btn_cancel.setEnabled(running)
        self.quality_combo.setEnabled(not running)
        self.auto_dl_chk.setEnabled(not running)
        self.btn_fetch_tracks.setEnabled(not running)
        self.btn_import.setEnabled(not running)
        self.btn_clear.setEnabled(has_items)

    def _choose_folder(self):
        d = QFileDialog.getExistingDirectory(self, "Папка сохранения", self.output_dir)
        if d and os.access(d, os.W_OK):
            self.output_dir = d
            self.settings.set("output_dir", d)
            self.url_info.setText(f"Папка: {d}")
            self._log(f"📂 Папка: {d}")

    def _log(self, txt: str):
        self.log.append(txt)
        self.log.verticalScrollBar().setValue(self.log.verticalScrollBar().maximum())
        # ✅ Дублируем в консоль PyCharm через логгер
        log_info(txt)

    def _fetch_tracks(self):
        if not self._queue: return self._log("⚠️ Добавьте ссылку")
        url = self._queue[-1]
        self._log(f"🔍 Метаданные: {url[:40]}...")
        self.btn_fetch_tracks.setEnabled(False)
        self.combo_tracks.clear()
        self.combo_tracks.addItem("⏳ Загрузка...")
        self.metadata_worker = MetadataWorker(url, self.yt_dlp_path, self.ffmpeg_dir)
        self.metadata_worker.tracks_ready.connect(self._on_tracks_ready)
        self.metadata_worker.error.connect(self._log)
        self.metadata_worker.finished.connect(self.metadata_worker.deleteLater)
        self.metadata_worker.start()

    def _fetch_titles_for_urls(self, urls: list[str]):
        if not urls: return
        to_fetch = [u for u in urls if u in self.url_to_item and self.url_to_item[u].data(Qt.ItemDataRole.UserRole).get(
            "title") == "Определение..."]
        if not to_fetch: return
        try:
            fetcher = TitleFetcher(to_fetch, self.yt_dlp_path, self)
            fetcher.title_ready.connect(self._on_title_resolved, Qt.ConnectionType.QueuedConnection)
            fetcher.finished.connect(lambda: self._cleanup_fetcher(fetcher))
            fetcher.start()
            self.active_title_fetchers.append(fetcher)
        except:
            pass

    def _add_to_queue_view(self, url, idx):
        item = QListWidgetItem(f"⏳ #{idx}. Определение... | {url[:40]}...")
        item.setData(Qt.ItemDataRole.UserRole, {"url": url, "index": idx, "title": "Определение...", "status": "⏳"})
        item.setForeground(QColor("#888"))
        self.queue_list.addItem(item)
        self.url_to_item[url] = item

    def _update_queue_status(self, url, icon, color, reason=""):
        if url not in self.url_to_item: return
        item = self.url_to_item[url]
        # data = item.data(Qt.ItemDataRole.UserRole)
        data = self._safe_item_data(item, Qt.ItemDataRole.UserRole)
        if not isinstance(data, dict): return
        data["status"], data["reason"] = icon, reason
        item.setData(Qt.ItemDataRole.UserRole, data)
        self._refresh_item_text(item)
        item.setForeground(QColor(color))

    @staticmethod
    def _truncate_text(text: str, max_len: int = 32) -> str:
        """Обрезает текст до max_len символов с '...' в конце"""
        if not text or len(text) <= max_len:
            return text or "Без названия"
        return text[:max_len - 3] + "..."

    # noinspection PyMethodMayBeStatic
    def _refresh_item_text(self, item: QListWidgetItem):
        """Перерисовывает текст элемента — с обрезкой в ЛЮБОМ статусе"""
        try:
            data = self._safe_item_data(item, Qt.ItemDataRole.UserRole)
            if not data or not isinstance(data, dict):
                return

            url = data["url"]
            idx = data["index"]

            # ✅ Обрезаем название ВСЕГДА, независимо от статуса
            title = self._truncate_text(data.get("title", "Без названия"), 32)
            status = data.get("status", "⏳")
            reason = data.get("reason", "")
            short_url = url[:40] + ("..." if len(url) > 40 else "")

            # ✅ Меняем 🔄 на ⬇️ для скачивания
            display_status = "⬇️" if status == "🔄" else status

            text = f"{status} #{idx}. {title} | {short_url}"

            # Прогресс для активных загрузок
            if status == "🔄" and data.get("progress_pct", 0) > 0:
                pct = int(data["progress_pct"])
                parts = [f"{pct}%"]
                if data.get("speed") and data["speed"] != "??":
                    parts.append(f"@ {data['speed']}")
                if data.get("eta") and data["eta"] != "??":
                    parts.append(f"ETA {data['eta']}")
                text += f" | {' | '.join(parts)}"

            # Причина для завершённых
            if reason and status in ("❌", "✅", "📁", "⚠️"):
                text += f" | {reason}"

                # item.setText(text)
                # Формируем текст: статус + номер + название + ссылка + причина
                if reason:
                    item.setText(f"{display_status} #{idx}. {title} | {short_url} | {reason}")
                else:
                    item.setText(f"{display_status} #{idx}. {title} | {short_url}")
            item.setData(int(Qt.ItemDataRole.UserRole), data)
        except:
            pass

    def _cleanup_fetcher(self, fetcher):
        if fetcher in self.active_title_fetchers: self.active_title_fetchers.remove(fetcher)
        fetcher.deleteLater()

    def _import_from_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Импорт", "", "Текст (*.txt);;Все (*.*)")
        if not path: return
        try:
            with open(path, 'r', encoding='utf-8') as f:
                self._add_urls_from_text(f.read())
            self._log(f"✅ Импортировано из {os.path.basename(path)}")
        except Exception as e:
            self._log(f"❌ Ошибка файла: {e}")

    def _clear_queue(self):
        if QMessageBox.question(self, "Очистить?",
                                f"Удалить {len(self._queue)} ссылок?") != QMessageBox.StandardButton.Yes: return
        for f in list(self.active_title_fetchers): f.abort() if f.isRunning() else None
        for w in list(self.active_workers): w.abort()
        self.active_title_fetchers.clear()
        self.active_workers.clear()
        self._queue.clear();
        self.url_to_item.clear();
        self.queue_list.clear()
        self.tasks_completed = 0;
        self.tasks_total = 0
        self.progress.setValue(0);
        self.progress.setFormat("0% | Пусто")
        self.url_info.setText("Очередь пуста")
        self._log("🗑️ Очищено")
        self._update_ui_state(False)

    def _show_queue_context_menu(self, pos):
        """Показывает меню с действиями для элемента очереди"""
        item = self.queue_list.itemAt(pos)
        if not item:
            return

        data = self._safe_item_data(item, Qt.ItemDataRole.UserRole)
        if not data or not isinstance(data, dict):
            return

        url = data.get("url", "")
        status = data.get("status", "⏳")
        title = data.get("title", "")

        menu = QMenu(self)

        # 🗑️ Удалить — всегда доступно
        menu.addAction("🗑️ Удалить из очереди", lambda u=url: self._remove_from_queue(u))

        # ⏸️▶️ Приостановить/Продолжить — для ожидающих
        if status == "⏳":
            menu.addSeparator()
            menu.addAction("⏸️ Приостановить", lambda u=url: self._pause_queue_item(u))
            menu.addAction("▶️ Продолжить", lambda u=url: self._resume_queue_item(u))

        # 📁 Открыть файл/папку — для завершённых
        if status in ("✅", "📁") and title and title not in ("Определение...", "Без названия"):
            import glob
            short_title = title[:25]
            pattern = os.path.join(self.output_dir, f"*{short_title}*.mp4")
            found = glob.glob(pattern)
            if found:
                file_path = found[0]
                menu.addSeparator()
                menu.addAction("📁 Открыть папку", lambda p=file_path: os.startfile(os.path.dirname(p)))
                menu.addAction("▶️ Открыть файл", lambda p=file_path: os.startfile(p))

        # 🔄 Повторить — для ошибок и "файл уже есть"
        if "уже" in data.get("reason", "").lower() or status in ("📁", "❌"):
            menu.addSeparator()
            menu.addAction("🔄 Повторить", lambda u=url: self._retry_download(u))

        action = menu.exec(self.queue_list.mapToGlobal(pos))
        if action:
            self._log(f"🎯 Действие: {action.text()}")

    def _renumber_queue(self):
        for i in range(self.queue_list.count()):
            item = self.queue_list.item(i)
            # data = item.data(Qt.ItemDataRole.UserRole)
            data = self._safe_item_data(item, Qt.ItemDataRole.UserRole)
            if isinstance(data, dict):
                data["index"] = i + 1
                item.setData(Qt.ItemDataRole.UserRole, data)
                self._refresh_item_text(item)
        self.url_info.setText(f"В очереди: {len(self._queue)}")

    def _cleanup_worker(self, worker: DownloaderWorker):
        """Удаляет завершённый воркер из списка"""
        try:
            if worker in self.active_workers:
                self.active_workers.remove(worker)
            # Обновляем прогресс-бар
            if not self.active_workers and not self._queue:
                self.progress.setFormat(f"100% | {self.tasks_completed}/{self.tasks_total} | Активно: 0")
        except:
            pass

    def _remove_from_queue(self, url: str):
        if url in self._queue: self._queue.remove(url)
        if url in self.url_to_item:
            item = self.url_to_item.pop(url)
            row = self.queue_list.row(item)
            if row >= 0: self.queue_list.takeItem(row)
        self._renumber_queue()
        self._log(f"🗑️ Удалено: {url[:40]}...")

    # def _retry_download(self, url: str):
    #     """Добавляет ссылку в начало очереди для повторной попытки"""
    #     if url not in self._queue:
    #         self._queue.insert(0, url)
    #         self._add_to_queue_view(url, 1)
    #         self._renumber_queue()
    #         self._log(f"🔄 Повтор: {url[:40]}...")
    #         if not self.is_downloading or len(self.active_workers) < 3:
    #             self._start_next_from_queue()

    # noinspection PyMethodMayBeStatic

    def _retry_download(self, url: str):
        """Сбрасывает статус существующей ссылки и запускает загрузку заново"""
        # ✅ Если ссылка уже в очереди — просто сбрасываем её статус
        if url in self.url_to_item:
            item = self.url_to_item[url]
            data = item.data(int(Qt.ItemDataRole.UserRole))
            if isinstance(data, dict):
                # Сбрасываем на "ожидание"
                data["status"] = "⏳"
                data["reason"] = ""
                data["progress_pct"] = 0
                item.setData(int(Qt.ItemDataRole.UserRole), data)
                self._refresh_item_text(item)
                item.setForeground(QColor("#888"))
                self._log(f"🔄 Сброшено: {url[:40]}...")

                # ✅ Если ссылка не в активной очереди — добавляем её туда
                if url not in self._queue:
                    self._queue.append(url)

                # ✅ Запускаем загрузку если есть место
                if not self.is_downloading or len(self.active_workers) < 3:
                    self._start_next_from_queue()
                return

        # ✅ Если ссылки нет в очереди — добавляем как новую (старая логика)
        if url not in self._queue:
            self._queue.append(url)
            self._add_to_queue_view(url, len(self._queue))
            self._log(f"🔄 Добавлено для повтора: {url[:40]}...")
            if not self.is_downloading or len(self.active_workers) < 3:
                self._start_next_from_queue()

    # noinspection PyMethodMayBeStatic
    def _safe_item_data(self, item: QListWidgetItem, role: Qt.ItemDataRole) -> any:
        """Безопасное получение данных из элемента очереди"""
        try:
            return item.data(int(role))
        except (TypeError, AttributeError):
            # Fallback для разных версий PyQt
            try:
                return item.data(role.value if hasattr(role, 'value') else int(role))
            except:
                return None

    ##Заглушки##
    # noinspection PyMethodMayBeStatic
    def _show_journal(self):
        log_info("📋 Журнал: пока в разработке")
        # Позже: открыть QDialog с QListWidget и записями из self.journal

    def _open_journal(self):
        from ui.journal_dialog import JournalDialog
        dlg = JournalDialog(self.journal, self.output_dir, self)
        dlg.retry_requested.connect(self._retry_from_journal)
        dlg.exec()

    def _retry_from_journal(self, url: str):
        """Добавляет ссылку из журнала в очередь — без дублей, с обновлением названия"""
        # ✅ Если ссылка уже в очереди — просто сбрасываем статус
        if url in self.url_to_item:
            item = self.url_to_item[url]
            data = item.data(int(Qt.ItemDataRole.UserRole))
            if isinstance(data, dict):
                # Сбрасываем на "ожидание"
                data["status"] = "⏳"
                data["reason"] = ""
                data["progress_pct"] = 0
                item.setData(int(Qt.ItemDataRole.UserRole), data)
                self._refresh_item_text(item)
                item.setForeground(QColor("#888"))
                self._log(f"🔄 Сброшено: {url[:40]}...")

                # Запускаем загрузку если есть место
                if url not in self._queue:
                    self._queue.append(url)
                if not self.is_downloading or len(self.active_workers) < 3:
                    self._start_next_from_queue()
            return

        # ✅ Если ссылки нет — добавляем как новую
        if url not in self._queue:
            self._queue.append(url)
            self._add_to_queue_view(url, len(self._queue))
            # ✅ Сразу запускаем определение названия
            self._fetch_titles_for_urls([url])
            self._log(f"🔄 Из журнала: {url[:40]}...")
            if not self.is_downloading or len(self.active_workers) < 3:
                self._start_next_from_queue()

    # noinspection PyMethodMayBeStatic
    def _show_settings(self):
        log_info("⚙️ Настройки: пока в разработке")

    def _show_about(self):
        QMessageBox.about(self, "О программе",
                          "VYRO Downloader v1.2\n\n"
                          "Скачивание видео с VK, YouTube, RuTube и 1000+ сайтов.\n"
                          "Python 3.14 + PyQt6 + yt-dlp")

    def _pause_queue_item(self, url: str):
        self._log(f"⏸️ Приостановлено: {url[:40]}... (заглушка)")

    def _resume_queue_item(self, url: str):
        self._log(f"▶️ Продолжено: {url[:40]}... (заглушка)")
