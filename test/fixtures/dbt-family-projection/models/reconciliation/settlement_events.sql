select
    settlement_event_id,
    customer_id,
    cast(occurred_at as timestamp) as occurred_at,
    cast(occurred_at as date) as occurred_on,
    cast(gross_amount as decimal(12, 2)) as gross_amount,
    cast(settled_amount as decimal(12, 2)) as settled_amount,
    case when settled_amount > 0 then 1 else 0 end as settled_event_count
from {{ ref('raw_settlement_events') }}
