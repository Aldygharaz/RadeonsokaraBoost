"""
run_all_tests.py
Master test runner for Sokara Boost Radeon.
T1-T10 Optimization Suite (R32):
- T1: Timed test execution profile dumping to scratch/test_timing/last_run.json
- T2: Zero-drift subprocess guard enforcement via conftest_guard
- T3: Fast disk I/O in test mode
- T4: Mock process scan by default
- T7: Shared static code index
- T9: Multi-core parallel execution runner (--jobs N)
- T10: Fast two-tier test mode (--quick)
"""
import argparse
import ast
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

tests_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.abspath(os.path.join(tests_dir, ".."))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

os.environ["SOKARA_TEST"] = "1"
os.environ["QT_QPA_PLATFORM"] = "offscreen"

try:
    import tests.conftest_guard
except Exception:
    pass


class TimedResult(unittest.TextTestResult):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.durations = []
        self._t0 = 0.0
        self._last_mod = None
        self.leaked_threads = []

    def startTest(self, test):
        self._t0 = time.perf_counter()
        super().startTest(test)

    def stopTest(self, test):
        dt = time.perf_counter() - self._t0
        self.durations.append((test.id(), dt))
        parts = test.id().split(".")
        cur_mod = parts[1] if len(parts) > 1 else parts[0]
        if self._last_mod and self._last_mod != cur_mod:
            self._check_thread_leaks(self._last_mod)
        self._last_mod = cur_mod
        super().stopTest(test)

    def _check_thread_leaks(self, mod_name):
        import threading
        for th in threading.enumerate():
            if th is not threading.main_thread() and not th.daemon and th.is_alive():
                msg = f"[LEAK] {th.name} dari {mod_name}"
                if msg not in self.leaked_threads:
                    self.leaked_threads.append(msg)
                    print(f"\n{msg}")


def _cleanup_qt():
    try:
        from PyQt6.QtCore import QCoreApplication, QThreadPool
        app = QCoreApplication.instance()
        if app:
            app.processEvents()
            pool = QThreadPool.globalInstance()
            if pool:
                pool.waitForDone(300)
            app.processEvents()
    except Exception:
        pass


def _is_slow_module(filepath: str) -> bool:
    """Fast check whether a test module is marked TEST_TIER = 'slow'."""
    try:
        with open(filepath, "r", encoding="utf-8", errors="ignore") as f:
            content = f.read(2048)
        return "TEST_TIER" in content and ('"slow"' in content or "'slow'" in content)
    except Exception:
        return False


def _run_worker(modules: list, result_json: str, worker_id: int):
    """Executes a subset of test modules inside an isolated worker subprocess."""
    loader = unittest.TestLoader()
    suite = unittest.TestSuite()
    for mod_name in modules:
        try:
            m_suite = loader.loadTestsFromName(f"tests.{mod_name}")
            suite.addTests(m_suite)
        except Exception as e:
            print(f"[Worker {worker_id}] Error loading module tests.{mod_name}: {e}")

    runner = unittest.TextTestRunner(resultclass=TimedResult, verbosity=1)
    t0 = time.perf_counter()
    result = runner.run(suite)
    wall_sec = time.perf_counter() - t0

    blocked_attempts = []
    try:
        from tests import conftest_guard
        blocked_attempts = list(conftest_guard.BLOCKED_ATTEMPTS)
    except Exception:
        pass

    res_data = {
        "worker_id": worker_id,
        "testsRun": result.testsRun,
        "failures_count": len(result.failures),
        "errors_count": len(result.errors) + len(blocked_attempts),
        "wall_seconds": round(wall_sec, 3),
        "durations": getattr(result, "durations", []),
        "failures": [(str(f[0]), str(f[1])) for f in result.failures],
        "errors": [(str(e[0]), str(e[1])) for e in result.errors],
        "blocked_attempts": blocked_attempts,
    }

    try:
        with open(result_json, "w", encoding="utf-8") as f:
            json.dump(res_data, f, indent=2)
    except Exception as e:
        print(f"[Worker {worker_id}] Failed writing result JSON {result_json}: {e}")

    try:
        if hasattr(result, "_check_thread_leaks") and getattr(result, "_last_mod", None):
            result._check_thread_leaks(result._last_mod)
    except Exception:
        pass

    try:
        _cleanup_qt()
    except Exception:
        pass

    sys.exit(0 if (result.wasSuccessful() and not blocked_attempts) else 1)


def _snapshot_real_settings():
    real_appdata = os.path.expandvars(r"%USERPROFILE%\AppData\Roaming\FPSBooster")
    snapshot = {}
    for name in ("settings.json", "profiles.json"):
        fp = os.path.join(real_appdata, name)
        if os.path.isfile(fp):
            try:
                mtime = os.path.getmtime(fp)
                with open(fp, "rb") as f:
                    sha = hashlib.sha256(f.read()).hexdigest()
                snapshot[name] = {"mtime": mtime, "sha256": sha}
            except Exception:
                pass
    return snapshot


def _verify_real_settings_untouched(initial_snap):
    real_appdata = os.path.expandvars(r"%USERPROFILE%\AppData\Roaming\FPSBooster")
    violations = []
    for name, expected in initial_snap.items():
        fp = os.path.join(real_appdata, name)
        if os.path.isfile(fp):
            try:
                cur_mtime = os.path.getmtime(fp)
                with open(fp, "rb") as f:
                    cur_sha = hashlib.sha256(f.read()).hexdigest()
                if cur_sha != expected["sha256"]:
                    violations.append(f"{name} modified during test! Initial: {expected['sha256'][:8]}, Current: {cur_sha[:8]}")
            except Exception as e:
                violations.append(f"Could not verify {name}: {e}")
    return violations


_REAL_SETTINGS_LAST_FILE = os.path.join(project_root, "scratch", "test_timing", "real_settings_last.json")


def _check_persistent_settings_integrity(current_snap):
    if not os.path.isfile(_REAL_SETTINGS_LAST_FILE):
        return []
    try:
        with open(_REAL_SETTINGS_LAST_FILE, "r", encoding="utf-8") as f:
            last_record = json.load(f)
    except Exception:
        return []

    violations = []
    real_appdata = os.path.expandvars(r"%USERPROFILE%\AppData\Roaming\FPSBooster")
    for name, last_data in last_record.items():
        if name in current_snap:
            cur_sha = current_snap[name]["sha256"]
            last_sha = last_data.get("sha256")
            if last_sha and cur_sha != last_sha:
                changed_keys = []
                fp = os.path.join(real_appdata, name)
                if name.endswith(".json") and os.path.isfile(fp):
                    try:
                        cur_json = json.load(open(fp, "r", encoding="utf-8"))
                        if isinstance(cur_json, dict):
                            # Try finding modified keys if backup or earlier copy exists
                            pass
                    except Exception:
                        pass
                violations.append(
                    f"{name} changed outside test since last run! "
                    f"Recorded: sha={last_sha[:8]} mtime={last_data.get('mtime')}, "
                    f"Current: sha={cur_sha[:8]} mtime={current_snap[name]['mtime']}"
                )
    return violations


def main():
    parser = argparse.ArgumentParser(description="Sokara Boost Radeon Harmony & Integrity Test Runner")
    parser.add_argument("--jobs", "-j", type=int, default=0,
                        help="Number of parallel jobs (default: auto min(6, cpu_count - 2); 1 for serial in-process)")
    parser.add_argument("--quick", action="store_true",
                        help="Fast mode: skip modules marked TEST_TIER = 'slow'")
    parser.add_argument("--force", action="store_true",
                        help="Force test run even if active game is detected")
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--worker-id", type=int, default=0, help=argparse.SUPPRESS)
    parser.add_argument("--modules", type=str, default="", help=argparse.SUPPRESS)
    parser.add_argument("--result-json", type=str, default="", help=argparse.SUPPRESS)

    args = parser.parse_args()

    # Worker dispatch mode
    if args.worker:
        mod_list = [m.strip() for m in args.modules.split(",") if m.strip()]
        _run_worker(mod_list, args.result_json, args.worker_id)
        return

    # Master runner mode
    print("=" * 70)
    print("SOKARA BOOST RADEON — HARMONY & INTEGRITY TEST SUITE")
    print("=" * 70)

    # 1. Discover modules
    all_files = sorted([f for f in os.listdir(tests_dir) if f.startswith("test_") and f.endswith(".py")])
    selected_modules = []
    skipped_slow = []

    for f in all_files:
        mod_name = f[:-3]
        fpath = os.path.join(tests_dir, f)
        if args.quick and _is_slow_module(fpath):
            skipped_slow.append(mod_name)
        else:
            selected_modules.append(mod_name)

    if args.quick:
        print(f"[QUICK MODE] Active modules: {len(selected_modules)} | Skipped slow: {len(skipped_slow)}")
    else:
        print(f"[FULL SUITE] Active modules: {len(selected_modules)}")

    # 2. Determine job count
    jobs = args.jobs
    if jobs <= 0:
        cpu_n = os.cpu_count() or 4
        jobs = max(2, min(6, cpu_n - 2))

    if len(selected_modules) < jobs:
        jobs = max(1, len(selected_modules))

    initial_settings_snap = _snapshot_real_settings()
    persistent_violations = _check_persistent_settings_integrity(initial_settings_snap)
    if persistent_violations and not args.force:
        print("\n" + "!" * 70)
        print("[ISOLATION] settings.json/profiles.json asli berubah di luar test sejak run terakhir:")
        for v in persistent_violations:
            print(f"  - {v}")
        print("Suite dibatalkan untuk melindungi integritas data pengguna. Gunakan --force jika diizinkan.")
        print("!" * 70 + "\n")
        sys.exit(1)

    if not args.force:
        try:
            import psutil
            from core.realtime_game_sentinel import KNOWN_GAMES_DICT
            for p in psutil.process_iter(["name"]):
                pn = (p.info.get("name") or "").lower().replace(".exe", "")
                if pn in KNOWN_GAMES_DICT:
                    print(f"\n[PERINGATAN] Game aktif '{pn}' terdeteksi sedang berjalan di PC!")
                    print("Menjalankan test suite saat game berjalan dapat membebani CPU dan memicu stutter.")
                    print("Gunakan --force jika Anda sengaja ingin menjalankan pengujian.")
                    sys.exit(2)
        except Exception:
            pass

    # Single-job in-process execution (for debugging or --jobs 1)
    if jobs == 1:
        temp_root = tempfile.mkdtemp(prefix="sokara_test_isolated_")
        os.environ["SOKARA_TEST_TEMP_ROOT"] = temp_root
        appdata = os.path.join(temp_root, "AppData", "Roaming")
        localappdata = os.path.join(temp_root, "AppData", "Local")
        os.makedirs(os.path.join(appdata, "FPSBooster", "logs"), exist_ok=True)
        os.makedirs(os.path.join(localappdata, "FPSBooster"), exist_ok=True)
        os.environ["APPDATA"] = appdata
        os.environ["LOCALAPPDATA"] = localappdata

        print(f"Executing in serial mode (1 job) under {temp_root}...")
        loader = unittest.TestLoader()
        suite = unittest.TestSuite()
        for mod_name in selected_modules:
            suite.addTests(loader.loadTestsFromName(f"tests.{mod_name}"))

        runner = unittest.TextTestRunner(resultclass=TimedResult, verbosity=2)
        t_start = time.perf_counter()
        result = runner.run(suite)
        total_wall_sec = time.perf_counter() - t_start

        _cleanup_qt()

        durations = getattr(result, "durations", [])
        durations_sorted = sorted(durations, key=lambda x: x[1], reverse=True)
        module_totals = {}
        for tid, dt in durations:
            parts = tid.split(".")
            mod = parts[1] if len(parts) > 1 and parts[0] == "tests" else parts[0]
            module_totals[mod] = module_totals.get(mod, 0.0) + dt
        sorted_modules = sorted(module_totals.items(), key=lambda x: x[1], reverse=True)

        blocked_attempts = []
        try:
            from tests import conftest_guard
            blocked_attempts = list(conftest_guard.BLOCKED_ATTEMPTS)
        except Exception:
            pass

        fail_details = []
        for f in result.failures:
            fail_details.append(f"FAIL: {f[0]}\n{f[1]}")
        for e in result.errors:
            fail_details.append(f"ERROR: {e[0]}\n{e[1]}")
        if blocked_attempts:
            fail_details.append(f"[GUARD] {len(blocked_attempts)} percobaan mutasi host diblokir: {blocked_attempts}")

        settings_violations = _verify_real_settings_untouched(initial_settings_snap)
        if settings_violations:
            fail_details.append("[ISOLATION] Berkas settings asli berubah:\n" + "\n".join(settings_violations))

        _report_and_exit(total_wall_sec, result.testsRun, len(result.failures),
                         len(result.errors) + len(blocked_attempts) + len(settings_violations),
                         durations_sorted, sorted_modules, fail_details, weights,
                         settings_violations, initial_settings_snap)
        return

    # 3. Multi-job parallel execution (T9 & R33-08)
    timing_file = os.path.join(project_root, "scratch", "test_timing", "last_run.json")
    weights = {}
    if os.path.isfile(timing_file):
        try:
            with open(timing_file, "r", encoding="utf-8") as f:
                hist = json.load(f)
                for entry in hist.get("module_totals", []):
                    weights[entry["module"]] = entry["duration_seconds"]
        except Exception:
            pass

    # Sort modules descending by weight
    sorted_for_sched = sorted(selected_modules, key=lambda m: weights.get(m, 0.1), reverse=True)

    buckets = [[] for _ in range(jobs)]
    bucket_weights = [0.0] * jobs

    for mod in sorted_for_sched:
        w = weights.get(mod, 0.1)
        min_idx = bucket_weights.index(min(bucket_weights))
        buckets[min_idx].append(mod)
        bucket_weights[min_idx] += w

    print(f"Spawning {jobs} parallel worker processes...")
    temp_roots = []
    worker_procs = []
    result_files = []

    t_parallel_start = time.perf_counter()

    for idx in range(jobs):
        worker_mods = buckets[idx]
        if not worker_mods:
            continue

        worker_temp = tempfile.mkdtemp(prefix=f"sokara_test_p{idx}_")
        temp_roots.append(worker_temp)
        w_appdata = os.path.join(worker_temp, "AppData", "Roaming")
        w_localappdata = os.path.join(worker_temp, "AppData", "Local")
        os.makedirs(os.path.join(w_appdata, "FPSBooster", "logs"), exist_ok=True)
        os.makedirs(os.path.join(w_localappdata, "FPSBooster"), exist_ok=True)

        w_json = os.path.join(worker_temp, f"worker_{idx}_result.json")
        w_log_path = os.path.join(worker_temp, f"worker_{idx}.log")
        w_log_file = open(w_log_path, "w", encoding="utf-8", errors="replace")
        result_files.append((idx, w_json, worker_mods))

        worker_env = os.environ.copy()
        worker_env["SOKARA_TEST"] = "1"
        worker_env["SOKARA_TEST_TEMP_ROOT"] = worker_temp
        worker_env["APPDATA"] = w_appdata
        worker_env["LOCALAPPDATA"] = w_localappdata
        worker_env["QT_QPA_PLATFORM"] = "offscreen"

        cmd = [
            sys.executable,
            os.path.join(tests_dir, "run_all_tests.py"),
            "--worker",
            "--worker-id", str(idx),
            "--modules", ",".join(worker_mods),
            "--result-json", w_json
        ]

        cflags = 0
        if sys.platform == "win32":
            cflags |= getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0x00004000)

        proc = subprocess.Popen(
            cmd,
            cwd=project_root,
            env=worker_env,
            stdout=w_log_file,
            stderr=subprocess.STDOUT,
            creationflags=cflags
        )
        worker_procs.append((idx, proc, worker_temp, w_log_file, w_log_path))

    # Wait for all workers to complete
    total_tests = 0
    total_failures = 0
    total_errors = 0
    all_durations = []
    all_fail_details = []
    all_blocked_attempts = []

    for idx, proc, w_temp, w_log_file, w_log_path in worker_procs:
        proc.wait()
        w_log_file.close()

        w_json = os.path.join(w_temp, f"worker_{idx}_result.json")
        if os.path.isfile(w_json):
            try:
                with open(w_json, "r", encoding="utf-8") as f:
                    res = json.load(f)
                total_tests += res.get("testsRun", 0)
                total_failures += res.get("failures_count", 0)
                total_errors += res.get("errors_count", 0)
                all_durations.extend(res.get("durations", []))
                for tid, trace in res.get("failures", []):
                    all_fail_details.append(f"FAIL in worker {idx} ({tid}):\n{trace}")
                for tid, trace in res.get("errors", []):
                    all_fail_details.append(f"ERROR in worker {idx} ({tid}):\n{trace}")
                worker_blocked = res.get("blocked_attempts", [])
                if worker_blocked:
                    all_blocked_attempts.extend(worker_blocked)
                    all_fail_details.append(f"[GUARD] Worker {idx} mencatat {len(worker_blocked)} percobaan mutasi host diblokir: {worker_blocked}")
            except Exception as e:
                total_errors += 1
                all_fail_details.append(f"Worker {idx} produced corrupt result JSON: {e}")
        else:
            total_errors += 1
            log_preview = ""
            try:
                with open(w_log_path, "r", encoding="utf-8", errors="replace") as lf:
                    log_preview = lf.read()[-2000:]
            except Exception:
                pass
            all_fail_details.append(f"Worker {idx} crashed without producing output:\n{log_preview}")

    total_wall_sec = time.perf_counter() - t_parallel_start

    settings_violations = _verify_real_settings_untouched(initial_settings_snap)
    if settings_violations:
        total_errors += len(settings_violations)
        all_fail_details.append("[ISOLATION] Berkas settings asli berubah selama pengujian paralel:\n" + "\n".join(settings_violations))

    durations_sorted = sorted(all_durations, key=lambda x: x[1], reverse=True)
    module_totals = {}
    for tid, dt in all_durations:
        parts = tid.split(".")
        mod = parts[1] if len(parts) > 1 and parts[0] == "tests" else parts[0]
        module_totals[mod] = module_totals.get(mod, 0.0) + dt
    sorted_modules = sorted(module_totals.items(), key=lambda x: x[1], reverse=True)

    _report_and_exit(total_wall_sec, total_tests, total_failures, total_errors,
                     durations_sorted, sorted_modules, all_fail_details, weights,
                     settings_violations, initial_settings_snap)


def _report_and_exit(total_wall_sec, total_tests, failures, errors,
                     durations_sorted, sorted_modules, fail_details, historical_weights=None,
                     settings_violations=None, initial_settings_snap=None):
    print("\n" + "=" * 70)
    print(f"TEST EXECUTION TIMING PROFILE (Total Wall: {total_wall_sec:.2f}s)")
    print("=" * 70)
    print("TOP 25 SLOWEST TESTS:")
    for rank, (tid, dt) in enumerate(durations_sorted[:25], 1):
        print(f"  {rank:2d}. {dt:6.3f}s - {tid}")

    print("\nTOP 10 SLOWEST TEST MODULES:")
    for rank, (mod, dt) in enumerate(sorted_modules[:10], 1):
        print(f"  {rank:2d}. {dt:6.2f}s - {mod}")

    try:
        scratch_timing_dir = os.path.join(project_root, "scratch", "test_timing")
        os.makedirs(scratch_timing_dir, exist_ok=True)
        timing_file = os.path.join(scratch_timing_dir, "last_run.json")

        merged_weights = dict(historical_weights or {})
        for m, dt in sorted_modules:
            merged_weights[m] = round(dt, 3)

        with open(timing_file, "w", encoding="utf-8") as f:
            json.dump({
                "total_tests": total_tests,
                "total_wall_seconds": round(total_wall_sec, 3),
                "total_test_seconds": round(sum(d[1] for d in durations_sorted), 3),
                "top_25_slowest": [{"test": d[0], "duration_seconds": round(d[1], 3)} for d in durations_sorted[:25]],
                "module_totals": [{"module": k, "duration_seconds": v} for k, v in sorted(merged_weights.items(), key=lambda x: x[1], reverse=True)],
            }, f, indent=2)
        print(f"\nTiming profile written to: {timing_file}")
    except Exception as e:
        print(f"Warning: Failed writing timing profile: {e}")

    print("=" * 70)
    if fail_details:
        print("\nFAILURE / ERROR DETAILS:")
        for det in fail_details:
            print("-" * 50)
            print(det)
        print("=" * 70)

    if failures == 0 and errors == 0 and not settings_violations:
        try:
            with open(_REAL_SETTINGS_LAST_FILE, "w", encoding="utf-8") as f:
                json.dump(initial_settings_snap, f, indent=2)
        except Exception:
            pass
        print(f"ALL TESTS PASSED: {total_tests} tests completed with 0 errors/failures in {total_wall_sec:.2f}s.")
        sys.exit(0)
    else:
        print(f"TEST FAILURES DETECTED: {failures} failures, {errors} errors out of {total_tests} tests in {total_wall_sec:.2f}s.")
        sys.exit(1)


if __name__ == "__main__":
    main()