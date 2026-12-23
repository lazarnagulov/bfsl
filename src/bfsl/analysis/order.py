import heapq
from collections import defaultdict
from collections.abc import Callable, Iterable


class CyclicDependencyError(ValueError):
    def __init__(self, cycle: list[str], message: str | None = None) -> None:
        self.cycle = cycle
        super().__init__(message or f"Cycle in by-value type dependencies: {cycle}")


# Topological Sort using Kahn's Algorithm (BFS-based).
# Chosen for its iterative approach and straightforward cycle detection.
# Time Complexity: O(V + E)
# Space Complexity: O(V)
def sort_by_value_dependencies[T](
    items: list[T],
    *,
    key_fn: Callable[[T], str],
    value_deps_fn: Callable[[T], Iterable[str]],
) -> list[T]:
    by_key = {key_fn(item): item for item in items}
    order = {key_fn(item): idx for idx, item in enumerate(items)}

    dependents: dict[str, set[str]] = defaultdict(set)
    in_degree: dict[str, int] = {k: 0 for k in by_key}

    for item in items:
        k = key_fn(item)
        for dep in value_deps_fn(item):
            if dep in by_key and dep != k and k not in dependents[dep]:
                dependents[dep].add(k)
                in_degree[k] += 1

    heap: list[tuple[int, str]] = [(order[k], k) for k, deg in in_degree.items() if deg == 0]
    heapq.heapify(heap)

    result: list[T] = []
    seen: set[str] = set()

    while heap:
        _, curr = heapq.heappop(heap)
        result.append(by_key[curr])
        seen.add(curr)
        for nxt in dependents[curr]:
            in_degree[nxt] -= 1
            if in_degree[nxt] == 0:
                heapq.heappush(heap, (order[nxt], nxt))

    if len(result) != len(items):
        remaining = [k for k in by_key if k not in seen]
        raise CyclicDependencyError(remaining)

    return result
