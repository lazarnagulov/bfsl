"""Semantic analysis passes over the IR.

:func:`analyze` runs the passes in order on IR that satisfies the structural invariants
(:func:`bfsl.ir.check_invariants`):

1. name resolution (:mod:`bfsl.analysis.resolve`),
2. type checking (:mod:`bfsl.analysis.types`),
3. constant evaluation (:mod:`bfsl.analysis.constants`).
"""

from bfsl.analysis.constants import evaluate_constants
from bfsl.analysis.resolve import resolve
from bfsl.analysis.semantics import Semantics, Value
from bfsl.analysis.types import check_types
from bfsl.ir import Module


def analyze(module: Module) -> Semantics:
    sema = Semantics(module)
    resolve(sema)
    check_types(sema)
    evaluate_constants(sema)
    return sema


__all__ = ["Semantics", "Value", "analyze"]
