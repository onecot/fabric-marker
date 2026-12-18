"""Strip settings that the CLI can read without loading NumPy or Shapely."""

SAFE_GAP = 1.002
PAD = 0.512
V3_EDGE_EPS = 1e-4
V3_STAGE_1A_SECONDS = 2.0
V3_STAGE_1AB_SECONDS = 26.0
V3_GRACE_FRAC = 0.80

V3_PARAMETERS = {
    "gap_mm": SAFE_GAP,
    "pad_mm": PAD,
    "edge_eps_mm": V3_EDGE_EPS,
    "stages": "dual-axis-multi-blueprint + multi-round-compacted-strips + sized-pocket-fast-cursor-blf",
    "stage_1a_limit_s": V3_STAGE_1A_SECONDS,
    "stage_1ab_limit_s": V3_STAGE_1AB_SECONDS,
    "grace_frac": V3_GRACE_FRAC,
    "rotation": "free unless pinned by piece ID",
    "circle_policy": "direct geometry",
}
