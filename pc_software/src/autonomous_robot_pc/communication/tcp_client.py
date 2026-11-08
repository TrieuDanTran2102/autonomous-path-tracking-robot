"""Unimplemented PC transport placeholder; the PC-to-Pi API is not finalized."""


class RobotTcpClient:
    """TODO: add reconnect, send queue, frame parser and timeout reporting."""

    def connect(self, host: str, port: int) -> None:
        del host, port
        raise NotImplementedError

    def close(self) -> None:
        raise NotImplementedError
