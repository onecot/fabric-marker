from ..model import duration

LABELS = {
    "running": "Đang chạy", "waiting": "Đang chờ", "upload": "Có nguồn", "provision": "Đã cấp VM",
    "launch": "Đã gửi lệnh", "installing": "Cài đặt", "paused": "Tạm dừng", "stale": "Dữ liệu cũ",
    "offline": "Lỗi đọc", "stopped": "Đã dừng", "failed": "Lỗi", "saved": "Checkpoint",
    "complete": "Hoàn tất", "uploading": "Đang gửi", "uploaded": "Trên Blob",
    "verified": "Đã kiểm tra", "merged": "Đã ghép",
}


def percent(value):
    return f"{value:.0f}%" if value is not None else "—"


def lines(frame, width):
    if not frame.nodes:
        return []
    cols = [("Máy", 19), ("Trạng thái", 11), ("Đã lưu", 9), ("CPU", 4), ("RAM", 4),
            ("Cách đây", 8), ("ETA", 6), ("Lỗi+TO", 6), ("WA", 8)]
    if width < 41:
        cols[0] = ("Máy", 5)
    result = []
    for name, sample in [(None, None), *frame.nodes.items()]:
        if sample is None:
            values = [title for title, _ in cols]
        else:
            s = sample
            machine = name
            if s.solvers:
                machine = name if width >= 41 else "VM " + name.split()[0]
            elif s.shard:
                machine = f"{s.shard.split('/')[0]} {name}" if width >= 41 else s.shard
            recent = s.status in ("running", "stale", "offline")
            age = duration(frame.now - s.updated) if s.updated and recent else "—"
            values = [machine, LABELS.get(s.status, s.status), f"{s.done}/{s.total}",
                      percent(s.cpu), percent(s.ram), age, duration(s.eta) if s.done < s.total else "—",
                      f"{s.errors}+{s.timeouts}" if s.scored == s.done else "—",
                      f"{s.wa/s.area:.2%}" if s.area else "—"]
        row = ""
        for i, (value, (_, size)) in enumerate(zip(values, cols)):
            if len(row) + size + bool(row) > width:
                break
            row += (" " if row else "") + (value.ljust(size) if i < 2 else value.rjust(size))
        result.append(row.rstrip())
    return result
