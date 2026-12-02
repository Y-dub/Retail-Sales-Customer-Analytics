# Retail Sales & Customer Analytics

Business analysis and data project on the UCI **Online Retail** dataset: 541,909 transaction lines from a
UK online giftware retailer, December 2010 to December 2011. It covers the business-analysis cycle
(current-state assessment, requirements, process maps, gap analysis) and the data work (data-quality
review, cleaning rules, star-schema model, RFM segmentation and a Tableau dashboard).

**v3 adds:**
- a **dbt project on DuckDB** that rebuilds the cleaning and customer tables as tested SQL models,
  and agrees with the Python cleaning on every one of the 541,909 rows
- a **customer lifetime value model** (BG/NBD and Gamma-Gamma), implemented from the published
  likelihoods, checked against the papers' own results, and **tested on months it never saw**, including
  the Christmas peak, against the simple forecasts a team would otherwise use

**Live dashboard:** [Tableau Public: Sales Performance](https://public.tableau.com/app/profile/yash.dubey7502/viz/Retail-BA/SalesPerformance)

![Sales Performance dashboard](figures/sales_performance.png)

## Key findings

- **Net product revenue was £9.73m** (£9.96m gross product sales less £230k returns) across 19,769
  orders, with an average order value of £504.
- **The real product return rate is 2.3%, not 8.4%.** Only £230k of the £897k recorded on cancellation
  invoices was product returns (see below).
- **Revenue is concentrated:** Champions (30% of identified customers) generate **76%** of net revenue,
  and the UK accounts for 84.7%.
- **Strong Q4 seasonality:** net revenue rose from £0.50m in February to £1.43m in November 2011.
- **15.2% of product sales have no CustomerID**, so customer-level results describe the other 84.8%.

## What the data-quality review found

Cancellation invoices (`C` prefix) are usually treated as returns. Classifying every line showed they
mix four different things:

![Breakdown of the original returns figure](figures/returns_breakdown.png)

- **Fees (£251k)** and **manual adjustments (£147k)** are accounting entries, not products.
- **Two cancelled order errors (£246k):** 80,995 units of *Paper Craft, Little Birdie* (£168k) and
  74,215 units of *Medium Ceramic Top Storage Jar* (£77k), each reversed in full within minutes. Left in,
  they also appear as the #2 and #6 best-selling products and give one customer £77k of "spend".

Every raw row gets exactly one classification, applied in order (`analysis/cleaning.py`):

| Line type | Rows | Rule |
| --- | --- | --- |
| Product sale | 522,533 | Everything not caught by a rule below |
| Product return | 8,666 | Cancellation lines for real products |
| Non-product | 2,924 | Postage, carriage, fees, manual adjustments, discounts, samples, gift vouchers |
| Duplicate | 5,268 | Exact copy of an earlier row (assumed double-load) |
| Stock adjustment | 1,336 | Quantity ≤ 0 on a normal invoice, priced £0 ("damaged", "check") |
| Invalid price | 1,176 | Unit price ≤ 0 |
| Order error | 4 | Sale ≥ £10,000 fully reversed by the same customer within 24 hours, and its cancellation |
| Price error | 2 | Priced over 50× the product's median (a £649.50 picnic basket whose median price is £5.95) |

Revenue metrics use product sales and product returns only. Full results, including the independent
data-quality checks and monthly figures, are in [`docs/findings.md`](docs/findings.md).

## Customers and products

![RFM segments](figures/rfm_segments.png)

RFM spend is **net of returns**. Monetary based on gross sales would have counted the £77k ceramic-jar order
as a customer's spend, even though it was cancelled 16 minutes later.

![Top products](figures/top_products.png)

## dbt models (DuckDB)

The cleaning rules and customer tables are rebuilt in dbt, so they run as tested SQL in a warehouse,
not only as a pandas script.

```
dbt/
  seeds/non_product_codes.csv          the non-product stock codes (postage, fees, adjustments)
  seeds/clv_splits.csv                 calibration / holdout dates for the lifetime value tests
  models/staging/stg_retail__lines     typed raw lines, in file order
  models/intermediate/int_lines_classified       the 8 line types, same rules and order as cleaning.py
  models/intermediate/int_customer_purchase_days one row per customer per day with sales or returns
  models/marts/fct_monthly_revenue     net product revenue by month
  models/marts/fct_cohort_retention    monthly acquisition cohorts
  models/marts/fct_customer_clv_inputs one row per split and customer: model inputs and holdout outcomes
  tests/                               singular data tests (see below)
```

`dbt build` runs 34 nodes: models, seeds, and **26 data tests**. Besides the usual unique, not-null,
accepted-values and relationship tests, there are four checks on the logic itself:
- no raw line is dropped or duplicated by the classification
- every order error nets to zero
- the lifetime value inputs never use holdout data, and satisfy 0 ≤ recency ≤ tenure
- net product revenue is still £9.73m

Two pytest checks then compare dbt with the Python pipeline. **The line type matches on all 541,909
rows**, and monthly net revenue matches to the penny. So the SQL and pandas versions of the rules
cannot drift apart unnoticed.

The classification is the hardest part to express in SQL:
- duplicates use a `row_number()` over every column
- the price-error rule needs each product's median price, computed after the earlier rules have run
- order errors are a self-join that pairs each large sale with the first cancellation that reverses it
  within 24 hours

## Customer lifetime value, tested on held-out months

RFM describes customers as they were. A lifetime value model predicts **how often each customer will buy
next, and how much they will spend**. This part tests whether that prediction holds on months the model
never saw.

**Method**

- **BG/NBD** (Fader, Hardie & Lee, 2005) models purchase frequency and the chance that a customer has
  stopped buying. **Gamma-Gamma** models spend per purchase.
- Both are implemented in `clv/models.py` from the published likelihoods with scipy. The unmaintained
  `lifetimes` package is not used.
- **The implementation is checked against the papers:** on the CDNOW benchmark it recovers the published
  parameters (r = 0.243, α = 4.414, a = 0.793, b = 2.426; p = 6.25, q = 3.74, γ = 15.44) and the
  paper's worked example (1.226 expected purchases). It also recovers known parameters from a simulated
  population.
- A purchase is a **day with product sales** (several invoices on one day count once). Spend is product
  sales after the cleaning rules above. Returns (2.3% of sales) are not deducted, because they usually
  fall on a different day from the purchase.

**Two out-of-time tests**, each fitted only on data before a cut-off:

| Split | Calibration | Holdout | Customers |
| --- | --- | --- | --- |
| Normal quarter | Dec 2010 – May 2011 | Jun – Aug 2011 (92 days) | 2,715 |
| Peak season | Dec 2010 – Aug 2011 | Sep – 9 Dec 2011 (100 days) | 3,313 |

**Compared with what a team would do without a model:**
- *same as last period:* each customer repeats their last 92 or 100 days
- *historical average rate:* each customer's purchases per day since their first purchase, times their
  average spend

### Results

| | Normal quarter | | Peak season | |
| --- | --- | --- | --- | --- |
| | **Purchases** (forecast error) | **Top 20% capture** | **Purchases** | **Top 20% capture** |
| **BG/NBD + Gamma-Gamma** | **+4%** | **70.2%** | −24% | **67.9%** |
| Same as last period | +26% | 69.4% | **−18%** | 66.1% |
| Historical average rate | +170% | 66.8% | +55% | 64.2% |
| *Best possible* | | *84.3%* | | *81.0%* |

*Top 20% capture: the share of holdout sales that came from the 20% of customers each method ranked
highest. Full scores, including spend and rank correlation, are in `outputs/clv_scores.csv`.*

![Predicted vs actual purchases by decile](figures/clv_deciles.png)

**What this shows**

- **In a normal quarter, the model forecasts total purchases within 4%** (2,979 vs 2,858). The obvious
  alternatives miss by 26% and 170%. The historical rate fails because a customer who bought once last
  week looks like they buy every week.
- **Ranking customers is only slightly better than "same as last period"** (70.2% vs 69.4% of sales in
  the top 20%). The model's advantage is that it gives **a forecast for every customer**. In the peak
  split, 39% of customers had not bought in the previous 100 days, so "same as last period" predicts zero
  for them. Yet 42% of them bought in the holdout, bringing in 12% of its sales.
- **Every method under-predicts the Christmas run-up.** The model forecasts 24% too few purchases and 40%
  too little spend. It assumes each customer's buying rate is steady, and one year of data contains no
  earlier autumn to learn the seasonal lift from. In practice a team would apply last year's seasonal
  uplift on top. The ranking still holds, as the right-hand chart shows: the deciles stay in order.
- **Spend per purchase is the weaker half.** Even in the normal quarter, value is 11% under, because
  holdout spend per purchase (£545) was higher than any customer's history suggested.

**The data shows no customer churn within the year.** BG/NBD estimates how likely a customer is to stop
buying after each purchase. On both splits the best fit puts that probability at effectively zero, and
the fit is the same whatever value the other dropout parameter takes. The cohorts agree: every
first-purchase cohort keeps buying at a steady 20–30% a month, with no decay over 11 months. For a
giftware wholesaler's trade customers that is plausible. The practical consequence is that a "probability
this customer is still active" score would read 100% for everyone here, so it is not reported. Telling
lapsed customers from slow buyers would need a longer history.

![Cohort retention](figures/cohort_retention.png)

## Repository

| Path | What it is |
| --- | --- |
| `analysis/cleaning.py` | Shared loading, data-quality checks and line classification (single source of rules) |
| `analysis/00_download_data.py` | Downloads the dataset |
| `analysis/01_profile_and_analyse.py` | Profiling, KPIs, RFM; writes `docs/findings.md` |
| `analysis/02_figures.py` | Charts in `figures/` |
| `analysis/03_build_dashboard_dataset.py` | One file for Tableau or Power BI, every row tagged with its line type |
| `analysis/04_build_snowflake_bundle.py` | Dimension and fact files for the star schema (`snowflake-bundle/`) |
| `tests/test_cleaning.py` | One test row per classification rule |
| `dbt/` | dbt project on DuckDB: staging, intermediate and mart models, seeds, data tests |
| `clv/models.py` | BG/NBD and Gamma-Gamma fitted by maximum likelihood (scipy) |
| `clv/evaluate.py` | Holdout predictions, baselines and scores |
| `run_clv.py` | Fits both splits, writes `outputs/clv_*.csv` and the two charts |
| `tests/test_clv.py` | Models checked against published CDNOW results and a simulated population |
| `tests/test_dbt.py` | dbt vs Python on every row, revenue reconciliation, no holdout leakage |
| `.github/workflows/ci.yml` | Runs `dbt build`, the lifetime value evaluation and all tests on every push |
| `docs/BRD.md`, `docs/RTM.md` | Business requirements and traceability matrix |
| `docs/process_maps.md` | As-is and to-be process maps, gap analysis |
| `docs/snowflake_star_schema.sql` | Star schema (Snowflake), with reconciliation queries |
| `docs/dashboard_spec.md` | Dashboard build spec, with Tableau and Power BI (DAX) calculations |

## How to reproduce

```bash
pip install -r requirements.txt
python analysis/00_download_data.py
python analysis/01_profile_and_analyse.py
python analysis/02_figures.py
python analysis/03_build_dashboard_dataset.py
python analysis/04_build_snowflake_bundle.py

dbt build --project-dir dbt --profiles-dir dbt   # builds data/retail.duckdb and runs the data tests
python run_clv.py                                # lifetime value models, scores and charts
pytest
```

Run dbt from the repo root: the raw file path in `dbt_project.yml` is relative to it.

## Version history

**v3 (Dec 2026):** added the dbt project (DuckDB) with 26 data tests, matching the Python cleaning on
every row, plus cohort retention and a customer lifetime value model tested on two held-out periods
against simple baselines. Also added CI.

**v2 (Nov 2026):** reclassified cancellation invoices, separated non-product lines, and excluded two order
errors and two price errors. This corrected the return rate (8.4% → 2.3%), the revenue base (£10.64m gross
including fees → £9.73m net product revenue) and the top-products list, and made RFM spend net of returns.
All cleaning rules now live in one module with tests.

## Skills demonstrated

Data-quality assessment and root-cause analysis · cleaning rule design · business analysis (BRD, RTM,
process mapping, gap analysis) · dimensional modelling (Snowflake) · RFM segmentation · dbt (DuckDB) with data tests ·
cohort analysis · probabilistic customer lifetime value (BG/NBD, Gamma-Gamma) with out-of-time validation ·
Python (pandas, scipy, matplotlib, pytest) · Tableau dashboard design · GitHub Actions.

## Data

[UCI Online Retail dataset](https://archive.ics.uci.edu/dataset/352/online+retail) (Daqing Chen, 2015),
downloaded from a public mirror. See the UCI page for licence terms.
