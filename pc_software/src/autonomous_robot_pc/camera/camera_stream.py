"""Camera capture abstraction."""


class CameraStream:
    """TODO: own the OpenCV capture and timestamp every frame."""

    def start(self) -> None:
        raise NotImplementedError

    def stop(self) -> None:
        raise NotImplementedError
