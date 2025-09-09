"""Abstracción mínima de cámara USB con OpenCV.

Se mantiene sin dependencias de GUI; sólo lectura de frames.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Tuple

import cv2


@dataclass
class CameraConfig:
    index: int = 0  # /dev/video0
    width: Optional[int] = None
    height: Optional[int] = None
    fps: Optional[int] = None


class UsbCamera:
    def __init__(self, cfg: Optional[CameraConfig] = None) -> None:
        self.cfg = cfg or CameraConfig()
        self.cap: Optional[cv2.VideoCapture] = None

    def open(self) -> None:
        self.cap = cv2.VideoCapture(self.cfg.index)
        if not self.cap.isOpened():
            raise RuntimeError("No se pudo abrir la cámara USB")
        if self.cfg.width:
            self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.cfg.width)
        if self.cfg.height:
            self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.cfg.height)
        if self.cfg.fps:
            self.cap.set(cv2.CAP_PROP_FPS, self.cfg.fps)

    def read(self) -> Tuple[bool, Optional["cv2.Mat"]]:
        if not self.cap:
            raise RuntimeError("Cámara no abierta")
        ret, frame = self.cap.read()
        return ret, frame if ret else None

    def close(self) -> None:
        if self.cap:
            self.cap.release()
            self.cap = None

