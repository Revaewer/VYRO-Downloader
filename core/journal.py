# core/journal.py
import json
import os
import glob
from pathlib import Path
from datetime import datetime

class JournalManager:
    def __init__(self, path: Path):
        self.path = path
        self.entries = []
        self.load()

    def load(self):
        if self.path.exists():
            try:
                with open(self.path, 'r', encoding='utf-8') as f:
                    self.entries = json.load(f)
            except:
                self.entries = []

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, 'w', encoding='utf-8') as f:
            json.dump(self.entries, f, indent=2, ensure_ascii=False)

    def add(self, url: str, title: str, output_dir: str):
        """Добавляет успешную загрузку в журнал"""
        # Ищем файл по шаблону названия
        pattern = os.path.join(output_dir, f"*{title[:80]}*.mp4")
        files = glob.glob(pattern)
        # Берём самый свежий
        files.sort(key=lambda x: os.path.getmtime(x), reverse=True)
        filepath = files[0] if files else None

        entry = {
            "url": url,
            "title": title[:100],
            "date": datetime.now().isoformat(),
            "filepath": filepath,
            "size": os.path.getsize(filepath) if filepath and os.path.exists(filepath) else 0
        }
        self.entries.insert(0, entry)  # Новые сверху
        self.save()

    def remove(self, index: int):
        if 0 <= index < len(self.entries):
            del self.entries[index]
            self.save()

