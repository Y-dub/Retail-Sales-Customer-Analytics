-- One row per identified customer per day with any product activity.
-- A "purchase occasion" for the lifetime value models is a day with product sales: several invoices on
-- one day count once, which is the usual convention and avoids counting split baskets as repeat visits.

select
    customer_id,
    cast(invoiced_at as date)                                               as activity_date,
    sum(line_value) filter (where line_type = 'product_sale')               as sales_value,
    coalesce(sum(line_value) filter (where line_type = 'product_return'), 0) as returns_value,
    count(distinct invoice_no) filter (where line_type = 'product_sale')    as sale_invoices
from {{ ref('int_lines_classified') }}
where customer_id is not null
  and line_type in ('product_sale', 'product_return')
group by 1, 2
