"""One isolated read-only Steamworks session per CK3 search queue."""
from __future__ import annotations

import json
from pathlib import Path
from queue import Empty, Queue
import subprocess
from tempfile import TemporaryDirectory
from threading import Event, Lock, Thread, Timer, main_thread

from . import steam_ugc as ugc


def subscriptions() -> list[str]:
    worker = _Worker()
    try:
        return worker(None)
    finally:
        worker.close()


class Catalog:
    def __init__(self) -> None:
        self.worker = None
        self.lock = Lock()
        self.closed = False

    def __call__(self, title: str) -> list[dict]:
        with self.lock:
            if self.closed:
                raise OSError('Closed Steamworks search')
            if not self.worker:
                self.worker = _Worker()
            worker = self.worker
        return worker(title)

    def close(self, *, permanent=True) -> None:
        with self.lock:
            self.closed |= permanent
            if self.worker:
                self.worker.close()
                self.worker = None


class _Worker:
    def __init__(self) -> None:
        self.requests = Queue()
        self.closed = Event()
        self.thread = None

    def close(self) -> None:
        self.closed.set()
        self.requests.put(None)

    def __call__(self, title: str | None) -> list[dict] | list[str]:
        if self.closed.is_set():
            raise OSError('Closed Steamworks search')
        if not self.thread:
            self.thread = Thread(target=self._serve, name='Workshop search', daemon=False)
            self.thread.start()
        reply = Queue()
        self.requests.put((title, reply))
        while not self.closed.is_set():
            try:
                rows = reply.get(timeout=0.1)
                if rows == 84:
                    raise ugc.native.SearchLimited
                return rows
            except Empty:
                pass
        raise OSError('Steamworks unavailable')

    def _serve(self) -> None:
        try:
            if not ugc.available():
                return
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Software\Valve\Steam\ActiveProcess') as key:
                user = winreg.QueryValueEx(key, 'ActiveUser')[0]
            if not user:
                return
            config = dict(directory=str(ugc._binaries()), owner=str(76561197960265728 + user))
            with TemporaryDirectory(prefix='lexloom-search-') as tmp:
                Path(tmp, 'steam_appid.txt').write_text(ugc.native.APP, encoding='ascii')
                cmd = ugc.worker_command(search=True)
                with subprocess.Popen(cmd, cwd=tmp, env=ugc._environment(tmp),
                                      stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                      stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW) as proc:
                    try:
                        self._loop(proc, config)
                    finally:
                        try:
                            proc.stdin.close()
                        except OSError:
                            proc.kill()
                        try:
                            proc.wait(timeout=2)
                        except subprocess.TimeoutExpired:
                            proc.kill()
        except (OSError, ValueError, ImportError):
            pass
        finally:
            self.closed.set()

    def _loop(self, proc, config: dict) -> None:
        proc.stdin.write(json.dumps(config).encode() + b'\n')
        timeout = 40  # Includes signature verification and client startup.
        while not self.closed.is_set():
            try:
                task = self.requests.get(timeout=1)
            except Empty:
                if not main_thread().is_alive():
                    return
                continue
            if task is None:
                return
            title, reply = task
            watchdog = Timer(timeout, proc.kill)
            watchdog.start()
            try:
                proc.stdin.write(json.dumps(title).encode() + b'\n')
                proc.stdin.flush()
                for line in proc.stdout:
                    if line.startswith(b'LEXLOOM:'):
                        rows = json.loads(line[8:])
                        if rows != 84 and not isinstance(rows, list):
                            return
                        reply.put(rows)
                        break
                else:
                    return
            finally:
                watchdog.cancel()
            timeout = 18
