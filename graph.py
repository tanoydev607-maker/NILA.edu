"""Pure-Python prerequisite DAG validation, cycle detection, closure, and topological ordering."""

from __future__ import annotations

import heapq
from typing import Iterable


class CycleError(Exception):
    def __init__(self, cycle_path: list[int]) -> None:
        self.cycle_path = cycle_path
        super().__init__(f"Prerequisite cycle detected: {' -> '.join(map(str, cycle_path))}")


def validate_dag(topic_ids: Iterable[int], edges: Iterable[tuple[int, int]]) -> None:
    """Validate that (topic_id, requires_topic_id) edges form a DAG.

    An edge (topic_id, req_id) means req_id -> topic_id (prerequisite before dependent).
    Raises CycleError with the exact cycle path if a cycle exists.
    """
    nodes = sorted(set(topic_ids))
    adj: dict[int, list[int]] = {n: [] for n in nodes}
    for topic_id, req_id in edges:
        if topic_id == req_id:
            raise CycleError([topic_id, req_id])
        adj.setdefault(req_id, []).append(topic_id)
        adj.setdefault(topic_id, [])

    state: dict[int, int] = {n: 0 for n in adj}  # 0=unvisited, 1=visiting, 2=done
    stack: list[int] = []
    pos_in_stack: dict[int, int] = {}

    def dfs(u: int) -> None:
        state[u] = 1
        pos_in_stack[u] = len(stack)
        stack.append(u)
        for v in sorted(adj.get(u, [])):
            if state[v] == 1:
                idx = pos_in_stack[v]
                raise CycleError(stack[idx:] + [v])
            if state[v] == 0:
                dfs(v)
        stack.pop()
        pos_in_stack.pop(u, None)
        state[u] = 2

    for n in sorted(adj.keys()):
        if state[n] == 0:
            dfs(n)


def prerequisite_closure(target_ids: Iterable[int], edges: Iterable[tuple[int, int]]) -> set[int]:
    """Return all topic IDs required (transitively) by target_ids, including target_ids."""
    reqs_by_topic: dict[int, list[int]] = {}
    for topic_id, req_id in edges:
        reqs_by_topic.setdefault(topic_id, []).append(req_id)

    visited: set[int] = set()
    stack = list(target_ids)
    while stack:
        cur = stack.pop()
        if cur in visited:
            continue
        visited.add(cur)
        for req in reqs_by_topic.get(cur, []):
            if req not in visited:
                stack.append(req)
    return visited


def topological_order(
    topic_ids: Iterable[int],
    edges: Iterable[tuple[int, int]],
    order_hint: dict[int, int] | None = None,
) -> list[int]:
    """Return a deterministic topological sort of topic_ids (prerequisites first)."""
    nodes = sorted(set(topic_ids))
    validate_dag(nodes, edges)

    adj: dict[int, list[int]] = {n: [] for n in nodes}
    indeg: dict[int, int] = {n: 0 for n in nodes}
    for topic_id, req_id in edges:
        if topic_id in adj and req_id in adj:
            adj[req_id].append(topic_id)
            indeg[topic_id] += 1

    hints = order_hint or {}
    heap: list[tuple[int, int]] = [(hints.get(n, n), n) for n in nodes if indeg[n] == 0]
    heapq.heapify(heap)

    result: list[int] = []
    while heap:
        _, u = heapq.heappop(heap)
        result.append(u)
        for v in adj[u]:
            indeg[v] -= 1
            if indeg[v] == 0:
                heapq.heappush(heap, (hints.get(v, v), v))
    return result
