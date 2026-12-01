"""Run dashboard HTTP operations serially outside the GUI thread."""

from __future__ import annotations

from collections.abc import Callable

from PySide6 import QtCore

from autonomous_robot_pc.communication.http_client import PiError, PiHttpClient, PiReply

PI_API_PORT = 8000


class _Worker(QtCore.QRunnable):
    def __init__(
        self,
        host: str,
        token: str,
        request: Callable[[PiHttpClient], PiReply],
        completed: QtCore.SignalInstance,
        transport: Callable | None,
    ) -> None:
        super().__init__()
        self.host = host
        self.token = token
        self.request = request
        self.completed = completed
        self.transport = transport

    def run(self) -> None:
        try:
            host, token = self.host, self.token
            if self.transport is not None:
                host = "127.0.0.1"
            with PiHttpClient(host, PI_API_PORT, token, transport=self.transport) as client:
                reply = self.request(client)
        except PiError as error:
            self.completed.emit(None, error)
        except Exception:
            self.completed.emit(None, PiError("unexpected"))
        else:
            self.completed.emit(reply, None)


class ConnectionService(QtCore.QObject):
    busy_changed = QtCore.Signal(bool)
    finished = QtCore.Signal(str, str, object, object)
    _completed = QtCore.Signal(object, object)

    def __init__(self, parent: QtCore.QObject | None = None) -> None:
        super().__init__(parent)
        self._pool = QtCore.QThreadPool(self)
        self._pool.setMaxThreadCount(1)
        self._active: tuple[str, str] | None = None
        self.transport: Callable | None = None
        self._active_transport: Callable | None = None
        self._completed.connect(self._finish, QtCore.Qt.ConnectionType.QueuedConnection)

    def submit(
        self, operation: str, host: str, token: str, request: Callable[[PiHttpClient], PiReply]
    ) -> bool:
        if self._active is not None:
            return False
        self._active = (operation, host)
        self._active_transport = self.transport
        self.busy_changed.emit(True)
        self._pool.start(_Worker(host, token, request, self._completed, self._active_transport))
        return True

    @QtCore.Slot(object, object)
    def _finish(self, reply: PiReply | None, error: PiError | None) -> None:
        assert self._active is not None
        operation, host = self._active
        same_transport = self.transport is self._active_transport
        self._active = None
        self._active_transport = None
        self.busy_changed.emit(False)
        if same_transport:
            self.finished.emit(operation, host, reply, error)

    def shutdown(self) -> None:
        self._pool.waitForDone(4000)
