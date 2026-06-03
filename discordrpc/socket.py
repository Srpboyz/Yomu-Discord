from PyQt6.QtCore import QEventLoop, QObject, QTimer
from PyQt6.QtNetwork import QLocalSocket


class Socket(QLocalSocket):
    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self.setOpenMode(QLocalSocket.OpenModeFlag.ReadWrite)

    def waitForConnected(self, msecs: int = 0) -> None:
        if self.state() != Socket.LocalSocketState.ConnectingState:
            return

        loop = QEventLoop(self)
        self.connected.connect(loop.exit)
        if msecs > 0:
            QTimer.singleShot(msecs, loop.exit)
        loop.exec()
        loop.deleteLater()

    def waitForDisconnected(self, msecs: int = 0) -> None:
        if self.state() != Socket.LocalSocketState.ClosingState:
            return

        loop = QEventLoop(self)
        self.disconnected.connect(loop.exit)
        if msecs > 0:
            QTimer.singleShot(msecs, loop.exit)
        loop.exec()
        loop.deleteLater()

    def waitForReadyRead(self, msecs: int = 0) -> None:
        if not self.bytesAvailable():
            return

        loop = QEventLoop(self)
        self.readyRead.connect(loop.exit)
        if msecs > 0:
            QTimer.singleShot(msecs, loop.exit)
        loop.exec()
        loop.deleteLater()

    def waitForBytesWritten(self, msecs: int = 0) -> None:
        if not self.bytesToWrite():
            return

        loop = QEventLoop(self)
        self.bytesWritten.connect(loop.exit)
        if msecs > 0:
            QTimer.singleShot(msecs, loop.exit)
        loop.exec()
        loop.deleteLater()
