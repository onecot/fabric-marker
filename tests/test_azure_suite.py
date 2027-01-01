"""Offline protocol tests. Only handwritten layouts, no cloud access or solver calls."""

import contextlib
import io
import json
import subprocess
import tempfile
import unittest
from dataclasses import asdict
from pathlib import Path
from unittest.mock import patch

from experiments import azure, azure_plan, bench, comparison, report
from experiments import azure_runner as runner
from experiments.monitor.cloud import Cloud
from experiments.monitor.terminal import render
from experiments.telemetry import Sample
from main import main
from nesting.model import read_json, write_json
from nesting.solvers import SOLVER_PARAMETERS, SPARROW_SOLVERS


class SuiteTest(unittest.TestCase):
    size = 36

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        for module in (bench, report):
            self.enterContext(patch.object(module, "ROOT", self.root))
        self.enterContext(patch.object(azure_plan, "TRAIN_COUNT", self.size))
        self.enterContext(patch.object(azure, "RUNS", self.root))
        self.enterContext(patch.object(azure, "SHELF", None))
        self.enterContext(patch.object(runner, "ROOT", self.root / "vm"))
        self.enterContext(patch.object(bench, "run_case", side_effect=AssertionError("No solving")))
        self.enterContext(patch.object(azure, "az", side_effect=AssertionError("No cloud")))
        self.names = [f"test/demo_{i:04}.json" for i in range(self.size)]
        self.enterContext(patch.object(bench, "split_inputs", return_value=self.names))
        self.batch = dict(id="nest-012345abcdef", storage="nest012345abcdef", workers=azure.plan(),
                          solvers=list(azure.SOLVERS), code_sha256={}, uv_lock_sha256="lock", archive_sha256="source",
                          project_commit="test", dataset_commit=None, project_dirty=False)
        self.folder = self.root / self.batch["id"]
        write_json(self.folder / "batch.json", self.batch)
        self.square = [[0, 0], [100, 0], [100, 100], [0, 100]]
        for name in self.names:
            write_json(self.root / name, dict(L=1000, W=400, pieces=[dict(id="p", quantity=1, vertices=self.square)]))

    def export(self, part, solver):
        run = runner.run_dir(part, solver) / "test"
        params = dict(SOLVER_PARAMETERS[solver])
        if solver in SPARROW_SOLVERS:
            params["num_workers"] = 2
        inputs = bench.partition(self.names, azure.shard(part))
        meta = dict(checkpoint_version=1, split=azure_plan.split_for(self.batch["solvers"]), batch_id=self.batch["id"], solver=solver,
                    seed=0, angles={}, timeout_s=120, solver_budget_s=108.0, jobs=1, requested_jobs=1,
                    solver_parameters=params, python="3.14", libraries={}, machine="x86_64", uv_lock_sha256="lock",
                    code_sha256={}, dataset_commit=None, project_commit=None, project_dirty=False, run_id="test",
                    shard=azure.shard(part), started_at_utc="20260101", platform="Linux", processor=None,
                    inputs=inputs, input_sha256=bench.input_digests(inputs), compare_run=None)
        meta["settings_sha256"] = bench.settings_hash(meta)
        write_json(run / "run.json", meta)
        rows = []
        for folder in ("cases", "placements", "attempts"):
            (run / folder).mkdir()
        for name in inputs:
            file = Path(name).name
            i = int(Path(name).stem.split("_")[-1])
            j = self.batch["solvers"].index(solver)
            status = "timeout" if i == j == 0 else "ok"
            n = 0 if status == "timeout" else (i + j) % 3 + 1
            row = dict(input=name, sha256=meta["input_sha256"][name], status=status, n=n, upper_bound=40,
                       n_over_bound=n/40, WA=400000 - 10000*n, util=n/40, seconds=120 if not n else 10,
                       checker_seconds=.02 if n else None, detail="limit" if not n else "")
            rows.append(row)
            write_json(run / "cases" / file, row)
            if n:
                places = [dict(set_id=k+1, piece_id="p", vertices=[[x + k*120, y] for x, y in self.square])
                          for k in range(n)]
                write_json(run / "placements" / file, dict(placements=places))
                step = dict(stage="1A", n=n, seconds=3+j, checker_calls=1, checker_seconds=.01,
                            improvements=[dict(target=n, accepted_elapsed_s=3+j)])
                write_json(run / "attempts" / file, dict(best_n=n, initial_n=n, best_elapsed_s=3+j,
                                                         initial_steps=[step], attempts=[]))
        bench.finish_run(run, rows, meta)
        return run

    def test_collect_eight_machines_report_and_monitor(self):
        self.collect_and_review(azure.SOLVERS)

    def test_v4_eight_machines_report_and_monitor(self):
        solvers = azure.SUITES["v4"]
        self.batch["solvers"] = list(solvers)
        write_json(self.folder / "batch.json", self.batch)
        for solver in solvers:
            args = runner.command(self.batch["id"], 1, solver, [2, 3], None)
            self.assertEqual(args[-2:], ["--num-workers", "2"])
            with patch.object(bench, "benchmark", return_value=False) as capture:
                self.assertEqual(main(args[args.index("bench"):]), 0)
                self.assertEqual(capture.call_args.args[1], solver)
        with patch.object(runner.os, "sched_getaffinity", create=True, return_value={2, 3, 6, 7}), \
                patch.object(runner, "run_part") as run, patch.object(runner, "package") as package:
            runner.run(self.batch["id"], 1, "v4")
            self.assertEqual([c.args[3] for c in run.call_args_list], [solvers, solvers])
            self.assertEqual(package.call_args.args[-1], solvers)
            live = read_json(runner.ROOT / "live.json")
            self.assertEqual(set(live["solvers"]), set(solvers))
        self.collect_and_review(solvers)

    def test_pilot_upload_merge_and_groups(self):
        self.check_dev_hard(azure.SUITES["pilot"])

    def test_v5_upload_merge_and_groups(self):
        self.check_dev_hard(azure.SUITES["v5"])

    def test_single_v51_train(self):
        solvers = azure.SUITES["v51-train"]
        self.assertEqual(solvers, ("v5.1",))
        self.assertEqual(azure_plan.split_for(solvers), "train")
        workers = azure.plan(solvers)
        self.assertEqual(sum(w["cpus"] for w in workers), 24)
        self.assertEqual(sum(w["count"] for w in workers), self.size)
        self.batch.update(solvers=list(solvers), split="train", workers=workers)
        write_json(self.folder / "batch.json", self.batch)
        self.collect_and_review(solvers)

    def test_historical_control_is_separate_and_hash_checked(self):
        from shutil import copytree

        self.check_dev_hard(azure.SUITES["v5"])
        merged = self.folder / "merged"
        ref = self.root / "previous" / "v5.0"
        copytree(merged / "v5.2", ref)
        meta = read_json(ref / "run.json")
        meta.update(solver="v5.0", batch_id="previous", solver_parameters=SOLVER_PARAMETERS["v5.0"])
        write_json(ref / "run.json", meta)
        out = self.folder / "versus.html"
        comparison.build_comparison(merged, out, ref)
        data = read_json(out.with_suffix(".json"))
        self.assertEqual(data["config"]["reference"]["batch_id"], "previous")
        self.assertEqual(len(data["pairs"]), 6)
        self.assertEqual(data["pairs"][4]["ties"], self.size)
        self.assertEqual(len(data["groups"][0]["totals"]), 4)
        self.assertEqual(len(read_json(self.folder / "comparison.json")["solvers"]), 3)
        self.assertTrue(azure.complete(self.batch, self.folder))
        meta["input_sha256"][self.names[0]] = "different"
        write_json(ref / "run.json", meta)
        with self.assertRaisesRegex(ValueError, "hash"):
            comparison.comparison(merged, ref)

    def check_dev_hard(self, solvers):
        self.enterContext(patch.object(azure_plan, "PILOT_COUNT", self.size))
        parts = {"dev-hard": self.names, "dev": self.names[:24], "hard": self.names[20:]}
        self.enterContext(patch.object(bench, "split_inputs", side_effect=parts.__getitem__))
        self.batch.update(solvers=list(solvers), split="dev-hard", workers=list(azure.machines(solvers)))
        write_json(self.folder / "batch.json", self.batch)
        self.collect_and_review(solvers)
        data = read_json(self.folder / "comparison.json")
        self.assertEqual([s["count"] for s in data["groups"]], [24, 16])
        self.assertEqual(data["cases"][20]["groups"], ["dev", "hard"])
        for group in data["groups"]:
            for pair in group["pairs"]:
                self.assertEqual(sum(pair[k] for k in ("wins", "ties", "losses")), group["count"])

    def test_mixed_suite_rejected(self):
        self.batch["solvers"][0] = "v4.1"
        write_json(self.folder / "batch.json", self.batch)
        with self.assertRaisesRegex(ValueError, "suite"):
            azure.local_batch(self.batch["id"])

    def collect_and_review(self, solvers):
        for worker in self.batch["workers"]:
            for part in worker["parts"]:
                for solver in solvers:
                    run = self.export(part, solver)
                    (run / "cases/tmp-half-written").write_text("{")
            runner.package(self.batch["id"], worker, self.folder / (worker["name"] + ".tgz"), solvers)

        def uploaded(_, worker):
            return bench.checksum(self.folder / (worker["name"] + ".tgz"))

        with patch.object(azure, "status", side_effect=uploaded):
            self.assertEqual(azure.collect(self.batch, False), 1)  # one scored timeout
        self.assertTrue(azure.complete(self.batch, self.folder))
        data = read_json(self.folder / "comparison.json")
        self.assertEqual([r["solver"] for r in data["solvers"]], list(solvers))
        self.assertEqual(len(data["config"]["shard_runs"]), 12)
        if len(solvers) == 1:
            self.assertEqual(data["pairs"], [])
            self.assertEqual(data["solvers"][0]["timeouts"], 1)
            frame = Cloud(self.batch["id"]).read()
            self.assertEqual((frame.phase, frame.done, frame.total), ("done", self.size, self.size))
            self.assertIn("v5.1", (self.folder / "report.html").read_text())
            return
        self.assertEqual([s["timeouts"] for s in data["solvers"]], [1, 0, 0])
        self.assertEqual(len(data["pairs"]), 3)
        for pair in data["pairs"]:
            self.assertEqual(sum(pair[k] for k in ("wins", "ties", "losses")), self.size)
            self.assertEqual(pair["delta_WA"], data["solvers"][pair["a"]]["wa"] - data["solvers"][pair["b"]]["wa"])
        self.assertEqual(data["oracle"], self.size*370000)
        self.assertEqual(data["series"][0]["wa"], data["series"][-1]["wa"])
        page = (self.folder / "report.html").read_text()
        payload = json.loads(page.split('id="comparison-data">')[1].split("</script>")[0])
        self.assertIsNone(payload["images"]["demo_0000"][0])
        self.assertIn("svg", payload["images"]["demo_0000"][1])
        frame = Cloud(self.batch["id"]).read()
        self.assertEqual((len(frame.nodes), frame.phase, frame.done, frame.total), (8, "done", 3*self.size, 3*self.size))
        self.assertEqual(render(frame, ["results"], 110).count("ΔWA"), 3)
        merged = self.folder / "merged"
        (merged / solvers[0] / "attempts/demo_0001.json").unlink()
        self.assertEqual(comparison.comparison(merged)["series"][0]["count"], self.size-1)
        meta = merged / solvers[1] / "run.json"
        write_json(meta, read_json(meta) | dict(seed=1))
        with self.assertRaisesRegex(ValueError, "conditions"):
            comparison.comparison(merged)
        write_json(meta, read_json(meta) | dict(seed=0))

    def test_affinity_rotation_resume_and_worker_limits(self):
        worker = self.batch["workers"][0]
        with patch.object(runner.os, "sched_getaffinity", create=True, return_value={2, 3, 6, 7}), \
                patch.object(runner, "run_part") as do, patch.object(runner, "package"):
            runner.run(self.batch["id"], 1)
            self.assertCountEqual([(c.args[1], c.args[2]) for c in do.call_args_list], [(1, [2, 3]), (5, [6, 7])])
        for solver in azure.SOLVERS:
            args = runner.command(self.batch["id"], 1, solver, [2, 3], None)
            self.assertEqual(args[:3], ["taskset", "--cpu-list", "2,3"])
            with patch.object(bench, "benchmark", return_value=False) as mock_bench:
                self.assertEqual(main(args[args.index("bench"):]), 0)
                params = mock_bench.call_args
                self.assertEqual(params.args[:5], ("train", solver, 0, {}, 120))
                self.assertEqual(params.args[-2:], (1, 2 if solver in SPARROW_SOLVERS else None))
                self.assertEqual(params.kwargs["shard"], "1/12")
                self.assertEqual(params.kwargs["batch_id"], self.batch["id"])
            self.assertEqual(args[args.index("--jobs")+1], "1")
            self.assertEqual("--num-workers" in args, solver != "py-strip-v3")
            if solver in SPARROW_SOLVERS:
                self.assertEqual(args[args.index("--num-workers")+1], "2")
        runs = [self.export(1, solver) for solver in azure.order(1)]
        partial = runs[1] / "summary.json"
        summary = read_json(partial)
        partial.unlink()

        def finish_resume(args, *, check):
            self.assertFalse(check)
            write_json(partial, summary)
            return subprocess.CompletedProcess(args, 1)

        with patch.object(runner.subprocess, "run", side_effect=finish_resume) as execute:
            runner.run_part(self.batch["id"], worker["parts"][0], [2, 3])
            execute.assert_called_once()
            self.assertEqual(execute.call_args.args[0][-2:], ["--resume", str(runs[1])])
        path = runs[0] / "run.json"
        meta = read_json(path)
        meta["solver_parameters"]["num_workers"] = 3
        meta["settings_sha256"] = bench.settings_hash(meta)
        write_json(path, meta)
        with self.assertRaisesRegex(ValueError, "solver_parameters"):
            runner.existing(self.batch["id"], 1, azure.SOLVERS[0])

    def test_runner_stops_on_wrong_cpu_count_or_missing_result(self):
        with patch.object(runner.os, "sched_getaffinity", create=True, return_value={0, 1}), \
                patch.object(runner.subprocess, "run") as execute:
            with self.assertRaisesRegex(RuntimeError, "Expected 4"):
                runner.run(self.batch["id"], 1)
            execute.assert_not_called()
            execute.return_value = subprocess.CompletedProcess([], 1)
            with self.assertRaisesRegex(ValueError, "Incomplete"):
                runner.run_part(self.batch["id"], 1, [0, 1])
            execute.return_value = subprocess.CompletedProcess([], 2)
            with self.assertRaisesRegex(RuntimeError, "failed"):
                runner.run_part(self.batch["id"], 1, [0, 1])

    def test_live_snapshot_two_concurrent_shards_per_large_vm(self):
        snapshots = {}
        for worker in self.batch["workers"]:
            for part in worker["parts"]:
                path = runner.run_dir(part, azure.order(part)[0]) / "test/.live.json"
                count = len(bench.partition(self.names, azure.shard(part)))
                sample = Sample(count, shard=azure.shard(part), batch_id=self.batch["id"], done=1, ok=1, seconds=2)
                sample.active[f"case_{part}"] = dict(stage="running")
                write_json(path, asdict(sample))
            runner.snapshot(self.batch["id"], worker)
            snapshots[worker["name"]] = read_json(runner.ROOT / "live.json")

        def send(_, worker, name, dest, **kwargs):
            self.assertEqual(name, "live.json")
            write_json(dest, snapshots[worker["name"]])

        with patch.object(azure, "download", side_effect=send):
            frame = Cloud(self.batch["id"]).read()
            self.assertEqual((len(frame.nodes), frame.done, frame.total), (8, 12, self.size*3))
            self.assertEqual(sum(len(n.active) for n in frame.nodes.values()), 12)
            self.assertGreater(frame.eta, 0)
            for solver in azure.SOLVERS:
                self.assertEqual(sum(n.solvers[solver]["done"] for n in frame.nodes.values()), 4)
            snapshots["nest-1"]["solvers"][azure.SOLVERS[0]]["done"] += 1
            self.assertEqual(next(iter(Cloud(self.batch["id"]).read().nodes.values())).status, "offline")
