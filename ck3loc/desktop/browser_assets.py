"""Decode bounded raster thumbnails off-thread. Pixmaps live on the GUI thread."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QByteArray, QBuffer, QIODevice, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QImage, QImageReader, QLinearGradient, QPainter
from PySide6.QtSvg import QSvgRenderer

from ck3loc.app.library import Mod, inside
from ck3loc.core.covers import MAX_BYTES
from .workshop_art import workshop_artwork


def fetch_thumbnail(mod: Mod, cache: Path, *, enabled: bool) -> bool:
    """Fetch only a missing Workshop image, using the launcher or the original gallery frame."""
    from urllib.parse import urlsplit
    from ck3loc.core.covers import _download
    if not enabled or mod.source!='workshop' or not mod.mod_id.isdecimal():
        return False
    folder = cache/'covers'
    if mod.game!='ck3':
        folder /= mod.game
    dest = folder/f'{mod.mod_id}.jpg'
    if not inside(dest,cache) or decode_cover(mod,cache)[0] is not None:
        return False
    from ck3loc.infra.steam_catalog import gallery_image
    try:
        link = mod.preview_url or gallery_image(mod.mod_id)
        url = urlsplit(link)
    except (OSError,ValueError):
        return False
    if (url.scheme!='https' or url.netloc not in ('images.steamusercontent.com','steamuserimages-a.akamaihd.net')
            or not url.path.startswith('/ugc/')):
        return False
    import tempfile
    folder.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        file = Path(temp)/'cover.jpg'
        if not _download(link,file):
            return False
        reader = QImageReader(str(file))
        size = reader.size()
        valid = not size.isEmpty() and size.width()*size.height()<=32000000 and not reader.read().isNull()
        del reader
        if not valid:
            return False
        file.replace(dest)
        return True


def thumbnail(mod: Mod, cache: Path, ratio: float) -> tuple[QImage | None, str]:
    return decode_cover(mod,cache,QSize(round(64*ratio),round(40*ratio)),ratio,upscale=True)


def decode_cover(mod: Mod, cache: Path, bounds: QSize = QSize(1920,1080),
                 ratio: float = 1.0, *, upscale: bool = False) -> tuple[QImage | None, str]:
    candidates = []
    if mod.picture and not Path(mod.picture).anchor and ".." not in Path(mod.picture).parts:
        candidates.append((mod.path / mod.picture, mod.path))
    for name in ("thumbnail.png", "thumbnail.jpg", "thumbnail.webp"):
        candidates.append((mod.path / name, mod.path))
    if mod.source == "workshop":
        if mod.launcher_picture:
            candidates.append((mod.launcher_picture, mod.launcher_picture.parent))
        folder = cache / "covers"
        if mod.game != "ck3":
            folder /= mod.game
        candidates.append((folder / f"{mod.mod_id}.jpg", cache))
    reason = "Нет изображения"
    for path, root in candidates:
        try:
            if not inside(path, root) or not path.is_file():
                continue
            with path.open("rb") as stream:
                raw = stream.read(MAX_BYTES + 1)
            if len(raw) > MAX_BYTES:
                reason = "Изображение больше 4 МиБ"
                continue
            buf = QBuffer()
            buf.setData(QByteArray(raw))
            buf.open(QIODevice.ReadOnly)
            reader = QImageReader(buf)
            size = reader.size()
            if (bytes(reader.format()) not in (b"png", b"jpeg", b"webp")
                    or size.isEmpty() or size.width() * size.height() > 32000000):
                reason = "Ошибка формата изображения"
                continue
            if upscale or size.width()>bounds.width() or size.height()>bounds.height():
                reader.setScaledSize(size.scaled(bounds, Qt.KeepAspectRatio))
            image = reader.read()
            if not image.isNull():
                image.setDevicePixelRatio(ratio)
                return image, ""
            reason = "Ошибка формата изображения"
        except (OSError, RuntimeError, ValueError):
            reason = "Нет доступа к изображению"
    return None, reason


def publication_cover(original: QImage | None, target: str, title: str = '') -> QImage | None:
    missing = original is None or original.isNull()
    if missing and not title:
        return None
    image = QImage(1440,810,QImage.Format_RGB32)
    image.fill(QColor('#38475e'))
    painter = QPainter(image)
    try:
        if target=='russian':
            for i,color in enumerate(('#ffffff','#0039a6','#d52b1e')):
                painter.fillRect(0,i*270,1440,270,QColor(color))
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        painter.setRenderHint(QPainter.Antialiasing)
        if missing:
            gradient = QLinearGradient(150,160,1290,730)
            gradient.setColorAt(0,QColor('#191c2d'))
            gradient.setColorAt(1,QColor('#35404a'))
            painter.setPen(Qt.NoPen)
            painter.setBrush(gradient)
            painter.drawRoundedRect(QRectF(144,144,1152,590),32,32)
            painter.fillRect(636,256,168,6,QColor('#dfb877'))
            painter.setPen(QColor('#fffaf1'))
            font = QFont('Segoe UI',weight=QFont.DemiBold)
            bounds = QRectF(210,290,1020,350)
            flags = Qt.AlignCenter | Qt.TextWrapAnywhere
            title = ' '.join(title.split())[:160]
            for pixels in range(108,31,-4):
                font.setPixelSize(pixels)
                painter.setFont(font)
                if painter.boundingRect(bounds,flags,title).height() <= bounds.height():
                    break
            painter.drawText(bounds,flags,title)
        else:
            size = original.size().scaled(1152,618,Qt.KeepAspectRatio)
            rect = QRectF((1440-size.width())/2,126+(640-size.height())/2,size.width(),size.height())
            painter.drawImage(rect,original)
        painter.setPen(Qt.NoPen)
        svg = Path(__file__).with_name('rqke-weave.svg').read_bytes()
        if target=='russian':
            svg = svg.replace(b'#fff',b'#171c34')
        logo = QSvgRenderer(QByteArray(svg))
        logo.render(painter,QRectF(658,0,124,124))
    finally:
        painter.end()
    return image


def png_bytes(image: QImage) -> bytes:
    buffer = QBuffer()
    buffer.open(QIODevice.WriteOnly)
    if not image.save(buffer,'PNG'):
        raise ValueError('Не удалось записать обложку')
    return bytes(buffer.data())
