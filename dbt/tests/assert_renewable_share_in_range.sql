select *
from {{ ref('mart_daily_generation_kpis') }}
where renewable_share_pct < 0
   or renewable_share_pct > 100

