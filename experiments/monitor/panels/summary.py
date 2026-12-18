from ..model import duration


def lines(frame, width):
    samples = frame.nodes.values()
    if not samples:
        return []
    done, total = frame.done, frame.total
    ratio = done / total if total else 0
    bar_width = max(0, min(40, width - 36))
    filled = round(ratio * bar_width)
    bar = ("━" * filled + "─" * (bar_width - filled) + "  ") if bar_width else ""
    eta = f"   ETA {duration(frame.eta)}" if done < total else ""
    result = [f"{bar}{done}/{total}  {ratio:.1%}{eta}"]
    ok = sum(s.ok for s in samples)
    errors = sum(s.errors for s in samples)
    timeouts = sum(s.timeouts for s in samples)
    scored = ok + errors + timeouts
    counts = f"Hợp lệ {ok}   Lỗi {errors}   Timeout {timeouts}"
    wa = sum(s.wa for s in samples)
    area = sum(s.area or 0 for s in samples) if all(s.area is not None for s in samples) else 0
    label = f"WA {wa/1e6:,.2f} m²" if scored else "WA —"
    if area:
        label += f" ({wa/area:.2%})"
    if scored != done:
        result.append(f"Chỉ có điểm của {scored}/{done} ca đã lưu")
    if any(s.status in ("offline", "stale") for s in samples):
        result.append("Dữ liệu chưa đủ mới · dùng số liệu gần nhất")
    if any(s.solvers for s in samples):
        return [*result, counts]
    if len(counts) + 4 + len(label) <= width:
        return [*result, counts + "    " + label]
    return [*result, counts, label]
