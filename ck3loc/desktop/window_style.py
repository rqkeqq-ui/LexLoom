"""Use the native Windows frame and a high-contrast version of the rqke mark."""
from __future__ import annotations

from pathlib import Path
import sys

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer


def application_icon() -> QIcon:
    icon = QIcon()
    mark = QSvgRenderer(str(Path(__file__).with_name('rqke-weave.svg')))
    for size in (16,20,24,32,48,64,128,256):
        canvas = QPixmap(size,size)
        canvas.fill(Qt.transparent)
        painter = QPainter(canvas)
        try:
            painter.setRenderHint(QPainter.Antialiasing)
            mark.render(painter, QRectF(0, 0, size, size))
            painter.setCompositionMode(QPainter.CompositionMode_SourceIn)
            painter.fillRect(canvas.rect(), QColor('#5285d8'))
        finally:
            painter.end()
        icon.addPixmap(canvas)
    return icon


def system_frame(window) -> None:
    if sys.platform!='win32':
        return
    import ctypes
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r'Software\Microsoft\Windows\CurrentVersion\Themes\Personalize') as key:
            light = winreg.QueryValueEx(key,'SystemUsesLightTheme')[0]
        dark = ctypes.c_int(not light)
        hwnd = ctypes.c_void_p(int(window.winId()))
        for attribute in (20,19):
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd,attribute,ctypes.byref(dark),4)==0:
                break
    except (OSError,AttributeError):
        pass
