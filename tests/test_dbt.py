"""Checks on the dbt models. They need the warehouse built first:

    dbt build --project-dir dbt --profiles-dir dbt

and are skipped otherwise (CI builds it).
"""

import os
import sys
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
DB = Path(os.environ.get("RETAIL_DUCKDB_PATH", ROOT / "data" / "retail.duckdb"))
sys.path.insert(0, str(ROOT / "analysis"))

pytestmark = pytest.mark.skipif(not DB.exists(), reason="dbt warehouse not built")


@pytest.fixture(scope="module")
def con():
    c = duckdb.connect(str(DB), read_only=True)
    yield c
    c.close()


def test_dbt_and_python_classify_every_row_the_same(con):
    from cleaning import classify, load_raw

    py = classify(load_raw())
    db = con.execute("select line_type from int_lines_classified order by line_id").df()
    assert len(py) == len(db) == 541_909
    assert (py["line_type"].to_numpy() == db["line_type"].to_numpy()).all()


def test_monthly_revenue_matches_python_pipeline(con):
    db = con.execute("select strftime(month, '%Y-%m') as m, net_product_revenue from fct_monthly_revenue").df()
    py = pd.read_csv(ROOT / "data" / "revenue_by_month.csv")  # written by analysis/01_profile_and_analyse.py
    merged = db.merge(py, left_on="m", right_on="InvoiceMonth")
    assert len(merged) == len(db) == 13
    assert np.allclose(merged["net_product_revenue"], merged["NetRevenue"], atol=0.01)


def test_clv_inputs_use_only_calibration_data(con):
    bad = con.execute("""
        select count(*) from fct_customer_clv_inputs
        where last_purchase > calibration_end or first_purchase > calibration_end
    """).fetchone()[0]
    assert bad == 0


def test_holdout_totals_reconcile_with_purchase_days(con):
    # every holdout purchase day of an included customer is counted exactly once
    t = con.execute("""
        with included as (select split_name, customer_id, calibration_end, holdout_end from fct_customer_clv_inputs)
        select i.split_name, count(*) as days
        from included i
        join int_customer_purchase_days d using (customer_id)
        where d.activity_date > i.calibration_end and d.activity_date <= i.holdout_end and d.sales_value > 0
        group by 1
    """).df().set_index("split_name")["days"]
    s = con.execute("select split_name, sum(holdout_purchase_days) as days from fct_customer_clv_inputs group by 1") \
        .df().set_index("split_name")["days"]
    assert (t.sort_index() == s.sort_index()).all()
