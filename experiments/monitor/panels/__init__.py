"""Registry order is the default layout. Each view only needs a Frame and a width."""

from . import cases, events, pipeline, results, solvers, summary, workers

PANELS = {
    "pipeline": ("", pipeline.lines),
    "summary": ("Tổng quan", summary.lines),
    "solvers": ("Solver · số liệu trên các ca đã chấm", solvers.lines),
    "results": ("Kết quả", results.lines),
    "workers": ("Máy / tài nguyên", workers.lines),
    "cases": ("Ca đang chạy · n tốt nhất → mục tiêu", cases.lines),
    "events": ("Gần đây", events.lines),
}
