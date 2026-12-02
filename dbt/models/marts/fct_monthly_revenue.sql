-- Net product revenue by month: product sales plus product returns (returns are negative).
-- Must agree with data/revenue_by_month.csv from the Python pipeline (checked in tests/test_dbt.py).

select
    date_trunc('month', invoiced_at)                                         as month,
    round(sum(line_value) filter (where line_type = 'product_sale'), 2)      as product_sales,
    round(sum(line_value) filter (where line_type = 'product_return'), 2)    as product_returns,
    round(sum(line_value) filter (where line_type in ('product_sale', 'product_return')), 2) as net_product_revenue,
    count(distinct invoice_no) filter (where line_type = 'product_sale')     as orders
from {{ ref('int_lines_classified') }}
group by 1
order by 1
