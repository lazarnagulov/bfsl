"""Semantic analysis passes over the IR.

:func:`analyze` runs the passes in order on IR that satisfies the structural invariants
(:func:`bfsl.ir.check_invariants`):

1. name resolution (:mod:`bfsl.analysis.resolve`),
2. type checking (:mod:`bfsl.analysis.types`),
3. constant evaluation (:mod:`bfsl.analysis.constants`),
4. semantic checks (:mod:`bfsl.analysis.checks`).

Layout analysis (:mod:`bfsl.analysis.layout`) runs after these, when they reported no errors.
"""

from bfsl.analysis.checks import check_semantics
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
    check_semantics(sema)
    return sema


__all__ = ["Semantics", "Value", "analyze"]
