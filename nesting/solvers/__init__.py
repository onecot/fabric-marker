"""Register solvers with the same instance, seed, deadline and angles interface."""

from . import shelf, sparrow

SOLVERS = {"shelf": shelf.solve, "sparrow": sparrow.solve}
