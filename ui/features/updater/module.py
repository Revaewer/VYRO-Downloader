# ui/features/updater/module.py
from PyQt6.QtWidgets import QMenu
from .checker import UpdateChecker
from .dialog import UpdateDialog


def register(app):
    """Добавляет пункт меню и логику проверки обновлений"""

    # 1. Создаём чекер обновлений
    app.update_checker = UpdateChecker(app)

    # 2. Добавляем пункт в меню "Справка"
    if hasattr(app, 'menu_help'):
        app.menu_help.addSeparator()
        app.menu_help.addAction("🔄 Проверить обновления", app.update_checker.check_now)
    else:
        # Если меню ещё нет — создаём
        menu_help = app.menuBar().addMenu("📖 Справка")
        menu_help.addAction("🔄 Проверить обновления", app.update_checker.check_now)
        app.menu_help = menu_help  # Сохраняем ссылку

    # 3. (Опционально) Авто-проверка при запуске раз в 24 часа
    # app.update_checker.schedule_auto_check()