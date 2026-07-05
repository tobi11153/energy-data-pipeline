select *
from {{ ref('mart_daily_generation_kpis') }}
where total_generation_mwh < 0
   or renewable_generation_mwh < 0

