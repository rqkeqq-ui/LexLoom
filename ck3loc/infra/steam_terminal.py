"""Private Windows console. No command shell, console log or listening socket."""
from __future__ import annotations

import ctypes as c
from ctypes import wintypes as w
import os
from pathlib import Path
from queue import Empty, Queue
import subprocess
from threading import Thread


class _Startup(c.Structure):
    _fields_ = [('size', w.DWORD), ('reserved', w.LPWSTR), ('desktop', w.LPWSTR),
                ('title', w.LPWSTR), ('geometry', w.DWORD * 7), ('flags', w.DWORD),
                ('show', w.WORD), ('length', w.WORD), ('buffer', c.c_void_p),
                ('input', w.HANDLE), ('output', w.HANDLE), ('error', w.HANDLE),
                ('attributes', c.c_void_p)]


class _Process(c.Structure):
    _fields_ = [('process', w.HANDLE), ('thread', w.HANDLE),
                ('pid', w.DWORD), ('tid', w.DWORD)]


class Terminal:
    """One ConPTY client. Its worker owns all writes, a separate reader drains output."""
    def __init__(self, exe: Path, args: list[str]):
        if os.name != 'nt' or not hasattr(c.windll.kernel32, 'CreatePseudoConsole'):
            raise OSError('Для встроенного входа нужна Windows 10 1809 или новее')
        import msvcrt
        self.queue = Queue()
        self.process = None
        self.console = w.HANDLE()
        self.writer = None
        self.k = k = c.WinDLL('kernel32', use_last_error=True)
        k.CreatePseudoConsole.argtypes = [w.DWORD,w.HANDLE,w.HANDLE,w.DWORD,c.POINTER(w.HANDLE)]
        k.ClosePseudoConsole.argtypes = [w.HANDLE]
        k.CloseHandle.argtypes = [w.HANDLE]
        k.WaitForSingleObject.argtypes = [w.HANDLE,w.DWORD]
        k.InitializeProcThreadAttributeList.argtypes = [c.c_void_p,w.DWORD,w.DWORD,c.POINTER(c.c_size_t)]
        k.UpdateProcThreadAttribute.argtypes = [c.c_void_p,w.DWORD,c.c_size_t,c.c_void_p,
                                                c.c_size_t,c.c_void_p,c.c_void_p]
        k.DeleteProcThreadAttributeList.argtypes = [c.c_void_p]
        k.CreateProcessW.argtypes = [w.LPCWSTR,w.LPWSTR,c.c_void_p,c.c_void_p,w.BOOL,w.DWORD,
                                     c.c_void_p,w.LPCWSTR,c.POINTER(_Startup),c.POINTER(_Process)]
        incoming, self.writer = os.pipe()
        reader, outgoing = os.pipe()
        try:
            hr = k.CreatePseudoConsole(240 | (48 << 16), msvcrt.get_osfhandle(incoming),
                                       msvcrt.get_osfhandle(outgoing), 0, c.byref(self.console))
            if hr:
                raise OSError('Не удалось создать терминал SteamCMD')
            Thread(target=self._read, args=(reader,), daemon=True).start()
            reader = None
            self._spawn(exe, args)
        except Exception:
            self.close()
            raise
        finally:
            os.close(incoming)
            os.close(outgoing)
            if reader is not None:
                os.close(reader)

    def _spawn(self, exe: Path, args: list[str]) -> None:
        k = self.k
        size = c.c_size_t()
        k.InitializeProcThreadAttributeList(None,1,0,c.byref(size))
        attrs = c.create_string_buffer(size.value)
        if not k.InitializeProcThreadAttributeList(attrs,1,0,c.byref(size)):
            raise c.WinError(c.get_last_error())
        try:
            if not k.UpdateProcThreadAttribute(attrs,0,0x00020016,self.console,c.sizeof(w.HANDLE),None,None):
                raise c.WinError(c.get_last_error())
            # Do not inherit the parent's redirected handles (including unittest logs).
            si = _Startup(size=c.sizeof(_Startup),attributes=c.addressof(attrs),
                          flags=0x100, input=-1, output=-1, error=-1)
            pi = _Process()
            command = c.create_unicode_buffer(subprocess.list2cmdline([str(exe),*args]))
            if not k.CreateProcessW(str(exe),command,None,None,False,0x00080000,None,
                                    str(exe.parent),c.byref(si),c.byref(pi)):
                raise c.WinError(c.get_last_error())
            self.process = pi.process
            k.CloseHandle(pi.thread)
        finally:
            k.DeleteProcThreadAttributeList(attrs)

    def _read(self, fd: int) -> None:
        try:
            with os.fdopen(fd,'rb',buffering=0) as stream:
                while data := stream.read(4096):
                    self.queue.put(data.decode('utf8','replace'))
        except OSError:
            pass

    def read(self, timeout: float) -> str:
        try:
            return self.queue.get(timeout=timeout)
        except Empty:
            return ''

    def alive(self) -> bool:
        return bool(self.process and self.k.WaitForSingleObject(self.process,0)==258)

    def write(self, text: str) -> None:
        if not self.alive():
            raise OSError('SteamCMD завершил работу')
        data = text.encode('utf8')
        if os.write(self.writer,data) != len(data):
            raise OSError('Сбой ввода SteamCMD')

    def close(self) -> None:
        if self.writer is not None:
            os.close(self.writer)
            self.writer = None
        if self.console.value:
            self.k.ClosePseudoConsole(self.console)
            self.console = w.HANDLE()
        if self.process:
            self.k.CloseHandle(self.process)
            self.process = None

    def __enter__(self) -> Terminal:
        return self

    def __exit__(self, *exc) -> None:
        self.close()
