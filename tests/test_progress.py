import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from experiments.bench import ROOT, run_with_progress
from main import main


class ProgressTest(unittest.TestCase):
    def test_solve_uses_stderr_and_quiet_keeps_output(self):
        case = ROOT / "experiments/cases/oversize_collinear.json"
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "solution.json"
            args = ["solve", str(case), "--solver", "sparrow-auto", "-o", str(output)]
            for quiet in (False, True):
                stderr = io.StringIO()
                with contextlib.redirect_stderr(stderr), contextlib.redirect_stdout(io.StringIO()) as stdout:
                    code = main(args + (["--no-progress"] if quiet else []))
                self.assertEqual(code, 0)
                self.assertEqual(stdout.getvalue(), "")
                self.assertEqual(json.loads(output.read_text()), {"placements": []})
                if quiet:
                    self.assertEqual(stderr.getvalue(), "")
                else:
                    for label in ("oversize_collinear", "BLF", "best=0", "left (solver)", "CPU", "RAM"):
                        self.assertIn(label, stderr.getvalue())

    def test_child_progress_reaches_parent_before_solver_exits(self):
        with tempfile.TemporaryDirectory() as tmp:
            marker = Path(tmp) / "received"
            code = """import sys,time
from pathlib import Path
print('target=3', file=sys.stderr, flush=True)
while not Path(sys.argv[1]).exists():
    time.sleep(0.01)
"""
            seen = []
            def receive(line):
                seen.append(line)
                marker.touch()

            proc = run_with_progress([sys.executable, "-c", code, str(marker)], 5, receive)
            self.assertEqual((proc.returncode, seen), (0, ["target=3"]))

    def test_silent_child_cannot_block_hard_timeout(self):
        with self.assertRaises(subprocess.TimeoutExpired):
            run_with_progress([sys.executable, "-c", "import time; time.sleep(10)"], 0.1, lambda line: None)
