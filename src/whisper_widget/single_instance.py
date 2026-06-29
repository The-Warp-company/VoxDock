from __future__ import annotations

import ctypes
import sys
import time
from ctypes import wintypes

from PySide6.QtCore import QObject, QIODevice, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket


DEFAULT_INSTANCE_NAME = "VoxDock.SingleInstance.v1"
ERROR_ALREADY_EXISTS = 183


if sys.platform == "win32":
    _KERNEL32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _KERNEL32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
    _KERNEL32.CreateMutexW.restype = wintypes.HANDLE
    _KERNEL32.CloseHandle.argtypes = [wintypes.HANDLE]
    _KERNEL32.CloseHandle.restype = wintypes.BOOL
else:
    _KERNEL32 = None


class SingleInstanceGuard(QObject):
    activated = Signal()

    def __init__(self, name: str = DEFAULT_INSTANCE_NAME, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.name = name
        self._server: QLocalServer | None = None
        self._clients: list[QLocalSocket] = []
        self._mutex_handle: int | None = None
        self._mutex_name = f"Local\\{name}.Mutex"

    def acquire(self) -> bool:
        if self._notify_existing_instance():
            return False

        if not self._acquire_mutex():
            self._notify_existing_instance_with_retries()
            return False

        server = QLocalServer(self)
        if not server.listen(self.name):
            QLocalServer.removeServer(self.name)
            if not server.listen(self.name):
                return True

        server.newConnection.connect(self._handle_new_connection)
        self._server = server
        return True

    def release(self) -> None:
        if self._server is not None:
            self._server.close()
            self._server.deleteLater()
            self._server = None
            QLocalServer.removeServer(self.name)
        self._release_mutex()

    def _acquire_mutex(self) -> bool:
        if _KERNEL32 is None:
            return True
        handle = _KERNEL32.CreateMutexW(None, False, self._mutex_name)
        last_error = ctypes.get_last_error()
        if not handle:
            return False
        if last_error == ERROR_ALREADY_EXISTS:
            _KERNEL32.CloseHandle(handle)
            return False
        self._mutex_handle = handle
        return True

    def _release_mutex(self) -> None:
        if self._mutex_handle is None or _KERNEL32 is None:
            self._mutex_handle = None
            return
        _KERNEL32.CloseHandle(self._mutex_handle)
        self._mutex_handle = None

    def _notify_existing_instance_with_retries(self) -> None:
        for timeout_ms in (250, 500, 1000):
            if self._notify_existing_instance(timeout_ms=timeout_ms):
                return
            time.sleep(0.1)

    def _notify_existing_instance(self, timeout_ms: int = 250) -> bool:
        socket = QLocalSocket(self)
        socket.connectToServer(self.name, QIODevice.OpenModeFlag.WriteOnly)
        if not socket.waitForConnected(timeout_ms):
            socket.deleteLater()
            return False

        socket.write(b"show\n")
        socket.flush()
        socket.waitForBytesWritten(500)
        socket.disconnectFromServer()
        socket.deleteLater()
        return True

    def _handle_new_connection(self) -> None:
        if self._server is None:
            return
        while self._server.hasPendingConnections():
            client = self._server.nextPendingConnection()
            if client is None:
                continue
            self._clients.append(client)
            client.readyRead.connect(client.readAll)
            client.disconnected.connect(lambda client=client: self._discard_client(client))
            client.disconnected.connect(client.deleteLater)
            client.write(b"ok\n")
            client.flush()
            client.disconnectFromServer()
            self.activated.emit()

    def _discard_client(self, client: QLocalSocket) -> None:
        if client in self._clients:
            self._clients.remove(client)
