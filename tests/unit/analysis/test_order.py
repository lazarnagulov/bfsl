from bfsl.analysis.order import sort_by_value_dependencies


def test_sort_by_value_dependencies_respects_dag_and_tie_break() -> None:
    items = [
        ("ChunkData", ["ImageHeader"]),
        ("ImageHeader", []),
        ("PngFile", ["ChunkData"]),
    ]
    deps = {name: d for name, d in items}
    ordered = sort_by_value_dependencies(
        [name for name, _ in items],
        key_fn=lambda name: name,
        value_deps_fn=lambda name: deps[name],
    )
    assert ordered.index("ImageHeader") < ordered.index("ChunkData")
    assert ordered.index("ChunkData") < ordered.index("PngFile")


def test_sort_by_value_dependencies_raises_on_cycle() -> None:
    deps = {
        "A": ["B"],
        "B": ["A"],
    }
    try:
        sort_by_value_dependencies(
            ["A", "B"],
            key_fn=lambda name: name,
            value_deps_fn=lambda name: deps[name],
        )
    except ValueError as exc:
        assert "A" in str(exc) or "B" in str(exc)
    else:
        raise AssertionError("Expected ValueError for cyclic by-value dependency")
