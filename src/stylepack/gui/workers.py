"""Background Qt worker runner so CV and network calls never block the UI thread."""

from __future__ import annotations

import traceback
from typing import Any, Callable

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal


class WorkerSignals(QObject):
    result = Signal(object)
    error = Signal(str)
    finished = Signal()


class FunctionWorker(QRunnable):
    """Generic QRunnable executing a Python callable on Qt's global thread pool."""

    def __init__(self, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> None:
        super().__init__()
        self.fn = fn
        self.args = args
        self.kwargs = kwargs
        self.signals = WorkerSignals()

    def run(self) -> None:
        try:
            res = self.fn(*self.args, **self.kwargs)
        except Exception as exc:
            detail = f"{exc}\n{traceback.format_exc(limit=3)}"
            self.signals.error.emit(detail)
        else:
            self.signals.result.emit(res)
        finally:
            self.signals.finished.emit()


def run_in_background(
    fn: Callable[..., Any],
    on_result: Callable[[Any], None],
    on_error: Callable[[str], None],
    on_finished: Callable[[], None] | None = None,
    *args: Any,
    **kwargs: Any,
) -> FunctionWorker:
    worker = FunctionWorker(fn, *args, **kwargs)
    worker.signals.result.connect(on_result)
    worker.signals.error.connect(on_error)
    if on_finished is not None:
        worker.signals.finished.connect(on_finished)
    QThreadPool.globalInstance().start(worker)
    return worker
