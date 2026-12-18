"""Fixtures shared by the IR tests."""

from collections.abc import Callable
from typing import cast

import pytest
from support import examples
from support.build import located as _located

from bfsl.ir import Field, Module, Node, Padding, StructDecl


@pytest.fixture
def png() -> Module:
    return examples.png()


@pytest.fixture
def png_module() -> Callable[[], Module]:
    """Build a fresh PNG module on each call."""
    return examples.png


@pytest.fixture
def located() -> Callable[..., Node]:
    return _located


@pytest.fixture
def build() -> Callable[..., Module]:
    """Wrap fields in a located ``struct S`` inside a module."""

    def _build(*members: Field | Padding) -> Module:
        return cast(Module, _located(Module(declarations=[StructDecl(name="S", members=list(members))])))

    return _build
