"""Open asymmetric local search from the published V1 implementation."""
from __future__ import annotations

import numpy as np


def tour_cost_raw(tour: list[int] | np.ndarray, M: np.ndarray) -> float:
    arr = np.asarray(tour, dtype=np.int64)
    if len(arr) <= 1:
        return 0.0
    return float(M[arr[:-1], arr[1:]].sum())


def improve_2opt_oropt_open_asym(
    tour: list[int] | np.ndarray,
    M: np.ndarray,
    *,
    max_passes: int = 8,
    use_oropt: bool = True,
    tol: float = 1e-4,
) -> tuple[list[int], float]:
    best = np.asarray(tour, dtype=np.int32).copy()
    n = len(best)
    if n <= 3:
        return best.tolist(), tour_cost_raw(best, M)

    M64 = M.astype(np.float64, copy=False)
    for _ in range(max_passes):
        improved = False

        # Phase A: Exact Asymmetric 2-opt
        while True:
            fwd = M64[best[:-1], best[1:]]
            bwd = M64[best[1:], best[:-1]]
            pf = np.r_[0.0, np.cumsum(fwd)]
            pb = np.r_[0.0, np.cumsum(bwd)]
            best_delta = -tol
            best_move = None
            for i in range(1, n - 1):
                a, bi = best[i - 1], best[i]
                js = np.arange(i + 1, n)
                bjs = best[js]
                old_seg = M64[a, bi] + (pf[js] - pf[i])
                new_seg = M64[a, bjs] + (pb[js] - pb[i])
                has_next = js + 1 < n
                if np.any(has_next):
                    nxt_idx = best[js[has_next] + 1]
                    old_seg[has_next] += M64[bjs[has_next], nxt_idx]
                    new_seg[has_next] += M64[bi, nxt_idx]
                deltas = new_seg - old_seg
                k = int(np.argmin(deltas))
                if deltas[k] < best_delta:
                    best_delta = float(deltas[k])
                    best_move = (i, int(js[k]))
            if best_move is None:
                break
            i, j = best_move
            best[i : j + 1] = best[i : j + 1][::-1]
            improved = True

        # Phase B: Exact Asymmetric Or-opt (L = 1, 2, 3)
        if use_oropt:
            for L in (1, 2, 3):
                if n <= L + 2:
                    continue
                while True:
                    best_delta = -tol
                    best_move = None
                    edge_c = M64[best[:-1], best[1:]]
                    for i in range(1, n - L + 1):
                        prev_i = best[i - 1]
                        first_b = best[i]
                        last_b = best[i + L - 1]
                        if i + L < n:
                            next_i = best[i + L]
                            rem_delta = M64[prev_i, next_i] - M64[prev_i, first_b] - M64[last_b, next_i]
                        else:
                            rem_delta = -M64[prev_i, first_b]

                        p_left = np.arange(0, i - 1) if i >= 2 else np.empty(0, dtype=np.int32)
                        p_right = np.arange(i + L, n) if i + L < n else np.empty(0, dtype=np.int32)
                        ps = np.concatenate([p_left, p_right])
                        if ps.size == 0:
                            continue

                        u = best[ps]
                        ins_delta = M64[u, first_b].copy()
                        not_end = ps < (n - 1)
                        if np.any(not_end):
                            v = best[ps[not_end] + 1]
                            ins_delta[not_end] += M64[last_b, v] - edge_c[ps[not_end]]

                        deltas = rem_delta + ins_delta
                        k = int(np.argmin(deltas))
                        if deltas[k] < best_delta:
                            best_delta = float(deltas[k])
                            best_move = (i, int(ps[k]))
                    if best_move is None:
                        break
                    i, p = best_move
                    block = best[i : i + L].copy()
                    rem = np.delete(best, np.arange(i, i + L))
                    ins_idx = (p + 1) if p < i else (p - L + 1)
                    best = np.insert(rem, ins_idx, block)
                    improved = True

        if not improved:
            break

    return best.tolist(), tour_cost_raw(best, M)
