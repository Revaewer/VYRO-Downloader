# ui/features/queue/module.py
from .manager import QueueManager
from PyQt6.QtCore import Qt

def register(app: 'MainWindow'):
    """Привязывает очередь к MainWindow"""
    # 1. Создаём менеджер и вешаем на экземпляр окна
    app.queue_mgr = QueueManager(app)

    # 2. Подключаем контекстное меню
    app.queue_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
    app.queue_list.customContextMenuRequested.connect(
        lambda pos: app.queue_mgr.show_context_menu(pos)
    )