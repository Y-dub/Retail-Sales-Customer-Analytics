"""Fit on the calibration period, predict the holdout, and score against what happened.

Predictions compared, for each customer:
  bgnbd_gg         BG/NBD expected purchase days x Gamma-Gamma expected value per purchase
  last_period      the customer repeats their final stretch of calibration (same length as the holdout)
  historical_rate  the customer's average purchase rate since their first purchase, times their
                   average value per purchase
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.stats import spearmanr

from .models import BGNBD, GammaGamma, at_bound

WEEK = 7.0


def predict_split(df: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """df: rows of fct_customer_clv_inputs for one split. Returns predictions and fitted parameters."""
    x = df["frequency"].to_numpy(float)
    t_x = df["recency"].to_numpy(float) / WEEK
    T = df["tenure"].to_numpy(float) / WEEK
    horizon = float(df["holdout_days"].iloc[0])

    bg = BGNBD().fit(x, t_x, T)
    repeat = x > 0
    gg = GammaGamma().fit(x[repeat], df["avg_repeat_value"].to_numpy(float)[repeat])

    out = df[["split_name", "customer_id", "frequency", "recency", "tenure",
              "holdout_purchase_days", "holdout_sales_value", "holdout_net_value"]].copy()
    out["pred_purchases_bgnbd"] = bg.expected_purchases(horizon / WEEK, x, t_x, T)
    out["pred_value_per_purchase_gg"] = gg.expected_value(x, df["avg_repeat_value"].to_numpy(float))
    out["pred_value_bgnbd_gg"] = out["pred_purchases_bgnbd"] * out["pred_value_per_purchase_gg"]

    out["pred_purchases_last_period"] = df["last_window_purchase_days"].to_numpy(float)
    out["pred_value_last_period"] = df["last_window_sales_value"].to_numpy(float)

    purchase_days = x + 1
    rate = purchase_days / (df["tenure"].to_numpy(float) + 1)  # per day; +1 counts the first day
    avg_value = df["calibration_sales_value"].to_numpy(float) / purchase_days
    out["pred_purchases_historical_rate"] = rate * horizon
    out["pred_value_historical_rate"] = out["pred_purchases_historical_rate"] * avg_value

    params = {
        "split_name": df["split_name"].iloc[0],
        "customers": len(df),
        "bgnbd_r": bg.r, "bgnbd_alpha": bg.alpha, "bgnbd_a": bg.a, "bgnbd_b": bg.b,
        "dropout_effectively_zero": bool(bg.a < 1e-3 or at_bound(bg.a)),
        "mean_dropout_per_purchase": bg.a / (bg.a + bg.b),
        "gg_p": gg.p, "gg_q": gg.q, "gg_v": gg.v,
        "gg_population_mean_value": gg.population_mean,
        "corr_frequency_value": float(np.corrcoef(x[repeat], df["avg_repeat_value"].to_numpy(float)[repeat])[0, 1]),
    }
    return out, params


def top_share(pred: np.ndarray, actual: np.ndarray, frac: float = 0.2) -> float:
    """Share of actual holdout value from the top `frac` of customers by prediction (ties by order)."""
    k = round(frac * len(pred))
    top = np.argsort(-pred, kind="stable")[:k]
    return float(actual[top].sum() / actual.sum())


METHODS = {"bgnbd_gg": "BG/NBD + Gamma-Gamma", "last_period": "Same as last period",
           "historical_rate": "Historical average rate"}


def score(pred: pd.DataFrame) -> pd.DataFrame:
    rows = []
    actual_n = pred["holdout_purchase_days"].to_numpy(float)
    actual_v = pred["holdout_sales_value"].to_numpy(float)
    oracle_top = top_share(actual_v, actual_v)
    for key, label in METHODS.items():
        pn = pred[f"pred_purchases_{'bgnbd' if key == 'bgnbd_gg' else key}"].to_numpy(float)
        pv = pred[f"pred_value_{key}"].to_numpy(float)
        rows.append({
            "split_name": pred["split_name"].iloc[0],
            "method": label,
            "actual_purchases": actual_n.sum(),
            "predicted_purchases": pn.sum(),
            "purchases_error_pct": 100 * (pn.sum() / actual_n.sum() - 1),
            "purchases_mae": np.abs(pn - actual_n).mean(),
            "actual_value": actual_v.sum(),
            "predicted_value": pv.sum(),
            "value_error_pct": 100 * (pv.sum() / actual_v.sum() - 1),
            "value_mae": np.abs(pv - actual_v).mean(),
            "value_rank_corr": spearmanr(pv, actual_v).statistic,
            "top20_share_of_value_pct": 100 * top_share(pv, actual_v),
            "top20_share_best_possible_pct": 100 * oracle_top,
        })
    return pd.DataFrame(rows)


def deciles(pred: pd.DataFrame) -> pd.DataFrame:
    """Mean predicted vs actual purchases by decile of BG/NBD prediction."""
    d = pred.assign(decile=pd.qcut(pred["pred_purchases_bgnbd"].rank(method="first"), 10, labels=range(1, 11)))
    return (
        d.groupby("decile", observed=True)
        .agg(customers=("customer_id", "size"),
             predicted=("pred_purchases_bgnbd", "mean"),
             actual=("holdout_purchase_days", "mean"))
        .reset_index()
        .assign(split_name=pred["split_name"].iloc[0])
    )
