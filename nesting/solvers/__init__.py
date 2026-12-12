"""Register solvers with the same instance, seed, deadline and angles interface."""

from . import blf, shelf, sparrow

SOLVERS = {
    "shelf": shelf.solve,
    "blf": blf.solve,
    "sparrow": sparrow.solve,
    "sparrow-auto": sparrow.solve_auto,
    "sparrow-binary": sparrow.solve_binary,
}
SOLVER_PARAMETERS = {
    "shelf": shelf.PARAMETERS,
    "blf": blf.PARAMETERS,
    "sparrow": sparrow.PARAMETERS,
    "sparrow-auto": sparrow.AUTO_PARAMETERS,
    "sparrow-binary": sparrow.BINARY_PARAMETERS,
}

SPARROW_SOLVERS = frozenset(name for name, params in SOLVER_PARAMETERS.items() if "num_workers" in params)
