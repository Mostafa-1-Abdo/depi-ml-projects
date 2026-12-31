"""Deterministic open directed-route baselines; depot stays first, no return leg."""
from __future__ import annotations

from pathlib import Path
from typing import Iterable

import numpy as np

from .local_search import improve_2opt_oropt_open_asym, tour_cost_raw

METHODS = ("input_order", "nearest_neighbor", "nn_local_search", "exact", "ortools", "ppo")
DEFAULT_METHODS = METHODS[:3]
EXACT_MAX_NODES = 12


def validate_sequence(sequence: Iterable[int], n: int) -> list[int]:
    seq = list(sequence)
    if len(seq) != n or any(isinstance(x, (bool, np.bool_)) or not isinstance(x, (int, np.integer)) for x in seq):
        raise ValueError("Sequence must contain one integer index per node.")
    seq = [int(x) for x in seq]
    if not seq or seq[0] != 0 or set(seq) != set(range(n)):
        raise ValueError("Sequence must start at the depot and visit every node exactly once.")
    return seq


def nearest_neighbor(matrix: np.ndarray) -> list[int]:
    n = len(matrix)
    visited = np.zeros(n, dtype=bool)
    visited[0] = True
    sequence = [0]
    current = 0
    for _ in range(n - 1):
        nxt = int(np.argmin(np.where(visited, np.inf, matrix[current])))
        visited[nxt] = True
        sequence.append(nxt)
        current = nxt
    return sequence


def exact_open_route(matrix: np.ndarray) -> list[int]:
    """Held–Karp dynamic programming, open directed path, tiny fixtures only."""
    n = len(matrix)
    if n > EXACT_MAX_NODES:
        raise ValueError(f"Exact solver limited to {EXACT_MAX_NODES} nodes including depot.")
    # Each state stores (cost, path) to break ties lexicographically.
    states = {(1 << (j - 1), j): (float(matrix[0, j]), (0, j)) for j in range(1, n)}
    full = (1 << (n - 1)) - 1
    for mask in range(1, full + 1):
        for last in range(1, n):
            item = states.get((mask, last))
            if item is None:
                continue
            for nxt in range(1, n):
                bit = 1 << (nxt - 1)
                if mask & bit:
                    continue
                key = (mask | bit, nxt)
                candidate = (item[0] + float(matrix[last, nxt]), item[1] + (nxt,))
                if key not in states or candidate < states[key]:
                    states[key] = candidate
    return list(min(states[(full, j)] for j in range(1, n))[1])


def ortools_open_route(matrix: np.ndarray, *, time_limit_seconds: int = 2) -> list[int]:
    """Optional OR-Tools comparison; dummy endpoint makes an open route.

    Costs are rounded to milliseconds only inside the solver. The benchmark
    reports costs recomputed on the original matrix, not on rounded costs.
    """
    if not isinstance(time_limit_seconds, int) or isinstance(time_limit_seconds, bool) or not 1 <= time_limit_seconds <= 300:
        raise ValueError("OR-Tools time limit must be an integer between 1 and 300 seconds.")
    try:
        from ortools.constraint_solver import pywrapcp, routing_enums_pb2
    except ImportError as exc:
        raise RuntimeError("OR-Tools is optional; install requirements.txt.") from exc
    n = len(matrix)
    if float(matrix.max()) * n * 1000 >= 2**62:
        raise ValueError("Matrix costs are too large for OR-Tools integer scaling.")
    costs = np.rint(matrix * 1000).astype(np.int64)
    manager = pywrapcp.RoutingIndexManager(n + 1, 1, [0], [n])
    routing = pywrapcp.RoutingModel(manager)
    def arc(from_index, to_index):
        i, j = manager.IndexToNode(from_index), manager.IndexToNode(to_index)
        return 0 if j == n or i == n else int(costs[i, j])
    callback = routing.RegisterTransitCallback(arc)
    routing.SetArcCostEvaluatorOfAllVehicles(callback)
    params = pywrapcp.DefaultRoutingSearchParameters()
    params.first_solution_strategy = routing_enums_pb2.FirstSolutionStrategy.PATH_CHEAPEST_ARC
    params.local_search_metaheuristic = routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
    params.time_limit.seconds = time_limit_seconds
    solution = routing.SolveWithParameters(params)
    if solution is None:
        raise RuntimeError("OR-Tools returned no open-route solution.")
    sequence = []
    index = routing.Start(0)
    while not routing.IsEnd(index):
        sequence.append(manager.IndexToNode(index))
        index = solution.Value(routing.NextVar(index))
    return validate_sequence(sequence, n)


def solve_method(method, manifest, matrix, *, artifacts_dir: str | Path | None = None,
                 seed: int = 42, ortools_seconds: int = 2):
    """Return a validated sequence and optional algorithm metadata."""
    values = matrix.values
    metadata = {}
    if method == "input_order":
        sequence = list(range(len(values)))
    elif method == "nearest_neighbor":
        sequence = nearest_neighbor(values)
    elif method == "nn_local_search":
        sequence, _ = improve_2opt_oropt_open_asym(nearest_neighbor(values), values)
    elif method == "exact":
        sequence = exact_open_route(values)
    elif method == "ortools":
        sequence = ortools_open_route(values, time_limit_seconds=ortools_seconds)
        metadata["time_limit_seconds"] = ortools_seconds
    elif method == "ppo":
        if artifacts_dir is None:
            raise ValueError("PPO requires an explicit trusted Tier 3 artifacts directory.")
        # Lazy import: classical algorithms do not load Torch or supervised artifacts.
        from src.routing.ppo import predict_route_order
        result = predict_route_order(manifest.policy_input(matrix), artifacts_dir=artifacts_dir, seed=seed)
        sequence = result["sequence"]
        metadata = {key: result[key] for key in ("strategy", "candidates_evaluated", "candidates_polished", "device") if key in result}
    else:
        raise ValueError(f"Unknown method: {method!r}.")
    return validate_sequence(sequence, len(values)), metadata
