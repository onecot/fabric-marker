"""No credentials, Azure API calls or solver processes required."""

import contextlib
import io
import json
import os
import shutil
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from experiments import azure, bench
from nesting.model import read_json


class AzureTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(azure, "RUNS", self.root))
        self.enterContext(patch.object(azure, "check_dataset"))
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        self.enterContext(contextlib.redirect_stderr(io.StringIO()))
        self.az = self.enterContext(patch.object(azure, "az", side_effect=self.fake_az))
        self.batch_id = "nest-012345abcdef"
        self.folder = self.root / self.batch_id
        self.enterContext(patch.object(azure.secrets, "token_hex", return_value="012345abcdef"))
        self.quota = 6
        self.bad_region = None
        self.guard_ready = True
        self.guard_checks = []
        self.scripts = []
        self.commands = []

    def fake_az(self, *args, **kwargs):
        self.commands.append(args)
        if args[:2] == ("account", "show"):
            return dict(state="Enabled", name="Azure for Students", id="student")
        if args[:2] == ("provider", "show"):
            return {"registrationState": "Registered"}
        if args[:2] == ("vm", "list-skus"):
            size = args[args.index("--size") + 1]
            cpus = next(w["cpus"] for w in azure.machines() if w["size"] == size)
            return [dict(name=size, family=size, restrictions=[], capabilities=[
                dict(name="vCPUs", value=str(cpus)), dict(name="CpuArchitectureType", value="x64")])]
        if args[:2] == ("vm", "list-usage"):
            families = {w["size"] for w in azure.machines() if w["region"] in args}
            return [dict(name={"value": name}, limit=self.quota, currentValue=0) for name in (*families, "cores")]
        if args[:2] == ("network", "list-usages"):
            return [dict(name={"value": "StandardPublicIPAddresses"}, limit=2, currentValue=0)]
        if args[:3] == ("vm", "image", "show"):
            return dict(architecture="x64")
        if args[:2] == ("group", "exists"):
            return False
        if args[:2] == ("group", "show"):
            return {"tags": {"nestingBatch": self.batch_id}}
        if args[:3] in (("storage", "account", "create"), ("ad", "signed-in-user", "show")):
            return {"id": "id"}
        if args[:2] == ("vm", "create") and self.bad_region in args:
            raise RuntimeError("capacity")
        if args[:2] == ("vm", "show"):
            return {"identity": {"principalId": "identity"}, "id": "/subscriptions/test/resource/vm"}
        if args[:3] == ("vm", "run-command", "invoke"):
            script = Path(args[args.index("--scripts") + 1][1:]).read_text()
            if "GUARD_READY" in script:
                self.guard_checks.append(script)
                return {"value": [{"message": "GUARD_READY" if self.guard_ready else "timer failed"}]}
            self.scripts.append(script)
            return {"value": [{"message": "WORKER_STARTED"}]}
        if not kwargs.get("quiet"):
            raise AssertionError(args)

    def test_no_implicit_mutation(self):
        for args in ([], ["plan"]):
            self.assertEqual(azure.main(args), 0)
        for args in (["start"], ["resume", self.batch_id, "--part", "1"], ["cleanup", self.batch_id]):
            with self.assertRaises(SystemExit):
                azure.main(args)
        self.az.assert_not_called()
        self.assertEqual(azure.main(["check"]), 0)
        self.assertEqual(len([c for c in self.commands if c[:2] == ("vm", "list-skus")]), 8)
        self.quota = 2
        self.assertEqual(azure.main(["start", "--execute"]), 2)
        self.assertFalse(self.folder.exists())
        self.assertTrue(all(c[1] in ("show", "list-skus", "list-usage", "list-usages", "image") for c in self.commands))

    def test_check_handles_azure_cli_string_counters(self):
        def cli(*args, **kwargs):
            rows = self.fake_az(*args, **kwargs)
            if args[:2] == ("vm", "list-usage"):
                for row in rows:
                    row.update(limit=str(self.quota), currentValue="1")
            return rows

        self.az.side_effect = cli
        self.quota = 7
        self.assertEqual(azure.main(["check"]), 0)
        self.quota = 4
        with self.assertRaisesRegex(ValueError, "found 3"):
            azure.preflight("Azure for Students")

    def test_check_lists_all_location_problems_and_ignores_zone_only_restrictions(self):
        def cli(*args, **kwargs):
            result = self.fake_az(*args, **kwargs)
            if args[:4] == ("provider", "show", "-n", "Microsoft.Network"):
                result["resourceTypes"] = [dict(resourceType="virtualNetworks", locations=["Japan East"])]
            if args[:2] == ("vm", "list-skus"):
                region = args[args.index("--location") + 1]
                kind = "Location" if region in ("indonesiacentral", "malaysiawest") else "Zone"
                result[0]["restrictions"] = [dict(type=kind, reasonCode="NotAvailableForSubscription")]
            return result

        self.az.side_effect = cli
        with self.assertRaises(ValueError) as caught:
            azure.preflight("Azure for Students")
        problems = str(caught.exception)
        self.assertEqual(problems.count("NotAvailableForSubscription"), 4)
        self.assertEqual(problems.count("Microsoft.Network/virtualNetworks"), 3)
        self.assertNotIn("japaneast", problems)
        self.assertEqual(len([c for c in self.commands if c[:2] == ("vm", "list-skus")]), 8)
        self.assertTrue(all(c[1] in ("show", "list-skus", "list-usage", "list-usages", "image") for c in self.commands))

    def test_combined_vm_family_and_public_ip_limits(self):
        def shared(*args, **kwargs):
            rows = self.fake_az(*args, **kwargs)
            if args[:2] == ("vm", "list-skus"):
                rows[0]["family"] = "shared"
            if args[:2] == ("vm", "list-usage"):
                rows.append(dict(name={"value": "shared"}, limit=4, currentValue=0))
            if args[:2] == ("network", "list-usages"):
                rows[0]["currentValue"] = 1
            return rows

        self.az.side_effect = shared
        with self.assertRaises(ValueError) as caught:
            azure.preflight("Azure for Students")
        self.assertIn("need 6 shared vCPUs, found 4", str(caught.exception))
        self.assertIn("need 2 public IPs, found 1", str(caught.exception))

    @staticmethod
    def mock_archive(path, split="train"):
        path.write_bytes(b"mock source")
        return bench.checksum(path)

    def simulate_start(self, suite="classic"):
        with patch.object(azure, "bundle", side_effect=self.mock_archive), patch.object(bench, "commit"), \
                patch.object(bench, "project_dirty", return_value=True), patch("subprocess.run") as run:
            bench.commit.return_value = "commit"
            rc = azure.main(["start", "--execute", "--suite", suite])
            self.assertEqual(run.call_count, 1)
            self.assertEqual(run.call_args.args[0][0], "ssh-keygen")
            return rc

    def test_v4_suite_passed_to_all_guests(self):
        self.assertEqual(self.simulate_start("v4"), 0)
        self.assertEqual(azure.local_batch(self.batch_id)["solvers"], list(azure.SUITES["v4"]))
        self.assertEqual(len(self.scripts), 8)
        for script in self.scripts:
            self.assertRegex(script, r"ExecStart=/usr/local/bin/nest-worker .+ v4\n")

    def test_reuse_keeps_older_files_and_refuses_running_machines(self):
        new_id = "nest-123456abcdef"
        workers = azure.plan(azure.SUITES["pilot"])
        machines = [dict(name=w["name"], location=w["region"], hardwareProfile=dict(vmSize=w["size"]),
                         powerState="VM deallocated") for w in workers]
        parent = dict(id=self.batch_id, subscription="student", storage=self.batch_id.replace("-", ""),
                      guard_sha256=bench.checksum(azure.GUARD), solvers=list(azure.SUITES["pilot"]),
                      split="dev-hard", workers=workers)
        azure.write_json(self.folder / "batch.json", parent)
        def existing(*args, **kwargs):
            if args[:3] == ("storage", "account", "show"):
                return dict(allowBlobPublicAccess=False, allowSharedKeyAccess=False, enableHttpsTrafficOnly=True)
            if args[:2] == ("vm", "list"):
                return machines
            return self.fake_az(*args, **kwargs)
        self.az.side_effect = existing
        args = ["--suite", "v5", "--reuse", self.batch_id]
        with patch.object(azure, "complete", return_value=True), patch.object(azure, "bundle", self.mock_archive), \
                patch.object(azure.secrets, "token_hex", return_value=new_id[5:]):
            machines[0]["powerState"] = "VM running"
            self.assertEqual(azure.main(["start", *args, "--execute"]), 2)
            machines[0]["powerState"] = "VM deallocated"
            self.assertEqual(azure.main(["check", *args]), 0)
            self.assertEqual(azure.main(["check", "--suite", "v51-train", "--reuse", self.batch_id]), 0)
            self.assertFalse(any(c[:2] == ("vm", "start") for c in self.commands))
            self.assertEqual(azure.main(["start", *args, "--execute"]), 0)
        batch = azure.read_batch(new_id)
        self.assertEqual(batch["reuse"], self.batch_id)
        self.assertEqual(len(self.guard_checks), 8)
        self.assertEqual(len(self.scripts), 8)
        for script in self.scripts:
            self.assertIn(f"Environment=HOME=/home/nestbench/{new_id}", script)
            self.assertIn(f"/{new_id} ", script)
            self.assertIn("RuntimeMaxSec=2h", script)
        uploads = [c for c in self.commands if c[:3] == ("storage", "blob", "upload")]
        self.assertEqual(len(uploads), 8)
        self.assertTrue(all(f"{new_id}/source.tgz" in c for c in uploads))
        azure.download(batch, workers[0], "status.txt", self.root / "status")
        self.assertIn(f"{new_id}/status.txt", self.commands[-1])
        self.assertEqual(azure.main(["cleanup", new_id, "--execute"]), 2)
        self.assertFalse(any("create" in c or "delete" in c for c in self.commands))

    def test_permissions_can_propagate_after_container_succeeds(self):
        batch = dict(id=self.batch_id, workers=[dict(name="nest-1")])
        denied = RuntimeError("az storage blob: You do not have the required permissions needed")
        with patch.object(azure, "storage", side_effect=[None, denied, None]) as calls, \
                patch.object(azure.time, "sleep") as wait:
            azure.upload_sources(batch, Path("source.tgz"), ())
            self.assertEqual([c.args[1:3] for c in calls.call_args_list],
                             [("container", "create"), ("blob", "upload"), ("blob", "upload")])
            self.assertEqual(calls.call_args.args[-2:], ("--overwrite", "false"))
            wait.assert_called_once()
        for message, expected_calls in (("403", 61), ("archive missing", 1)):
            with patch.object(azure, "storage", side_effect=RuntimeError(message)) as calls, \
                    patch.object(azure.time, "sleep"), self.assertRaises(RuntimeError):
                azure.setup_storage_call(batch, "container", "create")
            self.assertEqual(calls.call_count, expected_calls)

    def interrupted_upload(self):
        with patch.object(azure, "upload_sources", side_effect=RuntimeError("permission denied")):
            # Fail after creating storage but before generating SSH keys or provisioning VMs.
            with patch.object(azure, "bundle", side_effect=self.mock_archive), \
                    patch.object(bench, "commit", return_value="commit"), \
                    patch.object(bench, "project_dirty", return_value=False):
                self.assertEqual(azure.main(["start", "--suite", "v4", "--execute"]), 2)
        self.commands.clear()
        store = dict(name=self.batch_id.replace("-", ""), type="Microsoft.Storage/storageAccounts",
                     id="account-id", enableHttpsTrafficOnly=True, allowBlobPublicAccess=False, allowSharedKeyAccess=False)
        self.resources = [store]
        self.remote = b"mock source"
        self.blobs = ["source.tgz"]

        def existing(*args, **kwargs):
            if args[:2] == ("resource", "list"):
                return self.resources
            if args[:3] == ("storage", "account", "show"):
                return store
            if args[:3] == ("storage", "container", "list"):
                return ["nest-1", "nest-2"]
            if args[:3] == ("storage", "blob", "list"):
                return self.blobs if "nest-1" in args else []
            if args[:3] == ("storage", "blob", "download"):
                Path(args[args.index("-f") + 1]).write_bytes(self.remote)
                return
            return self.fake_az(*args, **kwargs)

        self.az.side_effect = existing
        return ["retry-upload", self.batch_id]

    def test_retry_upload_verifies_and_reuses_original_archive(self):
        args = self.interrupted_upload()
        with patch.object(azure, "bundle", side_effect=AssertionError("Repacked source")), \
                patch("subprocess.run") as keygen:
            self.assertEqual(azure.main(args), 0)
            keygen.assert_not_called()
            self.assertFalse(any("create" in c or "upload" in c for c in self.commands))
            self.assertEqual(azure.main([*args, "--execute"]), 0)
            self.assertEqual(len(self.scripts), 8)
            self.assertTrue(all(" v4\n" in script for script in self.scripts))
            self.assertEqual(len(self.guard_checks), 8)
            uploads = [c for c in self.commands if c[:3] == ("storage", "blob", "upload")]
            self.assertEqual([c[c.index("-c")+1] for c in uploads], [f"nest-{i}" for i in range(2, 9)])
            self.assertFalse(any(c[:2] == ("group", "create") for c in self.commands))
            self.assertEqual(azure.main([*args, "--execute"]), 2)
            keygen.assert_called_once()

    def test_retry_upload_rejects_other_resources_or_mismatched_sources(self):
        args = [*self.interrupted_upload(), "--execute"]
        with patch.object(azure, "deploy", side_effect=AssertionError("Unsafe recovery")):
            self.resources.append(dict(type="Microsoft.Compute/virtualMachines", name="nest-1"))
            self.assertEqual(azure.main(args), 2)
            self.resources.pop()
            self.blobs.append("status.txt")
            self.assertEqual(azure.main(args), 2)
            self.blobs.pop()
            self.remote = b"different"
            self.assertEqual(azure.main(args), 2)
            (self.folder / "source.tgz").write_bytes(b"different")
            self.assertEqual(azure.main(args), 2)

    def test_provision_barrier_and_privileges(self):
        self.assertEqual(self.simulate_start(), 0)
        self.assertEqual(len(self.scripts), 8)
        self.assertEqual(len(self.guard_checks), 8)
        self.assertFalse(any("auto-shutdown" in c or "Microsoft.DevTestLab" in c for c in self.commands))
        vm_creates = [c for c in self.commands if c[:2] == ("vm", "create")]
        self.assertEqual({c[c.index("--location")+1] for c in vm_creates}, set(azure.REGIONS))
        for cmd in vm_creates:
            self.assertEqual(cmd[cmd.index("--nsg-rule")+1], "NONE")
            self.assertEqual(cmd[cmd.index("--custom-data")+1], azure.GUARD)
            expected = next(w["size"] for w in azure.plan() if w["name"] == cmd[cmd.index("-n")+1])
            self.assertEqual(cmd[cmd.index("--size")+1], expected)
        scopes = [c[c.index("--scope")+1] for c in self.commands if c[:2] == ("role", "assignment")]
        self.assertEqual(len([s for s in scopes if "/containers/nest-" in s]), 8)
        for worker in azure.plan():
            args = f"{self.batch_id} {worker['index']} {worker['count']}"
            self.assertTrue(any(args in s for s in self.scripts))
        for script in self.scripts:
            self.assertLess(script.index("is-active --quiet nest-deallocate.timer"),
                            script.index("systemctl start nesting.service"))
            self.assertIn("RuntimeMaxSec=9h30min", script)
            self.assertNotIn("enable nesting.service", script)
            self.assertIn("OnSuccess=nest-deallocate.service", script)
            self.assertIn("OnFailure=nest-deallocate.service", script)
        # Only syntax check: never execute a generated command.
        if shutil.which("bash") and shutil.which("sh"):
            subprocess.run(["bash", "-n", azure.WORKER], check=True)
            subprocess.run(["bash", "-n", azure.GUARD], check=True)
            subprocess.run(["sh", "-n"], input=self.guard_checks[0], text=True, check=True)
            subprocess.run(["sh", "-n"], input=self.scripts[0], text=True, check=True)
        self.assertEqual(azure.main(["cleanup", self.batch_id, "--execute"]), 2)
        self.assertFalse(any(c[:2] == ("group", "delete") for c in self.commands))

    def test_capacity_failure_deallocates_and_never_launches(self):
        self.bad_region = azure.REGIONS[2]
        self.assertEqual(self.simulate_start(), 2)
        self.assertEqual(len([c for c in self.commands if c[1] == "deallocate"]), 8)
        self.assertFalse(self.scripts)

    def test_guard_failure_prevents_workers_and_requests_deallocation(self):
        self.guard_ready = False
        self.assertEqual(self.simulate_start(), 2)
        self.assertFalse(self.scripts)
        self.assertEqual(len([c for c in self.commands if c[1] == "deallocate"]), 8)

    def test_guard_only_probes_with_get_and_targets_its_own_vm(self):
        # Read the embedded IMDS client, never install anything into the host's systemd.
        installer = azure.GUARD.read_text(encoding="utf-8")
        client = installer.split("<<'PY'\n", 1)[1].split("\nPY\n", 1)[0]
        self.assertIn("OnActiveSec=10h", installer)
        self.assertIn("OnUnitActiveSec=2min", installer)
        self.assertIn("Restart=on-failure", installer)
        self.assertIn("ExecStart=/usr/local/sbin/nest-deallocate --deallocate", installer)
        self.assertIn("systemctl enable --now nest-deallocate.timer", installer)
        vm = "/subscriptions/mock/resourceGroups/group/providers/Microsoft.Compute/virtualMachines/nest-1"
        requests = []

        def fake_open(req, timeout):
            requests.append((req.get_method(), req.full_url))
            if req.host == "169.254.169.254":
                self.assertEqual(req.get_header("Metadata"), "true")
                data = {"resourceId": vm} if "instance/compute" in req.full_url else {"access_token": "stub"}
            else:
                self.assertEqual(req.get_header("Authorization"), "Bearer stub")
                self.assertEqual(req.host, "management.azure.com")
                data = {"id": vm}
            response = io.BytesIO(json.dumps(data).encode())
            response.status = 202
            return response

        with patch("urllib.request.build_opener") as opener:
            opener.return_value.open.side_effect = fake_open
            namespace = {"__name__": "guard_test"}
            exec(compile(client, "nest-deallocate", "exec"), namespace)
            namespace["main"]("--check")
            self.assertEqual([method for method, _ in requests], ["GET"] * 3)
            self.assertIn(vm + "?api-version=", requests[-1][1])
            namespace["main"]("--deallocate")
            self.assertEqual(requests[-1], ("POST", f"https://management.azure.com{vm}/deallocate?api-version=2024-11-01"))
            with self.assertRaises(SystemExit):
                namespace["main"]("--other")
            self.assertEqual(len(requests), 6)

    @unittest.skipUnless(shutil.which("bash"), "requires bash")
    def test_boot_and_launch_scripts_with_fake_systemd(self):
        self.assertEqual(self.simulate_start(), 0)
        commands = self.root / "service-calls"
        # Redirect all system paths and replace administrative commands with local stand-ins.
        def shell(script, status):
            body = script.replace("/usr/local/sbin/", "$HOME/").replace("/usr/local/bin/", "$HOME/")
            body = body.replace("/etc/systemd/system/", "$HOME/")
            body = body.replace("systemctl ", "fake_systemctl ").replace("timeout ", "fake_timeout ")
            stubs = """
fake_systemctl() {
    echo "$*" >> "$HOME/service-calls"
    case "$*" in
        "is-active --quiet nesting.service") return 3 ;;
        "is-active --quiet nest-deallocate.timer") return "$TIMER" ;;
        "show -p LoadState --value nest-deallocate.service") echo loaded ;;
    esac
}
fake_timeout() { echo "$*" >> "$HOME/service-calls"; }
"""
            return subprocess.run(["bash"], input=stubs + body, text=True, cwd=self.root, capture_output=True, check=False,
                                  env={"HOME": str(self.root), "PATH": os.environ["PATH"], "TIMER": str(status)})

        self.assertEqual(shell(azure.GUARD.read_text(), 0).returncode, 0)
        self.assertIn("enable --now nest-deallocate.timer", commands.read_text())
        self.assertIn("GUARD_READY", shell(self.guard_checks[0], 0).stdout)
        self.assertIn("nest-deallocate --check", commands.read_text())
        self.assertNotEqual(shell(self.scripts[0], 3).returncode, 0)
        self.assertNotIn("start nesting.service", commands.read_text())
        self.assertIn("WORKER_STARTED", shell(self.scripts[0], 0).stdout)
        self.assertEqual(commands.read_text().count("start nesting.service"), 1)
        self.assertIn("User=nestbench", (self.root / "nesting.service").read_text())

    def test_upload_does_not_imply_deallocation(self):
        with patch.object(azure, "worker_status", return_value="a" * 64), \
                patch.object(azure, "vm_command", return_value={"statuses": [{"code": "PowerState/running"}]}), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            azure.status({}, {"region": "test", "shard": "1/4"}, show_power=True)
        self.assertIn("uploaded | power=running", out.getvalue())

    def test_only_restart_selected_stopped_part(self):
        self.assertEqual(self.simulate_start(), 0)
        self.scripts.clear()
        args = ["resume", self.batch_id, "--part", "2", "--execute"]
        with patch.object(azure, "status", return_value="running 50/250"):
            self.assertEqual(azure.main(args), 2)
        with patch.object(azure, "status", return_value="stopped (running 50/250)"):
            self.assertEqual(azure.main(args), 0)
        with patch.object(azure, "status", return_value="failed (1)"), \
                patch.object(azure, "power_state", return_value="deallocating"):
            self.assertEqual(azure.main(args), 2)
        self.assertEqual(len(self.scripts), 1)
        self.assertIn(f"{self.batch_id} 2 501", self.scripts[0])
        self.assertIn("systemctl restart nest-deallocate.timer", self.guard_checks[-1])
        self.assertEqual(len([c for c in self.commands if c[:2] == ("vm", "start")]), 1)
        self.guard_ready = False
        with patch.object(azure, "status", return_value="stopped (running 50/250)"):
            self.assertEqual(azure.main(args), 2)
        self.assertEqual(len(self.scripts), 1)
        self.assertEqual(len([c for c in self.commands if c[:2] == ("vm", "deallocate")]), 1)

    def test_cleanup_checks_ownership_and_targets_only_this_group(self):
        self.assertEqual(self.simulate_start(), 0)
        (self.folder / "merged").mkdir()
        (self.folder / "merged/summary.json").write_text('{"cases":1000}')
        args = ["cleanup", self.batch_id, "--execute"]
        with patch.object(azure, "az", return_value={"tags": {}}) as wrong_group:
            self.assertEqual(azure.main(args), 2)
            self.assertEqual(wrong_group.call_count, 1)
        self.assertEqual(azure.main(args), 2)
        for solver in azure.SOLVERS:
            run = self.folder / "merged" / solver
            run.mkdir()
            (run / "run.json").write_text(json.dumps(dict(batch_id=self.batch_id, solver=solver)))
            (run / "summary.json").write_text('{"cases":1000}')
            (run / "results.csv").write_text("input")
        self.assertEqual(azure.main(args), 2)
        (self.folder / "report.html").write_text("demo")
        comparison = dict(config={"batch_id": self.batch_id}, count=1000, solvers=[dict(solver=s) for s in azure.SOLVERS])
        (self.folder / "comparison.json").write_text(json.dumps(comparison))
        hashes = {}
        for w in azure.machines():
            archive = self.folder / (w["name"] + ".tgz")
            archive.write_bytes(b"verified fixture")
            hashes[w["name"]] = bench.checksum(archive)
        (self.folder / "checksums.json").write_text(json.dumps(hashes))
        archive.write_bytes(b"corrupt")
        self.assertEqual(azure.main(args), 2)
        archive.write_bytes(b"verified fixture")
        self.assertEqual(azure.main(args), 0)
        self.assertEqual(self.commands[-1][:4], ("group", "delete", "-n", self.batch_id))

    def test_archive_excludes_unrelated_files(self):
        with patch.object(azure, "ROOT", self.root), patch.object(bench, "ROOT", self.root):
            for file in ("main.py", "pyproject.toml", "uv.lock", ".python-version", "experiments/bench.py",
                         "dataset/test.json", ".env", "runs/secret.txt", ".git/config"):
                target = self.root / file
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text("test")
            manifest = self.root / "experiments/splits/train.txt"
            manifest.parent.mkdir()
            manifest.write_text("dataset/test.json")
            package = self.root / "source.tgz"
            self.assertEqual(azure.bundle(package), bench.checksum(package))
            with tarfile.open(package) as tar:
                self.assertEqual(set(tar.getnames()), {"main.py", "pyproject.toml", "uv.lock", ".python-version",
                                                       "experiments/bench.py", "dataset/test.json",
                                                       "experiments/splits/train.txt"})

    def test_unsafe_archive_rejected(self):
        archive = self.root / "test.tgz"
        with tarfile.open(archive, "w:gz") as package:
            package.addfile(tarfile.TarInfo("../bad.json"))
        with self.assertRaisesRegex(ValueError, "Unsafe"):
            azure.unpack(archive, self.root / "parts", {}, {})

    @unittest.skipUnless(all(shutil.which(c) for c in ("bash", "tar", "sha256sum")), "requires bash and tar")
    def test_worker_with_local_transport_and_fake_executables(self):
        # No Azure or project code is in this sandbox. The stand-in writes a mock export.
        tools = self.root / "bin"
        tools.mkdir()

        def stub(path, body):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("#!/bin/bash\nset -eu\n" + body)
            path.chmod(0o755)

        stub(tools / "uv", "test \"$1\" = sync")
        stub(tools / "taskset", "exit 1")
        stub(tools / "sleep", "/bin/sleep 0.05")
        stub(tools / "curl", """
case "$*" in
  *169.254.*) echo '{"access_token":"dummy"}' ;;
  *source.tgz*) cp "$HOME/in.tgz" source.tmp ;;
  *--upload-file*) while [[ "$1" != --upload-file ]]; do shift; done
                  if [[ "$2" == state.txt ]]; then cat "$2" >> statuses; fi
                  cp "$2" "$HOME/sent-${3##*/}" ;;
  *) exit 1 ;;
esac
""")
        stub(self.root / "project/.venv/bin/python", """
if [[ "$1" == -c ]]; then exit 0; fi
echo "$*" >> "$HOME/args"
mkdir -p runs
echo '{"done":249}' > runs/live.json
tar czf result.tgz main.py
""")
        archive = self.root / "in.tgz"
        with tarfile.open(archive, "w:gz") as package:
            package.addfile(tarfile.TarInfo("main.py"))
        for args in ([], ["v4"], ["v4"]):
            proc = subprocess.run(["bash", azure.WORKER, "https://dummy.invalid", bench.checksum(archive),
                                   self.batch_id, "8", "249", *args], timeout=10, cwd=self.root, check=False,
                                  env={"HOME": str(self.root), "PATH": f"{tools}:{os.environ['PATH']}"})
            self.assertEqual(proc.returncode, 0, (self.root / "worker.log").read_text())
        classic, first, again = (self.root / "args").read_text().splitlines()
        self.assertEqual(classic, f"-u -m experiments.azure_runner {self.batch_id} 8 classic")
        self.assertEqual(first, f"-u -m experiments.azure_runner {self.batch_id} 8 v4")
        self.assertEqual(again, first)
        self.assertIn("running 0/249", (self.root / "statuses").read_text())
        self.assertEqual((self.root / "sent-status.txt").read_text().strip(),
                         bench.checksum(self.root / "sent-result.tgz"))
        self.assertEqual(read_json(self.root / "sent-live.json"), {"done": 249})
        with tarfile.open(self.root / "sent-result.tgz") as result:
            self.assertNotIn(".live.json", result.getnames())


    def test_collect_rejects_unfinished_and_damaged_uploads(self):
        self.assertEqual(self.simulate_start(), 0)
        batch = read_json(self.folder / "batch.json")
        with patch.object(azure, "status", return_value="running 2/250"), patch.object(azure, "download") as pull:
            with self.assertRaisesRegex(ValueError, "not ready"):
                azure.collect(batch, False)
            pull.assert_not_called()
        with patch.object(azure, "status", return_value="0"*64), patch.object(
            azure, "download", side_effect=lambda _b, _w, _n, path: path.write_bytes(b"bad")
        ):
            with self.assertRaisesRegex(ValueError, "checksum"):
                azure.collect(batch, False)
        self.assertFalse((self.folder / "merged").exists())
