"""Prepare Azure workers and collect one Hybrid train report. Default: offline plan."""

import argparse
import csv
import json
import os
import re
import secrets
import shlex
import subprocess
import sys
import tarfile
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path

from experiments import bench
from experiments.merge import merge_runs
from nesting.model import read_json, write_json

ROOT = bench.ROOT
RUNS = ROOT / "runs" / "azure"
VM_SIZES = {
    "indiasouthcentral": "Standard_D4as_v4",
    "indonesiacentral": "Standard_D4as_v4",
    "malaysiawest": "Standard_D4s_v4",
    "japaneast": "Standard_D4as_v4",
}
REGIONS = tuple(VM_SIZES)
TRAIN_COUNT = 1000
IMAGE = "Canonical:ubuntu-24_04-lts:server:latest"
WORKER = Path(__file__).with_name("azure_worker.sh")
GUARD = Path(__file__).with_name("azure_guard.sh")
SHELF = ROOT / "experiments/baselines/shelf/train"
BLOB_ROLE = "Storage Blob Data Contributor"
VM_ROLE = "Desktop Virtualization Power On Off Contributor"


def record_step(batch, phase, message, worker=None):
    """Local lifecycle events, independent from worker checkpoints and blob storage."""
    entry = [time.time(), phase, message, worker["name"] if worker else ""]
    try:
        with (RUNS / batch["id"] / "steps.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError:
        pass


def plan():
    inputs = bench.split_inputs("train")
    if len(inputs) != TRAIN_COUNT:
        raise ValueError(f"Expected {TRAIN_COUNT} train inputs")
    workers = []
    for i, (region, size) in enumerate(VM_SIZES.items(), 1):
        shard = f"{i}/{len(VM_SIZES)}"
        names = bench.partition(inputs, shard)
        workers.append(dict(name=f"nest-{i}", index=i, region=region, size=size, shard=shard,
                            count=len(names), first=names[0], last=names[-1]))
    return workers


def bundle(path):
    """Ship exactly the local code (even before push), lock and inputs. No credentials or run data."""
    names = [*bench.code_hashes(), "pyproject.toml", "uv.lock", ".python-version",
             "experiments/splits/train.txt", *bench.split_inputs("train")]
    with tarfile.open(path, "w:gz") as archive:
        for name in names:
            source = ROOT / name
            if (not source.is_file() or source.is_symlink() or not source.resolve().is_relative_to(ROOT.resolve())
                    or Path(name).is_absolute() or ".." in Path(name).parts):
                raise ValueError(f"Missing or unsafe source: {name}")
            archive.add(source, arcname=name, recursive=False)
    return bench.checksum(path)


def az(*args, sub=None, quiet=False, timeout=900):
    cmd = ["az", *map(str, args), "--only-show-errors", "-o", "none" if quiet else "json"]
    if sub:
        cmd.extend(["--subscription", sub])
    env = {**os.environ, "AZURE_CORE_COLLECT_TELEMETRY": "no", "AZURE_EXTENSION_USE_DYNAMIC_INSTALL": "no"}
    try:
        result = subprocess.run(cmd, text=True, capture_output=True, timeout=timeout, env=env)
    except FileNotFoundError:
        raise RuntimeError("Install Azure CLI and run az login first.") from None
    if result.returncode:
        raise RuntimeError(f"az {' '.join(cmd[1:3])}: {result.stderr.strip()}")
    return None if quiet else json.loads(result.stdout)


def check_dataset():
    """Reject changes that would prevent comparison before allocating a VM."""
    inputs = bench.split_inputs("train")
    hashes = bench.input_digests(inputs)
    with (SHELF / "results.csv").open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    if (len(rows) != len(inputs) or {r["input"] for r in rows} != hashes.keys()
            or any(not bench.matches_input_hash(r, hashes[r["input"]]) for r in rows)):
        raise ValueError("Train data does not match the stored Shelf baseline")


def preflight(subscription, *, register=False):
    check_dataset()
    plan()
    for script in (WORKER, GUARD):
        if not script.is_file():
            raise ValueError(f"Missing Azure script: {script}")
    account = az("account", "show", sub=subscription)
    if account["state"] != "Enabled" or account["name"] != "Azure for Students":
        raise ValueError("Expected an enabled Azure for Students subscription")
    sub = account["id"]
    if az("account", "show")["id"] != sub:
        raise ValueError("Select the student subscription with az account set --subscription before starting.")
    namespaces = ("Microsoft.Compute", "Microsoft.Network", "Microsoft.Storage")
    providers = {ns: az("provider", "show", "-n", ns, sub=sub) for ns in namespaces}
    missing = [ns for ns, provider in providers.items() if provider["registrationState"] != "Registered"]
    if missing and not register:
        print(f"Providers to register at start: {', '.join(missing)}")
    if "Microsoft.Compute" in missing and not register:
        raise ValueError("Register Microsoft.Compute before checking VM quotas")
    if register:
        for namespace in missing:
            az("provider", "register", "--namespace", namespace, "--wait", sub=sub, quiet=True)
    issues = []
    for namespace, resource, regions in (
        ("Microsoft.Compute", "virtualMachines/runCommands", REGIONS),
        ("Microsoft.Network", "virtualNetworks", REGIONS),
        ("Microsoft.Network", "publicIPAddresses", REGIONS),
        ("Microsoft.Storage", "storageAccounts", REGIONS[:1]),
    ):
        types = providers[namespace].get("resourceTypes", [])
        item = next((t for t in types if t["resourceType"].lower() == resource.lower()), {})
        locations = {loc.replace(" ", "").lower() for loc in item.get("locations", [])}
        for region in regions:
            if locations and region not in locations:
                issues.append(f"{region}: {namespace}/{resource} not listed")
    for region, size in VM_SIZES.items():
        skus = az("vm", "list-skus", "--location", region, "--resource-type", "virtualMachines",
                  "--size", size, "--all", sub=sub)
        sku = next((s for s in skus if s["name"] == size), None)
        if not sku:
            issues.append(f"{region}: {size} is not listed")
            continue
        restriction = next((r for r in sku.get("restrictions", []) if r["type"].lower() == "location"), None)
        if restriction:
            issues.append(f"{region}: {size} {restriction.get('reasonCode', 'unavailable')}")
            continue
        limits = az("vm", "list-usage", "--location", region, sub=sub)
        # Azure CLI 2.94.1 returns quota counters as decimal strings.
        family = sku["family"].lower()
        free = {r["name"]["value"].lower(): int(r["limit"]) - int(r["currentValue"])
                for r in limits if r["name"]["value"].lower() in ("cores", family)}
        if min(free.get("cores", 0), free.get(family, 0)) < 4:
            issues.append(f"{region}: need 4 free vCPUs, found {free.get(family, 0)} in {family} "
                          f"and {free.get('cores', 0)} regional")
            continue
        image = az("vm", "image", "show", "--location", region, "--urn", IMAGE, sub=sub)
        if image.get("architecture", "").lower() != "x64":
            issues.append(f"{region}: missing x64 image {IMAGE}")
            continue
        print(f"{region}: {size}, quota OK ({free[family]} family, {free['cores']} regional vCPUs free)",
              flush=True)
    if issues:
        raise ValueError("\n".join(issues))
    print(f"Ready for provisioning checks on boot: {len(REGIONS)} VMs, {TRAIN_COUNT} inputs. "
          "Guest timers will be verified before any worker starts.", flush=True)
    return sub


def grant(sub, role, scope, principal, kind):
    az("role", "assignment", "create", "--role", role, "--scope", scope,
       "--assignee-object-id", principal, "--assignee-principal-type", kind, sub=sub, quiet=True)


def storage(batch, *args, **kwargs):
    return az("storage", *args, "--account-name", batch["storage"], "--auth-mode", "login",
              sub=batch["subscription"], **kwargs)


def create_storage(batch, archive):
    sub, group = batch["subscription"], batch["id"]
    user = az("ad", "signed-in-user", "show")["id"]
    if az("group", "exists", "-n", group, sub=sub):
        raise ValueError("Refusing to reuse an existing resource group")
    az("group", "create", "-n", group, "-l", REGIONS[0], "--tags", f"nestingBatch={group}",
       sub=sub, quiet=True)
    store = az("storage", "account", "create", "-n", batch["storage"], "-g", group, "-l", REGIONS[0],
               "--sku", "Standard_LRS", "--kind", "StorageV2", "--allow-blob-public-access", "false",
               "--allow-shared-key-access", "false", "--https-only", "true", sub=sub)
    grant(sub, BLOB_ROLE, store["id"], user, "User")
    for worker in batch["workers"]:
        # Storage data-plane RBAC can take time to become effective.
        for attempt in range(60):
            try:
                storage(batch, "container", "create", "-n", worker["name"], quiet=True)
                break
            except RuntimeError as exc:
                if attempt == 59 or not re.search("Authorization|permission|403", str(exc), re.I):
                    raise
                time.sleep(10)
        storage(batch, "blob", "upload", "-c", worker["name"], "-n", "source.tgz",
                "-f", archive, "--overwrite", "false", quiet=True)
        record_step(batch, "upload", "Đã gửi gói nguồn", worker)
    return store["id"]


def vm_command(batch, worker, *args, **opts):
    return az("vm", *args, "-g", batch["id"], "-n", worker["name"], sub=batch["subscription"], **opts)


def run_script(batch, worker, script):
    with tempfile.TemporaryDirectory() as tmp:
        file = Path(tmp) / "command.sh"
        file.write_text(script, encoding="utf-8", newline="\n")
        response = vm_command(batch, worker, "run-command", "invoke", "--command-id", "RunShellScript",
                              "--scripts", f"@{file}")
    return "\n".join(v["message"] for v in response["value"])


def verify_guard(batch, worker, *, resume=False):
    # Azure can report a provisioned VM before cloud-init finishes installing the timer.
    script = """#!/bin/sh
set -eu
timeout 180 sh -c 'until systemctl is-active --quiet nest-deallocate.timer; do sleep 2; done'
systemctl is-enabled --quiet nest-deallocate.timer
test "$(systemctl show -p LoadState --value nest-deallocate.service)" = loaded
test -x /usr/local/sbin/nest-deallocate
# Allow time for the VM-scoped role assignment to propagate. The probe only does GET.
timeout 300 sh -c 'until runuser -u nestbench -- /usr/local/sbin/nest-deallocate --check; do sleep 10; done'
"""
    if resume:
        script += """if ! systemctl is-active --quiet nesting.service; then
    systemctl restart nest-deallocate.timer
fi
"""
    message = run_script(batch, worker, script + "systemctl is-active --quiet nest-deallocate.timer\necho GUARD_READY\n")
    if "GUARD_READY" not in message:
        raise RuntimeError(f"{worker['region']}: fallback deallocation timer unavailable: {message}")


def provision(batch, worker, store_id, public_key):
    print(f"Provisioning {worker['region']}", flush=True)
    sub = batch["subscription"]
    vm_command(batch, worker, "create", "--location", worker["region"],
               "--image", IMAGE, "--authentication-type", "ssh", "--custom-data", GUARD,
               "--size", worker["size"], "--admin-username", "nestbench", "--ssh-key-values", public_key,
               "--public-ip-sku", "Standard", "--nsg-rule", "NONE", "--storage-sku", "StandardSSD_LRS",
               "--vnet-name", worker["name"] + "-net", "--assign-identity", "[system]", quiet=True)
    vm = vm_command(batch, worker, "show")
    identity = vm["identity"]["principalId"]
    grant(sub, VM_ROLE, vm["id"], identity, "ServicePrincipal")
    grant(sub, BLOB_ROLE, f"{store_id}/blobServices/default/containers/{worker['name']}",
          identity, "ServicePrincipal")
    verify_guard(batch, worker)
    record_step(batch, "provision", "Đã xác nhận hẹn giờ giải phóng VM", worker)


def launch(batch, worker):
    url = f"https://{batch['storage']}.blob.core.windows.net/{worker['name']}"
    args = shlex.join([url, batch["archive_sha256"], batch["id"], worker["shard"], str(worker["count"])])
    # Install without enabling at boot. Only an explicit start/resume runs the job.
    script = f"""#!/bin/sh
set -eu
systemctl is-active --quiet nest-deallocate.timer
if systemctl is-active --quiet nesting.service; then echo ALREADY_ACTIVE; exit 0; fi
cat > /usr/local/bin/nest-worker <<'NEST_SCRIPT'
{WORKER.read_text(encoding='utf-8')}
NEST_SCRIPT
chmod 755 /usr/local/bin/nest-worker
cat > /etc/systemd/system/nesting.service <<'NEST_UNIT'
[Unit]
Description=Hybrid nesting benchmark
OnSuccess=nest-deallocate.service
OnFailure=nest-deallocate.service

[Service]
Type=exec
User=nestbench
Environment=HOME=/home/nestbench
ExecStart=/usr/local/bin/nest-worker {args}
NEST_UNIT
systemctl daemon-reload
systemctl start nesting.service
echo WORKER_STARTED
"""
    message = run_script(batch, worker, script)
    if not any(flag in message for flag in ("WORKER_STARTED", "ALREADY_ACTIVE")):
        raise RuntimeError(f"{worker['region']}: launch failed: {message}")
    print(f"{worker['region']}: shard {worker['shard']} started", flush=True)
    record_step(batch, "launch", "Đã gửi lệnh chạy", worker)


def stop_vm(batch, worker):
    try:
        vm_command(batch, worker, "deallocate", "--no-wait", quiet=True)
    except (RuntimeError, subprocess.TimeoutExpired) as exc:
        print(f"Verify VM state manually in {worker['region']}: {exc}", file=sys.stderr)


def launch_checked(batch, worker, *, resume=False):
    try:
        if resume:
            vm_command(batch, worker, "start", quiet=True)
            verify_guard(batch, worker, resume=True)
        launch(batch, worker)
    except BaseException:
        stop_vm(batch, worker)
        raise


def start(subscription):
    sub = preflight(subscription, register=True)
    token = secrets.token_hex(6)
    batch = dict(id="nest-" + token, storage="nest" + token, subscription=sub, workers=plan(),
                 guard_sha256=bench.checksum(GUARD), worker_sha256=bench.checksum(WORKER),
                 project_commit=bench.commit(ROOT),
                 code_sha256=bench.code_hashes(), uv_lock_sha256=bench.checksum(ROOT / "uv.lock"),
                 project_dirty=bench.project_dirty(), dataset_commit=bench.commit(ROOT / "dataset"))
    folder = RUNS / batch["id"]
    folder.mkdir(parents=True)
    record_step(batch, "pack", "Đóng gói mã và dữ liệu")
    print(f"Batch: {batch['id']} | {folder}", flush=True)
    try:
        deploy(batch, folder)
    except BaseException:
        record_step(batch, "failed", "Khởi chạy bị gián đoạn, kiểm tra terminal điều phối")
        raise


def deploy(batch, folder):
    archive = folder / "source.tgz"
    batch["archive_sha256"] = bundle(archive)
    write_json(folder / "batch.json", batch, durable=True)
    record_step(batch, "upload", "Tạo storage và gửi gói nguồn")
    with tempfile.TemporaryDirectory() as tmp:
        # Azure requires a public key. No private key or inbound SSH access is needed.
        key = Path(tmp) / "vm"
        subprocess.run(["ssh-keygen", "-q", "-t", "rsa", "-b", "3072", "-C", batch["id"],
                        "-N", "", "-f", str(key)], check=True)
        store_id = create_storage(batch, archive)
        record_step(batch, "provision", "Đang cấp máy")
        try:
            with ThreadPoolExecutor(max_workers=len(batch["workers"])) as pool:
                list(pool.map(lambda w: provision(batch, w, store_id, key.with_suffix(".pub")), batch["workers"]))
        except BaseException:
            # No job starts until all machines are ready. Stop billing on a partial deployment.
            for worker in batch["workers"]:
                stop_vm(batch, worker)
            raise
    record_step(batch, "launch", "Khởi động dịch vụ trên VM")
    with ThreadPoolExecutor(max_workers=len(batch["workers"])) as pool:
        list(pool.map(lambda w: launch_checked(batch, w), batch["workers"]))
    record_step(batch, "run", "Đã gửi lệnh tới tất cả VM")
    print("All workers launched. You can disconnect now.")


def local_batch(batch_id):
    if not re.fullmatch("nest-[0-9a-f]{12}", batch_id):
        raise ValueError("Expected a batch ID printed by start, e.g. nest-012345abcdef")
    batch = read_json(RUNS / batch_id / "batch.json")
    workers = batch["workers"]
    if (batch["id"] != batch_id or batch["storage"] != batch_id.replace("-", "") or not workers
            or any(w["name"] != f"nest-{i}" or w["index"] != i or w["shard"] != f"{i}/{len(workers)}"
                   for i, w in enumerate(workers, 1))):
        raise ValueError("Inconsistent batch metadata")
    return batch


def read_batch(batch_id):
    batch = local_batch(batch_id)
    group = az("group", "show", "-n", batch_id, sub=batch["subscription"])
    if (group.get("tags") or {}).get("nestingBatch") != batch_id:
        raise ValueError("Resource group is not owned by this batch")
    return batch


def download(batch, worker, name, output, *, timeout=900):
    storage(batch, "blob", "download", "-c", worker["name"], "-n", name, "-f", output,
            "--overwrite", "true", quiet=True, timeout=timeout)


def worker_status(batch, worker, *, timeout=900, power=None):
    folder = RUNS / batch["id"]
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        path = Path(tmp) / "status.txt"
        try:
            download(batch, worker, "status.txt", path, timeout=timeout)
            result = path.read_text(encoding="utf-8").strip()
        except RuntimeError as exc:
            if "BlobNotFound" not in str(exc):
                raise
            result = "waiting for worker"
    done = re.fullmatch("[0-9a-f]{64}", result)
    if not done and (power or power_state(batch, worker, timeout)) in ("deallocated", "stopped"):
        result = f"stopped ({result})"
    return result


def power_state(batch, worker, timeout=30):
    view = vm_command(batch, worker, "get-instance-view", timeout=timeout)
    states = (view.get("instanceView") or view).get("statuses", [])
    return next((s["code"].split("/", 1)[1] for s in states if s["code"].startswith("PowerState/")), "unknown")


def status(batch, worker, *, show_power=False):
    power = power_state(batch, worker) if show_power else None
    result = worker_status(batch, worker, power=power)
    label = "uploaded" if re.fullmatch("[0-9a-f]{64}", result) else result
    if show_power:
        label += f" | power={power}"
    print(f"{worker['region']} {worker['shard']}: {label}", flush=True)
    return result


def unpack(archive, dest, batch, worker):
    with tarfile.open(archive, "r:gz") as package:
        seen = set()
        for entry in package:
            path = Path(entry.name)
            if entry.isdir() and entry.name in ("cases", "placements", "attempts"):
                continue
            valid = entry.name in ("run.json", "results.csv", "summary.json") or (
                len(path.parts) == 2 and path.parts[0] in ("placements", "cases", "attempts")
                and path.suffix == ".json")
            if not valid or not entry.isfile() or entry.name in seen:
                raise ValueError(f"Unsafe result archive member: {entry.name}")
            seen.add(entry.name)
            package.extract(entry, dest, filter="data")
    path = dest / "run.json"
    meta = read_json(path)
    if (meta["batch_id"] != batch["id"] or meta["shard"] != worker["shard"]
            or meta["solver"] != "sparrow-hybrid" or meta["split"] != "train"
            or meta["jobs"] != 2 or meta["solver_parameters"]["num_workers"] != 2
            or meta["timeout_s"] != 120 or meta["seed"] != 0 or meta["angles"]
            or meta["code_sha256"] != batch["code_sha256"] or meta["uv_lock_sha256"] != batch["uv_lock_sha256"]):
        raise ValueError(f"Unexpected experiment for {worker['region']}")
    # The worker uses a source archive without either .git directory.
    meta.update({key: batch[key] for key in ("dataset_commit", "project_commit", "project_dirty")})
    meta["size"] = worker.get("size", batch.get("size"))
    meta["archive_sha256"] = batch["archive_sha256"]
    write_json(path, meta)


@contextmanager
def collecting(batch):
    try:
        yield
    except BaseException:
        record_step(batch, "collect_failed", "Thu kết quả bị gián đoạn, xem terminal chạy collect")
        raise


def collect(batch, wait):
    from experiments.report import build_report

    folder = RUNS / batch["id"]
    merged = folder / "merged"
    if not merged.exists():
        deadline = time.monotonic() + 6 * 3600
        while True:
            with ThreadPoolExecutor(max_workers=len(batch["workers"])) as pool:
                states = list(pool.map(lambda w: status(batch, w), batch["workers"]))
            if all(re.fullmatch("[0-9a-f]{64}", s) for s in states):
                break
            if any(s.startswith(("failed", "stopped")) for s in states):
                for worker, state in zip(batch["workers"], states):
                    if "failed" in state:
                        download(batch, worker, "worker.log", folder / (worker["name"] + ".log"))
                raise ValueError(f"Worker interrupted. Check logs in {folder} and resume that shard.")
            if not wait or time.monotonic() >= deadline:
                raise ValueError("Results not ready. Retry collect later or use --wait.")
            time.sleep(60)
        record_step(batch, "download", "Đang tải và xác minh kết quả")
        with collecting(batch), tempfile.TemporaryDirectory(dir=folder) as tmp:
            parts = []
            for worker, sha in zip(batch["workers"], states, strict=True):
                part = Path(tmp) / worker["name"]
                archive = folder / (worker["name"] + ".tgz")
                if not archive.is_file() or bench.checksum(archive) != sha:
                    download(batch, worker, "result.tgz", archive)
                if bench.checksum(archive) != sha:
                    raise ValueError(f"Download checksum mismatch: {archive}")
                unpack(archive, part, batch, worker)
                parts.append(part)
                record_step(batch, "download", "Đã xác minh gói kết quả", worker)
            record_step(batch, "merge", "Đang ghép checkpoint và so điểm")
            merge_runs(parts, merged, SHELF, batch_id=batch["id"], regions=[w["region"] for w in batch["workers"]])
    record_step(batch, "report", "Đã ghép xong, đang xuất báo cáo")
    with collecting(batch):
        build_report(merged, folder / "report.html", SHELF)
    record_step(batch, "done", "Kết quả đã lưu trên máy")
    print(f"Report: {folder / 'report.html'}")
    summary = read_json(merged / "summary.json")
    return int(summary["ok"] != summary["cases"])


def restart(batch, index):
    if batch["workers"] != plan():
        raise ValueError("Restore the original region, VM size and shard plan before resuming.")
    worker = batch["workers"][index - 1]
    if batch["worker_sha256"] != bench.checksum(WORKER) or batch.get("guard_sha256") != bench.checksum(GUARD):
        raise ValueError("Restore the original Azure worker and guard scripts before resuming.")
    state = status(batch, worker)
    if not state.startswith(("failed", "stopped", "waiting for worker")):
        raise ValueError("Worker is running or already uploaded its result.")
    launch_checked(batch, worker, resume=True)
    record_step(batch, "run", "Đã gửi lệnh tiếp tục", worker)


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    actions = cli.add_subparsers(dest="action")
    actions.add_parser("plan", help="local manifest only, no Azure calls")
    for command in ("check", "start", "status", "collect", "resume", "cleanup"):
        parser = actions.add_parser(command)
        if command in ("check", "start"):
            parser.add_argument("--subscription", default="Azure for Students")
        else:
            parser.add_argument("batch")
        if command in ("start", "resume", "cleanup"):
            parser.add_argument("--execute", required=True, action="store_true",
                                help="allow resource changes and charges")
        if command == "resume":
            parser.add_argument("--part", type=int, choices=range(1, len(REGIONS) + 1), required=True)
        if command == "collect":
            parser.add_argument("--wait", action="store_true", help="poll for up to six hours, then merge")
    args = cli.parse_args(argv)
    try:
        if args.action in (None, "plan"):
            print(f"OFFLINE PLAN: {len(REGIONS)} VMs, Hybrid, jobs=2, workers=2, seed=0, timeout=120s")
            for worker in plan():
                print("{shard}  {region:<19} {size:<18} {count}  {first} ... {last}".format(**worker))
            return 0
        if args.action == "check":
            preflight(args.subscription)
            return 0
        if args.action == "start":
            start(args.subscription)
            return 0
        batch = read_batch(args.batch)
        if args.action == "status":
            for worker in batch["workers"]:
                status(batch, worker, show_power=True)
        elif args.action == "collect":
            return collect(batch, args.wait)
        elif args.action == "resume":
            restart(batch, args.part)
        elif args.action == "cleanup":
            if not (RUNS / args.batch / "merged/summary.json").exists():
                raise ValueError("No local merged result. Inspect and remove the batch manually in Azure if abandoning it.")
            az("group", "delete", "-n", args.batch, "--yes", "--no-wait", sub=batch["subscription"], quiet=True)
            print(f"Deletion requested for {args.batch}")
        return 0
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, subprocess.SubprocessError, tarfile.TarError) as exc:
        print(exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
