# Problem Specification & Geometric Contract

This project addresses the **2D Irregular Kit Nesting** problem from [HCMIU IT Hackathon 2026](https://www.facebook.com/cseiu.info/posts/pfbid02wCrXrhiQM6SquwrbJYsduvcys6bioWCQpVRwWhgfqvQaW19SGbuUqWA7LW2nUcWQl) ([official problem statement](https://docs.google.com/document/d/1njmnKPSuhtUYkZwaulVTtCOkXdtalkSG/edit?usp=sharing)): pack as many **complete kits** of irregular polygons and circles as possible onto a fixed rectangular sheet while minimizing wasted area.

## Objective

Given a rectangular sheet of length `L` and width `W` (typically `6,000 × 1,500 mm`, total area `9.0 m²`) and a kit definition with piece types $i$ of area $A_i$ and required multiplicity $q_i$:

- One complete kit has area $A_{\text{kit}} = \sum_i q_i A_i$.
- Packing $n$ complete kits yields **Waste Area**:
  $$\text{WA} = L \cdot W - n \cdot A_{\text{kit}} \quad (\text{mm}^2)$$
- **Utilization** is $\frac{n \cdot A_{\text{kit}}}{L \cdot W}$, bounded above by the area upper bound $\lfloor L \cdot W / A_{\text{kit}} \rfloor$.
- Lower aggregate WA across a test suite ranks higher (within `0.01 mm²` ties break on runtime). Invalid or timed-out runs (`>120 s` per case) receive `n = 0`, `WA = L × W`.

## Geometric Constraints

- **Rigid transforms only:** Each piece may translate and rotate continuously in $[0^\circ, 360^\circ)$ without scaling, shearing, or reflection.
- **Closed sheet boundary:** All pieces must lie inside $[0, L] \times [0, W]$ (touching the boundary is allowed; no margin is required against the sheet edge).
- **1 mm pairwise clearance:** Minimum Euclidean distance between every pair of placed pieces (including within the same kit) must be at least `1.0 mm`. Nesting inside concavities (e.g., L- or U-shapes) is valid whenever the `1.0 mm` gap holds.
- **Complete kits:** Every `set_id` must contain the exact required `quantity` of each `piece_id`. Pieces from different kits may interleave freely.
- **Polygon & circle limits:** Up to 30 piece types and 40 total pieces per kit; polygons are simple, hole-free, counter-clockwise with `3–256` vertices (collinear vertices preserved); circles have integer radius `≥ 1 mm`.

## JSON I/O Contract

**Input JSON**

```json
{
  "L": 6000,
  "W": 1500,
  "pieces": [
    {"id": "R1", "quantity": 2, "vertices": [[0, 0], [60, 0], [60, 80], [0, 80]]},
    {"id": "C1", "quantity": 1, "radius": 50}
  ]
}
```

**Output JSON**

```json
{
  "placements": [
    {"set_id": 1, "piece_id": "R1", "vertices": [[0, 0], [60, 0], [60, 80], [0, 80]]},
    {"set_id": 1, "piece_id": "R1", "vertices": [[180, 0], [180, 60], [100, 60], [100, 0]]},
    {"set_id": 1, "piece_id": "C1", "center": [260, 50]}
  ]
}
```

- Polygon coordinates are reconstructed directly from template vertices around the polygon area centroid via $Q = C + R(\theta)(P - G)$ to avoid floating-point drift.
- The independent checker ([nesting/checker.py](../nesting/checker.py)) fits the optimal rigid transform per placed polygon, enforces vertex error $\le 10^{-6}\text{ mm}$, and validates boundary inclusion and `1.0 mm` pairwise clearance using exact circle/polygon geometry.
