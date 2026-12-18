from datetime import datetime


def lines(frame, width):
    events = list(frame.events)
    for name, s in frame.nodes.items():
        events.extend((ts, name, message) for ts, message in s.events)
    return [f"{datetime.fromtimestamp(ts):%H:%M:%S}  {name:<17}  {text}"
            for ts, name, text in sorted(events, reverse=True)[:6]]
