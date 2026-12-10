"""Export printable SVG from the actual submission, including checker diagnostics."""

from pathlib import Path
from xml.etree import ElementTree as ET

from .model import point

COLORS = ("#73a9a5", "#ecb887", "#96a9cd", "#b6c992", "#d7b1c7", "#e1c981")


def render(instance, output, report, path):
    length, width = instance.length, instance.width
    svg = ET.Element("svg", xmlns="http://www.w3.org/2000/svg", viewBox=f"0 0 {length} {width}")
    ET.SubElement(svg, "title").text = f"Nesting: {report['n']} complete kits"
    ET.SubElement(svg, "desc").text = "\n".join(e["message"] for e in report["errors"])
    ET.SubElement(svg, "rect", width=str(length), height=str(width), fill="#fffdf5", stroke="#555")
    group = ET.SubElement(svg, "g", transform=f"translate(0 {width}) scale(1 -1)")
    bad = {i for error in report["errors"] for i in error["placements"]}
    palette = {name: COLORS[i % len(COLORS)] for i, name in enumerate(instance.pieces)}
    rows = output.get("placements", []) if isinstance(output, dict) else []
    for i, row in enumerate(rows if isinstance(rows, list) else []):
        if not isinstance(row, dict):
            continue
        name = row.get("piece_id")
        piece = instance.pieces.get(name) if isinstance(name, str) else None
        style = {
            "fill": "#ffaca6" if i in bad else palette.get(str(name), "#cccccc"),
            "stroke": "#be1622" if i in bad else "#34434a",
            "stroke-width": "2" if i in bad else "0.6",
        }
        try:
            if piece and piece.radius is not None:
                x, y = point(row.get("center"))
                element = ET.SubElement(
                    group, "circle", cx=str(x), cy=str(y), r=str(piece.radius), **style
                )
            else:
                coords = [point(p) for p in row["vertices"]]
                element = ET.SubElement(
                    group, "polygon", points=" ".join(f"{x},{y}" for x, y in coords), **style
                )
        except KeyError, TypeError, ValueError, OverflowError:
            continue  # No drawable coordinates. The diagnostic remains in the SVG description.
        ET.SubElement(element, "title").text = f"#{i}: {name}, set {row.get('set_id')}"
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    ET.ElementTree(svg).write(path, encoding="utf-8", xml_declaration=True)
