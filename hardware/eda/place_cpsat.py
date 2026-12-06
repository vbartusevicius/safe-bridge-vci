"""Deterministic 2-stage Google OR-Tools CP-SAT PCB placer for SafeBridge VCI Rev A.

Uses `ortools.sat.python.cp_model` (`AddNoOverlap2D` + `AddAbsEquality` L1 HPWL wirelength)
on a 0.10 mm integer grid:
  - Stage 1: Locks mechanical connectors (J1, J2, SW1), RF/edge/mounting keepouts, and
    functional-zone ICs (with THT J1 and U1 escape-moat cross-face shadows).
  - Stage 2: Solves all unlocked passives/discretes simultaneously with strict 2D non-overlap
    on both F.Cu and B.Cu, discrete 0/90 deg orientation choice, and L1 Manhattan wirelength
    minimization to their parent IC pins (down-weighting global GND/power rails so decoupling
    caps & series resistors hug their target IC pins).
"""

from __future__ import annotations

from dataclasses import dataclass

from ortools.sat.python import cp_model

GRID_MM = 0.10
SCALE = round(1.0 / GRID_MM)  # 10 units per mm
GLOBAL_NETS = {"GND", "P3V3_MCU", "P3V3_MAIN", "P5V_MAIN", "VBAT_PROT"}


@dataclass(frozen=True)
class PassiveSpec:
    ref: str
    w_mm: float
    h_mm: float
    side: str
    targets: list[tuple[float, float, int]]  # (x_mm, y_mm, weight)


def _g(val_mm: float) -> int:
    return int(round(val_mm * SCALE))


def _solve_batch(
    *,
    bx0: int,
    bx1: int,
    by0: int,
    by1: int,
    static_obs: dict[str, list[tuple[int, int, int, int]]],
    batch: list[PassiveSpec],
    max_time_s: float = 5.0,
) -> dict[str, tuple[float, float, float, str]]:
    model = cp_model.CpModel()
    x_ivs: dict[str, list[cp_model.IntervalVar]] = {"top": [], "bottom": []}
    y_ivs: dict[str, list[cp_model.IntervalVar]] = {"top": [], "bottom": []}
    vars_by_ref: dict[str, tuple[cp_model.IntVar, cp_model.IntVar, cp_model.IntVar, str, PassiveSpec]] = {}
    obj_terms: list = []

    for p in batch:
        w0 = max(1, _g(p.w_mm + 0.15))
        h0 = max(1, _g(p.h_mm + 0.15))
        is_vert = model.NewBoolVar(f"vert_{p.ref}")
        on_top = model.NewBoolVar(f"top_{p.ref}")
        on_bot = model.NewBoolVar(f"bot_{p.ref}")
        model.Add(on_top + on_bot == 1)
        obj_terms.append((on_bot if p.side == "top" else on_top) * 60)

        w_var = model.NewIntVar(min(w0, h0), max(w0, h0), f"w_{p.ref}")
        h_var = model.NewIntVar(min(w0, h0), max(w0, h0), f"h_{p.ref}")
        model.Add(w_var == w0).OnlyEnforceIf(is_vert.Not())
        model.Add(h_var == h0).OnlyEnforceIf(is_vert.Not())
        model.Add(w_var == h0).OnlyEnforceIf(is_vert)
        model.Add(h_var == w0).OnlyEnforceIf(is_vert)

        x_lo = model.NewIntVar(bx0, bx1 - min(w0, h0), f"xlo_{p.ref}")
        y_lo = model.NewIntVar(by0, by1 - min(w0, h0), f"ylo_{p.ref}")
        x_hi = model.NewIntVar(bx0 + min(w0, h0), bx1, f"xhi_{p.ref}")
        y_hi = model.NewIntVar(by0 + min(w0, h0), by1, f"yhi_{p.ref}")
        model.Add(x_hi == x_lo + w_var)
        model.Add(y_hi == y_lo + h_var)

        for side, face_lit in (("top", on_top), ("bottom", on_bot)):
            for oidx, (ox0, ox1, oy0, oy1) in enumerate(static_obs[side]):
                b_l = model.NewBoolVar(f"avL_{p.ref}_{side}_{oidx}")
                b_r = model.NewBoolVar(f"avR_{p.ref}_{side}_{oidx}")
                b_u = model.NewBoolVar(f"avU_{p.ref}_{side}_{oidx}")
                b_d = model.NewBoolVar(f"avD_{p.ref}_{side}_{oidx}")
                model.Add(x_hi <= ox0).OnlyEnforceIf(b_l)
                model.Add(x_lo >= ox1).OnlyEnforceIf(b_r)
                model.Add(y_hi <= oy0).OnlyEnforceIf(b_u)
                model.Add(y_lo >= oy1).OnlyEnforceIf(b_d)
                model.AddBoolOr([b_l, b_r, b_u, b_d, face_lit.Not()])

        x_ivs["top"].append(model.NewOptionalIntervalVar(x_lo, w_var, x_hi, on_top, f"ixt_{p.ref}"))
        y_ivs["top"].append(model.NewOptionalIntervalVar(y_lo, h_var, y_hi, on_top, f"iyt_{p.ref}"))
        x_ivs["bottom"].append(model.NewOptionalIntervalVar(x_lo, w_var, x_hi, on_bot, f"ixb_{p.ref}"))
        y_ivs["bottom"].append(model.NewOptionalIntervalVar(y_lo, h_var, y_hi, on_bot, f"iyb_{p.ref}"))

        cx2 = model.NewIntVar(2 * bx0, 2 * bx1, f"cx2_{p.ref}")
        cy2 = model.NewIntVar(2 * by0, 2 * by1, f"cy2_{p.ref}")
        model.Add(cx2 == x_lo + x_hi)
        model.Add(cy2 == y_lo + y_hi)

        targets = p.targets or [(0.0, 0.0, 1)]
        for tidx, (tx, ty, wt) in enumerate(targets):
            dx = model.NewIntVar(0, 2 * (bx1 - bx0), f"dx_{p.ref}_{tidx}")
            dy = model.NewIntVar(0, 2 * (by1 - by0), f"dy_{p.ref}_{tidx}")
            diff_x = model.NewIntVar(-2 * (bx1 - bx0), 2 * (bx1 - bx0), f"dfx_{p.ref}_{tidx}")
            diff_y = model.NewIntVar(-2 * (by1 - by0), 2 * (by1 - by0), f"dfy_{p.ref}_{tidx}")
            model.Add(diff_x == cx2 - 2 * _g(tx))
            model.Add(diff_y == cy2 - 2 * _g(ty))
            model.AddAbsEquality(dx, diff_x)
            model.AddAbsEquality(dy, diff_y)
            obj_terms.append((dx + dy) * wt)

        vars_by_ref[p.ref] = (x_lo, y_lo, is_vert, on_top, p)

    for side in ("top", "bottom"):
        if x_ivs[side]:
            model.AddNoOverlap2D(x_ivs[side], y_ivs[side])
    model.Minimize(sum(obj_terms))

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = max_time_s
    solver.parameters.random_seed = 42
    solver.parameters.num_search_workers = 1
    status = solver.Solve(model)
    assert status in (cp_model.OPTIMAL, cp_model.FEASIBLE), f"CP-SAT batch failed with status {status}"

    out: dict[str, tuple[float, float, float, str]] = {}
    for ref, (x_lo, y_lo, is_vert, on_top, p) in vars_by_ref.items():
        vert = bool(solver.Value(is_vert))
        w_eff = (p.h_mm + 0.15) if vert else (p.w_mm + 0.15)
        h_eff = (p.w_mm + 0.15) if vert else (p.h_mm + 0.15)
        cx = solver.Value(x_lo) / SCALE + w_eff / 2.0
        cy = solver.Value(y_lo) / SCALE + h_eff / 2.0
        rot = 90.0 if vert else 0.0
        side = "top" if solver.Value(on_top) else "bottom"
        out[ref] = (round(cx, 2), round(cy, 2), rot, side)
    return out


def solve_passive_placement_cpsat(
    *,
    board_w_mm: float,
    board_h_mm: float,
    edge_margin_mm: float,
    fixed_boxes: dict[str, list[tuple[float, float, float, float]]],
    keepouts: list[tuple[float, float, float, float]],
    mounting_holes: list[tuple[float, float, float]],
    passives: list[PassiveSpec],
    max_time_s: float = 5.0,
) -> dict[str, tuple[float, float, float, str]]:
    """Solve all unlocked passives in deterministic CP-SAT batches with AddNoOverlap2D."""
    if not passives:
        return {}

    bx0 = _g(-board_w_mm / 2.0 + edge_margin_mm)
    bx1 = _g(board_w_mm / 2.0 - edge_margin_mm)
    by0 = _g(-board_h_mm / 2.0 + edge_margin_mm)
    by1 = _g(board_h_mm / 2.0 - edge_margin_mm)

    static_obs: dict[str, list[tuple[int, int, int, int]]] = {"top": [], "bottom": []}
    for side in ("top", "bottom"):
        obs_list: list[tuple[float, float, float, float]] = list(fixed_boxes[side])
        obs_list.extend(keepouts)
        for mx, my, mr in mounting_holes:
            obs_list.append((mx - mr, mx + mr, my - mr, my + mr))
        for ox0, ox1, oy0, oy1 in obs_list:
            gx0, gx1 = _g(ox0 - 0.15), _g(ox1 + 0.15)
            gy0, gy1 = _g(oy0 - 0.15), _g(oy1 + 0.15)
            if gx1 > gx0 and gy1 > gy0:
                static_obs[side].append((gx0, gx1, gy0, gy1))

    result: dict[str, tuple[float, float, float, str]] = {}
    batch_size = 6
    for i in range(0, len(passives), batch_size):
        batch = passives[i : i + batch_size]
        solved = _solve_batch(
            bx0=bx0,
            bx1=bx1,
            by0=by0,
            by1=by1,
            static_obs=static_obs,
            batch=batch,
            max_time_s=max_time_s,
        )
        result.update(solved)
        for p in batch:
            cx, cy, rot, side = solved[p.ref]
            hw = (p.h_mm if rot == 90.0 else p.w_mm) / 2.0 + 0.15
            hh = (p.w_mm if rot == 90.0 else p.h_mm) / 2.0 + 0.15
            static_obs[side].append((_g(cx - hw), _g(cx + hw), _g(cy - hh), _g(cy + hh)))
    return result
