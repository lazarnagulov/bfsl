import pytest
from support import examples
from support.build import (
    array,
    bit,
    bitfield,
    bytes_,
    call,
    const,
    decls,
    enum,
    field,
    format_,
    module,
    op,
    pad,
    remaining,
    self_,
    struct,
    switch,
    unary,
    union,
    until,
    while_,
)

from bfsl.analysis import analyze
from bfsl.analysis.functions import FUNCTIONS, Function, Param, Phase
from bfsl.analysis.layout import FieldLayout, ModuleLayout, compute_layout
from bfsl.analysis.semantics import INT
from bfsl.ir import Field


@pytest.fixture
def layout_builtins(monkeypatch):
    params = (Param.TYPE, Param.TYPE)
    monkeypatch.setitem(FUNCTIONS, "bigger_of", Function(params, INT, Phase.LAYOUT, max))
    monkeypatch.setitem(FUNCTIONS, "mystery_of", Function(params, INT, Phase.LAYOUT))


def layout_of(m) -> ModuleLayout:
    sema = analyze(m)
    assert not sema.has_errors, [d.message for d in sema.diagnostics]
    return compute_layout(m, sema)


def field_layout_of(lay: ModuleLayout, field: Field) -> FieldLayout:
    result = lay.field_layout(field)
    assert result is not None, f"no layout for field {field.name!r}"
    return result


def codes(m) -> list[str | None]:
    return [d.code for d in layout_of(m).diagnostics]


def table(lay: ModuleLayout, composite) -> list[tuple]:
    fields = lay.composites[composite].fields
    return [(f.name, fields[f].offset, fields[f].size) for f in composite.members if isinstance(f, Field)]


def repeated(element, name="items", *, until_=False) -> Field:
    if until_:
        return field(name, array(element), repeat=until(op(remaining(), "==", 0)))
    return field(name, array(element), repeat=while_(op(remaining(), ">", 0)))


def rest_struct(name="Rest"):
    return struct(name, field("content", bytes_(remaining())))


def dynamic_struct(*asserts):
    return struct(
        "D", field("n", "u8"), field("data", bytes_("n")), field("tail", "u8"), asserts=list(asserts)
    )


def header(*asserts):
    return struct(
        "Header", field("a", "u8"), field("b", "u16"), pad(2), field("c", "u8"), asserts=list(asserts)
    )


def test_offsets_are_consecutive_and_not_aligned():
    s = struct("S", field("a", "u8"), field("b", "u32"), field("c", bytes_(3)), field("d", array("u16", 2)))
    lay = layout_of(module(s))
    assert table(lay, s) == [("a", 0, 1), ("b", 1, 4), ("c", 5, 3), ("d", 8, 4)]
    assert lay.composites[s].size == 12
    assert lay.composites[s].is_fixed_size


def test_empty_struct_and_format_have_size_zero():
    s, f = struct("S"), format_("F")
    lay = layout_of(module(s, f))
    assert lay.composites[s].size == lay.composites[f].size == 0
    assert table(lay, s) == []


def test_enum_and_bitfield_sizes_come_from_their_storage_type():
    e, b = enum("E", "u16", {"A": 1}), bitfield("B", "u32", bit("all", 32))
    s = struct("S", field("e", "E"), field("b", "B"))
    lay = layout_of(module(e, b, s))
    assert (lay.type_sizes[e], lay.type_sizes[b]) == (2, 4)
    assert table(lay, s) == [("e", 0, 2), ("b", 2, 4)]


def test_nested_structs_and_arrays():
    inner = struct("Inner", field("x", "u8"), field("y", "u16"))
    s = struct(
        "S",
        field("a", "u8"),
        field("inner", "Inner"),
        field("many", array("Inner", 3)),
        field("grid", array(array("u8", 3), 2)),
    )
    lay = layout_of(module(inner, s))
    assert lay.type_sizes[inner] == 3
    assert table(lay, s) == [("a", 0, 1), ("inner", 1, 3), ("many", 4, 9), ("grid", 13, 6)]
    assert lay.type_sizes[s] == 19


def test_constants_can_be_used_in_lengths():
    s = struct("S", field("a", bytes_("N")), field("b", array("u16", op("N", "*", 2))))
    lay = layout_of(module(const("N", "u8", 4), s))
    assert table(lay, s) == [("a", 0, 4), ("b", 4, 16)]


def test_zero_lengths_are_valid():
    s = struct("S", field("a", bytes_(0)), field("b", array("u8", 0)), pad(0), field("c", "u8"))
    lay = layout_of(module(s))
    assert lay.diagnostics == []
    assert table(lay, s) == [("a", 0, 0), ("b", 0, 0), ("c", 0, 1)]


def test_padding_advances_the_offset_but_is_not_a_field():
    s = struct("S", field("a", "u8"), pad(3), field("b", "u32"))
    lay = layout_of(module(s))
    assert table(lay, s) == [("a", 0, 1), ("b", 4, 4)]
    assert lay.composites[s].size == 8
    assert len(lay.composites[s].fields) == 2


def test_padding_at_the_start_and_at_the_end():
    s = struct("S", pad(2), field("a", "u8"), pad(5))
    lay = layout_of(module(s))
    assert table(lay, s) == [("a", 2, 1)]
    assert lay.composites[s].size == 8


def test_conditional_padding_makes_the_following_offsets_unknown():
    s = struct("S", field("n", "u8"), pad(2, if_=op("n", "!=", 0)), field("b", "u8"))
    lay = layout_of(module(s))
    assert table(lay, s) == [("n", 0, 1), ("b", None, 1)]
    assert lay.composites[s].size is None


def test_conditional_field_has_no_offset_and_no_size():
    n, opt, tail = field("n", "u8"), field("opt", "u32", if_=op("n", "!=", 0)), field("tail", "u16")
    s = struct("S", n, opt, tail)
    lay = layout_of(module(s))
    assert table(lay, s) == [("n", 0, 1), ("opt", None, None), ("tail", None, 2)]
    assert lay.composites[s].size is None
    assert not lay.composites[s].is_fixed_size
    assert field_layout_of(lay, n).is_static
    assert not field_layout_of(lay, tail).is_static


def test_field_with_a_length_from_another_field():
    s = struct("S", field("n", "u8"), field("data", bytes_("n")), field("tail", "u8"))
    lay = layout_of(module(s))
    assert table(lay, s) == [("n", 0, 1), ("data", 1, None), ("tail", None, 1)]
    assert lay.composites[s].size is None


def test_repeated_field_has_an_offset_but_no_size():
    s = struct("S", field("a", "u8"), repeated("u8", "xs"), field("b", "u8"))
    assert table(layout_of(module(s)), s) == [("a", 0, 1), ("xs", 1, None), ("b", None, 1)]


@pytest.mark.parametrize("size_clause", [None, 4])
def test_switch_field_has_an_offset_but_no_size(size_clause):
    u = union("U", a="u8", b="u32")
    s = struct(
        "S",
        field("k", "u8"),
        field("x", "U", size=size_clause, switch=switch("k", [(1, "a")], default="b")),
        field("t", "u8"),
    )
    assert table(layout_of(module(u, s)), s) == [("k", 0, 1), ("x", 1, None), ("t", None, 1)]


def test_field_of_a_dynamic_struct_type():
    dyn = struct("Dyn", field("n", "u8"), field("data", bytes_("n")))
    outer = struct("Outer", field("a", "u8"), field("d", "Dyn"), field("z", "u8"))
    lay = layout_of(module(dyn, outer))
    assert lay.type_sizes[dyn] is None
    assert table(lay, outer) == [("a", 0, 1), ("d", 1, None), ("z", None, 1)]
    assert lay.type_sizes[outer] is None


def test_array_of_dynamic_structs_has_no_size():
    dyn = struct("Dyn", field("n", "u8"), field("data", bytes_("n")))
    s = struct("S", field("xs", array("Dyn", 2)))
    assert table(layout_of(module(dyn, s)), s) == [("xs", 0, None)]


def test_remaining_bytes_have_no_size():
    s = struct("S", field("a", "u8"), field("rest", bytes_(remaining())))
    lay = layout_of(module(s))
    assert table(lay, s) == [("a", 0, 1), ("rest", 1, None)]
    assert lay.composites[s].size is None


def test_size_clause_with_a_constant_gives_the_field_a_static_size():
    rest = rest_struct()
    s = struct("S", field("a", "u8"), field("p", "Rest", size=8), field("b", "u8"))
    lay = layout_of(module(rest, s))
    assert lay.type_sizes[rest] is None
    assert table(lay, s) == [("a", 0, 1), ("p", 1, 8), ("b", 9, 1)]
    assert lay.type_sizes[s] == 10


def test_size_clause_from_a_field_is_not_static():
    s = struct("S", field("len", "u8"), field("p", "Rest", size="len"), field("b", "u8"))
    assert table(layout_of(module(rest_struct(), s)), s) == [("len", 0, 1), ("p", 1, None), ("b", None, 1)]


@pytest.mark.parametrize(
    "alternatives, size",
    [
        ({"a": "u8", "b": "u32", "c": bytes_(2)}, 4),
        ({"a": "u16", "b": "u16"}, 2),
        ({}, 0),
        ({"a": "u8", "b": bytes_(remaining())}, None),
    ],
)
def test_union_size_is_the_largest_alternative(alternatives, size):
    u = union("U", **alternatives)
    assert layout_of(module(u)).type_sizes[u] == size


def test_union_of_structs():
    small, big = struct("Small", field("x", "u8")), struct("Big", field("x", "u32"), field("y", "u16"))
    u = union("U", small="Small", big="Big")
    assert layout_of(module(u, small, big)).type_sizes[u] == 6


def test_errors_are_reported_in_every_alternative_of_a_union():
    u = union("U", a=bytes_(remaining()), b=bytes_(unary("-", 1)))
    assert codes(module(u)) == ["layout.negative-size"]


def test_type_sizes_and_layouts_cover_every_declaration_kind():
    c = const("C", "u8", 1)
    e = enum("E", "u8", {"A": 1})
    b = bitfield("B", "u16", bit("all", 16))
    u = union("U", a="u32")
    s = struct("S", field("x", "u8"))
    f = format_("F", field("s", "S"), field("b", "B"))
    lay = layout_of(module(c, e, b, u, s, f))
    assert lay.type_sizes == {e: 1, b: 2, u: 4, s: 1, f: 3}
    assert set(lay.composites) == {s, f}
    assert set(lay.bitfields) == {b}


def test_bitfield_msb_first_positions_are_counted_from_the_least_significant_bit():
    members = [bit(name, width) for name, width in [("data_offset", 4), ("reserved", 4)]]
    members += [bit(name, 1) for name in ("cwr", "ece", "urg", "ack", "psh", "rst", "syn", "fin")]
    b = bitfield("TcpControl", "u16", *members)
    lay = layout_of(module(b))
    assert lay.diagnostics == []
    assert [lay.bitfields[b].members[m].bit_offset for m in members] == [12, 8, 7, 6, 5, 4, 3, 2, 1, 0]
    assert [lay.bitfields[b].members[m].width for m in members] == [4, 4, 1, 1, 1, 1, 1, 1, 1, 1]
    assert lay.bitfields[b].size == 2


def test_bitfield_lsb_first_positions():
    low, high = bit("sector", 6), bit("cylinder_high", 2)
    b = bitfield("CHS", "u8", low, high, order="lsb_first")
    lay = layout_of(module(b))
    assert [lay.bitfields[b].members[m].bit_offset for m in (low, high)] == [0, 6]


@pytest.mark.parametrize("storage, bits", [("u8", 8), ("u64", 64)])
@pytest.mark.parametrize("order", ["msb_first", "lsb_first"])
def test_single_member_filling_the_storage(storage, bits, order):
    only = bit("only", bits)
    b = bitfield("B", storage, only, order=order)
    lay = layout_of(module(b))
    assert lay.diagnostics == []
    assert lay.bitfields[b].members[only].bit_offset == 0
    assert lay.bitfields[b].size == bits // 8


def test_bitfield_widths_can_be_constant_expressions():
    a, rest = bit("a", "W"), bit("rest", op(8, "-", "W"))
    b = bitfield("B", "u8", a, rest)
    lay = layout_of(module(const("W", "u8", 3), b))
    assert lay.diagnostics == []
    assert [
        (lay.bitfields[b].members[m].bit_offset, lay.bitfields[b].members[m].width) for m in (a, rest)
    ] == [
        (5, 3),
        (0, 5),
    ]


def test_bitfield_member_that_does_not_fit_is_reported_at_the_member():
    first, too_wide, would_fit = bit("first", 6), bit("too_wide", 4), bit("would_fit", 2)
    b = bitfield("B", "u8", first, too_wide, would_fit)
    lay = layout_of(module(b))
    [diagnostic] = lay.diagnostics
    assert diagnostic.code == "layout.bitfield-overflow"
    assert diagnostic.location == too_wide.loc
    assert "too_wide" in diagnostic.message and "'B'" in diagnostic.message
    assert list(lay.bitfields[b].members) == [first]


def test_bitfield_that_is_not_filled_is_reported_once():
    b = bitfield("B", "u8", bit("a", 3), bit("b", 3))
    [diagnostic] = layout_of(module(b)).diagnostics
    assert diagnostic.code == "layout.bitfield-size"
    assert diagnostic.location == b.loc
    assert all(text in diagnostic.message for text in ("'B'", "6 bits", "u8", "8 bits"))


def test_bitfield_member_cannot_be_zero_bits_wide():
    zero = bit("zero", 0)
    b = bitfield("B", "u8", bit("a", 8), zero)
    lay = layout_of(module(b))
    [diagnostic] = lay.diagnostics
    assert diagnostic.code == "layout.bitfield-zero-width"
    assert diagnostic.location == zero.loc
    assert zero not in lay.bitfields[b].members


def test_negative_bitfield_width():
    negative = bit("a", unary("-", 1))
    b = bitfield("B", "u8", negative, bit("b", 8))
    lay = layout_of(module(b))
    [diagnostic] = lay.diagnostics
    assert diagnostic.code == "layout.negative-size"
    assert diagnostic.message == "width of 'a' cannot be negative (-1)"
    assert diagnostic.location == negative.width.loc
    assert lay.bitfields[b].members == {}


@pytest.mark.parametrize(
    "member, message",
    [
        (field("x", bytes_(unary("-", 1))), "bytes length cannot be negative (-1)"),
        (field("x", array("u8", unary("-", 3))), "array length cannot be negative (-3)"),
        (field("x", array(array("u8", unary("-", 2)), 2)), "array length cannot be negative (-2)"),
        (pad(unary("-", 2)), "padding size in 'S' cannot be negative (-2)"),
        (field("x", "Rest", size=unary("-", 1)), "size of field 'x' cannot be negative (-1)"),
    ],
)
def test_negative_sizes_are_reported_once(member, message):
    m = module(rest_struct(), struct("S", member))
    [diagnostic] = layout_of(m).diagnostics
    assert diagnostic.code == "layout.negative-size"
    assert diagnostic.message == message


def test_negative_size_is_reported_at_the_expression():
    length = unary("-", 1)
    m = module(struct("S", field("x", bytes_(length))))
    [diagnostic] = layout_of(m).diagnostics
    assert diagnostic.location == length.loc


def test_negative_size_is_reported_in_a_conditional_field():
    m = module(struct("S", field("n", "u8"), field("x", bytes_(unary("-", 2)), if_=op("n", "!=", 0))))
    assert codes(m) == ["layout.negative-size"]


def test_negative_size_inside_the_element_type_of_a_repeated_field_is_reported():
    m = module(struct("S", field("xs", array(bytes_(unary("-", 1))), repeat=while_(op(remaining(), ">", 0)))))
    assert codes(m) == ["layout.negative-size", "layout.zero-size-element"]


def test_negative_padding_leaves_the_offsets_after_it_unknown():
    s = struct("S", pad(unary("-", 1)), field("a", "u8"))
    lay = layout_of(module(s))
    assert [d.code for d in lay.diagnostics] == ["layout.negative-size"]
    assert table(lay, s) == [("a", None, 1)]


def test_independent_errors_are_all_reported_in_declaration_order():
    m = module(
        struct("A", field("x", bytes_(unary("-", 1)))),
        bitfield("B", "u8", bit("a", 9)),
        struct("C", pad(unary("-", 4))),
    )
    assert codes(m) == ["layout.negative-size", "layout.bitfield-overflow", "layout.negative-size"]


@pytest.mark.parametrize("reverse", [False, True])
def test_sizes_do_not_depend_on_declaration_order(reverse):
    a = struct("A", field("b", "B"), field("x", "u8"))
    b = struct("B", field("c", "C"))
    c = struct("C", field("x", "u16"))
    ds = [a, b, c]
    lay = layout_of(module(*(reversed(ds) if reverse else ds)))
    assert (lay.type_sizes[a], lay.type_sizes[b], lay.type_sizes[c]) == (3, 2, 2)
    assert table(lay, a) == [("b", 0, 2), ("x", 2, 1)]


def _user_of_b():
    return struct("A", field("b1", "B"), field("b2", "B"), field("many", array("B", 2)))


def _user_of_union_b():
    # a union field needs a `switch`, so a union cannot be an array element
    return struct(
        "A", field("k", "u8"), *(field(f"b{i}", "B", switch=switch("k", [(1, "a")])) for i in (1, 2))
    )


@pytest.mark.parametrize(
    "bad, code, user",
    [
        (struct("B", field("x", bytes_(unary("-", 1)))), "layout.negative-size", _user_of_b),
        (bitfield("B", "u8", bit("x", 5), bit("y", 5)), "layout.bitfield-overflow", _user_of_b),
        (union("B", a=bytes_(unary("-", 1))), "layout.negative-size", _user_of_union_b),
    ],
)
def test_error_in_a_type_declared_after_its_user_is_reported_once(bad, code, user):
    assert codes(module(user(), bad)) == [code]


def test_error_in_a_type_reached_through_several_levels_is_reported_once():
    m = module(
        struct("A", field("b", "B")),
        struct("B", field("c", "C")),
        struct("C", field("x", bytes_(unary("-", 1)))),
    )
    assert codes(m) == ["layout.negative-size"]


def test_recursive_struct_has_no_size_and_no_diagnostics():
    a = struct("A", field("next", "A"))
    lay = layout_of(module(a))
    assert lay.diagnostics == []
    assert lay.type_sizes[a] is None
    assert table(lay, a) == [("next", 0, None)]


def test_recursion_through_an_array_count():
    a = struct("A", field("children", array("A", 2)))
    lay = layout_of(module(a))
    assert lay.diagnostics == []
    assert lay.type_sizes[a] is None


def test_mutually_recursive_structs():
    a, b = struct("A", field("b", "B")), struct("B", field("a", "A"))
    lay = layout_of(module(a, b))
    assert lay.diagnostics == []
    assert (lay.type_sizes[a], lay.type_sizes[b]) == (None, None)


def test_optional_recursion_is_a_normal_dynamic_field():
    a = struct("Node", field("flag", "u8"), field("next", "Node", if_=op("flag", "!=", 0)))
    lay = layout_of(module(a))
    assert lay.diagnostics == []
    assert table(lay, a) == [("flag", 0, 1), ("next", None, None)]
    assert lay.type_sizes[a] is None


def test_recursion_through_a_union():
    u = union("U", leaf="u8", node="Node")
    node = struct(
        "Node", field("kind", "u8"), field("child", "U", switch=switch("kind", [(1, "node")], default="leaf"))
    )
    lay = layout_of(module(u, node))
    assert lay.diagnostics == []
    assert (lay.type_sizes[u], lay.type_sizes[node]) == (None, None)


def test_recursion_does_not_affect_unrelated_types():
    a = struct("A", field("a", "A"))
    other = struct("Other", field("x", "u32"))
    user = struct("User", field("a", "A"), field("x", "u8"))
    lay = layout_of(module(a, other, user))
    assert lay.type_sizes[other] == 4
    assert table(lay, user) == [("a", 0, None), ("x", None, 1)]


@pytest.mark.parametrize("reverse", [False, True])
def test_recursion_result_does_not_depend_on_declaration_order(reverse):
    ds = [struct("A", field("b", "B")), struct("B", field("a", "A")), struct("C", field("b", "B"))]
    lay = layout_of(module(*(reversed(ds) if reverse else ds)))
    assert lay.diagnostics == []
    assert all(size is None for size in lay.type_sizes.values())


@pytest.mark.parametrize("until_", [False, True])
@pytest.mark.parametrize(
    "element",
    [
        struct("Elem"),
        struct("Elem", field("rest", bytes_(remaining()))),
        struct("Elem", pad(1, if_=op(1, "==", 1))),
        struct("Elem", field("maybe", "u8", if_=op(1, "==", 1))),
        struct("Elem", repeated("u8", "xs")),
        struct("Elem", field("inner", "Empty")),
    ],
    ids=[
        "empty",
        "remaining",
        "conditional-pad",
        "conditional-field",
        "repeated",
        "nested",
    ],
)
def test_elements_that_can_be_empty_are_rejected(element, until_):
    f = format_("F", repeated("Elem", until_=until_))
    assert codes(module(struct("Empty"), element, f)) == ["layout.zero-size-element"]


@pytest.mark.parametrize("until_", [False, True])
@pytest.mark.parametrize(
    "element",
    [
        struct("Elem", field("x", "u8")),
        struct("Elem", pad(1)),
        struct("Elem", field("n", "u8"), field("data", bytes_("n"))),
        struct("Elem", field("x", "u8"), field("rest", bytes_(remaining()))),
        struct("Elem", field("inner", "Inner")),
        struct("Elem", field("p", "Rest", size=2)),
        struct("Elem", field("maybe", "u8", if_=op(1, "==", 1)), field("always", "u8")),
    ],
    ids=[
        "int",
        "pad",
        "length-prefixed",
        "int+remaining",
        "nested",
        "size-clause",
        "one-conditional",
    ],
)
def test_elements_with_at_least_one_byte_are_accepted(element, until_):
    f = format_("F", repeated("Elem", until_=until_))
    helpers = [struct("Inner", field("x", "u8")), rest_struct()]
    assert codes(module(*helpers, element, f)) == []


@pytest.mark.parametrize("element", ["u8", "E", "B"])
def test_primitive_enum_and_bitfield_elements_are_accepted(element):
    m = module(enum("E", "u8", {"A": 1}), bitfield("B", "u8", bit("x", 8)), format_("F", repeated(element)))
    assert codes(m) == []


def test_recursive_element_with_a_required_field_is_accepted():
    node = struct("Node", field("value", "u8"), repeated("Node", "children"))
    assert codes(module(node, format_("F", repeated("Node", "nodes")))) == []


def test_zero_size_element_is_reported_at_the_field_and_names_it():
    items = repeated("Empty", "items")
    [diagnostic] = layout_of(module(struct("Empty"), format_("F", items))).diagnostics
    assert diagnostic.code == "layout.zero-size-element"
    assert diagnostic.location == items.loc
    assert "'items'" in diagnostic.message


def test_every_bad_repeated_field_is_reported():
    m = module(
        struct("Empty"),
        format_("F", repeated("Empty", "a"), repeated("u8", "fine"), repeated("Empty", "b", until_=True)),
    )
    assert codes(m) == ["layout.zero-size-element"] * 2


def test_zero_size_element_is_found_even_if_the_element_type_is_declared_later():
    assert codes(module(format_("F", repeated("Empty")), struct("Empty"))) == ["layout.zero-size-element"]


@pytest.mark.parametrize(
    "assertion",
    [
        op(call("size_of", self_()), "==", 6),
        op(call("size_of", "Header"), "==", 6),
        op(call("offset_of", "c"), "==", 5),
        op(call("size_of", self_()), "==", op(call("offset_of", "c"), "+", 1)),
        op(op(call("size_of", self_()), ">=", 6), "&&", op(call("size_of", self_()), "<=", 6)),
        op(op(call("offset_of", "c"), "!=", 4), "||", op(1, "==", 2)),
        op(call("size_of", self_()), "==", op("N", "*", 3)),
    ],
)
def test_true_assertions_produce_no_diagnostics(assertion):
    assert codes(module(const("N", "u8", 2), header(assertion))) == []


def test_assertions_can_measure_other_declarations():
    e, b, u = enum("E", "u16", {"A": 1}), bitfield("B", "u8", bit("x", 8)), union("U", a="u8", b="u32")
    other = struct("Other", field("x", "u16"))
    f = format_(
        "F",
        field("o", "Other"),
        field("e", "E"),
        asserts=[
            op(call("size_of", "Other"), "==", 2),
            op(call("size_of", "E"), "==", 2),
            op(call("size_of", "B"), "==", 1),
            op(call("size_of", "U"), "==", 4),
            op(call("size_of", "Later"), "==", 8),
            op(call("offset_of", "e"), "==", 2),
        ],
    )
    later = format_("Later", field("x", "u64"))
    assert codes(module(e, b, u, other, f, later)) == []


def test_offset_of_a_dynamic_field_is_known_when_everything_before_it_is_static():
    s = struct(
        "S",
        field("n", "u8"),
        field("data", bytes_("n")),
        field("tail", "u8"),
        asserts=[op(call("offset_of", "data"), "==", 1)],
    )
    assert codes(module(s)) == []


def test_assertions_in_formats_and_structs_are_all_evaluated():
    m = module(
        struct("S", field("x", "u8"), asserts=[op(call("size_of", self_()), "==", 9)]),
        format_("F", field("x", "u8"), asserts=[op(call("size_of", self_()), "==", 8)]),
    )
    assert codes(m) == ["layout.assert-failed", "layout.assert-failed"]


@pytest.mark.parametrize(
    "assertion",
    [
        op(call("size_of", self_()), "==", 7),
        op(call("offset_of", "c"), "==", 4),
        op(call("offset_of", "a"), "!=", 0),
        op(call("size_of", self_()), "<", 6),
        op(op(call("size_of", self_()), "==", 6), "&&", op(1, "==", 2)),
    ],
)
def test_false_assertions_are_reported_at_the_assertion(assertion):
    [diagnostic] = layout_of(module(header(assertion))).diagnostics
    assert diagnostic.code == "layout.assert-failed"
    assert diagnostic.message == "assertion failed in 'Header'"
    assert diagnostic.location == assertion.loc


def test_every_false_assertion_is_reported_and_true_ones_are_not():
    m = module(
        header(
            op(call("size_of", self_()), "==", 1),
            op(call("size_of", self_()), "==", 6),
            op(call("offset_of", "c"), "==", 1),
        )
    )
    assert codes(m) == ["layout.assert-failed"] * 2


@pytest.mark.parametrize(
    "call_, text",
    [
        (call("size_of", self_()), "size_of(Self)"),
        (call("size_of", "D"), "size_of(D)"),
        (call("offset_of", "tail"), "offset_of(tail)"),
    ],
)
def test_assertion_that_cannot_be_determined_is_an_error(call_, text):
    [diagnostic] = layout_of(module(dynamic_struct(op(call_, "==", 3)))).diagnostics
    assert diagnostic.code == "layout.assert-undetermined"
    assert diagnostic.message == f"{text} cannot be determined statically in 'D'"
    assert diagnostic.location == call_.loc


def test_offset_of_a_conditional_field_cannot_be_determined():
    s = struct(
        "S",
        field("n", "u8"),
        field("opt", "u8", if_=op("n", "!=", 0)),
        asserts=[op(call("offset_of", "opt"), "==", 1)],
    )
    assert codes(module(s)) == ["layout.assert-undetermined"]


def test_size_of_a_recursive_type_cannot_be_determined():
    a = struct("A", field("next", "A"), asserts=[op(call("size_of", self_()), "==", 1)])
    assert codes(module(a)) == ["layout.assert-undetermined"]


def test_undetermined_and_false_assertions_are_reported_separately():
    s = dynamic_struct(
        op(call("size_of", self_()), "==", 3),
        op(call("offset_of", "n"), "==", 5),
        op(call("offset_of", "data"), "==", 1),
    )
    assert codes(module(s)) == ["layout.assert-undetermined", "layout.assert-failed"]


def test_both_sides_of_a_logical_operator_must_be_determined():
    s = dynamic_struct(op(op(call("offset_of", "n"), "==", 9), "&&", op(call("offset_of", "tail"), "==", 0)))
    assert codes(module(s)) == ["layout.assert-undetermined"]


def test_layout_builtin_with_an_evaluate_function(layout_builtins):
    m = module(
        struct("A", field("x", "u16")),
        struct("B", field("x", "u32"), asserts=[op(call("bigger_of", "A", self_()), "==", 4)]),
    )
    assert codes(m) == []


def test_layout_builtin_without_a_known_way_to_evaluate_fails_loudly(layout_builtins):
    m = module(struct("A", field("x", "u16"), asserts=[op(call("mystery_of", "A", "A"), "==", 2)]))
    with pytest.raises(NotImplementedError, match="mystery_of"):
        layout_of(m)


def test_field_layout_lookup():
    a, b, c = field("a", "u8"), field("b", "u16"), field("c", "u32")
    s, f = struct("S", a, pad(1), b), format_("F", c)
    lay = layout_of(module(s, f))
    found = field_layout_of(lay, b)
    assert (found.field, found.offset, found.size, found.is_static) == (b, 2, 2, True)
    assert field_layout_of(lay, c).offset == 0
    assert lay.field_layout(field("stranger", "u8")) is None
    assert list(lay.composites[s].fields) == [a, b]


def test_module_layout_diagnostics_are_a_snapshot():
    m = module(struct("S", field("x", bytes_(unary("-", 1)))))
    lay = layout_of(m)
    assert len(lay.diagnostics) == 1
    assert len(layout_of(m).diagnostics) == 1


@pytest.mark.parametrize("example", [examples.png, examples.data_packet, examples.messages])
def test_examples_have_no_layout_diagnostics(example):
    assert layout_of(example()).diagnostics == []


def test_png_layout():
    m = examples.png()
    color_type, image_header, raw_chunk, chunk_data, chunk, png_file = decls(m)
    lay = layout_of(m)
    assert lay.type_sizes[color_type] == 1
    assert lay.type_sizes[image_header] == 13
    assert table(lay, image_header) == [
        ("width", 0, 4),
        ("height", 4, 4),
        ("bit_depth", 8, 1),
        ("color_type", 9, 1),
        ("compression", 10, 1),
        ("filter", 11, 1),
        ("interlace", 12, 1),
    ]
    assert [lay.type_sizes[d] for d in (raw_chunk, chunk_data, chunk, png_file)] == [None] * 4
    assert table(lay, chunk) == [
        ("length", 0, 4),
        ("chunk_type", 4, 4),
        ("data", 8, None),
        ("crc", None, 4),
    ]
    assert table(lay, png_file) == [("signature", 0, 8), ("chunks", 8, None)]


def test_data_packet_layout():
    m = examples.data_packet()
    *_, common_header, data_packet = decls(m)
    lay = layout_of(m)
    assert lay.type_sizes[common_header] == 3
    assert table(lay, data_packet) == [
        ("magic", 0, 2),
        ("header", 2, 3),
        ("flags", 5, 1),
        ("payload_length", 6, 2),
        ("sequence_number", None, None),
        ("payload", None, None),
        ("checksum", None, 4),
    ]
    assert lay.type_sizes[data_packet] is None


def test_messages_layout():
    m = examples.messages()
    _, _, _, _, payload, message, _, option, option_list, c_string = decls(m)
    lay = layout_of(m)
    assert lay.type_sizes[payload] is None
    assert table(lay, message) == [
        ("kind", 0, 1),
        ("length", 1, 2),
        ("payload", 3, None),
        ("crc", None, 4),
    ]
    assert table(lay, option) == [("kind", 0, 1), ("length", 1, 1), ("data", 2, None)]
    assert table(lay, option_list) == [("options", 0, None)]
    assert table(lay, c_string) == [("name", 0, None)]
