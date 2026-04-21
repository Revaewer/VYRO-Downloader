import sys
import os
import subprocess
import time
from pathlib import Path

from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtGui import QDragEnterEvent, QDropEvent, QColor, QIcon
from PyQt6.QtWidgets import (QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
                             QLabel, QPushButton, QTextEdit, QProgressBar,
                             QFileDialog, QMessageBox, QComboBox, QLineEdit, QCheckBox,
                             QListWidget, QListWidgetItem, QMenu)

from core.downloader import DownloaderWorker
from core.setup import SetupWorker
from core.utils import get_app_path
from core.config import Config
from core.metadata import MetadataWorker


def get_resource_path(relative_path: str) -> Path:
    """Возвращает абсолютный путь к ресурсу. Работает и в PyCharm, и в .exe"""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        # В .exe режиме _MEIPASS указывает на папку _internal (или temp-распаковку)
        return Path(sys._MEIPASS) / relative_path
    # В режиме разработки путь относительно корня проекта
    return Path(__file__).resolve().parent.parent / relative_path


class TitleFetcher(QThread):
    """Фоновый поток для получения названий видео"""
    title_ready = pyqtSignal(str, str)  # url, title

    def __init__(self, urls: list[str], yt_dlp_path: str, parent=None):
        super().__init__()
        from main import get_resources_dir, get_app_dir
        self.resources = get_resources_dir()
        self.output_dir = str(get_app_dir() / "downloads")
        self.urls = urls
        self.yt_dlp_path = yt_dlp_path
        self._abort = False

    def run(self):
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        for url in self.urls:
            if self._abort: break
            try:
                res = subprocess.run(
                    [self.yt_dlp_path, "--print", "%(title)s", "--no-warnings", "--no-playlist", url],
                    capture_output=True, text=True, timeout=10, creationflags=flags
                )
                title = res.stdout.strip()[:80] if res.returncode == 0 and res.stdout.strip() else ""
                self.title_ready.emit(url, title)
            except Exception:
                self.title_ready.emit(url, "")
            time.sleep(0.05)  # Не перегружаем CPU/сеть

    def abort(self):
        self._abort = True


def show_windows_toast(title: str, message: str):
    """Показывает системное уведомление (Win10/11) без сторонних библиотек"""
    try:
        ps_script = f'''
        $xml = @"
        <toast>
            <visual>
                <binding template="ToastText02">
                    <text id="1">{title}</text>
                    <text id="2">{message}</text>
                </binding>
            </visual>
        </toast>
        "@
        [Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null
        $doc = New-Object Windows.Data.Xml.Dom.XmlDocument
        $doc.LoadXml($xml)
        [Windows.UI.Notifications.ToastNotification, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
        $toast = New-Object Windows.UI.Notifications.ToastNotification $doc
        [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
        $notifier = [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier("VideoDownloader")
        $notifier.Show($toast)
        '''
        subprocess.run(["powershell", "-Command", ps_script], capture_output=True, timeout=5)
    except Exception:
        pass  # Fallback: просто игнорируем, если PowerShell заблокирован


def get_app_path() -> Path:
    if getattr(sys, "frozen", False): return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent


class MainWindow(QMainWindow):
    QUALITY_MAP = {
        # ✅ Для VK формат будет адаптирован в downloader.py
        "🌟 Best (Auto / RU)": "bestvideo+bestaudio[format_note~='(?i)рус']/bestvideo+bestaudio[language=ru]/bestvideo+bestaudio/best",
        "🎬 4K (2160p / RU)": "bestvideo[height<=2160]+bestaudio[format_note~='(?i)рус']/bestvideo[height<=2160]+bestaudio[language=ru]/bestvideo[height<=2160]+bestaudio/best[height<=2160]",
        "📺 1080p / RU": "bestvideo[height<=1080]+bestaudio[format_note~='(?i)рус']/bestvideo[height<=1080]+bestaudio[language=ru]/bestvideo[height<=1080]+bestaudio/best[height<=1080]",
        "💻 720p / RU": "bestvideo[height<=720]+bestaudio[format_note~='(?i)рус']/bestvideo[height<=720]+bestaudio[language=ru]/bestvideo[height<=720]+bestaudio/best[height<=720]",
        "📱 480p / RU": "bestvideo[height<=480]+bestaudio[format_note~='(?i)рус']/bestvideo[height<=480]+bestaudio[language=ru]/bestvideo[height<=480]+bestaudio/best[height<=480]",
        "🎵 Audio Only (RU)": "bestaudio[format_note~='(?i)рус']/bestaudio[language=ru]/bestaudio"
    }

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Video Downloader")
        self.resize(950, 680)
        self.setAcceptDrops(True)

        # 🔑 Инициализация путей
        from main import get_app_dir, get_resources_dir
        self.app_dir = get_app_dir()
        self.resources_dir = get_resources_dir()

        self.app_path = get_app_path()
        self.resources = self.app_path / "resources"
        self.resources.mkdir(exist_ok=True)

        # Пути к бинарникам (явно в str для subprocess)
        self.yt_dlp_path = str(self.resources_dir / "yt-dlp.exe")
        self.ffmpeg_dir = str(self.resources_dir)  # Папка, а не файл!

        # Проверка наличия (для отладки)
        if not os.path.exists(self.yt_dlp_path):
            print(f"⚠️ yt-dlp не найден по пути: {self.yt_dlp_path}")
            print(
                f"📂 Содержимое resources: {list(self.resources_dir.glob('*')) if self.resources_dir.exists() else 'Папка не существует'}")

        # 🔑 Загружаем настройки
        self.settings = Config(self.app_dir / "config.json")
        # ✅ Получаем валидную папку (автоматический фоллбэк если нужно)
        self.output_dir = str(self.settings.get_output_dir())
        Path(self.output_dir).mkdir(exist_ok=True)

        # Остальная инициализация...
        self._queue: list[str] = []
        self._worker = None
        self.active_workers: list = []
        self.is_downloading = False
        self.is_ready = False
        self.selected_track_id = None
        self.active_title_fetchers: list = []
        self.url_to_item: dict = {}
        self.tasks_completed = 0
        self.tasks_total = 0

        self._setup_ui()
        self._load_saved_settings()
        self._start_setup()

        # 🖼️ Загрузка иконки окна (автоматически находит _internal/icon.ico)
        icon_path = get_resource_path("icon.ico")
        self.setWindowIcon(QIcon(str(icon_path)))

    def _load_saved_settings(self):
        """Восстанавливает состояние интерфейса из config.json"""
        try:
            q = self.settings.get("last_quality", "🌟 Best (Auto)")
            idx = self.quality_combo.findText(q)
            if idx >= 0: self.quality_combo.setCurrentIndex(idx)

            self.auto_dl_chk.setChecked(self.settings.get("auto_download", True))
            # Обновляем интерфейс с актуальным путём
            self.url_info.setText(f"Папка: {self.output_dir}")
        except Exception:
            pass

    def _setup_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        lay = QVBoxLayout(central)

        # URL Input
        url_lay = QHBoxLayout()
        self.url_input = QLineEdit()
        self.url_input.setPlaceholderText("Вставьте ссылку на YouTube, VK, RuTube...")
        self.url_input.returnPressed.connect(self._add_url_from_input)
        url_lay.addWidget(self.url_input)

        self.btn_add = QPushButton("➕ Добавить")
        self.btn_add.clicked.connect(self._add_url_from_input)
        url_lay.addWidget(self.btn_add)

        # 📥 Кнопка импорта из файла
        self.btn_import = QPushButton("📥 Импорт .txt")
        self.btn_import.clicked.connect(self._import_from_file)
        url_lay.addWidget(self.btn_import)

        lay.addLayout(url_lay)

        # 🔍 Кнопка получения дорожек + Выбор
        track_lay = QHBoxLayout()
        self.btn_fetch_tracks = QPushButton("🔍 Получить дорожки")
        self.btn_fetch_tracks.clicked.connect(self._fetch_tracks)
        self.btn_fetch_tracks.setEnabled(False)
        track_lay.addWidget(self.btn_fetch_tracks)

        self.combo_tracks = QComboBox()
        self.combo_tracks.addItem("⚙️ Автоматический выбор (по качеству/языку)")
        self.combo_tracks.setEnabled(False)
        self.combo_tracks.currentIndexChanged.connect(self._on_track_selected)
        track_lay.addWidget(self.combo_tracks, stretch=1)
        lay.addLayout(track_lay)

        # Drop Zone
        self.drop_lbl = QLabel("📥 Или перетащите ссылки/файлы сюда")
        self.drop_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.drop_lbl.setStyleSheet(
            "QLabel { border: 2px dashed #777; border-radius: 12px; background: #1e1e1e; color: #ddd; padding: 15px; font-size: 16px; }")
        lay.addWidget(self.drop_lbl)

        # Controls
        ctrl = QHBoxLayout()
        self.url_info = QLabel("Очередь пуста")
        ctrl.addWidget(self.url_info)

        # 🗑️ Кнопка очистки очереди
        self.btn_clear = QPushButton("🗑️ Очистить")
        self.btn_clear.clicked.connect(self._clear_queue)
        self.btn_clear.setEnabled(False)
        ctrl.addWidget(self.btn_clear)

        self.quality_combo = QComboBox()
        self.quality_combo.addItems([
            "🌟 Best (Auto)", "🎬 4K (2160p)", "📺 1080p",
            "💻 720p", "📱 480p", "🎵 Audio Only"
        ])
        self.quality_combo.currentTextChanged.connect(
            lambda t: self.settings.set("last_quality", t)
        )
        ctrl.addWidget(self.quality_combo)

        self.direct_mode_chk = QCheckBox("🔗 Прямой режим (m3u8)")
        self.direct_mode_chk.setToolTip("Скачивать аудио-поток напрямую, минуя yt-dlp. Точнее, но медленнее.")
        ctrl.addWidget(self.direct_mode_chk)

        self.auto_dl_chk = QCheckBox("⚡ Автоскачивание")
        self.auto_dl_chk.setChecked(True)
        self.auto_dl_chk.toggled.connect(
            lambda s: self.settings.set("auto_download", s)
        )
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
        self.progress.setFormat("0% | 0 / 0")
        lay.addWidget(self.progress)

        self.log = QTextEdit()
        self.log.setReadOnly(True)
        self.log.setStyleSheet(
            "background: #111; color: #0f0; font-family: 'Cascadia Code', Consolas, monospace; padding: 5px;")
        lay.addWidget(self.log)

        # 📋 Виджет очереди загрузок
        self.queue_list = QListWidget()
        self.queue_list.setMaximumHeight(130)
        self.queue_list.setStyleSheet(
            "QListWidget { background: #1e1e1e; color: #ccc; border: 1px solid #444; border-radius: 6px; padding: 4px; }"
            "QListWidget::item { padding: 4px; }"
            "QListWidget::item:selected { background: #2a2a2a; color: #fff; }"
        )
        lay.addWidget(QLabel("📋 Очередь загрузок:"))
        lay.addWidget(self.queue_list)

        self.queue_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.queue_list.customContextMenuRequested.connect(self._show_queue_context_menu)

    def _start_setup(self):
        self.log.append("⏳ Загрузка компонентов...")
        self.worker_setup = SetupWorker(self.app_path)

        # ✅ Подключаем сигналы
        self.worker_setup.log.connect(self._log)
        self.worker_setup.ready.connect(self._on_setup_ready)
        self.worker_setup.error.connect(self._log)

        # ✅ Безопасное завершение потока: Qt удалит объект только после обработки всех событий
        self.worker_setup.finished.connect(self.worker_setup.deleteLater)
        self.worker_setup.start()

    def _on_setup_ready(self, ffmpeg_dir_str: str):
        try:
            self.ffmpeg_dir = Path(ffmpeg_dir_str) if ffmpeg_dir_str else None
            self.is_ready = True
            self.btn_start.setEnabled(True)
            self.btn_add.setEnabled(True)
            self.url_input.setEnabled(True)
            self._log("🚀 Приложение готово!")
            if self._queue and self.auto_dl_chk.isChecked():
                self._start_next_from_queue()
        except Exception as e:
            self._log(f"⚠️ Ошибка: {str(e)[:100]}")

    def dragEnterEvent(self, event: QDragEnterEvent):
        if event.mimeData().hasText() or event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        event.acceptProposedAction()
        data = event.mimeData()

        # 1️⃣ Обработка перетаскивания файлов (например, .txt)
        if data.hasUrls():
            for qurl in data.urls():
                path = qurl.toLocalFile()
                if path and os.path.isfile(path) and path.lower().endswith(('.txt', '.log', '.csv', '.md')):
                    try:
                        with open(path, 'r', encoding='utf-8', errors='ignore') as f:
                            self._add_urls_from_text(f.read())
                        self._log(f"📥 Файл добавлен: {os.path.basename(path)}")
                    except Exception as e:
                        self._log(f"❌ Ошибка чтения: {str(e)[:80]}")
                elif path and path.startswith("http"):
                    # Ярлык/ссылка, перетащенная из браузера
                    self._add_urls_from_text(path)

        # 2️⃣ Обработка прямого текста/ссылок из браузера/мессенджера
        elif data.hasText():
            self._add_urls_from_text(data.text())

    def _add_url_from_input(self):
        url = self.url_input.text().strip()
        if url and url.startswith("http"):
            self._add_urls_from_text(url)
            self.url_input.clear()

    def _add_urls_from_text(self, raw: str):
        """Добавляет ссылки в очередь с проверкой дубликатов и корректной нумерацией"""
        # Извлекаем ссылки
        urls = [u.strip() for u in raw.split() if u.startswith("http")]
        if not urls: return

        new_count = 0
        for u in urls:
            # ✅ Проверка: нет ли уже в очереди или в отображении
            if u in self._queue or u in self.url_to_item:
                continue  # Пропускаем дубликат

            self._queue.append(u)
            new_count += 1
            # ✅ Нумерация по глобальной длине очереди (а не по пачке)
            idx = len(self._queue)
            self._add_to_queue_view(u, idx)

        if new_count > 0:
            self.url_info.setText(f"В очереди: {len(self._queue)}")
            self._log(f"➕ Добавлено: {new_count} новых (всего: {len(self._queue)})")
            # 🚀 Запускаем фоновое получение названий ТОЛЬКО для новых
            self._fetch_titles_for_urls([u for u in urls if u not in self.url_to_item])

            if self.auto_dl_chk.isChecked() and not self.is_downloading:
                self._start_next_from_queue()
        elif len(urls) > 0:
            self._log(f"⚠️ Все {len(urls)} ссылок уже в очереди (дубликаты пропущены)")

    def _start_next_from_queue(self):
        """Запускает загрузку, если есть свободные слоты в пуле"""
        if not self.is_ready or not self._queue:
            return
        if len(self.active_workers) >= 3:  # ✅ Лимит потоков
            return

        url = self._queue.pop(0)
        self._update_queue_status(url, "🔄", "#4a90e2")  # Синий: загружается
        q_label = self.quality_combo.currentText()
        ffmpeg_dir_str = str(self.ffmpeg_dir) if self.ffmpeg_dir else None

        # Инициализируем счётчик при первом старте
        if self.tasks_total == 0:
            self.tasks_total = len(self.active_workers) + len(self._queue) + 1

        worker = DownloaderWorker(
            url=str(url), output_dir=str(self.output_dir),
            yt_dlp_path=str(self.yt_dlp_path), quality_label=str(q_label),
            manual_audio_id=str(self.selected_track_id) if self.selected_track_id else None,
            ffmpeg_dir=ffmpeg_dir_str
        )

        # ✅ Безопасное подключение сигналов
        worker.progress_updated.connect(self._on_progress)
        worker.finished.connect(lambda u, ok, msg, w=worker: self._on_worker_finished(w, u, ok, msg))
        worker.log_updated.connect(self._log)
        worker.finished.connect(worker.deleteLater)

        self.active_workers.append(worker)
        worker.start()
        self._log(f"🚀 Старт #{len(self.active_workers)}/3: {url[:60]}...")
        self._update_ui_state(True)

        # Проверяем, можно ли запустить ещё
        self._start_next_from_queue()

    def _on_worker_finished(self, worker: DownloaderWorker, url: str, ok: bool, msg: str):
        """Обрабатывает завершение одного из воркеров"""
        # Обновляем статус в списке
        icon, color = ("✅", "#4caf50") if ok else ("❌", "#f44336")
        self._update_queue_status(url, icon, color)

        try:
            self._log(msg)
            if worker in self.active_workers:
                self.active_workers.remove(worker)
            self.tasks_completed += 1

            # Обновляем прогресс-бар (прогресс очереди)
            pct = int((self.tasks_completed / max(self.tasks_total, 1)) * 100)
            self.progress.setValue(pct)
            self.progress.setFormat(
                f"{pct}% | {self.tasks_completed}/{self.tasks_total} | Активно: {len(self.active_workers)}")

            # Если всё загружено
            if not self.active_workers and not self._queue:
                self._update_ui_state(False)
                self.url_info.setText("✅ Все загрузки завершены.")
                if ok: show_windows_toast("✅ Загрузки завершены", f"Скачано файлов: {self.tasks_completed}")
                # Сброс счётчиков
                self.tasks_completed = 0
                self.tasks_total = 0
            else:
                # Пробуем запустить следующий из очереди
                if self._queue:
                    self._start_next_from_queue()
        except Exception as e:
            self._log(f"⚠️ Ошибка в _on_worker_finished: {str(e)[:100]}")

    def _build_manual_fmt(self, quality_label: str) -> str:
        """Строит формат-строку с привязкой к выбранной аудио-дорожке"""
        if "Audio Only" in quality_label:
            return self.selected_track_id

        height = ""
        if "4K" in quality_label:
            height = "[height<=2160]"
        elif "1080" in quality_label:
            height = "[height<=1080]"
        elif "720" in quality_label:
            height = "[height<=720]"
        elif "480" in quality_label:
            height = "[height<=480]"

        return f"bestvideo{height}+{self.selected_track_id}"

    def _check_disk_space(self) -> bool:
        import shutil as sh
        try:
            _, _, free = sh.disk_usage(self.output_dir)
            if free / (1024 ** 3) < 2.0:
                self._log("⚠️ На диске < 2 ГБ. Загрузка остановлена.")
                QMessageBox.warning(self, "Мало места", "Освободите место на диске.")
                return False
            return True
        except Exception as e:
            self._log(f"⚠️ Не удалось проверить место: {e}")
            return True

    def _cancel_download(self):
        for w in list(self.active_workers): w.abort()
        self.active_workers.clear()

        for f in list(self.active_title_fetchers):
            if f.isRunning(): f.abort()
        self.active_title_fetchers.clear()

        self.url_to_item.clear()  # ✅ Очищаем маппинг ДО очистки виджета
        self.queue_list.clear()
        self._queue.clear()
        self.tasks_completed = 0
        self.tasks_total = 0
        self.progress.setValue(0)
        self.progress.setFormat("0% | Отменено")
        self._update_ui_state(False)

    def _on_progress(self, url: str, pct: float, downloaded: str, total: str, speed: str, eta: str):
        # Прогресс-бар показывает прогресс очереди, а детали пишем в лог
        # Но можно обновлять его средним значением активных воркеров:
        if self.active_workers:
            avg_pct = sum(getattr(w, '_last_pct', 0) for w in self.active_workers) / len(self.active_workers)
            self.progress.setValue(int(avg_pct))
            self.progress.setFormat(
                f"{int(avg_pct)}% | Активно: {len(self.active_workers)} | В очереди: {len(self._queue)}")

    def _update_ui_state(self, running: bool):
        self.is_downloading = running
        self.btn_start.setEnabled(not running)
        self.btn_cancel.setEnabled(running)
        self.quality_combo.setEnabled(not running)
        self.auto_dl_chk.setEnabled(not running)
        self.btn_fetch_tracks.setEnabled(not running)
        self.btn_import.setEnabled(not running)
        # ✅ Кнопку очистки можно нажимать всегда, если есть что чистить
        self.btn_clear.setEnabled(len(self._queue) > 0 or self.queue_list.count() > 0)

    def _choose_folder(self):
        from PyQt6.QtWidgets import QFileDialog
        d = QFileDialog.getExistingDirectory(self, "Папка сохранения", self.output_dir)
        if d:
            # ✅ Проверяем, что папка доступна для записи перед сохранением
            if os.access(d, os.W_OK):
                self.output_dir = d
                self.settings.set("output_dir", d)
                self.url_info.setText(f"Папка: {d}")
                self._log(f"📂 Папка изменена на: {d}")
            else:
                self._log(f"⚠️ Папка недоступна для записи: {d}")

    def _log(self, txt: str):
        self.log.append(txt)
        self.log.verticalScrollBar().setValue(self.log.verticalScrollBar().maximum())

    def _fetch_tracks(self):
        if not self._queue:
            self._log("⚠️ Сначала добавьте ссылку в очередь.")
            return
        url = self._queue[-1]  # Берём последнюю добавленную
        self._log(f"🔍 Получение метаданных для: {url[:50]}...")
        self.btn_fetch_tracks.setEnabled(False)
        self.combo_tracks.clear()
        self.combo_tracks.addItem("⏳ Загрузка дорожек...")

        self.metadata_worker = MetadataWorker(url, self.yt_dlp_path, self.ffmpeg_dir)
        self.metadata_worker.tracks_ready.connect(self._on_tracks_ready)
        self.metadata_worker.error.connect(self._log)
        self.metadata_worker.finished.connect(self.metadata_worker.deleteLater)
        self.metadata_worker.start()

    def _on_tracks_ready(self, tracks: list):
        self.combo_tracks.clear()
        if not tracks:
            self.combo_tracks.addItem("❌ Аудио-дорожки не найдены")
            self._log("⚠️ В видео нет отдельных аудио-потоков.")
            return

        self.combo_tracks.addItem("⚙️ Автоматический выбор (по качеству/языку)")
        for i, t in enumerate(tracks):
            self.combo_tracks.addItem(t["display"], userData=t)  # Сохраняем dict в userData

        self.combo_tracks.setEnabled(True)
        self._log(f"✅ Найдено {len(tracks)} аудио-дорожек. Выберите нужную.")

        # Авто-выбор первой (RU) если есть
        if tracks and "RU" in tracks[0]["lang"]:
            self.combo_tracks.setCurrentIndex(1)

    def _on_track_selected(self, idx: int):
        data = self.combo_tracks.itemData(idx)
        if isinstance(data, dict):
            self.selected_track_id = data["id"]
            self._log(f"🎧 Выбрана дорожка: {data['display']} (ID: {data['id']})")
        else:
            self.selected_track_id = None

    def _add_to_queue_view(self, url: str, index: int):
        item = QListWidgetItem(f"⏳ #{index}. Определение... | {url[:60]}...")
        item.setData(Qt.ItemDataRole.UserRole, {
            "url": url, "index": index, "title": "Определение...", "status": "⏳"
        })
        item.setForeground(QColor("#888"))
        self.queue_list.addItem(item)
        self.url_to_item[url] = item  # ✅ Сохраняем ссылку для мгновенного обновления

    def _update_queue_status(self, url: str, icon: str, color: str):
        if url not in self.url_to_item:
            return
        item = self.url_to_item[url]
        data = item.data(Qt.ItemDataRole.UserRole)
        data["status"] = icon
        item.setText(f"{icon} #{data['index']}. {data['title']} | {url[:60]}...")
        item.setForeground(QColor(color))
        item.setData(Qt.ItemDataRole.UserRole, data)

    def _refresh_item_text(self, item: QListWidgetItem):
        """Перерисовывает текст элемента на основе его данных"""
        data = item.data(Qt.ItemDataRole.UserRole)
        if not data: return
        url = data["url"]
        idx = data["index"]
        title = data.get("title", "Загрузка...")
        status = data.get("status", "⏳")
        short_url = url[:50] + ("..." if len(url) > 50 else "")
        item.setText(f"{status} #{idx}. {title} | {short_url}")

    def _fetch_titles_for_urls(self, urls: list[str]):
        if not urls: return
        fetcher = TitleFetcher(urls, self.yt_dlp_path, self)  # parent=self продлевает жизнь
        # ✅ QueuedConnection гарантирует безопасный вызов в GUI-потоке
        fetcher.title_ready.connect(self._on_title_resolved, Qt.ConnectionType.QueuedConnection)
        fetcher.finished.connect(lambda: self._cleanup_fetcher(fetcher))
        fetcher.start()
        self.active_title_fetchers.append(fetcher)

    def _on_title_resolved(self, url: str, title: str):
        """Обновляет название в списке когда оно готово"""
        if url not in self.url_to_item:
            return  # Элемент уже удалён из очереди
        item = self.url_to_item[url]
        data = item.data(Qt.ItemDataRole.UserRole)
        if not isinstance(data, dict):
            return

        display = title if title else "Без названия"
        data["title"] = display[:80]

        # ✅ Обновляем текст, сохраняя статус и индекс
        status = data.get("status", "⏳")
        idx = data.get("index", "?")
        short_url = url[:50] + ("..." if len(url) > 50 else "")
        item.setText(f"{status} #{idx}. {display[:80]} | {short_url}")

        item.setForeground(QColor("#ccc"))
        item.setData(Qt.ItemDataRole.UserRole, data)

    def _cleanup_fetcher(self, fetcher: QThread):
        if fetcher in self.active_title_fetchers:
            self.active_title_fetchers.remove(fetcher)
        fetcher.deleteLater()  # ✅ Qt удалит объект только после опустошения event-loop

    def _import_from_file(self):
        """Открывает диалог выбора .txt файла и добавляет ссылки в очередь"""
        from PyQt6.QtWidgets import QFileDialog
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Импорт ссылок", "", "Текстовые файлы (*.txt);;Все файлы (*.*)"
        )
        if not file_path:
            return

        try:
            with open(file_path, "r", encoding="utf-8") as f:
                content = f.read()
            # Извлекаем все ссылки (разделители: пробел, перенос, запятая)
            urls = [u.strip() for u in content.replace(",", " ").split() if u.strip().startswith("http")]

            if not urls:
                self._log("⚠️ В файле не найдено ни одной ссылки.")
                return

            self._add_urls_from_text(" ".join(urls))  # Используем существующий метод
            self._log(f"✅ Импортировано {len(urls)} ссылок из {os.path.basename(file_path)}")

        except Exception as e:
            self._log(f"❌ Ошибка чтения файла: {str(e)[:100]}")

    def _clear_queue(self):
        """Очищает очередь визуально и логически"""
        if not self._queue and self.queue_list.count() == 0:
            return

        confirmed = QMessageBox.question(
            self, "Очистить очередь?",
            f"Удалить {len(self._queue)} ссыл(ок) из очереди?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        if confirmed == QMessageBox.StandardButton.Yes:
            # Останавливаем фетчеры названий
            if hasattr(self, '_title_fetcher') and self._title_fetcher.isRunning():
                self._title_fetcher.abort()

            # Очищаем данные
            self._queue.clear()
            self.url_to_item.clear()
            self.queue_list.clear()

            # Сбрасываем счётчики
            self.tasks_completed = 0
            self.tasks_total = 0
            self.progress.setValue(0)
            self.progress.setFormat("0% | Очередь пуста")

            self.url_info.setText("Очередь пуста")
            self.btn_clear.setEnabled(False)
            self._log("🗑️ Очередь очищена")

    def _show_queue_context_menu(self, pos):
        """Показывает меню: удалить выбранную ссылку"""
        item = self.queue_list.itemAt(pos)
        if not item:
            return

        menu = QMenu(self)
        remove_action = menu.addAction("🗑️ Удалить из очереди")

        action = menu.exec(self.queue_list.mapToGlobal(pos))
        if action == remove_action:
            data = item.data(Qt.ItemDataRole.UserRole)
            if isinstance(data, dict) and "url" in data:
                url = data["url"]
                # Удаляем из логической очереди
                if url in self._queue:
                    self._queue.remove(url)
                # Удаляем из визуального списка
                row = self.queue_list.row(item)
                self.queue_list.takeItem(row)
                # Удаляем из маппинга
                self.url_to_item.pop(url, None)
                # Обновляем нумерацию оставшихся
                self._renumber_queue()
                self._log(f"🗑️ Удалено: {url[:50]}...")

    def _renumber_queue(self):
        """Пересчитывает номера после удаления элементов"""
        for row in range(self.queue_list.count()):
            item = self.queue_list.item(row)
            data = item.data(Qt.ItemDataRole.UserRole)
            if isinstance(data, dict):
                data["index"] = row + 1
                item.setData(Qt.ItemDataRole.UserRole, data)
                # Обновляем текст, сохраняя статус и название
                status = data.get("status", "⏳")
                title = data.get("title", "Без названия")
                url = data.get("url", "")
                item.setText(f"{status} #{row + 1}. {title} | {url[:50]}...")
        self.url_info.setText(f"В очереди: {len(self._queue)}")
