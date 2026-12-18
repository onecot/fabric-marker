"""Offline tests only. No Azure session, native solver, or benchmark required."""

import csv
import io
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import asdict
from pathlib import Path
from threading import Event
from time import time
from unittest.mock import patch

from experiments import azure
from experiments.monitor.cloud import Cloud, read_worker
from experiments.monitor.demo import Demo
from experiments.monitor.local import Local
from experiments.monitor.terminal import layout, render
from experiments.telemetry import RunMonitor, Sample
from main import main
from nesting.model import read_json, write_json


def row(i, status="ok"):
    return dict(input=f"set_{i:06}.json", status=status, n=1, upper_bound=2, seconds=9,
                checker_seconds=1, WA=2e6 if status == "ok" else 8e6, util=.75 if status == "ok" else 0)


class MonitorTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(azure, "RUNS", self.root))
        self.enterContext(patch.object(azure, "az", side_effect=AssertionError("No Azure calls")))
        self.enterContext(patch("experiments.bench.run_case", side_effect=AssertionError("No solver calls")))
        self.workers = [dict(name=f"nest-{i}", index=i, count=2, shard=f"{i}/4", region=r)
                        for i, r in enumerate(azure.REGIONS, 1)]
        self.batch = dict(id="nest-012345abcdef", storage="nest012345abcdef", workers=self.workers)
        self.folder = self.root / self.batch["id"]
        self.meta = dict(solver="sparrow-hybrid", split="train", jobs=2,
                         inputs=[row(i)["input"] for i in range(8)])
        write_json(self.folder / "batch.json", self.batch)

    def test_demo_is_finite_and_independent_of_layout(self):
        demo = Demo()
        frames = [demo.read() for _ in range(27)]
        self.assertEqual([f.done for f in frames], sorted(f.done for f in frames))
        self.assertEqual((frames[0].done, frames[-1].done), (0, 3000))
        self.assertIsNone(frames[10].eta)
        self.assertEqual(frames[22].phase, "ready")
        self.assertEqual([s.total for s in frames[22].nodes.values()], [501] * 4 + [249] * 4)
        self.assertEqual(frames[22].done, 3000)
        self.assertEqual(frames[-1].phase, "done")
        self.assertEqual(render(frames[-1], ["results"], 120).count("ΔWA"), 3)
        for frame in frames:
            for width, height in ((40, 15), (80, 23), (145, 35)):
                screen = render(frame, layout(None), width, height)
                self.assertLessEqual(len(screen.splitlines()), height)
                self.assertTrue(all(len(s) < width for s in screen.splitlines()))
                self.assertIn("MÔ PHỎNG", screen)
        output = io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(main(["monitor", "demo", "--once", "--panels", "cases,summary"]), 0)
        text = output.getvalue()
        self.assertNotIn("\x1b", text)
        self.assertNotIn("indonesiacentral", text)
        self.assertLess(text.index("set_"), text.index("Tổng quan"))
        with redirect_stderr(io.StringIO()):
            for args in (["demo", "--panels", "unknown"], ["local"], ["azure", "../dir"],
                         ["demo", "--interval", "nan"], ["demo", "--panels", "cases,cases"]):
                self.assertEqual(main(["monitor", *args, "--once"]), 2)

    def test_tty_restores_cursor_on_interrupt(self):
        output = io.StringIO()
        with redirect_stdout(output), patch.object(output, "isatty", return_value=True), \
                patch.dict(os.environ, TERM="xterm"), patch("experiments.monitor.terminal.sleep",
                                                           side_effect=KeyboardInterrupt):
            self.assertEqual(main(["monitor", "demo"]), 0)
        self.assertIn("\x1b[?25l", output.getvalue())
        self.assertTrue(output.getvalue().endswith("\x1b[?25h\n"))

    def test_live_progress_resume_pause_and_stale_data(self):
        write_json(self.root / "run.json", self.meta)
        writer = RunMonitor(self.root, self.meta, [row(0), row(1, "timeout")])
        writer.begin("set_000002")
        relay = []
        observe = writer.observe("set_000002", relay.append)
        observe("[set_000002] Sparrow target=3 attempt=1 | best=2 | 10s elapsed")
        writer.publish()
        local = Local(self.root)
        sample = local.read().nodes["local"]
        self.assertEqual(sample.active["set_000002"]["best"], 2)
        self.assertEqual(len(relay), 1)
        self.assertEqual((sample.ok, sample.timeouts, sample.eta), (1, 1, 30))
        self.assertEqual((sample.wa, sample.area), (10e6, 16e6))
        with patch("experiments.monitor.local.time", return_value=sample.updated + 12):
            self.assertEqual(local.read().phase, "stale")
        writer.record(row(2, "invalid"))
        writer.publish("paused")
        frame = local.read()
        self.assertEqual((frame.phase, frame.done, frame.nodes["local"].errors), ("paused", 3, 1))
        self.assertFalse(frame.nodes["local"].active)
        with patch("experiments.telemetry.write_json", side_effect=OSError("busy")):
            writer.publish("complete")
        self.assertEqual(read_json(self.root / ".live.json")["status"], "paused")

    def test_worker_cache_and_mismatched_identity(self):
        worker = self.workers[0]
        sample = Sample(2, shard="1/4", batch_id=self.batch["id"], updated=time())
        sample.add(row(0))
        def live(batch, w, name, path, **kw):
            write_json(path, asdict(sample))

        with patch.object(azure, "download", side_effect=live), patch.object(azure, "worker_status") as status:
            current = read_worker(self.batch, worker, None)
            self.assertEqual(current.status, "running")
            status.assert_not_called()
            sample.updated -= 120
            status.return_value = "running 1/2"
            self.assertEqual(read_worker(self.batch, worker, current).status, "stale")
            status.return_value = "stopped (running 1/2)"
            self.assertEqual(read_worker(self.batch, worker, current).status, "stopped")
            sample.shard = "2/4"
            self.assertEqual(read_worker(self.batch, worker, current).status, "offline")
        with patch.object(azure, "download", side_effect=RuntimeError("unavailable")):
            cached = read_worker(self.batch, worker, current)
            self.assertEqual((cached.done, cached.status, cached.eta), (1, "offline", None))

    def test_one_slow_region_does_not_block_live_views(self):
        release = Event()

        def download(batch, worker, name, path, **kwargs):
            if worker["index"] == 1:
                release.wait(3)
            sample = Sample(2, jobs=2, shard=worker["shard"], batch_id=batch["id"], updated=time())
            sample.add(row(worker["index"] - 1))
            write_json(path, asdict(sample))

        with patch.object(azure, "download", side_effect=download):
            cloud = Cloud(self.batch["id"], background=True)
            try:
                cloud.read()
                for region, pending in list(cloud.pending.items()):
                    if region != azure.REGIONS[0]:
                        pending.result(timeout=2)
                self.assertEqual(cloud.read().done, 3)
            finally:
                release.set()
                for pending in cloud.pending.values():
                    pending.result(timeout=2)
            frame = cloud.read()
            self.assertEqual(frame.done, 4)
            self.assertEqual(frame.eta, 5)

    def test_local_steps_legacy_blob_and_final_merged_results(self):
        azure.record_step(self.batch, "provision", "VM ready", self.workers[0])
        source = Cloud(self.batch["id"])
        self.assertEqual(source.read().phase, "provision")
        azure.record_step(self.batch, "run", "VMs running")
        with patch.object(azure, "download", side_effect=RuntimeError("BlobNotFound")), \
                patch.object(azure, "worker_status", return_value="running 1/2") as status:
            self.assertEqual(source.read().done, 4)
            self.assertEqual(source.read().done, 4)
            self.assertEqual(status.call_count, 4)
            source.next_poll = 0
            status.return_value = "0" * 64
            ready = source.read()
            self.assertEqual((ready.phase, ready.done), ("ready", 8))
            self.assertEqual(sum(s.scored for s in ready.nodes.values()), 0)
            azure.record_step(self.batch, "download", "Downloaded", self.workers[0])
            self.assertEqual(source.read().nodes[azure.REGIONS[0]].status, "verified")

        dest = self.folder / "merged"
        write_json(dest / "run.json", self.meta)
        write_json(dest / "summary.json", {"cases": 8})
        with (dest / "results.csv").open("w", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(row(0)))
            writer.writeheader()
            for i in range(8):
                writer.writerow(row(i, "timeout" if i == 6 else "ok"))
        final = Cloud(self.batch["id"]).read()
        self.assertEqual((final.done, final.phase), (8, "done"))
        self.assertEqual(final.nodes[azure.REGIONS[2]].timeouts, 1)
        self.assertEqual(Local(dest).read().nodes["local"].wa, 22e6)
