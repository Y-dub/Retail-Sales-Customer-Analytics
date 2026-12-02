-- Each order error is a sale and the cancellation that reverses it in full.
select sum(line_value) as net
from {{ ref('int_lines_classified') }}
where line_type = 'order_error'
having abs(sum(line_value)) > 0.01 or count(*) % 2 <> 0
