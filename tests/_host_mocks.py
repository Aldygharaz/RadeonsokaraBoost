"""
tests/_host_mocks.py
Centralized host-mutating subprocess mocking harness for unit tests (R34-02).
Provides HostMocks context manager to intercept run_silent and run_powershell_silent,
recording all invocations without touching host PC.
"""

from unittest.mock import patch
import subprocess


class HostMocks:
    """Mock default untuk semua jalur yang mengubah PC. Catat panggilannya."""
    def __init__(self, returncode: int = 0, stdout: str = "", stderr: str = ""):
        self.proc = subprocess.CompletedProcess(args=[], returncode=returncode, stdout=stdout, stderr=stderr)
        self.calls = []

        def _mock_silent(cmd, *a, **k):
            self.calls.append(("run_silent", cmd, a, k))
            return self.proc

        def _mock_ps_silent(cmd, *a, **k):
            self.calls.append(("run_powershell_silent", cmd, a, k))
            return self.proc

        self._p = [
            patch("core.safe_exec.run_silent", side_effect=_mock_silent),
            patch("core.safe_exec.run_powershell_silent", side_effect=_mock_ps_silent),
        ]
        self.mocks = []

    def __enter__(self):
        self.mocks = [p.start() for p in self._p]
        return self

    def __exit__(self, *args):
        for p in self._p:
            p.stop()
