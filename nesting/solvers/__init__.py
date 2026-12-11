"""Register solvers with the same instance, seed, deadline and angles interface."""

from . import blf, shelf, sparrow

SOLVERS = {
    "shelf": shelf.solve,
    "blf": blf.solve,
    "sparrow": sparrow.solve,
    "sparrow-auto": sparrow.solve_auto,
}
SOLVER_PARAMETERS = {
    "shelf": shelf.PARAMETERS,
    "blf": blf.PARAMETERS,
    "sparrow": sparrow.PARAMETERS,
    "sparrow-auto": sparrow.AUTO_PARAMETERS,
}
