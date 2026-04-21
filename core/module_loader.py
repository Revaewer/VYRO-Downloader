# core/module_loader.py
import importlib
import logging
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ui.main_window import MainWindow

logger = logging.getLogger("VYRO.Loader")

class FeatureLoader:
    def __init__(self, features_dir: Path, app: 'MainWindow'):
        self.features_dir = features_dir
        self.app = app
        self.loaded = []

    def load_all(self):
        if not self.features_dir.exists():
            self.features_dir.mkdir(parents=True, exist_ok=True)
            return

        for feature_dir in sorted(self.features_dir.iterdir()):
            if not feature_dir.is_dir() or feature_dir.name.startswith("_"):
                continue

            module_path = feature_dir / "module.py"
            if not module_path.exists():
                continue

            # Динамический импорт
            module_name = f"ui.features.{feature_dir.name}.module"
            try:
                module = importlib.import_module(module_name)
                if hasattr(module, "register") and callable(module.register):
                    module.register(self.app)
                    self.loaded.append(feature_dir.name)
                    logger.info(f"✅ Feature loaded: {feature_dir.name}")
                else:
                    logger.warning(f"⚠️ {feature_dir.name}/module.py missing register()")
            except Exception as e:
                logger.error(f"❌ Failed to load {feature_dir.name}: {e}")