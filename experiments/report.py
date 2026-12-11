"""Build a portable HTML snapshot from saved benchmark logs and placements."""

import base64
import csv
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory

from experiments.bench import ROOT, compare, input_bytes, input_hashes
from nesting.checker import validate
from nesting.model import parse_instance, read_json
from nesting.render import render

BINS = (30, 35, 40, 45, 50)
STATUSES = {"ok", "invalid", "error", "timeout"}


def percentile(values, fraction):
    ordered = sorted(values)
    return ordered[math.ceil(len(ordered) * fraction) - 1] if ordered else None


def load_run(directory):
    metadata = read_json(directory / "run.json")
    summary = read_json(directory / "summary.json")
    with (directory / "results.csv").open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    names = {row["input"] for row in rows}
    if not rows or len(names) != len(rows) or summary["cases"] != len(rows):
        raise ValueError(f"Lượt chạy rỗng, trùng ID hoặc chưa hoàn tất: {directory}")
    if "inputs" in metadata and names != set(metadata["inputs"]):
        raise ValueError(f"Danh sách input khác manifest của lượt chạy: {directory}")
    for row in rows:
        path = Path(row["input"])
        if path.is_absolute() or ".." in path.parts or row["status"] not in STATUSES:
            raise ValueError(f"Input hoặc trạng thái không hợp lệ: {row['input']}")
        for key in ("n", "upper_bound"):
            row[key] = int(row[key])
        for key in ("WA", "util", "seconds"):
            row[key] = float(row[key])
        if not all(math.isfinite(row[key]) and row[key] >= 0 for key in ("WA", "util", "seconds")):
            raise ValueError(f"Kết quả số không hợp lệ: {row['input']}")
        if row["util"] > 1 or min(row["n"], row["upper_bound"]) < 0:
            raise ValueError(f"Kết quả ngoài phạm vi: {row['input']}")
    total = math.fsum(row["WA"] for row in rows)
    if not math.isclose(total, summary["total_WA"], rel_tol=0, abs_tol=0.01):
        raise ValueError(f"Tổng WA khác giữa CSV và summary: {directory}")
    metadata = {key: value for key, value in metadata.items() if key != "inputs"}
    metadata.setdefault("run_id", directory.name)
    return rows, metadata, {
        "count": len(rows),
        "wa": total,
        "ok": sum(row["status"] == "ok" for row in rows),
        "errors": sum(row["status"] in {"invalid", "error"} for row in rows),
        "timeouts": sum(row["status"] == "timeout" for row in rows),
        "p95": percentile((row["seconds"] for row in rows), 0.95),
        "solver_seconds": summary.get("solver_seconds"),
    }


def instance_for(row):
    try:
        content = input_bytes(ROOT / row["input"])
    except OSError:
        return None, "Thiếu file input tại máy."
    if row["sha256"] not in input_hashes(content):
        return None, "SHA-256 input hiện tại khác với lượt chạy."
    return parse_instance(json.loads(content)), None


def case_data(row, instance, input_issue):
    case = {
        "input": row["input"], "id": Path(row["input"]).stem, "status": row["status"],
        "n": row["n"], "upper": row["upper_bound"], "wa": row["WA"], "seconds": row["seconds"],
        "detail": row.get("detail") or None, "input_issue": input_issue,
        "pct": 100 * (row["WA"] / instance.fabric_area if instance else 1 - row["util"]),
        "ratio": row["n"] / row["upper_bound"] if row["status"] == "ok" and row["upper_bound"] else None,
    }
    if instance:
        pieces = instance.pieces.values()
        most_vertices = min(pieces, key=lambda piece: (-len(piece.vertices), piece.id))
        case.update(
            fabric=[instance.length, instance.width],
            pieces_per_kit=sum(piece.quantity for piece in pieces),
            vertices_per_kit=sum(piece.quantity * len(piece.vertices) for piece in pieces),
            max_vertices=len(most_vertices.vertices),
            max_vertex_id=most_vertices.id if most_vertices.vertices else None,
        )
    return case


def assign_groups(cases):
    thresholds = {
        "hard": percentile((c["ratio"] for c in cases if c["ratio"] is not None), 0.10),
        "many": percentile((c["pieces_per_kit"] for c in cases if "pieces_per_kit" in c), 0.90),
        "vertices": percentile((c["max_vertices"] for c in cases if "max_vertices" in c), 0.90),
    }
    groups = [[] for _ in range(len(BINS) + 1)]
    for case in sorted(cases, key=lambda c: (c["pct"], c["id"])):
        tags = []
        if case["ratio"] is not None and case["ratio"] <= thresholds["hard"]:
            tags.append("hard")
        if case.get("pieces_per_kit", -1) >= (thresholds["many"] or 1):
            tags.append("many")
        if case.get("max_vertices", 0) >= (thresholds["vertices"] or 1):
            tags.append("vertices")
        if case["status"] != "ok":
            tags.append("issues")
        case["tags"] = tags
        case["group"] = sum(case["pct"] >= boundary for boundary in BINS)
        groups[case["group"]].append(case["input"])
    samples = []
    for group in groups:
        representatives = (group[0], group[(len(group) - 1) // 2], group[-1]) if group else ()
        samples.append(list(dict.fromkeys(representatives)))
    return [len(group) for group in groups], samples, thresholds


def spotlight(cases, comparing):
    picks = {}

    def add(candidates, key, reason):
        if len(picks) >= 3:
            return
        case = min((c for c in candidates if c["input"] not in picks), key=key, default=None)
        if case:
            picks[case["input"]] = reason

    failed = [c for c in cases if c["status"] != "ok"]
    valid = [c for c in cases if c["status"] == "ok"]
    add(failed, lambda c: (-c["seconds"], c["id"]), "Cần kiểm tra lỗi hoặc timeout")
    if comparing:
        add((c for c in cases if c["delta_wa"] >= 0.01),
            lambda c: (-c["delta_wa"], c["id"]), "WA tăng nhiều nhất")
        add((c for c in valid if c["delta_wa"] <= -0.01),
            lambda c: (c["delta_wa"], c["id"]), "WA giảm nhiều nhất")
    add((c for c in valid if c["ratio"] is not None),
        lambda c: (c["ratio"], -c["pct"], c["id"]), "Còn xa cận diện tích")
    add((c for c in valid if c.get("pieces_per_kit")),
        lambda c: (-c["pieces_per_kit"], -c["pct"], c["id"]), "Nhiều mảnh trong một bộ")
    add((c for c in valid if c.get("max_vertices")),
        lambda c: (-c["max_vertices"], -c["pct"], c["id"]), "Có mảnh nhiều đỉnh")
    add(valid, lambda c: (-c["pct"], c["id"]), "Còn nhiều vải thừa")
    return [{"input": name, "reason": reason} for name, reason in picks.items()]


def checked_image(case, instance, placements, recreated, scratch):
    if case["status"] != "ok" or not instance:
        return None
    filename = f"{case['id']}.json"
    path = placements / filename
    origin = "original"
    if not path.is_file() and recreated:
        path = recreated / filename
        origin = "recreated"
    if not path.is_file():
        return None
    try:
        solution = read_json(path)
        checked = validate(instance, solution)
    except (OSError, ValueError, KeyError, TypeError) as error:
        return {"issue": f"Không đọc được placement: {error}"}
    if not checked["valid"]:
        return {"issue": f"Checker từ chối placement: {checked['errors'][0]['message']}"}
    if checked["n"] != case["n"] or abs(checked["WA"] - case["wa"]) >= 0.01:
        return {"issue": "Số bộ hoặc WA của placement khác kết quả đã lưu."}
    render(instance, solution, checked, scratch)
    return {"origin": origin, "svg": base64.b64encode(scratch.read_bytes()).decode("ascii")}


def build_report(run, output, reference=None, case_ids=(), recreated=None, recreated_reference=None):
    if output.suffix.lower() != ".html":
        raise ValueError("Đường dẫn -o phải là file .html")
    if recreated_reference and not reference:
        raise ValueError("--recreated-reference-placements cần có --compare")
    for directory in (recreated, recreated_reference):
        if directory is not None and not directory.is_dir():
            raise ValueError(f"Thư mục placement dựng lại không tồn tại: {directory}")

    rows, metadata, summary = load_run(run)
    comparison, reference_log, previous = None, None, {}
    if reference:
        reference_rows, reference_metadata, reference_summary = load_run(reference)
        comparison = compare(rows, reference)
        reference_log = {"metadata": reference_metadata, "summary": reference_summary}
        previous = {row["input"]: row for row in reference_rows}

    notes_path = run / "notes.json"
    notes = read_json(notes_path) if notes_path.is_file() else {}
    if not isinstance(notes, dict) or not isinstance(notes.get("cases", {}), dict):
        raise ValueError("notes.json phải là object, với cases là object theo ID ca")

    cases, instances = [], {}
    for row in rows:
        instance, issue = instance_for(row)
        name = row["input"]
        instances[name] = instance
        case = case_data(row, instance, issue)
        if previous:
            case["reference"] = case_data(previous[name], instance, issue)
            case["delta_wa"] = case["wa"] - case["reference"]["wa"]
            case["delta_n"] = case["n"] - case["reference"]["n"]
        cases.append(case)

    counts, samples, thresholds = assign_groups(cases)
    featured = spotlight(cases, bool(reference))
    missing_ids = set(case_ids) - {case["id"] for case in cases}
    if missing_ids:
        raise ValueError(f"ID không có trong lượt chạy: {', '.join(sorted(missing_ids))}")
    illustrated = {item["input"] for item in featured} | {name for group in samples for name in group}
    with TemporaryDirectory() as directory:
        scratch = Path(directory) / "layout.svg"
        for case in cases:
            name = case["input"]
            if name not in illustrated and case["id"] not in case_ids:
                continue
            case["image"] = checked_image(case, instances[name], run / "placements", recreated, scratch)
            if reference:
                case["reference"]["image"] = checked_image(
                    case["reference"], instances[name], reference / "placements", recreated_reference, scratch
                )

    data = {
        "metadata": metadata, "summary": summary, "reference": reference_log, "comparison": comparison,
        "cases": cases, "counts": counts, "samples": samples, "thresholds": thresholds,
        "featured": featured, "notes": notes,
    }
    template = Path(__file__).with_name("report.html").read_text(encoding="utf-8")
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False).replace("<", "\\u003c")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(template.replace("REPORT_DATA", payload, 1), encoding="utf-8")
