select
    trim(venue_id) as venue_id
    , rate_pct
    , effective_from
    -- Exclusive. Null means the rate still applies.
    , effective_to
from {{ source('bronze', 'fee_rates') }}
