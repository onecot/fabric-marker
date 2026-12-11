"""One isolated native strip-packing attempt. Exchange JSON over stdin/stdout."""

import json
import sys

import spyrrow


def main():
    request = json.load(sys.stdin)
    items = []
    for item in request["items"]:
        item["shape"] = list(map(tuple, item["shape"]))
        items.append(spyrrow.Item(**item))
    strip = spyrrow.StripPackingInstance("next-kit", request["height"], items)
    config = spyrrow.StripPackingConfig(**request["config"])
    solution = strip.solve(config)
    placements = []
    for item in solution.placed_items:
        if item.reflected:
            raise ValueError("unexpected reflected item")
        placements.append([item.id, *item.translation, item.rotation])
    json.dump({"width": solution.width, "placements": placements}, sys.stdout, allow_nan=False)


if __name__ == "__main__":
    main()
