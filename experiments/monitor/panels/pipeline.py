STEPS = {
    "pack": "Nguồn", "upload": "Blob", "provision": "Cấp VM", "launch": "Cài đặt",
    "run": "Chạy", "ready": "Chờ thu", "download": "Tải về", "merge": "Ghép",
    "report": "Xuất", "done": "Xong",
}


def lines(frame, width):
    if frame.source == "LOCAL":
        return []
    if frame.phase == "failed":
        return ["Khởi chạy bị gián đoạn · kiểm tra terminal điều phối"]
    if frame.phase == "collect_failed":
        return ["Thu kết quả bị gián đoạn · kiểm tra terminal chạy collect"]
    if frame.phase == "ready":
        return ["Đủ gói trên Blob · chờ lệnh collect trên máy điều phối"]
    if frame.phase not in STEPS:
        return [frame.phase]
    steps = {k: v for k, v in STEPS.items() if k != "ready"}
    current = list(steps).index(frame.phase)
    text = " › ".join(f"[{v}]" if k == frame.phase else v for k, v in steps.items())
    if len(text) > width:
        return [f"Bước {current+1}/{len(steps)}  ·  {steps[frame.phase]}"]
    return [text]
