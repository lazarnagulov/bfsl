from bfsl.backends.c.naming import NameFormatter
from bfsl.backends.c.view_builder import build_module_view
from bfsl.backends.c.view_models import TypeDefKind
from bfsl.ir.nodes import (
    Field,
    IntKind,
    IntType,
    Module,
    NamedType,
    StructDecl,
    UnionAlternative,
    UnionDecl,
)


def test_build_module_view_orders_union_after_struct_dependency() -> None:
    hdr = StructDecl(
        name="ImageHeader",
        members=[Field(name="width", type=IntType(kind=IntKind.U32))],
    )
    chunk = UnionDecl(
        name="ChunkData",
        alternatives=[
            UnionAlternative(name="ihdr", type=NamedType(name="ImageHeader", target=hdr)),
        ],
    )
    module = Module(declarations=[chunk, hdr])

    view = build_module_view(module, module_name="png", formatter=NameFormatter())
    kinds_and_names = [(td.kind, td.view.name) for td in view.type_defs]

    assert kinds_and_names.index((TypeDefKind.STRUCT, "ImageHeader")) < kinds_and_names.index(
        (TypeDefKind.UNION, "ChunkData")
    )
    assert all(isinstance(td.kind, TypeDefKind) for td in view.type_defs)
