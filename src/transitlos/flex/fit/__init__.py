"""Fitting the transit score to observed transit use, in a general way (needs torch: `pip install torch`).

    from transitlos.flex import fit as tf

    d = tf.FitData.concat([...])                         # units, their cells and service items, for one or several areas (`data.py`)
    spec = tf.ModelSpec(headway="power", kh_max=2)       # the shapes and choices of the score (`model.py`, `curves.py`)
    res = tf.cv(d, spec, controls=[...])                 # held-out R² and skill per area, spatial folds (`cv.py`)
    cmp = tf.compare_specs(d, {"a": spec1, "b": spec2})  # which shape is better, with paired tests (`select.py`)
    sel = tf.select_controls(d, spec, candidates)        # which controls to keep (`select.py`)
    m, _ = tf.fit_sequence(...)                          # the fit: speed first, then mode (`fit.py`)
    pr = tf.Predictor(m, d, X); out = pr.predict(d2, X2) # share with error bounds, scenarios (`predict.py`)
    tf.preset(m, "name", p95)                            # the score for a flex map (`export.py`)
"""
from .cv import CVResult, cv, evaluate, paired_bootstrap
from .data import FitData, Tensors, assign_units, control_columns, items_from_flex, spatial_folds
from .export import preset, reference_p95, score_params
from .fit import bb_loglik, fit, fit_sequence, fit_targets, group_weights, null_ll, randomize, unit_ll
from .model import ModelSpec, ScoreModel
from .predict import Predictor, add_service, scale_service
from .select import compare_specs, select_controls

__all__ = ["CVResult", "FitData", "ModelSpec", "Predictor", "ScoreModel", "Tensors", "add_service", "assign_units", "bb_loglik", "compare_specs",
           "control_columns", "cv", "evaluate", "fit", "fit_sequence", "fit_targets", "group_weights", "items_from_flex", "null_ll", "paired_bootstrap",
           "preset", "randomize", "reference_p95", "scale_service", "score_params", "select_controls", "spatial_folds", "unit_ll"]
