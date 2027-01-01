import ctypes
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from experiments.bench import ROOT, checksum_input
from main import main
from nesting import workers


HAS_DATASET = (ROOT / "dataset/train/set_000000.json").is_file()


class WorkerTest(unittest.TestCase):
    def test_windows_affinity_and_fallback(self):
        def restricted(handle, mask, system_mask):
            ctypes.cast(mask, ctypes.POINTER(ctypes.c_size_t))[0] = 0b101101
            return 1

        with patch.object(workers.sys, "platform", "win32"), patch.object(
            workers.os, "process_cpu_count", return_value=16
        ), patch.object(ctypes, "windll", create=True) as dll:
            api = dll.kernel32.GetProcessAffinityMask
            api.side_effect = restricted
            self.assertEqual(workers.resolve_workers("auto", 2), (2, 4))
            api.side_effect = None
            api.return_value = 0
            self.assertEqual(workers.resolve_workers("auto", 1), (16, 16))

    def test_linux_v1_v2_inherited_quota(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc = Path(tmp)
            mount = proc / "cpu mount"
            child = mount / "child"
            child.mkdir(parents=True)
            location = mount.as_posix().replace(" ", r"\040")
            for version in (1, 2):
                with self.subTest(version=version):
                    if version == 2:
                        group, fs = "0::/team/child", "cgroup2 cgroup rw"
                        (child / "cpu.max").write_text("max 100000")
                        (mount / "cpu.max").write_text("250000 100000")
                    else:
                        group, fs = "4:cpu,cpuacct:/team/child", "cgroup cpu rw,cpu,cpuacct"
                        (child / "cpu.cfs_quota_us").write_text("-1")
                        (mount / "cpu.cfs_quota_us").write_text("250000")
                        for path in (mount, child):
                            (path / "cpu.cfs_period_us").write_text("100000")
                    (proc / "cgroup").write_text(group)
                    (proc / "mountinfo").write_text(f"33 22 0:42 /team {location} rw - {fs}")
                    self.assertEqual(list(workers._linux_cpu_quotas(proc)), [2])

    def test_cli_solve_auto(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(workers, "available_cpus", return_value=12):
            folder = Path(tmp)
            code = main(["solve", str(ROOT / "experiments/cases/official.json"), "--solver", "sparrow-auto",
                         "--num-workers", "auto", "-o", str(folder / "out.json"),
                         "--solver-log", str(folder / "log.json"), "--budget", "1"])
            self.assertEqual(code, 0)
            self.assertEqual(json.loads((folder / "log.json").read_text())["num_workers"], 12)

    @unittest.skipUnless(HAS_DATASET, "requires external dataset/ checkout")
    def test_bench_auto_resolves_once_and_passes_count_to_each_case(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(
            workers, "available_cpus", return_value=2
        ) as detect, patch("experiments.bench.run_case") as execute, redirect_stdout(StringIO()):
            def finish(path, output, *args, **kwargs):
                output.parent.mkdir(parents=True)
                output.write_text('{"placements":[]}')
                return dict(status="ok", WA=0, n_over_bound=0, seconds=0, sha256=checksum_input(path),
                            util=0, n=0, upper_bound=1, checker_seconds=0, detail="")

            execute.side_effect = finish
            self.assertEqual(main(["bench", "--split", "smoke", "--solver", "sparrow-auto",
                                   "--jobs", "8", "--num-workers", "auto", "--runs-dir", tmp]), 0)
            meta = json.loads(next(Path(tmp).glob("*/run.json")).read_text())
            self.assertEqual((meta["requested_jobs"], meta["jobs"]), (8, 2))
            self.assertEqual(meta["solver_parameters"]["available_cpus"], 2)
            self.assertEqual(meta["solver_parameters"]["num_workers"], 1)
            detect.assert_called_once()
            self.assertEqual([call.args[-1] for call in execute.call_args_list], [1] * 10)
