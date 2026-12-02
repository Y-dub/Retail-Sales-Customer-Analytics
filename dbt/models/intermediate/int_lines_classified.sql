-- Every raw line gets exactly one line_type, first matching rule wins.
-- These are the rules in analysis/cleaning.py, in the same order; tests/test_dbt.py checks the two
-- implementations agree on every one of the 541,909 rows.

with lines as (
    select
        l.*,
        coalesce(n.category, case when starts_with(l.stock_code, 'gift_') then 'Gift voucher' end)
            as non_product_category,
        row_number() over (
            partition by l.invoice_no, l.stock_code, l.description, l.quantity, l.invoiced_at, l.unit_price,
                         l.customer_id, l.country
            order by l.line_id
        ) as copy_number
    from {{ ref('stg_retail__lines') }} l
    left join {{ ref('non_product_codes') }} n on l.stock_code = n.stock_code
),

-- rules 1-4: no dependence on other rows except the duplicate check
first_pass as (
    select
        *,
        case
            when copy_number > 1                                 then 'duplicate'
            when not is_cancellation and quantity <= 0           then 'stock_adjustment'
            when unit_price <= 0                                 then 'invalid_price'
            when non_product_category is not null                then 'non_product'
        end as early_type
    from lines
),

-- rule 5: product sale priced over N times the median price of that product's remaining sales
median_price as (
    select stock_code, median(unit_price) as median_unit_price
    from first_pass
    where early_type is null and not is_cancellation
    group by stock_code
),

second_pass as (
    select
        f.*,
        case
            when f.early_type is not null then f.early_type
            when not f.is_cancellation
                 and f.unit_price > {{ var('price_outlier_multiple') }} * m.median_unit_price then 'price_error'
        end as type_so_far
    from first_pass f
    left join median_price m using (stock_code)
),

-- rule 6: a large sale reversed in full by the same customer within the window, and that reversal
candidate_sales as (
    select * from second_pass
    where type_so_far is null and not is_cancellation and line_value >= {{ var('order_error_min_value') }}
),

candidate_cancels as (
    select * from second_pass where type_so_far is null and is_cancellation
),

order_error_pairs as (
    select
        s.line_id as sale_line_id,
        min(c.line_id) as cancel_line_id   -- first matching cancellation, as in the Python version
    from candidate_sales s
    join candidate_cancels c
      on c.customer_id = s.customer_id
     and c.stock_code = s.stock_code
     and c.quantity = -s.quantity
     and c.invoiced_at between s.invoiced_at
                           and s.invoiced_at + interval ({{ var('order_error_window_hours') }}) hour
    group by s.line_id
),

order_error_lines as (
    select sale_line_id as line_id from order_error_pairs
    union
    select cancel_line_id from order_error_pairs
)

select
    p.line_id,
    p.invoice_no,
    p.stock_code,
    p.description,
    p.quantity,
    p.invoiced_at,
    p.unit_price,
    p.customer_id,
    p.country,
    p.line_value,
    p.is_cancellation,
    p.non_product_category,
    case
        when p.type_so_far is not null then p.type_so_far
        when e.line_id is not null     then 'order_error'
        when p.is_cancellation         then 'product_return'
        else 'product_sale'
    end as line_type
from second_pass p
left join order_error_lines e using (line_id)
