"""OR-Tools CP-SAT budget optimizer with strategies, buckets, intervals, and flip point."""

from __future__ import annotations

from dataclasses import dataclass
import numpy as np
from ortools.sat.python import cp_model

from backend.config import settings

STRATEGY_LAMBDAS: dict[str, float] = {
    "Safer": 0.80,
    "Balanced": 0.40,
    "Higher Upside": 0.10,
}

SECOND_POST_WEIGHT = 0.80


@dataclass(frozen=True)
class OptimizerCandidate:
    code: str
    price: int
    p10: int
    p50: int
    p90: int
    relevance: float
    trend: float
    bucket: str  # "Spend Now" | "Check First"
    excluded: bool = False
    forced_posts: int | None = None  # 1 or 2 if user overrides


@dataclass(frozen=True)
class SelectedItem:
    code: str
    posts: int
    amount: int
    bucket: str
    expected_views: int
    p10_views: int
    p90_views: int


@dataclass(frozen=True)
class OptimizationResult:
    feasible: bool
    strategy: str
    budget: int
    reserve_target: int
    spend_now: int
    check_first: int
    hold_back: int
    items: list[SelectedItem]
    total_expected_views: int
    approx_interval: tuple[int, int]
    reason: str = ""


def resample_plan_interval(
    items: list[SelectedItem],
    calibration_residuals: list[float] | np.ndarray | None = None,
    n_boot: int = 1000,
    seed: int = 42,
) -> tuple[int, int]:
    """Estimate approximate 80% total plan interval by resampling calibration errors."""
    if not items:
        return (0, 0)

    p50s = np.array([max(1, it.expected_views) for it in items], dtype=float)
    if calibration_residuals is not None and len(calibration_residuals) > 0:
        res = np.asarray(calibration_residuals, dtype=float)
        rng = np.random.default_rng(seed)
        idx = rng.integers(0, len(res), size=(n_boot, len(items)))
        sampled_err = res[idx]
        # Resample symmetric log-scale perturbations around each creator's p50
        signs = rng.choice([-1.0, 1.0], size=(n_boot, len(items)))
        sim_totals = np.sum(np.exp(np.log(p50s)[None, :] + signs * sampled_err), axis=1)
        low = int(round(float(np.quantile(sim_totals, 0.10))))
        high = int(round(float(np.quantile(sim_totals, 0.90))))
        return (max(0, low), max(low, high))

    # Fallback when calibration residuals are not supplied: log-normal perturbation from item spread
    rng = np.random.default_rng(seed)
    half_widths = np.array(
        [
            max(0.05, (np.log(max(1, it.p90_views)) - np.log(max(1, it.p10_views))) / 2.56)
            for it in items
        ],
        dtype=float,
    )
    z = rng.normal(0.0, 1.0, size=(n_boot, len(items)))
    sim_totals = np.sum(p50s[None, :] * np.exp(z * half_widths[None, :]), axis=1)
    low = int(round(float(np.quantile(sim_totals, 0.10))))
    high = int(round(float(np.quantile(sim_totals, 0.90))))
    return (max(0, low), max(low, high))


def optimize_budget(
    candidates: list[OptimizerCandidate],
    budget: int,
    strategy: str = "Balanced",
    tau: float = 0.0,
    reserve_pct: float = settings.default_reserve_pct,
    concentration_cap_pct: float = settings.concentration_cap_pct,
    beta: float = settings.trend_beta,
    check_first_limit_pct: float = 0.35,
    calibration_residuals: list[float] | np.ndarray | None = None,
) -> OptimizationResult:
    """Solve creator selection & post count (1 or 2) using OR-Tools CP-SAT."""
    lam = STRATEGY_LAMBDAS.get(strategy, STRATEGY_LAMBDAS["Balanced"])
    reserve_target = int(round(budget * reserve_pct))
    max_spend = max(0, budget - reserve_target)
    max_per_creator = int(budget * concentration_cap_pct)
    max_check_first = int(budget * check_first_limit_pct)

    model = cp_model.CpModel()
    x_vars: dict[tuple[str, int], cp_model.IntVar] = {}
    cand_by_code = {c.code: c for c in candidates}

    objective_terms = []
    spend_terms = []
    check_first_terms = []

    for c in candidates:
        x1 = model.NewBoolVar(f"x_{c.code}_1")
        x2 = model.NewBoolVar(f"x_{c.code}_2")
        x_vars[(c.code, 1)] = x1
        x_vars[(c.code, 2)] = x2
        model.Add(x1 + x2 <= 1)

        if c.excluded or (c.relevance < tau and c.forced_posts is None):
            model.Add(x1 == 0)
            model.Add(x2 == 0)
        elif c.forced_posts == 1:
            if c.price > max_per_creator or c.price > max_spend:
                return OptimizationResult(
                    feasible=False,
                    strategy=strategy,
                    budget=budget,
                    reserve_target=reserve_target,
                    spend_now=0,
                    check_first=0,
                    hold_back=budget,
                    items=[],
                    total_expected_views=0,
                    approx_interval=(0, 0),
                    reason=f"Forced creator {c.code} exceeds per-creator cap or available budget.",
                )
            model.Add(x1 == 1)
            model.Add(x2 == 0)
        elif c.forced_posts == 2:
            if 2 * c.price > max_per_creator or 2 * c.price > max_spend:
                return OptimizationResult(
                    feasible=False,
                    strategy=strategy,
                    budget=budget,
                    reserve_target=reserve_target,
                    spend_now=0,
                    check_first=0,
                    hold_back=budget,
                    items=[],
                    total_expected_views=0,
                    approx_interval=(0, 0),
                    reason=f"Forced 2 posts for {c.code} exceeds per-creator cap or available budget.",
                )
            model.Add(x1 == 0)
            model.Add(x2 == 1)

        # Concentration cap per creator
        if c.price > max_per_creator:
            model.Add(x1 == 0)
        if 2 * c.price > max_per_creator:
            model.Add(x2 == 0)

        spend_terms.append(c.price * x1 + (2 * c.price) * x2)
        if c.bucket == "Check First":
            check_first_terms.append(c.price * x1 + (2 * c.price) * x2)

        downside = max(0, c.p50 - c.p10)
        v1 = (c.p50 - lam * downside) * (1.0 + beta * c.trend)
        v2 = v1 * (1.0 + SECOND_POST_WEIGHT)
        # Scale to integer for CP-SAT
        objective_terms.append(int(round(v1)) * x1 + int(round(v2)) * x2)

    if spend_terms:
        model.Add(sum(spend_terms) <= max_spend)
    if check_first_terms:
        model.Add(sum(check_first_terms) <= max_check_first)
    if objective_terms:
        model.Maximize(sum(objective_terms))

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = 5.0
    status = solver.Solve(model)

    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return OptimizationResult(
            feasible=False,
            strategy=strategy,
            budget=budget,
            reserve_target=reserve_target,
            spend_now=0,
            check_first=0,
            hold_back=budget,
            items=[],
            total_expected_views=0,
            approx_interval=(0, 0),
            reason="No feasible allocation satisfies all constraints.",
        )

    items: list[SelectedItem] = []
    spend_now = 0
    check_first = 0
    total_views = 0

    for c in candidates:
        k = 0
        if solver.Value(x_vars[(c.code, 1)]) == 1:
            k = 1
        elif solver.Value(x_vars[(c.code, 2)]) == 1:
            k = 2
        if k == 0:
            continue

        mult = 1.0 if k == 1 else (1.0 + SECOND_POST_WEIGHT)
        exp_views = int(round(c.p50 * mult))
        p10_v = int(round(c.p10 * mult))
        p90_v = int(round(c.p90 * mult))
        amt = c.price * k

        if c.bucket == "Check First":
            check_first += amt
        else:
            spend_now += amt
        total_views += exp_views

        items.append(
            SelectedItem(
                code=c.code,
                posts=k,
                amount=amt,
                bucket=c.bucket,
                expected_views=exp_views,
                p10_views=p10_v,
                p90_views=p90_v,
            )
        )

    # All unplaced money goes to Hold Back; buckets sum exactly to budget
    hold_back = budget - spend_now - check_first
    approx_interval = resample_plan_interval(items, calibration_residuals=calibration_residuals)

    return OptimizationResult(
        feasible=True,
        strategy=strategy,
        budget=budget,
        reserve_target=reserve_target,
        spend_now=spend_now,
        check_first=check_first,
        hold_back=hold_back,
        items=items,
        total_expected_views=total_views,
        approx_interval=approx_interval,
    )


def compute_flip_point(
    candidates: list[OptimizerCandidate],
    budget: int,
    target_code: str,
    strategy: str = "Balanced",
    tau: float = 0.0,
) -> dict:
    """F17: Find views multiplier threshold where target_code enters or leaves the plan."""
    base = optimize_budget(candidates, budget=budget, strategy=strategy, tau=tau)
    selected_codes = {it.code for it in base.items}
    is_selected = target_code in selected_codes

    factors = [0.25, 0.5, 0.75, 0.9, 1.1, 1.25, 1.5, 2.0, 3.0]
    for factor in factors:
        if (is_selected and factor >= 1.0) or (not is_selected and factor <= 1.0):
            continue
        modified = [
            OptimizerCandidate(
                code=c.code,
                price=c.price,
                p10=int(round(c.p10 * factor)) if c.code == target_code else c.p10,
                p50=int(round(c.p50 * factor)) if c.code == target_code else c.p50,
                p90=int(round(c.p90 * factor)) if c.code == target_code else c.p90,
                relevance=c.relevance,
                trend=c.trend,
                bucket=c.bucket,
                excluded=c.excluded,
                forced_posts=c.forced_posts,
            )
            for c in candidates
        ]
        res = optimize_budget(modified, budget=budget, strategy=strategy, tau=tau)
        new_codes = {it.code for it in res.items}
        if (target_code in new_codes) != is_selected:
            return {
                "creator_code": target_code,
                "currently_selected": is_selected,
                "flip_factor": factor,
                "status": "found",
                "message": f"Selection flips at {factor:.2f}x predicted views.",
            }

    return {
        "creator_code": target_code,
        "currently_selected": is_selected,
        "flip_factor": None,
        "status": "none found in range",
        "message": "none found in range (0.25x to 3.00x)",
    }
