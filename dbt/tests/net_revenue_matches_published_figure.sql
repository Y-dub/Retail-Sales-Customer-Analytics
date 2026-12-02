-- README headline: net product revenue £9.73m. Guards against a rule silently changing.
select sum(net_product_revenue) as net
from {{ ref('fct_monthly_revenue') }}
having sum(net_product_revenue) not between 9725000 and 9735000
