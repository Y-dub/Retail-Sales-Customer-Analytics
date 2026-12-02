-- BG/NBD requires 0 <= recency <= tenure, recency = 0 when there are no repeat purchases,
-- and the calibration period must end before any holdout activity is counted.
select *
from {{ ref('fct_customer_clv_inputs') }}
where recency < 0
   or recency > tenure
   or (frequency = 0 and recency <> 0)
   or (frequency > 0 and avg_repeat_value is null)
   or last_purchase > calibration_end
   or holdout_days <= 0
