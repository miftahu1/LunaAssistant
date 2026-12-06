"""Loads the sliced sprite frames and caches them at the current display size."""
import json
import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap


class SpriteBank:
    def __init__(self, folder):
        with open(os.path.join(folder, "manifest.json"), "r", encoding="utf-8") as f:
            man = json.load(f)
        self.canvas = tuple(man["canvas"])          # (width, height) shared by every frame
        self.src = {}
        for name in man["frames"]:
            pm = QPixmap(os.path.join(folder, name + ".png"))
            if pm.isNull():
                raise FileNotFoundError(f"missing sprite: {name}.png")
            self.src[name] = pm
        self._cache = {}
        self._cache_key = None

    @property
    def aspect(self):
        return self.canvas[0] / self.canvas[1]

    def scaled(self, name, height, dpr=1.0):
        """Frame scaled to `height` logical pixels (sharp on high-DPI screens)."""
        key = (int(height), round(dpr * 100))
        if key != self._cache_key:
            self._cache.clear()
            self._cache_key = key
        pm = self._cache.get(name)
        if pm is None:
            pm = self.src[name].scaledToHeight(
                max(8, int(round(height * dpr))), Qt.TransformationMode.SmoothTransformation)
            pm.setDevicePixelRatio(dpr)
            self._cache[name] = pm
        return pm
