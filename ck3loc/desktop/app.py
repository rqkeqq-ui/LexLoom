"""Точка входа GUI."""

from __future__ import annotations

import sys
import traceback


def _excepthook(exc_type, exc, tb):
    """Показывать пользователю понятное окно вместо тихого падения."""
    from PySide6.QtWidgets import QMessageBox

    text = "".join(traceback.format_exception(exc_type, exc, tb))
    try:
        from ck3loc.core.db import data_dir

        log = data_dir() / "error.log"
        with log.open("a", encoding="utf-8") as f:
            f.write(text + "\n")
        hint = f"\n\nПодробности записаны в {log}"
    except Exception:  # noqa: BLE001
        hint = ""
    QMessageBox.critical(
        None, "Ошибка",
        f"Произошла ошибка:\n\n{exc}{hint}\n\n"
        f"Приложение продолжит работу, но действие могло не выполниться.",
    )


def create_window():
    from ck3loc.desktop.workbench import Workbench

    return Workbench()


def startup_failure(exc: Exception) -> None:
    from PySide6.QtWidgets import QApplication, QMessageBox
    from ck3loc.core.db import data_dir

    app = QApplication.instance() or QApplication(sys.argv)
    hint = ""
    try:
        path = data_dir() / "startup-error.log"
        path.write_text("".join(traceback.format_exception(exc)), encoding="utf-8")
        hint = f"\n\n{path}"
    except OSError:
        pass
    if "--smoke-test" in sys.argv:
        return
    QMessageBox.critical(None, "LexLoom", f"Не удалось открыть LexLoom.\n\n{exc}\n\n"
                         "Проверьте доступ к папке данных и совместимость версии базы. "
                         "Сохраните исходные файлы базы перед восстановлением из копии." + hint)


def main() -> int:
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    from ck3loc.core import settings

    from ck3loc.core.i18n import DEFAULT_UI_LANG, set_language

    app = QApplication(sys.argv)
    app.setApplicationName("LexLoom")
    app.setOrganizationName("ck3loc")
    sys.excepthook = _excepthook

    set_language(settings.get("ui_lang") or DEFAULT_UI_LANG)
    smoke_test = "--smoke-test" in sys.argv
    from ck3loc.desktop.theme import stylesheet

    app.setStyleSheet(stylesheet(settings.get("theme") or "dark"))
    if not settings.get("ui_lang") or smoke_test:
        from .welcome import Welcome

        wizard = Welcome()
        if smoke_test:
            QTimer.singleShot(100, wizard.accept)
        if not wizard.exec():
            return 0
        wizard.deleteLater()

    win = create_window()
    win.show()
    if smoke_test:
        if "--library" not in sys.argv:
            _smoke_imports()
        QTimer.singleShot(1000, win.close)
    else:
        from ck3loc.desktop.community_prompt import show_community_prompt
        from ck3loc.desktop.update_prompt import UpdateController

        win.updates = UpdateController(win)
        app.aboutToQuit.connect(win.updates.shutdown)

        def startup():
            show_community_prompt(win)
            if win.isVisible() and settings.get("check_updates_on_start"):
                win.updates.check()

        QTimer.singleShot(0, startup)
    return app.exec()


def _smoke_imports() -> None:
    """Собранный бинарник должен содержать модули, которые грузятся лениво."""
    if getattr(sys, "frozen", False):
        from ck3loc.app.operations import check_connection

        check_connection("ck3")
    import aiosteampy  # noqa: F401
    import qrcode  # noqa: F401
    import filelock  # noqa: F401
    import httpx  # noqa: F401
    import jwt
    from cryptography.hazmat.primitives.asymmetric import rsa  # noqa: F401

    import ck3loc.desktop.batch_dialog  # noqa: F401
    import ck3loc.desktop.history_dialog  # noqa: F401
    import ck3loc.desktop.review_dialog  # noqa: F401
    import ck3loc.providers.chatgpt  # noqa: F401
    from ck3loc.core import db
    from ck3loc.core.exchange import FORMATS
    from ck3loc.core.jobs import recover_interrupted

    from ck3loc.providers.web_free import WEB_FREE_PROVIDERS, _library

    assert FORMATS == {"jsonl", "xliff", "yml"}
    assert jwt.algorithms.has_crypto
    # Бесплатные веб-переводчики грузятся только при переводе — проверяем, что библиотека в сборке.
    pool = set(_library().translators_pool)
    assert all(p.engine in pool for p in WEB_FREE_PROVIDERS), pool
    conn = db.connect()
    try:
        recover_interrupted(conn)
    finally:
        conn.close()
