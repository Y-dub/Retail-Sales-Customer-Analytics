"""Build the dbt models first (dbt build --project-dir dbt --profiles-dir dbt), then:

    python run_clv.py              # fits, scores, prints, writes outputs/clv_*.csv and figures/clv_*.png
    python run_clv.py --no-charts
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path

import duckdb
import pandas as pd

from clv.evaluate import deciles, predict_split, score

ROOT = Path(__file__).parent
DB = Path(os.environ.get("RETAIL_DUCKDB_PATH", ROOT / "data" / "retail.duckdb"))


def run(db_path: Path = DB, out_dir: Path | None = ROOT, charts: bool = True, quiet: bool = False) -> dict:
    say = (lambda *a: None) if quiet else print
    con = duckdb.connect(str(db_path), read_only=True)
    inputs = con.execute("select * from fct_customer_clv_inputs order by split_name, customer_id").df()
    cohorts = con.execute("select * from fct_cohort_retention").df()
    con.close()

    preds, params, scores, decs = [], [], [], []
    for _, df in inputs.groupby("split_name", sort=False):
        p, prm = predict_split(df.reset_index(drop=True))
        preds.append(p)
        params.append(prm)
        scores.append(score(p))
        decs.append(deciles(p))

    results = {
        "clv_parameters": pd.DataFrame(params),
        "clv_scores": pd.concat(scores).round(3),
        "clv_deciles": pd.concat(decs).round(3),
        "clv_predictions": pd.concat(preds).round(3),
    }
    for name in ["clv_parameters", "clv_scores", "clv_deciles"]:
        say(f"\n== {name} ==")
        say(results[name].to_string(index=False))

    if out_dir:
        (out_dir / "outputs").mkdir(exist_ok=True)
        for name, table in results.items():
            table.to_csv(out_dir / "outputs" / f"{name}.csv", index=False)
    if charts and out_dir:
        from clv.charts import cohort_heatmap, decile_chart

        decile_chart(results["clv_deciles"], out_dir / "figures" / "clv_deciles.png")
        cohort_heatmap(cohorts, out_dir / "figures" / "cohort_retention.png")
        say("\nSaved figures/clv_deciles.png and figures/cohort_retention.png")
    results["cohorts"] = cohorts
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DB)
    parser.add_argument("--no-charts", action="store_true")
    args = parser.parse_args()
    if not args.db.exists():
        raise SystemExit(f"{args.db} not found: run `dbt build --project-dir dbt --profiles-dir dbt` first")
    run(args.db, charts=not args.no_charts)


if __name__ == "__main__":
    main()
