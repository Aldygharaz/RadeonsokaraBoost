"""
tests/test_harness_subprocess_guard.py
Verification suite for R32-01 & R33-01 Subprocess, SafeExec, and Host Mutation Guard.
Enforces that dangerous mutating system commands (powercfg, sc, reg, bcdedit, cmd /c powercfg, etc.)
are strictly blocked during test suite execution unless explicitly mocked, and violations are tracked.
"""

import os
import sys
import subprocess
import unittest
from core import safe_exec
from tests import conftest_guard


class TestHarnessSubprocessGuard(unittest.TestCase):
    """R32-01 & R33-01: Guard verification preventing host mutation during tests."""

    def test_guarded_safe_exec_blocks_powercfg(self):
        """Positive: safe_exec.run_silent with powercfg must raise RuntimeError in test environment."""
        with conftest_guard.expect_block():
            with self.assertRaises(RuntimeError) as ctx:
                safe_exec.run_silent(["powercfg", "/list"])
            self.assertIn("UNGUARDED SYSTEM MUTATION IN TEST", str(ctx.exception))

    def test_guarded_safe_exec_blocks_sc(self):
        """Positive: safe_exec.run_silent with sc must raise RuntimeError in test environment."""
        with conftest_guard.expect_block():
            with self.assertRaises(RuntimeError) as ctx:
                safe_exec.run_silent(["sc", "query", "WerSvc"])
            self.assertIn("UNGUARDED SYSTEM MUTATION IN TEST", str(ctx.exception))

    def test_guarded_popen_blocks_raw_powercfg(self):
        """Positive: subprocess.Popen calling powercfg directly must raise RuntimeError."""
        with conftest_guard.expect_block():
            with self.assertRaises(RuntimeError) as ctx:
                subprocess.Popen(["powercfg", "-setactive", "scheme_current"])
            self.assertIn("UNGUARDED SUBPROCESS IN TEST", str(ctx.exception))

    def test_guarded_popen_blocks_cmd_c_powercfg(self):
        """Positive: subprocess.Popen calling cmd /c powercfg must raise RuntimeError (R33-01 token inspection)."""
        with conftest_guard.expect_block():
            with self.assertRaises(RuntimeError) as ctx:
                subprocess.Popen(["cmd.exe", "/c", "powercfg", "/list"])
            self.assertIn("UNGUARDED SUBPROCESS IN TEST", str(ctx.exception))

    def test_guarded_os_system_blocks_powercfg(self):
        """Positive: os.system calling powercfg must raise RuntimeError (R33-01)."""
        with conftest_guard.expect_block():
            with self.assertRaises(RuntimeError) as ctx:
                os.system("powercfg /list")
            self.assertIn("UNGUARDED OS.SYSTEM IN TEST", str(ctx.exception))

    def test_blocked_attempt_recorded_when_not_expected(self):
        """Positive: A swallowed unmocked call increments BLOCKED_ATTEMPTS (R33-01)."""
        init_len = len(conftest_guard.BLOCKED_ATTEMPTS)
        try:
            # Call outside expect_block, swallowing exception
            subprocess.Popen(["powercfg", "/list"])
        except RuntimeError:
            pass
        self.assertEqual(len(conftest_guard.BLOCKED_ATTEMPTS), init_len + 1)
        # Clean up recorded attempt so runner doesn't fail
        conftest_guard.BLOCKED_ATTEMPTS.pop()

    def test_guarded_popen_allows_python_and_cmd_echo(self):
        """Negative: Non-blocked executables like python and cmd /c echo must execute normally without recording block."""
        init_len = len(conftest_guard.BLOCKED_ATTEMPTS)
        proc = subprocess.run(
            [sys.executable, "-c", "print('SUBPROCESS_GUARD_OK')"],
            capture_output=True,
            text=True
        )
        self.assertEqual(proc.returncode, 0)
        self.assertIn("SUBPROCESS_GUARD_OK", proc.stdout)

        proc_cmd = subprocess.run(
            ["cmd.exe", "/c", "echo", "CMD_OK"],
            capture_output=True,
            text=True
        )
        self.assertEqual(proc_cmd.returncode, 0)
        self.assertIn("CMD_OK", proc_cmd.stdout)
        self.assertEqual(len(conftest_guard.BLOCKED_ATTEMPTS), init_len)


if __name__ == "__main__":
    unittest.main()
