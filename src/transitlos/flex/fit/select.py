"""Choosing the shape of the score and its controls by held-out fit.

`compare_specs`: several specs (curve shapes, cell aggregation, transform, steepness limits ...) cross-validated on the same folds and tested
against a reference with a paired bootstrap. `select_controls`: which controls to keep, by dropping each in turn (what each adds) or by forward
selection (adding the control that gains most until the gain is under `min_gain`). The rule of the studies: what adds nothing, or very little, is
left out; a change is kept only when the held-out gain is not just noise (the p of the paired test).
"""
from __future__ import annotations

from .cv import CVResult, cv, paired_bootstrap
from .data import FitData
from .model import ModelSpec


def compare_specs(d: FitData, specs: dict[str, ModelSpec], controls: list | None = None, reference: str | None = None, n_boot: int = 2000, log=None,
                  **cv_kw) -> dict:
    """Cross-validate every spec (the same folds) and compare each with the `reference` (default: the first).

    Returns `{"results": {name: CVResult}, "table": [rows]}`; a row has the spec's label, the mean and per-group R², the skill, and against the
    reference the mean loss difference (positive: better) and its p."""
    results = {}
    for name, spec in specs.items():
        if log:
            log(f"{name}: {spec.label()}")
        results[name] = cv(d, spec, controls, log=log, **cv_kw)
    ref = reference or next(iter(specs))
    table = []
    for name, r in results.items():
        row = {"name": name, "spec": specs[name].label(), "r2_mean": r.r2_mean, "skill_mean": r.skill_mean, "r2": r.r2, "skill": r.skill}
        if name != ref:
            row["vs_reference"] = paired_bootstrap(r, results[ref], n_boot)
        table.append(row)
    return {"results": results, "table": table, "reference": ref}


def select_controls(d: FitData, spec: ModelSpec, candidates: list, method: str = "drop_one", base: list | None = None, min_gain: float = 0.001,
                    n_boot: int = 2000, log=None, **cv_kw) -> dict:
    """Which controls to keep.

    `drop_one`: the model with all `candidates` and with each left out in turn: the loss in held-out R² when a control is dropped (and its p).
    `forward`: from `base` (default none) add the candidate that raises the mean held-out R² most, until the best gain is under `min_gain`.
    Returns the steps with their scores and the kept list."""
    if method == "drop_one":
        full = cv(d, spec, candidates, log=log, **cv_kw)
        rows = []
        for c in candidates:
            r = cv(d, spec, [x for x in candidates if x != c], log=log, **cv_kw)
            rows.append({"dropped": c, "r2_mean": r.r2_mean, "loss_of_dropping": full.r2_mean - r.r2_mean, "vs_full": paired_bootstrap(full, r, n_boot)})
            if log:
                log(f"  without {c}: R2 {r.r2_mean:.4f} (full {full.r2_mean:.4f})")
        keep = [x["dropped"] for x in rows if x["loss_of_dropping"] > min_gain]
        return {"method": method, "full": full.to_dict(), "rows": rows, "keep": keep}
    if method == "forward":
        kept = list(base or [])
        cur = cv(d, spec, kept, log=log, **cv_kw)
        steps = [{"added": None, "controls": list(kept), "r2_mean": cur.r2_mean}]
        pool = [c for c in candidates if c not in kept]
        while pool:
            trial = {c: cv(d, spec, kept + [c], log=log, **cv_kw) for c in pool}
            best = max(trial, key=lambda c: trial[c].r2_mean)
            gain = trial[best].r2_mean - cur.r2_mean
            if log:
                log(f"  + {best}: R2 {trial[best].r2_mean:.4f} (gain {gain:+.4f})")
            if gain < min_gain:
                break
            kept.append(best)
            pool.remove(best)
            steps.append({"added": best, "controls": list(kept), "r2_mean": trial[best].r2_mean, "gain": gain, "vs_previous": paired_bootstrap(trial[best], cur, n_boot)})
            cur = trial[best]
        return {"method": method, "steps": steps, "keep": kept}
    raise ValueError("method must be drop_one or forward")
