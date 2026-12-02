"""
core/pacer_dispatch.py
Asynchronous Single-Job Dispatcher for Frame Pacer apply/disable operations.
Prevents GUI freezes (up to 11s) by decoupling UI actions from synchronous I/O,
RTSS runtime provisioning, and _ROUTER_LOCK recovery waits (R20-P1-01).
"""

import os
import sys
import queue
import threading
import logging
from typing import Optional, Callable, Dict, Any

logger = logging.getLogger("core.pacer_dispatch")


class PacerJob:
    def __init__(
        self,
        action: str,
        target_fps: int = 0,
        kwargs: Optional[Dict[str, Any]] = None,
        callback: Optional[Callable[[Dict[str, Any]], None]] = None,
    ):
        self.action = action  # "apply" or "disable"
        self.target_fps = target_fps
        self.kwargs = kwargs or {}
        self.callback = callback


try:
    from PyQt6.QtCore import QObject, pyqtSignal, Qt

    class _PacerCallbackBridge(QObject):
        deliver = pyqtSignal(object, object)  # (callback, result)

        def __init__(self, parent=None):
            super().__init__(parent)
            self.deliver.connect(self._run, Qt.ConnectionType.QueuedConnection)

        def _run(self, cb, res):
            try:
                cb(res)
            except Exception as e:
                logger.warning(f"Pacer callback execution error: {e}")
except Exception:
    _PacerCallbackBridge = None

_GLOBAL_BRIDGE = None
_BRIDGE_LOCK = threading.Lock()


def get_pacer_callback_bridge() -> Optional[Any]:
    global _GLOBAL_BRIDGE
    with _BRIDGE_LOCK:
        if _GLOBAL_BRIDGE is None and _PacerCallbackBridge is not None:
            try:
                from PyQt6.QtWidgets import QApplication
                from PyQt6.QtCore import QThread
                app = QApplication.instance()
                if app:
                    curr_thread = QThread.currentThread()
                    if curr_thread == app.thread():
                        _GLOBAL_BRIDGE = _PacerCallbackBridge()
                    else:
                        _GLOBAL_BRIDGE = _PacerCallbackBridge()
                        _GLOBAL_BRIDGE.moveToThread(app.thread())
            except Exception as e:
                logger.debug(f"Failed to initialize _PacerCallbackBridge: {e}")
        return _GLOBAL_BRIDGE


class PacerDispatcher:
    _instance: Optional["PacerDispatcher"] = None
    _lock = threading.Lock()

    def __init__(self):
        self._queue: queue.Queue = queue.Queue(maxsize=1)
        self._thread: Optional[threading.Thread] = None
        self._running = False
        self._busy = False
        self._busy_lock = threading.Lock()
        self._ensure_worker()

    @classmethod
    def get_instance(cls) -> "PacerDispatcher":
        with cls._lock:
            if cls._instance is None:
                cls._instance = PacerDispatcher()
        try:
            from PyQt6.QtWidgets import QApplication
            from PyQt6.QtCore import QThread
            app = QApplication.instance()
            if app and QThread.currentThread() == app.thread():
                get_pacer_callback_bridge()
        except Exception:
            pass
        return cls._instance

    def _ensure_worker(self) -> None:
        with self._busy_lock:
            if self._thread is None or not self._thread.is_alive():
                self._running = True
                while True:
                    try:
                        self._queue.get_nowait()
                        self._queue.task_done()
                    except queue.Empty:
                        break
                    except ValueError as e_v:
                        logger.debug(f"Ensure worker queue drain: {e_v}")
                        break
                self._thread = threading.Thread(
                    target=self._worker_loop,
                    name="PacerDispatchWorker",
                    daemon=True
                )
                self._thread.start()

    def _worker_loop(self) -> None:
        while self._running:
            try:
                job: Optional[PacerJob] = self._queue.get(timeout=0.5)
            except queue.Empty as e_empty:
                logger.debug(f"Queue get timeout: {e_empty}")
                continue

            if job is None:
                self._queue.task_done()
                if not self._running:
                    break
                continue

            with self._busy_lock:
                self._busy = True

            try:
                from core import frame_pacer
                res: Dict[str, Any] = {}
                with frame_pacer.pacer_caller("user"):
                    if job.action == "apply":
                        res = frame_pacer.apply_hot_pacing(target_fps=job.target_fps, **job.kwargs)
                    elif job.action == "disable":
                        res = frame_pacer.disable_frame_pacing(**job.kwargs)

                if job.callback:
                    self._dispatch_callback(job.callback, res)
            except Exception as e:
                logger.error(f"Error executing pacer job: {e}")
                if job.callback:
                    self._dispatch_callback(job.callback, {"success": False, "error": str(e)})
            finally:
                with self._busy_lock:
                    self._busy = False
                self._queue.task_done()

    def _dispatch_callback(self, callback: Callable, res: Dict[str, Any]) -> None:
        bridge = get_pacer_callback_bridge()
        if bridge is not None:
            try:
                bridge.deliver.emit(callback, res)
                return
            except Exception as e_emit:
                logger.debug(f"Bridge deliver emit failed: {e_emit}")
        # Fallback if Qt is not initialized or in non-Qt execution
        try:
            callback(res)
        except Exception as e_cb:
            logger.debug(f"Pacer dispatch callback error: {e_cb}")

    def submit_apply(
        self,
        target_fps: int,
        callback: Optional[Callable[[Dict[str, Any]], None]] = None,
        **kwargs
    ) -> None:
        """
        Submit an apply_hot_pacing job non-blocking (<5ms).
        If a pending job is already in queue, it is evicted and replaced by this latest job (coalescing).
        """
        self._ensure_worker()
        job = PacerJob("apply", target_fps=target_fps, kwargs=kwargs, callback=callback)
        while True:
            try:
                self._queue.put_nowait(job)
                break
            except queue.Full:
                try:
                    self._queue.get_nowait()
                    self._queue.task_done()
                except (queue.Empty, ValueError) as e_evict:
                    logger.debug(f"Apply job eviction: {e_evict}")

    def submit_disable(
        self,
        callback: Optional[Callable[[Dict[str, Any]], None]] = None,
        **kwargs
    ) -> None:
        """Submit a disable_frame_pacing job non-blocking."""
        self._ensure_worker()
        job = PacerJob("disable", kwargs=kwargs, callback=callback)
        while True:
            try:
                self._queue.put_nowait(job)
                break
            except queue.Full:
                try:
                    self._queue.get_nowait()
                    self._queue.task_done()
                except (queue.Empty, ValueError) as e_evict:
                    logger.debug(f"Disable job eviction: {e_evict}")

    def is_busy(self) -> bool:
        with self._busy_lock:
            return self._busy or not self._queue.empty()

    def wait_completion(self, timeout: float = 5.0) -> bool:
        """Wait until currently running and pending jobs finish."""
        import time
        app = None
        on_gui_thread = False
        try:
            from PyQt6.QtWidgets import QApplication
            from PyQt6.QtCore import QThread
            app = QApplication.instance()
            if app:
                on_gui_thread = (QThread.currentThread() == app.thread())
        except Exception as e_qt:
            logger.debug(f"Qt thread probe skipped: {e_qt}")

        start = time.monotonic()
        while (time.monotonic() - start) < timeout:
            if not self.is_busy():
                if on_gui_thread and app is not None:
                    try:
                        app.processEvents()
                    except Exception as e_ev:
                        logger.debug(f"processEvents flush failed: {e_ev}")
                return True
            if on_gui_thread and app is not None:
                try:
                    app.processEvents()
                except Exception as e_ev:
                    logger.debug(f"processEvents failed: {e_ev}")
            time.sleep(0.01)
        if on_gui_thread and app is not None:
            try:
                app.processEvents()
            except Exception as e_ev:
                logger.debug(f"processEvents final failed: {e_ev}")
        return not self.is_busy()

    def shutdown(self) -> None:
        self._running = False
        # Evict any queued job and unblock worker_loop immediately with sentinel
        while True:
            try:
                self._queue.get_nowait()
                self._queue.task_done()
            except queue.Empty:
                break
            except ValueError as e_v:
                logger.debug(f"Queue shutdown drain: {e_v}")
                break
        if self._thread and self._thread.is_alive():
            try:
                self._queue.put_nowait(None)
            except queue.Full as e_full:
                logger.debug(f"Queue shutdown wake skipped (full): {e_full}")
            self._thread.join(timeout=1.0)


PacerDispatcher._worker_loop.__pacer_kind__ = "user"
