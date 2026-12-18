from __future__ import annotations

import json
import math
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

from .feature_engineering import build_node_features, build_zone_hierarchy

RL_DEVICE = torch.device("cuda" if torch.cuda.is_available() else "cpu")


def _default_tier3_dir() -> Path:
    from src.pipeline.paths import build_paths
    return build_paths(create_missing_dirs=False).artifacts_tier3_dir


@lru_cache(maxsize=4)
def _load_tier3_config_cached(artifacts_dir_str: str) -> dict[str, Any]:
    cfg_path = Path(artifacts_dir_str) / "tier3_config.json"
    if not cfg_path.is_file():
        raise FileNotFoundError(f"Tier 3 config not found: {cfg_path}")
    return json.loads(cfg_path.read_text(encoding="utf-8"))


def load_tier3_config(artifacts_dir: str | Path | None = None) -> dict[str, Any]:
    target = Path(artifacts_dir) if artifacts_dir is not None else _default_tier3_dir()
    return _load_tier3_config_cached(str(target.resolve()))


def tour_cost_raw(tour: list[int] | np.ndarray, M: np.ndarray) -> float:
    arr = np.asarray(tour, dtype=np.int64)
    if len(arr) <= 1:
        return 0.0
    return float(M[arr[:-1], arr[1:]].sum())


class PointerActorCritic(nn.Module):
    """Transformer Encoder + Multi-Head Glimpse Pointer Actor + Value Critic."""

    def __init__(
        self,
        fdim: int = 12,
        pdim: int = 12,
        d: int = 128,
        nlayers: int = 3,
        heads: int = 8,
        dropout: float = 0.05,
    ):
        super().__init__()
        self.d = d
        self.fdim = fdim
        self.pdim = pdim
        self.heads = heads
        self.dh = d // heads

        self.inp = nn.Sequential(nn.Linear(fdim, d), nn.LayerNorm(d), nn.GELU())
        enc_layer = nn.TransformerEncoderLayer(
            d_model=d,
            nhead=heads,
            dim_feedforward=2 * d,
            dropout=dropout,
            activation="gelu",
            batch_first=True,
            norm_first=True,
        )
        self.enc = nn.TransformerEncoder(enc_layer, num_layers=nlayers, enable_nested_tensor=False)

        self.ctx_p = nn.Linear(3 * d + 2, d)
        self.gq = nn.Linear(d, d, bias=False)
        self.gk = nn.Linear(d, d, bias=False)
        self.gv = nn.Linear(d, d, bias=False)
        self.go = nn.Linear(d, d, bias=False)
        self.pq = nn.Linear(d, d, bias=False)
        self.pk = nn.Linear(d, d, bias=False)

        self.pr = nn.Sequential(nn.Linear(pdim, 32), nn.GELU(), nn.Linear(32, 1))
        nn.init.zeros_(self.pr[-1].weight)
        nn.init.zeros_(self.pr[-1].bias)

        self.wl = nn.Parameter(
            torch.tensor(
                [-4.0, -0.5, -1.5, -0.8, -0.2, 0.2, 0.5, 0.25, 0.1, -0.1, 0.5, -0.2],
                dtype=torch.float32,
            )
        )
        self.gate = nn.Parameter(torch.tensor(0.5, dtype=torch.float32))
        self.val = nn.Sequential(nn.Linear(3 * d + 2, d), nn.GELU(), nn.Linear(d, 1))

    def encode(self, b: dict[str, torch.Tensor]):
        h = self.enc(self.inp(b["X"]), src_key_padding_mask=~b["valid"])
        m = b["valid"].unsqueeze(-1).float()
        g = (h * m).sum(1) / m.sum(1).clamp(min=1.0)
        return h, g, self.gk(h), self.gv(h), self.pk(h)

    def _context(self, h, g, cur, unv, rem, total_n):
        B, T = cur.shape
        hc = h.gather(1, cur.unsqueeze(-1).expand(B, T, self.d))
        unv_f = unv.float()
        ug = torch.einsum("btn,bnd->btd", unv_f, h) / unv_f.sum(-1, keepdim=True).clamp(min=1.0)
        rem_frac = rem.float() / (total_n - 1).clamp(min=1).float().unsqueeze(1)
        step_frac = 1.0 - rem_frac.clamp(0.0, 1.0)
        ctx = torch.cat(
            [hc, g.unsqueeze(1).expand(B, T, self.d), ug, rem_frac.unsqueeze(-1), step_frac.unsqueeze(-1)],
            dim=-1,
        )
        return self.ctx_p(ctx), ctx

    def pointer(self, h, g, gk, gv, pk, b, cur, unv, rem):
        B, T = cur.shape
        n = h.size(1)

        safe_unv = unv.clone()
        no_valid = ~safe_unv.any(-1)
        if no_valid.any():
            safe_unv[..., 0] = safe_unv[..., 0] | no_valid

        q0, ctx = self._context(h, g, cur, safe_unv, rem, b["nv"])
        q = self.gq(q0).view(B, T, self.heads, self.dh).transpose(1, 2)
        k = gk.view(B, n, self.heads, self.dh).transpose(1, 2)
        v = gv.view(B, n, self.heads, self.dh).transpose(1, 2)
        sc = torch.einsum("bhtd,bhnd->bhtn", q, k) / math.sqrt(self.dh)
        sc = sc.masked_fill(~safe_unv.unsqueeze(1), -1e9)
        aw = sc.softmax(-1)
        gl = self.go(torch.einsum("bhtn,bhnd->bhtd", aw, v).transpose(1, 2).contiguous().view(B, T, self.d))
        pl = torch.einsum("btd,bnd->btn", self.pq(gl), pk) / math.sqrt(self.d)

        idx = cur.unsqueeze(-1).expand(B, T, n)
        Tm = b["Tm"]
        Trow = Tm.gather(1, idx)
        Tcol = Tm.transpose(1, 2).gather(1, idx)
        Zrow = b["Z"].gather(1, cur[:, :, None, None].expand(B, T, n, 3))

        Tm_masked = Trow.masked_fill(~safe_unv, 1e9)
        min_t = Tm_masked.min(-1, keepdim=True).values
        regret = (Trow - min_t).clamp(min=0.0, max=20.0)
        is_nearest = (Trow <= (min_t + 1e-6)).float() * safe_unv.float()

        nbr = b["nbr"]
        K = nbr.size(-1)
        nbr_valid = b["nbr_valid"]
        nb_unv = safe_unv[:, :, None, :].expand(B, T, n, n).gather(
            3, nbr[:, None, :, :].expand(B, T, n, K)
        ) & nbr_valid[:, None, :, :]

        nbr_T = b["nbrT"][:, None, :, :].expand(B, T, n, K)
        nb_masked = nbr_T.masked_fill(~nb_unv, 1e9)
        if K >= 2:
            top2 = torch.topk(nb_masked, k=2, dim=-1, largest=False).values
            exit1, exit2 = top2[..., 0], top2[..., 1]
        else:
            exit1 = nb_masked.min(-1).values
            exit2 = exit1

        has_exit1 = nb_unv.any(-1)
        has_exit2 = nb_unv.sum(-1) >= 2
        mean_t = Trow.masked_fill(~safe_unv, 0.0).sum(-1, keepdim=True) / safe_unv.float().sum(-1, keepdim=True).clamp(min=1.0)
        exit_cost = torch.where(has_exit1, exit1, mean_t.expand_as(exit1)).clamp(0.0, 20.0)
        exit_2nd = torch.where(has_exit2, exit2, exit_cost).clamp(0.0, 20.0)

        unv_nbr_share = nb_unv.float().sum(-1) / nbr_valid.float().sum(-1).unsqueeze(1).clamp(min=1.0)
        depot_ret = Tm[:, :, 0].unsqueeze(1).expand(B, T, n).clamp(0.0, 20.0)
        edge_ratio = (Trow / (exit_cost + 0.1)).clamp(0.0, 20.0)

        pf = torch.stack(
            [
                Trow.clamp(0.0, 20.0), Tcol.clamp(0.0, 20.0), regret, exit_cost, exit_2nd,
                unv_nbr_share, Zrow[..., 0], Zrow[..., 1], Zrow[..., 2], depot_ret,
                is_nearest, edge_ratio,
            ],
            dim=-1,
        )

        local = (pf * self.wl).sum(-1) + self.pr(pf).squeeze(-1)
        lg = self.gate * (10.0 * torch.tanh(pl / 10.0)) + local
        return lg.masked_fill(~safe_unv, -1e9), self.val(ctx).squeeze(-1)


def make_batch(
    batch_routes: list[dict[str, Any]],
    device: torch.device,
    *,
    tau: float,
    top_k_neighbors: int,
) -> dict[str, torch.Tensor]:
    B = len(batch_routes)
    n = max(int(r["n"]) for r in batch_routes)
    X = np.zeros((B, n, 12), dtype=np.float32)
    Tm = np.zeros((B, n, n), dtype=np.float32)
    Z = np.zeros((B, n, n, 3), dtype=np.float32)
    valid = np.zeros((B, n), dtype=bool)
    nv = np.zeros(B, dtype=np.int64)

    for b, r in enumerate(batch_routes):
        m = int(r["n"])
        nv[b] = m
        valid[b, :m] = True
        X[b, :m] = build_node_features(r)
        Tm[b, :m, :m] = np.asarray(r["M"], dtype=np.float32) / float(tau)
        Z[b, :m, :m] = build_zone_hierarchy(r)

    Xt = torch.as_tensor(X, device=device)
    Tt = torch.as_tensor(Tm, device=device)
    Zt = torch.as_tensor(Z, device=device)
    vt = torch.as_tensor(valid, device=device)
    nvt = torch.as_tensor(nv, device=device)

    K = min(top_k_neighbors, max(n - 1, 1))
    diag = torch.arange(n, device=device)
    big = Tt.clone()
    big[:, diag, diag] = 1e9
    big = big.masked_fill(~vt[:, None, :], 1e9)
    big[:, :, 0] = 1e9
    nbrT, nbr = torch.topk(big, K, dim=2, largest=False)
    nbr_valid = nbrT < 1e8
    nbrT = nbrT.clamp(max=20.0)

    return {"X": Xt, "Tm": Tt, "Z": Zt, "valid": vt, "nv": nvt, "nbr": nbr, "nbrT": nbrT, "nbr_valid": nbr_valid}


def rollout(
    net: PointerActorCritic,
    b: dict[str, torch.Tensor],
    mode: str = "sample",
    generator: torch.Generator | None = None,
) -> dict[str, torch.Tensor]:
    B, n = b["valid"].shape
    nv = b["nv"]
    dev = b["X"].device
    T = max(n - 1, 1)
    ar = torch.arange(B, device=dev)
    h, g, gk, gv, pk = net.encode(b)
    cur = torch.zeros(B, dtype=torch.long, device=dev)
    visited = ~b["valid"].clone()
    visited[:, 0] = True

    A = torch.zeros(B, T, dtype=torch.long, device=dev)
    R = torch.zeros(B, T, device=dev)
    M_mask = torch.arange(T, device=dev)[None] < (nv - 1)[:, None]

    for t in range(T):
        rem = (nv - 1 - t).clamp(min=0)[:, None]
        lg, _ = net.pointer(h, g, gk, gv, pk, b, cur[:, None], (~visited)[:, None], rem)
        lg = lg[:, 0]
        if mode == "greedy":
            a = lg.argmax(-1)
        elif generator is not None:
            probs = F.softmax(lg, dim=-1)
            a = torch.multinomial(probs, num_samples=1, generator=generator).squeeze(-1)
        else:
            a = torch.distributions.Categorical(logits=lg).sample()

        act = M_mask[:, t]
        a = torch.where(act, a, torch.zeros_like(a))
        R[:, t] = -b["Tm"][ar, cur, a] * act.float()
        A[:, t] = a
        visited[ar, a] = visited[ar, a] | act
        cur = torch.where(act, a, cur)
    return {"A": A, "R": R, "M": M_mask}


def evaluate_policy_top_m(
    net: PointerActorCritic,
    rts: list[dict[str, Any]],
    *,
    tau: float,
    top_k_neighbors: int,
    k: int = 1,
    top_m: int = 1,
    chunk: int = 16,
    seed: int | None = 42,
) -> tuple[list[list[int]], np.ndarray, list[list[list[int]]]]:
    net.eval()
    device = next(net.parameters()).device
    gen = torch.Generator(device=device).manual_seed(int(seed)) if seed is not None else None

    order = np.argsort([int(r["n"]) for r in rts])
    best_tours: list[list[int]] = [[] for _ in range(len(rts))]
    best_costs = np.zeros(len(rts), dtype=np.float64)
    top_lists: list[list[list[int]]] = [[] for _ in range(len(rts))]

    for a in range(0, len(rts), chunk):
        ix = order[a : a + chunk]
        batch_rts = [rts[i] for i in ix]
        b = make_batch(batch_rts, device, tau=tau, top_k_neighbors=top_k_neighbors)
        pools: list[dict[tuple[int, ...], float]] = [{} for _ in range(len(ix))]
        nv_np = b["nv"].cpu().numpy()

        for s_idx in range(k):
            buf = rollout(net, b, mode="greedy" if s_idx == 0 else "sample", generator=gen)
            costs_s = (-buf["R"].sum(1) * float(tau)).cpu().numpy()
            A_np = buf["A"].cpu().numpy()
            for j in range(len(ix)):
                t_tup = (0,) + tuple(A_np[j, : nv_np[j] - 1].tolist())
                c_val = float(costs_s[j])
                if t_tup not in pools[j] or c_val < pools[j][t_tup]:
                    pools[j][t_tup] = c_val

        for j, i in enumerate(ix):
            ranked = sorted(pools[j].items(), key=lambda kv: kv[1])
            best_tours[i] = list(ranked[0][0])
            best_costs[i] = ranked[0][1]
            top_lists[i] = [list(t) for t, _ in ranked[:top_m]]

    return best_tours, best_costs, top_lists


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


@lru_cache(maxsize=4)
def _load_policy_cached(artifacts_dir_str: str) -> tuple[PointerActorCritic, dict[str, Any]]:
    cfg = _load_tier3_config_cached(artifacts_dir_str)
    ckpt_path = Path(artifacts_dir_str) / cfg["ppo_policy_file"]
    if not ckpt_path.is_file():
        raise FileNotFoundError(f"PPO checkpoint not found: {ckpt_path}")

    model = PointerActorCritic(
        fdim=int(cfg["fdim"]),
        pdim=int(cfg["pdim"]),
        d=int(cfg["d_model"]),
        nlayers=int(cfg["n_layers"]),
        heads=int(cfg["heads"]),
        dropout=float(cfg["dropout"]),
    ).to(RL_DEVICE)

    try:
        checkpoint = torch.load(ckpt_path, map_location=RL_DEVICE, weights_only=False)
    except TypeError:
        checkpoint = torch.load(ckpt_path, map_location=RL_DEVICE)

    if not isinstance(checkpoint, dict) or "state" not in checkpoint:
        raise KeyError("PPO checkpoint does not contain the expected 'state' key.")

    model.load_state_dict(checkpoint["state"], strict=True)
    model.eval()
    return model, cfg


def load_tier3_policy(artifacts_dir: str | Path | None = None) -> tuple[PointerActorCritic, dict[str, Any]]:
    target = Path(artifacts_dir) if artifacts_dir is not None else _default_tier3_dir()
    return _load_policy_cached(str(target.resolve()))


def predict_route_order(
    route: dict[str, Any],
    *,
    artifacts_dir: str | Path | None = None,
    seed: int | None = 42,
) -> dict[str, Any]:
    required = {"n", "lat", "lng", "packages", "volume", "maxvol", "has_tw", "tw_start_h", "tw_end_h", "M"}
    missing = required - route.keys()
    if missing:
        raise ValueError(f"Route is missing fields: {sorted(missing)}")
    if "zc" not in route and "zone_raw" not in route:
        raise ValueError("Route must supply either 'zc' or 'zone_raw'.")

    n = int(route["n"])
    matrix = np.asarray(route["M"], dtype=np.float32)
    if matrix.shape != (n, n):
        raise ValueError(f"Expected M shape {(n, n)}, got {matrix.shape}")
    if not np.isfinite(matrix).all() or (matrix < 0).any():
        raise ValueError("Travel-time matrix must be finite and non-negative.")

    model, cfg = load_tier3_policy(artifacts_dir)
    inference_route = dict(route)
    inference_route["M"] = matrix

    with torch.inference_mode():
        best_tours, best_costs, top_lists = evaluate_policy_top_m(
            model,
            [inference_route],
            tau=float(cfg["tau"]),
            top_k_neighbors=int(cfg["top_k_neighbors"]),
            k=int(cfg["final_k"]),
            top_m=int(cfg["top_m_polish"]),
            chunk=1,
            seed=seed,
        )

    candidates = top_lists[0]
    if not candidates:
        raise RuntimeError("PPO did not generate any candidate routes.")

    polished = [
        improve_2opt_oropt_open_asym(
            cand,
            matrix,
            max_passes=int(cfg["local_search_max_passes"]),
            use_oropt=bool(cfg["use_oropt"]),
        )
        for cand in candidates[: int(cfg["top_m_polish"])]
    ]
    best_sequence, best_cost = min(polished, key=lambda item: item[1])

    return {
        "sequence": best_sequence,
        "drive_time_seconds": float(best_cost),
        "ppo_sequence": best_tours[0],
        "ppo_drive_time_seconds": float(best_costs[0]),
        "candidates_evaluated": len(candidates),
        "candidates_polished": len(polished),
        "device": str(RL_DEVICE),
        "strategy": cfg["best_strategy"],
        "seed": seed,
    }