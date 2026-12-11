"""Register solvers with the same instance, seed, deadline and angles interface."""

from . import blf, shelf

SOLVERS = {"shelf": shelf.solve, "blf": blf.solve}
SOLVER_PARAMETERS = {"shelf": shelf.PARAMETERS, "blf": blf.PARAMETERS}
