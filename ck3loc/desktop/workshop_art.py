"""Fixed Workshop compositions. Uses QImage only, safe in the publication worker."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPolygonF
from PySide6.QtSvg import QSvgRenderer

from ck3loc.app.publication import CoverFiles


@dataclass(frozen=True)
class Artwork:
    square: QImage
    wide: QImage
    files: CoverFiles


def _trim(image: QImage) -> QImage:
    # Only remove matching, uniformly black bars. Leave asymmetric artwork alone.
    w, h = image.width(), image.height()
    for vertical in (True, False):
        w, h = image.width(), image.height()
        span, depth = (w, h) if vertical else (h, w)
        def black(index: int) -> bool:
            for i in range(0, span, max(1, span//80)):
                p = image.pixelColor(i,index) if vertical else image.pixelColor(index,i)
                if p.alpha()!=255 or max(p.red(),p.green(),p.blue())>10:
                    return False
            return True

        edge = 0
        while edge < depth//3 and black(edge) and black(depth-1-edge):
            edge += 1
        if edge >= 4 and not black(edge) and not black(depth-1-edge):
            image = (image.copy(0,edge,w,h-2*edge) if vertical else
                     image.copy(edge,0,w-2*edge,h))
    return image


def _frame(original: QImage, target: str, width: int, height: int) -> QImage:
    stripes = {
        'russian': ('#ffffff','#0039a6','#d52b1e'),
        'german': ('#151515','#da1b26','#ffce00'),
        'polish': ('#ffffff','#dc143c'),
        'ukrainian': ('#0057b7','#ffd700'),
        'spanish': ('#aa151b','#f1bf00','#f1bf00','#aa151b'),
        'dutch': ('#ae1c28','#ffffff','#21468b'),
    }.get(target, ('#d4b37a',))
    result = QImage(width,height,QImage.Format_RGB32)
    result.fill(0x263244)
    wide = width > height
    edge = round(height*20/1024)
    w, h = original.width(), original.height()
    scale = min((width-2*edge)/w,height/h,2.0)
    if w*height == h*width:
        scale = min(width/w,2.0)
    area = QRectF((width-w*scale)/2,(height-h*scale)/2,w*scale,h*scale)
    with QPainter(result) as painter:
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        if not wide:
            # Downsampling before interpolation blurs only the background.
            blurred = original.scaled(width//36,height//36,Qt.KeepAspectRatioByExpanding,Qt.SmoothTransformation)
            zoom = 1.3*max(width/blurred.width(),height/blurred.height())
            bw, bh = blurred.width()*zoom, blurred.height()*zoom
            painter.drawImage(QRectF((width-bw)/2,(height-bh)/2,bw,bh),blurred)
            painter.fillRect(result.rect(),QColor(0,0,0,90))
        for i, color in enumerate(stripes):
            top, bottom = i*height//len(stripes), (i+1)*height//len(stripes)
            tint = QColor(color)
            if not wide:
                tint.setAlpha(64)
            painter.fillRect(0,top,width,bottom-top,tint)
        painter.drawImage(area,original)
        for i, color in enumerate(stripes):
            top, bottom = i*height//len(stripes), (i+1)*height//len(stripes)
            for x in (0,width-edge):
                painter.fillRect(x,top,edge,bottom-top,QColor(color))
        mark = QSvgRenderer(str(Path(__file__).with_name('rqke-weave.svg')))
        if not mark.isValid():
            raise ValueError('Не найден векторный знак LexLoom')
        leg = height*.225
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor('#202125'))
        painter.drawPolygon(QPolygonF([QPointF(),QPointF(leg,0),QPointF(0,leg)]))
        mark.render(painter,QRectF(leg*.06,leg*.06,leg*.47,leg*.47))
    return result


def _encode(image: QImage, fmt: str) -> bytes:
    for quality in (range(95,34,-5) if fmt=='JPEG' else (-1,)):
        buffer = QBuffer()
        buffer.open(QIODevice.WriteOnly)
        if not image.save(buffer,fmt,quality):
            raise ValueError('Не удалось записать обложку')
        if fmt=='PNG' or buffer.size()<1_000_000:
            return bytes(buffer.data())
    raise ValueError('Обложка превышает лимит размера')


def workshop_artwork(image: QImage | None, target: str) -> Artwork | None:
    if image is None or image.isNull():
        return None
    if image.hasAlphaChannel():
        alpha = image.convertToFormat(QImage.Format_Alpha8)
        stride = alpha.bytesPerLine()
        data = alpha.constBits()
        if not any(any(data[y:y+alpha.width()]) for y in range(0,len(data),stride)):
            return None
    source = _trim(image)
    square = _frame(source,target,1024,1024)
    wide = _frame(source,target,1600,900)
    return Artwork(square,wide,CoverFiles(_encode(square,'PNG'),_encode(square,'JPEG'),_encode(wide,'JPEG')))
