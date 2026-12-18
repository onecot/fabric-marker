"""Register solvers with the same instance, seed, deadline and angles interface."""

from . import blf, shelf, sparrow


def solve_v2(instance, **options):
    # Defer the NumPy/Shapely geometry engine until this solver is selected.
    from .sparrow_v2 import solve
    return solve(instance, **options)


SOLVERS = {
    "shelf": shelf.solve,
    "blf": blf.solve,
    "sparrow": sparrow.solve,
    "sparrow-auto": sparrow.solve_auto,
    "sparrow-auto-early-exit": sparrow.solve_auto_early_exit,
    "sparrow-hybrid": sparrow.solve_hybrid,
    "sparrow-binary": sparrow.solve_binary,
    "sparrow-v2": solve_v2,
}
SOLVER_PARAMETERS = {
    "shelf": shelf.PARAMETERS,
    "blf": blf.PARAMETERS,
    "sparrow": sparrow.PARAMETERS,
    "sparrow-auto": sparrow.AUTO_PARAMETERS,
    "sparrow-auto-early-exit": sparrow.EARLY_EXIT_PARAMETERS,
    "sparrow-hybrid": sparrow.HYBRID_PARAMETERS,
    "sparrow-binary": sparrow.BINARY_PARAMETERS,
    "sparrow-v2": {
        "initial_layout": "interlocking rows and columns",
        "refinement": "strip compaction, pocket filling and guided local search",
        "rotation": "free unless pinned by piece ID",
        "circle_policy": "direct geometry",
    },
}

SPARROW_SOLVERS = frozenset(name for name, params in SOLVER_PARAMETERS.items() if "num_workers" in params)
