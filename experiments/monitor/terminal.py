"""Compose independent text panels. Only this layer knows about terminal controls."""

import math
import os
import shutil
import sys
from datetime import datetime
from time import sleep

from .panels import PANELS


def layout(option):
    names = list(PANELS) if option is None else [p.strip() for p in option.split(",")]
    if len(set(names)) != len(names) or any(p not in PANELS for p in names):
        raise ValueError("Chọn các mục khác nhau trong " + ", ".join(PANELS))
    return names


def render(frame, panels, width, height=None, color=False):
    width = max(1, width - 2)

    def line(text, style=None):
        # Solver messages and filenames may contain terminal controls.
        text = "".join(c if c.isprintable() else " " for c in text)
        if len(text) > width:
            text = text[:width-1] + "…"
        if color and style:
            text = f"\033[{style}m{text}\033[0m"
        return " " + text

    stamp = datetime.fromtimestamp(frame.now).strftime("%H:%M:%S")
    heading = f"{frame.source}   /   {frame.title}"
    if len(heading) + 11 <= width:
        heading = heading.ljust(width-8) + stamp
    output = [line(heading, "1;96")]
    sections = {}
    for key in panels:
        label, make_lines = PANELS[key]
        rows = make_lines(frame, width)
        if not rows and len(panels) == 1:
            rows = ["Chưa có dữ liệu"]
        if rows:
            sections[key] = (label, rows)
    # Make room for all sections before showing extra history or additional job rows.
    if height:
        excess = 1 + sum(bool(title) + len(rows) for title, rows in sections.values()) - height
        for key in ("events", "cases", "workers"):
            if excess <= 0 or key not in sections:
                continue
            rows = sections[key][1]
            keep = max(2 if key == "workers" else 1, len(rows) - excess)
            if keep < len(rows):
                excess -= len(rows) - keep
                del rows[keep:]
                if key != "events":
                    rows[-1] = rows[-1][:max(0, width - 2)] + " …"
    for key, (label, rows) in sections.items():
        if label:
            output.append(line(f"─ {label} ".ljust(width, "─"), "36"))
        for i, text in enumerate(rows):
            style = None
            if key == "workers" and any(x in text for x in ("Lỗi đọc", "Đã dừng", "Dữ liệu cũ", "Lỗi ")):
                style = "1;33"
            elif (key == "summary" and not i) or key == "results":
                style = "1;92"
            elif key == "pipeline":
                style = "1;97"
            elif key == "workers" and not i:
                style = "2"
            output.append(line(text, style))
    return "\n".join(output[:height])


def source_for(args, once):
    suite = getattr(args, "suite", None)
    if args.source == "demo":
        if args.target:
            raise ValueError("Demo không cần đường dẫn hoặc mã lượt")
        from experiments.azure_plan import SUITES
        from .demo import Demo

        return Demo(start=13 if once else 0, solvers=SUITES[suite or "classic"])
    if suite:
        raise ValueError("--suite chỉ dùng cho monitor demo. Lượt thực đọc cấu hình đã lưu.")
    if not args.target:
        raise ValueError("Cần đường dẫn RUN cho local hoặc mã BATCH cho azure")
    if args.source == "local":
        from .local import Local

        return Local(args.target)
    from .cloud import Cloud

    return Cloud(args.target, background=not once)


def watch(args):
    panels = layout(args.panels)
    interval = args.interval if args.interval is not None else (0.7 if args.source == "demo" else 1)
    if not math.isfinite(interval) or interval <= 0:
        raise ValueError("--interval phải là số dương hữu hạn")
    once = args.once or not sys.stdout.isatty() or os.environ.get("TERM") == "dumb"
    source = source_for(args, once)
    try:
        if not once:
            print("\033[?25l\033[2J", end="", flush=True)
        while True:
            frame = source.read()
            size = shutil.get_terminal_size(fallback=(110, 32))
            if once:
                print(render(frame, panels, size.columns))
                break
            content = render(frame, panels, size.columns, max(1, size.lines - 1), "NO_COLOR" not in os.environ)
            print("\033[H" + content.replace("\n", "\033[K\n") + "\033[K\033[J", end="", flush=True)
            if frame.phase in ("done", "paused", "failed"):
                break
            sleep(interval)
    except KeyboardInterrupt:
        pass
    finally:
        if not once:
            print("\033[?25h", flush=True)
    return 0
