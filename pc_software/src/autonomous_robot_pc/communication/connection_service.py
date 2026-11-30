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
    ) -> None:
        super().__init__()
        self.host = host
        self.token = token
        self.request = request
        self.completed = completed

    def run(self) -> None:
        try:
            with PiHttpClient(self.host, PI_API_PORT, self.token) as client:
                reply = self.request(client)
        except PiError as error:
            self.completed.emit(None, error)
        except Exception as error:
            self.completed.emit(None, PiError("unexpected", repr(error)))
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
        self._completed.connect(self._finish, QtCore.Qt.ConnectionType.QueuedConnection)

    def submit(
        self, operation: str, host: str, token: str, request: Callable[[PiHttpClient], PiReply]
    ) -> bool:
        if self._active is not None:
            return False
        self._active = (operation, host)
        self.busy_changed.emit(True)
        self._pool.start(_Worker(host, token, request, self._completed))
        return True

    @QtCore.Slot(object, object)
    def _finish(self, reply: PiReply | None, error: PiError | None) -> None:
        assert self._active is not None
        operation, host = self._active
        self._active = None
        self.busy_changed.emit(False)
        self.finished.emit(operation, host, reply, error)

    def shutdown(self) -> None:
        self._pool.waitForDone(4000)
