import re

from ..model import duration


def detail(name, case, updated, width):
    stage = case["stage"]
    elapsed = duration(updated - case["started"])
    best = case["best"] if case["best"] is not None else "—"
    target = re.search(r"target=(\d+)", stage)
    if width < 67:
        if target and stage.startswith("Sparrow"):
            attempt = re.search(r"attempt=(\d+)", stage)
            stage = f"→{target[1]}"
            if width >= 40 and attempt:
                stage += f" lần {attempt[1]}"
        elif "checker" in stage.lower():
            stage = "check"
        elif stage.startswith(("v2:", "v3:", "v4:")):
            phase = "1A" if "trying" in stage else "1B" if "pocket" in stage or "1B" in stage else ""
            stage = f"{stage[:2]}/{phase}" if phase else stage[:2]
        elif stage == "running":
            stage = "chạy"
        else:
            stage = stage.split(" ")[0][:7]
    if width < 31:
        name = name.removeprefix("set_")
    if case.get("solver"):
        code = {"sparrow-hybrid": "H", "py-strip-v3": "V3", "hybrid-v3-ee": "EE"}.get(case["solver"], case["solver"])
        name = f"{code} {name}"
    return f"{name}  n={best} {stage}  {elapsed}"


def lines(frame, width):
    rows = []
    for name, s in frame.nodes.items():
        if s.status != "running" or not s.active:
            continue
        prefix = ("VM" + name.split()[0] if s.solvers else s.shard or name) + "  "
        items = sorted(s.active.items())
        columns = 2 if len(items) > 1 and width >= 59 else 1
        size = (width - len(prefix) - (columns - 1) * 3) // columns
        for offset in range(0, len(items), columns):
            cells = [detail(key, val, s.updated, size)[:size].ljust(size)
                     for key, val in items[offset:offset+columns]]
            rows.append(prefix + " │ ".join(cells).rstrip())
    return rows
