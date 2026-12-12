"""Size a Sparrow worker pool from the CPU resources visible to this process."""

import os
import sys
from pathlib import Path, PurePosixPath


def _windows_affinity_count():
    import ctypes

    # The pseudo-handle -1 denotes the calling process. Both masks are pointer-sized.
    process_mask = ctypes.c_size_t()
    system_mask = ctypes.c_size_t()
    ok = ctypes.windll.kernel32.GetProcessAffinityMask(
        ctypes.c_void_p(-1), ctypes.byref(process_mask), ctypes.byref(system_mask)
    )
    return process_mask.value.bit_count() if ok and process_mask.value else None


# mountinfo octal-escapes spaces, tabs, newlines and literal backslashes.
def _mount_path(value):
    for escape, char in [(r"\040", " "), (r"\011", "\t"), (r"\012", "\n"), (r"\134", "\\")]:
        value = value.replace(escape, char)
    return value


def _linux_cpu_quotas(proc=Path("/proc/self")):
    """Yield finite CPU limits on visible paths from our cgroup to its mount root."""
    try:
        membership = (proc / "cgroup").read_text().splitlines()
        mounts = (proc / "mountinfo").read_text().splitlines()
    except (OSError, UnicodeError):
        return
    groups = {}
    for line in membership:
        fields = line.split(":", 2)
        if len(fields) == 3:
            for controller in fields[1].split(","):
                groups[controller] = PurePosixPath(fields[2])
    for line in mounts:
        head, _, tail = line.partition(" - ")
        fields, fs = head.split(), tail.split()
        if len(fields) < 5 or len(fs) < 3:
            continue
        if fs[0] == "cgroup2":
            group = groups.get("")
        elif fs[0] == "cgroup" and "cpu" in fs[2].split(","):
            group = groups.get("cpu")
        else:
            continue
        if group is None or not group.is_absolute():
            continue
        root = PurePosixPath(_mount_path(fields[3]))
        mount = Path(_mount_path(fields[4]))
        relative = group.relative_to(root) if group.is_relative_to(root) else group.relative_to("/")
        directory = mount if ".." in relative.parts else mount / relative
        while True:
            try:
                if fs[0] == "cgroup2":
                    quota, period = (directory / "cpu.max").read_text().split()
                else:
                    quota = (directory / "cpu.cfs_quota_us").read_text()
                    period = (directory / "cpu.cfs_period_us").read_text()
                if int(quota) > 0 and int(period) > 0:
                    yield max(1, int(quota) // int(period))
            except (OSError, ValueError):
                pass  # An unlimited or inaccessible child can still have a capped parent.
            if directory == mount:
                break
            directory = directory.parent


def available_cpus():
    try:
        count = os.process_cpu_count()
    except OSError:
        count = None
    count = count or os.cpu_count() or 1
    if sys.platform == "linux":
        return min([count, *_linux_cpu_quotas()])
    if sys.platform == "win32":
        return min(count, _windows_affinity_count() or count)
    return count


def resolve_workers(request, concurrent_cases=1):
    """Return the native worker count and the auto-detected capacity, if requested."""
    if request == "auto":
        capacity = available_cpus()
        return max(1, capacity // concurrent_cases), capacity
    if not isinstance(request, int) or request < 1:
        raise ValueError("expected auto or a positive worker count")
    return request, None
