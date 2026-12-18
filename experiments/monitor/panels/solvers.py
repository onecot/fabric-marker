"""Separate scores so different partial inputs do not look like a head-to-head result."""


def lines(frame, width):
    solvers = dict.fromkeys(key for s in frame.nodes.values() for key in s.solvers)
    rows = []
    for solver in solvers:
        samples = [s.solvers[solver] for s in frame.nodes.values() if solver in s.solvers]
        done = sum(s["done"] for s in samples)
        total = sum(s["total"] for s in samples)
        errors = sum(s["errors"] for s in samples)
        timeouts = sum(s["timeouts"] for s in samples)
        wa = sum(s["wa"] for s in samples)
        row = f"{solver:<15} {done:>4}/{total:<4}   lỗi {errors} · TO {timeouts}"
        if done:
            area = sum(s.get("area") or 0 for s in samples) if all(s.get("area") is not None for s in samples) else 0
            pct = f" ({wa/area:.2%})" if area else ""
            row += f"   WA {wa/1e6:,.2f} m²{pct}   TB {sum(s['seconds'] for s in samples)/done:.1f}s/ca"
        rows.append(row)
    return rows
