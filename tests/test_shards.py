"""Exercise orchestration with tiny synthetic inputs. No solver is invoked."""

import contextlib
import io
import math
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from experiments import azure, bench
from experiments.azure_plan import VM_SIZES
from experiments.merge import merge_runs
from experiments.report import load_run
from main import main
from nesting.model import read_json, write_json


class ShardsTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.names = [f"fake/part{i}.json" for i in range(11)]
        for i, name in enumerate(self.names):
            write_json(self.root / name, dict(L=10 + i, W=10, pieces=[dict(id="p", radius=1, quantity=1)]))
        self.enterContext(patch.object(bench, "ROOT", self.root))
        self.enterContext(patch.object(bench, "split_inputs", return_value=self.names))
        self.enterContext(patch.object(bench, "code_hashes", return_value={}))
        (self.root / "uv.lock").write_text("example lock")
        self.enterContext(patch.object(bench, "project_dirty", return_value=False))
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        self.enterContext(contextlib.redirect_stderr(io.StringIO()))
        self.mock = self.enterContext(patch.object(bench, "run_case", side_effect=self.fake_case))
        self.output = self.root / "merged"

    def fake_case(self, path, output, *args, **kwargs):
        idx = self.names.index(path.relative_to(self.root).as_posix())
        status = {2: "timeout", 3: "error", 4: "invalid"}.get(idx, "ok")
        if status == "ok":
            write_json(output, {"placements": []})
            write_json(output.parent.parent / "attempts" / output.name,
                       {"attempts": [], "initial_steps": [], "initial_n": 0})
        if status == "invalid":
            write_json(output.with_suffix(".errors.json"), {"errors": ["bad"]})
        return dict(sha256=bench.checksum_input(path), status=status, n=0, upper_bound=int((100 + 10*idx)/math.pi),
                    n_over_bound=0, WA=100 + 10*idx, util=0, seconds=3, checker_seconds=None, detail=status)

    def parts(self, count=5):
        base = self.root / "parts"
        for i in range(1, count + 1):
            rc = main(["bench", "--split", "train", "--shard", f"{i}/{count}", "--batch-id", "batch", "--runs-dir", str(base),
                       "--no-progress", "--solver", "sparrow-hybrid", "--jobs", "2", "--num-workers", "2"])
            self.assertIn(rc, (0, 1))
        return sorted(base.iterdir(), key=lambda p: read_json(p / "run.json")["shard"])

    def test_offline_collection_through_html(self):
        parts = self.parts(len(azure.REGIONS))
        baseline = self.root / "reference"
        merge_runs(parts, baseline)
        folder = self.root / "batch"
        folder.mkdir()
        workers = [dict(index=i, name=f"nest-{i}", region=r, size=VM_SIZES[r], shard=f"{i}/{len(parts)}")
                   for i, r in enumerate(azure.REGIONS, 1)]
        batch = dict(id="batch", workers=workers, code_sha256={}, uv_lock_sha256=bench.checksum(self.root / "uv.lock"),
                     dataset_commit=None, project_commit="commit", project_dirty=True,
                     archive_sha256="hash")
        for worker, run in zip(workers, parts):
            with tarfile.open(folder / (worker["name"] + ".tgz"), "w:gz") as package:
                for file in run.iterdir():
                    if not file.name.startswith("."):
                        package.add(file, arcname=file.name)

        def status(_, worker):
            return bench.checksum(folder / (worker["name"] + ".tgz"))

        self.mock.reset_mock()
        with patch.object(azure, "RUNS", self.root), patch.object(azure, "SHELF", baseline), \
                patch.object(azure, "status", side_effect=status), patch("experiments.report.ROOT", self.root), \
                patch.object(azure, "az", side_effect=AssertionError("Azure call")):
            self.assertEqual(azure.collect(batch, False), 1)  # synthetic penalties
        self.mock.assert_not_called()
        self.assertEqual(read_json(folder / "merged/summary.json")["comparison"]["ties"], 11)
        merged = read_json(folder / "merged/run.json")
        self.assertEqual(merged["jobs"], 8)
        self.assertNotIn("size", merged)
        self.assertEqual([(s["region"], s["size"]) for s in merged["shard_runs"]], list(VM_SIZES.items()))
        self.assertIn("malaysiawest", (folder / "report.html").read_text(encoding="utf-8"))

    def test_merge_and_resume(self):
        parts = self.parts()
        self.assertEqual(self.mock.call_count, 11)
        self.mock.reset_mock()
        (parts[1] / "cases/part6.json").unlink()
        self.assertEqual(main(["bench", "--resume", str(parts[1]), "--no-progress"]), 0)
        self.assertEqual(self.mock.call_count, 1)
        self.assertEqual(self.mock.call_args.args[0].stem, "part6")
        self.assertEqual(main(["bench", "--resume", str(parts[1]), "--shard", "2/5"]), 2)
        self.assertEqual(main(["merge", *map(str, reversed(parts)), "-o", str(self.output)]), 1)
        rows, meta, stats = load_run(self.output)
        self.assertEqual([r["input"] for r in rows], self.names)
        self.assertEqual((stats["ok"], stats["timeouts"], stats["errors"], stats["wa"]), (8, 1, 2, 1650))
        self.assertEqual(meta["jobs"], 10)
        self.assertEqual(len(meta["shard_runs"]), 5)
        self.assertTrue((self.output / "attempts/part0.json").exists())
        self.assertTrue((self.output / "placements/part4.errors.json").exists())
        self.assertEqual(len(list((self.output / "cases").glob("*.json"))), 11)
        with self.assertRaisesRegex(ValueError, "exists"):
            merge_runs(parts, self.output)
        merge_runs(parts, self.root / "again", self.output)
        self.assertEqual(read_json(self.root / "again/summary.json")["comparison"]["ties"], 11)
        self.assertEqual(self.mock.call_count, 1)

    def test_mixed_or_incomplete_shards_never_publish(self):
        parts = self.parts()
        for bad in [parts[:-1], [parts[0], *parts[:-1]]]:
            with self.assertRaisesRegex(ValueError, "duplicate"):
                merge_runs(bad, self.output)
        path = parts[-1] / "run.json"
        meta = read_json(path)
        for change in [dict(seed=2), dict(batch_id="other"), dict(uv_lock_sha256="wrong"),
                       dict(code_sha256={"a": "wrong"}), dict(inputs=[]), dict(input_sha256={})]:
            write_json(path, meta | change)
            with self.assertRaises(ValueError):
                merge_runs(parts, self.output)
            self.assertFalse(self.output.exists())
        write_json(path, meta)
        marker = parts[-1] / "cases/part9.json"
        marker.unlink()
        with self.assertRaisesRegex(ValueError, "checkpoints"):
            merge_runs(parts, self.output)
        self.assertFalse(self.output.exists())

    def test_invalid_shard_or_corrupt_output(self):
        for label in ("6/5", "0/5", "1/12", "1/0", "x", "0", "1/2/3"):
            with self.assertRaises(ValueError):
                bench.partition(self.names, label)
        self.assertEqual(main(["bench", "--shard", "1/5", "--compare", "old"]), 2)
        self.mock.assert_not_called()
        parts = self.parts()
        write_json(parts[0] / "placements/part0.json", {"placements": [None]})
        with self.assertRaisesRegex(ValueError, "Placement"):
            merge_runs(parts, self.output)
        self.assertFalse(self.output.exists())


class ManifestTest(unittest.TestCase):
    def test_train_partition_only_reads_names(self):
        names = bench.split_inputs("train")
        workers = azure.plan()
        self.assertEqual(len(workers), 8)
        self.assertEqual(sum(w["cpus"] for w in workers), 24)
        self.assertEqual(sum(w["count"] for w in workers), 3000)
        for region in azure.REGIONS:
            self.assertEqual(sum(w["inputs"] for w in workers if w["region"] == region), 250)
        parts = sorted(p for w in workers for p in w["parts"])
        self.assertEqual(parts, list(range(1, 13)))
        groups = [bench.partition(names, azure.shard(p)) for p in parts]
        self.assertEqual(list(map(len, groups)), [84]*4 + [83]*8)
        self.assertCountEqual([item for group in groups for item in group], names)
        for p in parts:
            self.assertCountEqual(azure.order(p), azure.SOLVERS)
        for solver in azure.SOLVERS:
            self.assertEqual(sum(azure.order(p)[0] == solver for p in parts), 4)
