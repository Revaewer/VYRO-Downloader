# ui/journal_dialog.py
import os
import sys
import subprocess
import ctypes
from PyQt6.QtWidgets import QDialog, QVBoxLayout, QTableWidget, QTableWidgetItem, QHeaderView, QMenu, QApplication
from PyQt6.QtCore import Qt, pyqtSignal
from datetime import datetime


class JournalDialog(QDialog):
    retry_requested = pyqtSignal(str)  # Сигнал в главное окно

    def __init__(self, journal_manager, output_dir, parent=None):
        super().__init__(parent)
        self.journal = journal_manager
        self.output_dir = output_dir
        self.setWindowTitle("Журнал загрузок")
        self.resize(900, 450)
        self._setup_ui()
        self._load_data()

    def _setup_ui(self):
        lay = QVBoxLayout(self)
        self.table = QTableWidget()
        self.table.setColumnCount(5)
        self.table.setHorizontalHeaderLabels(["#", "Имя файла", "Дата скачивания", "Размер", "Ссылка"])
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._show_context_menu)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)

        # Настройка ширины колонок
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)

        lay.addWidget(self.table)

    def _load_data(self):
        self.table.setRowCount(0)
        for i, entry in enumerate(self.journal.entries, 1):
            self.table.insertRow(i - 1)
            self.table.setItem(i - 1, 0, QTableWidgetItem(str(i)))
            self.table.setItem(i - 1, 1, QTableWidgetItem(entry["title"]))

            dt = datetime.fromisoformat(entry["date"]).strftime("%d.%m.%Y %H:%M")
            self.table.setItem(i - 1, 2, QTableWidgetItem(dt))

            fp = entry.get("filepath")
            if fp and os.path.exists(fp):
                size = os.path.getsize(fp)
                size_str = f"{size / 1024 ** 3:.2f} ГБ" if size > 1024 ** 3 else f"{size / 1024 ** 2:.1f} МБ"
                self.table.setItem(i - 1, 3, QTableWidgetItem(size_str))
            else:
                self.table.setItem(i - 1, 3, QTableWidgetItem("❌ Файл не найден"))
                entry["filepath"] = None  # Сбрасываем битый путь

            self.table.setItem(i - 1, 4, QTableWidgetItem(entry["url"]))

    # def _show_context_menu(self, pos):
    #     idx = self.table.indexAt(pos)
    #     if not idx.isValid(): return
    #     row = idx.row()
    #     if row >= len(self.journal.entries): return
    #
    #     entry = self.journal.entries[row]
    #     filepath = entry.get("filepath")
    #     url = entry["url"]
    #
    #     menu = QMenu(self)
    #     if filepath and os.path.exists(filepath):
    #         menu.addAction("▶️ Открыть файл", lambda: os.startfile(filepath))
    #         menu.addAction("📁 Открыть в папке", lambda p=filepath: subprocess.run(['explorer.exe', '/select,', f'"{p}"'], shell=True))
    #         menu.addAction("🔍 Свойства", lambda p=filepath: os.startfile(p, 'properties') if os.path.exists(p) else None)
    #     else:
    #         menu.addAction("⚠️ Файл удалён или перемещён").setEnabled(False)
    #
    #     menu.addSeparator()
    #     menu.addAction("🔗 Скопировать ссылку", lambda: QApplication.clipboard().setText(url))
    #     menu.addAction("🔄 Повторить загрузку", lambda: self.retry_requested.emit(url))
    #     menu.addSeparator()
    #     menu.addAction("🗑️ Удалить из журнала", lambda: self._delete_row(row))
    #
    #     menu.exec(self.table.viewport().mapToGlobal(pos))

    def _show_context_menu(self, pos):
        """Показывает контекстное меню для записи журнала"""
        idx = self.table.indexAt(pos)
        if not idx.isValid():
            return
        row = idx.row()
        if row >= len(self.journal.entries):
            return

        entry = self.journal.entries[row]
        filepath = entry.get("filepath")
        url = entry["url"]

        menu = QMenu(self)

        # ✅ Действия с файлом (только если файл существует)
        if filepath and os.path.exists(filepath):
            # ▶️ Открыть файл
            menu.addAction("▶️ Открыть файл", lambda: os.startfile(filepath))

            # 📁 Открыть папку (просто открываем директорию)
            folder = os.path.dirname(filepath)
            if os.path.isdir(folder):
                menu.addAction("📁 Открыть папку", lambda: os.startfile(folder))

        else:
            menu.addAction("⚠️ Файл не найден").setEnabled(False)

        menu.addSeparator()

        # 🔗 Скопировать ссылку
        menu.addAction("🔗 Скопировать ссылку", lambda: QApplication.clipboard().setText(url))

        # 🔄 Повторить загрузку
        menu.addAction("🔄 Повторить загрузку", lambda: self.retry_requested.emit(url))

        menu.addSeparator()

        # 🗑️ Удалить из журнала
        menu.addAction("🗑️ Удалить из журнала", lambda: self._delete_row(row))

        menu.exec(self.table.viewport().mapToGlobal(pos))

    def _delete_row(self, row: int):
        """Удаляет запись из журнала и обновляет таблицу"""
        if 0 <= row < len(self.journal.entries):
            self.journal.remove(row)  # Предполагается, что journal.remove() есть в JournalManager
            self._load_data()  # Перезагружаем таблицу