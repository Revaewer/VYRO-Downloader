# ui/progress_widget.py
from PyQt6.QtWidgets import QWidget
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QPainter, QColor


class BlockProgressBar(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.value = 0
        self.total = 0
        self.active = 0
        self.waiting = 0
        self.setFixedHeight(24)

    def setQueueStats(self, value: int, total: int, active: int, waiting: int):
        self.value = value
        self.total = total
        self.active = active
        self.waiting = waiting
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        # Фон
        painter.fillRect(self.rect(), QColor("#2a2a2a"))

        # Прогресс-блоки
        width = self.width() - 10
        filled = int(width * self.value / 100) if self.total > 0 else 0

        # Заполненная часть
        painter.fillRect(5, 4, filled, 16, QColor("#4caf50"))
        # Пустая часть
        painter.fillRect(5 + filled, 4, width - filled, 16, QColor("#444"))
        # Рамка
        painter.drawRect(5, 4, width, 16)

        # Текст поверх
        painter.setPen(QColor("#fff"))
        text = f"{self.value}% | {self.active} actively | {self.waiting} waiting"
        painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, text)