# ui/features/queue/manager.py
import os
from PyQt6.QtWidgets import QMenu, QListWidgetItem
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor

class QueueManager:
    def __init__(self, app):
        self.app = app  # Доступ ко всему: self._queue, self.log, self.url_to_item и т.д.

    def show_context_menu(self, pos):
        item = self.app.queue_list.itemAt(pos)
        if not item:
            return

        data = item.data(int(Qt.ItemDataRole.UserRole))
        if not isinstance(data, dict):
            return

        url = data.get("url", "")
        status = data.get("status", "⏳")

        menu = QMenu(self.app)
        menu.addAction("🗑️ Удалить", lambda u=url: self._remove_from_queue(u))

        if status == "⏳":
            menu.addSeparator()
            menu.addAction("⏸️ Приостановить", lambda: self.app._log(f"⏸️ {url[:30]}..."))
            menu.addAction("▶️ Продолжить", lambda: self.app._log(f"▶️ {url[:30]}..."))
        elif status in ("✅", "📁"):
            menu.addSeparator()
            menu.addAction("🔄 Повторить", lambda u=url: self._retry(u))

        menu.exec(self.app.queue_list.mapToGlobal(pos))

    def _remove_from_queue(self, url: str):
        if url in self.app._queue:
            self.app._queue.remove(url)
        if url in self.app.url_to_item:
            item = self.app.url_to_item.pop(url)
            row = self.app.queue_list.row(item)
            if row >= 0:
                self.app.queue_list.takeItem(row)
        self.app._renumber_queue()
        self.app._log(f"🗑️ Удалено: {url[:30]}...")

    def _retry(self, url: str):
        self.app._log(f"🔄 Повтор: {url[:30]}...")
        # Здесь вызываем логику сброса статуса и запуска
        if hasattr(self.app, "_reset_and_retry"):
            self.app._reset_and_retry(url)