"""Distribute a solver suite across eight Azure VMs. Default: offline plan."""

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
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path

from experiments import bench
from experiments.azure_plan import (
    NATIVE_WORKERS,
    PARTS,
    REGIONS,
    SEED,
    SOLVERS,
    SUITES,
    suite_for,
    split_for,
    input_count,
    TIMEOUT,
    check_run,
    machines,
    order,
    plan,
    shard,
)
from experiments.merge import merge_runs
from nesting.model import read_json, write_json

ROOT = bench.ROOT
RUNS = ROOT / "runs" / "azure"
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


def bundle(path, split="train"):
    """Ship exactly the local code (even before push), lock and inputs. No credentials or run data."""
    names = [*bench.code_hashes(), "pyproject.toml", "uv.lock", ".python-version",
             f"experiments/splits/{split}.txt", *bench.split_inputs(split)]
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
        result = subprocess.run(cmd, text=True, capture_output=True, timeout=timeout, env=env, check=False)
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


def preflight(subscription, *, register=False, solvers=SOLVERS):
    check_dataset()
    plan(solvers)
    for script in (WORKER, GUARD, Path(__file__).with_name("comparison.html")):
        if not script.is_file():
            raise ValueError(f"Missing Azure workflow file: {script}")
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
    for region in REGIONS:
        workers = [w for w in machines(solvers) if w["region"] == region]
        need = Counter(cores=sum(w["cpus"] for w in workers))
        for worker in workers:
            size = worker["size"]
            skus = az("vm", "list-skus", "--location", region, "--resource-type", "virtualMachines",
                      "--size", size, "--all", sub=sub)
            sku = next((s for s in skus if s["name"] == size), None)
            if not sku:
                issues.append(f"{region}: {size} is not listed")
                continue
            restriction = next((r for r in sku.get("restrictions", []) if r["type"].lower() == "location"), None)
            if restriction:
                issues.append(f"{region}: {size} {restriction.get('reasonCode', 'unavailable')}")
            caps = {c["name"]: c["value"] for c in sku.get("capabilities", [])}
            if int(caps.get("vCPUs", -1)) != worker["cpus"] or caps.get("CpuArchitectureType") != "x64":
                issues.append(f"{region}: unexpected CPU configuration for {size}")
            need[sku["family"].lower()] += worker["cpus"]
        limits = az("vm", "list-usage", "--location", region, sub=sub)
        free = {r["name"]["value"].lower(): int(r["limit"]) - int(r["currentValue"]) for r in limits}
        for key, amount in need.items():
            if free.get(key, 0) < amount:
                issues.append(f"{region}: need {amount} {key} vCPUs, found {free.get(key, 0)}")
        network = []
        if register or "Microsoft.Network" not in missing:
            try:
                network = az("network", "list-usages", "--location", region, sub=sub)
            except RuntimeError as exc:
                if "SubscriptionHasNoUsages" not in str(exc):
                    raise
        ips = [int(r["limit"]) - int(r["currentValue"]) for r in network
               if r["name"]["value"].lower() in ("publicipaddresses", "standardpublicipaddresses")]
        if not ips:
            print(f"{region}: public IP quota unconfirmed (need {len(workers)} Standard IPv4)")
        elif min(ips) < len(workers):
            issues.append(f"{region}: need {len(workers)} public IPs, found {min(ips)}")
        image = az("vm", "image", "show", "--location", region, "--urn", IMAGE, sub=sub)
        if image.get("architecture", "").lower() != "x64":
            issues.append(f"{region}: missing x64 image {IMAGE}")
        print(f"{region}: {', '.join(w['size'] for w in workers)} | "
              f"{need['cores']} required / {free.get('cores', 0)} available regional vCPUs", flush=True)
    if issues:
        raise ValueError("\n".join(issues))
    print(f"Ready for provisioning checks on boot: {len(plan(solvers))} VMs, {PARTS} shards, {input_count(solvers)} {split_for(solvers)} inputs × {len(solvers)}. "
          "Guest timers will be verified before any worker starts.", flush=True)
    return sub


def grant(sub, role, scope, principal, kind):
    az("role", "assignment", "create", "--role", role, "--scope", scope,
       "--assignee-object-id", principal, "--assignee-principal-type", kind, sub=sub, quiet=True)


def storage(batch, *args, **kwargs):
    return az("storage", *args, "--account-name", batch["storage"], "--auth-mode", "login",
              sub=batch["subscription"], **kwargs)


def setup_storage_call(batch, *args, **kwargs):
    """Container and blob requests may see the new role at different times."""
    deadline = time.monotonic() + 600
    for attempt in range(61):
        try:
            return storage(batch, *args, **kwargs)
        except RuntimeError as exc:
            if not re.search(r"Authorization|permission|\b403\b", str(exc), re.IGNORECASE):
                raise
            remaining = deadline - time.monotonic()
            if remaining <= 0 or attempt == 60:
                raise
            if attempt % 6 == 0:
                print(f"{batch['id']}: waiting for Blob permissions ({' '.join(args[:2])})", flush=True)
            time.sleep(min(10, remaining))


def create_storage(batch):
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
    return store["id"]


def upload_sources(batch, archive, uploaded):
    for worker in batch["workers"]:
        if worker["name"] in uploaded:
            continue
        if "reuse" not in batch:
            setup_storage_call(batch, "container", "create", "-n", worker["name"], quiet=True)
        setup_storage_call(batch, "blob", "upload", "-c", worker["name"], "-n", blob_name(batch, "source.tgz"),
                           "-f", archive, "--overwrite", "false", quiet=True)
        record_step(batch, "upload", "Đã gửi gói nguồn", worker)


def blob_name(batch, name):
    return f"{batch['id']}/{name}" if "reuse" in batch else name


def vm_command(batch, worker, *args, **opts):
    return az("vm", *args, "-g", batch.get("reuse", batch["id"]), "-n", worker["name"],
              sub=batch["subscription"], **opts)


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
        raise RuntimeError(f"{worker['name']} {worker['region']}: fallback deallocation timer unavailable: {message}")


def provision(batch, worker, store_id, public_key):
    print(f"Provisioning {worker['name']} in {worker['region']}", flush=True)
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
    home = "/home/nestbench"
    prepare = ""
    if "reuse" in batch:
        url += "/" + batch["id"]
        home += "/" + batch["id"]
        prepare = f"runuser -u nestbench -- mkdir -p {home}"
    args = shlex.join([url, batch["archive_sha256"], batch["id"], str(worker["index"]), str(worker["count"]),
                       suite_for(batch.get("solvers", list(SOLVERS)))])
    # Install without enabling at boot. Only an explicit start/resume runs the job.
    script = f"""#!/bin/sh
set -eu
systemctl is-active --quiet nest-deallocate.timer
if systemctl is-active --quiet nesting.service; then echo ALREADY_ACTIVE; exit 0; fi
{prepare}
cat > /usr/local/bin/nest-worker <<'NEST_SCRIPT'
{WORKER.read_text(encoding='utf-8')}
NEST_SCRIPT
chmod 755 /usr/local/bin/nest-worker
cat > /etc/systemd/system/nesting.service <<'NEST_UNIT'
[Unit]
Description=Three-solver nesting benchmark
OnSuccess=nest-deallocate.service
OnFailure=nest-deallocate.service

[Service]
Type=exec
RuntimeMaxSec={"2h" if batch.get("split") == "dev-hard" else "3h30min" if len(batch.get("solvers", SOLVERS)) == 1 else "9h30min"}
TimeoutStopSec=90s
User=nestbench
Environment=HOME={home}
ExecStart=/usr/local/bin/nest-worker {args}
NEST_UNIT
systemctl daemon-reload
systemctl start nesting.service
echo WORKER_STARTED
"""
    message = run_script(batch, worker, script)
    if not any(flag in message for flag in ("WORKER_STARTED", "ALREADY_ACTIVE")):
        raise RuntimeError(f"{worker['name']} {worker['region']}: launch failed: {message}")
    print(f"{worker['name']} {worker['region']}: shard {worker['shard']} started", flush=True)
    record_step(batch, "launch", "Đã gửi lệnh chạy", worker)


def stop_vm(batch, worker):
    try:
        vm_command(batch, worker, "deallocate", "--no-wait", quiet=True)
    except (RuntimeError, subprocess.TimeoutExpired) as exc:
        print(f"Verify {worker['name']} manually in {worker['region']}: {exc}", file=sys.stderr)


def launch_checked(batch, worker, *, resume=False):
    try:
        if resume:
            vm_command(batch, worker, "start", quiet=True)
            verify_guard(batch, worker, resume=True)
        launch(batch, worker)
    except BaseException:
        stop_vm(batch, worker)
        raise


def reuse_check(subscription, parent, solvers):
    check_dataset()
    source = read_batch(parent)
    account = az("account", "show", sub=subscription)
    if (account["id"] != source["subscription"] or account["state"] != "Enabled"
            or account["name"] != "Azure for Students" or az("account", "show")["id"] != account["id"]):
        raise ValueError("Select the original Azure for Students subscription")
    if ("reuse" in source or not complete(source, RUNS / parent)
            or source["guard_sha256"] != bench.checksum(GUARD)):
        raise ValueError("Expected a collected batch with the original guard")
    workers = plan(solvers)
    # Reuse the physical machines, never the previous batch's input counts.
    def topology(nodes):
        return [{k: v for k, v in w.items() if k not in ("count", "inputs")} for w in nodes]
    if topology(workers) != topology(source["workers"]):
        raise ValueError("Expected the original VM and shard layout")
    store = az("storage", "account", "show", "-g", parent, "-n", source["storage"], sub=account["id"])
    if (store.get("allowBlobPublicAccess") is not False or store.get("allowSharedKeyAccess") is not False
            or store.get("enableHttpsTrafficOnly") is not True):
        raise ValueError("Unexpected shared storage settings")
    vms = az("vm", "list", "-g", parent, "-d", sub=account["id"])
    actual = {(v["name"], v["location"], v["hardwareProfile"]["vmSize"], v["powerState"]) for v in vms}
    if actual != {(w["name"], w["region"], w["size"], "VM deallocated") for w in workers}:
        raise ValueError("Expected the original eight deallocated VMs")
    print(f"{parent}: {len(workers)} stopped VMs ready, {sum(w['count'] for w in workers)} solves", flush=True)
    return account["id"]


def start(subscription, suite="classic", reuse=None):
    solvers = SUITES[suite]
    sub = (reuse_check(subscription, reuse, solvers) if reuse
           else preflight(subscription, register=True, solvers=solvers))
    token = secrets.token_hex(6)
    batch = dict(id="nest-" + token, storage="nest" + token, subscription=sub, workers=plan(solvers), solvers=list(solvers),
                 split=split_for(solvers),
                 guard_sha256=bench.checksum(GUARD), worker_sha256=bench.checksum(WORKER),
                 project_commit=bench.commit(ROOT),
                 code_sha256=bench.code_hashes(), uv_lock_sha256=bench.checksum(ROOT / "uv.lock"),
                 project_dirty=bench.project_dirty(), dataset_commit=bench.commit(ROOT / "dataset"))
    if reuse:
        batch.update(reuse=reuse, storage=reuse.replace("-", ""))
    folder = RUNS / batch["id"]
    folder.mkdir(parents=True)
    record_step(batch, "pack", "Đóng gói mã và dữ liệu")
    print(f"Batch: {batch['id']} | {folder}", flush=True)
    deploy(batch, folder)


def deploy(batch, folder, *, store_id=None, uploaded=()):
    try:
        archive = folder / "source.tgz"
        if store_id is None:
            batch["archive_sha256"] = bundle(archive, batch.get("split", "train"))
            write_json(folder / "batch.json", batch, durable=True)
            record_step(batch, "upload", "Tạo storage và gửi gói nguồn")
            if "reuse" not in batch:
                store_id = create_storage(batch)
        else:
            record_step(batch, "upload", "Tiếp tục gửi gói nguồn đã xác minh")
        try:
            upload_sources(batch, archive, uploaded)
        except RuntimeError:
            if "reuse" not in batch:
                print(f"Check this upload with: python -m experiments.azure retry-upload {batch['id']}",
                      file=sys.stderr)
            raise
        provision_and_launch(batch, store_id)
    except BaseException:
        record_step(batch, "failed", "Khởi chạy bị gián đoạn, kiểm tra terminal điều phối")
        raise


def provision_and_launch(batch, store_id):
    def boot(worker):
        vm_command(batch, worker, "start", quiet=True)
        verify_guard(batch, worker, resume=True)
        record_step(batch, "provision", "Đã kiểm tra hẹn giờ trên VM dùng lại", worker)

    with tempfile.TemporaryDirectory() as tmp:
        # Azure requires a public key. No private key or inbound SSH access is needed.
        key = Path(tmp) / "vm"
        if "reuse" not in batch:
            subprocess.run(["ssh-keygen", "-q", "-t", "rsa", "-b", "3072", "-C", batch["id"],
                            "-N", "", "-f", str(key)], check=True)
        # Prevent two local controllers from provisioning this batch twice.
        (RUNS / batch["id"] / "provision.started").touch(exist_ok=False)
        record_step(batch, "provision", "Đang cấp máy")
        try:
            with ThreadPoolExecutor(max_workers=len(batch["workers"])) as pool:
                if "reuse" in batch:
                    list(pool.map(boot, batch["workers"]))
                else:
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
    if "solvers" in batch:
        suite_for(batch["solvers"])
    owner = batch.get("reuse", batch_id)
    if (not re.fullmatch("nest-[0-9a-f]{12}", owner)
            or batch["id"] != batch_id or batch["storage"] != owner.replace("-", "") or not workers
            or ("solvers" in batch and (workers != list(machines(batch["solvers"]))
                                       or batch.get("split", "train") != split_for(batch["solvers"])))
            or ("solvers" not in batch and any(
                w["name"] != f"nest-{i}" or w["index"] != i or w["shard"] != f"{i}/{len(workers)}"
                for i, w in enumerate(workers, 1)))):
        raise ValueError("Inconsistent batch metadata")
    return batch


def read_batch(batch_id):
    batch = local_batch(batch_id)
    owner = batch.get("reuse", batch_id)
    group = az("group", "show", "-n", owner, sub=batch["subscription"])
    if (group.get("tags") or {}).get("nestingBatch") != owner:
        raise ValueError("Resource group is not owned by this batch")
    return batch


def download(batch, worker, name, output, *, timeout=900):
    storage(batch, "blob", "download", "-c", worker["name"], "-n", blob_name(batch, name), "-f", output,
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
    print(f"{worker.get('name', '')} {worker['region']} {worker['shard']}: {label}", flush=True)
    return result


def unpack(archive, dest, batch, worker):
    """Allow only the expected VM's solver/shard subtrees, or one legacy run."""
    expected = {f"part-{p}/{s}": (p, s) for p in worker.get("parts", []) for s in batch["solvers"]}
    folders = ("cases", "placements", "attempts")
    with tarfile.open(archive, "r:gz") as package:
        seen = set()
        for entry in package:
            path = Path(entry.name)
            parts = path.parts
            if expected:
                if "/".join(parts[:2]) not in expected:
                    raise ValueError(f"Unexpected result path: {entry.name}")
                parts = parts[2:]
            if entry.isdir() and len(parts) == 1 and parts[0] in folders:
                continue
            valid = (len(parts) == 1 and parts[0] in ("run.json", "results.csv", "summary.json")) or (
                len(parts) == 2 and parts[0] in folders and path.suffix == ".json")
            if not valid or not entry.isfile() or path in seen or path.as_posix() != entry.name:
                raise ValueError(f"Unsafe result archive member: {entry.name}")
            seen.add(path)
            package.extract(entry, dest, filter="data")

    for prefix, (part, solver) in (expected or {"": (None, "sparrow-hybrid")}).items():
        path = dest / prefix / "run.json"
        meta = read_json(path)
        if part is not None:
            check_run(meta, batch["id"], part, solver, split_for(batch["solvers"]))
            meta.update(vm=worker["name"], solver_order=list(order(part, batch["solvers"])))
        elif (meta["batch_id"] != batch["id"] or meta["shard"] != worker["shard"]
              or meta["solver"] != solver or meta["split"] != "train" or meta["jobs"] != 2
              or meta["solver_parameters"]["num_workers"] != 2 or meta["timeout_s"] != 120
              or meta["seed"] != 0 or meta["angles"]):
            raise ValueError(f"Unexpected experiment for {worker['region']}")
        if meta["code_sha256"] != batch["code_sha256"] or meta["uv_lock_sha256"] != batch["uv_lock_sha256"]:
            raise ValueError(f"Unexpected source for {worker['name']}")
        meta.update({key: batch[key] for key in ("dataset_commit", "project_commit", "project_dirty")})
        meta["size"] = worker.get("size", batch.get("size"))
        meta["archive_sha256"] = batch["archive_sha256"]
        write_json(path, meta)


def merge_batch(batch, parts, merged):
    if "solvers" not in batch:
        merge_runs(parts, merged, SHELF, batch_id=batch["id"], regions=[w["region"] for w in batch["workers"]])
        return
    lanes = sorted((p, folder / f"part-{p}", w["region"])
                   for w, folder in zip(batch["workers"], parts, strict=True) for p in w["parts"])
    if [p for p, _, _ in lanes] != list(range(1, PARTS + 1)):
        raise ValueError("Missing or duplicated Azure shard")
    # Publish all results together, including after a retry of an interrupted merge.
    with tempfile.TemporaryDirectory(dir=merged.parent) as tmp:
        stage = Path(tmp) / "merged"
        for solver in batch["solvers"]:
            merge_runs([folder / solver for _, folder, _ in lanes], stage / solver,
                       SHELF if split_for(batch["solvers"]) == "train" else None,
                       batch_id=batch["id"], regions=[r for _, _, r in lanes])
        stage.rename(merged)


def complete(batch, folder):
    if "solvers" not in batch:
        return (folder / "merged/summary.json").is_file()
    for solver in batch["solvers"]:
        run = folder / "merged" / solver
        if not all((run / f).is_file() for f in ("run.json", "summary.json", "results.csv")):
            return False
        meta = read_json(run / "run.json")
        if (meta["batch_id"] != batch["id"] or meta["solver"] != solver
                or read_json(run / "summary.json")["cases"] != input_count(batch["solvers"])):
            return False
    if not all((folder / f).is_file() for f in ("report.html", "comparison.json", "checksums.json")):
        return False
    comparison = read_json(folder / "comparison.json")
    if (comparison["config"]["batch_id"] != batch["id"] or comparison["count"] != input_count(batch["solvers"])
            or [s["solver"] for s in comparison["solvers"]] != batch["solvers"]):
        return False
    # The original VM exports remain recoverable even if a merged file is later lost.
    hashes = read_json(folder / "checksums.json")
    for worker in batch["workers"]:
        archive = folder / (worker["name"] + ".tgz")
        if not archive.is_file() or bench.checksum(archive) != hashes.get(worker["name"]):
            return False
    return True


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
        deadline = time.monotonic() + 11 * 3600
        while True:
            with ThreadPoolExecutor(max_workers=len(batch["workers"])) as pool:
                states = list(pool.map(lambda w: status(batch, w), batch["workers"]))
            if all(re.fullmatch("[0-9a-f]{64}", s) for s in states):
                break
            if any(s.startswith(("failed", "stopped")) for s in states):
                for worker, state in zip(batch["workers"], states):
                    if "failed" in state:
                        download(batch, worker, "worker.log", folder / (worker["name"] + ".log"))
                raise ValueError(f"Worker interrupted. Check logs in {folder} and resume the affected VM.")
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
            if "solvers" in batch:
                write_json(folder / "checksums.json", {w["name"]: sha for w, sha in
                           zip(batch["workers"], states, strict=True)}, durable=True)
            record_step(batch, "merge", "Đang ghép checkpoint và so điểm")
            merge_batch(batch, parts, merged)
    record_step(batch, "report", "Đã ghép xong, đang xuất báo cáo")
    with collecting(batch):
        if "solvers" in batch:
            from experiments.comparison import build_comparison
            build_comparison(merged, folder / "report.html", single_baseline=SHELF)
        else:
            build_report(merged, folder / "report.html", SHELF)
    record_step(batch, "done", "Kết quả đã lưu trên máy")
    print(f"Report: {folder / 'report.html'}")
    runs = [merged / s for s in batch["solvers"]] if "solvers" in batch else [merged]
    return int(any(s["ok"] != s["cases"] for s in (read_json(run / "summary.json") for run in runs)))


def retry_upload(batch, *, execute):
    """Continue a tagged deployment only while it is storage-only."""
    folder = RUNS / batch["id"]
    if "reuse" in batch or "solvers" not in batch or (folder / "provision.started").exists():
        raise ValueError("Expected an upload failure before provisioning any VM")
    if (bench.checksum(folder / "source.tgz") != batch["archive_sha256"]
            or bench.checksum(WORKER) != batch["worker_sha256"]
            or bench.checksum(GUARD) != batch["guard_sha256"]):
        raise ValueError("Restore the original source archive, Azure worker and guard scripts")
    sub = batch["subscription"]
    resources = az("resource", "list", "-g", batch["id"], sub=sub)
    if (len(resources) != 1 or resources[0]["type"].lower() != "microsoft.storage/storageaccounts"
            or resources[0]["name"] != batch["storage"]):
        raise ValueError("Expected only the original storage account in this group. Check VM status first.")
    store = az("storage", "account", "show", "-g", batch["id"], "-n", batch["storage"], sub=sub)
    if (store.get("allowBlobPublicAccess") is not False or store.get("allowSharedKeyAccess") is not False
            or store.get("enableHttpsTrafficOnly") is not True):
        raise ValueError("Storage account access settings have changed")
    names = {w["name"] for w in batch["workers"]}
    uploaded = set()
    with tempfile.TemporaryDirectory() as tmp:
        for name in setup_storage_call(batch, "container", "list", "--query", "[].name"):
            if name not in names:
                raise ValueError(f"Unexpected container: {name}")
            blobs = setup_storage_call(batch, "blob", "list", "-c", name, "--query", "[].name")
            if not blobs:
                continue
            if blobs != ["source.tgz"]:
                raise ValueError(f"Found other data in {name}. Check VM status first.")
            copy = Path(tmp) / name
            download(batch, {"name": name}, "source.tgz", copy)
            if bench.checksum(copy) != batch["archive_sha256"]:
                raise ValueError(f"Source checksum mismatch in {name}")
            uploaded.add(name)
    print(f"{batch['id']}: {', '.join(batch['solvers'])} | {len(uploaded)}/{len(names)} uploads verified, 0 VMs",
          flush=True)
    if not execute:
        print("Read-only check complete. Add --execute to finish uploading and start the VMs.")
        return
    preflight(sub, solvers=batch["solvers"])
    deploy(batch, folder, store_id=store["id"], uploaded=uploaded)


def restart(batch, index):
    if batch["workers"] != plan(batch.get("solvers", SOLVERS)) or not 1 <= index <= len(batch["workers"]):
        raise ValueError("Restore the original region, VM size and shard plan before resuming.")
    worker = batch["workers"][index - 1]
    if batch["worker_sha256"] != bench.checksum(WORKER) or batch.get("guard_sha256") != bench.checksum(GUARD):
        raise ValueError("Restore the original Azure worker and guard scripts before resuming.")
    state = status(batch, worker)
    if state.startswith("failed") and power_state(batch, worker) not in ("stopped", "deallocated"):
        raise ValueError("The failed VM has not stopped yet. Check status before resuming.")
    if not state.startswith(("failed", "stopped")):
        raise ValueError("Worker is running or already uploaded its result.")
    launch_checked(batch, worker, resume=True)
    record_step(batch, "run", "Đã gửi lệnh tiếp tục", worker)


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    actions = cli.add_subparsers(dest="action")
    offline = actions.add_parser("plan", help="local manifest only, no Azure calls")
    offline.add_argument("--suite", choices=SUITES, default="classic")
    for command in ("check", "start", "retry-upload", "status", "collect", "resume", "cleanup"):
        parser = actions.add_parser(command)
        if command in ("check", "start"):
            parser.add_argument("--suite", choices=SUITES, default="classic")
            parser.add_argument("--reuse", metavar="BATCH", help="reuse a collected batch's deallocated VMs")
            parser.add_argument("--subscription", default="Azure for Students")
        else:
            parser.add_argument("batch")
        if command in ("start", "retry-upload", "resume", "cleanup"):
            parser.add_argument("--execute", required=command != "retry-upload", action="store_true",
                                help="allow resource changes and charges")
        if command == "resume":
            parser.add_argument("--vm", "--part", dest="vm", type=int, choices=range(1, len(list(machines())) + 1),
                                required=True, help="VM index from plan, not a shard number")
        if command == "collect":
            parser.add_argument("--wait", action="store_true", help="poll for up to eleven hours, then merge")
    args = cli.parse_args(argv)
    try:
        if args.action in (None, "plan", "check", "start"):
            solvers = SUITES[getattr(args, "suite", "classic")]
            print("Solvers: " + ", ".join(solvers), flush=True)
        if args.action in (None, "plan"):
            workers = plan(solvers)
            print(f"OFFLINE PLAN: {len(workers)} VMs, {sum(w['cpus'] for w in workers)} vCPUs, "
                  f"{PARTS} jobs, {input_count(solvers)} {split_for(solvers)} inputs × {len(solvers)} solver(s), "
                  f"{NATIVE_WORKERS} workers/case, seed={SEED}, timeout={TIMEOUT}s")
            for w in workers:
                print("{name}  {region:<19} {size:<18} {cpus} vCPU  {inputs} inputs  {count} solves".format(**w))
                for part in w["parts"]:
                    print(f"  {shard(part):5} " + " → ".join(order(part, solvers)))
            return 0
        if args.action == "check":
            if args.reuse:
                reuse_check(args.subscription, args.reuse, solvers)
            else:
                preflight(args.subscription, solvers=solvers)
            return 0
        if args.action == "start":
            start(args.subscription, args.suite, args.reuse)
            return 0
        batch = read_batch(args.batch)
        if args.action == "retry-upload":
            retry_upload(batch, execute=args.execute)
        elif args.action == "status":
            for worker in batch["workers"]:
                status(batch, worker, show_power=True)
        elif args.action == "collect":
            return collect(batch, args.wait)
        elif args.action == "resume":
            restart(batch, args.vm)
        elif args.action == "cleanup":
            if "reuse" in batch:
                raise ValueError("This batch shares resources. Clean up the owning batch only after collection.")
            for file in RUNS.glob("nest-*/batch.json"):
                if read_json(file).get("reuse") == args.batch and not complete(local_batch(file.parent.name), file.parent):
                    raise ValueError(f"Collect {file.parent.name} before removing the shared resource group.")
            if not complete(batch, RUNS / args.batch):
                raise ValueError("Local collection or reports are incomplete. Inspect and remove the batch manually in Azure if abandoning it.")
            az("group", "delete", "-n", args.batch, "--yes", "--no-wait", sub=batch["subscription"], quiet=True)
            print(f"Deletion requested for {args.batch}")
        return 0
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, subprocess.SubprocessError, tarfile.TarError) as exc:
        print(exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
