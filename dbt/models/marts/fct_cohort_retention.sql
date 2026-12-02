-- Monthly acquisition cohorts: of the customers whose first purchase was in a month, how many bought
-- again in each later month, and what they spent.

with days as (
    select customer_id, activity_date, sales_value, returns_value
    from {{ ref('int_customer_purchase_days') }}
),

first_purchase as (
    select customer_id, date_trunc('month', min(activity_date)) as cohort_month
    from days
    where sales_value > 0
    group by 1
),

activity as (
    select
        f.cohort_month,
        d.customer_id,
        date_trunc('month', d.activity_date) as activity_month,
        sum(coalesce(d.sales_value, 0) + d.returns_value) as net_value,
        bool_or(d.sales_value > 0) as purchased
    from days d
    join first_purchase f using (customer_id)
    group by 1, 2, 3
),

cohort_sizes as (
    select cohort_month, count(*) as cohort_customers from first_purchase group by 1
)

select
    a.cohort_month,
    datediff('month', a.cohort_month, a.activity_month)        as months_since_first,
    s.cohort_customers,
    count(*) filter (where a.purchased)                        as active_customers,
    round(100.0 * count(*) filter (where a.purchased) / s.cohort_customers, 1) as retention_pct,
    round(sum(a.net_value), 2)                                 as net_value
from activity a
join cohort_sizes s using (cohort_month)
group by a.cohort_month, a.activity_month, s.cohort_customers
order by 1, 2
