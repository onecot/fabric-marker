"""Register solvers with the same instance, seed, deadline and angles interface."""

from . import shelf

SOLVERS = {"shelf": shelf.solve}
SOLVER_PARAMETERS = {"shelf": shelf.PARAMETERS}
