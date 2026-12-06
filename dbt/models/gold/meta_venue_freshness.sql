-- The last booking or payment activity per venue. A venue whose data stops
-- while the others keep going has a broken feed, not a quiet day: its report
-- would show zeros that are not true. pipeline/checks.py holds those reports.
with activity as (
    select venue_id, greatest(created_at, updated_at) as activity_at from {{ ref('std_bookings') }}
    where is_known_venue
    union all
    select venue_id, created_at from {{ ref('std_payments') }}
    where venue_id is not null
)

select
    v.venue_id
    , v.timezone
    , max(a.activity_at) as last_activity_at
from {{ ref('std_venues') }} as v
left join activity as a
    using (venue_id)
group by v.venue_id, v.timezone
