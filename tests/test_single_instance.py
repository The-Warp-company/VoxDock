from __future__ import annotations

import time
import uuid

from PySide6.QtCore import QCoreApplication

from whisper_widget.single_instance import SingleInstanceGuard


def test_single_instance_guard_notifies_existing_instance():
    app = QCoreApplication.instance() or QCoreApplication([])
    name = f"VoxDock.Test.{uuid.uuid4()}"
    first = SingleInstanceGuard(name)
    activated: list[bool] = []
    first.activated.connect(lambda: activated.append(True))

    try:
        assert first.acquire()

        second = SingleInstanceGuard(name)
        assert not second.acquire()

        deadline = time.monotonic() + 1.0
        while not activated and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.01)

        assert activated == [True]
    finally:
        first.release()
