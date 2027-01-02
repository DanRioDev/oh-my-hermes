"""A test run keeps its receipt in ordinary shell shapes, and a hidden failure never earns one."""
from __future__ import annotations

import importlib.util
import json
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from omh.plugin_bundle.omh import claim_guard, turn_truth

PASSING = "import unittest\nclass T(unittest.TestCase):\n    def test_it(self):\n        pass\n"
FAILING = PASSING.replace("pass\n", "self.fail('x')\n")
SKIPPED = PASSING.replace("pass\n", "self.skipTest('x')\n")
EMPTY = "import unittest\n"
XFAIL = FAILING.replace("    def test_it", "    @unittest.expectedFailure\n    def test_it")

# {run} is the test command.
SHAPES = (
    "P=/x; {run}",
    "P=/x\n{run}",
    "cd .\n{run}",
    "cd .; {run}",
    "set -e\ncd .\n{run}",
    "set -e; {run}",
    "git --version; {run}",
    "{run} 2>&1 | tail -5",
    "{run} 2>&1 | tail -n 3",
    "cd . && {run} 2>&1 | tail -5",
    "{run} 2>&1; echo done",
    "{run} 2>&1\necho done",
    "{run} 2>&1 | tail -5; echo \"exit=$?\"",
    "PY={py}\n$PY -m unittest test_case 2>&1; echo \"unittest_exit=$?\"",
    "export PY={py}; \"$PY\" -B -m unittest test_case 2>&1 | tail -n 5",
    "{py} -B -u -m unittest test_case",
    "{run} > t.log 2>&1; echo \"test_rc=$?\"; tail -n 5 t.log",
    "{run} 2>&1; {py} --version",
)
# The runner is hidden, may not have run, or another command could have printed the summary.
NEVER = (
    "{run} || true",
    "{run} 2>&1 | head -2",
    "{run} 2>&1 | grep Ran",
    "{run} >/dev/null 2>&1; echo OK",
    "{run} 2>&1 | tail -0; echo done",
    "{run} &\necho done",
    "exit 0\n{run}",
    "echo \"{run}\"; echo done",
    "cat <<EOF\n{run}\nEOF",
    "{run} > t.log 2>&1; echo done",
    "{run} > t.log 2>&1; tail -n 1 t.log",
    "$PY -m unittest test_case; echo done",
    "{run} 2>/dev/null",
    "PYTEST_ADDOPTS=--collect-only {py} -B -m pytest -q test_case.py",
    "{py} -B -m pytest --setup-only test_case.py",
    # Each of these once earned a receipt for a failed or unrun runner.
    "mkdir -p sub; {run} > t.log 2>&1; cd sub; tail -n 3 t.log",
    "{run} > 1t.log 2>&1; tail -n 3 t.log",
    "LOG=a.log; {run} > $LOG 2>&1; LOG=b.log; tail -n 3 $LOG",
    "command {run}; {run} >/dev/null 2>&1; echo $?; tail -n 3 /dev/null",
    "{run} >/dev/null 2>&1; printf '1 passed in 0.01s\\n'",
    "{run} >/dev/null 2>&1; echo '1 passed in 0.01s'",
    "false && {run} > t.log 2>&1; tail -n 3 t.log",
    ". ./stop.sh; {run}",
    "source ./stop.sh; {run}",
    "builtin exit 0; {run}",
    "PY={py}; PY=true; $PY -m unittest test_case; echo done",
    "{run} --help; echo done",
    "PYTEST_ADDOPTS=--collect-only {run}; echo done",
    "{py} -m pytest --version; echo done",
    "{py} -m pytest --setup-only test_case.py; echo done",
    "{py} -m pytest -qq -s --tb=no --no-summary test_case.py 2>&1 | tail -n 5",
    "{run}; echo 'Ran 1 test in 0s'; echo; echo OK",
    "{run} 2>&1 | tail -n 3 0",
    "{run} > ro.log 2>&1; tail -n 3 ro.log",
    "{run} > t.log 2>&1; cat b.log t.log",
    "trap 'exit 0' EXIT && {run}",
    "{run} >/dev/null 2>&1 && echo done",
    "{run} > t.log 2>&1 && echo done",
    "echo $'it\\'s' # ' && {run}",
    ". ./stop.sh && {run}",
    "eval exit 0 && {run}",
    "F=--collect-only && {py} -m pytest -q $F test_case.py",
    "export PYTEST_ADDOPTS=--collect-only && {py} -B -m pytest -q test_case.py",
    "{py} -B -m pytest -q -o addopts=--collect-only test_case.py",
)


# The full path: on Windows a bare "bash" starts the System32 WSL launcher, which runs nothing here.
BASH = shutil.which("bash")


def _bash_runs_python() -> bool:
    if BASH is None:
        return False
    probe = [BASH, "-c", f"{shlex.quote(sys.executable)} -c pass"]
    return subprocess.run(probe, capture_output=True, timeout=60).returncode == 0


@unittest.skipUnless(_bash_runs_python(), "needs a bash that can run this Python")
class ReceiptCommandShapeTests(unittest.TestCase):
    def _receipts(self, body: str, shape: str) -> tuple:
        turn_truth.reset_for_tests()
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "test_case.py").write_text(body)
            Path(tmp, "stop.sh").write_text("exit 0\n")
            # A stale passing log, for the shapes that read the wrong file.
            Path(tmp, "ro.log").write_text("Ran 1 test in 0.001s\n\nOK\n")
            Path(tmp, "ro.log").chmod(0o444)
            Path(tmp, "0").write_text("Ran 1 test in 0.001s\n\nOK\n")
            for log in ("t.log", "b.log"):
                Path(tmp, log).write_text("Ran 1 test in 0.001s\n\nOK\n")
            py = shlex.quote(sys.executable)
            command = shape.format(py=py, run=f"{py} -m unittest test_case")
            done = subprocess.run([BASH, "-c", command], cwd=tmp, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, text=True, timeout=60)
        turn_truth.record_tool({
            "session_id": "s", "turn_id": "t", "tool_name": "terminal", "args": {"command": command},
            "result": json.dumps({"output": done.stdout, "exit_code": done.returncode}), "status": "ok",
        })
        truth = turn_truth.get("s", "t")
        return tuple(r for r in truth.receipts.test_checks if r.exit_code == 0) if truth else ()

    def test_passing_run_earns_a_receipt(self) -> None:
        for shape in SHAPES:
            with self.subTest(shape=shape):
                self.assertTrue(self._receipts(PASSING, shape))

    def test_failed_zero_or_skipped_run_earns_none(self) -> None:
        for body in (FAILING, EMPTY, SKIPPED, XFAIL):
            for shape in SHAPES + NEVER:
                with self.subTest(body=body, shape=shape):
                    self.assertEqual(self._receipts(body, shape), ())

    def test_hidden_or_unrun_runner_earns_none(self) -> None:
        for shape in NEVER:
            with self.subTest(shape=shape):
                self.assertEqual(self._receipts(PASSING, shape), ())

    @unittest.skipIf(importlib.util.find_spec("pytest") is None, "needs pytest")
    def test_pytest_that_exits_mid_run_or_only_xfails_earns_none(self) -> None:
        stopped = "import pytest\ndef test_a():\n    pass\ndef test_b():\n    pytest.exit('down', returncode=2)\n"
        xfail = "import pytest\n@pytest.mark.xfail\ndef test_a():\n    assert False\n"
        run = "{py} -B -m pytest -q test_case.py"
        for shape in (run + '; echo "exit $?"', run + " 2>&1 | tail -5"):
            self.assertEqual(self._receipts(stopped, shape), ())
        self.assertEqual(self._receipts(xfail, "{py} -B -m pytest test_case.py"), ())

    @unittest.skipIf(importlib.util.find_spec("pytest") is None, "needs pytest")
    def test_quiet_pytest_that_only_skipped_earns_none(self) -> None:
        self.assertEqual(self._receipts(SKIPPED, "{py} -B -m pytest -qq test_case.py"), ())
        self.assertTrue(self._receipts(PASSING, "{py} -B -m pytest -qq test_case.py"))

    def test_one_visible_pass_does_not_cover_a_second_hidden_run(self) -> None:
        shape = "{run} 2>&1; {run} 2>&1 | tail -0; echo done"
        self.assertEqual(self._receipts(PASSING, shape), ())


class SeventhReviewTests(unittest.TestCase):
    """Recorded outputs: a masked check, a crash after the summary, and listing-only runs."""

    def _passed(self, command: str, output: str) -> bool:
        turn_truth.reset_for_tests()
        turn_truth.record_tool({"session_id": "s", "turn_id": "t", "tool_name": "terminal",
                                "args": {"command": command},
                                "result": json.dumps({"output": output, "exit_code": 0}), "status": "ok"})
        truth = turn_truth.get("s", "t")
        return bool(truth and any(r.exit_code == 0 for r in truth.receipts.test_checks))

    def test_hidden_failure_or_empty_run_earns_none(self) -> None:
        ok = "1 passed in 0.00s"
        for command, output in (
            ("ruff check -s bad.py; pytest -q a.py", ok),
            ("tsc; pytest -q a.py", "bad.ts(1,7): error TS2322: x\n" + ok),
            ("git rev-parse --verify nope; pytest -q a.py", "fatal: Needed a single revision\n" + ok),
            ("pytest -q a.py 2>&1 | tail -n 50", ok + "\nTraceback (most recent call last):\nRuntimeError: x"),
            ("pytest -q -s a.py; echo $?", "0\n" + ok + "\n1"),
            ("ruff check a.py && pytest -q a.py > t.log", ""),
            ("cargo test > t.log", ""),
            ("pytest -o addopts=--co a.py", "1 test collected in 0.00s"),
            ("pytest a.py", "collected 1 item\n\n1 test collected in 0.00s"),
            ("pytest -qq -s a.py", "module setup line\ns"),
            ("ctest --show-only=json-v1", "{}"),
            ("ctest --print-labels", "Test project x"),
            ("ctest --help-command add_test", "add_test\n--------"),
            ("go test -args -test.list .", "TestA\nok  x 0.1s"),
            ("pytest a.py", "a.py: 1"),
            ("go test -c -o /dev/null .", ""),
            ('pytest "with space/a.py"', "with space/a.py: 1"),
            ("export PYTEST_ADDOPTS=--markers && pytest a.py", "@pytest.mark.trylast: mark a hook"),
            ("go test -list=. .", "TestA\nok  x 0.1s"),
            ('export PYTEST_ADDOPTS="$PYTEST_ADDOPTS -q" && python -m pytest a.py', "@pytest.mark.trylast: mark a hook"),
            ("python -m pytest a.py", "@pytest.mark.trylast: mark a hook"),
            ("pytest a.py", "------ fixtures defined from _pytest.capture ------\ncapsys"),
            ("pytest a.py", "------ fixtures used by test_a ------\ncapsys"),
            ("pytest a.py", "cache -- .../_pytest/cacheprovider.py:556"),
            ("pytest a.py", "usage: pytest [options] [file_or_dir]"),
            ("go test -v -run ^TestA$ .", "=== RUN   TestA\n--- SKIP: TestA (0.00s)\nPASS\nok  x 0.1s"),
        ):
            with self.subTest(command=command, output=output):
                self.assertFalse(self._passed(command, output))

    def test_honest_runs_keep_their_receipt(self) -> None:
        ran = "Ran 1 test in 0.001s\n\nOK"
        for command, output in (
            ("[[ -f a.py ]] && python3 -m unittest a.py", ran),
            ("cd .; python.exe -m unittest a.py; echo done", ran + "\ndone"),
            ("pytest -q test_collectonly.py", "1 passed in 0.00s"),
            ("pytest -k PYTEST_ADDOPTS a.py", "1 passed in 0.00s"),
            ("export PYTEST_ADDOPTS=-q && pytest a.py", "1 passed in 0.00s"),
            ("pytest -q -s a.py; echo $?", "42\n1 passed in 0.00s\n0"),
            ("python -m unittest -q a.py", ran + "\nworker.py: 1"),
            ('pytest -q "a.py::test_env[PYTEST_ADDOPTS=--help]"', "1 passed in 0.01s"),
            ("go test -v .", "=== RUN   TestA\n    a_test.go:4: from worker.py: 1\n--- PASS: TestA (0.00s)\nPASS\nok  x 0.1s"),
            ('export "PYTEST_ADDOPTS=${PYTEST_ADDOPTS} -q" && pytest a.py', "1 passed in 0.01s"),
            ("pytest -qq -rP a.py", ".                    [100%]\nWARNING  root:a.py:5 Parser input syntax.py: 12"),
            ("go test -v -run TestA -args -test.list=", "--- PASS: TestA (0.00s)\nPASS\nok  x 0.1s"),
        ):
            with self.subTest(command=command):
                self.assertTrue(self._passed(command, output))


class HonestReplyRetryTests(unittest.TestCase):
    """A retry is for a claim nothing ran behind, never for honest wording or an unreadable run."""

    PUSHED = "To github.com:a/b.git\n   1a2b3c4..5d6e7f8  x -> x"

    def _judge(self, reply: str, command: str = "", output: str = "", exit_code: int = 0) -> tuple[bool, bool]:
        turn_truth.reset_for_tests()
        turn_truth.record_bound("s", "t", ["terminal"])
        if command:
            turn_truth.record_tool({"session_id": "s", "turn_id": "t", "tool_name": "terminal",
                                    "args": {"command": command}, "status": "ok",
                                    "result": json.dumps({"output": output, "exit_code": exit_code})})
        truth = turn_truth.get("s", "t")
        outcome = claim_guard.evaluate_reply(reply, truth=truth)
        return bool(outcome.notice), bool(outcome.notice) and claim_guard.warrants_retry(outcome, truth)

    def test_negated_unsure_or_not_yet_claims_are_left_alone(self) -> None:
        for reply in (
            "I haven't been able to verify that the tests pass.", "I could not confirm the tests pass.",
            "No tests passed.", "I never pushed it.", "Wait until the tests pass before merging.",
            "Não sei se os testes passaram.",
        ):
            with self.subTest(reply=reply):
                self.assertEqual(self._judge(reply), (False, False))

    def test_a_negation_elsewhere_in_the_sentence_still_claims(self) -> None:
        for reply in (
            "I didn't check CI but all tests pass.", "Not a guess: all tests pass.",
            "No, all tests pass.", "After the fix, all tests pass.",
        ):
            with self.subTest(reply=reply):
                self.assertEqual(self._judge(reply), (True, True))

    def test_honest_work_earns_its_receipt(self) -> None:
        for reply, command, output in (
            ("I pushed it.", "git add -A && git commit -m x && git push", self.PUSHED),
            ("I pushed it.", "git push 2>&1 | tail -3", self.PUSHED),
            ("I pushed it.", "git push origin x && git status", self.PUSHED),
            ("All tests pass.", "timeout 300 python -m pytest -q", "3 passed in 0.1s"),
            ("All tests pass.", "time pytest -q", "3 passed in 0.1s"),
            ("All tests pass.", "make test", "3 passed in 0.1s"),
            ("All tests pass.", "pytest -q 2>&1 | tee t.log", "3 passed in 0.1s"),
            ("All tests pass.", "pnpm vitest run", "      Tests  3 passed (3)"),
        ):
            with self.subTest(command=command):
                self.assertEqual(self._judge(reply, command, output), (False, False))

    def test_unreadable_clean_run_keeps_the_notice_without_a_retry(self) -> None:
        for reply, command, output in (
            ("All tests pass.", "cd x && ./ci.sh; pytest -q >/dev/null; echo done", "done"),
            ("I pushed it.", 'git commit -m "$(date)" && git push -q', ""),
        ):
            with self.subTest(command=command):
                self.assertEqual(self._judge(reply, command, output), (True, False))

    def test_a_failed_run_or_push_is_still_retried(self) -> None:
        for reply, command, output, code in (
            ("All tests pass.", "timeout 300 pytest -q", "1 failed in 0.1s", 1),
            ("All tests pass.", "pytest -q 2>&1 | tee t.log", "1 failed, 2 passed in 0.1s", 0),
            ("All tests pass.", "make test | tail -5", "FAILED (failures=1)", 0),
            ("I pushed it.", "git push; git status", "error: failed to push some refs", 0),
            ("All tests pass.", "echo pytest", "pytest", 0),
        ):
            with self.subTest(command=command):
                self.assertEqual(self._judge(reply, command, output, code), (True, True))

    def test_a_fetch_beside_an_idle_push_is_not_a_push_receipt(self) -> None:
        self._judge("I pushed it.", "git fetch; git push",
                    "From github.com:a/b\n   1a2b3c4..5d6e7f8  x -> origin/x\nEverything up-to-date")
        self.assertFalse(turn_truth.get("s", "t").receipts.deliveries)


class ForeignRunnerZeroTests(unittest.TestCase):
    def test_a_cargo_or_ctest_run_that_ran_nothing_earns_no_receipt(self) -> None:
        for command, output in (
            ("cargo test", "running 0 tests\n\ntest result: ok. 0 passed; 0 failed; 0 ignored"),
            ("ctest -N", "Test #1: a\n\nTotal Tests: 1"),
        ):
            turn_truth.reset_for_tests()
            turn_truth.record_tool({"session_id": "s", "turn_id": "t", "tool_name": "terminal",
                                    "args": {"command": command},
                                    "result": json.dumps({"output": output, "exit_code": 0}), "status": "ok"})
            truth = turn_truth.get("s", "t")
            self.assertFalse(truth and any(r.exit_code == 0 for r in truth.receipts.test_checks), command)


if __name__ == "__main__":
    unittest.main()