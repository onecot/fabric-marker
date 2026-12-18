"""Record and animate real layouts from Sparrow-auto and Sparrow-v2 on one input."""

import argparse
from colorsys import hls_to_rgb
import shutil
import subprocess
import tempfile
from pathlib import Path
from time import monotonic
from xml.sax.saxutils import escape

from nesting.checker import validate
from nesting.model import export, parse_instance, read_json, write_json
from nesting.render import COLORS
from nesting.solvers import SOLVERS

CONFIRMED = {"shelf", "blf", "strips_row", "strips_col", "pockets", "accepted", "final"}


def piece_colors(instance):
    if len(instance.pieces) <= len(COLORS):
        return dict(zip(instance.pieces, COLORS))
    colors = {}
    for i, pid in enumerate(instance.pieces):
        rgb = hls_to_rgb((0.46 + i * 0.618) % 1, 0.68 if i % 2 else 0.79, 0.52)
        colors[pid] = "#" + "".join(f"{round(c * 255):02x}" for c in rgb)
    return colors


def record(instance, name, budget, seed, workers):
    events = []
    options = {"num_workers": workers} if name == "sparrow-auto" else {}

    def snapshot(stage, target, poses, *, observed_at=None, strip_length=None):
        elapsed = (observed_at if observed_at is not None else monotonic()) - start
        events.append((elapsed, stage, target, tuple(poses), strip_length))

    start = monotonic()
    poses = SOLVERS[name](instance, seed=seed, angles={}, deadline=start + budget,
                          on_layout=snapshot, **options)
    snapshot("final", len({p.set_id for p in poses}), poses)
    # Run presentation and validation after the measured search.
    trace = []
    best = 0
    for elapsed, stage, target, layout, strip_length in events:
        output = export(instance, layout)
        report = validate(instance, output)
        if stage in CONFIRMED:
            if not report["valid"] or report["n"] != target:
                raise ValueError(f"{name}: invalid {stage} snapshot for {target} kits")
            best = target
        conflicts = {i for e in report["errors"] if e["message"].startswith(("gap ", "outside fabric"))
                     for i in e["placements"]}
        trace.append(dict(time=round(elapsed, 4), stage=stage, target=target, best=best,
                          best_wa=instance.fabric_area - best * instance.kit_area,
                          checked_n=report["n"] if report["valid"] else None,
                          strip_length=strip_length, conflicts=sorted(conflicts), **output))
    return trace


def caption(event):
    target = event["target"]
    stage = event["stage"]
    if stage in ("exploring", "compressing"):
        title = "Khám phá bố cục" if stage == "exploring" else "Nén dải"
        length = f"{event['strip_length']:.0f}"
        return f"{title} · {target} bộ", f"Dải đang thử dài {length} mm. Chỉ hiển thị phần nằm trên vải."
    if stage == "gls" and event.get("checked_n") == target:
        return f"Đã gỡ xong va chạm · {target} bộ", "Bố cục vừa đủ khe. Đang kiểm tra toàn bộ các mảnh."
    return {
        "start": ("Đang khởi tạo", "Chưa có bố cục để hiển thị."),
        "shelf": ("Xếp hộp bao theo hàng", "Shelf cho nghiệm đầu, làm mốc để BLF thử thêm một bộ."),
        "blf_trial": (f"BLF thử {target} bộ", "Đặt từng mảnh vào vị trí thấp nhất, rồi trái nhất."),
        "blf": ("Chốt nghiệm ban đầu", "Giữ kết quả tốt nhất sau Shelf và lần thử BLF."),
        "fresh": (f"Xếp lại từ đầu cho {target} bộ", "Ảnh là nghiệm dự phòng. Sparrow bắt đầu với dải trống."),
        "strips_row": ("Ghép các mảnh thành hàng", "Chọn hướng và bước lặp cho từng loại, có thể xen kẽ góc 180°."),
        "strips_col": ("Ghép các mảnh thành cột", "Đổi trục xếp dải và giữ phương án có thêm bộ hợp lệ."),
        "compacted": (f"Dồn các dải cho {target} bộ", "Xếp lại phần dải, dịch cả dải, rồi tìm chỗ cho mảnh còn thiếu."),
        "pockets": (f"Lấp hõm thành công · {target} bộ", "Dải và các mảnh chèn thêm đã qua checker."),
        "warm": (f"Giữ bố cục để thử {target} bộ", "Các mảnh hiện có giữ nguyên tư thế lúc khởi tạo lần thử."),
        "inserted": (f"Đã chèn bộ thứ {target}", "Ứng viên trước bước gỡ va chạm. Viền đỏ chỉ mảnh vi phạm."),
        "gls": ("Dịch và xoay để gỡ va chạm", "Ảnh sau một lượt tìm kiếm. Viền đỏ chỉ xung đột còn lại."),
        "restart": (f"Xếp lại {target} bộ từ đầu", "Đổi thứ tự loại mảnh rồi thử trên tấm vải trống."),
        "rebuilt": (f"Thử bố cục mới cho {target} bộ", "Đã đặt đủ mảnh. Bước tiếp theo là kiểm tra và gỡ va chạm."),
        "accepted": (f"Checker xác nhận {target} bộ", "Bố cục mới trở thành nghiệm tốt nhất."),
        "final": (f"Kết quả · {target} bộ", "Bố cục xuất cuối cùng đã được kiểm tra."),
    }[event["stage"]]


def label(x, y, value, size=18, color="#415b58", bold=False):
    weight = 700 if bold else 400
    return (f'<text x="{x}" y="{y}" font-family="Arial, sans-serif" font-size="{size}" '
            f'font-weight="{weight}" fill="{color}">{escape(str(value))}</text>')


def panel(instance, palette, x, name, events, elapsed):
    width = 620
    height = 190
    scale = min(width / instance.length, height / instance.width)
    w, h = instance.length * scale, instance.width * scale
    floor = 350 - (height - h) / 2
    current = [e for e in events if e["time"] <= elapsed]
    event = current[-1] if current else dict(stage="start", target=0, best=0, placements=[], conflicts=[])
    view = event
    if event["stage"] == "fresh":
        view = next(e for e in reversed(current) if e["stage"] in CONFIRMED)
    title, note = caption(event)
    out = [label(x, 108, name, 24, "#183935", True), label(x, 143, title, 20, "#183935"),
           f'<rect x="{x}" y="{floor-h:.3f}" width="{w:.3f}" height="{h:.3f}" fill="#fffcf2" stroke="#748783"/>']
    out.append(f'<defs><clipPath id="fabric{x}"><rect x="{x}" y="{floor-h:.3f}" '
               f'width="{w:.3f}" height="{h:.3f}"/></clipPath></defs><g clip-path="url(#fabric{x})">')
    out.append(f'<g transform="translate({x} {floor}) scale({scale} {-scale})">')
    conflicts = set(view["conflicts"])
    for i, row in enumerate(view["placements"]):
        pid = row["piece_id"]
        bad = i in conflicts
        style = (f'fill="{palette[pid]}" stroke="{"#af3030" if bad else "#405654"}" '
                 f'stroke-width="{(2.1 if bad else 0.6)/scale}" stroke-linejoin="round"')
        if "center" in row:
            cx, cy = row["center"]
            out.append(f'<circle cx="{cx}" cy="{cy}" r="{instance.pieces[pid].radius}" {style}/>')
        else:
            xy = " ".join(f"{a:.3f},{b:.3f}" for a, b in row["vertices"])
            out.append(f'<polygon points="{xy}" {style}/>')
    out.append('</g></g>')
    n = event["best"]
    pct = 100 * (1 - n * instance.kit_area / instance.fabric_area)
    out += [label(x, 384, f"Đang giữ   {n} bộ    ·    {pct:.1f}% WA", 21, "#16574f", True),
            label(x, 418, note, 17)]
    return "".join(out)


def render_gif(data, out):
    """Merge timestamps on a common clock, holding each milestone long enough to read."""
    instance = parse_instance(data["instance"])
    palette = piece_colors(instance)
    traces = data["traces"]
    times = sorted({e["time"] for trace in traces.values() for e in trace})
    with tempfile.TemporaryDirectory() as directory:
        temp = Path(directory)
        # Start with both final layouts for viewers that only show a GIF thumbnail.
        for i, t in enumerate([times[-1], *times]):
            clock = "Kết quả hai lượt" if i == 0 else f"Mốc tìm kiếm  {t:.2f} s"
            svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="1344" height="486">',
                   '<rect width="100%" height="100%" fill="#f5f7f4"/>',
                   label(36, 40, f"{Path(data['input']).stem}   /   Hai cách xếp thêm một bộ", 29, "#163c37", True),
                   label(36, 68, f"{instance.length} × {instance.width} mm   ·   seed {data['seed']}   ·   "
                         f"{data['budget']:g} s mỗi solver   ·   Auto {data['workers']} worker", 18),
                   label(1092, 43, clock, 19, "#16574f", True)]
            for x, (name, trace) in zip((36, 686), traces.items()):
                svg.append(panel(instance, palette, x, name, trace, t))
            svg += [label(36, 464, "Cùng màu = cùng loại mảnh.   •   Viền đỏ = vi phạm khe hoặc biên.   •   Mỗi khung là một mốc quan sát.", 17),
                    '</svg>']
            subprocess.run(["rsvg-convert", "-o", str(temp / f"{i:04d}.png")],
                           input="".join(svg).encode(), check=True)
        ffmpeg = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y"]
        frames = ["-framerate", "1", "-i", str(temp / "%04d.png")]
        subprocess.run([*ffmpeg, *frames, "-vf", "palettegen", "-frames:v", "1",
                        str(temp / "palette.png")], check=True)
        gif = temp / "playback.gif"
        subprocess.run([*ffmpeg, *frames, "-i", str(temp / "palette.png"), "-lavfi",
                        "paletteuse=dither=bayer", "-loop", "0", "-final_delay", "450", str(gif)], check=True)
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(gif, out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("-o", "--output", type=Path, required=True)
    parser.add_argument("--budget", type=float, default=20)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--num-workers", type=int, default=2, help="native workers for Sparrow-auto")
    args = parser.parse_args()
    if not 0 < args.budget <= 120 or args.num_workers < 1 or args.output.suffix.lower() != ".gif":
        parser.error("expected .gif output, 0 < budget <= 120, and at least one worker")
    if args.output.with_suffix(".json").resolve() == args.input.resolve():
        parser.error("choose a different output path to avoid overwriting the input with the trace")
    if not all(shutil.which(exe) for exe in ("ffmpeg", "rsvg-convert")):
        parser.error("rendering requires ffmpeg and rsvg-convert on PATH")
    raw = read_json(args.input)
    instance = parse_instance(raw)
    traces = {name: record(instance, name, args.budget, args.seed, args.num_workers)
              for name in ("sparrow-auto", "sparrow-v2")}
    data = dict(input=str(args.input), instance=raw, budget=args.budget, seed=args.seed,
                workers=args.num_workers, traces=traces)
    write_json(args.output.with_suffix(".json"), data)
    render_gif(data, args.output)
    print(args.output)


if __name__ == "__main__":
    main()
