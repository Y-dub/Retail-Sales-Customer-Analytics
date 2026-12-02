-- One row per (split, customer): what a lifetime value model may see, and what then happened.
--
-- Calibration period: from the first day in the data to calibration_end. Only customers whose first
-- purchase falls in it are included. Holdout: the day after calibration_end to holdout_end.
--
-- Inputs follow the BG/NBD convention, in days:
--   frequency      number of *repeat* purchase days in calibration (first purchase not counted)
--   recency        days from first to last purchase in calibration (0 if no repeat)
--   tenure         days from first purchase to calibration_end ("T")
--   avg_repeat_value  mean sales per repeat purchase day (Gamma-Gamma uses repeat purchases only)
--
-- last_window_*: the customer's activity in the final stretch of calibration as long as the holdout.
-- "Next period looks like the last one" is the baseline the models have to beat.

with days as (
    select * from {{ ref('int_customer_purchase_days') }}
),

splits as (
    select * from {{ ref('clv_splits') }}
),

calibration as (
    select
        s.split_name,
        d.customer_id,
        min(d.activity_date) filter (where d.sales_value > 0) as first_purchase,
        max(d.activity_date) filter (where d.sales_value > 0) as last_purchase,
        count(*) filter (where d.sales_value > 0)             as purchase_days,
        sum(d.sales_value)                                    as sales_value,
        sum(d.returns_value)                                  as returns_value
    from days d
    join splits s on d.activity_date <= s.calibration_end
    group by 1, 2
),

first_values as (
    -- value of each customer's first purchase day, removed to get the repeat-purchase average
    select c.split_name, c.customer_id, d.sales_value as first_day_value
    from calibration c
    join days d on d.customer_id = c.customer_id and d.activity_date = c.first_purchase
),

last_window as (
    select
        s.split_name,
        d.customer_id,
        count(*) filter (where d.sales_value > 0) as last_window_purchase_days,
        sum(coalesce(d.sales_value, 0))           as last_window_sales_value
    from days d
    join splits s
      on d.activity_date <= s.calibration_end
     and d.activity_date > s.calibration_end - to_days(datediff('day', s.calibration_end, s.holdout_end))
    group by 1, 2
),

holdout as (
    select
        s.split_name,
        d.customer_id,
        count(*) filter (where d.sales_value > 0)          as holdout_purchase_days,
        sum(coalesce(d.sales_value, 0))                    as holdout_sales_value,
        sum(coalesce(d.sales_value, 0) + d.returns_value)  as holdout_net_value
    from days d
    join splits s on d.activity_date > s.calibration_end and d.activity_date <= s.holdout_end
    group by 1, 2
)

select
    c.split_name,
    c.customer_id,
    s.calibration_end,
    s.holdout_end,
    datediff('day', s.calibration_end, s.holdout_end)                 as holdout_days,
    c.first_purchase,
    c.last_purchase,
    c.purchase_days - 1                                                as frequency,
    datediff('day', c.first_purchase, c.last_purchase)                 as recency,
    datediff('day', c.first_purchase, s.calibration_end)               as tenure,
    c.sales_value                                                      as calibration_sales_value,
    c.returns_value                                                    as calibration_returns_value,
    case when c.purchase_days > 1
         then (c.sales_value - f.first_day_value) / (c.purchase_days - 1) end as avg_repeat_value,
    coalesce(w.last_window_purchase_days, 0)                           as last_window_purchase_days,
    coalesce(w.last_window_sales_value, 0)                             as last_window_sales_value,
    coalesce(h.holdout_purchase_days, 0)                               as holdout_purchase_days,
    coalesce(h.holdout_sales_value, 0)                                 as holdout_sales_value,
    coalesce(h.holdout_net_value, 0)                                   as holdout_net_value
from calibration c
join splits s using (split_name)
join first_values f using (split_name, customer_id)
left join last_window w using (split_name, customer_id)
left join holdout h using (split_name, customer_id)
where c.first_purchase is not null     -- customers with only returns in calibration are excluded
