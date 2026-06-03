from __future__ import annotations

from enum import auto, IntEnum
from logging import getLogger
from typing import Final, TYPE_CHECKING
import json
import struct
import sys
import time

from PyQt6.QtCore import pyqtSignal, QSignalBlocker, Qt
from PyQt6.QtWidgets import QCheckBox, QPushButton, QVBoxLayout, QWidget

from yomu.core.app import YomuApp
from yomu.extension import *

from yomu.ui.downloads import Downloads
from yomu.ui.library import Library
from yomu.ui.mangacard import MangaCard
from yomu.ui.reader import Reader
from yomu.ui.sourcelist import SourceList
from yomu.ui.sourcepage import SourcePage

from .socket import Socket

if TYPE_CHECKING:
    from yomu.core.models import Chapter
    from yomu.ui import ReaderWindow

logger = getLogger(__name__)


APPLICATION_ID: Final = 1264273123092729948
START_TIME: Final = int(time.time())


class Status(IntEnum):
    DISCONNECTED = auto()
    CONNECTING = auto()
    CONNECTED = auto()
    READY = auto()
    PAUSED = auto()


class DiscordRPC(YomuExtension):
    Status = Status

    state_changed = pyqtSignal(Status)

    def __init__(self, app: YomuApp, *args, **kwargs) -> None:
        super().__init__(app, *args, **kwargs)
        self._socket = Socket(self)
        self._status = Status.DISCONNECTED

        self._socket.errorOccurred.connect(self._error_occured)
        self._socket.readyRead.connect(self._read_data)
        self._socket.stateChanged.connect(self._socket_state_changed)

        app.aboutToStart.connect(self.connect_to_server)
        app.aboutToQuit.connect(self.disconnect_from_server)
        app.window_created.connect(self._connect_window)
        app.window_closed.connect(self._window_closed)
        for window in app.windows:
            self._connect_window(window)

    @property
    def pid(self) -> int:
        return self.app.applicationPid()

    @property
    def window(self) -> ReaderWindow:
        return self.app.window

    @property
    def status(self) -> Status:
        return self._status

    @status.setter
    def status(self, status: Status) -> None:
        self._status = status
        if status == Status.READY:
            self._page_changed(self.window.current_widget)
        elif status == Status.PAUSED:
            self.clear_activity()
        self.state_changed.emit(status)

    def _connect_window(self, window: ReaderWindow) -> None:
        window.current_widget_changed.connect(self._page_changed)
        window.reader.chapter_changed.connect(self._chapter_changed)
        self._page_changed(window.current_widget)

    def _window_closed(self) -> None:
        if (window := self.window) is not None:
            self._page_changed(window.current_widget)

    def _error_occured(self, error: Socket.LocalSocketError):
        logger.error(
            f"Failed to connect to Discord RPC Socket {error.name} - {self._socket.errorString()}"
        )

    def _socket_state_changed(self, state: Socket.LocalSocketState) -> None:
        if state == Socket.LocalSocketState.UnconnectedState:
            self.status = Status.DISCONNECTED
        elif self.status == Socket.LocalSocketState.ConnectingState:
            self.status = Status.CONNECTING
        elif state == Socket.LocalSocketState.ConnectedState:
            self.status = Status.CONNECTED
            self._write_data(0, {"v": 1, "client_id": str(APPLICATION_ID)})

    def _page_changed(self, widget) -> None:
        if isinstance(widget, Library):
            return self.update_activity(state="Library", details="Browsing")

        if isinstance(widget, SourceList):
            return self.update_activity(state="Source List", details="Selecting Source")

        if isinstance(widget, SourcePage):
            return self.update_activity(state=widget.source.name, details="Browsing")

        if isinstance(widget, MangaCard):
            return self.update_activity(
                state=widget.manga.title, details="Selecting a Chapter"
            )

        if isinstance(widget, Reader):
            chapter = widget.chapter
            return self.update_activity(
                state=chapter.manga.title, details=f"Reading {chapter.title}"
            )

        if isinstance(widget, Downloads):
            return self.update_activity(state="Downloads", details="Managing Downloads")

    def _chapter_changed(self, chapter: Chapter):
        self.update_activity(
            state=chapter.manga.title, details=f"Reading {chapter.title}"
        )

    @pyqtSlot(logger)
    def _read_data(self) -> None:
        preamble = self._socket.read(8)
        _, length = struct.unpack("<ii", preamble)
        data = json.loads(self._socket.read(length))

        if self.status == Status.CONNECTED:
            if "code" in data and data["message"] == "Invalid Client ID":
                return self._socket.disconnectFromServer()
            if data["cmd"] == "DISPATCH" and data["evt"] == "READY":
                self.status = Status.READY

    def _write_data(self, op: int, data: dict) -> None:
        """Send data to the ipc"""
        payload = json.dumps(data)
        packedData = struct.pack("<II", op, len(payload)) + payload.encode("utf-8")
        self._socket.write(packedData)

    def connect_to_server(self) -> None:
        """Overides to set a default server to connect to"""
        if self.status == Status.DISCONNECTED:
            name = (
                "discord-ipc-0"
                if sys.platform == "win32"
                else "/run/user/1000/discord-ipc-0"
            )
            self._socket.connectToServer(name, Socket.OpenModeFlag.ReadWrite)

    def disconnect_from_server(self) -> None:
        """Overides to send the shut down data"""
        if self.status != Status.DISCONNECTED:
            self._write_data(2, {"v": 1, "client_id": str(APPLICATION_ID)})
            self._socket.waitForBytesWritten(1000)
            self._socket.disconnectFromServer()

    def reconnect_to_server(self) -> None:
        if self.status != Status.DISCONNECTED:
            self.disconnect_from_server()
            self._socket.waitForDisconnected()
        self.connect_to_server()

    def change_pause_state(self) -> None:
        if self.status == Status.READY:
            self.status = Status.PAUSED
        elif self.status == Status.PAUSED:
            self.status = Status.READY

    def update_activity(self, *, state: str, details: str) -> None:
        if self.status != Status.READY:
            return

        payload = {
            "cmd": "SET_ACTIVITY",
            "args": {
                "pid": self.pid,
                "activity": {
                    "state": state,
                    "details": details,
                    "timestamps": {"start": START_TIME},
                    "assets": {"large_image": "editor"},
                },
            },
            "nonce": f"{time.time():.20f}",
        }
        self._write_data(1, payload)

    def clear_activity(self) -> None:
        """Clears the rpc"""
        payload = {
            "cmd": "SET_ACTIVITY",
            "args": {"pid": self.pid},
            "nonce": f"{time.time():.20f}",
        }
        self._write_data(1, payload)

    def settings_widget(self) -> QWidget | None:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        layout.setContentsMargins(0, 0, 0, 0)

        check_state = (
            Qt.CheckState.Checked
            if self.status == Status.PAUSED
            else Qt.CheckState.Unchecked
        )
        checkbox = CheckBox("Pause RPC", widget)
        checkbox.checkStateChanged.connect(self.change_pause_state)
        checkbox.setCheckState(check_state)

        button = QPushButton("Reconnect", widget)
        button.clicked.connect(checkbox.clear)
        button.clicked.connect(self.reconnect_to_server)

        layout.addWidget(checkbox)
        layout.addWidget(button)
        widget.setLayout(layout)
        return widget

    unload = disconnect_from_server


class CheckBox(QCheckBox):
    def clear(self) -> None:
        with QSignalBlocker(self):
            self.setChecked(False)
